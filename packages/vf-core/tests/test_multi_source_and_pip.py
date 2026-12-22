"""Phase 6 tests: multi-source timeline, narrator swap and narrator PiP."""

from __future__ import annotations

import json
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from vf_core.contracts import (
    AssetEntry,
    JobState,
    MediaInputSpec,
    StageManifest,
    read_json_model,
    safe_area_for,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline, compile_envelope_kdenlive
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    validate_kdenlive_file,
)
from vf_core.multi_source import (
    attach_auxiliary_inputs,
    build_multi_source_timeline,
    build_narrator_pip_entry,
    build_narrator_pip_track,
    choose_safe_pip_corner,
    map_edited_window_to_source_clips,
)
from vf_core.workspace import prepare_job_state


def _make_video(
    path: Path,
    *,
    size: str = "1280x720",
    seconds: float = 2.0,
    audio: bool = True,
    fps: str = "30",
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size={size}:rate={fps}:duration={seconds}",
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
        command += ["-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2"]
    command.append(str(path))
    run_ffmpeg_safe(command, timeout=120.0, stage="phase6_test_video")
    return path


def _make_wav(path: Path, *, seconds: float = 2.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 48000
    frames = int(seconds * sample_rate)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(b"\x10\x00" * frames)
    return path


def _profile(
    width: int = 1280,
    height: int = 720,
    *,
    fps_num: int = 30,
    fps_den: int = 1,
) -> KdenliveProfile:
    return KdenliveProfile(
        width=width,
        height=height,
        fps_num=fps_num,
        fps_den=fps_den,
    )


def _playlist_for_resource(root: ET.Element, needle: str) -> str:
    producers = {element.get("id") or "": element for element in root if element.get("id")}
    for playlist in root.findall("playlist"):
        playlist_id = playlist.get("id") or ""
        if playlist_id == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            producer = producers.get(entry.get("producer") or "")
            if producer is None:
                continue
            prop = producer.find("property[@name='resource']")
            if prop is not None and needle in (prop.text or ""):
                return playlist_id
    raise AssertionError(f"resource not found: {needle}")


def _playlist_index(playlist_id: str) -> int:
    return int(playlist_id.removeprefix("playlist"))


def test_single_video_multi_source_timeline(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "a_roll.mp4", seconds=2.0)
    timeline = build_multi_source_timeline(
        [MediaInputSpec(path=str(video), role="a_roll")],
        _profile(),
    )
    assert timeline.multi_source is True
    assert timeline.multi_source_mode == "single_video"
    assert timeline.safe_area == safe_area_for("landscape_16_9")
    assert timeline.aspect_preset == "landscape_16_9"
    assert timeline.input_roles == ["a_roll"]
    tracks = {track.name: track for track in timeline.tracks}
    assert set(tracks) == {"A1", "V1"}
    assert tracks["A1"].clips
    assert tracks["V1"].clips
    assert tracks["A1"].clips[0].av_group_key == tracks["V1"].clips[0].av_group_key
    assert [asset.path for asset in timeline.assets] == [str(video.resolve())]
    assert 1.8 <= timeline.edited_duration_sec <= 2.1


def test_multi_source_narrator_swap_and_auxiliary_tracks(tmp_path: Path) -> None:
    a_roll = _make_video(tmp_path / "a_roll.mp4", seconds=2.0)
    b_roll = _make_video(tmp_path / "b_roll.mp4", seconds=1.5)
    screen = _make_video(tmp_path / "screen.mp4", seconds=2.0)
    narrator = _make_wav(tmp_path / "narrator.wav", seconds=2.0)
    inputs = [
        MediaInputSpec(path=str(a_roll), role="a_roll", label="host"),
        MediaInputSpec(
            path=str(b_roll),
            role="b_roll_source",
            start_sec=0.2,
            end_sec=1.4,
            label="broll",
        ),
        MediaInputSpec(path=str(screen), role="screen", label="screen"),
        MediaInputSpec(path=str(narrator), role="audio_narrator"),
    ]
    timeline = build_multi_source_timeline(inputs, _profile())
    assert timeline.multi_source_mode == "multi_source_single_project"
    assert timeline.input_roles == ["a_roll", "b_roll_source", "screen", "audio_narrator"]
    tracks = {track.name: track for track in timeline.tracks}
    assert {"A1", "V1", "V2"}.issubset(tracks)
    assert "V3" not in tracks
    assets = {asset.asset_id: asset for asset in timeline.assets}
    a1_clip = tracks["A1"].clips[0]
    assert assets[a1_clip.asset_id].path == str(narrator.resolve())
    v1_clip = tracks["V1"].clips[0]
    assert assets[v1_clip.asset_id].path == str(a_roll.resolve())
    # The screen input lands on V2; b_roll_source stays pool-only.
    v2_asset = assets[tracks["V2"].clips[0].asset_id]
    assert v2_asset.path == str(screen.resolve())
    broll_asset = next(
        asset
        for asset in timeline.assets
        if Path(asset.path).resolve() == b_roll.resolve()
    )
    assert broll_asset.kind == "video"
    assert not any(
        clip.asset_id == broll_asset.asset_id
        for track in timeline.tracks
        for clip in track.clips
    )


@pytest.mark.parametrize(
    ("source_fps", "expected_frames"),
    [
        ("30", 180),
        ("24", 180),
        ("30000/1001", 180),
    ],
)
def test_multi_source_converts_auxiliary_fps_to_project_profile(
    tmp_path: Path,
    source_fps: str,
    expected_frames: int,
) -> None:
    primary = _make_video(
        tmp_path / "primary.mp4",
        size="320x180",
        seconds=3.0,
        audio=True,
        fps="30",
    )
    auxiliary = _make_video(
        tmp_path / "auxiliary.mp4",
        size="320x180",
        seconds=3.0,
        audio=False,
        fps=source_fps,
    )
    inputs = [
        MediaInputSpec(path=str(primary), role="a_roll", label="host"),
        MediaInputSpec(path=str(auxiliary), role="b_roll_source", label="aux"),
    ]
    timeline = build_multi_source_timeline(
        inputs,
        _profile(1280, 720, fps_num=60, fps_den=1),
    )
    assets = {asset.asset_id: asset for asset in timeline.assets}
    assert assets["aux"].duration_frames == expected_frames
    aux_clips = [
        clip
        for track in timeline.tracks
        for clip in track.clips
        if clip.asset_id == "aux"
    ]
    assert aux_clips == []
    assert timeline.input_roles == ["a_roll", "b_roll_source"]
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, timeline)
    job_path = tmp_path / "job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="fps-conversion-job",
            project_dir=str(tmp_path),
            source_video=str(primary.resolve()),
            base_timeline_path=str(base_path.resolve()),
            inputs=inputs,
            completed_stages=["cut"],
        ),
    )
    output = tmp_path / "multi_60fps.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True


def test_multi_source_missing_primary_audio_fails_closed(tmp_path: Path) -> None:
    silent = _make_video(tmp_path / "silent.mp4", seconds=1.5, audio=False)
    with pytest.raises(ValueError, match="missing_primary_audio_source"):
        build_multi_source_timeline(
            [MediaInputSpec(path=str(silent), role="a_roll")],
            _profile(),
        )
    other = _make_video(tmp_path / "other.mp4", seconds=1.0)
    with pytest.raises(ValueError, match="missing_primary_audio_source"):
        build_multi_source_timeline(
            [
                MediaInputSpec(path=str(other), role="b_roll_source"),
                MediaInputSpec(path=str(other), role="screen"),
            ],
            _profile(),
        )


def test_narrator_pip_entry_and_track(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "presenter.mp4", size="1280x720", seconds=2.0)
    profile = _profile(1080, 1920)
    entry = build_narrator_pip_entry(
        source,
        0.5,
        1.5,
        (0.42, 0.38, 0.20, 0.28),
        "top_right",
        profile,
    )
    assert entry.stage == "broll"
    assert entry.z_hint == 15
    assert entry.start_sec == pytest.approx(0.5)
    assert entry.end_sec == pytest.approx(1.5)
    assert entry.meta["narrator_pip"] is True
    assert entry.meta["pip_corner"] == "top_right"
    assert entry.meta["allow_broll_overlap"] is True
    crop = KdenliveCropSpec.model_validate(entry.meta["crop"])
    assert crop.left + crop.right < 1280
    assert crop.top + crop.bottom < 720
    keyframes = [
        KdenliveTransformKeyframe.model_validate(item) for item in entry.meta["transform_keyframes"]
    ]
    rect = keyframes[0]
    safe = safe_area_for("portrait_9_16")
    assert rect.x >= safe.left_px
    assert rect.y >= safe.top_px
    assert rect.x + rect.width <= 1080 - safe.right_px
    assert rect.y + rect.height <= 1920 - safe.bottom_px
    assert rect.width < 1080 and rect.height < 1920

    track = build_narrator_pip_track(
        source,
        0.5,
        1.5,
        (0.42, 0.38, 0.20, 0.28),
        "top_right",
        profile,
    )
    assert track.name == "V3"
    assert track.kind == "video"
    assert track.clips
    assert track.clips[0].timeline_in_frame == 15
    assert track.clips[0].crop is not None
    assert track.clips[0].transform_keyframes


def test_choose_safe_pip_corner_avoids_presenter_and_bottom_captions() -> None:
    import vf_core
    from vf_core.scene_map import SceneMap, SceneSegment

    assert vf_core.choose_safe_pip_corner is choose_safe_pip_corner
    assert (
        choose_safe_pip_corner(
            None,
            0.0,
            2.0,
            has_bottom_captions=True,
        )
        == "top_right"
    )
    right_presenter = SceneMap(
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                cx=0.8,
                cy=0.35,
                bw=0.25,
                bh=0.3,
                has_face=True,
            )
        ]
    )
    assert (
        choose_safe_pip_corner(
            right_presenter,
            0.5,
            2.0,
            has_bottom_captions=True,
        )
        == "top_left"
    )
    assert choose_safe_pip_corner(
        right_presenter,
        0.5,
        2.0,
        has_bottom_captions=False,
    ) in {"top_left", "bottom_left"}
    left_presenter = SceneMap(
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                cx=0.2,
                cy=0.35,
                bw=0.25,
                bh=0.3,
                has_face=True,
            )
        ]
    )
    assert (
        choose_safe_pip_corner(
            left_presenter,
            0.5,
            2.0,
            has_bottom_captions=True,
        )
        == "top_right"
    )
    valid = {"top_left", "top_right", "bottom_left", "bottom_right"}
    for captions in (True, False):
        for scene in (None, right_presenter, left_presenter):
            assert (
                choose_safe_pip_corner(
                    scene,
                    0.0,
                    1.0,
                    has_bottom_captions=captions,
                )
                in valid
            )


def test_compile_multi_source_envelope_canonical_tracks_and_safe_area(
    tmp_path: Path,
) -> None:
    a_roll = _make_video(tmp_path / "a_roll.mp4", size="1080x1920", seconds=2.0)
    picture = _make_video(tmp_path / "picture.mp4", seconds=1.0)
    manifest_dir = tmp_path / "manifests"
    manifest_dir.mkdir()
    pip_entry = build_narrator_pip_entry(
        a_roll,
        0.4,
        1.4,
        {"cx": 0.5, "cy": 0.35, "bw": 0.22, "bh": 0.30},
        "bottom_right",
        _profile(1080, 1920),
    )
    broll_manifest = StageManifest(
        stage="broll",
        base_video=str(a_roll),
        assets=[
            AssetEntry(
                asset_id="broll_pic",
                stage="broll",
                kind="video",
                path=str(picture),
                start_sec=0.4,
                end_sec=1.4,
                duration_sec=1.0,
                z_hint=10,
            ),
            pip_entry,
        ],
        created_at_utc="2026-12-19T00:00:00Z",
    )
    broll_path = manifest_dir / "broll.json"
    write_json_atomic(broll_path, broll_manifest)
    motion_asset = tmp_path / "motion.webm"
    motion_asset.write_bytes(b"motion")
    motion_manifest = StageManifest(
        stage="motion",
        base_video=str(a_roll),
        assets=[
            AssetEntry(
                asset_id="motion_card",
                stage="motion",
                kind="video",
                path=str(motion_asset),
                start_sec=0.2,
                end_sec=1.2,
                duration_sec=1.0,
                z_hint=20,
                meta={
                    "template": "news_card",
                    "allow_broll_overlap": True,
                },
            )
        ],
        created_at_utc="2026-12-19T00:00:00Z",
    )
    motion_path = manifest_dir / "motion.json"
    write_json_atomic(motion_path, motion_manifest)
    sfx_file = tmp_path / "sfx.wav"
    music_file = tmp_path / "music.wav"
    sfx_file.write_bytes(b"sfx")
    music_file.write_bytes(b"music")
    audio_manifest = StageManifest(
        stage="audio",
        base_video=str(a_roll),
        assets=[
            AssetEntry(
                asset_id="music_bed",
                stage="audio",
                kind="music",
                path=str(music_file),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                meta={"asset_duration_frames": 60},
            ),
            AssetEntry(
                asset_id="sfx_hit",
                stage="audio",
                kind="sfx",
                path=str(sfx_file),
                start_sec=0.5,
                end_sec=1.0,
                duration_sec=0.5,
                meta={"asset_duration_frames": 30},
            ),
        ],
        created_at_utc="2026-12-19T00:00:00Z",
    )
    audio_path = manifest_dir / "audio.json"
    write_json_atomic(audio_path, audio_manifest)
    job = JobState(
        job_id="multi-source-job",
        project_dir=str(tmp_path),
        source_video=str(a_roll),
        aspect_preset="portrait_9_16",
        inputs=[MediaInputSpec(path=str(a_roll), role="a_roll")],
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
            "audio": str(audio_path),
        },
        completed_stages=["cut", "broll", "motion", "audio"],
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    output = tmp_path / "multi.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    root = ET.parse(output).getroot()
    # Canonical audio order: A1 (voice), A2 (SFX), A3 (music).
    sfx_playlist = _playlist_for_resource(root, "sfx.wav")
    music_playlist = _playlist_for_resource(root, "music.wav")
    assert _playlist_index(sfx_playlist) < _playlist_index(music_playlist)
    # Canonical semantic video order: V2 B-Roll < V3 Motion < V4 PiP.
    broll_playlist = _playlist_for_resource(root, "picture.mp4")
    pip_playlist = _playlist_for_resource(root, "a_roll.mp4")
    motion_playlist = _playlist_for_resource(root, "motion.webm")
    assert _playlist_index(broll_playlist) < _playlist_index(motion_playlist)
    # Safe area is preserved as a deterministic guide comment.
    guides_prop = root.find(".//property[@name='kdenlive:sequenceproperties.guides']")
    assert guides_prop is not None
    assert "safe_area portrait_9_16" in (guides_prop.text or "")
    assert pip_playlist


def _decup_base_timeline(
    tmp_path: Path,
    *,
    fps_num: int,
    clips: list[KdenliveClipItem],
    assets: list[KdenliveAsset] | None = None,
) -> BaseTimeline:
    source = tmp_path / "decup_source.mp4"
    source.write_bytes(b"decup-source")
    default_asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=600,
        width=1280,
        height=720,
        fps_num=fps_num,
        fps_den=1,
    )
    duration_sec = sum(clip.duration_frames for clip in clips) / float(fps_num)
    return BaseTimeline(
        source_video=str(source),
        edited_duration_sec=duration_sec,
        profile=_profile(1280, 720, fps_num=fps_num),
        assets=assets or [default_asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
        input_roles=["a_roll"],
    )


def test_attach_auxiliary_inputs_preserves_decup_and_avoids_v2_overlay(
    tmp_path: Path,
) -> None:
    fps_num = 60
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 60,
            source_in_frame=index * 120,
            duration_frames=60,
            av_group_key=f"cut-{index}",
        )
        for index in range(3)
    ]
    base = _decup_base_timeline(tmp_path, fps_num=fps_num, clips=clips)
    base_before = base.model_dump(mode="json")
    broll = _make_video(
        tmp_path / "broll_pool.mp4",
        size="320x180",
        seconds=3.0,
        audio=False,
        fps="30",
    )
    inputs = [
        MediaInputSpec(
            path=str(broll),
            role="b_roll_source",
            label="pool",
            start_sec=0.0,
            end_sec=1.0,
        ),
    ]
    attached = attach_auxiliary_inputs(base, inputs, base.profile)
    assert base.model_dump(mode="json") == base_before
    assert attached.multi_source is True
    assert attached.multi_source_mode == "multi_source_single_project"
    assert attached.input_roles == ["a_roll", "b_roll_source"]
    original_tracks = {track.name: track for track in base.tracks}
    attached_tracks = {track.name: track for track in attached.tracks}
    for name in ("A1", "V1"):
        assert [
            clip.model_dump(mode="json")
            for clip in attached_tracks[name].clips
        ] == [
            clip.model_dump(mode="json")
            for clip in original_tracks[name].clips
        ]
    aux_asset = next(
        asset
        for asset in attached.assets
        if Path(asset.path).resolve() == broll.resolve()
    )
    assert aux_asset.duration_frames == 180
    assert not any(
        clip.asset_id == aux_asset.asset_id
        for track in attached.tracks
        for clip in track.clips
    )
    v2_tracks = [
        track
        for track in attached.tracks
        if track.name == "V2" and track.kind == "video"
    ]
    assert all(not track.clips for track in v2_tracks)
    assert {track.name for track in attached.tracks} == {
        track.name for track in base.tracks
    }

    screen = _make_video(
        tmp_path / "screen.mp4",
        size="320x180",
        seconds=2.0,
        audio=False,
        fps="30",
    )
    with_screen = attach_auxiliary_inputs(
        base,
        [
            MediaInputSpec(
                path=str(screen),
                role="screen",
                label="screen",
                start_sec=0.5,
                end_sec=1.5,
            )
        ],
        base.profile,
    )
    screen_track = next(
        track for track in with_screen.tracks if track.name == "V2"
    )
    assert len(screen_track.clips) == 1
    assert screen_track.clips[0].timeline_in_frame == 0
    assert screen_track.clips[0].source_in_frame == 30
    assert screen_track.clips[0].duration_frames == 60
    assert [
        clip.model_dump(mode="json")
        for clip in next(
            track for track in with_screen.tracks if track.name == "V1"
        ).clips
    ] == [clip.model_dump(mode="json") for clip in original_tracks["V1"].clips]


def test_attach_auxiliary_inputs_returns_consolidated_inputs_deduped(
    tmp_path: Path,
) -> None:
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=60,
        )
    ]
    base = _decup_base_timeline(tmp_path, fps_num=30, clips=clips)
    broll = _make_video(
        tmp_path / "broll_pool.mp4",
        size="320x180",
        seconds=2.0,
        audio=False,
        fps="30",
    )
    duplicate = MediaInputSpec(
        path=str(broll),
        role="b_roll_source",
        label="duplicate_label",
        start_sec=0.0,
        end_sec=0.5,
    )
    attached, consolidated = attach_auxiliary_inputs(
        base,
        [
            MediaInputSpec(
                path=str(broll),
                role="b_roll_source",
                label="pool",
                start_sec=0.0,
                end_sec=1.0,
            ),
            duplicate,
        ],
        base.profile,
        return_inputs=True,
    )
    assert attached.multi_source is True
    assert attached.multi_source_mode == "multi_source_single_project"
    assert [(spec.role, Path(spec.path).resolve()) for spec in consolidated] == [
        ("a_roll", Path(base.source_video).resolve()),
        ("b_roll_source", broll.resolve()),
    ]
    assert consolidated[1].label == "pool"
    assert consolidated[1].end_sec == pytest.approx(1.0)


def test_prepare_job_state_preserves_b_roll_source_on_empty_update(
    tmp_path: Path,
) -> None:
    source = tmp_path / "a_roll.mp4"
    broll = tmp_path / "pool.mp4"
    source.write_bytes(b"a")
    broll.write_bytes(b"b")
    inputs = [
        MediaInputSpec(path=str(source), role="a_roll", label="host"),
        MediaInputSpec(
            path=str(broll),
            role="b_roll_source",
            label="pool",
            start_sec=0.0,
            end_sec=1.0,
        ),
    ]
    job = JobState(
        job_id="prepare-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        inputs=inputs,
    )
    updated = prepare_job_state(
        job.model_dump(mode="json"),
        {"inputs": []},
    )
    roles = [(spec.role, Path(spec.path).resolve()) for spec in updated.inputs]
    assert roles == [
        ("a_roll", source.resolve()),
        ("b_roll_source", broll.resolve()),
    ]
    untouched = prepare_job_state(job, {"completed_stages": ["broll"]})
    assert [spec.role for spec in untouched.inputs] == [
        "a_roll",
        "b_roll_source",
    ]
    extra = MediaInputSpec(
        path=str(broll),
        role="b_roll_source",
        label="preserved",
    )
    preserved = prepare_job_state(
        JobState(
            job_id="no-inputs",
            project_dir=str(tmp_path),
            source_video=str(source),
        ),
        {"inputs": []},
        preserve_inputs=[extra],
    )
    assert [spec.role for spec in preserved.inputs] == ["b_roll_source"]


def test_merge_job_state_into_preserves_inputs_when_winner_empty(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import _merge_job_state_into

    state_dir = tmp_path / "_dados" / "state"
    state_dir.mkdir(parents=True)
    dest_path = state_dir / "job_state.json"
    incoming_path = tmp_path / "job_state.json"
    source = tmp_path / "a_roll.mp4"
    broll = tmp_path / "pool.mp4"
    source.write_bytes(b"a")
    broll.write_bytes(b"b")
    base = dict(
        job_id="merge-job",
        project_dir=str(tmp_path),
        source_video=str(source),
    )
    write_json_atomic(
        dest_path,
        JobState(
            **base,
            inputs=[
                MediaInputSpec(path=str(source), role="a_roll"),
                MediaInputSpec(
                    path=str(broll),
                    role="b_roll_source",
                    label="pool",
                ),
            ],
            completed_stages=["decup"],
        ),
    )
    write_json_atomic(
        incoming_path,
        JobState(
            **base,
            inputs=[],
            completed_stages=["decup", "broll", "audio"],
        ),
    )
    _merge_job_state_into(dest_path, incoming_path)
    assert not incoming_path.exists()
    merged = read_json_model(dest_path, JobState)
    assert [(spec.role, Path(spec.path).resolve()) for spec in merged.inputs] == [
        ("a_roll", source.resolve()),
        ("b_roll_source", broll.resolve()),
    ]
    payload = json.loads(dest_path.read_text(encoding="utf-8"))
    assert [item["role"] for item in payload["inputs"]] == [
        "a_roll",
        "b_roll_source",
    ]


def test_map_edited_window_to_source_clips_across_three_cuts(
    tmp_path: Path,
) -> None:
    fps_num = 30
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
    source = tmp_path / "decup_source.mp4"
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=6.0,
        profile=_profile(1280, 720, fps_num=fps_num),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=1200,
                width=1280,
                height=720,
                fps_num=fps_num,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    segments = map_edited_window_to_source_clips(base, 1.0, 5.0)
    assert [int(item["source_in_frame"]) for item in segments] == [
        30,
        300,
        600,
    ]
    assert [int(item["duration_frames"]) for item in segments] == [
        30,
        60,
        30,
    ]
    assert [item["edited_start_sec"] for item in segments] == [
        pytest.approx(1.0),
        pytest.approx(2.0),
        pytest.approx(4.0),
    ]
    assert [item["edited_end_sec"] for item in segments] == [
        pytest.approx(2.0),
        pytest.approx(4.0),
        pytest.approx(5.0),
    ]
    assert [item["source_start_sec"] for item in segments] == [
        pytest.approx(1.0),
        pytest.approx(10.0),
        pytest.approx(20.0),
    ]
    assert map_edited_window_to_source_clips(base, 6.5, 7.0) == []
    with pytest.raises(ValueError, match="end_sec must be > start_sec"):
        map_edited_window_to_source_clips(base, 2.0, 2.0)
    with pytest.raises(ValueError, match="start_sec must be >= 0"):
        map_edited_window_to_source_clips(base, -1.0, 1.0)
