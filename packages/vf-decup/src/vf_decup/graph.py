"""Word graph construction and deterministic Layer-1 error detection."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from difflib import SequenceMatcher

import numpy as np
from vf_core.decup_guards import (
    detect_phrase_repetitions,
    is_cough_or_vocal_noise_clip,
)

from .acoustic import (
    BIN_SAMPLES_48K,
    clamp_stretched_word_bounds,
    estimate_hf_noise_floor_db,
    estimate_noise_floor_db,
    expand_word_acoustic_bounds,
)
from .models import (
    PLAN_VERSION,
    SAMPLE_RATE,
    AtomicClip,
    ClipFlag,
    Word,
    WordGraph,
    WordNode,
)

TERMINAL_RE = re.compile(r'[.!?]["\')\]]*$')
WORD_RE = re.compile(r"[a-z0-9]+")
CREDIT_RE = re.compile(
    r"legendas?\s+(?:por|pela|pelo|comunidade|adriana)|"
    r"transcri[cç][aã]o\s+e\s+legendas?|"
    r"amara\.org|inscreva[\s-]?se|"
    r"obrigad[oa]\s+por\s+assistir|"
    r"acesse\s+o\s+(?:link|nosso\s+site)|www\.",
    re.IGNORECASE,
)

PAUSE_SPLIT_SAMPLES = int(0.350 * SAMPLE_RATE)
MAX_CLIP_WORDS = 25
HOTWORD_ECHO_MAX_SEC = 2.2
HOTWORD_ECHO_RATIO = 0.75
ISOLATION_GAP_SAMPLES = int(0.5 * SAMPLE_RATE)
RETAKE_WINDOW_WORDS = 80
RETAKE_WINDOW_SEC = 60.0
SIMILAR_SENTENCE_RATIO = 0.72
MIN_CONTENT_FUZZY_RATIO = 0.80
AV_OFFSET_MAX_SEC = 0.5
CONTENT_PROTECTION_OVERLAP_RATIO = 0.85
CONTENT_PROTECTION_WINDOW_SEC = 90.0
BALANCED_RETAKE_MIN_COVERAGE = 0.85
BALANCED_RETAKE_MIN_DURATION_RATIO = 0.90
BALANCED_RETAKE_WINDOW_SEC = 35.0
STRONG_RETAKE_SIMILARITY = 0.80
STRONG_RETAKE_LENGTH_RATIO = 1.2
STRONG_RETAKE_CONTENT_COVERAGE = 0.90
OPENING_PROTECTION_WINDOW_SEC = 12.0
OPENING_RETAKE_WINDOW_SEC = 25.0
OPENING_MIN_CONTENT_WORDS = 2

FILLER_TOKENS = frozenset(
    {
        "ne",
        "gente",
        "ta",
        "entao",
        "tipo",
        "sabe",
        "cara",
        "ok",
        "okay",
        "ha",
        "eh",
        "uh",
        "ah",
        "ahn",
        "uhm",
        "humm",
        "ahm",
        "m",
        "mmm",
        "ahem",
        "aham",
        "uhum",
        "hum",
        "hmm",
        "cof",
        "tosse",
        "ehem",
        "hem",
        "shh",
    }
)
_FILLER_TOKEN_RE = re.compile(r"(?:h+u*m*|h+m+|m+|u+m{2,}|e+|a+|n+)")
STUTTER_STOPLIST = frozenset(
    {"muito", "bem", "mais", "ja", "devagar", "pouco", "nao", "sem", "nem", "nunca"}
)
_RHETORICAL_INTENSIFIERS = frozenset(
    {
        "muito",
        "mais",
        "menos",
        "bem",
        "melhor",
        "pior",
        "cada",
        "vez",
        "tudo",
        "todo",
        "toda",
        "todos",
        "todas",
        "tanto",
        "tanta",
        "sempre",
        "nunca",
        "ainda",
        "agora",
    }
)
CLICHE_TOKENS = frozenset(
    {"tchau", "obrigado", "obrigada", "teste", "gravando", "valendo", "aham", "cof"}
)
_VOCAL_NOISE_TOKENS = frozenset(
    {
        "ahem",
        "aham",
        "uhum",
        "hum",
        "hmm",
        "cof",
        "tosse",
        "ehem",
        "hem",
        "shh",
    }
)
FILLER_HALLUCINATION_TOKENS = _VOCAL_NOISE_TOKENS
_DECIMAL_PAIR_RE = re.compile(r"\d+\s*[.,]\s*\d+")
STOPWORDS = frozenset(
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
        "dos",
        "das",
        "e",
        "que",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "para",
        "por",
        "com",
        "se",
        "ao",
        "aos",
        "eu",
        "voce",
        "ele",
        "ela",
        "isso",
        "esse",
        "essa",
        "este",
        "esta",
        "gente",
        "acho",
        "tem",
        "ter",
        "foi",
        "sao",
        "ser",
        "mais",
        "muito",
        "nao",
        "sim",
        "mas",
        "ou",
        "como",
        "quando",
        "onde",
        "porque",
    }
)
PT_GRAMMAR_WORDS = frozenset(
    {
        "para",
        "pra",
        "numa",
        "num",
        "com",
        "que",
        "sobre",
        "quando",
        "porque",
        "como",
        "onde",
        "pelo",
        "pela",
        "entre",
        "mais",
        "muito",
        "esse",
        "essa",
        "isso",
        "este",
        "esta",
        "aqui",
        "voce",
        "gente",
        "entao",
        "mas",
        "nao",
        "sim",
        "seu",
        "sua",
        "nosso",
        "nossa",
    }
)
ORDINALS = frozenset(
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
        "first",
        "second",
        "third",
        "fourth",
        "fifth",
        "1st",
        "2nd",
        "3rd",
        "4th",
        "5th",
    }
)
ENUMERATION_MARKERS = frozenset(
    {
        "nao",
        "nunca",
        "sem",
        "outra",
        "outro",
        "outras",
        "outros",
        "nenhum",
        "nenhuma",
        "nem",
        "qualquer",
        "cada",
        "todo",
        "toda",
        "todos",
        "todas",
        "algum",
        "alguma",
        "alguns",
        "algumas",
    }
)


def _fold_ascii(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


def _tokens(text: str) -> list[str]:
    return WORD_RE.findall(_fold_ascii(text))


def _word_token(word: WordNode) -> str:
    tokens = _tokens(word.text)
    if tokens:
        return "".join(tokens)
    return "".join(_tokens(word.norm_text))


def _numbers_match(left: Sequence[str], right: Sequence[str]) -> bool:
    return [token for token in left if token.isdigit()] == [
        token for token in right if token.isdigit()
    ]


def _ordinals_match(left: Sequence[str], right: Sequence[str]) -> bool:
    return {token for token in left if token in ORDINALS} == {
        token for token in right if token in ORDINALS
    }


def _content_tokens(tokens: Sequence[str]) -> set[str]:
    return {
        token
        for token in tokens
        if token not in STOPWORDS and len(token) >= 2
    }


def content_overlap_ratio(
    tokens: Sequence[str],
    adjacent_tokens: Sequence[str],
) -> float:
    content = _content_tokens(tokens)
    if not content:
        return 0.0
    adjacent_content = _content_tokens(adjacent_tokens)
    return len(content & adjacent_content) / len(content)


def should_protect_content_node(
    tokens: Sequence[str],
    adjacent_tokens: Sequence[str],
    *,
    glossary_tokens: set[str] | frozenset[str] = frozenset(),
) -> bool:
    """Protect unique content nodes unless a kept neighbour covers them."""
    content = _content_tokens(tokens)
    glossary_in_tokens = {
        token for token in tokens if token in glossary_tokens
    }
    if not content and not glossary_in_tokens:
        return False
    if len(content) < 2 and not glossary_in_tokens:
        return False
    if content and (
        content_overlap_ratio(tokens, adjacent_tokens)
        < CONTENT_PROTECTION_OVERLAP_RATIO
    ):
        return True
    if glossary_in_tokens and not (
        glossary_in_tokens <= _content_tokens(adjacent_tokens)
    ):
        return True
    return False


def _content_coverage_ratio(
    tokens: Sequence[str],
    later_tokens: Sequence[str],
) -> float:
    content = _content_tokens(tokens)
    if not content:
        return 0.0
    return len(content & _content_tokens(later_tokens)) / len(content)


def retake_content_preserved(
    tokens: Sequence[str],
    reference_tokens: Sequence[str],
    *,
    min_coverage: float = BALANCED_RETAKE_MIN_COVERAGE,
    min_similarity: float = STRONG_RETAKE_SIMILARITY,
    clip_duration_samples: int | None = None,
    reference_duration_samples: int | None = None,
) -> bool:
    """True when nearby speech covers the clip content without losing words.

    Lexical coverage is mandatory (no similarity-only shortcut); when
    durations are provided the kept take must also preserve at least 90% of
    the candidate take duration.
    """
    del min_similarity
    content = _content_tokens(tokens)
    if len(content) < 2:
        return True
    if _content_coverage_ratio(tokens, reference_tokens) + 1e-9 < min_coverage:
        return False
    if (
        clip_duration_samples is not None
        and reference_duration_samples is not None
        and reference_duration_samples + 1e-9
        < BALANCED_RETAKE_MIN_DURATION_RATIO * clip_duration_samples
    ):
        return False
    return True


def _opening_has_aborted_marker(
    opening_tokens: Sequence[str],
    opening_text: str | None = None,
    opening_aborted: bool = False,
) -> bool:
    if opening_aborted:
        return True
    if opening_text is not None and str(opening_text).strip().endswith(
        ("...", "…")
    ):
        return True
    return any(
        str(token).strip().endswith(("...", "…"))
        for token in opening_tokens
    )


def _opening_exact_prefix_length(
    opening_tokens: Sequence[str],
    later_tokens: Sequence[str],
) -> int:
    matched = 0
    for left_token, right_token in zip(
        opening_tokens, later_tokens, strict=False
    ):
        if not left_token or left_token != right_token:
            break
        matched += 1
    return matched


def opening_retake_is_proven(
    opening_tokens: Sequence[str],
    later_tokens: Sequence[str],
    *,
    opening_start_sample: int | None = None,
    later_start_sample: int | None = None,
    opening_text: str | None = None,
    opening_aborted: bool = False,
) -> bool:
    """Return whether a later take proves an opening retake."""
    left = [token for token in opening_tokens if token]
    right = [token for token in later_tokens if token]
    if not left or not right:
        return False
    if later_start_sample is not None:
        if opening_start_sample is not None and later_start_sample <= opening_start_sample:
            return False
        max_later = (
            (opening_start_sample or 0)
            + int(round(OPENING_RETAKE_WINDOW_SEC * SAMPLE_RATE))
        )
        if later_start_sample > max_later:
            return False
    if _opening_has_aborted_marker(
        opening_tokens,
        opening_text,
        opening_aborted,
    ):
        return True
    if _opening_exact_prefix_length(left, right) >= 4:
        return True
    if len(right) + 1e-9 < STRONG_RETAKE_LENGTH_RATIO * len(left):
        return False
    if _content_coverage_ratio(left, right) + 1e-9 < STRONG_RETAKE_CONTENT_COVERAGE:
        return False
    left_text = " ".join(left)
    right_text = " ".join(right)
    ratio = SequenceMatcher(
        None,
        left_text,
        right_text,
        autojunk=False,
    ).ratio()
    if len(right) > len(left):
        prefix_ratio = SequenceMatcher(
            None,
            left_text,
            " ".join(right[: len(left)]),
            autojunk=False,
        ).ratio()
        ratio = max(ratio, prefix_ratio)
    return ratio + 1e-9 >= STRONG_RETAKE_SIMILARITY


def _opening_block_word_indices(
    words: Sequence[WordNode],
    tokens: Sequence[str],
    clips: Sequence[AtomicClip],
) -> set[int]:
    """Return word indices of the first real opening sentence (<= 10 s)."""
    if not words:
        return set()
    window_samples = int(round(OPENING_PROTECTION_WINDOW_SEC * SAMPLE_RATE))
    start_index = 0
    content: set[str] = set()
    for index, word in enumerate(words):
        if (
            start_index == 0
            and not content
            and word.acoustic_start_sample > window_samples
        ):
            break
        token = tokens[index]
        if (
            token
            and token not in STOPWORDS
            and len(token) >= 2
            and "HALLUCINATION" not in word.flags
        ):
            content.add(token)
        if word.is_sentence_end:
            group = range(start_index, index + 1)
            if (
                len(content) >= OPENING_MIN_CONTENT_WORDS
                and any(
                    words[item].acoustic_start_sample <= window_samples
                    for item in group
                )
            ):
                return set(group)
            start_index = index + 1
            content = set()
    for clip in sorted(
        (item for item in clips if item.kind == "speech"),
        key=lambda item: (item.start_sample, item.clip_id),
    ):
        indices = [
            index
            for index, word in enumerate(words)
            if word.clip_id == clip.clip_id
        ]
        if not indices:
            continue
        first_start = min(words[index].acoustic_start_sample for index in indices)
        if first_start > window_samples:
            continue
        clip_tokens = [
            tokens[index]
            for index in indices
            if tokens[index] and "HALLUCINATION" not in words[index].flags
        ]
        if len(_content_tokens(clip_tokens)) >= OPENING_MIN_CONTENT_WORDS:
            return set(indices)
    return set()


def _opening_retake_proven_after(
    words: Sequence[WordNode],
    clips: Sequence[AtomicClip],
    opening_indices: set[int],
) -> bool:
    """True when a later take within 30 s strictly proves the opening retake."""
    if not opening_indices:
        return False
    tokens = [_word_token(word) for word in words]
    opening_tokens = [
        tokens[index] for index in sorted(opening_indices) if tokens[index]
    ]
    if not opening_tokens:
        return False
    opening_clip_ids = {words[index].clip_id for index in opening_indices}
    opening_start = min(
        words[index].acoustic_start_sample for index in opening_indices
    )
    max_later = opening_start + int(
        round(OPENING_RETAKE_WINDOW_SEC * SAMPLE_RATE)
    )
    opening_text = " ".join(
        words[index].text
        for index in sorted(opening_indices)
        if words[index].text
    )
    opening_aborted = any(
        clip.clip_id in opening_clip_ids
        and (
            "ABORTED" in clip.flags
            or clip.text.strip().endswith(("...", "…"))
        )
        for clip in clips
    )
    for clip in sorted(
        (item for item in clips if item.kind == "speech"),
        key=lambda item: (item.start_sample, item.clip_id),
    ):
        if clip.clip_id in opening_clip_ids:
            continue
        if clip.start_sample <= opening_start or clip.start_sample > max_later:
            continue
        clip_tokens = _tokens(clip.text)
        if not clip_tokens:
            clip_tokens = [
                tokens[index]
                for index, word in enumerate(words)
                if word.clip_id == clip.clip_id and tokens[index]
            ]
        if opening_retake_is_proven(
            opening_tokens,
            clip_tokens,
            opening_start_sample=opening_start,
            later_start_sample=clip.start_sample,
            opening_text=opening_text,
            opening_aborted=opening_aborted,
        ):
            return True
    return False


def _is_enumerated_text_pair(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    left_ordinals = {token for token in left_tokens if token in ORDINALS}
    right_ordinals = {token for token in right_tokens if token in ORDINALS}
    if left_ordinals and right_ordinals and left_ordinals != right_ordinals:
        return True
    left_digits = {token for token in left_tokens if token.isdigit()}
    right_digits = {token for token in right_tokens if token.isdigit()}
    if left_digits and right_digits and left_digits != right_digits:
        return True
    if {
        token for token in ORDINALS
        if token in left_tokens or token in right_tokens
    } and {
        token for token in left_tokens + right_tokens if token.isdigit()
    }:
        return True
    return _is_enumeration_pair(left_tokens, right_tokens)


def _is_enumeration_pair(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    prefix_len = 0
    for left_token, right_token in zip(left_tokens, right_tokens, strict=False):
        if left_token != right_token:
            break
        prefix_len += 1
    if prefix_len == 0 or left_tokens[0] not in ENUMERATION_MARKERS:
        return False
    if prefix_len == 1:
        marker = left_tokens[0]
        left_rest = [
            token
            for token in left_tokens[1:]
            if token and token != marker and token not in STOPWORDS
        ]
        right_rest = [
            token
            for token in right_tokens[1:]
            if token and token != marker and token not in STOPWORDS
        ]
        if not left_rest or not right_rest:
            return False
        return left_rest[0] != right_rest[0]
    if prefix_len < 2:
        return False
    left_content = _content_tokens(left_tokens[prefix_len:])
    right_content = _content_tokens(right_tokens[prefix_len:])
    return bool(
        left_content
        and right_content
        and left_content.isdisjoint(right_content)
    )


def _token_similar(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) < 3 or len(right) < 3:
        return False
    return SequenceMatcher(None, left, right).ratio() >= MIN_CONTENT_FUZZY_RATIO


def _content_prefix_matches(
    left: Sequence[str],
    right: Sequence[str],
) -> int:
    left_content = [token for token in left if token not in STOPWORDS]
    right_content = [token for token in right if token not in STOPWORDS]
    matched = 0
    for left_token, right_token in zip(left_content, right_content, strict=False):
        if not _token_similar(left_token, right_token):
            break
        matched += 1
    return matched


def _prepare_words(
    aligned_words: Sequence[WordNode],
    *,
    av_start_offset_sec: float,
    media_samples: int,
) -> list[WordNode]:
    offset_sec = max(-AV_OFFSET_MAX_SEC, min(av_start_offset_sec, AV_OFFSET_MAX_SEC))
    offset_samples = int(round(offset_sec * SAMPLE_RATE))
    shifted: list[WordNode] = []
    for word in aligned_words:
        updates: dict[str, object] = {}
        for field_name in (
            "phonetic_start_sample",
            "phonetic_end_sample",
            "acoustic_start_sample",
            "acoustic_end_sample",
        ):
            value = getattr(word, field_name) + offset_samples
            updates[field_name] = max(0, min(int(value), max(0, media_samples)))
        if int(updates["phonetic_end_sample"]) <= int(updates["phonetic_start_sample"]):
            updates["phonetic_end_sample"] = int(updates["phonetic_start_sample"]) + 1
        if int(updates["acoustic_end_sample"]) <= int(updates["acoustic_start_sample"]):
            updates["acoustic_end_sample"] = int(updates["acoustic_start_sample"]) + 1
        shifted.append(word.model_copy(update=updates))
    return shifted


def _speech_clip_groups(words: Sequence[WordNode]) -> list[list[int]]:
    groups: list[list[int]] = []
    current: list[int] = []
    for index, word in enumerate(words):
        if current:
            previous = words[current[-1]]
            gap = word.acoustic_start_sample - previous.acoustic_end_sample
            if (
                previous.is_sentence_end
                or gap >= PAUSE_SPLIT_SAMPLES
                or len(current) >= MAX_CLIP_WORDS
            ):
                groups.append(current)
                current = []
        current.append(index)
    if current:
        groups.append(current)
    return groups


def _peak_db(
    start_sample: int,
    end_sample: int,
    rms_db_10ms: np.ndarray,
) -> float:
    if rms_db_10ms.size == 0:
        return -20.0
    start_bin = max(0, start_sample // BIN_SAMPLES_48K)
    end_bin = min(
        int(rms_db_10ms.size),
        max(start_bin + 1, int(np.ceil(end_sample / BIN_SAMPLES_48K))),
    )
    if start_bin >= end_bin:
        return -20.0
    values = rms_db_10ms[start_bin:end_bin]
    finite = values[np.isfinite(values)]
    return float(np.max(finite)) if finite.size else -20.0


def _add_word_flag(word: WordNode, flag: ClipFlag) -> None:
    if flag not in word.flags:
        word.flags = [*word.flags, flag]


def _add_clip_flag(clip: AtomicClip, flag: ClipFlag) -> None:
    if flag not in clip.flags:
        clip.flags = [*clip.flags, flag]


def _glossary_token_set(glossary: str | Sequence[str] | None) -> frozenset[str]:
    if glossary is None:
        return frozenset()
    raw_terms = [glossary] if isinstance(glossary, str) else list(glossary)
    return frozenset(
        token
        for term in raw_terms
        for token in _tokens(str(term))
        if token
    )


def _short_clip_repeat_is_proven(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    content_common = {
        token
        for token in left_tokens
        if token not in STOPWORDS and len(token) >= 2
    } & {
        token
        for token in right_tokens
        if token not in STOPWORDS and len(token) >= 2
    }
    if len(content_common) < 2:
        return False
    ratio = SequenceMatcher(
        None,
        " ".join(left_tokens),
        " ".join(right_tokens),
        autojunk=False,
    ).ratio()
    if ratio >= SIMILAR_SENTENCE_RATIO:
        return True
    return (
        _content_prefix_matches(left_tokens, right_tokens) >= 2
        or _content_prefix_matches(right_tokens, left_tokens) >= 2
    )


def _mark_hallucinations(
    words: list[WordNode],
    clips: list[AtomicClip],
    *,
    hotwords: str | None,
    rms_db_10ms: np.ndarray,
    noise_floor_db: float,
    glossary_tokens: frozenset[str] = frozenset(),
) -> None:
    words_by_clip: dict[int, list[int]] = {}
    for index, word in enumerate(words):
        words_by_clip.setdefault(word.clip_id, []).append(index)
    speech_clips = [clip for clip in clips if clip.kind == "speech"]
    edge_clip_ids = (
        {speech_clips[0].clip_id, speech_clips[-1].clip_id}
        if speech_clips
        else set()
    )

    for clip in clips:
        if clip.kind != "speech":
            continue
        word_indices = words_by_clip.get(clip.clip_id, [])
        if not word_indices:
            continue
        clip_text = " ".join(words[index].text for index in word_indices)
        if CREDIT_RE.search(_fold_ascii(clip_text)):
            for index in word_indices:
                _add_word_flag(words[index], "HALLUCINATION")
        clip_tokens = [
            token
            for index in word_indices
            for token in (_tokens(words[index].text) or [_word_token(words[index])])
        ]
        if clip_tokens and all(
            token in _VOCAL_NOISE_TOKENS for token in clip_tokens
        ):
            for index in word_indices:
                _add_word_flag(words[index], "HALLUCINATION")
                words[index].flags = [
                    flag
                    for flag in words[index].flags
                    if flag != "INTERNAL_STUTTER"
                ]
            _add_clip_flag(clip, "HALLUCINATION")
            clip.flags = [
                flag
                for flag in clip.flags
                if flag != "INTERNAL_STUTTER"
            ]
            continue

    hotword_tokens = {
        token for token in _tokens(hotwords or "") if token
    }
    if hotword_tokens:
        for start in range(len(words)):
            span_tokens: list[str] = []
            for end in range(start, min(len(words), start + 8)):
                span_tokens.extend(_tokens(words[end].text) or [_word_token(words[end])])
                duration = (
                    words[end].acoustic_end_sample
                    - words[start].acoustic_start_sample
                ) / SAMPLE_RATE
                if duration > HOTWORD_ECHO_MAX_SEC:
                    break
                if len(span_tokens) < 2:
                    continue
                if any(token in PT_GRAMMAR_WORDS for token in span_tokens):
                    continue
                if any(token in glossary_tokens for token in span_tokens):
                    continue
                matched = sum(
                    1 for token in span_tokens if token in hotword_tokens
                )
                if matched / len(span_tokens) >= HOTWORD_ECHO_RATIO:
                    for index in range(start, end + 1):
                        _add_word_flag(words[index], "HALLUCINATION")

    for index, word in enumerate(words):
        token = _word_token(word)
        previous = words[index - 1] if index > 0 else None
        following = words[index + 1] if index + 1 < len(words) else None
        before_gap = (
            word.acoustic_start_sample - previous.acoustic_end_sample
            if previous is not None
            else ISOLATION_GAP_SAMPLES
        )
        after_gap = (
            following.acoustic_start_sample - word.acoustic_end_sample
            if following is not None
            else ISOLATION_GAP_SAMPLES
        )
        isolated_left = before_gap >= ISOLATION_GAP_SAMPLES
        isolated_right = after_gap >= ISOLATION_GAP_SAMPLES
        isolated_both = isolated_left and isolated_right
        isolated_any = isolated_left or isolated_right
        if token in CLICHE_TOKENS:
            clip_word_count = len(words_by_clip.get(word.clip_id, []))
            low_confidence = (
                word.asr_prob is not None and word.asr_prob < 0.5
            )
            if clip_word_count <= 2 and (
                isolated_both
                or word.clip_id in edge_clip_ids
                or low_confidence
            ):
                _add_word_flag(word, "HALLUCINATION")
            continue
        if word.align_score < 0.15:
            start_bin = max(0, word.acoustic_start_sample // BIN_SAMPLES_48K)
            end_bin = min(
                int(rms_db_10ms.size),
                max(start_bin + 1, int(np.ceil(word.acoustic_end_sample / BIN_SAMPLES_48K))),
            )
            peak = -80.0
            if start_bin < end_bin:
                segment = rms_db_10ms[start_bin:end_bin]
                finite = segment[np.isfinite(segment)]
                if finite.size:
                    peak = float(np.max(finite))
            if isolated_any and peak <= noise_floor_db + 4.0:
                _add_word_flag(word, "HALLUCINATION")



def _is_split_decimal_pair(left: WordNode, right: WordNode) -> bool:
    combined = f"{left.text.strip()} {right.text.strip()}"
    return bool(_DECIMAL_PAIR_RE.search(combined))


def _mark_stutters(words: list[WordNode]) -> None:
    for left, right in zip(words, words[1:], strict=False):
        if (
            "HALLUCINATION" in left.flags
            or "HALLUCINATION" in right.flags
        ):
            continue
        left_token = _word_token(left)
        right_token = _word_token(right)
        if (
            len(left_token) < 2
            or not left_token.isalpha()
            or left_token != right_token
        ):
            continue
        if (
            left_token in STUTTER_STOPLIST
            or left_token in _VOCAL_NOISE_TOKENS
        ):
            continue
        if _is_split_decimal_pair(left, right):
            continue
        _add_word_flag(left, "INTERNAL_STUTTER")
        _add_word_flag(right, "INTERNAL_STUTTER")


def sanitize_internal_stutter_flags(
    words: Sequence[WordNode],
    clips: Sequence[AtomicClip],
) -> None:
    """Enforce strict adjacent-pair ``INTERNAL_STUTTER`` invariants.

    A clip with fewer than two alphabetic tokens is never a stutter, and a
    repeated word separated by any distinct substantive token (anaphoric or
    rhetorical enumeration) is never a stutter.  Stale cached flags are
    removed from both words and clips.
    """
    words_by_clip: dict[int, list[tuple[int, WordNode]]] = {}
    for index, word in enumerate(words):
        words_by_clip.setdefault(int(word.clip_id), []).append((index, word))
    allowed_word_ids: set[int] = set()
    for clip in clips:
        ordered = sorted(
            words_by_clip.get(int(clip.clip_id), []),
            key=lambda item: (
                int(getattr(item[1], "index_in_clip", item[0])),
                int(getattr(item[1], "word_id", item[0])),
            ),
        )
        clip_tokens = [
            token
            for _index, word in ordered
            for token in (_tokens(word.text) or [_word_token(word)])
            if len(token) >= 2 and token.isalpha()
        ]
        allow_stutter = (
            clip.kind == "speech"
            and "HALLUCINATION" not in clip.flags
            and len(clip_tokens) >= 2
        )
        for (_left_index, left_word), (_right_index, right_word) in zip(
            ordered,
            ordered[1:],
            strict=False,
        ):
            if not allow_stutter:
                break
            left_token = _word_token(left_word)
            right_token = _word_token(right_word)
            if (
                len(left_token) < 2
                or not left_token.isalpha()
                or left_token != right_token
                or left_token in STUTTER_STOPLIST
                or left_token in _VOCAL_NOISE_TOKENS
                or _is_split_decimal_pair(left_word, right_word)
            ):
                continue
            allowed_word_ids.add(int(left_word.word_id))
            allowed_word_ids.add(int(right_word.word_id))
        has_allowed_pair = any(
            int(word.word_id) in allowed_word_ids for _index, word in ordered
        )
        explicit_single_content = bool(
            not has_allowed_pair
            and clip.kind == "speech"
            and "INTERNAL_STUTTER" in clip.flags
            and len(clip_tokens) == 1
            and clip_tokens[0] not in STOPWORDS
            and clip_tokens[0] not in _VOCAL_NOISE_TOKENS
        )
        clip_flags = [
            flag for flag in clip.flags if flag != "INTERNAL_STUTTER"
        ]
        if has_allowed_pair or explicit_single_content:
            clip_flags.append("INTERNAL_STUTTER")
        clip.flags = clip_flags
    for word in words:
        flags = [
            flag for flag in word.flags if flag != "INTERNAL_STUTTER"
        ]
        if int(word.word_id) in allowed_word_ids:
            flags.append("INTERNAL_STUTTER")
        word.flags = flags


def clip_has_active_internal_stutter(
    clip: AtomicClip,
    words: Sequence[WordNode],
) -> bool:
    """Return whether a clip still has an active adjacent stutter pair."""
    if clip.kind != "speech":
        return False
    ordered = sorted(
        (
            word
            for word in words
            if int(word.clip_id) == int(clip.clip_id) and not word.dropped
        ),
        key=lambda word: (
            int(getattr(word, "index_in_clip", 0)),
            int(getattr(word, "word_id", 0)),
        ),
    )
    for left_word, right_word in zip(ordered, ordered[1:], strict=False):
        left_token = _word_token(left_word)
        right_token = _word_token(right_word)
        if (
            len(left_token) < 2
            or not left_token.isalpha()
            or left_token != right_token
            or left_token in STUTTER_STOPLIST
            or left_token in _VOCAL_NOISE_TOKENS
            or _is_split_decimal_pair(left_word, right_word)
        ):
            continue
        return True
    return False


def _mark_retakes(
    words: list[WordNode],
    clips: list[AtomicClip],
) -> None:
    if len(words) < 2:
        return
    tokens = [_word_token(word) for word in words]
    clip_by_id = {clip.clip_id: clip for clip in clips}
    next_group = 0
    for clip in clips:
        if clip.retake_group is not None:
            next_group = max(next_group, clip.retake_group + 1)
    max_time = RETAKE_WINDOW_SEC * SAMPLE_RATE
    marked_pairs: set[tuple[int, int]] = set()
    opening_indices = _opening_block_word_indices(words, tokens, clips)
    opening_tokens = [
        tokens[index] for index in sorted(opening_indices) if tokens[index]
    ]
    opening_clip_ids = {words[index].clip_id for index in opening_indices}
    opening_start_sample = (
        min(words[index].acoustic_start_sample for index in opening_indices)
        if opening_indices
        else None
    )
    opening_text = (
        " ".join(
            words[index].text
            for index in sorted(opening_indices)
            if words[index].text
        )
        if opening_indices
        else ""
    )
    opening_aborted = any(
        clip.clip_id in opening_clip_ids
        and (
            "ABORTED" in clip.flags
            or clip.text.strip().endswith(("...", "…"))
        )
        for clip in clips
    )

    def _retake_guard_allows(
        left_indices: Sequence[int],
        right_indices: Sequence[int],
    ) -> bool:
        if not opening_indices or not any(
            index in opening_indices for index in left_indices
        ):
            return True
        right_clip_ids = {
            words[index].clip_id
            for index in right_indices
            if index < len(words)
        }
        if right_clip_ids and right_clip_ids <= opening_clip_ids:
            return False
        later_tokens = [
            tokens[index]
            for index in range(len(words))
            if words[index].clip_id in right_clip_ids and tokens[index]
        ]
        if not later_tokens:
            later_tokens = [
                tokens[index]
                for index in right_indices
                if index < len(tokens) and tokens[index]
            ]
        later_start_sample = min(
            (
                words[index].acoustic_start_sample
                for index in right_indices
                if index < len(words)
            ),
            default=None,
        )
        return opening_retake_is_proven(
            opening_tokens,
            later_tokens,
            opening_start_sample=opening_start_sample,
            later_start_sample=later_start_sample,
            opening_text=opening_text,
            opening_aborted=opening_aborted,
        )

    def mark_retake(left_indices: Sequence[int], right_indices: Sequence[int]) -> None:
        nonlocal next_group
        all_indices = [*left_indices, *right_indices]
        same_clip = len({words[index].clip_id for index in all_indices}) == 1
        retake_tokens = [tokens[index] for index in all_indices if tokens[index]]
        intensifier_only = bool(retake_tokens) and all(
            token in STOPWORDS or token in _RHETORICAL_INTENSIFIERS
            for token in retake_tokens
        )
        for index in all_indices:
            _add_word_flag(words[index], "RETAKE_CANDIDATE")
            if same_clip and not intensifier_only:
                _add_word_flag(words[index], "INTERNAL_RESTART")
        involved_clips: list[AtomicClip] = []
        for index in all_indices:
            clip = clip_by_id.get(words[index].clip_id)
            if clip is not None and clip not in involved_clips:
                involved_clips.append(clip)
        group = next(
            (
                clip.retake_group
                for clip in involved_clips
                if clip.retake_group is not None
            ),
            None,
        )
        if group is None:
            group = next_group
            next_group += 1
        for clip in involved_clips:
            clip.retake_group = group
            _add_clip_flag(clip, "RETAKE_CANDIDATE")
            if same_clip and not intensifier_only:
                _add_clip_flag(clip, "INTERNAL_RESTART")

    for right_start in range(1, len(words)):
        lookback = max(0, right_start - RETAKE_WINDOW_WORDS)
        for left_start in range(lookback, right_start):
            pair_key = (left_start, right_start)
            if pair_key in marked_pairs:
                continue
            if (
                words[right_start].acoustic_start_sample
                - words[left_start].acoustic_start_sample
                > max_time
            ):
                continue
            max_prefix = min(
                len(words) - right_start,
                right_start - left_start,
                8,
            )
            exact_prefix = 0
            for offset in range(max_prefix):
                if not tokens[left_start + offset]:
                    break
                if tokens[left_start + offset] != tokens[right_start + offset]:
                    break
                exact_prefix += 1
            left_seq = tokens[left_start : left_start + max_prefix]
            right_seq = tokens[right_start : right_start + max_prefix]
            content_matches = _content_prefix_matches(left_seq, right_seq)
            prefix_span = max(exact_prefix, 2)
            left_ext = tokens[
                left_start : min(
                    right_start,
                    left_start + prefix_span + 4,
                )
            ]
            right_ext = tokens[
                right_start : min(
                    len(words),
                    right_start + prefix_span + 4,
                )
            ]
            left_clip = clip_by_id.get(words[left_start].clip_id)
            right_clip = clip_by_id.get(words[right_start].clip_id)
            if (
                left_clip is not None
                and right_clip is not None
                and left_clip.clip_id != right_clip.clip_id
                and _is_enumerated_text_pair(
                    _tokens(left_clip.text),
                    _tokens(right_clip.text),
                )
            ):
                continue
            if _is_enumeration_pair(left_ext, right_ext):
                continue
            if exact_prefix >= 3:
                prefix_tokens = tokens[
                    left_start : left_start + exact_prefix
                ]
                if not any(
                    token
                    and token not in STOPWORDS
                    and token not in _RHETORICAL_INTENSIFIERS
                    for token in prefix_tokens
                ):
                    continue
            elif content_matches < 2:
                continue
            left_compare = tokens[left_start : left_start + prefix_span]
            right_compare = tokens[right_start : right_start + prefix_span]
            if not _numbers_match(left_compare, right_compare):
                continue
            if not _ordinals_match(left_compare, right_compare):
                continue
            length = max(prefix_span, 2)
            if right_start + length > len(words):
                length = len(words) - right_start
            if length < 2:
                continue
            left_indices = list(range(left_start, min(len(words), left_start + length)))
            right_indices = list(range(right_start, min(len(words), right_start + length)))
            if not left_indices or not right_indices:
                continue
            marked_pairs.add(pair_key)
            mark_retake(left_indices, right_indices)
            break

    speech_clips = [clip for clip in clips if clip.kind == "speech"]
    for left_index, left in enumerate(speech_clips):
        left_tokens = _tokens(left.text)
        if len(left_tokens) < 2:
            continue
        for right in speech_clips[left_index + 1 :]:
            if right.start_sample - left.start_sample > max_time:
                break
            right_tokens = _tokens(right.text)
            if len(right_tokens) < 2:
                continue
            if not _numbers_match(left_tokens, right_tokens):
                continue
            if not _ordinals_match(left_tokens, right_tokens):
                continue
            if _is_enumerated_text_pair(left_tokens, right_tokens):
                continue
            ratio = SequenceMatcher(
                None,
                " ".join(left_tokens),
                " ".join(right_tokens),
                autojunk=False,
            ).ratio()
            if ratio < SIMILAR_SENTENCE_RATIO:
                continue
            left_word_ids = [
                index for index, word in enumerate(words)
                if word.clip_id == left.clip_id
            ]
            right_word_ids = [
                index for index, word in enumerate(words)
                if word.clip_id == right.clip_id
            ]
            if not left_word_ids or not right_word_ids:
                continue
            mark_retake(left_word_ids, right_word_ids)
            last_word = words[left_word_ids[-1]]
            if (
                "ABORTED" not in left.flags
                and not last_word.is_sentence_end
                and _retake_guard_allows(left_word_ids, right_word_ids)
            ):
                _add_clip_flag(left, "ABORTED")
            break

    for index, clip in enumerate(speech_clips):
        if "ABORTED" in clip.flags or index + 1 >= len(speech_clips):
            continue
        if clip.clip_id in opening_clip_ids and opening_tokens:
            if not any(
                opening_retake_is_proven(
                    opening_tokens,
                    _tokens(other.text),
                    opening_start_sample=opening_start_sample,
                    later_start_sample=other.start_sample,
                    opening_text=opening_text,
                    opening_aborted=opening_aborted,
                )
                for other in speech_clips[index + 1 :]
            ):
                continue
        text_tokens = _tokens(clip.text)
        if not text_tokens or len(text_tokens) > 5:
            continue
        next_clip = speech_clips[index + 1]
        next_tokens = _tokens(next_clip.text)
        if len(text_tokens) <= 2:
            gap_samples = max(0, next_clip.start_sample - clip.end_sample)
            proven_prefix = bool(
                next_tokens
                and len(next_tokens) > len(text_tokens)
                and next_tokens[: len(text_tokens)] == text_tokens
                and gap_samples <= int(round(3.0 * SAMPLE_RATE))
                and not _is_enumeration_pair(text_tokens, next_tokens)
            )
            if proven_prefix:
                _add_clip_flag(clip, "ABORTED")
                _add_clip_flag(clip, "RETAKE_CANDIDATE")
                for word in words:
                    if word.clip_id == clip.clip_id:
                        _add_word_flag(word, "RETAKE_CANDIDATE")
            continue
        if clip.text.rstrip().endswith(("...", "…")):
            _add_clip_flag(clip, "ABORTED")
            continue
        if _short_clip_repeat_is_proven(text_tokens, next_tokens):
            clip_words = [
                word for word in words if word.clip_id == clip.clip_id
            ]
            if not clip_words or not clip_words[-1].is_sentence_end:
                _add_clip_flag(clip, "ABORTED")


def _is_filler_token(token: str) -> bool:
    folded = _fold_ascii(str(token or ""))
    if not folded:
        return True
    if folded in FILLER_TOKENS:
        return True
    return len(folded) >= 2 and bool(_FILLER_TOKEN_RE.fullmatch(folded))


def _mark_cough_and_vocal_noise(
    words: list[WordNode],
    clips: list[AtomicClip],
    rms_db_10ms: np.ndarray,
) -> None:
    for clip in clips:
        if clip.kind != "speech":
            continue
        if not is_cough_or_vocal_noise_clip(clip, rms_db_10ms):
            continue
        _add_clip_flag(clip, "FILLER")
        for word in words:
            if word.clip_id == clip.clip_id:
                _add_word_flag(word, "FILLER")


def _mark_phrase_retakes(
    words: list[WordNode],
    clips: list[AtomicClip],
) -> None:
    speech_clips = sorted(
        (clip for clip in clips if clip.kind == "speech"),
        key=lambda item: (item.start_sample, item.clip_id),
    )
    findings = detect_phrase_repetitions(
        speech_clips,
        max_clip_distance=4,
        max_window_sec=45.0,
        min_similarity=0.65,
    )
    if not findings:
        return
    clip_by_id = {clip.clip_id: clip for clip in clips}
    next_group = 0
    for clip in clips:
        if clip.retake_group is not None:
            next_group = max(next_group, clip.retake_group + 1)
    words_by_clip: dict[int, list[WordNode]] = {}
    for word in words:
        words_by_clip.setdefault(int(word.clip_id), []).append(word)
    for finding in findings:
        if finding.get("action_type") != "drop":
            continue
        if max(
            float(finding.get("similarity") or 0.0),
            float(finding.get("containment") or 0.0),
        ) < 0.65:
            continue
        raw_ids = finding.get("clip_ids") or []
        involved_ids = [
            value
            for value in raw_ids
            if isinstance(value, int)
            and not isinstance(value, bool)
            and value in clip_by_id
        ]
        if len(involved_ids) < 2:
            continue
        involved = [clip_by_id[clip_id] for clip_id in dict.fromkeys(involved_ids)]
        existing_groups = {
            clip.retake_group
            for clip in involved
            if clip.retake_group is not None
        }
        if existing_groups:
            group = min(existing_groups)
            for clip in clips:
                if clip.retake_group in existing_groups:
                    clip.retake_group = group
        else:
            group = next_group
            next_group += 1
        drop_ids = {
            value
            for value in (finding.get("drop_clip_ids") or [])
            if isinstance(value, int) and not isinstance(value, bool)
        }
        for clip in involved:
            clip.retake_group = group
            _add_clip_flag(clip, "RETAKE_CANDIDATE")
            for word in words_by_clip.get(clip.clip_id, ()):
                _add_word_flag(word, "RETAKE_CANDIDATE")
            if clip.clip_id in drop_ids and (
                finding.get("reason") == "aborted_retake"
                or clip.text.strip().endswith(("...", "…"))
                or "ABORTED" in clip.flags
            ):
                _add_clip_flag(clip, "ABORTED")


def _mark_fillers_and_aggregate(
    words: list[WordNode],
    clips: list[AtomicClip],
) -> None:
    words_by_clip: dict[int, list[int]] = {}
    for index, word in enumerate(words):
        words_by_clip.setdefault(word.clip_id, []).append(index)
    for clip in clips:
        if clip.kind != "speech":
            continue
        indices = words_by_clip.get(clip.clip_id, [])
        clip_tokens = [
            token
            for index in indices
            for token in (_tokens(words[index].text) or [_word_token(words[index])])
        ]
        if clip_tokens and all(_is_filler_token(token) for token in clip_tokens):
            _add_clip_flag(clip, "FILLER")
        for index in indices:
            for flag in words[index].flags:
                _add_clip_flag(clip, flag)


def build_word_graph(
    aligned_words: Sequence[WordNode],
    non_speech_spans: Sequence[tuple[int, int, float]],
    rms_db_10ms: np.ndarray,
    hf_rms_db_10ms: np.ndarray,
    *,
    vad_probs_10ms: np.ndarray | None = None,
    media_samples: int,
    hotwords: str | None = None,
    glossary: str | Sequence[str] | None = None,
    av_start_offset_sec: float = 0.0,
) -> WordGraph:
    """Build a WordGraph with acoustic expansion, clips and Layer-1 flags."""
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    hf_rms = np.asarray(hf_rms_db_10ms, dtype=np.float64)
    noise_floor_db = estimate_noise_floor_db(rms)
    hf_noise_floor_db = estimate_hf_noise_floor_db(hf_rms)

    prepared = _prepare_words(
        aligned_words,
        av_start_offset_sec=av_start_offset_sec,
        media_samples=media_samples,
    )
    expanded = expand_word_acoustic_bounds(
        prepared,
        rms,
        hf_rms,
        vad_probs_10ms=vad_probs_10ms,
        noise_floor_db=noise_floor_db,
        hf_noise_floor_db=hf_noise_floor_db,
        media_samples=media_samples,
    )
    expanded = clamp_stretched_word_bounds(
        expanded,
        rms,
        media_samples=media_samples,
    )
    words: list[WordNode] = []
    for index, word in enumerate(expanded):
        sentence_end = bool(TERMINAL_RE.search(word.text.strip()))
        words.append(
            word.model_copy(
                update={
                    "word_id": index,
                    "is_sentence_end": sentence_end,
                }
            )
        )

    offset_sec = max(-AV_OFFSET_MAX_SEC, min(av_start_offset_sec, AV_OFFSET_MAX_SEC))
    offset_samples = int(round(offset_sec * SAMPLE_RATE))
    shifted_spans: list[tuple[int, int, float]] = []
    for span_start, span_end, peak in non_speech_spans:
        start = max(0, min(int(span_start) + offset_samples, max(0, media_samples)))
        end = max(start, min(int(span_end) + offset_samples, max(0, media_samples)))
        if end > start:
            shifted_spans.append((start, end, float(peak)))
    shifted_spans.sort(key=lambda item: item[0])

    groups = _speech_clip_groups(words)
    items: list[dict[str, object]] = []
    for group in groups:
        group_words = [words[index] for index in group]
        start_sample = min(word.acoustic_start_sample for word in group_words)
        end_sample = max(word.acoustic_end_sample for word in group_words)
        start_sample = max(0, min(start_sample, max(0, media_samples - 1)))
        end_sample = max(start_sample + 1, min(end_sample, max(1, media_samples)))
        items.append(
            {
                "kind": "speech",
                "start": start_sample,
                "end": end_sample,
                "group": group,
                "peak": _peak_db(start_sample, end_sample, rms),
            }
        )
    for start_sample, end_sample, peak in shifted_spans:
        items.append(
            {
                "kind": "non_speech_audio",
                "start": start_sample,
                "end": end_sample,
                "group": [],
                "peak": peak,
            }
        )
    items.sort(key=lambda item: (int(item["start"]), 0 if item["kind"] == "speech" else 1))

    clips: list[AtomicClip] = []
    clip_id_for_word: dict[int, int] = {}
    index_in_clip_for_word: dict[int, int] = {}
    for clip_id, item in enumerate(items):
        kind = str(item["kind"])
        start_sample = int(item["start"])
        end_sample = int(item["end"])
        peak = float(item.get("peak", -20.0))
        if kind == "non_speech_audio":
            clips.append(
                AtomicClip(
                    clip_id=clip_id,
                    kind="non_speech_audio",
                    start_sample=start_sample,
                    end_sample=end_sample,
                    peak_db=peak,
                    text="",
                    flags=["NON_SPEECH_AUDIO"],
                )
            )
            continue
        group_indices = list(item["group"])  # type: ignore[arg-type]
        clip_words: list[Word] = []
        texts: list[str] = []
        for position, word_index in enumerate(group_indices):
            word = words[word_index]
            clip_id_for_word[word_index] = clip_id
            index_in_clip_for_word[word_index] = position
            texts.append(word.text)
            clip_words.append(
                Word(
                    index=position,
                    text=word.text,
                    start_sample=word.acoustic_start_sample,
                    end_sample=word.acoustic_end_sample,
                    probability=word.asr_prob,
                    low_confidence=(
                        word.asr_prob is not None and word.asr_prob < 0.5
                    ),
                )
            )
        clips.append(
            AtomicClip(
                clip_id=clip_id,
                kind="speech",
                start_sample=start_sample,
                end_sample=end_sample,
                peak_db=peak,
                text=" ".join(texts).strip(),
                words=clip_words,
            )
        )

    for index, word in enumerate(words):
        clip_id = clip_id_for_word.get(index, 0)
        words[index] = word.model_copy(
            update={
                "word_id": index,
                "clip_id": clip_id,
                "index_in_clip": index_in_clip_for_word.get(index, 0),
            }
        )

    _mark_hallucinations(
        words,
        clips,
        hotwords=hotwords,
        rms_db_10ms=rms,
        noise_floor_db=noise_floor_db,
        glossary_tokens=_glossary_token_set(glossary),
    )
    _mark_stutters(words)
    _mark_retakes(words, clips)
    _mark_phrase_retakes(words, clips)
    _mark_cough_and_vocal_noise(words, clips, rms)
    _mark_fillers_and_aggregate(words, clips)
    sanitize_internal_stutter_flags(words, clips)

    return WordGraph(
        version=PLAN_VERSION,
        sample_rate=SAMPLE_RATE,
        duration_samples=max(0, int(media_samples)),
        noise_floor_db=round(float(noise_floor_db), 3),
        hf_noise_floor_db=round(float(hf_noise_floor_db), 3),
        words=words,
        clips=clips,
    )
