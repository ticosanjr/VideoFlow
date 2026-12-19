from __future__ import annotations

import numpy as np

from vf_cut import models, planner


def _clip(
    *,
    previous_end: float = 1.0,
    next_start: float = 1.2,
    clip_end: float = 2.0,
) -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(clip_end),
        text="anterior proxima",
        words=[
            models.Word(
                index=0,
                text="anterior",
                start_sample=models.seconds_to_samples(0.7),
                end_sample=models.seconds_to_samples(previous_end),
            ),
            models.Word(
                index=1,
                text="proxima",
                start_sample=models.seconds_to_samples(next_start),
                end_sample=models.seconds_to_samples(next_start + 0.2),
            ),
        ],
    )


def test_min_rms_cut_end_never_enters_previous_word() -> None:
    rms = np.full(200, -20.0, dtype=np.float64)
    rms[96] = -75.0
    rms[110] = -55.0
    clip = _clip()
    lower = models.seconds_to_samples(1.0)
    upper = models.seconds_to_samples(1.2)

    candidate = planner._min_rms_cut(
        clip,
        lower,
        upper,
        rms,
        direction="end",
    )

    assert candidate >= lower
    assert candidate <= upper


def test_min_rms_cut_start_never_enters_next_word() -> None:
    rms = np.full(200, -20.0, dtype=np.float64)
    rms[124] = -75.0
    rms[112] = -55.0
    clip = _clip()
    lower = models.seconds_to_samples(1.0)
    upper = models.seconds_to_samples(1.2)

    candidate = planner._min_rms_cut(
        clip,
        lower,
        upper,
        rms,
        direction="start",
    )

    assert candidate <= upper
    assert candidate >= lower


def test_tail_protected_cut_preserves_decay_and_breath() -> None:
    rms = np.full(200, -60.0, dtype=np.float64)
    rms[100:104] = -20.0
    hf = np.full(200, -75.0, dtype=np.float64)
    clip = _clip()

    candidate = planner._tail_protected_cut(
        clip,
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.12),
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
    )

    assert candidate >= models.seconds_to_samples(1.04)
    assert candidate <= models.seconds_to_samples(1.11)


def test_tail_protected_cut_handles_touching_words() -> None:
    rms = np.full(200, -20.0, dtype=np.float64)
    hf = np.full(200, -75.0, dtype=np.float64)
    clip = _clip(next_start=1.005)

    candidate = planner._tail_protected_cut(
        clip,
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.0),
        models.seconds_to_samples(1.005),
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
    )

    assert 0 < candidate < clip.end_sample


def test_trim_end_applies_tail_protection() -> None:
    rms = np.full(200, -60.0, dtype=np.float64)
    rms[100:104] = -20.0
    hf = np.full(200, -75.0, dtype=np.float64)
    clip = _clip(next_start=1.12)

    trimmed, applied, reverted, _, _ = planner._apply_clip_trims_ex(
        [clip],
        [
            models.ClipTrim(
                clip_id=1,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
        rms_db_10ms=rms,
        hf_rms_db_10ms=hf,
    )

    assert reverted == []
    assert applied
    assert trimmed[0].end_sample >= models.seconds_to_samples(1.04)
    assert trimmed[0].end_sample <= models.seconds_to_samples(1.11)


def test_excision_left_edge_applies_tail_protection() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(2.0),
        text="um dois tres",
        words=[
            models.Word(
                index=0,
                text="um",
                start_sample=models.seconds_to_samples(0.7),
                end_sample=models.seconds_to_samples(1.0),
            ),
            models.Word(
                index=1,
                text="dois",
                start_sample=models.seconds_to_samples(1.12),
                end_sample=models.seconds_to_samples(1.3),
            ),
            models.Word(
                index=2,
                text="tres",
                start_sample=models.seconds_to_samples(1.4),
                end_sample=models.seconds_to_samples(1.6),
            ),
        ],
    )
    rms = np.full(200, -60.0, dtype=np.float64)
    rms[100:104] = -20.0
    hf = np.full(200, -75.0, dtype=np.float64)

    _, applied, reverted, excised, used = planner._apply_clip_trims_ex(
        [clip],
        [
            models.ClipTrim(
                clip_id=1,
                excise_ranges=[
                    models.ClipExcision(
                        start_word_index=1,
                        end_before_word_index=2,
                    )
                ],
            )
        ],
        rms_db_10ms=rms,
        hf_rms_db_10ms=hf,
    )

    assert reverted == []
    assert applied
    assert used is True
    assert excised
    assert excised[0].to_samples()[0] >= models.seconds_to_samples(1.04)


def _plan_clip(clip_id: int, start: float) -> models.AtomicClip:
    words = []
    for index, token in enumerate("um dois tres".split()):
        word_start = start + index * 0.20
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(word_start),
                end_sample=models.seconds_to_samples(
                    word_start + 0.15
                ),
            )
        )
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(start + 1.0),
        text="um dois tres",
        words=words,
    )


def _media(duration: float) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration * 30)),
        has_audio=True,
    )


def test_surgical_fade_only_on_forced_edge() -> None:
    clips = [
        _plan_clip(0, 1.0),
        _plan_clip(1, 4.0),
        _plan_clip(2, 7.0),
    ]
    plan = planner.build_plan(
        media=_media(10.0),
        clips=clips,
        rms_db_10ms=np.full(1000, -20.0, dtype=np.float64),
        aggressiveness="tight",
        trim_clips=[
            models.ClipTrim(
                clip_id=1,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
    )

    assert len(plan.segments) == 3
    base = plan.profile.crossfade_ms * 48
    assert plan.segments[0].fade_out_samples == base
    assert plan.segments[2].fade_in_samples == base
    assert plan.segments[1].fade_out_samples == 6 * 48


def test_verify_discard_range_snaps_to_valley() -> None:
    rms = np.full(1000, -60.0, dtype=np.float64)
    rms[498:502] = -75.0
    rms[598:602] = -75.0
    ranges = [
        models.DiscardRange(
            start_sec=5.03,
            end_sec=5.97,
            reason="verify_heard_repetition",
        )
    ]

    snapped, forced = planner._snap_verify_discard_ranges(ranges, rms)

    start, end = snapped[0].to_samples()
    assert start < models.seconds_to_samples(5.03)
    assert end > models.seconds_to_samples(5.97)
    assert forced == {start, end}


def test_verify_discard_range_forces_fades() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(10.0),
        text="conteudo",
    )
    rms = np.full(1000, -60.0, dtype=np.float64)
    rms[498:502] = -75.0
    rms[598:602] = -75.0
    plan = planner.build_plan(
        media=_media(10.0),
        clips=[clip],
        rms_db_10ms=rms,
        discard_ranges=[
            models.DiscardRange(
                start_sec=5.03,
                end_sec=5.97,
                reason="verify_heard_repetition",
            )
        ],
    )

    assert len(plan.segments) == 2
    assert plan.segments[0].fade_out_samples >= 6 * 48
    assert plan.segments[1].fade_in_samples >= 6 * 48
