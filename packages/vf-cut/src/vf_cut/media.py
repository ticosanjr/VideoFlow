"""FFmpeg/ffprobe helpers, RMS analysis and loudness normalization."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import wave
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from vf_core.audio import _extract_last_json as _core_extract_last_json
from vf_core.audio import _measure_payload as _core_measure_payload
from vf_core.audio import measure_loudness as _core_measure_loudness
from vf_core.audio import (
    normalize_loudness_2pass as _core_normalize_loudness_2pass,
)
from vf_core.audio import read_wav_mono_float32 as _core_read_wav_mono_float32
from vf_core.ffmpeg import CoreMediaError
from vf_core.ffmpeg import _with_stdin_guards as _core_with_stdin_guards
from vf_core.ffmpeg import find_ffmpeg as _core_find_ffmpeg
from vf_core.ffmpeg import find_ffprobe as _core_find_ffprobe
from vf_core.ffmpeg import kill_process_tree as _core_kill_process_tree
from vf_core.ffmpeg import probe_media as _core_probe_media
from vf_core.ffmpeg import run_ffmpeg_safe as _core_run_ffmpeg_safe
from vf_core.nvenc import NvencProbe as _CoreNvencProbe
from vf_core.nvenc import nvenc_args as _core_nvenc_args
from vf_core.nvenc import probe_nvenc as _core_probe_nvenc
from vf_core.workspace import write_text_atomic

from .acoustic import find_valley_midpoint
from .models import MediaInfo

FFMPEG_INSTALL_HINT = (
    "ffmpeg not found. Install it and make sure it is on PATH "
    "(Windows: winget install Gyan.FFmpeg; Linux: apt install ffmpeg)."
)
NORM_VERSION = "linear_16lufs"


class MediaError(RuntimeError):
    """Raised when a media tool or media file cannot be used."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "media_error",
        stage: str = "",
        command_preview: str = "",
        stderr_tail: str = "",
        exit_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.stage = stage
        self.command_preview = command_preview
        self.stderr_tail = stderr_tail
        self.exit_code = exit_code


@dataclass(frozen=True)
class NvencProbe:
    available: bool
    encoder: str
    aq: bool
    reason: str


@dataclass(frozen=True)
class AnalysisAssets:
    media: MediaInfo
    wav_path: Path
    rms_path: Path
    analysis_json: Path
    cached: bool
    input_lufs: float = 0.0
    applied_gain_db: float = 0.0
    output_lufs: float = 0.0
    norm_version: str = NORM_VERSION


@dataclass(frozen=True, slots=True)
class RmsValleySplit:
    split_sec: float
    valley_db: float
    contrast_db: float
    safe_to_cut: bool
    duration_ms: float = 0.0


_DLL_DIRECTORY_HANDLES: list[object] = []
_REGISTERED_DLL_DIRS: set[str] = set()


def _translate_core_error(
    exc: CoreMediaError, *, stage: str = ""
) -> MediaError:
    """Map a ``vf_core`` media error onto the vf-cut public type."""
    code = getattr(exc, "code", "media_error")
    if code in {"ffmpeg_failed", "ffmpeg_start_failed"}:
        code = "media_error"
    exit_match = re.search(r"\(exit (\d+)\)", str(exc))
    return MediaError(
        str(exc),
        code=code,
        stage=stage,
        command_preview=getattr(exc, "command", ""),
        stderr_tail=getattr(exc, "stderr_tail", ""),
        exit_code=int(exit_match.group(1)) if exit_match else None,
    )


def find_ffmpeg() -> str:
    try:
        return _core_find_ffmpeg()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def find_ffprobe() -> str:
    try:
        return _core_find_ffprobe()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _command_preview(argv: list[str], limit: int = 500) -> str:
    text = " ".join(argv)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _stderr_tail(text: str, lines: int = 15) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _with_stdin_guards(argv: list[str]) -> list[str]:
    try:
        return _core_with_stdin_guards(argv)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _kill_process_tree(process: subprocess.Popen[str]) -> None:
    _core_kill_process_tree(process)


def run_ffmpeg_safe(
    argv: list[str],
    *,
    timeout: float,
    cancel_event: threading.Event | None = None,
    stage: str = "ffmpeg",
) -> subprocess.CompletedProcess[str]:
    """Run FFmpeg/ffprobe via ``vf_core`` without inheriting MCP stdin."""
    try:
        return _core_run_ffmpeg_safe(
            argv,
            timeout=timeout,
            cancel_event=cancel_event,
            stage=stage,
        )
    except CoreMediaError as exc:
        raise _translate_core_error(exc, stage=stage) from exc


def _run(
    command: list[str],
    *,
    timeout: int = 300,
    stage: str = "ffmpeg",
    cancel_event: threading.Event | None = None,
) -> subprocess.CompletedProcess[str]:
    return run_ffmpeg_safe(
        command,
        timeout=timeout,
        cancel_event=cancel_event,
        stage=stage,
    )


def _ffmpeg_timeout(duration_sec: float | None) -> int:
    raw = os.environ.get("VF_CUT_FFMPEG_TIMEOUT", "")
    if raw:
        try:
            configured = int(raw)
        except ValueError:
            configured = 0
        if configured > 0:
            return configured
    return max(600, int((duration_sec or 0.0) * 1.5))


def _write_json_atomic(path: Path, payload: object) -> None:
    write_text_atomic(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
    )


def _analysis_cache_payload(
    source: Path,
    media_info: MediaInfo,
    wav_path: Path,
    rms_path: Path,
    *,
    input_lufs: float,
    applied_gain_db: float,
    output_lufs: float,
) -> dict[str, object]:
    stat = source.stat()
    return {
        "source_path": str(source),
        "source_size": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
        "duration_sec": media_info.duration_sec,
        "wav_path": str(wav_path),
        "rms_path": str(rms_path),
        "norm_version": NORM_VERSION,
        "input_lufs": input_lufs,
        "applied_gain_db": applied_gain_db,
        "output_lufs": output_lufs,
        "created_at": datetime.now(UTC).isoformat(),
    }


def _analysis_cache_valid(
    source: Path,
    work_dir: Path,
    wav_path: Path,
    rms_path: Path,
    media_path: Path,
    analysis_path: Path,
    cache_path: Path,
) -> bool:
    if not all(
        path.is_file()
        for path in (wav_path, rms_path, media_path, analysis_path)
    ):
        return False
    if wav_path.stat().st_size <= 0 or rms_path.stat().st_size <= 0:
        return False
    try:
        payload = json.loads(analysis_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    stat = source.stat()
    return (
        payload.get("source_path") == str(source)
        and payload.get("source_size") == stat.st_size
        and payload.get("source_mtime_ns") == stat.st_mtime_ns
        and payload.get("wav_path") == str(wav_path)
        and payload.get("rms_path") == str(rms_path)
        and payload.get("norm_version") == NORM_VERSION
        and cache_path.parent == work_dir
    )


def ensure_analysis_assets(
    video_path: str | Path,
    work_dir: str | Path,
    *,
    force: bool = False,
) -> AnalysisAssets:
    source = Path(video_path).resolve()
    work = Path(work_dir).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")
    work.mkdir(parents=True, exist_ok=True)

    wav_path = work / "analysis_16k.wav"
    rms_path = work / "rms_10ms.npy"
    media_path = work / "media.json"
    analysis_path = work / "analysis.json"
    cache_path = work / "analysis_cache.json"

    if not force and _analysis_cache_valid(
        source,
        work,
        wav_path,
        rms_path,
        media_path,
        analysis_path,
        cache_path,
    ):
        media_info = MediaInfo.model_validate_json(
            media_path.read_text(encoding="utf-8-sig")
        )
        try:
            cached_payload = json.loads(
                analysis_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, json.JSONDecodeError):
            cached_payload = {}
        return AnalysisAssets(
            media=media_info,
            wav_path=wav_path,
            rms_path=rms_path,
            analysis_json=analysis_path,
            cached=True,
            input_lufs=float(cached_payload.get("input_lufs", 0.0) or 0.0),
            applied_gain_db=float(
                cached_payload.get("applied_gain_db", 0.0) or 0.0
            ),
            output_lufs=float(cached_payload.get("output_lufs", 0.0) or 0.0),
            norm_version=str(
                cached_payload.get("norm_version", NORM_VERSION)
            ),
        )

    media_info = probe_media(source)
    _write_json_atomic(media_path, media_info.model_dump(mode="json"))
    raw_wav = work / f".analysis_16k.{uuid4().hex}.raw.wav"
    try:
        extract_analysis_wav(
            source,
            raw_wav,
            duration_sec=media_info.duration_sec,
        )
        metrics = normalize_analysis_wav_linear(raw_wav, wav_path)
    finally:
        raw_wav.unlink(missing_ok=True)

    source_gain_db = metrics["applied_gain_db"]
    try:
        source_lufs, _ = measure_loudness_details(source)
        source_gain_db = max(-12.0, min(20.0, -16.0 - source_lufs))
    except Exception:
        source_gain_db = metrics["applied_gain_db"]
    metrics["applied_gain_db"] = source_gain_db
    media_info = media_info.model_copy(
        update={"applied_gain_db": source_gain_db}
    )
    _write_json_atomic(media_path, media_info.model_dump(mode="json"))

    rms = compute_rms_db_10ms(wav_path)
    np.save(rms_path, rms)
    payload = _analysis_cache_payload(
        source,
        media_info,
        wav_path,
        rms_path,
        input_lufs=metrics["input_lufs"],
        applied_gain_db=metrics["applied_gain_db"],
        output_lufs=metrics["output_lufs"],
    )
    _write_json_atomic(analysis_path, payload)
    _write_json_atomic(cache_path, payload)
    return AnalysisAssets(
        media=media_info,
        wav_path=wav_path,
        rms_path=rms_path,
        analysis_json=analysis_path,
        cached=False,
        input_lufs=metrics["input_lufs"],
        applied_gain_db=metrics["applied_gain_db"],
        output_lufs=metrics["output_lufs"],
        norm_version=NORM_VERSION,
    )


def load_wav_16k_float32(wav_path: str | Path) -> np.ndarray:
    source = Path(wav_path)
    if not source.is_file():
        raise MediaError(f"wav file not found: {source}")
    with wave.open(str(source), "rb") as handle:
        channels = handle.getnchannels()
        sample_width = handle.getsampwidth()
        rate = handle.getframerate()
    if channels != 1 or sample_width != 2 or rate != 16000:
        raise MediaError(
            "analysis wav must be mono 16-bit PCM at 16000 Hz "
            f"(got channels={channels}, width={sample_width}, rate={rate})"
        )
    try:
        samples, _rate = _core_read_wav_mono_float32(source)
    except (CoreMediaError, ValueError, OSError) as exc:
        raise MediaError(str(exc)) from exc
    return np.ascontiguousarray(samples.astype(np.float32))


def register_windows_cuda_dlls() -> list[str]:
    if sys.platform != "win32":
        return []

    directories: list[str] = []
    for package_name in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(package_name)
        except (ImportError, ModuleNotFoundError):
            continue
        if spec is None or not spec.submodule_search_locations:
            continue
        for location in spec.submodule_search_locations:
            bin_dir = Path(location) / "bin"
            if not bin_dir.is_dir():
                continue
            resolved = str(bin_dir.resolve())
            if resolved in directories:
                continue
            directories.append(resolved)
            if resolved in _REGISTERED_DLL_DIRS:
                continue
            _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(resolved))
            os.environ["PATH"] = resolved + os.pathsep + os.environ.get("PATH", "")
            _REGISTERED_DLL_DIRS.add(resolved)
    return directories


def _as_float(value: object, default: float = 0.0) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _as_int(value: object, default: int = 0) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _audio_duration_samples(
    audio: dict[str, object] | None,
    sample_rate: int,
) -> int:
    if audio is None:
        return 0
    duration_ts = _as_int(audio.get("duration_ts"))
    if (
        str(audio.get("time_base", "")) == f"1/{sample_rate}"
        and duration_ts > 0
    ):
        return duration_ts
    duration = _as_float(audio.get("duration"))
    if duration > 0:
        return int(round(duration * sample_rate))
    return 0


def _audio_nb_frames(
    audio: dict[str, object] | None,
    audio_duration_samples: int,
) -> int:
    if audio is None:
        return 0
    nb_frames = _as_int(audio.get("nb_frames"))
    if nb_frames > 0:
        return nb_frames
    if audio_duration_samples > 0:
        return max(1, audio_duration_samples // 1024)
    return 0


def _sample_gray_frames_cv2(
    source: Path,
    start_sec: float,
    end_sec: float,
    sample_count: int,
) -> list[np.ndarray] | None:
    """Sample gap frames with one OpenCV capture (seek by timestamp)."""
    try:
        import cv2
    except ImportError:
        return None
    capture: Any = None
    frames: list[np.ndarray] = []
    try:
        capture = cv2.VideoCapture(str(source))
        is_opened = getattr(capture, "isOpened", None)
        if not callable(is_opened) or not is_opened():
            return None
        for fraction in np.linspace(0.15, 0.85, sample_count):
            sample_sec = start_sec + (end_sec - start_sec) * float(fraction)
            capture.set(cv2.CAP_PROP_POS_MSEC, max(0.0, sample_sec) * 1000.0)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            if getattr(frame, "ndim", 2) >= 3:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            else:
                gray = frame
            resized = cv2.resize(
                gray,
                (160, 90),
                interpolation=cv2.INTER_AREA,
            )
            frames.append(np.asarray(resized, dtype=np.uint8))
        return frames
    except Exception:  # noqa: BLE001 - optional OpenCV falls back to FFmpeg
        return frames
    finally:
        if capture is not None:
            release = getattr(capture, "release", None)
            if callable(release):
                try:
                    release()
                except Exception:  # noqa: BLE001 - handle cleanup best effort
                    pass


def _sample_gray_frames_ffmpeg(
    source: Path,
    start_sec: float,
    end_sec: float,
    sample_count: int,
) -> list[np.ndarray]:
    """Legacy FFmpeg fallback sampling 160x90 gray frames."""
    frames: list[np.ndarray] = []
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="vf-cut-gap-") as temp:
            for index, fraction in enumerate(
                np.linspace(0.15, 0.85, sample_count)
            ):
                sample_sec = start_sec + (end_sec - start_sec) * float(
                    fraction
                )
                frame_path = Path(temp) / f"frame_{index:02d}.gray"
                try:
                    run_ffmpeg_safe(
                        [
                            ffmpeg,
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-ss",
                            f"{sample_sec:.3f}",
                            "-i",
                            str(source),
                            "-frames:v",
                            "1",
                            "-an",
                            "-vf",
                            "scale=160:90,format=gray",
                            "-f",
                            "rawvideo",
                            "-y",
                            str(frame_path),
                        ],
                        timeout=10,
                        stage="gap_visual",
                    )
                except MediaError:
                    continue
                data = frame_path.read_bytes()
                if len(data) != 160 * 90:
                    continue
                frames.append(
                    np.frombuffer(data, dtype=np.uint8).reshape(90, 160)
                )
    except Exception:
        return []
    return frames


def probe_gap_visual_motion(
    video_path: str | Path,
    start_sec: float,
    end_sec: float,
    *,
    samples: int = 5,
) -> tuple[float | None, Literal["static_pause", "active_visual_broll", "unchecked"]]:
    """Classify a long gap as static pause or active visual B-roll.

    Five 160x90 gray frames are extracted at 15%..85% of the gap. The mean
    absolute difference between consecutive frames is measured on 0..255.
    """
    source = Path(video_path)
    if not source.is_file() or end_sec <= start_sec:
        return None, "unchecked"

    sample_count = max(2, int(samples))
    frames = _sample_gray_frames_cv2(
        source,
        start_sec,
        end_sec,
        sample_count,
    )
    if frames is None or len(frames) < 2:
        frames = _sample_gray_frames_ffmpeg(
            source,
            start_sec,
            end_sec,
            sample_count,
        )
    if len(frames) < 2:
        return None, "unchecked"
    stacked = np.stack(frames).astype(np.float64)
    score = float(np.mean(np.abs(np.diff(stacked, axis=0))))
    kind: Literal["static_pause", "active_visual_broll"]
    if score < 2.0:
        kind = "static_pause"
    else:
        kind = "active_visual_broll"
    return round(score, 3), kind


def _probe_stream_extras(
    source: Path,
    core_probe: object,
) -> tuple[dict[str, object], dict[str, object] | None]:
    """Re-read ffprobe streams for fields ``MediaProbe`` does not carry.

    Preserves ``video_start_time_sec``/``audio_start_time_sec`` and the
    audio duration/nb_frames metadata that ``MediaInfo`` requires,
    while the main probe itself is delegated to ``vf_core``.
    """
    ffprobe = find_ffprobe()
    completed = _run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(source),
        ],
        timeout=60,
        stage="ffprobe",
    )
    payload = json.loads(completed.stdout)
    streams = payload.get("streams", []) if isinstance(payload, dict) else []
    if not isinstance(streams, list):
        streams = []

    def _pick(kind: str, index: int) -> dict[str, object] | None:
        by_index = {
            _as_int(stream.get("index"), -1): stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == kind
        }
        if index in by_index:
            return by_index[index]
        for stream in streams:
            if not isinstance(stream, dict) or stream.get("codec_type") != kind:
                continue
            if kind == "video" and stream.get("disposition", {}).get(
                "attached_pic", 0
            ):
                continue
            return stream
        return None

    video = _pick(
        "video", int(getattr(core_probe, "video_stream_index", -1))
    )
    audio = _pick(
        "audio", int(getattr(core_probe, "audio_stream_index", -1))
    )
    return (video or {}), audio


def _core_probe_has_stream_extras(core_probe: object) -> bool:
    fields = (
        "video_start_time_sec",
        "audio_start_time_sec",
        "audio_duration_samples",
        "audio_nb_frames",
    )
    if not all(hasattr(core_probe, field) for field in fields):
        return False
    fields_set = getattr(core_probe, "model_fields_set", None)
    if isinstance(fields_set, (set, frozenset)):
        return all(field in fields_set for field in fields)
    return True


def probe_media(path: str | Path) -> MediaInfo:
    source = Path(path).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")
    try:
        core_probe = _core_probe_media(source)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    if not core_probe.has_video or core_probe.width <= 0 or core_probe.height <= 0:
        raise MediaError(f"no video stream found in {source}")
    sample_rate = core_probe.sample_rate or 48000
    if _core_probe_has_stream_extras(core_probe):
        video_start_time_sec = _as_float(
            getattr(core_probe, "video_start_time_sec", 0.0),
            0.0,
        )
        audio_start_time_sec = _as_float(
            getattr(core_probe, "audio_start_time_sec", 0.0),
            0.0,
        )
        audio_samples = max(
            0,
            _as_int(getattr(core_probe, "audio_duration_samples", 0), 0),
        )
        audio_nb_frames = max(
            0,
            _as_int(getattr(core_probe, "audio_nb_frames", 0), 0),
        )
    else:
        video, audio = _probe_stream_extras(source, core_probe)
        video_start_time_sec = _as_float(video.get("start_time"), 0.0)
        audio_start_time_sec = (
            _as_float(audio.get("start_time"), 0.0)
            if audio is not None
            else 0.0
        )
        audio_samples = _audio_duration_samples(audio, sample_rate)
        audio_nb_frames = _audio_nb_frames(audio, audio_samples)
    return MediaInfo(
        path=core_probe.path,
        duration_sec=core_probe.duration_sec,
        width=core_probe.width,
        height=core_probe.height,
        fps_num=core_probe.fps_num,
        fps_den=core_probe.fps_den,
        sample_rate=sample_rate,
        channels=core_probe.channels,
        total_frames=core_probe.total_frames,
        has_audio=core_probe.has_audio,
        bit_rate=core_probe.bit_rate,
        audio_duration_samples=audio_samples,
        audio_nb_frames=audio_nb_frames,
        video_stream_index=(
            core_probe.video_stream_index
            if core_probe.video_stream_index >= 0
            else 0
        ),
        audio_stream_index=(
            core_probe.audio_stream_index
            if core_probe.audio_stream_index >= 0
            else 1
        ),
        video_start_time_sec=video_start_time_sec,
        audio_start_time_sec=audio_start_time_sec,
    )


def extract_analysis_wav(
    video_path: str | Path,
    output_path: str | Path,
    *,
    duration_sec: float | None = None,
) -> Path:
    source = Path(video_path).resolve()
    output = Path(output_path).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)

    if duration_sec is None:
        duration_sec = probe_media(source).duration_sec
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp{output.suffix}")
    ffmpeg = find_ffmpeg()
    try:
        _run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-threads",
                "0",
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-vn",
                "-sn",
                "-dn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(temporary),
            ],
            timeout=_ffmpeg_timeout(duration_sec),
        )
        if not temporary.is_file():
            raise MediaError(f"analysis wav was not created: {temporary}")
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


def compute_rms_db_10ms(
    wav_path: str | Path,
    *,
    window_ms: int = 10,
    sample_rate: int | None = None,
) -> np.ndarray:
    if window_ms <= 0:
        raise ValueError("window_ms must be positive")

    source = Path(wav_path)
    if not source.is_file():
        raise MediaError(f"wav file not found: {source}")

    with wave.open(str(source), "rb") as handle:
        channels = handle.getnchannels()
        sample_width = handle.getsampwidth()
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())

    if sample_width != 2:
        raise MediaError("RMS analysis expects 16-bit PCM")
    if sample_rate is not None and rate != sample_rate:
        raise MediaError(f"expected {sample_rate} Hz, got {rate} Hz")

    bytes_per_frame = 2 * channels
    raw = raw[: len(raw) - (len(raw) % bytes_per_frame)]
    samples = np.frombuffer(raw, dtype="<i2")
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    samples = samples.astype(np.float64)

    window = max(1, int(round(rate * window_ms / 1000.0)))
    usable = (len(samples) // window) * window
    if usable == 0:
        return np.empty(0, dtype=np.float64)

    blocks = samples[:usable].reshape(-1, window)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1))
    db = 20.0 * np.log10(np.maximum(rms, 1e-9) / 32768.0)
    return np.maximum(db, -80.0)


def find_rms_valley_between(
    rms_db: np.ndarray,
    start_sec: float,
    end_sec: float,
    *,
    min_margin_sec: float = 0.06,
) -> RmsValleySplit:
    """Delegate valley detection to the acoustic plateau-midpoint helper."""
    valley = find_valley_midpoint(
        rms_db,
        start_sec,
        end_sec,
        min_margin_sec=min_margin_sec,
    )
    return RmsValleySplit(
        split_sec=valley.split_sec,
        valley_db=valley.valley_db,
        contrast_db=valley.contrast_db,
        safe_to_cut=valley.safe_to_cut,
        duration_ms=valley.duration_ms,
    )


def _short_reason(error: BaseException, limit: int = 300) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def probe_nvenc() -> NvencProbe:
    try:
        core_probe = _core_probe_nvenc()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    return NvencProbe(
        available=core_probe.available,
        encoder=core_probe.encoder,
        aq=core_probe.aq,
        reason=core_probe.reason,
    )


def nvenc_args(
    probe: NvencProbe,
    *,
    quality: Literal["preview", "final"] = "preview",
    preset: str | None = None,
    cq: int | None = None,
) -> list[str]:
    core_probe = _CoreNvencProbe(
        available=probe.available,
        encoder=probe.encoder,
        aq=probe.aq,
        reason=probe.reason,
    )
    return _core_nvenc_args(
        core_probe,
        quality=quality,
        preset=preset or "",
        cq=cq if quality == "preview" else None,
    )


def _extract_last_json(text: str) -> dict[str, object]:
    try:
        return _core_extract_last_json(text)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _measure_loudness_payload(
    path: Path,
    *,
    target_lufs: float,
    true_peak: float,
    lra: float,
) -> dict[str, object]:
    try:
        return _core_measure_payload(
            Path(path),
            target_lufs=target_lufs,
            true_peak=true_peak,
            lra=lra,
        )
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def measure_loudness_details(
    path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    lra: float = 9.0,
) -> tuple[float, float]:
    payload = _measure_loudness_payload(
        Path(path),
        target_lufs=target_lufs,
        true_peak=true_peak,
        lra=lra,
    )
    return float(payload["input_i"]), float(payload["input_tp"])


def measure_loudness(
    path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    lra: float = 9.0,
) -> float:
    try:
        integrated, _tp = _core_measure_loudness(Path(path))
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    return float(integrated)


def normalize_analysis_wav_linear(
    raw_wav: str | Path,
    out_wav: str | Path,
    *,
    target_lufs: float = -16.0,
) -> dict[str, float]:
    """Apply a constant linear gain (no pumping) to the analysis WAV."""
    source = Path(raw_wav)
    output = Path(out_wav)
    if not source.is_file():
        raise MediaError(f"analysis wav not found: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)

    input_lufs, _ = measure_loudness_details(
        source,
        target_lufs=target_lufs,
    )
    gain_db = max(-12.0, min(20.0, target_lufs - input_lufs))
    ffmpeg = find_ffmpeg()
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp{output.suffix}")
    try:
        _run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-af",
                (
                    f"volume={gain_db:.2f}dB,"
                    "alimiter=limit=0.841395:level=false,"
                    "aresample=16000"
                ),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(temporary),
            ],
            timeout=_ffmpeg_timeout(source.stat().st_size / 32_000.0),
            stage="normalize_analysis",
        )
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)

    output_lufs, _ = measure_loudness_details(
        output,
        target_lufs=target_lufs,
    )
    return {
        "input_lufs": input_lufs,
        "applied_gain_db": gain_db,
        "output_lufs": output_lufs,
    }


def normalize_loudness_single_pass(
    source_path: str | Path,
    output_path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    lra: float = 11.0,
) -> float:
    source = Path(source_path)
    output = Path(output_path)
    if not source.is_file():
        raise MediaError(f"source wav not found: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_ffmpeg()
    corrected_path: Path | None = None
    try:
        temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp{output.suffix}")
        _run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-af",
                (
                    f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}"
                    ":linear=false,aresample=48000"
                ),
                "-c:a",
                "pcm_s24le",
                "-ar",
                "48000",
                str(temporary),
            ],
            timeout=_ffmpeg_timeout(source.stat().st_size / 96_000.0),
        )

        measured = measure_loudness(
            temporary,
            target_lufs=target_lufs,
            true_peak=true_peak,
            lra=lra,
        )
        correction = target_lufs - measured
        if abs(correction) > 1.0:
            corrected = output.with_name(f".{output.stem}.{uuid4().hex}.corrected{output.suffix}")
            corrected_path = corrected
            _run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(temporary),
                    "-af",
                    f"volume={correction:.3f}dB,aresample=48000",
                    "-c:a",
                    "pcm_s24le",
                    "-ar",
                    "48000",
                    str(corrected),
                ],
                timeout=_ffmpeg_timeout(source.stat().st_size / 96_000.0),
            )
            temporary.unlink(missing_ok=True)
            temporary = corrected
            measured = measure_loudness(
                temporary,
                target_lufs=target_lufs,
                true_peak=true_peak,
                lra=lra,
            )

        os.replace(temporary, output)
        return measured
    finally:
        temporary.unlink(missing_ok=True)
        if corrected_path is not None:
            corrected_path.unlink(missing_ok=True)


def normalize_loudness_2pass(
    source_path: str | Path,
    output_path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -2.0,
    lra: float = 9.0,
) -> float:
    source = Path(source_path)
    output = Path(output_path)
    if not source.is_file():
        raise MediaError(f"source wav not found: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = _core_normalize_loudness_2pass(
            source,
            output,
            target_lufs=target_lufs,
            true_peak_dbtp=true_peak,
            sample_rate=48000,
        )
        measured = float(result["output_lufs"])
        if abs(target_lufs - measured) > 0.7:
            measured = measure_loudness(
                output,
                target_lufs=target_lufs,
                true_peak=true_peak,
                lra=lra,
            )
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    return measured
