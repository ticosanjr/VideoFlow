from __future__ import annotations

from collections.abc import Callable

import numpy as np

from vf_cut import benchmark, models


def _plan(make_cut_plan: Callable[..., models.CutPlan]) -> models.CutPlan:
    return make_cut_plan()


def _rms(plan: models.CutPlan, *, silent_frames: int = 0) -> np.ndarray:
    bins = int(plan.media.total_frames / 60 * 100) + 2
    rms = np.full(bins, -60.0)
    for segment in plan.segments:
        start = int(segment.source_in_frame / 60 * 100)
        end = int(segment.source_out_frame / 60 * 100)
        rms[start:end] = -20.0
    if silent_frames:
        rms[60:60 + silent_frames] = -60.0
    return rms


def test_perfect_plan_passes(make_cut_plan) -> None:
    plan = _plan(make_cut_plan)
    golden = benchmark.GoldenFixture(
        kept_intervals_sec=[
            (50 / 60, 150 / 60),
            (200 / 60, 300 / 60),
            (350 / 60, 450 / 60),
            (500 / 60, 600 / 60),
        ],
        protected_words=[
            {"word": "A", "start_sec": 1.0, "end_sec": 1.5}
        ],
        forbidden_repetitions=[
            {"label": "rep", "start_sec": 2.6, "end_sec": 3.0}
        ],
    )

    metrics = benchmark.evaluate_plan_against_golden(
        plan, _rms(plan), golden
    )

    assert metrics.passed is True
    assert metrics.mutilated_words_pct == 0.0
    assert metrics.boundary_mae_ms <= 10.0
    assert metrics.leaked_repetitions_pct == 0.0
    assert metrics.residual_dead_air_sec_per_min <= 0.1


def test_mutilated_word_fails(make_cut_plan) -> None:
    plan = _plan(make_cut_plan)
    golden = benchmark.GoldenFixture(
        kept_intervals_sec=[(50 / 60, 150 / 60)],
        protected_words=[
            {"word": "cortada", "start_sec": 2.4, "end_sec": 2.6}
        ],
    )

    metrics = benchmark.evaluate_plan_against_golden(
        plan, _rms(plan), golden
    )

    assert metrics.mutilated_words_pct > 0
    assert metrics.passed is False


def test_leaked_repetition_fails(make_cut_plan) -> None:
    plan = _plan(make_cut_plan)
    golden = benchmark.GoldenFixture(
        kept_intervals_sec=[(50 / 60, 150 / 60)],
        forbidden_repetitions=[
            {"label": "rep", "start_sec": 1.0, "end_sec": 1.2}
        ],
    )

    metrics = benchmark.evaluate_plan_against_golden(
        plan, _rms(plan), golden
    )

    assert metrics.leaked_repetitions_pct > 0
    assert metrics.passed is False


def test_dead_air_fails(make_cut_plan) -> None:
    plan = _plan(make_cut_plan)
    golden = benchmark.GoldenFixture(
        kept_intervals_sec=[(50 / 60, 150 / 60)],
    )
    rms = _rms(plan, silent_frames=100)

    metrics = benchmark.evaluate_plan_against_golden(plan, rms, golden)

    assert metrics.residual_dead_air_sec_per_min >= 1.0
    assert metrics.passed is False


def test_empty_plan_fails_without_crash(make_cut_plan) -> None:
    plan = _plan(make_cut_plan).model_copy(
        update={
            "segments": [],
            "total_timeline_samples": 0,
            "edited_duration_sec": 0.0,
        }
    )
    golden = benchmark.GoldenFixture(
        kept_intervals_sec=[(0.0, 1.0)],
    )

    metrics = benchmark.evaluate_plan_against_golden(
        plan, _rms(plan), golden
    )

    assert metrics.passed is False
