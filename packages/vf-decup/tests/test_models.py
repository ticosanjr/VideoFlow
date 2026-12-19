from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from vf_decup import models


def _media(
    *,
    fps_num: int = 30,
    fps_den: int = 1,
    total_frames: int = 600,
) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=total_frames * fps_den / fps_num,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=fps_den,
        total_frames=total_frames,
        has_audio=True,
    )


def _segment(
    clip_id: str,
    *,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
    audio_source_in_sample: int | None = None,
    audio_source_out_sample: int | None = None,
    audio_timeline_in_sample: int | None = None,
    audio_timeline_out_sample: int | None = None,
    fps_num: int = 30,
    fps_den: int = 1,
    applied_join_in: models.CutMode = "hard",
) -> models.CutSegment:
    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, fps_num, fps_den)

    src_in = _f(source_in_frame) if audio_source_in_sample is None else audio_source_in_sample
    src_out = (
        _f(source_out_frame) if audio_source_out_sample is None else audio_source_out_sample
    )
    tl_in = _f(timeline_in_frame) if audio_timeline_in_sample is None else audio_timeline_in_sample
    tl_out = (
        _f(timeline_out_frame) if audio_timeline_out_sample is None else audio_timeline_out_sample
    )
    return models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=src_in,
        audio_source_out_sample=src_out,
        audio_timeline_in_sample=tl_in,
        audio_timeline_out_sample=tl_out,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=src_in,
        last_word_end_sample=src_out,
        applied_join_in=applied_join_in,
    )


def _plan(
    segments: list[models.CutSegment],
    *,
    media: models.MediaInfo | None = None,
    total_timeline_samples: int = 0,
    edited_duration_sec: float | None = None,
    spacing: models.SpacingConfig | None = None,
    cut_mode: models.CutMode = "hard",
    version: str = models.PLAN_VERSION,
) -> models.CutPlan:
    active_media = media if media is not None else _media()
    duration = (
        total_timeline_samples / models.SAMPLE_RATE
        if edited_duration_sec is None
        else edited_duration_sec
    )
    return models.CutPlan(
        version=version,
        source_path=active_media.path,
        media=active_media,
        aggressiveness="tight",
        spacing=spacing if spacing is not None else models.resolve_spacing("tight"),
        cut_mode=cut_mode,
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_timeline_samples,
        edited_duration_sec=duration,
    )


def _two_segment_plan() -> models.CutPlan:
    first = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=150,
        timeline_in_frame=0,
        timeline_out_frame=150,
    )
    second = _segment(
        "s2",
        source_in_frame=200,
        source_out_frame=300,
        timeline_in_frame=150,
        timeline_out_frame=300,
    )
    return _plan([first, second], total_timeline_samples=480_000)


def test_constants_match_v6_contract() -> None:
    assert models.SAMPLE_RATE == 48000
    assert models.ANALYSIS_SAMPLE_RATE == 16000
    assert models.MIN_SEGMENT_MS == 120
    assert models.PLAN_VERSION == "0.5"
    assert models.SUPPORTED_PLAN_VERSIONS == frozenset({"0.5", "6.0"})


@pytest.mark.parametrize(
    ("fps_num", "fps_den", "frame", "expected_sample", "rounded_frame"),
    [
        (30000, 1001, 1, 1602, 1),
        (30000, 1001, 2, 3203, 2),
        (30000, 1001, 30000, 48_048_000, 30000),
        (30, 1, 1, 1600, 1),
        (30, 1, 30, 48_000, 30),
        (60, 1, 1, 800, 1),
        (60, 1, 60, 48_000, 60),
    ],
)
def test_frame_sample_rounding_for_2997_30_and_60_fps(
    fps_num: int,
    fps_den: int,
    frame: int,
    expected_sample: int,
    rounded_frame: int,
) -> None:
    sample = models.frame_to_sample(frame, fps_num, fps_den)
    assert sample == expected_sample
    assert models.sample_to_frame(sample, fps_num, fps_den) == rounded_frame


def test_half_up_rounding_exact_ties() -> None:
    assert models.frame_to_sample(1, 32000, 1) == 2
    assert models.sample_to_frame(1, 1, 1, sample_rate=2) == 1
    assert models.seconds_to_samples(0.5, sample_rate=1) == 1
    assert models.seconds_to_samples(0.0005, sample_rate=1000) == 1


def test_seconds_and_samples_conversions() -> None:
    assert models.seconds_to_samples(1.5) == 72_000
    assert models.samples_to_seconds(24_000) == 0.5
    assert models.frame_to_sample(0, 30, 1) == 0
    assert models.sample_to_frame(0, 30, 1) == 0
    assert models.seconds_to_samples(0.0) == 0
    assert models.samples_to_seconds(0) == 0.0


@pytest.mark.parametrize(
    "call",
    [
        lambda: models.frame_to_sample(-1, 30, 1),
        lambda: models.frame_to_sample(1, 0, 1),
        lambda: models.frame_to_sample(1, 30, 0),
        lambda: models.frame_to_sample(1, 30, 1, sample_rate=0),
        lambda: models.sample_to_frame(-1, 30, 1),
        lambda: models.sample_to_frame(1, 0, 1),
        lambda: models.sample_to_frame(1, 30, 0),
        lambda: models.sample_to_frame(1, 30, 1, sample_rate=0),
        lambda: models.seconds_to_samples(-0.1),
        lambda: models.seconds_to_samples(math.nan),
        lambda: models.seconds_to_samples(math.inf),
        lambda: models.seconds_to_samples(1.0, sample_rate=0),
        lambda: models.samples_to_seconds(-1),
        lambda: models.samples_to_seconds(1, sample_rate=0),
    ],
)
def test_conversion_helpers_fail_closed(call: Callable[[], object]) -> None:
    with pytest.raises(ValueError):
        call()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "tight",
            {
                "word_gap_ms": 35,
                "sentence_gap_ms": 95,
                "min_cut_silence_ms": 160,
                "edge_guard_ms": 15,
                "crossfade_ms": 6,
            },
        ),
        (
            "balanced",
            {
                "word_gap_ms": 70,
                "sentence_gap_ms": 170,
                "min_cut_silence_ms": 260,
                "edge_guard_ms": 18,
                "crossfade_ms": 10,
            },
        ),
        (
            "relaxed",
            {
                "word_gap_ms": 130,
                "sentence_gap_ms": 280,
                "min_cut_silence_ms": 400,
                "edge_guard_ms": 20,
                "crossfade_ms": 15,
            },
        ),
    ],
)
def test_spacing_presets_exact(name: models.Aggressiveness, expected: dict[str, int]) -> None:
    preset = models.SPACING_PRESETS[name]
    assert preset.model_dump() == expected
    assert models.resolve_spacing(name) == preset


def test_spacing_config_is_frozen_and_forbids_extra() -> None:
    spacing = models.resolve_spacing("tight")
    with pytest.raises(ValidationError):
        spacing.word_gap_ms = 10  # type: ignore[misc]
    with pytest.raises(ValidationError):
        models.SpacingConfig(
            word_gap_ms=35,
            sentence_gap_ms=95,
            min_cut_silence_ms=160,
            unknown=1,
        )
    with pytest.raises(ValidationError):
        models.SpacingConfig(
            word_gap_ms=35,
            sentence_gap_ms=95,
            min_cut_silence_ms=160,
            edge_guard_ms=61,
        )


def test_resolve_spacing_direct_overrides() -> None:
    resolved = models.resolve_spacing(
        "balanced",
        word_gap_ms=50,
        sentence_gap_ms=150,
        min_cut_silence_ms=220,
        edge_guard_ms=25,
        crossfade_ms=12,
    )
    assert resolved == models.SpacingConfig(
        word_gap_ms=50,
        sentence_gap_ms=150,
        min_cut_silence_ms=220,
        edge_guard_ms=25,
        crossfade_ms=12,
    )


def test_resolve_spacing_direct_overrides_prevail_over_legacy() -> None:
    resolved = models.resolve_spacing(
        "tight",
        word_gap_ms=45,
        min_cut_silence_ms=190,
        edge_guard_ms=22,
        max_pause_ms=500,
        min_silence_ms=999,
        pad_before_ms=60,
        pad_after_ms=60,
    )
    assert resolved.word_gap_ms == 45
    assert resolved.sentence_gap_ms == 95
    assert resolved.min_cut_silence_ms == 190
    assert resolved.edge_guard_ms == 22
    assert resolved.crossfade_ms == 6


def test_resolve_spacing_legacy_mapping() -> None:
    assert models.resolve_spacing("tight", max_pause_ms=60) == models.SpacingConfig(
        word_gap_ms=60,
        sentence_gap_ms=95,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        crossfade_ms=6,
    )
    assert models.resolve_spacing("tight", max_pause_ms=150) == models.SpacingConfig(
        word_gap_ms=150,
        sentence_gap_ms=150,
        min_cut_silence_ms=160,
        edge_guard_ms=15,
        crossfade_ms=6,
    )
    assert models.resolve_spacing("balanced", max_pause_ms=120).sentence_gap_ms == 170
    assert models.resolve_spacing("tight", min_silence_ms=300).min_cut_silence_ms == 300
    assert models.resolve_spacing(
        "tight", pad_before_ms=40, pad_after_ms=25
    ).edge_guard_ms == 25
    assert models.resolve_spacing(
        "tight", pad_before_ms=100, pad_after_ms=100
    ).edge_guard_ms == 60
    assert models.resolve_spacing("tight", pad_before_ms=2).edge_guard_ms == 5
    assert models.resolve_spacing("tight", pad_after_ms=0).edge_guard_ms == 15


def test_resolve_spacing_explicit_conflict_raises_and_missing_sentence_clamps() -> None:
    with pytest.raises(ValueError, match="sentence_gap_ms"):
        models.resolve_spacing("tight", word_gap_ms=120, sentence_gap_ms=100)
    with pytest.raises(ValueError, match="sentence_gap_ms"):
        models.resolve_spacing("tight", sentence_gap_ms=20)
    assert models.resolve_spacing("tight", word_gap_ms=200).sentence_gap_ms == 200
    assert models.resolve_spacing("tight", max_pause_ms=150).sentence_gap_ms == 150
    with pytest.raises(ValueError, match="unknown aggressiveness"):
        models.resolve_spacing("bogus")  # type: ignore[arg-type]


def test_word_graph_contract(make_word_graph: Callable[..., models.WordGraph]) -> None:
    node = models.WordNode(
        word_id=0,
        clip_id=1,
        index_in_clip=0,
        text="teste",
        norm_text="teste",
        phonetic_start_sample=0,
        phonetic_end_sample=1600,
        acoustic_start_sample=0,
        acoustic_end_sample=1600,
    )
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=1600,
        text="teste",
    )
    graph = make_word_graph(
        [node],
        clips=[clip],
        duration_samples=4800,
        noise_floor_db=-55.0,
        hf_noise_floor_db=-65.0,
    )
    assert graph.version == "0.5"
    assert graph.sample_rate == models.SAMPLE_RATE
    assert graph.words[0].norm_text == "teste"
    assert graph.clips[0].clip_id == 1
    with pytest.raises(ValidationError):
        models.WordGraph.model_validate(graph.model_dump() | {"extra": True})
    with pytest.raises(ValidationError):
        models.WordGraph.model_validate(graph.model_dump() | {"duration_samples": -1})


def test_word_node_validators_and_bounds() -> None:
    valid = models.WordNode(
        word_id=0,
        clip_id=1,
        index_in_clip=0,
        text="Olá,",
        norm_text="ola",
        phonetic_start_sample=100,
        phonetic_end_sample=200,
        acoustic_start_sample=80,
        acoustic_end_sample=240,
        asr_prob=0.9,
        align_score=0.8,
        flags=["FILLER"],
    )
    assert valid.align_source == "mms"
    assert valid.dropped is False

    with pytest.raises(ValidationError):
        models.WordNode.model_validate(
            valid.model_dump() | {"phonetic_end_sample": 100}
        )
    with pytest.raises(ValidationError):
        models.WordNode.model_validate(
            valid.model_dump() | {"acoustic_end_sample": 80}
        )
    with pytest.raises(ValidationError):
        models.WordNode.model_validate(valid.model_dump() | {"align_score": 1.1})
    with pytest.raises(ValidationError):
        models.WordNode.model_validate(valid.model_dump() | {"extra_field": 1})


def test_clip_trim_excision_and_discard_range_validators() -> None:
    with pytest.raises(ValidationError):
        models.ClipTrim(clip_id=1)
    with pytest.raises(ValidationError):
        models.ClipTrim(
            clip_id=1,
            trim_start_at_word_index=4,
            trim_end_before_word_index=4,
        )
    trim = models.ClipTrim(
        clip_id=1,
        excise_ranges=[models.ClipExcision(start_word_index=1, end_before_word_index=3)],
    )
    assert trim.excise_ranges[0].force is True
    with pytest.raises(ValidationError):
        models.ClipExcision(start_word_index=2, end_before_word_index=2)

    with pytest.raises(ValidationError):
        models.DiscardRange()
    with pytest.raises(ValidationError):
        models.DiscardRange(start_sec=2.0, end_sec=2.0)
    with pytest.raises(ValidationError):
        models.DiscardRange(start_sample=200, end_sample=100)
    by_samples = models.DiscardRange(start_sample=100, end_sample=200)
    assert by_samples.to_samples() == (100, 200)
    by_seconds = models.DiscardRange(start_sec=0.5, end_sec=1.0)
    assert by_seconds.to_samples() == (24_000, 48_000)


def test_cut_plan_valid_chain_and_empty_plan() -> None:
    plan = _two_segment_plan()
    assert plan.version == "0.5"
    assert plan.spacing == models.resolve_spacing("tight")
    assert len(plan.segments) == 2

    empty = _plan([], total_timeline_samples=0)
    assert empty.segments == []
    with pytest.raises(ValidationError, match="empty plan"):
        _plan([], total_timeline_samples=100)
    legacy = _plan([], version="6.0")
    assert legacy.version == "6.0"
    with pytest.raises(ValidationError, match="unsupported cut plan version"):
        _plan([], version="5.5")


def test_cut_plan_micro_slip_subframe_preserves_lipsync_and_continuity() -> None:
    media = _media(fps_num=30000, fps_den=1001, total_frames=300)
    slip = 12

    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, 30000, 1001)

    assert _f(200) - _f(150) != 0
    first = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=150,
        timeline_in_frame=0,
        timeline_out_frame=150,
        audio_source_in_sample=0,
        audio_source_out_sample=_f(150) + slip,
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=_f(150) + slip,
        fps_num=30000,
        fps_den=1001,
    )
    second = _segment(
        "s2",
        source_in_frame=200,
        source_out_frame=250,
        timeline_in_frame=150,
        timeline_out_frame=200,
        audio_source_in_sample=_f(200) + slip,
        audio_source_out_sample=_f(250),
        audio_timeline_in_sample=_f(150) + slip,
        audio_timeline_out_sample=_f(200),
        fps_num=30000,
        fps_den=1001,
    )
    assert second.audio_source_in_sample != models.frame_to_sample(200, 30000, 1001)
    plan = _plan(
        [first, second],
        media=media,
        total_timeline_samples=_f(200),
    )
    assert plan.segments[1].audio_source_in_sample == _f(200) + slip


def test_cut_plan_rejects_lipsync_drift_and_timeline_discontinuity() -> None:
    plan = _two_segment_plan()
    first, second = plan.segments

    drifted_second = second.model_copy(update={"audio_timeline_in_sample": 240_001})
    drifted_first = first.model_copy(update={"audio_timeline_out_sample": 240_001})
    with pytest.raises(ValidationError, match="lip-sync drift"):
        _plan([drifted_first, drifted_second], total_timeline_samples=480_000)

    video_gap_first = first.model_copy(update={"timeline_out_frame": 151})
    with pytest.raises(ValidationError, match="video timeline gap/overlap"):
        _plan([video_gap_first, second], total_timeline_samples=480_000)

    audio_gap_first = first.model_copy(update={"audio_timeline_out_sample": 240_012})
    with pytest.raises(ValidationError, match="audio timeline gap/overlap"):
        _plan([audio_gap_first, second], total_timeline_samples=480_000)

    with pytest.raises(ValidationError, match="total_timeline_samples"):
        _plan([first, second], total_timeline_samples=479_999)


def test_cut_plan_rejects_mismatched_edited_duration_and_join_rules() -> None:
    plan = _two_segment_plan()
    with pytest.raises(ValidationError, match="edited_duration_sec"):
        _plan(
            plan.segments,
            total_timeline_samples=480_000,
            edited_duration_sec=10.5,
        )
    joined = plan.segments[1].model_copy(update={"applied_join_in": "j_cut"})
    with pytest.raises(ValidationError, match="hard cut plan"):
        _plan([plan.segments[0], joined], total_timeline_samples=480_000)
    with pytest.raises(ValidationError, match="first segment"):
        _plan(
            [plan.segments[0].model_copy(update={"applied_join_in": "l_cut"}), plan.segments[1]],
            total_timeline_samples=480_000,
            cut_mode="l_cut",
        )


def test_media_info_vfr_fields_default_and_explicit() -> None:
    media = _media()
    assert media.is_vfr is False
    assert media.r_frame_rate == ""
    assert media.avg_frame_rate == ""

    vfr = models.MediaInfo.model_validate(
        media.model_dump()
        | {
            "is_vfr": True,
            "r_frame_rate": "30000/1001",
            "avg_frame_rate": "2997/100",
        }
    )
    assert vfr.is_vfr is True
    assert vfr.r_frame_rate == "30000/1001"
    assert vfr.avg_frame_rate == "2997/100"
    with pytest.raises(ValidationError):
        models.MediaInfo.model_validate(media.model_dump() | {"extra_vfr": True})


def test_cut_segment_audio_trim_fields_default_and_negative_rejected() -> None:
    segment = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=30,
    )
    assert segment.audio_trim_in_ms == 0.0
    assert segment.audio_trim_out_ms == 0.0

    trimmed = models.CutSegment.model_validate(
        segment.model_dump() | {"audio_trim_in_ms": 4.25, "audio_trim_out_ms": 6.5}
    )
    assert trimmed.audio_trim_in_ms == 4.25
    assert trimmed.audio_trim_out_ms == 6.5
    with pytest.raises(ValidationError):
        models.CutSegment.model_validate(
            segment.model_dump() | {"audio_trim_in_ms": -0.1}
        )
    with pytest.raises(ValidationError):
        models.CutSegment.model_validate(
            segment.model_dump() | {"audio_trim_out_ms": -0.1}
        )


@pytest.mark.parametrize("name", ["tight", "balanced", "relaxed"])
def test_cut_plan_profile_alias_matches_spacing(name: models.Aggressiveness) -> None:
    spacing = models.resolve_spacing(name)
    plan = _plan([], total_timeline_samples=0, spacing=spacing)
    profile = plan.profile
    assert profile.min_silence_ms == spacing.min_cut_silence_ms
    assert profile.max_pause_ms == spacing.word_gap_ms
    assert profile.pad_before_ms >= 30
    assert profile.pad_after_ms >= 50
    assert profile.crossfade_ms == spacing.crossfade_ms
    assert "profile" not in plan.model_dump()


def test_shared_fixtures_build_valid_objects(
    synthetic_media: models.MediaInfo,
    make_word_graph: Callable[..., models.WordGraph],
    make_wav_16k: Callable[..., Path],
) -> None:
    assert synthetic_media.has_audio is True
    graph = make_word_graph()
    assert graph.version == "0.5"
    assert graph.duration_samples == models.SAMPLE_RATE
    wav_path = make_wav_16k(seconds=0.1)
    assert wav_path.is_file()

def test_cut_segment_force_fade_fields_default_and_explicit() -> None:
    segment = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=30,
    )
    assert segment.force_fade_in is False
    assert segment.force_fade_out is False

    flagged = models.CutSegment.model_validate(
        segment.model_dump()
        | {"force_fade_in": True, "force_fade_out": True}
    )
    assert flagged.force_fade_in is True
    assert flagged.force_fade_out is True
    assert flagged.model_dump()["force_fade_in"] is True
    assert flagged.model_dump()["force_fade_out"] is True


def test_cut_plan_dropped_word_ids_default_and_explicit() -> None:
    plan = _two_segment_plan()
    assert plan.dropped_word_ids == []
    explicit = models.CutPlan.model_validate(
        plan.model_dump() | {"dropped_word_ids": [2, 5, 9]}
    )
    assert explicit.dropped_word_ids == [2, 5, 9]
    assert explicit.segments == plan.segments
    with pytest.raises(ValidationError):
        models.CutPlan.model_validate(
            plan.model_dump() | {"dropped_word_ids": [1], "unknown": True}
        )

