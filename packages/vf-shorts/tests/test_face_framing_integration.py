from __future__ import annotations

import json
from pathlib import Path

import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

import vf_shorts.pipeline as pipeline_module
from vf_shorts.models import FaceTrackPoint
from vf_shorts.pipeline import (
    _closer_facepip_crop,
    _closer_split_presenter_crop,
    create_short_project,
)

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(path: Path, *, seconds: float = 12.0) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={WIDTH}x{HEIGHT}:r={FPS}:d={seconds}",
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
            str(path),
        ],
        timeout=120.0,
        stage="shorts_face_framing_video",
    )
    return path


def _transcript(video: Path) -> Path:
    sentences: list[EditedSentence] = []
    for index in range(3):
        start = index * 4.0
        end = start + 3.5
        tokens = ["fala", "do", "short", "aqui"]
        share = (end - start) / len(tokens)
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=" ".join(tokens),
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start + pos * share,
                        edited_end_sec=start + (pos + 1) * share,
                        source_start_sec=start + pos * share,
                        source_end_sec=start + (pos + 1) * share,
                    )
                    for pos, token in enumerate(tokens)
                ],
            )
        )
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=12.0,
        sentences=sentences,
    )
    path = video.with_name(video.stem + "_transcript.json")
    write_json_atomic(path, transcript)
    return path


def _job(video: Path, transcript: Path) -> Path:
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 120,
            source_in_frame=index * 120,
            duration_frames=120,
            av_group_key=f"cut-{index + 1}",
        )
        for index in range(3)
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=12.0,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=360,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = video.with_name(video.stem + "_base.json")
    write_json_atomic(base_path, base)
    job_path = video.with_name(video.stem + "_job.json")
    write_json_atomic(
        job_path,
        JobState(
            job_id="face-framing-job",
            project_dir=str(video.parent.resolve()),
            source_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            completed_stages=["cut"],
        ),
    )
    return job_path


def test_short_crop_helpers_center_face_and_keep_exact_aspect() -> None:
    crop = _closer_split_presenter_crop(
        source_width=1920,
        source_height=1080,
        target_width=1080,
        top_h=960,
        cx=0.43,
        cy=0.40,
    )
    crop_w = 1920 - crop.left - crop.right
    crop_h = 1080 - crop.top - crop.bottom
    assert (crop_w, crop_h) == (944, 840)
    assert abs(crop_w / crop_h - 1080 / 960) <= 0.02
    assert 0 <= crop.left <= 1920 - crop_w
    assert 0 <= crop.top <= 1080 - crop_h
    center_x = crop.left + crop_w / 2.0
    assert abs(center_x - 0.43 * 1920) <= 2

    pip = _closer_facepip_crop(
        1920,
        1080,
        324,
        576,
        cx=0.43,
        cy=0.38,
        bw=0.20,
        bh=0.28,
    )
    pip_w, pip_h, pip_x, pip_y = pip
    assert pip_w < 944 and pip_h < 840
    assert abs(pip_w / pip_h - 324 / 576) <= 0.02
    assert abs((pip_x + pip_w / 2.0) / 1920 - 0.43) <= 0.03
    face_top = (0.38 - 0.28 / 2.0) * 1080
    assert abs((face_top - pip_y) / pip_h - 0.18) <= 0.03


def test_full_face_stabilizes_outlier_across_clips(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "source.mp4")
    transcript = _transcript(video)
    job_path = _job(video, transcript)
    points = [
        FaceTrackPoint(time_sec=1.0, cx=0.43, cy=0.40, bw=0.20, bh=0.28),
        FaceTrackPoint(time_sec=5.0, cx=0.43, cy=0.40, bw=0.20, bh=0.28),
        FaceTrackPoint(time_sec=9.0, cx=0.76, cy=0.40, bw=0.20, bh=0.28),
    ]

    def fake_track(*_args, **_kwargs):
        return points, "haar_face", []

    monkeypatch.setattr(
        pipeline_module,
        "track_speaker_from_segments_detailed",
        fake_track,
    )
    result = create_short_project(
        output_dir=tmp_path / "out",
        start_sec=0.0,
        end_sec=12.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="face_stable",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    v1 = next(
        track
        for track in payload["tracks"]
        if track["kind"] == "video" and track["name"] == "V1"
    )
    assert len(v1["clips"]) == 3
    rects = [clip["transform_keyframes"][0] for clip in v1["clips"]]
    xs = [int(rect["x"]) for rect in rects]
    assert max(xs) - min(xs) <= 3
    for rect in rects:
        x = int(rect["x"])
        y = int(rect["y"])
        w = int(rect["width"])
        h = int(rect["height"])
        assert x <= 0 and y <= 0
        assert x + w >= 1080 and y + h >= 1920
