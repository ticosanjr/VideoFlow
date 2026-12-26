"""Pydantic models and exact rational helpers for vf_decup v6.0.

Contract audit (Fase 1, vf-core + sibling MCPs):
- ``vf_core.contracts.JobState.cut_aligned_words_path`` stores the path to the
  aligned words file. Sibling consumers (vf-shorts ``_propagate_aligned_words``
  and vf-captions) expect ``aligned_words.json`` to be a JSON object with a
  ``version`` string and an ``entries`` mapping
  ``clip_key -> [{"text": str, "start_sample": int, "end_sample": int, ...}]``
  using 48 kHz source-clock samples (extra keys are preserved). Consumers
  filter ``start_sample/48000`` / ``end_sample/48000`` against their window.
- ``EditedTranscript`` (vf_core.contracts): ``schema_version=1``, ``origin``,
  ``language``, ``source_video``, ``edited_video``, ``fps_num``, ``fps_den``,
  ``width``, ``height``, ``edited_duration_sec`` and ``sentences`` with
  ``EditedSentence``/``EditedWord`` using edited/source start/end seconds.
- ``edited_audio_envelope.json`` is ``vf_core.contracts.AudioEnvelope``:
  ``schema_version=1``, ``sample_rate=16000``, ``hop_ms=10``,
  ``noise_floor_db``, ``rms_db_10ms: list[float]``.
- ``base_timeline.json`` is ``vf_core.envelope.BaseTimeline``:
  ``schema_version=1``, ``source_video``, ``edited_duration_sec``,
  ``profile: KdenliveProfile``, ``assets: list[KdenliveAsset]``,
  ``tracks: list[KdenliveTrackSpec]``.
"""

from __future__ import annotations

import math
from fractions import Fraction
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SAMPLE_RATE = 48000
ANALYSIS_SAMPLE_RATE = 16000
MIN_SEGMENT_MS = 120
PLAN_VERSION = "0.5"
SUPPORTED_PLAN_VERSIONS = frozenset({"0.5", "6.0"})

Aggressiveness = Literal["relaxed", "balanced", "tight"]
CutMode = Literal["hard", "j_cut", "l_cut"]
AsrBackend = Literal["faster_whisper", "crisper_whisper"]
RemovalReason = Literal["silence", "discard", "word", "trim", "retake", "range"]
ClipKind = Literal["speech", "non_speech_audio"]
ClipFlag = Literal[
    "HALLUCINATION",
    "FILLER",
    "ABORTED",
    "RETAKE_CANDIDATE",
    "INTERNAL_STUTTER",
    "NON_SPEECH_AUDIO",
    "EMPTY_ASR_CHECK",
    "INTERNAL_RESTART",
    "COUGH_OR_VOCAL_NOISE",
]
ReviewFlagKind = Literal[
    "internal_stutter",
    "non_speech_audio",
    "paraphrase_warning",
    "empty_asr_check",
    "internal_restart",
    "unique_word_recall_guard",
]
ResidualKind = Literal[
    "consecutive_word",
    "cross_cut_echo",
    "bigram_stutter",
    "ngram_repeat",
    "similar_sentence",
    "containment_retake",
    "fragmented_retake",
    "boundary_overlap",
    "short_boundary_echo",
    "aborted_clip",
    "internal_restart",
]
PlanStatus = Literal[
    "ok",
    "ok_with_advisories",
    "needs_review",
    "needs_confirmation",
    "needs_cleanup",
]


def _round_fraction(value: Fraction) -> int:
    """Round a non-negative Fraction half up."""
    if value < 0:
        raise ValueError("negative values are not supported")
    return (value.numerator * 2 + value.denominator) // (2 * value.denominator)


def _validate_rate(fps_num: int, fps_den: int, sample_rate: int) -> None:
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("fps must be positive")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")


def frame_to_sample(
    frame: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int = SAMPLE_RATE,
) -> int:
    """Convert an integral frame boundary to an integral audio sample boundary."""
    if frame < 0:
        raise ValueError("frame must be >= 0")
    _validate_rate(fps_num, fps_den, sample_rate)
    return _round_fraction(Fraction(frame * sample_rate * fps_den, fps_num))


def sample_to_frame(
    sample: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int = SAMPLE_RATE,
) -> int:
    """Convert an audio sample boundary to the nearest frame boundary."""
    if sample < 0:
        raise ValueError("sample must be >= 0")
    _validate_rate(fps_num, fps_den, sample_rate)
    return _round_fraction(Fraction(sample * fps_num, sample_rate * fps_den))


def seconds_to_samples(seconds: float, sample_rate: int = SAMPLE_RATE) -> int:
    """Convert seconds to the nearest sample boundary using half-up rounding."""
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("seconds must be finite and >= 0")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return _round_fraction(Fraction(str(seconds)) * sample_rate)


def samples_to_seconds(sample: int, sample_rate: int = SAMPLE_RATE) -> float:
    """Convert a sample boundary to seconds."""
    if sample < 0:
        raise ValueError("sample must be >= 0")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return sample / sample_rate


class SpacingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    word_gap_ms: int = Field(ge=0, le=2000)
    sentence_gap_ms: int = Field(ge=0, le=3000)
    min_cut_silence_ms: int = Field(ge=0, le=5000)
    edge_guard_ms: int = Field(default=15, ge=5, le=60)
    crossfade_ms: int = Field(default=6, ge=0, le=50)

    @model_validator(mode="after")
    def _check_gap_order(self) -> SpacingConfig:
        if self.sentence_gap_ms < self.word_gap_ms:
            raise ValueError("sentence_gap_ms must be >= word_gap_ms")
        return self


SPACING_PRESETS: dict[Aggressiveness, SpacingConfig] = {
    "tight": SpacingConfig(
        word_gap_ms=35,
        sentence_gap_ms=95,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        crossfade_ms=6,
    ),
    "balanced": SpacingConfig(
        word_gap_ms=70,
        sentence_gap_ms=170,
        min_cut_silence_ms=260,
        edge_guard_ms=18,
        crossfade_ms=10,
    ),
    "relaxed": SpacingConfig(
        word_gap_ms=130,
        sentence_gap_ms=280,
        min_cut_silence_ms=400,
        edge_guard_ms=20,
        crossfade_ms=15,
    ),
}


def resolve_spacing(
    aggressiveness: Aggressiveness,
    *,
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    crossfade_ms: int | None = None,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
) -> SpacingConfig:
    """Resolve spacing settings, with direct overrides prevailing over legacy ones."""
    try:
        base = SPACING_PRESETS[aggressiveness]
    except KeyError as exc:
        raise ValueError(f"unknown aggressiveness: {aggressiveness!r}") from exc

    if word_gap_ms is not None:
        resolved_word = word_gap_ms
        resolved_sentence = base.sentence_gap_ms
    elif max_pause_ms is not None:
        resolved_word = max_pause_ms
        resolved_sentence = (
            max(resolved_word, base.sentence_gap_ms)
            if max_pause_ms > base.sentence_gap_ms
            else base.sentence_gap_ms
        )
    else:
        resolved_word = base.word_gap_ms
        resolved_sentence = base.sentence_gap_ms

    if sentence_gap_ms is not None:
        if sentence_gap_ms < resolved_word:
            raise ValueError("sentence_gap_ms must be >= word_gap_ms")
        resolved_sentence = sentence_gap_ms
    elif resolved_sentence < resolved_word:
        resolved_sentence = resolved_word

    if min_cut_silence_ms is not None:
        resolved_min_cut = min_cut_silence_ms
    elif min_silence_ms is not None:
        resolved_min_cut = min_silence_ms
    else:
        resolved_min_cut = base.min_cut_silence_ms

    if edge_guard_ms is not None:
        resolved_edge = edge_guard_ms
    elif pad_before_ms is not None or pad_after_ms is not None:
        before = pad_before_ms or 15
        after = pad_after_ms or 15
        resolved_edge = min(60, max(5, min(before, after)))
    else:
        resolved_edge = base.edge_guard_ms

    resolved_crossfade = crossfade_ms if crossfade_ms is not None else base.crossfade_ms
    return SpacingConfig(
        word_gap_ms=resolved_word,
        sentence_gap_ms=resolved_sentence,
        min_cut_silence_ms=resolved_min_cut,
        edge_guard_ms=resolved_edge,
        crossfade_ms=resolved_crossfade,
    )


# Compatibility helpers kept for modules still importing the legacy profile API.
class AggressivenessProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    min_silence_ms: int = Field(ge=0)
    max_pause_ms: int = Field(ge=0)
    pad_before_ms: int = Field(ge=30)
    pad_after_ms: int = Field(ge=50)
    crossfade_ms: int = Field(ge=0)


AGGRESSIVENESS_PROFILES: dict[Aggressiveness, AggressivenessProfile] = {
    "relaxed": AggressivenessProfile(
        min_silence_ms=420,
        max_pause_ms=240,
        pad_before_ms=90,
        pad_after_ms=160,
        crossfade_ms=15,
    ),
    "balanced": AggressivenessProfile(
        min_silence_ms=300,
        max_pause_ms=140,
        pad_before_ms=80,
        pad_after_ms=140,
        crossfade_ms=12,
    ),
    "tight": AggressivenessProfile(
        min_silence_ms=220,
        max_pause_ms=60,
        pad_before_ms=60,
        pad_after_ms=130,
        crossfade_ms=5,
    ),
}


def resolve_profile(
    aggressiveness: Aggressiveness,
    *,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    crossfade_ms: int | None = None,
) -> AggressivenessProfile:
    """Resolve a legacy profile with optional overrides."""
    try:
        base = AGGRESSIVENESS_PROFILES[aggressiveness]
    except KeyError as exc:
        raise ValueError(f"unknown aggressiveness: {aggressiveness!r}") from exc

    values = base.model_dump()
    overrides = {
        "max_pause_ms": max_pause_ms,
        "min_silence_ms": min_silence_ms,
        "pad_before_ms": pad_before_ms,
        "pad_after_ms": pad_after_ms,
        "crossfade_ms": crossfade_ms,
    }
    for key, value in overrides.items():
        if value is not None:
            values[key] = value
    return AggressivenessProfile(**values)


class MediaInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    path: str = Field(min_length=1)
    duration_sec: float = Field(gt=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    sample_rate: int = Field(default=SAMPLE_RATE, gt=0)
    channels: int = Field(default=0, ge=0)
    total_frames: int = Field(ge=0)
    has_audio: bool = False
    bit_rate: int = Field(default=0, ge=0)
    audio_duration_samples: int = Field(default=0, ge=0)
    audio_nb_frames: int = Field(default=0, ge=0)
    video_stream_index: int = Field(default=0, ge=0)
    audio_stream_index: int = Field(default=1, ge=0)
    video_start_time_sec: float = 0.0
    audio_start_time_sec: float = 0.0
    applied_gain_db: float = 0.0
    is_vfr: bool = False
    r_frame_rate: str = ""
    avg_frame_rate: str = ""

    @property
    def fps(self) -> Fraction:
        return Fraction(self.fps_num, self.fps_den)

    @property
    def duration_samples(self) -> int:
        return seconds_to_samples(self.duration_sec, self.sample_rate)


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    index: int = Field(ge=0)
    text: str
    start_sample: int = Field(ge=0)
    end_sample: int = Field(gt=0)
    probability: float | None = Field(default=None, ge=0.0, le=1.0)
    low_confidence: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> Word:
        if self.end_sample <= self.start_sample:
            raise ValueError("word end_sample must be greater than start_sample")
        return self


class WordNode(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    word_id: int = Field(ge=0)
    clip_id: int = Field(ge=0)
    index_in_clip: int = Field(ge=0)
    text: str
    norm_text: str
    phonetic_start_sample: int = Field(ge=0)
    phonetic_end_sample: int = Field(gt=0)
    acoustic_start_sample: int = Field(ge=0)
    acoustic_end_sample: int = Field(gt=0)
    asr_prob: float | None = Field(default=None, ge=0.0, le=1.0)
    align_score: float = Field(default=1.0, ge=0.0, le=1.0)
    align_source: Literal["mms", "whisper_fallback"] = "mms"
    is_sentence_end: bool = False
    flags: list[ClipFlag] = Field(default_factory=list)
    dropped: bool = False
    drop_reason: str | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> WordNode:
        if self.phonetic_end_sample <= self.phonetic_start_sample:
            raise ValueError("phonetic_end_sample must be greater than phonetic_start_sample")
        if self.acoustic_end_sample <= self.acoustic_start_sample:
            raise ValueError("acoustic_end_sample must be greater than acoustic_start_sample")
        return self


class AtomicClip(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    clip_id: int = Field(ge=0)
    kind: ClipKind = "speech"
    start_sample: int = Field(ge=0)
    end_sample: int = Field(gt=0)
    peak_db: float = -20.0
    text: str = ""
    flags: list[ClipFlag] = Field(default_factory=list)
    words: list[Word] = Field(default_factory=list)
    retake_group: int | None = Field(default=None, ge=0)
    no_speech_prob: float = Field(default=0.0, ge=0.0, le=1.0)
    vad_speech_prob: float = Field(default=1.0, ge=0.0, le=1.0)
    protected_left: bool = False
    protected_right: bool = False
    trimmed_left: bool = False
    trimmed_right: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> AtomicClip:
        if self.end_sample <= self.start_sample:
            raise ValueError("clip end_sample must be greater than start_sample")
        return self


class WordGraph(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    version: str = PLAN_VERSION
    sample_rate: int = SAMPLE_RATE
    duration_samples: int = Field(ge=0)
    noise_floor_db: float = -60.0
    hf_noise_floor_db: float = -70.0
    words: list[WordNode]
    clips: list[AtomicClip]


class ReviewFlag(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    kind: ReviewFlagKind
    clip_ids: list[int] = Field(default_factory=list)
    edit_sec: float | None = Field(default=None, ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    snippet: str = ""
    note: str = ""

    @model_validator(mode="after")
    def _check_source_bounds(self) -> ReviewFlag:
        if self.source_end_sec <= self.source_start_sec:
            raise ValueError(
                "review flag source_end_sec must be greater than source_start_sec"
            )
        return self


class ResidualRepetition(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    kind: ResidualKind
    sentence_ids: list[int] = Field(default_factory=list)
    word_refs: list[dict[str, int]] = Field(default_factory=list)
    snippet: str
    similarity: float = Field(default=1.0, ge=0.0, le=1.0)
    suggested_action: dict[str, object] | None = None


class ClipExcision(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_word_index: int = Field(ge=0)
    end_before_word_index: int = Field(gt=0)
    expected_start_word: str | None = None
    expected_end_before_word: str | None = None
    force: bool = True

    @model_validator(mode="after")
    def _check_bounds(self) -> ClipExcision:
        if self.end_before_word_index <= self.start_word_index:
            raise ValueError("end_before_word_index must be > start_word_index")
        return self


class ClipTrim(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    clip_id: int = Field(ge=0)
    trim_start_at_word_index: int | None = Field(default=None, ge=0)
    trim_end_before_word_index: int | None = Field(default=None, ge=0)
    excise_ranges: list[ClipExcision] = Field(default_factory=list)
    expected_start_word: str | None = None
    expected_end_before_word: str | None = None
    force: bool = False

    @model_validator(mode="after")
    def _check_boundary(self) -> ClipTrim:
        has_start = self.trim_start_at_word_index is not None
        has_end = self.trim_end_before_word_index is not None
        if not has_start and not has_end and not self.excise_ranges:
            raise ValueError(
                "ClipTrim requires trim_start_at_word_index, "
                "trim_end_before_word_index, excise_ranges or a combination"
            )
        if (
            has_start
            and has_end
            and self.trim_start_at_word_index >= self.trim_end_before_word_index
        ):
            raise ValueError(
                "ClipTrim trim_start_at_word_index must be less than "
                "trim_end_before_word_index"
            )
        return self


class LongSilentGap(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    duration_sec: float = Field(gt=0.0)
    edit_sec: float = Field(ge=0.0)
    reason: str = "silence"
    visual_motion_score: float | None = Field(default=None, ge=0.0)
    visual_kind: Literal[
        "static_pause",
        "active_visual_broll",
        "unchecked",
    ] = "unchecked"

    @model_validator(mode="after")
    def _check_bounds(self) -> LongSilentGap:
        if self.source_end_sec <= self.source_start_sec:
            raise ValueError("long silent gap end must be greater than start")
        return self


class DestructiveDropWarning(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    clip_id: int = Field(ge=0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    unique_content_words: int = Field(ge=1)
    coverage_ratio: float = Field(ge=0.0, le=1.0)
    text: str
    note: str

    @model_validator(mode="after")
    def _check_bounds(self) -> DestructiveDropWarning:
        if self.source_end_sec <= self.source_start_sec:
            raise ValueError("destructive drop end must be greater than start")
        return self


class BrokenContinuityWarning(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    clip_id: int = Field(ge=0)
    previous_kept_clip_id: int | None = None
    dropped_between_ids: list[int] = Field(default_factory=list)
    starts_with: str
    note: str


class DiscardRange(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)
    start_sample: int | None = Field(default=None, ge=0)
    end_sample: int | None = Field(default=None, ge=0)
    reason: str = "manual_range"

    @model_validator(mode="after")
    def _check_range(self) -> DiscardRange:
        has_seconds = self.start_sec is not None and self.end_sec is not None
        has_samples = self.start_sample is not None and self.end_sample is not None
        if not has_seconds and not has_samples:
            raise ValueError("DiscardRange requires start/end in seconds or samples")
        start, end = self.to_samples()
        if end <= start:
            raise ValueError("DiscardRange end must be greater than start")
        return self

    def to_samples(self, sample_rate: int = SAMPLE_RATE) -> tuple[int, int]:
        if self.start_sample is not None and self.end_sample is not None:
            return self.start_sample, self.end_sample
        if self.start_sec is None or self.end_sec is None:
            raise ValueError("DiscardRange requires start/end in seconds or samples")
        return (
            seconds_to_samples(self.start_sec, sample_rate),
            seconds_to_samples(self.end_sec, sample_rate),
        )


class RemovedSegment(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    source_in_sample: int = Field(ge=0)
    source_out_sample: int = Field(gt=0)
    reason: RemovalReason = "trim"

    @model_validator(mode="after")
    def _check_bounds(self) -> RemovedSegment:
        if self.source_out_sample <= self.source_in_sample:
            raise ValueError("removed source_out_sample must be greater than source_in_sample")
        return self


class CutSegment(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    clip_id: str = Field(min_length=1)

    # Video (frame boundaries exact)
    source_in_frame: int = Field(ge=0)
    source_out_frame: int = Field(gt=0)
    timeline_in_frame: int = Field(ge=0)
    timeline_out_frame: int = Field(gt=0)

    # Audio (samples at 48000 Hz; shifted at joins for J/L-cut)
    audio_source_in_sample: int = Field(ge=0)
    audio_source_out_sample: int = Field(gt=0)
    audio_timeline_in_sample: int = Field(ge=0)
    audio_timeline_out_sample: int = Field(gt=0)
    fade_in_samples: int = Field(ge=0)
    fade_out_samples: int = Field(ge=0)
    first_word_start_sample: int = Field(ge=0)
    last_word_end_sample: int = Field(ge=0)
    applied_join_in: CutMode = "hard"
    audio_trim_in_ms: float = Field(default=0.0, ge=0.0)
    audio_trim_out_ms: float = Field(default=0.0, ge=0.0)
    force_fade_in: bool = False
    force_fade_out: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> CutSegment:
        if self.source_out_frame <= self.source_in_frame:
            raise ValueError("source_out_frame must be greater than source_in_frame")
        if self.timeline_out_frame <= self.timeline_in_frame:
            raise ValueError("timeline_out_frame must be greater than timeline_in_frame")
        if self.audio_source_out_sample <= self.audio_source_in_sample:
            raise ValueError("audio_source_out_sample must be greater than audio_source_in_sample")
        if self.audio_timeline_out_sample <= self.audio_timeline_in_sample:
            raise ValueError(
                "audio_timeline_out_sample must be greater than audio_timeline_in_sample"
            )
        if self.last_word_end_sample < self.first_word_start_sample:
            raise ValueError("last_word_end_sample must be >= first_word_start_sample")
        return self


class RiskyCut(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    clip_id: str
    edge: Literal["start", "end"]
    edit_sec: float = Field(ge=0.0)
    source_sec: float = Field(ge=0.0)
    edge_db: float
    margin_above_floor_db: float
    nearby_word: str = ""
    severity: Literal["advisory", "high"] = "advisory"


class CutStats(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    segment_count: int = Field(default=0, ge=0)
    removed_count: int = Field(default=0, ge=0)
    applied_offsets_count: int = Field(default=0, ge=0)
    skipped_offsets_count: int = Field(default=0, ge=0)
    clamped_offsets_count: int = Field(default=0, ge=0)
    rms_protected_edges: int = Field(default=0, ge=0)
    auto_dropped_hallucinations: int = Field(default=0, ge=0)
    auto_dropped_retakes: int = Field(default=0, ge=0)


class VerifySummary(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    dead_silences_count: int = Field(default=0, ge=0)
    dead_silences: list[dict[str, object]] = Field(default_factory=list)
    heard_repetitions_count: int = Field(default=0, ge=0)
    heard_repetitions: list[dict[str, object]] = Field(default_factory=list)
    elapsed_sec: float = Field(default=0.0, ge=0.0)
    verify_script_path: str = ""
    verify_report_path: str = ""
    plan_signature: str = ""
    incremental_chunks_reused: int = Field(default=0, ge=0)
    incremental_chunks_transcribed: int = Field(default=0, ge=0)


class CutPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    version: str = PLAN_VERSION
    source_path: str = Field(min_length=1)
    media: MediaInfo
    aggressiveness: Aggressiveness
    spacing: SpacingConfig
    cut_mode: CutMode
    cut_offset_ms: int = Field(default=120, ge=0, le=500)
    handle_check: bool = True
    segments: list[CutSegment] = Field(default_factory=list)
    removed_segments: list[RemovedSegment] = Field(default_factory=list)
    total_timeline_samples: int = Field(ge=0)
    edited_duration_sec: float = Field(ge=0)
    stats: CutStats = Field(default_factory=CutStats)
    repetition_gate_passed: bool = True
    residual_repetitions: list[ResidualRepetition] = Field(default_factory=list)
    aligned_clip_ids: list[int] = Field(default_factory=list)
    skipped_tokenless_clip_ids: list[int] = Field(default_factory=list)
    auto_applied_actions: list[dict[str, object]] = Field(default_factory=list)
    applied_discard_ranges: list[dict[str, object]] = Field(default_factory=list)
    review_patch_path: str = ""
    revision_origin: str = ""
    verify_cached: bool = False
    profile_used: Aggressiveness | None = None
    verify_passed: bool = False
    export_blocked: bool = False
    blocking_reasons: list[str] = Field(default_factory=list)
    aligner_error: str | None = None
    dropped_clip_ids: list[int] = Field(default_factory=list)
    dropped_word_ids: list[int] = Field(default_factory=list)
    confirmed_keep_clip_ids: list[int] = Field(default_factory=list)
    confirm_verify_clip_ids: list[int] = Field(default_factory=list)
    review_flags: list[ReviewFlag] = Field(default_factory=list)
    confirm_drop_clip_ids: list[int] = Field(default_factory=list)
    destructive_drop_warnings: list[DestructiveDropWarning] = Field(default_factory=list)
    broken_continuity_warnings: list[BrokenContinuityWarning] = Field(default_factory=list)
    applied_trims: list[ClipTrim] = Field(default_factory=list)
    reverted_trims: list[dict[str, object]] = Field(default_factory=list)
    long_silent_gaps: list[LongSilentGap] = Field(default_factory=list)
    offset_status: str = ""
    risky_cuts: list[RiskyCut] = Field(default_factory=list)
    verify_summary: VerifySummary | None = None

    @property
    def profile(self) -> AggressivenessProfile:
        """Legacy read-only profile alias derived from the v6 spacing config."""
        return AggressivenessProfile(
            min_silence_ms=self.spacing.min_cut_silence_ms,
            max_pause_ms=self.spacing.word_gap_ms,
            pad_before_ms=max(30, self.spacing.edge_guard_ms),
            pad_after_ms=max(50, self.spacing.edge_guard_ms),
            crossfade_ms=self.spacing.crossfade_ms,
        )

    @model_validator(mode="after")
    def _check_plan(self) -> CutPlan:
        if self.version not in SUPPORTED_PLAN_VERSIONS:
            raise ValueError(
                f"unsupported cut plan version {self.version!r}; "
                f"run cut_plan again with vf_decup v{PLAN_VERSION}"
            )
        if not self.segments:
            if self.total_timeline_samples != 0:
                raise ValueError("empty plan must have zero total_timeline_samples")
            return self

        fps_num = self.media.fps_num
        fps_den = self.media.fps_den
        first = self.segments[0]
        if first.timeline_in_frame != 0:
            raise ValueError("first segment must start at timeline frame 0")
        if first.audio_timeline_in_sample != 0:
            raise ValueError("first segment must start at audio timeline sample 0")

        for segment in self.segments:
            if segment.source_out_frame > self.media.total_frames:
                raise ValueError(
                    f"source range of {segment.clip_id} exceeds media total_frames"
                )
            if segment.timeline_out_frame > self.media.total_frames:
                raise ValueError(
                    f"timeline range of {segment.clip_id} exceeds media total_frames"
                )
            video_shift = frame_to_sample(
                segment.timeline_in_frame, fps_num, fps_den
            ) - frame_to_sample(segment.source_in_frame, fps_num, fps_den)
            audio_shift = segment.audio_timeline_in_sample - segment.audio_source_in_sample
            if video_shift != audio_shift:
                raise ValueError(
                    f"lip-sync drift in {segment.clip_id}: "
                    f"video shift {video_shift} != audio shift {audio_shift}"
                )

        for previous, following in pairwise(self.segments):
            if previous.timeline_out_frame != following.timeline_in_frame:
                raise ValueError(
                    "video timeline gap/overlap between "
                    f"{previous.clip_id} and {following.clip_id}"
                )
            if previous.audio_timeline_out_sample != following.audio_timeline_in_sample:
                raise ValueError(
                    "audio timeline gap/overlap between "
                    f"{previous.clip_id} and {following.clip_id}"
                )

        last = self.segments[-1]
        expected_total = frame_to_sample(last.timeline_out_frame, fps_num, fps_den)
        if self.total_timeline_samples != expected_total:
            raise ValueError(
                f"total_timeline_samples {self.total_timeline_samples} != {expected_total}"
            )
        if abs(self.edited_duration_sec - expected_total / SAMPLE_RATE) > 1e-6:
            raise ValueError("edited_duration_sec does not match total_timeline_samples")

        if self.cut_mode == "hard":
            if any(segment.applied_join_in != "hard" for segment in self.segments):
                raise ValueError("hard cut plan cannot contain offset joins")
        elif first.applied_join_in != "hard":
            raise ValueError("the first segment cannot apply an offset join")

        return self
