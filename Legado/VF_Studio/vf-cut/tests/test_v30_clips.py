from __future__ import annotations

import numpy as np

from vf_cut import clips


def _rms(seconds: float, value: float = -80.0) -> np.ndarray:
    return np.full(int(round(seconds * 100)), value, dtype=np.float64)


def _audio(seconds: float) -> np.ndarray:
    return np.zeros(int(round(seconds * 16000)), dtype=np.float32)


def _vad(*segments: tuple[float, float]):
    ranges = [
        {"start": int(start * 16000), "end": int(end * 16000)}
        for start, end in segments
    ]

    def fake(audio, vad_options=None, sampling_rate=16000):
        return ranges

    return fake


def test_long_thought_pause_is_not_a_clip() -> None:
    audio = _audio(8.0)
    rms = _rms(8.0)
    rms[0:100] = -20.0
    rms[700:800] = -20.0

    result = clips.detect_atomic_clips(
        audio,
        rms,
        vad_fn=_vad((0.0, 1.0), (7.0, 8.0)),
    )

    assert len(result) == 2
    assert [clip.kind for clip in result] == ["speech", "speech"]
    assert result[0].end_sample <= result[1].start_sample


def test_internal_rms_valley_does_not_fragment_speech() -> None:
    audio = _audio(2.0)
    rms = _rms(2.0)
    rms[20:180] = -20.0
    rms[90:102] = -32.0

    result = clips.detect_atomic_clips(
        audio,
        rms,
        vad_fn=_vad((0.2, 1.8)),
    )

    assert len(result) == 1
    assert result[0].kind == "speech"


def test_short_or_shallow_dip_keeps_single_clip() -> None:
    audio = _audio(2.0)
    rms = _rms(2.0)
    rms[20:180] = -20.0
    rms[90:94] = -23.0

    result = clips.detect_atomic_clips(
        audio,
        rms,
        vad_fn=_vad((0.2, 1.8)),
    )

    assert len(result) == 1
    assert result[0].kind == "speech"


def test_snap_expands_soft_consonant_and_tail() -> None:
    audio = _audio(2.0)
    rms = _rms(2.0)
    rms[50:57] = -38.0
    rms[57:100] = -20.0
    rms[100:118] = -34.0

    result = clips.detect_atomic_clips(
        audio,
        rms,
        vad_fn=_vad((0.57, 1.0)),
    )

    assert len(result) == 1
    clip = result[0]
    assert clip.start_sample <= 24_500
    assert clip.end_sample >= 55_000
    assert clip.start_sample >= 23_000


def test_loud_non_speech_block_is_preserved_and_short_noise_dropped() -> None:
    long_audio = _audio(23.0)
    long_rms = _rms(23.0, -6.0)
    long_clips = clips.detect_atomic_clips(
        long_audio,
        long_rms,
        vad_fn=_vad(),
    )

    assert len(long_clips) == 1
    assert long_clips[0].kind == "non_speech_audio"
    assert long_clips[0].flags == ["NON_SPEECH_AUDIO"]
    assert long_clips[0].end_sample == 23 * 48000

    short_audio = _audio(1.0)
    short_rms = _rms(1.0)
    short_rms[20:60] = -20.0
    short_clips = clips.detect_atomic_clips(
        short_audio,
        short_rms,
        vad_fn=_vad(),
    )

    assert short_clips == []


def test_960s_clip_uses_exact_48k_sample_and_is_monotonic() -> None:
    audio = _audio(960.0)
    rms = _rms(960.0)
    rms[90500:90520] = -20.0

    result = clips.detect_atomic_clips(
        audio,
        rms,
        vad_fn=_vad((905.0, 905.2)),
    )

    assert result
    assert result[0].start_sample == 43_440_000
    assert result[0].start_sample <= result[0].end_sample
    assert all(
        left.end_sample <= right.start_sample
        for left, right in zip(result, result[1:], strict=False)
    )


def test_all_silent_audio_returns_empty() -> None:
    assert clips.detect_atomic_clips(
        _audio(5.0),
        _rms(5.0),
        vad_fn=_vad(),
    ) == []
