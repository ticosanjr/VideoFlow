"""Batched Whisper transcription with VAD macro-chunks for vf_decup v6.0."""

from __future__ import annotations

import gc
import hashlib
import inspect
import math
import re
import threading
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from vf_core.ctc_utils import fold_text_for_ctc
from vf_core.video_cache import (
    load_shared_asr_cache,
    save_shared_asr_cache,
)

from .acoustic import BIN_SAMPLES_16K, BIN_SAMPLES_48K, estimate_noise_floor_db
from .media import register_windows_cuda_dlls
from .models import ANALYSIS_SAMPLE_RATE, SAMPLE_RATE, AsrBackend, AtomicClip

try:
    from faster_whisper import BatchedInferencePipeline, WhisperModel
except ImportError:  # pragma: no cover - exercised only without the dependency
    BatchedInferencePipeline = None  # type: ignore[assignment,misc]
    WhisperModel = None  # type: ignore[assignment,misc]

MACRO_CHUNK_MAX_SEC = 28.0
VAD_SPLIT_SILENCE_SEC = 1.2
VAD_PAD_SEC = 0.20
MACRO_CHUNK_OVERLAP_SEC = 0.50
BREATH_SPLIT_MIN_MS = 120
BREATH_MAX_VAD_PROB = 0.20
DEFAULT_CUDA_BATCH_SIZE = 8
DEFAULT_CPU_BATCH_SIZE = 4
ASR_SAMPLE_RATE = ANALYSIS_SAMPLE_RATE
MAX_PLAUSIBLE_WPS = 8.5
MIN_TOKENS_FOR_WPS_CHECK = 5
MAX_COMPRESSION_RATIO = 2.4
VAD_THRESHOLD = 0.5
VAD_LOW_PROB = 0.25
NON_SPEECH_MIN_DURATION_SEC = 1.2
NON_SPEECH_MIN_PEAK_DB = -24.0

_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_BIN_SECONDS = 0.01
_PROMPT_PREFIXES = {
    "pt": "Assunto e termos deste vídeo:",
    "en": "Topic and terms in this video:",
    "it": "Argomento e termini di questo video:",
    "es": "Tema y términos de este video:",
}
_PROMPT_MAX_CHARS = 850
ASR_FLAG_HYGIENE_VERSION = 2
_INTERNAL_STUTTER_STOPLIST = frozenset(
    {
        "muito",
        "bem",
        "mais",
        "ja",
        "devagar",
        "pouco",
        "nao",
        "sem",
        "nem",
        "nunca",
    }
)


def _internal_stutter_token(token: str) -> str:
    return fold_text_for_ctc(str(token or ""))


def _internal_stutter_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in re.findall(r"[^\W_]+", str(text or ""), flags=re.UNICODE):
        token = _internal_stutter_token(raw)
        if len(token) >= 2 and token.isalpha():
            tokens.append(token)
    return tokens


def internal_stutter_present(text: str) -> bool:
    """True only for two adjacent identical alphabetic tokens (len >= 2)."""
    tokens = _internal_stutter_tokens(text)
    for left, right in zip(tokens, tokens[1:], strict=False):
        if left != right or left in _INTERNAL_STUTTER_STOPLIST:
            continue
        return True
    return False


def sanitize_internal_stutter_flags(payload: Any) -> Any:
    """Drop stale ``INTERNAL_STUTTER`` flags from cached clip/word payloads."""
    if isinstance(payload, Mapping):
        updated = {
            key: sanitize_internal_stutter_flags(value)
            for key, value in payload.items()
        }
        flags = updated.get("flags")
        if isinstance(flags, list) and "INTERNAL_STUTTER" in flags:
            text = str(
                updated.get("text")
                or updated.get("word")
                or updated.get("snippet")
                or ""
            )
            if not internal_stutter_present(text):
                updated["flags"] = [
                    flag for flag in flags if flag != "INTERNAL_STUTTER"
                ]
        return updated
    if isinstance(payload, list):
        return [sanitize_internal_stutter_flags(item) for item in payload]
    return payload


def _recomputed_internal_stutter_flag(
    flags: Sequence[object],
    text: str,
    *,
    kind: str = "speech",
) -> list[str]:
    cleaned = [str(flag) for flag in flags if isinstance(flag, str)]
    if kind != "speech" or not internal_stutter_present(text):
        return [flag for flag in cleaned if flag != "INTERNAL_STUTTER"]
    if "INTERNAL_STUTTER" not in cleaned:
        cleaned.append("INTERNAL_STUTTER")
    return cleaned


def recompute_clip_editorial_flags(clips: Sequence[Any]) -> list[Any]:
    """Recompute ``INTERNAL_STUTTER`` on clips loaded from cached payloads.

    ``AtomicClip`` instances are updated in place and returned; mapping
    payloads are also mutated when they are dictionaries so callers that keep
    the original list observe the sanitized flags.
    """
    result: list[Any] = []
    for item in clips:
        if isinstance(item, Mapping):
            text = str(item.get("text") or "")
            kind = str(item.get("kind") or "speech")
            raw_flags = item.get("flags")
            flags = list(raw_flags) if isinstance(raw_flags, list) else []
            updated_flags = _recomputed_internal_stutter_flag(
                flags,
                text,
                kind=kind,
            )
            if isinstance(item, dict):
                item["flags"] = updated_flags
                result.append(item)
            else:
                updated = dict(item)
                updated["flags"] = updated_flags
                result.append(updated)
            continue
        if isinstance(item, AtomicClip):
            text = item.text.strip()
            if not text and item.words:
                text = " ".join(word.text for word in item.words).strip()
            updated_flags = _recomputed_internal_stutter_flag(
                item.flags,
                text,
                kind=item.kind,
            )
            if updated_flags != list(item.flags):
                item.flags = updated_flags  # type: ignore[assignment]
            result.append(item)
            continue
        result.append(item)
    return result


def recompute_graph_editorial_flags(graph: Any) -> Any:
    """Recompute clip and word stutter flags on a cached ``WordGraph``."""
    clips = list(getattr(graph, "clips", ()) or ())
    words = list(getattr(graph, "words", ()) or ())
    recompute_clip_editorial_flags(clips)
    clip_by_id = {clip.clip_id: clip for clip in clips}
    words_by_clip: dict[int, list[Any]] = {}
    for word in words:
        words_by_clip.setdefault(word.clip_id, []).append(word)
    for clip_id, clip_words in words_by_clip.items():
        clip = clip_by_id.get(clip_id)
        if clip is not None and clip.kind != "speech":
            continue
        ordered = sorted(
            clip_words,
            key=lambda word: (
                int(getattr(word, "index_in_clip", 0)),
                int(getattr(word, "word_id", 0)),
            ),
        )
        token_owners: list[tuple[str, Any]] = []
        for word in ordered:
            for token in _internal_stutter_tokens(str(word.text or "")):
                token_owners.append((token, word))
        stutter_words: set[int] = set()
        for (left_token, left_word), (right_token, right_word) in zip(
            token_owners,
            token_owners[1:],
            strict=False,
        ):
            if (
                left_token != right_token
                or left_token in _INTERNAL_STUTTER_STOPLIST
            ):
                continue
            stutter_words.add(int(left_word.word_id))
            stutter_words.add(int(right_word.word_id))
        for word in ordered:
            flags = [
                flag
                for flag in word.flags
                if flag != "INTERNAL_STUTTER"
            ]
            if int(word.word_id) in stutter_words:
                flags.append("INTERNAL_STUTTER")
            if flags != list(word.flags):
                word.flags = flags
    return graph


@dataclass(frozen=True)
class MacroChunk:
    start_sample_16k: int
    end_sample_16k: int
    overlap_left_samples: int = 0
    overlap_right_samples: int = 0

    def __iter__(self):
        """Compatibility tuple yielding 48 kHz boundaries for legacy callers."""
        scale = SAMPLE_RATE // ASR_SAMPLE_RATE
        yield self.start_sample_16k * scale
        yield self.end_sample_16k * scale


@dataclass
class RawAsrWord:
    text: str
    start_sample: int
    end_sample: int
    probability: float | None = None
    no_speech_prob: float = 0.0
    vad_prob: float = 1.0


@dataclass
class AsrTranscriptionResult:
    words: list[RawAsrWord]
    vad_probs_10ms: np.ndarray
    non_speech_spans: list[tuple[int, int, float]]
    language: str
    language_probability: float
    duration_sec: float
    model_size: str
    device_used: str
    device_requested: str
    compute_type: str
    cuda_fallback_reason: str | None
    chunk_count: int


def _dedupe_terms(glossary: Sequence[str], topic: str) -> list[str]:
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

    prefix = _PROMPT_PREFIXES.get((language or "").lower()[:2], "Terms:")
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


def detect_cuda_available() -> bool:
    register_windows_cuda_dlls()
    try:
        import ctranslate2
    except ImportError:
        return False
    try:
        return ctranslate2.get_cuda_device_count() > 0
    except (RuntimeError, OSError):
        return False


_MODEL_CACHE: dict[tuple[str, str, str], Any] = {}
_MODEL_LOCK = threading.Lock()


def unload_asr_models() -> None:
    """Drop cached Whisper models and release CUDA memory when available."""
    with _MODEL_LOCK:
        _MODEL_CACHE.clear()
    gc.collect()
    try:
        import torch
    except ImportError:
        return
    cuda = getattr(torch, "cuda", None)
    empty_cache = getattr(cuda, "empty_cache", None)
    if callable(empty_cache):
        try:
            empty_cache()
        except RuntimeError:
            return


def _load_model(
    model_size: str,
    *,
    device: str,
    compute_type: str,
    model_factory: Callable[..., Any] | None,
) -> Any:
    if model_factory is not None:
        return model_factory(model_size, device=device, compute_type=compute_type)
    register_windows_cuda_dlls()
    if WhisperModel is None:
        raise RuntimeError("faster-whisper is not installed")
    return WhisperModel(model_size, device=device, compute_type=compute_type)


def get_cached_model(
    model_size: str,
    *,
    device: str,
    compute_type: str,
) -> Any:
    key = (model_size, device, compute_type)
    with _MODEL_LOCK:
        cached = _MODEL_CACHE.get(key)
        if cached is not None:
            return cached
    model = _load_model(
        model_size,
        device=device,
        compute_type=compute_type,
        model_factory=None,
    )
    with _MODEL_LOCK:
        _MODEL_CACHE.setdefault(key, model)
        return _MODEL_CACHE[key]


def _sanitize_probs(raw: object) -> np.ndarray:
    if raw is None:
        return np.empty(0, dtype=np.float64)
    if hasattr(raw, "detach"):
        raw = raw.detach().cpu().numpy()  # type: ignore[union-attr]
    array = np.asarray(raw, dtype=np.float64).reshape(-1)
    if array.size == 0:
        return array
    array = np.nan_to_num(array, nan=0.0, posinf=1.0, neginf=0.0)
    return np.clip(array, 0.0, 1.0)


def _map_probs_to_10ms(
    raw_probs: np.ndarray,
    audio_size: int,
    target_bins: int,
) -> np.ndarray:
    if target_bins <= 0:
        return np.empty(0, dtype=np.float64)
    if raw_probs.size == 0:
        return np.zeros(target_bins, dtype=np.float64)
    if raw_probs.size == 1:
        return np.full(target_bins, float(raw_probs[0]), dtype=np.float64)
    if raw_probs.size == target_bins:
        return raw_probs.astype(np.float64, copy=True)
    window_count = max(1, (audio_size + 511) // 512)
    if raw_probs.size == window_count:
        centers = (np.arange(target_bins, dtype=np.int64) * BIN_SAMPLES_16K) + 80
        indices = np.minimum(raw_probs.size - 1, centers // 512)
        return raw_probs[indices].astype(np.float64, copy=True)
    source_centers = (np.arange(target_bins, dtype=np.float64) + 0.5) * (
        raw_probs.size / target_bins
    )
    indices = np.clip(source_centers.astype(np.int64), 0, raw_probs.size - 1)
    return raw_probs[indices].astype(np.float64, copy=True)


def compute_vad_probs_10ms(
    audio_16k: np.ndarray,
    *,
    vad_probs_fn: Callable[[np.ndarray], object] | None = None,
) -> np.ndarray:
    """Return Silero VAD probabilities resampled to 10 ms bins in [0, 1]."""
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a one-dimensional array")
    target_bins = int(audio.size // BIN_SAMPLES_16K)
    if target_bins <= 0:
        return np.empty(0, dtype=np.float64)
    if vad_probs_fn is not None:
        raw = _sanitize_probs(vad_probs_fn(audio))
        return _map_probs_to_10ms(raw, int(audio.size), target_bins)

    from faster_whisper.vad import get_vad_model

    model = get_vad_model()
    padding = (-int(audio.size)) % 512
    padded = np.pad(audio, (0, padding))
    raw = _sanitize_probs(model(padded))
    return _map_probs_to_10ms(raw, int(audio.size), target_bins)


def _find_low_runs(mask: np.ndarray) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate(mask):
        if value and start is None:
            start = index
        elif not value and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, len(mask)))
    return runs


def _detect_non_speech_spans(
    vad_probs: np.ndarray,
    rms_db: np.ndarray,
    bin_count: int,
    *,
    vad_threshold: float = VAD_THRESHOLD,
    non_speech_min_sec: float = NON_SPEECH_MIN_DURATION_SEC,
    non_speech_min_db: float = NON_SPEECH_MIN_PEAK_DB,
) -> list[tuple[int, int, float]]:
    if bin_count <= 0:
        return []
    vad = vad_probs[:bin_count]
    if rms_db.size >= bin_count:
        rms = rms_db[:bin_count]
    else:
        rms = np.full(bin_count, -80.0, dtype=np.float64)
    min_bins = max(1, int(round(non_speech_min_sec * 100.0)))
    spans: list[tuple[int, int, float]] = []
    low_runs = _find_low_runs(vad < vad_threshold)
    for run_start, run_end in low_runs:
        run_vad = vad[run_start:run_end]
        finite_vad = run_vad[np.isfinite(run_vad)]
        if finite_vad.size == 0:
            continue
        if float(np.percentile(finite_vad, 90)) >= VAD_LOW_PROB:
            continue
        run_rms = rms[run_start:run_end]
        loud = np.isfinite(run_rms) & (run_rms >= non_speech_min_db)
        if not bool(np.any(loud)):
            continue
        loud_positions = np.flatnonzero(loud)
        loud_start = run_start + int(loud_positions[0])
        loud_end = run_start + int(loud_positions[-1]) + 1
        if loud_end - loud_start < min_bins:
            continue
        peak_db = float(np.max(run_rms[loud]))
        spans.append(
            (
                loud_start * BIN_SAMPLES_48K,
                loud_end * BIN_SAMPLES_48K,
                peak_db,
            )
        )
    return spans


def _find_breath_split_bin(
    vad: np.ndarray,
    start_bin: int,
    end_bin: int,
) -> int | None:
    window_start = start_bin + int(round(18.0 * 100.0))
    window_end = min(end_bin, start_bin + int(round(MACRO_CHUNK_MAX_SEC * 100.0)))
    if window_end <= window_start:
        return None
    min_breath_bins = max(1, int(round(BREATH_SPLIT_MIN_MS / 10.0)))
    for run_start, run_end in _find_low_runs(vad < BREATH_MAX_VAD_PROB):
        clipped_start = max(run_start, window_start)
        clipped_end = min(run_end, window_end)
        if clipped_end - clipped_start >= min_breath_bins:
            return (clipped_start + clipped_end) // 2
    return None


def _split_long_region(
    start_bin: int,
    end_bin: int,
    vad: np.ndarray,
    rms_db: np.ndarray,
    *,
    total_samples_16k: int,
) -> list[MacroChunk]:
    max_bins = max(1, int(round(MACRO_CHUNK_MAX_SEC * 100.0)))
    overlap_bins = max(
        1,
        int(round(MACRO_CHUNK_OVERLAP_SEC * 100.0)),
    )
    half_left_overlap = overlap_bins // 2
    half_right_overlap = overlap_bins - half_left_overlap
    chunks: list[MacroChunk] = []
    queue: deque[tuple[int, int, int]] = deque([(start_bin, end_bin, 0)])
    while queue:
        current_start, current_end, left_overlap_samples = queue.popleft()
        if current_end <= current_start:
            continue
        duration_bins = current_end - current_start
        if duration_bins <= max_bins:
            start_16k = min(total_samples_16k, current_start * BIN_SAMPLES_16K)
            end_16k = min(total_samples_16k, current_end * BIN_SAMPLES_16K)
            if end_16k > start_16k:
                chunks.append(
                    MacroChunk(
                        start_sample_16k=start_16k,
                        end_sample_16k=end_16k,
                        overlap_left_samples=left_overlap_samples,
                        overlap_right_samples=0,
                    )
                )
            continue

        breath_bin = _find_breath_split_bin(vad, current_start, current_end)
        if breath_bin is not None:
            queue.append((current_start, breath_bin, left_overlap_samples))
            queue.append((breath_bin, current_end, 0))
            continue

        search_start = current_start + int(round(22.0 * 100.0))
        search_end = min(current_end, current_start + max_bins)
        split_bin = (search_start + search_end) // 2
        if rms_db.size > 0 and search_end > search_start:
            window_start = min(search_start, rms_db.size)
            window_end = min(search_end, rms_db.size)
            if window_end > window_start:
                window = rms_db[window_start:window_end]
                finite = np.where(np.isfinite(window), window, np.inf)
                if bool(np.any(np.isfinite(finite))):
                    split_bin = window_start + int(np.argmin(finite))
        split_bin = max(current_start + 1, min(split_bin, current_end - 1))
        left_end_bin = min(
            current_end,
            split_bin + half_left_overlap,
            current_start + max_bins,
        )
        if left_end_bin <= current_start:
            left_end_bin = min(current_end, current_start + 1)
        right_start_bin = max(
            current_start,
            min(split_bin - half_right_overlap, current_end - 1),
        )
        if right_start_bin <= current_start:
            right_start_bin = min(current_end, current_start + 1)
        overlap_bins_actual = max(0, left_end_bin - right_start_bin)
        overlap_samples = overlap_bins_actual * BIN_SAMPLES_16K
        left_start_16k = min(
            total_samples_16k,
            current_start * BIN_SAMPLES_16K,
        )
        left_end_16k = min(total_samples_16k, left_end_bin * BIN_SAMPLES_16K)
        if left_end_16k > left_start_16k:
            chunks.append(
                MacroChunk(
                    start_sample_16k=left_start_16k,
                    end_sample_16k=left_end_16k,
                    overlap_left_samples=left_overlap_samples,
                    overlap_right_samples=overlap_samples,
                )
            )
        queue.append((right_start_bin, current_end, overlap_samples))
    return chunks


def build_macro_chunks(
    audio_16k: np.ndarray,
    vad_probs_10ms: np.ndarray,
    rms_db_10ms: np.ndarray,
    *,
    noise_floor_db: float,
    vad_threshold: float = VAD_THRESHOLD,
    non_speech_min_sec: float = NON_SPEECH_MIN_DURATION_SEC,
    non_speech_min_db: float = NON_SPEECH_MIN_PEAK_DB,
) -> tuple[list[MacroChunk], list[tuple[int, int, float]]]:
    """Build <=28 s VAD macro-chunks with breath split or safe 0.50 s overlap."""
    del noise_floor_db
    try:
        vad_value = float(vad_threshold)
        non_speech_min_sec_value = float(non_speech_min_sec)
        non_speech_min_db_value = float(non_speech_min_db)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_macro_chunk_params") from exc
    if (
        not math.isfinite(vad_value)
        or not 0.0 <= vad_value <= 1.0
        or not math.isfinite(non_speech_min_sec_value)
        or non_speech_min_sec_value < 0.0
        or not math.isfinite(non_speech_min_db_value)
    ):
        raise ValueError("invalid_macro_chunk_params")
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a one-dimensional array")
    vad = _sanitize_probs(vad_probs_10ms)
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    if rms.ndim != 1:
        raise ValueError("rms_db_10ms must be a one-dimensional array")
    duration_bins = int(audio.size // BIN_SAMPLES_16K)
    bin_count = min(int(vad.size), duration_bins)
    if bin_count <= 0:
        return [], []
    vad = vad[:bin_count]
    total_samples_16k = int(audio.size)

    non_speech_spans = _detect_non_speech_spans(
        vad,
        rms,
        bin_count,
        vad_threshold=vad_value,
        non_speech_min_sec=non_speech_min_sec_value,
        non_speech_min_db=non_speech_min_db_value,
    )

    speech_runs = _find_low_runs(vad >= vad_value)
    if not speech_runs:
        return [], non_speech_spans

    split_gap_bins = int(round(VAD_SPLIT_SILENCE_SEC * 100.0))
    merged: list[list[int]] = []
    for run_start, run_end in speech_runs:
        if not merged:
            merged.append([run_start, run_end])
            continue
        previous = merged[-1]
        if run_start - previous[1] < split_gap_bins:
            previous[1] = max(previous[1], run_end)
        else:
            merged.append([run_start, run_end])

    pad_bins = int(round(VAD_PAD_SEC * 100.0))
    padded_regions: list[tuple[int, int]] = []
    for run_start, run_end in merged:
        padded_start = max(0, run_start - pad_bins)
        padded_end = min(bin_count, run_end + pad_bins)
        if padded_regions and padded_start <= padded_regions[-1][1]:
            previous_start, previous_end = padded_regions[-1]
            padded_regions[-1] = (
                previous_start,
                max(previous_end, padded_end),
            )
        else:
            padded_regions.append((padded_start, padded_end))

    chunks: list[MacroChunk] = []
    for region_start, region_end in padded_regions:
        chunks.extend(
            _split_long_region(
                region_start,
                region_end,
                vad,
                rms,
                total_samples_16k=total_samples_16k,
            )
        )
    return chunks, non_speech_spans


def _dedupe_word_key(text: str) -> str:
    folded = _fold_text(text)
    return "".join(_WORD_RE.findall(folded))


def _word_midpoint_samples(word: object) -> float:
    raw_start = getattr(word, "start_sample", 0)
    raw_end = getattr(word, "end_sample", raw_start)
    try:
        start = float(raw_start)
    except (TypeError, ValueError):
        start = 0.0
    try:
        end = float(raw_end)
    except (TypeError, ValueError):
        end = start
    return (start + max(start, end)) / 2.0


def deduplicate_overlap_words(
    chunk_results: Sequence[tuple[MacroChunk, list[RawAsrWord]]],
) -> list[RawAsrWord]:
    """Remove duplicate words inside chunk overlap zones preserving context."""
    if not chunk_results:
        return []
    if len(chunk_results) == 1:
        return sorted(
            chunk_results[0][1],
            key=lambda word: int(getattr(word, "start_sample", 0)),
        )
    alive = [
        [True for _ in words]
        for _chunk, words in chunk_results
    ]
    scale = SAMPLE_RATE // ASR_SAMPLE_RATE
    max_time_jitter = int(round(0.25 * SAMPLE_RATE))
    for index in range(len(chunk_results) - 1):
        left_chunk, left_words = chunk_results[index]
        right_chunk, right_words = chunk_results[index + 1]
        zone_start = max(
            left_chunk.start_sample_16k,
            right_chunk.start_sample_16k,
        ) * scale
        zone_end = min(
            left_chunk.end_sample_16k,
            right_chunk.end_sample_16k,
        ) * scale
        if zone_end <= zone_start:
            continue
        left_candidates = [
            word_index
            for word_index, word in enumerate(left_words)
            if alive[index][word_index]
            and zone_start <= _word_midpoint_samples(word) <= zone_end
        ]
        right_candidates = [
            word_index
            for word_index, word in enumerate(right_words)
            if alive[index + 1][word_index]
            and zone_start <= _word_midpoint_samples(word) <= zone_end
        ]
        used_right: set[int] = set()
        for left_index in left_candidates:
            left_word = left_words[left_index]
            left_key = _dedupe_word_key(str(getattr(left_word, "text", "")))
            left_mid = _word_midpoint_samples(left_word)
            best_right: int | None = None
            best_delta = float("inf")
            for right_index in right_candidates:
                if right_index in used_right:
                    continue
                right_word = right_words[right_index]
                right_key = _dedupe_word_key(
                    str(getattr(right_word, "text", ""))
                )
                if left_key != right_key:
                    continue
                right_mid = _word_midpoint_samples(right_word)
                delta = abs(left_mid - right_mid)
                intervals_overlap = (
                    min(
                        float(getattr(left_word, "end_sample", left_mid)),
                        float(getattr(right_word, "end_sample", right_mid)),
                    )
                    > max(
                        float(getattr(left_word, "start_sample", left_mid)),
                        float(getattr(right_word, "start_sample", right_mid)),
                    )
                )
                if intervals_overlap or delta <= max_time_jitter:
                    if delta < best_delta:
                        best_delta = delta
                        best_right = right_index
            if best_right is None:
                continue
            used_right.add(best_right)
            right_mid = _word_midpoint_samples(right_words[best_right])
            left_start_48k = left_chunk.start_sample_16k * scale
            left_end_48k = left_chunk.end_sample_16k * scale
            right_start_48k = right_chunk.start_sample_16k * scale
            right_end_48k = right_chunk.end_sample_16k * scale
            left_margin = min(
                left_mid - left_start_48k,
                left_end_48k - left_mid,
            )
            right_margin = min(
                right_mid - right_start_48k,
                right_end_48k - right_mid,
            )
            if right_margin > left_margin:
                alive[index][left_index] = False
            else:
                alive[index + 1][best_right] = False

    kept: list[tuple[int, int, int, RawAsrWord]] = []
    for chunk_index, (_chunk, words) in enumerate(chunk_results):
        for word_index, word in enumerate(words):
            if alive[chunk_index][word_index]:
                kept.append(
                    (
                        int(getattr(word, "start_sample", 0)),
                        chunk_index,
                        word_index,
                        word,
                    )
                )
    kept.sort(key=lambda item: (item[0], item[1], item[2]))
    return [item[3] for item in kept]


def _get_value(obj: object, name: str, default: object = None) -> object:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _sanitize_probability(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        probability = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(probability):
        return None
    return max(0.0, min(1.0, probability))


def _clamp_prob(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if not np.isfinite(result):
        return default
    return max(0.0, min(1.0, result))


def _impossible_rate(token_count: int, duration_sec: float) -> bool:
    if token_count < MIN_TOKENS_FOR_WPS_CHECK:
        return False
    return token_count / max(float(duration_sec), 0.1) > MAX_PLAUSIBLE_WPS


def _mean_vad_prob(
    vad_probs_10ms: np.ndarray,
    start_sec: float,
    end_sec: float,
) -> float:
    if vad_probs_10ms.size == 0:
        return 0.0
    start_bin = max(0, int(np.floor(start_sec / _BIN_SECONDS)))
    end_bin = min(
        int(vad_probs_10ms.size),
        max(start_bin + 1, int(np.ceil(max(end_sec, start_sec) / _BIN_SECONDS))),
    )
    if start_bin >= end_bin:
        return 0.0
    return _clamp_prob(float(np.mean(vad_probs_10ms[start_bin:end_bin])))


def _segment_words(segment: object) -> list[object]:
    words = _get_value(segment, "words", None)
    if words is None or isinstance(words, (str, bytes)):
        return []
    if not isinstance(words, Iterable):
        return []
    return list(words)


def _segment_word_count(segment: object, words: list[object]) -> int:
    if words:
        return len(words)
    text = str(_get_value(segment, "text", "") or "")
    return len(_WORD_RE.findall(text))


def _supported_transcribe_kwargs(
    method: object,
    candidates: dict[str, object],
) -> dict[str, object]:
    if not callable(method):
        return dict(candidates)
    try:
        signature = inspect.signature(method)
    except (TypeError, ValueError):
        return dict(candidates)
    parameters = signature.parameters
    accepts_var_keyword = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )
    if accepts_var_keyword:
        return dict(candidates)
    return {
        key: value
        for key, value in candidates.items()
        if key in parameters
    }


def _transcription_model(
    model_size: str,
    *,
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
    return get_cached_model(
        model_size,
        device=device,
        compute_type=compute_type,
    )


def _has_named_parameter(method: object, name: str) -> bool:
    if not callable(method):
        return False
    try:
        return name in inspect.signature(method).parameters
    except (TypeError, ValueError):
        return False


def _chunks_non_overlapping(chunks: Sequence[MacroChunk]) -> bool:
    for chunk in chunks:
        if chunk.overlap_left_samples > 0 or chunk.overlap_right_samples > 0:
            return False
    return all(
        right.start_sample_16k >= left.end_sample_16k
        for left, right in zip(chunks, chunks[1:], strict=False)
    )


def _consume_transcription(
    segments: Iterable[object],
    info: object | None,
    *,
    chunk_offset_sec: float,
    vad_probs_10ms: np.ndarray,
    total_samples: int,
) -> tuple[list[RawAsrWord], str | None, float | None]:
    detected_language: str | None = None
    language_probability: float | None = None
    if info is not None:
        info_language = _get_value(info, "language", None)
        if info_language:
            detected_language = str(info_language)
        probability = _get_value(info, "language_probability", None)
        if probability is not None:
            language_probability = _clamp_prob(probability)
    words: list[RawAsrWord] = []
    for segment in segments:
        raw_compression = _get_value(segment, "compression_ratio", 0.0)
        compression = _finite_float(raw_compression or 0.0)
        if compression is None or compression > MAX_COMPRESSION_RATIO:
            continue
        raw_words = _segment_words(segment)
        raw_start = _finite_float(_get_value(segment, "start", None))
        raw_end = _finite_float(_get_value(segment, "end", None))
        if (
            raw_start is None
            or raw_end is None
            or (raw_words and raw_end <= raw_start)
        ):
            word_starts: list[float] = []
            word_ends: list[float] = []
            for word in raw_words:
                word_start_value = _finite_float(
                    _get_value(word, "start", 0.0) or 0.0
                )
                word_end_value = _finite_float(
                    _get_value(word, "end", 0.0)
                    or _get_value(word, "start", 0.0)
                    or 0.0
                )
                if word_start_value is not None:
                    word_starts.append(word_start_value)
                    word_ends.append(
                        word_end_value
                        if word_end_value is not None
                        else word_start_value
                    )
                elif word_end_value is not None:
                    word_ends.append(word_end_value)
            seg_start = min(word_starts) if word_starts else 0.0
            seg_end = max(word_ends) if word_ends else seg_start
        else:
            seg_start = raw_start
            seg_end = raw_end
        duration = max(seg_end - seg_start, 0.0)
        token_count = _segment_word_count(segment, raw_words)
        if _impossible_rate(token_count, duration):
            continue
        no_speech = _clamp_prob(
            _get_value(segment, "no_speech_prob", 0.0),
        )
        for raw_word in raw_words:
            text = str(_get_value(raw_word, "word", "") or "").strip()
            if not text:
                continue
            raw_word_start = _get_value(raw_word, "start", seg_start)
            if not raw_word_start:
                word_start = seg_start
            else:
                parsed_start = _finite_float(raw_word_start)
                word_start = (
                    parsed_start if parsed_start is not None else seg_start
                )
            raw_word_end = _get_value(raw_word, "end", word_start)
            if not raw_word_end:
                word_end = word_start
            else:
                parsed_end = _finite_float(raw_word_end)
                word_end = (
                    parsed_end if parsed_end is not None else word_start
                )
            word_end = max(word_end, word_start)
            global_start = max(0.0, chunk_offset_sec + word_start)
            global_end = max(global_start, chunk_offset_sec + word_end)
            start_sample = int(round(global_start * SAMPLE_RATE))
            end_sample = int(round(global_end * SAMPLE_RATE))
            start_sample = max(
                0,
                min(start_sample, max(0, total_samples - 1)),
            )
            end_sample = max(
                start_sample + 1,
                min(end_sample, total_samples),
            )
            words.append(
                RawAsrWord(
                    text=text,
                    start_sample=start_sample,
                    end_sample=end_sample,
                    probability=_sanitize_probability(
                        _get_value(raw_word, "probability", None)
                    ),
                    no_speech_prob=no_speech,
                    vad_prob=_mean_vad_prob(
                        vad_probs_10ms,
                        global_start,
                        global_end,
                    ),
                )
            )
    return words, detected_language, language_probability


def _transcribe_clip_timestamps(
    transcriber: Any,
    audio_16k: np.ndarray,
    chunks: Sequence[MacroChunk],
    vad_probs_10ms: np.ndarray,
    *,
    language: str,
    hotwords: str | None,
    initial_prompt: str,
    batch_size: int,
    total_samples: int,
) -> tuple[list[tuple[MacroChunk, list[RawAsrWord]]], str | None, float | None]:
    clip_timestamps = [
        {
            "start": chunk.start_sample_16k / ASR_SAMPLE_RATE,
            "end": chunk.end_sample_16k / ASR_SAMPLE_RATE,
        }
        for chunk in chunks
    ]
    candidates: dict[str, object] = {
        "language": language or None,
        "word_timestamps": True,
        "condition_on_previous_text": False,
        "hotwords": hotwords,
        "batch_size": batch_size,
        "clip_timestamps": clip_timestamps,
        "vad_filter": False,
    }
    if initial_prompt:
        candidates["initial_prompt"] = initial_prompt
    kwargs = _supported_transcribe_kwargs(transcriber.transcribe, candidates)
    segments, info = transcriber.transcribe(audio_16k, **kwargs)
    words, chunk_language, chunk_probability = _consume_transcription(
        segments,
        info,
        chunk_offset_sec=0.0,
        vad_probs_10ms=vad_probs_10ms,
        total_samples=total_samples,
    )
    chunk_results = [
        (
            MacroChunk(
                start_sample_16k=0,
                end_sample_16k=int(audio_16k.size),
            ),
            words,
        )
    ]
    return chunk_results, chunk_language, chunk_probability


def _transcribe_macro_chunks(
    transcriber: Any,
    audio_16k: np.ndarray,
    chunks: Sequence[MacroChunk],
    vad_probs_10ms: np.ndarray,
    *,
    language: str,
    hotwords: str | None,
    initial_prompt: str,
    batch_size: int,
    use_pipeline: bool,
    total_samples: int,
) -> tuple[list[tuple[MacroChunk, list[RawAsrWord]]], str | None, float | None]:
    chunk_results: list[tuple[MacroChunk, list[RawAsrWord]]] = []
    detected_language: str | None = None
    language_probability: float | None = None
    for chunk_index, chunk in enumerate(chunks):
        start_16k = max(0, min(int(chunk.start_sample_16k), audio_16k.size))
        end_16k = max(
            start_16k,
            min(int(chunk.end_sample_16k), audio_16k.size),
        )
        if end_16k <= start_16k:
            continue
        chunk_audio = np.asarray(
            audio_16k[start_16k:end_16k],
            dtype=np.float32,
        )
        chunk_offset_sec = start_16k / ASR_SAMPLE_RATE
        candidates = {
            "language": language or None,
            "word_timestamps": True,
            "condition_on_previous_text": False,
            "hotwords": hotwords,
            "vad_filter": False,
        }
        if initial_prompt and chunk_index == 0:
            candidates["initial_prompt"] = initial_prompt
        if use_pipeline:
            candidates["batch_size"] = batch_size
        kwargs = _supported_transcribe_kwargs(transcriber.transcribe, candidates)
        segments, info = transcriber.transcribe(chunk_audio, **kwargs)
        chunk_words, chunk_language, chunk_probability = _consume_transcription(
            segments,
            info,
            chunk_offset_sec=chunk_offset_sec,
            vad_probs_10ms=vad_probs_10ms,
            total_samples=total_samples,
        )
        if chunk_language:
            detected_language = chunk_language
        if chunk_probability is not None:
            language_probability = chunk_probability
        chunk_results.append((chunk, chunk_words))
    return chunk_results, detected_language, language_probability


def _run_transcriber(
    audio_16k: np.ndarray,
    chunks: Sequence[MacroChunk],
    vad_probs_10ms: np.ndarray,
    *,
    language: str,
    model_size: str,
    hotwords: str | None,
    initial_prompt: str,
    model_factory: Callable[..., Any] | None,
    device: str,
    compute_type: str,
) -> tuple[list[RawAsrWord], str, float]:
    model = _transcription_model(
        model_size,
        device=device,
        compute_type=compute_type,
        model_factory=model_factory,
    )
    use_pipeline = model_factory is None and BatchedInferencePipeline is not None
    transcriber: Any = model
    if use_pipeline and BatchedInferencePipeline is not None:
        transcriber = BatchedInferencePipeline(model)
    batch_size = (
        DEFAULT_CUDA_BATCH_SIZE if device == "cuda" else DEFAULT_CPU_BATCH_SIZE
    )
    total_samples = int(
        round(audio_16k.size * SAMPLE_RATE / ASR_SAMPLE_RATE)
    )
    detected_language = language or ""
    language_probability = 0.0
    if (
        use_pipeline
        and _has_named_parameter(transcriber.transcribe, "clip_timestamps")
        and _chunks_non_overlapping(chunks)
    ):
        chunk_results, chunk_language, chunk_probability = (
            _transcribe_clip_timestamps(
                transcriber,
                audio_16k,
                chunks,
                vad_probs_10ms,
                language=language,
                hotwords=hotwords,
                initial_prompt=initial_prompt,
                batch_size=batch_size,
                total_samples=total_samples,
            )
        )
    else:
        chunk_results, chunk_language, chunk_probability = (
            _transcribe_macro_chunks(
                transcriber,
                audio_16k,
                chunks,
                vad_probs_10ms,
                language=language,
                hotwords=hotwords,
                initial_prompt=initial_prompt,
                batch_size=batch_size,
                use_pipeline=use_pipeline,
                total_samples=total_samples,
            )
        )
    if chunk_language:
        detected_language = chunk_language
    if chunk_probability is not None:
        language_probability = chunk_probability
    words = deduplicate_overlap_words(chunk_results)
    return words, detected_language, language_probability


def _shared_decup_word_payload(
    word: RawAsrWord,
) -> dict[str, object]:
    return {
        "text": word.text,
        "start_sample": int(word.start_sample),
        "end_sample": int(word.end_sample),
        "probability": word.probability,
        "no_speech_prob": float(word.no_speech_prob),
        "vad_prob": float(word.vad_prob),
    }


def _shared_decup_segments(
    words: Sequence[RawAsrWord],
    non_speech_spans: Sequence[tuple[int, int, float]],
) -> list[dict[str, object]]:
    segments: list[dict[str, object]] = []
    ordered = sorted(words, key=lambda word: int(word.start_sample))
    if ordered:
        groups: list[list[RawAsrWord]] = [[ordered[0]]]
        max_gap = int(round(0.75 * SAMPLE_RATE))
        for word in ordered[1:]:
            if (
                int(word.start_sample)
                - int(groups[-1][-1].end_sample)
                > max_gap
            ):
                groups.append([word])
            else:
                groups[-1].append(word)
        for index, group in enumerate(groups):
            start_sample = int(group[0].start_sample)
            end_sample = max(
                int(group[-1].end_sample),
                start_sample + 1,
            )
            segment_text = " ".join(word.text for word in group)
            segments.append(
                {
                    "clip_id": index,
                    "kind": "speech",
                    "start_sample": start_sample,
                    "end_sample": end_sample,
                    "text": segment_text,
                    "flags": (
                        ["INTERNAL_STUTTER"]
                        if internal_stutter_present(segment_text)
                        else []
                    ),
                    "peak_db": -20.0,
                    "retake_group": None,
                    "no_speech_prob": float(group[0].no_speech_prob),
                    "vad_speech_prob": float(group[0].vad_prob),
                    "protected_left": False,
                    "protected_right": False,
                    "trimmed_left": False,
                    "trimmed_right": False,
                }
            )
    offset = len(segments)
    for index, (start_sample, end_sample, peak_db) in enumerate(
        non_speech_spans
    ):
        segments.append(
            {
                "clip_id": offset + index,
                "kind": "non_speech_audio",
                "start_sample": int(start_sample),
                "end_sample": int(max(end_sample, start_sample + 1)),
                "text": "",
                "flags": ["NON_SPEECH_AUDIO"],
                "peak_db": float(peak_db),
                "retake_group": None,
                "no_speech_prob": 0.0,
                "vad_speech_prob": 0.0,
                "protected_left": False,
                "protected_right": False,
                "trimmed_left": False,
                "trimmed_right": False,
            }
        )
    return segments


def _shared_decup_cache_payload(
    result: AsrTranscriptionResult,
) -> dict[str, object]:
    return {
        "engine": "vf_decup",
        "language": result.language,
        "language_probability": float(result.language_probability),
        "duration_sec": float(result.duration_sec),
        "model_size": result.model_size,
        "device": result.device_used,
        "device_used": result.device_used,
        "device_requested": result.device_requested,
        "cuda_fallback_reason": result.cuda_fallback_reason,
        "compute_type": result.compute_type,
        "chunk_count": int(result.chunk_count),
        "batch_count": int(result.chunk_count),
        "flag_hygiene_version": ASR_FLAG_HYGIENE_VERSION,
        "vad_probs_10ms": [
            round(float(value), 6)
            for value in np.asarray(
                result.vad_probs_10ms,
                dtype=np.float64,
            ).ravel().tolist()
        ],
        "words": [
            _shared_decup_word_payload(word) for word in result.words
        ],
        "segments": _shared_decup_segments(
            result.words,
            result.non_speech_spans,
        ),
    }


def _restore_shared_decup_result(
    payload: Mapping[str, object],
    *,
    model_size: str,
    language: str = "pt",
    audio_duration_sec: float,
) -> AsrTranscriptionResult | None:
    payload = sanitize_internal_stutter_flags(payload)
    raw_words = payload.get("words")
    if not isinstance(raw_words, list):
        return None
    total_samples = max(
        0,
        int(round(audio_duration_sec * SAMPLE_RATE)),
    )
    words: list[RawAsrWord] = []
    for item in raw_words:
        if not isinstance(item, Mapping):
            continue
        text = str(item.get("text") or item.get("word") or "").strip()
        if not text:
            continue
        try:
            start = max(0, int(item.get("start_sample", 0)))
            end = max(start + 1, int(item.get("end_sample", start)))
        except (TypeError, ValueError):
            continue
        if total_samples > 0:
            start = min(start, max(0, total_samples - 1))
            end = min(max(end, start + 1), total_samples)
        words.append(
            RawAsrWord(
                text=text,
                start_sample=start,
                end_sample=end,
                probability=_sanitize_probability(
                    item.get("probability")
                ),
                no_speech_prob=_clamp_prob(
                    item.get("no_speech_prob", 0.0)
                ),
                vad_prob=_clamp_prob(item.get("vad_prob", 1.0), 1.0),
            )
        )
    raw_vad = payload.get("vad_probs_10ms")
    if isinstance(raw_vad, list):
        vad_probs = np.asarray(raw_vad, dtype=np.float64)
        if vad_probs.ndim != 1:
            vad_probs = np.asarray([], dtype=np.float64)
    else:
        expected_bins = max(
            0,
            int(int(audio_duration_sec * ASR_SAMPLE_RATE) // BIN_SAMPLES_16K),
        )
        vad_probs = np.zeros(expected_bins, dtype=np.float64)
    raw_segments = payload.get("segments")
    non_speech_spans: list[tuple[int, int, float]] = []
    if isinstance(raw_segments, list):
        for item in raw_segments:
            if not isinstance(item, Mapping):
                continue
            if str(item.get("kind") or "") != "non_speech_audio":
                continue
            try:
                start = max(0, int(item.get("start_sample", 0)))
                end = max(start + 1, int(item.get("end_sample", start)))
                peak = float(item.get("peak_db", -20.0) or -20.0)
            except (TypeError, ValueError):
                continue
            non_speech_spans.append((start, end, peak))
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
    device_used = str(payload.get("device_used") or "cpu")
    device_requested = str(
        payload.get("device_requested") or device_used
    )
    fallback_reason = payload.get("cuda_fallback_reason")
    return AsrTranscriptionResult(
        words=words,
        vad_probs_10ms=vad_probs,
        non_speech_spans=non_speech_spans,
        language=str(payload.get("language") or language or ""),
        language_probability=language_probability,
        duration_sec=duration_sec,
        model_size=str(payload.get("model_size") or model_size),
        device_used=device_used,
        device_requested=device_requested,
        compute_type=str(payload.get("compute_type") or "int8"),
        cuda_fallback_reason=(
            str(fallback_reason) if fallback_reason else None
        ),
        chunk_count=int(
            payload.get("chunk_count")
            or payload.get("batch_count")
            or 0
        ),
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


def transcribe_audio_batched(
    audio_16k: np.ndarray,
    rms_db_10ms: np.ndarray,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    glossary: Sequence[str] = (),
    topic: str = "",
    initial_prompt: str = "",
    vad_probs_fn: Callable[[np.ndarray], object] | None = None,
    model_factory: Callable[..., Any] | None = None,
    vad_threshold: float = VAD_THRESHOLD,
    non_speech_min_sec: float = NON_SPEECH_MIN_DURATION_SEC,
    non_speech_min_db: float = NON_SPEECH_MIN_PEAK_DB,
    video_path: str | Path | None = None,
) -> AsrTranscriptionResult:
    """Transcribe VAD macro-chunks with Whisper batched on GPU when possible."""
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a one-dimensional array")
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    duration_sec = audio.size / ASR_SAMPLE_RATE
    hotwords = build_hotwords(glossary, topic)
    prompt_signature = _shared_asr_prompt_signature(
        initial_prompt=initial_prompt,
        hotwords=hotwords,
        topic=topic,
        glossary=glossary,
    )
    if video_path is not None:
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
            restored = _restore_shared_decup_result(
                cached_payload,
                model_size=model_size,
                language=language,
                audio_duration_sec=duration_sec,
            )
            if restored is not None:
                return restored
    vad_probs = compute_vad_probs_10ms(audio, vad_probs_fn=vad_probs_fn)
    noise_floor_db = estimate_noise_floor_db(rms)
    chunks, non_speech_spans = build_macro_chunks(
        audio,
        vad_probs,
        rms,
        noise_floor_db=noise_floor_db,
        vad_threshold=vad_threshold,
        non_speech_min_sec=non_speech_min_sec,
        non_speech_min_db=non_speech_min_db,
    )
    requested_device = "cuda" if detect_cuda_available() else "cpu"
    requested_compute = "float16" if requested_device == "cuda" else "int8"

    if not chunks:
        return AsrTranscriptionResult(
            words=[],
            vad_probs_10ms=vad_probs,
            non_speech_spans=non_speech_spans,
            language=language,
            language_probability=0.0,
            duration_sec=duration_sec,
            model_size=model_size,
            device_used=requested_device,
            device_requested=requested_device,
            compute_type=requested_compute,
            cuda_fallback_reason=None,
            chunk_count=0,
        )

    def attempt(
        device: str,
        compute_type: str,
    ) -> tuple[list[RawAsrWord], str, float]:
        return _run_transcriber(
            audio,
            chunks,
            vad_probs,
            language=language,
            model_size=model_size,
            hotwords=hotwords,
            initial_prompt=initial_prompt,
            model_factory=model_factory,
            device=device,
            compute_type=compute_type,
        )

    fallback_reason: str | None = None
    device_used = requested_device
    compute_used = requested_compute
    try:
        words, detected_language, language_probability = attempt(
            requested_device,
            requested_compute,
        )
    except Exception as exc:
        if requested_device != "cuda":
            raise
        fallback_reason = f"{type(exc).__name__}: {exc}"
        device_used = "cpu"
        compute_used = "int8"
        unload_asr_models()
        words, detected_language, language_probability = attempt(
            "cpu",
            "int8",
        )

    result = AsrTranscriptionResult(
        words=words,
        vad_probs_10ms=vad_probs,
        non_speech_spans=non_speech_spans,
        language=detected_language,
        language_probability=language_probability,
        duration_sec=duration_sec,
        model_size=model_size,
        device_used=device_used,
        device_requested=requested_device,
        compute_type=compute_used,
        cuda_fallback_reason=fallback_reason,
        chunk_count=len(chunks),
    )
    if video_path is not None:
        save_shared_asr_cache(
            Path(str(video_path)),
            model_size,
            language or "",
            _shared_decup_cache_payload(result),
            glossary=glossary,
            prompt_signature=prompt_signature,
        )
    return result


def sample_audio_for_glossary(
    clips: Sequence[AtomicClip],
    audio_16k: np.ndarray,
    *,
    language: str | None = "pt",
    model_size: str = "large-v3",
    max_slice_sec: float = 30.0,
    model_factory: Callable[..., Any] | None = None,
    asr_backend: AsrBackend = "faster_whisper",
) -> dict[str, object]:
    """Sample real speech windows at five anchors without persisting ASR."""
    del asr_backend
    try:
        slice_limit = float(max_slice_sec)
    except (TypeError, ValueError) as exc:
        raise ValueError("max_slice_sec must be finite and positive") from exc
    if not math.isfinite(slice_limit) or slice_limit <= 0.0:
        raise ValueError("max_slice_sec must be finite and positive")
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
    max_slice_samples = int(round(slice_limit * ASR_SAMPLE_RATE))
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
    requested_device = "cuda" if detect_cuda_available() else "cpu"
    compute_type = "float16" if requested_device == "cuda" else "int8"

    def attempt(device: str, selected_compute: str) -> str:
        model = _transcription_model(
            model_size,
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
            str(_get_value(segment, "text", "") or "").strip()
            for segment in segments
            if str(_get_value(segment, "text", "") or "").strip()
        )

    fallback_reason: str | None = None
    try:
        sample_text = attempt(requested_device, compute_type)
    except Exception as exc:
        if requested_device != "cuda":
            raise
        fallback_reason = f"{type(exc).__name__}: {exc}"
        unload_asr_models()
        sample_text = attempt("cpu", "int8")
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


sample_clips_for_glossary = sample_audio_for_glossary


def _fold_text(text: str) -> str:
    return fold_text_for_ctc(str(text))


def _normalize_tokens(text: str) -> list[str]:
    return _WORD_RE.findall(_fold_text(text))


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
_COMMON_VERBS_FOLDED = (
    frozenset(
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
    )
    | _GLOSSARY_NOISE_FOLDED
)
_GLOSSARY_COMMON_FOLDED = (
    frozenset(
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
    )
    | _GLOSSARY_NOISE_FOLDED
)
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
_TRAILING_CONNECTOR_FOLDED = frozenset({"e", "ou", "de", "da", "do"})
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
    if not text.isupper() or not any(character.isalpha() for character in text):
        return False
    key = "".join(_normalize_tokens(text))
    return key not in _TECH_GLOSSARY_ACRONYMS


def _prepare_glossary_clips(
    clips: Sequence[AtomicClip],
) -> tuple[list[tuple[str, list[re.Match[str]]]], set[str]]:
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
        tokens = list(_WORD_RE.finditer(text))
        prepared.append((text, tokens))
        for match in tokens:
            if match.group()[:1].islower():
                lowercase_seen.update(_normalize_tokens(match.group()))
    return prepared, lowercase_seen


def _register_glossary_entry(
    bucket: dict[str, dict[str, Any]],
    key: str,
    surface: str,
    sequence: list[int],
) -> None:
    entry = bucket.get(key)
    if entry is None:
        bucket[key] = {
            "surface": surface,
            "count": 1,
            "first": sequence[0],
        }
        sequence[0] += 1
    else:
        entry["count"] += 1


def _trimmed_glossary_run(
    run_matches: list[re.Match[str]],
    clip_text: str,
    lowercase_seen: set[str],
) -> list[re.Match[str]]:
    trimmed = list(run_matches)
    while len(trimmed) > 1:
        first = trimmed[0]
        first_key_parts = _normalize_tokens(first.group())
        first_key = first_key_parts[0] if first_key_parts else ""
        if not (
            _is_sentence_initial(clip_text, first.start())
            and (first_key in lowercase_seen or first_key in _STOPWORDS)
        ):
            break
        trimmed.pop(0)
    while len(trimmed) > 1:
        last_parts = _normalize_tokens(trimmed[-1].group())
        if not last_parts or last_parts[0] not in _TRAILING_CONNECTOR_FOLDED:
            break
        trimmed.pop()
    return trimmed


def _register_glossary_run(
    run_matches: list[re.Match[str]],
    clip_text: str,
    lowercase_seen: set[str],
    existing_keys: set[str],
    proper: dict[str, dict[str, Any]],
    sequence: list[int],
) -> None:
    trimmed = _trimmed_glossary_run(run_matches, clip_text, lowercase_seen)
    if not trimmed:
        return
    if len(trimmed) == 1:
        only_parts = _normalize_tokens(trimmed[0].group())
        if only_parts and only_parts[0] in _TRAILING_CONNECTOR_FOLDED:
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
        _register_glossary_entry(proper, key, surface, sequence)


def _extract_proper_glossary_candidates(
    prepared: list[tuple[str, list[re.Match[str]]]],
    lowercase_seen: set[str],
    existing_keys: set[str],
    proper: dict[str, dict[str, Any]],
    sequence: list[int],
) -> None:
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
                and any(character.isalpha() for character in surface_token)
                and not is_connector
            )
            if capitalized:
                run.append(match)
            else:
                _register_glossary_run(
                    run,
                    text,
                    lowercase_seen,
                    existing_keys,
                    proper,
                    sequence,
                )
                run = []
        _register_glossary_run(
            run,
            text,
            lowercase_seen,
            existing_keys,
            proper,
            sequence,
        )


def _extract_content_glossary_candidates(
    prepared: list[tuple[str, list[re.Match[str]]]],
    existing_keys: set[str],
    content: dict[str, dict[str, Any]],
    sequence: list[int],
) -> None:
    for text, tokens in prepared:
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
                or token in {"entao", "agora", "depois", "quando", "porque", "mais"}
                or token.isdigit()
            ):
                continue
            _register_glossary_entry(content, token, surface, sequence)


def _rank_glossary_candidates(
    proper: dict[str, dict[str, Any]],
    content: dict[str, dict[str, Any]],
    existing_keys: set[str],
    max_candidates: int,
) -> list[str]:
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
        if not has_digit and not is_acronym and (len(key) < 4 or count < 3):
            continue
        seen_keys.add(key)
        candidates.append(surface)
    return candidates[:max_candidates]


def extract_post_transcript_glossary_candidates(
    clips: Sequence[AtomicClip],
    existing_glossary: Sequence[str] = (),
    *,
    max_candidates: int = 20,
) -> list[str]:
    """Suggest glossary terms the transcript itself surfaced."""
    if max_candidates <= 0:
        return []
    existing_keys = {
        " ".join(_normalize_tokens(term))
        for term in existing_glossary
        if " ".join(_normalize_tokens(term))
    }
    prepared, lowercase_seen = _prepare_glossary_clips(clips)
    proper: dict[str, dict[str, Any]] = {}
    content: dict[str, dict[str, Any]] = {}
    sequence = [0]
    _extract_proper_glossary_candidates(
        prepared,
        lowercase_seen,
        existing_keys,
        proper,
        sequence,
    )
    _extract_content_glossary_candidates(
        prepared,
        existing_keys,
        content,
        sequence,
    )
    return _rank_glossary_candidates(
        proper,
        content,
        existing_keys,
        max_candidates,
    )


suggest_post_glossary_candidates = extract_post_transcript_glossary_candidates
