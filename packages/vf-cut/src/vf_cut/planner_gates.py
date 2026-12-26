"""Editorial gates, repetition detectors and drop warnings."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher
from typing import Literal

import numpy as np
from vf_core.decup_guards import detect_phrase_repetitions

from . import asr
from .acoustic import find_valley_midpoint
from .models import (
    SAMPLE_RATE,
    AtomicClip,
    BrokenContinuityWarning,
    ClipTrim,
    DestructiveDropWarning,
    DiscardRange,
    ResidualRepetition,
    ReviewFlag,
    Word,
)
from .planner_trims import (
    _DANGLING_ARTICLES,
    _RESTART_SPLIT_RE,
    _STOPWORDS,
    _TRAILING_PREPOSITIONS,
    _clip_text_tokens,
    _ensure_trim_force,
    _find_internal_restart_span,
    _normalize_tokens,
)

DROP_COVERAGE_WINDOW_SEC = 90.0
AUTO_DROP_MIN_UNIQUE_CONTENT = 4
AUTO_DROP_MIN_COVERAGE = 0.70

_PARALLEL_RHETORICAL_MARKERS = frozenset(
    {
        "cada",
        "tanto",
        "tanta",
        "tantos",
        "tantas",
        "seja",
        "sejam",
        "todo",
        "toda",
        "todos",
        "todas",
        "outro",
        "outra",
        "outros",
        "outras",
        "nao",
        "nunca",
        "sem",
        "nem",
        "so",
        "apenas",
    }
)
_SEAM_PREPOSITIONS = frozenset(
    {
        "em",
        "de",
        "para",
        "com",
        "por",
        "a",
        "ao",
        "aos",
        "da",
        "das",
        "do",
        "dos",
        "na",
        "nas",
        "no",
        "nos",
    }
)
_SEAM_ORPHAN_VERBS = frozenset(
    {
        "fazer",
        "faz",
        "fez",
        "fazendo",
        "usar",
        "usa",
        "usou",
        "usando",
        "comprar",
        "compra",
        "comprou",
        "comprando",
        "vender",
        "vende",
        "vendeu",
        "vendendo",
        "colocar",
        "coloca",
        "colocou",
        "colocando",
        "pegar",
        "pega",
        "pegou",
        "pegando",
        "deixar",
        "deixa",
        "deixou",
        "deixando",
        "querer",
        "quer",
        "queria",
        "querendo",
        "ver",
        "viu",
        "vendo",
        "dizer",
        "disse",
        "dizendo",
        "precisar",
        "precisa",
        "precisou",
        "precisando",
    }
)


_ORDINALS = frozenset(
    {
        "primeiro",
        "primeira",
        "segundo",
        "segunda",
        "terceiro",
        "terceira",
        "quarto",
        "quarta",
        "quinto",
        "quinta",
    }
)


_PT_NUMBER_WORDS = {
    "zero": "0",
    "um": "1",
    "uma": "1",
    "dois": "2",
    "duas": "2",
    "tres": "3",
    "quatro": "4",
    "cinco": "5",
    "seis": "6",
    "sete": "7",
    "oito": "8",
    "nove": "9",
    "dez": "10",
    "onze": "11",
    "doze": "12",
    "treze": "13",
    "catorze": "14",
    "quatorze": "14",
    "quinze": "15",
    "dezasseis": "16",
    "dezesseis": "16",
    "dezassete": "17",
    "dezessete": "17",
    "dezoito": "18",
    "dezanove": "19",
    "dezenove": "19",
    "vinte": "20",
    "trinta": "30",
    "quarenta": "40",
    "cinquenta": "50",
    "sessenta": "60",
    "setenta": "70",
    "oitenta": "80",
    "noventa": "90",
    "cem": "100",
    "cento": "100",
    "mil": "1000",
}


_PT_MONTHS = frozenset(
    {
        "janeiro",
        "fevereiro",
        "marco",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
    }
)


def _canonical_number_token(token: str) -> str:
    """Canonical decimal string for digit/number words, else the token."""
    text = str(token or "").strip()
    if not text:
        return text
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    if folded.isdigit():
        try:
            return str(int(folded))
        except ValueError:
            return folded
    mapped = _PT_NUMBER_WORDS.get(folded)
    return mapped if mapped is not None else text


def _clip_numbers_match(left: list[str], right: list[str]) -> bool:
    return _clip_number_tokens(left) == _clip_number_tokens(right)


def _clip_number_tokens(tokens: Sequence[str]) -> list[str]:
    numbers: list[str] = []
    for token in tokens:
        if token.isdigit():
            numbers.append(str(int(token)))
            continue
        if token in {"um", "uma"}:
            continue
        value = _PT_NUMBER_WORDS.get(token)
        if value is not None:
            numbers.append(value)
    return numbers


def _clip_numbers_subset(
    small_tokens: Sequence[str],
    large_tokens: Sequence[str],
) -> bool:
    return set(_clip_number_tokens(small_tokens)) <= set(_clip_number_tokens(large_tokens))


def _clip_ordinals_match(left: list[str], right: list[str]) -> bool:
    return {token for token in left if token in _ORDINALS} == {
        token for token in right if token in _ORDINALS
    }


def _is_content_token(token: str) -> bool:
    if len(token) >= 4 and token not in _STOPWORDS:
        return True
    return len(token) >= 2 and any(ch.isdigit() for ch in token) and token not in _STOPWORDS


def _tokens_match(left: str, right: str) -> bool:
    if left == right:
        return True
    canonical_left = _canonical_number_token(left)
    canonical_right = _canonical_number_token(right)
    if canonical_left.isdigit() and canonical_left == canonical_right:
        return True
    if len(left) >= 5 and len(right) >= 5:
        if left[:5] == right[:5]:
            return True
    return SequenceMatcher(None, left, right).ratio() >= 0.80


_ASR_RETAKE_CONTRACTIONS = {
    "pra": "para",
    "pro": "para",
    "pa": "para",
    "ta": "esta",
    "tava": "estava",
    "tamo": "estamos",
    "to": "estou",
    "tou": "estou",
    "ne": "nao",
    "ce": "voce",
    "vc": "voce",
    "cê": "voce",
}


def _normalized_retake_tokens(tokens: Sequence[str]) -> list[str]:
    return [_ASR_RETAKE_CONTRACTIONS.get(token, token) for token in tokens]


def _asr_fuzzy_retake_similarity(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> float:
    left = _normalized_retake_tokens(left_tokens)
    right = _normalized_retake_tokens(right_tokens)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    score = SequenceMatcher(
        None,
        " ".join(left),
        " ".join(right),
        autojunk=False,
    ).ratio()
    if len(left) == len(right):
        matched = sum(
            1
            for left_token, right_token in zip(left, right, strict=False)
            if _tokens_match(left_token, right_token)
        )
        score = max(score, matched / max(1, len(left)))
    return score


def _clip_content_tokens(tokens: Sequence[str]) -> list[str]:
    return [token for token in tokens if _is_content_token(token)]


def _ordered_match_count(small: Sequence[str], large: Sequence[str]) -> int:
    if not small:
        return 0
    max_window = max(len(small) * 2, len(small) + 2)
    best = 0
    for start in range(len(large)):
        window = large[start : start + max_window]
        small_index = 0
        matched = 0
        for token in window:
            if small_index < len(small) and _tokens_match(small[small_index], token):
                matched += 1
                small_index += 1
        best = max(best, matched)
    return best


def _containment_ratio(
    small_tokens: Sequence[str],
    large_tokens: Sequence[str],
) -> float:
    small_content = _clip_content_tokens(small_tokens)
    large_content = _clip_content_tokens(large_tokens)
    if not small_content:
        return 0.0
    matched = _ordered_match_count(small_content, large_content)
    return matched / len(small_content)


def _longest_common_run(
    left: Sequence[str],
    right: Sequence[str],
) -> tuple[int, int, int, int]:
    best_length = 0
    best_left = 0
    best_right = 0
    best_content = 0
    for left_index in range(len(left)):
        for right_index in range(len(right)):
            length = 0
            content = 0
            while (
                left_index + length < len(left)
                and right_index + length < len(right)
                and _tokens_match(
                    left[left_index + length],
                    right[right_index + length],
                )
            ):
                if _is_content_token(left[left_index + length]):
                    content += 1
                length += 1
            if length > best_length or (length == best_length and content > best_content):
                best_length = length
                best_left = left_index
                best_right = right_index
                best_content = content
    return best_length, best_left, best_right, best_content


def _word_index_for_token_index(
    clip: AtomicClip,
    token_index: int,
) -> int | None:
    if not clip.words:
        return None
    count = 0
    for word in clip.words:
        word_tokens = _normalize_tokens(word.text)
        if token_index < count + len(word_tokens):
            return word.index
        count += len(word_tokens)
    return clip.words[-1].index


def _containment_residuals(
    kept: Sequence[AtomicClip],
    confirmed: set[int],
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    for left_index, left in enumerate(kept):
        left_tokens = _clip_text_tokens(left.text)
        for right_index in range(
            left_index + 1,
            min(len(kept), left_index + 11),
        ):
            right = kept[right_index]
            if abs(right.start_sample - left.start_sample) > 90 * SAMPLE_RATE:
                break
            if left.clip_id in confirmed or right.clip_id in confirmed:
                continue
            right_tokens = _clip_text_tokens(right.text)
            if (
                2 <= len(left_tokens) <= 4
                and right_index - left_index <= 2
                and abs(right.start_sample - left.start_sample) <= 15 * SAMPLE_RATE
                and left_tokens == right_tokens[: len(left_tokens)]
            ):
                residuals.append(
                    ResidualRepetition(
                        kind="containment_retake",
                        sentence_ids=sorted([left.clip_id, right.clip_id]),
                        snippet=f"{left.text} | {right.text}",
                        similarity=1.0,
                        suggested_action={
                            "drop_clip_ids": [left.clip_id],
                        },
                    )
                )
                continue
            if (
                3 <= len(left_tokens) <= 4
                and right_index - left_index <= 2
                and abs(right.start_sample - left.start_sample) <= 15 * SAMPLE_RATE
                and any(token not in _STOPWORDS and len(token) >= 3 for token in left_tokens)
            ):
                matched_subsequence = False
                for offset in range(
                    0,
                    len(right_tokens) - len(left_tokens) + 1,
                ):
                    if right_tokens[offset : offset + len(left_tokens)] != left_tokens:
                        continue
                    residuals.append(
                        ResidualRepetition(
                            kind="containment_retake",
                            sentence_ids=sorted([left.clip_id, right.clip_id]),
                            snippet=f"{left.text} | {right.text}",
                            similarity=1.0,
                            suggested_action={
                                "drop_clip_ids": [left.clip_id],
                            },
                        )
                    )
                    matched_subsequence = True
                    break
                if matched_subsequence:
                    continue
            if (
                2 <= len(left_tokens) <= 4
                and right_index - left_index <= 2
                and abs(right.start_sample - left.start_sample) <= 15 * SAMPLE_RATE
            ):
                left_content = [
                    token for token in left_tokens if len(token) >= 5 and token not in _STOPWORDS
                ]
                if left_content:
                    right_head = right_tokens[:12]
                    matched = sum(
                        1
                        for token in left_tokens
                        if any(_tokens_match(token, candidate) for candidate in right_head)
                    )
                    ratio = matched / len(left_tokens)
                    if ratio >= 0.80:
                        residuals.append(
                            ResidualRepetition(
                                kind="containment_retake",
                                sentence_ids=sorted([left.clip_id, right.clip_id]),
                                snippet=f"{left.text} | {right.text}",
                                similarity=round(ratio, 3),
                                suggested_action={
                                    "drop_clip_ids": [left.clip_id],
                                },
                            )
                        )
                        continue
            left_content = _clip_content_tokens(left_tokens)
            if (
                len(left_tokens) >= 5
                and len(left_content) >= 2
                and abs(right.start_sample - left.start_sample) <= 20 * SAMPLE_RATE
            ):
                right_head = right_tokens[: len(left_tokens) + 3]
                matched = _ordered_match_count(
                    left_tokens,
                    right_head,
                )
                ratio = matched / len(left_tokens)
                if ratio >= 0.85:
                    residuals.append(
                        ResidualRepetition(
                            kind="containment_retake",
                            sentence_ids=sorted([left.clip_id, right.clip_id]),
                            snippet=f"{left.text} | {right.text}",
                            similarity=round(ratio, 3),
                            suggested_action={
                                "drop_clip_ids": [left.clip_id],
                            },
                        )
                    )
                    continue
            if not _clip_ordinals_match(left_tokens, right_tokens):
                continue
            if len(left_tokens) <= len(right_tokens):
                small, large = left, right
                small_tokens, large_tokens = left_tokens, right_tokens
            else:
                small, large = right, left
                small_tokens, large_tokens = right_tokens, left_tokens
            if not _clip_numbers_subset(small_tokens, large_tokens):
                continue
            if len(small_tokens) < 3:
                continue
            if len(_clip_content_tokens(small_tokens)) < 2:
                continue
            ratio = _containment_ratio(small_tokens, large_tokens)
            if ratio < 0.75:
                continue
            residuals.append(
                ResidualRepetition(
                    kind="containment_retake",
                    sentence_ids=sorted([small.clip_id, large.clip_id]),
                    snippet=f"{small.text} | {large.text}",
                    similarity=round(ratio, 3),
                    suggested_action={
                        "drop_clip_ids": [small.clip_id],
                    },
                )
            )
    by_id = {clip.clip_id: clip for clip in kept}
    annotated: list[ResidualRepetition] = []
    for residual in residuals:
        action = _annotate_keep_last_take_action(residual.suggested_action, by_id)
        if action != residual.suggested_action:
            residual = residual.model_copy(update={"suggested_action": action})
        annotated.append(residual)
    return annotated


def _fragmented_residuals(
    kept: Sequence[AtomicClip],
    confirmed: set[int],
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    for right_index, right in enumerate(kept):
        right_tokens = _clip_text_tokens(right.text)
        if len(right_tokens) < 12:
            continue
        first_index = max(0, right_index - 8)
        qualifying: list[tuple[int, float]] = []
        for index in range(first_index, right_index):
            candidate = kept[index]
            if candidate.clip_id in confirmed:
                continue
            if abs(right.start_sample - candidate.start_sample) > 75 * SAMPLE_RATE:
                continue
            candidate_tokens = _clip_text_tokens(candidate.text)
            if not _clip_numbers_subset(candidate_tokens, right_tokens):
                continue
            if not _clip_ordinals_match(candidate_tokens, right_tokens):
                continue
            ratio = _containment_ratio(candidate_tokens, right_tokens)
            if ratio >= 0.55:
                qualifying.append((index, ratio))
        if len(qualifying) < 2:
            continue
        group = kept[qualifying[0][0] : right_index]
        if not 2 <= len(group) <= 8:
            continue
        if any(clip.clip_id in confirmed for clip in group):
            continue
        ids = [clip.clip_id for clip in group] + [right.clip_id]
        similarity = sum(ratio for _, ratio in qualifying) / len(qualifying)
        residuals.append(
            ResidualRepetition(
                kind="fragmented_retake",
                sentence_ids=ids,
                snippet=" | ".join(clip.text for clip in [*group, right]),
                similarity=round(similarity, 3),
                suggested_action={
                    "drop_clip_ids": [clip.clip_id for clip in group],
                },
            )
        )
    return residuals


def _content_tail_head_match(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int] | None:
    left_window = list(left_tokens[-14:])
    right_window = list(right_tokens[:24])
    left_content = [
        (index, token) for index, token in enumerate(left_window) if _is_content_token(token)
    ]
    right_content = [
        (index, token) for index, token in enumerate(right_window) if _is_content_token(token)
    ]
    matched_positions: list[int] = []
    matched_tokens: set[str] = set()
    for index, token in left_content:
        if any(_tokens_match(token, candidate) for _, candidate in right_content):
            matched_positions.append(index)
            matched_tokens.add(token)
    if len(matched_tokens) < 3:
        ordered_matches: list[tuple[int, int]] = []
        right_cursor = 0
        for left_index, left_token in left_content:
            if len(left_token) < 5:
                continue
            for right_position in range(right_cursor, len(right_content)):
                right_index, right_token = right_content[right_position]
                if len(right_token) < 5:
                    continue
                if _tokens_match(left_token, right_token):
                    ordered_matches.append((left_index, right_index))
                    right_cursor = right_position + 1
                    break
        if len(ordered_matches) >= 2:
            matched_left = {item[0] for item in ordered_matches}
            matched_right = {item[1] for item in ordered_matches}
            phonetic_third = False
            for left_index, left_token in enumerate(left_window):
                if left_index in matched_left or len(left_token) < 4:
                    continue
                for right_index, right_token in enumerate(right_window):
                    if right_index in matched_right:
                        continue
                    if (
                        SequenceMatcher(
                            None,
                            left_token,
                            right_token,
                        ).ratio()
                        >= 0.58
                    ):
                        phonetic_third = True
                        break
                if phonetic_third:
                    break
            if len(ordered_matches) >= 3 or phonetic_third:
                first = min(item[0] for item in ordered_matches)
                absolute = len(left_tokens) - len(left_window) + first
                return absolute, len(ordered_matches)
        return None
    total_content = len({token for _, token in left_content})
    if not (len(matched_tokens) >= 4 or len(matched_tokens) / max(1, total_content) >= 0.65):
        return None
    first = min(matched_positions)
    absolute = len(left_tokens) - len(left_window) + first
    return absolute, len(matched_tokens)


def _edge_suffix_prefix_overlap(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int] | None:
    maximum = min(len(left_tokens), len(right_tokens), 14)
    for length in range(maximum, 1, -1):
        suffix = left_tokens[-length:]
        prefix = right_tokens[:length]
        if not all(
            _tokens_match(left_token, right_token)
            for left_token, right_token in zip(suffix, prefix, strict=False)
        ):
            continue
        if not any(_is_content_token(token) for token in suffix):
            continue
        return len(left_tokens) - length, length
    return None


def _boundary_residuals(
    kept: Sequence[AtomicClip],
    confirmed: set[int],
    *,
    rms_db_10ms: np.ndarray | None = None,
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    for index, left in enumerate(kept[:-1]):
        right = kept[index + 1]
        right_tokens = _clip_text_tokens(right.text)
        if len(right_tokens) <= 2 and index + 2 < len(kept):
            right = kept[index + 2]
            right_tokens = _clip_text_tokens(right.text)
        if left.clip_id in confirmed or right.clip_id in confirmed:
            continue
        if right.start_sample - left.end_sample > 90 * SAMPLE_RATE:
            continue
        left_tokens = _clip_text_tokens(left.text)
        if len(left_tokens) < 3 or len(right_tokens) < 3:
            continue
        if not _clip_ordinals_match(left_tokens, right_tokens):
            continue
        left_tail = left_tokens[-14:]
        right_head = right_tokens[:14]
        edge_left_numbers = _clip_number_tokens(left_tokens[-6:])
        edge_right_numbers = _clip_number_tokens(right_tokens[:6])
        head_right_numbers = _clip_number_tokens(right_tokens[:24])
        length, left_start, right_start, content = _longest_common_run(
            left_tail,
            right_head,
        )
        edge_two_token = length == 2 and left_start >= len(left_tail) - 6 and right_start == 0
        contiguous = (
            (
                (length >= 4 and content >= 2)
                or (length >= 3 and content == length)
                or edge_two_token
            )
            and len(left_tail) - (left_start + length) <= 3
            and right_start <= (4 if length == 2 else 3)
        )
        content_match = _content_tail_head_match(
            left_tokens,
            right_tokens,
        )
        edge_fallback: tuple[int, int] | None = None
        overlap_right_start = 0
        if contiguous:
            if edge_left_numbers != edge_right_numbers:
                full_left_numbers = set(_clip_number_tokens(left_tokens))
                full_right_numbers = set(_clip_number_tokens(right_tokens))
                if full_left_numbers != full_right_numbers:
                    continue
            absolute_left_start = len(left_tokens) - len(left_tail) + left_start
            overlap_length = length
            overlap_right_start = right_start
        else:
            if content_match is None:
                edge_fallback = _edge_suffix_prefix_overlap(left_tokens, right_tokens)
                if edge_fallback is None:
                    continue
                absolute_left_start, overlap_length = edge_fallback
                if edge_left_numbers != edge_right_numbers:
                    full_left_numbers = set(_clip_number_tokens(left_tokens))
                    full_right_numbers = set(_clip_number_tokens(right_tokens))
                    if full_left_numbers != full_right_numbers:
                        continue
            else:
                if (
                    edge_left_numbers
                    and head_right_numbers
                    and set(edge_left_numbers).isdisjoint(head_right_numbers)
                ):
                    continue
                absolute_left_start, overlap_length = content_match
                if overlap_length <= 2 and absolute_left_start > 0:
                    continue
        if (
            overlap_length == 1
            and 0 <= absolute_left_start < len(left_tokens)
            and left_tokens[absolute_left_start] in {"um", "uma", "o", "a"}
            and not re.search(r"[.!?]\s*$", left.text.strip())
        ):
            continue
        if absolute_left_start <= 0 or (
            edge_fallback is None and overlap_length >= 0.70 * len(left_tokens)
        ):
            action: dict[str, object] = {
                "drop_clip_ids": [left.clip_id],
            }
        else:
            word_index = _word_index_for_token_index(
                left,
                absolute_left_start,
            )
            expected = (
                next(
                    (word.text for word in left.words if word.index == word_index),
                    "",
                )
                if word_index is not None
                else ""
            )
            if not expected and left.words:
                _pos = min(
                    max(0, absolute_left_start),
                    len(left.words) - 1,
                )
                word_index = int(left.words[_pos].index)
                expected = left.words[_pos].text
            if word_index is None:
                action = {"drop_clip_ids": [left.clip_id]}
            else:
                action = {
                    "clip_id": left.clip_id,
                    "trim_end_before_word_index": word_index,
                    "expected_end_before_word": expected,
                }
        action = _ensure_trim_force(
            action,
            left,
            rms_db_10ms,
        )
        short_echo = next(
            (
                residual
                for residual in _short_boundary_echo_residuals(
                    [left, right],
                    confirmed,
                    rms_db_10ms=rms_db_10ms,
                )
                if residual.sentence_ids == [left.clip_id, right.clip_id]
            ),
            None,
        )
        if short_echo is not None and (overlap_length <= 2 or overlap_right_start > 0):
            boundary_signature = _trim_action_signature(action)
            short_validated = _validate_suggested_action(
                short_echo.suggested_action,
                {left.clip_id: left, right.clip_id: right},
            )
            if boundary_signature is not None and boundary_signature == _trim_action_signature(
                short_validated
            ):
                continue
        residuals.append(
            ResidualRepetition(
                kind="boundary_overlap",
                sentence_ids=[left.clip_id, right.clip_id],
                snippet=(
                    f"{' '.join(left_tokens[absolute_left_start:])} | {' '.join(right_tokens[:16])}"
                ),
                similarity=round(
                    overlap_length / max(1, min(len(left_tokens), len(right_tokens))),
                    3,
                ),
                suggested_action=action,
            )
        )
    return residuals


_ISOLATED_TRAILING_TOKENS = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "e",
        "mas",
        "que",
        "de",
        "do",
        "da",
        "em",
        "no",
        "na",
        "com",
        "se",
        "para",
        "por",
        "esse",
        "essa",
        "isso",
        "este",
        "esta",
        "ai",
    }
)


_CONTINUATION_STARTS = frozenset(
    {
        "essa",
        "esse",
        "isso",
        "este",
        "esta",
        "com",
        "para",
        "de",
        "que",
    }
)


_FINAL_PARTICLES = frozenset(
    {
        "ai",
        "ne",
        "ta",
        "o",
        "a",
        "quero",
    }
)


_LEADING_ARTICLES = frozenset(
    {
        "o",
        "a",
        "os",
        "as",
        "e",
        "de",
        "do",
        "da",
        "em",
        "no",
        "na",
        "um",
        "uma",
    }
)


_ANAPHORIC_STARTS = frozenset(
    {
        "ela",
        "elas",
        "ele",
        "eles",
        "isso",
        "esse",
        "essa",
        "esses",
        "essas",
    }
)


_DISCOURSE_ECHO_TAGS = frozenset({"ta", "ne", "entao", "viu", "certo", "ok"})


_DANGLING_CONNECTORS = frozenset({"a", "com", "de", "e", "o", "para", "que", "se"})


_DANGLING_BLOCKERS = frozenset({"a", "o", "as", "os", "de", "do", "da"})
_ABORT_CONTINUATION_JOINERS = _TRAILING_PREPOSITIONS | frozenset(
    {"e", "mas", "ou", "entao", "porque"}
)
_TRAILING_ELLIPSIS_JOINERS = _TRAILING_PREPOSITIONS | frozenset({"e", "mas", "ou", "que", "porque"})


_VALID_PT_TRAILING_SHORT = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "e",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "por",
        "com",
        "que",
        "se",
        "ou",
        "ao",
    }
)


_BOUNDARY_GUARD_TOKENS = frozenset(
    {
        "o",
        "a",
        "os",
        "as",
        "um",
        "uma",
        "e",
        "ou",
        "de",
        "do",
        "da",
        "em",
        "no",
        "na",
        "para",
        "pra",
        "com",
        "por",
        "que",
        "varias",
    }
)


_SPONSOR_KEYWORDS = (
    "patrocin",
    "apoiador",
    "apoiadora",
    "link na descricao",
    "cupom",
    "desconto",
    "hospedagem",
    "vps",
    "hostgator",
)


_INTERROGATIVE_FUNCTION_WORDS = frozenset(
    {
        "como",
        "quem",
        "qual",
        "quais",
        "quando",
        "onde",
        "porque",
        "entao",
        "mais",
        "mas",
        "para",
        "com",
        "sem",
        "todo",
        "toda",
        "todos",
        "todas",
        "muito",
        "cada",
    }
)


def _accent_token(text: str) -> str:
    tokens = re.findall(r"[^\W_]+", text.casefold())
    return tokens[0] if tokens else ""


def _phonetic_stumble(
    left_token: str,
    candidates: Sequence[str],
) -> int | None:
    if str(left_token or "").strip().endswith(("?", "!")):
        return None
    if candidates:
        right_first = _accent_token(str(candidates[0] or ""))
        if right_first in _INTERROGATIVE_FUNCTION_WORDS:
            return None
    left_values = _clip_text_tokens(left_token)
    if not left_values:
        return None
    left = left_values[0]
    if len(left) < 4:
        return None
    for index, candidate in enumerate(candidates[:2]):
        right_values = _clip_text_tokens(candidate)
        if not right_values:
            continue
        right = right_values[0]
        if len(right) < 4 or right == left:
            continue
        if left[:3] != right[:3]:
            continue
        if SequenceMatcher(None, left, right).ratio() >= 0.65:
            return index
    return None


def _with_prefer_trim_tail(
    action: dict[str, object],
    text: str,
    tokens: Sequence[str],
) -> dict[str, object]:
    if (
        text.strip().endswith(("...", "…"))
        and len(tokens) >= 8
        and len(_clip_content_tokens(tokens)) >= 4
    ):
        action["prefer_trim_tail"] = True
    return action


def _trim_end_action_for_token(
    clip: AtomicClip,
    token_index: int,
) -> dict[str, object] | None:
    if not clip.words:
        return None
    word_index = _word_index_for_token_index(clip, token_index)
    if word_index is None or word_index <= 0:
        return None
    expected = next(
        (word.text for word in clip.words if word.index == word_index),
        "",
    )
    return {
        "clip_id": clip.clip_id,
        "trim_end_before_word_index": word_index,
        "expected_end_before_word": expected,
    }


def _is_logical_clip_junction(
    clip: AtomicClip,
    next_clip: AtomicClip | None,
) -> bool:
    if next_clip is None:
        return False
    gap_sec = (next_clip.start_sample - clip.end_sample) / SAMPLE_RATE
    if gap_sec > 0.45:
        return False
    left_tokens = _clip_text_tokens(clip.text)
    right_tokens = _clip_text_tokens(next_clip.text)
    if not left_tokens or not right_tokens:
        return False
    left_ends_subordinator = left_tokens[-1] in {"porque", "quando", "entao"} or left_tokens[
        -2:
    ] == ["por", "isso"]
    if not left_ends_subordinator:
        return False
    right_starts_continuation = right_tokens[0] == "que" or right_tokens[:2] == ["a", "gente"]
    return right_starts_continuation


def _aborted_tail_residual(
    clip: AtomicClip,
    next_clip: AtomicClip | None,
    action: dict[str, object],
) -> ResidualRepetition:
    return ResidualRepetition(
        kind="aborted_clip",
        sentence_ids=(
            [clip.clip_id, next_clip.clip_id] if next_clip is not None else [clip.clip_id]
        ),
        snippet=clip.text,
        similarity=1.0,
        suggested_action=action,
    )


def _aborted_clip_residuals(
    kept: Sequence[AtomicClip],
    confirmed: set[int],
    *,
    all_clips: Sequence[AtomicClip] = (),
    dropped_ids: set[int] | None = None,
    rms_db_10ms: np.ndarray | None = None,
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    for index, clip in enumerate(kept):
        if clip.clip_id in confirmed:
            continue
        text = clip.text.strip()
        ellipsis = text.endswith(("...", "…"))
        tokens = _clip_text_tokens(text)
        if not tokens:
            continue
        next_clip = kept[index + 1] if index + 1 < len(kept) else None
        next_tokens = _clip_text_tokens(next_clip.text) if next_clip is not None else []
        next_gap_sec = (
            (next_clip.start_sample - clip.end_sample) / SAMPLE_RATE
            if next_clip is not None
            else None
        )
        if _is_logical_clip_junction(clip, next_clip):
            continue
        comma_abort = False
        if not ellipsis and text.endswith(",") and len(tokens) <= 3 and next_tokens:
            content = [token for token in tokens if len(token) >= 2 and token not in _STOPWORDS]
            comma_abort = any(token in next_tokens[:4] for token in content)
        dangling_article = False
        if (
            next_clip is not None
            and next_tokens
            and tokens[-1] in _DANGLING_BLOCKERS
            and (next_clip.text.lstrip()[:1].isupper() or next_tokens[0] in {"voce", "ele", "ela"})
        ):
            dropped = dropped_ids or set()
            dangling_article = any(
                candidate.clip_id in dropped
                and clip.start_sample < candidate.start_sample < next_clip.start_sample
                for candidate in all_clips
            )
        trailing_preposition = bool(
            ellipsis
            and len(tokens) >= 4
            and tokens[-1] in _TRAILING_PREPOSITIONS
            and not (next_tokens and next_tokens[0] == tokens[-1])
            and (
                next_clip is None
                or next_gap_sec is None
                or next_gap_sec >= 0.25
                or (next_tokens and next_tokens[0] in _ABORT_CONTINUATION_JOINERS)
            )
        )
        trailing_conjunction = bool(
            ellipsis
            and tokens[-1] in _TRAILING_ELLIPSIS_JOINERS
            and (
                next_clip is None
                or next_gap_sec is None
                or next_gap_sec >= 0.25
                or (next_tokens and next_tokens[0] in _ABORT_CONTINUATION_JOINERS)
            )
        )
        ellipsis_restart_index: int | None = None
        if ellipsis and next_clip is not None and len(tokens) >= 4 and next_tokens:
            if len(tokens) >= 2 and tokens[-2] == next_tokens[0]:
                ellipsis_restart_index = len(tokens) - 2
            elif tokens[-1] == next_tokens[0]:
                ellipsis_restart_index = len(tokens) - 1
        if not (ellipsis or comma_abort or dangling_article):
            continue
        repeated_start = False
        if next_tokens:
            tail = tokens[-2:]
            repeated_start = len(tail) >= 1 and all(
                left[:2] == right[:2]
                for left, right in zip(
                    tail,
                    next_tokens[: len(tail)],
                    strict=False,
                )
            )
        protected_trailing_short = (
            len(tokens) > 5 and ellipsis and tokens[-1] in _VALID_PT_TRAILING_SHORT
        )
        truncated = len(tokens) <= 5 or (len(tokens[-1]) <= 3 and not protected_trailing_short)
        if trailing_preposition:
            target_index = len(clip.words) - 1
            if target_index > 0 and _clip_text_tokens(clip.words[target_index].text) == [
                tokens[-1]
            ]:
                action: dict[str, object] = {
                    "clip_id": clip.clip_id,
                    "trim_end_before_word_index": clip.words[target_index].index,
                    "expected_end_before_word": clip.words[target_index].text,
                }
            else:
                action = {"drop_clip_ids": [clip.clip_id]}
            action = _ensure_trim_force(
                action,
                clip,
                rms_db_10ms,
            )
            action = _with_prefer_trim_tail(
                action,
                clip.text,
                tokens,
            )
            residuals.append(
                ResidualRepetition(
                    kind="aborted_clip",
                    sentence_ids=(
                        [clip.clip_id, next_clip.clip_id]
                        if next_clip is not None
                        else [clip.clip_id]
                    ),
                    snippet=clip.text,
                    similarity=1.0,
                    suggested_action=action,
                )
            )
            continue
        if trailing_conjunction:
            action = _trim_end_action_for_token(
                clip,
                len(tokens) - 1,
            )
            if action is not None:
                action = _ensure_trim_force(
                    action,
                    clip,
                    rms_db_10ms,
                )
                action = _with_prefer_trim_tail(
                    action,
                    clip.text,
                    tokens,
                )
                residuals.append(_aborted_tail_residual(clip, next_clip, action))
                continue
        if ellipsis_restart_index is not None:
            action = _trim_end_action_for_token(
                clip,
                ellipsis_restart_index,
            )
            if action is not None:
                action = _ensure_trim_force(
                    action,
                    clip,
                    rms_db_10ms,
                )
                action = _with_prefer_trim_tail(
                    action,
                    clip.text,
                    tokens,
                )
                residuals.append(_aborted_tail_residual(clip, next_clip, action))
                continue
        if not (comma_abort or truncated or repeated_start):
            continue
        content = _clip_content_tokens(tokens)
        if ellipsis and len(content) >= 5:
            action = _trim_end_action_for_token(
                clip,
                len(tokens) - 1,
            )
            if action is not None:
                action = _ensure_trim_force(
                    action,
                    clip,
                    rms_db_10ms,
                )
                action = _with_prefer_trim_tail(
                    action,
                    clip.text,
                    tokens,
                )
                residuals.append(_aborted_tail_residual(clip, next_clip, action))
                continue
        ids = [clip.clip_id]
        if next_clip is not None:
            ids.append(next_clip.clip_id)
        if dangling_article:
            word_index = _word_index_for_token_index(
                clip,
                len(tokens) - 1,
            )
            expected = (
                next(
                    (word.text for word in clip.words if word.index == word_index),
                    "",
                )
                if word_index is not None
                else ""
            )
            action: dict[str, object] = (
                {"drop_clip_ids": [clip.clip_id]}
                if word_index is None or word_index <= 0
                else {
                    "clip_id": clip.clip_id,
                    "trim_end_before_word_index": word_index,
                    "expected_end_before_word": expected,
                }
            )
        else:
            action = {"drop_clip_ids": [clip.clip_id]}
        action = _ensure_trim_force(
            action,
            clip,
            rms_db_10ms,
        )
        action = _with_prefer_trim_tail(
            action,
            clip.text,
            tokens,
        )
        residuals.append(
            ResidualRepetition(
                kind="aborted_clip",
                sentence_ids=ids,
                snippet=(f"{clip.text} | {next_clip.text}" if next_clip is not None else clip.text),
                similarity=1.0,
                suggested_action=action,
            )
        )
    return residuals


def _ends_with_isolated_token(text: str) -> bool:
    tokens = _clip_text_tokens(text)
    if not tokens or tokens[-1] not in _ISOLATED_TRAILING_TOKENS:
        return False
    stripped = text.strip()
    if stripped.endswith(("...", "…")):
        return True
    return bool(re.search(r"[,;:…]\s*[^\s,;:.!?]+\s*[.!?…]*$", stripped))


def _short_boundary_match(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int]:
    maximum = min(3, len(left_tokens), len(right_tokens))
    for length in range(maximum, 0, -1):
        window_start = max(0, len(left_tokens) - 6)
        for start in range(
            len(left_tokens) - length,
            window_start - 1,
            -1,
        ):
            if all(
                _tokens_match(left_tokens[start + offset], right_tokens[offset])
                for offset in range(length)
            ):
                anchored = start + length >= len(left_tokens) - 1
                full_prefix = start == 0 and length >= 2
                if anchored or full_prefix:
                    return length, start
    return 0, 0


def _content_prefix_match(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> tuple[int, int] | None:
    window_start = max(0, len(left_tokens) - 6)
    for length in (3, 2):
        if len(right_tokens) < length:
            continue
        for start in range(
            len(left_tokens) - length,
            window_start - 1,
            -1,
        ):
            if not all(
                _tokens_match(
                    left_tokens[start + offset],
                    right_tokens[offset],
                )
                for offset in range(length)
            ):
                continue
            if any(_is_content_token(left_tokens[start + offset]) for offset in range(length)):
                return start, length
    return None


def _match_has_internal_punctuation(
    left: AtomicClip,
    start: int,
    length: int,
) -> bool:
    first = _word_index_for_token_index(left, start)
    last = _word_index_for_token_index(left, start + length - 1)
    if first is None or last is None:
        return False
    return any(re.search(r"[,;:.!?]", word.text) for word in left.words[first : last + 1])


def _boundary_contrast_db(
    clip: AtomicClip,
    word_index: int,
    rms_db_10ms: np.ndarray | None,
    *,
    side: Literal["before", "after"],
) -> float:
    if rms_db_10ms is None or not clip.words:
        return 0.0
    if not 0 <= word_index < len(clip.words):
        return 0.0
    if side == "before":
        if word_index == 0:
            return 0.0
        start = clip.words[word_index - 1].end_sample
        end = clip.words[word_index].start_sample
    else:
        if word_index + 1 >= len(clip.words):
            return 0.0
        start = clip.words[word_index].end_sample
        end = clip.words[word_index + 1].start_sample
    if end <= start:
        return 0.0
    margin = int(round(0.050 * SAMPLE_RATE))
    window_start = max(0, start - margin)
    window_end = end + margin
    valley = find_valley_midpoint(
        rms_db_10ms,
        window_start / SAMPLE_RATE,
        window_end / SAMPLE_RATE,
        min_margin_sec=0.0,
    )
    return valley.contrast_db


def _right_start_trim_action(
    left: AtomicClip,
    right: AtomicClip,
    exact_edge: bool,
    rms_db_10ms: np.ndarray | None,
) -> dict[str, object] | None:
    if (
        not exact_edge
        or rms_db_10ms is None
        or not left.words
        or len(right.words) < 2
        or left.text.strip().endswith(("...", "…"))
    ):
        return None
    left_contrast = _boundary_contrast_db(
        left,
        len(left.words) - 1,
        rms_db_10ms,
        side="before",
    )
    right_contrast = _boundary_contrast_db(
        right,
        0,
        rms_db_10ms,
        side="after",
    )
    if right_contrast < left_contrast + 3.0:
        return None
    target = right.words[1]
    return {
        "clip_id": right.clip_id,
        "trim_start_at_word_index": target.index,
        "expected_start_word": target.text,
    }


def _max_single_clip_coverage(
    content: Sequence[str],
    kept: Sequence[AtomicClip],
    center_sample: int,
    *,
    radius_samples: int = int(DROP_COVERAGE_WINDOW_SEC * SAMPLE_RATE),
    exclude_id: int | None = None,
) -> float:
    if not content:
        return 0.0
    best = 0.0
    for other in kept:
        if other.clip_id == exclude_id:
            continue
        if abs(other.start_sample - center_sample) > radius_samples:
            continue
        other_tokens = _clip_text_tokens(other.text)
        matched = sum(
            any(_tokens_match(token, candidate) for candidate in other_tokens) for token in content
        )
        best = max(best, matched / len(content))
    return best


def _union_window_coverage(
    content: Sequence[str],
    kept: Sequence[AtomicClip],
    start_sample: int,
    end_sample: int,
    *,
    window_sec: float = DROP_COVERAGE_WINDOW_SEC,
    exclude_id: int | None = None,
) -> float:
    if not content:
        return 0.0
    window = int(round(window_sec * SAMPLE_RATE))
    union_tokens: list[str] = []
    for other in kept:
        if other.clip_id == exclude_id:
            continue
        if other.end_sample < start_sample - window:
            continue
        if other.start_sample > end_sample + window:
            continue
        union_tokens.extend(_clip_text_tokens(other.text))
    if not union_tokens:
        return 0.0
    matched = sum(
        any(_tokens_match(token, candidate) for candidate in union_tokens) for token in content
    )
    return matched / len(content)


def _local_window_coverage(
    content: Sequence[str],
    kept: Sequence[AtomicClip],
    start_sample: int,
    end_sample: int,
    *,
    window_sec: float = DROP_COVERAGE_WINDOW_SEC,
    max_adjacent: int = 2,
) -> float:
    if not content:
        return 0.0
    window = int(round(window_sec * SAMPLE_RATE))
    nearby = sorted(
        (
            clip
            for clip in kept
            if clip.end_sample >= start_sample - window and clip.start_sample <= end_sample + window
        ),
        key=lambda clip: clip.start_sample,
    )
    if not nearby:
        return 0.0
    best = 0.0
    for index in range(len(nearby)):
        for span in range(1, max_adjacent + 1):
            window_clips = nearby[index : index + span]
            if not window_clips:
                continue
            tokens = [token for clip in window_clips for token in _clip_text_tokens(clip.text)]
            if not tokens:
                continue
            matched = sum(
                any(_tokens_match(token, candidate) for candidate in tokens) for token in content
            )
            best = max(best, matched / len(content))
    return best


def _is_sponsor_text(text: str) -> bool:
    normalized = " ".join(_normalize_tokens(text))
    return any(keyword in normalized for keyword in _SPONSOR_KEYWORDS)


def _trim_start_inversions(
    kept: Sequence[AtomicClip],
    source_by_id: dict[int, AtomicClip],
    applied_trims: Sequence[ClipTrim],
    warned_ids: set[int],
) -> list[DestructiveDropWarning]:
    warnings: list[DestructiveDropWarning] = []
    ordered_kept = sorted(kept, key=lambda item: item.start_sample)
    kept_by_id = {clip.clip_id for clip in ordered_kept}
    for trim in applied_trims:
        if trim.clip_id in warned_ids:
            continue
        if trim.trim_start_at_word_index is None:
            continue
        if trim.trim_start_at_word_index <= 0:
            continue
        if trim.clip_id not in kept_by_id:
            continue
        source = source_by_id.get(trim.clip_id)
        if source is None or not source.words:
            continue
        removed_words = source.words[: trim.trim_start_at_word_index]
        if not removed_words:
            continue
        removed_tokens = [token for word in removed_words for token in _clip_text_tokens(word.text)]
        removed_content = _clip_content_tokens(removed_tokens)
        content_ok = len(removed_content) >= 2 or (
            len(removed_content) == 1 and len(removed_content[0]) >= 5 and len(removed_tokens) <= 3
        )
        if not content_ok:
            continue
        if (
            trim.trim_start_at_word_index <= 2
            and len(removed_content) == 1
            and len(removed_tokens) == 2
            and removed_tokens[1] in _DISCOURSE_ECHO_TAGS
        ):
            continue
        previous: AtomicClip | None = None
        for candidate in ordered_kept:
            if candidate.clip_id == trim.clip_id:
                continue
            if candidate.start_sample >= source.start_sample:
                continue
            if source.start_sample - candidate.start_sample > 30 * SAMPLE_RATE:
                continue
            previous = candidate
        if previous is None:
            continue
        previous_tokens = _clip_text_tokens(previous.text)
        containment = _containment_ratio(
            removed_tokens,
            previous_tokens,
        )
        matched = containment >= 0.55
        if not matched and previous_tokens:
            first_removed = removed_content[0]
            last_previous = previous_tokens[-1]
            matched = _tokens_match(
                last_previous,
                first_removed,
            ) or (
                _phonetic_stumble(
                    last_previous,
                    [first_removed],
                )
                is not None
            )
        if not matched:
            continue
        warned_ids.add(trim.clip_id)
        warnings.append(
            DestructiveDropWarning(
                clip_id=trim.clip_id,
                source_start_sec=source.start_sample / SAMPLE_RATE,
                source_end_sec=source.end_sample / SAMPLE_RATE,
                unique_content_words=len(removed_content),
                coverage_ratio=round(containment, 3),
                text=" ".join(word.text for word in removed_words),
                note=(
                    f"Inversão via trim_start em C{trim.clip_id}: "
                    f"restaure o início de C{trim.clip_id} e "
                    f"descarte/apare o take anterior C{previous.clip_id}."
                ),
            )
        )
    return warnings


def _earlier_complete_take_covers(
    earlier: AtomicClip,
    later: AtomicClip,
) -> bool:
    earlier_tokens = _clip_text_tokens(earlier.text)
    later_tokens = _clip_text_tokens(later.text)
    earlier_content = _clip_content_tokens(earlier_tokens)
    later_content = _clip_content_tokens(later_tokens)
    if not earlier_content or not later_content:
        return False
    if len(earlier_content) < 1.5 * len(later_content):
        return False
    containment = _containment_ratio(later_tokens, earlier_tokens)
    if containment < 0.85:
        return False
    terminal = bool(re.search(r"[.!?]\s*$", earlier.text.strip()))
    complete_clause = terminal or len(earlier_content) >= len(later_content) + 3
    return complete_clause


def _clip_is_aborted_take(clip: AtomicClip) -> bool:
    text = clip.text.strip()
    return bool(
        text.endswith(("...", "…"))
        or "ABORTED" in (clip.flags or ())
        or "RETAKE_CANDIDATE" in (clip.flags or ())
    )


def _aborted_covered_by_adjacent(
    clip: AtomicClip,
    kept: Sequence[AtomicClip],
) -> bool:
    if not _clip_is_aborted_take(clip):
        return False
    content = _clip_content_tokens(_clip_text_tokens(clip.text))
    if len(content) < 2:
        return False
    window = 30 * SAMPLE_RATE
    matched = 0
    for other in kept:
        if other.clip_id == clip.clip_id or other.kind != "speech":
            continue
        if other.start_sample <= clip.start_sample:
            continue
        gap = max(
            other.start_sample - clip.end_sample,
            clip.start_sample - other.end_sample,
            0,
        )
        if gap > window:
            continue
        other_content = _clip_content_tokens(_clip_text_tokens(other.text))
        if not other_content:
            continue
        ratio = _unordered_content_coverage(
            _clip_text_tokens(clip.text),
            _clip_text_tokens(other.text),
        )
        if ratio > matched:
            matched = ratio
    return matched >= 0.75


def _destructive_drop_warnings(
    clips: Sequence[AtomicClip],
    dropped_ids: set[int],
    kept_ids: set[int],
    confirm_drop_ids: set[int],
    *,
    applied_trims: Sequence[ClipTrim] = (),
    source_clips: Sequence[AtomicClip] | None = None,
    discard_ranges: Sequence[DiscardRange] = (),
) -> list[DestructiveDropWarning]:
    kept = [clip for clip in clips if clip.clip_id in kept_ids]
    source_by_id = {clip.clip_id: clip for clip in (source_clips or clips)}
    ordered = sorted(clips, key=lambda item: item.start_sample)
    confirmed_drop = set(confirm_drop_ids)
    eligible = {
        clip.clip_id: clip
        for clip in ordered
        if clip.clip_id in dropped_ids
        and clip.clip_id not in confirmed_drop
        and not any(flag in clip.flags for flag in ("HALLUCINATION", "FILLER"))
    }
    inversion_eligible = {
        clip.clip_id: clip
        for clip in ordered
        if clip.clip_id in dropped_ids
        and not any(flag in clip.flags for flag in ("HALLUCINATION", "FILLER"))
    }
    warnings: list[DestructiveDropWarning] = []
    warned_ids: set[int] = set()

    groups: list[list[AtomicClip]] = []
    current: list[AtomicClip] = []
    for clip in ordered:
        if clip.clip_id in eligible:
            current.append(clip)
        else:
            if len(current) >= 2:
                groups.append(current)
            current = []
    if len(current) >= 2:
        groups.append(current)

    for group in groups:
        if all(_aborted_covered_by_adjacent(clip, kept) for clip in group):
            continue
        content = [
            token for clip in group for token in _clip_content_tokens(_clip_text_tokens(clip.text))
        ]
        if len(content) < 8:
            continue
        coverage = _local_window_coverage(
            content,
            kept,
            group[0].start_sample,
            group[-1].end_sample,
            max_adjacent=3,
        )
        if coverage >= 0.45:
            continue
        ids = [clip.clip_id for clip in group]
        warned_ids.update(ids)
        warnings.append(
            DestructiveDropWarning(
                clip_id=ids[0],
                source_start_sec=group[0].start_sample / SAMPLE_RATE,
                source_end_sec=group[-1].end_sample / SAMPLE_RATE,
                unique_content_words=len(content),
                coverage_ratio=round(coverage, 3),
                text=" | ".join(clip.text for clip in group),
                note=(
                    f"Grupo consecutivo descartado {ids}: "
                    f"{len(content)} palavras de conteúdo; cobertura "
                    f"{coverage:.0%} na união dos clipes mantidos em "
                    "±90 s. Confirme em confirm_drop_clip_ids ou "
                    "restaure os clipes."
                ),
            )
        )

    for clip in ordered:
        if (
            clip.clip_id not in inversion_eligible
            or clip.clip_id in warned_ids
            or _aborted_covered_by_adjacent(clip, kept)
        ):
            continue
        clip_tokens = _clip_text_tokens(clip.text)
        content = _clip_content_tokens(clip_tokens)
        if len(clip_tokens) < 4 or len(content) < 2:
            continue
        inversion: tuple[float, AtomicClip] | None = None
        for previous in kept:
            if previous.start_sample >= clip.start_sample:
                continue
            if clip.start_sample - previous.start_sample > 90 * SAMPLE_RATE:
                continue
            previous_tokens = _clip_text_tokens(previous.text)
            previous_content = _clip_content_tokens(previous_tokens)
            if len(content) < len(previous_content) - 1:
                continue
            score = max(
                _containment_ratio(previous_tokens, clip_tokens),
                _containment_ratio(clip_tokens, previous_tokens),
                SequenceMatcher(
                    None,
                    previous_tokens,
                    clip_tokens,
                ).ratio(),
            )
            if score < 0.55:
                continue
            if inversion is None or score > inversion[0]:
                inversion = (score, previous)
        if inversion is None:
            continue
        score, previous = inversion
        warned_ids.add(clip.clip_id)
        if _earlier_complete_take_covers(previous, clip):
            continue
        warnings.append(
            DestructiveDropWarning(
                clip_id=clip.clip_id,
                source_start_sec=clip.start_sample / SAMPLE_RATE,
                source_end_sec=clip.end_sample / SAMPLE_RATE,
                unique_content_words=len(content),
                coverage_ratio=round(score, 3),
                text=clip.text,
                note=(
                    f"Inversão de take: C{clip.clip_id} é posterior a "
                    f"C{previous.clip_id}; mantenha C{clip.clip_id} e "
                    f"descarte C{previous.clip_id}."
                ),
            )
        )

    warnings.extend(
        _trim_start_inversions(
            kept,
            source_by_id,
            applied_trims,
            warned_ids,
        )
    )

    for current, following in zip(
        ordered,
        ordered[1:],
        strict=False,
    ):
        if current.clip_id not in dropped_ids:
            continue
        if current.clip_id in warned_ids:
            continue
        if any(flag in current.flags for flag in ("HALLUCINATION", "FILLER")):
            continue
        if following.clip_id not in kept_ids:
            continue
        following_tokens = _clip_text_tokens(following.text)
        if not following_tokens or following_tokens[0] not in _ANAPHORIC_STARTS:
            continue
        current_tokens = _clip_text_tokens(current.text)
        current_content = [token for token in current_tokens[:5] if _is_content_token(token)]
        if not current_content:
            continue
        previous_kept: set[str] = set()
        for other in reversed(ordered):
            if other.start_sample >= current.start_sample:
                continue
            if other.clip_id in kept_ids:
                previous_kept = set(_clip_text_tokens(other.text))
                break
        following_set = set(following_tokens)
        unseen = [
            token
            for token in current_content
            if not any(_tokens_match(token, candidate) for candidate in following_set)
            and not any(_tokens_match(token, candidate) for candidate in previous_kept)
        ]
        if not unseen:
            continue
        warned_ids.add(current.clip_id)
        warnings.append(
            DestructiveDropWarning(
                clip_id=current.clip_id,
                source_start_sec=current.start_sample / SAMPLE_RATE,
                source_end_sec=current.end_sample / SAMPLE_RATE,
                unique_content_words=len(current_content),
                coverage_ratio=0.0,
                text=current.text,
                note=(
                    "Sujeito apagado antes do pronome "
                    f"'{following_tokens[0]}' em C{following.clip_id}: "
                    f"C{current.clip_id} contém "
                    f"{', '.join(sorted(set(unseen)))}; restaure o "
                    "clipe ou remova a referência."
                ),
            )
        )

    for clip in ordered:
        if clip.clip_id not in eligible or clip.clip_id in warned_ids:
            continue
        if _aborted_covered_by_adjacent(clip, kept):
            continue
        tokens = _clip_text_tokens(clip.text)
        content = _clip_content_tokens(tokens)
        special = [
            _canonical_number_token(token)
            for token in tokens
            if (token.isdigit() and token not in {"0", "1"}) or token in _PT_MONTHS
        ]
        if special:
            nearby_tokens = {
                _canonical_number_token(token)
                for other in kept
                if abs(other.start_sample - clip.start_sample)
                <= DROP_COVERAGE_WINDOW_SEC * SAMPLE_RATE
                for token in _clip_text_tokens(other.text)
            }
            exclusive = [token for token in special if token not in nearby_tokens]
            if exclusive:
                clip_months = {token for token in tokens if token in _PT_MONTHS}
                if (
                    clip.text.strip().endswith(("...", "…"))
                    and len(content) < 5
                    and any(
                        abs(other.start_sample - clip.start_sample) <= 30 * SAMPLE_RATE
                        and any(
                            token in _PT_MONTHS and token not in clip_months
                            for token in _clip_text_tokens(other.text)
                        )
                        for other in kept
                    )
                ):
                    continue
                warned_ids.add(clip.clip_id)
                warnings.append(
                    DestructiveDropWarning(
                        clip_id=clip.clip_id,
                        source_start_sec=clip.start_sample / SAMPLE_RATE,
                        source_end_sec=clip.end_sample / SAMPLE_RATE,
                        unique_content_words=len(_clip_content_tokens(tokens)),
                        coverage_ratio=0.0,
                        text=clip.text,
                        note=(
                            "Contém dado numérico/data exclusivo "
                            f"({', '.join(sorted(set(exclusive)))}); "
                            "restaure ou aparar o clipe."
                        ),
                    )
                )
                continue
        coverage = _max_single_clip_coverage(
            content,
            kept,
            clip.start_sample,
            exclude_id=clip.clip_id,
        )
        duration = (clip.end_sample - clip.start_sample) / SAMPLE_RATE
        if len(content) < 5:
            if duration >= 1.5 and len(content) >= 3 and coverage == 0.0:
                warned_ids.add(clip.clip_id)
                warnings.append(
                    DestructiveDropWarning(
                        clip_id=clip.clip_id,
                        source_start_sec=clip.start_sample / SAMPLE_RATE,
                        source_end_sec=clip.end_sample / SAMPLE_RATE,
                        unique_content_words=len(content),
                        coverage_ratio=0.0,
                        text=clip.text,
                        note=(
                            "Clipe completo descartado sem cobertura em "
                            "nenhum trecho mantido; restaure ou confirme "
                            "se for digressão intencional."
                        ),
                    )
                )
            continue
        uncovered = len(content) - int(round(coverage * len(content)))
        if (coverage >= 0.45 and uncovered < 6) or (coverage < 0.45 and uncovered < 4):
            continue
        warned_ids.add(clip.clip_id)
        warnings.append(
            DestructiveDropWarning(
                clip_id=clip.clip_id,
                source_start_sec=clip.start_sample / SAMPLE_RATE,
                source_end_sec=clip.end_sample / SAMPLE_RATE,
                unique_content_words=len(content),
                coverage_ratio=round(coverage, 3),
                text=clip.text,
                note=(
                    f"Descarte manual de {len(content)} palavras de "
                    f"conteúdo; {uncovered} sem cobertura e cobertura "
                    f"{coverage:.0%} na união dos clipes mantidos em "
                    "±90 s. Confirme em confirm_drop_clip_ids ou "
                    "restaure o clipe."
                ),
            )
        )

    for trim in applied_trims:
        if trim.clip_id in warned_ids:
            continue
        source = source_by_id.get(trim.clip_id)
        if source is None or not source.words:
            continue
        if trim.clip_id in confirmed_drop and "ABORTED" not in source.flags:
            continue
        removed_words: list[Word] = []
        if trim.trim_start_at_word_index is not None:
            removed_words.extend(source.words[: trim.trim_start_at_word_index])
        if trim.trim_end_before_word_index is not None:
            removed_words.extend(source.words[trim.trim_end_before_word_index :])
        if not removed_words:
            continue
        content = _clip_content_tokens(
            [token for word in removed_words for token in _clip_text_tokens(word.text)]
        )
        if len(content) < 5:
            continue
        coverage = _max_single_clip_coverage(
            content,
            kept,
            source.start_sample,
            exclude_id=trim.clip_id,
        )
        removed_text = " ".join(word.text for word in removed_words)
        if coverage >= 0.25 or _is_sponsor_text(removed_text):
            continue
        warned_ids.add(trim.clip_id)
        warnings.append(
            DestructiveDropWarning(
                clip_id=trim.clip_id,
                source_start_sec=min(
                    source.start_sample,
                    removed_words[0].start_sample,
                )
                / SAMPLE_RATE,
                source_end_sec=max(
                    source.end_sample,
                    removed_words[-1].end_sample,
                )
                / SAMPLE_RATE,
                unique_content_words=len(content),
                coverage_ratio=round(coverage, 3),
                text=removed_text,
                note=(
                    f"Trim removeu {len(content)} palavras de conteúdo "
                    f"com cobertura máxima {coverage:.0%} em um clipe "
                    "mantido em ±90 s. Revise ou confirme o corte."
                ),
            )
        )

    for trim in applied_trims:
        source = source_by_id.get(trim.clip_id)
        if source is None or not source.words:
            continue
        for excision in trim.excise_ranges:
            removed_words = source.words[excision.start_word_index : excision.end_before_word_index]
            if not removed_words:
                continue
            content = _clip_content_tokens(
                [token for word in removed_words for token in _clip_text_tokens(word.text)]
            )
            if len(content) < 5:
                continue
            coverage = _max_single_clip_coverage(
                content,
                kept,
                source.start_sample,
            )
            removed_text = " ".join(word.text for word in removed_words)
            if coverage >= 0.25 or _is_sponsor_text(removed_text):
                continue
            warnings.append(
                DestructiveDropWarning(
                    clip_id=trim.clip_id,
                    source_start_sec=removed_words[0].start_sample / SAMPLE_RATE,
                    source_end_sec=removed_words[-1].end_sample / SAMPLE_RATE,
                    unique_content_words=len(content),
                    coverage_ratio=round(coverage, 3),
                    text=removed_text,
                    note=(
                        f"Excise removeu {len(content)} palavras de "
                        f"conteúdo com cobertura máxima {coverage:.0%} "
                        "em um clipe mantido em ±90 s. Revise ou "
                        "restaure o trecho."
                    ),
                )
            )

    range_clips = source_clips or clips
    for item in discard_ranges:
        range_start, range_end = item.to_samples()
        if range_end <= range_start:
            continue
        overlapping = [
            clip
            for clip in range_clips
            if any(
                word.end_sample > range_start and word.start_sample < range_end
                for word in clip.words
            )
        ]
        if not overlapping:
            continue
        removed_words = [
            word
            for clip in overlapping
            for word in clip.words
            if word.end_sample > range_start and word.start_sample < range_end
        ]
        content = _clip_content_tokens(
            [token for word in removed_words for token in _clip_text_tokens(word.text)]
        )
        if len(content) < 6:
            continue
        coverage = _max_single_clip_coverage(
            content,
            kept,
            range_start,
        )
        if coverage >= 0.45:
            continue
        warnings.append(
            DestructiveDropWarning(
                clip_id=overlapping[0].clip_id,
                source_start_sec=range_start / SAMPLE_RATE,
                source_end_sec=range_end / SAMPLE_RATE,
                unique_content_words=len(content),
                coverage_ratio=round(coverage, 3),
                text=" ".join(word.text for word in removed_words),
                note=(
                    f"Discard range removeu {len(content)} palavras de "
                    f"conteúdo com cobertura máxima {coverage:.0%} em "
                    "um clipe mantido em ±90 s. Revise ou restaure o "
                    "trecho."
                ),
            )
        )

    confirmed_groups: list[list[AtomicClip]] = []
    current_confirmed: list[AtomicClip] = []
    for clip in ordered:
        if (
            clip.clip_id in dropped_ids
            and clip.clip_id in confirmed_drop
            and not any(flag in clip.flags for flag in ("HALLUCINATION", "FILLER"))
        ):
            current_confirmed.append(clip)
        else:
            if current_confirmed:
                confirmed_groups.append(current_confirmed)
                current_confirmed = []
    if current_confirmed:
        confirmed_groups.append(current_confirmed)

    for group in confirmed_groups:
        content = [
            token for clip in group for token in _clip_content_tokens(_clip_text_tokens(clip.text))
        ]
        if len(content) < 5:
            continue
        text = " | ".join(clip.text for clip in group)
        if _is_sponsor_text(text):
            continue
        coverage = _local_window_coverage(
            content,
            kept,
            group[0].start_sample,
            group[-1].end_sample,
            max_adjacent=3,
        )
        if coverage >= 0.25:
            continue
        warnings.append(
            DestructiveDropWarning(
                clip_id=group[0].clip_id,
                source_start_sec=group[0].start_sample / SAMPLE_RATE,
                source_end_sec=group[-1].end_sample / SAMPLE_RATE,
                unique_content_words=len(content),
                coverage_ratio=round(coverage, 3),
                text=text,
                note=(
                    "Bloqueado: conteúdo editorial único (>= 5 palavras, "
                    "cobertura < 25%) não pode ser descartado via "
                    "confirm_drop_clip_ids; restaure o clipe e use "
                    "trim_clips/excise_ranges apenas na borda repetida."
                ),
            )
        )

    return warnings


def _broken_continuity_warnings(
    clips: Sequence[AtomicClip],
    dropped_ids: set[int],
) -> list[BrokenContinuityWarning]:
    ordered = sorted(clips, key=lambda item: item.start_sample)
    kept = [clip for clip in ordered if clip.clip_id not in dropped_ids and clip.kind == "speech"]
    warnings: list[BrokenContinuityWarning] = []
    for previous, current in zip(kept, kept[1:], strict=False):
        dropped_between = [
            clip
            for clip in ordered
            if clip.clip_id in dropped_ids
            and "HALLUCINATION" not in clip.flags
            and previous.start_sample < clip.start_sample < current.start_sample
        ]
        if not dropped_between:
            continue
        if current.retake_group is not None and all(
            clip.retake_group == current.retake_group for clip in dropped_between
        ):
            group_clips = [clip for clip in ordered if clip.retake_group == current.retake_group]
            if (
                group_clips
                and current.clip_id
                == max(
                    group_clips,
                    key=lambda clip: (clip.start_sample, clip.clip_id),
                ).clip_id
            ):
                continue
        if (
            "RETAKE_CANDIDATE" in (current.flags or [])
            and all("RETAKE_CANDIDATE" in (clip.flags or []) for clip in dropped_between)
            and not any(
                clip.start_sample > current.start_sample
                and "RETAKE_CANDIDATE" in (clip.flags or [])
                for clip in ordered
            )
        ):
            continue
        if all(
            any(flag in (clip.flags or []) for flag in ("ABORTED", "RETAKE_CANDIDATE"))
            for clip in dropped_between
        ):
            _current_tokens = set(_clip_text_tokens(current.text))
            _dropped_all = [
                token for clip in dropped_between for token in _clip_text_tokens(clip.text)
            ]
            if _dropped_all:
                _covered = sum(1 for token in _dropped_all if token in _current_tokens) / len(
                    _dropped_all
                )
                if _covered >= 0.70:
                    continue
        previous_text = previous.text.strip()
        previous_tokens = _clip_text_tokens(previous_text)
        terminal = bool(re.search(r"[.!?…]\s*$", previous_text))
        comma = bool(re.search(r",\s*$", previous_text))
        dangling = bool(
            previous_tokens
            and previous_tokens[-1] in _DANGLING_CONNECTORS
            and not terminal
            and not comma
        )
        dangling_article = bool(
            previous_tokens
            and previous_tokens[-1] in _DANGLING_ARTICLES
            and not terminal
            and not comma
        )
        tokens = _clip_text_tokens(current.text)
        if not tokens:
            continue
        starts_lower = current.text.lstrip()[:1].islower()
        if not (terminal or comma or dangling or dangling_article) and not starts_lower:
            continue
        starts_new = current.text.lstrip()[:1].isupper() or tokens[0] in {"voce", "ele", "ela"}
        anaphoric = tokens[0] in _ANAPHORIC_STARTS
        if comma:
            continuation = starts_lower or tokens[0] in _CONTINUATION_STARTS
        elif dangling_article:
            continuation = starts_lower or starts_new
        elif dangling:
            continuation = starts_lower
        else:
            continuation = starts_lower or anaphoric
        if not continuation:
            continue
        dropped_tokens = {
            token for clip in dropped_between for token in _clip_text_tokens(clip.text)
        }
        ordinal_dropped = bool(dropped_tokens & {"primeiro", "segundo", "terceiro"})
        anaphoric_start = tokens[0] in _ANAPHORIC_STARTS or tokens[:3] == ["e", "o", "que"]
        note = (
            "O clipe mantido começa no meio de uma frase após "
            "descarte; confira no review_script.md."
        )
        if ordinal_dropped and anaphoric_start:
            note += " [severidade alta: ordinal descartado antes de retomada anafórica]"
        warnings.append(
            BrokenContinuityWarning(
                clip_id=current.clip_id,
                previous_kept_clip_id=previous.clip_id,
                dropped_between_ids=[clip.clip_id for clip in dropped_between],
                starts_with=" ".join(current.text.split()[:3]),
                note=note,
            )
        )
    return warnings


_RHETORICAL_PREFIX_TOKENS = frozenset(
    {
        "a",
        "agora",
        "ainda",
        "antes",
        "ao",
        "aos",
        "as",
        "com",
        "da",
        "de",
        "depois",
        "do",
        "dos",
        "e",
        "ela",
        "ele",
        "eles",
        "elas",
        "em",
        "essa",
        "esse",
        "fazer",
        "hoje",
        "isso",
        "ja",
        "mas",
        "na",
        "nao",
        "nas",
        "no",
        "nos",
        "nunca",
        "o",
        "os",
        "para",
        "pelo",
        "pela",
        "pelos",
        "pelas",
        "pode",
        "por",
        "precisa",
        "precisar",
        "que",
        "se",
        "sem",
        "so",
        "tambem",
        "tudo",
        "um",
        "uma",
        "vai",
        "voce",
    }
)


def _parallel_tail_tokens(
    tokens: Sequence[str],
    prefix_len: int,
) -> set[str]:
    return {token for token in _clip_content_tokens(tokens[prefix_len:]) if token not in _STOPWORDS}


def _is_rhetorical_parallelism(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    """True for parallel rhetorical lists sharing a functional prefix."""
    prefix_len = 0
    for left_token, right_token in zip(left_tokens, right_tokens, strict=False):
        if left_token != right_token:
            break
        prefix_len += 1
    if not 1 <= prefix_len <= 6:
        return False

    # Enumeration/anaphora with a repeated marker phrase (e.g.
    # "nao tem MP4, nao tem arquivo de audio" or "outra guarda
    # xicara, outra guarda cha"): complements are disjoint lists,
    # never a retake -- even when the marker tokens are contentful.
    def _enum_content(tokens: Sequence[str]) -> set[str]:
        return {token for token in tokens if token not in _STOPWORDS and len(token) >= 2}

    enum_left = _enum_content(left_tokens[prefix_len:])
    enum_right = _enum_content(right_tokens[prefix_len:])
    _enum_markers = {"nao", "nunca", "sem", "outra", "outro", "nenhum", "nem"}
    if (
        prefix_len >= 2
        and left_tokens[0] in _enum_markers
        and enum_left
        and enum_right
        and enum_left.isdisjoint(enum_right)
    ):
        return True
    prefix = left_tokens[:prefix_len]
    if any(
        token not in _RHETORICAL_PREFIX_TOKENS and token not in _PARALLEL_RHETORICAL_MARKERS
        for token in prefix
    ):
        # Tolerate one shared auxiliary verb right after the valid
        # prefix (e.g. "voce nao vai conseguir ..."), as long as the
        # main complements still diverge.
        valid_len = 0
        for token in prefix:
            if token not in _RHETORICAL_PREFIX_TOKENS and token not in _PARALLEL_RHETORICAL_MARKERS:
                break
            valid_len += 1
        if valid_len < 1 or prefix_len - valid_len > 1:
            return False
        if prefix_len - valid_len == 1 and prefix_len > 2:
            return False
    if prefix_len == 1 and prefix[0] not in _PARALLEL_RHETORICAL_MARKERS:
        if prefix[0] not in _RHETORICAL_PREFIX_TOKENS:
            return False
    left_content = _parallel_tail_tokens(left_tokens, prefix_len)
    right_content = _parallel_tail_tokens(right_tokens, prefix_len)
    if not left_content or not right_content:
        return False
    overlap = len(left_content & right_content) / max(1, min(len(left_content), len(right_content)))
    return overlap < 0.5


def _is_rhetorical_parallel_sequence(
    segments: Sequence[Sequence[str]],
) -> bool:
    non_empty = [list(segment) for segment in segments if segment]
    if len(non_empty) < 2:
        return False
    return all(
        _is_rhetorical_parallelism(left, right)
        for left, right in zip(non_empty, non_empty[1:], strict=False)
    )


_FLUENT_EMPHASIS_MARKERS = frozenset(
    {
        "muito",
        "mais",
        "bem",
        "tanto",
        "tanta",
        "tantos",
        "tantas",
        "todo",
        "toda",
        "todos",
        "todas",
        "cada",
        "outro",
        "outra",
    }
)


def _is_fluent_emphatic_repetition(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    if len(left_tokens) < 2 or len(right_tokens) < 2:
        return False
    allowed_prefix = (
        _RHETORICAL_PREFIX_TOKENS
        | _PARALLEL_RHETORICAL_MARKERS
        | _FLUENT_EMPHASIS_MARKERS
        | _STOPWORDS
    )
    max_prefix = min(len(left_tokens), len(right_tokens)) - 1
    for prefix_len in range(max_prefix, 1, -1):
        prefix = right_tokens[:prefix_len]
        if not any(token in _FLUENT_EMPHASIS_MARKERS for token in prefix):
            continue
        if any(token not in allowed_prefix for token in prefix):
            continue
        right_tail = _parallel_tail_tokens(right_tokens, prefix_len)
        if not right_tail:
            continue
        for position in range(0, len(left_tokens) - prefix_len + 1):
            if list(left_tokens[position : position + prefix_len]) != list(prefix):
                continue
            left_tail = _parallel_tail_tokens(left_tokens[position:], prefix_len)
            if not left_tail:
                continue
            if left_tail == right_tail:
                continue
            overlap = len(left_tail & right_tail) / max(1, min(len(left_tail), len(right_tail)))
            if overlap < 0.5:
                return True
    return False


def _is_rhetorical_or_parallel_sequence(
    segments: Sequence[Sequence[str]],
) -> bool:
    non_empty = [list(segment) for segment in segments if segment]
    if len(non_empty) < 2:
        return False
    if _is_rhetorical_parallel_sequence(non_empty):
        return True
    if all(
        _is_fluent_emphatic_repetition(left, right)
        for left, right in zip(non_empty, non_empty[1:], strict=False)
    ):
        return True
    texts = [" ".join(segment) for segment in non_empty]
    return _is_auto_apply_enumeration(texts)


def _internal_restart_residuals(
    kept: Sequence[AtomicClip],
    confirmed: set[int],
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    for clip in kept:
        if clip.clip_id in confirmed:
            continue
        if "INTERNAL_RESTART" not in clip.flags or not clip.words:
            continue
        token_owners: list[int] = []
        for position, word in enumerate(clip.words):
            token_owners.extend([position] * len(_clip_text_tokens(word.text)))
        offsets: list[tuple[int, list[str]]] = []
        cursor = 0
        for part in _RESTART_SPLIT_RE.split(clip.text):
            tokens = _clip_text_tokens(part)
            offsets.append((cursor, tokens))
            cursor += len(tokens)
        all_tokens = _clip_text_tokens(clip.text)
        segment_tokens = [tokens for _cursor, tokens in offsets if tokens]
        if len(segment_tokens) >= 2 and _is_rhetorical_or_parallel_sequence(segment_tokens):
            continue
        split_matches: list[tuple[int, int, int, int]] = []
        for index in range(len(offsets) - 1):
            left_tokens = offsets[index][1]
            right_tokens = offsets[index + 1][1]
            if len(left_tokens) < 2 or len(right_tokens) < 2:
                continue
            if _is_rhetorical_parallelism(
                left_tokens, right_tokens
            ) or _is_fluent_emphatic_repetition(left_tokens, right_tokens):
                continue
            span = _find_internal_restart_span(left_tokens, right_tokens)
            if span is None:
                continue
            position, length = span
            repeat_start = offsets[index][0] + position
            right_start = offsets[index + 1][0]
            split_matches.append((index, repeat_start, right_start, length))
        if split_matches:
            _first_index, repeat_start, right_start, _length = split_matches[0]
            tail_repeat_start = repeat_start
            tail_right_start = right_start
            tail_candidate = False
            if repeat_start > 0:
                known_content = _clip_content_tokens(all_tokens[:right_start])
                right_content = _clip_content_tokens(all_tokens[right_start:])
                no_new_content = all(
                    any(token == known for known in known_content) for token in right_content
                )
                pair_indices = {item[0] for item in split_matches}
                last_pair_index = len(offsets) - 2
                chained_tail = False
                if last_pair_index in pair_indices:
                    run_start = last_pair_index
                    while run_start - 1 in pair_indices:
                        run_start -= 1
                    if last_pair_index - run_start + 1 >= 2:
                        chained_tail = True
                        chain_entry = next(item for item in split_matches if item[0] >= run_start)
                        tail_repeat_start = chain_entry[1]
                        tail_right_start = chain_entry[2]
                tail_candidate = no_new_content or chained_tail
            if tail_candidate:
                start_word = token_owners[tail_repeat_start]
                if start_word > 0:
                    start_original = clip.words[start_word].index
                    if start_original > 0:
                        expected_end = clip.words[start_word].text
                        action: dict[str, object] = {
                            "clip_id": clip.clip_id,
                            "trim_end_before_word_index": start_original,
                            "expected_end_before_word": expected_end,
                            "force": True,
                        }
                        action = _mark_ungrammatical_action(clip, action)
                        snippet_left = " ".join(all_tokens[tail_repeat_start:tail_right_start])
                        snippet_right = " ".join(all_tokens[tail_right_start:])
                        residuals.append(
                            ResidualRepetition(
                                kind="internal_restart",
                                sentence_ids=[clip.clip_id],
                                snippet=f"{snippet_left} | {snippet_right}",
                                similarity=1.0,
                                suggested_action=action,
                            )
                        )
                        break
        candidates: list[tuple[int, int]] = [(item[1], item[2]) for item in split_matches[:1]]
        if not candidates:
            span = asr._find_unpunctuated_repeat_span(all_tokens)
            if span is not None:
                span_start, span_end = span
                span_len = span_end - span_start
                is_enumeration = (
                    _is_rhetorical_parallelism(
                        all_tokens[:span_start],
                        all_tokens[span_start:],
                    )
                    or _is_rhetorical_parallelism(
                        all_tokens[span_start:span_end],
                        all_tokens[span_end : span_end + span_len],
                    )
                    or _is_fluent_emphatic_repetition(
                        all_tokens[:span_start],
                        all_tokens[span_start:],
                    )
                    or _is_fluent_emphatic_repetition(
                        all_tokens[span_start:span_end],
                        all_tokens[span_end : span_end + span_len],
                    )
                    or _is_auto_apply_enumeration(
                        [
                            " ".join(all_tokens[:span_start]),
                            " ".join(all_tokens[span_start:]),
                        ]
                    )
                )
                if not is_enumeration:
                    candidates.append(span)
        if not candidates:
            continue
        aborted_start_token, aborted_end_token = candidates[0]
        if aborted_end_token <= aborted_start_token:
            continue
        if aborted_end_token >= len(token_owners):
            continue
        start_word = token_owners[aborted_start_token]
        end_word = token_owners[aborted_end_token]
        if end_word <= start_word:
            continue
        expected_start = clip.words[start_word].text
        expected_end = clip.words[end_word].text
        start_original = clip.words[start_word].index
        end_original = clip.words[end_word].index
        if start_word == 0:
            action = {
                "clip_id": clip.clip_id,
                "trim_start_at_word_index": end_original,
                "expected_start_word": expected_end,
                "force": True,
            }
        else:
            action = {
                "clip_id": clip.clip_id,
                "excise_ranges": [
                    {
                        "start_word_index": start_original,
                        "end_before_word_index": end_original,
                        "expected_start_word": expected_start,
                        "expected_end_before_word": expected_end,
                        "force": True,
                    }
                ],
            }
        action = _mark_ungrammatical_action(clip, action)
        snippet_left = " ".join(all_tokens[aborted_start_token:aborted_end_token])
        snippet_right = " ".join(all_tokens[aborted_end_token:])
        residuals.append(
            ResidualRepetition(
                kind="internal_restart",
                sentence_ids=[clip.clip_id],
                snippet=f"{snippet_left} | {snippet_right}",
                similarity=1.0,
                suggested_action=action,
            )
        )
        break
    return residuals


def _valid_word_index(
    value: object,
    clip: AtomicClip,
    *,
    allow_end: bool = False,
) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    upper = len(clip.words) if allow_end else len(clip.words) - 1
    if not 0 <= value <= upper:
        return None
    return value


def _word_by_original_index(
    clip: AtomicClip,
    index: int,
) -> Word | None:
    return next(
        (word for word in clip.words if word.index == index),
        None,
    )


def _is_midphrase_preposition(
    clip: AtomicClip,
    original: AtomicClip | None,
    resolved_index: int,
) -> bool:
    """True when the trim point sits mid-phrase, not on a dangling tail.

    A dependent preposition in the last two words is a legitimate
    trailing trim (aborted takes, boundary echoes); one followed by
    two or more words is mid-phrase and trimming before it would
    truncate the sentence.
    """
    if original is not None:
        words = original.words
        position = next(
            (index for index, word in enumerate(words) if word.index == resolved_index),
            None,
        )
        if position is None:
            return False
    else:
        words = clip.words
        position = resolved_index
    return position < len(words) - 2


def _trim_tail_echoed_by_next_clip(
    clip_id: int | None,
    clip: AtomicClip,
    resolved: tuple[int, str],
    clips_by_id: Mapping[int, AtomicClip],
    *,
    use_original: bool,
    original: AtomicClip | None,
) -> bool:
    if clip_id is None:
        return False
    words = (
        list(original.words)
        if use_original and original is not None
        else list(clip.words)
    )
    if use_original:
        position = next(
            (
                index
                for index, word in enumerate(words)
                if int(getattr(word, "index", index)) == resolved[0]
            ),
            None,
        )
    else:
        position = resolved[0] if 0 <= resolved[0] < len(words) else None
    if position is None or position >= len(words):
        return False
    tail_tokens = _clip_text_tokens(
        " ".join(word.text for word in words[position:])
    )
    if not tail_tokens:
        return False
    for other_id, other in clips_by_id.items():
        if other_id == clip_id or not getattr(other, "words", None):
            continue
        if other.start_sample < clip.start_sample:
            continue
        other_tokens = _clip_text_tokens(other.text)
        if other_tokens[: len(tail_tokens)] == tail_tokens:
            return True
    return False


def _positional_index(
    words: Sequence[Word],
    resolved: tuple[int, str],
    *,
    use_original: bool,
    original: AtomicClip | None,
) -> int | None:
    """Positional index of a resolved trim index in its clip."""
    value = int(resolved[0])
    if not use_original:
        return value
    for position, word in enumerate(original.words):
        if int(getattr(word, "index", position)) == value:
            return position
    return None


def _ungrammatical_seam_reason(
    tokens: Sequence[str],
) -> str | None:
    if not tokens:
        return None
    for index in range(len(tokens) - 1):
        token = tokens[index]
        following = tokens[index + 1]
        if token in {"muito", "bem"} and following == "mais":
            if index + 2 < len(tokens) and tokens[index + 2] in _SEAM_PREPOSITIONS:
                return "ungrammatical_seam"
        if token in {"tão", "tao"} and following in _SEAM_PREPOSITIONS:
            return "ungrammatical_seam"
        if token in {"muito", "bem"} and following in _SEAM_PREPOSITIONS:
            return "ungrammatical_seam"
    if tokens[-1] in _SEAM_ORPHAN_VERBS:
        return "ungrammatical_seam"
    for index in range(len(tokens) - 1):
        if tokens[index] in _SEAM_ORPHAN_VERBS and tokens[index + 1] in {"em", "de", "para", "com"}:
            return "ungrammatical_seam"
    return None


def _mark_ungrammatical_action(
    clip: AtomicClip,
    action: dict[str, object],
) -> dict[str, object]:
    if not any(
        key in action
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    ):
        return action
    tokens = _auto_apply_result_tokens(clip, action)
    if _ungrammatical_seam_reason(tokens) is not None:
        action["safe"] = False
        action["reason"] = "ungrammatical_seam"
    return action


def _word_is_boundary_guard(word: Word) -> bool:
    tokens = _clip_text_tokens(word.text)
    return bool(tokens) and tokens[0] in _BOUNDARY_GUARD_TOKENS


def _trim_boundary_position(
    words: Sequence[Word],
    value: object,
    *,
    use_original: bool,
    allow_end: bool = False,
) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if use_original:
        for position, word in enumerate(words):
            if int(getattr(word, "index", position)) == value:
                return position
        if allow_end and value == len(words):
            return len(words)
        return None
    if allow_end:
        return value if 0 <= value <= len(words) else None
    return value if 0 <= value < len(words) else None


def _trim_boundary_index(
    words: Sequence[Word],
    position: int,
    *,
    use_original: bool,
) -> int:
    if 0 <= position < len(words):
        return int(getattr(words[position], "index", position)) if use_original else position
    return position


def _kept_positions(
    total: int,
    start_pos: int | None,
    end_pos: int | None,
    ranges: Sequence[tuple[int, int, dict[str, object]]],
) -> list[int]:
    kept: list[int] = []
    for position in range(total):
        if start_pos is not None and position < start_pos:
            continue
        if end_pos is not None and position >= end_pos:
            continue
        if any(range_start <= position < range_end for range_start, range_end, _raw in ranges):
            continue
        kept.append(position)
    return kept


def _guard_drop_action(
    clip: AtomicClip,
    action: dict[str, object],
) -> dict[str, object]:
    drop_ids = [
        int(item)
        for item in (action.get("drop_clip_ids") or [])
        if isinstance(item, int) and not isinstance(item, bool)
    ]
    if clip.clip_id not in drop_ids:
        drop_ids.append(clip.clip_id)
    result: dict[str, object] = {"drop_clip_ids": drop_ids}
    if action.get("reason"):
        result["reason"] = action["reason"]
    return result


def _repair_trim_boundaries(
    action: dict[str, object],
    clip: AtomicClip,
    *,
    use_original: bool,
) -> dict[str, object] | None:
    """Repair trim boundaries that would leave dangling function words."""
    words = list(clip.words)
    if not words:
        return action
    result = dict(action)
    start_pos = (
        _trim_boundary_position(
            words,
            result.get("trim_start_at_word_index"),
            use_original=use_original,
        )
        if "trim_start_at_word_index" in result
        else None
    )
    end_pos = (
        _trim_boundary_position(
            words,
            result.get("trim_end_before_word_index"),
            use_original=use_original,
        )
        if "trim_end_before_word_index" in result
        else None
    )
    ranges: list[tuple[int, int, dict[str, object]]] = []
    raw_ranges = result.get("excise_ranges")
    if isinstance(raw_ranges, list):
        for raw in raw_ranges:
            if not isinstance(raw, dict):
                continue
            range_start = _trim_boundary_position(
                words,
                raw.get("start_word_index"),
                use_original=use_original,
            )
            range_end = _trim_boundary_position(
                words,
                raw.get("end_before_word_index"),
                use_original=use_original,
                allow_end=True,
            )
            if range_start is not None and range_end is not None and range_end > range_start:
                ranges.append((range_start, range_end, raw))

    original_end_pos = end_pos
    guard_unresolved = False
    if end_pos is not None:
        while end_pos > 0 and _word_is_boundary_guard(words[end_pos - 1]):
            end_pos -= 1
        if end_pos == 0:
            end_pos = original_end_pos
            guard_unresolved = True

    adjusted_ranges: list[tuple[int, int, dict[str, object]]] = []
    for range_start, range_end, raw in ranges:
        low = start_pos if start_pos is not None else 0
        while range_start > low and _word_is_boundary_guard(words[range_start - 1]):
            range_start -= 1
        if range_end <= range_start:
            continue
        if adjusted_ranges and range_start <= adjusted_ranges[-1][1]:
            previous_start, previous_end, previous_raw = adjusted_ranges[-1]
            adjusted_ranges[-1] = (
                min(previous_start, range_start),
                max(previous_end, range_end),
                previous_raw,
            )
        else:
            adjusted_ranges.append((range_start, range_end, raw))
    ranges = adjusted_ranges

    drop_all = False
    while True:
        kept = _kept_positions(len(words), start_pos, end_pos, ranges)
        if not kept:
            drop_all = True
            break
        if guard_unresolved or not _word_is_boundary_guard(words[kept[-1]]):
            break
        if end_pos is None and start_pos is None and not ranges:
            result["safe"] = False
            result["reason"] = "dangling_boundary_token"
            return result
        new_end = kept[-1]
        if new_end <= 0:
            if original_end_pos is not None:
                end_pos = original_end_pos
                guard_unresolved = True
                break
            drop_all = True
            break
        if end_pos is not None and new_end >= end_pos:
            result["safe"] = False
            result["reason"] = "dangling_boundary_token"
            return result
        end_pos = new_end

    if drop_all:
        return _guard_drop_action(clip, result)
    kept = _kept_positions(len(words), start_pos, end_pos, ranges)
    if (
        guard_unresolved
        or (kept and _word_is_boundary_guard(words[kept[-1]]))
        or (len(kept) == 1 and _word_is_boundary_guard(words[kept[0]]))
    ):
        result["safe"] = False
        result["reason"] = "dangling_boundary_token"

    if start_pos is not None:
        if 0 < start_pos < len(words):
            result["trim_start_at_word_index"] = _trim_boundary_index(
                words, start_pos, use_original=use_original
            )
            result["expected_start_word"] = words[start_pos].text
        else:
            result.pop("trim_start_at_word_index", None)
            result.pop("expected_start_word", None)
    if end_pos is not None:
        if 0 < end_pos < len(words):
            result["trim_end_before_word_index"] = _trim_boundary_index(
                words, end_pos, use_original=use_original
            )
            result["expected_end_before_word"] = words[end_pos].text
        else:
            result.pop("trim_end_before_word_index", None)
            result.pop("expected_end_before_word", None)
    if ranges:
        cleaned_ranges: list[dict[str, object]] = []
        for range_start, range_end, raw in ranges:
            cleaned = dict(raw)
            cleaned["start_word_index"] = _trim_boundary_index(
                words, range_start, use_original=use_original
            )
            if range_end < len(words):
                cleaned["end_before_word_index"] = _trim_boundary_index(
                    words, range_end, use_original=use_original
                )
            else:
                cleaned["end_before_word_index"] = len(words) if use_original else range_end
            cleaned["expected_start_word"] = words[range_start].text
            cleaned["expected_end_before_word"] = words[min(range_end, len(words) - 1)].text
            cleaned_ranges.append(cleaned)
        result["excise_ranges"] = cleaned_ranges
    else:
        result.pop("excise_ranges", None)
    return result


def _trim_action_signature(
    action: object,
) -> tuple[object, ...] | None:
    if not isinstance(action, dict):
        return None
    clip_id = action.get("clip_id")
    if isinstance(clip_id, bool) or not isinstance(clip_id, int):
        return None
    start = action.get("trim_start_at_word_index")
    end = action.get("trim_end_before_word_index")
    raw_excises = action.get("excise_ranges")
    excises: list[tuple[object, object]] = []
    if isinstance(raw_excises, list):
        for item in raw_excises:
            if not isinstance(item, dict):
                continue
            excises.append(
                (
                    item.get("start_word_index"),
                    item.get("end_before_word_index"),
                )
            )
    if start is None and end is None and not excises:
        return None
    return (clip_id, start, end, tuple(excises))


def _tokens_leave_dangling_boundary(tokens: Sequence[str]) -> bool:
    if not tokens:
        return False
    if tokens[-1] in _BOUNDARY_GUARD_TOKENS:
        return True
    return len(tokens) == 1 and tokens[0] in _BOUNDARY_GUARD_TOKENS


def _validate_suggested_action(
    action: dict[str, object] | None,
    clips_by_id: dict[int, AtomicClip],
    original_clips_by_id: dict[int, AtomicClip] | None = None,
) -> dict[str, object] | None:
    """Sync/drop suggested trim fields against original word indices.

    When ``original_clips_by_id`` is given (working clips already
    trimmed), indices are resolved by ``word.index`` on the original
    clip and ``expected_*_word`` is synced from that original word, so
    applying the suggestion on the untrimmed clip cannot mismatch.
    Without originals, legacy positional validation on the working
    clip applies. Invalid fields are removed; non-trim keys such as
    ``drop_clip_ids`` are kept.
    """
    if not action:
        return action
    validated: dict[str, object] = dict(action)
    has_trim = any(
        key in validated
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    )
    if not has_trim:
        if "clip_id" not in validated and not validated.get("drop_clip_ids"):
            return None
        return validated
    raw_clip_id = validated.get("clip_id")
    clip_id = (
        raw_clip_id if isinstance(raw_clip_id, int) and not isinstance(raw_clip_id, bool) else None
    )
    clip = clips_by_id.get(clip_id) if clip_id is not None else None
    if clip is None or not clip.words:
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "expected_start_word",
            "expected_end_before_word",
            "excise_ranges",
        ):
            validated.pop(key, None)
        return validated or None
    original = (original_clips_by_id or {}).get(clip_id) if clip_id is not None else None
    use_original = original is not None

    def resolve_trim(value: object) -> tuple[int, str] | None:
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        if use_original:
            assert original is not None
            word = _word_by_original_index(original, value)
            return (value, word.text) if word is not None else None
        positional = _valid_word_index(value, clip)
        if positional is None:
            return None
        return positional, clip.words[positional].text

    if "trim_start_at_word_index" in validated:
        resolved = resolve_trim(validated.get("trim_start_at_word_index"))
        if resolved is None:
            validated.pop("trim_start_at_word_index", None)
            validated.pop("expected_start_word", None)
        else:
            _pos = _positional_index(
                clip.words,
                resolved,
                use_original=use_original,
                original=original,
            )
            _limit = (
                len(original.words) if use_original and original is not None else len(clip.words)
            )
            if _pos is None or not (0 < _pos < _limit):
                validated.pop("trim_start_at_word_index", None)
                validated.pop("expected_start_word", None)
            else:
                validated["trim_start_at_word_index"] = resolved[0]
                validated["expected_start_word"] = resolved[1]
    if validated.get("trim_end_before_word_index") == 0 and not isinstance(
        validated.get("trim_end_before_word_index"), bool
    ):
        # Trimming before the first word keeps nothing: drop the clip.
        validated.pop("trim_end_before_word_index", None)
        validated.pop("expected_end_before_word", None)
        validated.pop("trim_start_at_word_index", None)
        validated.pop("expected_start_word", None)
        validated.pop("excise_ranges", None)
        validated.pop("clip_id", None)
        drops = validated.get("drop_clip_ids")
        drop_list = list(drops) if isinstance(drops, list) else []
        if clip_id is not None and clip_id not in drop_list:
            drop_list.append(clip_id)
        if drop_list:
            validated["drop_clip_ids"] = drop_list
        return validated or None
    if "trim_end_before_word_index" in validated:
        resolved = resolve_trim(validated.get("trim_end_before_word_index"))
        if resolved is None:
            validated.pop("trim_end_before_word_index", None)
            validated.pop("expected_end_before_word", None)
        elif (
            _accent_token(resolved[1]) in {"de", "do", "da", "para", "com", "em", "que"}
            and not validated.get("prefer_trim_tail")
            and _is_midphrase_preposition(
                clip,
                original if use_original else None,
                resolved[0],
            )
            and not _trim_tail_echoed_by_next_clip(
                clip_id,
                clip,
                resolved,
                clips_by_id,
                use_original=use_original,
                original=original,
            )
        ):
            # Cutting right before a dependent preposition mid-phrase
            # would leave a truncated phrase ("Você teria coragem");
            # drop the trim. Trailing-preposition tails (aborted
            # takes, boundary echoes) are legitimate trims and stay.
            validated.pop("trim_end_before_word_index", None)
            validated.pop("expected_end_before_word", None)
        else:
            _pos = _positional_index(
                clip.words,
                resolved,
                use_original=use_original,
                original=original,
            )
            _limit = (
                len(original.words) if use_original and original is not None else len(clip.words)
            )
            if _pos is None or not (1 <= _pos < _limit):
                validated.pop("trim_end_before_word_index", None)
                validated.pop("expected_end_before_word", None)
            else:
                validated["trim_end_before_word_index"] = resolved[0]
                validated["expected_end_before_word"] = resolved[1]

    raw_ranges = validated.get("excise_ranges")
    if isinstance(raw_ranges, list):
        ranges: list[dict[str, object]] = []
        for raw_range in raw_ranges:
            if not isinstance(raw_range, dict):
                continue
            raw_start = raw_range.get("start_word_index")
            raw_end = raw_range.get("end_before_word_index")
            if (
                isinstance(raw_start, bool)
                or isinstance(raw_end, bool)
                or not isinstance(raw_start, int)
                or not isinstance(raw_end, int)
                or raw_end <= raw_start
            ):
                continue
            if use_original:
                assert original is not None
                start_word = _word_by_original_index(original, raw_start)
                end_word = _word_by_original_index(original, raw_end)
                if start_word is None or (end_word is None and raw_end != len(original.words)):
                    continue
                expected_end = end_word.text if end_word is not None else original.words[-1].text
                cleaned = dict(raw_range)
                cleaned["expected_start_word"] = start_word.text
                cleaned["expected_end_before_word"] = expected_end
                ranges.append(cleaned)
                continue
            range_start = _valid_word_index(raw_start, clip)
            range_end = _valid_word_index(raw_end, clip, allow_end=True)
            if range_start is None or range_end is None:
                continue
            cleaned = dict(raw_range)
            cleaned["start_word_index"] = range_start
            cleaned["end_before_word_index"] = range_end
            cleaned["expected_start_word"] = clip.words[range_start].text
            end_check = range_end if range_end < len(clip.words) else range_end - 1
            cleaned["expected_end_before_word"] = clip.words[end_check].text
            ranges.append(cleaned)
        ranges.sort(
            key=lambda item: (
                int(item["start_word_index"]),  # type: ignore[arg-type]
                int(item["end_before_word_index"]),  # type: ignore[arg-type]
            )
        )
        non_overlapping: list[dict[str, object]] = []
        last_end = -1
        for cleaned in ranges:
            range_start = int(cleaned["start_word_index"])  # type: ignore[arg-type]
            if range_start < last_end:
                continue
            non_overlapping.append(cleaned)
            last_end = int(cleaned["end_before_word_index"])  # type: ignore[arg-type]
        if non_overlapping:
            validated["excise_ranges"] = non_overlapping
        else:
            validated.pop("excise_ranges", None)

    still_has_trim = any(
        key in validated
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    )
    target_clip = original if use_original and original is not None else clip
    if still_has_trim:
        repaired = _repair_trim_boundaries(
            validated,
            target_clip,
            use_original=use_original,
        )
        if repaired is None:
            return None
        validated = repaired
        still_has_trim = any(
            key in validated
            for key in (
                "trim_start_at_word_index",
                "trim_end_before_word_index",
                "excise_ranges",
            )
        )
    if still_has_trim:
        _mark_ungrammatical_action(target_clip, validated)
    if not still_has_trim:
        for key in ("clip_id", "expected_start_word", "expected_end_before_word"):
            validated.pop(key, None)
        if not validated:
            return None
    if "clip_id" not in validated and not validated.get("drop_clip_ids"):
        return None
    return validated


def _word_text_matches(actual: object, expected: object) -> bool:
    if not isinstance(actual, str) or not isinstance(expected, str):
        return False
    return _clip_text_tokens(actual) == _clip_text_tokens(expected)


def _resolve_word_position(
    clip: AtomicClip,
    raw_index: object,
    *,
    allow_end: bool = False,
) -> int | None:
    if isinstance(raw_index, bool) or not isinstance(raw_index, int):
        return None
    if raw_index < 0:
        return None
    if allow_end and raw_index == len(clip.words):
        return raw_index
    if 0 <= raw_index < len(clip.words):
        if clip.words[raw_index].index == raw_index:
            return raw_index
        for position, word in enumerate(clip.words):
            if word.index == raw_index:
                return position
        return raw_index
    for position, word in enumerate(clip.words):
        if word.index == raw_index:
            return position
    return None


def _normalize_trimmed_action(
    action: dict[str, object],
    clips_by_id: dict[int, AtomicClip],
    default_clip_id: int | None = None,
) -> tuple[dict[str, object] | None, str]:
    """Validate and normalize one deterministic remediation action.

    Returns ``(action, "")`` when applicable and ``(None, reason)`` when
    the item must be skipped with a granular rollback.
    """
    normalized = dict(action)
    raw_drop = normalized.get("drop_clip_ids")
    alias_drop = normalized.get("discard_clip_ids")
    drop_ids: list[int] = []
    for raw in (raw_drop, alias_drop):
        if not isinstance(raw, (list, tuple)):
            continue
        for item in raw:
            if (
                isinstance(item, int)
                and not isinstance(item, bool)
                and item >= 0
                and (not clips_by_id or item in clips_by_id)
                and item not in drop_ids
            ):
                drop_ids.append(item)
    if drop_ids:
        normalized["drop_clip_ids"] = drop_ids
    else:
        normalized.pop("drop_clip_ids", None)
        normalized.pop("discard_clip_ids", None)
    has_trim = any(
        key in normalized
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    )
    if not has_trim:
        if normalized.get("drop_clip_ids"):
            return normalized, ""
        return None, "no_action"
    raw_clip_id = normalized.get("clip_id")
    clip_id = (
        raw_clip_id
        if isinstance(raw_clip_id, int) and not isinstance(raw_clip_id, bool)
        else default_clip_id
    )
    if not isinstance(clip_id, int) or isinstance(clip_id, bool):
        return None, "missing_clip_id"
    clip = clips_by_id.get(clip_id)
    if clip is None:
        return None, "clip_not_found"
    if not clip.words:
        return None, "clip_has_no_words"
    normalized["clip_id"] = clip_id
    start_raw = normalized.get("trim_start_at_word_index")
    end_raw = normalized.get("trim_end_before_word_index")
    start_pos: int | None = None
    end_pos: int | None = None
    if start_raw is not None:
        start_pos = _resolve_word_position(clip, start_raw)
        if start_pos is None or not 0 < start_pos < len(clip.words):
            return None, "trim_index_out_of_range"
        expected_start = normalized.get("expected_start_word")
        actual_start = clip.words[start_pos].text
        if (
            isinstance(expected_start, str)
            and expected_start
            and not _word_text_matches(actual_start, expected_start)
        ):
            return None, "trim_word_mismatch"
        normalized["trim_start_at_word_index"] = start_pos
        normalized["expected_start_word"] = actual_start
    if end_raw is not None:
        end_pos = _resolve_word_position(clip, end_raw)
        if end_pos is None or not 0 < end_pos < len(clip.words):
            if end_pos == 0 and not start_raw and not normalized.get("excise_ranges"):
                normalized.pop("trim_end_before_word_index", None)
                normalized.pop("expected_end_before_word", None)
                drops = normalized.get("drop_clip_ids")
                drop_list = list(drops) if isinstance(drops, list) else []
                if clip_id not in drop_list:
                    drop_list.append(clip_id)
                normalized["drop_clip_ids"] = drop_list
                for key in ("clip_id", "expected_start_word"):
                    normalized.pop(key, None)
                return normalized, ""
            return None, "trim_index_out_of_range"
        expected_end = normalized.get("expected_end_before_word")
        actual_end = clip.words[end_pos].text
        if (
            isinstance(expected_end, str)
            and expected_end
            and not _word_text_matches(actual_end, expected_end)
        ):
            return None, "trim_word_mismatch"
        normalized["trim_end_before_word_index"] = end_pos
        normalized["expected_end_before_word"] = actual_end
    if start_pos is not None and end_pos is not None and start_pos >= end_pos:
        return None, "trim_bounds_conflict"
    raw_ranges = normalized.get("excise_ranges")
    if isinstance(raw_ranges, list) and raw_ranges:
        cleaned_ranges: list[dict[str, object]] = []
        for raw_range in raw_ranges:
            if not isinstance(raw_range, Mapping):
                continue
            range_start = _resolve_word_position(clip, raw_range.get("start_word_index"))
            range_end = _resolve_word_position(
                clip,
                raw_range.get("end_before_word_index"),
                allow_end=True,
            )
            if (
                range_start is None
                or range_end is None
                or not 0 <= range_start < range_end <= len(clip.words)
            ):
                return None, "trim_index_out_of_range"
            if range_start == 0 and range_end == len(clip.words):
                return None, "excision_removes_clip"
            expected_start = raw_range.get("expected_start_word")
            if (
                isinstance(expected_start, str)
                and expected_start
                and not _word_text_matches(clip.words[range_start].text, expected_start)
            ):
                return None, "trim_word_mismatch"
            expected_end = raw_range.get("expected_end_before_word")
            end_check = range_end if range_end < len(clip.words) else range_end - 1
            if (
                isinstance(expected_end, str)
                and expected_end
                and not _word_text_matches(clip.words[end_check].text, expected_end)
            ):
                return None, "trim_word_mismatch"
            cleaned_ranges.append(
                {
                    "start_word_index": range_start,
                    "end_before_word_index": range_end,
                    "expected_start_word": clip.words[range_start].text,
                    "expected_end_before_word": clip.words[end_check].text,
                    "force": bool(raw_range.get("force", True)),
                }
            )
        if not cleaned_ranges:
            normalized.pop("excise_ranges", None)
        else:
            cleaned_ranges.sort(
                key=lambda item: (
                    int(item["start_word_index"]),  # type: ignore[arg-type]
                    int(item["end_before_word_index"]),  # type: ignore[arg-type]
                )
            )
            for left, right in zip(cleaned_ranges, cleaned_ranges[1:], strict=False):
                if int(right["start_word_index"]) < int(  # type: ignore[arg-type]
                    left["end_before_word_index"]  # type: ignore[arg-type]
                ):
                    return None, "overlapping_excisions"
            normalized["excise_ranges"] = cleaned_ranges
    still_trim = any(
        normalized.get(key) is not None
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    )
    if not still_trim and not normalized.get("drop_clip_ids"):
        return None, "no_action"
    if not still_trim:
        for key in (
            "clip_id",
            "expected_start_word",
            "expected_end_before_word",
        ):
            normalized.pop(key, None)
    return normalized, ""


def build_verify_remediation_patch(
    plan: object, verify_report: object, clips: object
) -> dict[str, object]:
    """Compatibility bridge to the deterministic post-verify patch builder."""
    from .planner_build import build_verify_remediation_patch as _impl

    return _impl(plan, verify_report, clips)


def _discard_range_suggestion_seconds(
    item: Mapping[str, object],
) -> tuple[float, float] | None:
    raw = item.get("discard_range_suggestion")
    if isinstance(raw, Mapping):
        for start_key, end_key in (
            ("start_sec", "end_sec"),
            ("source_start_sec", "source_end_sec"),
        ):
            raw_start = raw.get(start_key)
            raw_end = raw.get(end_key)
            if (
                isinstance(raw_start, (int, float))
                and not isinstance(raw_start, bool)
                and isinstance(raw_end, (int, float))
                and not isinstance(raw_end, bool)
                and float(raw_end) > float(raw_start) >= 0.0
            ):
                return float(raw_start), float(raw_end)
        raw_start = raw.get("start_sample")
        raw_end = raw.get("end_sample")
        if (
            isinstance(raw_start, int)
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, int)
            and not isinstance(raw_end, bool)
            and raw_end > raw_start >= 0
        ):
            return raw_start / SAMPLE_RATE, raw_end / SAMPLE_RATE
        return None
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        raw_start, raw_end = raw
        if (
            isinstance(raw_start, (int, float))
            and not isinstance(raw_start, bool)
            and isinstance(raw_end, (int, float))
            and not isinstance(raw_end, bool)
            and float(raw_end) > float(raw_start) >= 0.0
        ):
            return float(raw_start), float(raw_end)
    return None


def _action_from_discard_suggestion(
    item: Mapping[str, object],
    clips_by_id: Mapping[int, AtomicClip],
) -> dict[str, object] | None:
    seconds = _discard_range_suggestion_seconds(item)
    if seconds is None:
        return None
    start_sample = int(round(seconds[0] * SAMPLE_RATE))
    end_sample = int(round(seconds[1] * SAMPLE_RATE))
    overlapping = sorted(
        (
            clip
            for clip in clips_by_id.values()
            if clip.kind == "speech"
            and clip.words
            and any(
                word.end_sample > start_sample
                and word.start_sample < end_sample
                for word in clip.words
            )
        ),
        key=lambda clip: (clip.start_sample, clip.clip_id),
    )
    if not overlapping:
        return None
    drop_ids: list[int] = []
    partial_action: dict[str, object] | None = None
    for clip in overlapping:
        positions = [
            position
            for position, word in enumerate(clip.words)
            if word.end_sample > start_sample
            and word.start_sample < end_sample
        ]
        if not positions:
            continue
        first = min(positions)
        last = max(positions)
        if first == 0 and last == len(clip.words) - 1:
            if clip.clip_id not in drop_ids:
                drop_ids.append(clip.clip_id)
            continue
        if partial_action is not None:
            continue
        if first == 0:
            target = clip.words[last + 1]
            partial_action = {
                "clip_id": clip.clip_id,
                "trim_start_at_word_index": target.index,
                "expected_start_word": target.text,
                "force": True,
            }
        elif last == len(clip.words) - 1:
            target = clip.words[first]
            partial_action = {
                "clip_id": clip.clip_id,
                "trim_end_before_word_index": target.index,
                "expected_end_before_word": target.text,
                "force": True,
            }
        else:
            first_word = clip.words[first]
            end_word = clip.words[last + 1]
            partial_action = {
                "clip_id": clip.clip_id,
                "excise_ranges": [
                    {
                        "start_word_index": first_word.index,
                        "end_before_word_index": end_word.index,
                        "expected_start_word": first_word.text,
                        "expected_end_before_word": end_word.text,
                        "force": True,
                    }
                ],
                "force": True,
            }
    action: dict[str, object] = {}
    if drop_ids:
        action["drop_clip_ids"] = drop_ids
    if partial_action is not None:
        action.update(partial_action)
    return action or None


def build_pending_heard_action(
    item: Mapping[str, object],
    clips: Sequence[AtomicClip] | Mapping[int, AtomicClip],
) -> tuple[dict[str, object] | None, str]:
    """Derive one deterministic actionable entry for a heard item.

    Handles ``suggested_action`` with ``drop_clip_ids``/``discard_clip_ids``,
    word-atomic trims/excisions and falls back to a source-mapped
    ``discard_range_suggestion`` when the primary action is absent or invalid.
    Returns ``(None, reason)`` when nothing is applicable.
    """
    clips_by_id = (
        dict(clips) if isinstance(clips, Mapping) else {clip.clip_id: clip for clip in clips}
    )
    raw_action = item.get("suggested_action")
    action: dict[str, object] = dict(raw_action) if isinstance(raw_action, Mapping) else {}
    if not action:
        for key in (
            "clip_id",
            "drop_clip_ids",
            "discard_clip_ids",
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "expected_start_word",
            "expected_end_before_word",
            "excise_ranges",
            "force",
        ):
            if key in item and item.get(key) not in (None, [], ()):
                action[key] = item[key]
    raw_clip_ids = item.get("clip_ids")
    clip_ids = (
        [
            int(value)
            for value in raw_clip_ids
            if isinstance(value, int) and not isinstance(value, bool)
        ]
        if isinstance(raw_clip_ids, (list, tuple))
        else []
    )
    default_clip_id = clip_ids[0] if clip_ids else None
    normalized: dict[str, object] | None = None
    reason = "no_action"
    if action and action.get("safe") is not False:
        normalized, reason = _normalize_trimmed_action(
            action, clips_by_id, default_clip_id=default_clip_id
        )
    if normalized is None and action and action.get("safe") is not False:
        range_action = _action_from_discard_suggestion(item, clips_by_id)
        if range_action is not None:
            range_clip = range_action.get("clip_id")
            normalized_range, range_reason = _normalize_trimmed_action(
                range_action,
                clips_by_id,
                default_clip_id=(
                    range_clip
                    if isinstance(range_clip, int)
                    and not isinstance(range_clip, bool)
                    else default_clip_id
                ),
            )
            if normalized_range is not None:
                normalized = normalized_range
            elif reason == "no_action":
                reason = range_reason
    if normalized is None:
        if action and action.get("safe") is False:
            return None, "action_not_safe"
        return None, reason
    if normalized.get("drop_clip_ids"):
        normalized.setdefault("bypass_unique_word_recall", True)
        normalized.setdefault("remediation", True)
    if any(
        normalized.get(key) not in (None, [], ())
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    ):
        normalized.setdefault("force", True)
    return normalized, ""


def _annotate_destructive_trim(
    action: dict[str, object],
    clips_by_id: dict[int, AtomicClip],
    ordered_clips: Sequence[AtomicClip],
) -> dict[str, object]:
    """Flag trim suggestions that would drop unique content words.

    If the words a trim would remove contain >= 2 content tokens
    absent from the neighboring kept clips, mark the action with
    ``may_trigger_destructive_drop`` (and, for start trims, the
    safer ``trim_previous_clip_end`` alternative) up front.
    """
    if not isinstance(action, dict):
        return action
    clip_id = action.get("clip_id")
    if not isinstance(clip_id, int):
        return action
    clip = clips_by_id.get(clip_id)
    if clip is None or not clip.words:
        return action
    start_index = action.get("trim_start_at_word_index")
    end_index = action.get("trim_end_before_word_index")
    if isinstance(start_index, int) and not isinstance(start_index, bool):
        kept_for_sim = list(ordered_clips)
        if not any(candidate.clip_id == clip_id for candidate in kept_for_sim):
            kept_for_sim = sorted(
                [*kept_for_sim, clip],
                key=lambda candidate: candidate.start_sample,
            )
        source_by_id = dict(clips_by_id)
        source_by_id.setdefault(clip_id, clip)
        trial_trim: ClipTrim | None
        try:
            trial_trim = ClipTrim(
                clip_id=clip_id,
                trim_start_at_word_index=start_index,
                expected_start_word=(
                    clip.words[start_index].text if 0 <= start_index < len(clip.words) else None
                ),
            )
        except ValueError:
            trial_trim = None
        inversion_warnings = (
            _trim_start_inversions(
                kept_for_sim,
                source_by_id,
                [trial_trim],
                set(),
            )
            if trial_trim is not None
            else []
        )
        if any(warning.clip_id == clip_id for warning in inversion_warnings):
            previous: AtomicClip | None = None
            for candidate in sorted(
                kept_for_sim,
                key=lambda candidate: candidate.start_sample,
            ):
                if candidate.clip_id == clip_id:
                    continue
                if candidate.start_sample >= clip.start_sample:
                    continue
                if clip.start_sample - candidate.start_sample > 30 * SAMPLE_RATE:
                    continue
                previous = candidate
            if previous is not None and previous.words:
                removed_tokens = [
                    token
                    for word in clip.words
                    if word.index < start_index
                    for token in _clip_text_tokens(word.text)
                ]
                previous_tokens = _clip_text_tokens(previous.text)
                prev_token_index = -1
                if removed_tokens and previous_tokens:
                    (
                        match_length,
                        _left_start,
                        prev_token_index,
                        match_content,
                    ) = _longest_common_run(removed_tokens, previous_tokens)
                    if match_length <= 0 or match_content <= 0:
                        if (
                            _tokens_match(previous_tokens[-1], removed_tokens[0])
                            or _phonetic_stumble(
                                previous_tokens[-1],
                                [removed_tokens[0]],
                            )
                            is not None
                        ):
                            prev_token_index = len(previous_tokens) - 1
                        else:
                            prev_token_index = -1
                if prev_token_index >= 0:
                    prev_word_index = _word_index_for_token_index(previous, prev_token_index)
                    prev_word = (
                        next(
                            (word for word in previous.words if word.index == prev_word_index),
                            None,
                        )
                        if prev_word_index is not None
                        else None
                    )
                    if (
                        prev_word is not None
                        and prev_word_index is not None
                        and prev_word_index > 0
                    ):
                        return {
                            "clip_id": previous.clip_id,
                            "trim_end_before_word_index": prev_word_index,
                            "expected_end_before_word": prev_word.text,
                            "force": True,
                            "preferred_alternative": ("trim_previous_clip_end"),
                            "safe_alternative": "trim_previous_clip_end",
                        }
            stripped = {
                key: value
                for key, value in action.items()
                if key
                not in (
                    "trim_start_at_word_index",
                    "expected_start_word",
                )
            }
            if not any(
                key in stripped
                for key in (
                    "trim_end_before_word_index",
                    "excise_ranges",
                    "drop_clip_ids",
                )
            ):
                stripped.pop("clip_id", None)
            stripped["safe_alternative"] = "trim_previous_clip_end"
            return stripped
    if isinstance(start_index, int):
        removed = [word for word in clip.words if word.index < start_index]
        is_start_trim = True
    elif isinstance(end_index, int):
        removed = [word for word in clip.words if word.index >= end_index]
        is_start_trim = False
    else:
        return action
    if not removed:
        return action
    removed_tokens = {
        token
        for word in removed
        for token in _clip_text_tokens(word.text)
        if token not in _STOPWORDS and len(token) >= 3
    }
    if not removed_tokens:
        return action
    position = next(
        (index for index, candidate in enumerate(ordered_clips) if candidate.clip_id == clip_id),
        None,
    )
    neighbor_tokens: set[str] = set()
    if position is not None:
        for neighbor_index in (position - 1, position + 1):
            if 0 <= neighbor_index < len(ordered_clips):
                neighbor_tokens.update(_clip_text_tokens(ordered_clips[neighbor_index].text))
    if len(removed_tokens - neighbor_tokens) < 2:
        return action
    action = dict(action)
    action["may_trigger_destructive_drop"] = True
    if is_start_trim:
        action["preferred_alternative"] = "trim_previous_clip_end"
    return action


_AUTO_APPLY_ORPHAN_CONNECTORS = frozenset(
    {
        "e",
        "ou",
        "de",
        "para",
        "que",
        "com",
        "por",
        "mas",
        "porque",
    }
)


def resolve_plan_status(
    current_status: str,
    *,
    export_blocked: bool,
    verify_passed: bool,
    residual_repetitions: int,
    destructive_drop_warnings: int,
) -> str:
    """Promote a clean reviewed plan out of ``needs_review``."""
    if (
        not export_blocked
        and verify_passed
        and residual_repetitions == 0
        and destructive_drop_warnings == 0
    ):
        return "ok"
    return current_status


_resolve_plan_status = resolve_plan_status


def _auto_apply_result_tokens(
    clip: AtomicClip,
    action: dict[str, object],
) -> list[str]:
    words = list(clip.words)
    clip_id = action.get("clip_id")
    if (
        words
        and isinstance(clip_id, int)
        and not isinstance(clip_id, bool)
        and clip_id == clip.clip_id
    ):
        start_index = action.get("trim_start_at_word_index")
        end_index = action.get("trim_end_before_word_index")
        if isinstance(start_index, int) and not isinstance(start_index, bool):
            words = [word for word in words if word.index >= start_index]
        if isinstance(end_index, int) and not isinstance(end_index, bool):
            words = [word for word in words if word.index < end_index]
        excisions = action.get("excise_ranges")
        if isinstance(excisions, list):
            removed: set[int] = set()
            for item in excisions:
                if not isinstance(item, dict):
                    continue
                raw_start = item.get("start_word_index")
                raw_end = item.get("end_before_word_index")
                if (
                    isinstance(raw_start, int)
                    and not isinstance(raw_start, bool)
                    and isinstance(raw_end, int)
                    and not isinstance(raw_end, bool)
                    and raw_end > raw_start
                ):
                    removed.update(range(raw_start, raw_end))
            if removed:
                words = [word for word in words if word.index not in removed]
    if words:
        return [token for word in words for token in _clip_text_tokens(word.text)]
    return _clip_text_tokens(clip.text)


def _is_auto_apply_enumeration(
    texts: Sequence[str],
) -> bool:
    non_empty = [str(text or "") for text in texts if str(text or "")]
    if len(non_empty) < 2 and not any(
        "," in text or ";" in text or "..." in text or "…" in text for text in non_empty
    ):
        return False
    tokens = [token for text in non_empty for token in _clip_text_tokens(text)]
    if not tokens:
        return False
    ordinals = {token for token in tokens if token in _ORDINALS}
    if len(ordinals) >= 2:
        return True
    digit_tokens = {token for token in tokens if token.isdigit()}
    if len(digit_tokens) >= 2:
        return True
    if ordinals and digit_tokens:
        return True
    if ordinals and len(non_empty) >= 2:
        return True
    raw = " ".join(non_empty).casefold()
    if re.search(r"\b\d+\s*[,;]\s*\d+", raw):
        return True
    parts = [part.strip() for part in re.split(r"[,;]|\.\.\.|…", raw) if part.strip()]
    if len(parts) >= 2:
        part_tokens = [_clip_text_tokens(part) for part in parts]
        verb_like = [
            item[0]
            for item in part_tokens
            if item and len(item[0]) >= 4 and item[0].endswith(("ar", "er", "ir"))
        ]
        if len(verb_like) >= 2:
            return True
        content_parts = [item for item in part_tokens if _clip_content_tokens(item)]
        if len(content_parts) >= 3:
            return True
    return False


def _drop_content_coverage(
    dropped_tokens: Sequence[str],
    kept_tokens: Sequence[str],
) -> tuple[int, float]:
    content = _clip_content_tokens(dropped_tokens)
    if not content:
        return 0, 1.0
    unique_content = list(dict.fromkeys(content))
    matched = sum(
        1
        for token in content
        if any(_tokens_match(token, other) for other in kept_tokens)
    )
    return len(unique_content), matched / len(content)


def _drop_preserves_unique_content(
    dropped_tokens: Sequence[str],
    kept_clips_tokens: Sequence[Sequence[str]],
) -> bool:
    unique_count, _ = _drop_content_coverage(dropped_tokens, [])
    if unique_count < AUTO_DROP_MIN_UNIQUE_CONTENT:
        return True
    reference = [
        token
        for clip_tokens in kept_clips_tokens
        for token in clip_tokens
    ]
    _count, coverage = _drop_content_coverage(
        dropped_tokens,
        reference,
    )
    return coverage + 1e-9 >= AUTO_DROP_MIN_COVERAGE


def _auto_apply_action_safety(
    action: dict[str, object] | None,
    clips: Sequence[AtomicClip],
    *,
    residual_kind: str = "",
    sentence_ids: Sequence[int] = (),
    similarity: float = 1.0,
) -> str | None:
    """Return a blocking reason when an auto-action is semantically unsafe."""
    del residual_kind
    if not action:
        return None
    ordered = sorted(clips, key=lambda item: item.start_sample)
    raw_drops = action.get("drop_clip_ids")
    dropped = {
        int(item)
        for item in (raw_drops or [])
        if isinstance(item, int) and not isinstance(item, bool)
    }
    raw_clip_id = action.get("clip_id")
    action_clip_id = (
        raw_clip_id if isinstance(raw_clip_id, int) and not isinstance(raw_clip_id, bool) else None
    )
    scope_ids = {int(item) for item in sentence_ids if isinstance(item, int)}
    if action_clip_id is not None:
        scope_ids.add(action_clip_id)
    scope_ids.update(dropped)
    if not scope_ids:
        scope_ids = {clip.clip_id for clip in ordered}
    for index, clip in enumerate(ordered):
        if clip.clip_id not in dropped:
            continue
        for neighbor_index in range(index - 1, -1, -1):
            neighbor = ordered[neighbor_index]
            if neighbor.clip_id not in dropped:
                scope_ids.add(neighbor.clip_id)
                break
        for neighbor_index in range(index + 1, len(ordered)):
            neighbor = ordered[neighbor_index]
            if neighbor.clip_id not in dropped:
                scope_ids.add(neighbor.clip_id)
                break
    scope_clips = [clip for clip in ordered if clip.clip_id in scope_ids]
    for clip in scope_clips:
        if clip.clip_id in dropped:
            continue
        if (
            action_clip_id is not None
            and not dropped
            and clip.clip_id != action_clip_id
        ):
            continue
        tokens = _auto_apply_result_tokens(clip, action)
        if not tokens:
            continue
        if tokens[0] in _AUTO_APPLY_ORPHAN_CONNECTORS:
            return f"orphan_connector_start:{clip.clip_id}"
        if tokens[-1] in _AUTO_APPLY_ORPHAN_CONNECTORS:
            return f"orphan_connector_end:{clip.clip_id}"
        if _tokens_leave_dangling_boundary(tokens):
            return f"dangling_boundary_token:{clip.clip_id}"
        if _ungrammatical_seam_reason(tokens) is not None:
            return "ungrammatical_seam"
    dropped_clips = [clip for clip in ordered if clip.clip_id in dropped]
    kept_tokens = [
        _clip_text_tokens(clip.text)
        for clip in ordered
        if clip.clip_id not in dropped
    ]
    if dropped_clips:
        consecutive: list[AtomicClip] = []
        groups: list[list[AtomicClip]] = []
        for clip in ordered:
            if clip.clip_id in dropped:
                consecutive.append(clip)
                continue
            if consecutive:
                groups.append(consecutive)
                consecutive = []
        if consecutive:
            groups.append(consecutive)
        for group in groups:
            group_tokens = [
                token
                for clip in group
                for token in _clip_text_tokens(clip.text)
            ]
            if not _drop_preserves_unique_content(
                group_tokens,
                kept_tokens,
            ):
                return "unique_content_low_coverage"
        for clip in dropped_clips:
            if not _drop_preserves_unique_content(
                _clip_text_tokens(clip.text),
                kept_tokens,
            ):
                return "unique_content_low_coverage"
    if _is_auto_apply_enumeration([clip.text for clip in scope_clips]):
        effective_similarity = float(similarity)
        if len(scope_clips) >= 2:
            token_sets = [_clip_text_tokens(clip.text) for clip in scope_clips]
            pair_similarities = [
                SequenceMatcher(
                    None,
                    " ".join(left),
                    " ".join(right),
                    autojunk=False,
                ).ratio()
                for index, left in enumerate(token_sets)
                for right in token_sets[index + 1 :]
            ]
            if pair_similarities:
                effective_similarity = min(effective_similarity, max(pair_similarities))
        if effective_similarity < 0.85:
            return "enumeration_not_near_exact"
    return None


def _annotate_keep_last_take_action(
    action: dict[str, object] | None,
    clips_by_id: dict[int, AtomicClip],
    *,
    kept_ids: set[int] | None = None,
) -> dict[str, object] | None:
    if not action:
        return action
    targets: set[int] = set()
    raw_drops = action.get("drop_clip_ids")
    if isinstance(raw_drops, list):
        targets.update(
            int(item) for item in raw_drops if isinstance(item, int) and not isinstance(item, bool)
        )
    raw_clip = action.get("clip_id")
    if isinstance(raw_clip, int) and not isinstance(raw_clip, bool):
        targets.add(raw_clip)
    if not targets:
        return action
    available_ids = set(kept_ids) if kept_ids is not None else set(clips_by_id)
    groups = {
        clips_by_id[clip_id].retake_group
        for clip_id in targets
        if clip_id in clips_by_id and clips_by_id[clip_id].retake_group is not None
    }
    keeper_ids: list[int] = []
    for group in groups:
        group_clips = [
            clip
            for clip in clips_by_id.values()
            if clip.retake_group == group and clip.clip_id in available_ids
        ]
        if len(group_clips) < 2:
            continue
        keeper = max(
            group_clips,
            key=lambda clip: (clip.start_sample, clip.clip_id),
        )
        if keeper.clip_id not in targets:
            keeper_ids.append(keeper.clip_id)
    annotated = dict(action)
    raw_existing = annotated.get("keep_last_take_clip_id")
    existing_values = (
        list(raw_existing)
        if isinstance(raw_existing, (list, tuple))
        else [raw_existing]
        if raw_existing is not None
        else []
    )
    invalid_existing = any(
        isinstance(item, int) and not isinstance(item, bool) and item not in available_ids
        for item in existing_values
    )
    if invalid_existing:
        annotated.pop("keep_last_take_clip_id", None)
    if not keeper_ids:
        if invalid_existing:
            annotated.pop("keep_last_take", None)
            if annotated.get("reason") == "keep_last_take":
                annotated.pop("reason", None)
            return annotated
        return action
    annotated["keep_last_take"] = True
    annotated["keep_last_take_clip_id"] = keeper_ids[0] if len(keeper_ids) == 1 else keeper_ids
    if "reason" not in annotated:
        annotated["reason"] = "keep_last_take"
    return annotated


def _similar_sentence_prefix_count(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> int:
    count = 0
    for left_token, right_token in zip(left_tokens, right_tokens, strict=False):
        if not _tokens_match(left_token, right_token):
            break
        count += 1
    return count


def _unordered_content_coverage(
    tokens: Sequence[str],
    reference_tokens: Sequence[str],
) -> float:
    content = _clip_content_tokens(tokens)
    if not content:
        return 0.0
    reference = _clip_content_tokens(reference_tokens)
    if not reference:
        return 0.0
    matched = sum(
        1 for token in content if any(_tokens_match(token, candidate) for candidate in reference)
    )
    return matched / len(content)


def _repeated_tail_start(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> int | None:
    maximum = min(len(left_tokens), len(right_tokens))
    for length in range(maximum, 1, -1):
        suffix = left_tokens[-length:]
        if not any(_is_content_token(token) for token in suffix):
            continue
        for start in range(0, len(right_tokens) - length + 1):
            if all(
                _tokens_match(left_token, right_token)
                for left_token, right_token in zip(
                    suffix,
                    right_tokens[start : start + length],
                    strict=False,
                )
            ):
                return len(left_tokens) - length
    return None


def _similar_sentence_action(
    left: AtomicClip,
    right: AtomicClip,
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
    *,
    score: float,
) -> dict[str, object] | None:
    left_content = _clip_content_tokens(left_tokens)
    right_content = _clip_content_tokens(right_tokens)
    if not left_content or not right_content:
        return None
    left_coverage = _unordered_content_coverage(left_tokens, right_tokens)
    right_coverage = _unordered_content_coverage(right_tokens, left_tokens)
    left_safe = _drop_preserves_unique_content(
        left_tokens,
        [right_tokens],
    )
    right_safe = _drop_preserves_unique_content(
        right_tokens,
        [left_tokens],
    )
    if (
        left_safe
        and left_coverage >= 0.85
        and len(right_content) >= len(left_content) - 1
    ):
        return {"drop_clip_ids": [left.clip_id]}
    tail_start = _repeated_tail_start(left_tokens, right_tokens)
    if tail_start is not None and tail_start > 0:
        trim_action = _trim_end_action_for_token(left, tail_start)
        if trim_action is not None:
            return trim_action
    if right_safe and (
        right_coverage >= 0.85
        or _earlier_complete_take_covers(left, right)
    ):
        return {"drop_clip_ids": [right.clip_id]}
    run_length, left_start, right_start, content = _longest_common_run(left_tokens, right_tokens)
    if run_length >= 3 and content >= 1 and left_start > 0:
        trim_action = _trim_end_action_for_token(left, left_start)
        if trim_action is not None:
            return trim_action
    if (
        left_safe
        and left_coverage >= 0.70
        and len(right_content) >= len(left_content)
    ):
        return {"drop_clip_ids": [left.clip_id]}
    if (
        right_safe
        and right_coverage >= 0.70
        and len(left_content) > len(right_content)
    ):
        return {"drop_clip_ids": [right.clip_id]}
    if (
        right_safe
        and left_start == 0
        and right_start == 0
        and len(left_tokens) > len(right_tokens)
        and right_coverage >= 0.60
    ):
        return {"drop_clip_ids": [right.clip_id]}
    return None


def _clip_gate(
    clips: Sequence[AtomicClip],
    kept_ids: set[int],
    confirmed: set[int],
    *,
    rms_db_10ms: np.ndarray | None = None,
    original_clips_by_id: dict[int, AtomicClip] | None = None,
) -> tuple[list[ResidualRepetition], list[ReviewFlag]]:
    kept = [
        clip
        for clip in sorted(clips, key=lambda item: item.start_sample)
        if clip.clip_id in kept_ids and clip.kind == "speech"
    ]
    dropped_ids = {clip.clip_id for clip in clips if clip.clip_id not in kept_ids}
    residuals: list[ResidualRepetition] = []
    warnings: list[ReviewFlag] = []
    similar_residuals: list[ResidualRepetition] = []
    for left_index in range(len(kept)):
        left = kept[left_index]
        left_tokens = _clip_text_tokens(left.text)
        if len(left_tokens) < 3:
            continue
        for right_index in range(left_index + 1, len(kept)):
            right = kept[right_index]
            if right_index - left_index > 5:
                break
            if abs(right.start_sample - left.start_sample) > 90 * SAMPLE_RATE:
                break
            right_tokens = _clip_text_tokens(right.text)
            if len(right_tokens) < 3:
                continue
            if not _clip_numbers_match(left_tokens, right_tokens):
                continue
            if not _clip_ordinals_match(left_tokens, right_tokens):
                continue
            base_score = SequenceMatcher(
                None,
                " ".join(left_tokens),
                " ".join(right_tokens),
                autojunk=False,
            ).ratio()
            fuzzy_score = _asr_fuzzy_retake_similarity(left_tokens, right_tokens)
            score = fuzzy_score if fuzzy_score >= 0.78 else base_score
            snippet = f"{left.text} | {right.text}"
            if score < 0.65:
                continue
            prefix = _similar_sentence_prefix_count(left_tokens, right_tokens)
            clear_retake = bool(
                abs(right.start_sample - left.start_sample) <= 90 * SAMPLE_RATE
                and (prefix >= 4 or score >= 0.72)
            )
            if not clear_retake:
                warnings.append(
                    ReviewFlag(
                        kind="paraphrase_warning",
                        clip_ids=[left.clip_id, right.clip_id],
                        source_start_sec=left.start_sample / SAMPLE_RATE,
                        source_end_sec=right.end_sample / SAMPLE_RATE,
                        snippet=snippet,
                        note=f"similarity={score:.3f}",
                    )
                )
                continue
            if left.clip_id in confirmed or right.clip_id in confirmed:
                continue
            action = _similar_sentence_action(
                left,
                right,
                left_tokens,
                right_tokens,
                score=score,
            )
            if action is None:
                warnings.append(
                    ReviewFlag(
                        kind="paraphrase_warning",
                        clip_ids=[left.clip_id, right.clip_id],
                        source_start_sec=left.start_sample / SAMPLE_RATE,
                        source_end_sec=right.end_sample / SAMPLE_RATE,
                        snippet=snippet,
                        note=f"similarity={score:.3f}",
                    )
                )
                continue
            similar_residuals.append(
                ResidualRepetition(
                    kind="similar_sentence",
                    sentence_ids=sorted([left.clip_id, right.clip_id]),
                    snippet=snippet,
                    similarity=round(score, 3),
                    suggested_action=action,
                )
            )
    residuals.extend(_containment_residuals(kept, confirmed))
    residuals.extend(_fragmented_residuals(kept, confirmed))
    residuals.extend(
        _boundary_residuals(
            kept,
            confirmed,
            rms_db_10ms=rms_db_10ms,
        )
    )
    residuals.extend(
        _short_boundary_echo_residuals(
            kept,
            confirmed,
            rms_db_10ms=rms_db_10ms,
        )
    )
    residuals.extend(
        _aborted_clip_residuals(
            kept,
            confirmed,
            all_clips=clips,
            dropped_ids=dropped_ids,
            rms_db_10ms=rms_db_10ms,
        )
    )
    residuals.extend(_internal_restart_residuals(kept, confirmed))
    residuals.extend(similar_residuals)
    clips_by_id = {clip.clip_id: clip for clip in clips}
    unique: list[ResidualRepetition] = []
    seen: set[tuple[str, tuple[int, ...]]] = set()
    seen_trim_signatures: set[tuple[object, ...]] = set()
    suggested_drops: set[int] = set()
    for residual in residuals:
        validated_action = _validate_suggested_action(
            residual.suggested_action,
            clips_by_id,
            original_clips_by_id,
        )
        validated_action = _annotate_destructive_trim(validated_action, clips_by_id, kept)
        validated_action = _annotate_keep_last_take_action(
            validated_action,
            clips_by_id,
            kept_ids=kept_ids,
        )
        if validated_action != residual.suggested_action:
            residual = residual.model_copy(update={"suggested_action": validated_action})
        _action = validated_action or {}
        _drops = {
            int(item)
            for item in (_action.get("drop_clip_ids") or [])
            if isinstance(item, int) and not isinstance(item, bool)
        }
        _trim_clip = _action.get("clip_id")
        if isinstance(_trim_clip, int) and _trim_clip in suggested_drops:
            # Coherent resolution: keep the residual, but its
            # action becomes the already-suggested drop.
            validated_action = {"drop_clip_ids": [_trim_clip]}
            residual = residual.model_copy(update={"suggested_action": validated_action})
            _action = validated_action
            _drops = {_trim_clip}
        if _drops:
            # Prefer the drop (earlier/smaller take): convert any
            # trim already kept for a dropped clip into the drop.
            converted: list[ResidualRepetition] = []
            for item in unique:
                _item_action = item.suggested_action or {}
                _item_clip = _item_action.get("clip_id")
                if isinstance(_item_clip, int) and _item_clip in _drops:
                    item = item.model_copy(
                        update={"suggested_action": {"drop_clip_ids": [_item_clip]}}
                    )
                converted.append(item)
            unique = converted
            suggested_drops |= _drops
        trim_signature = _trim_action_signature(_action)
        if trim_signature is not None:
            if trim_signature in seen_trim_signatures:
                continue
            seen_trim_signatures.add(trim_signature)
        key = (residual.kind, tuple(residual.sentence_ids))
        if key in seen:
            continue
        seen.add(key)
        unique.append(residual)

    def _enumerated_residual(residual: ResidualRepetition) -> bool:
        scope = [
            clips_by_id[clip_id]
            for clip_id in residual.sentence_ids
            if clip_id in clips_by_id
        ]
        if len(scope) < 2:
            return False
        return _is_auto_apply_enumeration([clip.text for clip in scope])

    unique = [residual for residual in unique if not _enumerated_residual(residual)]
    for finding in detect_phrase_repetitions(
        kept,
        max_clip_distance=4,
        max_window_sec=45.0,
        min_similarity=0.65,
    ):
        left_id = finding.get("left_clip_id")
        right_id = finding.get("right_clip_id")
        if not isinstance(left_id, int) or isinstance(left_id, bool):
            continue
        if not isinstance(right_id, int) or isinstance(right_id, bool):
            continue
        sentence_ids = sorted(
            {
                int(value)
                for value in (finding.get("clip_ids") or [])
                if isinstance(value, int) and not isinstance(value, bool)
            }
            | {left_id, right_id}
        )
        suggested_action = finding.get("suggested_action")
        if not sentence_ids or not isinstance(suggested_action, dict):
            continue
        action = _validate_suggested_action(
            dict(suggested_action),
            clips_by_id,
            original_clips_by_id,
        )
        if not action:
            continue
        raw_drops = action.get("drop_clip_ids") or action.get("discard_clip_ids")
        drop_ids = {
            int(value)
            for value in (raw_drops or [])
            if isinstance(value, int) and not isinstance(value, bool)
        }
        if any(
            left_id in item.sentence_ids
            and right_id in item.sentence_ids
            and bool(
                {
                    int(value)
                    for value in (
                        (item.suggested_action or {}).get("drop_clip_ids") or []
                    )
                    if isinstance(value, int) and not isinstance(value, bool)
                }
                & drop_ids
            )
            for item in unique
        ):
            continue
        kind = (
            "similar_sentence"
            if finding.get("action_type") == "trim_end"
            or finding.get("reason") != "aborted_retake"
            else "containment_retake"
        )
        unique.append(
            ResidualRepetition(
                kind=kind,
                sentence_ids=sentence_ids,
                snippet=str(finding.get("snippet") or ""),
                similarity=float(finding.get("similarity") or 0.0),
                suggested_action=action,
            )
        )
    return unique, warnings


def _clip_review_flags(
    clips: Sequence[AtomicClip],
    kept_ids: set[int],
) -> list[ReviewFlag]:
    flags: list[ReviewFlag] = []
    for clip in sorted(clips, key=lambda item: item.start_sample):
        if clip.clip_id not in kept_ids:
            continue
        if "NON_SPEECH_AUDIO" in clip.flags:
            flags.append(
                ReviewFlag(
                    kind="non_speech_audio",
                    clip_ids=[clip.clip_id],
                    source_start_sec=clip.start_sample / SAMPLE_RATE,
                    source_end_sec=clip.end_sample / SAMPLE_RATE,
                    snippet=clip.text,
                    note="mantido por padrão; confirme se é música/risada/B-roll",
                )
            )
        if "INTERNAL_STUTTER" in clip.flags:
            flags.append(
                ReviewFlag(
                    kind="internal_stutter",
                    clip_ids=[clip.clip_id],
                    source_start_sec=clip.start_sample / SAMPLE_RATE,
                    source_end_sec=clip.end_sample / SAMPLE_RATE,
                    snippet=clip.text,
                    note="não cortar automaticamente; revisar no Recut",
                )
            )
        if "EMPTY_ASR_CHECK" in clip.flags:
            flags.append(
                ReviewFlag(
                    kind="empty_asr_check",
                    clip_ids=[clip.clip_id],
                    source_start_sec=clip.start_sample / SAMPLE_RATE,
                    source_end_sec=clip.end_sample / SAMPLE_RATE,
                    snippet=clip.text,
                    note="ASR não retornou texto; bloco mantido",
                )
            )
        if "INTERNAL_RESTART" in clip.flags:
            flags.append(
                ReviewFlag(
                    kind="internal_restart",
                    clip_ids=[clip.clip_id],
                    source_start_sec=clip.start_sample / SAMPLE_RATE,
                    source_end_sec=clip.end_sample / SAMPLE_RATE,
                    snippet=clip.text,
                    note="recomeço interno; revisar no Recut",
                )
            )
    return flags


def _short_boundary_echo_residuals(
    kept: Sequence[AtomicClip],
    confirmed: set[int],
    *,
    rms_db_10ms: np.ndarray | None = None,
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    for index, left in enumerate(kept[:-1]):
        right = kept[index + 1]
        left_tokens = _clip_text_tokens(left.text)
        right_tokens = _clip_text_tokens(right.text)
        if not left_tokens or not right_tokens:
            continue
        if left.clip_id in confirmed or right.clip_id in confirmed:
            continue
        if right.start_sample - left.end_sample > 2 * SAMPLE_RATE:
            continue
        strong_terminal = bool(re.search(r"[.!?]\s*$", left.text.strip()))
        raw_left = re.findall(r"[^\W_]+", left.text.casefold())
        raw_right = re.findall(r"[^\W_]+", right.text.casefold())
        edge_match: int | None = None
        exact_edge_match = False
        if raw_left and raw_right:
            left_edge = raw_left[-1]
            if _accent_token(left_edge) == _accent_token(raw_right[0]):
                edge_match = 0
                exact_edge_match = True
            elif (
                raw_right[0] in _LEADING_ARTICLES
                and len(raw_right) >= 2
                and _is_content_token(left_tokens[-1])
                and _accent_token(left_edge) == _accent_token(raw_right[1])
            ):
                edge_match = 1
            else:
                left_edge_raw = ""
                left_parts_raw = left.text.split()
                if left_parts_raw:
                    left_edge_raw = left_parts_raw[-1].casefold()
                edge_match = _phonetic_stumble(
                    left_edge_raw or left_edge,
                    raw_right,
                )
        if exact_edge_match and not strong_terminal and _accent_token(raw_left[-1]) == "um":
            # A lone trailing "um" repeated at the next clip start is
            # ordinary article flow, not a stutter echo. (Other
            # 1-word echoes — "o", "de um", terminal cases — keep
            # blocking as established by the legacy guards.)
            continue
        if edge_match is not None:
            right_first = right.words[0].text.strip() if right.words else ""
            discourse_tag = (
                len(right_tokens) >= 2
                and right_tokens[1] in _DISCOURSE_ECHO_TAGS
                and bool(re.search(r"[.,!?]$", right_first))
            )
            if (
                strong_terminal
                and exact_edge_match
                and len(left_tokens) >= 2
                and (len(raw_right) == 1 or discourse_tag)
            ):
                target_index = 2 if discourse_tag else 1
                if len(right.words) > target_index:
                    target = right.words[target_index]
                    action: dict[str, object] = {
                        "clip_id": right.clip_id,
                        "trim_start_at_word_index": target.index,
                        "expected_start_word": target.text,
                        "force": True,
                    }
                else:
                    action = {
                        "drop_clip_ids": [right.clip_id],
                    }
                residuals.append(
                    ResidualRepetition(
                        kind="short_boundary_echo",
                        sentence_ids=[left.clip_id, right.clip_id],
                        snippet=f"{left.text} | {right.text}",
                        similarity=1.0,
                        suggested_action=action,
                    )
                )
                continue
            if strong_terminal and exact_edge_match and len(left_tokens) >= 2:
                continue
            right_action = (
                None
                if strong_terminal
                else _right_start_trim_action(
                    left,
                    right,
                    exact_edge_match,
                    rms_db_10ms,
                )
            )
            if right_action is not None:
                right_action = _ensure_trim_force(
                    right_action,
                    right,
                    rms_db_10ms,
                )
                residuals.append(
                    ResidualRepetition(
                        kind="short_boundary_echo",
                        sentence_ids=[left.clip_id, right.clip_id],
                        snippet=f"{left.text} | {right.text}",
                        similarity=1.0,
                        suggested_action=right_action,
                    )
                )
                continue
            if len(left_tokens) <= 1 or not left.words:
                action: dict[str, object] = {
                    "drop_clip_ids": [left.clip_id],
                }
            else:
                word_index = _word_index_for_token_index(
                    left,
                    len(left_tokens) - 1,
                )
                expected = (
                    next(
                        (word.text for word in left.words if word.index == word_index),
                        "",
                    )
                    if word_index is not None
                    else ""
                )
                action = (
                    {"drop_clip_ids": [left.clip_id]}
                    if word_index is None
                    else {
                        "clip_id": left.clip_id,
                        "trim_end_before_word_index": word_index,
                        "expected_end_before_word": expected,
                    }
                )
            action = _ensure_trim_force(
                action,
                left,
                rms_db_10ms,
            )
            residuals.append(
                ResidualRepetition(
                    kind="short_boundary_echo",
                    sentence_ids=[left.clip_id, right.clip_id],
                    snippet=f"{left.text} | {right.text}",
                    similarity=1.0,
                    suggested_action=action,
                )
            )
            continue

        target = right
        target_tokens = list(right_tokens)
        bridge: AtomicClip | None = None
        if len(target_tokens) <= 2 and index + 2 < len(kept):
            bridge = right
            target = kept[index + 2]
            target_tokens = [
                *target_tokens,
                *_clip_text_tokens(target.text),
            ]
        ids = {left.clip_id, target.clip_id}
        if bridge is not None:
            ids.add(bridge.clip_id)
        if ids & confirmed:
            continue
        stripped_left = left.text.strip()
        terminal = bool(re.search(r"[.!?]\s*$", stripped_left))
        ellipsis = stripped_left.endswith(("...", "…"))
        right_offsets = (0,) if terminal and not ellipsis else (0, 1, 2)
        length = 0
        start = 0
        for right_offset in right_offsets:
            if right_offset >= len(target_tokens):
                break
            candidate_tokens = target_tokens[right_offset:]
            length, start = _short_boundary_match(
                left_tokens,
                candidate_tokens,
            )
            if length <= 0:
                prefix_match = _content_prefix_match(
                    left_tokens,
                    candidate_tokens,
                )
                if prefix_match is not None:
                    start, length = prefix_match
            if length > 0:
                break
        if length <= 0:
            continue
        matched = left_tokens[start : start + length]
        has_content = any(_is_content_token(token) for token in matched)
        exact_edge_echo = length >= 2 and start + length == len(left_tokens)
        short_left = len(left_tokens) <= 2
        isolated = _ends_with_isolated_token(left.text)
        trailing_particle = (
            len(left_tokens) - (start + length) <= 1 and left_tokens[-1] in _FINAL_PARTICLES
        )
        single_punctuation = length == 1 and _match_has_internal_punctuation(left, start, length)
        if bridge is not None and length < 2:
            continue
        if not (
            exact_edge_echo
            or (length >= 2 and (has_content or exact_edge_echo))
            or (
                length == 1
                and not single_punctuation
                and (short_left or isolated or trailing_particle)
            )
        ):
            continue
        if short_left:
            action = {
                "drop_clip_ids": [left.clip_id],
            }
        else:
            word_index = _word_index_for_token_index(left, start)
            expected = (
                next(
                    (word.text for word in left.words if word.index == word_index),
                    "",
                )
                if word_index is not None
                else ""
            )
            action = (
                {"drop_clip_ids": [left.clip_id]}
                if word_index is None
                else {
                    "clip_id": left.clip_id,
                    "trim_end_before_word_index": word_index,
                    "expected_end_before_word": expected,
                }
            )
        action = _ensure_trim_force(
            action,
            left,
            rms_db_10ms,
        )
        if bridge is not None:
            action["bridge_clip_id"] = bridge.clip_id
        residuals.append(
            ResidualRepetition(
                kind="short_boundary_echo",
                sentence_ids=[left.clip_id, *sorted(ids - {left.clip_id})],
                snippet=f"{left.text} | {target.text}",
                similarity=1.0,
                suggested_action=action,
            )
        )
    return residuals
