"""Deterministic viral-hook window suggestion for Shorts."""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence

from vf_core.contracts import EditedSentence, EditedTranscript
from vf_core.scene_map import SceneMap
from vf_core.transcript import fold_text

from .models import ShortHookCandidate, ShortLayout

_NUMBER_RE = re.compile(r"\d")

_UPPER_RE = re.compile(r"\b[A-Z]{2,}\b")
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
    "surpreendente",
}
_SCREEN_TERMS = {
    "tela",
    "screen",
    "código",
    "codigo",
    "code",
    "dados",
    "grafico",
    "gráfico",
    "chart",
    "planilha",
    "terminal",
    "software",
    "app",
    "site",
    "número",
    "numero",
}
_CTA_PATTERNS = (
    "deixa o like",
    "deixe o like",
    "se inscreve",
    "inscreva-se",
    "ativa o sininho",
    "seja membro",
    "membro do canal",
    "compartilha",
    "comenta aqui",
    "clica no link",
)
_FOLDED_CTA_PATTERNS = tuple(
    fold_text(pattern).casefold() for pattern in _CTA_PATTERNS
)
_CTA_PENALTY = 2.5
_SCREEN_OPEN_FACE_BONUS = 0.35
_SCREEN_OPEN_WINDOW_SEC = 2.5
MIN_SCREEN_RECORDING_RATIO = 0.10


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


_PREPOSITIONAL_STARTERS = frozenset(
    {
        "com",
        "para",
        "de",
        "em",
        "por",
        "sobre",
        "no",
        "na",
        "do",
        "da",
    }
)
_CONTINUATION_STARTERS = frozenset({"que", "mas", "porque", "entao"})


def _fold_token(token: str) -> str:
    return fold_text(token).strip('.,;:!?()[]{}"' + chr(0x2026))


def _is_prepositional_fragment(text: str) -> bool:
    tokens = [tok for tok in map(_fold_token, text.split()) if tok]
    return 1 <= len(tokens) <= 3 and tokens[0] in _PREPOSITIONAL_STARTERS


def _starts_with_continuation(text: str) -> bool:
    tokens = text.split()
    return bool(tokens) and (_fold_token(tokens[0]) in _CONTINUATION_STARTERS)


def _ends_with_dangling_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    return _fold_token(tokens[-1]) in _DANGLING_END_TOKENS


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(word.word for word in sentence.words)


def _score_window(
    text: str,
    *,
    start_sec: float,
) -> tuple[float, list[str], bool]:
    score = 1.0
    signals: list[str] = []
    if start_sec < 30.0:
        score += 1.0
        signals.append("hook_first_30s")
    if _NUMBER_RE.search(text):
        score += 2.0
        signals.append("metric_or_number")
    if "?" in text or "!" in text:
        score += 1.5
        signals.append("question_or_emphasis")
    tokens = {token.casefold().strip(".,;:!?()[]{}\"'") for token in text.split()}
    if tokens.intersection(_EDITORIAL_TERMS):
        score += 1.5
        signals.append("editorial_turn")
    screen = bool(tokens.intersection(_SCREEN_TERMS))
    if screen or _UPPER_RE.search(text):
        score += 1.0
        signals.append("tech_or_entity")
    folded_text = fold_text(text).casefold()
    if any(pattern in folded_text for pattern in _FOLDED_CTA_PATTERNS):
        score -= _CTA_PENALTY
        signals.append("cta_penalty")
    return score, signals, screen


_IndexedSegment = tuple[float, float, bool, bool, bool, int]


class _SceneIndex:
    def __init__(self, scene_map: SceneMap) -> None:
        indexed: list[_IndexedSegment] = [
            (
                float(segment.start_sec),
                float(segment.end_sec),
                bool(segment.has_face),
                bool(segment.in_corner),
                bool(segment.is_screen_recording),
                index,
            )
            for index, segment in enumerate(scene_map.segments)
        ]
        self._is_sorted = all(
            indexed[index][0] <= indexed[index + 1][0]
            for index in range(len(indexed) - 1)
        )
        self._segments = sorted(indexed, key=lambda item: item[0])
        self._starts = [item[0] for item in self._segments]
        prefix_max_end: list[float] = []
        max_end = float("-inf")
        for _start, end, _face, _pip, _screen, _index in self._segments:
            if end > max_end:
                max_end = end
            prefix_max_end.append(max_end)
        self._prefix_max_end = prefix_max_end

    def _overlap_bounds(self, start_sec: float, end_sec: float) -> tuple[int, int]:
        if not self._segments or end_sec <= start_sec:
            return 0, 0
        right = bisect_left(self._starts, end_sec)
        left = bisect_right(self._prefix_max_end, start_sec)
        if left >= right:
            return 0, 0
        return left, right

    def scene_ratios(
        self,
        start_sec: float,
        end_sec: float,
    ) -> tuple[float, float, float]:
        total = max(0.0, end_sec - start_sec)
        if total <= 0:
            return 0.0, 0.0, 0.0
        if not (math.isfinite(start_sec) and math.isfinite(end_sec)):
            return 0.0, 0.0, 0.0
        left, right = self._overlap_bounds(start_sec, end_sec)
        if left >= right:
            return 0.0, 0.0, 0.0
        face = pip = screen = 0.0
        if self._is_sorted:
            ordered = self._segments
            indices = range(left, right)
        else:
            ordered = sorted(
                self._segments[left:right],
                key=lambda item: item[5],
            )
            indices = range(len(ordered))
        for index in indices:
            seg_start, seg_end, has_face, in_corner, is_screen, _orig = ordered[index]
            overlap = min(end_sec, seg_end) - max(start_sec, seg_start)
            if overlap <= 0:
                continue
            if has_face:
                face += overlap
            if in_corner:
                pip += overlap
            if is_screen:
                screen += overlap
        return (
            min(1.0, max(0.0, round(face / total, 6))),
            min(1.0, max(0.0, round(pip / total, 6))),
            min(1.0, max(0.0, round(screen / total, 6))),
        )

    def opens_with_face(self, start_sec: float, end_sec: float) -> bool:
        if not (math.isfinite(start_sec) and math.isfinite(end_sec)):
            return False
        left, right = self._overlap_bounds(start_sec, end_sec)
        for index in range(left, right):
            seg_start, seg_end, has_face, _in_corner, _is_screen, _orig = (
                self._segments[index]
            )
            if has_face and min(end_sec, seg_end) > max(start_sec, seg_start):
                return True
        return False


def _scene_ratios(
    scene_map: SceneMap,
    start_sec: float,
    end_sec: float,
) -> tuple[float, float, float]:
    """Overlap-weighted (face, PiP-corner, screen) ratios."""
    return _SceneIndex(scene_map).scene_ratios(start_sec, end_sec)


def window_screen_recording_ratio(
    scene_map: SceneMap | None,
    start_sec: float,
    end_sec: float,
) -> float:
    """Return the overlap-weighted screen-recording ratio for a window."""
    if scene_map is None:
        return 0.0
    return float(_scene_ratios(scene_map, start_sec, end_sec)[2])


def has_real_screen_recording(
    scene_map: SceneMap | None,
    start_sec: float,
    end_sec: float,
    *,
    min_ratio: float = 0.0,
) -> bool:
    """Whether the window has real screen-recording evidence."""
    if scene_map is None:
        return False
    ratio = window_screen_recording_ratio(scene_map, start_sec, end_sec)
    if min_ratio > 0.0:
        return ratio > min_ratio
    return ratio > 0.0


def _candidate(
    *,
    start_sec: float,
    end_sec: float,
    text: str,
    scene_map: SceneMap | None = None,
    scene_index: _SceneIndex | None = None,
) -> ShortHookCandidate:
    score, signals, screen = _score_window(text, start_sec=start_sec)
    layout: ShortLayout = "screen_speaker_split" if screen else "full_face"
    ratios: tuple[float, float, float] | None = None
    framing_warning = ""
    index = scene_index
    if index is None and scene_map is not None:
        index = _SceneIndex(scene_map)
    if index is not None:
        ratios = index.scene_ratios(start_sec, end_sec)
        _face_ratio, pip_ratio, screen_ratio = ratios
        if pip_ratio > 0.0:
            score -= 1.0 + 3.0 * pip_ratio
            signals.append("pip_corner_penalty")
            framing_warning = "pip_corner_risk_avoid_full_face_or_split"
        if screen_ratio >= 0.5:
            layout = "screen_speaker_split"
        if layout == "screen_speaker_split":
            open_end = min(end_sec, start_sec + _SCREEN_OPEN_WINDOW_SEC)
            if index.opens_with_face(start_sec, open_end):
                score += _SCREEN_OPEN_FACE_BONUS
                signals.append("screen_open_face_bonus")
    return ShortHookCandidate(
        start_sec=start_sec,
        end_sec=end_sec,
        duration_sec=end_sec - start_sec,
        score=score,
        text=text,
        recommended_layout=layout,
        signals=signals,
        has_face_ratio=ratios[0] if ratios else None,
        pip_corner_ratio=ratios[1] if ratios else None,
        screen_recording_ratio=ratios[2] if ratios else None,
        framing_warning=framing_warning,
    )


def _normalize_exclude_windows(
    exclude_windows: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    normalized: list[tuple[float, float]] = []
    for raw in exclude_windows or ():
        try:
            start, end = float(raw[0]), float(raw[1])
        except (TypeError, ValueError, IndexError):
            continue
        if (
            math.isfinite(start)
            and math.isfinite(end)
            and start >= 0.0
            and end > start
        ):
            normalized.append((start, end))
    return sorted(normalized)


def _exclude_overlap_ratio(
    candidate: ShortHookCandidate,
    windows: Sequence[tuple[float, float]],
) -> float:
    duration = max(1e-9, float(candidate.end_sec - candidate.start_sec))
    total = 0.0
    for start, end in windows:
        overlap = max(
            0.0,
            min(candidate.end_sec, end) - max(candidate.start_sec, start),
        )
        total += overlap
    return total / duration


def _windows_violate_separation(
    a_start: float,
    a_end: float,
    b_start: float,
    b_end: float,
    separation: float,
) -> bool:
    if a_start < b_end and a_end > b_start:
        return True
    if separation > 0:
        if a_start >= b_end and a_start - b_end < separation:
            return True
        if b_start >= a_end and b_start - a_end < separation:
            return True
    return False


def _select_hooks_with_exclusions(
    ranked: Sequence[ShortHookCandidate],
    *,
    max_hooks: int,
    excluded: Sequence[tuple[float, float]],
    effective_separation: float,
    fits: Callable[
        [ShortHookCandidate, list[ShortHookCandidate], float],
        bool,
    ],
) -> list[ShortHookCandidate]:
    selected: list[ShortHookCandidate] = []
    blocked = list(excluded)
    selection_sep = max(float(effective_separation), 10.0)
    for candidate in ranked:
        if len(selected) >= max_hooks:
            break
        if not fits(candidate, selected, selection_sep):
            continue
        if any(
            _windows_violate_separation(
                candidate.start_sec,
                candidate.end_sec,
                win_start,
                win_end,
                selection_sep,
            )
            for win_start, win_end in blocked
        ):
            continue
        selected.append(candidate)
        blocked.append((candidate.start_sec, candidate.end_sec))
    if len(selected) < max_hooks:
        for candidate in ranked:
            if len(selected) >= max_hooks:
                break
            if any(
                item.start_sec == candidate.start_sec
                and item.end_sec == candidate.end_sec
                for item in selected
            ):
                continue
            if not fits(candidate, selected, 0.0):
                continue
            if any(
                _windows_violate_separation(
                    candidate.start_sec,
                    candidate.end_sec,
                    win_start,
                    win_end,
                    0.0,
                )
                for win_start, win_end in blocked
            ):
                continue
            selected.append(candidate)
            blocked.append((candidate.start_sec, candidate.end_sec))
    if len(selected) < max_hooks:
        remaining = [
            candidate
            for candidate in ranked
            if not any(
                item.start_sec == candidate.start_sec
                and item.end_sec == candidate.end_sec
                for item in selected
            )
        ]
        remaining.sort(
            key=lambda candidate: (
                _exclude_overlap_ratio(
                    candidate,
                    [
                        *excluded,
                        *(
                            (item.start_sec, item.end_sec)
                            for item in selected
                        ),
                    ],
                ),
                -candidate.score,
                candidate.start_sec,
            )
        )
        for candidate in remaining:
            if len(selected) >= max_hooks:
                break
            selected.append(candidate)
    return sorted(selected, key=lambda item: item.start_sec)


def _fits(
    candidate: ShortHookCandidate,
    chosen_list: list[ShortHookCandidate],
    separation: float,
) -> bool:
    return not any(
        _windows_violate_separation(
            candidate.start_sec,
            candidate.end_sec,
            chosen.start_sec,
            chosen.end_sec,
            separation,
        )
        for chosen in chosen_list
    )


def _collect_hook_candidates(
    sentences: Sequence[EditedSentence],
    *,
    duration: float,
    effective_min: float,
    max_duration_sec: float,
    scene_map: SceneMap | None,
) -> list[ShortHookCandidate]:
    sent_texts = [_sentence_text(sentence) for sentence in sentences]
    sent_dangling = [_ends_with_dangling_token(text) for text in sent_texts]
    sent_prep_frag = [_is_prepositional_fragment(text) for text in sent_texts]
    sent_starts_cont = [_starts_with_continuation(text) for text in sent_texts]
    sent_has_tokens = [bool(text.split()) for text in sent_texts]
    scene_index = _SceneIndex(scene_map) if scene_map is not None else None
    if duration < effective_min:
        if duration < 8.0:
            return []
        kept = list(sentences)
        kept_texts = list(sent_texts)
        while len(kept) > 1 and (
            _ends_with_dangling_token(" ".join(kept_texts))
            or _is_prepositional_fragment(kept_texts[-1])
        ):
            kept.pop()
            kept_texts.pop()
        while len(kept) > 1 and _starts_with_continuation(kept_texts[0]):
            kept.pop(0)
            kept_texts.pop(0)
        if not kept:
            return []
        if float(kept[-1].edited_end_sec) <= 0.0:
            return []
        text = " ".join(kept_texts)
        return [
            _candidate(
                start_sec=0.0,
                end_sec=float(kept[-1].edited_end_sec),
                text=text,
                scene_map=scene_map,
                scene_index=scene_index,
            )
        ]
    candidates: list[ShortHookCandidate] = []
    seen: set[tuple[float, float]] = set()
    for start_index, _first in enumerate(sentences):
        if sent_starts_cont[start_index]:
            continue
        group_texts: list[str] = []
        group_start = float(sentences[start_index].edited_start_sec)
        for end_index in range(start_index, len(sentences)):
            sentence = sentences[end_index]
            if group_texts:
                candidate_duration = (
                    sentence.edited_end_sec - sentences[start_index].edited_start_sec
                )
                if candidate_duration > max_duration_sec:
                    break
            group_texts.append(sent_texts[end_index])
            end_sec = float(sentence.edited_end_sec)
            if end_sec - group_start < effective_min:
                continue
            text = " ".join(group_texts)
            if sent_has_tokens[end_index]:
                if sent_dangling[end_index]:
                    continue
            elif _ends_with_dangling_token(text):
                continue
            if sent_prep_frag[end_index]:
                continue
            key = (group_start, end_sec)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                _candidate(
                    start_sec=group_start,
                    end_sec=end_sec,
                    text=text,
                    scene_map=scene_map,
                    scene_index=scene_index,
                )
            )
    return candidates


def suggest_short_hooks(
    transcript: EditedTranscript,
    *,
    max_hooks: int = 5,
    min_duration_sec: float = 25.0,
    max_duration_sec: float = 55.0,
    min_separation_sec: float = 15.0,
    scene_map: SceneMap | None = None,
    exclude_windows: Sequence[tuple[float, float]] = (),
) -> list[ShortHookCandidate]:
    """Suggest non-overlapping viral hook windows of whole sentences."""
    if (
        not math.isfinite(min_duration_sec)
        or not math.isfinite(max_duration_sec)
        or min_duration_sec <= 0
        or max_duration_sec < min_duration_sec
    ):
        raise ValueError("invalid_hook_duration_bounds")
    if not math.isfinite(min_separation_sec) or min_separation_sec < 0.0:
        raise ValueError("invalid_hook_separation")
    if max_hooks <= 0:
        return []
    duration = float(transcript.edited_duration_sec)
    effective_min = float(min_duration_sec)
    if duration < 90.0 and max_hooks >= 3 and duration >= 8.0:
        effective_min = min(
            float(min_duration_sec),
            max(12.0, duration / 3.0),
            float(max_duration_sec),
        )
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    candidates = _collect_hook_candidates(
        sentences,
        duration=duration,
        effective_min=effective_min,
        max_duration_sec=max_duration_sec,
        scene_map=scene_map,
    )
    ranked = sorted(
        candidates,
        key=lambda item: (-item.score, item.start_sec),
    )
    # Separation is only enforced on long videos; short ones cannot
    # spare the timeline. Fall back to plain non-overlap only when
    # spaced candidates cannot fill ``max_hooks``.
    effective_separation = (
        float(min_separation_sec) if duration >= 180.0 and min_separation_sec > 0 else 0.0
    )
    normalized_excluded = _normalize_exclude_windows(exclude_windows)
    if normalized_excluded:
        return _select_hooks_with_exclusions(
            ranked,
            max_hooks=max_hooks,
            excluded=normalized_excluded,
            effective_separation=effective_separation,
            fits=_fits,
        )
    selected: list[ShortHookCandidate] = []
    for candidate in ranked:
        if len(selected) >= max_hooks:
            break
        if _fits(candidate, selected, effective_separation):
            selected.append(candidate)
    if len(selected) < max_hooks and effective_separation > 0:
        selected_ids = {id(item) for item in selected}
        for candidate in ranked:
            if len(selected) >= max_hooks:
                break
            if id(candidate) in selected_ids:
                continue
            if _fits(candidate, selected, 0.0):
                selected.append(candidate)
    return sorted(selected, key=lambda item: item.start_sec)


select_short_hooks = suggest_short_hooks
