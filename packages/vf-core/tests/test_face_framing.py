from __future__ import annotations

from types import SimpleNamespace

import pytest

from vf_core import face_framing
from vf_core.face_framing import (
    FaceAnchor,
    compute_cover_crop_box,
    compute_qtblend_cover_rect,
    detect_face_anchor,
    face_anchor_from_box,
    fallback_face_anchor,
    is_plausible_face_anchor,
    stabilize_face_anchors,
)


def _anchor(
    cx: float,
    cy: float = 0.42,
    *,
    bw: float = 0.18,
    bh: float = 0.28,
    confidence: float = 0.9,
    sample_count: int = 5,
) -> FaceAnchor:
    return FaceAnchor(
        cx_norm=cx,
        cy_norm=cy,
        box_w_norm=bw,
        box_h_norm=bh,
        confidence=confidence,
        sample_count=sample_count,
        used_fallback=False,
    )


@pytest.mark.parametrize(
    ("src_w", "src_h", "target_w", "target_h", "cx", "cy"),
    [
        (1920, 1080, 1080, 1920, 0.43, 0.38),
        (1920, 1080, 1080, 960, 0.35, 0.40),
        (1280, 720, 1080, 960, 0.72, 0.45),
        (1280, 720, 324, 576, 0.50, 0.35),
        (640, 360, 1920, 1080, 0.62, 0.42),
    ],
)
def test_compute_cover_crop_box_invariants_and_alignment(
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    cx: float,
    cy: float,
) -> None:
    anchor = _anchor(cx, cy)
    x, y, w, h = compute_cover_crop_box(
        src_w,
        src_h,
        target_w,
        target_h,
        anchor,
    )
    assert w % 2 == 0 and h % 2 == 0
    assert 0 <= x <= src_w - w
    assert 0 <= y <= src_h - h
    target_aspect = target_w / target_h
    assert abs((w / h) - target_aspect) <= 0.02
    # Reachable horizontal/vertical centers align within 2 px.
    ideal_x = anchor.cx_norm * src_w - w / 2.0
    if 0.0 <= ideal_x <= src_w - w:
        assert abs((x + w / 2.0) - anchor.cx_norm * src_w) <= 2.0
    ideal_y = anchor.cy_norm * src_h - h * 0.40
    if 0.0 <= ideal_y <= src_h - h:
        assert abs((y + h * 0.40) - anchor.cy_norm * src_h) <= 2.0


def test_compute_cover_crop_box_clamps_edges_without_black_bars() -> None:
    left = compute_cover_crop_box(
        1920,
        1080,
        1080,
        1920,
        _anchor(0.02, 0.10),
    )
    assert left[0] == 0
    assert left[1] == 0
    assert 0 <= left[0] <= 1920 - left[2]
    assert 0 <= left[1] <= 1080 - left[3]

    right = compute_cover_crop_box(
        1920,
        1080,
        1080,
        1920,
        _anchor(0.98, 0.98),
    )
    assert right[0] + right[2] == 1920
    assert right[1] + right[3] == 1080


def test_compute_cover_crop_box_zoom_shrinks_around_face() -> None:
    anchor = _anchor(0.43, 0.38)
    base = compute_cover_crop_box(1920, 1080, 1080, 1920, anchor)
    zoomed = compute_cover_crop_box(
        1920,
        1080,
        1080,
        1920,
        anchor,
        zoom=1.20,
    )
    assert zoomed[2] < base[2]
    assert zoomed[3] < base[3]
    assert abs((zoomed[2] / zoomed[3]) - (base[2] / base[3])) <= 0.02
    assert abs((zoomed[0] + zoomed[2] / 2.0) - (anchor.cx_norm * 1920)) <= 2.0


@pytest.mark.parametrize(
    ("canvas_w", "canvas_h", "cx", "scale_mult"),
    [
        (1080, 1920, 0.43, 1.0),
        (1080, 1920, 0.10, 1.0),
        (1080, 1920, 0.94, 1.0),
        (1080, 1920, 0.43, 1.05),
        (1920, 1080, 0.62, 1.0),
    ],
)
def test_compute_qtblend_cover_rect_covers_and_centers(
    canvas_w: int,
    canvas_h: int,
    cx: float,
    scale_mult: float,
) -> None:
    anchor = _anchor(cx, 0.40)
    x, y, w, h = compute_qtblend_cover_rect(
        1920,
        1080,
        canvas_w,
        canvas_h,
        anchor,
        scale_mult=scale_mult,
    )
    assert w >= canvas_w and h >= canvas_h
    assert x <= 0 and y <= 0
    assert x + w >= canvas_w
    assert y + h >= canvas_h
    expected_x = max(
        canvas_w - w,
        min(0, round(canvas_w / 2.0 - anchor.cx_norm * w)),
    )
    assert x == expected_x


def test_compute_qtblend_cover_rect_matches_expected_9x16_scale() -> None:
    x, y, w, h = compute_qtblend_cover_rect(
        1920,
        1080,
        1080,
        1920,
        _anchor(0.43, 0.40),
    )
    assert (w, h) == (3413, 1920)
    assert y == 0
    assert x == round(1080 / 2.0 - 0.43 * 3413)
    assert x <= 0
    assert x + w >= 1080


def test_stabilize_face_anchors_rejects_cx_076_outlier() -> None:
    valid = [_anchor(0.43, 0.40) for _ in range(4)]
    outlier = _anchor(0.76, 0.40)
    stabilized = stabilize_face_anchors([*valid, outlier], None)
    assert len(stabilized) == 5
    outlier_result = stabilized[-1]
    assert abs(outlier_result.cx_norm - 0.43) <= 0.08
    assert all(abs(item.cx_norm - 0.43) <= 0.08 for item in stabilized)
    max_cx_delta = max(item.cx_norm for item in stabilized) - min(
        item.cx_norm for item in stabilized
    )
    assert max_cx_delta <= 0.08


def test_stabilize_face_anchors_filters_implausible_and_uses_fallback() -> None:
    tiny = _anchor(0.40, 0.40, bw=0.05, bh=0.10)
    assert tiny.box_w_norm * tiny.box_h_norm < 0.008
    deformed = _anchor(0.42, 0.40, bw=0.40, bh=0.15)
    low = _anchor(0.44, 0.92)
    prior = _anchor(0.43, 0.40)
    assert not is_plausible_face_anchor(tiny)
    assert not is_plausible_face_anchor(deformed)
    assert not is_plausible_face_anchor(low)
    stabilized = stabilize_face_anchors(
        [tiny, deformed, low, None],
        prior,
    )
    assert len(stabilized) == 4
    assert all(abs(item.cx_norm - 0.43) <= 1e-6 for item in stabilized)
    assert all(abs(item.cy_norm - 0.40) <= 1e-6 for item in stabilized)

    fallback_result = stabilize_face_anchors([None, tiny], None)
    assert all(item.used_fallback for item in fallback_result)
    assert all(abs(item.cx_norm - 0.5) <= 1e-6 for item in fallback_result)
    assert all(abs(item.cy_norm - 0.40) <= 1e-6 for item in fallback_result)


def test_face_anchor_from_box_clamps_and_fills_defaults() -> None:
    anchor = face_anchor_from_box(-0.2, 1.4, 0.0, 0.0)
    assert anchor.cx_norm == 0.0
    assert anchor.cy_norm == 1.0
    assert anchor.box_w_norm == pytest.approx(0.22)
    assert anchor.box_h_norm == pytest.approx(0.30)
    assert fallback_face_anchor().used_fallback is True


def test_detect_face_anchor_samples_multiple_frames_and_releases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Cascade:
        def empty(self) -> bool:
            return False

        def detectMultiScale(self, _gray: object, **_kwargs: object):
            return [(250, 100, 120, 120)]

    class _Capture:
        def __init__(self, path: str) -> None:
            self.path = path
            self.released = False
            self.reads = 0
            self.positions: list[float] = []

        def isOpened(self) -> bool:
            return True

        def get(self, prop: int) -> float:
            if prop == 5:
                return 30.0
            if prop == 7:
                return 150.0
            return 0.0

        def set(self, _prop: int, value: float) -> bool:
            self.positions.append(float(value))
            return True

        def read(self):
            self.reads += 1
            return True, SimpleNamespace(shape=(360, 640))

        def release(self) -> None:
            self.released = True

    capture = _Capture("video.mp4")
    fake_cv2 = SimpleNamespace(
        VideoCapture=lambda path: capture,
        CascadeClassifier=lambda _path: _Cascade(),
        data=SimpleNamespace(haarcascades="/tmp/fake_haar"),
        CAP_PROP_FPS=5,
        CAP_PROP_FRAME_COUNT=7,
        CAP_PROP_POS_FRAMES=1,
        CAP_PROP_POS_MSEC=0,
        COLOR_BGR2GRAY=6,
    )
    face_framing._load_cascade_cached.cache_clear()
    monkeypatch.setattr(face_framing, "cv2", fake_cv2)
    try:
        anchor = detect_face_anchor("video.mp4", min_samples=5)
    finally:
        face_framing._load_cascade_cached.cache_clear()
    assert capture.reads >= 5
    assert len(capture.positions) >= 5
    assert capture.released is True
    assert anchor.used_fallback is False
    assert anchor.cx_norm == pytest.approx(310 / 640, abs=0.02)
    assert anchor.cy_norm == pytest.approx(160 / 360, abs=0.02)
    assert anchor.sample_count >= 5


def test_detect_face_anchor_releases_on_open_failure_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Cascade:
        def empty(self) -> bool:
            return False

    class _FailingCapture:
        def __init__(self) -> None:
            self.released = False

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            self.released = True

    capture = _FailingCapture()
    fake_cv2 = SimpleNamespace(
        VideoCapture=lambda _path: capture,
        CascadeClassifier=lambda _path: _Cascade(),
        data=SimpleNamespace(haarcascades="/tmp/fake_haar"),
        CAP_PROP_FPS=5,
        CAP_PROP_FRAME_COUNT=7,
    )
    face_framing._load_cascade_cached.cache_clear()
    monkeypatch.setattr(face_framing, "cv2", fake_cv2)
    try:
        anchor = detect_face_anchor("corrupt.mp4")
    finally:
        face_framing._load_cascade_cached.cache_clear()
    assert capture.released is True
    assert anchor.used_fallback is True
    assert anchor.cx_norm == pytest.approx(0.5)
    assert anchor.cy_norm == pytest.approx(0.40)
