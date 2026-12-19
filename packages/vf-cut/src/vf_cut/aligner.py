"""On-demand phonetic CTC alignment for trimmed clips."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import time
import unicodedata
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import numpy as np
from vf_core.workspace import write_text_atomic

from .models import SAMPLE_RATE, AtomicClip, Word

ALIGNER_SAMPLE_RATE = 16000
ALIGNER_PAD_SEC = 0.15
ALIGNER_CACHE_VERSION = "4.2"
ALIGNER_MODELS: dict[str, str] = {
    "pt": "jonatasgrosman/wav2vec2-large-xlsr-53-portuguese",
    "en": "facebook/wav2vec2-base-960h",
    "it": "jonatasgrosman/wav2vec2-large-xlsr-53-italian",
}

_ALIGNER_CACHE: dict[tuple[str, str], tuple[Any, Any]] = {}


class AlignerError(RuntimeError):
    """Raised when CTC alignment cannot complete."""

_PT_DIGITS = (
    "zero",
    "um",
    "dois",
    "tres",
    "quatro",
    "cinco",
    "seis",
    "sete",
    "oito",
    "nove",
    "dez",
    "onze",
    "doze",
    "treze",
    "quatorze",
    "quinze",
    "dezesseis",
    "dezessete",
    "dezoito",
    "dezenove",
)
_PT_TENS = {
    2: "vinte",
    3: "trinta",
    4: "quarenta",
    5: "cinquenta",
    6: "sessenta",
    7: "setenta",
    8: "oitenta",
    9: "noventa",
}


def aligner_status() -> dict[str, object]:
    """Return optional CTC aligner availability without loading a model."""
    torch_ok = importlib.util.find_spec("torch") is not None
    transformers_ok = (
        importlib.util.find_spec("transformers") is not None
    )
    cuda = False
    if torch_ok and transformers_ok:
        try:
            import torch

            cuda = bool(torch.cuda.is_available())
        except Exception:
            torch_ok = False
            cuda = False
    ok = torch_ok and transformers_ok
    result: dict[str, object] = {
        "ok": ok,
        "torch": torch_ok,
        "transformers": transformers_ok,
        "cuda": cuda,
        "models": dict(ALIGNER_MODELS),
        "cache_version": ALIGNER_CACHE_VERSION,
    }
    if not ok:
        result["reason"] = "optional_extra_align_not_installed"
    result["cached_models"] = [
        f"{model_id}:{device}"
        for model_id, device in sorted(_ALIGNER_CACHE)
    ]
    return result


def unload_aligner_models() -> None:
    """Drop cached CTC models and release CUDA memory when available."""
    _ALIGNER_CACHE.clear()
    if importlib.util.find_spec("torch") is None:
        return
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        return


def _fold_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


def _number_to_pt(value: int) -> str:
    if 0 <= value < len(_PT_DIGITS):
        return _PT_DIGITS[value]
    if 20 <= value < 100:
        tens, remainder = divmod(value, 10)
        prefix = _PT_TENS[tens]
        if remainder == 0:
            return prefix
        return f"{prefix} e {_PT_DIGITS[remainder]}"
    return " ".join(_PT_DIGITS[int(digit)] for digit in str(value))


def _normalize_word_for_ctc(text: str) -> str:
    """Keep letters and accents, spelling digits in Portuguese."""
    parts: list[str] = []
    for match in re.finditer(r"\d+|[^\W\d_]+", text, re.UNICODE):
        chunk = match.group()
        if chunk.isdigit():
            parts.append(_number_to_pt(int(chunk)))
        else:
            parts.append(chunk.casefold())
    return "".join(parts)


def _ctc_char_id(
    character: str,
    vocab: dict[str, int],
    blank_id: int,
) -> int | None:
    candidates = (
        character,
        character.lower(),
        character.upper(),
        _fold_text(character),
        _fold_text(character).upper(),
    )
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        token_id = vocab.get(candidate)
        if token_id is not None and int(token_id) != blank_id:
            return int(token_id)
    return None


def _ctc_tokens_for_words(
    words: Sequence[Word],
    vocab: dict[str, int],
    blank_id: int,
) -> tuple[list[int], list[tuple[int, int]]]:
    token_ids: list[int] = []
    word_specs: list[tuple[int, int]] = []
    delimiter_raw = vocab.get("|")
    delimiter_id = (
        int(delimiter_raw)
        if delimiter_raw is not None
        and int(delimiter_raw) != blank_id
        else None
    )
    for word in words:
        normalized = _normalize_word_for_ctc(word.text)
        word_ids: list[int] = []
        for character in normalized:
            token_id = _ctc_char_id(character, vocab, blank_id)
            if token_id is not None:
                word_ids.append(token_id)
        if word_ids and token_ids and delimiter_id is not None:
            token_ids.append(delimiter_id)
        word_specs.append((len(token_ids), len(word_ids)))
        token_ids.extend(word_ids)
    return token_ids, word_specs


def _viterbi_align_tokens(
    log_probs: np.ndarray,
    token_ids: Sequence[int],
    blank_id: int,
) -> list[tuple[int, int]]:
    """Return one (start, end_exclusive) frame span per CTC token."""
    probs = np.asarray(log_probs, dtype=np.float64)
    tokens = list(token_ids)
    if probs.ndim != 2 or probs.shape[0] == 0 or not tokens:
        return []
    frames, vocab_size = probs.shape
    if vocab_size <= 0:
        return []
    states = [blank_id]
    for token in tokens:
        states.extend([token, blank_id])
    state_count = len(states)
    if state_count > frames:
        return []

    score = np.full((frames, state_count), -np.inf, dtype=np.float64)
    back = np.full((frames, state_count), -1, dtype=np.int16)
    if 0 <= blank_id < vocab_size:
        score[0, 0] = probs[0, blank_id]
    if state_count > 1 and 0 <= tokens[0] < vocab_size:
        score[0, 1] = probs[0, tokens[0]]

    states_arr = np.asarray(states, dtype=np.int64)
    state_indices = np.arange(state_count, dtype=np.int64)
    skip_mask = np.zeros(state_count, dtype=bool)
    skip_mask[2:] = states_arr[2:] != states_arr[:-2]
    valid_states = (states_arr >= 0) & (states_arr < vocab_size)
    clipped_states = np.clip(states_arr, 0, vocab_size - 1)

    for frame in range(1, frames):
        previous_scores = score[frame - 1]
        stay = previous_scores
        step1 = np.full(state_count, -np.inf, dtype=np.float64)
        step1[1:] = previous_scores[:-1]
        step2 = np.full(state_count, -np.inf, dtype=np.float64)
        step2[2:] = np.where(
            skip_mask[2:],
            previous_scores[:-2],
            -np.inf,
        )
        candidates = np.stack((stay, step1, step2), axis=0)
        best_index = np.argmax(candidates, axis=0)
        best = np.take_along_axis(
            candidates,
            best_index[None, :],
            axis=0,
        )[0]
        previous = state_indices - best_index
        valid = np.isfinite(best) & valid_states
        score[frame] = np.where(
            valid,
            best + probs[frame, clipped_states],
            -np.inf,
        )
        back[frame] = np.where(valid, previous, -1).astype(np.int16)

    end_candidates = [state_count - 1]
    if state_count > 1:
        end_candidates.append(state_count - 2)
    end_state = max(
        end_candidates,
        key=lambda state: score[frames - 1, state],
    )
    if not np.isfinite(score[frames - 1, end_state]):
        return []

    path = [0] * frames
    path[-1] = end_state
    for frame in range(frames - 1, 0, -1):
        previous = int(back[frame, path[frame]])
        if previous < 0:
            return []
        path[frame - 1] = previous

    path_arr = np.asarray(path, dtype=np.int64)
    spans: list[tuple[int, int]] = []
    for token_index in range(len(tokens)):
        token_state = 2 * token_index + 1
        token_frames = np.flatnonzero(path_arr == token_state)
        if token_frames.size == 0:
            return []
        spans.append(
            (int(token_frames[0]), int(token_frames[-1]) + 1)
        )
    return spans


def _inference_context():
    if importlib.util.find_spec("torch") is None:
        return nullcontext()
    import torch

    return torch.no_grad()


def _resolve_device(device: str) -> str:
    if device != "auto":
        return device
    if importlib.util.find_spec("torch") is None:
        return "cpu"
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def _model_device(model: Any) -> Any:
    parameters = getattr(model, "parameters", None)
    if not callable(parameters):
        return None
    try:
        first = next(iter(parameters()), None)
    except Exception:
        return None
    return getattr(first, "device", None)


def _move_inputs_to_device(inputs: Any, device: Any) -> Any:
    if device is None:
        return inputs
    move = getattr(inputs, "to", None)
    if callable(move):
        try:
            return move(device)
        except (TypeError, ValueError):
            pass
    if isinstance(inputs, dict):
        return {
            key: (
                value.to(device)
                if callable(getattr(value, "to", None))
                else value
            )
            for key, value in inputs.items()
        }
    return inputs


def _load_ctc_model(
    model_id: str,
    device: str,
) -> tuple[Any, Any]:
    target = _resolve_device(device)
    cached = _ALIGNER_CACHE.get((model_id, target))
    if cached is not None:
        return cached

    from transformers import (
        AutoModelForCTC,
        Wav2Vec2CTCTokenizer,
        Wav2Vec2FeatureExtractor,
        Wav2Vec2Processor,
    )

    feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(model_id)
    tokenizer = Wav2Vec2CTCTokenizer.from_pretrained(model_id)
    processor = Wav2Vec2Processor(
        feature_extractor=feature_extractor,
        tokenizer=tokenizer,
    )
    model = AutoModelForCTC.from_pretrained(model_id)
    effective = target
    try:
        model = model.to(target)
    except Exception:
        if target == "cpu":
            raise
        effective = "cpu"
        model = model.to("cpu")
    model.eval()
    actual = _model_device(model)
    actual_key = str(actual) if actual is not None else effective
    value = (model, processor)
    _ALIGNER_CACHE[(model_id, target)] = value
    _ALIGNER_CACHE[(model_id, actual_key)] = value
    return value


def _frame_to_sample(
    frame: float,
    *,
    slice_start: int,
    frame_samples: float,
) -> int:
    sample_16k = slice_start + frame * frame_samples
    return int(round(sample_16k * SAMPLE_RATE / ALIGNER_SAMPLE_RATE))


def _make_word(
    word: Word,
    start_sample: int,
    end_sample: int,
    clip: AtomicClip,
) -> Word:
    start = max(clip.start_sample, min(start_sample, clip.end_sample - 1))
    end = max(start + 1, min(end_sample, clip.end_sample))
    return Word(
        index=word.index,
        text=word.text,
        start_sample=start,
        end_sample=end,
        probability=word.probability,
        low_confidence=word.low_confidence,
    )


def align_clip_words(
    clip: AtomicClip,
    audio_16k: np.ndarray,
    *,
    language: str = "pt",
    device: str = "auto",
    model_loader: Callable[[str, str], tuple[Any, Any]] | None = None,
) -> list[Word]:
    """Align clip.words to audio with a wav2vec2 CTC model."""
    if not clip.words:
        return []
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.size < 320:
        return list(clip.words)

    start_16k = max(
        0,
        int(
            round(
                clip.start_sample
                * ALIGNER_SAMPLE_RATE
                / SAMPLE_RATE
            )
        ),
    )
    end_16k = min(
        audio.size,
        int(
            round(
                clip.end_sample
                * ALIGNER_SAMPLE_RATE
                / SAMPLE_RATE
            )
        ),
    )
    if end_16k <= start_16k:
        return list(clip.words)
    pad = int(round(ALIGNER_PAD_SEC * ALIGNER_SAMPLE_RATE))
    slice_start = max(0, start_16k - pad)
    slice_end = min(audio.size, end_16k + pad)
    segment = audio[slice_start:slice_end]
    if segment.size < 320:
        return list(clip.words)

    model_id = ALIGNER_MODELS.get(
        (language or "pt").lower()[:2],
        ALIGNER_MODELS["pt"],
    )
    if model_loader is None:
        model, processor = _load_ctc_model(model_id, device)
    else:
        model, processor = model_loader(model_id, device)

    tokenizer = getattr(processor, "tokenizer", None)
    if tokenizer is None:
        raise AlignerError("processor_missing_tokenizer")
    try:
        vocab = tokenizer.get_vocab()
    except Exception as exc:
        raise AlignerError(
            f"processor_vocab_error: {type(exc).__name__}: {exc}"
        ) from exc
    blank_id = getattr(tokenizer, "pad_token_id", 0)
    if blank_id is None:
        blank_id = 0

    token_ids, word_specs = _ctc_tokens_for_words(
        clip.words,
        vocab,
        int(blank_id),
    )
    if not token_ids:
        raise AlignerError("no_ctc_tokens")

    inputs = processor(
        segment,
        sampling_rate=ALIGNER_SAMPLE_RATE,
        return_tensors="pt",
    )
    inputs = _move_inputs_to_device(inputs, _model_device(model))
    with _inference_context():
        outputs = model(**inputs)
    logits = getattr(outputs, "logits", outputs)
    if hasattr(logits, "detach"):
        logits = logits.detach().cpu().float().numpy()
    logits = np.asarray(logits, dtype=np.float64)
    if logits.ndim == 3:
        logits = logits[0]
    if logits.ndim != 2 or logits.shape[0] == 0:
        raise AlignerError("invalid_ctc_logits")
    log_probs = logits - np.logaddexp.reduce(
        logits,
        axis=-1,
        keepdims=True,
    )

    spans = _viterbi_align_tokens(
        log_probs,
        token_ids,
        int(blank_id),
    )
    if len(spans) != len(token_ids):
        raise AlignerError("viterbi_incomplete")

    frame_samples = segment.size / log_probs.shape[0]
    aligned: list[Word | None] = [None] * len(clip.words)
    for word_index, word in enumerate(clip.words):
        start_token, token_count = word_specs[word_index]
        if token_count <= 0:
            continue
        start_frame = spans[start_token][0]
        end_frame = spans[start_token + token_count - 1][1]
        aligned[word_index] = _make_word(
            word,
            _frame_to_sample(
                start_frame,
                slice_start=slice_start,
                frame_samples=frame_samples,
            ),
            _frame_to_sample(
                end_frame,
                slice_start=slice_start,
                frame_samples=frame_samples,
            ),
            clip,
        )

    for word_index, word in enumerate(clip.words):
        if aligned[word_index] is not None:
            continue
        previous_end = clip.start_sample
        for previous in range(word_index - 1, -1, -1):
            if aligned[previous] is not None:
                previous_end = aligned[previous].end_sample
                break
        next_start = clip.end_sample
        for following in range(word_index + 1, len(aligned)):
            if aligned[following] is not None:
                next_start = aligned[following].start_sample
                break
        if next_start <= previous_end:
            next_start = min(clip.end_sample, previous_end + 1)
        midpoint = (previous_end + next_start) // 2
        start = max(clip.start_sample, min(previous_end, midpoint))
        end = max(start + 1, min(next_start, clip.end_sample))
        aligned[word_index] = _make_word(word, start, end, clip)

    result: list[Word] = []
    previous_end = clip.start_sample
    for word_index, word in enumerate(clip.words):
        candidate = aligned[word_index]
        assert candidate is not None
        start = max(previous_end, candidate.start_sample)
        end = max(start + 1, candidate.end_sample)
        if start >= clip.end_sample:
            start = max(clip.start_sample, clip.end_sample - 1)
            end = clip.end_sample
        if end > clip.end_sample:
            end = clip.end_sample
        if end <= start:
            end = min(clip.end_sample, start + 1)
        result.append(
            Word(
                index=word.index,
                text=word.text,
                start_sample=start,
                end_sample=end,
                probability=word.probability,
                low_confidence=word.low_confidence,
            )
        )
        previous_end = end
    return result


def _cache_key(clip: AtomicClip, model_id: str) -> str:
    digest = hashlib.sha256(
        (
            f"{clip.text}|{len(clip.words)}|"
            f"{clip.start_sample}|{clip.end_sample}"
        ).encode()
    ).hexdigest()
    return (
        f"{clip.clip_id}:{digest}:{model_id}:"
        f"{ALIGNER_CACHE_VERSION}"
    )


def _read_cache(path: Path) -> dict[str, list[dict[str, object]]]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("version") != ALIGNER_CACHE_VERSION:
        return {}
    entries = payload.get("entries")
    if not isinstance(entries, dict):
        return {}
    result: dict[str, list[dict[str, object]]] = {}
    for key, value in entries.items():
        if isinstance(key, str) and isinstance(value, list):
            result[key] = [
                item for item in value if isinstance(item, dict)
            ]
    return result


def _write_cache(
    path: Path,
    entries: dict[str, list[dict[str, object]]],
) -> None:
    write_text_atomic(
        path,
        json.dumps(
            {
                "version": ALIGNER_CACHE_VERSION,
                "entries": entries,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ),
    )



def align_clips_for_trims(
    clips: Sequence[AtomicClip],
    trim_clip_ids: set[int],
    audio_16k: np.ndarray,
    work_dir: Path | None = None,
    *,
    language: str = "pt",
    device: str = "auto",
    model_loader: Callable[[str, str], tuple[Any, Any]] | None = None,
    write_cache: bool = True,
    skipped_out: list[int] | None = None,
) -> tuple[list[AtomicClip], list[int], str | None]:
    """Align only clips that will receive trims; preserve all other clips."""
    if not trim_clip_ids:
        return list(clips), [], None
    result = [clip.model_copy(deep=True) for clip in clips]
    selected = {
        index
        for index, clip in enumerate(result)
        if clip.clip_id in trim_clip_ids and clip.words
    }
    # Tokenless clips ("." / "...") can never produce CTC tokens:
    # skip only those, keeping every valid clip aligned.
    _tokenless = {
        index
        for index in selected
        if not any(
            character.isalnum()
            for word in result[index].words
            for character in word.text
        )
    }
    if _tokenless:
        if skipped_out is not None:
            skipped_out.extend(
                sorted(result[i].clip_id for i in _tokenless)
            )
        selected -= _tokenless
    if not selected:
        return list(clips), [], None

    model_id = ALIGNER_MODELS.get(
        (language or "pt").lower()[:2],
        ALIGNER_MODELS["pt"],
    )
    cache_path = (
        work_dir / "aligned_words.json"
        if work_dir is not None
        else None
    )
    entries = _read_cache(cache_path) if cache_path is not None else {}
    aligned_ids: list[int] = []
    missing: list[int] = []
    for index in sorted(selected):
        clip = result[index]
        key = _cache_key(clip, model_id)
        cached = entries.get(key)
        if cached is not None:
            try:
                words = [Word.model_validate(item) for item in cached]
            except Exception:
                words = []
            if (
                len(words) == len(clip.words)
                and all(
                    left.index == right.index
                    and left.text == right.text
                    for left, right in zip(words, clip.words, strict=False)
                )
            ):
                clip.words = words
                aligned_ids.append(clip.clip_id)
                continue
        missing.append(index)

    if not missing:
        return result, sorted(set(aligned_ids)), None

    available = (
        model_loader is not None
        or bool(aligner_status().get("ok"))
    )
    if not available:
        return list(clips), [], "optional_extra_align_not_installed"

    def load(dev: str) -> tuple[Any, Any]:
        if model_loader is not None:
            return model_loader(model_id, dev)
        return _load_ctc_model(model_id, dev)

    def run(
        model: Any,
        processor: Any,
    ) -> tuple[
        list[AtomicClip],
        list[int],
        dict[str, list[dict[str, object]]],
    ]:
        local_result = [clip.model_copy(deep=True) for clip in result]
        local_entries = dict(entries)
        local_aligned = list(aligned_ids)

        def loader(_mid: str, _dev: str) -> tuple[Any, Any]:
            return model, processor

        for index in missing:
            clip = local_result[index]
            try:
                words = align_clip_words(
                    clip,
                    audio_16k,
                    language=language,
                    device=device,
                    model_loader=loader,
                )
            except AlignerError as exc:
                if "no_ctc_tokens" in str(exc):
                    if skipped_out is not None:
                        skipped_out.append(clip.clip_id)
                    continue
                raise
            if (
                len(words) != len(clip.words)
                or any(
                    left.index != right.index
                    or left.text != right.text
                    for left, right in zip(
                        words,
                        clip.words,
                        strict=False,
                    )
                )
            ):
                raise AlignerError("word_identity_mismatch")
            clip.words = words
            local_entries[_cache_key(clip, model_id)] = [
                word.model_dump(mode="json") for word in words
            ]
            local_aligned.append(clip.clip_id)
        return local_result, sorted(set(local_aligned)), local_entries

    try:
        model, processor = load(device)
        result, aligned_ids, entries = run(model, processor)
    except Exception as exc:
        first_error = f"{type(exc).__name__}: {exc}"
        if device == "cpu":
            return list(clips), [], first_error
        try:
            model, processor = load("cpu")
            result, aligned_ids, entries = run(model, processor)
        except Exception as cpu_exc:
            return (
                list(clips),
                [],
                f"{type(cpu_exc).__name__}: {cpu_exc}",
            )

    if cache_path is not None and write_cache:
        _write_cache(cache_path, entries)
    return result, aligned_ids, None


def probe_aligner(
    *,
    language: str = "pt",
    device: str = "auto",
    model_loader: Callable[[str, str], tuple[Any, Any]] | None = None,
    audio_sec: float = 0.5,
) -> dict[str, object]:
    """Run one real CTC forward pass to prove the aligner path works."""
    status = aligner_status()
    result: dict[str, object] = {
        "attempted": False,
        "ok": False,
        "device_used": None,
        "logits_shape": None,
        "elapsed_ms": None,
        "error": None,
    }
    if model_loader is None and not status.get("ok"):
        result["reason"] = status.get(
            "reason",
            "optional_extra_align_not_installed",
        )
        return result

    model_id = ALIGNER_MODELS.get(
        (language or "pt").lower()[:2],
        ALIGNER_MODELS["pt"],
    )
    result["attempted"] = True
    result["model_id"] = model_id
    started = time.perf_counter()
    try:
        if model_loader is None:
            model, processor = _load_ctc_model(model_id, device)
        else:
            model, processor = model_loader(model_id, device)
        audio = np.zeros(
            int(ALIGNER_SAMPLE_RATE * max(audio_sec, 0.1)),
            dtype=np.float32,
        )
        inputs = processor(
            audio,
            sampling_rate=ALIGNER_SAMPLE_RATE,
            return_tensors="pt",
        )
        model_device = _model_device(model)
        inputs = _move_inputs_to_device(inputs, model_device)
        with _inference_context():
            outputs = model(**inputs)
        logits = getattr(outputs, "logits", outputs)
        shape = getattr(logits, "shape", None)
        result.update(
            {
                "ok": True,
                "device_used": (
                    str(model_device)
                    if model_device is not None
                    else "unknown"
                ),
                "logits_shape": (
                    list(shape) if shape is not None else None
                ),
            }
        )
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        result["elapsed_ms"] = round(
            (time.perf_counter() - started) * 1000.0,
            3,
        )
    return result
