"""Optional DRY helpers shared by the sibling MCP servers."""

from __future__ import annotations

import copy
import inspect
import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Any, TypeVar

from .contracts import EditedTranscript, JobState, read_json_model
from .ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from .mcp_protocol import (
    McpClientError,
    McpClientSession,
    McpProtocolError,
    McpServerSpec,
    McpSessionManager,
    McpTimeoutError,
    compute_mcp_latency_stats,
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
    create_legacy_mcp_server,
    decode_mcp_tool_result,
    default_mcp_server_specs,
    install_mcp_error_middleware,
    legacy_mcp_error_result,
    mcp_error_payload,
    mcp_stdio_guard_active,
    protocol_error_payload_from_exception,
    protocol_error_payload_from_result,
    wrap_legacy_mcp_tool,
)
from .melt import find_melt
from .nvenc import probe_nvenc
from .profiles import ChannelProfile, load_channel_profile

F = TypeVar("F", bound=Callable[..., Any])


_BASE_HEALTH_CACHE_LOCK = threading.Lock()
_BASE_HEALTH_CACHE: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}


def base_media_health(work_dir: str = "") -> dict[str, Any]:
    """Probe FFmpeg, ffprobe, melt and NVENC without raising.

    Results are cached briefly per process so repeated light MCP health calls
    after warm-up stay below interactive latency budgets.
    """
    env_melt = os.environ.get("VF_MELT_PATH", "")
    env_path = os.environ.get("PATH", "")
    cache_key = (env_melt, env_path, str(work_dir or ""))
    now = time.monotonic()
    with _BASE_HEALTH_CACHE_LOCK:
        cached = _BASE_HEALTH_CACHE.get(cache_key)
        if cached is not None and now - cached[0] <= 10.0:
            return copy.deepcopy(cached[1])
    ffmpeg: str | None = None
    ffprobe: str | None = None
    nvenc_payload: dict[str, object] | None = None
    try:
        ffmpeg = find_ffmpeg()
    except CoreMediaError:
        pass
    try:
        ffprobe = find_ffprobe()
    except CoreMediaError:
        pass
    try:
        nvenc_payload = asdict(probe_nvenc())
    except CoreMediaError:
        pass
    melt = find_melt()
    payload = {
        "ok": bool(ffmpeg and ffprobe),
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "melt_path": str(melt) if melt is not None else "",
        "melt_ok": melt is not None,
        "nvenc": nvenc_payload,
    }
    with _BASE_HEALTH_CACHE_LOCK:
        _BASE_HEALTH_CACHE[cache_key] = (now, copy.deepcopy(payload))
    return payload


def build_tool_guard(
    fix_hints: Mapping[str, str],
    *,
    error_code_fn: Callable[[Exception], str] | None = None,
) -> Callable[[F], F]:
    """Build an MCP tool guard with structured error_code/message/fix_hint."""
    hints = {str(key): str(value) for key, value in fix_hints.items()}

    def _default_code(exc: Exception) -> str:
        if isinstance(exc, CoreMediaError):
            if exc.code in hints:
                return exc.code
            return "media_error" if "media_error" in hints else exc.code
        message = str(exc)
        for code in hints:
            if code in {"media_error", "validation_error"}:
                continue
            if code in message:
                return code
        if isinstance(exc, PermissionError) and "output_file_locked" in hints:
            return "output_file_locked"
        if isinstance(exc, (ValueError, TypeError)):
            return "validation_error" if "validation_error" in hints else "error"
        return "media_error" if "media_error" in hints else "error"

    code_for = error_code_fn or _default_code

    def decorator(func: F) -> F:
        signature = inspect.signature(func)

        @wraps(func)
        def guarded(*args: Any, **kwargs: Any) -> Any:
            try:
                return func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - MCP guard boundary
                code = str(code_for(exc))
                return {
                    "ok": False,
                    "error_code": code,
                    "message": f"{type(exc).__name__}: {exc}",
                    "fix_hint": hints.get(
                        code,
                        hints.get("media_error", str(exc)),
                    ),
                }

        guarded.__signature__ = signature  # type: ignore[attr-defined]
        return guarded  # type: ignore[return-value]

    return decorator


def _coerce_job(source: JobState | Path | str | None) -> JobState | None:
    if source is None:
        return None
    if isinstance(source, JobState):
        return source
    path = Path(source).expanduser()
    if not path.is_file():
        return None
    try:
        return read_json_model(path, JobState)
    except Exception:  # noqa: BLE001 - optional bus lookup
        return None


def resolve_job_profile(
    source: JobState | Path | str | None = None,
    *,
    explicit: str = "",
    default: str = "default",
) -> ChannelProfile:
    """Resolve the channel profile for a job (bus-first precedence).

    Explicit argument wins, then ``JobState.channel_profile``, then
    the package default. Unknown names fall back to ``default``
    instead of raising, keeping MCP tools resilient.
    """
    wanted = str(explicit or "").strip()
    if not wanted:
        job = _coerce_job(source)
        if job is not None:
            wanted = str(job.channel_profile or "").strip()
    if not wanted:
        wanted = str(default or "default").strip() or "default"
    try:
        return load_channel_profile(wanted)
    except ValueError:
        return load_channel_profile(default or "default")


def load_job_transcript(
    source: JobState | Path | str,
) -> EditedTranscript | None:
    """Load the edited transcript referenced by a job, if present."""
    job = _coerce_job(source)
    if job is None or not job.edited_transcript_path:
        return None
    target = Path(job.edited_transcript_path).expanduser()
    if not target.is_absolute():
        target = Path(job.project_dir).expanduser() / target
    if not target.is_file():
        return None
    try:
        return read_json_model(target, EditedTranscript)
    except Exception:  # noqa: BLE001 - optional bus lookup
        return None


def make_tool_guard(
    *,
    error_codes: Mapping[str, str] | None = None,
) -> Callable[[F], F]:
    """Wrap an MCP tool so exceptions become structured payloads.

    Success results pass through untouched (signatures and payload
    shapes are preserved). Failures return
    ``{"ok": False, "error_code": ..., "error": ...}`` where the
    code comes from ``CoreMediaError.code``, a substring match in
    ``error_codes`` or ``"error"``.
    """
    mapping = dict(error_codes or {})

    def _code_for(exc: Exception) -> str:
        if isinstance(exc, CoreMediaError):
            return exc.code
        message = str(exc)
        for needle, code in mapping.items():
            if needle in message:
                return code
        return "error"

    def decorator(func: F) -> F:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - MCP guard boundary
                return {
                    "ok": False,
                    "error_code": _code_for(exc),
                    "error": str(exc),
                }

        return wrapper  # type: ignore[return-value]

    return decorator


mcp_tool_guard = make_tool_guard

__all__ = [
    "McpClientError",
    "McpClientSession",
    "McpProtocolError",
    "McpServerSpec",
    "McpSessionManager",
    "McpTimeoutError",
    "base_media_health",
    "build_tool_guard",
    "compute_mcp_latency_stats",
    "configure_mcp_stdio_guard",
    "configure_mcp_stdio_guard_if_server",
    "create_legacy_mcp_server",
    "decode_mcp_tool_result",
    "default_mcp_server_specs",
    "install_mcp_error_middleware",
    "legacy_mcp_error_result",
    "load_job_transcript",
    "make_tool_guard",
    "mcp_error_payload",
    "mcp_stdio_guard_active",
    "mcp_tool_guard",
    "protocol_error_payload_from_exception",
    "protocol_error_payload_from_result",
    "resolve_job_profile",
    "wrap_legacy_mcp_tool",
]
