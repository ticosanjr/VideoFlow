"""Vectorized acoustic primitives for vf_decup v6.0."""

from __future__ import annotations

import math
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
    try:
        low_value = float(low_hz)
        high_value = float(high_hz)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_band_limits") from exc
    if (
        not math.isfinite(low_value)
        or not math.isfinite(high_value)
        or low_value < 0.0
        or high_value < 0.0
    ):
        raise ValueError("invalid_band_limits")
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    if not bool(np.isfinite(audio).all()):
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    if audio.size < BIN_SAMPLES_16K:
        empty = np.empty(0, dtype=np.float64)
        return empty, empty.copy()

    usable = (audio.size // BIN_SAMPLES_16K) * BIN_SAMPLES_16K
    frames = audio[:usable].reshape(-1, BIN_SAMPLES_16K)
    window = np.hanning(BIN_SAMPLES_16K)
    bin_hz = ANALYSIS_RATE / BIN_SAMPLES_16K
    low_bin = max(0, int(np.ceil(low_value / bin_hz)))
    high_bin = min(
        BIN_SAMPLES_16K // 2,
        int(np.floor(high_value / bin_hz)),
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


def find_true_runs(mask: np.ndarray) -> list[tuple[int, int]]:
    mask_bool = np.asarray(mask, dtype=bool).reshape(-1)
    if mask_bool.size == 0:
        return []
    padded = np.concatenate(([False], mask_bool, [False]))
    diff = np.diff(padded.view(np.int8))
    starts = np.flatnonzero(diff == 1)
    ends = np.flatnonzero(diff == -1)
    return list(zip(starts.tolist(), ends.tolist(), strict=True))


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
    runs = [
        (run_start, run_end - 1)
        for run_start, run_end in find_true_runs(low)
    ]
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
    if isinstance(media_samples, bool) or int(media_samples) < 0:
        raise ValueError("media_samples must be >= 0")
    vad: np.ndarray | None = None
    if vad_probs_10ms is not None:
        vad = np.asarray(vad_probs_10ms, dtype=np.float64)
        if vad.ndim != 1:
            raise ValueError("vad_probs_10ms must be a 1-D array")
    try:
        floor_value = float(noise_floor_db)
    except (TypeError, ValueError):
        floor_value = float("nan")
    try:
        hf_floor_value = float(hf_noise_floor_db)
    except (TypeError, ValueError):
        hf_floor_value = float("nan")
    floor_db = floor_value if math.isfinite(floor_value) else -65.0
    hf_floor_db = hf_floor_value if math.isfinite(hf_floor_value) else -75.0
    rms_threshold = floor_db + RMS_ACTIVE_MARGIN_DB
    hf_threshold = hf_floor_db + HF_ACTIVE_MARGIN_DB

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


STRETCHED_TAIL_THRESHOLD_MS = 350
STRETCHED_TAIL_RELEASE_SEC = 0.12
DEAD_TAIL_THRESHOLD_MS = 600
DEAD_TAIL_FADE_MS = 15
WORD_RMS_FLOOR_PERCENTILE = 10.0
WORD_RMS_FLOOR_MARGIN_DB = 8.0


def _rms_activity(rms_db_10ms: np.ndarray) -> np.ndarray:
    values = np.asarray(rms_db_10ms, dtype=np.float64)
    if values.ndim != 1:
        raise ValueError("rms_db_10ms must be a 1-D array")
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return np.zeros(values.size, dtype=bool)
    floor = (
        float(np.percentile(finite, WORD_RMS_FLOOR_PERCENTILE))
        + WORD_RMS_FLOOR_MARGIN_DB
    )
    return np.isfinite(values) & (values > floor)


def _positive_threshold(value: float, name: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be positive") from exc
    if not math.isfinite(parsed) or parsed <= 0.0:
        raise ValueError(f"{name} must be positive")
    return parsed


def _finite_nonnegative(value: float, name: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be finite and >= 0") from exc
    if not math.isfinite(parsed) or parsed < 0.0:
        raise ValueError(f"{name} must be finite and >= 0")
    return parsed


def clamp_stretched_word_bounds(
    words: Sequence[WordNode],
    rms_db_10ms: np.ndarray,
    *,
    media_samples: int | None = None,
    tail_silence_threshold_ms: int = STRETCHED_TAIL_THRESHOLD_MS,
    release_margin_sec: float = STRETCHED_TAIL_RELEASE_SEC,
    min_word_ms: int = 20,
) -> list[WordNode]:
    """Recuar fim acústico esticado de palavras ASR em silêncio contínuo.

    O piso de fala é ``percentile(rms, 10) + 8 dB``. Áudio completamente
    silencioso (ou uniforme) retorna as palavras inalteradas.
    """
    tail_threshold = _positive_threshold(
        tail_silence_threshold_ms,
        "tail_silence_threshold_ms",
    )
    release_margin = _finite_nonnegative(
        release_margin_sec,
        "release_margin_sec",
    )
    items = list(words)
    if not items:
        return items
    active = _rms_activity(rms_db_10ms)
    if active.size == 0 or not bool(np.any(active)):
        return items
    threshold_bins = max(
        1, int(np.ceil(tail_threshold / 10.0))
    )
    release_samples = int(round(release_margin * SAMPLE_RATE))
    min_samples = max(1, int(round(min_word_ms * SAMPLE_RATE / 1000.0)))
    result: list[WordNode] = []
    for word in items:
        start = int(word.acoustic_start_sample)
        end = int(word.acoustic_end_sample)
        if end <= start:
            result.append(word)
            continue
        first_bin = max(0, start // BIN_SAMPLES_48K)
        end_bin = min(
            active.size, int(np.ceil(end / BIN_SAMPLES_48K))
        )
        if end_bin <= first_bin:
            result.append(word)
            continue
        active_indices = np.flatnonzero(active[first_bin:end_bin])
        if active_indices.size == 0:
            result.append(word)
            continue
        last_active = first_bin + int(active_indices[-1])
        trailing_bins = (end_bin - 1) - last_active
        if trailing_bins < threshold_bins:
            result.append(word)
            continue
        active_end_sample = (last_active + 1) * BIN_SAMPLES_48K
        new_end = active_end_sample + release_samples
        new_end = max(new_end, start + min_samples)
        if media_samples is not None:
            new_end = min(new_end, max(0, int(media_samples)))
        new_end = min(new_end, end)
        if new_end >= end:
            result.append(word)
            continue
        result.append(
            word.model_copy(
                update={"acoustic_end_sample": int(new_end)}
            )
        )
    return result


def trim_dead_tail_bounds(
    start_sample: int,
    end_sample: int,
    rms_db_10ms: np.ndarray,
    *,
    media_samples: int | None = None,
    dead_tail_threshold_ms: int = DEAD_TAIL_THRESHOLD_MS,
    release_margin_sec: float = STRETCHED_TAIL_RELEASE_SEC,
    fade_ms: int = DEAD_TAIL_FADE_MS,
) -> tuple[int, int, int]:
    """Aparar cauda morta >= threshold; retorna ``(start, end, fade)``."""
    dead_threshold = _positive_threshold(
        dead_tail_threshold_ms,
        "dead_tail_threshold_ms",
    )
    release_margin = _finite_nonnegative(
        release_margin_sec,
        "release_margin_sec",
    )
    fade_value = _finite_nonnegative(fade_ms, "fade_ms")
    start = max(0, int(start_sample))
    end = int(end_sample)
    if end <= start:
        return start, end, 0
    active = _rms_activity(rms_db_10ms)
    if active.size == 0 or not bool(np.any(active)):
        return start, end, 0
    first_bin = max(0, start // BIN_SAMPLES_48K)
    end_bin = min(active.size, int(np.ceil(end / BIN_SAMPLES_48K)))
    if end_bin <= first_bin:
        return start, end, 0
    active_indices = np.flatnonzero(active[first_bin:end_bin])
    if active_indices.size == 0:
        return start, end, 0
    last_active = first_bin + int(active_indices[-1])
    trailing_bins = (end_bin - 1) - last_active
    if trailing_bins * 10 < dead_threshold:
        return start, end, 0
    new_end = (last_active + 1) * BIN_SAMPLES_48K + int(
        round(release_margin * SAMPLE_RATE)
    )
    new_end = max(start + 1, min(end, new_end))
    if media_samples is not None:
        new_end = min(new_end, max(start + 1, int(media_samples)))
    if new_end >= end:
        return start, end, 0
    fade_samples = min(
        int(round(fade_value * SAMPLE_RATE / 1000.0)),
        max(0, new_end - start),
    )
    return start, new_end, fade_samples


clamp_stretched_word_ends = clamp_stretched_word_bounds
clamp_stretched_words = clamp_stretched_word_bounds
clamp_words_to_speech_end = clamp_stretched_word_bounds
clamp_word_bounds_to_rms = clamp_stretched_word_bounds
prune_dead_tail_bounds = trim_dead_tail_bounds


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


