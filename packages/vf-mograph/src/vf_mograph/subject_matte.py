"""Presenter foreground alpha extraction for text-behind effects."""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from importlib.machinery import PathFinder
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from PIL import Image, ImageFilter
from vf_core.ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    probe_media,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)
from vf_core.ffmpeg import kill_process_tree as _kill_process_tree
from vf_core.progress import TaskProgress
from vf_core.workspace import write_text_atomic

_MODEL_FILENAME = "u2net_human_seg.onnx"


def _model_cache_path() -> Path:
    env_home = os.environ.get("U2NET_HOME")
    if env_home:
        return Path(env_home).expanduser() / _MODEL_FILENAME
    return Path.home() / ".u2net" / _MODEL_FILENAME

SegmentFrameFn = Callable[[np.ndarray], Any]
MatteProgressCallback = Callable[[int, int, str], None]


def _emit_matte_progress(
    callback: MatteProgressCallback | None,
    current: int,
    total: int,
    message: str,
) -> None:
    if callback is None:
        return
    try:
        callback(int(current), int(total), str(message))
    except Exception:  # noqa: BLE001 - progress is best-effort
        return


def _rembg_available() -> bool:
    if importlib.util.find_spec("rembg") is not None:
        return True
    extra_paths = [
        entry
        for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep)
        if entry
    ]
    if not extra_paths:
        return False
    return PathFinder.find_spec("rembg", extra_paths) is not None


def matte_model_cached() -> bool:
    """True when the u2net_human_seg weights are already on disk."""
    return _model_cache_path().is_file()


def _default_segment_fn(
    *,
    init_timeout_sec: float = 45.0,
) -> SegmentFrameFn:
    from concurrent.futures import ThreadPoolExecutor

    def _create_session() -> Any:
        try:
            import rembg
        except ImportError as exc:
            raise RuntimeError("matte_dependency_missing") from exc
        return rembg.new_session("u2net_human_seg")

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        session = executor.submit(_create_session).result(
            timeout=float(init_timeout_sec)
        )
    except TimeoutError as exc:
        raise TimeoutError("matte_timeout") from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    def segment(frame_rgb: np.ndarray) -> np.ndarray:
        import rembg

        result = rembg.remove(
            frame_rgb,
            session=session,
            alpha_matting=False,
        )
        return _result_to_alpha(result)

    return segment


def _result_to_alpha(result: Any) -> np.ndarray:
    if isinstance(result, (bytes, bytearray)):
        from io import BytesIO

        with Image.open(BytesIO(bytes(result))) as image:
            array = np.asarray(image.convert("RGBA"))
    elif isinstance(result, Image.Image):
        array = np.asarray(result.convert("RGBA"))
    else:
        array = np.asarray(result)
    if array.ndim == 3 and array.shape[2] >= 4:
        return array[:, :, 3]
    if array.ndim == 3:
        return array[:, :, 0]
    return array


def _downscale_rgb(
    rgb: np.ndarray,
    matte_max_width: int,
) -> np.ndarray:
    if matte_max_width <= 0 or rgb.shape[1] <= matte_max_width:
        return rgb
    seg_height = max(
        1,
        int(round(rgb.shape[0] * matte_max_width / rgb.shape[1])),
    )
    return np.asarray(
        Image.fromarray(rgb).resize(
            (int(matte_max_width), seg_height),
            resample=Image.BILINEAR,
        )
    )


def _compose_rgba(
    rgb: np.ndarray,
    alpha: np.ndarray,
    feather_px: float,
) -> np.ndarray:
    original_shape = (rgb.shape[0], rgb.shape[1])
    if alpha.dtype != np.uint8:
        alpha = alpha.astype(np.uint8)
    if alpha.shape != original_shape:
        alpha = np.asarray(
            Image.fromarray(alpha).resize(
                (original_shape[1], original_shape[0]),
                resample=Image.BILINEAR,
            )
        )
    if feather_px > 0:
        alpha_image = Image.fromarray(alpha).filter(
            ImageFilter.GaussianBlur(radius=float(feather_px))
        )
        alpha = np.asarray(alpha_image)
    rgba = np.empty(
        (original_shape[0], original_shape[1], 4),
        dtype=np.uint8,
    )
    rgba[..., 0] = rgb[..., 0]
    rgba[..., 1] = rgb[..., 1]
    rgba[..., 2] = rgb[..., 2]
    rgba[..., 3] = alpha
    return rgba


def _write_worker_status(status_path: Path, payload: dict[str, Any]) -> None:
    write_text_atomic(status_path, json.dumps(payload) + "\n")


def _detect_face_band_cv2(
    source: Path,
    sample_times: Sequence[float],
) -> tuple[float, float] | None:
    cv2: Any = None
    try:
        import cv2 as _cv2
    except ImportError:
        return None
    else:
        cv2 = _cv2
    capture: Any = None
    try:
        cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades
            + "haarcascade_frontalface_default.xml"
        )
        capture = cv2.VideoCapture(str(source))
        top_frac = 1.0
        bottom_frac = 0.0
        found = False
        for ts in sample_times:
            capture.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            height = frame.shape[0]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(40, 40),
            )
            for _x, y, _w, h in faces:
                top_frac = min(top_frac, float(y) / height)
                bottom_frac = max(
                    bottom_frac, float(y + h) / height
                )
                found = True
        if found:
            return (
                round(max(0.0, top_frac), 6),
                round(min(1.0, bottom_frac), 6),
            )
    except Exception:  # noqa: BLE001 - detection is best-effort
        pass
    finally:
        if capture is not None:
            try:
                capture.release()
            except Exception:  # noqa: BLE001 - handle cleanup best effort
                pass
    return None


def _detect_face_band_skin(
    source: Path,
    sample_times: Sequence[float],
) -> tuple[float, float] | None:
    top_frac = 1.0
    bottom_frac = 0.0
    found = False
    with tempfile.TemporaryDirectory(
        prefix="vf_mograph_faceband_"
    ) as raw:
        frames_dir = Path(raw)
        for idx, ts in enumerate(sample_times):
            frame_path = frames_dir / f"f{idx}.png"
            try:
                run_ffmpeg_safe(
                    [
                        find_ffmpeg(),
                        "-y",
                        "-ss",
                        f"{ts:.3f}",
                        "-i",
                        str(source),
                        "-frames:v",
                        "1",
                        "-vf",
                        "scale=480:-2",
                        str(frame_path),
                    ],
                    timeout=30.0,
                    stage="vf_mograph_faceband",
                )
            except Exception:  # noqa: BLE001 - best-effort sampling
                continue
            if not frame_path.is_file():
                continue
            with Image.open(frame_path) as image:
                ycbcr = np.asarray(
                    image.convert("YCbCr"), dtype=np.int16
                )
            if ycbcr.ndim != 3 or ycbcr.shape[0] == 0:
                continue
            height = ycbcr.shape[0]
            cb = ycbcr[:, :, 1]
            cr = ycbcr[:, :, 2]
            skin = (
                (cr >= 133)
                & (cr <= 173)
                & (cb >= 77)
                & (cb <= 127)
            )
            row_frac = skin.mean(axis=1)
            rows = np.flatnonzero(row_frac > 0.05)
            if rows.size:
                found = True
                top_frac = min(
                    top_frac, float(int(rows[0])) / height
                )
                bottom_frac = max(
                    bottom_frac,
                    (float(int(rows[-1])) + 1) / height,
                )
    if not found:
        return None
    return (
        round(max(0.0, top_frac), 6),
        round(min(1.0, bottom_frac), 6),
    )


def detect_face_band_y(
    video_path: Path,
    start_sec: float,
    end_sec: float,
) -> tuple[float, float]:
    """Estimate the face vertical band ``(top, bottom)`` fractions.

    Samples a few frames in ``[start_sec, end_sec]``; uses Haar
    faces when OpenCV is installed, otherwise a skin-tone row
    heuristic over ffmpeg-extracted frames. Returns ``(0.0, 0.0)``
    when no face/skin band is found (caller falls back safely).
    """
    try:
        start_value = float(start_sec)
        end_value = float(end_sec)
    except (OverflowError, TypeError, ValueError):
        return 0.0, 0.0
    if not (math.isfinite(start_value) and math.isfinite(end_value)):
        return 0.0, 0.0
    source = Path(video_path).expanduser()
    if not source.is_file() or end_value <= start_value:
        return 0.0, 0.0
    sample_times = [
        start_value + (end_value - start_value) * frac
        for frac in (0.25, 0.5, 0.75)
    ]
    for detected in (
        _detect_face_band_cv2(source, sample_times),
        _detect_face_band_skin(source, sample_times),
    ):
        if detected is not None:
            return detected
    return 0.0, 0.0


def _matte_worker_main(argv: list[str]) -> int:
    """Subprocess worker: segment frames with rembg, one alpha PNG each."""
    parser = argparse.ArgumentParser(prog="vf_mograph.subject_matte")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--frames-dir", required=True)
    parser.add_argument("--alphas-dir", required=True)
    parser.add_argument("--status-file", required=True)
    parser.add_argument("--max-width", type=int, default=640)
    parser.add_argument("--allow-download", action="store_true")
    args = parser.parse_args(argv)
    frames_dir = Path(args.frames_dir)
    alphas_dir = Path(args.alphas_dir)
    status_path = Path(args.status_file)
    alphas_dir.mkdir(parents=True, exist_ok=True)
    frame_files = sorted(frames_dir.glob("frame*.png"))
    _write_worker_status(
        status_path,
        {"stage": "init", "current": 0, "total": len(frame_files)},
    )
    try:
        import rembg
    except ImportError:
        print("matte_dependency_missing", file=sys.stderr, flush=True)
        return 2
    if not args.allow_download and not matte_model_cached():
        print("matte_model_not_cached", file=sys.stderr, flush=True)
        return 3
    session = rembg.new_session("u2net_human_seg")
    _write_worker_status(
        status_path,
        {"stage": "segment", "current": 0, "total": len(frame_files)},
    )
    for index, frame_path in enumerate(frame_files):
        with Image.open(frame_path) as image:
            rgb = np.asarray(image.convert("RGB"))
        seg_rgb = _downscale_rgb(rgb, int(args.max_width))
        result = rembg.remove(
            seg_rgb,
            session=session,
            alpha_matting=False,
        )
        alpha = _normalize_alpha(
            _result_to_alpha(result),
            (seg_rgb.shape[0], seg_rgb.shape[1]),
        )
        Image.fromarray(alpha).save(
            alphas_dir / frame_path.name, format="PNG"
        )
        _write_worker_status(
            status_path,
            {
                "stage": "segment",
                "current": index + 1,
                "total": len(frame_files),
            },
        )
    return 0


def matte_health_check(
    *,
    smoke_test: bool = False,
    timeout_sec: float = 15.0,
) -> dict[str, Any]:
    """Report matte availability/cache without ever downloading weights."""
    rembg_ok = importlib.util.find_spec("rembg") is not None
    onnx_ok = importlib.util.find_spec("onnxruntime") is not None
    model_path = _model_cache_path()
    model_cached = model_path.is_file()
    deps_ok = bool(rembg_ok and onnx_ok)
    payload: dict[str, Any] = {
        "ok": bool(deps_ok and model_cached),
        "deps_ok": deps_ok,
        "rembg_available": rembg_ok,
        "onnxruntime_available": onnx_ok,
        "model_cached": model_cached,
        "model_path": str(model_path),
        "smoke_tested": False,
    }
    if not smoke_test:
        return payload
    if not (rembg_ok and onnx_ok and model_cached):
        payload["smoke_error"] = "matte_not_ready"
        return payload
    from concurrent.futures import ThreadPoolExecutor

    def _smoke() -> np.ndarray:
        segment = _default_segment_fn()
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        return np.asarray(segment(frame))

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        alpha = executor.submit(_smoke).result(timeout=float(timeout_sec))
    except TimeoutError:
        payload["smoke_error"] = "matte_timeout"
        return payload
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        payload["smoke_error"] = f"{type(exc).__name__}: {exc}"
        return payload
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    payload["smoke_tested"] = True
    payload["ok"] = bool(alpha.size > 0)
    return payload


def _normalize_alpha(raw: Any, shape: tuple[int, int]) -> np.ndarray:
    array = np.asarray(raw)
    if array.ndim == 3 and array.shape[2] >= 4:
        array = array[:, :, 3]
    elif array.ndim == 3:
        array = array[:, :, 0]
    if array.dtype != np.uint8:
        array = np.nan_to_num(array)
        if np.issubdtype(array.dtype, np.floating):
            if array.size and float(np.max(array)) <= 1.0:
                array = np.clip(array, 0.0, 1.0) * 255.0
            else:
                array = np.clip(array, 0.0, 255.0)
            array = array.astype(np.uint8)
        else:
            array = np.clip(array, 0, 255).astype(np.uint8)
    if array.shape != shape:
        image = Image.fromarray(array)
        image = image.resize(
            (shape[1], shape[0]), resample=Image.BILINEAR
        )
        array = np.asarray(image)
    return array


def _stage_worker_frames(
    frame_files: Sequence[Path],
    frames_dir: Path,
    alphas_dir: Path,
) -> None:
    frames_dir.mkdir(parents=True, exist_ok=True)
    alphas_dir.mkdir(parents=True, exist_ok=True)
    for index, frame_path in enumerate(frame_files):
        destination = frames_dir / f"frame{index:06d}.png"
        try:
            os.link(frame_path, destination)
        except OSError:
            shutil.copyfile(frame_path, destination)


def _run_matte_worker_process(
    frame_files: Sequence[Path],
    frames_dir: Path,
    alphas_dir: Path,
    status_path: Path,
    *,
    matte_max_width: int,
    deadline: float | None,
    progress: TaskProgress | None,
    init_timeout_sec: float,
    allow_download: bool,
    progress_callback: MatteProgressCallback | None,
) -> None:
    command = [
        sys.executable,
        "-m",
        "vf_mograph.subject_matte",
        "--worker",
        "--frames-dir",
        str(frames_dir),
        "--alphas-dir",
        str(alphas_dir),
        "--status-file",
        str(status_path),
        "--max-width",
        str(int(matte_max_width)),
    ]
    if allow_download:
        command.append("--allow-download")
    stderr_file = tempfile.NamedTemporaryFile(
        mode="wb",
        delete=False,
        suffix=".stderr.log",
    )
    stderr_path = Path(stderr_file.name)
    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": stderr_file,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        popen_kwargs["start_new_session"] = True
    process: subprocess.Popen[bytes] | None = None
    stderr_text = ""
    started = time.monotonic()
    last_callback_state: tuple[str, int] | None = None
    try:
        process = subprocess.Popen(command, **popen_kwargs)
        while True:
            now = time.monotonic()
            if deadline is not None and now > deadline:
                _kill_process_tree(process)
                raise TimeoutError("matte_timeout")
            stage = ""
            current = 0
            try:
                status = json.loads(
                    status_path.read_text(encoding="utf-8")
                )
                if isinstance(status, dict):
                    stage = str(status.get("stage") or "")
                    current = int(status.get("current") or 0)
            except (OSError, ValueError, json.JSONDecodeError):
                pass
            if progress is not None:
                progress.update(current, f"matte worker {stage}")
            state = (stage, current)
            if state != last_callback_state:
                last_callback_state = state
                _emit_matte_progress(
                    progress_callback,
                    current,
                    len(frame_files),
                    f"matte worker {stage}",
                )
            if (
                stage in {"", "init"}
                and now - started > float(init_timeout_sec)
            ):
                _kill_process_tree(process)
                raise TimeoutError("matte_timeout")
            if process.poll() is not None:
                break
            time.sleep(0.05)
    finally:
        if process is not None and process.poll() is None:
            _kill_process_tree(process)
        try:
            stderr_file.close()
        except OSError:
            pass
        if process is not None:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                _kill_process_tree(process)
        try:
            if stderr_path.is_file():
                stderr_text = stderr_path.read_text(
                    encoding="utf-8",
                    errors="replace",
                )
        finally:
            stderr_path.unlink(missing_ok=True)
    assert process is not None
    if process.returncode != 0:
        if "matte_dependency_missing" in stderr_text:
            raise RuntimeError("matte_dependency_missing")
        if "matte_model_not_cached" in stderr_text:
            raise FileNotFoundError("matte_model_not_cached")
        raise RuntimeError(
            f"matte_worker_failed: {stderr_text.strip()[-500:]}"
        )


def _compose_worker_alphas(
    frame_files: Sequence[Path],
    rgba_dir: Path,
    alphas_dir: Path,
    *,
    feather_px: float,
    deadline: float | None,
    progress: TaskProgress | None,
    progress_callback: MatteProgressCallback | None,
) -> None:
    for index, frame_path in enumerate(frame_files):
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("matte_timeout")
        if progress is not None:
            progress.update(index, f"matte frame {index + 1}")
        _emit_matte_progress(
            progress_callback,
            index + 1,
            len(frame_files),
            f"matte frame {index + 1}",
        )
        with Image.open(frame_path) as image:
            rgb = np.asarray(image.convert("RGB"))
        alpha_path = alphas_dir / f"frame{index:06d}.png"
        if not alpha_path.is_file():
            raise RuntimeError(
                f"matte_worker_missing_alpha:{alpha_path.name}"
            )
        with Image.open(alpha_path) as alpha_image:
            alpha = np.asarray(alpha_image.convert("L"))
        rgba = _compose_rgba(rgb, alpha, feather_px)
        Image.fromarray(rgba, mode="RGBA").save(
            rgba_dir / f"frame{index:06d}.png",
            format="PNG",
        )


def _segment_frames_via_worker(
    frame_files: Sequence[Path],
    rgba_dir: Path,
    *,
    feather_px: float,
    matte_max_width: int,
    deadline: float | None,
    progress: TaskProgress | None,
    init_timeout_sec: float,
    allow_download: bool,
    progress_callback: MatteProgressCallback | None = None,
) -> None:
    work_root = rgba_dir.parent / "matte_worker"
    frames_dir = work_root / "frames"
    alphas_dir = work_root / "alphas"
    status_path = work_root / "status.json"
    _stage_worker_frames(frame_files, frames_dir, alphas_dir)
    _run_matte_worker_process(
        frame_files,
        frames_dir,
        alphas_dir,
        status_path,
        matte_max_width=matte_max_width,
        deadline=deadline,
        progress=progress,
        init_timeout_sec=init_timeout_sec,
        allow_download=allow_download,
        progress_callback=progress_callback,
    )
    _compose_worker_alphas(
        frame_files,
        rgba_dir,
        alphas_dir,
        feather_px=feather_px,
        deadline=deadline,
        progress=progress,
        progress_callback=progress_callback,
    )


def _segment_frames_to_rgba(
    frame_files: Sequence[Path],
    rgba_dir: Path,
    *,
    segment: SegmentFrameFn | None,
    feather_px: float,
    matte_max_width: int = 640,
    deadline: float | None = None,
    progress: TaskProgress | None = None,
    init_timeout_sec: float = 45.0,
    allow_download: bool = False,
    progress_callback: MatteProgressCallback | None = None,
) -> None:
    if segment is None:
        _segment_frames_via_worker(
            frame_files,
            rgba_dir,
            feather_px=feather_px,
            matte_max_width=matte_max_width,
            deadline=deadline,
            progress=progress,
            init_timeout_sec=init_timeout_sec,
            allow_download=allow_download,
            progress_callback=progress_callback,
        )
        return
    for index, frame_path in enumerate(frame_files):
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("matte_timeout")
        if progress is not None:
            progress.update(index, f"matte frame {index + 1}")
        _emit_matte_progress(
            progress_callback,
            index + 1,
            len(frame_files),
            f"matte frame {index + 1}",
        )
        with Image.open(frame_path) as image:
            rgb = np.asarray(image.convert("RGB"))
        seg_rgb = _downscale_rgb(rgb, matte_max_width)
        alpha = _normalize_alpha(
            segment(seg_rgb),
            (seg_rgb.shape[0], seg_rgb.shape[1]),
        )
        rgba = _compose_rgba(rgb, alpha, feather_px)
        Image.fromarray(rgba, mode="RGBA").save(
            rgba_dir / f"frame{index:06d}.png",
            format="PNG",
        )


def _encode_alpha_webm(
    ffmpeg: str,
    rgba_dir: Path,
    temporary: Path,
    *,
    fps: int,
    timeout: float = 300.0,
) -> None:
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-framerate",
            str(int(fps)),
            "-i",
            str(rgba_dir / "frame%06d.png"),
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(temporary),
        ],
        timeout=float(timeout),
        stage="vf_mograph_matte_encode",
    )


def _extract_frames(
    ffmpeg: str,
    source: Path,
    start_sec: float,
    duration_sec: float,
    frames_dir: Path,
    *,
    fps: int,
    timeout: float = 300.0,
) -> list[Path]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{max(0.0, float(start_sec)):.6f}",
            "-t",
            f"{float(duration_sec):.6f}",
            "-i",
            str(source),
            "-vf",
            f"fps={int(fps)}",
            str(frames_dir / "frame%06d.png"),
        ],
        timeout=float(timeout),
        stage="vf_mograph_matte_frames",
    )
    return sorted(frames_dir.glob("frame*.png"))


def _finish_alpha_webm(
    temporary: Path,
    dest: Path,
) -> MediaProbe:
    probe = probe_media(temporary)
    if not probe.has_video or not probe_webm_has_alpha(temporary):
        raise ValueError("invalid_alpha_webm")
    temporary.replace(dest)
    return probe_media(dest)


def _validate_matte_duration_params(
    *,
    max_duration_sec: float,
    feather_px: float,
    matte_max_width: int,
) -> tuple[float, float, int]:
    try:
        max_duration = float(max_duration_sec)
        feather = float(feather_px)
        max_width = int(matte_max_width)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("invalid_matte_duration") from exc
    if (
        not math.isfinite(max_duration)
        or max_duration <= 0.0
        or not math.isfinite(feather)
        or feather < 0.0
        or max_width < 0
    ):
        raise ValueError("invalid_matte_duration")
    return max_duration, feather, max_width


def _validate_matte_timeout_params(
    *,
    init_timeout_sec: float,
    timeout_sec: float | None,
) -> tuple[float, float | None]:
    try:
        init_timeout = float(init_timeout_sec)
        timeout = None if timeout_sec is None else float(timeout_sec)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("invalid_matte_timeout") from exc
    if not math.isfinite(init_timeout) or init_timeout <= 0.0:
        raise ValueError("invalid_matte_timeout")
    if timeout is not None and (
        not math.isfinite(timeout) or timeout <= 0.0
    ):
        raise ValueError("invalid_matte_timeout")
    return init_timeout, timeout


def _validate_matte_fps(fps: float) -> None:
    try:
        fps_value = float(fps)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("invalid_matte_duration") from exc
    if not math.isfinite(fps_value) or fps_value <= 0.0:
        raise ValueError("invalid_matte_duration")


def render_foreground_alpha_webm(
    source_video: Path,
    source_start_sec: float,
    duration_sec: float,
    output_webm: Path,
    *,
    fps: int = 30,
    max_duration_sec: float = 8.0,
    feather_px: float = 1.5,
    segment_frame_fn: SegmentFrameFn | None = None,
    timeout_sec: float | None = None,
    init_timeout_sec: float = 45.0,
    matte_max_width: int = 640,
    progress_dir: Path | None = None,
    allow_matte_download: bool = False,
    progress_callback: MatteProgressCallback | None = None,
) -> MediaProbe:
    """Render only [start, start+duration] of the presenter with alpha."""
    max_duration, feather_value, max_width = _validate_matte_duration_params(
        max_duration_sec=max_duration_sec,
        feather_px=feather_px,
        matte_max_width=matte_max_width,
    )
    init_timeout, timeout_value = _validate_matte_timeout_params(
        init_timeout_sec=init_timeout_sec,
        timeout_sec=timeout_sec,
    )
    _validate_matte_fps(fps)
    try:
        duration_value = float(duration_sec)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("invalid_matte_duration") from exc
    if not math.isfinite(duration_value) or duration_value <= 0.0:
        raise ValueError("invalid_matte_duration")
    if duration_value > max_duration:
        raise ValueError("matte_window_too_long")
    segment_start = max(0.0, float(source_start_sec))
    return render_foreground_alpha_webm_from_segments(
        source_video,
        [
            {
                "source_start_sec": segment_start,
                "source_end_sec": segment_start + duration_value,
            }
        ],
        output_webm,
        fps=fps,
        max_duration_sec=max_duration,
        feather_px=feather_value,
        segment_frame_fn=segment_frame_fn,
        timeout_sec=timeout_value,
        init_timeout_sec=init_timeout,
        matte_max_width=max_width,
        progress_dir=progress_dir,
        allow_matte_download=allow_matte_download,
        progress_callback=progress_callback,
    )


def _segment_bounds(segment: Any) -> tuple[float, float] | None:
    if isinstance(segment, dict):
        raw_start = segment.get("source_start_sec")
        raw_end = segment.get("source_end_sec")
    else:
        raw_start = getattr(segment, "source_start_sec", None)
        raw_end = getattr(segment, "source_end_sec", None)
    try:
        start = float(raw_start)
        end = float(raw_end)
    except (OverflowError, TypeError, ValueError):
        return None
    if (
        not math.isfinite(start)
        or not math.isfinite(end)
        or end <= start
        or start < 0
    ):
        return None
    return start, end


def render_foreground_alpha_webm_from_segments(
    source_video: Path,
    source_segments: Sequence[Any],
    output_webm: Path,
    *,
    fps: int = 30,
    max_duration_sec: float = 8.0,
    feather_px: float = 1.5,
    segment_frame_fn: SegmentFrameFn | None = None,
    timeout_sec: float | None = None,
    init_timeout_sec: float = 45.0,
    matte_max_width: int = 640,
    progress_dir: Path | None = None,
    allow_matte_download: bool = False,
    progress_callback: MatteProgressCallback | None = None,
) -> MediaProbe:
    """Matte the presenter by stitching real BaseTimeline source segments.

    ``source_segments`` comes from
    ``vf_core.envelope.map_edited_window_to_source``; frames are
    extracted per segment in order, so the alpha track stays frame
    synchronized with the edited (mode ``2b``) timeline across cuts.
    """
    max_duration, feather_value, max_width = _validate_matte_duration_params(
        max_duration_sec=max_duration_sec,
        feather_px=feather_px,
        matte_max_width=matte_max_width,
    )
    init_timeout, timeout_value = _validate_matte_timeout_params(
        init_timeout_sec=init_timeout_sec,
        timeout_sec=timeout_sec,
    )
    _validate_matte_fps(fps)
    bounds = [
        value
        for value in (_segment_bounds(segment) for segment in source_segments)
        if value is not None
    ]
    total_duration = sum(end - start for start, end in bounds)
    if total_duration > max_duration:
        raise ValueError("matte_window_too_long")
    if total_duration <= 0:
        raise ValueError("invalid_matte_duration")
    source = Path(source_video).expanduser()
    if not source.is_file():
        raise FileNotFoundError("video_not_found")
    effective_fps = min(int(fps), 15)
    expected_frames = max(
        1, int(round(total_duration * effective_fps))
    )
    budget = (
        timeout_value
        if timeout_value is not None
        else min(600.0, max(180.0, expected_frames * 2.5))
    )
    deadline = time.monotonic() + budget
    if segment_frame_fn is None and not _rembg_available():
        raise RuntimeError("matte_dependency_missing")
    if (
        segment_frame_fn is None
        and not allow_matte_download
        and not matte_model_cached()
    ):
        raise FileNotFoundError("matte_model_not_cached")
    segment = segment_frame_fn
    dest = Path(output_webm).expanduser()
    if dest.suffix.lower() != ".webm":
        dest = dest.with_suffix(".webm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    progress = TaskProgress(
        progress_dir if progress_dir is not None else dest.parent,
        "matte",
        expected_frames,
    )
    progress.update(0, "matte_start")
    _emit_matte_progress(
        progress_callback, 0, expected_frames, "matte_start"
    )

    def _remaining() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("matte_timeout")
        return remaining

    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.tmp.webm"
    )
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(
            prefix="vf_mograph_matte_segments_"
        ) as raw_dir:
            work_dir = Path(raw_dir)
            rgba_dir = work_dir / "rgba"
            rgba_dir.mkdir()
            frame_files: list[Path] = []
            for seg_index, (seg_start, seg_end) in enumerate(bounds):
                frame_files.extend(
                    _extract_frames(
                        ffmpeg,
                        source,
                        seg_start,
                        seg_end - seg_start,
                        work_dir / f"seg{seg_index:03d}",
                        fps=effective_fps,
                        timeout=_remaining(),
                    )
                )
            if not frame_files:
                raise ValueError("invalid_matte_source")
            _segment_frames_to_rgba(
                frame_files,
                rgba_dir,
                segment=segment,
                feather_px=feather_value,
                matte_max_width=max_width,
                deadline=deadline,
                progress=progress,
                init_timeout_sec=init_timeout,
                allow_download=allow_matte_download,
                progress_callback=progress_callback,
            )
            _encode_alpha_webm(
                ffmpeg,
                rgba_dir,
                temporary,
                fps=effective_fps,
                timeout=_remaining(),
            )
        progress.done("matte_done")
        _emit_matte_progress(
            progress_callback,
            len(frame_files),
            len(frame_files),
            "matte_done",
        )
        return _finish_alpha_webm(temporary, dest)
    except CoreMediaError as exc:
        raise ValueError("invalid_matte_source") from exc
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(_matte_worker_main(sys.argv[1:]))
