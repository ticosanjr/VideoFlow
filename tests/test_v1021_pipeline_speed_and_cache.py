"""Fase 3 (v1.0.21): fast-seek, caches compartilhados e QA de Shorts."""

from __future__ import annotations

import json
import math
import os
import struct
import sys
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from vf_audio import dialogue as dialogue_module
from vf_audio import providers as providers_module
from vf_broll import pipeline as broll_pipeline
from vf_broll.models import BrollPlacement

from vf_core.contracts import (
    EditedTranscript,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def _make_video(
    path: Path,
    *,
    seconds: float = 1.0,
    color: str = "blue",
    with_audio: bool = False,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args: list[str] = [find_ffmpeg(), "-y"]
    args += [
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=320x180:d={seconds}:r=30",
    ]
    if with_audio:
        args += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
        ]
    args += [
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    run_ffmpeg_safe(args, timeout=120.0, stage="v1021_speed_test_video")
    return path


def _make_tone_wav(path: Path, *, seconds: float = 0.4) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 48000
    frames = int(round(seconds * rate))
    pcm = bytearray()
    for index in range(frames):
        value = int(9000 * math.sin(2.0 * math.pi * 440.0 * index / rate))
        pcm.extend(struct.pack("<hh", value, value))
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(bytes(pcm))
    return path


def test_qa_sheet_and_thumbnails_ffmpeg_fast_seek_ss_before_i(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import qa_sheet as qa_module

    commands: list[list[str]] = []

    def fake_run(argv, **_kwargs):
        command = [str(part) for part in argv]
        commands.append(command)
        dest = Path(command[-1])
        dest.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 36), (30, 120, 200)).save(dest)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(qa_module, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    monkeypatch.setattr(qa_module, "run_ffmpeg_safe", fake_run)

    source_mkv = tmp_path / "fallback.mkv"
    source_mkv.write_bytes(b"mkv")
    assert qa_module._extract_frame_from_mkv(
        source_mkv,
        tmp_path / "frame.png",
        frame=30,
        fps=30.0,
        timeout_sec=5.0,
    )
    source_mp4 = tmp_path / "source.mp4"
    source_mp4.write_bytes(b"mp4")
    assert qa_module._grab_frame_png(
        source_mp4,
        1.25,
        tmp_path / "thumb.png",
    )

    # Thumbnail fallback path also uses the FFmpeg fast-seek extractor.
    monkeypatch.setattr(
        qa_module,
        "_grab_frames_via_opencv",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        qa_module,
        "probe_media",
        lambda _path: SimpleNamespace(duration_sec=4.0),
    )
    thumbs_result = qa_module.extract_thumbnail_candidates(
        source_mp4,
        tmp_path / "thumbs",
        count=2,
    )
    assert thumbs_result["ok"] is True, thumbs_result
    assert len(commands) >= 4
    for command in commands:
        assert "-ss" in command and "-i" in command, command
        assert command.index("-ss") < command.index("-i"), command
        assert "-frames:v" in command and "1" in command, command


def test_qa_sheet_clamps_eof_timestamp_and_uses_four_workers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import qa_sheet as qa_module

    project = tmp_path / "clamp.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")

    def fake_timing(_project: Path):
        root = ET.Element("mlt")
        profile = ET.SubElement(root, "profile")
        profile.set("width", "1920")
        profile.set("height", "1080")
        profile.set("frame_rate_num", "30")
        profile.set("frame_rate_den", "1")
        return root, 30, 1, 60

    requested_frames: list[int] = []

    def fake_extract(_melt, _project, frame, dest_png, **_kwargs):
        requested_frames.append(int(frame))
        Image.new(
            "RGB",
            (64, 36),
            (40 + int(frame) % 180, 90, 150),
        ).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(qa_module, "_parse_project_timing", fake_timing)
    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)

    result = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "qa_out",
        timestamps_sec=[0.2, 0.5, 0.8, 99.0],
        timeout_sec=0.0,
    )
    assert result["ok"] is True, result
    assert result["frames"] == [6, 15, 24, 57]
    assert all(frame <= 59 for frame in requested_frames)
    assert max(result["timestamps_sec"]) <= 1.9
    assert result["max_workers"] == max(
        1,
        min(4, os.cpu_count() or 1),
    )


def _motion_job_fixture(tmp_path: Path) -> Path:
    work = tmp_path / "motion_job"
    work.mkdir(parents=True, exist_ok=True)
    video = work / "base.mp4"
    video.write_bytes(b"fake-base-video")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
        profile=KdenliveProfile(width=320, height=180, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=180,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="v1021-motion-cache",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
        inputs=[],
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _fake_motion_probe() -> SimpleNamespace:
    return SimpleNamespace(
        duration_sec=2.0,
        total_frames=60,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        video_stream_index=0,
        audio_stream_index=-1,
        has_audio=False,
        has_video=True,
        file_size=9,
    )


def test_second_project_same_shared_cache_reuses_broll_mograph_and_audio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_mograph import pipeline as mograph_pipeline

    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_VIDEO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_SHARED_CACHE_DIR", raising=False)
    shared_cache = tmp_path / "shared_cache"

    # 1) B-roll: second project must reuse prepared_broll without re-encoding.
    base_video = _make_video(tmp_path / "base.mp4", seconds=1.0)
    clip_video = _make_video(
        tmp_path / "clip.mp4",
        seconds=0.8,
        color="green",
    )
    transcript_path = tmp_path / "transcript.json"
    write_json_atomic(
        transcript_path,
        {
            "source_video": str(base_video.resolve()),
            "width": 320,
            "height": 180,
            "fps_num": 30,
            "fps_den": 1,
            "edited_duration_sec": 1.0,
            "sentences": [
                {
                    "id": 0,
                    "edited_start_sec": 0.0,
                    "edited_end_sec": 1.0,
                    "source_start_sec": 0.0,
                    "source_end_sec": 1.0,
                    "text": "cache",
                    "words": [],
                }
            ],
        },
    )
    broll_prepare_calls: list[str] = []
    original_broll_run = broll_pipeline.run_ffmpeg_safe

    def counting_broll_run(argv, **kwargs):
        stage = str(kwargs.get("stage") or "")
        if stage.startswith("broll_prepare_"):
            broll_prepare_calls.append(stage)
        return original_broll_run(argv, **kwargs)

    monkeypatch.setattr(broll_pipeline, "run_ffmpeg_safe", counting_broll_run)
    placement = BrollPlacement(
        asset_id="clip_cache",
        local_path=str(clip_video.resolve()),
        kind="video",
        start_sec=0.0,
        end_sec=0.5,
        motion="static",
        fit_mode="cover",
    )
    for project_name in ("project_1", "project_2"):
        result = broll_pipeline.apply_broll_project(
            output_dir=tmp_path / project_name,
            video_path=base_video,
            transcript_path=transcript_path,
            placements=[placement],
            generate_review_html=False,
            defer_compile=True,
            shared_cache_dir=shared_cache,
        )
        assert result.manifest_path
    assert len(broll_prepare_calls) == 1
    assert len(list((shared_cache / "prepared_broll").glob("*.mkv"))) == 1

    # 2) MoGraph: second project must hit prepared_motion before Playwright.
    motion_job = _motion_job_fixture(tmp_path)
    render_jobs: list[int] = []

    def fake_batch(jobs, **kwargs):
        del kwargs
        render_jobs.append(len(jobs))
        probes = {}
        for job in jobs:
            job.output_webm.parent.mkdir(parents=True, exist_ok=True)
            job.output_webm.write_bytes(b"fake-alpha-webm")
            probes[str(job.asset_id)] = _fake_motion_probe()
        return probes, {}

    monkeypatch.setattr(
        mograph_pipeline,
        "render_html_alpha_webm_batch",
        fake_batch,
    )
    monkeypatch.setattr(
        mograph_pipeline,
        "probe_media",
        lambda _path: _fake_motion_probe(),
    )
    monkeypatch.setattr(
        mograph_pipeline,
        "probe_webm_has_alpha",
        lambda _path: True,
    )
    item = {
        "asset_id": "mograph_shared",
        "kind": "graphic",
        "template": "kinetic_title",
        "params": {"title": "Cache compartilhado"},
        "dock": "bottom",
        "start_sec": 0.5,
        "end_sec": 2.5,
        "enforce_reading_time": False,
    }
    first_motion = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_a",
        job_state_path=motion_job,
        items=[item],
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    second_motion = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_b",
        job_state_path=motion_job,
        items=[item],
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    assert first_motion.status == "completed"
    assert second_motion.status == "completed"
    assert render_jobs == [1]
    motion_cache_dir = shared_cache / "prepared_motion"
    assert len(list(motion_cache_dir.glob("*.webm"))) == 1
    assert len(list(motion_cache_dir.glob("*.webm.manifest.json"))) == 1
    second_manifest = json.loads(
        Path(second_motion.manifest_path).read_text(encoding="utf-8")
    )
    assert second_manifest["assets"][0]["meta"]["cached"] is True

    # 3) Audio: normalized dialogue + normalized music are not rebuilt.
    dialogue_video = _make_video(
        tmp_path / "dialogue.mp4",
        seconds=0.8,
        with_audio=True,
    )
    timeline = base_timeline_from_video(dialogue_video)
    dialogue_calls: list[str] = []
    original_dialogue_run = dialogue_module.run_ffmpeg_safe

    def counting_dialogue_run(argv, **kwargs):
        dialogue_calls.append(str(kwargs.get("stage") or ""))
        return original_dialogue_run(argv, **kwargs)

    monkeypatch.setattr(
        dialogue_module,
        "run_ffmpeg_safe",
        counting_dialogue_run,
    )
    first_dialogue = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        tmp_path / "project_1" / "dialogue.wav",
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    calls_after_first = len(dialogue_calls)
    assert calls_after_first >= 1
    second_dialogue = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        tmp_path / "project_2" / "dialogue.wav",
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    assert len(dialogue_calls) == calls_after_first
    assert second_dialogue["measured_lufs"] == first_dialogue["measured_lufs"]

    music_source = _make_tone_wav(tmp_path / "music.wav")
    normalize_calls: list[str] = []
    original_normalize = providers_module.normalize_loudness_2pass

    def counting_normalize(*args, **kwargs):
        normalize_calls.append("normalize")
        return original_normalize(*args, **kwargs)

    monkeypatch.setattr(
        providers_module,
        "normalize_loudness_2pass",
        counting_normalize,
    )
    first_music, _probe = providers_module.prepare_audio_wav(
        music_source,
        tmp_path / "project_1" / "music_prepared.wav",
        target_lufs=-16.0,
        shared_cache_dir=shared_cache,
    )
    assert len(normalize_calls) == 1
    second_music, _probe2 = providers_module.prepare_audio_wav(
        music_source,
        tmp_path / "project_2" / "music_prepared.wav",
        target_lufs=-16.0,
        shared_cache_dir=shared_cache,
    )
    assert len(normalize_calls) == 1
    assert first_music.is_file() and second_music.is_file()


def test_shorts_qa_metrics_are_written_inside_short_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import run_full_showcase as showcase_runner

    from vf_core import qa_sheet as qa_module

    showcase_out = tmp_path / "showcase_out"
    short_project = showcase_out / "shorts" / "_projects" / "short_01"
    state_dir = short_project / "_dados" / "state"
    state_dir.mkdir(parents=True)
    job_path = state_dir / "job_state.json"
    write_json_atomic(
        job_path,
        {
            "job_id": "short-01",
            "project_dir": str(short_project.resolve()),
            "layout_version": 2,
            "source_video": str((tmp_path / "source.mp4").resolve()),
            "manifests": {},
        },
    )
    target = showcase_out / "shorts" / "short_01.kdenlive"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("<mlt/>", encoding="utf-8")

    def fake_timing(_project: Path):
        root = ET.Element("mlt")
        profile = ET.SubElement(root, "profile")
        profile.set("width", "1080")
        profile.set("height", "1920")
        profile.set("frame_rate_num", "30")
        profile.set("frame_rate_den", "1")
        return root, 30, 1, 60

    def fake_extract(_melt, _project, frame, dest_png, **_kwargs):
        Image.new(
            "RGB",
            (72, 128),
            (30 + int(frame) % 180, 110, 170),
        ).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(qa_module, "_parse_project_timing", fake_timing)
    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)
    monkeypatch.setattr(showcase_runner, "find_melt", lambda: Path("/fake/melt"))

    warnings: list[str] = []
    result = showcase_runner._write_qa_artifacts(
        showcase_out=showcase_out,
        kdenlive_dir=showcase_out / "kdenlive",
        kdenlive_copies={},
        shorts_state={"short_01": str(target)},
        short_jobs={"short_01": str(job_path)},
        primary_job_path=None,
        warnings_out=warnings,
    )
    metrics_path = (
        short_project / "_dados" / "relatorios" / "qa_metrics.json"
    )
    assert result["ok"] is True, result
    assert result["shorts"]["short_01"]
    assert metrics_path.is_file()
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert "black_frames_count" in metrics
    assert not (showcase_out / "short_01").exists()
    assert not (showcase_out / "shorts" / "_dados").exists()
