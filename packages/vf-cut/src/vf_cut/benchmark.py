"""Golden benchmark for objective cut-quality metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .acoustic import estimate_noise_floor_db
from .models import CutPlan, frame_to_sample

Aggressiveness = Literal["relaxed", "balanced", "tight"]


class GoldenFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kept_intervals_sec: list[tuple[float, float]] = Field(default_factory=list)
    protected_words: list[dict[str, Any]] = Field(default_factory=list)
    forbidden_repetitions: list[dict[str, Any]] = Field(default_factory=list)


class GoldenBenchmarkMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mutilated_words_pct: float
    boundary_mae_ms: float
    leaked_repetitions_pct: float
    residual_dead_air_sec_per_min: float
    passed: bool


def _overlap(
    left_start: float,
    left_end: float,
    right_start: float,
    right_end: float,
) -> float:
    return max(0.0, min(left_end, right_end) - max(left_start, right_start))


def _kept_intervals(plan: CutPlan) -> list[tuple[float, float]]:
    intervals: list[tuple[float, float]] = []
    for segment in plan.segments:
        start = frame_to_sample(
            segment.source_in_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        ) / plan.media.sample_rate
        end = frame_to_sample(
            segment.source_out_frame,
            plan.media.fps_num,
            plan.media.fps_den,
        ) / plan.media.sample_rate
        if end > start:
            intervals.append((start, end))
    return intervals


def _mutilated_words_pct(
    intervals: list[tuple[float, float]],
    protected: list[dict[str, Any]],
) -> float:
    if not protected:
        return 0.0
    mutilated = 0
    for item in protected:
        start = float(item.get("start_sec", 0.0))
        end = float(item.get("end_sec", 0.0))
        duration = end - start
        if duration <= 0:
            continue
        overlaps = [
            (max(start, left), min(end, right))
            for left, right in intervals
            if _overlap(start, end, left, right) > 0
        ]
        if not overlaps:
            continue
        covered = sum(right - left for left, right in overlaps)
        if covered < 0.85 * duration:
            mutilated += 1
            continue
        first_start = min(left for left, _ in overlaps)
        last_end = max(right for _, right in overlaps)
        if (
            first_start > start + 0.015
            or last_end < end - 0.015
        ):
            mutilated += 1
    return 100.0 * mutilated / len(protected)


def _boundary_mae_ms(
    intervals: list[tuple[float, float]],
    golden: list[tuple[float, float]],
) -> float:
    plan_bounds = sorted(
        {value for interval in intervals for value in interval}
    )
    golden_bounds = sorted(
        {value for interval in golden for value in interval}
    )
    if not plan_bounds or not golden_bounds:
        return 0.0 if not plan_bounds and not golden_bounds else 500.0
    remaining = list(plan_bounds)
    errors: list[float] = []
    for boundary in golden_bounds:
        if not remaining:
            errors.append(500.0)
            continue
        nearest = min(remaining, key=lambda item: abs(item - boundary))
        remaining.remove(nearest)
        errors.append(abs(nearest - boundary) * 1000.0)
    return sum(errors) / len(errors)


def _leaked_repetitions_pct(
    intervals: list[tuple[float, float]],
    forbidden: list[dict[str, Any]],
) -> float:
    if not forbidden:
        return 0.0
    leaked = 0
    for item in forbidden:
        start = float(item.get("start_sec", 0.0))
        end = float(item.get("end_sec", 0.0))
        duration = end - start
        if duration <= 0:
            continue
        overlap = sum(
            _overlap(start, end, left, right)
            for left, right in intervals
        )
        if overlap >= 0.4 * duration:
            leaked += 1
    return 100.0 * leaked / len(forbidden)


def _dead_air_sec_per_min(
    plan: CutPlan,
    intervals: list[tuple[float, float]],
    rms_db_10ms: Any,
) -> float:
    values = getattr(rms_db_10ms, "size", 0)
    if values == 0 or plan.edited_duration_sec <= 0:
        return 0.0
    threshold = estimate_noise_floor_db(rms_db_10ms) + 4.5
    dead_frames = 0
    for start, end in intervals:
        start_index = max(0, int(start * 100))
        end_index = min(len(rms_db_10ms), int(end * 100))
        run = 0
        for index in range(start_index, end_index):
            value = float(rms_db_10ms[index])
            if value <= threshold:
                run += 1
            else:
                if run >= 25:
                    dead_frames += run
                run = 0
        if run >= 25:
            dead_frames += run
    dead_seconds = dead_frames * 0.01
    return dead_seconds / (plan.edited_duration_sec / 60.0)


def evaluate_plan_against_golden(
    plan: CutPlan,
    rms_db_10ms: Any,
    golden: GoldenFixture,
) -> GoldenBenchmarkMetrics:
    intervals = _kept_intervals(plan)
    mutilated = _mutilated_words_pct(
        intervals, golden.protected_words
    )
    boundary = _boundary_mae_ms(intervals, golden.kept_intervals_sec)
    leaked = _leaked_repetitions_pct(
        intervals, golden.forbidden_repetitions
    )
    dead_air = _dead_air_sec_per_min(plan, intervals, rms_db_10ms)
    passed = (
        mutilated == 0.0
        and boundary <= 35.0
        and leaked <= 2.0
        and dead_air <= 0.5
        and bool(intervals)
    )
    return GoldenBenchmarkMetrics(
        mutilated_words_pct=round(mutilated, 3),
        boundary_mae_ms=round(boundary, 3),
        leaked_repetitions_pct=round(leaked, 3),
        residual_dead_air_sec_per_min=round(dead_air, 3),
        passed=passed,
    )


def _load_golden(path: Path) -> GoldenFixture:
    return GoldenFixture.model_validate_json(
        path.read_text(encoding="utf-8-sig")
    )


def _load_plan(path: Path) -> CutPlan:
    return CutPlan.model_validate_json(
        path.read_text(encoding="utf-8-sig")
    )


def _run_backend(
    video: Path,
    work: Path,
    golden_path: Path,
    *,
    backend: str,
    model_size: str,
    aggressiveness: Aggressiveness,
) -> tuple[GoldenBenchmarkMetrics, CutPlan]:
    import numpy as np

    from . import mcp_server

    work.mkdir(parents=True, exist_ok=True)
    mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        model_size,
        True,
        asr_backend=backend,  # type: ignore[arg-type]
    )
    mcp_server._plan_impl(
        str(work),
        aggressiveness,
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        False,
        require_full_read=False,
        inspect_long_gaps=False,
    )
    plan = _load_plan(work / "cut_plan.json")
    rms = np.load(work / "rms_10ms.npy", allow_pickle=False)
    metrics = evaluate_plan_against_golden(
        plan, rms, _load_golden(golden_path)
    )
    return metrics, plan


def _write_reports(
    output_dir: Path,
    results: dict[str, GoldenBenchmarkMetrics],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        name: metrics.model_dump(mode="json")
        for name, metrics in results.items()
    }
    (output_dir / "benchmark_report.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = ["# Golden Benchmark", ""]
    lines.append("| Backend | Mutilated % | Boundary MAE ms | Leaked % | Dead air s/min | Passed |")
    lines.append("| --- | ---: | ---: | ---: | ---: | --- |")
    for name, metrics in results.items():
        lines.append(
            f"| {name} | {metrics.mutilated_words_pct:.3f} | "
            f"{metrics.boundary_mae_ms:.3f} | "
            f"{metrics.leaked_repetitions_pct:.3f} | "
            f"{metrics.residual_dead_air_sec_per_min:.3f} | "
            f"{metrics.passed} |"
        )
    (output_dir / "benchmark_report.md").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-cut-benchmark")
    parser.add_argument("--video", required=True)
    parser.add_argument("--golden", required=True)
    parser.add_argument("--work-dir", default="")
    parser.add_argument(
        "--aggressiveness",
        choices=("relaxed", "balanced", "tight"),
        default="balanced",
    )
    parser.add_argument("--compare-backends", action="store_true")
    args = parser.parse_args(argv)

    video = Path(args.video).expanduser().resolve()
    golden = Path(args.golden).expanduser().resolve()
    root = (
        Path(args.work_dir).expanduser().resolve()
        if args.work_dir
        else video.parent / "vf-cut-benchmark"
    )
    if not video.is_file():
        raise SystemExit(f"video not found: {video}")
    if not golden.is_file():
        raise SystemExit(f"golden fixture not found: {golden}")

    runs = [
        ("faster_whisper", "large-v3", "faster_whisper"),
        (
            "crisper_whisper",
            "nyralabs/CrisperWhisper2.0_large",
            "crisper_whisper",
        ),
    ]
    if not args.compare_backends:
        runs = runs[:1]
    results: dict[str, GoldenBenchmarkMetrics] = {}
    for label, model_size, backend in runs:
        work = root / label
        metrics, _ = _run_backend(
            video,
            work,
            golden,
            backend=backend,
            model_size=model_size,
            aggressiveness=args.aggressiveness,  # type: ignore[arg-type]
        )
        results[label] = metrics
    _write_reports(root, results)
    for name, metrics in results.items():
        print(name, metrics.model_dump(mode="json"))
    return 0 if all(metrics.passed for metrics in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
