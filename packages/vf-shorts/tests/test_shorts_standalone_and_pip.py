"""Phase 6 tests: standalone vertical Shorts and broll_with_face_pip."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    safe_area_for,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline, base_timeline_from_video
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import validate_kdenlive_file

from vf_shorts.pipeline import create_short_project, slice_base_timeline


def _make_video(
    path: Path,
    *,
    size: str,
    seconds: float = 3.0,
    color: str = "blue",
    audio: bool = True,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={size}:d={seconds}:r=30",
    ]
    if audio:
        command += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
        ]
    command += [
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
    ]
    if audio:
        command += ["-c:a", "aac", "-b:a", "96k"]
    command.append(str(path))
    run_ffmpeg_safe(command, timeout=120.0, stage="phase6_shorts_video")
    return path


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / len(tokens)
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, token in enumerate(tokens)
        ],
    )


def _vertical_transcript(
    video: Path,
    *,
    width: int,
    height: int,
    duration: float,
) -> Path:
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[
            _sentence(0, 0.1, 1.2, "short vertical nativo"),
            _sentence(1, 1.4, 2.8, "enquadramento preservado"),
        ],
    )
    path = video.with_name(video.stem + "_transcript.json")
    write_json_atomic(path, transcript)
    return path


def test_standalone_vertical_scales_proportionally_without_destructive_zoom(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "vertical720.mp4", size="720x1280", seconds=3.0)
    transcript = _vertical_transcript(video, width=720, height=1280, duration=3.0)
    result = create_short_project(
        output_dir=tmp_path / "out",
        start_sec=0.2,
        end_sec=2.8,
        video_path=video,
        transcript_path=transcript,
        layout="full_face",
        track_face=False,
        short_name="short_standalone",
        source_mode="standalone_vertical",
    )
    assert result.source_mode == "standalone_vertical"
    assert result.layout == "full_face"
    assert (result.width, result.height) == (1080, 1920)
    assert result.safe_area["aspect"] == "portrait_9_16"
    assert result.safe_area == safe_area_for("portrait_9_16").model_dump(mode="json")
    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.aspect_preset == "portrait_9_16"
    base = read_json_model(Path(result.base_timeline_path), BaseTimeline)
    assert (base.profile.width, base.profile.height) == (1080, 1920)
    assert base.aspect_preset == "portrait_9_16"
    assert base.safe_area == safe_area_for("portrait_9_16")
    v1 = next(track for track in base.tracks if track.name == "V1")
    assert v1.clips
    rect = v1.clips[0].transform_keyframes[0]
    assert (rect.x, rect.y) == (0, 0)
    assert (rect.width, rect.height) == (1080, 1920)
    assert v1.clips[0].crop is None
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert not list(Path(result.output_dir).rglob("*.mp4"))


def test_standalone_vertical_rejects_landscape_video(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "landscape.mp4", size="1280x720", seconds=2.0)
    transcript = _vertical_transcript(video, width=1280, height=720, duration=2.0)
    with pytest.raises(
        ValueError,
        match="standalone_vertical_requires_portrait_video",
    ):
        create_short_project(
            output_dir=tmp_path / "out",
            start_sec=0.0,
            end_sec=1.5,
            video_path=video,
            transcript_path=transcript,
            source_mode="standalone_vertical",
        )


def test_standalone_vertical_profile_supports_nonstandard_4k_resolution() -> None:
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=90,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video="/tmp/vertical4k.mp4",
        edited_duration_sec=3.0,
        profile=KdenliveProfile(width=2160, height=3840, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path="/tmp/vertical4k.mp4",
                kind="video",
                duration_frames=90,
                width=2160,
                height=3840,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    sliced = slice_base_timeline(base, 0.0, 2.0)
    assert (sliced.profile.width, sliced.profile.height) == (1080, 1920)
    assert sliced.aspect_preset == "portrait_9_16"
    assert sliced.safe_area == safe_area_for("portrait_9_16")


def test_from_long_job_reuses_transcript_aligned_words_and_forces_portrait(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "long.mp4", size="1280x720", seconds=3.0)
    transcript = _vertical_transcript(video, width=1280, height=720, duration=3.0)
    base = base_timeline_from_video(video)
    base_path = tmp_path / "long_base.json"
    write_json_atomic(base_path, base)
    aligned_path = tmp_path / "aligned_words.json"
    write_json_atomic(
        aligned_path,
        {
            "entries": {
                "words": [
                    {
                        "start_sample": 0,
                        "end_sample": 24000,
                        "word": "short",
                    },
                    {
                        "start_sample": 48000,
                        "end_sample": 72000,
                        "word": "vertical",
                    },
                ]
            }
        },
    )
    job_path = tmp_path / "long_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="long_job",
            project_dir=str(tmp_path.resolve()),
            source_video=str(video.resolve()),
            base_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            cut_aligned_words_path=str(aligned_path.resolve()),
            completed_stages=["cut"],
            layout_version=2,
            aspect_preset="landscape_16_9",
        ),
    )
    result = create_short_project(
        output_dir=tmp_path / "out",
        start_sec=0.2,
        end_sec=2.6,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_from_long",
        source_mode="from_long_job",
    )
    assert result.source_mode == "from_long_job"
    assert result.layout == "full_face"
    assert (result.width, result.height) == (1080, 1920)
    assert result.safe_area == safe_area_for("portrait_9_16").model_dump(
        mode="json"
    )
    short_job = read_json_model(Path(result.job_state_path), JobState)
    assert short_job.aspect_preset == "portrait_9_16"
    assert short_job.safe_area is not None
    assert short_job.safe_area.aspect == "portrait_9_16"
    assert short_job.edited_transcript_path != str(transcript.resolve())
    assert short_job.cut_aligned_words_path
    aligned_out = Path(short_job.cut_aligned_words_path)
    assert aligned_out.is_file()
    aligned_payload = json.loads(aligned_out.read_text(encoding="utf-8"))
    assert aligned_payload["entries"]["words"]
    sliced_base = read_json_model(Path(result.base_timeline_path), BaseTimeline)
    assert sliced_base.aspect_preset == "portrait_9_16"
    assert (sliced_base.profile.width, sliced_base.profile.height) == (1080, 1920)
    sliced_transcript = read_json_model(
        Path(result.edited_transcript_path),
        EditedTranscript,
    )
    assert (sliced_transcript.width, sliced_transcript.height) == (1080, 1920)
    assert not list(Path(result.output_dir).rglob("*.mp4"))


def test_from_long_job_missing_source_transcript_fails_closed(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "long_missing.mp4", size="1280x720", seconds=2.0)
    job_path = tmp_path / "long_missing_job.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="long_missing",
            project_dir=str(tmp_path.resolve()),
            source_video=str(video.resolve()),
            edited_transcript_path="",
            completed_stages=["cut"],
            layout_version=2,
        ),
    )
    with pytest.raises(ValueError, match="missing_source_transcript"):
        create_short_project(
            output_dir=tmp_path / "out",
            start_sec=0.0,
            end_sec=1.5,
            job_state_path=job_path,
            source_mode="from_long_job",
        )


def test_broll_with_face_pip_uses_v2_broll_and_v3_face_fallback(
    tmp_path: Path,
) -> None:
    presenter = _make_video(tmp_path / "presenter.mp4", size="720x1280", seconds=3.0)
    broll = _make_video(
        tmp_path / "broll.mp4",
        size="1280x720",
        seconds=3.0,
        color="green",
    )
    transcript = _vertical_transcript(presenter, width=720, height=1280, duration=3.0)
    result = create_short_project(
        output_dir=tmp_path / "out",
        start_sec=0.0,
        end_sec=2.8,
        video_path=presenter,
        transcript_path=transcript,
        layout="broll_with_face_pip",
        bottom_media_path=str(broll),
        track_face=False,
        short_name="short_pip",
        source_mode="standalone_vertical",
        pip_corner="top_right",
    )
    assert result.layout == "broll_with_face_pip"
    assert result.source_mode == "standalone_vertical"
    assert result.pip_segments_count >= 1
    assert "face_not_detected_center_fallback" in result.warnings
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    assert {"V1", "V2", "V3"}.issubset(tracks)
    assert tracks["V2"]["clips"]
    assert tracks["V3"]["clips"]
    rect = tracks["V3"]["clips"][0]["transform_keyframes"][0]
    assert rect["x"] >= 0 and rect["y"] >= 0
    assert rect["x"] + rect["width"] <= 1080
    assert rect["y"] + rect["height"] <= 1920
    assert rect["width"] < 1080 and rect["height"] < 1920
    assert tracks["V2"]["clips"][0]["transform_keyframes"][0]["height"] == 1920
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 3
    assert not list(Path(result.output_dir).rglob("*.mp4"))
