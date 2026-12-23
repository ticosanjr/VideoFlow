from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
)
from vf_core.envelope import (
    BaseTimeline,
    compile_envelope_kdenlive,
)
from vf_core.kdenlive import validate_kdenlive_file
from vf_core.melt import find_melt, render_kdenlive_mp4
from vf_core.review import build_transcript_check_html
from vf_core.transcript import resolve_transcript

from vf_cut import mcp_server, media, models, nle, planner, planner_reports


def _word_clip(
    clip_id: int,
    text: str,
    start_sec: float,
    end_sec: float,
) -> models.AtomicClip:
    tokens = text.split()
    step = (end_sec - start_sec) / max(1, len(tokens))
    words = [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(start_sec + index * step),
            end_sample=models.seconds_to_samples(
                start_sec + (index + 1) * step
            ),
        )
        for index, token in enumerate(tokens)
    ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(end_sec),
        text=text,
        words=words,
    )


def _fake_media(tmp_path: Path) -> models.MediaInfo:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-cut source fixture")
    return models.MediaInfo(
        path=str(source),
        duration_sec=4.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=120,
        has_audio=True,
    )


def _write_work_files(
    work: Path,
    info: models.MediaInfo,
    clips: list[models.AtomicClip],
) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "media.json").write_text(
        info.model_dump_json(indent=2),
        encoding="utf-8",
    )
    payload = {
        "language": "pt",
        "model_size": "large-v3",
        "asr_backend": "faster_whisper",
        "clips": [clip.model_dump(mode="json") for clip in clips],
    }
    (work / "transcript.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    (work / "clips.json").write_text(
        json.dumps({"clips": payload["clips"]}),
        encoding="utf-8",
    )
    np.save(
        work / "rms_10ms.npy",
        np.full(1000, -20.0, dtype=np.float64),
    )


def _build_real_work(
    tmp_path: Path,
    source: Path,
) -> tuple[Path, models.CutPlan, list[models.AtomicClip]]:
    info = media.probe_media(source)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.45),
        _word_clip(2, "segundo topico", 0.5, 0.9),
    ]
    work = tmp_path / f"work_{source.stem}"
    _write_work_files(work, info, clips)
    plan = planner.build_cut_plan(
        work,
        clips=clips,
        pad_before_ms=30,
        pad_after_ms=50,
        min_silence_ms=100,
        max_pause_ms=100,
    )
    return work, plan, clips


def test_build_edited_transcript_splits_excised_clip(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "alpha beta gamma", 0.1, 1.1),
        _word_clip(2, "delta epsilon", 1.3, 2.1),
        models.AtomicClip(
            clip_id=3,
            start_sample=models.seconds_to_samples(2.3),
            end_sample=models.seconds_to_samples(3.5),
            text="zeta eta theta",
            words=[
                models.Word(
                    index=0,
                    text="zeta",
                    start_sample=models.seconds_to_samples(2.3),
                    end_sample=models.seconds_to_samples(2.5),
                ),
                models.Word(
                    index=1,
                    text="eta",
                    start_sample=models.seconds_to_samples(2.7),
                    end_sample=models.seconds_to_samples(2.9),
                ),
                models.Word(
                    index=2,
                    text="theta",
                    start_sample=models.seconds_to_samples(3.1),
                    end_sample=models.seconds_to_samples(3.3),
                ),
            ],
        ),
    ]
    plan = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
        discard_clip_ids=[2],
        trim_clips=[
            models.ClipTrim(
                clip_id=3,
                excise_ranges=[
                    models.ClipExcision(
                        start_word_index=1,
                        end_before_word_index=2,
                    )
                ],
                force=True,
            )
        ],
    )
    transcript = planner_reports.build_edited_transcript(plan, clips)
    assert transcript.origin == "vf_cut"
    assert transcript.source_video == str(
        Path(plan.source_path).resolve()
    )
    assert len(transcript.sentences) >= 3
    assert {
        sentence.clip_id for sentence in transcript.sentences
    } == {"1", "3"}
    clip_sentences = [
        sentence
        for sentence in transcript.sentences
        if sentence.clip_id == "3"
    ]
    assert len(clip_sentences) == 2
    assert "zeta" in clip_sentences[0].text
    assert "eta" not in [
        word.word for word in clip_sentences[0].words
    ]
    assert "theta" in clip_sentences[1].text
    words = [
        word
        for sentence in transcript.sentences
        for word in sentence.words
    ]
    assert "delta" not in [word.word for word in words]
    assert "epsilon" not in [word.word for word in words]
    assert all(
        word.edited_start_sec <= word.edited_end_sec
        for word in words
    )
    assert all(
        word.edited_end_sec <= transcript.edited_duration_sec
        for word in words
    )
    assert all(
        left.edited_end_sec <= right.edited_start_sec
        for left, right in zip(words, words[1:], strict=False)
    )


def test_build_cut_plan_dry_run_keeps_transcript_absent(
    tmp_path: Path,
    make_mp4,
) -> None:
    source = make_mp4("dry.mp4", seconds=1.0)
    info = media.probe_media(source)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.45),
        _word_clip(2, "segundo topico", 0.5, 0.9),
    ]
    work = tmp_path / "work_dry"
    _write_work_files(work, info, clips)
    planner.build_cut_plan(work, clips=clips, dry_run=True)
    assert not (work / "edited_transcript.json").exists()


def _plan_60(
    tmp_path: Path,
    *,
    cut_mode: models.CutMode,
    fps_num: int = 60,
    fps_den: int = 1,
) -> models.CutPlan:
    source = tmp_path / f"plan_{cut_mode}.mp4"
    source.write_bytes(b"plan source fixture")
    info = models.MediaInfo(
        path=str(source),
        duration_sec=2.0,
        width=640,
        height=360,
        fps_num=fps_num,
        fps_den=fps_den,
        sample_rate=48000,
        channels=2,
        total_frames=120,
        has_audio=True,
    )
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.5),
        _word_clip(2, "segundo topico", 1.5, 1.9),
    ]
    return planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(400, -60.0, dtype=np.float64),
        cut_mode=cut_mode,
        cut_offset_ms=120,
        pad_before_ms=100,
        pad_after_ms=100,
        min_silence_ms=100,
        max_pause_ms=400,
    )


@pytest.mark.parametrize(
    ("cut_mode", "expect_offset"),
    (("hard", False), ("j_cut", True)),
)
def test_write_kdenlive_26_schema(
    tmp_path: Path,
    cut_mode: models.CutMode,
    expect_offset: bool,
) -> None:
    plan = _plan_60(tmp_path, cut_mode=cut_mode)
    project = nle.write_kdenlive(
        plan,
        tmp_path / f"{cut_mode}.kdenlive",
    )
    report = validate_kdenlive_file(project)
    assert report["ok"] is True
    assert report["audio_tracks"] == 1
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == len(plan.segments)
    assert report["video_clips"] == len(plan.segments)

    root = ET.parse(project).getroot()
    profile = root.find("profile")
    assert profile is not None
    assert profile.get("frame_rate_num") == "60"
    assert profile.get("frame_rate_den") == "1"
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    version = main_bin.find(
        "property[@name='kdenlive:docproperties.version']"
    )
    assert version is not None and version.text == "1.1"
    sequence = next(
        tractor
        for tractor in root.findall("tractor")
        if tractor.find(
            "property[@name='kdenlive:producer_type']"
        )
        is not None
    )
    assert (
        sequence.find(
            "property[@name='kdenlive:producer_type']"
        ).text
        == "17"
    )
    project_tractor = next(
        tractor
        for tractor in root.findall("tractor")
        if tractor.find(
            "property[@name='kdenlive:projectTractor']"
        )
        is not None
    )
    assert project_tractor is not None
    groups = json.loads(
        sequence.find(
            "property[@name='kdenlive:sequenceproperties.groups']"
        ).text
    )
    assert groups
    assert all(group["type"] == "AVSplit" for group in groups)
    for group in groups:
        children = group["children"]
        assert children[0]["data"].startswith("0:")
        assert children[1]["data"].startswith("1:")
    audio_filter_ids = {
        item.find("property[@name='kdenlive_id']").text
        for item in root.findall(
            ".//playlist[@id='playlist0']/entry/filter"
        )
    }
    assert {"fadein", "fadeout"} <= audio_filter_ids

    validation = nle.validate_nle_file(
        project,
        "kdenlive",
        expected_clips=len(plan.segments),
        expect_audio_offset=expect_offset,
    )
    assert validation.video_clips == len(plan.segments)
    assert validation.audio_clips == len(plan.segments)
    assert validation.audio_offset_detected is expect_offset


@pytest.mark.parametrize("fps_num", [30, 60])
def test_audio_fades_are_emitted_at_30_and_60_fps(
    tmp_path: Path,
    fps_num: int,
) -> None:
    work = tmp_path / f"fps_{fps_num}"
    work.mkdir()
    plan = _plan_60(work, cut_mode="hard", fps_num=fps_num)
    project = nle.write_kdenlive(
        plan,
        work / f"fades_{fps_num}.kdenlive",
    )
    report = validate_kdenlive_file(project)
    assert report["ok"] is True
    root = ET.parse(project).getroot()
    filter_ids = {
        item.find("property[@name='kdenlive_id']").text
        for item in root.findall(".//playlist/entry/filter")
        if item.find("property[@name='kdenlive_id']") is not None
    }
    assert {"fadein", "fadeout"} <= filter_ids


def test_audio_fade_frames_minimum_and_one_frame_guard(
    tmp_path: Path,
) -> None:
    plan = _plan_60(tmp_path, cut_mode="hard", fps_num=60)

    assert nle._audio_fade_frames(0, 60, plan) == 0
    assert nle._audio_fade_frames(576, 1, plan) == 0
    assert nle._audio_fade_frames(576, 2, plan) == 2
    assert nle._audio_fade_frames(576, 3, plan) == 2
    assert nle._audio_fade_frames(576, 4, plan) == 2
    assert nle._audio_fade_frames(576, 60, plan) == 2
    assert nle._audio_fade_frames(4800, 60, plan) == 6

    segment = plan.segments[0].model_copy(
        update={
            "audio_source_in_sample": 0,
            "audio_source_out_sample": 800,
            "audio_timeline_in_sample": 0,
            "audio_timeline_out_sample": 800,
            "fade_in_samples": 576,
            "fade_out_samples": 576,
        }
    )
    one_frame_plan = plan.model_copy(update={"segments": [segment]})
    clips = nle._kdenlive_audio_clips(one_frame_plan)
    assert len(clips) == 1
    assert clips[0].duration_frames == 1
    assert clips[0].fade_in_frames == 0
    assert clips[0].fade_out_frames == 0

    project = nle.write_kdenlive(
        one_frame_plan,
        tmp_path / "one_frame.kdenlive",
    )
    root = ET.parse(project).getroot()
    filter_ids = {
        item.find("property[@name='kdenlive_id']").text
        for item in root.findall(".//playlist/entry/filter")
        if item.find("property[@name='kdenlive_id']") is not None
    }
    assert "fadein" not in filter_ids
    assert "fadeout" not in filter_ids


def test_render_kdenlive_26_real(
    tmp_path: Path,
    make_mp4,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the real Kdenlive render test"
        )
    source = make_mp4(
        "render.mp4",
        seconds=2.0,
        size="640x360",
        fps=60,
    )
    info = media.probe_media(source)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.5),
        _word_clip(2, "segundo topico", 1.5, 1.9),
    ]
    plan = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(400, -60.0, dtype=np.float64),
        cut_mode="j_cut",
        cut_offset_ms=120,
        pad_before_ms=100,
        pad_after_ms=100,
        min_silence_ms=100,
        max_pause_ms=400,
    )
    project = nle.write_kdenlive(plan, tmp_path / "render.kdenlive")
    output = tmp_path / "render.mp4"
    result = render_kdenlive_mp4(
        project,
        output,
        mode="preview",
        use_nvenc=False,
    )
    rendered = Path(result.output_path)
    assert rendered.is_file()
    assert result.total_frames > 0
    probe = media.probe_media(rendered)
    assert abs(probe.duration_sec - plan.edited_duration_sec) <= 0.20


def test_export_without_mp4_records_kdenlive_path(
    tmp_path: Path,
    make_mp4,
) -> None:
    source = make_mp4("kdenlive_only.mp4", seconds=1.0)
    work, _plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "kdenlive_only"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
    )
    assert payload["ok"] is True
    job_path = Path(str(payload["job_state_path"]))
    transcript_path = Path(
        str(payload["edited_transcript_path"])
    )
    base_path = Path(str(payload["base_timeline_path"]))
    assert job_path.is_file()
    assert transcript_path.is_file()
    assert base_path.is_file()
    assert (work / "base_timeline.json").is_file()
    assert not list(output.glob("*.mp4"))
    job = read_json_model(job_path, JobState)
    assert job.base_video == ""
    assert job.kdenlive_path.endswith(".kdenlive")
    assert Path(job.kdenlive_path).is_file()
    assert job.base_timeline_path == str(base_path.resolve())
    assert job.completed_stages == ["cut"]
    assert (work / "job_state.json").is_file()
    assert base_path.name == (
        f"{Path(source).stem}_base_timeline.json"
    )
    base = read_json_model(base_path, BaseTimeline)
    assert base.source_video == str(
        Path(_plan.source_path).resolve()
    )
    transcript = read_json_model(
        transcript_path,
        EditedTranscript,
    )
    assert transcript.edited_video == ""
    validation = nle.validate_nle_file(
        Path(job.kdenlive_path),
        "kdenlive",
        expected_clips=len(_plan.segments),
        expect_audio_offset=None,
    )
    assert validation.ok is True


def test_export_kdenlive_only_writes_base_timeline_and_job(
    tmp_path: Path,
    make_mp4,
) -> None:
    source = make_mp4("kdenlive_only.mp4", seconds=1.0)
    work, plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "kdenlive_only"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
    )
    assert payload["ok"] is True
    assert not list(output.glob("*.mp4"))
    job = read_json_model(
        Path(str(payload["job_state_path"])),
        JobState,
    )
    assert job.base_video == ""
    assert job.kdenlive_path
    assert Path(job.kdenlive_path).is_file()
    assert job.base_timeline_path
    assert Path(job.base_timeline_path).is_file()
    base = read_json_model(
        Path(str(payload["base_timeline_path"])),
        BaseTimeline,
    )
    assert base.source_video == str(
        Path(plan.source_path).resolve()
    )
    assert (work / "base_timeline.json").is_file()


def test_export_dry_run_writes_no_bridge_artifacts(
    tmp_path: Path,
    make_mp4,
) -> None:
    source = make_mp4("dry_export.mp4", seconds=1.0)
    work, _plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "dry_export"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        True,
    )
    assert payload["ok"] is True
    assert not output.exists()
    assert not (work / "base_timeline.json").exists()
    assert not (work / "job_state.json").exists()


def test_export_2b_recompile_and_render_real(
    tmp_path: Path,
    make_mp4,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the 2b envelope render test"
        )
    source = make_mp4("envelope2b.mp4", seconds=2.0)
    work, plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "envelope2b"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
    )
    assert payload["ok"] is True
    assert not list(output.glob("*.mp4"))
    job_path = Path(str(payload["job_state_path"]))
    job = read_json_model(job_path, JobState)
    assert job.base_video == ""
    project = compile_envelope_kdenlive(
        job_path,
        tmp_path / "envelope2b.kdenlive",
    )
    report = validate_kdenlive_file(project)
    assert report["video_clips"] == len(plan.segments)
    assert report["audio_clips"] == len(plan.segments)
    result = render_kdenlive_mp4(
        project,
        tmp_path / "envelope2b.mp4",
        mode="preview",
        use_nvenc=False,
    )
    rendered = Path(result.output_path)
    assert rendered.is_file()
    probe = media.probe_media(rendered)
    assert abs(probe.duration_sec - plan.edited_duration_sec) <= 0.20


@pytest.mark.integration
def test_concurrent_exports_bridge_and_check_html(
    tmp_path: Path,
    make_mp4,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the concurrent preview export test"
        )
    source_a = make_mp4("a.mp4", seconds=1.2)
    source_b = make_mp4("b.mp4", seconds=1.0)
    work_a, _plan_a, _clips_a = _build_real_work(tmp_path, source_a)
    work_b, _plan_b, _clips_b = _build_real_work(tmp_path, source_b)
    shared_output = tmp_path / "shared"

    def export(
        args: tuple[Path, list[str]],
    ) -> dict[str, object]:
        work, targets = args
        return mcp_server._export_impl(
            str(work),
            str(shared_output),
            targets,
            False,
            preview_height=360,
            preview_fps=30,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        payloads = list(
            executor.map(
                export,
                [
                    (work_a, ["preview"]),
                    (work_b, ["kdenlive"]),
                ],
            )
        )

    assert all(payload["ok"] is True for payload in payloads)
    preview_payload, kdenlive_payload = payloads
    transcript_paths = {
        Path(str(payload["edited_transcript_path"])).resolve()
        for payload in payloads
    }
    base_paths = {
        Path(str(payload["base_timeline_path"])).resolve()
        for payload in payloads
    }
    job_paths = {
        Path(str(payload["job_state_path"])).resolve()
        for payload in payloads
    }
    assert len(transcript_paths) == 2
    assert len(base_paths) == 2
    assert len(job_paths) == 2
    assert all(path.is_file() for path in transcript_paths)
    assert all(path.is_file() for path in base_paths)
    assert all(path.is_file() for path in job_paths)
    assert len(list(shared_output.glob("*.mp4"))) == 1

    preview_job = read_json_model(
        Path(str(preview_payload["job_state_path"])),
        JobState,
    )
    kdenlive_job = read_json_model(
        Path(str(kdenlive_payload["job_state_path"])),
        JobState,
    )
    assert preview_job.base_video
    assert kdenlive_job.base_video == ""
    assert preview_job.base_timeline_path
    assert kdenlive_job.base_timeline_path
    preview_mp4 = Path(preview_job.base_video)
    _clean_stem = preview_mp4.stem.removesuffix("_preview")
    assert Path(
        str(preview_payload["edited_transcript_path"])
    ).name.startswith(_clean_stem)
    assert Path(
        str(preview_payload["job_state_path"])
    ).name.startswith(_clean_stem)
    assert Path(
        str(preview_payload["base_timeline_path"])
    ).name.startswith(_clean_stem)
    preview_transcript = read_json_model(
        Path(str(preview_payload["edited_transcript_path"])),
        EditedTranscript,
    )
    kdenlive_transcript = read_json_model(
        Path(str(kdenlive_payload["edited_transcript_path"])),
        EditedTranscript,
    )
    assert Path(preview_transcript.edited_video).is_file()
    assert kdenlive_transcript.edited_video == ""
    resolved, resolved_path = resolve_transcript(
        Path(preview_transcript.edited_video),
        allow_fallback_asr=False,
    )
    assert resolved == preview_transcript
    assert resolved_path == Path(
        str(preview_payload["edited_transcript_path"])
    ).resolve()

    html_path = tmp_path / "transcript_check.html"
    result = build_transcript_check_html(
        Path(preview_transcript.edited_video),
        Path(str(preview_payload["edited_transcript_path"])),
        html_path,
    )
    text = result.read_text(encoding="utf-8")
    assert 'id="player"' in text
    assert "timeupdate" in text


def test_export_publishes_bus_artifacts(tmp_path: Path, make_mp4) -> None:
    source = make_mp4("bus_pub.mp4", seconds=1.0)
    work, plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "bus_out"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
        channel_profile="bernardes_ai",
    )
    assert payload["ok"] is True
    job = read_json_model(
        Path(str(payload["job_state_path"])), JobState
    )
    assert job.channel_profile == "bernardes_ai"
    assert job.source_transcript_path
    assert Path(job.source_transcript_path).is_file()
    assert job.audio_envelope_path
    assert Path(job.audio_envelope_path).is_file()
    from vf_core.contracts import AudioEnvelope

    envelope = read_json_model(
        Path(job.audio_envelope_path), AudioEnvelope
    )
    expected_bins = int(round(plan.edited_duration_sec * 100))
    assert abs(len(envelope.rms_db_10ms) - expected_bins) <= 2
    source_transcript = read_json_model(
        Path(job.source_transcript_path), EditedTranscript
    )
    assert {s.clip_id for s in source_transcript.sentences} >= {
        "1",
        "2",
    }


def test_build_edited_transcript_ctc_and_sanitize(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "preco 5 .5 antropic", 0.1, 1.3),
        _word_clip(2, "frase comum aqui", 1.5, 2.5),
    ]
    plan = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
    )
    plan = plan.model_copy(update={"aligned_clip_ids": [1]})
    edited = planner_reports.build_edited_transcript(
        plan, clips, glossary=["Anthropic"]
    )
    by_clip = {}
    for sentence in edited.sentences:
        by_clip.setdefault(sentence.clip_id, []).extend(sentence.words)
    assert by_clip["1"][0].timing_source == "ctc"
    assert by_clip["2"][0].timing_source == "whisper"
    texts1 = [word.word for word in by_clip["1"]]
    assert "5.5" in texts1
    assert "Anthropic" in texts1


def test_build_source_transcript_preserves_dropped(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "fica no corte", 0.1, 0.9),
        _word_clip(2, "descartado totalmente", 1.1, 2.0),
    ]
    plan = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
        discard_clip_ids=[2],
    )
    source = planner_reports.build_source_transcript(plan, clips)
    assert {s.clip_id for s in source.sentences} == {"1", "2"}
    edited = planner_reports.build_edited_transcript(plan, clips)
    assert {s.clip_id for s in edited.sentences} == {"1"}


def test_locate_phrase_impl_maps_clip_and_words(
    tmp_path: Path,
) -> None:
    info = _fake_media(tmp_path)
    clips = [
        _word_clip(1, "primeiro assunto", 0.1, 0.45),
        _word_clip(2, "segundo topico importante", 0.5, 1.1),
    ]
    work = tmp_path / "work_locate"
    _write_work_files(work, info, clips)
    result = mcp_server._locate_phrase_impl(
        str(work), "topico importante"
    )
    assert result["ok"] is True
    assert result["count"] == 1
    match = result["matches"][0]
    assert match["clip_id"] == 2
    assert match["word_start_index"] == 1
    assert match["word_end_index"] == 2
    assert match["numbered_words"][0].startswith("0: segundo")
    missing = mcp_server._locate_phrase_impl(
        str(work), "frase inexistente total"
    )
    assert missing == {"ok": True, "matches": [], "count": 0}


def test_export_writes_edited_script_txt(tmp_path: Path, make_mp4) -> None:
    source = make_mp4("bus_script.mp4", seconds=1.0)
    work, _plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "bus_script_out"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
    )
    assert payload["ok"] is True
    script_path = Path(str(payload["edited_script_path"]))
    assert script_path.is_file()
    assert script_path.suffix == ".txt"
    content = script_path.read_text(encoding="utf-8")
    assert "primeiro assunto" in content
    dry = mcp_server._export_impl(
        str(work),
        str(tmp_path / "dry_out"),
        ["kdenlive"],
        True,
    )
    assert dry["ok"] is True
    assert not list((tmp_path / "dry_out").glob("*edited_script*")) if (
        tmp_path / "dry_out"
    ).exists() else True


def test_analyze_pure_audio_wav_canvas_and_hide_v1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

    from vf_cut import planner as _planner

    wav_path = tmp_path / "voice.wav"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        timeout=60.0,
        stage="pure_audio_test_tone",
    )
    work = tmp_path / "work_audio"
    work.mkdir()

    def fake_transcribe(clips_in, _audio, **_kwargs):
        clips_out = []
        for clip in clips_in:
            clips_out.append(
                clip.model_copy(
                    update={
                        "kind": "speech",
                        "text": "fala de teste continua",
                        "words": [],
                    }
                )
            )
        return SimpleNamespace(
            clips=clips_out,
            language="pt",
            language_probability=1.0,
            duration_sec=2.0,
            model_size="large-v3",
            model_used="large-v3",
            device_used="cpu",
            device_requested="auto",
            cuda_fallback_reason="",
            compute_type="int8",
            editorial_counts={},
        )

    monkeypatch.setattr(
        mcp_server, "transcribe_clips", fake_transcribe
    )
    result = mcp_server._analyze_impl(
        str(wav_path),
        str(work),
        "pt",
        "large-v3",
        True,
        channel_profile="dark_channel",
    )
    assert result["ok"] is True
    canvas = work / ".voice_canvas.mkv"
    assert canvas.is_file()
    assert not list(work.rglob("*.mp4"))
    _planner.build_cut_plan(work)
    output = tmp_path / "audio_out"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
        channel_profile="dark_channel",
    )
    assert payload["ok"] is True
    job = read_json_model(
        Path(str(payload["job_state_path"])), JobState
    )
    assert job.hide_v1 is True
    assert job.channel_profile == "dark_channel"


def test_export_applies_text_corrections(tmp_path: Path, make_mp4) -> None:
    source = make_mp4("corr.mp4", seconds=1.0)
    work, _plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "corr_out"
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
        text_corrections={"primeiro": "PRIMEIRO"},
    )
    assert payload["ok"] is True
    job = read_json_model(
        Path(str(payload["job_state_path"])), JobState
    )
    assert job.text_corrections == {"primeiro": "PRIMEIRO"}
    transcript = read_json_model(
        Path(str(payload["edited_transcript_path"])),
        EditedTranscript,
    )
    assert "PRIMEIRO" in transcript.sentences[0].text
    script = Path(str(payload["edited_script_path"])).read_text(
        encoding="utf-8"
    )
    assert "PRIMEIRO" in script


def test_export_clean_layout_and_shared_publish(
    tmp_path: Path,
    make_mp4,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = make_mp4("layout.mp4", seconds=1.0)
    work, _plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "layout_out"
    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "sharedcache")
    )
    monkeypatch.setattr(
        mcp_server, "_verify_passed", lambda _plan: True
    )
    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
    )
    assert payload["ok"] is True
    root_files = {
        path.name
        for path in output.iterdir()
        if path.is_file()
    }
    assert root_files
    assert all(name.endswith(".kdenlive") for name in root_files)
    job_path = Path(str(payload["job_state_path"]))
    assert job_path.parent.name == "state"
    assert job_path.parent.parent.name == "_dados"
    assert Path(str(payload["edited_script_path"])).parent.name == (
        "relatorios"
    )
    assert payload["shared_cache"]["published"] is True  # type: ignore[index]

    status = mcp_server._reuse_or_status_impl(
        str(source),
        output_dir=str(tmp_path / "dark_channel_out"),
        channel_profile="dark_channel",
        aggressiveness="balanced",
    )
    assert status["hit"] is True
    cloned_job = read_json_model(
        Path(str(status["job_state_path"])), JobState
    )
    assert cloned_job.hide_v1 is True
    assert cloned_job.layout_version == 2


def test_export_preview_via_melt_real(tmp_path: Path, make_mp4) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the preview-via-melt test"
        )
    source = make_mp4("preview_melt.mp4", seconds=1.5)
    work, plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "preview_melt_out"

    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["preview"],
        False,
    )

    assert payload["ok"] is True, payload["outputs"]
    preview = payload["outputs"][0]
    assert preview["target"] == "preview"
    assert Path(str(preview["path"])).is_file()
    assert Path(str(preview["project_path"])).is_file()
    probe = media.probe_media(Path(str(preview["path"])))
    assert abs(probe.duration_sec - plan.edited_duration_sec) <= 0.20


def test_export_kdenlive_and_preview_share_one_project(
    tmp_path: Path,
    make_mp4,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the shared-project preview test"
        )
    source = make_mp4("shared_project.mp4", seconds=1.5)
    work, _plan, _clips = _build_real_work(tmp_path, source)
    output = tmp_path / "shared_project_out"

    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive", "preview"],
        False,
    )

    assert payload["ok"] is True, payload["outputs"]
    by_target = {item["target"]: item for item in payload["outputs"]}
    assert Path(str(by_target["preview"]["path"])).is_file()
    assert Path(str(by_target["preview"]["project_path"])).resolve() == Path(
        str(by_target["kdenlive"]["path"])
    ).resolve()


def test_export_publishes_aligned_words_and_base_meta(
    tmp_path: Path,
    make_mp4,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared")
    )
    source = make_mp4("publish_meta.mp4", seconds=1.5)
    work, plan, _clips = _build_real_work(tmp_path, source)
    (work / "aligned_words.json").write_text(
        json.dumps({"words": []}), encoding="utf-8"
    )
    (work / "scene_map.json").write_text(
        json.dumps({"segments": []}), encoding="utf-8"
    )
    output = tmp_path / "publish_out"

    payload = mcp_server._export_impl(
        str(work),
        str(output),
        ["kdenlive"],
        False,
        text_corrections={"Semaltman": "Sam Altman"},
    )

    assert payload["ok"] is True, payload["outputs"]
    assert payload["shared_cache"]["published"] is True  # type: ignore[index]
    base_export = Path(
        str(payload["shared_cache"]["base_export"])  # type: ignore[index]
    )
    assert (base_export / "aligned_words.json").is_file()
    assert (base_export / "scene_map.json").is_file()
    meta = json.loads(
        (base_export / "base_meta.json").read_text(encoding="utf-8")
    )
    assert meta["text_corrections"] == {"Semaltman": "Sam Altman"}

    job = read_json_model(Path(str(payload["job_state_path"])), JobState)
    assert job.project_dir == str(output.resolve())
    assert job.kdenlive_path == str(
        (output / "publish_meta_final.kdenlive").resolve()
    )
    assert Path(str(payload["job_state_path"])).name == (
        "publish_meta_job_state.json"
    )
    root_files = {
        path.name for path in output.iterdir() if path.is_file()
    }
    assert root_files == {"publish_meta_final.kdenlive"}


def test_reuse_or_status_autoselects_verified_base(
    tmp_path: Path,
    make_mp4,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared")
    )
    source = make_mp4("reuse_auto.mp4", seconds=1.5)
    work, _plan, _clips = _build_real_work(tmp_path, source)
    monkeypatch.setattr(mcp_server, "_verify_passed", lambda _plan: True)
    output = tmp_path / "reuse_auto_out"
    exported = mcp_server._export_impl(
        str(work), str(output), ["kdenlive"], False
    )
    assert exported["shared_cache"]["published"] is True  # type: ignore[index]

    status = mcp_server._reuse_or_status_impl(str(source))

    assert status["hit"] is True
    assert status["available_bases"]
    assert all(
        entry["verify_passed"] is True
        for entry in status["available_bases"]  # type: ignore[index]
    )
