"""Pydantic contracts for vf-shorts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

ShortLayout = Literal[
    "auto",
    "full_face",
    "split_screen",
    "screen_speaker_split",
    "faceless_broll",
    "broll_with_face_pip",
]
ShortSourceMode = Literal["from_long_job", "standalone_vertical"]


class ShortHookCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    duration_sec: float = Field(gt=0.0)
    score: float = 0.0
    text: str = ""
    recommended_layout: ShortLayout = "full_face"
    signals: list[str] = Field(default_factory=list)
    has_face_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    pip_corner_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    screen_recording_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    framing_warning: str = ""

    @model_validator(mode="after")
    def _check_bounds(self) -> ShortHookCandidate:
        if self.end_sec <= self.start_sec:
            raise ValueError("hook_invalid_bounds")
        return self


class FaceTrackPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    time_sec: float = Field(ge=0.0)
    cx: float = Field(ge=0.0, le=1.0)
    cy: float = Field(ge=0.0, le=1.0)
    bw: float = Field(default=0.0, ge=0.0, le=1.0)
    bh: float = Field(default=0.0, ge=0.0, le=1.0)
    in_corner: bool = False
    detected: bool = True


class ShortCreateResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    short_name: str = ""
    output_dir: str = ""
    kdenlive_path: str = ""
    job_state_path: str = ""
    base_timeline_path: str = ""
    edited_transcript_path: str = ""
    layout: ShortLayout = "full_face"
    effective_layout: ShortLayout = "full_face"
    source_mode: ShortSourceMode = "from_long_job"
    safe_area: dict[str, Any] = Field(default_factory=dict)
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    duration_sec: float = Field(default=0.0, ge=0.0)
    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    face_points: int = Field(default=0, ge=0)
    subtitle_ass_path: str = ""
    tracking_method: str = ""
    tracking_mode: str = ""
    speaker_cx_median: float = Field(default=0.5, ge=0.0, le=1.0)
    qa_sheet_path: str = ""
    upload_md_path: str = ""
    segment_tracking: list[dict[str, Any]] = Field(default_factory=list)
    recommended_caption_size: str = "grande"
    recommended_caption_position: str = "lower_third"
    bottom_media_repeat_factor: float = Field(default=0.0, ge=0.0)
    adapted_non_screen_segments_count: int = Field(default=0, ge=0)
    pip_segments_count: int = Field(default=0, ge=0)
    layout_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_bounds(self) -> ShortCreateResult:
        if self.end_sec > 0.0 and self.end_sec < self.start_sec:
            raise ValueError("short_result_invalid_bounds")
        return self
