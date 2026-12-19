from __future__ import annotations

import numpy as np
import pytest

from vf_cut import acoustic


def _bins(count: int, value: float = -55.0) -> np.ndarray:
    return np.full(count, value, dtype=np.float64)


def test_estimate_noise_floor_uses_percentile_8() -> None:
    rms = _bins(100, -18.0)
    rms[85:] = -55.0

    assert acoustic.estimate_noise_floor_db(rms) == -55.0


def test_find_valley_midpoint_uses_plateau_center() -> None:
    rms = _bins(300, -18.0)
    rms[130:171] = -55.0

    valley = acoustic.find_valley_midpoint(rms, 1.0, 2.0)

    assert valley.split_sec == 1.50
    assert valley.valley_db == -55.0
    assert valley.duration_ms == pytest.approx(410.0)
    assert valley.contrast_db == 37.0
    assert valley.safe_to_cut is True


def test_find_valley_midpoint_rejects_short_or_low_contrast() -> None:
    short = _bins(300, -18.0)
    short[130:134] = -55.0
    assert acoustic.find_valley_midpoint(short, 1.0, 2.0).safe_to_cut is False

    low = _bins(300, -25.0)
    low[130:171] = -30.0
    assert acoustic.find_valley_midpoint(low, 1.0, 2.0).safe_to_cut is False


def test_snap_clip_boundaries_protects_attack_and_tail() -> None:
    rms = _bins(300)
    rms[95:101] = -38.0
    rms[199:205] = -34.0

    start, end, protected_left, protected_right = acoustic.snap_clip_boundaries(
        100 * 480,
        200 * 480,
        rms,
        noise_floor_db=-55.0,
        media_samples=300 * 480,
    )

    assert protected_left is True
    assert protected_right is True
    assert start == 100 * 480 - 6 * 480
    assert end == 200 * 480 + 6 * 480


def test_snap_clip_boundaries_protects_hf_fricative_tail() -> None:
    rms = _bins(300, -55.0)
    hf = _bins(300, -70.0)
    hf[95:101] = -40.0
    hf[199:205] = -40.0

    start, end, protected_left, protected_right = acoustic.snap_clip_boundaries(
        100 * 480,
        200 * 480,
        rms,
        noise_floor_db=-55.0,
        media_samples=300 * 480,
        hf_rms_db_10ms=hf,
        hf_noise_floor_db=-70.0,
    )

    assert protected_left is True
    assert protected_right is True
    assert start == 100 * 480 - 6 * 480
    assert end == 200 * 480 + 6 * 480


def test_acoustic_edge_cases_are_safe() -> None:
    empty = np.array([], dtype=np.float64)
    assert acoustic.estimate_noise_floor_db(empty) == -65.0
    assert acoustic.estimate_hf_noise_floor_db(empty) == -75.0
    assert acoustic.compute_hf_rms_db_10ms(
        np.array([], dtype=np.float32)
    ).size == 0
    assert acoustic.find_valley_midpoint(empty, 0.0, 1.0).safe_to_cut is False
    assert acoustic.snap_clip_boundaries(
        0, 100, empty, noise_floor_db=-55.0, media_samples=100
    ) == (0, 100, False, False)
