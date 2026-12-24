from __future__ import annotations

import hashlib
import json
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from vf_core.audio import measure_loudness
from vf_core.env import load_workspace_env
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCornersSpec,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    KdenliveVolumeKeyframe,
    compile_kdenlive_project,
    compute_kdenlive_file_hash,
    frames_to_mlt_timecode,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt, render_kdenlive_mp4
from vf_core.qa_sheet import generate_qa_contact_sheet


def _property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _write_bytes(path: Path, size: int = 32) -> Path:
    path.write_bytes(b"x" * size)
    return path


def _ass_file(path: Path, *, start: str = "0:00:03.20") -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Kdenlive Extradata]",
                "Version: 1.0",
                "",
                "[V4+ Styles]",
                (
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
                    "Angle, BorderStyle, Outline, Shadow, Alignment, "
                    "MarginL, MarginR, MarginV, Encoding"
                ),
                (
                    "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,"
                    "&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,"
                    "2,10,10,20,1"
                ),
                "",
                "[Events]",
                ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"),
                f"Dialogue: 0,{start},0:00:03.80,Default,,0,0,0,,Teste ação rápida",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _profile(width: int, height: int, fps: int) -> KdenliveProfile:
    return KdenliveProfile(
        width=width,
        height=height,
        fps_num=fps,
        fps_den=1,
        description=f"{width}x{height} test",
        profile_id=f"test_{width}x{height}_{fps}",
    )


def test_frames_to_mlt_timecode_exact() -> None:
    cases = [
        (1, 25, 1, "00:00:00.040"),
        (25, 25, 1, "00:00:01.000"),
        (1, 30, 1, "00:00:00.033"),
        (30, 30, 1, "00:00:01.000"),
        (31, 30, 1, "00:00:01.033"),
        (1, 60, 1, "00:00:00.017"),
        (60, 60, 1, "00:00:01.000"),
        (1, 30000, 1001, "00:00:00.033"),
        (30000, 30000, 1001, "00:16:41.000"),
    ]
    for frame, fps_num, fps_den, expected in cases:
        assert frames_to_mlt_timecode(frame, fps_num, fps_den) == expected
    with pytest.raises(ValueError):
        frames_to_mlt_timecode(-1, 25, 1)
    with pytest.raises(ValueError):
        frames_to_mlt_timecode(1, 0, 1)


def test_compute_kdenlive_file_hash_rules(tmp_path: Path) -> None:
    small = tmp_path / "small.bin"
    small.write_bytes(b"abc")
    assert compute_kdenlive_file_hash(small) == hashlib.md5(b"abc").hexdigest()

    big = tmp_path / "big.bin"
    big.write_bytes(b"a" * 2_100_000)
    expected = hashlib.md5(big.read_bytes()[:1_000_000] + big.read_bytes()[-1_000_000:]).hexdigest()
    assert compute_kdenlive_file_hash(big) == expected

    missing = tmp_path / "missing.bin"
    assert (
        compute_kdenlive_file_hash(missing)
        == hashlib.md5(missing.as_posix().encode("utf-8")).hexdigest()
    )


def _rich_spec(tmp_path: Path) -> tuple[KdenliveProjectSpec, Path]:
    source = _write_bytes(tmp_path / "source.mp4")
    image = _write_bytes(tmp_path / "overlay.png")
    ass = _ass_file(tmp_path / "subtitles.ass")
    profile = _profile(1920, 1080, 60)
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=1920,
                width=1920,
                height=1080,
                fps_num=60,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="overlay",
                path=str(image),
                kind="image",
                duration_frames=30,
                width=1920,
                height=1080,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=1800,
                        duration_frames=120,
                        av_group_key="group-1",
                        video_fade_in_frames=10,
                        video_fade_out_frames=10,
                        transform_keyframes=[
                            KdenliveTransformKeyframe(
                                frame_offset=0,
                                x=0,
                                y=0,
                                width=1920,
                                height=1080,
                            ),
                            KdenliveTransformKeyframe(
                                frame_offset=60,
                                x=100,
                                y=0,
                                width=1920,
                                height=1080,
                                opacity=0.8,
                            ),
                        ],
                    ),
                    KdenliveClipItem(
                        asset_id="overlay",
                        timeline_in_frame=150,
                        source_in_frame=0,
                        duration_frames=30,
                    ),
                ],
            ),
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=1800,
                        duration_frames=120,
                        av_group_key="group-1",
                        fade_in_frames=10,
                        fade_out_frames=10,
                        volume_keyframes=[
                            KdenliveVolumeKeyframe(frame_offset=0, db=0.0),
                            KdenliveVolumeKeyframe(frame_offset=60, db=-6.0),
                        ],
                    )
                ],
            ),
        ],
        subtitle_ass_path=str(ass),
    )
    return spec, ass


def test_compile_kdenlive_v11_schema_and_rules(tmp_path: Path) -> None:
    spec, ass = _rich_spec(tmp_path)
    output = tmp_path / "project.kdenlive"
    assert compile_kdenlive_project(spec, output) == output
    assert not list(tmp_path.glob(".*.tmp"))

    root = ET.parse(output).getroot()
    for entry in root.findall(".//entry"):
        assert entry.find("property[@name='kdenlive:id']") is not None
    assert root.get("version") == "7.43.0"
    assert root.get("root") == tmp_path.resolve().as_posix()
    profile = root.find("profile")
    assert profile is not None
    assert profile.get("display_aspect_num") == "16"
    assert profile.get("display_aspect_den") == "9"
    assert profile.get("frame_rate_num") == "60"

    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    assert _property(main_bin, "kdenlive:docproperties.version") == "1.1"
    assert _property(main_bin, "kdenlive:docproperties.kdenliveversion") == "26.08.2"
    sequence = next(
        tractor
        for tractor in root.findall("tractor")
        if _property(tractor, "kdenlive:producer_type") == "17"
    )
    sequence_uuid = _property(sequence, "kdenlive:uuid")
    assert sequence_uuid.startswith("{")
    assert _property(main_bin, "kdenlive:docproperties.activetimeline") == sequence_uuid
    assert _property(sequence, "kdenlive:maxduration") == "180"
    assert _property(sequence, "kdenlive:duration") == "00:00:03.000"
    assert sequence.get("out") == "00:00:02.983"

    project_tractor = next(
        tractor
        for tractor in root.findall("tractor")
        if _property(tractor, "kdenlive:projectTractor") == "1"
    )
    assert project_tractor.get("id") == "tractor_project"
    assert project_tractor.find("track") is not None

    sequence_tracks = sequence.findall("track")
    assert [track.get("producer") for track in sequence_tracks] == [
        "producer0",
        "tractor1",
        "tractor2",
    ]
    audio_tractor = root.find("tractor[@id='tractor1']")
    video_tractor = root.find("tractor[@id='tractor2']")
    assert audio_tractor is not None
    assert video_tractor is not None
    assert _property(audio_tractor, "kdenlive:audio_track") == "1"
    assert _property(video_tractor, "kdenlive:audio_track") == ""
    assert _property(audio_tractor, "kdenlive:track_name") == "A1"
    assert _property(video_tractor, "kdenlive:track_name") == "V1"
    assert [track.get("hide") for track in audio_tractor.findall("track")] == ["video", "video"]
    assert [track.get("hide") for track in video_tractor.findall("track")] == ["audio", "audio"]

    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    audio_entry = playlist0.find("entry")
    assert audio_entry is not None
    assert audio_entry.get("producer") == "chain0_t1"
    assert audio_entry.get("in") == "00:00:30.000"
    assert audio_entry.get("out") == "00:00:31.983"
    audio_filter_ids = [_property(item, "kdenlive_id") for item in audio_entry.findall("filter")]
    assert "fadein" in audio_filter_ids
    assert "fadeout" in audio_filter_ids
    assert "volume" in audio_filter_ids

    playlist2 = root.find("playlist[@id='playlist2']")
    assert playlist2 is not None
    blank = playlist2.find("blank")
    assert blank is not None
    assert blank.get("length") == "00:00:00.500"
    video_entry = playlist2.find("entry")
    assert video_entry is not None
    assert video_entry.get("producer") == "chain0_t2"
    video_filter_ids = [_property(item, "kdenlive_id") for item in video_entry.findall("filter")]
    assert "fade_from_black" in video_filter_ids
    assert "fade_to_black" in video_filter_ids
    assert "qtblend" in video_filter_ids

    transform = next(
        item
        for item in video_entry.findall("filter")
        if _property(item, "mlt_service") == "qtblend"
    )
    rect = _property(transform, "rect")
    assert "00:00:30.000=" in rect
    assert "00:00:31.000=" in rect
    assert "00:00:00.000=" not in rect

    groups_raw = _property(
        sequence,
        "kdenlive:sequenceproperties.groups",
    )
    groups = json.loads(groups_raw)
    assert groups == [
        {
            "children": [
                {"data": "0:0:-1", "leaf": "clip", "type": "Leaf"},
                {"data": "1:0:-1", "leaf": "clip", "type": "Leaf"},
            ],
            "type": "AVSplit",
        }
    ]

    sidecar = output.with_name(f"{output.name}.ass")
    assert sidecar.is_file()
    assert sidecar.read_bytes() == Path(ass).read_bytes()
    subtitle_file = sidecar.name
    assert _property(
        sequence,
        "kdenlive:sequenceproperties.subtitlesList",
    ) == json.dumps(
        [{"file": subtitle_file, "id": 0, "name": "Subtitles"}],
        ensure_ascii=False,
    )
    subtitle_filter = next(
        item
        for item in sequence.findall("filter")
        if _property(item, "mlt_service") == "avfilter.subtitles"
    )
    assert _property(subtitle_filter, "av.filename") == (sidecar.resolve().as_posix())
    assert (
        _property(
            root.find("chain[@id='chain0']"),
            "resource",
        )
        == "source.mp4"
    )

    report = validate_kdenlive_file(output)
    assert report == {
        "ok": True,
        "version": "1.1",
        "audio_tracks": 1,
        "video_tracks": 1,
        "audio_clips": 1,
        "video_clips": 2,
        "subtitle_file": subtitle_file,
        "total_frames": 180,
    }


def test_compile_vertical_profile_and_absolute_paths(
    tmp_path: Path,
) -> None:
    source = _write_bytes(tmp_path / "vertical.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1080, 1920, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=90,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
        ],
    )
    output = tmp_path / "vertical.kdenlive"
    compile_kdenlive_project(
        spec,
        output,
        use_relative_inside_root=False,
    )
    root = ET.parse(output).getroot()
    profile = root.find("profile")
    assert profile is not None
    assert profile.get("display_aspect_num") == "9"
    assert profile.get("display_aspect_den") == "16"
    chain = root.find("chain[@id='chain0']")
    assert chain is not None
    assert _property(chain, "resource") == source.resolve().as_posix()
    report = validate_kdenlive_file(output)
    assert report["audio_tracks"] == 1
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 1


def _minimal_spec(tmp_path: Path) -> KdenliveProjectSpec:
    source = _write_bytes(tmp_path / "source.mp4")
    return KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
        ],
    )


def test_track_overlap_and_invalid_subtitles(tmp_path: Path) -> None:
    source = _write_bytes(tmp_path / "source.mp4")
    overlap = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio"),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    ),
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=30,
                        source_in_frame=60,
                        duration_frames=60,
                    ),
                ],
            ),
        ],
    )
    with pytest.raises(ValueError, match="kdenlive_track_overlap"):
        compile_kdenlive_project(
            overlap,
            tmp_path / "overlap.kdenlive",
        )

    missing_ass = _minimal_spec(tmp_path)
    missing_ass.subtitle_ass_path = str(tmp_path / "missing.ass")
    with pytest.raises(ValueError, match="invalid_subtitle_ass"):
        compile_kdenlive_project(
            missing_ass,
            tmp_path / "missing_ass.kdenlive",
        )

    invalid_ass = tmp_path / "invalid.ass"
    invalid_ass.write_text("[Script Info]\n", encoding="utf-8")
    invalid_spec = _minimal_spec(tmp_path)
    invalid_spec.subtitle_ass_path = str(invalid_ass)
    with pytest.raises(ValueError, match="invalid_subtitle_ass"):
        compile_kdenlive_project(
            invalid_spec,
            tmp_path / "invalid_ass.kdenlive",
        )


def test_validation_fails_closed(tmp_path: Path) -> None:
    output = tmp_path / "valid.kdenlive"
    compile_kdenlive_project(_minimal_spec(tmp_path), output)
    root = ET.parse(output).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    version = main_bin.find("property[@name='kdenlive:docproperties.version']")
    assert version is not None
    version.text = "1.0"
    broken = tmp_path / "broken.kdenlive"
    ET.ElementTree(root).write(broken, encoding="utf-8")
    with pytest.raises(ValueError, match="docversion"):
        validate_kdenlive_file(broken)


def _make_real_mp4(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1280x720:d=4:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=4",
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
        stage="test_melt_base",
    )
    return path


def _make_png(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=1280x720",
            "-frames:v",
            "1",
            str(path),
        ],
        timeout=60.0,
        stage="test_melt_png",
    )
    return path


def _extract_rgb(path: Path, seconds: float, tmp_path: Path) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-ss",
            str(seconds),
            "-i",
            str(path),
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
    return data.reshape(720, 1280, 3)


def test_render_real_melt_with_image_and_subtitles(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the real render test"
        )
    base = _make_real_mp4(tmp_path / "base.mp4")
    image = _make_png(tmp_path / "red.png")
    ass = _ass_file(tmp_path / "e2e.ass")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(base),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="image",
                path=str(image),
                kind="image",
                duration_frames=30,
                width=1280,
                height=720,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V2",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="image",
                        timeline_in_frame=60,
                        source_in_frame=0,
                        duration_frames=30,
                    )
                ],
            ),
        ],
        subtitle_ass_path=str(ass),
    )
    project = tmp_path / "e2e.kdenlive"
    compile_kdenlive_project(spec, project)
    output = tmp_path / "e2e.mp4"
    result = render_kdenlive_mp4(
        project,
        output,
        mode="preview",
    )
    assert Path(result.output_path).is_file()
    assert abs(result.duration_sec - 4.0) <= 0.20

    blue_frame = _extract_rgb(output, 1.5, tmp_path)
    red_frame = _extract_rgb(output, 2.5, tmp_path)
    subtitle_frame = _extract_rgb(output, 3.5, tmp_path)
    red_mask = (red_frame[:, :, 0] > 150) & (red_frame[:, :, 1] < 100) & (red_frame[:, :, 2] < 100)
    assert float(red_mask.mean()) > 0.5
    assert (
        float(
            (
                (blue_frame[:, :, 0] > 150)
                & (blue_frame[:, :, 1] < 100)
                & (blue_frame[:, :, 2] < 100)
            ).mean()
        )
        < 0.1
    )
    changed = np.abs(subtitle_frame.astype(np.int16) - blue_frame.astype(np.int16)).max(axis=2) > 20
    assert float(changed.mean()) > 0.002


def _spec_with_audio_clip(
    spec: KdenliveProjectSpec,
    *,
    clip_gain_db: float,
    clear_keyframes: bool = False,
) -> KdenliveProjectSpec:
    audio_track = spec.tracks[1]
    clip = audio_track.clips[0]
    update: dict[str, object] = {"gain_db": clip_gain_db}
    if clear_keyframes:
        update["volume_keyframes"] = []
    new_clip = clip.model_copy(update=update)
    new_track = audio_track.model_copy(update={"clips": [new_clip]})
    tracks = list(spec.tracks)
    tracks[1] = new_track
    return spec.model_copy(update={"tracks": tracks})


def test_clip_gain_db_sums_into_volume_keyframes(
    tmp_path: Path,
) -> None:
    spec, _ass = _rich_spec(tmp_path)
    output = tmp_path / "clip_gain_keyframes.kdenlive"
    compile_kdenlive_project(
        _spec_with_audio_clip(spec, clip_gain_db=-6.0),
        output,
    )
    root = ET.parse(output).getroot()
    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    entry = playlist0.find("entry")
    assert entry is not None
    volume_filters = [
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "volume" and _property(item, "kdenlive_id") == "volume"
    ]
    assert len(volume_filters) == 1
    assert _property(volume_filters[0], "level") == ("00:00:30.000=-6;00:00:31.000=-12")

    tractor1 = root.find("tractor[@id='tractor1']")
    assert tractor1 is not None
    tractor_volume = [
        item
        for item in tractor1.findall("filter")
        if _property(item, "mlt_service") == "volume" and _property(item, "level") == "-6.00"
    ]
    assert tractor_volume == []


def test_clip_gain_db_without_keyframes_emits_constant_volume(
    tmp_path: Path,
) -> None:
    spec, _ass = _rich_spec(tmp_path)
    output = tmp_path / "clip_gain_constant.kdenlive"
    compile_kdenlive_project(
        _spec_with_audio_clip(
            spec,
            clip_gain_db=-3.5,
            clear_keyframes=True,
        ),
        output,
    )
    root = ET.parse(output).getroot()
    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    entry = playlist0.find("entry")
    assert entry is not None
    volume_filters = [
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "volume" and _property(item, "kdenlive_id") == "volume"
    ]
    assert len(volume_filters) == 1
    volume_filter = volume_filters[0]
    assert _property(volume_filter, "level") == "-3.50"
    assert _property(volume_filter, "window") == "75"
    assert _property(volume_filter, "max_gain") == "20dB"
    assert _property(volume_filter, "channel_mask") == "-1"


def test_gain_db_bounds_are_validated() -> None:
    with pytest.raises(ValidationError):
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=30,
            gain_db=25.0,
        )
    with pytest.raises(ValidationError):
        KdenliveTrackSpec(
            name="A1",
            kind="audio",
            gain_db=-61.0,
        )


def _gain_render_spec(
    base: Path,
    *,
    track_gain_db: float,
) -> KdenliveProjectSpec:
    return KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(base),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                gain_db=track_gain_db,
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
        ],
    )


def test_track_gain_db_attenuates_rendered_audio(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the track gain render test"
        )
    base = _make_real_mp4(tmp_path / "gain_base.mp4")

    loud_project = tmp_path / "gain_0db.kdenlive"
    compile_kdenlive_project(
        _gain_render_spec(base, track_gain_db=0.0),
        loud_project,
    )
    loud_root = ET.parse(loud_project).getroot()
    loud_tractor = loud_root.find("tractor[@id='tractor1']")
    assert loud_tractor is not None
    assert [
        item for item in loud_tractor.findall("filter") if _property(item, "level") == "-12.00"
    ] == []

    quiet_project = tmp_path / "gain_m12db.kdenlive"
    compile_kdenlive_project(
        _gain_render_spec(base, track_gain_db=-12.0),
        quiet_project,
    )
    quiet_root = ET.parse(quiet_project).getroot()
    quiet_tractor = quiet_root.find("tractor[@id='tractor1']")
    assert quiet_tractor is not None
    gain_filters = [
        item
        for item in quiet_tractor.findall("filter")
        if _property(item, "mlt_service") == "volume" and _property(item, "level") == "-12.00"
    ]
    assert len(gain_filters) == 1
    assert _property(gain_filters[0], "disable") == "0"
    assert _property(gain_filters[0], "window") == "75"
    assert _property(gain_filters[0], "max_gain") == "20dB"
    assert _property(gain_filters[0], "channel_mask") == "-1"

    loud_render = render_kdenlive_mp4(
        loud_project,
        tmp_path / "gain_0db.mp4",
        mode="preview",
        use_nvenc=False,
    )
    quiet_render = render_kdenlive_mp4(
        quiet_project,
        tmp_path / "gain_m12db.mp4",
        mode="preview",
        use_nvenc=False,
    )
    loud_lufs, _loud_tp = measure_loudness(Path(loud_render.output_path))
    quiet_lufs, _quiet_tp = measure_loudness(Path(quiet_render.output_path))
    delta_db = quiet_lufs - loud_lufs
    assert -14.0 <= delta_db <= -10.0


def _filter_map(element: ET.Element) -> dict[str, str]:
    return {prop.get("name") or "": prop.text or "" for prop in element.findall("property")}


def test_no_internal_added_on_user_filters(tmp_path: Path) -> None:
    spec, _ass = _rich_spec(tmp_path)
    audio_track = spec.tracks[1]
    gained_track = audio_track.model_copy(update={"gain_db": -12.0})
    tracks = list(spec.tracks)
    tracks[1] = gained_track
    spec = spec.model_copy(update={"tracks": tracks})
    output = tmp_path / "native.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()

    for playlist in root.findall("playlist"):
        if playlist.get("id") == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            for item in entry.findall("filter"):
                assert "internal_added" not in _filter_map(item)

    tractor1 = root.find("tractor[@id='tractor1']")
    assert tractor1 is not None
    internal = [
        item for item in tractor1.findall("filter") if "internal_added" in _filter_map(item)
    ]
    assert len(internal) == 3
    assert all(_property(item, "disable") == "1" for item in internal)
    gain_filters = [
        item for item in tractor1.findall("filter") if _property(item, "level") == "-12.00"
    ]
    assert len(gain_filters) == 1
    assert _property(gain_filters[0], "disable") == "0"
    assert _property(gain_filters[0], "max_gain") == "20dB"
    assert _property(gain_filters[0], "kdenlive:collapsed") == "0"

    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    audio_entry = playlist0.find("entry")
    assert audio_entry is not None
    by_id = {_property(item, "kdenlive_id"): item for item in audio_entry.findall("filter")}
    fadein = _filter_map(by_id["fadein"])
    assert fadein["window"] == "75"
    assert fadein["max_gain"] == "20dB"
    assert fadein["channel_mask"] == "-1"
    assert fadein["gain"] == "0"
    assert fadein["end"] == "1"
    fadeout = _filter_map(by_id["fadeout"])
    assert fadeout["gain"] == "1"
    assert fadeout["end"] == "0"
    volume = _filter_map(by_id["volume"])
    assert volume["window"] == "75"
    assert volume["max_gain"] == "20dB"
    assert volume["channel_mask"] == "-1"
    assert volume["kdenlive:collapsed"] == "0"

    playlist2 = root.find("playlist[@id='playlist2']")
    assert playlist2 is not None
    video_entry = playlist2.find("entry")
    assert video_entry is not None
    transform = next(
        item
        for item in video_entry.findall("filter")
        if _property(item, "mlt_service") == "qtblend"
    )
    assert transform.get("in") is None
    assert transform.get("out") is None
    transform_props = _filter_map(transform)
    assert transform_props["rotate_center"] == "0"
    assert transform_props["compositing"] == "0"
    assert transform_props["distort"] == "0"
    assert transform_props["kdenlive:collapsed"] == "0"
    assert "0.800000" in transform_props["rect"]
    assert "rotation" in transform_props


def test_crop_and_corners_specs_xml_and_bounds(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValidationError):
        KdenliveCropSpec(left=-1)
    with pytest.raises(ValidationError):
        KdenliveCornersSpec(
            tl_x=1.5,
            tl_y=0.0,
            tr_x=1.0,
            tr_y=0.0,
            br_x=1.0,
            br_y=1.0,
            bl_x=0.0,
            bl_y=1.0,
        )
    spec, _ass = _rich_spec(tmp_path)
    video_clip = spec.tracks[0].clips[0]
    new_clip = video_clip.model_copy(
        update={
            "crop": KdenliveCropSpec(
                left=10,
                right=20,
                top=5,
                bottom=5,
            ),
            "corners": KdenliveCornersSpec(
                tl_x=0.1,
                tl_y=0.1,
                tr_x=0.9,
                tr_y=0.1,
                br_x=0.9,
                br_y=0.9,
                bl_x=0.1,
                bl_y=0.9,
                feather=0.25,
            ),
        }
    )
    new_track = spec.tracks[0].model_copy(update={"clips": [new_clip]})
    tracks = list(spec.tracks)
    tracks[0] = new_track
    spec = spec.model_copy(update={"tracks": tracks})
    output = tmp_path / "crop_corners.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()
    playlist2 = root.find("playlist[@id='playlist2']")
    assert playlist2 is not None
    entry = playlist2.find("entry")
    assert entry is not None
    services = [_property(item, "mlt_service") for item in entry.findall("filter")]
    assert services.index("avfilter.crop") < services.index("qtblend")
    assert services.index("frei0r.c0rners") < services.index("qtblend")
    crop_filter = next(
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "avfilter.crop"
    )
    crop_props = _filter_map(crop_filter)
    assert crop_props["av.w"] == "1890"
    assert crop_props["av.h"] == "1070"
    assert crop_props["av.x"] == "10"
    assert crop_props["av.y"] == "5"
    assert "internal_added" not in crop_props
    assert crop_filter.get("in") is None
    assert crop_filter.get("out") is None
    corners_filter = next(
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "frei0r.c0rners"
    )
    corners_props = _filter_map(corners_filter)
    assert corners_props["0"] == "0.100000"
    assert corners_props["7"] == "0.900000"
    assert corners_props["8"] == "0.333333"
    assert corners_props["9"] == "0.333333"
    assert corners_props["10"] == "0"
    assert corners_props["11"] == "0.250000"


def test_load_workspace_env_searches_upward(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("VFEXISTING", "keep")
    monkeypatch.delenv("VFNEWKEY", raising=False)
    monkeypatch.delenv("VFSINGLE", raising=False)
    root = tmp_path / "workspace"
    deep = root / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (root / ".env").write_text(
        "# comment\n"
        "VFEXISTING=override\n"
        'VFNEWKEY="val ue"\n'
        "VFSINGLE='a=b'\n"
        "INVALID LINE WITHOUT EQUALS\n"
        "1BAD=nope\n",
        encoding="utf-8",
    )
    loaded = load_workspace_env(deep)
    assert "VFNEWKEY" in loaded
    assert "VFSINGLE" in loaded
    assert "VFEXISTING" not in loaded
    assert all("val ue" not in name for name in loaded)
    assert os.environ["VFNEWKEY"] == "val ue"
    assert os.environ["VFSINGLE"] == "a=b"
    assert os.environ["VFEXISTING"] == "keep"

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert load_workspace_env(empty_dir) == []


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


def _make_split_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=360x1280:d=2:r=30",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=360x1280:d=2:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-filter_complex",
            "[0:v][1:v]hstack=inputs=2[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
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
            "96k",
            str(path),
        ],
        timeout=120.0,
        stage="test_crop_split_video",
    )
    return path


def test_crop_melt_split_screen_no_leak(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the crop render test"
        )
    video = _make_split_video(tmp_path / "split.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(720, 1280, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(video),
                kind="video",
                duration_frames=60,
                width=720,
                height=1280,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                        crop=KdenliveCropSpec(left=360),
                        transform_keyframes=[
                            KdenliveTransformKeyframe(
                                frame_offset=0,
                                x=0,
                                y=0,
                                width=720,
                                height=1280,
                            )
                        ],
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "crop.kdenlive"
    compile_kdenlive_project(spec, project)
    rendered = render_kdenlive_mp4(
        project,
        tmp_path / "crop.mp4",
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
    # MLT crop keeps the remaining half at natural size inside the
    # qtblend rect: the red left half must be fully gone (no leak)
    # and the green right half is visible in the center.
    assert int(frame[:, :, 0].max()) < 20
    center_pixel = frame[640, 360].astype(int)
    assert center_pixel[1] > center_pixel[0] + 20


def test_corners_melt_25d(tmp_path: Path) -> None:
    melt = find_melt()
    if melt is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the corners render test"
        )
    query = subprocess.run(
        [str(melt), "-query", "filters"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if "frei0r.c0rners" not in (query.stdout + query.stderr):
        pytest.skip("frei0r.c0rners filter not available in this melt")
    blue = _make_real_mp4(tmp_path / "corners_blue.mp4")
    ffmpeg = find_ffmpeg()
    green = tmp_path / "corners_green.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=1280x720:d=4:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:sample_rate=48000:duration=4",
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
            "96k",
            str(green),
        ],
        timeout=120.0,
        stage="test_corners_green",
    )
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="blue",
                path=str(blue),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="green",
                path=str(green),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="blue",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="blue",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V2",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="green",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                        corners=KdenliveCornersSpec(
                            tl_x=0.25,
                            tl_y=0.25,
                            tr_x=0.75,
                            tr_y=0.25,
                            br_x=0.75,
                            br_y=0.75,
                            bl_x=0.25,
                            bl_y=0.75,
                        ),
                        transform_keyframes=[
                            KdenliveTransformKeyframe(
                                frame_offset=0,
                                x=0,
                                y=0,
                                width=1280,
                                height=720,
                            )
                        ],
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "corners.kdenlive"
    compile_kdenlive_project(spec, project)
    rendered = render_kdenlive_mp4(
        project,
        tmp_path / "corners.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(Path(rendered.output_path), 1.0, tmp_path)
    center = frame[360, 640].astype(int)
    corner = frame[10, 10].astype(int)
    assert center[1] > center[0] + 20
    assert corner[2] > corner[0] + 20
    assert corner[2] > corner[1] + 20


def test_clip_exceeds_asset_duration_fails_closed(tmp_path: Path) -> None:
    source = _write_bytes(tmp_path / "source.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
        ],
    )

    with pytest.raises(ValueError, match="clip_exceeds_asset_duration"):
        compile_kdenlive_project(spec, tmp_path / "exceeds.kdenlive")


def test_qa_sheet_real_melt_frames(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the QA sheet test"
        )
    video = _make_split_video(tmp_path / "split.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(720, 1280, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(video),
                kind="video",
                duration_frames=60,
                width=720,
                height=1280,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "qa.kdenlive"
    compile_kdenlive_project(spec, project)

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "qa_out",
        max_frames=2,
        timeout_sec=60.0,
    )

    assert result["ok"] is True, result
    assert result["frame_count"] >= 1
    assert Path(result["qa_sheet_path"]).is_file()
    assert Path(result["qa_sheet_path"]).name == "qa_contact_sheet.png"
    assert Path(result["qa_report_path"]).is_file()


def test_clip_exceeds_asset_duration_rich_message(
    tmp_path: Path,
) -> None:
    source = _write_bytes(tmp_path / "rich.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="rich_source",
                path=str(source),
                kind="video",
                duration_frames=100,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="rich_source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="rich_source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
        ],
    )
    with pytest.raises(ValueError) as exc_info:
        compile_kdenlive_project(spec, tmp_path / "rich.kdenlive")
    message = str(exc_info.value)
    assert message.startswith("clip_exceeds_asset_duration: ")
    assert "asset_id=rich_source" in message
    assert f"path={source}" in message
    assert "source_in=90" in message
    assert "duration=60" in message
    assert "asset_duration=100" in message


def test_kdenlive_guides_serialized_and_validated(
    tmp_path: Path,
) -> None:
    import json as _json
    import xml.etree.ElementTree as ET

    from vf_core.contracts import KdenliveGuide

    source = _write_bytes(tmp_path / "guides.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
        ],
        guides=[
            KdenliveGuide(pos=60, comment="Motion m1", type=2),
            KdenliveGuide(pos=0, comment="00:00 Início", type=0),
            KdenliveGuide(pos=60, comment="Motion m1", type=2),
            KdenliveGuide(pos=30, comment="B-roll b1", type=1),
        ],
    )
    project = tmp_path / "guides.kdenlive"
    compile_kdenlive_project(spec, project)
    root = ET.parse(project).getroot()
    guide_prop = root.find(".//property[@name='kdenlive:sequenceproperties.guides']")
    assert guide_prop is not None
    guides = _json.loads(guide_prop.text or "[]")
    assert guides == [
        {"pos": 0, "comment": "00:00 Início", "type": 0},
        {"pos": 30, "comment": "B-roll b1", "type": 1},
        {"pos": 60, "comment": "Motion m1", "type": 2},
    ]
    report = validate_kdenlive_file(project)
    assert report["ok"] is True


def test_fade_to_black_real_melt_last_frame(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip("melt not available")
    ffmpeg = find_ffmpeg()
    blue = _make_real_mp4(tmp_path / "blue.mp4")
    green = tmp_path / "green.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=1280x720:d=4:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(green),
        ],
        timeout=120.0,
        stage="fade_test_green",
    )
    profile = _profile(1280, 720, 30)
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(blue),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="top",
                path=str(green),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V2",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="top",
                        timeline_in_frame=30,
                        source_in_frame=0,
                        duration_frames=60,
                        video_fade_out_frames=15,
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "fade.kdenlive"
    compile_kdenlive_project(spec, project)
    output = tmp_path / "fade.mp4"
    result = render_kdenlive_mp4(project, output, mode="preview", use_nvenc=False)
    assert Path(result.output_path).is_file()
    solid = _extract_rgb(output, 1.2, tmp_path)
    last = _extract_rgb(output, 2.97, tmp_path)
    solid_center = solid[360, 640].astype(int)
    last_center = last[360, 640].astype(int)
    # Solid top clip dominates mid-window (green >> blue)...
    assert solid_center[1] > solid_center[2] + 30
    # ...and by the last faded frame V1 (blue) is back.
    assert last_center[2] > last_center[1] + 20


def test_directed_samples_motion_stable_point(tmp_path: Path) -> None:
    from vf_core.contracts import AssetEntry as _Entry
    from vf_core.contracts import StageManifest as _Manifest
    from vf_core.contracts import write_json_atomic as _write_json
    from vf_core.qa_sheet import _directed_samples

    manifest = _Manifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[
            _Entry(
                asset_id="persp01",
                stage="motion",
                kind="video",
                path="/tmp/persp.webm",
                start_sec=10.0,
                end_sec=18.0,
                duration_sec=8.0,
            )
        ],
        created_at_utc="2026-12-13T00:00:00Z",
    )
    manifest_path = tmp_path / "motion.json"
    _write_json(manifest_path, manifest)
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps({"manifests": {"motion": str(manifest_path)}}),
        encoding="utf-8",
    )

    samples = _directed_samples(job_path, total_frames=900, fps=30.0, max_frames=8)

    labels = [label for _frame, label in samples]
    assert any(label.endswith("@14.0s") for label in labels)


def test_qa_sheet_portrait_full_span_complement(tmp_path: Path) -> None:
    from vf_core.contracts import AssetEntry as _Entry
    from vf_core.contracts import StageManifest as _Manifest
    from vf_core.contracts import write_json_atomic as _write_json
    from vf_core.ffmpeg import run_ffmpeg_safe as _run
    from vf_core.qa_sheet import generate_qa_contact_sheet

    if find_melt() is None:
        pytest.skip("melt is required for the QA sheet test")
    video = tmp_path / "long_portrait.mp4"
    _run(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=720x1280:d=45:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=45",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(video),
        ],
        timeout=300.0,
        stage="qa_full_span_fixture",
    )
    clip = KdenliveClipItem(
        asset_id="base",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=1350,
    )
    spec = KdenliveProjectSpec(
        profile=_profile(720, 1280, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(video),
                kind="video",
                duration_frames=1350,
                width=720,
                height=1280,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    project = tmp_path / "long_qa.kdenlive"
    compile_kdenlive_project(spec, project)
    ass_path = tmp_path / "cap.ass"
    ass_path.write_text(
        "[Script Info]\nScriptType: v4.00+\n[V4+ Styles]\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, "
        "MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.00,0:00:02.00,Default,,0,0,0,,oi\n",
        encoding="utf-8",
    )
    manifest = _Manifest(
        stage="captions",
        base_video=str(video),
        assets=[
            _Entry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass_path),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
            )
        ],
        created_at_utc="2026-12-13T00:00:00Z",
    )
    manifest_path = tmp_path / "captions.json"
    _write_json(manifest_path, manifest)
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps({"manifests": {"captions": str(manifest_path)}}),
        encoding="utf-8",
    )

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "qa_full_out",
        max_frames=8,
        job_state_path=job_path,
    )

    assert result["ok"] is True, result
    assert result["frame_count"] >= 6
    assert max(result["timestamps_sec"]) > 30.0


def test_main_bin_native_folders_and_asset_folderids(tmp_path: Path) -> None:
    source = _write_bytes(tmp_path / "source.mp4", 31)
    music = _write_bytes(tmp_path / "music.wav", 32)
    broll_dir = tmp_path / "assets" / "broll"
    broll_dir.mkdir(parents=True)
    broll = _write_bytes(broll_dir / "clip.mp4", 33)
    motion_dir = tmp_path / "assets" / "motion"
    motion_dir.mkdir(parents=True)
    motion = _write_bytes(motion_dir / "card.webm", 34)
    generic = _write_bytes(tmp_path / "overlay.png", 35)
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=90,
            ),
            KdenliveAsset(
                asset_id="music",
                path=str(music),
                kind="audio",
                duration_frames=90,
            ),
            KdenliveAsset(
                asset_id="broll_clip",
                path=str(broll),
                kind="video",
                duration_frames=90,
            ),
            KdenliveAsset(
                asset_id="motion_clip",
                path=str(motion),
                kind="video",
                duration_frames=90,
            ),
            KdenliveAsset(
                asset_id="generic_asset",
                path=str(generic),
                kind="image",
                duration_frames=90,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="music",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V2",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="broll_clip",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V3",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="motion_clip",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V4",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="generic_asset",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
        ],
    )
    output = tmp_path / "folders.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    assert _property(main_bin, "kdenlive:folder.-1.2") == "Sequences"
    assert _property(main_bin, "kdenlive:sequenceFolder") == "2"
    expected_folders = {
        "kdenlive:folder.-1.10": "A-Roll",
        "kdenlive:folder.-1.11": "Audio",
        "kdenlive:folder.-1.12": "B-Roll",
        "kdenlive:folder.-1.13": "Motion",
    }
    for prop_name, folder_name in expected_folders.items():
        assert _property(main_bin, prop_name) == folder_name
    producers = {
        element.get("id") or "": element
        for element in root
        if element.get("id")
    }
    folder_ids: dict[str, str] = {}
    for entry in main_bin.findall("entry"):
        producer = producers.get(entry.get("producer") or "")
        if producer is None:
            continue
        resource = _property(producer, "resource")
        if not resource:
            continue
        folder_ids[Path(resource).name] = _property(producer, "kdenlive:folderid")
    assert folder_ids == {
        "source.mp4": "10",
        "music.wav": "11",
        "clip.mp4": "12",
        "card.webm": "13",
        "overlay.png": "-1",
    }
    track_tractors = [
        tractor
        for tractor in root.findall("tractor")
        if any(track.get("hide") for track in tractor.findall("track"))
    ]
    assert len(track_tractors) == 5
    assert all(_property(tractor, "kdenlive:track_name") for tractor in track_tractors)


def test_main_bin_prunes_assets_without_track_clips(tmp_path: Path) -> None:
    source = _write_bytes(tmp_path / "used.mp4")
    orphan = _write_bytes(tmp_path / "orphan.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="used",
                path=str(source),
                kind="video",
                duration_frames=90,
            ),
            KdenliveAsset(
                asset_id="orphan",
                path=str(orphan),
                kind="video",
                duration_frames=90,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="used",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(name="A1", kind="audio"),
        ],
    )
    output = tmp_path / "pruned.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    main_producers = [
        entry.get("producer") for entry in main_bin.findall("entry")
    ]
    assert len(main_producers) == 2
    timeline_ids = {
        _property(entry, "kdenlive:id")
        for playlist in root.findall("playlist")
        if playlist.get("id") != "main_bin"
        for entry in playlist.findall("entry")
    }
    for entry in main_bin.findall("entry")[1:]:
        assert _property(entry, "kdenlive:id") in timeline_ids
    orphan_ids = {
        element.get("id")
        for element in root
        if _property(element, "resource") == orphan.name
    }
    assert not (set(main_producers) & orphan_ids)
    assert "orphan.mp4" not in output.read_text(encoding="utf-8")
    for folder_prop in (
        "kdenlive:folder.-1.10",
        "kdenlive:folder.-1.11",
        "kdenlive:folder.-1.12",
        "kdenlive:folder.-1.13",
    ):
        assert main_bin.find(f"property[@name='{folder_prop}']") is None


def test_audio_fades_omit_short_and_keep_level_within_bounds(
    tmp_path: Path,
) -> None:
    source = _write_bytes(tmp_path / "audio.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=1,
                        fade_in_frames=5,
                        fade_out_frames=5,
                    ),
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=10,
                        source_in_frame=20,
                        duration_frames=30,
                        fade_in_frames=4,
                        fade_out_frames=4,
                    ),
                ],
            ),
        ],
    )
    output = tmp_path / "fades.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()

    def _tc_frames(value: str) -> int:
        hours, minutes, seconds = value.split(":")
        return int(round((int(hours) * 3600 + int(minutes) * 60 + float(seconds)) * 30))

    fade_filters: list[tuple[str, ET.Element]] = []
    for entry in root.findall(".//playlist/entry/filter"):
        service = _property(entry, "mlt_service")
        kdenlive_id = _property(entry, "kdenlive_id")
        if service == "volume" and kdenlive_id in {"fadein", "fadeout"}:
            fade_filters.append((kdenlive_id, entry))
    assert {name for name, _ in fade_filters} == {"fadein", "fadeout"}
    assert len(fade_filters) == 2
    for _name, fade_filter in fade_filters:
        start = _tc_frames(fade_filter.get("in") or "")
        end = _tc_frames(fade_filter.get("out") or "")
        assert end > start
        level = _property(fade_filter, "level")
        for part in level.split(";"):
            timestamp, _value = part.split("=", 1)
            frame = _tc_frames(timestamp)
            assert start <= frame <= end


def test_envelope_guides_do_not_duplicate_broll_at_same_pos() -> None:
    from vf_core.contracts import AssetEntry
    from vf_core.envelope import _envelope_guides

    profile = _profile(1920, 1080, 30)
    real_broll = AssetEntry(
        asset_id="broll_real",
        stage="broll",
        kind="video",
        path="/tmp/real.mp4",
        start_sec=1.0,
        end_sec=3.0,
        duration_sec=2.0,
        provider="vf_vault",
        approved=True,
        meta={"query": "cidade noturna"},
    )
    pip_broll = AssetEntry(
        asset_id="narrator_pip",
        stage="broll",
        kind="video",
        path="/tmp/source.mp4",
        start_sec=1.0,
        end_sec=3.0,
        duration_sec=2.0,
        provider="vf-core",
        z_hint=20,
        approved=True,
        meta={"narrator_pip": True, "pip": True},
    )
    guides = _envelope_guides(
        [("broll", real_broll), ("broll", pip_broll)],
        [],
        profile,
    )
    broll_guides = [
        guide for guide in guides if guide.comment.startswith("B-roll")
    ]
    assert len(broll_guides) == 1
    assert "B-roll [vf-core]" not in {
        guide.comment for guide in guides
    }


def test_camera_fx_split_interpolates_exact_clip_endpoints() -> None:
    from vf_core.envelope import _apply_v1_camera_fx

    profile = _profile(1920, 1080, 30)

    def _clip(start: int, duration: int, source: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=source,
            duration_frames=duration,
        )

    track = KdenliveTrackSpec(
        name="V1",
        kind="video",
        clips=[
            _clip(0, 10, 0),
            _clip(10, 30, 10),
            _clip(40, 30, 40),
        ],
    )
    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1920,
            "height": 1080,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 69,
            "x": 100,
            "y": 0,
            "width": 2400,
            "height": 1350,
            "opacity": 0.8,
            "rotation": 0.0,
        },
    ]
    result = _apply_v1_camera_fx(
        track,
        [
            {
                "start_sec": 0.0,
                "end_sec": 70 / 30,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    clips = sorted(result.clips, key=lambda item: item.timeline_in_frame)
    short_clip = clips[0]
    assert short_clip.duration_frames == 10
    assert short_clip.transform_keyframes == []

    for index, clip in enumerate(clips[1:]):
        assert clip.transform_keyframes
        first = clip.transform_keyframes[0]
        last = clip.transform_keyframes[-1]
        assert first.frame_offset == 0
        assert last.frame_offset == clip.duration_frames - 1
        global_start = clip.timeline_in_frame
        global_end = clip.timeline_in_frame + clip.duration_frames - 1
        expected_start = 1920 + (2400 - 1920) * (global_start / 69)
        expected_end = 1920 + (2400 - 1920) * (global_end / 69)
        assert first.width == pytest.approx(expected_start, abs=1)
        if index == len(clips) - 2:
            # Last camera-fx clip must close at the neutral clip rect.
            assert (last.x, last.y, last.width, last.height) == (
                0,
                0,
                1920,
                1080,
            )
            assert last.opacity == pytest.approx(1.0)
        else:
            assert last.width == pytest.approx(expected_end, abs=1)



def test_run_melt_oserror_removes_stderr_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import tempfile

    import vf_core.melt as melt_module
    from vf_core.ffmpeg import CoreMediaError

    created: list[Path] = []
    original_named_temp = tempfile.NamedTemporaryFile

    def _tracking_named_temp(*args: object, **kwargs: object):
        handle = original_named_temp(*args, **kwargs)
        created.append(Path(handle.name))
        return handle

    def _failing_popen(*args: object, **kwargs: object):
        raise OSError("melt binary missing")

    monkeypatch.setattr(
        melt_module.tempfile,
        "NamedTemporaryFile",
        _tracking_named_temp,
    )
    monkeypatch.setattr(melt_module.subprocess, "Popen", _failing_popen)
    with pytest.raises(CoreMediaError) as error:
        melt_module._run_melt(["melt"], cwd=tmp_path, timeout=5.0)
    assert error.value.code == "melt_start_failed"
    assert created
    assert all(not path.exists() for path in created)


def test_compile_kdenlive_project_preserves_sidecar_on_build_failure(
    tmp_path: Path,
) -> None:
    source = _write_bytes(tmp_path / "source.mp4")
    valid_ass = _ass_file(tmp_path / "new.ass")
    overlap = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio"),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    ),
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=30,
                        source_in_frame=60,
                        duration_frames=60,
                    ),
                ],
            ),
        ],
        subtitle_ass_path=str(valid_ass),
    )
    output = tmp_path / "project.kdenlive"
    sidecar = output.with_name(f"{output.name}.ass")
    sidecar.write_text("PRESERVED SIDECAR\n", encoding="utf-8")

    with pytest.raises(ValueError, match="kdenlive_track_overlap"):
        compile_kdenlive_project(overlap, output)

    assert sidecar.read_text(encoding="utf-8") == "PRESERVED SIDECAR\n"
    assert not output.exists()



def test_build_contact_sheet_writes_atomically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import Image

    from vf_core.qa_sheet import _build_contact_sheet

    frame = tmp_path / "frame.png"
    Image.new("RGB", (32, 32), "red").save(frame, format="PNG")
    output_dir = tmp_path / "out"
    replaced: list[tuple[Path, Path]] = []
    original_replace = os.replace

    def _tracking_replace(src: object, dst: object) -> None:
        replaced.append((Path(src), Path(dst)))
        original_replace(src, dst)

    monkeypatch.setattr("vf_core.qa_sheet.os.replace", _tracking_replace)
    sheet = _build_contact_sheet([(0, frame, "t=0.0s")], fps=30.0, output_dir=output_dir)

    assert sheet.is_file()
    assert any(
        src.name.startswith(".qa_contact_sheet.png.") and dst == sheet
        for src, dst in replaced
    )
    assert not list(output_dir.glob(".qa_contact_sheet.png.*"))
