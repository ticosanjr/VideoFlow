"""Optional DRY helpers shared by the sibling MCP servers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import wraps
from pathlib import Path
from typing import Any, TypeVar

from .contracts import EditedTranscript, JobState, read_json_model
from .ffmpeg import CoreMediaError
from .profiles import ChannelProfile, load_channel_profile

F = TypeVar("F", bound=Callable[..., Any])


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
