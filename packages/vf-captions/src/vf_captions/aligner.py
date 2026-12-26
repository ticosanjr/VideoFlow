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
import wave
from bisect import bisect_left, bisect_right
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from difflib import SequenceMatcher
from operator import itemgetter
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
)
from vf_core.ctc_utils import (
    ctc_char_id as _ctc_char_id,
)
from vf_core.ctc_utils import (
    fold_text_for_ctc as _fold_text,
)
from vf_core.ctc_utils import (
    normalize_word_for_ctc as _normalize_word_for_ctc,
)
from vf_core.ctc_utils import release_cuda_cache
from vf_core.ctc_utils import (
    viterbi_align_tokens as _viterbi_align_tokens,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.progress import TaskProgress, compute_task_timeout

from .models import CaptionChunk

MODEL_ID = "lgris/wav2vec2-large-xlsr-open-brazilian-portuguese-v2"
ALIGNER_PAD_SEC = 0.15
DELIMITER = "|"
CACHE_FILENAME = "aligned_captions_cache.json"
AlignMode = Literal["off", "auto", "ctc"]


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
        except (ImportError, OSError, RuntimeError):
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


def _is_cuda_oom_error(error: BaseException) -> bool:
    if "outofmemory" in type(error).__name__.lower():
        return True
    if not isinstance(error, RuntimeError):
        return False
    text = str(error).lower()
    return "out of memory" in text or "cuda" in text or "oom" in text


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

    def _device_is_cuda(self) -> bool:
        candidates = (
            getattr(self, "device_used", ""),
            getattr(getattr(self, "device", None), "type", ""),
            getattr(self, "device", ""),
        )
        return any(str(item).lower().startswith("cuda") for item in candidates)

    def _move_model_to_cpu(self) -> bool:
        move = getattr(self.model, "to", None)
        if not callable(move):
            self.device = "cpu"
            self.device_used = "cpu"
            return True
        try:
            moved = move("cpu")
        except (AttributeError, OSError, RuntimeError, TypeError):
            return False
        if moved is not None:
            self.model = moved
        device_factory = getattr(self.torch, "device", None)
        if callable(device_factory):
            try:
                self.device = device_factory("cpu")
            except (AttributeError, RuntimeError, TypeError):
                self.device = "cpu"
        else:
            self.device = "cpu"
        self.device_used = "cpu"
        return True

    def _forward_log_probs(
        self,
        audio: np.ndarray,
        sample_rate: int,
        device: Any,
    ) -> Any:
        torch = self.torch
        inputs = self.processor(
            audio,
            sampling_rate=sample_rate,
            return_tensors="pt",
            padding=True,
        )
        inputs = _move_inputs_to_device(inputs, device)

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

    def _infer_log_probs(self, audio: np.ndarray, sample_rate: int) -> Any:
        try:
            return self._forward_log_probs(audio, sample_rate, self.device)
        except Exception as exc:
            if not _is_cuda_oom_error(exc) or not self._device_is_cuda():
                raise
            release_cuda_cache()
            if not self._move_model_to_cpu():
                raise
            return self._forward_log_probs(audio, sample_rate, self.device)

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
    *,
    timeout_sec: float = 120.0,
) -> None:
    timeout_value = float(timeout_sec)
    if not math.isfinite(timeout_value) or timeout_value <= 0.0:
        raise ValueError("invalid_align_timeout")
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
        timeout=timeout_value,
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


def _source_cache_signature(
    source_video: Path | None,
    transcript: EditedTranscript,
) -> str:
    if source_video is not None:
        try:
            resolved = Path(source_video).expanduser().resolve()
            stat = resolved.stat()
            return f"{resolved}|{stat.st_size}|{stat.st_mtime_ns}"
        except OSError:
            pass
    return str(getattr(transcript, "source_video", "") or "")


def _cache_key(
    model_id: str,
    sentence: EditedSentence,
    source_sig: str = "",
) -> str:
    text = " ".join(word.word for word in sentence.words)
    payload = json.dumps(
        [
            model_id,
            round(sentence.source_start_sec, 3),
            round(sentence.source_end_sec, 3),
            text,
            source_sig,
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


_CACHE_FILE_LOCK = threading.Lock()


def _write_cache(path: Path, payload: dict[str, Any]) -> None:
    with _CACHE_FILE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = _load_cache(path)
        merged = {**existing, **payload}
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_text(
                json.dumps(merged, ensure_ascii=False, indent=2) + "\n",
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
    raw_entries = payload.get("entries")
    raw_values: list[Any] = []
    if isinstance(raw_entries, dict):
        raw_values.extend(raw_entries.values())
    elif isinstance(raw_entries, list):
        raw_values.append(raw_entries)
    elif isinstance(payload.get("words"), list):
        raw_values.append(payload["words"])
    else:
        if isinstance(payload.get("version"), str) and not any(
            isinstance(value, list) for value in payload.values()
        ):
            return [], "invalid_cut_cache_json"
        raw_values.extend(payload.values())
    raw_rate = payload.get("sample_rate")
    sample_rate = (
        float(raw_rate)
        if isinstance(raw_rate, (int, float))
        and not isinstance(raw_rate, bool)
        and math.isfinite(float(raw_rate))
        and float(raw_rate) > 0.0
        else float(CUT_SAMPLE_RATE)
    )
    pool: list[tuple[str, float, float]] = []
    for value in raw_values:
        if isinstance(value, dict) and isinstance(value.get("entries"), list):
            value = value["entries"]
        if isinstance(value, dict) and isinstance(value.get("words"), list):
            value = value["words"]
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
            if not (
                isinstance(start, (int, float))
                and not isinstance(start, bool)
                and isinstance(end, (int, float))
                and not isinstance(end, bool)
            ):
                start = item.get("acoustic_start_sample")
                end = item.get("acoustic_end_sample")
            if not (
                isinstance(start, (int, float))
                and not isinstance(start, bool)
                and isinstance(end, (int, float))
                and not isinstance(end, bool)
            ):
                start = item.get("phonetic_start_sample")
                end = item.get("phonetic_end_sample")
            if (
                isinstance(start, (int, float))
                and not isinstance(start, bool)
                and isinstance(end, (int, float))
                and not isinstance(end, bool)
            ):
                start_sec = float(start) / sample_rate
                end_sec = float(end) / sample_rate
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
            if (
                not math.isfinite(start_sec)
                or not math.isfinite(end_sec)
                or end_sec <= start_sec
                or start_sec < 0
            ):
                continue
            pool.append((_cut_word_key(text), start_sec, end_sec))
    pool.sort(key=lambda item: (item[1], item[2], item[0]))
    return pool, None


_POOL_INDEX_CACHE_MAX = 4
_POOL_INDEX_CACHE: OrderedDict[
    int,
    tuple[Sequence[tuple[str, float, float]], list[float], list[str]],
] = OrderedDict()
_POOL_INDEX_CACHE_LOCK = threading.Lock()


def _pool_index_for(
    pool: Sequence[tuple[str, float, float]],
) -> tuple[list[float], list[str]]:
    pool_id = id(pool)
    with _POOL_INDEX_CACHE_LOCK:
        cached = _POOL_INDEX_CACHE.get(pool_id)
        if cached is not None and cached[0] is pool:
            _POOL_INDEX_CACHE.move_to_end(pool_id)
            return cached[1], cached[2]
    starts = list(map(itemgetter(1), pool))
    keys = list(map(itemgetter(0), pool))
    with _POOL_INDEX_CACHE_LOCK:
        _POOL_INDEX_CACHE[pool_id] = (pool, starts, keys)
        _POOL_INDEX_CACHE.move_to_end(pool_id)
        while len(_POOL_INDEX_CACHE) > _POOL_INDEX_CACHE_MAX:
            _POOL_INDEX_CACHE.popitem(last=False)
    return starts, keys


def _matching_run_starts(
    pool_keys: list[str],
    keys: list[str],
) -> list[int]:
    count = len(keys)
    if count == 0 or len(pool_keys) < count:
        return []
    first = keys[0]
    limit = len(pool_keys) - count
    starts: list[int] = []
    search = 0
    while search <= limit:
        try:
            start = pool_keys.index(first, search, limit + 1)
        except ValueError:
            break
        if pool_keys[start : start + count] == keys:
            starts.append(start)
        search = start + 1
    return starts


def _cut_reuse_spans(
    sentence: EditedSentence,
    pool: Sequence[tuple[str, float, float]],
    used: set[int],
    window_start: float,
    index_cache: dict[int, dict[tuple[str, ...], list[int]]] | None = None,
    *,
    pool_starts: Sequence[float] | None = None,
    pool_keys: Sequence[str] | None = None,
) -> list[tuple[float, float]] | None:
    """Spans (relative to ``window_start``) when every word matches."""
    if pool_starts is None or pool_keys is None:
        cached_starts, cached_keys = _pool_index_for(pool)
        if pool_starts is None:
            pool_starts = cached_starts
        if pool_keys is None:
            pool_keys = cached_keys
    spans: list[tuple[float, float]] = []
    chosen: list[int] = []
    taken: set[int] = set()
    for word in sentence.words:
        key = _cut_word_key(word.word)
        best_index: int | None = None
        best_cost = CUT_MATCH_TOLERANCE_SEC * 2 + 1.0
        low = bisect_left(
            pool_starts,
            word.source_start_sec - CUT_MATCH_TOLERANCE_SEC,
        )
        high = bisect_right(
            pool_starts,
            word.source_start_sec + CUT_MATCH_TOLERANCE_SEC,
        )
        for pool_index in range(low, high):
            if pool_index in used or pool_index in taken:
                continue
            pool_key, start, end = pool[pool_index]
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
            return _textual_reuse_spans(
                sentence,
                pool,
                used,
                window_start,
                index_cache,
                pool_starts=pool_starts,
                pool_keys=pool_keys,
            )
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
    *,
    pool_starts: Sequence[float] | None = None,
    pool_keys: Sequence[str] | None = None,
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
    if pool_keys is None or pool_starts is None:
        cached_starts, cached_keys = _pool_index_for(pool)
        if pool_keys is None:
            pool_keys = cached_keys
        if pool_starts is None:
            pool_starts = cached_starts
    if not isinstance(pool_keys, list):
        pool_keys = list(pool_keys)
    if not isinstance(pool_starts, list):
        pool_starts = list(pool_starts)

    def is_free(start: int) -> bool:
        return all(start + offset not in used for offset in range(count))

    by_window: dict[tuple[str, ...], list[int]] | None = None
    run_matches: list[int] | None = None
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
        run_matches = _matching_run_starts(pool_keys, keys)
        exact_runs = [start for start in run_matches if is_free(start)]
    chosen: int | None = None
    if exact_runs:
        chosen = min(
            exact_runs,
            key=lambda start: abs(pool[start][1] - sentence.source_start_sec),
        )
    else:
        if by_window is not None:
            occurrences = len(by_window.get(tuple(keys), ()))
        else:
            occurrences = len(run_matches) if run_matches is not None else 0
        unique_long = count >= 4 and occurrences == 1
        best_ratio = 0.0
        best_distance = 0.0
        if unique_long:
            start_lo = 0
            start_hi = len(pool) - count + 1
        else:
            start_lo = bisect_left(
                pool_starts,
                sentence.source_start_sec - 15.0,
            )
            start_hi = min(
                len(pool) - count + 1,
                bisect_right(
                    pool_starts,
                    sentence.source_start_sec + 15.0,
                ),
            )
        for start in range(start_lo, start_hi):
            if not is_free(start):
                continue
            distance = abs(pool[start][1] - sentence.source_start_sec)
            if distance > 15.0 and not unique_long:
                continue
            matcher = SequenceMatcher(None, keys, pool_keys[start : start + count])
            if matcher.quick_ratio() < 0.85:
                continue
            ratio = matcher.ratio()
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


def _audio_rms_db_10ms(
    audio_16k: Any,
    sample_rate: int,
) -> tuple[np.ndarray, float] | None:
    try:
        audio = np.asarray(audio_16k, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        return None
    if audio.size == 0 or sample_rate <= 0:
        return None
    bin_len = max(1, int(round(sample_rate * 0.010)))
    usable = (audio.size // bin_len) * bin_len
    if usable <= 0:
        return None
    frames = audio[:usable].reshape(-1, bin_len)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0)
    return db, bin_len / float(sample_rate)


def _trailing_silence_active_end(
    db: np.ndarray,
    first_bin: int,
    end_bin: int,
    threshold_db: float,
    min_tail_bins: int,
) -> int | None:
    tail_bins = 0
    cursor = end_bin - 1
    while cursor >= first_bin and db[cursor] <= threshold_db:
        tail_bins += 1
        cursor -= 1
    if tail_bins < min_tail_bins or cursor < first_bin:
        return None
    return cursor + 1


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
    analyzed = _audio_rms_db_10ms(audio_16k, sample_rate)
    if analyzed is None:
        return result
    db, bin_sec = analyzed
    floor_db = float(np.percentile(db, 10))
    threshold_db = floor_db + 8.0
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
        active_end_bin = _trailing_silence_active_end(
            db,
            first_bin,
            end_bin,
            threshold_db,
            min_tail_bins=12,
        )
        if active_end_bin is None:
            continue
        active_end_rel = active_end_bin * bin_sec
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
        analyzed = _audio_rms_db_10ms(audio_16k, sample_rate)
        if analyzed is None:
            return result, 0
        db, bin_sec = analyzed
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
            active_end_bin = _trailing_silence_active_end(
                db,
                first_bin,
                end_bin,
                threshold_db,
                min_tail_bins=10,
            )
            if active_end_bin is None:
                continue
            last_active_end = active_end_bin * bin_sec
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


def _collect_cut_reuse_spans(
    transcript: EditedTranscript,
    *,
    windows: Sequence[tuple[float, float]],
    pool: Sequence[tuple[str, float, float]],
    pool_starts: Sequence[float] | None = None,
    pool_keys: Sequence[str] | None = None,
    pool_index_cache: dict[int, dict[tuple[str, ...], list[int]]] | None = None,
) -> tuple[
    list[int],
    set[int],
    dict[int, list[tuple[float, float]]],
]:
    reused_spans: dict[int, list[tuple[float, float]]] = {}
    used_pool: set[int] = set()
    intersecting: list[int] = []
    embedded_ctc: set[int] = set()
    active_cache = pool_index_cache if pool_index_cache is not None else {}
    for index, sentence in enumerate(transcript.sentences):
        if not sentence.words or not _sentence_intersects(sentence, windows):
            continue
        intersecting.append(index)
        if all(
            getattr(word, "timing_source", "whisper") == "ctc"
            for word in sentence.words
        ):
            embedded_ctc.add(index)
            continue
        window_start = max(
            0.0,
            sentence.source_start_sec - ALIGNER_PAD_SEC,
        )
        spans = _cut_reuse_spans(
            sentence,
            pool,
            used_pool,
            window_start,
            active_cache,
            pool_starts=pool_starts,
            pool_keys=pool_keys,
        )
        if spans is not None:
            reused_spans[index] = spans
    return intersecting, embedded_ctc, reused_spans


def _collect_disk_cache_spans(
    transcript: EditedTranscript,
    *,
    intersecting: Sequence[int],
    embedded_ctc: set[int],
    reused_spans: Mapping[int, Sequence[tuple[float, float]]],
    cache: Mapping[str, Any],
    source_sig: str,
) -> tuple[
    dict[int, list[tuple[float, float]]],
    list[int],
]:
    cached_spans: dict[int, list[tuple[float, float]]] = {}
    forward_indexes: list[int] = []
    for index in intersecting:
        if index in embedded_ctc or index in reused_spans:
            continue
        sentence = transcript.sentences[index]
        key = _cache_key(MODEL_ID, sentence, source_sig)
        spans = _cache_entry_spans(cache.get(key))
        if spans is not None:
            cached_spans[index] = spans
        else:
            forward_indexes.append(index)
    return cached_spans, forward_indexes


def _apply_spans_to_sentences(
    transcript: EditedTranscript,
    sentences: list[EditedSentence],
    spans_by_index: Mapping[int, Sequence[tuple[float, float]]],
) -> EditedTranscript:
    for index, spans in spans_by_index.items():
        original = transcript.sentences[index]
        window_start = max(
            0.0,
            original.source_start_sec - ALIGNER_PAD_SEC,
        )
        sentences[index] = _aligned_sentence(
            original,
            spans,
            window_start=window_start,
            window_duration=(
                original.source_end_sec
                + ALIGNER_PAD_SEC
                - window_start
            ),
            edited_duration_sec=transcript.edited_duration_sec,
        )
    return transcript.model_copy(update={"sentences": sentences})


def _applied_alignment_result(
    transcript: EditedTranscript,
    sentences: list[EditedSentence],
    spans_by_index: Mapping[int, Sequence[tuple[float, float]]],
    *,
    aligned_sentences: int,
    reused_cut_alignments: int,
    reuse_reason: str,
    reason: str,
    device_used: str,
) -> tuple[EditedTranscript, dict[str, Any]]:
    updated = _apply_spans_to_sentences(
        transcript,
        sentences,
        spans_by_index,
    )
    return updated, {
        "applied": True,
        "aligned_sentences": aligned_sentences,
        "reused_cut_alignments": reused_cut_alignments,
        "reuse_reason": reuse_reason,
        "reason": reason,
        "device_used": device_used,
    }


def _clamp_aligned_sentence(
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


def _forward_alignment_fallback(
    transcript: EditedTranscript,
    sentences: list[EditedSentence],
    *,
    mode: AlignMode,
    source: Path,
    reused_spans: Mapping[int, Sequence[tuple[float, float]]],
    embedded_ctc: set[int],
    cached_spans: Mapping[int, Sequence[tuple[float, float]]],
    total_reused: int,
    pool_reuse_reason: str,
    intersecting_count: int,
) -> tuple[EditedTranscript, dict[str, Any]] | None:
    combined_spans = {**reused_spans, **cached_spans}
    has_non_forward = bool(reused_spans or embedded_ctc or cached_spans)
    if not source.is_file():
        if mode == "ctc":
            raise FileNotFoundError("video_not_found")
        if has_non_forward:
            aligned_non_forward = (
                len(reused_spans) + len(embedded_ctc) + len(cached_spans)
            )
            return _applied_alignment_result(
                transcript,
                sentences,
                combined_spans,
                aligned_sentences=aligned_non_forward,
                reused_cut_alignments=total_reused,
                reuse_reason=pool_reuse_reason,
                reason="reused_cut_alignments",
                device_used="cut_cache" if total_reused else "cache",
            )
        return transcript, {
            "applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "reuse_reason": pool_reuse_reason,
            "reason": "video_not_found",
        }
    return None


def _prepare_forward_inputs(
    transcript: EditedTranscript,
    sentences: list[EditedSentence],
    *,
    cache_dir: Path | None,
    pool: Sequence[tuple[str, float, float]],
    pool_reuse_reason: str,
    intersecting: Sequence[int],
    embedded_ctc: set[int],
    reused_spans: Mapping[int, Sequence[tuple[float, float]]],
    source_sig: str,
) -> tuple[
    tuple[EditedTranscript, dict[str, Any]] | None,
    Path,
    Path,
    dict[str, Any],
    dict[int, list[tuple[float, float]]],
    list[int],
    int,
    str,
]:
    resolved_cache_dir = (
        Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    )
    cache_path = resolved_cache_dir / CACHE_FILENAME
    if intersecting and embedded_ctc == set(intersecting):
        return (
            _applied_alignment_result(
                transcript,
                sentences,
                {},
                aligned_sentences=len(intersecting),
                reused_cut_alignments=len(intersecting),
                reuse_reason="ok",
                reason="reused_cut_alignments",
                device_used="embedded_ctc",
            ),
            resolved_cache_dir,
            cache_path,
            {},
            {},
            [],
            len(intersecting),
            pool_reuse_reason,
        )
    total_reused = len(reused_spans) + len(embedded_ctc)
    if pool and reused_spans and total_reused < len(intersecting):
        pool_reuse_reason = "cut_cache_only_covers_trimmed_clips"
    if pool and intersecting and total_reused == len(intersecting):
        return (
            _applied_alignment_result(
                transcript,
                sentences,
                reused_spans,
                aligned_sentences=len(intersecting),
                reused_cut_alignments=total_reused,
                reuse_reason="ok",
                reason="reused_cut_alignments",
                device_used="cut_cache",
            ),
            resolved_cache_dir,
            cache_path,
            {},
            {},
            [],
            total_reused,
            pool_reuse_reason,
        )
    cache = _load_cache(cache_path)
    cached_spans, forward_indexes = _collect_disk_cache_spans(
        transcript,
        intersecting=intersecting,
        embedded_ctc=embedded_ctc,
        reused_spans=reused_spans,
        cache=cache,
        source_sig=source_sig,
    )
    if not forward_indexes:
        if cached_spans:
            return (
                _applied_alignment_result(
                    transcript,
                    sentences,
                    {**reused_spans, **cached_spans},
                    aligned_sentences=len(intersecting),
                    reused_cut_alignments=total_reused,
                    reuse_reason=pool_reuse_reason,
                    reason="ok",
                    device_used="cache",
                ),
                resolved_cache_dir,
                cache_path,
                cache,
                cached_spans,
                [],
                total_reused,
                pool_reuse_reason,
            )
        return (
            (
                transcript,
                {
                    "applied": False,
                    "aligned_sentences": 0,
                    "reused_cut_alignments": 0,
                    "reuse_reason": pool_reuse_reason,
                    "reason": "no_aligned_sentences",
                },
            ),
            resolved_cache_dir,
            cache_path,
            cache,
            cached_spans,
            [],
            total_reused,
            pool_reuse_reason,
        )
    return (
        None,
        resolved_cache_dir,
        cache_path,
        cache,
        cached_spans,
        forward_indexes,
        total_reused,
        pool_reuse_reason,
    )


def _run_forward_alignment(
    transcript: EditedTranscript,
    source_video: Path,
    *,
    mode: AlignMode,
    device: str,
    model_loader: Callable[..., Any] | None,
    resolved_cache_dir: Path,
    cache_path: Path,
    cache: dict[str, Any],
    source_sig: str,
    windows: Sequence[tuple[float, float]],
    intersecting: Sequence[int],
    embedded_ctc: set[int],
    reused_spans: Mapping[int, Sequence[tuple[float, float]]],
    cached_spans: Mapping[int, Sequence[tuple[float, float]]],
    forward_indexes: Sequence[int],
    sentences: list[EditedSentence],
    total_reused: int,
    pool_reuse_reason: str,
    timeout_sec: float | None,
    work_dir: Path | None,
) -> tuple[EditedTranscript, dict[str, Any]]:
    source = Path(source_video).expanduser()
    fallback = _forward_alignment_fallback(
        transcript,
        sentences,
        mode=mode,
        source=source,
        reused_spans=reused_spans,
        embedded_ctc=embedded_ctc,
        cached_spans=cached_spans,
        total_reused=total_reused,
        pool_reuse_reason=pool_reuse_reason,
        intersecting_count=len(intersecting),
    )
    if fallback is not None:
        return fallback
    combined_spans = {**reused_spans, **cached_spans}
    if model_loader is None and not _dependencies_available():
        if mode == "auto" and (
            reused_spans or embedded_ctc or cached_spans
        ):
            aligned_non_forward = (
                len(reused_spans) + len(embedded_ctc) + len(cached_spans)
            )
            return _applied_alignment_result(
                transcript,
                sentences,
                combined_spans,
                aligned_sentences=aligned_non_forward,
                reused_cut_alignments=total_reused,
                reuse_reason=pool_reuse_reason,
                reason="reused_cut_alignments",
                device_used="cut_cache" if total_reused else "cache",
            )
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
        float(timeout_sec)
        if timeout_sec is not None
        else compute_task_timeout(len(intersecting))
    )
    processed = 0
    aligned = 0
    reused_applied = 0
    cache_dirty = False
    forward_windows: dict[int, tuple[float, float]] = {}
    for index in forward_indexes:
        sentence = transcript.sentences[index]
        window_start = max(
            0.0,
            sentence.source_start_sec - ALIGNER_PAD_SEC,
        )
        window_end = sentence.source_end_sec + ALIGNER_PAD_SEC
        if window_end - window_start > 0:
            forward_windows[index] = (window_start, window_end)
    shared_wav: Path | None = None
    shared_span_start = 0.0
    try:
        if forward_windows:
            span_start = min(
                window[0] for window in forward_windows.values()
            )
            span_end = max(
                window[1] for window in forward_windows.values()
            )
            if len(forward_windows) >= 2:
                shared_span_start = span_start
                extract_start = span_start
                extract_end = span_end
            else:
                lone_index = next(iter(forward_windows))
                extract_start, extract_end = forward_windows[lone_index]
                shared_span_start = extract_start
            with tempfile.NamedTemporaryFile(
                suffix=".wav",
                delete=False,
            ) as handle:
                shared_wav = Path(handle.name)
            remaining_timeout = align_deadline - time.monotonic()
            if remaining_timeout <= 0:
                raise TimeoutError("ctc_align_timeout")
            extract_timeout = min(
                max(1.0, remaining_timeout),
                max(
                    120.0,
                    float(timeout_sec)
                    if timeout_sec is not None
                    else 120.0,
                ),
            )
            _extract_window(
                source,
                extract_start,
                extract_end,
                shared_wav,
                timeout_sec=extract_timeout,
            )
        for index, sentence in enumerate(transcript.sentences):
            if not sentence.words or not _sentence_intersects(
                sentence,
                windows,
            ):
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
            key = _cache_key(MODEL_ID, sentence, source_sig)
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
            sentences[index] = _clamp_aligned_sentence(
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
        release_cuda_cache()
        device_used = str(getattr(aligner, "device_used", device_used))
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
            "ok"
            if reused_applied == len(intersecting) and reused_applied
            else pool_reuse_reason
        ),
        "reason": "ok",
        "device_used": device_used,
    }


def _validate_alignment_request(
    mode: AlignMode,
    timeout_sec: float | None,
) -> None:
    if mode not in ("off", "auto", "ctc"):
        raise ValueError("invalid_align_mode")
    if timeout_sec is not None:
        timeout_value = float(timeout_sec)
        if not math.isfinite(timeout_value) or timeout_value <= 0.0:
            raise ValueError("invalid_align_timeout")


def _off_alignment_result(
    transcript: EditedTranscript,
) -> tuple[EditedTranscript, dict[str, Any]]:
    return transcript, {
        "applied": False,
        "aligned_sentences": 0,
        "reused_cut_alignments": 0,
        "reuse_reason": "off",
        "reason": "off",
    }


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
    _validate_alignment_request(mode, timeout_sec)
    if mode == "off":
        return _off_alignment_result(transcript)
    windows = list(ranges) or [(0.0, transcript.edited_duration_sec)]
    source_sig = _source_cache_signature(source_video, transcript)
    sentences = [
        sentence.model_copy(deep=True) for sentence in transcript.sentences
    ]
    pool, pool_status = _load_cut_aligned_words(cut_aligned_words_path)
    pool_starts = [entry[1] for entry in pool]
    pool_keys = [entry[0] for entry in pool]
    pool_reuse_reason = pool_status or (
        "no_overlapping_sentences_in_cut_cache"
        if pool
        else "cut_aligned_words_not_found"
    )
    intersecting, embedded_ctc, reused_spans = _collect_cut_reuse_spans(
        transcript,
        windows=windows,
        pool=pool,
        pool_starts=pool_starts,
        pool_keys=pool_keys,
    )
    (
        early_result,
        resolved_cache_dir,
        cache_path,
        cache,
        cached_spans,
        forward_indexes,
        total_reused,
        pool_reuse_reason,
    ) = _prepare_forward_inputs(
        transcript,
        sentences,
        cache_dir=cache_dir,
        pool=pool,
        pool_reuse_reason=pool_reuse_reason,
        intersecting=intersecting,
        embedded_ctc=embedded_ctc,
        reused_spans=reused_spans,
        source_sig=source_sig,
    )
    if early_result is not None:
        return early_result
    return _run_forward_alignment(
        transcript, source_video, mode=mode, device=device,
        model_loader=model_loader, resolved_cache_dir=resolved_cache_dir,
        cache_path=cache_path, cache=cache, source_sig=source_sig,
        windows=windows, intersecting=intersecting,
        embedded_ctc=embedded_ctc, reused_spans=reused_spans,
        cached_spans=cached_spans, forward_indexes=forward_indexes,
        sentences=sentences, total_reused=total_reused,
        pool_reuse_reason=pool_reuse_reason,
        timeout_sec=timeout_sec, work_dir=work_dir,
    )
