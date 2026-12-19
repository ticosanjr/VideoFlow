from __future__ import annotations

import pytest
from pydantic import ValidationError

from vf_cut import models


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


def _gap() -> models.LongSilentGap:
    return models.LongSilentGap(
        source_start_sec=10.0,
        source_end_sec=42.0,
        duration_sec=32.0,
        edit_sec=5.0,
    )


def test_clip_trim_accepts_start_end_or_both() -> None:
    start = models.ClipTrim(
        clip_id=1,
        trim_start_at_word_index=1,
        expected_start_word="gente",
    )
    end = models.ClipTrim(
        clip_id=1,
        trim_end_before_word_index=4,
        expected_end_before_word="fim",
    )
    both = models.ClipTrim(
        clip_id=1,
        trim_start_at_word_index=1,
        trim_end_before_word_index=4,
        expected_start_word="gente",
        expected_end_before_word="fim",
    )

    assert start.trim_start_at_word_index == 1
    assert start.expected_start_word == "gente"
    assert end.trim_end_before_word_index == 4
    assert end.expected_end_before_word == "fim"
    assert both.trim_start_at_word_index == 1
    assert both.trim_end_before_word_index == 4
    assert both.expected_start_word == "gente"
    assert both.expected_end_before_word == "fim"

    with pytest.raises(ValidationError):
        models.ClipTrim(clip_id=1)
    with pytest.raises(ValidationError):
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=4,
            trim_end_before_word_index=4,
        )
    with pytest.raises(ValidationError):
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=5,
            trim_end_before_word_index=4,
        )


def test_atomic_clip_trim_flags_default_false() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=48000,
    )

    assert clip.trimmed_left is False
    assert clip.trimmed_right is False


def test_long_silent_gap_visual_fields() -> None:
    gap = _gap()

    assert gap.visual_motion_score is None
    assert gap.visual_kind == "unchecked"

    checked = gap.model_copy(
        update={
            "visual_motion_score": 3.4,
            "visual_kind": "active_visual_broll",
        }
    )
    assert checked.visual_motion_score == 3.4
    assert checked.visual_kind == "active_visual_broll"

    with pytest.raises(ValidationError):
        models.LongSilentGap(
            source_start_sec=10.0,
            source_end_sec=42.0,
            duration_sec=32.0,
            edit_sec=5.0,
            visual_kind="moving",
        )


def test_short_boundary_echo_residual_is_accepted() -> None:
    residual = models.ResidualRepetition(
        kind="short_boundary_echo",
        sentence_ids=[1, 2],
        snippet="Absurdo! | Absurdo, né, gente?",
        similarity=0.9,
        suggested_action={"drop_clip_ids": [1]},
    )

    assert residual.kind == "short_boundary_echo"
    assert residual.suggested_action is not None


def test_aborted_clip_residual_is_accepted() -> None:
    residual = models.ResidualRepetition(
        kind="aborted_clip",
        sentence_ids=[9, 10],
        snippet="esse envo... | essa evolução",
        suggested_action={"drop_clip_ids": [9]},
    )

    assert residual.kind == "aborted_clip"
    assert residual.sentence_ids == [9, 10]


def test_v33_warning_models_and_plan_defaults() -> None:
    destructive = models.DestructiveDropWarning(
        clip_id=54,
        source_start_sec=100.0,
        source_end_sec=114.0,
        unique_content_words=12,
        coverage_ratio=0.2,
        text="bloco único",
        note="conteúdo único",
    )
    broken = models.BrokenContinuityWarning(
        clip_id=10,
        previous_kept_clip_id=7,
        dropped_between_ids=[8, 9],
        starts_with="essa evolução",
        note="frase começa no meio",
    )

    assert destructive.coverage_ratio == 0.2
    assert broken.dropped_between_ids == [8, 9]

    plan = models.CutPlan(
        source_path="/tmp/video.mp4",
        media=_media(),
        aggressiveness="balanced",
        profile=models.resolve_profile("balanced"),
        cut_mode="hard",
        total_timeline_samples=0,
        edited_duration_sec=0.0,
    )

    assert plan.confirm_drop_clip_ids == []
    assert plan.destructive_drop_warnings == []
    assert plan.broken_continuity_warnings == []

    with pytest.raises(ValidationError):
        models.DestructiveDropWarning(
            clip_id=54,
            source_start_sec=100.0,
            source_end_sec=114.0,
            unique_content_words=0,
            coverage_ratio=0.2,
            text="x",
            note="x",
        )

def test_verify_summary_defaults_and_plan_field() -> None:
    summary = models.VerifySummary()
    assert summary.dead_silences_count == 0
    assert summary.dead_silences == []
    assert summary.heard_repetitions_count == 0
    assert summary.heard_repetitions == []
    assert summary.elapsed_sec == 0.0
    assert summary.verify_script_path == ""
    assert summary.verify_report_path == ""

    plan = models.CutPlan(
        source_path="/tmp/video.mp4",
        media=_media(),
        aggressiveness="balanced",
        profile=models.resolve_profile("balanced"),
        cut_mode="hard",
        total_timeline_samples=0,
        edited_duration_sec=0.0,
    )
    assert plan.verify_summary is None

    with pytest.raises(ValidationError):
        models.VerifySummary(dead_silences_count=-1)
