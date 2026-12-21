"""Optional CTC word alignment for selected caption ranges."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import re
import tempfile
import threading
import time
import unicodedata
import wave
from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.progress import TaskProgress, compute_task_timeout

from .models import CaptionChunk

MODEL_ID = "lgris/wav2vec2-large-xlsr-open-brazilian-portuguese-v2"
ALIGNER_PAD_SEC = 0.15
DELIMITER = "|"
CACHE_FILENAME = "aligned_captions_cache.json"
AlignMode = Literal["off", "auto", "ctc"]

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


def _dependencies_available() -> bool:
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
    )


def _sentence_intersects(
    sentence: EditedSentence,
    ranges: Sequence[tuple[float, float]],
) -> bool:
    return any(
        sentence.edited_end_sec > start and sentence.edited_start_sec < end for start, end in ranges
    )


def aligner_status() -> dict[str, Any]:
    """Report optional CTC aligner availability without loading a model."""
    torch_ok = importlib.util.find_spec("torch") is not None
    transformers_ok = importlib.util.find_spec("transformers") is not None
    cuda = False
    torch_version = ""
    if torch_ok and transformers_ok:
        try:
            import torch

            cuda = bool(torch.cuda.is_available())
            torch_version = str(getattr(torch, "__version__", ""))
        except Exception:
            torch_ok = False
            cuda = False
    ok = torch_ok and transformers_ok
    result: dict[str, Any] = {
        "ok": ok,
        "torch": torch_ok,
        "transformers": transformers_ok,
        "cuda": cuda,
        "device": "cuda" if cuda else "cpu",
        "device_used": "cuda" if cuda else "cpu",
        "model_id": MODEL_ID,
        "pad_sec": ALIGNER_PAD_SEC,
    }
    if torch_version:
        result["torch_version"] = torch_version
    if not ok:
        result["reason"] = "optional_extra_align_not_installed"
    return result


def _fold_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return "".join(character for character in normalized if not unicodedata.combining(character))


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
    vocab: dict[str, Any],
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
    words: Sequence[str],
    vocab: dict[str, Any],
    blank_id: int,
) -> tuple[list[int], list[tuple[int, int]]]:
    token_ids: list[int] = []
    word_specs: list[tuple[int, int]] = []
    delimiter_raw = vocab.get(DELIMITER)
    delimiter_id = (
        int(delimiter_raw) if delimiter_raw is not None and int(delimiter_raw) != blank_id else None
    )
    for word in words:
        normalized = _normalize_word_for_ctc(word)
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
    """Vectorized NumPy Viterbi; one frame span per CTC token."""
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
        spans.append((int(token_frames[0]), int(token_frames[-1]) + 1))
    return spans


def _aggregate_word_spans(
    token_spans: Sequence[tuple[int, int]],
    word_specs: Sequence[tuple[int, int]],
    total_frames: int,
) -> list[tuple[float, float]]:
    """Map token spans to relative word spans, interpolating empties."""
    if total_frames <= 0:
        return [(0.0, 0.0)] * len(word_specs)
    frame_spans: list[tuple[int, int] | None] = []
    for spec_start, spec_count in word_specs:
        if spec_count <= 0:
            frame_spans.append(None)
            continue
        indices = [
            token_spans[i]
            for i in range(spec_start, spec_start + spec_count)
            if i < len(token_spans)
        ]
        if not indices:
            frame_spans.append(None)
            continue
        frame_spans.append((indices[0][0], indices[-1][1]))
    known_starts = [span[0] if span is not None else None for span in frame_spans]
    result: list[tuple[float, float]] = []
    previous_end = 0
    for index, span in enumerate(frame_spans):
        if span is not None:
            result.append((span[0] / total_frames, span[1] / total_frames))
            previous_end = span[1]
            continue
        next_start = total_frames
        for later in known_starts[index + 1 :]:
            if later is not None:
                next_start = later
                break
        end_frame = max(previous_end, next_start)
        result.append(
            (
                previous_end / total_frames,
                end_frame / total_frames,
            )
        )
        previous_end = end_frame
    return result


def _even_spans(word_count: int) -> list[tuple[float, float]]:
    if word_count <= 0:
        return []
    return [(index / word_count, (index + 1) / word_count) for index in range(word_count)]


def _resolve_device(device: str) -> str:
    if device != "auto":
        return device
    if importlib.util.find_spec("torch") is None:
        return "cpu"
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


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
            key: (value.to(device) if callable(getattr(value, "to", None)) else value)
            for key, value in inputs.items()
        }
    return inputs


class _CtcWordAligner:
    def __init__(self, model_id: str, *, device: str = "auto") -> None:
        import torch
        from transformers import (
            AutoModelForCTC,
            Wav2Vec2CTCTokenizer,
            Wav2Vec2FeatureExtractor,
            Wav2Vec2Processor,
        )

        self.torch = torch
        self.device_used = _resolve_device(device)
        self.device = torch.device(self.device_used)
        feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(model_id)
        tokenizer = Wav2Vec2CTCTokenizer.from_pretrained(model_id)
        self.processor = Wav2Vec2Processor(
            feature_extractor=feature_extractor,
            tokenizer=tokenizer,
        )
        self.model = AutoModelForCTC.from_pretrained(model_id)
        try:
            self.model = self.model.to(self.device)
        except Exception:
            self.model = self.model.to("cpu")
            self.device = torch.device("cpu")
            self.device_used = "cpu"
        self.model.eval()
        self._sync_device_used()

    def _sync_device_used(self) -> None:
        parameters = getattr(self.model, "parameters", None)
        if not callable(parameters):
            return
        try:
            first = next(iter(parameters()), None)
        except Exception:
            return
        actual = getattr(first, "device", None)
        if actual is not None:
            self.device = actual
            self.device_used = str(actual)

    def _infer_log_probs(self, audio: np.ndarray, sample_rate: int) -> Any:
        torch = self.torch
        inputs = self.processor(
            audio,
            sampling_rate=sample_rate,
            return_tensors="pt",
            padding=True,
        )
        inputs = _move_inputs_to_device(inputs, self.device)

        def _forward() -> Any:
            logits = self.model(**inputs).logits[0]
            return torch.log_softmax(logits, dim=-1).cpu().numpy()

        inference_factory = getattr(torch, "inference_mode", None)
        if callable(inference_factory):
            try:
                context = inference_factory()
            except (AttributeError, TypeError, NotImplementedError):
                context = None
            if context is not None and hasattr(context, "__enter__"):
                try:
                    with context:
                        return _forward()
                except (AttributeError, TypeError, NotImplementedError):
                    pass
        with torch.no_grad():
            return _forward()

    def align_words(
        self,
        audio: np.ndarray,
        sample_rate: int,
        words: Sequence[str],
    ) -> list[tuple[float, float]]:
        duration = len(audio) / sample_rate if sample_rate > 0 else 0.0
        if not words or duration <= 0:
            return [(0.0, 0.0)] * len(words)
        tokenizer = self.processor.tokenizer
        vocab = tokenizer.get_vocab()
        blank_raw = getattr(tokenizer, "pad_token_id", None)
        blank_id = int(blank_raw) if blank_raw is not None else int(vocab.get("[pad]", 0))
        token_ids, word_specs = _ctc_tokens_for_words(words, vocab, blank_id)
        if not token_ids:
            return [(start * duration, end * duration) for start, end in _even_spans(len(words))]
        try:
            log_probs = self._infer_log_probs(audio, sample_rate)
        except RuntimeError as exc:
            if "out of memory" not in str(exc).lower():
                raise
            if self.device_used == "cpu":
                raise
            self.model = self.model.to("cpu")
            self.device = self.torch.device("cpu")
            self.device_used = "cpu"
            log_probs = self._infer_log_probs(audio, sample_rate)
        token_spans = _viterbi_align_tokens(
            np.asarray(log_probs, dtype=np.float64),
            token_ids,
            blank_id,
        )
        shape_frames = int(np.asarray(log_probs).shape[0])
        total_frames = (
            max((end for _start, end in token_spans), default=shape_frames) or shape_frames
        )
        if not token_spans or total_frames <= 0:
            relative = _even_spans(len(words))
        else:
            relative = _aggregate_word_spans(
                token_spans,
                word_specs,
                total_frames,
            )
        return [(start * duration, end * duration) for start, end in relative]


_ALIGNER_MODEL_CACHE: dict[tuple[str, str], Any] = {}
_ALIGNER_MODEL_CACHE_LOCK = threading.Lock()


def clear_aligner_model_cache() -> None:
    """Clear the process-wide CTC aligner model instance cache."""
    with _ALIGNER_MODEL_CACHE_LOCK:
        _ALIGNER_MODEL_CACHE.clear()


def _load_default_aligner(
    model_id: str,
    *,
    device: str,
) -> _CtcWordAligner:
    key = (str(model_id), str(device))
    with _ALIGNER_MODEL_CACHE_LOCK:
        cached = _ALIGNER_MODEL_CACHE.get(key)
    if cached is not None:
        return cached
    aligner = _CtcWordAligner(model_id, device=device)
    with _ALIGNER_MODEL_CACHE_LOCK:
        existing = _ALIGNER_MODEL_CACHE.get(key)
        if existing is not None:
            return existing
        _ALIGNER_MODEL_CACHE[key] = aligner
    return aligner


def _read_wav_pcm16_window(
    wav_path: Path,
    *,
    start_sec: float,
    duration_sec: float,
) -> tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as reader:
        sample_rate = int(reader.getframerate())
        channels = int(reader.getnchannels())
        sample_width = int(reader.getsampwidth())
        total_frames = int(reader.getnframes())
        if sample_rate <= 0 or channels <= 0 or sample_width != 2:
            return np.zeros(0, dtype=np.float32), sample_rate
        start_frame = max(0, int(round(max(0.0, start_sec) * sample_rate)))
        if start_frame > total_frames:
            start_frame = total_frames
        want = max(0, int(round(max(0.0, duration_sec) * sample_rate)))
        reader.setpos(start_frame)
        raw = reader.readframes(min(want, total_frames - start_frame))
    values = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1 and values.size:
        values = values.reshape(-1, channels)[:, 0]
    return values, sample_rate


def _extract_window(
    source: Path,
    start_sec: float,
    end_sec: float,
    output: Path,
) -> None:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{max(0.0, start_sec):.6f}",
            "-i",
            str(source),
            "-t",
            f"{max(0.0, end_sec - start_sec):.6f}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(output),
        ],
        timeout=120.0,
        stage="captions_aligner_wav",
    )


def _aligned_sentence(
    sentence: EditedSentence,
    spans: Sequence[tuple[float, float]],
    *,
    window_start: float,
    window_duration: float,
    edited_duration_sec: float,
) -> EditedSentence:
    offset = sentence.edited_start_sec - sentence.source_start_sec
    words: list[EditedWord] = []
    previous_end = 0.0
    for index, word in enumerate(sentence.words):
        if index < len(spans):
            span_start, span_end = spans[index]
        else:
            span_start, span_end = 0.0, 0.0
        span_start = min(max(0.0, span_start), window_duration)
        span_end = min(max(span_start, span_end), window_duration)
        source_start = window_start + span_start
        source_end = window_start + span_end
        if index == len(sentence.words) - 1:
            source_end = min(source_end, sentence.source_end_sec + 0.04)
            source_start = min(source_start, source_end)
            source_end = max(source_end, source_start)
        edited_start = max(
            previous_end,
            min(max(0.0, source_start + offset), edited_duration_sec),
        )
        edited_end = min(
            edited_duration_sec,
            max(edited_start, source_end + offset),
        )
        if edited_end <= edited_start:
            edited_end = min(
                edited_duration_sec,
                edited_start + 0.01,
            )
        words.append(
            word.model_copy(
                update={
                    "edited_start_sec": round(edited_start, 6),
                    "edited_end_sec": round(edited_end, 6),
                    "source_start_sec": round(source_start, 6),
                    "source_end_sec": round(source_end, 6),
                }
            )
        )
        previous_end = edited_end
    if not words:
        return sentence
    return sentence.model_copy(
        update={
            "edited_start_sec": words[0].edited_start_sec,
            "edited_end_sec": words[-1].edited_end_sec,
            "source_start_sec": words[0].source_start_sec,
            "source_end_sec": words[-1].source_end_sec,
            "words": words,
        }
    )


def _cache_key(
    model_id: str,
    sentence: EditedSentence,
) -> str:
    text = " ".join(word.word for word in sentence.words)
    payload = json.dumps(
        [
            model_id,
            round(sentence.source_start_sec, 3),
            round(sentence.source_end_sec, 3),
            text,
        ],
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_cache(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_cache(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _default_cache_dir() -> Path:
    return Path(tempfile.gettempdir()) / "vf_captions_aligner_cache"


CUT_MATCH_TOLERANCE_SEC = 1.0
CUT_SAMPLE_RATE = 48000


def _cut_word_key(text: str) -> str:
    folded = _fold_text(text.strip())
    return re.sub(r"^[^\w]+|[^\w]+$", "", folded, flags=re.UNICODE)


def _load_cut_aligned_words(
    path: Path | None,
) -> tuple[list[tuple[str, float, float]], str | None]:
    """Load vf-cut ``aligned_words.json`` entries as (key, start, end).

    Returns ``(pool, status)`` where status is a reuse_reason for the
    empty-pool cases (not found / invalid JSON); tolerant by contract:
    normal CTC alignment proceeds untouched on an empty pool.
    """
    if path is None:
        return [], "cut_aligned_words_not_found"
    candidate = Path(path).expanduser()
    if not candidate.is_file():
        return [], "cut_aligned_words_not_found"
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return [], "invalid_cut_cache_json"
    if not isinstance(payload, dict):
        return [], "invalid_cut_cache_json"
    entries = payload.get("entries")
    if not isinstance(entries, dict):
        if isinstance(payload.get("version"), str) and not any(
            isinstance(value, list) for value in payload.values()
        ):
            return [], "invalid_cut_cache_json"
        entries = payload
    pool: list[tuple[str, float, float]] = []
    for value in entries.values():
        if isinstance(value, dict) and isinstance(value.get("entries"), list):
            value = value["entries"]
        if not isinstance(value, list):
            continue
        for item in value:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            start = item.get("start_sample")
            end = item.get("end_sample")
            if (
                isinstance(start, (int, float))
                and not isinstance(start, bool)
                and isinstance(end, (int, float))
                and not isinstance(end, bool)
            ):
                start_sec = float(start) / CUT_SAMPLE_RATE
                end_sec = float(end) / CUT_SAMPLE_RATE
            else:
                # Short-relative format written by vf-shorts:
                # edited_start_sec/edited_end_sec in seconds.
                es = item.get("edited_start_sec")
                ee = item.get("edited_end_sec")
                if (
                    isinstance(es, bool)
                    or isinstance(ee, bool)
                    or not isinstance(es, (int, float))
                    or not isinstance(ee, (int, float))
                ):
                    continue
                start_sec = float(es)
                end_sec = float(ee)
            if end_sec <= start_sec or start_sec < 0:
                continue
            pool.append((_cut_word_key(text), start_sec, end_sec))
    pool.sort(key=lambda item: (item[1], item[2], item[0]))
    return pool, None


def _cut_reuse_spans(
    sentence: EditedSentence,
    pool: Sequence[tuple[str, float, float]],
    used: set[int],
    window_start: float,
    index_cache: dict[int, dict[tuple[str, ...], list[int]]] | None = None,
) -> list[tuple[float, float]] | None:
    """Spans (relative to ``window_start``) when every word matches."""
    spans: list[tuple[float, float]] = []
    chosen: list[int] = []
    taken: set[int] = set()
    for word in sentence.words:
        key = _cut_word_key(word.word)
        best_index: int | None = None
        best_cost = CUT_MATCH_TOLERANCE_SEC * 2 + 1.0
        for pool_index, (pool_key, start, end) in enumerate(pool):
            if pool_index in used or pool_index in taken:
                continue
            if pool_key != key:
                continue
            start_diff = abs(start - word.source_start_sec)
            end_diff = abs(end - word.source_end_sec)
            if start_diff > CUT_MATCH_TOLERANCE_SEC or end_diff > CUT_MATCH_TOLERANCE_SEC:
                continue
            cost = start_diff + end_diff
            if cost < best_cost:
                best_cost = cost
                best_index = pool_index
        if best_index is None:
            return _textual_reuse_spans(sentence, pool, used, window_start, index_cache)
        taken.add(best_index)
        chosen.append(best_index)
        _key, start, end = pool[best_index]
        spans.append((start - window_start, end - window_start))
    used.update(chosen)
    return spans


def _textual_reuse_spans(
    sentence: EditedSentence,
    pool: Sequence[tuple[str, float, float]],
    used: set[int],
    window_start: float,
    index_cache: dict[int, dict[tuple[str, ...], list[int]]] | None = None,
) -> list[tuple[float, float]] | None:
    """Sentence-level reuse by normalized token sequence.

    Covers cache entries whose source clock no longer matches the
    sentence (trim/excision/shorts): an exact contiguous run is
    preferred (closest in time wins); otherwise a fuzzy run
    (``SequenceMatcher >= 0.85`` within +/-15 s, or any position
    when the sentence has >= 4 words and its run is unique in the
    pool) is accepted. Spans are delta-shifted onto the sentence
    source clock so the caller maps them to edited time.
    """
    keys = [_cut_word_key(word.word) for word in sentence.words]
    count = len(keys)
    if count == 0 or len(pool) < count:
        return None
    pool_keys = [entry[0] for entry in pool]

    def is_free(start: int) -> bool:
        return all(start + offset not in used for offset in range(count))

    if index_cache is not None:
        by_window = index_cache.get(count)
        if by_window is None:
            by_window = {}
            for start in range(len(pool) - count + 1):
                window = tuple(pool_keys[start : start + count])
                by_window.setdefault(window, []).append(start)
            index_cache[count] = by_window
        exact_runs = [start for start in by_window.get(tuple(keys), []) if is_free(start)]
    else:
        exact_runs = [
            start
            for start in range(len(pool) - count + 1)
            if pool_keys[start : start + count] == keys and is_free(start)
        ]
    chosen: int | None = None
    if exact_runs:
        chosen = min(
            exact_runs,
            key=lambda start: abs(pool[start][1] - sentence.source_start_sec),
        )
    else:
        occurrences = sum(
            1 for start in range(len(pool) - count + 1) if pool_keys[start : start + count] == keys
        )
        unique_long = count >= 4 and occurrences == 1
        best_ratio = 0.0
        best_distance = 0.0
        for start in range(len(pool) - count + 1):
            if not is_free(start):
                continue
            distance = abs(pool[start][1] - sentence.source_start_sec)
            if distance > 15.0 and not unique_long:
                continue
            ratio = SequenceMatcher(None, keys, pool_keys[start : start + count]).ratio()
            if ratio >= 0.85 and (
                ratio > best_ratio or (ratio == best_ratio and distance < best_distance)
            ):
                best_ratio = ratio
                best_distance = distance
                chosen = start
    if chosen is None:
        return None
    shift = sentence.words[0].source_start_sec - pool[chosen][1]
    spans = [
        (
            pool[chosen + offset][1] + shift - window_start,
            pool[chosen + offset][2] + shift - window_start,
        )
        for offset in range(count)
    ]
    used.update(range(chosen, chosen + count))
    return spans


def _clamp_words_to_speech_end(
    words: Sequence[EditedWord],
    audio_16k: Any,
    sample_rate: int = 16000,
    *,
    min_word_sec: float = 0.06,
    release_sec: float = 0.05,
    window_start_sec: float = 0.0,
) -> list[EditedWord]:
    """Recede word ends that live in trailing silence (RMS 10 ms bins).

    Targets the sentence-final word and any word longer than 0.9 s:
    when the tail of the word span is continuous silence
    (``>= 120 ms`` at or below ``floor + 8 dB``), the end moves back
    to the last active bin plus ``release_sec`` (never more than
    0.15 s past the acoustic end). Silent/missing audio keeps the
    original timings untouched.
    """
    result = list(words)
    if not result:
        return result
    try:
        audio = np.asarray(audio_16k, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        return result
    if audio.size == 0 or sample_rate <= 0:
        return result
    bin_len = max(1, int(round(sample_rate * 0.010)))
    usable = (audio.size // bin_len) * bin_len
    if usable <= 0:
        return result
    frames = audio[:usable].reshape(-1, bin_len)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0)
    floor_db = float(np.percentile(db, 10))
    threshold_db = floor_db + 8.0
    bin_sec = bin_len / float(sample_rate)
    targets = {len(result) - 1}
    for index, word in enumerate(result):
        if word.source_end_sec - word.source_start_sec > 0.9:
            targets.add(index)
    for index in sorted(targets):
        word = result[index]
        start_rel = word.source_start_sec - window_start_sec
        end_rel = word.source_end_sec - window_start_sec
        if end_rel <= 0:
            continue
        first_bin = max(0, int(math.floor(start_rel / bin_sec)))
        end_bin = min(len(db), int(math.ceil(end_rel / bin_sec)))
        if end_bin - first_bin < 1:
            continue
        tail_bins = 0
        cursor = end_bin - 1
        while cursor >= first_bin and db[cursor] <= threshold_db:
            tail_bins += 1
            cursor -= 1
        if tail_bins < 12:
            continue
        last_active = cursor
        if last_active < first_bin:
            continue
        active_end_rel = (last_active + 1) * bin_sec
        new_end_rel = min(
            active_end_rel + release_sec,
            active_end_rel + 0.15,
            end_rel,
        )
        new_source_end = window_start_sec + new_end_rel
        new_source_end = max(
            new_source_end,
            word.source_start_sec + min_word_sec,
        )
        if new_source_end >= word.source_end_sec:
            continue
        delta = word.source_end_sec - new_source_end
        new_edited_end = max(
            word.edited_start_sec + min_word_sec,
            word.edited_end_sec - delta,
        )
        result[index] = word.model_copy(
            update={
                "edited_end_sec": round(new_edited_end, 6),
                "source_end_sec": round(new_source_end, 6),
            }
        )
    return result


def clamp_chunks_to_edited_audio(
    chunks: Sequence[CaptionChunk],
    audio_16k: Any,
    sample_rate: int = 16000,
    *,
    tail_linger_sec: float = 0.14,
    envelope_db: Sequence[float] | None = None,
) -> tuple[list[CaptionChunk], int]:
    """Pull chunk words out of trailing silence (edited clock).

    Covers the last word of every chunk (linger-capped) and any
    internal word longer than 0.75 s (receded to last active bin
    + 0.10 s). Returns ``(chunks, clamped_chunk_count)``. Uniform
    audio (silence or steady tone) leaves timings untouched.
    """
    result = list(chunks)
    if not result:
        return result, 0
    if envelope_db is not None:
        db = np.asarray(envelope_db, dtype=np.float64).reshape(-1)
        if db.size == 0:
            return result, 0
        bin_sec = 0.010
    else:
        try:
            audio = np.asarray(audio_16k, dtype=np.float64).reshape(-1)
        except (TypeError, ValueError):
            return result, 0
        if audio.size == 0 or sample_rate <= 0:
            return result, 0
        bin_len = max(1, int(round(sample_rate * 0.010)))
        usable = (audio.size // bin_len) * bin_len
        if usable <= 0:
            return result, 0
        frames = audio[:usable].reshape(-1, bin_len)
        rms = np.sqrt(np.mean(frames * frames, axis=1))
        db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0)
        bin_sec = bin_len / float(sample_rate)
    floor_db = float(np.percentile(db, 10))
    threshold_db = floor_db + 8.0
    linger = min(float(tail_linger_sec), 0.14)
    clamped_chunks = 0
    for chunk in result:
        if not chunk.words:
            continue
        chunk_clamped = False
        for index, word in enumerate(chunk.words):
            is_last = index == len(chunk.words) - 1
            duration = word.end_sec - word.start_sec
            if duration <= 0.08:
                continue
            if not is_last and duration <= 0.75:
                continue
            first_bin = max(0, int(math.floor(word.start_sec / bin_sec)))
            end_bin = min(len(db), int(math.ceil(word.end_sec / bin_sec)))
            if end_bin - first_bin < 1:
                continue
            tail_bins = 0
            cursor = end_bin - 1
            while cursor >= first_bin and db[cursor] <= threshold_db:
                tail_bins += 1
                cursor -= 1
            if tail_bins < 10 or cursor < first_bin:
                continue
            last_active_end = (cursor + 1) * bin_sec
            release = linger if is_last else 0.10
            new_end = min(
                word.end_sec,
                max(word.start_sec + 0.08, last_active_end + release),
            )
            if new_end >= word.end_sec:
                continue
            word.end_sec = round(new_end, 6)
            chunk_clamped = True
            if is_last:
                chunk.end_sec = round(
                    max(
                        word.start_sec + 0.08,
                        min(chunk.end_sec, new_end),
                    ),
                    6,
                )
        if chunk_clamped:
            clamped_chunks += 1
    return result, clamped_chunks


def _cache_entry_spans(entry: Any) -> list[tuple[float, float]] | None:
    if not isinstance(entry, dict):
        return None
    raw_spans = entry.get("spans")
    if not isinstance(raw_spans, list):
        return None
    try:
        return [(float(pair[0]), float(pair[1])) for pair in raw_spans]
    except (TypeError, ValueError, IndexError):
        return None


def align_transcript_ranges(
    transcript: EditedTranscript,
    source_video: Path,
    ranges: Sequence[tuple[float, float]],
    *,
    mode: AlignMode = "off",
    device: str = "auto",
    model_loader: Callable[..., Any] | None = None,
    cache_dir: Path | None = None,
    cut_aligned_words_path: Path | None = None,
    work_dir: Path | None = None,
    timeout_sec: float | None = None,
) -> tuple[EditedTranscript, dict[str, Any]]:
    """Optionally align selected sentences against the source video with CTC.

    A custom ``model_loader`` must return an object exposing
    ``align_words(audio, sample_rate, words)`` returning spans in seconds
    relative to the extracted audio window. When
    ``cut_aligned_words_path`` points at a vf-cut
    ``aligned_words.json``, sentences whose words all match cached
    48 kHz timings (normalized text, ±0.5 s) are reused directly and
    skip the CTC forward pass; ``reused_cut_alignments`` counts them.
    """
    if mode == "off":
        return transcript, {
            "applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "reuse_reason": "off",
            "reason": "off",
        }
    windows = list(ranges) or [(0.0, transcript.edited_duration_sec)]
    sentences = [sentence.model_copy(deep=True) for sentence in transcript.sentences]
    pool, pool_status = _load_cut_aligned_words(cut_aligned_words_path)
    pool_reuse_reason = pool_status or (
        "no_overlapping_sentences_in_cut_cache" if pool else "cut_aligned_words_not_found"
    )
    reused_spans: dict[int, list[tuple[float, float]]] = {}
    pool_index_cache: dict[int, dict[tuple[str, ...], list[int]]] = {}
    used_pool: set[int] = set()
    intersecting: list[int] = []
    embedded_ctc: set[int] = set()
    for index, sentence in enumerate(transcript.sentences):
        if not sentence.words or not _sentence_intersects(sentence, windows):
            continue
        intersecting.append(index)
        if all(getattr(word, "timing_source", "whisper") == "ctc" for word in sentence.words):
            embedded_ctc.add(index)
            continue
        window_start = max(
            0.0,
            sentence.source_start_sec - ALIGNER_PAD_SEC,
        )
        spans = _cut_reuse_spans(sentence, pool, used_pool, window_start, pool_index_cache)
        if spans is not None:
            reused_spans[index] = spans

    def _apply_reused() -> EditedTranscript:
        for reused_index, spans in reused_spans.items():
            original = transcript.sentences[reused_index]
            reused_window_start = max(
                0.0,
                original.source_start_sec - ALIGNER_PAD_SEC,
            )
            sentences[reused_index] = _aligned_sentence(
                original,
                spans,
                window_start=reused_window_start,
                window_duration=(
                    original.source_end_sec
                    + ALIGNER_PAD_SEC
                    - reused_window_start
                ),
                edited_duration_sec=transcript.edited_duration_sec,
            )
        return transcript.model_copy(update={"sentences": sentences})

    if intersecting and embedded_ctc == set(intersecting):
        return transcript.model_copy(update={"sentences": sentences}), {
            "applied": True,
            "aligned_sentences": len(intersecting),
            "reused_cut_alignments": len(intersecting),
            "reuse_reason": "ok",
            "reason": "reused_cut_alignments",
            "device_used": "embedded_ctc",
        }
    total_reused = len(reused_spans) + len(embedded_ctc)
    if pool and reused_spans and total_reused < len(intersecting):
        pool_reuse_reason = "cut_cache_only_covers_trimmed_clips"
    if pool and intersecting and total_reused == len(intersecting):
        return _apply_reused(), {
            "applied": True,
            "aligned_sentences": len(intersecting),
            "reused_cut_alignments": total_reused,
            "reuse_reason": "ok",
            "reason": "reused_cut_alignments",
            "device_used": "cut_cache",
        }

    resolved_cache_dir = (
        Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    )
    cache_path = resolved_cache_dir / CACHE_FILENAME
    cache = _load_cache(cache_path)
    cached_spans: dict[int, list[tuple[float, float]]] = {}
    forward_indexes: list[int] = []
    for index in intersecting:
        if index in embedded_ctc or index in reused_spans:
            continue
        sentence = transcript.sentences[index]
        key = _cache_key(MODEL_ID, sentence)
        spans = _cache_entry_spans(cache.get(key))
        if spans is not None:
            cached_spans[index] = spans
        else:
            forward_indexes.append(index)

    def _apply_non_forward() -> EditedTranscript:
        updated = _apply_reused()
        for cached_index, spans in cached_spans.items():
            original = transcript.sentences[cached_index]
            cached_window_start = max(
                0.0,
                original.source_start_sec - ALIGNER_PAD_SEC,
            )
            sentences[cached_index] = _aligned_sentence(
                original,
                spans,
                window_start=cached_window_start,
                window_duration=(
                    original.source_end_sec
                    + ALIGNER_PAD_SEC
                    - cached_window_start
                ),
                edited_duration_sec=transcript.edited_duration_sec,
            )
        return updated.model_copy(update={"sentences": sentences})

    def _clamp_sentence(
        sentence: EditedSentence,
        audio: Any,
        sample_rate: int,
        window_start: float,
    ) -> EditedSentence:
        clamped = _clamp_words_to_speech_end(
            sentence.words,
            audio,
            sample_rate,
            window_start_sec=window_start,
        )
        if not clamped or clamped == sentence.words:
            return sentence
        return sentence.model_copy(
            update={
                "words": clamped,
                "edited_end_sec": clamped[-1].edited_end_sec,
                "source_end_sec": clamped[-1].source_end_sec,
            }
        )

    if not forward_indexes:
        if cached_spans:
            return _apply_non_forward(), {
                "applied": True,
                "aligned_sentences": len(intersecting),
                "reused_cut_alignments": total_reused,
                "reuse_reason": pool_reuse_reason,
                "reason": "ok",
                "device_used": "cache",
            }
        return transcript, {
            "applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "reuse_reason": pool_reuse_reason,
            "reason": "no_aligned_sentences",
        }

    source = Path(source_video).expanduser()
    if not source.is_file():
        if mode == "ctc":
            raise FileNotFoundError("video_not_found")
        if reused_spans or embedded_ctc or cached_spans:
            aligned_non_forward = len(reused_spans) + len(embedded_ctc) + len(cached_spans)
            return _apply_non_forward(), {
                "applied": True,
                "aligned_sentences": aligned_non_forward,
                "reused_cut_alignments": total_reused,
                "reuse_reason": pool_reuse_reason,
                "reason": "reused_cut_alignments",
                "device_used": "cut_cache" if total_reused else "cache",
            }
        return transcript, {
            "applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "reuse_reason": pool_reuse_reason,
            "reason": "video_not_found",
        }
    if model_loader is None and not _dependencies_available():
        if mode == "auto" and (reused_spans or embedded_ctc or cached_spans):
            aligned_non_forward = len(reused_spans) + len(embedded_ctc) + len(cached_spans)
            return _apply_non_forward(), {
                "applied": True,
                "aligned_sentences": aligned_non_forward,
                "reused_cut_alignments": total_reused,
                "reuse_reason": pool_reuse_reason,
                "reason": "reused_cut_alignments",
                "device_used": "cut_cache" if total_reused else "cache",
            }
        if mode == "ctc":
            raise RuntimeError("aligner_unavailable")
        return transcript, {
            "applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "reuse_reason": pool_reuse_reason,
            "reason": "optional_dependency_missing",
        }

    aligner = (
        model_loader(MODEL_ID, device=device)
        if model_loader is not None
        else _load_default_aligner(MODEL_ID, device=device)
    )
    if not hasattr(aligner, "align_words"):
        raise RuntimeError("aligner_unavailable")
    device_used = str(getattr(aligner, "device_used", "cpu"))

    progress_dir = Path(work_dir) if work_dir is not None else resolved_cache_dir
    task_progress = TaskProgress(progress_dir, "ctc_align", len(intersecting))
    align_deadline = time.monotonic() + (
        float(timeout_sec) if timeout_sec is not None else compute_task_timeout(len(intersecting))
    )
    processed = 0
    aligned = 0
    reused_applied = 0
    cache_dirty = False
    forward_windows: dict[int, tuple[float, float]] = {}
    for index in forward_indexes:
        sentence = transcript.sentences[index]
        window_start = max(0.0, sentence.source_start_sec - ALIGNER_PAD_SEC)
        window_end = sentence.source_end_sec + ALIGNER_PAD_SEC
        if window_end - window_start > 0:
            forward_windows[index] = (window_start, window_end)
    shared_wav: Path | None = None
    shared_span_start = 0.0
    try:
        if forward_windows:
            span_start = min(window[0] for window in forward_windows.values())
            span_end = max(window[1] for window in forward_windows.values())
            if len(forward_windows) >= 2:
                shared_span_start = span_start
                extract_start = span_start
                extract_end = span_end
            else:
                lone_index = next(iter(forward_windows))
                extract_start, extract_end = forward_windows[lone_index]
                shared_span_start = extract_start
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
                shared_wav = Path(handle.name)
            _extract_window(source, extract_start, extract_end, shared_wav)
        for index, sentence in enumerate(transcript.sentences):
            if not sentence.words or not _sentence_intersects(sentence, windows):
                continue
            if time.monotonic() > align_deadline:
                raise TimeoutError("ctc_align_timeout")
            window_start = max(
                0.0,
                sentence.source_start_sec - ALIGNER_PAD_SEC,
            )
            window_end = sentence.source_end_sec + ALIGNER_PAD_SEC
            duration = window_end - window_start
            if duration <= 0:
                continue
            if index in embedded_ctc:
                aligned += 1
                reused_applied += 1
                processed += 1
                task_progress.update(processed, "ctc_align")
                continue
            reused = reused_spans.get(index)
            if reused is not None:
                sentences[index] = _aligned_sentence(
                    sentence,
                    reused,
                    window_start=window_start,
                    window_duration=duration,
                    edited_duration_sec=transcript.edited_duration_sec,
                )
                aligned += 1
                reused_applied += 1
                processed += 1
                task_progress.update(processed, "ctc_align")
                continue
            cached = cached_spans.get(index)
            if cached is not None:
                sentences[index] = _aligned_sentence(
                    sentence,
                    cached,
                    window_start=window_start,
                    window_duration=duration,
                    edited_duration_sec=transcript.edited_duration_sec,
                )
                aligned += 1
                processed += 1
                task_progress.update(processed, "ctc_align")
                continue
            if shared_wav is None or index not in forward_windows:
                continue
            audio, sample_rate = _read_wav_pcm16_window(
                shared_wav,
                start_sec=max(0.0, window_start - shared_span_start),
                duration_sec=duration,
            )
            spans = aligner.align_words(
                audio,
                sample_rate,
                [word.word for word in sentence.words],
            )
            key = _cache_key(MODEL_ID, sentence)
            cache[key] = {
                "spans": [[start, end] for start, end in spans],
                "window_start": window_start,
                "window_duration": duration,
            }
            cache_dirty = True
            sentences[index] = _aligned_sentence(
                sentence,
                spans,
                window_start=window_start,
                window_duration=duration,
                edited_duration_sec=transcript.edited_duration_sec,
            )
            sentences[index] = _clamp_sentence(
                sentences[index],
                audio,
                sample_rate,
                window_start,
            )
            aligned += 1
            processed += 1
            task_progress.update(processed, "ctc_align")
    finally:
        if shared_wav is not None:
            shared_wav.unlink(missing_ok=True)
    if cache_dirty:
        _write_cache(cache_path, cache)
    if aligned == 0:
        return transcript, {
            "applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "reuse_reason": pool_reuse_reason,
            "reason": "no_aligned_sentences",
            "device_used": device_used,
        }
    task_progress.done("ok")
    updated = transcript.model_copy(update={"sentences": sentences})
    return updated, {
        "applied": True,
        "aligned_sentences": aligned,
        "reused_cut_alignments": reused_applied,
        "reuse_reason": (
            "ok" if reused_applied == len(intersecting) and reused_applied else pool_reuse_reason
        ),
        "reason": "ok",
        "device_used": device_used,
    }
