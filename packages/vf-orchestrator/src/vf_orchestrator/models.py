"""Strict contracts for the unified VideoFlow Studio orchestrator."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from vf_core.contracts import (
    AspectPreset,
    DecupEngine,
    DecupProfile,
    MediaInputSpec,
)

StudioDecupEngine = Literal["vf_cut", "vf_decup", "ab"]
StudioMode = Literal[
    "single",
    "batch_independent",
    "multi_source",
    "short_from_long",
    "short_standalone",
]
StageName = Literal[
    "decup",
    "plan",
    "broll",
    "mograph",
    "audio",
    "captions",
    "shorts",
    "finalize",
]
PlannerMode = Literal["llm_api", "explicit_plan", "off"]
DecupFailPolicy = Literal["best_effort_continue", "strict_stop"]

FIXED_STAGE_ORDER: tuple[StageName, ...] = (
    "decup",
    "plan",
    "broll",
    "mograph",
    "audio",
    "captions",
    "shorts",
    "finalize",
)
DEFAULT_STAGES: tuple[StageName, ...] = (
    "decup",
    "plan",
    "broll",
    "mograph",
    "audio",
    "captions",
    "finalize",
)

_STAGE_ALIASES = {
    "cut": "decup",
    "decupagem": "decup",
    "motion": "mograph",
    "final": "finalize",
    "render": "finalize",
}
_NARRATOR_PIP_FACE_BOX_KEYS = frozenset(
    {
        "cx",
        "cy",
        "bw",
        "bh",
        "x",
        "y",
        "w",
        "h",
        "left",
        "top",
        "width",
        "height",
    }
)


def _validate_narrator_pip_face_box(value: object) -> None:
    if value is None:
        return
    if isinstance(value, list):
        if len(value) != 4:
            raise ValueError("invalid_narrator_pip_face_box")
        values: list[object] = list(value)
    elif isinstance(value, dict):
        if not value or any(
            key not in _NARRATOR_PIP_FACE_BOX_KEYS for key in value
        ):
            raise ValueError("invalid_narrator_pip_face_box")
        values = list(value.values())
    else:
        raise ValueError("invalid_narrator_pip_face_box")
    for item in values:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("invalid_narrator_pip_face_box")
        try:
            parsed = float(item)
        except (OverflowError, TypeError, ValueError) as exc:
            raise ValueError("invalid_narrator_pip_face_box") from exc
        if not math.isfinite(parsed) or not 0.0 <= parsed <= 1.0:
            raise ValueError("invalid_narrator_pip_face_box")


class StudioRunSpec(BaseModel):
    """Input contract for one orchestrator invocation.

    ``mode`` selects how ``inputs`` are interpreted:

    - ``single``: one input video producing one project in ``output_dir``.
    - ``batch_independent``: one independent project per input under
      ``<output_dir>/<video_stem>/``; failures do not abort the batch.
    - ``multi_source``: one project composed from ``MediaInputSpec`` roles via
      ``vf_core.multi_source.build_multi_source_timeline``.
    - ``short_from_long``: derives 9:16 Shorts from an existing
      ``source_job_state`` without re-running decup/ASR.
    - ``short_standalone``: runs a standalone vertical Short decup
      (``decup_profile="aggressive"`` unless explicitly overridden).
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    mode: StudioMode = "single"
    decup_engine: StudioDecupEngine = "vf_cut"
    ab_primary: DecupEngine = "vf_cut"
    decup_profile: DecupProfile = "balanced"
    decup_fail_policy: DecupFailPolicy = "best_effort_continue"
    decup_max_attempts: int = Field(default=4, ge=1, le=6)
    inputs: list[MediaInputSpec] = Field(default_factory=list)
    channel_profile: str = "default"
    recipe_slug: str = "youtube"
    edit_plan_path: str = ""
    planner_mode: PlannerMode = "llm_api"
    reuse_plan: bool = True
    stages: list[StageName] = Field(default_factory=lambda: list(DEFAULT_STAGES))
    render_melt: bool = False

    output_dir: str = ""
    workspace_root: str = ""
    shared_cache_dir: str = ""
    aspect_preset: AspectPreset = "landscape_16_9"
    auto_approve_clean: bool = False
    ingest_external_to_vault: bool = False
    use_cache: bool = True
    vault_data_dir: str = ""
    allow_external_fallback: bool = True
    audio_allow_external_fallback: bool = False
    offline: bool = False
    shared_broll_catalog_path: str = ""

    # Stage tuning (all optional; sensible channel-profile defaults apply).
    max_broll_slots: int = Field(default=0, ge=0)
    max_motion_fx: int = Field(default=0, ge=0)
    max_sfx: int = Field(default=4, ge=0)
    broll_limit: int = Field(default=3, ge=1, le=20)
    auto_graphic: bool = False
    motion_template: str = ""
    motion_items: list[dict[str, Any]] = Field(default_factory=list)
    graphics: list[dict[str, Any]] = Field(default_factory=list)
    broll_items: list[dict[str, Any]] = Field(default_factory=list)
    broll_allow_source_reuse: bool = False
    allow_synthetic_broll: bool = False
    b_roll_source: str = ""
    broll_source: str = ""
    audio_music: list[dict[str, Any]] = Field(default_factory=list)
    audio_sfx: list[dict[str, Any]] = Field(default_factory=list)

    # Multi-source narrator PiP (enabled explicitly or via narrator_pip=True).
    narrator_pip: bool = False
    narrator_pip_corner: Literal[
        "top_left", "top_right", "bottom_left", "bottom_right"
    ] = "bottom_right"
    narrator_pip_source: str = ""
    narrator_pip_face_box: list[float] | dict[str, float] | None = None
    narrator_pip_start_sec: float = Field(default=0.0, ge=0.0)
    narrator_pip_end_sec: float | None = Field(default=None, gt=0.0)

    # Optional Shorts derivation when "shorts" is present in ``stages``.
    short_count: int = Field(default=3, ge=0, le=10)
    short_windows: list[dict[str, Any]] = Field(default_factory=list)
    shorts_captions: bool = False
    source_job_state: str = ""

    # Validation/runtime knobs.
    strict_validation: bool = True
    min_free_gb: float | None = Field(default=None, ge=0.0)
    qa_timeout_sec: float = Field(default=0.0, ge=0.0)
    worker_timeout_sec: float = Field(default=1800.0, gt=0.0)
    stage_timeouts_sec: dict[str, float] = Field(default_factory=dict)

    @field_validator("mode", mode="before")
    @classmethod
    def _normalize_mode(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().lower().replace("-", "_")
            if cleaned in {"batch", "batch_independent"}:
                return "batch_independent"
            if cleaned in {
                "single",
                "multi_source",
                "short_from_long",
                "short_standalone",
            }:
                return cleaned
        return value

    @field_validator("decup_engine", mode="before")
    @classmethod
    def _normalize_engine(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().lower().replace("-", "_")
            if cleaned == "vf_decup":
                return "vf_decup"
            if cleaned in {"vf_cut", "vfcut"}:
                return "vf_cut"
            if cleaned == "ab":
                return "ab"
        return value

    @field_validator("ab_primary", mode="before")
    @classmethod
    def _normalize_ab_primary(cls, value: object) -> object:
        if value is None:
            return "vf_cut"
        if isinstance(value, str):
            cleaned = value.strip().lower().replace("-", "_")
            if cleaned == "vf_decup":
                return "vf_decup"
            if cleaned in {"vf_cut", "vfcut", ""}:
                return "vf_cut"
        return value

    @field_validator("decup_profile", mode="before")
    @classmethod
    def _normalize_profile(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            if cleaned in {"conservative", "balanced", "aggressive"}:
                return cleaned
        return value

    @field_validator("decup_fail_policy", mode="before")
    @classmethod
    def _normalize_decup_fail_policy(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().lower().replace("-", "_")
            if cleaned in {"best_effort_continue", "strict_stop"}:
                return cleaned
        return value

    @field_validator("planner_mode", mode="before")
    @classmethod
    def _normalize_planner_mode(cls, value: object) -> object:
        if value is None:
            return "llm_api"
        if isinstance(value, str):
            cleaned = value.strip().lower().replace("-", "_")
            if cleaned in {"llm_api", "explicit_plan", "off"}:
                return cleaned
        return value

    @field_validator(
        "recipe_slug",
        "edit_plan_path",
        "source_job_state",
        "shared_cache_dir",
        mode="before",
    )
    @classmethod
    def _normalize_plan_strings(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("recipe_slug", mode="after")
    @classmethod
    def _default_recipe_slug(cls, value: str) -> str:
        return value or "youtube"

    @field_validator("stages", mode="before")
    @classmethod
    def _normalize_stages(cls, value: object) -> object:
        if value is None:
            return list(DEFAULT_STAGES)
        if isinstance(value, str):
            raw_items: list[object] = [item.strip() for item in value.split(",") if item.strip()]
        elif isinstance(value, (list, tuple, set)):
            raw_items = list(value)
        else:
            return value
        normalized: list[str] = []
        for item in raw_items:
            key = str(item).strip().lower()
            key = _STAGE_ALIASES.get(key, key)
            if key and key not in normalized:
                normalized.append(key)
        return normalized

    @field_validator("inputs", mode="before")
    @classmethod
    def _normalize_inputs(cls, value: object) -> object:
        if value is None:
            return []
        if isinstance(value, (str, Path, MediaInputSpec)):
            value = [value]
        if not isinstance(value, (list, tuple)):
            return value
        normalized: list[object] = []
        for item in value:
            if isinstance(item, MediaInputSpec):
                normalized.append(item)
            elif isinstance(item, (str, Path)):
                normalized.append({"path": str(item), "role": "a_roll"})
            elif isinstance(item, dict):
                payload = dict(item)
                if "path" not in payload:
                    for alias in ("video_path", "video", "file", "source"):
                        if alias in payload:
                            payload["path"] = payload.pop(alias)
                            break
                normalized.append(payload)
            else:
                normalized.append(item)
        return normalized

    @field_validator("channel_profile", mode="before")
    @classmethod
    def _normalize_channel_profile(cls, value: object) -> object:
        if isinstance(value, dict):
            return str(value.get("name") or "default")
        if value is None:
            return "default"
        return str(value).strip() or "default"

    @field_validator("narrator_pip_corner", mode="before")
    @classmethod
    def _normalize_pip_corner(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().lower().replace("-", "_")
            if cleaned in {"top_left", "top_right", "bottom_left", "bottom_right"}:
                return cleaned
            if cleaned in {"", "auto"}:
                return "bottom_right"
        return value

    @field_validator("stage_timeouts_sec", mode="before")
    @classmethod
    def _validate_stage_timeouts(cls, value: object) -> object:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("invalid_stage_timeouts")
        cleaned: dict[str, float] = {}
        for raw_key, raw_value in value.items():
            key = str(raw_key or "").strip().lower()
            if not key:
                continue
            if isinstance(raw_value, bool):
                raise ValueError("invalid_stage_timeout")
            try:
                parsed = float(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValueError("invalid_stage_timeout") from exc
            if not math.isfinite(parsed) or parsed <= 0.0:
                raise ValueError("invalid_stage_timeout")
            cleaned[key] = parsed
        return cleaned

    @field_validator("narrator_pip_face_box", mode="before")
    @classmethod
    def _validate_pip_face_box_field(cls, value: object) -> object:
        _validate_narrator_pip_face_box(value)
        return value

    @model_validator(mode="after")
    def _validate_narrator_pip(self) -> StudioRunSpec:
        if (
            self.narrator_pip_end_sec is not None
            and self.narrator_pip_end_sec <= self.narrator_pip_start_sec
        ):
            raise ValueError("invalid_narrator_pip_bounds")
        _validate_narrator_pip_face_box(self.narrator_pip_face_box)
        return self

    def ordered_stages(self) -> list[StageName]:
        """Return requested stages in the fixed pipeline order."""
        selected = set(self.stages)
        return [stage for stage in FIXED_STAGE_ORDER if stage in selected]

    def media_inputs(self) -> list[MediaInputSpec]:
        return list(self.inputs)

    def primary_input(self) -> MediaInputSpec:
        """Choose the decup/base video priority input deterministically."""
        preferred_roles = ("a_roll", "audio_narrator", "screen", "b_roll_source")
        for role in preferred_roles:
            for item in self.inputs:
                if item.role == role:
                    return item
        if not self.inputs:
            raise ValueError("missing_inputs")
        return self.inputs[0]


class StudioRunReport(BaseModel):
    """Structured outcome of one orchestrator invocation."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ok: bool = False
    mode: StudioMode | str = ""
    run_id: str = ""
    output_dir: str = ""
    input_path: str = ""
    input_paths: list[str] = Field(default_factory=list)
    job_state_path: str = ""
    final_kdenlive_path: str = ""
    decup_engine: StudioDecupEngine = "vf_cut"
    decup_profile: DecupProfile = "balanced"
    channel_profile: str = "default"
    stages_requested: list[str] = Field(default_factory=list)
    stages_completed: list[str] = Field(default_factory=list)
    recipe_slug: str = ""
    aspect_preset: AspectPreset = "landscape_16_9"
    stages_skipped: list[str] = Field(default_factory=list)
    stages_reused: list[str] = Field(default_factory=list)
    stages_executed: list[str] = Field(default_factory=list)
    stages_failed: list[str] = Field(default_factory=list)
    errors: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    manifests: dict[str, str] = Field(default_factory=dict)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    cache_key: str = ""
    cache_hit: bool = False
    cache_dir: str = ""
    dashboard_path: str = ""
    youtube_upload_path: str = ""
    qa_sheet_path: str = ""
    validation: dict[str, Any] = Field(default_factory=dict)
    melt_render: dict[str, Any] = Field(default_factory=dict)
    timings_sec: dict[str, float] = Field(default_factory=dict)
    run_summary_path: str = ""
    elapsed_sec: float = 0.0
    item_index: int | None = None
    items: list[StudioRunReport] = Field(default_factory=list)

    @property
    def results(self) -> list[StudioRunReport]:
        """Alias for ``items`` used by batch callers."""
        return self.items

    @property
    def completed_stages(self) -> list[str]:
        return self.stages_completed

    @property
    def skipped_stages(self) -> list[str]:
        return self.stages_skipped

    @property
    def failed_stages(self) -> list[str]:
        return self.stages_failed

    @property
    def completed(self) -> list[StudioRunReport]:
        """Batch items that completed successfully."""
        return [item for item in self.items if item.ok]

    @property
    def failed(self) -> list[StudioRunReport]:
        """Batch items that failed in isolation."""
        return [item for item in self.items if not item.ok]

    @property
    def final_path(self) -> str:
        return self.final_kdenlive_path

    @property
    def error_code(self) -> str:
        if not self.errors:
            return ""
        first = self.errors[0]
        return str(first.get("code") or first.get("error_code") or "")

    @property
    def error(self) -> str:
        if not self.errors:
            return ""
        first = self.errors[0]
        return str(first.get("message") or first.get("error") or "")


StudioRunReport.model_rebuild()
BatchRunReport = StudioRunReport


class RunSummary(BaseModel):
    """Strict compact summary written as ``run_summary.json``."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    ok: bool = True
    mode: str = ""
    recipe: str = ""
    decup_engine: str = ""
    decup_profile: str = ""
    aspect_preset: str = ""
    failed_stage: str = ""
    error_code: str = ""
    timings_sec: dict[str, float] = Field(default_factory=dict)
    counts: dict[str, int] = Field(default_factory=dict)
    cache_stats: dict[str, Any] = Field(default_factory=dict)
    validation_ok: bool = False
    validation_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    artifacts: dict[str, str] = Field(default_factory=dict)
    stages_reused: list[str] = Field(default_factory=list)
    stages_executed: list[str] = Field(default_factory=list)


__all__ = [
    "BatchRunReport",
    "DEFAULT_STAGES",
    "DecupFailPolicy",
    "FIXED_STAGE_ORDER",
    "PlannerMode",
    "RunSummary",
    "StageName",
    "StudioDecupEngine",
    "StudioMode",
    "StudioRunReport",
    "StudioRunSpec",
]
