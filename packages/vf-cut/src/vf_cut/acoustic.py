"""Acoustic primitives: noise floor, valleys and boundary snap."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .models import SAMPLE_RATE

BIN_SECONDS = 0.01
BIN_SAMPLES = SAMPLE_RATE // 100


@dataclass(frozen=True, slots=True)
class ValleyMidpoint:
    split_sec: float
    valley_db: float
    contrast_db: float
    duration_ms: float
    safe_to_cut: bool


def _finite_values(rms_db_10ms: np.ndarray) -> np.ndarray:
    values = np.asarray(rms_db_10ms, dtype=np.float64)
    if values.ndim != 1:
        raise ValueError("rms_db_10ms must be a 1-D array")
    return values[np.isfinite(values)]


def estimate_noise_floor_db(rms_db_10ms: np.ndarray) -> float:
    """Return a calibrated noise floor in ``[-65.0, -45.0]`` dBFS.

    Digital silence (a zeroed float buffer) clamps to ``-80 dBFS`` at the
    RMS stage. Ignoring values at or below ``-75 dBFS`` prevents that floor
    from becoming the reference for ``risky_cuts`` and masking real speech.
    """
    finite = _finite_values(rms_db_10ms)
    valid = finite[finite > -75.0]
    if valid.size == 0:
        return -65.0
    percentile = float(np.percentile(valid, 8))
    return float(max(-65.0, min(percentile, -45.0)))


def compute_hf_rms_db_10ms(
    audio_16k: np.ndarray,
    *,
    low_hz: float = 2500.0,
    high_hz: float = 7500.0,
) -> np.ndarray:
    """Measure fricative-band energy per 10 ms frame at 16 kHz.

    The band covers ``/s, z, f, ʃ/`` while excluding room rumble below
    ``1 kHz``. A Hann-windowed 160-sample frame gives 100 Hz bins; Parseval
    is applied with the one-sided factor of two for the interior bins.
    """
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    frame_samples = 160
    if audio.size < frame_samples:
        return np.empty(0, dtype=np.float64)
    usable = (audio.size // frame_samples) * frame_samples
    frames = audio[:usable].reshape(-1, frame_samples)
    window = np.hanning(frame_samples)
    bin_hz = 16000.0 / frame_samples
    chunk_frames = 20_000
    db_chunks: list[np.ndarray] = []
    for offset in range(0, frames.shape[0], chunk_frames):
        chunk = frames[offset : offset + chunk_frames] * window
        spectrum = np.fft.rfft(chunk, axis=1)
        low_bin = max(0, int(np.ceil(low_hz / bin_hz)))
        high_bin = min(
            spectrum.shape[1] - 1, int(np.floor(high_hz / bin_hz))
        )
        if high_bin < low_bin:
            db_chunks.append(
                np.full(chunk.shape[0], -80.0, dtype=np.float64)
            )
            continue
        band = spectrum[:, low_bin : high_bin + 1]
        band_power = 2.0 * np.sum(np.abs(band) ** 2, axis=1)
        denominator = frame_samples * float(np.sum(window * window))
        mean_square = band_power / denominator
        db = 10.0 * np.log10(np.maximum(mean_square, 1e-16))
        db_chunks.append(np.maximum(db, -80.0))
    return np.concatenate(db_chunks)


STRETCHED_TAIL_THRESHOLD_MS = 350
STRETCHED_TAIL_RELEASE_SEC = 0.12
DEAD_TAIL_THRESHOLD_MS = 600
DEAD_TAIL_FADE_MS = 15
WORD_RMS_FLOOR_PERCENTILE = 10.0
WORD_RMS_FLOOR_MARGIN_DB = 8.0


def _rms_activity(rms_db_10ms: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    values = np.asarray(rms_db_10ms, dtype=np.float64)
    if values.ndim != 1:
        raise ValueError("rms_db_10ms must be a 1-D array")
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return values, np.zeros(values.size, dtype=bool)
    floor = (
        float(np.percentile(finite, WORD_RMS_FLOOR_PERCENTILE))
        + WORD_RMS_FLOOR_MARGIN_DB
    )
    active = np.isfinite(values) & (values > floor)
    return values, active


def clamp_stretched_word_bounds(
    words: list[Any] | tuple[Any, ...],
    rms_db_10ms: np.ndarray,
    *,
    media_samples: int | None = None,
    tail_silence_threshold_ms: int = STRETCHED_TAIL_THRESHOLD_MS,
    release_margin_sec: float = STRETCHED_TAIL_RELEASE_SEC,
    min_word_ms: int = 20,
) -> list[Any]:
    """Pull stretched ASR word ends out of trailing 10 ms silence.

    The activity floor is the 10th percentile of the RMS envelope plus
    8 dB. Completely silent or uniform audio returns the words untouched.
    """
    items = list(words)
    if not items:
        return items
    _values, active = _rms_activity(rms_db_10ms)
    if active.size == 0 or not bool(np.any(active)):
        return items
    threshold_bins = max(
        1, int(np.ceil(tail_silence_threshold_ms / 10.0))
    )
    release_samples = int(round(release_margin_sec * SAMPLE_RATE))
    min_samples = max(1, int(round(min_word_ms * SAMPLE_RATE / 1000.0)))
    result: list[Any] = []
    for word in items:
        start = int(word.start_sample)
        end = int(word.end_sample)
        if end <= start:
            result.append(word)
            continue
        first_bin = max(0, start // BIN_SAMPLES)
        end_bin = min(active.size, int(np.ceil(end / BIN_SAMPLES)))
        if end_bin <= first_bin:
            result.append(word)
            continue
        active_indices = np.flatnonzero(
            active[first_bin:end_bin]
        )
        if active_indices.size == 0:
            result.append(word)
            continue
        last_active = first_bin + int(active_indices[-1])
        trailing_bins = (end_bin - 1) - last_active
        if trailing_bins < threshold_bins:
            result.append(word)
            continue
        active_end_sample = (last_active + 1) * BIN_SAMPLES
        new_end = active_end_sample + release_samples
        new_end = max(new_end, start + min_samples)
        if media_samples is not None:
            new_end = min(new_end, max(0, int(media_samples)))
        new_end = min(new_end, end)
        if new_end >= end:
            result.append(word)
            continue
        result.append(
            word.model_copy(update={"end_sample": int(new_end)})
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
    """Trim a dead silent tail >= threshold and return ``(start, end, fade)``."""
    start = max(0, int(start_sample))
    end = int(end_sample)
    if end <= start:
        return start, end, 0
    _values, active = _rms_activity(rms_db_10ms)
    if active.size == 0 or not bool(np.any(active)):
        return start, end, 0
    first_bin = max(0, start // BIN_SAMPLES)
    end_bin = min(active.size, int(np.ceil(end / BIN_SAMPLES)))
    if end_bin <= first_bin:
        return start, end, 0
    active_indices = np.flatnonzero(active[first_bin:end_bin])
    if active_indices.size == 0:
        return start, end, 0
    last_active = first_bin + int(active_indices[-1])
    trailing_bins = (end_bin - 1) - last_active
    if trailing_bins * 10 < dead_tail_threshold_ms:
        return start, end, 0
    new_end = (last_active + 1) * BIN_SAMPLES + int(
        round(release_margin_sec * SAMPLE_RATE)
    )
    new_end = max(start + 1, min(end, new_end))
    if media_samples is not None:
        new_end = min(new_end, max(start + 1, int(media_samples)))
    if new_end >= end:
        return start, end, 0
    fade_samples = min(
        int(round(fade_ms * SAMPLE_RATE / 1000.0)),
        max(0, new_end - start),
    )
    return start, new_end, fade_samples


clamp_stretched_word_ends = clamp_stretched_word_bounds
clamp_stretched_words = clamp_stretched_word_bounds
clamp_words_to_speech_end = clamp_stretched_word_bounds
clamp_word_bounds_to_rms = clamp_stretched_word_bounds
prune_dead_tail_bounds = trim_dead_tail_bounds


def estimate_hf_noise_floor_db(hf_rms_db_10ms: np.ndarray) -> float:
    """Estimate the room floor in the fricative band.

    Digital silence is ignored and the result is clamped to
    ``[-75.0, -52.0]`` dBFS so a quiet room cannot make every ``/s/``
    look like speech.
    """
    values = np.asarray(hf_rms_db_10ms, dtype=np.float64)
    if values.ndim != 1:
        raise ValueError("hf_rms_db_10ms must be a 1-D array")
    finite = values[np.isfinite(values)]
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
    values = np.asarray(rms_db_10ms, dtype=np.float64)
    if values.ndim != 1 or values.size == 0 or end_sec <= start_sec:
        return _fallback_valley(start_sec, end_sec)

    start_index = max(0, int(round(start_sec * 100)))
    end_index = min(values.size, int(round(end_sec * 100)))
    if end_index <= start_index:
        return _fallback_valley(start_sec, end_sec)

    window = values[start_index:end_index]
    finite = window[np.isfinite(window)]
    if finite.size == 0:
        return _fallback_valley(start_sec, end_sec)
    window = np.where(np.isfinite(window), window, float(np.min(finite)))

    min_db = float(np.min(window))
    plateau_threshold = min_db + 2.0
    low = window <= plateau_threshold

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
        run for run in runs if any(pos in min_positions for pos in range(run[0], run[1] + 1))
    ]
    if not candidates:
        candidates = runs
    run_start, run_end = max(
        candidates, key=lambda run: (run[1] - run[0], -run[0])
    )

    split_index = start_index + (run_start + run_end) // 2
    split_sec = split_index * BIN_SECONDS
    duration_ms = (run_end - run_start + 1) * BIN_SECONDS * 1000

    left = window[:run_start]
    right = window[run_end + 1 :]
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


def snap_clip_boundaries(
    start_sample: int,
    end_sample: int,
    rms_db_10ms: np.ndarray,
    *,
    noise_floor_db: float,
    media_samples: int,
    close_margin_db: float = 4.5,
    max_expand_left_ms: int = 120,
    max_expand_right_ms: int = 220,
    hf_rms_db_10ms: np.ndarray | None = None,
    hf_noise_floor_db: float | None = None,
) -> tuple[int, int, bool, bool]:
    """Expand external boundaries while either band is above its threshold.

    Broadband RMS protects voiced attacks and tails. The fricative band
    (2.5–7.5 kHz) protects quiet ``/s, z, f, ʃ/`` sounds that sit 20–30 dB
    below the vowel and would otherwise be cut by a broadband-only gate.
    """
    values = np.asarray(rms_db_10ms, dtype=np.float64)
    if values.ndim != 1 or values.size == 0:
        return start_sample, end_sample, False, False

    hf_values: np.ndarray | None = None
    if hf_rms_db_10ms is not None:
        candidate = np.asarray(hf_rms_db_10ms, dtype=np.float64)
        if candidate.ndim != 1:
            raise ValueError("hf_rms_db_10ms must be a 1-D array")
        if candidate.size:
            hf_values = candidate

    close_threshold = float(noise_floor_db) + close_margin_db
    hf_threshold: float | None = None
    if hf_values is not None:
        hf_floor = (
            estimate_hf_noise_floor_db(hf_values)
            if hf_noise_floor_db is None
            else float(hf_noise_floor_db)
        )
        hf_threshold = hf_floor + 9.0

    start_sample = max(0, min(int(start_sample), media_samples))
    end_sample = max(start_sample, min(int(end_sample), media_samples))

    def active(index: int) -> bool:
        if index < 0 or index >= values.size:
            return False
        value = values[index]
        if bool(np.isfinite(value) and value > close_threshold):
            return True
        if hf_values is None or hf_threshold is None or index >= hf_values.size:
            return False
        hf_value = hf_values[index]
        return bool(np.isfinite(hf_value) and hf_value > hf_threshold)

    left_limit = max(0, max_expand_left_ms // 10)
    right_limit = max(0, max_expand_right_ms // 10)
    new_start = start_sample
    new_end = end_sample

    start_bin = start_sample // BIN_SAMPLES
    if left_limit > 0 and active(start_bin):
        left_bins = 1
        index = start_bin - 1
        while left_bins < left_limit and active(index):
            left_bins += 1
            index -= 1
        new_start = max(0, start_sample - left_bins * BIN_SAMPLES)

    end_bin = max(0, (end_sample - 1) // BIN_SAMPLES)
    if right_limit > 0 and end_sample > 0 and active(end_bin):
        right_bins = 1
        index = end_bin + 1
        while right_bins < right_limit and active(index):
            right_bins += 1
            index += 1
        new_end = min(media_samples, end_sample + right_bins * BIN_SAMPLES)

    protected_left = new_start < start_sample
    protected_right = new_end > end_sample
    return new_start, new_end, protected_left, protected_right
