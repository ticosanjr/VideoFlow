"""Speech intervals, smooth ducking keyframes and music loop segments."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from vf_core.audio import read_wav_mono_float32
from vf_core.contracts import AudioEnvelope, EditedTranscript


def build_speech_intervals(
    transcript: EditedTranscript,
    *,
    merge_pause_sec: float = 0.40,
    audio_envelope: AudioEnvelope | None = None,
) -> list[tuple[float, float]]:
    """Merge sentence bounds separated by pauses below the threshold.

    With a non-empty ``audio_envelope``, speech spans come from the
    edited RMS bins (real pauses at/below noise floor + 6 dB);
    the transcript is only the fallback when the envelope is absent.
    """
    if audio_envelope is not None and audio_envelope.rms_db_10ms:
        derived = _speech_intervals_from_envelope(
            audio_envelope,
            clip_start_sec=0.0,
            clip_end_sec=max(
                float(transcript.edited_duration_sec),
                len(audio_envelope.rms_db_10ms) * max(1, int(audio_envelope.hop_ms)) / 1000.0,
            ),
        )
        if derived:
            return derived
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
    active = [i for i, value in enumerate(db) if value > threshold_db]
    if not active:
        return 0.0, 0.0
    leading = active[0] * bin_sec
    peak_bin = int(np.argmax(db))
    trim_start = max(0.0, leading - 0.015)
    peak_offset = max(0.0, peak_bin * bin_sec - trim_start)
    return round(float(leading), 6), round(float(peak_offset), 6)


def _speech_intervals_from_envelope(
    envelope: AudioEnvelope,
    *,
    clip_start_sec: float,
    clip_end_sec: float,
) -> list[tuple[float, float]]:
    """Speech spans from edited RMS bins above the noise floor."""
    hop_sec = max(1, int(envelope.hop_ms)) / 1000.0
    # Real pauses: bins at/below noise floor + 6 dB for >= 0.55 s
    # split speech (shorter blips are merged back below).
    threshold = float(envelope.noise_floor_db) + 6.0
    raw: list[tuple[float, float]] = []
    start: float | None = None
    prev_end = 0.0
    for index, db in enumerate(envelope.rms_db_10ms):
        bin_start = index * hop_sec
        bin_end = bin_start + hop_sec
        if float(db) > threshold:
            if start is None:
                start = bin_start
            prev_end = bin_end
        elif start is not None:
            raw.append((start, prev_end))
            start = None
    if start is not None:
        raw.append((start, prev_end))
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
    hop_sec = max(1, int(envelope.hop_ms)) / 1000.0
    threshold = float(envelope.noise_floor_db) + 6.0
    raw_runs: list[tuple[float, float]] = []
    run_start: float | None = None
    run_end = 0.0
    for index, db in enumerate(envelope.rms_db_10ms):
        bin_start = index * hop_sec
        bin_end = bin_start + hop_sec
        if float(db) <= threshold:
            if run_start is None:
                run_start = bin_start
            run_end = bin_end
        elif run_start is not None:
            raw_runs.append((run_start, run_end))
            run_start = None
    if run_start is not None:
        raw_runs.append((run_start, run_end))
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
    if clip_duration_sec <= 0:
        return []
    duration_frames = max(
        1,
        int(round(clip_duration_sec * fps_num / fps_den)),
    )
    effective_intervals = speech_intervals
    if audio_envelope is not None and audio_envelope.rms_db_10ms:
        envelope_intervals = _speech_intervals_from_envelope(
            audio_envelope,
            clip_start_sec=clip_timeline_start_sec,
            clip_end_sec=clip_timeline_start_sec + clip_duration_sec,
        )
        if envelope_intervals:
            effective_intervals = envelope_intervals
    relative = [
        (start - clip_timeline_start_sec, end - clip_timeline_start_sec)
        for start, end in effective_intervals
    ]
    intervals = _merge_relative_intervals(
        relative,
        clip_duration_sec=clip_duration_sec,
    )
    speech_blocks = list(intervals)
    # Unified anti-pumping (envelope and sentence paths alike):
    # pauses shorter than 0.90 s stay ducked, so the bed only
    # returns to base gain after a real >= 0.90 s pause (leaving a
    # >= 0.25 s plateau after the ramps).
    merged_unified: list[tuple[float, float]] = []
    for start, end in intervals:
        if merged_unified and start - merged_unified[-1][1] < 0.90:
            prev_start, prev_end = merged_unified[-1]
            merged_unified[-1] = (prev_start, max(prev_end, end))
        else:
            merged_unified.append((start, end))
    intervals = merged_unified
    if intervals and clip_duration_sec - intervals[-1][1] < 0.50:
        # Never rise inside the final 0.50 s (fadeout zone).
        intervals[-1] = (intervals[-1][0], clip_duration_sec)
    points: list[tuple[float, float]] = []

    envelope_lo = min(float(base_gain_db), float(duck_gain_db))
    envelope_hi = max(float(base_gain_db), float(duck_gain_db))

    def add(moment: float, db: float) -> None:
        clamped = max(0.0, min(clip_duration_sec, moment))
        bounded_db = max(envelope_lo, min(envelope_hi, float(db)))
        points.append((clamped, bounded_db))

    if not intervals:
        add(0.0, base_gain_db)
    else:
        initial_db = duck_gain_db if intervals[0][0] <= ramp_down_sec else base_gain_db
        add(0.0, initial_db)
        for index, (start, end) in enumerate(intervals):
            if not (index == 0 and start <= ramp_down_sec):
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
                add(up_end, base_gain_db)

    if ducking_mode == "tight_adaptive":
        elevated = min(float(base_gain_db), float(duck_gain_db) + 4.5)
        if clip_duration_sec <= 60.0:
            for (_prev_start, prev_end), (next_start, _next_end) in zip(
                speech_blocks,
                speech_blocks[1:],
                strict=False,
            ):
                gap = next_start - prev_end
                if gap < 0.45 - 1e-9 or gap >= 0.90 - 1e-9:
                    continue
                margin = min(0.05, max(0.0, gap * 0.10))
                window_start = prev_end + margin
                window_end = next_start - margin
                window = window_end - window_start
                if window <= 0.08:
                    continue
                ramp = min(0.18, max(0.04, window * 0.25))
                plateau = max(0.0, window - 2.0 * ramp)
                add(window_start, duck_gain_db)
                add(window_start + ramp, elevated)
                if plateau > 0.01:
                    add(window_start + ramp + plateau, elevated)
                add(window_end, duck_gain_db)
        boundaries = [edge for iv_start, iv_end in intervals for edge in (iv_start, iv_end)]
        for breath in breath_points_sec:
            rel = float(breath) - clip_timeline_start_sec
            if not (0.0 <= rel < clip_duration_sec):
                continue
            if not any(iv_start <= rel < iv_end for iv_start, iv_end in intervals):
                continue
            # No breath envelope near a pause transition: the
            # natural ramp already handles those edges smoothly.
            if any(abs(rel - edge) <= 1.5 for edge in boundaries):
                continue
            # Symmetric smooth envelope: ramp in 0.35 s, plateau
            # 0.40 s at the elevated level, ramp out 0.35 s.
            add(rel - 0.35, duck_gain_db)
            add(rel, elevated)
            add(rel + 0.40, elevated)
            add(rel + 0.75, duck_gain_db)

    if clip_duration_sec <= 60.0:
        distinct_dbs = {round(float(db), 2) for _moment, db in points}
        if len(distinct_dbs) <= 1:
            elevated = min(float(base_gain_db), float(duck_gain_db) + 4.5)
            breathing_windows: list[tuple[float, float]] = []
            for (_prev_start, prev_end), (next_start, _next_end) in zip(
                speech_blocks,
                speech_blocks[1:],
                strict=False,
            ):
                gap_start = max(0.0, float(prev_end))
                gap_end = min(clip_duration_sec, float(next_start))
                if gap_end - gap_start >= 0.28 - 1e-9:
                    breathing_windows.append((gap_start, gap_end))
            if audio_envelope is not None and audio_envelope.rms_db_10ms:
                envelope_runs = _envelope_low_energy_runs(
                    audio_envelope,
                    clip_start_sec=clip_timeline_start_sec,
                    clip_end_sec=clip_timeline_start_sec
                    + clip_duration_sec,
                )
                envelope_runs = [
                    (start, end)
                    for start, end in envelope_runs
                    if start > 0.05 + 1e-9
                    and end < clip_duration_sec - 0.50 + 1e-9
                ]
                if ducking_mode != "tight_adaptive":
                    envelope_runs = [
                        (start, end)
                        for start, end in envelope_runs
                        if end - start < 0.45 - 1e-9
                    ]
                breathing_windows.extend(envelope_runs)
            merged_breaths: list[tuple[float, float]] = []
            for start, end in sorted(breathing_windows):
                if merged_breaths and start <= merged_breaths[-1][1] + 1e-9:
                    merged_breaths[-1] = (
                        merged_breaths[-1][0],
                        max(merged_breaths[-1][1], end),
                    )
                else:
                    merged_breaths.append((start, end))
            for start, end in merged_breaths:
                length = end - start
                if length < 0.28 - 1e-9:
                    continue
                ramp = min(0.18, max(0.05, length * 0.25))
                plateau = max(0.0, length - 2.0 * ramp)
                add(start, duck_gain_db)
                add(start + ramp, elevated)
                if plateau > 0.01:
                    add(end - ramp, elevated)
                add(end, duck_gain_db)
            if speech_blocks:
                first_start = float(speech_blocks[0][0])
                last_end = float(speech_blocks[-1][1])
                if first_start >= 0.25 - 1e-9:
                    add(max(0.0, first_start - 0.60), base_gain_db)
                    add(first_start, duck_gain_db)
                if clip_duration_sec - last_end >= 0.25 - 1e-9:
                    add(last_end, duck_gain_db)
                    add(
                        min(clip_duration_sec, last_end + 0.60),
                        base_gain_db,
                    )

    keyframes: list[dict[str, object]] = []
    for moment, db in sorted(points, key=lambda item: item[0]):
        frame_offset = min(
            duration_frames - 1,
            max(0, int(round(moment * fps_num / fps_den))),
        )
        entry: dict[str, object] = {
            "frame_offset": frame_offset,
            "db": round(float(db), 2),
        }
        if keyframes and keyframes[-1]["frame_offset"] == frame_offset:
            keyframes[-1] = entry
        else:
            keyframes.append(entry)
    return keyframes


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
    if track_duration_sec <= 0.2:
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
    durations = [max(0.21, float(d)) for d in track_durations_sec]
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
