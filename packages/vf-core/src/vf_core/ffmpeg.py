"""Safe FFmpeg/ffprobe primitives and media probing."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

FFMPEG_INSTALL_HINT = (
    "ffmpeg not found. Install it and make sure it is on PATH "
    "(Windows: winget install Gyan.FFmpeg; Linux: apt install ffmpeg)."
)


class CoreMediaError(RuntimeError):
    """Raised when a media tool or media file cannot be used."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "media_error",
        command: str = "",
        stderr_tail: str = "",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.command = command
        self.stderr_tail = stderr_tail


class MediaProbe(BaseModel):
    """Metadata extracted from a media file by ffprobe."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    duration_sec: float = Field(ge=0.0)
    width: int = Field(default=0, ge=0)
    height: int = Field(default=0, ge=0)
    fps_num: int = Field(default=0, ge=0)
    fps_den: int = Field(default=1, gt=0)
    total_frames: int = Field(default=0, ge=0)
    has_video: bool = False
    has_audio: bool = False
    sample_rate: int = Field(default=0, ge=0)
    channels: int = Field(default=0, ge=0)
    bit_rate: int = Field(default=0, ge=0)
    audio_bit_rate: int = Field(default=0, ge=0)
    rotation: int = 0
    display_width: int = Field(default=0, ge=0)
    display_height: int = Field(default=0, ge=0)
    video_stream_index: int = -1
    audio_stream_index: int = -1
    video_codec: str = ""
    audio_codec: str = ""
    pix_fmt: str = ""
    file_size: int = Field(default=0, ge=0)
    video_start_time_sec: float = 0.0
    audio_start_time_sec: float = 0.0
    audio_duration_samples: int = Field(default=0, ge=0)
    audio_nb_frames: int = Field(default=0, ge=0)


def find_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        raise CoreMediaError(
            FFMPEG_INSTALL_HINT,
            code="ffmpeg_not_found",
        )
    return path


def find_ffprobe() -> str:
    path = shutil.which("ffprobe")
    if path is None:
        raise CoreMediaError(
            FFMPEG_INSTALL_HINT.replace("ffmpeg", "ffprobe"),
            code="ffprobe_not_found",
        )
    return path


def _command_preview(argv: list[str], limit: int = 500) -> str:
    text = " ".join(argv)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _stderr_tail(text: str, lines: int = 15) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _with_stdin_guards(argv: list[str]) -> list[str]:
    if not argv:
        raise CoreMediaError("empty command", code="validation_error")
    command = list(argv)
    executable = Path(command[0]).name.lower()
    guards = ["-nostdin", "-hide_banner", "-nostats"]
    if "ffprobe" in executable:
        guards = ["-hide_banner"]
    missing = [guard for guard in guards if guard not in command]
    return [command[0], *missing, *command[1:]]


def kill_process_tree(process: subprocess.Popen[Any] | None) -> None:
    """Kill a process tree; safe for ``None`` or finished processes."""
    if process is None:
        return
    try:
        if process.poll() is not None:
            return
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
    else:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        process.kill()
    except (ProcessLookupError, OSError):
        pass
    try:
        process.wait(timeout=5)
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass


_kill_process_tree = kill_process_tree


def _communicate_after_kill(
    process: subprocess.Popen[str],
) -> tuple[str, str]:
    try:
        return process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
            return process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            return ("", "")


def run_ffmpeg_safe(
    argv: list[str],
    *,
    timeout: float = 120.0,
    cancel_event: threading.Event | None = None,
    stage: str = "ffmpeg",
) -> subprocess.CompletedProcess[str]:
    if timeout <= 0:
        raise CoreMediaError(
            "timeout must be positive",
            code="validation_error",
        )
    command = _with_stdin_guards(argv)
    preview = _command_preview(command)
    popen_kwargs: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        popen_kwargs["start_new_session"] = True

    try:
        process = subprocess.Popen(
            command,
            **popen_kwargs,  # type: ignore[arg-type]
        )
    except FileNotFoundError as exc:
        raise CoreMediaError(
            f"executable not found: {command[0]}",
            code="executable_not_found",
            command=preview,
        ) from exc
    except OSError as exc:
        raise CoreMediaError(
            f"could not start {command[0]}: {exc}",
            code="ffmpeg_start_failed",
            command=preview,
        ) from exc

    deadline = time.monotonic() + timeout
    stdout = ""
    stderr = ""
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                _kill_process_tree(process)
                _, stderr = _communicate_after_kill(process)
                raise CoreMediaError(
                    f"{stage} cancelled",
                    code="render_cancelled",
                    command=preview,
                    stderr_tail=_stderr_tail(stderr),
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill_process_tree(process)
                _, stderr = _communicate_after_kill(process)
                raise CoreMediaError(
                    f"{stage} timed out after {timeout:.1f}s",
                    code="ffmpeg_timeout",
                    command=preview,
                    stderr_tail=_stderr_tail(stderr),
                )
            try:
                stdout, stderr = process.communicate(timeout=min(0.25, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if process.poll() is None:
            _kill_process_tree(process)
            _communicate_after_kill(process)

    completed = subprocess.CompletedProcess(
        command,
        process.returncode,
        stdout,
        stderr,
    )
    if completed.returncode != 0:
        tail = _stderr_tail(completed.stderr or "")
        raise CoreMediaError(
            f"{stage} failed (exit {completed.returncode}): {preview}"
            + (f"\n{tail}" if tail else ""),
            code="ffmpeg_failed",
            command=preview,
            stderr_tail=tail,
        )
    return completed


@lru_cache(maxsize=1)
def _supports_filter_complex_file() -> bool:
    ffmpeg = find_ffmpeg()
    try:
        completed = run_ffmpeg_safe(
            [ffmpeg, "-h"],
            timeout=15.0,
            stage="ffmpeg_help",
        )
    except CoreMediaError:
        return False
    return "-/filter_complex" in (completed.stdout or "")


def build_filter_complex_args(
    graph: str,
    work_dir: Path,
    name: str = "filter.txt",
) -> list[str]:
    if len(graph) <= 5000:
        return ["-filter_complex", graph]
    directory = Path(work_dir)
    directory.mkdir(parents=True, exist_ok=True)
    script_path = directory / name
    temporary = script_path.with_name(f".{script_path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(graph, encoding="utf-8")
        os.replace(temporary, script_path)
    finally:
        temporary.unlink(missing_ok=True)
    if _supports_filter_complex_file():
        return ["-/filter_complex", str(script_path)]
    return ["-filter_complex_script", str(script_path)]


def atomic_replace_with_lock_fallback(
    tmp_path: Path,
    target_path: Path,
    *,
    auto_suffix_if_locked: bool = True,
) -> tuple[Path, str | None]:
    source = Path(tmp_path)
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    candidates = [target]
    if auto_suffix_if_locked:
        candidates.extend(
            target.with_name(f"{target.stem}_{index}{target.suffix}") for index in range(2, 100)
        )
    delays = (0.02, 0.05, 0.10, 0.20, 0.40)
    for candidate_index, candidate in enumerate(candidates):
        # The real target gets a Windows-lock retry before falling
        # back to suffixed names; suffixed candidates try once.
        max_attempts = len(delays) + 1 if candidate_index == 0 else 1
        for attempt in range(max_attempts):
            try:
                os.replace(source, candidate)
            except PermissionError:
                if attempt + 1 < max_attempts:
                    time.sleep(delays[attempt])
                    continue
                break
            if candidate == target:
                return candidate, None
            return candidate, "output_file_locked_used_suffix"
    raise CoreMediaError(
        "output file is locked; close it in the player before exporting again",
        code="output_file_locked",
    )


def _as_float(value: object, default: float = 0.0) -> float:
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return parsed if parsed == parsed else default


def _as_int(value: object, default: int = 0) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _parse_rate(value: object) -> tuple[int, int]:
    text = str(value or "").strip()
    if not text:
        return 0, 1
    if "/" in text:
        numerator_text, denominator_text = text.split("/", 1)
        numerator = _as_int(numerator_text)
        denominator = _as_int(denominator_text, 1)
        if numerator > 0 and denominator > 0:
            return numerator, denominator
        return 0, 1
    numerator = _as_int(text)
    return (numerator, 1) if numerator > 0 else (0, 1)


def _audio_duration_samples(
    audio: dict[str, Any] | None,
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
        return max(0, int(round(duration * sample_rate)))
    return 0


def _audio_nb_frames(
    audio: dict[str, Any] | None,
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


_ALPHA_CACHE_LIMIT = 512
_ALPHA_CACHE: dict[tuple[str, int, int], bool] = {}
_ALPHA_CACHE_LOCK = threading.Lock()


def _probe_webm_has_alpha_uncached(source: Path) -> bool:
    ffprobe = find_ffprobe()
    completed = run_ffmpeg_safe(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_entries",
            "stream=index,codec_type,width,height,pix_fmt:stream_tags=alpha_mode",
            str(source),
        ],
        timeout=60.0,
        stage="ffprobe_alpha",
    )
    payload = json.loads(completed.stdout)
    streams = payload.get("streams") if isinstance(payload, dict) else None
    if not isinstance(streams, list):
        return False
    video_stream = next(
        (
            stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "video"
        ),
        None,
    )
    if video_stream is None:
        return False
    width = _as_int(video_stream.get("width"))
    height = _as_int(video_stream.get("height"))
    if width <= 0 or height <= 0:
        return False
    tags = video_stream.get("tags")
    tag_ok = (isinstance(tags, dict) and str(tags.get("alpha_mode")) == "1") or str(
        video_stream.get("alpha_mode")
    ) in {"1", "True"}
    pix_fmt = str(video_stream.get("pix_fmt") or "")
    if not tag_ok:
        tag_ok = pix_fmt.startswith(("yuva", "argb", "rgba", "abgr", "bgra"))
    if not tag_ok:
        return False
    ffmpeg = find_ffmpeg()
    decode_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "timeout": 15.0,
        "check": False,
    }
    if sys.platform == "win32":
        decode_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    decoded = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-",
        ],
        **decode_kwargs,
    )
    if decoded.returncode != 0:
        return False
    expected = width * height * 4
    if len(decoded.stdout) < expected:
        return False
    alpha = np.frombuffer(decoded.stdout, dtype=np.uint8, count=expected)[3::4]
    return bool(alpha.size) and int(alpha.min()) < 255


def _store_alpha_cache(
    cache_key: tuple[str, int, int],
    value: bool,
) -> None:
    with _ALPHA_CACHE_LOCK:
        _ALPHA_CACHE[cache_key] = bool(value)
        if len(_ALPHA_CACHE) > _ALPHA_CACHE_LIMIT:
            oldest = next(iter(_ALPHA_CACHE))
            _ALPHA_CACHE.pop(oldest, None)


def probe_webm_has_alpha(path: str | Path) -> bool:
    """True only for VP9a-style WebM with a real transparent frame.

    Requires the ``alpha_mode=1`` stream tag (or an alpha pixel
    format) from ffprobe *and* one frame decoded with ``libvpx-vp9``
    (the native VP9 decoder drops alpha) whose alpha channel is not
    fully opaque. Missing/corrupt files return ``False``. Results are
    cached in-memory by ``(normcase(path), mtime_ns, size)``.
    """
    cache_key: tuple[str, int, int] | None = None
    try:
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            return False
        cache_key = _probe_cache_key(source)
        if cache_key is not None:
            with _ALPHA_CACHE_LOCK:
                cached = _ALPHA_CACHE.get(cache_key)
            if cached is not None:
                return cached
        result = _probe_webm_has_alpha_uncached(source)
    except (
        CoreMediaError,
        OSError,
        ValueError,
        subprocess.TimeoutExpired,
    ):
        result = False
    if cache_key is not None:
        _store_alpha_cache(cache_key, result)
    return result


_PROBE_MEM_CACHE_LIMIT = 1000
_PROBE_MEM_CACHE: OrderedDict[tuple[str, int, int], MediaProbe] = OrderedDict()
_PROBE_MEM_CACHE_LOCK = threading.Lock()
_PROBE_CACHE_LIMIT = _PROBE_MEM_CACHE_LIMIT
_PROBE_CACHE = _PROBE_MEM_CACHE
_PROBE_CACHE_LOCK = _PROBE_MEM_CACHE_LOCK
_PROBE_DISK_INDEX_FILENAME = "probe_cache_index.json"
_PROBE_DISK_INDEX_VERSION = 2
_PROBE_DISK_INDEX_LIMIT = 1000
_PROBE_DISK_INDEX_LOCK = threading.Lock()
_FRAME_RGB_CACHE_LIMIT = 64
_FRAME_RGB_CACHE: OrderedDict[tuple[object, ...], np.ndarray] = OrderedDict()
_FRAME_RGB_CACHE_LOCK = threading.Lock()


def clear_probe_cache() -> None:
    """Clear the in-memory stat-keyed media/alpha probe caches."""
    with _PROBE_MEM_CACHE_LOCK:
        _PROBE_MEM_CACHE.clear()
    with _ALPHA_CACHE_LOCK:
        _ALPHA_CACHE.clear()
    with _FRAME_RGB_CACHE_LOCK:
        _FRAME_RGB_CACHE.clear()


def _probe_cache_key(
    source: Path,
    stat_result: os.stat_result | None = None,
) -> tuple[str, int, int] | None:
    try:
        stat = stat_result if stat_result is not None else source.stat()
    except OSError:
        return None
    return (
        os.path.normcase(str(source)),
        int(stat.st_size),
        int(stat.st_mtime_ns),
    )


def _probe_disk_cache_dir() -> Path | None:
    raw = os.environ.get("VF_PROBE_CACHE_DIR", "").strip()
    if not raw:
        return None
    try:
        return Path(raw).expanduser()
    except (OSError, ValueError):
        return None


def _probe_disk_index_path(cache_dir: Path) -> Path:
    return cache_dir / _PROBE_DISK_INDEX_FILENAME


def _probe_disk_entry_key(source: Path) -> str:
    return os.path.normcase(str(source))


def _probe_disk_entry_probe(
    entry: object,
    source: Path,
    stat: os.stat_result,
) -> MediaProbe | None:
    if not isinstance(entry, dict):
        return None
    stored_path = str(entry.get("resolved_path") or entry.get("path") or "")
    try:
        stored_size = int(entry.get("st_size", -1))
        stored_mtime = int(entry.get("st_mtime_ns", -1))
    except (TypeError, ValueError):
        return None
    if (
        stored_path != str(source)
        or stored_size != int(stat.st_size)
        or stored_mtime != int(stat.st_mtime_ns)
    ):
        return None
    raw_probe = entry.get("probe")
    if not isinstance(raw_probe, dict):
        return None
    try:
        probe = MediaProbe.model_validate(raw_probe)
    except (TypeError, ValueError):
        return None
    if probe.path != str(source):
        return None
    return probe


def _read_probe_disk_index(cache_dir: Path) -> OrderedDict[str, dict[str, Any]]:
    path = _probe_disk_index_path(cache_dir)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return OrderedDict()
    if not isinstance(payload, dict):
        return OrderedDict()
    entries: OrderedDict[str, dict[str, Any]] = OrderedDict()
    raw_entries = payload.get("entries")
    if isinstance(raw_entries, dict):
        for key, raw_entry in raw_entries.items():
            if isinstance(key, str) and isinstance(raw_entry, dict):
                entries[key] = dict(raw_entry)
    elif isinstance(payload.get("probe"), dict):
        legacy_key = str(
            payload.get("resolved_path") or payload.get("path") or ""
        )
        if legacy_key:
            entries[legacy_key] = {
                "schema_version": 1,
                "path": str(payload.get("path") or legacy_key),
                "resolved_path": legacy_key,
                "st_size": payload.get("st_size"),
                "st_mtime_ns": payload.get("st_mtime_ns"),
                "probe": dict(payload["probe"]),
            }
    while len(entries) > _PROBE_DISK_INDEX_LIMIT:
        entries.popitem(last=False)
    return entries


def _write_probe_disk_index(
    cache_dir: Path,
    entries: OrderedDict[str, dict[str, Any]],
) -> None:
    while len(entries) > _PROBE_DISK_INDEX_LIMIT:
        entries.popitem(last=False)
    latest = (
        entries[next(reversed(entries))]
        if entries
        else {}
    )
    payload = {
        "schema_version": _PROBE_DISK_INDEX_VERSION,
        "resolved_path": str(latest.get("resolved_path") or ""),
        "st_size": int(latest.get("st_size") or 0),
        "st_mtime_ns": int(latest.get("st_mtime_ns") or 0),
        "entries": dict(entries),
    }
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = _probe_disk_index_path(cache_dir)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _touch_probe_disk_entry(cache_dir: Path, key: str) -> None:
    try:
        with _PROBE_DISK_INDEX_LOCK:
            entries = _read_probe_disk_index(cache_dir)
            if key not in entries:
                return
            if next(reversed(entries)) == key:
                return
            entry = entries.pop(key)
            entries[key] = entry
            _write_probe_disk_index(cache_dir, entries)
    except OSError:
        return


def _read_probe_disk_cache(
    cache_dir: Path,
    source: Path,
    stat: os.stat_result,
) -> MediaProbe | None:
    entries = _read_probe_disk_index(cache_dir)
    key = _probe_disk_entry_key(source)
    entry = entries.get(key)
    if entry is None:
        return None
    probe = _probe_disk_entry_probe(entry, source, stat)
    if probe is not None:
        _touch_probe_disk_entry(cache_dir, key)
    return probe


def _write_probe_disk_cache(
    cache_dir: Path,
    source: Path,
    stat: os.stat_result,
    probe: MediaProbe,
) -> None:
    try:
        with _PROBE_DISK_INDEX_LOCK:
            entries = _read_probe_disk_index(cache_dir)
            key = _probe_disk_entry_key(source)
            entries.pop(key, None)
            entries[key] = {
                "schema_version": _PROBE_DISK_INDEX_VERSION,
                "path": str(source),
                "resolved_path": str(source),
                "st_size": int(stat.st_size),
                "st_mtime_ns": int(stat.st_mtime_ns),
                "probe": probe.model_dump(mode="json"),
            }
            _write_probe_disk_index(cache_dir, entries)
    except OSError:
        return


def _store_probe_memory(
    cache_key: tuple[str, int, int],
    probe: MediaProbe,
) -> None:
    with _PROBE_MEM_CACHE_LOCK:
        _PROBE_MEM_CACHE[cache_key] = probe.model_copy(deep=True)
        _PROBE_MEM_CACHE.move_to_end(cache_key)
        while len(_PROBE_MEM_CACHE) > _PROBE_MEM_CACHE_LIMIT:
            _PROBE_MEM_CACHE.popitem(last=False)


def probe_media(path: str | Path) -> MediaProbe:
    source = Path(path).resolve()
    try:
        stat_result: os.stat_result | None = source.stat()
    except OSError:
        stat_result = None
    cache_key = _probe_cache_key(source, stat_result)
    if cache_key is not None:
        with _PROBE_MEM_CACHE_LOCK:
            cached = _PROBE_MEM_CACHE.get(cache_key)
            if cached is not None:
                _PROBE_MEM_CACHE.move_to_end(cache_key)
        if cached is not None:
            return cached.model_copy(deep=True)
    disk_cache_dir: Path | None = None
    if stat_result is not None:
        disk_cache_dir = _probe_disk_cache_dir()
        if disk_cache_dir is not None:
            disk_probe = _read_probe_disk_cache(
                disk_cache_dir,
                source,
                stat_result,
            )
            if disk_probe is not None:
                if cache_key is not None:
                    _store_probe_memory(cache_key, disk_probe)
                return disk_probe.model_copy(deep=True)
    if not source.is_file():
        raise CoreMediaError(
            f"media file not found: {source}",
            code="media_not_found",
        )
    ffprobe = find_ffprobe()
    completed = run_ffmpeg_safe(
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
        timeout=60.0,
        stage="ffprobe",
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise CoreMediaError(
            "invalid ffprobe JSON",
            code="invalid_media",
            stderr_tail=_stderr_tail(completed.stderr),
        ) from exc
    streams = payload.get("streams", [])
    format_info = payload.get("format", {})
    if not isinstance(streams, list):
        streams = []
    if not isinstance(format_info, dict):
        format_info = {}
    video = next(
        (
            stream
            for stream in streams
            if stream.get("codec_type") == "video"
            and not stream.get("disposition", {}).get("attached_pic", 0)
        ),
        None,
    )
    audio = next(
        (stream for stream in streams if stream.get("codec_type") == "audio"),
        None,
    )
    if video is None and audio is None:
        raise CoreMediaError(
            f"no media streams found in {source}",
            code="no_media_stream",
        )
    duration = _as_float(format_info.get("duration"))
    if duration <= 0 and video is not None:
        duration = _as_float(video.get("duration"))
    if duration <= 0 and audio is not None:
        duration = _as_float(audio.get("duration"))
    if duration <= 0:
        raise CoreMediaError(
            f"could not determine duration of {source}",
            code="invalid_media",
        )

    width = 0
    height = 0
    fps_num = 0
    fps_den = 1
    total_frames = 0
    video_stream_index = -1
    video_codec = ""
    pix_fmt = ""
    if video is not None:
        width = _as_int(video.get("width"))
        height = _as_int(video.get("height"))
        if width <= 0 or height <= 0:
            raise CoreMediaError(
                f"invalid video dimensions in {source}",
                code="invalid_media",
            )
        fps_num, fps_den = _parse_rate(video.get("r_frame_rate"))
        if fps_num <= 0:
            fps_num, fps_den = _parse_rate(video.get("avg_frame_rate"))
        if fps_num <= 0:
            raise CoreMediaError(
                f"could not determine frame rate of {source}",
                code="invalid_media",
            )
        total_frames = _as_int(video.get("nb_frames"))
        if total_frames <= 0:
            total_frames = int(round(duration * fps_num / fps_den))
        video_stream_index = _as_int(video.get("index"), -1)
        video_codec = str(video.get("codec_name") or "")
        pix_fmt = str(video.get("pix_fmt") or "")

    sample_rate = _as_int(audio.get("sample_rate"), 0) if audio else 48000
    if sample_rate <= 0:
        sample_rate = 48000
    channels = _as_int(audio.get("channels"), 0) if audio else 0
    audio_stream_index = _as_int(audio.get("index"), -1) if audio else -1
    audio_codec = str(audio.get("codec_name") or "") if audio else ""
    audio_bit_rate = _as_int(audio.get("bit_rate"), 0) if audio else 0
    video_start_time_sec = (
        _as_float(video.get("start_time"), 0.0) if video is not None else 0.0
    )
    audio_start_time_sec = (
        _as_float(audio.get("start_time"), 0.0) if audio is not None else 0.0
    )
    audio_duration_samples = _audio_duration_samples(audio, sample_rate)
    audio_nb_frames = _audio_nb_frames(audio, audio_duration_samples)

    file_size = _as_int(format_info.get("size"), 0)
    if file_size <= 0:
        file_size = source.stat().st_size
    bit_rate = _as_int(format_info.get("bit_rate"), 0)
    if bit_rate <= 0 and video is not None:
        bit_rate = _as_int(video.get("bit_rate"), 0)
    if bit_rate <= 0 and duration > 0:
        bit_rate = int(round(file_size * 8 / duration))

    rotation = 0
    if video is not None:
        _raw_rotation: Any = None
        _tags = video.get("tags")
        if isinstance(_tags, dict) and _tags.get("rotate") is not None:
            _raw_rotation = _tags.get("rotate")
        if _raw_rotation is None:
            for _side in video.get("side_data_list") or []:
                if isinstance(_side, dict) and _side.get("rotation") is not None:
                    _raw_rotation = _side.get("rotation")
                    break
        if _raw_rotation is not None:
            try:
                _degrees = int(round(float(_raw_rotation))) % 360
            except (TypeError, ValueError):
                _degrees = 0
            rotation = (int(round(_degrees / 90.0)) % 4) * 90
    if video is not None and rotation in (90, 270):
        display_width, display_height = height, width
    else:
        display_width, display_height = width, height

    probe = MediaProbe(
        path=str(source),
        duration_sec=duration,
        width=width,
        height=height,
        fps_num=fps_num,
        fps_den=fps_den,
        total_frames=total_frames,
        has_video=video is not None,
        has_audio=audio is not None,
        sample_rate=sample_rate,
        channels=channels,
        bit_rate=bit_rate,
        audio_bit_rate=audio_bit_rate,
        video_stream_index=video_stream_index,
        audio_stream_index=audio_stream_index,
        video_codec=video_codec,
        audio_codec=audio_codec,
        pix_fmt=pix_fmt,
        file_size=file_size,
        rotation=rotation,
        display_width=display_width,
        display_height=display_height,
        video_start_time_sec=video_start_time_sec,
        audio_start_time_sec=audio_start_time_sec,
        audio_duration_samples=audio_duration_samples,
        audio_nb_frames=audio_nb_frames,
    )
    if cache_key is not None:
        _store_probe_memory(cache_key, probe)
        if disk_cache_dir is not None:
            store_stat = stat_result
            if store_stat is None:
                try:
                    store_stat = source.stat()
                except OSError:
                    store_stat = None
            if store_stat is not None:
                _write_probe_disk_cache(
                    disk_cache_dir,
                    source,
                    store_stat,
                    probe,
                )
    return probe


def decode_video_frame_rgb(
    video_path: Path | str,
    timestamp_sec: float,
    *,
    width: int = 320,
    height: int = 180,
) -> np.ndarray | None:
    """Decode one video frame as binary RGB24 through FFmpeg.

    Uses a pure binary pipe (``text=False``) with fixed output geometry
    ``(height, width, 3)`` and ``dtype=np.uint8``. Returns ``None`` only when
    the source is invalid/unreadable or the frame cannot be decoded.
    """
    target_width = int(width)
    target_height = int(height)
    if target_width <= 0 or target_height <= 0:
        raise ValueError("width and height must be positive")
    source = Path(video_path).expanduser()
    try:
        if not source.is_file():
            return None
        stat = source.stat()
    except OSError:
        return None
    try:
        timestamp = float(timestamp_sec)
    except (TypeError, ValueError):
        timestamp = 0.0
    if not np.isfinite(timestamp) or timestamp < 0.0:
        timestamp = 0.0
    try:
        info = probe_media(source)
    except (CoreMediaError, OSError, ValueError):
        return None
    duration = max(0.0, float(info.duration_sec or 0.0))
    if duration > 0.0 and timestamp >= duration:
        timestamp = max(0.0, duration - 0.15)
    resolved = source.resolve()
    cache_key = (
        os.path.normcase(str(resolved)),
        int(stat.st_size),
        int(stat.st_mtime_ns),
        round(timestamp, 3),
        target_width,
        target_height,
    )
    with _FRAME_RGB_CACHE_LOCK:
        cached = _FRAME_RGB_CACHE.get(cache_key)
        if cached is not None:
            _FRAME_RGB_CACHE.move_to_end(cache_key)
            return cached.copy()
    try:
        ffmpeg = find_ffmpeg()
    except CoreMediaError:
        return None
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{timestamp:.6f}",
        "-i",
        str(source),
        "-frames:v",
        "1",
        "-vf",
        f"scale={target_width}:{target_height}:flags=bilinear",
        "-an",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ]
    run_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "timeout": 15.0,
        "check": False,
        "text": False,
    }
    if sys.platform == "win32":
        run_kwargs["creationflags"] = getattr(
            subprocess,
            "CREATE_NO_WINDOW",
            0,
        )
    try:
        completed = subprocess.run(command, **run_kwargs)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if completed.returncode != 0:
        return None
    raw = completed.stdout or b""
    expected = target_width * target_height * 3
    if len(raw) < expected:
        return None
    frame = np.frombuffer(raw[:expected], dtype=np.uint8).reshape(
        (target_height, target_width, 3)
    ).copy()
    with _FRAME_RGB_CACHE_LOCK:
        _FRAME_RGB_CACHE[cache_key] = frame.copy()
        _FRAME_RGB_CACHE.move_to_end(cache_key)
        while len(_FRAME_RGB_CACHE) > _FRAME_RGB_CACHE_LIMIT:
            _FRAME_RGB_CACHE.popitem(last=False)
    return frame


def wrap_audio_to_black_mkv(
    audio_path: str | Path,
    output_mkv: str | Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> Path:
    """Wrap pure audio into a black-video ``.mkv`` (never ``.mp4``).

    Deterministic canvas for audio-only inputs: silent black video
    at the requested geometry plus the source audio (re-encoded to
    AAC), stopped at the audio end via ``-shortest``. Written to a
    UUID temp file and atomically replaced; the temp is always
    cleaned up in ``finally``.
    """
    dest = Path(output_mkv).expanduser()
    if dest.suffix.casefold() != ".mkv":
        raise ValueError("output_must_be_mkv")
    source = Path(audio_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"media file not found: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(f".{dest.stem}.{uuid4().hex}.mkv")
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c=black:s={int(width)}x{int(height)}:r={int(fps)}",
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(temporary),
            ],
            timeout=600.0,
            stage="wrap_audio_black_mkv",
        )
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()
