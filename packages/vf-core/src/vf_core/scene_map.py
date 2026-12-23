"""Per-segment face/screen analysis of the edited timeline."""

from __future__ import annotations

import statistics
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import JobState, read_json_model, write_json_atomic
from .envelope import BaseTimeline
from .ffmpeg import CoreMediaError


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
    classifier = getattr(cv2, "CascadeClassifier", None)
    data = getattr(cv2, "data", None)
    haar_dir = getattr(data, "haarcascades", None)
    if classifier is None or not haar_dir:
        return None
    cascade_path = Path(haar_dir) / filename
    if not cascade_path.is_file():
        return None
    cascade = classifier(str(cascade_path))
    if cascade.empty():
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
    frame = _downscale_frame(cv2, frame)
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0:
        return 0.5, 0.5, 0.0, 0.0, False
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    clahe_factory = getattr(cv2, "createCLAHE", None)
    if clahe_factory is not None:
        clahe = clahe_factory(clipLimit=2.0, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
    cascades = (_load_face_cascade_alt2(), _load_face_cascade())
    faces = _detect_faces(gray, cascades)
    if faces:
        x, y, w, h = max(faces, key=lambda box: int(box[2]) * int(box[3]))
        cx, cy, bw, bh = _normalized_face(float(x), float(y), float(w), float(h), width, height)
        return cx, cy, bw, bh, True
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


def build_scene_map(
    base_timeline: BaseTimeline,
    output_path: Path,
) -> SceneMap:
    """Analyze each edited ``V1`` segment with one light OpenCV pass.

    Samples the source frame at each segment midpoint, detects the
    largest face (Haar cascade) and edge density, and classifies
    screen-recording segments. The capture handle is always
    released. Raises ``CoreMediaError("opencv_unavailable")`` when
    OpenCV is not installed.
    """
    cv2 = _import_cv2()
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
    capture = cv2.VideoCapture(str(base_timeline.source_video))
    segments: list[SceneSegment] = []
    try:
        if not capture.isOpened():
            raise CoreMediaError(
                "scene_map_video_unreadable",
                code="scene_map_video_unreadable",
            )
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
                capture.set(
                    cv2.CAP_PROP_POS_FRAMES,
                    int(clip.source_in_frame + offset),
                )
                ok, frame = capture.read()
                if not ok or frame is None:
                    cx_i, cy_i, bw_i, bh_i, face_i = (
                        0.5,
                        0.5,
                        0.0,
                        0.0,
                        False,
                    )
                    density_i = 0.0
                else:
                    analysis_frame = _downscale_frame(cv2, frame)
                    cx_i, cy_i, bw_i, bh_i, face_i = _detect_face(
                        cv2,
                        analysis_frame,
                    )
                    density_i = _edge_density(cv2, analysis_frame)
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
                    cx_g = statistics.median(item["cx"] for item in face_samples)
                    cy_g = statistics.median(item["cy"] for item in face_samples)
                    bw_g = statistics.median(item["bw"] for item in face_samples)
                    bh_g = statistics.median(item["bh"] for item in face_samples)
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
        capture.release()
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
