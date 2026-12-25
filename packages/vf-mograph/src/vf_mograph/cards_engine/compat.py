"""Local compatibility primitives for the migrated card engine."""

from __future__ import annotations

import base64
import contextlib
import io
import mimetypes
import os
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from vf_core.ffmpeg import (
    find_ffmpeg,
    kill_process_tree,
    probe_media,
    probe_webm_has_alpha,
)

from ..models import MotionRenderError

VideoEncoder = Literal["auto", "h264_nvenc", "libx264"]
AlphaFormat = Literal["webm", "mov"]
KenBurnsMotion = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "diagonal_kb",
    "zoom_in_slow",
    "zoom_out_slow",
    "diagonal_tl_br",
    "diagonal_br_tl",
    "pan_up",
    "pan_down",
    "static",
]
VideoLookEffect = Literal[
    "none",
    "cinematic_warm",
    "cinematic_cool",
    "noir_bw",
    "high_contrast",
    "vignette",
    "tech_cyan",
]
VideoTransitionEffect = Literal["none", "fade_in", "fade_out", "fade_in_out"]
ViewportMode = Literal["desktop", "mobile", "tablet"]


class MediaProcessingError(RuntimeError):
    """Media processing failure raised by the card engine."""


class OperationCancelledError(RuntimeError):
    """Cooperative cancellation signal."""


def check_cancelled(
    cancel_event: threading.Event | None,
    stage: str = "",
) -> None:
    if cancel_event is not None and cancel_event.is_set():
        suffix = f" ({stage})" if stage else ""
        raise OperationCancelledError(f"operação cancelada pelo usuário{suffix}")


class MediaInfo(BaseModel):
    """Metadata returned by card/site renders."""

    model_config = ConfigDict(extra="allow")

    duration_sec: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    has_audio: bool = False
    has_alpha: bool = False
    path: str = ""
    video_codec: str = ""
    pix_fmt: str = ""
    total_frames: int = 0


class HtmlTemplateRecord(BaseModel):
    """Minimal template record used for schema inspection."""

    model_config = ConfigDict(extra="ignore")

    id: int = -1
    slug: str = ""
    name: str = ""
    description: str = ""
    file_path: Path = Path(".")
    sample_data: dict[str, object] = Field(default_factory=dict)
    default_duration_sec: float = 5.0
    tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def write_bytes_atomic(path: Path, data: bytes) -> Path:
    """Write bytes atomically via a temporary file in the same directory."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / f".{target.name}.{uuid4().hex}.tmp"
    try:
        temporary.write_bytes(data)
        os.replace(temporary, target)
        return target
    finally:
        temporary.unlink(missing_ok=True)


def log_event(*_args: Any, **_kwargs: Any) -> None:
    """No-op structured logging shim for the isolated card engine."""


def _data_uri_for_local(path: Path) -> str:
    mime, _encoding = mimetypes.guess_type(str(path))
    if mime is None or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def download_image_as_data_uri(
    url: str,
    max_bytes: int = 10 * 1024 * 1024,
) -> str | None:
    """Download an image as a data URI or return None on failure."""
    candidate = str(url or "").strip()
    if not candidate:
        return None
    if candidate.startswith("data:"):
        return candidate
    if not candidate.startswith(("http://", "https://")):
        local = Path(candidate)
        if not local.is_file():
            return None
        try:
            if local.stat().st_size > int(max_bytes):
                return None
        except OSError:
            return None
        return _data_uri_for_local(local)
    try:
        request = urllib.request.Request(
            candidate,
            headers={"User-Agent": "Mozilla/5.0 (vf-mograph)"},
        )
        with urllib.request.urlopen(request, timeout=10.0) as response:
            geturl = getattr(response, "geturl", None)
            if callable(geturl):
                final_url = str(geturl() or "").strip().lower()
            else:
                final_url = candidate.lower()
            if not final_url.startswith(("http://", "https://")):
                return None
            content_type = str(response.headers.get("Content-Type", ""))
            mime = content_type.split(";")[0].strip().lower()
            if not mime.startswith("image/"):
                return None
            data = response.read(int(max_bytes) + 1)
    except (
        urllib.error.URLError,
        OSError,
        TimeoutError,
        ValueError,
    ):
        return None
    if not data or len(data) > int(max_bytes):
        return None
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


@lru_cache(maxsize=4)
def _vp9_encoder_available(executable: str) -> bool:
    try:
        completed = subprocess.run(
            [executable, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    combined = f"{completed.stdout}\n{completed.stderr}"
    return completed.returncode == 0 and "libvpx-vp9" in combined


def require_vp9_encoder(ffmpeg: str | None = None) -> None:
    """Fail closed when the FFmpeg build lacks libvpx-vp9."""
    executable = ffmpeg or find_ffmpeg()
    if _vp9_encoder_available(executable):
        return
    raise MotionRenderError(
        "vp9_encoder_missing",
        "libvpx-vp9 encoder is not available in this FFmpeg build",
    )


def _encode_args(
    *,
    alpha: bool,
    alpha_format: AlphaFormat,
    encoder: VideoEncoder,
) -> list[str]:
    if not alpha:
        codec = "h264_nvenc" if encoder == "h264_nvenc" else "libx264"
        args = ["-an", "-c:v", codec]
        if codec == "libx264":
            args += ["-preset", "ultrafast"]
        args += [
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
        return args
    if alpha_format == "webm":
        return [
            "-an",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-lag-in-frames",
            "0",
            "-row-mt",
            "1",
            "-cpu-used",
            "4",
            "-deadline",
            "good",
            "-b:v",
            "0",
            "-crf",
            "24",
        ]
    return [
        "-an",
        "-c:v",
        "prores_ks",
        "-profile:v",
        "4444",
        "-pix_fmt",
        "yuva444p10le",
    ]


def _read_tail(handle: Any, limit: int = 2000) -> str:
    try:
        handle.seek(0)
        payload = handle.read()
    except OSError:
        return ""
    if isinstance(payload, bytes):
        return payload.decode("utf-8", errors="replace")[-limit:]
    return str(payload)[-limit:]


def _probe_media_info(
    destination: Path,
    *,
    alpha: bool,
    alpha_format: AlphaFormat,
) -> MediaInfo:
    probe = probe_media(destination)
    fps = float(probe.fps_num) / float(probe.fps_den) if probe.fps_den else 0.0
    has_alpha = bool(
        alpha and (probe_webm_has_alpha(destination) if alpha_format == "webm" else True)
    )
    return MediaInfo(
        duration_sec=float(probe.duration_sec),
        width=int(probe.width or probe.display_width),
        height=int(probe.height or probe.display_height),
        fps=fps,
        has_audio=bool(probe.has_audio),
        has_alpha=has_alpha,
        path=str(destination),
        video_codec=str(probe.video_codec),
        pix_fmt=str(probe.pix_fmt),
        total_frames=int(probe.total_frames),
    )


def _png_frame_has_visible_pixels(frame: bytes) -> bool:
    """True when a PNG frame has at least one pixel with alpha > 0."""
    try:
        with Image.open(io.BytesIO(frame)) as image:
            if image.width <= 0 or image.height <= 0:
                return False
            if "A" in image.getbands():
                _min_alpha, max_alpha = image.getchannel("A").getextrema()
                return int(max_alpha) > 0
            if image.mode == "P" and "transparency" in image.info:
                rgba = image.convert("RGBA")
                _min_alpha, max_alpha = rgba.getchannel("A").getextrema()
                return int(max_alpha) > 0
            return True
    except OSError as exc:
        raise MediaProcessingError("frame PNG inválido") from exc


def _stop_png_encoder_process(
    process: subprocess.Popen[bytes] | None,
) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        kill_process_tree(process)
    except AttributeError:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            process.kill()
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        process.wait(timeout=5)


def encode_png_stream(
    frames: Iterable[bytes],
    output_path: Path,
    fps: int = 30,
    alpha: bool = False,
    alpha_format: AlphaFormat = "webm",
    encoder: VideoEncoder = "auto",
) -> MediaInfo:
    """Encode PNG frames to MP4 or verified alpha WebM/MOV."""
    destination = Path(output_path)
    if fps <= 0:
        raise ValueError("fps deve ser > 0")
    if alpha_format not in ("webm", "mov"):
        raise ValueError(f"alpha_format inválido: {alpha_format!r}")
    ffmpeg = find_ffmpeg()
    if alpha and alpha_format == "webm":
        require_vp9_encoder(ffmpeg)
    destination.parent.mkdir(parents=True, exist_ok=True)
    suffix = (
        ".webm"
        if alpha and alpha_format == "webm"
        else ".mov"
        if alpha and alpha_format == "mov"
        else destination.suffix or ".mp4"
    )
    tmp_path = destination.parent / (f".{destination.stem}.{uuid4().hex}.tmp{suffix}")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-framerate",
        str(int(fps)),
        "-i",
        "-",
        *_encode_args(
            alpha=alpha,
            alpha_format=alpha_format,
            encoder=encoder,
        ),
        str(tmp_path),
    ]
    with tempfile.TemporaryFile() as stderr_file:
        proc: subprocess.Popen[bytes] | None = None
        frame_count = 0
        visible_frame_found = not alpha
        try:
            popen_kwargs: dict[str, Any] = {
                "stdin": subprocess.PIPE,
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
            proc = subprocess.Popen(cmd, **popen_kwargs)
            assert proc.stdin is not None
            for frame in frames:
                if not frame:
                    raise ValueError("frame PNG vazio não é permitido")
                frame_bytes = bytes(frame)
                if not visible_frame_found and _png_frame_has_visible_pixels(
                    frame_bytes
                ):
                    visible_frame_found = True
                frame_count += 1
                try:
                    proc.stdin.write(frame_bytes)
                except BrokenPipeError as exc:
                    with contextlib.suppress(
                        OSError,
                        subprocess.SubprocessError,
                    ):
                        proc.stdin.close()
                    with contextlib.suppress(
                        OSError,
                        subprocess.SubprocessError,
                    ):
                        proc.wait(timeout=10)
                    detail = _read_tail(stderr_file)
                    message = "ffmpeg encerrou antes de receber todos os frames"
                    if detail.strip():
                        message = f"{message}: {detail}"
                    raise MediaProcessingError(message) from exc
            if alpha and not visible_frame_found:
                raise MotionRenderError(
                    "mograph_empty_overlay",
                    "PNG stream has no visible pixels (alpha > 0); "
                    "refusing to encode an empty alpha WebM overlay",
                )
            try:
                proc.stdin.close()
            except BrokenPipeError as exc:
                with contextlib.suppress(
                    OSError,
                    subprocess.SubprocessError,
                ):
                    proc.wait(timeout=10)
                detail = _read_tail(stderr_file)
                message = "ffmpeg encerrou antes de receber todos os frames"
                if detail.strip():
                    message = f"{message}: {detail}"
                raise MediaProcessingError(message) from exc
            return_code = proc.wait(timeout=600)
            if frame_count == 0:
                raise ValueError("encode_png_stream recebeu 0 frames")
            if return_code != 0:
                detail = _read_tail(stderr_file)
                raise MediaProcessingError(f"ffmpeg falhou (exit {return_code}): {detail}")
        except BaseException as exc:
            _stop_png_encoder_process(proc)
            tmp_path.unlink(missing_ok=True)
            if isinstance(exc, subprocess.TimeoutExpired):
                raise MediaProcessingError(
                    "ffmpeg timeout ao codificar stream PNG"
                ) from exc
            raise
    try:
        if alpha and alpha_format == "webm":
            if not probe_webm_has_alpha(tmp_path):
                raise MotionRenderError(
                    "alpha_channel_missing",
                    f"encoded WebM has no verified alpha channel: {tmp_path}",
                )
        os.replace(tmp_path, destination)
    finally:
        tmp_path.unlink(missing_ok=True)
    return _probe_media_info(
        destination,
        alpha=alpha,
        alpha_format=alpha_format,
    )


__all__ = [
    "AlphaFormat",
    "HtmlTemplateRecord",
    "KenBurnsMotion",
    "MediaInfo",
    "MediaProcessingError",
    "OperationCancelledError",
    "VideoEncoder",
    "VideoLookEffect",
    "VideoTransitionEffect",
    "ViewportMode",
    "check_cancelled",
    "download_image_as_data_uri",
    "encode_png_stream",
    "log_event",
    "require_vp9_encoder",
    "write_bytes_atomic",
]
