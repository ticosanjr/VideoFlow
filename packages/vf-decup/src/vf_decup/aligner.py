"""Global MMS-300M phonetic alignment for vf_decup v6.0."""

from __future__ import annotations

import gc
import hashlib
import importlib.util
import inspect
import json
import math
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from vf_core.ctc_utils import (
    fold_text_for_ctc,
    release_cuda_cache,
    viterbi_align_tokens,
)
from vf_core.workspace import write_text_atomic

from .models import ANALYSIS_SAMPLE_RATE, SAMPLE_RATE, WordNode
from .phonetics import normalize_word_for_mms

ALIGNER_BACKEND = "mms_fa"
ALIGNER_CACHE_VERSION = "6.0"
ALIGN_WINDOW_MAX_SEC = 60.0
MIN_ALIGN_CONFIDENCE = 0.25
ALIGN_PAD_SEC = 0.25
ALIGNER_SAMPLE_RATE = ANALYSIS_SAMPLE_RATE
MAX_ALIGN_DRIFT_SEC = 1.5
ANCHOR_DRIFT_MAX_SEC = MAX_ALIGN_DRIFT_SEC


@dataclass
class _Bundle:
    model: Any
    tokenizer: Any = None
    aligner: Any = None
    labels: Any = None


_BUNDLE_CACHE: dict[str, _Bundle] = {}
_BUNDLE_CACHE_LOCK = threading.Lock()


def aligner_status() -> dict[str, object]:
    """Return optional MMS_FA availability without loading weights."""
    torch_ok = importlib.util.find_spec("torch") is not None
    torchaudio_ok = importlib.util.find_spec("torchaudio") is not None
    cuda = False
    mms_fa = False
    if torch_ok:
        try:
            import torch

            cuda = bool(torch.cuda.is_available())
        except Exception:
            torch_ok = False
            cuda = False
    if torch_ok and torchaudio_ok:
        try:
            import torchaudio

            pipelines = getattr(torchaudio, "pipelines", None)
            mms_fa = hasattr(pipelines, "MMS_FA")
        except Exception:
            torchaudio_ok = False
            mms_fa = False
    ok = torch_ok and torchaudio_ok and mms_fa
    result: dict[str, object] = {
        "ok": ok,
        "torch": torch_ok,
        "torchaudio": torchaudio_ok,
        "mms_fa": mms_fa,
        "cuda": cuda,
        "backend": ALIGNER_BACKEND,
        "cache_version": ALIGNER_CACHE_VERSION,
    }
    if not ok:
        result["reason"] = "optional_extra_align_not_installed"
    return result


def _empty_cuda_cache() -> None:
    release_cuda_cache()


def unload_aligner_models() -> None:
    """Drop cached aligner bundles and release CUDA memory when available."""
    with _BUNDLE_CACHE_LOCK:
        _BUNDLE_CACHE.clear()
    gc.collect()
    _empty_cuda_cache()


def _is_cuda_oom(error: str | None) -> bool:
    if not error:
        return False
    text = error.lower()
    return (
        "out of memory" in text
        or "oom" in text
        or ("cuda" in text and ("memory" in text or "alloc" in text))
    )


def normalize_token_for_mms(text: str, language: str = "pt") -> str:
    """Compatibility helper: phonetics normalization without word spaces."""
    return normalize_word_for_mms(text, language).replace(" ", "")


def _fold_ascii(text: str) -> str:
    return fold_text_for_ctc(str(text))


def _resolve_device(device: str) -> str:
    if device != "auto":
        return device
    if importlib.util.find_spec("torch") is None:
        return "cpu"
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def _model_device(model: Any) -> str | None:
    device = getattr(model, "device", None)
    if device is not None:
        return str(device)
    parameters = getattr(model, "parameters", None)
    if not callable(parameters):
        return None
    try:
        first = next(iter(parameters()), None)
    except Exception:
        return None
    device = getattr(first, "device", None)
    return str(device) if device is not None else None


def _call_loader(loader: Callable[..., Any], device: str) -> Any:
    try:
        signature = inspect.signature(loader)
    except (TypeError, ValueError):
        return loader(device)
    parameters = signature.parameters
    has_var_positional = any(
        parameter.kind is inspect.Parameter.VAR_POSITIONAL
        for parameter in parameters.values()
    )
    positional = [
        parameter
        for parameter in parameters.values()
        if parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    has_var_keyword = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )
    if has_var_positional or positional:
        return loader(device)
    if "device" in parameters or has_var_keyword:
        return loader(device=device)
    return loader()


def _extract_bundle(raw_bundle: Any) -> _Bundle:
    if isinstance(raw_bundle, _Bundle):
        return raw_bundle
    model = None
    tokenizer = None
    aligner = None
    labels = None
    if isinstance(raw_bundle, dict):
        model = raw_bundle.get("model")
        tokenizer = raw_bundle.get("tokenizer")
        aligner = raw_bundle.get("aligner")
        labels = raw_bundle.get("labels")
    else:
        get_model = getattr(raw_bundle, "get_model", None)
        if callable(get_model):
            model = get_model()
        if model is None:
            if isinstance(raw_bundle, (tuple, list)):
                model = raw_bundle[0] if raw_bundle else None
            elif callable(raw_bundle):
                model = raw_bundle
            else:
                model = getattr(raw_bundle, "model", None)
        get_tokenizer = getattr(raw_bundle, "get_tokenizer", None)
        if callable(get_tokenizer):
            tokenizer = get_tokenizer()
        if tokenizer is None and isinstance(raw_bundle, (tuple, list)):
            if len(raw_bundle) > 1:
                tokenizer = raw_bundle[1]
        if tokenizer is None:
            tokenizer = getattr(raw_bundle, "tokenizer", None)
        get_aligner = getattr(raw_bundle, "get_aligner", None)
        if callable(get_aligner):
            aligner = get_aligner()
        if aligner is None and isinstance(raw_bundle, (tuple, list)):
            if len(raw_bundle) > 2:
                aligner = raw_bundle[2]
        if aligner is None:
            aligner = getattr(raw_bundle, "aligner", None)
        get_labels = getattr(raw_bundle, "get_labels", None)
        if callable(get_labels):
            labels = get_labels()
        if labels is None:
            labels = getattr(raw_bundle, "labels", None)
    if model is None:
        raise RuntimeError("aligner bundle has no model")
    if tokenizer is None:
        tokenizer = getattr(model, "tokenizer", None)
    return _Bundle(
        model=model,
        tokenizer=tokenizer,
        aligner=aligner,
        labels=labels,
    )


def _load_bundle(
    bundle_loader: Callable[..., Any] | None,
    device: str,
) -> _Bundle:
    if bundle_loader is not None:
        return _extract_bundle(_call_loader(bundle_loader, device))
    target = _resolve_device(device)
    with _BUNDLE_CACHE_LOCK:
        cached = _BUNDLE_CACHE.get(target)
    if cached is not None:
        return cached
    status = aligner_status()
    if not status.get("ok"):
        raise RuntimeError(
            str(status.get("reason", "optional_extra_align_not_installed"))
        )
    from torchaudio.pipelines import MMS_FA as mms_bundle  # type: ignore[import-not-found]

    model = mms_bundle.get_model()
    move = getattr(model, "to", None)
    if callable(move):
        try:
            model = move(target)
            eval_fn = getattr(model, "eval", None)
            if callable(eval_fn):
                eval_fn()
        except (AttributeError, RuntimeError):
            pass
    tokenizer = mms_bundle.get_tokenizer()
    aligner = mms_bundle.get_aligner()
    get_labels = getattr(mms_bundle, "get_labels", None)
    labels = get_labels() if callable(get_labels) else getattr(mms_bundle, "labels", None)
    bundle = _Bundle(
        model=model,
        tokenizer=tokenizer,
        aligner=aligner,
        labels=labels,
    )
    with _BUNDLE_CACHE_LOCK:
        _BUNDLE_CACHE[target] = bundle
    return bundle


def _extract_array(output: object) -> np.ndarray:
    if isinstance(output, tuple):
        output = output[0] if output else None
    if hasattr(output, "detach"):
        output = output.detach().cpu().float().numpy()  # type: ignore[union-attr]
    if hasattr(output, "logits"):
        output = output.logits  # type: ignore[union-attr]
    elif hasattr(output, "emissions"):
        output = output.emissions  # type: ignore[union-attr]
    array = np.asarray(output, dtype=np.float64)
    if array.ndim == 3:
        array = array[0]
    if array.ndim != 2 or array.shape[0] == 0 or array.shape[1] == 0:
        raise ValueError("invalid aligner emissions")
    return array


def _forward_emissions(
    model: Any,
    waveform_16k: np.ndarray,
    device: str,
) -> np.ndarray:
    waveform = np.asarray(waveform_16k, dtype=np.float32)
    is_torch_model = callable(getattr(model, "to", None)) or callable(
        getattr(model, "parameters", None)
    )
    if (
        is_torch_model
        and importlib.util.find_spec("torch") is not None
    ):
        try:
            import torch

            tensor = torch.from_numpy(waveform).unsqueeze(0)
            target = device or _model_device(model)
            if target:
                try:
                    tensor = tensor.to(target)
                except (AttributeError, RuntimeError):
                    if target == "cuda":
                        raise
            eval_fn = getattr(model, "eval", None)
            if callable(eval_fn):
                eval_fn()
            with torch.no_grad():
                output = model(tensor)
            return _extract_array(output)
        except ImportError:
            pass
    return _extract_array(model(waveform))


def _resolve_tokenizer(
    bundle: _Bundle,
) -> tuple[dict[str, int] | None, Callable[..., Any] | None, int | None]:
    tokenizer = bundle.tokenizer
    vocab: dict[str, int] | None = None
    tokenize_fn: Callable[..., Any] | None = None
    blank_hint: int | None = None

    if isinstance(tokenizer, dict):
        vocab = {}
        for key, value in tokenizer.items():
            try:
                vocab[str(key)] = int(value)
            except (TypeError, ValueError):
                continue
    elif tokenizer is not None:
        get_vocab = getattr(tokenizer, "get_vocab", None)
        if callable(get_vocab):
            raw_vocab = get_vocab()
            if isinstance(raw_vocab, dict):
                vocab = {}
                for key, value in raw_vocab.items():
                    try:
                        vocab[str(key)] = int(value)
                    except (TypeError, ValueError):
                        continue
        if callable(tokenizer):
            tokenize_fn = tokenizer
        for attr in ("pad_token_id", "blank_id"):
            value = getattr(tokenizer, attr, None)
            if isinstance(value, int):
                blank_hint = value
                break

    if vocab is None and bundle.labels is not None:
        try:
            labels = list(bundle.labels)
        except TypeError:
            labels = []
        if labels:
            vocab = {str(label): index for index, label in enumerate(labels)}

    if vocab is not None:
        expanded: dict[str, int] = {}
        for label, token_id in vocab.items():
            expanded.setdefault(label, token_id)
            lowered = label.lower()
            expanded.setdefault(lowered, token_id)
            folded = _fold_ascii(label)
            if folded:
                expanded.setdefault(folded, token_id)
        for candidate in ("-", "<blank>", "<pad>", "_"):
            if candidate in expanded:
                blank_hint = expanded[candidate]
                break
        vocab = expanded
    return vocab, tokenize_fn, blank_hint


def _flatten_ids(raw: object) -> list[int]:
    if hasattr(raw, "tolist"):
        raw = raw.tolist()  # type: ignore[union-attr]
    if isinstance(raw, (int, np.integer)):
        return [int(raw)]
    if isinstance(raw, (str, bytes)):
        return []
    if isinstance(raw, (list, tuple)):
        result: list[int] = []
        for item in raw:
            result.extend(_flatten_ids(item))
        return result
    if isinstance(raw, np.ndarray):
        return [int(item) for item in raw.reshape(-1).tolist()]
    return []


def _tokenize_word(
    normalized: str,
    *,
    vocab: dict[str, int] | None,
    tokenize_fn: Callable[..., Any] | None,
    blank_id: int,
    vocab_size: int,
) -> list[int]:
    if not normalized:
        return []
    ids: list[int] = []
    if vocab is not None:
        for character in normalized:
            if character.isspace():
                continue
            token_id = vocab.get(character)
            if token_id is None:
                token_id = vocab.get(character.upper())
            if token_id is not None and 0 <= token_id < vocab_size:
                if token_id != blank_id:
                    ids.append(int(token_id))
        return ids
    if tokenize_fn is not None:
        compact = normalized.replace(" ", "")
        if not compact:
            return []
        try:
            raw = tokenize_fn(compact)
        except TypeError:
            raw = tokenize_fn([compact])
        return [
            token_id
            for token_id in _flatten_ids(raw)
            if 0 <= token_id < vocab_size and token_id != blank_id
        ]
    return []


def _choose_blank_id(
    explicit: int | None,
    vocab: dict[str, int] | None,
    vocab_size: int,
) -> int:
    if explicit is not None and 0 <= explicit < vocab_size:
        return explicit
    if vocab:
        values = set(vocab.values())
        if 0 not in values:
            return 0
        next_id = max(values) + 1
        if next_id < vocab_size:
            return next_id
    return 0


def _log_softmax(logits: np.ndarray) -> np.ndarray:
    array = np.nan_to_num(
        np.asarray(logits, dtype=np.float64),
        nan=-1e9,
        posinf=0.0,
        neginf=-1e9,
    )
    maxima = np.max(array, axis=-1, keepdims=True)
    shifted = array - maxima
    log_sum = np.log(np.sum(np.exp(shifted), axis=-1, keepdims=True))
    return shifted - log_sum


def _torchaudio_forced_align_spans(
    log_probs: np.ndarray,
    tokens: Sequence[int],
    blank_id: int,
) -> tuple[bool, list[tuple[int, int]] | None]:
    try:
        import torch
        from torchaudio.functional import forced_align as torchaudio_forced_align
    except ImportError:
        return False, None
    if not callable(torchaudio_forced_align):
        return False, None
    try:
        log_tensor = torch.tensor(
            np.asarray(log_probs, dtype=np.float32),
            dtype=torch.float32,
        ).unsqueeze(0)
        targets = torch.tensor([list(tokens)], dtype=torch.int32)
        aligned, _scores = torchaudio_forced_align(
            log_tensor,
            targets,
            blank=int(blank_id),
        )
    except (TypeError, RuntimeError):
        return False, None
    aligned_array = np.asarray(
        aligned.detach().cpu().numpy()
        if hasattr(aligned, "detach")
        else aligned,
        dtype=np.int64,
    )
    if aligned_array.ndim == 2:
        aligned_array = aligned_array[0]
    if aligned_array.ndim != 1 or aligned_array.size != log_probs.shape[0]:
        return True, None
    spans: list[tuple[int, int]] = []
    cursor = 0
    frame_count = aligned_array.size
    for token in tokens:
        while cursor < frame_count and int(aligned_array[cursor]) == blank_id:
            cursor += 1
        if cursor >= frame_count or int(aligned_array[cursor]) != token:
            return True, None
        start = cursor
        while cursor < frame_count and int(aligned_array[cursor]) == token:
            cursor += 1
        spans.append((start, cursor))
    if bool(np.any(aligned_array[cursor:] != blank_id)):
        return True, None
    return True, spans


def _viterbi_forced_align_spans(
    log_probs: np.ndarray,
    tokens: Sequence[int],
    blank_id: int,
) -> list[tuple[int, int]] | None:
    spans = viterbi_align_tokens(log_probs, tokens, blank_id)
    if len(spans) != len(tokens):
        return None
    return spans


def _token_alignment_scores(
    log_probs: np.ndarray,
    tokens: Sequence[int],
    spans: Sequence[tuple[int, int]],
) -> list[float]:
    scores: list[float] = []
    for token_id, (start, end) in zip(tokens, spans, strict=True):
        probability = float(np.mean(np.exp(log_probs[start:end, token_id])))
        if not np.isfinite(probability):
            probability = 0.0
        scores.append(max(0.0, min(1.0, probability)))
    return scores


def _forced_align_tokens(
    log_probs: np.ndarray,
    token_ids: Sequence[int],
    blank_id: int,
) -> tuple[list[tuple[int, int]], list[float]] | None:
    tokens = [int(token) for token in token_ids]
    if log_probs.ndim != 2 or log_probs.shape[0] == 0 or not tokens:
        return None
    frames, vocab_size = log_probs.shape
    if blank_id < 0 or blank_id >= vocab_size:
        return None
    if any(token < 0 or token >= vocab_size for token in tokens):
        return None
    if 1 + 2 * len(tokens) > frames:
        return None

    available, spans = _torchaudio_forced_align_spans(
        log_probs,
        tokens,
        blank_id,
    )
    if not available:
        spans = _viterbi_forced_align_spans(log_probs, tokens, blank_id)
    if spans is None:
        return None
    return spans, _token_alignment_scores(log_probs, tokens, spans)


def _attribute(obj: object, name: str, default: object = None) -> object:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _safe_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_probability(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        probability = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(probability):
        return None
    return max(0.0, min(1.0, probability))


def _anchor_bounds(word: object, total_samples: int) -> tuple[int, int]:
    raw_start = _attribute(word, "start_sample", 0)
    raw_end = _attribute(word, "end_sample", raw_start)
    start = _safe_int(raw_start, 0)
    end = _safe_int(raw_end, start)
    start = max(0, min(start, max(0, total_samples - 1))) if total_samples > 0 else max(0, start)
    end = max(0, min(end, total_samples)) if total_samples > 0 else max(start + 1, end)
    if end <= start:
        end = start + 1
    return start, end


def _word_to_node(
    word: object,
    index: int,
    *,
    norm_text: str,
    start_sample: int,
    end_sample: int,
    align_score: float,
    align_source: str,
) -> WordNode:
    raw_probability = _attribute(word, "probability", None)
    probability = _safe_probability(raw_probability)
    clip_id = _attribute(word, "clip_id", 0)
    clip_id_int = max(0, _safe_int(clip_id, 0))
    start = max(0, int(start_sample))
    end = max(start + 1, int(end_sample))
    return WordNode(
        word_id=index,
        clip_id=clip_id_int,
        index_in_clip=index,
        text=str(_attribute(word, "text", "") or ""),
        norm_text=norm_text,
        phonetic_start_sample=start,
        phonetic_end_sample=end,
        acoustic_start_sample=start,
        acoustic_end_sample=end,
        asr_prob=probability,
        align_score=max(0.0, min(1.0, float(align_score))),
        align_source="mms" if align_source == "mms" else "whisper_fallback",
    )


def _group_windows(
    words: Sequence[object],
    audio_size_16k: int,
    total_samples: int,
) -> list[tuple[list[int], int, int]]:
    pad_samples = int(round(ALIGN_PAD_SEC * ALIGNER_SAMPLE_RATE))
    max_samples = int(round(ALIGN_WINDOW_MAX_SEC * ALIGNER_SAMPLE_RATE))
    windows: list[tuple[list[int], int, int]] = []
    current_indices: list[int] = []
    current_start = 0
    current_end = 0
    for index, word in enumerate(words):
        anchor_start, anchor_end = _anchor_bounds(word, total_samples)
        start_16k = max(
            0,
            int(round(anchor_start * ALIGNER_SAMPLE_RATE / SAMPLE_RATE)),
        )
        end_16k = max(
            start_16k + 1,
            int(round(anchor_end * ALIGNER_SAMPLE_RATE / SAMPLE_RATE)),
        )
        start_16k = min(start_16k, max(0, audio_size_16k - 1))
        end_16k = min(max(start_16k + 1, end_16k), audio_size_16k)
        slice_start = max(0, start_16k - pad_samples)
        slice_end = min(audio_size_16k, end_16k + pad_samples)
        if not current_indices:
            current_indices = [index]
            current_start = slice_start
            current_end = slice_end
            continue
        next_start = min(current_start, slice_start)
        next_end = max(current_end, slice_end)
        if next_end - next_start <= max_samples:
            current_indices.append(index)
            current_start = next_start
            current_end = next_end
        else:
            windows.append((current_indices, current_start, current_end))
            current_indices = [index]
            current_start = slice_start
            current_end = slice_end
    if current_indices:
        windows.append((current_indices, current_start, current_end))
    return windows


def _cache_signature(
    words: Sequence[object],
    audio: np.ndarray,
    language: str,
) -> str:
    total_samples = int(round(audio.size * SAMPLE_RATE / ALIGNER_SAMPLE_RATE))
    signature_words: list[list[object]] = []
    for word in words:
        anchor_start, anchor_end = _anchor_bounds(word, total_samples)
        signature_words.append(
            [
                str(_attribute(word, "text", "") or ""),
                anchor_start,
                anchor_end,
                _safe_probability(_attribute(word, "probability", None)),
            ]
        )
    payload = {
        "language": language,
        "audio_size": int(audio.size),
        "words": signature_words,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _read_cache(path: Path, signature: str) -> list[WordNode] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("version") != ALIGNER_CACHE_VERSION:
        return None
    if payload.get("signature") != signature:
        return None
    raw_words = payload.get("words")
    if not isinstance(raw_words, list):
        return None
    try:
        return [WordNode.model_validate(item) for item in raw_words]
    except ValueError:
        return None


def _write_json_atomic(path: Path, payload: object) -> None:
    write_text_atomic(
        path,
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )


def _write_cache(path: Path, signature: str, words: Sequence[WordNode]) -> None:
    _write_json_atomic(
        path,
        {
            "version": ALIGNER_CACHE_VERSION,
            "backend": ALIGNER_BACKEND,
            "signature": signature,
            "words": [word.model_dump(mode="json") for word in words],
        },
    )


def _compat_entries(words: Sequence[WordNode]) -> dict[str, list[dict[str, object]]]:
    entries: dict[str, list[dict[str, object]]] = {}
    for word in words:
        key = str(max(0, int(word.clip_id)))
        entries.setdefault(key, []).append(
            {
                "index": int(word.word_id),
                "text": word.text,
                "start_sample": int(word.acoustic_start_sample),
                "end_sample": int(word.acoustic_end_sample),
            }
        )
    return entries


def write_compat_aligned_words(
    path: Path,
    words: Sequence[WordNode],
) -> Path:
    """Write the compatible ``aligned_words.json`` map atomically."""
    target = Path(path)
    _write_json_atomic(
        target,
        {
            "version": ALIGNER_CACHE_VERSION,
            "entries": _compat_entries(words),
        },
    )
    return target


def _align_window(
    words: Sequence[object],
    indices: Sequence[int],
    norm_tokens: Sequence[str],
    *,
    audio_16k: np.ndarray,
    slice_start: int,
    slice_end: int,
    bundle: _Bundle,
    vocab: dict[str, int] | None,
    tokenize_fn: Callable[..., Any] | None,
    blank_hint: int | None,
    device: str,
    total_samples: int,
) -> tuple[dict[int, WordNode], str | None]:
    waveform = audio_16k[slice_start:slice_end]
    emissions: np.ndarray | None = None
    log_probs: np.ndarray | None = None
    try:
        if waveform.size == 0:
            return {}, None
        if all(not norm_tokens[index] for index in indices):
            return {}, None
        try:
            emissions = _forward_emissions(bundle.model, waveform, device)
        except Exception as exc:
            return {}, f"{type(exc).__name__}: {exc}"
        log_probs = _log_softmax(emissions)
        vocab_size = log_probs.shape[1]
        blank_id = _choose_blank_id(blank_hint, vocab, vocab_size)
        token_ids: list[int] = []
        per_word: dict[int, tuple[int, int]] = {}
        for index in indices:
            word_tokens = _tokenize_word(
                norm_tokens[index],
                vocab=vocab,
                tokenize_fn=tokenize_fn,
                blank_id=blank_id,
                vocab_size=vocab_size,
            )
            start_offset = len(token_ids)
            token_ids.extend(word_tokens)
            per_word[index] = (start_offset, len(word_tokens))
        if not token_ids:
            return {}, None
        aligned = _forced_align_tokens(log_probs, token_ids, blank_id)
        if aligned is None:
            return {}, None
        spans, token_scores = aligned
        frame_count = log_probs.shape[0]
        frame_samples_16k = waveform.size / frame_count
        drift_limit_samples = MAX_ALIGN_DRIFT_SEC * SAMPLE_RATE
        aligned_nodes: dict[int, WordNode] = {}
        for index in indices:
            offset, count = per_word[index]
            if count <= 0:
                continue
            start_frame = spans[offset][0]
            end_frame = spans[offset + count - 1][1]
            start_16k = slice_start + start_frame * frame_samples_16k
            end_16k = slice_start + end_frame * frame_samples_16k
            aligned_start = int(round(start_16k * SAMPLE_RATE / ALIGNER_SAMPLE_RATE))
            aligned_end = int(round(end_16k * SAMPLE_RATE / ALIGNER_SAMPLE_RATE))
            aligned_start = max(0, min(aligned_start, max(0, total_samples - 1)))
            aligned_end = max(aligned_start + 1, min(aligned_end, total_samples))
            score = float(np.mean(token_scores[offset : offset + count]))
            anchor_start, anchor_end = _anchor_bounds(words[index], total_samples)
            aligned_mid = (aligned_start + aligned_end) / 2.0
            whisper_mid = (anchor_start + anchor_end) / 2.0
            if (
                score < MIN_ALIGN_CONFIDENCE
                or abs(aligned_mid - whisper_mid) > drift_limit_samples
            ):
                continue
            aligned_nodes[index] = _word_to_node(
                words[index],
                index,
                norm_text=norm_tokens[index],
                start_sample=aligned_start,
                end_sample=aligned_end,
                align_score=score,
                align_source="mms",
            )
        return aligned_nodes, None
    finally:
        del waveform, emissions, log_probs
        if str(device).lower().startswith("cuda"):
            _empty_cuda_cache()


def _align_all_windows(
    words: Sequence[object],
    norm_tokens: Sequence[str],
    audio_16k: np.ndarray,
    windows: Sequence[tuple[list[int], int, int]],
    *,
    bundle: _Bundle,
    vocab: dict[str, int] | None,
    tokenize_fn: Callable[..., Any] | None,
    blank_hint: int | None,
    target_device: str,
    total_samples: int,
) -> tuple[dict[int, WordNode], str | None]:
    aligned_by_index: dict[int, WordNode] = {}
    last_error: str | None = None
    active_device = target_device
    for indices, slice_start, slice_end in windows:
        window_aligned, error = _align_window(
            words,
            indices,
            norm_tokens,
            audio_16k=audio_16k,
            slice_start=slice_start,
            slice_end=slice_end,
            bundle=bundle,
            vocab=vocab,
            tokenize_fn=tokenize_fn,
            blank_hint=blank_hint,
            device=active_device,
            total_samples=total_samples,
        )
        if (
            error is not None
            and active_device.lower().startswith("cuda")
            and _is_cuda_oom(error)
        ):
            release_cuda_cache()
            active_device = "cpu"
            move_to_cpu = getattr(bundle.model, "to", None)
            if callable(move_to_cpu):
                moved_model = move_to_cpu("cpu")
                if moved_model is not None:
                    bundle.model = moved_model
            window_aligned, error = _align_window(
                words,
                indices,
                norm_tokens,
                audio_16k=audio_16k,
                slice_start=slice_start,
                slice_end=slice_end,
                bundle=bundle,
                vocab=vocab,
                tokenize_fn=tokenize_fn,
                blank_hint=blank_hint,
                device="cpu",
                total_samples=total_samples,
            )
        if error is not None:
            last_error = error
        aligned_by_index.update(window_aligned)
    release_cuda_cache()
    return aligned_by_index, last_error


def _build_aligned_or_fallback_nodes(
    word_list: Sequence[object],
    norm_tokens: Sequence[str],
    aligned_by_index: dict[int, WordNode],
    total_samples: int,
) -> list[WordNode]:
    raw_nodes: list[WordNode] = []
    for index, word in enumerate(word_list):
        aligned_node = aligned_by_index.get(index)
        if aligned_node is not None:
            raw_nodes.append(aligned_node)
            continue
        anchor_start, anchor_end = _anchor_bounds(word, total_samples)
        raw_nodes.append(
            _word_to_node(
                word,
                index,
                norm_text=norm_tokens[index],
                start_sample=anchor_start,
                end_sample=anchor_end,
                align_score=0.0,
                align_source="whisper_fallback",
            )
        )
    return raw_nodes


def _enforce_monotonic_nodes(raw_nodes: Sequence[WordNode]) -> list[WordNode]:
    monotonic_nodes: list[WordNode] = []
    previous_end = 0
    for node in raw_nodes:
        start = max(previous_end, int(node.phonetic_start_sample))
        end = max(start + 1, int(node.phonetic_end_sample))
        if (
            start == node.phonetic_start_sample
            and end == node.phonetic_end_sample
            and node.acoustic_start_sample == start
            and node.acoustic_end_sample == end
        ):
            monotonic_nodes.append(node)
            previous_end = end
            continue
        monotonic_nodes.append(
            node.model_copy(
                update={
                    "phonetic_start_sample": start,
                    "phonetic_end_sample": end,
                    "acoustic_start_sample": start,
                    "acoustic_end_sample": end,
                }
            )
        )
        previous_end = end
    return monotonic_nodes


def align_words_global(
    words: Sequence[object],
    audio_16k: np.ndarray,
    *,
    work_dir: Path | None = None,
    language: str = "pt",
    device: str = "auto",
    bundle_loader: Callable[..., Any] | None = None,
) -> tuple[list[WordNode], str | None]:
    """Align all ASR words globally with MMS_FA, falling back safely per word."""
    word_list = list(words)
    if not word_list:
        return [], None
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    total_samples = int(round(audio.size * SAMPLE_RATE / ALIGNER_SAMPLE_RATE))
    signature = _cache_signature(word_list, audio, language)
    work = Path(work_dir) if work_dir is not None else None
    cache_path = (work / "mms_aligned_words.json") if work is not None else None
    if cache_path is not None:
        cached = _read_cache(cache_path, signature)
        if cached is not None:
            return cached, None

    if bundle_loader is None:
        status = aligner_status()
        if not status.get("ok"):
            return [], str(status.get("reason", "optional_extra_align_not_installed"))

    target_device = _resolve_device(device)
    try:
        bundle = _load_bundle(bundle_loader, target_device)
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"

    vocab, tokenize_fn, blank_hint = _resolve_tokenizer(bundle)
    norm_tokens = [
        normalize_word_for_mms(str(_attribute(word, "text", "") or ""), language)
        for word in word_list
    ]
    windows = _group_windows(word_list, int(audio.size), total_samples)
    aligned_by_index, last_error = _align_all_windows(
        word_list,
        norm_tokens,
        audio,
        windows,
        bundle=bundle,
        vocab=vocab,
        tokenize_fn=tokenize_fn,
        blank_hint=blank_hint,
        target_device=target_device,
        total_samples=total_samples,
    )
    raw_nodes = _build_aligned_or_fallback_nodes(
        word_list,
        norm_tokens,
        aligned_by_index,
        total_samples,
    )
    monotonic_nodes = _enforce_monotonic_nodes(raw_nodes)

    if work is not None:
        _write_cache(work / "mms_aligned_words.json", signature, monotonic_nodes)
        write_compat_aligned_words(
            work / "aligned_words.json",
            monotonic_nodes,
        )
    return monotonic_nodes, last_error


def probe_aligner(
    *,
    device: str = "auto",
    bundle_loader: Callable[..., Any] | None = None,
) -> dict[str, object]:
    """Run one real MMS_FA forward pass on 0.5 s of audio."""
    result: dict[str, object] = {
        "attempted": False,
        "ok": False,
        "device_used": None,
        "backend": ALIGNER_BACKEND,
        "elapsed_ms": 0.0,
        "error": None,
    }
    if bundle_loader is None:
        status = aligner_status()
        if not status.get("ok"):
            result["reason"] = status.get(
                "reason",
                "optional_extra_align_not_installed",
            )
            return result
    result["attempted"] = True
    started = time.perf_counter()
    try:
        target_device = _resolve_device(device)
        bundle = _load_bundle(bundle_loader, target_device)
        waveform = np.zeros(
            int(round(0.5 * ALIGNER_SAMPLE_RATE)),
            dtype=np.float32,
        )
        _forward_emissions(bundle.model, waveform, target_device)
        actual_device = _model_device(bundle.model) or target_device
        result["ok"] = True
        result["device_used"] = actual_device
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        result["elapsed_ms"] = round(
            (time.perf_counter() - started) * 1000.0,
            3,
        )
    return result
