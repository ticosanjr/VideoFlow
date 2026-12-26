"""Deterministic MLT/Kdenlive invariant validator (Phase 1 regressions)."""

from __future__ import annotations

import json
import math
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from vf_audio.ducking import (
    build_ducking_keyframes,
    merge_ducking_windows,
    slice_keyframes_for_clip,
)
from vf_shorts.pipeline import slice_base_timeline

from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    _envelope_guides,
    compile_envelope_kdenlive,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    KdenliveVolumeKeyframe,
    build_slot_ken_burns_keyframes,
    compile_kdenlive_project,
)

# ---------------------------------------------------------------------------
# XML parsing helpers
# ---------------------------------------------------------------------------


def _timecode_seconds(stamp: str) -> float:
    hours, minutes, seconds = str(stamp).strip().split(":")
    return int(hours) * 3600.0 + int(minutes) * 60.0 + float(seconds)


def _timecode_frames(stamp: str, fps: float) -> int:
    return int(round(_timecode_seconds(stamp) * fps))


def _props(element: ET.Element) -> dict[str, str]:
    return {
        str(prop.get("name") or ""): str(prop.text or "")
        for prop in element.findall("property")
    }


def _parse_keyframe_values(raw: str) -> list[tuple[float, str]]:
    values: list[tuple[float, str]] = []
    for part in str(raw or "").split(";"):
        if "=" not in part:
            continue
        stamp, value = part.split("=", 1)
        values.append((_timecode_seconds(stamp), value.strip()))
    return values


def _profile_fps(root: ET.Element) -> float:
    profile = root.find("profile")
    assert profile is not None
    return float(profile.get("frame_rate_num") or 0) / max(
        1.0,
        float(profile.get("frame_rate_den") or 1),
    )


def _assert_strictly_increasing(
    timestamps_frames: list[int],
    *,
    context: str,
) -> None:
    for previous, current in zip(
        timestamps_frames,
        timestamps_frames[1:],
        strict=False,
    ):
        assert current > previous, f"{context}: non-monotonic {timestamps_frames}"


def assert_mlt_keyframe_invariants(root: ET.Element) -> None:
    """Validate every keyframe-property timestamp in an MLT document."""
    fps = _profile_fps(root)
    for playlist in root.findall("playlist"):
        if str(playlist.get("id") or "") == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            in_raw = entry.get("in")
            out_raw = entry.get("out")
            if not in_raw or not out_raw:
                continue
            entry_in = _timecode_frames(in_raw, fps)
            entry_out = _timecode_frames(out_raw, fps)
            assert entry_out >= entry_in
            for filter_element in entry.findall("filter"):
                props = _props(filter_element)
                service = str(
                    props.get("kdenlive_id") or props.get("mlt_service") or ""
                )
                filter_in_raw = filter_element.get("in")
                filter_out_raw = filter_element.get("out")
                if filter_in_raw is not None or filter_out_raw is not None:
                    assert filter_in_raw is not None and filter_out_raw is not None
                    filter_in = _timecode_frames(filter_in_raw, fps)
                    filter_out = _timecode_frames(filter_out_raw, fps)
                    assert filter_out > filter_in, (
                        f"{service}: degenerate filter {filter_in}..{filter_out}"
                    )
                    assert entry_in <= filter_in <= filter_out <= entry_out, (
                        f"{service}: filter outside entry bounds"
                    )
                else:
                    filter_in = None
                    filter_out = None
                for name in ("rect", "rotation"):
                    raw = props.get(name)
                    if not raw or "=" not in raw:
                        continue
                    values = _parse_keyframe_values(raw)
                    frames = [
                        _timecode_frames(
                            part.split("=", 1)[0],
                            fps,
                        )
                        for part in raw.split(";")
                        if "=" in part
                    ]
                    assert values
                    assert all(entry_in <= frame <= entry_out for frame in frames), (
                        f"{service}.{name}: out of entry bounds {frames} "
                        f"outside {entry_in}..{entry_out}"
                    )
                    _assert_strictly_increasing(
                        frames,
                        context=f"{service}.{name}",
                    )
                    assert frames[-1] == entry_out, (
                        f"{service}.{name}: last keyframe {frames[-1]} != out {entry_out}"
                    )
                raw_level = props.get("level")
                if raw_level and "=" in raw_level:
                    parts = [
                        part for part in raw_level.split(";") if "=" in part
                    ]
                    frames = [
                        _timecode_frames(part.split("=", 1)[0], fps)
                        for part in parts
                    ]
                    _assert_strictly_increasing(frames, context=f"{service}.level")
                    if service in {"fadein", "fadeout"}:
                        assert filter_in is not None and filter_out is not None
                        assert all(
                            filter_in <= frame <= filter_out for frame in frames
                        ), f"{service}.level outside filter bounds"
                        assert frames[-1] == filter_out
                    else:
                        assert all(
                            entry_in <= frame <= entry_out for frame in frames
                        ), f"{service}.level outside entry bounds"
                        assert frames[-1] == entry_out
                    for part in parts:
                        db = float(part.split("=", 1)[1])
                        assert -60.0 - 1e-6 <= db <= 24.0 + 1e-6
                raw_alpha = props.get("alpha")
                if raw_alpha and "=" in raw_alpha:
                    parts = [
                        part for part in raw_alpha.split(";") if "=" in part
                    ]
                    times = [
                        _timecode_seconds(part.split("=", 1)[0])
                        for part in parts
                    ]
                    assert filter_in is not None and filter_out is not None
                    filter_span = (
                        _timecode_seconds(filter_out_raw or "")
                        - _timecode_seconds(filter_in_raw or "")
                    )
                    assert all(
                        -1e-9 <= moment <= filter_span + 0.002 for moment in times
                    ), f"{service}.alpha relative timestamps outside filter span"
                    for previous, current in zip(
                        times,
                        times[1:],
                        strict=False,
                    ):
                        assert current > previous - 1e-9


def _profile(
    *,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
) -> KdenliveProfile:
    return KdenliveProfile(width=width, height=height, fps_num=fps, fps_den=1)


def _base_timeline(
    tmp_path: Path,
    *,
    clips: list[KdenliveClipItem] | None = None,
    duration_sec: float = 6.0,
    profile: KdenliveProfile | None = None,
) -> tuple[BaseTimeline, Path]:
    prof = profile or _profile()
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    total_frames = max(1, int(round(duration_sec * prof.fps_num / prof.fps_den)))
    if clips is None:
        clips = [
            KdenliveClipItem(
                asset_id="source",
                timeline_in_frame=0,
                source_in_frame=0,
                duration_frames=total_frames,
                av_group_key="cut-1",
            )
        ]
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=duration_sec,
        profile=prof,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=max(total_frames * 2, 600),
                width=prof.width,
                height=prof.height,
                fps_num=prof.fps_num,
                fps_den=prof.fps_den,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    return base, base_path


def _write_manifest(
    tmp_path: Path,
    name: str,
    manifest: StageManifest,
) -> Path:
    path = tmp_path / "manifests" / name
    write_json_atomic(path, manifest)
    return path


def _create_job(
    tmp_path: Path,
    *,
    base_path: Path,
    source: Path,
    manifests: dict[str, str],
    hide_v1: bool = False,
) -> tuple[JobState, Path]:
    job = JobState(
        job_id="mlt-invariants-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        hide_v1=hide_v1,
        completed_stages=["cut", *manifests.keys()],
        manifests=manifests,
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job, job_path


def _manifest(
    *,
    stage: str,
    source: Path,
    assets: list[AssetEntry],
    meta: dict[str, object] | None = None,
) -> StageManifest:
    return StageManifest(
        stage=stage,
        base_video=str(source),
        assets=assets,
        created_at_utc="2026-01-01T00:00:00Z",
        meta=dict(meta or {}),
    )


def _tractor_names(root: ET.Element) -> dict[str, ET.Element]:
    mapping: dict[str, ET.Element] = {}
    for tractor in root.findall("tractor"):
        props = _props(tractor)
        name = props.get("kdenlive:track_name", "").strip()
        if name:
            mapping[name] = tractor
    return mapping


def _playlist_entry_filters(
    root: ET.Element,
    tractor: ET.Element,
) -> list[tuple[ET.Element, ET.Element]]:
    pairs: list[tuple[ET.Element, ET.Element]] = []
    for track in tractor.findall("track"):
        playlist = root.find(
            f"playlist[@id='{track.get('producer')}']",
        )
        if playlist is None:
            continue
        for entry in playlist.findall("entry"):
            for filter_element in entry.findall("filter"):
                pairs.append((entry, filter_element))
    return pairs


# ---------------------------------------------------------------------------
# 1. Keyframes: bounds, strict order, dedupe, out alignment, fades
# ---------------------------------------------------------------------------


def test_compiled_keyframes_are_clamped_ordered_and_close_on_out(
    tmp_path: Path,
) -> None:
    profile = _profile()
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=600,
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
                        volume_keyframes=[
                            KdenliveVolumeKeyframe(frame_offset=0, db=-18.0),
                            KdenliveVolumeKeyframe(frame_offset=500, db=-28.0),
                            KdenliveVolumeKeyframe(frame_offset=30, db=-20.0),
                            KdenliveVolumeKeyframe(frame_offset=30, db=-22.0),
                        ],
                    ),
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=120,
                        source_in_frame=0,
                        duration_frames=60,
                        volume_keyframes=[
                            KdenliveVolumeKeyframe(frame_offset=10, db=-12.0)
                        ],
                    ),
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
                        video_fade_in_frames=10,
                        video_fade_out_frames=10,
                        transform_keyframes=[
                            KdenliveTransformKeyframe(
                                frame_offset=0,
                                x=0,
                                y=0,
                                width=1280,
                                height=720,
                            ),
                            KdenliveTransformKeyframe(
                                frame_offset=300,
                                x=-20,
                                y=0,
                                width=1300,
                                height=740,
                            ),
                            KdenliveTransformKeyframe(
                                frame_offset=30,
                                x=-10,
                                y=0,
                                width=1300,
                                height=720,
                            ),
                            KdenliveTransformKeyframe(
                                frame_offset=30,
                                x=-12,
                                y=0,
                                width=1300,
                                height=720,
                            ),
                        ],
                    ),
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=120,
                        source_in_frame=0,
                        duration_frames=6,
                        video_fade_in_frames=5,
                        video_fade_out_frames=5,
                    ),
                ],
            ),
        ],
    )
    output = tmp_path / "keyframes.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()
    assert_mlt_keyframe_invariants(root)

    audio_playlist = root.find("playlist[@id='playlist0']")
    assert audio_playlist is not None
    audio_entry = audio_playlist.find("entry")
    assert audio_entry is not None
    volume = next(
        item
        for item in audio_entry.findall("filter")
        if _props(item).get("kdenlive_id") == "volume"
    )
    level = _props(volume)["level"]
    assert level == (
        "00:00:00.000=-18;00:00:01.000=-22;00:00:03.967=-28"
    )

    video_playlist = root.find("playlist[@id='playlist2']")
    assert video_playlist is not None
    entries = video_playlist.findall("entry")
    transform = next(
        item
        for item in entries[0].findall("filter")
        if _props(item).get("kdenlive_id") == "qtblend"
    )
    rect = _props(transform)["rect"]
    assert rect.endswith("00:00:03.967=-20 0 1300 740 1.000000")
    # Short clip (duration <= 2 * fade) emits no degenerate fade filters.
    short_services = [
        _props(item).get("kdenlive_id")
        for item in entries[1].findall("filter")
    ]
    assert "fade_from_black" not in short_services
    assert "fade_to_black" not in short_services


def test_fade_filters_respect_relative_alpha_bounds(tmp_path: Path) -> None:
    profile = _profile()
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=240,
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
                        fade_in_frames=10,
                        fade_out_frames=10,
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
                        video_fade_in_frames=10,
                        video_fade_out_frames=10,
                    )
                ],
            ),
        ],
    )
    output = tmp_path / "fades.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()
    assert_mlt_keyframe_invariants(root)
    fade_ids = [
        _props(item).get("kdenlive_id")
        for item in root.findall(".//playlist/entry/filter")
        if _props(item).get("kdenlive_id") in {"fade_from_black", "fade_to_black"}
    ]
    assert sorted(fade_ids) == ["fade_from_black", "fade_to_black"]


# ---------------------------------------------------------------------------
# 2. Ducking: merge windows, anti-collision slope, per-clip local slicing
# ---------------------------------------------------------------------------


def test_merge_ducking_windows_and_slice_keyframes() -> None:
    merged = merge_ducking_windows(
        [(0.0, 3.0), (3.1, 5.0), (6.0, 7.0)],
        gap_sec=0.25,
    )
    assert merged == [(0.0, 5.0), (6.0, 7.0)]

    merged_gains = merge_ducking_windows(
        [(0.0, 1.0, -18.0), (1.1, 2.0, -28.0), (1.3, 2.5, -23.5)],
        gap_sec=0.25,
    )
    assert merged_gains == [(0.0, 2.5, -28.0)]

    sliced = slice_keyframes_for_clip(
        [
            {"frame_offset": 0, "db": -18.0},
            {"frame_offset": 60, "db": -28.0},
            {"frame_offset": 180, "db": -28.0},
            {"frame_offset": 240, "db": -18.0},
        ],
        1.0,
        5.0,
        fps_num=30,
        fps_den=1,
    )
    assert sliced == [
        {"frame_offset": 0, "db": -23.0},
        {"frame_offset": 30, "db": -28.0},
        {"frame_offset": 119, "db": -28.0},
    ]
    with pytest.raises(ValueError):
        slice_keyframes_for_clip(
            [
                {"frame_offset": 60, "db": -28.0},
                {"frame_offset": 30, "db": -18.0},
            ],
            0.0,
            3.0,
            fps_num=30,
            fps_den=1,
            strict=True,
        )


def test_build_ducking_keyframes_has_no_sub_3_frame_collision() -> None:
    keyframes = build_ducking_keyframes(
        0.0,
        12.0,
        [(0.0, 3.0), (3.1, 6.0), (6.2, 9.0)],
        fps_num=60,
        fps_den=1,
        base_gain_db=-18.0,
        duck_gain_db=-28.0,
        ducking_mode="tight_adaptive",
    )
    offsets = [int(item["frame_offset"]) for item in keyframes]
    assert offsets == sorted(set(offsets))
    for previous, current in zip(keyframes, keyframes[1:], strict=False):
        frame_delta = int(current["frame_offset"]) - int(previous["frame_offset"])
        db_delta = abs(float(current["db"]) - float(previous["db"]))
        assert not (frame_delta < 3 and db_delta > 3.0 + 1e-9), (
            f"forbidden ducking slope {previous} -> {current}"
        )


def test_tiled_music_segments_get_local_anchored_keyframes() -> None:
    global_keyframes = [
        {"frame_offset": 0, "db": -18.0},
        {"frame_offset": 60, "db": -28.0},
        {"frame_offset": 150, "db": -28.0},
        {"frame_offset": 210, "db": -18.0},
        {"frame_offset": 360, "db": -18.0},
    ]
    segment_one = slice_keyframes_for_clip(
        global_keyframes,
        0.0,
        5.0,
        fps_num=30,
        fps_den=1,
    )
    segment_two = slice_keyframes_for_clip(
        global_keyframes,
        5.0,
        12.0,
        fps_num=30,
        fps_den=1,
    )
    for segment, expected_last in ((segment_one, 149), (segment_two, 209)):
        offsets = [int(item["frame_offset"]) for item in segment]
        assert offsets[0] == 0
        assert offsets[-1] == expected_last
        assert offsets == sorted(set(offsets))
    assert -28.0 in [float(item["db"]) for item in segment_two]
    assert segment_two[0]["db"] != segment_two[-1]["db"]


# ---------------------------------------------------------------------------
# 3. Z-order and transitions
# ---------------------------------------------------------------------------


def test_video_z_order_pip_below_motion_and_transitions_follow_order(
    tmp_path: Path,
) -> None:
    profile = _profile()
    base, base_path = _base_timeline(tmp_path, profile=profile)
    source = Path(base.source_video)
    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"broll")
    pip_file = tmp_path / "facepip.mp4"
    pip_file.write_bytes(b"pip")
    motion_file = tmp_path / "motion.webm"
    motion_file.write_bytes(b"motion")

    broll = _manifest(
        stage="broll",
        source=source,
        assets=[
            AssetEntry(
                asset_id="broll_main",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=10,
            ),
            AssetEntry(
                asset_id="face_pip",
                stage="broll",
                kind="video",
                path=str(pip_file),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=20,
                meta={"role": "face_pip", "allow_broll_overlap": True},
            ),
        ],
    )
    motion = _manifest(
        stage="motion",
        source=source,
        assets=[
            AssetEntry(
                asset_id="lower_third",
                stage="motion",
                kind="video",
                path=str(motion_file),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=10,
                meta={"template": "lower_third", "allow_broll_overlap": True},
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _create_job(
        tmp_path,
        base_path=base_path,
        source=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    output = tmp_path / "zorder.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    assert_mlt_keyframe_invariants(root)
    sequence = next(
        tractor
        for tractor in root.findall("tractor")
        if _props(tractor).get("kdenlive:uuid")
    )
    sequence_tracks = [
        str(track.get("producer") or "")
        for track in sequence.findall("track")
    ]
    track_name_by_id = {
        str(tractor.get("id") or ""): _props(tractor).get(
            "kdenlive:track_name",
            "",
        )
        for tractor in root.findall("tractor")
    }
    video_order = [
        track_name_by_id[producer]
        for producer in sequence_tracks
        if track_name_by_id.get(producer, "").startswith("V")
    ]
    assert video_order == [
        "V1 Principal",
        "V2 B-Roll",
        "V3 Motion",
        "V4 PiP",
    ]
    transitions = sequence.findall("transition")
    b_by_track: dict[str, int] = {}
    for transition in transitions:
        props = _props(transition)
        b_index = int(props.get("b_track") or 0)
        assert int(props.get("a_track") or 0) == 0
        producer = sequence_tracks[b_index]
        b_by_track[track_name_by_id[producer]] = b_index
    assert (
        b_by_track["V1 Principal"]
        < b_by_track["V2 B-Roll"]
        < b_by_track["V3 Motion"]
        < b_by_track["V4 PiP"]
    )


# ---------------------------------------------------------------------------
# 4. Full B-roll + PiP: hide V1, continuous PiP, dwell, no micro fades
# ---------------------------------------------------------------------------


def test_full_broll_pip_hides_v1_and_keeps_continuous_pip_with_dwell(
    tmp_path: Path,
) -> None:
    profile = _profile(fps=30)
    fps = 30.0
    clip_frames = 45  # 1.5 s per A-roll segment
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * clip_frames,
            source_in_frame=index * clip_frames,
            duration_frames=clip_frames,
            av_group_key=f"cut-{index}",
        )
        for index in range(4)
    ]
    base, base_path = _base_timeline(
        tmp_path,
        clips=clips,
        duration_sec=6.0,
        profile=profile,
    )
    source = Path(base.source_video)
    broll_paths = []
    for index in range(6):
        path = tmp_path / f"broll_{index}.mp4"
        path.write_bytes(f"broll-{index}".encode())
        broll_paths.append(path)
    broll_assets = []
    for index, path in enumerate(broll_paths):
        corner = "top_right" if index < 2 else "top_left"
        broll_assets.append(
            AssetEntry(
                asset_id=f"broll_{index}",
                stage="broll",
                kind="video",
                path=str(path),
                start_sec=float(index),
                end_sec=float(index + 1),
                duration_sec=1.0,
                z_hint=10,
                meta={"pip_narrator": True, "pip_corner": corner},
            )
        )
    motion_path = tmp_path / "motion.webm"
    motion_path.write_bytes(b"motion")
    broll_manifest = _manifest(
        stage="broll",
        source=source,
        assets=broll_assets,
    )
    motion_manifest = _manifest(
        stage="motion",
        source=source,
        assets=[
            AssetEntry(
                asset_id="motion_card",
                stage="motion",
                kind="video",
                path=str(motion_path),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                z_hint=10,
                meta={"allow_broll_overlap": True},
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll_manifest)
    motion_path = _write_manifest(tmp_path, "motion.json", motion_manifest)
    _job, job_path = _create_job(
        tmp_path,
        base_path=base_path,
        source=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    output = tmp_path / "full_broll_pip.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    assert_mlt_keyframe_invariants(root)
    names = _tractor_names(root)
    assert "V1 Principal" in names
    v1_props = _props(names["V1 Principal"])
    assert v1_props.get("kdenlive:hide") == "1"
    v1_playlist_id = names["V1 Principal"].find("track").get("producer")
    v1_playlist = root.find(f"playlist[@id='{v1_playlist_id}']")
    assert v1_playlist is not None
    assert v1_playlist.findall("entry") == []

    assert "V4 PiP" in names
    pip_tractor = names["V4 PiP"]
    pip_playlist_id = pip_tractor.find("track").get("producer")
    pip_playlist = root.find(f"playlist[@id='{pip_playlist_id}']")
    assert pip_playlist is not None
    pip_entries = pip_playlist.findall("entry")
    # B-roll seams never split the PiP: one A-roll track => 4 PiP segments max.
    assert len(pip_entries) == 4
    entry_timeline_starts: list[int] = []
    cursor_frame = 0
    for child in list(pip_playlist):
        if child.tag == "blank":
            cursor_frame += _timecode_frames(
                child.get("length") or "",
                fps,
            )
        elif child.tag == "entry":
            entry_timeline_starts.append(cursor_frame)
            cursor_frame += (
                _timecode_frames(child.get("out") or "", fps)
                - _timecode_frames(child.get("in") or "", fps)
                + 1
            )
    x_positions: list[tuple[float, int]] = []
    for index, entry in enumerate(pip_entries):
        entry_in = _timecode_frames(entry.get("in") or "", fps)
        entry_out = _timecode_frames(entry.get("out") or "", fps)
        duration = entry_out - entry_in + 1
        assert duration >= int(round(0.25 * fps))
        filter_elements = entry.findall("filter")
        filter_props = [_props(item) for item in filter_elements]
        fade_ids = {
            str(item.get("kdenlive_id") or "")
            for item in filter_props
            if str(item.get("kdenlive_id") or "")
            in {"fade_from_black", "fade_to_black"}
        }
        if index not in {0, len(pip_entries) - 1}:
            assert not fade_ids
        transform = next(
            item for item in filter_props if item.get("kdenlive_id") == "qtblend"
        )
        rect_raw = transform.get("rect", "")
        for part in rect_raw.split(";"):
            if "=" not in part:
                continue
            stamp, value = part.split("=", 1)
            x_value = int(float(value.split()[0]))
            local_time = _timecode_seconds(stamp) - (entry_in / fps)
            global_time = (
                entry_timeline_starts[index] / fps + local_time
            )
            x_positions.append((global_time, x_value))
        for element, item in zip(filter_elements, filter_props, strict=True):
            if item.get("kdenlive_id") in {
                "fade_from_black",
                "fade_to_black",
            }:
                assert element.get("in") is not None
                assert element.get("out") is not None
                assert element.get("in") != element.get("out")
    # Horizontal corner dwell: never alternate left/right faster than 4 s.
    ordered_positions = sorted(x_positions)
    previous_x: int | None = None
    last_switch_time: float | None = None
    for moment, x_value in ordered_positions:
        if previous_x is not None and x_value != previous_x:
            if last_switch_time is not None:
                assert moment - last_switch_time >= 4.0 - 0.05
            last_switch_time = moment
        previous_x = x_value


# ---------------------------------------------------------------------------
# 5. Shorts keyframe slicing + qtblend uniform geometry / clipping
# ---------------------------------------------------------------------------


def test_slice_base_timeline_rebases_transform_and_volume_keyframes() -> None:
    profile = _profile(width=1080, height=1920)
    source = Path("/tmp/short_slice_source.mp4")
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=120,
            av_group_key="cut-1",
            transform_keyframes=[
                KdenliveTransformKeyframe(
                    frame_offset=0,
                    x=0,
                    y=0,
                    width=1080,
                    height=1920,
                ),
                KdenliveTransformKeyframe(
                    frame_offset=60,
                    x=-54,
                    y=-96,
                    width=1188,
                    height=2112,
                ),
                KdenliveTransformKeyframe(
                    frame_offset=119,
                    x=-108,
                    y=-192,
                    width=1296,
                    height=2304,
                ),
            ],
            volume_keyframes=[
                KdenliveVolumeKeyframe(frame_offset=0, db=-18.0),
                KdenliveVolumeKeyframe(frame_offset=60, db=-28.0),
                KdenliveVolumeKeyframe(frame_offset=119, db=-28.0),
            ],
        )
    ]
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=4.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
                width=1920,
                height=1080,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    sliced = slice_base_timeline(base, 1.0, 3.0)
    track = next(item for item in sliced.tracks if item.name == "V1")
    clip = track.clips[0]
    assert clip.duration_frames == 60
    transform_offsets = [
        frame.frame_offset for frame in clip.transform_keyframes
    ]
    assert transform_offsets[0] == 0
    assert transform_offsets[-1] == 59
    assert transform_offsets == sorted(set(transform_offsets))
    volume_offsets = [
        frame.frame_offset for frame in clip.volume_keyframes
    ]
    assert volume_offsets[0] == 0
    assert volume_offsets[-1] == 59
    assert volume_offsets == sorted(set(volume_offsets))


def test_qtblend_slot_geometry_is_uniform_and_clipped_to_lower_half() -> None:
    bottom = build_slot_ken_burns_keyframes(
        "pan_left",
        slot_x=0,
        slot_y=960,
        slot_w=1080,
        slot_h=960,
        duration_frames=60,
        fps=30,
    )
    assert len(bottom) == 2
    for frame in bottom:
        width = int(frame["width"])
        height = int(frame["height"])
        x = int(frame["x"])
        y = int(frame["y"])
        assert height >= 960
        assert abs((width / 1080.0) - (height / 960.0)) <= 0.003
        assert y >= 960
        assert y + height >= 1920
        assert x <= 0
        assert x + width >= 1080
    # Pan must scale both axes uniformly (no width-only distortion).
    assert int(bottom[-1]["height"]) > 960

    full = build_slot_ken_burns_keyframes(
        "zoom_in",
        slot_x=0,
        slot_y=0,
        slot_w=1080,
        slot_h=1920,
        duration_frames=60,
        fps=30,
    )
    assert len(full) == 2
    for frame in full:
        width = int(frame["width"])
        height = int(frame["height"])
        x = int(frame["x"])
        y = int(frame["y"])
        assert abs((width / 1080.0) - (height / 1920.0)) <= 0.002
        assert y <= 0
        assert y + height >= 1920
        assert x <= 0
        assert x + width >= 1080


# ---------------------------------------------------------------------------
# 6. Guides complete (no silent truncation after 80 guides)
# ---------------------------------------------------------------------------


def test_guides_are_emitted_without_truncation(tmp_path: Path) -> None:
    profile = _profile()
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    motion_file = tmp_path / "motion.webm"
    motion_file.write_bytes(b"motion")
    motion_assets = [
        AssetEntry(
            asset_id=f"motion_{index:03d}",
            stage="motion",
            kind="video",
            path=str(motion_file),
            start_sec=float(index),
            end_sec=float(index) + 0.5,
            duration_sec=0.5,
            z_hint=10,
            meta={"template": "lower_third"},
        )
        for index in range(95)
    ]
    entries: list[tuple[str, AssetEntry]] = [
        ("motion", entry) for entry in motion_assets
    ]
    guides = _envelope_guides(entries, [], profile)
    motion_guides = [
        guide for guide in guides if guide.comment.startswith("Motion ")
    ]
    assert len(motion_guides) == 95
    assert max(guide.pos for guide in motion_guides) == 94 * 30

    base, base_path = _base_timeline(tmp_path, duration_sec=120.0)
    motion_manifest = _manifest(
        stage="motion",
        source=source,
        assets=motion_assets,
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 100.0,
                    "end_sec": 101.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                            "opacity": 1.0,
                            "rotation": 0.0,
                        }
                    ],
                }
            ]
        },
    )
    motion_path = _write_manifest(tmp_path, "motion.json", motion_manifest)
    _job, job_path = _create_job(
        tmp_path,
        base_path=base_path,
        source=source,
        manifests={"motion": str(motion_path)},
    )
    output = tmp_path / "guides.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    guides_property = root.find(
        ".//property[@name='kdenlive:sequenceproperties.guides']"
    )
    assert guides_property is not None and guides_property.text
    payload = json.loads(guides_property.text)
    motion_comments = [
        item["comment"]
        for item in payload
        if str(item.get("comment") or "").startswith("Motion ")
    ]
    assert len(motion_comments) == 95
    assert any(
        str(item.get("comment") or "").startswith("camera_fx ")
        for item in payload
    )


# ---------------------------------------------------------------------------
# 7. Audio pipeline: every tiled music clip has local ducking anchors
# ---------------------------------------------------------------------------


def _tone_wav(path: Path, *, seconds: float, freq: int = 220) -> Path:
    rate = 48000
    frames = int(round(seconds * rate))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        data = bytearray()
        for index in range(frames):
            sample = int(
                0.2
                * 32767.0
                * math.sin(2.0 * math.pi * freq * index / rate)
            )
            data.extend(sample.to_bytes(2, "little", signed=True))
        handle.writeframes(bytes(data))
    return path


def test_audio_pipeline_tiled_music_segments_have_local_ducking(
    tmp_path: Path,
) -> None:
    from vf_audio.pipeline import apply_audio_project

    profile = _profile()
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=300,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=10.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=300,
                width=profile.width,
                height=profile.height,
                fps_num=profile.fps_num,
                fps_den=profile.fps_den,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base.json"
    write_json_atomic(base_path, base)
    words = [
        EditedWord(
            word="fala",
            edited_start_sec=1.0,
            edited_end_sec=2.0,
            source_start_sec=1.0,
            source_end_sec=2.0,
        ),
        EditedWord(
            word="final",
            edited_start_sec=7.0,
            edited_end_sec=8.5,
            source_start_sec=7.0,
            source_end_sec=8.5,
        ),
    ]
    transcript = EditedTranscript(
        source_video=str(source),
        width=profile.width,
        height=profile.height,
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
        edited_duration_sec=10.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=1.0,
                edited_end_sec=2.0,
                source_start_sec=1.0,
                source_end_sec=2.0,
                text="fala",
                words=[words[0]],
            ),
            EditedSentence(
                id=1,
                edited_start_sec=7.0,
                edited_end_sec=8.5,
                source_start_sec=7.0,
                source_end_sec=8.5,
                text="final",
                words=[words[1]],
            ),
        ],
    )
    transcript_path = tmp_path / "transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="audio-tiled",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        edited_transcript_path=str(transcript_path),
        completed_stages=["cut"],
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    bed_a = _tone_wav(tmp_path / "bed_a.wav", seconds=2.0, freq=220)
    bed_b = _tone_wav(tmp_path / "bed_b.wav", seconds=2.0, freq=330)
    result = apply_audio_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_01",
                "local_path": str(bed_a),
                "start_sec": 0.0,
                "end_sec": 5.0,
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
            },
            {
                "asset_id": "music_02",
                "local_path": str(bed_b),
                "start_sec": 5.0,
                "end_sec": 10.0,
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
            },
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    root = ET.parse(result.kdenlive_path).getroot()
    assert_mlt_keyframe_invariants(root)
    music_entries = []
    for chain in root.findall(".//chain"):
        resource = _props(chain).get("resource", "")
        if not resource.endswith(".wav"):
            continue
        if "_tiled.wav" not in resource and "bed_" not in resource:
            continue
        for playlist in root.findall("playlist"):
            if str(playlist.get("id") or "") == "main_bin":
                continue
            for entry in playlist.findall("entry"):
                if entry.get("producer") == chain.get("id"):
                    music_entries.append(entry)
    assert len(music_entries) >= 2
    for entry in music_entries:
        volume = [
            item
            for item in entry.findall("filter")
            if _props(item).get("kdenlive_id") == "volume"
        ]
        assert volume
        level = _props(volume[0])["level"]
        parts = [part for part in level.split(";") if "=" in part]
        assert len(parts) >= 2
        values = [float(part.split("=", 1)[1]) for part in parts]
        assert min(values) <= -27.9
        assert any(value > -27.9 for value in values)


# ---------------------------------------------------------------------------
# 8. Strict producer integrity, A/V drift and spatial anti-collision
# ---------------------------------------------------------------------------


def test_validator_rejects_missing_resource_bounds_and_av_drift(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    base, base_path = _base_timeline(tmp_path, duration_sec=6.0)
    source = Path(base.source_video)
    _job, job_path = _create_job(
        tmp_path,
        base_path=base_path,
        source=source,
        manifests={},
    )
    output = tmp_path / "valid.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    valid = validate_final_project(output, job_path, write_reports=False)
    assert valid["ok"] is True, valid["errors"]
    assert valid["resource_integrity_ok"] is True
    assert valid["av_sync_ok"] is True

    root = ET.parse(output).getroot()
    chain = root.find(".//chain")
    assert chain is not None
    chain_id = str(chain.get("id") or "")
    resource_prop = next(
        prop
        for prop in chain.findall("property")
        if prop.get("name") == "resource"
    )
    empty = tmp_path / "empty_asset.mp4"
    empty.write_bytes(b"")
    resource_prop.text = str(empty)
    entry = root.find(f".//playlist/entry[@producer='{chain_id}']")
    assert entry is not None
    entry.set("out", "00:00:59.000")
    audio_tractor = next(
        tractor
        for tractor in root.findall("tractor")
        if _props(tractor).get("kdenlive:audio_track") == "1"
    )
    audio_track = audio_tractor.find("track")
    assert audio_track is not None
    audio_playlist = root.find(
        f"playlist[@id='{audio_track.get('producer')}']"
    )
    assert audio_playlist is not None
    audio_entry = audio_playlist.find("entry")
    assert audio_entry is not None
    audio_entry.set("out", "00:00:01.000")
    broken = tmp_path / "broken_integrity.kdenlive"
    ET.ElementTree(root).write(broken, encoding="utf-8", xml_declaration=True)

    result = validate_final_project(broken, job_path, write_reports=False)
    assert result["ok"] is False
    errors = result["errors"]
    assert any("missing_or_empty_resource" in item for item in errors)
    assert any("entry_out_of_producer_bounds" in item for item in errors)
    assert any("av_duration_drift" in item for item in errors)


def test_validator_spatial_collisions_detect_caption_mograph_pip_and_face(
    tmp_path: Path,
) -> None:
    from vf_core.validator import check_spatial_collisions

    motion_file = tmp_path / "card.webm"
    motion_file.write_bytes(b"card")
    pip_file = tmp_path / "facepip.mp4"
    pip_file.write_bytes(b"pip")
    caption_file = tmp_path / "captions.ass"
    caption_file.write_text("", encoding="utf-8")
    motion_manifest = _manifest(
        stage="motion",
        source=motion_file,
        assets=[
            AssetEntry(
                asset_id="card_bottom",
                stage="motion",
                kind="video",
                path=str(motion_file),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=20,
                screen_zone="bottom",
                meta={"template": "lower_third"},
            ),
            AssetEntry(
                asset_id="card_top_right",
                stage="motion",
                kind="video",
                path=str(motion_file),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=20,
                meta={"template": "quote_card", "dock": "top_right"},
            ),
        ],
    )
    broll_manifest = _manifest(
        stage="broll",
        source=pip_file,
        assets=[
            AssetEntry(
                asset_id="face_pip",
                stage="broll",
                kind="video",
                path=str(pip_file),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=35,
                meta={"role": "face_pip", "pip_corner": "top_right"},
            )
        ],
    )
    captions_manifest = _manifest(
        stage="captions",
        source=caption_file,
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(caption_file),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=40,
            )
        ],
    )
    motion_path = _write_manifest(
        tmp_path,
        "motion.json",
        motion_manifest,
    )
    broll_path = _write_manifest(
        tmp_path,
        "broll.json",
        broll_manifest,
    )
    captions_path = _write_manifest(
        tmp_path,
        "captions.json",
        captions_manifest,
    )
    scene_path = tmp_path / "_dados" / "state" / "scene_map.json"
    scene_path.parent.mkdir(parents=True, exist_ok=True)
    scene_path.write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 1.0,
                        "end_sec": 3.0,
                        "cx": 0.5,
                        "cy": 0.86,
                        "bw": 0.3,
                        "bh": 0.2,
                        "has_face": True,
                        "is_screen_recording": False,
                        "in_corner": False,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    root = ET.fromstring(
        '<mlt><profile frame_rate_num="30" frame_rate_den="1" '
        'width="1280" height="720"/></mlt>'
    )
    job = {
        "project_dir": str(tmp_path),
        "caption_position": "bottom",
        "manifests": {
            "motion": str(motion_path),
            "broll": str(broll_path),
            "captions": str(captions_path),
        },
    }
    collisions = check_spatial_collisions(job, root)
    assert any(
        "caption" in item and "mograph" in item
        for item in collisions
    )
    assert any(
        "pip" in item and "mograph" in item
        for item in collisions
    )
    assert any("face" in item for item in collisions)
    assert all(item.startswith("spatial_collision:") for item in collisions)


# ---------------------------------------------------------------------------
# 9. QA real pixel metrics (black/letterbox/frozen) and qa_metrics.json
# ---------------------------------------------------------------------------


def _qa_fake_project(tmp_path: Path) -> Path:
    project = tmp_path / "project.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")
    return project


def _qa_letterbox_array():
    import numpy as _np

    arr = _np.full((120, 200, 3), 120, dtype=_np.uint8)
    arr[:10, :, :] = 0
    arr[-10:, :, :] = 0
    arr[10:-10, :, 0] = _np.linspace(
        20,
        220,
        200,
        dtype=_np.uint8,
    )
    return arr


def _qa_textured_array():
    import numpy as _np

    arr = _np.zeros((120, 200, 3), dtype=_np.uint8)
    arr[:, :, 0] = _np.linspace(20, 230, 200, dtype=_np.uint8)
    arr[:, :, 1] = 110
    arr[:, :, 2] = 170
    return arr


def test_qa_sheet_metrics_detect_black_fade_and_letterbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import Image as _Image

    from vf_core import qa_sheet as qa_module

    project = _qa_fake_project(tmp_path)
    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(
        qa_module,
        "_parse_project_timing",
        lambda _project: (
            ET.fromstring("<mlt/>"),
            30,
            1,
            300,
        ),
    )

    def fake_extract(_melt, _project, frame, dest_png, **_kwargs):
        if frame in {3, 60}:
            _Image.new("RGB", (200, 120), (0, 0, 0)).save(dest_png)
        else:
            _Image.fromarray(_qa_letterbox_array()).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)
    result = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "qa-out",
        timestamps_sec=[0.1, 2.0, 5.0],
        timeout_sec=0.0,
        max_workers=1,
    )
    assert result["ok"] is True, result
    metrics = result["qa_metrics"]
    assert metrics["black_frames_count"] == 1
    assert metrics["letterbox_bars_count"] == 1
    assert metrics["frozen_frames_count"] == 0
    assert metrics["frames_analyzed"] == 2
    assert metrics["ok"] is False
    metrics_path = Path(result["qa_metrics_path"])
    assert metrics_path == tmp_path / "qa-out" / "qa_metrics.json"
    assert json.loads(metrics_path.read_text(encoding="utf-8")) == metrics


def test_qa_sheet_metrics_detect_frozen_pair_and_skip_static_image(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PIL import Image as _Image

    from vf_core import qa_sheet as qa_module

    project = _qa_fake_project(tmp_path)
    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    pattern = _qa_textured_array()

    def fake_extract(_melt, _project, frame, dest_png, **_kwargs):
        _ = frame
        _Image.fromarray(pattern).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)
    monkeypatch.setattr(
        qa_module,
        "_parse_project_timing",
        lambda _project: (
            ET.fromstring("<mlt/>"),
            30,
            1,
            300,
        ),
    )
    result = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "qa-frozen",
        timestamps_sec=[1.0, 5.0],
        timeout_sec=0.0,
        max_workers=1,
    )
    assert result["ok"] is True, result
    assert result["qa_metrics"]["frozen_frames_count"] == 1
    assert result["qa_metrics"]["ok"] is False

    still = tmp_path / "still.png"
    still.write_bytes(b"png")
    still_root = ET.fromstring(
        f'<mlt><chain id="img"><property name="resource">'
        f"{still}</property></chain></mlt>"
    )
    monkeypatch.setattr(
        qa_module,
        "_parse_project_timing",
        lambda _project: (still_root, 30, 1, 300),
    )
    static_result = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "qa-static",
        timestamps_sec=[1.0, 5.0],
        timeout_sec=0.0,
        max_workers=1,
    )
    assert static_result["ok"] is True, static_result
    assert static_result["qa_metrics"]["frozen_frames_count"] == 0
