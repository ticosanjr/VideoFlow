"""Acoustic trim helpers and shared planner text/restart utilities."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Literal

import numpy as np

from . import asr
from .acoustic import (
    estimate_hf_noise_floor_db,
    estimate_noise_floor_db,
    find_valley_midpoint,
)
from .asr import (
    _CONTRAST_NEGATORS,
    _RHETORICAL_INTENSIFIERS,
    _restart_token_matches,
)
from .asr import (
    _STOPWORDS as _ASR_STOPWORDS,
)
from .models import (
    SAMPLE_RATE,
    AtomicClip,
    ClipTrim,
    DiscardRange,
)

# Preserve the planner's v4.2 stopword behavior: "gente"/"acho" are
# content words for editorial gates even though ASR treats them as fillers.
_STOPWORDS = frozenset(_ASR_STOPWORDS - {"acho", "gente"})

TAIL_ACTIVE_RMS_MARGIN_DB = 6.0


TAIL_ACTIVE_HF_MARGIN_DB = 9.0


TAIL_MAX_EXPAND_MS = 80


TAIL_BREATH_MS = 35


TAIL_NEXT_WORD_GUARD_MS = 15


START_ATTACK_CUSHION_MS = 15


FORCED_EDGE_FADE_MS = 6


PEAK_PRE_GUARD_MS = 30


PEAK_POST_GUARD_MS = 20


PEAK_MAX_SHIFT_MS = 90


VERIFY_DISCARD_SNAP_MS = 40






class PlannerError(RuntimeError):
    """Raised when a cut plan cannot be built from the available inputs."""


def _normalize_tokens(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(
        character for character in folded if not unicodedata.combining(character)
    )
    return re.findall(r"[^\W_]+", folded)


def _merge_clip_trim(existing: ClipTrim, incoming: ClipTrim) -> ClipTrim:
    """Merge ``incoming`` into ``existing`` field by field (additive)."""
    if incoming.trim_start_at_word_index is not None:
        start_index = incoming.trim_start_at_word_index
        expected_start = incoming.expected_start_word
        if expected_start is None and (
            existing.trim_start_at_word_index == start_index
        ):
            expected_start = existing.expected_start_word
    else:
        start_index = existing.trim_start_at_word_index
        expected_start = existing.expected_start_word
    if incoming.trim_end_before_word_index is not None:
        end_index = incoming.trim_end_before_word_index
        expected_end = incoming.expected_end_before_word
        if expected_end is None and (
            existing.trim_end_before_word_index == end_index
        ):
            expected_end = existing.expected_end_before_word
    else:
        end_index = existing.trim_end_before_word_index
        expected_end = existing.expected_end_before_word

    merged_ranges = list(existing.excise_ranges)
    for excision in incoming.excise_ranges:
        if excision not in merged_ranges:
            merged_ranges.append(excision)
    merged_ranges.sort(
        key=lambda item: (
            item.start_word_index,
            item.end_before_word_index,
        )
    )
    for left, right in zip(
        merged_ranges, merged_ranges[1:], strict=False
    ):
        if right.start_word_index < left.end_before_word_index:
            raise PlannerError(
                f"overlapping_excisions: clip {existing.clip_id} "
                f"ranges {left.start_word_index}:"
                f"{left.end_before_word_index} and "
                f"{right.start_word_index}:"
                f"{right.end_before_word_index} overlap"
            )
    if (
        start_index is not None
        and end_index is not None
        and start_index >= end_index
    ):
        raise PlannerError(
            f"trim_bounds_conflict: clip {existing.clip_id} "
            f"trim_start_at_word_index {start_index} must be less "
            f"than trim_end_before_word_index {end_index}"
        )
    return ClipTrim(
        clip_id=existing.clip_id,
        trim_start_at_word_index=start_index,
        trim_end_before_word_index=end_index,
        excise_ranges=merged_ranges,
        expected_start_word=expected_start,
        expected_end_before_word=expected_end,
        force=existing.force or incoming.force,
    )


def _upsert_clip_trims(
    base: Sequence[ClipTrim],
    additions: Sequence[ClipTrim],
) -> list[ClipTrim]:
    order: list[int] = []
    by_id: dict[int, ClipTrim] = {}
    for trim in [*base, *additions]:
        if trim.clip_id not in by_id:
            order.append(trim.clip_id)
            by_id[trim.clip_id] = trim
        else:
            by_id[trim.clip_id] = _merge_clip_trim(
                by_id[trim.clip_id],
                trim,
            )
    return [by_id[clip_id] for clip_id in order]


def _clip_text_tokens(text: str) -> list[str]:
    return _normalize_tokens(text)


def _hf_protected_cut(
    candidate: int,
    lower: int,
    upper: int,
    hf_rms_db: np.ndarray | None,
    hf_floor_db: float | None,
) -> int:
    if upper <= lower:
        return candidate
    candidate = max(lower, min(candidate, upper))
    if hf_rms_db is None or hf_floor_db is None:
        return candidate
    threshold = hf_floor_db + 9.0
    bin_samples = SAMPLE_RATE // 100
    start_bin = max(0, lower // bin_samples)
    end_bin = min(
        hf_rms_db.size,
        max(start_bin + 1, candidate // bin_samples + 1),
    )
    last_high: int | None = None
    for index in range(start_bin, end_bin):
        value = hf_rms_db[index]
        if np.isfinite(value) and value > threshold:
            last_high = index
    if last_high is None:
        return candidate
    protected = (last_high + 1) * bin_samples
    return max(lower, min(max(candidate, protected), upper))


def _min_rms_cut(
    clip: AtomicClip,
    lower: int,
    upper: int,
    rms: np.ndarray | None,
    *,
    direction: Literal["start", "end"],
) -> int:
    if not 0 <= clip.start_sample < clip.end_sample:
        raise PlannerError(f"clip {clip.clip_id} has invalid bounds")
    fallback = max(
        clip.start_sample + 1,
        min((lower + upper) // 2, clip.end_sample - 1),
    )
    if rms is None or rms.size == 0:
        return fallback
    bin_samples = SAMPLE_RATE // 100
    fifteen_ms = int(round(0.015 * SAMPLE_RATE))
    fifty_ms = int(round(0.050 * SAMPLE_RATE))
    if direction == "end":
        if upper > lower:
            start = lower
            end = upper
        else:
            start = max(clip.start_sample + 1, lower - fifteen_ms)
            end = min(clip.end_sample - 1, upper + fifty_ms)
    else:
        if upper > lower:
            start = lower
            end = upper
        else:
            start = max(clip.start_sample + 1, lower - fifty_ms)
            end = min(clip.end_sample - 1, upper + fifteen_ms)
    if end <= start:
        return fallback
    start_bin = max(0, start // bin_samples)
    end_bin = min(rms.size, end // bin_samples + 1)
    if end_bin <= start_bin:
        return fallback
    window = rms[start_bin:end_bin]
    finite = np.isfinite(window)
    if not finite.any():
        return fallback
    index = int(np.nanargmin(np.where(finite, window, np.inf)))
    candidate = (start_bin + index) * bin_samples + bin_samples // 2
    return max(start, min(candidate, max(start, end - 1)))


def _tail_protected_cut(
    clip: AtomicClip,
    candidate: int,
    lower: int,
    upper: int,
    rms: np.ndarray | None,
    hf: np.ndarray | None,
    *,
    noise_floor_db: float | None,
    hf_floor_db: float | None,
    dropped_end_sample: int | None = None,
    previous_start_sample: int | None = None,
    previous_end_sample: int | None = None,
    dropped_start_sample: int | None = None,
    aligned: bool = False,
) -> int:
    if rms is None and hf is None:
        if aligned and upper >= lower:
            return max(candidate, lower)
        return candidate
    bin_samples = SAMPLE_RATE // 100
    step = bin_samples
    breath = int(round(TAIL_BREATH_MS / 1000.0 * SAMPLE_RATE))
    guard = int(
        round(TAIL_NEXT_WORD_GUARD_MS / 1000.0 * SAMPLE_RATE)
    )
    max_expand = int(
        round(TAIL_MAX_EXPAND_MS / 1000.0 * SAMPLE_RATE)
    )
    clip_start = clip.start_sample + 1
    clip_end = clip.end_sample - 1

    def value_at(
        values: np.ndarray | None,
        sample: int,
    ) -> float | None:
        if values is None:
            return None
        index = sample // bin_samples
        if not 0 <= index < values.size:
            return None
        value = float(values[index])
        return value if np.isfinite(value) else None

    def active(
        value: float | None,
        threshold: float | None,
    ) -> bool:
        return (
            value is not None
            and threshold is not None
            and value > threshold
        )

    rms_threshold = (
        noise_floor_db + TAIL_ACTIVE_RMS_MARGIN_DB
        if noise_floor_db is not None
        else None
    )
    quiet_threshold = (
        noise_floor_db + 8.0 if noise_floor_db is not None else None
    )
    zero_pause_threshold = (
        noise_floor_db + 12.0 if noise_floor_db is not None else None
    )
    hf_threshold = (
        hf_floor_db + TAIL_ACTIVE_HF_MARGIN_DB
        if hf_floor_db is not None
        else None
    )

    def rising_safe_position(start: int, end: int) -> int:
        current = start
        current_rms = value_at(rms, current)
        while current + step < end:
            next_position = current + step
            next_rms = value_at(rms, next_position)
            if next_rms is None:
                break
            if (
                current_rms is not None
                and next_rms > current_rms + 1.5
            ):
                return current
            current = next_position
            current_rms = next_rms
        return end

    def finish(position: int) -> int:
        if aligned and upper >= lower:
            position = max(position, lower)
            if (
                upper > lower + int(round(0.020 * SAMPLE_RATE))
                and rms is not None
            ):
                search_end = min(
                    upper - guard,
                    lower + int(round(0.300 * SAMPLE_RATE)),
                    clip_end,
                )
                if search_end > lower + step:
                    valley = find_valley_midpoint(
                        rms,
                        lower / SAMPLE_RATE,
                        search_end / SAMPLE_RATE,
                        min_margin_sec=0.0,
                    )
                    lower_rms = value_at(rms, lower)
                    if (
                        lower_rms is not None
                        and valley.valley_db < lower_rms
                    ):
                        position = int(
                            round(valley.split_sec * SAMPLE_RATE)
                        )
                        position = max(
                            lower,
                            min(position, upper - guard),
                        )
                        if active(value_at(hf, position), hf_threshold):
                            position = _hf_protected_cut(
                                position,
                                lower,
                                upper - guard,
                                hf,
                                hf_floor_db,
                            )
                            position = max(
                                lower,
                                min(position, upper - guard),
                            )
                        position = rising_safe_position(
                            lower,
                            position,
                        )
            dropped_mid = (
                (upper + dropped_end_sample) // 2
                if dropped_end_sample is not None
                else upper + int(round(0.040 * SAMPLE_RATE))
            )
            cap = min(
                clip_end,
                lower + int(round(0.060 * SAMPLE_RATE)),
                dropped_mid,
            )
            if upper > lower:
                cap = min(
                    cap,
                    upper - int(round(0.010 * SAMPLE_RATE)),
                )
            if cap > position:
                current = position
                current_rms = value_at(rms, current)
                while current + step <= cap:
                    next_position = current + step
                    next_rms = value_at(rms, next_position)
                    if next_rms is None:
                        break
                    if (
                        current_rms is not None
                        and next_rms > current_rms + 1.5
                    ):
                        break
                    if (
                        current_rms is not None
                        and next_rms >= current_rms
                    ):
                        break
                    if active(
                        value_at(hf, next_position),
                        hf_threshold,
                    ):
                        break
                    current = next_position
                    current_rms = next_rms
                position = max(position, current)
            position = max(position, lower)
        return max(clip_start, min(position, clip_end))

    position = max(candidate, lower) if upper > lower else candidate
    if upper > lower and upper > lower + guard:
        hard_cap = upper - guard
    else:
        hard_cap = min(clip_end, position + 4 * step)
    hard_cap = max(clip_start, hard_cap)
    expand_limit = min(hard_cap, lower + max_expand)

    if (
        rms is not None
        and noise_floor_db is not None
        and zero_pause_threshold is not None
        and previous_start_sample is not None
        and previous_end_sample is not None
        and dropped_start_sample is not None
        and dropped_end_sample is not None
    ):
        upper_value = value_at(rms, upper)
        candidate_value = value_at(rms, candidate)
        no_pause = (
            upper <= lower
            or (
                upper_value is not None
                and upper_value > zero_pause_threshold
            )
            or (
                candidate_value is not None
                and candidate_value > zero_pause_threshold
            )
        )
        if no_pause:
            prev_start_bin = max(
                0,
                previous_start_sample // bin_samples,
            )
            prev_end_bin = min(
                rms.size - 1,
                previous_end_sample // bin_samples,
            )
            prev_slice = rms[
                prev_start_bin : min(rms.size, prev_end_bin + 4)
            ]
            if prev_slice.size and np.isfinite(prev_slice).any():
                prev_peak_bin = prev_start_bin + int(
                    np.nanargmax(
                        np.where(
                            np.isfinite(prev_slice),
                            prev_slice,
                            -np.inf,
                        )
                    )
                )
                drop_start_bin = max(
                    0,
                    dropped_start_sample // bin_samples,
                )
                drop_end_bin = min(
                    rms.size - 1,
                    dropped_end_sample // bin_samples,
                )
                drop_search_start = max(
                    prev_peak_bin + 3,
                    drop_start_bin - 2,
                )
                drop_search_end = min(
                    rms.size,
                    drop_end_bin + 3,
                )
                if drop_search_end > drop_search_start:
                    drop_slice = rms[
                        drop_search_start:drop_search_end
                    ]
                    if (
                        drop_slice.size
                        and np.isfinite(drop_slice).any()
                    ):
                        drop_peak_bin = drop_search_start + int(
                            np.nanargmax(
                                np.where(
                                    np.isfinite(drop_slice),
                                    drop_slice,
                                    -np.inf,
                                )
                            )
                        )
                        prev_peak_db = float(rms[prev_peak_bin])
                        drop_peak_db = float(rms[drop_peak_bin])
                        if (
                            np.isfinite(prev_peak_db)
                            and np.isfinite(drop_peak_db)
                            and prev_peak_db
                            > noise_floor_db + TAIL_ACTIVE_RMS_MARGIN_DB
                            and drop_peak_db
                            > noise_floor_db + TAIL_ACTIVE_RMS_MARGIN_DB
                            and prev_peak_bin < drop_peak_bin - 3
                        ):
                            previous_peak_sample = (
                                prev_peak_bin * bin_samples
                                + bin_samples // 2
                            )
                            dropped_peak_sample = (
                                drop_peak_bin * bin_samples
                                + bin_samples // 2
                            )
                            search_start = max(
                                previous_peak_sample
                                + int(
                                    round(
                                        PEAK_PRE_GUARD_MS
                                        / 1000
                                        * SAMPLE_RATE
                                    )
                                ),
                                clip_start,
                            )
                            search_end = min(
                                dropped_peak_sample
                                - int(
                                    round(
                                        PEAK_POST_GUARD_MS
                                        / 1000
                                        * SAMPLE_RATE
                                    )
                                ),
                                lower
                                + int(
                                    round(
                                        PEAK_MAX_SHIFT_MS
                                        / 1000
                                        * SAMPLE_RATE
                                    )
                                ),
                                clip_end,
                            )
                            if search_end > search_start:
                                valley = find_valley_midpoint(
                                    rms,
                                    search_start / SAMPLE_RATE,
                                    search_end / SAMPLE_RATE,
                                    min_margin_sec=0.0,
                                )
                                if valley.contrast_db > 0.0:
                                    candidate = int(
                                        round(
                                            valley.split_sec
                                            * SAMPLE_RATE
                                        )
                                    )
                                    candidate = _hf_protected_cut(
                                        candidate,
                                        search_start,
                                        search_end,
                                        hf,
                                        hf_floor_db,
                                    )
                                    fade_limit = min(
                                        search_end,
                                        dropped_peak_sample
                                        - int(
                                            round(
                                                PEAK_POST_GUARD_MS
                                                / 1000
                                                * SAMPLE_RATE
                                            )
                                        ),
                                    )
                                    target = min(
                                        candidate
                                        + int(
                                            round(
                                                0.010 * SAMPLE_RATE
                                            )
                                        ),
                                        fade_limit,
                                    )
                                    while candidate < target:
                                        next_position = min(
                                            candidate + step,
                                            target,
                                        )
                                        next_rms = value_at(
                                            rms,
                                            next_position,
                                        )
                                        if (
                                            next_rms is not None
                                            and next_rms
                                            > valley.valley_db + 3.0
                                        ):
                                            break
                                        if active(
                                            value_at(
                                                hf,
                                                next_position,
                                            ),
                                            hf_threshold,
                                        ):
                                            break
                                        candidate = next_position
                                    return finish(candidate)

    upper_rms = value_at(rms, upper)
    if (
        upper > lower
        and zero_pause_threshold is not None
        and upper_rms is not None
        and upper_rms > zero_pause_threshold
    ):
        dropped_mid = (
            (upper + dropped_end_sample) // 2
            if dropped_end_sample is not None
            else upper + int(round(0.040 * SAMPLE_RATE))
        )
        syllable_cap = min(
            clip_end,
            lower + int(round(0.070 * SAMPLE_RATE)),
            dropped_mid,
        )
        if syllable_cap > lower:
            candidate = _min_rms_cut(
                clip,
                lower,
                syllable_cap,
                rms,
                direction="end",
            )
            candidate = _hf_protected_cut(
                candidate,
                lower,
                syllable_cap,
                hf,
                hf_floor_db,
            )
            return finish(candidate)

    base_rms = value_at(rms, position)
    candidate_quiet = (
        rms is None
        or (
            base_rms is not None
            and quiet_threshold is not None
            and base_rms <= quiet_threshold
        )
    )
    if candidate_quiet:
        while position < expand_limit:
            if not active(value_at(hf, position), hf_threshold):
                break
            position += step
    else:
        while position < expand_limit:
            rms_active = active(
                value_at(rms, position),
                rms_threshold,
            )
            hf_active = active(
                value_at(hf, position),
                hf_threshold,
            )
            if not rms_active and not hf_active:
                break
            position += step
    position = min(position, hard_cap)
    base_rms = value_at(rms, position)
    can_breathe = (
        rms is None
        or (
            base_rms is not None
            and (
                quiet_threshold is None
                or base_rms <= quiet_threshold
            )
        )
    )
    if can_breathe:
        breath_cap = hard_cap
        if upper > lower:
            breath_cap = min(breath_cap, upper - guard)
        target = min(position + breath, breath_cap)
        while position < target:
            next_position = min(position + step, target)
            next_rms = value_at(rms, next_position)
            if (
                base_rms is not None
                and next_rms is not None
                and next_rms > base_rms + 3.0
            ):
                break
            if active(value_at(hf, next_position), hf_threshold):
                break
            position = next_position
    return finish(position)


def _tail_protected_boundary(
    clip: AtomicClip,
    left_index: int,
    right_index: int,
    candidate: int,
    rms: np.ndarray | None,
    hf: np.ndarray | None,
    *,
    noise_floor_db: float | None,
    hf_floor_db: float | None,
    aligned: bool = False,
) -> int:
    left = clip.words[left_index]
    right = clip.words[right_index]
    return _tail_protected_cut(
        clip,
        candidate,
        left.end_sample,
        right.start_sample,
        rms,
        hf,
        noise_floor_db=noise_floor_db,
        hf_floor_db=hf_floor_db,
        dropped_end_sample=right.end_sample,
        previous_start_sample=left.start_sample,
        previous_end_sample=left.end_sample,
        dropped_start_sample=right.start_sample,
        aligned=aligned,
    )


def _start_protected_boundary(
    clip: AtomicClip,
    left_index: int,
    right_index: int,
    candidate: int,
    rms: np.ndarray | None,
    hf: np.ndarray | None,
    *,
    noise_floor_db: float | None,
    hf_floor_db: float | None,
) -> int:
    dropped = clip.words[left_index]
    kept = clip.words[right_index]
    lower = dropped.end_sample
    upper = kept.start_sample
    position = candidate
    if upper > lower and rms is not None:
        valley = find_valley_midpoint(
            rms,
            lower / SAMPLE_RATE,
            upper / SAMPLE_RATE,
            min_margin_sec=0.0,
        )
        position = int(round(valley.split_sec * SAMPLE_RATE))
        position = _hf_protected_cut(
            position,
            lower,
            upper,
            hf,
            hf_floor_db,
        )
    cushion = int(
        round(START_ATTACK_CUSHION_MS / 1000.0 * SAMPLE_RATE)
    )
    position -= cushion
    position = max(position, lower + cushion)
    if upper > lower:
        position = min(position, upper)
    return max(
        clip.start_sample + 1,
        min(position, clip.end_sample - 1),
    )


def _restore_trimmed_clip(
    clip: AtomicClip,
    original: AtomicClip,
) -> None:
    clip.start_sample = original.start_sample
    clip.end_sample = original.end_sample
    clip.words = list(original.words)
    clip.text = original.text
    clip.trimmed_left = original.trimmed_left
    clip.trimmed_right = original.trimmed_right


def _trim_word_mismatch(
    clip: AtomicClip,
    index: int,
    expected: str,
) -> PlannerError:
    actual = clip.words[index].text
    preview = " ".join(
        f"{word.index}:{word.text}" for word in clip.words
    )
    return PlannerError(
        f"trim_word_mismatch: clip {clip.clip_id} word[{index}] "
        f"is {actual!r}, expected {expected!r}; preview={preview}"
    )


def _expected_word_matches(actual: str, expected: str) -> bool:
    return _clip_text_tokens(actual) == _clip_text_tokens(expected)


_RESTART_SPLIT_RE = re.compile(r"(?:\.{3,}|…|[,;])\s*")




def _restart_match_has_content(
    tokens: Sequence[str],
    *,
    exact_two_word: bool,
) -> bool:
    for token in tokens:
        if len(token) < 4 or token in _STOPWORDS:
            continue
        if token in _RHETORICAL_INTENSIFIERS and (
            exact_two_word
            or all(
                candidate in _STOPWORDS
                or candidate in _RHETORICAL_INTENSIFIERS
                for candidate in tokens
            )
        ):
            continue
        return True
    return False


def _fuzzy_restart_match(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int] | None:
    left_tail = list(left_tokens[-8:])
    right_head = list(right_tokens[:6])
    right_content = [
        token
        for token in right_head
        if token
        and token not in _STOPWORDS
        and token not in _RHETORICAL_INTENSIFIERS
    ]
    if len(right_content) < 2:
        return None
    base = len(left_tokens) - len(left_tail)
    for offset in range(len(left_tail)):
        left_content = [
            token
            for token in left_tail[offset:]
            if token
            and token not in _STOPWORDS
            and token not in _RHETORICAL_INTENSIFIERS
        ]
        if len(left_content) < 2:
            continue
        matched = 0
        limit = min(len(left_content), len(right_content))
        while (
            matched < limit
            and _restart_token_matches(
                left_content[matched],
                right_content[matched],
            )
        ):
            matched += 1
        if matched >= 2:
            return base + offset, matched
    return None


def _find_internal_restart_span(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int] | None:
    if left_tokens and left_tokens[-1] in _CONTRAST_NEGATORS:
        return None
    left_start = max(0, len(left_tokens) - 8)
    for position in range(left_start, len(left_tokens)):
        max_length = min(
            len(right_tokens),
            len(left_tokens) - position,
        )
        for length in range(max_length, 1, -1):
            if not all(
                _restart_token_matches(
                    left_tokens[position + offset],
                    right_tokens[offset],
                )
                for offset in range(length)
            ):
                continue
            if _restart_match_has_content(
                left_tokens[position : position + length],
                exact_two_word=length == 2,
            ):
                return position, length
    return _fuzzy_restart_match(left_tokens, right_tokens)


def _has_internal_restart(text: str) -> bool:
    if asr._find_unpunctuated_repeat_span(
        _clip_text_tokens(text)
    ) is not None:
        return True
    parts = [
        part
        for part in _RESTART_SPLIT_RE.split(text)
        if _clip_text_tokens(part)
    ]
    for left, right in zip(parts, parts[1:], strict=False):
        left_tokens = _clip_text_tokens(left)
        right_tokens = _clip_text_tokens(right)
        if len(left_tokens) < 2 or len(right_tokens) < 2:
            continue
        if (
            _find_internal_restart_span(left_tokens, right_tokens)
            is not None
        ):
            return True
    return False


def _boundary_cut(
    clip: AtomicClip,
    left_index: int,
    right_index: int,
    rms: np.ndarray | None,
    hf: np.ndarray | None,
    hf_floor: float | None,
    *,
    force: bool,
    protect_hf: bool,
    direction: Literal["start", "end"],
) -> tuple[int | None, dict[str, object] | None]:
    previous = clip.words[left_index]
    following = clip.words[right_index]
    lower = previous.end_sample
    upper = following.start_sample
    contrast = 0.0
    duration_ms = 0.0
    if upper <= lower:
        if not force:
            return None, {"reason": "no_word_gap", "force": False}
        candidate = (lower + upper) // 2
        if rms is not None:
            candidate = _min_rms_cut(
                clip,
                lower,
                upper,
                rms,
                direction=direction,
            )
    else:
        start_sec = lower / SAMPLE_RATE
        end_sec = upper / SAMPLE_RATE
        if rms is not None:
            valley = find_valley_midpoint(
                rms,
                start_sec,
                end_sec,
                min_margin_sec=0.0,
            )
            candidate = int(round(valley.split_sec * SAMPLE_RATE))
            contrast = valley.contrast_db
            duration_ms = valley.duration_ms
        else:
            candidate = (lower + upper) // 2
        if contrast < 5.0 and not force:
            return None, {
                "reason": "no_safe_valley",
                "contrast_db": round(contrast, 3),
                "duration_ms": round(duration_ms, 3),
                "force": False,
            }
        if force and contrast < 5.0:
            candidate = _min_rms_cut(
                clip,
                lower,
                upper,
                rms,
                direction=direction,
            )
    if protect_hf:
        hf_lower = lower if upper > lower else clip.start_sample + 1
        hf_upper = upper if upper > lower else clip.end_sample - 1
        candidate = _hf_protected_cut(
            candidate,
            hf_lower,
            hf_upper,
            hf,
            hf_floor,
        )
    candidate = max(
        clip.start_sample + 1,
        min(candidate, clip.end_sample - 1),
    )
    return candidate, None


def _apply_clip_trims_ex(
    clips: Sequence[AtomicClip],
    trim_clips: Sequence[ClipTrim],
    *,
    rms_db_10ms: np.ndarray | None,
    hf_rms_db_10ms: np.ndarray | None = None,
    allowed_ids: set[int] | None = None,
    aligned_clip_ids: set[int] | None = None,
) -> tuple[
    list[AtomicClip],
    list[ClipTrim],
    list[dict[str, object]],
    list[DiscardRange],
    bool,
]:
    working = [clip.model_copy(deep=True) for clip in clips]
    by_id = {clip.clip_id: clip for clip in working}
    rms = (
        np.asarray(rms_db_10ms, dtype=np.float64)
        if rms_db_10ms is not None
        else None
    )
    hf = (
        np.asarray(hf_rms_db_10ms, dtype=np.float64)
        if hf_rms_db_10ms is not None
        else None
    )
    hf_floor = estimate_hf_noise_floor_db(hf) if hf is not None else None
    noise_floor = estimate_noise_floor_db(rms) if rms is not None else None
    applied: list[ClipTrim] = []
    reverted: list[dict[str, object]] = []
    excised_ranges: list[DiscardRange] = []
    used_excision = False
    seen: set[int] = set()
    aligned_ids = set(aligned_clip_ids or ())

    for trim in trim_clips:
        clip = by_id.get(trim.clip_id)
        if clip is None or (
            allowed_ids is not None and clip.clip_id not in allowed_ids
        ):
            reverted.append(
                {
                    "clip_id": trim.clip_id,
                    "reason": "clip_not_kept",
                    "force": trim.force,
                }
            )
            continue
        if trim.clip_id in seen:
            raise PlannerError(
                f"multiple trims for clip {trim.clip_id} are not supported"
            )
        seen.add(trim.clip_id)
        if not clip.words:
            raise PlannerError(
                f"clip {trim.clip_id} has no words for ClipTrim"
            )
        original = clip.model_copy(deep=True)
        aligned = clip.clip_id in aligned_ids
        start_index = 0
        end_index = len(clip.words)

        if trim.trim_end_before_word_index is not None:
            index = trim.trim_end_before_word_index
            if not 0 < index < len(clip.words):
                raise PlannerError(
                    "trim_index_out_of_range: "
                    f"clip {trim.clip_id} trim_end_before_word_index "
                    f"{index} is out of range"
                )
            if (
                trim.expected_end_before_word is not None
                and not _expected_word_matches(
                    clip.words[index].text,
                    trim.expected_end_before_word,
                )
            ):
                raise _trim_word_mismatch(
                    clip,
                    index,
                    trim.expected_end_before_word,
                )
            candidate, failure = _boundary_cut(
                clip,
                index - 1,
                index,
                rms,
                hf,
                hf_floor,
                force=trim.force,
                protect_hf=True,
                direction="end",
            )
            if failure is not None:
                reverted.append(
                    {"clip_id": trim.clip_id, **failure}
                )
                continue
            if candidate is None:
                reverted.append(
                    {
                        "clip_id": trim.clip_id,
                        "reason": "no_trim_room",
                        "force": trim.force,
                    }
                )
                continue
            candidate = _tail_protected_boundary(
                clip,
                index - 1,
                index,
                candidate,
                rms,
                hf,
                noise_floor_db=noise_floor,
                hf_floor_db=hf_floor,
                aligned=aligned,
            )
            if candidate >= clip.end_sample - 1 and not trim.force:
                reverted.append(
                    {
                        "clip_id": trim.clip_id,
                        "reason": "no_trim_room",
                        "force": False,
                    }
                )
                continue
            clip.end_sample = candidate
            clip.words = clip.words[:index]
            clip.text = " ".join(word.text for word in clip.words)
            last_tokens = _clip_text_tokens(clip.text)
            if (
                "ABORTED" in clip.flags
                and not clip.text.strip().endswith(("...", "…"))
                and (
                    not last_tokens
                    or last_tokens[-1]
                    not in _DANGLING_ARTICLES | _TRAILING_PREPOSITIONS
                )
            ):
                clip.flags = [
                    flag
                    for flag in clip.flags
                    if flag != "ABORTED"
                ]
            clip.trimmed_right = True
            end_index = index

        if trim.trim_start_at_word_index is not None:
            index = trim.trim_start_at_word_index
            if index is None or not 0 < index < len(clip.words):
                raise PlannerError(
                    "trim_index_out_of_range: "
                    f"clip {trim.clip_id} trim_start_at_word_index "
                    f"{index} is out of range"
                )
            if (
                trim.expected_start_word is not None
                and not _expected_word_matches(
                    clip.words[index].text,
                    trim.expected_start_word,
                )
            ):
                raise _trim_word_mismatch(
                    clip,
                    index,
                    trim.expected_start_word,
                )
            candidate, failure = _boundary_cut(
                clip,
                index - 1,
                index,
                rms,
                hf,
                hf_floor,
                force=trim.force,
                protect_hf=True,
                direction="start",
            )
            if failure is not None:
                _restore_trimmed_clip(clip, original)
                reverted.append(
                    {"clip_id": trim.clip_id, **failure}
                )
                continue
            if candidate is None:
                _restore_trimmed_clip(clip, original)
                reverted.append(
                    {
                        "clip_id": trim.clip_id,
                        "reason": "no_trim_room",
                        "force": trim.force,
                    }
                )
                continue
            candidate = _start_protected_boundary(
                clip,
                index - 1,
                index,
                candidate,
                rms,
                hf,
                noise_floor_db=noise_floor,
                hf_floor_db=hf_floor,
            )
            if candidate <= clip.start_sample and not trim.force:
                _restore_trimmed_clip(clip, original)
                reverted.append(
                    {
                        "clip_id": trim.clip_id,
                        "reason": "no_trim_room",
                        "force": False,
                    }
                )
                continue
            clip.start_sample = candidate
            clip.words = clip.words[index:]
            clip.text = " ".join(word.text for word in clip.words)
            clip.trimmed_left = True
            start_index = index

        if trim.excise_ranges:
            word_count = len(clip.words)
            ranges: list[tuple[int, int]] = []
            for excision in trim.excise_ranges:
                original_start = excision.start_word_index
                original_end = excision.end_before_word_index
                if (
                    original_start < start_index
                    or original_end > end_index
                ):
                    raise PlannerError(
                        f"clip {trim.clip_id} excise range "
                        f"{original_start}:{original_end} is out of range"
                    )
                current_start = original_start - start_index
                current_end = original_end - start_index
                if not 0 <= current_start < current_end <= word_count:
                    raise PlannerError(
                        f"clip {trim.clip_id} excise range "
                        f"{current_start}:{current_end} is out of range"
                    )
                if (
                    excision.expected_start_word is not None
                    and not _expected_word_matches(
                        clip.words[current_start].text,
                        excision.expected_start_word,
                    )
                ):
                    raise _trim_word_mismatch(
                        clip,
                        current_start,
                        excision.expected_start_word,
                    )
                if excision.expected_end_before_word is not None:
                    check_index = (
                        current_end
                        if current_end < word_count
                        else current_end - 1
                    )
                    if not _expected_word_matches(
                        clip.words[check_index].text,
                        excision.expected_end_before_word,
                    ):
                        raise _trim_word_mismatch(
                            clip,
                            check_index,
                            excision.expected_end_before_word,
                        )
                ranges.append((current_start, current_end))

            ranges.sort()
            for left_range, right_range in zip(
                ranges,
                ranges[1:],
                strict=False,
            ):
                if right_range[0] < left_range[1]:
                    raise PlannerError(
                        f"clip {trim.clip_id} excise ranges overlap: "
                        f"{left_range} and {right_range}"
                    )

            for current_start, current_end in sorted(
                ranges,
                reverse=True,
            ):
                if current_start == 0 and current_end == word_count:
                    raise PlannerError(
                        f"clip {trim.clip_id} excision would remove "
                        "the entire clip"
                    )
                if current_start == 0:
                    candidate, failure = _boundary_cut(
                        clip,
                        current_end - 1,
                        current_end,
                        rms,
                        hf,
                        hf_floor,
                        force=True,
                        protect_hf=True,
                        direction="end",
                    )
                    if failure is not None or candidate is None:
                        raise PlannerError(
                            f"clip {trim.clip_id} excision start failed"
                        )
                    candidate = _start_protected_boundary(
                        clip,
                        current_end - 1,
                        current_end,
                        candidate,
                        rms,
                        hf,
                        noise_floor_db=noise_floor,
                        hf_floor_db=hf_floor,
                    )
                    clip.start_sample = candidate
                    clip.words = clip.words[current_end:]
                    clip.trimmed_left = True
                elif current_end == word_count:
                    candidate, failure = _boundary_cut(
                        clip,
                        current_start - 1,
                        current_start,
                        rms,
                        hf,
                        hf_floor,
                        force=True,
                        protect_hf=True,
                        direction="start",
                    )
                    if failure is not None or candidate is None:
                        raise PlannerError(
                            f"clip {trim.clip_id} excision end failed"
                        )
                    candidate = _tail_protected_boundary(
                        clip,
                        current_start - 1,
                        current_start,
                        candidate,
                        rms,
                        hf,
                        noise_floor_db=noise_floor,
                        hf_floor_db=hf_floor,
                        aligned=aligned,
                    )
                    clip.end_sample = candidate
                    clip.words = clip.words[:current_start]
                    clip.trimmed_right = True
                else:
                    cut_start, start_failure = _boundary_cut(
                        clip,
                        current_start - 1,
                        current_start,
                        rms,
                        hf,
                        hf_floor,
                        force=True,
                        protect_hf=True,
                        direction="end",
                    )
                    cut_end, end_failure = _boundary_cut(
                        clip,
                        current_end - 1,
                        current_end,
                        rms,
                        hf,
                        hf_floor,
                        force=True,
                        protect_hf=False,
                        direction="start",
                    )
                    if (
                        start_failure is not None
                        or end_failure is not None
                        or cut_start is None
                        or cut_end is None
                    ):
                        raise PlannerError(
                            f"clip {trim.clip_id} excision boundaries "
                            "are invalid"
                        )
                    cut_end = _start_protected_boundary(
                        clip,
                        current_end - 1,
                        current_end,
                        cut_end,
                        rms,
                        hf,
                        noise_floor_db=noise_floor,
                        hf_floor_db=hf_floor,
                    )
                    cut_start = _tail_protected_boundary(
                        clip,
                        current_start - 1,
                        current_start,
                        cut_start,
                        rms,
                        hf,
                        noise_floor_db=noise_floor,
                        hf_floor_db=hf_floor,
                        aligned=aligned,
                    )
                    if cut_end <= cut_start:
                        raise PlannerError(
                            f"clip {trim.clip_id} excision boundaries "
                            "are invalid"
                        )
                    excised_ranges.append(
                        DiscardRange(
                            start_sample=cut_start,
                            end_sample=cut_end,
                            reason="excise_range",
                        )
                    )
                    clip.words = (
                        clip.words[:current_start]
                        + clip.words[current_end:]
                    )
                used_excision = True
                clip.text = " ".join(word.text for word in clip.words)

        if (
            "INTERNAL_RESTART" in clip.flags
            and not _has_internal_restart(clip.text)
        ):
            clip.flags = [
                flag
                for flag in clip.flags
                if flag != "INTERNAL_RESTART"
            ]

        applied.append(trim)

    return (
        working,
        applied,
        reverted,
        excised_ranges,
        used_excision,
    )


def _apply_clip_trims(
    clips: Sequence[AtomicClip],
    trim_clips: Sequence[ClipTrim],
    *,
    rms_db_10ms: np.ndarray | None,
    hf_rms_db_10ms: np.ndarray | None = None,
    allowed_ids: set[int] | None = None,
    aligned_clip_ids: set[int] | None = None,
) -> tuple[list[AtomicClip], list[ClipTrim], list[dict[str, object]]]:
    working, applied, reverted, _, _ = _apply_clip_trims_ex(
        clips,
        trim_clips,
        rms_db_10ms=rms_db_10ms,
        hf_rms_db_10ms=hf_rms_db_10ms,
        allowed_ids=allowed_ids,
        aligned_clip_ids=aligned_clip_ids,
    )
    return working, applied, reverted


def _snap_verify_discard_ranges(
    ranges: Sequence[DiscardRange],
    rms_db_10ms: np.ndarray | None,
) -> tuple[list[DiscardRange], set[int]]:
    if rms_db_10ms is None or rms_db_10ms.size == 0:
        return list(ranges), set()
    radius = int(
        round(VERIFY_DISCARD_SNAP_MS / 1000.0 * SAMPLE_RATE)
    )
    snapped_ranges: list[DiscardRange] = []
    forced: set[int] = set()

    def snap(sample: int) -> int:
        start_sec = max(0.0, (sample - radius) / SAMPLE_RATE)
        end_sec = (sample + radius) / SAMPLE_RATE
        valley = find_valley_midpoint(
            rms_db_10ms,
            start_sec,
            end_sec,
            min_margin_sec=0.0,
        )
        return int(round(valley.split_sec * SAMPLE_RATE))

    for item in ranges:
        if item.reason != "verify_heard_repetition":
            snapped_ranges.append(item)
            continue
        start, end = item.to_samples()
        new_start = snap(start)
        new_end = snap(end)
        if new_end <= new_start:
            snapped_ranges.append(item)
            continue
        snapped_ranges.append(
            item.model_copy(
                update={
                    "start_sample": new_start,
                    "end_sample": new_end,
                }
            )
        )
        forced.update({new_start, new_end})
    return snapped_ranges, forced


_DANGLING_ARTICLES = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "um",
        "uma",
        "de",
        "do",
        "da",
        "no",
        "na",
        "em",
        "para",
        "com",
    }
)


_TRAILING_PREPOSITIONS = frozenset(
    {
        "no",
        "na",
        "nos",
        "nas",
        "do",
        "da",
        "dos",
        "das",
        "num",
        "numa",
        "pro",
        "pra",
        "pelo",
        "pela",
        "de",
        "em",
        "com",
        "por",
        "para",
    }
)


def _ensure_trim_force(
    action: dict[str, object],
    clip: AtomicClip,
    rms_db_10ms: np.ndarray | None,
) -> dict[str, object]:
    if action.get("force") is True:
        return action
    if rms_db_10ms is None or not clip.words:
        return action
    start_index = action.get("trim_start_at_word_index")
    end_index = action.get("trim_end_before_word_index")
    if isinstance(start_index, int) and 0 < start_index < len(clip.words):
        lower = clip.words[start_index - 1].end_sample
        upper = clip.words[start_index].start_sample
    elif isinstance(end_index, int) and 0 < end_index < len(clip.words):
        lower = clip.words[end_index - 1].end_sample
        upper = clip.words[end_index].start_sample
    else:
        return action
    if upper <= lower:
        action["force"] = True
        return action
    valley = find_valley_midpoint(
        rms_db_10ms,
        lower / SAMPLE_RATE,
        upper / SAMPLE_RATE,
        min_margin_sec=0.0,
    )
    if not valley.safe_to_cut:
        action["force"] = True
    return action

