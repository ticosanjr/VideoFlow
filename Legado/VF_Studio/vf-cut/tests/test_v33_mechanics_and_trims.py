from __future__ import annotations

import numpy as np

from vf_cut import models, planner


def _clip(clip_id: int, start: float, end: float) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(end),
    )


def _words_with_gaps(
    text: str,
    gaps: set[int],
) -> list[models.Word]:
    words: list[models.Word] = []
    cursor = 0.0
    for index, token in enumerate(text.split()):
        if index in gaps:
            cursor += 0.4
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(cursor),
                end_sample=models.seconds_to_samples(cursor + 0.18),
                probability=0.9,
            )
        )
        cursor += 0.2
    return words


def _clip_with_gaps(
    clip_id: int,
    text: str,
    gaps: set[int],
) -> models.AtomicClip:
    words = _words_with_gaps(text, gaps)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.5),
        text=text,
        words=words,
    )


def test_tight_padding_preserves_profile_pads() -> None:
    first = _clip(1, 1.0, 2.0)
    second = _clip(2, 4.0, 5.0)
    groups = [
        [models.seconds_to_samples(1.0), models.seconds_to_samples(2.0), [first], 0],
        [models.seconds_to_samples(4.0), models.seconds_to_samples(5.0), [second], 1],
    ]

    intervals = planner._clip_padded_intervals(
        groups,
        media_samples=models.seconds_to_samples(10.0),
        pad_before_ms=60,
        pad_after_ms=110,
        max_pause_ms=60,
    )

    assert intervals[0][1] == models.seconds_to_samples(2.0) + 110 * 48
    assert intervals[1][0] == models.seconds_to_samples(4.0) - 60 * 48


def test_trimmed_edges_receive_zero_padding() -> None:
    first = _clip(1, 1.0, 2.0)
    first.trimmed_right = True
    second = _clip(2, 4.0, 5.0)
    second.trimmed_left = True
    groups = [
        [models.seconds_to_samples(1.0), models.seconds_to_samples(2.0), [first], 0],
        [models.seconds_to_samples(4.0), models.seconds_to_samples(5.0), [second], 1],
    ]

    intervals = planner._clip_padded_intervals(
        groups,
        media_samples=models.seconds_to_samples(10.0),
        pad_before_ms=60,
        pad_after_ms=110,
        max_pause_ms=60,
    )

    assert intervals[0][1] == models.seconds_to_samples(2.0)
    assert intervals[1][0] == models.seconds_to_samples(4.0)


def test_clip_trim_applies_start_and_end_together() -> None:
    clip = _clip_with_gaps(
        7,
        "um dois tres quatro cinco seis",
        {2, 5},
    )
    rms = np.full(300, -20.0, dtype=np.float64)
    rms[40:80] = -60.0
    rms[140:180] = -60.0

    trimmed, applied, reverted = planner._apply_clip_trims(
        [clip],
        [
            models.ClipTrim(
                clip_id=7,
                trim_start_at_word_index=2,
                trim_end_before_word_index=5,
            )
        ],
        rms_db_10ms=rms,
    )

    assert reverted == []
    assert len(applied) == 1
    assert trimmed[0].text == "tres quatro cinco"
    assert trimmed[0].trimmed_left is True
    assert trimmed[0].trimmed_right is True
    assert trimmed[0].start_sample > clip.start_sample
    assert trimmed[0].end_sample < clip.end_sample


def test_force_trim_with_overlapping_words_never_reverts() -> None:
    clip = models.AtomicClip(
        clip_id=9,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.5),
        text="um dois tres",
        words=[
            models.Word(
                index=0,
                text="um",
                start_sample=0,
                end_sample=models.seconds_to_samples(0.50),
            ),
            models.Word(
                index=1,
                text="dois",
                start_sample=models.seconds_to_samples(0.40),
                end_sample=models.seconds_to_samples(0.90),
            ),
            models.Word(
                index=2,
                text="tres",
                start_sample=models.seconds_to_samples(0.80),
                end_sample=models.seconds_to_samples(1.20),
            ),
        ],
    )

    trimmed, applied, reverted = planner._apply_clip_trims(
        [clip],
        [
            models.ClipTrim(
                clip_id=9,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
        rms_db_10ms=np.full(150, -20.0),
    )

    assert reverted == []
    assert len(applied) == 1
    assert trimmed[0].trimmed_right is True
    assert trimmed[0].end_sample != clip.end_sample


def test_force_trim_sets_at_least_15ms_fade() -> None:
    clip = _clip_with_gaps(12, "um dois tres quatro", {2})
    media = models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=18.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=540,
        has_audio=True,
    )

    plan = planner.build_plan(
        media=media,
        clips=[clip],
        rms_db_10ms=np.full(250, -20.0),
        trim_clips=[
            models.ClipTrim(
                clip_id=12,
                trim_end_before_word_index=2,
                force=True,
            )
        ],
    )

    assert len(plan.applied_trims) == 1
    assert plan.segments
    base = plan.profile.crossfade_ms * 48
    assert plan.segments[0].fade_in_samples == base
    assert plan.segments[-1].fade_out_samples >= 6 * 48


def test_trim_with_both_boundaries_reverts_atomically() -> None:
    clip = _clip_with_gaps(
        10,
        "um dois tres quatro cinco seis",
        {2, 5},
    )
    rms = np.full(300, -20.0, dtype=np.float64)
    rms[140:180] = -60.0

    trimmed, applied, reverted = planner._apply_clip_trims(
        [clip],
        [
            models.ClipTrim(
                clip_id=10,
                trim_start_at_word_index=2,
                trim_end_before_word_index=5,
            )
        ],
        rms_db_10ms=rms,
    )

    assert applied == []
    assert reverted
    assert trimmed[0].start_sample == clip.start_sample
    assert trimmed[0].end_sample == clip.end_sample
    assert trimmed[0].text == clip.text
    assert trimmed[0].trimmed_left is False
    assert trimmed[0].trimmed_right is False
