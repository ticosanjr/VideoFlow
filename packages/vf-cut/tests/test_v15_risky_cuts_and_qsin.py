from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from vf_cut import mcp_server, media, models, planner

ROOT = Path(__file__).resolve().parents[1]


def _rms(total_frames: int, value: float = -60.0) -> np.ndarray:
    bins = total_frames * 60 // 100 + 2
    return np.full(bins, value, dtype=np.float64)


def _edge_index(frame: int) -> int:
    return models.frame_to_sample(frame, 60, 1) // 480


def _clips_with_word() -> list[models.AtomicClip]:
    word = models.Word(
        index=0,
        text="risco",
        start_sample=models.seconds_to_samples(2.45),
        end_sample=models.seconds_to_samples(2.55),
        probability=0.9,
    )
    return [
        models.AtomicClip(
            clip_id=1,
            text="risco",
            start_sample=models.seconds_to_samples(2.4),
            end_sample=models.seconds_to_samples(2.6),
            words=[word],
        )
    ]


def test_audit_is_strictly_read_only(
    make_cut_plan: Callable[..., models.CutPlan],
) -> None:
    plan = make_cut_plan()
    rms = _rms(plan.media.total_frames)
    rms[_edge_index(150)] = -14.0

    before = plan.model_dump(mode="json")
    risky = planner.audit_risky_cuts(
        plan, rms, noise_floor_db=-55.0, clips=_clips_with_word()
    )
    after = plan.model_dump(mode="json")

    assert before == after
    assert plan.risky_cuts == []
    assert len(risky) == 1


def test_audit_finds_high_energy_edge_with_word(
    make_cut_plan: Callable[..., models.CutPlan],
) -> None:
    plan = make_cut_plan()
    rms = _rms(plan.media.total_frames)
    rms[_edge_index(150)] = -14.0

    risky = planner.audit_risky_cuts(
        plan, rms, noise_floor_db=-55.0, clips=_clips_with_word()
    )

    assert len(risky) == 1
    item = risky[0]
    assert item.clip_id == "C1"
    assert item.edge == "end"
    assert item.source_sec == pytest.approx(2.5)
    assert item.edit_sec == pytest.approx(100 / 60)
    assert item.edge_db == pytest.approx(-14.0)
    assert item.margin_above_floor_db == pytest.approx(41.0)
    assert item.nearby_word == "risco"


def test_audit_ignores_silent_edges(
    make_cut_plan: Callable[..., models.CutPlan],
) -> None:
    plan = make_cut_plan()
    rms = _rms(plan.media.total_frames, -55.0)

    assert planner.audit_risky_cuts(
        plan, rms, noise_floor_db=-55.0, clips=_clips_with_word()
    ) == []


def test_audit_ignores_global_video_boundaries(
    make_cut_plan: Callable[..., models.CutPlan],
) -> None:
    plan = make_cut_plan(kept_ranges=((0, 700),))
    rms = _rms(plan.media.total_frames, -14.0)

    assert planner.audit_risky_cuts(
        plan, rms, noise_floor_db=-55.0
    ) == []


def test_audit_handles_empty_rms(
    make_cut_plan: Callable[..., models.CutPlan],
) -> None:
    plan = make_cut_plan()

    assert planner.audit_risky_cuts(
        plan, np.array([], dtype=np.float64)
    ) == []


def test_review_script_lists_risky_cuts_only_when_present(
    make_cut_plan: Callable[..., models.CutPlan],
    tmp_path: Path,
) -> None:
    plan = make_cut_plan()
    rms = _rms(plan.media.total_frames)
    rms[_edge_index(150)] = -14.0
    clips = _clips_with_word()
    risky = planner.audit_risky_cuts(
        plan,
        rms,
        noise_floor_db=-55.0,
        clips=clips,
    )
    plan_with_risks = plan.model_copy(update={"risky_cuts": risky})

    planner._write_clip_review_artifacts(tmp_path, plan_with_risks, clips)
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")
    assert "## Cortes Arriscados" in review
    assert "risco" in review
    assert "SRC 00:02.5" in review

    planner._write_clip_review_artifacts(tmp_path, plan, clips)
    clean_review = (tmp_path / "review_script.md").read_text(encoding="utf-8")
    assert "Nenhum corte arriscado." in clean_review


def test_cut_plan_payload_exposes_risky_cuts(
    make_cut_plan: Callable[..., models.CutPlan],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = make_cut_plan()
    risky = models.RiskyCut(
        clip_id="s1",
        edge="end",
        edit_sec=100 / 60,
        source_sec=2.5,
        edge_db=-14.0,
        margin_above_floor_db=41.0,
        nearby_word="risco",
    )
    plan_with_risks = plan.model_copy(update={"risky_cuts": [risky]})

    monkeypatch.setattr(
        mcp_server.planner,
        "build_cut_plan",
        lambda *args, **kwargs: plan_with_risks,
    )

    payload = mcp_server._plan_impl(
        str(tmp_path),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        True,
    )

    assert payload["risky_cuts_count"] == 1
    assert payload["risky_cuts"][0]["clip_id"] == "s1"
    assert payload["risky_cuts"][0]["nearby_word"] == "risco"


def test_agents_mentions_risky_cuts_within_line_limit() -> None:
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 70
    assert "risky_cuts_count" in text
    assert "## Cortes Arriscados" in text


def _tight_plan(video: Path) -> models.CutPlan:
    info = media.probe_media(video)
    clips = [
        models.AtomicClip(
            clip_id=index,
            text=f"take {index}",
            start_sample=models.seconds_to_samples(start),
            end_sample=models.seconds_to_samples(end),
        )
        for index, (start, end) in enumerate(
            ((0.2, 0.5), (0.9, 1.2), (1.6, 1.9), (2.3, 2.6)),
            start=1,
        )
    ]
    rms = np.full(int(round(info.duration_sec * 100)), -60.0)
    return planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=rms,
        aggressiveness="tight",
        cut_mode="hard",
    )
