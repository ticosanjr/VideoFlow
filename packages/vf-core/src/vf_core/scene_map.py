"""Per-segment face/screen analysis of the edited timeline."""

from __future__ import annotations

import math
import statistics
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .artifact_cache import (
    compute_artifact_key,
    get_or_build_artifact,
)
from .contracts import JobState, read_json_model, write_json_atomic
from .envelope import BaseTimeline
from .face_framing import (
    _box_iou,
    _eye_count_in_box,
    _finite_box_geometry,
    has_haar_cascade_support,
    warn_opencv_cascade_unavailable,
)
from .ffmpeg import CoreMediaError, decode_video_frame_rgb


class SceneSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(default=0.0, ge=0.0)
    source_end_sec: float = Field(default=0.0, ge=0.0)
    cx: float = 0.5
    cy: float = 0.5
    bw: float = 0.0
    bh: float = 0.0
    has_face: bool = False
    in_corner: bool = False
    is_screen_recording: bool = False
    edge_density: float = 0.0

    @model_validator(mode="after")
    def _check_bounds(self) -> SceneSegment:
        if self.end_sec < self.start_sec:
            raise ValueError("end_sec must be >= start_sec")
        return self


class SceneMap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    source_video: str = ""
    segments: list[SceneSegment] = Field(default_factory=list)
    dominant_speaker_x: float | None = Field(default=None, ge=0.0, le=1.0)
    dominant_speaker_y: float | None = Field(default=None, ge=0.0, le=1.0)
    screen_recording_ratio: float = Field(default=0.0, ge=0.0, le=1.0)


_SCENE_ANALYSIS_MAX_WIDTH = 640


def _downscale_frame(cv2: Any, frame: Any) -> Any:
    """Resize a frame to at most 640px wide (aspect preserved)."""
    shape = getattr(frame, "shape", None)
    try:
        height, width = int(shape[0]), int(shape[1])  # type: ignore[index]
    except (TypeError, ValueError, IndexError):
        return frame
    if (
        width <= 0
        or height <= 0
        or width <= _SCENE_ANALYSIS_MAX_WIDTH
    ):
        return frame
    resize = getattr(cv2, "resize", None)
    if not callable(resize):
        return frame
    target_width = _SCENE_ANALYSIS_MAX_WIDTH
    target_height = max(1, int(round(height * (target_width / float(width)))))
    interpolation = getattr(cv2, "INTER_AREA", getattr(cv2, "INTER_LINEAR", 1))
    try:
        resized = resize(
            frame,
            (target_width, target_height),
            interpolation=interpolation,
        )
    except TypeError:
        resized = resize(frame, (target_width, target_height))
    return frame if resized is None else resized


def _weighted_median(values: list[tuple[float, float]]) -> float | None:
    if not values:
        return None
    ordered = sorted(values, key=lambda item: item[0])
    total = sum(max(0.0, weight) for _value, weight in ordered)
    if total <= 0:
        return None
    half = total / 2.0
    cumulative = 0.0
    for index, (value, weight) in enumerate(ordered):
        cumulative += max(0.0, weight)
        if cumulative > half + 1e-12:
            return value
        if abs(cumulative - half) <= 1e-12:
            if index + 1 < len(ordered):
                return (value + ordered[index + 1][0]) / 2.0
            return value
    return ordered[-1][0]


def _scene_summary(
    segments: list[SceneSegment],
) -> tuple[float | None, float | None, float]:
    durations = [
        max(0.0, float(segment.end_sec) - float(segment.start_sec))
        for segment in segments
    ]
    total_duration = sum(durations)
    if total_duration <= 0:
        return None, None, 0.0
    screen_duration = sum(
        duration
        for segment, duration in zip(segments, durations, strict=True)
        if segment.is_screen_recording
    )
    ratio = min(1.0, max(0.0, screen_duration / total_duration))
    speaker_samples_x: list[tuple[float, float]] = []
    speaker_samples_y: list[tuple[float, float]] = []
    for segment, duration in zip(segments, durations, strict=True):
        if (
            not segment.has_face
            or segment.is_screen_recording
            or duration <= 0
        ):
            continue
        speaker_samples_x.append((float(segment.cx), duration))
        speaker_samples_y.append((float(segment.cy), duration))
    dominant_x = _weighted_median(speaker_samples_x)
    dominant_y = _weighted_median(speaker_samples_y)
    if dominant_x is not None:
        dominant_x = round(min(1.0, max(0.0, float(dominant_x))), 6)
    if dominant_y is not None:
        dominant_y = round(min(1.0, max(0.0, float(dominant_y))), 6)
    return dominant_x, dominant_y, round(float(ratio), 6)


def _classify_segment(
    *,
    cx: float,
    cy: float,
    bw: float,
    has_face: bool,
    edge_density: float,
) -> tuple[bool, bool]:
    """Return ``(in_corner, is_screen_recording)`` for one segment."""
    in_corner = bool(
        has_face and bw < 0.22 and (cx <= 0.28 or cx >= 0.72) and (cy <= 0.45 or cy >= 0.55)
    )
    dense_ui = edge_density >= 0.06 and (not has_face or bw < 0.16)
    return in_corner, bool(in_corner or dense_ui)


def _import_cv2() -> Any:
    try:
        import cv2
    except ImportError as exc:
        raise CoreMediaError(
            "opencv_unavailable: install opencv-python to build scene maps",
            code="opencv_unavailable",
        ) from exc
    return cv2


def _load_cascade_file(filename: str) -> Any | None:
    cv2 = _import_cv2()
    if not has_haar_cascade_support(cv2):
        return None
    classifier = cv2.CascadeClassifier
    data = getattr(cv2, "data", None)
    haar_dir = getattr(data, "haarcascades", None)
    if not callable(classifier) or not haar_dir:
        return None
    cascade_path = Path(haar_dir) / filename
    if not cascade_path.is_file():
        return None
    try:
        cascade = classifier(str(cascade_path))
    except Exception:  # noqa: BLE001 - invalid/missing classifier degrades
        return None
    try:
        if cascade.empty():
            return None
    except Exception:  # noqa: BLE001 - fakes without empty()
        return None
    return cascade


@lru_cache(maxsize=1)
def _load_face_cascade_alt2() -> Any | None:
    """Alt2 Haar face cascade loaded once (None when unavailable)."""
    return _load_cascade_file("haarcascade_frontalface_alt2.xml")


@lru_cache(maxsize=1)
def _load_face_cascade() -> Any | None:
    """Default Haar face cascade loaded once (None when unavailable)."""
    return _load_cascade_file("haarcascade_frontalface_default.xml")


@lru_cache(maxsize=1)
def _load_face_cascade_alt() -> Any | None:
    """Alt Haar face cascade loaded once (None when unavailable)."""
    return _load_cascade_file("haarcascade_frontalface_alt.xml")


@lru_cache(maxsize=1)
def _load_face_cascade_profile() -> Any | None:
    """Profile Haar face cascade loaded once (None when unavailable)."""
    return _load_cascade_file("haarcascade_profileface.xml")


@lru_cache(maxsize=2)
def _load_eye_cascade_file(filename: str) -> Any | None:
    return _load_cascade_file(filename)


def _load_eye_cascades() -> tuple[Any | None, ...]:
    return (
        _load_eye_cascade_file("haarcascade_eye_tree_eyeglasses.xml"),
        _load_eye_cascade_file("haarcascade_eye.xml"),
    )


def _detect_faces(
    gray: Any,
    cascades: tuple[Any | None, ...],
) -> list[Any]:
    for cascade in cascades:
        if cascade is None:
            continue
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5)
        if len(faces) > 0:
            return list(faces)
    return []


def _detect_scored_boxes(
    cv2: Any,
    gray: Any,
    width: int,
    height: int,
) -> list[tuple[float, float, float, float]]:
    cascades: list[tuple[str, Any]] = []
    for filename, cascade in (
        ("haarcascade_frontalface_alt2.xml", _load_face_cascade_alt2()),
        ("haarcascade_frontalface_default.xml", _load_face_cascade()),
        ("haarcascade_frontalface_alt.xml", _load_face_cascade_alt()),
        ("haarcascade_profileface.xml", _load_face_cascade_profile()),
    ):
        if cascade is not None:
            cascades.append((filename, cascade))
    if not cascades:
        return []
    min_side = max(16, int(round(min(width, height) * 0.04)))
    detections: list[tuple[int, tuple[float, float, float, float]]] = []
    mirrored_gray: Any = None
    for cascade_index, (filename, cascade) in enumerate(cascades):
        sources: list[tuple[Any, bool]] = [(gray, False)]
        if "profileface" in filename.casefold():
            if mirrored_gray is None:
                flip = getattr(cv2, "flip", None)
                if callable(flip):
                    try:
                        mirrored_gray = cv2.flip(gray, 1)
                    except Exception:  # noqa: BLE001 - no mirrored profile
                        mirrored_gray = gray
                else:
                    mirrored_gray = gray
            if mirrored_gray is not None:
                sources.append((mirrored_gray, True))
        for source_gray, mirrored in sources:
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
                    fx, fy, fw, fh = (
                        float(value) for value in face[:4]
                    )
                except (TypeError, ValueError, IndexError):
                    continue
                if fw <= 0.0 or fh <= 0.0:
                    continue
                if mirrored:
                    fx = float(width) - fx - fw
                if _finite_box_geometry(
                    fx,
                    fy,
                    fw,
                    fh,
                    width,
                    height,
                ) is None:
                    continue
                detections.append((cascade_index, (fx, fy, fw, fh)))
    if not detections:
        return []
    eye_cascades = _load_eye_cascades()
    scored: list[tuple[float, tuple[float, float, float, float]]] = []
    for _cascade_index, box in detections:
        bx, by, bw_px, bh_px = box
        geometry = _finite_box_geometry(
            bx,
            by,
            bw_px,
            bh_px,
            width,
            height,
        )
        if geometry is None:
            continue
        _cx, _cy, norm_w, norm_h, _aspect, _area = geometry
        support = {
            other_index
            for other_index, other_box in detections
            if _box_iou(box, other_box) >= 0.40
        }
        consensus = max(0, len(support) - 1) * 2.0
        eyes = _eye_count_in_box(gray, box, eye_cascades)
        eye_bonus = 3.5 if eyes >= 2 else 2.5 if eyes >= 1 else 0.0
        score = min(2.0, norm_w * norm_h * 8.0) + consensus + eye_bonus
        scored.append((float(score), box))
    scored.sort(key=lambda item: (-item[0], -(item[1][2] * item[1][3])))
    return [box for _score, box in scored]


def _normalized_face(
    x: float,
    y: float,
    w: float,
    h: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float]:
    return (
        (x + w / 2.0) / float(width),
        (y + h / 2.0) / float(height),
        w / float(width),
        h / float(height),
    )


def _detect_corner_face(
    cv2: Any,
    gray: Any,
    width: int,
    height: int,
    cascades: tuple[Any | None, ...],
) -> tuple[float, float, float, float] | None:
    """Scan the four corner quadrants (36% x 42%, upscaled 1.5x)."""
    quadrant_w = max(1, int(round(width * 0.36)))
    quadrant_h = max(1, int(round(height * 0.42)))
    upscale = 1.5
    upscale_w = max(1, int(round(quadrant_w * upscale)))
    upscale_h = max(1, int(round(quadrant_h * upscale)))
    interpolation = getattr(cv2, "INTER_LINEAR", 1)
    best: tuple[float, float, float, float] | None = None
    best_area = 0.0
    corners = (
        (0, 0),
        (width - quadrant_w, 0),
        (0, height - quadrant_h),
        (width - quadrant_w, height - quadrant_h),
    )
    for offset_x, offset_y in corners:
        crop = gray[
            offset_y : offset_y + quadrant_h,
            offset_x : offset_x + quadrant_w,
        ]
        if getattr(crop, "size", 0) == 0:
            continue
        upscaled = cv2.resize(
            crop,
            (upscale_w, upscale_h),
            interpolation=interpolation,
        )
        for face in _detect_faces(upscaled, cascades):
            fx, fy, fw, fh = (float(value) for value in face)
            mapped_x = offset_x + fx / upscale
            mapped_y = offset_y + fy / upscale
            mapped_w = fw / upscale
            mapped_h = fh / upscale
            area = mapped_w * mapped_h
            if area > best_area:
                best_area = area
                best = (mapped_x, mapped_y, mapped_w, mapped_h)
    return best


def _detect_face(cv2: Any, frame: Any) -> tuple[float, float, float, float, bool]:
    if not has_haar_cascade_support(cv2):
        warn_opencv_cascade_unavailable("scene_map_face")
        return 0.5, 0.5, 0.0, 0.0, False
    frame = _downscale_frame(cv2, frame)
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0:
        return 0.5, 0.5, 0.0, 0.0, False
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    clahe_factory = getattr(cv2, "createCLAHE", None)
    if clahe_factory is not None:
        try:
            clahe = clahe_factory(clipLimit=2.0, tileGridSize=(8, 8))
            gray = clahe.apply(gray)
        except Exception:  # noqa: BLE001 - raw grayscale fallback
            pass
    scored = _detect_scored_boxes(cv2, gray, width, height)
    if scored:
        x, y, w, h = scored[0]
        cx, cy, bw, bh = _normalized_face(x, y, w, h, width, height)
        return cx, cy, bw, bh, True
    cascades = (
        _load_face_cascade_alt2(),
        _load_face_cascade(),
        _load_face_cascade_alt(),
        _load_face_cascade_profile(),
    )
    corner = _detect_corner_face(cv2, gray, width, height, cascades)
    if corner is not None:
        x, y, w, h = corner
        cx, cy, bw, bh = _normalized_face(x, y, w, h, width, height)
        return cx, cy, bw, bh, True
    return 0.5, 0.5, 0.0, 0.0, False


def _edge_density(cv2: Any, frame: Any) -> float:
    frame = _downscale_frame(cv2, frame)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    if edges.size == 0:
        return 0.0
    return float((edges > 0).mean())


def _rgb_array(frame: Any) -> np.ndarray | None:
    try:
        array = np.asarray(frame, dtype=np.float32)
    except (TypeError, ValueError):
        return None
    if array.ndim != 3 or array.shape[2] < 3:
        return None
    if array.shape[0] <= 0 or array.shape[1] <= 0:
        return None
    return array[:, :, :3]


def _numpy_edge_density(rgb: np.ndarray) -> float:
    red = rgb[:, :, 0]
    green = rgb[:, :, 1]
    blue = rgb[:, :, 2]
    gray = 0.299 * red + 0.587 * green + 0.114 * blue
    grad_x = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    grad_y = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    magnitude = grad_x + grad_y
    peak = float(magnitude.max())
    if not np.isfinite(peak) or peak <= 1e-6:
        return 0.0
    threshold = max(8.0, peak * 0.15)
    return float((magnitude > threshold).mean())


def _numpy_saliency_detection(
    rgb: np.ndarray,
) -> tuple[float, float, float, float, bool] | None:
    """Estimate speaker/face centroid from RGB skin + edge saliency."""
    height, width = rgb.shape[:2]
    if width <= 0 or height <= 0:
        return None
    red = rgb[:, :, 0]
    green = rgb[:, :, 1]
    blue = rgb[:, :, 2]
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
    gray = 0.299 * red + 0.587 * green + 0.114 * blue
    grad_x = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    grad_y = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    gradient = grad_x + grad_y
    grad_peak = float(gradient.max())
    if not np.isfinite(grad_peak):
        grad_peak = 0.0
    skin_fraction = float(skin.mean()) if skin.size else 0.0
    if grad_peak < 6.0 and skin_fraction < 0.004:
        return None
    row_start = max(0, min(height - 1, int(round(height * 0.10))))
    row_end = max(row_start + 1, min(height, int(round(height * 0.65)) + 1))
    band = np.zeros((height, width), dtype=np.float32)
    band[row_start:row_end, :] = 1.0
    edge_weight = (
        gradient / max(grad_peak, 1.0) if grad_peak > 0.0 else gradient
    )
    weights = band * (
        skin.astype(np.float32) * 3.0 + np.clip(edge_weight, 0.0, 1.0)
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
    active_cols = np.nonzero(col_weights > max(col_weights.max() * 0.12, 1e-6))[0]
    active_rows = np.nonzero(row_weights > max(row_weights.max() * 0.12, 1e-6))[0]
    if active_cols.size:
        bw = float(active_cols[-1] - active_cols[0] + 1) / float(width)
    else:
        bw = 0.25
    if active_rows.size:
        bh = float(active_rows[-1] - active_rows[0] + 1) / float(height)
    else:
        bh = 0.30
    if not (0.10 <= bw <= 0.65 and 0.10 <= bh <= 0.75):
        return None
    cx = min(0.90, max(0.10, cx_px / float(width)))
    cy = min(1.0, max(0.0, cy_px / float(height)))
    return (
        round(cx, 6),
        round(cy, 6),
        round(bw, 6),
        round(bh, 6),
        True,
    )


def build_scene_map(
    base_timeline: BaseTimeline,
    output_path: Path,
) -> SceneMap:
    """Analyze each edited ``V1`` segment with OpenCV + FFmpeg RGB fallback.

    Samples the source frame at each segment midpoint, detects the
    largest face (Haar cascade) or falls back to a pure-NumPy skin/edge
    saliency estimator on binary FFmpeg RGB frames, and classifies
    screen-recording segments.
    """
    try:
        cv2: Any | None = _import_cv2()
    except CoreMediaError:
        cv2 = None
    if cv2 is not None and not has_haar_cascade_support(cv2):
        warn_opencv_cascade_unavailable("scene_map")
    profile = base_timeline.profile
    fps = profile.fps_num / max(1, profile.fps_den)
    video_track = next(
        (track for track in base_timeline.tracks if track.name == "V1" and track.kind == "video"),
        next(
            (track for track in base_timeline.tracks if track.kind == "video"),
            None,
        ),
    )
    if video_track is None or not video_track.clips:
        scene_map = SceneMap(source_video=str(base_timeline.source_video))
        write_json_atomic(Path(output_path), scene_map)
        return scene_map
    source_video = Path(str(base_timeline.source_video)).expanduser()
    capture: Any | None = None
    if cv2 is not None:
        capture_factory = getattr(cv2, "VideoCapture", None)
        if callable(capture_factory):
            try:
                candidate_capture = capture_factory(str(source_video))
                opened_fn = getattr(candidate_capture, "isOpened", None)
                if callable(opened_fn):
                    if opened_fn():
                        capture = candidate_capture
                    else:
                        release = getattr(candidate_capture, "release", None)
                        if callable(release):
                            release()
                else:
                    capture = candidate_capture
            except Exception:  # noqa: BLE001 - FFmpeg fallback takes over
                capture = None
    segments: list[SceneSegment] = []
    try:
        ordered = sorted(video_track.clips, key=lambda clip: clip.timeline_in_frame)
        for clip in ordered:
            edited_start = clip.timeline_in_frame / fps
            source_start = clip.source_in_frame / fps
            duration_sec = clip.duration_frames / fps
            if duration_sec <= 8.0:
                sample_offsets = [max(0, clip.duration_frames // 2)]
            else:
                sample_offsets = []
                rel_sec = 2.25
                while rel_sec < duration_sec:
                    sample_offsets.append(
                        min(
                            clip.duration_frames - 1,
                            int(round(rel_sec * fps)),
                        )
                    )
                    rel_sec += 4.5
            samples: list[dict[str, float]] = []
            for offset in sample_offsets:
                frame: Any | None = None
                frame_is_rgb = False
                if capture is not None and cv2 is not None:
                    try:
                        capture.set(
                            cv2.CAP_PROP_POS_FRAMES,
                            int(clip.source_in_frame + offset),
                        )
                        ok, candidate = capture.read()
                        if ok and candidate is not None:
                            frame = candidate
                    except Exception:  # noqa: BLE001 - FFmpeg fallback
                        frame = None
                if frame is None:
                    decoded = decode_video_frame_rgb(
                        source_video,
                        (clip.source_in_frame + offset) / fps,
                    )
                    if decoded is not None:
                        frame = decoded
                        frame_is_rgb = True
                if frame is None:
                    cx_i, cy_i, bw_i, bh_i, face_i = (
                        0.5,
                        0.5,
                        0.0,
                        0.0,
                        False,
                    )
                    density_i = 0.0
                elif cv2 is not None:
                    bgr_frame = (
                        np.asarray(frame)[:, :, ::-1].copy()
                        if frame_is_rgb
                        else frame
                    )
                    analysis_frame = _downscale_frame(cv2, bgr_frame)
                    try:
                        cx_i, cy_i, bw_i, bh_i, face_i = _detect_face(
                            cv2,
                            analysis_frame,
                        )
                    except Exception:  # noqa: BLE001 - NumPy fallback
                        cx_i, cy_i, bw_i, bh_i, face_i = (
                            0.5,
                            0.5,
                            0.0,
                            0.0,
                            False,
                        )
                    try:
                        density_i = _edge_density(cv2, analysis_frame)
                    except Exception:  # noqa: BLE001 - NumPy fallback
                        rgba = _rgb_array(
                            np.asarray(frame)
                            if frame_is_rgb
                            else np.asarray(frame)[:, :, ::-1]
                        )
                        density_i = (
                            _numpy_edge_density(rgba)
                            if rgba is not None
                            else 0.0
                        )
                    if not face_i:
                        rgb_frame = _rgb_array(
                            np.asarray(frame)
                            if frame_is_rgb
                            else np.asarray(frame)[:, :, ::-1]
                        )
                        saliency = (
                            _numpy_saliency_detection(rgb_frame)
                            if rgb_frame is not None
                            else None
                        )
                        if saliency is not None:
                            cx_i, cy_i, bw_i, bh_i, face_i = saliency
                else:
                    rgb_frame = _rgb_array(
                        np.asarray(frame)
                        if frame_is_rgb
                        else np.asarray(frame)[:, :, ::-1]
                    )
                    if rgb_frame is None:
                        cx_i, cy_i, bw_i, bh_i, face_i = (
                            0.5,
                            0.5,
                            0.0,
                            0.0,
                            False,
                        )
                        density_i = 0.0
                    else:
                        saliency = _numpy_saliency_detection(rgb_frame)
                        if saliency is not None:
                            cx_i, cy_i, bw_i, bh_i, face_i = saliency
                        else:
                            cx_i, cy_i, bw_i, bh_i, face_i = (
                                0.5,
                                0.5,
                                0.0,
                                0.0,
                                False,
                            )
                        density_i = _numpy_edge_density(rgb_frame)
                corner_i, screen_i = _classify_segment(
                    cx=cx_i,
                    cy=cy_i,
                    bw=bw_i,
                    has_face=face_i,
                    edge_density=density_i,
                )
                samples.append(
                    {
                        "rel_sec": offset / fps,
                        "cx": float(cx_i),
                        "cy": float(cy_i),
                        "bw": float(bw_i),
                        "bh": float(bh_i),
                        "has_face": 1.0 if face_i else 0.0,
                        "in_corner": 1.0 if corner_i else 0.0,
                        "is_screen": 1.0 if screen_i else 0.0,
                        "density": float(density_i),
                    }
                )
            # Group consecutive samples by screen-recording flag;
            # group bounds sit at midpoints between sample instants.
            groups: list[list[dict[str, float]]] = []
            for sample in samples:
                if groups and groups[-1][-1]["is_screen"] == sample["is_screen"]:
                    groups[-1].append(sample)
                else:
                    groups.append([sample])
            boundaries = [0.0]
            for left, right in zip(groups, groups[1:], strict=False):
                boundaries.append((left[-1]["rel_sec"] + right[0]["rel_sec"]) / 2.0)
            boundaries.append(duration_sec)
            for group_index, group in enumerate(groups):
                rel_start = boundaries[group_index]
                rel_end = boundaries[group_index + 1]
                face_samples = [item for item in group if item["has_face"]]
                if face_samples:
                    medoid = min(
                        face_samples,
                        key=lambda candidate: sum(
                            math.hypot(
                                float(candidate["cx"]) - float(other["cx"]),
                                float(candidate["cy"]) - float(other["cy"]),
                            )
                            for other in face_samples
                        ),
                    )
                    inliers = [
                        item
                        for item in face_samples
                        if math.hypot(
                            float(item["cx"]) - float(medoid["cx"]),
                            float(item["cy"]) - float(medoid["cy"]),
                        )
                        <= 0.22
                    ] or face_samples
                    cx_g = statistics.median(item["cx"] for item in inliers)
                    cy_g = statistics.median(item["cy"] for item in inliers)
                    bw_g = statistics.median(item["bw"] for item in inliers)
                    bh_g = statistics.median(item["bh"] for item in inliers)
                else:
                    cx_g, cy_g, bw_g, bh_g = 0.5, 0.5, 0.0, 0.0
                segments.append(
                    SceneSegment(
                        start_sec=round(float(edited_start + rel_start), 6),
                        end_sec=round(float(edited_start + rel_end), 6),
                        source_start_sec=round(float(source_start + rel_start), 6),
                        source_end_sec=round(float(source_start + rel_end), 6),
                        cx=round(float(cx_g), 6),
                        cy=round(float(cy_g), 6),
                        bw=round(float(bw_g), 6),
                        bh=round(float(bh_g), 6),
                        has_face=bool(face_samples),
                        in_corner=any(item["in_corner"] for item in group),
                        is_screen_recording=bool(group[0]["is_screen"]),
                        edge_density=round(
                            float(statistics.median(item["density"] for item in group)),
                            6,
                        ),
                    )
                )
    finally:
        if capture is not None:
            release = getattr(capture, "release", None)
            if callable(release):
                release()
    (
        dominant_speaker_x,
        dominant_speaker_y,
        screen_recording_ratio,
    ) = _scene_summary(segments)
    scene_map = SceneMap(
        source_video=str(base_timeline.source_video),
        segments=segments,
        dominant_speaker_x=dominant_speaker_x,
        dominant_speaker_y=dominant_speaker_y,
        screen_recording_ratio=screen_recording_ratio,
    )
    write_json_atomic(Path(output_path), scene_map)
    return scene_map


def scene_map_cache_key(
    base_timeline: BaseTimeline,
    *,
    source_fingerprint: str = "",
    version: str = "scene_map_v2",
) -> str:
    """Deterministic content key for one edited timeline's scene analysis."""
    profile = base_timeline.profile
    fps = profile.fps_num / max(1, profile.fps_den)
    video_track = next(
        (
            track
            for track in base_timeline.tracks
            if track.name == "V1" and track.kind == "video"
        ),
        next(
            (track for track in base_timeline.tracks if track.kind == "video"),
            None,
        ),
    )
    clips: list[list[object]] = []
    if video_track is not None:
        for clip in sorted(
            video_track.clips,
            key=lambda item: (item.timeline_in_frame, item.source_in_frame),
        ):
            clips.append(
                [
                    int(clip.timeline_in_frame),
                    int(clip.source_in_frame),
                    int(clip.duration_frames),
                ]
            )
    fingerprint = str(source_fingerprint or "").strip()
    source_path = Path(str(base_timeline.source_video or "")).expanduser()
    source_meta: dict[str, object]
    if fingerprint:
        source_meta = {"fingerprint": fingerprint}
    else:
        try:
            stat = source_path.stat()
            source_meta = {
                "source_name": source_path.name,
                "size": int(stat.st_size),
                "mtime_ns": int(stat.st_mtime_ns),
            }
        except OSError:
            source_meta = {"source_path": str(source_path)}
    params = {
        "profile": {
            "width": int(profile.width),
            "height": int(profile.height),
            "fps_num": int(profile.fps_num),
            "fps_den": int(profile.fps_den),
            "fps": round(float(fps), 6),
        },
        "source": source_meta,
        "clips": clips,
    }
    return compute_artifact_key("scene_map", params, version=version)


def _is_valid_scene_map_file(path: Path) -> bool:
    try:
        payload = read_json_model(Path(path), SceneMap)
    except (OSError, ValueError):
        return False
    return payload.schema_version == 1


def build_scene_map_cached(
    base_timeline: BaseTimeline,
    output_path: Path | str,
    *,
    cache_dir: Path | str | None = None,
    source_fingerprint: str = "",
) -> SceneMap:
    """Build or reuse a content-addressed scene map and materialize it."""
    output = Path(output_path).expanduser()
    if cache_dir is None:
        return build_scene_map(base_timeline, output)
    key = scene_map_cache_key(
        base_timeline,
        source_fingerprint=source_fingerprint,
    )
    cached = get_or_build_artifact(
        cache_dir,
        key,
        lambda staging: build_scene_map(base_timeline, Path(staging)),
        suffix=".json",
        validator=_is_valid_scene_map_file,
        materialize_to=output,
        copy_fallback=True,
    )
    if cached.is_file():
        try:
            return read_json_model(cached, SceneMap)
        except (OSError, ValueError):
            pass
    # Fail-closed fallback if a cache hit was somehow unreadable.
    return build_scene_map(base_timeline, output)


def load_scene_map(
    source: JobState | Path | str,
) -> SceneMap | None:
    """Load a scene map from a job or direct path; ``None`` if absent."""
    if isinstance(source, JobState):
        if not source.scene_map_path:
            return None
        target = Path(source.scene_map_path).expanduser()
        if not target.is_absolute():
            target = Path(source.project_dir).expanduser() / target
        if not target.is_file():
            return None
        return read_json_model(target, SceneMap)
    path = Path(source).expanduser()
    if not path.is_file():
        return None
    import json as _json

    try:
        payload = _json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if isinstance(payload, dict) and ("job_id" in payload or "scene_map_path" in payload):
        try:
            job = JobState.model_validate(payload)
        except Exception:  # noqa: BLE001 - sniffing only
            return None
        return load_scene_map(job)
    try:
        return SceneMap.model_validate(payload)
    except Exception:  # noqa: BLE001 - sniffing only
        return None
