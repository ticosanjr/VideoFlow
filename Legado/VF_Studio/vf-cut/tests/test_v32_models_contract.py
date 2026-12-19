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


def _word(index: int, start: float, end: float, text: str) -> models.Word:
    return models.Word(
        index=index,
        text=text,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
    )


def test_atomic_clip_v32_words_default_empty_and_accepts_words() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=48000,
    )
    assert clip.words == []

    words = [
        _word(0, 0.0, 0.4, "numa"),
        _word(1, 0.4, 0.8, "entrevista"),
    ]
    clip_with_words = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=48000,
        words=words,
    )
    assert clip_with_words.words == words


def test_clip_trim_requires_at_least_one_boundary() -> None:
    end_trim = models.ClipTrim(
        clip_id=45,
        trim_end_before_word_index=3,
    )
    assert end_trim.trim_end_before_word_index == 3
    assert end_trim.force is False

    start_trim = models.ClipTrim(
        clip_id=45,
        trim_start_at_word_index=2,
        force=True,
    )
    assert start_trim.trim_start_at_word_index == 2
    assert start_trim.force is True

    both = models.ClipTrim(
        clip_id=45,
        trim_start_at_word_index=1,
        trim_end_before_word_index=3,
    )
    assert both.trim_start_at_word_index == 1
    assert both.trim_end_before_word_index == 3

    with pytest.raises(ValidationError):
        models.ClipTrim(clip_id=45)
    with pytest.raises(ValidationError):
        models.ClipTrim(
            clip_id=45,
            trim_start_at_word_index=3,
            trim_end_before_word_index=3,
        )


def test_long_silent_gap_validates_bounds() -> None:
    gap = models.LongSilentGap(
        source_start_sec=578.85,
        source_end_sec=821.75,
        duration_sec=242.9,
        edit_sec=500.0,
        reason="silence",
    )
    assert gap.duration_sec == pytest.approx(242.9)

    with pytest.raises(ValidationError):
        models.LongSilentGap(
            source_start_sec=10.0,
            source_end_sec=10.0,
            duration_sec=0.0,
            edit_sec=1.0,
        )


def test_residual_repetition_accepts_v32_kinds_and_action() -> None:
    for kind in (
        "containment_retake",
        "fragmented_retake",
        "boundary_overlap",
    ):
        residual = models.ResidualRepetition(
            kind=kind,
            sentence_ids=[45, 48],
            snippet="Nenhuma companhia aérea",
            similarity=0.9,
            suggested_action={
                "clip_id": 45,
                "trim_end_before_word_index": 12,
            },
        )
        assert residual.kind == kind
        assert residual.suggested_action is not None


def test_cut_plan_v32_fields_default_empty() -> None:
    plan = models.CutPlan(
        source_path="/tmp/video.mp4",
        media=_media(),
        aggressiveness="balanced",
        profile=models.resolve_profile("balanced"),
        cut_mode="hard",
        total_timeline_samples=0,
        edited_duration_sec=0.0,
    )

    assert plan.applied_trims == []
    assert plan.reverted_trims == []
    assert plan.long_silent_gaps == []
