"""Wrapper determinístico de ffmpeg/ffprobe (NVENC com fallback CPU)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from functools import cache
from io import BufferedIOBase
from pathlib import Path
from typing import Literal, cast
from uuid import uuid4

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict
from vf_core import ffmpeg as core_ffmpeg

VideoEncoder = Literal["auto", "h264_nvenc", "libx264"]
ResolvedEncoder = Literal["h264_nvenc", "libx264"]
AlphaFormat = Literal["webm", "mov"]
BinaryName = Literal["ffmpeg", "ffprobe"]
FitMode = Literal["auto", "cover", "blur_bg", "pad"]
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

WEB_NATIVE_VIDEO_SUFFIXES: frozenset[str] = frozenset({".mp4", ".webm"})

_FIT_MODES: tuple[str, ...] = ("auto", "cover", "blur_bg", "pad")
_KEN_BURNS_MOTIONS: tuple[str, ...] = (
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
)
_VIDEO_LOOK_EFFECTS: tuple[str, ...] = (
    "none",
    "cinematic_warm",
    "cinematic_cool",
    "noir_bw",
    "high_contrast",
    "vignette",
    "tech_cyan",
)
_VIDEO_TRANSITION_EFFECTS: tuple[str, ...] = (
    "none",
    "fade_in",
    "fade_out",
    "fade_in_out",
)
_VIDEO_LOOK_FILTERS: dict[str, tuple[str, ...]] = {
    "none": (),
    "cinematic_warm": (
        "eq=contrast=1.08:saturation=1.18:brightness=0.02",
        "colorbalance=rs=0.12:gs=0.04:bs=-0.08",
    ),
    "cinematic_cool": (
        "eq=contrast=1.06:saturation=0.92:brightness=-0.01",
        "colorbalance=rs=-0.06:gs=0.0:bs=0.10",
    ),
    "noir_bw": ("format=gray", "eq=contrast=1.25"),
    "high_contrast": ("eq=contrast=1.35:saturation=1.10",),
    "vignette": ("vignette=angle=PI/4",),
    "tech_cyan": (
        "eq=contrast=1.05:saturation=1.05",
        "colorbalance=gs=0.05:bs=0.15",
        "unsharp=5:5:0.6",
    ),
}

_ENCODER_LINE_RE = re.compile(r"^[VAS][A-Z.]{5}$")
_ALPHA_PIX_FMTS = frozenset(
    {
        "abgr",
        "argb",
        "bgra",
        "bgra64be",
        "bgra64le",
        "gbra",
        "gbrp10le",
        "rgba",
        "rgba64be",
        "rgba64le",
        "ya16be",
        "ya16le",
        "ya8",
        "yuva420p",
        "yuva422p",
        "yuva444p",
        "yuva444p10le",
        "yuva420p9le",
        "yuva420p10le",
        "yuva422p9le",
        "yuva422p10le",
        "yuva444p9le",
        "yuva444p12le",
    }
)


class FfmpegNotFoundError(RuntimeError):
    """Binário ffmpeg/ffprobe ausente no PATH."""


class EncoderUnavailableError(RuntimeError):
    """Encoder explicitamente solicitado indisponível."""


class MediaProcessingError(RuntimeError):
    """Falha ao processar mídia com ffmpeg/ffprobe."""


class MediaInfo(BaseModel):
    """Metadados de mídia obtidos via ffprobe."""

    model_config = ConfigDict(allow_inf_nan=False)

    duration_sec: float
    width: int
    height: int
    fps: float
    has_audio: bool
    has_alpha: bool


def require_binary(name: BinaryName) -> str:
    """Localiza um binário no PATH ou falha de forma explícita."""
    resolved = shutil.which(name)
    if resolved is None:
        raise FfmpegNotFoundError(
            f"binário obrigatório não encontrado no PATH: {name}. "
            f"Instale o FFmpeg (https://ffmpeg.org/download.html) e garanta "
            f"que '{name}' esteja no PATH."
        )
    return resolved


def stderr_tail(text: str, limit: int = 4000) -> str:
    cleaned = text.strip()
    return cleaned[-limit:] if len(cleaned) > limit else cleaned


def remove_partial(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


def _tmp_output_path(destination: Path) -> Path:
    """Arquivo temporário de saída no mesmo diretório do destino."""
    return destination.parent / f"{destination.stem}.tmp.{uuid4().hex}{destination.suffix}"


def run_ffmpeg(cmd: list[str], *, cleanup: Path | None = None) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=600,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        if cleanup is not None:
            remove_partial(cleanup)
        raise MediaProcessingError(f"falha ao executar {cmd[0]}: {exc}") from exc
    if result.returncode != 0:
        if cleanup is not None:
            remove_partial(cleanup)
        raise MediaProcessingError(
            f"{cmd[0]} falhou (exit {result.returncode}): "
            f"{stderr_tail(result.stderr)}"
        )
    return result


@cache
def list_ffmpeg_encoders() -> frozenset[str]:
    ffmpeg = require_binary("ffmpeg")
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=60,
    )
    if result.returncode != 0:
        raise MediaProcessingError(
            f"ffmpeg -encoders falhou: {stderr_tail(result.stderr)}"
        )
    encoders: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and _ENCODER_LINE_RE.match(parts[0]):
            encoders.add(parts[1])
    return frozenset(encoders)


@cache
def _nvenc_encode_works() -> bool:
    ffmpeg = require_binary("ffmpeg")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=64x64:d=0.04",
        "-c:v",
        "h264_nvenc",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def resolve_h264_encoder(
    preference: VideoEncoder,
) -> ResolvedEncoder:
    """Resolve o encoder H.264, testando NVENC real no modo ``auto``."""
    if preference == "libx264":
        return "libx264"
    if preference not in ("auto", "h264_nvenc"):
        raise ValueError(f"preferência de encoder inválida: {preference!r}")
    listed = "h264_nvenc" in list_ffmpeg_encoders()
    works = listed and _nvenc_encode_works()
    if preference == "h264_nvenc":
        if not works:
            raise EncoderUnavailableError(
                "encoder h264_nvenc solicitado, mas indisponível ou sem "
                "GPU/driver compatível (teste real de encode falhou)"
            )
        return "h264_nvenc"
    return "h264_nvenc" if works else "libx264"


def _h264_encode_args(resolved: ResolvedEncoder) -> list[str]:
    if resolved == "h264_nvenc":
        return [
            "-c:v",
            "h264_nvenc",
            "-rc",
            "vbr",
            "-cq",
            "19",
            "-b:v",
            "0",
            "-preset",
            "p4",
        ]
    return ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast"]


def _parse_frame_rate(value: object) -> float:
    if not isinstance(value, str) or not value:
        return 0.0
    numerator_text, slash, denominator_text = value.partition("/")
    try:
        numerator = float(numerator_text)
        denominator = float(denominator_text) if slash else 1.0
    except ValueError:
        return 0.0
    if denominator == 0:
        return 0.0
    return numerator / denominator


def _has_alpha_pix_fmt(pix_fmt: str) -> bool:
    fmt = pix_fmt.strip().lower()
    return fmt in _ALPHA_PIX_FMTS or fmt.startswith(("yuva", "rgba", "argb", "abgr"))


def probe_media(path: Path) -> MediaInfo:
    """Obtém duração, dimensões, fps, áudio e canal alfa via ffprobe."""
    media_path = Path(path)
    if not media_path.exists():
        raise FileNotFoundError(f"arquivo de mídia não encontrado: {media_path}")
    ffprobe = require_binary("ffprobe")
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=120,
    )
    if result.returncode != 0:
        raise MediaProcessingError(
            f"ffprobe falhou para {media_path}: {stderr_tail(result.stderr)}"
        )
    try:
        parsed: object = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaProcessingError(
            f"ffprobe retornou JSON inválido para {media_path}: {exc}"
        ) from exc
    if not isinstance(parsed, dict):
        raise MediaProcessingError(f"ffprobe retornou formato inesperado: {media_path}")
    data = cast("dict[str, object]", parsed)
    streams_obj = data.get("streams")
    if not isinstance(streams_obj, list):
        raise MediaProcessingError(f"ffprobe sem streams para {media_path}")
    video: dict[str, object] | None = None
    has_audio = False
    for stream_obj in streams_obj:
        if not isinstance(stream_obj, dict):
            continue
        stream = cast("dict[str, object]", stream_obj)
        codec_type = stream.get("codec_type")
        if codec_type == "video" and video is None:
            video = stream
        elif codec_type == "audio":
            has_audio = True
    if video is None:
        raise MediaProcessingError(f"nenhum stream de vídeo em {media_path}")

    width_obj = video.get("width")
    height_obj = video.get("height")
    width = int(width_obj) if isinstance(width_obj, (int, float)) else 0
    height = int(height_obj) if isinstance(height_obj, (int, float)) else 0
    if width <= 0 or height <= 0:
        raise MediaProcessingError(
            f"stream de vídeo sem dimensões válidas em {media_path}"
        )

    duration = 0.0
    format_obj = data.get("format")
    if isinstance(format_obj, dict):
        fmt = cast("dict[str, object]", format_obj)
        fmt_duration = fmt.get("duration")
        if isinstance(fmt_duration, str):
            try:
                duration = float(fmt_duration)
            except ValueError:
                duration = 0.0
    if duration <= 0:
        stream_duration = video.get("duration")
        if isinstance(stream_duration, str):
            try:
                duration = float(stream_duration)
            except ValueError:
                duration = 0.0

    fps = _parse_frame_rate(video.get("avg_frame_rate"))
    if fps <= 0:
        fps = _parse_frame_rate(video.get("r_frame_rate"))
    pix_fmt = video.get("pix_fmt")
    has_alpha = _has_alpha_pix_fmt(pix_fmt) if isinstance(pix_fmt, str) else False
    if not has_alpha:
        # WebM/VP9 sinaliza alpha via tag alpha_mode=1 (pix_fmt vem como yuv420p)
        tags_obj = video.get("tags")
        if isinstance(tags_obj, dict):
            tags = cast("dict[str, object]", tags_obj)
            if str(tags.get("alpha_mode", "")) == "1":
                has_alpha = True
    return MediaInfo(
        duration_sec=float(duration),
        width=width,
        height=height,
        fps=float(fps),
        has_audio=has_audio,
        has_alpha=has_alpha,
    )


def compute_sha256(path: Path) -> str:
    """SHA-256 do arquivo em chunks de 65536 bytes."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _video_look_filters(look_effect: VideoLookEffect) -> list[str]:
    """Filtros do look de cor (passada única); fail-closed se inválido."""
    if look_effect not in _VIDEO_LOOK_EFFECTS:
        raise ValueError(f"look_effect inválido: {look_effect!r}")
    return list(_VIDEO_LOOK_FILTERS[look_effect])


def _video_transition_filters(
    transition_effect: VideoTransitionEffect,
    duration_sec: float | None,
) -> list[str]:
    """Filtros de fade de entrada/saída; fail-closed se inválido.

    A duração do fade é ``min(0.4, duration/3)`` (mínimo 0.05s)
    para vídeos curtos nunca sobreporem entrada/saída.
    """
    if transition_effect not in _VIDEO_TRANSITION_EFFECTS:
        raise ValueError(f"transition_effect inválido: {transition_effect!r}")
    if transition_effect == "none":
        return []
    fade_duration = (
        0.4
        if duration_sec is None
        else min(0.4, max(0.05, float(duration_sec) / 3.0))
    )
    filters: list[str] = []
    if transition_effect in ("fade_in", "fade_in_out"):
        filters.append(f"fade=t=in:st=0:d={fade_duration:.3f}")
    if transition_effect in ("fade_out", "fade_in_out") and duration_sec is not None:
        fade_start = max(0.0, float(duration_sec) - fade_duration)
        filters.append(f"fade=t=out:st={fade_start:.3f}:d={fade_duration:.3f}")
    return filters


def _build_normalize_filter_args(
    filter_mode: FitMode,
    *,
    width: int,
    height: int,
    fps: int,
    effect_suffix: str,
) -> list[str]:
    if filter_mode == "blur_bg":
        filter_complex = (
            f"[0:v]fps={fps},split=2[a][b];"
            f"[a]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},gblur=sigma=20,eq=brightness=-0.3[bg];"
            f"[b]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
            + (f",{effect_suffix}" if effect_suffix else "")
            + "[v]"
        )
        return ["-filter_complex", filter_complex, "-map", "[v]"]
    if filter_mode == "cover":
        video_filter = (
            f"fps={fps},"
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}"
        )
    else:  # pad (legado)
        video_filter = (
            f"fps={fps},"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black"
        )
    if effect_suffix:
        video_filter = f"{video_filter},{effect_suffix}"
    return ["-vf", video_filter]


def normalize_video(
    input_path: Path,
    output_path: Path,
    encoder: VideoEncoder = "auto",
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    fit_mode: FitMode = "auto",
    start_sec: float | None = None,
    duration_sec: float | None = None,
    look_effect: VideoLookEffect = "none",
    transition_effect: VideoTransitionEffect = "none",
) -> MediaInfo:
    """Normaliza para ``width``x``height``/``fps`` sem áudio.

    ``fit_mode``: ``auto`` (cover ou blur_bg conforme o aspect da origem),
    ``cover`` (corta), ``blur_bg`` (fundo desfocado, sem barras pretas) ou
    ``pad`` (legado, barras pretas). ``start_sec``/``duration_sec`` opcionais
    fazem seek/limite na mesma passada (single-pass). Saída atômica.
    """
    source = Path(input_path)
    destination = Path(output_path)
    if width <= 0 or height <= 0 or fps <= 0:
        raise ValueError("width, height e fps devem ser > 0")
    if fit_mode not in _FIT_MODES:
        raise ValueError(f"fit_mode inválido: {fit_mode!r}")
    if start_sec is not None:
        start_value = float(start_sec)
        if not math.isfinite(start_value) or start_value < 0:
            raise ValueError("start_sec deve ser >= 0.0 quando informado")
    if duration_sec is not None:
        duration_value = float(duration_sec)
        if not math.isfinite(duration_value) or duration_value <= 0:
            raise ValueError("duration_sec deve ser > 0.0 quando informado")
    if not source.exists():
        raise FileNotFoundError(f"vídeo de entrada não encontrado: {source}")
    look_filters = _video_look_filters(look_effect)
    effective_duration = duration_sec
    if transition_effect in ("fade_out", "fade_in_out") and effective_duration is None:
        effective_duration = float(probe_media(source).duration_sec)
    transition_filters = _video_transition_filters(
        transition_effect, effective_duration
    )
    effect_suffix = ",".join([*look_filters, *transition_filters])
    resolved_fit: FitMode = fit_mode
    if fit_mode == "auto":
        src_info = probe_media(source)
        src_ratio = src_info.width / max(1, src_info.height)
        target_ratio = width / height
        resolved_fit = (
            "blur_bg" if abs(src_ratio - target_ratio) / target_ratio > 0.15 else "cover"
        )
    filter_args = _build_normalize_filter_args(
        resolved_fit, width=width, height=height, fps=fps,
        effect_suffix=effect_suffix,
    )
    ffmpeg = require_binary("ffmpeg")
    resolved = resolve_h264_encoder(encoder)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _tmp_output_path(destination)
    try:
        cmd = [ffmpeg, "-hide_banner", "-y"]
        if start_sec is not None:
            cmd += ["-ss", f"{float(start_sec):.6f}"]
        cmd += ["-i", str(source)]
        if duration_sec is not None:
            cmd += ["-t", f"{float(duration_sec):.6f}"]
        cmd += [
            "-an", *filter_args, *_h264_encode_args(resolved),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_path),
        ]
        run_ffmpeg(cmd, cleanup=tmp_path)
        os.replace(tmp_path, destination)
    finally:
        remove_partial(tmp_path)
    return probe_media(destination)


def extract_middle_frame(
    video_path: Path, output_png: Path, duration_sec: float | None = None
) -> Path:
    """Extrai 1 frame PNG em ``duration/2`` (fallback 0.0 se < 0.2s)."""
    source = Path(video_path)
    destination = Path(output_png)
    if duration_sec is not None:
        duration_value = float(duration_sec)
        if not math.isfinite(duration_value) or duration_value < 0:
            raise ValueError("duration_sec não pode ser negativo")
    if not source.exists():
        raise FileNotFoundError(f"vídeo não encontrado: {source}")
    if duration_sec is not None and float(duration_sec) > 0:
        effective_duration = float(duration_sec)
    else:
        effective_duration = float(probe_media(source).duration_sec)
    seek_sec = effective_duration / 2 if effective_duration >= 0.2 else 0.0
    ffmpeg = require_binary("ffmpeg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _tmp_output_path(destination)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-ss",
        f"{seek_sec:.6f}",
        "-i",
        str(source),
        "-frames:v",
        "1",
        str(tmp_path),
    ]
    try:
        run_ffmpeg(cmd, cleanup=tmp_path)
        os.replace(tmp_path, destination)
    finally:
        remove_partial(tmp_path)
    return destination


def extract_frames_from_video(
    video_path: Path,
    output_dir: Path,
    *,
    count: int = 4,
    timestamps: Sequence[float] | None = None,
) -> list[Path]:
    """Extrai ``count`` frames PNG em timestamps uniformes (ou explícitos)."""
    source = Path(video_path)
    destination_dir = Path(output_dir)
    if isinstance(count, bool) or not (1 <= int(count) <= 20):
        raise ValueError("count deve estar entre 1 e 20")
    points: list[float]
    if timestamps is not None:
        points = [float(value) for value in timestamps]
        if any(not math.isfinite(value) or value < 0.0 for value in points):
            raise ValueError("timestamps deve ser >= 0.0")
    if not source.exists():
        raise FileNotFoundError(f"vídeo não encontrado: {source}")
    if timestamps is None:
        info = probe_media(source)
        duration = float(info.duration_sec)
        fps = float(info.fps) if float(info.fps) > 0.0 else 30.0
        last_frame_ts = max(0.0, duration - 1.0 / fps)
        if duration < 0.2:
            points = [0.0]
        elif int(count) == 1:
            points = [min(duration * 0.5, last_frame_ts)]
        else:
            start = min(duration * 0.1, last_frame_ts)
            end = min(duration * 0.9, last_frame_ts)
            step = (end - start) / float(int(count) - 1)
            points = [start + step * index for index in range(int(count))]
    destination_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = require_binary("ffmpeg")
    results: list[Path] = []
    for index, timestamp in enumerate(points, start=1):
        destination = destination_dir / f"frame_{index:02d}.png"
        tmp_path = _tmp_output_path(destination)
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-ss",
            f"{timestamp:.6f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            str(tmp_path),
        ]
        try:
            run_ffmpeg(cmd, cleanup=tmp_path)
            os.replace(tmp_path, destination)
        finally:
            remove_partial(tmp_path)
        results.append(destination)
    return results


def _ken_burns_zoompan(
    motion: KenBurnsMotion,
    total_frames: int,
    increment: float,
    zoom_end: float,
) -> tuple[str, str, str]:
    """Expressões ``zoom``/``x``/``y`` determinísticas dos 5 motions."""
    denominator = str(max(1, int(total_frames) - 1))
    center_x = "iw/2-(iw/zoom/2)"
    center_y = "ih/2-(ih/zoom/2)"
    if motion == "zoom_in":
        return f"min(1+{increment:.10f}*on,{zoom_end:.10f})", center_x, center_y
    if motion == "zoom_out":
        return f"max({zoom_end:.10f}-{increment:.10f}*on,1.0000000000)", center_x, center_y
    if motion == "pan_left":
        return (
            f"{zoom_end:.10f}",
            f"(iw-iw/zoom)*(1-on/{denominator})",
            center_y,
        )
    if motion == "pan_right":
        return (
            f"{zoom_end:.10f}",
            f"(iw-iw/zoom)*(on/{denominator})",
            center_y,
        )
    if motion == "diagonal_kb":
        return (
            f"min(1+{increment:.10f}*on,{zoom_end:.10f})",
            f"(iw-iw/zoom)*(on/{denominator})",
            f"(ih-ih/zoom)*(on/{denominator})",
        )
    if motion == "zoom_in_slow":
        slow_cap = 1.0 + (zoom_end - 1.0) * 0.5
        return (
            f"min(1+{increment * 0.5:.10f}*on,{slow_cap:.10f})",
            center_x,
            center_y,
        )
    if motion == "zoom_out_slow":
        slow_start = 1.0 + (zoom_end - 1.0) * 0.5
        return (
            f"max({slow_start:.10f}-{increment * 0.5:.10f}*on,1.0000000000)",
            center_x,
            center_y,
        )
    if motion == "diagonal_tl_br":
        return (
            f"min(1+{increment:.10f}*on,{zoom_end:.10f})",
            f"(iw-iw/zoom)*(on/{denominator})",
            f"(ih-ih/zoom)*(on/{denominator})",
        )
    if motion == "diagonal_br_tl":
        return (
            f"min(1+{increment:.10f}*on,{zoom_end:.10f})",
            f"(iw-iw/zoom)*(1-on/{denominator})",
            f"(ih-ih/zoom)*(1-on/{denominator})",
        )
    if motion == "pan_up":
        return (
            f"{zoom_end:.10f}",
            center_x,
            f"(ih-ih/zoom)*(1-on/{denominator})",
        )
    if motion == "pan_down":
        return (
            f"{zoom_end:.10f}",
            center_x,
            f"(ih-ih/zoom)*(on/{denominator})",
        )
    if motion == "static":
        return "1.0000000000", "0", "0"
    raise ValueError(f"motion de Ken Burns inválido: {motion!r}")


def _prepare_oriented_image(
    source: Path,
    destination: Path,
) -> tuple[Path, int, int, Path | None]:
    temp_input: Path | None = None
    try:
        with Image.open(source) as image:
            image.load()
            orientation = 1
            try:
                orientation = int(image.getexif().get(274, 1) or 1)
            except Exception:
                orientation = 1
            oriented = ImageOps.exif_transpose(image)
            image_width = int(oriented.size[0])
            image_height = int(oriented.size[1])
            if orientation != 1:
                temp_input = (
                    destination.parent
                    / f".{destination.stem}.input.{uuid4().hex}.png"
                )
                oriented.save(temp_input, format="PNG")
    except Exception as exc:
        if temp_input is not None:
            remove_partial(temp_input)
        raise ValueError(
            f"imagem inválida ou ilegível: {source}: {exc}"
        ) from exc
    ffmpeg_input = temp_input if temp_input is not None else source
    return ffmpeg_input, image_width, image_height, temp_input


def image_to_ken_burns(
    image_path: Path,
    output_path: Path,
    duration_sec: float = 5.0,
    fps: int = 30,
    zoom_end: float = 1.12,
    min_width: int = 800,
    encoder: VideoEncoder = "auto",
    motion: KenBurnsMotion = "zoom_in",
    look_effect: VideoLookEffect = "none",
    transition_effect: VideoTransitionEffect = "none",
) -> MediaInfo:
    """Converte imagem estática em clipe Ken Burns 1920x1080 sem áudio."""
    source = Path(image_path)
    destination = Path(output_path)
    duration_value = float(duration_sec)
    zoom_end_value = float(zoom_end)
    if not math.isfinite(duration_value) or duration_value <= 0 or fps <= 0:
        raise ValueError("duration_sec e fps devem ser > 0")
    if not math.isfinite(zoom_end_value) or zoom_end_value < 1.0:
        raise ValueError("zoom_end deve ser >= 1.0")
    if motion not in _KEN_BURNS_MOTIONS:
        raise ValueError(f"motion de Ken Burns inválido: {motion!r}")
    if not source.exists():
        raise FileNotFoundError(f"imagem não encontrada: {source}")
    effect_filters = [
        *_video_look_filters(look_effect),
        *_video_transition_filters(transition_effect, float(duration_sec)),
    ]
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_output = _tmp_output_path(destination)
    temp_input: Path | None = None
    try:
        (
            ffmpeg_input,
            image_width,
            image_height,
            temp_input,
        ) = _prepare_oriented_image(source, destination)
        if image_width < min_width:
            raise ValueError(
                f"imagem com largura {image_width}px abaixo do mínimo "
                f"de {min_width}px: {source}"
            )
        if image_height <= 0:
            raise ValueError(f"imagem com altura inválida: {source}")
        ffmpeg = require_binary("ffmpeg")
        resolved = resolve_h264_encoder(encoder)
        total_frames = max(1, round(duration_sec * fps))
        increment = (
            (zoom_end - 1.0) / max(1, total_frames - 1) if zoom_end > 1.0 else 0.0
        )
        zoom_expr, x_expr, y_expr = _ken_burns_zoompan(
            motion, total_frames, increment, float(zoom_end)
        )
        video_filter = (
            "scale=1920:1080:force_original_aspect_ratio=increase,"
            "crop=1920:1080,"
            f"zoompan=z='{zoom_expr}':x='{x_expr}':y='{y_expr}'"
            f":d=1:s=1920x1080:fps={fps}"
        )
        if effect_filters:
            video_filter = f"{video_filter},{','.join(effect_filters)}"
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-loop",
            "1",
            "-framerate",
            str(fps),
            "-i",
            str(ffmpeg_input),
            "-vf",
            video_filter,
            "-t",
            f"{duration_sec:.6f}",
            "-an",
            *_h264_encode_args(resolved),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(tmp_output),
        ]
        run_ffmpeg(cmd, cleanup=tmp_output)
        os.replace(tmp_output, destination)
        return probe_media(destination)
    finally:
        remove_partial(tmp_output)
        if temp_input is not None:
            remove_partial(temp_input)


def _web_preview_target_dims(
    source_width: int, source_height: int, max_width: int, max_height: int
) -> tuple[int, int]:
    width = max(1, int(source_width))
    height = max(1, int(source_height))
    ratio = min(
        1.0,
        float(max_width) / float(width),
        float(max_height) / float(height),
    )
    target_width = max(2, (int(width * ratio) // 2) * 2)
    target_height = max(2, (int(height * ratio) // 2) * 2)
    return (target_width, target_height)


def build_web_preview_mp4(
    input_path: Path,
    output_path: Path,
    *,
    has_alpha: bool = False,
    max_width: int = 1280,
    max_height: int = 720,
    encoder: VideoEncoder = "auto",
) -> Path:
    """Gera proxy MP4 H.264 ``yuv420p`` reproduzível em navegadores (atômico)."""
    _ = encoder  # proxy sempre usa libx264 ultrafast (compatibilidade máxima)
    source = Path(input_path)
    destination = Path(output_path)
    if not source.exists():
        raise FileNotFoundError(f"vídeo de entrada não encontrado: {source}")
    if int(max_width) <= 0 or int(max_height) <= 0:
        raise ValueError("max_width e max_height devem ser > 0")
    src_info = probe_media(source)
    src_fps = round(float(src_info.fps), 3) if float(src_info.fps) > 0 else 30.0
    src_dur = float(src_info.duration_sec)
    out_w, out_h = _web_preview_target_dims(
        int(src_info.width), int(src_info.height), int(max_width), int(max_height)
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = require_binary("ffmpeg")
    tmp_path = _tmp_output_path(destination)
    cmd: list[str] = [ffmpeg, "-hide_banner", "-y"]
    if has_alpha:
        cmd += [
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x111827:s={out_w}x{out_h}:r={src_fps}",
            "-i",
            str(source),
            "-filter_complex",
            (
                f"[1:v]scale={out_w}:{out_h}:flags=lanczos,format=rgba[fg];"
                "[0:v][fg]overlay=shortest=1:eof_action=endall,"
                "format=yuv420p[v]"
            ),
            "-map",
            "[v]",
        ]
    else:
        cmd += [
            "-i",
            str(source),
            "-vf",
            f"scale={out_w}:{out_h}:flags=lanczos,format=yuv420p",
        ]
    cmd += [
        "-an",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-level:v",
        "4.1",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "ultrafast",
        "-crf",
        "22",
        "-movflags",
        "+faststart",
        "-x264-params",
        "cabac=1:8x8dct=1",
        str(tmp_path),
    ]
    try:
        run_ffmpeg(cmd, cleanup=tmp_path)
        try:
            out_info = probe_media(tmp_path)
        except Exception as exc:
            raise MediaProcessingError(
                f"falha ao validar preview gerado: {exc}"
            ) from exc
        min_duration = min(0.2, src_dur * 0.5)
        if (
            int(out_info.width) != out_w
            or int(out_info.height) != out_h
            or float(out_info.duration_sec) < min_duration
        ):
            raise MediaProcessingError(
                f"preview inválido: {out_info.width}x{out_info.height} "
                f"duração {out_info.duration_sec:.3f}s "
                f"(esperado {out_w}x{out_h}, >= {min_duration:.3f}s)"
            )
        os.replace(tmp_path, destination)
        return destination
    finally:
        remove_partial(tmp_path)


def compose_video_over_wallpaper(
    alpha_video: Path,
    wallpaper_image: Path,
    output_path: Path,
    *,
    encoder: VideoEncoder = "auto",
    width: int | None = None,
    height: int | None = None,
) -> MediaInfo:
    """Compõe vídeo alpha (.mov/.webm) sobre wallpaper em MP4 opaco atômico."""
    alpha_path = Path(alpha_video)
    wallpaper_path = Path(wallpaper_image)
    destination = Path(output_path)
    if not alpha_path.exists():
        raise FileNotFoundError(f"vídeo alpha não encontrado: {alpha_path}")
    if not wallpaper_path.exists():
        raise FileNotFoundError(f"wallpaper não encontrado: {wallpaper_path}")
    alpha_info = probe_media(alpha_path)
    out_w = int(width) if width is not None else int(alpha_info.width)
    out_h = int(height) if height is not None else int(alpha_info.height)
    if out_w <= 0 or out_h <= 0:
        raise ValueError("width e height devem ser > 0")
    destination.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = require_binary("ffmpeg")
    resolved = resolve_h264_encoder(encoder)
    tmp_path = _tmp_output_path(destination)
    filter_complex = (
        f"[0:v]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
        f"crop={out_w}:{out_h}[bg];"
        f"[1:v]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
        "format=rgba[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,format=yuv420p[v]"
    )
    cmd: list[str] = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-loop",
        "1",
        "-i",
        str(wallpaper_path),
        "-i",
        str(alpha_path),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-an",
        *_h264_encode_args(resolved),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]
    if float(alpha_info.duration_sec) > 0:
        cmd += ["-t", f"{float(alpha_info.duration_sec):.6f}"]
    cmd.append(str(tmp_path))
    try:
        run_ffmpeg(cmd, cleanup=tmp_path)
        os.replace(tmp_path, destination)
        return probe_media(destination)
    finally:
        remove_partial(tmp_path)


def _abort_process(proc: subprocess.Popen[bytes]) -> None:
    if proc.stdin is not None:
        with contextlib.suppress(BrokenPipeError, OSError):
            proc.stdin.close()
    core_ffmpeg.kill_process_tree(proc)
    with contextlib.suppress(subprocess.TimeoutExpired, OSError):
        proc.wait(timeout=5)


def _finish_process(proc: subprocess.Popen[bytes], timeout: float = 600) -> None:
    if proc.stdin is not None:
        with contextlib.suppress(BrokenPipeError, OSError):
            proc.stdin.close()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _abort_process(proc)


def _read_stderr_tail(handle: BufferedIOBase) -> str:
    try:
        handle.seek(0)
        content = handle.read()
    except OSError:
        return ""
    return stderr_tail(content.decode("utf-8", errors="replace"))


def encode_png_stream(
    frames: Iterable[bytes],
    output_path: Path,
    fps: int = 30,
    alpha: bool = False,
    alpha_format: AlphaFormat = "webm",
    encoder: VideoEncoder = "auto",
) -> MediaInfo:
    """Codifica frames PNG (iterável) via stdin para MP4/WebM/MOV."""
    destination = Path(output_path)
    if fps <= 0:
        raise ValueError("fps deve ser > 0")
    if alpha_format not in ("webm", "mov"):
        raise ValueError(f"alpha_format inválido: {alpha_format!r}")
    ffmpeg = require_binary("ffmpeg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _tmp_output_path(destination)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-framerate",
        str(fps),
        "-i",
        "-",
    ]
    if not alpha:
        cmd += [
            "-an",
            *_h264_encode_args(resolve_h264_encoder(encoder)),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    elif alpha_format == "webm":
        cmd += [
            "-an",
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
        ]
    else:
        cmd += [
            "-an",
            "-c:v",
            "prores_ks",
            "-profile:v",
            "4444",
            "-pix_fmt",
            "yuva444p10le",
        ]
    cmd.append(str(tmp_path))

    with tempfile.TemporaryFile() as stderr_file:
        proc: subprocess.Popen[bytes] | None = None
        frame_count = 0
        popen_kwargs: dict[str, object] = {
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
        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)
            assert proc.stdin is not None
            try:
                for frame in frames:
                    if not frame:
                        raise ValueError("frame PNG vazio não é permitido")
                    frame_count += 1
                    proc.stdin.write(bytes(frame))
            except ValueError:
                _abort_process(proc)
                remove_partial(tmp_path)
                raise
            except (BrokenPipeError, OSError) as exc:
                _abort_process(proc)
                remove_partial(tmp_path)
                raise MediaProcessingError(
                    f"falha ao enviar frames para ffmpeg: "
                    f"{_read_stderr_tail(stderr_file)}"
                ) from exc
            except BaseException:
                _abort_process(proc)
                remove_partial(tmp_path)
                raise
            _finish_process(proc)
            if frame_count == 0:
                remove_partial(tmp_path)
                raise ValueError("encode_png_stream recebeu 0 frames")
            if proc.returncode != 0:
                detail = _read_stderr_tail(stderr_file)
                remove_partial(tmp_path)
                raise MediaProcessingError(
                    f"ffmpeg falhou (exit {proc.returncode}): {detail}"
                )
        except (OSError, subprocess.TimeoutExpired) as exc:
            if proc is not None:
                _abort_process(proc)
            remove_partial(tmp_path)
            raise MediaProcessingError(
                f"falha ao executar ffmpeg: {exc}"
            ) from exc
    try:
        os.replace(tmp_path, destination)
    finally:
        remove_partial(tmp_path)
    return probe_media(destination)


__all__ = [
    "AlphaFormat",
    "BinaryName",
    "FitMode",
    "KenBurnsMotion",
    "EncoderUnavailableError",
    "FfmpegNotFoundError",
    "MediaInfo",
    "MediaProcessingError",
    "ResolvedEncoder",
    "VideoEncoder",
    "VideoLookEffect",
    "VideoTransitionEffect",
    "WEB_NATIVE_VIDEO_SUFFIXES",
    "build_web_preview_mp4",
    "compute_sha256",
    "encode_png_stream",
    "extract_middle_frame",
    "image_to_ken_burns",
    "list_ffmpeg_encoders",
    "normalize_video",
    "probe_media",
    "remove_partial",
    "require_binary",
    "resolve_h264_encoder",
    "run_ffmpeg",
    "stderr_tail",
]
