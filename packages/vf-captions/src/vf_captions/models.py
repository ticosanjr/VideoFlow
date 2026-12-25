"""Pydantic contracts for selective caption generation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)
from vf_core.contracts import CaptionPosition, CaptionSize

from .presets import CaptionStylePreset

CaptionMode = Literal["full", "first_30s", "smart", "ranges"]


class SmartCaptionMoment(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    score: float
    is_hook: bool = False
    preset: str = ""
    text: str = ""
    signals: list[str] = Field(default_factory=list)
    caption_size: CaptionSize | None = None
    caption_position: CaptionPosition | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> SmartCaptionMoment:
        if self.end_sec <= self.start_sec:
            raise ValueError("moment_invalid_bounds")
        return self


class CaptionRange(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    preset: str = ""
    caption_size: CaptionSize | None = None
    caption_position: CaptionPosition | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> CaptionRange:
        if self.end_sec <= self.start_sec:
            raise ValueError("range_invalid_bounds")
        return self


class CaptionWordTiming(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    text: str = Field(
        validation_alias=AliasChoices("text", "word"),
    )
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    line_index: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _check_bounds(self) -> CaptionWordTiming:
        if self.end_sec < self.start_sec:
            raise ValueError("word_invalid_bounds")
        return self


class CaptionChunk(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    words: list[CaptionWordTiming] = Field(min_length=1)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    preset: CaptionStylePreset
    avoid_bottom_overlap: bool = False
    caption_size: CaptionSize | None = None
    caption_position: CaptionPosition | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> CaptionChunk:
        if self.end_sec < self.start_sec:
            raise ValueError("chunk_invalid_bounds")
        return self


class CaptionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    source_video: str = ""
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps_num: int = Field(default=30, gt=0)
    fps_den: int = Field(default=1, gt=0)
    preset: str = "auto"
    font_resolved: str = ""
    caption_size: CaptionSize = "media"
    caption_position: CaptionPosition = "bottom"
    sizes_used: list[str] = Field(default_factory=list)
    caption_mode: CaptionMode = "full"
    highlight_mode: Literal["active_word", "karaoke_fill"] = "active_word"
    tail_linger_sec: float = Field(default=0.22, ge=0.0)
    timing_offset_ms: int = 0
    selected_moments: list[SmartCaptionMoment] = Field(default_factory=list)
    range_presets: list[dict[str, Any]] = Field(default_factory=list)
    reused_cut_alignments: int = Field(default=0, ge=0)
    reused_cut_alignments_unit: str = "sentences"
    reused_cut_words_count: int = Field(default=0, ge=0)
    selection_diff: list[dict[str, Any]] = Field(default_factory=list)
    collision_shifts: int = Field(default=0, ge=0)
    clamped_chunks_count: int = Field(default=0, ge=0)
    chunks: list[CaptionChunk] = Field(default_factory=list)
    dialogue_count: int = Field(default=0, ge=0)


class CaptionGenerateResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    kdenlive_path: str = ""
    ass_path: str = ""
    srt_path: str = ""
    manifest_path: str = ""
    job_state_path: str = ""
    caption_plan_path: str = ""
    preset_used: str = ""
    font_resolved: str = ""
    chunk_count: int = Field(default=0, ge=0)
    dialogue_count: int = Field(default=0, ge=0)
    transcript_origin: str = ""
    alignment_applied: bool = False
    aligned_sentences: int = Field(default=0, ge=0)
    reused_cut_alignments: int = Field(default=0, ge=0)
    reused_cut_alignments_unit: str = "sentences"
    reused_cut_words_count: int = Field(default=0, ge=0)
    selection_diff: list[dict[str, Any]] = Field(default_factory=list)
    collision_shifts: int = Field(default=0, ge=0)
    clamped_chunks_count: int = Field(default=0, ge=0)
    reuse_reason: str = ""
    effective_tail_linger_sec: float = Field(default=0.0, ge=0.0)
    tail_linger_note: str = ""
    warnings: list[str] = Field(default_factory=list)
    range_presets: list[dict[str, Any]] = Field(default_factory=list)
    alignment_reason: str = ""
    caption_mode: CaptionMode = "full"
    caption_size: CaptionSize = "media"
    caption_position: CaptionPosition = "bottom"
    sizes_used: list[str] = Field(default_factory=list)
    selected_moments: list[SmartCaptionMoment] = Field(default_factory=list)
