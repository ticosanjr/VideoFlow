from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    AudioEnvelope,
    EditedSentence,
    EditedTranscript,
    EditedWord,
)

from vf_audio.ducking import (
    build_audio_envelope_from_wav,
    build_ducking_keyframes,
    build_speech_intervals,
)


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / max(1, len(tokens))
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def test_build_audio_envelope_from_wav_and_ducking_pauses(
    tmp_path: Path,
) -> None:
    path = tmp_path / "dialogue.wav"
    rate = 48000
    duration = 2.4
    total = int(duration * rate)
    samples = np.zeros(total, dtype=np.float64)
    t = np.arange(int(0.5 * rate), dtype=np.float64) / rate
    tone = 0.4 * np.sin(2.0 * np.pi * 220.0 * t)
    samples[: len(tone)] = tone
    start = int(1.7 * rate)
    samples[start : start + len(tone)] = tone
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(
            np.rint(samples * 32767.0).astype("<i2").tobytes()
        )
    envelope = build_audio_envelope_from_wav(path)
    assert envelope.hop_ms == 10
    assert len(envelope.rms_db_10ms) == pytest.approx(240, abs=1)
    assert envelope.noise_floor_db < -40.0
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[_sentence(0, 0.0, duration, "fala continua")],
    )
    intervals = build_speech_intervals(
        transcript,
        audio_envelope=envelope,
    )
    assert len(intervals) >= 2
    keyframes = build_ducking_keyframes(
        0.0,
        duration,
        [(0.0, duration)],
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        audio_envelope=envelope,
    )
    assert len(keyframes) >= 3
    dbs = {float(item["db"]) for item in keyframes}  # type: ignore[arg-type]
    assert -18.0 in dbs
    assert -28.0 in dbs


def test_long_music_tiles_get_local_ducking_from_global_envelope() -> None:
    total_sec = 580.0
    hop_sec = 0.01
    bins = [-20.0] * int(total_sec * 100)
    pause_windows = [
        (50.0, 55.0),
        (150.0, 155.0),
        (300.0, 305.0),
        (420.0, 425.0),
        (560.0, 565.0),
    ]
    for start, end in pause_windows:
        for index in range(int(start / hop_sec), int(end / hop_sec)):
            bins[index] = -80.0
    envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=-70.0,
        rms_db_10ms=bins,
    )
    for tile_start, tile_duration, pause_start, pause_end in (
        (0.0, 290.0, 50.0, 55.0),
        (290.0, 290.0, 300.0, 305.0),
    ):
        keyframes = build_ducking_keyframes(
            tile_start,
            tile_duration,
            [(0.0, total_sec)],
            fps_num=30,
            fps_den=1,
            base_gain_db=-18.0,
            duck_gain_db=-28.0,
            audio_envelope=envelope,
        )
        assert len(keyframes) > 2
        offsets = [int(item["frame_offset"]) for item in keyframes]  # type: ignore[arg-type]
        assert offsets[0] == 0
        assert offsets == sorted(set(offsets))
        assert max(offsets) <= round(tile_duration * 30) - 1
        dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
        assert -28.0 in dbs
        assert -18.0 in dbs
        start_frame = int(
            round((pause_start - tile_start) * 30)
        )
        end_frame = int(round((pause_end - tile_start) * 30))
        pause_dbs = [
            float(item["db"])  # type: ignore[arg-type]
            for item in keyframes
            if start_frame <= int(item["frame_offset"]) <= end_frame  # type: ignore[arg-type]
        ]
        assert any(db >= -18.0 - 1e-6 for db in pause_dbs)


def test_ducking_falls_back_to_transcript_when_envelope_has_no_pauses() -> None:
    bins = [-20.0] * 2000
    envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=-30.0,
        rms_db_10ms=bins,
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[
            _sentence(0, 0.0, 4.0, "primeira fala"),
            _sentence(1, 8.0, 12.0, "segunda fala"),
            _sentence(2, 16.0, 19.0, "terceira fala"),
        ],
    )
    intervals = build_speech_intervals(
        transcript,
        audio_envelope=envelope,
    )
    assert intervals == [(0.0, 4.0), (8.0, 12.0), (16.0, 19.0)]
    keyframes = build_ducking_keyframes(
        0.0,
        20.0,
        intervals,
        fps_num=30,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        audio_envelope=envelope,
    )
    dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
    assert -18.0 in dbs
    assert -28.0 in dbs
    assert len(keyframes) > 2
