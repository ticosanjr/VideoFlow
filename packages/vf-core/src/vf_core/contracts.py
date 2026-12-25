"""Universal Pydantic contracts and atomic JSON I/O."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal, TypeVar
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

T = TypeVar("T", bound=BaseModel)

CaptionSize = Literal["pequena", "media", "grande"]
CaptionPosition = Literal["bottom", "lower_third", "center"]

DecupEngine = Literal["vf_cut", "vf_decup"]
DecupProfile = Literal["conservative", "balanced", "aggressive"]
AspectPreset = Literal["landscape_16_9", "portrait_9_16", "square_1_1"]
MediaInputRole = Literal["a_roll", "b_roll_source", "audio_narrator", "screen"]


def validate_source_url(value: str) -> str:
    """Reject malformed/truncated source URLs (empty means unknown)."""
    if not value:
        return value
    if any(character.isspace() for character in value):
        raise ValueError("source_url must not contain whitespace")
    if not value.startswith(("http://", "https://")):
        raise ValueError("source_url must start with http:// or https://")
    if "..." in value:
        raise ValueError("source_url looks truncated ('...')")
    return value


class EditedWord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    word: str
    edited_start_sec: float = Field(ge=0.0)
    edited_end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(ge=0.0)
    clip_id: str = ""
    prob: float = Field(default=1.0, ge=0.0, le=1.0)
    timing_source: Literal["whisper", "ctc"] = "whisper"

    @model_validator(mode="after")
    def _check_bounds(self) -> EditedWord:
        if self.edited_end_sec < self.edited_start_sec:
            raise ValueError("edited_end_sec must be >= edited_start_sec")
        if self.source_end_sec < self.source_start_sec:
            raise ValueError("source_end_sec must be >= source_start_sec")
        return self


class EditedSentence(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: int = Field(ge=0)
    clip_id: str = ""
    edited_start_sec: float = Field(ge=0.0)
    edited_end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(ge=0.0)
    text: str
    words: list[EditedWord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_bounds(self) -> EditedSentence:
        if self.edited_end_sec < self.edited_start_sec:
            raise ValueError("edited_end_sec must be >= edited_start_sec")
        if self.source_end_sec < self.source_start_sec:
            raise ValueError("source_end_sec must be >= source_start_sec")
        return self


class EditedTranscript(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    origin: Literal["vf_cut", "vf_decup", "fallback_asr"] = "vf_cut"
    language: str = "pt"
    source_video: str = Field(min_length=1)
    edited_video: str = ""
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    edited_duration_sec: float = Field(ge=0.0)
    sentences: list[EditedSentence] = Field(default_factory=list)


class MediaInputSpec(BaseModel):
    """A single media input that composes a project timeline."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    path: str = Field(min_length=1)
    role: MediaInputRole = "a_roll"
    label: str = ""
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> MediaInputSpec:
        if self.end_sec is not None and self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be > start_sec")
        return self


ProjectInputSpec = MediaInputSpec


class SafeAreaSpec(BaseModel):
    """Protected UI margins for a given aspect preset."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    aspect: AspectPreset
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    top_px: int = Field(ge=0)
    bottom_px: int = Field(ge=0)
    left_px: int = Field(ge=0)
    right_px: int = Field(ge=0)


_SAFE_AREA_PRESETS: dict[AspectPreset, dict[str, int]] = {
    "landscape_16_9": {
        "width": 1920,
        "height": 1080,
        "top_px": 54,
        "bottom_px": 54,
        "left_px": 96,
        "right_px": 96,
    },
    "portrait_9_16": {
        "width": 1080,
        "height": 1920,
        "top_px": 180,
        "bottom_px": 480,
        "left_px": 60,
        "right_px": 160,
    },
    "square_1_1": {
        "width": 1080,
        "height": 1080,
        "top_px": 54,
        "bottom_px": 54,
        "left_px": 54,
        "right_px": 54,
    },
}


def safe_area_for(aspect: AspectPreset) -> SafeAreaSpec:
    """Return the deterministic safe-area margins for ``aspect``."""
    values = _SAFE_AREA_PRESETS.get(aspect)
    if values is None:
        raise ValueError(f"unsupported aspect preset: {aspect}")
    return SafeAreaSpec(aspect=aspect, **values)


class AssetTimingMeta(BaseModel):
    """Timing metadata shared between visual assets and SFX alignment."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    duration_ms: int = Field(ge=0)
    peak_frame_ms: int = Field(default=0, ge=0)
    aspect: AspectPreset = "landscape_16_9"
    has_alpha: bool = False
    content_hash: str = ""


class VaultEnumCatalog(BaseModel):
    """Closed enum catalog exposed by vf-vault to LLM callers."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    tags_by_type: dict[str, list[str]]
    labels: list[str]
    audio_ids: dict[str, list[str]]
    updated_at_utc: str


class AssetEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    stage: Literal["captions", "broll", "motion", "audio", "shorts"]
    kind: Literal["video", "image", "card", "audio", "music", "sfx", "subtitle"]
    path: str = Field(min_length=1)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    duration_sec: float = Field(gt=0.0)
    z_hint: int = Field(default=10, ge=0, le=50)
    has_alpha: bool = False
    provider: str = "local"
    creator: str = ""
    license: str = "unknown"
    license_version: str = ""
    source_url: str = ""
    approved: bool = True
    screen_zone: Literal["bottom", "top", "left", "right", "center", "fullscreen", ""] = ""
    meta: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_range(self) -> AssetEntry:
        if self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be > start_sec")
        validate_source_url(self.source_url)
        return self


class StageManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    stage: Literal["captions", "broll", "motion", "audio", "shorts"]
    base_video: str = Field(min_length=1)
    assets: list[AssetEntry] = Field(default_factory=list)
    kdenlive_path: str = ""
    preview_path: str = ""
    created_at_utc: str = Field(min_length=1)
    meta: dict[str, Any] = Field(default_factory=dict)


class JobState(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    job_id: str = Field(min_length=1)
    project_dir: str = Field(min_length=1)
    source_video: str = Field(min_length=1)
    base_video: str = ""
    base_timeline_path: str = ""
    edited_transcript_path: str = ""
    source_transcript_path: str = ""
    audio_envelope_path: str = ""
    scene_map_path: str = ""
    channel_profile: str = ""
    hide_v1: bool = False
    text_corrections: dict[str, str] = Field(default_factory=dict)
    glossary: list[str] = Field(default_factory=list)
    cut_aligned_words_path: str = ""
    kdenlive_path: str = ""
    completed_stages: list[str] = Field(default_factory=list)
    skipped_stages: list[str] = Field(default_factory=list)
    stale_stages: list[str] = Field(default_factory=list)
    layout_version: int = 1
    video_fingerprint: str = ""
    manifests: dict[str, str] = Field(default_factory=dict)
    decup_engine: DecupEngine = "vf_cut"
    aspect_preset: AspectPreset = "landscape_16_9"
    safe_area: SafeAreaSpec | None = None
    inputs: list[MediaInputSpec] = Field(default_factory=list)


class AudioEnvelope(BaseModel):
    """Edited-timeline RMS envelope shared via the JobState bus."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    sample_rate: int = 16000
    hop_ms: int = 10
    noise_floor_db: float = -55.0
    rms_db_10ms: list[float] = Field(default_factory=list)


def _resolve_bus_path(job: JobState, raw: str) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    return Path(job.project_dir).expanduser() / path


def load_audio_envelope(
    source: JobState | Path | str,
) -> AudioEnvelope | None:
    """Load the edited audio envelope referenced by a job, if any.

    Accepts a ``JobState``, a path to a job-state JSON or a direct
    path to an envelope JSON. Returns ``None`` when the bus field is
    empty or the file does not exist (never raises).
    """
    if isinstance(source, JobState):
        if not source.audio_envelope_path:
            return None
        target = _resolve_bus_path(source, source.audio_envelope_path)
        if not target.is_file():
            return None
        try:
            return read_json_model(target, AudioEnvelope)
        except (OSError, ValueError, ValidationError):
            return None
    path = Path(source).expanduser()
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if "audio_envelope_path" in payload or "job_id" in payload:
        try:
            job = JobState.model_validate(payload)
        except ValidationError:
            return None
        return load_audio_envelope(job)
    try:
        return AudioEnvelope.model_validate(payload)
    except ValidationError:
        return None


class ReviewItem(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    kind: Literal["video", "image", "audio", "card"]
    local_path: str = Field(min_length=1)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    spoken_context: str = ""
    title: str = ""
    note: str = ""
    creator: str = ""
    license: str = ""
    license_version: str = ""
    provider: str = ""
    source_url: str = ""
    motion: str = ""
    slot_index: int = Field(default=-1)
    candidate_id: str = ""
    anchor_word: str = ""
    anchor_word_sec: float | None = None
    covered_text: str = ""
    alternatives: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_source_url(self) -> ReviewItem:
        if self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be > start_sec")
        validate_source_url(self.source_url)
        return self


class KdenliveGuide(BaseModel):
    """Native Kdenlive timeline guide marker."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    pos: int = Field(ge=0)
    comment: str = Field(min_length=1)
    type: int = Field(default=0, ge=0, le=8)


def write_json_atomic(
    path: Path,
    model_or_dict: BaseModel | dict[str, Any],
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        model_or_dict.model_dump(mode="json")
        if isinstance(model_or_dict, BaseModel)
        else model_or_dict
    )
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def read_json_model(path: Path, model_cls: type[T]) -> T:
    text = Path(path).read_text(encoding="utf-8-sig")
    return model_cls.model_validate_json(text)
