"""Unified decup protocol shared by interchangeable decup engines."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .cli_bridge import WorkerBridgeError, run_worker_json
from .contracts import AspectPreset, DecupEngine, DecupProfile

DecupTarget = Literal["kdenlive", "preview", "final"]
DecupStatus = Literal["completed", "needs_review", "failed"]

DECUP_PROFILE_PRESETS: dict[DecupProfile, dict[str, str]] = {
    "conservative": {
        "aggressiveness": "relaxed",
        "cut_mode": "hard",
    },
    "balanced": {
        "aggressiveness": "balanced",
        "cut_mode": "hard",
    },
    "aggressive": {
        "aggressiveness": "tight",
        "cut_mode": "hard",
    },
}

_ENGINE_ENTRYPOINTS: dict[DecupEngine, tuple[str, str]] = {
    "vf_cut": ("vf-cut", "vf-cut"),
    "vf_decup": ("vf-decup", "vf-decup"),
}


class DecupRequest(BaseModel):
    """Engine-agnostic request accepted by ``<engine> protocol-run``."""

    model_config = ConfigDict(extra="forbid")

    engine: DecupEngine
    video_path: str
    work_dir: str
    output_dir: str
    profile: DecupProfile = "balanced"
    aspect_preset: AspectPreset = "landscape_16_9"
    glossary: list[str] = Field(default_factory=list)
    targets: list[DecupTarget] = Field(default_factory=lambda: ["kdenlive"])
    auto_approve_clean: bool = False


class DecupResult(BaseModel):
    """Strict structured result emitted by ``<engine> protocol-run``."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    engine: DecupEngine
    status: DecupStatus
    job_state_path: str
    base_timeline_path: str
    edited_transcript_path: str
    aligned_words_path: str
    audio_envelope_path: str
    kdenlive_path: str
    metrics: dict[str, float | int]
    error_code: str = ""


class DecupHealth(BaseModel):
    """Structured health payload for a decup engine."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    engine: DecupEngine
    version: str = ""
    protocol_version: str = "1.0"
    details: dict[str, Any] = Field(default_factory=dict)


def _failed_result(engine: DecupEngine, error_code: str) -> DecupResult:
    return DecupResult(
        ok=False,
        engine=engine,
        status="failed",
        job_state_path="",
        base_timeline_path="",
        edited_transcript_path="",
        aligned_words_path="",
        audio_envelope_path="",
        kdenlive_path="",
        metrics={},
        error_code=error_code,
    )


def _resolve_video_path(video_path: str, workspace_root: Path) -> Path:
    path = Path(video_path).expanduser()
    if path.is_absolute():
        return path
    return workspace_root / path


def dispatch_decup_cli(
    request: DecupRequest,
    *,
    workspace_root: Path,
) -> DecupResult:
    """Invoke the requested engine worker via CLI and parse its DecupResult."""
    workspace = Path(workspace_root).expanduser().resolve()
    project_name, binary_name = _ENGINE_ENTRYPOINTS[request.engine]
    project_dir = workspace / "packages" / project_name

    with tempfile.TemporaryDirectory(prefix="vf_decup_protocol_") as raw_temp:
        request_path = Path(raw_temp) / "decup_request.json"
        request_path.write_text(
            request.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
        command = [
            "uv",
            "run",
            "--project",
            str(project_dir),
            binary_name,
            "protocol-run",
            "--request-json",
            str(request_path),
        ]
        try:
            payload = run_worker_json(command, cwd=workspace)
        except WorkerBridgeError as exc:
            video_path = _resolve_video_path(request.video_path, workspace)
            error_code = "file_not_found" if not video_path.is_file() else exc.code
            return _failed_result(request.engine, error_code)

    try:
        return DecupResult.model_validate(payload)
    except ValidationError:
        return _failed_result(request.engine, "invalid_worker_result")


__all__ = [
    "DECUP_PROFILE_PRESETS",
    "DecupHealth",
    "DecupRequest",
    "DecupResult",
    "DecupStatus",
    "DecupTarget",
    "dispatch_decup_cli",
]
