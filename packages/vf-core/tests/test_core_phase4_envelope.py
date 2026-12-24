from __future__ import annotations

import json
import math
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import vf_core
from vf_core.contracts import (
    AssetEntry,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    _apply_v1_camera_fx,
    base_timeline_from_video,
    canonical_final_kdenlive_path,
    compile_envelope_kdenlive,
    strip_final_suffix,
    upsert_stage_manifest,
)
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    frames_to_mlt_timecode,
    validate_kdenlive_file,
)


def _profile() -> KdenliveProfile:
    return KdenliveProfile(
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )


def _base_timeline(tmp_path: Path) -> tuple[BaseTimeline, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-core envelope source")
    profile = _profile()
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=240,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=15,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=105,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    path = tmp_path / "base_timeline.json"
    write_json_atomic(path, timeline)
    return timeline, path


def _ass_file(tmp_path: Path) -> Path:
    path = tmp_path / "captions.ass"
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Default",
                "",
                "[Events]",
                ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"),
                "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Oi",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job_state(
    tmp_path: Path,
    *,
    base_timeline_path: Path | None,
    source_video: Path,
    manifests: dict[str, str] | None = None,
    completed: list[str] | None = None,
) -> tuple[JobState, Path]:
    job = JobState(
        job_id="job-envelope",
        project_dir=str(tmp_path),
        source_video=str(source_video),
        base_video="",
        base_timeline_path=(str(base_timeline_path) if base_timeline_path else ""),
        completed_stages=completed or ["cut"],
        manifests=manifests or {},
    )
    path = tmp_path / "job_state.json"
    write_json_atomic(path, job)
    return job, path


def _manifest(
    *,
    stage: str,
    base_video: str,
    assets: list[AssetEntry],
    meta: dict[str, object] | None = None,
) -> StageManifest:
    return StageManifest(
        stage=stage,
        base_video=base_video,
        assets=assets,
        created_at_utc="2026-12-10T00:00:00Z",
        meta=dict(meta) if meta else {},
    )


def _write_manifest(
    tmp_path: Path,
    name: str,
    manifest: StageManifest,
) -> Path:
    path = tmp_path / "manifests" / name
    write_json_atomic(path, manifest)
    return path


def _make_mp4(tmp_path: Path, name: str = "video.mp4") -> Path:
    ffmpeg = find_ffmpeg()
    output = tmp_path / name
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-t",
            "1",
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
            str(output),
        ],
        timeout=60.0,
        stage="test_mp4",
    )
    return output


def _make_audio_only(tmp_path: Path) -> Path:
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 1600)
    return path


def test_base_timeline_from_video_and_invalid_audio(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    timeline = base_timeline_from_video(video)
    assert timeline.source_video == str(video.resolve())
    assert timeline.profile.width == 320
    assert timeline.profile.height == 180
    assert timeline.profile.fps_num == 30
    assert len(timeline.assets) == 1
    assert len(timeline.tracks) == 2
    assert timeline.tracks[0].kind == "audio"
    assert timeline.tracks[1].kind == "video"
    assert timeline.tracks[0].clips[0].duration_frames == 30
    assert timeline.tracks[1].clips[0].duration_frames == 30
    assert abs(timeline.edited_duration_sec - 1.0) <= 0.1

    with pytest.raises(CoreMediaError) as error:
        base_timeline_from_video(_make_audio_only(tmp_path))
    assert error.value.code == "invalid_video"


def test_compile_envelope_2b_with_captions_and_avsplit(
    tmp_path: Path,
) -> None:
    _timeline, base_path = _base_timeline(tmp_path)
    source = Path(str(_timeline.source_video))
    ass = _ass_file(tmp_path)
    manifest = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=40,
            )
        ],
    )
    manifest_path = _write_manifest(
        tmp_path,
        "captions.json",
        manifest,
    )
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"captions": str(manifest_path)},
    )
    output = tmp_path / "envelope.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_tracks"] == 1
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 2
    assert report["video_clips"] == 2
    assert report["subtitle_file"] == f"{output.name}.ass"
    assert report["total_frames"] == 120

    root = ET.parse(output).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    assert main_bin.find("property[@name='kdenlive:docproperties.version']").text == "1.1"
    sequence = next(
        tractor
        for tractor in root.findall("tractor")
        if tractor.find("property[@name='kdenlive:producer_type']") is not None
    )
    groups = sequence.find("property[@name='kdenlive:sequenceproperties.groups']")
    assert groups is not None and groups.text
    assert '"data": "0:0:-1"' in groups.text
    assert '"data": "1:0:-1"' in groups.text
    track_names = sorted(
        _xml_property(tractor, "kdenlive:track_name")
        for tractor in root.findall("tractor")
        if any(track.get("hide") for track in tractor.findall("track"))
    )
    assert track_names == ["A1 Voz", "V1 Principal"]


def test_compile_envelope_mp4_fallback_and_missing_source(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=None,
        source_video=video,
    )
    output = tmp_path / "fallback.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["audio_tracks"] == 1
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 1
    assert report["subtitle_file"] == ""

    _missing_job, missing_path = _job_state(
        tmp_path,
        base_timeline_path=None,
        source_video=tmp_path / "missing.mp4",
    )
    with pytest.raises((FileNotFoundError, CoreMediaError)):
        compile_envelope_kdenlive(
            missing_path,
            tmp_path / "missing.kdenlive",
        )


def test_upsert_stage_manifest_preserves_previous_stages(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_path = tmp_path / "manifests" / "broll.json"
    broll_path.parent.mkdir(parents=True)
    broll_path.write_text("{}", encoding="utf-8")
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(broll_path)},
        completed=["cut", "broll"],
    )
    ass = _ass_file(tmp_path)
    manifest = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
            )
        ],
    )
    manifest_path = tmp_path / "manifests" / "captions.json"
    kdenlive_path = tmp_path / "captions.kdenlive"
    updated = upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
        kdenlive_path=kdenlive_path,
    )
    assert updated.completed_stages == ["cut", "broll", "captions"]
    assert updated.manifests["broll"] == str(broll_path)
    assert updated.manifests["captions"] == str(manifest_path.resolve())
    assert updated.kdenlive_path == str(kdenlive_path.resolve())
    assert updated.base_timeline_path == str(base_path)

    again = upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
    )
    assert again.completed_stages == ["cut", "broll", "captions"]


def test_manifest_missing_and_unapproved_assets(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(tmp_path / "missing.json")},
    )
    with pytest.raises(FileNotFoundError, match="manifest_missing"):
        compile_envelope_kdenlive(
            job_path,
            tmp_path / "missing_manifest.kdenlive",
        )

    ignored = tmp_path / "ignored.mp4"
    ignored.write_bytes(b"ignored")
    approved = tmp_path / "approved.mp4"
    approved.write_bytes(b"approved")
    ass = _ass_file(tmp_path)
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="ignored",
                stage="broll",
                kind="video",
                path=str(ignored),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                approved=False,
            ),
            AssetEntry(
                asset_id="approved",
                stage="broll",
                kind="video",
                path=str(approved),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
            ),
        ],
    )
    captions = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="caption_ignored",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                approved=False,
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    captions_path = _write_manifest(
        tmp_path,
        "captions.json",
        captions,
    )
    _job2, job2_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "captions": str(captions_path),
        },
    )
    output = tmp_path / "filtered.kdenlive"
    compile_envelope_kdenlive(job2_path, output)
    report = validate_kdenlive_file(output)
    assert report["video_clips"] == 3
    assert report["video_tracks"] == 2
    assert report["subtitle_file"] == ""


def test_broll_video_uses_asset_duration_frames(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    video = tmp_path / "broll_long.mp4"
    video.write_bytes(b"broll source")
    manifest = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="long",
                stage="broll",
                kind="video",
                path=str(video),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                meta={
                    "source_in_frame": 30,
                    "asset_duration_frames": 300,
                    "width": 640,
                    "height": 360,
                    "fps_num": 30,
                    "fps_den": 1,
                },
            )
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", manifest)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    output = tmp_path / "broll_long.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    chains = [
        chain
        for chain in root.findall("chain")
        if any(
            prop.get("name") == "resource" and prop.text == str(video)
            for prop in chain.findall("property")
        )
    ]
    assert chains
    expected_chain_out = frames_to_mlt_timecode(299, 30, 1)
    assert all(chain.get("out") == expected_chain_out for chain in chains)
    expected_entry_out = frames_to_mlt_timecode(89, 30, 1)
    broll_entries = [
        entry
        for entry in root.findall(".//playlist/entry")
        if entry.get("out") == expected_entry_out
        and entry.find("property[@name='kdenlive:id']") is not None
    ]
    assert broll_entries


def test_captions_manifest_without_assets_compiles(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    manifest = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[],
    )
    manifest_path = _write_manifest(
        tmp_path,
        "captions.json",
        manifest,
    )
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"captions": str(manifest_path)},
    )
    output = tmp_path / "empty_captions.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["subtitle_file"] == ""


def test_broll_z_hint_overlap_and_audio_stage(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    second = tmp_path / "second.mp4"
    second.write_bytes(b"second")
    third = tmp_path / "third.mp4"
    third.write_bytes(b"third")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=20,
                meta={
                    "video_fade_in_frames": 5,
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "frame_offset": 15,
                            "x": -100,
                            "y": 0,
                            "width": 1380,
                            "height": 720,
                        },
                    ],
                },
            ),
            AssetEntry(
                asset_id="second",
                stage="broll",
                kind="video",
                path=str(second),
                start_sec=0.5,
                end_sec=1.5,
                duration_sec=1.0,
                z_hint=20,
            ),
            AssetEntry(
                asset_id="third",
                stage="broll",
                kind="video",
                path=str(third),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=20,
            ),
        ],
    )
    audio_path = tmp_path / "music.wav"
    audio_path.write_bytes(b"music")
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="music",
                stage="audio",
                kind="music",
                path=str(audio_path),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                z_hint=10,
                meta={
                    "fade_in_frames": 5,
                    "fade_out_frames": 5,
                    "volume_keyframes": [
                        {"frame_offset": 0, "db": 0.0},
                        {"frame_offset": 15, "db": -6.0},
                    ],
                },
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    audio_manifest_path = _write_manifest(
        tmp_path,
        "audio.json",
        audio,
    )
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "audio": str(audio_manifest_path),
        },
    )
    output = tmp_path / "layered.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["video_tracks"] == 3
    assert report["video_clips"] == 5
    assert report["audio_tracks"] == 2
    assert report["audio_clips"] == 3

    root = ET.parse(output).getroot()
    services = {prop.text for prop in root.findall(".//filter/property[@name='mlt_service']")}
    assert "qtblend" in services
    assert "volume" in services


def _xml_property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _filter_props(element: ET.Element) -> list[dict[str, str]]:
    filters: list[dict[str, str]] = []
    for item in element.findall("filter"):
        props = {prop.get("name") or "": prop.text or "" for prop in item.findall("property")}
        props["_id"] = item.get("id") or ""
        filters.append(props)
    return filters


def _entry_for_resource(
    root: ET.Element,
    filename: str,
) -> tuple[str, ET.Element]:
    producers = {element.get("id") or "": element for element in root if element.get("id")}
    for playlist in root.findall("playlist"):
        playlist_id = playlist.get("id") or ""
        if playlist_id == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            producer = producers.get(entry.get("producer") or "")
            if producer is None:
                continue
            resource = _xml_property(producer, "resource")
            if resource.endswith(filename):
                return playlist_id, entry
    raise AssertionError(f"entry not found for {filename}")


def _tractor_for_playlist(
    root: ET.Element,
    playlist_id: str,
) -> ET.Element:
    for tractor in root.findall("tractor"):
        track_ids = {track.get("producer") or "" for track in tractor.findall("track")}
        if playlist_id in track_ids:
            return tractor
    raise AssertionError(f"tractor not found for {playlist_id}")


def test_dialogue_gain_and_audio_routing_a1_a2_a3(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    ass = _ass_file(tmp_path)
    music_path = tmp_path / "music.wav"
    music_path.write_bytes(b"music")
    sfx_path = tmp_path / "whoosh.wav"
    sfx_path.write_bytes(b"sfx")
    click_path = tmp_path / "click.wav"
    click_path.write_bytes(b"click")
    captions = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
            )
        ],
    )
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="music",
                stage="audio",
                kind="music",
                path=str(music_path),
                start_sec=0.5,
                end_sec=2.5,
                duration_sec=2.0,
                meta={
                    "gain_db": -2.0,
                    "asset_duration_frames": 90,
                    "fade_in_frames": 15,
                    "fade_out_frames": 15,
                    "volume_keyframes": [
                        {"frame_offset": 0, "db": 0.0},
                        {"frame_offset": 30, "db": -12.0},
                    ],
                },
            ),
            AssetEntry(
                asset_id="whoosh",
                stage="audio",
                kind="sfx",
                path=str(sfx_path),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                meta={
                    "gain_db": -10.0,
                    "asset_duration_frames": 60,
                },
            ),
            AssetEntry(
                asset_id="click",
                stage="audio",
                kind="audio",
                path=str(click_path),
                start_sec=2.5,
                end_sec=3.0,
                duration_sec=0.5,
                meta={"gain_db": -6.0},
            ),
        ],
        meta={"dialogue_gain_db": -9.0, "target_lufs": -16.0},
    )
    captions_path = _write_manifest(tmp_path, "captions.json", captions)
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "captions": str(captions_path),
            "audio": str(audio_path),
        },
    )
    output = tmp_path / "with_audio.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_tracks"] == 3
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 5
    assert report["subtitle_file"] == f"{output.name}.ass"

    root = ET.parse(output).getroot()
    track_names = sorted(
        _xml_property(tractor, "kdenlive:track_name")
        for tractor in root.findall("tractor")
        if any(track.get("hide") for track in tractor.findall("track"))
    )
    assert track_names == [
        "A1 Voz",
        "A2 SFX",
        "A3 Música",
        "V1 Principal",
    ]
    _a1_playlist, a1_entry = _entry_for_resource(root, "source.mp4")
    a1_tractor = _tractor_for_playlist(
        root,
        _a1_playlist,
    )
    assert _xml_property(a1_tractor, "kdenlive:audio_track") == "1"
    a1_gain_filters = [
        props
        for props in _filter_props(a1_tractor)
        if props.get("mlt_service") == "volume" and props.get("level") == "-9.00"
    ]
    assert len(a1_gain_filters) == 1
    assert a1_gain_filters[0].get("disable") == "0"
    assert a1_gain_filters[0].get("window") == "75"
    assert a1_entry is not None

    music_playlist, music_entry = _entry_for_resource(
        root,
        "music.wav",
    )
    sfx_playlist, sfx_entry = _entry_for_resource(
        root,
        "whoosh.wav",
    )
    click_playlist, _click_entry = _entry_for_resource(
        root,
        "click.wav",
    )
    assert music_playlist != sfx_playlist
    assert click_playlist == sfx_playlist

    music_volume = [
        props
        for props in _filter_props(music_entry)
        if props.get("mlt_service") == "volume" and props.get("kdenlive_id") == "volume"
    ]
    assert len(music_volume) == 1
    music_levels = [float(part.rsplit("=", 1)[1]) for part in music_volume[0]["level"].split(";")]
    assert music_levels == [-2.0, -14.0]

    sfx_volume = [
        props
        for props in _filter_props(sfx_entry)
        if props.get("mlt_service") == "volume" and props.get("kdenlive_id") == "volume"
    ]
    assert len(sfx_volume) == 1
    assert sfx_volume[0]["level"] == "-10.00"
    assert sfx_volume[0]["window"] == "75"
    assert sfx_volume[0]["max_gain"] == "20dB"
    assert sfx_volume[0]["channel_mask"] == "-1"


def test_dialogue_gain_only_manifest_clamped_and_legacy_meta(
    tmp_path: Path,
) -> None:
    legacy = StageManifest.model_validate(
        {
            "stage": "audio",
            "base_video": "/tmp/source.mp4",
            "assets": [],
            "created_at_utc": "2026-12-10T00:00:00Z",
        }
    )
    assert legacy.meta == {}

    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[],
        meta={"dialogue_gain_db": 30.0},
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    output = tmp_path / "dialogue_only.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_tracks"] == 1
    assert report["audio_clips"] == 2

    root = ET.parse(output).getroot()
    a1_playlist, _entry = _entry_for_resource(root, "source.mp4")
    a1_tractor = _tractor_for_playlist(root, a1_playlist)
    levels = [
        props.get("level")
        for props in _filter_props(a1_tractor)
        if props.get("mlt_service") == "volume"
    ]
    assert "18.00" in levels


def _main_bin_resource_count(
    root: ET.Element,
    filename: str,
) -> int:
    producers = {}
    for element in root:
        element_id = element.get("id") or ""
        if element_id:
            producers[element_id] = element
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    count = 0
    for entry in main_bin.findall("entry"):
        producer = producers.get(entry.get("producer") or "")
        if producer is None:
            continue
        if _xml_property(producer, "resource").endswith(filename):
            count += 1
    return count


def test_music_loop_segments_share_single_bin_asset(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    music_path = tmp_path / "loop_music.wav"
    music_path.write_bytes(b"loop music")
    segments = [
        AssetEntry(
            asset_id=f"music_seg{index}",
            stage="audio",
            kind="music",
            path=str(music_path),
            start_sec=float(index),
            end_sec=float(index + 1),
            duration_sec=1.0,
            meta={"asset_duration_frames": 30},
        )
        for index in range(4)
    ]
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=segments,
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    output = tmp_path / "loop_dedup.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_clips"] == 6
    root = ET.parse(output).getroot()
    assert _main_bin_resource_count(root, "loop_music.wav") == 1


def test_dialogue_wav_replaces_a1_keeping_v1_cuts(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    dialogue_wav = tmp_path / "dialogue_a1_norm.wav"
    dialogue_wav.write_bytes(b"normalized dialogue wav")
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[],
        meta={
            "dialogue_wav_path": str(dialogue_wav),
            "dialogue_gain_db": -9.0,
        },
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    output = tmp_path / "dialogue_wav.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 2

    root = ET.parse(output).getroot()
    dialogue_playlist, _entry = _entry_for_resource(
        root,
        "dialogue_a1_norm.wav",
    )
    playlist_el = root.find(f"playlist[@id='{dialogue_playlist}']")
    assert playlist_el is not None
    assert len(playlist_el.findall("entry")) == 1
    video_playlist, _v1_entry = _entry_for_resource(root, "source.mp4")
    video_playlist_el = root.find(f"playlist[@id='{video_playlist}']")
    assert video_playlist_el is not None
    assert len(video_playlist_el.findall("entry")) == 2
    tractor = _tractor_for_playlist(root, dialogue_playlist)
    levels = [
        props.get("level")
        for props in _filter_props(tractor)
        if props.get("mlt_service") == "volume"
    ]
    assert "-9.00" not in levels


def test_dialogue_wav_missing_fails_closed(tmp_path: Path) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[],
        meta={
            "dialogue_wav_path": str(tmp_path / "missing_norm.wav"),
        },
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    with pytest.raises(
        FileNotFoundError,
        match="dialogue_wav_missing",
    ):
        compile_envelope_kdenlive(
            job_path,
            tmp_path / "missing_dialogue.kdenlive",
        )


def test_crop_corners_propagation_and_z_hint_order(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    presenter = tmp_path / "presenter.mp4"
    presenter.write_bytes(b"presenter")
    early = tmp_path / "early_broll.mp4"
    early.write_bytes(b"early broll")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="presenter",
                stage="broll",
                kind="video",
                path=str(presenter),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=30,
            ),
            AssetEntry(
                asset_id="early",
                stage="broll",
                kind="video",
                path=str(early),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=10,
                meta={
                    "crop": {
                        "left": 10,
                        "right": 10,
                        "top": 0,
                        "bottom": 0,
                    },
                    "corners": {
                        "tl_x": 0.1,
                        "tl_y": 0.1,
                        "tr_x": 0.9,
                        "tr_y": 0.1,
                        "br_x": 0.9,
                        "br_y": 0.9,
                        "bl_x": 0.1,
                        "bl_y": 0.9,
                        "feather": 0.25,
                    },
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        }
                    ],
                },
            ),
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(broll_path)},
    )
    output = tmp_path / "crop_corners.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["video_tracks"] == 3

    root = ET.parse(output).getroot()
    early_playlist, early_entry = _entry_for_resource(
        root,
        "early_broll.mp4",
    )
    presenter_playlist, _presenter_entry = _entry_for_resource(
        root,
        "presenter.mp4",
    )
    assert early_playlist != presenter_playlist
    early_number = int(early_playlist.removeprefix("playlist"))
    presenter_number = int(presenter_playlist.removeprefix("playlist"))
    assert early_number < presenter_number

    services = [props.get("mlt_service") for props in _filter_props(early_entry)]
    assert "avfilter.crop" in services
    assert "frei0r.c0rners" in services
    assert "qtblend" not in services
    for props in _filter_props(early_entry):
        assert "internal_added" not in props


def test_public_envelope_api() -> None:
    assert callable(vf_core.base_timeline_from_video)
    assert callable(vf_core.upsert_stage_manifest)
    assert callable(vf_core.compile_envelope_kdenlive)
    assert vf_core.BaseTimeline is BaseTimeline


def test_strip_final_suffix_and_canonical_path(tmp_path: Path) -> None:
    assert strip_final_suffix("video_final_final") == "video"
    assert strip_final_suffix("video_final") == "video"
    assert strip_final_suffix("video") == "video"
    assert (
        canonical_final_kdenlive_path(tmp_path, "video_final_final")
        == tmp_path / "video_final.kdenlive"
    )
    assert canonical_final_kdenlive_path(tmp_path, "video") == (tmp_path / "video_final.kdenlive")


def test_v1_camera_fx_splits_preserving_total_frames(
    tmp_path: Path,
) -> None:
    timeline, _path = _base_timeline(tmp_path)
    v1 = next(track for track in timeline.tracks if track.name == "V1")
    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 30,
            "x": -40,
            "y": 0,
            "width": 1360,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    result = _apply_v1_camera_fx(
        v1,
        [
            {
                "start_sec": 1.0,
                "end_sec": 3.0,
                "effect": "zoom_in",
                "keyframes": keyframes,
            },
            {
                "start_sec": 2.0,
                "end_sec": 3.5,
                "effect": "zoom_out",
                "keyframes": keyframes,
            },
        ],
        timeline.profile,
    )

    assert sum(clip.duration_frames for clip in result.clips) == 120
    assert [clip.timeline_in_frame for clip in result.clips] == [
        0,
        30,
        60,
        90,
    ]
    assert result.clips[1].source_in_frame == 45
    assert result.clips[1].transform_keyframes
    assert result.clips[1].transform_keyframes[0].frame_offset == 0
    assert result.clips[2].transform_keyframes
    assert all(clip.av_group_key == "" for clip in result.clips)


def test_camera_fx_and_source_in_clamp_in_compiled_envelope(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_file = tmp_path / "broll_clamp.mp4"
    broll_file.write_bytes(b"broll clamp")
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 1.0,
                    "end_sec": 3.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -40,
                            "y": 0,
                            "width": 1360,
                            "height": 720,
                        }
                    ],
                }
            ]
        },
    )
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="clamped",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                meta={
                    "source_in_frame": 100,
                    "asset_duration_frames": 90,
                    "width": 1280,
                    "height": 720,
                    "fps_num": 30,
                    "fps_den": 1,
                },
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "motion": str(motion_path),
            "broll": str(broll_path),
        },
    )
    output = tmp_path / "fx_clamp.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True

    root = ET.parse(output).getroot()
    _playlist, broll_entry = _entry_for_resource(root, "broll_clamp.mp4")
    assert broll_entry.get("in") == frames_to_mlt_timecode(30, 30, 1)
    # Camera-FX keyframes land on the V1 source entries as qtblend.
    producers = {element.get("id") or "": element for element in root if element.get("id")}
    fx_services: set[str] = set()
    for playlist in root.findall("playlist"):
        if playlist.get("id") == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            producer = producers.get(entry.get("producer") or "")
            if producer is None:
                continue
            if _xml_property(producer, "resource").endswith("source.mp4"):
                fx_services.update(props.get("mlt_service", "") for props in _filter_props(entry))
    assert "qtblend" in fx_services


def test_envelope_logical_bands_separate_z_hints(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_file = tmp_path / "band_broll.mp4"
    broll_file.write_bytes(b"broll band")
    graphic_file = tmp_path / "band_graphic.mp4"
    graphic_file.write_bytes(b"graphic band")
    presenter_file = tmp_path / "band_presenter.mp4"
    presenter_file.write_bytes(b"presenter band")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="band_broll",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=10,
            ),
            AssetEntry(
                asset_id="band_presenter",
                stage="broll",
                kind="video",
                path=str(presenter_file),
                start_sec=0.5,
                end_sec=1.5,
                duration_sec=1.0,
                z_hint=30,
            ),
        ],
    )
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="band_graphic",
                stage="motion",
                kind="video",
                path=str(graphic_file),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=20,
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    output = tmp_path / "bands.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["video_tracks"] == 4

    root = ET.parse(output).getroot()
    track_names = sorted(
        _xml_property(tractor, "kdenlive:track_name")
        for tractor in root.findall("tractor")
        if any(track.get("hide") for track in tractor.findall("track"))
    )
    assert track_names == [
        "A1 Voz",
        "V1 Principal",
        "V2 B-Roll",
        "V3 Motion",
        "V4 PiP",
    ]
    broll_playlist, _entry = _entry_for_resource(root, "band_broll.mp4")
    graphic_playlist, _entry = _entry_for_resource(root, "band_graphic.mp4")
    presenter_playlist, _entry = _entry_for_resource(root, "band_presenter.mp4")
    # Disjoint-in-time z=10/z=20 entries must not share a bucket track.
    assert len({broll_playlist, graphic_playlist, presenter_playlist}) == 3

    def _num(playlist_id: str) -> int:
        return int(playlist_id.removeprefix("playlist"))

    assert _num(broll_playlist) < _num(graphic_playlist) < _num(presenter_playlist)


def test_envelope_clip_rounding_clamp(tmp_path: Path) -> None:
    from vf_core.envelope import _clip_from_entry

    video = _make_mp4(tmp_path, "clamp.mp4")

    def _entry(asset_duration: int) -> AssetEntry:
        return AssetEntry(
            asset_id="clip",
            stage="broll",
            kind="video",
            path=str(video),
            start_sec=0.0,
            end_sec=2.0,
            duration_sec=2.0,
            z_hint=10,
            meta={
                "asset_duration_frames": asset_duration,
                "source_in_frame": 0,
            },
        )

    profile = _profile()
    # 2.0 s at 30 fps = 60 frames: excess of 1-2 frames is rounding.
    clamped_one = _clip_from_entry(_entry(59), asset_id="clip", kind="video", profile=profile)
    assert clamped_one.duration_frames == 59
    clamped_two = _clip_from_entry(_entry(58), asset_id="clip", kind="video", profile=profile)
    assert clamped_two.duration_frames == 58
    # Excess > 2 frames is a real error: duration stays untouched
    # so the kdenlive compiler keeps failing closed.
    real_excess = _clip_from_entry(_entry(50), asset_id="clip", kind="video", profile=profile)
    assert real_excess.duration_frames == 60


def test_camera_fx_sliver_snap_absorbs_tiny_remainders() -> None:
    from vf_core.envelope import _apply_v1_camera_fx
    from vf_core.kdenlive import (
        KdenliveClipItem,
        KdenliveTrackSpec,
    )

    profile = _profile()

    def _clip(start: int, duration: int, source: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=source,
            duration_frames=duration,
            av_group_key="cut",
        )

    track = KdenliveTrackSpec(
        name="V1",
        kind="video",
        clips=[_clip(0, 90, 0), _clip(90, 90, 90)],
    )
    # fx starts 3 frames into clip 0 and ends 1 frame before its end:
    # both remainders snap into the fx window -> single 90f clip.
    fx = [
        {
            "start_sec": 3 / 30,
            "end_sec": 89 / 30,
            "effect": "zoom_in",
            "keyframes": [],
        }
    ]
    result = _apply_v1_camera_fx(track, fx, profile)
    durations = [clip.duration_frames for clip in result.clips if clip.timeline_in_frame < 90]
    assert durations == [90]
    assert all(clip.duration_frames >= 12 or clip.duration_frames == 90 for clip in result.clips)
    assert sum(clip.duration_frames for clip in result.clips) == 180


def _anticollision_case(
    tmp_path: Path,
    *,
    allow_overlap: bool,
) -> ET.Element:
    _timeline, base_path = _base_timeline(tmp_path)
    source = Path(str(_timeline.source_video))
    broll_media = _make_mp4(tmp_path, "broll_anti.mp4")
    motion_media = _make_mp4(tmp_path, "motion_anti.mp4")

    def _entry(asset_id, stage, media, start, end, z, meta=None):
        return AssetEntry(
            asset_id=asset_id,
            stage=stage,
            kind="video",
            path=str(media),
            start_sec=start,
            end_sec=end,
            duration_sec=end - start,
            z_hint=z,
            meta=dict(meta or {}),
        )

    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[_entry("broll_one", "broll", broll_media, 1.0, 3.0, 10)],
    )
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            _entry(
                "motion_one",
                "motion",
                motion_media,
                1.5,
                3.5,
                20,
                {} if not allow_overlap else {"allow_broll_overlap": True},
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    output = tmp_path / "anticollision.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    return ET.parse(output).getroot()


def _producer_ids_for_resource(root: ET.Element, needle: str) -> set[str]:
    ids: set[str] = set()
    for element in root.iter():
        element_id = element.get("id")
        if not element_id:
            continue
        for prop in element.findall("property"):
            if prop.get("name") == "resource" and needle in (prop.text or ""):
                ids.add(str(element_id))
    return ids


def test_envelope_suppresses_broll_overlapping_motion(
    tmp_path: Path,
) -> None:
    root = _anticollision_case(tmp_path, allow_overlap=False)
    broll_producers = _producer_ids_for_resource(root, "broll_anti.mp4")
    used = {entry.get("producer") or "" for entry in root.findall(".//playlist/entry")}
    assert broll_producers.isdisjoint(used)


def test_envelope_allow_broll_overlap_keeps_both(
    tmp_path: Path,
) -> None:
    root = _anticollision_case(tmp_path, allow_overlap=True)
    broll_producers = _producer_ids_for_resource(root, "broll_anti.mp4")
    used = {entry.get("producer") or "" for entry in root.findall(".//playlist/entry")}
    assert not broll_producers.isdisjoint(used)


def test_envelope_guides_skip_suppressed_broll(tmp_path: Path) -> None:
    import json as _json

    root = _anticollision_case(tmp_path, allow_overlap=False)
    guides_prop = root.find(".//property[@name='kdenlive:sequenceproperties.guides']")
    assert guides_prop is not None
    guides = _json.loads(guides_prop.text or "[]")
    comments = [str(item.get("comment") or "") for item in guides]
    assert any("Motion motion_one" in c for c in comments)
    assert not any("B-roll broll_one" in c for c in comments)

    root2 = _anticollision_case(tmp_path, allow_overlap=True)
    guides_prop2 = root2.find(".//property[@name='kdenlive:sequenceproperties.guides']")
    guides2 = _json.loads((guides_prop2.text or "[]") if guides_prop2 is not None else "[]")
    comments2 = [str(item.get("comment") or "") for item in guides2]
    assert any(c.startswith("B-roll [") for c in comments2)


def test_envelope_broll_guide_shows_provider_and_query() -> None:
    from vf_core.contracts import AssetEntry
    from vf_core.envelope import _envelope_guides
    from vf_core.kdenlive import KdenliveProfile

    profile = KdenliveProfile(width=1280, height=720, fps_num=30, fps_den=1)
    entry = AssetEntry(
        asset_id="uuid-raw-file-name",
        stage="broll",
        kind="video",
        path="/tmp/typing.mp4",
        start_sec=5.0,
        end_sec=9.0,
        duration_sec=4.0,
        z_hint=10,
        provider="wikimedia",
        meta={
            "provider": "wikimedia",
            "query": "typing keyboard",
        },
    )
    guides = _envelope_guides([("broll", entry)], [], profile)
    comments = [g.comment for g in guides]
    assert 'B-roll [wikimedia] "typing keyboard"' in comments
    assert not any("uuid-raw-file-name" in c for c in comments)

    without_query = entry.model_copy(update={"meta": {"provider": "pexels"}})
    guides2 = _envelope_guides([("broll", without_query)], [], profile)
    assert "B-roll [pexels]" in [g.comment for g in guides2]


def _chapter_project(
    tmp_path: Path,
    *,
    duration_sec: float,
    sentences: list[dict[str, object]],
) -> tuple[Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"chapter source")
    profile = _profile()
    frames = max(1, int(round(duration_sec * profile.fps_num / profile.fps_den)))
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=frames,
        width=profile.width,
        height=profile.height,
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=duration_sec,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, timeline)
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(
        transcript_path,
        {
            "edited_duration_sec": duration_sec,
            "sentences": sentences,
        },
    )
    job = JobState(
        job_id="chapter-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_timeline_path=str(base_path),
        edited_transcript_path=str(transcript_path),
        completed_stages=["cut"],
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    output = tmp_path / "chapters.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    return output, job_path


def test_envelope_injects_chapter_guides_without_duplicate_zero(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import extract_chapters_from_job

    output, job_path = _chapter_project(
        tmp_path,
        duration_sec=180.0,
        sentences=[
            {"edited_start_sec": 0.0, "text": "Abertura do vídeo principal"},
            {"edited_start_sec": 70.0, "text": "Bloco dois com detalhes"},
            {"edited_start_sec": 140.0, "text": "Bloco final do projeto"},
        ],
    )
    expected_chapters = [
        ("00:00", "Início"),
        ("01:10", "Bloco dois com detalhes"),
        ("02:20", "Bloco final do projeto"),
    ]
    assert extract_chapters_from_job(job_path) == expected_chapters
    root = ET.parse(output).getroot()
    guides_prop = root.find(
        ".//property[@name='kdenlive:sequenceproperties.guides']"
    )
    assert guides_prop is not None
    guides = json.loads(guides_prop.text or "[]")
    comments = [str(item.get("comment") or "") for item in guides]
    assert comments.count("00:00 Início") == 1
    for stamp, title in expected_chapters[1:]:
        assert f"{stamp} {title}" in comments
    for item in guides:
        comment = str(item.get("comment") or "")
        if comment in {f"{stamp} {title}" for stamp, title in expected_chapters}:
            assert item.get("type") == 0
    zero_guides = [
        item for item in guides if str(item.get("comment") or "") == "00:00 Início"
    ]
    assert len(zero_guides) == 1
    assert zero_guides[0].get("pos") == 0


def test_envelope_short_video_does_not_duplicate_zero_chapter(
    tmp_path: Path,
) -> None:
    output, _job_path = _chapter_project(
        tmp_path,
        duration_sec=25.0,
        sentences=[
            {"edited_start_sec": 0.0, "text": "Início"},
        ],
    )
    root = ET.parse(output).getroot()
    guides_prop = root.find(
        ".//property[@name='kdenlive:sequenceproperties.guides']"
    )
    assert guides_prop is not None
    guides = json.loads(guides_prop.text or "[]")
    comments = [str(item.get("comment") or "") for item in guides]
    assert comments.count("00:00 Início") == 1


def test_timeline_occupancy_windows_and_subtraction(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment
    from vf_core.timeline_occupancy import (
        TimelineOccupancy,
        load_timeline_occupancy,
        subtract_windows,
    )

    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_manifest = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="broll1",
                stage="broll",
                kind="video",
                path=str(source),
                start_sec=2.0,
                end_sec=6.0,
                duration_sec=4.0,
                z_hint=10,
            )
        ],
    )
    motion_manifest = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="motion1",
                stage="motion",
                kind="video",
                path=str(source),
                start_sec=4.0,
                end_sec=8.0,
                duration_sec=4.0,
                z_hint=20,
            )
        ],
    )
    scene_map = SceneMap(
        source_video=str(source),
        segments=[
            SceneSegment(
                start_sec=10.0,
                end_sec=14.0,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=14.0,
                end_sec=18.0,
                is_screen_recording=False,
            ),
        ],
    )
    write_json_atomic(tmp_path / "scene_map.json", scene_map)
    manifests = {
        "broll": str(_write_manifest(tmp_path, "broll.json", broll_manifest)),
        "motion": str(_write_manifest(tmp_path, "motion.json", motion_manifest)),
    }
    job, job_path = _job_state(
        tmp_path,
        base_timeline_path=None,
        source_video=source,
        manifests=manifests,
    )
    job = job.model_copy(update={"scene_map_path": str(tmp_path / "scene_map.json")})
    write_json_atomic(job_path, job)
    occupancy = load_timeline_occupancy(job_path)
    assert isinstance(occupancy, TimelineOccupancy)
    tracks = {window.track for window in occupancy.windows}
    assert tracks == {"V2", "V3", "screen_recording"}
    assert occupancy.is_blocked(3.0, 4.0, tracks=("V2",))
    assert occupancy.is_blocked(4.5, 5.0, tracks=("V3",))
    assert occupancy.is_blocked(10.5, 11.0)
    assert not occupancy.is_blocked(15.0, 16.0)
    free = occupancy.free_segments(0.0, 8.0, tracks=("V2",), min_duration_sec=1.0)
    assert free == [(0.0, 2.0), (6.0, 8.0)]
    assert subtract_windows([(0.0, 10.0)], [(2.0, 4.0), (6.0, 7.0)]) == [
        (0.0, 2.0),
        (4.0, 6.0),
        (7.0, 10.0),
    ]


def test_scene_map_classify_rules() -> None:
    from vf_core.scene_map import _classify_segment

    in_corner, is_screen = _classify_segment(
        cx=0.15, cy=0.2, bw=0.18, has_face=True, edge_density=0.0
    )
    assert in_corner is True
    assert is_screen is True
    in_corner, is_screen = _classify_segment(
        cx=0.5, cy=0.4, bw=0.3, has_face=True, edge_density=0.2
    )
    assert in_corner is False
    assert is_screen is False
    in_corner, is_screen = _classify_segment(
        cx=0.5, cy=0.5, bw=0.0, has_face=False, edge_density=0.25
    )
    assert is_screen is True
    in_corner, is_screen = _classify_segment(
        cx=0.5, cy=0.5, bw=0.0, has_face=False, edge_density=0.0
    )
    assert is_screen is False


def test_build_scene_map_synthetic_video(tmp_path: Path) -> None:
    from vf_core.scene_map import _load_face_cascade, build_scene_map

    cv2 = pytest.importorskip("cv2")
    assert cv2 is not None
    video = _make_mp4(tmp_path)
    base = base_timeline_from_video(video)
    output = tmp_path / "scene_map.json"
    scene_map = build_scene_map(base, output)
    assert output.is_file()
    assert len(scene_map.segments) >= 1
    segment = scene_map.segments[0]
    assert segment.end_sec > segment.start_sec
    # Haar cascade is cached: same object on repeated calls.
    assert _load_face_cascade() is _load_face_cascade()


def test_scene_map_downscales_640_and_summarizes_speaker_and_screen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace as _NS

    import numpy as _np

    from vf_core import scene_map as scene_module
    from vf_core.scene_map import SceneMap, build_scene_map

    class _FakeCapture:
        def __init__(self, _path: str) -> None:
            self.position = 0

        def isOpened(self) -> bool:
            return True

        def set(self, _prop: int, value: float) -> bool:
            self.position = int(value)
            return True

        def read(self):
            frame = _np.zeros((720, 1280, 3), dtype=_np.uint8)
            frame[0, 0, 0] = self.position // 30
            return True, frame

        def release(self) -> None:
            return None

    resize_calls: list[tuple[tuple[int, ...], tuple[int, int]]] = []

    def _fake_resize(frame, size, **_kwargs):
        resize_calls.append((tuple(frame.shape), tuple(int(v) for v in size)))
        width, height = int(size[0]), int(size[1])
        resized = _np.zeros((height, width, 3), dtype=_np.uint8)
        resized[0, 0, 0] = frame[0, 0, 0]
        return resized

    fake_cv2 = _NS(
        VideoCapture=_FakeCapture,
        CAP_PROP_POS_FRAMES=5,
        resize=_fake_resize,
        INTER_AREA=1,
    )
    monkeypatch.setattr(scene_module, "_import_cv2", lambda: fake_cv2)
    observed_shapes: list[tuple[int, ...]] = []

    def _fake_detect(_cv2: object, frame: object):
        observed_shapes.append(tuple(frame.shape))  # type: ignore[attr-defined]
        sec = int(frame[0, 0, 0])  # type: ignore[index]
        if sec == 2:
            return 0.24, 0.5, 0.3, 0.2, True
        if sec == 6:
            return 0.36, 0.5, 0.3, 0.2, True
        if sec == 15:
            return 0.8, 0.5, 0.3, 0.2, True
        return 0.5, 0.5, 0.0, 0.0, False

    def _fake_density(_cv2: object, frame: object) -> float:
        sec = int(frame[0, 0, 0])  # type: ignore[index]
        return 0.2 if sec == 11 else 0.01

    monkeypatch.setattr(scene_module, "_detect_face", _fake_detect)
    monkeypatch.setattr(scene_module, "_edge_density", _fake_density)
    video = tmp_path / "source.mp4"
    video.write_bytes(b"fake")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=18 * 30,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video),
        edited_duration_sec=18.0,
        profile=_profile(),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video),
                kind="video",
                duration_frames=18 * 30,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    scene_map = build_scene_map(base, tmp_path / "scene_map.json")
    assert resize_calls
    assert all(shape == (720, 1280, 3) for shape, _size in resize_calls)
    assert all(size == (640, 360) for _shape, size in resize_calls)
    assert observed_shapes
    assert all(shape == (360, 640, 3) for shape in observed_shapes)
    assert len(scene_map.segments) == 3
    assert scene_map.dominant_speaker_x == pytest.approx(0.3)
    assert scene_map.screen_recording_ratio == pytest.approx(0.25)
    legacy = SceneMap.model_validate(
        {
            "schema_version": 1,
            "source_video": str(video),
            "segments": [],
        }
    )
    assert legacy.dominant_speaker_x is None
    assert legacy.screen_recording_ratio == 0.0


def test_scene_map_load_none_cases(tmp_path: Path) -> None:
    from vf_core.scene_map import load_scene_map

    job = JobState(
        job_id="job-scene",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
    )
    assert load_scene_map(job) is None
    assert load_scene_map(tmp_path / "missing.json") is None


def test_compile_envelope_hide_v1_omits_video_clips(
    tmp_path: Path,
) -> None:
    import xml.etree.ElementTree as _ET

    from vf_core.kdenlive import validate_kdenlive_file

    base, _path = _base_timeline(tmp_path)
    source = Path(base.source_video)

    def _entry_count(hide: bool) -> tuple[int, bool]:
        job, job_path = _job_state(
            tmp_path,
            base_timeline_path=_path,
            source_video=source,
        )
        job = job.model_copy(update={"hide_v1": hide})
        write_json_atomic(job_path, job)
        out = compile_envelope_kdenlive(job_path, tmp_path / f"out_{hide}.kdenlive")
        report = validate_kdenlive_file(out)
        root = _ET.parse(out).getroot()
        total = sum(
            len(playlist.findall("entry"))
            for playlist in root.iter("playlist")
            if str(playlist.get("id") or "").startswith("playlist")
        )
        return total, bool(report.get("ok"))

    visible_total, visible_ok = _entry_count(False)
    hidden_total, hidden_ok = _entry_count(True)
    assert visible_ok is True
    assert hidden_ok is True
    # Base fixture has 2 clips on both A1 and V1: hiding V1 drops
    # exactly the 2 video entries, keeping the 2 audio entries.
    assert hidden_total == visible_total - 2
    assert hidden_total == 2


def test_broll_guide_comment_word_boundary_quotes() -> None:
    from vf_core.envelope import _broll_guide_comment

    long_query = "doctor using artificial intelligence tools in a modern hospital ward environment"
    comment = _broll_guide_comment("pixabay", long_query)
    assert len(comment) <= 60
    assert comment.endswith('"')
    assert not comment.split('"')[1].endswith("artificia")
    assert _broll_guide_comment("pexels", "city night") == ('B-roll [pexels] "city night"')
    assert _broll_guide_comment("local", "") == "B-roll [local]"


def test_glued_broll_v2_seam_has_no_black_fade(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    second = tmp_path / "second.mp4"
    second.write_bytes(b"second")
    fade_meta = {
        "video_fade_in_frames": 12,
        "video_fade_out_frames": 12,
    }
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=5.0,
                duration_sec=5.0,
                z_hint=10,
                meta=dict(fade_meta),
            ),
            AssetEntry(
                asset_id="second",
                stage="broll",
                kind="video",
                path=str(second),
                start_sec=5.0,
                end_sec=10.0,
                duration_sec=5.0,
                z_hint=10,
                meta=dict(fade_meta),
            ),
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    output = tmp_path / "glued_broll.kdenlive"
    compile_envelope_kdenlive(job_path, output)

    root = ET.parse(output).getroot()

    def _property_text(element, name: str) -> str:
        for prop in element.findall("property"):
            if prop.get("name") == name:
                return prop.text or ""
        return ""

    chains = {chain.get("id"): _property_text(chain, "resource") for chain in root.findall("chain")}
    fades_by_file: dict[str, list[str]] = {}
    for entry in root.findall(".//playlist/entry"):
        resource = chains.get(entry.get("producer") or "", "")
        name = Path(resource).name
        if name not in {"first.mp4", "second.mp4"}:
            continue
        fade_ids = [_property_text(item, "kdenlive_id") for item in entry.findall("filter")]
        collected = fades_by_file.setdefault(name, [])
        for item in fade_ids:
            if item in {"fade_from_black", "fade_to_black"} and (item not in collected):
                collected.append(item)
    assert fades_by_file.get("first.mp4") == ["fade_from_black"]
    assert fades_by_file.get("second.mp4") == ["fade_to_black"]


def test_hide_v1_closes_small_broll_gap_and_utf8_guides(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    second = tmp_path / "second.mp4"
    second.write_bytes(b"second")
    fade_meta = {
        "video_fade_in_frames": 12,
        "video_fade_out_frames": 12,
    }
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=5.0,
                duration_sec=5.0,
                z_hint=10,
                meta=dict(fade_meta),
            ),
            AssetEntry(
                asset_id="second",
                stage="broll",
                kind="video",
                path=str(second),
                start_sec=5.1,
                end_sec=10.0,
                duration_sec=4.9,
                z_hint=10,
                meta=dict(fade_meta),
            ),
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    job = read_json_model(job_path, JobState).model_copy(update={"hide_v1": True})
    write_json_atomic(job_path, job)
    output = tmp_path / "dark_gap.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    blanks = [
        blank.get("length")
        for blank in root.findall(".//blank")
        if blank.get("length") not in (None, "00:00:00.000")
    ]
    assert blanks == []
    raw = output.read_bytes().decode("utf-8")
    assert "Início" in raw
    assert "InÃ" not in raw


def test_envelope_drops_oversized_qtblend_with_crop(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=5.0,
                duration_sec=5.0,
                z_hint=10,
                meta={
                    "crop": {
                        "left": 656,
                        "right": 656,
                        "top": 0,
                        "bottom": 0,
                    },
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -1571,
                            "y": 0,
                            "width": 3413,
                            "height": 1920,
                        }
                    ],
                },
            )
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    output = tmp_path / "double_crop.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    raw = output.read_text(encoding="utf-8")
    assert "avfilter.crop" in raw
    assert "3413" in raw


def test_scene_map_subdivides_long_segment_by_classification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace as _NS

    import numpy as _np

    from vf_core import scene_map as scene_module
    from vf_core.scene_map import build_scene_map

    class _FakeCapture:
        def __init__(self, _path: str) -> None:
            self.position = 0

        def isOpened(self) -> bool:
            return True

        def set(self, _prop: int, value: float) -> bool:
            self.position = int(value)
            return True

        def read(self):
            frame = _np.zeros((360, 640, 3), dtype=_np.uint8)
            frame[0, 0, 0] = self.position // 30
            return True, frame

        def release(self) -> None:
            return None

    monkeypatch.setattr(
        scene_module,
        "_import_cv2",
        lambda: _NS(VideoCapture=_FakeCapture, CAP_PROP_POS_FRAMES=5),
    )

    def _fake_detect(_cv2: object, frame: object):
        sec = int(frame[0, 0, 0])  # type: ignore[index]
        if sec < 9:
            return 0.73, 0.5, 0.2, 0.2, True
        return 0.5, 0.5, 0.0, 0.0, False

    def _fake_density(_cv2: object, frame: object) -> float:
        sec = int(frame[0, 0, 0])  # type: ignore[index]
        return 0.01 if sec < 9 else 0.2

    monkeypatch.setattr(scene_module, "_detect_face", _fake_detect)
    monkeypatch.setattr(scene_module, "_edge_density", _fake_density)
    video = tmp_path / "source.mp4"
    video.write_bytes(b"fake")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=18 * 30,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video),
        edited_duration_sec=18.0,
        profile=_profile(),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video),
                kind="video",
                duration_frames=18 * 30,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    scene_map = build_scene_map(base, tmp_path / "scene_map.json")
    assert len(scene_map.segments) == 2
    first, second = scene_map.segments
    assert first.is_screen_recording is False
    assert first.cx == pytest.approx(0.73)
    assert second.is_screen_recording is True
    assert second.start_sec == pytest.approx(9.0)
    assert second.end_sec == pytest.approx(18.0)


def test_apply_v1_camera_fx_composes_over_base_cover_transform() -> None:
    profile = KdenliveProfile(width=1080, height=1920, fps_num=30, fps_den=1)
    base_clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=90,
        transform_keyframes=[
            {
                "frame_offset": 0,
                "x": -1166,
                "y": 0,
                "width": 3413,
                "height": 1920,
            }
        ],
    )
    track = KdenliveTrackSpec(name="V1", kind="video", clips=[base_clip])
    fx = [
        {
            "start_sec": 0.0,
            "end_sec": 3.0,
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

    result = _apply_v1_camera_fx(track, fx, profile)

    widths = [
        clip.transform_keyframes[0].width for clip in result.clips if clip.transform_keyframes
    ]
    assert widths
    assert all(3820 <= width <= 3826 for width in widths)
    assert all(width != 1210 for width in widths)


def test_camera_fx_skipped_under_v2_in_compiled_envelope(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"broll")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=10,
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 1.0,
                    "end_sec": 3.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -40,
                            "y": 0,
                            "width": 1360,
                            "height": 720,
                        }
                    ],
                }
            ]
        },
    )
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )

    output = tmp_path / "fx_under_broll.kdenlive"
    compile_envelope_kdenlive(job_path, output)

    raw = output.read_text(encoding="utf-8")
    assert "1360" not in raw


def test_strip_glued_v2_fades_hide_v1_widens_seam_window() -> None:
    from vf_core.envelope import _strip_glued_v2_fades

    def _entry(asset_id: str, start: float, end: float) -> AssetEntry:
        return AssetEntry(
            asset_id=asset_id,
            stage="broll",
            kind="video",
            path=f"/tmp/{asset_id}.mp4",
            start_sec=start,
            end_sec=end,
            duration_sec=end - start,
            z_hint=10,
            meta={
                "video_fade_in_frames": 15,
                "video_fade_out_frames": 15,
            },
        )

    entries = [
        ("broll", _entry("first", 0.0, 2.0)),
        ("broll", _entry("second", 2.2, 4.0)),
    ]
    stripped = _strip_glued_v2_fades(entries, hide_v1=True)

    assert stripped[0][1].meta["video_fade_out_frames"] == 0
    assert stripped[1][1].meta["video_fade_in_frames"] == 0
    # Outer fades survive.
    assert stripped[0][1].meta["video_fade_in_frames"] == 15
    assert stripped[1][1].meta["video_fade_out_frames"] == 15

def _track_name_for_resource(root: ET.Element, filename: str) -> str:
    playlist_id, _entry = _entry_for_resource(root, filename)
    tractor = _tractor_for_playlist(root, playlist_id)
    return _xml_property(tractor, "kdenlive:track_name")


def test_envelope_semantic_track_names_for_broll_motion_and_pip(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_media = tmp_path / "semantic_broll.mp4"
    motion_media = tmp_path / "semantic_lower_third.webm"
    pip_media = tmp_path / "semantic_facepip.mp4"
    for media in (broll_media, motion_media, pip_media):
        media.write_bytes(b"semantic media")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="broll_main",
                stage="broll",
                kind="video",
                path=str(broll_media),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=10,
            ),
            AssetEntry(
                asset_id="face_pip",
                stage="broll",
                kind="video",
                path=str(pip_media),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=20,
                meta={"role": "face_pip"},
            ),
        ],
    )
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="lower_third",
                stage="motion",
                kind="video",
                path=str(motion_media),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=10,
                meta={"template": "lower_third"},
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    output = tmp_path / "semantic_tracks.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["video_tracks"] == 4

    root = ET.parse(output).getroot()
    track_names = sorted(
        _xml_property(tractor, "kdenlive:track_name")
        for tractor in root.findall("tractor")
        if any(track.get("hide") for track in tractor.findall("track"))
    )
    assert track_names == [
        "A1 Voz",
        "V1 Principal",
        "V2 B-Roll",
        "V3 Motion",
        "V4 PiP",
    ]
    assert _track_name_for_resource(root, "semantic_broll.mp4") == "V2 B-Roll"
    assert _track_name_for_resource(root, "semantic_lower_third.webm") == "V3 Motion"
    assert _track_name_for_resource(root, "semantic_facepip.mp4") == "V4 PiP"
    assert "V6" not in track_names

    motion_only = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="motion_only",
                stage="motion",
                kind="video",
                path=str(motion_media),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=10,
                meta={"template": "lower_third"},
            )
        ],
    )
    motion_only_path = _write_manifest(tmp_path, "motion_only.json", motion_only)
    _job2, job2_path = _job_state(
        tmp_path / "motion_only",
        base_timeline_path=base_path,
        source_video=source,
        manifests={"motion": str(motion_only_path)},
    )
    output2 = tmp_path / "motion_only.kdenlive"
    compile_envelope_kdenlive(job2_path, output2)
    root2 = ET.parse(output2).getroot()
    names2 = sorted(
        _xml_property(tractor, "kdenlive:track_name")
        for tractor in root2.findall("tractor")
        if any(track.get("hide") for track in tractor.findall("track"))
    )
    assert names2 == ["A1 Voz", "V1 Principal", "V3 Motion"]
    assert _track_name_for_resource(root2, "semantic_lower_third.webm") == "V3 Motion"
    assert "V4 PiP" not in names2

    overlapping_pip = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="narrator_pip",
                stage="broll",
                kind="video",
                path=str(pip_media),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=20,
                meta={"role": "narrator_pip"},
            ),
            AssetEntry(
                asset_id="face_pip_2",
                stage="broll",
                kind="video",
                path=str(tmp_path / "semantic_facepip_2.mp4"),
                start_sec=0.5,
                end_sec=1.5,
                duration_sec=1.0,
                z_hint=20,
                meta={"role": "face_pip"},
            ),
        ],
    )
    (tmp_path / "semantic_facepip_2.mp4").write_bytes(b"semantic pip 2")
    overlapping_path = _write_manifest(tmp_path, "overlapping_pip.json", overlapping_pip)
    _job3, job3_path = _job_state(
        tmp_path / "overlapping",
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(overlapping_path)},
    )
    output3 = tmp_path / "overlapping_pip.kdenlive"
    compile_envelope_kdenlive(job3_path, output3)
    root3 = ET.parse(output3).getroot()
    names3 = sorted(
        _xml_property(tractor, "kdenlive:track_name")
        for tractor in root3.findall("tractor")
        if any(track.get("hide") for track in tractor.findall("track"))
    )
    assert "V4 PiP" in names3
    assert "V4b PiP" in names3
    assert all(not name.startswith("V6") for name in names3)


def test_apply_v1_camera_fx_covers_micro_clips_and_smooths_drop_out() -> None:
    profile = _profile()

    def _clip(start: int, duration: int, source: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=source,
            duration_frames=duration,
            av_group_key="cut",
        )

    track = KdenliveTrackSpec(
        name="V1",
        kind="video",
        clips=[
            _clip(0, 30, 0),
            _clip(30, 24, 30),
            _clip(54, 24, 54),
            _clip(78, 30, 78),
            _clip(108, 60, 108),
        ],
    )
    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 134,
            "x": -64,
            "y": -36,
            "width": 1408,
            "height": 792,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    result = _apply_v1_camera_fx(
        track,
        [
            {
                "start_sec": 0.5,
                "end_sec": 5.0,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    assert sum(clip.duration_frames for clip in result.clips) == 168
    covering = [
        clip
        for clip in result.clips
        if clip.timeline_in_frame < 150
        and clip.timeline_in_frame + clip.duration_frames > 15
    ]
    assert len(covering) == 5
    assert all(clip.transform_keyframes for clip in covering)
    micro_clips = [
        clip
        for clip in result.clips
        if clip.timeline_in_frame in {30, 54} and clip.duration_frames == 24
    ]
    assert len(micro_clips) == 2
    for micro in micro_clips:
        assert micro.transform_keyframes
        assert micro.transform_keyframes[0].width > profile.width

    drop_out_keyframes = [
        {
            "frame_offset": 0,
            "x": -90,
            "y": -50,
            "width": 1460,
            "height": 820,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 89,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    orphan_track = KdenliveTrackSpec(
        name="V1",
        kind="video",
        clips=[_clip(0, 90, 0)],
    )
    orphan = _apply_v1_camera_fx(
        orphan_track,
        [
            {
                "start_sec": 0.0,
                "end_sec": 3.0,
                "effect": "drop_out",
                "keyframes": drop_out_keyframes,
            }
        ],
        profile,
    )
    assert orphan.clips[0].transform_keyframes
    first = orphan.clips[0].transform_keyframes[0]
    assert (first.x, first.y, first.width, first.height) == (
        0,
        0,
        profile.width,
        profile.height,
    )
    assert any(
        keyframe.width > profile.width
        for keyframe in orphan.clips[0].transform_keyframes
    )

    drop_in_keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 44,
            "x": -90,
            "y": -50,
            "width": 1460,
            "height": 820,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    paired = _apply_v1_camera_fx(
        KdenliveTrackSpec(
            name="V1",
            kind="video",
            clips=[_clip(0, 90, 0)],
        ),
        [
            {
                "start_sec": 0.0,
                "end_sec": 1.5,
                "effect": "drop_in",
                "keyframes": drop_in_keyframes,
            },
            {
                "start_sec": 1.5,
                "end_sec": 3.0,
                "effect": "drop_out",
                "keyframes": drop_out_keyframes,
            },
        ],
        profile,
    )
    drop_out_clip = next(
        clip
        for clip in paired.clips
        if clip.timeline_in_frame == 45
    )
    assert drop_out_clip.transform_keyframes
    assert drop_out_clip.transform_keyframes[0].width > profile.width



def test_apply_v1_camera_fx_heals_flash_gap_and_audits_clean(
    tmp_path: Path,
) -> None:
    from vf_core.envelope import _heal_camera_fx_flash_gaps
    from vf_core.results_audit import audit_kdenlive_xml

    profile = KdenliveProfile(
        width=1280,
        height=720,
        fps_num=25,
        fps_den=1,
    )
    source = tmp_path / "gap_source.mp4"
    source.write_bytes(b"gap source")
    clip_specs = [
        (0, 30, 0),
        (30, 30, 30),
        (60, 37, 60),
        (97, 30, 97),
        (127, 30, 127),
    ]
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=source_in,
            duration_frames=duration,
            av_group_key=f"cut-{index}",
        )
        for index, (start, duration, source_in) in enumerate(clip_specs)
    ]
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=round(157 / 25, 6),
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=157,
                width=1280,
                height=720,
                fps_num=25,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    camera_items = [
        {
            "start_sec": 10 / 25,
            "end_sec": 60 / 25,
            "effect": "zoom_in",
            "keyframes": [
                {
                    "frame_offset": 0,
                    "x": 0,
                    "y": 0,
                    "width": 1280,
                    "height": 720,
                },
                {
                    "frame_offset": 200,
                    "x": -64,
                    "y": -36,
                    "width": 1408,
                    "height": 792,
                },
            ],
        },
        {
            "start_sec": 97 / 25,
            "end_sec": 150 / 25,
            "effect": "zoom_out",
            "keyframes": [
                {
                    "frame_offset": 0,
                    "x": -64,
                    "y": -36,
                    "width": 1408,
                    "height": 792,
                },
                {
                    "frame_offset": 200,
                    "x": 0,
                    "y": 0,
                    "width": 1280,
                    "height": 720,
                },
            ],
        },
    ]
    applied = _apply_v1_camera_fx(
        timeline.tracks[1],
        camera_items,
        profile,
    )
    central = [
        clip
        for clip in applied.clips
        if clip.timeline_in_frame == 60
        and clip.duration_frames == 37
    ]
    assert central
    assert central[0].transform_keyframes
    assert central[0].transform_keyframes[0].frame_offset == 0
    assert central[0].transform_keyframes[-1].frame_offset == 36

    base_path = tmp_path / "base_gap.json"
    write_json_atomic(base_path, timeline)
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[],
        meta={"v1_camera_fx": camera_items},
    )
    motion_path = _write_manifest(tmp_path, "motion_gap.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"motion": str(motion_path)},
    )
    output = tmp_path / "gap.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    findings = audit_kdenlive_xml(output)
    assert "camera_fx_flash_gap" not in {
        str(item.get("code") or "") for item in findings
    }

    def _clip(start: int, duration: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=start,
            duration_frames=duration,
        )

    start_rect = KdenliveTransformKeyframe.model_validate(
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
        }
    )
    end_rect = KdenliveTransformKeyframe.model_validate(
        {
            "frame_offset": 0,
            "x": -64,
            "y": -36,
            "width": 1408,
            "height": 792,
        }
    )
    transformed_prev = _clip(0, 30).model_copy(
        update={"transform_keyframes": [start_rect]}
    )
    transformed_next = _clip(150, 30).model_copy(
        update={"transform_keyframes": [end_rect]}
    )
    run_result = _heal_camera_fx_flash_gaps(
        [
            transformed_prev,
            _clip(30, 15),
            _clip(45, 15),
            transformed_next,
        ],
        profile,
    )
    assert all(
        run_result[index].transform_keyframes
        for index in (1, 2)
    )
    single_frame = _heal_camera_fx_flash_gaps(
        [
            transformed_prev,
            _clip(30, 1),
            _clip(31, 119).model_copy(
                update={"transform_keyframes": [end_rect]}
            ),
        ],
        profile,
    )
    # Micro clips <= 0.50 s must never receive camera_fx keyframes.
    assert single_frame[1].transform_keyframes == []
    preserved = _heal_camera_fx_flash_gaps(
        [
            transformed_prev,
            _clip(30, 80),
            _clip(110, 40).model_copy(
                update={"transform_keyframes": [end_rect]}
            ),
        ],
        profile,
    )
    assert not preserved[1].transform_keyframes


def test_v1_camera_fx_drops_identity_qtblend_and_hide_v1_has_none(
    tmp_path: Path,
) -> None:
    profile = _profile()

    def _clip(start: int, duration: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=start,
            duration_frames=duration,
        )

    identity_keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": profile.width,
            "height": profile.height,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 29,
            "x": 0,
            "y": 0,
            "width": profile.width,
            "height": profile.height,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    identity_only = _apply_v1_camera_fx(
        KdenliveTrackSpec(
            name="V1",
            kind="video",
            clips=[_clip(0, 30)],
        ),
        [
            {
                "start_sec": 0.0,
                "end_sec": 1.0,
                "effect": "zoom_in",
                "keyframes": identity_keyframes,
            }
        ],
        profile,
    )
    assert all(not clip.transform_keyframes for clip in identity_only.clips)

    crossing = _apply_v1_camera_fx(
        KdenliveTrackSpec(
            name="V1",
            kind="video",
            clips=[_clip(0, 30), _clip(30, 30)],
        ),
        [
            {
                "start_sec": 0.0,
                "end_sec": 2.0,
                "effect": "snap_zoom_out",
                "keyframes": [
                    {
                        "frame_offset": 0,
                        "x": 0,
                        "y": 0,
                        "width": profile.width,
                        "height": profile.height,
                        "opacity": 1.0,
                        "rotation": 0.0,
                    },
                    {
                        "frame_offset": 10,
                        "x": -90,
                        "y": -50,
                        "width": 1460,
                        "height": 820,
                        "opacity": 1.0,
                        "rotation": 0.0,
                    },
                    {
                        "frame_offset": 20,
                        "x": 0,
                        "y": 0,
                        "width": profile.width,
                        "height": profile.height,
                        "opacity": 1.0,
                        "rotation": 0.0,
                    },
                    {
                        "frame_offset": 59,
                        "x": 0,
                        "y": 0,
                        "width": profile.width,
                        "height": profile.height,
                        "opacity": 1.0,
                        "rotation": 0.0,
                    },
                ],
            }
        ],
        profile,
    )
    assert sum(clip.duration_frames for clip in crossing.clips) == 60
    tail_clips = [
        clip
        for clip in crossing.clips
        if clip.timeline_in_frame >= 30
    ]
    assert tail_clips
    assert all(not clip.transform_keyframes for clip in tail_clips)

    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                    "effect": "snap_zoom_out",
                    "keyframes": identity_keyframes,
                }
            ]
        },
    )
    motion_path = _write_manifest(tmp_path, "identity_motion.json", motion)
    job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"motion": str(motion_path)},
    )
    visible = tmp_path / "identity_fx.kdenlive"
    compile_envelope_kdenlive(job_path, visible)
    visible_root = ET.parse(visible).getroot()
    assert not [
        props
        for entry in visible_root.findall(".//playlist/entry")
        for props in _filter_props(entry)
        if props.get("mlt_service") == "qtblend"
    ]

    hidden_job = read_json_model(job_path, JobState).model_copy(
        update={"hide_v1": True}
    )
    write_json_atomic(job_path, hidden_job)
    hidden_motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -40,
                            "y": 0,
                            "width": 1360,
                            "height": 720,
                            "opacity": 1.0,
                            "rotation": 0.0,
                        }
                    ],
                }
            ]
        },
    )
    hidden_manifest = _write_manifest(
        tmp_path,
        "hidden_motion.json",
        hidden_motion,
    )
    hidden_job = read_json_model(job_path, JobState).model_copy(
        update={"manifests": {"motion": str(hidden_manifest)}}
    )
    write_json_atomic(job_path, hidden_job)
    hidden = tmp_path / "hidden_fx.kdenlive"
    compile_envelope_kdenlive(job_path, hidden)
    hidden_root = ET.parse(hidden).getroot()
    assert not [
        props
        for entry in hidden_root.findall(".//playlist/entry")
        for props in _filter_props(entry)
        if props.get("mlt_service") == "qtblend"
    ]


def test_pip_drops_residual_micro_segment_under_035s(
    tmp_path: Path,
) -> None:
    from vf_core.envelope import _synthesize_broll_pip_entries

    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_path = tmp_path / "pip_broll.mp4"
    broll_path.write_bytes(b"broll")
    broll = AssetEntry(
        asset_id="narrator_broll",
        stage="broll",
        kind="video",
        path=str(broll_path),
        start_sec=1.85,
        end_sec=3.0,
        duration_sec=1.15,
        z_hint=10,
        approved=True,
        meta={"pip_narrator": True, "pip_corner": "top_right"},
    )
    job, _job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={},
    )
    entries = _synthesize_broll_pip_entries(
        timeline,
        job,
        [("broll", broll)],
    )
    pips = [
        entry
        for _stage, entry in entries
        if entry.meta.get("narrator_pip") is True
    ]
    assert len(pips) == 1
    assert pips[0].start_sec == pytest.approx(2.0)
    assert pips[0].end_sec == pytest.approx(3.0)
    assert pips[0].duration_sec >= 0.35


def test_pip_fades_and_crop_follow_scene_dominant_speaker_x(
    tmp_path: Path,
) -> None:
    from vf_core.envelope import _synthesize_broll_pip_entries
    from vf_core.scene_map import SceneMap

    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_path = tmp_path / "pip_fade_broll.mp4"
    broll_path.write_bytes(b"broll")
    broll = AssetEntry(
        asset_id="narrator_fade_broll",
        stage="broll",
        kind="video",
        path=str(broll_path),
        start_sec=1.5,
        end_sec=3.0,
        duration_sec=1.5,
        z_hint=10,
        approved=True,
        meta={"pip_narrator": True, "pip_corner": "top_right"},
    )
    manifest = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[broll],
    )
    manifest_path = _write_manifest(tmp_path, "pip_fade.json", manifest)
    scene_map = SceneMap(
        source_video=str(source),
        segments=[],
    ).model_copy(update={"dominant_speaker_x": 0.72})
    scene_path = tmp_path / "pip_scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    job = job.model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)

    entries = _synthesize_broll_pip_entries(
        timeline,
        job,
        [("broll", broll)],
    )
    pips = [
        entry
        for _stage, entry in entries
        if entry.meta.get("narrator_pip") is True
    ]
    assert len(pips) == 2
    first_meta = dict(pips[0].meta)
    last_meta = dict(pips[1].meta)
    assert int(first_meta.get("video_fade_in_frames") or 0) > 0
    assert int(first_meta.get("video_fade_out_frames") or 0) == 0
    assert int(last_meta.get("video_fade_in_frames") or 0) == 0
    assert int(last_meta.get("video_fade_out_frames") or 0) > 0
    crop = dict(first_meta["crop"])
    src_w = int(first_meta.get("width") or timeline.profile.width)
    crop_w = src_w - int(crop["left"]) - int(crop["right"])
    expected_x = max(
        0,
        min(
            src_w - crop_w,
            int(round(0.72 * src_w - crop_w / 2.0)),
        ),
    )
    assert int(crop["left"]) == expected_x
    assert expected_x > (src_w - crop_w) // 2

    output = tmp_path / "pip_fade.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    assert validate_kdenlive_file(output)["ok"] is True
    root = ET.parse(output).getroot()
    pip_playlist_ids = [
        str(playlist.get("id") or "")
        for playlist in root.findall("playlist")
        if str(playlist.get("id") or "") != "main_bin"
        and _xml_property(
            _tractor_for_playlist(root, str(playlist.get("id") or "")),
            "kdenlive:track_name",
        )
        == "V4 PiP"
    ]
    assert pip_playlist_ids
    pip_playlist = root.find(f"playlist[@id='{pip_playlist_ids[0]}']")
    assert pip_playlist is not None
    pip_entries = pip_playlist.findall("entry")
    assert len(pip_entries) == 2
    first_ids = {
        props.get("kdenlive_id") or props.get("mlt_service")
        for props in _filter_props(pip_entries[0])
    }
    last_ids = {
        props.get("kdenlive_id") or props.get("mlt_service")
        for props in _filter_props(pip_entries[1])
    }
    assert "fade_from_black" in first_ids
    assert "fade_to_black" not in first_ids
    assert "fade_to_black" in last_ids
    assert "fade_from_black" not in last_ids
    for entry in pip_entries:
        crop_filters = [
            props
            for props in _filter_props(entry)
            if props.get("mlt_service") == "avfilter.crop"
        ]
        assert len(crop_filters) == 1
        assert int(crop_filters[0].get("av.x") or 0) == expected_x


def test_apply_v1_camera_fx_rejects_windows_with_gap_below_2s() -> None:
    from vf_core.envelope import _apply_v1_camera_fx
    from vf_core.kdenlive import KdenliveClipItem, KdenliveTrackSpec

    profile = _profile()
    track = KdenliveTrackSpec(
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
    )
    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 24,
            "x": -40,
            "y": 0,
            "width": 1360,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    result = _apply_v1_camera_fx(
        track,
        [
            {
                "start_sec": 0.0,
                "end_sec": 1.0,
                "effect": "zoom_in",
                "keyframes": keyframes,
            },
            {
                "start_sec": 1.0 + 1.0 / 30.0,
                "end_sec": 2.0,
                "effect": "pan_left",
                "keyframes": keyframes,
            },
        ],
        profile,
    )
    assert result.clips[0].transform_keyframes
    assert all(
        not clip.transform_keyframes
        for clip in result.clips
        if clip.timeline_in_frame >= 30
    )
    assert sum(clip.duration_frames for clip in result.clips) == 120


def test_envelope_safe_area_guide_follows_profile_orientation(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import safe_area_for

    profile = KdenliveProfile(
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
    )
    source = tmp_path / "portrait_source.mp4"
    source.write_bytes(b"portrait source")
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=30,
        width=1080,
        height=1920,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=30,
        )
    ]
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=1.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "portrait_base.json"
    write_json_atomic(base_path, timeline)
    job = JobState(
        job_id="portrait-guide",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_timeline_path=str(base_path),
        aspect_preset="landscape_16_9",
        safe_area=safe_area_for("landscape_16_9"),
        completed_stages=["cut"],
    )
    job_path = tmp_path / "portrait_job.json"
    write_json_atomic(job_path, job)
    output = tmp_path / "portrait_guide.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    guides_raw = ""
    for prop in root.iter("property"):
        if prop.get("name") == "kdenlive:sequenceproperties.guides":
            guides_raw = prop.text or ""
            break
    assert guides_raw
    guides = json.loads(guides_raw)
    safe_comments = [
        str(guide.get("comment") or "")
        for guide in guides
        if "safe_area" in str(guide.get("comment") or "")
    ]
    assert safe_comments
    assert any(comment.startswith("safe_area portrait_9_16 ") for comment in safe_comments)
    assert all(
        "safe_area landscape_16_9" not in comment
        for comment in safe_comments
    )


def test_apply_v1_camera_fx_never_creates_sliver_under_045s() -> None:
    profile = _profile()
    min_frames = int(math.ceil(0.45 * 30.0))

    def _clip(start: int, duration: int, source: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=source,
            duration_frames=duration,
            av_group_key="cut",
        )

    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": profile.width,
            "height": profile.height,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 30,
            "x": -64,
            "y": -36,
            "width": 1408,
            "height": 792,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    near_start = _apply_v1_camera_fx(
        KdenliveTrackSpec(
            name="V1",
            kind="video",
            clips=[_clip(0, 60, 0), _clip(60, 60, 60)],
        ),
        [
            {
                "start_sec": 0.217,
                "end_sec": 2.5,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    assert sum(clip.duration_frames for clip in near_start.clips) == 120
    assert all(
        clip.duration_frames >= min_frames for clip in near_start.clips
    )

    spill = _apply_v1_camera_fx(
        KdenliveTrackSpec(
            name="V1",
            kind="video",
            clips=[_clip(0, 90, 0), _clip(90, 60, 90)],
        ),
        [
            {
                "start_sec": 0.0,
                "end_sec": 3.1,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    assert [clip.duration_frames for clip in spill.clips] == [90, 60]
    assert spill.clips[0].transform_keyframes
    assert not spill.clips[1].transform_keyframes

    tiny_original = [_clip(0, 10, 0)]
    short_clip = _apply_v1_camera_fx(
        KdenliveTrackSpec(
            name="V1",
            kind="video",
            clips=tiny_original,
        ),
        [
            {
                "start_sec": 0.0,
                "end_sec": 0.3,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    assert [clip.duration_frames for clip in short_clip.clips] == [10]
    assert not short_clip.clips[0].transform_keyframes


def test_v2_broll_drops_identity_qtblend(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_file = tmp_path / "identity_broll.mp4"
    broll_file.write_bytes(b"identity broll")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="identity_broll",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=10,
                meta={
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                            "opacity": 1.0,
                            "rotation": 0.0,
                        }
                    ]
                },
            )
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll_identity.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    output = tmp_path / "identity_broll.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    assert validate_kdenlive_file(output)["ok"] is True
    root = ET.parse(output).getroot()
    _playlist, entry = _entry_for_resource(root, "identity_broll.mp4")
    assert not [
        props
        for props in _filter_props(entry)
        if props.get("mlt_service") == "qtblend"
    ]
