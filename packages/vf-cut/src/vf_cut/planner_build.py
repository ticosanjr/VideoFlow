"""Cut-plan construction: groups, padding, quantization and J/L cuts."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

import numpy as np
from vf_core.decup_guards import (
    DEFAULT_MAX_SILENCE_MS,
    DEFAULT_WORD_PAD_MS,
    guard_unique_word_recall,
    split_internal_silences,
)

from . import aligner
from .acoustic import (
    clamp_stretched_word_bounds,
    compute_hf_rms_db_10ms,
    estimate_noise_floor_db,
)
from .media import load_wav_16k_float32
from .models import (
    MIN_SEGMENT_MS,
    SAMPLE_RATE,
    Aggressiveness,
    AtomicClip,
    ClipExcision,
    ClipTrim,
    CutMode,
    CutPlan,
    CutSegment,
    CutStats,
    DiscardRange,
    LongSilentGap,
    MediaInfo,
    RemovedSegment,
    ResidualRepetition,
    ReviewFlag,
    VerifySummary,
    Word,
    frame_to_sample,
    resolve_profile,
)
from .planner_gates import (
    _auto_apply_action_safety,
    _broken_continuity_warnings,
    _clip_content_tokens,
    _clip_gate,
    _clip_review_flags,
    _destructive_drop_warnings,
    _tokens_match,
)
from .planner_reports import JoinDecision, PlanBuild, audit_risky_cuts
from .planner_trims import (
    FORCED_EDGE_FADE_MS,
    PlannerError,
    _apply_clip_trims_ex,
    _clip_text_tokens,
    _snap_verify_discard_ranges,
)

WORD_MARGIN_SAMPLES = int(0.04 * SAMPLE_RATE)
MIN_SEGMENT_FRAMES = 2
_EDITORIAL_MIN_SEGMENT_SEC = 0.35
_EDITORIAL_MERGE_GAP_SEC = 0.15
_EDITORIAL_FILLER_TOKENS = frozenset(
    {
        "hum",
        "hmm",
        "hm",
        "uhum",
        "aham",
        "ahem",
        "ehem",
        "hem",
        "ahn",
        "ha",
        "eh",
        "uh",
        "ah",
        "ne",
        "gente",
        "ta",
        "entao",
        "tipo",
        "sabe",
        "cara",
        "ok",
        "okay",
        "cof",
        "tosse",
        "shh",
        "m",
        "mmm",
        "humm",
        "ahm",
        "uhm",
    }
)
_EDITORIAL_FILLER_RE = re.compile(r"(?:h+u*m*|h+m+|m+|u+m{2,}|e+|a+|n+)")
_EDITORIAL_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_STUB_MAX_DURATION_SEC = 0.65
_SUSPENDED_STUB_TOKENS = frozenset(
    {"e", "ou", "mas", "que", "de", "do", "da", "o", "a", "um", "uma"}
)
CUT_DEAD_SILENCE_MAX_SEC = 0.58
CUT_DEAD_SILENCE_MARGIN_DB = 4.5
CUT_DEAD_SILENCE_EDGE_MARGIN_MS = 40
CUT_DEAD_SILENCE_FADE_MS = 15
CUT_BOUNDARY_SILENCE_MAX_COMBINED_MS = 520
CUT_BOUNDARY_SILENCE_MIN_BREATH_MS = 60
_RMS_BIN_SAMPLES = SAMPLE_RATE // 100
_LEGACY_REVIEW_NOTE_REPLACEMENTS = {
    "não cortar automaticamente; revisar no Recut": (
        "não cortar automaticamente; revisar no plano"
    ),
    "recomeço interno; revisar no Recut": "recomeço interno; revisar no plano",
}


@dataclass
class _HardCut:
    start: int
    end: int
    reason: Literal["word", "discard", "range"]


@dataclass
class _FrameSpan:
    src_in: int
    src_out: int
    words: list[Word] = field(default_factory=list)
    first_word: int = 0
    last_word: int = 0


@dataclass
class _Draft:
    clip_id: str
    src_in_frame: int
    src_out_frame: int
    tl_in_frame: int
    tl_out_frame: int
    audio_src_in: int
    audio_src_out: int
    audio_tl_in: int
    audio_tl_out: int
    first_word: int
    last_word: int
    applied_join_in: CutMode = "hard"


def _clip(value: int, lower: int, upper: int) -> int:
    return max(lower, min(value, upper))


def _subtract_interval(
    start: int,
    end: int,
    cut_start: int,
    cut_end: int,
) -> list[tuple[int, int]]:
    if cut_end <= start or cut_start >= end:
        return [(start, end)]
    pieces: list[tuple[int, int]] = []
    if start < cut_start:
        pieces.append((start, cut_start))
    if cut_end < end:
        pieces.append((cut_end, end))
    return pieces


def _floor_frame(sample: int, fps_num: int, fps_den: int) -> int:
    return (sample * fps_num) // (SAMPLE_RATE * fps_den)


def _min_segment_frames(media: MediaInfo) -> int:
    fps = media.fps_num / media.fps_den
    required = math.ceil((MIN_SEGMENT_MS / 1000.0) * fps)
    return max(MIN_SEGMENT_FRAMES, required)


def _ceil_frame(sample: int, fps_num: int, fps_den: int) -> int:
    denominator = SAMPLE_RATE * fps_den
    return (sample * fps_num + denominator - 1) // denominator


def _initial_drafts(
    frame_spans: Sequence[_FrameSpan],
    media: MediaInfo,
) -> tuple[list[_Draft], int]:
    drafts: list[_Draft] = []
    timeline_cursor = 0
    fps_num = media.fps_num
    fps_den = media.fps_den

    for index, frame_span in enumerate(frame_spans):
        duration_frames = frame_span.src_out - frame_span.src_in
        timeline_in = timeline_cursor
        timeline_out = timeline_cursor + duration_frames
        audio_source_in = frame_to_sample(frame_span.src_in, fps_num, fps_den)
        audio_timeline_in = frame_to_sample(timeline_in, fps_num, fps_den)
        audio_timeline_out = frame_to_sample(timeline_out, fps_num, fps_den)
        audio_source_out = audio_source_in + (audio_timeline_out - audio_timeline_in)
        first_word = max(
            audio_source_in, min(frame_span.first_word, audio_source_out)
        )
        last_word = max(
            first_word, min(frame_span.last_word, audio_source_out)
        )
        drafts.append(
            _Draft(
                clip_id=f"clip-{index:03d}",
                src_in_frame=frame_span.src_in,
                src_out_frame=frame_span.src_out,
                tl_in_frame=timeline_in,
                tl_out_frame=timeline_out,
                audio_src_in=audio_source_in,
                audio_src_out=audio_source_out,
                audio_tl_in=audio_timeline_in,
                audio_tl_out=audio_timeline_out,
                first_word=first_word,
                last_word=last_word,
            )
        )
        timeline_cursor = timeline_out

    total = frame_to_sample(timeline_cursor, fps_num, fps_den)
    return drafts, total


def _apply_join(
    left: _Draft,
    right: _Draft,
    mode: Literal["j_cut", "l_cut"],
    delta: int,
) -> None:
    if mode == "j_cut":
        left.audio_src_out -= delta
        left.audio_tl_out -= delta
        right.audio_src_in -= delta
        right.audio_tl_in -= delta
    else:
        left.audio_src_out += delta
        left.audio_tl_out += delta
        right.audio_src_in += delta
        right.audio_tl_in += delta
    right.applied_join_in = mode


def _apply_offsets(
    drafts: Sequence[_Draft],
    media: MediaInfo,
    *,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
    crossfade_ms: int,
) -> tuple[list[JoinDecision], int, int, int]:
    decisions: list[JoinDecision] = []
    applied_count = 0
    skipped_count = 0
    clamped_count = 0
    delta_base = cut_offset_ms * 48
    crossfade = crossfade_ms * 48
    media_samples = frame_to_sample(
        media.total_frames, media.fps_num, media.fps_den
    )

    for index in range(len(drafts) - 1):
        left = drafts[index]
        right = drafts[index + 1]
        boundary = left.audio_tl_out

        if cut_mode == "hard":
            decisions.append(
                JoinDecision(
                    index=index,
                    boundary_sample=boundary,
                    requested="hard",
                    applied="hard",
                    delta_samples=0,
                    reason="hard cut",
                )
            )
            continue

        video_source_out = frame_to_sample(
            left.src_out_frame, media.fps_num, media.fps_den
        )
        video_source_in_next = frame_to_sample(
            right.src_in_frame, media.fps_num, media.fps_den
        )

        delta = delta_base
        reason = "ok"
        if handle_check:
            if cut_mode == "j_cut":
                new_source_out = left.audio_src_out - delta
                new_source_in_next = right.audio_src_in - delta
                new_timeline_out = left.audio_tl_out - delta
                if new_source_in_next < video_source_out:
                    reason = "gap before next clip is smaller than offset"
                elif new_source_out < left.last_word + WORD_MARGIN_SAMPLES:
                    reason = "last word is too close to the cut"
                elif new_source_out - left.audio_src_in < 2 * crossfade:
                    reason = "clip would be shorter than two fades"
                elif new_timeline_out - left.audio_tl_in < 2 * crossfade:
                    reason = "clip would be shorter than two fades"
            else:
                new_source_out = left.audio_src_out + delta
                new_source_in_next = right.audio_src_in + delta
                new_timeline_in_next = right.audio_tl_in + delta
                if new_source_out > min(media_samples, video_source_in_next):
                    reason = "no source after clip"
                elif new_source_in_next > right.first_word - WORD_MARGIN_SAMPLES:
                    reason = "first word is too close to the cut"
                elif right.audio_tl_out - new_timeline_in_next < 2 * crossfade:
                    reason = "clip would be shorter than two fades"

            if reason == "ok":
                _apply_join(left, right, cut_mode, delta)
                applied_count += 1
                decisions.append(
                    JoinDecision(
                        index=index,
                        boundary_sample=boundary,
                        requested=cut_mode,
                        applied=cut_mode,
                        delta_samples=delta,
                        reason=reason,
                    )
                )
            else:
                skipped_count += 1
                decisions.append(
                    JoinDecision(
                        index=index,
                        boundary_sample=boundary,
                        requested=cut_mode,
                        applied="hard",
                        delta_samples=0,
                        reason=reason,
                    )
                )
            continue

        if cut_mode == "j_cut":
            max_delta = min(
                delta_base,
                right.audio_src_in - video_source_out,
                left.audio_src_out - left.audio_src_in - 1,
                left.audio_tl_out - left.audio_tl_in - 1,
            )
        else:
            max_delta = min(
                delta_base,
                media_samples - left.audio_src_out,
                right.audio_src_in - left.audio_src_out,
                right.audio_src_out - right.audio_src_in - 1,
                right.audio_tl_out - right.audio_tl_in - 1,
            )
        delta = max(0, max_delta)
        if delta < delta_base:
            clamped_count += 1
        if delta > 0:
            _apply_join(left, right, cut_mode, delta)
            applied_count += 1
            decisions.append(
                JoinDecision(
                    index=index,
                    boundary_sample=boundary,
                    requested=cut_mode,
                    applied=cut_mode,
                    delta_samples=delta,
                    reason=(
                        "clamped to source bounds"
                        if delta < delta_base
                        else "applied without handle check"
                    ),
                )
            )
        else:
            skipped_count += 1
            decisions.append(
                JoinDecision(
                    index=index,
                    boundary_sample=boundary,
                    requested=cut_mode,
                    applied="hard",
                    delta_samples=0,
                    reason="no source room for offset",
                )
            )

    return decisions, applied_count, skipped_count, clamped_count


def _removed_segments(
    media: MediaInfo,
    drafts: Sequence[_Draft],
    hard_cuts: Sequence[_HardCut],
) -> list[RemovedSegment]:
    return _removed_segments_for_spans(
        media,
        ((draft.src_in_frame, draft.src_out_frame) for draft in drafts),
        hard_cuts,
    )


def _removed_segments_for_spans(
    media: MediaInfo,
    kept_spans: Sequence[tuple[int, int]] | Any,
    hard_cuts: Sequence[_HardCut],
) -> list[RemovedSegment]:
    kept = sorted(
        ((int(start), int(end)) for start, end in kept_spans),
        key=lambda item: item[0],
    )
    gaps: list[tuple[int, int]] = []
    cursor = 0
    for start, end in kept:
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < media.total_frames:
        gaps.append((cursor, media.total_frames))

    removed: list[RemovedSegment] = []
    for start_frame, end_frame in gaps:
        if end_frame <= start_frame:
            continue
        start_sample = frame_to_sample(start_frame, media.fps_num, media.fps_den)
        end_sample = frame_to_sample(end_frame, media.fps_num, media.fps_den)
        if end_sample <= start_sample:
            continue
        reason = "trim"
        for cut in hard_cuts:
            if cut.start < end_sample and cut.end > start_sample:
                reason = cut.reason
                break
        removed.append(
            RemovedSegment(
                source_in_sample=start_sample,
                source_out_sample=end_sample,
                reason=reason,  # type: ignore[arg-type]
            )
        )
    return removed


def _long_silent_gaps(
    removed_segments: Sequence[RemovedSegment],
    segments: Sequence[CutSegment],
    media: MediaInfo,
) -> list[LongSilentGap]:
    gaps: list[LongSilentGap] = []
    for removed in removed_segments:
        duration = (
            removed.source_out_sample - removed.source_in_sample
        ) / SAMPLE_RATE
        if duration < 30.0:
            continue
        edit_samples = 0
        for segment in segments:
            source_out = frame_to_sample(
                segment.source_out_frame,
                media.fps_num,
                media.fps_den,
            )
            if source_out > removed.source_in_sample:
                continue
            timeline_in = frame_to_sample(
                segment.timeline_in_frame,
                media.fps_num,
                media.fps_den,
            )
            timeline_out = frame_to_sample(
                segment.timeline_out_frame,
                media.fps_num,
                media.fps_den,
            )
            edit_samples += max(0, timeline_out - timeline_in)
        gaps.append(
            LongSilentGap(
                source_start_sec=removed.source_in_sample / SAMPLE_RATE,
                source_end_sec=removed.source_out_sample / SAMPLE_RATE,
                duration_sec=duration,
                edit_sec=edit_samples / SAMPLE_RATE,
                reason=removed.reason,
            )
        )
    return gaps


def _load_atomic_clips(
    work: Path,
    raw_transcript: object,
) -> list[AtomicClip]:
    clips_path = work / "clips.json"
    payload: object | None = None
    if clips_path.is_file():
        try:
            payload = json.loads(clips_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PlannerError(f"invalid clips.json: {exc}") from exc
    elif isinstance(raw_transcript, dict):
        payload = raw_transcript.get("clips")
    if payload is None:
        raise PlannerError(
            "transcript.json v3.3 requires clips; "
            "rerun cut_analyze with force=True"
        )
    raw_clips = payload.get("clips") if isinstance(payload, dict) else payload
    if not isinstance(raw_clips, list):
        raise PlannerError("clips.json must contain a clips list")
    return [AtomicClip.model_validate(item) for item in raw_clips]


def _safe_retake_drop(
    candidate: AtomicClip,
    keeper: AtomicClip,
) -> bool:
    candidate_tokens = _clip_text_tokens(candidate.text)
    keeper_tokens = _clip_text_tokens(keeper.text)
    if len(candidate_tokens) < 5 or len(keeper_tokens) < 5:
        return False
    similarity = SequenceMatcher(
        None,
        " ".join(candidate_tokens),
        " ".join(keeper_tokens),
        autojunk=False,
    ).ratio()
    return similarity >= 0.94


OPENING_PROTECTION_WINDOW_SEC = 12.0
OPENING_RETAKE_WINDOW_SEC = 25.0
OPENING_MIN_CONTENT_WORDS = 2
OPENING_RETAKE_MIN_LEXICAL_COVERAGE = 0.90
OPENING_RETAKE_MIN_PREFIX_TOKENS = 4
OPENING_RETAKE_MIN_PREFIX_CONTENT = 3
_OPENING_ELLIPSIS_MARKERS = ("...", "…")
_OPENING_TRIM_RESIDUAL_KINDS = frozenset(
    {"aborted_clip", "containment_retake", "fragmented_retake"}
)


def _opening_block_clip_ids(
    clips: Sequence[AtomicClip],
) -> set[int]:
    window_samples = int(round(OPENING_PROTECTION_WINDOW_SEC * SAMPLE_RATE))
    for clip in sorted(clips, key=lambda item: (item.start_sample, item.clip_id)):
        if clip.kind != "speech":
            continue
        if clip.start_sample > window_samples:
            break
        tokens = _clip_content_tokens(_clip_text_tokens(clip.text))
        if len(tokens) >= OPENING_MIN_CONTENT_WORDS:
            return {clip.clip_id}
    return set()


def _opening_lexical_coverage(
    opening_tokens: Sequence[str],
    later_tokens: Sequence[str],
) -> float:
    content = _clip_content_tokens(opening_tokens)
    if len(content) < OPENING_MIN_CONTENT_WORDS:
        return 1.0
    later_content = _clip_content_tokens(later_tokens)
    matched = sum(
        1
        for token in content
        if any(_tokens_match(token, candidate) for candidate in later_content)
    )
    return matched / len(content)


def _opening_has_aborted_marker(opening_clip: AtomicClip) -> bool:
    text = opening_clip.text.strip()
    return bool(
        text.endswith(_OPENING_ELLIPSIS_MARKERS)
        or "ABORTED" in (opening_clip.flags or ())
    )


def _opening_prefix_retake(
    opening_tokens: Sequence[str],
    later_tokens: Sequence[str],
) -> bool:
    exact_prefix = 0
    for opening_token, later_token in zip(
        opening_tokens, later_tokens, strict=False
    ):
        if opening_token != later_token:
            break
        exact_prefix += 1
    if exact_prefix >= OPENING_RETAKE_MIN_PREFIX_TOKENS:
        return True
    opening_content = _clip_content_tokens(opening_tokens)
    later_content = _clip_content_tokens(later_tokens)
    content_prefix = 0
    for opening_token, later_token in zip(
        opening_content, later_content, strict=False
    ):
        if opening_token != later_token:
            break
        content_prefix += 1
    return content_prefix >= OPENING_RETAKE_MIN_PREFIX_CONTENT


def _opening_retake_proven(
    opening_clip: AtomicClip,
    clips: Sequence[AtomicClip],
) -> bool:
    opening_tokens = _clip_text_tokens(opening_clip.text)
    if len(_clip_content_tokens(opening_tokens)) < OPENING_MIN_CONTENT_WORDS:
        return True
    aborted = _opening_has_aborted_marker(opening_clip)
    if aborted:
        return True
    max_later = (
        opening_clip.start_sample
        + int(round(OPENING_RETAKE_WINDOW_SEC * SAMPLE_RATE))
    )
    for other in sorted(clips, key=lambda item: (item.start_sample, item.clip_id)):
        if other.kind != "speech" or other.clip_id == opening_clip.clip_id:
            continue
        if other.start_sample <= opening_clip.start_sample:
            continue
        if other.start_sample > max_later:
            continue
        other_tokens = _clip_text_tokens(other.text)
        if _opening_prefix_retake(opening_tokens, other_tokens):
            return True
        coverage = _opening_lexical_coverage(
            opening_tokens,
            other_tokens,
        )
        if coverage + 1e-9 >= OPENING_RETAKE_MIN_LEXICAL_COVERAGE:
            return True
    return False


def _opening_action_issue(
    action: Mapping[str, object],
    clips: Sequence[AtomicClip],
    residual_kind: str = "",
) -> str | None:
    opening_ids = _opening_block_clip_ids(clips)
    if not opening_ids:
        return None
    by_id = {clip.clip_id: clip for clip in clips}
    raw_drops = action.get("drop_clip_ids")
    drops = (
        [
            int(item)
            for item in raw_drops
            if isinstance(item, int) and not isinstance(item, bool)
        ]
        if isinstance(raw_drops, list)
        else []
    )
    for clip_id in drops:
        if clip_id not in opening_ids:
            continue
        clip = by_id.get(clip_id)
        if clip is not None and not _opening_retake_proven(clip, clips):
            return "opening_content_protected"
    trim_clip_id = action.get("clip_id")
    if (
        isinstance(trim_clip_id, int)
        and not isinstance(trim_clip_id, bool)
        and trim_clip_id in opening_ids
        and str(residual_kind or "") in _OPENING_TRIM_RESIDUAL_KINDS
        and any(
            action.get(key) not in (None, [], ())
            for key in (
                "trim_start_at_word_index",
                "trim_end_before_word_index",
                "excise_ranges",
            )
        )
    ):
        clip = by_id.get(trim_clip_id)
        if clip is not None and not _opening_retake_proven(clip, clips):
            return "opening_content_protected"
    return None


def _clip_ids(
    clips: Sequence[AtomicClip],
    discard_clip_ids: Sequence[int],
    confirm_keep_clip_ids: Sequence[int],
    *,
    auto_drop_hallucinations: bool,
    auto_drop_retakes: bool,
    add_discard_clip_ids: Sequence[int] = (),
    remove_discard_clip_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int] = (),
) -> tuple[set[int], set[int], int, int, set[int], list[dict[str, object]]]:
    known = {clip.clip_id for clip in clips}
    dropped = {
        clip_id
        for clip_id in discard_clip_ids
        if clip_id in known
    }
    dropped.update(
        clip_id for clip_id in add_discard_clip_ids if clip_id in known
    )
    dropped.difference_update(
        clip_id for clip_id in remove_discard_clip_ids if clip_id in known
    )
    confirmed = {
        clip_id
        for clip_id in confirm_keep_clip_ids
        if clip_id in known
    }
    confirmed.update(
        clip_id for clip_id in add_confirm_keep_clip_ids if clip_id in known
    )
    opening_ids = _opening_block_clip_ids(clips)
    if auto_drop_hallucinations:
        for clip in clips:
            if "HALLUCINATION" in clip.flags and clip.clip_id not in confirmed:
                if (
                    clip.clip_id in opening_ids
                    and not _opening_retake_proven(clip, clips)
                ):
                    continue
                dropped.add(clip.clip_id)
    for clip in clips:
        if clip.clip_id in confirmed or clip.clip_id in dropped:
            continue
        if (
            "FILLER" in clip.flags
            or _editorial_text_is_filler_only(clip.text)
        ):
            dropped.add(clip.clip_id)
    auto_retakes = 0
    auto_retake_ids: set[int] = set()
    guard_flags: list[dict[str, object]] = []
    if auto_drop_retakes:
        groups: dict[int, list[AtomicClip]] = {}
        for clip in clips:
            if clip.retake_group is not None:
                groups.setdefault(clip.retake_group, []).append(clip)
        for members in groups.values():
            ordered = sorted(members, key=lambda item: item.start_sample)
            keeper = ordered[-1]
            for clip in ordered[:-1]:
                if clip.clip_id in confirmed:
                    continue
                if not _safe_retake_drop(clip, keeper):
                    continue
                if (
                    clip.clip_id in opening_ids
                    and not _opening_retake_proven(clip, clips)
                ):
                    continue
                if clip.clip_id not in dropped:
                    auto_retakes += 1
                    auto_retake_ids.add(clip.clip_id)
                dropped.add(clip.clip_id)
    dropped.difference_update(confirmed)
    if auto_retake_ids:
        candidate_clips = [
            clip for clip in clips if clip.clip_id in auto_retake_ids
        ]
        kept_clips = [
            clip for clip in clips if clip.clip_id not in dropped
        ]
        recall_result = guard_unique_word_recall(kept_clips, candidate_clips)
        reverted_ids = {
            int(clip_id)
            for clip_id in recall_result.reverted_clip_ids
            if isinstance(clip_id, int) and not isinstance(clip_id, bool)
        }
        if reverted_ids:
            dropped.difference_update(reverted_ids)
            auto_retake_ids.difference_update(reverted_ids)
            auto_retakes = len(auto_retake_ids)
            guard_flags.extend(recall_result.review_flags)
    auto_hallucinations = sum(
        1
        for clip in clips
        if auto_drop_hallucinations
        and "HALLUCINATION" in clip.flags
        and clip.clip_id in dropped
        and clip.clip_id not in confirmed
    )
    auto_retake_ids.difference_update(confirmed)
    return (
        dropped,
        confirmed,
        auto_hallucinations,
        auto_retakes,
        auto_retake_ids,
        guard_flags,
    )


def _clip_groups(
    clips: Sequence[AtomicClip],
    dropped: set[int],
    *,
    min_silence_ms: int,
) -> list[list[object]]:
    ordered = sorted(clips, key=lambda item: (item.start_sample, item.clip_id))
    groups: list[list[object]] = []
    last_kept_index: int | None = None
    for index, clip in enumerate(ordered):
        if clip.clip_id in dropped:
            continue
        if groups and last_kept_index is not None:
            previous_group = groups[-1]
            previous_clip = previous_group[2][-1]  # type: ignore[index]
            between_dropped = any(
                item.clip_id in dropped
                for item in ordered[last_kept_index + 1 : index]
            )
            gap = clip.start_sample - previous_clip.end_sample
            if (
                not between_dropped
                and not previous_clip.trimmed_right
                and not clip.trimmed_left
                and gap < min_silence_ms * SAMPLE_RATE // 1000
            ):
                previous_group[1] = clip.end_sample
                previous_group[2].append(clip)  # type: ignore[union-attr]
                last_kept_index = index
                continue
        groups.append(
            [clip.start_sample, clip.end_sample, [clip], index]
        )
        last_kept_index = index
    return groups


def _clip_padded_intervals(
    groups: Sequence[Sequence[object]],
    *,
    media_samples: int,
    pad_before_ms: int,
    pad_after_ms: int,
    max_pause_ms: int,
    all_clips_ordered: Sequence[AtomicClip] | None = None,
    dropped_ids: set[int] | None = None,
) -> list[tuple[int, int, list[AtomicClip]]]:
    intervals: list[tuple[int, int, list[AtomicClip]]] = []
    pad_before = pad_before_ms * SAMPLE_RATE // 1000
    pad_after = pad_after_ms * SAMPLE_RATE // 1000
    pad_total = pad_before + pad_after
    pause_budget = max_pause_ms * SAMPLE_RATE // 1000
    ordered = list(all_clips_ordered or ())
    dropped = set(dropped_ids or ())
    positions = {
        clip.clip_id: index for index, clip in enumerate(ordered)
    }
    for index, group in enumerate(groups):
        start = int(group[0])
        end = int(group[1])
        members = list(group[2])  # type: ignore[arg-type]
        previous_neighbor: AtomicClip | None = None
        next_neighbor: AtomicClip | None = None
        if ordered and members:
            first_pos = positions.get(members[0].clip_id)
            last_pos = positions.get(members[-1].clip_id)
            if first_pos is not None and first_pos > 0:
                previous_neighbor = ordered[first_pos - 1]
            if last_pos is not None and last_pos + 1 < len(ordered):
                next_neighbor = ordered[last_pos + 1]
        if previous_neighbor is not None:
            previous_end = previous_neighbor.end_sample
        elif ordered:
            previous_end = 0
        else:
            previous_end = int(groups[index - 1][1]) if index > 0 else 0
        if next_neighbor is not None:
            next_start = next_neighbor.start_sample
        elif ordered:
            next_start = media_samples
        else:
            next_start = (
                int(groups[index + 1][0])
                if index + 1 < len(groups)
                else media_samples
            )
        left_gap = max(0, start - previous_end)
        right_gap = max(0, next_start - end)
        if members and members[0].trimmed_left:
            left = 0
        elif previous_neighbor is None and (ordered or index == 0):
            left = min(pad_before, start)
        else:
            left = min(pad_before, left_gap // 2)
        if members and members[-1].trimmed_right:
            right = 0
        elif next_neighbor is None and (
            ordered or index + 1 == len(groups)
        ):
            right = min(pad_after, media_samples - end)
        else:
            right = min(pad_after, right_gap // 2)
        neighbor_dropped = bool(
            (previous_neighbor and previous_neighbor.clip_id in dropped)
            or (next_neighbor and next_neighbor.clip_id in dropped)
        )
        if pause_budget > pad_total and not neighbor_dropped:
            extra = pause_budget - pad_total
            if previous_neighbor is None:
                left_room = max(0, start - left)
            else:
                left_room = max(0, left_gap // 2 - left)
            left_extra = min(extra // 2, left_room)
            left += left_extra
            if next_neighbor is None:
                right_room = max(0, media_samples - end - right)
            else:
                right_room = max(0, right_gap // 2 - right)
            right += min(extra - left_extra, right_room)
        intervals.append(
            (
                max(0, start - left),
                min(media_samples, end + right),
                members,
            )
        )
    return intervals


def _subtract_clip_ranges(
    intervals: Sequence[tuple[int, int, list[AtomicClip]]],
    ranges: Sequence[DiscardRange],
) -> list[tuple[int, int, list[AtomicClip]]]:
    sample_ranges = [item.to_samples() for item in ranges]
    result: list[tuple[int, int, list[AtomicClip]]] = []
    for start, end, members in intervals:
        fragments = [(start, end)]
        for cut_start, cut_end in sample_ranges:
            next_fragments: list[tuple[int, int]] = []
            for left, right in fragments:
                next_fragments.extend(
                    _subtract_interval(left, right, cut_start, cut_end)
                )
            fragments = next_fragments
        for left, right in fragments:
            if right > left:
                result.append((left, right, members))
    return result


def _align_planning_clips(
    loaded_clips: Sequence[AtomicClip],
    base_trims: Sequence[ClipTrim],
    *,
    work: Path,
    align_scope: str,
    dry_run: bool,
    verify_language: str,
    exclude_clip_ids: frozenset[int] = frozenset(),
) -> tuple[list[AtomicClip], list[int], str | None, object, list[int]]:
    """Align trim (or all kept) clips; dry-run reads cache only."""
    planning_clips = list(loaded_clips)
    aligned_clip_ids: list[int] = []
    aligner_error: str | None = None
    hf_rms = None
    skipped_tokenless: list[int] = []
    align_ids = {
        trim.clip_id
        for trim in base_trims
        if trim.clip_id not in exclude_clip_ids
    }
    if align_scope == "all_kept" and not dry_run:
        align_ids |= {
            clip.clip_id
            for clip in loaded_clips
            if clip.words
            and clip.clip_id not in exclude_clip_ids
            and any(
                character.isalnum()
                for word in clip.words
                for character in word.text
            )
        }
        skipped_tokenless.extend(
            clip.clip_id
            for clip in loaded_clips
            if clip.words
            and clip.clip_id not in exclude_clip_ids
            and clip.clip_id not in align_ids
            and not any(
                character.isalnum()
                for word in clip.words
                for character in word.text
            )
        )
    _skip_kwargs: dict[str, Any] = {}
    try:
        import inspect as _inspect

        _params = _inspect.signature(
            aligner.align_clips_for_trims
        ).parameters
        if "skipped_out" in _params or any(
            param.kind is _inspect.Parameter.VAR_KEYWORD
            for param in _params.values()
        ):
            _skip_kwargs = {"skipped_out": skipped_tokenless}
    except (TypeError, ValueError):
        _skip_kwargs = {}
    if align_ids and not dry_run:
        wav_path = work / "analysis_16k.wav"
        if wav_path.is_file():
            audio_16k = load_wav_16k_float32(wav_path)
            hf_rms = compute_hf_rms_db_10ms(audio_16k)
            (
                planning_clips,
                aligned_clip_ids,
                aligner_error,
            ) = aligner.align_clips_for_trims(
                loaded_clips,
                align_ids,
                audio_16k,
                work,
                language=verify_language,
                write_cache=True,
                **_skip_kwargs,
            )
        else:
            aligner_error = (
                "analysis_16k.wav missing; rerun cut_analyze"
            )
    elif base_trims:
        wav_path = work / "analysis_16k.wav"
        if wav_path.is_file():
            audio_16k = load_wav_16k_float32(wav_path)
            hf_rms = compute_hf_rms_db_10ms(audio_16k)
            (
                planning_clips,
                aligned_clip_ids,
                aligner_error,
            ) = aligner.align_clips_for_trims(
                loaded_clips,
                {trim.clip_id for trim in base_trims},
                audio_16k,
                work,
                language=verify_language,
                write_cache=not dry_run,
                **_skip_kwargs,
            )
        else:
            aligner_error = (
                "analysis_16k.wav missing; rerun cut_analyze"
            )
    elif dry_run:
        cache_entries = aligner._read_cache(
            work / "aligned_words.json"
        )
        if cache_entries:
            model_id = aligner.ALIGNER_MODELS.get(
                (verify_language or "pt").lower()[:2],
                aligner.ALIGNER_MODELS["pt"],
            )
            aligned_clip_ids = [
                clip.clip_id
                for clip in loaded_clips
                if clip.words
                and aligner._cache_key(clip, model_id)
                in cache_entries
            ]
    return (
        planning_clips,
        aligned_clip_ids,
        aligner_error,
        hf_rms,
        list(dict.fromkeys(skipped_tokenless)),
    )


def _load_verify_cache(work: Path, plan: CutPlan) -> Any | None:
    """Reuse a cached verify summary when the plan signature matches."""
    report_path = Path(work) / "verify_report.json"
    if not report_path.is_file():
        return None
    try:
        payload = json.loads(
            report_path.read_text(encoding="utf-8-sig")
        )
        summary = VerifySummary.model_validate(payload)
    except Exception:  # noqa: BLE001 - corrupt cache: full verify
        return None
    from . import verify as _verify_module

    if summary.plan_signature != _verify_module.compute_plan_signature(
        plan
    ):
        return None
    return summary


def _parse_safe_action(
    action: dict[str, Any],
) -> tuple[list[int], ClipTrim | None]:
    """Parse one deterministic suggested action into drops + trim."""
    drops = [
        int(item)
        for item in (action.get("drop_clip_ids") or [])
        if isinstance(item, int) and not isinstance(item, bool)
    ]
    trim = None
    clip_id = action.get("clip_id")
    if isinstance(clip_id, int) and not isinstance(clip_id, bool):
        excisions = [
            ClipExcision.model_validate(item)
            for item in (action.get("excise_ranges") or [])
            if isinstance(item, dict)
        ]
        trim = ClipTrim(
            clip_id=clip_id,
            trim_start_at_word_index=action.get(
                "trim_start_at_word_index"
            ),
            trim_end_before_word_index=action.get(
                "trim_end_before_word_index"
            ),
            excise_ranges=excisions,
            expected_start_word=action.get("expected_start_word"),
            expected_end_before_word=action.get(
                "expected_end_before_word"
            ),
            force=bool(action.get("force", False)),
        )
    return drops, trim


def _remaining_clip_duration_sec(clip: AtomicClip) -> float:
    duration = (clip.end_sample - clip.start_sample) / float(SAMPLE_RATE)
    if clip.words:
        word_span = (
            clip.words[-1].end_sample - clip.words[0].start_sample
        ) / float(SAMPLE_RATE)
        duration = min(duration, max(0.0, word_span))
    return duration


def _is_trim_stub(clip: AtomicClip) -> bool:
    words = clip.words
    if len(words) <= 2 and (
        _remaining_clip_duration_sec(clip) < _STUB_MAX_DURATION_SEC
    ):
        return True
    if len(words) <= 3:
        tokens = [
            token
            for word in words
            for token in _clip_text_tokens(word.text)
        ]
        if not tokens:
            tokens = _clip_text_tokens(clip.text)
        if tokens and tokens[-1] in _SUSPENDED_STUB_TOKENS:
            return True
    return False


def _trial_stub_clip_id(trial: Any, trim: Any) -> int | None:
    clip_id = getattr(trim, "clip_id", None)
    if clip_id is None:
        return None
    for clip in getattr(trial, "clips", ()) or ():
        if clip.clip_id == clip_id and _is_trim_stub(clip):
            return int(clip_id)
    return None


def _auto_discard_static_long_gaps(
    build: Any,
    *,
    work: Path | None,
    dry_run: bool,
) -> Any:
    current_plan = build.plan
    if work is None or not current_plan.long_silent_gaps:
        return build
    if not any(
        gap.visual_kind == "unchecked"
        for gap in current_plan.long_silent_gaps
    ):
        return build
    from .planner_cache import _probe_long_silent_gaps

    planner_module = sys.modules.get(f"{__package__}.planner")
    probe_fn = getattr(planner_module, "probe_gap_visual_motion", None)
    probed = _probe_long_silent_gaps(
        current_plan,
        work,
        dry_run=dry_run,
        probe_fn=probe_fn if callable(probe_fn) else None,
    )
    static_gaps = [
        gap
        for gap in probed.long_silent_gaps
        if gap.visual_kind == "static_pause"
        and float(gap.duration_sec) > 2.0
    ]
    if not static_gaps:
        build.plan = probed
        return build
    remaining = [
        gap
        for gap in probed.long_silent_gaps
        if not (
            gap.visual_kind == "static_pause"
            and float(gap.duration_sec) > 2.0
        )
    ]
    actions = list(probed.auto_applied_actions)
    actions.extend(
        {
            "action": "discard_long_silent_gap",
            "reason": "static_pause_auto_discard",
            "source_start_sec": round(float(gap.source_start_sec), 6),
            "source_end_sec": round(float(gap.source_end_sec), 6),
            "duration_sec": round(float(gap.duration_sec), 6),
        }
        for gap in static_gaps
    )
    build.plan = probed.model_copy(
        update={
            "long_silent_gaps": remaining,
            "auto_applied_actions": actions,
        }
    )
    return build


def _auto_apply_over_prunes(
    all_clips: Sequence[AtomicClip],
    drop_ids: Sequence[int],
    trial: Any,
) -> bool:
    """Fail closed when auto-discards keep <30% of >=10 original speech clips."""
    speech_ids = {
        clip.clip_id for clip in all_clips if clip.kind == "speech"
    }
    if len(speech_ids) < 10:
        return False
    dropped = set(int(item) for item in drop_ids)
    dropped.update(
        int(item)
        for item in (getattr(trial.plan, "dropped_clip_ids", ()) or ())
        if isinstance(item, int) and not isinstance(item, bool)
    )
    kept = len(speech_ids - dropped)
    return kept * 100 < len(speech_ids) * 30


def _auto_apply_guard_candidates(
    *,
    clips: Sequence[AtomicClip],
    drop_ids: set[int],
    excluded_ids: set[int],
    final_dropped_ids: set[int] | None = None,
) -> tuple[list[AtomicClip], list[AtomicClip]]:
    candidate_ids = drop_ids - excluded_ids
    if not candidate_ids:
        return [], []
    final_dropped = (
        set(final_dropped_ids)
        if final_dropped_ids is not None
        else set(candidate_ids)
    )
    kept_clips = [
        clip for clip in clips if clip.clip_id not in final_dropped
    ]
    by_id = {clip.clip_id: clip for clip in clips}
    opening_ids = _opening_block_clip_ids(clips)
    dropped_candidates: list[AtomicClip] = []
    for clip_id in sorted(candidate_ids & final_dropped):
        clip = by_id.get(clip_id)
        if clip is None or clip.kind != "speech":
            continue
        if clip.clip_id in opening_ids:
            if not _opening_retake_proven(clip, clips):
                return kept_clips, [clip]
            # A proven retake/substitute carries the opening content
            # forward even when surface lexical overlap is partial.
            continue
        dropped_candidates.append(clip)
    return kept_clips, dropped_candidates


def _auto_apply_guard_notes(
    *,
    clips: Sequence[AtomicClip],
    drop_ids: set[int],
    excluded_ids: set[int],
    final_dropped_ids: set[int] | None = None,
) -> list[dict[str, object]]:
    kept_clips, dropped_candidates = _auto_apply_guard_candidates(
        clips=clips,
        drop_ids=drop_ids,
        excluded_ids=excluded_ids,
        final_dropped_ids=final_dropped_ids,
    )
    if not dropped_candidates:
        return []
    result = guard_unique_word_recall(kept_clips, dropped_candidates)
    return result.review_flags


def _auto_apply_preserves_dropped_content(
    trial: Any,
    *,
    clips: Sequence[AtomicClip],
    drop_ids: set[int],
    excluded_ids: set[int],
) -> bool:
    candidate_ids = drop_ids - excluded_ids
    if not candidate_ids:
        return True
    final_dropped = set(
        getattr(trial.plan, "dropped_clip_ids", ()) or ()
    ) | set(candidate_ids)
    kept_clips, dropped_candidates = _auto_apply_guard_candidates(
        clips=clips,
        drop_ids=drop_ids,
        excluded_ids=excluded_ids,
        final_dropped_ids=final_dropped,
    )
    if not dropped_candidates:
        return True
    result = guard_unique_word_recall(kept_clips, dropped_candidates)
    return not result.reverted_clips


def _review_flag_from_dict(note: Mapping[str, object]) -> ReviewFlag:
    raw_ids = note.get("clip_ids")
    clip_ids = [
        int(item)
        for item in (raw_ids if isinstance(raw_ids, (list, tuple)) else [])
        if isinstance(item, int) and not isinstance(item, bool)
    ]
    start = float(note.get("source_start_sec") or 0.0)
    end = max(start + 1e-6, float(note.get("source_end_sec") or start + 1e-6))
    kind = str(note.get("kind") or "unique_word_recall_guard")
    if kind not in {
        "internal_stutter",
        "non_speech_audio",
        "paraphrase_warning",
        "empty_asr_check",
        "internal_restart",
        "unique_word_recall_guard",
    }:
        kind = "unique_word_recall_guard"
    return ReviewFlag(
        kind=kind,  # type: ignore[arg-type]
        clip_ids=clip_ids,
        source_start_sec=max(0.0, start),
        source_end_sec=end,
        snippet=str(note.get("snippet") or ""),
        note=str(note.get("note") or ""),
    )


def _auto_apply_safe_actions(
    build: Any,
    *,
    build_kwargs: dict[str, Any],
    base_drop: list[int],
    base_trims: list[Any],
    work: Path | None = None,
    dry_run: bool = False,
) -> Any:
    """Apply deterministic suggested actions with rollback (<=4 passes).

    Each pass first tries the whole batch in a single rebuild;
    only when the batch would introduce new destructive warnings or
    a take-order inversion does it fall back to per-action trials
    with individual rollback.
    """
    applied: list[dict[str, Any]] = []
    cur_drop = list(base_drop)
    cur_trims = list(base_trims)
    all_clips = list(build_kwargs.get("clips") or build.clips or ())
    baseline_dropped = set(
        getattr(build.plan, "dropped_clip_ids", ()) or ()
    ) | set(base_drop)
    baseline_warnings = _destructive_warning_keys(build.plan)
    guard_notes: dict[tuple[object, ...], dict[str, object]] = {}

    def _record_guard_notes(
        drop: list[int],
        trial: Any | None,
    ) -> None:
        final_dropped = set(drop)
        if trial is not None:
            final_dropped.update(
                int(item)
                for item in (
                    getattr(trial.plan, "dropped_clip_ids", ()) or ()
                )
                if isinstance(item, int) and not isinstance(item, bool)
            )
        notes = _auto_apply_guard_notes(
            clips=all_clips,
            drop_ids=set(drop),
            excluded_ids=baseline_dropped,
            final_dropped_ids=final_dropped,
        )
        for note in notes:
            raw_ids = note.get("clip_ids")
            key = (
                tuple(raw_ids) if isinstance(raw_ids, (list, tuple)) else (),
                str(note.get("note") or ""),
            )
            guard_notes.setdefault(key, note)

    def _trial(
        drop: list[int],
        trims: list[Any],
        *,
        enforce_content_guard: bool = True,
    ) -> Any | None:
        try:
            trial = _build_clip_plan(
                **{
                    **build_kwargs,
                    "discard_clip_ids": drop,
                    "trim_clips": trims,
                    "aligned_clip_ids": build.plan.aligned_clip_ids,
                }
            )
        except (PlannerError, ValueError):
            return None
        if _destructive_warning_keys(trial.plan) - baseline_warnings:
            return None
        if enforce_content_guard and not _auto_apply_preserves_dropped_content(
            trial,
            clips=all_clips,
            drop_ids=set(drop),
            excluded_ids=baseline_dropped,
        ):
            _record_guard_notes(drop, trial)
            return None
        if _auto_apply_over_prunes(all_clips, drop, trial):
            return None
        if any(
            item.kind == "take_order_inversion"
            for item in trial.plan.residual_repetitions
        ):
            return None
        return trial

    for pass_index in range(4):
        parsed: list[
            tuple[dict[str, Any], list[int], ClipTrim | None]
        ] = []
        for residual in build.plan.residual_repetitions:
            if not residual.suggested_action:
                continue
            action = dict(residual.suggested_action)
            if action.get("safe") is False:
                continue
            issue = _auto_apply_action_safety(
                action,
                list(build.clips or ()),
                residual_kind=residual.kind,
                sentence_ids=residual.sentence_ids,
                similarity=residual.similarity,
            )
            if issue is not None:
                continue
            if (
                _opening_action_issue(
                    action,
                    all_clips,
                    str(residual.kind or ""),
                )
                is not None
            ):
                continue
            drops, trim = _parse_safe_action(action)
            if drops or trim is not None:
                parsed.append((action, drops, trim))
        if not parsed:
            break
        batch_drop = list(
            dict.fromkeys(
                [
                    *cur_drop,
                    *(
                        clip_id
                        for _action, drops, _trim in parsed
                        for clip_id in drops
                    ),
                ]
            )
        )
        batch_trims = [
            *cur_trims,
            *(
                trim
                for _action, _drops, trim in parsed
                if trim is not None
            ),
        ]
        batch_trial = _trial(batch_drop, batch_trims)
        batch_has_stub = batch_trial is not None and any(
            trim is not None
            and _trial_stub_clip_id(batch_trial, trim) is not None
            for _action, _drops, trim in parsed
        )
        if batch_trial is not None and not batch_has_stub:
            build = batch_trial
            cur_drop = batch_drop
            cur_trims = batch_trims
            baseline_warnings = _destructive_warning_keys(build.plan)
            applied.extend(
                {"action": action, "pass": pass_index + 1}
                for action, _drops, _trim in parsed
            )
            continue
        progressed = False
        for action, drops, trim in parsed:
            trial_drop = list(dict.fromkeys([*cur_drop, *drops]))
            trial_trims = [*cur_trims]
            if trim is not None:
                trial_trims.append(trim)
            trial = _trial(trial_drop, trial_trims)
            if trial is None:
                continue
            if trim is not None and _trial_stub_clip_id(trial, trim):
                dropped_drop = list(
                    dict.fromkeys([*trial_drop, int(trim.clip_id)])
                )
                dropped_trims = [
                    item
                    for item in trial_trims
                    if getattr(item, "clip_id", None) != trim.clip_id
                ]
                dropped_trial = _trial(
                    dropped_drop,
                    dropped_trims,
                    enforce_content_guard=False,
                )
                if dropped_trial is None:
                    continue
                build = dropped_trial
                cur_drop = dropped_drop
                cur_trims = dropped_trims
                baseline_warnings = _destructive_warning_keys(
                    build.plan
                )
                applied.append(
                    {
                        "action": action,
                        "pass": pass_index + 1,
                        "stub_clip_dropped": int(trim.clip_id),
                    }
                )
                progressed = True
                continue
            build = trial
            cur_drop = trial_drop
            cur_trims = trial_trims
            baseline_warnings = _destructive_warning_keys(build.plan)
            applied.append({"action": action, "pass": pass_index + 1})
            progressed = True
        if not progressed:
            break
    residuals: list[Any] = []
    annotated_blocked = False
    for residual in build.plan.residual_repetitions:
        action = residual.suggested_action
        if action:
            raw_issue = (
                None
                if action.get("safe") is False
                else _auto_apply_action_safety(
                    dict(action),
                    list(build.clips or ()),
                    residual_kind=residual.kind,
                    sentence_ids=residual.sentence_ids,
                    similarity=residual.similarity,
                )
            )
            if raw_issue is None:
                raw_issue = _opening_action_issue(
                    action,
                    all_clips,
                    str(residual.kind or ""),
                )
            issue = action.get("safe") is False or raw_issue is not None
            if issue and action.get("safe") is not False:
                updated_action = {**action, "safe": False}
                if raw_issue == "ungrammatical_seam":
                    updated_action["reason"] = "ungrammatical_seam"
                elif raw_issue == "opening_content_protected":
                    updated_action["reason"] = "opening_content_protected"
                action = updated_action
                residual = residual.model_copy(
                    update={"suggested_action": action}
                )
                annotated_blocked = True
        residuals.append(residual)
    if annotated_blocked:
        build.plan = build.plan.model_copy(
            update={"residual_repetitions": residuals}
        )
    if applied:
        build.plan = build.plan.model_copy(
            update={"auto_applied_actions": applied}
        )
    elif annotated_blocked:
        build.plan = build.plan.model_copy(
            update={"auto_applied_actions": []}
        )
    if guard_notes:
        existing_keys = {
            (tuple(flag.clip_ids), flag.note)
            for flag in build.plan.review_flags
        }
        new_flags = [
            _review_flag_from_dict(note)
            for key, note in guard_notes.items()
            if key not in existing_keys
        ]
        if new_flags:
            build.plan = build.plan.model_copy(
                update={
                    "review_flags": [
                        *build.plan.review_flags,
                        *new_flags,
                    ]
                }
            )
    return _auto_discard_static_long_gaps(
        build,
        work=work,
        dry_run=dry_run,
    )

def _auto_apply_and_realign(
    build: Any,
    *,
    build_kwargs: dict[str, Any],
    base_drop: list[int],
    base_trims: list[Any],
    planning_clips: Any,
    work: Path,
    verify_language: str,
    dry_run: bool,
    aligner_error: str | None,
    skipped_tokenless: list[int],
) -> Any:
    """Auto-apply safe actions, then CTC-align newly trimmed clips."""
    build = _auto_apply_safe_actions(
        build,
        build_kwargs=build_kwargs,
        base_drop=base_drop,
        base_trims=base_trims,
        work=work,
        dry_run=dry_run,
    )
    build.plan = build.plan.model_copy(
        update={
            "aligner_error": aligner_error,
            "skipped_tokenless_clip_ids": list(skipped_tokenless),
        }
    )
    if dry_run:
        return build
    missing = sorted(
        {trim.clip_id for trim in build.plan.applied_trims}
        - set(build.plan.aligned_clip_ids)
    )
    wav_path = Path(work) / "analysis_16k.wav"
    if not missing or not wav_path.is_file():
        return build
    skipped_extra: list[int] = []
    new_clips, newly_aligned, align_error = aligner.align_clips_for_trims(
        planning_clips,
        set(missing),
        load_wav_16k_float32(wav_path),
        Path(work),
        language=verify_language,
        write_cache=True,
        skipped_out=skipped_extra,
    )
    if align_error is not None:
        build.plan = build.plan.model_copy(
            update={"aligner_error": align_error}
        )
        return build
    if not newly_aligned:
        return build
    blocked_keys = {
        (
            residual.kind,
            tuple(residual.sentence_ids),
            residual.snippet,
        )
        for residual in build.plan.residual_repetitions
        if (residual.suggested_action or {}).get("safe") is False
    }
    rebuilt = _build_clip_plan(
        **{
            **build_kwargs,
            "clips": new_clips,
            "discard_clip_ids": list(build.plan.dropped_clip_ids),
            "trim_clips": list(build.plan.applied_trims),
            "aligned_clip_ids": sorted(
                set(build.plan.aligned_clip_ids) | set(newly_aligned)
            ),
        }
    )
    if blocked_keys:
        residuals: list[Any] = []
        for residual in rebuilt.plan.residual_repetitions:
            key = (
                residual.kind,
                tuple(residual.sentence_ids),
                residual.snippet,
            )
            if key in blocked_keys and residual.suggested_action:
                residual = residual.model_copy(
                    update={
                        "suggested_action": {
                            **residual.suggested_action,
                            "safe": False,
                        }
                    }
                )
            residuals.append(residual)
        rebuilt.plan = rebuilt.plan.model_copy(
            update={"residual_repetitions": residuals}
        )
    rebuilt.plan = rebuilt.plan.model_copy(
        update={
            "aligner_error": aligner_error,
            "skipped_tokenless_clip_ids": list(
                dict.fromkeys([*skipped_tokenless, *skipped_extra])
            ),
            "auto_applied_actions": list(build.plan.auto_applied_actions),
        }
    )
    return rebuilt


_VERIFY_RESIDUAL_KINDS: dict[str, str] = {
    "consecutive_word": "consecutive_word",
    "ngram_repeat": "ngram_repeat",
    "fuzzy_restart": "internal_restart",
    "junction_retake": "containment_retake",
    "junction_echo": "short_boundary_echo",
    "internal_restart": "internal_restart",
    "boundary_overlap": "boundary_overlap",
    "short_boundary_echo": "short_boundary_echo",
    "aborted_clip": "aborted_clip",
    "containment_retake": "containment_retake",
    "fragmented_retake": "fragmented_retake",
    "similar_sentence": "similar_sentence",
    "bigram_stutter": "bigram_stutter",
    "cross_cut_echo": "cross_cut_echo",
}


def _plan_state_hash(plan: CutPlan) -> str:
    payload = {
        "segments": [
            segment.model_dump(mode="json") for segment in plan.segments
        ],
        "dropped_clip_ids": sorted(plan.dropped_clip_ids),
        "applied_trims": [
            trim.model_dump(mode="json") for trim in plan.applied_trims
        ],
        "removed_segments": [
            {
                "in": item.source_in_sample,
                "out": item.source_out_sample,
                "reason": item.reason,
            }
            for item in plan.removed_segments
        ],
    }
    return hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _verify_action_applyable(action: Mapping[str, object]) -> bool:
    if action.get("safe") is False:
        return False
    drops = action.get("drop_clip_ids")
    if isinstance(drops, list) and any(
        isinstance(item, int) and not isinstance(item, bool)
        for item in drops
    ):
        return True
    clip_id = action.get("clip_id")
    if not isinstance(clip_id, int) or isinstance(clip_id, bool):
        return False
    return any(
        key in action
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    )


def _verify_discard_range(
    item: Mapping[str, object],
) -> DiscardRange | None:
    suggestion = item.get("discard_range_suggestion")
    if isinstance(suggestion, Mapping):
        raw_start = suggestion.get("start_sec")
        raw_end = suggestion.get("end_sec")
        if (
            isinstance(raw_start, (int, float))
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, (int, float))
            and not isinstance(raw_end, bool)
            and float(raw_end) > float(raw_start) >= 0.0
        ):
            return DiscardRange(
                start_sec=float(raw_start),
                end_sec=float(raw_end),
                reason=str(
                    suggestion.get("reason") or "verify_heard_repetition"
                ),
            )
        raw_start = suggestion.get("start_sample")
        raw_end = suggestion.get("end_sample")
        if (
            isinstance(raw_start, int)
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, int)
            and not isinstance(raw_end, bool)
            and raw_end > raw_start >= 0
        ):
            return DiscardRange(
                start_sample=raw_start,
                end_sample=raw_end,
                reason=str(
                    suggestion.get("reason") or "verify_heard_repetition"
                ),
            )
        return None
    if isinstance(suggestion, (list, tuple)) and len(suggestion) == 2:
        raw_start, raw_end = suggestion
        if (
            isinstance(raw_start, (int, float))
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, (int, float))
            and not isinstance(raw_end, bool)
            and float(raw_end) > float(raw_start) >= 0.0
        ):
            return DiscardRange(
                start_sec=float(raw_start),
                end_sec=float(raw_end),
                reason="verify_heard_repetition",
            )
    for start_key, end_key in (
        ("source_start_sample", "source_end_sample"),
        ("source_start_sec", "source_end_sec"),
    ):
        raw_start = item.get(start_key)
        raw_end = item.get(end_key)
        if (
            isinstance(raw_start, (int, float))
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, (int, float))
            and not isinstance(raw_end, bool)
            and float(raw_end) > float(raw_start) >= 0.0
        ):
            if start_key.endswith("_sample"):
                return DiscardRange(
                    start_sample=int(raw_start),
                    end_sample=int(raw_end),
                    reason=str(
                        item.get("reason")
                        or ("dead_silence" if "edit_sec" in item else "verify_heard_repetition")
                    ),
                )
            return DiscardRange(
                start_sec=float(raw_start),
                end_sec=float(raw_end),
                reason=str(
                    item.get("reason")
                    or ("dead_silence" if "edit_sec" in item else "verify_heard_repetition")
                ),
            )
    return None


def _verify_keep_last_take_drops(
    action: Mapping[str, object],
    clips: Sequence[AtomicClip],
) -> list[int]:
    raw_keeper = action.get("keep_last_take_clip_id")
    keeper_ids = (
        [raw_keeper]
        if isinstance(raw_keeper, int)
        and not isinstance(raw_keeper, bool)
        else list(raw_keeper)
        if isinstance(raw_keeper, (list, tuple))
        else []
    )
    keeper_ids = [
        int(item)
        for item in keeper_ids
        if isinstance(item, int) and not isinstance(item, bool)
    ]
    if not keeper_ids:
        grouped = [
            clip for clip in clips if clip.retake_group is not None
        ]
        if not grouped:
            return []
        group = grouped[0].retake_group
        members = [
            clip for clip in grouped if clip.retake_group == group
        ]
        keeper = max(
            members,
            key=lambda clip: (clip.start_sample, clip.clip_id),
        )
        return sorted(
            clip.clip_id
            for clip in members
            if clip.clip_id != keeper.clip_id
            and clip.start_sample < keeper.start_sample
        )
    for keeper in clips:
        if keeper_ids and keeper.clip_id not in keeper_ids:
            continue
        if not keeper_ids and keeper.retake_group is None:
            continue
        if keeper.retake_group is None:
            continue
        return sorted(
            clip.clip_id
            for clip in clips
            if clip.clip_id != keeper.clip_id
            and clip.retake_group == keeper.retake_group
            and clip.start_sample < keeper.start_sample
        )
    return []


def _verify_suggestions(
    summary: VerifySummary | None,
    clips: Sequence[AtomicClip] = (),
) -> tuple[list[ResidualRepetition], list[DiscardRange]]:
    if summary is None:
        return [], []
    residuals: list[ResidualRepetition] = []
    ranges: list[DiscardRange] = []
    for item in summary.heard_repetitions:
        if not isinstance(item, Mapping):
            continue
        if item.get("status") == "confirmed":
            continue
        if item.get("safe") is False:
            continue
        clip_ids = [
            int(value)
            for value in (item.get("clip_ids") or [])
            if isinstance(value, int) and not isinstance(value, bool)
        ]
        raw_action = item.get("suggested_action")
        action = dict(raw_action) if isinstance(raw_action, Mapping) else None
        if action is not None and not action.get("drop_clip_ids"):
            if (
                "clip_id" not in action
                and any(
                    key in action
                    for key in (
                        "trim_start_at_word_index",
                        "trim_end_before_word_index",
                        "excise_ranges",
                    )
                )
                and clip_ids
            ):
                action["clip_id"] = clip_ids[0]
        if action is not None and action.get("keep_last_take") and not any(
            key in action
            for key in (
                "drop_clip_ids",
                "trim_start_at_word_index",
                "trim_end_before_word_index",
                "excise_ranges",
            )
        ):
            drop_ids = _verify_keep_last_take_drops(action, clips)
            if drop_ids:
                action["drop_clip_ids"] = drop_ids
        discard_range = _verify_discard_range(item)
        prefer_range = bool(
            discard_range is not None
            and action is not None
            and action.get("drop_clip_ids")
            and not any(
                key in action
                for key in (
                    "trim_start_at_word_index",
                    "trim_end_before_word_index",
                    "excise_ranges",
                )
            )
        )
        if action is not None and not prefer_range and _verify_action_applyable(action):
            kind = _VERIFY_RESIDUAL_KINDS.get(
                str(item.get("kind") or ""),
                "similar_sentence",
            )
            try:
                similarity = float(item.get("similarity", 1.0))
            except (TypeError, ValueError):
                similarity = 1.0
            similarity = max(0.0, min(1.0, similarity))
            residuals.append(
                ResidualRepetition(
                    kind=kind,  # type: ignore[arg-type]
                    sentence_ids=sorted(set(clip_ids)),
                    snippet=str(
                        item.get("words")
                        or item.get("snippet")
                        or item.get("kind")
                        or "verify_heard_repetition"
                    ),
                    similarity=similarity,
                    suggested_action=action,
                )
            )
            continue
        if discard_range is not None:
            ranges.append(discard_range)
    for item in summary.dead_silences:
        if not isinstance(item, Mapping):
            continue
        discard_range = _verify_discard_range(item)
        if discard_range is not None:
            ranges.append(discard_range)
    return residuals, ranges


def _residual_identity(residual: ResidualRepetition) -> tuple[str, str]:
    return (
        residual.kind,
        json.dumps(
            residual.suggested_action or {},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        ),
    )


def _destructive_warning_keys(plan: CutPlan) -> set[tuple[int, str, str]]:
    return {
        (warning.clip_id, warning.text, warning.note)
        for warning in plan.destructive_drop_warnings
    }


def _applied_action_signatures(
    entries: Sequence[Mapping[str, object]],
) -> list[str]:
    signatures: list[str] = []
    for entry in entries:
        action = entry.get("action")
        if isinstance(action, Mapping):
            signatures.append(
                json.dumps(
                    dict(action),
                    ensure_ascii=False,
                    sort_keys=True,
                    default=str,
                )
            )
    return signatures


def _new_applied_signatures(
    baseline: Sequence[str],
    current: Sequence[str],
) -> list[str]:
    remaining = list(baseline)
    new: list[str] = []
    for signature in current:
        if signature in remaining:
            remaining.remove(signature)
        else:
            new.append(signature)
    return new


def _verify_summary_clean(summary: VerifySummary | None) -> bool:
    if summary is None:
        return False
    if summary.dead_silences_count or summary.dead_silences:
        return False
    return not any(
        isinstance(item, Mapping)
        and item.get("status", "pending") != "confirmed"
        for item in summary.heard_repetitions
    )


def _converge_verify_actions(
    build: Any,
    *,
    base_residuals: Sequence[ResidualRepetition],
    build_kwargs: dict[str, Any],
    base_drop: list[int],
    base_trims: list[Any],
    work: Path,
    rms: np.ndarray,
    loaded_clips: Sequence[AtomicClip],
    force_verify: bool,
    verify_language: str,
    verify_model_size: str,
    verify_asr_backend: Any,
    verify_hotwords: Any,
    verify_model_factory: Callable[..., object] | None,
    aligner_error: str | None,
    skipped_tokenless: list[int],
    max_iterations: int = 3,
) -> Any:
    """Apply verify-borne safe actions and re-verify up to 3 times."""
    base_residuals = [
        residual.model_copy(deep=True) for residual in base_residuals
    ]
    base_ranges = list(build_kwargs.get("discard_ranges") or ())
    accepted_residuals: list[ResidualRepetition] = []
    accepted_ranges: list[DiscardRange] = []
    attempted_residuals: set[tuple[str, str]] = set()
    attempted_ranges: set[tuple[int, int]] = set()
    seen_hashes = {_plan_state_hash(build.plan)}

    def _run_trial(
        residuals: Sequence[ResidualRepetition],
        ranges: Sequence[DiscardRange],
    ) -> Any:
        trial_kwargs = {
            **build_kwargs,
            "discard_ranges": [*base_ranges, *ranges],
        }
        trial = _build_clip_plan(**trial_kwargs)
        trial.plan = trial.plan.model_copy(
            update={
                "residual_repetitions": list(residuals),
                "auto_applied_actions": [],
                "aligner_error": aligner_error,
                "skipped_tokenless_clip_ids": list(skipped_tokenless),
            }
        )
        trial = _auto_apply_safe_actions(
            trial,
            build_kwargs=trial_kwargs,
            base_drop=list(base_drop),
            base_trims=list(base_trims),
            work=work,
        )
        trial.plan = trial.plan.model_copy(
            update={
                "aligner_error": aligner_error,
                "skipped_tokenless_clip_ids": list(skipped_tokenless),
            }
        )
        return trial

    for iteration in range(1, max_iterations + 1):
        summary = build.plan.verify_summary
        candidates, candidate_ranges = _verify_suggestions(
            summary,
            build_kwargs.get("clips") or (),
        )
        fresh_residuals: list[ResidualRepetition] = []
        for residual in candidates:
            identity = _residual_identity(residual)
            if identity in attempted_residuals:
                continue
            attempted_residuals.add(identity)
            fresh_residuals.append(residual)
        fresh_ranges: list[DiscardRange] = []
        for discard_range in candidate_ranges:
            identity = discard_range.to_samples()
            if identity in attempted_ranges:
                continue
            attempted_ranges.add(identity)
            fresh_ranges.append(discard_range)
        if not fresh_residuals and not fresh_ranges:
            break
        baseline_trial = _run_trial(
            [*base_residuals, *accepted_residuals],
            accepted_ranges,
        )
        trial = _run_trial(
            [*base_residuals, *accepted_residuals, *fresh_residuals],
            [*accepted_ranges, *fresh_ranges],
        )
        baseline_warnings = _destructive_warning_keys(
            baseline_trial.plan
        )
        if fresh_ranges and (
            _destructive_warning_keys(trial.plan) - baseline_warnings
        ):
            fresh_ranges = []
            trial = _run_trial(
                [*base_residuals, *accepted_residuals, *fresh_residuals],
                accepted_ranges,
            )
        baseline_hash = _plan_state_hash(baseline_trial.plan)
        trial_hash = _plan_state_hash(trial.plan)
        if trial_hash == baseline_hash:
            break
        new_signatures = _new_applied_signatures(
            _applied_action_signatures(
                baseline_trial.plan.auto_applied_actions
            ),
            _applied_action_signatures(
                trial.plan.auto_applied_actions
            ),
        )
        accepted_count = 0
        for residual in fresh_residuals:
            signature = json.dumps(
                residual.suggested_action or {},
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
            if signature in new_signatures:
                accepted_residuals.append(residual)
                accepted_count += 1
        accepted_range_entries: list[dict[str, object]] = []
        if fresh_ranges:
            warnings_before = _destructive_warning_keys(
                baseline_trial.plan
            )
            if not (
                _destructive_warning_keys(trial.plan) - warnings_before
            ):
                accepted_ranges.extend(fresh_ranges)
                for discard_range in fresh_ranges:
                    start, end = discard_range.to_samples()
                    accepted_range_entries.append(
                        {
                            "action": {
                                "action": "discard_range",
                                "start_sec": round(
                                    start / SAMPLE_RATE, 6
                                ),
                                "end_sec": round(
                                    end / SAMPLE_RATE, 6
                                ),
                                "reason": discard_range.reason,
                            },
                            "pass": iteration,
                        }
                    )
        if accepted_count == 0 and not accepted_range_entries:
            break
        if accepted_range_entries:
            trial.plan = trial.plan.model_copy(
                update={
                    "auto_applied_actions": [
                        *trial.plan.auto_applied_actions,
                        *accepted_range_entries,
                    ]
                }
            )
        verified = _verify_plan_cached(
            trial,
            work,
            rms,
            loaded_clips,
            force_verify=False,
            verify_language=verify_language,
            verify_model_size=verify_model_size,
            verify_asr_backend=verify_asr_backend,
            verify_hotwords=verify_hotwords,
            verify_model_factory=verify_model_factory,
        )
        build = verified
        new_hash = _plan_state_hash(build.plan)
        if new_hash in seen_hashes:
            break
        seen_hashes.add(new_hash)
        if (
            not build.plan.residual_repetitions
            and _verify_summary_clean(build.plan.verify_summary)
        ):
            break
    return build



def _verify_and_converge(
    build: Any,
    build_kwargs: dict[str, Any],
    work: Path,
    rms: Any,
    loaded_clips: Any,
    *,
    force_verify: bool,
    verify_language: str,
    verify_model_size: str,
    verify_asr_backend: Any,
    verify_hotwords: Any,
    verify_model_factory: Any,
    converge: bool,
    base_drop: Sequence[int],
    base_trims: Sequence[Any],
    aligner_error: str | None,
    skipped_tokenless: Sequence[int],
) -> Any:
    build = _verify_plan_cached(
        build,
        work,
        rms,
        loaded_clips,
        force_verify=force_verify,
        verify_language=verify_language,
        verify_model_size=verify_model_size,
        verify_asr_backend=verify_asr_backend,
        verify_hotwords=verify_hotwords,
        verify_model_factory=verify_model_factory,
    )
    if not converge:
        return build
    base_build = _build_clip_plan(**build_kwargs)
    return _converge_verify_actions(
        build,
        base_residuals=base_plan_residuals(base_build),
        build_kwargs=build_kwargs,
        base_drop=list(base_drop),
        base_trims=list(base_trims),
        work=work,
        rms=rms,
        loaded_clips=loaded_clips,
        force_verify=force_verify,
        verify_language=verify_language,
        verify_model_size=verify_model_size,
        verify_asr_backend=verify_asr_backend,
        verify_hotwords=verify_hotwords,
        verify_model_factory=verify_model_factory,
        aligner_error=aligner_error,
        skipped_tokenless=list(skipped_tokenless),
    )


def base_plan_residuals(build: Any) -> list[ResidualRepetition]:
    return [
        residual.model_copy(deep=True)
        for residual in build.plan.residual_repetitions
    ]


def _verify_plan_cached(
    build: Any,
    work: Path,
    rms: Any,
    loaded_clips: Any,
    *,
    force_verify: bool,
    verify_language: str,
    verify_model_size: str,
    verify_asr_backend: Any,
    verify_hotwords: Any,
    verify_model_factory: Any,
) -> Any:
    """Run verify or reuse the signature-matched cache."""
    from . import verify as verify_module
    from .acoustic import (
        compute_hf_rms_db_10ms,
        estimate_hf_noise_floor_db,
        estimate_noise_floor_db,
    )
    from .media import load_wav_16k_float32

    cached = (
        None
        if force_verify
        else _load_verify_cache(work, build.plan)
    )
    if cached is not None:
        build.plan.verify_summary = cached
        build.plan = build.plan.model_copy(
            update={"verify_cached": True}
        )
        return build
    wav_path = Path(work) / "analysis_16k.wav"
    audio_16k = load_wav_16k_float32(wav_path)
    build.plan.verify_summary = verify_module.run_read_only_verify(
        build.plan,
        build.clips or loaded_clips,
        audio_16k,
        work,
        language=verify_language,
        model_size=verify_model_size,
        asr_backend=verify_asr_backend,
        hotwords=verify_hotwords,
        force_verify=force_verify,
        source_noise_floor_db=estimate_noise_floor_db(rms),
        source_hf_floor_db=estimate_hf_noise_floor_db(
            compute_hf_rms_db_10ms(audio_16k)
        ),
        model_factory=verify_model_factory,
    )
    return build


def _cut_segment_frame_for_sample(
    segment: CutSegment,
    sample: int,
) -> int:
    audio_span = (
        segment.audio_source_out_sample - segment.audio_source_in_sample
    )
    frame_span = segment.source_out_frame - segment.source_in_frame
    if audio_span <= 0 or frame_span <= 0:
        return segment.source_in_frame
    offset = int(
        round(
            (int(sample) - segment.audio_source_in_sample)
            * frame_span
            / audio_span
        )
    )
    return max(
        segment.source_in_frame,
        min(segment.source_out_frame, segment.source_in_frame + offset),
    )


def _cut_internal_silent_runs(
    segment: CutSegment,
    silent_mask: np.ndarray,
    *,
    max_silence_samples: int,
) -> list[tuple[int, int]]:
    start = int(segment.audio_source_in_sample)
    end = int(segment.audio_source_out_sample)
    if end <= start or silent_mask.size == 0:
        return []
    start_bin = max(0, start // _RMS_BIN_SAMPLES)
    end_bin = min(
        int(silent_mask.size),
        max(
            start_bin + 1,
            (end + _RMS_BIN_SAMPLES - 1) // _RMS_BIN_SAMPLES,
        ),
    )
    if start_bin >= end_bin:
        return []
    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for bin_index in range(start_bin, end_bin):
        if bool(silent_mask[bin_index]):
            if run_start is None:
                run_start = bin_index
            continue
        if run_start is not None:
            runs.append((run_start, bin_index))
            run_start = None
    if run_start is not None:
        runs.append((run_start, end_bin))
    edge_margin = int(
        round(CUT_DEAD_SILENCE_EDGE_MARGIN_MS * SAMPLE_RATE / 1000.0)
    )
    first_word = int(segment.first_word_start_sample)
    last_word = int(segment.last_word_end_sample)
    internal: list[tuple[int, int]] = []
    for first_bin, last_bin in runs:
        run_start = max(start, first_bin * _RMS_BIN_SAMPLES)
        run_end = min(end, last_bin * _RMS_BIN_SAMPLES)
        if run_end - run_start <= max_silence_samples:
            continue
        if run_start - start < edge_margin or end - run_end < edge_margin:
            continue
        if last_word > first_word:
            if (
                run_start <= first_word + edge_margin
                or run_end >= last_word - edge_margin
            ):
                continue
        internal.append((run_start, run_end))
    return internal


def _editorial_fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(
        char for char in normalized if not unicodedata.combining(char)
    )


def _editorial_tokens(text: str) -> list[str]:
    return [_editorial_fold(token) for token in _EDITORIAL_TOKEN_RE.findall(text)]


def _editorial_is_filler_token(token: str) -> bool:
    folded = _editorial_fold(token)
    if not folded:
        return True
    if folded in _EDITORIAL_FILLER_TOKENS:
        return True
    return len(folded) >= 2 and bool(_EDITORIAL_FILLER_RE.fullmatch(folded))


def _editorial_text_is_filler_only(text: str) -> bool:
    tokens = [token for token in _editorial_tokens(text) if token]
    return bool(tokens) and all(_editorial_is_filler_token(token) for token in tokens)


def _editorial_segment_annotations(
    clips: Sequence[AtomicClip],
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    content: list[tuple[int, int]] = []
    filler: list[tuple[int, int]] = []
    for clip in clips:
        if clip.words:
            for word in clip.words:
                tokens = [token for token in _editorial_tokens(word.text) if token]
                if not tokens:
                    continue
                span = (int(word.start_sample), int(word.end_sample))
                if all(_editorial_is_filler_token(token) for token in tokens):
                    filler.append(span)
                else:
                    content.append(span)
        elif clip.text.strip():
            tokens = [token for token in _editorial_tokens(clip.text) if token]
            if not tokens:
                continue
            span = (int(clip.start_sample), int(clip.end_sample))
            if all(_editorial_is_filler_token(token) for token in tokens):
                filler.append(span)
            else:
                content.append(span)
    return content, filler


def _postprocess_editorial_segments(
    segments: Sequence[CutSegment],
    *,
    media: MediaInfo,
    clips: Sequence[AtomicClip],
    blocked_ranges: Sequence[tuple[int, int]] = (),
) -> list[CutSegment]:
    """Remove filler-only/micro segments and bridge <=0.15 s source gaps."""
    if not segments:
        return []
    content_ranges, filler_ranges = _editorial_segment_annotations(clips)
    protected_ranges = [*blocked_ranges, *filler_ranges]
    fps_num = media.fps_num
    fps_den = media.fps_den
    fps = fps_num / max(1, fps_den)
    min_frames = max(1, int(math.ceil(_EDITORIAL_MIN_SEGMENT_SEC * fps - 1e-9)))
    gap_limit_samples = int(round(_EDITORIAL_MERGE_GAP_SEC * SAMPLE_RATE))
    ordered = sorted(
        segments,
        key=lambda item: (item.timeline_in_frame, item.source_in_frame),
    )

    def _overlaps(span: tuple[int, int], ranges: Sequence[tuple[int, int]]) -> bool:
        start, end = span
        return any(start < other_end and end > other_start for other_start, other_end in ranges)

    kept: list[CutSegment] = []
    for segment in ordered:
        source_span = (
            frame_to_sample(segment.source_in_frame, fps_num, fps_den),
            frame_to_sample(segment.source_out_frame, fps_num, fps_den),
        )
        has_content = _overlaps(source_span, content_ranges)
        has_filler = _overlaps(source_span, filler_ranges)
        if has_filler and not has_content:
            continue
        kept.append(segment.model_copy(deep=True))

    merged: list[CutSegment] = []
    for segment in kept:
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        source_gap_frames = segment.source_in_frame - previous.source_out_frame
        source_gap_samples = frame_to_sample(
            max(0, source_gap_frames),
            fps_num,
            fps_den,
        )
        gap_span = (
            frame_to_sample(previous.source_out_frame, fps_num, fps_den),
            frame_to_sample(segment.source_in_frame, fps_num, fps_den),
        )
        gap_blocked = gap_span[1] > gap_span[0] and _overlaps(
            gap_span, protected_ranges
        )
        if source_gap_samples > gap_limit_samples or gap_blocked:
            merged.append(segment)
            continue
        extends = segment.source_out_frame >= previous.source_out_frame
        merged[-1] = previous.model_copy(
            update={
                "source_out_frame": max(
                    previous.source_out_frame,
                    segment.source_out_frame,
                ),
                "audio_source_out_sample": max(
                    previous.audio_source_out_sample,
                    segment.audio_source_out_sample,
                ),
                "last_word_end_sample": max(
                    previous.last_word_end_sample,
                    segment.last_word_end_sample,
                ),
                "fade_out_samples": (
                    segment.fade_out_samples
                    if extends
                    else previous.fade_out_samples
                ),
            }
        )
    filtered = [
        segment
        for segment in merged
        if segment.source_out_frame - segment.source_in_frame >= min_frames
    ]
    if not filtered:
        return []
    normalized = _normalize_cut_segments(
        filtered,
        fps_num=fps_num,
        fps_den=fps_den,
        preserve_audio_source=True,
    )
    # Drop any segment that became shorter after frame normalization.
    final = [
        segment
        for segment in normalized
        if segment.source_out_frame - segment.source_in_frame >= min_frames
    ]
    if not final:
        return []
    return _normalize_cut_segments(
        final,
        fps_num=fps_num,
        fps_den=fps_den,
        preserve_audio_source=True,
    )


def _normalize_cut_segments(
    segments: Sequence[CutSegment],
    *,
    fps_num: int,
    fps_den: int,
    preserve_audio_source: bool = False,
) -> list[CutSegment]:
    normalized: list[CutSegment] = []
    cursor_frame = 0
    previous_audio_out: int | None = None
    for segment in segments:
        duration_frames = max(
            1, segment.source_out_frame - segment.source_in_frame
        )
        timeline_in = cursor_frame
        timeline_out = timeline_in + duration_frames
        cursor_frame = timeline_out
        if preserve_audio_source:
            duration_audio = max(
                1,
                int(segment.audio_source_out_sample)
                - int(segment.audio_source_in_sample),
            )
            video_shift = frame_to_sample(
                timeline_in, fps_num, fps_den
            ) - frame_to_sample(
                segment.source_in_frame, fps_num, fps_den
            )
            audio_timeline_in = (
                0 if previous_audio_out is None else previous_audio_out
            )
            audio_source_in = max(0, audio_timeline_in - video_shift)
            audio_source_out = audio_source_in + duration_audio
            audio_timeline_out = audio_timeline_in + duration_audio
            previous_audio_out = audio_timeline_out
        else:
            audio_source_in = frame_to_sample(
                segment.source_in_frame, fps_num, fps_den
            )
            audio_source_out = frame_to_sample(
                segment.source_out_frame, fps_num, fps_den
            )
            if audio_source_out <= audio_source_in:
                audio_source_out = audio_source_in + 1
            audio_timeline_in = frame_to_sample(
                timeline_in, fps_num, fps_den
            )
            audio_timeline_out = frame_to_sample(
                timeline_out, fps_num, fps_den
            )
        if audio_timeline_out <= audio_timeline_in:
            audio_timeline_out = audio_timeline_in + 1
        duration_audio = audio_source_out - audio_source_in
        first_word = max(
            audio_source_in,
            min(segment.first_word_start_sample, audio_source_out),
        )
        last_word = max(
            first_word,
            min(segment.last_word_end_sample, audio_source_out),
        )
        fade_in = min(
            segment.fade_in_samples, max(0, duration_audio - 1)
        )
        fade_out = min(
            segment.fade_out_samples, max(0, duration_audio - 1 - fade_in)
        )
        normalized.append(
            segment.model_copy(
                update={
                    "source_in_frame": segment.source_in_frame,
                    "source_out_frame": segment.source_out_frame,
                    "timeline_in_frame": timeline_in,
                    "timeline_out_frame": timeline_out,
                    "audio_source_in_sample": audio_source_in,
                    "audio_source_out_sample": audio_source_out,
                    "audio_timeline_in_sample": audio_timeline_in,
                    "audio_timeline_out_sample": audio_timeline_out,
                    "fade_in_samples": fade_in,
                    "fade_out_samples": fade_out,
                    "first_word_start_sample": max(0, first_word),
                    "last_word_end_sample": max(first_word, last_word),
                }
            )
        )
    return normalized


def _split_internal_dead_silences_cut(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    max_silence_sec: float = CUT_DEAD_SILENCE_MAX_SEC,
    *,
    media: MediaInfo | None = None,
) -> list[CutSegment]:
    """Split kept vf-cut segments around long internal dead silence."""
    if not segments:
        return []
    if media is not None:
        fps_num = int(media.fps_num)
        fps_den = int(media.fps_den)
    else:
        fps_num, fps_den = 30, 1
        for candidate in ((30, 1), (60, 1), (24, 1), (25, 1), (50, 1)):
            if all(
                segment.audio_source_in_sample
                == frame_to_sample(segment.source_in_frame, *candidate)
                and segment.audio_source_out_sample
                == frame_to_sample(segment.source_out_frame, *candidate)
                for segment in segments
            ):
                fps_num, fps_den = candidate
                break
    values = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    if values.size == 0:
        return list(segments)
    noise_floor_db = estimate_noise_floor_db(values)
    threshold = float(noise_floor_db) + CUT_DEAD_SILENCE_MARGIN_DB
    silent_mask = np.isfinite(values) & (values <= threshold)
    if not bool(np.any(silent_mask)):
        return list(segments)
    max_silence_samples = int(
        round(max(0.0, float(max_silence_sec)) * SAMPLE_RATE)
    )
    edge_margin = int(
        round(CUT_DEAD_SILENCE_EDGE_MARGIN_MS * SAMPLE_RATE / 1000.0)
    )
    fade_samples = int(
        round(CUT_DEAD_SILENCE_FADE_MS * SAMPLE_RATE / 1000.0)
    )
    ordered = sorted(
        segments,
        key=lambda item: (item.timeline_in_frame, item.source_in_frame),
    )
    pieces: list[CutSegment] = []
    changed = False
    for segment in ordered:
        hard_like = (
            segment.audio_source_in_sample
            == frame_to_sample(segment.source_in_frame, fps_num, fps_den)
            and segment.audio_source_out_sample
            == frame_to_sample(segment.source_out_frame, fps_num, fps_den)
        )
        if media is not None and not hard_like:
            # Keep J/L-offset joins untouched to preserve exact lip-sync.
            pieces.append(segment)
            continue
        runs = _cut_internal_silent_runs(
            segment,
            silent_mask,
            max_silence_samples=max_silence_samples,
        )
        if not runs:
            pieces.append(segment)
            continue
        ranges: list[tuple[int, int, int, int]] = [
            (
                segment.audio_source_in_sample,
                segment.audio_source_out_sample,
                segment.first_word_start_sample,
                segment.last_word_end_sample,
            )
        ]
        for run_start, run_end in runs:
            cut_start = min(run_end, run_start + edge_margin)
            cut_end = max(cut_start + 1, run_end - edge_margin)
            updated: list[tuple[int, int, int, int]] = []
            for start, end, first_word, last_word in ranges:
                if cut_start <= start or cut_end >= end:
                    updated.append((start, end, first_word, last_word))
                    continue
                left_last = max(first_word, min(last_word, cut_start))
                right_first = max(first_word, min(last_word, cut_end))
                if cut_start - start > 0:
                    updated.append((start, cut_start, first_word, left_last))
                if end - cut_end > 0:
                    updated.append((cut_end, end, right_first, last_word))
            ranges = updated
        if len(ranges) <= 1:
            pieces.append(segment)
            continue
        changed = True
        for index, (start, end, first_word, last_word) in enumerate(ranges):
            source_in = (
                segment.source_in_frame
                if index == 0
                else _cut_segment_frame_for_sample(segment, start)
            )
            source_out = (
                segment.source_out_frame
                if index == len(ranges) - 1
                else _cut_segment_frame_for_sample(segment, end)
            )
            source_in = max(
                segment.source_in_frame,
                min(source_in, segment.source_out_frame - 1),
            )
            source_out = min(
                segment.source_out_frame,
                max(source_out, source_in + 1),
            )
            if index != 0 and source_in <= pieces[-1].source_out_frame:
                source_in = min(
                    segment.source_out_frame - 1,
                    pieces[-1].source_out_frame + 1,
                )
            if source_out <= source_in:
                continue
            audio_in = frame_to_sample(source_in, fps_num, fps_den)
            audio_out = frame_to_sample(source_out, fps_num, fps_den)
            duration_audio = max(1, audio_out - audio_in)
            fade_in = (
                segment.fade_in_samples
                if index == 0
                else min(
                    max(segment.fade_in_samples, fade_samples),
                    max(0, duration_audio - 1),
                )
            )
            fade_out = (
                segment.fade_out_samples
                if index == len(ranges) - 1
                else min(
                    max(segment.fade_out_samples, fade_samples),
                    max(0, duration_audio - 1 - fade_in),
                )
            )
            pieces.append(
                segment.model_copy(
                    update={
                        "source_in_frame": source_in,
                        "source_out_frame": source_out,
                        "timeline_in_frame": 0,
                        "timeline_out_frame": max(1, source_out - source_in),
                        "audio_source_in_sample": audio_in,
                        "audio_source_out_sample": audio_out,
                        "audio_timeline_in_sample": 0,
                        "audio_timeline_out_sample": duration_audio,
                        "fade_in_samples": max(0, fade_in),
                        "fade_out_samples": max(0, fade_out),
                        "first_word_start_sample": max(0, first_word),
                        "last_word_end_sample": max(first_word, last_word),
                        "applied_join_in": (
                            segment.applied_join_in
                            if index == 0
                            else "hard"
                        ),
                    }
                )
            )
    if not changed:
        return list(ordered)
    return _normalize_cut_segments(
        pieces,
        fps_num=fps_num,
        fps_den=fps_den,
    )


def _cut_segment_edge_silence_samples(
    segment: CutSegment,
    silent_mask: np.ndarray,
    *,
    leading: bool,
) -> int:
    start = int(segment.audio_source_in_sample)
    end = int(segment.audio_source_out_sample)
    if end <= start or silent_mask.size == 0:
        return 0
    bin_samples = _RMS_BIN_SAMPLES
    start_bin = max(0, start // bin_samples)
    end_bin = min(
        int(silent_mask.size),
        max(start_bin + 1, (end + bin_samples - 1) // bin_samples),
    )
    if start_bin >= end_bin:
        return 0
    if leading:
        first_active: int | None = None
        for bin_index in range(start_bin, end_bin):
            if not bool(silent_mask[bin_index]):
                first_active = bin_index
                break
        if first_active is None:
            silent_end = end
        else:
            silent_end = max(start, first_active * bin_samples)
        word_start = int(segment.first_word_start_sample)
        return max(0, min(silent_end, word_start) - start)
    last_active: int | None = None
    for bin_index in range(end_bin - 1, start_bin - 1, -1):
        if not bool(silent_mask[bin_index]):
            last_active = bin_index
            break
    if last_active is None:
        silent_start = start
    else:
        silent_start = min(end, (last_active + 1) * bin_samples)
    word_end = int(segment.last_word_end_sample)
    return max(0, end - max(silent_start, word_end))


def _trim_cut_segment_boundary_audio(
    segment: CutSegment,
    *,
    lead_trim: int,
    trail_trim: int,
    fps_num: int = 30,
    fps_den: int = 1,
) -> CutSegment | None:
    start = int(segment.audio_source_in_sample)
    end = int(segment.audio_source_out_sample)
    source_in = int(segment.source_in_frame)
    source_out = int(segment.source_out_frame)
    frame_span = source_out - source_in
    audio_span = end - start
    if frame_span <= 0 or audio_span <= 0:
        return None
    if lead_trim > 0:
        target = min(end, start + max(0, lead_trim))
        offset = math.ceil(
            (target - start) * frame_span / audio_span - 1e-12
        )
        source_in = max(source_in, min(source_in + offset, source_out - 1))
    if trail_trim > 0:
        target = max(start, end - max(0, trail_trim))
        offset = math.floor(
            (target - start) * frame_span / audio_span + 1e-12
        )
        source_out = min(
            source_out,
            max(source_in + 1, int(segment.source_in_frame) + offset),
        )
    if source_out <= source_in:
        return None
    aligned_start = frame_to_sample(source_in, fps_num, fps_den)
    aligned_end = frame_to_sample(source_out, fps_num, fps_den)
    if aligned_end <= aligned_start:
        return None
    duration_audio = aligned_end - aligned_start
    first_word = max(
        aligned_start,
        min(int(segment.first_word_start_sample), aligned_end),
    )
    last_word = max(
        first_word,
        min(int(segment.last_word_end_sample), aligned_end),
    )
    return segment.model_copy(
        update={
            "source_in_frame": source_in,
            "source_out_frame": source_out,
            "audio_source_in_sample": aligned_start,
            "audio_source_out_sample": aligned_end,
            "audio_timeline_in_sample": 0,
            "audio_timeline_out_sample": duration_audio,
            "fade_in_samples": min(
                segment.fade_in_samples,
                max(0, duration_audio - 1),
            ),
            "fade_out_samples": min(
                segment.fade_out_samples,
                max(0, duration_audio - 1),
            ),
            "first_word_start_sample": first_word,
            "last_word_end_sample": last_word,
        }
    )


def _trim_boundary_concatenated_silences_cut(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    max_combined_ms: int = CUT_BOUNDARY_SILENCE_MAX_COMBINED_MS,
    *,
    media: MediaInfo | None = None,
) -> list[CutSegment]:
    """Trim excessive silence formed by adjacent segment edges."""
    if len(segments) < 2:
        return list(segments)
    values = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    if values.size == 0:
        return list(segments)
    noise_floor_db = estimate_noise_floor_db(values)
    if not np.isfinite(noise_floor_db):
        return list(segments)
    threshold = float(noise_floor_db) + CUT_DEAD_SILENCE_MARGIN_DB
    silent_mask = np.isfinite(values) & (values <= threshold)
    if not bool(np.any(silent_mask)):
        return list(segments)
    if media is not None:
        fps_num = int(media.fps_num)
        fps_den = int(media.fps_den)
    else:
        fps_num, fps_den = 30, 1
        for candidate in ((30, 1), (60, 1), (24, 1), (25, 1), (50, 1)):
            if all(
                segment.audio_source_in_sample
                == frame_to_sample(segment.source_in_frame, *candidate)
                and segment.audio_source_out_sample
                == frame_to_sample(segment.source_out_frame, *candidate)
                for segment in segments
            ):
                fps_num, fps_den = candidate
                break
    ordered = sorted(
        segments,
        key=lambda item: (item.timeline_in_frame, item.source_in_frame),
    )
    working = list(ordered)
    max_combined = max(
        0,
        int(round(max_combined_ms * SAMPLE_RATE / 1000.0)),
    )
    min_keep = max(
        0,
        int(round(CUT_BOUNDARY_SILENCE_MIN_BREATH_MS * SAMPLE_RATE / 1000.0)),
    )
    changed = False

    def _hard_like_segment(segment: CutSegment) -> bool:
        return (
            int(segment.audio_source_in_sample)
            == frame_to_sample(
                int(segment.source_in_frame), fps_num, fps_den
            )
            and int(segment.audio_source_out_sample)
            == frame_to_sample(
                int(segment.source_out_frame), fps_num, fps_den
            )
        )

    for index in range(len(working) - 1):
        left = working[index]
        right = working[index + 1]
        if not (_hard_like_segment(left) and _hard_like_segment(right)):
            # Preserve J/L-offset joins (audio/video shift parity).
            continue
        trailing = _cut_segment_edge_silence_samples(
            left,
            silent_mask,
            leading=False,
        )
        leading = _cut_segment_edge_silence_samples(
            right,
            silent_mask,
            leading=True,
        )
        combined = trailing + leading
        if combined <= max_combined:
            continue
        excess = combined - max_combined
        max_left = max(0, trailing - min_keep)
        max_right = max(0, leading - min_keep)
        trim_left = min(max_left, excess // 2)
        trim_right = min(max_right, excess - trim_left)
        remaining = excess - trim_left - trim_right
        if remaining > 0:
            extra = min(remaining, max_left - trim_left)
            trim_left += extra
            remaining -= extra
        if remaining > 0:
            extra = min(remaining, max_right - trim_right)
            trim_right += extra
        if trim_left <= 0 and trim_right <= 0:
            continue
        updated_left = _trim_cut_segment_boundary_audio(
            left,
            lead_trim=0,
            trail_trim=trim_left,
            fps_num=fps_num,
            fps_den=fps_den,
        )
        updated_right = _trim_cut_segment_boundary_audio(
            right,
            lead_trim=trim_right,
            trail_trim=0,
            fps_num=fps_num,
            fps_den=fps_den,
        )
        if updated_left is None or updated_right is None:
            continue
        working[index] = updated_left
        working[index + 1] = updated_right
        changed = True
    if not changed:
        return list(ordered)
    return _normalize_cut_segments(
        working,
        fps_num=fps_num,
        fps_den=fps_den,
        preserve_audio_source=True,
    )


def _silent_non_speech_clip_ids(
    clips: Sequence[AtomicClip],
    rms_db_10ms: np.ndarray | None,
) -> set[int]:
    if rms_db_10ms is None:
        return set()
    values = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    if values.size == 0:
        return set()
    noise_floor = estimate_noise_floor_db(values)
    adaptive = max(-55.0, min(-35.0, float(noise_floor) + 6.0))
    threshold = max(-42.0, adaptive)
    max_silence_samples = int(
        round(DEFAULT_MAX_SILENCE_MS * SAMPLE_RATE / 1000.0)
    )
    bin_samples = SAMPLE_RATE // 100
    silent_ids: set[int] = set()
    for clip in clips:
        if clip.kind != "non_speech_audio":
            continue
        if clip.end_sample - clip.start_sample <= max_silence_samples:
            continue
        start_bin = max(0, int(clip.start_sample) // bin_samples)
        end_bin = min(
            int(values.size),
            max(
                start_bin + 1,
                (int(clip.end_sample) + bin_samples - 1) // bin_samples,
            ),
        )
        if start_bin >= end_bin:
            continue
        window = values[start_bin:end_bin]
        if (
            window.size > 0
            and bool(np.all(np.isfinite(window)))
            and bool(np.all(window <= threshold))
        ):
            silent_ids.add(clip.clip_id)
    return silent_ids


def _apply_shared_silence_guard_cut(
    segments: Sequence[CutSegment],
    rms_db_10ms: np.ndarray,
    media: MediaInfo,
    working_clips: Sequence[AtomicClip],
) -> list[CutSegment]:
    if not segments or not np.asarray(rms_db_10ms).size:
        return list(segments)
    if any(segment.applied_join_in != "hard" for segment in segments):
        return list(segments)
    word_timings = [
        word
        for clip in working_clips
        if clip.kind == "speech"
        for word in clip.words
    ]
    non_speech_ranges = [
        (clip.start_sample, clip.end_sample)
        for clip in working_clips
        if clip.kind == "non_speech_audio"
    ]
    proxies: list[dict[str, Any]] = []
    for index, segment in enumerate(segments):
        start = int(segment.audio_source_in_sample)
        end = int(segment.audio_source_out_sample)
        has_speech_word = any(
            word.start_sample < end and word.end_sample > start
            for word in word_timings
        )
        is_non_speech = bool(
            not has_speech_word
            and any(
                start < range_end and end > range_start
                for range_start, range_end in non_speech_ranges
            )
        )
        proxy: dict[str, Any] = {
            "clip_id": segment.clip_id,
            "kind": "non_speech_audio" if is_non_speech else "speech",
            "start_sample": start,
            "end_sample": end,
            "_segment": segment,
            "_orig_index": index,
        }
        if not is_non_speech:
            proxy["first_word_start_sample"] = segment.first_word_start_sample
            proxy["last_word_end_sample"] = segment.last_word_end_sample
        proxies.append(proxy)
    pieces = split_internal_silences(
        proxies,
        rms_db_10ms,
        word_timings,
        max_silence_ms=DEFAULT_MAX_SILENCE_MS,
        word_pad_ms=DEFAULT_WORD_PAD_MS,
    )
    if not pieces:
        return list(segments)
    min_cut_fade = int(round(15 * SAMPLE_RATE / 1000.0))
    mapped: list[CutSegment] = []
    for piece in pieces:
        original = piece.get("_segment")
        if not isinstance(original, CutSegment):
            continue
        orig_start = int(original.audio_source_in_sample)
        orig_end = int(original.audio_source_out_sample)
        start = max(orig_start, min(int(piece.get("start_sample", orig_start)), orig_end - 1))
        end = max(start + 1, min(int(piece.get("end_sample", orig_end)), orig_end))
        if start == orig_start and end == orig_end:
            mapped.append(original)
            continue
        source_in = original.source_in_frame
        source_out = original.source_out_frame
        if start > orig_start:
            source_in = max(
                original.source_in_frame,
                min(
                    _floor_frame(start, media.fps_num, media.fps_den),
                    original.source_out_frame - 1,
                ),
            )
        if end < orig_end:
            source_out = min(
                original.source_out_frame,
                max(
                    _ceil_frame(end, media.fps_num, media.fps_den),
                    source_in + 1,
                ),
            )
        if source_out <= source_in:
            continue
        audio_in = frame_to_sample(source_in, media.fps_num, media.fps_den)
        audio_out = frame_to_sample(source_out, media.fps_num, media.fps_den)
        duration_audio = max(1, audio_out - audio_in)
        first_word = max(
            audio_in,
            min(int(original.first_word_start_sample), audio_out),
        )
        last_word = max(
            first_word,
            min(int(original.last_word_end_sample), audio_out),
        )
        fade_in = original.fade_in_samples
        fade_out = original.fade_out_samples
        if start > orig_start:
            fade_in = max(fade_in, min_cut_fade)
        if end < orig_end:
            fade_out = max(fade_out, min_cut_fade)
        fade_in = min(fade_in, max(0, duration_audio - 1))
        fade_out = min(fade_out, max(0, duration_audio - 1 - fade_in))
        mapped.append(
            original.model_copy(
                update={
                    "source_in_frame": source_in,
                    "source_out_frame": source_out,
                    "timeline_in_frame": 0,
                    "timeline_out_frame": max(1, source_out - source_in),
                    "audio_source_in_sample": audio_in,
                    "audio_source_out_sample": audio_out,
                    "audio_timeline_in_sample": 0,
                    "audio_timeline_out_sample": duration_audio,
                    "fade_in_samples": max(0, fade_in),
                    "fade_out_samples": max(0, fade_out),
                    "first_word_start_sample": max(0, first_word),
                    "last_word_end_sample": max(first_word, last_word),
                    "applied_join_in": "hard",
                }
            )
        )
    if not mapped:
        return list(segments)
    return _normalize_cut_segments(
        mapped,
        fps_num=media.fps_num,
        fps_den=media.fps_den,
    )


def _build_clip_plan(
    *,
    media: MediaInfo,
    clips: Sequence[AtomicClip],
    rms_db_10ms: np.ndarray | None,
    discard_clip_ids: Sequence[int] = (),
    confirm_keep_clip_ids: Sequence[int] = (),
    add_discard_clip_ids: Sequence[int] = (),
    remove_discard_clip_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int] = (),
    confirm_drop_clip_ids: Sequence[int] = (),
    confirm_verify_clip_ids: Sequence[int] = (),
    discard_ranges: Sequence[DiscardRange] = (),
    aggressiveness: Aggressiveness = "balanced",
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    handle_check: bool = True,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    crossfade_ms: int | None = None,
    auto_drop_hallucinations: bool = True,
    auto_drop_retakes: bool = False,
    trim_clips: Sequence[ClipTrim] = (),
    hf_rms_db_10ms: np.ndarray | None = None,
    aligned_clip_ids: Sequence[int] = (),
) -> PlanBuild:
    if not clips:
        raise PlannerError("clips is empty")
    if cut_mode not in {"hard", "j_cut", "l_cut"}:
        raise PlannerError(f"unknown cut_mode: {cut_mode!r}")
    if not 0 <= cut_offset_ms <= 500:
        raise PlannerError("cut_offset_ms must be in 0..500")
    if rms_db_10ms is not None and np.asarray(rms_db_10ms).size:
        media_samples = frame_to_sample(
            media.total_frames, media.fps_num, media.fps_den
        )
        clamped_clips: list[AtomicClip] = []
        for clip in clips:
            if clip.words:
                clamped_words = clamp_stretched_word_bounds(
                    clip.words,
                    rms_db_10ms,
                    media_samples=media_samples,
                )
                if clamped_words != list(clip.words):
                    clip = clip.model_copy(
                        update={"words": clamped_words}
                    )
            clamped_clips.append(clip)
        clips = clamped_clips
    profile = resolve_profile(
        aggressiveness,
        max_pause_ms=max_pause_ms,
        min_silence_ms=min_silence_ms,
        pad_before_ms=pad_before_ms,
        pad_after_ms=pad_after_ms,
        crossfade_ms=crossfade_ms,
    )
    (
        dropped,
        confirmed,
        auto_hallucinations,
        auto_retakes,
        auto_retake_ids,
        guard_flags,
    ) = _clip_ids(
        clips,
        discard_clip_ids,
        confirm_keep_clip_ids,
        auto_drop_hallucinations=auto_drop_hallucinations,
        auto_drop_retakes=auto_drop_retakes,
        add_discard_clip_ids=add_discard_clip_ids,
        remove_discard_clip_ids=remove_discard_clip_ids,
        add_confirm_keep_clip_ids=add_confirm_keep_clip_ids,
    )
    silent_non_speech_ids = _silent_non_speech_clip_ids(
        clips,
        rms_db_10ms,
    )
    if silent_non_speech_ids:
        dropped.update(silent_non_speech_ids - confirmed)
    kept_ids = {
        clip.clip_id for clip in clips if clip.clip_id not in dropped
    }
    if not kept_ids:
        raise PlannerError("no kept clips after discards")
    confirm_drop_ids = {
        clip_id for clip_id in confirm_drop_clip_ids if clip_id in dropped
    }
    known_ids = {clip.clip_id for clip in clips}
    confirm_verify_ids = sorted(
        {
            clip_id
            for clip_id in confirm_verify_clip_ids
            if clip_id in known_ids
        }
    )
    manual_drop_ids = {
        clip_id
        for clip_id in dropped
        if clip_id in set(discard_clip_ids) | set(add_discard_clip_ids)
    }

    (
        working_clips,
        applied_trims,
        reverted_trims,
        excised_ranges,
        used_excision,
    ) = _apply_clip_trims_ex(
        clips,
        trim_clips,
        rms_db_10ms=rms_db_10ms,
        hf_rms_db_10ms=hf_rms_db_10ms,
        allowed_ids=kept_ids,
        aligned_clip_ids=set(aligned_clip_ids),
    )
    working_by_id = {
        clip.clip_id: clip for clip in working_clips
    }
    forced_cut_samples: set[int] = set()
    for trim in applied_trims:
        clip = working_by_id.get(trim.clip_id)
        if clip is None:
            continue
        if trim.excise_ranges:
            forced_cut_samples.update(
                {clip.start_sample, clip.end_sample}
            )
            continue
        if not trim.force:
            continue
        if trim.trim_start_at_word_index is not None:
            forced_cut_samples.add(clip.start_sample)
        if trim.trim_end_before_word_index is not None:
            forced_cut_samples.add(clip.end_sample)
    for item in excised_ranges:
        start, end = item.to_samples()
        forced_cut_samples.update({start, end})
    snapped_discard_ranges, verify_forced = (
        _snap_verify_discard_ranges(discard_ranges, rms_db_10ms)
    )
    forced_cut_samples.update(verify_forced)

    groups = _clip_groups(
        working_clips,
        dropped,
        min_silence_ms=profile.min_silence_ms,
    )
    media_samples = frame_to_sample(
        media.total_frames, media.fps_num, media.fps_den
    )
    intervals = _clip_padded_intervals(
        groups,
        media_samples=media_samples,
        pad_before_ms=profile.pad_before_ms,
        pad_after_ms=profile.pad_after_ms,
        max_pause_ms=profile.max_pause_ms,
        all_clips_ordered=working_clips,
        dropped_ids=dropped,
    )
    intervals = _subtract_clip_ranges(
        intervals,
        [*snapped_discard_ranges, *excised_ranges],
    )
    if not intervals:
        raise PlannerError("no kept clips after discards")

    min_frames = _min_segment_frames(media)
    frame_spans: list[_FrameSpan] = []
    for start, end, members in intervals:
        src_in = _clip(
            _floor_frame(start, media.fps_num, media.fps_den),
            0,
            media.total_frames,
        )
        src_out = _clip(
            _ceil_frame(end, media.fps_num, media.fps_den),
            0,
            media.total_frames,
        )
        if src_out - src_in >= min_frames:
            src_in_sample = frame_to_sample(
                src_in, media.fps_num, media.fps_den
            )
            src_out_sample = frame_to_sample(
                src_out, media.fps_num, media.fps_den
            )
            first_content = (
                members[0].words[0].start_sample
                if members and members[0].words
                else members[0].start_sample
                if members
                else src_in_sample
            )
            last_content = (
                members[-1].words[-1].end_sample
                if members and members[-1].words
                else members[-1].end_sample
                if members
                else src_out_sample
            )
            first_content = max(
                src_in_sample,
                min(first_content, src_out_sample),
            )
            last_content = max(
                first_content,
                min(last_content, src_out_sample),
            )
            frame_spans.append(
                _FrameSpan(
                    src_in,
                    src_out,
                    [],
                    first_content,
                    last_content,
                )
            )
    if not frame_spans:
        raise PlannerError("no video frames remain after planning")

    drafts, total_timeline_samples = _initial_drafts(frame_spans, media)
    decisions, applied, skipped, clamped = _apply_offsets(
        drafts,
        media,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        crossfade_ms=profile.crossfade_ms,
    )
    base_crossfade_ms = profile.crossfade_ms
    forced_fade_ms = max(base_crossfade_ms, FORCED_EDGE_FADE_MS)
    forced_window = int(round(0.040 * SAMPLE_RATE))
    segments: list[CutSegment] = []
    for draft in drafts:
        duration = draft.audio_tl_out - draft.audio_tl_in
        fade_in_ms = base_crossfade_ms
        fade_out_ms = base_crossfade_ms
        if any(
            abs(draft.audio_src_in - sample) <= forced_window
            for sample in forced_cut_samples
        ):
            fade_in_ms = forced_fade_ms
        if any(
            abs(draft.audio_src_out - sample) <= forced_window
            for sample in forced_cut_samples
        ):
            fade_out_ms = forced_fade_ms
        fade_in = min(
            fade_in_ms * SAMPLE_RATE // 1000,
            max(0, duration // 2),
        )
        fade_out = min(
            fade_out_ms * SAMPLE_RATE // 1000,
            max(0, duration // 2),
        )
        segments.append(
            CutSegment(
                clip_id=draft.clip_id,
                source_in_frame=draft.src_in_frame,
                source_out_frame=draft.src_out_frame,
                timeline_in_frame=draft.tl_in_frame,
                timeline_out_frame=draft.tl_out_frame,
                audio_source_in_sample=draft.audio_src_in,
                audio_source_out_sample=draft.audio_src_out,
                audio_timeline_in_sample=draft.audio_tl_in,
                audio_timeline_out_sample=draft.audio_tl_out,
                fade_in_samples=fade_in,
                fade_out_samples=fade_out,
                first_word_start_sample=draft.first_word,
                last_word_end_sample=draft.last_word,
                applied_join_in=draft.applied_join_in,
            )
        )
    if rms_db_10ms is not None and np.asarray(rms_db_10ms).size:
        split_segments = _split_internal_dead_silences_cut(
            segments,
            rms_db_10ms,
            media=media,
        )
        boundary_segments = _trim_boundary_concatenated_silences_cut(
            split_segments,
            rms_db_10ms,
            media=media,
        )
        guarded_segments = _apply_shared_silence_guard_cut(
            boundary_segments,
            rms_db_10ms,
            media,
            working_clips,
        )
        if (
            len(guarded_segments) != len(segments)
            or guarded_segments != segments
        ):
            segments = guarded_segments
            total_timeline_samples = frame_to_sample(
                segments[-1].timeline_out_frame,
                media.fps_num,
                media.fps_den,
            )

    editorial_blocked_ranges = [
        (int(clip.start_sample), int(clip.end_sample))
        for clip in working_clips
        if clip.clip_id in dropped
    ]
    editorial_blocked_ranges.extend(
        item.to_samples() for item in snapped_discard_ranges
    )
    editorial_blocked_ranges.extend(
        item.to_samples() for item in excised_ranges
    )
    segments = _postprocess_editorial_segments(
        segments,
        media=media,
        clips=working_clips,
        blocked_ranges=editorial_blocked_ranges,
    )
    if not segments:
        raise PlannerError("no_video_frames_remain_after_editorial_postprocess")
    total_timeline_samples = frame_to_sample(
        segments[-1].timeline_out_frame,
        media.fps_num,
        media.fps_den,
    )
    hard_cuts = [
        _HardCut(clip.start_sample, clip.end_sample, "discard")
        for clip in working_clips
        if clip.clip_id in dropped
    ]
    hard_cuts.extend(
        _HardCut(item.to_samples()[0], item.to_samples()[1], "range")
        for item in discard_ranges
    )
    removed_segments = _removed_segments_for_spans(
        media,
        (
            (segment.source_in_frame, segment.source_out_frame)
            for segment in segments
        ),
        hard_cuts,
    )
    long_silent_gaps = _long_silent_gaps(
        removed_segments,
        segments,
        media,
    )
    residuals, warnings = _clip_gate(
        working_clips,
        kept_ids,
        confirmed,
        rms_db_10ms=rms_db_10ms,
        original_clips_by_id={
            clip.clip_id: clip for clip in clips
        },
    )
    review_flags = [
        flag.model_copy(
            update={"note": _LEGACY_REVIEW_NOTE_REPLACEMENTS.get(flag.note, flag.note)}
        )
        for flag in _clip_review_flags(working_clips, kept_ids)
    ]
    review_flags.extend(warnings)
    review_flags.extend(
        _review_flag_from_dict(note) for note in guard_flags
    )
    destructive_drop_warnings = _destructive_drop_warnings(
        working_clips,
        manual_drop_ids,
        kept_ids,
        confirm_drop_ids,
        applied_trims=applied_trims,
        source_clips=clips,
        discard_ranges=discard_ranges,
    )
    broken_continuity_warnings = _broken_continuity_warnings(
        working_clips,
        dropped,
    )
    protected_edges = sum(
        int(clip.protected_left) + int(clip.protected_right)
        for clip in working_clips
        if clip.clip_id in kept_ids
    )
    offset_status = (
        "ignored_in_hard_mode"
        if cut_mode == "hard"
        else "zero_offset"
        if cut_offset_ms == 0
        else "applied"
    )
    plan = CutPlan(
        version="4.0",
        source_path=media.path,
        media=media,
        aggressiveness=aggressiveness,
        profile=profile,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        segments=segments,
        removed_segments=removed_segments,
        total_timeline_samples=total_timeline_samples,
        edited_duration_sec=total_timeline_samples / SAMPLE_RATE,
        stats=CutStats(
            segment_count=len(segments),
            removed_count=len(removed_segments),
            applied_offsets_count=applied,
            skipped_offsets_count=skipped,
            clamped_offsets_count=clamped,
            rms_protected_edges=protected_edges,
            auto_dropped_hallucinations=auto_hallucinations,
            auto_dropped_retakes=auto_retakes,
        ),
        repetition_gate_passed=not residuals,
        residual_repetitions=residuals,
        aligned_clip_ids=sorted(set(aligned_clip_ids)),
        dropped_clip_ids=sorted(dropped),
        confirmed_keep_clip_ids=sorted(confirmed),
        confirm_drop_clip_ids=sorted(confirm_drop_ids),
        confirm_verify_clip_ids=confirm_verify_ids,
        destructive_drop_warnings=destructive_drop_warnings,
        broken_continuity_warnings=broken_continuity_warnings,
        review_flags=review_flags,
        applied_trims=applied_trims,
        reverted_trims=reverted_trims,
        long_silent_gaps=long_silent_gaps,
        offset_status=offset_status,
    )
    risky_cuts = audit_risky_cuts(
        plan,
        rms_db_10ms,
        clips=working_clips,
    )
    if risky_cuts:
        plan = plan.model_copy(update={"risky_cuts": risky_cuts})
    return PlanBuild(
        plan=plan,
        decisions=decisions,
        clips=working_clips,
        auto_retake_ids=sorted(auto_retake_ids),
    )
