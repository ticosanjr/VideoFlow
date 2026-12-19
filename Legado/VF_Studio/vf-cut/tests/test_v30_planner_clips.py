from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from vf_cut import models, planner


def _media(duration: float = 20.0, fps: int = 30) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=fps,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration * fps)),
        has_audio=True,
    )


def _clip(
    clip_id: int,
    start: float,
    end: float,
    *,
    kind: str = "speech",
    text: str = "",
    flags: list[str] | None = None,
    retake_group: int | None = None,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        kind=kind,  # type: ignore[arg-type]
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
        text=text,
        flags=flags or [],  # type: ignore[arg-type]
        retake_group=retake_group,
    )


def _rms(duration: float, value: float = -80.0) -> np.ndarray:
    rms = np.full(int(round(duration * 100)), value, dtype=np.float64)
    return rms


def _work(
    root: Path,
    media: models.MediaInfo,
    clips: list[models.AtomicClip],
    rms: np.ndarray,
) -> Path:
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(
        media.model_dump_json(indent=2),
        encoding="utf-8",
    )
    (work / "clips.json").write_text(
        json.dumps(
            {"clips": [clip.model_dump(mode="json") for clip in clips]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (work / "transcript.json").write_text(
        json.dumps(
            {"clips": [clip.model_dump(mode="json") for clip in clips]}
        ),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", rms)
    return work


def test_three_clips_make_three_silent_segments_and_profiles_are_monotonic() -> None:
    media = _media(18.0)
    clips = [
        _clip(0, 1.0, 2.0, text="um"),
        _clip(1, 7.0, 8.0, text="dois"),
        _clip(2, 13.0, 14.0, text="tres"),
    ]
    rms = _rms(18.0)

    plans = {
        name: planner.build_plan(
            media=media,
            clips=clips,
            rms_db_10ms=rms,
            aggressiveness=name,  # type: ignore[arg-type]
        )
        for name in ("relaxed", "balanced", "tight")
    }

    for plan in plans.values():
        assert plan.version == "4.0"
        assert len(plan.segments) == 3
        assert plan.risky_cuts == []
        assert plan.repetition_gate_passed is True

    assert (
        plans["relaxed"].edited_duration_sec
        >= plans["balanced"].edited_duration_sec
        >= plans["tight"].edited_duration_sec
    )
    assert plans["relaxed"].edited_duration_sec > plans["tight"].edited_duration_sec


def test_adjacent_kept_clips_merge_without_useless_cut() -> None:
    media = _media(10.0)
    clips = [
        _clip(0, 1.0, 2.0, text="um"),
        _clip(1, 2.15, 3.0, text="dois"),
    ]

    plan = planner.build_plan(
        media=media,
        clips=clips,
        rms_db_10ms=_rms(10.0),
    )

    assert len(plan.segments) == 1


def test_non_speech_audio_is_kept_and_flagged(tmp_path: Path) -> None:
    media = _media(25.0)
    clips = [
        _clip(
            0,
            1.0,
            24.0,
            kind="non_speech_audio",
            text="música",
            flags=["NON_SPEECH_AUDIO"],
        )
    ]
    work = _work(tmp_path, media, clips, _rms(25.0, -6.0))

    plan = planner.build_cut_plan(work)

    assert plan.repetition_gate_passed is True
    assert plan.review_flags
    assert plan.review_flags[0].kind == "non_speech_audio"
    review = (work / "review_script.md").read_text(encoding="utf-8")
    assert "## Trechos Sem Fala Mantidos" in review
    assert "C0" in review


def test_internal_stutter_survives_and_is_only_a_review_flag() -> None:
    media = _media(8.0)
    clips = [
        _clip(
            0,
            1.0,
            3.0,
            text="do do Zuckerberg",
            flags=["INTERNAL_STUTTER"],
        )
    ]

    plan = planner.build_plan(
        media=media,
        clips=clips,
        rms_db_10ms=_rms(8.0),
    )

    assert plan.repetition_gate_passed is True
    assert plan.review_flags
    assert plan.review_flags[0].kind == "internal_stutter"


def test_retake_gate_and_merge_mode(tmp_path: Path) -> None:
    media = _media(20.0)
    clips = [
        _clip(0, 1.0, 3.0, text="o mesmo texto aqui", retake_group=0),
        _clip(1, 13.0, 15.0, text="o mesmo texto aqui", retake_group=0),
    ]
    work = _work(tmp_path, media, clips, _rms(20.0))

    blocked = planner.build_cut_plan(work)
    assert blocked.repetition_gate_passed is False

    merged = planner.build_cut_plan(
        work,
        update_mode="merge",
        add_discard_clip_ids=[0],
    )

    assert merged.repetition_gate_passed is True
    assert 0 in merged.dropped_clip_ids
    assert (work / "dropped_clips_diff.md").is_file()
    diff = (work / "dropped_clips_diff.md").read_text(encoding="utf-8")
    assert "C0" in diff
    assert "C1" in diff


def test_dry_run_does_not_write_any_file(tmp_path: Path) -> None:
    media = _media(10.0)
    clips = [_clip(0, 1.0, 2.0, text="um")]
    work = _work(tmp_path, media, clips, _rms(10.0))

    before = {
        path.name: (
            hashlib.sha256(path.read_bytes()).hexdigest(),
            path.stat().st_mtime_ns,
        )
        for path in work.iterdir()
        if path.is_file()
    }

    plan = planner.build_cut_plan(work, dry_run=True)

    after = {
        path.name: (
            hashlib.sha256(path.read_bytes()).hexdigest(),
            path.stat().st_mtime_ns,
        )
        for path in work.iterdir()
        if path.is_file()
    }
    assert plan.segments
    assert before == after
    assert not (work / "cut_plan.json").exists()
    assert not (work / "dropped_clips_diff.md").exists()
