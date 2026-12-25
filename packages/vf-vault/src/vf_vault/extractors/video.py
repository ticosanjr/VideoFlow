"""Download (yt-dlp) e fatiamento (PySceneDetect + FFmpeg) de vídeos."""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import cast

from pydantic import BaseModel

from vf_vault.media.ffmpeg import (
    FitMode,
    VideoEncoder,
    extract_middle_frame,
    normalize_video,
    probe_media,
)
from vf_vault.media.quality import evaluate_frame_quality, is_visual_duplicate

EncoderArg = VideoEncoder


class VideoExtractionError(RuntimeError):
    """Falha ao baixar/fatiar vídeo com yt-dlp/PySceneDetect."""


def _stderr_tail(text: str, limit: int = 4000) -> str:
    cleaned = text.strip()
    return cleaned[-limit:] if len(cleaned) > limit else cleaned


def _require_finite(value: float, name: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} deve ser finito")
    return number


def _require_positive_timeout(timeout: int) -> int:
    try:
        timeout_sec = int(timeout)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("timeout deve ser > 0") from exc
    if timeout_sec <= 0:
        raise ValueError("timeout deve ser > 0")
    return timeout_sec


class DiscoveredVideo(BaseModel):
    """Vídeo encontrado via ``ytsearch`` (descoberta, ainda não baixado)."""

    url: str
    title: str = ""
    duration_sec: float | None = None
    channel: str = ""
    video_id: str = ""
    thumbnail_url: str = ""
    embed_url: str = ""


_YOUTUBE_ID_RE = re.compile(
    r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/|/v/)"
    r"([A-Za-z0-9_-]{6,})"
)


def _extract_video_id(url: str) -> str:
    match = _YOUTUBE_ID_RE.search(url)
    return match.group(1) if match is not None else ""


def build_ytdlp_auth_args(
    cookies_file: Path | None = None,
    cookies_from_browser: str | None = None,
    js_runtime: str | None = None,
    remote_components: str | None = None,
) -> list[str]:
    """Monta as flags de cookies/JS-runtime/remote-components do yt-dlp."""
    cookies_file_obj = Path(cookies_file) if cookies_file else None
    browser = cookies_from_browser.strip() if cookies_from_browser else ""
    runtime = js_runtime.strip() if js_runtime else ""
    if not runtime:
        if shutil.which("deno") is not None:
            runtime = "deno"
        elif shutil.which("node") is not None:
            runtime = "node"
    if cookies_file_obj is not None and browser:
        raise ValueError(
            "cookies_file e cookies_from_browser são mutuamente exclusivos"
        )
    args: list[str] = []
    if cookies_file_obj is not None:
        args += ["--cookies", str(cookies_file_obj)]
    if browser:
        args += ["--cookies-from-browser", browser]
    if runtime:
        args += ["--js-runtimes", runtime]
    remote = remote_components.strip() if remote_components else ""
    if remote:
        args += ["--remote-components", remote]
    return args


_DOWNLOAD_IGNORED_SUFFIXES = (".part", ".ytdl", ".tmp")


def _pick_largest_media_file(directory: Path) -> Path | None:
    if not directory.exists() or not directory.is_dir():
        return None
    candidates: list[Path] = []
    for entry in directory.rglob("*"):
        if not entry.is_file():
            continue
        lowered = entry.name.lower()
        if any(lowered.endswith(suffix) for suffix in _DOWNLOAD_IGNORED_SUFFIXES):
            continue
        candidates.append(entry)
    if not candidates:
        return None

    def _size(path: Path) -> int:
        try:
            return int(path.stat().st_size)
        except OSError:
            return -1

    return max(candidates, key=lambda path: (_size(path), str(path)))


def _resolve_downloaded_file(
    stdout_text: str, destination_dir: Path, error_message: str
) -> Path:
    lines = [line.strip() for line in stdout_text.splitlines() if line.strip()]
    if lines:
        candidate = Path(lines[-1])
        if candidate.is_file():
            return candidate
    fallback = _pick_largest_media_file(destination_dir)
    if fallback is not None:
        return fallback
    raise VideoExtractionError(error_message)


def _run_ytdlp(
    cmd: list[str],
    *,
    timeout: int,
    error_context: str,
) -> subprocess.CompletedProcess[str]:
    """Executa yt-dlp com ambiente UTF-8 e converte falhas em VideoExtractionError."""
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
            env={
                **os.environ,
                "PYTHONIOENCODING": "utf-8",
                "PYTHONUTF8": "1",
            },
        )
    except subprocess.TimeoutExpired as exc:
        raise VideoExtractionError(
            f"{error_context} excedeu o timeout de {timeout}s: {exc}"
        ) from exc
    except OSError as exc:
        raise VideoExtractionError(
            f"falha ao executar {error_context}: {exc}"
        ) from exc


def download_video_section(
    url: str,
    output_dir: Path,
    start_sec: float | None = None,
    end_sec: float | None = None,
    max_height: int = 1080,
    cookies_file: Path | None = None,
    cookies_from_browser: str | None = None,
    js_runtime: str | None = None,
    remote_components: str | None = "ejs:github",
    timeout: int = 600,
) -> Path:
    """Baixa (trecho de) um vídeo com ``sys.executable -m yt_dlp``."""
    target_url = str(url).strip()
    if not target_url:
        raise ValueError("url não pode ser vazia")
    timeout_sec = _require_positive_timeout(timeout)
    if max_height <= 0:
        raise ValueError("max_height deve ser > 0")
    if (start_sec is None) != (end_sec is None):
        raise ValueError(
            "start_sec e end_sec devem ser informados juntos para recorte"
        )
    start_value: float | None = None
    end_value: float | None = None
    if start_sec is not None and end_sec is not None:
        start_value = _require_finite(start_sec, "start_sec")
        end_value = _require_finite(end_sec, "end_sec")
        if start_value < 0 or not start_value < end_value:
            raise ValueError(
                f"intervalo inválido: start_sec={start_value} end_sec={end_value} "
                "(esperado 0 <= start_sec < end_sec)"
            )
    cookies_path = Path(cookies_file) if cookies_file else None
    if cookies_path is not None and not cookies_path.exists():
        raise FileNotFoundError(
            f"arquivo de cookies yt-dlp não encontrado: {cookies_path}"
        )
    auth_args = build_ytdlp_auth_args(
        cookies_path,
        cookies_from_browser,
        js_runtime,
        remote_components,
    )
    destination_dir = Path(output_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    format_arg = (
        f"bv*[height<={max_height}]+ba/b[height<={max_height}]/best"
    )
    cmd: list[str] = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "-f",
        format_arg,
        "--merge-output-format",
        "mp4",
        "-o",
        str(destination_dir / "%(id)s.%(ext)s"),
        "--print",
        "after_move:filepath",
    ]
    cmd += auth_args
    if start_value is not None and end_value is not None:
        cmd += [
            "--download-sections",
            f"*{start_sec}-{end_sec}",
            "--force-keyframes-at-cuts",
        ]
    cmd += ["--", target_url]
    result = _run_ytdlp(cmd, timeout=timeout_sec, error_context="yt-dlp")
    if result.returncode != 0:
        raise VideoExtractionError(
            f"yt-dlp falhou (exit {result.returncode}): "
            f"{_stderr_tail(result.stderr)}"
        )
    return _resolve_downloaded_file(
        result.stdout,
        destination_dir,
        "yt-dlp concluiu sem retornar o caminho do arquivo baixado",
    )


def download_audio_section(
    url: str,
    output_dir: Path,
    start_sec: float | None = None,
    end_sec: float | None = None,
    cookies_file: Path | None = None,
    cookies_from_browser: str | None = None,
    js_runtime: str | None = None,
    timeout: int = 600,
    remote_components: str | None = "ejs:github",
) -> Path:
    """Baixa (trecho de) áudio com ``yt_dlp -x``; DRY das pipelines SFX/música."""
    target_url = str(url).strip()
    if not target_url:
        raise ValueError("url não pode ser vazia")
    timeout_sec = _require_positive_timeout(timeout)
    if (start_sec is None) != (end_sec is None):
        raise ValueError("start_sec e end_sec devem ser informados juntos")
    start_value: float | None = None
    end_value: float | None = None
    if start_sec is not None and end_sec is not None:
        start_value = _require_finite(start_sec, "start_sec")
        end_value = _require_finite(end_sec, "end_sec")
        if start_value < 0 or not start_value < end_value:
            raise ValueError("esperado 0 <= start_sec < end_sec")
    cookies_path = Path(cookies_file) if cookies_file else None
    auth_args = build_ytdlp_auth_args(
        cookies_path, cookies_from_browser, js_runtime, remote_components
    )
    if cookies_path is not None and not cookies_path.exists():
        raise FileNotFoundError(
            f"arquivo de cookies yt-dlp não encontrado: {cookies_path}"
        )
    destination_dir = Path(output_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    cmd: list[str] = [
        sys.executable,
        "-m",
        "yt_dlp",
        "-x",
        "--audio-format",
        "wav",
        *auth_args,
    ]
    if start_value is not None and end_value is not None:
        cmd += [
            "--download-sections",
            f"*{start_sec}-{end_sec}",
            "--force-keyframes-at-cuts",
        ]
    cmd += [
        "-o",
        str(destination_dir / "%(id)s.%(ext)s"),
        "--print",
        "after_move:filepath",
        "--",
        target_url,
    ]
    result = _run_ytdlp(cmd, timeout=timeout_sec, error_context="yt-dlp")
    if result.returncode != 0:
        raise VideoExtractionError(
            f"yt-dlp falhou (exit {result.returncode}): {_stderr_tail(result.stderr)}"
        )
    return _resolve_downloaded_file(
        result.stdout,
        destination_dir,
        "yt-dlp concluiu sem retornar o caminho do áudio baixado",
    )


def _discovered_from_entry(entry: dict[str, object]) -> DiscoveredVideo:
    webpage_url = entry.get("webpage_url")
    raw_url = entry.get("url")
    entry_id = entry.get("id")
    if isinstance(webpage_url, str) and webpage_url:
        url = webpage_url
    elif isinstance(raw_url, str) and raw_url.startswith(("http://", "https://")):
        url = raw_url
    elif isinstance(entry_id, str) and entry_id:
        url = f"https://www.youtube.com/watch?v={entry_id}"
    elif isinstance(raw_url, str) and raw_url:
        url = f"https://www.youtube.com/watch?v={raw_url}"
    else:
        url = ""
    duration_obj = entry.get("duration")
    duration_sec: float | None = None
    if isinstance(duration_obj, (int, float)) and not isinstance(duration_obj, bool):
        duration_sec = float(duration_obj)
    title_obj = entry.get("title")
    channel_obj = entry.get("channel") or entry.get("uploader")
    video_id = entry_id.strip() if isinstance(entry_id, str) else ""
    if not video_id:
        video_id = _extract_video_id(url)
    if not video_id and isinstance(raw_url, str) and not raw_url.startswith(
        ("http://", "https://")
    ):
        video_id = raw_url.strip()
    thumbnail_obj = entry.get("thumbnail")
    thumbnail_url = ""
    if isinstance(thumbnail_obj, str) and thumbnail_obj.strip():
        thumbnail_url = thumbnail_obj.strip()
    elif video_id:
        thumbnail_url = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    embed_url = (
        f"https://www.youtube-nocookie.com/embed/{video_id}"
        if video_id
        else ""
    )
    return DiscoveredVideo(
        url=url,
        title=title_obj if isinstance(title_obj, str) else "",
        duration_sec=duration_sec,
        channel=channel_obj if isinstance(channel_obj, str) else "",
        video_id=video_id,
        thumbnail_url=thumbnail_url,
        embed_url=embed_url,
    )


def search_youtube_urls(
    query: str,
    max_results: int = 5,
    min_duration_sec: float | None = 120.0,
    max_duration_sec: float | None = 7200.0,
    cookies_file: Path | None = None,
    js_runtime: str | None = None,
) -> list[DiscoveredVideo]:
    """Descobre vídeos via ``ytsearch`` (sem baixar), filtrando por duração."""
    clean_query = str(query).strip()
    if not clean_query:
        raise ValueError("query de descoberta não pode ser vazia")
    if not (1 <= int(max_results) <= 25):
        raise ValueError("max_results deve estar entre 1 e 25")
    min_duration = (
        _require_finite(min_duration_sec, "min_duration_sec")
        if min_duration_sec is not None
        else None
    )
    max_duration = (
        _require_finite(max_duration_sec, "max_duration_sec")
        if max_duration_sec is not None
        else None
    )
    if min_duration is not None and min_duration < 0:
        raise ValueError("min_duration_sec deve ser >= 0")
    if max_duration is not None and max_duration < 0:
        raise ValueError("max_duration_sec deve ser >= 0")
    if (
        min_duration is not None
        and max_duration is not None
        and min_duration > max_duration
    ):
        raise ValueError("min_duration_sec deve ser <= max_duration_sec")
    auth_args = build_ytdlp_auth_args(cookies_file, None, js_runtime)
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--flat-playlist",
        "--dump-json",
        *auth_args,
        f"ytsearch{int(max_results)}:{clean_query}",
    ]
    result = _run_ytdlp(
        cmd,
        timeout=120,
        error_context="yt-dlp para descoberta",
    )
    if result.returncode != 0:
        raise VideoExtractionError(
            f"yt-dlp falhou na descoberta (exit {result.returncode}): "
            f"{_stderr_tail(result.stderr)}"
        )
    discovered: list[DiscoveredVideo] = []
    for line_number, line in enumerate(result.stdout.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed: object = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise VideoExtractionError(
                f"linha {line_number} do yt-dlp --dump-json não é JSON válido: {exc}"
            ) from exc
        if not isinstance(parsed, dict):
            raise VideoExtractionError(
                f"linha {line_number} do yt-dlp --dump-json não é um objeto JSON"
            )
        video = _discovered_from_entry(parsed)
        if video.duration_sec is not None:
            if min_duration is not None and video.duration_sec < min_duration:
                continue
            if max_duration is not None and video.duration_sec > max_duration:
                continue
        discovered.append(video)
    return discovered


def _timecode_seconds(value: object) -> float:
    seconds_attr = getattr(value, "seconds", None)
    if isinstance(seconds_attr, (int, float)):
        return float(seconds_attr)
    getter = getattr(value, "get_seconds", None)
    if callable(getter):
        result = getter()
        if isinstance(result, (int, float)):
            return float(result)
    raise VideoExtractionError(f"Timecode sem conversão para segundos: {value!r}")


def _detect_scene_intervals(input_video: Path) -> list[tuple[float, float]]:
    try:
        from scenedetect import ContentDetector, SceneManager, open_video
    except ImportError as exc:
        raise VideoExtractionError(
            "PySceneDetect não instalado; instale com "
            "'pip install \"scenedetect[opencv]\"'"
        ) from exc
    try:
        video = open_video(str(input_video))
        try:
            manager = SceneManager()
            manager.add_detector(ContentDetector(threshold=27.0))
            manager.detect_scenes(video, show_progress=False)
            scene_list = manager.get_scene_list()
        finally:
            release = getattr(video, "release", None)
            if callable(release):
                release()
    except VideoExtractionError:
        raise
    except Exception as exc:
        raise VideoExtractionError(
            f"falha na detecção de cenas em {input_video}: {exc}"
        ) from exc
    intervals: list[tuple[float, float]] = []
    for item in scene_list:
        pair = cast("tuple[object, object]", item)
        start = _timecode_seconds(pair[0])
        end = _timecode_seconds(pair[1])
        if end > start:
            intervals.append((float(start), float(end)))
    return intervals


def _fixed_windows(duration_sec: float, window_sec: float) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    start = 0.0
    while start < duration_sec:
        end = min(start + window_sec, duration_sec)
        windows.append((start, end))
        start = end
    return windows


def _build_intervals(
    duration_sec: float,
    scenes: list[tuple[float, float]],
    min_sec: float,
    max_sec: float,
    max_clips: int,
) -> list[tuple[float, float]]:
    raw = scenes if scenes else _fixed_windows(duration_sec, max_sec)
    intervals: list[tuple[float, float]] = []
    for start, end in raw:
        if len(intervals) >= max_clips:
            break
        length = end - start
        if length < min_sec:
            continue
        if length <= max_sec:
            intervals.append((float(start), float(end)))
            continue
        parts = int(math.ceil(length / max_sec))
        part_len = length / parts
        for index in range(parts):
            if len(intervals) >= max_clips:
                break
            seg_start = start + index * part_len
            seg_end = end if index == parts - 1 else start + (index + 1) * part_len
            intervals.append((float(seg_start), float(seg_end)))
    return intervals[:max_clips]


def slice_video_into_brolls(
    input_video: Path,
    output_dir: Path,
    min_sec: float = 4.0,
    max_sec: float = 8.0,
    max_clips: int = 40,
    encoder: EncoderArg = "auto",
    filter_quality: bool = True,
    min_luma: float = 18.0,
    max_luma: float = 240.0,
    min_sharpness: float = 35.0,
    max_dhash_distance: int = 6,
    fit_mode: FitMode = "auto",
) -> list[Path]:
    """Fatia um vídeo em B-rolls normalizados 1920x1080/30 sem áudio."""
    source = Path(input_video)
    destination_dir = Path(output_dir)
    min_sec_value = _require_finite(min_sec, "min_sec")
    max_sec_value = _require_finite(max_sec, "max_sec")
    min_luma_value = _require_finite(min_luma, "min_luma")
    max_luma_value = _require_finite(max_luma, "max_luma")
    min_sharpness_value = _require_finite(min_sharpness, "min_sharpness")
    if not source.exists():
        raise FileNotFoundError(f"vídeo de entrada não encontrado: {source}")
    if min_sec_value <= 0:
        raise ValueError("min_sec deve ser > 0")
    if max_sec_value < min_sec_value:
        raise ValueError("max_sec deve ser >= min_sec")
    if max_clips <= 0:
        raise ValueError("max_clips deve ser > 0")
    if min_luma_value > max_luma_value:
        raise ValueError("min_luma deve ser <= max_luma")
    if int(max_dhash_distance) < 0:
        raise ValueError("max_dhash_distance deve ser >= 0")
    destination_dir.mkdir(parents=True, exist_ok=True)
    info = probe_media(source)
    scenes = _detect_scene_intervals(source)
    intervals = _build_intervals(
        info.duration_sec,
        scenes,
        min_sec_value,
        max_sec_value,
        int(max_clips),
    )
    results: list[Path] = []
    accepted_hashes: list[int] = []
    for index, (start_sec, end_sec) in enumerate(intervals, start=1):
        duration = end_sec - start_sec
        if duration <= 0:
            continue
        output_path = destination_dir / f"clip_{index:03d}.mp4"
        normalize_video(
            source,
            output_path,
            encoder=encoder,
            fit_mode=fit_mode,
            start_sec=float(start_sec),
            duration_sec=float(duration),
        )
        if filter_quality:
            thumb_path = destination_dir / f".clip_{index:03d}.quality.png"
            try:
                extract_middle_frame(
                    output_path, thumb_path, duration_sec=float(duration)
                )
                quality = evaluate_frame_quality(
                    thumb_path,
                    min_luma=min_luma_value,
                    max_luma=max_luma_value,
                    min_sharpness=min_sharpness_value,
                )
                duplicate = is_visual_duplicate(
                    quality.dhash, accepted_hashes, int(max_dhash_distance)
                )
                if not quality.accepted or duplicate:
                    with contextlib.suppress(OSError):
                        output_path.unlink(missing_ok=True)
                    continue
                accepted_hashes.append(int(quality.dhash))
            finally:
                with contextlib.suppress(OSError):
                    thumb_path.unlink(missing_ok=True)
        results.append(output_path)
    return results


__all__ = [
    "DiscoveredVideo",
    "VideoExtractionError",
    "download_audio_section",
    "download_video_section",
    "search_youtube_urls",
    "slice_video_into_brolls",
]
