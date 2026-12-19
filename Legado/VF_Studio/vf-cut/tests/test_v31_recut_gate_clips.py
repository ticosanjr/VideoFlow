from __future__ import annotations

import numpy as np
import pytest

from vf_cut import clips

SAMPLE_RATE_16K = 16000


def _audio(seconds: float) -> np.ndarray:
    return np.zeros(int(round(seconds * SAMPLE_RATE_16K)), dtype=np.float32)


def _rms(seconds: float, value: float = -80.0) -> np.ndarray:
    return np.full(int(round(seconds * 100)), value, dtype=np.float64)


def _probs(seconds: float, value: float = 1.0) -> np.ndarray:
    return np.full(int(round(seconds * 100)), value, dtype=np.float64)


def _band_noise(
    seconds: float,
    low_hz: float,
    high_hz: float,
    rms_dbfs: float,
    *,
    seed: int,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    count = max(1, int(round(seconds * SAMPLE_RATE_16K)))
    noise = rng.standard_normal(count)
    spectrum = np.fft.rfft(noise)
    frequencies = np.fft.rfftfreq(count, 1.0 / SAMPLE_RATE_16K)
    spectrum[(frequencies < low_hz) | (frequencies > high_hz)] = 0.0
    filtered = np.fft.irfft(spectrum, n=count)
    target = 10.0 ** (rms_dbfs / 20.0)
    current = float(np.sqrt(np.mean(filtered * filtered)))
    return (filtered * (target / current)).astype(np.float32)


def _rms_from_audio(audio: np.ndarray) -> np.ndarray:
    frame = 160
    usable = (audio.size // frame) * frame
    frames = audio[:usable].reshape(-1, frame).astype(np.float64)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    return np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -80.0)


def test_quiet_s_tail_is_preserved_by_dual_band_gate() -> None:
    room = _band_noise(1.5, 20.0, 7500.0, -66.0, seed=3)
    times = np.arange(int(0.5 * SAMPLE_RATE_16K)) / SAMPLE_RATE_16K
    vowel = (0.10 * np.sin(2.0 * np.pi * 400.0 * times)).astype(np.float32)
    fricative = _band_noise(0.14, 4000.0, 6000.0, -44.0, seed=5)
    audio = np.concatenate(
        [
            room[: int(0.5 * SAMPLE_RATE_16K)],
            vowel,
            fricative,
            room[: int(0.36 * SAMPLE_RATE_16K)],
        ]
    )
    rms = _rms_from_audio(audio)

    result = clips.detect_atomic_clips(
        audio,
        rms,
        vad_probs_fn=lambda _: np.ones(rms.size),
    )

    assert len(result) == 1
    clip = result[0]
    assert clip.kind == "speech"
    assert clip.start_sample <= int(0.5 * 48000)
    assert clip.end_sample >= int(1.14 * 48000)
    assert clip.vad_speech_prob == pytest.approx(1.0)


def test_continuous_six_second_speech_is_one_block() -> None:
    rms = _rms(6.0, -20.0)
    rms[::20] = -15.0
    rms[10::20] = -32.0

    result = clips.detect_atomic_clips(
        _audio(6.0),
        rms,
        vad_probs_fn=lambda _: _probs(6.0),
    )

    assert len(result) == 1
    assert result[0].start_sample == 0
    assert result[0].end_sample == 6 * 48000


def test_pure_breath_splits_only_long_blocks() -> None:
    rms = _rms(8.0, -20.0)
    rms[400:430] = -30.0
    probs = _probs(8.0)
    probs[400:430] = 0.04

    result = clips.detect_atomic_clips(
        _audio(8.0),
        rms,
        vad_probs_fn=lambda _: probs,
    )

    assert len(result) == 2
    assert result[0].end_sample <= result[1].start_sample
    assert 4.0 <= result[0].end_sample / 48000 <= 4.4
    assert result[1].end_sample == 8 * 48000


def test_manual_silence_threshold_overrides_auto_calibration() -> None:
    rms = _rms(1.0, -30.0)

    automatic = clips.detect_atomic_clips(
        _audio(1.0),
        rms,
        vad_probs_fn=lambda _: _probs(1.0),
    )
    manual = clips.detect_atomic_clips(
        _audio(1.0),
        rms,
        silence_threshold_db=-25.0,
        vad_probs_fn=lambda _: _probs(1.0),
    )

    assert len(automatic) == 1
    assert manual == []


def test_long_thought_pause_becomes_zero_blocks() -> None:
    assert (
        clips.detect_atomic_clips(
            _audio(45.0),
            _rms(45.0, -50.0),
            vad_probs_fn=lambda _: _probs(45.0, 0.0),
        )
        == []
    )


def test_internal_rms_valley_never_fragments_continuous_speech() -> None:
    rms = _rms(2.0)
    rms[20:180] = -20.0
    rms[90:102] = -32.0

    result = clips.detect_atomic_clips(
        _audio(2.0),
        rms,
        vad_probs_fn=lambda _: _probs(2.0),
    )

    assert len(result) == 1


def test_low_vad_long_audio_is_non_speech_and_short_noise_is_dropped() -> None:
    long = clips.detect_atomic_clips(
        _audio(23.0),
        _rms(23.0, -6.0),
        vad_probs_fn=lambda _: _probs(23.0, 0.0),
    )

    assert len(long) == 1
    assert long[0].kind == "non_speech_audio"
    assert long[0].flags == ["NON_SPEECH_AUDIO"]
    assert long[0].vad_speech_prob == 0.0

    short_rms = _rms(1.0)
    short_rms[20:60] = -20.0
    short = clips.detect_atomic_clips(
        _audio(1.0),
        short_rms,
        vad_probs_fn=lambda _: _probs(1.0, 0.0),
    )

    assert short == []


def test_audible_fragment_shorter_than_min_audible_is_dropped() -> None:
    rms = _rms(1.0)
    rms[40:50] = -20.0

    assert (
        clips.detect_atomic_clips(
            _audio(1.0),
            rms,
            vad_probs_fn=lambda _: _probs(1.0),
        )
        == []
    )
