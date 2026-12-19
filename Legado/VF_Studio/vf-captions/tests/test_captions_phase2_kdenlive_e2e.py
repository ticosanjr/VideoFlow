from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt, render_kdenlive_mp4

from vf_captions.ass_writer import validate_ass_file
from vf_captions.models import CaptionPlan
from vf_captions.pipeline import (
    generate_captions_project,
    render_captions_kdenlive,
)


def _make_video(
    path: Path,
    *,
    seconds: float,
    size: str,
    fps: int,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={size}:d={seconds}:r={fps}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(path),
        ],
        timeout=120.0,
        stage="captions_test_video",
    )
    return path


def _word(
    text: str,
    start: float,
    end: float,
) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
    )


def _transcript(
    video: Path,
    words: list[EditedWord],
    *,
    width: int,
    height: int,
    duration: float,
) -> EditedTranscript:
    sentence = EditedSentence(
        id=0,
        edited_start_sec=words[0].edited_start_sec,
        edited_end_sec=words[-1].edited_end_sec,
        source_start_sec=words[0].source_start_sec,
        source_end_sec=words[-1].source_end_sec,
        text=" ".join(word.word for word in words),
        words=words,
    )
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[sentence],
    )


def _base_timeline(
    video: Path,
    *,
    width: int = 1280,
    height: int = 720,
) -> BaseTimeline:
    source_in_1, source_in_2 = 15, 105
    duration = 60
    profile = KdenliveProfile(
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=180,
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=source_in_1,
            duration_frames=duration,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=source_in_2,
            duration_frames=duration,
            av_group_key="cut-2",
        ),
    ]
    return BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


def _build_2b_case(
    tmp_path: Path,
) -> tuple[Path, Path, Path, Path, Path]:
    video = _make_video(
        tmp_path / "vídeo ação 2b.mp4",
        seconds=6.0,
        size="1280x720",
        fps=30,
    )
    work = tmp_path / "work 2b"
    work.mkdir(parents=True, exist_ok=True)
    base = _base_timeline(video)
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    words = [
        _word("Primeiro", 0.2, 0.7),
        _word("teste", 1.0, 1.5),
        _word("ação", 1.5, 2.0),
        _word("rápida", 2.0, 2.5),
        _word("agora", 2.5, 3.0),
        _word("fim", 3.4, 3.8),
    ]
    transcript = _transcript(
        video,
        words,
        width=1280,
        height=720,
        duration=4.0,
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="job-2b",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return video, work, job_path, transcript_path, tmp_path / "captions out"


def _extract_rgb(
    path: Path,
    seconds: float,
    *,
    width: int,
    height: int,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(path),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
    return data.reshape(height, width, 3)


def _changed_ratio(
    first: np.ndarray,
    second: np.ndarray,
    *,
    threshold: int = 10,
) -> float:
    diff = np.abs(
        first.astype(np.int16) - second.astype(np.int16)
    ).max(axis=2)
    return float((diff > threshold).mean())


def test_generate_2b_without_mp4(
    tmp_path: Path,
) -> None:
    _video, work, job_path, _transcript_path, output = _build_2b_case(
        tmp_path
    )
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
        ranges=[{"start_sec": 1.0, "end_sec": 3.0}],
        highlight_mode="active_word",
    )
    assert not list(output.rglob("*.mp4"))
    assert Path(result.kdenlive_path).is_file()
    assert Path(result.ass_path).is_file()
    assert Path(result.srt_path).is_file()
    assert Path(result.manifest_path).is_file()
    assert Path(result.caption_plan_path).is_file()
    assert result.preset_used == "editorial_gold_media_bottom"
    assert result.dialogue_count == 4
    assert result.transcript_origin == "vf_cut"
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_clips"] == 2
    assert report["audio_clips"] == 2
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )
    assert validate_ass_file(Path(result.ass_path)) is True

    plan = read_json_model(
        Path(result.caption_plan_path),
        CaptionPlan,
    )
    assert (plan.width, plan.height) == (1280, 720)
    assert plan.dialogue_count == 4
    selected = {
        word.text for chunk in plan.chunks for word in chunk.words
    }
    assert selected == {"teste", "ação", "rápida", "agora"}

    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["cut", "captions"]
    assert job.base_timeline_path
    assert job.kdenlive_path == result.kdenlive_path
    assert job.manifests["captions"] == result.manifest_path
    original = read_json_model(work / "job_state.json", JobState)
    assert original.completed_stages == ["cut"]


@pytest.mark.integration
def test_generate_2b_render_selective_karaoke(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the karaoke render test"
        )
    _video, _work, job_path, transcript_path, output = _build_2b_case(
        tmp_path
    )
    result = generate_captions_project(
        output_dir=output,
        job_state_path=job_path,
        ranges=[{"start_sec": 1.0, "end_sec": 3.0}],
        highlight_mode="active_word",
    )
    generated_job = read_json_model(
        Path(result.job_state_path),
        JobState,
    )
    baseline_job = JobState(
        job_id="baseline",
        project_dir=str(tmp_path),
        source_video=generated_job.source_video,
        base_video="",
        base_timeline_path=generated_job.base_timeline_path,
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    baseline_job_path = tmp_path / "baseline_job.json"
    write_json_atomic(baseline_job_path, baseline_job)
    baseline_project = compile_envelope_kdenlive(
        baseline_job_path,
        tmp_path / "baseline.kdenlive",
    )
    baseline_mp4 = tmp_path / "baseline.mp4"
    caption_mp4 = tmp_path / "captions_render.mp4"
    render_kdenlive_mp4(
        baseline_project,
        baseline_mp4,
        mode="preview",
        use_nvenc=False,
    )
    render_captions_kdenlive(
        Path(result.kdenlive_path),
        caption_mp4,
        mode="preview",
        use_nvenc=False,
    )
    baseline_duration = probe_media(baseline_mp4).duration_sec
    assert abs(baseline_duration - 4.0) <= 0.20

    outside = (0.4, 3.6)
    inside = (1.5, 2.5)
    for seconds in outside:
        baseline_frame = _extract_rgb(
            baseline_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        caption_frame = _extract_rgb(
            caption_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        assert _changed_ratio(baseline_frame, caption_frame) < 0.0005
    for seconds in inside:
        baseline_frame = _extract_rgb(
            baseline_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        caption_frame = _extract_rgb(
            caption_mp4,
            seconds,
            width=1280,
            height=720,
            tmp_path=tmp_path,
        )
        assert _changed_ratio(baseline_frame, caption_frame) > 0.003

    word_one = _extract_rgb(
        caption_mp4,
        1.25,
        width=1280,
        height=720,
        tmp_path=tmp_path,
    )
    word_two = _extract_rgb(
        caption_mp4,
        2.25,
        width=1280,
        height=720,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(word_one, word_two) > 0.0005


def test_standalone_vertical_auto_preset(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "vertical.mp4",
        seconds=3.0,
        size="720x1280",
        fps=30,
    )
    words = [
        _word("Teste", 0.1, 0.6),
        _word("vertical", 0.7, 1.2),
        _word("agora", 1.3, 1.8),
    ]
    transcript = _transcript(
        video,
        words,
        width=720,
        height=1280,
        duration=3.0,
    )
    transcript_path = tmp_path / "vertical_transcript.json"
    write_json_atomic(transcript_path, transcript)
    output = tmp_path / "vertical out"
    result = generate_captions_project(
        output_dir=output,
        video_path=video,
        transcript_path=transcript_path,
        preset="auto",
    )
    assert not list(output.rglob("*.mp4"))
    # Portrait default (v1.18): grande + lower_third suffixes style.
    assert result.caption_size == "grande"
    assert result.caption_position == "lower_third"
    assert result.preset_used == "opus_punch_grande_lower_third"
    ass_text = Path(result.ass_path).read_text(encoding="utf-8")
    assert "PlayResX: 1080" in ass_text
    assert "PlayResY: 1920" in ass_text
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["video_clips"] == 1
    assert report["audio_clips"] == 1
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )

    if find_melt() is None:
        return
    rendered = render_captions_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "vertical_render.mp4",
        mode="preview",
        use_nvenc=False,
    )
    assert rendered.duration_sec >= 2.8


def test_generate_dados_sidecar_survives_tidy_and_renders(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import tidy_project_output

    _video, work, job_path, _transcript_path, _output = _build_2b_case(
        tmp_path
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"layout_version": 2}
    )
    write_json_atomic(job_path, job)
    result = generate_captions_project(
        output_dir=work,
        job_state_path=job_path,
        ranges=[{"start_sec": 1.0, "end_sec": 3.0}],
        highlight_mode="active_word",
    )
    kdenlive_path = Path(result.kdenlive_path)
    sidecar = kdenlive_path.with_name(f"{kdenlive_path.name}.ass")
    assert Path(result.ass_path).parent.name == "legendas"
    assert sidecar.is_file()
    assert sidecar.read_bytes() == Path(result.ass_path).read_bytes()
    report = validate_kdenlive_file(kdenlive_path)
    assert report["ok"] is True
    assert report["subtitle_file"] == sidecar.name

    # The stage snapshot (stages/ here, since the layout is
    # ensured after the target resolution) carries its own
    # valid .kdenlive.ass sidecar too.
    stage_files = sorted(work.rglob("*_captions.kdenlive"))
    assert len(stage_files) == 1
    stage_sidecar = stage_files[0].with_name(
        f"{stage_files[0].name}.ass"
    )
    assert stage_sidecar.is_file()
    assert stage_sidecar.read_bytes() == sidecar.read_bytes()

    tidy_project_output(work)

    assert sidecar.is_file()
    assert validate_kdenlive_file(kdenlive_path)["ok"] is True

    if find_melt() is None:
        return
    render_captions_kdenlive(
        kdenlive_path,
        tmp_path / "dados_sidecar_render.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        tmp_path / "dados_sidecar_render.mp4",
        1.5,
        width=1280,
        height=720,
        tmp_path=tmp_path,
    )
    # Solid blue background would be uniform; legend pixels break it.
    assert float(frame.std()) > 1.0
