"""Speech recognition with faster-whisper and distant retake detection."""

from __future__ import annotations

import gc
import hashlib
import inspect
import re
import threading
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
from vf_core.decup_guards import is_cough_or_vocal_noise_clip
from vf_core.video_cache import (
    load_shared_asr_cache,
    save_shared_asr_cache,
)

from .acoustic import find_valley_midpoint
from .media import register_windows_cuda_dlls
from .models import (
    SAMPLE_RATE,
    AsrBackend,
    AtomicClip,
    Word,
    seconds_to_samples,
)

DEFAULT_CRISPER_MODEL = "nyralabs/CrisperWhisper2.0_large"
MAX_PLAUSIBLE_WPS = 8.5
MIN_TOKENS_FOR_WPS_CHECK = 5
MAX_COMPRESSION_RATIO = 2.4

_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_TERMINAL_RE = re.compile(r'[.!?]["\')\]]*$')
_RESTART_BOUNDARY_RE = re.compile(r"(?:\.{3,}|…|[,;])\s*")
_CREDIT_RE = re.compile(
    r"legendas?\s+(pela|por|adriana|comunidade)|legendas?\s+por\b|"
    r"transcri[çc][ãa]o\s+e\s+legendas?|amara\.org|"
    r"inscreva-se\s+no\s+canal|obrigado\s+por\s+assistir|"
    r"acesse\s+o\s+(?:link|nosso\s+site)|www\.",
    re.IGNORECASE,
)
_PROMPT_PREFIXES = {
    "pt": "Assunto e termos deste vídeo:",
    "en": "Topic and terms in this video:",
    "it": "Argomento e termini di questo video:",
    "es": "Tema y términos de este video:",
}
_PROMPT_MAX_CHARS = 850
_PROTECTED_MEANING_WORDS = frozenset(
    {
        "sem",
        "não",
        "nao",
        "nem",
        "nunca",
        "jamais",
        "nada",
        "ninguém",
        "ninguem",
        "nenhum",
        "nenhuma",
        "apenas",
        "só",
        "so",
        "menos",
        "mais",
    }
)
PROTECTED_MEANING_WORDS = _PROTECTED_MEANING_WORDS
_ISOLATED_HALLUCINATION_RE = re.compile(
    r"^(?:"
    r"tchau(?:[\s,]+tchau)*|"
    r"obrigad[oa]|"
    r"e\s+a[ií]|"
    r"aham|ahem(?:[\s,]+ahem)*|uhum|hum+|hmm+|"
    r"cof(?:[\s,]+cof)*|"
    r"abertura|wait|waits?|tres|três|dois|"
    r"test(?:e|ando)|gravando|valendo|"
    r"de\s+acordo|ah(?:[\s,]+ah)+|"
    r"desculp[ae]|beijo|"
    r"espera\s+a[ií]|"
    r"\d+|"
    r"bom\s+dia(?:\.\s*voc[êe])?|"
    r"boa\s+(?:tarde|noite)"
    r")[.!?…\s]*$",
    re.IGNORECASE,
)


def _dedupe_terms(
    glossary: Sequence[str],
    topic: str,
) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()

    def add_term(value: str) -> None:
        cleaned = " ".join(value.split())
        if not cleaned:
            return
        key = cleaned.casefold()
        if key in seen:
            return
        seen.add(key)
        terms.append(cleaned)

    add_term(topic)
    for term in glossary:
        add_term(term)
    return terms


def build_initial_prompt(
    language: str,
    glossary: Sequence[str] = (),
    topic: str = "",
    *,
    max_chars: int = _PROMPT_MAX_CHARS,
) -> str:
    """Build a concise prompt only from explicit episode vocabulary."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    terms = _dedupe_terms(glossary, topic)
    if not terms:
        return ""

    prefix = _PROMPT_PREFIXES.get(
        (language or "").lower()[:2],
        "Terms:",
    )
    text = f"{prefix} {', '.join(terms)}"
    if len(text) <= max_chars:
        return text

    while terms and len(text) > max_chars:
        terms.pop()
        text = f"{prefix} {', '.join(terms)}"
    if len(text) > max_chars:
        text = text[:max_chars].rstrip(" ,;:")
    return text


def build_hotwords(
    glossary: Sequence[str],
    topic: str = "",
    *,
    max_chars: int = 400,
) -> str | None:
    """Bias the decoder with vocabulary without contaminating its text."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    terms = _dedupe_terms(glossary, topic)
    if not terms:
        return None
    text = ", ".join(terms)
    while terms and len(text) > max_chars:
        terms.pop()
        text = ", ".join(terms)
    if not text:
        return None
    return text[:max_chars].rstrip(" ,;:") or None
_FILLER_TOKENS = frozenset(
    {
        "ne",
        "gente",
        "ta",
        "entao",
        "pensa",
        "comigo",
        "bizarro",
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
_EMPHATIC_ECHO_STOPLIST = frozenset(
    {
        "já",
        "muito",
        "bem",
        "mais",
        "quase",
        "campeão",
        "devagar",
        "pouco",
        "logo",
        "nunca",
        "sempre",
    }
)
_STOPWORDS = frozenset(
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
    }
)
_CONTRAST_NEGATORS = frozenset({"nao", "nunca", "jamais"})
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
_PT_GRAMMAR_WORDS = frozenset(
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


def detect_cuda_available() -> bool:
    register_windows_cuda_dlls()
    try:
        import ctranslate2
    except ImportError:
        return False
    try:
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


_MODEL_CACHE: dict[tuple[str, str, str], Any] = {}
_MODEL_LOCK = threading.Lock()
_HF_PIPELINE_CACHE: dict[tuple[str, str], Any] = {}


def unload_asr_models() -> None:
    global _HF_PIPELINE_CACHE
    with _MODEL_LOCK:
        _MODEL_CACHE.clear()
        _HF_PIPELINE_CACHE = {}
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def get_cached_model(
    model_size: str,
    *,
    device: str,
    compute_type: str,
) -> Any:
    register_windows_cuda_dlls()
    key = (model_size, device, compute_type)
    with _MODEL_LOCK:
        model = _MODEL_CACHE.get(key)
        if model is None:
            model = _load_model(
                model_size,
                device=device,
                compute_type=compute_type,
                model_factory=None,
            )
            _MODEL_CACHE[key] = model
        return model


def _load_model(
    model_size: str,
    *,
    device: str,
    compute_type: str,
    model_factory: Callable[..., Any] | None,
) -> Any:
    if model_factory is not None:
        return model_factory(model_size, device=device, compute_type=compute_type)
    from faster_whisper import WhisperModel

    return WhisperModel(model_size, device=device, compute_type=compute_type)


class _HfWhisperAdapter:
    def __init__(self, pipe: Any) -> None:
        self._pipe = pipe

    def transcribe(self, audio: np.ndarray, **kwargs: Any):
        language = kwargs.get("language")
        generate_kwargs: dict[str, object] = {}
        if language:
            generate_kwargs["language"] = language
        result = self._pipe(
            np.asarray(audio, dtype=np.float32),
            return_timestamps=True,
            generate_kwargs=generate_kwargs or None,
        )
        if isinstance(result, list):
            result = result[0]
        chunks = result.get("chunks") or [
            {"timestamp": (0.0, audio.size / 16000.0), "text": result.get("text", "")}
        ]
        segments = [
            SimpleNamespace(
                start=float(chunk["timestamp"][0] or 0.0),
                end=float(
                    chunk["timestamp"][1]
                    if chunk["timestamp"][1] is not None
                    else audio.size / 16000.0
                ),
                text=str(chunk.get("text", "")).strip(),
                words=[],
                no_speech_prob=0.0,
                compression_ratio=1.0,
            )
            for chunk in chunks
            if str(chunk.get("text", "")).strip()
        ]
        info = SimpleNamespace(
            language=language or "",
            language_probability=0.0,
            duration=audio.size / 16000.0,
        )
        return segments, info


def _get_crisper_model(
    model_size: str,
    *,
    device: str,
    compute_type: str,
) -> Any:
    local_path = Path(model_size).expanduser()
    if local_path.is_dir() and (local_path / "model.bin").is_file():
        return _load_model(
            model_size,
            device=device,
            compute_type=compute_type,
            model_factory=None,
        )
    model_id = (
        DEFAULT_CRISPER_MODEL
        if model_size in {"", "large-v3", "large-v3-turbo"}
        else model_size
    )
    key = (model_id, device)
    with _MODEL_LOCK:
        cached = _HF_PIPELINE_CACHE.get(key)
        if cached is not None:
            return cached
    try:
        import torch
        from transformers import pipeline
    except Exception as exc:
        raise RuntimeError(
            "crisper_whisper requires torch + transformers; "
            "run uv sync --extra crisper"
        ) from exc
    selected_device = 0 if device == "cuda" else -1
    pipe = pipeline(
        "automatic-speech-recognition",
        model=model_id,
        torch_dtype=torch.float16 if device == "cuda" else torch.float32,
        device=selected_device,
        chunk_length_s=30,
        stride_length_s=5,
    )
    adapter = _HfWhisperAdapter(pipe)
    with _MODEL_LOCK:
        _HF_PIPELINE_CACHE[key] = adapter
    return adapter




def _common_prefix(left: list[str], right: list[str]) -> int:
    count = 0
    for left_token, right_token in zip(left, right, strict=False):
        if left_token != right_token:
            break
        count += 1
    return count


def _impossible_speech_rate(token_count: int, duration_sec: float) -> bool:
    if token_count >= MIN_TOKENS_FOR_WPS_CHECK:
        if token_count / max(float(duration_sec), 0.1) > MAX_PLAUSIBLE_WPS:
            return True
    if (
        duration_sec <= 0.60
        and token_count >= 3
        and token_count / max(float(duration_sec), 0.05) > 7.5
    ):
        return True
    return (
        duration_sec <= 0.50
        and token_count >= 3
        and token_count / max(float(duration_sec), 0.05) > MAX_PLAUSIBLE_WPS
    )


def _is_hotwords_echo(
    text: str,
    hotwords: str | None,
    *,
    duration_sec: float = 0.0,
    vad_speech_prob: float,
    no_speech_prob: float,
) -> bool:
    if not hotwords or duration_sec > 2.2:
        return False
    hotword_tokens = {
        token
        for token in _normalize_tokens(hotwords)
        if not token.isdigit()
    }
    if not hotword_tokens:
        return False
    text_tokens = [
        token
        for token in _normalize_tokens(text)
        if not token.isdigit()
    ]
    if len(text_tokens) < 3:
        return False
    if any(token in _PT_GRAMMAR_WORDS for token in text_tokens):
        return False
    matched = sum(token in hotword_tokens for token in text_tokens)
    return matched / len(text_tokens) >= 0.75


def _restart_token_matches(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) >= 4 and len(right) >= 4 and left[:4] == right[:4]:
        if SequenceMatcher(None, left, right).ratio() >= 0.70:
            return True
    return SequenceMatcher(None, left, right).ratio() >= 0.80


def _has_restart_content(
    tokens: Sequence[str],
    *,
    exact_two_word: bool = False,
) -> bool:
    for token in tokens:
        if len(token) < 4 or token in _STOPWORDS:
            continue
        if token in _RHETORICAL_INTENSIFIERS and (
            exact_two_word or all(
                item in _STOPWORDS or item in _RHETORICAL_INTENSIFIERS
                for item in tokens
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


def _find_restart_match(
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
            if _has_restart_content(
                left_tokens[position : position + length],
                exact_two_word=length == 2,
            ):
                return position, length
    return _fuzzy_restart_match(left_tokens, right_tokens)


def _fuzzy_unpunctuated_repeat_span(
    tokens: Sequence[str],
) -> tuple[int, int] | None:
    for start in range(0, max(0, len(tokens) - 5)):
        for left_length in range(3, 7):
            right_start = start + left_length
            if right_start >= len(tokens):
                break
            left_span = tokens[start:right_start]
            right_span = tokens[right_start : right_start + 6]
            if not right_span:
                continue
            if left_span[-1] in _CONTRAST_NEGATORS:
                continue
            if not _restart_token_matches(left_span[0], right_span[0]):
                continue
            left_content = [
                token
                for token in left_span
                if len(token) >= 4
                and token not in _STOPWORDS
                and token not in _RHETORICAL_INTENSIFIERS
            ]
            right_content = [
                token
                for token in right_span
                if len(token) >= 4
                and token not in _STOPWORDS
                and token not in _RHETORICAL_INTENSIFIERS
            ]
            matched = 0
            cursor = 0
            for token in right_content:
                if (
                    cursor < len(left_content)
                    and _restart_token_matches(
                        left_content[cursor],
                        token,
                    )
                ):
                    matched += 1
                    cursor += 1
            if matched >= 2:
                return start, right_start
    return None


def _find_unpunctuated_repeat_span(
    tokens: Sequence[str],
) -> tuple[int, int] | None:
    """Find a repeated 3-6 token phrase without a punctuation boundary."""
    for length in range(6, 2, -1):
        for position in range(0, len(tokens) - 2 * length + 1):
            left = tokens[position : position + length]
            if not _has_restart_content(
                left,
                exact_two_word=length == 2,
            ):
                continue
            for gap in (0, 1):
                right_start = position + length + gap
                if right_start + length > len(tokens):
                    continue
                right = tokens[right_start : right_start + length]
                if all(
                    _restart_token_matches(left_token, right_token)
                    for left_token, right_token in zip(
                        left,
                        right,
                        strict=False,
                    )
                ):
                    return position, right_start
    return _fuzzy_unpunctuated_repeat_span(tokens)


def _is_enumeration_pair(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    """Repeated-marker list items with disjoint contents.

    Enumeration pairs such as "nao tem MP4, nao tem arquivo de
    audio" or "outra guarda xicara, outra guarda cha" share a
    2-4 token marker but list different things; they are rhetoric,
    not a restarted take.
    """
    prefix_len = 0
    for left_token, right_token in zip(
        left_tokens, right_tokens, strict=False
    ):
        if left_token != right_token:
            break
        prefix_len += 1
    if prefix_len < 2:
        return False
    _markers = {"nao", "nunca", "sem", "outra", "outro", "nenhum", "nem"}
    if left_tokens[0] not in _markers:
        return False

    def _content(tokens: Sequence[str]) -> set[str]:
        return {
            token
            for token in tokens
            if token not in _STOPWORDS and len(token) >= 2
        }

    left_content = _content(left_tokens[prefix_len:])
    right_content = _content(right_tokens[prefix_len:])
    return bool(
        left_content
        and right_content
        and left_content.isdisjoint(right_content)
    )


def _is_rhetorical_or_parallel_tokens(
    segments: Sequence[Sequence[str]],
) -> bool:
    if len([segment for segment in segments if segment]) < 2:
        return False
    from . import planner_gates

    return planner_gates._is_rhetorical_or_parallel_sequence(segments)


def _is_rhetorical_or_parallel_pair(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    from . import planner_gates

    return bool(
        planner_gates._is_rhetorical_parallelism(left_tokens, right_tokens)
        or planner_gates._is_fluent_emphatic_repetition(
            left_tokens,
            right_tokens,
        )
    )


def _detect_internal_restart(text: str) -> bool:
    """Return True when a repeated phrase restarts after a pause marker."""
    tokens = _normalize_tokens(text)
    parts = [
        part
        for part in _RESTART_BOUNDARY_RE.split(text)
        if _normalize_tokens(part)
    ]
    segment_tokens = [
        _normalize_tokens(part) for part in parts
    ]
    if _is_rhetorical_or_parallel_tokens(segment_tokens):
        return False
    span = _find_unpunctuated_repeat_span(tokens)
    if span is not None:
        span_len = span[1] - span[0]
        repeated = tokens[span[0] : span[1]]
        following = tokens[span[1] : span[1] + span_len]
        is_enumeration = _is_enumeration_pair(
            tokens[: span[0]], tokens[span[0] :]
        ) or _is_enumeration_pair(repeated, following)
        if not is_enumeration:
            return True
    for left, right in zip(parts, parts[1:], strict=False):
        left_tokens = _normalize_tokens(left)
        right_tokens = _normalize_tokens(right)
        if len(left_tokens) < 2 or len(right_tokens) < 2:
            continue
        if _is_enumeration_pair(left_tokens, right_tokens):
            continue
        if _is_rhetorical_or_parallel_pair(left_tokens, right_tokens):
            continue
        if _find_restart_match(left_tokens, right_tokens) is not None:
            return True
    return False






def _is_isolated_clip(
    clip: AtomicClip,
    previous: AtomicClip | None,
    next_clip: AtomicClip | None,
) -> bool:
    minimum_gap = int(0.5 * SAMPLE_RATE)
    previous_gap = (
        clip.start_sample - previous.end_sample
        if previous is not None
        else clip.start_sample
    )
    next_gap = (
        next_clip.start_sample - clip.end_sample
        if next_clip is not None
        else 0
    )
    return (
        next_clip is None
        or previous_gap >= minimum_gap
        or next_gap >= minimum_gap
        or clip.vad_speech_prob < 0.60
    )


def _is_isolated_by_gap(
    clip: AtomicClip,
    previous: AtomicClip | None,
    next_clip: AtomicClip | None,
    *,
    min_gap_sec: float,
) -> bool:
    min_gap = int(round(min_gap_sec * SAMPLE_RATE))
    previous_gap = (
        clip.start_sample - previous.end_sample
        if previous is not None
        else None
    )
    next_gap = (
        next_clip.start_sample - clip.end_sample
        if next_clip is not None
        else None
    )
    if previous_gap is None and next_gap is None:
        return False
    return (
        (previous_gap is None or previous_gap >= min_gap)
        and (next_gap is None or next_gap >= min_gap)
    )


def _supports_hotwords(model: Any) -> bool:
    try:
        parameters = inspect.signature(model.transcribe).parameters
    except (TypeError, ValueError):
        return False
    if "hotwords" in parameters:
        return True
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )


def _fold_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.lower())
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


def _normalize_tokens(text: str) -> list[str]:
    return _WORD_RE.findall(_fold_text(text))








def _numbers_match(left: list[str], right: list[str]) -> bool:
    return [token for token in left if token.isdigit()] == [
        token for token in right if token.isdigit()
    ]


def _ordinals_match(left: list[str], right: list[str]) -> bool:
    return {token for token in left if token in _ORDINALS} == {
        token for token in right if token in _ORDINALS
    }


ASR_SAMPLE_RATE = 16000
BATCH_MAX_TOTAL_SEC = 25.0
BATCH_MAX_SPEECH_SEC = BATCH_MAX_TOTAL_SEC
BATCH_SEPARATOR_SEC = 0.50
RESCUE_MIN_CLIP_SEC = 0.35
RESCUE_MIN_WORDS_PER_SEC = 0.80
RESCUE_PAD_SEC = 0.30
CLIP_MAP_TOLERANCE_SEC = 0.15
CLIP_MICRO_FADE_SEC = 0.003
ISOLATED_PAD_SEC = 0.25
ISOLATED_MAX_SLICE_SEC = 25.0
ISOLATED_HOTWORDS_MIN_SEC = 1.2


@dataclass(frozen=True)
class ClipTranscriptionResult:
    clips: list[AtomicClip]
    language: str
    language_probability: float
    duration_sec: float
    model_size: str
    device: str
    compute_type: str
    device_used: str = ""
    device_requested: str = ""
    cuda_fallback_reason: str | None = None
    batch_count: int = 0
    editorial_counts: dict[str, int] = field(default_factory=dict)


_STUTTER_DECIMAL_RE = re.compile(r"\b(\d+)\s*[.,]\s*(\d+)\b")
_STUTTER_TOKEN_RE = re.compile(r"\d+\.\d+|[^\W_]+", re.UNICODE)


def _stutter_tokens(text: str) -> list[str]:
    """Tokenize text collapsing broken decimals (``1 .1`` -> ``1.1``)."""
    normalized = _STUTTER_DECIMAL_RE.sub(
        lambda match: f"{match.group(1)}.{match.group(2)}",
        text,
    )
    return [
        match.group().casefold()
        for match in _STUTTER_TOKEN_RE.finditer(normalized)
    ]


def _clip_tokens(text: str) -> list[str]:
    return [match.group().casefold() for match in _WORD_RE.finditer(text)]


def _clip_for_second(
    windows: Sequence[tuple[int, float, float]],
    second: float,
) -> int | None:
    for clip_id, start, end in windows:
        if start - CLIP_MAP_TOLERANCE_SEC <= second <= end + CLIP_MAP_TOLERANCE_SEC:
            return clip_id
    if not windows:
        return None
    return min(
        windows,
        key=lambda item: min(
            abs(second - item[1]),
            abs(second - item[2]),
        ),
    )[0]


def _map_word_to_clip(
    raw_word: object,
    clip: AtomicClip,
    window_start_sec: float,
    index: int,
) -> Word | None:
    text = str(getattr(raw_word, "word", "")).strip()
    if not text:
        return None
    start = float(getattr(raw_word, "start", 0.0) or 0.0)
    end = float(getattr(raw_word, "end", start) or start)
    relative_start = max(0.0, start - window_start_sec)
    relative_end = max(relative_start, end - window_start_sec)
    start_sample = clip.start_sample + seconds_to_samples(relative_start)
    end_sample = clip.start_sample + seconds_to_samples(relative_end)
    start_sample = max(
        clip.start_sample,
        min(start_sample, clip.end_sample - 1),
    )
    end_sample = max(
        start_sample + 1,
        min(end_sample, clip.end_sample),
    )
    raw_probability = getattr(raw_word, "probability", None)
    probability = (
        float(raw_probability)
        if raw_probability is not None
        else None
    )
    return Word(
        index=index,
        text=text,
        start_sample=start_sample,
        end_sample=end_sample,
        probability=probability,
        low_confidence=bool(
            probability is not None and probability < 0.5
        ),
    )


def _rescue_undertranscribed_clips(
    model: Any,
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    *,
    language: str | None,
    hotwords: str | None,
    use_hotwords: bool,
    asr_backend: AsrBackend = "faster_whisper",
) -> None:
    if asr_backend == "crisper_whisper":
        return
    audio = np.asarray(audio_16k, dtype=np.float32)
    pad_samples = int(round(RESCUE_PAD_SEC * ASR_SAMPLE_RATE))
    for clip in clips:
        if clip.kind != "speech":
            continue
        duration = (clip.end_sample - clip.start_sample) / SAMPLE_RATE
        if duration < RESCUE_MIN_CLIP_SEC:
            continue
        if clip.words:
            if (
                duration < 1.5
                or len(clip.words) / duration
                >= RESCUE_MIN_WORDS_PER_SEC
            ):
                continue
        start = max(
            0,
            (clip.start_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
        )
        end = min(
            audio.size,
            (clip.end_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
        )
        if end <= start:
            continue
        isolated = np.concatenate(
            [
                np.zeros(pad_samples, dtype=np.float32),
                audio[start:end],
                np.zeros(pad_samples, dtype=np.float32),
            ]
        )
        kwargs: dict[str, object] = {
            "language": language,
            "word_timestamps": True,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "beam_size": 5,
        }
        if use_hotwords and duration >= 1.2:
            kwargs["hotwords"] = hotwords
        segments, _info = model.transcribe(isolated, **kwargs)
        rescued: list[Word] = []
        for segment in segments:
            compression = float(
                getattr(segment, "compression_ratio", 0.0) or 0.0
            )
            if compression > MAX_COMPRESSION_RATIO:
                continue
            for raw_word in getattr(segment, "words", None) or []:
                word = _map_word_to_clip(
                    raw_word,
                    clip,
                    RESCUE_PAD_SEC,
                    len(rescued),
                )
                if word is not None:
                    rescued.append(word)
        if _impossible_speech_rate(len(rescued), duration):
            continue
        if len(rescued) <= len(clip.words):
            continue
        clip.words = rescued
        clip.text = " ".join(word.text for word in rescued)


def _pack_speech_clip(
    audio: np.ndarray,
    clip: AtomicClip,
) -> np.ndarray | None:
    start = max(
        0,
        (clip.start_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
    )
    end = min(
        audio.size,
        (clip.end_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
    )
    if end <= start:
        return None
    samples = np.asarray(audio[start:end], dtype=np.float32).copy()
    fade = min(
        int(round(CLIP_MICRO_FADE_SEC * ASR_SAMPLE_RATE)),
        samples.size // 2,
    )
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        samples[:fade] *= ramp
        samples[-fade:] *= ramp[::-1]
    return samples


def pack_clip_batches(
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    *,
    max_speech_sec: float = BATCH_MAX_TOTAL_SEC,
    separator_sec: float = BATCH_SEPARATOR_SEC,
) -> list[tuple[np.ndarray, list[tuple[int, float, float]]]]:
    """Pack speech clips into <=25 s batches with synthetic silence."""
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    if max_speech_sec <= 0:
        raise ValueError("max_speech_sec must be positive")
    if separator_sec < 0:
        raise ValueError("separator_sec must be >= 0")

    separator = np.zeros(
        int(round(separator_sec * ASR_SAMPLE_RATE)),
        dtype=np.float32,
    )
    batches: list[tuple[np.ndarray, list[tuple[int, float, float]]]] = []
    parts: list[np.ndarray] = []
    windows: list[tuple[int, float, float]] = []
    current_sec = 0.0

    def flush() -> None:
        nonlocal parts, windows, current_sec
        if parts and windows:
            batches.append((np.concatenate(parts), windows))
        parts = []
        windows = []
        current_sec = 0.0

    for clip in clips:
        if clip.kind != "speech":
            continue
        clip_audio = _pack_speech_clip(audio, clip)
        if clip_audio is None:
            continue
        clip_sec = clip_audio.size / ASR_SAMPLE_RATE
        if windows and current_sec + separator_sec + clip_sec > max_speech_sec:
            flush()
        if windows:
            parts.append(separator)
            current_sec += separator_sec
        start_sec = current_sec
        parts.append(clip_audio)
        current_sec += clip_sec
        windows.append((clip.clip_id, start_sec, current_sec))
    flush()
    return batches


def _mark_clip_flags(
    clips: list[AtomicClip],
    *,
    hotwords: str | None = None,
    rms_db_10ms: np.ndarray | None = None,
) -> None:
    ordered = sorted(clips, key=lambda item: item.start_sample)
    previous_by_id = {
        clip.clip_id: (ordered[index - 1] if index > 0 else None)
        for index, clip in enumerate(ordered)
    }
    next_by_id = {
        clip.clip_id: (
            ordered[index + 1] if index + 1 < len(ordered) else None
        )
        for index, clip in enumerate(ordered)
    }
    speech_peaks = [
        clip.peak_db
        for clip in ordered
        if clip.kind == "speech"
        and len(_normalize_tokens(clip.text)) >= 3
    ]
    median_speech_peak = (
        float(np.median(speech_peaks))
        if len(speech_peaks) >= 5
        else None
    )
    for clip in clips:
        flags = list(dict.fromkeys(clip.flags))
        text = clip.text.strip()
        tokens = _normalize_tokens(text)
        duration = (clip.end_sample - clip.start_sample) / SAMPLE_RATE
        if (
            "COUGH_OR_VOCAL_NOISE" not in flags
            and is_cough_or_vocal_noise_clip(clip, rms_db_10ms)
        ):
            flags.append("COUGH_OR_VOCAL_NOISE")
        if clip.kind == "non_speech_audio":
            if "NON_SPEECH_AUDIO" not in flags:
                flags.append("NON_SPEECH_AUDIO")
        else:
            previous = previous_by_id.get(clip.clip_id)
            next_clip = next_by_id.get(clip.clip_id)
            isolated = _is_isolated_clip(clip, previous, next_clip)
            isolated_3s = _is_isolated_by_gap(
                clip,
                previous,
                next_clip,
                min_gap_sec=3.0,
            )
            isolated_1s = _is_isolated_by_gap(
                clip,
                previous,
                next_clip,
                min_gap_sec=1.0,
            )
            isolated_2s = _is_isolated_by_gap(
                clip,
                previous,
                next_clip,
                min_gap_sec=2.0,
            )
            whisper_isolated = (
                median_speech_peak is not None
                and duration <= 1.2
                and 1 <= len(tokens) <= 2
                and isolated
                and clip.peak_db <= median_speech_peak - 14.0
            )
            credit = bool(_CREDIT_RE.search(text))
            numeric_only = bool(
                re.fullmatch(r"\d+[.!?…\s]*", text)
            )
            espera_ai = bool(
                re.fullmatch(
                    r"espera\s+a[ií][.!?…\s]*",
                    text,
                    re.IGNORECASE,
                )
            )
            e_ai_only = bool(
                re.fullmatch(
                    r"e\s+a[ií][.!?…\s]*",
                    text,
                    re.IGNORECASE,
                )
            )
            desculpa_only = bool(
                re.fullmatch(
                    r"desculp[ae][.!?…\s]*",
                    text,
                    re.IGNORECASE,
                )
            )
            beijo_only = bool(
                re.fullmatch(
                    r"beijo[.!?…\s]*",
                    text,
                    re.IGNORECASE,
                )
            )
            cliche_limit = (
                0.7
                if numeric_only
                else 0.5
                if espera_ai
                else 2.5
                if e_ai_only and isolated_1s
                else 2.2
                if desculpa_only
                else 1.0
                if beijo_only
                else 1.8
            )
            short_isolated = (
                duration <= 0.60
                and len(tokens) <= 2
                and isolated_3s
            )
            short_cliche = (
                duration <= cliche_limit
                and bool(_ISOLATED_HALLUCINATION_RE.fullmatch(text))
            )
            low_confidence_isolated = (
                isolated_2s
                and duration <= 1.2
                and 1 <= len(tokens) <= 2
                and len(clip.words) >= 1
                and all(word.low_confidence for word in clip.words)
                and clip.no_speech_prob >= 0.25
            )
            impossible_rate = _impossible_speech_rate(
                len(tokens),
                duration,
            )
            hotwords_echo = _is_hotwords_echo(
                text,
                hotwords,
                duration_sec=duration,
                vad_speech_prob=clip.vad_speech_prob,
                no_speech_prob=clip.no_speech_prob,
            )
            _punct_only = bool(text) and all(
                not character.isalnum() for character in text
            )
            content_word_count = sum(
                1
                for token in tokens
                if len(token) >= 2 and token not in _STOPWORDS
            )
            protected_speech = bool(
                clip.vad_speech_prob >= 0.70
                and content_word_count >= 2
            )
            heuristic_hallucination = (
                not protected_speech
                and (
                    short_isolated
                    or whisper_isolated
                    or hotwords_echo
                )
            )
            if not tokens:
                flags = [flag for flag in flags if flag != "HALLUCINATION"]
                if _punct_only and (
                    clip.vad_speech_prob < 0.25
                    or any(
                        word.probability is not None
                        and word.probability < 0.05
                        for word in clip.words
                    )
                ):
                    flags.append("HALLUCINATION")
                    clip.words = []
                elif text:
                    if clip.vad_speech_prob < 0.25 or duration < 0.8:
                        flags.append("HALLUCINATION")
                    elif "EMPTY_ASR_CHECK" not in flags:
                        flags.append("EMPTY_ASR_CHECK")
                elif duration < 0.8 and clip.vad_speech_prob < 0.25:
                    flags.append("HALLUCINATION")
                elif "EMPTY_ASR_CHECK" not in flags:
                    flags.append("EMPTY_ASR_CHECK")
            elif (
                impossible_rate
                or heuristic_hallucination
                or low_confidence_isolated
                or (
                    credit
                    and (isolated or clip.no_speech_prob > 0.35)
                )
                or (
                    short_cliche
                    and (
                        isolated
                        or duration <= 0.7
                        or clip.no_speech_prob > 0.50
                    )
                )
            ) and "HALLUCINATION" not in flags:
                flags.append("HALLUCINATION")
            if tokens and all(
                token in _FILLER_TOKENS
                or (
                    len(token) >= 2
                    and bool(_FILLER_TOKEN_RE.fullmatch(token))
                )
                for token in tokens
            ):
                if "FILLER" not in flags:
                    flags.append("FILLER")
            stutter_tokens = _stutter_tokens(text)
            repeated = any(
                left == right
                and left not in PROTECTED_MEANING_WORDS
                and left not in _EMPHATIC_ECHO_STOPLIST
                for left, right in zip(
                    stutter_tokens,
                    stutter_tokens[1:],
                    strict=False,
                )
            )
            if repeated and "INTERNAL_STUTTER" not in flags:
                flags.append("INTERNAL_STUTTER")
            if _detect_internal_restart(text) and "INTERNAL_RESTART" not in flags:
                flags.append("INTERNAL_RESTART")
        clip.flags = flags  # type: ignore[assignment]

    content_stop = _STOPWORDS
    for index, clip in enumerate(clips):
        if clip.kind != "speech" or "ABORTED" in clip.flags:
            continue
        text = clip.text.strip()
        tokens = _normalize_tokens(text)
        if not tokens or len(tokens) > 5:
            continue
        ellipsis = text.endswith("...") or text.endswith("…")
        terminal = bool(_TERMINAL_RE.search(text))
        next_clip = next(
            (
                item
                for item in clips[index + 1 :]
                if item.kind == "speech"
            ),
            None,
        )
        common = 0
        if next_clip is not None:
            next_tokens = _normalize_tokens(next_clip.text)
            content = {
                token for token in tokens if token not in content_stop
            }
            next_content = {
                token for token in next_tokens if token not in content_stop
            }
            common = len(content & next_content)
        if ellipsis or (not terminal and common >= 2):
            flags = list(clip.flags)
            if "ABORTED" not in flags:
                flags.append("ABORTED")
                clip.flags = flags  # type: ignore[assignment]

    next_group = 0
    for left_index in range(len(clips)):
        left = clips[left_index]
        if left.kind != "speech":
            continue
        left_tokens = _normalize_tokens(left.text)
        if len(left_tokens) < 3:
            continue
        for right_index in range(left_index + 1, min(len(clips), left_index + 9)):
            right = clips[right_index]
            if right.kind != "speech":
                continue
            if (
                abs(right.start_sample - left.start_sample)
                > 120 * SAMPLE_RATE
            ):
                break
            right_tokens = _normalize_tokens(right.text)
            if len(right_tokens) < 3:
                continue
            if not _numbers_match(left_tokens, right_tokens):
                continue
            if not _ordinals_match(left_tokens, right_tokens):
                continue
            score = SequenceMatcher(
                None,
                " ".join(left_tokens),
                " ".join(right_tokens),
                autojunk=False,
            ).ratio()
            left_content = [
                token for token in left_tokens if token not in _STOPWORDS
            ]
            right_content = [
                token for token in right_tokens if token not in _STOPWORDS
            ]
            prefix = _common_prefix(left_content, right_content)
            if score < 0.72 and prefix < 3:
                continue
            group = left.retake_group
            if group is None:
                group = right.retake_group
            if group is None:
                group = next_group
                next_group += 1
            for item in (left, right):
                item.retake_group = group
                flags = list(item.flags)
                if "RETAKE_CANDIDATE" not in flags:
                    flags.append("RETAKE_CANDIDATE")
                    item.flags = flags  # type: ignore[assignment]


def _flag_counts(clips: Sequence[AtomicClip]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for clip in clips:
        for flag in clip.flags:
            counts[flag] = counts.get(flag, 0) + 1
    return counts


def _rms_db_10ms(audio: np.ndarray) -> np.ndarray:
    frame = 160
    if audio.size < frame:
        return np.empty(0, dtype=np.float64)
    usable = (audio.size // frame) * frame
    frames = audio[:usable].astype(np.float64).reshape(-1, frame)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    return np.maximum(
        20.0 * np.log10(np.maximum(rms, 1e-9)),
        -80.0,
    )


def _isolated_windows(
    clip: AtomicClip,
    audio: np.ndarray,
) -> list[tuple[int, int]]:
    start = max(
        0,
        (clip.start_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
    )
    end = min(
        audio.size,
        (clip.end_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
    )
    if end <= start:
        return []
    max_samples = int(round(ISOLATED_MAX_SLICE_SEC * ASR_SAMPLE_RATE))
    if end - start <= max_samples:
        return [(start, end)]
    rms = _rms_db_10ms(audio)
    windows: list[tuple[int, int]] = []
    cursor = start
    while end - cursor > max_samples:
        window_start_sec = (
            cursor + int(18.0 * ASR_SAMPLE_RATE)
        ) / ASR_SAMPLE_RATE
        window_end_sec = min(
            end,
            cursor + max_samples,
        ) / ASR_SAMPLE_RATE
        valley = find_valley_midpoint(
            rms,
            window_start_sec,
            window_end_sec,
            min_margin_sec=0.0,
        )
        split = int(round(valley.split_sec * ASR_SAMPLE_RATE))
        split = max(cursor + 1, min(split, end - 1))
        windows.append((cursor, split))
        cursor = split
    if end > cursor:
        windows.append((cursor, end))
    return windows


def _padded_clip_audio(
    audio: np.ndarray,
    start: int,
    end: int,
) -> np.ndarray | None:
    if end <= start:
        return None
    pad = int(round(ISOLATED_PAD_SEC * ASR_SAMPLE_RATE))
    chunk = np.asarray(audio[start:end], dtype=np.float32)
    return np.concatenate(
        [
            np.zeros(pad, dtype=np.float32),
            chunk,
            np.zeros(pad, dtype=np.float32),
        ]
    )


def _transcribe_isolated_clips(
    model: Any,
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    *,
    language: str | None,
    hotwords: str | None,
    initial_prompt: str,
    model_size: str,
    device: str,
    compute_type: str,
    device_requested: str,
    asr_backend: AsrBackend = "faster_whisper",
) -> ClipTranscriptionResult:
    audio = np.asarray(audio_16k, dtype=np.float32)
    copies = [clip.model_copy(deep=True) for clip in clips]
    words_by: dict[int, list[Word]] = {}
    texts_by: dict[int, list[str]] = {}
    no_speech_by: dict[int, float] = {}
    first_info: Any | None = None
    use_hotwords = bool(hotwords) and _supports_hotwords(model)
    call_count = 0

    for clip in copies:
        if clip.kind != "speech":
            continue
        duration = (clip.end_sample - clip.start_sample) / SAMPLE_RATE
        clip_start = (
            clip.start_sample * ASR_SAMPLE_RATE
        ) // SAMPLE_RATE
        windows = _isolated_windows(clip, audio)
        for window_start, window_end in windows:
            padded = _padded_clip_audio(audio, window_start, window_end)
            if padded is None:
                continue
            kwargs: dict[str, object] = {
                "language": language,
                "word_timestamps": True,
                "vad_filter": False,
                "condition_on_previous_text": False,
                "beam_size": 5,
            }
            if initial_prompt and call_count == 0:
                kwargs["initial_prompt"] = initial_prompt
            if use_hotwords and duration >= ISOLATED_HOTWORDS_MIN_SEC:
                kwargs["hotwords"] = hotwords
            segments, info = model.transcribe(padded, **kwargs)
            call_count += 1
            if first_info is None:
                first_info = info
            clip_offset_sec = (
                window_start - clip_start
            ) / ASR_SAMPLE_RATE
            window_start_sec = ISOLATED_PAD_SEC - clip_offset_sec
            for segment in segments:
                seg_start = float(
                    getattr(segment, "start", 0.0) or 0.0
                )
                seg_end = float(
                    getattr(segment, "end", seg_start) or seg_start
                )
                compression = float(
                    getattr(segment, "compression_ratio", 0.0) or 0.0
                )
                if compression > MAX_COMPRESSION_RATIO:
                    continue
                segment_words = list(
                    getattr(segment, "words", None) or []
                )
                if _impossible_speech_rate(
                    len(segment_words),
                    seg_end - seg_start,
                ):
                    continue
                no_speech = float(
                    getattr(segment, "no_speech_prob", 0.0) or 0.0
                )
                mapped_any = False
                for raw_word in segment_words:
                    word = _map_word_to_clip(
                        raw_word,
                        clip,
                        window_start_sec,
                        len(words_by.get(clip.clip_id, [])),
                    )
                    if word is None:
                        continue
                    mapped_any = True
                    words_by.setdefault(clip.clip_id, []).append(word)
                if not mapped_any:
                    text = str(
                        getattr(segment, "text", "")
                    ).strip()
                    if text:
                        texts_by.setdefault(clip.clip_id, []).append(
                            text
                        )
                no_speech_by[clip.clip_id] = max(
                    no_speech_by.get(clip.clip_id, 0.0),
                    no_speech,
                )

    for clip in copies:
        clip_words = words_by.get(clip.clip_id, [])
        segments_text = texts_by.get(clip.clip_id, [])
        clip.words = clip_words
        clip.text = (
            " ".join(word.text for word in clip_words)
            if clip_words
            else " ".join(segments_text)
        )
        clip.no_speech_prob = no_speech_by.get(clip.clip_id, 0.0)
    _rescue_undertranscribed_clips(
        model,
        copies,
        audio,
        language=language,
        hotwords=hotwords,
        use_hotwords=use_hotwords,
        asr_backend=asr_backend,
    )
    _mark_clip_flags(
        copies,
        hotwords=hotwords,
        rms_db_10ms=_rms_db_10ms(audio),
    )

    counts = _flag_counts(copies)
    info = first_info
    return ClipTranscriptionResult(
        clips=copies,
        language=str(
            getattr(info, "language", None) or language or ""
        ),
        language_probability=float(
            getattr(info, "language_probability", 0.0) or 0.0
        ),
        duration_sec=0.0,
        model_size=model_size,
        device=device,
        compute_type=compute_type,
        device_used=device,
        device_requested=device_requested,
        batch_count=call_count,
        editorial_counts=counts,
    )


def _transcribe_batches(
    model: Any,
    batches: Sequence[tuple[np.ndarray, list[tuple[int, float, float]]]],
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    *,
    language: str | None,
    hotwords: str | None,
    initial_prompt: str,
    model_size: str,
    device: str,
    compute_type: str,
    device_requested: str,
    asr_backend: AsrBackend = "faster_whisper",
) -> ClipTranscriptionResult:
    copies = [clip.model_copy(deep=True) for clip in clips]
    by_id = {clip.clip_id: clip for clip in copies}
    words_by: dict[int, list[Word]] = {}
    texts_by: dict[int, list[str]] = {}
    no_speech_by: dict[int, float] = {}
    first_info: Any | None = None
    use_hotwords = bool(hotwords) and _supports_hotwords(model)

    for batch_index, (batch_audio, windows) in enumerate(batches):
        window_by_id = {
            clip_id: (start, end) for clip_id, start, end in windows
        }
        kwargs: dict[str, object] = {
            "language": language,
            "word_timestamps": True,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "beam_size": 5,
            "initial_prompt": (
                (initial_prompt or None) if batch_index == 0 else None
            ),
        }
        if use_hotwords:
            kwargs["hotwords"] = hotwords
        segments, info = model.transcribe(batch_audio, **kwargs)
        if first_info is None:
            first_info = info
        for segment in segments:
            seg_start = float(getattr(segment, "start", 0.0) or 0.0)
            seg_end = float(getattr(segment, "end", seg_start) or seg_start)
            compression = float(
                getattr(segment, "compression_ratio", 0.0) or 0.0
            )
            if compression > MAX_COMPRESSION_RATIO:
                continue
            segment_words = list(getattr(segment, "words", None) or [])
            if _impossible_speech_rate(
                len(segment_words),
                seg_end - seg_start,
            ):
                continue
            no_speech = float(
                getattr(segment, "no_speech_prob", 0.0) or 0.0
            )
            mapped_any = False
            for raw_word in segment_words:
                text = str(getattr(raw_word, "word", "")).strip()
                if not text:
                    continue
                start = float(getattr(raw_word, "start", seg_start) or seg_start)
                end = float(getattr(raw_word, "end", start) or start)
                clip_id = _clip_for_second(windows, (start + end) / 2.0)
                if clip_id is None or clip_id not in by_id:
                    continue
                clip = by_id[clip_id]
                window_start = window_by_id[clip_id][0]
                word = _map_word_to_clip(
                    raw_word,
                    clip,
                    window_start,
                    len(words_by.get(clip_id, [])),
                )
                if word is None:
                    continue
                mapped_any = True
                words_by.setdefault(clip_id, []).append(word)
                no_speech_by[clip_id] = max(
                    no_speech_by.get(clip_id, 0.0),
                    no_speech,
                )
            if not mapped_any:
                text = str(getattr(segment, "text", "")).strip()
                clip_id = _clip_for_second(
                    windows,
                    (seg_start + seg_end) / 2.0,
                )
                if text and clip_id is not None and clip_id in by_id:
                    texts_by.setdefault(clip_id, []).append(text)
                    no_speech_by[clip_id] = max(
                        no_speech_by.get(clip_id, 0.0),
                        no_speech,
                    )

    for clip in copies:
        clip_words = words_by.get(clip.clip_id, [])
        segments_text = texts_by.get(clip.clip_id, [])
        clip.words = clip_words
        clip.text = (
            " ".join(word.text for word in clip_words)
            if clip_words
            else " ".join(segments_text)
        )
        clip.no_speech_prob = no_speech_by.get(clip.clip_id, 0.0)
    _rescue_undertranscribed_clips(
        model,
        copies,
        audio_16k,
        language=language,
        hotwords=hotwords,
        use_hotwords=use_hotwords,
        asr_backend=asr_backend,
    )
    _mark_clip_flags(
        copies,
        hotwords=hotwords,
        rms_db_10ms=_rms_db_10ms(audio_16k),
    )

    counts = _flag_counts(copies)
    info = first_info
    return ClipTranscriptionResult(
        clips=copies,
        language=str(
            getattr(info, "language", None) or language or ""
        ),
        language_probability=float(
            getattr(info, "language_probability", 0.0) or 0.0
        ),
        duration_sec=0.0,
        model_size=model_size,
        device=device,
        compute_type=compute_type,
        device_used=device,
        device_requested=device_requested,
        batch_count=len(batches),
        editorial_counts=counts,
    )


def _build_clip_model(
    *,
    model_size: str,
    asr_backend: AsrBackend,
    device: str,
    compute_type: str,
    model_factory: Callable[..., Any] | None,
) -> Any:
    if model_factory is not None:
        return _load_model(
            model_size,
            device=device,
            compute_type=compute_type,
            model_factory=model_factory,
        )
    if asr_backend == "crisper_whisper":
        return _get_crisper_model(
            model_size,
            device=device,
            compute_type=compute_type,
        )
    return get_cached_model(
        model_size,
        device=device,
        compute_type=compute_type,
    )


def _run_with_cpu_fallback(
    requested_device: str,
    compute_type: str,
    attempt: Callable[[str, str], Any],
) -> tuple[Any, str | None]:
    try:
        return attempt(requested_device, compute_type), None
    except Exception as exc:
        if requested_device != "cuda":
            raise
        fallback = attempt("cpu", "int8")
        return fallback, f"{type(exc).__name__}: {exc}"


def sample_clips_for_glossary(
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    *,
    language: str | None = "pt",
    model_size: str = "large-v3",
    asr_backend: AsrBackend = "faster_whisper",
    max_slice_sec: float = 30.0,
    model_factory: Callable[..., Any] | None = None,
) -> dict[str, object]:
    """Sample real speech windows at five anchors without persisting ASR.

    Anchors sit at 10/30/50/70/90% of the speech clips; the total
    sampled audio stays under the legacy cap (90 s at the default
    30 s slice, hard ceiling of 100 s), so short videos keep every
    anchor while long ones stop adding slices once the cap is hit.
    """
    if max_slice_sec <= 0:
        raise ValueError("max_slice_sec must be positive")
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    speech = [
        clip
        for clip in sorted(clips, key=lambda item: item.start_sample)
        if clip.kind == "speech"
    ]
    if not speech:
        return {
            "ok": True,
            "sample_only": True,
            "clip_count": 0,
            "sample_sec": 0.0,
            "sample_text": "",
            "cuda_fallback_reason": None,
            "next_step": "Nenhum clipe de fala para amostrar.",
        }

    anchors = sorted(
        {
            int(len(speech) * fraction)
            for fraction in (0.10, 0.30, 0.50, 0.70, 0.90)
        }
    )
    max_slice_samples = int(round(max_slice_sec * ASR_SAMPLE_RATE))
    max_total_samples = min(
        int(round(100.0 * ASR_SAMPLE_RATE)),
        max(
            int(round(90.0 * ASR_SAMPLE_RATE)),
            max_slice_samples * 3,
        ),
    )
    separator = np.zeros(
        int(round(0.2 * ASR_SAMPLE_RATE)),
        dtype=np.float32,
    )
    parts: list[np.ndarray] = []
    used_ids: set[int] = set()
    total_samples = 0
    for anchor in anchors:
        slice_parts: list[np.ndarray] = []
        slice_samples = 0
        index = anchor
        while index < len(speech) and slice_samples < max_slice_samples:
            clip = speech[index]
            index += 1
            if clip.clip_id in used_ids:
                continue
            start = max(
                0,
                (clip.start_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
            )
            end = min(
                audio.size,
                (clip.end_sample * ASR_SAMPLE_RATE) // SAMPLE_RATE,
            )
            if end <= start:
                continue
            take = min(end - start, max_slice_samples - slice_samples)
            if take <= 0:
                break
            slice_parts.append(audio[start : start + take])
            slice_samples += take
            used_ids.add(clip.clip_id)
        if not slice_parts:
            continue
        if parts:
            parts.append(separator)
            total_samples += separator.size
        parts.extend(slice_parts)
        total_samples += slice_samples
        if total_samples >= max_total_samples:
            break

    if not parts:
        return {
            "ok": True,
            "sample_only": True,
            "clip_count": len(speech),
            "sample_sec": 0.0,
            "sample_text": "",
            "cuda_fallback_reason": None,
            "next_step": "Nenhum trecho de fala pôde ser amostrado.",
        }

    sample_audio = np.concatenate(parts)[:max_total_samples]
    requested_device = (
        "cuda" if detect_cuda_available() else "cpu"
    )
    compute_type = "float16" if requested_device == "cuda" else "int8"

    def attempt(device: str, selected_compute: str) -> str:
        model = _build_clip_model(
            model_size=model_size,
            asr_backend=asr_backend,
            device=device,
            compute_type=selected_compute,
            model_factory=model_factory,
        )
        segments, _info = model.transcribe(
            sample_audio,
            language=language,
            vad_filter=False,
            condition_on_previous_text=False,
            beam_size=5,
            word_timestamps=False,
        )
        return " ".join(
            str(getattr(segment, "text", "")).strip()
            for segment in segments
            if str(getattr(segment, "text", "")).strip()
        )

    sample_text, fallback_reason = _run_with_cpu_fallback(
        requested_device,
        compute_type,
        attempt,
    )
    return {
        "ok": True,
        "sample_only": True,
        "clip_count": len(speech),
        "sample_sec": round(sample_audio.size / ASR_SAMPLE_RATE, 3),
        "sample_text": sample_text,
        "cuda_fallback_reason": fallback_reason,
        "next_step": (
            "Extraia 15-35 nomes proprios, marcas, siglas e jargoes "
            "tecnicos de sample_text (corrigindo grafias foneticas) e "
            "chame cut_analyze(..., glossary=[...], sample_only=False)."
        ),
    }




def _is_sentence_initial(text: str, start: int) -> bool:
    prefix = text[:start].rstrip()
    return not prefix or prefix[-1] in ".!?"


_GLOSSARY_NOISE_FOLDED = frozenset(
    {
        "nem",
        "meio",
        "resolve",
        "resolver",
        "escreve",
        "escrever",
        "bonitinho",
        "bonito",
        "legal",
        "otimo",
        "facil",
        "dificil",
        "rapido",
        "grande",
        "pequeno",
        "melhor",
        "pior",
        "certo",
        "errado",
        "simples",
        "basico",
        "claro",
        "obvio",
        "muito",
        "pouco",
        "bastante",
        "quase",
        "sempre",
        "nunca",
        "ainda",
        "agora",
        "depois",
        "antes",
        "aqui",
        "ali",
        "entao",
        "assim",
        "talvez",
        "apenas",
        "somente",
        "tipo",
        "fala",
        "mostra",
        "abre",
        "fecha",
        "manda",
        "pega",
        "coloca",
        "tira",
        "passa",
        "entra",
        "sai",
        "fica",
        "volta",
        "muda",
        "cria",
        "gera",
        "funciona",
        "acontece",
        "parece",
        "comeca",
        "termina",
        "continua",
        "esse",
        "essa",
        "esses",
        "essas",
        "este",
        "esta",
        "estes",
        "estas",
        "isso",
        "isto",
        "aquele",
        "aquela",
        "modelo",
        "modelos",
        "codigo",
        "sistema",
        "projeto",
        "video",
        "canal",
        "forma",
        "coisa",
        "coisas",
        "pessoa",
        "pessoas",
        "tempo",
        "mundo",
        "hoje",
        "gente",
        "neve",
        "teste",
        "testes",
        "dados",
        "parte",
        "exemplo",
        "jeito",
        "passo",
        "passos",
        "ponto",
        "pontos",
        "trabalho",
        "empresa",
        "empresas",
        "ferramenta",
        "ferramentas",
        "problema",
        "problemas",
        "resultado",
        "resultados",
    }
)


_COMMON_VERBS_FOLDED = frozenset(
    {
        "dar",
        "dizer",
        "diz",
        "era",
        "esta",
        "estao",
        "estar",
        "estava",
        "estavam",
        "fala",
        "falar",
        "falou",
        "faz",
        "fazer",
        "fez",
        "foi",
        "foram",
        "pode",
        "poder",
        "precisa",
        "precisar",
        "quer",
        "querer",
        "sabe",
        "saber",
        "sao",
        "ser",
        "tem",
        "ter",
        "vai",
        "ver",
        "vir",
        "ontem",
        "hoje",
        "agora",
        "aqui",
        "ali",
        "depois",
        "antes",
        "cedo",
        "tarde",
        "nunca",
    }
) | _GLOSSARY_NOISE_FOLDED



_GLOSSARY_COMMON_FOLDED = frozenset(
    {
        "deles",
        "delas",
        "vao",
        "pra",
        "pro",
        "quem",
        "entao",
        "agora",
        "isso",
        "aqui",
        "ali",
        "como",
        "onde",
        "quando",
        "porque",
        "tambem",
        "muito",
        "tudo",
        "nada",
        "gente",
        "coisa",
        "coisas",
        "fazer",
        "pode",
        "tem",
        "ser",
        "esta",
        "estao",
        "tipo",
        "cara",
        "olha",
        "vamos",
        "nenhuma",
        "nenhum",
        "real",
        "historia",
        "pior",
        "melhor",
        "propria",
        "dentro",
        "parte",
        "vida",
        "caso",
        "lado",
        "ponto",
        "sempre",
        "nunca",
        "talvez",
        "apenas",
        "quase",
        "fora",
        "mundo",
        "forma",
        "jeito",
        "hora",
        "dia",
        "ano",
        "anos",
        "tempo",
        "assim",
        "sobre",
        "mais",
        "menos",
        "fala",
        "falava",
        "usando",
        "fazendo",
        "quer",
        "sabe",
        "hoje",
        "depois",
        "antes",
        "ainda",
    }
) | _GLOSSARY_NOISE_FOLDED
_GLOSSARY_BLOCKED_FOLDED = frozenset(
    {
        "nao",
        "ate",
        "empresa",
        "empresas",
        "pessoa",
        "pessoas",
        "coisa",
        "coisas",
        "mundo",
        "tempo",
        "forma",
        "jeito",
        "gente",
        "tudo",
        "nada",
        "aqui",
        "agora",
        "entao",
        "pode",
        "vai",
        "tem",
    }
)
_TRAILING_CONNECTOR_FOLDED = frozenset(
    {"e", "ou", "de", "da", "do"}
)
_TECH_GLOSSARY_ACRONYMS = frozenset(
    {
        "ia",
        "ai",
        "mcp",
        "api",
        "llm",
        "gpu",
        "cpu",
        "cli",
        "sdk",
        "sql",
        "csv",
        "pdf",
        "json",
        "html",
        "css",
        "obs",
        "fps",
        "sfx",
        "lufs",
    }
)


def _is_unknown_single_token_acronym(surface: str, count: int) -> bool:
    text = str(surface or "").strip()
    if count >= 2 or not text or len(text) < 2:
        return False
    if any(character.isspace() for character in text):
        return False
    if not text.isupper() or not any(
        character.isalpha() for character in text
    ):
        return False
    key = "".join(_normalize_tokens(text))
    return key not in _TECH_GLOSSARY_ACRONYMS


def extract_post_transcript_glossary_candidates(
    clips: Sequence[AtomicClip],
    existing_glossary: Sequence[str] = (),
    *,
    max_candidates: int = 20,
) -> list[str]:
    """Suggest glossary terms the transcript itself surfaced.

    Collects proper-name/acronym phrases (skipping lone sentence-initial
    capitals) plus frequent content words, excluding anything already
    in ``existing_glossary``. Proper phrases rank first, then content
    words by frequency; ordering is deterministic (count, first seen).
    """
    if max_candidates <= 0:
        return []
    existing_keys = {
        " ".join(_normalize_tokens(term))
        for term in existing_glossary
        if " ".join(_normalize_tokens(term))
    }
    token_re = re.compile(r"[^\W_]+", re.UNICODE)
    proper: dict[str, dict[str, Any]] = {}
    content: dict[str, dict[str, Any]] = {}
    sequence = 0

    def register(
        bucket: dict[str, dict[str, Any]],
        key: str,
        surface: str,
    ) -> None:
        nonlocal sequence
        entry = bucket.get(key)
        if entry is None:
            bucket[key] = {
                "surface": surface,
                "count": 1,
                "first": sequence,
            }
            sequence += 1
        else:
            entry["count"] += 1

    prepared: list[tuple[str, list[re.Match[str]]]] = []
    lowercase_seen: set[str] = set()
    for clip in clips:
        if isinstance(clip, dict):
            kind = clip.get("kind", "speech")
            text = str(clip.get("text") or "")
        else:
            kind = getattr(clip, "kind", "speech")
            text = getattr(clip, "text", "") or ""
        if kind != "speech" or not text:
            continue
        tokens = list(token_re.finditer(text))
        prepared.append((text, tokens))
        for match in tokens:
            if match.group()[:1].islower():
                lowercase_seen.update(_normalize_tokens(match.group()))

    def register_run(
        run_matches: list[re.Match[str]],
        clip_text: str,
    ) -> None:
        trimmed = list(run_matches)
        while len(trimmed) > 1:
            first = trimmed[0]
            first_key_parts = _normalize_tokens(first.group())
            first_key = first_key_parts[0] if first_key_parts else ""
            if not (
                _is_sentence_initial(clip_text, first.start())
                and (
                    first_key in lowercase_seen
                    or first_key in _STOPWORDS
                )
            ):
                break
            trimmed.pop(0)
        while len(trimmed) > 1:
            last_parts = _normalize_tokens(trimmed[-1].group())
            if not last_parts or last_parts[0] not in (
                _TRAILING_CONNECTOR_FOLDED
            ):
                break
            trimmed.pop()
        if not trimmed:
            return
        if len(trimmed) == 1:
            only_parts = _normalize_tokens(trimmed[0].group())
            if only_parts and only_parts[0] in (
                _TRAILING_CONNECTOR_FOLDED
            ):
                return
        acronym = (
            len(trimmed) == 1
            and trimmed[0].group().isupper()
            and len(trimmed[0].group()) >= 2
        )
        qualifies = (
            acronym
            or len(trimmed) >= 2
            or not _is_sentence_initial(clip_text, trimmed[0].start())
        )
        if not qualifies:
            return
        surface = " ".join(match.group() for match in trimmed)
        if set(_normalize_tokens(surface)) & (
            _GLOSSARY_BLOCKED_FOLDED
            | _GLOSSARY_COMMON_FOLDED
            | {
                "entao",
                "agora",
                "depois",
                "quando",
                "porque",
                "mais",
            }
        ):
            return
        key = " ".join(_normalize_tokens(surface))
        if key and key not in existing_keys:
            register(proper, key, surface)

    for text, tokens in prepared:
        run: list[re.Match[str]] = []
        for match in tokens:
            surface_token = match.group()
            folded_parts = _normalize_tokens(surface_token)
            is_connector = bool(folded_parts) and (
                folded_parts[0] in _TRAILING_CONNECTOR_FOLDED
            )
            capitalized = (
                surface_token[:1].isupper()
                and any(
                    character.isalpha() for character in surface_token
                )
                and not is_connector
            )
            if capitalized:
                run.append(match)
            else:
                register_run(run, text)
                run = []
        register_run(run, text)

        surfaces: dict[str, str] = {}
        for match in tokens:
            normalized = _normalize_tokens(match.group())
            if normalized:
                surfaces.setdefault(normalized[0], match.group())
        for token in _normalize_tokens(text):
            surface = surfaces.get(token, token)
            is_acronym = len(token) == 2 and surface.isupper()
            if len(token) < 3 and not is_acronym:
                continue
            if (
                token in _STOPWORDS
                or token in _COMMON_VERBS_FOLDED
                or token in _GLOSSARY_BLOCKED_FOLDED
                or token in _GLOSSARY_COMMON_FOLDED
                or token
                in {"entao", "agora", "depois", "quando", "porque", "mais"}
                or token.isdigit()
            ):
                continue
            register(content, token, surface)

    candidates: list[str] = []
    seen_keys: set[str] = set()
    for key in sorted(
        proper,
        key=lambda item: (-proper[item]["count"], proper[item]["first"]),
    ):
        count = int(proper[key]["count"])
        surface = str(proper[key]["surface"] or "")
        if _is_unknown_single_token_acronym(surface, count):
            continue
        seen_keys.add(key)
        candidates.append(surface)
    for key in sorted(
        content,
        key=lambda item: (-content[item]["count"], content[item]["first"]),
    ):
        if key in seen_keys or key in existing_keys:
            continue
        count = int(content[key]["count"])
        if count < 2:
            continue
        surface = str(content[key]["surface"] or "")
        has_digit = any(character.isdigit() for character in key)
        is_acronym = (
            len(surface) >= 2
            and surface.isupper()
            and any(character.isalpha() for character in surface)
        )
        if (
            not has_digit
            and not is_acronym
            and (len(key) < 4 or count < 3)
        ):
            continue
        seen_keys.add(key)
        candidates.append(surface)
    return candidates[:max_candidates]


suggest_post_glossary_candidates = (
    extract_post_transcript_glossary_candidates
)


def _shared_word_payload(
    word: Word,
    clip: AtomicClip,
) -> dict[str, object]:
    return {
        "text": word.text,
        "start_sample": int(word.start_sample),
        "end_sample": int(word.end_sample),
        "probability": word.probability,
        "low_confidence": bool(word.low_confidence),
        "clip_id": int(clip.clip_id),
        "index_in_clip": int(word.index),
        "no_speech_prob": float(clip.no_speech_prob),
        "vad_prob": float(clip.vad_speech_prob),
    }


def _shared_segment_payload(clip: AtomicClip) -> dict[str, object]:
    return {
        "clip_id": int(clip.clip_id),
        "kind": clip.kind,
        "start_sample": int(clip.start_sample),
        "end_sample": int(clip.end_sample),
        "text": clip.text,
        "flags": list(clip.flags),
        "peak_db": float(clip.peak_db),
        "retake_group": clip.retake_group,
        "no_speech_prob": float(clip.no_speech_prob),
        "vad_speech_prob": float(clip.vad_speech_prob),
        "protected_left": bool(clip.protected_left),
        "protected_right": bool(clip.protected_right),
        "trimmed_left": bool(clip.trimmed_left),
        "trimmed_right": bool(clip.trimmed_right),
    }


def _clip_vad_probs(
    clips: Sequence[AtomicClip],
    duration_sec: float,
) -> list[float]:
    bins = max(0, int(round(float(duration_sec) * 100.0)))
    if bins <= 0:
        return []
    values = np.zeros(bins, dtype=np.float64)
    for clip in clips:
        if clip.kind != "speech":
            continue
        start_bin = max(0, int(round(clip.start_sample / SAMPLE_RATE * 100.0)))
        end_bin = min(
            bins,
            int(round(clip.end_sample / SAMPLE_RATE * 100.0)),
        )
        if end_bin > start_bin:
            values[start_bin:end_bin] = max(
                float(values[start_bin:end_bin].max()),
                float(clip.vad_speech_prob),
            )
    return [round(float(value), 6) for value in values]


def _shared_clip_cache_payload(
    result: ClipTranscriptionResult,
) -> dict[str, object]:
    words: list[dict[str, object]] = []
    segments: list[dict[str, object]] = []
    for clip in result.clips:
        segments.append(_shared_segment_payload(clip))
        for word in clip.words:
            words.append(_shared_word_payload(word, clip))
    return {
        "engine": "vf_cut",
        "language": result.language,
        "language_probability": float(result.language_probability),
        "duration_sec": float(result.duration_sec),
        "model_size": result.model_size,
        "device": result.device,
        "device_used": result.device_used,
        "device_requested": result.device_requested,
        "cuda_fallback_reason": result.cuda_fallback_reason,
        "compute_type": result.compute_type,
        "batch_count": int(result.batch_count),
        "chunk_count": int(result.batch_count),
        "editorial_counts": dict(result.editorial_counts),
        "vad_probs_10ms": _clip_vad_probs(
            result.clips,
            result.duration_sec,
        ),
        "words": words,
        "segments": segments,
    }


def _restore_shared_clip_words(
    clip: AtomicClip,
    raw_words: Sequence[Mapping[str, object]],
) -> list[Word]:
    words: list[Word] = []
    for index, raw in enumerate(raw_words):
        text = str(raw.get("text") or raw.get("word") or "").strip()
        if not text:
            continue
        start_raw = raw.get("start_sample", 0)
        end_raw = raw.get("end_sample", start_raw)
        try:
            start = max(0, int(start_raw))
            end = max(start + 1, int(end_raw))
        except (TypeError, ValueError):
            continue
        probability_raw = raw.get("probability")
        probability = (
            max(0.0, min(1.0, float(probability_raw)))
            if isinstance(probability_raw, (int, float))
            and not isinstance(probability_raw, bool)
            else None
        )
        words.append(
            Word(
                index=index,
                text=text,
                start_sample=start,
                end_sample=end,
                probability=probability,
                low_confidence=bool(
                    raw.get("low_confidence")
                    or (
                        probability is not None and probability < 0.5
                    )
                ),
            )
        )
    return words


def _restore_cached_clip_transcription(
    clips: Sequence[AtomicClip],
    payload: Mapping[str, object],
    *,
    model_size: str,
    language: str | None,
    hotwords: str | None,
    audio_duration_sec: float,
) -> ClipTranscriptionResult | None:
    raw_words = payload.get("words")
    if not isinstance(raw_words, list):
        return None
    raw_segments = payload.get("segments")
    segments_by_id: dict[int, Mapping[str, object]] = {}
    if isinstance(raw_segments, list):
        for item in raw_segments:
            if isinstance(item, Mapping):
                raw_id = item.get("clip_id")
                if isinstance(raw_id, int) and not isinstance(raw_id, bool):
                    segments_by_id[raw_id] = item
    copies = [clip.model_copy(deep=True) for clip in clips]
    speech_clips = [clip for clip in copies if clip.kind == "speech"]
    words_by_clip: dict[int, list[Mapping[str, object]]] = {}
    for item in raw_words:
        if not isinstance(item, Mapping):
            continue
        raw_clip_id = item.get("clip_id")
        clip_id = (
            raw_clip_id
            if isinstance(raw_clip_id, int)
            and not isinstance(raw_clip_id, bool)
            and any(clip.clip_id == raw_clip_id for clip in speech_clips)
            else None
        )
        if clip_id is None and speech_clips:
            try:
                midpoint = (
                    int(item.get("start_sample", 0))
                    + max(
                        int(item.get("start_sample", 0)),
                        int(
                            item.get(
                                "end_sample",
                                item.get("start_sample", 0),
                            )
                        ),
                    )
                ) / 2.0
            except (TypeError, ValueError):
                midpoint = 0.0
            containing = next(
                (
                    clip
                    for clip in speech_clips
                    if clip.start_sample <= midpoint <= clip.end_sample
                ),
                None,
            )
            if containing is None:
                containing = min(
                    speech_clips,
                    key=lambda clip: abs(
                        clip.start_sample - midpoint
                    ),
                )
            clip_id = containing.clip_id
        if clip_id is not None:
            words_by_clip.setdefault(clip_id, []).append(item)
    for clip in copies:
        cached_segment = segments_by_id.get(clip.clip_id)
        if cached_segment is not None:
            if isinstance(cached_segment.get("text"), str):
                clip.text = str(cached_segment.get("text") or "")
            flags = cached_segment.get("flags")
            if isinstance(flags, list):
                clip.flags = [
                    str(flag)  # type: ignore[list-item]
                    for flag in flags
                    if isinstance(flag, str)
                ]
            for key in (
                "no_speech_prob",
                "vad_speech_prob",
                "peak_db",
            ):
                value = cached_segment.get(key)
                if isinstance(value, (int, float)) and not isinstance(
                    value, bool
                ):
                    setattr(clip, key, float(value))
        if clip.kind == "speech":
            clip_words = _restore_shared_clip_words(
                clip,
                words_by_clip.get(clip.clip_id, []),
            )
            clip.words = clip_words
            clip.text = " ".join(word.text for word in clip_words)
    _mark_clip_flags(copies, hotwords=hotwords)
    language_value = str(
        payload.get("language") or language or ""
    )
    try:
        language_probability = float(
            payload.get("language_probability", 0.0) or 0.0
        )
    except (TypeError, ValueError):
        language_probability = 0.0
    try:
        duration_sec = float(
            payload.get("duration_sec", audio_duration_sec)
            or audio_duration_sec
        )
    except (TypeError, ValueError):
        duration_sec = audio_duration_sec
    counts = _flag_counts(copies)
    device = str(payload.get("device") or "")
    device_used = str(payload.get("device_used") or device)
    device_requested = str(
        payload.get("device_requested") or device_used
    )
    return ClipTranscriptionResult(
        clips=copies,
        language=language_value,
        language_probability=language_probability,
        duration_sec=duration_sec,
        model_size=str(payload.get("model_size") or model_size),
        device=device or device_used,
        compute_type=str(payload.get("compute_type") or "int8"),
        device_used=device_used,
        device_requested=device_requested,
        cuda_fallback_reason=(
            str(payload["cuda_fallback_reason"])
            if payload.get("cuda_fallback_reason")
            else None
        ),
        batch_count=int(
            payload.get("batch_count")
            or payload.get("chunk_count")
            or 0
        ),
        editorial_counts=counts,
    )


def _shared_asr_prompt_signature(
    *,
    initial_prompt: str = "",
    hotwords: str | None = None,
    topic: str = "",
    glossary: Sequence[str] = (),
) -> str:
    normalized_terms = "\x1f".join(
        sorted(
            {
                " ".join(str(item).strip().casefold().split())
                for item in (glossary or ())
                if str(item or "").strip()
            }
        )
    )
    raw = "\0".join(
        (
            str(initial_prompt or ""),
            str(hotwords or ""),
            str(topic or ""),
            normalized_terms,
        )
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def transcribe_clips(
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    *,
    language: str | None = "pt",
    model_size: str = "large-v3",
    asr_backend: AsrBackend = "faster_whisper",
    glossary: Sequence[str] = (),
    topic: str = "",
    initial_prompt: str = "",
    isolate_clips: bool = True,
    model_factory: Callable[..., Any] | None = None,
    video_path: str | Path | None = None,
) -> ClipTranscriptionResult:
    """Transcribe only speech clips, one clip per call by default."""
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    duration = audio.size / ASR_SAMPLE_RATE
    speech_clips = [
        clip for clip in clips if clip.kind == "speech"
    ]
    batches = (
        []
        if isolate_clips
        else pack_clip_batches(clips, audio)
    )
    requested_device = (
        "cuda" if detect_cuda_available() else "cpu"
    )
    compute_type = "float16" if requested_device == "cuda" else "int8"
    hotwords = build_hotwords(glossary, topic)
    prompt_signature = _shared_asr_prompt_signature(
        initial_prompt=initial_prompt,
        hotwords=hotwords,
        topic=topic,
        glossary=glossary,
    )

    if video_path is not None and speech_clips:
        cached_payload = load_shared_asr_cache(
            Path(str(video_path)),
            model_size,
            language or "",
            glossary=glossary,
        )
        stored_prompt = (
            str(cached_payload.get("prompt_signature") or "")
            if isinstance(cached_payload, Mapping)
            else ""
        )
        if cached_payload is not None and (
            not stored_prompt or stored_prompt == prompt_signature
        ):
            restored = _restore_cached_clip_transcription(
                clips,
                cached_payload,
                model_size=model_size,
                language=language,
                hotwords=hotwords,
                audio_duration_sec=duration,
            )
            if restored is not None:
                return restored

    if not speech_clips or (not isolate_clips and not batches):
        copies = [clip.model_copy(deep=True) for clip in clips]
        return ClipTranscriptionResult(
            clips=copies,
            language=language or "",
            language_probability=0.0,
            duration_sec=duration,
            model_size=model_size,
            device=requested_device,
            compute_type=compute_type,
            device_used=requested_device,
            device_requested=requested_device,
            batch_count=0,
            editorial_counts=_flag_counts(copies),
        )

    def attempt(device: str, selected_compute: str) -> ClipTranscriptionResult:
        model = _build_clip_model(
            model_size=model_size,
            asr_backend=asr_backend,
            device=device,
            compute_type=selected_compute,
            model_factory=model_factory,
        )
        if isolate_clips:
            result = _transcribe_isolated_clips(
                model,
                clips,
                audio,
                language=language,
                hotwords=hotwords,
                initial_prompt=initial_prompt,
                model_size=model_size,
                device=device,
                compute_type=selected_compute,
                device_requested=requested_device,
                asr_backend=asr_backend,
            )
        else:
            result = _transcribe_batches(
                model,
                batches,
                clips,
                audio,
                language=language,
                hotwords=hotwords,
                initial_prompt=initial_prompt,
                model_size=model_size,
                device=device,
                compute_type=selected_compute,
                device_requested=requested_device,
                asr_backend=asr_backend,
            )
        return replace(result, duration_sec=duration)

    result, fallback_reason = _run_with_cpu_fallback(
        requested_device,
        compute_type,
        attempt,
    )
    final_result = (
        result
        if fallback_reason is None
        else replace(
            result,
            device_requested="cuda",
            cuda_fallback_reason=fallback_reason,
        )
    )
    if video_path is not None:
        save_shared_asr_cache(
            Path(str(video_path)),
            model_size,
            language or "",
            _shared_clip_cache_payload(final_result),
            glossary=glossary,
            prompt_signature=prompt_signature,
        )
    return final_result
