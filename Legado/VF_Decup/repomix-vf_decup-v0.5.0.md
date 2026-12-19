This file is a merged representation of a subset of the codebase, containing specifically included files, combined into a single document by Repomix.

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
- Only files matching these patterns are included: src/**/*.py, tests/**/*.py, vendor/vf-core/pyproject.toml, vendor/vf-core/src/**/*.py, AGENTS.md, README.md, pyproject.toml, *.bat, .opencode/commands/testarVFDecup.md
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded
- Files are sorted by Git change count (files with more changes are at the bottom)

# User Provided Header
# vf_decup — repomix vf_decup v0.5.0 (pacote completo: src + tests + docs + vendor/vf-core)

# Directory Structure
````
.opencode/
  commands/
    testarVFDecup.md
src/
  vf_decup/
    __init__.py
    acoustic.py
    aligner.py
    asr.py
    cli.py
    graph.py
    mcp_server.py
    media.py
    models.py
    nle.py
    phonetics.py
    planner.py
    reports.py
    setup_local.py
    verify.py
tests/
  conftest.py
  test_asr_aligner.py
  test_e2e_mcp_cli.py
  test_graph_planner.py
  test_media_acoustic.py
  test_models.py
  test_real_media_golden.py
  test_verify_nle.py
AGENTS.md
instalar_vf_decup.bat
preparar_pasta_vf_decup.bat
pyproject.toml
README.md
vf_decup.bat
````

# Files

## File: src/vf_decup/__init__.py
````python
"""vf_decup: standalone AI rough-cut engine."""

__version__ = "0.5.0"
````

## File: src/vf_decup/acoustic.py
````python
"""Vectorized acoustic primitives for vf_decup v6.0."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .models import SAMPLE_RATE, WordNode

BIN_SECONDS = 0.01
BIN_SAMPLES_16K = 160
BIN_SAMPLES_48K = 480
BIN_SAMPLES = BIN_SAMPLES_48K
ANALYSIS_RATE = 16000
DB_FLOOR = -80.0
RMS_ACTIVE_MARGIN_DB = 4.5
HF_ACTIVE_MARGIN_DB = 9.0


@dataclass(frozen=True, slots=True)
class ValleyMidpoint:
    split_sec: float
    valley_db: float
    contrast_db: float
    duration_ms: float
    safe_to_cut: bool


def _finite_1d(values: np.ndarray, name: str) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{name} must be a 1-D array")
    return array[np.isfinite(array)]


def compute_rms_and_hf_10ms(
    audio_16k: np.ndarray,
    *,
    low_hz: float = 2500.0,
    high_hz: float = 7500.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute broadband and fricative-band 10 ms envelopes in one pass."""
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    if audio.size < BIN_SAMPLES_16K:
        empty = np.empty(0, dtype=np.float64)
        return empty, empty.copy()

    usable = (audio.size // BIN_SAMPLES_16K) * BIN_SAMPLES_16K
    frames = audio[:usable].reshape(-1, BIN_SAMPLES_16K)
    window = np.hanning(BIN_SAMPLES_16K)
    bin_hz = ANALYSIS_RATE / BIN_SAMPLES_16K
    low_bin = max(0, int(np.ceil(low_hz / bin_hz)))
    high_bin = min(
        BIN_SAMPLES_16K // 2,
        int(np.floor(high_hz / bin_hz)),
    )
    denominator = BIN_SAMPLES_16K * float(np.sum(window * window))

    broadband_chunks: list[np.ndarray] = []
    hf_chunks: list[np.ndarray] = []
    for offset in range(0, frames.shape[0], 20_000):
        chunk = frames[offset : offset + 20_000]
        mean_square = np.mean(chunk * chunk, axis=1)
        broadband_db = 10.0 * np.log10(np.maximum(mean_square, 1e-16))
        broadband_chunks.append(np.maximum(broadband_db, DB_FLOOR))

        if high_bin < low_bin:
            hf_chunks.append(np.full(chunk.shape[0], DB_FLOOR, dtype=np.float64))
            continue
        spectrum = np.fft.rfft(chunk * window, axis=1)
        band = spectrum[:, low_bin : high_bin + 1]
        band_power = 2.0 * np.sum(np.abs(band) ** 2, axis=1)
        band_mean_square = band_power / denominator
        hf_db = 10.0 * np.log10(np.maximum(band_mean_square, 1e-16))
        hf_chunks.append(np.maximum(hf_db, DB_FLOOR))

    return np.concatenate(broadband_chunks), np.concatenate(hf_chunks)


def compute_hf_rms_db_10ms(
    audio_16k: np.ndarray,
    *,
    low_hz: float = 2500.0,
    high_hz: float = 7500.0,
) -> np.ndarray:
    """Compatibility wrapper returning only the fricative-band envelope."""
    _rms_db, hf_db = compute_rms_and_hf_10ms(
        audio_16k,
        low_hz=low_hz,
        high_hz=high_hz,
    )
    return hf_db


def estimate_noise_floor_db(rms_db_10ms: np.ndarray) -> float:
    """Return a calibrated noise floor in ``[-65.0, -45.0]`` dBFS."""
    finite = _finite_1d(rms_db_10ms, "rms_db_10ms")
    valid = finite[finite > -75.0]
    if valid.size == 0:
        return -65.0
    percentile = float(np.percentile(valid, 8))
    return float(max(-65.0, min(percentile, -45.0)))


def estimate_hf_noise_floor_db(hf_rms_db_10ms: np.ndarray) -> float:
    """Estimate the fricative-band room floor in ``[-75.0, -52.0]`` dBFS."""
    finite = _finite_1d(hf_rms_db_10ms, "hf_rms_db_10ms")
    valid = finite[finite > -75.0]
    if valid.size == 0:
        return -75.0
    percentile = float(np.percentile(valid, 10))
    return float(max(-75.0, min(percentile, -52.0)))


def _fallback_valley(start_sec: float, end_sec: float) -> ValleyMidpoint:
    return ValleyMidpoint(
        split_sec=(start_sec + end_sec) / 2.0,
        valley_db=-60.0,
        contrast_db=0.0,
        duration_ms=0.0,
        safe_to_cut=False,
    )


def find_valley_midpoint(
    rms_db_10ms: np.ndarray,
    start_sec: float,
    end_sec: float,
    *,
    min_margin_sec: float = 0.04,
) -> ValleyMidpoint:
    """Find the center of the longest low plateau inside a search window."""
    del min_margin_sec
    values = np.asarray(rms_db_10ms, dtype=np.float64)
    if values.ndim != 1 or values.size == 0 or end_sec <= start_sec:
        return _fallback_valley(start_sec, end_sec)

    start_index = max(0, int(round(start_sec / BIN_SECONDS)))
    end_index = min(values.size, int(round(end_sec / BIN_SECONDS)))
    if end_index <= start_index:
        return _fallback_valley(start_sec, end_sec)

    window = values[start_index:end_index]
    finite = window[np.isfinite(window)]
    if finite.size == 0:
        return _fallback_valley(start_sec, end_sec)
    window = np.where(np.isfinite(window), window, float(np.min(finite)))

    min_db = float(np.min(window))
    low = window <= min_db + 2.0
    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for index, is_low in enumerate(low):
        if is_low and run_start is None:
            run_start = index
        elif not is_low and run_start is not None:
            runs.append((run_start, index - 1))
            run_start = None
    if run_start is not None:
        runs.append((run_start, len(low) - 1))
    if not runs:
        return _fallback_valley(start_sec, end_sec)

    min_positions = set(np.where(window == min_db)[0].tolist())
    candidates = [
        run
        for run in runs
        if any(position in min_positions for position in range(run[0], run[1] + 1))
    ]
    if not candidates:
        candidates = runs
    chosen_start, chosen_end = max(
        candidates,
        key=lambda run: (run[1] - run[0], -run[0]),
    )

    split_index = start_index + (chosen_start + chosen_end) // 2
    split_sec = split_index * BIN_SECONDS
    duration_ms = (chosen_end - chosen_start + 1) * BIN_SECONDS * 1000.0

    left = window[:chosen_start]
    right = window[chosen_end + 1 :]
    peaks: list[float] = []
    if left.size:
        peaks.append(float(np.max(left)))
    if right.size:
        peaks.append(float(np.max(right)))
    contrast_db = max(
        0.0,
        (min(peaks) if peaks else float(np.max(window))) - min_db,
    )
    safe_to_cut = contrast_db >= 6.0 and duration_ms >= 50.0
    return ValleyMidpoint(
        split_sec=split_sec,
        valley_db=min_db,
        contrast_db=contrast_db,
        duration_ms=duration_ms,
        safe_to_cut=safe_to_cut,
    )


FRICATIVE_ENDINGS = ("s", "z", "x", "f", "v", "r", "ch", "sh", "th")
VAD_LEFT_MIN_PROB = 0.35
VAD_RIGHT_MIN_PROB = 0.25


def _envelope_active_db(rms_db: np.ndarray, bin_index: int, threshold: float) -> bool:
    if bin_index < 0 or bin_index >= rms_db.size:
        return False
    value = float(rms_db[bin_index])
    return bool(np.isfinite(value) and value > threshold)


def _vad_at_least(vad: np.ndarray | None, bin_index: int, minimum: float) -> bool:
    if vad is None or bin_index < 0 or bin_index >= vad.size:
        return False
    value = float(vad[bin_index])
    return bool(np.isfinite(value) and value >= minimum)


def _ends_with_fricative(word: WordNode) -> bool:
    normalized = (word.norm_text or word.text).strip().lower()
    normalized = normalized.strip(".,!?;:\"'()[]{}")
    return normalized.endswith(FRICATIVE_ENDINGS)


def expand_word_acoustic_bounds(
    words: Sequence[WordNode],
    rms_db_10ms: np.ndarray,
    hf_rms_db_10ms: np.ndarray,
    *,
    vad_probs_10ms: np.ndarray | None = None,
    noise_floor_db: float,
    hf_noise_floor_db: float,
    media_samples: int,
    max_expand_left_ms: int = 80,
    max_expand_right_ms: int = 160,
) -> list[WordNode]:
    """Expand word bounds with an anti-breath left edge and fricative right edge.

    The left edge only follows active broadband RMS and, when VAD probabilities
    are provided, requires speech probability >= 0.35. Fricative-band energy is
    never used to expand the left edge. The right edge follows broadband RMS or
    active fricative-band energy when the normalized word ends in a fricative /
    sibilant (or VAD confirms speech), preserving weak trailing ``/s/`` sounds
    while avoiding breath/noise tails in non-fricative words. Only the
    ``acoustic_*`` bounds are updated; ``phonetic_*`` anchors stay immutable.
    """
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    hf_rms = np.asarray(hf_rms_db_10ms, dtype=np.float64)
    if rms.ndim != 1:
        raise ValueError("rms_db_10ms must be a 1-D array")
    if hf_rms.ndim != 1:
        raise ValueError("hf_rms_db_10ms must be a 1-D array")
    vad: np.ndarray | None = None
    if vad_probs_10ms is not None:
        vad = np.asarray(vad_probs_10ms, dtype=np.float64)
        if vad.ndim != 1:
            raise ValueError("vad_probs_10ms must be a 1-D array")

    rms_threshold = float(noise_floor_db) + RMS_ACTIVE_MARGIN_DB
    hf_threshold = float(hf_noise_floor_db) + HF_ACTIVE_MARGIN_DB

    left_limit_bins = max(0, int(max_expand_left_ms) // 10)
    right_limit_bins = max(0, int(max_expand_right_ms) // 10)
    max_left_samples = max(0, int(max_expand_left_ms)) * SAMPLE_RATE // 1000
    max_right_samples = max(0, int(max_expand_right_ms)) * SAMPLE_RATE // 1000
    total = len(words)
    expanded: list[WordNode] = []

    for index, word in enumerate(words):
        start = int(word.phonetic_start_sample)
        end = int(word.phonetic_end_sample)
        fricative_ending = _ends_with_fricative(word)

        left_floor = max(0, start - max_left_samples)
        if index > 0:
            prev_end = int(words[index - 1].phonetic_end_sample)
            neighbor_floor = start if prev_end >= start else (prev_end + start) // 2
            left_floor = max(left_floor, neighbor_floor)

        right_ceiling = min(max(0, int(media_samples)), end + max_right_samples)
        if index + 1 < total:
            next_start = int(words[index + 1].phonetic_start_sample)
            neighbor_ceiling = end if next_start <= end else (end + next_start) // 2
            right_ceiling = min(right_ceiling, neighbor_ceiling)

        cursor = start
        used = 0
        while used < left_limit_bins and cursor > left_floor:
            bin_index = (cursor - 1) // BIN_SAMPLES_48K
            if not _envelope_active_db(rms, bin_index, rms_threshold):
                break
            if vad is not None and not _vad_at_least(vad, bin_index, VAD_LEFT_MIN_PROB):
                break
            candidate = max(bin_index * BIN_SAMPLES_48K, left_floor)
            if candidate >= cursor:
                break
            cursor = candidate
            used += 1
        new_start = cursor

        cursor = end
        used = 0
        while used < right_limit_bins and cursor < right_ceiling:
            bin_index = cursor // BIN_SAMPLES_48K
            right_active = _envelope_active_db(rms, bin_index, rms_threshold) or (
                _envelope_active_db(hf_rms, bin_index, hf_threshold)
                and (
                    fricative_ending
                    or _vad_at_least(vad, bin_index, VAD_RIGHT_MIN_PROB)
                )
            )
            if not right_active:
                break
            candidate = min((bin_index + 1) * BIN_SAMPLES_48K, right_ceiling)
            if candidate <= cursor:
                break
            cursor = candidate
            used += 1
        new_end = cursor

        if (
            new_start == int(word.acoustic_start_sample)
            and new_end == int(word.acoustic_end_sample)
        ):
            expanded.append(word)
        else:
            expanded.append(
                word.model_copy(
                    update={
                        "acoustic_start_sample": new_start,
                        "acoustic_end_sample": new_end,
                    }
                )
            )
    return expanded


def snap_coarticulation_cut(
    target_sample: int,
    rms_db_10ms: np.ndarray,
    *,
    window_ms: int = 25,
    min_sample: int,
    max_sample: int,
) -> int:
    """Snap a very tight cut to the lowest-energy bin within ±window_ms."""
    if window_ms < 0:
        raise ValueError("window_ms must be >= 0")
    if min_sample < 0 or max_sample < min_sample:
        raise ValueError("invalid sample bounds")
    values = np.asarray(rms_db_10ms, dtype=np.float64)
    if values.ndim != 1:
        raise ValueError("rms_db_10ms must be a 1-D array")

    clamped_target = max(min_sample, min(int(target_sample), max_sample))
    if values.size == 0 or max_sample <= min_sample:
        return clamped_target

    low_bin = min_sample // BIN_SAMPLES_48K
    high_bin = min((max_sample - 1) // BIN_SAMPLES_48K, values.size - 1)
    if high_bin < low_bin:
        return clamped_target

    target_bin = max(low_bin, min(high_bin, clamped_target // BIN_SAMPLES_48K))
    radius = int(window_ms) // 10
    first_bin = max(low_bin, target_bin - radius)
    last_bin = min(high_bin, target_bin + radius)
    candidates: list[tuple[float, int, int]] = []
    for bin_index in range(first_bin, last_bin + 1):
        value = float(values[bin_index])
        if not np.isfinite(value):
            continue
        candidates.append((value, abs(bin_index - target_bin), bin_index))
    if not candidates:
        return clamped_target

    _value, _distance, best_bin = min(candidates)
    center = best_bin * BIN_SAMPLES_48K + BIN_SAMPLES_48K // 2
    return max(min_sample, min(center, max_sample))
````

## File: src/vf_decup/aligner.py
````python
"""Global MMS-300M phonetic alignment for vf_decup v6.0."""

from __future__ import annotations

import gc
import hashlib
import importlib.util
import inspect
import json
import os
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np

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
MMS_TOKEN_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyz'*"
)


@dataclass
class _Bundle:
    model: Any
    tokenizer: Any = None
    aligner: Any = None
    labels: Any = None


_BUNDLE_CACHE: dict[str, _Bundle] = {}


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


def unload_aligner_models() -> None:
    """Drop cached aligner bundles and release CUDA memory when available."""
    _BUNDLE_CACHE.clear()
    gc.collect()
    _empty_cuda_cache()


def _is_cuda_oom(error: str | None) -> bool:
    if not error:
        return False
    text = error.lower()
    return "out of memory" in text or (
        "cuda" in text and ("memory" in text or "oom" in text)
    )


def normalize_token_for_mms(text: str, language: str = "pt") -> str:
    """Compatibility helper: phonetics normalization without word spaces."""
    return normalize_word_for_mms(text, language).replace(" ", "")


def _fold_ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(
        character
        for character in folded
        if not unicodedata.combining(character)
    )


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
    frames = log_probs.shape[0]
    states = [blank_id]
    for token in tokens:
        states.extend([token, blank_id])
    state_count = len(states)
    score = np.full((frames, state_count), -np.inf, dtype=np.float64)
    back = np.full((frames, state_count), -1, dtype=np.int16)
    score[0, 0] = log_probs[0, blank_id]
    score[0, 1] = log_probs[0, tokens[0]]
    states_array = np.asarray(states, dtype=np.int64)
    skip_mask = np.zeros(state_count, dtype=bool)
    skip_mask[2:] = states_array[2:] != states_array[:-2]
    state_indices = np.arange(state_count, dtype=np.int64)

    for frame in range(1, frames):
        previous_scores = score[frame - 1]
        step1 = np.full(state_count, -np.inf, dtype=np.float64)
        step1[1:] = previous_scores[:-1]
        step2 = np.full(state_count, -np.inf, dtype=np.float64)
        step2[2:] = np.where(skip_mask[2:], previous_scores[:-2], -np.inf)
        candidates = np.stack((previous_scores, step1, step2), axis=0)
        best_index = np.argmax(candidates, axis=0)
        best = np.take_along_axis(candidates, best_index[None, :], axis=0)[0]
        valid = np.isfinite(best)
        score[frame] = np.where(
            valid,
            best + log_probs[frame, states_array],
            -np.inf,
        )
        back[frame] = np.where(valid, state_indices - best_index, -1).astype(
            np.int16
        )

    end_candidates = [state_count - 1]
    if state_count > 1:
        end_candidates.append(state_count - 2)
    end_state = max(end_candidates, key=lambda state: score[frames - 1, state])
    if not np.isfinite(score[frames - 1, end_state]):
        return None

    path = np.empty(frames, dtype=np.int64)
    path[-1] = end_state
    for frame in range(frames - 1, 0, -1):
        previous_state = int(back[frame, path[frame]])
        if previous_state < 0:
            return None
        path[frame - 1] = previous_state

    spans: list[tuple[int, int]] = []
    for token_index in range(len(tokens)):
        token_state = 2 * token_index + 1
        token_frames = np.flatnonzero(path == token_state)
        if token_frames.size == 0:
            return None
        spans.append((int(token_frames[0]), int(token_frames[-1]) + 1))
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


def _anchor_bounds(word: object, total_samples: int) -> tuple[int, int]:
    raw_start = _attribute(word, "start_sample", 0)
    raw_end = _attribute(word, "end_sample", raw_start)
    try:
        start = int(raw_start)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        start = 0
    try:
        end = int(raw_end)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        end = start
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
    probability: float | None = None
    if raw_probability is not None:
        try:
            probability = float(raw_probability)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            probability = None
        if probability is not None:
            if not np.isfinite(probability):
                probability = None
            else:
                probability = max(0.0, min(1.0, probability))
    clip_id = _attribute(word, "clip_id", 0)
    try:
        clip_id_int = max(0, int(clip_id))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        clip_id_int = 0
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
    payload = {
        "language": language,
        "audio_size": int(audio.size),
        "words": [
            [
                str(_attribute(word, "text", "") or ""),
                int(_attribute(word, "start_sample", 0) or 0),
                int(_attribute(word, "end_sample", 0) or 0),
                _attribute(word, "probability", None),
            ]
            for word in words
        ],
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
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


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
    aligned_by_index: dict[int, WordNode] = {}
    last_error: str | None = None
    active_device = target_device
    for indices, slice_start, slice_end in windows:
        window_aligned, error = _align_window(
            word_list,
            indices,
            norm_tokens,
            audio_16k=audio,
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
            active_device = "cpu"
            move_to_cpu = getattr(bundle.model, "to", None)
            if callable(move_to_cpu):
                bundle.model = move_to_cpu("cpu")
            window_aligned, error = _align_window(
                word_list,
                indices,
                norm_tokens,
                audio_16k=audio,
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
````

## File: src/vf_decup/asr.py
````python
"""Batched Whisper transcription with VAD macro-chunks for vf_decup v6.0."""

from __future__ import annotations

import gc
import inspect
import re
import threading
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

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
_PAD_BIN_SECONDS = 0.20
_PROMPT_PREFIXES = {
    "pt": "Assunto e termos deste vídeo:",
    "en": "Topic and terms in this video:",
    "it": "Argomento e termini di questo video:",
    "es": "Tema y términos de este video:",
}
_PROMPT_MAX_CHARS = 850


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
    queue: list[tuple[int, int, int]] = [(start_bin, end_bin, 0)]
    while queue:
        current_start, current_end, left_overlap_samples = queue.pop(0)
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
        vad_threshold=vad_threshold,
        non_speech_min_sec=non_speech_min_sec,
        non_speech_min_db=non_speech_min_db,
    )

    speech_runs = _find_low_runs(vad >= vad_threshold)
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


def _sanitize_probability(value: object) -> float | None:
    if value is None:
        return None
    try:
        probability = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not np.isfinite(probability):
        return None
    return max(0.0, min(1.0, probability))


def _clamp_prob(value: object, default: float = 0.0) -> float:
    try:
        result = float(value)  # type: ignore[arg-type]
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
    if words is None:
        return []
    return list(words)  # type: ignore[arg-type]


def _segment_word_count(segment: object, words: list[object]) -> int:
    if words:
        return len(words)
    text = str(_get_value(segment, "text", "") or "")
    return len(_WORD_RE.findall(text))


def _supported_transcribe_kwargs(
    method: object,
    candidates: dict[str, object],
) -> dict[str, object]:
    try:
        signature = inspect.signature(method)  # type: ignore[arg-type]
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
    try:
        return name in inspect.signature(method).parameters  # type: ignore[arg-type]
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
        compression = float(
            _get_value(segment, "compression_ratio", 0.0) or 0.0
        )
        if compression > MAX_COMPRESSION_RATIO:
            continue
        raw_words = _segment_words(segment)
        raw_start = _get_value(segment, "start", None)
        raw_end = _get_value(segment, "end", None)
        if (
            raw_start is None
            or raw_end is None
            or (
                raw_words
                and float(raw_end or 0.0) <= float(raw_start or 0.0)
            )
        ):
            word_starts = [
                float(_get_value(word, "start", 0.0) or 0.0)
                for word in raw_words
            ]
            word_ends = [
                float(
                    _get_value(word, "end", 0.0)
                    or _get_value(word, "start", 0.0)
                    or 0.0
                )
                for word in raw_words
            ]
            seg_start = min(word_starts) if word_starts else 0.0
            seg_end = max(word_ends) if word_ends else seg_start
        else:
            seg_start = float(raw_start or 0.0)
            seg_end = float(raw_end or seg_start)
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
            word_start = float(
                _get_value(raw_word, "start", seg_start) or seg_start
            )
            word_end = float(
                _get_value(raw_word, "end", word_start) or word_start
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
    transcriber = (
        BatchedInferencePipeline(model)  # type: ignore[misc]
        if use_pipeline
        else model
    )
    batch_size = (
        DEFAULT_CUDA_BATCH_SIZE if device == "cuda" else DEFAULT_CPU_BATCH_SIZE
    )
    chunk_results: list[tuple[MacroChunk, list[RawAsrWord]]] = []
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
        if chunk_language:
            detected_language = chunk_language
        if chunk_probability is not None:
            language_probability = chunk_probability
        chunk_results.append(
            (
                MacroChunk(
                    start_sample_16k=0,
                    end_sample_16k=int(audio_16k.size),
                ),
                words,
            )
        )
    else:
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
            chunk_words, chunk_language, chunk_probability = (
                _consume_transcription(
                    segments,
                    info,
                    chunk_offset_sec=chunk_offset_sec,
                    vad_probs_10ms=vad_probs_10ms,
                    total_samples=total_samples,
                )
            )
            if chunk_language:
                detected_language = chunk_language
            if chunk_probability is not None:
                language_probability = chunk_probability
            chunk_results.append((chunk, chunk_words))
    words = deduplicate_overlap_words(chunk_results)
    return words, detected_language, language_probability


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
) -> AsrTranscriptionResult:
    """Transcribe VAD macro-chunks with Whisper batched on GPU when possible."""
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a one-dimensional array")
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    duration_sec = audio.size / ASR_SAMPLE_RATE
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
    hotwords = build_hotwords(glossary, topic)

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
        words, detected_language, language_probability = attempt(
            "cpu",
            "int8",
        )

    return AsrTranscriptionResult(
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
    normalized = unicodedata.normalize("NFKD", text.lower())
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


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
                and (first_key in lowercase_seen or first_key in _STOPWORDS)
            ):
                break
            trimmed.pop(0)
        while len(trimmed) > 1:
            last_parts = _normalize_tokens(trimmed[-1].group())
            if not last_parts or last_parts[0] not in _TRAILING_CONNECTOR_FOLDED:
                break
            trimmed.pop()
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
                and any(character.isalpha() for character in surface_token)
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
                or token in {"entao", "agora", "depois", "quando", "porque", "mais"}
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
        if not has_digit and not is_acronym and (len(key) < 4 or count < 3):
            continue
        seen_keys.add(key)
        candidates.append(surface)
    return candidates[:max_candidates]


suggest_post_glossary_candidates = extract_post_transcript_glossary_candidates
````

## File: src/vf_decup/cli.py
````python
"""Thin command-line entrypoint for vf_decup."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

# Suppress third-party import-time warnings (FastMCP/authlib below)
# before they can reach stderr; main() re-applies the same setup.
configure_clean_cli()

from . import __version__  # noqa: E402
from .mcp_server import (  # noqa: E402
    ExportTarget,
    _analyze_impl,
    _apply_impl,
    _export_impl,
    _health_impl,
    _locate_phrase_impl,
    _plan_impl,
    _reuse_or_status_impl,
    _review_impl,
    _run_impl,
    _transcript_impl,
)


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _parse_json(value: str, label: str) -> Any:
    text = value
    if value.startswith("@"):
        path = Path(value[1:])
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError as exc:
            raise FileNotFoundError(
                f"file_not_found: {path}"
            ) from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} must be valid JSON: {exc}") from exc


def _parse_json_items(value: str, label: str) -> list[Any]:
    parsed = _parse_json(value, label)
    if isinstance(parsed, list):
        return parsed
    return [parsed]


def _parse_output_names(values: list[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    for value in values:
        target, separator, name = value.partition("=")
        if not separator or not target or not name:
            raise ValueError("--output-name must use TARGET=NAME")
        names[target] = name
    return names


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vf_decup")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    health = subparsers.add_parser("health")
    health.add_argument("--work-dir", default="")
    health.add_argument(
        "--probe-aligner",
        action=argparse.BooleanOptionalAction,
        default=True,
    )

    transcript = subparsers.add_parser("transcript")
    transcript.add_argument("work_dir")
    transcript.add_argument("--offset", type=int, default=0)
    transcript.add_argument("--limit", type=int, default=40)
    transcript.add_argument("--include-words", action="store_true")
    transcript.add_argument("--overlap", type=int, default=None)
    transcript.add_argument("--compact", action="store_true")

    analyze = subparsers.add_parser("analyze")
    analyze.add_argument("video_path")
    analyze.add_argument("work_dir")
    analyze.add_argument("--language", default="pt")
    analyze.add_argument("--model-size", default="large-v3")
    analyze.add_argument("--force", action="store_true")
    analyze.add_argument("--initial-prompt", default="")
    analyze.add_argument("--glossary", action="append", default=[])
    analyze.add_argument("--channel-profile", default="")
    analyze.add_argument("--topic", default="")
    analyze.add_argument(
        "--asr-backend",
        choices=["faster_whisper", "crisper_whisper"],
        default="faster_whisper",
    )
    analyze.add_argument("--min-silence-ms", type=int, default=220)
    analyze.add_argument("--silence-threshold-db", type=float, default=None)
    analyze.add_argument("--sample-only", action="store_true")

    plan = subparsers.add_parser("plan")
    plan.add_argument("work_dir")
    plan.add_argument(
        "--discard-range",
        action="append",
        default=[],
        help="JSON object with start_sec/end_sec or samples.",
    )
    plan.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default="tight",
    )
    plan.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    plan.add_argument("--cut-offset-ms", type=int, default=120)
    plan.add_argument("--no-handle-check", action="store_true")
    plan.add_argument("--word-gap-ms", type=int)
    plan.add_argument("--sentence-gap-ms", type=int)
    plan.add_argument("--min-cut-silence-ms", type=int)
    plan.add_argument("--edge-guard-ms", type=int)
    plan.add_argument("--max-pause-ms", type=int)
    plan.add_argument("--min-silence-ms", type=int)
    plan.add_argument("--pad-before-ms", type=int)
    plan.add_argument("--pad-after-ms", type=int)
    plan.add_argument("--no-auto-drop-hallucinations", action="store_true")
    plan.add_argument("--auto-drop-retakes", action="store_true")
    plan.add_argument("--discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--add-discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--remove-discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-keep-clip-id", action="append", type=int, default=[])
    plan.add_argument(
        "--update-mode",
        choices=["replace", "merge"],
        default="replace",
    )
    plan.add_argument("--add-discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--remove-discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-keep-clip-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-drop-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-drop-clip-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-verify-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-verify-clip-id", action="append", type=int, default=[])
    plan.add_argument("--no-inspect-long-gaps", action="store_true")
    plan.add_argument("--verify-audio", action="store_true")
    plan.add_argument("--auto-apply-safe-actions", action="store_true")
    plan.add_argument("--force-verify", action="store_true")
    plan.add_argument("--full-verify", action="store_true")
    plan.add_argument("--dry-run", action="store_true")
    plan.add_argument(
        "--trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    plan.add_argument(
        "--add-trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    plan.add_argument(
        "--remove-trim-clip-id",
        action="append",
        type=int,
        default=[],
    )
    plan.add_argument(
        "--discard-ranges",
        action="append",
        default=[],
        help="DiscardRange JSON object/list or @caminho.json.",
    )
    plan.add_argument(
        "--require-full-read",
        action=argparse.BooleanOptionalAction,
        default=False,
    )

    review = subparsers.add_parser("review")
    review.add_argument("work_dir")
    review.add_argument("--include-clean-words", action="store_true")

    apply = subparsers.add_parser("apply")
    apply.add_argument("work_dir")
    apply.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default="tight",
    )
    apply.add_argument("--word-gap-ms", type=int)
    apply.add_argument("--sentence-gap-ms", type=int)
    apply.add_argument("--min-cut-silence-ms", type=int)
    apply.add_argument("--edge-guard-ms", type=int)
    apply.add_argument("--crossfade-ms", type=int)
    apply.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    apply.add_argument("--cut-offset-ms", type=int, default=120)
    apply.add_argument("--drop-word-id", action="append", type=int, default=[])
    apply.add_argument("--keep-word-id", action="append", type=int, default=[])
    apply.add_argument("--drop-clip-id", action="append", type=int, default=[])
    apply.add_argument("--keep-clip-id", action="append", type=int, default=[])
    apply.add_argument(
        "--confirm-drop-clip-id",
        action="append",
        type=int,
        default=[],
    )
    apply.add_argument(
        "--confirm-verify-clip-id",
        action="append",
        type=int,
        default=[],
    )
    apply.add_argument(
        "--trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    apply.add_argument(
        "--discard-ranges",
        action="append",
        default=[],
        help="DiscardRange JSON object/list or @caminho.json.",
    )
    apply.add_argument(
        "--mode",
        choices=["merge", "replace"],
        default="merge",
    )
    apply.add_argument(
        "--auto-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    apply.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    apply.add_argument(
        "--full-verify",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    apply.add_argument("--dry-run", action="store_true")

    run = subparsers.add_parser("run")
    run.add_argument("video_path")
    run.add_argument("work_dir", nargs="?", default="")
    run.add_argument("--output-dir", default="")
    run.add_argument("--language", default="pt")
    run.add_argument("--model-size", default="large-v3")
    run.add_argument("--glossary", action="append", default=[])
    run.add_argument("--topic", default="")
    run.add_argument("--channel-profile", default="")
    run.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default="tight",
    )
    run.add_argument("--word-gap-ms", type=int)
    run.add_argument("--sentence-gap-ms", type=int)
    run.add_argument("--min-cut-silence-ms", type=int)
    run.add_argument("--edge-guard-ms", type=int)
    run.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    run.add_argument(
        "--target",
        action="append",
        choices=["kdenlive", "preview", "final"],
        default=None,
    )
    run.add_argument(
        "--auto-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    run.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    run.add_argument(
        "--full-verify",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    run.add_argument("--force", action="store_true")

    export = subparsers.add_parser("export")
    export.add_argument("work_dir")
    export.add_argument("--output-dir", default="")
    export.add_argument(
        "--target",
        action="append",
        choices=[
            "kdenlive",
            "preview",
            "final",
        ],
        default=None,
    )
    export.add_argument("--dry-run", action="store_true")
    export.add_argument("--preview-height", type=int, default=480)
    export.add_argument("--preview-fps", type=int, default=30)
    export.add_argument("--preview-preset", default="p1")
    export.add_argument("--preview-cq", type=int, default=28)
    export.add_argument("--normalize-preview-audio", action="store_true")
    export.add_argument("--no-cleanup-temp", action="store_true")
    export.add_argument("--output-name", action="append", default=[])
    export.add_argument("--filename-prefix", default="")
    export.add_argument("--no-auto-suffix", action="store_true")
    export.add_argument("--cleanup-analysis-wav", action="store_true")
    export.add_argument("--channel-profile", default="")
    export.add_argument("--text-corrections", default="")
    export.add_argument("--intermediate", action="store_true")

    reuse = subparsers.add_parser("reuse-or-status")
    reuse.add_argument("video_path")
    reuse.add_argument("--output-dir", default="")
    reuse.add_argument("--channel-profile", default="")
    reuse.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight", ""],
        default="",
    )
    reuse.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut", ""],
        default="",
    )

    locate = subparsers.add_parser("locate-phrase")
    locate.add_argument("work_dir")
    locate.add_argument("query")
    locate.add_argument("--near-sec", type=float, default=None)
    locate.add_argument("--max-matches", type=int, default=5)
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "health":
            payload = _health_impl(
                args.work_dir,
                probe_aligner=args.probe_aligner,
            )
        elif args.command == "transcript":
            payload = _transcript_impl(
                args.work_dir,
                args.offset,
                args.limit,
                include_words=args.include_words,
                overlap=args.overlap,
                compact=args.compact,
            )
        elif args.command == "analyze":
            payload = _analyze_impl(
                args.video_path,
                args.work_dir,
                args.language,
                args.model_size,
                args.force,
                initial_prompt=args.initial_prompt,
                glossary=args.glossary,
                topic=args.topic,
                asr_backend=args.asr_backend,
                min_silence_ms=args.min_silence_ms,
                silence_threshold_db=args.silence_threshold_db,
                sample_only=args.sample_only,
                channel_profile=args.channel_profile,
            )
        elif args.command == "reuse-or-status":
            payload = _reuse_or_status_impl(
                args.video_path,
                args.output_dir,
                channel_profile=args.channel_profile,
                aggressiveness=args.aggressiveness,
                cut_mode=args.cut_mode,
            )
        elif args.command == "locate-phrase":
            payload = _locate_phrase_impl(
                args.work_dir,
                args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
            )
        elif args.command == "review":
            payload = _review_impl(
                args.work_dir,
                include_clean_words=args.include_clean_words,
            )
        elif args.command == "apply":
            payload = _apply_impl(
                args.work_dir,
                aggressiveness=args.aggressiveness,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                crossfade_ms=args.crossfade_ms,
                cut_mode=args.cut_mode,
                cut_offset_ms=args.cut_offset_ms,
                drop_word_ids=args.drop_word_id,
                keep_word_ids=args.keep_word_id,
                drop_clip_ids=args.drop_clip_id,
                keep_clip_ids=args.keep_clip_id,
                confirm_drop_clip_ids=args.confirm_drop_clip_id,
                confirm_verify_clip_ids=args.confirm_verify_clip_id,
                trim_clips=(
                    [
                        item
                        for value in args.trim_clips
                        for item in _parse_json_items(value, "--trim-clips")
                    ]
                    if args.trim_clips
                    else None
                ),
                discard_ranges=(
                    [
                        item
                        for value in args.discard_ranges
                        for item in _parse_json_items(
                            value,
                            "--discard-ranges",
                        )
                    ]
                    if args.discard_ranges
                    else None
                ),
                mode=args.mode,
                auto_clean=args.auto_clean,
                verify=args.verify,
                full_verify=args.full_verify,
                dry_run=args.dry_run,
            )
        elif args.command == "run":
            payload = _run_impl(
                args.video_path,
                args.work_dir,
                args.output_dir,
                language=args.language,
                model_size=args.model_size,
                glossary=args.glossary,
                topic=args.topic,
                channel_profile=args.channel_profile,
                aggressiveness=args.aggressiveness,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                cut_mode=args.cut_mode,
                targets=list(args.target) if args.target else None,
                auto_clean=args.auto_clean,
                verify=args.verify,
                full_verify=args.full_verify,
                force=args.force,
            )
        elif args.command == "plan":
            payload = _plan_impl(
                args.work_dir,
                args.aggressiveness,
                args.cut_mode,
                args.cut_offset_ms,
                not args.no_handle_check,
                args.max_pause_ms,
                args.min_silence_ms,
                args.pad_before_ms,
                args.pad_after_ms,
                not args.no_auto_drop_hallucinations,
                args.auto_drop_retakes,
                args.dry_run,
                discard_ranges=[
                    item
                    for value in [
                        *args.discard_range,
                        *args.discard_ranges,
                    ]
                    for item in _parse_json_items(value, "--discard-ranges")
                ],
                discard_clip_ids=args.discard_clip_id,
                discard_word_ids=args.discard_word_id,
                add_discard_word_ids=args.add_discard_word_id,
                remove_discard_word_ids=args.remove_discard_word_id,
                confirm_keep_clip_ids=args.confirm_keep_clip_id,
                update_mode=args.update_mode,
                add_discard_clip_ids=args.add_discard_clip_id,
                remove_discard_clip_ids=args.remove_discard_clip_id,
                add_confirm_keep_clip_ids=args.add_confirm_keep_clip_id,
                confirm_drop_clip_ids=args.confirm_drop_clip_id,
                add_confirm_drop_clip_ids=args.add_confirm_drop_clip_id,
                confirm_verify_clip_ids=args.confirm_verify_clip_id,
                add_confirm_verify_clip_ids=args.add_confirm_verify_clip_id,
                inspect_long_gaps=not args.no_inspect_long_gaps,
                require_full_read=args.require_full_read,
                trim_clips=(
                    [
                        item
                        for value in args.trim_clips
                        for item in _parse_json_items(value, "--trim-clips")
                    ]
                    if args.trim_clips
                    else None
                ),
                add_trim_clips=[
                    item
                    for value in args.add_trim_clips
                    for item in _parse_json_items(
                        value, "--add-trim-clips"
                    )
                ],
                remove_trim_clip_ids=args.remove_trim_clip_id,
                verify_audio=args.verify_audio,
                auto_apply_safe_actions=args.auto_apply_safe_actions,
                force_verify=args.force_verify,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                full_verify=args.full_verify,
            )
        else:
            targets: list[ExportTarget] | None = (
                list(args.target) if args.target else None
            )
            payload = _export_impl(
                args.work_dir,
                args.output_dir,
                targets,
                args.dry_run,
                preview_height=args.preview_height,
                preview_fps=args.preview_fps,
                preview_preset=args.preview_preset,
                preview_cq=args.preview_cq,
                normalize_preview_audio=args.normalize_preview_audio,
                cleanup_temp=not args.no_cleanup_temp,
                output_names=_parse_output_names(args.output_name),
                filename_prefix=args.filename_prefix,
                auto_suffix_if_locked=not args.no_auto_suffix,
                cleanup_analysis_wav=args.cleanup_analysis_wav,
                channel_profile=args.channel_profile,
                text_corrections=(
                    json.loads(args.text_corrections)
                    if args.text_corrections
                    else None
                ),
                intermediate=args.intermediate,
                require_verify=True,
            )
    except Exception as exc:
        if isinstance(exc, FileNotFoundError):
            error_code = (
                "source_missing"
                if args.command == "reuse-or-status"
                else "file_not_found"
            )
        else:
            error_code = "cli_error"
        print(
            _json(
                {
                    "ok": False,
                    "error_code": error_code,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        )
        return 1
    print(_json(payload))
    return 0 if payload.get("ok") is True else 1


if __name__ == "__main__":
    sys.exit(main())
````

## File: src/vf_decup/graph.py
````python
"""Word graph construction and deterministic Layer-1 error detection."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from difflib import SequenceMatcher

import numpy as np

from .acoustic import (
    BIN_SAMPLES_48K,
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

FILLER_TOKENS = frozenset(
    {"ne", "gente", "ta", "entao", "tipo", "sabe", "cara", "ok", "okay"}
)
STUTTER_STOPLIST = frozenset(
    {"muito", "bem", "mais", "ja", "devagar", "pouco", "nao", "sem", "nem", "nunca"}
)
CLICHE_TOKENS = frozenset(
    {"tchau", "obrigado", "obrigada", "teste", "gravando", "valendo", "aham", "cof"}
)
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
    {"nao", "nunca", "sem", "outra", "outro", "nenhum", "nem"}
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


def _is_enumeration_pair(
    left_tokens: Sequence[str],
    right_tokens: Sequence[str],
) -> bool:
    prefix_len = 0
    for left_token, right_token in zip(left_tokens, right_tokens, strict=False):
        if left_token != right_token:
            break
        prefix_len += 1
    if prefix_len < 2:
        return False
    if left_tokens[0] not in ENUMERATION_MARKERS:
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


def _mark_hallucinations(
    words: list[WordNode],
    clips: list[AtomicClip],
    *,
    hotwords: str | None,
    rms_db_10ms: np.ndarray,
    noise_floor_db: float,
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
            if isolated_any and peak <= noise_floor_db + 6.0:
                _add_word_flag(word, "HALLUCINATION")


def _mark_stutters(words: list[WordNode]) -> None:
    for left, right in zip(words, words[1:], strict=False):
        left_token = _word_token(left)
        right_token = _word_token(right)
        if not left_token or left_token != right_token:
            continue
        if left_token in STUTTER_STOPLIST:
            continue
        _add_word_flag(left, "INTERNAL_STUTTER")
        _add_word_flag(right, "INTERNAL_STUTTER")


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

    def mark_retake(left_indices: Sequence[int], right_indices: Sequence[int]) -> None:
        nonlocal next_group
        all_indices = [*left_indices, *right_indices]
        same_clip = len({words[index].clip_id for index in all_indices}) == 1
        for index in all_indices:
            _add_word_flag(words[index], "RETAKE_CANDIDATE")
            if same_clip:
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
            if same_clip:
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
            if _is_enumeration_pair(left_ext, right_ext):
                continue
            if exact_prefix >= 3:
                prefix_tokens = tokens[
                    left_start : left_start + exact_prefix
                ]
                if not any(
                    token and token not in STOPWORDS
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
            if _is_enumeration_pair(left_tokens, right_tokens):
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
            if "ABORTED" not in left.flags and not last_word.is_sentence_end:
                _add_clip_flag(left, "ABORTED")
            break

    for index, clip in enumerate(speech_clips):
        if "ABORTED" in clip.flags or index + 1 >= len(speech_clips):
            continue
        text_tokens = _tokens(clip.text)
        if not text_tokens or len(text_tokens) > 5:
            continue
        if clip.text.rstrip().endswith(("...", "…")):
            _add_clip_flag(clip, "ABORTED")
            continue
        next_clip = speech_clips[index + 1]
        next_tokens = _tokens(next_clip.text)
        common = len((set(text_tokens) & set(next_tokens)) - STOPWORDS)
        if common >= 2:
            clip_words = [
                word for word in words if word.clip_id == clip.clip_id
            ]
            if not clip_words or not clip_words[-1].is_sentence_end:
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
        if clip_tokens and all(token in FILLER_TOKENS for token in clip_tokens):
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
    )
    _mark_stutters(words)
    _mark_retakes(words, clips)
    _mark_fillers_and_aggregate(words, clips)

    return WordGraph(
        version=PLAN_VERSION,
        sample_rate=SAMPLE_RATE,
        duration_samples=max(0, int(media_samples)),
        noise_floor_db=round(float(noise_floor_db), 3),
        hf_noise_floor_db=round(float(hf_noise_floor_db), 3),
        words=words,
        clips=clips,
    )
````

## File: src/vf_decup/mcp_server.py
````python
"""FastMCP server exposing the four vf_decup tools."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import inspect
import json
import os
import platform
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from typing import Any, Literal, get_type_hints

import numpy as np
from fastmcp import Context, FastMCP
from pydantic import ValidationError
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import canonical_final_kdenlive_path
from vf_core.ffmpeg import CoreMediaError, wrap_audio_to_black_mkv
from vf_core.melt import find_melt, render_kdenlive_mp4
from vf_core.profiles import load_channel_profile
from vf_core.progress import TaskProgress
from vf_core.transcript import locate_phrase as _core_locate_phrase
from vf_core.transcript import render_compact_script
from vf_core.video_cache import (
    clone_cached_base_job,
    compute_video_fingerprint,
    is_shared_cache_disabled,
    read_video_cache_index,
    record_base_export,
    resolve_video_cache_dir,
)
from vf_core.workspace import (
    ensure_project_layout,
    record_stage_metric,
    write_text_atomic,
)

from . import (  # noqa: F401
    __version__,
    aligner,
    nle,
    planner,
    reports,
    verify,
)
from .acoustic import estimate_noise_floor_db
from .aligner import align_words_global, unload_aligner_models
from .asr import (
    build_hotwords,
    build_macro_chunks,
    compute_vad_probs_10ms,
    detect_cuda_available,
    extract_post_transcript_glossary_candidates,
    sample_audio_for_glossary,
    transcribe_audio_batched,
    unload_asr_models,
)
from .graph import build_word_graph
from .media import (
    NORM_VERSION,
    MediaError,
    ensure_analysis_assets,
    find_ffmpeg,
    find_ffprobe,
    load_wav_16k_float32,
    measure_loudness_details,
    probe_media,
    probe_nvenc,
    run_ffmpeg_safe,
)
from .models import (
    ANALYSIS_SAMPLE_RATE,
    SAMPLE_RATE,
    AsrBackend,
    AtomicClip,
    ClipTrim,
    CutPlan,
    DiscardRange,
    WordGraph,
    WordNode,
)

Aggressiveness = Literal["relaxed", "balanced", "tight"]
CutMode = Literal["hard", "j_cut", "l_cut"]
ExportTarget = Literal["kdenlive", "preview", "final"]

DEFAULT_EXPORT_TARGETS: tuple[ExportTarget, ...] = ("kdenlive",)

EXPORT_TARGETS: tuple[ExportTarget, ...] = ("kdenlive", "preview", "final")

mcp = FastMCP("vf_decup", version=__version__)
_PROGRESS_LOCK = threading.Lock()
_EXPORT_LOCKS: dict[str, threading.Lock] = {}
_EXPORT_LOCKS_GUARD = threading.Lock()


def _work_dir_lock(work: Path) -> threading.Lock:
    """Return the lock serializing exports for one ``work_dir``."""
    key = str(Path(work).expanduser().resolve())
    with _EXPORT_LOCKS_GUARD:
        lock = _EXPORT_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _EXPORT_LOCKS[key] = lock
        return lock


def _safe_stderr(message: str) -> None:
    try:
        print(message, file=sys.stderr)
    except (UnicodeEncodeError, OSError):
        try:
            sys.stderr.write(
                message.encode("ascii", "replace").decode("ascii") + "\n"
            )
        except (UnicodeEncodeError, OSError):
            pass


def _write_progress(work: Path, stage: str, current: int, total: int) -> None:
    percent = round(100.0 * current / total, 1) if total > 0 else 0.0
    payload = {
        "stage": stage,
        "current": current,
        "total": total,
        "percent": percent,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    with _PROGRESS_LOCK:
        work.mkdir(parents=True, exist_ok=True)
        temporary = work / ".progress.tmp"
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, work / "progress.json")
    _safe_stderr(f"[vf_decup] {stage} {current}/{total}")


ProgressCallback = Callable[[str, int, int], None]


def _emit_progress(
    work: Path,
    stage: str,
    current: int,
    total: int,
    callback: ProgressCallback | None,
) -> None:
    _write_progress(work, stage, current, total)
    if callback is not None:
        callback(stage, current, total)


def _report_context_progress(
    loop: asyncio.AbstractEventLoop,
    ctx: Context | None,
    stage: str,
    current: int,
    total: int,
) -> None:
    if ctx is None:
        return
    try:
        future = asyncio.run_coroutine_threadsafe(
            ctx.report_progress(
                progress=float(current),
                total=float(total),
                message=stage,
            ),
            loop,
        )
        future.result(timeout=2.0)
    except Exception as exc:
        _safe_stderr(
            f"[vf_decup] progress warning: {type(exc).__name__}: {exc}"
        )


async def _run_with_progress(
    ctx: Context | None,
    fn: Callable[..., dict[str, object]],
    *args: object,
    **kwargs: object,
) -> dict[str, object]:
    loop = asyncio.get_running_loop()

    def progress(stage: str, current: int, total: int) -> None:
        _report_context_progress(loop, ctx, stage, current, total)

    kwargs["progress_cb"] = progress
    return await asyncio.to_thread(fn, *args, **kwargs)


_FIX_HINTS = {
    "merge_mode_requires_add_params": (
        "Use add_trim_clips/add_discard_clip_ids/add_confirm_* "
        "com update_mode='merge' ou troque para update_mode='replace'."
    ),
    "validation_error": "Revise os parametros da tool antes de repetir.",
    "invalid_plan_args": (
        "Revise update_mode, listas de IDs e trim_clips/confirm_* "
        "enviados ao cut_plan antes de repetir."
    ),
    "planner_error": (
        "Rode cut_analyze/cut_transcript, confira work_dir e "
        "cut_plan.json, e resolva o erro do planejador antes de repetir."
    ),
    "trim_bounds_conflict": (
        "Ajuste trim_start_at_word_index e trim_end_before_word_index "
        "para manter início < fim no mesmo clipe; use update_mode='merge' "
        "com add_trim_clips coerente."
    ),
    "trim_word_mismatch": (
        "Confira expected_start_word/expected_end_before_word com "
        "cut_transcript(include_words=True) e corrija o índice da palavra."
    ),
    "trim_index_out_of_range": (
        "Use índices de palavra dentro de 0..len(words) conforme "
        "cut_transcript(include_words=True) antes de repetir o cut_plan."
    ),
    "overlapping_excisions": (
        "Separe ou una excise_ranges sobrepostas no mesmo clip_id "
        "antes de reaplicar o cut_plan."
    ),
    "replace_dropped_previous_trims": (
        'Use update_mode="merge" com add_trim_clips para preservar os '
        "trims salvos em cut_plan.json em vez de substituí-los."
    ),
    "auto_apply_replaced_saved_plan": (
        "Rode auto_apply_safe_actions=True primeiro sem listas manuais "
        "e depois refine com update_mode='merge' + "
        "add_discard_clip_ids/add_trim_clips"
    ),
    "file_not_found": "Confira o caminho do video/work_dir e rode cut_analyze.",
    "executable_not_found": (
        "Instale o FFmpeg/ffprobe e garanta que estao no PATH."
    ),
    "ffmpeg_timeout": (
        "Reduza a duracao/qualidade, feche outros processos ou aumente "
        "VF_DECUP_FFMPEG_TIMEOUT."
    ),
    "render_cancelled": "Outro bloco falhou; corrija o erro e reinicie o export.",
    "media_error": "Leia stderr_tail, corrija o comando/arquivo e repita.",
    "output_file_locked": "Feche o MP4 no player e exporte novamente.",
    "insufficient_disk_space": "Libere espaco em disco antes de exportar.",
    "repetition_gate_blocked": (
        "Rode cut_plan e resolva residual_repetitions antes do cut_export."
    ),
    "destructive_drop_unconfirmed": (
        "Confirme os clipes únicos em confirm_drop_clip_ids ou restaure "
        "com remove_discard_clip_ids antes do cut_export."
    ),
    "verify_not_run": (
        "Rode cut_plan(verify_audio=True, dry_run=False) antes do cut_export."
    ),
    "verify_issues_pending": (
        "Resolva os silêncios e repetições em verify_script.md usando "
        "numbered_words e trim_clips/excise_ranges/discard_clip_ids; "
        "autocorreção (palavra trocada) NÃO pode ser liberada com "
        "confirm_verify_clip_ids; use a confirmação só para ênfase "
        "idêntica. Depois rode verify_audio=True de novo."
    ),
    "aligner_probe_failed": (
        "O forward MMS-300M falhou. Rode uv sync --extra align, confira CUDA "
        "e o campo aligner.probe.error antes de analisar."
    ),
    "aligner_unavailable": (
        "Extra align indisponivel (torch/torchaudio/MMS_FA). Rode "
        "uv sync --extra align antes de analisar."
    ),
    "vad_failed": (
        "O VAD nao detectou fala no audio sintetico de verificacao; "
        "confira FFmpeg/flite e rode cut_health novamente."
    ),
    "incomplete_transcript_read": (
        "Leia o transcript com cut_transcript(compact=True) ou "
        "decup_review(work_dir) antes de chamar cut_plan."
    ),
    "render_gate_failed": (
        "Verifique frames/duracao do preview e o plano de corte."
    ),
    "unsupported_export_target": (
        "Use apenas targets suportados: 'kdenlive' (padrao), "
        "'preview' ou 'final' (MP4 opt-in via melt)."
    ),
    "melt_missing": (
        "preview/final exigem melt (Kdenlive): instale o Kdenlive "
        "ou defina VF_MELT_PATH; o target 'kdenlive' nao precisa de melt."
    ),
    "internal_error": "Leia a mensagem de erro e os logs do servidor MCP.",
}


_PLAN_ERROR_CODES = (
    "trim_bounds_conflict",
    "trim_word_mismatch",
    "trim_index_out_of_range",
    "overlapping_excisions",
)


def _plan_error_code(exc: Exception) -> str:
    message = str(exc)
    for token in _PLAN_ERROR_CODES:
        if token in message:
            return token
    if (
        "trim_start_at_word_index must be less than "
        "trim_end_before_word_index" in message
    ):
        return "trim_bounds_conflict"
    if "merge_mode_requires_add_params" in message:
        return "merge_mode_requires_add_params"
    if isinstance(exc, planner.PlannerError):
        return "planner_error"
    return "invalid_plan_args"


def _plan_error_payload(exc: Exception) -> dict[str, object]:
    code = _plan_error_code(exc)
    return {
        "ok": False,
        "tool": "cut_plan",
        "error_code": code,
        "error": f"{type(exc).__name__}: {exc}",
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
    }


def _tool_error(fn: Callable[..., dict[str, object]], exc: Exception) -> dict[str, object]:
    if isinstance(exc, MediaError):
        code = exc.code or "media_error"
        payload: dict[str, object] = {
            "ok": False,
            "tool": fn.__name__,
            "error": f"{type(exc).__name__}: {exc}",
            "error_code": code,
            "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
        }
        for key in ("stage", "command_preview", "stderr_tail", "exit_code"):
            value = getattr(exc, key, None)
            if value:
                payload[key] = value
        return payload

    if isinstance(exc, FileNotFoundError):
        code = "file_not_found"
    elif isinstance(exc, PermissionError):
        code = "output_file_locked"
    elif isinstance(exc, (planner.PlannerError, ValidationError)):
        code = _plan_error_code(exc)
    elif isinstance(exc, ValueError) and (
        "merge_mode_requires_add_params" in str(exc)
    ):
        code = "merge_mode_requires_add_params"
    elif isinstance(exc, ValueError):
        code = next(
            (
                token
                for token in _PLAN_ERROR_CODES
                if token in str(exc)
            ),
            "validation_error",
        )
    elif isinstance(exc, TypeError):
        code = "validation_error"
    else:
        code = "internal_error"
    return {
        "ok": False,
        "tool": fn.__name__,
        "error": f"{type(exc).__name__}: {exc}",
        "error_code": code,
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
    }


def _resolved_tool_signature(
    fn: Callable[..., Any],
) -> tuple[inspect.Signature, dict[str, Any]]:
    try:
        signature = inspect.signature(fn, eval_str=True)
    except Exception:
        signature = inspect.signature(fn)
    try:
        hints = get_type_hints(fn, include_extras=True)
    except Exception:
        hints = {}
    return signature, hints


def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]:
    signature, hints = _resolved_tool_signature(fn)
    if inspect.iscoroutinefunction(fn):
        @wraps(fn)
        async def async_guarded(*args: object, **kwargs: object) -> object:
            try:
                return await fn(*args, **kwargs)
            except Exception as exc:
                return _tool_error(fn, exc)

        async_guarded.__signature__ = signature  # type: ignore[attr-defined]
        if hints:
            async_guarded.__annotations__ = hints
        return async_guarded

    @wraps(fn)
    def guarded(*args: object, **kwargs: object) -> dict[str, object]:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            return _tool_error(fn, exc)

    guarded.__signature__ = signature  # type: ignore[attr-defined]
    if hints:
        guarded.__annotations__ = hints
    return guarded


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            )
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _transcript_sha256(work: Path) -> str:
    return hashlib.sha256(
        (work / "transcript.json").read_bytes()
    ).hexdigest()


def _clip_ids_from_transcript(transcript: dict[str, object]) -> set[int]:
    clips = transcript.get("clips")
    if not isinstance(clips, list):
        return set()
    ids: set[int] = set()
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        clip_id = clip.get("clip_id")
        if isinstance(clip_id, int) and not isinstance(clip_id, bool):
            ids.add(clip_id)
    return ids


def _read_state(work: Path) -> dict[str, object] | None:
    path = work / "read_state.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _state_read_ids(state: dict[str, object] | None) -> set[int]:
    if state is None:
        return set()
    raw = state.get("read_clip_ids", [])
    if not isinstance(raw, list):
        return set()
    return {
        item
        for item in raw
        if isinstance(item, int) and not isinstance(item, bool)
    }


def _reset_read_state(
    work: Path,
    transcript: dict[str, object],
) -> dict[str, object]:
    ids = _clip_ids_from_transcript(transcript)
    state: dict[str, object] = {
        "analysis_sha256": _transcript_sha256(work),
        "total_clips": len(ids),
        "read_clip_ids": [],
    }
    _write_json_atomic(work / "read_state.json", state)
    return state


def _record_read_state(
    work: Path,
    transcript: dict[str, object],
    clip_ids: Sequence[int],
    next_offset: int | None = None,
) -> dict[str, object]:
    all_ids = _clip_ids_from_transcript(transcript)
    sha = _transcript_sha256(work)
    state = _read_state(work)
    if (
        state is None
        or state.get("analysis_sha256") != sha
        or state.get("total_clips") != len(all_ids)
    ):
        read_ids: set[int] = set()
    else:
        read_ids = _state_read_ids(state) & all_ids
    read_ids.update(clip_id for clip_id in clip_ids if clip_id in all_ids)
    updated: dict[str, object] = {
        "analysis_sha256": sha,
        "total_clips": len(all_ids),
        "read_clip_ids": sorted(read_ids),
    }
    _write_json_atomic(work / "read_state.json", updated)
    return {
        "read": len(read_ids),
        "total": len(all_ids),
        "complete": read_ids == all_ids and next_offset is None,
    }


def _incomplete_read_payload(
    work: Path,
) -> dict[str, object] | None:
    transcript = _load_transcript(work)
    all_ids = _clip_ids_from_transcript(transcript)
    if not all_ids:
        return None
    state = _read_state(work)
    sha = _transcript_sha256(work)
    if (
        state is None
        or state.get("analysis_sha256") != sha
        or state.get("total_clips") != len(all_ids)
    ):
        read_ids: set[int] = set()
    else:
        read_ids = _state_read_ids(state) & all_ids
    missing = sorted(all_ids - read_ids)
    if not missing:
        return None
    ordered = sorted(all_ids)
    next_offset = ordered.index(missing[0])
    return {
        "ok": False,
        "error_code": "incomplete_transcript_read",
        "unread_count": len(missing),
        "next_unread_offset": next_offset,
        "fix_hint": (
            "Leia o restante com cut_transcript(offset="
            f"{next_offset}, limit=40, overlap=5) ou use "
            "cut_transcript(compact=True) / decup_review(work_dir) "
            "antes de chamar cut_plan."
        ),
    }


def _manifest_matches(
    work: Path,
    video: Path,
    language: str,
    model_size: str,
    min_silence_ms: int,
    silence_threshold_db: float | None,
    non_speech_min_sec: float,
    non_speech_min_db: float,
    vad_threshold: float,
    initial_prompt: str,
    prompt_sha256: str | None = None,
    norm_version: str = NORM_VERSION,
    asr_backend: AsrBackend = "faster_whisper",
    hotwords: str | None = None,
) -> bool:
    expected_prompt_hash = prompt_sha256 or hashlib.sha256(
        initial_prompt.encode()
    ).hexdigest()
    manifest_path = work / "manifest.json"
    required = (
        work / "media.json",
        work / "analysis.json",
        work / "analysis_16k.wav",
        work / "rms_10ms.npy",
        work / "hf_rms_10ms.npy",
        work / "word_graph.json",
        work / "transcript.json",
        work / "clips.json",
    )
    if not manifest_path.is_file() or not all(path.is_file() for path in required):
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return False
    stat = video.stat()
    return (
        manifest.get("version") == __version__
        and manifest.get("source_path") == str(video)
        and manifest.get("source_mtime_ns") == stat.st_mtime_ns
        and manifest.get("source_size") == stat.st_size
        and manifest.get("language") == language
        and manifest.get("model_size") == model_size
        and manifest.get("model_used", model_size) == model_size
        and bool(manifest.get("device_used"))
        and bool(manifest.get("compute_type"))
        and manifest.get("min_silence_ms") == min_silence_ms
        and manifest.get("silence_threshold_db") == silence_threshold_db
        and manifest.get("non_speech_min_sec") == non_speech_min_sec
        and manifest.get("non_speech_min_db") == non_speech_min_db
        and manifest.get("vad_threshold") == vad_threshold
        and manifest.get("asr_backend", "faster_whisper") == asr_backend
        and manifest.get("initial_prompt") == initial_prompt
        and manifest.get("prompt_sha256") == expected_prompt_hash
        and manifest.get("hotwords_used") == hotwords
        and manifest.get("norm_version") == norm_version
    )


def _load_transcript(work: Path) -> dict[str, object]:
    path = work / "transcript.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"transcript.json not found in {work}; run cut_analyze first"
        )
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("transcript.json must contain an object")
    return payload


def _av_start_offset_sec(info: object) -> float:
    return float(
        getattr(info, "audio_start_time_sec", 0.0)
        or 0.0
    ) - float(
        getattr(info, "video_start_time_sec", 0.0)
        or 0.0
    )


def _editorial_counts_from_clips(clips_payload: Sequence[object]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for clip in clips_payload:
        if not isinstance(clip, dict):
            continue
        flags = clip.get("flags", [])
        if not isinstance(flags, list):
            continue
        for flag in flags:
            if isinstance(flag, str) and flag:
                counts[flag] = counts.get(flag, 0) + 1
    return counts


def _load_work_graph(work: Path) -> WordGraph | None:
    path = work / "word_graph.json"
    if not path.is_file():
        return None
    try:
        return WordGraph.model_validate_json(
            path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return None


_VFR_WARNING_MESSAGE = (
    "Video com taxa de quadros variavel (VFR) detectado: "
    "r_frame_rate difere de avg_frame_rate em mais de 1%. "
    "Os cortes por frame podem ter pequenos desvios de duracao; "
    "revise o preview ou converta a midia para CFR."
)


def _vfr_warning_for(is_vfr: bool) -> str | None:
    return _VFR_WARNING_MESSAGE if is_vfr else None


def _work_media_is_vfr(work: Path) -> bool:
    path = work / "media.json"
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(payload, dict) and payload.get("is_vfr") is True


def _sample_only_clips(
    audio: np.ndarray,
    rms: np.ndarray,
) -> list[AtomicClip]:
    probs = compute_vad_probs_10ms(audio)
    noise_floor_db = estimate_noise_floor_db(rms)
    chunks, _spans = build_macro_chunks(
        audio,
        probs,
        rms,
        noise_floor_db=noise_floor_db,
    )
    if not chunks and audio.size > 0:
        end_sample = max(
            1,
            int(round(audio.size * SAMPLE_RATE / ANALYSIS_SAMPLE_RATE)),
        )
        chunks = [(0, end_sample)]
    return [
        AtomicClip(
            clip_id=index,
            kind="speech",
            start_sample=max(0, int(start)),
            end_sample=max(int(start) + 1, int(end)),
            text="",
        )
        for index, (start, end) in enumerate(chunks)
    ]


_AUDIO_ONLY_EXTENSIONS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus"}


def _is_pure_audio_input(path: Path) -> bool:
    """True for audio-only containers (no video stream)."""
    if path.suffix.casefold() in _AUDIO_ONLY_EXTENSIONS:
        return True
    try:
        from vf_core.ffmpeg import probe_media as _core_probe

        info = _core_probe(path)
        return bool(info.has_audio and not info.has_video)
    except Exception:  # noqa: BLE001 - probe is best-effort here
        return False


def _canvas_for_audio(source: Path, work: Path) -> Path:
    """Black-video canvas for pure audio (cached by mtime)."""
    canvas = work / f".{source.stem}_canvas.mkv"
    if canvas.is_file() and canvas.stat().st_mtime >= source.stat().st_mtime:
        return canvas
    return wrap_audio_to_black_mkv(source, canvas)


def _shared_cache_enabled() -> bool:
    return not is_shared_cache_disabled()


def _shared_cut_work(video: Path) -> Path:
    return resolve_video_cache_dir(video) / "cut_work"


_SHARED_CUT_FILES = (
    "transcript.json",
    "clips.json",
    "word_graph.json",
    "analysis.json",
    "manifest.json",
    "media.json",
    "analysis_16k.wav",
    "rms_10ms.npy",
    "hf_rms_10ms.npy",
)


def _hydrate_shared_cut_cache(
    work: Path,
    video: Path,
    *,
    language: str,
    model_size: str,
    asr_backend: str,
) -> bool:
    """Copy a matching shared-cache analysis into ``work`` (no Whisper)."""
    if not _shared_cache_enabled():
        return False
    shared = _shared_cut_work(video)
    if shared.resolve() == work.resolve():
        return False
    meta_path = shared / "cut_cache_meta.json"
    if not meta_path.is_file():
        return False
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    if not isinstance(meta, dict):
        return False
    if (
        meta.get("video_fingerprint")
        != compute_video_fingerprint(video)
        or meta.get("language") != language
        or meta.get("model_size") != model_size
        or meta.get("asr_backend") != asr_backend
    ):
        return False
    if not all((shared / name).is_file() for name in _SHARED_CUT_FILES):
        return False
    work.mkdir(parents=True, exist_ok=True)
    for name in _SHARED_CUT_FILES:
        shutil.copy2(shared / name, work / name)
    return True


def _mirror_cut_cache_to_shared(
    work: Path,
    video: Path,
    *,
    language: str,
    model_size: str,
    asr_backend: str,
) -> None:
    """Mirror a finished work-dir analysis into the shared cache."""
    if not _shared_cache_enabled():
        return
    shared = _shared_cut_work(video)
    if shared.resolve() == work.resolve():
        shared.mkdir(parents=True, exist_ok=True)
    else:
        shared.mkdir(parents=True, exist_ok=True)
        for name in _SHARED_CUT_FILES:
            source = work / name
            if source.is_file():
                shutil.copy2(source, shared / name)
    write_text_atomic(
        shared / "cut_cache_meta.json",
        json.dumps(
            {
                "video_fingerprint": compute_video_fingerprint(video),
                "language": language,
                "model_size": model_size,
                "asr_backend": asr_backend,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    )


def _analyze_impl(
    video_path: str,
    work_dir: str = "",
    language: str = "pt",
    model_size: str = "large-v3",
    force: bool = False,
    initial_prompt: str = "",
    glossary: list[str] | None = None,
    topic: str = "",
    asr_backend: AsrBackend = "faster_whisper",
    min_silence_ms: int = 220,
    silence_threshold_db: float | None = None,
    non_speech_min_sec: float = 1.2,
    non_speech_min_db: float = -24.0,
    vad_threshold: float = 0.30,
    progress_cb: ProgressCallback | None = None,
    sample_only: bool = False,
    channel_profile: str = "",
) -> dict[str, object]:
    video = Path(video_path).resolve()
    if not video.is_file():
        raise FileNotFoundError(f"video not found: {video}")
    if asr_backend != "faster_whisper":
        return {
            "ok": False,
            "tool": "cut_analyze",
            "error_code": "validation_error",
            "error": (
                f"unsupported asr_backend: {asr_backend!r}; "
                "only 'faster_whisper' is supported"
            ),
            "fix_hint": _FIX_HINTS["validation_error"],
        }
    if str(work_dir).strip():
        work = Path(work_dir).resolve()
    elif _shared_cache_enabled():
        work = _shared_cut_work(video)
    else:
        work = (Path.cwd() / "cut_work").resolve()
    _is_shared_work = _shared_cache_enabled() and work == _shared_cut_work(
        video
    )
    work.mkdir(parents=True, exist_ok=True)
    glossary_terms = [term for term in (glossary or []) if term.strip()]
    if channel_profile:
        try:
            profile = load_channel_profile(channel_profile)
        except ValueError:
            profile = None
        if profile is not None:
            for term in profile.default_glossary:
                if term and term not in glossary_terms:
                    glossary_terms.append(term)
    audio_only_input = _is_pure_audio_input(video)
    if audio_only_input:
        video = _canvas_for_audio(video, work)
    resolved_prompt = initial_prompt.strip()
    hotwords_used = build_hotwords(glossary_terms, topic)
    prompt_sha256 = hashlib.sha256(
        f"{resolved_prompt}\0{hotwords_used or ''}".encode()
    ).hexdigest()
    task_progress = TaskProgress(work, "analyze", 3)
    _emit_progress(work, "analyze", 0, 3, progress_cb)
    task_progress.update(0, "analyze")
    analysis_path = work / "analysis.json"

    if sample_only:
        assets = ensure_analysis_assets(video, work, force=force)
        info = assets.media
        audio = load_wav_16k_float32(assets.wav_path)
        rms = np.asarray(
            np.load(assets.rms_path, allow_pickle=False),
            dtype=np.float64,
        ).ravel()
        av_offset = _av_start_offset_sec(info)
        clips = _sample_only_clips(audio, rms)
        sample = sample_audio_for_glossary(
            clips,
            audio,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
        sample_text = str(sample.get("sample_text") or "")
        pseudo_clips = (
            [{"kind": "speech", "text": sample_text}]
            if sample_text.strip()
            else []
        )
        post_candidates = extract_post_transcript_glossary_candidates(
            pseudo_clips,  # type: ignore[arg-type]
            glossary_terms,
        )
        _emit_progress(work, "analyze", 3, 3, progress_cb)
        task_progress.update(3, "analyze")
        payload: dict[str, object] = {
            "ok": True,
            "sample_only": True,
            "post_glossary_candidates": post_candidates,
            "cached": assets.cached,
            "work_dir": str(work),
            "analysis_json": str(assets.analysis_json),
            "transcript_path": None,
            "clips_path": None,
            "word_graph_path": None,
            "duration_sec": info.duration_sec,
            "detected_clip_count": len(clips),
            "speech_clip_count": len(clips),
            "av_start_offset_sec": av_offset,
            "model_size": model_size,
            "language": language,
            "asr_backend": asr_backend,
            **sample,
        }
        warning = _vfr_warning_for(bool(info.is_vfr))
        if warning:
            payload["vfr_warning"] = warning
        return payload

    reused_shared = False
    if not force:
        reused_shared = _hydrate_shared_cut_cache(
            work,
            video,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
    if not force and _manifest_matches(
        work,
        video,
        language,
        model_size,
        min_silence_ms,
        silence_threshold_db,
        non_speech_min_sec,
        non_speech_min_db,
        vad_threshold,
        resolved_prompt,
        prompt_sha256,
        NORM_VERSION,
        asr_backend=asr_backend,
        hotwords=hotwords_used,
    ):
        transcript = _load_transcript(work)
        clips_payload = transcript.get("clips", [])
        if not isinstance(clips_payload, list):
            clips_payload = []
        analysis_payload: dict[str, object] = {}
        if analysis_path.is_file():
            try:
                loaded = json.loads(
                    analysis_path.read_text(encoding="utf-8-sig")
                )
                if isinstance(loaded, dict):
                    analysis_payload = loaded
            except (OSError, json.JSONDecodeError):
                analysis_payload = {}
        device_used = str(
            analysis_payload.get("device_used")
            or transcript.get("device_used")
            or transcript.get("device")
            or ""
        )
        speech_count = sum(
            item.get("kind", "speech") == "speech"
            for item in clips_payload
            if isinstance(item, dict)
        )
        post_candidates = extract_post_transcript_glossary_candidates(
            clips_payload,  # type: ignore[arg-type]
            glossary_terms,
        )
        _emit_progress(work, "analyze", 3, 3, progress_cb)
        task_progress.update(3, "analyze")
        _mirror_cut_cache_to_shared(
            work,
            video,
            language=language,
            model_size=model_size,
            asr_backend=asr_backend,
        )
        payload: dict[str, object] = {
            "ok": True,
            "reused_from_shared_cache": bool(
                reused_shared or _is_shared_work
            ),
            "cached": True,
            "post_glossary_candidates": post_candidates,
            "work_dir": str(work),
            "analysis_json": str(analysis_path),
            "clips_path": str(work / "clips.json"),
            "word_graph_path": str(work / "word_graph.json"),
            "transcript_path": str(work / "transcript.json"),
            "clip_count": len(clips_payload),
            "speech_clip_count": speech_count,
            "non_speech_clip_count": len(clips_payload) - speech_count,
            "duration_sec": float(
                transcript.get("duration_sec")
                or analysis_payload.get("duration_sec")
                or 0.0
            ),
            "model_size": model_size,
            "model_used": str(
                analysis_payload.get("model_used") or model_size
            ),
            "language": str(transcript.get("language") or language),
            "device": device_used,
            "device_used": device_used,
            "device_requested": analysis_payload.get("device_requested"),
            "cuda_fallback_reason": analysis_payload.get(
                "cuda_fallback_reason"
            ),
            "asr_backend": transcript.get("asr_backend", asr_backend),
            "min_silence_ms": min_silence_ms,
            "silence_threshold_db": silence_threshold_db,
            "non_speech_min_sec": non_speech_min_sec,
            "non_speech_min_db": non_speech_min_db,
            "vad_threshold": vad_threshold,
            "editorial_counts": transcript.get("editorial_counts", {}),
            "hotwords_used": transcript.get("hotwords_used"),
            "initial_prompt": resolved_prompt,
            "initial_prompt_used": resolved_prompt,
            "prompt_sha256": prompt_sha256,
            "norm_version": NORM_VERSION,
            "input_lufs": float(
                analysis_payload.get("input_lufs", 0.0) or 0.0
            ),
            "applied_gain_db": float(
                analysis_payload.get("applied_gain_db", 0.0) or 0.0
            ),
            "output_lufs": float(
                analysis_payload.get("output_lufs", 0.0) or 0.0
            ),
        }
        warning = _vfr_warning_for(_work_media_is_vfr(work))
        if warning:
            payload["vfr_warning"] = warning
        return payload

    assets = ensure_analysis_assets(video, work, force=force)
    _emit_progress(work, "analyze", 1, 3, progress_cb)
    task_progress.update(1, "analyze")
    info = assets.media
    audio = load_wav_16k_float32(assets.wav_path)
    rms = np.asarray(
        np.load(assets.rms_path, allow_pickle=False),
        dtype=np.float64,
    ).ravel()
    hf_rms_file = assets.hf_rms_path or (work / "hf_rms_10ms.npy")
    hf_rms = np.asarray(
        np.load(hf_rms_file, allow_pickle=False),
        dtype=np.float64,
    ).ravel()

    try:
        transcription = transcribe_audio_batched(
            audio,
            rms,
            language=language,
            model_size=model_size,
            glossary=glossary_terms,
            topic=topic,
            initial_prompt=resolved_prompt,
            vad_threshold=vad_threshold,
            non_speech_min_sec=non_speech_min_sec,
            non_speech_min_db=non_speech_min_db,
        )
    finally:
        unload_asr_models()
    try:
        aligned_words, aligner_error = align_words_global(
            transcription.words,
            audio,
            work_dir=work,
            language=language,
        )
    finally:
        unload_aligner_models()
    if aligner_error:
        return {
            "ok": False,
            "tool": "cut_analyze",
            "error_code": "aligner_unavailable",
            "error": aligner_error,
            "fix_hint": _FIX_HINTS["aligner_unavailable"],
            "work_dir": str(work),
        }

    graph = build_word_graph(
        aligned_words,
        transcription.non_speech_spans,
        rms,
        hf_rms,
        vad_probs_10ms=getattr(transcription, "vad_probs_10ms", None),
        media_samples=max(1, int(info.duration_samples)),
        hotwords=hotwords_used,
        av_start_offset_sec=_av_start_offset_sec(info),
    )
    aligner.write_compat_aligned_words(
        work / "aligned_words.json",
        graph.words,
    )
    clips_payload = [
        clip.model_dump(mode="json") for clip in graph.clips
    ]
    speech_count = sum(
        clip.kind == "speech" for clip in graph.clips
    )
    non_speech_count = len(graph.clips) - speech_count
    editorial_counts = _editorial_counts_from_clips(clips_payload)
    transcript = {
        "version": "3.3",
        "clips": clips_payload,
        "clip_count": len(graph.clips),
        "speech_clip_count": speech_count,
        "non_speech_clip_count": non_speech_count,
        "language": transcription.language,
        "language_probability": transcription.language_probability,
        "duration_sec": transcription.duration_sec,
        "model_size": transcription.model_size,
        "model_used": transcription.model_size,
        "device": transcription.device_used,
        "device_used": transcription.device_used,
        "device_requested": transcription.device_requested,
        "cuda_fallback_reason": transcription.cuda_fallback_reason,
        "compute_type": transcription.compute_type,
        "asr_backend": asr_backend,
        "min_silence_ms": min_silence_ms,
        "silence_threshold_db": silence_threshold_db,
        "non_speech_min_sec": non_speech_min_sec,
        "non_speech_min_db": non_speech_min_db,
        "vad_threshold": vad_threshold,
        "editorial_counts": editorial_counts,
        "hotwords_used": hotwords_used,
        "initial_prompt": resolved_prompt,
        "initial_prompt_used": resolved_prompt,
        "prompt_sha256": prompt_sha256,
        "norm_version": NORM_VERSION,
        "input_lufs": assets.input_lufs,
        "applied_gain_db": assets.applied_gain_db,
        "output_lufs": assets.output_lufs,
        "aligner_error": None,
        "word_graph_path": str(work / "word_graph.json"),
    }
    _write_json_atomic(work / "word_graph.json", graph.model_dump(mode="json"))
    _write_json_atomic(work / "transcript.json", transcript)
    _write_json_atomic(
        work / "clips.json",
        {"version": "3.3", "clips": clips_payload},
    )
    _reset_read_state(work, transcript)
    _emit_progress(work, "analyze", 3, 3, progress_cb)
    task_progress.update(3, "analyze")

    analysis_payload: dict[str, object] = {}
    if assets.analysis_json.is_file():
        try:
            loaded = json.loads(
                assets.analysis_json.read_text(encoding="utf-8-sig")
            )
            if isinstance(loaded, dict):
                analysis_payload = loaded
        except (OSError, json.JSONDecodeError):
            analysis_payload = {}
    analysis_payload.update(
        {
            "version": __version__,
            "model_size": transcription.model_size,
            "model_used": transcription.model_size,
            "device_used": transcription.device_used,
            "device_requested": transcription.device_requested,
            "cuda_fallback_reason": transcription.cuda_fallback_reason,
            "compute_type": transcription.compute_type,
            "clip_count": len(graph.clips),
            "speech_clip_count": speech_count,
            "non_speech_clip_count": non_speech_count,
            "language": transcription.language,
            "language_probability": transcription.language_probability,
            "editorial_counts": editorial_counts,
            "min_silence_ms": min_silence_ms,
            "silence_threshold_db": silence_threshold_db,
            "non_speech_min_sec": non_speech_min_sec,
            "non_speech_min_db": non_speech_min_db,
            "vad_threshold": vad_threshold,
            "asr_backend": asr_backend,
            "aligner_backend": aligner.ALIGNER_BACKEND,
            "aligned_word_count": len(aligned_words),
            "hotwords_used": hotwords_used,
            "initial_prompt": resolved_prompt,
            "initial_prompt_used": resolved_prompt,
            "prompt_sha256": prompt_sha256,
            "norm_version": NORM_VERSION,
            "input_lufs": assets.input_lufs,
            "applied_gain_db": assets.applied_gain_db,
            "output_lufs": assets.output_lufs,
            "cache_hit": False,
            "transcript_path": str(work / "transcript.json"),
            "clips_path": str(work / "clips.json"),
            "word_graph_path": str(work / "word_graph.json"),
            "manifest_path": str(work / "manifest.json"),
        }
    )
    _write_json_atomic(assets.analysis_json, analysis_payload)
    _write_json_atomic(work / "analysis_cache.json", analysis_payload)

    stat = video.stat()
    manifest = {
        "version": __version__,
        "source_path": str(video),
        "source_mtime_ns": stat.st_mtime_ns,
        "source_size": stat.st_size,
        "language": language,
        "model_size": model_size,
        "model_used": transcription.model_size,
        "device": transcription.device_used,
        "device_used": transcription.device_used,
        "device_requested": transcription.device_requested,
        "cuda_fallback_reason": transcription.cuda_fallback_reason,
        "compute_type": transcription.compute_type,
        "analysis_json": str(assets.analysis_json),
        "min_silence_ms": min_silence_ms,
        "silence_threshold_db": silence_threshold_db,
        "non_speech_min_sec": non_speech_min_sec,
        "non_speech_min_db": non_speech_min_db,
        "vad_threshold": vad_threshold,
        "asr_backend": asr_backend,
        "aligner_backend": aligner.ALIGNER_BACKEND,
        "hotwords_used": hotwords_used,
        "initial_prompt": resolved_prompt,
        "initial_prompt_used": resolved_prompt,
        "prompt_sha256": prompt_sha256,
        "norm_version": NORM_VERSION,
        "input_lufs": assets.input_lufs,
        "applied_gain_db": assets.applied_gain_db,
        "output_lufs": assets.output_lufs,
        "clip_count": len(graph.clips),
        "speech_clip_count": speech_count,
        "non_speech_clip_count": non_speech_count,
        "editorial_counts": editorial_counts,
        "glossary": glossary_terms,
        "channel_profile": channel_profile,
        "audio_only": audio_only_input,
        "word_graph_path": str(work / "word_graph.json"),
        "hf_rms_path": str(hf_rms_file),
    }
    _write_json_atomic(work / "manifest.json", manifest)
    _mirror_cut_cache_to_shared(
        work,
        video,
        language=language,
        model_size=model_size,
        asr_backend=asr_backend,
    )
    payload: dict[str, object] = {
        "ok": True,
        "reused_from_shared_cache": False,
        "cached": False,
        "post_glossary_candidates": (
            extract_post_transcript_glossary_candidates(
                clips_payload,
                glossary_terms,
            )
        ),
        "work_dir": str(work),
        "analysis_json": str(assets.analysis_json),
        "clips_path": str(work / "clips.json"),
        "word_graph_path": str(work / "word_graph.json"),
        "transcript_path": str(work / "transcript.json"),
        "duration_sec": info.duration_sec,
        "clip_count": len(graph.clips),
        "speech_clip_count": speech_count,
        "non_speech_clip_count": non_speech_count,
        "model_size": transcription.model_size,
        "model_used": transcription.model_size,
        "device": transcription.device_used,
        "device_used": transcription.device_used,
        "device_requested": transcription.device_requested,
        "cuda_fallback_reason": transcription.cuda_fallback_reason,
        "compute_type": transcription.compute_type,
        "language": transcription.language,
        "language_probability": transcription.language_probability,
        "asr_backend": asr_backend,
        "min_silence_ms": min_silence_ms,
        "silence_threshold_db": silence_threshold_db,
        "non_speech_min_sec": non_speech_min_sec,
        "non_speech_min_db": non_speech_min_db,
        "vad_threshold": vad_threshold,
        "editorial_counts": editorial_counts,
        "hotwords_used": hotwords_used,
        "initial_prompt": resolved_prompt,
        "initial_prompt_used": resolved_prompt,
        "prompt_sha256": prompt_sha256,
        "norm_version": NORM_VERSION,
        "input_lufs": assets.input_lufs,
        "applied_gain_db": assets.applied_gain_db,
        "output_lufs": assets.output_lufs,
        "aligner_error": None,
    }
    warning = _vfr_warning_for(bool(info.is_vfr))
    if warning:
        payload["vfr_warning"] = warning
    return payload

def _reuse_or_status_impl(
    video_path: str,
    output_dir: str = "",
    channel_profile: str = "",
    aggressiveness: str = "",
    cut_mode: str = "",
) -> dict[str, object]:
    """Report shared-cache status; optionally clone a verified base."""
    video = Path(video_path).expanduser().resolve()
    if not video.is_file():
        raise FileNotFoundError(f"video not found: {video}")
    fingerprint = compute_video_fingerprint(video)
    cache_dir = resolve_video_cache_dir(video)
    if is_shared_cache_disabled():
        return {
            "ok": False,
            "hit": False,
            "reason": "shared_cache_disabled",
            "cache_dir": str(cache_dir),
            "video_fingerprint": fingerprint,
            "bases": [],
        }
    index = read_video_cache_index(cache_dir)
    bases = index.get("bases") if isinstance(index, dict) else []
    if not isinstance(bases, list):
        bases = []
    def _entry_matches(entry: object) -> bool:
        if not isinstance(entry, dict):
            return False
        if entry.get("video_fingerprint") != fingerprint:
            return False
        if aggressiveness and entry.get("aggressiveness") != aggressiveness:
            return False
        if cut_mode and entry.get("cut_mode") != cut_mode:
            return False
        return entry.get("verify_passed") is True

    hit = any(_entry_matches(entry) for entry in bases)
    available_bases = [
        {
            "aggressiveness": str(entry.get("aggressiveness") or ""),
            "cut_mode": str(entry.get("cut_mode") or ""),
            "verify_passed": entry.get("verify_passed") is True,
        }
        for entry in bases
        if isinstance(entry, dict)
        and entry.get("video_fingerprint") == fingerprint
    ]
    payload: dict[str, object] = {
        "ok": True,
        "video_fingerprint": fingerprint,
        "cache_dir": str(cache_dir),
        "bases": bases,
        "available_bases": available_bases,
        "hit": hit,
    }
    if output_dir:
        cloned = clone_cached_base_job(
            video,
            Path(output_dir),
            channel_profile=channel_profile or "default",
            aggressiveness=aggressiveness or None,
            cut_mode=cut_mode or None,
        )
        payload["clone"] = cloned
        payload["hit"] = bool(cloned.get("hit"))
        payload["job_state_path"] = str(
            cloned.get("job_state_path") or ""
        )
    return payload


def _word_id_lookup_for_work(work: Path) -> dict[tuple[int, int], int]:
    graph = _load_work_graph(work)
    if graph is None:
        return {}
    return {
        (node.clip_id, node.index_in_clip): node.word_id
        for node in graph.words
    }


def _resolve_word_id_and_index(
    word: dict[str, object],
    position: int,
    clip_id: int | None,
    word_id_lookup: dict[tuple[int, int], int] | None,
) -> tuple[int, int]:
    raw_index = word.get("index", position)
    if isinstance(raw_index, bool) or not isinstance(raw_index, int):
        word_index = position
    else:
        word_index = raw_index
    raw_word_id = word.get("word_id")
    if isinstance(raw_word_id, int) and not isinstance(raw_word_id, bool):
        word_id = raw_word_id
    elif (
        word_id_lookup is not None
        and clip_id is not None
        and (clip_id, word_index) in word_id_lookup
    ):
        word_id = word_id_lookup[(clip_id, word_index)]
    else:
        word_id = word_index
    return word_id, word_index


def _compact_clip_words(
    clip: dict[str, object],
    word_id_lookup: dict[tuple[int, int], int] | None = None,
) -> list[dict[str, object]]:
    words = clip.get("words", [])
    if not isinstance(words, list):
        return []
    clip_id_raw = clip.get("clip_id")
    clip_id = (
        int(clip_id_raw)
        if isinstance(clip_id_raw, int) and not isinstance(clip_id_raw, bool)
        else None
    )
    compact: list[dict[str, object]] = []
    for index, word in enumerate(words):
        if not isinstance(word, dict):
            continue
        word_id, word_index = _resolve_word_id_and_index(
            word,
            index,
            clip_id,
            word_id_lookup,
        )
        compact.append(
            {
                "word_id": word_id,
                "index": word_index,
                "word": word.get("text", ""),
                "start_sec": int(word.get("start_sample", 0)) / SAMPLE_RATE,
                "end_sec": int(word.get("end_sample", 0)) / SAMPLE_RATE,
            }
        )
    return compact


_NUMBERED_WORD_FLAGS = frozenset(
    {"INTERNAL_RESTART", "INTERNAL_STUTTER", "RETAKE_CANDIDATE"}
)
_NUMBERED_WORDS_MAX = 80
_COMPACT_TRANSCRIPT_MAX_CLIPS = 2000


def _word_ids_text(
    clip: dict[str, object],
    word_id_lookup: dict[tuple[int, int], int] | None,
) -> str:
    words = clip.get("words", [])
    if not isinstance(words, list):
        return ""
    clip_id_raw = clip.get("clip_id")
    clip_id = (
        int(clip_id_raw)
        if isinstance(clip_id_raw, int) and not isinstance(clip_id_raw, bool)
        else None
    )
    entries: list[str] = []
    for position, word in enumerate(words):
        if not isinstance(word, dict):
            continue
        text = str(word.get("text", "")).strip()
        if not text:
            continue
        word_id, _ = _resolve_word_id_and_index(
            word,
            position,
            clip_id,
            word_id_lookup,
        )
        entries.append(f"{word_id}:{text}")
        if len(entries) >= _NUMBERED_WORDS_MAX:
            break
    return " ".join(entries)


def _compact_transcript_clip(
    clip: dict[str, object],
    word_id_lookup: dict[tuple[int, int], int] | None = None,
) -> dict[str, object]:
    flags = clip.get("flags", [])
    if not isinstance(flags, list):
        flags = []
    start_sample = int(clip.get("start_sample", 0))
    end_sample = int(clip.get("end_sample", start_sample))
    clip_id_raw = clip.get("clip_id")
    clip_id = (
        int(clip_id_raw)
        if isinstance(clip_id_raw, int) and not isinstance(clip_id_raw, bool)
        else None
    )
    words = clip.get("words", [])
    clip_word_ids: list[int] = []
    if isinstance(words, list):
        for position, word in enumerate(words):
            if not isinstance(word, dict):
                continue
            word_id, _ = _resolve_word_id_and_index(
                word,
                position,
                clip_id,
                word_id_lookup,
            )
            clip_word_ids.append(word_id)
    item: dict[str, object] = {
        "id": clip.get("clip_id"),
        "t0": round(start_sample / SAMPLE_RATE, 3),
        "t1": round(end_sample / SAMPLE_RATE, 3),
        "w0": clip_word_ids[0] if clip_word_ids else None,
        "w1": clip_word_ids[-1] if clip_word_ids else None,
        "text": str(clip.get("text", "") or ""),
        "flags": flags,
        "rg": clip.get("retake_group"),
    }
    if flags:
        numbered = _numbered_words(clip)
        if numbered:
            item["numbered_words"] = numbered
        item["word_ids_text"] = _word_ids_text(clip, word_id_lookup)
    return item


def _numbered_words(clip: dict[str, object]) -> str:
    words = clip.get("words", [])
    if not isinstance(words, list):
        return ""
    parts: list[str] = []
    for position, word in enumerate(words):
        if not isinstance(word, dict):
            continue
        text = str(word.get("text", "")).strip()
        if not text:
            continue
        index = word.get("index", position)
        if isinstance(index, bool) or not isinstance(index, int):
            index = position
        parts.append(f"{index}:{text}")
        if len(parts) >= _NUMBERED_WORDS_MAX:
            break
    return " ".join(parts)


def _transcript_impl(
    work_dir: str,
    offset: int,
    limit: int,
    include_words: bool = False,
    overlap: int | None = None,
    only_flagged: bool = False,
    compact: bool = False,
) -> dict[str, object]:
    if offset < 0:
        raise ValueError("offset must be >= 0")
    if not 1 <= limit <= 1000:
        raise ValueError("limit must be in 1..1000")
    if overlap is None:
        overlap = min(5, max(0, limit - 1))
    if overlap < 0 or overlap >= limit:
        raise ValueError("overlap must be >= 0 and < limit")
    work = Path(work_dir).resolve()
    transcript = _load_transcript(work)
    clips_payload = transcript.get("clips")
    word_id_lookup = (
        _word_id_lookup_for_work(work) if include_words or compact else None
    )
    if isinstance(clips_payload, list):
        total = len(clips_payload)
        if only_flagged:
            source_clips = [
                clip
                for clip in clips_payload
                if isinstance(clip, dict)
                and isinstance(clip.get("flags"), list)
                and bool(clip.get("flags"))
            ]
        else:
            source_clips = list(clips_payload)
        if compact:
            selected = source_clips[:_COMPACT_TRANSCRIPT_MAX_CLIPS]
            compact_all: list[dict[str, object]] = []
            filler_count = 0
            for clip in selected:
                if not isinstance(clip, dict):
                    continue
                flags = clip.get("flags", [])
                if isinstance(flags, list) and "FILLER" in flags:
                    filler_count += 1
                compact_all.append(
                    _compact_transcript_clip(clip, word_id_lookup)
                )
            all_ids = _clip_ids_from_transcript(transcript)
            if only_flagged:
                _state = _read_state(work)
                _sha = _transcript_sha256(work)
                if (
                    _state is None
                    or _state.get("analysis_sha256") != _sha
                    or _state.get("total_clips") != len(all_ids)
                ):
                    _read_ids: set[int] = set()
                else:
                    _read_ids = _state_read_ids(_state) & all_ids
                read_progress = {
                    "read": len(_read_ids),
                    "total": len(all_ids),
                    "complete": _read_ids == all_ids and bool(all_ids),
                }
            else:
                read_progress = _record_read_state(
                    work,
                    transcript,
                    sorted(all_ids),
                    None,
                )
            next_step = None
            if filler_count:
                next_step = (
                    f"Encontrados {filler_count} clipes [FILLER]. Por padrao "
                    "MANTENHA-OS; pergunte antes de descartar."
                )
            payload: dict[str, object] = {
                "ok": True,
                "compact": True,
                "time_unit": "seconds",
                "sample_rate": SAMPLE_RATE,
                "clips": compact_all,
                "total": len(clips_payload),
                "offset": 0,
                "limit": _COMPACT_TRANSCRIPT_MAX_CLIPS,
                "next_offset": None,
                "filler_count": filler_count,
                "read_progress": read_progress,
                "next_step": next_step,
                "editorial_counts": transcript.get("editorial_counts", {}),
                "hotwords_used": transcript.get("hotwords_used"),
            }
            if only_flagged:
                payload["filtered_only_flagged"] = True
                payload["total_flagged"] = len(source_clips)
            return payload
        page = source_clips[offset : offset + limit]
        next_offset = (
            max(offset + 1, offset + limit - overlap)
            if offset + limit < len(source_clips)
            else None
        )
        compact_clips: list[dict[str, object]] = []
        filler_count = 0
        for clip in page:
            if not isinstance(clip, dict):
                continue
            flags = clip.get("flags", [])
            if not isinstance(flags, list):
                flags = []
            if "FILLER" in flags:
                filler_count += 1
            start_sample = int(clip.get("start_sample", 0))
            end_sample = int(clip.get("end_sample", start_sample))
            words = clip.get("words", [])
            if not isinstance(words, list):
                words = []
            compact_clip: dict[str, object] = {
                "clip_id": clip.get("clip_id"),
                "kind": clip.get("kind", "speech"),
                "start_sec": round(start_sample / SAMPLE_RATE, 3),
                "end_sec": round(end_sample / SAMPLE_RATE, 3),
                "duration_sec": round(
                    (end_sample - start_sample) / SAMPLE_RATE, 3
                ),
                "text": clip.get("text", ""),
                "flags": flags,
                "retake_group": clip.get("retake_group"),
                "word_count": len(words),
            }
            if include_words:
                compact_clip["words"] = _compact_clip_words(clip, word_id_lookup)
            elif words and (
                only_flagged
                or any(
                    flag in _NUMBERED_WORD_FLAGS for flag in flags
                )
            ):
                numbered = _numbered_words(clip)
                if numbered:
                    compact_clip["numbered_words"] = numbered
            compact_clips.append(compact_clip)
        next_step = None
        if filler_count:
            next_step = (
                f"Encontrados {filler_count} clipes [FILLER]. Por padrao "
                "MANTENHA-OS; pergunte antes de descartar."
            )
        page_ids = [
            int(item["clip_id"])
            for item in compact_clips
            if isinstance(item.get("clip_id"), int)
            and not isinstance(item.get("clip_id"), bool)
        ]
        if only_flagged:
            # Filtered review reads must never advance the
            # require_full_read gate: report current progress
            # without recording anything.
            _all_ids = _clip_ids_from_transcript(transcript)
            _state = _read_state(work)
            _sha = _transcript_sha256(work)
            if (
                _state is None
                or _state.get("analysis_sha256") != _sha
                or _state.get("total_clips") != len(_all_ids)
            ):
                _read_ids: set[int] = set()
            else:
                _read_ids = _state_read_ids(_state) & _all_ids
            read_progress = {
                "read": len(_read_ids),
                "total": len(_all_ids),
                "complete": _read_ids == _all_ids
                and next_offset is None
                and not only_flagged,
            }
            if _read_ids == _all_ids and _all_ids:
                read_progress["complete"] = True
        else:
            read_progress = _record_read_state(
                work, transcript, page_ids, next_offset
            )
        payload: dict[str, object] = {
            "ok": True,
            "time_unit": "seconds",
            "sample_rate": SAMPLE_RATE,
            "clips": compact_clips,
            "total": total,
            "offset": offset,
            "limit": limit,
            "next_offset": next_offset,
            "filler_count": filler_count,
            "read_progress": read_progress,
            "next_step": next_step,
        }
        if only_flagged:
            payload["filtered_only_flagged"] = True
            payload["total_flagged"] = len(source_clips)
        if offset == 0:
            payload["editorial_counts"] = transcript.get(
                "editorial_counts", {}
            )
            payload["hotwords_used"] = transcript.get("hotwords_used")
        return payload

    raise planner.PlannerError(
        "transcript.json v3.3 requires clips; "
        "rerun cut_analyze with force=True"
    )


def _validate_trim_word_proofs(trims: Sequence[ClipTrim]) -> None:
    for trim in trims:
        if (
            trim.trim_start_at_word_index is not None
            and not trim.expected_start_word
        ):
            raise ValueError(
                "trim_clips require expected_start_word when "
                "trim_start_at_word_index is set; read "
                "cut_transcript(include_words=True) before trimming"
            )
        if (
            trim.trim_end_before_word_index is not None
            and not trim.expected_end_before_word
        ):
            raise ValueError(
                "trim_clips require expected_end_before_word when "
                "trim_end_before_word_index is set; read "
                "cut_transcript(include_words=True) before trimming"
            )
        for excision in trim.excise_ranges:
            if not excision.expected_start_word:
                raise ValueError(
                    "trim_clips excise_ranges require "
                    "expected_start_word; read "
                    "cut_transcript(include_words=True) before trimming"
                )
            if not excision.expected_end_before_word:
                raise ValueError(
                    "trim_clips excise_ranges require "
                    "expected_end_before_word; read "
                    "cut_transcript(include_words=True) before trimming"
                )


def _split_verify_repetitions(
    plan: CutPlan,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    summary = plan.verify_summary
    if summary is None:
        return [], []
    confirmed_ids = set(plan.confirm_verify_clip_ids)
    pending: list[dict[str, object]] = []
    confirmed: list[dict[str, object]] = []
    for item in summary.heard_repetitions:
        if (
            item.get("autocorrection") is True
            and item.get("discard_range_suggestion")
        ):
            pending.append(item)
            continue
        clip_ids = item.get("clip_ids")
        if not isinstance(clip_ids, list):
            clip_ids = []
        if any(clip_id in confirmed_ids for clip_id in clip_ids):
            confirmed.append(item)
        else:
            pending.append(item)
    return pending, confirmed


def _unconfirmed_verify_repetitions(
    plan: CutPlan,
) -> list[dict[str, object]]:
    pending, _confirmed = _split_verify_repetitions(plan)
    return pending


def _verify_passed(plan: CutPlan) -> bool:
    summary = plan.verify_summary
    if (
        summary is None
        or summary.plan_signature != verify.compute_plan_signature(plan)
    ):
        return False
    if summary.dead_silences_count or summary.dead_silences:
        return False
    return not _unconfirmed_verify_repetitions(plan)


def _verify_gate_payload(plan: CutPlan) -> dict[str, object] | None:
    summary = plan.verify_summary
    if (
        summary is None
        or summary.plan_signature != verify.compute_plan_signature(plan)
    ):
        return {
            "ok": False,
            "error_code": "verify_not_run",
            "fix_hint": _FIX_HINTS["verify_not_run"],
        }
    pending_repetitions = _unconfirmed_verify_repetitions(plan)
    if summary.dead_silences_count or summary.dead_silences:
        pending_dead = list(summary.dead_silences)
    else:
        pending_dead = []
    if pending_dead or pending_repetitions:
        return {
            "ok": False,
            "error_code": "verify_issues_pending",
            "pending_dead_silences": pending_dead,
            "pending_heard_repetitions": pending_repetitions,
            "fix_hint": _FIX_HINTS["verify_issues_pending"],
        }
    return None


def _sanitize_trim_dict(item: dict[str, object]) -> dict[str, object]:
    """Drop informative-only keys ClipTrim forbids (extra="forbid")."""
    cleaned = dict(item)
    cleaned.pop("prefer_trim_tail", None)
    return cleaned


def _plan_impl_core(
    work_dir: str,
    aggressiveness: Aggressiveness,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
    max_pause_ms: int | None,
    min_silence_ms: int | None,
    pad_before_ms: int | None,
    pad_after_ms: int | None,
    auto_drop_hallucinations: bool,
    auto_drop_retakes: bool,
    dry_run: bool,
    discard_ranges: list[dict[str, object]] | None = None,
    discard_clip_ids: list[int] | None = None,
    discard_word_ids: list[int] | None = None,
    add_discard_word_ids: list[int] | None = None,
    remove_discard_word_ids: list[int] | None = None,
    confirm_keep_clip_ids: list[int] | None = None,
    update_mode: Literal["replace", "merge"] = "replace",
    add_discard_clip_ids: list[int] | None = None,
    remove_discard_clip_ids: list[int] | None = None,
    add_confirm_keep_clip_ids: list[int] | None = None,
    require_full_read: bool = False,
    trim_clips: list[dict[str, object]] | None = None,
    add_trim_clips: list[dict[str, object]] | None = None,
    remove_trim_clip_ids: list[int] | None = None,
    confirm_drop_clip_ids: list[int] | None = None,
    add_confirm_drop_clip_ids: list[int] | None = None,
    confirm_verify_clip_ids: list[int] | None = None,
    add_confirm_verify_clip_ids: list[int] | None = None,
    inspect_long_gaps: bool = True,
    require_trim_words: bool = False,
    verify_audio: bool = False,
    verify_model_factory: Callable[..., object] | None = None,
    align_scope: Literal["trimmed", "all_kept"] = "trimmed",
    auto_apply_safe_actions: bool = False,
    force_verify: bool = False,
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    full_verify: bool = False,
    crossfade_ms: int | None = None,
) -> dict[str, object]:
    del align_scope
    if update_mode == "merge" and confirm_verify_clip_ids:
        # Merge mode unions confirmations: treat the non-add fields
        # as additions instead of rejecting them (discard/trim/drop
        # still require the add_* params in merge mode).
        add_confirm_verify_clip_ids = [
            *(add_confirm_verify_clip_ids or []),
            *confirm_verify_clip_ids,
        ]
        confirm_verify_clip_ids = None
    if update_mode == "merge" and confirm_keep_clip_ids:
        add_confirm_keep_clip_ids = [
            *(add_confirm_keep_clip_ids or []),
            *confirm_keep_clip_ids,
        ]
        confirm_keep_clip_ids = None
    if update_mode == "merge" and any(
        [
            discard_clip_ids,
            discard_word_ids,
            trim_clips,
            confirm_drop_clip_ids,
        ]
    ):
        raise ValueError(
            "merge_mode_requires_add_params: use add_trim_clips/"
            "add_discard_clip_ids/add_discard_word_ids/add_confirm_* "
            "with update_mode='merge' or switch to update_mode='replace'."
        )
    work = Path(work_dir).resolve()
    _previous_trim_ids: set[int] = set()
    _previous_plan_for_guard: CutPlan | None = None
    if update_mode == "replace":
        _previous_plan_path = work / "cut_plan.json"
        if _previous_plan_path.is_file():
            try:
                _previous_plan = CutPlan.model_validate_json(
                    _previous_plan_path.read_text(
                        encoding="utf-8-sig"
                    )
                )
                _previous_plan_for_guard = _previous_plan
                _previous_trim_ids = {
                    trim.clip_id
                    for trim in _previous_plan.applied_trims
                }
            except (OSError, ValueError):
                _previous_trim_ids = set()
                _previous_plan_for_guard = None
    verify_progress: TaskProgress | None = (
        TaskProgress(work, "verify", 2) if verify_audio else None
    )
    if verify_progress is not None:
        verify_progress.update(0, "verify")
    if require_full_read and not dry_run:
        blocked = _incomplete_read_payload(work)
        if blocked is not None:
            blocked["protocol_version"] = "2.0"
            return blocked
    ranges = (
        None
        if discard_ranges is None
        else [DiscardRange.model_validate(item) for item in discard_ranges]
    )
    trim_models = (
        None
        if trim_clips is None
        else [
            ClipTrim.model_validate(_sanitize_trim_dict(item))
            for item in trim_clips
        ]
    )
    add_trim_models = [
        ClipTrim.model_validate(_sanitize_trim_dict(item))
        for item in (add_trim_clips or [])
    ]
    if require_trim_words:
        _validate_trim_word_proofs(
            [*(trim_models or []), *add_trim_models]
        )
    plan = planner.build_cut_plan(
        work,
        discard_ranges=ranges,
        aggressiveness=aggressiveness,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        word_gap_ms=word_gap_ms,
        sentence_gap_ms=sentence_gap_ms,
        min_cut_silence_ms=min_cut_silence_ms,
        edge_guard_ms=edge_guard_ms,
        max_pause_ms=max_pause_ms,
        min_silence_ms=min_silence_ms,
        pad_before_ms=pad_before_ms,
        pad_after_ms=pad_after_ms,
        auto_drop_hallucinations=auto_drop_hallucinations,
        auto_drop_retakes=auto_drop_retakes,
        discard_clip_ids=discard_clip_ids,
        discard_word_ids=discard_word_ids,
        confirm_keep_clip_ids=confirm_keep_clip_ids,
        update_mode=update_mode,
        add_discard_clip_ids=add_discard_clip_ids or [],
        remove_discard_clip_ids=remove_discard_clip_ids or [],
        add_discard_word_ids=add_discard_word_ids or [],
        remove_discard_word_ids=remove_discard_word_ids or [],
        add_confirm_keep_clip_ids=add_confirm_keep_clip_ids or [],
        confirm_drop_clip_ids=confirm_drop_clip_ids,
        add_confirm_drop_clip_ids=add_confirm_drop_clip_ids or [],
        confirm_verify_clip_ids=confirm_verify_clip_ids,
        add_confirm_verify_clip_ids=add_confirm_verify_clip_ids or [],
        inspect_long_gaps=inspect_long_gaps,
        dry_run=dry_run,
        trim_clips=trim_models,
        add_trim_clips=add_trim_models,
        remove_trim_clip_ids=remove_trim_clip_ids or [],
        verify_audio=verify_audio,
        verify_model_factory=verify_model_factory,
        auto_apply_safe_actions=auto_apply_safe_actions,
        force_verify=force_verify,
        full_verify=full_verify,
    )
    if crossfade_ms is not None:
        if not 0 <= int(crossfade_ms) <= 50:
            raise ValueError("crossfade_ms must be in 0..50")
        updated_spacing = plan.spacing.model_copy(
            update={"crossfade_ms": int(crossfade_ms)}
        )
        if updated_spacing != plan.spacing:
            plan = plan.model_copy(update={"spacing": updated_spacing})
            if not dry_run:
                _write_json_atomic(
                    work / "cut_plan.json",
                    plan.model_dump(mode="json"),
                )
                write_text_atomic(
                    work / "cut_audit.md",
                    reports._render_audit(plan),
                )
    if verify_progress is not None and not dry_run:
        verify_progress.done("ok")
    auto_apply_replaced_saved_plan = False
    auto_apply_replaced_fix_hint = ""
    if (
        auto_apply_safe_actions
        and update_mode == "replace"
        and (bool(discard_clip_ids) or bool(trim_clips))
        and _previous_plan_for_guard is not None
        and (
            _previous_plan_for_guard.applied_trims
            or _previous_plan_for_guard.dropped_clip_ids
        )
    ):
        previous_trims = [
            trim.model_dump(mode="json")
            for trim in _previous_plan_for_guard.applied_trims
        ]
        current_trims = [
            trim.model_dump(mode="json") for trim in plan.applied_trims
        ]
        previous_drops = sorted(
            _previous_plan_for_guard.dropped_clip_ids
        )
        current_drops = sorted(plan.dropped_clip_ids)
        if previous_trims != current_trims or previous_drops != current_drops:
            auto_apply_replaced_saved_plan = True
            auto_apply_replaced_fix_hint = _FIX_HINTS[
                "auto_apply_replaced_saved_plan"
            ]
    next_steps: list[str] = []
    if not plan.repetition_gate_passed:
        next_steps.append(
            "Revise residual_repetitions e rode cut_plan novamente "
            "descartando os IDs repetidos, ajustando confirm_keep_clip_ids "
            "ou trim_clips antes do cut_export."
        )
    if plan.review_flags:
        next_steps.append(
            "Leia dropped_clips_diff.md e review_flags antes do export."
        )
    if plan.destructive_drop_warnings:
        next_steps.append(
            "Confirme os clipes únicos em confirm_drop_clip_ids ou "
            "restaure-os com remove_discard_clip_ids antes do cut_export."
        )
    if plan.broken_continuity_warnings:
        next_steps.append(
            "Leia ## Continuidade Suspeita no review_script.md."
        )
    if plan.destructive_drop_warnings:
        status = "needs_confirmation"
    elif plan.repetition_gate_passed and next_steps:
        status = "needs_review"
    elif plan.repetition_gate_passed:
        status = "ok"
    else:
        status = "needs_cleanup"
    pending_heard, confirmed_heard = _split_verify_repetitions(plan)
    blocking_reasons: list[str] = []
    if plan.aligner_error:
        blocking_reasons.append("aligner_error")
    if not plan.repetition_gate_passed:
        blocking_reasons.append("repetition_gate_failed")
    if plan.destructive_drop_warnings:
        blocking_reasons.append("destructive_drop_unconfirmed")
    if plan.verify_summary is not None and not _verify_passed(plan):
        blocking_reasons.append("verify_not_passed")
    advisory_warnings: list[str] = []
    if auto_apply_replaced_saved_plan:
        advisory_warnings.append("auto_apply_replaced_saved_plan")
        next_steps.append(auto_apply_replaced_fix_hint)
    if plan.broken_continuity_warnings:
        advisory_warnings.append("broken_continuity_warnings")
    if plan.review_flags:
        advisory_warnings.append("review_flags")
    if plan.risky_cuts:
        advisory_warnings.append("risky_cuts")
    unchecked_gaps_count = sum(
        1
        for gap in plan.long_silent_gaps
        if gap.visual_kind == "unchecked"
    )
    if unchecked_gaps_count:
        advisory_warnings.append("unchecked_long_silent_gaps")
    replace_dropped_previous_trims: list[int] = []
    replace_dropped_previous_trims_fix_hint = ""
    if update_mode == "replace" and _previous_trim_ids:
        replace_dropped_previous_trims = sorted(
            _previous_trim_ids
            - {trim.clip_id for trim in plan.applied_trims}
        )
        if replace_dropped_previous_trims:
            advisory_warnings.append(
                "replace_dropped_previous_trims"
            )
            replace_dropped_previous_trims_fix_hint = _FIX_HINTS[
                "replace_dropped_previous_trims"
            ]
            next_steps.append(
                replace_dropped_previous_trims_fix_hint
            )
    report_paths: dict[str, object] = {
        "plan_path": None if dry_run else str(work / "cut_plan.json"),
        "audit_path": None if dry_run else str(work / "cut_audit.md"),
        "review_script_path": (
            None if dry_run else str(work / "review_script.md")
        ),
        "csv_path": None if dry_run else str(work / "cut_plan.csv"),
        "dropped_clips_diff_path": (
            None if dry_run else str(work / "dropped_clips_diff.md")
        ),
        "edited_transcript_path": (
            str((work / "edited_transcript.json").resolve())
            if (work / "edited_transcript.json").is_file()
            else None
        ),
    }
    payload: dict[str, object] = {
        "ok": True,
        "protocol_version": "2.0",
        "spacing_applied": plan.spacing.model_dump(mode="json"),
        "dry_run": dry_run,
        "profile_used": plan.aggressiveness,
        "verify_summary": (
            plan.verify_summary.model_dump(mode="json")
            if plan.verify_summary is not None
            else None
        ),
        "verify_passed": _verify_passed(plan),
        "plan_path": None if dry_run else str(work / "cut_plan.json"),
        "audit_path": None if dry_run else str(work / "cut_audit.md"),
        "review_script_path": (
            None if dry_run else str(work / "review_script.md")
        ),
        "csv_path": None if dry_run else str(work / "cut_plan.csv"),
        "edited_transcript_path": (
            str((work / "edited_transcript.json").resolve())
            if (work / "edited_transcript.json").is_file()
            else None
        ),
        "segment_count": len(plan.segments),
        "edited_duration_sec": plan.edited_duration_sec,
        "expected_frames": plan.segments[-1].timeline_out_frame,
        "cut_mode": plan.cut_mode,
        "aggressiveness": plan.aggressiveness,
        "stats": plan.stats.model_dump(),
        "repetition_gate_passed": plan.repetition_gate_passed,
        "gate_evaluated": plan.aligner_error is None,
        "residual_repetitions": [
            item.model_dump(mode="json") for item in plan.residual_repetitions
        ],
        "dropped_clip_ids": plan.dropped_clip_ids,
        "dropped_word_ids": plan.dropped_word_ids,
        "aligned_clip_ids": plan.aligned_clip_ids,
        "aligner_error": plan.aligner_error,
        "confirmed_keep_clip_ids": plan.confirmed_keep_clip_ids,
        "confirm_drop_clip_ids": plan.confirm_drop_clip_ids,
        "confirm_verify_clip_ids": plan.confirm_verify_clip_ids,
        "destructive_drop_warnings": [
            item.model_dump(mode="json")
            for item in plan.destructive_drop_warnings
        ],
        "broken_continuity_warnings": [
            item.model_dump(mode="json")
            for item in plan.broken_continuity_warnings
        ],
        "review_flags": [
            item.model_dump(mode="json") for item in plan.review_flags
        ],
        "dropped_clips_diff_path": (
            None
            if dry_run
            else str(work / "dropped_clips_diff.md")
        ),
        "risky_cuts_count": len(plan.risky_cuts),
        "risky_cuts": [
            item.model_dump(mode="json") for item in plan.risky_cuts
        ],
        "applied_trims": [
            item.model_dump(mode="json") for item in plan.applied_trims
        ],
        "replace_dropped_previous_trims": (
            replace_dropped_previous_trims
        ),
        "auto_apply_replaced_saved_plan": (
            auto_apply_replaced_saved_plan
        ),
        "reverted_trims": plan.reverted_trims,
        "long_silent_gaps": [
            item.model_dump(mode="json")
            for item in plan.long_silent_gaps
        ],
        "retake_issues_count": len(plan.residual_repetitions),
        "offset_status": plan.offset_status,
        "status": status,
        "next_step": " ".join(next_steps) if next_steps else None,
        "export_blocked": bool(blocking_reasons),
        "blocking_reasons": blocking_reasons,
        "advisory_warnings": advisory_warnings,
        "pending_heard_repetitions": pending_heard,
        "confirmed_heard_repetitions": confirmed_heard,
        "unchecked_gaps_count": unchecked_gaps_count,
        "report_paths": report_paths,
    }
    if auto_apply_replaced_fix_hint:
        payload["fix_hint"] = auto_apply_replaced_fix_hint
        payload[
            "auto_apply_replaced_saved_plan_fix_hint"
        ] = auto_apply_replaced_fix_hint
    if replace_dropped_previous_trims_fix_hint:
        payload[
            "replace_dropped_previous_trims_fix_hint"
        ] = replace_dropped_previous_trims_fix_hint
        if not auto_apply_replaced_fix_hint:
            payload["fix_hint"] = replace_dropped_previous_trims_fix_hint
    warning = _vfr_warning_for(bool(plan.media.is_vfr))
    if warning:
        payload["vfr_warning"] = warning
    return payload


_PLAN_RAISE_FRAGMENTS = (
    "trim_clips require expected_start_word",
    "trim_clips require expected_end_before_word",
    "trim_clips excise_ranges require expected_start_word",
    "trim_clips excise_ranges require expected_end_before_word",
    "analysis_16k.wav required for verify_audio=True",
)


@wraps(_plan_impl_core)
def _plan_impl(
    *args: Any,
    **kwargs: Any,
) -> dict[str, object]:
    try:
        return _plan_impl_core(*args, **kwargs)
    except (planner.PlannerError, ValidationError, ValueError) as exc:
        message = str(exc)
        if any(
            fragment in message for fragment in _PLAN_RAISE_FRAGMENTS
        ):
            raise
        return _plan_error_payload(exc)


def _review_suggested_action(
    flag: str,
    clip_id: int,
    word_ids: Sequence[int],
) -> dict[str, object]:
    if flag in {"HALLUCINATION", "ABORTED"}:
        return {"action": "drop_clip_ids", "clip_ids": [clip_id]}
    if flag in {"INTERNAL_STUTTER", "EMPTY_ASR_CHECK"}:
        return {"action": "drop_word_ids", "word_ids": list(word_ids)}
    if flag in {"RETAKE_CANDIDATE", "INTERNAL_RESTART"}:
        return {
            "action": "review_retake",
            "clip_ids": [clip_id],
            "word_ids": list(word_ids),
        }
    if flag == "FILLER":
        return {"action": "review_filler", "clip_ids": [clip_id]}
    return {
        "action": "review",
        "clip_ids": [clip_id],
        "word_ids": list(word_ids),
    }


def _review_impl(
    work_dir: str,
    include_clean_words: bool = False,
) -> dict[str, object]:
    """Protocol v2: one-call transcript review with global word IDs."""
    work = Path(work_dir).resolve()
    transcript = _load_transcript(work)
    graph = _load_work_graph(work)
    if graph is None:
        raise FileNotFoundError(
            f"word_graph.json not found in {work}; run cut_analyze first"
        )
    raw_clips = transcript.get("clips")
    if not isinstance(raw_clips, list):
        raise ValueError("transcript.json clips must be a list")
    graph_clips = {clip.clip_id: clip for clip in graph.clips}
    words_by_clip: dict[int, list[WordNode]] = {}
    for word in sorted(
        graph.words,
        key=lambda item: (item.clip_id, item.index_in_clip, item.word_id),
    ):
        words_by_clip.setdefault(word.clip_id, []).append(word)
    word_id_lookup = {
        (node.clip_id, node.index_in_clip): node.word_id
        for node in graph.words
    }
    clip_payloads: list[dict[str, object]] = []
    editorial_candidates: list[dict[str, object]] = []
    editorial_counts: dict[str, int] = {}
    for raw in raw_clips:
        if not isinstance(raw, dict):
            continue
        clip_id_raw = raw.get("clip_id")
        if isinstance(clip_id_raw, bool) or not isinstance(clip_id_raw, int):
            continue
        clip_id = clip_id_raw
        graph_clip = graph_clips.get(clip_id)
        kind = str(
            raw.get("kind")
            or (graph_clip.kind if graph_clip is not None else "speech")
        )
        raw_start = raw.get("start_sample")
        raw_end = raw.get("end_sample")
        start_sample = int(
            raw_start
            if isinstance(raw_start, int) and not isinstance(raw_start, bool)
            else (graph_clip.start_sample if graph_clip is not None else 0)
        )
        end_sample = int(
            raw_end
            if isinstance(raw_end, int) and not isinstance(raw_end, bool)
            else (graph_clip.end_sample if graph_clip is not None else start_sample)
        )
        clip_words = words_by_clip.get(clip_id, [])
        word_items: list[dict[str, object]] = []
        word_ids: list[int] = []
        if clip_words:
            for word in clip_words:
                word_ids.append(word.word_id)
                word_items.append(
                    {
                        "word_id": word.word_id,
                        "index": word.index_in_clip,
                        "word": word.text,
                        "start_sec": round(
                            word.acoustic_start_sample / SAMPLE_RATE,
                            3,
                        ),
                        "end_sec": round(
                            word.acoustic_end_sample / SAMPLE_RATE,
                            3,
                        ),
                        "flags": list(word.flags),
                    }
                )
        else:
            raw_words = raw.get("words")
            if isinstance(raw_words, list):
                for position, item in enumerate(raw_words):
                    if not isinstance(item, dict):
                        continue
                    word_id, word_index = _resolve_word_id_and_index(
                        item,
                        position,
                        clip_id,
                        word_id_lookup,
                    )
                    word_ids.append(word_id)
                    word_items.append(
                        {
                            "word_id": word_id,
                            "index": word_index,
                            "word": str(item.get("text", "")),
                            "start_sec": round(
                                int(item.get("start_sample", 0)) / SAMPLE_RATE,
                                3,
                            ),
                            "end_sec": round(
                                int(item.get("end_sample", 0)) / SAMPLE_RATE,
                                3,
                            ),
                            "flags": [],
                        }
                    )
        clip_flags: list[str] = []
        raw_flags = raw.get("flags")
        if isinstance(raw_flags, list):
            for flag in raw_flags:
                if (
                    isinstance(flag, str)
                    and flag
                    and flag not in clip_flags
                ):
                    clip_flags.append(flag)
        if graph_clip is not None:
            for flag in graph_clip.flags:
                if flag not in clip_flags:
                    clip_flags.append(flag)
        retake_group = raw.get("retake_group")
        if retake_group is None and graph_clip is not None:
            retake_group = graph_clip.retake_group
        text = str(
            raw.get("text")
            or (graph_clip.text if graph_clip is not None else "")
        )
        clip_payload: dict[str, object] = {
            "id": clip_id,
            "kind": kind,
            "t0": round(start_sample / SAMPLE_RATE, 3),
            "t1": round(end_sample / SAMPLE_RATE, 3),
            "w0": word_ids[0] if word_ids else None,
            "w1": word_ids[-1] if word_ids else None,
            "text": text,
            "flags": clip_flags,
            "rg": retake_group,
        }
        all_flags = list(dict.fromkeys(clip_flags))
        for item in word_items:
            item_flags = item.get("flags")
            if not isinstance(item_flags, list):
                continue
            for flag in item_flags:
                if isinstance(flag, str) and flag and flag not in all_flags:
                    all_flags.append(flag)
        if include_clean_words or all_flags:
            clip_payload["words"] = word_items
        clip_payloads.append(clip_payload)
        for flag in clip_flags:
            editorial_counts[flag] = editorial_counts.get(flag, 0) + 1
        for flag in all_flags:
            if flag == "NON_SPEECH_AUDIO":
                continue
            flagged_word_ids = [
                int(item["word_id"])
                for item in word_items
                if isinstance(item.get("flags"), list)
                and flag in item["flags"]
            ]
            if not flagged_word_ids:
                flagged_word_ids = list(word_ids)
            editorial_candidates.append(
                {
                    "kind": flag.lower(),
                    "clip_ids": [clip_id],
                    "word_ids": flagged_word_ids,
                    "snippet": text.strip(),
                    "suggested_action": _review_suggested_action(
                        flag,
                        clip_id,
                        flagged_word_ids,
                    ),
                }
            )
    all_ids = sorted(_clip_ids_from_transcript(transcript))
    read_progress = _record_read_state(work, transcript, all_ids, None)
    raw_duration = transcript.get("duration_sec")
    duration_sec = (
        float(raw_duration)
        if isinstance(raw_duration, (int, float))
        and not isinstance(raw_duration, bool)
        and float(raw_duration) > 0
        else graph.duration_samples / SAMPLE_RATE
    )
    return {
        "ok": True,
        "protocol_version": "2.0",
        "work_dir": str(work),
        "total_clips": len(clip_payloads),
        "total_words": len(graph.words),
        "duration_sec": duration_sec,
        "clips": clip_payloads,
        "editorial_candidates": editorial_candidates,
        "editorial_counts": editorial_counts,
        "read_progress": read_progress,
    }


def _apply_impl(
    work_dir: str,
    *,
    aggressiveness: Aggressiveness = "tight",
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    crossfade_ms: int | None = None,
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    drop_word_ids: list[int] | None = None,
    keep_word_ids: list[int] | None = None,
    drop_clip_ids: list[int] | None = None,
    keep_clip_ids: list[int] | None = None,
    confirm_drop_clip_ids: list[int] | None = None,
    confirm_verify_clip_ids: list[int] | None = None,
    trim_clips: list[dict[str, object]] | None = None,
    discard_ranges: list[dict[str, object]] | None = None,
    mode: Literal["merge", "replace"] = "merge",
    auto_clean: bool = True,
    verify: bool = True,
    full_verify: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Protocol v2: translate declarative IDs into ``_plan_impl``."""
    work = Path(work_dir).resolve()
    merge = mode == "merge"
    drop_words = [int(item) for item in (drop_word_ids or [])]
    keep_words = [int(item) for item in (keep_word_ids or [])]
    drop_clips = [int(item) for item in (drop_clip_ids or [])]
    keep_clips = [int(item) for item in (keep_clip_ids or [])]
    confirm_drops = [int(item) for item in (confirm_drop_clip_ids or [])]
    confirm_verifies = [
        int(item) for item in (confirm_verify_clip_ids or [])
    ]
    payload = _plan_impl(
        work_dir=str(work),
        aggressiveness=aggressiveness,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=True,
        max_pause_ms=None,
        min_silence_ms=None,
        pad_before_ms=None,
        pad_after_ms=None,
        auto_drop_hallucinations=True,
        auto_drop_retakes=False,
        dry_run=dry_run,
        discard_ranges=discard_ranges,
        discard_clip_ids=None if merge else (drop_clips or None),
        discard_word_ids=None if merge else (drop_words or None),
        add_discard_word_ids=drop_words if merge else None,
        remove_discard_word_ids=keep_words,
        confirm_keep_clip_ids=None,
        update_mode=mode,
        add_discard_clip_ids=drop_clips if merge else None,
        remove_discard_clip_ids=None,
        add_confirm_keep_clip_ids=keep_clips,
        require_full_read=not (work / "word_graph.json").is_file(),
        trim_clips=None if merge else trim_clips,
        add_trim_clips=trim_clips if merge else None,
        remove_trim_clip_ids=None,
        confirm_drop_clip_ids=None if merge else (confirm_drops or None),
        add_confirm_drop_clip_ids=confirm_drops if merge else None,
        confirm_verify_clip_ids=None if merge else (confirm_verifies or None),
        add_confirm_verify_clip_ids=confirm_verifies if merge else None,
        inspect_long_gaps=True,
        require_trim_words=True,
        verify_audio=verify,
        auto_apply_safe_actions=auto_clean,
        full_verify=full_verify,
        word_gap_ms=word_gap_ms,
        sentence_gap_ms=sentence_gap_ms,
        min_cut_silence_ms=min_cut_silence_ms,
        edge_guard_ms=edge_guard_ms,
        crossfade_ms=crossfade_ms,
    )
    payload.setdefault("protocol_version", "2.0")
    return payload


def _run_impl(
    video_path: str,
    work_dir: str = "",
    output_dir: str = "",
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    glossary: list[str] | None = None,
    topic: str = "",
    channel_profile: str = "",
    aggressiveness: Aggressiveness = "tight",
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    cut_mode: CutMode = "hard",
    targets: list[ExportTarget] | None = None,
    auto_clean: bool = True,
    verify: bool = True,
    full_verify: bool = False,
    force: bool = False,
) -> dict[str, object]:
    """Protocol v2: analyze -> plan -> optional export in one shot."""
    analyze = _analyze_impl(
        video_path,
        work_dir,
        language=language,
        model_size=model_size,
        force=force,
        glossary=glossary,
        topic=topic,
        channel_profile=channel_profile,
    )
    if analyze.get("ok") is not True:
        return {
            "ok": False,
            "protocol_version": "2.0",
            "status": "analyze_failed",
            "stage_stopped": "analyze",
            "error_code": analyze.get("error_code", "analysis_failed"),
            "error": analyze.get("error"),
            "fix_hint": analyze.get("fix_hint"),
            "work_dir": analyze.get("work_dir", work_dir),
            "analyze": analyze,
            "plan": None,
            "review": None,
            "export": None,
            "next_step": None,
        }
    actual_work = Path(str(analyze.get("work_dir") or work_dir)).resolve()
    transcript = _load_transcript(actual_work)
    _record_read_state(
        actual_work,
        transcript,
        sorted(_clip_ids_from_transcript(transcript)),
        None,
    )
    plan = _plan_impl(
        work_dir=str(actual_work),
        aggressiveness=aggressiveness,
        cut_mode=cut_mode,
        cut_offset_ms=120,
        handle_check=True,
        max_pause_ms=None,
        min_silence_ms=None,
        pad_before_ms=None,
        pad_after_ms=None,
        auto_drop_hallucinations=True,
        auto_drop_retakes=False,
        dry_run=False,
        require_full_read=False,
        auto_apply_safe_actions=auto_clean,
        verify_audio=verify,
        full_verify=full_verify,
        word_gap_ms=word_gap_ms,
        sentence_gap_ms=sentence_gap_ms,
        min_cut_silence_ms=min_cut_silence_ms,
        edge_guard_ms=edge_guard_ms,
    )
    if plan.get("ok") is not True:
        review = _review_impl(str(actual_work))
        return {
            "ok": False,
            "protocol_version": "2.0",
            "status": "plan_failed",
            "stage_stopped": "plan",
            "error_code": plan.get("error_code", "planner_error"),
            "error": plan.get("error"),
            "fix_hint": plan.get("fix_hint"),
            "work_dir": str(actual_work),
            "analyze": analyze,
            "plan": plan,
            "review": review,
            "export": None,
            "next_step": (
                "Corrija o plano com decup_apply(work_dir=...) e tente novamente."
            ),
        }
    can_export = plan.get("export_blocked") is False and (
        not verify or plan.get("verify_passed") is True
    )
    if not can_export:
        review = _review_impl(str(actual_work))
        blocking = plan.get("blocking_reasons")
        return {
            "ok": True,
            "protocol_version": "2.0",
            "status": "needs_review",
            "stage_stopped": "plan",
            "work_dir": str(actual_work),
            "analyze": analyze,
            "plan": plan,
            "review": review,
            "export": None,
            "blocking_reasons": (
                list(blocking) if isinstance(blocking, list) else []
            ),
            "next_step": (
                "Há pendências editoriais/verify. Ajuste com "
                "decup_apply(work_dir=...) e finalize com "
                "cut_export(work_dir=..., targets=...)."
            ),
        }
    export = _export_impl(
        str(actual_work),
        output_dir,
        list(targets) if targets is not None else None,
        False,
        require_verify=verify,
        channel_profile=channel_profile,
    )
    export_ok = export.get("ok") is True
    return {
        "ok": export_ok,
        "protocol_version": "2.0",
        "status": "ok" if export_ok else "export_failed",
        "stage_stopped": None if export_ok else "export",
        "work_dir": str(actual_work),
        "analyze": analyze,
        "plan": plan,
        "review": _review_impl(str(actual_work)),
        "export": export,
        "next_step": (
            None
            if export_ok
            else "Leia o erro em export e repita cut_export(work_dir=..., ...)."
        ),
    }


def _load_plan(work: Path) -> CutPlan:
    plan_path = work / "cut_plan.json"
    if not plan_path.is_file():
        raise FileNotFoundError(
            f"cut_plan.json not found in {work}; run cut_plan first"
        )
    return CutPlan.model_validate_json(
        plan_path.read_text(encoding="utf-8-sig")
    )


def _target_fps(
    plan: CutPlan,
    target: ExportTarget,
    preview_fps: int,
) -> float:
    if target == "preview":
        return float(preview_fps)
    return plan.media.fps_num / plan.media.fps_den


def _expected_target_frames(
    plan: CutPlan,
    target: ExportTarget,
    preview_fps: int,
) -> int:
    return sum(
        segment.timeline_out_frame - segment.timeline_in_frame
        for segment in plan.segments
    )


def _export_error_payload(target: str, exc: Exception) -> dict[str, object]:
    if isinstance(exc, MediaError):
        code = exc.code or "media_error"
    elif isinstance(exc, (ValueError, TypeError)):
        code = "validation_error"
    else:
        code = "internal_error"
    payload: dict[str, object] = {
        "target": target,
        "ok": False,
        "valid": False,
        "error_code": code,
        "error": f"{type(exc).__name__}: {exc}",
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["internal_error"]),
    }
    if isinstance(exc, MediaError):
        for key in ("stage", "command_preview", "stderr_tail", "exit_code"):
            value = getattr(exc, key, None)
            if value:
                payload[key] = value
    return payload


_PREFIX_OUTPUT_NAMES: dict[ExportTarget, str] = {
    "preview": "preview.mp4",
    "final": "final.mp4",
    "kdenlive": "kdenlive.kdenlive",
}
_DEFAULT_OUTPUT_SUFFIXES: dict[ExportTarget, str] = {
    "preview": "_preview.mp4",
    "final": "_final.mp4",
    "kdenlive": "_kdenlive.kdenlive",
}
_TARGET_EXTENSIONS: dict[ExportTarget, str] = {
    "preview": ".mp4",
    "final": ".mp4",
    "kdenlive": ".kdenlive",
}


def _resolve_output_name(
    target: ExportTarget,
    output_names: dict[str, str] | None,
    filename_prefix: str,
    stem: str,
) -> str:
    if filename_prefix:
        if (
            Path(filename_prefix).name != filename_prefix
            or "/" in filename_prefix
            or "\\" in filename_prefix
        ):
            raise ValueError("filename_prefix must be a simple file prefix")
    if output_names and target in output_names:
        name = output_names[target]
    elif filename_prefix:
        # A prefix replaces the video stem, preserving the v1.3+ override.
        name = f"{filename_prefix}{_PREFIX_OUTPUT_NAMES[target]}"
    else:
        name = f"{stem}{_DEFAULT_OUTPUT_SUFFIXES[target]}"
    candidate = Path(name)
    if (
        not name
        or candidate.is_absolute()
        or candidate.name != name
        or ".." in candidate.parts
        or "\\" in name
    ):
        raise ValueError(f"invalid output name for {target}: {name!r}")
    if output_names and target in output_names and filename_prefix:
        name = f"{filename_prefix}{name}"
    if not Path(name).suffix:
        name = f"{name}{_TARGET_EXTENSIONS[target]}"
    return name


def _resolve_output_path(
    output: Path,
    target: ExportTarget,
    output_names: dict[str, str] | None,
    filename_prefix: str,
    stem: str,
) -> Path:
    return output / _resolve_output_name(
        target, output_names, filename_prefix, stem
    )


def _bus_hide_v1(bus: dict[str, object], profile_name: str) -> bool:
    """hide_v1 from audio-only input or the resolved profile."""
    if bus.get("audio_only") is True:
        return True
    if profile_name:
        try:
            return bool(load_channel_profile(profile_name).hide_v1)
        except Exception:  # noqa: BLE001 - unknown profile: no hide
            return False
    return False


def _bridge_export_artifacts(
    work: Path,
    output: Path,
    plan: CutPlan,
    outputs: Sequence[dict[str, object]],
    *,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    filename_prefix: str = "",
) -> dict[str, str]:
    work_transcript = work / "edited_transcript.json"
    result = {
        "edited_transcript_path": "",
        "base_timeline_path": "",
        "job_state_path": "",
        "source_transcript_path": "",
        "audio_envelope_path": "",
        "edited_script_path": "",
    }
    if not work_transcript.is_file():
        return result
    kdenlive = next(
        (
            item
            for item in outputs
            if item.get("target") == "kdenlive"
            and item.get("valid") is True
            and item.get("path")
        ),
        None,
    )
    if kdenlive is not None:
        _final_raw = str(kdenlive.get("final_path") or "")
        kdenlive_path = str(
            Path(_final_raw or str(kdenlive["path"])).resolve()
        )
    else:
        kdenlive_path = ""
    primary = next(
        (
            item
            for item in outputs
            if item.get("target") == "final"
            and item.get("valid") is True
            and item.get("path")
        ),
        None,
    )
    if primary is None:
        primary = next(
            (
                item
                for item in outputs
                if item.get("target") == "preview"
                and item.get("valid") is True
                and item.get("path")
            ),
            None,
        )
    primary_path = (
        Path(str(primary["path"])).resolve()
        if primary is not None
        else None
    )
    if filename_prefix:
        if primary_path is not None:
            artifact_stem = primary_path.stem
        elif kdenlive_path:
            artifact_stem = Path(kdenlive_path).stem
        else:
            artifact_stem = Path(plan.source_path).stem
    else:
        artifact_stem = Path(plan.source_path).stem

    layout = ensure_project_layout(output)
    base_timeline = nle.build_base_timeline(plan)
    work_base = work / "base_timeline.json"
    out_base = layout.state_dir / f"{artifact_stem}_base_timeline.json"
    write_json_atomic(work_base, base_timeline)
    write_json_atomic(out_base, base_timeline)

    transcript = read_json_model(work_transcript, EditedTranscript)
    if text_corrections:
        from vf_core.transcript import sanitize_transcript_text

        transcript = sanitize_transcript_text(
            transcript, replacements=dict(text_corrections)
        )
    transcript = transcript.model_copy(
        update={
            "edited_video": (
                str(primary_path) if primary_path is not None else ""
            )
        }
    )
    write_json_atomic(work_transcript, transcript)
    out_transcript = (
        layout.state_dir / f"{artifact_stem}_edited_transcript.json"
    )
    write_json_atomic(out_transcript, transcript)
    out_script = layout.relatorios_dir / f"{artifact_stem}_edited_script.txt"
    write_text_atomic(
        out_script, render_compact_script(transcript) + "\n"
    )
    write_text_atomic(
        work / "edited_script.txt",
        render_compact_script(transcript) + "\n",
    )

    bus = _bridge_bus_artifacts(
        work, output, plan, artifact_stem, layout=layout
    )
    effective_profile = channel_profile or bus["channel_profile"]
    aligned_words_path = work / "aligned_words.json"
    job = JobState(
        job_id=work.name or "job",
        project_dir=str(output.resolve()),
        source_video=str(Path(plan.source_path).resolve()),
        base_video=str(primary_path) if primary_path is not None else "",
        base_timeline_path=str(out_base.resolve()),
        edited_transcript_path=str(out_transcript.resolve()),
        source_transcript_path=bus["source_transcript_path"],
        audio_envelope_path=bus["audio_envelope_path"],
        channel_profile=effective_profile,
        hide_v1=_bus_hide_v1(bus, effective_profile),
        text_corrections=dict(text_corrections or {}),
        glossary=bus["glossary"],
        cut_aligned_words_path=(
            str(aligned_words_path.resolve())
            if aligned_words_path.is_file()
            else ""
        ),
        kdenlive_path=kdenlive_path,
        layout_version=2,
        video_fingerprint=(
            compute_video_fingerprint(
                Path(plan.source_path).expanduser()
            )
            if Path(plan.source_path).is_file()
            else ""
        ),
        completed_stages=["cut"],
    )
    job_path = layout.state_dir / f"{artifact_stem}_job_state.json"
    write_json_atomic(job_path, job)
    write_json_atomic(work / "job_state.json", job)
    result["edited_transcript_path"] = str(out_transcript.resolve())
    result["base_timeline_path"] = str(out_base.resolve())
    result["job_state_path"] = str(job_path.resolve())
    result["source_transcript_path"] = bus["source_transcript_path"]
    result["audio_envelope_path"] = bus["audio_envelope_path"]
    result["edited_script_path"] = str(out_script.resolve())
    return result


def _load_work_clips(work: Path) -> list[AtomicClip]:
    transcript_path = work / "transcript.json"
    if not transcript_path.is_file():
        return []
    try:
        payload = json.loads(
            transcript_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return []
    raw_clips = payload.get("clips") if isinstance(payload, dict) else None
    if not isinstance(raw_clips, list):
        return []
    clips: list[AtomicClip] = []
    for item in raw_clips:
        if isinstance(item, dict):
            try:
                clips.append(AtomicClip.model_validate(item))
            except Exception:  # noqa: BLE001 - skip malformed clip
                continue
    return clips


def _bridge_bus_artifacts(
    work: Path,
    output: Path,
    plan: CutPlan,
    artifact_stem: str,
    *,
    layout: Any = None,
) -> dict[str, object]:
    """Write source transcript + edited audio envelope artifacts."""
    bus: dict[str, object] = {
        "source_transcript_path": "",
        "audio_envelope_path": "",
        "channel_profile": "",
        "glossary": [],
    }
    manifest_path = work / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(
                manifest_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            manifest = {}
        if isinstance(manifest, dict):
            if isinstance(manifest.get("channel_profile"), str):
                bus["channel_profile"] = manifest["channel_profile"]
            if manifest.get("audio_only") is True:
                bus["audio_only"] = True
            raw_glossary = manifest.get("glossary")
            if isinstance(raw_glossary, list):
                bus["glossary"] = [
                    str(item)
                    for item in raw_glossary
                    if isinstance(item, str) and item
                ]
    _state_dir = layout.state_dir if layout is not None else output
    graph = _load_work_graph(work)
    if graph is not None:
        source_transcript = reports.build_source_transcript(plan, graph)
        out_source = (
            _state_dir / f"{artifact_stem}_source_transcript.json"
        )
        write_json_atomic(out_source, source_transcript)
        write_json_atomic(
            work / "source_transcript.json", source_transcript
        )
        bus["source_transcript_path"] = str(out_source.resolve())
    rms_path = work / "rms_10ms.npy"
    if rms_path.is_file():
        try:
            rms = np.load(rms_path, allow_pickle=False)
        except Exception:  # noqa: BLE001 - missing/corrupt rms is optional
            rms = None
        if rms is not None and len(rms) > 0:
            envelope = reports.build_edited_audio_envelope(plan, rms)
            out_envelope = (
                _state_dir / f"{artifact_stem}_audio_envelope.json"
            )
            write_json_atomic(out_envelope, envelope)
            write_json_atomic(
                work / "edited_audio_envelope.json", envelope
            )
            bus["audio_envelope_path"] = str(out_envelope.resolve())
    return bus


def _locate_phrase_impl(
    work_dir: str,
    query: str,
    *,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, object]:
    """Locate a phrase in the pre-cut transcript with clip mapping."""
    work = Path(work_dir).resolve()
    clips = _load_work_clips(work)
    if not clips:
        return {"ok": True, "matches": [], "count": 0}
    from vf_core.contracts import (
        EditedSentence as _Sentence,
    )
    from vf_core.contracts import (
        EditedTranscript as _Transcript,
    )
    from vf_core.contracts import (
        EditedWord as _Word,
    )

    sentences: list[_Sentence] = []
    offsets: list[tuple[AtomicClip, int, list[int]]] = []
    word_id_lookup = _word_id_lookup_for_work(work)
    global_index = 0
    for clip in sorted(
        (c for c in clips if c.kind == "speech"),
        key=lambda item: item.start_sample,
    ):
        clip_word_ids: list[int] = []
        for position, word in enumerate(clip.words):
            word_index = word.index if isinstance(word.index, int) else position
            word_id = word_id_lookup.get((clip.clip_id, word_index))
            if word_id is None:
                word_id = global_index + len(clip_word_ids)
            clip_word_ids.append(word_id)
        offsets.append((clip, global_index, clip_word_ids))
        words = [
            _Word(
                word=word.text,
                edited_start_sec=word.start_sample / SAMPLE_RATE,
                edited_end_sec=word.end_sample / SAMPLE_RATE,
                source_start_sec=word.start_sample / SAMPLE_RATE,
                source_end_sec=word.end_sample / SAMPLE_RATE,
                clip_id=str(clip.clip_id),
            )
            for word in clip.words
        ]
        global_index += len(words)
        sentences.append(
            _Sentence(
                id=len(sentences),
                clip_id=str(clip.clip_id),
                edited_start_sec=clip.start_sample / SAMPLE_RATE,
                edited_end_sec=clip.end_sample / SAMPLE_RATE,
                source_start_sec=clip.start_sample / SAMPLE_RATE,
                source_end_sec=clip.end_sample / SAMPLE_RATE,
                text=clip.text,
                words=words,
            )
        )
    media_payload: dict[str, object] = {}
    media_path = work / "media.json"
    if media_path.is_file():
        try:
            loaded = json.loads(
                media_path.read_text(encoding="utf-8-sig")
            )
            if isinstance(loaded, dict):
                media_payload = loaded
        except (OSError, ValueError):
            media_payload = {}
    transcript = _Transcript(
        source_video=str(media_payload.get("path") or "source"),
        fps_num=int(media_payload.get("fps_num") or 30),
        fps_den=int(media_payload.get("fps_den") or 1),
        width=int(media_payload.get("width") or 640),
        height=int(media_payload.get("height") or 360),
        edited_duration_sec=(
            sentences[-1].edited_end_sec if sentences else 0.0
        ),
        sentences=sentences,
    )
    matches = _core_locate_phrase(
        transcript,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
    )
    payload_matches: list[dict[str, object]] = []
    for match in matches:
        clip = None
        base = 0
        clip_word_ids: list[int] = []
        for candidate, candidate_base, candidate_word_ids in offsets:
            end_index = candidate_base + len(candidate.words)
            if candidate_base <= match.word_start_index < end_index:
                clip = candidate
                base = candidate_base
                clip_word_ids = candidate_word_ids
                break
        if clip is None:
            continue
        local_start = match.word_start_index - base
        local_end = match.word_end_index - base
        matched_word_ids = (
            clip_word_ids[local_start : local_end + 1]
            if 0 <= local_start <= local_end < len(clip_word_ids)
            else []
        )
        payload_matches.append(
            {
                "clip_id": clip.clip_id,
                "word_id": (
                    matched_word_ids[0] if matched_word_ids else None
                ),
                "word_ids": matched_word_ids,
                "word_start_id": (
                    matched_word_ids[0] if matched_word_ids else None
                ),
                "word_end_id": (
                    matched_word_ids[-1] if matched_word_ids else None
                ),
                "word_start_index": local_start,
                "word_end_index": local_end,
                "matched_text": match.matched_text,
                "source_start_sec": match.source_start_sec,
                "source_end_sec": match.source_end_sec,
                "sentence_id": match.sentence_id,
                "words": [
                    {
                        "word_id": word_id,
                        "index": index,
                        "word": word.text,
                        "start_sec": word.start_sample / SAMPLE_RATE,
                        "end_sec": word.end_sample / SAMPLE_RATE,
                    }
                    for index, (word, word_id) in enumerate(
                        zip(clip.words, clip_word_ids, strict=False)
                    )
                ],
                "numbered_words": [
                    f"{index}: {word.text}"
                    for index, word in enumerate(clip.words)
                ],
            }
        )
    return {
        "ok": True,
        "matches": payload_matches,
        "count": len(payload_matches),
    }




def _publish_shared_base(
    work: Path,
    plan: CutPlan,
    bridge: dict[str, str],
    *,
    output: Path | None = None,
    text_corrections: dict[str, str] | None = None,
) -> dict[str, object]:
    """Publish a verified export as the shared ``base_export/``."""
    if not _shared_cache_enabled():
        return {"published": False, "reason": "shared_cache_disabled"}
    source = Path(plan.source_path).expanduser()
    if not source.is_file():
        return {"published": False, "reason": "source_missing"}
    try:
        cache_dir = resolve_video_cache_dir(source)
        base_export = cache_dir / "base_export"
        base_export.mkdir(parents=True, exist_ok=True)
        copies = {
            "base_timeline.json": bridge.get("base_timeline_path", ""),
            "edited_transcript.json": bridge.get(
                "edited_transcript_path", ""
            ),
        }
        for name in (
            "source_transcript.json",
            "edited_audio_envelope.json",
            "edited_script.txt",
            "aligned_words.json",
        ):
            copies[name] = str(work / name)
        scene_map_candidates = [work / "scene_map.json"]
        if output is not None:
            scene_map_candidates += [
                output / "_dados" / "state" / "scene_map.json",
                output / "scene_map.json",
            ]
        copies["scene_map.json"] = next(
            (
                str(candidate)
                for candidate in scene_map_candidates
                if candidate.is_file()
            ),
            str(work / "scene_map.json"),
        )
        for name, raw in copies.items():
            candidate = Path(str(raw)) if raw else None
            if candidate is not None and candidate.is_file():
                shutil.copy2(candidate, base_export / name)
        glossary: list[str] = []
        manifest_path = work / "manifest.json"
        if manifest_path.is_file():
            try:
                manifest_payload = json.loads(
                    manifest_path.read_text(encoding="utf-8-sig")
                )
                if isinstance(manifest_payload, dict):
                    raw_glossary = manifest_payload.get("glossary")
                    if isinstance(raw_glossary, list):
                        glossary = [str(term) for term in raw_glossary]
            except (OSError, ValueError, json.JSONDecodeError):
                glossary = []
        write_text_atomic(
            base_export / "base_meta.json",
            json.dumps(
                {
                    "text_corrections": dict(text_corrections or {}),
                    "glossary": glossary,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
        verify_ok = _verify_passed(plan)
        record_base_export(
            cache_dir,
            video_fingerprint=compute_video_fingerprint(source),
            aggressiveness=str(plan.aggressiveness),
            cut_mode=str(plan.cut_mode),
            verify_passed=bool(verify_ok),
            base_export_dir=base_export,
        )
        return {
            "published": True,
            "cache_dir": str(cache_dir),
            "base_export": str(base_export),
            "verify_passed": bool(verify_ok),
        }
    except Exception as exc:  # noqa: BLE001 - reported in payload
        return {
            "published": False,
            "reason": f"{type(exc).__name__}: {exc}",
        }


def _export_impl(
    work_dir: str,
    output_dir: str,
    targets: list[ExportTarget] | None,
    dry_run: bool = False,
    *,
    preview_height: int = 480,
    preview_fps: int = 30,
    preview_preset: str = "p1",
    preview_cq: int = 28,
    normalize_preview_audio: bool = False,
    cleanup_temp: bool = True,
    output_names: dict[str, str] | None = None,
    filename_prefix: str = "",
    auto_suffix_if_locked: bool = True,
    require_verify: bool = False,
    cleanup_analysis_wav: bool = False,
    progress_cb: ProgressCallback | None = None,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    intermediate: bool = False,
) -> dict[str, object]:
    """Export serializing concurrent exports per ``work_dir``."""
    with _work_dir_lock(Path(work_dir)):
        return _export_impl_locked(
            work_dir,
            output_dir,
            targets,
            dry_run,
            preview_height=preview_height,
            preview_fps=preview_fps,
            preview_preset=preview_preset,
            preview_cq=preview_cq,
            normalize_preview_audio=normalize_preview_audio,
            cleanup_temp=cleanup_temp,
            output_names=output_names,
            filename_prefix=filename_prefix,
            auto_suffix_if_locked=auto_suffix_if_locked,
            require_verify=require_verify,
            cleanup_analysis_wav=cleanup_analysis_wav,
            progress_cb=progress_cb,
            channel_profile=channel_profile,
            text_corrections=text_corrections,
            intermediate=intermediate,
        )


def _export_impl_locked(
    work_dir: str,
    output_dir: str,
    targets: list[ExportTarget] | None,
    dry_run: bool = False,
    *,
    preview_height: int = 480,
    preview_fps: int = 30,
    preview_preset: str = "p1",
    preview_cq: int = 28,
    normalize_preview_audio: bool = False,
    cleanup_temp: bool = True,
    output_names: dict[str, str] | None = None,
    filename_prefix: str = "",
    auto_suffix_if_locked: bool = True,
    require_verify: bool = False,
    cleanup_analysis_wav: bool = False,
    progress_cb: ProgressCallback | None = None,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    intermediate: bool = False,
) -> dict[str, object]:
    _export_started = time.perf_counter()
    work = Path(work_dir).resolve()
    selected = list(dict.fromkeys(targets or DEFAULT_EXPORT_TARGETS))
    unsupported = [
        str(target) for target in selected if target not in EXPORT_TARGETS
    ]
    if unsupported:
        return {
            "ok": False,
            "error_code": "unsupported_export_target",
            "unsupported_targets": unsupported,
            "supported_targets": list(EXPORT_TARGETS),
            "fix_hint": _FIX_HINTS["unsupported_export_target"],
        }
    plan = _load_plan(work)
    stem = Path(plan.source_path).stem
    if not plan.repetition_gate_passed:
        return {
            "ok": False,
            "error_code": "repetition_gate_blocked",
            "residual_repetitions": [
                item.model_dump(mode="json")
                for item in plan.residual_repetitions
            ],
            "fix_hint": "Resolva as repeticoes residuais com cut_plan "
            "(discard_clip_ids ou trim_clips) antes de exportar.",
        }
    if plan.destructive_drop_warnings:
        return {
            "ok": False,
            "error_code": "destructive_drop_unconfirmed",
            "destructive_drop_warnings": [
                item.model_dump(mode="json")
                for item in plan.destructive_drop_warnings
            ],
            "fix_hint": _FIX_HINTS["destructive_drop_unconfirmed"],
        }
    if require_verify and not dry_run:
        verify_gate = _verify_gate_payload(plan)
        if verify_gate is not None:
            return verify_gate
    if not 1 <= preview_fps <= 120:
        raise ValueError("preview_fps must be in 1..120")
    if dry_run:
        outputs: list[dict[str, object]] = []
        for target in selected:
            if target in ("preview", "final"):
                outputs.append(
                    {
                        "target": target,
                        "expected_duration_sec": plan.edited_duration_sec,
                        "expected_frames": _expected_target_frames(
                            plan, target, preview_fps
                        ),
                    }
                )
            else:
                outputs.append(
                    {
                        "target": target,
                        "expected_clips": len(plan.segments),
                    }
                )
        return {
            "ok": True,
            "dry_run": True,
            "outputs": outputs,
            "confirm_verify_clip_ids": plan.confirm_verify_clip_ids,
            "confirmed_keep_clip_ids": plan.confirmed_keep_clip_ids,
            "kdenlive_stage_path": "",
            "kdenlive_final_path": "",
        }

    output = Path(output_dir).resolve() if output_dir else work / "exports"
    output.mkdir(parents=True, exist_ok=True)
    outputs: list[dict[str, object]] = []

    def emit(stage: str, current: int, total: int) -> None:
        _write_progress(work, stage, current, total)
        if progress_cb is not None:
            progress_cb(stage, current, total)

    kdenlive_project_path: Path | None = None

    def _kdenlive_default_naming() -> bool:
        return not filename_prefix and not (
            output_names and "kdenlive" in output_names
        )

    def ensure_kdenlive_project() -> Path:
        nonlocal kdenlive_project_path
        if kdenlive_project_path is not None:
            return kdenlive_project_path
        if "kdenlive" in selected:
            if _kdenlive_default_naming():
                project_path = canonical_final_kdenlive_path(
                    output, stem
                )
            else:
                project_path = _resolve_output_path(
                    output,
                    "kdenlive",
                    output_names,
                    filename_prefix,
                    stem,
                )
        else:
            project_path = work / "_render" / stem / f"{stem}.kdenlive"
            project_path.parent.mkdir(parents=True, exist_ok=True)
        nle.write_kdenlive(plan, project_path)
        kdenlive_project_path = project_path
        return project_path

    def render_via_melt(path: Path, mode: str) -> Any:
        if find_melt() is None:
            raise MediaError(
                "melt not found; install Kdenlive or set VF_MELT_PATH",
                code="melt_missing",
            )
        project_path = ensure_kdenlive_project()
        try:
            return render_kdenlive_mp4(
                project_path,
                path,
                mode=mode,  # type: ignore[arg-type]
                use_nvenc=True,
                auto_suffix_if_locked=auto_suffix_if_locked,
            )
        except CoreMediaError as exc:
            code = (
                "melt_missing" if exc.code == "melt_not_found" else exc.code
            )
            raise MediaError(
                str(exc),
                code=code,
                command_preview=getattr(exc, "command", ""),
                stderr_tail=getattr(exc, "stderr_tail", ""),
            ) from exc

    emit("export", 0, len(selected))

    for index, target in enumerate(selected, start=1):
        try:
            if target in ("preview", "final"):
                path = _resolve_output_path(
                    output,
                    target,
                    output_names,
                    filename_prefix,
                    stem,
                )
                emit(f"{target}:render", index, len(selected))
                melt_result = render_via_melt(path, target)
                actual_path = Path(str(melt_result.output_path))
                info = probe_media(actual_path)
                plan_fps = plan.media.fps_num / plan.media.fps_den
                expected_frames = _expected_target_frames(
                    plan, target, preview_fps
                )
                try:
                    integrated_lufs, true_peak = (
                        measure_loudness_details(actual_path)
                    )
                except Exception:  # noqa: BLE001 - loudness is advisory
                    integrated_lufs, true_peak = None, None
                checks = {
                    "duration": abs(
                        info.duration_sec - plan.edited_duration_sec
                    )
                    <= max(2.0 / plan_fps, 0.20),
                    "frames": abs(
                        int(melt_result.total_frames) - expected_frames
                    )
                    <= 2,
                    "av_sync": (
                        info.has_audio if plan.media.has_audio else True
                    ),
                    "resolution": info.width > 0 and info.height > 0,
                }
                outputs.append(
                    {
                        "target": target,
                        "path": str(actual_path),
                        "ok": all(checks.values()),
                        "valid": all(checks.values()),
                        "validation": checks,
                        "expected_frames": expected_frames,
                        "duration_sec": info.duration_sec,
                        "video_duration_sec": info.duration_sec,
                        "audio_duration_sec": info.duration_sec,
                        "nb_frames": int(melt_result.total_frames),
                        "width": info.width,
                        "height": info.height,
                        "dimensions": f"{info.width}x{info.height}",
                        "integrated_lufs": integrated_lufs,
                        "true_peak": true_peak,
                        "warning": melt_result.warning,
                        "codec": melt_result.codec,
                        "project_path": melt_result.project_path,
                    }
                )
                emit("export", index, len(selected))
                continue

            path = ensure_kdenlive_project()
            kind = "kdenlive"
            if _kdenlive_default_naming():
                stage_path = (
                    ensure_project_layout(output).intermediarios_dir
                    / "stages"
                    / f"{stem}_cut.kdenlive"
                )
            else:
                stage_path = output / "stages" / f"{stem}_cut.kdenlive"
            final_path = canonical_final_kdenlive_path(output, stem)
            stage_path.parent.mkdir(parents=True, exist_ok=True)
            if stage_path.resolve() != path.resolve():
                shutil.copyfile(path, stage_path)
            if final_path.resolve() != path.resolve():
                shutil.copyfile(path, final_path)

            validation = nle.validate_nle_file(
                path,
                kind,  # type: ignore[arg-type]
                expected_clips=len(plan.segments),
                expect_audio_offset=(
                    True if plan.stats.applied_offsets_count > 0 else None
                ),
            )
            validation_payload = asdict(validation)
            extra_output_fields: dict[str, object] = {}
            if stage_path is not None and final_path is not None:
                extra_output_fields = {
                    "stage_path": str(stage_path),
                    "final_path": str(final_path),
                }
            outputs.append(
                {
                    "target": target,
                    "path": str(path),
                    "ok": bool(validation_payload.get("ok")),
                    "valid": bool(validation_payload.get("ok")),
                    **extra_output_fields,
                    **validation_payload,
                }
            )
        except Exception as exc:
            outputs.append(_export_error_payload(target, exc))
        emit("export", index, len(selected))

    emit("export", len(selected), len(selected))
    bridge = _bridge_export_artifacts(
        work,
        output,
        plan,
        outputs,
        channel_profile=channel_profile,
        text_corrections=text_corrections or {},
        filename_prefix=filename_prefix,
    )
    kdenlive_output = next(
        (
            item
            for item in outputs
            if item.get("target") == "kdenlive"
        ),
        None,
    )
    if intermediate and kdenlive_output is not None:
        _stage_raw = str(kdenlive_output.get("stage_path") or "")
        _stage_path = Path(_stage_raw) if _stage_raw else None
        if _stage_path is not None and _stage_path.is_file():
            _layout = ensure_project_layout(output)
            _dest = _layout.intermediarios_dir / _stage_path.name
            shutil.move(str(_stage_path), str(_dest))
            kdenlive_output["stage_path"] = str(_dest)
    shared_cache = _publish_shared_base(
        work,
        plan,
        bridge,
        output=output,
        text_corrections=text_corrections or {},
    )
    try:
        record_stage_metric(
            output,
            "cut",
            time.perf_counter() - _export_started,
            {"targets": list(selected)},
        )
    except Exception as exc:  # noqa: BLE001 - reported in payload
        shared_cache = {
            **shared_cache,
            "metrics_error": f"{type(exc).__name__}: {exc}",
        }
    if cleanup_analysis_wav:
        (work / "analysis_16k.wav").unlink(missing_ok=True)
    return {
        "ok": all(bool(item.get("valid")) for item in outputs),
        "outputs": outputs,
        "confirm_verify_clip_ids": plan.confirm_verify_clip_ids,
        "confirmed_keep_clip_ids": plan.confirmed_keep_clip_ids,
        "kdenlive_stage_path": str(
            (kdenlive_output or {}).get("stage_path", "")
        ),
        "kdenlive_final_path": str(
            (kdenlive_output or {}).get("final_path", "")
        ),
        "shared_cache": shared_cache,
        **bridge,
    }


def _executable_version(executable: str) -> str:
    completed = run_ffmpeg_safe(
        [executable, "-version"],
        timeout=15,
        stage="version",
    )
    first_line = (completed.stdout or "").splitlines()
    return first_line[0] if first_line else ""


def _code_mtime() -> str:
    source_dir = Path(__file__).resolve().parent
    mtimes = [
        path.stat().st_mtime
        for path in source_dir.glob("*.py")
        if path.is_file()
    ]
    if not mtimes:
        return ""
    return datetime.fromtimestamp(max(mtimes), UTC).isoformat()


def _health_vad_audio(
    ffmpeg: str,
    temp_dir: Path,
) -> tuple[np.ndarray, str]:
    audio_path = temp_dir / "health_vad.wav"
    try:
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-f",
                "lavfi",
                "-i",
                "flite=text='teste de audio para validacao':voice=slt",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-y",
                str(audio_path),
            ],
            timeout=15,
            stage="health_vad",
        )
        if audio_path.is_file() and audio_path.stat().st_size > 44:
            audio = load_wav_16k_float32(audio_path)
            if audio.size and float(np.max(np.abs(audio))) > 1e-6:
                return audio, "flite"
    except Exception:
        pass

    sample_rate = 16000
    duration = 1.5
    times = np.arange(int(sample_rate * duration)) / sample_rate
    carrier = (
        0.12 * np.sin(2.0 * np.pi * 440.0 * times)
        + 0.06 * np.sin(2.0 * np.pi * 880.0 * times)
    )
    envelope = 0.5 * (1.0 - np.cos(2.0 * np.pi * 4.0 * times))
    audio = (carrier * (0.2 + 0.8 * envelope)).astype(np.float32)
    return audio, "modulated_tone"


def _health_impl(
    work_dir: str = "",
    *,
    probe_aligner: bool = True,
) -> dict[str, object]:
    aligner_payload = aligner.aligner_status()
    aligner_probe: dict[str, object] | None = None
    if probe_aligner:
        aligner_probe = aligner.probe_aligner()
        aligner_payload["probe"] = aligner_probe
        aligner_payload["forward_ok"] = bool(aligner_probe.get("ok"))
    else:
        aligner_payload["probe"] = {
            "attempted": False,
            "ok": None,
            "reason": "disabled",
        }
    blocking_failures: list[str] = []
    if not aligner_payload.get("ok"):
        blocking_failures.append("aligner_unavailable")
    if probe_aligner and not (aligner_probe or {}).get("ok"):
        blocking_failures.append("aligner_probe_failed")
    result: dict[str, object] = {
        "ok": True,
        "python": platform.python_version(),
        "package_version": __version__,
        "code_mtime": _code_mtime(),
        "cuda": detect_cuda_available(),
        "aligner": aligner_payload,
        "blocking_failures": blocking_failures,
    }
    if blocking_failures:
        result["ok"] = False
        error_code = (
            "aligner_probe_failed"
            if "aligner_probe_failed" in blocking_failures
            else "aligner_unavailable"
        )
        result["error_code"] = error_code
        result["error"] = str(
            (aligner_probe or {}).get("error")
            or aligner_payload.get("reason")
            or error_code
        )
        result["fix_hint"] = _FIX_HINTS[error_code]
    temp_root: Path | None = None
    temporary_dir: Path | None = None
    try:
        if work_dir:
            work = Path(work_dir).resolve()
            work.mkdir(parents=True, exist_ok=True)
            probe_file = work / ".vf_decup_health.tmp"
            probe_file.write_text("ok", encoding="utf-8")
            probe_file.unlink(missing_ok=True)
            result["work_dir"] = str(work)
            result["work_dir_writable"] = True
            temp_root = work
            result["free_disk_mb"] = round(
                shutil.disk_usage(work).free / (1024 * 1024), 1
            )
        else:
            temp_root = Path(tempfile.mkdtemp(prefix="vf_decup-health-"))
            result["free_disk_mb"] = round(
                shutil.disk_usage(temp_root).free / (1024 * 1024), 1
            )

        ffmpeg = find_ffmpeg()
        result["ffmpeg"] = {
            "path": ffmpeg,
            "version": _executable_version(ffmpeg),
        }
        ffprobe = find_ffprobe()
        result["ffprobe"] = {
            "path": ffprobe,
            "version": _executable_version(ffprobe),
        }
        probe = probe_nvenc()
        result["nvenc"] = {
            "available": probe.available,
            "encoder": probe.encoder,
            "aq": probe.aq,
            "reason": probe.reason,
        }
        temporary_dir = Path(
            tempfile.mkdtemp(prefix="vf_decup-health-", dir=temp_root)
        )
        vad_status: dict[str, object] = {"ok": False}
        try:
            vad_audio, vad_source = _health_vad_audio(
                ffmpeg,
                temporary_dir,
            )
            started = time.perf_counter()
            vad_probs = np.asarray(
                compute_vad_probs_10ms(vad_audio),
                dtype=np.float64,
            ).ravel()
            inference_ms = (time.perf_counter() - started) * 1000.0
            if vad_probs.size == 0 or not bool(np.all(np.isfinite(vad_probs))):
                raise ValueError("VAD returned empty or non-finite probabilities")
            active_bins = int(np.sum(vad_probs >= 0.5))
            vad_status = {
                "ok": True,
                "bin_count": int(vad_probs.size),
                "active_bins": active_bins,
                "checked_non_empty": active_bins > 0,
                "inference_ms": round(inference_ms, 3),
                "source": vad_source,
            }
        except Exception as exc:
            vad_status = {
                "ok": False,
                "checked_non_empty": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
        result["vad"] = vad_status
        result["vad_ok"] = bool(vad_status["ok"])
        if not vad_status["ok"]:
            blocking_failures.append("vad_failed")
            result["ok"] = False
            if "error_code" not in result:
                result["error_code"] = "vad_failed"
                result["error"] = str(
                    vad_status.get("error") or "vad check failed"
                )
                result["fix_hint"] = _FIX_HINTS["vad_failed"]

        sample = temporary_dir / "health.mp4"
        started = time.perf_counter()
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=160x90:d=0.5",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=stereo:d=0.5",
                "-shortest",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-y",
                str(sample),
            ],
            timeout=15,
            stage="health_encode",
        )
        elapsed = time.perf_counter() - started
        if not sample.is_file() or sample.stat().st_size <= 0:
            raise MediaError(
                "synthetic encode produced no output",
                code="media_error",
                stage="health_encode",
            )
        result["ffmpeg_probe_ok"] = True
        result["synthetic_encode_sec"] = round(elapsed, 3)
        result["synthetic_encode_bytes"] = sample.stat().st_size
    except Exception as exc:
        result["ok"] = False
        result["ffmpeg_probe_ok"] = False
        blocking_failures.append("media_probe_failed")
        if isinstance(exc, MediaError):
            result["error_code"] = exc.code
            result["error"] = str(exc)
            result["stage"] = exc.stage
            if exc.stderr_tail:
                result["stderr_tail"] = exc.stderr_tail
            if exc.command_preview:
                result["command_preview"] = exc.command_preview
        else:
            result["error_code"] = "internal_error"
            result["error"] = f"{type(exc).__name__}: {exc}"
        result["fix_hint"] = _FIX_HINTS.get(
            str(result.get("error_code")),
            _FIX_HINTS["internal_error"],
        )
    finally:
        if temporary_dir is not None:
            shutil.rmtree(temporary_dir, ignore_errors=True)
        if temp_root is not None and not work_dir:
            shutil.rmtree(temp_root, ignore_errors=True)
    return result


def run_self_check() -> dict[str, object]:
    result: dict[str, object] = {
        "ok": True,
        "python": platform.python_version(),
        "package_version": __version__,
        "code_mtime": _code_mtime(),
        "cuda": detect_cuda_available(),
        "aligner": aligner.aligner_status(),
    }
    try:
        ffmpeg = find_ffmpeg()
        result["ffmpeg"] = {
            "path": ffmpeg,
            "version": _executable_version(ffmpeg),
        }
    except Exception as exc:
        result["ok"] = False
        result["ffmpeg"] = {"error": str(exc)}

    try:
        ffprobe = find_ffprobe()
        result["ffprobe"] = {
            "path": ffprobe,
            "version": _executable_version(ffprobe),
        }
    except Exception as exc:
        result["ok"] = False
        result["ffprobe"] = {"error": str(exc)}

    try:
        probe = probe_nvenc()
        result["nvenc"] = {
            "available": probe.available,
            "encoder": probe.encoder,
            "aq": probe.aq,
            "reason": probe.reason,
        }
    except Exception as exc:
        result["ok"] = False
        result["nvenc"] = {"error": str(exc)}

    return result


@mcp.tool
@tool_guard
async def cut_analyze(
    video_path: str,
    work_dir: str = "",
    language: str = "pt",
    model_size: str = "large-v3",
    force: bool = False,
    initial_prompt: str = "",
    glossary: list[str] | None = None,
    topic: str = "",
    asr_backend: AsrBackend = "faster_whisper",
    min_silence_ms: int = 220,
    silence_threshold_db: float | None = None,
    non_speech_min_sec: float = 1.2,
    non_speech_min_db: float = -24.0,
    vad_threshold: float = 0.30,
    sample_only: bool = False,
    channel_profile: str = "",
    ctx: Context | None = None,
) -> dict[str, object]:
    """Extract media, detect atomic clips and transcribe only speech."""
    return await _run_with_progress(
        ctx,
        _analyze_impl,
        video_path,
        work_dir,
        language,
        model_size,
        force,
        initial_prompt,
        glossary=glossary,
        topic=topic,
        asr_backend=asr_backend,
        min_silence_ms=min_silence_ms,
        silence_threshold_db=silence_threshold_db,
        non_speech_min_sec=non_speech_min_sec,
        non_speech_min_db=non_speech_min_db,
        vad_threshold=vad_threshold,
        sample_only=sample_only,
        channel_profile=channel_profile,
    )


@mcp.tool
@tool_guard
def cut_reuse_or_status(
    video_path: str,
    output_dir: str = "",
    channel_profile: str = "",
    aggressiveness: str = "",
    cut_mode: str = "",
) -> dict[str, object]:
    """Report the shared video cache; clone a verified base if asked.

    With ``output_dir`` set and a verified base cached, clones it
    into the clean ``_dados/`` layout without running Whisper,
    planning or verification again.
    """
    return _reuse_or_status_impl(
        video_path,
        output_dir=output_dir,
        channel_profile=channel_profile,
        aggressiveness=aggressiveness,
        cut_mode=cut_mode,
    )


@mcp.tool
@tool_guard
def cut_locate_phrase(
    work_dir: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, object]:
    """Locate a word/phrase in the pre-cut transcript.

    Returns exact ``clip_id``/word indices plus ``numbered_words``
    so trims can be built without paging the full transcript.
    """
    return _locate_phrase_impl(
        work_dir,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
    )


@mcp.tool
@tool_guard
def cut_transcript(
    work_dir: str,
    offset: int = 0,
    limit: int = 40,
    include_words: bool = False,
    overlap: int = 5,
    only_flagged: bool = False,
    compact: bool = False,
) -> dict[str, object]:
    """Return a compact transcript with 40-clip pages by default.

    With ``compact=True`` all clips (up to 2000) are returned in a single
    ultra-compact pass and read_state is marked complete. With
    ``only_flagged=True`` only clips with flags are returned (with
    ``numbered_words``) and the read state is never touched.
    """
    effective_overlap = min(overlap, max(0, limit - 1))
    return _transcript_impl(
        work_dir,
        offset,
        limit,
        include_words,
        effective_overlap,
        only_flagged=only_flagged,
        compact=compact,
    )


@mcp.tool
@tool_guard
def cut_plan(
    work_dir: str,
    discard_ranges: list[dict[str, object]] | None = None,
    aggressiveness: Aggressiveness = "tight",
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    handle_check: bool = True,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    auto_drop_hallucinations: bool = True,
    auto_drop_retakes: bool = False,
    dry_run: bool = False,
    discard_clip_ids: list[int] | None = None,
    discard_word_ids: list[int] | None = None,
    add_discard_word_ids: list[int] | None = None,
    remove_discard_word_ids: list[int] | None = None,
    confirm_keep_clip_ids: list[int] | None = None,
    update_mode: Literal["replace", "merge"] = "replace",
    add_discard_clip_ids: list[int] | None = None,
    remove_discard_clip_ids: list[int] | None = None,
    add_confirm_keep_clip_ids: list[int] | None = None,
    require_full_read: bool = True,
    trim_clips: list[dict[str, object]] | None = None,
    add_trim_clips: list[dict[str, object]] | None = None,
    remove_trim_clip_ids: list[int] | None = None,
    confirm_drop_clip_ids: list[int] | None = None,
    add_confirm_drop_clip_ids: list[int] | None = None,
    confirm_verify_clip_ids: list[int] | None = None,
    add_confirm_verify_clip_ids: list[int] | None = None,
    inspect_long_gaps: bool = True,
    verify_audio: bool = False,
    align_scope: Literal["trimmed", "all_kept"] = "trimmed",
    auto_apply_safe_actions: bool = False,
    force_verify: bool = False,
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    full_verify: bool = False,
) -> dict[str, object]:
    """Build cut_plan.json and cut_audit.md from the analyzed transcript."""
    try:
        return _plan_impl(
            work_dir,
            aggressiveness,
            cut_mode,
            cut_offset_ms,
            handle_check,
            max_pause_ms,
            min_silence_ms,
            pad_before_ms,
            pad_after_ms,
            auto_drop_hallucinations,
            auto_drop_retakes,
            dry_run,
            discard_ranges=discard_ranges,
            discard_clip_ids=discard_clip_ids,
            discard_word_ids=discard_word_ids,
            confirm_keep_clip_ids=confirm_keep_clip_ids,
            update_mode=update_mode,
            add_discard_clip_ids=add_discard_clip_ids,
            remove_discard_clip_ids=remove_discard_clip_ids,
            add_discard_word_ids=add_discard_word_ids,
            remove_discard_word_ids=remove_discard_word_ids,
            add_confirm_keep_clip_ids=add_confirm_keep_clip_ids,
            require_full_read=require_full_read,
            trim_clips=trim_clips,
            add_trim_clips=add_trim_clips,
            remove_trim_clip_ids=remove_trim_clip_ids,
            confirm_drop_clip_ids=confirm_drop_clip_ids,
            add_confirm_drop_clip_ids=add_confirm_drop_clip_ids,
            confirm_verify_clip_ids=confirm_verify_clip_ids,
            add_confirm_verify_clip_ids=add_confirm_verify_clip_ids,
            inspect_long_gaps=inspect_long_gaps,
            require_trim_words=True,
            verify_audio=verify_audio,
            align_scope=align_scope,
            auto_apply_safe_actions=auto_apply_safe_actions,
            force_verify=force_verify,
            word_gap_ms=word_gap_ms,
            sentence_gap_ms=sentence_gap_ms,
            min_cut_silence_ms=min_cut_silence_ms,
            edge_guard_ms=edge_guard_ms,
            full_verify=full_verify,
        )
    except (planner.PlannerError, ValidationError, ValueError) as exc:
        return _plan_error_payload(exc)


@mcp.tool
@tool_guard
def decup_review(
    work_dir: str,
    include_clean_words: bool = False,
) -> dict[str, object]:
    """Protocol v2: one-shot transcript review with global word IDs."""
    return _review_impl(
        work_dir,
        include_clean_words=include_clean_words,
    )


@mcp.tool
@tool_guard
def decup_apply(
    work_dir: str,
    *,
    aggressiveness: Aggressiveness = "tight",
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    crossfade_ms: int | None = None,
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    drop_word_ids: list[int] | None = None,
    keep_word_ids: list[int] | None = None,
    drop_clip_ids: list[int] | None = None,
    keep_clip_ids: list[int] | None = None,
    confirm_drop_clip_ids: list[int] | None = None,
    confirm_verify_clip_ids: list[int] | None = None,
    trim_clips: list[dict[str, object]] | None = None,
    discard_ranges: list[dict[str, object]] | None = None,
    mode: Literal["merge", "replace"] = "merge",
    auto_clean: bool = True,
    verify: bool = True,
    full_verify: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Protocol v2: declarative cleanup and plan application."""
    return _apply_impl(
        work_dir,
        aggressiveness=aggressiveness,
        word_gap_ms=word_gap_ms,
        sentence_gap_ms=sentence_gap_ms,
        min_cut_silence_ms=min_cut_silence_ms,
        edge_guard_ms=edge_guard_ms,
        crossfade_ms=crossfade_ms,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        drop_word_ids=drop_word_ids,
        keep_word_ids=keep_word_ids,
        drop_clip_ids=drop_clip_ids,
        keep_clip_ids=keep_clip_ids,
        confirm_drop_clip_ids=confirm_drop_clip_ids,
        confirm_verify_clip_ids=confirm_verify_clip_ids,
        trim_clips=trim_clips,
        discard_ranges=discard_ranges,
        mode=mode,
        auto_clean=auto_clean,
        verify=verify,
        full_verify=full_verify,
        dry_run=dry_run,
    )


@mcp.tool
@tool_guard
def decup_run(
    video_path: str,
    work_dir: str = "",
    output_dir: str = "",
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    glossary: list[str] | None = None,
    topic: str = "",
    channel_profile: str = "",
    aggressiveness: Aggressiveness = "tight",
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    cut_mode: CutMode = "hard",
    targets: list[ExportTarget] | None = None,
    auto_clean: bool = True,
    verify: bool = True,
    full_verify: bool = False,
    force: bool = False,
    ctx: Context | None = None,
) -> dict[str, object]:
    """Protocol v2: analyze, plan and optionally export in one shot."""
    del ctx
    return _run_impl(
        video_path,
        work_dir,
        output_dir,
        language=language,
        model_size=model_size,
        glossary=glossary,
        topic=topic,
        channel_profile=channel_profile,
        aggressiveness=aggressiveness,
        word_gap_ms=word_gap_ms,
        sentence_gap_ms=sentence_gap_ms,
        min_cut_silence_ms=min_cut_silence_ms,
        edge_guard_ms=edge_guard_ms,
        cut_mode=cut_mode,
        targets=targets,
        auto_clean=auto_clean,
        verify=verify,
        full_verify=full_verify,
        force=force,
    )


@mcp.tool
@tool_guard
async def cut_export(
    work_dir: str,
    output_dir: str = "",
    targets: list[ExportTarget] | None = None,
    dry_run: bool = False,
    preview_height: int = 480,
    preview_fps: int = 30,
    preview_preset: str = "p1",
    preview_cq: int = 28,
    normalize_preview_audio: bool = False,
    cleanup_temp: bool = True,
    output_names: dict[str, str] | None = None,
    filename_prefix: str = "",
    auto_suffix_if_locked: bool = True,
    require_verify: bool = True,
    cleanup_analysis_wav: bool = False,
    channel_profile: str = "",
    text_corrections: dict[str, str] | None = None,
    intermediate: bool = False,
    ctx: Context | None = None,
) -> dict[str, object]:
    """Write Kdenlive (default); preview/final render MP4 opt-in via melt."""
    return await _run_with_progress(
        ctx,
        _export_impl,
        work_dir,
        output_dir,
        targets,
        dry_run,
        preview_height=preview_height,
        preview_fps=preview_fps,
        preview_preset=preview_preset,
        preview_cq=preview_cq,
        normalize_preview_audio=normalize_preview_audio,
        cleanup_temp=cleanup_temp,
        output_names=output_names,
        filename_prefix=filename_prefix,
        auto_suffix_if_locked=auto_suffix_if_locked,
        require_verify=require_verify,
        cleanup_analysis_wav=cleanup_analysis_wav,
        channel_profile=channel_profile,
        text_corrections=text_corrections,
        intermediate=intermediate,
    )


@mcp.tool
@tool_guard
def cut_health(
    work_dir: str = "",
    probe_aligner: bool = True,
) -> dict[str, object]:
    """Prove that FFmpeg, ffprobe, NVENC and the MCP subprocess path work."""
    return _health_impl(work_dir, probe_aligner=probe_aligner)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf_decup-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Print a JSON self-check and exit.",
    )
    args = parser.parse_args(argv)
    if args.check:
        print(json.dumps(run_self_check(), ensure_ascii=False, indent=2))
        return 0
    mcp.run(show_banner=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
````

## File: src/vf_decup/media.py
````python
"""FFmpeg/ffprobe helpers, RMS analysis and loudness normalization."""

from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import wave
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Literal
from uuid import uuid4

import numpy as np
from vf_core.audio import _extract_last_json as _core_extract_last_json
from vf_core.audio import _measure_payload as _core_measure_payload
from vf_core.audio import measure_loudness as _core_measure_loudness
from vf_core.audio import read_wav_mono_float32 as _core_read_wav_mono_float32
from vf_core.ffmpeg import CoreMediaError
from vf_core.ffmpeg import _with_stdin_guards as _core_with_stdin_guards
from vf_core.ffmpeg import find_ffmpeg as _core_find_ffmpeg
from vf_core.ffmpeg import find_ffprobe as _core_find_ffprobe
from vf_core.ffmpeg import kill_process_tree as _core_kill_process_tree
from vf_core.ffmpeg import probe_media as _core_probe_media
from vf_core.ffmpeg import run_ffmpeg_safe as _core_run_ffmpeg_safe
from vf_core.nvenc import NvencProbe as _CoreNvencProbe
from vf_core.nvenc import nvenc_args as _core_nvenc_args
from vf_core.nvenc import probe_nvenc as _core_probe_nvenc
from vf_core.workspace import write_text_atomic

from .acoustic import compute_rms_and_hf_10ms
from .models import ANALYSIS_SAMPLE_RATE, MediaInfo

FFMPEG_INSTALL_HINT = (
    "ffmpeg not found. Install it and make sure it is on PATH "
    "(Windows: winget install Gyan.FFmpeg; Linux: apt install ffmpeg)."
)
NORM_VERSION = "v6_mem_kweighted_16lufs"
TARGET_LUFS = -16.0
MIN_LINEAR_GAIN_DB = -12.0
MAX_LINEAR_GAIN_DB = 20.0
SOFT_CLIP_THRESHOLD = 0.85
SOFT_CLIP_HEADROOM = 1.0 - SOFT_CLIP_THRESHOLD
SILENCE_LUFS = -70.0
SILENCE_GAIN_THRESHOLD_LUFS = -69.5
K_WEIGHTING_FFT_SIZE = 16384
K_WEIGHTING_WINDOW_SAMPLES = 6400
K_WEIGHTING_HOP_SAMPLES = 1600
K_WEIGHTING_ABSOLUTE_GATE_LUFS = -70.0
K_WEIGHTING_RELATIVE_GATE_LU = -10.0
K_WEIGHTING_OFFSET_DB = -0.691
K_WEIGHTING_SHELF_F0_HZ = 1681.974450955533
K_WEIGHTING_SHELF_GAIN_DB = 3.999843853973347
K_WEIGHTING_SHELF_Q = 0.7071752369554196
K_WEIGHTING_SHELF_VB_EXPONENT = 0.4996667741545416
K_WEIGHTING_HP_F0_HZ = 38.13547087602444
K_WEIGHTING_HP_Q = 0.5003270373238773


class MediaError(RuntimeError):
    """Raised when a media tool or media file cannot be used."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "media_error",
        stage: str = "",
        command_preview: str = "",
        stderr_tail: str = "",
        exit_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.stage = stage
        self.command_preview = command_preview
        self.stderr_tail = stderr_tail
        self.exit_code = exit_code


@dataclass(frozen=True)
class NvencProbe:
    available: bool
    encoder: str
    aq: bool
    reason: str


@dataclass(frozen=True)
class AnalysisAssets:
    media: MediaInfo
    wav_path: Path
    rms_path: Path
    analysis_json: Path
    cached: bool
    hf_rms_path: Path
    input_lufs: float = 0.0
    applied_gain_db: float = 0.0
    output_lufs: float = 0.0
    norm_version: str = NORM_VERSION


_DLL_DIRECTORY_HANDLES: list[object] = []
_REGISTERED_DLL_DIRS: set[str] = set()


def _translate_core_error(
    exc: CoreMediaError, *, stage: str = ""
) -> MediaError:
    """Map a ``vf_core`` media error onto the vf_decup public type."""
    code = getattr(exc, "code", "media_error")
    if code in {"ffmpeg_failed", "ffmpeg_start_failed"}:
        code = "media_error"
    exit_match = re.search(r"\(exit (\d+)\)", str(exc))
    return MediaError(
        str(exc),
        code=code,
        stage=stage,
        command_preview=getattr(exc, "command", ""),
        stderr_tail=getattr(exc, "stderr_tail", ""),
        exit_code=int(exit_match.group(1)) if exit_match else None,
    )


def find_ffmpeg() -> str:
    try:
        return _core_find_ffmpeg()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def find_ffprobe() -> str:
    try:
        return _core_find_ffprobe()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _command_preview(argv: list[str], limit: int = 500) -> str:
    text = " ".join(argv)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _stderr_tail(text: str, lines: int = 15) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _with_stdin_guards(argv: list[str]) -> list[str]:
    try:
        return _core_with_stdin_guards(argv)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _kill_process_tree(process: subprocess.Popen[str]) -> None:
    _core_kill_process_tree(process)


def run_ffmpeg_safe(
    argv: list[str],
    *,
    timeout: float,
    cancel_event: threading.Event | None = None,
    stage: str = "ffmpeg",
) -> subprocess.CompletedProcess[str]:
    """Run FFmpeg/ffprobe via ``vf_core`` without inheriting MCP stdin."""
    try:
        return _core_run_ffmpeg_safe(
            argv,
            timeout=timeout,
            cancel_event=cancel_event,
            stage=stage,
        )
    except CoreMediaError as exc:
        raise _translate_core_error(exc, stage=stage) from exc


def _run(
    command: list[str],
    *,
    timeout: int = 300,
    stage: str = "ffmpeg",
    cancel_event: threading.Event | None = None,
) -> subprocess.CompletedProcess[str]:
    return run_ffmpeg_safe(
        command,
        timeout=timeout,
        cancel_event=cancel_event,
        stage=stage,
    )


def _ffmpeg_timeout(duration_sec: float | None) -> int:
    raw = os.environ.get("VF_DECUP_FFMPEG_TIMEOUT") or os.environ.get(
        "VF_CUT_FFMPEG_TIMEOUT",
        "",
    )
    if raw:
        try:
            configured = int(raw)
        except ValueError:
            configured = 0
        if configured > 0:
            return configured
    return max(600, int((duration_sec or 0.0) * 1.5))


def _write_json_atomic(path: Path, payload: object) -> None:
    write_text_atomic(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
    )


def _k_weighting_frequency_response(
    size: int,
    *,
    sample_rate: int = ANALYSIS_SAMPLE_RATE,
) -> np.ndarray:
    """Exact bilinear K-weighting response H(f) = H_shelf(f) * H_hp(f)."""
    frequencies = np.fft.rfftfreq(size, d=1.0 / sample_rate)
    z = np.exp(-2j * np.pi * frequencies / sample_rate)
    z2 = z * z

    k_shelf = math.tan(math.pi * K_WEIGHTING_SHELF_F0_HZ / sample_rate)
    vh = 10.0 ** (K_WEIGHTING_SHELF_GAIN_DB / 20.0)
    vb = vh ** K_WEIGHTING_SHELF_VB_EXPONENT
    q_shelf = K_WEIGHTING_SHELF_Q
    a0_shelf = 1.0 + k_shelf / q_shelf + k_shelf * k_shelf
    b0_shelf = (
        vh + vb * k_shelf / q_shelf + k_shelf * k_shelf
    ) / a0_shelf
    b1_shelf = 2.0 * (k_shelf * k_shelf - vh) / a0_shelf
    b2_shelf = (
        vh - vb * k_shelf / q_shelf + k_shelf * k_shelf
    ) / a0_shelf
    a1_shelf = 2.0 * (k_shelf * k_shelf - 1.0) / a0_shelf
    a2_shelf = (
        1.0 - k_shelf / q_shelf + k_shelf * k_shelf
    ) / a0_shelf
    shelf = (b0_shelf + b1_shelf * z + b2_shelf * z2) / (
        1.0 + a1_shelf * z + a2_shelf * z2
    )

    k_hp = math.tan(math.pi * K_WEIGHTING_HP_F0_HZ / sample_rate)
    q_hp = K_WEIGHTING_HP_Q
    a0_hp = 1.0 + k_hp / q_hp + k_hp * k_hp
    a1_hp = 2.0 * (k_hp * k_hp - 1.0) / a0_hp
    a2_hp = (1.0 - k_hp / q_hp + k_hp * k_hp) / a0_hp
    high_pass = (1.0 - 2.0 * z + z2) / (
        1.0 + a1_hp * z + a2_hp * z2
    )
    return shelf * high_pass


def _apply_k_weighting_fft(
    audio: np.ndarray,
    *,
    sample_rate: int = ANALYSIS_SAMPLE_RATE,
) -> np.ndarray:
    """Apply K-weighting by overlap-save FFT blocks of 16384 samples."""
    data = np.asarray(audio, dtype=np.float64)
    if data.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    size = data.size
    if size == 0:
        return np.empty(0, dtype=np.float64)
    block_size = K_WEIGHTING_FFT_SIZE
    response = _k_weighting_frequency_response(block_size, sample_rate=sample_rate)
    overlap = block_size // 2
    hop = block_size - overlap
    filtered = np.empty(size, dtype=np.float64)
    position = 0
    while position < size:
        block = np.zeros(block_size, dtype=np.float64)
        source_start = position - overlap
        copy_start = max(0, source_start)
        copy_end = min(size, position + hop)
        if copy_end > copy_start:
            block[
                copy_start - source_start : copy_end - source_start
            ] = data[copy_start:copy_end]
        spectrum = np.fft.rfft(block) * response
        convolved = np.fft.irfft(spectrum, n=block_size)
        valid = min(hop, size - position)
        filtered[position : position + valid] = convolved[
            overlap : overlap + valid
        ]
        position += hop
    return filtered


def measure_k_weighted_lufs_16k(audio_16k: np.ndarray) -> float:
    """Measure ITU-R BS.1770-4 integrated K-weighted loudness in LUFS."""
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    if audio.size == 0:
        return SILENCE_LUFS
    if not bool(np.all(np.isfinite(audio))):
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    if float(np.max(np.abs(audio))) <= 1e-12:
        return SILENCE_LUFS
    weighted = _apply_k_weighting_fft(audio)
    if audio.size < K_WEIGHTING_WINDOW_SAMPLES:
        mean_square = float(np.mean(weighted * weighted))
        if not math.isfinite(mean_square) or mean_square <= 0.0:
            return SILENCE_LUFS
        loudness = K_WEIGHTING_OFFSET_DB + 10.0 * math.log10(mean_square)
        return max(SILENCE_LUFS, float(loudness))

    energy = np.concatenate(([0.0], np.cumsum(weighted * weighted)))
    starts = np.arange(
        0,
        audio.size - K_WEIGHTING_WINDOW_SAMPLES + 1,
        K_WEIGHTING_HOP_SAMPLES,
    )
    block_power = (
        energy[starts + K_WEIGHTING_WINDOW_SAMPLES] - energy[starts]
    ) / float(K_WEIGHTING_WINDOW_SAMPLES)
    positive = np.maximum(block_power, 1e-20)
    block_loudness = K_WEIGHTING_OFFSET_DB + 10.0 * np.log10(positive)
    absolute_mask = block_loudness > K_WEIGHTING_ABSOLUTE_GATE_LUFS
    if not bool(np.any(absolute_mask)):
        return SILENCE_LUFS
    absolute_mean = float(np.mean(block_power[absolute_mask]))
    relative_threshold = (
        K_WEIGHTING_OFFSET_DB
        + 10.0 * math.log10(max(absolute_mean, 1e-20))
        + K_WEIGHTING_RELATIVE_GATE_LU
    )
    relative_mask = absolute_mask & (block_loudness > relative_threshold)
    if not bool(np.any(relative_mask)):
        return SILENCE_LUFS
    gated_mean = float(np.mean(block_power[relative_mask]))
    integrated = K_WEIGHTING_OFFSET_DB + 10.0 * math.log10(
        max(gated_mean, 1e-20)
    )
    return max(SILENCE_LUFS, float(integrated))


def _soft_clip(samples: np.ndarray) -> np.ndarray:
    output = np.array(samples, dtype=np.float64, copy=True)
    magnitude = np.abs(output)
    mask = magnitude > SOFT_CLIP_THRESHOLD
    if bool(np.any(mask)):
        excess = magnitude[mask] - SOFT_CLIP_THRESHOLD
        compressed = SOFT_CLIP_THRESHOLD + SOFT_CLIP_HEADROOM * np.tanh(
            excess / SOFT_CLIP_HEADROOM
        )
        output[mask] = np.sign(samples[mask]) * compressed
    return output


def normalize_audio_linear_mem(
    audio_16k: np.ndarray,
    *,
    target_lufs: float = TARGET_LUFS,
) -> tuple[np.ndarray, float, float, float]:
    """Apply constant K-weighted linear gain and a tanh soft limiter in memory."""
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    if audio.size == 0:
        return (
            np.empty(0, dtype=np.float32),
            SILENCE_LUFS,
            0.0,
            SILENCE_LUFS,
        )
    if not bool(np.all(np.isfinite(audio))):
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    peak = float(np.max(np.abs(audio)))
    if peak <= 1e-12:
        return (
            np.zeros(audio.shape, dtype=np.float32),
            SILENCE_LUFS,
            0.0,
            SILENCE_LUFS,
        )
    input_lufs = measure_k_weighted_lufs_16k(audio)
    if input_lufs <= SILENCE_GAIN_THRESHOLD_LUFS:
        gain_db = 0.0
    else:
        gain_db = max(
            MIN_LINEAR_GAIN_DB,
            min(MAX_LINEAR_GAIN_DB, float(target_lufs) - input_lufs),
        )
    boosted = audio * (10.0 ** (gain_db / 20.0))
    output = _soft_clip(boosted)
    output_lufs = measure_k_weighted_lufs_16k(output)
    return (
        np.ascontiguousarray(output, dtype=np.float32),
        float(input_lufs),
        float(gain_db),
        float(output_lufs),
    )


def _write_pcm16_wav_atomic(path: Path, pcm: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.asarray(pcm, dtype="<i2")
    temporary = path.with_name(f".{path.stem}.{uuid4().hex}.tmp{path.suffix}")
    try:
        with wave.open(str(temporary), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(ANALYSIS_SAMPLE_RATE)
            handle.writeframes(data.tobytes())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _save_npy_atomic(path: Path, array: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("wb") as handle:
            np.save(handle, np.asarray(array, dtype=np.float64), allow_pickle=False)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _analysis_cache_payload(
    source: Path,
    media_info: MediaInfo,
    wav_path: Path,
    rms_path: Path,
    hf_rms_path: Path,
    *,
    input_db: float,
    applied_gain_db: float,
    output_db: float,
) -> dict[str, object]:
    stat = source.stat()
    return {
        "source_path": str(source),
        "source_size": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
        "duration_sec": media_info.duration_sec,
        "wav_path": str(wav_path),
        "rms_path": str(rms_path),
        "hf_rms_path": str(hf_rms_path),
        "norm_version": NORM_VERSION,
        "input_db": input_db,
        "output_db": output_db,
        "applied_gain_db": applied_gain_db,
        "input_lufs": input_db,
        "output_lufs": output_db,
        "created_at": datetime.now(UTC).isoformat(),
    }


def _analysis_cache_valid(
    source: Path,
    wav_path: Path,
    rms_path: Path,
    hf_rms_path: Path,
    media_path: Path,
    analysis_path: Path,
) -> bool:
    required = (wav_path, rms_path, hf_rms_path, media_path, analysis_path)
    if not all(path.is_file() and path.stat().st_size > 0 for path in required):
        return False
    try:
        payload = json.loads(analysis_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict):
        return False
    stat = source.stat()
    return (
        payload.get("source_path") == str(source)
        and payload.get("source_size") == stat.st_size
        and payload.get("source_mtime_ns") == stat.st_mtime_ns
        and payload.get("norm_version") == NORM_VERSION
    )


def ensure_analysis_assets(
    video_path: str | Path,
    work_dir: str | Path,
    *,
    force: bool = False,
) -> AnalysisAssets:
    source = Path(video_path).resolve()
    work = Path(work_dir).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")

    wav_path = work / "analysis_16k.wav"
    rms_path = work / "rms_10ms.npy"
    hf_rms_path = work / "hf_rms_10ms.npy"
    media_path = work / "media.json"
    analysis_path = work / "analysis.json"

    if not force and _analysis_cache_valid(
        source,
        wav_path,
        rms_path,
        hf_rms_path,
        media_path,
        analysis_path,
    ):
        try:
            media_info = MediaInfo.model_validate_json(
                media_path.read_text(encoding="utf-8-sig")
            )
            cached_payload = json.loads(analysis_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            cached_payload = None
        else:
            if isinstance(cached_payload, dict):
                return AnalysisAssets(
                    media=media_info,
                    wav_path=wav_path,
                    rms_path=rms_path,
                    analysis_json=analysis_path,
                    cached=True,
                    input_lufs=float(
                        cached_payload.get(
                            "input_db",
                            cached_payload.get("input_lufs", 0.0),
                        )
                        or 0.0
                    ),
                    applied_gain_db=float(
                        cached_payload.get("applied_gain_db", 0.0) or 0.0
                    ),
                    output_lufs=float(
                        cached_payload.get(
                            "output_db",
                            cached_payload.get("output_lufs", 0.0),
                        )
                        or 0.0
                    ),
                    norm_version=str(cached_payload.get("norm_version", NORM_VERSION)),
                    hf_rms_path=hf_rms_path,
                )

    media_info = probe_media(source)
    work.mkdir(parents=True, exist_ok=True)
    raw_wav = work / f".analysis_16k.{uuid4().hex}.raw.wav"
    try:
        extract_analysis_wav(
            source,
            raw_wav,
            duration_sec=media_info.duration_sec,
        )
        extracted = load_wav_16k_float32(raw_wav)
    finally:
        raw_wav.unlink(missing_ok=True)

    normalized, input_db, gain_db, output_db = normalize_audio_linear_mem(extracted)
    pcm = np.clip(
        np.round(normalized * 32767.0),
        -32768.0,
        32767.0,
    ).astype("<i2")
    _write_pcm16_wav_atomic(wav_path, pcm)
    rms, hf_rms = compute_rms_and_hf_10ms(
        (pcm / 32768.0).astype(np.float64)
    )
    _save_npy_atomic(rms_path, rms)
    _save_npy_atomic(hf_rms_path, hf_rms)

    media_info = media_info.model_copy(update={"applied_gain_db": gain_db})
    _write_json_atomic(media_path, media_info.model_dump(mode="json"))
    payload = _analysis_cache_payload(
        source,
        media_info,
        wav_path,
        rms_path,
        hf_rms_path,
        input_db=input_db,
        applied_gain_db=gain_db,
        output_db=output_db,
    )
    _write_json_atomic(analysis_path, payload)
    return AnalysisAssets(
        media=media_info,
        wav_path=wav_path,
        rms_path=rms_path,
        analysis_json=analysis_path,
        cached=False,
        input_lufs=input_db,
        applied_gain_db=gain_db,
        output_lufs=output_db,
        norm_version=NORM_VERSION,
        hf_rms_path=hf_rms_path,
    )


def load_wav_16k_float32(wav_path: str | Path) -> np.ndarray:
    source = Path(wav_path)
    if not source.is_file():
        raise MediaError(f"wav file not found: {source}")
    with wave.open(str(source), "rb") as handle:
        channels = handle.getnchannels()
        sample_width = handle.getsampwidth()
        rate = handle.getframerate()
    if channels != 1 or sample_width != 2 or rate != 16000:
        raise MediaError(
            "analysis wav must be mono 16-bit PCM at 16000 Hz "
            f"(got channels={channels}, width={sample_width}, rate={rate})"
        )
    try:
        samples, _rate = _core_read_wav_mono_float32(source)
    except (CoreMediaError, ValueError, OSError) as exc:
        raise MediaError(str(exc)) from exc
    return np.ascontiguousarray(samples.astype(np.float32))


def register_windows_cuda_dlls() -> list[str]:
    if sys.platform != "win32":
        return []

    directories: list[str] = []
    for package_name in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(package_name)
        except (ImportError, ModuleNotFoundError):
            continue
        if spec is None or not spec.submodule_search_locations:
            continue
        for location in spec.submodule_search_locations:
            bin_dir = Path(location) / "bin"
            if not bin_dir.is_dir():
                continue
            resolved = str(bin_dir.resolve())
            if resolved in directories:
                continue
            directories.append(resolved)
            if resolved in _REGISTERED_DLL_DIRS:
                continue
            _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(resolved))
            os.environ["PATH"] = resolved + os.pathsep + os.environ.get("PATH", "")
            _REGISTERED_DLL_DIRS.add(resolved)
    return directories


def _as_float(value: object, default: float = 0.0) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _as_int(value: object, default: int = 0) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _frame_rate_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _parse_frame_rate(raw: str) -> float | None:
    text = raw.strip()
    if not text:
        return None
    try:
        rate = Fraction(text)
    except (ValueError, ZeroDivisionError):
        return None
    if rate <= 0:
        return None
    value = float(rate)
    return value if math.isfinite(value) else None


def _detect_vfr(r_frame_rate: str, avg_frame_rate: str) -> bool:
    nominal = _parse_frame_rate(r_frame_rate)
    average = _parse_frame_rate(avg_frame_rate)
    if nominal is None or average is None:
        return False
    return abs(nominal - average) / max(nominal, average) > 0.01


def _audio_duration_samples(
    audio: dict[str, object] | None,
    sample_rate: int,
) -> int:
    if audio is None:
        return 0
    duration_ts = _as_int(audio.get("duration_ts"))
    if (
        str(audio.get("time_base", "")) == f"1/{sample_rate}"
        and duration_ts > 0
    ):
        return duration_ts
    duration = _as_float(audio.get("duration"))
    if duration > 0:
        return int(round(duration * sample_rate))
    return 0


def _audio_nb_frames(
    audio: dict[str, object] | None,
    audio_duration_samples: int,
) -> int:
    if audio is None:
        return 0
    nb_frames = _as_int(audio.get("nb_frames"))
    if nb_frames > 0:
        return nb_frames
    if audio_duration_samples > 0:
        return max(1, audio_duration_samples // 1024)
    return 0


def probe_gap_visual_motion(
    video_path: str | Path,
    start_sec: float,
    end_sec: float,
    *,
    samples: int = 5,
) -> tuple[float | None, Literal["static_pause", "active_visual_broll", "unchecked"]]:
    """Classify a long gap as static pause or active visual B-roll.

    Five 160x90 gray frames are extracted at 15%..85% of the gap. The mean
    absolute difference between consecutive frames is measured on 0..255.
    """
    source = Path(video_path)
    if not source.is_file() or end_sec <= start_sec:
        return None, "unchecked"

    sample_count = max(2, int(samples))
    frames: list[np.ndarray] = []
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="vf_decup-gap-") as temp:
            for index, fraction in enumerate(
                np.linspace(0.15, 0.85, sample_count)
            ):
                sample_sec = start_sec + (end_sec - start_sec) * float(
                    fraction
                )
                frame_path = Path(temp) / f"frame_{index:02d}.gray"
                try:
                    run_ffmpeg_safe(
                        [
                            ffmpeg,
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-ss",
                            f"{sample_sec:.3f}",
                            "-i",
                            str(source),
                            "-frames:v",
                            "1",
                            "-an",
                            "-vf",
                            "scale=160:90,format=gray",
                            "-f",
                            "rawvideo",
                            "-y",
                            str(frame_path),
                        ],
                        timeout=10,
                        stage="gap_visual",
                    )
                except MediaError:
                    continue
                data = frame_path.read_bytes()
                if len(data) != 160 * 90:
                    continue
                frames.append(
                    np.frombuffer(data, dtype=np.uint8).reshape(90, 160)
                )
    except Exception:
        return None, "unchecked"

    if len(frames) < 2:
        return None, "unchecked"
    stacked = np.stack(frames).astype(np.float64)
    score = float(np.mean(np.abs(np.diff(stacked, axis=0))))
    kind: Literal["static_pause", "active_visual_broll"]
    if score < 2.0:
        kind = "static_pause"
    else:
        kind = "active_visual_broll"
    return round(score, 3), kind


def _probe_stream_extras(
    source: Path,
    core_probe: object,
) -> tuple[dict[str, object], dict[str, object] | None]:
    """Re-read ffprobe streams for fields ``MediaProbe`` does not carry.

    Preserves ``video_start_time_sec``/``audio_start_time_sec`` and the
    audio duration/nb_frames metadata that ``MediaInfo`` requires,
    while the main probe itself is delegated to ``vf_core``.
    """
    ffprobe = find_ffprobe()
    completed = _run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(source),
        ],
        timeout=60,
        stage="ffprobe",
    )
    payload = json.loads(completed.stdout)
    streams = payload.get("streams", []) if isinstance(payload, dict) else []
    if not isinstance(streams, list):
        streams = []

    def _pick(kind: str, index: int) -> dict[str, object] | None:
        by_index = {
            _as_int(stream.get("index"), -1): stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == kind
        }
        if index in by_index:
            return by_index[index]
        for stream in streams:
            if not isinstance(stream, dict) or stream.get("codec_type") != kind:
                continue
            if kind == "video" and stream.get("disposition", {}).get(
                "attached_pic", 0
            ):
                continue
            return stream
        return None

    video = _pick(
        "video", int(getattr(core_probe, "video_stream_index", -1))
    )
    audio = _pick(
        "audio", int(getattr(core_probe, "audio_stream_index", -1))
    )
    return (video or {}), audio


def probe_media(path: str | Path) -> MediaInfo:
    source = Path(path).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")
    try:
        core_probe = _core_probe_media(source)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    if not core_probe.has_video or core_probe.width <= 0 or core_probe.height <= 0:
        raise MediaError(f"no video stream found in {source}")
    video, audio = _probe_stream_extras(source, core_probe)
    r_frame_rate = _frame_rate_text(video.get("r_frame_rate"))
    avg_frame_rate = _frame_rate_text(video.get("avg_frame_rate"))
    sample_rate = core_probe.sample_rate or 48000
    audio_samples = _audio_duration_samples(audio, sample_rate)
    return MediaInfo(
        path=core_probe.path,
        duration_sec=core_probe.duration_sec,
        width=core_probe.width,
        height=core_probe.height,
        fps_num=core_probe.fps_num,
        fps_den=core_probe.fps_den,
        sample_rate=sample_rate,
        channels=core_probe.channels,
        total_frames=core_probe.total_frames,
        has_audio=core_probe.has_audio,
        bit_rate=core_probe.bit_rate,
        audio_duration_samples=audio_samples,
        audio_nb_frames=_audio_nb_frames(audio, audio_samples),
        video_stream_index=(
            core_probe.video_stream_index
            if core_probe.video_stream_index >= 0
            else 0
        ),
        audio_stream_index=(
            core_probe.audio_stream_index
            if core_probe.audio_stream_index >= 0
            else 1
        ),
        video_start_time_sec=_as_float(video.get("start_time"), 0.0),
        audio_start_time_sec=(
            _as_float(audio.get("start_time"), 0.0)
            if audio is not None
            else 0.0
        ),
        is_vfr=_detect_vfr(r_frame_rate, avg_frame_rate),
        r_frame_rate=r_frame_rate,
        avg_frame_rate=avg_frame_rate,
    )


def extract_analysis_wav(
    video_path: str | Path,
    output_path: str | Path,
    *,
    duration_sec: float | None = None,
) -> Path:
    source = Path(video_path).resolve()
    output = Path(output_path).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)

    if duration_sec is None:
        duration_sec = probe_media(source).duration_sec
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp{output.suffix}")
    ffmpeg = find_ffmpeg()
    try:
        _run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-threads",
                "0",
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-vn",
                "-sn",
                "-dn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(temporary),
            ],
            timeout=_ffmpeg_timeout(duration_sec),
        )
        if not temporary.is_file():
            raise MediaError(f"analysis wav was not created: {temporary}")
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


def _short_reason(error: BaseException, limit: int = 300) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def probe_nvenc() -> NvencProbe:
    try:
        core_probe = _core_probe_nvenc()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    return NvencProbe(
        available=core_probe.available,
        encoder=core_probe.encoder,
        aq=core_probe.aq,
        reason=core_probe.reason,
    )


def nvenc_args(
    probe: NvencProbe,
    *,
    quality: Literal["preview", "final"] = "preview",
    preset: str | None = None,
    cq: int | None = None,
) -> list[str]:
    core_probe = _CoreNvencProbe(
        available=probe.available,
        encoder=probe.encoder,
        aq=probe.aq,
        reason=probe.reason,
    )
    return _core_nvenc_args(
        core_probe,
        quality=quality,
        preset=preset or "",
        cq=cq if quality == "preview" else None,
    )


def _extract_last_json(text: str) -> dict[str, object]:
    try:
        return _core_extract_last_json(text)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _measure_loudness_payload(
    path: Path,
    *,
    target_lufs: float,
    true_peak: float,
    lra: float,
) -> dict[str, object]:
    try:
        return _core_measure_payload(
            Path(path),
            target_lufs=target_lufs,
            true_peak=true_peak,
            lra=lra,
        )
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def measure_loudness_details(
    path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    lra: float = 9.0,
) -> tuple[float, float]:
    payload = _measure_loudness_payload(
        Path(path),
        target_lufs=target_lufs,
        true_peak=true_peak,
        lra=lra,
    )
    return float(payload["input_i"]), float(payload["input_tp"])


def measure_loudness(
    path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    lra: float = 9.0,
) -> float:
    try:
        integrated, _tp = _core_measure_loudness(Path(path))
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    return float(integrated)
````

## File: src/vf_decup/models.py
````python
"""Pydantic models and exact rational helpers for vf_decup v6.0.

Contract audit (Fase 1, vf-core + sibling MCPs):
- ``vf_core.contracts.JobState.cut_aligned_words_path`` stores the path to the
  aligned words file. Sibling consumers (vf-shorts ``_propagate_aligned_words``
  and vf-captions) expect ``aligned_words.json`` to be a JSON object with a
  ``version`` string and an ``entries`` mapping
  ``clip_key -> [{"text": str, "start_sample": int, "end_sample": int, ...}]``
  using 48 kHz source-clock samples (extra keys are preserved). Consumers
  filter ``start_sample/48000`` / ``end_sample/48000`` against their window.
- ``EditedTranscript`` (vf_core.contracts): ``schema_version=1``, ``origin``,
  ``language``, ``source_video``, ``edited_video``, ``fps_num``, ``fps_den``,
  ``width``, ``height``, ``edited_duration_sec`` and ``sentences`` with
  ``EditedSentence``/``EditedWord`` using edited/source start/end seconds.
- ``edited_audio_envelope.json`` is ``vf_core.contracts.AudioEnvelope``:
  ``schema_version=1``, ``sample_rate=16000``, ``hop_ms=10``,
  ``noise_floor_db``, ``rms_db_10ms: list[float]``.
- ``base_timeline.json`` is ``vf_core.envelope.BaseTimeline``:
  ``schema_version=1``, ``source_video``, ``edited_duration_sec``,
  ``profile: KdenliveProfile``, ``assets: list[KdenliveAsset]``,
  ``tracks: list[KdenliveTrackSpec]``.
"""

from __future__ import annotations

import math
from fractions import Fraction
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SAMPLE_RATE = 48000
ANALYSIS_SAMPLE_RATE = 16000
MIN_SEGMENT_MS = 120
PLAN_VERSION = "0.5"
SUPPORTED_PLAN_VERSIONS = frozenset({"0.5", "6.0"})

Aggressiveness = Literal["relaxed", "balanced", "tight"]
CutMode = Literal["hard", "j_cut", "l_cut"]
AsrBackend = Literal["faster_whisper", "crisper_whisper"]
RemovalReason = Literal["silence", "discard", "word", "trim", "retake", "range"]
ClipKind = Literal["speech", "non_speech_audio"]
ClipFlag = Literal[
    "HALLUCINATION",
    "FILLER",
    "ABORTED",
    "RETAKE_CANDIDATE",
    "INTERNAL_STUTTER",
    "NON_SPEECH_AUDIO",
    "EMPTY_ASR_CHECK",
    "INTERNAL_RESTART",
]
ReviewFlagKind = Literal[
    "internal_stutter",
    "non_speech_audio",
    "paraphrase_warning",
    "empty_asr_check",
    "internal_restart",
]
ResidualKind = Literal[
    "consecutive_word",
    "cross_cut_echo",
    "bigram_stutter",
    "ngram_repeat",
    "similar_sentence",
    "containment_retake",
    "fragmented_retake",
    "boundary_overlap",
    "short_boundary_echo",
    "aborted_clip",
    "internal_restart",
]


def _round_fraction(value: Fraction) -> int:
    """Round a non-negative Fraction half up."""
    if value < 0:
        raise ValueError("negative values are not supported")
    return (value.numerator * 2 + value.denominator) // (2 * value.denominator)


def _validate_rate(fps_num: int, fps_den: int, sample_rate: int) -> None:
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("fps must be positive")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")


def frame_to_sample(
    frame: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int = SAMPLE_RATE,
) -> int:
    """Convert an integral frame boundary to an integral audio sample boundary."""
    if frame < 0:
        raise ValueError("frame must be >= 0")
    _validate_rate(fps_num, fps_den, sample_rate)
    return _round_fraction(Fraction(frame * sample_rate * fps_den, fps_num))


def sample_to_frame(
    sample: int,
    fps_num: int,
    fps_den: int,
    sample_rate: int = SAMPLE_RATE,
) -> int:
    """Convert an audio sample boundary to the nearest frame boundary."""
    if sample < 0:
        raise ValueError("sample must be >= 0")
    _validate_rate(fps_num, fps_den, sample_rate)
    return _round_fraction(Fraction(sample * fps_num, sample_rate * fps_den))


def seconds_to_samples(seconds: float, sample_rate: int = SAMPLE_RATE) -> int:
    """Convert seconds to the nearest sample boundary using half-up rounding."""
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("seconds must be finite and >= 0")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return _round_fraction(Fraction(str(seconds)) * sample_rate)


def samples_to_seconds(sample: int, sample_rate: int = SAMPLE_RATE) -> float:
    """Convert a sample boundary to seconds."""
    if sample < 0:
        raise ValueError("sample must be >= 0")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    return sample / sample_rate


class SpacingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    word_gap_ms: int = Field(ge=0, le=2000)
    sentence_gap_ms: int = Field(ge=0, le=3000)
    min_cut_silence_ms: int = Field(ge=0, le=5000)
    edge_guard_ms: int = Field(default=15, ge=5, le=60)
    crossfade_ms: int = Field(default=6, ge=0, le=50)

    @model_validator(mode="after")
    def _check_gap_order(self) -> SpacingConfig:
        if self.sentence_gap_ms < self.word_gap_ms:
            raise ValueError("sentence_gap_ms must be >= word_gap_ms")
        return self


SPACING_PRESETS: dict[Aggressiveness, SpacingConfig] = {
    "tight": SpacingConfig(
        word_gap_ms=35,
        sentence_gap_ms=95,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        crossfade_ms=6,
    ),
    "balanced": SpacingConfig(
        word_gap_ms=70,
        sentence_gap_ms=170,
        min_cut_silence_ms=260,
        edge_guard_ms=18,
        crossfade_ms=10,
    ),
    "relaxed": SpacingConfig(
        word_gap_ms=130,
        sentence_gap_ms=280,
        min_cut_silence_ms=400,
        edge_guard_ms=20,
        crossfade_ms=15,
    ),
}


def resolve_spacing(
    aggressiveness: Aggressiveness,
    *,
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    crossfade_ms: int | None = None,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
) -> SpacingConfig:
    """Resolve spacing settings, with direct overrides prevailing over legacy ones."""
    try:
        base = SPACING_PRESETS[aggressiveness]
    except KeyError as exc:
        raise ValueError(f"unknown aggressiveness: {aggressiveness!r}") from exc

    if word_gap_ms is not None:
        resolved_word = word_gap_ms
        resolved_sentence = base.sentence_gap_ms
    elif max_pause_ms is not None:
        resolved_word = max_pause_ms
        resolved_sentence = (
            max(resolved_word, base.sentence_gap_ms)
            if max_pause_ms > base.sentence_gap_ms
            else base.sentence_gap_ms
        )
    else:
        resolved_word = base.word_gap_ms
        resolved_sentence = base.sentence_gap_ms

    if sentence_gap_ms is not None:
        if sentence_gap_ms < resolved_word:
            raise ValueError("sentence_gap_ms must be >= word_gap_ms")
        resolved_sentence = sentence_gap_ms
    elif resolved_sentence < resolved_word:
        resolved_sentence = resolved_word

    if min_cut_silence_ms is not None:
        resolved_min_cut = min_cut_silence_ms
    elif min_silence_ms is not None:
        resolved_min_cut = min_silence_ms
    else:
        resolved_min_cut = base.min_cut_silence_ms

    if edge_guard_ms is not None:
        resolved_edge = edge_guard_ms
    elif pad_before_ms is not None or pad_after_ms is not None:
        before = pad_before_ms or 15
        after = pad_after_ms or 15
        resolved_edge = min(60, max(5, min(before, after)))
    else:
        resolved_edge = base.edge_guard_ms

    resolved_crossfade = crossfade_ms if crossfade_ms is not None else base.crossfade_ms
    return SpacingConfig(
        word_gap_ms=resolved_word,
        sentence_gap_ms=resolved_sentence,
        min_cut_silence_ms=resolved_min_cut,
        edge_guard_ms=resolved_edge,
        crossfade_ms=resolved_crossfade,
    )


# Compatibility helpers kept for modules still importing the legacy profile API.
class AggressivenessProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    min_silence_ms: int = Field(ge=0)
    max_pause_ms: int = Field(ge=0)
    pad_before_ms: int = Field(ge=30)
    pad_after_ms: int = Field(ge=50)
    crossfade_ms: int = Field(ge=0)


AGGRESSIVENESS_PROFILES: dict[Aggressiveness, AggressivenessProfile] = {
    "relaxed": AggressivenessProfile(
        min_silence_ms=420,
        max_pause_ms=240,
        pad_before_ms=90,
        pad_after_ms=160,
        crossfade_ms=15,
    ),
    "balanced": AggressivenessProfile(
        min_silence_ms=300,
        max_pause_ms=140,
        pad_before_ms=80,
        pad_after_ms=140,
        crossfade_ms=12,
    ),
    "tight": AggressivenessProfile(
        min_silence_ms=220,
        max_pause_ms=60,
        pad_before_ms=60,
        pad_after_ms=130,
        crossfade_ms=5,
    ),
}


def resolve_profile(
    aggressiveness: Aggressiveness,
    *,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    crossfade_ms: int | None = None,
) -> AggressivenessProfile:
    """Resolve a legacy profile with optional overrides."""
    try:
        base = AGGRESSIVENESS_PROFILES[aggressiveness]
    except KeyError as exc:
        raise ValueError(f"unknown aggressiveness: {aggressiveness!r}") from exc

    values = base.model_dump()
    overrides = {
        "max_pause_ms": max_pause_ms,
        "min_silence_ms": min_silence_ms,
        "pad_before_ms": pad_before_ms,
        "pad_after_ms": pad_after_ms,
        "crossfade_ms": crossfade_ms,
    }
    for key, value in overrides.items():
        if value is not None:
            values[key] = value
    return AggressivenessProfile(**values)


class MediaInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    duration_sec: float = Field(gt=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    sample_rate: int = Field(default=SAMPLE_RATE, gt=0)
    channels: int = Field(default=0, ge=0)
    total_frames: int = Field(ge=0)
    has_audio: bool = False
    bit_rate: int = Field(default=0, ge=0)
    audio_duration_samples: int = Field(default=0, ge=0)
    audio_nb_frames: int = Field(default=0, ge=0)
    video_stream_index: int = Field(default=0, ge=0)
    audio_stream_index: int = Field(default=1, ge=0)
    video_start_time_sec: float = 0.0
    audio_start_time_sec: float = 0.0
    applied_gain_db: float = 0.0
    is_vfr: bool = False
    r_frame_rate: str = ""
    avg_frame_rate: str = ""

    @property
    def fps(self) -> Fraction:
        return Fraction(self.fps_num, self.fps_den)

    @property
    def duration_samples(self) -> int:
        return seconds_to_samples(self.duration_sec, self.sample_rate)


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    text: str
    start_sample: int = Field(ge=0)
    end_sample: int = Field(gt=0)
    probability: float | None = Field(default=None, ge=0.0, le=1.0)
    low_confidence: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> Word:
        if self.end_sample <= self.start_sample:
            raise ValueError("word end_sample must be greater than start_sample")
        return self


class WordNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    word_id: int = Field(ge=0)
    clip_id: int = Field(ge=0)
    index_in_clip: int = Field(ge=0)
    text: str
    norm_text: str
    phonetic_start_sample: int = Field(ge=0)
    phonetic_end_sample: int = Field(gt=0)
    acoustic_start_sample: int = Field(ge=0)
    acoustic_end_sample: int = Field(gt=0)
    asr_prob: float | None = Field(default=None, ge=0.0, le=1.0)
    align_score: float = Field(default=1.0, ge=0.0, le=1.0)
    align_source: Literal["mms", "whisper_fallback"] = "mms"
    is_sentence_end: bool = False
    flags: list[ClipFlag] = Field(default_factory=list)
    dropped: bool = False
    drop_reason: str | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> WordNode:
        if self.phonetic_end_sample <= self.phonetic_start_sample:
            raise ValueError("phonetic_end_sample must be greater than phonetic_start_sample")
        if self.acoustic_end_sample <= self.acoustic_start_sample:
            raise ValueError("acoustic_end_sample must be greater than acoustic_start_sample")
        return self


class AtomicClip(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: int = Field(ge=0)
    kind: ClipKind = "speech"
    start_sample: int = Field(ge=0)
    end_sample: int = Field(gt=0)
    peak_db: float = -20.0
    text: str = ""
    flags: list[ClipFlag] = Field(default_factory=list)
    words: list[Word] = Field(default_factory=list)
    retake_group: int | None = Field(default=None, ge=0)
    no_speech_prob: float = Field(default=0.0, ge=0.0, le=1.0)
    vad_speech_prob: float = Field(default=1.0, ge=0.0, le=1.0)
    protected_left: bool = False
    protected_right: bool = False
    trimmed_left: bool = False
    trimmed_right: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> AtomicClip:
        if self.end_sample <= self.start_sample:
            raise ValueError("clip end_sample must be greater than start_sample")
        return self


class WordGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = PLAN_VERSION
    sample_rate: int = SAMPLE_RATE
    duration_samples: int = Field(ge=0)
    noise_floor_db: float = -60.0
    hf_noise_floor_db: float = -70.0
    words: list[WordNode]
    clips: list[AtomicClip]


class ReviewFlag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReviewFlagKind
    clip_ids: list[int] = Field(default_factory=list)
    edit_sec: float | None = Field(default=None, ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    snippet: str = ""
    note: str = ""


class ResidualRepetition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ResidualKind
    sentence_ids: list[int] = Field(default_factory=list)
    word_refs: list[dict[str, int]] = Field(default_factory=list)
    snippet: str
    similarity: float = Field(default=1.0, ge=0.0, le=1.0)
    suggested_action: dict[str, object] | None = None


class ClipExcision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_word_index: int = Field(ge=0)
    end_before_word_index: int = Field(gt=0)
    expected_start_word: str | None = None
    expected_end_before_word: str | None = None
    force: bool = True

    @model_validator(mode="after")
    def _check_bounds(self) -> ClipExcision:
        if self.end_before_word_index <= self.start_word_index:
            raise ValueError("end_before_word_index must be > start_word_index")
        return self


class ClipTrim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: int = Field(ge=0)
    trim_start_at_word_index: int | None = Field(default=None, ge=0)
    trim_end_before_word_index: int | None = Field(default=None, ge=0)
    excise_ranges: list[ClipExcision] = Field(default_factory=list)
    expected_start_word: str | None = None
    expected_end_before_word: str | None = None
    force: bool = False

    @model_validator(mode="after")
    def _check_boundary(self) -> ClipTrim:
        has_start = self.trim_start_at_word_index is not None
        has_end = self.trim_end_before_word_index is not None
        if not has_start and not has_end and not self.excise_ranges:
            raise ValueError(
                "ClipTrim requires trim_start_at_word_index, "
                "trim_end_before_word_index, excise_ranges or a combination"
            )
        if (
            has_start
            and has_end
            and self.trim_start_at_word_index >= self.trim_end_before_word_index
        ):
            raise ValueError(
                "ClipTrim trim_start_at_word_index must be less than "
                "trim_end_before_word_index"
            )
        return self


class LongSilentGap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    duration_sec: float = Field(gt=0.0)
    edit_sec: float = Field(ge=0.0)
    reason: str = "silence"
    visual_motion_score: float | None = Field(default=None, ge=0.0)
    visual_kind: Literal[
        "static_pause",
        "active_visual_broll",
        "unchecked",
    ] = "unchecked"

    @model_validator(mode="after")
    def _check_bounds(self) -> LongSilentGap:
        if self.source_end_sec <= self.source_start_sec:
            raise ValueError("long silent gap end must be greater than start")
        return self


class DestructiveDropWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: int = Field(ge=0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    unique_content_words: int = Field(ge=1)
    coverage_ratio: float = Field(ge=0.0, le=1.0)
    text: str
    note: str

    @model_validator(mode="after")
    def _check_bounds(self) -> DestructiveDropWarning:
        if self.source_end_sec <= self.source_start_sec:
            raise ValueError("destructive drop end must be greater than start")
        return self


class BrokenContinuityWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: int = Field(ge=0)
    previous_kept_clip_id: int | None = None
    dropped_between_ids: list[int] = Field(default_factory=list)
    starts_with: str
    note: str


class DiscardRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)
    start_sample: int | None = Field(default=None, ge=0)
    end_sample: int | None = Field(default=None, ge=0)
    reason: str = "manual_range"

    @model_validator(mode="after")
    def _check_range(self) -> DiscardRange:
        has_seconds = self.start_sec is not None and self.end_sec is not None
        has_samples = self.start_sample is not None and self.end_sample is not None
        if not has_seconds and not has_samples:
            raise ValueError("DiscardRange requires start/end in seconds or samples")
        start, end = self.to_samples()
        if end <= start:
            raise ValueError("DiscardRange end must be greater than start")
        return self

    def to_samples(self, sample_rate: int = SAMPLE_RATE) -> tuple[int, int]:
        if self.start_sample is not None and self.end_sample is not None:
            return self.start_sample, self.end_sample
        if self.start_sec is None or self.end_sec is None:
            raise ValueError("DiscardRange requires start/end in seconds or samples")
        return (
            seconds_to_samples(self.start_sec, sample_rate),
            seconds_to_samples(self.end_sec, sample_rate),
        )


class RemovedSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_in_sample: int = Field(ge=0)
    source_out_sample: int = Field(gt=0)
    reason: RemovalReason = "trim"

    @model_validator(mode="after")
    def _check_bounds(self) -> RemovedSegment:
        if self.source_out_sample <= self.source_in_sample:
            raise ValueError("removed source_out_sample must be greater than source_in_sample")
        return self


class CutSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: str = Field(min_length=1)

    # Video (frame boundaries exact)
    source_in_frame: int = Field(ge=0)
    source_out_frame: int = Field(gt=0)
    timeline_in_frame: int = Field(ge=0)
    timeline_out_frame: int = Field(gt=0)

    # Audio (samples at 48000 Hz; shifted at joins for J/L-cut)
    audio_source_in_sample: int = Field(ge=0)
    audio_source_out_sample: int = Field(gt=0)
    audio_timeline_in_sample: int = Field(ge=0)
    audio_timeline_out_sample: int = Field(gt=0)
    fade_in_samples: int = Field(ge=0)
    fade_out_samples: int = Field(ge=0)
    first_word_start_sample: int = Field(ge=0)
    last_word_end_sample: int = Field(ge=0)
    applied_join_in: CutMode = "hard"
    audio_trim_in_ms: float = Field(default=0.0, ge=0.0)
    audio_trim_out_ms: float = Field(default=0.0, ge=0.0)
    force_fade_in: bool = False
    force_fade_out: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> CutSegment:
        if self.source_out_frame <= self.source_in_frame:
            raise ValueError("source_out_frame must be greater than source_in_frame")
        if self.timeline_out_frame <= self.timeline_in_frame:
            raise ValueError("timeline_out_frame must be greater than timeline_in_frame")
        if self.audio_source_out_sample <= self.audio_source_in_sample:
            raise ValueError("audio_source_out_sample must be greater than audio_source_in_sample")
        if self.audio_timeline_out_sample <= self.audio_timeline_in_sample:
            raise ValueError(
                "audio_timeline_out_sample must be greater than audio_timeline_in_sample"
            )
        if self.last_word_end_sample < self.first_word_start_sample:
            raise ValueError("last_word_end_sample must be >= first_word_start_sample")
        return self


class RiskyCut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: str
    edge: Literal["start", "end"]
    edit_sec: float = Field(ge=0.0)
    source_sec: float = Field(ge=0.0)
    edge_db: float
    margin_above_floor_db: float
    nearby_word: str = ""
    severity: Literal["advisory", "high"] = "advisory"


class CutStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_count: int = Field(default=0, ge=0)
    removed_count: int = Field(default=0, ge=0)
    applied_offsets_count: int = Field(default=0, ge=0)
    skipped_offsets_count: int = Field(default=0, ge=0)
    clamped_offsets_count: int = Field(default=0, ge=0)
    rms_protected_edges: int = Field(default=0, ge=0)
    auto_dropped_hallucinations: int = Field(default=0, ge=0)
    auto_dropped_retakes: int = Field(default=0, ge=0)


class VerifySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dead_silences_count: int = Field(default=0, ge=0)
    dead_silences: list[dict[str, object]] = Field(default_factory=list)
    heard_repetitions_count: int = Field(default=0, ge=0)
    heard_repetitions: list[dict[str, object]] = Field(default_factory=list)
    elapsed_sec: float = Field(default=0.0, ge=0.0)
    verify_script_path: str = ""
    verify_report_path: str = ""
    plan_signature: str = ""
    incremental_chunks_reused: int = Field(default=0, ge=0)
    incremental_chunks_transcribed: int = Field(default=0, ge=0)


class CutPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = PLAN_VERSION
    source_path: str = Field(min_length=1)
    media: MediaInfo
    aggressiveness: Aggressiveness
    spacing: SpacingConfig
    cut_mode: CutMode
    cut_offset_ms: int = Field(default=120, ge=0, le=500)
    handle_check: bool = True
    segments: list[CutSegment] = Field(default_factory=list)
    removed_segments: list[RemovedSegment] = Field(default_factory=list)
    total_timeline_samples: int = Field(ge=0)
    edited_duration_sec: float = Field(ge=0)
    stats: CutStats = Field(default_factory=CutStats)
    repetition_gate_passed: bool = True
    residual_repetitions: list[ResidualRepetition] = Field(default_factory=list)
    aligned_clip_ids: list[int] = Field(default_factory=list)
    skipped_tokenless_clip_ids: list[int] = Field(default_factory=list)
    auto_applied_actions: list[dict[str, object]] = Field(default_factory=list)
    verify_cached: bool = False
    aligner_error: str | None = None
    dropped_clip_ids: list[int] = Field(default_factory=list)
    dropped_word_ids: list[int] = Field(default_factory=list)
    confirmed_keep_clip_ids: list[int] = Field(default_factory=list)
    confirm_verify_clip_ids: list[int] = Field(default_factory=list)
    review_flags: list[ReviewFlag] = Field(default_factory=list)
    confirm_drop_clip_ids: list[int] = Field(default_factory=list)
    destructive_drop_warnings: list[DestructiveDropWarning] = Field(default_factory=list)
    broken_continuity_warnings: list[BrokenContinuityWarning] = Field(default_factory=list)
    applied_trims: list[ClipTrim] = Field(default_factory=list)
    reverted_trims: list[dict[str, object]] = Field(default_factory=list)
    long_silent_gaps: list[LongSilentGap] = Field(default_factory=list)
    offset_status: str = ""
    risky_cuts: list[RiskyCut] = Field(default_factory=list)
    verify_summary: VerifySummary | None = None

    @property
    def profile(self) -> AggressivenessProfile:
        """Legacy read-only profile alias derived from the v6 spacing config."""
        return AggressivenessProfile(
            min_silence_ms=self.spacing.min_cut_silence_ms,
            max_pause_ms=self.spacing.word_gap_ms,
            pad_before_ms=max(30, self.spacing.edge_guard_ms),
            pad_after_ms=max(50, self.spacing.edge_guard_ms),
            crossfade_ms=self.spacing.crossfade_ms,
        )

    @model_validator(mode="after")
    def _check_plan(self) -> CutPlan:
        if self.version not in SUPPORTED_PLAN_VERSIONS:
            raise ValueError(
                f"unsupported cut plan version {self.version!r}; "
                f"run cut_plan again with vf_decup v{PLAN_VERSION}"
            )
        if not self.segments:
            if self.total_timeline_samples != 0:
                raise ValueError("empty plan must have zero total_timeline_samples")
            return self

        fps_num = self.media.fps_num
        fps_den = self.media.fps_den
        first = self.segments[0]
        if first.timeline_in_frame != 0:
            raise ValueError("first segment must start at timeline frame 0")
        if first.audio_timeline_in_sample != 0:
            raise ValueError("first segment must start at audio timeline sample 0")

        for segment in self.segments:
            if segment.source_out_frame > self.media.total_frames:
                raise ValueError(
                    f"source range of {segment.clip_id} exceeds media total_frames"
                )
            if segment.timeline_out_frame > self.media.total_frames:
                raise ValueError(
                    f"timeline range of {segment.clip_id} exceeds media total_frames"
                )
            video_shift = frame_to_sample(
                segment.timeline_in_frame, fps_num, fps_den
            ) - frame_to_sample(segment.source_in_frame, fps_num, fps_den)
            audio_shift = segment.audio_timeline_in_sample - segment.audio_source_in_sample
            if video_shift != audio_shift:
                raise ValueError(
                    f"lip-sync drift in {segment.clip_id}: "
                    f"video shift {video_shift} != audio shift {audio_shift}"
                )

        for previous, following in pairwise(self.segments):
            if previous.timeline_out_frame != following.timeline_in_frame:
                raise ValueError(
                    "video timeline gap/overlap between "
                    f"{previous.clip_id} and {following.clip_id}"
                )
            if previous.audio_timeline_out_sample != following.audio_timeline_in_sample:
                raise ValueError(
                    "audio timeline gap/overlap between "
                    f"{previous.clip_id} and {following.clip_id}"
                )

        last = self.segments[-1]
        expected_total = frame_to_sample(last.timeline_out_frame, fps_num, fps_den)
        if self.total_timeline_samples != expected_total:
            raise ValueError(
                f"total_timeline_samples {self.total_timeline_samples} != {expected_total}"
            )
        if abs(self.edited_duration_sec - expected_total / SAMPLE_RATE) > 1e-6:
            raise ValueError("edited_duration_sec does not match total_timeline_samples")

        if self.cut_mode == "hard":
            if any(segment.applied_join_in != "hard" for segment in self.segments):
                raise ValueError("hard cut plan cannot contain offset joins")
        elif first.applied_join_in != "hard":
            raise ValueError("the first segment cannot apply an offset join")

        return self
````

## File: src/vf_decup/nle.py
````python
"""Kdenlive writer for vf_decup plans (the only supported NLE target)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    compile_kdenlive_project,
    validate_kdenlive_file,
)

from .models import SAMPLE_RATE, CutPlan, sample_to_frame

NleKind = Literal["kdenlive"]


class NleError(RuntimeError):
    """Raised when an NLE file cannot be written or validated."""


@dataclass(frozen=True)
class NleValidation:
    kind: NleKind
    path: str
    video_clips: int
    audio_clips: int
    quarantine_clips: int
    audio_offset_detected: bool
    ok: bool = True


def _samples_to_frames(sample: int, plan: CutPlan) -> int:
    return sample_to_frame(
        max(0, int(sample)),
        plan.media.fps_num,
        plan.media.fps_den,
        SAMPLE_RATE,
    )


def _clamp_fades(
    fade_in_frames: int,
    fade_out_frames: int,
    duration_frames: int,
) -> tuple[int, int]:
    fade_in = max(0, int(fade_in_frames))
    fade_out = max(0, int(fade_out_frames))
    limit = max(0, int(duration_frames) - 1)
    total = fade_in + fade_out
    if total <= limit:
        return fade_in, fade_out
    if limit <= 0 or total <= 0:
        return 0, 0
    scaled_in = min(fade_in, (fade_in * limit) // total)
    scaled_out = min(fade_out, limit - scaled_in)
    if scaled_in + scaled_out > limit:
        scaled_out = max(0, limit - scaled_in)
    return scaled_in, scaled_out


def _kdenlive_audio_clips(plan: CutPlan) -> list[KdenliveClipItem]:
    clips: list[KdenliveClipItem] = []
    previous_end = -1
    for segment in plan.segments:
        source_in = _samples_to_frames(
            segment.audio_source_in_sample,
            plan,
        )
        timeline_in = _samples_to_frames(
            segment.audio_timeline_in_sample,
            plan,
        )
        timeline_out = _samples_to_frames(
            segment.audio_timeline_out_sample,
            plan,
        )
        if previous_end >= 0:
            timeline_in = previous_end
        else:
            timeline_in = max(0, timeline_in)
        duration = max(1, timeline_out - timeline_in)
        previous_end = timeline_in + duration
        fade_in_raw = (
            max(1, _samples_to_frames(segment.fade_in_samples, plan))
            if segment.force_fade_in
            else 0
        )
        fade_out_raw = (
            max(1, _samples_to_frames(segment.fade_out_samples, plan))
            if segment.force_fade_out
            else 0
        )
        fade_in_frames, fade_out_frames = _clamp_fades(
            fade_in_raw,
            fade_out_raw,
            duration,
        )
        clips.append(
            KdenliveClipItem(
                asset_id="source",
                timeline_in_frame=timeline_in,
                source_in_frame=source_in,
                duration_frames=duration,
                av_group_key=segment.clip_id,
                fade_in_frames=fade_in_frames,
                fade_out_frames=fade_out_frames,
            )
        )
    return clips


def _kdenlive_video_clips(plan: CutPlan) -> list[KdenliveClipItem]:
    return [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=segment.timeline_in_frame,
            source_in_frame=segment.source_in_frame,
            duration_frames=(
                segment.source_out_frame - segment.source_in_frame
            ),
            av_group_key=segment.clip_id,
        )
        for segment in plan.segments
    ]


def build_kdenlive_spec(plan: CutPlan) -> KdenliveProjectSpec:
    """Build the canonical A1/V1 Kdenlive project spec for a plan."""
    return KdenliveProjectSpec(
        profile=KdenliveProfile(
            width=plan.media.width,
            height=plan.media.height,
            fps_num=plan.media.fps_num,
            fps_den=plan.media.fps_den,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(Path(plan.source_path).expanduser().resolve()),
                kind="video",
                duration_frames=max(1, plan.media.total_frames),
                width=plan.media.width,
                height=plan.media.height,
                fps_num=plan.media.fps_num,
                fps_den=plan.media.fps_den,
                sample_rate=plan.media.sample_rate,
                channels=plan.media.channels or 2,
                video_index=plan.media.video_stream_index,
                audio_index=plan.media.audio_stream_index,
                bit_rate=plan.media.bit_rate,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=_kdenlive_audio_clips(plan),
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=_kdenlive_video_clips(plan),
            ),
        ],
    )


def build_base_timeline(plan: CutPlan) -> BaseTimeline:
    """Derive a reusable base timeline from the Kdenlive project spec."""
    spec = build_kdenlive_spec(plan)
    return BaseTimeline(
        source_video=str(
            Path(plan.source_path).expanduser().resolve()
        ),
        edited_duration_sec=plan.edited_duration_sec,
        profile=spec.profile,
        assets=[
            asset.model_copy(deep=True) for asset in spec.assets
        ],
        tracks=[
            track.model_copy(deep=True) for track in spec.tracks
        ],
    )


def write_kdenlive(plan: CutPlan, output_path: str | Path) -> Path:
    return compile_kdenlive_project(
        build_kdenlive_spec(plan),
        Path(output_path),
        use_relative_inside_root=False,
    )


def _mlt_timecode_ms(value: str) -> float:
    parts = value.split(":")
    if len(parts) != 3:
        raise ValueError(f"invalid MLT timecode: {value!r}")
    hours = int(parts[0])
    minutes = int(parts[1])
    seconds = float(parts[2])
    return ((hours * 60 + minutes) * 60 + seconds) * 1000.0


def _kdenlive_track_entries(
    root: ET.Element,
    *,
    audio: bool,
) -> list[ET.Element]:
    playlists = {
        playlist.get("id"): playlist
        for playlist in root.findall("playlist")
    }
    entries: list[ET.Element] = []
    for tractor in root.findall("tractor"):
        if not any(track.get("hide") for track in tractor.findall("track")):
            continue
        is_audio = (
            tractor.find(
                "property[@name='kdenlive:audio_track']"
            )
            is not None
        )
        if is_audio != audio:
            continue
        for track in tractor.findall("track"):
            playlist = playlists.get(track.get("producer", ""))
            if playlist is not None:
                entries.extend(playlist.findall("entry"))
    return entries


def _validate_kdenlive(
    file_path: Path,
    root: ET.Element,
    expect_audio_offset: bool | None,
) -> tuple[int, int, int, bool]:
    try:
        report = validate_kdenlive_file(file_path)
    except ValueError as exc:
        raise NleError(str(exc)) from exc
    profile = root.find("profile")
    try:
        fps_num = int(profile.get("frame_rate_num", "25"))
        fps_den = int(profile.get("frame_rate_den", "1"))
    except (AttributeError, ValueError) as exc:
        raise NleError("Kdenlive profile has invalid frame rate") from exc
    tolerance_ms = (
        0.0
        if expect_audio_offset is True
        else 1000.0 * fps_den / fps_num
    )
    audio_entries = _kdenlive_track_entries(root, audio=True)
    video_entries = _kdenlive_track_entries(root, audio=False)
    detected = any(
        abs(_mlt_timecode_ms(audio.get("in", ""))
            - _mlt_timecode_ms(video.get("in", ""))) > tolerance_ms + 1e-6
        or abs(_mlt_timecode_ms(audio.get("out", ""))
               - _mlt_timecode_ms(video.get("out", ""))) > tolerance_ms + 1e-6
        for audio, video in zip(
            audio_entries,
            video_entries,
            strict=False,
        )
    )
    return (
        int(report["video_clips"]),
        int(report["audio_clips"]),
        0,
        detected,
    )


def validate_nle_file(
    path: str | Path,
    kind: NleKind = "kdenlive",
    expected_clips: int | None = None,
    expect_audio_offset: bool | None = None,
) -> NleValidation:
    """Validate a Kdenlive file written by :func:`write_kdenlive`."""
    if kind != "kdenlive":
        raise NleError(f"unsupported NLE kind: {kind!r}")
    file_path = Path(path)
    try:
        root = ET.parse(file_path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise NleError(f"cannot parse NLE file {file_path}: {exc}") from exc
    video_clips, audio_clips, quarantine_clips, detected = _validate_kdenlive(
        file_path,
        root,
        expect_audio_offset,
    )
    if expected_clips is not None and (
        video_clips != expected_clips or audio_clips != expected_clips
    ):
        raise NleError(
            f"{kind} clip count mismatch: video {video_clips}, "
            f"audio {audio_clips}, expected {expected_clips}"
        )
    if expect_audio_offset is True and not detected:
        raise NleError(f"{kind} file has no audio offset for a J/L cut")
    if expect_audio_offset is False and detected:
        raise NleError(f"{kind} file unexpectedly has audio offsets")
    return NleValidation(
        kind=kind,
        path=str(file_path.resolve()),
        video_clips=video_clips,
        audio_clips=audio_clips,
        quarantine_clips=quarantine_clips,
        audio_offset_detected=detected,
    )
````

## File: src/vf_decup/phonetics.py
````python
"""Technical PT-BR/EN/IT phonetic normalization for MMS-300M alignment."""

from __future__ import annotations

import re
import unicodedata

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
_PT_HUNDREDS = {
    1: "cento",
    2: "duzentos",
    3: "trezentos",
    4: "quatrocentos",
    5: "quinhentos",
    6: "seiscentos",
    7: "setecentos",
    8: "oitocentos",
    9: "novecentos",
}

_EN_DIGITS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_EN_TENS = {
    2: "twenty",
    3: "thirty",
    4: "forty",
    5: "fifty",
    6: "sixty",
    7: "seventy",
    8: "eighty",
    9: "ninety",
}

_IT_DIGITS = (
    "zero",
    "uno",
    "due",
    "tre",
    "quattro",
    "cinque",
    "sei",
    "sette",
    "otto",
    "nove",
    "dieci",
    "undici",
    "dodici",
    "tredici",
    "quattordici",
    "quindici",
    "sedici",
    "diciassette",
    "diciotto",
    "diciannove",
)
_IT_TENS = {
    2: "venti",
    3: "trenta",
    4: "quaranta",
    5: "cinquanta",
    6: "sessanta",
    7: "settanta",
    8: "ottanta",
    9: "novanta",
}

_LETTER_NAMES_PT = {
    "a": "a",
    "b": "be",
    "c": "ce",
    "d": "de",
    "e": "e",
    "f": "efe",
    "g": "ge",
    "h": "aga",
    "i": "i",
    "j": "jota",
    "k": "ca",
    "l": "ele",
    "m": "eme",
    "n": "ene",
    "o": "o",
    "p": "pe",
    "q": "que",
    "r": "erre",
    "s": "esse",
    "t": "te",
    "u": "u",
    "v": "ve",
    "w": "dabliu",
    "x": "xis",
    "y": "ipsilon",
    "z": "ze",
}
_ACRONYMS = {
    "MCP": "eme ce pe",
    "API": "a pe i",
    "LLM": "ele ele eme",
    "OBS": "o be esse",
    "SQL": "esse que ele",
    "CPU": "ce pe u",
    "GPU": "ge pe u",
    "CLI": "ce ele i",
    "SDK": "esse de ca",
    "FPS": "efe pe esse",
    "CSV": "ce esse ve",
    "PDF": "pe de efe",
    "HTML": "aga te eme ele",
    "CSS": "ce esse esse",
    "IA": "i a",
    "AI": "ei ai",
    "URL": "u erre ele",
    "VRAM": "ve ram",
    "JSON": "djeison",
    "CUDA": "cuda",
    "NLE": "ene ele e",
    "XML": "xis eme ele",
    "MP4": "eme pe quatro",
    "WAV": "dabliu a ve",
}

_AMOUNT_PATTERN = (
    r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d+|\d+\.\d+|\d+)"
)
_MONEY_BRL_RE = re.compile(rf"R\$\s*({_AMOUNT_PATTERN})", re.IGNORECASE)
_MONEY_EUR_RE = re.compile(rf"€\s*({_AMOUNT_PATTERN})")
_MONEY_USD_RE = re.compile(rf"\$\s*({_AMOUNT_PATTERN})")
_PERCENT_RE = re.compile(rf"({_AMOUNT_PATTERN})\s*%")
_VERSION_RE = re.compile(r"\b[vV](\d+(?:\.\d+)+)\b")
_THOUSANDS_RE = re.compile(r"\b\d{1,3}(?:\.\d{3})+\b")
_COMMA_DECIMAL_RE = re.compile(r"(?<![\w.,])(\d+),(\d+)(?![\w.,])")
_DECIMAL_RE = re.compile(r"(?<![\w.])(\d+\.\d+)(?![\w.])")
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,}[0-9]*\b")
_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ]+(?:'[A-Za-zÀ-ÿ]+)*|[0-9]+")
_PERCENT_LABELS = {
    "pt": "por cento",
    "en": "percent",
    "it": "per cento",
}
_CURRENCY_LABELS = {
    "brl": {"pt": "reais", "en": "reais", "it": "reais"},
    "eur": {"pt": "euros", "en": "euros", "it": "euro"},
    "usd": {"pt": "dolares", "en": "dollars", "it": "dollari"},
}


def _below_1000_pt(value: int) -> str:
    if value < 20:
        return _PT_DIGITS[value]
    if value < 100:
        ten, unit = divmod(value, 10)
        if unit == 0:
            return _PT_TENS[ten]
        return f"{_PT_TENS[ten]} e {_PT_DIGITS[unit]}"
    hundred, remainder = divmod(value, 100)
    if hundred == 1:
        if remainder == 0:
            return "cem"
        return f"cento e {_below_1000_pt(remainder)}"
    prefix = _PT_HUNDREDS[hundred]
    if remainder == 0:
        return prefix
    return f"{prefix} e {_below_1000_pt(remainder)}"


def _number_pt(value: int) -> str:
    if value < 1000:
        return _below_1000_pt(value)
    thousands, remainder = divmod(value, 1000)
    prefix = "mil" if thousands == 1 else f"{_below_1000_pt(thousands)} mil"
    if remainder == 0:
        return prefix
    separator = " e " if remainder < 100 or remainder % 100 == 0 else " "
    return f"{prefix}{separator}{_below_1000_pt(remainder)}"


def _below_1000_en(value: int) -> str:
    if value < 20:
        return _EN_DIGITS[value]
    if value < 100:
        ten, unit = divmod(value, 10)
        if unit == 0:
            return _EN_TENS[ten]
        return f"{_EN_TENS[ten]} {_EN_DIGITS[unit]}"
    hundred, remainder = divmod(value, 100)
    prefix = f"{_EN_DIGITS[hundred]} hundred"
    if remainder == 0:
        return prefix
    return f"{prefix} {_below_1000_en(remainder)}"


def _number_en(value: int) -> str:
    if value < 1000:
        return _below_1000_en(value)
    thousands, remainder = divmod(value, 1000)
    prefix = (
        "one thousand"
        if thousands == 1
        else f"{_below_1000_en(thousands)} thousand"
    )
    if remainder == 0:
        return prefix
    return f"{prefix} {_below_1000_en(remainder)}"


def _below_1000_it(value: int) -> str:
    if value < 20:
        return _IT_DIGITS[value]
    if value < 100:
        ten, unit = divmod(value, 10)
        prefix = _IT_TENS[ten]
        if unit == 0:
            return prefix
        if unit in (1, 8):
            prefix = prefix[:-1]
        return prefix + _IT_DIGITS[unit]
    hundred, remainder = divmod(value, 100)
    prefix = "cento" if hundred == 1 else _IT_DIGITS[hundred] + "cento"
    if remainder == 0:
        return prefix
    return prefix + _below_1000_it(remainder)


def _number_it(value: int) -> str:
    if value < 1000:
        return _below_1000_it(value)
    thousands, remainder = divmod(value, 1000)
    prefix = "mille" if thousands == 1 else f"{_below_1000_it(thousands)}mila"
    if remainder == 0:
        return prefix
    return prefix + _below_1000_it(remainder)


def _language_code(language: str) -> str:
    code = (language or "pt").strip().lower()[:2]
    return code if code in {"pt", "en", "it"} else "pt"


def _number_words(value: int, language: str) -> str:
    code = _language_code(language)
    if code == "en":
        return _number_en(value)
    if code == "it":
        return _number_it(value)
    return _number_pt(value)


def _single_digit_word(digit: str, language: str) -> str:
    return _number_words(int(digit), language)


def _integer_words(raw: str, language: str) -> str:
    code = _language_code(language)
    digits = raw.strip() or "0"
    if len(digits) > 4 or int(digits) > 9999:
        return " ".join(_single_digit_word(character, code) for character in digits)
    return _number_words(int(digits), code)


def _decimal_parts_words(
    whole_raw: str,
    fraction_raw: str,
    language: str,
    *,
    comma: bool = False,
) -> str:
    code = _language_code(language)
    whole_words = _integer_words(whole_raw, code)
    fraction_words = " ".join(
        _single_digit_word(character, code) for character in fraction_raw
    )
    if code == "en":
        separator = "point"
    elif comma:
        separator = "virgula"
    else:
        separator = "ponto" if code == "pt" else "punto"
    return f"{whole_words} {separator} {fraction_words}"


def _decimal_words(raw: str, language: str) -> str:
    whole, fraction = raw.split(".", 1)
    return _decimal_parts_words(whole, fraction, language)


def _amount_words(raw: str, language: str) -> str:
    code = _language_code(language)
    text = raw.strip()
    if "," in text:
        whole_raw, fraction = text.split(",", 1)
        if code in {"pt", "it"} and re.fullmatch(
            r"\d{1,3}(?:\.\d{3})+", whole_raw
        ):
            whole_raw = whole_raw.replace(".", "")
        return _decimal_parts_words(whole_raw, fraction, code, comma=True)
    if code in {"pt", "it"} and re.fullmatch(
        r"\d{1,3}(?:\.\d{3})+", text
    ):
        return _integer_words(text.replace(".", ""), code)
    if "." in text:
        whole_raw, fraction = text.split(".", 1)
        return _decimal_parts_words(whole_raw, fraction, code)
    return _integer_words(text, code)


def _replace_currency(text: str, language: str) -> str:
    code = _language_code(language)
    replacements = (
        (_MONEY_BRL_RE, "brl"),
        (_MONEY_EUR_RE, "eur"),
        (_MONEY_USD_RE, "usd"),
    )
    for pattern, kind in replacements:
        label = _CURRENCY_LABELS[kind][code]

        def replace(match: re.Match[str], suffix: str = label) -> str:
            return f"{_amount_words(match.group(1), code)} {suffix}"

        text = pattern.sub(replace, text)
    return text


def _replace_acronyms(text: str, language: str) -> str:
    if _language_code(language) != "pt":
        return text

    def expand(match: re.Match[str]) -> str:
        token = match.group(0)
        mapped = _ACRONYMS.get(token)
        if mapped is not None:
            return mapped
        parts: list[str] = []
        for character in token:
            if character.isdigit():
                parts.append(_single_digit_word(character, "pt"))
            else:
                parts.append(
                    _LETTER_NAMES_PT.get(character.lower(), character.lower())
                )
        return " ".join(parts)

    return _ACRONYM_RE.sub(expand, text)


def normalize_word_for_mms(text: str, language: str = "pt") -> str:
    """Normalize technical text into MMS_FA's lowercase ASCII phonetic words.

    Expands numbers (0..9999), decimal and thousand separators, versions,
    percentages, currencies and technical acronyms, folds diacritics and keeps
    only ``[a-z']`` words separated by single spaces. Pure punctuation returns
    an empty string.
    """
    code = _language_code(language)
    raw = str(text or "").replace("’", "'").replace("‘", "'")
    if not raw.strip():
        return ""

    raw = _replace_currency(raw, code)
    raw = _PERCENT_RE.sub(
        lambda match: (
            f"{_amount_words(match.group(1), code)} {_PERCENT_LABELS[code]}"
        ),
        raw,
    )
    raw = _VERSION_RE.sub(
        lambda match: f"ve {_decimal_words(match.group(1), code)}",
        raw,
    )
    if code in {"pt", "it"}:
        raw = _THOUSANDS_RE.sub(
            lambda match: match.group(0).replace(".", ""),
            raw,
        )
    raw = _COMMA_DECIMAL_RE.sub(
        lambda match: _decimal_parts_words(
            match.group(1),
            match.group(2),
            code,
            comma=True,
        ),
        raw,
    )
    raw = _DECIMAL_RE.sub(
        lambda match: _decimal_words(match.group(1), code),
        raw,
    )
    raw = _replace_acronyms(raw, code)

    words: list[str] = []
    for token in _TOKEN_RE.findall(raw):
        if token.isdigit():
            words.append(_integer_words(token, code))
            continue
        folded = unicodedata.normalize("NFKD", token.casefold())
        cleaned = "".join(
            character
            for character in folded
            if not unicodedata.combining(character)
        )
        cleaned = re.sub(r"[^a-z']+", "", cleaned)
        if cleaned:
            words.append(cleaned)
    return " ".join(" ".join(words).split())
````

## File: src/vf_decup/planner.py
````python
"""Word-Atomic v6.0 cut planner with spacing engine and editorial gates."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np

from . import reports, verify
from .acoustic import (
    BIN_SAMPLES_48K,
    estimate_noise_floor_db,
    snap_coarticulation_cut,
)
from .graph import (
    STOPWORDS,
    STUTTER_STOPLIST,
    _is_enumeration_pair,
    _numbers_match,
    _ordinals_match,
    _tokens,
    _word_token,
)
from .media import load_wav_16k_float32, probe_gap_visual_motion
from .models import (
    SAMPLE_RATE,
    AtomicClip,
    ClipTrim,
    CutMode,
    CutPlan,
    CutSegment,
    CutStats,
    DestructiveDropWarning,
    DiscardRange,
    LongSilentGap,
    MediaInfo,
    RemovedSegment,
    ResidualRepetition,
    ReviewFlag,
    WordGraph,
    WordNode,
    frame_to_sample,
    resolve_spacing,
    sample_to_frame,
)

FRAME_THIRTY_MS_SAMPLES = 30 * (SAMPLE_RATE // 1000)
COARTICULATION_FADE_MIN_MS = 10
HOTWORD_ECHO_STOPWORDS = STOPWORDS | frozenset({"nao", "sem", "nem", "nunca"})
ANAPHORIC_PRONOUNS = frozenset(
    {"ele", "ela", "eles", "elas", "isso", "isto", "esse", "essa", "este", "esta"}
)
REVIEW_FLAG_BY_CLIP_FLAG = {
    "INTERNAL_STUTTER": "internal_stutter",
    "NON_SPEECH_AUDIO": "non_speech_audio",
    "INTERNAL_RESTART": "internal_restart",
    "EMPTY_ASR_CHECK": "empty_asr_check",
}


class PlannerError(RuntimeError):
    """Raised when a plan cannot be built from the work directory."""


@dataclass
class _NonSpeechUnit:
    clip_id: int
    start_sample: int
    end_sample: int
    peak_db: float = -20.0
    dropped: bool = False
    drop_reason: str | None = None

    @property
    def acoustic_start_sample(self) -> int:
        return self.start_sample

    @property
    def acoustic_end_sample(self) -> int:
        return self.end_sample

    @property
    def is_sentence_end(self) -> bool:
        return False

    @property
    def is_non_speech(self) -> bool:
        return True


@dataclass
class _Span:
    unit_indices: list[int]
    start_sample: int
    end_sample: int
    first_word_start_sample: int
    last_word_end_sample: int
    fade_in_samples: int = 0
    fade_out_samples: int = 0
    forced_cut_in: bool = False
    forced_cut_out: bool = False


@dataclass
class _PlannerState:
    manual_drop_ids: set[int] = field(default_factory=set)
    manual_drop_word_ids: set[int] = field(default_factory=set)
    keep_clip_ids: set[int] = field(default_factory=set)
    confirm_drop_clip_ids: set[int] = field(default_factory=set)
    confirm_verify_clip_ids: set[int] = field(default_factory=set)
    trims: list[ClipTrim] = field(default_factory=list)
    discard_ranges: list[DiscardRange] = field(default_factory=list)
    extra_dropped_word_ids: set[int] = field(default_factory=set)


def _ms_to_samples(ms: int) -> int:
    return int(ms) * (SAMPLE_RATE // 1000)


def _clamp_sample(value: int, upper: int) -> int:
    return max(0, min(int(value), max(0, upper)))


def _is_non_speech_unit(unit: object) -> bool:
    return isinstance(unit, _NonSpeechUnit)


def _unit_is_sentence_end(unit: object) -> bool:
    if _is_non_speech_unit(unit):
        return False
    return bool(getattr(unit, "is_sentence_end", False))


def _row_tokens(text: str) -> list[str]:
    return _tokens(text)


def _word_text_tokens(word: WordNode) -> list[str]:
    tokens = _tokens(word.text)
    if tokens:
        return tokens
    return _tokens(word.norm_text)


def _normalize_expected(text: str) -> str:
    return "".join(_row_tokens(text))


def _word_matches_expected(word: WordNode, expected: str | None) -> bool:
    if expected is None:
        return True
    expected_norm = _normalize_expected(expected)
    candidates = {
        _normalize_expected(word.text),
        _normalize_expected(word.norm_text),
        "".join(_word_text_tokens(word)),
    }
    return expected_norm in candidates


def _is_markup_word(word: WordNode) -> bool:
    return bool(_normalize_expected(word.text))


def _upsert_trims(trims: Sequence[ClipTrim], incoming: Sequence[ClipTrim]) -> list[ClipTrim]:
    order: list[int] = []
    mapping: dict[int, ClipTrim] = {}
    for trim in trims:
        if trim.clip_id not in mapping:
            order.append(trim.clip_id)
        mapping[trim.clip_id] = trim
    for trim in incoming:
        if trim.clip_id not in mapping:
            order.append(trim.clip_id)
        mapping[trim.clip_id] = trim
    return [mapping[clip_id] for clip_id in order]


def _verify_settings(work: Path) -> tuple[str, str, str | None]:
    language = "pt"
    model_size = "large-v3"
    hotwords: str | None = None
    transcript_path = work / "transcript.json"
    if not transcript_path.is_file():
        return language, model_size, hotwords
    try:
        payload = json.loads(transcript_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return language, model_size, hotwords
    if not isinstance(payload, dict):
        return language, model_size, hotwords
    raw_language = payload.get("language")
    if isinstance(raw_language, str) and raw_language:
        language = raw_language
    raw_model = payload.get("model_size")
    if isinstance(raw_model, str) and raw_model:
        model_size = raw_model
    raw_hotwords = payload.get("hotwords_used")
    if isinstance(raw_hotwords, str) and raw_hotwords:
        hotwords = raw_hotwords
    return language, model_size, hotwords


def _verify_cached_hit(work: Path, signature: str, *, force_verify: bool) -> bool:
    if force_verify:
        return False
    report_path = work / "verify_report.json"
    if not report_path.is_file():
        return False
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(payload, dict) and payload.get("plan_signature") == signature


def _load_work(work: Path) -> tuple[MediaInfo, WordGraph, np.ndarray, np.ndarray]:
    if not work.is_dir():
        raise PlannerError(f"work_dir does not exist: {work}")
    media_path = work / "media.json"
    graph_path = work / "word_graph.json"
    if not media_path.is_file():
        raise PlannerError(f"media.json not found in {work}; run cut_analyze first")
    if not graph_path.is_file():
        raise PlannerError(
            f"word_graph.json not found in {work}; run cut_analyze first"
        )
    try:
        media = MediaInfo.model_validate_json(
            media_path.read_text(encoding="utf-8-sig")
        )
        graph = WordGraph.model_validate_json(
            graph_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError) as exc:
        raise PlannerError(f"invalid work directory metadata: {exc}") from exc

    rms_path = work / "rms_10ms.npy"
    if rms_path.is_file():
        rms = np.asarray(
            np.load(rms_path, allow_pickle=False),
            dtype=np.float64,
        ).ravel()
    else:
        bins = max(1, (graph.duration_samples + BIN_SAMPLES_48K - 1) // BIN_SAMPLES_48K)
        rms = np.full(bins, -80.0, dtype=np.float64)
    hf_path = work / "hf_rms_10ms.npy"
    if hf_path.is_file():
        hf_rms = np.asarray(
            np.load(hf_path, allow_pickle=False),
            dtype=np.float64,
        ).ravel()
    else:
        hf_rms = np.full(len(rms), -80.0, dtype=np.float64)
    return media, graph, rms, hf_rms


def _load_previous_plan(work: Path) -> CutPlan | None:
    plan_path = work / "cut_plan.json"
    if not plan_path.is_file():
        return None
    try:
        return CutPlan.model_validate_json(plan_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise PlannerError(f"cannot merge invalid cut_plan.json: {exc}") from exc


def _prepare_state(
    *,
    work: Path,
    update_mode: str,
    discard_clip_ids: Sequence[int] | None,
    discard_word_ids: Sequence[int] | None = None,
    confirm_keep_clip_ids: Sequence[int] | None,
    add_discard_clip_ids: Sequence[int],
    remove_discard_clip_ids: Sequence[int],
    add_discard_word_ids: Sequence[int] = (),
    remove_discard_word_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int],
    confirm_drop_clip_ids: Sequence[int] | None,
    add_confirm_drop_clip_ids: Sequence[int],
    confirm_verify_clip_ids: Sequence[int] | None,
    add_confirm_verify_clip_ids: Sequence[int],
    trim_clips: Sequence[ClipTrim] | None,
    add_trim_clips: Sequence[ClipTrim],
    remove_trim_clip_ids: Sequence[int],
    discard_ranges: Sequence[DiscardRange] | None,
) -> _PlannerState:
    if update_mode not in {"replace", "merge"}:
        raise PlannerError(f"unknown update_mode: {update_mode!r}")
    previous = _load_previous_plan(work) if update_mode == "merge" else None
    state = _PlannerState()
    if previous is not None:
        state.manual_drop_ids.update(previous.dropped_clip_ids)
        state.manual_drop_word_ids.update(previous.dropped_word_ids)
        state.keep_clip_ids.update(previous.confirmed_keep_clip_ids)
        state.confirm_drop_clip_ids.update(previous.confirm_drop_clip_ids)
        state.confirm_verify_clip_ids.update(previous.confirm_verify_clip_ids)
        state.trims = list(previous.applied_trims)
        state.discard_ranges = [
            DiscardRange(
                start_sample=item.source_in_sample,
                end_sample=item.source_out_sample,
                reason="range",
            )
            for item in previous.removed_segments
            if item.reason == "range"
        ]
    else:
        state.manual_drop_ids.update(int(item) for item in (discard_clip_ids or ()))
        state.manual_drop_word_ids.update(
            int(item) for item in (discard_word_ids or ())
        )
        state.keep_clip_ids.update(int(item) for item in (confirm_keep_clip_ids or ()))
        state.confirm_drop_clip_ids.update(
            int(item) for item in (confirm_drop_clip_ids or ())
        )
        state.confirm_verify_clip_ids.update(
            int(item) for item in (confirm_verify_clip_ids or ())
        )
        state.trims = list(trim_clips or ())
        state.discard_ranges = list(discard_ranges or ())

    if update_mode == "merge":
        state.manual_drop_ids.update(int(item) for item in (discard_clip_ids or ()))
        state.manual_drop_word_ids.update(
            int(item) for item in (discard_word_ids or ())
        )
        if trim_clips:
            state.trims = _upsert_trims(state.trims, trim_clips)
        if discard_ranges:
            state.discard_ranges.extend(discard_ranges)
    state.manual_drop_ids.update(int(item) for item in add_discard_clip_ids)
    state.manual_drop_ids.difference_update(int(item) for item in remove_discard_clip_ids)
    state.manual_drop_word_ids.update(int(item) for item in add_discard_word_ids)
    state.manual_drop_word_ids.difference_update(
        int(item) for item in remove_discard_word_ids
    )
    state.keep_clip_ids.update(int(item) for item in add_confirm_keep_clip_ids)
    state.confirm_drop_clip_ids.update(int(item) for item in add_confirm_drop_clip_ids)
    state.confirm_verify_clip_ids.update(
        int(item) for item in add_confirm_verify_clip_ids
    )
    remove_trims = {int(item) for item in remove_trim_clip_ids}
    state.trims = [trim for trim in state.trims if trim.clip_id not in remove_trims]
    state.trims = _upsert_trims(state.trims, add_trim_clips)
    seen_ranges: set[tuple[int, int]] = set()
    unique_ranges: list[DiscardRange] = []
    for discard_range in state.discard_ranges:
        key = discard_range.to_samples(SAMPLE_RATE)
        if key in seen_ranges:
            continue
        seen_ranges.add(key)
        unique_ranges.append(discard_range)
    state.discard_ranges = unique_ranges
    state.manual_drop_ids.difference_update(state.keep_clip_ids)
    return state


def _clip_words(
    word_nodes: Sequence[WordNode],
) -> dict[int, list[WordNode]]:
    by_clip: dict[int, list[WordNode]] = {}
    for word in word_nodes:
        by_clip.setdefault(word.clip_id, []).append(word)
    for clip_id, words in by_clip.items():
        by_clip[clip_id] = sorted(
            words,
            key=lambda item: (item.index_in_clip, item.word_id),
        )
    return by_clip


def _validate_and_apply_trims(
    word_nodes: list[WordNode],
    clips: Sequence[AtomicClip],
    trims: Sequence[ClipTrim],
) -> list[ClipTrim]:
    by_clip = _clip_words(word_nodes)
    known_clips = {clip.clip_id for clip in clips}
    validated: list[ClipTrim] = []
    for trim in trims:
        if trim.clip_id not in known_clips or trim.clip_id not in by_clip:
            raise PlannerError(
                f"trim_index_out_of_range: clip {trim.clip_id} has no words"
            )
        clip_words = by_clip[trim.clip_id]
        count = len(clip_words)
        start_index = trim.trim_start_at_word_index
        end_index = trim.trim_end_before_word_index
        if start_index is not None:
            if start_index < 0 or start_index >= count:
                raise PlannerError(
                    f"trim_index_out_of_range: clip {trim.clip_id} "
                    f"start={start_index} len={count}"
                )
            if not _word_matches_expected(
                clip_words[start_index],
                trim.expected_start_word,
            ):
                raise PlannerError(
                    f"trim_word_mismatch: clip {trim.clip_id} expected "
                    f"{trim.expected_start_word!r} at {start_index}, "
                    f"got {clip_words[start_index].text!r}"
                )
        if end_index is not None:
            if end_index < 0 or end_index > count:
                raise PlannerError(
                    f"trim_index_out_of_range: clip {trim.clip_id} "
                    f"end_before={end_index} len={count}"
                )
            if end_index < count:
                if not _word_matches_expected(
                    clip_words[end_index],
                    trim.expected_end_before_word,
                ):
                    raise PlannerError(
                        f"trim_word_mismatch: clip {trim.clip_id} expected "
                        f"{trim.expected_end_before_word!r} at {end_index}, "
                        f"got {clip_words[end_index].text!r}"
                    )
            elif trim.expected_end_before_word is not None:
                raise PlannerError(
                    f"trim_word_mismatch: clip {trim.clip_id} expected "
                    f"{trim.expected_end_before_word!r} at {end_index}, "
                    "but clip has no such word"
                )
        if (
            start_index is not None
            and end_index is not None
            and start_index >= end_index
        ):
            raise PlannerError(
                f"trim_bounds_conflict: clip {trim.clip_id} "
                f"start={start_index} end_before={end_index}"
            )
        exclusions: list[tuple[int, int]] = []
        for excision in trim.excise_ranges:
            start = excision.start_word_index
            end = excision.end_before_word_index
            if start < 0 or end > count or start >= end:
                raise PlannerError(
                    f"trim_index_out_of_range: clip {trim.clip_id} "
                    f"excision [{start}, {end}) len={count}"
                )
            if not _word_matches_expected(
                clip_words[start],
                excision.expected_start_word,
            ):
                raise PlannerError(
                    f"trim_word_mismatch: clip {trim.clip_id} expected "
                    f"{excision.expected_start_word!r} at {start}, "
                    f"got {clip_words[start].text!r}"
                )
            if excision.expected_end_before_word is not None:
                if end >= count or not _word_matches_expected(
                    clip_words[end],
                    excision.expected_end_before_word,
                ):
                    got = clip_words[end].text if end < count else None
                    raise PlannerError(
                        f"trim_word_mismatch: clip {trim.clip_id} expected "
                        f"{excision.expected_end_before_word!r} at {end}, "
                        f"got {got!r}"
                    )
            exclusions.append((start, end))
        exclusions.sort()
        for previous, current in zip(exclusions, exclusions[1:], strict=False):
            if current[0] < previous[1]:
                raise PlannerError(
                    f"overlapping_excisions: clip {trim.clip_id} "
                    f"{previous} overlaps {current}"
                )
        for index, word in enumerate(clip_words):
            dropped = False
            if start_index is not None and index < start_index:
                dropped = True
            if end_index is not None and index >= end_index:
                dropped = True
            if any(start <= index < end for start, end in exclusions):
                dropped = True
            if dropped and not word.dropped:
                word.dropped = True
                word.drop_reason = "trim"
        validated.append(trim)
    return validated


def _auto_drop_retakes(
    word_nodes: list[WordNode],
    clips: Sequence[AtomicClip],
    keep_clip_ids: set[int],
) -> int:
    speech_clips = sorted(
        (clip for clip in clips if clip.kind == "speech"),
        key=lambda item: item.start_sample,
    )
    groups: dict[int, list[AtomicClip]] = {}
    for clip in speech_clips:
        if clip.retake_group is not None:
            groups.setdefault(clip.retake_group, []).append(clip)
    dropped_clips = 0
    for group_clips in groups.values():
        if len(group_clips) < 2:
            continue
        last_clip = group_clips[-1]
        last_word_ids = [
            word.word_id for word in word_nodes if word.clip_id == last_clip.clip_id
        ]
        last_tokens = [
            token
            for word_id in last_word_ids
            for token in _word_text_tokens(word_nodes[word_id])
        ]
        if len(last_tokens) < 5:
            continue
        for clip in group_clips[:-1]:
            if clip.clip_id in keep_clip_ids:
                continue
            clip_word_ids = [
                word.word_id for word in word_nodes if word.clip_id == clip.clip_id
            ]
            clip_tokens = [
                token
                for word_id in clip_word_ids
                for token in _word_text_tokens(word_nodes[word_id])
            ]
            if len(clip_tokens) < 5:
                continue
            ratio = SequenceMatcher(
                None,
                " ".join(clip_tokens),
                " ".join(last_tokens),
                autojunk=False,
            ).ratio()
            if ratio < 0.94:
                continue
            for word_id in clip_word_ids:
                word = word_nodes[word_id]
                if not word.dropped:
                    word.dropped = True
                    word.drop_reason = "retake"
            dropped_clips += 1
    return dropped_clips


def _mark_span_edges(
    *,
    first_unit: Any,
    last_unit: Any,
    dropped_before: Sequence[Any],
    dropped_after: Sequence[Any],
    edge_guard: int,
    crossfade_ms: int,
    rms: np.ndarray,
    media_samples: int,
) -> tuple[int, int, int, int, bool, bool]:
    crossfade = _ms_to_samples(crossfade_ms)
    left_ext = min(edge_guard, max(0, first_unit.acoustic_start_sample))
    fade_in = 0
    forced_in = False
    if dropped_before:
        previous_dropped = max(
            dropped_before,
            key=lambda item: item.acoustic_end_sample,
        )
        gap = (
            first_unit.acoustic_start_sample
            - previous_dropped.acoustic_end_sample
        )
        left_ext = min(edge_guard, max(0, gap))
        if gap < FRAME_THIRTY_MS_SAMPLES:
            min_sample = max(0, previous_dropped.acoustic_end_sample)
            max_sample = first_unit.acoustic_start_sample
            target = first_unit.acoustic_start_sample - left_ext
            if max_sample > min_sample:
                target = max(min_sample, min(target, max_sample))
                snapped = snap_coarticulation_cut(
                    target,
                    rms,
                    window_ms=25,
                    min_sample=min_sample,
                    max_sample=max_sample,
                )
                left_ext = max(0, first_unit.acoustic_start_sample - snapped)
            fade_in = max(crossfade, _ms_to_samples(COARTICULATION_FADE_MIN_MS))
            forced_in = True
        else:
            fade_in = 0
    start_sample = _clamp_sample(
        first_unit.acoustic_start_sample - left_ext,
        media_samples,
    )

    right_ext = min(
        edge_guard,
        max(0, media_samples - last_unit.acoustic_end_sample),
    )
    fade_out = 0
    forced_out = False
    if dropped_after:
        following_dropped = min(
            dropped_after,
            key=lambda item: item.acoustic_start_sample,
        )
        gap = (
            following_dropped.acoustic_start_sample
            - last_unit.acoustic_end_sample
        )
        right_ext = min(edge_guard, max(0, gap))
        if gap < FRAME_THIRTY_MS_SAMPLES:
            min_sample = last_unit.acoustic_end_sample
            max_sample = max(min_sample, following_dropped.acoustic_start_sample)
            target = last_unit.acoustic_end_sample + right_ext
            if max_sample > min_sample:
                target = max(min_sample, min(target, max_sample))
                snapped = snap_coarticulation_cut(
                    target,
                    rms,
                    window_ms=25,
                    min_sample=min_sample,
                    max_sample=max_sample,
                )
                right_ext = max(0, snapped - last_unit.acoustic_end_sample)
            fade_out = max(
                crossfade,
                _ms_to_samples(COARTICULATION_FADE_MIN_MS),
            )
            forced_out = True
        else:
            fade_out = 0
    end_sample = _clamp_sample(
        max(start_sample + 1, last_unit.acoustic_end_sample + right_ext),
        media_samples,
    )
    return start_sample, end_sample, fade_in, fade_out, forced_in, forced_out


def _build_spans(
    units: Sequence[Any],
    *,
    spacing: Any,
    rms: np.ndarray,
    media_samples: int,
) -> list[_Span]:
    kept_indices = [
        index for index, unit in enumerate(units) if not unit.dropped
    ]
    if not kept_indices:
        raise PlannerError("no kept units after discards")
    edge_guard = _ms_to_samples(spacing.edge_guard_ms)
    min_cut = _ms_to_samples(spacing.min_cut_silence_ms)
    word_min_cut = _ms_to_samples(spacing.word_gap_ms)
    sentence_min_cut = _ms_to_samples(spacing.sentence_gap_ms)
    crossfade_ms = int(spacing.crossfade_ms)

    first_index = kept_indices[0]
    first_unit = units[first_index]
    leading_dropped = [
        units[index]
        for index in range(0, first_index)
        if units[index].dropped
    ]
    span_start, _unused_end, fade_in, _unused_out, forced_in, _ = _mark_span_edges(
        first_unit=first_unit,
        last_unit=first_unit,
        dropped_before=leading_dropped,
        dropped_after=(),
        edge_guard=edge_guard,
        crossfade_ms=crossfade_ms,
        rms=rms,
        media_samples=media_samples,
    )
    current_indices = [first_index]
    current_start = span_start
    current_fade_in = fade_in
    current_forced_in = forced_in
    spans: list[_Span] = []

    for previous_index, current_index in zip(
        kept_indices,
        kept_indices[1:],
        strict=False,
    ):
        previous_unit = units[previous_index]
        current_unit = units[current_index]
        between = [
            units[index]
            for index in range(previous_index + 1, current_index)
            if units[index].dropped
        ]
        previous_end = int(previous_unit.acoustic_end_sample)
        current_start_sample = int(current_unit.acoustic_start_sample)
        raw_gap = current_start_sample - previous_end
        should_break = bool(between) or raw_gap >= min_cut
        if not should_break:
            current_indices.append(current_index)
            continue

        target_gap = (
            sentence_min_cut
            if (
                _unit_is_sentence_end(previous_unit)
                or _is_non_speech_unit(previous_unit)
                or _is_non_speech_unit(current_unit)
            )
            else word_min_cut
        )
        half = target_gap // 2
        if target_gap >= 2 * edge_guard:
            desired_left = half
            desired_right = target_gap - half
        else:
            desired_left = max(edge_guard, half)
            desired_right = max(edge_guard, target_gap - half)
        if between:
            first_dropped = min(
                between,
                key=lambda item: item.acoustic_start_sample,
            )
            last_dropped = max(
                between,
                key=lambda item: item.acoustic_end_sample,
            )
            available_right = max(
                0,
                int(first_dropped.acoustic_start_sample) - previous_end,
            )
            available_left = max(
                0,
                current_start_sample - int(last_dropped.acoustic_end_sample),
            )
        else:
            available_right = max(0, raw_gap)
            available_left = max(0, raw_gap)
        left_ext = min(desired_left, available_right)
        right_ext = min(desired_right, available_left)
        if not between and left_ext + right_ext > max(0, raw_gap):
            left_ext = min(left_ext, max(0, raw_gap))
            right_ext = max(0, min(right_ext, max(0, raw_gap) - left_ext))
        left_fade = _ms_to_samples(crossfade_ms)
        right_fade = _ms_to_samples(crossfade_ms)
        forced_out = False
        forced_in_next = False
        if between:
            first_dropped = min(
                between,
                key=lambda item: item.acoustic_start_sample,
            )
            last_dropped = max(
                between,
                key=lambda item: item.acoustic_end_sample,
            )
            if (
                int(first_dropped.acoustic_start_sample)
                - previous_end
                < FRAME_THIRTY_MS_SAMPLES
            ):
                min_sample = previous_end
                max_sample = max(
                    min_sample,
                    int(first_dropped.acoustic_start_sample),
                )
                target = previous_end + left_ext
                if max_sample > min_sample:
                    snapped = snap_coarticulation_cut(
                        max(min_sample, min(target, max_sample)),
                        rms,
                        window_ms=25,
                        min_sample=min_sample,
                        max_sample=max_sample,
                    )
                    left_ext = max(0, snapped - previous_end)
                left_fade = max(
                    left_fade,
                    _ms_to_samples(COARTICULATION_FADE_MIN_MS),
                )
                forced_out = True
            if (
                current_start_sample
                - int(last_dropped.acoustic_end_sample)
                < FRAME_THIRTY_MS_SAMPLES
            ):
                min_sample = max(0, int(last_dropped.acoustic_end_sample))
                max_sample = current_start_sample
                target = current_start_sample - right_ext
                if max_sample > min_sample:
                    snapped = snap_coarticulation_cut(
                        max(min_sample, min(target, max_sample)),
                        rms,
                        window_ms=25,
                        min_sample=min_sample,
                        max_sample=max_sample,
                    )
                    right_ext = max(0, current_start_sample - snapped)
                right_fade = max(
                    right_fade,
                    _ms_to_samples(COARTICULATION_FADE_MIN_MS),
                )
                forced_in_next = True
        span_end = _clamp_sample(
            max(
                current_start + 1,
                previous_end + left_ext,
            ),
            media_samples,
        )
        spans.append(
            _Span(
                unit_indices=list(current_indices),
                start_sample=current_start,
                end_sample=span_end,
                first_word_start_sample=int(
                    units[current_indices[0]].acoustic_start_sample
                ),
                last_word_end_sample=previous_end,
                fade_in_samples=current_fade_in,
                fade_out_samples=left_fade,
                forced_cut_in=current_forced_in,
                forced_cut_out=forced_out,
            )
        )
        current_indices = [current_index]
        current_start = _clamp_sample(
            current_start_sample - right_ext,
            media_samples,
        )
        current_fade_in = right_fade
        current_forced_in = forced_in_next

    last_index = kept_indices[-1]
    last_unit = units[last_index]
    trailing_dropped = [
        units[index]
        for index in range(last_index + 1, len(units))
        if units[index].dropped
    ]
    (
        _unused_start,
        span_end,
        _unused_in,
        fade_out,
        _,
        forced_out,
    ) = _mark_span_edges(
        first_unit=last_unit,
        last_unit=last_unit,
        dropped_before=(),
        dropped_after=trailing_dropped,
        edge_guard=edge_guard,
        crossfade_ms=crossfade_ms,
        rms=rms,
        media_samples=media_samples,
    )
    span_end = _clamp_sample(max(current_start + 1, span_end), media_samples)
    spans.append(
        _Span(
            unit_indices=list(current_indices),
            start_sample=current_start,
            end_sample=span_end,
            first_word_start_sample=int(
                units[current_indices[0]].acoustic_start_sample
            ),
            last_word_end_sample=int(last_unit.acoustic_end_sample),
            fade_in_samples=current_fade_in,
            fade_out_samples=fade_out,
            forced_cut_in=current_forced_in,
            forced_cut_out=forced_out,
        )
    )
    return spans


def _sample_to_frame_floor(sample: int, fps_num: int, fps_den: int) -> int:
    denominator = SAMPLE_RATE * fps_den
    return (max(0, int(sample)) * fps_num) // denominator


def _sample_to_frame_ceil(sample: int, fps_num: int, fps_den: int) -> int:
    denominator = SAMPLE_RATE * fps_den
    numerator = max(0, int(sample)) * fps_num
    return -(-numerator // denominator)


def _rms_at_sample(rms_db_10ms: np.ndarray, sample: int) -> float:
    if rms_db_10ms.size == 0:
        return float("-inf")
    index = max(
        0,
        min(int(sample) // BIN_SAMPLES_48K, rms_db_10ms.size - 1),
    )
    value = float(rms_db_10ms[index])
    return value if np.isfinite(value) else float("-inf")


def _merge_frame_spans(
    spans: Sequence[_Span],
    frames_in: Sequence[int],
    frames_out: Sequence[int],
) -> tuple[list[_Span], list[int], list[int]]:
    merged_spans: list[_Span] = []
    merged_in: list[int] = []
    merged_out: list[int] = []
    for span, frame_in, frame_out in zip(
        spans,
        frames_in,
        frames_out,
        strict=False,
    ):
        if merged_spans and merged_out[-1] >= frame_in:
            previous = merged_spans[-1]
            merged_spans[-1] = _Span(
                unit_indices=[*previous.unit_indices, *span.unit_indices],
                start_sample=min(previous.start_sample, span.start_sample),
                end_sample=max(previous.end_sample, span.end_sample),
                first_word_start_sample=previous.first_word_start_sample,
                last_word_end_sample=span.last_word_end_sample,
                fade_in_samples=previous.fade_in_samples,
                fade_out_samples=span.fade_out_samples,
                forced_cut_in=previous.forced_cut_in,
                forced_cut_out=span.forced_cut_out,
            )
            merged_in[-1] = min(merged_in[-1], frame_in)
            merged_out[-1] = max(merged_out[-1], frame_out)
        else:
            merged_spans.append(span)
            merged_in.append(frame_in)
            merged_out.append(frame_out)
    return merged_spans, merged_in, merged_out


def _quantize_spans(
    spans: Sequence[_Span],
    media: MediaInfo,
    *,
    rms: np.ndarray,
    spacing: Any,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
) -> tuple[list[CutSegment], CutStats]:
    fps_num = media.fps_num
    fps_den = media.fps_den
    total_frames = media.total_frames
    media_samples = max(1, media.duration_samples)
    frames_in: list[int] = []
    frames_out: list[int] = []
    for span in spans:
        start = _clamp_sample(span.start_sample, media_samples)
        end = _clamp_sample(span.end_sample, media_samples)
        if end <= start:
            end = min(media_samples, start + 1)
        cand_in = sample_to_frame(start, fps_num, fps_den)
        if frame_to_sample(cand_in, fps_num, fps_den) > span.first_word_start_sample:
            start_frame = _sample_to_frame_floor(start, fps_num, fps_den)
        else:
            start_frame = cand_in
        cand_out = sample_to_frame(end, fps_num, fps_den)
        if frame_to_sample(cand_out, fps_num, fps_den) < span.last_word_end_sample:
            end_frame = _sample_to_frame_ceil(end, fps_num, fps_den)
        else:
            end_frame = cand_out
        if total_frames > 0:
            start_frame = max(0, min(start_frame, total_frames - 1))
            end_frame = max(0, min(end_frame, total_frames))
            if end_frame <= start_frame:
                end_frame = min(total_frames, start_frame + 1)
                if end_frame <= start_frame:
                    start_frame = max(0, end_frame - 1)
        else:
            start_frame = max(0, start_frame)
            end_frame = max(start_frame + 1, end_frame)
        if end_frame <= start_frame:
            end_frame = start_frame + 1
        frames_in.append(start_frame)
        frames_out.append(end_frame)

    quantized_spans, frames_in, frames_out = _merge_frame_spans(
        spans,
        frames_in,
        frames_out,
    )
    for index in range(1, len(quantized_spans)):
        removed = max(
            0,
            quantized_spans[index].start_sample
            - quantized_spans[index - 1].end_sample,
        )
        skip_frames = sample_to_frame(removed, fps_num, fps_den)
        current_skip = frames_in[index] - frames_out[index - 1]
        delta = skip_frames - current_skip
        if delta == 0:
            continue
        a_adj = (delta + 1) // 2
        b_adj = delta // 2
        frames_in[index] += a_adj
        frames_out[index - 1] -= b_adj
        frames_in[index] = max(
            0,
            min(frames_in[index], max(0, total_frames - 1)),
        )
        frames_out[index - 1] = max(
            0,
            min(frames_out[index - 1], total_frames),
        )
    for index, span in enumerate(quantized_spans):
        max_start_frame = _sample_to_frame_floor(
            max(0, span.first_word_start_sample),
            fps_num,
            fps_den,
        )
        min_end_frame = _sample_to_frame_ceil(
            max(0, span.last_word_end_sample),
            fps_num,
            fps_den,
        )
        if frames_in[index] > max_start_frame:
            frames_in[index] = max_start_frame
        if frames_out[index] < min_end_frame:
            frames_out[index] = min_end_frame
        if total_frames > 0:
            frames_in[index] = max(
                0,
                min(frames_in[index], max(0, total_frames - 1)),
            )
            frames_out[index] = max(
                0,
                min(frames_out[index], total_frames),
            )
            if frames_out[index] <= frames_in[index]:
                frames_out[index] = min(total_frames, frames_in[index] + 1)
                if frames_out[index] <= frames_in[index]:
                    frames_in[index] = max(0, frames_out[index] - 1)
        else:
            if frames_out[index] <= frames_in[index]:
                frames_out[index] = frames_in[index] + 1
        if index > 0 and frames_in[index] < frames_out[index - 1]:
            frames_in[index] = frames_out[index - 1]
            if frames_out[index] <= frames_in[index]:
                frames_out[index] = min(
                    total_frames,
                    frames_in[index] + 1,
                )
    quantized_spans, frames_in, frames_out = _merge_frame_spans(
        quantized_spans,
        frames_in,
        frames_out,
    )
    for index in range(len(quantized_spans)):
        if frames_out[index] <= frames_in[index]:
            frames_out[index] = min(total_frames, frames_in[index] + 1)
            if frames_out[index] <= frames_in[index]:
                frames_in[index] = max(0, frames_out[index] - 1)

    timeline_in_frames: list[int] = []
    timeline_out_frames: list[int] = []
    cursor_frame = 0
    for index in range(len(quantized_spans)):
        duration_frames = frames_out[index] - frames_in[index]
        timeline_in_frames.append(cursor_frame)
        timeline_out_frames.append(cursor_frame + duration_frames)
        cursor_frame += duration_frames

    noise_floor_db = estimate_noise_floor_db(rms)
    segments: list[CutSegment] = []
    previous_audio_out: int | None = None
    for index, span in enumerate(quantized_spans):
        timeline_in = timeline_in_frames[index]
        timeline_out = timeline_out_frames[index]
        source_in = frames_in[index]
        video_shift = frame_to_sample(
            timeline_in,
            fps_num,
            fps_den,
        ) - frame_to_sample(source_in, fps_num, fps_den)
        audio_timeline_in = 0 if previous_audio_out is None else previous_audio_out
        audio_source_in = audio_timeline_in - video_shift
        if audio_source_in < 0:
            audio_source_in = 0
        desired_duration = max(1, span.end_sample - span.start_sample)
        audio_source_out = min(media_samples, audio_source_in + desired_duration)
        if audio_source_out <= audio_source_in:
            audio_source_out = audio_source_in + 1
        audio_timeline_out = audio_source_out + (
            audio_timeline_in - audio_source_in
        )
        if audio_timeline_out <= audio_timeline_in:
            audio_timeline_out = audio_timeline_in + 1
            audio_source_out = audio_timeline_out - (
                audio_timeline_in - audio_source_in
            )
        duration_audio = audio_source_out - audio_source_in
        fade_in = min(span.fade_in_samples, max(0, duration_audio - 1))
        fade_out = min(span.fade_out_samples, max(0, duration_audio - fade_in))
        source_in_sample = frame_to_sample(source_in, fps_num, fps_den)
        source_out_sample = frame_to_sample(frames_out[index], fps_num, fps_den)
        force_fade_in = bool(span.forced_cut_in) or (
            _rms_at_sample(rms, source_in_sample)
            > noise_floor_db + 12.0
        )
        force_fade_out = bool(span.forced_cut_out) or (
            _rms_at_sample(rms, source_out_sample)
            > noise_floor_db + 12.0
        )
        segments.append(
            CutSegment(
                clip_id=f"s{index + 1}",
                source_in_frame=source_in,
                source_out_frame=frames_out[index],
                timeline_in_frame=timeline_in,
                timeline_out_frame=timeline_out,
                audio_source_in_sample=audio_source_in,
                audio_source_out_sample=audio_source_out,
                audio_timeline_in_sample=audio_timeline_in,
                audio_timeline_out_sample=audio_timeline_out,
                fade_in_samples=fade_in,
                fade_out_samples=fade_out,
                first_word_start_sample=max(0, span.first_word_start_sample),
                last_word_end_sample=max(
                    max(0, span.first_word_start_sample),
                    span.last_word_end_sample,
                ),
                applied_join_in="hard",
                force_fade_in=force_fade_in,
                force_fade_out=force_fade_out,
            )
        )
        previous_audio_out = audio_timeline_out

    total_timeline_samples = frame_to_sample(
        timeline_out_frames[-1],
        fps_num,
        fps_den,
    )
    if segments:
        last_segment = segments[-1]
        delta = total_timeline_samples - last_segment.audio_timeline_out_sample
        adjusted_out = last_segment.audio_source_out_sample + delta
        if (
            adjusted_out > last_segment.audio_source_in_sample
            and adjusted_out >= last_segment.last_word_end_sample
            and adjusted_out <= media_samples
        ):
            last_segment.audio_source_out_sample = adjusted_out
            last_segment.audio_timeline_out_sample = total_timeline_samples
            duration_audio = (
                last_segment.audio_source_out_sample
                - last_segment.audio_source_in_sample
            )
            last_segment.fade_out_samples = min(
                last_segment.fade_out_samples,
                max(0, duration_audio - last_segment.fade_in_samples),
            )

    applied_offsets = 0
    skipped_offsets = 0
    offset_samples = _ms_to_samples(cut_offset_ms)
    if cut_mode != "hard" and offset_samples > 0:
        for index in range(1, len(segments)):
            previous = segments[index - 1]
            current = segments[index]
            if cut_mode == "j_cut":
                new_boundary = previous.audio_timeline_out_sample - offset_samples
                new_previous_out = previous.audio_source_out_sample - offset_samples
                new_current_in = current.audio_source_in_sample - offset_samples
                can_apply = (
                    new_current_in >= 0
                    and new_previous_out >= previous.last_word_end_sample
                    and new_boundary > previous.audio_timeline_in_sample
                    and new_current_in < current.audio_source_out_sample
                )
                if can_apply:
                    previous.audio_source_out_sample = new_previous_out
                    previous.audio_timeline_out_sample = new_boundary
                    current.audio_source_in_sample = new_current_in
                    current.audio_timeline_in_sample = new_boundary
                    current.applied_join_in = "j_cut"
                    applied_offsets += 1
                else:
                    skipped_offsets += 1
            elif cut_mode == "l_cut":
                new_boundary = previous.audio_timeline_out_sample + offset_samples
                new_previous_out = previous.audio_source_out_sample + offset_samples
                new_current_in = current.audio_source_in_sample + offset_samples
                can_apply = (
                    new_previous_out <= media_samples
                    and new_current_in <= current.first_word_start_sample
                    and new_current_in < current.audio_source_out_sample
                    and new_boundary < current.audio_timeline_out_sample
                    and new_boundary > previous.audio_timeline_in_sample
                )
                if can_apply:
                    previous.audio_source_out_sample = new_previous_out
                    previous.audio_timeline_out_sample = new_boundary
                    current.audio_source_in_sample = new_current_in
                    current.audio_timeline_in_sample = new_boundary
                    current.applied_join_in = "l_cut"
                    applied_offsets += 1
                else:
                    skipped_offsets += 1

    stats = CutStats(
        segment_count=len(segments),
        applied_offsets_count=applied_offsets,
        skipped_offsets_count=skipped_offsets,
    )
    return segments, stats


def _removed_segments_and_gaps(
    word_nodes: Sequence[Any],
    segments: Sequence[CutSegment],
    *,
    media: MediaInfo,
    media_samples: int,
    inspect_long_gaps: bool,
    dry_run: bool,
) -> tuple[list[RemovedSegment], list[LongSilentGap]]:
    covered = sorted(
        (
            (segment.audio_source_in_sample, segment.audio_source_out_sample)
            for segment in sorted(
                segments,
                key=lambda item: item.timeline_in_frame,
            )
        ),
        key=lambda item: item[0],
    )
    removed: list[RemovedSegment] = []
    cursor = 0

    def reason_for(start: int, end: int) -> str:
        reasons: set[str] = set()
        for word in word_nodes:
            if not word.dropped:
                continue
            if word.acoustic_end_sample <= start or word.acoustic_start_sample >= end:
                continue
            text = (word.drop_reason or "").lower()
            if "hallucination" in text:
                reasons.add("discard")
            elif "retake" in text:
                reasons.add("retake")
            elif "trim" in text:
                reasons.add("trim")
            elif "range" in text:
                reasons.add("range")
            else:
                reasons.add("discard")
        if not reasons:
            return "silence"
        for candidate in ("range", "trim", "retake", "discard"):
            if candidate in reasons:
                return candidate
        return "silence"

    gaps: list[tuple[int, int]] = []
    for start, end in covered:
        start = _clamp_sample(start, media_samples)
        end = _clamp_sample(max(start + 1, end), media_samples)
        if start > cursor:
            reason = reason_for(cursor, start)
            removed.append(
                RemovedSegment(
                    source_in_sample=cursor,
                    source_out_sample=start,
                    reason=reason,  # type: ignore[arg-type]
                )
            )
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < media_samples:
        reason = reason_for(cursor, media_samples)
        removed.append(
            RemovedSegment(
                source_in_sample=cursor,
                source_out_sample=media_samples,
                reason=reason,  # type: ignore[arg-type]
            )
        )
        gaps.append((cursor, media_samples))

    long_gaps: list[LongSilentGap] = []
    min_long = 30 * SAMPLE_RATE
    for gap_start, gap_end in gaps:
        if gap_end - gap_start < min_long:
            continue
        edit_parts = [
            segment.audio_timeline_out_sample - segment.audio_timeline_in_sample
            for segment in segments
            if segment.audio_source_out_sample <= gap_start
        ]
        edit_sec = sum(edit_parts) / SAMPLE_RATE
        score: float | None = None
        kind = "unchecked"
        if inspect_long_gaps and not dry_run:
            try:
                score, kind = probe_gap_visual_motion(
                    media.path,
                    gap_start / SAMPLE_RATE,
                    gap_end / SAMPLE_RATE,
                )
            except (OSError, ValueError):
                score, kind = None, "unchecked"
        long_gaps.append(
            LongSilentGap(
                source_start_sec=gap_start / SAMPLE_RATE,
                source_end_sec=gap_end / SAMPLE_RATE,
                duration_sec=(gap_end - gap_start) / SAMPLE_RATE,
                edit_sec=edit_sec,
                reason="silence",
                visual_motion_score=score,
                visual_kind=kind,  # type: ignore[arg-type]
            )
        )
    return removed, long_gaps


def _snippet(words: Sequence[WordNode]) -> str:
    return " ".join(word.text for word in words).strip()


def _word_ref(word: WordNode) -> dict[str, int]:
    return {"word_id": word.word_id, "clip_id": word.clip_id}


def _detect_residual_repetitions(
    kept_words: Sequence[WordNode],
) -> list[ResidualRepetition]:
    residuals: list[ResidualRepetition] = []
    if len(kept_words) >= 2:
        for left, right in zip(kept_words, kept_words[1:], strict=False):
            left_token = _word_token(left)
            right_token = _word_token(right)
            if not left_token or left_token != right_token:
                continue
            if left_token in STUTTER_STOPLIST:
                continue
            residuals.append(
                ResidualRepetition(
                    kind="consecutive_word",
                    sentence_ids=sorted({left.clip_id, right.clip_id}),
                    word_refs=[_word_ref(left), _word_ref(right)],
                    snippet=_snippet([left, right]),
                    similarity=1.0,
                    suggested_action={
                        "action": "drop_words",
                        "word_ids": [right.word_id],
                        "reason": "consecutive_stutter",
                    },
                )
            )

    tokens = [_word_token(word) for word in kept_words]
    for ngram_size in (2, 3, 4):
        for position in range(0, len(kept_words) - 2 * ngram_size + 1):
            left_tokens = tokens[position : position + ngram_size]
            right_tokens = tokens[
                position + ngram_size : position + 2 * ngram_size
            ]
            if any(not token for token in [*left_tokens, *right_tokens]):
                continue
            if left_tokens != right_tokens:
                continue
            if _is_enumeration_pair(left_tokens, right_tokens):
                continue
            if not any(token not in STOPWORDS for token in left_tokens):
                continue
            right_words = kept_words[
                position + ngram_size : position + 2 * ngram_size
            ]
            residuals.append(
                ResidualRepetition(
                    kind="bigram_stutter" if ngram_size == 2 else "ngram_repeat",
                    sentence_ids=sorted({word.clip_id for word in right_words}),
                    word_refs=[_word_ref(word) for word in right_words],
                    snippet=_snippet(right_words),
                    similarity=1.0,
                    suggested_action={
                        "action": "drop_words",
                        "word_ids": [word.word_id for word in right_words],
                        "reason": "ngram_repeat",
                    },
                )
            )

    for right_start in range(1, len(kept_words)):
        for left_start in range(max(0, right_start - 20), right_start):
            max_prefix = min(
                len(kept_words) - right_start,
                right_start - left_start,
                6,
            )
            if max_prefix < 3:
                continue
            prefix_len = 0
            for offset in range(max_prefix):
                left_token = tokens[left_start + offset]
                right_token = tokens[right_start + offset]
                if not left_token or not _token_similar_local(left_token, right_token):
                    break
                prefix_len += 1
            if prefix_len < 3:
                continue
            left_compare = tokens[left_start : left_start + prefix_len]
            right_compare = tokens[right_start : right_start + prefix_len]
            if _is_enumeration_pair(left_compare, right_compare):
                continue
            if not _numbers_match(left_compare, right_compare):
                continue
            if not _ordinals_match(left_compare, right_compare):
                continue
            if left_start + prefix_len == right_start:
                continue
            left_words = kept_words[left_start : left_start + prefix_len]
            right_words = kept_words[right_start : right_start + prefix_len]
            residuals.append(
                ResidualRepetition(
                    kind="internal_restart",
                    sentence_ids=sorted(
                        {word.clip_id for word in [*left_words, *right_words]}
                    ),
                    word_refs=[
                        _word_ref(word) for word in [*left_words, *right_words]
                    ],
                    snippet=_snippet(right_words),
                    similarity=1.0,
                    suggested_action={
                        "action": "drop_words",
                        "word_ids": [word.word_id for word in left_words],
                        "reason": "internal_restart",
                    },
                )
            )
            break

    groups: dict[int, list[WordNode]] = {}
    for word in kept_words:
        groups.setdefault(word.clip_id, []).append(word)
    ordered_groups = sorted(
        groups.values(),
        key=lambda items: items[0].acoustic_start_sample,
    )
    max_time = 60 * SAMPLE_RATE
    for left_index, left_words in enumerate(ordered_groups):
        left_tokens = [
            token
            for word in left_words
            for token in _word_text_tokens(word)
        ]
        if len(left_tokens) < 2:
            continue
        for right_words in ordered_groups[left_index + 1 :]:
            if (
                right_words[0].acoustic_start_sample
                - left_words[0].acoustic_start_sample
                > max_time
            ):
                break
            right_tokens = [
                token
                for word in right_words
                for token in _word_text_tokens(word)
            ]
            if len(right_tokens) < 2:
                continue
            if not _numbers_match(left_tokens, right_tokens):
                continue
            if not _ordinals_match(left_tokens, right_tokens):
                continue
            if _is_enumeration_pair(left_tokens, right_tokens):
                continue
            ratio = SequenceMatcher(
                None,
                " ".join(left_tokens),
                " ".join(right_tokens),
                autojunk=False,
            ).ratio()
            if ratio < 0.72:
                continue
            residuals.append(
                ResidualRepetition(
                    kind="similar_sentence",
                    sentence_ids=sorted(
                        {left_words[0].clip_id, right_words[0].clip_id}
                    ),
                    word_refs=[
                        *[_word_ref(word) for word in left_words],
                        *[_word_ref(word) for word in right_words],
                    ],
                    snippet=_snippet(right_words),
                    similarity=round(float(ratio), 4),
                    suggested_action={
                        "action": "drop_words",
                        "word_ids": [word.word_id for word in left_words],
                        "reason": "similar_sentence",
                    },
                )
            )
            break
    return residuals


def _token_similar_local(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) < 3 or len(right) < 3:
        return False
    return SequenceMatcher(None, left, right).ratio() >= 0.80


def _exclusively_hallucination_clip_ids(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
) -> set[int]:
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    flags_by_clip: dict[int, set[str]] = {}
    for clip in graph.clips:
        if clip.kind != "speech":
            continue
        flags_by_clip.setdefault(clip.clip_id, set()).update(clip.flags)
    for word in word_nodes:
        if word.clip_id in speech_clip_ids:
            flags_by_clip.setdefault(word.clip_id, set()).update(word.flags)
    return {
        clip_id
        for clip_id in speech_clip_ids
        if flags_by_clip.get(clip_id) == {"HALLUCINATION"}
    }


def _destructive_drop_warnings(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
    manual_drop_ids: set[int],
    confirm_drop_ids: set[int],
) -> list[DestructiveDropWarning]:
    warnings: list[DestructiveDropWarning] = []
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    kept_words = [word for word in word_nodes if not word.dropped]
    window_samples = 90 * SAMPLE_RATE
    for clip_id in sorted(manual_drop_ids):
        if clip_id in confirm_drop_ids:
            continue
        clip = clip_by_id.get(clip_id)
        if clip is None:
            continue
        clip_words = [word for word in word_nodes if word.clip_id == clip_id]
        if clip_words:
            source_start = min(word.acoustic_start_sample for word in clip_words)
            source_end = max(word.acoustic_end_sample for word in clip_words)
            text = " ".join(word.text for word in clip_words).strip()
            unique_tokens = {
                token
                for word in clip_words
                for token in _word_text_tokens(word)
                if token not in HOTWORD_ECHO_STOPWORDS and len(token) >= 2
            }
        else:
            source_start = clip.start_sample
            source_end = clip.end_sample
            text = clip.text.strip()
            unique_tokens = {
                token
                for token in _row_tokens(text)
                if token not in HOTWORD_ECHO_STOPWORDS and len(token) >= 2
            }
        if len(unique_tokens) < 3:
            continue
        kept_tokens = {
            token
            for word in kept_words
            if word.acoustic_end_sample >= source_start - window_samples
            and word.acoustic_start_sample <= source_end + window_samples
            for token in _word_text_tokens(word)
        }
        missing = unique_tokens - kept_tokens
        if len(missing) < 3:
            continue
        matched = len(unique_tokens & kept_tokens)
        start_sec = max(0.0, source_start / SAMPLE_RATE)
        end_sec = max(start_sec + 1e-6, source_end / SAMPLE_RATE)
        warnings.append(
            DestructiveDropWarning(
                clip_id=clip_id,
                source_start_sec=round(start_sec, 6),
                source_end_sec=round(end_sec, 6),
                unique_content_words=len(missing),
                coverage_ratio=round(matched / len(unique_tokens), 4),
                text=text or "[sem texto]",
                note=(
                    f"{len(missing)} palavras de conteúdo únicas ausentes "
                    "na janela de 90 s; use confirm_drop_clip_ids para confirmar"
                ),
            )
        )
    return warnings


def _broken_continuity_warnings(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
    manual_drop_ids: set[int],
) -> list:
    from .models import BrokenContinuityWarning

    speech_clips = sorted(
        (clip for clip in graph.clips if clip.kind == "speech"),
        key=lambda item: item.start_sample,
    )
    warnings: list[BrokenContinuityWarning] = []
    kept_clips = [
        clip
        for clip in speech_clips
        if any(
            not word.dropped
            for word in word_nodes
            if word.clip_id == clip.clip_id
        )
    ]
    for index, clip in enumerate(kept_clips):
        if index == 0:
            continue
        previous = kept_clips[index - 1]
        dropped_between = [
            dropped.clip_id
            for dropped in speech_clips
            if dropped.start_sample > previous.start_sample
            and dropped.end_sample < clip.start_sample
            and (
                dropped.clip_id in manual_drop_ids
                or all(
                    word.dropped
                    for word in word_nodes
                    if word.clip_id == dropped.clip_id
                )
            )
        ]
        if not dropped_between:
            continue
        clip_words = sorted(
            (
                word
                for word in word_nodes
                if word.clip_id == clip.clip_id and not word.dropped
            ),
            key=lambda item: item.acoustic_start_sample,
        )
        if not clip_words:
            continue
        starts_with = _word_token(clip_words[0])
        if starts_with in ANAPHORIC_PRONOUNS:
            warnings.append(
                BrokenContinuityWarning(
                    clip_id=clip.clip_id,
                    previous_kept_clip_id=previous.clip_id,
                    dropped_between_ids=sorted(dropped_between),
                    starts_with=starts_with,
                    note="sujeito apagado antes de pronome anafórico",
                )
            )
    return warnings


def _review_flags(
    graph: WordGraph,
    word_nodes: Sequence[WordNode],
) -> list[ReviewFlag]:
    flags: list[ReviewFlag] = []
    for clip in graph.clips:
        clip_words = [
            word for word in word_nodes if word.clip_id == clip.clip_id
        ]
        if clip.kind == "speech" and clip_words and all(
            word.dropped for word in clip_words
        ):
            continue
        start = clip.start_sample / SAMPLE_RATE
        end = max(start + 1e-6, clip.end_sample / SAMPLE_RATE)
        for clip_flag, review_kind in REVIEW_FLAG_BY_CLIP_FLAG.items():
            if clip_flag not in clip.flags:
                continue
            flags.append(
                ReviewFlag(
                    kind=review_kind,  # type: ignore[arg-type]
                    clip_ids=[clip.clip_id],
                    source_start_sec=round(start, 6),
                    source_end_sec=round(end, 6),
                    snippet=clip.text.strip(),
                    note=f"clip flag {clip_flag}",
                )
            )
    return flags


def _build_once(
    *,
    media: MediaInfo,
    graph: WordGraph,
    rms: np.ndarray,
    aggressiveness: str,
    spacing: Any,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
    auto_drop_hallucinations: bool,
    auto_drop_retakes: bool,
    state: _PlannerState,
    inspect_long_gaps: bool,
    dry_run: bool,
    auto_applied_actions: Sequence[dict[str, object]],
) -> tuple[CutPlan, WordGraph]:
    word_nodes = [word.model_copy(deep=True) for word in graph.words]
    for word in word_nodes:
        word.dropped = False
        word.drop_reason = None
    exclusive_hallucination_clip_ids = (
        _exclusively_hallucination_clip_ids(graph, word_nodes)
        if auto_drop_hallucinations
        else set()
    )
    effective_manual_drop_ids = (
        set(state.manual_drop_ids) - exclusive_hallucination_clip_ids
    )
    exclusive_word_ids = {
        word.word_id
        for word in word_nodes
        if word.clip_id in exclusive_hallucination_clip_ids
    }
    effective_manual_drop_word_ids = (
        set(state.manual_drop_word_ids) - exclusive_word_ids
    )
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    media_samples = graph.duration_samples or media.duration_samples
    non_speech_units = [
        _NonSpeechUnit(
            clip_id=clip.clip_id,
            start_sample=clip.start_sample,
            end_sample=clip.end_sample,
            peak_db=clip.peak_db,
        )
        for clip in graph.clips
        if clip.kind == "non_speech_audio"
    ]

    for word in word_nodes:
        if word.clip_id in effective_manual_drop_ids:
            word.dropped = True
            word.drop_reason = "discard"
        elif word.word_id in effective_manual_drop_word_ids:
            word.dropped = True
            word.drop_reason = "discard"
    for unit in non_speech_units:
        if unit.clip_id in effective_manual_drop_ids:
            unit.dropped = True
            unit.drop_reason = "discard"

    auto_hallucination_clips: set[int] = set()
    if auto_drop_hallucinations:
        for word in word_nodes:
            if word.dropped or word.clip_id in state.keep_clip_ids:
                continue
            clip = clip_by_id.get(word.clip_id)
            clip_flagged = clip is not None and "HALLUCINATION" in clip.flags
            if "HALLUCINATION" in word.flags or clip_flagged:
                word.dropped = True
                word.drop_reason = "hallucination"
                auto_hallucination_clips.add(word.clip_id)

    auto_retake_clips = 0
    if auto_drop_retakes:
        auto_retake_clips = _auto_drop_retakes(
            word_nodes,
            graph.clips,
            state.keep_clip_ids,
        )

    validated_trims = _validate_and_apply_trims(
        word_nodes,
        graph.clips,
        state.trims,
    )

    for discard_range in state.discard_ranges:
        range_start, range_end = discard_range.to_samples(SAMPLE_RATE)
        for word in word_nodes:
            if word.dropped:
                continue
            if (
                word.acoustic_start_sample < range_end
                and word.acoustic_end_sample > range_start
            ):
                word.dropped = True
                word.drop_reason = "range"
        for unit in non_speech_units:
            if unit.dropped:
                continue
            if unit.start_sample < range_end and unit.end_sample > range_start:
                unit.dropped = True
                unit.drop_reason = "range"

    for word in word_nodes:
        if word.word_id in state.extra_dropped_word_ids and not word.dropped:
            word.dropped = True
            word.drop_reason = "auto_action"

    units: list[Any] = [*word_nodes, *non_speech_units]
    units.sort(
        key=lambda unit: (
            int(unit.acoustic_start_sample),
            0 if isinstance(unit, WordNode) else 1,
        )
    )
    if not any(not unit.dropped for unit in units):
        raise PlannerError("no kept units after discards")

    spans = _build_spans(
        units,
        spacing=spacing,
        rms=rms,
        media_samples=media_samples,
    )
    segments, stats = _quantize_spans(
        spans,
        media,
        rms=rms,
        spacing=spacing,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
    )
    total_timeline_samples = frame_to_sample(
        segments[-1].timeline_out_frame,
        media.fps_num,
        media.fps_den,
    )
    removed, long_gaps = _removed_segments_and_gaps(
        units,
        segments,
        media=media,
        media_samples=media_samples,
        inspect_long_gaps=inspect_long_gaps,
        dry_run=dry_run,
    )

    drop_clip_ids: set[int] = set()
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    for clip_id in speech_clip_ids:
        clip_words = [word for word in word_nodes if word.clip_id == clip_id]
        if clip_words and all(word.dropped for word in clip_words):
            drop_clip_ids.add(clip_id)
    for unit in non_speech_units:
        if unit.dropped:
            drop_clip_ids.add(unit.clip_id)
    dropped_clip_ids = sorted(drop_clip_ids)
    dropped_word_ids = sorted(
        word.word_id for word in word_nodes if word.dropped
    )

    aligned_clip_ids = sorted(
        {
            word.clip_id
            for word in word_nodes
            if not word.dropped and word.align_source == "mms"
        }
    )
    skipped_tokenless_clip_ids = sorted(
        {
            clip.clip_id
            for clip in graph.clips
            if clip.kind == "speech"
            and clip.clip_id not in aligned_clip_ids
            and any(
                word.clip_id == clip.clip_id and word.align_source == "whisper_fallback"
                for word in word_nodes
            )
        }
    )
    stats = stats.model_copy(
        update={
            "auto_dropped_hallucinations": len(auto_hallucination_clips),
            "auto_dropped_retakes": auto_retake_clips,
            "removed_count": len(removed),
        }
    )
    plan = CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness=aggressiveness,  # type: ignore[arg-type]
        spacing=spacing,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        segments=segments,
        removed_segments=removed,
        total_timeline_samples=total_timeline_samples,
        edited_duration_sec=total_timeline_samples / SAMPLE_RATE,
        stats=stats,
        aligned_clip_ids=aligned_clip_ids,
        skipped_tokenless_clip_ids=skipped_tokenless_clip_ids,
        aligner_error=None,
        dropped_clip_ids=dropped_clip_ids,
        dropped_word_ids=dropped_word_ids,
        confirmed_keep_clip_ids=sorted(state.keep_clip_ids),
        confirm_verify_clip_ids=sorted(state.confirm_verify_clip_ids),
        confirm_drop_clip_ids=sorted(state.confirm_drop_clip_ids),
        applied_trims=validated_trims,
        auto_applied_actions=list(auto_applied_actions),
        long_silent_gaps=long_gaps,
        offset_status=(
            "hard"
            if cut_mode == "hard"
            else f"applied={stats.applied_offsets_count};"
            f"skipped={stats.skipped_offsets_count}"
        ),
    )
    risky_cuts = reports.audit_risky_cuts(
        plan,
        rms,
        clips=graph.clips,
    )
    residual = _detect_residual_repetitions(
        [word for word in word_nodes if not word.dropped]
    )
    destructive = _destructive_drop_warnings(
        graph,
        word_nodes,
        effective_manual_drop_ids,
        state.confirm_drop_clip_ids,
    )
    broken = _broken_continuity_warnings(
        graph,
        word_nodes,
        effective_manual_drop_ids,
    )
    plan = plan.model_copy(
        update={
            "residual_repetitions": residual,
            "repetition_gate_passed": not residual,
            "destructive_drop_warnings": destructive,
            "broken_continuity_warnings": broken,
            "review_flags": _review_flags(graph, word_nodes),
            "risky_cuts": risky_cuts,
        }
    )
    updated_graph = graph.model_copy(
        update={
            "words": word_nodes,
        }
    )
    return plan, updated_graph


def _apply_auto_actions(
    *,
    media: MediaInfo,
    graph: WordGraph,
    rms: np.ndarray,
    aggressiveness: str,
    spacing: Any,
    cut_mode: CutMode,
    cut_offset_ms: int,
    handle_check: bool,
    auto_drop_hallucinations: bool,
    auto_drop_retakes: bool,
    state: _PlannerState,
    inspect_long_gaps: bool,
    dry_run: bool,
) -> tuple[CutPlan, WordGraph]:
    applied_actions: list[dict[str, object]] = []
    plan, updated_graph = _build_once(
        media=media,
        graph=graph,
        rms=rms,
        aggressiveness=aggressiveness,
        spacing=spacing,
        cut_mode=cut_mode,
        cut_offset_ms=cut_offset_ms,
        handle_check=handle_check,
        auto_drop_hallucinations=auto_drop_hallucinations,
        auto_drop_retakes=auto_drop_retakes,
        state=state,
        inspect_long_gaps=inspect_long_gaps,
        dry_run=dry_run,
        auto_applied_actions=applied_actions,
    )
    for pass_index in range(1, 4):
        if not plan.residual_repetitions:
            break
        before_warning_ids = {
            warning.clip_id for warning in plan.destructive_drop_warnings
        }
        previous_extra = set(state.extra_dropped_word_ids)
        pass_actions: list[dict[str, object]] = []
        for residual in plan.residual_repetitions:
            action = residual.suggested_action or {}
            if action.get("action") != "drop_words":
                continue
            word_ids = [
                int(word_id)
                for word_id in action.get("word_ids", [])
                if isinstance(word_id, int)
            ]
            for word_id in word_ids:
                if word_id in state.extra_dropped_word_ids:
                    continue
                state.extra_dropped_word_ids.add(word_id)
                entry = {
                    "pass": pass_index,
                    "word_id": word_id,
                    "reason": str(action.get("reason", residual.kind)),
                    "kind": residual.kind,
                }
                pass_actions.append(entry)
                applied_actions.append(entry)
        if not pass_actions:
            state.extra_dropped_word_ids = previous_extra
            break
        try:
            next_plan, next_graph = _build_once(
                media=media,
                graph=graph,
                rms=rms,
                aggressiveness=aggressiveness,
                spacing=spacing,
                cut_mode=cut_mode,
                cut_offset_ms=cut_offset_ms,
                handle_check=handle_check,
                auto_drop_hallucinations=auto_drop_hallucinations,
                auto_drop_retakes=auto_drop_retakes,
                state=state,
                inspect_long_gaps=inspect_long_gaps,
                dry_run=dry_run,
                auto_applied_actions=applied_actions,
            )
        except PlannerError:
            state.extra_dropped_word_ids = previous_extra
            applied_actions = applied_actions[: len(applied_actions) - len(pass_actions)]
            break
        after_warning_ids = {
            warning.clip_id for warning in next_plan.destructive_drop_warnings
        }
        if after_warning_ids - before_warning_ids:
            state.extra_dropped_word_ids = previous_extra
            applied_actions = applied_actions[: len(applied_actions) - len(pass_actions)]
            break
        plan, updated_graph = next_plan, next_graph
    plan = plan.model_copy(update={"auto_applied_actions": applied_actions})
    return plan, updated_graph


def build_cut_plan(
    work_dir: Path,
    *,
    aggressiveness: str = "tight",
    cut_mode: CutMode = "hard",
    cut_offset_ms: int = 120,
    handle_check: bool = True,
    word_gap_ms: int | None = None,
    sentence_gap_ms: int | None = None,
    min_cut_silence_ms: int | None = None,
    edge_guard_ms: int | None = None,
    max_pause_ms: int | None = None,
    min_silence_ms: int | None = None,
    pad_before_ms: int | None = None,
    pad_after_ms: int | None = None,
    auto_drop_hallucinations: bool = True,
    auto_drop_retakes: bool = False,
    discard_ranges: Sequence[DiscardRange] | None = None,
    discard_clip_ids: Sequence[int] | None = None,
    discard_word_ids: Sequence[int] | None = None,
    add_discard_word_ids: Sequence[int] = (),
    remove_discard_word_ids: Sequence[int] = (),
    confirm_keep_clip_ids: Sequence[int] | None = None,
    update_mode: str = "replace",
    add_discard_clip_ids: Sequence[int] = (),
    remove_discard_clip_ids: Sequence[int] = (),
    add_confirm_keep_clip_ids: Sequence[int] = (),
    confirm_drop_clip_ids: Sequence[int] | None = None,
    add_confirm_drop_clip_ids: Sequence[int] = (),
    confirm_verify_clip_ids: Sequence[int] | None = None,
    add_confirm_verify_clip_ids: Sequence[int] = (),
    trim_clips: Sequence[ClipTrim] | None = None,
    add_trim_clips: Sequence[ClipTrim] = (),
    remove_trim_clip_ids: Sequence[int] = (),
    inspect_long_gaps: bool = True,
    dry_run: bool = False,
    verify_audio: bool = False,
    verify_model_factory: Callable[..., object] | None = None,
    auto_apply_safe_actions: bool = False,
    force_verify: bool = False,
    full_verify: bool = False,
) -> CutPlan:
    """Build and persist a Word-Atomic cut plan from the work directory."""
    work = Path(work_dir)
    media, graph, rms, _hf_rms = _load_work(work)
    spacing = resolve_spacing(
        aggressiveness,  # type: ignore[arg-type]
        word_gap_ms=word_gap_ms,
        sentence_gap_ms=sentence_gap_ms,
        min_cut_silence_ms=min_cut_silence_ms,
        edge_guard_ms=edge_guard_ms,
        max_pause_ms=max_pause_ms,
        min_silence_ms=min_silence_ms,
        pad_before_ms=pad_before_ms,
        pad_after_ms=pad_after_ms,
    )
    state = _prepare_state(
        work=work,
        update_mode=update_mode,
        discard_clip_ids=discard_clip_ids,
        discard_word_ids=discard_word_ids,
        confirm_keep_clip_ids=confirm_keep_clip_ids,
        add_discard_clip_ids=add_discard_clip_ids,
        remove_discard_clip_ids=remove_discard_clip_ids,
        add_discard_word_ids=add_discard_word_ids,
        remove_discard_word_ids=remove_discard_word_ids,
        add_confirm_keep_clip_ids=add_confirm_keep_clip_ids,
        confirm_drop_clip_ids=confirm_drop_clip_ids,
        add_confirm_drop_clip_ids=add_confirm_drop_clip_ids,
        confirm_verify_clip_ids=confirm_verify_clip_ids,
        add_confirm_verify_clip_ids=add_confirm_verify_clip_ids,
        trim_clips=trim_clips,
        add_trim_clips=add_trim_clips,
        remove_trim_clip_ids=remove_trim_clip_ids,
        discard_ranges=discard_ranges,
    )
    if verify_audio and not dry_run:
        wav_path = work / "analysis_16k.wav"
        if not wav_path.is_file():
            raise PlannerError("analysis_16k.wav required for verify_audio=True")

    if auto_apply_safe_actions:
        plan, updated_graph = _apply_auto_actions(
            media=media,
            graph=graph,
            rms=rms,
            aggressiveness=aggressiveness,
            spacing=spacing,
            cut_mode=cut_mode,
            cut_offset_ms=cut_offset_ms,
            handle_check=handle_check,
            auto_drop_hallucinations=auto_drop_hallucinations,
            auto_drop_retakes=auto_drop_retakes,
            state=state,
            inspect_long_gaps=inspect_long_gaps,
            dry_run=dry_run,
        )
    else:
        plan, updated_graph = _build_once(
            media=media,
            graph=graph,
            rms=rms,
            aggressiveness=aggressiveness,
            spacing=spacing,
            cut_mode=cut_mode,
            cut_offset_ms=cut_offset_ms,
            handle_check=handle_check,
            auto_drop_hallucinations=auto_drop_hallucinations,
            auto_drop_retakes=auto_drop_retakes,
            state=state,
            inspect_long_gaps=inspect_long_gaps,
            dry_run=dry_run,
            auto_applied_actions=[],
        )
    if verify_audio and not dry_run:
        wav_path = work / "analysis_16k.wav"
        if not wav_path.is_file():
            raise PlannerError("analysis_16k.wav required for verify_audio=True")
        audio_16k = load_wav_16k_float32(wav_path)
        language, model_size, hotwords = _verify_settings(work)
        signature = verify.compute_plan_signature(plan)
        cached_hit = _verify_cached_hit(
            work,
            signature,
            force_verify=force_verify,
        )
        summary = verify.run_read_only_verify(
            plan,
            updated_graph,
            audio_16k,
            work,
            language=language,
            model_size=model_size,
            hotwords=hotwords,
            force_verify=force_verify,
            full_verify=full_verify,
            model_factory=verify_model_factory,
        )
        plan = plan.model_copy(
            update={
                "verify_summary": summary,
                "verify_cached": cached_hit,
            }
        )
    CutPlan.model_validate(plan.model_dump())
    if not dry_run:
        reports.write_plan_reports(work, plan, updated_graph, rms)
    return plan
````

## File: src/vf_decup/reports.py
````python
"""Reports and vf_core bridge artifacts for Word-Atomic cut plans."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from vf_core.contracts import (
    AudioEnvelope,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    write_json_atomic,
)
from vf_core.transcript import sanitize_transcript_text
from vf_core.workspace import write_text_atomic

from .acoustic import estimate_noise_floor_db
from .models import (
    SAMPLE_RATE,
    AtomicClip,
    CutPlan,
    RiskyCut,
    WordGraph,
    frame_to_sample,
)

RISKY_CUT_MARGIN_DB = 20.0
RISKY_CUT_ABSOLUTE_FLOOR_DB = -28.0
RISKY_CUT_MARGIN_CAP_DB = 65.0


def _clamp_seconds(value: float, upper: float) -> float:
    return max(0.0, min(value, upper))


def build_edited_transcript(
    plan: CutPlan,
    graph: WordGraph,
    *,
    language: str = "pt",
    edited_video: str = "",
    glossary: Sequence[str] | None = None,
    text_corrections: dict[str, str] | None = None,
) -> EditedTranscript:
    """Build the edited EditedTranscript from kept WordNodes and segments."""
    words = sorted(
        (word for word in graph.words if not word.dropped),
        key=lambda word: (word.acoustic_start_sample, word.word_id),
    )
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    duration = plan.edited_duration_sec
    used_word_ids: set[int] = set()
    sentences: list[EditedSentence] = []
    last_word_end = 0.0
    last_sentence_end = 0.0

    for segment in sorted(plan.segments, key=lambda item: item.timeline_in_frame):
        source_in = segment.audio_source_in_sample
        source_out = segment.audio_source_out_sample
        offset_samples = (
            segment.audio_timeline_in_sample - segment.audio_source_in_sample
        )
        selected: list[tuple[int, int, int, int]] = []
        for word in words:
            if word.word_id in used_word_ids:
                continue
            word_start = word.acoustic_start_sample
            word_end = word.acoustic_end_sample
            start = max(word_start, source_in)
            end = min(word_end, source_out)
            if end <= start:
                center = (word_start + word_end) // 2
                if not (source_in <= center < source_out):
                    continue
                start = max(source_in, min(word_start, source_out - 1))
                end = min(source_out, max(word_end, start + 1))
            selected.append((word.word_id, word.clip_id, start, end))

        groups: list[list[tuple[int, int, int, int]]] = []
        for item in selected:
            if groups and groups[-1][0][1] == item[1]:
                groups[-1].append(item)
            else:
                groups.append([item])

        for group in groups:
            clip_id = group[0][1]
            words_out: list[EditedWord] = []
            for word_id, _clip_id, start, end in group:
                word = next(w for w in words if w.word_id == word_id)
                used_word_ids.add(word_id)
                edited_start = _clamp_seconds((start + offset_samples) / SAMPLE_RATE, duration)
                edited_end = _clamp_seconds((end + offset_samples) / SAMPLE_RATE, duration)
                edited_end = max(edited_start, edited_end)
                if edited_start < last_word_end:
                    edited_start = last_word_end
                    edited_end = max(edited_start, edited_end)
                words_out.append(
                    EditedWord(
                        word=word.text,
                        edited_start_sec=round(edited_start, 6),
                        edited_end_sec=round(edited_end, 6),
                        source_start_sec=round(start / SAMPLE_RATE, 6),
                        source_end_sec=round(end / SAMPLE_RATE, 6),
                        clip_id=str(clip_id),
                        prob=word.asr_prob if word.asr_prob is not None else 1.0,
                        timing_source=(
                            "ctc" if word.align_source == "mms" else "whisper"
                        ),
                    )
                )
                last_word_end = edited_end
            first_start = group[0][2]
            last_end = group[-1][3]
            sentence_start = _clamp_seconds(
                (first_start + offset_samples) / SAMPLE_RATE,
                duration,
            )
            sentence_end = _clamp_seconds(
                (last_end + offset_samples) / SAMPLE_RATE,
                duration,
            )
            sentence_end = max(sentence_start, sentence_end)
            if sentence_start < last_sentence_end:
                sentence_start = last_sentence_end
                sentence_end = max(sentence_start, sentence_end)
            text = " ".join(item.word for item in words_out)
            if not text:
                clip = clip_by_id.get(clip_id)
                text = clip.text.strip() if clip is not None else ""
            sentences.append(
                EditedSentence(
                    id=len(sentences),
                    clip_id=str(clip_id),
                    edited_start_sec=round(sentence_start, 6),
                    edited_end_sec=round(sentence_end, 6),
                    source_start_sec=round(first_start / SAMPLE_RATE, 6),
                    source_end_sec=round(last_end / SAMPLE_RATE, 6),
                    text=text,
                    words=words_out,
                )
            )
            last_sentence_end = sentence_end

    transcript = EditedTranscript(
        origin="vf_decup",
        language=language,
        source_video=str(Path(plan.source_path).resolve()),
        edited_video=edited_video,
        fps_num=plan.media.fps_num,
        fps_den=plan.media.fps_den,
        width=plan.media.width,
        height=plan.media.height,
        edited_duration_sec=duration,
        sentences=sentences,
    )
    return sanitize_transcript_text(
        transcript,
        glossary=tuple(glossary or ()),
        replacements=text_corrections or None,
    )


def build_source_transcript(
    plan: CutPlan,
    graph: WordGraph,
    *,
    language: str = "pt",
) -> EditedTranscript:
    """Pre-decupagem transcript: every speech clip in source time."""
    words_by_clip: dict[int, list] = {}
    for word in graph.words:
        words_by_clip.setdefault(word.clip_id, []).append(word)
    sentences: list[EditedSentence] = []
    for clip in sorted(
        (item for item in graph.clips if item.kind == "speech"),
        key=lambda item: item.start_sample,
    ):
        clip_words = sorted(
            words_by_clip.get(clip.clip_id, []),
            key=lambda word: word.acoustic_start_sample,
        )
        words = [
            EditedWord(
                word=word.text,
                edited_start_sec=round(word.acoustic_start_sample / SAMPLE_RATE, 6),
                edited_end_sec=round(word.acoustic_end_sample / SAMPLE_RATE, 6),
                source_start_sec=round(word.acoustic_start_sample / SAMPLE_RATE, 6),
                source_end_sec=round(word.acoustic_end_sample / SAMPLE_RATE, 6),
                clip_id=str(clip.clip_id),
                prob=word.asr_prob if word.asr_prob is not None else 1.0,
                timing_source="ctc" if word.align_source == "mms" else "whisper",
            )
            for word in clip_words
        ]
        sentences.append(
            EditedSentence(
                id=len(sentences),
                clip_id=str(clip.clip_id),
                edited_start_sec=round(clip.start_sample / SAMPLE_RATE, 6),
                edited_end_sec=round(clip.end_sample / SAMPLE_RATE, 6),
                source_start_sec=round(clip.start_sample / SAMPLE_RATE, 6),
                source_end_sec=round(clip.end_sample / SAMPLE_RATE, 6),
                text=(
                    " ".join(word.word for word in words)
                    if words
                    else clip.text.strip()
                ),
                words=words,
            )
        )
    return EditedTranscript(
        origin="vf_decup",
        language=language,
        source_video=str(Path(plan.source_path).resolve()),
        fps_num=plan.media.fps_num,
        fps_den=plan.media.fps_den,
        width=plan.media.width,
        height=plan.media.height,
        edited_duration_sec=float(plan.media.duration_sec),
        sentences=sentences,
    )


def build_edited_audio_envelope(
    plan: CutPlan,
    rms_db_10ms: np.ndarray,
) -> AudioEnvelope:
    """Map 10 ms RMS bins exactly over the kept plan segments."""
    rms = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    samples_per_bin = max(1, SAMPLE_RATE // 100)
    bins: list[float] = []
    for segment in sorted(plan.segments, key=lambda item: item.timeline_in_frame):
        start_bin = int(segment.audio_source_in_sample) // samples_per_bin
        end_bin = -(-int(segment.audio_source_out_sample) // samples_per_bin)
        start_bin = max(0, min(start_bin, len(rms)))
        end_bin = max(start_bin, min(end_bin, len(rms)))
        bins.extend(round(float(value), 3) for value in rms[start_bin:end_bin])
    noise_floor = (
        estimate_noise_floor_db(np.asarray(bins, dtype=np.float64))
        if bins
        else -55.0
    )
    return AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=round(float(noise_floor), 3),
        rms_db_10ms=bins,
    )


def write_edited_transcript(
    work_dir: Path,
    plan: CutPlan,
    graph: WordGraph,
    *,
    language: str = "pt",
    edited_video: str = "",
    glossary: Sequence[str] | None = None,
) -> Path:
    transcript = build_edited_transcript(
        plan,
        graph,
        language=language,
        edited_video=edited_video,
        glossary=glossary,
    )
    return write_json_atomic(
        Path(work_dir) / "edited_transcript.json",
        transcript,
    )


def _nearest_clip(
    clips: Sequence[AtomicClip],
    sample: int,
) -> AtomicClip | None:
    if not clips:
        return None
    return min(
        clips,
        key=lambda clip: min(
            abs(sample - clip.start_sample),
            abs(sample - clip.end_sample),
        ),
    )


def audit_risky_cuts(
    plan: CutPlan,
    rms_db_10ms: np.ndarray | None,
    *,
    noise_floor_db: float | None = None,
    margin_db: float = RISKY_CUT_MARGIN_DB,
    clips: Sequence[AtomicClip] | None = None,
) -> list[RiskyCut]:
    """List cut edges whose source energy is above the noise floor margin."""
    if rms_db_10ms is None:
        return []
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    if rms.ndim != 1 or rms.size == 0:
        return []
    floor = (
        estimate_noise_floor_db(rms)
        if noise_floor_db is None
        else float(noise_floor_db)
    )
    threshold = max(floor + margin_db, RISKY_CUT_ABSOLUTE_FLOOR_DB)
    fps_num = plan.media.fps_num
    fps_den = plan.media.fps_den
    sample_rate = plan.media.sample_rate
    bin_samples = max(1, sample_rate // 100)
    total_frames = plan.media.total_frames
    risky: list[RiskyCut] = []
    for segment in plan.segments:
        for edge, source_frame in (
            ("start", segment.source_in_frame),
            ("end", segment.source_out_frame),
        ):
            if source_frame <= 0 or source_frame >= total_frames:
                continue
            source_sample = frame_to_sample(
                source_frame,
                fps_num,
                fps_den,
                sample_rate,
            )
            index = source_sample // bin_samples
            if index >= rms.size:
                continue
            edge_db = float(rms[index])
            if not np.isfinite(edge_db) or edge_db <= threshold:
                continue
            edit_sample = (
                segment.audio_timeline_in_sample
                if edge == "start"
                else segment.audio_timeline_out_sample
            )
            matched = _nearest_clip(clips, source_sample) if clips else None
            risky.append(
                RiskyCut(
                    clip_id=(
                        f"C{matched.clip_id}"
                        if matched is not None
                        else segment.clip_id
                    ),
                    edge=edge,
                    edit_sec=edit_sample / SAMPLE_RATE,
                    source_sec=source_sample / sample_rate,
                    edge_db=edge_db,
                    margin_above_floor_db=min(
                        edge_db - floor,
                        RISKY_CUT_MARGIN_CAP_DB,
                    ),
                    nearby_word=matched.text.split()[0] if matched and matched.text else "",
                )
            )
    return risky


def _format_seconds(sample: int) -> str:
    return f"{sample / SAMPLE_RATE:.3f}"


def _mmss_d(seconds: float) -> str:
    tenths = max(0, int(round(seconds * 10.0)))
    minutes, remaining_tenths = divmod(tenths, 600)
    return f"{minutes:02d}:{remaining_tenths / 10.0:04.1f}"


def _render_audit(plan: CutPlan) -> str:
    stats = plan.stats
    lines = [
        "# Cut Audit",
        "",
        f"**Source:** `{plan.source_path}`",
        f"**Source duration:** {plan.media.duration_sec:.3f} s",
        f"**Edited duration:** {plan.edited_duration_sec:.3f} s",
        f"**Profile:** `{plan.aggressiveness}`",
        f"**Spacing:** `{plan.spacing.model_dump()}`",
        f"**Cut mode:** `{plan.cut_mode}`",
        f"**Cut offset:** {plan.cut_offset_ms} ms",
        f"**Handle check:** {plan.handle_check}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| segment_count | {stats.segment_count} |",
        f"| removed_count | {stats.removed_count} |",
        f"| applied_offsets_count | {stats.applied_offsets_count} |",
        f"| skipped_offsets_count | {stats.skipped_offsets_count} |",
        f"| auto_dropped_hallucinations | {stats.auto_dropped_hallucinations} |",
        f"| auto_dropped_retakes | {stats.auto_dropped_retakes} |",
        f"| confirmed_keep_clip_ids | {plan.confirmed_keep_clip_ids} |",
        f"| confirm_drop_clip_ids | {plan.confirm_drop_clip_ids} |",
        f"| confirm_verify_clip_ids | {plan.confirm_verify_clip_ids} |",
        f"| aligned_clip_ids | {plan.aligned_clip_ids} |",
        f"| aligner_error | {plan.aligner_error} |",
        "",
        "## Zero-repetition gate",
        "",
        f"**repetition_gate_passed:** {plan.repetition_gate_passed}",
        f"**offset_status:** {plan.offset_status}",
        "",
    ]
    if plan.residual_repetitions:
        lines.extend(
            [
                "## Residual repetitions",
                "",
                "| Kind | Clips | Snippet | Similarity |",
                "| --- | --- | --- | --- |",
            ]
        )
        for residual in plan.residual_repetitions:
            lines.append(
                f"| {residual.kind} | {residual.sentence_ids} "
                f"| {residual.snippet} | {residual.similarity:.3f} |"
            )
        lines.append("")
    else:
        lines.extend(["No residual repetitions.", ""])
    lines.extend(["## Removed segments", ""])
    if plan.removed_segments:
        lines.extend(["| In (s) | Out (s) | Reason |", "| --- | --- | --- |"])
        for removed in plan.removed_segments:
            lines.append(
                f"| {_format_seconds(removed.source_in_sample)} "
                f"| {_format_seconds(removed.source_out_sample)} "
                f"| {removed.reason} |"
            )
    else:
        lines.append("No removed segments.")
    lines.append("")
    return "\n".join(lines)


def _render_review_script(plan: CutPlan, graph: WordGraph) -> str:
    lines = [
        "# Review Script",
        "",
        "## Sumário",
        "",
        f"- edited_duration: {plan.edited_duration_sec:.3f} s",
        f"- segment_count: {len(plan.segments)}",
        f"- dropped_clips: {len(plan.dropped_clip_ids)}",
        f"- risky_cuts: {len(plan.risky_cuts)}",
        f"- review_flags: {len(plan.review_flags)}",
        "",
        "## Silêncios Longos Removidos (>= 30 s)",
        "",
    ]
    if plan.long_silent_gaps:
        for gap in plan.long_silent_gaps:
            lines.append(
                f"- SRC {_mmss_d(gap.source_start_sec)}–"
                f"{_mmss_d(gap.source_end_sec)} "
                f"({gap.duration_sec:.1f} s; edit {_mmss_d(gap.edit_sec)}): "
                f"{gap.reason}; visual={gap.visual_kind}"
            )
    else:
        lines.append("Nenhum silêncio longo removido.")
    lines.extend(["", "## Cortes Destrutivos a Confirmar", ""])
    if plan.destructive_drop_warnings:
        for warning in plan.destructive_drop_warnings:
            lines.append(
                f"- C{warning.clip_id} "
                f"({warning.unique_content_words} palavras de conteúdo; "
                f"cobertura {warning.coverage_ratio:.0%}): {warning.text}"
            )
    else:
        lines.append("Nenhum corte destrutivo pendente.")
    lines.extend(["", "## Continuidade Suspeita", ""])
    if plan.broken_continuity_warnings:
        for warning in plan.broken_continuity_warnings:
            lines.append(
                f"- C{warning.clip_id} após C{warning.previous_kept_clip_id}: "
                f"descartados {warning.dropped_between_ids}; "
                f"começa com “{warning.starts_with}”"
            )
    else:
        lines.append("Nenhuma continuidade suspeita.")
    lines.extend(["", "## Cortes"])
    for segment in plan.segments:
        source_in = frame_to_sample(
            segment.source_in_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        source_out = frame_to_sample(
            segment.source_out_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        timeline_in = frame_to_sample(
            segment.timeline_in_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        timeline_out = frame_to_sample(
            segment.timeline_out_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        lines.append(
            f"- **[EDIT {_mmss_d(timeline_in / SAMPLE_RATE)}–"
            f"{_mmss_d(timeline_out / SAMPLE_RATE)} | "
            f"SRC {_mmss_d(source_in / SAMPLE_RATE)}–"
            f"{_mmss_d(source_out / SAMPLE_RATE)}]** `{segment.clip_id}`"
        )
    lines.extend(["", "## Cortes Arriscados", ""])
    if plan.risky_cuts:
        for risky in plan.risky_cuts:
            word = risky.nearby_word or "[sem palavra próxima]"
            lines.append(
                f"- {risky.clip_id} {risky.edge} SRC {_mmss_d(risky.source_sec)}: "
                f"{risky.edge_db:.1f} dBFS ({word})"
            )
    else:
        lines.append("Nenhum corte arriscado.")
    lines.extend(["", "## Trechos Sem Fala Mantidos", ""])
    non_speech = [clip for clip in graph.clips if clip.kind == "non_speech_audio"]
    if non_speech:
        for clip in non_speech:
            lines.append(
                f"- C{clip.clip_id} SRC "
                f"{_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
                f"{_mmss_d(clip.end_sample / SAMPLE_RATE)}"
            )
    else:
        lines.append("Nenhum trecho sem fala mantido.")
    lines.append("")
    return "\n".join(lines)


def _render_csv(plan: CutPlan) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=[
            "clip_id",
            "source_in_s",
            "source_out_s",
            "timeline_in_s",
            "timeline_out_s",
            "duration_s",
            "applied_join_in",
        ],
    )
    writer.writeheader()
    for segment in plan.segments:
        source_in = frame_to_sample(
            segment.source_in_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        source_out = frame_to_sample(
            segment.source_out_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        timeline_in = frame_to_sample(
            segment.timeline_in_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        timeline_out = frame_to_sample(
            segment.timeline_out_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        )
        writer.writerow(
            {
                "clip_id": segment.clip_id,
                "source_in_s": f"{source_in / SAMPLE_RATE:.3f}",
                "source_out_s": f"{source_out / SAMPLE_RATE:.3f}",
                "timeline_in_s": f"{timeline_in / SAMPLE_RATE:.3f}",
                "timeline_out_s": f"{timeline_out / SAMPLE_RATE:.3f}",
                "duration_s": f"{(source_out - source_in) / SAMPLE_RATE:.3f}",
                "applied_join_in": segment.applied_join_in,
            }
        )
    return buffer.getvalue()


def _render_dropped_diff(plan: CutPlan, graph: WordGraph) -> str:
    lines = [
        "# Clipes Descartados",
        "",
        "| Clipe | SRC | Motivo | Texto descartado |",
        "| --- | --- | --- | --- |",
    ]
    dropped_ids = set(plan.dropped_clip_ids)
    for clip in sorted(graph.clips, key=lambda item: item.start_sample):
        if clip.clip_id not in dropped_ids:
            continue
        reason = "descartado manualmente"
        if "HALLUCINATION" in clip.flags:
            reason = "HALLUCINATION"
        elif "RETAKE_CANDIDATE" in clip.flags:
            reason = "RETAKE_CANDIDATE"
        lines.append(
            f"| C{clip.clip_id} | "
            f"{_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
            f"{_mmss_d(clip.end_sample / SAMPLE_RATE)} | "
            f"{reason} | {clip.text or '[sem texto]'} |"
        )
    return "\n".join(lines) + "\n"


def write_plan_reports(
    work: Path,
    plan: CutPlan,
    graph: WordGraph,
    rms_db_10ms: np.ndarray,
) -> None:
    """Atomically write all plan reports and vf_core bridge artifacts."""
    work_path = Path(work)
    work_path.mkdir(parents=True, exist_ok=True)
    write_text_atomic(
        work_path / "cut_plan.json",
        plan.model_dump_json(indent=2) + "\n",
    )
    write_text_atomic(work_path / "cut_audit.md", _render_audit(plan))
    write_text_atomic(work_path / "review_script.md", _render_review_script(plan, graph))
    write_text_atomic(work_path / "cut_plan.csv", _render_csv(plan))
    write_text_atomic(
        work_path / "dropped_clips_diff.md",
        _render_dropped_diff(plan, graph),
    )
    transcript = build_edited_transcript(plan, graph)
    write_json_atomic(work_path / "edited_transcript.json", transcript)
````

## File: src/vf_decup/setup_local.py
````python
"""Register vf_decup in a local OpenCode workspace, never in the global config.

The ``align`` extra installs ``torch``, ``torchaudio`` (MMS-300M) and
``transformers``; ``_mcp_command`` launches the server with that extra.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from vf_core.setup_local import SetupError as _CoreSetupError
from vf_core.setup_local import default_global_config_dirs, register_mcp_package
from vf_core.workspace import write_text_atomic

from . import __version__
from .mcp_server import run_self_check

ALIGN_EXTRA = "align"

_TESTAR_VFDECUP_DESCRIPTION = (
    "Teste completo do vf_decup 0.5.0 (Word-Atomic) na pasta atual"
)
_TESTAR_VFDECUP_BODY = """# /testarVFDecup — teste completo do vf_decup 0.5.0

Execute um teste ponta a ponta do motor `vf_decup` 0.5.0 usando o MCP
`vf_decup` registrado nesta pasta. Trabalhe dentro da pasta atual e
mostre um relatório PASS/FAIL claro ao final.

O protocolo v2 (`decup_run`, `decup_review`, `decup_apply`) está disponível
com compatibilidade total com as tools `cut_*`, CLI e artefatos `vf_core`
para integração no `vf_studio`; o fluxo abaixo valida o protocolo clássico.

1. **Mídia de teste**: procure um vídeo/áudio na pasta atual ou em
   subpastas (`*.mp4`, `*.mkv`, `*.mov`, `*.webm`, `*.wav`, `*.mp3`,
   `*.m4a`). Se não houver, gere um MP4 sintético curto com FFmpeg
   (`testsrc2` + `sine`, 4 s) dentro de `.vf_decup_test/` e informe o
   caminho usado.
2. **Health**: rode `cut_health(work_dir=".vf_decup_test/work")` e
   confirme `ok`, `vad_ok`, `aligner.ok`, `aligner.probe.ok`,
   `aligner.probe.device_used` e `forward_ok`. Se falhar, pare e
   mostre `error_code` e `fix_hint`.
3. **Análise**: rode `cut_analyze(video_path=..., work_dir=".vf_decup_test/work",
   language="pt", glossary=[...], topic="...")`. Se precisar de glossário,
   rode antes `sample_only=True`, extraia 15–35 termos de `sample_text`
   e repita com `glossary=[...]`. Confirme `reused_from_shared_cache`,
   `clip_count`, `speech_clip_count`, `non_speech_clip_count` e
   `editorial_counts`.
4. **Transcript**: rode `cut_transcript(work_dir, compact=True)` e leia 100%
   dos blocos até `next_offset == null` e `read_progress.complete == true`
   (ou use `cut_transcript(offset=0, limit=40, overlap=5)`). Resuma as
   flags encontradas; cada clipe traz `w0`/`w1` e clipes flagrados trazem
   `word_ids_text`.
5. **Locate phrase**: rode `cut_locate_phrase` com uma palavra/frase do
   transcript e confirme `count >= 1` (ou reporte ausência sem falhar o
   teste se a mídia não tiver fala).
6. **Plano + micro-verify**: rode `cut_plan` com `dry_run=True` e depois
   `dry_run=False`, `verify_audio=True`, usando `word_gap_ms=35`,
   `sentence_gap_ms=95`, `min_cut_silence_ms=160`, `edge_guard_ms=15`
   (ou os parâmetros simples que o usuário pedir) e
   `auto_apply_safe_actions=True` se houver repetições residuais.
   Confira `profile_used`, `residual_repetitions`,
   `destructive_drop_warnings`, `broken_continuity_warnings`,
   `long_silent_gaps`, `risky_cuts_count`, `verify_passed` e
   `verify_summary`. Se houver pendências, tente corrigir com
   `update_mode="merge"`/`trim_clips`/`discard_ranges`; não exporte com
   `repetition_gate_passed == false` ou `verify_passed != true`.
7. **Export**: rode `cut_export(work_dir, output_dir=".vf_decup_test/output",
   targets=["kdenlive"], require_verify=True)`. Confirme `ok`, o
   `.kdenlive` final, a cópia de estágio e os artefatos em
   `_dados/state/` e `_relatorios/` (`job_state`, `base_timeline`,
   `edited_transcript`, `source_transcript`, `audio_envelope`,
   roteiro editado).
8. **Cache/status**: rode `cut_reuse_or_status` para a mídia testada e
   informe `hit`, `cache_dir` e `available_bases`.
9. **Relatório final**: mostre uma tabela PASS/FAIL por etapa, o
   `profile_used`, `verify_summary`, avisos, caminhos de saída e o
   comando para repetir. Não apague `.vf_decup_test/` sem pedido.
"""


class SetupError(RuntimeError):
    """Raised when local workspace registration cannot proceed safely."""


def _project_root() -> Path | None:
    """Return the source checkout root when vf_decup runs from a project."""
    for parent in Path(__file__).resolve().parents:
        pyproject = parent / "pyproject.toml"
        if not pyproject.is_file():
            continue
        try:
            text = pyproject.read_text(encoding="utf-8")
        except OSError:
            continue
        if re.search(r'^name\s*=\s*"vf_decup"', text, re.MULTILINE):
            return parent
    return None


def _uv_available() -> bool:
    return shutil.which("uv") is not None


def _cuda_tag_from_version(version: str) -> str:
    match = re.search(r"\+cu(\d+)", version)
    return match.group(1) if match else ""


def _expected_torch_cuda_tag(torch_module: Any) -> str:
    version_tag = _cuda_tag_from_version(str(getattr(torch_module, "__version__", "")))
    if version_tag:
        return version_tag
    version_info = getattr(torch_module, "version", None)
    cuda_version = str(getattr(version_info, "cuda", "") or "")
    return re.sub(r"[^0-9]", "", cuda_version)


def verify_align_runtime() -> dict[str, Any]:
    """Fail closed when torch/torchaudio CUDA builds diverge or MMS_FA is missing.

    A CUDA-enabled ``torch`` must be paired with a ``torchaudio`` wheel from the
    same PyTorch index; silently accepting a CPU-only wheel is forbidden.
    """
    try:
        import torch
    except Exception as exc:
        raise SetupError(
            "Extra align incompleto: torch nao instalado "
            f"({exc}). Rode uv sync --extra align."
        ) from exc
    try:
        import torchaudio
    except Exception as exc:
        raise SetupError(
            "Extra align incompleto: torchaudio nao instalado "
            f"({exc}). Rode uv sync --extra align."
        ) from exc

    try:
        cuda_available = bool(torch.cuda.is_available())
    except Exception as exc:
        raise SetupError(f"Falha ao consultar CUDA do torch: {exc}") from exc

    torch_version = str(getattr(torch, "__version__", ""))
    torchaudio_version = str(getattr(torchaudio, "__version__", ""))
    expected_tag = _expected_torch_cuda_tag(torch)
    torchaudio_tag = _cuda_tag_from_version(torchaudio_version)

    if cuda_available and (
        not torchaudio_tag or (expected_tag and torchaudio_tag != expected_tag)
    ):
        raise SetupError(
            "Mismatch de indice PyTorch/torchaudio: torch "
            f"{torch_version or 'desconhecido'} e torchaudio "
            f"{torchaudio_version or 'desconhecido'} com CUDA ativo. "
            "Instale o wheel torchaudio do mesmo indice CUDA (pytorch-cu128) "
            "com uv sync --extra align; wheel CPU nao e aceito com GPU NVIDIA."
        )
    if expected_tag and torchaudio_tag and expected_tag != torchaudio_tag:
        raise SetupError(
            "Mismatch de indice PyTorch/torchaudio: torch "
            f"{torch_version or 'desconhecido'} (cu{expected_tag}) e torchaudio "
            f"{torchaudio_version or 'desconhecido'} (cu{torchaudio_tag}). "
            "Rode uv sync --extra align com o mesmo indice."
        )

    pipelines = getattr(torchaudio, "pipelines", None)
    if getattr(pipelines, "MMS_FA", None) is None:
        raise SetupError(
            "torchaudio instalado sem torchaudio.pipelines.MMS_FA. "
            "Rode uv sync --extra align e confira o indice CUDA do PyTorch."
        )

    return {
        "ok": True,
        "torch": torch_version,
        "torchaudio": torchaudio_version,
        "cuda_available": cuda_available,
        "cuda_tag": expected_tag or torchaudio_tag,
        "mms_fa": True,
    }


def _mcp_command() -> list[str]:
    project_root = _project_root()
    if project_root is not None and _uv_available():
        return [
            "uv",
            "run",
            "--extra",
            ALIGN_EXTRA,
            "--project",
            str(project_root),
            "vf_decup-mcp",
        ]
    return [
        str(Path(sys.executable).resolve()),
        "-m",
        "vf_decup.mcp_server",
    ]


def _guide_source() -> Path:
    repository_guide = Path(__file__).resolve().parents[2] / "AGENTS.md"
    if repository_guide.is_file():
        return repository_guide
    packaged_guide = Path(__file__).resolve().parent / "AGENTS.md"
    if packaged_guide.is_file():
        return packaged_guide
    raise SetupError("AGENTS.md not found; reinstall vf_decup with its package data")


def _install_testar_command(target: Path) -> list[Path]:
    """Install the ``/testarVFDecup`` OpenCode command in the workspace."""
    text = (
        "---\n"
        f"description: {_TESTAR_VFDECUP_DESCRIPTION}\n"
        "---\n\n"
        f"{_TESTAR_VFDECUP_BODY}"
    )
    written: list[Path] = []
    for directory_name in ("commands", "command"):
        directory = target / ".opencode" / directory_name
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / "testarVFDecup.md"
        write_text_atomic(destination, text, encoding="utf-8")
        written.append(destination.resolve())
    return written


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf_decup MCP server in ``target_dir/opencode.json``.

    Delegates the shared registration mechanics to
    ``vf_core.setup_local.register_mcp_package`` (global-config
    refusal, backup, BOM preservation, guide handling), keeping
    the vf_decup public contract (``vf_decup_guide`` key, command and
    self-check) intact.
    """
    target = Path(target_dir).expanduser().resolve()
    if not create and not target.exists():
        raise SetupError(
            f"target directory does not exist: {target}; "
            "create it first or pass --create"
        )
    if self_check:
        verify_align_runtime()
    try:
        summary = register_mcp_package(
            target_dir,
            create=create,
            self_check=self_check,
            server_name="vf_decup",
            version=__version__,
            global_config_dirs_fn=default_global_config_dirs,
            mcp_command_fn=_mcp_command,
            guide_source_fn=_guide_source,
            run_self_check_fn=run_self_check,
            guide_filename="VF_DECUP_GUIDE.md",
            preserve_bom=False,
        )
        command_paths = _install_testar_command(target)
        summary["test_command"] = str(command_paths[0])
        summary["test_commands"] = [str(path) for path in command_paths]
        return summary
    except _CoreSetupError as exc:
        raise SetupError(str(exc)) from exc

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf_decup-setup-local")
    parser.add_argument("target_dir", nargs="?", help="local OpenCode project directory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    parser.add_argument(
        "--no-self-check",
        action="store_true",
        help="skip FFmpeg/CUDA/NVENC self-check",
    )
    parser.add_argument(
        "--check-align",
        action="store_true",
        help="only verify torch/torchaudio CUDA alignment and MMS_FA availability",
    )
    args = parser.parse_args(argv)

    if args.check_align:
        if args.target_dir is not None:
            parser.error("--check-align does not accept target_dir")
        try:
            result = verify_align_runtime()
        except SetupError as exc:
            print(f"vf_decup setup failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.target_dir is None:
        parser.error("target_dir is required unless --check-align is used")

    try:
        summary = run(
            args.target_dir,
            create=args.create,
            self_check=not args.no_self_check,
        )
    except Exception as exc:
        print(f"vf_decup setup failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for warning in summary["warnings"]:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
````

## File: src/vf_decup/verify.py
````python
"""Read-only acoustic audit and surgical micro-verify for vf_decup v6.0."""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from vf_core.workspace import write_text_atomic

from . import asr
from .acoustic import (
    BIN_SAMPLES_16K,
    compute_rms_and_hf_10ms,
    estimate_hf_noise_floor_db,
    estimate_noise_floor_db,
)
from .models import (
    SAMPLE_RATE,
    CutPlan,
    VerifySummary,
    WordGraph,
)

detect_cuda_available = asr.detect_cuda_available

VERIFY_SAMPLE_RATE = 16000
SCALE_48K = SAMPLE_RATE // VERIFY_SAMPLE_RATE
SEAM_WINDOW_HALF_SEC = 1.5
SEAM_WINDOW_SEC = 3.0
FULL_VERIFY_CHUNK_SEC = 25.0
DEAD_RMS_MARGIN_DB = 4.5
DEAD_HF_MARGIN_DB = 9.0
SEAM_RISKY_TOLERANCE_SEC = 0.35
_WORD_RE = re.compile(r"[a-z0-9]+")
_STUTTER_STOPWORDS = frozenset(
    {"que", "muito", "bem", "mais", "ja", "devagar", "pouco", "nao", "sem", "nem", "nunca"}
)


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


def _tokens(text: str) -> list[str]:
    return _WORD_RE.findall(_fold(text))


def compute_plan_signature(plan: CutPlan) -> str:
    """Return a deterministic SHA-256 of plan version and cut segments."""
    payload = {
        "version": plan.version,
        "segments": [
            {
                "source_in_frame": segment.source_in_frame,
                "source_out_frame": segment.source_out_frame,
                "audio_source_in_sample": segment.audio_source_in_sample,
                "audio_source_out_sample": segment.audio_source_out_sample,
                "fade_in_samples": segment.fade_in_samples,
                "fade_out_samples": segment.fade_out_samples,
                "force_fade_in": segment.force_fade_in,
                "force_fade_out": segment.force_fade_out,
            }
            for segment in plan.segments
        ],
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sample_16k(sample_48k: int, audio_size: int) -> int:
    converted = int(round(sample_48k * VERIFY_SAMPLE_RATE / SAMPLE_RATE))
    return max(0, min(converted, audio_size))


def _apply_linear_fades(
    chunk: np.ndarray,
    *,
    fade_in_samples: int,
    fade_out_samples: int,
) -> np.ndarray:
    result = np.asarray(chunk, dtype=np.float32).copy()
    size = result.size
    if size <= 0:
        return result
    fade_in = min(
        max(0, int(round(fade_in_samples * VERIFY_SAMPLE_RATE / SAMPLE_RATE))),
        size,
    )
    fade_out = min(
        max(0, int(round(fade_out_samples * VERIFY_SAMPLE_RATE / SAMPLE_RATE))),
        size - fade_in if size > fade_in else size,
    )
    if fade_in > 0:
        ramp = np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
        result[:fade_in] *= ramp
    if fade_out > 0:
        ramp = np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
        result[size - fade_out :] *= ramp
    return result


def render_edited_audio_16k(
    plan: CutPlan,
    audio_16k: np.ndarray,
) -> tuple[np.ndarray, list[dict[str, object]]]:
    """Concatenate edited audio applying linear fades and returning seams."""
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    parts: list[np.ndarray] = []
    segment_specs: list[tuple[Any, int]] = []
    for segment in plan.segments:
        start = _sample_16k(segment.audio_source_in_sample, audio.size)
        end = _sample_16k(segment.audio_source_out_sample, audio.size)
        if end <= start:
            continue
        chunk = _apply_linear_fades(
            audio[start:end],
            fade_in_samples=segment.fade_in_samples,
            fade_out_samples=segment.fade_out_samples,
        )
        parts.append(chunk)
        segment_specs.append((segment, chunk.size))
    if not parts:
        return np.empty(0, dtype=np.float32), []

    rendered = np.ascontiguousarray(np.concatenate(parts), dtype=np.float32)
    seams: list[dict[str, object]] = []
    cumulative = 0
    previous_clip_id = ""
    previous_segment = None
    for index, (segment, size) in enumerate(segment_specs):
        if index > 0 and previous_segment is not None:
            seam_edit_sec = cumulative / VERIFY_SAMPLE_RATE
            risky = bool(
                previous_segment.force_fade_out
                or segment.force_fade_in
                or any(
                    abs(item.edit_sec - seam_edit_sec) <= SEAM_RISKY_TOLERANCE_SEC
                    or item.clip_id in {previous_clip_id, segment.clip_id}
                    for item in plan.risky_cuts
                )
            )
            seams.append(
                {
                    "seam_edit_sec": round(seam_edit_sec, 6),
                    "left_clip_id": previous_clip_id,
                    "right_clip_id": segment.clip_id,
                    "risky": risky,
                }
            )
        cumulative += size
        previous_clip_id = segment.clip_id
        previous_segment = segment
    return rendered, seams


def detect_dead_silences(
    edited_audio_16k: np.ndarray,
    *,
    noise_floor_db: float,
    hf_floor_db: float,
    max_allowed_silence_ms: int,
) -> list[dict[str, object]]:
    """Scan 100% of edited audio for continuous dead silences in both bands."""
    audio = np.asarray(edited_audio_16k, dtype=np.float32)
    if audio.ndim != 1 or audio.size < BIN_SAMPLES_16K:
        return []
    rms, hf_rms = compute_rms_and_hf_10ms(audio)
    size = min(rms.size, hf_rms.size)
    if size == 0:
        return []
    rms = rms[:size]
    hf_rms = hf_rms[:size]
    silent = (rms <= float(noise_floor_db) + DEAD_RMS_MARGIN_DB) & (
        hf_rms <= float(hf_floor_db) + DEAD_HF_MARGIN_DB
    )
    min_bins = max(1, int(round(max_allowed_silence_ms / 10.0)))
    dead: list[dict[str, object]] = []
    start: int | None = None
    for index, value in enumerate(silent):
        if value and start is None:
            start = index
        elif not value and start is not None:
            if index - start >= min_bins:
                start_sec = start * 0.01
                duration_sec = (index - start) * 0.01
                dead.append(
                    {
                        "edit_sec": round(start_sec, 3),
                        "start_sec": round(start_sec, 3),
                        "end_sec": round(index * 0.01, 3),
                        "duration_sec": round(duration_sec, 3),
                    }
                )
            start = None
    if start is not None and size - start >= min_bins:
        start_sec = start * 0.01
        duration_sec = (size - start) * 0.01
        dead.append(
            {
                "edit_sec": round(start_sec, 3),
                "start_sec": round(start_sec, 3),
                "end_sec": round(size * 0.01, 3),
                "duration_sec": round(duration_sec, 3),
            }
        )
    return dead


def _risky_seams(
    plan: CutPlan,
    graph: WordGraph,
    seams: Sequence[dict[str, object]],
) -> set[int]:
    risky_indices: set[int] = set()
    segments_by_clip = {segment.clip_id: segment for segment in plan.segments}
    dropped_clip_ids = set(plan.dropped_clip_ids)
    dropped_word_ids = set(plan.dropped_word_ids)
    retake_clip_ids = {
        clip.clip_id
        for clip in graph.clips
        if "RETAKE_CANDIDATE" in clip.flags
    }
    retake_words = {
        word.word_id
        for word in graph.words
        if "RETAKE_CANDIDATE" in word.flags
    }
    trim_clip_ids = {trim.clip_id for trim in plan.applied_trims}
    trim_words = [
        word
        for word in graph.words
        if (
            word.dropped
            and (
                word.drop_reason in {"trim", "range"}
                or word.clip_id in trim_clip_ids
            )
        )
        or word.word_id in dropped_word_ids
    ]
    for index, seam in enumerate(seams):
        seam_sec = float(seam["seam_edit_sec"])
        left = segments_by_clip.get(str(seam["left_clip_id"]))
        right = segments_by_clip.get(str(seam["right_clip_id"]))
        risky = False
        if left is not None and right is not None:
            if left.force_fade_out or right.force_fade_in:
                risky = True
        for item in plan.risky_cuts:
            if (
                abs(item.edit_sec - seam_sec) <= SEAM_RISKY_TOLERANCE_SEC
                or item.clip_id in {seam["left_clip_id"], seam["right_clip_id"]}
            ):
                risky = True
                break
        if not risky and plan.applied_trims and not trim_words:
            risky = True
        if not risky and left is not None and right is not None:
            gap_start = left.audio_source_out_sample
            gap_end = right.audio_source_in_sample
            low = min(gap_start, gap_end) - 4800
            high = max(gap_start, gap_end) + 4800
            if any(
                word.acoustic_end_sample > low
                and word.acoustic_start_sample < high
                for word in trim_words
            ):
                risky = True
            if not risky:
                for clip in graph.clips:
                    if clip.clip_id not in retake_clip_ids:
                        continue
                    clip_dropped = clip.clip_id in dropped_clip_ids or any(
                        word.clip_id == clip.clip_id
                        and word.word_id in retake_words
                        and word.dropped
                        for word in graph.words
                    )
                    if not clip_dropped:
                        continue
                    if (
                        clip.end_sample > min(gap_start, gap_end) - 48000
                        and clip.start_sample < max(gap_start, gap_end) + 48000
                    ):
                        risky = True
                        break
            if not risky:
                low_gap = min(gap_start, gap_end) - 48000
                high_gap = max(gap_start, gap_end) + 48000
                for word in graph.words:
                    if word.word_id not in retake_words or not word.dropped:
                        continue
                    if (
                        word.acoustic_end_sample > low_gap
                        and word.acoustic_start_sample < high_gap
                    ):
                        risky = True
                        break
        if risky:
            risky_indices.add(index)
    return risky_indices


def _select_windows(
    plan: CutPlan,
    graph: WordGraph,
    rendered: np.ndarray,
    seams: Sequence[dict[str, object]],
    *,
    full_verify: bool,
) -> list[tuple[int, int]]:
    total = int(rendered.size)
    if total <= 0:
        return []
    if full_verify:
        chunk = max(1, int(round(FULL_VERIFY_CHUNK_SEC * VERIFY_SAMPLE_RATE)))
        return [
            (start, min(total, start + chunk))
            for start in range(0, total, chunk)
            if min(total, start + chunk) > start
        ]
    risky_indices = _risky_seams(plan, graph, seams)
    if not risky_indices:
        return []
    half = int(round(SEAM_WINDOW_HALF_SEC * VERIFY_SAMPLE_RATE))
    intervals: list[tuple[int, int]] = []
    for index in sorted(risky_indices):
        seam_sec = float(seams[index]["seam_edit_sec"])
        center = int(round(seam_sec * VERIFY_SAMPLE_RATE))
        start = max(0, center - half)
        end = min(total, center + half)
        if end <= start:
            continue
        if intervals and start < intervals[-1][1]:
            intervals[-1] = (intervals[-1][0], max(intervals[-1][1], end))
        else:
            intervals.append((start, end))
    return intervals


def _value(obj: object, name: str, default: object = None) -> object:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _transcribe_windows(
    windows: Sequence[tuple[int, int]],
    rendered: np.ndarray,
    *,
    plan: CutPlan,
    language: str,
    model_size: str,
    hotwords: str | None,
    model_factory: Callable[..., Any] | None,
) -> tuple[list[dict[str, object]], list[str]]:
    del plan
    if not windows:
        return [], []
    requested_device = "cuda" if detect_cuda_available() else "cpu"
    compute_type = "float16" if requested_device == "cuda" else "int8"
    model = asr._transcription_model(
        model_size,
        device=requested_device,
        compute_type=compute_type,
        model_factory=model_factory,
    )
    heard: list[dict[str, object]] = []
    texts: list[str] = []
    for start, end in windows:
        window_audio = rendered[start:end]
        if window_audio.size == 0:
            continue
        candidates: dict[str, object] = {
            "language": language or None,
            "word_timestamps": True,
            "condition_on_previous_text": False,
        }
        if hotwords:
            candidates["hotwords"] = hotwords
        kwargs = asr._supported_transcribe_kwargs(model.transcribe, candidates)
        segments, _info = model.transcribe(window_audio, **kwargs)
        window_offset_sec = start / VERIFY_SAMPLE_RATE
        for segment in segments:
            text = str(_value(segment, "text", "") or "").strip()
            if text:
                texts.append(text)
            seg_start = float(_value(segment, "start", 0.0) or 0.0)
            for raw_word in _value(segment, "words", None) or []:
                word = str(_value(raw_word, "word", "") or "").strip()
                if not word:
                    continue
                word_start = float(
                    _value(raw_word, "start", seg_start) or seg_start
                )
                word_end = float(
                    _value(raw_word, "end", word_start) or word_start
                )
                heard.append(
                    {
                        "word": word,
                        "start_sec": round(window_offset_sec + word_start, 3),
                        "end_sec": round(window_offset_sec + word_end, 3),
                    }
                )
            if not (_value(segment, "words", None) or []):
                for token in _tokens(text):
                    heard.append(
                        {
                            "word": token,
                            "start_sec": round(window_offset_sec + seg_start, 3),
                            "end_sec": round(window_offset_sec + seg_start, 3),
                        }
                    )
    return heard, texts


def _heard_repetitions(
    heard: Sequence[dict[str, object]],
    plan: CutPlan,
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    tokens = [_tokens(str(item.get("word", ""))) for item in heard]
    flat_tokens = [token[0] if token else "" for token in tokens]
    confirmed = set(plan.confirm_verify_clip_ids)
    for index in range(1, len(heard)):
        token = flat_tokens[index]
        if not token or token != flat_tokens[index - 1]:
            continue
        if token in _STUTTER_STOPWORDS:
            continue
        edit_sec = float(heard[index].get("start_sec", 0.0) or 0.0)
        phrase = f"{heard[index - 1]['word']} {heard[index]['word']}"
        items.append(
            {
                "kind": "consecutive_word",
                "words": phrase,
                "snippet": phrase,
                "edit_sec": round(edit_sec, 3),
                "clip_ids": [],
                "status": "confirmed" if confirmed else "pending",
                "autocorrection": False,
                "suggested_action": {"inspect_edit_sec": round(edit_sec, 3)},
            }
        )
    for ngram_size in (2, 3):
        for position in range(0, len(flat_tokens) - 2 * ngram_size + 1):
            left = flat_tokens[position : position + ngram_size]
            right = flat_tokens[
                position + ngram_size : position + 2 * ngram_size
            ]
            if any(not token for token in [*left, *right]):
                continue
            if left != right:
                continue
            if not any(token not in _STUTTER_STOPWORDS for token in left):
                continue
            right_start = float(
                heard[position + ngram_size].get("start_sec", 0.0) or 0.0
            )
            phrase = " ".join(
                str(heard[index].get("word", ""))
                for index in range(
                    position + ngram_size,
                    position + 2 * ngram_size,
                )
            )
            content = [token for token in left if token not in _STUTTER_STOPWORDS]
            autocorrection = bool(
                len(content) >= 2
                and content[0][:5] == content[-1][:5]
            )
            items.append(
                {
                    "kind": "ngram_repeat",
                    "words": phrase,
                    "snippet": phrase,
                    "edit_sec": round(right_start, 3),
                    "clip_ids": [],
                    "status": "confirmed" if confirmed else "pending",
                    "autocorrection": autocorrection,
                    "suggested_action": {"inspect_edit_sec": round(right_start, 3)},
                }
            )
    return items


def _cache_summary(work: Path, signature: str) -> VerifySummary | None:
    report_path = work / "verify_report.json"
    if not report_path.is_file():
        return None
    try:
        summary = VerifySummary.model_validate_json(
            report_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return None
    if summary.plan_signature != signature:
        return None
    return summary


def _continuous_script(texts: Sequence[str]) -> str:
    joined = " ".join(text.strip() for text in texts if text.strip())
    if not joined:
        return "Nenhuma fala ouvida no áudio editado."
    sentences = re.split(r"(?<=[.!?])\s+", joined)
    paragraphs: list[str] = []
    for index in range(0, len(sentences), 3):
        paragraphs.append(" ".join(sentences[index : index + 3]).strip())
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


def run_read_only_verify(
    plan: CutPlan,
    graph: WordGraph,
    audio_16k: np.ndarray,
    work_dir: Path,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    hotwords: str | None = None,
    force_verify: bool = False,
    full_verify: bool = False,
    model_factory: Callable[..., Any] | None = None,
) -> VerifySummary:
    """Audit the edited audio with deterministic silence checks and surgical ASR."""
    started = time.perf_counter()
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    signature = compute_plan_signature(plan)

    if not force_verify:
        cached = _cache_summary(work, signature)
        if cached is not None:
            asr.unload_asr_models()
            return cached

    dead: list[dict[str, object]] = []
    heard: list[dict[str, object]] = []
    texts: list[str] = []
    try:
        rendered, seams = render_edited_audio_16k(plan, audio)
        max_allowed_ms = max(plan.spacing.sentence_gap_ms + 350, 750)
        noise_floor_db = (
            graph.noise_floor_db
            if np.isfinite(graph.noise_floor_db)
            else estimate_noise_floor_db(np.empty(0, dtype=np.float64))
        )
        hf_floor_db = (
            graph.hf_noise_floor_db
            if np.isfinite(graph.hf_noise_floor_db)
            else estimate_hf_noise_floor_db(np.empty(0, dtype=np.float64))
        )
        dead = detect_dead_silences(
            rendered,
            noise_floor_db=noise_floor_db,
            hf_floor_db=hf_floor_db,
            max_allowed_silence_ms=max_allowed_ms,
        )
        windows = _select_windows(
            plan,
            graph,
            rendered,
            seams,
            full_verify=full_verify,
        )
        heard, texts = _transcribe_windows(
            windows,
            rendered,
            plan=plan,
            language=language,
            model_size=model_size,
            hotwords=hotwords,
            model_factory=model_factory,
        )
    finally:
        asr.unload_asr_models()
    repetitions = _heard_repetitions(heard, plan)
    elapsed = time.perf_counter() - started

    report_path = work / "verify_report.json"
    script_path = work / "verify_script.md"
    summary = VerifySummary(
        dead_silences_count=len(dead),
        dead_silences=dead,
        heard_repetitions_count=len(repetitions),
        heard_repetitions=repetitions,
        elapsed_sec=round(elapsed, 3),
        verify_script_path=str(script_path),
        verify_report_path=str(report_path),
        plan_signature=signature,
        incremental_chunks_reused=0,
        incremental_chunks_transcribed=len(windows),
    )
    write_text_atomic(
        report_path,
        json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
    )

    lines = [
        "# Verify Script",
        "",
        "## Problemas Ouvidos no Áudio Editado",
        "",
    ]
    if dead:
        for item in dead:
            lines.append(
                f"- Silêncio morto em EDIT {float(item['edit_sec']):.2f} s "
                f"({float(item['duration_sec']):.2f} s)"
            )
    else:
        lines.append(f"- Nenhum silêncio morto >= {max_allowed_ms} ms.")
    if repetitions:
        for item in repetitions:
            lines.append(
                f"- {item['kind']}: \"{item['words']}\" em "
                f"EDIT {float(item['edit_sec']):.2f} s"
            )
    else:
        lines.append("- Nenhuma repetição ouvida.")
    lines.extend(["", "## Emendas para Conferência", ""])
    if seams:
        for index, seam in enumerate(seams, start=1):
            lines.append(
                f"J{index} [EDIT {float(seam['seam_edit_sec']):07.2f}] "
                f"{seam['left_clip_id']} || {seam['right_clip_id']}"
            )
    else:
        lines.append("Nenhuma emenda interna.")
    lines.extend(
        [
            "",
            "## Roteiro Contínuo Ouvido (Passada 2 da LLM)",
            "",
            _continuous_script(texts),
            "",
        ]
    )
    write_text_atomic(script_path, "\n".join(lines))
    return summary
````

## File: instalar_vf_decup.bat
````batch
@echo off
setlocal
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
echo vf_decup v0.5.0 - instalador (vf_decup.bat install)
call "%ROOT%\vf_decup.bat" install %*
if errorlevel 1 exit /b %errorlevel%
echo [install] Verificando torchaudio CUDA e torchaudio.pipelines.MMS_FA...
uv run --project "%ROOT%" --extra align python -m vf_decup.setup_local --check-align
if errorlevel 1 (
    echo ERRO: torchaudio CUDA/MMS_FA ausente ou com indice PyTorch divergente. Rode uv sync --project "%ROOT%" --extra align.
    exit /b 1
)
exit /b 0
````

## File: preparar_pasta_vf_decup.bat
````batch
@echo off
setlocal
chcp 65001 >nul
echo vf_decup v0.5.0 - preparar pasta para o MCP (/testarVFDecup)
call "%~dp0vf_decup.bat" prepare %*
exit /b %errorlevel%
````

## File: vf_decup.bat
````batch
@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

set "MODE=%~1"
if not defined MODE set "MODE=menu"
if /I "%MODE%"=="install" goto :install
if /I "%MODE%"=="instalar" goto :install
if /I "%MODE%"=="prepare" goto :prepare
if /I "%MODE%"=="preparar" goto :prepare
if /I "%MODE%"=="test" goto :test
if /I "%MODE%"=="testar" goto :test
if /I "%MODE%"=="menu" goto :menu

echo Uso: vf_decup.bat [install ^| prepare ^<pasta^> ^| test ^<pasta^> ^| menu]
echo.
echo   install              Instala/atualiza uv, FFmpeg e vf_decup com extra align
echo   prepare ^<pasta^>      Prepara a pasta de edicao para o MCP e /testarVFDecup
echo   test ^<pasta^>         Roda o teste local e valida a pasta preparada
echo   menu                 Abre o menu interativo (padrao)
exit /b 2

:menu
echo ==================================================
echo  vf_decup v0.5.0 - Word-Atomic / MCP / teste completo
echo ==================================================
echo  1) Instalar ou atualizar o vf_decup (uv + FFmpeg + align)
echo  2) Preparar pasta de edicao para o MCP (/testarVFDecup)
echo  3) Teste completo local (pytest + health + pasta)
echo  4) Sair
echo.
set "OPCAO="
set /p "OPCAO=Escolha uma opcao [1-4]: "
if "%OPCAO%"=="1" goto :install
if "%OPCAO%"=="2" goto :prepare
if "%OPCAO%"=="3" goto :test
if "%OPCAO%"=="4" exit /b 0
echo Opcao invalida.
goto :menu

:ensure_uv
where uv >nul 2>nul
if not errorlevel 1 exit /b 0
echo [setup] uv nao encontrado. Instalando...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 (
    echo ERRO: falha ao instalar o uv.
    exit /b 1
)
set "PATH=!USERPROFILE!\.local\bin;!PATH!"
where uv >nul 2>nul
if errorlevel 1 (
    echo ERRO: uv instalado, mas fora do PATH desta sessao. Feche e abra novamente.
    exit /b 1
)
exit /b 0

:ensure_ffmpeg
where ffmpeg >nul 2>nul
if errorlevel 1 goto :install_ffmpeg
where ffprobe >nul 2>nul
if not errorlevel 1 exit /b 0
:install_ffmpeg
echo [setup] FFmpeg/ffprobe nao encontrados. Tentando instalar com winget...
where winget >nul 2>nul
if errorlevel 1 (
    echo ERRO: winget indisponivel. Instale manualmente: winget install Gyan.FFmpeg
    exit /b 1
)
winget install Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 (
    echo ERRO: winget nao instalou o FFmpeg.
    exit /b 1
)
set "PATH=!LOCALAPPDATA!\Microsoft\WinGet\Links;!PATH!"
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo ERRO: FFmpeg instalado, mas fora do PATH desta sessao. Feche e abra novamente.
    exit /b 1
)
where ffprobe >nul 2>nul
if errorlevel 1 (
    echo ERRO: ffprobe nao encontrado apos instalar o FFmpeg.
    exit /b 1
)
exit /b 0

:do_install
call :ensure_uv
if errorlevel 1 exit /b 1
call :ensure_ffmpeg
if errorlevel 1 exit /b 1
echo [install] Sincronizando vf_decup v0.5.0 com extra align (torch + torchaudio/MMS-300M)...
uv sync --project "%ROOT%" --extra align
if errorlevel 1 (
    echo ERRO: uv sync falhou.
    exit /b 1
)
uv run --project "%ROOT%" --extra align vf_decup --version
if errorlevel 1 (
    echo ERRO: vf_decup nao respondeu ao --version.
    exit /b 1
)
uv run --project "%ROOT%" --extra align vf_decup-mcp --check >nul
if errorlevel 1 (
    echo ERRO: vf_decup-mcp --check falhou.
    exit /b 1
)
exit /b 0

:install
call :do_install
if errorlevel 1 goto :fail
echo.
echo Instalacao concluida. Para preparar uma pasta de edicao:
echo   vf_decup.bat prepare "C:\Caminho\Da\Sua\Pasta"
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 0

:prepare
set "TARGET=%~2"
if not defined TARGET set /p "TARGET=Digite o caminho completo da pasta de edicao: "
if not defined TARGET (
    echo ERRO: caminho da pasta de edicao vazio.
    goto :fail
)
call :do_install
if errorlevel 1 goto :fail
echo [prepare] Registrando MCP vf_decup e comando /testarVFDecup em "%TARGET%"...
uv run --project "%ROOT%" --extra align python -m vf_decup.setup_local "%TARGET%" --create
if errorlevel 1 (
    echo ERRO: falha ao preparar a pasta para o MCP.
    goto :fail
)
echo.
echo Pasta preparada com sucesso!
echo   Abra o OpenCode dentro de "%TARGET%"
echo   Digite /testarVFDecup para rodar o teste completo de ponta a ponta
echo   Config: "%TARGET%\opencode.json"
echo   Comando: "%TARGET%\.opencode\commands\testarVFDecup.md"
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 0

:test
set "TARGET=%~2"
call :do_install
if errorlevel 1 goto :fail
echo [test] Rodando suite de testes do vf_decup v0.5.0...
uv run --project "%ROOT%" pytest -q
if errorlevel 1 (
    echo ERRO: a suite de testes falhou.
    goto :fail
)
echo [test] Validando health local (sem probe pesado de modelo)...
uv run --project "%ROOT%" --extra align vf_decup health --no-probe-aligner
if errorlevel 1 (
    echo ERRO: vf_decup health retornou falha.
    goto :fail
)
if defined TARGET (
    if not exist "%TARGET%\opencode.json" (
        echo ERRO: "%TARGET%\opencode.json" nao encontrado. Rode prepare antes.
        goto :fail
    )
    if not exist "%TARGET%\.opencode\commands\testarVFDecup.md" (
        echo ERRO: comando /testarVFDecup ausente na pasta preparada.
        goto :fail
    )
    echo [test] Pasta preparada validada. Abra o OpenCode nela e digite /testarVFDecup
)
echo.
echo Teste local concluido com PASS.
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 0

:fail
echo.
echo Falha detectada. Leia as mensagens acima e tente novamente.
if /I "%MODE%"=="menu" goto :menu
pause
exit /b 1
````

## File: .opencode/commands/testarVFDecup.md
````markdown
---
description: Teste completo do vf_decup 0.5.0 (Word-Atomic) na pasta atual
---

# /testarVFDecup — teste completo do vf_decup 0.5.0

Execute um teste ponta a ponta do motor `vf_decup` 0.5.0 usando o MCP
`vf_decup` registrado nesta pasta. Trabalhe dentro da pasta atual e
mostre um relatório PASS/FAIL claro ao final.

O protocolo v2 (`decup_run`, `decup_review`, `decup_apply`) está disponível
com compatibilidade total com as tools `cut_*`, CLI e artefatos `vf_core`
para integração no `vf_studio`; o fluxo abaixo valida o protocolo clássico.

1. **Mídia de teste**: procure um vídeo/áudio na pasta atual ou em
   subpastas (`*.mp4`, `*.mkv`, `*.mov`, `*.webm`, `*.wav`, `*.mp3`,
   `*.m4a`). Se não houver, gere um MP4 sintético curto com FFmpeg
   (`testsrc2` + `sine`, 4 s) dentro de `.vf_decup_test/` e informe o
   caminho usado.
2. **Health**: rode `cut_health(work_dir=".vf_decup_test/work")` e
   confirme `ok`, `vad_ok`, `aligner.ok`, `aligner.probe.ok`,
   `aligner.probe.device_used` e `forward_ok`. Se falhar, pare e
   mostre `error_code` e `fix_hint`.
3. **Análise**: rode `cut_analyze(video_path=..., work_dir=".vf_decup_test/work",
   language="pt", glossary=[...], topic="...")`. Se precisar de glossário,
   rode antes `sample_only=True`, extraia 15–35 termos de `sample_text`
   e repita com `glossary=[...]`. Confirme `reused_from_shared_cache`,
   `clip_count`, `speech_clip_count`, `non_speech_clip_count` e
   `editorial_counts`.
4. **Transcript**: rode `cut_transcript(work_dir, compact=True)` e leia 100%
   dos blocos até `next_offset == null` e `read_progress.complete == true`
   (ou use `cut_transcript(offset=0, limit=40, overlap=5)`). Resuma as
   flags encontradas; cada clipe traz `w0`/`w1` e clipes flagrados trazem
   `word_ids_text`.
5. **Locate phrase**: rode `cut_locate_phrase` com uma palavra/frase do
   transcript e confirme `count >= 1` (ou reporte ausência sem falhar o
   teste se a mídia não tiver fala).
6. **Plano + micro-verify**: rode `cut_plan` com `dry_run=True` e depois
   `dry_run=False`, `verify_audio=True`, usando `word_gap_ms=35`,
   `sentence_gap_ms=95`, `min_cut_silence_ms=160`, `edge_guard_ms=15`
   (ou os parâmetros simples que o usuário pedir) e
   `auto_apply_safe_actions=True` se houver repetições residuais.
   Confira `profile_used`, `residual_repetitions`,
   `destructive_drop_warnings`, `broken_continuity_warnings`,
   `long_silent_gaps`, `risky_cuts_count`, `verify_passed` e
   `verify_summary`. Se houver pendências, tente corrigir com
   `update_mode="merge"`/`trim_clips`/`discard_ranges`; não exporte com
   `repetition_gate_passed == false` ou `verify_passed != true`.
7. **Export**: rode `cut_export(work_dir, output_dir=".vf_decup_test/output",
   targets=["kdenlive"], require_verify=True)`. Confirme `ok`, o
   `.kdenlive` final, a cópia de estágio e os artefatos em
   `_dados/state/` e `_relatorios/` (`job_state`, `base_timeline`,
   `edited_transcript`, `source_transcript`, `audio_envelope`,
   roteiro editado).
8. **Cache/status**: rode `cut_reuse_or_status` para a mídia testada e
   informe `hit`, `cache_dir` e `available_bases`.
9. **Relatório final**: mostre uma tabela PASS/FAIL por etapa, o
   `profile_used`, `verify_summary`, avisos, caminhos de saída e o
   comando para repetir. Não apague `.vf_decup_test/` sem pedido.
````

## File: tests/conftest.py
````python
from __future__ import annotations

import math
import wave
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pytest

from vf_decup import models


@pytest.fixture
def make_wav_16k(tmp_path: Path) -> Callable[..., Path]:
    """Write a deterministic mono 16 kHz PCM16 WAV file."""

    def _make(
        path: str | Path | None = None,
        *,
        seconds: float = 1.0,
        samples: Sequence[float] | np.ndarray | None = None,
        sample_rate: int = models.ANALYSIS_SAMPLE_RATE,
        tone_hz: float | None = 440.0,
        amplitude: float = 0.25,
    ) -> Path:
        target = Path(path) if path is not None else tmp_path / "audio_16k.wav"
        target.parent.mkdir(parents=True, exist_ok=True)
        if samples is None:
            count = max(1, int(round(seconds * sample_rate)))
            if tone_hz is None:
                data = np.zeros(count, dtype=np.float64)
            else:
                timestamps = np.arange(count, dtype=np.float64) / sample_rate
                data = amplitude * np.sin(2.0 * math.pi * tone_hz * timestamps)
        else:
            data = np.asarray(samples, dtype=np.float64)
        pcm = np.clip(np.round(data * 32767.0), -32768, 32767).astype("<i2")
        with wave.open(str(target), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            handle.writeframes(pcm.tobytes())
        return target

    return _make


@pytest.fixture
def synthetic_media(tmp_path: Path) -> models.MediaInfo:
    """Build a deterministic synthetic MediaInfo backed by a dummy file."""
    source = tmp_path / "synthetic_source.mp4"
    source.write_bytes(b"vf_decup synthetic media fixture")
    return models.MediaInfo(
        path=str(source),
        duration_sec=300 * 1001 / 30000,
        width=1920,
        height=1080,
        fps_num=30000,
        fps_den=1001,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=300,
        has_audio=True,
        bit_rate=2_000_000,
        audio_duration_samples=models.seconds_to_samples(300 * 1001 / 30000),
    )


@pytest.fixture
def make_word_graph() -> Callable[..., models.WordGraph]:
    """Build a WordGraph from explicit WordNodes and AtomicClips."""

    def _make(
        words: Sequence[models.WordNode] = (),
        *,
        clips: Sequence[models.AtomicClip] = (),
        duration_samples: int = models.SAMPLE_RATE,
        noise_floor_db: float = -60.0,
        hf_noise_floor_db: float = -70.0,
    ) -> models.WordGraph:
        return models.WordGraph(
            duration_samples=duration_samples,
            noise_floor_db=noise_floor_db,
            hf_noise_floor_db=hf_noise_floor_db,
            words=list(words),
            clips=list(clips),
        )

    return _make
````

## File: tests/test_real_media_golden.py
````python
"""Opt-in golden smoke against real speech media and real ASR/MMS models."""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import pytest
from vf_core.contracts import (
    AudioEnvelope,
    EditedTranscript,
    JobState,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import validate_kdenlive_file
from vf_core.melt import find_melt

from vf_decup import __version__, mcp_server, models
from vf_decup.media import probe_media

VRAM_LIMIT_BYTES = int(10.5 * 1024**3)
_MEDIA_SUFFIXES = {
    ".mp4",
    ".mkv",
    ".mov",
    ".webm",
    ".m4v",
    ".wav",
    ".mp3",
    ".m4a",
}
_SYNTHETIC_PAUSES_SEC = (0.8, 1.5)


def _invoke(tool: Any, **kwargs: Any) -> dict[str, Any]:
    fn = getattr(tool, "fn", tool)
    result = fn(**kwargs)
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    assert isinstance(result, dict)
    return result


def _find_teste_rapido_media() -> Path | None:
    candidates: list[Path] = []
    repo_root = Path(__file__).resolve().parents[1]
    for base in (Path.cwd() / "TesteRapido", repo_root / "TesteRapido"):
        if not base.is_dir():
            continue
        candidates.extend(
            sorted(
                path
                for path in base.rglob("*")
                if path.is_file() and path.suffix.casefold() in _MEDIA_SUFFIXES
            )
        )
        if candidates:
            return candidates[0].resolve()
    return None


def _ffmpeg_has_flite() -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return False
    try:
        completed = subprocess.run(
            [ffmpeg, "-hide_banner", "-filters"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return re.search(r"(?m)^\s*[A-Z.]+\s+flite\s+", completed.stdout) is not None


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.fail(
            "FFmpeg nao encontrado para gerar a midia golden sintetica. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> ou instale o FFmpeg."
        )
    try:
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        pytest.fail(
            "Falha ao gerar a midia golden sintetica via FFmpeg/flite: "
            f"{exc.stderr.strip() or exc}. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> para usar uma midia real."
        )


def _write_silence_wav(path: Path, seconds: float, *, rate: int = 48000) -> None:
    frames = int(round(seconds * rate))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames)


def _read_wav_pcm(path: Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    if channels != 1 or width != 2 or rate != 48000:
        pytest.fail(
            "WAV sintetico do golden precisa ser mono 16-bit 48 kHz "
            f"(got channels={channels}, width={width}, rate={rate})."
        )
    return frames, rate


def _generate_synthetic_video(output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None or not _ffmpeg_has_flite():
        pytest.fail(
            "FFmpeg sem o filtro flite para gerar fala sintetica e "
            "VF_DECUP_GOLDEN_VIDEO nao definido. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> ou use um FFmpeg "
            "compilado com libflite."
        )
    with tempfile.TemporaryDirectory(
        prefix="vf_decup-golden-",
        dir=str(output_path.parent),
    ) as temp_dir:
        temp = Path(temp_dir)
        speech_one = temp / "speech1.wav"
        speech_two = temp / "speech2.wav"
        _run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "flite=text='Golden media validation begins now.':voice=slt",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(speech_one),
            ]
        )
        _run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "flite=text='Second phrase confirms alignment end.':voice=slt",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(speech_two),
            ]
        )
        silence_short = temp / "silence_short.wav"
        silence_long = temp / "silence_long.wav"
        _write_silence_wav(silence_short, _SYNTHETIC_PAUSES_SEC[0])
        _write_silence_wav(silence_long, _SYNTHETIC_PAUSES_SEC[1])
        one, rate = _read_wav_pcm(speech_one)
        two, _rate_two = _read_wav_pcm(speech_two)
        short, _short_rate = _read_wav_pcm(silence_short)
        long, _long_rate = _read_wav_pcm(silence_long)
        combined = temp / "combined.wav"
        with wave.open(str(combined), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(one + short + two + long)
        duration_sec = (len(one) + len(short) + len(two) + len(long)) / (
            2 * rate
        )
        _run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c=black:s=320x180:r=30:d={duration_sec:.3f}",
                "-i",
                str(combined),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                "-shortest",
                str(output_path),
            ]
        )
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        pytest.fail(
            "Midia golden sintetica nao foi gerada. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>."
        )
    return output_path.resolve()


def _resolve_golden_media(
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> tuple[Path, str]:
    env_value = os.environ.get("VF_DECUP_GOLDEN_VIDEO", "").strip()
    markexpr = str(getattr(request.config.option, "markexpr", "") or "")
    normalized = markexpr.replace(" ", "")
    explicitly_selected = (
        "real_media" in normalized and "notreal_media" not in normalized
    )
    if env_value:
        candidate = Path(env_value).expanduser()
        if not candidate.is_file():
            message = (
                f"VF_DECUP_GOLDEN_VIDEO aponta para arquivo inexistente: "
                f"{candidate}. Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>."
            )
            if explicitly_selected:
                pytest.fail(message)
            pytest.skip(message)
        return candidate.resolve(), "env"

    if not explicitly_selected:
        pytest.skip(
            "Golden real_media e opt-in: rode `uv run pytest -m real_media -s` "
            "ou defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>."
        )

    if _ffmpeg_has_flite():
        return (
            _generate_synthetic_video(tmp_path / "golden_synthetic.mp4"),
            "flite",
        )
    sample = _find_teste_rapido_media()
    if sample is not None:
        return sample, "TesteRapido"
    pytest.fail(
        "FFmpeg sem filtro flite e nenhuma amostra em TesteRapido/. "
        "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> ou use um FFmpeg com "
        "libflite para gerar a fala sintetica do golden smoke."
    )


def _validate_state_artifacts(state_dir: Path) -> int:
    assert state_dir.is_dir(), f"_dados/state ausente: {state_dir}"
    validators: dict[str, Any] = {
        "_job_state.json": JobState,
        "_base_timeline.json": BaseTimeline,
        "_edited_transcript.json": EditedTranscript,
        "_source_transcript.json": EditedTranscript,
        "_audio_envelope.json": AudioEnvelope,
    }
    validated = 0
    for suffix, model_type in validators.items():
        matches = sorted(state_dir.glob(f"*{suffix}"))
        assert len(matches) == 1, (
            f"artefato vf_core esperado {suffix} em {state_dir}: {matches}"
        )
        model_type.model_validate_json(
            matches[0].read_text(encoding="utf-8-sig")
        )
        validated += 1
    return validated


@pytest.mark.real_media
def test_real_media_golden_smoke(
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> None:
    media_path, source_kind = _resolve_golden_media(tmp_path, request)
    work = tmp_path / "golden_work"
    output = tmp_path / "golden_output"
    assert __version__ == "0.5.0"
    print(
        f"\n[real_media] version={__version__} fonte={source_kind} "
        f"midia={media_path}"
    )

    health_started = time.perf_counter()
    health = _invoke(mcp_server.cut_health, work_dir=str(work))
    health_elapsed = time.perf_counter() - health_started
    assert health.get("ok") is True, health
    assert health.get("package_version") == "0.5.0", health
    assert health.get("vad_ok") is True, health
    aligner_info = health.get("aligner")
    assert isinstance(aligner_info, dict), health
    assert aligner_info.get("forward_ok") is True, aligner_info
    print(f"[real_media] health={health_elapsed:.3f}s")

    try:
        import torch
    except ImportError:
        torch = None
    if torch is not None and torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    language = os.environ.get("VF_DECUP_GOLDEN_LANGUAGE") or (
        "en" if source_kind == "flite" else "pt"
    )
    model_size = os.environ.get("VF_DECUP_GOLDEN_MODEL") or "large-v3"
    run_started = time.perf_counter()
    run_payload = _invoke(
        mcp_server.decup_run,
        video_path=str(media_path),
        work_dir=str(work),
        output_dir=str(output),
        language=language,
        model_size=model_size,
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=180,
        targets=["kdenlive"],
        verify=True,
        full_verify=False,
    )
    run_elapsed = time.perf_counter() - run_started
    assert run_payload.get("ok") is True, run_payload
    assert run_payload.get("protocol_version") == "2.0", run_payload
    assert run_payload.get("status") == "ok", run_payload
    assert run_payload.get("stage_stopped") is None, run_payload
    analyzed = run_payload.get("analyze")
    assert isinstance(analyzed, dict), run_payload
    assert analyzed.get("ok") is True, analyzed
    device_used = str(analyzed.get("device_used") or "").strip()
    assert device_used, analyzed
    peak_vram_gib: float | None = None
    if torch is not None and torch.cuda.is_available():
        peak_bytes = int(torch.cuda.max_memory_allocated())
        peak_vram_gib = peak_bytes / (1024**3)
        assert peak_bytes < VRAM_LIMIT_BYTES, (
            f"Pico de VRAM {peak_vram_gib:.2f} GiB >= limite 10.5 GiB"
        )
    print(
        f"[real_media] run={run_elapsed:.3f}s device={device_used} "
        f"peak_vram={peak_vram_gib if peak_vram_gib is not None else 'n/a'}"
    )

    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8-sig")
    )
    assert graph.version == "0.5"
    analysis_cache = json.loads(
        (work / "analysis_cache.json").read_text(encoding="utf-8-sig")
    )
    assert analysis_cache.get("version") == "0.5.0", analysis_cache
    aligned_payload = json.loads(
        (work / "aligned_words.json").read_text(encoding="utf-8-sig")
    )
    assert aligned_payload.get("version") == mcp_server.aligner.ALIGNER_CACHE_VERSION
    entries = aligned_payload.get("entries")
    assert isinstance(entries, dict), aligned_payload
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    speech_ids_with_words = {
        word.clip_id for word in graph.words if word.clip_id in speech_clip_ids
    }
    assert speech_ids_with_words, (graph.clips, graph.words)
    assert set(entries) == {
        str(clip_id) for clip_id in speech_ids_with_words
    }, entries
    for clip_id_text, items in entries.items():
        clip_id = int(clip_id_text)
        clip_words = [word for word in graph.words if word.clip_id == clip_id]
        assert isinstance(items, list) and items, entries
        assert [item["index"] for item in items] == [
            word.word_id for word in clip_words
        ]
        for item, word in zip(items, clip_words, strict=True):
            assert item["text"] == word.text
            assert item["start_sample"] == word.acoustic_start_sample
            assert item["end_sample"] == word.acoustic_end_sample
    print(
        f"[real_media] aligned_words={len(entries)} clip(s) "
        f"words={len(graph.words)}"
    )

    compact = _invoke(
        mcp_server.cut_transcript,
        work_dir=str(work),
        compact=True,
    )
    assert compact.get("ok") is True, compact
    assert compact.get("read_progress", {}).get("complete") is True, compact
    assert compact.get("clips"), compact
    for item in compact["clips"]:
        assert "w0" in item and "w1" in item, item

    reviewed = _invoke(
        mcp_server.decup_review,
        work_dir=str(work),
        include_clean_words=True,
    )
    assert reviewed.get("ok") is True, reviewed
    assert reviewed.get("protocol_version") == "2.0", reviewed
    assert reviewed.get("total_clips") == len(graph.clips), reviewed
    assert reviewed.get("total_words") == len(graph.words), reviewed
    assert reviewed.get("read_progress", {}).get("complete") is True, reviewed
    review_clips = reviewed.get("clips")
    assert isinstance(review_clips, list) and review_clips, reviewed
    for clip in review_clips:
        assert {
            "id",
            "kind",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
        } <= set(clip), clip
        if clip["kind"] == "speech":
            words = clip.get("words")
            assert isinstance(words, list) and words, clip
            assert all(
                isinstance(word.get("word_id"), int) and word.get("word")
                for word in words
            ), clip
    print(
        f"[real_media] review clips={reviewed.get('total_clips')} "
        f"candidates={len(reviewed.get('editorial_candidates') or [])}"
    )

    planned = run_payload.get("plan")
    assert isinstance(planned, dict), run_payload
    assert planned.get("ok") is True, planned
    assert planned.get("protocol_version") == "2.0", planned
    assert planned.get("verify_passed") is True, planned
    verify_summary = planned.get("verify_summary")
    assert isinstance(verify_summary, dict), planned
    dead_count = int(verify_summary.get("dead_silences_count", -1))
    assert dead_count == 0, verify_summary
    plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8-sig")
    )
    assert plan.version == "0.5"
    assert plan.spacing.word_gap_ms == 40
    assert plan.spacing.sentence_gap_ms == 110
    print(
        f"[real_media] plan edited={plan.edited_duration_sec:.3f}s "
        f"segments={len(plan.segments)} dead_silences={dead_count}"
    )

    exported = run_payload.get("export")
    assert isinstance(exported, dict), run_payload
    assert exported.get("ok") is True, exported
    kdenlive_path = Path(str(exported.get("kdenlive_final_path") or ""))
    assert kdenlive_path.is_file(), exported
    kdenlive_report = validate_kdenlive_file(kdenlive_path)
    assert int(kdenlive_report.get("video_clips", 0)) >= 1
    state_dir = output / "_dados" / "state"
    validated_artifacts = _validate_state_artifacts(state_dir)
    assert validated_artifacts == 5
    print(
        f"[real_media] export kdenlive={kdenlive_path.name} "
        f"vf_core_artifacts={validated_artifacts}"
    )

    if find_melt() is not None:
        melt_started = time.perf_counter()
        preview = _invoke(
            mcp_server.cut_export,
            work_dir=str(work),
            output_dir=str(output),
            targets=["preview"],
        )
        melt_elapsed = time.perf_counter() - melt_started
        assert preview.get("ok") is True, preview
        preview_item = next(
            (
                item
                for item in preview.get("outputs", [])
                if isinstance(item, dict) and item.get("target") == "preview"
            ),
            None,
        )
        assert isinstance(preview_item, dict), preview
        assert preview_item.get("valid") is True, preview_item
        preview_path = Path(str(preview_item.get("path") or ""))
        assert preview_path.is_file(), preview_item
        preview_info = probe_media(preview_path)
        assert preview_info.has_audio is True, preview_info
        assert preview_info.width > 0 and preview_info.height > 0
        source_fps = plan.media.fps_num / plan.media.fps_den
        tolerance_sec = max(0.25, 2.0 / source_fps)
        assert abs(preview_info.duration_sec - plan.edited_duration_sec) <= (
            tolerance_sec
        )
        expected_frames = int(preview_item.get("expected_frames") or 0)
        if expected_frames > 0:
            assert abs(preview_info.total_frames - expected_frames) <= 2
        print(f"[real_media] preview_melt={melt_elapsed:.3f}s")
    else:
        print("[real_media] melt ausente; render preview opt-in nao executado")
````

## File: tests/test_asr_aligner.py
````python
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vf_decup import aligner, asr, models, phonetics


@pytest.fixture(autouse=True)
def _clear_asr_model_cache() -> Iterator[None]:
    asr.unload_asr_models()
    yield
    asr.unload_asr_models()


def _raw_word(
    text: str,
    start_sample: int,
    end_sample: int,
    *,
    probability: float | None = 0.9,
) -> asr.RawAsrWord:
    return asr.RawAsrWord(
        text=text,
        start_sample=start_sample,
        end_sample=end_sample,
        probability=probability,
        no_speech_prob=0.01,
        vad_prob=1.0,
    )


class _FakeModel:
    def __init__(self, segments: list[SimpleNamespace]) -> None:
        self.segments = segments
        self.calls: list[tuple[int, dict[str, object]]] = []

    def transcribe(
        self,
        audio: np.ndarray,
        **kwargs: object,
    ) -> tuple[list[SimpleNamespace], SimpleNamespace]:
        self.calls.append((int(np.asarray(audio).size), dict(kwargs)))
        info = SimpleNamespace(language="pt", language_probability=0.95)
        return list(self.segments), info


class _FakePipeline:
    instances: list[_FakePipeline] = []

    def __init__(self, model: object) -> None:
        self.model = model
        self.calls: list[tuple[int, dict[str, object]]] = []
        _FakePipeline.instances.append(self)

    def transcribe(
        self,
        audio: np.ndarray,
        **kwargs: object,
    ) -> tuple[list[SimpleNamespace], SimpleNamespace]:
        self.calls.append((int(np.asarray(audio).size), dict(kwargs)))
        info = SimpleNamespace(language="pt", language_probability=0.9)
        return [], info


class _ClipTimestampPipeline:
    instances: list[_ClipTimestampPipeline] = []

    def __init__(self, model: object) -> None:
        self.model = model
        self.calls: list[tuple[int, dict[str, object]]] = []
        _ClipTimestampPipeline.instances.append(self)

    def transcribe(
        self,
        audio: np.ndarray,
        *,
        clip_timestamps: list[dict[str, object]] | None = None,
        batch_size: int = 8,
        vad_filter: bool = True,
        **kwargs: object,
    ) -> tuple[list[SimpleNamespace], SimpleNamespace]:
        self.calls.append(
            (
                int(np.asarray(audio).size),
                {
                    **kwargs,
                    "clip_timestamps": clip_timestamps,
                    "batch_size": batch_size,
                    "vad_filter": vad_filter,
                },
            )
        )
        info = SimpleNamespace(language="pt", language_probability=0.9)
        return [], info


def test_build_macro_chunks_45s_continuous_speech_uses_overlap() -> None:
    sample_rate = asr.ASR_SAMPLE_RATE
    audio = np.zeros(sample_rate * 45, dtype=np.float32)
    bins = 45 * 100
    vad = np.ones(bins, dtype=np.float64)
    rms = np.full(bins, -20.0, dtype=np.float64)
    chunks, non_speech = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
    )
    assert non_speech == []
    assert len(chunks) == 2
    assert all(isinstance(chunk, asr.MacroChunk) for chunk in chunks)
    max_samples = int(asr.MACRO_CHUNK_MAX_SEC * sample_rate)
    for chunk in chunks:
        assert chunk.end_sample_16k > chunk.start_sample_16k
        assert chunk.end_sample_16k - chunk.start_sample_16k <= max_samples
    assert chunks[0].start_sample_16k == 0
    assert chunks[-1].end_sample_16k == audio.size
    overlap_expected = int(round(asr.MACRO_CHUNK_OVERLAP_SEC * sample_rate))
    assert chunks[0].overlap_right_samples == overlap_expected
    assert chunks[1].overlap_left_samples == overlap_expected
    assert (
        chunks[0].end_sample_16k - chunks[1].start_sample_16k
        == overlap_expected
    )


def test_build_macro_chunks_45s_continuous_speech_prefers_breath_pause() -> None:
    sample_rate = asr.ASR_SAMPLE_RATE
    audio = np.zeros(sample_rate * 45, dtype=np.float32)
    bins = 45 * 100
    vad = np.ones(bins, dtype=np.float64)
    rms = np.full(bins, -20.0, dtype=np.float64)
    vad[2000:2020] = 0.05
    chunks, non_speech = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
    )
    assert non_speech == []
    assert len(chunks) == 2
    split_sample = ((2000 + 2020) // 2) * asr.BIN_SAMPLES_16K
    assert chunks[0].end_sample_16k == split_sample
    assert chunks[1].start_sample_16k == split_sample
    assert chunks[0].overlap_right_samples == 0
    assert chunks[1].overlap_left_samples == 0
    assert chunks[0].start_sample_16k == 0
    assert chunks[-1].end_sample_16k == audio.size
    max_samples = int(asr.MACRO_CHUNK_MAX_SEC * sample_rate)
    assert all(
        chunk.end_sample_16k - chunk.start_sample_16k <= max_samples
        for chunk in chunks
    )


def test_build_macro_chunks_splits_70s_continuous_speech() -> None:
    sample_rate = asr.ASR_SAMPLE_RATE
    audio = np.zeros(sample_rate * 70, dtype=np.float32)
    bins = 70 * 100
    vad = np.ones(bins, dtype=np.float64)
    rms = np.full(bins, -20.0, dtype=np.float64)
    chunks, non_speech = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
    )
    assert non_speech == []
    assert len(chunks) >= 3
    max_samples = int(asr.MACRO_CHUNK_MAX_SEC * sample_rate)
    for chunk in chunks:
        assert chunk.end_sample_16k > chunk.start_sample_16k
        assert chunk.end_sample_16k - chunk.start_sample_16k <= max_samples
    assert chunks[0].start_sample_16k == 0
    assert chunks[-1].end_sample_16k == audio.size


def test_deduplicate_overlap_words_keeps_higher_context_occurrence() -> None:
    sample_rate_16k = asr.ASR_SAMPLE_RATE
    sample_rate_48k = models.SAMPLE_RATE
    left_chunk = asr.MacroChunk(
        start_sample_16k=0,
        end_sample_16k=30 * sample_rate_16k,
        overlap_right_samples=8000,
    )
    right_chunk = asr.MacroChunk(
        start_sample_16k=int(29.5 * sample_rate_16k),
        end_sample_16k=45 * sample_rate_16k,
        overlap_left_samples=8000,
    )
    midpoint = int(29.75 * sample_rate_48k)
    duplicate_left = _raw_word(
        "fronteira",
        midpoint - 2400,
        midpoint + 2400,
    )
    duplicate_right = _raw_word(
        "fronteira",
        midpoint - 2400,
        midpoint + 2400,
    )
    unique_left = _raw_word(
        "esquerda",
        int(29.6 * sample_rate_48k) - 2400,
        int(29.6 * sample_rate_48k) + 2400,
    )
    unique_right = _raw_word(
        "direita",
        int(29.8 * sample_rate_48k) - 2400,
        int(29.8 * sample_rate_48k) + 2400,
    )
    deduped = asr.deduplicate_overlap_words(
        [
            (left_chunk, [unique_left, duplicate_left]),
            (right_chunk, [duplicate_right, unique_right]),
        ]
    )
    assert deduped == [unique_left, duplicate_left, unique_right]


def test_deduplicate_overlap_words_keeps_occurrence_farther_from_chunk_edge() -> None:
    sample_rate_16k = asr.ASR_SAMPLE_RATE
    sample_rate_48k = models.SAMPLE_RATE
    left_chunk = asr.MacroChunk(
        start_sample_16k=0,
        end_sample_16k=30 * sample_rate_16k,
        overlap_right_samples=8000,
    )
    right_chunk = asr.MacroChunk(
        start_sample_16k=int(29.5 * sample_rate_16k),
        end_sample_16k=45 * sample_rate_16k,
        overlap_left_samples=8000,
    )
    midpoint = int(29.90 * sample_rate_48k)
    duplicate_left = _raw_word("fronteira", midpoint - 2400, midpoint + 2400)
    duplicate_right = _raw_word("fronteira", midpoint - 2400, midpoint + 2400)
    deduped = asr.deduplicate_overlap_words(
        [
            (left_chunk, [duplicate_left]),
            (right_chunk, [duplicate_right]),
        ]
    )
    assert deduped == [duplicate_right]


def test_build_macro_chunks_respects_vad_and_non_speech_thresholds() -> None:
    bins = 600
    audio = np.zeros(bins * asr.BIN_SAMPLES_16K, dtype=np.float32)
    vad = np.full(bins, 0.4, dtype=np.float64)
    rms = np.full(bins, -60.0, dtype=np.float64)
    vad[200:260] = 0.05
    rms[200:260] = -15.0

    default_chunks, default_spans = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
    )
    assert default_chunks == []
    assert default_spans == []

    chunks, spans = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
        vad_threshold=0.3,
        non_speech_min_sec=0.5,
        non_speech_min_db=-20.0,
    )
    assert chunks
    assert len(spans) == 1
    assert spans[0][:2] == (
        200 * asr.BIN_SAMPLES_48K,
        260 * asr.BIN_SAMPLES_48K,
    )

    _quiet_chunks, quiet_spans = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
        vad_threshold=0.3,
        non_speech_min_sec=0.5,
        non_speech_min_db=-10.0,
    )
    assert quiet_spans == []


def test_build_macro_chunks_breaks_at_long_silence_and_flags_loud_noise() -> None:
    bins = 1000
    audio = np.zeros(bins * 160, dtype=np.float32)
    rms = np.full(bins, -60.0, dtype=np.float64)
    vad = np.ones(bins, dtype=np.float64)
    # Speech 0..6s, loud non-speech 8..9.5s, speech 9.5..12s, quiet 12..13.5s.
    vad[300:450] = 0.05
    rms[300:450] = -12.0
    vad[600:800] = 0.05
    rms[600:800] = -15.0
    vad[800:950] = 1.0
    vad[700:800] = 0.05
    rms[700:800] = -40.0
    chunks, non_speech = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
    )
    assert len(non_speech) == 1
    start, end, peak = non_speech[0]
    assert start == 300 * 480
    assert end == 450 * 480
    assert peak == pytest.approx(-12.0)
    assert len(chunks) >= 2


def test_build_macro_chunks_splits_speech_on_one_point_two_second_silence() -> None:
    bins = 1400
    audio = np.zeros(bins * 160, dtype=np.float32)
    vad = np.zeros(bins, dtype=np.float64)
    rms = np.full(bins, -20.0, dtype=np.float64)
    vad[0:600] = 1.0
    vad[800:1400] = 1.0
    chunks, _non_speech = asr.build_macro_chunks(
        audio,
        vad,
        rms,
        noise_floor_db=-60.0,
    )
    assert len(chunks) == 2
    assert chunks[0].end_sample_16k <= 620 * 160
    assert chunks[1].start_sample_16k >= 780 * 160
    assert chunks[0].end_sample_16k < chunks[1].start_sample_16k


def test_compute_vad_probs_10ms_maps_fake_outputs() -> None:
    audio = np.zeros(16000, dtype=np.float32)
    direct = asr.compute_vad_probs_10ms(
        audio,
        vad_probs_fn=lambda _audio: np.linspace(-1.0, 2.0, 100),
    )
    assert direct.shape == (100,)
    assert float(np.min(direct)) == 0.0
    assert float(np.max(direct)) == 1.0

    windowed = asr.compute_vad_probs_10ms(
        audio,
        vad_probs_fn=lambda _audio: np.full((32, 1), 0.75),
    )
    assert windowed.shape == (100,)
    assert np.allclose(windowed, 0.75)

    empty = asr.compute_vad_probs_10ms(
        np.zeros(100, dtype=np.float32),
        vad_probs_fn=lambda _audio: pytest.fail("must not call VAD for <10ms"),
    )
    assert empty.shape == (0,)


def test_compute_vad_probs_10ms_uses_silero_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeVad:
        def __call__(self, padded: np.ndarray) -> np.ndarray:
            assert padded.size % 512 == 0
            return np.full((padded.size // 512, 1), 0.9)

    import faster_whisper.vad as vad_module

    monkeypatch.setattr(vad_module, "get_vad_model", lambda: _FakeVad())
    probs = asr.compute_vad_probs_10ms(np.zeros(2000, dtype=np.float32))
    assert probs.shape == (12,)
    assert np.allclose(probs, 0.9)


def test_transcribe_audio_batched_filters_hallucinations_and_passes_kwargs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)
    valid_words = [
        SimpleNamespace(word="ola", start=0.10, end=0.30, probability=0.9),
        SimpleNamespace(word="mundo", start=0.35, end=0.55, probability=0.85),
        SimpleNamespace(word="teste", start=0.60, end=0.80, probability=0.8),
    ]
    hallucinated_rate_words = [
        SimpleNamespace(word=f"w{index}", start=1.0 + index * 0.05, end=1.05 + index * 0.05)
        for index in range(6)
    ]
    segments = [
        SimpleNamespace(
            start=0.0,
            end=1.0,
            text="ola mundo teste",
            words=valid_words,
            compression_ratio=1.2,
            no_speech_prob=0.01,
        ),
        SimpleNamespace(
            start=0.0,
            end=1.0,
            text="alucinacao",
            words=valid_words[:2],
            compression_ratio=3.0,
            no_speech_prob=0.01,
        ),
        SimpleNamespace(
            start=1.0,
            end=1.3,
            text="muita coisa rapida",
            words=hallucinated_rate_words,
            compression_ratio=1.1,
            no_speech_prob=0.01,
        ),
    ]
    fake_model = _FakeModel(segments)
    factory_calls: list[tuple[str, str]] = []

    def factory(
        model_size: str,
        *,
        device: str,
        compute_type: str,
    ) -> _FakeModel:
        assert model_size == "large-v3"
        factory_calls.append((device, compute_type))
        return fake_model

    audio = np.zeros(asr.ASR_SAMPLE_RATE * 5, dtype=np.float32)
    rms = np.full(500, -20.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        language="pt",
        glossary=["OpenCode"],
        topic="decupagem",
        initial_prompt="prompt inicial",
        vad_probs_fn=lambda _audio: np.ones(500),
        model_factory=factory,
    )
    assert factory_calls == [("cpu", "int8")]
    assert [word.text for word in result.words] == ["ola", "mundo", "teste"]
    assert result.words[0].start_sample == pytest.approx(0.10 * models.SAMPLE_RATE, abs=2)
    assert result.words[0].vad_prob == pytest.approx(1.0)
    assert result.language == "pt"
    assert result.language_probability == pytest.approx(0.95)
    assert result.duration_sec == pytest.approx(5.0)
    assert result.chunk_count == 1
    assert result.device_requested == "cpu"
    assert result.device_used == "cpu"
    assert result.compute_type == "int8"
    assert result.cuda_fallback_reason is None
    assert result.vad_probs_10ms.shape == (500,)
    _size, kwargs = fake_model.calls[0]
    assert kwargs["word_timestamps"] is True
    assert kwargs["condition_on_previous_text"] is False
    assert kwargs["vad_filter"] is False
    assert "beam_size" not in kwargs
    assert "OpenCode" in str(kwargs["hotwords"])
    assert kwargs["initial_prompt"] == "prompt inicial"


def test_transcribe_audio_batched_uses_batched_pipeline_without_factory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)
    _FakePipeline.instances.clear()

    class _FakeWhisperModel:
        def __init__(self, model_size: str, *, device: str, compute_type: str) -> None:
            self.model_size = model_size
            self.device = device
            self.compute_type = compute_type

    monkeypatch.setattr(asr, "WhisperModel", _FakeWhisperModel)
    monkeypatch.setattr(asr, "BatchedInferencePipeline", _FakePipeline)
    audio = np.zeros(asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        vad_probs_fn=lambda _audio: np.ones(200),
    )
    assert result.chunk_count == 1
    assert len(_FakePipeline.instances) == 1
    pipeline = _FakePipeline.instances[0]
    assert isinstance(pipeline.model, _FakeWhisperModel)
    _size, kwargs = pipeline.calls[0]
    assert kwargs["batch_size"] == asr.DEFAULT_CPU_BATCH_SIZE
    assert kwargs["word_timestamps"] is True
    assert kwargs["condition_on_previous_text"] is False
    assert kwargs["vad_filter"] is False


def test_transcribe_audio_batched_uses_single_clip_timestamps_call_for_non_overlapping_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)
    _ClipTimestampPipeline.instances.clear()

    class _FakeWhisperModel:
        def __init__(self, model_size: str, *, device: str, compute_type: str) -> None:
            del model_size, device, compute_type

    monkeypatch.setattr(asr, "WhisperModel", _FakeWhisperModel)
    monkeypatch.setattr(asr, "BatchedInferencePipeline", _ClipTimestampPipeline)
    sample_rate = asr.ASR_SAMPLE_RATE
    audio = np.zeros(sample_rate * 30, dtype=np.float32)
    bins = 3000
    vad = np.zeros(bins, dtype=np.float64)
    vad[:1000] = 1.0
    vad[1200:2500] = 1.0
    rms = np.where(vad >= 0.5, -20.0, -60.0).astype(np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        glossary=["OpenCode"],
        initial_prompt="prompt",
        vad_probs_fn=lambda _audio: vad,
    )
    assert result.chunk_count == 2
    assert len(_ClipTimestampPipeline.instances) == 1
    pipeline = _ClipTimestampPipeline.instances[0]
    assert len(pipeline.calls) == 1
    audio_size, kwargs = pipeline.calls[0]
    assert audio_size == audio.size
    assert kwargs["batch_size"] == asr.DEFAULT_CPU_BATCH_SIZE
    assert kwargs["word_timestamps"] is True
    assert kwargs["condition_on_previous_text"] is False
    assert kwargs["vad_filter"] is False
    assert kwargs["initial_prompt"] == "prompt"
    assert "OpenCode" in str(kwargs["hotwords"])
    assert kwargs["clip_timestamps"] == [
        {
            "start": 0.0,
            "end": 1020 * asr.BIN_SAMPLES_16K / sample_rate,
        },
        {
            "start": 1180 * asr.BIN_SAMPLES_16K / sample_rate,
            "end": 2520 * asr.BIN_SAMPLES_16K / sample_rate,
        },
    ]


def test_transcribe_audio_batched_iterates_per_chunk_when_chunks_overlap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)
    _ClipTimestampPipeline.instances.clear()

    class _FakeWhisperModel:
        def __init__(self, model_size: str, *, device: str, compute_type: str) -> None:
            del model_size, device, compute_type

    monkeypatch.setattr(asr, "WhisperModel", _FakeWhisperModel)
    monkeypatch.setattr(asr, "BatchedInferencePipeline", _ClipTimestampPipeline)
    sample_rate = asr.ASR_SAMPLE_RATE
    audio = np.zeros(sample_rate * 45, dtype=np.float32)
    bins = 45 * 100
    vad = np.ones(bins, dtype=np.float64)
    rms = np.full(bins, -20.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        vad_probs_fn=lambda _audio: vad,
    )
    assert result.chunk_count == 2
    pipeline = _ClipTimestampPipeline.instances[0]
    assert len(pipeline.calls) == 2
    for audio_size, kwargs in pipeline.calls:
        assert audio_size < audio.size
        assert kwargs["batch_size"] == asr.DEFAULT_CPU_BATCH_SIZE
        assert kwargs["vad_filter"] is False
        assert kwargs["clip_timestamps"] is None


def test_transcribe_real_model_uses_shared_cache_until_unloaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)
    monkeypatch.setattr(asr, "BatchedInferencePipeline", None)
    created: list[tuple[str, str, str]] = []

    class _CachedWhisperModel:
        def __init__(self, model_size: str, *, device: str, compute_type: str) -> None:
            created.append((model_size, device, compute_type))

        def transcribe(
            self,
            audio: np.ndarray,
            **kwargs: object,
        ) -> tuple[list[SimpleNamespace], SimpleNamespace]:
            del audio, kwargs
            return [], SimpleNamespace(language="pt", language_probability=1.0)

    monkeypatch.setattr(asr, "WhisperModel", _CachedWhisperModel)
    audio = np.zeros(asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)
    for _ in range(2):
        result = asr.transcribe_audio_batched(
            audio,
            rms,
            vad_probs_fn=lambda _audio: np.ones(200),
        )
        assert result.words == []
    assert len(created) == 1
    asr.unload_asr_models()
    asr.transcribe_audio_batched(
        audio,
        rms,
        vad_probs_fn=lambda _audio: np.ones(200),
    )
    assert len(created) == 2


def test_transcribe_audio_batched_filters_kwargs_to_installed_signature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)

    class _StrictPipeline:
        instances: list[_StrictPipeline] = []

        def __init__(self, model: object) -> None:
            self.model = model
            self.calls: list[dict[str, object]] = []
            _StrictPipeline.instances.append(self)

        def transcribe(
            self,
            audio: np.ndarray,
            *,
            language: str | None = None,
            word_timestamps: bool = False,
            batch_size: int = 8,
        ) -> tuple[list[SimpleNamespace], SimpleNamespace]:
            del audio
            self.calls.append(
                {
                    "language": language,
                    "word_timestamps": word_timestamps,
                    "batch_size": batch_size,
                }
            )
            info = SimpleNamespace(language="pt", language_probability=1.0)
            return [], info

    class _FakeWhisperModel:
        def __init__(self, model_size: str, *, device: str, compute_type: str) -> None:
            del model_size, device, compute_type

    monkeypatch.setattr(asr, "WhisperModel", _FakeWhisperModel)
    monkeypatch.setattr(asr, "BatchedInferencePipeline", _StrictPipeline)
    audio = np.zeros(asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        glossary=["OpenCode"],
        initial_prompt="prompt inicial",
        vad_probs_fn=lambda _audio: np.ones(200),
    )
    assert result.chunk_count == 1
    assert len(_StrictPipeline.instances) == 1
    assert _StrictPipeline.instances[0].calls == [
        {
            "language": "pt",
            "word_timestamps": True,
            "batch_size": asr.DEFAULT_CPU_BATCH_SIZE,
        }
    ]


def test_transcribe_audio_batched_uses_model_when_pipeline_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)
    monkeypatch.setattr(asr, "BatchedInferencePipeline", None)
    segments = [
        SimpleNamespace(
            start=0.0,
            end=1.0,
            text="ok",
            words=[SimpleNamespace(word="ok", start=0.2, end=0.4, probability=0.9)],
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
    ]
    fake_model = _FakeModel(segments)

    class _FakeWhisperModel:
        def __init__(self, model_size: str, *, device: str, compute_type: str) -> None:
            del model_size, device, compute_type
            self._model = fake_model

        def transcribe(self, audio: np.ndarray, **kwargs: object) -> tuple[
            list[SimpleNamespace], SimpleNamespace
        ]:
            return self._model.transcribe(audio, **kwargs)

    monkeypatch.setattr(asr, "WhisperModel", _FakeWhisperModel)
    audio = np.zeros(asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        vad_probs_fn=lambda _audio: np.ones(200),
    )
    assert result.chunk_count == 1
    assert [word.text for word in result.words] == ["ok"]
    assert len(fake_model.calls) == 1
    _size, kwargs = fake_model.calls[0]
    assert kwargs["word_timestamps"] is True
    assert "batch_size" not in kwargs


def test_transcribe_audio_batched_falls_back_cuda_to_cpu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: True)
    segments = [
        SimpleNamespace(
            start=0.0,
            end=1.0,
            text="ok",
            words=[SimpleNamespace(word="ok", start=0.2, end=0.4, probability=0.9)],
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
    ]
    fake_model = _FakeModel(segments)
    calls: list[tuple[str, str]] = []

    def factory(
        _model_size: str,
        *,
        device: str,
        compute_type: str,
    ) -> _FakeModel:
        calls.append((device, compute_type))
        if device == "cuda":
            raise RuntimeError("cuda boom")
        return fake_model

    audio = np.zeros(asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        vad_probs_fn=lambda _audio: np.ones(200),
        model_factory=factory,
    )
    assert calls == [("cuda", "float16"), ("cpu", "int8")]
    assert result.device_requested == "cuda"
    assert result.device_used == "cpu"
    assert result.compute_type == "int8"
    assert result.cuda_fallback_reason is not None
    assert "cuda boom" in result.cuda_fallback_reason
    assert [word.text for word in result.words] == ["ok"]


def test_transcribe_audio_batched_without_speech_returns_empty_without_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asr, "detect_cuda_available", lambda: False)

    def factory(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("model must not be built without speech")

    audio = np.zeros(asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -80.0, dtype=np.float64)
    result = asr.transcribe_audio_batched(
        audio,
        rms,
        vad_probs_fn=lambda _audio: np.zeros(200),
        model_factory=factory,
    )
    assert result.words == []
    assert result.chunk_count == 0
    assert result.vad_probs_10ms.shape == (200,)
    assert result.non_speech_spans == []


def test_alignment_helpers_normalize_numbers_pt_en_it() -> None:
    assert aligner.normalize_token_for_mms("Ação, 21!", "pt") == "acaovinteeum"
    assert aligner.normalize_token_for_mms("123", "pt") == "centoevinteetres"
    assert aligner.normalize_token_for_mms("100", "pt") == "cem"
    assert aligner.normalize_token_for_mms("999", "pt") == "novecentosenoventaenove"
    assert aligner.normalize_token_for_mms("21", "en") == "twentyone"
    assert aligner.normalize_token_for_mms("105", "en") == "onehundredfive"
    assert aligner.normalize_token_for_mms("21", "it") == "ventuno"
    assert aligner.normalize_token_for_mms("28", "it") == "ventotto"
    assert aligner.normalize_token_for_mms("123", "it") == "centoventitre"
    assert aligner.normalize_token_for_mms("perché 7", "it") == "perchesette"
    result = aligner.normalize_token_for_mms("Olá, d'água! 42", "pt")
    assert set(result) <= set("abcdefghijklmnopqrstuvwxyz'*")
    assert result == "olad'aguaquarentaedois"


def test_phonetics_normalize_word_for_mms_technical_terms() -> None:
    normalize = phonetics.normalize_word_for_mms
    assert normalize("2026") == "dois mil e vinte e seis"
    assert normalize("3060") == "tres mil e sessenta"
    assert normalize("v5.5") == "ve cinco ponto cinco"
    assert normalize("4.1") == "quatro ponto um"
    assert normalize("R$ 500") == "quinhentos reais"
    assert normalize("€ 60") == "sessenta euros"
    assert normalize("$ 20") == "vinte dolares"
    assert normalize("80%") == "oitenta por cento"
    expected_acronyms = {
        "MCP": "eme ce pe",
        "API": "a pe i",
        "LLM": "ele ele eme",
        "OBS": "o be esse",
        "SQL": "esse que ele",
        "CPU": "ce pe u",
        "GPU": "ge pe u",
        "CLI": "ce ele i",
        "SDK": "esse de ca",
        "FPS": "efe pe esse",
        "CSV": "ce esse ve",
        "PDF": "pe de efe",
        "HTML": "aga te eme ele",
        "CSS": "ce esse esse",
        "IA": "i a",
        "AI": "ei ai",
        "URL": "u erre ele",
        "VRAM": "ve ram",
        "JSON": "djeison",
        "CUDA": "cuda",
        "NLE": "ene ele e",
        "XML": "xis eme ele",
        "MP4": "eme pe quatro",
        "WAV": "dabliu a ve",
    }
    for acronym, expected in expected_acronyms.items():
        assert normalize(acronym) == expected
    assert normalize("GPT-4o") == "ge pe te quatro o"
    assert normalize("...") == ""
    assert normalize("Olá, d'água! 42") == "ola d'agua quarenta e dois"
    assert normalize("Ação, 21!") == "acao vinte e um"


def test_phonetics_normalize_word_for_mms_locale_rules() -> None:
    normalize = phonetics.normalize_word_for_mms
    assert normalize("1.500", "pt") == "mil e quinhentos"
    assert normalize("1.500", "it") == "millecinquecento"
    assert normalize("4,5", "pt") == "quatro virgula cinco"
    assert normalize("4,5", "it") == "quattro virgula cinque"
    assert normalize("4,5", "en") == "four point five"
    assert (
        normalize("R$ 1.500,50", "pt")
        == "mil e quinhentos virgula cinco zero reais"
    )
    assert normalize("R$ 500,50", "pt") == "quinhentos virgula cinco zero reais"
    assert normalize("80%", "en") == "eighty percent"
    assert normalize("80,5%", "pt") == "oitenta virgula cinco por cento"
    assert normalize("80,5%", "en") == "eighty point five percent"
    assert normalize("80%", "it") == "ottanta per cento"
    assert normalize("€ 60", "en") == "sixty euros"
    assert normalize("€ 60", "it") == "sessanta euro"
    assert normalize("$ 20", "en") == "twenty dollars"
    assert normalize("$ 20", "it") == "venti dollari"
    assert normalize("API", "en") == "api"
    assert normalize("API", "it") == "api"
    assert normalize("MCP", "en") == "mcp"
    assert normalize("API", "pt") == "a pe i"


class _RecordingModel:
    def __init__(self, logits: np.ndarray) -> None:
        self.logits = logits
        self.calls: list[np.ndarray] = []
        self.device = "cpu"

    def __call__(self, waveform: np.ndarray) -> np.ndarray:
        self.calls.append(np.asarray(waveform))
        return self.logits


class _TorchLikeRecordingModel(_RecordingModel):
    def __init__(self, logits: np.ndarray) -> None:
        super().__init__(logits)
        self.to_calls: list[str] = []

    def to(self, target: str) -> _TorchLikeRecordingModel:
        self.to_calls.append(str(target))
        return self

    def parameters(self) -> tuple[object, ...]:
        return ()


class _FakeBundle:
    def __init__(self, model: _RecordingModel, tokenizer: dict[str, int]) -> None:
        self._model = model
        self._tokenizer = tokenizer

    def get_model(self) -> _RecordingModel:
        return self._model

    def get_tokenizer(self) -> dict[str, int]:
        return self._tokenizer

    def get_aligner(self) -> None:
        return None


def _strong_logits(
    *,
    token_frames: tuple[int, int, int],
    frames: int = 20,
    vocab_size: int = 4,
) -> np.ndarray:
    logits = np.zeros((frames, vocab_size), dtype=np.float64)
    logits[:, 0] = 8.0
    for frame, token_id in zip(token_frames, (1, 2, 3), strict=True):
        logits[frame, :] = 0.0
        logits[frame, token_id] = 8.0
    return logits


def test_resolve_tokenizer_uses_dash_as_blank_never_wildcard() -> None:
    bundle = aligner._Bundle(
        model=object(),
        tokenizer={"-": 0, "a": 1, "b": 2, "c": 3, "*": 28},
    )
    vocab, tokenize_fn, blank_hint = aligner._resolve_tokenizer(bundle)
    assert tokenize_fn is None
    assert vocab is not None
    assert blank_hint == 0
    assert aligner._choose_blank_id(blank_hint, vocab, 29) == 0
    assert aligner._choose_blank_id(None, vocab, 29) == 0

    star_bundle = aligner._Bundle(
        model=object(),
        tokenizer={"*": 0, "a": 1, "b": 2, "c": 3},
    )
    star_vocab, _star_fn, star_blank = aligner._resolve_tokenizer(star_bundle)
    assert star_vocab is not None
    assert star_blank is None
    assert aligner._choose_blank_id(star_blank, star_vocab, 4) == 0


def test_forced_align_tokens_uses_torchaudio_functional(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    torch = pytest.importorskip("torch")
    torchaudio_functional = pytest.importorskip("torchaudio.functional")
    real_forced_align = torchaudio_functional.forced_align
    calls: list[dict[str, object]] = []

    def spy(
        log_probs: object,
        targets: object,
        **kwargs: object,
    ) -> object:
        calls.append(
            {
                "log_shape": tuple(log_probs.shape),  # type: ignore[attr-defined]
                "log_dtype": log_probs.dtype,  # type: ignore[attr-defined]
                "target_shape": tuple(targets.shape),  # type: ignore[attr-defined]
                "target_dtype": targets.dtype,  # type: ignore[attr-defined]
                "blank": kwargs.get("blank"),
            }
        )
        return real_forced_align(log_probs, targets, **kwargs)

    monkeypatch.setattr(torchaudio_functional, "forced_align", spy)
    log_probs = aligner._log_softmax(_strong_logits(token_frames=(8, 9, 10)))
    result = aligner._forced_align_tokens(log_probs, [1, 2, 3], 0)
    assert result is not None
    spans, scores = result
    assert spans == [(8, 9), (9, 10), (10, 11)]
    assert len(scores) == 3
    assert len(calls) == 1
    assert calls[0] == {
        "log_shape": (1, 20, 4),
        "log_dtype": torch.float32,
        "target_shape": (1, 3),
        "target_dtype": torch.int32,
        "blank": 0,
    }


@pytest.mark.parametrize("error_type", [TypeError, RuntimeError])
def test_forced_align_tokens_falls_back_to_numpy_on_torchaudio_errors(
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    torchaudio_functional = pytest.importorskip("torchaudio.functional")

    def fail(*_args: object, **_kwargs: object) -> object:
        raise error_type("mock failure")

    monkeypatch.setattr(torchaudio_functional, "forced_align", fail)
    log_probs = aligner._log_softmax(_strong_logits(token_frames=(8, 9, 10)))
    result = aligner._forced_align_tokens(log_probs, [1, 2, 3], 0)
    assert result is not None
    spans, scores = result
    assert spans == [(8, 9), (9, 10), (10, 11)]
    assert len(scores) == 3


def test_write_compat_aligned_words_groups_clip_ids_and_uses_acoustic_bounds(
    tmp_path: Path,
) -> None:
    words = [
        models.WordNode(
            word_id=0,
            clip_id=2,
            index_in_clip=0,
            text="ola",
            norm_text="ola",
            phonetic_start_sample=100,
            phonetic_end_sample=200,
            acoustic_start_sample=80,
            acoustic_end_sample=240,
        ),
        models.WordNode(
            word_id=3,
            clip_id=5,
            index_in_clip=1,
            text="mundo",
            norm_text="mundo",
            phonetic_start_sample=300,
            phonetic_end_sample=400,
            acoustic_start_sample=280,
            acoustic_end_sample=460,
        ),
    ]
    target = tmp_path / "aligned_words.json"
    returned = aligner.write_compat_aligned_words(target, words)
    assert returned == target
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload == {
        "version": aligner.ALIGNER_CACHE_VERSION,
        "entries": {
            "2": [
                {
                    "index": 0,
                    "text": "ola",
                    "start_sample": 80,
                    "end_sample": 240,
                }
            ],
            "5": [
                {
                    "index": 3,
                    "text": "mundo",
                    "start_sample": 280,
                    "end_sample": 460,
                }
            ],
        },
    }


def test_align_words_global_does_not_move_model_per_window() -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _TorchLikeRecordingModel(
        _strong_logits(token_frames=(2, 3, 4), frames=10)
    )
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 80, dtype=np.float32)
    words = [
        _raw_word(
            "abc",
            seconds * models.SAMPLE_RATE,
            (seconds + 1) * models.SAMPLE_RATE,
        )
        for seconds in range(0, 71, 10)
    ]
    nodes, error = aligner.align_words_global(
        words,
        audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert len(nodes) == len(words)
    assert len(model.calls) >= 2
    assert model.to_calls == []


def test_align_words_global_aligns_with_mms_and_is_monotonic() -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(_strong_logits(token_frames=(8, 9, 10)))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 2, dtype=np.float32)
    nodes, error = aligner.align_words_global(
        [_raw_word("abc", 24000, 38400)],
        audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert len(nodes) == 1
    node = nodes[0]
    assert node.text == "abc"
    assert node.norm_text == "abc"
    assert node.align_source == "mms"
    assert node.align_score >= aligner.MIN_ALIGN_CONFIDENCE
    assert node.phonetic_start_sample < node.phonetic_end_sample
    assert node.acoustic_start_sample == node.phonetic_start_sample
    assert node.acoustic_end_sample == node.phonetic_end_sample
    assert node.phonetic_start_sample == 27360
    assert node.phonetic_end_sample == 33120
    assert len(model.calls) == 1


def test_align_words_global_falls_back_on_low_confidence() -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(np.zeros((20, 8), dtype=np.float64))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 2, dtype=np.float32)
    nodes, error = aligner.align_words_global(
        [_raw_word("abc", 24000, 38400)],
        audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert len(nodes) == 1
    node = nodes[0]
    assert node.align_source == "whisper_fallback"
    assert node.align_score == 0.0
    assert node.phonetic_start_sample == 24000
    assert node.phonetic_end_sample == 38400


def test_align_words_global_tokenless_words_and_monotonic_overlap() -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(np.ones((10, 4), dtype=np.float64))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 3, dtype=np.float32)
    words = [
        _raw_word("...", 10000, 20000),
        _raw_word("###", 15000, 16000),
    ]
    nodes, error = aligner.align_words_global(
        words,
        audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert model.calls == []
    assert len(nodes) == 2
    assert all(node.align_source == "whisper_fallback" for node in nodes)
    assert all(node.phonetic_start_sample < node.phonetic_end_sample for node in nodes)
    assert nodes[0].phonetic_end_sample <= nodes[1].phonetic_start_sample


def test_align_words_global_writes_v6_and_compat_caches(tmp_path: Path) -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(_strong_logits(token_frames=(8, 9, 10)))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 2, dtype=np.float32)
    words = [_raw_word("abc", 24000, 38400)]
    nodes, error = aligner.align_words_global(
        words,
        audio,
        work_dir=tmp_path,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    cache_path = tmp_path / "mms_aligned_words.json"
    compat_path = tmp_path / "aligned_words.json"
    assert cache_path.is_file()
    assert compat_path.is_file()
    payload = json.loads(cache_path.read_text(encoding="utf-8"))
    assert payload["version"] == "6.0"
    assert payload["backend"] == "mms_fa"
    assert len(payload["words"]) == 1
    compat = json.loads(compat_path.read_text(encoding="utf-8"))
    assert compat["version"] == "6.0"
    entries = compat["entries"]
    assert isinstance(entries, dict) and entries
    compat_words = [item for items in entries.values() for item in items]
    assert len(compat_words) == 1
    assert compat_words[0]["text"] == "abc"
    assert compat_words[0]["start_sample"] == nodes[0].phonetic_start_sample
    assert compat_words[0]["end_sample"] == nodes[0].phonetic_end_sample
    assert len(model.calls) == 1

    cached_nodes, cached_error = aligner.align_words_global(
        words,
        audio,
        work_dir=tmp_path,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: (_ for _ in ()).throw(
            AssertionError("cache hit must not load bundle")
        ),
    )
    assert cached_error is None
    assert [node.model_dump() for node in cached_nodes] == [
        node.model_dump() for node in nodes
    ]
    assert len(model.calls) == 1


def test_align_words_global_subdivides_windows_over_60s() -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(_strong_logits(token_frames=(2, 3, 4), frames=10))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 80, dtype=np.float32)
    words = [
        _raw_word("abc", seconds * models.SAMPLE_RATE, (seconds + 1) * models.SAMPLE_RATE)
        for seconds in range(0, 71, 10)
    ]
    nodes, error = aligner.align_words_global(
        words,
        audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert len(nodes) == len(words)
    assert len(model.calls) >= 2
    for call in model.calls:
        assert call.size <= int(aligner.ALIGN_WINDOW_MAX_SEC * aligner.ALIGNER_SAMPLE_RATE)
    assert all(
        nodes[index].phonetic_end_sample
        <= nodes[index + 1].phonetic_start_sample
        for index in range(len(nodes) - 1)
    )


def test_align_words_global_drift_over_1_5s_falls_back_to_whisper() -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(_strong_logits(token_frames=(1, 2, 3), frames=20))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 8, dtype=np.float32)
    word = _raw_word("abc", 48000, 288000)
    nodes, error = aligner.align_words_global(
        [word],
        audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert aligner.MAX_ALIGN_DRIFT_SEC == 1.5
    node = nodes[0]
    assert node.align_source == "whisper_fallback"
    assert node.align_score == 0.0
    assert node.phonetic_start_sample == 48000
    assert node.phonetic_end_sample == 288000


def test_align_words_global_tokenless_middle_word_preserves_neighbors() -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    logits = np.zeros((30, 4), dtype=np.float64)
    logits[:, 0] = 8.0
    for frame, token_id in zip(
        (5, 6, 7, 12, 13, 14), (1, 2, 3, 1, 2, 3), strict=True
    ):
        logits[frame, :] = 0.0
        logits[frame, token_id] = 8.0
    model = _RecordingModel(logits)
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 2, dtype=np.float32)
    words = [
        _raw_word("abc", 24000, 48000),
        _raw_word("...", 48000, 60000),
        _raw_word("abc", 60000, 84000),
    ]
    nodes, error = aligner.align_words_global(
        words,
        audio,
        language="pt",
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert [node.align_source for node in nodes] == [
        "mms",
        "whisper_fallback",
        "mms",
    ]
    assert all(node.phonetic_start_sample < node.phonetic_end_sample for node in nodes)
    assert nodes[0].phonetic_end_sample <= nodes[1].phonetic_start_sample
    assert nodes[1].phonetic_end_sample <= nodes[2].phonetic_start_sample


def test_align_words_global_retries_cuda_oom_on_cpu_and_clears_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _TorchLikeRecordingModel(np.zeros((1, 4), dtype=np.float64))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 2, dtype=np.float32)
    calls: list[str] = []
    cleared: list[str] = []

    def fake_forward(model_arg: object, waveform: np.ndarray, device: str) -> np.ndarray:
        del model_arg, waveform
        calls.append(device)
        if device.startswith("cuda"):
            raise RuntimeError("CUDA out of memory")
        return _strong_logits(token_frames=(8, 9, 10))

    monkeypatch.setattr(aligner, "_forward_emissions", fake_forward)
    monkeypatch.setattr(aligner, "_empty_cuda_cache", lambda: cleared.append("clear"))
    nodes, error = aligner.align_words_global(
        [_raw_word("abc", 24000, 38400)],
        audio,
        language="pt",
        device="cuda",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert calls == ["cuda", "cpu"]
    assert cleared
    assert model.to_calls == ["cpu"]
    assert nodes[0].align_source == "mms"


def test_align_words_global_clears_cuda_cache_per_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(np.zeros((1, 4), dtype=np.float64))
    bundle = _FakeBundle(model, vocab)
    audio = np.zeros(aligner.ALIGNER_SAMPLE_RATE * 80, dtype=np.float32)
    words = [
        _raw_word("abc", seconds * models.SAMPLE_RATE, (seconds + 1) * models.SAMPLE_RATE)
        for seconds in range(0, 71, 10)
    ]
    forward_calls: list[int] = []
    cleared: list[int] = []

    def fake_forward(model_arg: object, waveform: np.ndarray, device: str) -> np.ndarray:
        del model_arg, device
        forward_calls.append(int(np.asarray(waveform).size))
        return _strong_logits(token_frames=(2, 3, 4), frames=10)

    monkeypatch.setattr(aligner, "_forward_emissions", fake_forward)
    monkeypatch.setattr(aligner, "_empty_cuda_cache", lambda: cleared.append(1))
    nodes, error = aligner.align_words_global(
        words,
        audio,
        language="pt",
        device="cuda",
        bundle_loader=lambda _device: bundle,
    )
    assert error is None
    assert len(nodes) == len(words)
    assert len(forward_calls) >= 2
    assert len(cleared) == len(forward_calls)


def test_align_words_global_empty_and_missing_aligner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert aligner.align_words_global([], np.zeros(16000, dtype=np.float32)) == ([], None)
    monkeypatch.setattr(
        aligner,
        "aligner_status",
        lambda: {"ok": False, "reason": "optional_extra_align_not_installed"},
    )
    nodes, error = aligner.align_words_global(
        [_raw_word("abc", 24000, 38400)],
        np.zeros(16000, dtype=np.float32),
    )
    assert nodes == []
    assert error == "optional_extra_align_not_installed"


def test_aligner_status_probe_and_unload() -> None:
    status = aligner.aligner_status()
    assert status["backend"] == "mms_fa"
    assert status["cache_version"] == "6.0"
    if not status["ok"]:
        assert status["reason"] == "optional_extra_align_not_installed"
    assert aligner.unload_aligner_models() is None

    vocab = {"-": 0, "a": 1, "b": 2, "c": 3}
    model = _RecordingModel(np.zeros((5, 4), dtype=np.float64))
    bundle = _FakeBundle(model, vocab)
    probe = aligner.probe_aligner(
        device="cpu",
        bundle_loader=lambda _device: bundle,
    )
    assert probe["attempted"] is True
    assert probe["ok"] is True
    assert probe["backend"] == "mms_fa"
    assert probe["device_used"] == "cpu"
    assert probe["error"] is None
    assert isinstance(probe["elapsed_ms"], float)
    assert len(model.calls) == 1
    assert len(model.calls[0]) == 8000

    missing = aligner.probe_aligner(device="cpu")
    assert missing["backend"] == "mms_fa"
    if not missing["attempted"]:
        assert missing["reason"] == "optional_extra_align_not_installed"


def test_asr_helpers_build_hotwords_and_glossary_candidates() -> None:
    assert asr.build_hotwords([], "") is None
    assert asr.build_hotwords(["OpenCode", "vf-core"], "decupagem") == (
        "decupagem, OpenCode, vf-core"
    )
    assert asr.build_initial_prompt("pt", ["OpenCode"], "decupagem").startswith(
        "Assunto e termos deste vídeo:"
    )
    clips = [
        models.AtomicClip(
            clip_id=1,
            start_sample=0,
            end_sample=1000,
            text="Eu uso OpenCode aqui. O MCP ajuda muito.",
        )
    ]
    candidates = asr.extract_post_transcript_glossary_candidates(clips)
    assert "OpenCode" in candidates
    assert "MCP" in candidates
````

## File: tests/test_e2e_mcp_cli.py
````python
from __future__ import annotations

import json
import subprocess
import wave
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import AudioEnvelope, EditedTranscript, JobState
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import validate_kdenlive_file

from vf_decup import asr, cli, mcp_server, models, setup_local, verify
from vf_decup.aligner import normalize_token_for_mms


@pytest.fixture(scope="session")
def synthetic_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("e2e_media")
    output = directory / "synthetic_video.mp4"
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x180:rate=30:duration=4",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=4",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-shortest",
        str(output),
    ]
    subprocess.run(command, check=True, capture_output=True)
    return output


def _fake_transcribe(
    audio: np.ndarray,
    rms: np.ndarray,
    *,
    language: str = "pt",
    model_size: str = "large-v3",
    glossary: object = (),
    topic: str = "",
    initial_prompt: str = "",
    vad_probs_fn: object = None,
    model_factory: object = None,
    vad_threshold: float = 0.5,
    non_speech_min_sec: float = 1.2,
    non_speech_min_db: float = -24.0,
) -> asr.AsrTranscriptionResult:
    del glossary, topic, initial_prompt, vad_probs_fn, model_factory
    del rms, vad_threshold, non_speech_min_sec, non_speech_min_db
    words = [
        asr.RawAsrWord("abertura", 12000, 26400, 0.9, 0.0, 1.0),
        asr.RawAsrWord("primeira.", 28800, 43200, 0.9, 0.0, 1.0),
        asr.RawAsrWord("frase", 62400, 76800, 0.9, 0.0, 1.0),
        asr.RawAsrWord("secreta", 79200, 93600, 0.9, 0.0, 1.0),
        asr.RawAsrWord("unica", 96000, 110400, 0.9, 0.0, 1.0),
        asr.RawAsrWord("final.", 139200, 153600, 0.9, 0.0, 1.0),
    ]
    bins = max(0, int(audio.size // 160))
    return asr.AsrTranscriptionResult(
        words=words,
        vad_probs_10ms=np.ones(bins, dtype=np.float64),
        non_speech_spans=[],
        language=language,
        language_probability=0.98,
        duration_sec=audio.size / asr.ASR_SAMPLE_RATE,
        model_size=model_size,
        device_used="cpu",
        device_requested="cpu",
        compute_type="int8",
        cuda_fallback_reason=None,
        chunk_count=1,
    )


def _fake_align(
    words: list[asr.RawAsrWord],
    audio: np.ndarray,
    *,
    work_dir: Path | None = None,
    language: str = "pt",
    device: str = "auto",
    bundle_loader: object = None,
) -> tuple[list[models.WordNode], str | None]:
    del audio, work_dir, device, bundle_loader
    nodes: list[models.WordNode] = []
    for index, word in enumerate(words):
        nodes.append(
            models.WordNode(
                word_id=index,
                clip_id=0,
                index_in_clip=index,
                text=word.text,
                norm_text=normalize_token_for_mms(word.text, language),
                phonetic_start_sample=word.start_sample,
                phonetic_end_sample=word.end_sample,
                acoustic_start_sample=word.start_sample,
                acoustic_end_sample=word.end_sample,
                asr_prob=word.probability,
                align_score=0.95,
                align_source="mms",
            )
        )
    return nodes, None


def _fake_verify(
    plan: models.CutPlan,
    graph: models.WordGraph,
    audio_16k: np.ndarray,
    work_dir: Path,
    **kwargs: object,
) -> models.VerifySummary:
    del graph, audio_16k, kwargs
    signature = verify.compute_plan_signature(plan)
    report_path = work_dir / "verify_report.json"
    script_path = work_dir / "verify_script.md"
    summary = models.VerifySummary(
        dead_silences_count=0,
        dead_silences=[],
        heard_repetitions_count=0,
        heard_repetitions=[],
        elapsed_sec=0.01,
        verify_script_path=str(script_path),
        verify_report_path=str(report_path),
        plan_signature=signature,
        incremental_chunks_reused=0,
        incremental_chunks_transcribed=0,
    )
    report_path.write_text(
        json.dumps(summary.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    script_path.write_text(
        "# Verify Script\n\n## Problemas Ouvidos no Áudio Editado\n\n"
        "- Nenhuma repetição ouvida.\n",
        encoding="utf-8",
    )
    return summary


@pytest.fixture(autouse=True)
def _disable_shared_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "_shared_cache_enabled", lambda: False)


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    calls: dict[str, list[str]] = {
        "transcribe": [],
        "align": [],
        "unload_asr": [],
        "unload_aligner": [],
    }

    def transcribe(*args: object, **kwargs: object) -> asr.AsrTranscriptionResult:
        calls["transcribe"].append("called")
        return _fake_transcribe(*args, **kwargs)

    def align(*args: object, **kwargs: object) -> tuple[list[models.WordNode], str | None]:
        calls["align"].append("called")
        return _fake_align(*args, **kwargs)

    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", transcribe)
    monkeypatch.setattr(mcp_server, "align_words_global", align)
    monkeypatch.setattr(
        mcp_server,
        "unload_asr_models",
        lambda: calls["unload_asr"].append("called"),
    )
    monkeypatch.setattr(
        mcp_server,
        "unload_aligner_models",
        lambda: calls["unload_aligner"].append("called"),
    )
    monkeypatch.setattr(verify, "run_read_only_verify", _fake_verify)
    monkeypatch.setattr(
        mcp_server.aligner,
        "aligner_status",
        lambda: {
            "ok": True,
            "torch": True,
            "torchaudio": True,
            "mms_fa": True,
            "cuda": False,
            "backend": "mms_fa",
            "cache_version": "6.0",
        },
    )
    monkeypatch.setattr(
        mcp_server.aligner,
        "probe_aligner",
        lambda **_kwargs: {
            "attempted": True,
            "ok": True,
            "device_used": "cpu",
            "backend": "mms_fa",
            "elapsed_ms": 1.0,
            "error": None,
        },
    )
    monkeypatch.setattr(
        mcp_server,
        "compute_vad_probs_10ms",
        lambda audio: np.ones(max(1, int(np.asarray(audio).size // 160))),
    )
    return calls


def test_e2e_mcp_flow_and_cli(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    health = mcp_server._health_impl(str(tmp_path / "health_work"))
    assert health["ok"] is True
    assert health["vad_ok"] is True
    assert health["aligner"]["probe"]["ok"] is True
    assert health["package_version"] == "0.5.0"

    work = tmp_path / "work"
    analyzed = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        language="pt",
        model_size="large-v3",
        glossary=["OpenCode"],
        topic="decupagem",
    )
    assert analyzed["ok"] is True
    assert analyzed["clip_count"] >= 1
    assert fake_models["transcribe"] == ["called"]
    assert fake_models["align"] == ["called"]
    assert fake_models["unload_asr"] == ["called"]
    assert fake_models["unload_aligner"] == ["called"]
    for name in (
        "word_graph.json",
        "transcript.json",
        "clips.json",
        "analysis.json",
        "manifest.json",
        "hf_rms_10ms.npy",
    ):
        assert (work / name).is_file()
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    assert graph.version == "0.5"
    assert graph.words
    assert graph.clips

    cached = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        language="pt",
        model_size="large-v3",
        glossary=["OpenCode"],
        topic="decupagem",
    )
    assert cached["ok"] is True
    assert cached["cached"] is True
    assert fake_models["transcribe"] == ["called"]

    transcript_page = mcp_server._transcript_impl(
        str(work),
        0,
        40,
        include_words=True,
    )
    assert transcript_page["ok"] is True
    assert transcript_page["read_progress"]["complete"] is True
    assert transcript_page["clips"]
    word_ids_by_text: dict[str, int] = {}
    for clip in transcript_page["clips"]:
        for word in clip.get("words", []):
            assert isinstance(word.get("word_id"), int)
            word_ids_by_text[str(word["word"])] = int(word["word_id"])

    located = mcp_server._locate_phrase_impl(str(work), "frase")
    assert located["ok"] is True
    assert located["count"] >= 1
    located_match = located["matches"][0]
    assert isinstance(located_match.get("word_id"), int)
    assert located_match["word_id"] == word_ids_by_text["frase"]
    assert located_match["word_ids"] == [word_ids_by_text["frase"]]
    assert any(
        word.get("word_id") == located_match["word_id"]
        for word in located_match.get("words", [])
    )

    planned = mcp_server.cut_plan.fn(
        str(work),
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    assert planned["verify_passed"] is True
    assert planned["repetition_gate_passed"] is True
    assert planned["stats"]["segment_count"] >= 1
    plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert plan.version == "0.5"
    assert plan.spacing.word_gap_ms == 40
    assert plan.spacing.sentence_gap_ms == 110
    assert plan.spacing.min_cut_silence_ms == 160
    assert plan.verify_summary is not None

    output = tmp_path / "output"
    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        require_verify=True,
    )
    assert exported["ok"] is True
    assert exported["outputs"]
    job_state = JobState.model_validate_json(
        Path(exported["job_state_path"]).read_text(encoding="utf-8")
    )
    assert job_state.layout_version == 2
    assert "cut" in job_state.completed_stages
    base_timeline = BaseTimeline.model_validate_json(
        Path(exported["base_timeline_path"]).read_text(encoding="utf-8")
    )
    assert base_timeline.tracks
    edited = EditedTranscript.model_validate_json(
        Path(exported["edited_transcript_path"]).read_text(encoding="utf-8")
    )
    assert edited.sentences
    assert Path(exported["source_transcript_path"]).is_file()
    EditedTranscript.model_validate_json(
        Path(exported["source_transcript_path"]).read_text(encoding="utf-8")
    )
    assert Path(exported["audio_envelope_path"]).is_file()
    assert Path(exported["edited_script_path"]).is_file()
    final_kdenlive = Path(exported["kdenlive_final_path"])
    assert final_kdenlive.is_file()
    assert final_kdenlive.name.endswith("_final.kdenlive")
    assert Path(exported["kdenlive_stage_path"]).is_file()
    assert validate_kdenlive_file(final_kdenlive)["video_clips"] >= 1

    reuse = mcp_server._reuse_or_status_impl(str(synthetic_video))
    assert "cache_dir" in reuse
    assert (
        reuse.get("ok") is True
        or reuse.get("reason") == "shared_cache_disabled"
    )

    cli_work = tmp_path / "cli_work"
    assert cli.main(["analyze", str(synthetic_video), str(cli_work)]) == 0
    capsys.readouterr()
    assert (
        cli.main(["transcript", str(cli_work), "--limit", "40", "--compact"])
        == 0
    )
    cli_transcript = json.loads(capsys.readouterr().out)
    assert cli_transcript["compact"] is True
    assert cli_transcript["read_progress"]["complete"] is True
    assert cli_transcript["clips"]
    assert (
        cli.main(
            [
                "plan",
                str(cli_work),
                "--dry-run",
                "--discard-word-id",
                "0",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    cli_discard_payload = json.loads(capsys.readouterr().out)
    assert cli_discard_payload["ok"] is True
    assert cli_discard_payload["dropped_word_ids"] == [0]
    assert (
        cli.main(
            [
                "plan",
                str(cli_work),
                "--word-gap-ms",
                "40",
                "--sentence-gap-ms",
                "110",
                "--min-cut-silence-ms",
                "160",
                "--edge-guard-ms",
                "15",
                "--verify-audio",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    plan_payload = json.loads(capsys.readouterr().out)
    assert plan_payload["ok"] is True
    cli_output = tmp_path / "cli_output"
    assert (
        cli.main(
            [
                "export",
                str(cli_work),
                "--output-dir",
                str(cli_output),
            ]
        )
        == 0
    )
    export_payload = json.loads(capsys.readouterr().out)
    assert export_payload["ok"] is True
    assert Path(export_payload["kdenlive_final_path"]).is_file()
    assert cli.main(["health", "--no-probe-aligner"]) == 0
    capsys.readouterr()


def test_cut_analyze_aligner_error_does_not_write_manifest(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", _fake_transcribe)
    monkeypatch.setattr(
        mcp_server,
        "align_words_global",
        lambda *_args, **_kwargs: ([], "optional_extra_align_not_installed"),
    )
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "aligner_fail"
    payload = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert payload["ok"] is False
    assert payload["error_code"] == "aligner_unavailable"
    assert payload["fix_hint"]
    assert not (work / "manifest.json").exists()
    assert not (work / "word_graph.json").exists()


def test_cut_analyze_sample_only_does_not_write_transcript_or_graph(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mcp_server,
        "sample_audio_for_glossary",
        lambda *_args, **_kwargs: {
            "ok": True,
            "sample_only": True,
            "clip_count": 1,
            "sample_sec": 1.0,
            "sample_text": "Eu uso FastAPI aqui.",
            "cuda_fallback_reason": None,
            "next_step": "sample",
        },
    )
    work = tmp_path / "sample_only"
    payload = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        sample_only=True,
        glossary=["OpenCode"],
    )
    assert payload["ok"] is True
    assert payload["sample_only"] is True
    assert "FastAPI" in payload["sample_text"]
    assert "FastAPI" in payload["post_glossary_candidates"]
    assert not (work / "transcript.json").exists()
    assert not (work / "word_graph.json").exists()
    assert not (work / "manifest.json").exists()


def test_export_fail_closed_gates(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    work = tmp_path / "gates_work"
    analyzed = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert analyzed["ok"] is True

    incomplete = mcp_server.cut_plan.fn(str(work), require_full_read=True)
    assert incomplete["ok"] is False
    assert incomplete["error_code"] == "incomplete_transcript_read"

    mcp_server._transcript_impl(str(work), 0, 40)
    no_verify = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=False,
        inspect_long_gaps=False,
        max_pause_ms=75,
        min_silence_ms=200,
    )
    assert no_verify["ok"] is True
    assert no_verify["verify_summary"] is None
    plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert plan.spacing.word_gap_ms == 75
    assert plan.spacing.min_cut_silence_ms == 200
    verify_blocked = mcp_server._export_impl(
        str(work),
        str(tmp_path / "blocked_output"),
        ["kdenlive"],
        require_verify=True,
    )
    assert verify_blocked["ok"] is False
    assert verify_blocked["error_code"] == "verify_not_run"

    discarded = mcp_server.cut_plan.fn(
        str(work),
        discard_clip_ids=[1],
        verify_audio=False,
        inspect_long_gaps=False,
    )
    assert discarded["ok"] is True
    assert discarded["destructive_drop_warnings"]
    destructive = mcp_server._export_impl(
        str(work),
        str(tmp_path / "blocked_destructive"),
        ["kdenlive"],
        require_verify=False,
    )
    assert destructive["ok"] is False
    assert destructive["error_code"] == "destructive_drop_unconfirmed"


def test_setup_local_installs_mcp_and_testar_vfdecup_command(
    tmp_path: Path,
) -> None:
    target = tmp_path / "Projeto"
    summary = setup_local.run(target, create=True, self_check=False)
    assert summary["ok"] is True
    assert (target / "opencode.json").is_file()
    config = json.loads((target / "opencode.json").read_text(encoding="utf-8"))
    assert "vf_decup" in config["mcp"]
    command = target / ".opencode" / "commands" / "testarVFDecup.md"
    compat_command = target / ".opencode" / "command" / "testarVFDecup.md"
    assert command.is_file()
    assert compat_command.is_file()
    body = command.read_text(encoding="utf-8")
    assert "description:" in body
    for tool_name in (
        "cut_health",
        "cut_analyze",
        "cut_transcript",
        "cut_locate_phrase",
        "cut_plan",
        "cut_export",
        "cut_reuse_or_status",
    ):
        assert tool_name in body
    assert summary["test_command"] == str(command.resolve())
    repo_root = Path(__file__).resolve().parents[1]
    unified_bat = (repo_root / "vf_decup.bat").read_text(encoding="utf-8")
    for token in (
        "--extra align",
        "vf_decup.setup_local",
        "/testarVFDecup",
        "pytest -q",
        ":install",
        ":prepare",
        ":test",
    ):
        assert token in unified_bat
    assert "vf_decup.bat" in (
        repo_root / "instalar_vf_decup.bat"
    ).read_text(encoding="utf-8")
    assert "vf_decup.bat" in (
        repo_root / "preparar_pasta_vf_decup.bat"
    ).read_text(encoding="utf-8")


def test_repetition_gate_blocks_export(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repeated = _fake_transcribe(np.zeros(16000, dtype=np.float32), np.zeros(100))

    def repeated_transcribe(*_args: object, **_kwargs: object) -> asr.AsrTranscriptionResult:
        result = repeated
        result.words = [
            asr.RawAsrWord("repete", 48000, 60000, 0.9, 0.0, 1.0),
            asr.RawAsrWord("repete", 62400, 74400, 0.9, 0.0, 1.0),
        ]
        return result

    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", repeated_transcribe)
    monkeypatch.setattr(mcp_server, "align_words_global", _fake_align)
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "repeat_work"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    mcp_server._transcript_impl(str(work), 0, 40)
    planned = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=False,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    assert planned["repetition_gate_passed"] is False
    blocked = mcp_server._export_impl(
        str(work),
        str(tmp_path / "repeat_output"),
        ["kdenlive"],
        require_verify=False,
    )
    assert blocked["ok"] is False
    assert blocked["error_code"] == "repetition_gate_blocked"

def test_cut_transcript_compact_returns_all_clips_and_marks_full_read(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "compact_work"
    analyzed = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert analyzed["ok"] is True
    compact = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert compact["ok"] is True
    assert compact["compact"] is True
    assert compact["next_offset"] is None
    assert compact["read_progress"]["complete"] is True
    assert compact["read_progress"]["read"] == compact["read_progress"]["total"]
    assert compact["clips"]
    assert len(compact["clips"]) == compact["total"]
    for item in compact["clips"]:
        assert set(item) <= {
            "id",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
            "numbered_words",
            "word_ids_text",
        }
        assert {
            "id",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
        } <= set(item)
        assert "words" not in item
        assert "start_sec" not in item
        if not item["flags"]:
            assert "numbered_words" not in item
            assert "word_ids_text" not in item
    planned = mcp_server.cut_plan.fn(
        str(work),
        require_full_read=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True

    transcript_path = work / "transcript.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    transcript["clips"][0]["flags"] = ["RETAKE_CANDIDATE"]
    transcript_path.write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    flagged = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert flagged["ok"] is True
    assert flagged["clips"][0]["flags"] == ["RETAKE_CANDIDATE"]
    assert flagged["clips"][0].get("numbered_words")
    word_ids_text = str(flagged["clips"][0].get("word_ids_text") or "")
    assert word_ids_text
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    valid_ids = {word.word_id for word in graph.words}
    parsed_ids = {
        int(token.split(":", 1)[0])
        for token in word_ids_text.split()
        if token.split(":", 1)[0].isdigit()
    }
    assert parsed_ids
    assert parsed_ids <= valid_ids
    assert flagged["clips"][0]["w0"] == min(parsed_ids)
    assert flagged["clips"][0]["w1"] == max(parsed_ids)


def test_cut_plan_merge_mode_requires_add_params(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "merge_error"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    discard_error = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        discard_clip_ids=[0],
    )
    assert discard_error["ok"] is False
    assert discard_error["error_code"] == "merge_mode_requires_add_params"
    assert discard_error["fix_hint"]
    trim_error = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        trim_clips=[
            {
                "clip_id": 0,
                "trim_start_at_word_index": 0,
                "expected_start_word": "abertura",
            }
        ],
    )
    assert trim_error["ok"] is False
    assert trim_error["error_code"] == "merge_mode_requires_add_params"
    word_error = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        discard_word_ids=[0],
    )
    assert word_error["ok"] is False
    assert word_error["error_code"] == "merge_mode_requires_add_params"


def test_cut_analyze_emits_vfr_warning_fresh_cached_and_sample_only(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fake_models
    real_ensure = mcp_server.ensure_analysis_assets

    def vfr_ensure(
        video_path: str | Path,
        work_dir: str | Path,
        *,
        force: bool = False,
    ) -> object:
        assets = real_ensure(video_path, work_dir, force=force)
        vfr_media = assets.media.model_copy(
            update={
                "is_vfr": True,
                "r_frame_rate": "30/1",
                "avg_frame_rate": "24/1",
            }
        )
        (Path(work_dir) / "media.json").write_text(
            vfr_media.model_dump_json(),
            encoding="utf-8",
        )
        return replace(assets, media=vfr_media)

    monkeypatch.setattr(mcp_server, "ensure_analysis_assets", vfr_ensure)
    work = tmp_path / "vfr_work"
    fresh = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert fresh["ok"] is True
    assert "VFR" in str(fresh["vfr_warning"])
    cached = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert cached["ok"] is True
    assert cached["cached"] is True
    assert "VFR" in str(cached["vfr_warning"])

    sample_work = tmp_path / "vfr_sample"
    sample = mcp_server._analyze_impl(
        str(synthetic_video),
        str(sample_work),
        sample_only=True,
    )
    assert sample["ok"] is True
    assert "VFR" in str(sample["vfr_warning"])


def test_audio_only_analysis_and_export_hide_v1(
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    audio_path = tmp_path / "speech_only.wav"
    sample_rate = 16000
    duration = 4
    samples = np.zeros(sample_rate * duration, dtype="<i2")
    with wave.open(str(audio_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(samples.tobytes())
    work = tmp_path / "audio_work"
    analyzed = mcp_server._analyze_impl(str(audio_path), str(work))
    assert analyzed["ok"] is True
    manifest = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["audio_only"] is True
    compact = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert compact["ok"] is True
    planned = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    output = tmp_path / "audio_output"
    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        require_verify=True,
    )
    assert exported["ok"] is True
    job = JobState.model_validate_json(
        Path(exported["job_state_path"]).read_text(encoding="utf-8")
    )
    assert job.hide_v1 is True
    assert Path(exported["kdenlive_final_path"]).is_file()
    validate_kdenlive_file(Path(exported["kdenlive_final_path"]))

def test_cut_plan_discard_word_ids_and_merge_add_remove_e2e(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "discard_word_work"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    compact = mcp_server.cut_transcript.fn(str(work), compact=True)
    assert compact["ok"] is True
    located = mcp_server.cut_locate_phrase.fn(str(work), "secreta")
    assert located["ok"] is True
    word_id = located["matches"][0]["word_id"]
    assert isinstance(word_id, int)

    planned = mcp_server.cut_plan.fn(
        str(work),
        discard_word_ids=[word_id],
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    assert word_id in planned["dropped_word_ids"]
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    edited_words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert "secreta" not in edited_words

    second_id = mcp_server.cut_locate_phrase.fn(
        str(work), "unica"
    )["matches"][0]["word_id"]
    assert isinstance(second_id, int) and second_id != word_id
    merged = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        add_discard_word_ids=[second_id],
        inspect_long_gaps=False,
    )
    assert merged["ok"] is True
    assert second_id in merged["dropped_word_ids"]
    assert word_id in merged["dropped_word_ids"]
    removed = mcp_server.cut_plan.fn(
        str(work),
        update_mode="merge",
        remove_discard_word_ids=[second_id],
        inspect_long_gaps=False,
    )
    assert removed["ok"] is True
    assert second_id not in removed["dropped_word_ids"]
    assert word_id in removed["dropped_word_ids"]


def test_e2e_preserves_non_speech_audio_and_allows_discard(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fake_models
    base = _fake_transcribe(
        np.zeros(16000, dtype=np.float32),
        np.zeros(100, dtype=np.float64),
    )

    def transcribe_with_non_speech(*_args: object, **_kwargs: object) -> asr.AsrTranscriptionResult:
        return asr.AsrTranscriptionResult(
            words=list(base.words),
            vad_probs_10ms=base.vad_probs_10ms,
            non_speech_spans=[(48000, 60000, -18.0)],
            language=base.language,
            language_probability=base.language_probability,
            duration_sec=base.duration_sec,
            model_size=base.model_size,
            device_used=base.device_used,
            device_requested=base.device_requested,
            compute_type=base.compute_type,
            cuda_fallback_reason=None,
            chunk_count=base.chunk_count,
        )

    monkeypatch.setattr(
        mcp_server,
        "transcribe_audio_batched",
        transcribe_with_non_speech,
    )
    work = tmp_path / "non_speech_work"
    analyzed = mcp_server._analyze_impl(str(synthetic_video), str(work))
    assert analyzed["ok"] is True
    assert analyzed["non_speech_clip_count"] >= 1
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    non_speech_clips = [
        clip for clip in graph.clips if clip.kind == "non_speech_audio"
    ]
    assert non_speech_clips
    non_speech_id = non_speech_clips[0].clip_id
    assert mcp_server.cut_transcript.fn(str(work), compact=True)["ok"] is True
    preserved = mcp_server.cut_plan.fn(
        str(work),
        inspect_long_gaps=False,
    )
    assert preserved["ok"] is True
    non_speech_mid = 54000
    assert any(
        models.frame_to_sample(segment.source_in_frame, 30, 1)
        <= non_speech_mid
        <= models.frame_to_sample(segment.source_out_frame, 30, 1)
        for segment in models.CutPlan.model_validate_json(
            (work / "cut_plan.json").read_text(encoding="utf-8")
        ).segments
    )
    discard = mcp_server.cut_plan.fn(
        str(work),
        discard_clip_ids=[non_speech_id],
        inspect_long_gaps=False,
    )
    assert discard["ok"] is True
    assert non_speech_id in discard["dropped_clip_ids"]
    discarded_plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert not any(
        models.frame_to_sample(segment.source_in_frame, 30, 1)
        <= non_speech_mid
        <= models.frame_to_sample(segment.source_out_frame, 30, 1)
        for segment in discarded_plan.segments
    )


def test_cut_analyze_validates_asr_backend_fail_closed(
    synthetic_video: Path,
    tmp_path: Path,
) -> None:
    work = tmp_path / "invalid_backend"
    payload = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        asr_backend="crisper_whisper",  # type: ignore[arg-type]
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "validation_error"
    assert payload["fix_hint"]
    assert not work.exists()


def test_cut_analyze_propagates_vad_and_writes_post_graph_aligned_words(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def transcribe(
        audio: np.ndarray,
        rms: np.ndarray,
        **kwargs: object,
    ) -> asr.AsrTranscriptionResult:
        captured.update(kwargs)
        return _fake_transcribe(audio, rms, **kwargs)

    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", transcribe)
    monkeypatch.setattr(mcp_server, "align_words_global", _fake_align)
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "vad_aligned_work"
    analyzed = mcp_server._analyze_impl(
        str(synthetic_video),
        str(work),
        vad_threshold=0.42,
        non_speech_min_sec=0.75,
        non_speech_min_db=-30.0,
    )
    assert analyzed["ok"] is True
    assert captured["vad_threshold"] == 0.42
    assert captured["non_speech_min_sec"] == 0.75
    assert captured["non_speech_min_db"] == -30.0
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    aligned_payload = json.loads(
        (work / "aligned_words.json").read_text(encoding="utf-8")
    )
    assert aligned_payload["version"] == mcp_server.aligner.ALIGNER_CACHE_VERSION
    entries = aligned_payload["entries"]
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    assert set(entries) == {str(clip_id) for clip_id in speech_clip_ids}
    assert any(key != "0" for key in entries)
    for clip_id_text, items in entries.items():
        clip_id = int(clip_id_text)
        clip_words = [
            word for word in graph.words if word.clip_id == clip_id
        ]
        assert [item["index"] for item in items] == [
            word.word_id for word in clip_words
        ]
        for item, word in zip(items, clip_words, strict=True):
            assert item["text"] == word.text
            assert item["start_sample"] == word.acoustic_start_sample
            assert item["end_sample"] == word.acoustic_end_sample


def test_bridge_writes_audio_envelope_without_word_graph(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "envelope_without_graph"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    assert mcp_server.cut_transcript.fn(str(work), compact=True)["ok"] is True
    planned = mcp_server.cut_plan.fn(
        str(work),
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert planned["ok"] is True
    (work / "word_graph.json").unlink()
    output = tmp_path / "envelope_output"
    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        require_verify=True,
    )
    assert exported["ok"] is True
    envelope_path = Path(str(exported["audio_envelope_path"]))
    assert envelope_path.is_file()
    AudioEnvelope.model_validate_json(envelope_path.read_text(encoding="utf-8"))
    job = JobState.model_validate_json(
        Path(exported["job_state_path"]).read_text(encoding="utf-8")
    )
    assert Path(job.audio_envelope_path).is_file()


def test_decup_review_and_apply_protocol_v2(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "protocol_v2_work"
    assert mcp_server._analyze_impl(str(synthetic_video), str(work))["ok"] is True
    reviewed = mcp_server.decup_review.fn(str(work))
    assert reviewed["ok"] is True
    assert reviewed["protocol_version"] == "2.0"
    assert reviewed["work_dir"] == str(work.resolve())
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    assert reviewed["total_clips"] == len(graph.clips)
    assert reviewed["total_words"] == len(graph.words)
    assert reviewed["duration_sec"] > 0
    assert reviewed["read_progress"]["complete"] is True
    read_state = json.loads(
        (work / "read_state.json").read_text(encoding="utf-8")
    )
    assert set(read_state["read_clip_ids"]) == {
        clip.clip_id for clip in graph.clips
    }
    for clip in reviewed["clips"]:
        assert {
            "id",
            "kind",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
        } <= set(clip)
        if clip["kind"] == "speech":
            assert isinstance(clip["w0"], int)
            assert isinstance(clip["w1"], int)
        assert "words" not in clip

    with_words = mcp_server.decup_review.fn(
        str(work),
        include_clean_words=True,
    )
    assert with_words["ok"] is True
    for clip in with_words["clips"]:
        if clip["kind"] != "speech":
            continue
        assert clip["words"]
        assert all(
            isinstance(word.get("word_id"), int)
            and word.get("word")
            for word in clip["words"]
        )

    transcript_path = work / "transcript.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    clip0_id = int(transcript["clips"][0]["clip_id"])
    transcript["clips"][0]["flags"] = ["RETAKE_CANDIDATE"]
    transcript_path.write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    flagged = mcp_server.decup_review.fn(str(work))
    assert flagged["ok"] is True
    assert flagged["clips"][0]["flags"] == ["RETAKE_CANDIDATE"]
    assert "words" in flagged["clips"][0]
    assert any(
        candidate["kind"] == "retake_candidate"
        and candidate["clip_ids"] == [clip0_id]
        and candidate["word_ids"]
        for candidate in flagged["editorial_candidates"]
    )
    assert flagged["editorial_counts"].get("RETAKE_CANDIDATE") == 1

    first_id = int(
        mcp_server.cut_locate_phrase.fn(str(work), "secreta")["matches"][0][
            "word_id"
        ]
    )
    second_id = int(
        mcp_server.cut_locate_phrase.fn(str(work), "unica")["matches"][0][
            "word_id"
        ]
    )
    applied = mcp_server.decup_apply.fn(
        str(work),
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        drop_word_ids=[first_id, second_id],
        mode="merge",
        auto_clean=False,
        verify=False,
    )
    assert applied["ok"] is True
    assert applied["protocol_version"] == "2.0"
    assert applied["spacing_applied"] == models.resolve_spacing(
        "tight",
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
    ).model_dump()
    assert {first_id, second_id} <= set(applied["dropped_word_ids"])

    kept = mcp_server.decup_apply.fn(
        str(work),
        keep_word_ids=[first_id],
        mode="merge",
        auto_clean=False,
        verify=False,
    )
    assert kept["ok"] is True
    assert first_id not in kept["dropped_word_ids"]
    assert second_id in kept["dropped_word_ids"]

    override = mcp_server.decup_apply.fn(
        str(work),
        crossfade_ms=12,
        mode="merge",
        auto_clean=False,
        verify=False,
    )
    assert override["ok"] is True
    assert override["spacing_applied"]["crossfade_ms"] == 12
    stored_plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert stored_plan.spacing.crossfade_ms == 12


def test_decup_run_one_shot_exports_complete_protocol_v2_bundle(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
) -> None:
    del fake_models
    work = tmp_path / "run_work"
    output = tmp_path / "run_output"
    result = mcp_server.decup_run.fn(
        str(synthetic_video),
        str(work),
        str(output),
        glossary=["OpenCode"],
        topic="decupagem",
    )
    assert result["ok"] is True
    assert result["protocol_version"] == "2.0"
    assert result["status"] == "ok"
    assert result["stage_stopped"] is None
    assert result["analyze"]["ok"] is True
    assert result["plan"]["ok"] is True
    assert result["plan"]["protocol_version"] == "2.0"
    assert result["plan"]["spacing_applied"]
    export = result["export"]
    assert isinstance(export, dict)
    assert export["ok"] is True
    final_kdenlive = Path(str(export["kdenlive_final_path"]))
    assert final_kdenlive.is_file()
    assert final_kdenlive.name.endswith("_final.kdenlive")
    assert validate_kdenlive_file(final_kdenlive)["video_clips"] >= 1
    assert Path(str(export["kdenlive_stage_path"])).is_file()
    state_dir = output / "_dados" / "state"
    job = JobState.model_validate_json(
        Path(str(export["job_state_path"])).read_text(encoding="utf-8")
    )
    assert job.layout_version == 2
    assert "cut" in job.completed_stages
    BaseTimeline.model_validate_json(
        Path(str(export["base_timeline_path"])).read_text(encoding="utf-8")
    )
    EditedTranscript.model_validate_json(
        Path(str(export["edited_transcript_path"])).read_text(encoding="utf-8")
    )
    EditedTranscript.model_validate_json(
        Path(str(export["source_transcript_path"])).read_text(encoding="utf-8")
    )
    AudioEnvelope.model_validate_json(
        Path(str(export["audio_envelope_path"])).read_text(encoding="utf-8")
    )
    assert Path(str(export["edited_script_path"])).is_file()
    for suffix in (
        "_job_state.json",
        "_base_timeline.json",
        "_edited_transcript.json",
        "_source_transcript.json",
        "_audio_envelope.json",
    ):
        assert len(list(state_dir.glob(f"*{suffix}"))) == 1
    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8")
    )
    aligned_payload = json.loads(
        (work / "aligned_words.json").read_text(encoding="utf-8")
    )
    assert set(aligned_payload["entries"]) == {
        str(clip.clip_id)
        for clip in graph.clips
        if clip.kind == "speech"
    }


def test_decup_run_stops_needs_review_when_repetition_pending(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def repeated_transcribe(
        *args: object,
        **kwargs: object,
    ) -> asr.AsrTranscriptionResult:
        result = _fake_transcribe(*args, **kwargs)
        result.words = [
            asr.RawAsrWord("repete", 48000, 60000, 0.9, 0.0, 1.0),
            asr.RawAsrWord("repete", 62400, 74400, 0.9, 0.0, 1.0),
        ]
        return result

    monkeypatch.setattr(
        mcp_server,
        "transcribe_audio_batched",
        repeated_transcribe,
    )
    monkeypatch.setattr(mcp_server, "align_words_global", _fake_align)
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    work = tmp_path / "run_review_work"
    output = tmp_path / "run_review_output"
    result = mcp_server.decup_run.fn(
        str(synthetic_video),
        str(work),
        str(output),
        auto_clean=False,
        verify=False,
    )
    assert result["ok"] is True
    assert result["protocol_version"] == "2.0"
    assert result["status"] == "needs_review"
    assert result["stage_stopped"] == "plan"
    assert result["export"] is None
    assert result["plan"]["repetition_gate_passed"] is False
    assert result["plan"]["export_blocked"] is True
    assert result["review"]["protocol_version"] == "2.0"
    assert result["next_step"]
    assert not output.exists() or not any(output.iterdir())


def test_decup_run_aborts_analyze_on_aligner_unavailable(
    synthetic_video: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mcp_server, "transcribe_audio_batched", _fake_transcribe)
    monkeypatch.setattr(
        mcp_server,
        "align_words_global",
        lambda *_args, **_kwargs: ([], "optional_extra_align_not_installed"),
    )
    monkeypatch.setattr(mcp_server, "unload_asr_models", lambda: None)
    monkeypatch.setattr(mcp_server, "unload_aligner_models", lambda: None)
    result = mcp_server.decup_run.fn(
        str(synthetic_video),
        str(tmp_path / "run_aligner_fail_work"),
        str(tmp_path / "run_aligner_fail_output"),
    )
    assert result["ok"] is False
    assert result["error_code"] == "aligner_unavailable"
    assert result["stage_stopped"] == "analyze"
    assert result["plan"] is None


def test_cli_v2_review_apply_and_run(
    synthetic_video: Path,
    tmp_path: Path,
    fake_models: dict[str, list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del fake_models
    work = tmp_path / "cli_v2_run_work"
    output = tmp_path / "cli_v2_run_output"
    assert (
        cli.main(
            [
                "run",
                str(synthetic_video),
                str(work),
                "--output-dir",
                str(output),
                "--glossary",
                "OpenCode",
            ]
        )
        == 0
    )
    run_payload = json.loads(capsys.readouterr().out)
    assert run_payload["ok"] is True
    assert run_payload["protocol_version"] == "2.0"
    assert Path(run_payload["export"]["kdenlive_final_path"]).is_file()

    assert (
        cli.main(
            [
                "review",
                str(work),
                "--include-clean-words",
            ]
        )
        == 0
    )
    review_payload = json.loads(capsys.readouterr().out)
    assert review_payload["ok"] is True
    assert review_payload["protocol_version"] == "2.0"
    assert review_payload["clips"]
    assert all(
        "words" in clip
        for clip in review_payload["clips"]
        if clip["kind"] == "speech"
    )

    assert cli.main(["locate-phrase", str(work), "secreta"]) == 0
    located = json.loads(capsys.readouterr().out)
    word_id = int(located["matches"][0]["word_id"])
    assert (
        cli.main(
            [
                "apply",
                str(work),
                "--drop-word-id",
                str(word_id),
                "--word-gap-ms",
                "40",
                "--sentence-gap-ms",
                "110",
                "--no-verify",
                "--no-auto-clean",
            ]
        )
        == 0
    )
    applied = json.loads(capsys.readouterr().out)
    assert applied["ok"] is True
    assert applied["protocol_version"] == "2.0"
    assert applied["spacing_applied"]["word_gap_ms"] == 40
    assert word_id in applied["dropped_word_ids"]
````

## File: tests/test_graph_planner.py
````python
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from vf_core.contracts import AudioEnvelope, EditedTranscript

from vf_decup import graph as graph_module
from vf_decup import models, planner, reports


def _media(
    tmp_path: Path,
    *,
    total_frames: int = 300,
    fps_num: int = 30,
    fps_den: int = 1,
) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf_decup synthetic media")
    duration_sec = total_frames * fps_den / fps_num
    return models.MediaInfo(
        path=str(source),
        duration_sec=duration_sec,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=fps_den,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=total_frames,
        has_audio=True,
        audio_duration_samples=models.seconds_to_samples(duration_sec),
    )


def _node(
    word_id: int,
    text: str,
    start: int,
    end: int,
    *,
    clip_id: int | None = None,
    index_in_clip: int | None = None,
    align_score: float = 1.0,
    align_source: str = "mms",
    flags: list[str] | None = None,
) -> models.WordNode:
    return models.WordNode(
        word_id=word_id,
        clip_id=word_id if clip_id is None else clip_id,
        index_in_clip=word_id if index_in_clip is None else index_in_clip,
        text=text,
        norm_text="".join(ch for ch in text.lower() if ch.isalnum()),
        phonetic_start_sample=start,
        phonetic_end_sample=end,
        acoustic_start_sample=start,
        acoustic_end_sample=end,
        align_score=align_score,
        align_source=align_source,  # type: ignore[arg-type]
        flags=flags or [],  # type: ignore[arg-type]
    )


def _clip(
    clip_id: int,
    words: list[models.WordNode],
    *,
    kind: str = "speech",
    flags: list[str] | None = None,
    retake_group: int | None = None,
) -> models.AtomicClip:
    if not words:
        return models.AtomicClip(
            clip_id=clip_id,
            kind=kind,  # type: ignore[arg-type]
            start_sample=0,
            end_sample=1,
            flags=flags or [],  # type: ignore[arg-type]
            retake_group=retake_group,
        )
    return models.AtomicClip(
        clip_id=clip_id,
        kind=kind,  # type: ignore[arg-type]
        start_sample=min(word.acoustic_start_sample for word in words),
        end_sample=max(word.acoustic_end_sample for word in words),
        text=" ".join(word.text for word in words),
        flags=flags or [],  # type: ignore[arg-type]
        words=[
            models.Word(
                index=position,
                text=word.text,
                start_sample=word.acoustic_start_sample,
                end_sample=word.acoustic_end_sample,
                probability=word.asr_prob,
            )
            for position, word in enumerate(words)
        ],
        retake_group=retake_group,
    )


def _single_word_graph(
    tmp_path: Path,
    specs: list[tuple[str, int, int]],
    *,
    total_frames: int = 300,
    separate_clips: bool = False,
    sentence_ends: set[int] | None = None,
    rms_value: float = -60.0,
    nodes_overrides: dict[int, dict[str, Any]] | None = None,
) -> tuple[models.MediaInfo, models.WordGraph, Path]:
    media = _media(tmp_path, total_frames=total_frames)
    words: list[models.WordNode] = []
    clips: list[models.AtomicClip] = []
    for index, (text, start, end) in enumerate(specs):
        overrides = (nodes_overrides or {}).get(index, {})
        clip_id = index if separate_clips else 0
        word = _node(
            index,
            text,
            start,
            end,
            clip_id=clip_id,
            index_in_clip=0 if separate_clips else index,
            **overrides,
        )
        if sentence_ends and index in sentence_ends:
            word = word.model_copy(update={"is_sentence_end": True})
        words.append(word)
        if separate_clips:
            clips.append(_clip(index, [word]))
    if not separate_clips:
        clips.append(_clip(0, words))
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=clips,
    )
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(graph.model_dump_json(), encoding="utf-8")
    bins = max(1, graph.duration_samples // 480)
    np.save(work / "rms_10ms.npy", np.full(bins, rms_value, dtype=np.float64))
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0, dtype=np.float64))
    return media, graph, work


def _grouped_graph(
    tmp_path: Path,
    clip_specs: list[list[tuple[str, int, int]]],
    *,
    total_frames: int = 300,
    rms_value: float = -60.0,
) -> tuple[models.MediaInfo, models.WordGraph, Path]:
    media = _media(tmp_path, total_frames=total_frames)
    words: list[models.WordNode] = []
    clips: list[models.AtomicClip] = []
    word_id = 0
    for clip_id, specs in enumerate(clip_specs):
        clip_words: list[models.WordNode] = []
        for index_in_clip, (text, start, end) in enumerate(specs):
            word = _node(
                word_id,
                text,
                start,
                end,
                clip_id=clip_id,
                index_in_clip=index_in_clip,
            )
            words.append(word)
            clip_words.append(word)
            word_id += 1
        clips.append(_clip(clip_id, clip_words))
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=clips,
    )
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(graph.model_dump_json(), encoding="utf-8")
    bins = max(1, graph.duration_samples // 480)
    np.save(work / "rms_10ms.npy", np.full(bins, rms_value, dtype=np.float64))
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0, dtype=np.float64))
    return media, graph, work


def _write_graph_work(
    tmp_path: Path,
    media: models.MediaInfo,
    graph: models.WordGraph,
    *,
    rms_value: float = -60.0,
) -> Path:
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    bins = max(1, graph.duration_samples // 480)
    np.save(
        work / "rms_10ms.npy",
        np.full(bins, rms_value, dtype=np.float64),
    )
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0, dtype=np.float64))
    return work


def _shift_for(plan: models.CutPlan, sample: int) -> int:
    for segment in plan.segments:
        if (
            segment.audio_source_in_sample
            <= sample
            <= segment.audio_source_out_sample
        ):
            return (
                segment.audio_timeline_in_sample
                - segment.audio_source_in_sample
            )
    return 0


def _edited_gap_ms(
    plan: models.CutPlan,
    first_word_end: int,
    second_word_start: int,
) -> float:
    shift_left = _shift_for(plan, first_word_end)
    shift_right = _shift_for(plan, second_word_start)
    return (
        ((second_word_start + shift_right) - (first_word_end + shift_left))
        / models.SAMPLE_RATE
        * 1000.0
    )


def test_graph_builds_clips_flags_and_interleaves_non_speech(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path)
    aligned = [
        _node(
            0,
            "Olá",
            0,
            4800,
            clip_id=0,
            index_in_clip=0,
        ),
        _node(
            1,
            "mundo.",
            9600,
            14400,
            clip_id=0,
            index_in_clip=1,
        ),
        _node(
            2,
            "Outra",
            30000,
            34800,
            clip_id=0,
            index_in_clip=2,
        ),
    ]
    rms = np.full(500, -20.0, dtype=np.float64)
    hf = np.full(500, -80.0, dtype=np.float64)
    built = graph_module.build_word_graph(
        aligned,
        [(18000, 24000, -15.0)],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    speech = [clip for clip in built.clips if clip.kind == "speech"]
    non_speech = [clip for clip in built.clips if clip.kind == "non_speech_audio"]
    assert len(speech) == 2
    assert len(non_speech) == 1
    assert "NON_SPEECH_AUDIO" in non_speech[0].flags
    assert speech[0].text == "Olá mundo."
    assert speech[1].text == "Outra"
    assert built.words[1].is_sentence_end is True
    assert built.words[2].is_sentence_end is False
    assert [clip.clip_id for clip in built.clips] == list(range(len(built.clips)))
    assert all(word.clip_id >= 0 for word in built.words)


def test_graph_max_25_words_and_av_offset_clamp(tmp_path: Path) -> None:
    media = _media(tmp_path, total_frames=900)
    words = [
        _node(index, f"p{index}", index * 480, index * 480 + 400)
        for index in range(27)
    ]
    rms = np.full(500, -60.0, dtype=np.float64)
    hf = np.full(500, -80.0, dtype=np.float64)
    built = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    speech_clips = [clip for clip in built.clips if clip.kind == "speech"]
    assert [len(clip.words) for clip in speech_clips] == [25, 2]

    shifted = graph_module.build_word_graph(
        words[:1],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
        av_start_offset_sec=2.0,
    )
    assert shifted.words[0].phonetic_start_sample == 480 * 0 + 24000
    assert shifted.words[0].phonetic_end_sample == 400 + 24000


def test_graph_layer1_flags_hallucinations_fillers_stutter_and_retakes(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)

    credit = graph_module.build_word_graph(
        [_node(0, "legendas", 0, 2400), _node(1, "por", 2400, 4800)],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "HALLUCINATION" in credit.clips[0].flags
    assert all("HALLUCINATION" in word.flags for word in credit.words)

    filler = graph_module.build_word_graph(
        [
            _node(0, "gente", 0, 2400),
            _node(1, "tipo", 2400, 4800),
            _node(2, "ok", 4800, 7200),
        ],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "FILLER" in filler.clips[0].flags

    stutter = graph_module.build_word_graph(
        [
            _node(0, "muito", 0, 2400),
            _node(1, "muito", 2400, 4800),
            _node(2, "não", 4800, 7200),
            _node(3, "não", 7200, 9600),
            _node(4, "casa", 9600, 12000),
            _node(5, "casa", 12000, 14400),
        ],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "INTERNAL_STUTTER" not in stutter.words[0].flags
    assert "INTERNAL_STUTTER" not in stutter.words[2].flags
    assert "INTERNAL_STUTTER" in stutter.words[4].flags
    assert "INTERNAL_STUTTER" in stutter.clips[0].flags

    cliche = graph_module.build_word_graph(
        [_node(0, "tchau", 0, 2400)],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "HALLUCINATION" in cliche.words[0].flags

    echo = graph_module.build_word_graph(
        [_node(0, "OpenCode", 0, 2400), _node(1, "FastAPI", 2400, 4800)],
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
        hotwords="OpenCode, FastAPI",
    )
    assert "HALLUCINATION" in echo.clips[0].flags

    retake_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(
            "vamos fazer isso agora vamos fazer isso de novo".split()
        )
    ]
    retake = graph_module.build_word_graph(
        retake_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert retake.clips[0].retake_group is not None
    assert "RETAKE_CANDIDATE" in retake.clips[0].flags
    assert "INTERNAL_RESTART" in retake.clips[0].flags
    assert any("RETAKE_CANDIDATE" in word.flags for word in retake.words)

    enum_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("não tem MP4 não tem áudio".split())
    ]
    enumeration = graph_module.build_word_graph(
        enum_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "RETAKE_CANDIDATE" not in enumeration.clips[0].flags
    assert all("RETAKE_CANDIDATE" not in word.flags for word in enumeration.words)


def test_graph_forwards_vad_probs_to_acoustic_expansion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)
    captured: dict[str, object] = {}

    def spy(
        words: list[models.WordNode],
        rms_db: np.ndarray,
        hf_db: np.ndarray,
        **kwargs: object,
    ) -> list[models.WordNode]:
        del rms_db, hf_db
        captured["vad"] = kwargs.get("vad_probs_10ms")
        return list(words)

    monkeypatch.setattr(graph_module, "expand_word_acoustic_bounds", spy)
    vad = np.full(500, 0.1, dtype=np.float64)
    built = graph_module.build_word_graph(
        [_node(0, "alfa", 0, 4800)],
        [],
        np.full(500, -60.0, dtype=np.float64),
        np.full(500, -80.0, dtype=np.float64),
        vad_probs_10ms=vad,
        media_samples=media.duration_samples,
    )
    assert captured["vad"] is vad
    assert built.words[0].text == "alfa"


def test_graph_detects_fuzzy_mid_sentence_retake_and_preserves_numbers(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -20.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    fuzzy_tokens = (
        "quando o processamento fonetico termina agora "
        "o processamentos fonetico comeca"
    ).split()
    fuzzy_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(fuzzy_tokens)
    ]
    fuzzy = graph_module.build_word_graph(
        fuzzy_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert any("RETAKE_CANDIDATE" in word.flags for word in fuzzy.words)
    assert any("RETAKE_CANDIDATE" in clip.flags for clip in fuzzy.clips)

    for text in (
        "passo 1 hoje passo 2 amanha",
        "primeira etapa agora segunda etapa depois",
        "nao tem MP4 nao tem audio",
    ):
        words = [
            _node(index, token, index * 4800, (index + 1) * 4800)
            for index, token in enumerate(text.split())
        ]
        built = graph_module.build_word_graph(
            words,
            [],
            rms,
            hf,
            media_samples=media.duration_samples,
        )
        assert all("RETAKE_CANDIDATE" not in word.flags for word in built.words)
        assert all("RETAKE_CANDIDATE" not in clip.flags for clip in built.clips)


def test_graph_preserves_phonetic_and_uses_expanded_acoustic_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path)

    def fake_expand(
        words: list[models.WordNode],
        *_args: object,
        **_kwargs: object,
    ) -> list[models.WordNode]:
        return [
            word.model_copy(
                update={
                    "acoustic_start_sample": 4320,
                    "acoustic_end_sample": 10560,
                }
            )
            for word in words
        ]

    monkeypatch.setattr(graph_module, "expand_word_acoustic_bounds", fake_expand)
    built = graph_module.build_word_graph(
        [_node(0, "alfa", 4800, 9600)],
        [],
        np.full(500, -60.0, dtype=np.float64),
        np.full(500, -80.0, dtype=np.float64),
        media_samples=media.duration_samples,
    )
    word = built.words[0]
    assert word.phonetic_start_sample == 4800
    assert word.phonetic_end_sample == 9600
    assert word.acoustic_start_sample == 4320
    assert word.acoustic_end_sample == 10560
    speech = [clip for clip in built.clips if clip.kind == "speech"][0]
    assert speech.start_sample == 4320
    assert speech.end_sample == 10560


def test_graph_cliche_hallucination_requires_short_clip_context(tmp_path: Path) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    phrase = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("eu vou fazer um teste agora".split())
    ]
    phrase_built = graph_module.build_word_graph(
        phrase,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("HALLUCINATION" not in word.flags for word in phrase_built.words)
    thanks = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("muito obrigado por tudo hoje gente".split())
    ]
    thanks_built = graph_module.build_word_graph(
        thanks,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("HALLUCINATION" not in word.flags for word in thanks_built.words)

    isolated = [
        _node(0, "alfa", 0, 4800),
        _node(1, "teste", 52800, 57600),
        _node(2, "beta", 105600, 110400),
    ]
    isolated_built = graph_module.build_word_graph(
        isolated,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert "HALLUCINATION" in isolated_built.words[1].flags
    assert "HALLUCINATION" not in isolated_built.words[0].flags
    assert "HALLUCINATION" not in isolated_built.words[2].flags


def test_graph_cross_clip_retake_only_marks_retake_candidate(tmp_path: Path) -> None:
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    first_tokens = "vamos fazer isso agora".split()
    second_tokens = "vamos fazer isso de novo".split()
    specs: list[tuple[str, int, int]] = []
    for index, token in enumerate(first_tokens):
        start = index * 4800
        specs.append((token, start, start + 4800))
    second_base = 48000
    for index, token in enumerate(second_tokens):
        start = second_base + index * 4800
        specs.append((token, start, start + 4800))
    words = [
        _node(index, token, start, end)
        for index, (token, start, end) in enumerate(specs)
    ]
    built = graph_module.build_word_graph(
        words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    speech_clips = [clip for clip in built.clips if clip.kind == "speech"]
    assert len(speech_clips) >= 2
    assert any("RETAKE_CANDIDATE" in word.flags for word in built.words)
    assert all("INTERNAL_RESTART" not in word.flags for word in built.words)
    assert all("INTERNAL_RESTART" not in clip.flags for clip in speech_clips)
    assert any(clip.retake_group is not None for clip in speech_clips)


def test_graph_enumeration_context_and_content_prefix_guard(tmp_path: Path) -> None:
    assert graph_module._is_enumeration_pair(
        ["nao", "tem", "mp4"],
        ["nao", "tem", "arquivo", "de", "audio"],
    )
    media = _media(tmp_path, total_frames=900)
    rms = np.full(900, -60.0, dtype=np.float64)
    hf = np.full(900, -80.0, dtype=np.float64)
    enum_words = []
    for index, token in enumerate(["não", "tem", "MP4"]):
        start = index * 4800
        enum_words.append(_node(index, token, start, start + 4800))
    for offset, token in enumerate(["não", "tem", "arquivo", "de", "áudio"]):
        start = 38400 + offset * 4800
        enum_words.append(
            _node(3 + offset, token, start, start + 4800)
        )
    enum_built = graph_module.build_word_graph(
        enum_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("RETAKE_CANDIDATE" not in word.flags for word in enum_built.words)
    assert all("INTERNAL_RESTART" not in word.flags for word in enum_built.words)

    stopword_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(
            "de que isso agora de que isso depois".split()
        )
    ]
    stopword_built = graph_module.build_word_graph(
        stopword_words,
        [],
        rms,
        hf,
        media_samples=media.duration_samples,
    )
    assert all("RETAKE_CANDIDATE" not in word.flags for word in stopword_built.words)


def test_planner_word_and_sentence_spacing_and_no_jump_cut(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(plan.segments) == 2
    assert plan.aggressiveness == "tight"
    assert plan.repetition_gate_passed is True
    gap_ms = _edited_gap_ms(plan, 48000, 67200)
    assert 15.0 <= gap_ms <= 50.0
    assert plan.segments[-1].audio_timeline_out_sample == plan.total_timeline_samples

    sentence_dir = tmp_path / "sentence"
    sentence_dir.mkdir()
    _media_s, _graph_s, work_s = _single_word_graph(
        sentence_dir,
        [("alfa.", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
        sentence_ends={0},
    )
    sentence_plan = planner.build_cut_plan(
        work_s,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    sentence_gap_ms = _edited_gap_ms(sentence_plan, 48000, 67200)
    assert 75.0 <= sentence_gap_ms <= 125.0

    small_dir = tmp_path / "small"
    small_dir.mkdir()
    _media_small, _graph_small, work_small = _single_word_graph(
        small_dir,
        [("alfa", 0, 48000), ("beta", 53760, 101760)],
        separate_clips=True,
    )
    small_plan = planner.build_cut_plan(
        work_small,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(small_plan.segments) == 1
    assert _edited_gap_ms(small_plan, 48000, 53760) == pytest.approx(120.0, abs=1.0)


def test_planner_zero_spacing_edge_keeps_valid_spans(tmp_path: Path) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=0,
        sentence_gap_ms=0,
        min_cut_silence_ms=0,
        inspect_long_gaps=False,
    )
    assert plan.segments
    for segment in plan.segments:
        assert segment.audio_source_out_sample > segment.audio_source_in_sample
        assert segment.audio_timeline_out_sample > segment.audio_timeline_in_sample
    for previous, following in zip(
        plan.segments,
        plan.segments[1:],
        strict=False,
    ):
        assert (
            previous.audio_timeline_out_sample
            == following.audio_timeline_in_sample
        )


def test_planner_round_quantization_and_phoneme_guard(tmp_path: Path) -> None:
    plain_dir = tmp_path / "round"
    plain_dir.mkdir()
    _m1, _g1, plain_work = _single_word_graph(
        plain_dir,
        [("alfa", 1700, 2500)],
        separate_clips=True,
    )
    plain = planner.build_cut_plan(plain_work, inspect_long_gaps=False)
    plain_segment = plain.segments[0]
    assert plain_segment.source_in_frame == 1
    assert plain_segment.source_out_frame == 2

    guard_dir = tmp_path / "guard"
    guard_dir.mkdir()
    _m2, _g2, guard_work = _single_word_graph(
        guard_dir,
        [("alfa", 1590, 1610)],
        separate_clips=True,
    )
    guarded = planner.build_cut_plan(guard_work, inspect_long_gaps=False)
    guarded_segment = guarded.segments[0]
    # round() would place source_in at frame 1 (1600 > 1590) and source_out
    # at frame 1 (1600 < 1610); the phoneme guard falls back to floor/ceil.
    assert guarded_segment.source_in_frame == 0
    assert guarded_segment.source_out_frame == 2
    assert guarded_segment.audio_source_in_sample == 0
    assert guarded_segment.force_fade_in is False
    assert guarded_segment.force_fade_out is False


def test_planner_force_fade_flags_follow_high_energy_and_clean_valleys(
    tmp_path: Path,
) -> None:
    clean_dir = tmp_path / "clean"
    clean_dir.mkdir()
    _m1, _g1, clean_work = _single_word_graph(
        clean_dir,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
        rms_value=-70.0,
    )
    clean_plan = planner.build_cut_plan(
        clean_work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    for segment in clean_plan.segments:
        assert segment.force_fade_in is False
        assert segment.force_fade_out is False

    loud_dir = tmp_path / "loud"
    loud_dir.mkdir()
    _m2, _g2, loud_work = _single_word_graph(
        loud_dir,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
        rms_value=-20.0,
    )
    loud_plan = planner.build_cut_plan(
        loud_work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(loud_plan.segments) == 2
    assert all(segment.force_fade_in is True for segment in loud_plan.segments)
    assert all(segment.force_fade_out is True for segment in loud_plan.segments)


def test_planner_preserves_non_speech_audio_and_allows_explicit_discard(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    words = [
        _node(0, "alfa", 0, 48000, clip_id=0, index_in_clip=0),
        _node(1, "beta", 96000, 144000, clip_id=1, index_in_clip=0),
    ]
    speech_clips = [
        _clip(0, [words[0]]),
        _clip(1, [words[1]]),
    ]
    non_speech = models.AtomicClip(
        clip_id=5,
        kind="non_speech_audio",
        start_sample=67200,
        end_sample=81600,
        peak_db=-18.0,
        flags=["NON_SPEECH_AUDIO"],
    )
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=words,
        clips=[speech_clips[0], non_speech, speech_clips[1]],
    )
    work = tmp_path / "work_non_speech"
    work.mkdir()
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    bins = max(1, graph.duration_samples // 480)
    np.save(work / "rms_10ms.npy", np.full(bins, -60.0))
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0))

    preserved = planner.build_cut_plan(work, inspect_long_gaps=False)
    assert preserved.dropped_clip_ids == []
    assert len(preserved.segments) == 3
    non_speech_mid = models.seconds_to_samples(1.55)
    assert any(
        models.frame_to_sample(segment.source_in_frame, 30, 1)
        <= non_speech_mid
        <= models.frame_to_sample(segment.source_out_frame, 30, 1)
        for segment in preserved.segments
    )

    discarded = planner.build_cut_plan(
        work,
        discard_clip_ids=[5],
        inspect_long_gaps=False,
    )
    assert 5 in discarded.dropped_clip_ids
    assert len(discarded.segments) == 2
    assert any(
        removed.source_in_sample <= 67200
        and removed.source_out_sample >= 81600
        for removed in discarded.removed_segments
    )


def test_planner_discard_word_ids_and_merge_add_remove(tmp_path: Path) -> None:
    _media_info, _graph, work = _grouped_graph(
        tmp_path,
        [
            [
                ("um", 0, 9600),
                ("dois", 14400, 24000),
                ("tres", 28800, 38400),
                ("quatro", 43200, 52800),
            ]
        ],
    )
    first = planner.build_cut_plan(
        work,
        discard_word_ids=[1],
        inspect_long_gaps=False,
    )
    assert first.dropped_word_ids == [1]
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert words == ["um", "tres", "quatro"]

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        add_discard_word_ids=[2],
        inspect_long_gaps=False,
    )
    assert merged.dropped_word_ids == [1, 2]
    removed = planner.build_cut_plan(
        work,
        update_mode="merge",
        remove_discard_word_ids=[1],
        inspect_long_gaps=False,
    )
    assert removed.dropped_word_ids == [2]


def test_planner_merges_overlapping_round_spans(tmp_path: Path) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 1590), ("beta", 1590, 3180)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=0,
        sentence_gap_ms=0,
        min_cut_silence_ms=0,
        inspect_long_gaps=False,
    )
    assert len(plan.segments) == 1
    segment = plan.segments[0]
    assert segment.source_out_frame > segment.source_in_frame
    assert segment.audio_timeline_out_sample == plan.total_timeline_samples


def test_planner_excise_wrong_word_middle_and_validate_errors(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("um", 0, 9600), ("dois", 14400, 24000), ("tres", 28800, 38400), ("quatro", 43200, 52800)],
    )
    trim = models.ClipTrim(
        clip_id=0,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=1,
                end_before_word_index=2,
                expected_start_word="dois",
                expected_end_before_word="tres",
            )
        ],
    )
    plan = planner.build_cut_plan(
        work,
        trim_clips=[trim],
        inspect_long_gaps=False,
    )
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert "dois" not in words
    assert words == ["um", "tres", "quatro"]
    assert plan.applied_trims == [trim]
    assert any(
        removed.reason == "trim"
        for removed in plan.removed_segments
    )

    with pytest.raises(planner.PlannerError, match="trim_word_mismatch"):
        planner.build_cut_plan(
            work,
            trim_clips=[
                models.ClipTrim(
                    clip_id=0,
                    trim_start_at_word_index=1,
                    expected_start_word="errado",
                )
            ],
            inspect_long_gaps=False,
        )
    overlapping = models.ClipTrim(
        clip_id=0,
        excise_ranges=[
            models.ClipExcision(
                start_word_index=1,
                end_before_word_index=3,
            ),
            models.ClipExcision(
                start_word_index=2,
                end_before_word_index=4,
            ),
        ],
    )
    with pytest.raises(planner.PlannerError, match="overlapping_excisions"):
        planner.build_cut_plan(
            work,
            trim_clips=[overlapping],
            inspect_long_gaps=False,
        )


def test_planner_merge_preserves_previous_discards_and_trims(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _grouped_graph(
        tmp_path,
        [
            [("um", 0, 9600), ("dois", 14400, 24000), ("tres", 28800, 38400)],
            [
                ("quatro", 43200, 52800),
                ("cinco", 57600, 67200),
                ("seis", 72000, 81600),
            ],
        ],
    )
    trim = models.ClipTrim(
        clip_id=0,
        trim_start_at_word_index=1,
        expected_start_word="dois",
    )
    first = planner.build_cut_plan(
        work,
        trim_clips=[trim],
        inspect_long_gaps=False,
    )
    assert any(item.clip_id == 0 for item in first.applied_trims)
    transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    first_words = [
        word.word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert "um" not in first_words
    assert "dois" in first_words

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        add_discard_clip_ids=[1],
        inspect_long_gaps=False,
    )
    assert 1 in merged.dropped_clip_ids
    assert any(item.clip_id == 0 and item == trim for item in merged.applied_trims)
    assert merged.confirmed_keep_clip_ids == first.confirmed_keep_clip_ids
    merged_transcript = EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    merged_words = [
        word.word
        for sentence in merged_transcript.sentences
        for word in sentence.words
    ]
    assert "um" not in merged_words
    assert "dois" in merged_words
    assert "quatro" not in merged_words


def test_planner_word_gap_precision_without_double_edge_guard(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 96000, 144000)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=180,
        edge_guard_ms=15,
        inspect_long_gaps=False,
    )
    gap_ms = _edited_gap_ms(plan, 48000, 96000)
    assert 30.0 <= gap_ms <= 50.0
    assert gap_ms < 70.0


def test_planner_merge_does_not_treat_auto_hallucination_as_manual_drop(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    normal = _node(0, "alfa", 0, 9600, clip_id=0, index_in_clip=0)
    hallucination_words = [
        _node(
            index + 1,
            token,
            48000 + index * 9600,
            48000 + index * 9600 + 4800,
            clip_id=1,
            index_in_clip=index,
            flags=["HALLUCINATION"],
        )
        for index, token in enumerate(["teste", "alfa", "beta", "gama"])
    ]
    graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=[normal, *hallucination_words],
        clips=[
            _clip(0, [normal]),
            _clip(1, hallucination_words, flags=["HALLUCINATION"]),
        ],
    )
    work = _write_graph_work(tmp_path, media, graph)
    first = planner.build_cut_plan(
        work,
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert first.dropped_clip_ids == [1]
    assert first.destructive_drop_warnings == []

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        auto_drop_hallucinations=True,
        inspect_long_gaps=False,
    )
    assert merged.version == "0.5"
    assert merged.dropped_clip_ids == [1]
    assert merged.destructive_drop_warnings == []
    assert merged.stats.auto_dropped_hallucinations == 1


def test_planner_merge_accepts_legacy_6_0_plan_and_rewrites_0_5(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    first = planner.build_cut_plan(work, inspect_long_gaps=False)
    assert first.version == "0.5"
    plan_path = work / "cut_plan.json"
    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    payload["version"] = "6.0"
    plan_path.write_text(json.dumps(payload), encoding="utf-8")

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        inspect_long_gaps=False,
    )
    assert merged.version == "0.5"
    stored = json.loads(plan_path.read_text(encoding="utf-8"))
    assert stored["version"] == "0.5"


def test_planner_destructive_drop_warning_and_confirmation(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _grouped_graph(
        tmp_path,
        [
            [("alfa", 0, 9600), ("beta", 14400, 24000), ("gama", 28800, 38400)],
            [
                ("delta", 43200, 52800),
                ("epsilon", 57600, 67200),
                ("zeta", 72000, 81600),
            ],
        ],
    )
    plan = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        inspect_long_gaps=False,
    )
    assert plan.destructive_drop_warnings
    warning = plan.destructive_drop_warnings[0]
    assert warning.clip_id == 1
    assert warning.unique_content_words >= 3
    assert 1 in plan.dropped_clip_ids

    confirmed = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        confirm_drop_clip_ids=[1],
        inspect_long_gaps=False,
    )
    assert confirmed.destructive_drop_warnings == []
    assert confirmed.confirm_drop_clip_ids == [1]


def test_planner_coarticulation_snaps_and_sets_fade(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [
            ("alfa", 0, 48000),
            ("lixo", 48960, 68160),
            ("beta", 90000, 138000),
        ],
        separate_clips=True,
    )
    rms = np.full(500, -30.0, dtype=np.float64)
    rms[100] = -70.0
    np.save(work / "rms_10ms.npy", rms)
    plan = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        word_gap_ms=30,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    assert len(plan.segments) == 2
    assert plan.segments[0].fade_out_samples >= 480
    assert plan.segments[0].force_fade_out is True


def test_planner_retake_auto_apply_and_enumeration_no_false_positive(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=900)
    retake_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate(
            "vamos fazer isso agora vamos fazer isso de novo".split()
        )
    ]
    retake_graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(media.duration_sec),
        words=retake_words,
        clips=[_clip(0, retake_words)],
    )
    work = tmp_path / "retake"
    work.mkdir()
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        retake_graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", np.full(900, -20.0))
    np.save(work / "hf_rms_10ms.npy", np.full(900, -80.0))
    blocked = planner.build_cut_plan(work, inspect_long_gaps=False)
    assert blocked.repetition_gate_passed is False
    assert blocked.residual_repetitions
    fixed = planner.build_cut_plan(
        work,
        inspect_long_gaps=False,
        auto_apply_safe_actions=True,
    )
    assert fixed.repetition_gate_passed is True
    assert fixed.residual_repetitions == []
    assert fixed.auto_applied_actions

    enum_dir = tmp_path / "enum"
    enum_dir.mkdir()
    enum_media = _media(enum_dir, total_frames=900)
    enum_words = [
        _node(index, token, index * 4800, (index + 1) * 4800)
        for index, token in enumerate("não tem MP4 não tem áudio".split())
    ]
    enum_graph = models.WordGraph(
        duration_samples=models.seconds_to_samples(enum_media.duration_sec),
        words=enum_words,
        clips=[_clip(0, enum_words)],
    )
    enum_work = enum_dir / "work"
    enum_work.mkdir()
    (enum_work / "media.json").write_text(
        enum_media.model_dump_json(),
        encoding="utf-8",
    )
    (enum_work / "word_graph.json").write_text(
        enum_graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(enum_work / "rms_10ms.npy", np.full(900, -20.0))
    np.save(enum_work / "hf_rms_10ms.npy", np.full(900, -80.0))
    enum_plan = planner.build_cut_plan(enum_work, inspect_long_gaps=False)
    assert enum_plan.repetition_gate_passed is True
    assert enum_plan.residual_repetitions == []


def test_planner_j_l_cut_falls_back_to_hard_without_handle(
    tmp_path: Path,
) -> None:
    for mode in ("j_cut", "l_cut"):
        mode_dir = tmp_path / mode
        mode_dir.mkdir()
        _media_info, _graph, work = _single_word_graph(
            mode_dir,
            [("alfa", 0, 48000), ("beta", 67200, 115200)],
            separate_clips=True,
        )
        plan = planner.build_cut_plan(
            work,
            cut_mode=mode,  # type: ignore[arg-type]
            cut_offset_ms=120,
            handle_check=True,
            inspect_long_gaps=False,
        )
        assert plan.stats.skipped_offsets_count >= 1
        assert plan.stats.applied_offsets_count == 0
        assert all(
            segment.applied_join_in == "hard"
            for segment in plan.segments
        )


def test_reports_build_vf_core_bridge_and_write_all_artifacts(
    tmp_path: Path,
) -> None:
    _media_info, graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    plan = planner.build_cut_plan(
        work,
        word_gap_ms=30,
        sentence_gap_ms=100,
        min_cut_silence_ms=150,
        inspect_long_gaps=False,
    )
    edited = reports.build_edited_transcript(plan, graph)
    source = reports.build_source_transcript(plan, graph)
    assert isinstance(edited, EditedTranscript)
    assert isinstance(source, EditedTranscript)
    assert edited.edited_duration_sec == pytest.approx(plan.edited_duration_sec)
    assert [word.word for sentence in edited.sentences for word in sentence.words] == [
        "alfa",
        "beta",
    ]
    rms = np.full(500, -55.0, dtype=np.float64)
    np.save(work / "rms_10ms.npy", rms)
    envelope = reports.build_edited_audio_envelope(plan, rms)
    assert isinstance(envelope, AudioEnvelope)
    assert envelope.sample_rate == 16000
    assert envelope.hop_ms == 10

    reports.write_plan_reports(work, plan, graph, rms)
    for name in (
        "cut_plan.json",
        "cut_audit.md",
        "review_script.md",
        "cut_plan.csv",
        "dropped_clips_diff.md",
        "edited_transcript.json",
    ):
        path = work / name
        assert path.is_file()
        assert path.stat().st_size > 0
    assert models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    ).version == "0.5"
    EditedTranscript.model_validate_json(
        (work / "edited_transcript.json").read_text(encoding="utf-8")
    )
    csv_text = (work / "cut_plan.csv").read_text(encoding="utf-8")
    assert "clip_id" in csv_text
    assert "Cortes Arriscados" in (work / "review_script.md").read_text(
        encoding="utf-8"
    )


def test_planner_dry_run_and_errors(tmp_path: Path) -> None:
    _media_info, _graph, work = _single_word_graph(
        tmp_path,
        [("alfa", 0, 48000), ("beta", 67200, 115200)],
        separate_clips=True,
    )
    dry_plan = planner.build_cut_plan(
        work,
        discard_clip_ids=[1],
        dry_run=True,
        inspect_long_gaps=False,
    )
    assert len(dry_plan.segments) == 1
    for name in (
        "cut_plan.json",
        "cut_audit.md",
        "review_script.md",
        "cut_plan.csv",
        "dropped_clips_diff.md",
        "edited_transcript.json",
    ):
        assert not (work / name).exists()
    with pytest.raises(planner.PlannerError, match="no kept units"):
        planner.build_cut_plan(
            work,
            discard_clip_ids=[0, 1],
            inspect_long_gaps=False,
        )
    with pytest.raises(planner.PlannerError, match="analysis_16k.wav"):
        planner.build_cut_plan(
            work,
            verify_audio=True,
            inspect_long_gaps=False,
        )
    with pytest.raises(planner.PlannerError, match="work_dir does not exist"):
        planner.build_cut_plan(tmp_path / "missing", inspect_long_gaps=False)
    json.loads(json.dumps(dry_plan.model_dump(mode="json")))
````

## File: tests/test_media_acoustic.py
````python
from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vf_decup import acoustic, media, models


def _word(
    start: int,
    end: int,
    *,
    word_id: int = 0,
    clip_id: int = 0,
    index_in_clip: int = 0,
    text: str = "palavra",
) -> models.WordNode:
    return models.WordNode(
        word_id=word_id,
        clip_id=clip_id,
        index_in_clip=index_in_clip,
        text=text,
        norm_text=text,
        phonetic_start_sample=start,
        phonetic_end_sample=end,
        acoustic_start_sample=start,
        acoustic_end_sample=end,
    )


def test_compute_rms_and_hf_10ms_silence_and_short_audio() -> None:
    rms, hf = acoustic.compute_rms_and_hf_10ms(np.zeros(16000, dtype=np.float32))
    assert rms.dtype == np.float64
    assert hf.dtype == np.float64
    assert len(rms) == 100
    assert len(hf) == 100
    assert np.all(rms == -80.0)
    assert np.all(hf == -80.0)

    short_rms, short_hf = acoustic.compute_rms_and_hf_10ms(np.ones(159))
    assert short_rms.shape == (0,)
    assert short_hf.shape == (0,)
    assert short_rms.dtype == np.float64
    assert short_hf.dtype == np.float64
    with pytest.raises(ValueError):
        acoustic.compute_rms_and_hf_10ms(np.zeros((2, 160)))


def test_compute_hf_emphasizes_4khz_over_low_tone() -> None:
    sample_rate = 16000
    timestamps = np.arange(sample_rate, dtype=np.float64) / sample_rate
    low_tone = 0.2 * np.sin(2.0 * np.pi * 120.0 * timestamps)
    high_tone = 0.2 * np.sin(2.0 * np.pi * 4000.0 * timestamps)
    _low_rms, low_hf = acoustic.compute_rms_and_hf_10ms(low_tone)
    high_rms, high_hf = acoustic.compute_rms_and_hf_10ms(high_tone)
    assert float(np.mean(high_hf)) > float(np.mean(low_hf)) + 10.0
    assert float(np.mean(high_rms)) > -25.0


def test_noise_floor_estimators_clamp_and_handle_silence() -> None:
    assert acoustic.estimate_noise_floor_db(np.full(50, -80.0)) == -65.0
    assert acoustic.estimate_hf_noise_floor_db(np.full(50, -80.0)) == -75.0
    assert acoustic.estimate_noise_floor_db(np.full(50, -30.0)) == -45.0
    assert acoustic.estimate_hf_noise_floor_db(np.full(50, -30.0)) == -52.0


def test_expand_word_acoustic_bounds_preserves_weak_fricative_on_right_edge() -> None:
    word = _word(4800, 9600, text="dados")
    rms = np.full(50, -60.0, dtype=np.float64)
    hf = np.full(50, -75.0, dtype=np.float64)
    rms[10:20] = -20.0
    # Bins 20..24 are 4 kHz fricative energy: below broadband cut margin but
    # above the fricative floor margin (+9 dB).
    rms[20:25] = -58.0
    hf[20:25] = -55.0
    vad = np.full(50, 0.05, dtype=np.float64)

    expanded = acoustic.expand_word_acoustic_bounds(
        [word],
        rms,
        hf,
        vad_probs_10ms=vad,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert len(expanded) == 1
    assert expanded[0].phonetic_start_sample == 4800
    assert expanded[0].phonetic_end_sample == 9600
    assert expanded[0].acoustic_start_sample == 4800
    assert expanded[0].acoustic_end_sample == 25 * acoustic.BIN_SAMPLES_48K
    assert expanded[0] is not word


def test_expand_word_acoustic_bounds_blocks_left_breath_and_never_uses_hf_left() -> None:
    word = _word(4800, 9600, text="casa")
    rms = np.full(60, -60.0, dtype=np.float64)
    hf = np.full(60, -75.0, dtype=np.float64)
    rms[10:20] = -20.0
    # Left-side inspiration: broadband active + 4 kHz energy, but VAD low.
    rms[5:10] = -30.0
    hf[5:10] = -40.0
    breath_vad = np.full(60, 0.05, dtype=np.float64)
    breath_vad[10:20] = 0.95

    expanded = acoustic.expand_word_acoustic_bounds(
        [word],
        rms,
        hf,
        vad_probs_10ms=breath_vad,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded[0].phonetic_start_sample == 4800
    assert expanded[0].acoustic_start_sample == 4800

    # Even with high VAD, left expansion must never follow hf_rms alone.
    hf_only_rms = np.full(60, -60.0, dtype=np.float64)
    hf_only_rms[10:20] = -20.0
    high_vad = np.full(60, 0.95, dtype=np.float64)
    expanded_hf_only = acoustic.expand_word_acoustic_bounds(
        [word],
        hf_only_rms,
        hf,
        vad_probs_10ms=high_vad,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded_hf_only[0].phonetic_start_sample == 4800
    assert expanded_hf_only[0].acoustic_start_sample == 4800

    # Active broadband speech audio before the word may expand the left edge
    # when VAD confirms speech.
    voiced_rms = np.full(60, -60.0, dtype=np.float64)
    voiced_rms[8:20] = -20.0
    expanded_voiced = acoustic.expand_word_acoustic_bounds(
        [word],
        voiced_rms,
        hf,
        vad_probs_10ms=high_vad,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded_voiced[0].phonetic_start_sample == 4800
    assert expanded_voiced[0].acoustic_start_sample == 8 * acoustic.BIN_SAMPLES_48K


def test_expand_word_acoustic_bounds_non_fricative_word_ignores_hf_tail() -> None:
    word = _word(4800, 9600, text="casa")
    rms = np.full(50, -60.0, dtype=np.float64)
    hf = np.full(50, -75.0, dtype=np.float64)
    rms[10:20] = -20.0
    rms[20:25] = -65.0
    hf[20:25] = -55.0
    vad = np.full(50, 0.05, dtype=np.float64)

    expanded = acoustic.expand_word_acoustic_bounds(
        [word],
        rms,
        hf,
        vad_probs_10ms=vad,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded[0].phonetic_end_sample == 9600
    assert expanded[0].acoustic_end_sample == 9600


def test_expand_word_acoustic_bounds_zero_gap_preserves_acoustic_invariants() -> None:
    first = _word(4800, 9600, word_id=0, text="dados")
    second = _word(9600, 14400, word_id=1, index_in_clip=1, text="casa")
    rms = np.full(80, -10.0, dtype=np.float64)
    hf = np.full(80, -40.0, dtype=np.float64)

    expanded = acoustic.expand_word_acoustic_bounds(
        [first, second],
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded[0].phonetic_end_sample == expanded[1].phonetic_start_sample == 9600
    assert expanded[0].phonetic_end_sample == first.phonetic_end_sample
    assert expanded[1].phonetic_start_sample == second.phonetic_start_sample
    for word in expanded:
        assert word.acoustic_start_sample < word.acoustic_end_sample
    assert expanded[0].acoustic_end_sample <= expanded[1].acoustic_start_sample


def test_expand_word_acoustic_bounds_respects_neighbor_and_limits() -> None:
    rms = np.full(100, -10.0, dtype=np.float64)
    hf = np.full(100, -30.0, dtype=np.float64)

    touching = [_word(0, 4800, word_id=0), _word(4800, 9600, word_id=1)]
    expanded_touching = acoustic.expand_word_acoustic_bounds(
        touching,
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded_touching[0].phonetic_end_sample == 4800
    assert expanded_touching[1].phonetic_start_sample == 4800
    assert expanded_touching[0].acoustic_end_sample == 4800
    assert expanded_touching[1].acoustic_start_sample == 4800
    assert (
        expanded_touching[0].acoustic_end_sample
        <= expanded_touching[1].acoustic_start_sample
    )

    separated = [_word(0, 4800, word_id=0), _word(9600, 14400, word_id=1)]
    expanded_separated = acoustic.expand_word_acoustic_bounds(
        separated,
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded_separated[0].phonetic_end_sample == 4800
    assert expanded_separated[1].phonetic_start_sample == 9600
    assert expanded_separated[0].acoustic_end_sample == 7200
    assert expanded_separated[1].acoustic_start_sample == 7200

    single = _word(4800, 9600)
    expanded_single = acoustic.expand_word_acoustic_bounds(
        [single],
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )[0]
    assert expanded_single.phonetic_start_sample == 4800
    assert expanded_single.phonetic_end_sample == 9600
    assert expanded_single.acoustic_start_sample == 4800 - 8 * acoustic.BIN_SAMPLES_48K
    assert expanded_single.acoustic_end_sample == 9600 + 16 * acoustic.BIN_SAMPLES_48K


def test_expand_word_acoustic_bounds_with_empty_envelopes_is_noop() -> None:
    word = _word(4800, 9600)
    empty = np.empty(0, dtype=np.float64)
    expanded = acoustic.expand_word_acoustic_bounds(
        [word],
        empty,
        empty,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded[0].phonetic_start_sample == 4800
    assert expanded[0].phonetic_end_sample == 9600
    assert expanded[0].acoustic_start_sample == 4800
    assert expanded[0].acoustic_end_sample == 9600


def test_expand_word_acoustic_bounds_uses_phonetic_anchors_as_input() -> None:
    word = _word(4800, 9600, text="casa").model_copy(
        update={"acoustic_start_sample": 0, "acoustic_end_sample": 30000}
    )
    empty = np.empty(0, dtype=np.float64)
    expanded = acoustic.expand_word_acoustic_bounds(
        [word],
        empty,
        empty,
        noise_floor_db=-60.0,
        hf_noise_floor_db=-70.0,
        media_samples=48000,
    )
    assert expanded[0].phonetic_start_sample == 4800
    assert expanded[0].phonetic_end_sample == 9600
    assert expanded[0].acoustic_start_sample == 4800
    assert expanded[0].acoustic_end_sample == 9600


def test_snap_coarticulation_cut_picks_lowest_energy_bin() -> None:
    rms = np.full(40, -20.0, dtype=np.float64)
    rms[10] = -62.0
    target = 10 * acoustic.BIN_SAMPLES_48K + 100
    snapped = acoustic.snap_coarticulation_cut(
        target,
        rms,
        window_ms=25,
        min_sample=0,
        max_sample=40 * acoustic.BIN_SAMPLES_48K,
    )
    assert snapped // acoustic.BIN_SAMPLES_48K == 10
    assert snapped == 10 * acoustic.BIN_SAMPLES_48K + acoustic.BIN_SAMPLES_48K // 2

    clamped = acoustic.snap_coarticulation_cut(
        -100,
        np.empty(0, dtype=np.float64),
        window_ms=25,
        min_sample=480,
        max_sample=960,
    )
    assert clamped == 480
    with pytest.raises(ValueError):
        acoustic.snap_coarticulation_cut(
            100,
            rms,
            window_ms=-1,
            min_sample=0,
            max_sample=100,
        )


def test_measure_k_weighted_lufs_16k_reference_tone_and_highpass() -> None:
    sample_rate = media.ANALYSIS_SAMPLE_RATE
    timestamps = np.arange(sample_rate * 3, dtype=np.float64) / sample_rate
    tone_1k = 0.1 * np.sqrt(2.0) * np.sin(
        2.0 * np.pi * 1000.0 * timestamps
    )
    lufs_1k = media.measure_k_weighted_lufs_16k(tone_1k)
    assert lufs_1k == pytest.approx(-20.7, abs=1.0)
    assert np.isfinite(lufs_1k)

    tone_30 = 0.1 * np.sqrt(2.0) * np.sin(
        2.0 * np.pi * 30.0 * timestamps
    )
    lufs_30 = media.measure_k_weighted_lufs_16k(tone_30)
    assert lufs_30 <= lufs_1k - 6.0
    assert lufs_30 == pytest.approx(lufs_1k - 9.0, abs=2.0)

    assert (
        media.measure_k_weighted_lufs_16k(np.zeros(sample_rate * 2, dtype=np.float32))
        == -70.0
    )
    short = media.measure_k_weighted_lufs_16k(tone_1k[:1600])
    assert np.isfinite(short)
    assert short > -70.0
    with pytest.raises(ValueError):
        media.measure_k_weighted_lufs_16k(np.zeros((2, 160)))


def test_normalize_audio_linear_mem_silence_and_low_signal() -> None:
    silent, input_lufs, gain_db, output_lufs = media.normalize_audio_linear_mem(
        np.zeros(1600, dtype=np.float32)
    )
    assert silent.dtype == np.float32
    assert np.all(silent == 0.0)
    assert np.all(np.isfinite(silent))
    assert input_lufs == -70.0
    assert gain_db == 0.0
    assert output_lufs == -70.0
    assert all(np.isfinite([input_lufs, gain_db, output_lufs]))

    empty, empty_input, empty_gain, empty_output = (
        media.normalize_audio_linear_mem(np.empty(0, dtype=np.float32))
    )
    assert empty.shape == (0,)
    assert [empty_input, empty_gain, empty_output] == [-70.0, 0.0, -70.0]

    sample_rate = 16000
    timestamps = np.arange(sample_rate, dtype=np.float64) / sample_rate
    low = 0.01 * np.sin(2.0 * np.pi * 1000.0 * timestamps)
    normalized, input_lufs, gain_db, output_lufs = (
        media.normalize_audio_linear_mem(low)
    )
    assert normalized.dtype == np.float32
    assert -44.0 < input_lufs < -42.0
    assert gain_db == 20.0
    assert output_lufs == pytest.approx(input_lufs + gain_db, abs=0.1)
    assert float(np.max(np.abs(normalized))) == pytest.approx(0.1, abs=0.002)

    target_normalized, target_input, target_gain, target_output = (
        media.normalize_audio_linear_mem(low, target_lufs=-30.0)
    )
    assert target_normalized.dtype == np.float32
    assert target_gain == pytest.approx(-30.0 - target_input, abs=0.01)
    assert target_output == pytest.approx(-30.0, abs=0.15)


def test_normalize_audio_linear_mem_soft_limits_peaks_and_lower_clamp() -> None:
    impulses = np.zeros(160 * 100, dtype=np.float64)
    impulses[::160] = 0.2
    normalized, input_lufs, gain_db, output_lufs = (
        media.normalize_audio_linear_mem(impulses)
    )
    assert normalized.dtype == np.float32
    assert gain_db == pytest.approx(
        min(20.0, max(-12.0, -16.0 - input_lufs)),
        abs=0.01,
    )
    assert 17.0 < gain_db < 19.0
    assert float(np.max(np.abs(normalized))) <= 1.0
    assert float(np.max(np.abs(normalized))) > 0.85
    assert all(np.isfinite([input_lufs, gain_db, output_lufs]))

    sample_rate = 16000
    timestamps = np.arange(sample_rate * 3, dtype=np.float64) / sample_rate
    loud = 2.0 * np.sin(2.0 * np.pi * 1000.0 * timestamps)
    normalized_loud, loud_input_lufs, loud_gain_db, loud_output_lufs = (
        media.normalize_audio_linear_mem(loud)
    )
    assert normalized_loud.dtype == np.float32
    assert loud_gain_db == -12.0
    assert loud_input_lufs > 0.0
    assert loud_output_lufs == pytest.approx(
        loud_input_lufs + loud_gain_db,
        abs=0.1,
    )
    assert all(
        np.isfinite([loud_input_lufs, loud_gain_db, loud_output_lufs])
    )


def test_probe_media_detects_vfr_and_handles_zero_frame_rate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"media")
    core_probe = SimpleNamespace(
        path=str(source),
        duration_sec=2.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=60,
        has_audio=True,
        bit_rate=1000,
        video_stream_index=0,
        audio_stream_index=1,
        has_video=True,
    )
    rates = {"r": "30/1", "avg": "24/1"}

    def fake_probe(_source: Path) -> SimpleNamespace:
        return core_probe

    def fake_extras(
        _source: Path, _probe: object
    ) -> tuple[dict[str, object], dict[str, object]]:
        return (
            {
                "r_frame_rate": rates["r"],
                "avg_frame_rate": rates["avg"],
                "start_time": "0.0",
            },
            {"start_time": "0.0"},
        )

    monkeypatch.setattr(media, "_core_probe_media", fake_probe)
    monkeypatch.setattr(media, "_probe_stream_extras", fake_extras)

    vfr = media.probe_media(source)
    assert vfr.is_vfr is True
    assert vfr.r_frame_rate == "30/1"
    assert vfr.avg_frame_rate == "24/1"

    rates.update(r="30000/1001", avg="30000/1001")
    constant = media.probe_media(source)
    assert constant.is_vfr is False
    assert constant.r_frame_rate == "30000/1001"

    rates.update(r="30/1", avg="0/0")
    zero_rate = media.probe_media(source)
    assert zero_rate.is_vfr is False

    rates.update(r="30/1", avg="2997/100")
    near_constant = media.probe_media(source)
    assert near_constant.is_vfr is False


def test_ensure_analysis_assets_cache_hit_miss_force_and_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_wav_16k: Callable[..., Path],
) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"fake media payload")
    work = tmp_path / "work"
    media_info = models.MediaInfo(
        path=str(source.resolve()),
        duration_sec=0.5,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        total_frames=15,
        has_audio=True,
    )
    probe_calls: list[Path] = []
    extract_calls: list[Path] = []

    def fake_probe(path: str | Path) -> models.MediaInfo:
        probe_calls.append(Path(path))
        return media_info

    def fake_extract(
        video_path: str | Path,
        output_path: str | Path,
        *,
        duration_sec: float | None = None,
    ) -> Path:
        del video_path, duration_sec
        extract_calls.append(Path(output_path))
        make_wav_16k(output_path, seconds=0.5, tone_hz=440.0, amplitude=0.01)
        return Path(output_path)

    def forbidden_loudness(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("FFmpeg loudness must not run during analysis")

    monkeypatch.setattr(media, "probe_media", fake_probe)
    monkeypatch.setattr(media, "extract_analysis_wav", fake_extract)
    monkeypatch.setattr(media, "measure_loudness_details", forbidden_loudness)
    load_calls: list[Path] = []
    original_load = media.load_wav_16k_float32

    def tracking_load(path: str | Path) -> np.ndarray:
        load_calls.append(Path(path))
        return original_load(path)

    monkeypatch.setattr(media, "load_wav_16k_float32", tracking_load)

    assets = media.ensure_analysis_assets(source, work)
    assert assets.cached is False
    assert len(probe_calls) == 1
    assert len(extract_calls) == 1
    assert assets.norm_version == media.NORM_VERSION == "v6_mem_kweighted_16lufs"
    assert assets.wav_path == work / "analysis_16k.wav"
    assert assets.rms_path == work / "rms_10ms.npy"
    assert assets.hf_rms_path == work / "hf_rms_10ms.npy"
    for path in (
        assets.wav_path,
        assets.rms_path,
        assets.hf_rms_path,
        assets.analysis_json,
        work / "media.json",
    ):
        assert path.is_file()
        assert path.stat().st_size > 0
    assert [path.name for path in work.iterdir() if path.name.startswith(".")] == []
    assert assets.wav_path not in load_calls
    assert len(load_calls) == 1

    written = media.load_wav_16k_float32(assets.wav_path)
    expected_rms, expected_hf = acoustic.compute_rms_and_hf_10ms(written)
    np.testing.assert_allclose(np.load(assets.rms_path), expected_rms)
    np.testing.assert_allclose(np.load(assets.hf_rms_path), expected_hf)
    saved_media = models.MediaInfo.model_validate_json(
        (work / "media.json").read_text(encoding="utf-8")
    )
    assert saved_media.applied_gain_db == pytest.approx(assets.applied_gain_db)
    payload = json.loads(assets.analysis_json.read_text(encoding="utf-8"))
    assert payload["norm_version"] == media.NORM_VERSION
    assert payload["source_path"] == str(source.resolve())
    assert payload["applied_gain_db"] == pytest.approx(assets.applied_gain_db)

    hit = media.ensure_analysis_assets(source, work)
    assert hit.cached is True
    assert len(probe_calls) == 1
    assert len(extract_calls) == 1
    assert hit.applied_gain_db == pytest.approx(assets.applied_gain_db)

    forced = media.ensure_analysis_assets(source, work, force=True)
    assert forced.cached is False
    assert len(probe_calls) == 2
    assert len(extract_calls) == 2

    stat = source.stat()
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    invalidated = media.ensure_analysis_assets(source, work)
    assert invalidated.cached is False
    assert len(probe_calls) == 3
    assert len(extract_calls) == 3

    payload = json.loads((work / "analysis.json").read_text(encoding="utf-8"))
    payload["norm_version"] = "legacy"
    (work / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")
    invalidated_norm = media.ensure_analysis_assets(source, work)
    assert invalidated_norm.cached is False
    assert len(probe_calls) == 4
    assert len(extract_calls) == 4


def test_ensure_analysis_assets_missing_file_fails_before_temp_files(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing.mp4"
    work = tmp_path / "work_should_not_exist"
    with pytest.raises(media.MediaError):
        media.ensure_analysis_assets(missing, work)
    assert not work.exists()


def test_ffmpeg_timeout_prefers_new_env_and_falls_back_to_legacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_DECUP_FFMPEG_TIMEOUT", raising=False)
    monkeypatch.setenv("VF_CUT_FFMPEG_TIMEOUT", "123")
    assert media._ffmpeg_timeout(0.0) == 123

    monkeypatch.setenv("VF_DECUP_FFMPEG_TIMEOUT", "456")
    assert media._ffmpeg_timeout(0.0) == 456

    monkeypatch.delenv("VF_DECUP_FFMPEG_TIMEOUT")
    monkeypatch.delenv("VF_CUT_FFMPEG_TIMEOUT")
    assert media._ffmpeg_timeout(10.0) == 600
````

## File: tests/test_models.py
````python
from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from vf_decup import models


def _media(
    *,
    fps_num: int = 30,
    fps_den: int = 1,
    total_frames: int = 600,
) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=total_frames * fps_den / fps_num,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=fps_den,
        total_frames=total_frames,
        has_audio=True,
    )


def _segment(
    clip_id: str,
    *,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
    audio_source_in_sample: int | None = None,
    audio_source_out_sample: int | None = None,
    audio_timeline_in_sample: int | None = None,
    audio_timeline_out_sample: int | None = None,
    fps_num: int = 30,
    fps_den: int = 1,
    applied_join_in: models.CutMode = "hard",
) -> models.CutSegment:
    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, fps_num, fps_den)

    src_in = _f(source_in_frame) if audio_source_in_sample is None else audio_source_in_sample
    src_out = (
        _f(source_out_frame) if audio_source_out_sample is None else audio_source_out_sample
    )
    tl_in = _f(timeline_in_frame) if audio_timeline_in_sample is None else audio_timeline_in_sample
    tl_out = (
        _f(timeline_out_frame) if audio_timeline_out_sample is None else audio_timeline_out_sample
    )
    return models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=src_in,
        audio_source_out_sample=src_out,
        audio_timeline_in_sample=tl_in,
        audio_timeline_out_sample=tl_out,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=src_in,
        last_word_end_sample=src_out,
        applied_join_in=applied_join_in,
    )


def _plan(
    segments: list[models.CutSegment],
    *,
    media: models.MediaInfo | None = None,
    total_timeline_samples: int = 0,
    edited_duration_sec: float | None = None,
    spacing: models.SpacingConfig | None = None,
    cut_mode: models.CutMode = "hard",
    version: str = models.PLAN_VERSION,
) -> models.CutPlan:
    active_media = media if media is not None else _media()
    duration = (
        total_timeline_samples / models.SAMPLE_RATE
        if edited_duration_sec is None
        else edited_duration_sec
    )
    return models.CutPlan(
        version=version,
        source_path=active_media.path,
        media=active_media,
        aggressiveness="tight",
        spacing=spacing if spacing is not None else models.resolve_spacing("tight"),
        cut_mode=cut_mode,
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_timeline_samples,
        edited_duration_sec=duration,
    )


def _two_segment_plan() -> models.CutPlan:
    first = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=150,
        timeline_in_frame=0,
        timeline_out_frame=150,
    )
    second = _segment(
        "s2",
        source_in_frame=200,
        source_out_frame=300,
        timeline_in_frame=150,
        timeline_out_frame=300,
    )
    return _plan([first, second], total_timeline_samples=480_000)


def test_constants_match_v6_contract() -> None:
    assert models.SAMPLE_RATE == 48000
    assert models.ANALYSIS_SAMPLE_RATE == 16000
    assert models.MIN_SEGMENT_MS == 120
    assert models.PLAN_VERSION == "0.5"
    assert models.SUPPORTED_PLAN_VERSIONS == frozenset({"0.5", "6.0"})


@pytest.mark.parametrize(
    ("fps_num", "fps_den", "frame", "expected_sample", "rounded_frame"),
    [
        (30000, 1001, 1, 1602, 1),
        (30000, 1001, 2, 3203, 2),
        (30000, 1001, 30000, 48_048_000, 30000),
        (30, 1, 1, 1600, 1),
        (30, 1, 30, 48_000, 30),
        (60, 1, 1, 800, 1),
        (60, 1, 60, 48_000, 60),
    ],
)
def test_frame_sample_rounding_for_2997_30_and_60_fps(
    fps_num: int,
    fps_den: int,
    frame: int,
    expected_sample: int,
    rounded_frame: int,
) -> None:
    sample = models.frame_to_sample(frame, fps_num, fps_den)
    assert sample == expected_sample
    assert models.sample_to_frame(sample, fps_num, fps_den) == rounded_frame


def test_half_up_rounding_exact_ties() -> None:
    assert models.frame_to_sample(1, 32000, 1) == 2
    assert models.sample_to_frame(1, 1, 1, sample_rate=2) == 1
    assert models.seconds_to_samples(0.5, sample_rate=1) == 1
    assert models.seconds_to_samples(0.0005, sample_rate=1000) == 1


def test_seconds_and_samples_conversions() -> None:
    assert models.seconds_to_samples(1.5) == 72_000
    assert models.samples_to_seconds(24_000) == 0.5
    assert models.frame_to_sample(0, 30, 1) == 0
    assert models.sample_to_frame(0, 30, 1) == 0
    assert models.seconds_to_samples(0.0) == 0
    assert models.samples_to_seconds(0) == 0.0


@pytest.mark.parametrize(
    "call",
    [
        lambda: models.frame_to_sample(-1, 30, 1),
        lambda: models.frame_to_sample(1, 0, 1),
        lambda: models.frame_to_sample(1, 30, 0),
        lambda: models.frame_to_sample(1, 30, 1, sample_rate=0),
        lambda: models.sample_to_frame(-1, 30, 1),
        lambda: models.sample_to_frame(1, 0, 1),
        lambda: models.sample_to_frame(1, 30, 0),
        lambda: models.sample_to_frame(1, 30, 1, sample_rate=0),
        lambda: models.seconds_to_samples(-0.1),
        lambda: models.seconds_to_samples(math.nan),
        lambda: models.seconds_to_samples(math.inf),
        lambda: models.seconds_to_samples(1.0, sample_rate=0),
        lambda: models.samples_to_seconds(-1),
        lambda: models.samples_to_seconds(1, sample_rate=0),
    ],
)
def test_conversion_helpers_fail_closed(call: Callable[[], object]) -> None:
    with pytest.raises(ValueError):
        call()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "tight",
            {
                "word_gap_ms": 35,
                "sentence_gap_ms": 95,
                "min_cut_silence_ms": 160,
                "edge_guard_ms": 15,
                "crossfade_ms": 6,
            },
        ),
        (
            "balanced",
            {
                "word_gap_ms": 70,
                "sentence_gap_ms": 170,
                "min_cut_silence_ms": 260,
                "edge_guard_ms": 18,
                "crossfade_ms": 10,
            },
        ),
        (
            "relaxed",
            {
                "word_gap_ms": 130,
                "sentence_gap_ms": 280,
                "min_cut_silence_ms": 400,
                "edge_guard_ms": 20,
                "crossfade_ms": 15,
            },
        ),
    ],
)
def test_spacing_presets_exact(name: models.Aggressiveness, expected: dict[str, int]) -> None:
    preset = models.SPACING_PRESETS[name]
    assert preset.model_dump() == expected
    assert models.resolve_spacing(name) == preset


def test_spacing_config_is_frozen_and_forbids_extra() -> None:
    spacing = models.resolve_spacing("tight")
    with pytest.raises(ValidationError):
        spacing.word_gap_ms = 10  # type: ignore[misc]
    with pytest.raises(ValidationError):
        models.SpacingConfig(
            word_gap_ms=35,
            sentence_gap_ms=95,
            min_cut_silence_ms=160,
            unknown=1,
        )
    with pytest.raises(ValidationError):
        models.SpacingConfig(
            word_gap_ms=35,
            sentence_gap_ms=95,
            min_cut_silence_ms=160,
            edge_guard_ms=61,
        )


def test_resolve_spacing_direct_overrides() -> None:
    resolved = models.resolve_spacing(
        "balanced",
        word_gap_ms=50,
        sentence_gap_ms=150,
        min_cut_silence_ms=220,
        edge_guard_ms=25,
        crossfade_ms=12,
    )
    assert resolved == models.SpacingConfig(
        word_gap_ms=50,
        sentence_gap_ms=150,
        min_cut_silence_ms=220,
        edge_guard_ms=25,
        crossfade_ms=12,
    )


def test_resolve_spacing_direct_overrides_prevail_over_legacy() -> None:
    resolved = models.resolve_spacing(
        "tight",
        word_gap_ms=45,
        min_cut_silence_ms=190,
        edge_guard_ms=22,
        max_pause_ms=500,
        min_silence_ms=999,
        pad_before_ms=60,
        pad_after_ms=60,
    )
    assert resolved.word_gap_ms == 45
    assert resolved.sentence_gap_ms == 95
    assert resolved.min_cut_silence_ms == 190
    assert resolved.edge_guard_ms == 22
    assert resolved.crossfade_ms == 6


def test_resolve_spacing_legacy_mapping() -> None:
    assert models.resolve_spacing("tight", max_pause_ms=60) == models.SpacingConfig(
        word_gap_ms=60,
        sentence_gap_ms=95,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        crossfade_ms=6,
    )
    assert models.resolve_spacing("tight", max_pause_ms=150) == models.SpacingConfig(
        word_gap_ms=150,
        sentence_gap_ms=150,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        crossfade_ms=6,
    )
    assert models.resolve_spacing("balanced", max_pause_ms=120).sentence_gap_ms == 170
    assert models.resolve_spacing("tight", min_silence_ms=300).min_cut_silence_ms == 300
    assert models.resolve_spacing(
        "tight", pad_before_ms=40, pad_after_ms=25
    ).edge_guard_ms == 25
    assert models.resolve_spacing(
        "tight", pad_before_ms=100, pad_after_ms=100
    ).edge_guard_ms == 60
    assert models.resolve_spacing("tight", pad_before_ms=2).edge_guard_ms == 5
    assert models.resolve_spacing("tight", pad_after_ms=0).edge_guard_ms == 15


def test_resolve_spacing_explicit_conflict_raises_and_missing_sentence_clamps() -> None:
    with pytest.raises(ValueError, match="sentence_gap_ms"):
        models.resolve_spacing("tight", word_gap_ms=120, sentence_gap_ms=100)
    with pytest.raises(ValueError, match="sentence_gap_ms"):
        models.resolve_spacing("tight", sentence_gap_ms=20)
    assert models.resolve_spacing("tight", word_gap_ms=200).sentence_gap_ms == 200
    assert models.resolve_spacing("tight", max_pause_ms=150).sentence_gap_ms == 150
    with pytest.raises(ValueError, match="unknown aggressiveness"):
        models.resolve_spacing("bogus")  # type: ignore[arg-type]


def test_word_graph_contract(make_word_graph: Callable[..., models.WordGraph]) -> None:
    node = models.WordNode(
        word_id=0,
        clip_id=1,
        index_in_clip=0,
        text="teste",
        norm_text="teste",
        phonetic_start_sample=0,
        phonetic_end_sample=1600,
        acoustic_start_sample=0,
        acoustic_end_sample=1600,
    )
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=1600,
        text="teste",
    )
    graph = make_word_graph(
        [node],
        clips=[clip],
        duration_samples=4800,
        noise_floor_db=-55.0,
        hf_noise_floor_db=-65.0,
    )
    assert graph.version == "0.5"
    assert graph.sample_rate == models.SAMPLE_RATE
    assert graph.words[0].norm_text == "teste"
    assert graph.clips[0].clip_id == 1
    with pytest.raises(ValidationError):
        models.WordGraph.model_validate(graph.model_dump() | {"extra": True})
    with pytest.raises(ValidationError):
        models.WordGraph.model_validate(graph.model_dump() | {"duration_samples": -1})


def test_word_node_validators_and_bounds() -> None:
    valid = models.WordNode(
        word_id=0,
        clip_id=1,
        index_in_clip=0,
        text="Olá,",
        norm_text="ola",
        phonetic_start_sample=100,
        phonetic_end_sample=200,
        acoustic_start_sample=80,
        acoustic_end_sample=240,
        asr_prob=0.9,
        align_score=0.8,
        flags=["FILLER"],
    )
    assert valid.align_source == "mms"
    assert valid.dropped is False

    with pytest.raises(ValidationError):
        models.WordNode.model_validate(
            valid.model_dump() | {"phonetic_end_sample": 100}
        )
    with pytest.raises(ValidationError):
        models.WordNode.model_validate(
            valid.model_dump() | {"acoustic_end_sample": 80}
        )
    with pytest.raises(ValidationError):
        models.WordNode.model_validate(valid.model_dump() | {"align_score": 1.1})
    with pytest.raises(ValidationError):
        models.WordNode.model_validate(valid.model_dump() | {"extra_field": 1})


def test_clip_trim_excision_and_discard_range_validators() -> None:
    with pytest.raises(ValidationError):
        models.ClipTrim(clip_id=1)
    with pytest.raises(ValidationError):
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=4,
            trim_end_before_word_index=4,
        )
    trim = models.ClipTrim(
        clip_id=1,
        excise_ranges=[models.ClipExcision(start_word_index=1, end_before_word_index=3)],
    )
    assert trim.excise_ranges[0].force is True
    with pytest.raises(ValidationError):
        models.ClipExcision(start_word_index=2, end_before_word_index=2)

    with pytest.raises(ValidationError):
        models.DiscardRange()
    with pytest.raises(ValidationError):
        models.DiscardRange(start_sec=2.0, end_sec=2.0)
    with pytest.raises(ValidationError):
        models.DiscardRange(start_sample=200, end_sample=100)
    by_samples = models.DiscardRange(start_sample=100, end_sample=200)
    assert by_samples.to_samples() == (100, 200)
    by_seconds = models.DiscardRange(start_sec=0.5, end_sec=1.0)
    assert by_seconds.to_samples() == (24_000, 48_000)


def test_cut_plan_valid_chain_and_empty_plan() -> None:
    plan = _two_segment_plan()
    assert plan.version == "0.5"
    assert plan.spacing == models.resolve_spacing("tight")
    assert len(plan.segments) == 2

    empty = _plan([], total_timeline_samples=0)
    assert empty.segments == []
    with pytest.raises(ValidationError, match="empty plan"):
        _plan([], total_timeline_samples=100)
    legacy = _plan([], version="6.0")
    assert legacy.version == "6.0"
    with pytest.raises(ValidationError, match="unsupported cut plan version"):
        _plan([], version="5.5")


def test_cut_plan_micro_slip_subframe_preserves_lipsync_and_continuity() -> None:
    media = _media(fps_num=30000, fps_den=1001, total_frames=300)
    slip = 12

    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, 30000, 1001)

    assert _f(200) - _f(150) != 0
    first = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=150,
        timeline_in_frame=0,
        timeline_out_frame=150,
        audio_source_in_sample=0,
        audio_source_out_sample=_f(150) + slip,
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=_f(150) + slip,
        fps_num=30000,
        fps_den=1001,
    )
    second = _segment(
        "s2",
        source_in_frame=200,
        source_out_frame=250,
        timeline_in_frame=150,
        timeline_out_frame=200,
        audio_source_in_sample=_f(200) + slip,
        audio_source_out_sample=_f(250),
        audio_timeline_in_sample=_f(150) + slip,
        audio_timeline_out_sample=_f(200),
        fps_num=30000,
        fps_den=1001,
    )
    assert second.audio_source_in_sample != models.frame_to_sample(200, 30000, 1001)
    plan = _plan(
        [first, second],
        media=media,
        total_timeline_samples=_f(200),
    )
    assert plan.segments[1].audio_source_in_sample == _f(200) + slip


def test_cut_plan_rejects_lipsync_drift_and_timeline_discontinuity() -> None:
    plan = _two_segment_plan()
    first, second = plan.segments

    drifted_second = second.model_copy(update={"audio_timeline_in_sample": 240_001})
    drifted_first = first.model_copy(update={"audio_timeline_out_sample": 240_001})
    with pytest.raises(ValidationError, match="lip-sync drift"):
        _plan([drifted_first, drifted_second], total_timeline_samples=480_000)

    video_gap_first = first.model_copy(update={"timeline_out_frame": 151})
    with pytest.raises(ValidationError, match="video timeline gap/overlap"):
        _plan([video_gap_first, second], total_timeline_samples=480_000)

    audio_gap_first = first.model_copy(update={"audio_timeline_out_sample": 240_012})
    with pytest.raises(ValidationError, match="audio timeline gap/overlap"):
        _plan([audio_gap_first, second], total_timeline_samples=480_000)

    with pytest.raises(ValidationError, match="total_timeline_samples"):
        _plan([first, second], total_timeline_samples=479_999)


def test_cut_plan_rejects_mismatched_edited_duration_and_join_rules() -> None:
    plan = _two_segment_plan()
    with pytest.raises(ValidationError, match="edited_duration_sec"):
        _plan(
            plan.segments,
            total_timeline_samples=480_000,
            edited_duration_sec=10.5,
        )
    joined = plan.segments[1].model_copy(update={"applied_join_in": "j_cut"})
    with pytest.raises(ValidationError, match="hard cut plan"):
        _plan([plan.segments[0], joined], total_timeline_samples=480_000)
    with pytest.raises(ValidationError, match="first segment"):
        _plan(
            [plan.segments[0].model_copy(update={"applied_join_in": "l_cut"}), plan.segments[1]],
            total_timeline_samples=480_000,
            cut_mode="l_cut",
        )


def test_media_info_vfr_fields_default_and_explicit() -> None:
    media = _media()
    assert media.is_vfr is False
    assert media.r_frame_rate == ""
    assert media.avg_frame_rate == ""

    vfr = models.MediaInfo.model_validate(
        media.model_dump()
        | {
            "is_vfr": True,
            "r_frame_rate": "30000/1001",
            "avg_frame_rate": "2997/100",
        }
    )
    assert vfr.is_vfr is True
    assert vfr.r_frame_rate == "30000/1001"
    assert vfr.avg_frame_rate == "2997/100"
    with pytest.raises(ValidationError):
        models.MediaInfo.model_validate(media.model_dump() | {"extra_vfr": True})


def test_cut_segment_audio_trim_fields_default_and_negative_rejected() -> None:
    segment = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=30,
    )
    assert segment.audio_trim_in_ms == 0.0
    assert segment.audio_trim_out_ms == 0.0

    trimmed = models.CutSegment.model_validate(
        segment.model_dump() | {"audio_trim_in_ms": 4.25, "audio_trim_out_ms": 6.5}
    )
    assert trimmed.audio_trim_in_ms == 4.25
    assert trimmed.audio_trim_out_ms == 6.5
    with pytest.raises(ValidationError):
        models.CutSegment.model_validate(
            segment.model_dump() | {"audio_trim_in_ms": -0.1}
        )
    with pytest.raises(ValidationError):
        models.CutSegment.model_validate(
            segment.model_dump() | {"audio_trim_out_ms": -0.1}
        )


@pytest.mark.parametrize("name", ["tight", "balanced", "relaxed"])
def test_cut_plan_profile_alias_matches_spacing(name: models.Aggressiveness) -> None:
    spacing = models.resolve_spacing(name)
    plan = _plan([], total_timeline_samples=0, spacing=spacing)
    profile = plan.profile
    assert profile.min_silence_ms == spacing.min_cut_silence_ms
    assert profile.max_pause_ms == spacing.word_gap_ms
    assert profile.pad_before_ms >= 30
    assert profile.pad_after_ms >= 50
    assert profile.crossfade_ms == spacing.crossfade_ms
    assert "profile" not in plan.model_dump()


def test_shared_fixtures_build_valid_objects(
    synthetic_media: models.MediaInfo,
    make_word_graph: Callable[..., models.WordGraph],
    make_wav_16k: Callable[..., Path],
) -> None:
    assert synthetic_media.has_audio is True
    graph = make_word_graph()
    assert graph.version == "0.5"
    assert graph.duration_samples == models.SAMPLE_RATE
    wav_path = make_wav_16k(seconds=0.1)
    assert wav_path.is_file()

def test_cut_segment_force_fade_fields_default_and_explicit() -> None:
    segment = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=30,
    )
    assert segment.force_fade_in is False
    assert segment.force_fade_out is False

    flagged = models.CutSegment.model_validate(
        segment.model_dump()
        | {"force_fade_in": True, "force_fade_out": True}
    )
    assert flagged.force_fade_in is True
    assert flagged.force_fade_out is True
    assert flagged.model_dump()["force_fade_in"] is True
    assert flagged.model_dump()["force_fade_out"] is True


def test_cut_plan_dropped_word_ids_default_and_explicit() -> None:
    plan = _two_segment_plan()
    assert plan.dropped_word_ids == []
    explicit = models.CutPlan.model_validate(
        plan.model_dump() | {"dropped_word_ids": [2, 5, 9]}
    )
    assert explicit.dropped_word_ids == [2, 5, 9]
    assert explicit.segments == plan.segments
    with pytest.raises(ValidationError):
        models.CutPlan.model_validate(
            plan.model_dump() | {"dropped_word_ids": [1], "unknown": True}
        )
````

## File: tests/test_verify_nle.py
````python
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from vf_core.envelope import BaseTimeline

from vf_decup import models, nle, planner, verify


def _media(
    tmp_path: Path,
    *,
    total_frames: int = 1800,
    fps_num: int = 30,
    fps_den: int = 1,
) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"vf_decup verify/nle fixture")
    duration_sec = total_frames * fps_den / fps_num
    return models.MediaInfo(
        path=str(source),
        duration_sec=duration_sec,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=fps_den,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=total_frames,
        has_audio=True,
        audio_duration_samples=models.seconds_to_samples(duration_sec),
    )


def _segment(
    clip_id: str,
    *,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
    fps_num: int,
    fps_den: int,
    audio_offset_in: int = 0,
    audio_offset_out: int = 0,
    fade_in_samples: int = 0,
    fade_out_samples: int = 0,
    applied_join_in: str = "hard",
    force_fade_in: bool = False,
    force_fade_out: bool = False,
) -> models.CutSegment:
    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, fps_num, fps_den)

    source_in = _f(source_in_frame)
    source_out = _f(source_out_frame)
    timeline_in = _f(timeline_in_frame)
    timeline_out = _f(timeline_out_frame)
    return models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=max(0, source_in + audio_offset_in),
        audio_source_out_sample=max(1, source_out + audio_offset_out),
        audio_timeline_in_sample=max(0, timeline_in + audio_offset_in),
        audio_timeline_out_sample=max(1, timeline_out + audio_offset_out),
        fade_in_samples=fade_in_samples,
        fade_out_samples=fade_out_samples,
        first_word_start_sample=source_in,
        last_word_end_sample=source_out,
        applied_join_in=applied_join_in,  # type: ignore[arg-type]
        force_fade_in=force_fade_in,
        force_fade_out=force_fade_out,
    )


def _make_plan(
    tmp_path: Path,
    ranges: list[tuple[int, int]],
    *,
    cut_mode: str = "hard",
    total_frames: int = 1800,
    risky_cuts: list[models.RiskyCut] | None = None,
    applied_trims: list[models.ClipTrim] | None = None,
    dropped_clip_ids: list[int] | None = None,
    spacing: models.SpacingConfig | None = None,
    join_offset_samples: int = 0,
    fades: tuple[int, int] = (0, 0),
    force_fades: dict[int, tuple[bool, bool]] | None = None,
) -> models.CutPlan:
    media = _media(tmp_path, total_frames=total_frames)
    fps_num = media.fps_num
    fps_den = media.fps_den
    segments: list[models.CutSegment] = []
    cursor = 0
    for index, (source_in, source_out) in enumerate(ranges):
        duration = source_out - source_in
        timeline_in = cursor
        timeline_out = timeline_in + duration
        cursor = timeline_out
        join = "hard"
        offset_in = 0
        offset_out = 0
        if index == 1 and join_offset_samples and cut_mode in {"j_cut", "l_cut"}:
            join = cut_mode
            offset_in = join_offset_samples
            segments_prev = segments[-1]
            segments_prev.audio_source_out_sample += join_offset_samples
            segments_prev.audio_timeline_out_sample += join_offset_samples
        elif index == 1 and join_offset_samples and cut_mode == "micro_slip":
            offset_in = join_offset_samples
            segments_prev = segments[-1]
            segments_prev.audio_source_out_sample += join_offset_samples
            segments_prev.audio_timeline_out_sample += join_offset_samples
        fade_in, fade_out = fades if index == 0 else (0, fades[1])
        force_in, force_out = (force_fades or {}).get(index, (False, False))
        segments.append(
            _segment(
                f"s{index + 1}",
                source_in_frame=source_in,
                source_out_frame=source_out,
                timeline_in_frame=timeline_in,
                timeline_out_frame=timeline_out,
                fps_num=fps_num,
                fps_den=fps_den,
                audio_offset_in=offset_in,
                audio_offset_out=offset_out,
                fade_in_samples=fade_in,
                fade_out_samples=fade_out,
                applied_join_in=join,
                force_fade_in=force_in,
                force_fade_out=force_out,
            )
        )
    total_samples = models.frame_to_sample(
        segments[-1].timeline_out_frame,
        fps_num,
        fps_den,
    )
    mode: models.CutMode = (
        cut_mode if cut_mode in {"hard", "j_cut", "l_cut"} else "hard"
    )
    return models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=spacing or models.resolve_spacing("tight"),
        cut_mode=mode,
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_samples,
        edited_duration_sec=total_samples / models.SAMPLE_RATE,
        risky_cuts=risky_cuts or [],
        applied_trims=applied_trims or [],
        dropped_clip_ids=dropped_clip_ids or [],
    )


def _empty_graph(plan: models.CutPlan) -> models.WordGraph:
    return models.WordGraph(
        duration_samples=plan.media.duration_samples,
        words=[],
        clips=[],
    )


def _risky_cut(edit_sec: float, *, clip_id: str = "s2") -> models.RiskyCut:
    return models.RiskyCut(
        clip_id=clip_id,
        edge="start",
        edit_sec=edit_sec,
        source_sec=edit_sec + 10.0,
        edge_db=-10.0,
        margin_above_floor_db=25.0,
        nearby_word="teste",
    )


class _FakeVerifyModel:
    def __init__(self) -> None:
        self.calls: list[np.ndarray] = []

    def transcribe(
        self,
        audio: np.ndarray,
        **_kwargs: object,
    ) -> tuple[list[SimpleNamespace], SimpleNamespace]:
        self.calls.append(np.asarray(audio))
        words = [
            SimpleNamespace(word="casa", start=0.05, end=0.15, probability=0.9),
            SimpleNamespace(word="casa", start=0.20, end=0.30, probability=0.9),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=0.4,
            text="casa casa",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(language="pt", language_probability=0.9)
        return [segment], info


def test_compute_plan_signature_depends_on_version_and_segment_fields(
    tmp_path: Path,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300), (600, 900)])
    signature = verify.compute_plan_signature(plan)
    assert signature == verify.compute_plan_signature(plan)
    changed_segment = plan.segments[0].model_copy(update={"fade_in_samples": 12})
    changed = plan.model_copy(update={"segments": [changed_segment, plan.segments[1]]})
    assert verify.compute_plan_signature(changed) != signature
    forced_segment = plan.segments[0].model_copy(
        update={"force_fade_out": True}
    )
    forced = plan.model_copy(
        update={"segments": [forced_segment, plan.segments[1]]}
    )
    assert verify.compute_plan_signature(forced) != signature
    faded_segment = plan.segments[0].model_copy(
        update={"fade_out_samples": 960}
    )
    faded = plan.model_copy(
        update={"segments": [faded_segment, plan.segments[1]]}
    )
    assert verify.compute_plan_signature(faded) != signature
    assert plan.version == "0.5"
    versioned = plan.model_copy(update={"version": "6.0"})
    assert verify.compute_plan_signature(versioned) != signature
    other_version = plan.model_copy(update={"version": "7.0"})
    assert verify.compute_plan_signature(other_version) != signature


def test_detect_dead_silences_finds_continuous_silence() -> None:
    sample_rate = verify.VERIFY_SAMPLE_RATE
    times = np.arange(int(0.5 * sample_rate), dtype=np.float64) / sample_rate
    tone = (0.2 * np.sin(2.0 * np.pi * 1000.0 * times)).astype(np.float32)
    silence = np.zeros(int(0.8 * sample_rate), dtype=np.float32)
    audio = np.concatenate([tone, silence, tone])
    dead = verify.detect_dead_silences(
        audio,
        noise_floor_db=-60.0,
        hf_floor_db=-70.0,
        max_allowed_silence_ms=750,
    )
    assert len(dead) == 1
    assert dead[0]["duration_sec"] == pytest.approx(0.8, abs=0.02)
    assert dead[0]["edit_sec"] == pytest.approx(0.5, abs=0.02)
    assert (
        verify.detect_dead_silences(
            audio,
            noise_floor_db=-60.0,
            hf_floor_db=-70.0,
            max_allowed_silence_ms=1000,
        )
        == []
    )
    assert (
        verify.detect_dead_silences(
            np.zeros(100, dtype=np.float32),
            noise_floor_db=-60.0,
            hf_floor_db=-70.0,
            max_allowed_silence_ms=100,
        )
        == []
    )


def test_render_edited_audio_16k_returns_seam_map_and_linear_fades(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        fades=(0, 480),
        risky_cuts=[_risky_cut(10.0)],
    )
    audio = np.ones(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    rendered, seams = verify.render_edited_audio_16k(plan, audio)
    assert rendered.dtype == np.float32
    assert rendered.size == verify.VERIFY_SAMPLE_RATE * 20
    assert len(seams) == 1
    seam = seams[0]
    assert set(seam) == {
        "seam_edit_sec",
        "left_clip_id",
        "right_clip_id",
        "risky",
    }
    assert seam["seam_edit_sec"] == pytest.approx(10.0, abs=0.01)
    assert seam["left_clip_id"] == "s1"
    assert seam["right_clip_id"] == "s2"
    assert seam["risky"] is True
    assert rendered[verify.VERIFY_SAMPLE_RATE * 10 - 1] == pytest.approx(0.0, abs=0.02)


def test_render_edited_audio_16k_marks_forced_edge_seam_risky(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        force_fades={0: (False, True)},
    )
    sample_rate = verify.VERIFY_SAMPLE_RATE
    audio = np.ones(sample_rate * 30, dtype=np.float32)
    rendered, seams = verify.render_edited_audio_16k(plan, audio)
    assert rendered.size == sample_rate * 20
    assert len(seams) == 1
    assert seams[0]["seam_edit_sec"] == pytest.approx(10.0, abs=0.001)
    assert seams[0]["risky"] is True


def test_run_read_only_verify_surgical_windows_cache_and_force(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        risky_cuts=[_risky_cut(10.0)],
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    fake_model = _FakeVerifyModel()
    factory_calls: list[tuple[str, str]] = []

    def factory(
        _model_size: str,
        *,
        device: str,
        compute_type: str,
    ) -> _FakeVerifyModel:
        factory_calls.append((device, compute_type))
        return fake_model

    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=factory,
    )
    assert len(factory_calls) == 1
    assert len(fake_model.calls) == 1
    assert fake_model.calls[0].size <= int(3.0 * verify.VERIFY_SAMPLE_RATE)
    assert summary.heard_repetitions_count >= 1
    assert summary.plan_signature == verify.compute_plan_signature(plan)
    assert summary.incremental_chunks_transcribed == 1
    report_path = tmp_path / "verify_report.json"
    script_path = tmp_path / "verify_script.md"
    assert report_path.is_file()
    assert script_path.is_file()
    assert "## Emendas para Conferência" in script_path.read_text(encoding="utf-8")
    assert report_path.read_text(encoding="utf-8").strip().startswith("{")

    cached = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("cache hit must not build the model")
        ),
    )
    assert cached.plan_signature == summary.plan_signature
    assert cached.heard_repetitions_count == summary.heard_repetitions_count

    forced_model = _FakeVerifyModel()
    forced_calls: list[str] = []

    def forced_factory(
        _model_size: str,
        *,
        device: str,
        compute_type: str,
    ) -> _FakeVerifyModel:
        del device, compute_type
        forced_calls.append("called")
        return forced_model

    forced = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        force_verify=True,
        model_factory=forced_factory,
    )
    assert forced_calls == ["called"]
    assert len(forced_model.calls) == 1
    assert forced.plan_signature == summary.plan_signature


def test_run_read_only_verify_no_risky_seams_skips_asr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300), (600, 900)])
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    unloaded: list[str] = []
    monkeypatch.setattr(
        verify.asr,
        "unload_asr_models",
        lambda: unloaded.append("unloaded"),
    )

    def factory(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("ASR must not run when no seam is risky")

    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=factory,
    )
    assert summary.heard_repetitions_count == 0
    assert summary.incremental_chunks_transcribed == 0
    assert unloaded == ["unloaded"]
    assert (tmp_path / "verify_report.json").is_file()
    assert (tmp_path / "verify_script.md").is_file()


def test_run_read_only_verify_selects_forced_fade_seam_window(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        force_fades={0: (False, True)},
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    model = _FakeVerifyModel()
    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=lambda _size, *, device, compute_type: model,
    )
    assert summary.incremental_chunks_transcribed == 1
    assert len(model.calls) == 1
    assert model.calls[0].size == pytest.approx(
        3.0 * verify.VERIFY_SAMPLE_RATE,
        abs=1,
    )


def test_run_read_only_verify_merges_nearby_windows_and_full_verify(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 60), (120, 180), (240, 300)],
        total_frames=900,
        risky_cuts=[_risky_cut(2.0, clip_id="s2"), _risky_cut(4.0, clip_id="s3")],
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 20, dtype=np.float32)
    merged_model = _FakeVerifyModel()

    verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path / "merged",
        model_factory=lambda _size, *, device, compute_type: merged_model,
    )
    assert len(merged_model.calls) == 1
    assert merged_model.calls[0].size == int(5.0 * verify.VERIFY_SAMPLE_RATE)

    full_model = _FakeVerifyModel()
    verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path / "full",
        full_verify=True,
        model_factory=lambda _size, *, device, compute_type: full_model,
    )
    assert len(full_model.calls) == 1
    assert full_model.calls[0].size == int(6.0 * verify.VERIFY_SAMPLE_RATE)


def test_run_read_only_verify_marks_only_trimmed_seam_window(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 60), (120, 180), (240, 300)],
        total_frames=900,
        applied_trims=[
            models.ClipTrim(clip_id=0, trim_start_at_word_index=1)
        ],
    )
    dropped = models.WordNode(
        word_id=1,
        clip_id=1,
        index_in_clip=1,
        text="excised",
        norm_text="excised",
        phonetic_start_sample=336000,
        phonetic_end_sample=345600,
        acoustic_start_sample=336000,
        acoustic_end_sample=345600,
        dropped=True,
        drop_reason="trim",
    )
    graph = models.WordGraph(
        duration_samples=plan.media.duration_samples,
        words=[dropped],
        clips=[],
    )
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 20, dtype=np.float32)
    model = _FakeVerifyModel()
    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=lambda _size, *, device, compute_type: model,
    )
    assert summary.incremental_chunks_transcribed == 1
    assert len(model.calls) == 1
    assert model.calls[0].size == pytest.approx(3.0 * verify.VERIFY_SAMPLE_RATE, abs=1)


def test_run_read_only_verify_full_verify_splits_25s_chunks(
    tmp_path: Path,
) -> None:
    plan = _make_plan(tmp_path, [(0, 1800)], total_frames=1800)
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 60, dtype=np.float32)
    model = _FakeVerifyModel()
    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        full_verify=True,
        model_factory=lambda _size, *, device, compute_type: model,
    )
    sample_rate = verify.VERIFY_SAMPLE_RATE
    assert [call.size for call in model.calls] == [
        25 * sample_rate,
        25 * sample_rate,
        10 * sample_rate,
    ]
    assert summary.incremental_chunks_transcribed == 3


def test_nle_selective_fades_apply_only_force_flags_and_xml_is_clean(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        fades=(480, 480),
        force_fades={0: (True, True)},
    )
    spec = nle.build_kdenlive_spec(plan)
    audio_track = next(track for track in spec.tracks if track.kind == "audio")
    assert [clip.fade_in_frames for clip in audio_track.clips] == [1, 0]
    assert [clip.fade_out_frames for clip in audio_track.clips] == [1, 0]
    output = tmp_path / "selective.kdenlive"
    nle.write_kdenlive(plan, output)
    validation = nle.validate_nle_file(output, expected_clips=2)
    assert validation.ok is True
    root = ET.parse(output).getroot()
    entries = nle._kdenlive_track_entries(root, audio=True)
    assert len(entries) == 2
    for entry in entries:
        for filter_element in entry.findall("filter"):
            kdenlive_id = filter_element.find("property[@name='kdenlive_id']")
            assert kdenlive_id is None or kdenlive_id.text != "volume"
    timeline = nle.build_base_timeline(plan)
    BaseTimeline.model_validate(timeline.model_dump())


def test_nle_selective_fades_clamp_short_clips(tmp_path: Path) -> None:
    one_frame_dir = tmp_path / "one_frame"
    one_frame_dir.mkdir()
    one_frame = _make_plan(
        one_frame_dir,
        [(0, 1)],
        total_frames=30,
        fades=(48000, 48000),
        force_fades={0: (True, True)},
    )
    one_spec = nle.build_kdenlive_spec(one_frame)
    one_audio = next(track for track in one_spec.tracks if track.kind == "audio")
    assert one_audio.clips[0].fade_in_frames == 0
    assert one_audio.clips[0].fade_out_frames == 0
    one_output = one_frame_dir / "one.kdenlive"
    nle.write_kdenlive(one_frame, one_output)
    nle.validate_nle_file(one_output, expected_clips=1)

    two_frames_dir = tmp_path / "two_frames"
    two_frames_dir.mkdir()
    two_frames = _make_plan(
        two_frames_dir,
        [(0, 2)],
        total_frames=30,
        fades=(48000, 48000),
        force_fades={0: (True, True)},
    )
    two_spec = nle.build_kdenlive_spec(two_frames)
    two_audio = next(track for track in two_spec.tracks if track.kind == "audio")
    clip = two_audio.clips[0]
    assert clip.fade_in_frames + clip.fade_out_frames <= max(
        0,
        clip.duration_frames - 1,
    )
    two_output = two_frames_dir / "two.kdenlive"
    nle.write_kdenlive(two_frames, two_output)
    nle.validate_nle_file(two_output, expected_clips=1)


def test_nle_export_validation_hard_j_cut_and_l_cut(tmp_path: Path) -> None:
    for mode in ("hard", "j_cut", "l_cut"):
        mode_dir = tmp_path / mode
        mode_dir.mkdir()
        offset = 0 if mode == "hard" else 14400
        plan = _make_plan(
            mode_dir,
            [(0, 300), (600, 900)],
            cut_mode=mode,
            join_offset_samples=offset,
        )
        spec = nle.build_kdenlive_spec(plan)
        assert len(spec.tracks) == 2
        timeline = nle.build_base_timeline(plan)
        assert isinstance(timeline, BaseTimeline)
        BaseTimeline.model_validate(timeline.model_dump())
        output = mode_dir / f"{mode}.kdenlive"
        written = nle.write_kdenlive(plan, output)
        assert written == output
        assert output.is_file()
        validation = nle.validate_nle_file(
            output,
            expected_clips=len(plan.segments),
            expect_audio_offset=(mode != "hard"),
        )
        assert validation.ok is True
        assert validation.kind == "kdenlive"
        assert validation.video_clips == len(plan.segments)
        assert validation.audio_clips == len(plan.segments)
        assert validation.audio_offset_detected is (mode != "hard")


def test_nle_short_segments_and_subframe_slip_have_no_overlap(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path / "tight",
        [(0, 1), (1, 2)],
        cut_mode="micro_slip",
        join_offset_samples=12,
        fades=(48000, 48000),
    )
    spec = nle.build_kdenlive_spec(plan)
    audio_track = next(track for track in spec.tracks if track.kind == "audio")
    previous_end = -1
    for clip in audio_track.clips:
        assert clip.duration_frames > 0
        if previous_end >= 0:
            assert clip.timeline_in_frame == previous_end
        previous_end = clip.timeline_in_frame + clip.duration_frames
        assert clip.fade_in_frames <= clip.duration_frames
        assert clip.fade_out_frames <= clip.duration_frames
    output = tmp_path / "tight" / "tight.kdenlive"
    nle.write_kdenlive(plan, output)
    validation = nle.validate_nle_file(output, expected_clips=2)
    assert validation.ok is True

    with pytest.raises(nle.NleError):
        nle.validate_nle_file(output, kind="other")  # type: ignore[arg-type]
    corrupt = tmp_path / "corrupt.kdenlive"
    corrupt.write_text("<kdenlive><bad>", encoding="utf-8")
    with pytest.raises(nle.NleError):
        nle.validate_nle_file(corrupt)


def test_nle_audio_timeline_has_zero_cumulative_drift_after_300_plus_cuts(
    tmp_path: Path,
) -> None:
    fps_num, fps_den = 30000, 1001
    media = _media(
        tmp_path,
        total_frames=2000,
        fps_num=fps_num,
        fps_den=fps_den,
    )

    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, fps_num, fps_den)

    segments: list[models.CutSegment] = []
    for index in range(320):
        source_in_frame = index * 5
        source_out_frame = source_in_frame + 2
        timeline_in_frame = index * 2
        timeline_out_frame = timeline_in_frame + 2
        timeline_in_sample = _f(timeline_in_frame)
        timeline_out_sample = _f(timeline_out_frame)
        video_shift = _f(timeline_in_frame) - _f(source_in_frame)
        audio_source_in = timeline_in_sample - video_shift
        audio_source_out = audio_source_in + (
            timeline_out_sample - timeline_in_sample
        )
        segments.append(
            models.CutSegment(
                clip_id=f"s{index + 1}",
                source_in_frame=source_in_frame,
                source_out_frame=source_out_frame,
                timeline_in_frame=timeline_in_frame,
                timeline_out_frame=timeline_out_frame,
                audio_source_in_sample=audio_source_in,
                audio_source_out_sample=audio_source_out,
                audio_timeline_in_sample=timeline_in_sample,
                audio_timeline_out_sample=timeline_out_sample,
                fade_in_samples=0,
                fade_out_samples=0,
                first_word_start_sample=audio_source_in,
                last_word_end_sample=audio_source_out,
            )
        )
    total_samples = models.frame_to_sample(
        segments[-1].timeline_out_frame,
        fps_num,
        fps_den,
    )
    plan = models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=models.resolve_spacing("tight"),
        cut_mode="hard",
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_samples,
        edited_duration_sec=total_samples / models.SAMPLE_RATE,
    )
    spec = nle.build_kdenlive_spec(plan)
    audio_track = next(track for track in spec.tracks if track.kind == "audio")
    video_track = next(track for track in spec.tracks if track.kind == "video")
    total_a1 = sum(clip.duration_frames for clip in audio_track.clips)
    total_v1 = sum(clip.duration_frames for clip in video_track.clips)
    assert abs(total_a1 - total_v1) == 0
    assert total_a1 == nle._samples_to_frames(
        plan.total_timeline_samples,
        plan,
    )
    previous_end = -1
    for clip in audio_track.clips:
        if previous_end >= 0:
            assert clip.timeline_in_frame == previous_end
        previous_end = clip.timeline_in_frame + clip.duration_frames
    assert previous_end == total_v1


def test_run_read_only_verify_unloads_models_when_transcription_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        risky_cuts=[_risky_cut(10.0)],
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    unloaded: list[str] = []
    monkeypatch.setattr(
        verify.asr,
        "unload_asr_models",
        lambda: unloaded.append("unloaded"),
    )

    def fail_transcribe(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("verify transcription failed")

    monkeypatch.setattr(verify, "_transcribe_windows", fail_transcribe)
    with pytest.raises(RuntimeError, match="verify transcription failed"):
        verify.run_read_only_verify(
            plan,
            graph,
            audio,
            tmp_path,
            model_factory=lambda *_args, **_kwargs: object(),
        )
    assert unloaded == ["unloaded"]


def test_planner_connects_verify_audio_with_plan_signature_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mode_dir = tmp_path / "planner_verify"
    mode_dir.mkdir()
    _media_info, _graph, work = _verify_planner_work(mode_dir)
    calls: list[object] = []

    def fake_verify(
        plan: models.CutPlan,
        graph: models.WordGraph,
        audio_16k: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        del graph, audio_16k, kwargs
        calls.append((work_dir, verify.compute_plan_signature(plan)))
        return models.VerifySummary(
            dead_silences_count=0,
            dead_silences=[],
            heard_repetitions_count=0,
            heard_repetitions=[],
            elapsed_sec=0.01,
            verify_script_path=str(work_dir / "verify_script.md"),
            verify_report_path=str(work_dir / "verify_report.json"),
            plan_signature=verify.compute_plan_signature(plan),
            incremental_chunks_reused=0,
            incremental_chunks_transcribed=0,
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert plan.verify_summary is not None
    assert plan.verify_summary.plan_signature == verify.compute_plan_signature(plan)
    assert plan.verify_cached is False
    assert len(calls) == 1


def _verify_planner_work(tmp_path: Path) -> tuple[models.MediaInfo, models.WordGraph, Path]:
    import wave

    media = _media(tmp_path)
    words = [
        models.WordNode(
            word_id=0,
            clip_id=0,
            index_in_clip=0,
            text="alfa",
            norm_text="alfa",
            phonetic_start_sample=0,
            phonetic_end_sample=48000,
            acoustic_start_sample=0,
            acoustic_end_sample=48000,
        ),
        models.WordNode(
            word_id=1,
            clip_id=1,
            index_in_clip=0,
            text="beta",
            norm_text="beta",
            phonetic_start_sample=67200,
            phonetic_end_sample=115200,
            acoustic_start_sample=67200,
            acoustic_end_sample=115200,
        ),
    ]
    clips = [
        models.AtomicClip(
            clip_id=0,
            start_sample=0,
            end_sample=48000,
            text="alfa",
            words=[
                models.Word(
                    index=0,
                    text="alfa",
                    start_sample=0,
                    end_sample=48000,
                )
            ],
        ),
        models.AtomicClip(
            clip_id=1,
            start_sample=67200,
            end_sample=115200,
            text="beta",
            words=[
                models.Word(
                    index=0,
                    text="beta",
                    start_sample=67200,
                    end_sample=115200,
                )
            ],
        ),
    ]
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=words,
        clips=clips,
    )
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", np.full(600, -60.0))
    np.save(work / "hf_rms_10ms.npy", np.full(600, -80.0))
    wav_path = work / "analysis_16k.wav"
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(np.zeros(16000, dtype="<i2").tobytes())
    return media, graph, work
````

## File: AGENTS.md
````markdown
# vf_decup 0.5.0 — Word-Atomic, MMS-300M e cache compartilhado
Você opera o motor `vf_decup` via MCP. Trabalhe dentro da pasta do vídeo.
## Protocolo v2 (`decup_*`) e compatibilidade `vf_studio`
- `decup_run(video_path, work_dir="", output_dir="", ...)`: fluxo 1-shot analyze → plano → verify → export. Pendência editorial/verify retorna `ok=true`, `status="needs_review"`, `stage_stopped="plan"`, `review` e `export=null`; falha de análise retorna `ok=false` com `error_code` (`aligner_unavailable`, etc.).
- `decup_review(work_dir, include_clean_words=False)`: devolve todos os clipes com `w0`/`w1`, flags, `editorial_candidates`, `editorial_counts` e `read_progress.complete=true` (marca `read_state.json` como 100% lido).
- `decup_apply(work_dir, ...)`: aplica `drop_word_ids`/`keep_word_ids`, `drop_clip_ids`/`keep_clip_ids`, `confirm_*`, `trim_clips`, `discard_ranges`, espaçamento e `crossfade_ms`; retorna `protocol_version="2.0"` e `spacing_applied`.
- As 7 tools `cut_*`, os 7 subcomandos CLI e os artefatos `vf_core`/Kdenlive permanecem 100% compatíveis; use `vf_decup`, `vf-decup` ou `vf-cut` indiferentemente.
## Pergunta única no início (NUNCA pergunte depois)
Padrão do usuário: `aggressiveness="tight"`, `cut_mode="hard"`, `targets=["kdenlive"]` (preview/final são opt-in; para tela de código/terminal use `preview_height=720`). Retakes: remover takes repetidos mantendo o último; patrocínio e `[FILLER]` mantidos; silêncios e B-roll mudo cortados.
1. Confirme em **um único bloco curto** apenas o que faltar: vídeo(s) + tema/glossário e se mantém o padrão acima. Sem glossário, rode `cut_analyze(..., sample_only=True)`, extraia 15–35 termos de `sample_text` e repita com `glossary=[...]`.
2. Se o usuário já passou o vídeo e pediu o padrão, **execute direto**.
## Comando OpenCode `/testarVFDecup`
A pasta preparada recebe `.opencode/commands/testarVFDecup.md` (e
`.opencode/command/testarVFDecup.md`). Digite `/testarVFDecup` no OpenCode
para executar o teste completo: seleciona mídia (ou gera MP4 sintético),
roda `cut_health`, `cut_analyze`, lê 100% do `cut_transcript` (ou usa
`decup_review`), `cut_locate_phrase`, `cut_plan` com micro-verify,
`cut_export` Kdenlive, valida os artefatos e `cut_reuse_or_status`, e devolve
um relatório PASS/FAIL; o protocolo v2 (`decup_run`/`decup_review`/`decup_apply`)
está disponível para o fluxo 1-shot.
No Windows, `vf_decup.bat` (menu) concentra instalação, preparação da pasta e
teste local; `instalar_vf_decup.bat` e `preparar_pasta_vf_decup.bat` delegam para
ele.

## Fluxo obrigatório (autônomo após o início)
0. `cut_health(work_dir)`: confira FFmpeg, ffprobe, NVENC, disco, `vad_ok`, `code_mtime`, `aligner.ok`, `aligner.probe.ok`, `aligner.probe.device_used` e `forward_ok`; se `ok: false` ou `aligner.probe.ok: false`, pare e mostre `error_code`/`aligner.probe.error`.
1. `cut_analyze(video_path, work_dir, language, model_size="large-v3", glossary=[...], topic="...")`:
   pipeline 0.5.0 em 1 passada — 1 extração FFmpeg + normalização em memória, Silero VAD + Whisper batched, `unload_asr_models()`, alinhador global MMS-300M, `unload_aligner_models()`, `WordGraph` e `aligned_words.json`. `work_dir=""` resolve para `_vf_cache/` do vídeo; se `reused_from_shared_cache=true`, não repita o ASR. `force=True` só se o vídeo mudar. Leia `clip_count`, `speech_clip_count`, `non_speech_clip_count`, `editorial_counts`.
2. `cut_transcript(work_dir, offset=0, limit=40, overlap=5, include_words=False, compact=False)`.
   Leia 100% (`start_sec`/`end_sec`) até `next_offset == null` e `read_progress.complete == true`. Use `compact=True` para leitura compacta completa em uma única chamada; `include_words=True` expõe `word_id` por palavra. Flags: `HALLUCINATION`, `EMPTY_ASR_CHECK`, `INTERNAL_RESTART`, `FILLER`, `ABORTED`, `RETAKE_CANDIDATE`, `INTERNAL_STUTTER`, `NON_SPEECH_AUDIO`. Clipes flagados trazem `numbered_words`.
3. `cut_plan(work_dir, ...)`:
   use os parâmetros simples de espaçamento (`word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms`) ou overrides legados (`max_pause_ms`, `min_silence_ms`, `pad_before_ms`, `pad_after_ms`); `dry_run=True` primeiro. Para remover palavras específicas use `discard_word_ids` com o `word_id` de `cut_transcript(..., include_words=True)`/`cut_locate_phrase`; em `update_mode="merge"` use `add_discard_word_ids`/`remove_discard_word_ids`. Confira `profile_used`, `residual_repetitions`, `destructive_drop_warnings`, `broken_continuity_warnings`, `long_silent_gaps`, `risky_cuts_count`, `aligned_clip_ids` e `aligner_error`. Se `aligner_error` não for nulo, **pare** e reporte o texto exato. Use `auto_apply_safe_actions=True` e, para refinar, `update_mode="merge"` com `add_discard_clip_ids`, `confirm_keep_clip_ids`, `add_trim_clips` e `excise_ranges`.
   Se `destructive_drop_warnings` apontar conteúdo único/data, **aparar ou restaurar**; só use `confirm_drop_clip_ids` para retake 100% coberto. Gaps `long_silent_gaps`: cortar automaticamente. Repita até `repetition_gate_passed == true` e sem avisos pendentes.
4. Leia `dropped_clips_diff.md`, `review_flags` e `review_script.md` (`[EDIT` | SRC], `C{id}`): `## Cortes Arriscados` e demais seções.
5. Segunda passada: rode `cut_plan(..., update_mode="merge", verify_audio=True, dry_run=False)` (ou `full_verify=True` para auditar a timeline inteira). O micro-verify roda auditoria acústica em 100% da timeline e Whisper apenas em janelas de 3 s ao redor de emendas de risco, com cache por `plan_signature`. Leia 100% de `verify_script.md` (`## Problemas Ouvidos no Áudio Editado`, `## Emendas para Conferência`). Para cada `pending_heard_repetitions`, use `numbered_words` + `trim_clips`/`excise_ranges`/`discard_clip_ids`; se o trecho não estiver em `clip.words`, aplique `discard_range_suggestion` em `discard_ranges`. **Proibido** usar `confirm_verify_clip_ids` em autocorreção/troca de palavra (`autocorrection: true`); só em ênfase retórica idêntica, e liste no relatório final. Repita até `verify_passed == true`.
6. `cut_export(work_dir, output_dir, targets=["kdenlive"], preview_height=480, preview_fps=30, output_names=None, filename_prefix="", text_corrections=None)` (estado/relatórios em `_dados/state` + `_relatorios`; a base verificada é publicada no `_vf_cache/` para reuso). `text_corrections` (dict `grafia -> correção`) aplica correções pontuais em transcript+roteiro sem 3ª passada de ASR.
   A tool usa `require_verify=True` e bloqueia se `verify_passed != true`, `repetition_gate_passed == false` ou houver aviso destrutivo. Arquivos finais usam `<video_stem>_final.kdenlive` (default) e `<video_stem>_preview.mp4`/`_final.mp4` só no opt-in, renderizados do `.kdenlive` via melt (sem melt: `error_code="melt_missing"`); targets legados são rejeitados com `unsupported_export_target`. `cleanup_temp=False` preserva blocos.
## Regras
- Não faça perguntas depois do bloco inicial; execute até o export.
- Nunca exporte com `repetition_gate_passed == false` ou `verify_passed != true`.
- `cut_plan.json` é a fonte da verdade; use caminhos absolutos. Áudio puro vira canvas `.mkv` preto; `text_corrections` no `cut_export` corrige transcript+roteiro sem re-rodar ASR.
- `confirm_drop_clip_ids` só para retake 100% coberto; `confirm_verify_clip_ids` só para ênfase retórica idêntica, sempre listando no relatório final.
- `dry_run=True` não persiste estado; use `update_mode="merge"` com `add_*` para preservar descartes/trims anteriores (`add_discard_word_ids`/`remove_discard_word_ids` para palavras). Renders concorrentes no `cut_export` são isolados por `work_dir`.
- Se `ok: false`, leia `error_code` e `fix_hint`; não apague arquivos.
- Ao terminar, mostre `profile_used`, flags, gate, `applied_trims`, `long_silent_gaps`, `verify_summary`, avisos e saídas.
- Erros de trim retornam `error_code` semântico com `fix_hint` (`trim_bounds_conflict`, `trim_word_mismatch`, `trim_index_out_of_range`, `overlapping_excisions`). O extra `align` precisa de `torch` + `torchaudio` (`MMS_FA`, CUDA `cu128` com fallback CPU) + `transformers`; rode `uv sync --extra align` se `aligner.ok` for falso. Golden smoke real: `uv run pytest -m real_media -s` (opcional `VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>`).
````

## File: pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf_decup"
version = "0.5.0"
description = "Standalone AI rough-cut engine with MCP tools"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "av>=11,<19",
    "fastmcp>=2.12,<3",
    "faster-whisper>=1.1",
    "numpy>=1.26",
    "nvidia-cublas-cu12>=12.4,<12.9.3; sys_platform == 'win32'",
    "nvidia-cudnn-cu12>=9.1; sys_platform == 'win32'",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
cuda = [
    "nvidia-cublas-cu12>=12.4,<12.9.3",
    "nvidia-cudnn-cu12>=9.1",
]
crisper = [
    "torch>=2.5",
    "transformers>=4.48",
]
align = [
    "torch>=2.5",
    "torchaudio>=2.5",
    "transformers>=4.48",
]

[project.scripts]
vf_decup = "vf_decup.cli:main"
vf_decup-mcp = "vf_decup.mcp_server:main"
vf-decup = "vf_decup.cli:main"
vf-decup-mcp = "vf_decup.mcp_server:main"
vf-cut = "vf_decup.cli:main"
vf-cut-mcp = "vf_decup.mcp_server:main"

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cu128" }
torchaudio = { index = "pytorch-cu128" }
vf-core = { path = "vendor/vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_decup"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_decup/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that download models or run long FFmpeg jobs",
    "real_media: golden smoke tests against real speech media and models",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_decup"]
````

## File: README.md
````markdown
# vf_decup 0.5.0

Motor standalone de decupagem **Word-Atomic** para vídeos falados. O áudio é
extraído uma única vez em 16 kHz e normalizado em memória por loudness
K-weighted (ITU-R BS.1770-4, alvo `-16 LUFS`); o Whisper batched transcreve
macro-chunks do VAD Silero com overlap seguro; o alinhador global **MMS-300M**
(`torchaudio.pipelines.MMS_FA`) alinha 100% das palavras; o planejador aplica
espaçamento por palavra/frase, descarte/trims por palavra e gates editoriais; a
verificação cirúrgica audita a timeline editada e o exportador gera Kdenlive
(default) e, opt-in, MP4 `preview`/`final` via melt.

## Instalação em 2 passos (Windows)

Use o `.bat` unificado `vf_decup.bat` (menu interativo) ou os comandos diretos:

```bat
vf_decup.bat install
vf_decup.bat prepare "C:\Edicao\Meu Video"
vf_decup.bat test "C:\Edicao\Meu Video"
```

1. **Instalar o motor (uma única vez):** rode `vf_decup.bat install` (ou dê
   duplo clique em `instalar_vf_decup.bat`, que delega para ele). O script
   instala/valida `uv` e FFmpeg/ffprobe, sincroniza `uv sync --extra align`
   com `torch`, `torchaudio` (MMS-300M) e `transformers`, e confirma
   `vf_decup --version` + `vf_decup-mcp --check`. Os entrypoints
   `vf_decup`, `vf-decup` e `vf-cut` (e respectivos `*-mcp`) são equivalentes.

2. **Preparar cada pasta de edição:** rode
   `vf_decup.bat prepare "C:\Edicao\Meu Video"` (ou
   `preparar_pasta_vf_decup.bat "C:\Edicao\Meu Video"`). Sem argumento, o
   script pede o caminho. Ele registra o MCP apenas em
   `<pasta>\opencode.json`, copia o `AGENTS.md`, preserva configurações
   existentes e instala o comando OpenCode **`/testarVFDecup`** em
   `<pasta>\.opencode\commands\testarVFDecup.md` (e compatibilidade em
   `.opencode\command\`). Abra o OpenCode na pasta e digite
   `/testarVFDecup` para rodar o teste completo de ponta a ponta.

O modo `vf_decup.bat` sem argumentos abre o menu com instalar/atualizar,
preparar pasta para o MCP e teste completo local (`pytest -q` + health +
validação dos arquivos preparados).

Requisitos: Windows 11 x64 ou Linux, Python >= 3.11, `uv`, FFmpeg/ffprobe no
PATH e internet na primeira execução. O modelo Whisper `large-v3` e o pacote
MMS-300M são baixados na primeira execução do alinhamento.

No Windows, o instalador encerra `vf_decup-mcp.exe`, seta `PYTHONUTF8=1` e
`PYTHONIOENCODING=utf-8` e grava essas variáveis no `opencode.json`; o
`setup_local.py` preserva outras configurações existentes.

## Arquitetura Word-Atomic 0.5.0

1. **Mídia single-pass** (`media.py`): uma única extração FFmpeg 16 kHz PCM16,
   medição/normalização linear em memória por loudness K-weighted ITU-R
   BS.1770-4 (alvo `-16 LUFS`, ganho constante limitado a `[-12, +20] dB`,
   soft-clip `tanh` acima de `0.85`), envelopes `rms_10ms.npy` e
   `hf_rms_10ms.npy`, cache validado por `NORM_VERSION`
   (`v6_mem_kweighted_16lufs`).
2. **Acústica vetorizada** (`acoustic.py`): RMS e fricativas `2,5–7,5 kHz` em
   passada única, pisos de ruído, vale acústico, `expand_word_acoustic_bounds`
   (protege `/s, z, f, ʃ/` sem invadir vizinhos) e
   `snap_coarticulation_cut`.
3. **ASR batched** (`asr.py`): Silero VAD 10 ms, macro-chunks de até 28 s
   quebrando em silêncios >= 1,2 s ou pausas de respiração >= 120 ms; trecho
   contínuo sem respiro usa overlap seguro de `0,50 s` com deduplicação de
   palavras por contexto; `BatchedInferencePipeline` em GPU, fallback explícito
   CUDA → CPU `int8`, filtro de alucinação por compressão (> 2,4) e taxa
   impossível (> 8,5 wps com >= 5 tokens).
4. **Alinhador global MMS-300M** (`aligner.py`): janelas de até 60 s, tokens
   ASCII compatíveis com `MMS_FA`, normalização de números PT/EN/IT, Viterbi
   forçado, fallback `whisper_fallback` por baixa confiança/token vazio/desvio
   > 1,5 s, monotonicidade estrita e cache atômico `aligned_words.json`.
5. **Grafo de palavras** (`graph.py`): `WordGraph` com `WordNode` (limites
   fonéticos/acústicos em 48 kHz), clips de leitura (frase, pausa >= 350 ms,
   máximo 25 palavras), intercalação de `non_speech_audio` e Camada 1
   determinística: `HALLUCINATION`, `FILLER`, `INTERNAL_STUTTER`,
   `RETAKE_CANDIDATE`, `INTERNAL_RESTART`, `ABORTED` e `retake_group`, com
   proteção de enumerações retóricas.
6. **Planejador Word-Atomic** (`planner.py`): espaçamento simples por
   `word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms` e
   `crossfade_ms` (presets `tight`/`balanced`/`relaxed` + overrides legados);
   descarte por palavra (`discard_word_ids`, `add_discard_word_ids`,
   `remove_discard_word_ids`), remoção/aparamento por palavra
   (`trim_clips`/`excise_ranges`), quantização por frame mais próximo com
   guarda de fonema, fades seletivos (`force_fade_in`/`force_fade_out`),
   micro-slip sub-frame com lip-sync e continuidade exata, `RemovedSegment`,
   `LongSilentGap` >= 30 s, gates de repetição/destreza/continuidade e
   `auto_apply_safe_actions` (até 3 passadas com rollback).
7. **Relatórios `vf_core`** (`reports.py`): `EditedTranscript` editado e de
   origem, `AudioEnvelope`, `cut_plan.json`, `cut_audit.md`,
   `review_script.md`, `cut_plan.csv`, `dropped_clips_diff.md` e
   `edited_transcript.json`.
8. **Micro-verify cirúrgico** (`verify.py`): auditoria acústica determinística
   em 100% da timeline editada, detecção de silêncios mortos em duas bandas,
   ASR apenas em janelas de 3 s ao redor de emendas de risco (fades forçados,
   trims, descarte de palavras, retakes ou `risky_cuts`; ou timeline completa
   com `full_verify=True`), cache por `plan_signature`, gravação de
   `verify_report.json` + `verify_script.md` e descarregamento de VRAM.
9. **Exportação** (`nle.py` + `vf_core.melt`): Kdenlive (default) e
   `preview`/`final` MP4 opt-in renderizando o `.kdenlive` via melt
   (`melt_missing` sem melt); validação de frames/duração, lock por
   `work_dir`, `_dados/state/*`, `_relatorios/*` e publicação no cache
   compartilhado `_vf_cache/`.

## Protocolo v2 (`decup_*`) e compatibilidade `vf_studio`

O `vf_decup 0.5.0` adiciona o protocolo v2 para integração direta no
`vf_studio`, preservando 100% das 7 tools `cut_*`, dos 7 subcomandos CLI e
dos artefatos `vf_core`/Kdenlive:

| Tool | Função |
| --- | --- |
| `decup_run` | Fluxo 1-shot `analyze → plano → verify → export`; se houver pendência retorna `ok=true`, `status="needs_review"`, `stage_stopped="plan"`, `review` e `export=null`; erro de análise retorna `ok=false` com `error_code`. |
| `decup_review` | Leitura completa em uma chamada: clipes com `w0`/`w1`, flags, `editorial_candidates`, `editorial_counts`, palavras opcionais (`include_clean_words=True`) e `read_progress.complete=true` (marca `read_state.json` como 100% lido). |
| `decup_apply` | Aplica `drop_word_ids`/`keep_word_ids`, `drop_clip_ids`/`keep_clip_ids`, `confirm_*`, `trim_clips`, `discard_ranges`, espaçamento e `crossfade_ms`, devolvendo `protocol_version="2.0"` e `spacing_applied`. |

Entrypoints instalados: `vf_decup`/`vf_decup-mcp` (canônicos),
`vf-decup`/`vf-decup-mcp` e `vf-cut`/`vf-cut-mcp` (aliases compatíveis).
O CLI expõe `review`, `apply` e `run` além dos 7 subcomandos legados.

## Tools MCP legadas (`cut_*`)

| Tool | Função |
| --- | --- |
| `cut_health` | FFmpeg, ffprobe, NVENC, disco, Silero VAD (`compute_vad_probs_10ms`), `code_mtime` e probe real do MMS-300M (`aligner.probe.ok`/`device_used`). |
| `cut_analyze` | Pipeline 0.5.0 completo em 1 passada: assets, Whisper batched, MMS-300M, `WordGraph`, `aligned_words.json` e relatórios; aceita `sample_only`. |
| `cut_transcript` | Lista clipes com `start_sec`/`end_sec`, flags, palavras (com `word_id` em `include_words=True`) e `read_progress`; `compact=True` devolve todos os clipes em leitura compacta numa única chamada. |
| `cut_plan` | Espaçamento por palavra/frase (`word_gap_ms`, `sentence_gap_ms`, `min_cut_silence_ms`, `edge_guard_ms`), descarte por palavra (`discard_word_ids`, `add_discard_word_ids`, `remove_discard_word_ids`), trims/excisões, gates, `auto_apply_safe_actions`, `verify_audio` e `full_verify`. |
| `cut_export` | Kdenlive (default) e MP4 `preview`/`final` opt-in via melt; `require_verify=True` bloqueia gates pendentes; aceita `text_corrections`. |
| `cut_reuse_or_status` | Reusa a base verificada do `_vf_cache/` ou diagnostica cache miss sem rodar Whisper. |
| `cut_locate_phrase` | Localiza palavra/frase no transcript pré-corte com `clip_id`, `word_id`/`word_ids`, índices e `numbered_words`. |

O playbook operacional está em `AGENTS.md`.

## CLI

```bash
vf_decup health
vf_decup analyze video.mp4 ./work --language pt --model-size large-v3
vf_decup analyze video.mp4 ./work --sample-only
vf_decup analyze video.mp4 ./work --glossary "OpenCode" --glossary "FastAPI"
vf_decup transcript ./work --limit 40 --include-words
vf_decup transcript ./work --compact
vf_decup plan ./work --dry-run
vf_decup plan ./work --word-gap-ms 40 --sentence-gap-ms 110 --min-cut-silence-ms 160
vf_decup plan ./work --discard-word-id 12
vf_decup plan ./work --verify-audio
vf_decup plan ./work --full-verify --verify-audio
vf_decup plan ./work --update-mode merge --add-discard-clip-id 7
vf_decup plan ./work --update-mode merge --add-discard-word-id 12
vf_decup export ./work --output-dir ./exports
vf_decup review ./work --include-clean-words
vf_decup apply ./work --drop-word-id 12 --word-gap-ms 40 --sentence-gap-ms 110
vf_decup apply ./work --keep-word-id 12 --crossfade-ms 12
vf_decup run video.mp4 ./work --output-dir ./exports --glossary "OpenCode"
```

## Instalação manual e validação

```bash
uv sync --extra align
uv run vf_decup health
uv run ruff check src tests
uv run pytest -m "not real_media" -q
uv run pytest -m real_media -s
uv run vf_decup --version
uv run vf-cut --version
uv run vf_decup-mcp --check
```

O extra `align` usa PyTorch CUDA (`cu128`) + `torchaudio` (`MMS_FA`) e
`transformers`; não requer `pyctcdecode` nem `kenlm`. Há fallback CPU, mas CUDA
é recomendado para o alinhamento MMS-300M. O backend opcional `crisper_whisper`
usa:

```bash
uv sync --extra crisper
```

O golden smoke `pytest -m real_media` é opt-in e usa `VF_DECUP_GOLDEN_VIDEO` se
definido; sem ele, gera um MP4 sintético com fala via filtro FFmpeg `flite`
(ou uma mídia em `TesteRapido/`). Se não houver `VF_DECUP_GOLDEN_VIDEO`,
`TesteRapido/` nem `flite`, o teste falha explicitamente instruindo
`VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>`.
````
