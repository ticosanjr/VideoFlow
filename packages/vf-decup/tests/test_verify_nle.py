from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from vf_core.contracts import JobState
from vf_core.decup_protocol import DecupRequest
from vf_core.envelope import BaseTimeline
from vf_core.video_cache import compute_video_fingerprint

from vf_decup import acoustic, cli, mcp_server, models, nle, planner, reports, verify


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


def test_detect_dead_silences_adaptive_floor_and_2180ms() -> None:
    assert verify.adaptive_dead_silence_threshold_db(-70.0) == -55.0
    assert verify.adaptive_dead_silence_threshold_db(-60.0) == -54.0
    assert verify.adaptive_dead_silence_threshold_db(-30.0) == -35.0
    sample_rate = verify.VERIFY_SAMPLE_RATE
    tone_times = np.arange(int(0.5 * sample_rate), dtype=np.float64) / sample_rate
    tone = (0.2 * np.sin(2.0 * np.pi * 1000.0 * tone_times)).astype(np.float32)
    silence = np.zeros(int(2.18 * sample_rate), dtype=np.float32)
    audio = np.concatenate([tone, silence, tone])
    dead = verify.detect_dead_silences(
        audio,
        noise_floor_db=-70.0,
        hf_floor_db=-70.0,
        max_allowed_silence_ms=700,
    )
    assert len(dead) == 1
    assert dead[0]["duration_sec"] == pytest.approx(2.18, abs=0.03)
    assert dead[0]["edit_sec"] == pytest.approx(0.5, abs=0.03)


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


def _plan_core_payload(work: Path) -> dict[str, object]:
    return mcp_server._plan_impl_core(
        str(work),
        "tight",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        False,
        False,
        False,
        inspect_long_gaps=False,
    )


def test_plan_status_tripartite_ok_advisories_and_needs_review(
    tmp_path: Path,
) -> None:
    _media_clean, _graph_clean, clean_work = _verify_planner_work(tmp_path / "ok")
    clean = _plan_core_payload(clean_work)
    assert clean["status"] == "ok"
    assert clean["export_blocked"] is False
    assert clean["blocking_reasons"] == []

    _media_advisory, _graph_advisory, advisory_work = _verify_planner_work(
        tmp_path / "advisory"
    )
    graph_path = advisory_work / "word_graph.json"
    advisory_graph = json.loads(graph_path.read_text(encoding="utf-8"))
    advisory_graph["clips"][0]["flags"] = ["INTERNAL_STUTTER"]
    graph_path.write_text(
        json.dumps(advisory_graph, ensure_ascii=False),
        encoding="utf-8",
    )
    advisory = _plan_core_payload(advisory_work)
    assert advisory["status"] == "ok_with_advisories"
    assert advisory["export_blocked"] is False
    assert advisory["blocking_reasons"] == []
    assert advisory["review_flags"]

    _media_review, _graph_review, review_work = _verify_planner_work(
        tmp_path / "review"
    )
    review_path = review_work / "word_graph.json"
    review_graph = json.loads(review_path.read_text(encoding="utf-8"))
    for word in review_graph["words"]:
        word["text"] = "casa"
        word["norm_text"] = "casa"
    review_path.write_text(
        json.dumps(review_graph, ensure_ascii=False),
        encoding="utf-8",
    )
    review = _plan_core_payload(review_work)
    assert review["status"] == "needs_review"
    assert review["export_blocked"] is True
    assert "repetition_gate_failed" in review["blocking_reasons"]


def test_export_job_state_persists_vf_decup_decup_engine(
    tmp_path: Path,
) -> None:
    _media_info, _graph, work = _verify_planner_work(tmp_path)
    plan = planner.build_cut_plan(
        work,
        inspect_long_gaps=False,
        auto_drop_hallucinations=False,
    )
    assert plan.segments
    output = tmp_path / "export_out"
    exported = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
        require_verify=False,
    )
    assert exported["ok"] is True
    job_path = Path(str(exported["job_state_path"]))
    assert job_path.is_file()
    job = JobState.model_validate_json(job_path.read_text(encoding="utf-8"))
    assert job.decup_engine == "vf_decup"
    work_job_path = work / "job_state.json"
    assert work_job_path.is_file()
    work_job = JobState.model_validate_json(
        work_job_path.read_text(encoding="utf-8")
    )
    assert work_job.decup_engine == "vf_decup"


def test_dead_silence_maps_to_source_across_two_segments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300), (600, 900)])
    graph = _empty_graph(plan)
    sample_rate = verify.VERIFY_SAMPLE_RATE
    audio = np.zeros(30 * sample_rate, dtype=np.float32)
    rng = np.random.default_rng(7)
    noise = rng.normal(0.0, 0.08, size=audio.size).astype(np.float32)
    active_end = int(9.5 * sample_rate)
    active_resume = int(20.75 * sample_rate)
    audio[:active_end] = noise[:active_end]
    audio[active_resume:] = noise[active_resume:]
    monkeypatch.setattr(verify.asr, "unload_asr_models", lambda: None)
    verify_dir = tmp_path / "verify"
    summary = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        verify_dir,
    )
    assert summary.dead_silences_count == len(summary.dead_silences)
    assert summary.dead_silences
    assert {item["segment_id"] for item in summary.dead_silences} == {
        "s1",
        "s2",
    }
    required_keys = {
        "edited_start_sec",
        "edited_end_sec",
        "duration_sec",
        "segment_id",
        "source_start_sec",
        "source_end_sec",
        "source_start_sample",
        "source_end_sample",
        "discard_range_suggestion",
    }
    for item in summary.dead_silences:
        assert required_keys <= set(item)
        assert item["discard_range_suggestion"] == [
            item["source_start_sec"],
            item["source_end_sec"],
        ]
        assert int(item["source_end_sample"]) > int(item["source_start_sample"])
        assert float(item["duration_sec"]) > 0.0
    first = next(item for item in summary.dead_silences if item["segment_id"] == "s1")
    second = next(item for item in summary.dead_silences if item["segment_id"] == "s2")
    assert int(first["source_start_sample"]) >= 0
    assert int(first["source_end_sample"]) <= 480_000
    assert int(second["source_start_sample"]) >= 960_000
    assert int(second["source_end_sample"]) <= 1_440_000
    report = json.loads(
        (verify_dir / "verify_report.json").read_text(encoding="utf-8")
    )
    assert report["dead_silences"] == summary.dead_silences


def test_safe_dead_silence_ranges_is_fail_closed() -> None:
    sample_rate = models.SAMPLE_RATE
    word = models.WordNode(
        word_id=0,
        clip_id=0,
        index_in_clip=0,
        text="fala",
        norm_text="fala",
        phonetic_start_sample=0,
        phonetic_end_sample=48000,
        acoustic_start_sample=0,
        acoustic_end_sample=48000,
    )
    dead = [
        {
            "source_start_sample": 2 * sample_rate,
            "source_end_sample": 3 * sample_rate,
            "discard_range_suggestion": [2.0, 3.0],
        }
    ]
    silent_rms = np.full(3000, -80.0, dtype=np.float64)
    safe = planner._safe_dead_silence_ranges(
        dead,
        active_words=[word],
        rms=silent_rms,
        noise_floor_db=-60.0,
        media_samples=10 * sample_rate,
    )
    assert safe == [(2 * sample_rate, 3 * sample_rate)]

    loud_rms = silent_rms.copy()
    loud_rms[200:300] = -20.0
    assert (
        planner._safe_dead_silence_ranges(
            dead,
            active_words=[word],
            rms=loud_rms,
            noise_floor_db=-60.0,
            media_samples=10 * sample_rate,
        )
        == []
    )

    nearby_word = word.model_copy(
        update={
            "acoustic_start_sample": int(2.95 * sample_rate),
            "acoustic_end_sample": int(3.05 * sample_rate),
        }
    )
    assert (
        planner._safe_dead_silence_ranges(
            dead,
            active_words=[nearby_word],
            rms=silent_rms,
            noise_floor_db=-60.0,
            media_samples=10 * sample_rate,
        )
        == []
    )


def test_planner_auto_trims_safe_dead_silence_after_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _media_info, _graph, work = _verify_planner_work(tmp_path)
    calls: list[bool] = []
    dead_item = {
        "edited_start_sec": 1.08,
        "edited_end_sec": 1.40,
        "duration_sec": 0.32,
        "segment_id": "s1",
        "source_start_sec": 1.08,
        "source_end_sec": 1.40,
        "source_start_sample": int(1.08 * models.SAMPLE_RATE),
        "source_end_sample": int(1.40 * models.SAMPLE_RATE),
        "discard_range_suggestion": [1.08, 1.40],
    }

    def fake_verify(
        plan: models.CutPlan,
        graph: models.WordGraph,
        audio_16k: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        del graph, audio_16k
        signature = verify.compute_plan_signature(plan)
        calls.append(bool(kwargs.get("force_verify")))
        dead = [dead_item] if len(calls) == 1 else []
        return models.VerifySummary(
            dead_silences_count=len(dead),
            dead_silences=dead,
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        inspect_long_gaps=False,
        auto_drop_hallucinations=False,
    )
    assert len(calls) == 2
    assert calls[1] is True
    assert any(
        action.get("action") == "trim_dead_silence"
        for action in plan.auto_applied_actions
    )
    assert plan.verify_summary is not None
    assert plan.verify_summary.dead_silences_count == 0
    assert plan.verify_passed is True
    assert plan.export_blocked is False
    assert plan.blocking_reasons == []
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert saved["verify_passed"] is True
    assert saved["export_blocked"] is False
    assert saved["blocking_reasons"] == []
    assert any(
        entry.get("reason") == "auto_dead_silence_trim"
        for entry in saved["applied_discard_ranges"]
    )


def test_auto_dead_silence_trims_edges_away_from_active_words(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import wave

    media = _media(tmp_path, total_frames=300)
    word_start = int(1.9 * models.SAMPLE_RATE)
    word_end = int(2.0 * models.SAMPLE_RATE)
    word = models.WordNode(
        word_id=0,
        clip_id=0,
        index_in_clip=0,
        text="fala",
        norm_text="fala",
        phonetic_start_sample=word_start,
        phonetic_end_sample=word_end,
        acoustic_start_sample=word_start,
        acoustic_end_sample=word_end,
    )
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=[word],
        clips=[
            models.AtomicClip(
                clip_id=0,
                kind="speech",
                start_sample=word_start,
                end_sample=word_end,
                text="fala",
                words=[
                    models.Word(
                        index=0,
                        text="fala",
                        start_sample=word_start,
                        end_sample=word_end,
                    )
                ],
            )
        ],
    )
    work = tmp_path / "work_trim_edges"
    work.mkdir()
    (work / "media.json").write_text(media.model_dump_json(), encoding="utf-8")
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    np.save(work / "rms_10ms.npy", np.full(1000, -60.0, dtype=np.float64))
    np.save(work / "hf_rms_10ms.npy", np.full(1000, -80.0, dtype=np.float64))
    wav_path = work / "analysis_16k.wav"
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(np.zeros(16000 * 10, dtype="<i2").tobytes())
    dead_item = {
        "edited_start_sec": 1.7,
        "edited_end_sec": 2.4,
        "duration_sec": 0.7,
        "segment_id": "s1",
        "source_start_sec": 1.7,
        "source_end_sec": 2.4,
        "source_start_sample": int(1.7 * models.SAMPLE_RATE),
        "source_end_sample": int(2.4 * models.SAMPLE_RATE),
        "discard_range_suggestion": [1.7, 2.4],
    }
    calls = 0

    def fake_verify(
        plan: models.CutPlan,
        _graph: models.WordGraph,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        nonlocal calls
        del kwargs
        calls += 1
        signature = verify.compute_plan_signature(plan)
        dead = [dead_item] if calls == 1 else []
        return models.VerifySummary(
            dead_silences_count=len(dead),
            dead_silences=dead,
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        inspect_long_gaps=False,
        auto_drop_hallucinations=False,
    )
    assert calls == 2
    assert plan.dropped_word_ids == []
    assert plan.verify_summary is not None
    assert plan.verify_summary.dead_silences_count == 0
    applied = [
        item
        for item in plan.applied_discard_ranges
        if item.get("reason") == "auto_dead_silence_trim"
    ]
    assert len(applied) == 1
    assert float(applied[0]["start_sec"]) >= 2.06 - 1e-6
    assert float(applied[0]["end_sec"]) == pytest.approx(2.4, abs=1e-3)
    assert (
        int(applied[0]["start_sample"]) > word.acoustic_end_sample
    )


def test_cli_plan_discard_ranges_file_persists_review_patch_path(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _media_info, _graph, work = _verify_planner_work(tmp_path)
    patch_path = tmp_path / "review_discard_template.json"
    patch_path.write_text(
        json.dumps(
            [
                {
                    "start_sec": 1.08,
                    "end_sec": 1.32,
                    "reason": "dead_silence",
                }
            ]
        ),
        encoding="utf-8",
    )
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--discard-ranges",
                f"@{patch_path}",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    expected_path = str(patch_path.resolve())
    assert saved["review_patch_path"] == expected_path
    assert saved["revision_origin"] == "review_patch"
    assert payload["review_patch_path"] == expected_path
    assert any(
        item.get("start_sec") == pytest.approx(1.08, abs=1e-6)
        and item.get("end_sec") == pytest.approx(1.32, abs=1e-6)
        for item in saved["applied_discard_ranges"]
    )


def test_planner_auto_converges_2180ms_dead_silence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _media_info, _graph, work = _verify_planner_work(tmp_path)
    calls = 0
    dead_item = {
        "edited_start_sec": 2.6,
        "edited_end_sec": 4.78,
        "duration_sec": 2.18,
        "segment_id": "s1",
        "source_start_sec": 2.6,
        "source_end_sec": 4.78,
        "source_start_sample": int(2.6 * models.SAMPLE_RATE),
        "source_end_sample": int(4.78 * models.SAMPLE_RATE),
        "discard_range_suggestion": [2.6, 4.78],
    }

    def fake_verify(
        plan: models.CutPlan,
        _graph: models.WordGraph,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        nonlocal calls
        del kwargs
        calls += 1
        dead = [dead_item] if calls == 1 else []
        return models.VerifySummary(
            dead_silences_count=len(dead),
            dead_silences=dead,
            plan_signature=verify.compute_plan_signature(plan),
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        inspect_long_gaps=False,
        auto_drop_hallucinations=False,
    )
    assert calls == 2
    applied = [
        item
        for item in plan.applied_discard_ranges
        if item.get("reason") == "auto_dead_silence_trim"
    ]
    assert len(applied) == 1
    assert float(applied[0]["start_sec"]) >= 2.48
    assert float(applied[0]["end_sec"]) == pytest.approx(4.78, abs=1e-3)
    assert plan.verify_summary is not None
    assert plan.verify_summary.dead_silences_count == 0
    assert plan.verify_summary.dead_silences == []


def test_heard_repetitions_consecutive_word_has_source_suggestion(
    tmp_path: Path,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300), (600, 900)])
    heard = [
        {"word": "no", "start_sec": 1.0, "end_sec": 1.1},
        {"word": "no", "start_sec": 1.4, "end_sec": 1.5},
    ]
    repetitions = verify._heard_repetitions(heard, plan)
    assert len(repetitions) == 1
    item = repetitions[0]
    assert item["kind"] == "consecutive_word"
    assert item["repeated_token"] == "no"
    assert item["gap_sec"] == pytest.approx(0.3, abs=1e-3)
    assert item["discard_range_suggestion"] == pytest.approx(
        [1.0, 1.1], abs=1e-3
    )


def test_planner_auto_converges_consecutive_word(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import wave

    media = _media(tmp_path, total_frames=900)
    words = [
        models.WordNode(
            word_id=0,
            clip_id=0,
            index_in_clip=0,
            text="no",
            norm_text="no",
            phonetic_start_sample=int(1.0 * models.SAMPLE_RATE),
            phonetic_end_sample=int(1.1 * models.SAMPLE_RATE),
            acoustic_start_sample=int(1.0 * models.SAMPLE_RATE),
            acoustic_end_sample=int(1.1 * models.SAMPLE_RATE),
        ),
        models.WordNode(
            word_id=1,
            clip_id=0,
            index_in_clip=1,
            text="pausa",
            norm_text="pausa",
            phonetic_start_sample=int(1.2 * models.SAMPLE_RATE),
            phonetic_end_sample=int(1.3 * models.SAMPLE_RATE),
            acoustic_start_sample=int(1.2 * models.SAMPLE_RATE),
            acoustic_end_sample=int(1.3 * models.SAMPLE_RATE),
        ),
        models.WordNode(
            word_id=2,
            clip_id=0,
            index_in_clip=2,
            text="no",
            norm_text="no",
            phonetic_start_sample=int(1.4 * models.SAMPLE_RATE),
            phonetic_end_sample=int(1.5 * models.SAMPLE_RATE),
            acoustic_start_sample=int(1.4 * models.SAMPLE_RATE),
            acoustic_end_sample=int(1.5 * models.SAMPLE_RATE),
        ),
    ]
    clip = models.AtomicClip(
        clip_id=0,
        start_sample=int(1.0 * models.SAMPLE_RATE),
        end_sample=int(1.5 * models.SAMPLE_RATE),
        text="no pausa no",
        words=[
            models.Word(
                index=index,
                text=word.text,
                start_sample=word.acoustic_start_sample,
                end_sample=word.acoustic_end_sample,
            )
            for index, word in enumerate(words)
        ],
    )
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=words,
        clips=[clip],
    )
    work = tmp_path / "work_consecutive"
    work.mkdir()
    (work / "media.json").write_text(
        media.model_dump_json(),
        encoding="utf-8",
    )
    (work / "word_graph.json").write_text(
        graph.model_dump_json(),
        encoding="utf-8",
    )
    bins = max(1, graph.duration_samples // 480)
    np.save(work / "rms_10ms.npy", np.full(bins, -60.0, dtype=np.float64))
    np.save(work / "hf_rms_10ms.npy", np.full(bins, -80.0, dtype=np.float64))
    wav_path = work / "analysis_16k.wav"
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(np.zeros(16000 * 10, dtype="<i2").tobytes())
    heard_item = {
        "kind": "consecutive_word",
        "words": "no no",
        "snippet": "no no",
        "edit_sec": 1.4,
        "start_sec": 1.0,
        "end_sec": 1.5,
        "clip_ids": [0],
        "discard_range_suggestion": [1.0, 1.1],
        "repeated_token": "no",
        "gap_sec": 0.3,
        "autocorrection": False,
    }
    calls = 0

    def fake_verify(
        plan: models.CutPlan,
        _graph: models.WordGraph,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        nonlocal calls
        del kwargs
        calls += 1
        heard = [heard_item] if calls == 1 else []
        return models.VerifySummary(
            dead_silences_count=0,
            dead_silences=[],
            heard_repetitions_count=len(heard),
            heard_repetitions=heard,
            plan_signature=verify.compute_plan_signature(plan),
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        aggressiveness="balanced",
        verify_audio=True,
        auto_apply_safe_actions=True,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    assert calls == 2
    assert plan.dropped_word_ids == [0]
    assert plan.verify_summary is not None
    assert plan.verify_summary.heard_repetitions_count == 0
    assert plan.verify_passed is True
    assert plan.export_blocked is False
    applied = [
        item
        for item in plan.applied_discard_ranges
        if item.get("reason") == "consecutive_word"
    ]
    assert len(applied) == 1
    assert float(applied[0]["start_sec"]) == pytest.approx(1.0, abs=1e-3)
    assert float(applied[0]["end_sec"]) == pytest.approx(1.1, abs=1e-3)


def test_planner_preserves_unsafe_dead_silence_suggestion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _media_info, _graph, work = _verify_planner_work(tmp_path)
    rms = np.full(600, -60.0, dtype=np.float64)
    rms[300:340] = -20.0
    np.save(work / "rms_10ms.npy", rms)
    dead_item = {
        "edited_start_sec": 3.0,
        "edited_end_sec": 3.4,
        "duration_sec": 0.4,
        "segment_id": "s1",
        "source_start_sec": 3.0,
        "source_end_sec": 3.4,
        "source_start_sample": 3 * models.SAMPLE_RATE,
        "source_end_sample": int(3.4 * models.SAMPLE_RATE),
        "discard_range_suggestion": [3.0, 3.4],
    }
    calls = 0

    def fake_verify(
        plan: models.CutPlan,
        graph: models.WordGraph,
        audio_16k: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        nonlocal calls
        del graph, audio_16k, kwargs
        calls += 1
        signature = verify.compute_plan_signature(plan)
        return models.VerifySummary(
            dead_silences_count=1,
            dead_silences=[dead_item],
            plan_signature=signature,
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        inspect_long_gaps=False,
        auto_drop_hallucinations=False,
    )
    assert calls == 1
    assert not any(
        action.get("action") == "trim_dead_silence"
        for action in plan.auto_applied_actions
    )
    assert plan.verify_summary is not None
    assert plan.verify_summary.dead_silences[0]["discard_range_suggestion"] == [
        3.0,
        3.4,
    ]
    assert plan.verify_passed is False
    assert plan.export_blocked is True
    assert any(
        item == "dead_silences=1" for item in plan.blocking_reasons
    )
    saved = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert saved["export_blocked"] is True
    assert "dead_silences=1" in saved["blocking_reasons"]


def test_protocol_run_reports_review_details_and_uses_auto_merge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake video bytes")
    work = tmp_path / "protocol_work"
    work.mkdir()
    output = tmp_path / "protocol_output"
    plan_path = work / "cut_plan.json"
    verify_report_path = work / "verify_report.json"
    plan_path.write_text("{}", encoding="utf-8")
    verify_report_path.write_text("{}", encoding="utf-8")
    captured: dict[str, object] = {}

    def fake_run_impl(
        video_path: str,
        work_dir: str,
        output_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        captured["video_path"] = video_path
        captured["work_dir"] = work_dir
        captured["output_dir"] = output_dir
        captured["kwargs"] = dict(kwargs)
        return {
            "ok": True,
            "protocol_version": "2.0",
            "status": "needs_review",
            "work_dir": str(work),
            "plan": {
                "ok": True,
                "status": "needs_review",
                "export_blocked": True,
                "blocking_reasons": ["verify_not_passed"],
                "plan_path": str(plan_path),
                "verify_summary": {
                    "verify_report_path": str(verify_report_path),
                },
            },
            "export": None,
        }

    monkeypatch.setattr(cli, "_run_impl", fake_run_impl)
    request = DecupRequest(
        engine="vf_decup",
        video_path=str(video),
        work_dir=str(work),
        output_dir=str(output),
        profile="balanced",
        targets=["kdenlive"],
    )
    result = cli._run_protocol(request)
    assert result.ok is True
    assert result.status == "needs_review"
    assert captured["kwargs"]["update_mode"] == "auto"  # type: ignore[index]
    assert result.blocking_reasons == ["verify_not_passed"]
    assert result.plan_path == str(plan_path)
    assert result.verify_report_path == str(verify_report_path)
    assert result.job_state_path
    fallback_job = JobState.model_validate_json(
        Path(result.job_state_path).read_text(encoding="utf-8")
    )
    assert fallback_job.decup_engine == "vf_decup"


def test_previous_plan_compatibility_uses_video_fingerprint(
    tmp_path: Path,
) -> None:
    media, _graph, work = _verify_planner_work(tmp_path)
    plan = planner.build_cut_plan(
        work,
        inspect_long_gaps=False,
        auto_drop_hallucinations=False,
    )
    assert plan.segments
    video = Path(media.path)
    assert planner.previous_plan_matches_video(work, video) is True
    fingerprint = compute_video_fingerprint(video)
    (work / "job_state.json").write_text(
        json.dumps({"video_fingerprint": fingerprint}),
        encoding="utf-8",
    )
    assert planner.previous_plan_matches_video(work, video) is True
    (work / "job_state.json").write_text(
        json.dumps({"video_fingerprint": "0" * 64}),
        encoding="utf-8",
    )
    assert planner.previous_plan_matches_video(work, video) is False


def test_review_checklist_and_discard_template_with_dead_silences(
    tmp_path: Path,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300), (600, 900)])
    graph = _empty_graph(plan)
    dead = {
        "edit_sec": 1.0,
        "start_sec": 1.0,
        "end_sec": 1.5,
        "edited_start_sec": 1.0,
        "edited_end_sec": 1.5,
        "duration_sec": 0.5,
        "segment_id": "s2",
        "source_start_sec": 12.5,
        "source_end_sec": 13.0,
        "source_start_sample": 600000,
        "source_end_sample": 624000,
        "discard_range_suggestion": [12.5, 13.0],
    }
    heard = {
        "kind": "ngram_repeat",
        "words": "teste teste",
        "snippet": "teste teste",
        "edit_sec": 2.0,
        "clip_ids": ["s2"],
        "suggested_action": {"inspect_edit_sec": 2.0},
        "discard_range_suggestion": [12.6, 12.9],
    }
    plan = plan.model_copy(
        update={
            "verify_summary": models.VerifySummary(
                dead_silences_count=1,
                dead_silences=[dead],
                heard_repetitions_count=1,
                heard_repetitions=[heard],
            )
        }
    )
    work = tmp_path / "work_review"
    reports.write_plan_reports(
        work,
        plan,
        graph,
        np.full(1000, -20.0, dtype=np.float64),
    )
    checklist_path = work / "review_checklist.md"
    assert checklist_path.is_file()
    raw = checklist_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert "| segment_id |" in text
    assert "edit_sec" in text and "source_sec" in text
    assert re.search(r"\b\d{2}:\d{2}\.\d{2}\b", text)
    assert "s2" in text
    assert "silêncio morto" in text
    assert "teste teste" in text
    assert "@review_discard_template.json" in text
    template_path = work / "review_discard_template.json"
    assert template_path.is_file()
    template = json.loads(template_path.read_text(encoding="utf-8"))
    assert template == [
        {"start_sec": 12.5, "end_sec": 13.0, "reason": "dead_silence"},
        {
            "start_sec": 12.6,
            "end_sec": 12.9,
            "reason": "verify_heard_repetition",
        },
    ]
    clean_work = tmp_path / "work_clean"
    clean_plan = plan.model_copy(update={"verify_summary": None})
    reports.write_plan_reports(
        clean_work,
        clean_plan,
        graph,
        np.full(1000, -20.0, dtype=np.float64),
    )
    clean_text = (clean_work / "review_checklist.md").read_text(
        encoding="utf-8"
    )
    assert "Nenhuma pendência" in clean_text
    assert not (clean_work / "review_discard_template.json").exists()
    assert "| segment_id |" not in clean_text


def test_cli_plan_crossfade_merge_profile_and_saved_gate_fields(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _media_info, _graph, work = _verify_planner_work(tmp_path / "base")
    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--aggressiveness",
                "balanced",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    first = json.loads(capsys.readouterr().out)
    assert first["ok"] is True
    assert first["profile_used"] == "balanced"
    assert first["spacing_applied"]["word_gap_ms"] == 70
    assert first["spacing_applied"]["sentence_gap_ms"] == 170
    assert first["spacing_applied"]["min_cut_silence_ms"] == 260
    assert first["spacing_applied"]["edge_guard_ms"] == 18
    saved = json.loads((work / "cut_plan.json").read_text(encoding="utf-8"))
    for key in (
        "profile_used",
        "verify_passed",
        "export_blocked",
        "blocking_reasons",
    ):
        assert key in saved
        assert saved[key] == first[key]

    assert (
        cli.main(
            [
                "plan",
                str(work),
                "--update-mode",
                "merge",
                "--crossfade-ms",
                "12",
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    merged = json.loads(capsys.readouterr().out)
    assert merged["ok"] is True
    assert merged["profile_used"] == "balanced"
    assert merged["spacing_applied"]["word_gap_ms"] == 70
    assert merged["spacing_applied"]["sentence_gap_ms"] == 170
    assert merged["spacing_applied"]["crossfade_ms"] == 12
    saved_after = json.loads(
        (work / "cut_plan.json").read_text(encoding="utf-8")
    )
    assert saved_after["aggressiveness"] == "balanced"
    assert saved_after["profile_used"] == "balanced"
    assert saved_after["spacing"]["crossfade_ms"] == 12
    assert saved_after["blocking_reasons"] == merged["blocking_reasons"]

    _media_fresh, _graph_fresh, fresh = _verify_planner_work(
        tmp_path / "fresh"
    )
    assert (
        cli.main(
            [
                "plan",
                str(fresh),
                "--no-inspect-long-gaps",
            ]
        )
        == 0
    )
    defaulted = json.loads(capsys.readouterr().out)
    assert defaulted["profile_used"] == "balanced"
    assert defaulted["spacing_applied"]["word_gap_ms"] == 70


def test_cli_plan_forwards_align_scope_crossfade_and_fallback_reasons(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, object] = {}

    def fake_plan(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return {"ok": True, "dry_run": True}

    monkeypatch.setattr(cli, "_plan_impl", fake_plan)
    assert cli.main(["plan", str(tmp_path), "--dry-run"]) == 0
    capsys.readouterr()
    assert captured["args"][1] == "balanced"
    assert captured["kwargs"]["align_scope"] == "all_kept"
    assert captured["kwargs"]["crossfade_ms"] is None
    assert (
        cli.main(
            [
                "plan",
                str(tmp_path),
                "--dry-run",
                "--aggressiveness",
                "relaxed",
                "--align-scope",
                "risky",
                "--crossfade-ms",
                "12",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert captured["args"][1] == "relaxed"
    assert captured["kwargs"]["align_scope"] == "risky"
    assert captured["kwargs"]["crossfade_ms"] == 12

    reasons, _plan_path, _verify_report = cli._plan_report_details(
        {
            "ok": True,
            "status": "needs_review",
            "export_blocked": True,
            "blocking_reasons": [],
            "verify_passed": False,
            "residual_repetitions": [{"kind": "internal_restart"}],
            "verify_summary": {
                "dead_silences_count": 2,
                "dead_silences": [{}, {}],
            },
        },
        tmp_path,
    )
    assert any(
        item == "residual_repetitions=1" for item in reasons
    )
    assert any(item == "dead_silences=2" for item in reasons)


def test_build_cut_plan_classifies_long_silent_gaps_and_drops_static_pause(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    active_dir = tmp_path / "active"
    media, _graph, work = _verify_planner_work(active_dir)
    calls: list[tuple[str, float, float]] = []

    def active_probe(
        video_path: str,
        start_sec: float,
        end_sec: float,
    ) -> tuple[float | None, str]:
        calls.append((video_path, start_sec, end_sec))
        return 4.2, "active_visual_broll"

    monkeypatch.setattr(planner, "probe_gap_visual_activity", active_probe)
    active_plan = planner.build_cut_plan(
        work,
        verify_audio=False,
        inspect_long_gaps=True,
        auto_apply_safe_actions=False,
        auto_drop_hallucinations=False,
    )
    assert active_plan.long_silent_gaps
    assert calls
    assert all(
        gap.visual_kind != "unchecked"
        for gap in active_plan.long_silent_gaps
    )
    assert all(
        gap.visual_kind == "active_visual_broll"
        for gap in active_plan.long_silent_gaps
    )

    static_dir = tmp_path / "static"
    media_static, _graph_static, work_static = _verify_planner_work(
        static_dir
    )
    monkeypatch.setattr(
        planner,
        "probe_gap_visual_activity",
        lambda *_args, **_kwargs: (0.0, "static_pause"),
    )
    static_plan = planner.build_cut_plan(
        work_static,
        verify_audio=False,
        inspect_long_gaps=True,
        auto_apply_safe_actions=False,
        auto_drop_hallucinations=False,
    )
    assert static_plan.long_silent_gaps == []
    assert media.path != media_static.path


def test_phase2_auto_dead_silence_trim_stretched_word_tail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _media(tmp_path, total_frames=900)
    word_start = int(1.9 * models.SAMPLE_RATE)
    stretched_end = int(3.2 * models.SAMPLE_RATE)
    word = models.WordNode(
        word_id=0,
        clip_id=0,
        index_in_clip=0,
        text="fala",
        norm_text="fala",
        phonetic_start_sample=word_start,
        phonetic_end_sample=stretched_end,
        acoustic_start_sample=word_start,
        acoustic_end_sample=stretched_end,
    )
    graph = models.WordGraph(
        duration_samples=media.duration_samples,
        words=[word],
        clips=[
            models.AtomicClip(
                clip_id=0,
                kind="speech",
                start_sample=word_start,
                end_sample=stretched_end,
                text="fala",
                words=[
                    models.Word(
                        index=0,
                        text="fala",
                        start_sample=word_start,
                        end_sample=stretched_end,
                    )
                ],
            )
        ],
    )
    work = tmp_path / "work_stretched_tail"
    work.mkdir()
    (work / "media.json").write_text(
        media.model_dump_json(), encoding="utf-8"
    )
    (work / "word_graph.json").write_text(
        graph.model_dump_json(), encoding="utf-8"
    )
    rms = np.full(3000, -60.0, dtype=np.float64)
    rms[190:200] = -20.0
    np.save(work / "rms_10ms.npy", rms)
    np.save(work / "hf_rms_10ms.npy", np.full(3000, -80.0))
    import wave

    with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(np.zeros(16000 * 10, dtype="<i2").tobytes())
    dead_item = {
        "edited_start_sec": 2.0,
        "edited_end_sec": 2.65,
        "duration_sec": 0.65,
        "segment_id": "s1",
        "source_start_sec": 2.0,
        "source_end_sec": 2.65,
        "source_start_sample": int(2.0 * models.SAMPLE_RATE),
        "source_end_sample": int(2.65 * models.SAMPLE_RATE),
        "discard_range_suggestion": [2.0, 2.65],
    }
    calls = 0

    def fake_verify(
        plan: models.CutPlan,
        _graph: models.WordGraph,
        _audio: np.ndarray,
        work_dir: Path,
        **kwargs: object,
    ) -> models.VerifySummary:
        nonlocal calls
        del kwargs
        calls += 1
        dead = [dead_item] if calls == 1 else []
        return models.VerifySummary(
            dead_silences_count=len(dead),
            dead_silences=dead,
            plan_signature=verify.compute_plan_signature(plan),
            verify_report_path=str(work_dir / "verify_report.json"),
            verify_script_path=str(work_dir / "verify_script.md"),
        )

    monkeypatch.setattr(verify, "run_read_only_verify", fake_verify)
    plan = planner.build_cut_plan(
        work,
        verify_audio=True,
        auto_apply_safe_actions=True,
        auto_drop_hallucinations=False,
        inspect_long_gaps=False,
    )
    assert calls == 2
    assert plan.verify_summary is not None
    assert plan.verify_summary.dead_silences_count == 0
    assert plan.verify_summary.dead_silences == []
    applied = [
        item
        for item in plan.applied_discard_ranges
        if item.get("reason") == "auto_dead_silence_trim"
    ]
    assert len(applied) == 1
    assert (
        int(applied[0]["start_sample"])
        > int(round(2.15 * models.SAMPLE_RATE))
    )
    assert any(
        segment.force_fade_out or segment.force_fade_in
        for segment in plan.segments
    )


def test_phase2_verify_keep_model_loaded_skips_unload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300)])
    graph = _empty_graph(plan)
    audio = np.zeros(10 * verify.VERIFY_SAMPLE_RATE, dtype=np.float32)
    unloads: list[bool] = []
    monkeypatch.setattr(
        verify.asr,
        "unload_asr_models",
        lambda: unloads.append(True),
    )
    monkeypatch.setattr(
        verify,
        "_transcribe_windows",
        lambda *_args, **_kwargs: ([], []),
    )
    work = tmp_path / "keep_loaded"
    first = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        work,
        keep_model_loaded=True,
    )
    assert first.plan_signature == verify.compute_plan_signature(plan)
    second = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        work,
        keep_model_loaded=True,
    )
    assert second.plan_signature == first.plan_signature
    assert unloads == []
    verify.run_read_only_verify(
        plan,
        graph,
        audio,
        tmp_path / "unload_after",
    )
    assert unloads == [True]


def test_phase2_protocol_run_converges_and_marks_stagnation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake video bytes")
    work = tmp_path / "protocol_work"
    work.mkdir()
    output = tmp_path / "protocol_output"
    plan_path = work / "cut_plan.json"
    verify_report_path = work / "verify_report.json"
    plan_path.write_text("{}", encoding="utf-8")
    verify_report_path.write_text("{}", encoding="utf-8")
    calls: list[dict[str, object]] = []
    unloads: dict[str, int] = {"asr": 0, "aligner": 0}
    keep_states: list[bool] = []

    def stagnant_run_impl(
        video_path: str,
        work_dir: str,
        output_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        del video_path, output_dir
        calls.append(dict(kwargs))
        return {
            "ok": True,
            "protocol_version": "2.0",
            "status": "needs_review",
            "work_dir": str(work),
            "plan": {
                "ok": True,
                "status": "needs_review",
                "export_blocked": True,
                "blocking_reasons": ["residual_repetitions=1"],
                "plan_path": str(plan_path),
                "verify_passed": False,
                "repetition_gate_passed": False,
                "residual_repetitions": [
                    {"kind": "internal_restart"}
                ],
                "destructive_drop_warnings": [],
                "verify_summary": {
                    "plan_signature": "stagnant-signature",
                    "verify_report_path": str(verify_report_path),
                },
            },
            "export": None,
        }

    monkeypatch.setattr(cli, "_run_impl", stagnant_run_impl)
    monkeypatch.setattr(
        cli.asr,
        "unload_asr_models",
        lambda: unloads.__setitem__("asr", unloads["asr"] + 1),
    )
    monkeypatch.setattr(
        cli,
        "unload_aligner_models",
        lambda: unloads.__setitem__(
            "aligner", unloads["aligner"] + 1
        ),
    )
    monkeypatch.setattr(
        cli.verify,
        "set_model_keep_loaded",
        lambda value: keep_states.append(bool(value)),
    )
    request = DecupRequest(
        engine="vf_decup",
        video_path=str(video),
        work_dir=str(work),
        output_dir=str(output),
        profile="balanced",
        auto_approve_clean=True,
        targets=["kdenlive"],
    )
    result = cli._run_protocol(request)
    assert result.ok is True
    assert result.status == "needs_review"
    assert result.review_summary["convergence_passes"] == 2
    assert result.review_summary["stagnated"] is True
    assert len(calls) == 2
    assert all(call["auto_clean"] is True for call in calls)
    assert unloads == {"asr": 1, "aligner": 1}
    assert keep_states == [True, False]

    calls.clear()
    pass_number = {"value": 0}

    def converging_run_impl(
        video_path: str,
        work_dir: str,
        output_dir: str,
        **kwargs: object,
    ) -> dict[str, object]:
        del video_path, work_dir, output_dir
        calls.append(dict(kwargs))
        pass_number["value"] += 1
        if pass_number["value"] == 1:
            return {
                "ok": True,
                "protocol_version": "2.0",
                "status": "needs_review",
                "work_dir": str(work),
                "plan": {
                    "ok": True,
                    "status": "needs_review",
                    "export_blocked": True,
                    "blocking_reasons": ["residual_repetitions=1"],
                    "plan_path": str(plan_path),
                    "verify_passed": False,
                    "repetition_gate_passed": False,
                    "residual_repetitions": [
                        {"kind": "internal_restart"}
                    ],
                    "destructive_drop_warnings": [],
                    "verify_summary": {
                        "plan_signature": "first-signature",
                        "verify_report_path": str(verify_report_path),
                    },
                },
                "export": None,
            }
        return {
            "ok": True,
            "protocol_version": "2.0",
            "status": "ok",
            "work_dir": str(work),
            "plan": {
                "ok": True,
                "status": "ok",
                "export_blocked": False,
                "blocking_reasons": [],
                "plan_path": str(plan_path),
                "verify_passed": True,
                "repetition_gate_passed": True,
                "residual_repetitions": [],
                "destructive_drop_warnings": [],
                "verify_summary": {
                    "plan_signature": "second-signature",
                    "verify_report_path": str(verify_report_path),
                },
            },
            "export": {"ok": True, "outputs": []},
        }

    monkeypatch.setattr(cli, "_run_impl", converging_run_impl)
    converged = cli._run_protocol(
        request.model_copy(
            update={"output_dir": str(tmp_path / "protocol_output_2")}
        )
    )
    assert converged.ok is True
    assert converged.status == "completed"
    assert converged.review_summary["convergence_passes"] == 2
    assert converged.review_summary["stagnated"] is False
    assert len(calls) == 2


def test_phase2_verify_keep_model_loaded_reuses_factory_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _make_plan(tmp_path, [(0, 300)])
    graph = _empty_graph(plan)
    audio = np.zeros(10 * verify.VERIFY_SAMPLE_RATE, dtype=np.float32)
    factory_calls: list[bool] = []

    class _Model:
        def transcribe(self, audio_chunk: np.ndarray, **kwargs: object):
            del audio_chunk, kwargs
            info = SimpleNamespace(
                language="pt",
                language_probability=0.9,
                duration=0.1,
            )
            return iter([]), info

    def factory(*_args: object, **_kwargs: object) -> _Model:
        factory_calls.append(True)
        return _Model()

    work = tmp_path / "keep_model_factory"
    first = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        work,
        force_verify=True,
        full_verify=True,
        keep_model_loaded=True,
        model_factory=factory,
    )
    second = verify.run_read_only_verify(
        plan,
        graph,
        audio,
        work,
        force_verify=True,
        full_verify=True,
        keep_model_loaded=True,
        model_factory=factory,
    )
    assert first.plan_signature == second.plan_signature
    assert len(factory_calls) == 1
    verify.set_model_keep_loaded(False)
