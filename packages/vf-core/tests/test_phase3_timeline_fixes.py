from __future__ import annotations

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
    _apply_v1_camera_fx,
    _synthesize_broll_pip_entries,
    compile_envelope_kdenlive,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)


def test_camera_fx_closes_neutral_at_cut_with_short_remainder() -> None:
    profile = KdenliveProfile(width=1280, height=720, fps_num=30, fps_den=1)
    clip_one = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=56,
        av_group_key="cut-1",
    )
    clip_two = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=56,
        source_in_frame=56,
        duration_frames=64,
        av_group_key="cut-2",
    )
    track = KdenliveTrackSpec(name="V1", kind="video", clips=[clip_one, clip_two])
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
            "frame_offset": 45,
            "x": -64,
            "y": -36,
            "width": 1408,
            "height": 792,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 59,
            "x": 0,
            "y": 0,
            "width": 1280,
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
                "end_sec": 2.0,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    affected = [clip for clip in result.clips if clip.transform_keyframes]
    assert affected
    last_clip = affected[-1]
    assert last_clip.timeline_in_frame == 0
    last_keyframe = last_clip.transform_keyframes[-1]
    assert (
        last_keyframe.x,
        last_keyframe.y,
        last_keyframe.width,
        last_keyframe.height,
    ) == (0, 0, 1280, 720)
    assert last_keyframe.frame_offset == 55


def test_v4_pip_keeps_internal_micro_clip_without_blank_or_fades(
    tmp_path: Path,
) -> None:
    profile = KdenliveProfile(width=1280, height=720, fps_num=60, fps_den=1)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll.mp4"
    broll_path.write_bytes(b"broll")
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=120,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=120,
            source_in_frame=120,
            duration_frames=11,
            av_group_key="cut-micro",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=131,
            source_in_frame=131,
            duration_frames=119,
            av_group_key="cut-3",
        ),
    ]
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=250 / 60.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=250,
                width=1280,
                height=720,
                fps_num=60,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base.json"
    write_json_atomic(base_path, base)
    broll = AssetEntry(
        asset_id="narrator_broll",
        stage="broll",
        kind="video",
        path=str(broll_path),
        start_sec=1.5,
        end_sec=3.5,
        duration_sec=2.0,
        z_hint=10,
        approved=True,
        meta={"pip_narrator": True, "pip_corner": "top_right"},
    )
    manifest = StageManifest(
        stage="broll",
        base_video=str(source),
        assets=[broll],
        created_at_utc="2026-12-19T00:00:00Z",
    )
    manifest_path = tmp_path / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job_path = tmp_path / "job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="micro-pip",
            project_dir=str(tmp_path),
            source_video=str(source),
            base_video=str(source),
            base_timeline_path=str(base_path),
            completed_stages=["cut"],
            manifests={"broll": str(manifest_path)},
        ),
    )
    entries = _synthesize_broll_pip_entries(
        base,
        JobState.model_validate(
            {
                "job_id": "micro-pip",
                "project_dir": str(tmp_path),
                "source_video": str(source),
                "base_video": str(source),
                "base_timeline_path": str(base_path),
                "completed_stages": ["cut"],
                "manifests": {"broll": str(manifest_path)},
            }
        ),
        [("broll", broll)],
    )
    pips = [
        entry
        for _stage, entry in entries
        if entry.meta.get("narrator_pip") is True
    ]
    assert len(pips) == 3
    durations = [round(pip.end_sec - pip.start_sec, 6) for pip in pips]
    assert durations[1] == pytest.approx(11 / 60.0, abs=0.01)
    assert int(pips[0].meta.get("video_fade_in_frames") or 0) > 0
    assert int(pips[0].meta.get("video_fade_out_frames") or 0) == 0
    assert int(pips[1].meta.get("video_fade_in_frames") or 0) == 0
    assert int(pips[1].meta.get("video_fade_out_frames") or 0) == 0
    assert int(pips[2].meta.get("video_fade_in_frames") or 0) == 0
    assert int(pips[2].meta.get("video_fade_out_frames") or 0) > 0

    output = tmp_path / "micro_pip.kdenlive"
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
        if track.get("producer")
    }
    playlists = [
        playlist
        for playlist in root.findall("playlist")
        if str(playlist.get("id") or "") in pip_playlist_ids
        and playlist.findall("entry")
    ]
    assert len(playlists) == 1
    playlist = playlists[0]
    entries_xml = playlist.findall("entry")
    assert len(entries_xml) == 3
    blank_lengths = [
        blank.get("length") for blank in playlist.findall("blank")
    ]
    assert "00:00:00.183" not in blank_lengths
    for child in list(playlist):
        if child.tag != "entry":
            continue
        services = {
            prop.text
            for item in child.findall("filter")
            for prop in item.findall("property")
            if prop.get("name") in {"kdenlive_id", "mlt_service"}
        }
        if child is entries_xml[1]:
            assert "fade_from_black" not in services
            assert "fade_to_black" not in services
