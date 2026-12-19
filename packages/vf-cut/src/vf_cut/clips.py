"""Atomic-clip detection: Recut-style silence gate with fricative protection."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .acoustic import (
    compute_hf_rms_db_10ms,
    estimate_hf_noise_floor_db,
    estimate_noise_floor_db,
    snap_clip_boundaries,
)
from .models import SAMPLE_RATE, AtomicClip

RMS_BIN_SECONDS = 0.01
RMS_BIN_SAMPLES_16K = 160
MIN_BREATH_SUBBLOCK_SEC = 0.400
DISCARD_LOW_VAD_SEC = 0.800
RMS_CLOSE_MARGIN_DB = 4.5
HF_FLOOR_MARGIN_DB = 6.0
HF_ACTIVE_MARGIN_DB = 9.0
LOW_VAD_PROB = 0.25
HARD_LOW_VAD_PROB = 0.18
GLITCH_BRIDGE_MAX_BINS = 2
GLITCH_BRIDGE_RMS_MARGIN_DB = 12.0
GLITCH_BRIDGE_HF_MARGIN_DB = 12.0
GLITCH_BRIDGE_MAX_VAD_PROB = 0.25


@dataclass(frozen=True, slots=True)
class _SnappedBlock:
    start: int
    end: int
    protected_left: bool
    protected_right: bool


def _rms_bin_to_16k(index: int) -> int:
    return max(0, int(index) * RMS_BIN_SAMPLES_16K)


def _rms_bin_to_48k(index: int) -> int:
    return max(0, int(index) * (SAMPLE_RATE // 100))


def _samples_16k_to_48k(sample: int) -> int:
    return (max(0, int(sample)) * SAMPLE_RATE) // 16000


def _call_vad(
    vad_fn: Callable[..., list[dict[str, int]]],
    audio: np.ndarray,
    options: Any,
) -> list[dict[str, int]]:
    try:
        return vad_fn(
            audio,
            vad_options=options,
            sampling_rate=16000,
        )
    except TypeError:
        try:
            return vad_fn(audio, options)
        except TypeError:
            return vad_fn(audio)


def _probability_bins(values: Any, n_bins: int) -> np.ndarray:
    probs = np.asarray(values, dtype=np.float64).reshape(-1)
    if probs.size == 0:
        return np.zeros(n_bins, dtype=np.float64)
    probs = np.nan_to_num(probs, nan=0.0, posinf=1.0, neginf=0.0)
    probs = np.clip(probs, 0.0, 1.0)
    if probs.size == n_bins:
        return probs
    indices = np.minimum(
        probs.size - 1,
        (np.arange(n_bins) * RMS_BIN_SAMPLES_16K) // 512,
    )
    return probs[indices]


def _legacy_vad_probabilities(
    vad_fn: Callable[..., list[dict[str, int]]],
    audio: np.ndarray,
    n_bins: int,
) -> np.ndarray:
    segments = _call_vad(vad_fn, audio, None)
    probs = np.zeros(n_bins, dtype=np.float64)
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        try:
            start = int(segment["start"])
            end = int(segment["end"])
        except (KeyError, TypeError, ValueError):
            continue
        start_bin = max(0, min(n_bins, start // RMS_BIN_SAMPLES_16K))
        end_bin = max(
            start_bin + 1,
            min(
                n_bins,
                (max(start, end) + RMS_BIN_SAMPLES_16K - 1)
                // RMS_BIN_SAMPLES_16K,
            ),
        )
        probs[start_bin:end_bin] = 1.0
    return probs


def _silero_probabilities(audio: np.ndarray) -> np.ndarray:
    try:
        from faster_whisper.vad import get_vad_model
    except Exception as exc:  # pragma: no cover - depends on installation
        raise RuntimeError(
            "silero_vad_unavailable: install faster-whisper with its VAD assets"
        ) from exc
    model = get_vad_model()
    padded = audio.astype(np.float32, copy=False)
    remainder = (-padded.size) % 512
    if remainder:
        padded = np.pad(padded, (0, remainder))
    return np.asarray(model(padded), dtype=np.float64).reshape(-1)


def _vad_probabilities(
    audio: np.ndarray,
    n_bins: int,
    *,
    vad_probs_fn: Callable[[np.ndarray], np.ndarray] | None,
    vad_fn: Callable[..., list[dict[str, int]]] | None,
) -> np.ndarray:
    if vad_probs_fn is not None:
        return _probability_bins(vad_probs_fn(audio), n_bins)
    if vad_fn is not None:
        return _legacy_vad_probabilities(vad_fn, audio, n_bins)
    return _probability_bins(_silero_probabilities(audio), n_bins)


def _align_hf(hf_rms_db_10ms: np.ndarray, n_bins: int) -> np.ndarray:
    values = np.asarray(hf_rms_db_10ms, dtype=np.float64)
    if values.ndim != 1:
        raise ValueError("hf_rms_db_10ms must be one-dimensional")
    if values.size >= n_bins:
        return values[:n_bins]
    return np.pad(
        values,
        (0, n_bins - values.size),
        constant_values=-80.0,
    )


def _audible_intervals(
    silent: np.ndarray,
    *,
    min_silence_bins: int,
    min_audible_bins: int,
) -> list[tuple[int, int]]:
    intervals: list[tuple[int, int]] = []
    cursor = 0
    index = 0
    total = silent.size
    while index < total:
        if not silent[index]:
            index += 1
            continue
        run_start = index
        while index < total and silent[index]:
            index += 1
        if index - run_start >= min_silence_bins:
            if run_start - cursor >= min_audible_bins:
                intervals.append((cursor, run_start))
            cursor = index
    if total - cursor >= min_audible_bins:
        intervals.append((cursor, total))
    return intervals


def _bridge_isolated_glitches(
    silent: np.ndarray,
    rms: np.ndarray,
    hf: np.ndarray,
    probs: np.ndarray,
    *,
    noise_floor: float,
    hf_floor: float,
) -> np.ndarray:
    bridged = np.asarray(silent, dtype=bool).copy()
    total = bridged.size
    index = 0
    while index < total:
        if bridged[index]:
            index += 1
            continue
        run_start = index
        while index < total and not bridged[index]:
            index += 1
        run_end = index
        if run_end - run_start > GLITCH_BRIDGE_MAX_BINS:
            continue
        if run_start == 0 or run_end >= total:
            continue
        if not bridged[run_start - 1] or not bridged[run_end]:
            continue
        values = rms[run_start:run_end]
        hf_values = hf[run_start:run_end]
        prob_values = probs[run_start:run_end]
        if (
            np.all(values < noise_floor + GLITCH_BRIDGE_RMS_MARGIN_DB)
            and np.all(
                hf_values < hf_floor + GLITCH_BRIDGE_HF_MARGIN_DB
            )
            and np.all(prob_values < GLITCH_BRIDGE_MAX_VAD_PROB)
        ):
            bridged[run_start:run_end] = True
    return bridged


def _breath_split(
    interval: tuple[int, int],
    probs: np.ndarray,
    hf: np.ndarray,
    hf_floor: float,
    *,
    min_block_sec: float,
    min_breath_ms: int,
    max_vad_prob: float,
) -> list[tuple[int, int]]:
    start, end = interval
    if (end - start) * RMS_BIN_SECONDS <= min_block_sec:
        return [interval]
    if float(np.percentile(probs[start:end], 90)) < LOW_VAD_PROB:
        return [interval]

    min_breath_bins = max(1, int(round(min_breath_ms / 10.0)))
    min_sub_bins = max(
        1, int(round(MIN_BREATH_SUBBLOCK_SEC / RMS_BIN_SECONDS))
    )
    hf_limit = hf_floor + HF_FLOOR_MARGIN_DB
    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for index in range(start, end):
        is_breath = bool(
            probs[index] < max_vad_prob and hf[index] <= hf_limit
        )
        if is_breath and run_start is None:
            run_start = index
        elif not is_breath and run_start is not None:
            runs.append((run_start, index))
            run_start = None
    if run_start is not None:
        runs.append((run_start, end))

    cuts: list[int] = []
    for run_start, run_end in runs:
        if run_start <= start or run_end >= end:
            continue
        if run_end - run_start < min_breath_bins:
            continue
        midpoint = (run_start + run_end) // 2
        if midpoint - start < min_sub_bins or end - midpoint < min_sub_bins:
            continue
        cuts.append(midpoint)

    if not cuts:
        return [interval]

    pieces: list[tuple[int, int]] = []
    cursor = start
    for cut in sorted(set(cuts)):
        if cut - cursor < min_sub_bins or end - cut < min_sub_bins:
            continue
        pieces.append((cursor, cut))
        cursor = cut
    if end - cursor >= min_sub_bins:
        pieces.append((cursor, end))
    return pieces or [interval]


def _edge_active(
    index: int,
    rms: np.ndarray,
    hf: np.ndarray,
    *,
    noise_floor: float,
    hf_floor: float,
) -> bool:
    if index < 0 or index >= rms.size:
        return False
    value = rms[index]
    if bool(
        np.isfinite(value)
        and value > noise_floor + RMS_CLOSE_MARGIN_DB
    ):
        return True
    if index >= hf.size:
        return False
    hf_value = hf[index]
    return bool(
        np.isfinite(hf_value)
        and hf_value > hf_floor + HF_ACTIVE_MARGIN_DB
    )


def _snap_blocks(
    intervals: Sequence[tuple[int, int]],
    rms: np.ndarray,
    hf: np.ndarray,
    *,
    noise_floor: float,
    hf_floor: float,
    audio_size_48k: int,
) -> list[_SnappedBlock]:
    blocks: list[_SnappedBlock] = []
    bin_48k = SAMPLE_RATE // 100
    for start_bin, end_bin in intervals:
        original_start = _rms_bin_to_48k(start_bin)
        original_end = _rms_bin_to_48k(end_bin)
        start, end, protected_left, protected_right = snap_clip_boundaries(
            original_start,
            original_end,
            rms,
            noise_floor_db=noise_floor,
            media_samples=audio_size_48k,
            hf_rms_db_10ms=hf,
            hf_noise_floor_db=hf_floor,
        )
        left_bin = original_start // bin_48k - 1
        if start < original_start and not _edge_active(
            left_bin,
            rms,
            hf,
            noise_floor=noise_floor,
            hf_floor=hf_floor,
        ):
            start = original_start
            protected_left = False
        right_bin = (original_end - 1) // bin_48k + 1
        if end > original_end and not _edge_active(
            right_bin,
            rms,
            hf,
            noise_floor=noise_floor,
            hf_floor=hf_floor,
        ):
            end = original_end
            protected_right = False
        if end > start:
            blocks.append(
                _SnappedBlock(
                    start,
                    end,
                    protected_left,
                    protected_right,
                )
            )
    return blocks


def _resolve_overlaps(
    blocks: Sequence[_SnappedBlock],
) -> list[_SnappedBlock]:
    ordered = sorted(blocks, key=lambda item: (item.start, item.end))
    result: list[_SnappedBlock] = []
    for block in ordered:
        if block.end <= block.start:
            continue
        if result and block.start < result[-1].end:
            previous = result[-1]
            midpoint = (previous.end + block.start) // 2
            previous_end = max(previous.start, midpoint)
            block_start = max(block.start, midpoint)
            result[-1] = _SnappedBlock(
                previous.start,
                previous_end,
                previous.protected_left,
                previous.protected_right,
            )
            if block_start < block.end:
                result.append(
                    _SnappedBlock(
                        block_start,
                        block.end,
                        block.protected_left,
                        block.protected_right,
                    )
                )
        else:
            result.append(block)
    return [block for block in result if block.end > block.start]


def detect_atomic_clips(
    audio_16k: np.ndarray,
    rms_db_10ms: np.ndarray,
    *,
    silence_threshold_db: float | None = None,
    min_silence_ms: int = 300,
    min_audible_ms: int = 180,
    breath_split_min_block_sec: float = 5.0,
    breath_split_min_ms: int = 220,
    breath_max_vad_prob: float = 0.12,
    vad_probs_fn: Callable[[np.ndarray], np.ndarray] | None = None,
    non_speech_min_sec: float = 1.2,
    non_speech_min_db: float = -24.0,
    vad_threshold: float = 0.30,
    vad_fn: Callable[..., list[dict[str, int]]] | None = None,
    av_start_offset_sec: float = 0.0,
) -> list[AtomicClip]:
    """Detect speech and loud non-speech clips before transcription.

    The returned clips are in 48 kHz samples, ordered and non-overlapping.
    The gate combines broadband RMS with a 2.5–7.5 kHz fricative band, so a
    quiet final ``/s/`` keeps the block open. ``vad_threshold`` remains only
    for API compatibility during the v3.1 transition.
    """
    del vad_threshold

    audio = np.asarray(audio_16k, dtype=np.float32)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be one-dimensional")
    if audio.size == 0:
        return []
    if min_silence_ms < 0 or min_audible_ms < 0:
        raise ValueError("invalid atomic clip thresholds")
    if breath_split_min_block_sec < 0 or breath_split_min_ms < 0:
        raise ValueError("invalid breath split thresholds")
    if not 0.0 <= breath_max_vad_prob <= 1.0:
        raise ValueError("breath_max_vad_prob must be in 0..1")
    if non_speech_min_sec < 0:
        raise ValueError("non_speech_min_sec must be >= 0")

    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    if rms.ndim != 1:
        raise ValueError("rms_db_10ms must be one-dimensional")
    if rms.size == 0:
        return []

    noise_floor = estimate_noise_floor_db(rms)
    hf = _align_hf(compute_hf_rms_db_10ms(audio), rms.size)
    hf_floor = estimate_hf_noise_floor_db(hf)
    threshold = (
        float(silence_threshold_db)
        if silence_threshold_db is not None
        else max(noise_floor + 10.0, -42.0)
    )
    hf_threshold = hf_floor + HF_ACTIVE_MARGIN_DB
    rms_silent = ~np.isfinite(rms) | (rms <= threshold)
    hf_silent = ~np.isfinite(hf) | (hf <= hf_threshold)
    silent = rms_silent & hf_silent
    probs = _vad_probabilities(
        audio,
        rms.size,
        vad_probs_fn=vad_probs_fn,
        vad_fn=vad_fn,
    )
    silent = _bridge_isolated_glitches(
        silent,
        rms,
        hf,
        probs,
        noise_floor=noise_floor,
        hf_floor=hf_floor,
    )

    intervals = _audible_intervals(
        silent,
        min_silence_bins=max(0, int(round(min_silence_ms / 10.0))),
        min_audible_bins=max(1, int(round(min_audible_ms / 10.0))),
    )
    if not intervals:
        return []

    split: list[tuple[int, int]] = []
    for interval in intervals:
        split.extend(
            _breath_split(
                interval,
                probs,
                hf,
                hf_floor,
                min_block_sec=breath_split_min_block_sec,
                min_breath_ms=breath_split_min_ms,
                max_vad_prob=breath_max_vad_prob,
            )
        )

    audio_size_48k = _samples_16k_to_48k(audio.size)
    blocks = _resolve_overlaps(
        _snap_blocks(
            split,
            rms,
            hf,
            noise_floor=noise_floor,
            hf_floor=hf_floor,
            audio_size_48k=audio_size_48k,
        )
    )

    clips: list[AtomicClip] = []
    bin_48k = SAMPLE_RATE // 100
    offset_sec = max(-0.5, min(float(av_start_offset_sec), 0.5))
    offset_samples = int(round(offset_sec * SAMPLE_RATE))
    last_end = 0
    for block in blocks:
        start_bin = max(0, min(rms.size - 1, block.start // bin_48k))
        end_bin = max(
            start_bin + 1,
            min(rms.size, block.end // bin_48k + 1),
        )
        values = rms[start_bin:end_bin]
        finite = values[np.isfinite(values)]
        peak = float(np.max(finite)) if finite.size else -80.0
        clip_start = max(
            last_end,
            min(audio_size_48k - 1, block.start + offset_samples),
        )
        clip_end = max(
            clip_start + 1,
            min(audio_size_48k, block.end + offset_samples),
        )
        if clip_end <= clip_start:
            continue
        last_end = clip_end
        duration = (clip_end - clip_start) / SAMPLE_RATE
        block_probs = probs[start_bin:end_bin]
        vad_prob = (
            float(np.percentile(block_probs, 90))
            if block_probs.size
            else 0.0
        )
        if (
            vad_prob < LOW_VAD_PROB
            and duration >= non_speech_min_sec
            and peak >= non_speech_min_db
        ):
            kind = "non_speech_audio"
            flags = ["NON_SPEECH_AUDIO"]
        elif (
            vad_prob < HARD_LOW_VAD_PROB
            or (
                vad_prob < LOW_VAD_PROB
                and duration < DISCARD_LOW_VAD_SEC
            )
        ):
            continue
        else:
            kind = "speech"
            flags = []
        clips.append(
            AtomicClip(
                clip_id=len(clips),
                kind=kind,  # type: ignore[arg-type]
                start_sample=clip_start,
                end_sample=clip_end,
                peak_db=peak,
                flags=flags,  # type: ignore[arg-type]
                vad_speech_prob=vad_prob,
                protected_left=block.protected_left,
                protected_right=block.protected_right,
            )
        )
    return clips
