"""Deterministic viral-hook window suggestion for Shorts."""

from __future__ import annotations

import re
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
_CTA_PENALTY = 2.5
_SCREEN_OPEN_FACE_BONUS = 0.35
_SCREEN_OPEN_WINDOW_SEC = 2.5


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
    if any(fold_text(pattern).casefold() in folded_text for pattern in _CTA_PATTERNS):
        score -= _CTA_PENALTY
        signals.append("cta_penalty")
    return score, signals, screen


def _scene_ratios(
    scene_map: SceneMap,
    start_sec: float,
    end_sec: float,
) -> tuple[float, float, float]:
    """Overlap-weighted (face, PiP-corner, screen) ratios."""
    total = max(0.0, end_sec - start_sec)
    if total <= 0:
        return 0.0, 0.0, 0.0
    face = pip = screen = 0.0
    for segment in scene_map.segments:
        overlap = max(
            0.0,
            min(end_sec, float(segment.end_sec)) - max(start_sec, float(segment.start_sec)),
        )
        if overlap <= 0:
            continue
        if segment.has_face:
            face += overlap
        if segment.in_corner:
            pip += overlap
        if segment.is_screen_recording:
            screen += overlap
    return (
        min(1.0, max(0.0, round(face / total, 6))),
        min(1.0, max(0.0, round(pip / total, 6))),
        min(1.0, max(0.0, round(screen / total, 6))),
    )


def _candidate(
    *,
    start_sec: float,
    end_sec: float,
    text: str,
    scene_map: SceneMap | None = None,
) -> ShortHookCandidate:
    score, signals, screen = _score_window(text, start_sec=start_sec)
    layout: ShortLayout = "screen_speaker_split" if screen else "full_face"
    ratios: tuple[float, float, float] | None = None
    framing_warning = ""
    if scene_map is not None:
        ratios = _scene_ratios(scene_map, start_sec, end_sec)
        _face_ratio, pip_ratio, screen_ratio = ratios
        if pip_ratio > 0.0:
            score -= 1.0 + 3.0 * pip_ratio
            signals.append("pip_corner_penalty")
            framing_warning = "pip_corner_risk_avoid_full_face_or_split"
        if screen_ratio >= 0.5:
            layout = "screen_speaker_split"
        if layout == "screen_speaker_split":
            open_end = min(end_sec, start_sec + _SCREEN_OPEN_WINDOW_SEC)
            opens_with_face = any(
                segment.has_face
                and min(open_end, float(segment.end_sec)) > max(start_sec, float(segment.start_sec))
                for segment in scene_map.segments
            )
            if opens_with_face:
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
        if start >= 0.0 and end > start:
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
        blocked_ok = True
        for win_start, win_end in blocked:
            if (
                candidate.start_sec < win_end
                and candidate.end_sec > win_start
            ):
                blocked_ok = False
                break
            if (
                candidate.end_sec <= win_start
                and win_start - candidate.end_sec < selection_sep
            ):
                blocked_ok = False
                break
            if (
                win_end <= candidate.start_sec
                and candidate.start_sec - win_end < selection_sep
            ):
                blocked_ok = False
                break
        if not blocked_ok:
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
                candidate.start_sec < win_end
                and candidate.end_sec > win_start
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
    if max_hooks <= 0:
        return []
    if min_duration_sec <= 0 or max_duration_sec < min_duration_sec:
        raise ValueError("invalid_hook_duration_bounds")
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
    if duration < effective_min:
        if duration < 8.0:
            return []
        kept = list(sentences)
        while len(kept) > 1 and (
            _ends_with_dangling_token(" ".join(_sentence_text(item) for item in kept))
            or _is_prepositional_fragment(_sentence_text(kept[-1]))
        ):
            kept.pop()
        while len(kept) > 1 and _starts_with_continuation(_sentence_text(kept[0])):
            kept.pop(0)
        if not kept:
            return []
        text = " ".join(_sentence_text(item) for item in kept)
        return [
            _candidate(
                start_sec=0.0,
                end_sec=float(kept[-1].edited_end_sec),
                text=text,
                scene_map=scene_map,
            )
        ]
    candidates: list[ShortHookCandidate] = []
    seen: set[tuple[float, float]] = set()
    for start_index, _first in enumerate(sentences):
        group: list[EditedSentence] = []
        for sentence in sentences[start_index:]:
            if group:
                candidate_duration = sentence.edited_end_sec - group[0].edited_start_sec
                if candidate_duration > max_duration_sec:
                    break
            group.append(sentence)
            start_sec = float(group[0].edited_start_sec)
            end_sec = float(group[-1].edited_end_sec)
            if end_sec - start_sec < effective_min:
                continue
            text = " ".join(_sentence_text(item) for item in group)
            if _ends_with_dangling_token(text):
                continue
            if _is_prepositional_fragment(_sentence_text(group[-1])):
                continue
            if _starts_with_continuation(_sentence_text(group[0])):
                continue
            key = (start_sec, end_sec)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                _candidate(
                    start_sec=start_sec,
                    end_sec=end_sec,
                    text=text,
                    scene_map=scene_map,
                )
            )
    ranked = sorted(
        candidates,
        key=lambda item: (-item.score, item.start_sec),
    )

    def _fits(
        candidate: ShortHookCandidate,
        chosen_list: list[ShortHookCandidate],
        separation: float,
    ) -> bool:
        for chosen in chosen_list:
            if candidate.start_sec < chosen.end_sec and candidate.end_sec > chosen.start_sec:
                return False
            if separation > 0:
                if (
                    candidate.start_sec >= chosen.end_sec
                    and candidate.start_sec - chosen.end_sec < separation
                ):
                    return False
                if (
                    chosen.start_sec >= candidate.end_sec
                    and chosen.start_sec - candidate.end_sec < separation
                ):
                    return False
        return True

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
