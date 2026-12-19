from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from vf_cut import models


def test_make_cut_plan_fixture_is_valid(
    make_cut_plan: Callable[..., models.CutPlan],
) -> None:
    plan = make_cut_plan()

    assert len(plan.segments) == 4
    assert len(plan.removed_segments) == 5
    assert plan.segments[0].timeline_in_frame == 0
    assert plan.segments[0].audio_timeline_in_sample == 0
    assert Path(plan.source_path).is_file()

    kept_frames = sum(
        segment.source_out_frame - segment.source_in_frame
        for segment in plan.segments
    )
    removed_frames = sum(
        models.sample_to_frame(
            segment.source_out_sample, plan.media.fps_num, plan.media.fps_den
        )
        - models.sample_to_frame(
            segment.source_in_sample, plan.media.fps_num, plan.media.fps_den
        )
        for segment in plan.removed_segments
    )
    assert kept_frames == 400
    assert removed_frames == 300
    assert kept_frames + removed_frames == plan.media.total_frames
