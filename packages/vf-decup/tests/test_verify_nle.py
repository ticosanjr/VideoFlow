from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from vf_core.envelope import BaseTimeline

from vf_decup import acoustic, mcp_server, models, nle, planner, verify


def _media(
    tmp_path: Path,
    *,
    total_frames: int = 1800,
    fps_num: int = 30,
    fps_den: int = 1,
) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"vf_decup verify/nle fixture")
    duration_sec = total_frames * fps_den / fps_num
    return models.MediaInfo(
        path=str(source),
        duration_sec=duration_sec,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=fps_den,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=total_frames,
        has_audio=True,
        audio_duration_samples=models.seconds_to_samples(duration_sec),
    )


def _segment(
    clip_id: str,
    *,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
    fps_num: int,
    fps_den: int,
    audio_offset_in: int = 0,
    audio_offset_out: int = 0,
    fade_in_samples: int = 0,
    fade_out_samples: int = 0,
    applied_join_in: str = "hard",
    force_fade_in: bool = False,
    force_fade_out: bool = False,
) -> models.CutSegment:
    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, fps_num, fps_den)

    source_in = _f(source_in_frame)
    source_out = _f(source_out_frame)
    timeline_in = _f(timeline_in_frame)
    timeline_out = _f(timeline_out_frame)
    return models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=max(0, source_in + audio_offset_in),
        audio_source_out_sample=max(1, source_out + audio_offset_out),
        audio_timeline_in_sample=max(0, timeline_in + audio_offset_in),
        audio_timeline_out_sample=max(1, timeline_out + audio_offset_out),
        fade_in_samples=fade_in_samples,
        fade_out_samples=fade_out_samples,
        first_word_start_sample=source_in,
        last_word_end_sample=source_out,
        applied_join_in=applied_join_in,  # type: ignore[arg-type]
        force_fade_in=force_fade_in,
        force_fade_out=force_fade_out,
    )


def _make_plan(
    tmp_path: Path,
    ranges: list[tuple[int, int]],
    *,
    cut_mode: str = "hard",
    total_frames: int = 1800,
    risky_cuts: list[models.RiskyCut] | None = None,
    applied_trims: list[models.ClipTrim] | None = None,
    dropped_clip_ids: list[int] | None = None,
    spacing: models.SpacingConfig | None = None,
    join_offset_samples: int = 0,
    fades: tuple[int, int] = (0, 0),
    force_fades: dict[int, tuple[bool, bool]] | None = None,
) -> models.CutPlan:
    media = _media(tmp_path, total_frames=total_frames)
    fps_num = media.fps_num
    fps_den = media.fps_den
    segments: list[models.CutSegment] = []
    cursor = 0
    for index, (source_in, source_out) in enumerate(ranges):
        duration = source_out - source_in
        timeline_in = cursor
        timeline_out = timeline_in + duration
        cursor = timeline_out
        join = "hard"
        offset_in = 0
        offset_out = 0
        if index == 1 and join_offset_samples and cut_mode in {"j_cut", "l_cut"}:
            join = cut_mode
            offset_in = join_offset_samples
            segments_prev = segments[-1]
            segments_prev.audio_source_out_sample += join_offset_samples
            segments_prev.audio_timeline_out_sample += join_offset_samples
        elif index == 1 and join_offset_samples and cut_mode == "micro_slip":
            offset_in = join_offset_samples
            segments_prev = segments[-1]
            segments_prev.audio_source_out_sample += join_offset_samples
            segments_prev.audio_timeline_out_sample += join_offset_samples
        fade_in, fade_out = fades if index == 0 else (0, fades[1])
        force_in, force_out = (force_fades or {}).get(index, (False, False))
        segments.append(
            _segment(
                f"s{index + 1}",
                source_in_frame=source_in,
                source_out_frame=source_out,
                timeline_in_frame=timeline_in,
                timeline_out_frame=timeline_out,
                fps_num=fps_num,
                fps_den=fps_den,
                audio_offset_in=offset_in,
                audio_offset_out=offset_out,
                fade_in_samples=fade_in,
                fade_out_samples=fade_out,
                applied_join_in=join,
                force_fade_in=force_in,
                force_fade_out=force_out,
            )
        )
    total_samples = models.frame_to_sample(
        segments[-1].timeline_out_frame,
        fps_num,
        fps_den,
    )
    mode: models.CutMode = (
        cut_mode if cut_mode in {"hard", "j_cut", "l_cut"} else "hard"
    )
    return models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=spacing or models.resolve_spacing("tight"),
        cut_mode=mode,
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_samples,
        edited_duration_sec=total_samples / models.SAMPLE_RATE,
        risky_cuts=risky_cuts or [],
        applied_trims=applied_trims or [],
        dropped_clip_ids=dropped_clip_ids or [],
    )


def _empty_graph(plan: models.CutPlan) -> models.WordGraph:
    return models.WordGraph(
        duration_samples=plan.media.duration_samples,
        words=[],
        clips=[],
    )


def _risky_cut(edit_sec: float, *, clip_id: str = "s2") -> models.RiskyCut:
    return models.RiskyCut(
        clip_id=clip_id,
        edge="start",
        edit_sec=edit_sec,
        source_sec=edit_sec + 10.0,
        edge_db=-10.0,
        margin_above_floor_db=25.0,
        nearby_word="teste",
    )


class _FakeVerifyModel:
    def __init__(self) -> None:
        self.calls: list[np.ndarray] = []

    def transcribe(
        self,
        audio: np.ndarray,
        **_kwargs: object,
    ) -> tuple[list[SimpleNamespace], SimpleNamespace]:
        self.calls.append(np.asarray(audio))
        words = [
            SimpleNamespace(word="casa", start=0.05, end=0.15, probability=0.9),
            SimpleNamespace(word="casa", start=0.20, end=0.30, probability=0.9),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=0.4,
            text="casa casa",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(language="pt", language_probability=0.9)
        return [segment], info


def test_compute_plan_signature_depends_on_version_and_segment_fields(
    tmp_path: Path,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300), (600, 900)])
    signature = verify.compute_plan_signature(plan)
    assert signature == verify.compute_plan_signature(plan)
    changed_segment = plan.segments[0].model_copy(update={"fade_in_samples": 12})
    changed = plan.model_copy(update={"segments": [changed_segment, plan.segments[1]]})
    assert verify.compute_plan_signature(changed) != signature
    forced_segment = plan.segments[0].model_copy(
        update={"force_fade_out": True}
    )
    forced = plan.model_copy(
        update={"segments": [forced_segment, plan.segments[1]]}
    )
    assert verify.compute_plan_signature(forced) != signature
    faded_segment = plan.segments[0].model_copy(
        update={"fade_out_samples": 960}
    )
    faded = plan.model_copy(
        update={"segments": [faded_segment, plan.segments[1]]}
    )
    assert verify.compute_plan_signature(faded) != signature
    assert plan.version == "0.5"
    versioned = plan.model_copy(update={"version": "6.0"})
    assert verify.compute_plan_signature(versioned) != signature
    other_version = plan.model_copy(update={"version": "7.0"})
    assert verify.compute_plan_signature(other_version) != signature


def test_detect_dead_silences_finds_continuous_silence() -> None:
    sample_rate = verify.VERIFY_SAMPLE_RATE
    times = np.arange(int(0.5 * sample_rate), dtype=np.float64) / sample_rate
    tone = (0.2 * np.sin(2.0 * np.pi * 1000.0 * times)).astype(np.float32)
    silence = np.zeros(int(0.8 * sample_rate), dtype=np.float32)
    audio = np.concatenate([tone, silence, tone])
    dead = verify.detect_dead_silences(
        audio,
        noise_floor_db=-60.0,
        hf_floor_db=-70.0,
        max_allowed_silence_ms=750,
    )
    assert len(dead) == 1
    assert dead[0]["duration_sec"] == pytest.approx(0.8, abs=0.02)
    assert dead[0]["edit_sec"] == pytest.approx(0.5, abs=0.02)
    assert (
        verify.detect_dead_silences(
            audio,
            noise_floor_db=-60.0,
            hf_floor_db=-70.0,
            max_allowed_silence_ms=1000,
        )
        == []
    )
    assert (
        verify.detect_dead_silences(
            np.zeros(100, dtype=np.float32),
            noise_floor_db=-60.0,
            hf_floor_db=-70.0,
            max_allowed_silence_ms=100,
        )
        == []
    )


def test_render_edited_audio_16k_returns_seam_map_and_linear_fades(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        fades=(0, 480),
        risky_cuts=[_risky_cut(10.0)],
    )
    audio = np.ones(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    rendered, seams = verify.render_edited_audio_16k(plan, audio)
    assert rendered.dtype == np.float32
    assert rendered.size == verify.VERIFY_SAMPLE_RATE * 20
    assert len(seams) == 1
    seam = seams[0]
    assert set(seam) == {
        "seam_edit_sec",
        "left_clip_id",
        "right_clip_id",
        "risky",
    }
    assert seam["seam_edit_sec"] == pytest.approx(10.0, abs=0.01)
    assert seam["left_clip_id"] == "s1"
    assert seam["right_clip_id"] == "s2"
    assert seam["risky"] is True
    assert rendered[verify.VERIFY_SAMPLE_RATE * 10 - 1] == pytest.approx(0.0, abs=0.02)


def test_render_edited_audio_16k_marks_forced_edge_seam_risky(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        force_fades={0: (False, True)},
    )
    sample_rate = verify.VERIFY_SAMPLE_RATE
    audio = np.ones(sample_rate * 30, dtype=np.float32)
    rendered, seams = verify.render_edited_audio_16k(plan, audio)
    assert rendered.size == sample_rate * 20
    assert len(seams) == 1
    assert seams[0]["seam_edit_sec"] == pytest.approx(10.0, abs=0.001)
    assert seams[0]["risky"] is True


def test_run_read_only_verify_surgical_windows_cache_and_force(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        risky_cuts=[_risky_cut(10.0)],
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    fake_model = _FakeVerifyModel()
    factory_calls: list[tuple[str, str]] = []

    def factory(
        _model_size: str,
        *,
        device: str,
        compute_type: str,
    ) -> _FakeVerifyModel:
        factory_calls.append((device, compute_type))
        return fake_model

    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=factory,
    )
    assert len(factory_calls) == 1
    assert len(fake_model.calls) == 1
    assert fake_model.calls[0].size <= int(3.0 * verify.VERIFY_SAMPLE_RATE)
    assert summary.heard_repetitions_count >= 1
    assert summary.plan_signature == verify.compute_plan_signature(plan)
    assert summary.incremental_chunks_transcribed == 1
    report_path = tmp_path / "verify_report.json"
    script_path = tmp_path / "verify_script.md"
    assert report_path.is_file()
    assert script_path.is_file()
    assert "## Emendas para Conferência" in script_path.read_text(encoding="utf-8")
    assert report_path.read_text(encoding="utf-8").strip().startswith("{")

    cached = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("cache hit must not build the model")
        ),
    )
    assert cached.plan_signature == summary.plan_signature
    assert cached.heard_repetitions_count == summary.heard_repetitions_count

    forced_model = _FakeVerifyModel()
    forced_calls: list[str] = []

    def forced_factory(
        _model_size: str,
        *,
        device: str,
        compute_type: str,
    ) -> _FakeVerifyModel:
        del device, compute_type
        forced_calls.append("called")
        return forced_model

    forced = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        force_verify=True,
        model_factory=forced_factory,
    )
    assert forced_calls == ["called"]
    assert len(forced_model.calls) == 1
    assert forced.plan_signature == summary.plan_signature


def test_run_read_only_verify_no_risky_seams_skips_asr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300), (600, 900)])
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    unloaded: list[str] = []
    monkeypatch.setattr(
        verify.asr,
        "unload_asr_models",
        lambda: unloaded.append("unloaded"),
    )

    def factory(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("ASR must not run when no seam is risky")

    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=factory,
    )
    assert summary.heard_repetitions_count == 0
    assert summary.incremental_chunks_transcribed == 0
    assert unloaded == ["unloaded"]
    assert (tmp_path / "verify_report.json").is_file()
    assert (tmp_path / "verify_script.md").is_file()


def test_run_read_only_verify_selects_forced_fade_seam_window(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        force_fades={0: (False, True)},
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    model = _FakeVerifyModel()
    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=lambda _size, *, device, compute_type: model,
    )
    assert summary.incremental_chunks_transcribed == 1
    assert len(model.calls) == 1
    assert model.calls[0].size == pytest.approx(
        3.0 * verify.VERIFY_SAMPLE_RATE,
        abs=1,
    )


def test_run_read_only_verify_merges_nearby_windows_and_full_verify(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 60), (120, 180), (240, 300)],
        total_frames=900,
        risky_cuts=[_risky_cut(2.0, clip_id="s2"), _risky_cut(4.0, clip_id="s3")],
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 20, dtype=np.float32)
    merged_model = _FakeVerifyModel()

    verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path / "merged",
        model_factory=lambda _size, *, device, compute_type: merged_model,
    )
    assert len(merged_model.calls) == 1
    assert merged_model.calls[0].size == int(5.0 * verify.VERIFY_SAMPLE_RATE)

    full_model = _FakeVerifyModel()
    verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path / "full",
        full_verify=True,
        model_factory=lambda _size, *, device, compute_type: full_model,
    )
    assert len(full_model.calls) == 1
    assert full_model.calls[0].size == int(6.0 * verify.VERIFY_SAMPLE_RATE)


def test_run_read_only_verify_marks_only_trimmed_seam_window(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 60), (120, 180), (240, 300)],
        total_frames=900,
        applied_trims=[
            models.ClipTrim(clip_id=0, trim_start_at_word_index=1)
        ],
    )
    dropped = models.WordNode(
        word_id=1,
        clip_id=1,
        index_in_clip=1,
        text="excised",
        norm_text="excised",
        phonetic_start_sample=336000,
        phonetic_end_sample=345600,
        acoustic_start_sample=336000,
        acoustic_end_sample=345600,
        dropped=True,
        drop_reason="trim",
    )
    graph = models.WordGraph(
        duration_samples=plan.media.duration_samples,
        words=[dropped],
        clips=[],
    )
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 20, dtype=np.float32)
    model = _FakeVerifyModel()
    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        model_factory=lambda _size, *, device, compute_type: model,
    )
    assert summary.incremental_chunks_transcribed == 1
    assert len(model.calls) == 1
    assert model.calls[0].size == pytest.approx(3.0 * verify.VERIFY_SAMPLE_RATE, abs=1)


def test_run_read_only_verify_full_verify_splits_25s_chunks(
    tmp_path: Path,
) -> None:
    plan = _make_plan(tmp_path, [(0, 1800)], total_frames=1800)
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 60, dtype=np.float32)
    model = _FakeVerifyModel()
    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path,
        full_verify=True,
        model_factory=lambda _size, *, device, compute_type: model,
    )
    sample_rate = verify.VERIFY_SAMPLE_RATE
    assert [call.size for call in model.calls] == [
        25 * sample_rate,
        25 * sample_rate,
        10 * sample_rate,
    ]
    assert summary.incremental_chunks_transcribed == 3


def test_nle_selective_fades_apply_only_force_flags_and_xml_is_clean(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        fades=(480, 480),
        force_fades={0: (True, True)},
    )
    spec = nle.build_kdenlive_spec(plan)
    audio_track = next(track for track in spec.tracks if track.kind == "audio")
    assert [clip.fade_in_frames for clip in audio_track.clips] == [1, 0]
    assert [clip.fade_out_frames for clip in audio_track.clips] == [1, 0]
    output = tmp_path / "selective.kdenlive"
    nle.write_kdenlive(plan, output)
    validation = nle.validate_nle_file(output, expected_clips=2)
    assert validation.ok is True
    root = ET.parse(output).getroot()
    entries = nle._kdenlive_track_entries(root, audio=True)
    assert len(entries) == 2
    for entry in entries:
        for filter_element in entry.findall("filter"):
            kdenlive_id = filter_element.find("property[@name='kdenlive_id']")
            assert kdenlive_id is None or kdenlive_id.text != "volume"
    timeline = nle.build_base_timeline(plan)
    BaseTimeline.model_validate(timeline.model_dump())


def test_nle_selective_fades_clamp_short_clips(tmp_path: Path) -> None:
    one_frame_dir = tmp_path / "one_frame"
    one_frame_dir.mkdir()
    one_frame = _make_plan(
        one_frame_dir,
        [(0, 1)],
        total_frames=30,
        fades=(48000, 48000),
        force_fades={0: (True, True)},
    )
    one_spec = nle.build_kdenlive_spec(one_frame)
    one_audio = next(track for track in one_spec.tracks if track.kind == "audio")
    assert one_audio.clips[0].fade_in_frames == 0
    assert one_audio.clips[0].fade_out_frames == 0
    one_output = one_frame_dir / "one.kdenlive"
    nle.write_kdenlive(one_frame, one_output)
    nle.validate_nle_file(one_output, expected_clips=1)

    two_frames_dir = tmp_path / "two_frames"
    two_frames_dir.mkdir()
    two_frames = _make_plan(
        two_frames_dir,
        [(0, 2)],
        total_frames=30,
        fades=(48000, 48000),
        force_fades={0: (True, True)},
    )
    two_spec = nle.build_kdenlive_spec(two_frames)
    two_audio = next(track for track in two_spec.tracks if track.kind == "audio")
    clip = two_audio.clips[0]
    assert clip.fade_in_frames + clip.fade_out_frames <= max(
        0,
        clip.duration_frames - 1,
    )
    two_output = two_frames_dir / "two.kdenlive"
    nle.write_kdenlive(two_frames, two_output)
    nle.validate_nle_file(two_output, expected_clips=1)


def test_nle_export_validation_hard_j_cut_and_l_cut(tmp_path: Path) -> None:
    for mode in ("hard", "j_cut", "l_cut"):
        mode_dir = tmp_path / mode
        mode_dir.mkdir()
        offset = 0 if mode == "hard" else 14400
        plan = _make_plan(
            mode_dir,
            [(0, 300), (600, 900)],
            cut_mode=mode,
            join_offset_samples=offset,
        )
        spec = nle.build_kdenlive_spec(plan)
        assert len(spec.tracks) == 2
        timeline = nle.build_base_timeline(plan)
        assert isinstance(timeline, BaseTimeline)
        BaseTimeline.model_validate(timeline.model_dump())
        output = mode_dir / f"{mode}.kdenlive"
        written = nle.write_kdenlive(plan, output)
        assert written == output
        assert output.is_file()
        validation = nle.validate_nle_file(
            output,
            expected_clips=len(plan.segments),
            expect_audio_offset=(mode != "hard"),
        )
        assert validation.ok is True
        assert validation.kind == "kdenlive"
        assert validation.video_clips == len(plan.segments)
        assert validation.audio_clips == len(plan.segments)
        assert validation.audio_offset_detected is (mode != "hard")


def test_nle_short_segments_and_subframe_slip_have_no_overlap(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path / "tight",
        [(0, 1), (1, 2)],
        cut_mode="micro_slip",
        join_offset_samples=12,
        fades=(48000, 48000),
    )
    spec = nle.build_kdenlive_spec(plan)
    audio_track = next(track for track in spec.tracks if track.kind == "audio")
    previous_end = -1
    for clip in audio_track.clips:
        assert clip.duration_frames > 0
        if previous_end >= 0:
            assert clip.timeline_in_frame == previous_end
        previous_end = clip.timeline_in_frame + clip.duration_frames
        assert clip.fade_in_frames <= clip.duration_frames
        assert clip.fade_out_frames <= clip.duration_frames
    output = tmp_path / "tight" / "tight.kdenlive"
    nle.write_kdenlive(plan, output)
    validation = nle.validate_nle_file(output, expected_clips=2)
    assert validation.ok is True

    with pytest.raises(nle.NleError):
        nle.validate_nle_file(output, kind="other")  # type: ignore[arg-type]
    corrupt = tmp_path / "corrupt.kdenlive"
    corrupt.write_text("<kdenlive><bad>", encoding="utf-8")
    with pytest.raises(nle.NleError):
        nle.validate_nle_file(corrupt)


def test_nle_audio_timeline_has_zero_cumulative_drift_after_300_plus_cuts(
    tmp_path: Path,
) -> None:
    fps_num, fps_den = 30000, 1001
    media = _media(
        tmp_path,
        total_frames=2000,
        fps_num=fps_num,
        fps_den=fps_den,
    )

    def _f(frame: int) -> int:
        return models.frame_to_sample(frame, fps_num, fps_den)

    segments: list[models.CutSegment] = []
    for index in range(320):
        source_in_frame = index * 5
        source_out_frame = source_in_frame + 2
        timeline_in_frame = index * 2
        timeline_out_frame = timeline_in_frame + 2
        timeline_in_sample = _f(timeline_in_frame)
        timeline_out_sample = _f(timeline_out_frame)
        video_shift = _f(timeline_in_frame) - _f(source_in_frame)
        audio_source_in = timeline_in_sample - video_shift
        audio_source_out = audio_source_in + (
            timeline_out_sample - timeline_in_sample
        )
        segments.append(
            models.CutSegment(
                clip_id=f"s{index + 1}",
                source_in_frame=source_in_frame,
                source_out_frame=source_out_frame,
                timeline_in_frame=timeline_in_frame,
                timeline_out_frame=timeline_out_frame,
                audio_source_in_sample=audio_source_in,
                audio_source_out_sample=audio_source_out,
                audio_timeline_in_sample=timeline_in_sample,
                audio_timeline_out_sample=timeline_out_sample,
                fade_in_samples=0,
                fade_out_samples=0,
                first_word_start_sample=audio_source_in,
                last_word_end_sample=audio_source_out,
            )
        )
    total_samples = models.frame_to_sample(
        segments[-1].timeline_out_frame,
        fps_num,
        fps_den,
    )
    plan = models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=models.resolve_spacing("tight"),
        cut_mode="hard",
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_samples,
        edited_duration_sec=total_samples / models.SAMPLE_RATE,
    )
    spec = nle.build_kdenlive_spec(plan)
    audio_track = next(track for track in spec.tracks if track.kind == "audio")
    video_track = next(track for track in spec.tracks if track.kind == "video")
    total_a1 = sum(clip.duration_frames for clip in audio_track.clips)
    total_v1 = sum(clip.duration_frames for clip in video_track.clips)
    assert abs(total_a1 - total_v1) == 0
    assert total_a1 == nle._samples_to_frames(
        plan.total_timeline_samples,
        plan,
    )
    previous_end = -1
    for clip in audio_track.clips:
        if previous_end >= 0:
            assert clip.timeline_in_frame == previous_end
        previous_end = clip.timeline_in_frame + clip.duration_frames
    assert previous_end == total_v1


def test_run_read_only_verify_unloads_models_when_transcription_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 300), (600, 900)],
        risky_cuts=[_risky_cut(10.0)],
    )
    graph = _empty_graph(plan)
    audio = np.zeros(verify.VERIFY_SAMPLE_RATE * 30, dtype=np.float32)
    unloaded: list[str] = []
    monkeypatch.setattr(
        verify.asr,
        "unload_asr_models",
        lambda: unloaded.append("unloaded"),
    )

    def fail_transcribe(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("verify transcription failed")

    monkeypatch.setattr(verify, "_transcribe_windows", fail_transcribe)
    with pytest.raises(RuntimeError, match="verify transcription failed"):
        verify.run_read_only_verify(
            plan,
            graph,
            audio,
            tmp_path,
            model_factory=lambda *_args, **_kwargs: object(),
        )
    assert unloaded == ["unloaded"]


def test_planner_connects_verify_audio_with_plan_signature_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mode_dir = tmp_path / "planner_verify"
    mode_dir.mkdir()
    _media_info, _graph, work = _verify_planner_work(mode_dir)
    calls: list[object] = []

    def fake_verify(
        plan: models.CutPlan,
        graph: models.WordGraph,
        audio_16k: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        del graph, audio_16k, kwargs
        calls.append((work_dir, verify.compute_plan_signature(plan)))
        return models.VerifySummary(
            dead_silences_count=0,
            dead_silences=[],
            heard_repetitions_count=0,
            heard_repetitions=[],
            elapsed_sec=0.01,
            verify_script_path=str(work_dir / "verify_script.md"),
            verify_report_path=str(work_dir / "verify_report.json"),
            plan_signature=verify.compute_plan_signature(plan),
            incremental_chunks_reused=0,
            incremental_chunks_transcribed=0,
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        inspect_long_gaps=False,
    )
    assert plan.verify_summary is not None
    assert plan.verify_summary.plan_signature == verify.compute_plan_signature(plan)
    assert plan.verify_cached is False
    assert len(calls) == 1


def _verify_planner_work(tmp_path: Path) -> tuple[models.MediaInfo, models.WordGraph, Path]:
    import wave

    media = _media(tmp_path)
    words = [
        models.WordNode(
            word_id=0,
            clip_id=0,
            index_in_clip=0,
            text="alfa",
            norm_text="alfa",
            phonetic_start_sample=0,
            phonetic_end_sample=48000,
            acoustic_start_sample=0,
            acoustic_end_sample=48000,
        ),
        models.WordNode(
            word_id=1,
            clip_id=1,
            index_in_clip=0,
            text="beta",
            norm_text="beta",
            phonetic_start_sample=67200,
            phonetic_end_sample=115200,
            acoustic_start_sample=67200,
            acoustic_end_sample=115200,
        ),
    ]
    clips = [
        models.AtomicClip(
            clip_id=0,
            start_sample=0,
            end_sample=48000,
            text="alfa",
            words=[
                models.Word(
                    index=0,
                    text="alfa",
                    start_sample=0,
                    end_sample=48000,
                )
            ],
        ),
        models.AtomicClip(
            clip_id=1,
            start_sample=67200,
            end_sample=115200,
            text="beta",
            words=[
                models.Word(
                    index=0,
                    text="beta",
                    start_sample=67200,
                    end_sample=115200,
                )
            ],
        ),
    ]
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=words,
        clips=clips,
    )
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", np.full(600, -60.0))
    np.save(work / "hf_rms_10ms.npy", np.full(600, -80.0))
    wav_path = work / "analysis_16k.wav"
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(np.zeros(16000, dtype="<i2").tobytes())
    return media, graph, work


def test_select_windows_merges_62ms_gap_with_quarter_second_tolerance(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 90), (90, 180), (180, 270)],
        total_frames=300,
        risky_cuts=[
            _risky_cut(3.0, clip_id="s1"),
            _risky_cut(6.062, clip_id="s2"),
        ],
    )
    graph = _empty_graph(plan)
    seams = [
        {
            "seam_edit_sec": 3.0,
            "left_clip_id": "s1",
            "right_clip_id": "s2",
            "risky": True,
        },
        {
            "seam_edit_sec": 6.062,
            "left_clip_id": "s2",
            "right_clip_id": "s3",
            "risky": True,
        },
    ]
    rendered = np.zeros(
        10 * verify.VERIFY_SAMPLE_RATE, dtype=np.float32
    )

    windows = verify._select_windows(
        plan,
        graph,
        rendered,
        seams,
        full_verify=False,
    )

    assert len(windows) == 1
    start, end = windows[0]
    assert start == int(1.5 * verify.VERIFY_SAMPLE_RATE)
    assert end == int(7.562 * verify.VERIFY_SAMPLE_RATE)
    assert (end - start) / verify.VERIFY_SAMPLE_RATE == pytest.approx(
        6.062, abs=0.002
    )


def test_heard_repetitions_populates_clip_ids_and_window_confirmation(
    tmp_path: Path,
) -> None:
    plan = _make_plan(
        tmp_path,
        [(0, 90), (120, 210)],
        total_frames=300,
    )
    heard = [
        {"word": "casa", "start_sec": 1.0, "end_sec": 1.1},
        {"word": "casa", "start_sec": 1.2, "end_sec": 1.3},
    ]

    repetitions = verify._heard_repetitions(heard, plan)

    assert repetitions
    item = repetitions[0]
    assert item["clip_ids"]
    assert "s1" in item["clip_ids"]
    assert item["window_key"]
    assert item["start_sec"] == pytest.approx(1.0)
    assert item["end_sec"] == pytest.approx(1.3)
    assert item["status"] == "pending"

    confirmed_plan = plan.model_copy(
        update={
            "confirm_verify_clip_ids": [1],
            "verify_summary": models.VerifySummary(
                heard_repetitions_count=1,
                heard_repetitions=[item],
            ),
        }
    )
    pending, confirmed = mcp_server._split_verify_repetitions(
        confirmed_plan
    )
    assert pending == []
    assert confirmed == [item]

    legacy_item = dict(item)
    legacy_item["clip_ids"] = []
    legacy_plan = plan.model_copy(
        update={
            "confirm_verify_clip_ids": [legacy_item["window_key"]],
            "verify_summary": models.VerifySummary(
                heard_repetitions_count=1,
                heard_repetitions=[legacy_item],
            ),
        }
    )
    pending_legacy, confirmed_legacy = (
        mcp_server._split_verify_repetitions(legacy_plan)
    )
    assert pending_legacy == []
    assert confirmed_legacy == [legacy_item]

    pending_all, confirmed_all = mcp_server._split_verify_repetitions(
        plan.model_copy(
            update={
                "verify_summary": models.VerifySummary(
                    heard_repetitions_count=1,
                    heard_repetitions=[legacy_item],
                )
            }
        ),
        confirm_verify_all=True,
    )
    assert pending_all == []
    assert confirmed_all == [legacy_item]


def test_acoustic_clamp_stretched_word_and_silent_audio(tmp_path: Path) -> None:
    word = models.WordNode(
        word_id=0,
        clip_id=0,
        index_in_clip=0,
        text="palavra",
        norm_text="palavra",
        phonetic_start_sample=0,
        phonetic_end_sample=3 * models.SAMPLE_RATE,
        acoustic_start_sample=0,
        acoustic_end_sample=3 * models.SAMPLE_RATE,
    )
    rms = np.full(300, -80.0, dtype=np.float64)
    rms[:50] = -20.0

    clamped = acoustic.clamp_stretched_word_bounds(
        [word],
        rms,
        media_samples=10 * models.SAMPLE_RATE,
    )
    expected_end = (
        50 * acoustic.BIN_SAMPLES_48K
        + int(round(acoustic.STRETCHED_TAIL_RELEASE_SEC * models.SAMPLE_RATE))
    )
    assert clamped[0].acoustic_end_sample == pytest.approx(
        expected_end, abs=1
    )
    assert clamped[0].acoustic_end_sample < word.acoustic_end_sample
    assert clamped[0].phonetic_end_sample == word.phonetic_end_sample

    silent = np.full(300, -80.0, dtype=np.float64)
    assert acoustic.clamp_stretched_word_bounds(
        [word],
        silent,
        media_samples=10 * models.SAMPLE_RATE,
    )[0].acoustic_end_sample == word.acoustic_end_sample

    short_pause_rms = np.full(60, -80.0, dtype=np.float64)
    short_pause_rms[:10] = -20.0
    short_pause_rms[31:36] = -25.0
    fricative_word = word.model_copy(
        update={
            "text": "dados",
            "norm_text": "dados",
            "phonetic_end_sample": 36 * acoustic.BIN_SAMPLES_48K,
            "acoustic_end_sample": 36 * acoustic.BIN_SAMPLES_48K,
        }
    )
    preserved = acoustic.clamp_stretched_word_bounds(
        [fricative_word],
        short_pause_rms,
        media_samples=models.SAMPLE_RATE,
    )
    assert preserved[0].acoustic_end_sample == fricative_word.acoustic_end_sample


def test_planner_clamps_stretched_word_and_trims_dead_tail_with_fade(
    tmp_path: Path,
) -> None:
    media = _media(tmp_path, total_frames=300)
    graph = models.WordGraph(
        duration_samples=10 * models.SAMPLE_RATE,
        words=[
            models.WordNode(
                word_id=0,
                clip_id=0,
                index_in_clip=0,
                text="palavra",
                norm_text="palavra",
                phonetic_start_sample=0,
                phonetic_end_sample=3 * models.SAMPLE_RATE,
                acoustic_start_sample=0,
                acoustic_end_sample=3 * models.SAMPLE_RATE,
            )
        ],
        clips=[
            models.AtomicClip(
                clip_id=0,
                start_sample=0,
                end_sample=3 * models.SAMPLE_RATE,
                text="palavra",
                words=[
                    models.Word(
                        index=0,
                        text="palavra",
                        start_sample=0,
                        end_sample=3 * models.SAMPLE_RATE,
                    )
                ],
            )
        ],
    )
    work = tmp_path / "work_clamp"
    work.mkdir()
    (work / "media.json").write_text(
        media.model_dump_json(), encoding="utf-8"
    )
    (work / "word_graph.json").write_text(
        graph.model_dump_json(), encoding="utf-8"
    )
    rms = np.full(1000, -80.0, dtype=np.float64)
    rms[:50] = -20.0
    np.save(work / "rms_10ms.npy", rms)
    np.save(work / "hf_rms_10ms.npy", np.full(1000, -80.0))

    plan = planner.build_cut_plan(
        work,
        auto_apply_safe_actions=True,
        inspect_long_gaps=False,
    )

    assert plan.edited_duration_sec < 1.0
    assert plan.segments[0].fade_out_samples >= int(
        0.015 * models.SAMPLE_RATE
    )
