"""Fase 4: detecção facial robusta e centralização exata em todos os layouts."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import vf_shorts.pipeline as pipeline_module
from PIL import Image
from vf_mograph.camera_fx import (
    DEFAULT_CAMERA_FX_PIVOT,
    build_camera_fx_keyframes,
)
from vf_shorts.models import FaceTrackPoint
from vf_shorts.pipeline import (
    _closer_facepip_crop,
    _closer_split_presenter_crop,
    create_short_project,
)

from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline, _apply_pip_scene_crop
from vf_core.face_framing import (
    FaceAnchor,
    _detect_scored_candidates,
    compute_cover_crop_box,
    compute_qtblend_cover_rect,
    detect_face_anchor,
    face_anchor_from_box,
    fallback_face_anchor,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.scene_map import SceneMap, SceneSegment, _scene_summary

WIDTH = 1280
HEIGHT = 720
FPS = 30
ANCHORS = (
    (0.22, 0.28),
    (0.78, 0.28),
    (0.22, 0.62),
    (0.78, 0.62),
)


def _anchor(cx: float, cy: float, *, bw: float = 0.20, bh: float = 0.28) -> FaceAnchor:
    return face_anchor_from_box(cx, cy, bw, bh)


def _face_box_in_output(
    rect: tuple[int, int, int, int],
    anchor: FaceAnchor,
    *,
    canvas_w: int,
    canvas_h: int,
) -> tuple[float, float, float, float, float, float]:
    x, y, w, h = rect
    center_x = x + anchor.cx_norm * w
    center_y = y + anchor.cy_norm * h
    left = x + (anchor.cx_norm - anchor.box_w_norm / 2.0) * w
    right = x + (anchor.cx_norm + anchor.box_w_norm / 2.0) * w
    top = y + (anchor.cy_norm - anchor.box_h_norm / 2.0) * h
    bottom = y + (anchor.cy_norm + anchor.box_h_norm / 2.0) * h
    assert left >= -1.0 and right <= canvas_w + 1.0
    assert top >= -1.0 and bottom <= canvas_h + 1.0
    return center_x, center_y, left, right, top, bottom


def _make_video(path: Path, *, seconds: float = 4.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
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
        stage="face_centering_fixture_video",
    )
    return path


def _transcript(video: Path, *, seconds: float = 4.0) -> Path:
    sentences: list[EditedSentence] = []
    count = max(1, int(seconds // 2.0))
    for index in range(count):
        start = index * 2.0
        end = min(seconds, start + 1.8)
        tokens = ["fala", "curta", "de", "teste"]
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
        edited_duration_sec=seconds,
        sentences=sentences,
    )
    path = video.with_name(video.stem + "_transcript.json")
    write_json_atomic(path, transcript)
    return path


def _job(
    video: Path,
    transcript: Path,
    *,
    scene_map: SceneMap | None = None,
    seconds: float = 4.0,
) -> Path:
    cuts = max(1, int(seconds // 2.0))
    per = int(round(seconds * FPS / cuts))
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * per,
            source_in_frame=index * per,
            duration_frames=per,
            av_group_key=f"cut-{index + 1}",
        )
        for index in range(cuts)
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=seconds,
        profile=KdenliveProfile(width=WIDTH, height=HEIGHT, fps_num=FPS, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=int(round(seconds * FPS)),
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
    scene_path: Path | None = None
    if scene_map is not None:
        scene_path = video.with_name(video.stem + "_scene_map.json")
        write_json_atomic(scene_path, scene_map)
    job_path = video.with_name(video.stem + "_job.json")
    write_json_atomic(
        job_path,
        JobState(
            job_id="face-centering-layout-job",
            project_dir=str(video.parent.resolve()),
            source_video=str(video.resolve()),
            base_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript.resolve()),
            scene_map_path=str(scene_path.resolve()) if scene_path else "",
            completed_stages=["cut"],
        ),
    )
    return job_path


@pytest.fixture(scope="module")
def layout_media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("face_centering_media")
    video = _make_video(root / "source.mp4")
    transcript = _transcript(video)
    job_path = _job(video, transcript)
    bottom = root / "bottom.png"
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH]
    rgb = np.stack(
        (
            (xx * 255 // max(1, WIDTH - 1)).astype(np.uint8),
            (yy * 255 // max(1, HEIGHT - 1)).astype(np.uint8),
            np.full((HEIGHT, WIDTH), 120, dtype=np.uint8),
        ),
        axis=-1,
    )
    Image.fromarray(rgb, mode="RGB").save(bottom, format="PNG")
    return {"video": video, "transcript": transcript, "job": job_path, "bottom": bottom}


def test_geometry_exact_centering_face_visibility_and_zero_black_bars() -> None:
    targets = (
        (1080, 1920, 0.36),
        (1080, 960, 0.42),
        (324, 576, 0.40),
    )
    for cx, cy in ANCHORS:
        anchor = _anchor(cx, cy)
        for target_w, target_h, eye_y in targets:
            x, y, w, h = compute_cover_crop_box(
                1920,
                1080,
                target_w,
                target_h,
                anchor,
                target_eye_y_ratio=eye_y,
            )
            assert 0 <= x and x + w <= 1920
            assert 0 <= y and y + h <= 1080
            assert w % 2 == 0 and h % 2 == 0
            assert abs(w / h - target_w / target_h) <= 0.02
            face_left = (cx - anchor.box_w_norm / 2.0) * 1920
            face_right = (cx + anchor.box_w_norm / 2.0) * 1920
            face_top = (cy - anchor.box_h_norm / 2.0) * 1080
            face_bottom = (cy + anchor.box_h_norm / 2.0) * 1080
            assert x <= face_left + 1.0 and x + w >= face_right - 1.0
            assert y <= face_top + 1.0 and y + h >= face_bottom - 1.0
            # Headroom/chin margins when the source geometry allows them.
            top_head = (cy - 0.70 * anchor.box_h_norm) * 1080
            chin = (cy + 0.65 * anchor.box_h_norm) * 1080
            assert y <= top_head + 1.0
            assert y + h >= chin - 1.0
            rect = compute_qtblend_cover_rect(
                1920,
                1080,
                target_w,
                target_h,
                anchor,
                scale_mult=1.45,
                target_eye_y_ratio=eye_y,
                slot_x=10,
                slot_y=20,
            )
            rx, ry, rw, rh = rect
            assert rw >= target_w and rh >= target_h
            assert rx <= 10 and ry <= 20
            assert rx + rw >= 10 + target_w
            assert ry + rh >= 20 + target_h
            # Face remains inside the covering rect.
            left = rx + (cx - anchor.box_w_norm / 2.0) * rw
            right = rx + (cx + anchor.box_w_norm / 2.0) * rw
            assert left >= -1.0 and right <= target_w + 11.0
            # Close-up: requested zoom is reduced so the face is not cut.
            close_anchor = _anchor(cx, cy, bw=0.30, bh=0.65)
            close_crop = compute_cover_crop_box(
                1920,
                1080,
                target_w,
                target_h,
                close_anchor,
                target_eye_y_ratio=eye_y,
                zoom=1.35,
            )
            base_crop = compute_cover_crop_box(
                1920,
                1080,
                target_w,
                target_h,
                close_anchor,
                target_eye_y_ratio=eye_y,
                zoom=1.0,
            )
            c_left = (cx - close_anchor.box_w_norm / 2.0) * 1920
            c_right = (cx + close_anchor.box_w_norm / 2.0) * 1920
            c_top = (cy - close_anchor.box_h_norm / 2.0) * 1080
            c_bottom = (cy + close_anchor.box_h_norm / 2.0) * 1080
            assert close_crop[2] >= base_crop[2] - 2
            assert close_crop[3] >= base_crop[3] - 2
            assert close_crop[0] <= max(0.0, c_left) + 1.0
            assert close_crop[0] + close_crop[2] >= min(1920.0, c_right) - 1.0
            if c_top >= 0.0:
                assert close_crop[1] <= c_top + 1.0
            if c_bottom <= 1080.0:
                assert close_crop[1] + close_crop[3] >= c_bottom - 1.0


def test_geometry_rejects_nonfinite_parameters() -> None:
    anchor = _anchor(0.5, 0.4)
    with pytest.raises(ValueError):
        compute_cover_crop_box(1920, 1080, 1080, 1920, anchor, zoom=float("nan"))
    with pytest.raises(ValueError):
        compute_qtblend_cover_rect(
            1920,
            1080,
            1080,
            1920,
            anchor,
            target_eye_y_ratio=float("inf"),
        )


def _fake_cv2_for_face_detection() -> Any:
    class _Cascade:
        def __init__(self, filename: str) -> None:
            self.filename = filename
            self.eye_offset = 0

        def empty(self) -> bool:
            return False

        def detectMultiScale(self, gray: Any, **_kwargs: Any) -> list[Any]:
            name = self.filename
            if "eye" in name:
                # Two distinct eye-sized detections in the upper face ROI.
                return [(10, 10, 24, 18), (60, 10, 24, 18)]
            if "alt2" in name:
                # High-contrast lateral distractor (no eye support).
                return [(40, 120, 120, 120)]
            if "default" in name or "alt.xml" in name:
                return [(380, 120, 140, 160)]
            if "profileface" in name:
                return []
            return []

    def _classifier(path: str) -> _Cascade:
        return _Cascade(Path(path).name)

    return SimpleNamespace(
        VideoCapture=lambda _path: _Capture(),
        CascadeClassifier=_classifier,
        data=SimpleNamespace(haarcascades="/tmp/fake_haar"),
        CAP_PROP_FPS=5,
        CAP_PROP_FRAME_COUNT=7,
        CAP_PROP_POS_FRAMES=1,
        CAP_PROP_POS_MSEC=0,
        CAP_PROP_FRAME_MODE=0,
        COLOR_BGR2GRAY=6,
    )


class _Capture:
    def __init__(self) -> None:
        self.released = False

    def isOpened(self) -> bool:
        return True

    def get(self, prop: int) -> float:
        if prop == 5:
            return 30.0
        if prop == 7:
            return 150.0
        return 0.0

    def set(self, _prop: int, _value: float) -> bool:
        return True

    def read(self) -> tuple[bool, Any]:
        return True, SimpleNamespace(shape=(360, 640))

    def release(self) -> None:
        self.released = True


def test_detection_eye_consensus_beats_high_contrast_lateral_distractor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import face_framing

    fake_cv2 = _fake_cv2_for_face_detection()
    face_framing._load_cascade_cached.cache_clear()
    monkeypatch.setattr(face_framing, "cv2", fake_cv2)
    try:
        anchor = detect_face_anchor("video.mp4", min_samples=5)
    finally:
        face_framing._load_cascade_cached.cache_clear()
    assert anchor.used_fallback is False
    assert anchor.cx_norm == pytest.approx((380 + 70) / 640, abs=0.03)
    assert anchor.cy_norm == pytest.approx((120 + 80) / 360, abs=0.03)

    # Scoring directly shows the distractor (6% face area) loses to the
    # supported face with eyes and cascade consensus.
    fake_specs = [
        (
            "haarcascade_frontalface_alt2.xml",
            fake_cv2.CascadeClassifier(
                "haarcascade_frontalface_alt2.xml"
            ),
        ),
        (
            "haarcascade_frontalface_default.xml",
            fake_cv2.CascadeClassifier(
                "haarcascade_frontalface_default.xml"
            ),
        ),
        (
            "haarcascade_frontalface_alt.xml",
            fake_cv2.CascadeClassifier(
                "haarcascade_frontalface_alt.xml"
            ),
        ),
    ]
    eye_cascades = [
        fake_cv2.CascadeClassifier("haarcascade_eye_tree_eyeglasses.xml"),
        fake_cv2.CascadeClassifier("haarcascade_eye.xml"),
    ]
    scored = _detect_scored_candidates(
        np.zeros((360, 640), dtype=np.uint8),
        cascades=fake_specs,
        eye_cascades=eye_cascades,
        frame_width=640,
        frame_height=360,
    )
    assert scored
    best = scored[0][0]
    assert best.cx_norm == pytest.approx(450 / 640, abs=0.03)


def test_no_face_fallback_and_scene_map_separates_camera_modes() -> None:
    fallback = fallback_face_anchor()
    assert (fallback.cx_norm, fallback.cy_norm) == (0.5, 0.40)
    assert detect_face_anchor("/tmp/does-not-exist.mp4").used_fallback is True

    segments = [
        SceneSegment(
            start_sec=0.0,
            end_sec=4.0,
            cx=0.48,
            cy=0.38,
            bw=0.30,
            bh=0.34,
            has_face=True,
            is_screen_recording=False,
        ),
        SceneSegment(
            start_sec=4.0,
            end_sec=8.0,
            cx=0.86,
            cy=0.82,
            bw=0.12,
            bh=0.18,
            has_face=True,
            in_corner=True,
            is_screen_recording=True,
        ),
    ]
    dominant_x, dominant_y, ratio = _scene_summary(segments)
    assert dominant_x == pytest.approx(0.48)
    assert dominant_y == pytest.approx(0.38)
    assert ratio == pytest.approx(0.5)


def test_full_face_layout_centers_shifted_faces(
    tmp_path: Path,
    layout_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for cx, cy in ((0.22, 0.28), (0.78, 0.62)):
        pipeline_module._TRACKING_WINDOW_CACHE.clear()
        points = [
            FaceTrackPoint(time_sec=0.5, cx=cx, cy=cy, bw=0.16, bh=0.24),
            FaceTrackPoint(time_sec=2.5, cx=cx, cy=cy, bw=0.16, bh=0.24),
        ]

        def _fake_track(*_args: Any, _points=points, **_kwargs: Any):
            return _points, "haar_face", []

        monkeypatch.setattr(
            pipeline_module,
            "track_speaker_from_segments_detailed",
            _fake_track,
        )
        result = create_short_project(
            output_dir=tmp_path / f"full_{cx}_{cy}",
            start_sec=0.0,
            end_sec=4.0,
            job_state_path=layout_media["job"],
            layout="full_face",
            track_face=True,
            short_name="short_full",
        )
        payload = json.loads(
            Path(result.base_timeline_path).read_text(encoding="utf-8")
        )
        v1 = next(
            track
            for track in payload["tracks"]
            if track["kind"] == "video" and track["name"] == "V1"
        )
        anchor = _anchor(cx, cy, bw=0.16, bh=0.24)
        for clip in v1["clips"]:
            rect = clip["transform_keyframes"][0]
            box = (
                int(rect["x"]),
                int(rect["y"]),
                int(rect["width"]),
                int(rect["height"]),
            )
            assert box[0] <= 0 and box[1] <= 0
            assert box[0] + box[2] >= 1080
            assert box[1] + box[3] >= 1920
            center_x, center_y, *_ = _face_box_in_output(
                box,
                anchor,
                canvas_w=1080,
                canvas_h=1920,
            )
            assert abs(center_x - 540.0) / 1080.0 < 0.03
            assert abs(center_y - 0.36 * 1920.0) / 1920.0 < 0.03


def test_split_and_speaker_split_use_exact_1080x960_top_slot() -> None:
    for cx, cy in ANCHORS:
        anchor = _anchor(cx, cy)
        crop = _closer_split_presenter_crop(
            source_width=1920,
            source_height=1080,
            target_width=1080,
            top_h=960,
            cx=cx,
            cy=cy,
            bw=anchor.box_w_norm,
            bh=anchor.box_h_norm,
        )
        crop_w = 1920 - int(crop.left) - int(crop.right)
        crop_h = 1080 - int(crop.top) - int(crop.bottom)
        assert crop_w % 2 == 0 and crop_h % 2 == 0
        assert abs(crop_w / crop_h - 1080 / 960) <= 0.02
        assert 0 <= int(crop.left) <= 1920 - crop_w
        assert 0 <= int(crop.top) <= 1080 - crop_h
        face_left = (cx - anchor.box_w_norm / 2.0) * 1920
        face_right = (cx + anchor.box_w_norm / 2.0) * 1920
        face_top = (cy - anchor.box_h_norm / 2.0) * 1080
        face_bottom = (cy + anchor.box_h_norm / 2.0) * 1080
        assert int(crop.left) <= face_left + 1.0
        assert int(crop.left) + crop_w >= face_right - 1.0
        assert int(crop.top) <= face_top + 1.0
        assert int(crop.top) + crop_h >= face_bottom - 1.0
        # Mapping the crop 1:1 to the top slot never leaves the face outside.
        out_left = (face_left - int(crop.left)) / crop_w * 1080
        out_right = (face_right - int(crop.left)) / crop_w * 1080
        out_top = (face_top - int(crop.top)) / crop_h * 960
        out_bottom = (face_bottom - int(crop.top)) / crop_h * 960
        assert 0.0 <= out_left and out_right <= 1080.0
        assert 0.0 <= out_top and out_bottom <= 960.0
        # When cx is reachable, horizontal centering error must be < 3%.
        ideal_x = cx * 1920 - crop_w / 2.0
        if 0.0 <= ideal_x <= 1920 - crop_w:
            out_center_x = (cx * 1920 - int(crop.left)) / crop_w * 1080
            assert abs(out_center_x - 540.0) / 1080.0 < 0.03


def test_screen_speaker_split_adapted_segment_uses_1080x960_slot(
    tmp_path: Path,
    layout_media: dict[str, Path],
) -> None:
    scene_map = SceneMap(
        source_video=str(layout_media["video"]),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=2.0,
                cx=0.43,
                cy=0.40,
                bw=0.20,
                bh=0.28,
                has_face=True,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=2.0,
                end_sec=4.0,
                cx=0.62,
                cy=0.62,
                bw=0.20,
                bh=0.28,
                has_face=True,
                is_screen_recording=False,
            ),
        ],
    )
    job_path = _job(
        layout_media["video"],
        layout_media["transcript"],
        scene_map=scene_map,
    )
    result = create_short_project(
        output_dir=tmp_path / "speaker_split",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=True,
        short_name="short_speaker",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    v1_clips = tracks["V1"]["clips"]
    assert len(v1_clips) == 2
    for clip in v1_clips:
        rect = clip["transform_keyframes"][0]
        assert (
            rect["x"],
            rect["y"],
            rect["width"],
            rect["height"],
        ) == (0, 0, 1080, 960)
        assert clip.get("crop") is not None


def test_pip_v4_crop_uses_per_segment_anchor_and_eye_line_040() -> None:
    profile = KdenliveProfile(
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    for cx, cy in ((0.43, 0.40), (0.38, 0.62)):
        entry = AssetEntry(
            asset_id="narrator_pip",
            stage="broll",
            kind="video",
            path="/tmp/presenter.mp4",
            start_sec=0.0,
            end_sec=2.0,
            duration_sec=2.0,
            z_hint=20,
            approved=True,
            meta={
                "narrator_pip": True,
                "pip": True,
                "width": 1920,
                "height": 1080,
                "crop": {"left": 0, "right": 0, "top": 0, "bottom": 0},
            },
        )
        scene_map = SceneMap(
            source_video="/tmp/presenter.mp4",
            segments=[
                SceneSegment(
                    start_sec=0.0,
                    end_sec=2.0,
                    cx=cx,
                    cy=cy,
                    bw=0.20,
                    bh=0.28,
                    has_face=True,
                    is_screen_recording=False,
                )
            ],
        )
        cropped = _apply_pip_scene_crop(entry, scene_map, profile)
        crop = dict(cropped.meta["crop"])
        left = int(crop["left"])
        top = int(crop["top"])
        crop_w = 1920 - left - int(crop["right"])
        crop_h = 1080 - top - int(crop["bottom"])
        assert 0 <= left and left + crop_w <= 1920
        assert 0 <= top and top + crop_h <= 1080
        face_left = (cx - 0.10) * 1920
        face_right = (cx + 0.10) * 1920
        face_top = (cy - 0.14) * 1080
        face_bottom = (cy + 0.14) * 1080
        assert left <= face_left + 1.0 and left + crop_w >= face_right - 1.0
        assert top <= face_top + 1.0 and top + crop_h >= face_bottom - 1.0
        ideal_x = cx * 1920 - crop_w / 2.0
        if 0.0 <= ideal_x <= 1920 - crop_w:
            out_x = (cx * 1920 - left) / crop_w
            assert abs(out_x - 0.5) < 0.03


def test_camera_fx_pivots_on_face_and_never_creates_black_bars() -> None:
    width, height = 1920, 1080
    effects = (
        "zoom_in",
        "zoom_out",
        "punch_in",
        "punch_out",
        "drop_in",
        "snap_zoom_in",
        "drift_pan",
        "pan_left",
        "micro_drift",
        "slow_zoom_in_drop_out",
    )
    for cx, cy in ANCHORS:
        anchor = _anchor(cx, cy)
        for effect in effects:
            keyframes = build_camera_fx_keyframes(
                effect,  # type: ignore[arg-type]
                duration_frames=90,
                width=width,
                height=height,
                fps=30,
                anchor=anchor,
            )
            assert keyframes
            for item in keyframes:
                x = int(item["x"])
                y = int(item["y"])
                w = int(item["width"])
                h = int(item["height"])
                assert x <= 0 and y <= 0
                assert x + w >= width and y + h >= height
                left = x + (cx - 0.10) * w
                right = x + (cx + 0.10) * w
                top = y + (cy - 0.14) * h
                bottom = y + (cy + 0.14) * h
                assert left >= -1.0 and right <= width + 1.0
                assert top >= -1.0 and bottom <= height + 1.0
            first, last = keyframes[0], keyframes[-1]
            assert (first["x"], first["y"], first["width"], first["height"]) == (
                0,
                0,
                width,
                height,
            )
            assert (last["x"], last["y"], last["width"], last["height"]) == (
                0,
                0,
                width,
                height,
            )

    # Fallback pivot (0.5, 0.42) and nonfinite reject.
    fallback_keyframes = build_camera_fx_keyframes(
        "zoom_in",
        duration_frames=60,
        width=1280,
        height=720,
        fps=30,
    )
    interior = [
        item
        for item in fallback_keyframes
        if 0 < int(item["frame_offset"]) < 59
        and int(item["width"]) > 1280
    ]
    assert interior
    sample = interior[0]
    expected_x = round(
        DEFAULT_CAMERA_FX_PIVOT[0] * (1280 - int(sample["width"]))
    )
    expected_y = round(
        DEFAULT_CAMERA_FX_PIVOT[1] * (720 - int(sample["height"]))
    )
    assert int(sample["x"]) == max(1280 - int(sample["width"]), min(0, expected_x))
    assert int(sample["y"]) == max(720 - int(sample["height"]), min(0, expected_y))
    with pytest.raises(ValueError):
        build_camera_fx_keyframes(
            "zoom_in",
            duration_frames=30,
            width=1280,
            height=720,
            anchor={"cx_norm": float("nan"), "cy_norm": 0.4},
        )


def test_face_tracker_motion_mask_ignores_lower_hands_band(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_shorts import face_tracker

    # Motion only near the bottom (hands) is outside [0.10H, 0.65H].
    previous = np.zeros((360, 640), dtype=np.uint8)
    current = np.zeros((360, 640), dtype=np.uint8)
    current[300:340, 200:400] = 255
    monkeypatch.setattr(face_tracker, "cv2", None)
    centroid = face_tracker._saliency_centroid(previous, current)
    assert centroid is None
    # Motion in the upper face band is tracked.
    current_upper = np.zeros((360, 640), dtype=np.uint8)
    current_upper[80:140, 350:450] = 255
    upper = face_tracker._saliency_centroid(previous, current_upper)
    assert upper is not None
    assert upper[0] == pytest.approx(400 / 640, abs=0.08)
    assert upper[1] == pytest.approx(110 / 360, abs=0.08)
    # face pip crop keeps 100% of the face box and exact aspect.
    pip_w, pip_h, pip_x, pip_y = _closer_facepip_crop(
        1920,
        1080,
        324,
        576,
        cx=0.78,
        cy=0.62,
        bw=0.20,
        bh=0.28,
    )
    assert abs(pip_w / pip_h - 324 / 576) <= 0.02
    assert pip_x <= (0.78 - 0.10) * 1920 + 1
    assert pip_x + pip_w >= (0.78 + 0.10) * 1920 - 1
    assert pip_y <= (0.62 - 0.14) * 1080 + 1
    assert pip_y + pip_h >= (0.62 + 0.14) * 1080 - 1
