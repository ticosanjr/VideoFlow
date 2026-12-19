This file is a merged representation of a subset of the codebase, containing specifically included files and files not matching ignore patterns, combined into a single document by Repomix.

# File Summary

## Purpose
This file contains a packed representation of a subset of the repository's contents that is considered the most important context.
It is designed to be easily consumable by AI systems for analysis, code review,
or other automated processes.

## File Format
The content is organized as follows:
1. This summary section
2. Repository information
3. Directory structure
4. Repository files (if enabled)
5. Multiple file entries, each consisting of:
  a. A header with the file path (## File: path/to/file)
  b. The full contents of the file in a code block

## Usage Guidelines
- This file should be treated as read-only. Any changes should be made to the
  original repository files, not this packed version.
- When processing this file, use the file path to distinguish
  between different files in the repository.
- Be aware that this file may contain sensitive information. Handle it with
  the same level of security as you would the original repository.
- Pay special attention to the Repository Description. These contain important context and guidelines specific to this project.

## Notes
- Some files may have been excluded based on .gitignore rules and Repomix's configuration
- Binary files are not included in this packed representation. Please refer to the Repository Structure section for a complete list of file paths, including binary files
- Only files matching these patterns are included: vf-captions/src/**/*.py, vf-captions/tests/**/*.py, vf-captions/pyproject.toml, vf-captions/README.md, vf-captions/AGENTS.md, vf-captions/*.bat
- Files matching these patterns are excluded: releases/**, TesteRapido/**, .venv/**, **/__pycache__/**
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded

# User Provided Header
# vf-studio — repomix vf-captions v1.19.0 (pacote completo: src + tests + docs)

# Directory Structure
````
vf-captions/
  src/
    vf_captions/
      __init__.py
      aligner.py
      ass_writer.py
      chunker.py
      cli.py
      mcp_server.py
      models.py
      pipeline.py
      presets.py
      setup_local.py
      smart_selector.py
  tests/
    test_captions_phase1_ass.py
    test_captions_phase2_kdenlive_e2e.py
    test_captions_phase3_mcp_cli_setup.py
    test_captions_styles_and_smart.py
    test_captions_sync_fix.py
    test_captions_v11_e2e_melt.py
  AGENTS.md
  instalar_vf_captions.bat
  preparar_pasta_vf_captions.bat
  pyproject.toml
  README.md
````

# Files

## File: vf-captions/src/vf_captions/__init__.py
````python
"""vf-captions: selective Kdenlive karaoke captions."""

from .presets import apply_size_and_position

__version__ = "1.19.0"

__all__ = ["__version__", "apply_size_and_position"]
````

## File: vf-captions/src/vf_captions/aligner.py
````python
"""Optional CTC word alignment for selected caption ranges."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import re
import tempfile
import time
import unicodedata
from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from vf_core.audio import read_wav_mono_float32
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
        sentence.edited_end_sec > start
        and sentence.edited_start_sec < end
        for start, end in ranges
    )


def aligner_status() -> dict[str, Any]:
    """Report optional CTC aligner availability without loading a model."""
    torch_ok = importlib.util.find_spec("torch") is not None
    transformers_ok = (
        importlib.util.find_spec("transformers") is not None
    )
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
        int(delimiter_raw)
        if delimiter_raw is not None and int(delimiter_raw) != blank_id
        else None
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
        spans.append(
            (int(token_frames[0]), int(token_frames[-1]) + 1)
        )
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
        frame_spans.append(
            (indices[0][0], indices[-1][1])
        )
    known_starts = [
        span[0] if span is not None else None for span in frame_spans
    ]
    result: list[tuple[float, float]] = []
    previous_end = 0
    for index, span in enumerate(frame_spans):
        if span is not None:
            result.append(
                (span[0] / total_frames, span[1] / total_frames)
            )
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
    return [
        (index / word_count, (index + 1) / word_count)
        for index in range(word_count)
    ]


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
            key: (
                value.to(device)
                if callable(getattr(value, "to", None))
                else value
            )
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
        feature_extractor = Wav2Vec2FeatureExtractor.from_pretrained(
            model_id
        )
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
        with torch.no_grad():
            logits = self.model(**inputs).logits[0]
            return torch.log_softmax(logits, dim=-1).cpu().numpy()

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
        blank_id = (
            int(blank_raw)
            if blank_raw is not None
            else int(vocab.get("[pad]", 0))
        )
        token_ids, word_specs = _ctc_tokens_for_words(
            words, vocab, blank_id
        )
        if not token_ids:
            return [
                (start * duration, end * duration)
                for start, end in _even_spans(len(words))
            ]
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
            max((end for _start, end in token_spans), default=shape_frames)
            or shape_frames
        )
        if not token_spans or total_frames <= 0:
            relative = _even_spans(len(words))
        else:
            relative = _aggregate_word_spans(
                token_spans,
                word_specs,
                total_frames,
            )
        return [
            (start * duration, end * duration)
            for start, end in relative
        ]


def _load_default_aligner(
    model_id: str,
    *,
    device: str,
) -> _CtcWordAligner:
    return _CtcWordAligner(model_id, device=device)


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
            source_end = min(
                source_end, sentence.source_end_sec + 0.04
            )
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
    temporary = path.with_name(
        f".{path.name}.{uuid4().hex}.tmp"
    )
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
        if isinstance(value, dict) and isinstance(
            value.get("entries"), list
        ):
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
            if (
                start_diff > CUT_MATCH_TOLERANCE_SEC
                or end_diff > CUT_MATCH_TOLERANCE_SEC
            ):
                continue
            cost = start_diff + end_diff
            if cost < best_cost:
                best_cost = cost
                best_index = pool_index
        if best_index is None:
            return _textual_reuse_spans(
                sentence, pool, used, window_start, index_cache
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
        exact_runs = [
            start
            for start in by_window.get(tuple(keys), [])
            if is_free(start)
        ]
    else:
        exact_runs = [
            start
            for start in range(len(pool) - count + 1)
            if pool_keys[start : start + count] == keys
            and is_free(start)
        ]
    chosen: int | None = None
    if exact_runs:
        chosen = min(
            exact_runs,
            key=lambda start: abs(
                pool[start][1] - sentence.source_start_sec
            ),
        )
    else:
        occurrences = sum(
            1
            for start in range(len(pool) - count + 1)
            if pool_keys[start : start + count] == keys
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
            ratio = SequenceMatcher(
                None, keys, pool_keys[start : start + count]
            ).ratio()
            if ratio >= 0.85 and (
                ratio > best_ratio
                or (ratio == best_ratio and distance < best_distance)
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
        end_bin = min(
            len(db), int(math.ceil(end_rel / bin_sec))
        )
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
            audio = np.asarray(
                audio_16k, dtype=np.float64
            ).reshape(-1)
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
        db = np.maximum(
            20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0
        )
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
            first_bin = max(
                0, int(math.floor(word.start_sec / bin_sec))
            )
            end_bin = min(
                len(db), int(math.ceil(word.end_sec / bin_sec))
            )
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
    sentences = [
        sentence.model_copy(deep=True)
        for sentence in transcript.sentences
    ]
    pool, pool_status = _load_cut_aligned_words(
        cut_aligned_words_path
    )
    pool_reuse_reason = pool_status or (
        "no_overlapping_sentences_in_cut_cache"
        if pool
        else "cut_aligned_words_not_found"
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
            sentence, pool, used_pool, window_start, pool_index_cache
        )
        if spans is not None:
            reused_spans[index] = spans

    def _apply_reused() -> EditedTranscript:
        for reused_index, spans in reused_spans.items():
            original = transcript.sentences[reused_index]
            reused_window_start = max(
                0.0,
                original.source_start_sec - ALIGNER_PAD_SEC,
            )
            aligned_reused = _aligned_sentence(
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
            sentences[reused_index] = _clamped_from_window(
                aligned_reused,
                reused_window_start,
                original.source_end_sec + ALIGNER_PAD_SEC,
            )
        return transcript.model_copy(update={"sentences": sentences})

    if intersecting and embedded_ctc == set(intersecting):
        return transcript.model_copy(
            update={"sentences": sentences}
        ), {
            "applied": True,
            "aligned_sentences": len(intersecting),
            "reused_cut_alignments": len(intersecting),
            "reuse_reason": "ok",
            "reason": "reused_cut_alignments",
            "device_used": "embedded_ctc",
        }
    total_reused = len(reused_spans) + len(embedded_ctc)
    if pool and reused_spans and total_reused < len(intersecting):
        # Cache only covers part of the requested sentences (trimmed
        # clips): CTC/cache will complete the rest below.
        pool_reuse_reason = "cut_cache_only_covers_trimmed_clips"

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

    def _clamped_from_window(
        sentence: EditedSentence,
        window_start: float,
        window_end: float,
    ) -> EditedSentence:
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".wav", delete=False
            ) as handle:
                wav_path = Path(handle.name)
            try:
                _extract_window(
                    Path(source_video).expanduser(),
                    window_start,
                    window_end,
                    wav_path,
                )
                audio, sample_rate = read_wav_mono_float32(wav_path)
            finally:
                wav_path.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001 - clamp is best-effort
            return sentence
        return _clamp_sentence(
            sentence, audio, sample_rate, window_start
        )

    if pool and intersecting and total_reused == len(intersecting):
        return _apply_reused(), {
            "applied": True,
            "aligned_sentences": len(intersecting),
            "reused_cut_alignments": total_reused,
            "reuse_reason": "ok",
            "reason": "reused_cut_alignments",
            "device_used": "cut_cache",
        }
    source = Path(source_video).expanduser()
    if not source.is_file():
        if mode == "ctc":
            raise FileNotFoundError("video_not_found")
        if reused_spans or embedded_ctc:
            return _apply_reused(), {
                "applied": True,
                "aligned_sentences": total_reused,
                "reused_cut_alignments": total_reused,
                "reuse_reason": pool_reuse_reason,
                "reason": "reused_cut_alignments",
                "device_used": "cut_cache",
            }
        return transcript, {
            "applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "reuse_reason": pool_reuse_reason,
            "reason": "video_not_found",
        }
    if model_loader is None and not _dependencies_available():
        if (reused_spans or embedded_ctc) and mode == "auto":
            return _apply_reused(), {
                "applied": True,
                "aligned_sentences": total_reused,
                "reused_cut_alignments": total_reused,
                "reuse_reason": pool_reuse_reason,
                "reason": "reused_cut_alignments",
                "device_used": "cut_cache",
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

    resolved_cache_dir = (
        Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    )
    cache_path = resolved_cache_dir / CACHE_FILENAME
    cache = _load_cache(cache_path)
    cache_dirty = False

    progress_dir = (
        Path(work_dir) if work_dir is not None else resolved_cache_dir
    )
    task_progress = TaskProgress(
        progress_dir, "ctc_align", len(intersecting)
    )
    align_deadline = time.monotonic() + (
        float(timeout_sec)
        if timeout_sec is not None
        else compute_task_timeout(len(intersecting))
    )
    processed = 0
    aligned = 0
    reused_applied = 0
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
            sentences[index] = _clamped_from_window(
                _aligned_sentence(
                    sentence,
                    reused,
                    window_start=window_start,
                    window_duration=duration,
                    edited_duration_sec=transcript.edited_duration_sec,
                ),
                window_start,
                window_end,
            )
            aligned += 1
            reused_applied += 1
            processed += 1
            task_progress.update(processed, "ctc_align")
            continue
        key = _cache_key(MODEL_ID, sentence)
        cached = cache.get(key)
        spans: list[tuple[float, float]] | None = None
        if isinstance(cached, dict):
            raw_spans = cached.get("spans")
            if isinstance(raw_spans, list):
                try:
                    spans = [
                        (float(pair[0]), float(pair[1]))
                        for pair in raw_spans
                    ]
                except (TypeError, ValueError, IndexError):
                    spans = None
        fresh_audio: tuple[Any, int] | None = None
        if spans is None:
            with tempfile.NamedTemporaryFile(
                suffix=".wav",
                delete=False,
            ) as handle:
                wav_path = Path(handle.name)
            try:
                _extract_window(source, window_start, window_end, wav_path)
                audio, sample_rate = read_wav_mono_float32(wav_path)
                fresh_audio = (audio, sample_rate)
                spans = aligner.align_words(
                    audio,
                    sample_rate,
                    [word.word for word in sentence.words],
                )
            finally:
                wav_path.unlink(missing_ok=True)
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
        if fresh_audio is not None:
            sentences[index] = _clamp_sentence(
                sentences[index],
                fresh_audio[0],
                fresh_audio[1],
                window_start,
            )
        else:
            sentences[index] = _clamped_from_window(
                sentences[index], window_start, window_end
            )
        aligned += 1
        processed += 1
        task_progress.update(processed, "ctc_align")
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
````

## File: vf-captions/src/vf_captions/ass_writer.py
````python
"""Kdenlive 26.08.2-native ASS writer and SRT sidecar."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from vf_core.workspace import write_text_atomic

from . import __version__
from .models import CaptionChunk, CaptionWordTiming
from .presets import resolve_installed_font

HighlightMode = Literal["active_word", "karaoke_fill"]


def escape_ass_text(text: str) -> str:
    """Escape ASS control characters and literal line breaks."""
    escaped = (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
    )
    return (
        escaped.replace("\r\n", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def format_ass_time(seconds: float) -> str:
    total_cs = int(round(max(0.0, seconds) * 100.0))
    hours, remainder = divmod(total_cs, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    secs, centis = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def format_srt_time(seconds: float) -> str:
    total_ms = int(round(max(0.0, seconds) * 1000.0))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _rendered_word(
    word: CaptionWordTiming,
    chunk: CaptionChunk,
) -> str:
    text = word.text.upper() if chunk.preset.uppercase else word.text
    return escape_ass_text(text)


def _line_groups(
    chunk: CaptionChunk,
) -> list[list[CaptionWordTiming]]:
    groups: dict[int, list[CaptionWordTiming]] = {}
    for word in chunk.words:
        groups.setdefault(word.line_index, []).append(word)
    return [groups[index] for index in sorted(groups)]


def _quantize_events(
    events: list[tuple[float, float, str, str]],
) -> list[tuple[float, float, str, str]]:
    """Snap event edges to whole centiseconds, strictly monotonic.

    Guarantees ``start_cs >= prev_end_cs`` and
    ``end_cs >= start_cs + 1`` for every consecutive pair, so no
    zero-length or overlapping Dialogue survives float rounding.
    """
    quantized: list[tuple[float, float, str, str]] = []
    prev_end_cs = 0
    for start, end, style, text in events:
        start_cs = max(int(round(start * 100)), prev_end_cs)
        end_cs = max(int(round(end * 100)), start_cs + 1)
        quantized.append((start_cs / 100, end_cs / 100, style, text))
        prev_end_cs = end_cs
    return quantized

def _bridge_chunk_ranges(
    events_cs: list[list],
    ranges: list[tuple[int, int]],
    bridge_gap_cs: int,
) -> None:
    """Extend previous chunk tails across small gaps (zero blink)."""
    for (_, prev_last), (next_first, _) in zip(
        ranges, ranges[1:], strict=False
    ):
        gap = events_cs[next_first][0] - events_cs[prev_last][1]
        if 0 < gap <= bridge_gap_cs:
            events_cs[prev_last][1] = events_cs[next_first][0]


def _active_word_events(
    chunks: Sequence[CaptionChunk],
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> list[tuple[float, float, str, str]]:
    """Word events with exact centisecond contiguity inside chunks.

    ``end_cs[i] == start_cs[i+1]`` for every intra-chunk pair, and
    ``\fad`` is emitted only on the first event of an isolated
    block (silence > bridge gap before it) — never on continuous
    transitions, which pulse opacity and made captions blink.
    """
    bridge_gap_cs = max(0, int(round(float(bridge_gap_sec) * 100)))
    events_cs: list[list] = []
    ranges: list[tuple[int, int]] = []
    last_end_cs = 0
    prev_chunk_end_cs = 0
    for chunk_index, chunk in enumerate(chunks):
        if not chunk.words:
            continue
        lines = _line_groups(chunk)
        starts_cs: list[int] = []
        for index, active in enumerate(chunk.words):
            raw_start = (
                float(chunk.start_sec)
                if index == 0
                else float(active.start_sec)
            )
            cs = max(int(round(raw_start * 100)), last_end_cs)
            if index > 0:
                cs = max(cs, starts_cs[-1] + 1)
            starts_cs.append(cs)
        gap_before = (
            starts_cs[0] - prev_chunk_end_cs if chunk_index > 0 else None
        )
        isolated = gap_before is None or gap_before > bridge_gap_cs
        first_event = len(events_cs)
        for index, active in enumerate(chunk.words):
            start_cs = starts_cs[index]
            if index + 1 < len(chunk.words):
                end_cs = starts_cs[index + 1]
            else:
                raw_end = min(
                    float(chunk.end_sec),
                    float(active.end_sec) + 0.12,
                )
                end_cs = max(
                    int(round(raw_end * 100)), start_cs + 1
                )
            rendered_lines: list[str] = []
            for line in lines:
                parts: list[str] = []
                for word in line:
                    text = _rendered_word(word, chunk)
                    if word is active:
                        color = chunk.preset.active_ass_color
                        scale = chunk.preset.active_scale_pct
                        if chunk.preset.border_style == 3:
                            parts.append(
                                f"{{\\c{color}&\\fscx100\\fscy100\\b1}}{text}"
                            )
                        elif animate and chunk.preset.animate_pop:
                            pop = min(scale + 2, 108)
                            parts.append(
                                f"{{\\c{color}&\\fscx100\\fscy100"
                                f"\\t(0,70,\\fscx{pop}\\fscy{pop})"
                                f"\\t(70,170,\\fscx{scale}\\fscy{scale})}}"
                                f"{text}"
                            )
                        else:
                            parts.append(
                                f"{{\\c{color}&\\fscx{scale}\\fscy{scale}}}"
                                f"{text}"
                            )
                    else:
                        color = chunk.preset.primary_ass_color
                        parts.append(
                            f"{{\\c{color}&\\fscx100\\fscy100}}{text}"
                        )
                rendered_lines.append(" ".join(parts))
            event_text = "\\N".join(rendered_lines)
            if (
                index == 0
                and isolated
                and animate
                and chunk.preset.animate_pop
            ):
                event_text = "{\\fad(50,30)}" + event_text
            if chunk.avoid_bottom_overlap:
                event_text = "{\\an8}" + event_text
            events_cs.append(
                [start_cs, end_cs, chunk.preset.name, event_text]
            )
            last_end_cs = end_cs
        ranges.append((first_event, len(events_cs) - 1))
        prev_chunk_end_cs = events_cs[-1][1]
    _bridge_chunk_ranges(events_cs, ranges, bridge_gap_cs)
    events = [
        (item[0] / 100, item[1] / 100, item[2], item[3])
        for item in events_cs
    ]
    return _quantize_events(events)


def _karaoke_events(
    chunks: Sequence[CaptionChunk],
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> list[tuple[float, float, str, str]]:
    bridge_gap_cs = max(0, int(round(float(bridge_gap_sec) * 100)))
    events_cs: list[list] = []
    ranges: list[tuple[int, int]] = []
    last_end_cs = 0
    prev_chunk_end_cs = 0
    for chunk_index, chunk in enumerate(chunks):
        lines: list[str] = []
        for line in _line_groups(chunk):
            parts: list[str] = []
            for word in line:
                centis = max(
                    1,
                    int(
                        round(
                            (word.end_sec - word.start_sec) * 100
                        )
                    ),
                )
                parts.append(
                    f"{{\\kf{centis}}}{_rendered_word(word, chunk)}"
                )
            lines.append(" ".join(parts))
        event_text = "\\N".join(lines)
        start_cs = max(
            int(round(float(chunk.start_sec) * 100)), last_end_cs
        )
        gap_before = (
            start_cs - prev_chunk_end_cs if chunk_index > 0 else None
        )
        isolated = gap_before is None or gap_before > bridge_gap_cs
        if isolated and animate and chunk.preset.animate_pop:
            event_text = "{\\fad(50,30)}" + event_text
        if chunk.avoid_bottom_overlap:
            event_text = "{\\an8}" + event_text
        raw_end = max(
            float(chunk.end_sec), float(chunk.start_sec) + 0.01
        )
        end_cs = max(int(round(raw_end * 100)), start_cs + 1)
        index = len(events_cs)
        events_cs.append(
            [start_cs, end_cs, chunk.preset.name, event_text]
        )
        ranges.append((index, index))
        last_end_cs = end_cs
        prev_chunk_end_cs = end_cs
    _bridge_chunk_ranges(events_cs, ranges, bridge_gap_cs)
    events = [
        (item[0] / 100, item[1] / 100, item[2], item[3])
        for item in events_cs
    ]
    return _quantize_events(events)


def dialogue_count(
    chunks: Sequence[CaptionChunk],
    highlight_mode: HighlightMode = "active_word",
) -> int:
    if not chunks:
        return 0
    if highlight_mode == "karaoke_fill":
        return len(chunks)
    return sum(len(chunk.words) for chunk in chunks)


def _style_line(
    chunk: CaptionChunk,
    highlight_mode: HighlightMode,
    *,
    style_name: str | None = None,
) -> str:
    preset = chunk.preset
    if highlight_mode == "karaoke_fill":
        primary = preset.active_ass_color
        secondary = preset.primary_ass_color
    else:
        primary = preset.primary_ass_color
        secondary = preset.primary_ass_color
    bold = "-1" if preset.bold else "0"
    font_name = resolve_installed_font(preset)
    return (
        f"Style: {style_name or preset.name},{font_name},"
        f"{preset.font_size},"

        f"{primary},{secondary},{preset.outline_ass_color},"
        f"{preset.back_ass_color},"
        f"{bold},0,0,0,100,100,0,0,{preset.border_style},"
        f"{preset.outline},{preset.shadow},{preset.alignment},"
        f"{preset.margin_l},{preset.margin_r},{preset.margin_v},1"
    )


def render_ass(
    chunks: Sequence[CaptionChunk],
    highlight_mode: HighlightMode = "active_word",
    animate: bool = True,
    *,
    bridge_gap_sec: float = 0.40,
) -> str:
    if not chunks:
        raise ValueError("empty_ass_events")
    if highlight_mode == "karaoke_fill":
        events = _karaoke_events(
            chunks, animate=animate, bridge_gap_sec=bridge_gap_sec
        )
    else:
        events = _active_word_events(
            chunks, animate=animate, bridge_gap_sec=bridge_gap_sec
        )
    if not events:
        raise ValueError("empty_ass_events")
    presets: list[CaptionChunk] = []
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.preset.name not in seen:
            seen.add(chunk.preset.name)
            presets.append(chunk)
    canvas = chunks[0].preset
    style_lines = [
        _style_line(chunk, highlight_mode) for chunk in presets
    ]
    # Kdenlive 26.08.2 SubtitleModel requires a native ``Default``
    # style; clone the first preset when none is named Default.
    if "Default" not in seen:
        style_lines.insert(
            0,
            _style_line(
                presets[0], highlight_mode, style_name="Default"
            ),
        )
    styles = "\n".join(style_lines)
    default_styles = ",".join(chunk.preset.name for chunk in presets)
    dialogues = "\n".join(
        f"Dialogue: 0,{format_ass_time(start)},{format_ass_time(end)},"
        f"{style},,0,0,0,,{text}"
        for start, end, style, text in events
    )
    return "\n".join(
        [
            "[Script Info]",
            f"; Script generated by vf-captions {__version__}",
            f"LayoutResX: {canvas.width}",
            f"LayoutResY: {canvas.height}",
            f"PlayResX: {canvas.width}",
            f"PlayResY: {canvas.height}",
            "ScaledBorderAndShadow: yes",
            "ScriptType: v4.00+",
            "WrapStyle: 0",
            "YCbCr Matrix: None",
            "",
            "[Kdenlive Extradata]",
            "MaxLayer: 0",
            f"DefaultStyles: {default_styles}",
            "",
            "[V4+ Styles]",
            (
                "Format: Name, Fontname, Fontsize, PrimaryColour, "
                "SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
                "Angle, BorderStyle, Outline, Shadow, Alignment, "
                "MarginL, MarginR, MarginV, Encoding"
            ),
            styles,
            "",
            "[Events]",
            (
                "Format: Layer, Start, End, Style, Name, MarginL, "
                "MarginR, MarginV, Effect, Text"
            ),
            dialogues,
            "",
        ]
    )


def render_srt(chunks: Sequence[CaptionChunk]) -> str:
    if not chunks:
        raise ValueError("empty_ass_events")
    blocks: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        lines = [
            " ".join(
                word.text.upper() if chunk.preset.uppercase else word.text
                for word in line
            )
            for line in _line_groups(chunk)
        ]
        blocks.append(
            "\n".join(
                [
                    str(index),
                    (
                        f"{format_srt_time(chunk.start_sec)} --> "
                        f"{format_srt_time(chunk.end_sec)}"
                    ),
                    "\n".join(lines),
                    "",
                ]
            )
        )
    return "\n".join(blocks)


def _atomic_write(path: Path, text: str) -> None:
    write_text_atomic(Path(path), text)


def write_captions_files(
    chunks: Sequence[CaptionChunk],
    ass_path: Path,
    srt_path: Path,
    *,
    highlight_mode: HighlightMode = "active_word",
    animate: bool = True,
) -> tuple[Path, Path]:
    if not chunks:
        raise ValueError("empty_ass_events")
    ass_text = render_ass(chunks, highlight_mode, animate=animate)
    srt_text = render_srt(chunks)
    _atomic_write(Path(ass_path), ass_text)
    _atomic_write(Path(srt_path), srt_text)
    validate_ass_file(Path(ass_path))
    return Path(ass_path), Path(srt_path)


def validate_ass_file(path: Path) -> bool:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError("invalid_ass_file") from exc
    required = (
        "[Script Info]",
        "[Kdenlive Extradata]",
        "[V4+ Styles]",
        "[Events]",
        "PlayResX:",
        "PlayResY:",
    )
    for marker in required:
        if marker not in text:
            raise ValueError("invalid_ass_file")
    if not any(
        line.startswith("Dialogue:")
        for line in text.splitlines()
    ):
        raise ValueError("empty_ass_events")
    return True
````

## File: vf-captions/src/vf_captions/chunker.py
````python
"""Selective word-range chunking for karaoke captions."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from vf_core.contracts import (
    CaptionPosition,
    CaptionSize,
    EditedSentence,
    EditedTranscript,
)
from vf_core.themes import BrandTheme

from .models import CaptionChunk, CaptionRange, CaptionWordTiming
from .presets import (
    CaptionStylePreset,
    apply_size_and_position,
    apply_theme_to_preset,
    resolve_preset,
)

MIN_WORD_SEC = 0.06
MIN_WORD_CS_SEC = 0.01
MAX_LAST_WORD_EXTENSION_SEC = 0.45
CHUNK_TAIL_EPS_SEC = 0.02
RANGE_TAIL_EPS_SEC = 0.35


def _normalise_ranges(
    ranges: Sequence[CaptionRange | dict[str, Any]],
) -> list[CaptionRange]:
    parsed = [
        item if isinstance(item, CaptionRange) else CaptionRange.model_validate(item)
        for item in ranges
    ]
    ordered = sorted(parsed, key=lambda item: item.start_sec)
    for previous, following in zip(ordered, ordered[1:], strict=False):
        if following.start_sec < previous.end_sec:
            raise ValueError("overlapping_caption_ranges")
    return ordered


def _chosen_range(
    midpoint: float,
    ranges: list[CaptionRange],
) -> CaptionRange | None:
    for item in ranges:
        if item.start_sec <= midpoint <= item.end_sec:
            return item
    return None


def _apply_overrides(
    style: CaptionStylePreset,
    *,
    max_words_per_line: int,
    max_lines: int,
    uppercase: bool | None,
) -> CaptionStylePreset:
    update: dict[str, object] = {}
    if max_words_per_line > 0:
        update["max_words_per_line"] = max_words_per_line
    if max_lines > 0:
        update["max_lines"] = max_lines
    if uppercase is not None:
        update["uppercase"] = uppercase
    return style.model_copy(update=update) if update else style


def _sentence_words(
    sentence: EditedSentence,
) -> list[tuple[str, float, float]]:
    if sentence.words:
        return [
            (
                word.word.strip(),
                word.edited_start_sec,
                word.edited_end_sec,
            )
            for word in sentence.words
            if word.word.strip()
        ]
    text = sentence.text.strip()
    if not text:
        return []
    tokens = text.split()
    total_chars = sum(len(token) for token in tokens) or 1
    start = sentence.edited_start_sec
    end = sentence.edited_end_sec
    duration = max(0.0, end - start)
    result: list[tuple[str, float, float]] = []
    elapsed = 0.0
    for token in tokens:
        share = len(token) / total_chars * duration
        word_start = start + elapsed
        elapsed += share
        result.append((token, word_start, start + elapsed))
    return result


def _merge_hyphen_tokens(
    words: Sequence[tuple[str, float, float]],
) -> list[tuple[str, float, float]]:
    """Merge ASR-split hyphenated tokens, preserving the joined span."""
    merged: list[tuple[str, float, float]] = []
    index = 0
    items = list(words)
    while index < len(items):
        text, start, end = items[index]
        if (
            index + 2 < len(items)
            and items[index + 1][0] == "-"
            and items[index + 2][0]
        ):
            merged.append(
                (
                    f"{text}-{items[index + 2][0]}",
                    start,
                    items[index + 2][2],
                )
            )
            index += 3
            continue
        if (
            index + 1 < len(items)
            and items[index + 1][0].startswith("-")
            and len(items[index + 1][0]) > 1
            and items[index + 1][0][1:2].isalpha()
        ):
            merged.append(
                (text + items[index + 1][0], start, items[index + 1][2])
            )
            index += 2
            continue
        if text.endswith("-") and index + 1 < len(items):
            merged.append(
                (text + items[index + 1][0], start, items[index + 1][2])
            )
            index += 2
            continue
        merged.append((text, start, end))
        index += 1
    return merged


def _repair_sentence_words(
    sentence: EditedSentence,
    next_sentence_start: float | None,
    edited_duration_sec: float,
    *,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    max_last_word_extension_sec: float = MAX_LAST_WORD_EXTENSION_SEC,
    alignment_applied: bool = False,
) -> list[tuple[str, float, float]]:
    words = _merge_hyphen_tokens(_sentence_words(sentence))
    if not words:
        return []
    delta = timing_offset_ms / 1000.0
    shifted = [
        (
            text,
            max(0.0, min(start + delta, edited_duration_sec)),
            max(0.0, min(end + delta, edited_duration_sec)),
        )
        for text, start, end in words
    ]
    upper_cap = edited_duration_sec
    if next_sentence_start is not None:
        upper_cap = max(
            0.0,
            min(edited_duration_sec, next_sentence_start - CHUNK_TAIL_EPS_SEC),
        )
    text, last_start, last_end = shifted[-1]
    sentence_end = sentence.edited_end_sec + delta
    if not alignment_applied and sentence_end > last_end:
        extended = min(
            sentence_end,
            last_end + max_last_word_extension_sec,
            upper_cap,
        )
        if extended > last_end:
            last_end = extended
    if last_end - last_start < min_last_word_sec:
        extended = min(last_start + min_last_word_sec, upper_cap)
        if extended > last_end:
            last_end = extended
    if next_sentence_start is not None and (
        next_sentence_start - last_end >= 0.25
    ):
        stretched_cap = last_start + max(
            0.38, len(text) * 0.12 + 0.24
        )
        if last_end > stretched_cap:
            last_end = max(last_start + MIN_WORD_SEC, stretched_cap)
    shifted[-1] = (text, last_start, last_end)

    repaired: list[tuple[str, float, float]] = []
    previous_end = 0.0
    for index, (text, start, end) in enumerate(shifted):
        start = max(start, previous_end)
        start = min(start, edited_duration_sec)
        end = max(end, start + MIN_WORD_SEC)
        if index + 1 < len(shifted):
            next_start = shifted[index + 1][1]
            end = min(end, max(start + MIN_WORD_CS_SEC, next_start))
        end = min(end, edited_duration_sec)
        if end <= start:
            end = min(edited_duration_sec, start + MIN_WORD_CS_SEC)
        repaired.append((text, start, end))
        previous_end = end
    return repaired


def _correction_token(token: str) -> str:
    return token.casefold().strip(".,;:!?()[]{}\"'…")


def _apply_text_corrections(
    words: list[tuple[str, float, float]],
    corrections: Mapping[str, str] | None,
) -> list[tuple[str, float, float]]:
    """Replace ASR phrases case-insensitively, preserving word spans.

    A multi-word source (``"team minis"``) merges into the replacement
    span ``[first.start, last.end]``; a multi-word replacement splits
    that span evenly across its tokens, keeping monotonic timings.
    """
    if not corrections:
        return words
    patterns: list[tuple[list[str], str]] = []
    for source, replacement in corrections.items():
        source_tokens = [
            normalized
            for normalized in (
                _correction_token(token) for token in source.split()
            )
            if normalized
        ]
        if source_tokens:
            patterns.append((source_tokens, replacement.strip()))
    if not patterns:
        return words
    patterns.sort(key=lambda item: -len(item[0]))
    corrected: list[tuple[str, float, float]] = []
    index = 0
    while index < len(words):
        matched = False
        for source_tokens, replacement in patterns:
            width = len(source_tokens)
            window = words[index : index + width]
            if len(window) < width:
                continue
            if [
                _correction_token(text) for text, _start, _end in window
            ] != source_tokens:
                continue
            span_start = window[0][1]
            span_end = window[-1][2]
            if replacement:
                replacement_words = replacement.split()
                share = (span_end - span_start) / len(replacement_words)
                for position, word_text in enumerate(replacement_words):
                    corrected.append(
                        (
                            word_text,
                            span_start + position * share,
                            span_start + (position + 1) * share,
                        )
                    )
            index += width
            matched = True
            break
        if not matched:
            corrected.append(words[index])
            index += 1
    return corrected


def _selected_words(
    transcript: EditedTranscript,
    ranges: list[CaptionRange],
    *,
    preset: str,
    width: int,
    height: int,
    max_words_per_line: int,
    max_lines: int,
    uppercase: bool | None,
    min_last_word_sec: float,
    timing_offset_ms: int,
    max_sentence_tail_expand_sec: float = MAX_LAST_WORD_EXTENSION_SEC,
    text_corrections: Mapping[str, str] | None = None,
    alignment_applied: bool = False,
    theme: BrandTheme | None = None,
    caption_size: CaptionSize | None = None,
    caption_position: CaptionPosition | None = None,
) -> list[
    tuple[str, float, float, CaptionStylePreset, CaptionSize, CaptionPosition]
]:
    selected: list[
        tuple[
            str,
            float,
            float,
            CaptionStylePreset,
            CaptionSize,
            CaptionPosition,
        ]
    ] = []
    for index, sentence in enumerate(transcript.sentences):
        next_sentence_start = (
            transcript.sentences[index + 1].edited_start_sec
            if index + 1 < len(transcript.sentences)
            else None
        )
        repaired = _repair_sentence_words(
            sentence,
            next_sentence_start,
            transcript.edited_duration_sec,
            min_last_word_sec=min_last_word_sec,
            timing_offset_ms=timing_offset_ms,
            max_last_word_extension_sec=max_sentence_tail_expand_sec,
            alignment_applied=alignment_applied,
        )
        repaired = _apply_text_corrections(repaired, text_corrections)
        for text, start, end in repaired:
            midpoint = (start + end) / 2.0
            chosen = _chosen_range(midpoint, ranges)
            if chosen is None:
                continue
            style = resolve_preset(
                chosen.preset or preset,
                width,
                height,
            )
            effective_size: CaptionSize = (
                chosen.caption_size or caption_size or "pequena"
            )
            effective_position: CaptionPosition = (
                chosen.caption_position
                or caption_position
                or "bottom"
            )
            sized = apply_size_and_position(
                style,
                size=effective_size,
                position=effective_position,
            )
            overridden = _apply_overrides(
                sized,
                max_words_per_line=max_words_per_line,
                max_lines=max_lines,
                uppercase=uppercase,
            )
            if theme is not None:
                overridden = apply_theme_to_preset(overridden, theme)
            selected.append(
                (
                    text,
                    start,
                    end,
                    overridden,
                    effective_size,
                    effective_position,
                )
            )
    selected.sort(key=lambda item: item[1])
    return selected


def _normalise_words(
    selected: list[
        tuple[
            str,
            float,
            float,
            CaptionStylePreset,
            CaptionSize,
            CaptionPosition,
        ]
    ],
) -> list[
    tuple[str, float, float, CaptionStylePreset, CaptionSize, CaptionPosition]
]:
    normalised: list[
        tuple[
            str,
            float,
            float,
            CaptionStylePreset,
            CaptionSize,
            CaptionPosition,
        ]
    ] = []
    previous_end = 0.0
    for index, (text, start, end, style, size, position) in enumerate(
        selected
    ):
        start = max(start, previous_end)
        end = max(end, start + MIN_WORD_SEC)
        if index + 1 < len(selected):
            next_start = selected[index + 1][1]
            end = min(end, max(start + MIN_WORD_CS_SEC, next_start))
        if end <= start:
            end = start + MIN_WORD_CS_SEC
        normalised.append((text, start, end, style, size, position))
        previous_end = end
    return normalised


def _new_chunk(
    words: list[CaptionWordTiming],
    style: CaptionStylePreset,
    caption_size: CaptionSize,
    caption_position: CaptionPosition,
) -> CaptionChunk:
    return CaptionChunk(
        words=words,
        start_sec=words[0].start_sec,
        end_sec=words[-1].end_sec,
        preset=style,
        caption_size=caption_size,
        caption_position=caption_position,
    )


def _active_tail_range(
    chunk: CaptionChunk,
    ranges: list[CaptionRange],
) -> CaptionRange | None:
    for item in ranges:
        if item.start_sec <= chunk.start_sec <= item.end_sec:
            return item
    for item in ranges:
        if chunk.start_sec < item.end_sec and chunk.end_sec > item.start_sec:
            return item
    return None


def _apply_chunk_tail_linger(
    chunks: list[CaptionChunk],
    *,
    edited_duration_sec: float,
    ranges: list[CaptionRange] | None,
    tail_linger_sec: float = 0.22,
) -> tuple[bool, str]:
    """Extend chunk tails; return ``(clamped, reason)`` when limited."""
    if tail_linger_sec <= 0 or not chunks:
        return False, ""
    clamped = False
    clamp_reason = ""
    for index, chunk in enumerate(chunks):
        next_limit = (
            chunks[index + 1].start_sec - CHUNK_TAIL_EPS_SEC
            if index + 1 < len(chunks)
            else edited_duration_sec
        )
        limit = min(next_limit, edited_duration_sec)
        if ranges:
            active = _active_tail_range(chunk, ranges)
            if active is not None:
                limit = min(limit, active.end_sec + RANGE_TAIL_EPS_SEC)
        desired = chunk.end_sec + tail_linger_sec
        target = min(limit, desired)
        if target < desired and not clamped:
            clamped = True
            if (
                ranges
                and active is not None
                and limit == active.end_sec + RANGE_TAIL_EPS_SEC
                and limit < next_limit
            ):
                clamp_reason = "range_end"
            elif limit >= edited_duration_sec:
                clamp_reason = "edited_duration"
            else:
                clamp_reason = "next_chunk_gap"
        if target > chunk.end_sec:
            chunk.end_sec = target
            if chunk.words:
                chunk.words[-1].end_sec = target
    return clamped, clamp_reason


def _apply_last_word_ceiling(chunks: list[CaptionChunk]) -> None:
    """Cap word durations at the physical anti-stuck ceiling.

    Applies to every word followed by silence (>= 0.40 s gap) or
    ending a chunk: ``max(0.45, min(1.25, len*0.11 + 0.22))`` s.
    Also guarantees ``chunk.end_sec <= last_word.end_sec + 0.12``.
    """
    for chunk in chunks:
        if not chunk.words:
            continue
        for index, word in enumerate(chunk.words):
            is_last = index == len(chunk.words) - 1
            gap_after = (
                chunk.words[index + 1].start_sec - word.end_sec
                if not is_last
                else 0.40
            )
            if not is_last and gap_after < 0.40:
                continue
            cap = max(
                0.45,
                min(1.25, len(word.text) * 0.11 + 0.22),
            )
            if word.end_sec - word.start_sec > cap:
                word.end_sec = round(word.start_sec + cap, 6)
        last = chunk.words[-1]
        if chunk.end_sec > last.end_sec + 0.12:
            chunk.end_sec = round(last.end_sec + 0.12, 6)


_PUNCT_ONLY = {",", ".", ";", ":", "!", "?"}


def _capitalize_first_token(text: str) -> str:
    """Capitalize a lowercase first token, preserving brands.

    Tokens with digits (``n8n``) or a camelCase second character
    (``iPhone``) and all-caps acronyms are left untouched.
    """
    if not text or not text[0].islower():
        return text
    if len(text) > 1 and text[1].isupper():
        return text
    if any(character.isdigit() for character in text):
        return text
    return text[0].upper() + text[1:]


def _hygiene_chunk(chunk: CaptionChunk) -> CaptionChunk:
    """Collapse spaces, glue loose punctuation, capitalize start."""
    texts: list[str] = []
    for word in chunk.words:
        cleaned = " ".join(word.text.split())
        cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
        if not cleaned:
            continue
        if cleaned in _PUNCT_ONLY and texts:
            texts[-1] = texts[-1] + cleaned
        else:
            texts.append(cleaned)
    if not texts:
        return chunk
    texts[0] = _capitalize_first_token(texts[0])
    kept_words = chunk.words[: len(texts)]
    new_words = [
        word.model_copy(update={"text": text})
        for word, text in zip(kept_words, texts, strict=True)
    ]
    return chunk.model_copy(update={"words": new_words})


def build_caption_chunks(
    transcript: EditedTranscript,
    ranges: Sequence[CaptionRange | dict[str, Any]] = (),
    *,
    preset: str = "auto",
    width: int | None = None,
    height: int | None = None,
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    max_sentence_tail_expand_sec: float = MAX_LAST_WORD_EXTENSION_SEC,
    text_corrections: Mapping[str, str] | None = None,
    alignment_applied: bool = False,
    warnings_out: list[str] | None = None,
    tail_linger_note_out: list[str] | None = None,
    theme: BrandTheme | None = None,
    smart_hygiene: bool = False,
    caption_size: CaptionSize | None = None,
    caption_position: CaptionPosition | None = None,
) -> list[CaptionChunk]:
    """Filter transcript words by ranges and group them into caption chunks."""
    project_width = width or transcript.width
    project_height = height or transcript.height
    explicit_ranges = bool(ranges)
    parsed_ranges = _normalise_ranges(ranges)
    if not parsed_ranges:
        parsed_ranges = [
            CaptionRange(
                start_sec=0.0,
                end_sec=max(0.01, transcript.edited_duration_sec),
            )
        ]
    selected = _selected_words(
        transcript,
        parsed_ranges,
        preset=preset,
        width=project_width,
        height=project_height,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        max_sentence_tail_expand_sec=max_sentence_tail_expand_sec,
        text_corrections=text_corrections,
        alignment_applied=alignment_applied,
        theme=theme,
        caption_size=caption_size,
        caption_position=caption_position,
    )
    requested_tail_linger_sec = float(tail_linger_sec)
    effective_tail_linger_sec = min(
        requested_tail_linger_sec, 0.25
    )
    normalised = _normalise_words(selected)
    if not normalised:
        return []

    chunks: list[CaptionChunk] = []
    current_words: list[CaptionWordTiming] = []
    current_style: CaptionStylePreset | None = None
    current_size: CaptionSize = "pequena"
    current_position: CaptionPosition = "bottom"
    line_index = 0
    line_words = 0
    line_chars = 0

    def flush() -> None:
        nonlocal current_words, current_style, line_index
        nonlocal line_words, line_chars
        if current_words and current_style is not None:
            chunks.append(
                _new_chunk(
                    current_words,
                    current_style,
                    current_size,
                    current_position,
                )
            )
        current_words = []
        current_style = None
        line_index = 0
        line_words = 0
        line_chars = 0

    for text, start, end, style, size, position in normalised:
        if current_style is not None and style != current_style:
            flush()
        if (
            current_words
            and start - current_words[-1].end_sec >= 0.40
        ):
            flush()
        current_style = style
        current_size = size
        current_position = position
        separator = 1 if line_words > 0 else 0
        line_too_long = (
            line_words > 0
            and line_chars + separator + len(text)
            > style.max_chars_per_line
        )
        if line_words >= style.max_words_per_line or line_too_long:
            if line_index + 1 >= style.max_lines:
                flush()
                current_style = style
            else:
                line_index += 1
                line_words = 0
                line_chars = 0
        current_words.append(
            CaptionWordTiming(
                text=text,
                start_sec=round(start, 6),
                end_sec=round(end, 6),
                line_index=line_index,
            )
        )
        line_words += 1
        line_chars += len(text) + (1 if line_words > 1 else 0)
    flush()
    covers_all = (
        len(parsed_ranges) == 1
        and parsed_ranges[0].start_sec <= 0.0
        and parsed_ranges[0].end_sec
        >= transcript.edited_duration_sec - 1e-6
    )
    gap_clamped, gap_reason = _apply_chunk_tail_linger(
        chunks,
        edited_duration_sec=transcript.edited_duration_sec,
        ranges=(
            parsed_ranges
            if explicit_ranges and not covers_all
            else None
        ),
        tail_linger_sec=effective_tail_linger_sec,
    )
    _apply_last_word_ceiling(chunks)
    if smart_hygiene:
        chunks = [_hygiene_chunk(chunk) for chunk in chunks]
    capped_by_max = (
        effective_tail_linger_sec < requested_tail_linger_sec
    )
    if gap_clamped or capped_by_max:
        if warnings_out is not None and (
            "tail_linger_clamped" not in warnings_out
        ):
            warnings_out.append("tail_linger_clamped")
        if tail_linger_note_out is not None:
            reason = "max_0.25" if capped_by_max and not gap_clamped else gap_reason
            tail_linger_note_out.append(
                f"tail_linger_clamped: requested "
                f"{requested_tail_linger_sec:.2f}s, effective "
                f"{effective_tail_linger_sec:.2f}s ({reason})"
            )
    return chunks
````

## File: vf-captions/src/vf_captions/cli.py
````python
"""Command line interface for vf-captions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

configure_clean_cli()

from .mcp_server import (  # noqa: E402
    captions_generate_impl,
    captions_health_impl,
    captions_presets_impl,
    captions_render_impl,
    captions_suggest_smart_impl,
)
from .pipeline import replay_captions_project  # noqa: E402


def _parse_range(raw: str) -> dict[str, Any]:
    parts = raw.split(":")
    if len(parts) not in {2, 3}:
        raise ValueError(f"invalid range: {raw!r}; use START:END[:PRESET]")
    payload: dict[str, Any] = {
        "start_sec": float(parts[0]),
        "end_sec": float(parts[1]),
    }
    if len(parts) == 3 and parts[2]:
        payload["preset"] = parts[2]
    return payload


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _parse_text_corrections(raw: str) -> dict[str, str]:
    text = raw
    if raw.startswith("@"):
        text = Path(raw[1:]).read_text(encoding="utf-8-sig")
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("--text-corrections must be a JSON object")
    return {str(key): str(value) for key, value in payload.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-captions")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health")

    presets_parser = subparsers.add_parser("presets")
    presets_parser.add_argument(
        "--orientation",
        choices=("all", "16:9", "9:16"),
        default="all",
    )
    presets_parser.add_argument(
        "--include-legacy",
        action="store_true",
    )

    suggest_parser = subparsers.add_parser("suggest-smart")
    suggest_parser.add_argument("--job-state", default="")
    suggest_parser.add_argument("--video", default="")
    suggest_parser.add_argument("--transcript", default="")
    suggest_parser.add_argument("--hook-window", type=float, default=30.0)
    suggest_parser.add_argument("--max-moments", type=int, default=0)
    suggest_parser.add_argument("--max-coverage", type=float, default=0.28)
    suggest_parser.add_argument("--style-rotation", default="")
    suggest_parser.add_argument("--min-gap", type=float, default=18.0)
    suggest_parser.add_argument(
        "--hook-preset",
        default="opus_punch",
    )
    suggest_parser.add_argument(
        "--body-preset",
        default="editorial_gold",
    )

    generate_parser = subparsers.add_parser("generate")
    generate_parser.add_argument("--output-dir", required=True)
    generate_parser.add_argument("--job-state", default="")
    generate_parser.add_argument("--video", default="")
    generate_parser.add_argument("--transcript", default="")
    generate_parser.add_argument("--preset", default="auto")
    generate_parser.add_argument(
        "--range",
        action="append",
        default=[],
        dest="ranges",
        help="START:END[:PRESET]",
    )
    generate_parser.add_argument(
        "--mode",
        choices=("", "full", "first_30s", "smart", "ranges"),
        default="",
        dest="caption_mode",
    )
    generate_parser.add_argument(
        "--first-seconds",
        type=float,
        default=30.0,
    )
    generate_parser.add_argument(
        "--min-gap-sec", type=float, default=18.0, dest="min_gap_sec"
    )
    generate_parser.add_argument(
        "--smart-max-moments",
        type=int,
        default=0,
    )
    generate_parser.add_argument(
        "--smart-hook-preset",
        default="",
    )
    generate_parser.add_argument(
        "--tail-linger",
        type=float,
        default=0.22,
    )
    generate_parser.add_argument(
        "--min-last-word",
        type=float,
        default=0.22,
    )
    generate_parser.add_argument(
        "--offset-ms",
        type=int,
        default=0,
        dest="timing_offset_ms",
    )
    generate_parser.add_argument(
        "--align-words",
        choices=("off", "auto", "ctc"),
        default="off",
    )
    generate_parser.add_argument(
        "--highlight-mode",
        choices=("active_word", "karaoke_fill"),
        default="active_word",
    )
    generate_parser.add_argument("--max-words-per-line", type=int, default=0)
    generate_parser.add_argument("--max-lines", type=int, default=0)
    generate_parser.add_argument(
        "--uppercase",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    generate_parser.add_argument("--language", default="pt")
    generate_parser.add_argument("--glossary", default="")
    generate_parser.add_argument(
        "--allow-fallback-asr",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    generate_parser.add_argument("--project-name", default="")
    generate_parser.add_argument("--style-rotation", default="")
    generate_parser.add_argument("--exclude-terms", default="")
    generate_parser.add_argument("--theme", default="")
    generate_parser.add_argument("--theme-path", default="")
    generate_parser.add_argument("--channel-profile", default="")
    generate_parser.add_argument(
        "--allow-over-broll",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    generate_parser.add_argument(
        "--text-corrections",
        default="",
        help='JSON object {"team minis": "Gemini"} or @caminho.json',
    )
    generate_parser.add_argument(
        "--caption-size",
        choices=("", "pequena", "media", "grande"),
        default="",
        help="vazio: media em 16:9 / grande em 9:16",
    )
    generate_parser.add_argument(
        "--caption-position",
        choices=("", "bottom", "lower_third", "center"),
        default="",
        help="vazio: bottom em 16:9 / lower_third em 9:16",
    )
    generate_parser.add_argument("--size-rotation", default="")

    replay_parser = subparsers.add_parser("replay")
    replay_parser.add_argument("job_state")

    render_parser = subparsers.add_parser("render")
    render_parser.add_argument("kdenlive_path")
    render_parser.add_argument("output_mp4", nargs="?", default="")
    render_parser.add_argument(
        "--mode",
        choices=("preview", "final"),
        default="final",
    )
    render_parser.add_argument("--cpu", action="store_true")
    render_parser.add_argument(
        "--no-auto-suffix",
        action="store_true",
    )

    args = parser.parse_args(argv)
    if args.command == "health":
        return _print(captions_health_impl(""))
    if args.command == "presets":
        return _print(
            captions_presets_impl(
                args.orientation,
                args.include_legacy,
            )
        )
    if args.command == "suggest-smart":
        return _print(
            captions_suggest_smart_impl(
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                hook_window_sec=args.hook_window,
                max_moments=args.max_moments,
                max_coverage_ratio=args.max_coverage,
                min_gap_sec=args.min_gap,
                hook_preset=args.hook_preset,
                body_preset=args.body_preset,
                style_rotation=[
                    item.strip()
                    for item in args.style_rotation.split(",")
                    if item.strip()
                ]
                or None,
            )
        )
    if args.command == "generate":
        try:
            ranges = [
                _parse_range(raw) for raw in args.ranges
            ]
        except ValueError as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use START:END[:PRESET].",
                }
            )
        glossary = [
            item.strip()
            for item in args.glossary.split(",")
            if item.strip()
        ]
        try:
            text_corrections = (
                _parse_text_corrections(args.text_corrections)
                if args.text_corrections
                else None
            )
        except (OSError, ValueError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": 'Use --text-corrections \'{"de": "para"}\'.',
                }
            )
        return _print(
            captions_generate_impl(
                output_dir=args.output_dir,
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                preset=args.preset,
                ranges=ranges,
                caption_mode=args.caption_mode,
                first_seconds=args.first_seconds,
                smart_max_moments=args.smart_max_moments,
                min_gap_sec=args.min_gap_sec,
                smart_hook_preset=args.smart_hook_preset,
                highlight_mode=args.highlight_mode,
                max_words_per_line=args.max_words_per_line,
                max_lines=args.max_lines,
                uppercase=args.uppercase,
                tail_linger_sec=args.tail_linger,
                min_last_word_sec=args.min_last_word,
                timing_offset_ms=args.timing_offset_ms,
                align_words=args.align_words,
                language=args.language,
                glossary=glossary,
                allow_fallback_asr=args.allow_fallback_asr,
                project_name=args.project_name,
                text_corrections=text_corrections,
                exclude_terms=([
                    term.strip()
                    for term in args.exclude_terms.split(",")
                    if term.strip()
                ] if args.exclude_terms else None),
                theme=args.theme,
                theme_path=args.theme_path,
        channel_profile=args.channel_profile,
        allow_over_broll=args.allow_over_broll,
                caption_size=args.caption_size or None,
                caption_position=args.caption_position or None,
                size_rotation=[
                    item.strip()
                    for item in args.size_rotation.split(",")
                    if item.strip()
                ],
                style_rotation=[
                    item.strip()
                    for item in args.style_rotation.split(",")
                    if item.strip()
                ]
                or None,
            )
        )
    if args.command == "replay":
        try:
            replayed = replay_captions_project(Path(args.job_state))
        except ValueError as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": str(exc),
                    "fix_hint": (
                        "Gere as legendas uma vez para gravar o "
                        "replay_spec em manifests/captions.json."
                    ),
                }
            )
        return _print(
            {"ok": True, **replayed.model_dump(mode="json")}
        )
    if args.command == "render":
        return _print(
            captions_render_impl(
                kdenlive_path=args.kdenlive_path,
                output_mp4_path=args.output_mp4,
                mode=args.mode,
                use_nvenc=not args.cpu,
                auto_suffix_if_locked=not args.no_auto_suffix,
            )
        )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-captions/src/vf_captions/mcp_server.py
````python
"""FastMCP server for selective Kdenlive captions."""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
from collections.abc import Callable
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from vf_core import __version__ as vf_core_version
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
)
from vf_core.env import configure_clean_cli
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from vf_core.mcp_common import load_job_transcript
from vf_core.melt import find_melt
from vf_core.nvenc import probe_nvenc
from vf_core.profiles import load_channel_profile
from vf_core.transcript import resolve_transcript

from . import __version__
from .aligner import aligner_status
from .pipeline import (
    _occupancy_windows,
    generate_captions_project,
    render_captions_kdenlive,
)
from .presets import list_presets, preset_fonts_status
from .smart_selector import select_smart_caption_ranges

mcp = FastMCP("vf-captions", version=__version__)

_FIX_HINTS = {
    "missing_caption_input": (
        "Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."
    ),
    "unknown_caption_preset": (
        "Use auto, yt_clean, yt_bold_karaoke, yt_minimal_box, "
        "short_opus_yellow, short_opus_green ou short_clean_white."
    ),
    "overlapping_caption_ranges": (
        "Envie ranges sem sobreposição, ordenados por start_sec."
    ),
    "missing_caption_ranges": (
        "Informe ranges=[...] ou use caption_mode full/first_30s/smart."
    ),
    "invalid_first_seconds": "Use first_seconds > 0.",
    "aligner_unavailable": (
        "Instale vf-captions[align] ou use align_words off/auto."
    ),
    "empty_ass_events": (
        "Ajuste os ranges/preset: nenhuma palavra caiu nas faixas."
    ),
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/"
        "allow_fallback_asr=True."
    ),
    "asr_dependency_missing": (
        "Instale vf-captions[asr]/vf-core[asr] ou forneça o transcript."
    ),
    "invalid_transcript_schema": (
        "Regere o edited_transcript.json ou confira schema_version."
    ),
    "melt_not_found": (
        "Instale Kdenlive ou defina VF_MELT_PATH para render opt-in."
    ),
    "output_file_locked": (
        "Feche o arquivo no player/editor e tente novamente."
    ),
    "validation_error": "Revise os parâmetros da tool e os caminhos.",
    "media_error": "Confira FFmpeg/ffprobe, mídia e caminhos informados.",
}


def _error_code(exc: Exception) -> str:
    if isinstance(exc, CoreMediaError):
        if exc.code in {"melt_not_found", "output_file_locked"}:
            return exc.code
        return "media_error"
    if isinstance(exc, FileNotFoundError):
        if "transcript_not_found" in str(exc):
            return "transcript_not_found"
        return "media_error"
    if isinstance(exc, PermissionError):
        return "output_file_locked"
    message = str(exc)
    for code in (
        "missing_caption_input",
        "unknown_caption_preset",
        "overlapping_caption_ranges",
        "missing_caption_ranges",
        "invalid_first_seconds",
        "aligner_unavailable",
        "empty_ass_events",
        "transcript_not_found",
        "asr_dependency_missing",
        "invalid_transcript_schema",
        "melt_not_found",
        "output_file_locked",
        "validation_error",
        "media_error",
    ):
        if code in message:
            return code
    if isinstance(exc, (ValueError, TypeError)):
        return "validation_error"
    return "media_error"


def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]:
    code = _error_code(exc)
    return {
        "ok": False,
        "error_code": code,
        "message": f"{type(exc).__name__}: {exc}",
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["media_error"]),
    }


def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]:
    signature = inspect.signature(fn)

    @wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            return _tool_error(fn, exc)

    guarded.__signature__ = signature  # type: ignore[attr-defined]
    return guarded


def _health_payload() -> dict[str, Any]:
    ffmpeg: str | None = None
    ffprobe: str | None = None
    nvenc_payload: dict[str, object] | None = None
    try:
        ffmpeg = find_ffmpeg()
    except CoreMediaError:
        pass
    try:
        ffprobe = find_ffprobe()
    except CoreMediaError:
        pass
    try:
        nvenc_payload = asdict(probe_nvenc())
    except CoreMediaError:
        pass
    melt = find_melt()
    return {
        "ok": bool(ffmpeg and ffprobe),
        "version": __version__,
        "vf_core_version": vf_core_version,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "melt_path": str(melt) if melt is not None else None,
        "melt_ok": melt is not None,
        "nvenc": nvenc_payload,
        "preset_fonts_status": preset_fonts_status(),
        "asr_available": (
            importlib.util.find_spec("faster_whisper") is not None
        ),
        "aligner": aligner_status(),
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


def _read_transcript(path: Path) -> EditedTranscript:
    if not path.is_file():
        raise FileNotFoundError("transcript_not_found")
    try:
        return read_json_model(path, EditedTranscript)
    except ValueError as exc:
        raise ValueError("invalid_transcript_schema") from exc


def _suggest_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> EditedTranscript:
    if not job_state_path and not video_path:
        raise ValueError("missing_caption_input")
    if job_state_path:
        if not transcript_path:
            loaded = load_job_transcript(job_state_path)
            if loaded is not None:
                return loaded
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = job_path.parent / path
        return _read_transcript(path)
    video = Path(video_path).expanduser().resolve()
    if transcript_path:
        return _read_transcript(Path(transcript_path).expanduser())
    transcript, _ = resolve_transcript(
        video,
        work_dir=video.parent,
    )
    return transcript


@tool_guard
def captions_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, fonts, ASR and package versions."""
    return _health_payload()


@mcp.tool
def captions_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, fonts, ASR and package versions."""
    return captions_health_impl(work_dir)


@tool_guard
def captions_presets_impl(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    include_legacy: bool = False,
) -> dict[str, Any]:
    """List the five elegant caption presets by orientation."""
    presets = list_presets(
        orientation,
        include_legacy=include_legacy,
    )
    return {
        "ok": True,
        "orientation": orientation,
        "include_legacy": include_legacy,
        "presets": [
            preset.model_dump(mode="json") for preset in presets
        ],
    }


@mcp.tool
def captions_presets(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    include_legacy: bool = False,
) -> dict[str, Any]:
    """List the five elegant caption presets by orientation."""
    return captions_presets_impl(orientation, include_legacy)


@tool_guard
def captions_generate_impl(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    preset: str = "auto",
    ranges: list[dict[str, Any]] | None = None,
    caption_mode: Literal[
        "",
        "full",
        "first_30s",
        "smart",
        "ranges",
    ] = "",
    first_seconds: float = 30.0,
    smart_max_moments: int = 0,
    smart_max_coverage: float = 0.28,
    min_gap_sec: float = 18.0,
    smart_hook_window_sec: float = 30.0,
    smart_hook_preset: str = "",
    style_rotation: list[str] | None = None,
    highlight_mode: Literal["active_word", "karaoke_fill"] = "active_word",
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    align_words: Literal["off", "auto", "ctc"] = "off",
    language: str = "pt",
    glossary: list[str] | None = None,
    allow_fallback_asr: bool = True,
    project_name: str = "",
    text_corrections: dict[str, str] | None = None,
    exclude_terms: list[str] | None = None,
    theme: str = "",
    theme_path: str = "",
    channel_profile: str = "",
    allow_over_broll: bool | None = None,
    caption_size: Literal["", "pequena", "media", "grande"] = "",
    caption_position: Literal[
        "", "bottom", "lower_third", "center"
    ] = "",
    size_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a Kdenlive-first caption project without intermediate MP4.

    Sem caption_size/caption_position explícitos: 16:9 usa media+bottom e
    9:16 usa grande+lower_third; overrides explícitos sempre vencem.
    """
    result = generate_captions_project(
        output_dir=Path(output_dir),
        job_state_path=(
            Path(job_state_path) if job_state_path else None
        ),
        video_path=Path(video_path) if video_path else None,
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        preset=preset,
        ranges=ranges or (),
        caption_mode=caption_mode or None,
        first_seconds=first_seconds,
        smart_max_moments=smart_max_moments,
        smart_max_coverage=smart_max_coverage,
        min_gap_sec=min_gap_sec,
        smart_hook_window_sec=smart_hook_window_sec,
        smart_hook_preset=smart_hook_preset,
        highlight_mode=highlight_mode,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        tail_linger_sec=tail_linger_sec,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        align_words=align_words,
        language=language,
        glossary=glossary or (),
        allow_fallback_asr=allow_fallback_asr,
        project_name=project_name,
        text_corrections=text_corrections,
        exclude_terms=exclude_terms,
        theme=theme,
        theme_path=theme_path,
        channel_profile=channel_profile,
        allow_over_broll=allow_over_broll,
        caption_size=caption_size or None,
        caption_position=caption_position or None,
        size_rotation=size_rotation or (),
        style_rotation=style_rotation or (),
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def captions_generate(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    preset: str = "auto",
    ranges: list[dict[str, Any]] | None = None,
    caption_mode: Literal[
        "",
        "full",
        "first_30s",
        "smart",
        "ranges",
    ] = "",
    first_seconds: float = 30.0,
    smart_max_moments: int = 0,
    smart_max_coverage: float = 0.28,
    min_gap_sec: float = 18.0,
    smart_hook_window_sec: float = 30.0,
    smart_hook_preset: str = "",
    style_rotation: list[str] | None = None,
    highlight_mode: Literal["active_word", "karaoke_fill"] = "active_word",
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    align_words: Literal["off", "auto", "ctc"] = "off",
    language: str = "pt",
    glossary: list[str] | None = None,
    allow_fallback_asr: bool = True,
    project_name: str = "",
    text_corrections: dict[str, str] | None = None,
    exclude_terms: list[str] | None = None,
    theme: str = "",
    theme_path: str = "",
    channel_profile: str = "",
    allow_over_broll: bool | None = None,
    caption_size: Literal["", "pequena", "media", "grande"] = "",
    caption_position: Literal[
        "", "bottom", "lower_third", "center"
    ] = "",
    size_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a Kdenlive-first caption project without intermediate MP4.

    Sem caption_size/caption_position explícitos: 16:9 usa media+bottom e
    9:16 usa grande+lower_third; overrides explícitos sempre vencem.
    """
    return captions_generate_impl(
        output_dir=output_dir,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        preset=preset,
        ranges=ranges,
        caption_mode=caption_mode,
        first_seconds=first_seconds,
        smart_max_moments=smart_max_moments,
        smart_max_coverage=smart_max_coverage,
        min_gap_sec=min_gap_sec,
        smart_hook_window_sec=smart_hook_window_sec,
        smart_hook_preset=smart_hook_preset,
        highlight_mode=highlight_mode,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        tail_linger_sec=tail_linger_sec,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        align_words=align_words,
        language=language,
        glossary=glossary,
        allow_fallback_asr=allow_fallback_asr,
        project_name=project_name,
        text_corrections=text_corrections,
        style_rotation=style_rotation,
        exclude_terms=exclude_terms,
        theme=theme,
        theme_path=theme_path,
        channel_profile=channel_profile,
        allow_over_broll=allow_over_broll,
        caption_size=caption_size,
        caption_position=caption_position,
        size_rotation=size_rotation,
    )


@tool_guard
def captions_suggest_smart_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    hook_window_sec: float = 30.0,
    max_moments: int = 0,
    max_coverage_ratio: float = 0.28,
    min_gap_sec: float = 18.0,
    hook_preset: str = "opus_punch",
    body_preset: str = "editorial_gold",
    style_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Suggest smart caption moments without writing project files."""
    transcript = _suggest_transcript(
        job_state_path,
        video_path,
        transcript_path,
    )
    suggest_kwargs: dict[str, Any] = {}
    if job_state_path:
        _job_path = Path(job_state_path).expanduser()
        try:
            _job = read_json_model(_job_path, JobState)
        except Exception:  # noqa: BLE001 - windows are best-effort
            _job = None
        if _job is not None:
            _profile = None
            _profile_name = str(
                getattr(_job, "channel_profile", "") or ""
            )
            if _profile_name:
                try:
                    _profile = load_channel_profile(
                        _profile_name,
                        search_from=_job_path.resolve().parent,
                    )
                except Exception:  # noqa: BLE001 - unknown profile: defaults
                    _profile = None
            if _profile is not None:
                suggest_kwargs["captions_per_minute"] = (
                    _profile.smart_captions_per_min
                )
            suggest_kwargs["blocked_windows"] = _occupancy_windows(
                _job, _job_path, ("V3", "V4"), "motion"
            )
            _allow_over = bool(
                getattr(_profile, "captions_allow_over_broll", False)
            )
            suggest_kwargs["soft_windows"] = (
                []
                if _allow_over
                else _occupancy_windows(
                    _job, _job_path, ("V2",), "broll"
                )
            )
    moments = select_smart_caption_ranges(
        transcript,
        hook_window_sec=hook_window_sec,
        max_moments=max_moments,
        max_coverage_ratio=max_coverage_ratio,
        min_gap_sec=min_gap_sec,
        hook_preset=hook_preset,
        body_preset=body_preset,
        style_rotation=style_rotation or (),
        **suggest_kwargs,
    )
    total = sum(
        moment.end_sec - moment.start_sec for moment in moments
    )
    duration = transcript.edited_duration_sec
    return {
        "ok": True,
        "moments": [
            moment.model_dump(mode="json") for moment in moments
        ],
        "suggested_ranges": [
            {
                "start_sec": moment.start_sec,
                "end_sec": moment.end_sec,
                "preset": moment.preset,
            }
            for moment in moments
        ],
        "hook_count": sum(
            1 for moment in moments if moment.is_hook
        ),
        "total_captioned_sec": total,
        "coverage_ratio": (
            total / duration if duration > 0 else 0.0
        ),
    }


@mcp.tool
def captions_suggest_smart(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    hook_window_sec: float = 30.0,
    max_moments: int = 0,
    max_coverage_ratio: float = 0.28,
    min_gap_sec: float = 18.0,
    hook_preset: str = "opus_punch",
    body_preset: str = "editorial_gold",
    style_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Suggest smart caption moments without writing project files."""
    return captions_suggest_smart_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        hook_window_sec=hook_window_sec,
        max_moments=max_moments,
        max_coverage_ratio=max_coverage_ratio,
        min_gap_sec=min_gap_sec,
        hook_preset=hook_preset,
        body_preset=body_preset,
        style_rotation=style_rotation,
    )


@tool_guard
def captions_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a caption .kdenlive to MP4 explicitly via melt."""
    result = render_captions_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def captions_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a caption .kdenlive to MP4 explicitly via melt."""
    return captions_render_impl(
        kdenlive_path,
        output_mp4_path,
        mode,
        use_nvenc,
        auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-captions-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="print the health JSON and exit",
    )
    args = parser.parse_args(argv)
    if args.check:
        payload = run_self_check()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-captions/src/vf_captions/models.py
````python
"""Pydantic contracts for selective caption generation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)
from vf_core.contracts import CaptionPosition, CaptionSize

from .presets import CaptionStylePreset

CaptionMode = Literal["full", "first_30s", "smart", "ranges"]


class SmartCaptionMoment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    score: float
    is_hook: bool = False
    preset: str = ""
    text: str = ""
    signals: list[str] = Field(default_factory=list)
    caption_size: CaptionSize | None = None
    caption_position: CaptionPosition | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> SmartCaptionMoment:
        if self.end_sec <= self.start_sec:
            raise ValueError("moment_invalid_bounds")
        return self


class CaptionRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    preset: str = ""
    caption_size: CaptionSize | None = None
    caption_position: CaptionPosition | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> CaptionRange:
        if self.end_sec <= self.start_sec:
            raise ValueError("range_invalid_bounds")
        return self


class CaptionWordTiming(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(
        validation_alias=AliasChoices("text", "word"),
    )
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    line_index: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _check_bounds(self) -> CaptionWordTiming:
        if self.end_sec < self.start_sec:
            raise ValueError("word_invalid_bounds")
        return self


class CaptionChunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    words: list[CaptionWordTiming] = Field(min_length=1)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    preset: CaptionStylePreset
    avoid_bottom_overlap: bool = False
    caption_size: CaptionSize | None = None
    caption_position: CaptionPosition | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> CaptionChunk:
        if self.end_sec < self.start_sec:
            raise ValueError("chunk_invalid_bounds")
        return self


class CaptionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    source_video: str = ""
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps_num: int = Field(default=30, gt=0)
    fps_den: int = Field(default=1, gt=0)
    preset: str = "auto"
    caption_size: CaptionSize = "media"
    caption_position: CaptionPosition = "bottom"
    sizes_used: list[str] = Field(default_factory=list)
    caption_mode: CaptionMode = "full"
    highlight_mode: Literal["active_word", "karaoke_fill"] = "active_word"
    tail_linger_sec: float = Field(default=0.22, ge=0.0)
    timing_offset_ms: int = 0
    selected_moments: list[SmartCaptionMoment] = Field(
        default_factory=list
    )
    range_presets: list[dict[str, Any]] = Field(default_factory=list)
    reused_cut_alignments: int = Field(default=0, ge=0)
    reused_cut_alignments_unit: str = "sentences"
    reused_cut_words_count: int = Field(default=0, ge=0)
    selection_diff: list[dict[str, Any]] = Field(default_factory=list)
    collision_shifts: int = Field(default=0, ge=0)
    clamped_chunks_count: int = Field(default=0, ge=0)
    chunks: list[CaptionChunk] = Field(default_factory=list)
    dialogue_count: int = Field(default=0, ge=0)


class CaptionGenerateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kdenlive_path: str = ""
    ass_path: str = ""
    srt_path: str = ""
    manifest_path: str = ""
    job_state_path: str = ""
    caption_plan_path: str = ""
    preset_used: str = ""
    chunk_count: int = Field(default=0, ge=0)
    dialogue_count: int = Field(default=0, ge=0)
    transcript_origin: str = ""
    alignment_applied: bool = False
    aligned_sentences: int = Field(default=0, ge=0)
    reused_cut_alignments: int = Field(default=0, ge=0)
    reused_cut_alignments_unit: str = "sentences"
    reused_cut_words_count: int = Field(default=0, ge=0)
    selection_diff: list[dict[str, Any]] = Field(default_factory=list)
    collision_shifts: int = Field(default=0, ge=0)
    clamped_chunks_count: int = Field(default=0, ge=0)
    reuse_reason: str = ""
    effective_tail_linger_sec: float = Field(default=0.0, ge=0.0)
    tail_linger_note: str = ""
    warnings: list[str] = Field(default_factory=list)
    range_presets: list[dict[str, Any]] = Field(default_factory=list)
    alignment_reason: str = ""
    caption_mode: CaptionMode = "full"
    caption_size: CaptionSize = "media"
    caption_position: CaptionPosition = "bottom"
    sizes_used: list[str] = Field(default_factory=list)
    selected_moments: list[SmartCaptionMoment] = Field(
        default_factory=list
    )
````

## File: vf-captions/src/vf_captions/pipeline.py
````python
"""Kdenlive-first caption pipeline with opt-in MP4 rendering."""

from __future__ import annotations

import json
import tempfile
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import ValidationError
from vf_core.audio import read_wav_mono_float32
from vf_core.contracts import (
    AssetEntry,
    CaptionPosition,
    CaptionSize,
    EditedTranscript,
    JobState,
    StageManifest,
    load_audio_envelope,
    read_json_model,
    write_json_atomic,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
    upsert_stage_manifest,
)
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.profiles import load_channel_profile
from vf_core.themes import load_brand_theme
from vf_core.timeline_occupancy import load_timeline_occupancy
from vf_core.transcript import (
    resolve_transcript,
    sanitize_transcript_text,
)
from vf_core.workspace import (
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    resolve_or_copy_job_state,
    resolve_target_kdenlive_path,
)

from .aligner import (
    _extract_window,
    align_transcript_ranges,
    clamp_chunks_to_edited_audio,
)
from .ass_writer import (
    dialogue_count,
    write_captions_files,
)
from .chunker import build_caption_chunks
from .models import (
    CaptionChunk,
    CaptionGenerateResult,
    CaptionMode,
    CaptionPlan,
    CaptionRange,
    SmartCaptionMoment,
)
from .smart_selector import (
    select_first_seconds_range,
    select_smart_caption_ranges,
)

HighlightMode = Literal["active_word", "karaoke_fill"]


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _load_transcript(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> tuple[EditedTranscript, Path]:
    raw = (
        str(transcript_path)
        if transcript_path is not None
        else job.edited_transcript_path
    )
    if not raw:
        raise FileNotFoundError("transcript_not_found")
    path = _resolve_path(job_path.parent, raw)
    if not path.is_file():
        raise FileNotFoundError("transcript_not_found")
    try:
        transcript = read_json_model(path, EditedTranscript)
    except (ValidationError, ValueError) as exc:
        raise ValueError("invalid_transcript_schema") from exc
    return transcript, path.resolve()


def _project_geometry(
    job: JobState,
    job_path: Path,
    transcript: EditedTranscript,
) -> tuple[int, int, int, int]:
    if not job.base_timeline_path:
        return (
            transcript.width,
            transcript.height,
            transcript.fps_num,
            transcript.fps_den,
        )
    base_path = _resolve_path(
        job_path.parent,
        job.base_timeline_path,
    )
    base = read_json_model(base_path, BaseTimeline)
    return (
        base.profile.width,
        base.profile.height,
        base.profile.fps_num,
        base.profile.fps_den,
    )


def _project_stem(
    job: JobState,
    project_name: str,
) -> str:
    if project_name:
        name = project_name
        if name.endswith(".kdenlive"):
            name = name[: -len(".kdenlive")]
        return name
    return f"{Path(job.source_video).stem}_captions"


def _prepare_job_copy(
    job_path: Path,
    output_dir: Path,
) -> Path:
    return resolve_or_copy_job_state(job_path, output_dir)


def _standalone_job(
    output_dir: Path,
    video_path: Path,
    transcript_path: Path,
) -> tuple[JobState, Path]:
    base = base_timeline_from_video(video_path)
    base_path = output_dir / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id=output_dir.name or "captions",
        project_dir=str(output_dir),
        source_video=str(video_path.expanduser().resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=[],
        manifests={},
    )
    job_path = output_dir / "job_state.json"
    write_json_atomic(job_path, job)
    return job, job_path


def _find_cut_aligned_words(
    job_path: Path,
    extra_dirs: Sequence[Path] = (),
    *,
    job: JobState | None = None,
) -> Path | None:
    """Locate vf-cut's ``aligned_words.json`` near the job state."""
    candidates: list[Path] = []
    if job is not None and job.cut_aligned_words_path:
        candidates.append(
            _resolve_path(job_path.parent, job.cut_aligned_words_path)
        )
    for base in [job_path.parent, *extra_dirs]:
        candidates.extend(
            [
                base / "aligned_words.json",
                base / "work" / "aligned_words.json",
                base.parent / "work" / "aligned_words.json",
            ]
        )
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None


def _range_presets(
    computed_ranges: Sequence[CaptionRange],
    selected_moments: Sequence[SmartCaptionMoment],
) -> list[dict[str, Any]]:
    if selected_moments:
        return [
            {
                "start_sec": moment.start_sec,
                "end_sec": moment.end_sec,
                "preset": moment.preset,
            }
            for moment in selected_moments
        ]
    return [
        {
            "start_sec": item.start_sec,
            "end_sec": item.end_sec,
            "preset": item.preset,
        }
        for item in computed_ranges
    ]


def _windows_overlap(
    start_sec: float,
    end_sec: float,
    windows: Sequence[tuple[float, float]],
) -> bool:
    return any(
        start_sec < window_end and end_sec > window_start
        for window_start, window_end in windows
    )


def _selection_diff(
    suggested: Sequence[SmartCaptionMoment],
    selected: Sequence[SmartCaptionMoment],
    blocked_windows: Sequence[tuple[float, float]],
    soft_windows: Sequence[tuple[float, float]],
) -> list[dict[str, Any]]:
    """Explain suggested moments dropped or substituted by collisions.

    ``suggested`` is the unconstrained smart selection; anything not
    present in the final ``selected`` list is reported with a
    ``collision_v3`` (motion V3/V4), ``collision_v2`` (B-roll V2) or
    ``substituted`` reason, plus the overlapping replacement when one
    exists.
    """
    selected_keys = {
        (round(item.start_sec, 3), round(item.end_sec, 3))
        for item in selected
    }
    diff: list[dict[str, Any]] = []
    for moment in suggested:
        key = (round(moment.start_sec, 3), round(moment.end_sec, 3))
        if key in selected_keys:
            continue
        if _windows_overlap(
            moment.start_sec, moment.end_sec, blocked_windows
        ):
            reason = "collision_v3"
        elif _windows_overlap(
            moment.start_sec, moment.end_sec, soft_windows
        ):
            reason = "collision_v2"
        else:
            reason = "substituted"
        entry: dict[str, Any] = {
            "start_sec": moment.start_sec,
            "end_sec": moment.end_sec,
            "text": moment.text,
            "preset": moment.preset,
            "is_hook": moment.is_hook,
            "reason": reason,
        }
        replacement = next(
            (
                item
                for item in selected
                if item.start_sec < moment.end_sec
                and item.end_sec > moment.start_sec
            ),
            None,
        )
        if replacement is not None:
            entry["replaced_by"] = {
                "start_sec": replacement.start_sec,
                "end_sec": replacement.end_sec,
            }
        diff.append(entry)
    return diff


def _reused_cut_words_count(
    transcript: EditedTranscript,
    windows: Sequence[tuple[float, float]],
    alignment: Mapping[str, object],
) -> int:
    """Words whose timing was reused from the vf-cut alignments.

    ``reused_cut_alignments`` counts sentences; when every
    intersecting sentence was reused, all of its words count. In
    mixed alignments only embedded-CTC words are attributable.
    """
    reused = int(alignment.get("reused_cut_alignments", 0) or 0)
    if reused <= 0:
        return 0
    intersecting = [
        sentence
        for sentence in transcript.sentences
        if sentence.words
        and _windows_overlap(
            sentence.edited_start_sec,
            sentence.edited_end_sec,
            windows,
        )
    ]
    if not intersecting:
        return 0
    if reused >= len(intersecting):
        return sum(len(sentence.words) for sentence in intersecting)
    return sum(
        1
        for sentence in intersecting
        for word in sentence.words
        if getattr(word, "timing_source", "whisper") == "ctc"
    )


def _unique_presets(
    chunks: Sequence[CaptionChunk],
) -> str:
    names: list[str] = []
    for chunk in chunks:
        name = chunk.preset.name
        if name not in names:
            names.append(name)
    return ",".join(names)


def _dialogue_wav_candidates(
    job: JobState,
    job_path: Path,
    output: Path,
) -> list[Path]:
    candidates = [
        output / "assets" / "audio" / "dialogue_a1_norm.wav",
        job_path.parent / "assets" / "audio" / "dialogue_a1_norm.wav",
    ]
    audio_manifest = (job.manifests or {}).get("audio")
    if audio_manifest:
        try:
            payload = json.loads(
                _resolve_path(
                    job_path.parent, str(audio_manifest)
                ).read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            payload = {}
        assets = payload.get("assets") if isinstance(payload, dict) else None
        if isinstance(assets, list):
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                raw = str(asset.get("path") or "")
                if raw.endswith("dialogue_a1_norm.wav"):
                    candidates.append(
                        _resolve_path(job_path.parent, raw)
                    )
    return candidates


def _load_edited_audio_16k(
    job: JobState,
    job_path: Path,
    output: Path,
    *,
    needed_until_sec: float | None = None,
) -> tuple[Any, int] | None:
    """Edited-timeline mono 16 kHz audio, best-effort (or ``None``).

    Prefers ``dialogue_a1_norm.wav``; otherwise rebuilds the edited
    track by concatenating the BaseTimeline audio clip slices from
    the source video. Any failure leaves caption timing untouched.
    """
    try:
        for candidate in _dialogue_wav_candidates(job, job_path, output):
            if candidate.is_file():
                return read_wav_mono_float32(candidate)
        if not job.base_timeline_path:
            return None
        base_path = _resolve_path(
            job_path.parent, job.base_timeline_path
        )
        base = read_json_model(base_path, BaseTimeline)
        source = _resolve_path(
            job_path.parent, job.base_video or job.source_video
        )
        if not source.is_file():
            return None
        fps = base.profile.fps_num / max(1, base.profile.fps_den)
        clips = [
            clip
            for track in base.tracks
            if track.kind == "audio"
            for clip in track.clips
        ]
        if not clips:
            return None
        clips.sort(key=lambda clip: clip.timeline_in_frame)
        total_frames = max(
            clip.timeline_in_frame + clip.duration_frames
            for clip in clips
        )
        if needed_until_sec is not None:
            cap_frames = int(needed_until_sec * fps) + 1
            total_frames = min(total_frames, cap_frames)
            clips = [
                clip
                for clip in clips
                if clip.timeline_in_frame / fps < needed_until_sec
            ]
        buffer = np.zeros(
            int(total_frames / fps * 16000) + 16000, dtype=np.float64
        )
        for clip in clips:
            src_start = clip.source_in_frame / fps
            src_end = src_start + clip.duration_frames / fps
            with tempfile.NamedTemporaryFile(
                suffix=".wav", delete=False
            ) as handle:
                wav_path = Path(handle.name)
            try:
                _extract_window(source, src_start, src_end, wav_path)
                segment, _sr = read_wav_mono_float32(wav_path)
            finally:
                wav_path.unlink(missing_ok=True)
            offset = int(clip.timeline_in_frame / fps * 16000)
            segment = np.asarray(segment, dtype=np.float64).reshape(-1)
            end = min(buffer.size, offset + segment.size)
            if offset < buffer.size and end > offset:
                buffer[offset:end] = segment[: end - offset]
        return buffer, 16000
    except Exception:  # noqa: BLE001 - acoustic clamp is best-effort
        return None

def _motion_bottom_windows(
    job: JobState,
    job_path: Path,
) -> list[tuple[float, float]]:
    """Windows of motion assets sitting in the bottom screen zone."""
    raw = (job.manifests or {}).get("motion")
    if not raw:
        return []
    manifest_path = _resolve_path(job_path.parent, raw)
    if not manifest_path.is_file():
        return []
    try:
        manifest = read_json_model(manifest_path, StageManifest)
    except ValueError:
        return []
    return [
        (float(asset.start_sec), float(asset.end_sec))
        for asset in manifest.assets
        if asset.screen_zone == "bottom"
        and asset.end_sec > asset.start_sec
    ]


def _occupancy_windows(
    job: JobState,
    job_path: Path,
    tracks: tuple[str, ...],
    stage: str,
) -> list[tuple[float, float]]:
    """Occupied windows from the shared bus, manifest fallback."""
    try:
        occupancy = load_timeline_occupancy(job_path)
    except Exception:  # noqa: BLE001 - best-effort bus read
        occupancy = None
    if occupancy is not None and occupancy.windows:
        return occupancy.intervals(tracks=tracks)  # type: ignore[arg-type]
    return _manifest_stage_windows(job, job_path, stage)


def _manifest_stage_windows(
    job: JobState,
    job_path: Path,
    stage: str,
) -> list[tuple[float, float]]:
    """Approved asset windows of one stage manifest (best-effort)."""
    raw = (job.manifests or {}).get(stage)
    if not raw:
        return []
    manifest_path = _resolve_path(job_path.parent, raw)
    if not manifest_path.is_file():
        return []
    try:
        manifest = read_json_model(manifest_path, StageManifest)
    except ValueError:
        return []
    return [
        (float(asset.start_sec), float(asset.end_sec))
        for asset in manifest.assets
        if asset.approved and asset.end_sec > asset.start_sec
    ]

def generate_captions_project(
    *,
    output_dir: Path,
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    preset: str = "auto",
    ranges: Sequence[CaptionRange | dict[str, Any]] = (),
    caption_mode: CaptionMode | None = None,
    first_seconds: float = 30.0,
    smart_max_moments: int = 0,
    smart_max_coverage: float = 0.28,
    min_gap_sec: float = 18.0,
    smart_hook_window_sec: float = 30.0,
    smart_hook_preset: str = "",
    highlight_mode: HighlightMode = "active_word",
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    align_words: Literal["off", "auto", "ctc"] = "off",
    language: str = "pt",
    glossary: Sequence[str] = (),
    allow_fallback_asr: bool = True,
    project_name: str = "",
    text_corrections: Mapping[str, str] | None = None,
    style_rotation: Sequence[str] = (),
    exclude_terms: Sequence[str] | None = None,
    theme: str = "",
    theme_path: str = "",
    channel_profile: str = "",
    allow_over_broll: bool | None = None,
    caption_size: CaptionSize | None = None,
    caption_position: CaptionPosition | None = None,
    size_rotation: Sequence[CaptionSize] = (),
) -> CaptionGenerateResult:
    _gen_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_caption_input")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    if job_state_path is not None:
        job_path = _prepare_job_copy(
            Path(job_state_path),
            output,
        )
        job = read_json_model(job_path, JobState)
        transcript, resolved_transcript = _load_transcript(
            job,
            job_path,
            Path(transcript_path) if transcript_path else None,
        )
    else:
        video = Path(str(video_path)).expanduser().resolve()
        transcript, resolved_transcript = resolve_transcript(
            video,
            transcript_path=transcript_path,
            work_dir=output / "work",
            language=language,
            glossary=glossary,
            allow_fallback_asr=allow_fallback_asr,
        )
        job, job_path = _standalone_job(
            output,
            video,
            resolved_transcript,
        )

    _job_glossary = tuple(
        str(term)
        for term in (getattr(job, "glossary", []) or [])
        if str(term).strip()
    )
    _job_corrections = dict(
        getattr(job, "text_corrections", {}) or {}
    )
    effective_text_corrections: dict[str, str] = {
        **_job_corrections,
        **dict(text_corrections or {}),
    }
    _effective_glossary = tuple(
        dict.fromkeys(
            [
                *_job_glossary,
                *(
                    str(term)
                    for term in glossary
                    if str(term).strip()
                ),
            ]
        )
    )
    if _job_glossary or _job_corrections:
        transcript = sanitize_transcript_text(
            transcript,
            glossary=_effective_glossary,
            replacements=effective_text_corrections or None,
        )
    explicit_ranges = [
        raw_range
        if isinstance(raw_range, CaptionRange)
        else CaptionRange.model_validate(raw_range)
        for raw_range in ranges
    ]
    effective_mode: CaptionMode = (
        caption_mode
        if caption_mode is not None
        else ("ranges" if explicit_ranges else "full")
    )
    selected_moments: list[SmartCaptionMoment] = []
    selection_diff: list[dict[str, Any]] = []
    computed_ranges = explicit_ranges
    _job_profile = None
    _effective_profile_name = channel_profile or str(
        getattr(job, "channel_profile", "") or ""
    )
    if _effective_profile_name:
        _job_profile = load_channel_profile(
            _effective_profile_name, search_from=job_path.parent
        )
    effective_allow_over_broll = (
        allow_over_broll
        if allow_over_broll is not None
        else bool(
            getattr(_job_profile, "captions_allow_over_broll", False)
        )
    )
    _portrait = transcript.height > transcript.width
    if caption_size is not None:
        effective_caption_size: CaptionSize = caption_size
    elif _portrait:
        effective_caption_size = "grande"
    elif _job_profile is not None:
        effective_caption_size = _job_profile.caption_size
    else:
        effective_caption_size = "media"
    if caption_position is not None:
        effective_caption_position: CaptionPosition = caption_position
    elif _portrait:
        effective_caption_position = "lower_third"
    elif _job_profile is not None:
        effective_caption_position = _job_profile.caption_position
    else:
        effective_caption_position = "bottom"
    rotation_sizes = [item for item in size_rotation if item]
    for _size in rotation_sizes:
        if _size not in ("pequena", "media", "grande"):
            raise ValueError("invalid_caption_size")
    if effective_mode == "ranges":
        if not explicit_ranges:
            raise ValueError("missing_caption_ranges")
    elif effective_mode == "full":
        computed_ranges = []
    elif effective_mode == "first_30s":
        computed_ranges = select_first_seconds_range(
            transcript,
            first_seconds=first_seconds,
            preset=preset,
        )
        if not computed_ranges:
            raise ValueError("empty_ass_events")
    else:
        blocked_windows = _occupancy_windows(
            job, job_path, ("V3", "V4"), "motion"
        )
        soft_windows = (
            []
            if effective_allow_over_broll
            else _occupancy_windows(job, job_path, ("V2",), "broll")
        )
        smart_kwargs: dict[str, Any] = {
            "hook_window_sec": smart_hook_window_sec,
            "max_moments": smart_max_moments,
            "max_coverage_ratio": smart_max_coverage,
            "min_gap_sec": float(min_gap_sec),
            "hook_preset": smart_hook_preset,
            "body_preset": preset,
            "style_rotation": style_rotation,
            "exclude_terms": exclude_terms,
            "captions_per_minute": (
                _job_profile.smart_captions_per_min
                if _job_profile is not None
                else None
            ),
            "captions_window_sec": (
                _job_profile.smart_captions_window_sec
                if _job_profile is not None
                else 60.0
            ),
        }
        selected_moments = select_smart_caption_ranges(
            transcript,
            blocked_windows=blocked_windows,
            soft_windows=soft_windows,
            **smart_kwargs,
        )
        suggested_moments = select_smart_caption_ranges(
            transcript,
            blocked_windows=[],
            soft_windows=[],
            **smart_kwargs,
        )
        selection_diff = _selection_diff(
            suggested_moments,
            selected_moments,
            blocked_windows,
            soft_windows,
        )
        if not selected_moments:
            raise ValueError("empty_ass_events")
        if rotation_sizes:
            # Contiguous chronological bands: moment i of N takes
            # rotation band i * len(rotation) // N (1st third
            # pequena, 2nd media, 3rd grande for the 3-size list).
            selected_moments = [
                item.model_copy(
                    update={
                        "caption_size": rotation_sizes[
                            min(
                                len(rotation_sizes) - 1,
                                index
                                * len(rotation_sizes)
                                // len(selected_moments),
                            )
                        ]
                    }
                )
                for index, item in enumerate(selected_moments)
            ]
        computed_ranges = [
            CaptionRange(
                start_sec=item.start_sec,
                end_sec=item.end_sec,
                preset=item.preset,
                caption_size=item.caption_size,
                caption_position=item.caption_position,
            )
            for item in selected_moments
        ]

    effective_channel_profile = channel_profile or str(
        getattr(job, "channel_profile", "") or ""
    )
    if effective_channel_profile:
        _profile = load_channel_profile(
            effective_channel_profile, search_from=job_path.parent
        )
        if not theme:
            theme = _profile.theme
        if preset == "auto":
            preset = _profile.caption_preset
    source_video = _resolve_path(job_path.parent, job.source_video)
    range_windows = [
        (item.start_sec, item.end_sec)
        for item in computed_ranges
    ]
    if not range_windows:
        range_windows = [
            (0.0, transcript.edited_duration_sec)
        ]
    find_dirs: list[Path] = []
    if job_state_path:
        find_dirs.append(Path(job_state_path).parent)
    if job.project_dir:
        find_dirs.append(Path(job.project_dir))
    cut_aligned_words_path = _find_cut_aligned_words(
        job_path,
        find_dirs,
        job=job,
    )
    transcript, alignment = align_transcript_ranges(
        transcript,
        source_video,
        range_windows,
        mode=align_words,
        cut_aligned_words_path=cut_aligned_words_path,
        work_dir=output,
    )
    reused_cut_alignments = int(
        alignment.get("reused_cut_alignments", 0)
    )
    reused_cut_words_count = _reused_cut_words_count(
        transcript, range_windows, alignment
    )
    width, height, fps_num, fps_den = _project_geometry(
        job,
        job_path,
        transcript,
    )
    alignment_applied = bool(alignment.get("applied"))
    effective_tail_linger_sec = min(float(tail_linger_sec), 0.25)
    chunk_warnings: list[str] = []
    tail_linger_notes: list[str] = []
    max_sentence_tail_expand_sec = (
        0.12 if alignment_applied else 0.45
    )
    brand_theme = (
        load_brand_theme(
            theme or "default",
            theme_path=theme_path or None,
            search_from=job_path.parent,
        )
        if theme or theme_path
        else None
    )
    chunks = build_caption_chunks(
        transcript,
        computed_ranges,
        preset=preset,
        width=width,
        height=height,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        tail_linger_sec=float(tail_linger_sec),
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        max_sentence_tail_expand_sec=max_sentence_tail_expand_sec,
        text_corrections=effective_text_corrections or None,
        alignment_applied=alignment_applied,
        warnings_out=chunk_warnings,
        tail_linger_note_out=tail_linger_notes,
        theme=brand_theme,
        smart_hygiene=effective_mode == "smart",
        caption_size=effective_caption_size,
        caption_position=effective_caption_position,
    )
    sizes_used: list[str] = []
    for chunk in chunks:
        chunk_size = chunk.caption_size or effective_caption_size
        if chunk_size not in sizes_used:
            sizes_used.append(chunk_size)
    clamped_chunks_count = 0
    has_dialogue_wav = any(
        candidate.is_file()
        for candidate in _dialogue_wav_candidates(job, job_path, output)
    )
    edited_audio = None
    if has_dialogue_wav:
        edited_audio = _load_edited_audio_16k(
            job,
            job_path,
            output,
            needed_until_sec=(
                max(chunk.end_sec for chunk in chunks) + 0.5
                if chunks
                else None
            ),
        )
    if edited_audio is not None:
        audio_16k, audio_sample_rate = edited_audio
        chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
            chunks,
            audio_16k,
            audio_sample_rate,
            tail_linger_sec=float(tail_linger_sec),
        )
    else:
        envelope = load_audio_envelope(job)
        if envelope is not None and envelope.rms_db_10ms:
            chunks, clamped_chunks_count = clamp_chunks_to_edited_audio(
                chunks,
                np.zeros(0),
                16000,
                tail_linger_sec=float(tail_linger_sec),
                envelope_db=envelope.rms_db_10ms,
            )
        else:
            edited_audio = _load_edited_audio_16k(
                job,
                job_path,
                output,
                needed_until_sec=(
                    max(chunk.end_sec for chunk in chunks) + 0.5
                    if chunks
                    else None
                ),
            )
            if edited_audio is not None:
                audio_16k, audio_sample_rate = edited_audio
                chunks, clamped_chunks_count = (
                    clamp_chunks_to_edited_audio(
                        chunks,
                        audio_16k,
                        audio_sample_rate,
                        tail_linger_sec=float(tail_linger_sec),
                    )
                )
    collision_shifts = 0
    for _start, _end in _motion_bottom_windows(job, job_path):
        for chunk in chunks:
            if (
                chunk.caption_position
                or effective_caption_position
            ) == "center":
                # Centered captions already sit outside the bottom
                # band; forcing \an8 would move them to the top.
                continue
            if (
                not chunk.avoid_bottom_overlap
                and chunk.start_sec < _end
                and chunk.end_sec > _start
            ):
                chunk.avoid_bottom_overlap = True
                collision_shifts += 1
    chunk_warnings = [
        w for w in chunk_warnings if w != "tail_linger_clamped"
    ]
    range_presets = _range_presets(computed_ranges, selected_moments)
    source_stem = Path(job.source_video).stem
    stage_path: Path | None = None
    job_stem = (
        job_path.name[: -len("_job_state.json")]
        if job_path.name.endswith("_job_state.json")
        else ""
    )
    short_stem = (
        job_stem
        if job_stem.startswith("short_")
        else (
            job_path.parent.name
            if job_path.parent.name.startswith("short_")
            else ""
        )
    )
    if project_name:
        stem = _project_stem(job, project_name)
    elif short_stem:
        stem = f"{short_stem}_captions"
    else:
        stem = f"{source_stem}_captions"
    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        output,
        job,
        project_name=project_name,
        stage="captions",
    )
    if project_name or short_stem:
        stage_path = None
    _use_dados = int(getattr(job, "layout_version", 1) or 1) >= 2 or (
        job_path.parent / "_dados"
    ).is_dir()
    _layout = ensure_project_layout(output) if _use_dados else None
    ass_path = (
        _layout.legendas_dir / f"{kdenlive_path.stem}.ass"
        if _layout is not None
        else Path(str(kdenlive_path) + ".ass")
    )
    srt_path = (
        _layout.legendas_dir / f"{stem}.srt"
        if _layout is not None
        else output / f"{stem}.srt"
    )
    write_captions_files(
        chunks,
        ass_path,
        srt_path,
        highlight_mode=highlight_mode,
    )
    total_dialogues = dialogue_count(chunks, highlight_mode)
    first_start = chunks[0].start_sec
    last_end = chunks[-1].end_sec
    caption_plan = CaptionPlan(
        source_video=job.source_video,
        width=width,
        height=height,
        fps_num=fps_num,
        fps_den=fps_den,
        preset=preset,
        caption_size=effective_caption_size,
        caption_position=effective_caption_position,
        sizes_used=sizes_used,
        caption_mode=effective_mode,
        highlight_mode=highlight_mode,
        tail_linger_sec=effective_tail_linger_sec,
        timing_offset_ms=timing_offset_ms,
        selected_moments=selected_moments,
        range_presets=range_presets,
        reused_cut_alignments=reused_cut_alignments,
        reused_cut_alignments_unit="sentences",
        reused_cut_words_count=int(reused_cut_words_count),
        selection_diff=selection_diff,
        collision_shifts=int(collision_shifts),
        clamped_chunks_count=int(clamped_chunks_count),
        chunks=chunks,
        dialogue_count=total_dialogues,
    )
    plan_path = (
        _layout.legendas_dir / "captions_plan.json"
        if _layout is not None
        else output / "assets" / "captions" / "captions_plan.json"
    )
    write_json_atomic(plan_path, caption_plan)
    replay_spec: dict[str, Any] = {
        "output_dir": str(output.resolve()),
        "preset": preset,
        "ranges": [item.model_dump(mode="json") for item in explicit_ranges],
        "caption_mode": effective_mode,
        "first_seconds": first_seconds,
        "smart_max_moments": smart_max_moments,
        "smart_max_coverage": smart_max_coverage,
        "smart_hook_window_sec": smart_hook_window_sec,
        "smart_hook_preset": smart_hook_preset,
        "highlight_mode": highlight_mode,
        "max_words_per_line": max_words_per_line,
        "max_lines": max_lines,
        "uppercase": uppercase,
        "tail_linger_sec": float(tail_linger_sec),
        "min_last_word_sec": min_last_word_sec,
        "timing_offset_ms": timing_offset_ms,
        "align_words": align_words,
        "language": language,
        "glossary": list(glossary),
        "allow_fallback_asr": allow_fallback_asr,
        "project_name": project_name,
        "text_corrections": (
            effective_text_corrections
            if effective_text_corrections
            else None
        ),
        "min_gap_sec": float(min_gap_sec),
        "style_rotation": list(style_rotation),
        "exclude_terms": (
            list(exclude_terms) if exclude_terms is not None else None
        ),
        "theme": theme,
        "theme_path": theme_path,
        "channel_profile": effective_channel_profile,
        "allow_over_broll": effective_allow_over_broll,
        "caption_size": effective_caption_size,
        "caption_position": effective_caption_position,
        "size_rotation": list(rotation_sizes),
    }
    manifest = StageManifest(
        stage="captions",
        base_video=job.base_video or job.source_video,
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass_path.resolve()),
                start_sec=first_start,
                end_sec=last_end,
                duration_sec=last_end - first_start,
                z_hint=40,
                provider="generated",
                license="generated",
                meta={
                    "highlight_mode": highlight_mode,
                    "preset": _unique_presets(chunks),
                    "dialogue_count": total_dialogues,
                },
            )
        ],
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={"replay_spec": replay_spec},
    )
    manifest_path = (
        _layout.manifests_dir / "captions.json"
        if _layout is not None
        else output / "manifests" / "captions.json"
    )
    upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
        kdenlive_path=kdenlive_path,
    )
    compile_envelope_kdenlive(
        job_path,
        kdenlive_path,
    )
    sidecar_ass = kdenlive_path.with_name(
        f"{kdenlive_path.name}.ass"
    )
    if not sidecar_ass.is_file():
        raise ValueError("ass_sidecar_missing")
    if stage_path is not None:
        stage_path.parent.mkdir(parents=True, exist_ok=True)
        copy_kdenlive_with_sidecar(kdenlive_path, stage_path)
    try:
        record_stage_metric(
            output,
            "captions",
            time.perf_counter() - _gen_started,
            {"caption_mode": effective_mode, "chunks": len(chunks)},
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        chunk_warnings.append(
            f"run_metrics_failed: {type(exc).__name__}"
        )
    return CaptionGenerateResult(
        kdenlive_path=str(kdenlive_path.resolve()),
        ass_path=str(ass_path.resolve()),
        srt_path=str(srt_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        job_state_path=str(job_path.resolve()),
        caption_plan_path=str(plan_path.resolve()),
        preset_used=_unique_presets(chunks),
        chunk_count=len(chunks),
        dialogue_count=total_dialogues,
        transcript_origin=transcript.origin,
        alignment_applied=alignment_applied,
        aligned_sentences=int(
            alignment.get("aligned_sentences", 0)
        ),
        reused_cut_alignments=reused_cut_alignments,
        reused_cut_alignments_unit="sentences",
        reused_cut_words_count=int(reused_cut_words_count),
        selection_diff=selection_diff,
        collision_shifts=int(collision_shifts),
        clamped_chunks_count=int(clamped_chunks_count),
        reuse_reason=str(alignment.get("reuse_reason", "")),
        effective_tail_linger_sec=float(effective_tail_linger_sec),
        tail_linger_note=tail_linger_notes[0] if tail_linger_notes else "",
        warnings=chunk_warnings,
        range_presets=range_presets,
        alignment_reason=str(alignment.get("reason", "")),
        caption_mode=effective_mode,
        caption_size=effective_caption_size,
        caption_position=effective_caption_position,
        sizes_used=sizes_used,
        selected_moments=selected_moments,
    )


def replay_captions_project(
    job_state_path: Path | str,
) -> CaptionGenerateResult:
    """Re-run caption generation from the stored ``replay_spec``.

    The spec lives in ``manifests/captions.json -> meta`` and keeps
    only serializable generation parameters, so downstream refresh
    (e.g. after a B-roll review) recomputes occupancy/anticollision
    against the current manifests without sibling imports.
    """
    job_path = Path(job_state_path).expanduser().resolve()
    job = read_json_model(job_path, JobState)
    raw = (job.manifests or {}).get("captions")
    spec: Any = None
    if raw:
        manifest_path = _resolve_path(job_path.parent, raw)
        if manifest_path.is_file():
            try:
                manifest = read_json_model(
                    manifest_path, StageManifest
                )
            except ValueError:
                manifest = None
            if manifest is not None:
                spec = (manifest.meta or {}).get("replay_spec")
    if not isinstance(spec, dict) or not spec:
        raise ValueError("captions_replay_spec_missing")
    spec = dict(spec)
    output_dir = Path(str(spec.pop("output_dir", job_path.parent)))
    return generate_captions_project(
        output_dir=output_dir,
        job_state_path=job_path,
        **spec,
    )


def render_captions_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    project = Path(kdenlive_path)
    output = (
        Path(output_mp4_path)
        if output_mp4_path is not None
        else project.with_suffix(".mp4")
    )
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
````

## File: vf-captions/src/vf_captions/presets.py
````python
"""Caption style presets for 16:9 and 9:16 Kdenlive projects."""

from __future__ import annotations

import os
import sys
from collections.abc import Collection
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from vf_core.contracts import CaptionPosition, CaptionSize
from vf_core.themes import BrandTheme, hex_to_ass_color

ASS_COLOR_PATTERN = r"^&H[0-9A-Fa-f]{8}$"


class CaptionStylePreset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    orientation: Literal["16:9", "9:16"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    font_name: str = Field(min_length=1)
    font_size: int = Field(gt=0)
    bold: bool = False
    uppercase: bool = False
    primary_ass_color: str = Field(pattern=ASS_COLOR_PATTERN)
    active_ass_color: str = Field(pattern=ASS_COLOR_PATTERN)
    outline_ass_color: str = Field(
        default="&H00000000",
        pattern=ASS_COLOR_PATTERN,
    )
    back_ass_color: str = Field(
        default="&H00000000",
        pattern=ASS_COLOR_PATTERN,
    )
    active_scale_pct: int = Field(default=108, ge=100, le=120)
    animate_pop: bool = True
    description: str = ""
    font_fallbacks: tuple[str, ...] = ()
    border_style: int = Field(default=1, ge=1, le=3)
    outline: float = Field(default=2.0, ge=0.0)
    shadow: float = Field(default=1.0, ge=0.0)
    alignment: int = Field(default=2, ge=1, le=9)
    margin_v: int = Field(default=76, ge=0)
    margin_l: int = Field(default=140, ge=0)
    margin_r: int = Field(default=140, ge=0)
    max_words_per_line: int = Field(default=6, gt=0)
    max_lines: int = Field(default=2, gt=0)
    max_chars_per_line: int = Field(default=42, gt=0)


PRESETS: dict[str, CaptionStylePreset] = {
    "yt_clean": CaptionStylePreset(
        name="yt_clean",
        orientation="16:9",
        width=1920,
        height=1080,
        font_name="Arial",
        font_size=56,
        bold=False,
        uppercase=False,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000D7FF",
        border_style=1,
        outline=2.5,
        active_scale_pct=106,
        shadow=1.0,
        margin_v=76,
        margin_l=140,
        margin_r=140,
        max_words_per_line=6,
        max_lines=2,
        max_chars_per_line=42,
    ),
    "yt_bold_karaoke": CaptionStylePreset(
        name="yt_bold_karaoke",
        orientation="16:9",
        width=1920,
        height=1080,
        font_name="Arial",
        font_size=66,
        bold=True,
        uppercase=True,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000E5FF",
        border_style=1,
        outline=3.5,
        active_scale_pct=106,
        shadow=1.5,
        margin_v=76,
        margin_l=140,
        margin_r=140,
        max_words_per_line=4,
        max_lines=1,
        max_chars_per_line=26,
    ),
    "yt_minimal_box": CaptionStylePreset(
        name="yt_minimal_box",
        orientation="16:9",
        width=1920,
        height=1080,
        font_name="Segoe UI",
        font_size=52,
        bold=False,
        uppercase=False,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000D7FF",
        back_ass_color="&H80000000",
        border_style=3,
        outline=6.0,
        shadow=0.0,
        margin_v=76,
        margin_l=140,
        margin_r=140,
        max_words_per_line=6,
        max_lines=1,
        active_scale_pct=100,
        max_chars_per_line=42,
    ),
    "short_opus_yellow": CaptionStylePreset(
        name="short_opus_yellow",
        orientation="9:16",
        width=1080,
        height=1920,
        font_name="Arial",
        font_size=84,
        bold=True,
        uppercase=True,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000E5FF",
        border_style=1,
        active_scale_pct=106,
        outline=4.0,
        shadow=2.0,
        margin_v=420,
        margin_l=90,
        margin_r=90,
        max_words_per_line=3,
        max_lines=2,
        max_chars_per_line=18,
    ),
    "short_opus_green": CaptionStylePreset(
        name="short_opus_green",
        orientation="9:16",
        width=1080,
        height=1920,
        font_name="Arial",
        font_size=84,
        bold=True,
        uppercase=True,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0055FF33",
        border_style=1,
        active_scale_pct=106,
        outline=4.0,
        shadow=2.0,
        margin_v=420,
        margin_l=90,
        margin_r=90,
        max_words_per_line=3,
        max_lines=2,
        max_chars_per_line=18,
    ),
    "short_clean_white": CaptionStylePreset(
        name="short_clean_white",
        orientation="9:16",
        width=1080,
        height=1920,
        font_name="Segoe UI",
        font_size=72,
        bold=True,
        uppercase=False,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H00F8BD38",
        border_style=1,
        active_scale_pct=106,
        outline=3.0,
        shadow=1.5,
        margin_v=420,
        margin_l=90,
        margin_r=90,
        max_words_per_line=4,
        max_lines=2,
        max_chars_per_line=22,
    ),
}


def _elegant(
    name: str,
    orientation: Literal["16:9", "9:16"],
    *,
    font_name: str,
    font_fallbacks: tuple[str, ...],
    bold: bool,
    uppercase: bool,
    primary: str,
    active: str,
    outline_color: str,
    border_style: int,
    outline: float,
    shadow: float,
    active_scale: int,
    font_size: int,
    max_words: int,
    max_lines: int,
    max_chars: int,
    margin_v: int,
    description: str,
    back_color: str = "&H00000000",
) -> CaptionStylePreset:
    portrait = orientation == "9:16"
    if border_style == 3:
        max_lines = 1
        outline = min(float(outline), 6.0)
        active_scale = 100
    elif border_style == 1:
        active_scale = min(int(active_scale), 106)
    return CaptionStylePreset(
        name=name,
        orientation=orientation,
        width=1080 if portrait else 1920,
        height=1920 if portrait else 1080,
        font_name=font_name,
        font_fallbacks=font_fallbacks,
        font_size=font_size,
        bold=bold,
        uppercase=uppercase,
        primary_ass_color=primary,
        active_ass_color=active,
        outline_ass_color=outline_color,
        back_ass_color=back_color,
        active_scale_pct=active_scale,
        description=description,
        border_style=border_style,
        outline=outline,
        shadow=shadow,
        margin_v=margin_v,
        margin_l=90 if portrait else 140,
        margin_r=90 if portrait else 140,
        max_words_per_line=max_words,
        max_lines=max_lines,
        max_chars_per_line=max_chars,
    )


ELEGANT_PRESETS: dict[
    str,
    dict[Literal["16:9", "9:16"], CaptionStylePreset],
] = {
    "editorial_gold": {
        "16:9": _elegant(
            "editorial_gold",
            "16:9",
            font_name="Segoe UI",
            font_fallbacks=("Arial",),
            bold=True,
            uppercase=False,
            primary="&H00F8FAFC",
            active="&H004FBFEE",
            outline_color="&H00141414",
            border_style=1,
            outline=2.4,
            shadow=1.5,
            active_scale=104,
            font_size=58,
            max_words=5,
            max_lines=2,
            max_chars=36,
            margin_v=78,
            description="Editorial dourado, limpo e legível",
        ),
        "9:16": _elegant(
            "editorial_gold",
            "9:16",
            font_name="Segoe UI",
            font_fallbacks=("Arial",),
            bold=True,
            uppercase=False,
            primary="&H00F8FAFC",
            active="&H004FBFEE",
            outline_color="&H00141414",
            border_style=1,
            outline=2.4,
            shadow=1.5,
            active_scale=104,
            font_size=74,
            max_words=3,
            max_lines=2,
            max_chars=20,
            margin_v=420,
            description="Editorial dourado vertical",
        ),
    },
    "opus_punch": {
        "16:9": _elegant(
            "opus_punch",
            "16:9",
            font_name="Impact",
            font_fallbacks=("Arial",),
            bold=False,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H0000E5FF",
            outline_color="&H00000000",
            border_style=1,
            outline=4.2,
            shadow=2.2,
            active_scale=110,
            font_size=70,
            max_words=4,
            max_lines=1,
            max_chars=24,
            margin_v=82,
            description="Impacto alto com destaque ciano",
        ),
        "9:16": _elegant(
            "opus_punch",
            "9:16",
            font_name="Impact",
            font_fallbacks=("Arial",),
            bold=False,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H0000E5FF",
            outline_color="&H00000000",
            border_style=1,
            outline=4.2,
            shadow=2.2,
            active_scale=110,
            font_size=88,
            max_words=3,
            max_lines=2,
            max_chars=18,
            margin_v=420,
            description="Impacto vertical para shorts",
        ),
    },
    "cyber_neon": {
        "16:9": _elegant(
            "cyber_neon",
            "16:9",
            font_name="Bahnschrift",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=True,
            primary="&H00F0ECE2",
            active="&H00F8BD38",
            outline_color="&H002A170F",
            border_style=1,
            outline=3.2,
            shadow=1.6,
            active_scale=106,
            font_size=62,
            max_words=4,
            max_lines=2,
            max_chars=28,
            margin_v=78,
            description="Neon técnico com destaque âmbar",
        ),
        "9:16": _elegant(
            "cyber_neon",
            "9:16",
            font_name="Bahnschrift",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=True,
            primary="&H00F0ECE2",
            active="&H00F8BD38",
            outline_color="&H002A170F",
            border_style=1,
            outline=3.2,
            shadow=1.6,
            active_scale=106,
            font_size=78,
            max_words=3,
            max_lines=2,
            max_chars=18,
            margin_v=420,
            description="Neon técnico vertical",
        ),
    },
    "cinema_pill": {
        "16:9": _elegant(
            "cinema_pill",
            "16:9",
            font_name="Calibri",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00FFFFFF",
            active="&H0099E86E",
            outline_color="&H6614100C",
            back_color="&H6614100C",
            border_style=3,
            outline=8.0,
            shadow=0.0,
            active_scale=102,
            font_size=54,
            max_words=6,
            max_lines=2,
            max_chars=40,
            margin_v=74,
            description="Cinema em pílula escura",
        ),
        "9:16": _elegant(
            "cinema_pill",
            "9:16",
            font_name="Calibri",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00FFFFFF",
            active="&H0099E86E",
            outline_color="&H6614100C",
            back_color="&H6614100C",
            border_style=3,
            outline=8.0,
            shadow=0.0,
            active_scale=102,
            font_size=68,
            max_words=4,
            max_lines=2,
            max_chars=22,
            margin_v=420,
            description="Cinema em pílula vertical",
        ),
    },
    "mono_terminal": {
        "16:9": _elegant(
            "mono_terminal",
            "16:9",
            font_name="Consolas",
            font_fallbacks=("Courier New", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00F1E8E2",
            active="&H003C78FB",
            outline_color="&H5518120B",
            back_color="&H5518120B",
            border_style=3,
            outline=7.0,
            shadow=0.0,
            active_scale=103,
            font_size=50,
            max_words=5,
            max_lines=2,
            max_chars=34,
            margin_v=74,
            description="Terminal mono com destaque azul",
        ),
        "9:16": _elegant(
            "mono_terminal",
            "9:16",
            font_name="Consolas",
            font_fallbacks=("Courier New", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00F1E8E2",
            active="&H003C78FB",
            outline_color="&H5518120B",
            back_color="&H5518120B",
            border_style=3,
            outline=7.0,
            shadow=0.0,
            active_scale=103,
            font_size=62,
            max_words=3,
            max_lines=2,
            max_chars=19,
            margin_v=420,
            description="Terminal mono vertical",
        ),
    },
}


CAPTION_SIZE_SCALES: dict[CaptionSize, float] = {
    "pequena": 1.0,
    "media": 1.3,
    "grande": 1.6,
}


def apply_size_and_position(
    preset: CaptionStylePreset,
    *,
    size: CaptionSize = "pequena",
    position: CaptionPosition = "bottom",
) -> CaptionStylePreset:
    """Scale a preset for a caption size and vertical position.

    ``pequena``/``bottom`` returns the preset untouched (name
    included, 100% compatible); other combinations scale font,
    outline and line budgets proportionally and suffix the ASS
    style name deterministically as ``{name}_{size}_{position}``.
    """
    if size not in CAPTION_SIZE_SCALES:
        raise ValueError("invalid_caption_size")
    if position not in ("bottom", "lower_third", "center"):
        raise ValueError("invalid_caption_position")
    if size == "pequena" and position == "bottom":
        return preset
    portrait = preset.orientation == "9:16"
    update: dict[str, object] = {
        "name": f"{preset.name}_{size}_{position}"
    }
    if size == "media":
        update["font_size"] = round(preset.font_size * 1.3)
        update["outline"] = round(
            min(preset.outline * 1.15, 7.0), 2
        )
        update["max_chars_per_line"] = max(
            14, round(preset.max_chars_per_line / 1.3)
        )
        update["max_words_per_line"] = max(
            2,
            min(
                preset.max_words_per_line,
                3 if portrait else 4,
            ),
        )
    elif size == "grande":
        update["font_size"] = round(preset.font_size * 1.6)
        update["outline"] = round(
            min(preset.outline * 1.30, 7.0), 2
        )
        update["max_chars_per_line"] = max(
            10, round(preset.max_chars_per_line / 1.6)
        )
        update["max_words_per_line"] = max(
            2,
            min(
                preset.max_words_per_line,
                2 if portrait else 3,
            ),
        )
    if position == "lower_third":
        update["alignment"] = 2
        update["margin_v"] = int(round(preset.height * 0.22))
    elif position == "center":
        update["alignment"] = 5
        update["margin_v"] = 0
    return preset.model_copy(update=update)


def apply_theme_to_preset(
    preset: CaptionStylePreset,
    theme: BrandTheme,
) -> CaptionStylePreset:
    """Recolor the active word and prefer the theme caption font."""
    fallbacks = [theme.caption_font] + [
        font
        for font in preset.font_fallbacks
        if font != theme.caption_font
    ]
    return preset.model_copy(
        update={
            "active_ass_color": hex_to_ass_color(
                theme.caption_active_hex
            ),
            "font_fallbacks": tuple(fallbacks),
        }
    )


def resolve_preset(
    preset_name: str,
    width: int,
    height: int,
) -> CaptionStylePreset:
    orientation: Literal["16:9", "9:16"] = (
        "9:16" if height > width else "16:9"
    )
    if preset_name == "auto":
        preset_name = (
            "opus_punch" if orientation == "9:16" else "editorial_gold"
        )
    elegant = ELEGANT_PRESETS.get(preset_name)
    if elegant is not None:
        return elegant[orientation]
    try:
        return PRESETS[preset_name]
    except KeyError as exc:
        raise ValueError("unknown_caption_preset") from exc


def list_presets(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    *,
    include_legacy: bool = False,
) -> list[CaptionStylePreset]:
    presets: list[CaptionStylePreset] = []
    for variants in ELEGANT_PRESETS.values():
        if orientation == "all":
            presets.extend(
                [variants["16:9"], variants["9:16"]]
            )
        else:
            presets.append(variants[orientation])
    if include_legacy:
        presets.extend(
            preset
            for preset in PRESETS.values()
            if orientation == "all" or preset.orientation == orientation
        )
    return presets


_FONT_ALIASES = {
    "arial": ("arial", "liberationsans", "dejavusans"),
    "segoeui": ("segoeui", "dejavusans"),
    "impact": ("impact",),
    "bahnschrift": ("bahnschrift", "segoeui", "dejavusans"),
    "calibri": ("calibri", "carlito", "liberationsans", "dejavusans"),
    "consolas": (
        "consolas",
        "liberationmono",
        "dejavusansmono",
        "couriernew",
    ),
    "couriernew": ("couriernew", "liberationmono", "dejavusansmono"),
}


def _font_roots() -> list[Path]:
    home = Path.home()
    if sys.platform == "win32":
        return [
            Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Microsoft/Windows/Fonts",
        ]
    if sys.platform == "darwin":
        return [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            home / "Library/Fonts",
        ]
    return [
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        home / ".fonts",
        home / ".local/share/fonts",
    ]


@lru_cache(maxsize=1)
def _installed_font_keys() -> frozenset[str]:
    keys: set[str] = set()
    for root in _font_roots():
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.suffix.lower() not in {".ttf", ".ttc", ".otf"}:
                continue
            keys.add(
                path.stem.casefold().replace(" ", "").replace("-", "")
            )
    return frozenset(keys)


def _font_available(name: str, installed: Collection[str]) -> bool:
    key = name.casefold().replace(" ", "").replace("-", "")
    aliases = _FONT_ALIASES.get(key, (key,))
    return any(
        alias in installed
        or any(alias in candidate for candidate in installed)
        for alias in aliases
    )


def resolve_installed_font(
    preset: CaptionStylePreset,
) -> str:
    installed = _installed_font_keys()
    for name in (preset.font_name, *preset.font_fallbacks):
        if _font_available(name, installed):
            return name
    return preset.font_name


def preset_fonts_status() -> dict[str, bool]:
    installed = _installed_font_keys()
    names = {
        "Arial",
        "Segoe UI",
        "Impact",
        "Bahnschrift",
        "Calibri",
        "Consolas",
    }
    for preset in [
        *PRESETS.values(),
        *[
            variant
            for variants in ELEGANT_PRESETS.values()
            for variant in variants.values()
        ],
    ]:
        names.add(preset.font_name)
        names.update(preset.font_fallbacks)
    return {
        name: _font_available(name, installed)
        for name in sorted(names)
    }
````

## File: vf-captions/src/vf_captions/setup_local.py
````python
"""Register vf-captions in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-captions"
_GUIDE_FILENAME = "VF_CAPTIONS_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-captions")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-captions-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-captions MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-captions/src/vf_captions/smart_selector.py
````python
"""Deterministic first-seconds and smart caption range selection."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from vf_core.contracts import EditedSentence, EditedTranscript
from vf_core.transcript import fold_text

from .models import CaptionRange, SmartCaptionMoment
from .presets import ELEGANT_PRESETS, PRESETS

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
}
_TECH_TERMS = {
    "api",
    "cpu",
    "cuda",
    "ffmpeg",
    "gpu",
    "kdenlive",
    "llm",
    "mcp",
    "nvidia",
    "openai",
    "python",
    "sdk",
}
_NUMBER_RE = re.compile(r"\d")
_UPPER_RE = re.compile(r"\b[A-Z]{2,}\b")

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

_DANGLING_EXTENSION_SEC = 3.5

_CONTINUATION_TOKENS = frozenset(
    {
        "que",
        "mas",
        "ou",
        "porque",
        "pois",
        "entao",
        "onde",
        "como",
        "porem",
    }
)
_DEFAULT_EXCLUDE_TERMS = ("porra", "caralho")


def _fold_token(token: str) -> str:
    return fold_text(token).strip(".,;:!?()[]{}\"'…")


def _ends_with_dangling_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    return _fold_token(tokens[-1]) in _DANGLING_END_TOKENS


def _ends_with_blocked_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    last = tokens[-1].rstrip()
    if last.endswith(("...", "\u2026", ",", ":", ";")):
        return True
    return _fold_token(last) in _DANGLING_END_TOKENS


def _ends_complete_sentence(text: str) -> bool:
    """True when ``text`` ends a complete sentence.

    Requires terminal punctuation (``.``/``!``/``?``/``…``, optionally
    followed by a closing quote/bracket) and rejects dangling final
    tokens, so truncated fragments like ``"vai a público"`` (no
    punctuation) are never considered complete.
    """
    stripped = text.strip()
    if not stripped:
        return False
    if _fold_token(stripped.split()[-1]) in _DANGLING_END_TOKENS:
        return False
    stripped = stripped.rstrip("\"'\u201d\u2019)]\u00bb")
    return stripped.endswith((".", "!", "?", "\u2026"))


def _fix_dangling_group(
    group: Sequence[EditedSentence],
    following: Sequence[EditedSentence],
) -> list[EditedSentence] | None:
    """Extend (\u22643.5 s) or retreat one sentence past a blocked ending."""
    if not group:
        return None
    if not _ends_with_blocked_token(_sentence_text(group[-1])):
        return list(group)
    original_end = group[-1].edited_end_sec
    extended = list(group)
    for sentence in following:
        if sentence.edited_end_sec > original_end + _DANGLING_EXTENSION_SEC:
            break
        extended.append(sentence)
        if not _ends_with_blocked_token(_sentence_text(sentence)):
            return extended
    if len(group) >= 2:
        retreated = list(group[:-1])
        if not _ends_with_blocked_token(_sentence_text(retreated[-1])):
            return retreated
    return None


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(
        word.word for word in sentence.words
    )


def _starts_mid_sentence(
    sentences: Sequence[EditedSentence],
    index: int,
) -> bool:
    """True when sentence ``index`` continues the previous fragment."""
    if index <= 0 or index >= len(sentences):
        return False
    previous_text = _sentence_text(sentences[index - 1]).rstrip()
    if previous_text.endswith((".", "!", "?")):
        return False
    text = _sentence_text(sentences[index]).lstrip()
    if not text:
        return False
    # A bare lowercase start is unreliable in ASR segmentation (many
    # legitimate sentences start lowercase); a leading continuation
    # connector after an unterminated sentence is the reliable signal.
    first_token = _fold_token(text.split()[0])
    return first_token in _CONTINUATION_TOKENS


def _score_window(
    text: str,
    *,
    is_hook: bool,
) -> tuple[float, list[str]]:
    score = 0.0
    signals: list[str] = []
    if is_hook:
        score += 3.0
        signals.append("hook_first_30s")
    if _NUMBER_RE.search(text):
        score += 2.0
        signals.append("metric_or_number")
    if "?" in text or "!" in text:
        score += 1.5
        signals.append("question_or_emphasis")
    if _ends_complete_sentence(text):
        signals.append("complete_sentence")
    tokens = {
        token.casefold().strip(".,;:!?()[]{}\"'")
        for token in text.split()
    }
    if tokens.intersection(_EDITORIAL_TERMS):
        score += 1.5
        signals.append("editorial_turn")
    if (
        tokens.intersection(_TECH_TERMS)
        or _UPPER_RE.search(text)
    ):
        score += 1.0
        signals.append("tech_or_entity")
    return score, signals


def select_first_seconds_range(
    transcript: EditedTranscript,
    *,
    first_seconds: float = 30.0,
    sentence_grace_sec: float = 2.0,
    preset: str = "",
) -> list[CaptionRange]:
    if first_seconds <= 0:
        raise ValueError("invalid_first_seconds")
    selected = [
        sentence
        for sentence in transcript.sentences
        if sentence.edited_start_sec < first_seconds
    ]
    if not selected:
        return []
    last_end = max(sentence.edited_end_sec for sentence in selected)
    duration = transcript.edited_duration_sec
    if last_end <= first_seconds + sentence_grace_sec:
        end = min(last_end, duration)
    else:
        end = min(first_seconds, duration)
    if end <= 0:
        return []
    return [
        CaptionRange(
            start_sec=0.0,
            end_sec=end,
            preset=preset,
        )
    ]


def _candidate_windows(
    transcript: EditedTranscript,
    *,
    hook_window_sec: float,
    min_moment_sec: float,
    max_moment_sec: float,
    exclude_terms: Sequence[str] = (),
) -> list[SmartCaptionMoment]:
    sentences = transcript.sentences
    candidates: list[SmartCaptionMoment] = []
    seen: set[tuple[float, float]] = set()
    for start_index in range(len(sentences)):
        group: list[EditedSentence] = []
        for sentence in sentences[start_index:]:
            if group:
                candidate_duration = (
                    sentence.edited_end_sec
                    - group[0].edited_start_sec
                )
                if candidate_duration > max_moment_sec:
                    break
            group.append(sentence)
            if len(group) == 1 and _starts_mid_sentence(
                sentences, start_index
            ):
                # Retreat one sentence so the moment starts complete.
                # If that sentence is itself a continuation start, skip
                # this start index entirely (advance to the next
                # complete phrase); overflow likewise skips.
                if _starts_mid_sentence(sentences, start_index - 1):
                    break
                group = [sentences[start_index - 1], *group]
                if (
                    group[-1].edited_end_sec - group[0].edited_start_sec
                    > max_moment_sec
                ):
                    break
            duration = (
                group[-1].edited_end_sec - group[0].edited_start_sec
            )
            if duration < min_moment_sec:
                continue
            if duration > max_moment_sec:
                group.pop()
                break
            fixed_group = _fix_dangling_group(
                group,
                sentences[start_index + len(group) :],
            )
            if fixed_group is None:
                continue
            fixed_duration = (
                fixed_group[-1].edited_end_sec
                - fixed_group[0].edited_start_sec
            )
            if fixed_duration < min_moment_sec:
                continue
            start = fixed_group[0].edited_start_sec
            end = fixed_group[-1].edited_end_sec
            key = (start, end)
            if key in seen:
                continue
            seen.add(key)
            text = " ".join(_sentence_text(item) for item in fixed_group)
            folded_text = _fold_token(text)
            if any(
                _fold_token(term) in folded_text
                for term in exclude_terms
                if _fold_token(term)
            ):
                continue
            is_hook = start < hook_window_sec
            score, signals = _score_window(text, is_hook=is_hook)
            candidates.append(
                SmartCaptionMoment(
                    start_sec=start,
                    end_sec=end,
                    score=score,
                    is_hook=is_hook,
                    text=text,
                    signals=signals,
                )
            )
    return candidates


def _distance(first: SmartCaptionMoment, second: SmartCaptionMoment) -> float:
    if first.end_sec <= second.start_sec:
        return second.start_sec - first.end_sec
    if second.end_sec <= first.start_sec:
        return first.start_sec - second.end_sec
    return 0.0


def select_smart_caption_ranges(
    transcript: EditedTranscript,
    *,
    hook_window_sec: float = 30.0,
    max_moments: int = 8,
    max_coverage_ratio: float = 0.28,
    min_gap_sec: float = 18.0,
    min_moment_sec: float = 2.2,
    max_moment_sec: float = 8.5,
    always_include_hook: bool = True,
    hook_preset: str = "",
    body_preset: str = "",
    style_rotation: Sequence[str] = (),
    exclude_terms: Sequence[str] | None = None,
    blocked_windows: Sequence[tuple[float, float]] = (),
    soft_windows: Sequence[tuple[float, float]] = (),
    captions_per_minute: float | None = None,
    captions_window_sec: float = 60.0,
    avoid_windows: Sequence[tuple[float, float]] = (),
) -> list[SmartCaptionMoment]:
    if avoid_windows:
        blocked_windows = tuple(blocked_windows) + tuple(
            tuple(window)  # type: ignore[arg-type]
            for window in avoid_windows
        )
    auto_mode = max_moments <= 0
    rotation = [str(name) for name in style_rotation if str(name).strip()]
    if rotation:
        known_presets = (
            set(PRESETS) | set(ELEGANT_PRESETS) | {"auto"}
        )
        for rotation_name in rotation:
            if rotation_name not in known_presets:
                raise ValueError("unknown_caption_preset")
    if max_moments <= 0:
        effective_max_moments = max(
            6,
            min(28, int(transcript.edited_duration_sec // 35)),
        )
    else:
        effective_max_moments = max_moments
    target_moments: int | None = None
    effective_min_gap_sec = float(min_gap_sec)
    effective_coverage_ratio = float(max_coverage_ratio)
    if captions_per_minute is not None and captions_per_minute > 0:
        # Density target from the channel profile: a real target
        # the selection strives for (e.g. 4.0/min ~ 3 per 45 s),
        # not a hard cap -- auto budgets grow to reach it and the
        # gap relaxes so the cadence is physically reachable.
        target_moments = max(
            1,
            int(
                round(
                    float(transcript.edited_duration_sec)
                    / 60.0
                    * float(captions_per_minute)
                )
            ),
        )
        if max_moments <= 0:
            effective_max_moments = max(
                effective_max_moments, target_moments
            )
        effective_min_gap_sec = min(
            float(min_gap_sec),
            max(
                3.0,
                (
                    float(transcript.edited_duration_sec)
                    / max(1, target_moments)
                )
                * 0.45,
            ),
        )
        if float(captions_per_minute) >= 3.5:
            effective_coverage_ratio = max(
                effective_coverage_ratio, 0.55
            )
    resolved_exclude_terms: tuple[str, ...] = (
        _DEFAULT_EXCLUDE_TERMS
        if exclude_terms is None
        else tuple(str(term) for term in exclude_terms if str(term).strip())
    )
    all_candidates = _candidate_windows(
        transcript,
        hook_window_sec=hook_window_sec,
        min_moment_sec=min_moment_sec,
        max_moment_sec=max_moment_sec,
        exclude_terms=resolved_exclude_terms,
    )
    coverage_cap = float(max_coverage_ratio)
    if auto_mode and coverage_cap > 0:
        coverage_cap = min(coverage_cap, 0.22)

    def _overlaps(
        candidate: SmartCaptionMoment,
        windows: Sequence[tuple[float, float]],
    ) -> bool:
        return any(
            candidate.start_sec < w_end
            and candidate.end_sec > w_start
            for w_start, w_end in windows
        )

    rigid_free = [
        item
        for item in all_candidates
        if not _overlaps(item, blocked_windows)
    ]
    if soft_windows:
        candidates = [
            item
            for item in rigid_free
            if not _overlaps(item, soft_windows)
        ]
    else:
        candidates = rigid_free
    complete_pool = [
        item for item in candidates if _ends_complete_sentence(item.text)
    ]
    selected: list[SmartCaptionMoment] = []
    if always_include_hook:
        hook_candidates = [
            item for item in candidates if item.start_sec < hook_window_sec
        ]
        complete_hook_pool = [
            item
            for item in hook_candidates
            if _ends_complete_sentence(item.text)
        ]
        # Completeness veto for hooks: an incomplete hook is rejected
        # only when a complete-sentence candidate overlaps the same
        # coverage window; distant incomplete hooks stay eligible
        # (and punctuation-free transcripts keep working).
        hooks = sorted(
            hook_candidates,
            key=lambda item: (
                not _ends_complete_sentence(item.text),
                -item.score,
                item.start_sec,
            ),
        )
        hook_cap = min(2, effective_max_moments)
        for candidate in hooks:
            if len(selected) >= hook_cap:
                break
            if not _ends_complete_sentence(candidate.text) and any(
                _distance(candidate, complete) <= 0
                for complete in complete_hook_pool
            ):
                continue
            if any(_distance(candidate, item) <= 0 for item in selected):
                continue
            if selected:
                already_covers = any(
                    item.start_sec < 23.0 and item.end_sec > 4.0
                    for item in selected
                )
                if not already_covers and not (
                    candidate.start_sec < 23.0
                    and candidate.end_sec > 4.0
                ):
                    continue
            selected.append(
                candidate.model_copy(
                    update={
                        "is_hook": True,
                        "preset": hook_preset,
                    }
                )
            )
    body_complete_pool = [
        item for item in complete_pool if item.start_sec >= hook_window_sec
    ]
    body = sorted(
        (
            item
            for item in candidates
            if item.start_sec >= hook_window_sec
        ),
        key=lambda item: (
            not _ends_complete_sentence(item.text),
            -item.score,
            item.start_sec,
        ),
    )
    duration = transcript.edited_duration_sec
    body_index = 0
    for candidate in body:
        if len(selected) >= effective_max_moments:
            break
        if not _ends_complete_sentence(candidate.text) and any(
            _distance(candidate, complete) < effective_min_gap_sec
            for complete in body_complete_pool
        ):
            # A complete-sentence candidate exists in this coverage
            # window: never fall back to the truncated fragment.
            continue
        if any(
            _distance(candidate, item) < effective_min_gap_sec
            for item in selected
        ):
            continue
        if duration > 60.0:
            projected = (
                sum(item.end_sec - item.start_sec for item in selected)
                + candidate.end_sec
                - candidate.start_sec
            ) / duration
            if projected > coverage_cap:
                continue
        selected_preset = (
            rotation[body_index % len(rotation)]
            if rotation
            else body_preset
        )
        if rotation:
            body_index += 1
        selected.append(
            candidate.model_copy(update={"preset": selected_preset})
        )
    if (
        target_moments is not None
        and len(selected) < int(round(target_moments * 0.85))
    ):
        fill_pool = body_complete_pool or [
            item
            for item in candidates
            if item.start_sec >= hook_window_sec
        ]
        fill_sorted = sorted(
            fill_pool,
            key=lambda item: (-item.score, item.start_sec),
        )
        selected_starts = {
            (item.start_sec, item.end_sec) for item in selected
        }
        for candidate in fill_sorted:
            if len(selected) >= target_moments:
                break
            if (candidate.start_sec, candidate.end_sec) in selected_starts:
                continue
            if any(
                _distance(candidate, item) < effective_min_gap_sec
                for item in selected
            ):
                continue
            if duration > 60.0:
                projected = (
                    sum(
                        item.end_sec - item.start_sec
                        for item in selected
                    )
                    + candidate.end_sec
                    - candidate.start_sec
                ) / duration
                if projected > effective_coverage_ratio:
                    continue
            selected_preset = (
                rotation[body_index % len(rotation)]
                if rotation
                else body_preset
            )
            if rotation:
                body_index += 1
            selected.append(
                candidate.model_copy(
                    update={"preset": selected_preset}
                )
            )
            selected_starts.add(
                (candidate.start_sec, candidate.end_sec)
            )
    if auto_mode:
        total_duration = float(transcript.edited_duration_sec)
        if total_duration > 0:
            min_coverage = min(0.12, coverage_cap)
            target_coverage = min(0.16, coverage_cap)
            avoid_windows = [*blocked_windows, *soft_windows]
            free_pool = [
                item
                for item in all_candidates
                if not _overlaps(item, avoid_windows)
            ]
            selected_keys = {
                (item.start_sec, item.end_sec) for item in selected
            }

            def _coverage() -> float:
                return sum(
                    item.end_sec - item.start_sec for item in selected
                ) / total_duration

            if _coverage() < min_coverage:
                fill_pool = sorted(
                    (
                        item
                        for item in free_pool
                        if (item.start_sec, item.end_sec)
                        not in selected_keys
                    ),
                    key=lambda item: (
                        not _ends_complete_sentence(item.text),
                        -item.score,
                        item.start_sec,
                    ),
                )
                gap_floor = min(6.0, effective_min_gap_sec)
                gap_steps: list[float] = []
                current_gap = effective_min_gap_sec
                while current_gap > gap_floor + 1e-9:
                    gap_steps.append(current_gap)
                    current_gap = max(
                        gap_floor, current_gap * 0.6
                    )
                if (
                    not gap_steps
                    or abs(gap_steps[-1] - gap_floor) > 1e-9
                ):
                    gap_steps.append(gap_floor)
                for gap_limit in gap_steps:
                    if _coverage() >= target_coverage:
                        break
                    for candidate in fill_pool:
                        if _coverage() >= target_coverage:
                            break
                        key = (candidate.start_sec, candidate.end_sec)
                        if key in selected_keys:
                            continue
                        if any(
                            _distance(candidate, item)
                            < gap_limit - 1e-9
                            for item in selected
                        ):
                            continue
                        projected = _coverage() + (
                            candidate.end_sec - candidate.start_sec
                        ) / total_duration
                        if projected > coverage_cap + 1e-9:
                            continue
                        selected_preset = (
                            rotation[body_index % len(rotation)]
                            if rotation
                            else body_preset
                        )
                        if rotation:
                            body_index += 1
                        selected.append(
                            candidate.model_copy(
                                update={"preset": selected_preset}
                            )
                        )
                        selected_keys.add(key)
    return sorted(selected, key=lambda item: item.start_sec)


def select_smart_moments(
    transcript: EditedTranscript,
    *,
    avoid_windows: Sequence[tuple[float, float]] = (),
    **kwargs: Any,
) -> list[SmartCaptionMoment]:
    """Compatibility alias accepting explicit ``avoid_windows``."""
    blocked = tuple(kwargs.pop("blocked_windows", ()))
    return select_smart_caption_ranges(
        transcript,
        blocked_windows=(*blocked, *tuple(avoid_windows)),
        **kwargs,
    )
````

## File: vf-captions/tests/test_captions_phase1_ass.py
````python
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from pydantic import ValidationError
from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord

import vf_captions
from vf_captions.ass_writer import (
    dialogue_count,
    escape_ass_text,
    format_ass_time,
    format_srt_time,
    render_ass,
    render_srt,
    validate_ass_file,
    write_captions_files,
)
from vf_captions.chunker import _merge_hyphen_tokens, build_caption_chunks
from vf_captions.models import (
    CaptionRange,
    CaptionWordTiming,
)
from vf_captions.presets import (
    ASS_COLOR_PATTERN,
    PRESETS,
    list_presets,
    preset_fonts_status,
    resolve_preset,
)


def _transcript(
    words: list[tuple[str, float, float]],
    *,
    text: str = "",
    width: int = 1920,
    height: int = 1080,
    duration: float = 10.0,
) -> EditedTranscript:
    edited_words = [
        EditedWord(
            word=word_text,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
        )
        for word_text, start, end in words
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=words[0][1] if words else 0.0,
        edited_end_sec=words[-1][2] if words else duration,
        source_start_sec=words[0][1] if words else 0.0,
        source_end_sec=words[-1][2] if words else duration,
        text=text or " ".join(word for word, _, _ in words),
        words=edited_words,
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[sentence],
    )


def test_caption_models_and_range_validation() -> None:
    from vf_captions.models import CaptionPlan

    plan = CaptionPlan(width=1920, height=1080)
    assert plan.caption_size == "media"
    assert plan.caption_position == "bottom"
    valid = CaptionRange(start_sec=1.0, end_sec=2.0)
    assert valid.end_sec == 2.0
    with pytest.raises(ValidationError, match="range_invalid_bounds"):
        CaptionRange(start_sec=5.0, end_sec=5.0)
    with pytest.raises(ValidationError, match="range_invalid_bounds"):
        CaptionRange(start_sec=2.0, end_sec=1.0)
    with pytest.raises(ValidationError):
        CaptionRange(start_sec=0.0, end_sec=1.0, unexpected=True)
    with pytest.raises(ValidationError):
        CaptionWordTiming(
            text="x",
            start_sec=-1.0,
            end_sec=0.0,
        )


def test_presets_exact_values_and_auto() -> None:
    assert len(PRESETS) == 6
    assert len(list_presets("16:9")) == 5
    assert len(list_presets("9:16")) == 5
    assert {preset.orientation for preset in list_presets("all")} == {
        "16:9",
        "9:16",
    }
    assert len(list_presets("all", include_legacy=True)) == 16
    for preset in PRESETS.values():
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.primary_ass_color)
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.active_ass_color)
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.outline_ass_color)
        assert re.fullmatch(ASS_COLOR_PATTERN, preset.back_ass_color)

    bold = PRESETS["yt_bold_karaoke"]
    assert (bold.font_name, bold.font_size) == ("Arial", 66)
    assert bold.uppercase is True and bold.bold is True
    assert bold.active_ass_color == "&H0000E5FF"
    assert bold.max_words_per_line == 4
    assert bold.max_lines == 1

    short = PRESETS["short_opus_yellow"]
    assert (short.width, short.height, short.margin_v) == (
        1080,
        1920,
        420,
    )
    assert short.active_ass_color == "&H0000E5FF"

    box = PRESETS["yt_minimal_box"]
    assert box.back_ass_color == "&H80000000"
    assert box.border_style == 3

    assert resolve_preset("auto", 1920, 1080).name == "editorial_gold"
    assert resolve_preset("auto", 1080, 1920).name == "opus_punch"
    assert resolve_preset("yt_clean", 1080, 1920).name == "yt_clean"
    assert resolve_preset("short_opus_yellow", 1920, 1080).name == (
        "short_opus_yellow"
    )
    with pytest.raises(ValueError, match="unknown_caption_preset"):
        resolve_preset("missing", 1920, 1080)

    status = preset_fonts_status()
    assert "Arial" in status
    assert "Segoe UI" in status
    assert "Impact" in status
    assert "Bahnschrift" in status
    assert "Calibri" in status
    assert "Consolas" in status
    assert all(isinstance(value, bool) for value in status.values())


def test_captions_do_not_import_vf_cut() -> None:
    source_dir = Path(vf_captions.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert module != "vf_cut"
                assert not module.startswith("vf_cut.")


def test_range_selectivity_and_preset_override() -> None:
    transcript = _transcript(
        [
            ("fora", 0.0, 0.5),
            ("dentro", 1.0, 1.5),
            ("tambem", 2.0, 2.5),
            ("fora2", 5.0, 5.5),
        ]
    )
    chunks = build_caption_chunks(
        transcript,
        [CaptionRange(start_sec=0.8, end_sec=2.8)],
        preset="yt_clean",
    )
    words = [
        word.text for chunk in chunks for word in chunk.words
    ]
    assert words == ["dentro", "tambem"]
    assert all(chunk.preset.name == "yt_clean" for chunk in chunks)

    overridden = build_caption_chunks(
        transcript,
        [
            CaptionRange(
                start_sec=0.0,
                end_sec=0.8,
                preset="yt_clean",
            ),
            CaptionRange(
                start_sec=1.0,
                end_sec=2.8,
                preset="short_clean_white",
            ),
        ],
        preset="yt_bold_karaoke",
    )
    preset_names = {
        chunk.preset.name for chunk in overridden
    }
    assert preset_names == {"yt_clean", "short_clean_white"}
    overridden_words = {
        word.text for chunk in overridden for word in chunk.words
    }
    assert overridden_words == {"fora", "dentro", "tambem"}


def _dialogue_rows(ass_text: str) -> list[list[str]]:
    return [
        line.split(",", 9)
        for line in ass_text.splitlines()
        if line.startswith("Dialogue:")
    ]


def _ass_seconds(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def test_active_word_events_are_sequential_and_kdenlive_ready() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 0.4),
            ("dois", 0.5, 0.9),
            ("tres", 1.0, 1.4),
        ]
    )
    chunks = build_caption_chunks(
        transcript,
        [CaptionRange(start_sec=0.0, end_sec=2.0)],
        preset="yt_clean",
    )
    ass_text = render_ass(chunks, "active_word")
    rows = _dialogue_rows(ass_text)
    assert len(rows) == 3
    assert "[Kdenlive Extradata]" in ass_text
    assert "Style: Default," in ass_text
    assert "Style: yt_clean," in ass_text
    assert "ScaledBorderAndShadow: yes" in ass_text
    assert "ScriptType: v4.00+" in ass_text
    assert "WrapStyle: 0" in ass_text
    assert "DefaultStyles: yt_clean" in ass_text
    assert "PlayResX: 1920" in ass_text
    assert "PlayResY: 1080" in ass_text
    assert "\\c&H0000D7FF&" in ass_text
    for previous, following in zip(rows, rows[1:], strict=False):
        assert _ass_seconds(previous[2]) <= _ass_seconds(following[1])


def test_karaoke_fill_preserves_accents_and_srt() -> None:
    words = [
        ("ação,", 0.0, 0.5),
        ("público,", 0.5, 1.0),
        ("já,", 1.0, 1.5),
        ("órgão,", 1.5, 2.0),
        ("é,", 2.0, 2.5),
        ("à", 2.5, 3.0),
    ]
    transcript = _transcript(words)
    chunks = build_caption_chunks(
        transcript,
        preset="yt_bold_karaoke",
    )
    ass_text = render_ass(chunks, "karaoke_fill")
    rows = _dialogue_rows(ass_text)
    assert len(rows) == len(chunks)
    assert dialogue_count(chunks, "karaoke_fill") == len(chunks)
    assert "\\kf" in ass_text
    assert "AÇÃO," in ass_text
    assert "PÚBLICO," in ass_text
    assert "ÓRGÃO," in ass_text
    assert "Style: yt_bold_karaoke" in ass_text
    srt_text = render_srt(chunks)
    assert "-->" in srt_text
    assert "AÇÃO," in srt_text
    assert "00:00:00,000" in srt_text


def test_escape_and_empty_events(tmp_path: Path) -> None:
    assert escape_ass_text("{chaves}\\x") == "\\{chaves\\}\\\\x"
    transcript = _transcript([("{chaves}", 1.0, 1.5)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    ass_text = render_ass(chunks)
    assert "{chaves}" not in ass_text
    assert "\\{chaves\\}" in ass_text

    outside = build_caption_chunks(
        transcript,
        [CaptionRange(start_sec=5.0, end_sec=6.0)],
        preset="yt_clean",
    )
    assert outside == []
    ass_path = tmp_path / "empty.ass"
    srt_path = tmp_path / "empty.srt"
    with pytest.raises(ValueError, match="empty_ass_events"):
        write_captions_files(outside, ass_path, srt_path)
    assert not ass_path.exists()
    assert not srt_path.exists()
    with pytest.raises(ValueError, match="empty_ass_events"):
        render_ass([])


def test_long_timestamps_and_write_validation(tmp_path: Path) -> None:
    assert format_ass_time(3661.25) == "1:01:01.25"
    assert format_srt_time(3661.25) == "01:01:01,250"

    transcript = _transcript([("ok", 0.0, 0.5)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    ass_path = tmp_path / "captions.ass"
    srt_path = tmp_path / "captions.srt"
    written_ass, written_srt = write_captions_files(
        chunks,
        ass_path,
        srt_path,
    )
    assert written_ass == ass_path
    assert written_srt == srt_path
    assert validate_ass_file(ass_path) is True
    raw = ass_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"[Kdenlive Extradata]" in raw

    invalid = tmp_path / "invalid.ass"
    invalid.write_text("[Script Info]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_ass_file"):
        validate_ass_file(invalid)
    with pytest.raises(ValueError, match="invalid_ass_file"):
        validate_ass_file(tmp_path / "missing.ass")


def test_minimum_word_duration_and_fallback_distribution() -> None:
    transcript = _transcript([("curta", 1.0, 1.0)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    word = chunks[0].words[0]
    assert word.end_sec >= word.start_sec + 0.06

    fallback_sentence = EditedSentence(
        id=0,
        edited_start_sec=1.0,
        edited_end_sec=2.0,
        source_start_sec=1.0,
        source_end_sec=2.0,
        text="alfa beta gama",
        words=[],
    )
    fallback = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=3.0,
        sentences=[fallback_sentence],
    )
    fallback_chunks = build_caption_chunks(
        fallback,
        [CaptionRange(start_sec=0.9, end_sec=2.1)],
        preset="yt_clean",
    )
    fallback_words = [
        word for chunk in fallback_chunks for word in chunk.words
    ]
    assert [word.text for word in fallback_words] == [
        "alfa",
        "beta",
        "gama",
    ]
    assert all(
        left.end_sec <= right.start_sec
        for left, right in zip(
            fallback_words,
            fallback_words[1:],
            strict=False,
        )
    )


def test_installed_font_keys_cached_frozenset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_captions import presets as presets_module

    fonts_dir = tmp_path / "fonts"
    fonts_dir.mkdir()
    (fonts_dir / "Arial.ttf").write_bytes(b"font")
    scans = {"count": 0}

    def counting_roots() -> list[Path]:
        scans["count"] += 1
        return [fonts_dir]

    monkeypatch.setattr(
        presets_module, "_font_roots", counting_roots
    )
    presets_module._installed_font_keys.cache_clear()
    try:
        first = presets_module._installed_font_keys()
        assert isinstance(first, frozenset)
        assert "arial" in first
        assert scans["count"] == 1
        second = presets_module._installed_font_keys()
        assert second is first
        assert scans["count"] == 1
        presets_module._installed_font_keys.cache_clear()
        third = presets_module._installed_font_keys()
        assert third == first
        assert scans["count"] == 2
    finally:
        presets_module._installed_font_keys.cache_clear()


def test_ass_events_centisecond_monotonic() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="aa", start_sec=1.004, end_sec=1.006, line_index=0
            ),
            CaptionWordTiming(
                text="bb", start_sec=1.006, end_sec=1.009, line_index=0
            ),
        ],
        start_sec=1.004,
        end_sec=1.009,
        preset=preset,
    )
    rows = [
        line.split(",", 9)
        for line in render_ass([chunk]).splitlines()
        if line.startswith("Dialogue:")
    ]
    assert len(rows) == 2

    def _cs(value: str) -> int:
        hours, minutes, seconds = value.split(":")
        return int(round((int(hours) * 3600 + int(minutes) * 60 + float(seconds)) * 100))

    spans = [(_cs(row[1]), _cs(row[2])) for row in rows]
    assert spans[0][1] - spans[0][0] >= 1
    assert spans[1][0] >= spans[0][1]
    assert spans[1][1] - spans[1][0] >= 1


def test_ass_avoid_bottom_overlap_emits_an8_with_highlight() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="aa", start_sec=0.0, end_sec=0.5, line_index=0
            ),
            CaptionWordTiming(
                text="bb", start_sec=0.5, end_sec=1.0, line_index=0
            ),
        ],
        start_sec=0.0,
        end_sec=1.0,
        preset=preset,
        avoid_bottom_overlap=True,
    )
    document = render_ass([chunk])
    assert "\\an8" in document
    assert "\\c" in document
    assert preset.active_ass_color in document


def test_chunker_splits_on_long_pause() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_captions.chunker import build_caption_chunks

    def _w(word: str, start: float, end: float) -> EditedWord:
        return EditedWord(
            word=word,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
        )

    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=4.0,
        source_start_sec=0.0,
        source_end_sec=4.0,
        text="antes depois",
        words=[_w("antes", 0.0, 0.5), _w("depois", 2.3, 2.8)],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=4.0,
        sentences=[sentence],
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 4.0}],
        preset="editorial_gold",
        tail_linger_sec=0.0,
    )
    assert len(chunks) == 2
    assert chunks[1].start_sec - chunks[0].end_sec >= 1.5


def test_border_style3_no_scale_zoom() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import PRESETS

    preset = PRESETS["yt_minimal_box"]
    assert preset.border_style == 3
    assert preset.max_lines == 1
    assert preset.outline <= 6.0
    assert preset.active_scale_pct == 100
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="aa", start_sec=0.0, end_sec=0.5, line_index=0
            ),
            CaptionWordTiming(
                text="bb", start_sec=0.5, end_sec=1.0, line_index=0
            ),
        ],
        start_sec=0.0,
        end_sec=1.0,
        preset=preset,
    )
    import re as _re

    document = render_ass([chunk])
    scales = _re.findall(r"\\fsc[xy](\d+)", document)
    assert scales
    assert all(int(value) <= 100 for value in scales)


def test_apply_size_and_position_scales_and_positions() -> None:
    from vf_captions.presets import apply_size_and_position

    base = resolve_preset("editorial_gold", 1920, 1080)
    assert apply_size_and_position(base) == base
    assert apply_size_and_position(base).name == "editorial_gold"

    media = apply_size_and_position(base, size="media")
    assert media.font_size == round(base.font_size * 1.3)
    assert media.outline == round(min(base.outline * 1.15, 7.0), 2)
    assert media.max_chars_per_line == max(
        14, round(base.max_chars_per_line / 1.3)
    )
    assert media.max_words_per_line == 4
    assert media.name == "editorial_gold_media_bottom"

    portrait = resolve_preset("editorial_gold", 1080, 1920)
    grande = apply_size_and_position(portrait, size="grande")
    assert grande.font_size == round(portrait.font_size * 1.6)
    assert grande.outline == round(
        min(portrait.outline * 1.30, 7.0), 2
    )
    assert grande.max_words_per_line == 2
    assert grande.name == "editorial_gold_grande_bottom"

    lower = apply_size_and_position(
        base, position="lower_third"
    )
    assert lower.alignment == 2
    assert lower.margin_v == int(round(base.height * 0.22))
    assert lower.name == "editorial_gold_pequena_lower_third"
    assert lower.font_size == base.font_size

    center = apply_size_and_position(base, position="center")
    assert center.alignment == 5
    assert center.margin_v == 0

    with pytest.raises(ValueError, match="invalid_caption_size"):
        apply_size_and_position(base, size="enorme")  # type: ignore[arg-type]


def test_render_ass_emits_distinct_styles_per_size() -> None:
    from vf_captions.models import CaptionChunk
    from vf_captions.presets import apply_size_and_position

    base = resolve_preset("editorial_gold", 1920, 1080)
    chunks = []
    for index, size in enumerate(("pequena", "media", "grande")):
        preset = apply_size_and_position(base, size=size)  # type: ignore[arg-type]
        chunks.append(
            CaptionChunk(
                words=[
                    CaptionWordTiming(
                        text=f"w{index}",
                        start_sec=index * 2.0,
                        end_sec=index * 2.0 + 1.0,
                        line_index=0,
                    )
                ],
                start_sec=index * 2.0,
                end_sec=index * 2.0 + 1.0,
                preset=preset,
                caption_size=size,  # type: ignore[arg-type]
                caption_position="bottom",
            )
        )
    document = render_ass(chunks)
    style_lines = [
        line for line in document.splitlines()
        if line.startswith("Style:")
    ]
    assert len(style_lines) == 4
    names = {
        line.split(",", 1)[0].removeprefix("Style: ")
        for line in style_lines
    }
    assert names == {
        "Default",
        "editorial_gold",
        "editorial_gold_media_bottom",
        "editorial_gold_grande_bottom",
    }
    dialogue_styles = {
        row.split(",", 9)[3]
        for row in document.splitlines()
        if row.startswith("Dialogue:")
    }
    assert dialogue_styles == names - {"Default"}


def test_ass_written_utf8_without_bom(tmp_path: Path) -> None:
    transcript = _transcript([("olá", 0.0, 0.5), ("mundo", 0.6, 1.0)])
    chunks = build_caption_chunks(transcript, preset="yt_clean")
    ass_path = tmp_path / "sem_bom.ass"
    srt_path = tmp_path / "sem_bom.srt"
    write_captions_files(chunks, ass_path, srt_path)
    raw = ass_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert "Style: Default," in text
    assert "olá" in text


def test_merge_hyphen_tokens_joins_dash_prefixed_word() -> None:
    merged = _merge_hyphen_tokens(
        [("ex", 1.0, 1.2), ("-diretores", 1.2, 1.6)]
    )
    assert merged == [("ex-diretores", 1.0, 1.6)]


def test_merge_hyphen_tokens_keeps_negative_numbers_apart() -> None:
    merged = _merge_hyphen_tokens(
        [("menos", 1.0, 1.2), ("-16", 1.2, 1.6), ("-5%", 1.6, 1.9)]
    )
    assert merged == [
        ("menos", 1.0, 1.2),
        ("-16", 1.2, 1.6),
        ("-5%", 1.6, 1.9),
    ]
````

## File: vf-captions/tests/test_captions_phase2_kdenlive_e2e.py
````python
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt, render_kdenlive_mp4

from vf_captions.ass_writer import validate_ass_file
from vf_captions.models import CaptionPlan
from vf_captions.pipeline import (
    generate_captions_project,
    render_captions_kdenlive,
)


def _make_video(
    path: Path,
    *,
    seconds: float,
    size: str,
    fps: int,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={size}:d={seconds}:r={fps}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(path),
        ],
        timeout=120.0,
        stage="captions_test_video",
    )
    return path


def _word(
    text: str,
    start: float,
    end: float,
) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
    )


def _transcript(
    video: Path,
    words: list[EditedWord],
    *,
    width: int,
    height: int,
    duration: float,
) -> EditedTranscript:
    sentence = EditedSentence(
        id=0,
        edited_start_sec=words[0].edited_start_sec,
        edited_end_sec=words[-1].edited_end_sec,
        source_start_sec=words[0].source_start_sec,
        source_end_sec=words[-1].source_end_sec,
        text=" ".join(word.word for word in words),
        words=words,
    )
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[sentence],
    )


def _base_timeline(
    video: Path,
    *,
    width: int = 1280,
    height: int = 720,
) -> BaseTimeline:
    source_in_1, source_in_2 = 15, 105
    duration = 60
    profile = KdenliveProfile(
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=180,
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=source_in_1,
            duration_frames=duration,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=source_in_2,
            duration_frames=duration,
            av_group_key="cut-2",
        ),
    ]
    return BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


def _build_2b_case(
    tmp_path: Path,
) -> tuple[Path, Path, Path, Path, Path]:
    video = _make_video(
        tmp_path / "vídeo ação 2b.mp4",
        seconds=6.0,
        size="1280x720",
        fps=30,
    )
    work = tmp_path / "work 2b"
    work.mkdir(parents=True, exist_ok=True)
    base = _base_timeline(video)
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    words = [
        _word("Primeiro", 0.2, 0.7),
        _word("teste", 1.0, 1.5),
        _word("ação", 1.5, 2.0),
        _word("rápida", 2.0, 2.5),
        _word("agora", 2.5, 3.0),
        _word("fim", 3.4, 3.8),
    ]
    transcript = _transcript(
        video,
        words,
        width=1280,
        height=720,
        duration=4.0,
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="job-2b",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return video, work, job_path, transcript_path, tmp_path / "captions out"


def _extract_rgb(
    path: Path,
    seconds: float,
    *,
    width: int,
    height: int,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(path),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
    return data.reshape(height, width, 3)


def _changed_ratio(
    first: np.ndarray,
    second: np.ndarray,
    *,
    threshold: int = 10,
) -> float:
    diff = np.abs(
        first.astype(np.int16) - second.astype(np.int16)
    ).max(axis=2)
    return float((diff > threshold).mean())


def test_generate_2b_without_mp4(
    tmp_path: Path,
) -> None:
    _video, work, job_path, _transcript_path, output = _build_2b_case(
        tmp_path
    )
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
        ranges=[{"start_sec": 1.0, "end_sec": 3.0}],
        highlight_mode="active_word",
    )
    assert not list(output.rglob("*.mp4"))
    assert Path(result.kdenlive_path).is_file()
    assert Path(result.ass_path).is_file()
    assert Path(result.srt_path).is_file()
    assert Path(result.manifest_path).is_file()
    assert Path(result.caption_plan_path).is_file()
    assert result.preset_used == "editorial_gold_media_bottom"
    assert result.dialogue_count == 4
    assert result.transcript_origin == "vf_cut"
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_clips"] == 2
    assert report["audio_clips"] == 2
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )
    assert validate_ass_file(Path(result.ass_path)) is True

    plan = read_json_model(
        Path(result.caption_plan_path),
        CaptionPlan,
    )
    assert (plan.width, plan.height) == (1280, 720)
    assert plan.dialogue_count == 4
    selected = {
        word.text for chunk in plan.chunks for word in chunk.words
    }
    assert selected == {"teste", "ação", "rápida", "agora"}

    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["cut", "captions"]
    assert job.base_timeline_path
    assert job.kdenlive_path == result.kdenlive_path
    assert job.manifests["captions"] == result.manifest_path
    original = read_json_model(work / "job_state.json", JobState)
    assert original.completed_stages == ["cut"]


@pytest.mark.integration
def test_generate_2b_render_selective_karaoke(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the karaoke render test"
        )
    _video, _work, job_path, transcript_path, output = _build_2b_case(
        tmp_path
    )
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
        ranges=[{"start_sec": 1.0, "end_sec": 3.0}],
        highlight_mode="active_word",
    )
    generated_job = read_json_model(
        Path(result.job_state_path),
        JobState,
    )
    baseline_job = JobState(
        job_id="baseline",
        project_dir=str(tmp_path),
        source_video=generated_job.source_video,
        base_video="",
        base_timeline_path=generated_job.base_timeline_path,
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    baseline_job_path = tmp_path / "baseline_job.json"
    write_json_atomic(baseline_job_path, baseline_job)
    baseline_project = compile_envelope_kdenlive(
        baseline_job_path,
        tmp_path / "baseline.kdenlive",
    )
    baseline_mp4 = tmp_path / "baseline.mp4"
    caption_mp4 = tmp_path / "captions_render.mp4"
    render_kdenlive_mp4(
        baseline_project,
        baseline_mp4,
        mode="preview",
        use_nvenc=False,
    )
    render_captions_kdenlive(
        Path(result.kdenlive_path),
        caption_mp4,
        mode="preview",
        use_nvenc=False,
    )
    baseline_duration = probe_media(baseline_mp4).duration_sec
    assert abs(baseline_duration - 4.0) <= 0.20

    outside = (0.4, 3.6)
    inside = (1.5, 2.5)
    for seconds in outside:
        baseline_frame = _extract_rgb(
            baseline_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        caption_frame = _extract_rgb(
            caption_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        assert _changed_ratio(baseline_frame, caption_frame) < 0.0005
    for seconds in inside:
        baseline_frame = _extract_rgb(
            baseline_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        caption_frame = _extract_rgb(
            caption_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        assert _changed_ratio(baseline_frame, caption_frame) > 0.003

    word_one = _extract_rgb(
        caption_mp4,
        1.25,
        width=1280,
        height=720,
        tmp_path=tmp_path,
    )
    word_two = _extract_rgb(
        caption_mp4,
        2.25,
        width=1280,
        height=720,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(word_one, word_two) > 0.0005


def test_standalone_vertical_auto_preset(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "vertical.mp4",
        seconds=3.0,
        size="720x1280",
        fps=30,
    )
    words = [
        _word("Teste", 0.1, 0.6),
        _word("vertical", 0.7, 1.2),
        _word("agora", 1.3, 1.8),
    ]
    transcript = _transcript(
        video,
        words,
        width=720,
        height=1280,
        duration=3.0,
    )
    transcript_path = tmp_path / "vertical_transcript.json"
    write_json_atomic(transcript_path, transcript)
    output = tmp_path / "vertical out"
    result = generate_captions_project(
        output_dir=output,
        video_path=video,
        transcript_path=transcript_path,
        preset="auto",
    )
    assert not list(output.rglob("*.mp4"))
    # Portrait default (v1.18): grande + lower_third suffixes style.
    assert result.caption_size == "grande"
    assert result.caption_position == "lower_third"
    assert result.preset_used == "opus_punch_grande_lower_third"
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "PlayResX: 1080" in ass_text
    assert "PlayResY: 1920" in ass_text
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["video_clips"] == 1
    assert report["audio_clips"] == 1
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )

    if find_melt() is None:
        return
    rendered = render_captions_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "vertical_render.mp4",
        mode="preview",
        use_nvenc=False,
    )
    assert rendered.duration_sec >= 2.8


def test_generate_dados_sidecar_survives_tidy_and_renders(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import tidy_project_output

    _video, work, job_path, _transcript_path, _output = _build_2b_case(
        tmp_path
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"layout_version": 2}
    )
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=work,
        job_state_path=job_path,
        ranges=[{"start_sec": 1.0, "end_sec": 3.0}],
        highlight_mode="active_word",
    )
    kdenlive_path = Path(result.kdenlive_path)
    sidecar = kdenlive_path.with_name(f"{kdenlive_path.name}.ass")
    assert Path(result.ass_path).parent.name == "legendas"
    assert sidecar.is_file()
    assert sidecar.read_bytes() == Path(result.ass_path).read_bytes()
    report = validate_kdenlive_file(kdenlive_path)
    assert report["ok"] is True
    assert report["subtitle_file"] == sidecar.name

    # The stage snapshot (stages/ here, since the layout is
    # ensured after the target resolution) carries its own
    # valid .kdenlive.ass sidecar too.
    stage_files = sorted(work.rglob("*_captions.kdenlive"))
    assert len(stage_files) == 1
    stage_sidecar = stage_files[0].with_name(
        f"{stage_files[0].name}.ass"
    )
    assert stage_sidecar.is_file()
    assert stage_sidecar.read_bytes() == sidecar.read_bytes()

    tidy_project_output(work)

    assert sidecar.is_file()
    assert validate_kdenlive_file(kdenlive_path)["ok"] is True

    if find_melt() is None:
        return
    render_captions_kdenlive(
        kdenlive_path,
        tmp_path / "dados_sidecar_render.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        tmp_path / "dados_sidecar_render.mp4",
        1.5,
        width=1280,
        height=720,
        tmp_path=tmp_path,
    )
    # Solid blue background would be uniform; legend pixels break it.
    assert float(frame.std()) > 1.0
````

## File: vf-captions/tests/test_captions_phase3_mcp_cli_setup.py
````python
from __future__ import annotations

import asyncio
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)

from vf_captions import mcp_server, setup_local

ROOT = Path(__file__).resolve().parents[1]


def _caption_job(
    tmp_path: Path,
) -> tuple[Path, Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-captions source")
    words = [
        EditedWord(
            word=text,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
        )
        for text, start, end in (
            ("Primeiro", 0.1, 0.5),
            ("teste", 0.6, 1.0),
            ("ação", 1.1, 1.5),
            ("rápida", 1.6, 2.0),
            ("agora", 2.1, 2.5),
        )
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.1,
        edited_end_sec=2.5,
        source_start_sec=0.1,
        source_end_sec=2.5,
        text="Primeiro teste ação rápida agora",
        words=words,
    )
    transcript = EditedTranscript(
        source_video=str(source),
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=3.0,
        sentences=[sentence],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=3.0,
        profile=KdenliveProfile(
            width=1280,
            height=720,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=90,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="captions-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video="",
        base_timeline_path=str(base_path),
        edited_transcript_path=str(transcript_path),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path, transcript_path, tmp_path / "captions out"


def test_mcp_tools_registered_and_generate(
    tmp_path: Path,
) -> None:
    tools = asyncio.run(mcp_server.mcp.get_tools())
    assert set(tools) == {
        "captions_health",
        "captions_presets",
        "captions_generate",
        "captions_suggest_smart",
        "captions_render",
    }
    job_path, _transcript_path, output = _caption_job(tmp_path)

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            health = await client.call_tool("captions_health", {})
            presets = await client.call_tool(
                "captions_presets",
                {"orientation": "9:16"},
            )
            generated = await client.call_tool(
                "captions_generate",
                {
                    "output_dir": str(output),
                    "job_state_path": str(job_path),
                    "preset": "yt_clean",
                    "ranges": [{"start_sec": 0.5, "end_sec": 2.6}],
                },
            )
            return health.data, presets.data, generated.data

    health, presets, generated = asyncio.run(_run())
    assert health["ok"] is True
    assert health["version"] == "1.19.0"
    assert "aligner" in health
    assert isinstance(health["aligner"]["ok"], bool)
    assert health["vf_core_version"]
    assert health["preset_fonts_status"]
    assert len(presets["presets"]) == 5
    assert all(
        preset["orientation"] == "9:16"
        for preset in presets["presets"]
    )
    assert generated["ok"] is True
    assert generated["preset_used"] == "yt_clean_media_bottom"
    assert generated["chunk_count"] > 0
    assert generated["dialogue_count"] > 0
    assert not list(output.rglob("*.mp4"))
    report = validate_kdenlive_file(
        Path(generated["kdenlive_path"])
    )
    assert report["subtitle_file"] == (
        f"{Path(generated['kdenlive_path']).name}.ass"
    )


def test_mcp_generate_structured_error(
    tmp_path: Path,
) -> None:
    job_path, _transcript_path, output = _caption_job(tmp_path)

    async def _run() -> dict:
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool(
                "captions_generate",
                {
                    "output_dir": str(output),
                    "job_state_path": str(job_path),
                    "preset": "bogus",
                },
            )
            return result.data

    payload = asyncio.run(_run())
    assert payload["ok"] is False
    assert payload["error_code"] == "unknown_caption_preset"
    assert payload["fix_hint"]


def test_mcp_suggest_smart_is_read_only(tmp_path: Path) -> None:
    job_path, _transcript_path, output = _caption_job(tmp_path)

    async def _run() -> tuple[dict, dict]:
        async with Client(mcp_server.mcp) as client:
            suggestion = await client.call_tool(
                "captions_suggest_smart",
                {"job_state_path": str(job_path)},
            )
            missing = await client.call_tool(
                "captions_suggest_smart",
                {},
            )
            return suggestion.data, missing.data

    suggestion, missing = asyncio.run(_run())
    assert suggestion["ok"] is True
    assert suggestion["moments"]
    assert suggestion["suggested_ranges"]
    assert suggestion["hook_count"] == sum(
        1
        for moment in suggestion["moments"]
        if moment["is_hook"]
    )
    assert suggestion["total_captioned_sec"] > 0
    assert suggestion["coverage_ratio"] > 0
    assert all(
        preset in {"opus_punch", "editorial_gold"}
        for preset in (
            range_item["preset"]
            for range_item in suggestion["suggested_ranges"]
        )
    )
    assert not output.exists()
    assert missing["ok"] is False
    assert missing["error_code"] == "missing_caption_input"
    assert missing["fix_hint"]


def test_mcp_generate_smart_mode(tmp_path: Path) -> None:
    job_path, _transcript_path, output = _caption_job(tmp_path)

    async def _run() -> dict:
        async with Client(mcp_server.mcp) as client:
            generated = await client.call_tool(
                "captions_generate",
                {
                    "output_dir": str(output),
                    "job_state_path": str(job_path),
                    "caption_mode": "smart",
                    "smart_hook_preset": "opus_punch",
                    "tail_linger_sec": 0.1,
                    "timing_offset_ms": 0,
                    "align_words": "off",
                },
            )
            return generated.data

    generated = asyncio.run(_run())
    assert generated["ok"] is True
    assert generated["caption_mode"] == "smart"
    assert generated["selected_moments"]
    assert generated["alignment_applied"] is False
    assert generated["aligned_sentences"] == 0
    assert not list(output.rglob("*.mp4"))
    ass_text = Path(generated["ass_path"]).read_text(encoding="utf-8")
    assert "Style: opus_punch_media_bottom," in ass_text


@pytest.mark.parametrize(
    ("extra", "error_code"),
    [
        ({"caption_mode": "ranges"}, "missing_caption_ranges"),
        (
            {"caption_mode": "first_30s", "first_seconds": 0.0},
            "invalid_first_seconds",
        ),
    ],
)
def test_mcp_new_structured_errors(
    tmp_path: Path,
    extra: dict,
    error_code: str,
) -> None:
    job_path, _transcript_path, output = _caption_job(tmp_path)

    async def _run() -> dict:
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool(
                "captions_generate",
                {
                    "output_dir": str(output),
                    "job_state_path": str(job_path),
                    **extra,
                },
            )
            return result.data

    payload = asyncio.run(_run())
    assert payload["ok"] is False
    assert payload["error_code"] == error_code
    assert payload["fix_hint"]


def test_mcp_generate_ctc_without_align_extra(tmp_path: Path) -> None:
    if (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
    ):
        pytest.skip("align extra installed; unavailable path not testable")
    job_path, _transcript_path, output = _caption_job(tmp_path)

    async def _run() -> dict:
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool(
                "captions_generate",
                {
                    "output_dir": str(output),
                    "job_state_path": str(job_path),
                    "align_words": "ctc",
                },
            )
            return result.data

    payload = asyncio.run(_run())
    assert payload["ok"] is False
    assert payload["error_code"] == "aligner_unavailable"
    assert payload["fix_hint"]


def test_cli_suggest_smart_subprocess(tmp_path: Path) -> None:
    job_path, _transcript_path, output = _caption_job(tmp_path)
    result = subprocess.run(
        [
            "uv",
            "run",
            "vf-captions",
            "suggest-smart",
            "--job-state",
            str(job_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["moments"]
    assert payload["hook_count"] >= 1
    assert not output.exists()


def test_cli_health_subprocess() -> None:
    result = subprocess.run(
        ["uv", "run", "vf-captions", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["version"] == "1.19.0"
    assert "aligner" in payload
    assert "melt_ok" in payload
    assert "preset_fonts_status" in payload


def test_setup_local_preserves_vf_cut_and_agents(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    target = tmp_path / "project"
    target.mkdir()
    original_agents = "# existing vf-cut guide\n"
    (target / "AGENTS.md").write_text(
        original_agents,
        encoding="utf-8",
    )
    config = {
        "mcp": {
            "vf-cut": {
                "type": "local",
                "command": ["vf-cut-mcp"],
            }
        }
    }
    (target / "opencode.json").write_text(
        "\ufeff" + json.dumps(config),
        encoding="utf-8",
    )

    summary = setup_local.run(
        target,
        create=True,
        self_check=False,
    )
    assert summary["ok"] is True
    assert summary["backup"]
    persisted = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in persisted["mcp"]
    entry = persisted["mcp"]["vf-captions"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        original_agents
    )
    assert (target / "VF_CAPTIONS_GUIDE.md").is_file()
    assert summary["vf_captions_guide"]
    assert not (target / "opencode.json").read_bytes().startswith(
        b"\xef\xbb\xbf"
    )

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        setup_local.SetupError,
        match="global_config_forbidden",
    ):
        setup_local.run(global_dir, create=True, self_check=False)


def test_bat_installers_and_agents_contract() -> None:
    workspace = ROOT.parent
    install_wrapper = (ROOT / "instalar_vf_captions.bat").read_text(
        encoding="utf-8"
    )
    prepare_wrapper = (
        ROOT / "preparar_pasta_vf_captions.bat"
    ).read_text(encoding="utf-8")
    unified_install = (
        workspace / "instalar_vf_studio.bat"
    ).read_text(encoding="utf-8")
    unified_prepare = (
        workspace / "preparar_pasta_vf_studio.bat"
    ).read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for wrapper in (install_wrapper, prepare_wrapper):
        assert "v1.19.0" in wrapper
        assert "call" in wrapper.lower()
    assert "instalar_vf_studio.bat" in install_wrapper.lower()
    assert "preparar_pasta_vf_studio.bat" in prepare_wrapper.lower()

    lowered_install = unified_install.lower()
    assert 'set "pythonutf8=1"' in lowered_install
    assert 'set "pythonioencoding=utf-8"' in lowered_install
    assert "taskkill /f /im vf-captions-mcp.exe" in lowered_install
    assert "vf_studio_setup.py" in lowered_install
    assert "install" in lowered_install
    lowered_prepare = unified_prepare.lower()
    assert "%~1" in unified_prepare
    assert "set /p" in lowered_prepare
    assert "vf_studio_setup.py" in lowered_prepare
    assert "prepare" in lowered_prepare
    assert "pause" in lowered_prepare
    assert len(agents.splitlines()) <= 60
    for tool in (
        "captions_health",
        "captions_presets",
        "captions_generate",
        "captions_suggest_smart",
        "captions_render",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "ranges" in agents.lower()
    assert "16:9" in agents and "9:16" in agents
    assert "first_30s" in agents and "smart" in agents
    assert "tail_linger_sec" in agents
    assert "align_words" in agents
    assert "melt" in readme.lower()
    assert "first_30s" in readme and "smart" in readme
    assert "editorial_gold" in readme and "opus_punch" in readme
````

## File: vf-captions/tests/test_captions_styles_and_smart.py
````python
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.themes import load_brand_theme

from vf_captions import presets
from vf_captions.ass_writer import render_ass
from vf_captions.chunker import build_caption_chunks
from vf_captions.models import CaptionPlan, SmartCaptionMoment
from vf_captions.pipeline import generate_captions_project
from vf_captions.presets import (
    ASS_COLOR_PATTERN,
    ELEGANT_PRESETS,
    PRESETS,
    apply_theme_to_preset,
    list_presets,
    resolve_installed_font,
    resolve_preset,
)
from vf_captions.smart_selector import (
    _candidate_windows,
    _ends_complete_sentence,
    _ends_with_blocked_token,
    _ends_with_dangling_token,
    select_first_seconds_range,
    select_smart_caption_ranges,
)

_STYLE_CONTRACT: dict[str, dict[str, object]] = {
    "editorial_gold": {
        "font_name": "Segoe UI",
        "bold": True,
        "uppercase": False,
        "primary": "&H00F8FAFC",
        "active": "&H004FBFEE",
        "outline_color": "&H00141414",
        "back_color": "&H00000000",
        "border_style": 1,
        "outline": 2.4,
        "shadow": 1.5,
        "active_scale": 104,
        "variants": {
            "16:9": (58, 5, 2, 36, 78),
            "9:16": (74, 3, 2, 20, 420),
        },
    },
    "opus_punch": {
        "font_name": "Impact",
        "bold": False,
        "uppercase": True,
        "primary": "&H00FFFFFF",
        "active": "&H0000E5FF",
        "outline_color": "&H00000000",
        "back_color": "&H00000000",
        "border_style": 1,
        "outline": 4.2,
        "shadow": 2.2,
        "active_scale": 106,
        "variants": {
            "16:9": (70, 4, 1, 24, 82),
            "9:16": (88, 3, 2, 18, 420),
        },
    },
    "cyber_neon": {
        "font_name": "Bahnschrift",
        "bold": True,
        "uppercase": True,
        "primary": "&H00F0ECE2",
        "active": "&H00F8BD38",
        "outline_color": "&H002A170F",
        "back_color": "&H00000000",
        "border_style": 1,
        "outline": 3.2,
        "shadow": 1.6,
        "active_scale": 106,
        "variants": {
            "16:9": (62, 4, 2, 28, 78),
            "9:16": (78, 3, 2, 18, 420),
        },
    },
    "cinema_pill": {
        "font_name": "Calibri",
        "bold": True,
        "uppercase": False,
        "primary": "&H00FFFFFF",
        "active": "&H0099E86E",
        "outline_color": "&H6614100C",
        "back_color": "&H6614100C",
        "border_style": 3,
        "outline": 6.0,
        "shadow": 0.0,
        "active_scale": 100,
        "variants": {
            "16:9": (54, 6, 1, 40, 74),
            "9:16": (68, 4, 1, 22, 420),
        },
    },
    "mono_terminal": {
        "font_name": "Consolas",
        "bold": True,
        "uppercase": False,
        "primary": "&H00F1E8E2",
        "active": "&H003C78FB",
        "outline_color": "&H5518120B",
        "back_color": "&H5518120B",
        "border_style": 3,
        "outline": 6.0,
        "shadow": 0.0,
        "active_scale": 100,
        "variants": {
            "16:9": (50, 5, 1, 34, 74),
            "9:16": (62, 3, 1, 19, 420),
        },
    },
}

_LONG_TEXTS = [
    "3 erros que ninguém te conta",
    "linha calma do roteiro a",
    "linha calma do roteiro b",
    "linha calma do roteiro c",
    "Atenção: o segredo é este!",
    "linha calma do roteiro d",
    "linha calma do roteiro e",
    "linha calma do roteiro f",
    "linha calma do roteiro g",
    "linha calma do roteiro h",
    "linha calma do roteiro i",
    "linha calma do roteiro j",
    "linha calma do roteiro k",
    "linha calma do roteiro l",
    "linha calma do roteiro m",
    "linha calma do roteiro n",
    "linha calma do roteiro o",
    "linha calma do roteiro p",
    "linha calma do roteiro q",
    "linha calma do roteiro r",
    "linha calma do roteiro s",
    "linha calma do roteiro t",
    "linha calma do roteiro u",
    "linha calma do roteiro v",
    "linha calma do roteiro w",
    "linha calma do roteiro x",
    "linha calma do roteiro y",
    "linha calma do roteiro z",
    "linha calma do roteiro aa",
    "linha calma do roteiro ab",
    "linha calma do roteiro ac",
    "linha calma do roteiro ad",
    "linha calma do roteiro ae",
    "linha calma do roteiro af",
    "linha calma do roteiro ag",
    "linha calma do roteiro ah",
]


def _transcript_from_texts(
    texts: list[str],
    *,
    start_sec: float = 0.0,
    gap_sec: float = 5.0,
    sentence_sec: float = 3.5,
    duration_sec: float = 180.0,
    width: int = 1920,
    height: int = 1080,
) -> EditedTranscript:
    sentences: list[EditedSentence] = []
    for index, text in enumerate(texts):
        start = start_sec + index * gap_sec
        end = start + sentence_sec
        tokens = text.split()
        share = sentence_sec / len(tokens)
        words = [
            EditedWord(
                word=token,
                edited_start_sec=start + position * share,
                edited_end_sec=start + (position + 1) * share,
                source_start_sec=start + position * share,
                source_end_sec=start + (position + 1) * share,
            )
            for position, token in enumerate(tokens)
        ]
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=text,
                words=words,
            )
        )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration_sec,
        sentences=sentences,
    )


def _word_count(transcript: EditedTranscript) -> int:
    return sum(len(sentence.words) for sentence in transcript.sentences)


def _distance(
    first: SmartCaptionMoment,
    second: SmartCaptionMoment,
) -> float:
    if first.end_sec <= second.start_sec:
        return second.start_sec - first.end_sec
    if second.end_sec <= first.start_sec:
        return first.start_sec - second.end_sec
    return 0.0


def _style_line(ass_text: str, name: str) -> list[str]:
    line = next(
        item
        for item in ass_text.splitlines()
        if item.startswith(f"Style: {name},")
    )
    return line.split(",")


def test_five_elegant_styles_adapt_to_orientation() -> None:
    assert set(ELEGANT_PRESETS) == set(_STYLE_CONTRACT)
    transcript = _transcript_from_texts(
        ["teste"],
        sentence_sec=1.0,
        duration_sec=1.5,
    )
    outline_colors = set()
    active_scales = set()
    for name, contract in _STYLE_CONTRACT.items():
        variants = contract["variants"]
        assert isinstance(variants, dict)
        outline_colors.add(str(contract["outline_color"]))
        active_scales.add(int(str(contract["active_scale"])))
        for orientation, variant in variants.items():
            width, height = (
                (1920, 1080)
                if orientation == "16:9"
                else (1080, 1920)
            )
            font_size, max_words, max_lines, max_chars, margin_v = (
                variant
            )
            preset = resolve_preset(name, width, height)
            assert preset.orientation == orientation
            assert (preset.width, preset.height) == (width, height)
            assert preset.font_name == contract["font_name"]
            assert preset.bold is contract["bold"]
            assert preset.uppercase is contract["uppercase"]
            assert preset.primary_ass_color == contract["primary"]
            assert preset.active_ass_color == contract["active"]
            assert (
                preset.outline_ass_color == contract["outline_color"]
            )
            assert preset.back_ass_color == contract["back_color"]
            assert preset.border_style == contract["border_style"]
            assert preset.outline == contract["outline"]
            assert preset.shadow == contract["shadow"]
            assert (
                preset.active_scale_pct == contract["active_scale"]
            )
            assert preset.font_size == font_size
            assert preset.max_words_per_line == max_words
            assert preset.max_lines == max_lines
            assert preset.max_chars_per_line == max_chars
            assert preset.margin_v == margin_v
            assert preset.description
            if orientation == "9:16":
                assert preset.margin_v >= 400
            for color in (
                preset.primary_ass_color,
                preset.active_ass_color,
                preset.outline_ass_color,
                preset.back_ass_color,
            ):
                assert re.fullmatch(ASS_COLOR_PATTERN, color)

            chunks = build_caption_chunks(
                transcript,
                preset=name,
                width=width,
                height=height,
                tail_linger_sec=0.0,
            )
            ass_text = render_ass(chunks)
            assert "[V4+ Styles]" in ass_text
            fields = _style_line(ass_text, name)
            assert fields[1] in (
                preset.font_name,
                *preset.font_fallbacks,
            )
            assert int(fields[2]) == font_size
            assert fields[3] == contract["primary"]
            assert fields[4] == contract["primary"]
            assert fields[5] == contract["outline_color"]
            assert fields[6] == contract["back_color"]
            assert fields[7] == ("-1" if contract["bold"] else "0")
            scale = int(str(contract["active_scale"]))
            assert f"\\fscx{scale}\\fscy{scale}" in ass_text
    assert len(outline_colors) == len(_STYLE_CONTRACT)
    # v1.8 caps: border_style=3 -> 100, border_style=1 -> <=106.
    assert active_scales == {100, 104, 106}


def test_legacy_presets_remain_available() -> None:
    assert len(PRESETS) == 6
    for name in PRESETS:
        assert resolve_preset(name, 1920, 1080).name == name
    legacy = list_presets("all", include_legacy=True)
    assert len(legacy) == 16
    assert {preset.name for preset in legacy} >= set(PRESETS)
    assert len(list_presets("16:9")) == 5
    assert len(list_presets("9:16")) == 5
    for preset in list_presets("16:9"):
        assert preset.orientation == "16:9"
    for preset in list_presets("9:16"):
        assert preset.orientation == "9:16"
    with pytest.raises(ValueError, match="unknown_caption_preset"):
        resolve_preset("missing", 1920, 1080)


def test_font_fallback_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    editorial = resolve_preset("editorial_gold", 1920, 1080)
    cinema = resolve_preset("cinema_pill", 1920, 1080)
    mono = resolve_preset("mono_terminal", 1920, 1080)

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: set(),
    )
    assert resolve_installed_font(editorial) == "Segoe UI"

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"arial"},
    )
    assert resolve_installed_font(editorial) == "Arial"

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"carlito"},
    )
    assert resolve_installed_font(cinema) == "Calibri"

    monkeypatch.setattr(
        presets,
        "_installed_font_keys",
        lambda: {"liberationmono"},
    )
    assert resolve_installed_font(mono) == "Consolas"


def test_first_seconds_range_contract() -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    ranges = select_first_seconds_range(
        transcript,
        first_seconds=30.0,
    )
    assert len(ranges) == 1
    assert ranges[0].start_sec == 0.0
    assert ranges[0].end_sec == 28.5
    assert ranges[0].preset == ""

    with pytest.raises(ValueError, match="invalid_first_seconds"):
        select_first_seconds_range(transcript, first_seconds=0.0)

    late_only = _transcript_from_texts(
        ["fala tardia"],
        start_sec=40.0,
        duration_sec=60.0,
    )
    assert select_first_seconds_range(late_only) == []

    short = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    short_ranges = select_first_seconds_range(short)
    assert short_ranges[0].end_sec == 18.5


def test_smart_selector_hooks_gap_and_coverage() -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    moments = select_smart_caption_ranges(
        transcript,
        hook_window_sec=30.0,
        max_moments=8,
        max_coverage_ratio=0.28,
        min_gap_sec=18.0,
        hook_preset="opus_punch",
        body_preset="editorial_gold",
    )
    assert moments == sorted(moments, key=lambda item: item.start_sec)
    assert len(moments) <= 8
    hooks = [moment for moment in moments if moment.is_hook]
    assert 1 <= len(hooks) <= 2
    assert all(hook.start_sec < 30.0 for hook in hooks)
    assert all(hook.preset == "opus_punch" for hook in hooks)
    assert any(
        "editorial_turn" in hook.signals
        and "question_or_emphasis" in hook.signals
        for hook in hooks
    )
    for previous, following in zip(moments, moments[1:], strict=False):
        assert previous.end_sec <= following.start_sec
    covered = sum(
        moment.end_sec - moment.start_sec for moment in moments
    )
    assert covered / transcript.edited_duration_sec <= 0.28
    body = [moment for moment in moments if not moment.is_hook]
    assert body
    assert all(moment.preset == "editorial_gold" for moment in body)
    for moment in body:
        assert all(
            _distance(moment, other) >= 18.0
            for other in moments
            if other is not moment
        )

    auto_moments = select_smart_caption_ranges(
        transcript,
        max_moments=0,
    )
    # max_moments=0 auto-scales: max(6, min(28, 180 // 35)) == 6.
    assert 1 <= len(auto_moments) <= 6
    assert auto_moments == sorted(
        auto_moments, key=lambda item: item.start_sec
    )


def _pipeline_case(
    tmp_path: Path,
    transcript: EditedTranscript,
    *,
    name: str,
) -> Path:
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    video = work / "source.mp4"
    video.write_bytes(b"fake video for envelope compilation")
    frames = max(
        1,
        int(round(transcript.edited_duration_sec * 30)),
    )
    profile = KdenliveProfile(
        width=transcript.width,
        height=transcript.height,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video),
        kind="video",
        duration_frames=frames,
        width=transcript.width,
        height=transcript.height,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video),
        edited_duration_sec=transcript.edited_duration_sec,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id=name,
        project_dir=str(work),
        source_video=str(video),
        base_video="",
        base_timeline_path=str(base_path),
        edited_transcript_path=str(transcript_path),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_pipeline_full_first_smart_and_ranges(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="job")

    full = generate_captions_project(
        output_dir=tmp_path / "full",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert full.caption_mode == "full"
    assert full.selected_moments == []
    assert not list((tmp_path / "full").rglob("*.mp4"))
    full_plan = read_json_model(
        Path(full.caption_plan_path),
        CaptionPlan,
    )
    assert full_plan.caption_mode == "full"
    assert full_plan.selected_moments == []
    assert (
        sum(len(chunk.words) for chunk in full_plan.chunks)
        == _word_count(transcript)
    )
    assert full_plan.chunks[-1].end_sec <= 178.72 + 1e-6

    first = generate_captions_project(
        output_dir=tmp_path / "first",
        job_state_path=job_path,
        caption_mode="first_30s",
    )
    assert first.caption_mode == "first_30s"
    first_plan = read_json_model(
        Path(first.caption_plan_path),
        CaptionPlan,
    )
    assert sum(len(chunk.words) for chunk in first_plan.chunks) == 31
    assert all(
        chunk.end_sec <= 28.85 for chunk in first_plan.chunks
    )

    ranges = generate_captions_project(
        output_dir=tmp_path / "ranges",
        job_state_path=job_path,
        ranges=[{"start_sec": 45.0, "end_sec": 53.5}],
    )
    assert ranges.caption_mode == "ranges"
    ranges_plan = read_json_model(
        Path(ranges.caption_plan_path),
        CaptionPlan,
    )
    assert (
        sum(len(chunk.words) for chunk in ranges_plan.chunks) == 10
    )
    assert all(
        45.0 <= chunk.start_sec <= 53.5
        for chunk in ranges_plan.chunks
    )

    smart = generate_captions_project(
        output_dir=tmp_path / "smart",
        job_state_path=job_path,
        caption_mode="smart",
        preset="editorial_gold",
        smart_hook_preset="opus_punch",
        smart_max_moments=4,
    )
    assert smart.caption_mode == "smart"
    assert 1 <= len(smart.selected_moments) <= 4
    assert any(moment.is_hook for moment in smart.selected_moments)
    smart_plan = read_json_model(
        Path(smart.caption_plan_path),
        CaptionPlan,
    )
    assert (
        [moment.model_dump() for moment in smart_plan.selected_moments]
        == [
            moment.model_dump()
            for moment in smart.selected_moments
        ]
    )
    smart_ass = Path(smart.ass_path).read_text(encoding="utf-8")
    assert "Style: opus_punch_media_bottom," in smart_ass
    assert "Style: editorial_gold_media_bottom," in smart_ass

    with pytest.raises(ValueError, match="missing_caption_ranges"):
        generate_captions_project(
            output_dir=tmp_path / "missing",
            job_state_path=job_path,
            caption_mode="ranges",
        )


def test_pipeline_empty_or_invalid_first_seconds(
    tmp_path: Path,
) -> None:
    late = _transcript_from_texts(
        ["fala tardia"],
        start_sec=40.0,
        duration_sec=60.0,
    )
    job_path = _pipeline_case(tmp_path, late, name="late")
    with pytest.raises(ValueError, match="empty_ass_events"):
        generate_captions_project(
            output_dir=tmp_path / "late-out",
            job_state_path=job_path,
            caption_mode="first_30s",
        )
    with pytest.raises(ValueError, match="invalid_first_seconds"):
        generate_captions_project(
            output_dir=tmp_path / "bad-first",
            job_state_path=job_path,
            caption_mode="first_30s",
            first_seconds=0.0,
        )
    smart = generate_captions_project(
        output_dir=tmp_path / "late-smart",
        job_state_path=job_path,
        caption_mode="smart",
    )
    assert smart.chunk_count > 0
    assert smart.selected_moments
    assert all(
        not moment.is_hook for moment in smart.selected_moments
    )


def test_pipeline_short_video_first_and_smart(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="short")

    first = generate_captions_project(
        output_dir=tmp_path / "short-first",
        job_state_path=job_path,
        caption_mode="first_30s",
    )
    assert first.chunk_count > 0
    assert first.caption_mode == "first_30s"

    smart = generate_captions_project(
        output_dir=tmp_path / "short-smart",
        job_state_path=job_path,
        caption_mode="smart",
        smart_hook_preset="opus_punch",
    )
    assert smart.chunk_count > 0
    assert smart.caption_mode == "smart"
    assert smart.selected_moments


def test_smart_moments_never_end_with_dangling_token() -> None:
    transcript = _transcript_from_texts(
        [
            "o Google One Pessoal ou",
            "o plano família vale a pena",
            "segredo importante que você precisa conhecer",
            "respira fundo e continua devagar",
        ],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=20.0,
    )

    moments = select_smart_caption_ranges(transcript, max_moments=4)

    assert moments
    for moment in moments:
        assert not _ends_with_dangling_token(moment.text)
    assert not any(
        moment.text.casefold().rstrip().endswith(" ou")
        for moment in moments
    )


def test_smart_candidate_extension_and_retreat_close_phrases() -> None:
    extending = _transcript_from_texts(
        [
            "o Google One Pessoal ou",
            "plano família vale a pena",
            "texto calmo continua aqui",
        ],
        gap_sec=2.1,
        sentence_sec=2.0,
        duration_sec=10.0,
    )
    candidates = _candidate_windows(
        extending,
        hook_window_sec=30.0,
        min_moment_sec=2.0,
        max_moment_sec=8.5,
    )
    assert not any(
        _ends_with_dangling_token(candidate.text)
        for candidate in candidates
    )
    assert any(
        candidate.start_sec == 0.0
        and candidate.end_sec == pytest.approx(4.1)
        and candidate.text.endswith("pena")
        for candidate in candidates
    )

    retreating = _transcript_from_texts(
        [
            "frase completa e clara",
            "a frase termina ou",
            "outra frase qualquer aqui",
        ],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=20.0,
    )
    retreat_candidates = _candidate_windows(
        retreating,
        hook_window_sec=30.0,
        min_moment_sec=2.2,
        max_moment_sec=8.5,
    )
    assert not any(
        _ends_with_dangling_token(candidate.text)
        for candidate in retreat_candidates
    )
    assert any(
        candidate.start_sec == 0.0
        and candidate.end_sec == pytest.approx(3.5)
        for candidate in retreat_candidates
    )


def test_smart_auto_scales_coverage_on_long_video() -> None:
    transcript = _transcript_from_texts(
        [f"linha calma numero {index} importante" for index in range(180)],
        gap_sec=5.0,
        sentence_sec=4.5,
        duration_sec=900.0,
    )

    moments = select_smart_caption_ranges(transcript, max_moments=0)

    covered = sum(
        moment.end_sec - moment.start_sec for moment in moments
    )
    assert len(moments) <= 25
    assert covered / 900.0 >= 0.10
    assert covered / 900.0 <= 0.28

    explicit = select_smart_caption_ranges(transcript, max_moments=8)
    assert len(explicit) <= 8
    assert explicit


def test_pipeline_range_presets_and_text_corrections(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="ranges-job")

    ranges = generate_captions_project(
        output_dir=tmp_path / "ranges-out",
        job_state_path=job_path,
        ranges=[{"start_sec": 45.0, "end_sec": 53.5}],
    )
    assert ranges.range_presets == [
        {"start_sec": 45.0, "end_sec": 53.5, "preset": ""}
    ]
    assert ranges.reused_cut_alignments == 0
    ranges_plan = read_json_model(
        Path(ranges.caption_plan_path),
        CaptionPlan,
    )
    assert ranges_plan.range_presets == ranges.range_presets

    correction_transcript = _transcript_from_texts(
        ["o team minis chegou hoje"],
        duration_sec=20.0,
    )
    correction_job = _pipeline_case(
        tmp_path,
        correction_transcript,
        name="corr-job",
    )
    corrected = generate_captions_project(
        output_dir=tmp_path / "corr-out",
        job_state_path=correction_job,
        caption_mode="full",
        text_corrections={"team minis": "Gemini"},
    )
    corrected_plan = read_json_model(
        Path(corrected.caption_plan_path),
        CaptionPlan,
    )
    gemini_words = [
        word
        for chunk in corrected_plan.chunks
        for word in chunk.words
        if word.text == "Gemini"
    ]
    assert len(gemini_words) == 1
    assert gemini_words[0].start_sec == pytest.approx(0.7, abs=0.05)
    assert gemini_words[0].end_sec == pytest.approx(2.1, abs=0.05)
    ass_text = Path(corrected.ass_path).read_text(encoding="utf-8")
    assert "Gemini" in ass_text
    assert "minis" not in ass_text


def test_pipeline_default_final_and_stage_paths(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="paths-job")

    result = generate_captions_project(
        output_dir=tmp_path / "paths-out",
        job_state_path=job_path,
        caption_mode="full",
    )

    final_path = Path(result.kdenlive_path)
    assert final_path.name == "source_final.kdenlive"
    assert final_path.is_file()
    stage_path = (
        tmp_path / "paths-out" / "stages" / "source_captions.kdenlive"
    )
    assert stage_path.is_file()
    assert stage_path.read_bytes() == final_path.read_bytes()

    explicit = generate_captions_project(
        output_dir=tmp_path / "paths-out2",
        job_state_path=job_path,
        caption_mode="full",
        project_name="custom_name",
    )
    assert Path(explicit.kdenlive_path).name == (
        "custom_name.kdenlive"
    )
    assert Path(explicit.kdenlive_path).is_file()


def test_smart_moment_rejects_invalid_bounds() -> None:
    with pytest.raises(ValidationError, match="moment_invalid_bounds"):
        SmartCaptionMoment(start_sec=5.0, end_sec=5.0, score=1.0)
    with pytest.raises(ValidationError):
        SmartCaptionMoment(
            start_sec=0.0,
            end_sec=1.0,
            score=1.0,
            unexpected=True,
        )


def test_smart_moments_never_end_with_ellipsis() -> None:
    transcript = _transcript_from_texts(
        [
            "Workspace Education...",
            "continua o assunto aqui agora",
            "segredo importante revelado hoje",
            "respira fundo e continua devagar",
        ],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=20.0,
    )

    moments = select_smart_caption_ranges(transcript, max_moments=4)

    assert moments
    for moment in moments:
        assert not _ends_with_blocked_token(moment.text)
        assert not moment.text.rstrip().endswith("...")


def test_pop_animation_tags_preserve_active_scale() -> None:
    transcript = _transcript_from_texts(
        ["ola mundo novo chegou"],
        duration_sec=20.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 20.0}],
        preset="editorial_gold",
    )
    ass_text = render_ass(chunks)

    assert "\\t(0,70,\\fscx106\\fscy106)" in ass_text
    assert "\\t(70,170,\\fscx104\\fscy104)" in ass_text
    assert "{\\fad(50,30)}" in ass_text


def test_style_rotation_cycles_body_presets(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="rotation-job")

    result = generate_captions_project(
        output_dir=tmp_path / "rotation-out",
        job_state_path=job_path,
        caption_mode="smart",
        preset="editorial_gold",
        smart_hook_preset="opus_punch",
        smart_max_moments=10,
        style_rotation=[
            "editorial_gold",
            "cyber_neon",
            "cinema_pill",
            "mono_terminal",
            "opus_punch",
        ],
    )

    body_presets = {
        moment.preset
        for moment in result.selected_moments
        if not moment.is_hook
    }
    assert len(body_presets) >= 3
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "Style: cyber_neon_media_bottom," in ass_text
    assert "Style: cinema_pill_media_bottom," in ass_text
    assert "\\t(0,70," in ass_text

    with pytest.raises(ValueError, match="unknown_caption_preset"):
        select_smart_caption_ranges(
            transcript,
            style_rotation=["nao-existe"],
        )


def test_pipeline_updates_short_kdenlive_in_place(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS[:4],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="short_01")
    renamed_job = job_path.parent / "short_01_job_state.json"
    job_path.rename(renamed_job)

    result = generate_captions_project(
        output_dir=job_path.parent,
        job_state_path=renamed_job,
        caption_mode="full",
    )

    assert Path(result.kdenlive_path) == (
        job_path.parent / "short_01.kdenlive"
    )
    assert Path(result.kdenlive_path).is_file()
    assert not (job_path.parent / "source_final.kdenlive").exists()


def test_smart_moment_never_starts_mid_sentence() -> None:
    transcript = _transcript_from_texts(
        [
            "o sistema fica complicado demais",
            "que é muito mais fácil assim",
            "com 42 resultados importantes agora.",
            "linha calma do roteiro aqui",
        ],
        sentence_sec=4.0,
        gap_sec=4.0,
        duration_sec=60.0,
    )
    moments = select_smart_caption_ranges(transcript, max_moments=8)
    for moment in moments:
        assert not moment.text.lstrip().casefold().startswith(
            ("que ", "mas ", "ou ")
        ), moment.text
    assert any(
        "sistema fica complicado" in moment.text for moment in moments
    )


def test_smart_hook_covers_strong_4_to_23s_window() -> None:
    transcript = _transcript_from_texts(
        [
            "linha calma inicial aqui",
            "sao 42 resultados segredo erro",
            "atencao cuidado importante agora",
            "linha calma do roteiro aqui",
            "linha calma do roteiro ali",
            "linha calma do roteiro acolá",
        ],
        sentence_sec=4.0,
        gap_sec=4.0,
        duration_sec=120.0,
    )
    moments = select_smart_caption_ranges(transcript, max_moments=8)
    hooks = [moment for moment in moments if moment.is_hook]
    assert hooks
    assert any(
        hook.start_sec < 23.0 and hook.end_sec > 9.0 for hook in hooks
    ), [(hook.start_sec, hook.end_sec) for hook in hooks]


def test_smart_exclude_terms_default_and_disabled() -> None:
    transcript = _transcript_from_texts(
        [
            "porra sao 42 resultados segredo",
            "linha calma do roteiro aqui",
            "atencao cuidado importante agora",
        ],
        sentence_sec=4.0,
        gap_sec=4.0,
        duration_sec=60.0,
    )
    default_moments = select_smart_caption_ranges(
        transcript, max_moments=8
    )
    assert all("porra" not in moment.text for moment in default_moments)

    allowed = select_smart_caption_ranges(
        transcript, max_moments=8, exclude_terms=[]
    )
    assert any("porra" in moment.text for moment in allowed)


def test_pipeline_reuses_jobstate_cut_aligned_words_path(
    tmp_path: Path,
) -> None:
    import json as _json

    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobcut")
    cut_file = tmp_path / "aligned_words.json"
    words = []
    sample = 0
    for word in transcript.sentences[0].words:
        start_sample = int(word.source_start_sec * 48000)
        end_sample = int(word.source_end_sec * 48000)
        words.append(
            {
                "index": sample,
                "text": word.word,
                "start_sample": start_sample,
                "end_sample": end_sample,
            }
        )
        sample += 1
    cut_file.write_text(
        _json.dumps(
            {"version": "4.2", "entries": {"sha-cut-1": words}}
        ),
        encoding="utf-8",
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"cut_aligned_words_path": str(cut_file)}
    )
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "cutreuse out",
        job_state_path=job_path,
        caption_mode="full",
        align_words="auto",
    )
    assert result.reuse_reason == "ok"
    assert result.reused_cut_alignments >= 1
    assert result.reused_cut_alignments_unit == "sentences"
    assert result.reused_cut_words_count == 7
    assert result.selection_diff == []
    assert result.alignment_applied is True


def test_apply_theme_to_preset_recolors_and_refonts() -> None:
    base = resolve_preset("editorial_gold", 1920, 1080)
    themed = apply_theme_to_preset(
        base, load_brand_theme("bernardes_ai")
    )
    assert themed.active_ass_color == "&H00EED322"
    assert themed.font_fallbacks[0] == "Montserrat"
    assert themed.font_size == base.font_size
    assert themed.primary_ass_color == base.primary_ass_color


def test_pipeline_theme_empty_preserves_default_ass(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobtheme")
    plain = generate_captions_project(
        output_dir=tmp_path / "plain out",
        job_state_path=job_path,
        caption_mode="full",
    )
    explicit_empty = generate_captions_project(
        output_dir=tmp_path / "empty theme out",
        job_state_path=job_path,
        caption_mode="full",
        theme="",
        theme_path="",
    )
    assert Path(plain.ass_path).read_text(
        encoding="utf-8"
    ) == Path(explicit_empty.ass_path).read_text(encoding="utf-8")


def test_pipeline_brand_theme_recolors_active_word(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobbern")
    result = generate_captions_project(
        output_dir=tmp_path / "bernardes out",
        job_state_path=job_path,
        caption_mode="full",
        theme="bernardes_ai",
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    # #22D3EE in BGR ASS order.
    assert "&H00EED322" in ass_text


def test_pipeline_custom_theme_path(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobcustom")
    theme_file = tmp_path / "meu_tema.json"
    theme_file.write_text(
        '{"name": "custom", "accent_color": "#112233",'
        ' "secondary_color": "#445566",'
        ' "caption_active_hex": "#112233",'
        ' "caption_font": "Arial Black"}',
        encoding="utf-8",
    )
    result = generate_captions_project(
        output_dir=tmp_path / "custom theme out",
        job_state_path=job_path,
        caption_mode="full",
        theme_path=str(theme_file),
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "&H00332211" in ass_text


def test_pipeline_unknown_theme_raises(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobunknown")
    with pytest.raises(ValueError, match="unknown_brand_theme"):
        generate_captions_project(
            output_dir=tmp_path / "unknown out",
            job_state_path=job_path,
            caption_mode="full",
            theme="nao_existe",
        )


def test_ass_last_word_end_capped_by_word_plus_linger() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="aa", start_sec=0.0, end_sec=0.5, line_index=0
            ),
            CaptionWordTiming(
                text="bb", start_sec=0.5, end_sec=1.0, line_index=0
            ),
        ],
        start_sec=0.0,
        end_sec=3.0,
        preset=preset,
    )
    rows = [
        line.split(",", 9)
        for line in render_ass([chunk]).splitlines()
        if line.startswith("Dialogue:")
    ]

    def _seconds(value: str) -> float:
        hours, minutes, seconds = value.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    assert _seconds(rows[-1][2]) == pytest.approx(1.14, abs=0.02)
    assert _seconds(rows[-1][2]) < 3.0


def test_generate_motion_bottom_collision_shifts_captions(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        AssetEntry,
        StageManifest,
        read_json_model,
        write_json_atomic,
    )

    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="job")
    work = job_path.parent
    manifests_dir = work / "manifests"
    manifests_dir.mkdir(exist_ok=True)
    motion_manifest = StageManifest(
        stage="motion",
        base_video=str(transcript.source_video),
        assets=[
            AssetEntry(
                asset_id="lower_collide",
                stage="motion",
                kind="video",
                path="/tmp/lower.webm",
                start_sec=0.0,
                end_sec=10.0,
                duration_sec=10.0,
                z_hint=20,
                screen_zone="bottom",
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion_manifest)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(
        update={"manifests": {"motion": str(motion_path)}}
    )
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "collision out",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert result.collision_shifts >= 1
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "\\an8" in ass_text
    plan = read_json_model(
        Path(result.caption_plan_path), CaptionPlan
    )
    assert plan.collision_shifts == result.collision_shifts
    assert any(
        chunk.avoid_bottom_overlap for chunk in plan.chunks
    )
    assert all(
        not chunk.avoid_bottom_overlap
        for chunk in plan.chunks
        if chunk.start_sec >= 10.0
    )


def test_generate_channel_profile_applies_theme_and_preset(
    tmp_path: Path,
) -> None:
    from vf_core.themes import hex_to_ass_color, load_brand_theme

    transcript = _transcript_from_texts(_LONG_TEXTS[:6])
    job_path = _pipeline_case(tmp_path, transcript, name="job")
    result = generate_captions_project(
        output_dir=tmp_path / "profile out",
        job_state_path=job_path,
        caption_mode="full",
        channel_profile="bernardes_ai",
    )
    assert "editorial_gold" in result.preset_used
    expected_color = hex_to_ass_color(
        load_brand_theme("bernardes_ai").caption_active_hex
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert expected_color in ass_text
    assert result.collision_shifts == 0


def test_smart_selector_blocked_windows() -> None:
    from vf_captions.smart_selector import (
        select_smart_caption_ranges,
    )

    transcript = _transcript_from_texts(_LONG_TEXTS)
    moments = select_smart_caption_ranges(
        transcript,
        blocked_windows=[(0.0, 30.0)],
    )
    assert moments
    assert all(
        moment.start_sec >= 30.0 or moment.end_sec <= 0.0
        for moment in moments
    )


def test_smart_allow_over_broll_from_profile(tmp_path: Path) -> None:
    transcript = _transcript_from_texts(
        _LONG_TEXTS,
        duration_sec=240.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="paula-job")
    job = read_json_model(job_path, JobState)
    job = job.model_copy(update={"channel_profile": "paula_full"})
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "paula-out",
        job_state_path=job_path,
        caption_mode="smart",
    )
    assert result.chunk_count > 0
    assert result.selected_moments


def test_smart_density_per_minute_caps_moments() -> None:
    texts = [
        f"frase numero {index} com palavras relevantes aqui"
        for index in range(40)
    ]
    transcript = _transcript_from_texts(
        texts, duration_sec=600.0, gap_sec=12.0, sentence_sec=4.0
    )
    sparse = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        captions_per_minute=2.5,
    )
    dense = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        captions_per_minute=4.0,
        captions_window_sec=45.0,
    )
    assert 0 < len(sparse) <= 25
    assert 0 < len(dense) <= 40
    assert len(dense) >= len(sparse)


def test_smart_vetoes_truncated_fragment_when_complete_nearby() -> None:
    assert not _ends_complete_sentence("vai a público")
    assert _ends_complete_sentence("a notícia foi revelada hoje.")
    assert _ends_complete_sentence("você sabia disso?")
    assert not _ends_complete_sentence("termina com ou.")
    transcript = _transcript_from_texts(
        [
            "vai a público",
            "a notícia completa foi revelada hoje.",
            "linha calma do roteiro aqui",
            "linha calma do roteiro ali",
            "linha calma do roteiro acolá",
            "linha calma do roteiro além",
            "linha calma do roteiro ainda",
            "linha calma do roteiro enfim",
        ],
        gap_sec=1.0,
        sentence_sec=3.5,
        duration_sec=60.0,
    )
    moments = select_smart_caption_ranges(transcript, max_moments=4)
    assert moments
    assert all(
        not moment.text.rstrip().endswith("público")
        for moment in moments
    )
    assert any("revelada hoje." in moment.text for moment in moments)

    raw = _transcript_from_texts(
        [
            "linha calma sem pontuacao um",
            "linha calma sem pontuacao dois",
            "linha calma sem pontuacao tres",
            "linha calma sem pontuacao quatro",
        ],
        gap_sec=1.0,
        sentence_sec=3.5,
        duration_sec=30.0,
    )
    assert select_smart_caption_ranges(raw, max_moments=4)


def test_pipeline_smart_selection_diff_on_motion_collision(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AssetEntry, StageManifest

    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="jobdiff")
    work = job_path.parent
    manifests_dir = work / "manifests"
    manifests_dir.mkdir(exist_ok=True)
    motion_manifest = StageManifest(
        stage="motion",
        base_video=str(transcript.source_video),
        assets=[
            AssetEntry(
                asset_id="motion_v4",
                stage="motion",
                kind="video",
                path="/tmp/motion.webm",
                start_sec=0.0,
                end_sec=30.0,
                duration_sec=30.0,
                z_hint=30,
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion_manifest)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(
        update={"manifests": {"motion": str(motion_path)}}
    )
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "diff out",
        job_state_path=job_path,
        caption_mode="smart",
    )
    assert any(
        entry.get("reason") == "collision_v3"
        for entry in result.selection_diff
    )
    assert all(
        moment.start_sec >= 30.0 or moment.end_sec <= 0.0
        for moment in result.selected_moments
    )
    plan = read_json_model(Path(result.caption_plan_path), CaptionPlan)
    assert plan.selection_diff == result.selection_diff
    assert plan.reused_cut_alignments_unit == "sentences"


def test_pipeline_smart_size_rotation_three_sizes(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="jobrot")
    result = generate_captions_project(
        output_dir=tmp_path / "rotation sizes out",
        job_state_path=job_path,
        caption_mode="smart",
        size_rotation=["pequena", "media", "grande"],
    )
    assert result.sizes_used == ["pequena", "media", "grande"]
    assert result.caption_size == "media"
    assert {
        moment.caption_size for moment in result.selected_moments
    } == {"pequena", "media", "grande"}
    plan = read_json_model(Path(result.caption_plan_path), CaptionPlan)
    assert plan.sizes_used == ["pequena", "media", "grande"]


def test_pipeline_inherits_caption_profile_from_job(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobdark")
    job = read_json_model(job_path, JobState).model_copy(
        update={"channel_profile": "dark_channel"}
    )
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "dark out",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert result.caption_size == "media"
    assert result.caption_position == "bottom"
    assert result.sizes_used == ["media"]
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "_media_bottom" in ass_text


def test_generate_default_caption_size_and_position_by_orientation(
    tmp_path: Path,
) -> None:
    long_transcript = _transcript_from_texts(
        ["um dois tres quatro"],
        sentence_sec=2.0,
        duration_sec=3.0,
        width=1920,
        height=1080,
    )
    long_job = _pipeline_case(tmp_path, long_transcript, name="defaults-long")
    long_result = generate_captions_project(
        output_dir=tmp_path / "defaults long out",
        job_state_path=long_job,
        caption_mode="full",
    )
    assert long_result.caption_size == "media"
    assert long_result.caption_position == "bottom"
    long_plan = read_json_model(
        Path(long_result.caption_plan_path), CaptionPlan
    )
    assert long_plan.caption_size == "media"
    assert long_plan.caption_position == "bottom"
    long_ass = Path(long_result.ass_path).read_text(encoding="utf-8")
    assert "_media_bottom" in long_ass

    short_transcript = _transcript_from_texts(
        ["um dois tres quatro"],
        sentence_sec=2.0,
        duration_sec=3.0,
        width=1080,
        height=1920,
    )
    short_job = _pipeline_case(
        tmp_path, short_transcript, name="defaults-short"
    )
    short_result = generate_captions_project(
        output_dir=tmp_path / "defaults short out",
        job_state_path=short_job,
        caption_mode="full",
    )
    assert short_result.caption_size == "grande"
    assert short_result.caption_position == "lower_third"
    short_plan = read_json_model(
        Path(short_result.caption_plan_path), CaptionPlan
    )
    assert short_plan.caption_size == "grande"
    assert short_plan.caption_position == "lower_third"
    short_ass = Path(short_result.ass_path).read_text(encoding="utf-8")
    assert "_grande_lower_third" in short_ass

    job = read_json_model(short_job, JobState).model_copy(
        update={"channel_profile": "bernardes_ai"}
    )
    write_json_atomic(short_job, job)
    portrait_profile = generate_captions_project(
        output_dir=tmp_path / "defaults short profile out",
        job_state_path=short_job,
        caption_mode="full",
    )
    assert portrait_profile.caption_size == "grande"
    assert portrait_profile.caption_position == "lower_third"

    override = generate_captions_project(
        output_dir=tmp_path / "defaults override out",
        job_state_path=long_job,
        caption_mode="full",
        caption_size="pequena",
        caption_position="center",
    )
    assert override.caption_size == "pequena"
    assert override.caption_position == "center"


def test_replay_captions_project_recalculates_collision(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AssetEntry, StageManifest

    from vf_captions.pipeline import replay_captions_project

    transcript = _transcript_from_texts(_LONG_TEXTS)
    job_path = _pipeline_case(tmp_path, transcript, name="jobreplay")
    first = generate_captions_project(
        output_dir=tmp_path / "replay out",
        job_state_path=job_path,
        caption_mode="full",
    )
    assert first.collision_shifts == 0
    manifest_payload = json.loads(
        Path(first.manifest_path).read_text(encoding="utf-8")
    )
    assert manifest_payload["meta"]["replay_spec"]["caption_mode"] == (
        "full"
    )

    work = job_path.parent
    manifests_dir = work / "manifests"
    manifests_dir.mkdir(exist_ok=True)
    motion_manifest = StageManifest(
        stage="motion",
        base_video=str(transcript.source_video),
        assets=[
            AssetEntry(
                asset_id="lower_collide",
                stage="motion",
                kind="video",
                path="/tmp/lower.webm",
                start_sec=0.0,
                end_sec=10.0,
                duration_sec=10.0,
                z_hint=20,
                screen_zone="bottom",
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion_manifest)
    job = read_json_model(Path(first.job_state_path), JobState)
    job = job.model_copy(
        update={
            "manifests": {
                "captions": str(first.manifest_path),
                "motion": str(motion_path),
            }
        }
    )
    write_json_atomic(job_path, job)

    replayed = replay_captions_project(job_path)
    assert replayed.collision_shifts >= 1
    ass_text = Path(replayed.ass_path).read_text(encoding="utf-8")
    assert "\\an8" in ass_text

    # Missing replay_spec fails closed through the CLI payload.
    bare_job = _pipeline_case(tmp_path, transcript, name="jobbare")
    from vf_captions.cli import main as cli_main

    assert cli_main(["replay", str(bare_job)]) == 1


def test_pipeline_layout2_writes_dados_legendas(
    tmp_path: Path,
) -> None:
    from vf_core.kdenlive import validate_kdenlive_file
    transcript = _transcript_from_texts(
        ["um dois tres quatro cinco seis sete"],
        sentence_sec=3.5,
        duration_sec=10.0,
    )
    job_path = _pipeline_case(tmp_path, transcript, name="jobdados")
    job = read_json_model(job_path, JobState).model_copy(
        update={"layout_version": 2}
    )
    write_json_atomic(job_path, job)
    output = job_path.parent
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
        caption_mode="full",
    )
    assert Path(result.ass_path).parent.name == "legendas"
    assert Path(result.ass_path).is_file()
    assert Path(result.srt_path).parent.name == "legendas"
    assert Path(result.caption_plan_path).parent.name == "legendas"
    assert Path(result.manifest_path).parent.name == "manifests"
    assert Path(result.manifest_path).parent.parent.name == "_dados"
    assert Path(result.kdenlive_path).parent == output
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )


def test_smart_captions_per_minute_reaches_density_target() -> None:
    transcript = _transcript_from_texts(
        [
            f"frase completa numero {index} importante."
            for index in range(130)
        ],
        gap_sec=5.0,
        sentence_sec=4.5,
        duration_sec=650.0,
    )

    moments = select_smart_caption_ranges(
        transcript,
        captions_per_minute=4.0,
    )

    assert len(moments) >= 36
    assert all(
        _ends_complete_sentence(moment.text) for moment in moments
    )


def test_suggest_generate_smart_count_parity(tmp_path: Path) -> None:
    from vf_captions.mcp_server import captions_suggest_smart_impl

    transcript = _transcript_from_texts(
        [
            f"frase completa numero {index} importante."
            for index in range(130)
        ],
        gap_sec=5.0,
        sentence_sec=4.5,
        duration_sec=650.0,
    )
    job_path = _pipeline_case(
        tmp_path, transcript, name="parity-job"
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"channel_profile": "dark_channel"}
    )
    write_json_atomic(job_path, job)

    suggested = captions_suggest_smart_impl(
        job_state_path=str(job_path)
    )
    generated = generate_captions_project(
        output_dir=tmp_path / "parity-out",
        job_state_path=job_path,
        caption_mode="smart",
    )

    assert suggested["ok"] is True
    assert len(suggested["moments"]) == len(
        generated.selected_moments
    )
    assert len(suggested["moments"]) >= 36


def test_generate_inherits_job_text_corrections(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        [
            "Semaltman apresentou resultados hoje.",
            "segunda frase continua aqui.",
        ],
        duration_sec=20.0,
    )
    job_path = _pipeline_case(
        tmp_path, transcript, name="corrections-job"
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={
            "text_corrections": {"Semaltman": "Sam Altman"}
        }
    )
    write_json_atomic(job_path, job)

    inherited = generate_captions_project(
        output_dir=tmp_path / "corr-out",
        job_state_path=job_path,
        caption_mode="full",
    )
    ass_text = Path(inherited.ass_path).read_text(encoding="utf-8")
    cleaned = re.sub(r"\{[^}]*\}", "", ass_text)
    assert "Sam Altman" in cleaned
    assert "Semaltman" not in cleaned

    overridden = generate_captions_project(
        output_dir=tmp_path / "corr-out2",
        job_state_path=job_path,
        caption_mode="full",
        text_corrections={"Semaltman": "Samuel Altman"},
    )
    ass2 = Path(overridden.ass_path).read_text(encoding="utf-8")
    cleaned2 = re.sub(r"\{[^}]*\}", "", ass2)
    assert "Samuel" in cleaned2


def test_min_gap_sec_exposed_in_mcp_and_cli() -> None:
    import inspect
    import subprocess
    import sys

    from vf_captions.mcp_server import captions_generate_impl

    assert "min_gap_sec" in inspect.signature(
        captions_generate_impl
    ).parameters
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_captions.cli",
            "generate",
            "--help",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert "--min-gap-sec" in completed.stdout


def test_generate_preserves_short_kdenlive_name(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(_LONG_TEXTS)
    input_job_path = _pipeline_case(
        tmp_path, transcript, name="short-input-job"
    )
    output = tmp_path / "short proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = read_json_model(input_job_path, JobState).model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    short_job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(short_job_path, job)

    result = generate_captions_project(
        output_dir=output,
        job_state_path=short_job_path,
        caption_mode="full",
    )

    assert result.kdenlive_path == str(short_kdenlive.resolve())
    assert not (output / "job_state.json").exists()
    assert not (output / "short_01_job_state.json").exists()


def test_generate_applies_job_text_corrections_decimal_to_ass(
    tmp_path: Path,
) -> None:
    transcript = _transcript_from_texts(
        ["BENT 4 .1 saiu hoje."],
        sentence_sec=3.5,
        duration_sec=20.0,
    )
    job_path = _pipeline_case(
        tmp_path, transcript, name="decimal-corrections"
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={
            "text_corrections": {"BENT 4 .1": "Bento 4.1"}
        }
    )
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "decimal out",
        job_state_path=job_path,
        caption_mode="full",
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    cleaned = re.sub(r"\{[^}]*\}", "", ass_text)
    assert "Bento 4.1" in cleaned
    assert "BENT 4 .1" not in cleaned
    assert "BENT" not in cleaned

    short_job_path = _pipeline_case(
        tmp_path, transcript, name="short_02"
    )
    short_job = read_json_model(short_job_path, JobState).model_copy(
        update={
            "job_id": "short_02",
            "text_corrections": {"BENT 4 .1": "Bento 4.1"},
        }
    )
    write_json_atomic(short_job_path, short_job)
    short_result = generate_captions_project(
        output_dir=tmp_path / "short decimal out",
        job_state_path=short_job_path,
        caption_mode="full",
    )
    short_ass = Path(short_result.ass_path).read_text(encoding="utf-8")
    short_cleaned = re.sub(r"\{[^}]*\}", "", short_ass)
    assert "Bento 4.1" in short_cleaned
    assert "BENT 4 .1" not in short_cleaned


def test_select_smart_moments_avoid_windows_keeps_coverage_band() -> None:
    from vf_captions.smart_selector import select_smart_moments

    transcript = _transcript_from_texts(
        [
            f"linha calma numero {index} importante."
            for index in range(120)
        ],
        gap_sec=5.0,
        sentence_sec=3.5,
        duration_sec=600.0,
    )
    avoid_windows = [(0.0, 30.0), (100.0, 130.0), (300.0, 330.0)]
    moments = select_smart_moments(
        transcript,
        max_moments=0,
        avoid_windows=avoid_windows,
    )
    assert moments
    assert moments == sorted(moments, key=lambda item: item.start_sec)
    coverage = sum(
        moment.end_sec - moment.start_sec for moment in moments
    ) / transcript.edited_duration_sec
    assert 0.12 <= coverage <= 0.22
    assert all(
        not any(
            moment.start_sec < end and moment.end_sec > start
            for start, end in avoid_windows
        )
        for moment in moments
    )

    extreme = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        avoid_windows=[(0.0, 540.0)],
    )
    assert all(
        moment.start_sec >= 540.0 or moment.end_sec <= 0.0
        for moment in extreme
    )
    extreme_coverage = sum(
        moment.end_sec - moment.start_sec for moment in extreme
    ) / transcript.edited_duration_sec
    assert extreme_coverage <= 0.22

    soft_only = select_smart_caption_ranges(
        transcript,
        max_moments=0,
        soft_windows=[(0.0, 540.0)],
    )
    assert soft_only
    assert all(
        moment.start_sec >= 540.0 or moment.end_sec <= 0.0
        for moment in soft_only
    )
````

## File: vf-captions/tests/test_captions_sync_fix.py
````python
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    write_json_atomic,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

from vf_captions.aligner import (
    _aggregate_word_spans,
    _clamp_words_to_speech_end,
    _ctc_tokens_for_words,
    _normalize_word_for_ctc,
    _viterbi_align_tokens,
    align_transcript_ranges,
)
from vf_captions.ass_writer import render_ass
from vf_captions.chunker import build_caption_chunks


def _transcript(
    words: list[tuple[str, float, float]],
    *,
    sentence_start: float,
    sentence_end: float,
    duration: float,
) -> EditedTranscript:
    edited_words = [
        EditedWord(
            word=text,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
        )
        for text, start, end in words
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=sentence_start,
        edited_end_sec=sentence_end,
        source_start_sec=sentence_start,
        source_end_sec=sentence_end,
        text=" ".join(text for text, _, _ in words),
        words=edited_words,
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[sentence],
    )


def _dialogue_rows(ass_text: str) -> list[list[str]]:
    return [
        line.split(",", 9)
        for line in ass_text.splitlines()
        if line.startswith("Dialogue:")
    ]


def _ass_seconds(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def test_last_word_extends_to_sentence_end() -> None:
    transcript = _transcript(
        [
            ("primeira", 0.0, 1.0),
            ("ultima", 1.0, 1.75),
        ],
        sentence_start=0.0,
        sentence_end=2.4,
        duration=2.4,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.4}],
        preset="yt_clean",
    )
    rows = _dialogue_rows(render_ass(chunks))
    last_end = _ass_seconds(rows[-1][2])
    # v2.9 ceiling: "ultima" (6 chars) caps at 0.88 s from 1.0 s;
    # ASS last event ends at word end + 0.12 linger allowance.
    assert 1.85 <= last_end <= 2.05


def test_active_word_slots_have_zero_flicker() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 1.0),
            ("dois", 1.12, 1.5),
        ],
        sentence_start=0.0,
        sentence_end=1.5,
        duration=2.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="yt_clean",
    )
    rows = _dialogue_rows(render_ass(chunks))
    assert len(rows) == 2
    assert _ass_seconds(rows[0][2]) == _ass_seconds(rows[1][1])


def test_tail_linger_never_overlaps_next_chunk() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 1.0),
            ("dois", 1.05, 2.0),
        ],
        sentence_start=0.0,
        sentence_end=2.0,
        duration=2.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="yt_clean",
        max_words_per_line=1,
        max_lines=1,
        tail_linger_sec=0.22,
    )
    assert len(chunks) == 2
    assert chunks[0].end_sec <= chunks[1].start_sec


def test_timing_offset_clamps_to_zero() -> None:
    transcript = _transcript(
        [("inicio", 0.05, 0.5)],
        sentence_start=0.05,
        sentence_end=1.0,
        duration=1.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 1.0}],
        preset="yt_clean",
        timing_offset_ms=-200,
    )
    assert chunks
    assert chunks[0].words[0].start_sec == 0.0


def test_aligner_off_auto_ctc_without_dependencies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transcript = _transcript(
        [("um", 0.0, 1.0)],
        sentence_start=0.0,
        sentence_end=1.0,
        duration=2.0,
    )
    source = tmp_path / "source.mp4"
    source.write_bytes(b"not used in off mode")

    unchanged, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="off",
    )
    assert unchanged is transcript
    assert info["applied"] is False

    monkeypatch.setattr(
        "vf_captions.aligner._dependencies_available",
        lambda: False,
    )
    auto_transcript, auto_info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="auto",
    )
    assert auto_transcript is transcript
    assert auto_info["applied"] is False
    assert auto_info["reason"] == "optional_dependency_missing"

    with pytest.raises(RuntimeError, match="aligner_unavailable"):
        align_transcript_ranges(
            transcript,
            source,
            [(0.0, 2.0)],
            mode="ctc",
        )
    missing_source = tmp_path / "missing.mp4"
    auto_missing, auto_missing_info = align_transcript_ranges(
        transcript,
        missing_source,
        [(0.0, 2.0)],
        mode="auto",
    )
    assert auto_missing is transcript
    assert auto_missing_info["applied"] is False
    assert auto_missing_info["reason"] == "video_not_found"
    with pytest.raises(FileNotFoundError, match="video_not_found"):
        align_transcript_ranges(
            transcript,
            missing_source,
            [(0.0, 2.0)],
            mode="ctc",
        )


def _make_mp4(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(path),
        ],
        timeout=60.0,
        stage="captions_aligner_test",
    )
    return path


def test_aligner_fake_model_shifts_last_word(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    calls: dict[str, object] = {}

    class FakeAligner:
        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            calls["words"] = words
            calls["sample_rate"] = sample_rate
            # spans are relative to the padded extraction window
            return [(0.15, 0.53), (0.53, 0.73)]

    def loader(model_id: str, *, device: str) -> FakeAligner:
        calls["model_id"] = model_id
        calls["device"] = device
        return FakeAligner()

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=tmp_path / "aligner-cache",
    )
    assert info["applied"] is True
    assert info["aligned_sentences"] == 1
    assert info["reason"] == "ok"
    assert info["device_used"] == "cpu"
    assert calls["words"] == ["um", "dois"]
    assert calls["sample_rate"] == 16000
    assert calls["device"] == "auto"
    sentence = aligned.sentences[0]
    assert sentence.words[-1].source_end_sec == pytest.approx(1.58)
    assert sentence.words[-1].edited_end_sec == pytest.approx(1.58)
    offset = (
        sentence.edited_start_sec - sentence.source_start_sec
    )
    assert offset == pytest.approx(0.0)


def test_normalize_word_for_ctc_pt_numbers_and_accents() -> None:
    assert _normalize_word_for_ctc("2026") == "dois zero dois seis"
    assert _normalize_word_for_ctc("30%") == "trinta"
    assert _normalize_word_for_ctc("ação público,") == "açãopúblico"
    assert _normalize_word_for_ctc("...") == ""
    assert _normalize_word_for_ctc("—") == ""


def test_ctc_tokens_use_delimiter_between_words() -> None:
    vocab = {"a": 1, "b": 2, "|": 9, "[pad]": 0}
    token_ids, specs = _ctc_tokens_for_words(["ab", "ba"], vocab, 0)
    assert token_ids == [1, 2, 9, 2, 1]
    assert specs == [(0, 2), (3, 2)]


def test_viterbi_vectorized_spans() -> None:
    import numpy as np

    log_probs = np.full((12, 4), -20.0)
    log_probs[0:3, 0] = 5.0
    log_probs[3:6, 1] = 5.0
    log_probs[6, 0] = 5.0
    log_probs[7:11, 2] = 5.0
    log_probs[11, 0] = 5.0
    spans = _viterbi_align_tokens(log_probs, [1, 2], 0)
    assert spans == [(3, 6), (7, 11)]


def test_aggregate_spans_interpolates_punctuation_word() -> None:
    spans = _aggregate_word_spans(
        [(0, 2), (4, 6)],
        [(0, 1), (1, 0), (1, 1)],
        8,
    )
    assert spans == [(0.0, 0.25), (0.25, 0.5), (0.5, 0.75)]


def test_aligner_disk_cache_hit_and_corrupt_recovery(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "cache_source.mp4")

    class CountingAligner:
        def __init__(self) -> None:
            self.calls = 0

        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            self.calls += 1
            return [(0.15, 0.35), (0.35, 0.55)]

    def make_transcript(text: str) -> EditedTranscript:
        first, second = text.split()
        return _transcript(
            [(first, 0.5, 0.8), (second, 0.8, 1.1)],
            sentence_start=0.5,
            sentence_end=1.1,
            duration=2.0,
        )

    aligner = CountingAligner()

    def loader(model_id: str, *, device: str) -> CountingAligner:
        return aligner

    cache_dir = tmp_path / "cache"
    transcript = make_transcript("cache exame")
    first_aligned, first_info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=cache_dir,
    )
    second_aligned, second_info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=cache_dir,
    )
    assert first_info["applied"] is True
    assert second_info["applied"] is True
    assert aligner.calls == 1
    assert (
        second_aligned.sentences[0].words[-1].source_end_sec
        == first_aligned.sentences[0].words[-1].source_end_sec
    )

    corrupt_dir = tmp_path / "corrupt-cache"
    corrupt_dir.mkdir()
    (corrupt_dir / "aligned_captions_cache.json").write_text(
        "{not json",
        encoding="utf-8",
    )
    recovered, info = align_transcript_ranges(
        make_transcript("cache corrupto"),
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=corrupt_dir,
    )
    assert info["applied"] is True
    assert aligner.calls == 2
    import json

    cached = json.loads(
        (corrupt_dir / "aligned_captions_cache.json").read_text(
            encoding="utf-8"
        )
    )
    assert isinstance(cached, dict) and cached
    assert recovered.sentences[0].words


def _cut_words_file(path: Path, words: list[dict[str, object]]) -> Path:
    path.write_text(
        json.dumps(
            {"version": "4.2", "entries": {"sha-cut-1": words}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def test_aligner_reuses_cut_aligned_words_without_ctc(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 60000,
                "end_sample": 69600,
            },
        ],
    )
    calls: list[str] = []

    def exploding_loader(model_id: str, *, device: str):
        calls.append(model_id)
        raise AssertionError("CTC model must not be loaded on reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "aligner-cache",
        cut_aligned_words_path=cut_file,
    )

    assert calls == []
    assert info["applied"] is True
    assert info["aligned_sentences"] == 1
    assert info["reused_cut_alignments"] == 1
    assert info["reason"] == "reused_cut_alignments"
    sentence = aligned.sentences[0]
    assert sentence.words[0].source_start_sec == pytest.approx(1.05)
    assert sentence.words[-1].source_end_sec == pytest.approx(1.45)
    assert sentence.words[-1].edited_end_sec == pytest.approx(1.45)


def test_aligner_cut_file_malformed_or_partial_falls_back_to_ctc(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )

    class FakeAligner:
        def __init__(self) -> None:
            self.calls = 0

        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            self.calls += 1
            return [(0.15, 0.53), (0.53, 0.73)]

    fake = FakeAligner()

    def loader(model_id: str, *, device: str) -> FakeAligner:
        return fake

    malformed = tmp_path / "aligned_words.json"
    malformed.write_text("{not json", encoding="utf-8")
    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=tmp_path / "cache-malformed",
        cut_aligned_words_path=malformed,
    )
    assert info["reused_cut_alignments"] == 0
    assert fake.calls == 1
    assert aligned.sentences[0].words[-1].source_end_sec == pytest.approx(
        1.58
    )

    partial_file = _cut_words_file(
        tmp_path / "aligned_words_partial.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            }
        ],
    )
    aligned_partial, info_partial = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=loader,
        cache_dir=tmp_path / "cache-partial",
        cut_aligned_words_path=partial_file,
    )
    assert info_partial["reused_cut_alignments"] == 0
    assert fake.calls == 2
    assert aligned_partial.sentences[0].words[-1].source_end_sec == (
        pytest.approx(1.58)
    )


def test_aligner_clamps_last_word_end_without_pad_leak(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )

    class FakeAligner:
        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            # Last span ends past sentence_end+0.04 (pad leak).
            return [(0.15, 0.5), (0.5, 0.85)]

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "aligner-cache-clamp",
    )

    assert info["applied"] is True
    last = aligned.sentences[0].words[-1]
    assert last.source_end_sec <= 1.6 + 0.04 + 1e-9
    assert last.source_end_sec == pytest.approx(1.64)


def test_aligner_reuse_reason_and_work_dir_discovery(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    cut_file = work_dir / "aligned_words.json"
    cut_file.write_text(
        json.dumps(
            {
                "version": "4.2",
                "entries": {
                    "sha-work": [
                        {
                            "index": 0,
                            "text": "um",
                            "start_sample": 50400,
                            "end_sample": 60000,
                        },
                        {
                            "index": 1,
                            "text": "dois",
                            "start_sample": 60000,
                            "end_sample": 69600,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    def exploding_loader(model_id: str, *, device: str):
        raise AssertionError("CTC must not load when cut cache reuses")

    reused, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "cache-work",
        cut_aligned_words_path=cut_file,
    )
    assert info["reuse_reason"] == "ok"
    assert info["reused_cut_alignments"] == 1
    assert reused.sentences[0].words[-1].source_end_sec <= 1.64 + 1e-9

    class FakeAligner:
        def align_words(
            self,
            audio: object,
            sample_rate: int,
            words: list[str],
        ) -> list[tuple[float, float]]:
            return [(0.15, 0.53), (0.53, 0.73)]

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{broken", encoding="utf-8")
    _aligned, info_invalid = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "cache-invalid",
        cut_aligned_words_path=invalid,
    )
    assert info_invalid["reuse_reason"] == "invalid_cut_cache_json"
    assert info_invalid["reused_cut_alignments"] == 0

    missing_info_transcript, info_missing = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 2.0)],
        mode="ctc",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "cache-missing",
        cut_aligned_words_path=tmp_path / "absent.json",
    )
    assert info_missing["reuse_reason"] == (
        "cut_aligned_words_not_found"
    )
    assert missing_info_transcript.sentences[0].words


def test_chunker_tail_linger_respected_when_aligned() -> None:
    transcript = _transcript(
        [
            ("um", 1.0, 1.2),
            ("dois", 1.2, 1.4),
        ],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=2.0,
    )
    warnings: list[str] = []
    notes: list[str] = []
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="editorial_gold",
        tail_linger_sec=0.22,
        alignment_applied=True,
        warnings_out=warnings,
        tail_linger_note_out=notes,
    )

    # v1.4: no hidden 0.12 clamp — 0.22 is honored when the gap allows.
    assert "tail_linger_clamped" not in warnings
    assert notes == []
    assert chunks[-1].end_sec == pytest.approx(1.62, abs=0.02)


def test_chunker_tail_linger_clamped_by_next_chunk_note() -> None:
    transcript = _transcript(
        [
            ("um", 0.0, 1.0),
            ("dois", 1.05, 2.0),
        ],
        sentence_start=0.0,
        sentence_end=2.0,
        duration=2.0,
    )
    warnings: list[str] = []
    notes: list[str] = []
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.0}],
        preset="yt_clean",
        max_words_per_line=1,
        max_lines=1,
        tail_linger_sec=0.22,
        alignment_applied=True,
        warnings_out=warnings,
        tail_linger_note_out=notes,
    )
    assert len(chunks) == 2
    assert "tail_linger_clamped" in warnings
    assert notes and "next_chunk_gap" in notes[0]
    assert chunks[0].end_sec <= chunks[1].start_sec


def test_clamp_words_to_speech_end_rms_synthetic() -> None:
    sample_rate = 16000
    tone = (
        np.sin(2 * np.pi * 440 * np.arange(12800) / sample_rate)
        * 0.5
    )
    silence = np.zeros(22400)
    audio = np.concatenate([tone, silence]).astype(np.float32)
    words = [
        EditedWord(
            word="inicio",
            edited_start_sec=0.0,
            edited_end_sec=0.4,
            source_start_sec=0.0,
            source_end_sec=0.4,
        ),
        EditedWord(
            word="esticada",
            edited_start_sec=0.4,
            edited_end_sec=2.1,
            source_start_sec=0.4,
            source_end_sec=2.1,
        ),
    ]
    clamped = _clamp_words_to_speech_end(words, audio, sample_rate)
    assert clamped[-1].source_end_sec <= 0.92
    assert clamped[-1].source_end_sec >= 0.46
    assert clamped[-1].edited_end_sec <= 0.92

    muted = np.zeros_like(audio)
    untouched = _clamp_words_to_speech_end(words, muted, sample_rate)
    assert untouched[-1].source_end_sec == pytest.approx(2.1)


def test_hyphen_tokens_merged_into_single_word() -> None:
    for tokens in (
        [("e", 0.0, 0.2), ("-mail", 0.2, 0.5)],
        [("e", 0.0, 0.15), ("-", 0.15, 0.25), ("mail", 0.25, 0.5)],
    ):
        transcript = _transcript(
            tokens,
            sentence_start=0.0,
            sentence_end=0.5,
            duration=1.0,
        )
        chunks = build_caption_chunks(
            transcript,
            [{"start_sec": 0.0, "end_sec": 1.0}],
            preset="editorial_gold",
            tail_linger_sec=0.0,
        )
        texts = [word.text for chunk in chunks for word in chunk.words]
        assert texts == ["e-mail"]


def test_final_word_duration_cap_with_gap() -> None:
    long_sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=2.0,
        source_start_sec=0.0,
        source_end_sec=2.0,
        text="casa",
        words=[
            EditedWord(
                word="casa",
                edited_start_sec=0.0,
                edited_end_sec=2.0,
                source_start_sec=0.0,
                source_end_sec=2.0,
            )
        ],
    )
    next_sentence = EditedSentence(
        id=1,
        edited_start_sec=3.0,
        edited_end_sec=3.5,
        source_start_sec=3.0,
        source_end_sec=3.5,
        text="depois",
        words=[
            EditedWord(
                word="depois",
                edited_start_sec=3.0,
                edited_end_sec=3.5,
                source_start_sec=3.0,
                source_end_sec=3.5,
            )
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=4.0,
        sentences=[long_sentence, next_sentence],
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 4.0}],
        preset="editorial_gold",
        tail_linger_sec=0.0,
    )
    # cap = max(0.45, min(1.25, 4*0.11+0.22)) = 0.66
    assert chunks[0].words[0].end_sec == pytest.approx(0.66, abs=0.02)


def test_aligner_partial_cut_cache_reason_trimmed_clips(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    first = _transcript(
        [("um", 1.0, 1.2), ("dois", 1.2, 1.4)],
        sentence_start=1.0,
        sentence_end=1.6,
        duration=4.0,
    )
    second = EditedSentence(
        id=1,
        edited_start_sec=2.5,
        edited_end_sec=3.1,
        source_start_sec=2.5,
        source_end_sec=3.1,
        text="tres quatro",
        words=[
            EditedWord(
                word="tres",
                edited_start_sec=2.5,
                edited_end_sec=2.8,
                source_start_sec=2.5,
                source_end_sec=2.8,
            ),
            EditedWord(
                word="quatro",
                edited_start_sec=2.8,
                edited_end_sec=3.1,
                source_start_sec=2.8,
                source_end_sec=3.1,
            ),
        ],
    )
    transcript = first.model_copy(
        update={"sentences": [first.sentences[0], second]}
    )
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 60000,
                "end_sample": 69600,
            },
        ],
    )

    class FakeAligner:
        def align_words(self, audio, sample_rate, words):
            return [(0.0, 0.3)] * len(words)

    _aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 4.0)],
        mode="auto",
        model_loader=lambda model_id, *, device: FakeAligner(),
        cache_dir=tmp_path / "cache-partial",
        cut_aligned_words_path=cut_file,
    )
    assert info["reused_cut_alignments"] == 1
    assert info["reuse_reason"] == (
        "cut_cache_only_covers_trimmed_clips"
    )


def test_clamp_chunks_to_edited_audio_stretched_word() -> None:
    from vf_captions.aligner import clamp_chunks_to_edited_audio
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    sample_rate = 16000
    tone = (
        np.sin(
            2 * np.pi * 440 * np.arange(int(1.2 * sample_rate))
            / sample_rate
        )
        * 0.5
    )
    audio = np.concatenate(
        [tone, np.zeros(int(3.8 * sample_rate))]
    ).astype(np.float32)
    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="final",
                start_sec=1.0,
                end_sec=4.5,
                line_index=0,
            )
        ],
        start_sec=1.0,
        end_sec=4.5,
        preset=preset,
    )
    clamped, _n = clamp_chunks_to_edited_audio(
        [chunk], audio, sample_rate
    )
    assert clamped[0].words[-1].end_sec <= 1.40
    assert clamped[0].words[-1].end_sec >= 1.28
    assert clamped[0].end_sec == clamped[0].words[-1].end_sec

    muted = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="final",
                start_sec=1.0,
                end_sec=4.5,
                line_index=0,
            )
        ],
        start_sec=1.0,
        end_sec=4.5,
        preset=preset,
    )
    untouched, _n2 = clamp_chunks_to_edited_audio(
        [muted], np.zeros_like(audio), sample_rate
    )
    assert untouched[0].words[-1].end_sec == pytest.approx(4.5)


def test_chunker_last_word_ceiling_without_audio() -> None:
    transcript = _transcript(
        [
            ("sol", 0.0, 0.3),
            ("brilha", 0.3, 3.3),
        ],
        sentence_start=0.0,
        sentence_end=3.3,
        duration=3.4,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 3.4}],
        preset="yt_clean",
        tail_linger_sec=0.0,
    )
    last = chunks[-1].words[-1]
    assert last.text == "brilha"
    assert last.end_sec - last.start_sec <= 0.95
    assert last.end_sec <= chunks[-1].end_sec <= last.end_sec + 0.12 + 1e-6


def test_aligner_textual_reuse_with_temporal_shift(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 6.05, 6.25),
            ("dois", 6.25, 6.45),
        ],
        sentence_start=6.0,
        sentence_end=6.6,
        duration=8.0,
    )
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 50400,
                "end_sample": 60000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 60000,
                "end_sample": 69600,
            },
        ],
    )

    def exploding_loader(model_id: str, *, device: str):
        raise AssertionError("CTC model must not be loaded on reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 8.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "aligner-cache",
        cut_aligned_words_path=cut_file,
    )
    assert info["applied"] is True
    assert info["reused_cut_alignments"] == 1
    sentence = aligned.sentences[0]
    assert sentence.words[0].source_start_sec == pytest.approx(6.05)
    assert sentence.words[-1].source_end_sec == pytest.approx(6.45)
    assert sentence.words[-1].edited_end_sec == pytest.approx(6.45)


def test_aligner_textual_reuse_picks_nearest_occurrence(
    tmp_path: Path,
) -> None:
    source = _make_mp4(tmp_path / "source.mp4")
    transcript = _transcript(
        [
            ("um", 198.0, 198.2),
            ("dois", 198.2, 198.4),
        ],
        sentence_start=198.0,
        sentence_end=198.6,
        duration=210.0,
    )
    cut_file = _cut_words_file(
        tmp_path / "aligned_words.json",
        [
            {
                "index": 0,
                "text": "um",
                "start_sample": 480000,
                "end_sample": 504000,
            },
            {
                "index": 1,
                "text": "dois",
                "start_sample": 504000,
                "end_sample": 528000,
            },
            {
                "index": 2,
                "text": "um",
                "start_sample": 9600000,
                "end_sample": 9609600,
            },
            {
                "index": 3,
                "text": "dois",
                "start_sample": 9609600,
                "end_sample": 9619200,
            },
        ],
    )

    def exploding_loader(model_id: str, *, device: str):
        raise AssertionError("CTC model must not be loaded on reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        source,
        [(0.0, 210.0)],
        mode="ctc",
        model_loader=exploding_loader,
        cache_dir=tmp_path / "aligner-cache",
        cut_aligned_words_path=cut_file,
    )
    assert info["reused_cut_alignments"] == 1
    sentence = aligned.sentences[0]
    # Nearest occurrence (t=200 s, 0.2 s words) wins over t=10 s (0.5 s).
    assert sentence.words[0].source_start_sec == pytest.approx(198.0)
    assert sentence.words[0].source_end_sec == pytest.approx(198.2)
    assert sentence.words[1].source_end_sec == pytest.approx(198.4)


def test_clamp_chunks_internal_long_word() -> None:
    from vf_captions.aligner import clamp_chunks_to_edited_audio
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    sample_rate = 16000

    def _tone(seconds: float) -> np.ndarray:
        return (
            np.sin(
                2
                * np.pi
                * 440
                * np.arange(int(seconds * sample_rate))
                / sample_rate
            )
            * 0.5
        )

    audio = np.concatenate(
        [_tone(1.0), np.zeros(sample_rate), _tone(1.0)]
    ).astype(np.float32)
    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="aa", start_sec=0.0, end_sec=0.5, line_index=0
            ),
            CaptionWordTiming(
                text="longa", start_sec=0.5, end_sec=2.0, line_index=0
            ),
            CaptionWordTiming(
                text="cc", start_sec=2.0, end_sec=2.5, line_index=0
            ),
        ],
        start_sec=0.0,
        end_sec=2.5,
        preset=preset,
    )
    clamped, count = clamp_chunks_to_edited_audio(
        [chunk], audio, sample_rate
    )
    assert count == 1
    assert clamped[0].words[1].end_sec <= 1.2
    assert clamped[0].words[1].end_sec >= 1.0


def _ass_times_cs(ass_text: str) -> list[tuple[int, int]]:
    def _cs(stamp: str) -> int:
        _h, rest = stamp.split(":", 1)
        minutes, rest = rest.split(":", 1)
        seconds, centis = rest.split(".")
        return (
            int(minutes) * 6000
            + int(seconds) * 100
            + int(centis)
        )

    rows = []
    for line in ass_text.splitlines():
        if line.startswith("Dialogue:"):
            parts = line.split(",", 3)
            rows.append((_cs(parts[1]), _cs(parts[2])))
    return rows


def test_render_ass_inter_chunk_monotonic_centiseconds() -> None:
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunks = [
        CaptionChunk(
            words=[
                CaptionWordTiming(
                    text="aa", start_sec=0.5, end_sec=1.004, line_index=0
                )
            ],
            start_sec=0.5,
            end_sec=1.004,
            preset=preset,
        ),
        CaptionChunk(
            words=[
                CaptionWordTiming(
                    text="bb", start_sec=1.005, end_sec=1.5, line_index=0
                )
            ],
            start_sec=1.005,
            end_sec=1.5,
            preset=preset,
        ),
    ]
    for mode in ("active_word", "karaoke_fill"):
        rows = _ass_times_cs(render_ass(chunks, mode))  # type: ignore[arg-type]
        assert rows
        for (_prev_start, prev_end), (start, end) in zip(
            rows, rows[1:], strict=False
        ):
            assert start >= prev_end
            assert end >= start + 1


def test_short_job_reuses_propagated_aligned_words(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_captions.pipeline import generate_captions_project

    work = tmp_path / "short"
    work.mkdir(parents=True)
    video = work / "source.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=4",
            "-t",
            "4",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(video),
        ],
        timeout=120.0,
        stage="short_reuse_video",
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=30,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=2.0,
        profile=KdenliveProfile(
            width=1080, height=1920, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=120,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    word_specs = [
        ("fala", 0.0, 0.5, 1.0, 1.5),
        ("simulada", 0.5, 1.0, 1.5, 2.0),
        ("teste", 1.0, 2.0, 2.0, 3.0),
    ]
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=2.0,
                source_start_sec=1.0,
                source_end_sec=3.0,
                text="fala simulada teste",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=es,
                        edited_end_sec=ee,
                        source_start_sec=ss,
                        source_end_sec=se,
                    )
                    for word, es, ee, ss, se in word_specs
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    aligned_path = work / "aligned_words.json"
    aligned_path.write_text(
        json.dumps(
            {
                "version": "vf-cut-test",
                "entries": {
                    "c1": [
                        {
                            "text": "fala",
                            "start_sample": 48000,
                            "end_sample": 72000,
                        },
                        {
                            "text": "simulada",
                            "start_sample": 72000,
                            "end_sample": 96000,
                        },
                        {
                            "text": "teste",
                            "start_sample": 96000,
                            "end_sample": 144000,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    job = JobState(
        job_id="short_01",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        cut_aligned_words_path=str(aligned_path.resolve()),
        completed_stages=["cut", "shorts"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        caption_mode="full",
        align_words="auto",
    )
    assert result.reused_cut_alignments >= 1
    assert result.alignment_applied is True


def test_smart_hygiene_capitalizes_and_glues_punctuation() -> None:
    from vf_captions.chunker import build_caption_chunks

    transcript = _transcript(
        [
            ("e", 0.0, 0.4),
            ("numa", 0.4, 0.8),
            ("entrevista", 0.8, 1.4),
            (",", 1.4, 1.5),
            ("OpenAI", 1.5, 2.2),
            ("disse", 2.2, 2.8),
        ],
        sentence_start=0.0,
        sentence_end=2.8,
        duration=3.0,
    )
    chunks = build_caption_chunks(
        transcript,
        [{"start_sec": 0.0, "end_sec": 2.8}],
        preset="editorial_gold",
        smart_hygiene=True,
    )
    texts = [word.text for chunk in chunks for word in chunk.words]
    assert texts[0] == "E"
    assert "," not in texts
    assert "entrevista," in texts
    assert "OpenAI" in texts


def test_short_job_reuses_edited_format_aligned_words(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_captions.pipeline import generate_captions_project

    work = tmp_path / "short"
    work.mkdir(parents=True)
    video = _make_mp4(work / "source.mp4")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=30,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=2.0,
        profile=KdenliveProfile(
            width=1080, height=1920, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=120,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    word_specs = [
        ("fala", 0.0, 0.5, 1.0, 1.5),
        ("simulada", 0.5, 1.0, 1.5, 2.0),
        ("teste", 1.0, 2.0, 2.0, 3.0),
    ]
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=2.0,
                source_start_sec=1.0,
                source_end_sec=3.0,
                text="fala simulada teste",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=es,
                        edited_end_sec=ee,
                        source_start_sec=ss,
                        source_end_sec=se,
                    )
                    for word, es, ee, ss, se in word_specs
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    aligned_path = work / "aligned_words.json"
    aligned_path.write_text(
        json.dumps(
            {
                "version": "vf-cut-test",
                "entries": {
                    "c1": [
                        {
                            "text": "fala",
                            "edited_start_sec": 0.0,
                            "edited_end_sec": 0.5,
                        },
                        {
                            "text": "simulada",
                            "edited_start_sec": 0.5,
                            "edited_end_sec": 1.0,
                        },
                        {
                            "text": "teste",
                            "edited_start_sec": 1.0,
                            "edited_end_sec": 2.0,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    job = JobState(
        job_id="short_01",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        cut_aligned_words_path=str(aligned_path.resolve()),
        completed_stages=["cut", "shorts"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    result = generate_captions_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        caption_mode="full",
        align_words="auto",
    )
    assert result.reused_cut_alignments >= 1


def test_embedded_ctc_words_reused_without_model(
    tmp_path: Path,
) -> None:
    from vf_captions.aligner import align_transcript_ranges

    words = [
        EditedWord(
            word=text,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            timing_source="ctc",
        )
        for text, start, end in [
            ("fala", 0.0, 0.5),
            ("simulada", 0.5, 1.0),
        ]
    ]
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=0.0,
                source_end_sec=1.0,
                text="fala simulada",
                words=words,
            )
        ],
    )

    def exploding_loader(*_args, **_kwargs):
        raise AssertionError("CTC model must not load for embedded reuse")

    aligned, info = align_transcript_ranges(
        transcript,
        tmp_path / "missing.mp4",
        [(0.0, 1.0)],
        mode="auto",
        model_loader=exploding_loader,
    )
    assert info["applied"] is True
    assert info["reused_cut_alignments"] == 1
    assert info["device_used"] == "embedded_ctc"
    assert aligned.sentences[0].words[1].edited_start_sec == 0.5


def test_clamp_chunks_with_envelope_db() -> None:
    from vf_captions.aligner import clamp_chunks_to_edited_audio
    from vf_captions.models import CaptionChunk, CaptionWordTiming
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="final",
                start_sec=1.0,
                end_sec=4.5,
                line_index=0,
            )
        ],
        start_sec=1.0,
        end_sec=4.5,
        preset=preset,
    )
    envelope_db = [-20.0] * 120 + [-60.0] * 380
    clamped, count = clamp_chunks_to_edited_audio(
        [chunk],
        np.zeros(0),
        16000,
        envelope_db=envelope_db,
    )
    assert count == 1
    assert clamped[0].words[-1].end_sec <= 1.40
    assert clamped[0].end_sec == clamped[0].words[-1].end_sec


def test_generate_inherits_job_channel_profile(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_captions.pipeline import generate_captions_project

    work = tmp_path / "job"
    work.mkdir(parents=True)
    video = _make_mp4(work / "source.mp4")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=2.0,
        profile=KdenliveProfile(
            width=1080, height=1920, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=120,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript = _transcript(
        [("fala", 0.0, 0.5), ("simulada", 0.5, 1.0)],
        sentence_start=0.0,
        sentence_end=1.0,
        duration=2.0,
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = _JobState(
        job_id="cap-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        channel_profile="bernardes_ai",
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        caption_mode="full",
        preset="auto",
        align_words="off",
    )
    assert result.preset_used == "editorial_gold_media_bottom"


def _ass_events(ass_text: str) -> list[tuple[int, int, str]]:
    events: list[tuple[int, int, str]] = []

    def _cs(stamp: str) -> int:
        parts = stamp.split(":")
        return (
            int(parts[0]) * 360000
            + int(parts[1]) * 6000
            + int(float(parts[2]) * 100)
        )

    for line in ass_text.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        fields = line.split(",", 9)
        events.append((_cs(fields[1]), _cs(fields[2]), fields[9]))
    return events


def _chunk_words(
    preset,
    specs: list[tuple[str, float, float]],
    *,
    start: float,
    end: float,
):
    from vf_captions.models import CaptionChunk, CaptionWordTiming

    return CaptionChunk(
        words=[
            CaptionWordTiming(
                text=text, start_sec=s, end_sec=e, line_index=0
            )
            for text, s, e in specs
        ],
        start_sec=start,
        end_sec=end,
        preset=preset,
    )


def test_ass_intra_chunk_contiguity_and_fad_rules() -> None:
    from vf_captions.ass_writer import render_ass
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    chunk = _chunk_words(
        preset,
        [
            ("a", 0.0, 0.40),
            ("b", 0.48, 0.90),
            ("c", 0.98, 1.40),
            ("d", 1.48, 1.90),
        ],
        start=0.0,
        end=2.02,
    )
    events = _ass_events(render_ass([chunk]))
    assert len(events) == 4
    for index in range(len(events) - 1):
        assert events[index][1] == events[index + 1][0]
    fad_indexes = [
        i for i, event in enumerate(events) if "\\fad" in event[2]
    ]
    assert fad_indexes == [0]


def test_ass_bridge_and_silence_gap() -> None:
    from vf_captions.ass_writer import render_ass
    from vf_captions.presets import resolve_preset

    preset = resolve_preset("editorial_gold", 1920, 1080)
    first = _chunk_words(
        preset, [("a", 0.0, 0.9), ("b", 0.98, 1.9)],
        start=0.0, end=2.02,
    )
    second = _chunk_words(
        preset, [("c", 2.15, 2.6), ("d", 2.68, 3.1)],
        start=2.15, end=3.22,
    )
    third = _chunk_words(
        preset, [("e", 5.5, 6.0)], start=5.5, end=6.12
    )
    events = _ass_events(render_ass([first, second, third]))
    assert len(events) == 5
    # Bridged: chunk1 last end == chunk2 first start (gap 0.25 s).
    assert events[1][1] == events[2][0]
    # Silence > 0.40 s preserved before third chunk.
    assert events[4][0] - events[3][1] > 40
    boundary_fad = [
        i
        for i, event in enumerate(events)
        if "\\fad" in event[2] and i in (1, 2, 3)
    ]
    assert boundary_fad == []


def test_chunker_applies_range_caption_size_and_position() -> None:
    words = [
        (f"palavra{index}", index * 0.5, index * 0.5 + 0.4)
        for index in range(12)
    ]
    transcript = _transcript(
        words, sentence_start=0.0, sentence_end=6.0, duration=30.0
    )
    chunks = build_caption_chunks(
        transcript,
        [
            {
                "start_sec": 0.0,
                "end_sec": 10.0,
                "caption_size": "grande",
                "caption_position": "center",
            }
        ],
        preset="editorial_gold",
    )
    assert chunks
    for chunk in chunks:
        assert chunk.caption_size == "grande"
        assert chunk.caption_position == "center"
        assert chunk.preset.name.endswith("_grande_center")
        assert chunk.preset.alignment == 5
        assert chunk.preset.max_words_per_line == 3
        lines: dict[int, int] = {}
        for word in chunk.words:
            lines[word.line_index] = lines.get(word.line_index, 0) + 1
        assert all(count <= 3 for count in lines.values())
````

## File: vf-captions/tests/test_captions_v11_e2e_melt.py
````python
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.melt import find_melt, render_kdenlive_mp4

from vf_captions.pipeline import generate_captions_project

WIDTH = 640
HEIGHT = 360
FPS = 30


def _make_video(path: Path, *, seconds: float) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(path),
        ],
        timeout=120.0,
        stage="captions_v11_test_video",
    )
    return path


def _sentence(
    sentence_id: int,
    start: float,
    words: list[str],
    *,
    duration: float = 3.0,
) -> EditedSentence:
    share = duration / len(words)
    edited_words = [
        EditedWord(
            word=text,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, text in enumerate(words)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=edited_words[0].edited_start_sec,
        edited_end_sec=edited_words[-1].edited_end_sec,
        source_start_sec=edited_words[0].source_start_sec,
        source_end_sec=edited_words[-1].source_end_sec,
        text=" ".join(words),
        words=edited_words,
    )


def _transcript(
    video: Path,
    sentences: list[EditedSentence],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def _job(
    tmp_path: Path,
    video: Path,
    transcript: EditedTranscript,
) -> Path:
    frames = int(round(transcript.edited_duration_sec * FPS))
    profile = KdenliveProfile(
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=frames,
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=frames,
            av_group_key="cut-1",
        )
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=transcript.edited_duration_sec,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="captions-v11",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path),
        edited_transcript_path=str(transcript_path),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _extract_rgb(
    path: Path,
    seconds: float,
    *,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(path),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
    return data.reshape(HEIGHT, WIDTH, 3)


def _changed_ratio(
    first: np.ndarray,
    second: np.ndarray,
    *,
    threshold: int = 10,
) -> float:
    diff = np.abs(
        first.astype(np.int16) - second.astype(np.int16)
    ).max(axis=2)
    return float((diff > threshold).mean())


def _dialogue_rows(ass_text: str) -> list[list[str]]:
    return [
        line.split(",", 9)
        for line in ass_text.splitlines()
        if line.startswith("Dialogue:")
    ]


def _ass_seconds(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _render(project: Path, output: Path) -> Path:
    render_kdenlive_mp4(
        project,
        output,
        mode="preview",
        use_nvenc=False,
    )
    return output


@pytest.mark.integration
def test_last_word_stays_visible_past_whisper_end(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "last_word.mp4", seconds=3.0)
    sentence = _sentence(
        0,
        0.0,
        ["primeira", "ultima"],
    )
    sentence = sentence.model_copy(
        update={
            "edited_end_sec": 2.4,
            "source_end_sec": 2.4,
        }
    )
    sentence.words[-1] = sentence.words[-1].model_copy(
        update={
            "edited_end_sec": 1.75,
            "source_end_sec": 1.75,
        }
    )
    transcript = _transcript(
        video,
        [sentence],
        duration=3.0,
    )
    job_path = _job(tmp_path, video, transcript)
    output = tmp_path / "out"
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
    )
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    rows = _dialogue_rows(ass_text)
    assert rows
    last_end = _ass_seconds(rows[-1][2])
    assert 2.2 <= last_end <= 2.62
    assert not list(output.rglob("*.mp4"))

    if find_melt() is None:
        return
    baseline = compile_envelope_kdenlive(
        job_path,
        tmp_path / "baseline.kdenlive",
    )
    baseline_mp4 = _render(baseline, tmp_path / "baseline.mp4")
    captions_mp4 = _render(
        Path(result.kdenlive_path),
        tmp_path / "captions.mp4",
    )
    baseline_end = _extract_rgb(
        baseline_mp4,
        2.3,
        tmp_path=tmp_path,
    )
    captions_end = _extract_rgb(
        captions_mp4,
        2.3,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(baseline_end, captions_end) > 0.001


@pytest.mark.integration
def test_first_30s_and_smart_change_only_selected_moments(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "modes.mp4", seconds=40.0)
    starts = (0.0, 8.0, 16.0, 24.0, 32.0)
    sentences = [
        _sentence(
            index,
            start,
            [
                "linha",
                "modo",
                "teste",
                str(index),
            ],
        )
        for index, start in enumerate(starts)
    ]
    transcript = _transcript(video, sentences, duration=40.0)
    job_path = _job(tmp_path, video, transcript)

    first = generate_captions_project(
        output_dir=tmp_path / "first out",
        job_state_path=job_path,
        caption_mode="first_30s",
    )
    assert first.caption_mode == "first_30s"
    assert not list((tmp_path / "first out").rglob("*.mp4"))

    smart = generate_captions_project(
        output_dir=tmp_path / "smart out",
        job_state_path=job_path,
        caption_mode="smart",
        preset="editorial_gold",
        smart_hook_preset="opus_punch",
    )
    assert smart.caption_mode == "smart"
    assert any(
        moment.is_hook for moment in smart.selected_moments
    )
    assert any(
        not moment.is_hook for moment in smart.selected_moments
    )
    assert {
        moment.preset for moment in smart.selected_moments
    } == {"opus_punch", "editorial_gold"}
    smart_ass = Path(smart.ass_path).read_text(encoding="utf-8")
    assert "Style: opus_punch_media_bottom," in smart_ass
    assert "Style: editorial_gold_media_bottom," in smart_ass
    assert not list((tmp_path / "smart out").rglob("*.mp4"))

    if find_melt() is None:
        return
    baseline = compile_envelope_kdenlive(
        job_path,
        tmp_path / "baseline.kdenlive",
    )
    baseline_mp4 = _render(baseline, tmp_path / "baseline.mp4")
    first_mp4 = _render(
        Path(first.kdenlive_path),
        tmp_path / "first.mp4",
    )
    smart_mp4 = _render(
        Path(smart.kdenlive_path),
        tmp_path / "smart.mp4",
    )

    def changed(rendered: Path, seconds: float) -> float:
        return _changed_ratio(
            _extract_rgb(
                baseline_mp4,
                seconds,
                tmp_path=tmp_path,
            ),
            _extract_rgb(
                rendered,
                seconds,
                tmp_path=tmp_path,
            ),
        )

    # 17.5 is a chunk boundary: \\fad(50,30) makes the exact first
    # frame transparent, so sample inside the event instead.
    assert changed(first_mp4, 17.9) > 0.002
    assert changed(first_mp4, 33.0) < 0.0005
    assert changed(smart_mp4, 1.5) > 0.002
    assert changed(smart_mp4, 9.5) > 0.002
    assert changed(smart_mp4, 20.0) < 0.0005
    assert changed(smart_mp4, 33.0) > 0.002
````

## File: vf-captions/AGENTS.md
````markdown
# vf-captions v1.19.0 — Legendas karaoke Kdenlive-first

Você opera o `vf-captions` via MCP. O padrão é **modo `2b`**: trabalhe sobre
`job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso; modo de legenda
(`full`, `first_30s`, `smart` ou `ranges`); orientação 16:9/9:16; preset ou
`auto`; `active_word` (padrão) ou `karaoke_fill`.

## Fluxo obrigatório

1. `captions_health`: confira FFmpeg/ffprobe, `melt_ok`, fontes e ASR.
2. `captions_presets`: 5 estilos elegantes (`editorial_gold`, `opus_punch`,
   `cyber_neon`, `cinema_pill`, `mono_terminal`). `auto` = `editorial_gold`
   16:9 e `opus_punch` 9:16; legados `yt_*`/`short_*` via
   `include_legacy=True`.
3. `captions_suggest_smart` (somente leitura): peça momentos-chave antes de
   gerar; retorna `moments`, `suggested_ranges`, `hook_count` e cobertura.
4. `captions_generate`:
   - modo `2b`: `job_state_path`; avulso: `video_path` (+ `transcript_path`);
   - `caption_mode="full"|"first_30s"|"smart"|"ranges"` (vazio infere);
   - `smart_*` ajusta gancho/corpo (`smart_max_moments=0` auto-escala);
     `ranges` seletivos com `range_presets` por trecho;
   - `style_rotation` alterna os 5 estilos nos momentos do corpo
     (gancho preserva o preset); animação pop/quique via preset;
   - `theme`/`theme_path` (BrandTheme) recolorem a palavra ativa e
     priorizam a fonte do tema; `channel_profile` (`bernardes_ai`/
     `canal_principal`) preenche tema/preset quando vazios; vazio = padrão;
   - anticolisão reversa: gráficos `screen_zone="bottom"` no manifesto
     de motion sobem as legendas sobrepostas para `\an8` (`collision_shifts`);
   - zero piscar: eventos contíguos em centissegundos (bridge ≤0,40 s
     sem `\fad` nas emendas; densidade `smart_captions_per_min` do perfil);
   - `text_corrections`/`glossary` do job saneiam o `EditedTranscript` via `sanitize_transcript_text` antes dos chunks/ASS (longos e Shorts); `aligned_words.json` do `vf-cut` é reusado antes do CTC (`reused_cut_alignments`, `reuse_reason`); Shorts (`short_XX`) atualizam in-place; smart auto (`smart_max_moments=0`) mira cobertura 12–22% (alvo 0,16), preenchendo `free_pool` fora de V2/V3 com gap relaxado até 6 s sem invadir `avoid_windows`.
   - `tail_linger_sec`/`min_last_word_sec`/`timing_offset_ms` controlam sync;
   - `selection_diff` explica remoções `collision_v2`/`collision_v3` do
     `smart`; reuso CTC é em sentenças (`reused_cut_words_count` em palavras);
   - `caption_size` (`pequena`/`media`/`grande`) e `caption_position`
     (`bottom`/`lower_third`/`center`): padrão `media`+`bottom` 16:9 e
     `grande`+`lower_third` 9:16; `size_rotation`/`replay` via `replay_spec`.
   - `align_words="off"|"auto"|"ctc"` (CTC exige `vf-captions[align]`);
   - `preset`, `max_words_per_line`, `max_lines` e `uppercase` opcionais.
5. Confira `kdenlive_path`, `ass_path`, `srt_path`, `caption_mode`,
   `selected_moments`, `alignment_applied`, `chunk_count` e `dialogue_count`.
6. Só gere MP4 se o usuário pedir: `captions_render` (`preview`/`final`).

## Regras

- **Nunca** chame `captions_render` no fluxo normal; `2b` não cria `.mp4`.
- `full` cobre toda a fala; `first_30s` corta após 30 s (+ grace de frase);
  `smart` prioriza ganchos dos primeiros 30 s e respeita gap/cobertura.
- Preserve `opencode.json` local; nunca altere o config global.
- `captions_generate` atualiza `job_state.json` adicionando `captions` sem
  remover `cut`/`broll`/outros manifestos.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths, preset, modo, ranges, chunks e diálogos.
````

## File: vf-captions/instalar_vf_captions.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-captions v1.19.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-captions/preparar_pasta_vf_captions.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-captions v1.19.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-captions/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-captions"
version = "1.19.0"
description = "Kdenlive-native selective karaoke captions for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
asr = ["vf-core[asr]"]
align = [
    "torch>=2.5",
    "transformers>=4.48",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-captions = "vf_captions.cli:main"
vf-captions-mcp = "vf_captions.mcp_server:main"

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cu128" }
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_captions"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_captions/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_captions"]
````

## File: vf-captions/README.md
````markdown
# vf-captions v1.19.0

Legendas karaoke seletivas, nativas do Kdenlive 26.08.2, para projetos
Kdenlive-first (`2b`, sem MP4 intermediário) ou vídeos avulsos (`2C`).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core[asr]`, `vf-cut[align]` e
`vf-captions[asr]`, valida os três e cria `TesteRapido/` com todos os MCPs.
Os bats deste pacote são wrappers de compatibilidade.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

O instalador unificado roda `uv sync`, valida FFmpeg/ffprobe, executa os
health checks e registra todos os MCPs. O alinhamento CTC é opcional:
`uv sync --extra align`.

## CLI

```bash
vf-captions health
vf-captions presets --orientation 9:16
vf-captions suggest-smart --job-state ./work/job_state.json
vf-captions generate --output-dir ./captions \
  --job-state ./work/job_state.json \
  --mode smart --smart-hook-preset opus_punch --align-words off
vf-captions generate --output-dir ./captions \
  --job-state ./work/job_state.json --range 1.0:3.0
vf-captions render ./captions/projeto.kdenlive ./captions/preview.mp4 --mode preview
```

`generate` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (5 tools)

- `captions_health` — FFmpeg, melt, NVENC, fontes, ASR e versões.
- `captions_presets` — 5 estilos elegantes 16:9/9:16 (legados opcionais).
- `captions_suggest_smart` — momentos-chave somente leitura.
- `captions_generate` — gera `.ass`/`.srt`, manifesto e `.kdenlive`.
- `captions_render` — render opt-in via `melt`.

## Estilos

- `editorial_gold`, `opus_punch`, `cyber_neon`, `cinema_pill`,
  `mono_terminal`: cada um resolve automaticamente 16:9 ou 9:16.
- `auto`: horizontal → `editorial_gold`; vertical → `opus_punch`.
- Legados `yt_*`/`short_*` continuam aceitos por `preset` e aparecem em
  `captions_presets` com `include_legacy=True`.

## Modos

- `full`: legenda toda a fala.
- `first_30s`: cobre os primeiros 30 s (+ grace de frase).
- `smart`: ganchos dos primeiros 30 s + melhores momentos do corpo,
  respeitando `min_gap_sec` e `max_coverage_ratio`; momentos sem
  pontuação final só entram sem candidato completo por perto, e o
  retorno traz `selection_diff` (remoções `collision_v2`/`collision_v3`)
  + `reused_cut_alignments_unit="sentences"`/`reused_cut_words_count`.
  No modo auto (`smart_max_moments=0`), a meta é `target_coverage=0.16`
  (faixa 12–22%): após colisões com B-roll/Motion (V2/V3), o seletor
  repõe `free_pool` fora das `avoid_windows` relaxando o gap até 6,0 s
  para atingir cobertura >= 0,12 sem nunca invadir as janelas evitadas
  quando `allow_over_broll=False` (limitado a <= 0,22).
- `text_corrections` e `glossary` do `job_state.json` são aplicados com
  `sanitize_transcript_text` no `EditedTranscript` carregado antes dos
  chunks/ASS, tanto em vídeos longos quanto em Shorts.
- Tamanho/posição: `caption_size` (`pequena` 1.0x, `media` 1.3x,
  `grande` 1.6x, com quebra proporcional), `caption_position`
  (`bottom`, `lower_third`, `center`), `size_rotation` por momento e
  herança do `channel_profile`; padrão definitivo: vídeos longos 16:9 usam
  `media` + `bottom` e Shorts 9:16 usam `grande` + `lower_third`
  (overrides explícitos sempre vencem); `vf-captions replay <job_state>`
  recalcula a partir do `replay_spec` gravado no manifesto.
- `ranges`: apenas as faixas informadas (retrocompatível).

## Sincronia

- `tail_linger_sec`: mantém a última palavra visível sem invadir o próximo chunk.
- `min_last_word_sec`: piso de duração da última palavra.
- `timing_offset_ms`: deslocamento global com clamp em `0.0`.
- `align_words`: `off`, `auto` (silencioso sem dependências) ou `ctc`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````
