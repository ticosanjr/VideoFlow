"""Central face detection, stabilization and cover-framing geometry.

All narrator framing (9:16 full face, split-screen presenter crops,
face PiP and V4 PiP) derives anchors and crops from this module so
false positives and edge clamping are handled consistently.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

try:
    import cv2
except ImportError:  # pragma: no cover - optional OpenCV runtime
    cv2: Any = None

FALLBACK_CX_NORM = 0.5
FALLBACK_CY_NORM = 0.40
FALLBACK_BOX_W_NORM = 0.22
FALLBACK_BOX_H_NORM = 0.30
MIN_FACE_AREA_NORM = 0.008
MIN_FACE_ASPECT = 0.55
MAX_FACE_ASPECT = 1.80
MAX_FACE_CY_NORM = 0.85

_CASCADE_FILES = (
    "haarcascade_frontalface_alt2.xml",
    "haarcascade_frontalface_default.xml",
)


class FaceAnchor(BaseModel):
    """Normalized face anchor used by every framing calculation."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    cx_norm: float = Field(default=FALLBACK_CX_NORM, ge=0.0, le=1.0)
    cy_norm: float = Field(default=FALLBACK_CY_NORM, ge=0.0, le=1.0)
    box_w_norm: float = Field(default=FALLBACK_BOX_W_NORM, ge=0.0, le=1.0)
    box_h_norm: float = Field(default=FALLBACK_BOX_H_NORM, ge=0.0, le=1.0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    sample_count: int = Field(default=0, ge=0)
    used_fallback: bool = False


def fallback_face_anchor(sample_count: int = 0) -> FaceAnchor:
    """Deterministic safe fallback anchor when no valid face exists."""
    return FaceAnchor(
        cx_norm=FALLBACK_CX_NORM,
        cy_norm=FALLBACK_CY_NORM,
        box_w_norm=FALLBACK_BOX_W_NORM,
        box_h_norm=FALLBACK_BOX_H_NORM,
        confidence=0.0,
        sample_count=max(0, int(sample_count)),
        used_fallback=True,
    )


def face_anchor_from_box(
    cx: float,
    cy: float,
    bw: float,
    bh: float,
    *,
    confidence: float = 1.0,
    sample_count: int = 1,
    used_fallback: bool = False,
) -> FaceAnchor:
    """Build a ``FaceAnchor`` from normalized box values (0..1)."""
    raw_cx = float(cx)
    raw_cy = float(cy)
    clamped_cx = (
        min(1.0, max(0.0, raw_cx))
        if math.isfinite(raw_cx)
        else FALLBACK_CX_NORM
    )
    clamped_cy = (
        min(1.0, max(0.0, raw_cy))
        if math.isfinite(raw_cy)
        else FALLBACK_CY_NORM
    )
    raw_confidence = float(confidence)
    normalized_confidence = (
        min(1.0, max(0.0, raw_confidence))
        if math.isfinite(raw_confidence)
        else 0.0
    )
    raw_w = float(bw)
    raw_h = float(bh)
    box_w = (
        min(1.0, max(0.0, raw_w))
        if raw_w > 0.0 and math.isfinite(raw_w)
        else FALLBACK_BOX_W_NORM
    )
    box_h = (
        min(1.0, max(0.0, raw_h))
        if raw_h > 0.0 and math.isfinite(raw_h)
        else FALLBACK_BOX_H_NORM
    )
    return FaceAnchor(
        cx_norm=clamped_cx,
        cy_norm=clamped_cy,
        box_w_norm=box_w,
        box_h_norm=box_h,
        confidence=normalized_confidence,
        sample_count=max(0, int(sample_count)),
        used_fallback=bool(used_fallback),
    )


def is_plausible_face_anchor(anchor: FaceAnchor | None) -> bool:
    """Return True when the anchor box is plausible for a speaker face."""
    if anchor is None:
        return False
    values = (
        anchor.cx_norm,
        anchor.cy_norm,
        anchor.box_w_norm,
        anchor.box_h_norm,
        anchor.confidence,
    )
    if not all(math.isfinite(float(value)) for value in values):
        return False
    if not 0.0 <= anchor.cx_norm <= 1.0:
        return False
    if not 0.0 <= anchor.cy_norm <= 1.0:
        return False
    if anchor.cy_norm > MAX_FACE_CY_NORM:
        return False
    if anchor.box_w_norm <= 0.0 or anchor.box_h_norm <= 0.0:
        return False
    area = float(anchor.box_w_norm) * float(anchor.box_h_norm)
    if area < MIN_FACE_AREA_NORM:
        return False
    aspect = float(anchor.box_w_norm) / float(anchor.box_h_norm)
    return MIN_FACE_ASPECT <= aspect <= MAX_FACE_ASPECT


def _even_floor(value: float) -> int:
    number = max(2, int(math.floor(max(2.0, float(value)) + 1e-6)))
    return number - (number % 2)


def _choose_even_crop_dimensions(
    width_float: float,
    height_float: float,
    target_aspect: float,
    max_width: int,
    max_height: int,
) -> tuple[int, int]:
    width = min(max_width, _even_floor(width_float))
    height = min(max_height, _even_floor(height_float))
    width = max(2, width - (width % 2))
    height = max(2, height - (height % 2))
    base_error = abs(width / float(height) - target_aspect)
    if base_error <= 0.015:
        return width, height
    best = (base_error, width, height)
    for candidate_w in (width, width - 2, width + 2):
        for candidate_h in (height, height - 2, height + 2):
            if candidate_w < 2 or candidate_h < 2:
                continue
            if candidate_w % 2 or candidate_h % 2:
                continue
            if candidate_w > max_width or candidate_h > max_height:
                continue
            error = abs(candidate_w / float(candidate_h) - target_aspect)
            if error < best[0] - 1e-12:
                best = (error, candidate_w, candidate_h)
    return best[1], best[2]


def compute_cover_crop_box(
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    anchor: FaceAnchor,
    *,
    target_eye_y_ratio: float = 0.40,
    zoom: float = 1.0,
) -> tuple[int, int, int, int]:
    """Return an even ``(x, y, w, h)`` cover crop centered on ``anchor``.

    The crop always has the target aspect ratio, stays strictly inside
    the source (zero black bars) and aligns the face horizontally and
    vertically (eye line at ``target_eye_y_ratio``) when reachable.
    """
    src_width = int(src_w)
    src_height = int(src_h)
    target_width = int(target_w)
    target_height = int(target_h)
    if src_width < 2 or src_height < 2:
        raise ValueError("invalid_source_size")
    if target_width <= 0 or target_height <= 0:
        raise ValueError("invalid_target_size")
    zoom_value = float(zoom)
    if not math.isfinite(zoom_value) or zoom_value <= 0.0:
        zoom_value = 1.0
    zoom_value = max(1.0, zoom_value)
    eye_ratio = float(target_eye_y_ratio)
    if not math.isfinite(eye_ratio):
        eye_ratio = 0.40
    eye_ratio = min(1.0, max(0.0, eye_ratio))
    aspect = float(target_width) / float(target_height)
    limit_w = float(src_width) / zoom_value
    limit_h = float(src_height) / zoom_value
    if limit_w / limit_h > aspect:
        height_float = limit_h
        width_float = height_float * aspect
    else:
        width_float = limit_w
        height_float = width_float / aspect
    max_w = src_width - (src_width % 2)
    max_h = src_height - (src_height % 2)
    crop_w, crop_h = _choose_even_crop_dimensions(
        width_float,
        height_float,
        aspect,
        max_w,
        max_h,
    )
    ideal_x = float(anchor.cx_norm) * float(src_width) - crop_w / 2.0
    x = int(round(ideal_x))
    x = max(0, min(src_width - crop_w, x))
    ideal_y = float(anchor.cy_norm) * float(src_height) - crop_h * eye_ratio
    y = int(round(ideal_y))
    y = max(0, min(src_height - crop_h, y))
    return x, y, crop_w, crop_h


def compute_qtblend_cover_rect(
    src_w: int,
    src_h: int,
    canvas_w: int,
    canvas_h: int,
    anchor: FaceAnchor,
    *,
    scale_mult: float = 1.0,
    target_eye_y_ratio: float = 0.40,
) -> tuple[int, int, int, int]:
    """Return a covering ``(x, y, w, h)`` rect for ``qtblend`` (distort=0).

    The output always covers 100% of the canvas and centers the face
    horizontally at ``canvas_w / 2`` unless clamped at the edges.
    """
    src_width = int(src_w)
    src_height = int(src_h)
    canvas_width = int(canvas_w)
    canvas_height = int(canvas_h)
    if src_width <= 0 or src_height <= 0:
        raise ValueError("invalid_source_size")
    if canvas_width <= 0 or canvas_height <= 0:
        raise ValueError("invalid_canvas_size")
    mult = float(scale_mult)
    if not math.isfinite(mult) or mult < 1.0:
        mult = 1.0
    eye_ratio = float(target_eye_y_ratio)
    if not math.isfinite(eye_ratio):
        eye_ratio = 0.40
    eye_ratio = min(1.0, max(0.0, eye_ratio))
    cover_scale = max(
        float(canvas_width) / float(src_width),
        float(canvas_height) / float(src_height),
    )
    scale = cover_scale * mult
    width = max(canvas_width, int(round(float(src_width) * scale)))
    height = max(canvas_height, int(round(float(src_height) * scale)))
    desired_x = int(round(canvas_width / 2.0 - float(anchor.cx_norm) * width))
    x = max(canvas_width - width, min(0, desired_x))
    desired_y = int(
        round(float(canvas_height) * eye_ratio - float(anchor.cy_norm) * height)
    )
    y = max(canvas_height - height, min(0, desired_y))
    return x, y, width, height


def _median_value(values: Sequence[float], fallback: float) -> float:
    if not values:
        return fallback
    return float(statistics.median(float(value) for value in values))


def _prior_from_valid_samples(
    valid: Sequence[FaceAnchor],
    global_prior: FaceAnchor | None,
) -> FaceAnchor:
    if is_plausible_face_anchor(global_prior):
        assert global_prior is not None
        return global_prior.model_copy(deep=True)
    if not valid:
        return fallback_face_anchor()
    cx = _median_value([item.cx_norm for item in valid], FALLBACK_CX_NORM)
    cy = _median_value([item.cy_norm for item in valid], FALLBACK_CY_NORM)
    box_w = _median_value(
        [item.box_w_norm for item in valid],
        FALLBACK_BOX_W_NORM,
    )
    box_h = _median_value(
        [item.box_h_norm for item in valid],
        FALLBACK_BOX_H_NORM,
    )
    confidence = _median_value([item.confidence for item in valid], 1.0)
    sample_count = sum(max(1, int(item.sample_count)) for item in valid)
    candidate = FaceAnchor(
        cx_norm=min(1.0, max(0.0, cx)),
        cy_norm=min(1.0, max(0.0, cy)),
        box_w_norm=min(1.0, max(0.0, box_w)),
        box_h_norm=min(1.0, max(0.0, box_h)),
        confidence=min(1.0, max(0.0, confidence)),
        sample_count=sample_count,
        used_fallback=False,
    )
    if is_plausible_face_anchor(candidate):
        return candidate
    return fallback_face_anchor(sample_count)


def stabilize_face_anchors(
    clip_samples: list[FaceAnchor | None],
    global_prior: FaceAnchor | None,
    *,
    max_drift_x: float = 0.14,
    max_drift_y: float = 0.14,
) -> list[FaceAnchor]:
    """Reject outlier clip anchors using the robust global median.

    Implausible or missing samples and samples drifting more than
    ``max_drift_x``/``max_drift_y`` from the global median are replaced
    by the global prior, preventing false positives (e.g. screen faces
    at ``cx=0.76``) from causing framing jumps.
    """
    if not clip_samples:
        return []
    raw_drift_x = float(max_drift_x)
    raw_drift_y = float(max_drift_y)
    drift_x = max(0.0, raw_drift_x) if math.isfinite(raw_drift_x) else 0.14
    drift_y = max(0.0, raw_drift_y) if math.isfinite(raw_drift_y) else 0.14
    valid = [
        sample
        for sample in clip_samples
        if sample is not None and is_plausible_face_anchor(sample)
    ]
    if valid:
        median_cx = _median_value(
            [item.cx_norm for item in valid],
            FALLBACK_CX_NORM,
        )
        median_cy = _median_value(
            [item.cy_norm for item in valid],
            FALLBACK_CY_NORM,
        )
    else:
        median_cx = FALLBACK_CX_NORM
        median_cy = FALLBACK_CY_NORM
    has_prior = is_plausible_face_anchor(global_prior)
    can_reject_drift = has_prior or len(valid) >= 3
    prior = _prior_from_valid_samples(valid, global_prior)
    stabilized: list[FaceAnchor] = []
    for sample in clip_samples:
        if sample is None or not is_plausible_face_anchor(sample):
            stabilized.append(prior.model_copy(deep=True))
            continue
        drifts_from_median = (
            abs(float(sample.cx_norm) - median_cx) > drift_x
            or abs(float(sample.cy_norm) - median_cy) > drift_y
        )
        drifts_from_prior = has_prior and (
            abs(float(sample.cx_norm) - float(prior.cx_norm)) > drift_x
            or abs(float(sample.cy_norm) - float(prior.cy_norm)) > drift_y
        )
        if can_reject_drift and (drifts_from_median or drifts_from_prior):
            stabilized.append(prior.model_copy(deep=True))
            continue
        stabilized.append(sample.model_copy(deep=True))
    return stabilized


@lru_cache(maxsize=4)
def _load_cascade_cached(filename: str, classifier: Any, haar_dir: str) -> Any | None:
    try:
        cascade = classifier(str(Path(haar_dir) / filename))
    except Exception:  # noqa: BLE001 - missing cascade falls back
        return None
    try:
        if cascade.empty():
            return None
    except Exception:  # noqa: BLE001 - fakes without empty()
        return None
    return cascade


def _load_cascades() -> list[Any]:
    if cv2 is None:
        return []
    classifier = getattr(cv2, "CascadeClassifier", None)
    data = getattr(cv2, "data", None)
    haar_dir = getattr(data, "haarcascades", None)
    if not callable(classifier) or not haar_dir:
        return []
    cascades: list[Any] = []
    for filename in _CASCADE_FILES:
        cascade = _load_cascade_cached(filename, classifier, str(haar_dir))
        if cascade is not None:
            cascades.append(cascade)
    return cascades


def _frame_dimensions(frame: Any) -> tuple[int, int] | None:
    shape = getattr(frame, "shape", None)
    if not shape or len(shape) < 2:
        return None
    try:
        height = int(shape[0])
        width = int(shape[1])
    except (TypeError, ValueError, IndexError):
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height


def _frame_gray(frame: Any) -> Any:
    if cv2 is None:
        return frame
    shape = getattr(frame, "shape", None)
    if shape is None or len(shape) < 3:
        return frame
    try:
        return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    except Exception:  # noqa: BLE001 - frame already grayscale/fake
        return frame


def _detect_faces_in_gray(
    gray: Any,
    cascades: Sequence[Any],
    *,
    frame_width: int,
    frame_height: int,
) -> list[tuple[int, int, int, int]]:
    min_side = max(16, int(round(min(frame_width, frame_height) * 0.04)))
    for cascade in cascades:
        try:
            faces = cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(min_side, min_side),
            )
        except TypeError:
            try:
                faces = cascade.detectMultiScale(gray)
            except Exception:  # noqa: BLE001 - cascade failure ignored
                continue
        except Exception:  # noqa: BLE001 - cascade failure ignored
            continue
        if faces is None:
            continue
        boxes: list[tuple[int, int, int, int]] = []
        for face in faces:
            try:
                x, y, w, h = (int(round(float(value))) for value in face[:4])
            except (TypeError, ValueError, IndexError):
                continue
            if w > 0 and h > 0:
                boxes.append((x, y, w, h))
        if boxes:
            return boxes
    return []


def _pick_frame_anchor(
    boxes: Sequence[tuple[int, int, int, int]],
    *,
    frame_width: int,
    frame_height: int,
    prior: FaceAnchor | None,
    max_drift_x: float,
    max_drift_y: float,
) -> FaceAnchor | None:
    candidates: list[FaceAnchor] = []
    for x, y, width, height in boxes:
        anchor = FaceAnchor(
            cx_norm=min(1.0, max(0.0, (x + width / 2.0) / frame_width)),
            cy_norm=min(1.0, max(0.0, (y + height / 2.0) / frame_height)),
            box_w_norm=min(1.0, max(0.0, width / float(frame_width))),
            box_h_norm=min(1.0, max(0.0, height / float(frame_height))),
            confidence=1.0,
            sample_count=1,
            used_fallback=False,
        )
        if is_plausible_face_anchor(anchor):
            candidates.append(anchor)
    if not candidates:
        return None

    def score(anchor: FaceAnchor) -> float:
        area = anchor.box_w_norm * anchor.box_h_norm
        if prior is None:
            return area
        distance = math.hypot(
            anchor.cx_norm - prior.cx_norm,
            anchor.cy_norm - prior.cy_norm,
        )
        drift_match = (
            abs(anchor.cx_norm - prior.cx_norm) <= max_drift_x
            and abs(anchor.cy_norm - prior.cy_norm) <= max_drift_y
        )
        proximity = 1.0 / (1.0 + 3.0 * distance)
        base = area * proximity
        return base * 2.0 if drift_match else base

    return max(candidates, key=score)


def detect_face_anchor(
    video_path: str | Path,
    *,
    start_sec: float = 0.0,
    end_sec: float | None = None,
    min_samples: int = 5,
    max_samples: int | None = None,
    global_prior: FaceAnchor | None = None,
) -> FaceAnchor:
    """Deterministically sample >=5 frames and return a stable anchor.

    Returns the safe fallback ``(cx=0.5, cy=0.40, used_fallback=True)``
    when OpenCV is unavailable, the video is unreadable/corrupt or no
    plausible face is found. ``VideoCapture.release()`` always runs in
    ``finally``.
    """
    sample_count = max(5, int(min_samples))
    if max_samples is not None:
        cap_samples = max(5, int(max_samples))
        sample_count = min(cap_samples, sample_count)
        sample_count = max(5, sample_count)
    if cv2 is None:
        return fallback_face_anchor()
    capture: Any = None
    frames_sampled = 0
    try:
        capture = cv2.VideoCapture(str(video_path))
        if capture is None:
            return fallback_face_anchor()
        is_opened = getattr(capture, "isOpened", None)
        if callable(is_opened) and not is_opened():
            return fallback_face_anchor()
        cascades = _load_cascades()
        if not cascades:
            return fallback_face_anchor()
        fps_value = 30.0
        get_fps = getattr(capture, "get", None)
        if callable(get_fps):
            try:
                raw_fps = float(get_fps(getattr(cv2, "CAP_PROP_FPS", 5)))
                if math.isfinite(raw_fps) and raw_fps > 0.0:
                    fps_value = raw_fps
            except Exception:  # noqa: BLE001 - default fps
                pass
        total_frames = 0
        if callable(get_fps):
            try:
                raw_total = int(
                    get_fps(getattr(cv2, "CAP_PROP_FRAME_COUNT", 7))
                )
                if raw_total > 0:
                    total_frames = raw_total
            except Exception:  # noqa: BLE001 - unknown frame count
                total_frames = 0
        start = max(0.0, float(start_sec))
        if end_sec is not None:
            end = float(end_sec)
        elif total_frames > 0:
            end = total_frames / fps_value
        else:
            end = start + 1.0
        if not math.isfinite(end) or end <= start:
            end = start + max(0.1, 1.0 / fps_value)
        span = end - start
        detections: list[FaceAnchor] = []
        set_position = getattr(capture, "set", None)
        for index in range(sample_count):
            moment = start + ((index + 0.5) / sample_count) * span
            if callable(set_position):
                try:
                    if total_frames > 0:
                        frame_index = min(
                            total_frames - 1,
                            max(0, int(round(moment * fps_value))),
                        )
                        set_position(
                            getattr(cv2, "CAP_PROP_POS_FRAMES", 1),
                            frame_index,
                        )
                    else:
                        set_position(
                            getattr(cv2, "CAP_PROP_POS_MSEC", 0),
                            moment * 1000.0,
                        )
                except Exception:  # noqa: BLE001 - sequential read fallback
                    pass
            try:
                ok, frame = capture.read()
            except Exception:  # noqa: BLE001 - corrupt frame ignored
                continue
            if not ok or frame is None:
                continue
            dimensions = _frame_dimensions(frame)
            if dimensions is None:
                continue
            frames_sampled += 1
            frame_width, frame_height = dimensions
            boxes = _detect_faces_in_gray(
                _frame_gray(frame),
                cascades,
                frame_width=frame_width,
                frame_height=frame_height,
            )
            anchor = _pick_frame_anchor(
                boxes,
                frame_width=frame_width,
                frame_height=frame_height,
                prior=global_prior,
                max_drift_x=0.14,
                max_drift_y=0.14,
            )
            if anchor is not None:
                detections.append(anchor)
        if not detections:
            return fallback_face_anchor(frames_sampled)
        stabilized = stabilize_face_anchors(detections, global_prior)
        cx = _median_value([item.cx_norm for item in stabilized], FALLBACK_CX_NORM)
        cy = _median_value([item.cy_norm for item in stabilized], FALLBACK_CY_NORM)
        box_w = _median_value(
            [item.box_w_norm for item in stabilized],
            FALLBACK_BOX_W_NORM,
        )
        box_h = _median_value(
            [item.box_h_norm for item in stabilized],
            FALLBACK_BOX_H_NORM,
        )
        confidence = min(1.0, float(len(detections)) / float(sample_count))
        return FaceAnchor(
            cx_norm=min(1.0, max(0.0, cx)),
            cy_norm=min(1.0, max(0.0, cy)),
            box_w_norm=min(1.0, max(0.0, box_w)),
            box_h_norm=min(1.0, max(0.0, box_h)),
            confidence=confidence,
            sample_count=max(frames_sampled, len(detections), sample_count),
            used_fallback=False,
        )
    except Exception:  # noqa: BLE001 - corrupt/invalid capture falls back
        return fallback_face_anchor(frames_sampled)
    finally:
        if capture is not None:
            release = getattr(capture, "release", None)
            if callable(release):
                try:
                    release()
                except Exception:  # noqa: BLE001 - release best effort
                    pass


__all__ = [
    "FALLBACK_BOX_H_NORM",
    "FALLBACK_BOX_W_NORM",
    "FALLBACK_CX_NORM",
    "FALLBACK_CY_NORM",
    "MAX_FACE_ASPECT",
    "MAX_FACE_CY_NORM",
    "MIN_FACE_AREA_NORM",
    "MIN_FACE_ASPECT",
    "FaceAnchor",
    "compute_cover_crop_box",
    "compute_qtblend_cover_rect",
    "detect_face_anchor",
    "face_anchor_from_box",
    "fallback_face_anchor",
    "is_plausible_face_anchor",
    "stabilize_face_anchors",
]
