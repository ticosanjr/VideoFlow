"""Deterministic first-seconds and smart caption range selection."""

from __future__ import annotations

import re
from collections.abc import Sequence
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


def _fold_token(token: str) -> str:
    return fold_text(token).strip(".,;:!?()[]{}\"'…")


def _ends_with_dangling_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    return _fold_token(tokens[-1]) in _DANGLING_END_TOKENS


def _ends_with_blocked_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    last = tokens[-1].rstrip()
    if last.endswith(("...", "\u2026", ",", ":", ";")):
        return True
    return _fold_token(last) in _DANGLING_END_TOKENS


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
    return sentence.text.strip() or " ".join(
        word.word for word in sentence.words
    )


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
    tokens = {
        token.casefold().strip(".,;:!?()[]{}\"'")
        for token in text.split()
    }
    if tokens.intersection(_EDITORIAL_TERMS):
        score += 1.5
        signals.append("editorial_turn")
    if (
        tokens.intersection(_TECH_TERMS)
        or _UPPER_RE.search(text)
    ):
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
    if first_seconds <= 0:
        raise ValueError("invalid_first_seconds")
    selected = [
        sentence
        for sentence in transcript.sentences
        if sentence.edited_start_sec < first_seconds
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
    candidates: list[SmartCaptionMoment] = []
    seen: set[tuple[float, float]] = set()
    for start_index in range(len(sentences)):
        group: list[EditedSentence] = []
        for sentence in sentences[start_index:]:
            if group:
                candidate_duration = (
                    sentence.edited_end_sec
                    - group[0].edited_start_sec
                )
                if candidate_duration > max_moment_sec:
                    break
            group.append(sentence)
            if len(group) == 1 and _starts_mid_sentence(
                sentences, start_index
            ):
                # Retreat one sentence so the moment starts complete.
                # If that sentence is itself a continuation start, skip
                # this start index entirely (advance to the next
                # complete phrase); overflow likewise skips.
                if _starts_mid_sentence(sentences, start_index - 1):
                    break
                group = [sentences[start_index - 1], *group]
                if (
                    group[-1].edited_end_sec - group[0].edited_start_sec
                    > max_moment_sec
                ):
                    break
            duration = (
                group[-1].edited_end_sec - group[0].edited_start_sec
            )
            if duration < min_moment_sec:
                continue
            if duration > max_moment_sec:
                group.pop()
                break
            fixed_group = _fix_dangling_group(
                group,
                sentences[start_index + len(group) :],
            )
            if fixed_group is None:
                continue
            fixed_duration = (
                fixed_group[-1].edited_end_sec
                - fixed_group[0].edited_start_sec
            )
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
            if any(
                _fold_token(term) in folded_text
                for term in exclude_terms
                if _fold_token(term)
            ):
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
) -> list[SmartCaptionMoment]:
    if avoid_windows:
        blocked_windows = tuple(blocked_windows) + tuple(
            tuple(window)  # type: ignore[arg-type]
            for window in avoid_windows
        )
    auto_mode = max_moments <= 0
    rotation = [str(name) for name in style_rotation if str(name).strip()]
    if rotation:
        known_presets = (
            set(PRESETS) | set(ELEGANT_PRESETS) | {"auto"}
        )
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
                effective_max_moments, target_moments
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
                effective_coverage_ratio, 0.55
            )
    resolved_exclude_terms: tuple[str, ...] = (
        _DEFAULT_EXCLUDE_TERMS
        if exclude_terms is None
        else tuple(str(term) for term in exclude_terms if str(term).strip())
    )
    all_candidates = _candidate_windows(
        transcript,
        hook_window_sec=hook_window_sec,
        min_moment_sec=min_moment_sec,
        max_moment_sec=max_moment_sec,
        exclude_terms=resolved_exclude_terms,
    )
    coverage_cap = float(max_coverage_ratio)
    if auto_mode and coverage_cap > 0:
        coverage_cap = min(coverage_cap, 0.22)

    def _overlaps(
        candidate: SmartCaptionMoment,
        windows: Sequence[tuple[float, float]],
    ) -> bool:
        return any(
            candidate.start_sec < w_end
            and candidate.end_sec > w_start
            for w_start, w_end in windows
        )

    rigid_free = [
        item
        for item in all_candidates
        if not _overlaps(item, blocked_windows)
    ]
    if soft_windows:
        candidates = [
            item
            for item in rigid_free
            if not _overlaps(item, soft_windows)
        ]
    else:
        candidates = rigid_free
    complete_pool = [
        item for item in candidates if _ends_complete_sentence(item.text)
    ]
    selected: list[SmartCaptionMoment] = []
    if always_include_hook:
        hook_candidates = [
            item for item in candidates if item.start_sec < hook_window_sec
        ]
        complete_hook_pool = [
            item
            for item in hook_candidates
            if _ends_complete_sentence(item.text)
        ]
        # Completeness veto for hooks: an incomplete hook is rejected
        # only when a complete-sentence candidate overlaps the same
        # coverage window; distant incomplete hooks stay eligible
        # (and punctuation-free transcripts keep working).
        hooks = sorted(
            hook_candidates,
            key=lambda item: (
                not _ends_complete_sentence(item.text),
                -item.score,
                item.start_sec,
            ),
        )
        hook_cap = min(2, effective_max_moments)
        for candidate in hooks:
            if len(selected) >= hook_cap:
                break
            if not _ends_complete_sentence(candidate.text) and any(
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
                    candidate.start_sec < 23.0
                    and candidate.end_sec > 4.0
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
            not _ends_complete_sentence(item.text),
            -item.score,
            item.start_sec,
        ),
    )
    duration = transcript.edited_duration_sec
    body_index = 0
    for candidate in body:
        if len(selected) >= effective_max_moments:
            break
        if not _ends_complete_sentence(candidate.text) and any(
            _distance(candidate, complete) < effective_min_gap_sec
            for complete in body_complete_pool
        ):
            # A complete-sentence candidate exists in this coverage
            # window: never fall back to the truncated fragment.
            continue
        if any(
            _distance(candidate, item) < effective_min_gap_sec
            for item in selected
        ):
            continue
        if duration > 60.0:
            projected = (
                sum(item.end_sec - item.start_sec for item in selected)
                + candidate.end_sec
                - candidate.start_sec
            ) / duration
            if projected > coverage_cap:
                continue
        selected_preset = (
            rotation[body_index % len(rotation)]
            if rotation
            else body_preset
        )
        if rotation:
            body_index += 1
        selected.append(
            candidate.model_copy(update={"preset": selected_preset})
        )
    if (
        target_moments is not None
        and len(selected) < int(round(target_moments * 0.85))
    ):
        fill_pool = body_complete_pool or [
            item
            for item in candidates
            if item.start_sec >= hook_window_sec
        ]
        fill_sorted = sorted(
            fill_pool,
            key=lambda item: (-item.score, item.start_sec),
        )
        selected_starts = {
            (item.start_sec, item.end_sec) for item in selected
        }
        for candidate in fill_sorted:
            if len(selected) >= target_moments:
                break
            if (candidate.start_sec, candidate.end_sec) in selected_starts:
                continue
            if any(
                _distance(candidate, item) < effective_min_gap_sec
                for item in selected
            ):
                continue
            if duration > 60.0:
                projected = (
                    sum(
                        item.end_sec - item.start_sec
                        for item in selected
                    )
                    + candidate.end_sec
                    - candidate.start_sec
                ) / duration
                if projected > effective_coverage_ratio:
                    continue
            selected_preset = (
                rotation[body_index % len(rotation)]
                if rotation
                else body_preset
            )
            if rotation:
                body_index += 1
            selected.append(
                candidate.model_copy(
                    update={"preset": selected_preset}
                )
            )
            selected_starts.add(
                (candidate.start_sec, candidate.end_sec)
            )
    if auto_mode:
        total_duration = float(transcript.edited_duration_sec)
        if total_duration > 0:
            min_coverage = min(0.12, coverage_cap)
            target_coverage = min(0.16, coverage_cap)
            avoid_windows = [*blocked_windows, *soft_windows]
            free_pool = [
                item
                for item in all_candidates
                if not _overlaps(item, avoid_windows)
            ]
            selected_keys = {
                (item.start_sec, item.end_sec) for item in selected
            }

            def _coverage() -> float:
                return sum(
                    item.end_sec - item.start_sec for item in selected
                ) / total_duration

            if _coverage() < min_coverage:
                fill_pool = sorted(
                    (
                        item
                        for item in free_pool
                        if (item.start_sec, item.end_sec)
                        not in selected_keys
                    ),
                    key=lambda item: (
                        not _ends_complete_sentence(item.text),
                        -item.score,
                        item.start_sec,
                    ),
                )
                gap_floor = min(6.0, effective_min_gap_sec)
                gap_steps: list[float] = []
                current_gap = effective_min_gap_sec
                while current_gap > gap_floor + 1e-9:
                    gap_steps.append(current_gap)
                    current_gap = max(
                        gap_floor, current_gap * 0.6
                    )
                if (
                    not gap_steps
                    or abs(gap_steps[-1] - gap_floor) > 1e-9
                ):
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
                        if any(
                            _distance(candidate, item)
                            < gap_limit - 1e-9
                            for item in selected
                        ):
                            continue
                        projected = _coverage() + (
                            candidate.end_sec - candidate.start_sec
                        ) / total_duration
                        if projected > coverage_cap + 1e-9:
                            continue
                        selected_preset = (
                            rotation[body_index % len(rotation)]
                            if rotation
                            else body_preset
                        )
                        if rotation:
                            body_index += 1
                        selected.append(
                            candidate.model_copy(
                                update={"preset": selected_preset}
                            )
                        )
                        selected_keys.add(key)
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
