from __future__ import annotations

import numpy as np

from vf_cut import acoustic

SAMPLE_RATE_16K = 16000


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


def _synthetic_vowel_and_s() -> np.ndarray:
    room = _band_noise(1.5, 20.0, 7500.0, -66.0, seed=7)
    times = np.arange(int(0.5 * SAMPLE_RATE_16K)) / SAMPLE_RATE_16K
    vowel = (0.10 * np.sin(2.0 * np.pi * 400.0 * times)).astype(np.float32)
    fricative = _band_noise(0.14, 4000.0, 6000.0, -44.0, seed=11)
    return np.concatenate(
        [
            room[: int(0.5 * SAMPLE_RATE_16K)],
            vowel,
            fricative,
            room[: int(0.36 * SAMPLE_RATE_16K)],
        ]
    )


def test_hf_detector_separates_fricative_from_low_vowel() -> None:
    audio = _synthetic_vowel_and_s()
    hf = acoustic.compute_hf_rms_db_10ms(audio)
    floor = acoustic.estimate_hf_noise_floor_db(hf)

    assert hf.size == 150
    fricative = float(np.median(hf[105:112]))
    vowel = float(np.median(hf[60:90]))

    assert fricative > floor + 9.0
    assert fricative > vowel + 10.0


def test_hf_noise_floor_ignores_digital_silence_and_clamps() -> None:
    values = np.full(100, -58.0, dtype=np.float64)
    values[:20] = -80.0

    assert acoustic.estimate_hf_noise_floor_db(values) == -58.0
    assert acoustic.estimate_hf_noise_floor_db(np.full(100, -40.0)) == -52.0
    assert acoustic.estimate_hf_noise_floor_db(np.full(100, -90.0)) == -75.0


def test_hf_detector_is_deterministic_and_handles_partial_frames() -> None:
    audio = np.zeros(160 * 3 + 37, dtype=np.float32)
    first = acoustic.compute_hf_rms_db_10ms(audio)
    second = acoustic.compute_hf_rms_db_10ms(audio)

    assert first.shape == (3,)
    assert np.array_equal(first, second)
    assert np.all(first == -80.0)
