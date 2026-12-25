"""Pydantic contracts for vf-broll."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

FitMode = Literal["auto", "cover", "blur_bg", "custom_bg"]
KenBurnsMotion = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "tilt_down",
    "diagonal_kb",
    "slide_in_right",
    "slide_in_bottom",
    "static",
]
BrollKind = Literal["video", "image"]
PipCorner = Literal[
    "top_left",
    "top_right",
    "bottom_left",
    "bottom_right",
]
BrollProvider = Literal[
    "approved",
    "vf_vault",
    "pexels",
    "pixabay",
    "unsplash",
    "coverr",
    "openverse",
    "wikimedia",
    "archive",
    "nasa",
    "local",
]


class BrollCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    candidate_id: str = Field(min_length=1)
    kind: BrollKind
    provider: BrollProvider
    title: str = ""
    creator: str = ""
    license: str = "unknown"
    license_version: str = ""
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)
    attribution_required: bool = False
    download_location: str = ""
    source_url: str = ""
    download_url: str = ""
    local_path: str = ""
    width: int = Field(default=0, ge=0)
    height: int = Field(default=0, ge=0)
    duration_sec: float = Field(default=0.0, ge=0.0)
    query: str = ""
    asset_id: int = Field(default=0, ge=0)
    peak_frame_ms: int = Field(default=0, ge=0)
    has_alpha: bool = False
    tags: list[str] = Field(default_factory=list)


class BrollSlotSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    spoken_context: str = ""
    suggested_queries: list[str] = Field(
        default_factory=list,
        min_length=1,
        max_length=3,
    )
    recommended_kind: BrollKind = "video"
    suggested_motion: KenBurnsMotion = "zoom_in"
    score: float = 0.0
    signals: list[str] = Field(default_factory=list)
    anchor_word: str = ""
    anchor_word_sec: float = 0.0
    anchor_lead_sec: float = Field(default=0.5, ge=0.0, le=1.0)
    covered_text: str = ""
    transition: Literal["auto", "fade", "cut"] = "auto"

    @model_validator(mode="after")
    def _check_bounds(self) -> BrollSlotSuggestion:
        if self.end_sec <= self.start_sec:
            raise ValueError("slot_invalid_bounds")
        return self


class BrollPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    asset_id: str = Field(default="", pattern=r"^[a-zA-Z0-9_-]{0,64}$")
    candidate_id: str = ""
    local_path: str = ""
    kind: BrollKind = "video"
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    source_in_sec: float = Field(default=0.0, ge=0.0)
    motion: KenBurnsMotion = "zoom_in"
    zoom_factor: float = Field(default=1.06, ge=1.0, le=1.18)
    fade_in_sec: float = Field(default=0.20, ge=0.0, le=1.0)
    fade_out_sec: float = Field(default=0.20, ge=0.0, le=1.0)
    transition: Literal["auto", "fade", "cut"] = "auto"
    transition_in: Literal["", "cut", "fade", "slide_right", "slide_up"] = ""
    transition_out: Literal["", "cut", "fade", "slide_right", "slide_up"] = ""
    z_hint: int = Field(default=10, ge=1, le=35)
    approved: bool = True
    spoken_context: str = ""
    title: str = ""
    provider: str = "local"
    creator: str = ""
    license: str = "unknown"
    license_version: str = ""
    source_url: str = ""
    fit_mode: FitMode = "auto"
    background_image_path: str = ""
    anchor_word: str = ""
    anchor_word_sec: float | None = None
    anchor_lead_sec: float = Field(default=0.5, ge=0.0, le=1.0)
    covered_text: str = ""
    query: str = ""
    anchor_phrase: str = ""
    duration_sec: float | None = Field(default=None, gt=0.0)
    alternatives: list[dict[str, Any]] = Field(default_factory=list)
    pip_narrator: bool = False
    pip_corner: PipCorner = "bottom_right"
    pip_source_path: str = ""
    pip_face_box: list[float] | None = None
    vault_asset_id: int = Field(default=0, ge=0)
    peak_frame_ms: int = Field(default=0, ge=0)
    has_alpha: bool = False
    tags: list[str] = Field(default_factory=list)
    use_vault_broll: bool = False

    @field_validator("pip_corner", mode="before")
    @classmethod
    def _normalize_pip_corner(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        cleaned = value.strip().lower().replace("-", "_")
        if cleaned == "auto":
            return "bottom_right"
        return cleaned

    @model_validator(mode="after")
    def _check_bounds(self) -> BrollPlacement:
        if self.anchor_phrase.strip():
            # Bounds are resolved at apply time via locate_phrase;
            # explicit bounds, when given, must still be valid.
            if self.end_sec and self.end_sec <= self.start_sec:
                raise ValueError("placement_invalid_bounds")
        elif self.end_sec <= self.start_sec:
            raise ValueError("placement_invalid_bounds")
        if not self.local_path and not self.candidate_id:
            raise ValueError("missing_broll_local_path")
        return self


class BrollApplyResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    output_dir: str = ""
    kdenlive_path: str = ""
    manifest_path: str = ""
    review_html_path: str = ""
    job_state_path: str = ""
    placement_count: int = Field(default=0, ge=0)
    approved_count: int = Field(default=0, ge=0)
    warnings: list[str] = Field(default_factory=list)
    duplicate_sources: list[str] = Field(default_factory=list)
    applied_video_paths: list[str] = Field(default_factory=list)
