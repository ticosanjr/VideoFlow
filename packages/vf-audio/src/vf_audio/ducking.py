"""Speech intervals, smooth ducking keyframes and music loop segments."""

from __future__ import annotations

import math
import wave
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
from vf_core.audio import read_wav_mono_float32
from vf_core.contracts import AudioEnvelope, EditedTranscript
from vf_core.kdenlive import enforce_ducking_keyframe_spacing


def _decode_envelope_values(
    raw: bytes,
    *,
    sample_width: int,
    channels: int,
) -> np.ndarray | None:
    if sample_width == 2:
        values = np.frombuffer(raw, dtype="<i2").astype(np.float64)
        values /= 32768.0
    elif sample_width == 1:
        values = (
            np.frombuffer(raw, dtype=np.uint8).astype(np.float64)
            - 128.0
        ) / 128.0
    elif sample_width == 4:
        values = np.frombuffer(raw, dtype="<i4").astype(np.float64)
        values /= 2147483648.0
    else:
        raise ValueError("unsupported_audio_sample_width")
    usable = (values.size // channels) * channels
    if usable <= 0:
        return None
    return values[:usable].reshape(-1, channels)


def build_audio_envelope_from_wav(
    wav_path: Path,
    *,
    hop_ms: int = 10,
) -> AudioEnvelope:
    """Compute a 10 ms RMS envelope from a PCM dialogue WAV (streaming)."""
    source = Path(wav_path)
    hop = int(hop_ms)
    if hop <= 0:
        raise ValueError("invalid_hop_ms")
    with wave.open(str(source), "rb") as reader:
        channels = int(reader.getnchannels())
        sample_width = int(reader.getsampwidth())
        frame_rate = int(reader.getframerate())
        total_frames = int(reader.getnframes())
        if channels <= 0 or frame_rate <= 0 or total_frames <= 0:
            raise ValueError("invalid_audio_asset")
        bin_frames = max(1, int(round(frame_rate * hop / 1000.0)))
        bins_per_chunk = 1000
        chunk_frames = bin_frames * bins_per_chunk
        bins: list[float] = []
        while True:
            raw = reader.readframes(chunk_frames)
            if not raw:
                break
            frames = _decode_envelope_values(
                raw,
                sample_width=sample_width,
                channels=channels,
            )
            if frames is None:
                continue
            frame_count = frames.shape[0]
            full_bins = frame_count // bin_frames
            if full_bins > 0:
                blocks = frames[: full_bins * bin_frames].reshape(
                    full_bins,
                    bin_frames,
                    channels,
                )
                rms_values = np.sqrt(
                    np.mean(blocks * blocks, axis=(1, 2))
                )
                db_values = np.maximum(
                    -120.0,
                    20.0 * np.log10(np.maximum(rms_values, 1e-9)),
                )
                bins.extend(round(float(value), 3) for value in db_values)
            tail_frames = frame_count - full_bins * bin_frames
            if tail_frames > 0:
                tail = frames[full_bins * bin_frames :]
                rms_tail = float(np.sqrt(np.mean(tail * tail)))
                db_tail = max(
                    -120.0,
                    20.0 * math.log10(max(rms_tail, 1e-9)),
                )
                bins.append(round(db_tail, 3))
    if not bins:
        raise ValueError("invalid_audio_asset")
    values = np.asarray(bins, dtype=np.float64)
    valid = values[values > -75.0]
    if valid.size == 0:
        noise_floor = -65.0
    else:
        noise_floor = float(
            max(-65.0, min(float(np.percentile(valid, 8.0)), -45.0))
        )
    return AudioEnvelope(
        sample_rate=frame_rate,
        hop_ms=hop,
        noise_floor_db=round(noise_floor, 3),
        rms_db_10ms=bins,
    )


def _transcript_speech_intervals(
    transcript: EditedTranscript,
    merge_pause_sec: float,
) -> list[tuple[float, float]]:
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    intervals: list[tuple[float, float]] = []
    for sentence in sentences:
        start = float(sentence.edited_start_sec)
        end = float(sentence.edited_end_sec)
        if end <= start:
            continue
        if intervals and start - intervals[-1][1] < merge_pause_sec:
            previous_start, previous_end = intervals[-1]
            intervals[-1] = (previous_start, max(previous_end, end))
        else:
            intervals.append((start, end))
    return intervals


def _has_meaningful_pauses(
    intervals: Sequence[tuple[float, float]],
    *,
    clip_start_sec: float,
    clip_end_sec: float,
    edge_margin_sec: float = 0.05,
) -> bool:
    clipped: list[tuple[float, float]] = []
    for raw_start, raw_end in sorted(intervals):
        start = max(float(clip_start_sec), float(raw_start))
        end = min(float(clip_end_sec), float(raw_end))
        if end <= start + 1e-9:
            continue
        if clipped and start <= clipped[-1][1] + 1e-9:
            clipped[-1] = (clipped[-1][0], max(clipped[-1][1], end))
        else:
            clipped.append((start, end))
    if not clipped:
        return False
    if len(clipped) >= 2:
        return True
    start, end = clipped[0]
    return (
        start > float(clip_start_sec) + edge_margin_sec + 1e-9
        or end < float(clip_end_sec) - edge_margin_sec - 1e-9
    )


def build_speech_intervals(
    transcript: EditedTranscript,
    *,
    merge_pause_sec: float = 0.40,
    audio_envelope: AudioEnvelope | None = None,
) -> list[tuple[float, float]]:
    """Merge sentence bounds separated by pauses below the threshold.

    With a non-empty ``audio_envelope``, speech spans come from the
    edited RMS bins (real pauses at/below noise floor + 6 dB); when the
    envelope has no meaningful long pauses, the transcript intervals
    are used as fallback with the same threshold.
    """
    transcript_intervals = _transcript_speech_intervals(
        transcript,
        merge_pause_sec,
    )
    if audio_envelope is not None and audio_envelope.rms_db_10ms:
        envelope_duration = (
            len(audio_envelope.rms_db_10ms)
            * max(1, int(audio_envelope.hop_ms))
            / 1000.0
        )
        duration = max(
            float(transcript.edited_duration_sec),
            envelope_duration,
        )
        derived = _speech_intervals_from_envelope(
            audio_envelope,
            clip_start_sec=0.0,
            clip_end_sec=duration,
        )
        if derived:
            envelope_has_pauses = _has_meaningful_pauses(
                derived,
                clip_start_sec=0.0,
                clip_end_sec=duration,
            )
            transcript_has_pauses = _has_meaningful_pauses(
                transcript_intervals,
                clip_start_sec=0.0,
                clip_end_sec=duration,
            )
            if envelope_has_pauses or not transcript_has_pauses:
                return derived
            return transcript_intervals
    return transcript_intervals


def _merge_relative_intervals(
    intervals: Sequence[tuple[float, float]],
    *,
    clip_duration_sec: float,
) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        clipped_start = max(0.0, start)
        clipped_end = min(clip_duration_sec, end)
        if clipped_end <= clipped_start:
            continue
        if merged and clipped_start <= merged[-1][1]:
            merged[-1] = (
                merged[-1][0],
                max(merged[-1][1], clipped_end),
            )
        else:
            merged.append((clipped_start, clipped_end))
    return merged


def analyze_sfx_envelope(wav_path: Path) -> tuple[float, float]:
    """Return (leading_silence_sec, peak_offset_after_trim_sec).

    RMS 10 ms bins over the mono signal; silence floor is the 10th
    percentile + 8 dB. Silent input (peak <= -70 dBFS) returns
    ``(0.0, 0.0)``. Peak offset is measured from the trim point
    ``max(0, leading - 0.015)``.
    """
    try:
        audio, sample_rate = read_wav_mono_float32(wav_path)
    except Exception:  # noqa: BLE001 - envelope is best-effort
        return 0.0, 0.0
    audio = np.asarray(audio, dtype=np.float64).reshape(-1)
    if audio.size == 0 or sample_rate <= 0:
        return 0.0, 0.0
    bin_len = max(1, int(round(sample_rate * 0.010)))
    usable = (audio.size // bin_len) * bin_len
    if usable <= 0:
        return 0.0, 0.0
    frames = audio[:usable].reshape(-1, bin_len)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0)
    if float(db.max()) <= -70.0:
        return 0.0, 0.0
    floor_db = float(np.percentile(db, 10))
    threshold_db = floor_db + 8.0
    bin_sec = bin_len / float(sample_rate)
    active = np.flatnonzero(db > threshold_db)
    if active.size == 0:
        return 0.0, 0.0
    leading = int(active[0]) * bin_sec
    peak_bin = int(np.argmax(db))
    trim_start = max(0.0, leading - 0.015)
    peak_offset = max(0.0, peak_bin * bin_sec - trim_start)
    return round(float(leading), 6), round(float(peak_offset), 6)


def _envelope_energy_runs(
    envelope: AudioEnvelope,
    *,
    above: bool,
) -> list[tuple[float, float]]:
    """Return contiguous RMS-bin runs above/below the speech threshold."""
    if not envelope.rms_db_10ms:
        return []
    hop_sec = max(1, int(envelope.hop_ms)) / 1000.0
    threshold = float(envelope.noise_floor_db) + 6.0
    runs: list[tuple[float, float]] = []
    run_start: float | None = None
    run_end = 0.0
    for index, db in enumerate(envelope.rms_db_10ms):
        value = float(db)
        active = value > threshold if above else value <= threshold
        if active:
            bin_start = index * hop_sec
            if run_start is None:
                run_start = bin_start
            run_end = bin_start + hop_sec
        elif run_start is not None:
            runs.append((run_start, run_end))
            run_start = None
    if run_start is not None:
        runs.append((run_start, run_end))
    return runs


def _speech_intervals_from_envelope(
    envelope: AudioEnvelope,
    *,
    clip_start_sec: float,
    clip_end_sec: float,
) -> list[tuple[float, float]]:
    """Speech spans from edited RMS bins above the noise floor."""
    # Real pauses: bins at/below noise floor + 6 dB split speech
    # (shorter blips are merged back below).
    raw = _envelope_energy_runs(envelope, above=True)
    merged: list[tuple[float, float]] = []
    for seg_start, seg_end in raw:
        seg_start = max(seg_start, clip_start_sec)
        seg_end = min(seg_end, clip_end_sec)
        if seg_end <= seg_start:
            continue
        # Pauses shorter than 0.90 s stay ducked (no pumping):
        # base gain only returns after a real >= 0.90 s pause.
        if merged and seg_start - merged[-1][1] < 0.90:
            merged[-1] = (merged[-1][0], max(merged[-1][1], seg_end))
        else:
            merged.append((seg_start, seg_end))
    if merged and 0.0 < clip_end_sec - merged[-1][1] < 0.50:
        # No rise into base gain in the last 0.50 s (fadeout zone).
        merged[-1] = (merged[-1][0], float(clip_end_sec))
    return merged


def _envelope_low_energy_runs(
    envelope: AudioEnvelope,
    *,
    clip_start_sec: float,
    clip_end_sec: float,
    min_duration_sec: float = 0.28,
) -> list[tuple[float, float]]:
    """Return clip-relative low-energy runs (pauses/breaths) >= min duration."""
    if not envelope.rms_db_10ms:
        return []
    raw_runs = _envelope_energy_runs(envelope, above=False)
    runs: list[tuple[float, float]] = []
    for start, end in raw_runs:
        clipped_start = max(clip_start_sec, start)
        clipped_end = min(clip_end_sec, end)
        if clipped_end - clipped_start >= min_duration_sec - 1e-9:
            runs.append(
                (
                    clipped_start - clip_start_sec,
                    clipped_end - clip_start_sec,
                )
            )
    return runs


def merge_ducking_windows(
    windows: Sequence[Sequence[float]],
    gap_sec: float = 0.25,
    *,
    strict: bool = False,
    gap: float | None = None,
    min_gap_sec: float | None = None,
    max_gap_sec: float | None = None,
) -> list[tuple[float, ...]]:
    """Merge overlapping/touching windows with gap smaller than ``gap_sec``.

    Two or three-element windows are supported; when gains are present
    (``(start, end, gain_db)``) the merged plateau keeps the lowest gain
    (largest attenuation). Ordering is deterministic (sorted by start).
    """
    for alias in (gap, min_gap_sec, max_gap_sec):
        if alias is not None:
            gap_sec = float(alias)
            break
    threshold = max(0.0, float(gap_sec))
    parsed: list[tuple[float, float, float | None]] = []
    previous_start: float | None = None
    has_gain = False
    for raw in windows:
        values = list(raw)
        if len(values) < 2:
            if strict:
                raise ValueError("invalid_ducking_window")
            continue
        start = float(values[0])
        end = float(values[1])
        gain: float | None = None
        if len(values) >= 3 and values[2] is not None:
            gain = float(values[2])
            has_gain = True
        if not math.isfinite(start) or not math.isfinite(end):
            if strict:
                raise ValueError("invalid_ducking_window")
            continue
        if gain is not None and not math.isfinite(gain):
            if strict:
                raise ValueError("invalid_ducking_window")
            gain = None
        if end < start:
            if strict:
                raise ValueError("invalid_ducking_window")
            start, end = end, start
        if strict and previous_start is not None and start < previous_start - 1e-9:
            raise ValueError("ducking_windows_out_of_order")
        previous_start = start
        parsed.append((start, end, gain))
    if not parsed:
        return []
    ordered = sorted(parsed, key=lambda item: (item[0], item[1]))
    merged: list[list[float | None]] = []
    for start, end, gain in ordered:
        if (
            merged
            and start - float(merged[-1][1] or 0.0) < threshold - 1e-12
        ):
            merged[-1][1] = max(float(merged[-1][1] or 0.0), end)
            current_gain = merged[-1][2]
            if gain is not None:
                if current_gain is None:
                    merged[-1][2] = gain
                else:
                    merged[-1][2] = min(float(current_gain), gain)
        else:
            merged.append([start, end, gain])
    if has_gain:
        return [
            (
                float(item[0]),
                float(item[1]),
                float(item[2]) if item[2] is not None else 0.0,
            )
            for item in merged
        ]
    return [(float(item[0]), float(item[1])) for item in merged]


def _keyframe_global_point(
    raw: Mapping[str, object],
    *,
    fps: float,
) -> tuple[float, float] | None:
    db_raw = raw.get("db", raw.get("gain_db"))
    if isinstance(db_raw, bool):
        return None
    try:
        db = float(db_raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(db):
        return None
    if "frame_offset" in raw and raw.get("frame_offset") is not None:
        try:
            frame = float(raw.get("frame_offset"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        if not math.isfinite(frame):
            return None
        return frame / fps, db
    for key in ("time_sec", "time", "t"):
        if key in raw and raw.get(key) is not None:
            try:
                value = float(raw.get(key))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return None
            if not math.isfinite(value):
                return None
            return value, db
    return None


def slice_keyframes_for_clip(
    keyframes: Sequence[Mapping[str, object]],
    clip_start_sec: float | None = None,
    clip_end_sec: float | None = None,
    *,
    clip_duration_sec: float | None = None,
    start_sec: float | None = None,
    end_sec: float | None = None,
    duration_sec: float | None = None,
    fps_num: int = 30,
    fps_den: int = 1,
    base_gain_db: float | None = None,
    strict: bool = False,
) -> list[dict[str, object]]:
    """Slice global volume keyframes to one local clip interval.

    Boundary values are linearly interpolated and anchored at local
    frame ``0`` and at the clip ``out`` frame (``duration_frames - 1``).
    """
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("invalid_fps")
    raw_start = clip_start_sec if clip_start_sec is not None else start_sec
    if raw_start is None:
        raise ValueError("missing_clip_bounds")
    start_sec_value = float(raw_start)
    raw_end = clip_end_sec if clip_end_sec is not None else end_sec
    if raw_end is None:
        duration = (
            clip_duration_sec
            if clip_duration_sec is not None
            else duration_sec
        )
        if duration is None:
            raise ValueError("missing_clip_bounds")
        end_sec_value = start_sec_value + float(duration)
    else:
        end_sec_value = float(raw_end)
    if not math.isfinite(start_sec_value) or not math.isfinite(end_sec_value):
        raise ValueError("invalid_clip_bounds")
    if end_sec_value <= start_sec_value:
        raise ValueError("invalid_clip_bounds")
    fps = fps_num / fps_den
    start_frame = int(round(start_sec_value * fps))
    end_frame = int(round(end_sec_value * fps))
    duration_frames = max(1, end_frame - start_frame)
    last_frame = duration_frames - 1

    points: list[tuple[float, float]] = []
    for raw in keyframes:
        if not isinstance(raw, Mapping):
            continue
        point = _keyframe_global_point(raw, fps=fps)
        if point is None:
            continue
        if strict and points and point[0] <= points[-1][0] + 1e-12:
            raise ValueError("ducking_keyframes_out_of_order")
        points.append(point)
    if not points:
        if base_gain_db is None:
            return []
        value = round(float(base_gain_db), 2)
        if duration_frames <= 1:
            return [{"frame_offset": 0, "db": value}]
        return [
            {"frame_offset": 0, "db": value},
            {"frame_offset": last_frame, "db": value},
        ]
    points.sort(key=lambda item: item[0])

    def _sample(at_sec: float) -> float:
        if at_sec <= points[0][0]:
            return points[0][1]
        if at_sec >= points[-1][0]:
            return points[-1][1]
        for (t0, db0), (t1, db1) in zip(points, points[1:], strict=False):
            if t0 <= at_sec <= t1:
                if t1 <= t0 + 1e-12:
                    return db1
                fraction = (at_sec - t0) / (t1 - t0)
                return db0 + (db1 - db0) * fraction
        return points[-1][1]

    by_offset: dict[int, float] = {0: _sample(start_sec_value)}
    if last_frame > 0:
        by_offset[last_frame] = _sample(end_sec_value)
    for time_sec, db in points:
        if time_sec <= start_sec_value + 1e-9 or time_sec >= end_sec_value - 1e-9:
            continue
        offset = int(round((time_sec - start_sec_value) * fps))
        if 0 < offset < last_frame:
            by_offset[offset] = db
    spaced = enforce_ducking_keyframe_spacing(
        [(offset, by_offset[offset]) for offset in sorted(by_offset)],
        duration_frames=duration_frames,
        fps_num=fps_num,
        fps_den=fps_den,
    )
    return [
        {"frame_offset": offset, "db": round(float(db), 2)}
        for offset, db in spaced
    ]


def _sanitize_ducking_keyframes(
    points: Sequence[tuple[float, float]],
    *,
    duration_frames: int,
    fps: float,
    base_gain_db: float,
    close_last: bool,
) -> list[dict[str, object]]:
    """Quantize points to frames enforcing the >=3-frame / 3 dB rule."""
    max_frame = max(0, int(duration_frames) - 1)
    min_gap_frames = max(3, int(math.ceil(0.05 * fps - 1e-9)))
    by_frame: dict[int, float] = {}
    for moment, db in sorted(points, key=lambda item: (item[0], item[1])):
        frame = min(max_frame, max(0, int(round(float(moment) * fps))))
        value = float(db)
        if frame in by_frame:
            by_frame[frame] = min(by_frame[frame], value)
        else:
            by_frame[frame] = value
    ordered = [[frame, by_frame[frame]] for frame in sorted(by_frame)]
    if not ordered:
        ordered = [[0, float(base_gain_db)]]
    result: list[list[float]] = []
    for frame, value in ordered:
        frame_i = int(frame)
        value_f = float(value)
        if not result:
            result.append([frame_i, value_f])
            continue
        previous_frame = int(result[-1][0])
        previous_value = float(result[-1][1])
        if frame_i <= previous_frame:
            result[-1][1] = (
                min(previous_value, value_f)
                if value_f < previous_value
                else previous_value
            )
            continue
        if (
            abs(value_f - previous_value) > 3.0 + 1e-9
            and frame_i - previous_frame < min_gap_frames
        ):
            shifted = previous_frame + min_gap_frames
            if shifted <= max_frame:
                frame_i = shifted
            else:
                result[-1][1] = (
                    min(previous_value, value_f)
                    if value_f < previous_value
                    else previous_value
                )
                continue
        if result and frame_i <= int(result[-1][0]):
            result[-1][1] = min(float(result[-1][1]), value_f)
            continue
        result.append([frame_i, value_f])
    if result and result[0][0] > 0:
        result.insert(0, [0, float(base_gain_db)])
    if (
        close_last
        and max_frame > 0
        and result[-1][0] < max_frame
        and abs(float(result[-1][1]) - float(base_gain_db)) > 1e-9
    ):
        result.append([max_frame, float(result[-1][1])])
    return [
        {"frame_offset": int(frame), "db": round(float(db), 2)}
        for frame, db in result
    ]


def _quantize_keyframes(
    points: Sequence[tuple[float, float]],
    *,
    duration_frames: int,
    fps: float,
    base_gain_db: float,
    close_last: bool,
) -> list[dict[str, object]]:
    return _sanitize_ducking_keyframes(
        points,
        duration_frames=duration_frames,
        fps=fps,
        base_gain_db=base_gain_db,
        close_last=close_last,
    )


def _bounded_point(
    moment: float,
    db: float,
    *,
    clip_duration_sec: float,
    envelope_lo: float,
    envelope_hi: float,
) -> tuple[float, float]:
    clamped = max(0.0, min(clip_duration_sec, moment))
    bounded_db = max(envelope_lo, min(envelope_hi, float(db)))
    return clamped, bounded_db


def _resolve_effective_intervals(
    speech_intervals: Sequence[tuple[float, float]],
    *,
    clip_timeline_start_sec: float,
    clip_duration_sec: float,
    audio_envelope: AudioEnvelope | None,
) -> list[tuple[float, float]]:
    effective_intervals = speech_intervals
    if audio_envelope is not None and audio_envelope.rms_db_10ms:
        clip_end_global = clip_timeline_start_sec + clip_duration_sec
        envelope_intervals = _speech_intervals_from_envelope(
            audio_envelope,
            clip_start_sec=clip_timeline_start_sec,
            clip_end_sec=clip_end_global,
        )
        if envelope_intervals:
            envelope_has_pauses = _has_meaningful_pauses(
                envelope_intervals,
                clip_start_sec=clip_timeline_start_sec,
                clip_end_sec=clip_end_global,
            )
            transcript_has_pauses = _has_meaningful_pauses(
                speech_intervals,
                clip_start_sec=clip_timeline_start_sec,
                clip_end_sec=clip_end_global,
            )
            if envelope_has_pauses or not transcript_has_pauses:
                effective_intervals = envelope_intervals
    relative = [
        (start - clip_timeline_start_sec, end - clip_timeline_start_sec)
        for start, end in effective_intervals
    ]
    return _merge_relative_intervals(
        relative,
        clip_duration_sec=clip_duration_sec,
    )


def _merge_anti_pumping_intervals(
    intervals: Sequence[tuple[float, float]],
    *,
    clip_duration_sec: float,
) -> list[tuple[float, float]]:
    merged_unified: list[tuple[float, float]] = []
    for start, end in intervals:
        if merged_unified and start - merged_unified[-1][1] < 0.90:
            prev_start, prev_end = merged_unified[-1]
            merged_unified[-1] = (prev_start, max(prev_end, end))
        else:
            merged_unified.append((start, end))
    merged = [
        (float(win[0]), float(win[1]))
        for win in merge_ducking_windows(merged_unified, gap_sec=0.0)
    ]
    if merged and clip_duration_sec - merged[-1][1] < 0.50:
        merged[-1] = (merged[-1][0], clip_duration_sec)
    return merged


def _build_base_ducking_points(
    intervals: Sequence[tuple[float, float]],
    *,
    clip_duration_sec: float,
    base_gain_db: float,
    duck_gain_db: float,
    ramp_down_sec: float,
    ramp_up_sec: float,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    envelope_lo = min(float(base_gain_db), float(duck_gain_db))
    envelope_hi = max(float(base_gain_db), float(duck_gain_db))
    points: list[tuple[float, float]] = []
    main_ramp_windows: list[tuple[float, float]] = []

    def add(moment: float, db: float) -> None:
        points.append(
            _bounded_point(
                moment,
                db,
                clip_duration_sec=clip_duration_sec,
                envelope_lo=envelope_lo,
                envelope_hi=envelope_hi,
            )
        )

    if not intervals:
        add(0.0, base_gain_db)
    else:
        initial_db = duck_gain_db if intervals[0][0] <= ramp_down_sec else base_gain_db
        add(0.0, initial_db)
        for index, (start, end) in enumerate(intervals):
            if not (index == 0 and start <= ramp_down_sec):
                ramp_start = max(0.0, start - ramp_down_sec)
                if start > ramp_start + 1e-9:
                    main_ramp_windows.append((ramp_start, start))
                add(start - ramp_down_sec, base_gain_db)
                add(start, duck_gain_db)
            add(end, duck_gain_db)
            up_end = end + ramp_up_sec
            if index + 1 < len(intervals):
                up_end = min(
                    up_end,
                    intervals[index + 1][0] - ramp_down_sec,
                )
            up_end = min(up_end, clip_duration_sec)
            if up_end > end:
                main_ramp_windows.append((end, up_end))
                add(up_end, base_gain_db)
    return points, main_ramp_windows


def _breathing_points(
    window_start: float,
    window_end: float,
    *,
    clip_timeline_start_sec: float,
    clip_duration_sec: float,
    duck_gain_db: float,
    elevated_db: float,
    envelope_lo: float,
    envelope_hi: float,
    min_length: float,
) -> list[tuple[float, float]]:
    start = max(0.0, float(window_start))
    end = min(clip_duration_sec, float(window_end))
    if clip_timeline_start_sec <= 1e-9 and start < 1.0 - 1e-9:
        start = 1.0
    length = end - start
    if length < min_length - 1e-9:
        return []
    ramp = min(0.18, max(0.05, length * 0.25))
    plateau = max(0.0, length - 2.0 * ramp)
    points = [
        _bounded_point(
            start,
            duck_gain_db,
            clip_duration_sec=clip_duration_sec,
            envelope_lo=envelope_lo,
            envelope_hi=envelope_hi,
        ),
        _bounded_point(
            start + ramp,
            elevated_db,
            clip_duration_sec=clip_duration_sec,
            envelope_lo=envelope_lo,
            envelope_hi=envelope_hi,
        ),
    ]
    if plateau > 0.01:
        points.append(
            _bounded_point(
                end - ramp,
                elevated_db,
                clip_duration_sec=clip_duration_sec,
                envelope_lo=envelope_lo,
                envelope_hi=envelope_hi,
            )
        )
    points.append(
        _bounded_point(
            end,
            duck_gain_db,
            clip_duration_sec=clip_duration_sec,
            envelope_lo=envelope_lo,
            envelope_hi=envelope_hi,
        )
    )
    return points


def _collect_tight_breathing_windows(
    *,
    ducking_mode: str,
    clip_timeline_start_sec: float,
    clip_duration_sec: float,
    speech_blocks: Sequence[tuple[float, float]],
    audio_envelope: AudioEnvelope | None,
    envelope_present: bool,
    main_ramp_windows: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    if ducking_mode != "tight_adaptive" or clip_duration_sec > 60.0:
        return []
    breathing_windows: list[tuple[float, float]] = []
    if envelope_present:
        assert audio_envelope is not None
        envelope_runs = _envelope_low_energy_runs(
            audio_envelope,
            clip_start_sec=clip_timeline_start_sec,
            clip_end_sec=clip_timeline_start_sec + clip_duration_sec,
            min_duration_sec=0.25,
        )
        for start, end in envelope_runs:
            length = end - start
            if length >= 0.90 - 1e-9:
                continue
            if length >= clip_duration_sec - 0.05:
                continue
            breathing_windows.append((start, end))
    else:
        for (_prev_start, prev_end), (next_start, _next_end) in zip(
            speech_blocks,
            speech_blocks[1:],
            strict=False,
        ):
            gap_start = max(0.0, float(prev_end))
            gap_end = min(clip_duration_sec, float(next_start))
            gap = gap_end - gap_start
            if gap < 0.28 - 1e-9 or gap >= 0.90 - 1e-9:
                continue
            margin = min(0.05, max(0.0, gap * 0.10))
            window_start = gap_start + margin
            window_end = gap_end - margin
            if window_end - window_start >= 0.25 - 1e-9:
                breathing_windows.append((window_start, window_end))
        if speech_blocks:
            last_end = float(speech_blocks[-1][1])
            tail = clip_duration_sec - last_end
            if 0.25 - 1e-9 <= tail < 0.90 - 1e-9:
                breathing_windows.append((last_end, clip_duration_sec))
    merged_breaths = [
        (float(win[0]), float(win[1]))
        for win in merge_ducking_windows(
            breathing_windows,
            gap_sec=0.25,
        )
    ]
    if main_ramp_windows:
        merged_breaths = [
            (start, end)
            for start, end in merged_breaths
            if not any(
                start < ramp_end - 1e-9
                and end > ramp_start + 1e-9
                for ramp_start, ramp_end in main_ramp_windows
            )
        ]
    return merged_breaths


def _append_envelope_edge_points(
    points: list[tuple[float, float]],
    *,
    audio_envelope: AudioEnvelope,
    clip_timeline_start_sec: float,
    clip_duration_sec: float,
    duck_gain_db: float,
    fps: float,
    envelope_lo: float,
    envelope_hi: float,
) -> None:
    hop_sec = max(1, int(audio_envelope.hop_ms)) / 1000.0
    bins = audio_envelope.rms_db_10ms
    speech_threshold = float(audio_envelope.noise_floor_db) + 6.0

    def active_at(global_sec: float) -> bool:
        if not bins:
            return False
        index = int(math.floor(max(0.0, float(global_sec)) / hop_sec))
        index = min(max(0, index), len(bins) - 1)
        return float(bins[index]) > speech_threshold

    def append_point(moment: float) -> None:
        points.append(
            _bounded_point(
                moment,
                duck_gain_db,
                clip_duration_sec=clip_duration_sec,
                envelope_lo=envelope_lo,
                envelope_hi=envelope_hi,
            )
        )

    if active_at(clip_timeline_start_sec):
        append_point(0.0)
    end_global = clip_timeline_start_sec + clip_duration_sec
    if active_at(max(clip_timeline_start_sec, end_global - hop_sec)):
        ramp_guard = 2.0 / fps
        violates_final_ramp = any(
            moment >= clip_duration_sec - ramp_guard - 1e-9
            and abs(db - float(duck_gain_db)) > 3.0 + 1e-9
            for moment, db in points
        )
        if not violates_final_ramp:
            append_point(clip_duration_sec)


def build_ducking_keyframes(
    clip_timeline_start_sec: float,
    clip_duration_sec: float,
    speech_intervals: Sequence[tuple[float, float]],
    *,
    fps_num: int,
    fps_den: int,
    base_gain_db: float = -18.0,
    duck_gain_db: float = -30.0,
    ramp_down_sec: float = 0.18,
    ramp_up_sec: float = 0.45,
    ducking_mode: str = "standard",
    breath_points_sec: Sequence[float] = (),
    audio_envelope: AudioEnvelope | None = None,
) -> list[dict[str, object]]:
    """Build strictly increasing MLT volume keyframes for one clip."""
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("invalid_fps")
    numeric_params = (
        clip_timeline_start_sec, clip_duration_sec, base_gain_db,
        duck_gain_db, ramp_down_sec, ramp_up_sec,
    )
    if any(not math.isfinite(float(value)) for value in numeric_params):
        raise ValueError("invalid_ducking_params")
    if ramp_down_sec < 0 or ramp_up_sec < 0:
        raise ValueError("invalid_ducking_params")
    if duck_gain_db > base_gain_db:
        raise ValueError("duck_gain_db_must_not_exceed_base_gain_db")
    if clip_duration_sec <= 0:
        return []
    fps = fps_num / fps_den
    duration_frames = max(1, int(round(clip_duration_sec * fps_num / fps_den)))
    speech_blocks = _resolve_effective_intervals(
        speech_intervals, clip_timeline_start_sec=clip_timeline_start_sec,
        clip_duration_sec=clip_duration_sec, audio_envelope=audio_envelope,
    )
    intervals = _merge_anti_pumping_intervals(
        speech_blocks, clip_duration_sec=clip_duration_sec
    )
    points, main_ramp_windows = _build_base_ducking_points(
        intervals, clip_duration_sec=clip_duration_sec,
        base_gain_db=base_gain_db, duck_gain_db=duck_gain_db,
        ramp_down_sec=ramp_down_sec, ramp_up_sec=ramp_up_sec,
    )
    envelope_present = audio_envelope is not None and bool(audio_envelope.rms_db_10ms)
    elevated = min(float(base_gain_db), float(duck_gain_db) + 4.5)
    envelope_lo = min(float(base_gain_db), float(duck_gain_db))
    envelope_hi = max(float(base_gain_db), float(duck_gain_db))
    breathing_windows = _collect_tight_breathing_windows(
        ducking_mode=ducking_mode, clip_timeline_start_sec=clip_timeline_start_sec,
        clip_duration_sec=clip_duration_sec, speech_blocks=speech_blocks,
        audio_envelope=audio_envelope, envelope_present=envelope_present,
        main_ramp_windows=main_ramp_windows,
    )
    for start, end in breathing_windows:
        points.extend(_breathing_points(
            start, end, clip_timeline_start_sec=clip_timeline_start_sec,
            clip_duration_sec=clip_duration_sec, duck_gain_db=duck_gain_db,
            elevated_db=elevated, envelope_lo=envelope_lo,
            envelope_hi=envelope_hi, min_length=0.25,
        ))
    if envelope_present:
        assert audio_envelope is not None
        _append_envelope_edge_points(
            points, audio_envelope=audio_envelope,
            clip_timeline_start_sec=clip_timeline_start_sec,
            clip_duration_sec=clip_duration_sec, duck_gain_db=duck_gain_db,
            fps=fps, envelope_lo=envelope_lo, envelope_hi=envelope_hi,
        )
    return _quantize_keyframes(
        points, duration_frames=duration_frames, fps=fps,
        base_gain_db=base_gain_db, close_last=bool(intervals or speech_blocks),
    )

def build_looped_music_segments(
    start_sec: float,
    end_sec: float,
    track_duration_sec: float,
    *,
    loop: bool = True,
    loop_fade_sec: float = 0.05,
    fps_num: int | None = None,
    fps_den: int | None = None,
) -> list[tuple[float, float, float, float]]:
    """Split a music bed into consecutive non-overlapping segments.

    Consecutive internal loops keep a 50 ms anti-click micro-fade so
    splice seams never fall into a long audible gain hole. The
    external opening/closing fades stay owned by the MusicPlacement
    (1.0 s / 1.5 s). With an fps given, the usable loop length is
    floored to whole frames (``floor(duration * fps) / fps``) so segment
    durations rounded to frames never exceed the prepared asset.
    """
    if not math.isfinite(track_duration_sec) or track_duration_sec <= 0.2:
        raise ValueError("audio_track_too_short")
    if end_sec <= start_sec:
        return []
    total = end_sec - start_sec
    fade = max(0.0, loop_fade_sec)
    effective_duration = track_duration_sec
    if fps_num and fps_den and fps_num > 0 and fps_den > 0:
        fps = fps_num / fps_den
        usable_frames = math.floor(track_duration_sec * fps)
        effective_duration = max(0.2, usable_frames / fps)
    if not loop:
        return [(start_sec, start_sec + min(effective_duration, total), 0.0, 0.0)]
    if effective_duration >= total:
        return [(start_sec, end_sec, 0.0, 0.0)]
    segments: list[tuple[float, float, float, float]] = []
    cursor = start_sec
    index = 0
    while cursor < end_sec - 1e-9:
        segment_end = min(end_sec, cursor + effective_duration)
        segment_duration = segment_end - cursor
        effective_fade = min(fade, segment_duration)
        fade_in = effective_fade if index > 0 else 0.0
        fade_out = effective_fade if segment_end < end_sec else 0.0
        segments.append((cursor, segment_end, fade_in, fade_out))
        cursor = segment_end
        index += 1
    return segments


def build_multi_track_music_segments(
    track_durations_sec: Sequence[float],
    total_start_sec: float = 0.0,
    total_end_sec: float | None = None,
    *,
    loop_fade_sec: float = 0.05,
    crossfade_sec: float = 0.35,
    fade_in_sec: float = 1.0,
    fade_out_sec: float = 1.5,
    fps_num: int | None = None,
    fps_den: int | None = None,
) -> list[tuple[int, float, float, float, float]]:
    """Balance >=2 music tracks into equal spans with clean seams.

    Returns ``(track_index, seg_start, seg_end, fade_in, fade_out)``
    tuples: strictly sequential, non-overlapping. Each track covers
    ``total / len(tracks)``. Internal loops of the same track use
    ``loop_fade_sec`` micro-fades; track switches use ``crossfade_sec``;
    the opening and closing keep ``fade_in_sec`` / ``fade_out_sec``.
    """
    durations = [float(d) for d in track_durations_sec]
    if any(not math.isfinite(duration) or duration <= 0.2 for duration in durations):
        raise ValueError("audio_track_too_short")
    if total_end_sec is None:
        if total_start_sec <= 0.0:
            return []
        total_end_sec = float(total_start_sec)
        total_start_sec = 0.0
    start = float(total_start_sec)
    end = float(total_end_sec)
    if not durations or end <= start:
        return []
    total = end - start
    span = total / len(durations)
    loop_fade = max(0.0, float(loop_fade_sec))
    switch_fade = max(0.0, float(crossfade_sec))
    opening_fade = max(0.0, float(fade_in_sec))
    closing_fade = max(0.0, float(fade_out_sec))
    segments: list[tuple[int, float, float, float, float]] = []
    for track_index, duration in enumerate(durations):
        span_start = start + track_index * span
        span_end = end if track_index == len(durations) - 1 else span_start + span
        effective = duration
        if fps_num and fps_den and fps_num > 0 and fps_den > 0:
            fps = fps_num / fps_den
            effective = max(0.2, math.floor(duration * fps) / fps)
        track_spans: list[tuple[float, float]] = []
        cursor = span_start
        while cursor < span_end - 1e-9:
            seg_end = min(span_end, cursor + effective)
            track_spans.append((cursor, seg_end))
            cursor = seg_end
        count = len(track_spans)
        is_first_track = track_index == 0
        is_last_track = track_index == len(durations) - 1
        for segment_index, (seg_start, seg_end) in enumerate(track_spans):
            segment_duration = seg_end - seg_start
            fade_in = 0.0
            fade_out = 0.0
            if segment_index > 0:
                fade_in = min(loop_fade, segment_duration)
            if segment_index < count - 1:
                fade_out = min(loop_fade, segment_duration)
            if segment_index == 0:
                fade_in = (
                    opening_fade
                    if is_first_track
                    else min(switch_fade, segment_duration)
                )
            if segment_index == count - 1:
                fade_out = (
                    closing_fade
                    if is_last_track
                    else min(switch_fade, segment_duration)
                )
            segments.append(
                (
                    track_index,
                    seg_start,
                    seg_end,
                    fade_in,
                    fade_out,
                )
            )
    return segments


def build_playlist_music_segments(
    track_durations_sec: Sequence[float],
    total_start_sec: float,
    total_end_sec: float,
    *,
    crossfade_sec: float = 2.0,
    fps_num: int | None = None,
    fps_den: int | None = None,
) -> list[tuple[int, float, float, float, float]]:
    """Alternate >=2 tracks across a window with clean crossfade joints.

    Backward-compatible wrapper over ``build_multi_track_music_segments``:
    tracks split the window equally, same-track loops keep 50 ms
    micro-fades, track switches use at most 0.35 s per side and the
    opening/closing fades remain owned by each MusicPlacement.
    """
    switch_fade = min(
        0.35,
        max(0.0, float(crossfade_sec)) / 2.0,
    )
    if switch_fade <= 0.0 and float(crossfade_sec) > 0.0:
        switch_fade = 0.35
    return build_multi_track_music_segments(
        track_durations_sec,
        total_start_sec,
        total_end_sec,
        loop_fade_sec=0.05,
        crossfade_sec=switch_fade,
        fade_in_sec=0.0,
        fade_out_sec=0.0,
        fps_num=fps_num,
        fps_den=fps_den,
    )
