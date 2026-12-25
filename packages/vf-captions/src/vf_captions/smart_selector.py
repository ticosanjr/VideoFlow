"""Deterministic first-seconds and smart caption range selection."""

from __future__ import annotations

import math
import re
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from vf_core.contracts import EditedSentence, EditedTranscript
from vf_core.transcript import fold_text

from .models import CaptionRange, SmartCaptionMoment
from .presets import ELEGANT_PRESETS, PRESETS

_EDITORIAL_TERMS = {
    "mas",
    "porem",
    "porém",
    "contudo",
    "entretanto",
    "however",
    "but",
    "atencao",
    "atenção",
    "importante",
    "segredo",
    "erro",
    "verdade",
    "cuidado",
    "incrivel",
    "incrível",
}
_TECH_TERMS = {
    "api",
    "cpu",
    "cuda",
    "ffmpeg",
    "gpu",
    "kdenlive",
    "llm",
    "mcp",
    "nvidia",
    "openai",
    "python",
    "sdk",
}
_NUMBER_RE = re.compile(r"\d")
_UPPER_RE = re.compile(r"\b[A-Z]{2,}\b")

_DANGLING_END_TOKENS = frozenset(
    {
        "a",
        "ao",
        "aos",
        "as",
        "com",
        "como",
        "da",
        "de",
        "do",
        "dos",
        "e",
        "em",
        "entao",
        "mas",
        "na",
        "nas",
        "no",
        "nos",
        "o",
        "os",
        "ou",
        "para",
        "pela",
        "pelo",
        "por",
        "porque",
        "que",
        "se",
        "um",
        "uma",
        "uns",
        "umas",
    }
)

_DANGLING_EXTENSION_SEC = 3.5

_CONTINUATION_TOKENS = frozenset(
    {
        "que",
        "mas",
        "ou",
        "porque",
        "pois",
        "entao",
        "onde",
        "como",
        "porem",
    }
)
_DEFAULT_EXCLUDE_TERMS = ("porra", "caralho")


@lru_cache(maxsize=32768)
def _fold_token(token: str) -> str:
    return fold_text(token).strip(".,;:!?()[]{}\"'…")


def _ends_with_dangling_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    return _fold_token(tokens[-1]) in _DANGLING_END_TOKENS


@lru_cache(maxsize=16384)
def _ends_with_blocked_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    last = tokens[-1].rstrip()
    if last.endswith(("...", "\u2026", ",", ":", ";")):
        return True
    return _fold_token(last) in _DANGLING_END_TOKENS


@lru_cache(maxsize=16384)
def _ends_complete_sentence(text: str) -> bool:
    """True when ``text`` ends a complete sentence.

    Requires terminal punctuation (``.``/``!``/``?``/``…``, optionally
    followed by a closing quote/bracket) and rejects dangling final
    tokens, so truncated fragments like ``"vai a público"`` (no
    punctuation) are never considered complete.
    """
    stripped = text.strip()
    if not stripped:
        return False
    if _fold_token(stripped.split()[-1]) in _DANGLING_END_TOKENS:
        return False
    stripped = stripped.rstrip("\"'\u201d\u2019)]\u00bb")
    return stripped.endswith((".", "!", "?", "\u2026"))


def _fix_dangling_group(
    group: Sequence[EditedSentence],
    following: Sequence[EditedSentence],
) -> list[EditedSentence] | None:
    """Extend (\u22643.5 s) or retreat one sentence past a blocked ending."""
    if not group:
        return None
    if not _ends_with_blocked_token(_sentence_text(group[-1])):
        return list(group)
    original_end = group[-1].edited_end_sec
    extended = list(group)
    for sentence in following:
        if sentence.edited_end_sec > original_end + _DANGLING_EXTENSION_SEC:
            break
        extended.append(sentence)
        if not _ends_with_blocked_token(_sentence_text(sentence)):
            return extended
    if len(group) >= 2:
        retreated = list(group[:-1])
        if not _ends_with_blocked_token(_sentence_text(retreated[-1])):
            return retreated
    return None


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(word.word for word in sentence.words)


def _starts_mid_sentence(
    sentences: Sequence[EditedSentence],
    index: int,
) -> bool:
    """True when sentence ``index`` continues the previous fragment."""
    if index <= 0 or index >= len(sentences):
        return False
    previous_text = _sentence_text(sentences[index - 1]).rstrip()
    if previous_text.endswith((".", "!", "?")):
        return False
    text = _sentence_text(sentences[index]).lstrip()
    if not text:
        return False
    # A bare lowercase start is unreliable in ASR segmentation (many
    # legitimate sentences start lowercase); a leading continuation
    # connector after an unterminated sentence is the reliable signal.
    first_token = _fold_token(text.split()[0])
    return first_token in _CONTINUATION_TOKENS


def _score_window(
    text: str,
    *,
    is_hook: bool,
) -> tuple[float, list[str]]:
    score = 0.0
    signals: list[str] = []
    if is_hook:
        score += 3.0
        signals.append("hook_first_30s")
    if _NUMBER_RE.search(text):
        score += 2.0
        signals.append("metric_or_number")
    if "?" in text or "!" in text:
        score += 1.5
        signals.append("question_or_emphasis")
    if _ends_complete_sentence(text):
        signals.append("complete_sentence")
    tokens = {token.casefold().strip(".,;:!?()[]{}\"'") for token in text.split()}
    if tokens.intersection(_EDITORIAL_TERMS):
        score += 1.5
        signals.append("editorial_turn")
    if tokens.intersection(_TECH_TERMS) or _UPPER_RE.search(text):
        score += 1.0
        signals.append("tech_or_entity")
    return score, signals


def select_first_seconds_range(
    transcript: EditedTranscript,
    *,
    first_seconds: float = 30.0,
    sentence_grace_sec: float = 2.0,
    preset: str = "",
) -> list[CaptionRange]:
    if not math.isfinite(float(first_seconds)) or first_seconds <= 0.0:
        raise ValueError("invalid_first_seconds")
    if (
        not math.isfinite(float(sentence_grace_sec))
        or sentence_grace_sec < 0.0
    ):
        raise ValueError("invalid_sentence_grace")
    selected = [
        sentence for sentence in transcript.sentences if sentence.edited_start_sec < first_seconds
    ]
    if not selected:
        return []
    last_end = max(sentence.edited_end_sec for sentence in selected)
    duration = transcript.edited_duration_sec
    if last_end <= first_seconds + sentence_grace_sec:
        end = min(last_end, duration)
    else:
        end = min(first_seconds, duration)
    if end <= 0:
        return []
    return [
        CaptionRange(
            start_sec=0.0,
            end_sec=end,
            preset=preset,
        )
    ]


def _candidate_windows(
    transcript: EditedTranscript,
    *,
    hook_window_sec: float,
    min_moment_sec: float,
    max_moment_sec: float,
    exclude_terms: Sequence[str] = (),
) -> list[SmartCaptionMoment]:
    sentences = transcript.sentences
    folded_excludes = tuple(
        folded
        for folded in (_fold_token(term) for term in exclude_terms)
        if folded
    )
    candidates: list[SmartCaptionMoment] = []
    seen: set[tuple[float, float]] = set()
    for start_index in range(len(sentences)):
        group: list[EditedSentence] = []
        group_start_index = start_index
        for sentence in sentences[start_index:]:
            if group:
                candidate_duration = sentence.edited_end_sec - group[0].edited_start_sec
                if candidate_duration > max_moment_sec:
                    break
            group.append(sentence)
            if len(group) == 1 and _starts_mid_sentence(sentences, start_index):
                # Retreat one sentence so the moment starts complete.
                # If that sentence is itself a continuation start, skip
                # this start index entirely (advance to the next
                # complete phrase); overflow likewise skips.
                if _starts_mid_sentence(sentences, start_index - 1):
                    break
                group_start_index = start_index - 1
                group = [sentences[start_index - 1], *group]
                if group[-1].edited_end_sec - group[0].edited_start_sec > max_moment_sec:
                    break
            duration = group[-1].edited_end_sec - group[0].edited_start_sec
            if duration < min_moment_sec:
                continue
            if duration > max_moment_sec:
                group.pop()
                break
            fixed_group = _fix_dangling_group(
                group,
                sentences[group_start_index + len(group) :],
            )
            if fixed_group is None:
                continue
            fixed_duration = fixed_group[-1].edited_end_sec - fixed_group[0].edited_start_sec
            if fixed_duration < min_moment_sec:
                continue
            start = fixed_group[0].edited_start_sec
            end = fixed_group[-1].edited_end_sec
            key = (start, end)
            if key in seen:
                continue
            seen.add(key)
            text = " ".join(_sentence_text(item) for item in fixed_group)
            folded_text = _fold_token(text)
            if any(token in folded_text for token in folded_excludes):
                continue
            is_hook = start < hook_window_sec
            score, signals = _score_window(text, is_hook=is_hook)
            candidates.append(
                SmartCaptionMoment(
                    start_sec=start,
                    end_sec=end,
                    score=score,
                    is_hook=is_hook,
                    text=text,
                    signals=signals,
                )
            )
    return candidates


def _distance(first: SmartCaptionMoment, second: SmartCaptionMoment) -> float:
    if first.end_sec <= second.start_sec:
        return second.start_sec - first.end_sec
    if second.end_sec <= first.start_sec:
        return first.start_sec - second.end_sec
    return 0.0


def _has_close_moment(
    candidate: SmartCaptionMoment,
    moments: Sequence[SmartCaptionMoment],
    threshold: float,
) -> bool:
    candidate_start = candidate.start_sec
    candidate_end = candidate.end_sec
    for item in moments:
        if item.end_sec <= candidate_start:
            if candidate_start - item.end_sec < threshold:
                return True
        elif candidate_end <= item.start_sec:
            if item.start_sec - candidate_end < threshold:
                return True
        else:
            return True
    return False


@dataclass(frozen=True)
class _SmartBudget:
    auto_mode: bool
    rotation: tuple[str, ...]
    effective_max_moments: int
    target_moments: int | None
    effective_min_gap_sec: float
    effective_coverage_ratio: float
    coverage_cap: float
    resolved_exclude_terms: tuple[str, ...]
    blocked_windows: tuple[tuple[float, float], ...]
    soft_windows: tuple[tuple[float, float], ...]
    blocked_ends: tuple[float, ...]
    soft_ends: tuple[float, ...]
    combined_avoid: tuple[tuple[float, float], ...]
    combined_avoid_ends: tuple[float, ...]


def _merge_windows(
    windows: Sequence[tuple[float, float]],
) -> tuple[tuple[float, float], ...]:
    ordered = sorted(
        (float(start), float(end))
        for start, end in windows
        if end > start
    )
    merged: list[tuple[float, float]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return tuple(merged)


def _window_ends(
    windows: Sequence[tuple[float, float]],
) -> tuple[float, ...]:
    return tuple(window[1] for window in windows)


def _resolve_smart_budget(
    transcript: EditedTranscript,
    *,
    hook_window_sec: float,
    max_moments: int,
    max_coverage_ratio: float,
    min_gap_sec: float,
    min_moment_sec: float,
    max_moment_sec: float,
    style_rotation: Sequence[str],
    exclude_terms: Sequence[str] | None,
    blocked_windows: Sequence[tuple[float, float]],
    soft_windows: Sequence[tuple[float, float]],
    captions_per_minute: float | None,
    captions_window_sec: float,
    avoid_windows: Sequence[tuple[float, float]],
) -> _SmartBudget:
    if (
        not math.isfinite(float(hook_window_sec))
        or hook_window_sec < 0.0
        or not math.isfinite(float(max_coverage_ratio))
        or max_coverage_ratio < 0.0
        or not math.isfinite(float(min_gap_sec))
        or min_gap_sec < 0.0
        or not math.isfinite(float(min_moment_sec))
        or min_moment_sec <= 0.0
        or not math.isfinite(float(max_moment_sec))
        or max_moment_sec < min_moment_sec
        or not math.isfinite(float(captions_window_sec))
        or captions_window_sec <= 0.0
    ):
        raise ValueError("invalid_smart_params")
    if captions_per_minute is not None:
        captions_per_minute_value = float(captions_per_minute)
        if (
            not math.isfinite(captions_per_minute_value)
            or captions_per_minute_value < 0.0
        ):
            raise ValueError("invalid_smart_params")
    normalized_avoid_windows = tuple(
        (float(window[0]), float(window[1]))
        for window in avoid_windows
    )
    effective_blocked_windows = (
        tuple(blocked_windows) + normalized_avoid_windows
        if normalized_avoid_windows
        else blocked_windows
    )
    auto_mode = max_moments <= 0
    rotation = tuple(
        str(name) for name in style_rotation if str(name).strip()
    )
    if rotation:
        known_presets = set(PRESETS) | set(ELEGANT_PRESETS) | {"auto"}
        for rotation_name in rotation:
            if rotation_name not in known_presets:
                raise ValueError("unknown_caption_preset")
    if max_moments <= 0:
        effective_max_moments = max(
            6,
            min(28, int(transcript.edited_duration_sec // 35)),
        )
    else:
        effective_max_moments = max_moments
    target_moments: int | None = None
    effective_min_gap_sec = float(min_gap_sec)
    effective_coverage_ratio = float(max_coverage_ratio)
    if captions_per_minute is not None and captions_per_minute > 0:
        # Density target from the channel profile: a real target
        # the selection strives for (e.g. 4.0/min ~ 3 per 45 s),
        # not a hard cap -- auto budgets grow to reach it and the
        # gap relaxes so the cadence is physically reachable.
        target_moments = max(
            1,
            int(
                round(
                    float(transcript.edited_duration_sec)
                    / 60.0
                    * float(captions_per_minute)
                )
            ),
        )
        if max_moments <= 0:
            effective_max_moments = max(
                effective_max_moments,
                target_moments,
            )
        effective_min_gap_sec = min(
            float(min_gap_sec),
            max(
                3.0,
                (
                    float(transcript.edited_duration_sec)
                    / max(1, target_moments)
                )
                * 0.45,
            ),
        )
        if float(captions_per_minute) >= 3.5:
            effective_coverage_ratio = max(
                effective_coverage_ratio,
                0.55,
            )
    resolved_exclude_terms: tuple[str, ...] = (
        _DEFAULT_EXCLUDE_TERMS
        if exclude_terms is None
        else tuple(
            str(term) for term in exclude_terms if str(term).strip()
        )
    )
    coverage_cap = float(max_coverage_ratio)
    if auto_mode and coverage_cap > 0:
        coverage_cap = min(coverage_cap, 0.22)
    merged_blocked = _merge_windows(effective_blocked_windows)
    merged_soft = _merge_windows(soft_windows)
    combined_avoid = _merge_windows((*merged_blocked, *merged_soft))
    return _SmartBudget(
        auto_mode=auto_mode,
        rotation=rotation,
        effective_max_moments=effective_max_moments,
        target_moments=target_moments,
        effective_min_gap_sec=effective_min_gap_sec,
        effective_coverage_ratio=effective_coverage_ratio,
        coverage_cap=coverage_cap,
        resolved_exclude_terms=resolved_exclude_terms,
        blocked_windows=merged_blocked,
        soft_windows=merged_soft,
        blocked_ends=_window_ends(merged_blocked),
        soft_ends=_window_ends(merged_soft),
        combined_avoid=combined_avoid,
        combined_avoid_ends=_window_ends(combined_avoid),
    )


def _overlaps_windows(
    candidate: SmartCaptionMoment,
    windows: Sequence[tuple[float, float]],
    ends: Sequence[float] | None = None,
) -> bool:
    if not windows:
        return False
    if ends is None:
        windows = _merge_windows(windows)
        if not windows:
            return False
        window_ends = _window_ends(windows)
    else:
        window_ends = ends
    index = bisect_right(window_ends, candidate.start_sec)
    return (
        index < len(windows)
        and candidate.end_sec > windows[index][0]
    )


def _prepare_smart_candidates(
    transcript: EditedTranscript,
    *,
    hook_window_sec: float,
    min_moment_sec: float,
    max_moment_sec: float,
    budget: _SmartBudget,
    precomputed_candidates: Sequence[SmartCaptionMoment] | None = None,
) -> tuple[
    list[SmartCaptionMoment],
    list[SmartCaptionMoment],
    list[SmartCaptionMoment],
    dict[int, bool],
]:
    all_candidates = (
        list(precomputed_candidates)
        if precomputed_candidates is not None
        else _candidate_windows(
            transcript,
            hook_window_sec=hook_window_sec,
            min_moment_sec=min_moment_sec,
            max_moment_sec=max_moment_sec,
            exclude_terms=budget.resolved_exclude_terms,
        )
    )
    rigid_free = [
        item
        for item in all_candidates
        if not _overlaps_windows(
            item,
            budget.blocked_windows,
            budget.blocked_ends,
        )
    ]
    if budget.soft_windows:
        candidates = [
            item
            for item in rigid_free
            if not _overlaps_windows(
                item,
                budget.soft_windows,
                budget.soft_ends,
            )
        ]
    else:
        candidates = rigid_free
    complete_by_id = {
        id(item): _ends_complete_sentence(item.text)
        for item in all_candidates
    }
    complete_pool = [
        item for item in candidates if complete_by_id[id(item)]
    ]
    return all_candidates, candidates, complete_pool, complete_by_id


def _select_hook_moments(
    candidates: Sequence[SmartCaptionMoment],
    *,
    hook_window_sec: float,
    hook_preset: str,
    always_include_hook: bool,
    budget: _SmartBudget,
    complete_by_id: Mapping[int, bool],
) -> list[SmartCaptionMoment]:
    selected: list[SmartCaptionMoment] = []
    if not always_include_hook:
        return selected
    hook_candidates = [
        item for item in candidates if item.start_sec < hook_window_sec
    ]
    complete_hook_pool = [
        item
        for item in hook_candidates
        if complete_by_id[id(item)]
    ]
    # Completeness veto for hooks: an incomplete hook is rejected
    # only when a complete-sentence candidate overlaps the same
    # coverage window; distant incomplete hooks stay eligible
    # (and punctuation-free transcripts keep working).
    hooks = sorted(
        hook_candidates,
        key=lambda item: (
            not complete_by_id[id(item)],
            -item.score,
            item.start_sec,
        ),
    )
    hook_cap = min(2, budget.effective_max_moments)
    for candidate in hooks:
        if len(selected) >= hook_cap:
            break
        if not complete_by_id[id(candidate)] and any(
            _distance(candidate, complete) <= 0
            for complete in complete_hook_pool
        ):
            continue
        if any(_distance(candidate, item) <= 0 for item in selected):
            continue
        if selected:
            already_covers = any(
                item.start_sec < 23.0 and item.end_sec > 4.0
                for item in selected
            )
            if not already_covers and not (
                candidate.start_sec < 23.0 and candidate.end_sec > 4.0
            ):
                continue
        selected.append(
            candidate.model_copy(
                update={
                    "is_hook": True,
                    "preset": hook_preset,
                }
            )
        )
    return selected


def _select_body_moments(
    candidates: Sequence[SmartCaptionMoment],
    complete_pool: Sequence[SmartCaptionMoment],
    selected: Sequence[SmartCaptionMoment],
    *,
    hook_window_sec: float,
    duration: float,
    body_preset: str,
    budget: _SmartBudget,
    complete_by_id: Mapping[int, bool],
) -> tuple[list[SmartCaptionMoment], int]:
    result = list(selected)
    selected_duration = sum(
        item.end_sec - item.start_sec for item in result
    )
    body_complete_pool = [
        item for item in complete_pool if item.start_sec >= hook_window_sec
    ]
    body = sorted(
        (
            item
            for item in candidates
            if item.start_sec >= hook_window_sec
        ),
        key=lambda item: (
            not complete_by_id[id(item)],
            -item.score,
            item.start_sec,
        ),
    )
    body_index = 0
    for candidate in body:
        if len(result) >= budget.effective_max_moments:
            break
        if not complete_by_id[id(candidate)] and any(
            _distance(candidate, complete)
            < budget.effective_min_gap_sec
            for complete in body_complete_pool
        ):
            # A complete-sentence candidate exists in this coverage
            # window: never fall back to the truncated fragment.
            continue
        if _has_close_moment(
            candidate,
            result,
            budget.effective_min_gap_sec,
        ):
            continue
        if duration > 60.0:
            projected = (
                selected_duration
                + candidate.end_sec
                - candidate.start_sec
            ) / duration
            if projected > budget.coverage_cap:
                continue
        selected_preset = (
            budget.rotation[body_index % len(budget.rotation)]
            if budget.rotation
            else body_preset
        )
        if budget.rotation:
            body_index += 1
        result.append(
            candidate.model_copy(update={"preset": selected_preset})
        )
        selected_duration += candidate.end_sec - candidate.start_sec
    return result, body_index


def _fill_density_target_moments(
    selected: Sequence[SmartCaptionMoment],
    *,
    candidates: Sequence[SmartCaptionMoment],
    complete_pool: Sequence[SmartCaptionMoment],
    hook_window_sec: float,
    duration: float,
    body_preset: str,
    body_index: int,
    budget: _SmartBudget,
    complete_by_id: Mapping[int, bool],
) -> tuple[list[SmartCaptionMoment], int]:
    result = list(selected)
    selected_duration = sum(
        item.end_sec - item.start_sec for item in result
    )
    target_moments = budget.target_moments
    if target_moments is None or len(result) >= int(
        round(target_moments * 0.85)
    ):
        return result, body_index
    body_complete_pool = [
        item for item in complete_pool if item.start_sec >= hook_window_sec
    ]
    fill_pool = body_complete_pool or [
        item for item in candidates if item.start_sec >= hook_window_sec
    ]
    fill_sorted = sorted(
        fill_pool,
        key=lambda item: (
            not complete_by_id[id(item)],
            -item.score,
            item.start_sec,
        ),
    )
    selected_starts = {
        (item.start_sec, item.end_sec) for item in result
    }
    for candidate in fill_sorted:
        if len(result) >= target_moments:
            break
        if (candidate.start_sec, candidate.end_sec) in selected_starts:
            continue
        if _has_close_moment(
            candidate,
            result,
            budget.effective_min_gap_sec,
        ):
            continue
        if duration > 60.0:
            projected = (
                selected_duration
                + candidate.end_sec
                - candidate.start_sec
            ) / duration
            if projected > budget.effective_coverage_ratio:
                continue
        selected_preset = (
            budget.rotation[body_index % len(budget.rotation)]
            if budget.rotation
            else body_preset
        )
        if budget.rotation:
            body_index += 1
        result.append(
            candidate.model_copy(update={"preset": selected_preset})
        )
        selected_starts.add((candidate.start_sec, candidate.end_sec))
        selected_duration += candidate.end_sec - candidate.start_sec
    return result, body_index


def _fill_auto_coverage_moments(
    selected: Sequence[SmartCaptionMoment],
    *,
    all_candidates: Sequence[SmartCaptionMoment],
    duration: float,
    body_preset: str,
    body_index: int,
    budget: _SmartBudget,
    complete_by_id: Mapping[int, bool],
) -> list[SmartCaptionMoment]:
    result = list(selected)
    if not budget.auto_mode:
        return result
    total_duration = float(duration)
    if total_duration <= 0:
        return result
    selected_duration = sum(
        item.end_sec - item.start_sec for item in result
    )
    min_coverage = min(0.12, budget.coverage_cap)
    target_coverage = min(0.16, budget.coverage_cap)
    free_pool = [
        item
        for item in all_candidates
        if not _overlaps_windows(
            item,
            budget.combined_avoid,
            budget.combined_avoid_ends,
        )
    ]
    selected_keys = {
        (item.start_sec, item.end_sec) for item in result
    }

    def _coverage() -> float:
        return selected_duration / total_duration

    if _coverage() < min_coverage:
        fill_pool = sorted(
            (
                item
                for item in free_pool
                if (item.start_sec, item.end_sec) not in selected_keys
            ),
            key=lambda item: (
                not complete_by_id[id(item)],
                -item.score,
                item.start_sec,
            ),
        )
        gap_floor = min(6.0, budget.effective_min_gap_sec)
        gap_steps: list[float] = []
        current_gap = budget.effective_min_gap_sec
        while current_gap > gap_floor + 1e-9:
            gap_steps.append(current_gap)
            current_gap = max(gap_floor, current_gap * 0.6)
        if not gap_steps or abs(gap_steps[-1] - gap_floor) > 1e-9:
            gap_steps.append(gap_floor)
        for gap_limit in gap_steps:
            if _coverage() >= target_coverage:
                break
            for candidate in fill_pool:
                if _coverage() >= target_coverage:
                    break
                key = (candidate.start_sec, candidate.end_sec)
                if key in selected_keys:
                    continue
                if _has_close_moment(
                    candidate,
                    result,
                    gap_limit - 1e-9,
                ):
                    continue
                projected = (
                    selected_duration
                    + candidate.end_sec
                    - candidate.start_sec
                ) / total_duration
                if projected > budget.coverage_cap + 1e-9:
                    continue
                selected_preset = (
                    budget.rotation[body_index % len(budget.rotation)]
                    if budget.rotation
                    else body_preset
                )
                if budget.rotation:
                    body_index += 1
                result.append(
                    candidate.model_copy(update={"preset": selected_preset})
                )
                selected_keys.add(key)
                selected_duration += (
                    candidate.end_sec - candidate.start_sec
                )
    return result


def select_smart_caption_ranges(
    transcript: EditedTranscript,
    *,
    hook_window_sec: float = 30.0,
    max_moments: int = 8,
    max_coverage_ratio: float = 0.28,
    min_gap_sec: float = 18.0,
    min_moment_sec: float = 2.2,
    max_moment_sec: float = 8.5,
    always_include_hook: bool = True,
    hook_preset: str = "",
    body_preset: str = "",
    style_rotation: Sequence[str] = (),
    exclude_terms: Sequence[str] | None = None,
    blocked_windows: Sequence[tuple[float, float]] = (),
    soft_windows: Sequence[tuple[float, float]] = (),
    captions_per_minute: float | None = None,
    captions_window_sec: float = 60.0,
    avoid_windows: Sequence[tuple[float, float]] = (),
    precomputed_candidates: Sequence[SmartCaptionMoment] | None = None,
) -> list[SmartCaptionMoment]:
    budget = _resolve_smart_budget(
        transcript,
        hook_window_sec=hook_window_sec, max_moments=max_moments,
        max_coverage_ratio=max_coverage_ratio, min_gap_sec=min_gap_sec,
        min_moment_sec=min_moment_sec, max_moment_sec=max_moment_sec,
        style_rotation=style_rotation, exclude_terms=exclude_terms,
        blocked_windows=blocked_windows, soft_windows=soft_windows,
        captions_per_minute=captions_per_minute,
        captions_window_sec=captions_window_sec,
        avoid_windows=avoid_windows,
    )
    (
        all_candidates,
        candidates,
        complete_pool,
        complete_by_id,
    ) = _prepare_smart_candidates(
        transcript,
        hook_window_sec=hook_window_sec,
        min_moment_sec=min_moment_sec,
        max_moment_sec=max_moment_sec,
        budget=budget,
        precomputed_candidates=precomputed_candidates,
    )
    duration = transcript.edited_duration_sec
    selected = _select_hook_moments(
        candidates,
        hook_window_sec=hook_window_sec,
        hook_preset=hook_preset,
        always_include_hook=always_include_hook,
        budget=budget,
        complete_by_id=complete_by_id,
    )
    selected, body_index = _select_body_moments(
        candidates, complete_pool, selected,
        hook_window_sec=hook_window_sec, duration=duration,
        body_preset=body_preset, budget=budget,
        complete_by_id=complete_by_id,
    )
    selected, body_index = _fill_density_target_moments(
        selected, candidates=candidates, complete_pool=complete_pool,
        hook_window_sec=hook_window_sec, duration=duration,
        body_preset=body_preset, body_index=body_index, budget=budget,
        complete_by_id=complete_by_id,
    )
    selected = _fill_auto_coverage_moments(
        selected, all_candidates=all_candidates, duration=duration,
        body_preset=body_preset, body_index=body_index, budget=budget,
        complete_by_id=complete_by_id,
    )
    return sorted(selected, key=lambda item: item.start_sec)


def select_smart_moments(
    transcript: EditedTranscript,
    *,
    avoid_windows: Sequence[tuple[float, float]] = (),
    **kwargs: Any,
) -> list[SmartCaptionMoment]:
    """Compatibility alias accepting explicit ``avoid_windows``."""
    blocked = tuple(kwargs.pop("blocked_windows", ()))
    return select_smart_caption_ranges(
        transcript,
        blocked_windows=(*blocked, *tuple(avoid_windows)),
        **kwargs,
    )
