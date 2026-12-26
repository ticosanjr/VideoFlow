"""Pydantic models and exact rational helpers for vf-cut."""

from __future__ import annotations

from fractions import Fraction
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SAMPLE_RATE = 48000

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
MIN_SEGMENT_MS = 150


def _round_fraction(value: Fraction) -> int:
    """Round a positive Fraction half up."""
    if value < 0:
        raise ValueError("negative values are not supported")
    return (value.numerator * 2 + value.denominator) // (2 * value.denominator)


def frame_to_sample(
    frame: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int = SAMPLE_RATE,
) -> int:
    """Convert an integral frame boundary to an integral audio sample boundary."""
    if frame < 0:
        raise ValueError("frame must be >= 0")
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("fps must be positive")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return _round_fraction(Fraction(frame * sample_rate * fps_den, fps_num))


def sample_to_frame(
    sample: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int = SAMPLE_RATE,
) -> int:
    """Convert an audio sample boundary back to the nearest frame boundary."""
    if sample < 0:
        raise ValueError("sample must be >= 0")
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("fps must be positive")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return _round_fraction(Fraction(sample * fps_num, sample_rate * fps_den))


def seconds_to_samples(seconds: float, sample_rate: int = SAMPLE_RATE) -> int:
    """Convert seconds to the nearest sample boundary."""
    if seconds < 0:
        raise ValueError("seconds must be >= 0")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return int(round(seconds * sample_rate))


def samples_to_seconds(sample: int, sample_rate: int = SAMPLE_RATE) -> float:
    """Convert a sample boundary to seconds."""
    if sample < 0:
        raise ValueError("sample must be >= 0")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return sample / sample_rate


class AggressivenessProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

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
    """Resolve a profile with optional overrides, failing closed on pad floors."""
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
    model_config = ConfigDict(extra="forbid")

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

    @property
    def fps(self) -> Fraction:
        return Fraction(self.fps_num, self.fps_den)

    @property
    def duration_samples(self) -> int:
        return seconds_to_samples(self.duration_sec, self.sample_rate)


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid")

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


class AtomicClip(BaseModel):
    model_config = ConfigDict(extra="forbid")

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


class ReviewFlag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReviewFlagKind
    clip_ids: list[int] = Field(default_factory=list)
    edit_sec: float | None = Field(default=None, ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    snippet: str = ""
    note: str = ""


class ResidualRepetition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ResidualKind
    sentence_ids: list[int] = Field(default_factory=list)
    word_refs: list[dict[str, int]] = Field(default_factory=list)
    snippet: str
    similarity: float = Field(default=1.0, ge=0.0, le=1.0)
    suggested_action: dict[str, object] | None = None


class ClipExcision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_word_index: int = Field(ge=0)
    end_before_word_index: int = Field(gt=0)
    expected_start_word: str | None = None
    expected_end_before_word: str | None = None
    force: bool = True

    @model_validator(mode="after")
    def _check_bounds(self) -> ClipExcision:
        if self.end_before_word_index <= self.start_word_index:
            raise ValueError(
                "end_before_word_index must be > start_word_index"
            )
        return self


class ClipTrim(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
            and self.trim_start_at_word_index
            >= self.trim_end_before_word_index
        ):
            raise ValueError(
                "ClipTrim trim_start_at_word_index must be less than "
                "trim_end_before_word_index"
            )
        return self


class LongSilentGap(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
            raise ValueError(
                "long silent gap end must be greater than start"
            )
        return self


class DestructiveDropWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
            raise ValueError(
                "destructive drop end must be greater than start"
            )
        return self


class BrokenContinuityWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: int = Field(ge=0)
    previous_kept_clip_id: int | None = None
    dropped_between_ids: list[int] = Field(default_factory=list)
    starts_with: str
    note: str


class DiscardRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)
    start_sample: int | None = Field(default=None, ge=0)
    end_sample: int | None = Field(default=None, ge=0)
    reason: str = "manual_range"

    @model_validator(mode="after")
    def _check_range(self) -> DiscardRange:
        has_seconds = self.start_sec is not None and self.end_sec is not None
        has_samples = (
            self.start_sample is not None and self.end_sample is not None
        )
        if not has_seconds and not has_samples:
            raise ValueError(
                "DiscardRange requires start/end in seconds or samples"
            )
        start, end = self.to_samples()
        if end <= start:
            raise ValueError("DiscardRange end must be greater than start")
        return self

    def to_samples(self, sample_rate: int = SAMPLE_RATE) -> tuple[int, int]:
        if self.start_sample is not None and self.end_sample is not None:
            return self.start_sample, self.end_sample
        if self.start_sec is None or self.end_sec is None:
            raise ValueError(
                "DiscardRange requires start/end in seconds or samples"
            )
        return (
            seconds_to_samples(self.start_sec, sample_rate),
            seconds_to_samples(self.end_sec, sample_rate),
        )


class RemovedSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_in_sample: int = Field(ge=0)
    source_out_sample: int = Field(gt=0)
    reason: RemovalReason = "trim"

    @model_validator(mode="after")
    def _check_bounds(self) -> RemovedSegment:
        if self.source_out_sample <= self.source_in_sample:
            raise ValueError("removed source_out_sample must be greater than source_in_sample")
        return self


class CutSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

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

    @model_validator(mode="after")
    def _check_bounds(self) -> CutSegment:
        if self.source_out_frame <= self.source_in_frame:
            raise ValueError("source_out_frame must be greater than source_in_frame")
        if self.timeline_out_frame <= self.timeline_in_frame:
            raise ValueError("timeline_out_frame must be greater than timeline_in_frame")
        if self.audio_source_out_sample <= self.audio_source_in_sample:
            raise ValueError(
                "audio_source_out_sample must be greater than audio_source_in_sample"
            )
        if self.audio_timeline_out_sample <= self.audio_timeline_in_sample:
            raise ValueError(
                "audio_timeline_out_sample must be greater than audio_timeline_in_sample"
            )
        if self.last_word_end_sample < self.first_word_start_sample:
            raise ValueError("last_word_end_sample must be >= first_word_start_sample")
        return self


class RiskyCut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: str
    edge: Literal["start", "end"]
    edit_sec: float = Field(ge=0.0)
    source_sec: float = Field(ge=0.0)
    edge_db: float
    margin_above_floor_db: float
    nearby_word: str = ""
    severity: Literal["advisory", "high"] = "advisory"


class CutStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_count: int = Field(default=0, ge=0)
    removed_count: int = Field(default=0, ge=0)
    applied_offsets_count: int = Field(default=0, ge=0)
    skipped_offsets_count: int = Field(default=0, ge=0)
    clamped_offsets_count: int = Field(default=0, ge=0)
    rms_protected_edges: int = Field(default=0, ge=0)
    auto_dropped_hallucinations: int = Field(default=0, ge=0)
    auto_dropped_retakes: int = Field(default=0, ge=0)


class VerifySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
    model_config = ConfigDict(extra="forbid")

    version: str = "4.0"
    source_path: str = Field(min_length=1)
    media: MediaInfo
    aggressiveness: Aggressiveness
    profile: AggressivenessProfile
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
    skipped_tokenless_clip_ids: list[int] = Field(
        default_factory=list
    )
    auto_applied_actions: list[dict[str, object]] = Field(
        default_factory=list
    )
    applied_discard_ranges: list[dict[str, object]] = Field(
        default_factory=list
    )
    review_patch_path: str = ""
    review_patch_sha256: str = ""
    revision_origin: str = ""
    analysis_cache_hit: bool = False
    asr_cache_hit: bool = False
    decup_cache_hit: bool = False
    verify_cached: bool = False
    profile_used: Aggressiveness | None = None
    verify_passed: bool = False
    export_blocked: bool = False
    blocking_reasons: list[str] = Field(default_factory=list)
    aligner_error: str | None = None
    dropped_clip_ids: list[int] = Field(default_factory=list)
    confirmed_keep_clip_ids: list[int] = Field(default_factory=list)
    confirm_verify_clip_ids: list[int] = Field(default_factory=list)
    review_flags: list[ReviewFlag] = Field(default_factory=list)
    confirm_drop_clip_ids: list[int] = Field(default_factory=list)
    destructive_drop_warnings: list[DestructiveDropWarning] = Field(
        default_factory=list
    )
    broken_continuity_warnings: list[BrokenContinuityWarning] = Field(
        default_factory=list
    )
    applied_trims: list[ClipTrim] = Field(default_factory=list)
    reverted_trims: list[dict[str, object]] = Field(default_factory=list)
    long_silent_gaps: list[LongSilentGap] = Field(default_factory=list)
    offset_status: str = ""
    risky_cuts: list[RiskyCut] = Field(default_factory=list)
    verify_summary: VerifySummary | None = None

    @model_validator(mode="after")
    def _check_plan(self) -> CutPlan:
        if self.version != "4.0":
            raise ValueError(
                f"unsupported cut plan version {self.version!r}; "
                "run cut_plan again with vf-cut v4.0"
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
            audio_shift = (
                segment.audio_timeline_in_sample - segment.audio_source_in_sample
            )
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
            if (
                previous.audio_timeline_out_sample
                != following.audio_timeline_in_sample
            ):
                raise ValueError(
                    "audio timeline gap/overlap between "
                    f"{previous.clip_id} and {following.clip_id}"
                )

        last = self.segments[-1]
        expected_total = frame_to_sample(last.timeline_out_frame, fps_num, fps_den)
        if self.total_timeline_samples != expected_total:
            raise ValueError(
                "total_timeline_samples "
                f"{self.total_timeline_samples} != {expected_total}"
            )
        if abs(self.edited_duration_sec - expected_total / SAMPLE_RATE) > 1e-6:
            raise ValueError("edited_duration_sec does not match total_timeline_samples")

        if self.cut_mode == "hard":
            if any(segment.applied_join_in != "hard" for segment in self.segments):
                raise ValueError("hard cut plan cannot contain offset joins")
        elif first.applied_join_in != "hard":
            raise ValueError("the first segment cannot apply an offset join")

        return self
