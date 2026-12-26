from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt

from vf_shorts import face_tracker
from vf_shorts.pipeline import create_short_project, render_short_kdenlive

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    color: str,
    seconds: float = 8.0,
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
            f"color=c={color}:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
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
            str(path),
        ],
        timeout=120.0,
        stage="shorts_e2e_video",
    )
    return path


def _make_screen_facecam_video(
    path: Path,
    *,
    facecam_x: int,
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
            "color=c=0x00FF00:s=1920x1080:d=8:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-vf",
            (f"drawbox=x={facecam_x}:y=40:w=460:h=380:color=0xFF0000:t=fill"),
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
            str(path),
        ],
        timeout=120.0,
        stage="shorts_e2e_screen_facecam",
    )
    return path


def _make_pattern_bottom_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x30C050:s=1280x720:d=8:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-vf",
            (
                "drawbox=x=120:y=80:w=220:h=180:"
                "color=0xFF3030:t=fill,"
                "drawbox=x=760:y=300:w=300:h=220:"
                "color=0xFFFF30:t=fill,"
                "drawbox=x=480:y=420:w=240:h=160:"
                "color=0xFFFFFF:t=fill"
            ),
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
            str(path),
        ],
        timeout=120.0,
        stage="shorts_bottom_pattern_video",
    )
    return path


def _make_pattern_bottom_image(path: Path) -> Path:
    image = Image.new("RGB", (800, 600), (230, 120, 20))
    draw = ImageDraw.Draw(image)
    draw.rectangle([60, 60, 260, 240], fill=(255, 240, 40))
    draw.rectangle([460, 300, 740, 540], fill=(220, 40, 160))
    draw.rectangle([500, 80, 700, 220], fill=(250, 250, 250))
    image.save(path, format="PNG")
    return path


def _transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
        )
        for index, token in enumerate(["fala", "do", "short", "agora"])
    ]
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=8.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=6.0,
                source_start_sec=2.0,
                source_end_sec=6.0,
                text="fala do short agora",
                words=words,
            )
        ],
    )


def _job(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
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
                duration_frames=240,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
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
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job = JobState(
        job_id="shorts-job",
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
    return job_path


def _write_ass(path: Path) -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "PlayResX: 720",
                "PlayResY: 1280",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Test",
                "",
                "[V4+ Styles]",
                (
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                    "Spacing, Angle, BorderStyle, Outline, Shadow, "
                    "Alignment, MarginL, MarginR, MarginV, Encoding"
                ),
                (
                    "Style: Test,Arial,52,&H00FFFFFF,&H00FFFFFF,"
                    "&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,"
                    "3,1,2,40,40,40,1"
                ),
                "",
                "[Events]",
                ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"),
                ("Dialogue: 0,0:00:00.50,0:00:02.50,Test,,0,0,0,,FALA DO SHORT"),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _extract_frame(
    path: Path,
    seconds: float,
    *,
    width: int,
    height: int,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{width}x{height}-{seconds:.2f}.rgb"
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


def _xml_property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


@pytest.mark.integration
def test_full_face_short_project_and_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_01",
        target_width=720,
        target_height=1280,
    )
    short_dir = tmp_path / "shorts out" / "short_01"
    assert Path(result.kdenlive_path).is_file()
    assert Path(result.base_timeline_path).is_file()
    assert Path(result.edited_transcript_path).is_file()
    assert Path(result.job_state_path).is_file()
    assert not list(short_dir.rglob("*.mp4"))
    assert (result.width, result.height) == (720, 1280)
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 1
    root = ET.parse(result.kdenlive_path).getroot()
    profile = root.find("profile")
    assert profile is not None
    assert profile.get("width") == "720"
    assert profile.get("height") == "1280"
    services = {
        _xml_property(item, "mlt_service") for item in root.findall(".//playlist/entry/filter")
    }
    # full_face is cover-fill qtblend (no avfilter.crop at all).
    assert "qtblend" in services
    assert "avfilter.crop" not in services

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "short_full.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    center = frame[640, 360].astype(int)
    assert center[2] > center[0] + 20


@pytest.mark.integration
def test_split_screen_short_project_and_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(tmp_path / "green.mp4", color="green")
    ass = _write_ass(tmp_path / "short.ass")
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        subtitle_ass_path=str(ass),
        track_face=False,
        split_ratio=0.5,
        short_name="short_02",
        target_width=720,
        target_height=1280,
    )
    short_dir = tmp_path / "shorts out" / "short_02"
    assert not list(short_dir.rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 2
    assert report["subtitle_file"] == (f"{Path(result.kdenlive_path).name}.ass")
    assert (
        Path(result.kdenlive_path).with_name(f"{Path(result.kdenlive_path).name}.ass")
    ).is_file()

    root = ET.parse(result.kdenlive_path).getroot()
    rects = [
        _xml_property(item, "rect")
        for item in root.findall(".//playlist/entry/filter")
        if _xml_property(item, "mlt_service") == "qtblend"
    ]
    crop_services = [
        _xml_property(item, "mlt_service") for item in root.findall(".//playlist/entry/filter")
    ]
    # V2 is a prepared 720x640 cover+Ken Burns MKV placed with a
    # static rect (no avfilter.crop on V2).
    sliced = read_json_model(Path(result.base_timeline_path), BaseTimeline)
    tracks = {track.name: track for track in sliced.tracks}
    v2_clip = tracks["V2"].clips[0]
    assert v2_clip.crop is None
    v2_rect = v2_clip.transform_keyframes[0]
    assert (v2_rect.x, v2_rect.y, v2_rect.width, v2_rect.height) == (
        0,
        640,
        720,
        640,
    )
    v2_asset = next(asset for asset in sliced.assets if asset.asset_id == v2_clip.asset_id)
    v2_path = Path(v2_asset.path)
    assert v2_path.is_file()
    assert v2_path.suffix == ".mkv"
    assert v2_path.parent == (short_dir / "_dados" / "assets" / "broll")
    assert (v2_asset.width, v2_asset.height) == (720, 640)
    v1_clip = tracks["V1"].clips[0]
    assert v1_clip.crop is not None
    v1_crop_width = WIDTH - int(v1_clip.crop.left) - int(v1_clip.crop.right)
    v1_crop_height = HEIGHT - int(v1_clip.crop.top) - int(v1_clip.crop.bottom)
    assert (v1_crop_width, v1_crop_height) == (632, 562)
    assert (v1_clip.transform_keyframes[0].x, v1_clip.transform_keyframes[0].y) == (0, 0)
    assert (v1_clip.transform_keyframes[0].width, v1_clip.transform_keyframes[0].height) == (
        720,
        640,
    )
    assert crop_services.count("avfilter.crop") == 1
    assert any(rect.split("=", 1)[-1].startswith("0 0 720 640") for rect in rects)

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "short_split.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    top_pixel = frame[100, 360].astype(int)
    bottom_pixel = frame[1100, 360].astype(int)
    assert top_pixel[2] > top_pixel[0] + 20
    assert bottom_pixel[1] > bottom_pixel[0] + 20
    # 100% fill: corners of both halves carry media, never black bars.
    top_corner = frame[10, 10].astype(int)
    bottom_corner = frame[1270, 10].astype(int)
    assert top_corner[2] > top_corner[0] + 20
    assert bottom_corner[1] > bottom_corner[0] + 20


@pytest.mark.integration
def test_split_screen_cover_kenburns_mkv_melt_pixels(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue", seconds=8.0)
    bottom_video = _make_pattern_bottom_video(tmp_path / "broll16x9.mp4")
    bottom_image = _make_pattern_bottom_image(tmp_path / "broll4x3.png")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(bottom_image), str(bottom_video)],
        track_face=False,
        short_name="cover_kb",
    )
    short_dir = tmp_path / "shorts out" / "cover_kb"
    assert not list(short_dir.rglob("*.mp4"))
    sliced = read_json_model(Path(result.base_timeline_path), BaseTimeline)
    tracks = {track.name: track for track in sliced.tracks if track.kind == "video"}
    v1_clips = tracks["V1"].clips
    v2_clips = tracks["V2"].clips
    assert len(v1_clips) == 2
    assert len(v2_clips) >= 2
    assets = {asset.asset_id: asset for asset in sliced.assets}
    v2_asset_paths: set[str] = set()
    for clip in v2_clips:
        assert clip.crop is None
        rect = clip.transform_keyframes[0]
        assert (
            rect.x,
            rect.y,
            rect.width,
            rect.height,
        ) == (0, 960, 1080, 960)
        asset = assets[clip.asset_id]
        path = Path(asset.path)
        assert path.is_file()
        assert path.suffix == ".mkv"
        assert path.parent == (short_dir / "_dados" / "assets" / "broll")
        assert (asset.width, asset.height) == (1080, 960)
        v2_asset_paths.add(str(path))
    assert len(v2_asset_paths) == 2
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 2
    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "cover_kb.mp4",
        mode="preview",
        use_nvenc=False,
    )
    image_a = _extract_frame(
        Path(rendered.output_path),
        0.2,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    image_b = _extract_frame(
        Path(rendered.output_path),
        2.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    video_a = _extract_frame(
        Path(rendered.output_path),
        4.2,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    video_b = _extract_frame(
        Path(rendered.output_path),
        5.8,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    for frame in (image_a, image_b, video_a, video_b):
        bottom = frame[960:]
        black = (bottom < 10).all(axis=2)
        assert float(black.mean()) < 0.01
        top = frame[:960].astype(int)
        blue = (top[:, :, 2] > top[:, :, 0] + 20) & (top[:, :, 2] > top[:, :, 1] + 20)
        assert float(blue.mean()) >= 0.99
    image_diff = np.abs(image_a[960:].astype(int) - image_b[960:].astype(int))
    assert float(image_diff.mean()) > 0.0
    video_diff = np.abs(video_a[960:].astype(int) - video_b[960:].astype(int))
    assert float(video_diff.mean()) > 0.0


def test_create_short_validation_errors(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    with pytest.raises(ValueError, match="invalid_short_bounds"):
        create_short_project(
            output_dir=tmp_path / "bad",
            start_sec=5.0,
            end_sec=5.0,
            job_state_path=job_path,
        )
    with pytest.raises(ValueError, match="invalid_short_bounds"):
        create_short_project(
            output_dir=tmp_path / "bad2",
            start_sec=9.0,
            end_sec=10.0,
            job_state_path=job_path,
        )
    with pytest.raises(
        FileNotFoundError,
        match="short_bottom_media_missing",
    ):
        create_short_project(
            output_dir=tmp_path / "bad3",
            start_sec=1.0,
            end_sec=5.0,
            job_state_path=job_path,
            layout="split_screen",
            bottom_media_path=str(tmp_path / "missing.mp4"),
        )
    with pytest.raises(ValueError, match="missing_short_input"):
        create_short_project(
            output_dir=tmp_path / "bad4",
            start_sec=1.0,
            end_sec=5.0,
        )


@pytest.mark.integration
def test_split_screen_bottom_video_loops_to_fill_short(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(
        tmp_path / "green.mp4",
        color="green",
        seconds=1.5,
    )
    job_path = _job(tmp_path, video)

    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        track_face=False,
        short_name="split_loop",
        target_width=720,
        target_height=1280,
    )

    from vf_core.contracts import read_json_model as _read_model

    sliced = _read_model(Path(result.base_timeline_path), BaseTimeline)
    bottom_track = next(track for track in sliced.tracks if track.name == "V2")
    assert len(bottom_track.clips) >= 2
    bottom_asset_id = bottom_track.clips[0].asset_id
    bottom_assets = [asset for asset in sliced.assets if asset.asset_id == bottom_asset_id]
    assert len(bottom_assets) == 1
    bottom_path = Path(bottom_assets[0].path)
    assert bottom_path.is_file()
    assert bottom_path.suffix == ".mkv"
    assert bottom_path.parent == (
        tmp_path / "shorts out" / "split_loop" / "_dados" / "assets" / "broll"
    )
    assert (bottom_assets[0].width, bottom_assets[0].height) == (
        720,
        640,
    )
    cursor = 0
    for clip in bottom_track.clips:
        assert clip.timeline_in_frame == cursor
        assert clip.asset_id == bottom_asset_id
        assert clip.crop is None
        cursor += clip.duration_frames
    assert cursor == 120

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "split_loop.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        3.5,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    bottom_pixel = frame[1100, 360].astype(int)
    assert bottom_pixel[1] > bottom_pixel[0] + 20
    assert bottom_pixel[1] > bottom_pixel[2] + 20


def test_split_screen_rejects_too_short_bottom_video(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    tiny = _make_video(
        tmp_path / "tiny.mp4",
        color="green",
        seconds=0.15,
    )
    job_path = _job(tmp_path, video)

    with pytest.raises(ValueError, match="short_bottom_media_too_short"):
        create_short_project(
            output_dir=tmp_path / "shorts out",
            start_sec=0.0,
            end_sec=4.0,
            job_state_path=job_path,
            layout="split_screen",
            bottom_media_path=str(tiny),
            track_face=True,
            short_name="split_tiny",
            target_width=720,
            target_height=1280,
        )


class _BrightnessCascade:
    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        if float(gray.mean()) > 128:
            return [(10, 10, 80, 80)]
        return []


def test_pipeline_face_tracking_uses_source_segments_2b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ffmpeg = find_ffmpeg()
    video = tmp_path / "bw.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"color=c=white:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_2b_video",
    )
    # Edited timeline shows white source [4,8] first, then black [0,4]:
    # sampling edited-as-source would invert both windows below.
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=120,
            duration_frames=120,
            av_group_key="cut-white",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=120,
            source_in_frame=0,
            duration_frames=120,
            av_group_key="cut-black",
        ),
    ]
    work = tmp_path / "job2b"
    work.mkdir(parents=True, exist_ok=True)
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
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
                duration_frames=240,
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
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job = JobState(
        job_id="shorts-2b",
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
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _BrightnessCascade(),
    )

    white_first = create_short_project(
        output_dir=tmp_path / "out2b",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="white_first",
        target_width=720,
        target_height=1280,
    )
    assert white_first.face_points > 0

    black_second = create_short_project(
        output_dir=tmp_path / "out2b",
        start_sec=4.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="black_second",
        target_width=720,
        target_height=1280,
    )
    assert black_second.face_points == 0


def test_short_tracking_manual_hint_and_centered_fallback(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)

    manual = create_short_project(
        output_dir=tmp_path / "manual out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        speaker_x_hint=0.62,
        short_name="short_manual",
        target_width=720,
        target_height=1280,
    )
    assert manual.tracking_method == "manual_hint"
    assert manual.speaker_cx_median == pytest.approx(0.62)
    assert manual.face_points > 0
    assert manual.warnings == []
    assert Path(manual.kdenlive_path).is_file()

    centered = create_short_project(
        output_dir=tmp_path / "centered out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_centered",
        target_width=720,
        target_height=1280,
    )
    assert centered.tracking_method == "centered_fallback"
    assert centered.speaker_cx_median == pytest.approx(0.5)
    assert "face_tracking_fallback_centered" in centered.warnings

    with pytest.raises(ValueError, match="invalid_speaker_x_hint"):
        create_short_project(
            output_dir=tmp_path / "bad hint out",
            start_sec=1.0,
            end_sec=7.0,
            job_state_path=job_path,
            speaker_x_hint=1.5,
        )

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(manual.kdenlive_path),
        tmp_path / "manual.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    center = frame[640, 360].astype(int)
    assert center[2] > center[0] + 20


@pytest.mark.integration
def test_split_screen_bottom_blur_bg_proxy(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(tmp_path / "green.mp4", color="green", seconds=2.0)
    job_path = _job(tmp_path, video)

    result = create_short_project(
        output_dir=tmp_path / "blur out",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        bottom_fit_mode="blur_bg",
        track_face=False,
        short_name="split_blur",
        target_width=720,
        target_height=1280,
    )

    from vf_core.contracts import read_json_model as _read_model

    sliced = _read_model(Path(result.base_timeline_path), BaseTimeline)
    bottom_assets = [asset for asset in sliced.assets if asset.path.endswith("_bottom_blur.mkv")]
    assert len(bottom_assets) == 1
    assert (bottom_assets[0].width, bottom_assets[0].height) == (720, 640)
    assert Path(bottom_assets[0].path).is_file()
    bottom_track = next(track for track in sliced.tracks if track.name == "V2")
    assert len(bottom_track.clips) == 1
    assert bottom_track.clips[0].duration_frames == 120
    assert bottom_track.clips[0].crop is None

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "split_blur.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        2.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    bottom_pixel = frame[1100, 360].astype(int)
    bottom_corner = frame[1270, 10].astype(int)
    assert bottom_pixel[1] > bottom_pixel[0] + 20
    assert bottom_corner[1] > bottom_corner[0] + 20


@pytest.mark.integration
def test_short_qa_sheet_generated_vertical(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)

    result = create_short_project(
        output_dir=tmp_path / "qa out",
        start_sec=1.0,
        end_sec=5.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        generate_qa_sheet=True,
        short_name="short_qa",
        target_width=720,
        target_height=1280,
    )

    assert result.segment_tracking
    assert Path(result.kdenlive_path).is_file()
    if find_melt() is None:
        assert result.qa_sheet_path == ""
        assert any(warning.startswith("qa_sheet_failed:") for warning in result.warnings)
        return
    sheet = Path(result.qa_sheet_path)
    assert sheet.is_file()
    assert sheet.name == "qa_contact_sheet.png"
    short_root = Path(result.output_dir)
    reports_dir = short_root / "_dados" / "relatorios"
    assert sheet.resolve() == (reports_dir / "qa_contact_sheet.png").resolve()
    assert (reports_dir / "qa_report.html").is_file()
    assert not (short_root / "qa_contact_sheet.png").exists()
    assert not (short_root / "qa_report.html").exists()
    root_files = {path.name for path in short_root.iterdir() if path.is_file()}
    assert root_files == {Path(result.kdenlive_path).name}
    with Image.open(sheet) as image:
        width, height = image.size
    assert height > width


def test_split_screen_bottom_media_mkv(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green_mkv = _make_video(tmp_path / "green.mkv", color="green")
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts mkv out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green_mkv),
        track_face=False,
        split_ratio=0.5,
        short_name="short_mkv",
        target_width=720,
        target_height=1280,
    )
    short_dir = tmp_path / "shorts mkv out" / "short_mkv"
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 2
    assert not list(short_dir.rglob("*.mp4"))


@pytest.mark.integration
def test_screen_speaker_split_project_and_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_speaker",
    )
    assert result.layout == "screen_speaker_split"
    assert (result.width, result.height) == (1080, 1920)
    short_dir = tmp_path / "shorts out" / "short_speaker"
    assert not list(short_dir.rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 2

    base = read_json_model(Path(result.base_timeline_path), BaseTimeline)
    tracks = {track.name: track for track in base.tracks}
    assert "V2" in tracks
    top_rect = tracks["V1"].clips[0].transform_keyframes[0]
    bottom_rect = tracks["V2"].clips[0].transform_keyframes[0]
    # V1 uses an exact 1080:960 presenter crop mapped 1:1 onto the
    # static upper-half rect.
    v1_crop = tracks["V1"].clips[0].crop
    assert v1_crop is not None
    v1_crop_width = WIDTH - int(v1_crop.left) - int(v1_crop.right)
    v1_crop_height = HEIGHT - int(v1_crop.top) - int(v1_crop.bottom)
    assert (v1_crop_width, v1_crop_height) == (632, 562)
    assert (top_rect.x, top_rect.y, top_rect.width, top_rect.height) == (0, 0, 1080, 960)
    # V2 is a pre-cut 1080x960 MKV (no avfilter.crop) placed at y=960.
    assert tracks["V2"].clips[0].crop is None
    assert (bottom_rect.x, bottom_rect.y) == (0, 960)
    assert (bottom_rect.width, bottom_rect.height) == (1080, 960)
    assert tracks["V2"].clips[0].source_in_frame == 0
    base_assets = {asset.asset_id: asset for asset in base.assets}
    v2_asset = base_assets[tracks["V2"].clips[0].asset_id]
    v2_path = Path(v2_asset.path)
    assert v2_path.is_file()
    assert v2_path.suffix == ".mkv"
    assert (v2_asset.width, v2_asset.height) == (1080, 960)
    assert v2_path.parent == (short_dir / "_dados" / "assets" / "broll")
    root = ET.parse(result.kdenlive_path).getroot()
    services = {
        _xml_property(item, "mlt_service") for item in root.findall(".//playlist/entry/filter")
    }
    assert "qtblend" in services
    assert "avfilter.crop" in services

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "short_speaker.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    top_pixel = frame[100, 540].astype(int)
    bottom_pixel = frame[1500, 540].astype(int)
    assert top_pixel[2] > top_pixel[0] + 20
    assert bottom_pixel[2] > bottom_pixel[0] + 20


def test_compute_screen_only_crop_contract() -> None:
    from vf_shorts.pipeline import _compute_screen_only_crop

    common = {
        "source_width": 1920,
        "source_height": 1080,
        "target_width": 1080,
        "bottom_h": 960,
        "cy": 0.21,
        "bw": 0.11,
        "bh": 0.17,
    }
    for cx in (0.88, 0.12, 0.50):
        crop_w, crop_h, crop_x, crop_y = _compute_screen_only_crop(cx=cx, **common)
        assert crop_w >= 2 and crop_w % 2 == 0
        assert crop_h >= 2 and crop_h % 2 == 0
        assert crop_w * 960 == crop_h * 1080
        assert crop_w <= int(1920 * 0.56)
        assert 0 <= crop_x <= 1920 - crop_w
        assert 0 <= crop_y <= 1080 - crop_h
        if cx >= 0.55:
            # Facecam on the right: crop stays on the left screen.
            assert crop_x + crop_w <= int(1920 * 0.42) + 480
        elif cx <= 0.45:
            # Facecam on the left: crop stays on the right screen.
            assert crop_x >= int((cx + 0.18) * 1920) - 1


@pytest.mark.integration
@pytest.mark.parametrize(
    ("facecam_x", "speaker_cx"),
    [(1460, 0.88), (0, 0.12)],
)
def test_screen_speaker_split_melt_pixels_no_facecam_leak(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    facecam_x: int,
    speaker_cx: float,
) -> None:
    from vf_core.validator import validate_final_project

    import vf_shorts.pipeline as pipeline_module
    from vf_shorts.models import FaceTrackPoint

    points = [
        FaceTrackPoint(
            time_sec=1.0,
            cx=speaker_cx,
            cy=0.21,
            bw=0.11,
            bh=0.17,
        ),
        FaceTrackPoint(
            time_sec=4.0,
            cx=speaker_cx,
            cy=0.21,
            bw=0.11,
            bh=0.17,
        ),
    ]

    def fake_track(*_args, **_kwargs):
        return points, "haar_face", []

    monkeypatch.setattr(
        pipeline_module,
        "track_speaker_from_segments_detailed",
        fake_track,
    )
    video = _make_screen_facecam_video(
        tmp_path / f"screen_{facecam_x}.mp4",
        facecam_x=facecam_x,
    )
    job_path = _job1080(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=True,
        short_name="short_pixels",
        target_width=1080,
        target_height=1920,
    )
    assert result.recommended_caption_size == "grande"
    assert result.recommended_caption_position == "lower_third"
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    v1_clip = tracks["V1"]["clips"][0]
    v2_clip = tracks["V2"]["clips"][0]
    v1_crop = v1_clip.get("crop")
    assert v1_crop is not None
    assert 1920 - int(v1_crop["left"]) - int(v1_crop["right"]) == 944
    assert 1080 - int(v1_crop["top"]) - int(v1_crop["bottom"]) == 840
    assert v2_clip.get("crop") is None
    top_rect = v1_clip["transform_keyframes"][0]
    assert (
        top_rect["x"],
        top_rect["y"],
        top_rect["width"],
        top_rect["height"],
    ) == (0, 0, 1080, 960)
    bottom_rect = v2_clip["transform_keyframes"][0]
    assert (
        bottom_rect["x"],
        bottom_rect["y"],
        bottom_rect["width"],
        bottom_rect["height"],
    ) == (0, 960, 1080, 960)
    assets = {asset["asset_id"]: asset for asset in payload["assets"]}
    v2_asset = assets[v2_clip["asset_id"]]
    v2_path = Path(v2_asset["path"])
    assert v2_path.is_file()
    assert (v2_asset["width"], v2_asset["height"]) == (1080, 960)
    assert v2_path.name == "short_pixels_screen_1.mkv"
    assert v2_path.parent == (
        tmp_path / "shorts out" / "short_pixels" / "_dados" / "assets" / "broll"
    )
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["ok"] is True, report
    assert report["editorial_checks"]["short_letterbox_crop_detected"] is False
    assert report["editorial_checks"]["short_double_crop_detected"] is False
    if find_melt() is None:
        pytest.skip("melt is required for the pixel proof")
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / f"pixels_{facecam_x}.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    top = frame[:960].astype(int)
    bottom = frame[960:].astype(int)
    red_top = (
        (top[:, :, 0] > 150)
        & (top[:, :, 0] > top[:, :, 1] + 40)
        & (top[:, :, 0] > top[:, :, 2] + 40)
    )
    red_bottom = (
        (bottom[:, :, 0] > 150)
        & (bottom[:, :, 0] > bottom[:, :, 1] + 40)
        & (bottom[:, :, 0] > bottom[:, :, 2] + 40)
    )
    green_bottom = (
        (bottom[:, :, 1] > 120)
        & (bottom[:, :, 1] > bottom[:, :, 0] + 40)
        & (bottom[:, :, 1] > bottom[:, :, 2] + 40)
    )
    black_top = (top[:, :, 0] < 10) & (top[:, :, 1] < 10) & (top[:, :, 2] < 10)
    assert float(red_top.mean()) >= 0.35
    assert int(black_top.sum()) == 0
    assert float(red_bottom.mean()) < 0.005
    assert float(green_bottom.mean()) >= 0.90


def test_aligned_words_propagated_to_short_job(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    job_dir = job_path.parent
    (job_dir / "aligned_words.json").write_text(
        json.dumps(
            {
                "version": "vf-cut-test",
                "entries": {
                    "clip_a": [
                        {
                            "text": "dentro",
                            "start_sample": 48000,
                            "end_sample": 96000,
                        },
                        {
                            "text": "fora",
                            "start_sample": 48000 * 20,
                            "end_sample": 48000 * 21,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=3.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_aligned",
    )
    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.cut_aligned_words_path
    propagated = Path(job.cut_aligned_words_path)
    assert propagated.is_file()
    assert propagated.parent == (tmp_path / "shorts out" / "short_aligned" / "_dados" / "state")
    payload = json.loads(propagated.read_text(encoding="utf-8"))
    texts = [item["text"] for items in payload["entries"].values() for item in items]
    assert texts == ["dentro"]

    # Source-clock samples preserved verbatim for the captions CTC
    # reuse pool (vf-captions is not a dependency of this venv).
    item = payload["entries"]["clip_a"][0]
    assert item["text"] == "dentro"
    assert item["start_sample"] == 48000
    assert item["end_sample"] == 96000


def _job_multi_cut(
    tmp_path: Path,
    video: Path,
    *,
    cuts: int,
    width: int = WIDTH,
    height: int = HEIGHT,
) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    total_frames = 240
    per = total_frames // cuts
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * per,
            source_in_frame=index * per,
            duration_frames=(per if index + 1 < cuts else total_frames - index * per),
            av_group_key=f"cut-{index + 1}",
        )
        for index in range(cuts)
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(width=width, height=height, fps_num=FPS, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=total_frames,
                width=width,
                height=height,
                fps_num=FPS,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job = JobState(
        job_id="shorts-job",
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
    return job_path


def test_screen_speaker_split_mirrors_v1_segments(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=3)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_parity",
    )
    assert result.layout == "screen_speaker_split"
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    v1_clips = tracks["V1"]["clips"]
    v2_clips = tracks["V2"]["clips"]
    assets_by_id = {asset["asset_id"]: asset for asset in payload["assets"]}
    assert len(v1_clips) == 3
    assert len(v2_clips) == 3
    for v1_clip, v2_clip in zip(v1_clips, v2_clips, strict=True):
        assert v2_clip["timeline_in_frame"] == v1_clip["timeline_in_frame"]
        assert v2_clip["source_in_frame"] == 0
        assert v2_clip["duration_frames"] == v1_clip["duration_frames"]
        v2_asset = assets_by_id[v2_clip["asset_id"]]
        assert Path(v2_asset["path"]).suffix == ".mkv"
        assert (v2_asset["width"], v2_asset["height"]) == (1080, 960)


def test_screen_speaker_split_per_segment_crops(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_shorts.pipeline as pipeline_module
    from vf_shorts.models import FaceTrackPoint

    points = [
        FaceTrackPoint(
            time_sec=1.0,
            cx=0.25,
            cy=0.4,
            bw=0.15,
            bh=0.3,
        ),
        FaceTrackPoint(
            time_sec=5.0,
            cx=0.82,
            cy=0.4,
            bw=0.15,
            bh=0.3,
        ),
    ]

    def fake_track(*_args, **_kwargs):
        return points, "haar_face", []

    monkeypatch.setattr(
        pipeline_module,
        "track_speaker_from_segments_detailed",
        fake_track,
    )
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=True,
        short_name="short_segcrop",
    )
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    v1 = next(track for track in payload["tracks"] if track["name"] == "V1")
    v2 = next(track for track in payload["tracks"] if track["name"] == "V2")
    assert len(v1["clips"]) == 2
    assert all(clip.get("crop") is not None for clip in v1["clips"])
    crop_specs = [clip["crop"] for clip in v1["clips"]]
    assert all(
        WIDTH - int(crop["left"]) - int(crop["right"]) == 632
        and HEIGHT - int(crop["top"]) - int(crop["bottom"]) == 562
        for crop in crop_specs
    )
    assert int(crop_specs[0]["left"]) == 4
    assert int(crop_specs[1]["left"]) == WIDTH - 632
    assert crop_specs[0] != crop_specs[1]
    rects = [clip["transform_keyframes"][0] for clip in v1["clips"]]
    assert all(
        (rect["x"], rect["y"], rect["width"], rect["height"]) == (0, 0, 1080, 960)
        for rect in rects
    )
    assert len(v2["clips"]) == 2
    assert all(clip.get("crop") is None for clip in v2["clips"])
    assert v2["clips"][0]["asset_id"] != v2["clips"][1]["asset_id"]
    assets = {asset["asset_id"]: asset for asset in payload["assets"]}
    v2_paths = [assets[clip["asset_id"]]["path"] for clip in v2["clips"]]
    assert len(set(v2_paths)) == 2
    assert all(str(path).endswith(".mkv") for path in v2_paths)


def _ctc_transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
            timing_source="ctc",
        )
        for index, token in enumerate(["fala", "do", "short", "agora"])
    ]
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=8.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=6.0,
                source_start_sec=2.0,
                source_end_sec=6.0,
                text="fala do short agora",
                words=words,
            )
        ],
    )


def test_create_short_reuses_scene_map_without_opencv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    import vf_shorts.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job = read_json_model(job_path, JobState)
    transcript_path = Path(job.edited_transcript_path)
    write_json_atomic(transcript_path, _ctc_transcript(video))
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                cx=0.3,
                cy=0.4,
                bw=0.2,
                bh=0.3,
                has_face=True,
            )
        ],
    )
    scene_path = tmp_path / "job" / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = job.model_copy(update={"scene_map_path": str(scene_path.resolve())})
    write_json_atomic(job_path, job)
    calls = {"count": 0}

    def counting_tracker(*_args, **_kwargs):
        calls["count"] += 1
        raise AssertionError("tracker must not run with scene_map")

    monkeypatch.setattr(
        pipeline_module,
        "track_speaker_from_segments_detailed",
        counting_tracker,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="short_scene",
    )
    assert calls["count"] == 0
    assert result.tracking_method == "scene_map"
    assert result.face_points >= 1
    assert result.upload_md_path
    upload_path = Path(result.upload_md_path)
    assert upload_path.is_file()
    assert "SHORTS_UPLOAD" not in upload_path.read_text(encoding="utf-8")
    sliced = read_json_model(Path(result.edited_transcript_path), EditedTranscript)
    sliced_words = [word for sentence in sliced.sentences for word in sentence.words]
    assert sliced_words
    assert all(w.timing_source == "ctc" for w in sliced_words)


def _png_file(path: Path, color: tuple[int, int, int]) -> Path:
    Image.new("RGB", (800, 600), color).save(path, format="PNG")
    return path


def test_faceless_broll_layout_and_requires_media(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    with pytest.raises(ValueError, match="faceless_broll_requires_media"):
        create_short_project(
            output_dir=tmp_path / "shorts out",
            start_sec=1.0,
            end_sec=6.0,
            job_state_path=job_path,
            layout="faceless_broll",
            track_face=False,
            short_name="short_dark",
        )
    imgs = [_png_file(tmp_path / f"b{i}.png", (220, 30, 30)) for i in range(2)]
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="faceless_broll",
        bottom_media_paths=[str(p) for p in imgs],
        track_face=False,
        short_name="short_dark",
    )
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    assert tracks["V1"]["clips"] == []
    assert len(tracks["V2"]["clips"]) >= 2
    assets = {asset["asset_id"]: asset for asset in payload["assets"]}
    v2_asset_paths = set()
    for clip in tracks["V2"]["clips"]:
        assert clip.get("crop") is None
        rect = clip["transform_keyframes"][0]
        assert (
            rect["x"],
            rect["y"],
            rect["width"],
            rect["height"],
        ) == (0, 0, 1080, 1920)
        asset = assets[clip["asset_id"]]
        path = Path(asset["path"])
        assert path.is_file()
        assert path.suffix == ".mkv"
        assert path.parent == (
            tmp_path / "shorts out" / "short_dark" / "_dados" / "assets" / "broll"
        )
        assert (asset["width"], asset["height"]) == (1080, 1920)
        v2_asset_paths.add(str(path))
    assert len(v2_asset_paths) == 2
    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.hide_v1 is True


def test_split_screen_rotates_multiple_brolls(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    imgs = [_png_file(tmp_path / f"s{i}.png", (200, 40, 40)) for i in range(3)]
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(p) for p in imgs],
        track_face=False,
        short_name="short_split",
    )
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    v2 = next(track for track in payload["tracks"] if track["name"] == "V2")
    asset_ids = {clip["asset_id"] for clip in v2["clips"]}
    assert len(v2["clips"]) >= 2
    assert len(asset_ids) >= 2


def test_split_screen_excessive_loop_warns_and_locks(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(tmp_path / "green.mp4", color="green", seconds=1.5)
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        track_face=False,
        short_name="loop_warn",
        target_width=720,
        target_height=1280,
    )
    assert "short_bottom_media_excessive_loop" in result.warnings
    assert result.bottom_media_repeat_factor > 3.0
    assert result.recommended_caption_size == "grande"
    assert result.recommended_caption_position == "lower_third"

    with pytest.raises(ValueError, match="short_bottom_media_loop_exceeded"):
        create_short_project(
            output_dir=tmp_path / "shorts out",
            start_sec=0.0,
            end_sec=6.0,
            job_state_path=job_path,
            layout="split_screen",
            bottom_media_path=str(green),
            track_face=False,
            max_loop_repeats=3.0,
            short_name="loop_lock",
            target_width=720,
            target_height=1280,
        )

    clips = [
        _make_video(
            tmp_path / f"clip{i}.mp4",
            color=color,
            seconds=1.5,
        )
        for i, color in enumerate(("green", "red", "blue"))
    ]
    clean = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(clip) for clip in clips],
        track_face=False,
        short_name="loop_clean",
        target_width=720,
        target_height=1280,
    )
    assert "short_bottom_media_excessive_loop" not in clean.warnings
    assert clean.bottom_media_repeat_factor <= 3.0

    speaker = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=5.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="speaker_rec",
    )
    assert speaker.recommended_caption_size == "grande"
    assert speaker.recommended_caption_position == "lower_third"


def _make_offset_subject_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1920x1080:d=8:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-filter_complex",
            "[0:v]drawbox=x=1302:y=340:w=200:h=400:color=white:t=fill[v]",
            "-map",
            "[v]",
            "-map",
            "1:a",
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
            str(path),
        ],
        timeout=120.0,
        stage="shorts_e2e_offset_subject",
    )
    return path


def test_full_face_cover_fill_centers_offset_subject(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    video = _make_offset_subject_video(tmp_path / "offset.mp4")
    # Job fixture with true 1920x1080 asset geometry (the shared
    # _job helper declares 1280x720).
    work = tmp_path / "job1080"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base1080 = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
                width=1920,
                height=1080,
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
    write_json_atomic(base_path, base1080)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job1080 = JobState(
        job_id="shorts-job-1080",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job1080)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        speaker_x_hint=0.73,
        track_face=False,
        short_name="centered_short",
        target_width=1080,
        target_height=1920,
    )
    short_dir = tmp_path / "shorts out" / "centered_short"
    root_files = sorted(path.name for path in short_dir.iterdir() if path.is_file())
    assert root_files == ["centered_short.kdenlive"]
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "3413" in raw
    _short_job = read_json_model(Path(result.job_state_path), JobState)
    assert _short_job.kdenlive_path == str(Path(result.kdenlive_path).resolve())
    assert not (tmp_path / "shorts out" / "_shared_clone").exists()
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["editorial_checks"]["short_double_crop_detected"] is False
    assert report["editorial_checks"]["short_letterbox_crop_detected"] is False
    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "centered_preview.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        3.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    mask = (frame[:, :, 0] > 200) & (frame[:, :, 1] > 200) & (frame[:, :, 2] > 200)
    columns = np.where(mask.any(axis=0))[0]
    assert columns.size > 0
    centroid_x = float(columns.mean())
    assert 540 - 110 <= centroid_x <= 540 + 110
    # Zero black bars: top/bottom rows carry the blue source.
    assert float(frame[10].mean()) > 20
    assert float(frame[1910].mean()) > 20


def test_split_screen_presenter_single_crop_no_double(
    tmp_path: Path,
) -> None:

    video = _make_offset_subject_video(tmp_path / "offset2.mp4")
    green = _make_video(tmp_path / "green.mp4", color="green", seconds=6.0)
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        speaker_x_hint=0.73,
        track_face=False,
        short_name="split_centered",
        target_width=1080,
        target_height=1920,
    )
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "3413" not in raw
    assert "avfilter.crop" in raw


def test_short_slices_parent_audio_envelope(tmp_path: Path) -> None:
    from vf_core.contracts import AudioEnvelope

    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    envelope_path = tmp_path / "job" / "edited_audio_envelope.json"
    envelope = AudioEnvelope(rms_db_10ms=[(index / 1000.0) - 40.0 for index in range(800)])
    write_json_atomic(envelope_path, envelope)
    job = read_json_model(job_path, JobState).model_copy(
        update={"audio_envelope_path": str(envelope_path)}
    )
    write_json_atomic(job_path, job)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=2.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="env_short",
        target_width=720,
        target_height=1280,
    )
    short_job = read_json_model(Path(result.job_state_path), JobState)
    assert short_job.audio_envelope_path
    sliced = read_json_model(Path(short_job.audio_envelope_path), AudioEnvelope)
    assert len(sliced.rms_db_10ms) == 400
    assert sliced.rms_db_10ms[0] == pytest.approx(-39.8)
    assert Path(short_job.audio_envelope_path).parent.name == "state"


def _job1080(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job1080"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base1080 = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
                width=1920,
                height=1080,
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
    write_json_atomic(base_path, base1080)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job1080 = JobState(
        job_id="shorts-job-1080",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job1080)
    return job_path


def test_full_face_camera_fx_zoom_no_letterbox_melt(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import StageManifest as _StageManifest
    from vf_core.envelope import compile_envelope_kdenlive

    if find_melt() is None:
        pytest.skip("melt is required for the pixel proof")
    video = _make_offset_subject_video(tmp_path / "offset_fx.mp4")
    job_path = _job1080(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts fx out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        speaker_x_hint=0.73,
        track_face=False,
        short_name="fx_short",
        target_width=1080,
        target_height=1920,
    )
    short_job_path = Path(result.job_state_path)
    short_job = read_json_model(short_job_path, JobState)
    motion = _StageManifest(
        stage="motion",
        base_video=str(video.resolve()),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 0.0,
                    "end_sec": 6.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -65,
                            "y": -115,
                            "width": 1210,
                            "height": 2150,
                        }
                    ],
                }
            ]
        },
        created_at_utc="2026-12-13T00:00:00Z",
    )
    motion_path = short_job_path.parent.parent / "manifests" / "motion.json"
    motion_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(motion_path, motion)
    updated_job = short_job.model_copy(
        update={
            "manifests": {
                **short_job.manifests,
                "motion": str(motion_path.resolve()),
            }
        }
    )
    write_json_atomic(short_job_path, updated_job)
    compile_envelope_kdenlive(short_job_path, Path(result.kdenlive_path))

    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "fx_preview.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        3.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    assert float(frame[10].mean()) > 20
    assert float(frame[1910].mean()) > 20
    mask = (frame[:, :, 0] > 200) & (frame[:, :, 1] > 200) & (frame[:, :, 2] > 200)
    columns = np.where(mask.any(axis=0))[0]
    assert columns.size > 0
    centroid_x = float(columns.mean())
    assert 540 - 120 <= centroid_x <= 540 + 120


def _job_long(tmp_path: Path, video: Path, *, seconds: float) -> Path:
    work = tmp_path / "joblong"
    work.mkdir(parents=True, exist_ok=True)
    frames = int(round(seconds * FPS))
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=seconds,
        profile=KdenliveProfile(width=WIDTH, height=HEIGHT, fps_num=FPS, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=frames,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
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
    transcript = _transcript(video).model_copy(update={"edited_duration_sec": seconds})
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="shorts-job-long",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _bottom_images(tmp_path: Path, count: int) -> list[Path]:
    paths: list[Path] = []
    colors = [
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
        (255, 255, 0),
        (255, 0, 255),
        (0, 255, 255),
        (255, 128, 0),
        (128, 0, 255),
        (0, 128, 255),
        (128, 255, 0),
    ]
    for index in range(count):
        path = tmp_path / f"bottom{index}.png"
        Image.new("RGB", (320, 180), colors[index]).save(path)
        paths.append(path)
    return paths


def test_split_screen_rotating_bottom_uses_all_media(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    video = _make_video(tmp_path / "long.mp4", color="blue", seconds=36.0)
    job_path = _job_long(tmp_path, video, seconds=36.0)
    bottoms = _bottom_images(tmp_path, 8)

    result = create_short_project(
        output_dir=tmp_path / "rot out",
        start_sec=1.0,
        end_sec=33.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(path) for path in bottoms],
        track_face=False,
        short_name="rot_short",
        target_width=720,
        target_height=1280,
    )

    assert not any(warning.startswith("short_bottom_media_unused") for warning in result.warnings)
    base_payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8"))
    bottom_assets = {
        asset["path"]
        for asset in base_payload["assets"]
        if "_bottom" in str(asset.get("path") or "")
    }
    assert len(bottom_assets) == 8
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["editorial_checks"]["short_double_crop_detected"] is False


def test_split_screen_rotating_bottom_warns_unused(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "long20.mp4", color="blue", seconds=22.0)
    job_path = _job_long(tmp_path, video, seconds=22.0)
    bottoms = _bottom_images(tmp_path, 10)

    result = create_short_project(
        output_dir=tmp_path / "rot20 out",
        start_sec=1.0,
        end_sec=21.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(path) for path in bottoms],
        track_face=False,
        short_name="rot20_short",
        target_width=720,
        target_height=1280,
    )

    assert any(warning.startswith("short_bottom_media_unused") for warning in result.warnings)


def _with_scene_map(
    job_path: Path,
    segments: list,
    video: Path,
) -> Path:
    from vf_core.scene_map import SceneMap

    scene_map = SceneMap(source_video=str(video.resolve()), segments=segments)
    scene_path = job_path.parent / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = read_json_model(job_path, JobState).model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    return job_path


def test_screen_speaker_split_only_mirrors_screen_segments(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneSegment

    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                has_face=False,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                cx=0.5,
                has_face=True,
            ),
        ],
        video,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_split_scene",
    )
    assert any(
        warning == "screen_speaker_split_adapted_non_screen_segments" for warning in result.warnings
    )
    assert result.adapted_non_screen_segments_count == 1
    assert result.pip_segments_count == 1
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    v1_clips = tracks["V1"]["clips"]
    v2_clips = tracks["V2"]["clips"]
    assert len(v1_clips) == 2
    # Only the screen segment (first half) is mirrored in V2.
    assert len(v2_clips) == 1
    assert v2_clips[0]["timeline_in_frame"] == 0
    # Screen segment uses the exact 1080:960 presenter crop on V1...
    screen_crop = v1_clips[0].get("crop")
    assert screen_crop is not None
    assert (
        WIDTH - int(screen_crop["left"]) - int(screen_crop["right"]),
        HEIGHT - int(screen_crop["top"]) - int(screen_crop["bottom"]),
    ) == (632, 562)
    closeup_rect = v1_clips[0]["transform_keyframes"][0]
    assert (
        closeup_rect["x"],
        closeup_rect["y"],
        closeup_rect["width"],
        closeup_rect["height"],
    ) == (0, 0, 1080, 960)
    assert v2_clips[0].get("crop") is None
    # ...while the full-presenter segment covers the whole frame.
    assert v1_clips[1].get("crop") is None
    rect = v1_clips[1]["transform_keyframes"][0]
    assert rect["height"] == 1920


def test_screen_speaker_split_uses_per_segment_scene_centers(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneSegment

    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                cx=0.35,
                has_face=True,
                is_screen_recording=False,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                cx=0.72,
                has_face=True,
                is_screen_recording=True,
            ),
        ],
        video,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_scene_centers",
    )
    assert any(
        warning == "screen_speaker_split_adapted_non_screen_segments"
        for warning in result.warnings
    )
    assert result.adapted_non_screen_segments_count == 1
    assert result.pip_segments_count == 1
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8-sig")
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    v1_clips = tracks["V1"]["clips"]
    v2_clips = tracks["V2"]["clips"]
    assert len(v1_clips) == 2
    assert len(v2_clips) == 1
    assert v1_clips[0].get("crop") is None
    assert v1_clips[0]["transform_keyframes"][0]["height"] == 1920
    screen_crop = v1_clips[1].get("crop")
    assert screen_crop is not None
    assert (
        WIDTH - int(screen_crop["left"]) - int(screen_crop["right"]),
        HEIGHT - int(screen_crop["top"]) - int(screen_crop["bottom"]),
    ) == (632, 562)
    assert int(screen_crop["left"]) == 606
    assert int(screen_crop["right"]) == WIDTH - 606 - 632
    assert (
        v1_clips[1]["transform_keyframes"][0]["x"],
        v1_clips[1]["transform_keyframes"][0]["y"],
        v1_clips[1]["transform_keyframes"][0]["width"],
        v1_clips[1]["transform_keyframes"][0]["height"],
    ) == (0, 0, 1080, 960)
    assert v2_clips[0].get("crop") is None


@pytest.mark.integration
def test_screen_speaker_split_fallback_pip_first_frame(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneSegment

    video = _make_screen_facecam_video(
        tmp_path / "screen_fallback.mp4",
        facecam_x=1460,
    )
    job_path = _job_multi_cut(
        tmp_path,
        video,
        cuts=2,
        width=1920,
        height=1080,
    )
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                cx=0.5,
                cy=0.5,
                has_face=False,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                cx=0.88,
                cy=0.20,
                bw=0.11,
                bh=0.16,
                has_face=True,
                in_corner=True,
                is_screen_recording=True,
            ),
        ],
        video,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_fallback",
    )
    assert "screen_speaker_split_adapted_non_screen_segments" not in result.warnings
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    assert len(tracks["V1"]["clips"]) == 2
    assert len(tracks["V2"]["clips"]) == 2
    v1_clip = tracks["V1"]["clips"][0]
    v2_clip = tracks["V2"]["clips"][0]
    v1_crop = v1_clip.get("crop")
    assert v1_crop is not None
    assert (
        1920 - int(v1_crop["left"]) - int(v1_crop["right"]),
        1080 - int(v1_crop["top"]) - int(v1_crop["bottom"]),
    ) == (944, 840)
    assert v2_clip.get("crop") is None
    top_rect = v1_clip["transform_keyframes"][0]
    assert (
        top_rect["x"],
        top_rect["y"],
        top_rect["width"],
        top_rect["height"],
    ) == (0, 0, 1080, 960)
    bottom_rect = v2_clip["transform_keyframes"][0]
    assert (
        bottom_rect["x"],
        bottom_rect["y"],
        bottom_rect["width"],
        bottom_rect["height"],
    ) == (0, 960, 1080, 960)
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    if find_melt() is None:
        pytest.skip("melt is required for the pixel proof")
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "fallback_pip.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        0.5,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    top = frame[:960].astype(int)
    bottom = frame[960:].astype(int)
    red_top = (
        (top[:, :, 0] > 150)
        & (top[:, :, 0] > top[:, :, 1] + 40)
        & (top[:, :, 0] > top[:, :, 2] + 40)
    )
    red_bottom = (
        (bottom[:, :, 0] > 150)
        & (bottom[:, :, 0] > bottom[:, :, 1] + 40)
        & (bottom[:, :, 0] > bottom[:, :, 2] + 40)
    )
    green_bottom = (
        (bottom[:, :, 1] > 120)
        & (bottom[:, :, 1] > bottom[:, :, 0] + 40)
        & (bottom[:, :, 1] > bottom[:, :, 2] + 40)
    )
    black_top = (top[:, :, 0] < 10) & (top[:, :, 1] < 10) & (top[:, :, 2] < 10)
    assert float(red_top.mean()) >= 0.35
    assert int(black_top.sum()) == 0
    assert float(red_bottom.mean()) < 0.005
    assert float(green_bottom.mean()) >= 0.90


def _write_rotated_video(path: Path) -> Path:
    import struct as _struct

    _make_video(path, color="green", seconds=4.0)
    payload = bytearray(path.read_bytes())
    tkhd_at = payload.find(b"tkhd")
    assert tkhd_at > 0
    version = payload[tkhd_at + 4]
    matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
    payload[matrix_at : matrix_at + 36] = _struct.pack(
        ">9i",
        0,
        0x00010000,
        0,
        -0x00010000,
        0,
        0,
        0,
        0,
        0x40000000,
    )
    path.write_bytes(bytes(payload))
    return path


def test_split_screen_rotated_bottom_media_autorotated(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    rotated = _write_rotated_video(tmp_path / "rodado.mp4")
    assert probe_media(rotated).rotation in (90, 270)
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(rotated),
        track_face=False,
        split_ratio=0.5,
        short_name="short_rotated",
        target_width=720,
        target_height=1280,
    )
    assert any(warning.startswith("short_bottom_media_autorotated:") for warning in result.warnings)
    short_dir = tmp_path / "shorts out" / "short_rotated"
    uprights = list(short_dir.rglob("*_upright.mkv"))
    assert len(uprights) == 1
    assert probe_media(uprights[0]).rotation == 0
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


def test_discover_job_broll_media_priority_and_existing_paths(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AssetEntry, StageManifest

    from vf_shorts.pipeline import _discover_job_broll_media

    work = tmp_path / "job"
    work.mkdir()
    meta_video = tmp_path / "meta_video.mkv"
    meta_video.write_bytes(b"meta-video")
    asset_video = tmp_path / "asset_video.mkv"
    asset_video.write_bytes(b"asset-video")
    asset_image = tmp_path / "asset_image.png"
    asset_image.write_bytes(b"asset-image")
    unapproved = tmp_path / "unapproved.mkv"
    unapproved.write_bytes(b"unapproved")
    background = tmp_path / "cover_bg.png"
    background.write_bytes(b"bg")
    missing = tmp_path / "missing.mkv"
    manifest = StageManifest(
        stage="broll",
        base_video="/tmp/base.mp4",
        assets=[
            AssetEntry(
                asset_id="img_approved",
                stage="broll",
                kind="image",
                path=str(asset_image.resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                approved=True,
            ),
            AssetEntry(
                asset_id="vid_approved",
                stage="broll",
                kind="video",
                path=str(asset_video.resolve()),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                approved=True,
            ),
            AssetEntry(
                asset_id="vid_unapproved",
                stage="broll",
                kind="video",
                path=str(unapproved.resolve()),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                approved=False,
            ),
            AssetEntry(
                asset_id="cover_bg",
                stage="broll",
                kind="image",
                path=str(background.resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                approved=True,
            ),
        ],
        created_at_utc="2026-12-17T00:00:00Z",
        meta={
            "applied_video_paths": [
                str(meta_video.resolve()),
                str(missing),
            ]
        },
    )
    manifest_path = work / "manifests" / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = JobState(
        job_id="job",
        project_dir=str(work.resolve()),
        source_video="/tmp/base.mp4",
        manifests={"broll": str(manifest_path.resolve())},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    discovered = _discover_job_broll_media(job_path, job)
    assert discovered == [
        str(meta_video.resolve()),
        str(asset_video.resolve()),
        str(asset_image.resolve()),
    ]
    limited = _discover_job_broll_media(job_path, job, max_items=2)
    assert limited == [
        str(meta_video.resolve()),
        str(asset_video.resolve()),
    ]
    manifest_no_meta = manifest.model_copy(update={"meta": {}})
    write_json_atomic(manifest_path, manifest_no_meta)
    fallback = _discover_job_broll_media(job_path, job)
    assert fallback == [
        str(asset_video.resolve()),
        str(asset_image.resolve()),
    ]


def test_split_screen_auto_loads_broll_manifest_media(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        AssetEntry,
        JobState,
        StageManifest,
        read_json_model,
        write_json_atomic,
    )

    video = _make_video(tmp_path / "base.mp4", color="blue", seconds=8.0)
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    broll_clip = _make_video(tmp_path / "broll_clip.mkv", color="green", seconds=8.0)
    manifest = StageManifest(
        stage="broll",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(broll_clip.resolve()),
                start_sec=0.0,
                end_sec=8.0,
                duration_sec=8.0,
                approved=True,
            )
        ],
        created_at_utc="2026-12-17T00:00:00Z",
        meta={"applied_video_paths": [str(broll_clip.resolve())]},
    )
    manifest_path = job_path.parent / "manifests" / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = read_json_model(job_path, JobState).model_copy(
        update={
            "manifests": {"broll": str(manifest_path.resolve())},
            "completed_stages": ["cut", "broll"],
        }
    )
    write_json_atomic(job_path, job)
    result = create_short_project(
        output_dir=tmp_path / "shorts auto",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="split_screen",
        track_face=False,
        short_name="short_auto",
    )
    assert result.layout == "split_screen"
    assert result.adapted_non_screen_segments_count == 0
    assert result.pip_segments_count == 0
    payload = json.loads(Path(result.base_timeline_path).read_text(encoding="utf-8-sig"))
    tracks = {track["name"]: track for track in payload["tracks"] if track["kind"] == "video"}
    assert tracks["V2"]["clips"]
    assets_by_id = {asset["asset_id"]: asset for asset in payload["assets"]}
    v2_assets = [assets_by_id[clip["asset_id"]] for clip in tracks["V2"]["clips"]]
    assert any(Path(asset["path"]).suffix == ".mkv" for asset in v2_assets)


def test_screen_speaker_split_without_screen_falls_back_to_parent_broll(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        AssetEntry,
        JobState,
        StageManifest,
        read_json_model,
        write_json_atomic,
    )
    from vf_core.scene_map import SceneSegment

    video = _make_video(tmp_path / "base.mp4", color="blue", seconds=8.0)
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                cx=0.5,
                cy=0.4,
                has_face=True,
                is_screen_recording=False,
            )
        ],
        video,
    )
    broll_clip = _make_video(
        tmp_path / "parent_broll.mkv",
        color="green",
        seconds=8.0,
    )
    manifest = StageManifest(
        stage="broll",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="parent_broll",
                stage="broll",
                kind="video",
                path=str(broll_clip.resolve()),
                start_sec=0.0,
                end_sec=8.0,
                duration_sec=8.0,
                approved=True,
            )
        ],
        created_at_utc="2026-12-17T00:00:00Z",
        meta={"applied_video_paths": [str(broll_clip.resolve())]},
    )
    manifest_path = job_path.parent / "manifests" / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = read_json_model(job_path, JobState).model_copy(
        update={
            "manifests": {"broll": str(manifest_path.resolve())},
            "completed_stages": ["cut", "broll"],
        }
    )
    write_json_atomic(job_path, job)
    result = create_short_project(
        output_dir=tmp_path / "shorts fallback",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_fallback_broll",
    )
    assert result.layout == "split_screen"
    assert result.effective_layout == "split_screen"
    assert (
        "screen_speaker_split_no_screen_segments_used_screen_crop"
        not in result.warnings
    )
    assert (
        "screen_speaker_split_degraded_to_split_screen"
        in result.layout_notes
    )
    short_job = read_json_model(Path(result.job_state_path), JobState)
    shorts_manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    assert shorts_manifest.meta["layout"] == "split_screen"
    assert shorts_manifest.meta["effective_layout"] == "split_screen"
    assert shorts_manifest.meta["requested_layout"] == "screen_speaker_split"
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8-sig")
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    assert tracks["V1"]["clips"]
    assert tracks["V2"]["clips"]
    assert all(clip.get("crop") is None for clip in tracks["V2"]["clips"])
    assets_by_id = {asset["asset_id"]: asset for asset in payload["assets"]}
    v2_assets = [
        assets_by_id[clip["asset_id"]]
        for clip in tracks["V2"]["clips"]
    ]
    assert v2_assets
    assert all(Path(asset["path"]).is_file() for asset in v2_assets)
    assert all("_bottom" in str(asset["asset_id"]) for asset in v2_assets)
    assert not list(
        (
            tmp_path
            / "shorts fallback"
            / "short_fallback_broll"
            / "_dados"
            / "assets"
            / "broll"
        ).glob("*_screen_*.mkv")
    )
    assert validate_kdenlive_file(Path(result.kdenlive_path))["ok"] is True


def test_screen_speaker_split_without_screen_or_broll_falls_back_to_full_face(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        JobState,
        StageManifest,
        read_json_model,
    )
    from vf_core.scene_map import SceneSegment

    video = _make_video(tmp_path / "base.mp4", color="blue", seconds=8.0)
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                cx=0.5,
                cy=0.4,
                has_face=True,
                is_screen_recording=False,
            )
        ],
        video,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts full_face fallback",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_fallback_full_face",
    )
    assert result.layout == "full_face"
    assert result.effective_layout == "full_face"
    assert (
        "screen_speaker_split_no_screen_segments_used_screen_crop"
        not in result.warnings
    )
    assert (
        "screen_speaker_split_degraded_to_full_face"
        in result.layout_notes
    )
    short_job = read_json_model(Path(result.job_state_path), JobState)
    shorts_manifest = read_json_model(
        Path(short_job.manifests["shorts"]),
        StageManifest,
    )
    assert shorts_manifest.meta["layout"] == "full_face"
    assert shorts_manifest.meta["effective_layout"] == "full_face"
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8-sig")
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    assert "V2" not in tracks
    assert tracks["V1"]["clips"]
    for clip in tracks["V1"]["clips"]:
        assert clip.get("crop") is None
        rect = clip["transform_keyframes"][0]
        assert rect["width"] >= 1080
        assert rect["height"] == 1920
    assert validate_kdenlive_file(Path(result.kdenlive_path))["ok"] is True
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "avfilter.crop" not in raw


def test_screen_speaker_split_keeps_layout_with_real_screen_or_explicit_bottom(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneSegment

    video = _make_video(tmp_path / "base.mp4", color="blue", seconds=8.0)
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                cx=0.5,
                cy=0.4,
                has_face=True,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                cx=0.5,
                cy=0.4,
                has_face=True,
                is_screen_recording=False,
            ),
        ],
        video,
    )
    real_screen = create_short_project(
        output_dir=tmp_path / "shorts real screen",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_real_screen",
    )
    assert real_screen.layout == "screen_speaker_split"
    assert real_screen.effective_layout == "screen_speaker_split"
    assert (
        "screen_speaker_split_no_screen_segments_used_screen_crop"
        not in real_screen.warnings
    )

    no_screen_job = _job_multi_cut(
        tmp_path / "explicit_bottom",
        video,
        cuts=2,
    )
    no_screen_job = _with_scene_map(
        no_screen_job,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                cx=0.5,
                has_face=True,
                is_screen_recording=False,
            )
        ],
        video,
    )
    green = _make_video(tmp_path / "explicit_bottom.mp4", color="green")
    explicit_bottom = create_short_project(
        output_dir=tmp_path / "shorts explicit bottom",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=no_screen_job,
        layout="screen_speaker_split",
        bottom_media_path=str(green),
        track_face=False,
        short_name="short_explicit_bottom",
    )
    assert explicit_bottom.layout == "screen_speaker_split"
    assert explicit_bottom.effective_layout == "screen_speaker_split"
    assert (
        "screen_speaker_split_no_screen_segments_used_screen_crop"
        not in explicit_bottom.warnings
    )


def test_v2_broll_short_clips_have_slot_ken_burns_keyframes(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "kb_base.mp4", color="blue")
    green = _make_video(tmp_path / "kb_bottom.mp4", color="green")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    result = create_short_project(
        output_dir=tmp_path / "kb_out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        track_face=False,
        short_name="kb_short",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8-sig")
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    assert tracks["V2"]["clips"]
    for clip in tracks["V2"]["clips"]:
        keyframes = clip["transform_keyframes"]
        assert len(keyframes) >= 2
        rects = {
            (
                int(item["x"]),
                int(item["y"]),
                int(item["width"]),
                int(item["height"]),
            )
            for item in keyframes
        }
        assert len(rects) >= 2
        for item in keyframes:
            x = int(item["x"])
            y = int(item["y"])
            w = int(item["width"])
            h = int(item["height"])
            assert y >= 960
            assert x <= 0
            assert x + w >= 1080
            assert y + h >= 1920
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
