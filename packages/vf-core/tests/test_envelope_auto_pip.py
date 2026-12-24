"""Fase 2: síntese automática de PiP V3 sincronizado em B-rolls."""

from __future__ import annotations

import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from vf_core.contracts import (
    AssetEntry,
    JobState,
    StageManifest,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    _synthesize_broll_pip_entries,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)


def _profile() -> KdenliveProfile:
    return KdenliveProfile(width=1280, height=720, fps_num=30, fps_den=1)


def _make_video(path: Path, *, size: str = "640x360", seconds: float = 1.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={size}:rate=30:duration={seconds}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=60.0,
        stage="phase2_test_video",
    )
    return path


def _base_timeline(
    tmp_path: Path,
    *,
    source: Path,
) -> tuple[BaseTimeline, Path]:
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
            source_in_frame=0,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=90,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    base = BaseTimeline(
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
    write_json_atomic(path, base)
    return base, path


def _job(
    tmp_path: Path,
    *,
    source: Path,
    base_path: Path,
    assets: list[AssetEntry],
    hide_v1: bool = False,
) -> tuple[JobState, Path]:
    manifest = StageManifest(
        stage="broll",
        base_video=str(source),
        assets=assets,
        created_at_utc="2026-12-19T00:00:00Z",
    )
    manifest_path = tmp_path / "manifests" / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = JobState(
        job_id="phase2-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        hide_v1=hide_v1,
        completed_stages=["cut"],
        manifests={"broll": str(manifest_path)},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job, job_path


def _broll_entry(
    path: Path,
    *,
    meta: dict[str, object] | None = None,
    start_sec: float = 1.0,
    end_sec: float = 3.0,
) -> AssetEntry:
    return AssetEntry(
        asset_id="b1",
        stage="broll",
        kind="video",
        path=str(path),
        start_sec=start_sec,
        end_sec=end_sec,
        duration_sec=end_sec - start_sec,
        z_hint=10,
        approved=True,
        meta={"pip_narrator": True, "pip_corner": "top_right", **(meta or {})},
    )


def test_synthesizes_v3_pip_across_decup_cut_and_preserves_v2(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll.mp4"
    broll_path.write_bytes(b"broll")
    base, base_path = _base_timeline(tmp_path, source=source)
    broll = _broll_entry(broll_path)
    job, job_path = _job(
        tmp_path, source=source, base_path=base_path, assets=[broll]
    )

    entries = _synthesize_broll_pip_entries(
        base,
        job,
        [("broll", broll)],
    )
    pips = [
        entry
        for stage, entry in entries
        if stage == "broll" and entry.meta.get("narrator_pip") is True
    ]
    assert len(pips) == 2
    assert [(pip.start_sec, pip.end_sec) for pip in pips] == [
        (1.0, 2.0),
        (2.0, 3.0),
    ]
    assert [pip.meta["source_in_frame"] for pip in pips] == [30, 90]
    for pip in pips:
        assert pip.z_hint == 20
        assert pip.meta["kind"] == "narrator_pip"
        assert pip.meta["allow_broll_overlap"] is True
        assert pip.meta["pip_corner"] == "top_right"
        assert pip.meta["crop"]
        assert pip.meta["transform_keyframes"]
        assert pip.meta["asset_duration_frames"] == (
            int(pip.meta["source_in_frame"])
            + round((pip.end_sec - pip.start_sec) * 30)
        )

    output = tmp_path / "auto_pip.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["video_tracks"] == 3
    # V1(2 decup clips) + V2(1 B-roll intacto) + V3(2 PiP segments).
    assert report["video_clips"] == 5
    xml = output.read_text(encoding="utf-8")
    assert "qtblend" in xml
    assert "avfilter.crop" in xml
    root = ET.parse(output).getroot()
    v2_windows = [
        entry
        for entry in root.findall(".//playlist/entry")
        if entry.find("property[@name='kdenlive:id']") is not None
    ]
    assert v2_windows


def test_multi_source_pip_uses_auxiliary_video_and_face_box(
    tmp_path: Path,
) -> None:
    base_source = tmp_path / "a_roll.mp4"
    base_source.write_bytes(b"base")
    auxiliary = _make_video(tmp_path / "presenter_aux.mp4", size="640x360")
    broll_path = tmp_path / "broll.mp4"
    broll_path.write_bytes(b"broll")
    base, base_path = _base_timeline(tmp_path, source=base_source)
    broll = _broll_entry(
        broll_path,
        start_sec=0.5,
        end_sec=1.5,
        meta={
            "pip_source_path": str(auxiliary),
            "pip_face_box": [0.62, 0.4, 0.2, 0.26],
            "pip_corner": "bottom_left",
        },
    )
    job, _job_path = _job(
        tmp_path, source=base_source, base_path=base_path, assets=[broll]
    )
    entries = _synthesize_broll_pip_entries(
        base,
        job,
        [("broll", broll)],
    )
    pips = [
        entry
        for stage, entry in entries
        if entry.meta.get("narrator_pip") is True
    ]
    assert len(pips) == 1
    pip = pips[0]
    assert Path(pip.path) == auxiliary.resolve()
    assert pip.meta["width"] == 640
    assert pip.meta["height"] == 360
    assert pip.meta["pip_corner"] == "bottom_left"
    assert pip.meta["face_box"] == [0.62, 0.4, 0.2, 0.26]
    assert pip.meta["source_in_frame"] == 15
    assert pip.z_hint == 20


def test_hide_v1_suppresses_pip_synthesis(tmp_path: Path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll.mp4"
    broll_path.write_bytes(b"broll")
    base, base_path = _base_timeline(tmp_path, source=source)
    broll = _broll_entry(broll_path)
    job, job_path = _job(
        tmp_path,
        source=source,
        base_path=base_path,
        assets=[broll],
        hide_v1=True,
    )
    with pytest.warns(RuntimeWarning, match="pip_skipped_hide_v1"):
        entries = _synthesize_broll_pip_entries(base, job, [("broll", broll)])
    assert len(entries) == 1
    with pytest.warns(RuntimeWarning, match="pip_skipped_hide_v1"):
        output = tmp_path / "hidden.kdenlive"
        compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    xml = output.read_text(encoding="utf-8")
    assert "narrator_pip" not in xml
    assert "avfilter.crop" not in xml


def test_existing_v3_overlap_prevents_duplicate(tmp_path: Path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll.mp4"
    broll_path.write_bytes(b"broll")
    base, base_path = _base_timeline(tmp_path, source=source)
    broll = _broll_entry(broll_path, start_sec=1.0, end_sec=3.0)
    existing_v3 = AssetEntry(
        asset_id="explicit_pip",
        stage="broll",
        kind="video",
        path=str(source),
        start_sec=1.0,
        end_sec=3.0,
        duration_sec=2.0,
        z_hint=15,
        approved=True,
        meta={"kind": "narrator_pip", "narrator_pip": True},
    )
    job, job_path = _job(
        tmp_path,
        source=source,
        base_path=base_path,
        assets=[broll, existing_v3],
    )
    entries = _synthesize_broll_pip_entries(
        base,
        job,
        [("broll", broll), ("broll", existing_v3)],
    )
    assert len(entries) == 2
    assert sum(1 for _stage, entry in entries if entry.meta.get("narrator_pip")) == 1
    output = tmp_path / "existing.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["video_tracks"] == 3
    assert report["video_clips"] == 4


def test_pip_split_uses_exact_source_in_out_across_three_cuts(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll.mp4"
    broll_path.write_bytes(b"broll")
    profile = _profile()
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=60,
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=300,
            duration_frames=60,
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=120,
            source_in_frame=600,
            duration_frames=60,
        ),
    ]
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=6.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=1200,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    broll = _broll_entry(
        broll_path,
        start_sec=1.5,
        end_sec=4.5,
        meta={"pip_corner": "top_right"},
    )
    job, job_path = _job(
        tmp_path,
        source=source,
        base_path=base_path,
        assets=[broll],
    )
    entries = _synthesize_broll_pip_entries(
        base,
        job,
        [("broll", broll)],
    )
    pips = [
        entry
        for stage, entry in entries
        if stage == "broll" and entry.meta.get("narrator_pip") is True
    ]
    assert len(pips) == 3
    assert [pip.meta["source_in_frame"] for pip in pips] == [45, 300, 600]
    assert [pip.meta["asset_duration_frames"] for pip in pips] == [
        60,
        360,
        615,
    ]
    assert [(pip.start_sec, pip.end_sec) for pip in pips] == [
        (1.5, 2.0),
        (2.0, 4.0),
        (4.0, 4.5),
    ]
    output = tmp_path / "split_pip.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    assert validate_kdenlive_file(output)["ok"] is True
    root = ET.parse(output).getroot()
    pip_playlists = [
        playlist
        for playlist in root.findall("playlist")
        if playlist.get("id") != "main_bin"
        and any(
            entry.get("in") == "00:00:01.500"
            for entry in playlist.findall("entry")
        )
    ]
    assert len(pip_playlists) == 1
    pip_entries = pip_playlists[0].findall("entry")
    assert [
        (entry.get("in"), entry.get("out")) for entry in pip_entries
    ] == [
        ("00:00:01.500", "00:00:01.967"),
        ("00:00:10.000", "00:00:11.967"),
        ("00:00:20.000", "00:00:20.467"),
    ]


def test_audio_only_pip_source_skips_pip_with_warning(tmp_path: Path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll.mp4"
    broll_path.write_bytes(b"broll")
    audio_path = tmp_path / "narrator.wav"
    with wave.open(str(audio_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 1600)
    base, base_path = _base_timeline(tmp_path, source=source)
    broll = _broll_entry(
        broll_path,
        meta={"pip_source_path": str(audio_path)},
    )
    job, job_path = _job(
        tmp_path, source=source, base_path=base_path, assets=[broll]
    )
    with pytest.warns(RuntimeWarning, match="without_video"):
        entries = _synthesize_broll_pip_entries(base, job, [("broll", broll)])
    assert len(entries) == 1
    output = tmp_path / "audio_pip_source.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    xml = output.read_text(encoding="utf-8")
    assert "narrator_pip" not in xml
    assert "avfilter.crop" not in xml


def test_v4_pip_closer_crop_centered_drawbox_order_and_validation(
    tmp_path: Path,
) -> None:
    import re

    from vf_core.contracts import write_json_atomic
    from vf_core.envelope import _synthesize_broll_pip_entries
    from vf_core.scene_map import SceneMap

    source = tmp_path / "source_1080.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll_1080.mp4"
    broll_path.write_bytes(b"broll")
    profile = KdenliveProfile(
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=120,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=60,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_1080.json"
    write_json_atomic(base_path, base)
    broll = _broll_entry(broll_path, start_sec=1.0, end_sec=3.0)
    manifest = StageManifest(
        stage="broll",
        base_video=str(source),
        assets=[broll],
        created_at_utc="2026-12-19T00:00:00Z",
    )
    manifest_path = tmp_path / "manifests" / "broll_1080.json"
    write_json_atomic(manifest_path, manifest)
    scene_map = SceneMap(
        source_video=str(source),
        segments=[],
        dominant_speaker_x=0.68,
        dominant_speaker_y=0.45,
    )
    scene_path = tmp_path / "scene_1080.json"
    write_json_atomic(scene_path, scene_map)
    job = JobState(
        job_id="phase3-pip-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        scene_map_path=str(scene_path),
        channel_profile="canal_principal",
        completed_stages=["cut"],
        manifests={"broll": str(manifest_path)},
    )
    job_path = tmp_path / "job_1080.json"
    write_json_atomic(job_path, job)

    entries = _synthesize_broll_pip_entries(
        base,
        job,
        [("broll", broll)],
    )
    pips = [
        entry
        for _stage, entry in entries
        if entry.meta.get("narrator_pip") is True
    ]
    assert len(pips) == 2
    expected_x = max(
        0,
        min(
            1920 - 1036,
            int(round(0.68 * 1920 - 1036 / 2.0)),
        ),
    )
    expected_y = max(
        0,
        min(
            1080 - 582,
            int(round(0.45 * 1080 - 582 * 0.42)),
        ),
    )
    assert expected_y > 0
    for pip in pips:
        crop = dict(pip.meta["crop"])
        crop_w = 1920 - int(crop["left"]) - int(crop["right"])
        crop_h = 1080 - int(crop["top"]) - int(crop["bottom"])
        assert (crop_w, crop_h) == (1036, 582)
        assert int(crop["left"]) == expected_x
        assert int(crop["top"]) == expected_y

    output = tmp_path / "pip_1080.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    root = ET.parse(output).getroot()
    playlist_ids: set[str] = set()
    for tractor in root.findall("tractor"):
        props = {
            prop.get("name") or "": prop.text or ""
            for prop in tractor.findall("property")
        }
        if props.get("kdenlive:track_name") != "V4 PiP":
            continue
        playlist_ids.update(
            str(track.get("producer") or "")
            for track in tractor.findall("track")
            if track.get("producer")
        )
    assert playlist_ids
    pip_entries = [
        entry
        for playlist in root.findall("playlist")
        if str(playlist.get("id") or "") in playlist_ids
        for entry in playlist.findall("entry")
    ]
    assert len(pip_entries) == 2
    for entry in pip_entries:
        filters = [
            {
                prop.get("name") or "": prop.text or ""
                for prop in item.findall("property")
            }
            for item in entry.findall("filter")
        ]
        services = [
            props.get("kdenlive_id") or props.get("mlt_service", "")
            for props in filters
        ]
        assert "fade_from_black" in services or "fade_to_black" in services
        fade_service = (
            "fade_from_black"
            if "fade_from_black" in services
            else "fade_to_black"
        )
        assert services.index("avfilter.crop") < services.index(
            "avfilter.drawbox"
        )
        assert services.index("avfilter.drawbox") < services.index(
            fade_service
        )
        assert services.index(fade_service) < services.index("qtblend")
        crop_filter = next(
            props for props in filters
            if props.get("mlt_service") == "avfilter.crop"
        )
        assert int(crop_filter.get("av.w") or 0) <= 1080
        assert int(crop_filter.get("av.w") or 0) == 1036
        assert int(crop_filter.get("av.h") or 0) == 582
        assert int(crop_filter.get("av.x") or 0) == expected_x
        assert int(crop_filter.get("av.y") or 0) == expected_y
        drawbox_filter = next(
            props for props in filters
            if props.get("mlt_service") == "avfilter.drawbox"
        )
        assert int(drawbox_filter.get("av.t") or 0) >= 8
        color = str(drawbox_filter.get("av.color") or "")
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}@0\.95", color)
        assert color == "#F59E0B@0.95"


def test_v4_pip_baked_facepip_skips_duplicate_drawbox(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source_baked.mp4"
    source.write_bytes(b"source")
    base, base_path = _base_timeline(tmp_path, source=source)
    facepip = tmp_path / "short_derived_9x16_facepip_1.mkv"
    facepip.write_bytes(b"baked facepip")
    baked = tmp_path / "semantic_baked_pip.mp4"
    baked.write_bytes(b"baked flag pip")
    broll = AssetEntry(
        asset_id="face_pip",
        stage="broll",
        kind="video",
        path=str(facepip),
        start_sec=1.0,
        end_sec=3.0,
        duration_sec=2.0,
        z_hint=35,
        approved=True,
        meta={"role": "face_pip"},
    )
    baked_flag = AssetEntry(
        asset_id="baked_flag_pip",
        stage="broll",
        kind="video",
        path=str(baked),
        start_sec=0.0,
        end_sec=1.0,
        duration_sec=1.0,
        z_hint=35,
        approved=True,
        meta={"role": "face_pip", "baked_border": True},
    )
    manifest = StageManifest(
        stage="broll",
        base_video=str(source),
        assets=[broll, baked_flag],
        created_at_utc="2026-12-19T00:00:00Z",
    )
    manifest_path = tmp_path / "manifests" / "broll_baked.json"
    write_json_atomic(manifest_path, manifest)
    job = JobState(
        job_id="baked-pip",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        completed_stages=["cut"],
        manifests={"broll": str(manifest_path)},
    )
    job_path = tmp_path / "job_baked.json"
    write_json_atomic(job_path, job)
    output = tmp_path / "baked_pip.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    assert validate_kdenlive_file(output)["ok"] is True
    root = ET.parse(output).getroot()
    pip_playlist_ids = {
        str(track.get("producer") or "")
        for tractor in root.findall("tractor")
        if any(
            prop.get("name") == "kdenlive:track_name"
            and prop.text == "V4 PiP"
            for prop in tractor.findall("property")
        )
        for track in tractor.findall("track")
    }
    pip_entries = [
        entry
        for playlist in root.findall("playlist")
        if str(playlist.get("id") or "") in pip_playlist_ids
        for entry in playlist.findall("entry")
    ]
    assert len(pip_entries) >= 2
    for entry in pip_entries:
        services = [
            prop.text
            for item in entry.findall("filter")
            for prop in item.findall("property")
            if prop.get("name") in {"kdenlive_id", "mlt_service"}
            and prop.text
        ]
        assert "avfilter.drawbox" not in services


def test_v4_pip_crop_geometry_720p_clamps_and_legacy_scene_map() -> None:
    from vf_core.envelope import _apply_pip_scene_crop
    from vf_core.scene_map import SceneMap

    profile = KdenliveProfile(
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    entry = AssetEntry(
        asset_id="narrator_pip",
        stage="broll",
        kind="video",
        path="/tmp/presenter.mp4",
        start_sec=0.0,
        end_sec=1.0,
        duration_sec=1.0,
        z_hint=20,
        approved=True,
        meta={
            "narrator_pip": True,
            "pip": True,
            "width": 1280,
            "height": 720,
            "crop": {"left": 0, "right": 0, "top": 0, "bottom": 0},
        },
    )
    clamped = _apply_pip_scene_crop(
        entry,
        SceneMap(
            source_video="/tmp/presenter.mp4",
            segments=[],
            dominant_speaker_x=0.95,
            dominant_speaker_y=0.05,
        ),
        profile,
    )
    crop = dict(clamped.meta["crop"])
    crop_w = 1280 - int(crop["left"]) - int(crop["right"])
    crop_h = 720 - int(crop["top"]) - int(crop["bottom"])
    assert (crop_w, crop_h) == (692, 388)
    assert int(crop["left"]) == 1280 - 692
    assert int(crop["top"]) == 0
    legacy = _apply_pip_scene_crop(
        entry,
        SceneMap(source_video="/tmp/presenter.mp4", segments=[]),
        profile,
    )
    legacy_crop = dict(legacy.meta["crop"])
    assert int(legacy_crop["top"]) == int(round(0.36 * 720 - 388 * 0.42))
    assert int(legacy_crop["left"]) == int(round(0.50 * 1280 - 692 / 2.0))
