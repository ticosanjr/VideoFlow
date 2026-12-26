"""Central face detection, stabilization and cover-framing geometry.

All narrator framing (9:16 full face, split-screen presenter crops,
face PiP and V4 PiP) derives anchors and crops from this module so
false positives and edge clamping are handled consistently.
"""

from __future__ import annotations

import math
import statistics
import warnings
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

OPENCV_CASCADE_UNAVAILABLE_FALLBACK = "opencv_cascade_unavailable_fallback"


def has_haar_cascade_support(cv2_module: Any) -> bool:
    """Return True when OpenCV exposes CascadeClassifier + cv2.data.haarcascades.

    OpenCV 5 builds can import ``cv2`` without the legacy Haar cascade
    API or the ``cv2.data`` helper module; callers must degrade cleanly
    instead of raising ``AttributeError``/``media_error``.
    """
    if cv2_module is None:
        return False
    try:
        classifier = getattr(cv2_module, "CascadeClassifier", None)
        if not callable(classifier):
            return False
        data = getattr(cv2_module, "data", None)
        haar_dir = (
            getattr(data, "haarcascades", "") if data is not None else ""
        )
        return bool(str(haar_dir or "").strip())
    except Exception:  # noqa: BLE001 - broken cv2 modules degrade safely
        return False


def warn_opencv_cascade_unavailable(context: str) -> None:
    """Emit the structured fallback warning used by all face consumers."""
    warnings.warn(
        f"{OPENCV_CASCADE_UNAVAILABLE_FALLBACK}:{context}",
        RuntimeWarning,
        stacklevel=2,
    )


_CASCADE_FILES = (
    "haarcascade_frontalface_alt2.xml",
    "haarcascade_frontalface_default.xml",
    "haarcascade_frontalface_alt.xml",
    "haarcascade_profileface.xml",
)
_EYE_CASCADE_FILES = (
    "haarcascade_eye_tree_eyeglasses.xml",
    "haarcascade_eye.xml",
)
_MIN_BOX_W_NORM = 0.04
_MAX_BOX_W_NORM = 0.65
_MIN_BOX_H_NORM = 0.06
_MAX_BOX_H_NORM = 0.75
_MIN_BOX_ASPECT = 0.65
_MAX_BOX_ASPECT = 1.45
_MIN_DETECT_CY_NORM = 0.06
_CONSENSUS_IOU = 0.40
_CONSENSUS_BONUS = 2.0
_EYE_ONE_BONUS = 2.5
_EYE_TWO_BONUS = 3.5
_MEDOID_OUTLIER_DISTANCE = 0.22
_MEDOID_PENALTY = 3.0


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


def _finite_box_geometry(
    x: float,
    y: float,
    w: float,
    h: float,
    frame_width: int,
    frame_height: int,
) -> tuple[float, float, float, float, float, float] | None:
    values = (x, y, w, h, float(frame_width), float(frame_height))
    if not all(math.isfinite(value) for value in values):
        return None
    if frame_width <= 0 or frame_height <= 0 or w <= 0.0 or h <= 0.0:
        return None
    bw = w / float(frame_width)
    bh = h / float(frame_height)
    cx = (x + w / 2.0) / float(frame_width)
    cy = (y + h / 2.0) / float(frame_height)
    if bw < _MIN_BOX_W_NORM or bw > _MAX_BOX_W_NORM:
        return None
    if bh < _MIN_BOX_H_NORM or bh > _MAX_BOX_H_NORM:
        return None
    aspect = w / float(h)
    if aspect < _MIN_BOX_ASPECT or aspect > _MAX_BOX_ASPECT:
        return None
    if cy < _MIN_DETECT_CY_NORM or cy > MAX_FACE_CY_NORM:
        return None
    return cx, cy, bw, bh, aspect, float(w * h)


def _box_iou(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
) -> float:
    lx, ly, lw, lh = left
    rx, ry, rw, rh = right
    x1 = max(lx, rx)
    y1 = max(ly, ry)
    x2 = min(lx + lw, rx + rw)
    y2 = min(ly + lh, ry + rh)
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    union = lw * lh + rw * rh - inter
    return inter / union if union > 0.0 else 0.0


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
    anchor_values = (
        float(anchor.cx_norm),
        float(anchor.cy_norm),
        float(anchor.box_w_norm),
        float(anchor.box_h_norm),
    )
    if not all(math.isfinite(value) for value in anchor_values):
        raise ValueError("invalid_face_anchor")
    zoom_value = float(zoom)
    if not math.isfinite(zoom_value) or zoom_value <= 0.0:
        raise ValueError("invalid_zoom")
    zoom_value = max(1.0, zoom_value)
    eye_ratio = float(target_eye_y_ratio)
    if not math.isfinite(eye_ratio):
        raise ValueError("invalid_eye_y_ratio")
    eye_ratio = min(1.0, max(0.0, eye_ratio))
    aspect = float(target_width) / float(target_height)
    max_w = src_width - (src_width % 2)
    max_h = src_height - (src_height % 2)

    def _crop_dimensions(current_zoom: float) -> tuple[int, int]:
        limit_w = float(src_width) / current_zoom
        limit_h = float(src_height) / current_zoom
        if limit_w / limit_h > aspect:
            height_float = limit_h
            width_float = height_float * aspect
        else:
            width_float = limit_w
            height_float = width_float / aspect
        return _choose_even_crop_dimensions(
            width_float,
            height_float,
            aspect,
            max_w,
            max_h,
        )

    anchor_cx = anchor_values[0]
    anchor_cy = anchor_values[1]
    anchor_bw = anchor_values[2]
    anchor_bh = anchor_values[3]
    if anchor_bh >= 0.60:
        zoom_value = 1.0
    crop_w, crop_h = _crop_dimensions(zoom_value)
    face_w_px = max(1.0, anchor_bw * float(src_width))
    face_h_px = max(1.0, anchor_bh * float(src_height))
    required_w = face_w_px
    required_h = max(face_h_px * 1.35, face_h_px)
    if crop_w < required_w or crop_h < required_h:
        base_w, base_h = _crop_dimensions(1.0)
        if required_w > float(base_w) or required_h > float(base_h):
            crop_w, crop_h = base_w, base_h
        else:
            reduced_zoom = zoom_value
            for _ in range(12):
                if reduced_zoom <= 1.0:
                    crop_w, crop_h = base_w, base_h
                    break
                reduced_zoom = max(
                    1.0,
                    reduced_zoom
                    * min(
                        0.98,
                        min(
                            required_w / max(1.0, float(crop_w)),
                            required_h / max(1.0, float(crop_h)),
                        )
                        * 0.98,
                    ),
                )
                crop_w, crop_h = _crop_dimensions(reduced_zoom)
                if crop_w >= required_w and crop_h >= required_h:
                    break

    face_left = (anchor_cx - anchor_bw / 2.0) * float(src_width)
    face_right = (anchor_cx + anchor_bw / 2.0) * float(src_width)
    ideal_x = anchor_cx * float(src_width) - crop_w / 2.0
    x_min = max(0.0, face_right - float(crop_w))
    x_max = min(float(src_width - crop_w), face_left)
    if x_min <= x_max:
        ideal_x = min(max(ideal_x, x_min), x_max)
    else:
        ideal_x = min(max(ideal_x, 0.0), float(src_width - crop_w))
    x = int(round(ideal_x))
    x = max(0, min(src_width - crop_w, x))
    if x > face_left and x > 0:
        x = max(0, int(math.floor(face_left)))
    if x + crop_w < face_right and x + crop_w < src_width:
        x = min(src_width - crop_w, int(math.ceil(face_right - crop_w)))

    head_top = (anchor_cy - 0.70 * anchor_bh) * float(src_height)
    chin = (anchor_cy + 0.65 * anchor_bh) * float(src_height)
    ideal_y = anchor_cy * float(src_height) - crop_h * eye_ratio
    y_min = max(0.0, chin - float(crop_h))
    y_max = min(float(src_height - crop_h), head_top)
    if y_min <= y_max:
        ideal_y = min(max(ideal_y, y_min), y_max)
    else:
        ideal_y = min(max(ideal_y, 0.0), float(src_height - crop_h))
    y = int(round(ideal_y))
    y = max(0, min(src_height - crop_h, y))
    if y > head_top and y > 0:
        y = max(0, int(math.floor(head_top)))
    if y + crop_h < chin and y + crop_h < src_height:
        y = min(src_height - crop_h, int(math.ceil(chin - crop_h)))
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
    slot_x: int = 0,
    slot_y: int = 0,
) -> tuple[int, int, int, int]:
    """Return a covering ``(x, y, w, h)`` rect for ``qtblend`` (distort=0).

    The output always covers 100% of the target slot and centers the
    face horizontally at ``canvas_w / 2`` (eye line at
    ``target_eye_y_ratio``) unless clamped at the edges.
    """
    src_width = int(src_w)
    src_height = int(src_h)
    canvas_width = int(canvas_w)
    canvas_height = int(canvas_h)
    if src_width <= 0 or src_height <= 0:
        raise ValueError("invalid_source_size")
    if canvas_width <= 0 or canvas_height <= 0:
        raise ValueError("invalid_canvas_size")
    anchor_values = (
        float(anchor.cx_norm),
        float(anchor.cy_norm),
        float(anchor.box_w_norm),
        float(anchor.box_h_norm),
    )
    if not all(math.isfinite(value) for value in anchor_values):
        raise ValueError("invalid_face_anchor")
    mult = float(scale_mult)
    if not math.isfinite(mult) or mult < 1.0:
        raise ValueError("invalid_scale_mult")
    eye_ratio = float(target_eye_y_ratio)
    if not math.isfinite(eye_ratio):
        raise ValueError("invalid_eye_y_ratio")
    eye_ratio = min(1.0, max(0.0, eye_ratio))
    offset_x = int(slot_x)
    offset_y = int(slot_y)
    cover_scale = max(
        float(canvas_width) / float(src_width),
        float(canvas_height) / float(src_height),
    )
    scale = cover_scale * mult
    width = max(canvas_width, int(round(float(src_width) * scale)))
    height = max(canvas_height, int(round(float(src_height) * scale)))
    desired_x = int(
        round(canvas_width / 2.0 - anchor_values[0] * width)
    )
    x = offset_x + max(canvas_width - width, min(0, desired_x))
    desired_y = int(
        round(float(canvas_height) * eye_ratio - anchor_values[1] * height)
    )
    y = offset_y + max(canvas_height - height, min(0, desired_y))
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


@lru_cache(maxsize=16)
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


def _haar_context() -> tuple[Any, str] | None:
    if cv2 is None or not has_haar_cascade_support(cv2):
        return None
    classifier = cv2.CascadeClassifier
    data = getattr(cv2, "data", None)
    haar_dir = getattr(data, "haarcascades", None)
    if not callable(classifier) or not haar_dir:
        return None
    return classifier, str(haar_dir)


def _load_cascade_specs() -> list[tuple[str, Any]]:
    context = _haar_context()
    if context is None:
        return []
    classifier, haar_dir = context
    specs: list[tuple[str, Any]] = []
    for filename in _CASCADE_FILES:
        cascade = _load_cascade_cached(filename, classifier, haar_dir)
        if cascade is not None:
            specs.append((filename, cascade))
    return specs


def _load_cascades() -> list[Any]:
    return [cascade for _name, cascade in _load_cascade_specs()]


def _load_eye_cascades() -> list[Any]:
    context = _haar_context()
    if context is None:
        return []
    classifier, haar_dir = context
    cascades: list[Any] = []
    for filename in _EYE_CASCADE_FILES:
        cascade = _load_cascade_cached(filename, classifier, haar_dir)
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


def _enhance_gray(gray: Any) -> Any:
    if cv2 is None:
        return gray
    factory = getattr(cv2, "createCLAHE", None)
    if not callable(factory):
        return gray
    try:
        clahe = factory(clipLimit=2.0, tileGridSize=(8, 8))
        return clahe.apply(gray)
    except Exception:  # noqa: BLE001 - fake/grayscale fallback
        return gray


def _eye_count_in_box(
    gray: Any,
    box: tuple[float, float, float, float],
    eye_cascades: Sequence[Any],
) -> int:
    if not eye_cascades:
        return 0
    x, y, width, height = box
    try:
        x_i = max(0, int(round(x)))
        y_i = max(0, int(round(y)))
        w_i = max(1, int(round(width)))
        h_i = max(1, int(round(height)))
        eye_height = max(1, int(round(h_i * 0.60)))
        roi = gray[y_i : y_i + eye_height, x_i : x_i + w_i]
        if roi is None or int(getattr(roi, "size", 0)) <= 0:
            return 0
    except Exception:  # noqa: BLE001 - non-array fake gray
        return 0
    min_eye = max(6, int(round(min(w_i, h_i * 0.60) * 0.12)))
    detected_boxes: list[tuple[float, float, float, float]] = []
    for cascade in eye_cascades:
        try:
            faces = cascade.detectMultiScale(
                roi,
                scaleFactor=1.1,
                minNeighbors=3,
                minSize=(min_eye, min_eye),
            )
        except TypeError:
            try:
                faces = cascade.detectMultiScale(roi)
            except Exception:  # noqa: BLE001 - eye cascade failure ignored
                continue
        except Exception:  # noqa: BLE001 - eye cascade failure ignored
            continue
        if faces is None:
            continue
        for face in faces:
            try:
                ex, ey, ew, eh = (float(value) for value in face[:4])
            except (TypeError, ValueError, IndexError):
                continue
            if ew <= 0.0 or eh <= 0.0:
                continue
            candidate = (ex, ey, ew, eh)
            if not any(
                _box_iou(candidate, existing) >= 0.40
                for existing in detected_boxes
            ):
                detected_boxes.append(candidate)
    return len(detected_boxes)


def _detect_scored_candidates(
    gray: Any,
    *,
    cascades: Sequence[tuple[str, Any]] | Sequence[Any],
    eye_cascades: Sequence[Any],
    frame_width: int,
    frame_height: int,
) -> list[tuple[FaceAnchor, float, tuple[int, int, int, int]]]:
    specs: list[tuple[str, Any]] = []
    for index, entry in enumerate(cascades):
        if isinstance(entry, tuple) and len(entry) == 2:
            specs.append((str(entry[0]), entry[1]))
        else:
            specs.append((f"cascade_{index}", entry))
    min_side = max(16, int(round(min(frame_width, frame_height) * 0.04)))
    detections: list[tuple[int, tuple[int, int, int, int]]] = []
    mirrored_gray: Any = None
    for cascade_index, (filename, cascade) in enumerate(specs):
        if cascade is None:
            continue
        scale_clauses: list[tuple[Any, bool]] = [(gray, False)]
        if "profileface" in filename.casefold():
            if mirrored_gray is None and cv2 is not None:
                flip = getattr(cv2, "flip", None)
                if callable(flip):
                    try:
                        mirrored_gray = flip(gray, 1)
                    except Exception:  # noqa: BLE001 - no mirrored profile
                        mirrored_gray = gray
                else:
                    mirrored_gray = gray
            if mirrored_gray is not None:
                scale_clauses.append((mirrored_gray, True))
        for source_gray, mirrored in scale_clauses:
            try:
                faces = cascade.detectMultiScale(
                    source_gray,
                    scaleFactor=1.1,
                    minNeighbors=4,
                    minSize=(min_side, min_side),
                )
            except TypeError:
                try:
                    faces = cascade.detectMultiScale(source_gray)
                except Exception:  # noqa: BLE001 - cascade failure ignored
                    continue
            except Exception:  # noqa: BLE001 - cascade failure ignored
                continue
            if faces is None:
                continue
            for face in faces:
                try:
                    x, y, w, h = (
                        int(round(float(value))) for value in face[:4]
                    )
                except (TypeError, ValueError, IndexError):
                    continue
                if w <= 0 or h <= 0:
                    continue
                if mirrored:
                    x = frame_width - x - w
                if _finite_box_geometry(
                    float(x),
                    float(y),
                    float(w),
                    float(h),
                    frame_width,
                    frame_height,
                ) is None:
                    continue
                detections.append((cascade_index, (x, y, w, h)))
    if not detections:
        return []
    scored: list[tuple[FaceAnchor, float, tuple[int, int, int, int]]] = []
    seen_boxes: list[tuple[int, int, int, int]] = []
    for _cascade_index, box in detections:
        x, y, w, h = box
        if any(
            _box_iou(
                (
                    float(x),
                    float(y),
                    float(w),
                    float(h),
                ),
                (
                    float(sx),
                    float(sy),
                    float(sw),
                    float(sh),
                ),
            )
            >= 0.70
            for sx, sy, sw, sh in seen_boxes
        ):
            continue
        seen_boxes.append(box)
        geometry = _finite_box_geometry(
            float(x),
            float(y),
            float(w),
            float(h),
            frame_width,
            frame_height,
        )
        if geometry is None:
            continue
        cx, cy, bw, bh, _aspect, _area_px = geometry
        anchor = FaceAnchor(
            cx_norm=min(1.0, max(0.0, cx)),
            cy_norm=min(1.0, max(0.0, cy)),
            box_w_norm=min(1.0, max(0.0, bw)),
            box_h_norm=min(1.0, max(0.0, bh)),
            confidence=1.0,
            sample_count=1,
            used_fallback=False,
        )
        support_cascades = {
            other_index
            for other_index, other_box in detections
            if _box_iou(
                (
                    float(x),
                    float(y),
                    float(w),
                    float(h),
                ),
                (
                    float(other_box[0]),
                    float(other_box[1]),
                    float(other_box[2]),
                    float(other_box[3]),
                ),
            )
            >= _CONSENSUS_IOU
        }
        consensus_bonus = max(0, len(support_cascades) - 1) * _CONSENSUS_BONUS
        eye_count = _eye_count_in_box(gray, (x, y, w, h), eye_cascades)
        if eye_count >= 2:
            eye_bonus = _EYE_TWO_BONUS
        elif eye_count >= 1:
            eye_bonus = _EYE_ONE_BONUS
        else:
            eye_bonus = 0.0
        area_bonus = min(2.0, float(bw * bh) * 8.0)
        score = area_bonus + consensus_bonus + eye_bonus
        scored.append((anchor, float(score), box))
    scored.sort(key=lambda item: (-item[1], -item[0].box_w_norm * item[0].box_h_norm))
    return scored


def _detect_faces_in_gray(
    gray: Any,
    cascades: Sequence[Any],
    *,
    frame_width: int,
    frame_height: int,
) -> list[tuple[int, int, int, int]]:
    scored = _detect_scored_candidates(
        gray,
        cascades=cascades,
        eye_cascades=_load_eye_cascades(),
        frame_width=frame_width,
        frame_height=frame_height,
    )
    return [box for _anchor, _score, box in scored]


def _pick_frame_anchor(
    boxes: Sequence[tuple[int, int, int, int]],
    *,
    frame_width: int,
    frame_height: int,
    prior: FaceAnchor | None,
    max_drift_x: float,
    max_drift_y: float,
    medoid_cx: float | None = None,
) -> FaceAnchor | None:
    candidates: list[tuple[FaceAnchor, float]] = []
    for x, y, width, height in boxes:
        geometry = _finite_box_geometry(
            float(x),
            float(y),
            float(width),
            float(height),
            frame_width,
            frame_height,
        )
        if geometry is None:
            continue
        cx, cy, bw, bh, _aspect, _area_px = geometry
        anchor = FaceAnchor(
            cx_norm=min(1.0, max(0.0, cx)),
            cy_norm=min(1.0, max(0.0, cy)),
            box_w_norm=min(1.0, max(0.0, bw)),
            box_h_norm=min(1.0, max(0.0, bh)),
            confidence=1.0,
            sample_count=1,
            used_fallback=False,
        )
        if not is_plausible_face_anchor(anchor):
            continue
        score = anchor.box_w_norm * anchor.box_h_norm
        if prior is not None:
            distance = math.hypot(
                anchor.cx_norm - prior.cx_norm,
                anchor.cy_norm - prior.cy_norm,
            )
            drift_match = (
                abs(anchor.cx_norm - prior.cx_norm) <= max_drift_x
                and abs(anchor.cy_norm - prior.cy_norm) <= max_drift_y
            )
            score = score / (1.0 + 3.0 * distance)
            if drift_match:
                score *= 2.0
        if (
            medoid_cx is not None
            and abs(anchor.cx_norm - medoid_cx) > _MEDOID_OUTLIER_DISTANCE
        ):
            score -= _MEDOID_PENALTY
        candidates.append((anchor, score))
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[1])[0]


def _stabilize_detected_anchors(
    detections: Sequence[FaceAnchor],
    global_prior: FaceAnchor | None,
) -> list[FaceAnchor]:
    """Outlier-stabilize already geometry-validated detection anchors."""
    if not detections:
        return []
    median_cx = _median_value(
        [item.cx_norm for item in detections],
        FALLBACK_CX_NORM,
    )
    median_cy = _median_value(
        [item.cy_norm for item in detections],
        FALLBACK_CY_NORM,
    )
    has_prior = is_plausible_face_anchor(global_prior)
    prior = (
        global_prior.model_copy(deep=True)
        if has_prior and global_prior is not None
        else FaceAnchor(
            cx_norm=median_cx,
            cy_norm=median_cy,
            box_w_norm=_median_value(
                [item.box_w_norm for item in detections],
                FALLBACK_BOX_W_NORM,
            ),
            box_h_norm=_median_value(
                [item.box_h_norm for item in detections],
                FALLBACK_BOX_H_NORM,
            ),
            confidence=_median_value(
                [item.confidence for item in detections],
                1.0,
            ),
            sample_count=sum(
                max(1, int(item.sample_count)) for item in detections
            ),
            used_fallback=False,
        )
    )
    can_reject = has_prior or len(detections) >= 3
    stabilized: list[FaceAnchor] = []
    for sample in detections:
        if (
            can_reject
            and (
                abs(sample.cx_norm - median_cx) > 0.14
                or abs(sample.cy_norm - median_cy) > 0.14
            )
        ):
            stabilized.append(prior.model_copy(deep=True))
        else:
            stabilized.append(sample.model_copy(deep=True))
    return stabilized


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
    if not has_haar_cascade_support(cv2):
        warn_opencv_cascade_unavailable("face_framing")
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
        cascade_specs = _load_cascade_specs()
        if not cascade_specs:
            return fallback_face_anchor()
        eye_cascades = _load_eye_cascades()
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
        frame_candidates: list[
            list[tuple[FaceAnchor, float, tuple[int, int, int, int]]]
        ] = []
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
            gray = _enhance_gray(_frame_gray(frame))
            scored = _detect_scored_candidates(
                gray,
                cascades=cascade_specs,
                eye_cascades=eye_cascades,
                frame_width=frame_width,
                frame_height=frame_height,
            )
            if scored:
                frame_candidates.append(scored)
        if not frame_candidates:
            return fallback_face_anchor(frames_sampled)
        preliminary = [max(items, key=lambda item: item[1])[0] for items in frame_candidates]
        medoid_cx = _median_value(
            [item.cx_norm for item in preliminary],
            FALLBACK_CX_NORM,
        )
        detections = []
        for items in frame_candidates:
            def _rescore(
                item: tuple[FaceAnchor, float, tuple[int, int, int, int]],
            ) -> float:
                anchor, score, _box = item
                adjusted = float(score)
                if (
                    abs(anchor.cx_norm - medoid_cx)
                    > _MEDOID_OUTLIER_DISTANCE
                ):
                    adjusted -= _MEDOID_PENALTY
                if global_prior is not None:
                    distance = math.hypot(
                        anchor.cx_norm - global_prior.cx_norm,
                        anchor.cy_norm - global_prior.cy_norm,
                    )
                    adjusted -= distance * 0.5
                    if (
                        abs(anchor.cx_norm - global_prior.cx_norm) <= 0.14
                        and abs(anchor.cy_norm - global_prior.cy_norm) <= 0.14
                    ):
                        adjusted += 1.0
                return adjusted

            best_anchor, _best_score, _best_box = max(items, key=_rescore)
            detections.append(best_anchor)
        stabilized = _stabilize_detected_anchors(
            detections,
            global_prior,
        )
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
    "OPENCV_CASCADE_UNAVAILABLE_FALLBACK",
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
    "has_haar_cascade_support",
    "fallback_face_anchor",
    "is_plausible_face_anchor",
    "stabilize_face_anchors",
    "warn_opencv_cascade_unavailable",
]
