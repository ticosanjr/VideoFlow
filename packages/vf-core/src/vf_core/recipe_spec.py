"""Structured recipe metadata parser for VideoFlow Studio recipes."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .contracts import AspectPreset

_BLOCK_OPEN = "<!-- recipe_spec:json"
_BLOCK_CLOSE = "-->"
_SLUG_RE = r"^[a-z0-9][a-z0-9_-]{1,63}$"

RecipeVideoKind = Literal[
    "youtube_long",
    "short_vertical",
    "dark_faceless",
    "tech_demo",
    "news",
    "tutorial",
]
RecipeCameraFx = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "punch_in",
    "punch_out",
    "drift_pan",
    "jump_punch_in",
    "snap_zoom_in",
    "snap_zoom_out",
    "micro_drift",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out",
]
RecipeCaptionsMode = Literal["off", "smart", "full"]
RecipePipMode = Literal["auto", "none", "always"]


class RecipeSpecError(ValueError):
    """Explicit fail-closed error raised while loading a recipe spec."""


class RecipeSpec(BaseModel):
    """Structured metadata block embedded at the top of ``recipes/*.md``."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    slug: str = Field(pattern=_SLUG_RE)
    name: str = Field(min_length=1)
    video_kind: RecipeVideoKind
    aspect_preset: AspectPreset = "landscape_16_9"
    decup_profile: Literal["conservative", "balanced", "aggressive"] = "balanced"
    hide_v1: bool = False
    pip_mode: RecipePipMode = "auto"
    caption_preset: str = ""
    broll_enabled: bool = True
    broll_cadence_sec: tuple[float, float] = (12.0, 35.0)
    broll_duration_sec: tuple[float, float] = (2.5, 8.0)
    broll_coverage_target: tuple[float, float] = (0.15, 0.55)
    allow_pip_narrator: bool = True
    mograph_enabled: bool = True
    allowed_mograph_templates: list[str]
    mograph_cadence_sec: tuple[float, float] = (20.0, 60.0)
    mograph_duration_sec: tuple[float, float] = (2.5, 6.0)
    allow_site_3d: bool = True
    camera_fx_enabled: bool = True
    allowed_camera_fx: list[RecipeCameraFx]
    camera_fx_cadence_sec: tuple[float, float] = (10.0, 30.0)
    sfx_enabled: bool = True
    sfx_cooldown_uses: int = Field(default=3, ge=0)
    sfx_min_gap_sec: float = Field(default=3.0, ge=0.0)
    sfx_allowed_tags: list[str] = Field(default_factory=list)
    music_enabled: bool = True
    music_duck_gain_db: float = -28.0
    music_base_gain_db: float = -18.0
    music_allowed_tags: list[str] = Field(default_factory=list)
    captions_mode: RecipeCaptionsMode = "smart"
    editorial_instructions_md: str = ""

    @field_validator(
        "broll_cadence_sec",
        "broll_duration_sec",
        "mograph_cadence_sec",
        "mograph_duration_sec",
        "camera_fx_cadence_sec",
    )
    @classmethod
    def _validate_bounds(
        cls,
        value: tuple[float, float],
    ) -> tuple[float, float]:
        low, high = value
        if low < 0.0 or high < 0.0:
            raise ValueError("invalid_negative_bounds")
        if low > high:
            raise ValueError("invalid_bounds")
        return value

    @field_validator("caption_preset")
    @classmethod
    def _clean_caption_preset(cls, value: str) -> str:
        return str(value or "").strip()

    @field_validator("pip_mode", mode="before")
    @classmethod
    def _normalize_pip_mode(cls, value: object) -> object:
        if value is None:
            return "auto"
        if isinstance(value, str):
            cleaned = value.strip().lower().replace("-", "_")
            if cleaned in {"", "auto"}:
                return "auto"
            if cleaned in {"none", "off"}:
                return "none"
            if cleaned in {"always", "full", "on"}:
                return "always"
        return value

    @field_validator("broll_coverage_target")
    @classmethod
    def _validate_coverage_target(
        cls,
        value: tuple[float, float],
    ) -> tuple[float, float]:
        low, high = value
        if low < 0.0 or high > 1.0 or low > high:
            raise ValueError("invalid_broll_coverage_target")
        return value

    @model_validator(mode="after")
    def _validate_gain_relations(self) -> RecipeSpec:
        if not (
            math.isfinite(self.music_duck_gain_db)
            and math.isfinite(self.music_base_gain_db)
        ):
            raise ValueError("invalid_music_gain_db")
        if self.music_duck_gain_db > self.music_base_gain_db:
            raise ValueError("music_duck_gain_db_must_not_exceed_base_gain_db")
        return self


def _extract_recipe_block(text: str) -> tuple[str, str]:
    stripped = text.lstrip()
    if not stripped.startswith(_BLOCK_OPEN):
        raise RecipeSpecError("missing_recipe_spec_block")
    remainder = stripped[len(_BLOCK_OPEN) :]
    close_index = remainder.find(_BLOCK_CLOSE)
    if close_index < 0:
        raise RecipeSpecError("unterminated_recipe_spec_block")
    json_text = remainder[:close_index].strip()
    body = remainder[close_index + len(_BLOCK_CLOSE) :].strip()
    if not json_text:
        raise RecipeSpecError("invalid_recipe_spec_json: empty block")
    return json_text, body


def load_recipe_spec(path: Path) -> RecipeSpec:
    """Read ``<!-- recipe_spec:json ... -->`` from the top of a recipe file."""
    source = Path(path).expanduser()
    try:
        text = source.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise RecipeSpecError(f"recipe_not_found: {source}") from exc
    json_text, body = _extract_recipe_block(text)
    try:
        payload = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise RecipeSpecError(f"invalid_recipe_spec_json: {exc}") from exc
    if not isinstance(payload, dict):
        raise RecipeSpecError("invalid_recipe_spec_json: root must be an object")
    spec = RecipeSpec.model_validate(payload)
    if body:
        spec = spec.model_copy(update={"editorial_instructions_md": body})
    return spec


__all__ = [
    "RecipeCameraFx",
    "RecipeCaptionsMode",
    "RecipePipMode",
    "RecipeSpec",
    "RecipeSpecError",
    "RecipeVideoKind",
    "load_recipe_spec",
]
