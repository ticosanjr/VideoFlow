"""OpenCV multi-stage speaker tracking and smoothed cover-crop keyframes."""

from __future__ import annotations

import os
import statistics
import tempfile
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

try:
    import cv2
except ImportError:  # pragma: no cover - optional OpenCV runtime
    cv2 = None  # type: ignore[assignment]
import numpy as np
from PIL import Image
from vf_core.face_framing import (
    FaceAnchor,
    compute_cover_crop_box,
    compute_qtblend_cover_rect,
    face_anchor_from_box,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    MediaProbe,
    decode_video_frame_rgb,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.progress import TaskProgress, compute_task_timeout

from .models import FaceTrackPoint

DEADZONE_FRAC = 0.09
EMA_ALPHA = 0.25
MAX_KEYFRAMES = 25
SALIENCY_VARIANCE_THRESHOLD = 30.0
TRACKING_FACE = "haar_face"
TRACKING_CORNER = "corner_facecam"
TRACKING_UPPERBODY = "haar_upperbody"
TRACKING_MOTION = "motion_centroid"
TRACKING_MANUAL = "manual_hint"
TRACKING_SKIN = "skin_region"
TRACKING_SCENE_MAP_HINT = "scene_map_hint"
TRACKING_CENTERED = "centered_fallback"
TRACKING_SALIENCY = "saliency"
TRACKING_NATIVE_PORTRAIT = "native_portrait"
TRACKING_MODE_FACE = "face"
TRACKING_MODE_FACE_DETECTED = "face"
TRACKING_MODE_NATIVE_PORTRAIT = "native_portrait"
TRACKING_MODE_SALIENCY = "saliency"
TRACKING_MODE_SCENE_MAP = "scene_map_hint"
TRACKING_MODE_PROFILE_HINT = "profile_hint"
TRACKING_MODE_CENTER = "center"
SCENE_MAP_HINT_REASON = "inherited_scene_map_dominant_speaker_x"
FALLBACK_FRAME_WIDTH = 320
FALLBACK_FRAME_HEIGHT = 180
FALLBACK_MIN_FRAMES = 3
FALLBACK_MAX_FRAMES = 6

_TRACKING_MODE_BY_METHOD = {
    TRACKING_NATIVE_PORTRAIT: TRACKING_MODE_NATIVE_PORTRAIT,
    TRACKING_FACE: TRACKING_MODE_FACE,
    TRACKING_CORNER: TRACKING_MODE_FACE,
    TRACKING_UPPERBODY: TRACKING_MODE_FACE,
    TRACKING_MOTION: TRACKING_MODE_SALIENCY,
    TRACKING_SKIN: TRACKING_MODE_SALIENCY,
    TRACKING_SCENE_MAP_HINT: TRACKING_MODE_SCENE_MAP,
    TRACKING_CENTERED: TRACKING_MODE_CENTER,
    TRACKING_MANUAL: TRACKING_MODE_PROFILE_HINT,
    "scene_map": TRACKING_MODE_FACE,
    "face_detected": TRACKING_MODE_FACE,
}


def tracking_mode_for_method(method: str) -> str:
    """Map legacy ``tracking_method`` names to canonical framing modes."""
    return _TRACKING_MODE_BY_METHOD.get(str(method or ""), TRACKING_MODE_CENTER)

_CASCADE_FILES = {
    "alt2": "haarcascade_frontalface_alt2.xml",
    "default": "haarcascade_frontalface_default.xml",
    "profile": "haarcascade_profileface.xml",
    "upperbody": "haarcascade_upperbody.xml",
}


@lru_cache(maxsize=8)
def _load_cascade_cached(filename: str, classifier: Any) -> Any:
    try:
        cascade = classifier(os.path.join(cv2.data.haarcascades, filename))
    except Exception:  # noqa: BLE001 - missing XML caches as None
        return None
    try:
        if cascade.empty():
            return None
    except Exception:  # noqa: BLE001 - fakes without empty()
        return None
    return cascade


def _load_cascade(filename: str) -> Any | None:
    """Cached Haar cascade (one instance per file/classifier)."""
    if cv2 is None:
        return None
    return _load_cascade_cached(filename, cv2.CascadeClassifier)


_load_cascade.cache_clear = _load_cascade_cached.cache_clear  # type: ignore[attr-defined]


def _load_detector() -> tuple[Any, str] | None:
    cascade = _load_cascade("haarcascade_frontalface_default.xml")
    if cascade is None:
        return None
    try:
        ffmpeg = find_ffmpeg()
    except CoreMediaError:
        return None
    return cascade, ffmpeg


def _load_detectors() -> tuple[dict[str, Any], str] | None:
    try:
        ffmpeg = find_ffmpeg()
    except CoreMediaError:
        return None
    detectors = {stage: _load_cascade(filename) for stage, filename in _CASCADE_FILES.items()}
    return detectors, ffmpeg


def _validate_hint(speaker_x_hint: float | None) -> float | None:
    if speaker_x_hint is None:
        return None
    hint = float(speaker_x_hint)
    if not 0.0 <= hint <= 1.0:
        raise ValueError("invalid_speaker_x_hint")
    return hint


def _validate_scene_hint(scene_map_speaker_x: float | None) -> float | None:
    hint = _validate_hint(scene_map_speaker_x)
    if hint is None or not 0.05 <= hint <= 0.95:
        return None
    return hint


def _hint_points(
    *,
    source_start_sec: float,
    source_end_sec: float,
    edited_start_sec: float,
    sample_fps: float,
    hint: float,
) -> list[FaceTrackPoint]:
    duration = max(0.0, source_end_sec - source_start_sec)
    count = max(1, int(round(duration * sample_fps)))
    return [
        FaceTrackPoint(
            time_sec=edited_start_sec + index / sample_fps,
            cx=hint,
            cy=0.5,
            detected=True,
        )
        for index in range(count)
    ]


def _largest_rect(faces: Any) -> tuple[int, int, int, int] | None:
    if faces is None or len(faces) == 0:
        return None
    x, y, rect_w, rect_h = max(
        faces,
        key=lambda rect: int(rect[2]) * int(rect[3]),
    )
    return int(x), int(y), int(rect_w), int(rect_h)


def _detect_largest(cascade: Any, gray: Any) -> tuple[int, int, int, int] | None:
    if cascade is None:
        return None
    try:
        faces = cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=4,
            minSize=(40, 40),
        )
    except Exception:  # noqa: BLE001 - OpenCV/cascade errors fall back
        return None
    return _largest_rect(faces)


def _detect_largest_two_scales(
    cascade: Any,
    gray: Any,
) -> tuple[int, int, int, int] | None:
    """Run a cascade on the original frame and one upscaled scale.

    Upscaling recovers smaller/partial faces (profile or shadowed
    lighting) that disappear at the native sampled resolution.
    """
    if cv2 is None or cascade is None:
        return None
    direct = _detect_largest(cascade, gray)
    if direct is not None:
        return direct
    height, width = gray.shape[:2]
    if width <= 0 or height <= 0:
        return None
    scale = 1.5
    try:
        upscaled = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_CUBIC,
        )
    except Exception:  # noqa: BLE001 - resize failure falls back
        return None
    rect = _detect_largest(cascade, upscaled)
    if rect is None:
        return None
    rect_x, rect_y, rect_w, rect_h = rect
    return (
        int(round(rect_x / scale)),
        int(round(rect_y / scale)),
        max(1, int(round(rect_w / scale))),
        max(1, int(round(rect_h / scale))),
    )


def _numpy_saliency_detection(
    image: Any,
) -> tuple[float, float, float, float, str] | None:
    """Pure-NumPy skin/edge saliency for one BGR frame.

    Returns ``(cx, cy, bw, bh, kind)`` where ``kind`` is ``"skin"`` when
    the YCbCr skin map dominates or ``"gradient"`` for edge saliency.
    """
    try:
        array = np.asarray(image, dtype=np.float32)
    except (TypeError, ValueError):
        return None
    if array.ndim != 3 or array.shape[2] < 3:
        return None
    height, width = array.shape[:2]
    if width <= 0 or height <= 0:
        return None
    blue = array[:, :, 0]
    green = array[:, :, 1]
    red = array[:, :, 2]
    cb = 128.0 - 0.168736 * red - 0.331264 * green + 0.5 * blue
    cr = 128.0 + 0.5 * red - 0.418688 * green - 0.081312 * blue
    skin = (
        (cb >= 77.0)
        & (cb <= 127.0)
        & (cr >= 133.0)
        & (cr <= 173.0)
        & (red > 60.0)
        & (green > 30.0)
        & (blue > 15.0)
    )
    skin_fraction = float(skin.mean()) if skin.size else 0.0
    gray = 0.299 * red + 0.587 * green + 0.114 * blue
    grad_x = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    grad_y = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    gradient = grad_x + grad_y
    grad_peak = float(gradient.max())
    if not np.isfinite(grad_peak):
        grad_peak = 0.0
    if grad_peak < 6.0 and skin_fraction < 0.004:
        return None
    row_start = max(0, min(height - 1, int(round(height * 0.10))))
    row_end = max(row_start + 1, min(height, int(round(height * 0.65)) + 1))
    band = np.zeros((height, width), dtype=np.float32)
    band[row_start:row_end, :] = 1.0
    edge_weight = (
        np.clip(gradient / max(grad_peak, 1.0), 0.0, 1.0)
        if grad_peak > 0.0
        else gradient
    )
    skin_weights = band * skin.astype(np.float32)
    weights = band * (
        skin_weights * 3.0 + edge_weight
    )
    total = float(weights.sum())
    if not np.isfinite(total) or total <= 0.0:
        return None
    skin_total = float(skin_weights.sum())
    kind = "skin" if skin_total > 0.0 and skin_total >= total * 0.25 else "gradient"
    if kind == "skin":
        weights = skin_weights
        total = skin_total
    col_weights = weights.sum(axis=0)
    row_weights = weights.sum(axis=1)
    cx_px = float(
        (col_weights * np.arange(width, dtype=np.float64)).sum() / total
    )
    cy_px = float(
        (row_weights * np.arange(height, dtype=np.float64)).sum() / total
    )
    active_cols = np.nonzero(
        col_weights > max(float(col_weights.max()) * 0.12, 1e-6)
    )[0]
    active_rows = np.nonzero(
        row_weights > max(float(row_weights.max()) * 0.12, 1e-6)
    )[0]
    bw = (
        float(active_cols[-1] - active_cols[0] + 1) / float(width)
        if active_cols.size
        else 0.25
    )
    bh = (
        float(active_rows[-1] - active_rows[0] + 1) / float(height)
        if active_rows.size
        else 0.30
    )
    cx = min(0.90, max(0.10, cx_px / float(width)))
    cy = min(1.0, max(0.0, cy_px / float(height)))
    return (
        round(cx, 6),
        round(cy, 6),
        round(min(0.8, max(0.08, bw)), 6),
        round(min(0.8, max(0.08, bh)), 6),
        kind,
    )


def _frame_to_gray(image: Any) -> Any:
    if cv2 is not None:
        try:
            return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        except Exception:  # noqa: BLE001 - fallback to numpy luminance
            pass
    array = np.asarray(image)
    if array.ndim == 2:
        return array.astype(np.uint8)
    if array.ndim == 3 and array.shape[2] >= 3:
        return np.mean(array[:, :, :3], axis=2).astype(np.uint8)
    height = max(1, array.shape[0] if array.ndim >= 1 else 1)
    width = max(1, array.shape[1] if array.ndim >= 2 else 1)
    return np.zeros((height, width), dtype=np.uint8)


def _frame_saliency_variance(gray: Any) -> float:
    lap_var = 0.0
    if cv2 is not None:
        try:
            laplacian = cv2.Laplacian(gray, cv2.CV_64F)
            lap_var = float(laplacian.var())
        except Exception:  # noqa: BLE001 - synthetic test frames may be odd
            lap_var = 0.0
    try:
        gray_var = float(np.var(np.asarray(gray, dtype=np.float32)))
    except Exception:  # noqa: BLE001
        gray_var = 0.0
    return max(lap_var, gray_var)


def _static_saliency_centroid(gray: Any) -> tuple[float, float] | None:
    """Centroid of local contrast/brightness for a static salient frame."""
    if gray is None:
        return None
    try:
        array = np.asarray(gray, dtype=np.float32)
    except (TypeError, ValueError):
        return None
    if array.ndim == 3 and array.shape[2] >= 1:
        array = array[:, :, :3].mean(axis=2)
    if array.ndim != 2:
        return None
    height, width = array.shape[:2]
    if width <= 0 or height <= 0:
        return None
    weights: Any = None
    if cv2 is not None:
        try:
            grad_x = np.abs(
                cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
            )
            grad_y = np.abs(
                cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
            )
            weights = (grad_x + grad_y).astype(np.float32)
        except Exception:  # noqa: BLE001 - numpy gradient fallback below
            weights = None
    if weights is None or weights.shape[:2] != (height, width):
        grad_x = np.abs(
            np.diff(array, axis=1, prepend=array[:, :1])
        )
        grad_y = np.abs(
            np.diff(array, axis=0, prepend=array[:1, :])
        )
        weights = (grad_x + grad_y).astype(np.float32)
    total = float(weights.sum())
    if not np.isfinite(total) or total <= 0.0:
        return None
    col_weights = weights.sum(axis=0)
    row_weights = weights.sum(axis=1)
    cx_px = float(
        (col_weights * np.arange(width, dtype=np.float64)).sum() / total
    )
    cy_px = float(
        (row_weights * np.arange(height, dtype=np.float64)).sum() / total
    )
    cx = min(0.80, max(0.20, cx_px / float(width)))
    cy = min(1.0, max(0.0, cy_px / float(height)))
    return cx, cy


def _is_corner_position(
    cx: float,
    cy: float,
    bw: float,
) -> bool:
    """True when a small face (bw < 0.22) sits in a frame corner."""
    if bw <= 0 or bw >= 0.22:
        return False
    horizontal = cx < 0.36 or cx > 0.64
    vertical = cy < 0.42 or cy > 0.58
    return horizontal and vertical


def _detect_corner_facecam(
    gray: Any,
    detectors: dict[str, Any],
) -> tuple[float, float, float, float] | None:
    """Detect a small facecam in a frame corner (PIP overlay).

    Inspects 36% x 42% corner quadrants (upscaled 1.5x) in the order
    top_right, bottom_right, top_left, bottom_left and returns the
    face center plus normalized ``(bw, bh)``, or ``None``.
    """
    if cv2 is None:
        return None
    height, width = gray.shape[:2]
    if width <= 0 or height <= 0:
        return None
    quad_w = max(1, int(round(width * 0.36)))
    quad_h = max(1, int(round(height * 0.42)))
    corners = [
        (width - quad_w, 0),
        (width - quad_w, height - quad_h),
        (0, 0),
        (0, height - quad_h),
    ]
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    for origin_x, origin_y in corners:
        crop = gray[
            origin_y : origin_y + quad_h,
            origin_x : origin_x + quad_w,
        ]
        if crop.size == 0:
            continue
        enhanced = clahe.apply(crop)
        upscaled = cv2.resize(
            enhanced,
            None,
            fx=1.5,
            fy=1.5,
            interpolation=cv2.INTER_CUBIC,
        )
        for stage_name in ("alt2", "default"):
            rect = _detect_largest(detectors.get(stage_name), upscaled)
            if rect is None:
                continue
            rect_x, rect_y, rect_w, rect_h = rect
            center_x = origin_x + (rect_x + rect_w / 2.0) / 1.5
            center_y = origin_y + (rect_y + rect_h / 2.0) / 1.5
            return (
                min(1.0, max(0.0, center_x / width)),
                min(1.0, max(0.0, center_y / height)),
                min(1.0, (rect_w / 1.5) / width),
                min(1.0, (rect_h / 1.5) / height),
            )
    return None


def _saliency_centroid(
    previous_gray: Any,
    gray: Any,
) -> tuple[float, float] | None:
    """Weighted centroid of inter-frame motion energy + edges."""
    if gray is None or previous_gray is None:
        return None
    try:
        previous_arr = np.asarray(previous_gray)
        current_arr = np.asarray(gray)
    except (TypeError, ValueError):
        return None
    if previous_arr.shape != current_arr.shape or previous_arr.size == 0:
        return None
    if current_arr.dtype != np.uint8 and cv2 is not None:
        try:
            current_u8 = cv2.convertScaleAbs(current_arr)
        except Exception:  # noqa: BLE001
            current_u8 = np.clip(current_arr, 0, 255).astype(np.uint8)
    elif current_arr.dtype != np.uint8:
        current_u8 = np.clip(current_arr, 0, 255).astype(np.uint8)
    else:
        current_u8 = current_arr
    if previous_arr.dtype != np.uint8 and cv2 is not None:
        try:
            previous_u8 = cv2.convertScaleAbs(previous_arr)
        except Exception:  # noqa: BLE001
            previous_u8 = np.clip(previous_arr, 0, 255).astype(np.uint8)
    elif previous_arr.dtype != np.uint8:
        previous_u8 = np.clip(previous_arr, 0, 255).astype(np.uint8)
    else:
        previous_u8 = previous_arr
    current_float = current_u8.astype(np.float32)
    previous_float = previous_u8.astype(np.float32)
    if current_float.ndim == 3:
        current_float = current_float.mean(axis=2)
    if previous_float.ndim == 3:
        previous_float = previous_float.mean(axis=2)
    if (
        current_float.ndim != 2
        or previous_float.shape != current_float.shape
    ):
        return None
    height, width = current_float.shape[:2]
    if width <= 0 or height <= 0:
        return None
    motion = np.abs(current_float - previous_float).astype(np.float32)
    motion_mask = motion > 15.0
    changed = int(np.count_nonzero(motion_mask))
    minimum = max(30, int(height * width * 0.0005))
    if changed < minimum:
        return None
    gradient: Any = None
    if cv2 is not None:
        try:
            current_gray = (
                current_u8
                if current_u8.ndim == 2
                else current_float.astype(np.uint8)
            )
            gradient = np.abs(
                cv2.Sobel(current_gray, cv2.CV_32F, 1, 0, ksize=3)
            )
        except Exception:  # noqa: BLE001 - numpy gradient fallback below
            gradient = None
    if gradient is None or gradient.shape[:2] != (height, width):
        gradient = np.abs(
            np.diff(current_float, axis=1, prepend=current_float[:, :1])
        )
    edge_scale = (
        float(np.percentile(gradient, 99.0))
        or float(gradient.max())
        or 1.0
    )
    edge_weight = np.clip(gradient / max(edge_scale, 1.0), 0.0, 1.0)
    weights = np.where(
        motion_mask,
        motion * (1.0 + 2.0 * edge_weight),
        0.0,
    )
    total = float(weights.sum())
    if not np.isfinite(total) or total <= 0.0:
        return None
    col_weights = weights.sum(axis=0)
    row_weights = weights.sum(axis=1)
    cx_px = float(
        (col_weights * np.arange(width, dtype=np.float64)).sum() / total
    )
    cy_px = float(
        (row_weights * np.arange(height, dtype=np.float64)).sum() / total
    )
    cx = min(0.80, max(0.20, cx_px / float(width)))
    cy = min(1.0, max(0.0, cy_px / float(height)))
    return cx, cy


def _motion_centroid(
    previous_gray: Any,
    gray: Any,
) -> tuple[float, float] | None:
    """Backward-compatible alias for the saliency motion centroid."""
    return _saliency_centroid(previous_gray, gray)


def _skin_centroid_numpy(image: Any) -> tuple[float, float] | None:
    """Pure-NumPy skin-tone centroid used when OpenCV is unavailable."""
    try:
        array = np.asarray(image, dtype=np.float32)
    except (TypeError, ValueError):
        return None
    if array.ndim != 3 or array.shape[2] < 3:
        return None
    height, width = array.shape[:2]
    if width <= 0 or height <= 0:
        return None
    region_h = max(1, int(height * 0.7))
    region = array[:region_h]
    blue = region[:, :, 0]
    green = region[:, :, 1]
    red = region[:, :, 2]
    mask = (
        (red > 95.0)
        & (green > 40.0)
        & (blue > 20.0)
        & (red > green)
        & (red > blue)
        & (np.abs(red - green) > 15.0)
    )
    if int(np.count_nonzero(mask)) < 0.01 * region_h * width:
        return None
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        return None
    cx = float(xs.mean()) / float(width)
    cy = float(ys.mean()) / float(height)
    return (
        min(1.0, max(0.0, cx)),
        min(1.0, max(0.0, cy)),
    )


def _detect_skin_region(image: Any) -> tuple[float, float] | None:
    """Largest skin-tone cluster centroid in the upper 70% band.

    YCrCb skin range (Cr 133-173, Cb 77-127); requires the largest
    blob to cover at least 1% of the searched region.
    """
    if image is None:
        return None
    if cv2 is None:
        return _skin_centroid_numpy(image)
    try:
        height, width = image.shape[:2]
    except (AttributeError, TypeError, ValueError):
        return _skin_centroid_numpy(image)
    if width <= 0 or height <= 0:
        return None
    try:
        region_h = max(1, int(height * 0.7))
        region = image[:region_h]
        converted = cv2.cvtColor(region, cv2.COLOR_BGR2YCrCb)
        mask = cv2.inRange(converted, (0, 133, 77), (255, 173, 127))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
        contours, _hier = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None
        largest = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest) < 0.01 * region_h * width:
            return None
        moments = cv2.moments(largest)
        total = float(moments.get("m00", 0.0) or 0.0)
        if total <= 0:
            return None
        cx = float(moments["m10"]) / total / width
        cy = float(moments["m01"]) / total / height
        return (
            min(1.0, max(0.0, cx)),
            min(1.0, max(0.0, cy)),
        )
    except Exception:  # noqa: BLE001 - pure numpy fallback
        return _skin_centroid_numpy(image)


def _extract_frames_fallback(
    source: Path,
    ffmpeg: str,
    *,
    source_start_sec: float,
    source_end_sec: float,
    sample_fps: float,
    expected_frames: int,
    probe: MediaProbe | None = None,
) -> list[tuple[int, Any]]:
    """Extract up to 6 fixed-size PNG frames and decode them with Pillow."""
    frames: list[tuple[int, Any]] = []
    if sample_fps <= 0:
        return frames
    try:
        probed = probe if probe is not None else probe_media(source)
        media_duration = max(0.0, float(probed.duration_sec or 0.0))
    except (CoreMediaError, OSError, ValueError):
        media_duration = 0.0
    requested_start = max(0.0, float(source_start_sec))
    requested_end = max(requested_start, float(source_end_sec))
    if media_duration > 0.0:
        safe_start = min(requested_start, max(0.0, media_duration - 0.10))
        safe_end = min(requested_end, media_duration)
    else:
        safe_start = requested_start
        safe_end = requested_end
    if safe_end <= safe_start:
        safe_end = safe_start + 0.05
    if media_duration > 0.0:
        safe_end = min(safe_end, max(media_duration, safe_start + 0.05))
    duration_sec = max(0.05, safe_end - safe_start)
    expected = max(1, int(expected_frames or 0))
    target_frames = max(
        1,
        min(FALLBACK_MAX_FRAMES, max(FALLBACK_MIN_FRAMES, expected)),
    )
    fallback_fps = max(
        0.001,
        min(30.0, target_frames / max(0.05, duration_sec)),
    )
    try:
        with tempfile.TemporaryDirectory(
            prefix="vf_shorts_frames_"
        ) as raw:
            frames_dir = Path(raw)
            output_pattern = frames_dir / "frame_%03d.png"
            command = [
                ffmpeg,
                "-y",
                "-ss",
                f"{safe_start:.6f}",
                "-i",
                str(source),
                "-t",
                f"{duration_sec:.6f}",
                "-vf",
                (
                    f"fps={fallback_fps:.6f},"
                    f"scale={FALLBACK_FRAME_WIDTH}:{FALLBACK_FRAME_HEIGHT}"
                ),
                "-an",
                "-frames:v",
                str(target_frames),
                str(output_pattern),
            ]
            run_ffmpeg_safe(
                command,
                timeout=600.0,
                stage="shorts_face_tracker_fallback",
            )
            png_files = sorted(frames_dir.glob("frame_*.png"))
            for index, png_path in enumerate(png_files[:target_frames]):
                try:
                    with Image.open(png_path) as image:
                        rgb = np.asarray(
                            image.convert("RGB"),
                            dtype=np.uint8,
                        )
                except (OSError, ValueError):
                    continue
                if rgb.ndim != 3 or rgb.shape[0] <= 0 or rgb.shape[1] <= 0:
                    continue
                frames.append((index, rgb[:, :, ::-1].copy()))
    except (CoreMediaError, OSError, ValueError):
        return frames
    return frames

def _capture_fps(
    capture: Any,
    source: Path,
    sample_fps: float,
    *,
    probe: MediaProbe | None = None,
) -> float:
    raw_fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    if not np.isfinite(raw_fps) or raw_fps <= 0.0 or raw_fps > 240.0:
        try:
            probed = probe if probe is not None else probe_media(source)
            if probed.fps_num > 0 and probed.fps_den > 0:
                raw_fps = float(probed.fps_num) / float(probed.fps_den)
        except CoreMediaError:
            pass
    if not np.isfinite(raw_fps) or raw_fps <= 0.0:
        raw_fps = float(sample_fps)
    return raw_fps


def _read_frames_cv2_attempt(
    source: Path,
    source_start_sec: float,
    sample_fps: float,
    expected: int,
    seek_mode: str,
    *,
    deadline: float | None,
    probe: MediaProbe | None = None,
) -> list[tuple[int, Any]]:
    frames: list[tuple[int, Any]] = []
    if cv2 is None:
        return frames
    capture: Any | None = None
    try:
        capture = cv2.VideoCapture(str(source))
        if capture is None or not capture.isOpened():
            return frames
        fps = _capture_fps(capture, source, sample_fps, probe=probe)
        start_frame = max(0, int(round(float(source_start_sec) * fps)))
        if seek_mode == "frames":
            capture.set(cv2.CAP_PROP_POS_FRAMES, float(start_frame))
            positioned = int(capture.get(cv2.CAP_PROP_POS_FRAMES) or 0)
            current = positioned if positioned >= 0 else start_frame
            base_frame = start_frame
        else:
            capture.set(
                cv2.CAP_PROP_POS_MSEC,
                max(0.0, float(source_start_sec)) * 1000.0,
            )
            positioned = int(capture.get(cv2.CAP_PROP_POS_FRAMES) or 0)
            current = (
                positioned - start_frame
                if positioned >= start_frame
                else 0
            )
            base_frame = 0
        for index in range(expected):
            if deadline is not None and time.monotonic() > deadline:
                break
            target = base_frame + int(round(index * fps / float(sample_fps)))
            while current < target:
                if deadline is not None and time.monotonic() > deadline:
                    return frames
                ok, _discard = capture.read()
                if not ok:
                    return frames
                current += 1
            ok, frame = capture.read()
            if not ok or frame is None:
                break
            current += 1
            height, width = frame.shape[:2]
            if width != 960:
                scaled_h = max(1, int(round(height * 960 / width)))
                frame = cv2.resize(
                    frame,
                    (960, scaled_h),
                    interpolation=cv2.INTER_AREA,
                )
            frames.append((index, frame.copy()))
        return frames
    except Exception:  # noqa: BLE001 - caller tries msec then ffmpeg
        return frames
    finally:
        if capture is not None:
            capture.release()


def _read_frames_cv2(
    source: Path,
    source_start_sec: float,
    source_end_sec: float,
    sample_fps: float,
    *,
    deadline: float | None = None,
    probe: MediaProbe | None = None,
) -> list[tuple[int, Any]]:
    """Sample frames in RAM via ``cv2.VideoCapture`` with dual seek.

    Tries ``CAP_PROP_POS_FRAMES`` using the real FPS first and retries
    with ``CAP_PROP_POS_MSEC``; returns ``[]`` when both fail so the
    caller falls back to the FFmpeg extractor.
    """
    frames: list[tuple[int, Any]] = []
    if cv2 is None or sample_fps <= 0:
        return frames
    duration_sec = max(0.0, float(source_end_sec) - float(source_start_sec))
    if duration_sec <= 0:
        return frames
    expected = max(1, int(round(duration_sec * float(sample_fps))))
    for seek_mode in ("frames", "msec"):
        frames = _read_frames_cv2_attempt(
            source,
            source_start_sec,
            sample_fps,
            expected,
            seek_mode,
            deadline=deadline,
            probe=probe,
        )
        if frames:
            return frames
    return frames


def _read_frames_ffmpeg_rgb(
    source: Path,
    source_start_sec: float,
    source_end_sec: float,
    *,
    expected_frames: int,
    probe: MediaProbe | None = None,
    deadline: float | None = None,
) -> tuple[list[tuple[int, Any]], str]:
    """Decode up to 4 uniform RGB frames via ``decode_video_frame_rgb``."""
    frames: list[tuple[int, Any]] = []
    try:
        probed = probe if probe is not None else probe_media(source)
        media_duration = max(0.0, float(probed.duration_sec or 0.0))
    except (CoreMediaError, OSError, ValueError):
        media_duration = 0.0
    requested_start = max(0.0, float(source_start_sec))
    requested_end = max(requested_start, float(source_end_sec))
    if media_duration > 0.0:
        safe_start = min(requested_start, max(0.0, media_duration - 0.15))
        safe_end = min(requested_end, media_duration)
    else:
        safe_start = requested_start
        safe_end = requested_end
    if safe_end <= safe_start:
        safe_end = safe_start + 0.05
        if media_duration > 0.0:
            safe_end = min(media_duration, safe_end)
            if safe_end <= safe_start:
                safe_start = max(0.0, media_duration - 0.15)
                safe_end = max(safe_start + 0.01, media_duration)
    upper = max(safe_start, safe_end - 0.10)
    count = max(1, min(4, max(1, int(expected_frames or 1))))
    if count <= 1 or upper <= safe_start:
        timestamps = [(safe_start + upper) / 2.0]
    else:
        timestamps = [
            safe_start + (upper - safe_start) * index / (count - 1)
            for index in range(count)
        ]
    last_error = ""
    for timestamp in timestamps:
        if deadline is not None and time.monotonic() > deadline:
            last_error = "face_tracking_timeout"
            break
        try:
            rgb = decode_video_frame_rgb(
                source,
                float(timestamp),
                width=FALLBACK_FRAME_WIDTH,
                height=FALLBACK_FRAME_HEIGHT,
            )
        except Exception as exc:  # noqa: BLE001 - report decode failure
            last_error = f"{type(exc).__name__}: {exc}"
            continue
        if rgb is None:
            last_error = last_error or "ffmpeg_rgb_decode_none"
            continue
        try:
            bgr = np.asarray(rgb, dtype=np.uint8)[:, :, ::-1].copy()
        except (TypeError, ValueError):
            last_error = "ffmpeg_rgb_invalid_array"
            continue
        if bgr.ndim != 3 or bgr.shape[0] <= 0 or bgr.shape[1] <= 0:
            last_error = "ffmpeg_rgb_empty_frame"
            continue
        frames.append((len(frames), bgr))
    if not frames and not last_error:
        last_error = "ffmpeg_rgb_no_frames"
    return frames, last_error


def _segment_reason(method: str, stats: dict[str, Any]) -> str:
    if int(stats.get("frames_decoded") or 0) <= 0:
        return "no_frames_decoded"
    if method == TRACKING_NATIVE_PORTRAIT:
        return "native_portrait_preserved"
    if method == TRACKING_MOTION:
        return "saliency_fallback"
    if method == TRACKING_SCENE_MAP_HINT:
        return SCENE_MAP_HINT_REASON
    if method == TRACKING_MANUAL:
        return "manual_hint"
    if float(stats.get("mean_luma") or 0.0) < 12.0:
        return "dark_frame"
    if method == TRACKING_SKIN:
        return "skin_region_fallback"
    if method == TRACKING_CENTERED:
        return "no_detection_centered"
    return "detected"


def tracking_reason_for_method(
    method: str,
    stats: dict[str, Any] | None = None,
) -> str:
    """Objective reason matching the canonical tracking modes."""
    data = stats or {}
    if method == TRACKING_NATIVE_PORTRAIT:
        return "native_portrait_preserved"
    if method == TRACKING_FACE:
        profile_hits = int(data.get("profile_hits") or 0)
        frontal_hits = int(data.get("frontal_hits") or 0)
        if profile_hits > 0 and profile_hits >= frontal_hits:
            return "haar_profile"
        return "haar_frontal"
    if method in {TRACKING_CORNER, TRACKING_UPPERBODY}:
        return "haar_frontal"
    if method in {TRACKING_MOTION, TRACKING_SKIN}:
        return "motion_saliency"
    if method == TRACKING_SCENE_MAP_HINT:
        return SCENE_MAP_HINT_REASON
    if method == TRACKING_CENTERED:
        if int(data.get("frames_decoded") or 0) <= 0:
            return "no_frames_decoded"
        return "static_frame_center"
    if method == TRACKING_MANUAL:
        return "manual_hint"
    return "static_frame_center"


def manual_hint_for_tracking(method: str) -> str:
    """Actionable manual suggestion when tracking falls back to center."""
    if method == TRACKING_CENTERED:
        return (
            "Sem rosto confiável; informe speaker_x_hint (0..1) "
            "ou revise o enquadramento manualmente."
        )
    return ""


def _fallback_segment_tracking(
    segments: Sequence[tuple[float, float, float | None, float]],
    *,
    reason: str = "no_frames_decoded",
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    edited_cursor = 0.0
    for seg_index, (_seg_start, _seg_end, seg_edited, seg_duration) in enumerate(segments):
        edited_start = edited_cursor if seg_edited is None else seg_edited
        entries.append(
            {
                "segment_index": seg_index,
                "start_sec": round(float(edited_start), 6),
                "end_sec": round(float(edited_start + seg_duration), 6),
                "tracking_method": TRACKING_CENTERED,
                "tracking_mode": TRACKING_MODE_CENTER,
                "tracking_reason": "static_frame_center",
                "frames_decoded": 0,
                "mean_luma": 0.0,
                "reason": reason,
                "fallback_used": True,
                "suggested_speaker_x_hint": 0.5,
                "manual_hint": manual_hint_for_tracking(TRACKING_CENTERED),
                "cx_median": None,
                "points": 0,
                "decode_backend": "",
                "decode_error": reason,
            }
        )
        edited_cursor = edited_start + seg_duration
    return entries


def _manual_segment_tracking(
    segments: Sequence[tuple[float, float, float | None, float]],
    hint: float,
    sample_fps: float,
) -> tuple[list[FaceTrackPoint], str, list[dict[str, Any]]]:
    hint_points: list[FaceTrackPoint] = []
    segment_tracking: list[dict[str, Any]] = []
    edited_cursor = 0.0
    for seg_index, (
        seg_start,
        seg_end,
        seg_edited,
        seg_duration,
    ) in enumerate(segments):
        edited_start = edited_cursor if seg_edited is None else seg_edited
        seg_points = _hint_points(
            source_start_sec=seg_start,
            source_end_sec=seg_end,
            edited_start_sec=edited_start,
            sample_fps=float(sample_fps),
            hint=hint,
        )
        hint_points.extend(seg_points)
        segment_tracking.append(
            {
                "segment_index": seg_index,
                "start_sec": round(float(edited_start), 6),
                "end_sec": round(float(edited_start + seg_duration), 6),
                "tracking_method": TRACKING_MANUAL,
                "tracking_mode": tracking_mode_for_method(TRACKING_MANUAL),
                "tracking_reason": "manual_hint",
                "frames_decoded": len(seg_points),
                "mean_luma": 0.0,
                "reason": "manual_hint",
                "fallback_used": False,
                "suggested_speaker_x_hint": hint,
                "manual_hint": "",
                "points": len(seg_points),
                "cx_median": hint,
                "decode_backend": "",
                "decode_error": "",
            }
        )
        edited_cursor = edited_start + seg_duration
    hint_points.sort(key=lambda point: point.time_sec)
    return hint_points, TRACKING_MANUAL, segment_tracking


def _track_points_in_range(
    source: Path,
    detectors: dict[str, Any],
    ffmpeg: str,
    *,
    source_start_sec: float,
    source_end_sec: float,
    sample_fps: float,
    edited_start_sec: float,
    timeout_sec: float | None,
    progress_dir: Path | None,
    scene_map_speaker_x: float | None = None,
    profile_speaker_x: float | None = None,
    probe: MediaProbe | None = None,
    native_portrait: bool = False,
    decode_only: bool = False,
) -> tuple[list[FaceTrackPoint], dict[str, int], dict[str, Any]]:
    points: list[FaceTrackPoint] = []
    counts = {
        TRACKING_NATIVE_PORTRAIT: 0,
        TRACKING_FACE: 0,
        TRACKING_CORNER: 0,
        TRACKING_UPPERBODY: 0,
        TRACKING_MOTION: 0,
        TRACKING_SKIN: 0,
        TRACKING_SCENE_MAP_HINT: 0,
        TRACKING_MANUAL: 0,
    }
    stats: dict[str, Any] = {
        "frames_decoded": 0,
        "mean_luma": 0.0,
        "fallback_used": False,
        "frontal_hits": 0,
        "profile_hits": 0,
        "corner_hits": 0,
        "upperbody_hits": 0,
        "motion_hits": 0,
        "skin_hits": 0,
        "scene_map_hits": 0,
        "profile_hint_hits": 0,
        "variance": 0.0,
        "decode_backend": "",
        "decode_error": "",
    }
    range_duration = max(
        0.0,
        float(source_end_sec) - float(source_start_sec),
    )
    if range_duration > 0:
        # At least 3 sampled frames per segment (20/50/80% alike):
        # short segments get a denser effective sampling rate.
        sample_fps = max(
            float(sample_fps),
            min(10.0, 3.0 / range_duration),
        )
    budget = (
        float(timeout_sec)
        if timeout_sec is not None
        else compute_task_timeout(
            range_duration,
            base_sec=60.0,
            per_unit_sec=10.0,
            max_sec=900.0,
        )
    )
    deadline = time.monotonic() + budget
    expected_frames = max(1, int(round(range_duration * sample_fps)))
    with tempfile.TemporaryDirectory(prefix="vf_shorts_faces_") as raw:
        progress = TaskProgress(
            progress_dir if progress_dir is not None else Path(raw),
            "face_tracking",
            expected_frames,
        )
        progress.update(0, "face_tracking_start")
        clahe = (
            cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            if cv2 is not None
            else None
        )
        decode_errors: list[str] = []
        frames: list[tuple[int, Any]] = []
        decode_backend = ""
        if cv2 is not None:
            try:
                frames = _read_frames_cv2(
                    source,
                    source_start_sec,
                    source_end_sec,
                    sample_fps,
                    deadline=deadline,
                    probe=probe,
                )
            except Exception as exc:  # noqa: BLE001 - fallback takes over
                frames = []
                decode_errors.append(f"opencv:{type(exc).__name__}: {exc}")
            if frames:
                decode_backend = "opencv"
            else:
                decode_errors.append("opencv:no_frames_decoded")
        if not frames:
            stats["fallback_used"] = True
            frames, fallback_error = _read_frames_ffmpeg_rgb(
                source,
                source_start_sec,
                source_end_sec,
                expected_frames=expected_frames,
                probe=probe,
                deadline=deadline,
            )
            if frames:
                decode_backend = "ffmpeg_rgb"
            elif fallback_error:
                decode_errors.append(f"ffmpeg_rgb:{fallback_error}")
            if len(frames) < FALLBACK_MIN_FRAMES:
                try:
                    png_frames = _extract_frames_fallback(
                        source,
                        ffmpeg,
                        source_start_sec=source_start_sec,
                        source_end_sec=source_end_sec,
                        sample_fps=sample_fps,
                        expected_frames=expected_frames,
                        probe=probe,
                    )
                except Exception as exc:  # noqa: BLE001 - report decode failure
                    png_frames = []
                    decode_errors.append(
                        f"ffmpeg_png:{type(exc).__name__}: {exc}"
                    )
                if len(png_frames) > len(frames):
                    frames = png_frames
                    decode_backend = "ffmpeg_png"
                elif not png_frames:
                    decode_errors.append("ffmpeg_png:no_frames_decoded")
        stats["decode_backend"] = decode_backend
        stats["decode_error"] = "; ".join(decode_errors)
        if not frames:
            raise CoreMediaError(
                "media_decode_failed",
                code="media_decode_failed",
            )
        previous_gray: Any = None
        luma_total = 0.0
        for index, image in frames:
            if time.monotonic() > deadline:
                raise TimeoutError("face_tracking_timeout")
            progress.update(index, f"frame {index + 1}")
            height, width = image.shape[:2]
            if width <= 0 or height <= 0:
                previous_gray = None
                continue
            stats["frames_decoded"] += 1
            raw_gray = _frame_to_gray(image)
            luma_total += float(raw_gray.mean())
            gray = (
                clahe.apply(raw_gray)
                if clahe is not None
                else raw_gray
            )
            variance = _frame_saliency_variance(gray)
            stats["variance"] = max(
                float(stats.get("variance") or 0.0), variance
            )
            if decode_only:
                decode_point: FaceTrackPoint | None = None
                if (
                    not native_portrait
                    and variance >= SALIENCY_VARIANCE_THRESHOLD
                ):
                    static_centroid = _static_saliency_centroid(gray)
                    if static_centroid is not None:
                        decode_point = FaceTrackPoint(
                            time_sec=edited_start_sec + index / sample_fps,
                            cx=static_centroid[0],
                            cy=static_centroid[1],
                            detected=True,
                        )
                        counts[TRACKING_MOTION] += 1
                        stats["motion_hits"] += 1
                previous_gray = gray
                if decode_point is not None:
                    points.append(decode_point)
                continue
            rect = _detect_largest_two_scales(
                detectors.get("alt2"), gray
            )
            stage = TRACKING_FACE
            detection_reason = "frontal"
            if rect is None:
                rect = _detect_largest_two_scales(
                    detectors.get("default"), gray
                )
            if (
                rect is None
                and cv2 is not None
                and detectors.get("profile") is not None
            ):
                profile_cascade = detectors.get("profile")
                profile_rect = _detect_largest_two_scales(
                    profile_cascade, gray
                )
                if profile_rect is not None:
                    rect = profile_rect
                    detection_reason = "profile"
                else:
                    profile_rect = _detect_largest_two_scales(
                        profile_cascade,
                        cv2.flip(gray, 1),
                    )
                    if profile_rect is not None:
                        rect_x, rect_y, rect_w, rect_h = profile_rect
                        rect = (
                            width - rect_x - rect_w,
                            rect_y,
                            rect_w,
                            rect_h,
                        )
                        detection_reason = "profile"
            corner_center: tuple[float, float, float, float] | None = None
            if rect is None:
                corner_center = _detect_corner_facecam(gray, detectors)
                if corner_center is not None:
                    stage = TRACKING_CORNER
                    detection_reason = "frontal"
            if rect is None and corner_center is None:
                rect = _detect_largest_two_scales(
                    detectors.get("upperbody"), gray
                )
                stage = TRACKING_UPPERBODY
            point: FaceTrackPoint | None = None
            if corner_center is not None:
                point = FaceTrackPoint(
                    time_sec=edited_start_sec + index / sample_fps,
                    cx=corner_center[0],
                    cy=corner_center[1],
                    bw=corner_center[2],
                    bh=corner_center[3],
                    in_corner=True,
                    detected=True,
                )
                counts[TRACKING_CORNER] += 1
                stats["corner_hits"] += 1
            elif rect is not None:
                rect_x, rect_y, rect_w, rect_h = rect
                point_cx = min(1.0, max(0.0, (rect_x + rect_w / 2.0) / width))
                point_cy = min(1.0, max(0.0, (rect_y + rect_h / 2.0) / height))
                point_bw = min(1.0, rect_w / width)
                if point_bw < 0.04 and not _is_corner_position(point_cx, point_cy, point_bw):
                    # Tiny false positive: skip rect/point and let
                    # motion/skin fallbacks below take over.
                    point = None
                else:
                    point = FaceTrackPoint(
                        time_sec=edited_start_sec + index / sample_fps,
                        cx=point_cx,
                        cy=point_cy,
                        bw=point_bw,
                        bh=min(1.0, rect_h / height),
                        in_corner=_is_corner_position(point_cx, point_cy, point_bw),
                        detected=True,
                    )
                    counts[stage] += 1
                    if stage == TRACKING_FACE:
                        if detection_reason == "profile":
                            stats["profile_hits"] += 1
                        else:
                            stats["frontal_hits"] += 1
                    elif stage == TRACKING_UPPERBODY:
                        stats["upperbody_hits"] += 1
            elif previous_gray is not None:
                centroid = _saliency_centroid(previous_gray, gray)
                if centroid is not None:
                    motion_cx, motion_cy = centroid
                    point = FaceTrackPoint(
                        time_sec=edited_start_sec + index / sample_fps,
                        cx=motion_cx,
                        cy=motion_cy,
                        detected=True,
                    )
                    counts[TRACKING_MOTION] += 1
                    stats["motion_hits"] += 1
            if point is None:
                saliency = _numpy_saliency_detection(image)
                if saliency is not None:
                    sal_cx, sal_cy, sal_bw, sal_bh, sal_kind = saliency
                    point = FaceTrackPoint(
                        time_sec=edited_start_sec + index / sample_fps,
                        cx=sal_cx,
                        cy=sal_cy,
                        bw=sal_bw,
                        bh=sal_bh,
                        in_corner=_is_corner_position(
                            sal_cx,
                            sal_cy,
                            sal_bw,
                        ),
                        detected=True,
                    )
                    if sal_kind == "skin":
                        counts[TRACKING_SKIN] += 1
                        stats["skin_hits"] += 1
                    else:
                        counts[TRACKING_MOTION] += 1
                        stats["motion_hits"] += 1
            if (
                point is None
                and variance >= SALIENCY_VARIANCE_THRESHOLD
            ):
                static_centroid = _static_saliency_centroid(gray)
                if static_centroid is not None:
                    point = FaceTrackPoint(
                        time_sec=edited_start_sec + index / sample_fps,
                        cx=static_centroid[0],
                        cy=static_centroid[1],
                        detected=True,
                    )
                    counts[TRACKING_MOTION] += 1
                    stats["motion_hits"] += 1
            previous_gray = gray
            if point is not None:
                points.append(point)
        if stats["frames_decoded"]:
            stats["mean_luma"] = round(
                luma_total / int(stats["frames_decoded"]),
                6,
            )
        else:
            raise CoreMediaError(
                "media_decode_failed",
                code="media_decode_failed",
            )
        face_hits = (
            counts.get(TRACKING_FACE, 0)
            + counts.get(TRACKING_CORNER, 0)
            + counts.get(TRACKING_UPPERBODY, 0)
        )
        if native_portrait:
            for key in counts:
                counts[key] = 0
            counts[TRACKING_NATIVE_PORTRAIT] = int(
                stats["frames_decoded"]
            )
        elif face_hits == 0:
            hint_value: float | None = None
            hint_method = ""
            if scene_map_speaker_x is not None:
                hint_value = float(scene_map_speaker_x)
                hint_method = TRACKING_SCENE_MAP_HINT
            elif profile_speaker_x is not None:
                hint_value = float(profile_speaker_x)
                hint_method = TRACKING_MANUAL
            if hint_value is not None and hint_method:
                hint_points = _hint_points(
                    source_start_sec=source_start_sec,
                    source_end_sec=source_end_sec,
                    edited_start_sec=edited_start_sec,
                    sample_fps=sample_fps,
                    hint=hint_value,
                )
                points = hint_points
                for key in (
                    TRACKING_MOTION,
                    TRACKING_SKIN,
                    TRACKING_MANUAL,
                    TRACKING_SCENE_MAP_HINT,
                ):
                    counts[key] = 0
                counts[hint_method] = len(hint_points)
                if hint_method == TRACKING_SCENE_MAP_HINT:
                    stats["scene_map_hits"] = len(hint_points)
                else:
                    stats["profile_hint_hits"] = len(hint_points)
        progress.done("face_tracking_done")
    return points, counts, stats


def _method_from_counts(counts: dict[str, int]) -> str:
    if counts.get(TRACKING_NATIVE_PORTRAIT, 0) > 0:
        return TRACKING_NATIVE_PORTRAIT
    if counts.get(TRACKING_FACE, 0) > 0:
        return TRACKING_FACE
    if counts.get(TRACKING_CORNER, 0) > 0:
        return TRACKING_CORNER
    if counts.get(TRACKING_UPPERBODY, 0) > 0:
        return TRACKING_UPPERBODY
    if counts.get(TRACKING_SCENE_MAP_HINT, 0) > 0:
        return TRACKING_SCENE_MAP_HINT
    if counts.get(TRACKING_MANUAL, 0) > 0:
        return TRACKING_MANUAL
    if counts.get(TRACKING_MOTION, 0) > 0:
        return TRACKING_MOTION
    if counts.get(TRACKING_SKIN, 0) > 0:
        return TRACKING_SKIN
    return TRACKING_CENTERED


def _detect_points_in_range(
    source: Path,
    cascade: Any,
    ffmpeg: str,
    *,
    source_start_sec: float,
    source_end_sec: float,
    sample_fps: float,
    edited_start_sec: float,
    probe: MediaProbe | None = None,
) -> list[FaceTrackPoint]:
    points, _counts, _stats = _track_points_in_range(
        source,
        {"default": cascade},
        ffmpeg,
        source_start_sec=source_start_sec,
        source_end_sec=source_end_sec,
        sample_fps=sample_fps,
        edited_start_sec=edited_start_sec,
        timeout_sec=None,
        progress_dir=None,
        probe=probe,
    )
    return points


def track_speaker(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
    scene_map_speaker_x: float | None = None,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    probe: MediaProbe | None = None,
    native_portrait: bool = False,
    decode_only: bool = False,
) -> tuple[list[FaceTrackPoint], str]:
    """Track the speaker over ``[start, end)``; return points + method."""
    hint = _validate_hint(speaker_x_hint)
    scene_hint = _validate_scene_hint(scene_map_speaker_x)
    if end_sec <= start_sec or sample_fps <= 0:
        return [], TRACKING_CENTERED
    source = Path(video_path).expanduser()
    if not source.is_file():
        if hint is not None:
            return (
                _hint_points(
                    source_start_sec=float(start_sec),
                    source_end_sec=float(end_sec),
                    edited_start_sec=float(start_sec),
                    sample_fps=float(sample_fps),
                    hint=hint,
                ),
                TRACKING_MANUAL,
            )
        return [], TRACKING_CENTERED
    loaded = _load_detectors()
    if loaded is None:
        if hint is not None:
            return (
                _hint_points(
                    source_start_sec=float(start_sec),
                    source_end_sec=float(end_sec),
                    edited_start_sec=float(start_sec),
                    sample_fps=float(sample_fps),
                    hint=hint,
                ),
                TRACKING_MANUAL,
            )
        return [], TRACKING_CENTERED
    detectors, ffmpeg = loaded
    points, counts, _stats = _track_points_in_range(
        source,
        detectors,
        ffmpeg,
        source_start_sec=float(start_sec),
        source_end_sec=float(end_sec),
        sample_fps=float(sample_fps),
        edited_start_sec=float(start_sec),
        timeout_sec=timeout_sec,
        progress_dir=progress_dir,
        scene_map_speaker_x=scene_hint,
        profile_speaker_x=hint,
        probe=probe,
        native_portrait=native_portrait,
        decode_only=decode_only,
    )
    return points, _method_from_counts(counts)


def track_speaker_centers(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
    scene_map_speaker_x: float | None = None,
    probe: MediaProbe | None = None,
) -> list[FaceTrackPoint]:
    """Detect the largest speaker anchor per sampled frame (2 fps)."""
    points, _method = track_speaker(
        video_path,
        start_sec,
        end_sec,
        sample_fps=sample_fps,
        speaker_x_hint=speaker_x_hint,
        scene_map_speaker_x=scene_map_speaker_x,
        probe=probe,
    )
    return points


def _segment_values(
    segment: Any,
) -> tuple[float, float, float | None, float] | None:
    if isinstance(segment, dict):
        getter = segment.get
    else:
        getter = lambda key: getattr(segment, key, None)  # noqa: E731
    try:
        start = float(getter("source_start_sec"))
        end = float(getter("source_end_sec"))
        raw_edited = getter("edited_start_sec")
        edited = float(raw_edited) if raw_edited is not None else None
        raw_duration = getter("duration_sec")
        duration = float(raw_duration) if raw_duration is not None else end - start
    except (TypeError, ValueError):
        return None
    if end <= start or duration <= 0:
        return None
    return start, end, edited, duration


def track_speaker_from_segments_detailed(
    video_path: Path,
    source_segments: Sequence[Any],
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
    scene_map_speaker_x: float | None = None,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    probe: MediaProbe | None = None,
    native_portrait: bool = False,
    decode_only: bool = False,
) -> tuple[list[FaceTrackPoint], str, list[dict[str, Any]]]:
    """Per-segment tracking with a ``segment_tracking`` breakdown.

    Segment order of preference is native_portrait -> haar_face ->
    corner_facecam -> haar_upperbody -> scene_map_hint ->
    profile_hint -> saliency motion centroid -> skin_region ->
    centered_fallback, applied independently per BaseTimeline segment
    so framing can change between full-screen and PIP sources within
    one Short.
    """
    hint = _validate_hint(speaker_x_hint)
    scene_hint = _validate_scene_hint(scene_map_speaker_x)
    if sample_fps <= 0:
        return [], TRACKING_CENTERED, []
    segments = [
        values for segment in source_segments if (values := _segment_values(segment)) is not None
    ]
    source = Path(video_path).expanduser()
    if not segments:
        return [], TRACKING_CENTERED, []
    if not source.is_file():
        if hint is not None:
            return _manual_segment_tracking(
                segments,
                hint,
                float(sample_fps),
            )
        return (
            [],
            TRACKING_CENTERED,
            _fallback_segment_tracking(segments, reason="video_missing"),
        )
    loaded = _load_detectors()
    if loaded is None:
        if hint is not None:
            return _manual_segment_tracking(
                segments,
                hint,
                float(sample_fps),
            )
        return (
            [],
            TRACKING_CENTERED,
            _fallback_segment_tracking(segments, reason="detectors_unavailable"),
        )
    detectors, ffmpeg = loaded
    resolved_probe = probe
    if resolved_probe is None:
        try:
            resolved_probe = probe_media(source)
        except (CoreMediaError, OSError, ValueError):
            resolved_probe = None
    points: list[FaceTrackPoint] = []
    total_counts = {
        TRACKING_NATIVE_PORTRAIT: 0,
        TRACKING_FACE: 0,
        TRACKING_CORNER: 0,
        TRACKING_UPPERBODY: 0,
        TRACKING_MOTION: 0,
        TRACKING_SKIN: 0,
        TRACKING_SCENE_MAP_HINT: 0,
        TRACKING_MANUAL: 0,
    }
    segment_tracking = []
    edited_cursor = 0.0
    tasks: list[tuple[int, float, float, float, float]] = []
    for seg_index, (
        seg_start,
        seg_end,
        seg_edited,
        seg_duration,
    ) in enumerate(segments):
        edited_start = edited_cursor if seg_edited is None else seg_edited
        tasks.append(
            (seg_index, seg_start, seg_end, edited_start, seg_duration)
        )
        edited_cursor = edited_start + seg_duration

    def _track_segment(
        task: tuple[int, float, float, float, float],
    ) -> tuple[
        int,
        float,
        float,
        list[FaceTrackPoint],
        dict[str, int],
        dict[str, Any],
    ]:
        seg_index, seg_start, seg_end, edited_start, seg_duration = task
        seg_points, seg_counts, seg_stats = _track_points_in_range(
            source,
            detectors,
            ffmpeg,
            source_start_sec=seg_start,
            source_end_sec=seg_end,
            sample_fps=float(sample_fps),
            edited_start_sec=edited_start,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
            scene_map_speaker_x=scene_hint,
            profile_speaker_x=hint,
            probe=resolved_probe,
            native_portrait=native_portrait,
            decode_only=decode_only,
        )
        return (
            seg_index,
            edited_start,
            seg_duration,
            seg_points,
            seg_counts,
            seg_stats,
        )

    if len(tasks) <= 1:
        segment_results = [_track_segment(task) for task in tasks]
    else:
        workers = min(
            4,
            os.cpu_count() or 2,
            len(tasks),
        )
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(_track_segment, task) for task in tasks
            ]
            segment_results = [future.result() for future in futures]
    segment_results.sort(key=lambda item: item[0])
    for (
        seg_index,
        edited_start,
        seg_duration,
        seg_points,
        seg_counts,
        seg_stats,
    ) in segment_results:
        points.extend(seg_points)
        for key in total_counts:
            total_counts[key] += seg_counts.get(key, 0)
        seg_method = _method_from_counts(seg_counts)
        segment_tracking.append(
            {
                "segment_index": seg_index,
                "start_sec": round(float(edited_start), 6),
                "end_sec": round(float(edited_start + seg_duration), 6),
                "tracking_method": seg_method,
                "tracking_mode": tracking_mode_for_method(seg_method),
                "tracking_reason": tracking_reason_for_method(
                    seg_method, seg_stats
                ),
                "frames_decoded": int(seg_stats.get("frames_decoded") or 0),
                "mean_luma": float(seg_stats.get("mean_luma") or 0.0),
                "reason": _segment_reason(seg_method, seg_stats),
                "fallback_used": seg_method == TRACKING_CENTERED,
                "manual_hint": manual_hint_for_tracking(seg_method),
                "suggested_speaker_x_hint": (
                    round(
                        float(statistics.median(p.cx for p in seg_points)),
                        3,
                    )
                    if seg_points
                    else 0.5
                ),
                "cx_median": (
                    round(
                        float(statistics.median(p.cx for p in seg_points)),
                        6,
                    )
                    if seg_points
                    else None
                ),
                "points": len(seg_points),
                "decode_backend": str(
                    seg_stats.get("decode_backend") or ""
                ),
                "decode_error": str(seg_stats.get("decode_error") or ""),
            }
        )
    # Fallback segments inherit the Short-wide robust face median
    # instead of jumping to the 0.5 center.
    face_points = [point for point in points if point.detected and point.bw > 0]
    if face_points:
        global_cx = float(statistics.median(point.cx for point in face_points))
        global_cy = float(statistics.median(point.cy for point in face_points))
        for entry in segment_tracking:
            if entry.get("tracking_method") != TRACKING_CENTERED:
                continue
            entry["suggested_speaker_x_hint"] = round(global_cx, 3)
            seg_start_t = float(entry.get("start_sec") or 0.0)
            seg_end_t = float(entry.get("end_sec") or 0.0)
            replaced = False
            for point_index, point in enumerate(points):
                if seg_start_t <= point.time_sec < seg_end_t:
                    points[point_index] = point.model_copy(
                        update={"cx": global_cx, "cy": global_cy}
                    )
                    replaced = True
            _ = replaced
    points.sort(key=lambda point: point.time_sec)
    return points, _method_from_counts(total_counts), segment_tracking


def track_speaker_from_segments(
    video_path: Path,
    source_segments: Sequence[Any],
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
    scene_map_speaker_x: float | None = None,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    probe: MediaProbe | None = None,
    native_portrait: bool = False,
    decode_only: bool = False,
) -> tuple[list[FaceTrackPoint], str]:
    """Track speakers over real source segments, in edited (Short) time.

    Each segment (as returned by
    ``vf_core.envelope.map_edited_window_to_source``) is sampled at its
    *source* interval and points are remapped to
    ``[edited_start, edited_start + duration]``, so mode ``2b`` cuts
    stay frame-synchronized with the sliced Short timeline.
    Returns ``(points, tracking_method)``.
    """
    points, method, _tracking = track_speaker_from_segments_detailed(
        video_path,
        source_segments,
        sample_fps=sample_fps,
        speaker_x_hint=speaker_x_hint,
        scene_map_speaker_x=scene_map_speaker_x,
        timeout_sec=timeout_sec,
        progress_dir=progress_dir,
        probe=probe,
        native_portrait=native_portrait,
        decode_only=decode_only,
    )
    return points, method


def track_speaker_centers_from_segments(
    video_path: Path,
    source_segments: Sequence[Any],
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
    scene_map_speaker_x: float | None = None,
    probe: MediaProbe | None = None,
) -> list[FaceTrackPoint]:
    """Track faces over real source segments, in edited (Short) time."""
    points, _method = track_speaker_from_segments(
        video_path,
        source_segments,
        sample_fps=sample_fps,
        speaker_x_hint=speaker_x_hint,
        scene_map_speaker_x=scene_map_speaker_x,
        probe=probe,
    )
    return points


def compute_safe_face_crop(
    source_width: int,
    source_height: int,
    target_width: int,
    target_height: int,
    *,
    cx: float,
    cy: float,
    bw: float,
    bh: float,
    tight_head: bool = False,
) -> tuple[int, int, int, int]:
    """Crop ``(w, h, x, y)`` keeping 100% of the face box inside.

    The crop has the target aspect and at least ``1.8x`` the face
    width (``2.4x`` with ``tight_head``) of head/shoulder margin;
    the window is shifted (never shrunk below the face) so the
    whole face bbox stays strictly inside, even at frame edges.
    Unknown sizes (bw/bh == 0) fall back to a 20% x 25% estimate.
    """
    if source_width <= 0 or source_height <= 0:
        raise ValueError("invalid_source_size")
    if target_width <= 0 or target_height <= 0:
        raise ValueError("invalid_target_size")
    aspect = target_width / target_height
    center_x = min(1.0, max(0.0, float(cx)))
    center_y = min(1.0, max(0.0, float(cy)))
    if bw > 0:
        face_w = float(bw) * source_width
    else:
        face_w = 0.20 * source_width
    if bh > 0:
        face_h = float(bh) * source_height
    elif bw > 0:
        face_h = face_w
    else:
        face_h = 0.25 * source_height
    factor = 2.4 if tight_head else 1.8
    needed_w = max(face_w * factor, face_h * factor * aspect)
    base_cover_w = min(float(source_width), float(source_height) * aspect)
    zoom = 1.0
    if base_cover_w > 0.0 and needed_w > 0.0 and needed_w < base_cover_w:
        zoom = base_cover_w / needed_w
    anchor = face_anchor_from_box(
        center_x,
        center_y,
        float(bw),
        float(bh),
    )
    x, y, crop_w, crop_h = compute_cover_crop_box(
        int(source_width),
        int(source_height),
        int(target_width),
        int(target_height),
        anchor,
        target_eye_y_ratio=0.5,
        zoom=zoom,
    )
    return int(crop_w), int(crop_h), int(x), int(y)


def _cover_rect(
    anchor_cx: float,
    anchor_cy: float,
    *,
    source_width: int,
    source_height: int,
    target_width: int,
    target_height: int,
    bw: float = 0.0,
    bh: float = 0.0,
) -> dict[str, Any]:
    anchor: FaceAnchor = face_anchor_from_box(
        anchor_cx,
        anchor_cy,
        float(bw),
        float(bh),
    )
    x, y, width, height = compute_qtblend_cover_rect(
        int(source_width),
        int(source_height),
        int(target_width),
        int(target_height),
        anchor,
        target_eye_y_ratio=0.5,
    )
    return {
        "x": int(x),
        "y": int(y),
        "width": int(width),
        "height": int(height),
        "opacity": 1.0,
        "rotation": 0.0,
    }


def build_smoothed_crop_keyframes(
    points: Sequence[FaceTrackPoint],
    *,
    duration_sec: float,
    fps_num: int,
    fps_den: int,
    source_width: int,
    source_height: int,
    target_width: int,
    target_height: int,
    max_keyframes: int = MAX_KEYFRAMES,
) -> list[dict[str, Any]]:
    """Smooth face centers (deadzone + EMA) into cover qtblend rects."""
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("invalid_fps")
    if source_width <= 0 or source_height <= 0:
        raise ValueError("invalid_source_size")
    if target_width <= 0 or target_height <= 0:
        raise ValueError("invalid_target_size")
    if duration_sec <= 0:
        return []
    duration_frames = max(
        1,
        int(round(duration_sec * fps_num / fps_den)),
    )
    cap = max(1, int(max_keyframes))

    def centered() -> dict[str, Any]:
        return _cover_rect(
            0.5,
            0.5,
            source_width=source_width,
            source_height=source_height,
            target_width=target_width,
            target_height=target_height,
        )

    if not points:
        rect = centered()
        return [{"frame_offset": 0, **rect}]

    anchor_cx = float(points[0].cx)
    anchor_cy = float(points[0].cy)
    smoothed: list[tuple[float, dict[str, Any]]] = []
    for point in points:
        if abs(float(point.cx) - anchor_cx) >= DEADZONE_FRAC:
            anchor_cx += EMA_ALPHA * (float(point.cx) - anchor_cx)
        if abs(float(point.cy) - anchor_cy) >= DEADZONE_FRAC:
            anchor_cy += EMA_ALPHA * (float(point.cy) - anchor_cy)
        smoothed.append(
            (
                float(point.time_sec),
                _cover_rect(
                    anchor_cx,
                    anchor_cy,
                    source_width=source_width,
                    source_height=source_height,
                    target_width=target_width,
                    target_height=target_height,
                    bw=float(point.bw),
                    bh=float(point.bh),
                ),
            )
        )
    if len(smoothed) > cap:
        indices = {
            int(round(index * (len(smoothed) - 1) / (cap - 1))) if cap > 1 else 0
            for index in range(cap)
        }
        smoothed = [smoothed[index] for index in sorted(indices)]

    keyframes: list[dict[str, Any]] = []
    for moment, rect in smoothed:
        frame_offset = min(
            duration_frames - 1,
            max(0, int(round(moment * fps_num / fps_den))),
        )
        entry = {"frame_offset": frame_offset, **rect}
        if keyframes and keyframes[-1]["frame_offset"] == frame_offset:
            keyframes[-1] = entry
        else:
            keyframes.append(entry)
    if keyframes and int(keyframes[0]["frame_offset"]) > 0:
        first = dict(keyframes[0])
        first["frame_offset"] = 0
        keyframes.insert(0, first)
    if not keyframes:
        rect = centered()
        return [{"frame_offset": 0, **rect}]
    return keyframes
