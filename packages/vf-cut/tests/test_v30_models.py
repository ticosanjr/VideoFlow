from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vf_cut import media, models


def _media() -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/video.mp4",
        duration_sec=1.0,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        total_frames=30,
    )


def test_atomic_clip_validates_bounds_and_defaults() -> None:
    clip = models.AtomicClip(
        clip_id=3,
        start_sample=0,
        end_sample=48000,
        text="fala",
        flags=["FILLER"],
    )

    assert clip.kind == "speech"
    assert clip.peak_db == -20.0
    assert clip.retake_group is None
    assert clip.flags == ["FILLER"]

    with pytest.raises(ValidationError):
        models.AtomicClip(
            clip_id=4,
            start_sample=48000,
            end_sample=48000,
        )


def test_review_flag_accepts_planned_kinds() -> None:
    flag = models.ReviewFlag(
        kind="non_speech_audio",
        clip_ids=[2],
        source_start_sec=12.0,
        source_end_sec=35.0,
        snippet="música",
    )

    assert flag.kind == "non_speech_audio"
    assert flag.clip_ids == [2]
    assert flag.edit_sec is None


def test_cut_plan_v3_clip_fields_default_empty() -> None:
    plan = models.CutPlan(
        source_path="/tmp/video.mp4",
        media=_media(),
        aggressiveness="balanced",
        profile=models.resolve_profile("balanced"),
        cut_mode="hard",
        total_timeline_samples=0,
        edited_duration_sec=0.0,
    )

    assert plan.version == "4.0"
    assert plan.dropped_clip_ids == []
    assert plan.confirmed_keep_clip_ids == []
    assert plan.review_flags == []


def test_profiles_match_v31_table() -> None:
    expected = {
        "relaxed": (420, 240, 90, 160, 15),
        "balanced": (300, 140, 80, 140, 12),
        "tight": (220, 60, 60, 130, 5),
    }
    for name, values in expected.items():
        profile = models.AGGRESSIVENESS_PROFILES[name]  # type: ignore[index]
        assert (
            profile.min_silence_ms,
            profile.max_pause_ms,
            profile.pad_before_ms,
            profile.pad_after_ms,
            profile.crossfade_ms,
        ) == values

    with pytest.raises(ValidationError):
        models.resolve_profile("balanced", pad_before_ms=29)
    with pytest.raises(ValidationError):
        models.resolve_profile("balanced", pad_after_ms=49)


def test_media_info_exposes_applied_gain_db() -> None:
    assert _media().applied_gain_db == 0.0


def test_analysis_assets_persist_applied_gain_db(
    make_mp4,
    tmp_path: Path,
) -> None:
    video = make_mp4("gain.mp4", seconds=1.0)
    work = tmp_path / "work"

    assets = media.ensure_analysis_assets(video, work)

    assert assets.media.applied_gain_db == assets.applied_gain_db
    assert assets.applied_gain_db != 0.0
    payload = json.loads((work / "media.json").read_text(encoding="utf-8"))
    assert payload["applied_gain_db"] == pytest.approx(
        assets.applied_gain_db
    )
