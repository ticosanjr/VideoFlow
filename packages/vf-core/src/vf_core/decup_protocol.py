"""Unified decup protocol shared by interchangeable decup engines."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .cli_bridge import WorkerBridgeError, build_worker_command, run_worker_json
from .contracts import AspectPreset, DecupEngine, DecupProfile

_ORIGINAL_RUN_WORKER_JSON = run_worker_json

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


_ENGINE_MODULES: dict[DecupEngine, str] = {
    "vf_cut": "vf_cut.cli",
    "vf_decup": "vf_decup.cli",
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
    update_mode: Literal["merge", "replace"] = "merge"
    allow_best_effort_export: bool = False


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
    blocking_reasons: list[str] = Field(default_factory=list)
    plan_path: str = ""
    verify_report_path: str = ""
    review_summary: dict[str, Any] = Field(default_factory=dict)
    best_effort_export: bool = False
    convergence_status: str = ""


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


def _artifact_exists(raw_path: str, workspace_root: Path) -> bool:
    value = str(raw_path or "").strip()
    if not value:
        return False
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = workspace_root / path
    return path.is_file()


def _invalid_artifacts_result(
    result: DecupResult,
    workspace_root: Path,
) -> DecupResult | None:
    if not result.ok:
        return None
    required_paths = (
        result.job_state_path,
        result.base_timeline_path,
        result.edited_transcript_path,
        result.audio_envelope_path,
        result.kdenlive_path,
    )
    raw_optional = (result.aligned_words_path,)
    if any(
        not _artifact_exists(raw_path, workspace_root)
        for raw_path in required_paths
    ) or any(
        raw_path and not _artifact_exists(raw_path, workspace_root)
        for raw_path in raw_optional
    ):
        return result.model_copy(
            update={
                "ok": False,
                "status": "failed",
                "error_code": "decup_artifact_missing",
            }
        )
    return None


def dispatch_decup_cli(
    request: DecupRequest,
    *,
    workspace_root: Path,
) -> DecupResult:
    """Invoke the requested engine worker via CLI and parse its DecupResult."""
    workspace = Path(workspace_root).expanduser().resolve()
    video_path = _resolve_video_path(request.video_path, workspace)
    if not video_path.is_file():
        return _failed_result(request.engine, "file_not_found")
    project_name, binary_name = _ENGINE_ENTRYPOINTS[request.engine]
    project_dir = workspace / "packages" / project_name

    with tempfile.TemporaryDirectory(prefix="vf_decup_protocol_") as raw_temp:
        request_path = Path(raw_temp) / "decup_request.json"
        request_path.write_text(
            request.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
        worker_args = ["protocol-run", "--request-json", str(request_path)]
        fast_command = build_worker_command(
            project_dir,
            binary_name,
            _ENGINE_MODULES[request.engine],
            worker_args,
        )
        if run_worker_json is _ORIGINAL_RUN_WORKER_JSON:
            command = fast_command
        else:
            command = [
                "uv",
                "run",
                "--project",
                str(project_dir),
                binary_name,
                *worker_args,
            ]
        try:
            payload = run_worker_json(command, cwd=workspace)
        except WorkerBridgeError as exc:
            error_code = (
                "file_not_found"
                if not video_path.is_file()
                else exc.code
            )
            return _failed_result(request.engine, error_code)

    try:
        result = DecupResult.model_validate(payload)
    except ValidationError:
        return _failed_result(request.engine, "invalid_worker_result")
    invalid = _invalid_artifacts_result(result, workspace)
    return invalid if invalid is not None else result


run_decup_engine = dispatch_decup_cli


__all__ = [
    "DECUP_PROFILE_PRESETS",
    "DecupHealth",
    "DecupRequest",
    "DecupResult",
    "DecupStatus",
    "DecupTarget",
    "dispatch_decup_cli",
    "run_decup_engine",
]
