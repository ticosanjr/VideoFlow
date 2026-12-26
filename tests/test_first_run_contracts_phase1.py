"""Fase 1: contratos invioláveis de primeira execução."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

import numpy as np
import pytest
from PIL import Image
from pydantic import TypeAdapter
from vf_decup import models as decup_models
from vf_decup.planner import (
    _coalesce_short_internal_gaps,
    _normalize_split_segments,
)

from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    _apply_pip_scene_crop,
    compile_envelope_kdenlive,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    compile_kdenlive_project,
)
from vf_core.results_audit import audit_kdenlive_xml


def _segment(
    clip_id: str,
    *,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
    audio_source_in_sample: int,
    audio_source_out_sample: int,
    audio_timeline_in_sample: int,
    audio_timeline_out_sample: int,
    fps_num: int = 30,
    fps_den: int = 1,
) -> decup_models.CutSegment:
    return decup_models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=audio_source_in_sample,
        audio_source_out_sample=audio_source_out_sample,
        audio_timeline_in_sample=audio_timeline_in_sample,
        audio_timeline_out_sample=audio_timeline_out_sample,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=audio_source_in_sample,
        last_word_end_sample=audio_source_out_sample,
        applied_join_in="hard",
    )


def _media(
    *,
    fps_num: int = 30,
    fps_den: int = 1,
    total_frames: int = 600,
) -> decup_models.MediaInfo:
    return decup_models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=total_frames * fps_den / fps_num,
        width=1920,
        height=1080,
        fps_num=fps_num,
        fps_den=fps_den,
        total_frames=total_frames,
        has_audio=True,
    )


def test_clip_flag_cough_or_vocal_noise_synced_in_both_engines() -> None:
    from vf_cut.models import ClipFlag as CutClipFlag
    from vf_decup.models import ClipFlag as DecupClipFlag

    assert "COUGH_OR_VOCAL_NOISE" in get_args(CutClipFlag)
    assert "COUGH_OR_VOCAL_NOISE" in get_args(DecupClipFlag)
    assert (
        TypeAdapter(CutClipFlag).validate_python("COUGH_OR_VOCAL_NOISE")
        == "COUGH_OR_VOCAL_NOISE"
    )
    assert (
        TypeAdapter(DecupClipFlag).validate_python(
            "COUGH_OR_VOCAL_NOISE"
        )
        == "COUGH_OR_VOCAL_NOISE"
    )
    clip = decup_models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=1600,
        flags=["COUGH_OR_VOCAL_NOISE"],
    )
    assert clip.flags == ["COUGH_OR_VOCAL_NOISE"]


def test_opencv5_without_cascade_classifier_falls_back_safely(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import face_framing
    from vf_core import scene_map as scene_map_module
    from vf_core.scene_map import SceneMap

    assert face_framing.has_haar_cascade_support(None) is False
    assert face_framing.has_haar_cascade_support(SimpleNamespace()) is False
    assert (
        face_framing.has_haar_cascade_support(
            SimpleNamespace(
                CascadeClassifier=lambda _path: object(),
                data=SimpleNamespace(),
            )
        )
        is False
    )

    class _BrokenData:
        @property
        def haarcascades(self) -> str:
            raise AttributeError("removed in OpenCV 5")

    assert (
        face_framing.has_haar_cascade_support(
            SimpleNamespace(
                CascadeClassifier=lambda _path: object(),
                data=_BrokenData(),
            )
        )
        is False
    )
    assert (
        face_framing.has_haar_cascade_support(
            SimpleNamespace(
                CascadeClassifier=lambda _path: object(),
                data=SimpleNamespace(haarcascades="/tmp/haar"),
            )
        )
        is True
    )

    fake_cv2 = SimpleNamespace()
    face_framing._load_cascade_cached.cache_clear()
    monkeypatch.setattr(face_framing, "cv2", fake_cv2)
    try:
        with pytest.warns(
            RuntimeWarning,
            match="opencv_cascade_unavailable_fallback",
        ):
            anchor = face_framing.detect_face_anchor("fake.mp4")
    finally:
        face_framing._load_cascade_cached.cache_clear()
    assert anchor.used_fallback is True
    assert anchor.cx_norm == pytest.approx(0.50)
    assert anchor.cy_norm == pytest.approx(0.40)

    source = tmp_path / "source.mp4"
    source.write_bytes(b"fake-source")
    profile = KdenliveProfile(
        width=320, height=180, fps_num=30, fps_den=1
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=30,
    )
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=1.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=30,
                width=320,
                height=180,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[KdenliveTrackSpec(name="V1", kind="video", clips=[clip])],
    )
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    frame[30:100, 130:190] = 255
    monkeypatch.setattr(
        scene_map_module, "_import_cv2", lambda: SimpleNamespace()
    )
    monkeypatch.setattr(
        scene_map_module,
        "decode_video_frame_rgb",
        lambda *_args, **_kwargs: frame,
    )
    scene_path = tmp_path / "scene_map.json"
    with pytest.warns(
        RuntimeWarning,
        match="opencv_cascade_unavailable_fallback",
    ):
        generated = scene_map_module.build_scene_map(timeline, scene_path)
    assert scene_path.is_file()
    assert isinstance(generated, SceneMap)
    assert generated.segments
    assert generated.segments[0].has_face is True
    assert 0.10 <= generated.segments[0].cy <= 0.65

    from vf_shorts import face_tracker

    monkeypatch.setattr(face_tracker, "cv2", SimpleNamespace())
    face_tracker._load_cascade_cached.cache_clear()
    try:
        with pytest.warns(
            RuntimeWarning,
            match="opencv_cascade_unavailable_fallback",
        ):
            loaded = face_tracker._load_detectors()
        assert loaded is not None
        detectors, ffmpeg = loaded
        assert ffmpeg
        assert all(value is None for value in detectors.values())
        with pytest.warns(
            RuntimeWarning,
            match="opencv_cascade_unavailable_fallback",
        ):
            assert (
                face_tracker._load_cascade(
                    "haarcascade_frontalface_default.xml"
                )
                is None
            )
        video = tmp_path / "short_source.mp4"
        video.write_bytes(b"fake-video")
        frame_a = np.zeros((180, 320, 3), dtype=np.uint8)
        frame_a[30:90, 130:190] = 255
        frame_b = np.zeros((180, 320, 3), dtype=np.uint8)
        frame_b[35:95, 135:195] = 255
        monkeypatch.setattr(
            face_tracker,
            "_decode_segment_frames",
            lambda *_args, **_kwargs: (
                [(0, frame_a), (1, frame_b)],
                "ffmpeg_rgb",
                [],
                False,
            ),
        )
        with pytest.warns(
            RuntimeWarning,
            match="opencv_cascade_unavailable_fallback",
        ):
            points, counts, stats = face_tracker._track_points_in_range(
                video,
                {stage: None for stage in face_tracker._CASCADE_FILES},
                "ffmpeg",
                source_start_sec=0.0,
                source_end_sec=1.0,
                sample_fps=2.0,
                edited_start_sec=0.0,
                timeout_sec=5.0,
                progress_dir=None,
            )
        assert points
        assert counts[face_tracker.TRACKING_MOTION] >= 1
        assert stats["warning"] == "opencv_cascade_unavailable_fallback"
        for point in points:
            assert 0.10 <= point.cy <= 0.65
    finally:
        face_tracker._load_cascade_cached.cache_clear()


def test_decup_lip_sync_invariant_after_normalize_and_coalesce() -> None:
    media = _media(fps_num=30, fps_den=1, total_frames=600)
    frame_samples = 1600

    drifted_1 = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=30,
        audio_source_in_sample=0,
        audio_source_out_sample=30 * frame_samples + 900,
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=30 * frame_samples + 900,
    )
    drifted_2 = _segment(
        "s2",
        source_in_frame=50,
        source_out_frame=80,
        timeline_in_frame=30,
        timeline_out_frame=60,
        audio_source_in_sample=50 * frame_samples + 900,
        audio_source_out_sample=80 * frame_samples + 2200,
        audio_timeline_in_sample=30 * frame_samples + 900,
        audio_timeline_out_sample=60 * frame_samples + 2200,
    )
    normalized = _normalize_split_segments(
        [drifted_1, drifted_2],
        fps_num=30,
        fps_den=1,
        media_samples=media.duration_samples,
    )
    assert len(normalized) == 2
    for segment in normalized:
        assert (
            abs(
                segment.audio_timeline_in_sample
                - decup_models.frame_to_sample(
                    segment.timeline_in_frame, 30, 1
                )
            )
            <= frame_samples
        )
        assert (
            abs(
                segment.audio_timeline_out_sample
                - decup_models.frame_to_sample(
                    segment.timeline_out_frame, 30, 1
                )
            )
            <= frame_samples
        )
        assert (
            abs(
                (
                    segment.audio_timeline_out_sample
                    - segment.audio_timeline_in_sample
                )
                - (
                    decup_models.frame_to_sample(
                        segment.timeline_out_frame, 30, 1
                    )
                    - decup_models.frame_to_sample(
                        segment.timeline_in_frame, 30, 1
                    )
                )
            )
            <= frame_samples
        )

    coalesce_first = _segment(
        "s1",
        source_in_frame=0,
        source_out_frame=30,
        timeline_in_frame=0,
        timeline_out_frame=30,
        audio_source_in_sample=0,
        audio_source_out_sample=30 * frame_samples + 900,
        audio_timeline_in_sample=0,
        audio_timeline_out_sample=30 * frame_samples + 900,
    )
    coalesce_second = _segment(
        "s2",
        source_in_frame=38,
        source_out_frame=68,
        timeline_in_frame=30,
        timeline_out_frame=60,
        audio_source_in_sample=38 * frame_samples + 900,
        audio_source_out_sample=68 * frame_samples + 2000,
        audio_timeline_in_sample=30 * frame_samples + 900,
        audio_timeline_out_sample=60 * frame_samples + 2000,
    )
    coalesce_third = _segment(
        "s3",
        source_in_frame=80,
        source_out_frame=100,
        timeline_in_frame=60,
        timeline_out_frame=80,
        audio_source_in_sample=80 * frame_samples,
        audio_source_out_sample=100 * frame_samples,
        audio_timeline_in_sample=60 * frame_samples + 2000,
        audio_timeline_out_sample=80 * frame_samples,
    )
    rms = np.full(200, -20.0, dtype=np.float64)
    coalesced = _coalesce_short_internal_gaps(
        [coalesce_first, coalesce_second, coalesce_third],
        rms,
        max_bridge_sec=0.32,
        media=media,
    )
    assert len(coalesced) >= 2
    for segment in coalesced:
        assert (
            abs(
                segment.audio_timeline_in_sample
                - decup_models.frame_to_sample(
                    segment.timeline_in_frame, 30, 1
                )
            )
            <= frame_samples
        )
        assert (
            abs(
                segment.audio_timeline_out_sample
                - decup_models.frame_to_sample(
                    segment.timeline_out_frame, 30, 1
                )
            )
            <= frame_samples
        )
        assert (
            abs(
                (
                    segment.audio_timeline_out_sample
                    - segment.audio_timeline_in_sample
                ) / 48000.0
                - (
                    segment.timeline_out_frame
                    - segment.timeline_in_frame
                )
                / 30.0
            )
            <= 1.0 / 30.0
        )
    total_samples = decup_models.frame_to_sample(
        coalesced[-1].timeline_out_frame, 30, 1
    )
    plan = decup_models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="balanced",
        spacing=decup_models.resolve_spacing("balanced"),
        cut_mode="hard",
        segments=coalesced,
        total_timeline_samples=total_samples,
        edited_duration_sec=total_samples / 48000.0,
    )
    assert len(plan.segments) == len(coalesced)


def _pip_job(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "source_1080.mp4"
    source.write_bytes(b"source")
    broll_path = tmp_path / "broll_1080.mp4"
    broll_path.write_bytes(b"broll")
    profile = KdenliveProfile(
        width=1920, height=1080, fps_num=30, fps_den=1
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
    base_path = tmp_path / "base_pip.json"
    write_json_atomic(base_path, base)
    broll = AssetEntry(
        asset_id="b1",
        stage="broll",
        kind="video",
        path=str(broll_path),
        start_sec=1.0,
        end_sec=3.0,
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
    manifest_path = tmp_path / "manifests" / "broll_pip.json"
    write_json_atomic(manifest_path, manifest)
    job = JobState(
        job_id="phase1-pip-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        completed_stages=["cut"],
        manifests={"broll": str(manifest_path)},
    )
    job_path = tmp_path / "job_pip.json"
    write_json_atomic(job_path, job)
    return job_path, source, broll_path


def _filter_services(entry: ET.Element) -> list[str]:
    services: list[str] = []
    for filter_element in entry.findall("filter"):
        props = {
            prop.get("name") or "": prop.text or ""
            for prop in filter_element.findall("property")
        }
        services.append(
            str(
                props.get("kdenlive_id")
                or props.get("mlt_service")
                or ""
            )
        )
    return services


def test_pip_crop_drawbox_fade_qtblend_order_and_valid_crop(
    tmp_path: Path,
) -> None:
    job_path, source, _broll = _pip_job(tmp_path)
    output = tmp_path / "pip.kdenlive"
    compile_envelope_kdenlive(job_path, output)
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
    assert pip_entries
    for entry in pip_entries:
        services = _filter_services(entry)
        assert "avfilter.crop" in services
        assert "avfilter.drawbox" in services
        assert "qtblend" in services
        fade_indices = [
            index
            for index, service in enumerate(services)
            if service in {"fade_from_black", "fade_to_black"}
        ]
        assert fade_indices
        assert services.index("avfilter.crop") < services.index(
            "avfilter.drawbox"
        )
        assert services.index("avfilter.drawbox") < min(fade_indices)
        assert max(fade_indices) < services.index("qtblend")
        crop_props = {
            prop.get("name") or "": prop.text or ""
            for filter_element in entry.findall("filter")
            if any(
                prop.get("name") == "mlt_service"
                and prop.text == "avfilter.crop"
                for prop in filter_element.findall("property")
            )
            for prop in filter_element.findall("property")
        }
        crop_w = int(crop_props["av.w"])
        crop_h = int(crop_props["av.h"])
        crop_x = int(crop_props["av.x"])
        crop_y = int(crop_props["av.y"])
        assert 2 <= crop_w <= 1920
        assert 2 <= crop_h <= 1080
        assert 0 <= crop_x <= 1920 - crop_w
        assert 0 <= crop_y <= 1080 - crop_h
    codes = {str(item.get("code") or "") for item in audit_kdenlive_xml(output)}
    assert "pip_fade_before_drawbox" not in codes
    assert "entry_exceeds_producer_out" not in codes

    from vf_core.scene_map import SceneMap

    bare_entry = AssetEntry(
        asset_id="narrator_pip",
        stage="broll",
        kind="video",
        path=str(source),
        start_sec=0.0,
        end_sec=1.0,
        duration_sec=1.0,
        z_hint=20,
        approved=True,
        meta={
            "narrator_pip": True,
            "pip": True,
            "width": 1920,
            "height": 1080,
        },
    )
    cropped = _apply_pip_scene_crop(
        bare_entry,
        SceneMap(
            source_video=str(source),
            segments=[],
            dominant_speaker_x=0.5,
            dominant_speaker_y=0.4,
        ),
        KdenliveProfile(
            width=1920, height=1080, fps_num=30, fps_den=1
        ),
    )
    crop = cropped.meta["crop"]
    crop_w = 1920 - int(crop["left"]) - int(crop["right"])
    crop_h = 1080 - int(crop["top"]) - int(crop["bottom"])
    assert crop_w > 0 and crop_h > 0
    assert crop_w <= 1920 and crop_h <= 1080
    assert int(crop["left"]) >= 0 and int(crop["top"]) >= 0
    assert int(crop["right"]) >= 0 and int(crop["bottom"]) >= 0


def test_kdenlive_entry_bounds_length_one_and_image_clamp(
    tmp_path: Path,
) -> None:
    video_source = tmp_path / "one_frame.mp4"
    video_source.write_bytes(b"one-frame")
    image_path = tmp_path / "card.png"
    Image.new("RGB", (64, 64), (20, 120, 220)).save(image_path)
    profile = KdenliveProfile(
        width=1280, height=720, fps_num=30, fps_den=1
    )
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="one_frame",
                path=str(video_source),
                kind="video",
                duration_frames=1,
            ),
            KdenliveAsset(
                asset_id="image_short",
                path=str(image_path),
                kind="image",
                duration_frames=5,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1 Voz",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="one_frame",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=1,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1 Principal",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="one_frame",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=1,
                    ),
                    KdenliveClipItem(
                        asset_id="image_short",
                        timeline_in_frame=1,
                        source_in_frame=3,
                        duration_frames=10,
                    ),
                ],
            )
        ],
    )
    output = tmp_path / "bounds.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()
    producers = {
        str(element.get("id") or ""): element
        for element in root
        if element.get("id")
    }
    for entry in root.iter("entry"):
        producer = producers.get(str(entry.get("producer") or ""))
        if producer is None:
            continue
        producer_out = str(producer.get("out") or "")
        entry_out = str(entry.get("out") or "")
        assert entry_out
        assert producer_out
        assert entry_out <= producer_out
    findings = audit_kdenlive_xml(output)
    codes = {str(item.get("code") or "") for item in findings}
    assert "entry_exceeds_producer_out" not in codes
    one_frame_chain = next(
        element
        for element in root
        if element.get("id") == "chain0"
    )
    assert one_frame_chain.get("out") == "00:00:00.000"
    one_frame_entry = next(
        entry
        for entry in root.iter("entry")
        if entry.get("producer") == "chain0"
    )
    assert one_frame_entry.get("in") == "00:00:00.000"
    assert one_frame_entry.get("out") == "00:00:00.000"


def test_camera_fx_micro_gap_367ms_audits_clean(
    tmp_path: Path,
) -> None:
    from vf_core.envelope import _apply_v1_camera_fx

    profile = KdenliveProfile(
        width=1280, height=720, fps_num=30, fps_den=1
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=90,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=90,
            source_in_frame=90,
            duration_frames=11,
            av_group_key="cut-2",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=101,
            source_in_frame=101,
            duration_frames=90,
            av_group_key="cut-3",
        ),
    ]
    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
        },
        {
            "frame_offset": 190,
            "x": -64,
            "y": -36,
            "width": 1408,
            "height": 792,
        },
    ]
    camera_items = [
        {
            "start_sec": 0.0,
            "end_sec": 191 / 30,
            "effect": "zoom_in",
            "keyframes": keyframes,
        }
    ]
    applied = _apply_v1_camera_fx(
        KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        camera_items,
        profile,
    )
    micro = next(
        clip for clip in applied.clips if clip.timeline_in_frame == 90
    )
    assert micro.duration_frames == 11
    assert micro.transform_keyframes == []

    source = tmp_path / "camera_source.mp4"
    source.write_bytes(b"camera-source")
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=round(191 / 30, 6),
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=191,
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
    base_path = tmp_path / "base_camera.json"
    write_json_atomic(base_path, base)
    manifest_path = tmp_path / "manifests" / "motion_camera.json"
    write_json_atomic(
        manifest_path,
        StageManifest(
            stage="motion",
            base_video=str(source),
            assets=[],
            created_at_utc="2026-12-19T00:00:00Z",
            meta={"v1_camera_fx": camera_items},
        ),
    )
    job = JobState(
        job_id="phase1-camera-job",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        completed_stages=["cut"],
        manifests={"motion": str(manifest_path)},
    )
    job_path = tmp_path / "job_camera.json"
    write_json_atomic(job_path, job)
    output = tmp_path / "camera.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    codes = {
        str(item.get("code") or "")
        for item in audit_kdenlive_xml(output)
    }
    assert not any(code.startswith("camera_fx_") for code in codes)
    assert not any(code.startswith("qtblend_") for code in codes)


def _motion_job(
    tmp_path: Path,
    *,
    duration_sec: float = 20.0,
    scene_map: Any | None = None,
) -> Path:
    work = tmp_path / "motion_job"
    work.mkdir(parents=True, exist_ok=True)
    video = work / "base.mp4"
    video.write_bytes(b"fake-base")
    profile = KdenliveProfile(
        width=320, height=180, fps_num=30, fps_den=1
    )
    frames = int(round(duration_sec * 30))
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=duration_sec,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=frames,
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
        edited_duration_sec=duration_sec,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=duration_sec,
                source_start_sec=0.0,
                source_end_sec=duration_sec,
                text="teste de contrato",
                words=[
                    EditedWord(
                        word="teste",
                        edited_start_sec=0.0,
                        edited_end_sec=duration_sec,
                        source_start_sec=0.0,
                        source_end_sec=duration_sec,
                    )
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="phase1-motion-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    if scene_map is not None:
        scene_path = work / "scene_map.json"
        write_json_atomic(scene_path, scene_map)
        job = job.model_copy(update={"scene_map_path": str(scene_path)})
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_mograph_center_and_site3d_relocate_and_manifest_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_mograph import pipeline as mograph_pipeline
    from vf_mograph.models import MotionPlacement, MotionRenderManifest

    from vf_core.scene_map import SceneMap, SceneSegment

    left_face = SceneMap(
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=10.0,
                cx=0.28,
                cy=0.40,
                bw=0.20,
                bh=0.30,
                has_face=True,
            )
        ]
    )
    centered = MotionPlacement(
        kind="graphic",
        asset_id="g01",
        template="quote_card",
        start_sec=1.0,
        end_sec=3.0,
        params={"quote": "oi", "author": "eu"},
        dock="center",
    )
    relocated = mograph_pipeline._resolve_face_safe_dock(
        centered,
        left_face,
        0,
        relocate_centered=True,
    )
    assert relocated != "center"
    assert relocated == "right"

    site_3d = SimpleNamespace(
        kind="graphic",
        template="site_3d",
        dock="auto",
        params={},
        start_sec=1.0,
        end_sec=3.0,
        asset_id="site_3d",
    )
    assert mograph_pipeline._resolve_face_safe_dock(
        site_3d, left_face, 0
    ) in {"top_right", "right", "bottom"}
    wide_face = SceneMap(
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=10.0,
                cx=0.50,
                cy=0.40,
                bw=0.90,
                bh=0.40,
                has_face=True,
            )
        ]
    )
    assert mograph_pipeline._resolve_face_safe_dock(
        site_3d, wide_face, 0, prefer_bottom=True
    ) == "bottom"

    job_path = _motion_job(tmp_path, scene_map=left_face)
    probe = SimpleNamespace(
        total_frames=600,
        duration_sec=20.0,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        video_stream_index=0,
        audio_stream_index=1,
        has_audio=True,
        file_size=0,
    )

    def fake_batch(jobs: list[Any], **_kwargs: Any):
        probes: dict[str, Any] = {}
        for job in jobs:
            dest = Path(job.output_webm)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"fake-alpha-webm")
            probes[str(job.asset_id)] = probe
        return probes, {}

    monkeypatch.setattr(
        mograph_pipeline, "render_html_alpha_webm_batch", fake_batch
    )
    monkeypatch.setattr(
        mograph_pipeline, "probe_media", lambda _path: probe
    )
    monkeypatch.setattr(
        mograph_pipeline, "probe_webm_has_alpha", lambda _path: True
    )
    result = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "centered_card",
                "kind": "graphic",
                "template": "quote_card",
                "params": {"quote": "oi", "author": "eu"},
                "dock": "center",
                "start_sec": 1.0,
                "end_sec": 3.0,
                "enforce_reading_time": False,
            }
        ],
        generate_review_html=False,
    )
    assert result.status == "completed"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = next(
        item for item in manifest.assets if item.asset_id == "centered_card"
    )
    assert asset.meta.get("dock") == "right"
    assert asset.screen_zone == "right"

    cached_webm = tmp_path / "mograph_12.webm"
    cached_webm.write_bytes(b"cached-mograph-12")
    second = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_out_cache",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "mograph_12",
                "kind": "graphic",
                "local_path": str(cached_webm),
                "start_sec": 1.0,
                "end_sec": 2.0,
                "enforce_reading_time": False,
            }
        ],
        generate_review_html=False,
    )
    assert second.status == "completed"
    assert "motion_manifest_missing:mograph_12" not in second.warnings
    second_manifest = read_json_model(
        Path(second.manifest_path), StageManifest
    )
    cached_asset = next(
        item
        for item in second_manifest.assets
        if item.asset_id == "mograph_12"
    )
    sidecar = Path(f"{cached_asset.path}.manifest.json")
    assert sidecar.is_file()
    parsed = MotionRenderManifest.model_validate_json(
        sidecar.read_text(encoding="utf-8")
    )
    assert parsed.timing is not None
    assert parsed.has_alpha is True
