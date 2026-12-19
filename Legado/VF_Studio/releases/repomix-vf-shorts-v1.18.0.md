This file is a merged representation of a subset of the codebase, containing specifically included files and files not matching ignore patterns, combined into a single document by Repomix.

# File Summary

## Purpose
This file contains a packed representation of a subset of the repository's contents that is considered the most important context.
It is designed to be easily consumable by AI systems for analysis, code review,
or other automated processes.

## File Format
The content is organized as follows:
1. This summary section
2. Repository information
3. Directory structure
4. Repository files (if enabled)
5. Multiple file entries, each consisting of:
  a. A header with the file path (## File: path/to/file)
  b. The full contents of the file in a code block

## Usage Guidelines
- This file should be treated as read-only. Any changes should be made to the
  original repository files, not this packed version.
- When processing this file, use the file path to distinguish
  between different files in the repository.
- Be aware that this file may contain sensitive information. Handle it with
  the same level of security as you would the original repository.
- Pay special attention to the Repository Description. These contain important context and guidelines specific to this project.

## Notes
- Some files may have been excluded based on .gitignore rules and Repomix's configuration
- Binary files are not included in this packed representation. Please refer to the Repository Structure section for a complete list of file paths, including binary files
- Only files matching these patterns are included: vf-shorts/src/**/*.py, vf-shorts/tests/**/*.py, vf-shorts/pyproject.toml, vf-shorts/README.md, vf-shorts/AGENTS.md, vf-shorts/*.bat
- Files matching these patterns are excluded: releases/**, TesteRapido/**, .venv/**, **/__pycache__/**
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded

# User Provided Header
# vf-studio — repomix vf-shorts v1.18.0 (pacote completo: src + tests + docs)

# Directory Structure
````
vf-shorts/
  src/
    vf_shorts/
      __init__.py
      cli.py
      face_tracker.py
      hook_selector.py
      mcp_server.py
      models.py
      pipeline.py
      setup_local.py
  tests/
    test_shorts_phase1_hooks_and_tracker.py
    test_shorts_phase2_kdenlive_e2e.py
    test_shorts_phase3_mcp_cli_setup.py
  AGENTS.md
  instalar_vf_shorts.bat
  preparar_pasta_vf_shorts.bat
  pyproject.toml
  README.md
````

# Files

## File: vf-shorts/src/vf_shorts/__init__.py
````python
"""9:16 Shorts projects with face tracking and split-screen."""

__version__ = "1.18.0"
````

## File: vf-shorts/src/vf_shorts/cli.py
````python
"""Command line interface for vf-shorts."""

from __future__ import annotations

import argparse
import json
from typing import Any

from vf_core.env import configure_clean_cli

configure_clean_cli()

from .mcp_server import (  # noqa: E402
    shorts_create_impl,
    shorts_health_impl,
    shorts_locate_phrase_impl,
    shorts_render_impl,
    shorts_suggest_hooks_impl,
)


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-shorts")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health")

    hooks_parser = subparsers.add_parser("suggest-hooks")
    hooks_parser.add_argument("--job-state", default="")
    hooks_parser.add_argument("--video", default="")
    hooks_parser.add_argument("--transcript", default="")
    hooks_parser.add_argument("--max-hooks", type=int, default=5)
    hooks_parser.add_argument("--min-duration", type=float, default=25.0)
    hooks_parser.add_argument("--max-duration", type=float, default=55.0)

    create_parser = subparsers.add_parser("create")
    create_parser.add_argument("--output-dir", required=True)
    create_parser.add_argument("--start", type=float, required=True)
    create_parser.add_argument("--end", type=float, required=True)
    create_parser.add_argument("--job-state", default="")
    create_parser.add_argument("--video", default="")
    create_parser.add_argument("--transcript", default="")
    create_parser.add_argument(
        "--layout",
        choices=(
            "full_face",
            "split_screen",
            "screen_speaker_split",
            "faceless_broll",
        ),
        default="full_face",
    )
    create_parser.add_argument("--bottom-media", default="")
    create_parser.add_argument(
        "--bottom-media-paths",
        default="",
        help="comma-separated rotating bottom media paths",
    )
    create_parser.add_argument("--bottom-start", type=float, default=0.0)
    create_parser.add_argument(
        "--bottom-fit-mode",
        choices=("cover", "blur_bg"),
        default="cover",
    )
    create_parser.add_argument("--subtitle", default="")
    create_parser.add_argument(
        "--track-face",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    create_parser.add_argument("--split-ratio", type=float, default=0.50)
    create_parser.add_argument("--max-loop-repeats", type=float, default=None)
    create_parser.add_argument(
        "--generate-qa-sheet", action="store_true"
    )
    create_parser.add_argument(
        "--qa-timeout", type=float, default=0.0
    )
    create_parser.add_argument(
        "--speaker-x", type=float, default=None, dest="speaker_x"
    )
    create_parser.add_argument("--short-name", default="short_01")

    locate_parser = subparsers.add_parser("locate-phrase")
    locate_parser.add_argument("job_state")
    locate_parser.add_argument("query")
    locate_parser.add_argument("--near-sec", type=float, default=None)
    locate_parser.add_argument("--max-matches", type=int, default=5)
    locate_parser.add_argument(
        "--which", choices=("edited", "source"), default="edited"
    )

    render_parser = subparsers.add_parser("render")
    render_parser.add_argument("kdenlive_path")
    render_parser.add_argument("output_mp4", nargs="?", default="")
    render_parser.add_argument(
        "--mode",
        choices=("preview", "final"),
        default="final",
    )
    render_parser.add_argument("--cpu", action="store_true")
    render_parser.add_argument(
        "--no-auto-suffix",
        action="store_true",
    )

    args = parser.parse_args(argv)
    if args.command == "health":
        return _print(shorts_health_impl(""))
    if args.command == "suggest-hooks":
        return _print(
            shorts_suggest_hooks_impl(
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                max_hooks=args.max_hooks,
                min_duration_sec=args.min_duration,
                max_duration_sec=args.max_duration,
            )
        )
    if args.command == "create":
        return _print(
            shorts_create_impl(
                output_dir=args.output_dir,
                start_sec=args.start,
                end_sec=args.end,
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                layout=args.layout,
                bottom_media_path=args.bottom_media,
                bottom_media_paths=(
                    [
                        item.strip()
                        for item in args.bottom_media_paths.split(",")
                        if item.strip()
                    ]
                    or None
                ),
                bottom_media_start_sec=args.bottom_start,
                bottom_fit_mode=args.bottom_fit_mode,
                subtitle_ass_path=args.subtitle,
                track_face=args.track_face,
                speaker_x_hint=args.speaker_x,
                generate_qa_sheet=args.generate_qa_sheet,
                qa_timeout_sec=args.qa_timeout,
                split_ratio=args.split_ratio,
                max_loop_repeats=args.max_loop_repeats,
                short_name=args.short_name,
            )
        )
    if args.command == "locate-phrase":
        return _print(
            shorts_locate_phrase_impl(
                job_state_path=args.job_state,
                query=args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
                which=args.which,
            )
        )
    if args.command == "render":
        return _print(
            shorts_render_impl(
                kdenlive_path=args.kdenlive_path,
                output_mp4_path=args.output_mp4,
                mode=args.mode,
                use_nvenc=not args.cpu,
                auto_suffix_if_locked=not args.no_auto_suffix,
            )
        )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-shorts/src/vf_shorts/face_tracker.py
````python
"""OpenCV multi-stage speaker tracking and smoothed cover-crop keyframes."""

from __future__ import annotations

import os
import statistics
import subprocess
import tempfile
import time
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from vf_core.ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_media,
)
from vf_core.progress import TaskProgress, compute_task_timeout

from .models import FaceTrackPoint

DEADZONE_FRAC = 0.09
EMA_ALPHA = 0.25
MAX_KEYFRAMES = 25
TRACKING_FACE = "haar_face"
TRACKING_CORNER = "corner_facecam"
TRACKING_UPPERBODY = "haar_upperbody"
TRACKING_MOTION = "motion_centroid"
TRACKING_MANUAL = "manual_hint"
TRACKING_SKIN = "skin_region"
TRACKING_CENTERED = "centered_fallback"

_CASCADE_FILES = {
    "alt2": "haarcascade_frontalface_alt2.xml",
    "default": "haarcascade_frontalface_default.xml",
    "profile": "haarcascade_profileface.xml",
    "upperbody": "haarcascade_upperbody.xml",
}


@lru_cache(maxsize=8)
def _load_cascade_cached(filename: str, classifier: Any) -> Any:
    try:
        cascade = classifier(
            os.path.join(cv2.data.haarcascades, filename)
        )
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
    detectors = {
        stage: _load_cascade(filename)
        for stage, filename in _CASCADE_FILES.items()
    }
    return detectors, ffmpeg


def _validate_hint(speaker_x_hint: float | None) -> float | None:
    if speaker_x_hint is None:
        return None
    hint = float(speaker_x_hint)
    if not 0.0 <= hint <= 1.0:
        raise ValueError("invalid_speaker_x_hint")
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
    faces = cascade.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=4,
        minSize=(40, 40),
    )
    return _largest_rect(faces)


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


def _motion_centroid(
    previous_gray: Any,
    gray: Any,
) -> tuple[float, float] | None:
    """Centroid of inter-frame motion in the upper 65% band."""
    height, width = gray.shape[:2]
    if width <= 0 or height <= 0:
        return None
    region_h = max(1, int(height * 0.65))
    diff = cv2.absdiff(gray[:region_h], previous_gray[:region_h])
    _threshold, mask = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
    changed = cv2.countNonZero(mask)
    minimum = max(50, int(region_h * width * 0.0005))
    if changed < minimum:
        return None
    moments = cv2.moments(mask)
    total = float(moments.get("m00", 0.0) or 0.0)
    if total <= 0:
        return None
    cx = float(moments["m10"]) / total / width
    cy = float(moments["m01"]) / total / height
    return min(0.80, max(0.20, cx)), min(1.0, max(0.0, cy))


def _detect_skin_region(image: Any) -> tuple[float, float] | None:
    """Largest skin-tone cluster centroid in the upper 70% band.

    YCrCb skin range (Cr 133-173, Cb 77-127); requires the largest
    blob to cover at least 1% of the searched region.
    """
    height, width = image.shape[:2]
    if width <= 0 or height <= 0:
        return None
    region_h = max(1, int(height * 0.7))
    region = image[:region_h]
    converted = cv2.cvtColor(region, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(
        converted, (0, 133, 77), (255, 173, 127)
    )
    kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (5, 5)
    )
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, kernel, iterations=2
    )
    contours, _hier = cv2.findContours(
        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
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


def _extract_frames_fallback(
    source: Path,
    ffmpeg: str,
    *,
    source_start_sec: float,
    sample_fps: float,
    expected_frames: int,
) -> list[tuple[int, Any]]:
    """Extract a whole segment of raw BGR frames in one spawn."""
    frames: list[tuple[int, Any]] = []
    try:
        probe = probe_media(source)
    except CoreMediaError:
        return frames
    orig_w, orig_h = int(probe.width), int(probe.height)
    if orig_w <= 0 or orig_h <= 0 or sample_fps <= 0:
        return frames
    if expected_frames < 1:
        expected_frames = 1
    scaled_w = 960
    scaled_h = max(2, int(round(orig_h * scaled_w / orig_w / 2)) * 2)
    frame_bytes = scaled_w * scaled_h * 3
    duration_sec = expected_frames / float(sample_fps)
    command = [
        ffmpeg,
        "-nostdin",
        "-y",
        "-ss",
        f"{max(0.0, source_start_sec):.6f}",
        "-t",
        f"{duration_sec:.6f}",
        "-i",
        str(source),
        "-vf",
        f"fps={sample_fps},scale=960:-2",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-",
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=600,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return frames
    if completed.returncode != 0:
        return frames
    raw = completed.stdout or b""
    count = min(expected_frames, len(raw) // frame_bytes)
    for index in range(count):
        chunk = raw[index * frame_bytes : (index + 1) * frame_bytes]
        image = np.frombuffer(
            chunk, dtype=np.uint8
        ).reshape(scaled_h, scaled_w, 3).copy()
        frames.append((index, image))
    return frames


def _read_frames_cv2(
    source: Path,
    source_start_sec: float,
    source_end_sec: float,
    sample_fps: float,
    *,
    deadline: float | None = None,
) -> list[tuple[int, Any]]:
    """Sample frames in RAM via one ``cv2.VideoCapture`` (no PNGs on disk).

    Seeks to ``source_start_sec`` and advances sequentially to each
    sampled frame (``>= 3`` frames wanted by the caller), resized to
    960 px wide like the historical extraction did. Returns ``[]``
    when the capture cannot open
    or read, so the caller falls back to the raw-pipe extractor.
    """
    frames: list[tuple[int, Any]] = []
    if sample_fps <= 0:
        return frames
    duration_sec = max(0.0, float(source_end_sec) - float(source_start_sec))
    expected = max(1, int(round(duration_sec * float(sample_fps))))
    capture = cv2.VideoCapture(str(source))
    try:
        if not capture.isOpened():
            return frames
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        if fps <= 0:
            fps = float(sample_fps)
        start_frame = max(
            0, int(round(float(source_start_sec) * fps))
        )
        capture.set(cv2.CAP_PROP_POS_FRAMES, float(start_frame))
        positioned = int(capture.get(cv2.CAP_PROP_POS_FRAMES) or 0)
        current = positioned if positioned >= 0 else start_frame
        for index in range(expected):
            if deadline is not None and time.monotonic() > deadline:
                break
            target = start_frame + int(
                round(index * fps / float(sample_fps))
            )
            while current < target:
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
                scaled_h = max(
                    1, int(round(height * 960 / width))
                )
                frame = cv2.resize(
                    frame,
                    (960, scaled_h),
                    interpolation=cv2.INTER_AREA,
                )
            frames.append((index, frame.copy()))
        return frames
    except Exception:  # noqa: BLE001 - caller falls back to ffmpeg pipe
        return frames
    finally:
        capture.release()


def _segment_reason(method: str, stats: dict[str, Any]) -> str:
    if int(stats.get("frames_decoded") or 0) <= 0:
        return "no_frames_decoded"
    if float(stats.get("mean_luma") or 0.0) < 12.0:
        return "dark_frame"
    if method == TRACKING_SKIN:
        return "skin_region_fallback"
    if method == TRACKING_CENTERED:
        return "no_detection_centered"
    return "detected"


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
) -> tuple[list[FaceTrackPoint], dict[str, int], dict[str, Any]]:
    points: list[FaceTrackPoint] = []
    counts = {
        TRACKING_FACE: 0,
        TRACKING_CORNER: 0,
        TRACKING_UPPERBODY: 0,
        TRACKING_MOTION: 0,
        TRACKING_SKIN: 0,
    }
    stats: dict[str, Any] = {
        "frames_decoded": 0,
        "mean_luma": 0.0,
        "fallback_used": False,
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
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        # Frames are decoded straight into RAM via VideoCapture; the
        # temporary directory only hosts the progress heartbeat when
        # no progress_dir was given (no frame PNGs are written).
        frames = _read_frames_cv2(
            source,
            source_start_sec,
            source_end_sec,
            sample_fps,
            deadline=deadline,
        )
        if not frames:
            stats["fallback_used"] = True
            frames = _extract_frames_fallback(
                source,
                ffmpeg,
                source_start_sec=source_start_sec,
                sample_fps=sample_fps,
                expected_frames=expected_frames,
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
            raw_gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            luma_total += float(raw_gray.mean())
            gray = clahe.apply(raw_gray)
            rect = _detect_largest(detectors.get("alt2"), gray)
            stage = TRACKING_FACE
            if rect is None:
                rect = _detect_largest(detectors.get("default"), gray)
            if rect is None and detectors.get("profile") is not None:
                rect = _detect_largest(
                    detectors.get("profile"),
                    cv2.flip(gray, 1),
                )
                if rect is not None:
                    rect_x, rect_y, rect_w, rect_h = rect
                    rect = (
                        width - rect_x - rect_w,
                        rect_y,
                        rect_w,
                        rect_h,
                    )
            corner_center: tuple[float, float, float, float] | None = None
            if rect is None:
                corner_center = _detect_corner_facecam(gray, detectors)
                if corner_center is not None:
                    stage = TRACKING_CORNER
            if rect is None and corner_center is None:
                rect = _detect_largest(detectors.get("upperbody"), gray)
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
            elif rect is not None:
                rect_x, rect_y, rect_w, rect_h = rect
                point_cx = min(
                    1.0, max(0.0, (rect_x + rect_w / 2.0) / width)
                )
                point_cy = min(
                    1.0, max(0.0, (rect_y + rect_h / 2.0) / height)
                )
                point_bw = min(1.0, rect_w / width)
                if point_bw < 0.04 and not _is_corner_position(
                    point_cx, point_cy, point_bw
                ):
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
                        in_corner=_is_corner_position(
                            point_cx, point_cy, point_bw
                        ),
                        detected=True,
                    )
                    counts[stage] += 1
            elif previous_gray is not None:
                centroid = _motion_centroid(previous_gray, gray)
                if centroid is not None:
                    motion_cx, motion_cy = centroid
                    point = FaceTrackPoint(
                        time_sec=edited_start_sec + index / sample_fps,
                        cx=motion_cx,
                        cy=motion_cy,
                        detected=True,
                    )
                    counts[TRACKING_MOTION] += 1
            if point is None:
                skin_center = _detect_skin_region(image)
                if skin_center is not None:
                    point = FaceTrackPoint(
                        time_sec=edited_start_sec + index / sample_fps,
                        cx=skin_center[0],
                        cy=skin_center[1],
                        detected=True,
                    )
                    counts[TRACKING_SKIN] += 1
            previous_gray = gray
            if point is not None:
                points.append(point)
        progress.done("face_tracking_done")
    if stats["frames_decoded"]:
        stats["mean_luma"] = round(
            luma_total / int(stats["frames_decoded"]), 6
        )
    return points, counts, stats


def _method_from_counts(counts: dict[str, int]) -> str:
    if counts.get(TRACKING_FACE, 0) > 0:
        return TRACKING_FACE
    if counts.get(TRACKING_CORNER, 0) > 0:
        return TRACKING_CORNER
    if counts.get(TRACKING_UPPERBODY, 0) > 0:
        return TRACKING_UPPERBODY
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
    )
    return points


def track_speaker(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
) -> tuple[list[FaceTrackPoint], str]:
    """Track the speaker over ``[start, end)``; return points + method."""
    hint = _validate_hint(speaker_x_hint)
    if end_sec <= start_sec or sample_fps <= 0:
        return [], TRACKING_CENTERED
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
    source = Path(video_path).expanduser()
    if not source.is_file():
        return [], TRACKING_CENTERED
    loaded = _load_detectors()
    if loaded is None:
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
    )
    return points, _method_from_counts(counts)


def track_speaker_centers(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
) -> list[FaceTrackPoint]:
    """Detect the largest speaker anchor per sampled frame (2 fps)."""
    points, _method = track_speaker(
        video_path,
        start_sec,
        end_sec,
        sample_fps=sample_fps,
        speaker_x_hint=speaker_x_hint,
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
        duration = (
            float(raw_duration)
            if raw_duration is not None
            else end - start
        )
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
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
) -> tuple[list[FaceTrackPoint], str, list[dict[str, Any]]]:
    """Per-segment tracking with a ``segment_tracking`` breakdown.

    Segment order of preference is haar_face -> corner_facecam ->
    haar_upperbody -> motion_centroid -> centered_fallback, applied
    independently per BaseTimeline segment so framing can change
    between full-screen and PIP sources within one Short.
    """
    hint = _validate_hint(speaker_x_hint)
    if sample_fps <= 0:
        return [], TRACKING_CENTERED, []
    segments = [
        values
        for segment in source_segments
        if (values := _segment_values(segment)) is not None
    ]
    if hint is not None:
        hint_points: list[FaceTrackPoint] = []
        segment_tracking: list[dict[str, Any]] = []
        edited_cursor = 0.0
        for seg_index, (
            seg_start,
            seg_end,
            seg_edited,
            seg_duration,
        ) in enumerate(segments):
            edited_start = (
                edited_cursor if seg_edited is None else seg_edited
            )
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
                    "end_sec": round(
                        float(edited_start + seg_duration), 6
                    ),
                    "tracking_method": TRACKING_MANUAL,
                    "frames_decoded": len(seg_points),
                    "mean_luma": 0.0,
                    "reason": "manual_hint",
                    "fallback_used": False,
                    "suggested_speaker_x_hint": hint,
                    "points": len(seg_points),
                    "cx_median": hint,
                }
            )
            edited_cursor = edited_start + seg_duration
        hint_points.sort(key=lambda point: point.time_sec)
        return hint_points, TRACKING_MANUAL, segment_tracking
    source = Path(video_path).expanduser()
    if not source.is_file() or not segments:
        return [], TRACKING_CENTERED, []
    loaded = _load_detectors()
    if loaded is None:
        return [], TRACKING_CENTERED, []
    detectors, ffmpeg = loaded
    points: list[FaceTrackPoint] = []
    total_counts = {
        TRACKING_FACE: 0,
        TRACKING_CORNER: 0,
        TRACKING_UPPERBODY: 0,
        TRACKING_MOTION: 0,
        TRACKING_SKIN: 0,
    }
    segment_tracking = []
    edited_cursor = 0.0
    for seg_index, (
        seg_start,
        seg_end,
        seg_edited,
        seg_duration,
    ) in enumerate(segments):
        edited_start = edited_cursor if seg_edited is None else seg_edited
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
        )
        points.extend(seg_points)
        for key in total_counts:
            total_counts[key] += seg_counts.get(key, 0)
        seg_method = _method_from_counts(seg_counts)
        segment_tracking.append(
            {
                "segment_index": seg_index,
                "start_sec": round(float(edited_start), 6),
                "end_sec": round(
                    float(edited_start + seg_duration), 6
                ),
                "tracking_method": seg_method,
                "frames_decoded": int(seg_stats.get("frames_decoded") or 0),
                "mean_luma": float(seg_stats.get("mean_luma") or 0.0),
                "reason": _segment_reason(seg_method, seg_stats),
                "fallback_used": seg_method == TRACKING_CENTERED,
                "suggested_speaker_x_hint": (
                    round(
                        float(
                            statistics.median(
                                p.cx for p in seg_points
                            )
                        ),
                        3,
                    )
                    if seg_points
                    else 0.5
                ),
                "cx_median": (
                    round(
                        float(
                            statistics.median(
                                p.cx for p in seg_points
                            )
                        ),
                        6,
                    )
                    if seg_points
                    else None
                ),
                "points": len(seg_points),
            }
        )
        edited_cursor = edited_start + seg_duration
    # Fallback segments inherit the Short-wide robust face median
    # instead of jumping to the 0.5 center.
    face_points = [
        point for point in points if point.detected and point.bw > 0
    ]
    if face_points:
        global_cx = float(
            statistics.median(point.cx for point in face_points)
        )
        global_cy = float(
            statistics.median(point.cy for point in face_points)
        )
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
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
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
        timeout_sec=timeout_sec,
        progress_dir=progress_dir,
    )
    return points, method


def track_speaker_centers_from_segments(
    video_path: Path,
    source_segments: Sequence[Any],
    *,
    sample_fps: float = 2.0,
    speaker_x_hint: float | None = None,
) -> list[FaceTrackPoint]:
    """Track faces over real source segments, in edited (Short) time."""
    points, _method = track_speaker_from_segments(
        video_path,
        source_segments,
        sample_fps=sample_fps,
        speaker_x_hint=speaker_x_hint,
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
    crop_w = min(float(source_width), needed_w)
    crop_h = crop_w / aspect
    if crop_h > source_height:
        crop_h = float(source_height)
        crop_w = crop_h * aspect
    crop_w_i = max(1, int(round(crop_w)))
    crop_h_i = max(1, int(round(crop_h)))
    if crop_w_i > source_width:
        crop_w_i = int(source_width)
        crop_h_i = max(1, int(round(crop_w_i / aspect)))
    if crop_h_i > source_height:
        crop_h_i = int(source_height)
        crop_w_i = max(1, int(round(crop_h_i * aspect)))
    face_left = center_x * source_width - face_w / 2.0
    face_right = face_left + face_w
    face_top = center_y * source_height - face_h / 2.0
    face_bottom = face_top + face_h

    def _place(
        ideal: float,
        low_contain: float,
        high_contain: float,
        limit: int,
        size: int,
    ) -> int:
        max_pos = max(0, int(limit) - int(size))
        low = max(0.0, low_contain)
        high = min(float(max_pos), high_contain)
        if low <= high:
            return int(round(min(high, max(low, ideal))))
        return int(round(min(float(max_pos), max(0.0, ideal))))

    crop_x = _place(
        center_x * source_width - crop_w_i / 2.0,
        face_right - crop_w_i,
        face_left,
        int(source_width),
        crop_w_i,
    )
    crop_y = _place(
        center_y * source_height - crop_h_i / 2.0,
        face_bottom - crop_h_i,
        face_top,
        int(source_height),
        crop_h_i,
    )
    crop_x = min(crop_x, max(0, int(source_width) - crop_w_i))
    crop_y = min(crop_y, max(0, int(source_height) - crop_h_i))
    return crop_w_i, crop_h_i, crop_x, crop_y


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
    scale = max(
        target_width / source_width,
        target_height / source_height,
    )
    rect_w = int(round(source_width * scale))
    rect_h = int(round(source_height * scale))
    desired_x = int(round(target_width / 2.0 - anchor_cx * rect_w))
    desired_y = int(round(target_height / 2.0 - anchor_cy * rect_h))
    x = max(target_width - rect_w, min(0, desired_x))
    y = max(target_height - rect_h, min(0, desired_y))
    if bw > 0:
        face_left = (anchor_cx - bw / 2.0) * rect_w
        face_right = (anchor_cx + bw / 2.0) * rect_w
        low = max(target_width - rect_w, -face_left)
        high = min(0, target_width - face_right)
        if low <= high:
            x = min(high, max(low, desired_x))
    if bh > 0:
        face_top = (anchor_cy - bh / 2.0) * rect_h
        face_bottom = (anchor_cy + bh / 2.0) * rect_h
        low = max(target_height - rect_h, -face_top)
        high = min(0, target_height - face_bottom)
        if low <= high:
            y = min(high, max(low, desired_y))
    return {
        "x": int(x),
        "y": int(y),
        "width": int(rect_w),
        "height": int(rect_h),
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
            int(round(index * (len(smoothed) - 1) / (cap - 1)))
            if cap > 1
            else 0
            for index in range(cap)
        }
        smoothed = [
            smoothed[index] for index in sorted(indices)
        ]

    keyframes: list[dict[str, Any]] = []
    for moment, rect in smoothed:
        frame_offset = min(
            duration_frames - 1,
            max(0, int(round(moment * fps_num / fps_den))),
        )
        entry = {"frame_offset": frame_offset, **rect}
        if (
            keyframes
            and keyframes[-1]["frame_offset"] == frame_offset
        ):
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
````

## File: vf-shorts/src/vf_shorts/hook_selector.py
````python
"""Deterministic viral-hook window suggestion for Shorts."""

from __future__ import annotations

import re

from vf_core.contracts import EditedSentence, EditedTranscript
from vf_core.scene_map import SceneMap
from vf_core.transcript import fold_text

from .models import ShortHookCandidate, ShortLayout

_NUMBER_RE = re.compile(r"\d")

_UPPER_RE = re.compile(r"\b[A-Z]{2,}\b")
_EDITORIAL_TERMS = {
    "mas",
    "porem",
    "porém",
    "contudo",
    "entretanto",
    "however",
    "but",
    "atencao",
    "atenção",
    "importante",
    "segredo",
    "erro",
    "verdade",
    "cuidado",
    "incrivel",
    "incrível",
    "surpreendente",
}
_SCREEN_TERMS = {
    "tela",
    "screen",
    "código",
    "codigo",
    "code",
    "dados",
    "grafico",
    "gráfico",
    "chart",
    "planilha",
    "terminal",
    "software",
    "app",
    "site",
    "número",
    "numero",
}
_CTA_PATTERNS = (
    "deixa o like",
    "deixe o like",
    "se inscreve",
    "inscreva-se",
    "ativa o sininho",
    "seja membro",
    "membro do canal",
    "compartilha",
    "comenta aqui",
    "clica no link",
)
_CTA_PENALTY = 2.5
_SCREEN_OPEN_FACE_BONUS = 0.35
_SCREEN_OPEN_WINDOW_SEC = 2.5


_DANGLING_END_TOKENS = frozenset(
    {
        "a",
        "ao",
        "aos",
        "as",
        "com",
        "como",
        "da",
        "de",
        "do",
        "dos",
        "e",
        "em",
        "entao",
        "mas",
        "na",
        "nas",
        "no",
        "nos",
        "o",
        "os",
        "ou",
        "para",
        "pela",
        "pelo",
        "por",
        "porque",
        "que",
        "se",
        "um",
        "uma",
        "uns",
        "umas",
    }
)


_PREPOSITIONAL_STARTERS = frozenset(
    {
        "com",
        "para",
        "de",
        "em",
        "por",
        "sobre",
        "no",
        "na",
        "do",
        "da",
    }
)
_CONTINUATION_STARTERS = frozenset(
    {"que", "mas", "porque", "entao"}
)


def _fold_token(token: str) -> str:
    return fold_text(token).strip('.,;:!?()[]{}"' + chr(0x2026))


def _is_prepositional_fragment(text: str) -> bool:
    tokens = [tok for tok in map(_fold_token, text.split()) if tok]
    return (
        1 <= len(tokens) <= 3
        and tokens[0] in _PREPOSITIONAL_STARTERS
    )


def _starts_with_continuation(text: str) -> bool:
    tokens = text.split()
    return bool(tokens) and (
        _fold_token(tokens[0]) in _CONTINUATION_STARTERS
    )


def _ends_with_dangling_token(text: str) -> bool:
    tokens = text.split()
    if not tokens:
        return False
    return _fold_token(tokens[-1]) in _DANGLING_END_TOKENS


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(
        word.word for word in sentence.words
    )


def _score_window(
    text: str,
    *,
    start_sec: float,
) -> tuple[float, list[str], bool]:
    score = 1.0
    signals: list[str] = []
    if start_sec < 30.0:
        score += 1.0
        signals.append("hook_first_30s")
    if _NUMBER_RE.search(text):
        score += 2.0
        signals.append("metric_or_number")
    if "?" in text or "!" in text:
        score += 1.5
        signals.append("question_or_emphasis")
    tokens = {
        token.casefold().strip(".,;:!?()[]{}\"'")
        for token in text.split()
    }
    if tokens.intersection(_EDITORIAL_TERMS):
        score += 1.5
        signals.append("editorial_turn")
    screen = bool(tokens.intersection(_SCREEN_TERMS))
    if screen or _UPPER_RE.search(text):
        score += 1.0
        signals.append("tech_or_entity")
    folded_text = fold_text(text).casefold()
    if any(
        fold_text(pattern).casefold() in folded_text
        for pattern in _CTA_PATTERNS
    ):
        score -= _CTA_PENALTY
        signals.append("cta_penalty")
    return score, signals, screen


def _scene_ratios(
    scene_map: SceneMap,
    start_sec: float,
    end_sec: float,
) -> tuple[float, float, float]:
    """Overlap-weighted (face, PiP-corner, screen) ratios."""
    total = max(0.0, end_sec - start_sec)
    if total <= 0:
        return 0.0, 0.0, 0.0
    face = pip = screen = 0.0
    for segment in scene_map.segments:
        overlap = max(
            0.0,
            min(end_sec, float(segment.end_sec))
            - max(start_sec, float(segment.start_sec)),
        )
        if overlap <= 0:
            continue
        if segment.has_face:
            face += overlap
        if segment.in_corner:
            pip += overlap
        if segment.is_screen_recording:
            screen += overlap
    return (
        min(1.0, max(0.0, round(face / total, 6))),
        min(1.0, max(0.0, round(pip / total, 6))),
        min(1.0, max(0.0, round(screen / total, 6))),
    )


def _candidate(
    *,
    start_sec: float,
    end_sec: float,
    text: str,
    scene_map: SceneMap | None = None,
) -> ShortHookCandidate:
    score, signals, screen = _score_window(text, start_sec=start_sec)
    layout: ShortLayout = (
        "screen_speaker_split" if screen else "full_face"
    )
    ratios: tuple[float, float, float] | None = None
    framing_warning = ""
    if scene_map is not None:
        ratios = _scene_ratios(scene_map, start_sec, end_sec)
        _face_ratio, pip_ratio, screen_ratio = ratios
        if pip_ratio > 0.0:
            score -= 1.0 + 3.0 * pip_ratio
            signals.append("pip_corner_penalty")
            framing_warning = (
                "pip_corner_risk_avoid_full_face_or_split"
            )
        if screen_ratio >= 0.5:
            layout = "screen_speaker_split"
        if layout == "screen_speaker_split":
            open_end = min(
                end_sec, start_sec + _SCREEN_OPEN_WINDOW_SEC
            )
            opens_with_face = any(
                segment.has_face
                and min(open_end, float(segment.end_sec))
                > max(start_sec, float(segment.start_sec))
                for segment in scene_map.segments
            )
            if opens_with_face:
                score += _SCREEN_OPEN_FACE_BONUS
                signals.append("screen_open_face_bonus")
    return ShortHookCandidate(
        start_sec=start_sec,
        end_sec=end_sec,
        duration_sec=end_sec - start_sec,
        score=score,
        text=text,
        recommended_layout=layout,
        signals=signals,
        has_face_ratio=ratios[0] if ratios else None,
        pip_corner_ratio=ratios[1] if ratios else None,
        screen_recording_ratio=ratios[2] if ratios else None,
        framing_warning=framing_warning,
    )


def suggest_short_hooks(
    transcript: EditedTranscript,
    *,
    max_hooks: int = 5,
    min_duration_sec: float = 25.0,
    max_duration_sec: float = 55.0,
    min_separation_sec: float = 15.0,
    scene_map: SceneMap | None = None,
) -> list[ShortHookCandidate]:
    """Suggest non-overlapping viral hook windows of whole sentences."""
    if max_hooks <= 0:
        return []
    if min_duration_sec <= 0 or max_duration_sec < min_duration_sec:
        raise ValueError("invalid_hook_duration_bounds")
    duration = float(transcript.edited_duration_sec)
    effective_min = float(min_duration_sec)
    if duration < 90.0 and max_hooks >= 3 and duration >= 8.0:
        effective_min = min(
            float(min_duration_sec),
            max(12.0, duration / 3.0),
            float(max_duration_sec),
        )
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    if duration < effective_min:
        if duration < 8.0:
            return []
        kept = list(sentences)
        while len(kept) > 1 and (
            _ends_with_dangling_token(
                " ".join(_sentence_text(item) for item in kept)
            )
            or _is_prepositional_fragment(_sentence_text(kept[-1]))
        ):
            kept.pop()
        while len(kept) > 1 and _starts_with_continuation(
            _sentence_text(kept[0])
        ):
            kept.pop(0)
        if not kept:
            return []
        text = " ".join(_sentence_text(item) for item in kept)
        return [
            _candidate(
                start_sec=0.0,
                end_sec=float(kept[-1].edited_end_sec),
                text=text,
                scene_map=scene_map,
            )
        ]
    candidates: list[ShortHookCandidate] = []
    seen: set[tuple[float, float]] = set()
    for start_index, _first in enumerate(sentences):
        group: list[EditedSentence] = []
        for sentence in sentences[start_index:]:
            if group:
                candidate_duration = (
                    sentence.edited_end_sec - group[0].edited_start_sec
                )
                if candidate_duration > max_duration_sec:
                    break
            group.append(sentence)
            start_sec = float(group[0].edited_start_sec)
            end_sec = float(group[-1].edited_end_sec)
            if end_sec - start_sec < effective_min:
                continue
            text = " ".join(_sentence_text(item) for item in group)
            if _ends_with_dangling_token(text):
                continue
            if _is_prepositional_fragment(_sentence_text(group[-1])):
                continue
            if _starts_with_continuation(_sentence_text(group[0])):
                continue
            key = (start_sec, end_sec)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                _candidate(
                    start_sec=start_sec,
                    end_sec=end_sec,
                    text=text,
                    scene_map=scene_map,
                )
            )
    ranked = sorted(
        candidates,
        key=lambda item: (-item.score, item.start_sec),
    )

    def _fits(
        candidate: ShortHookCandidate,
        chosen_list: list[ShortHookCandidate],
        separation: float,
    ) -> bool:
        for chosen in chosen_list:
            if (
                candidate.start_sec < chosen.end_sec
                and candidate.end_sec > chosen.start_sec
            ):
                return False
            if separation > 0:
                if (
                    candidate.start_sec >= chosen.end_sec
                    and candidate.start_sec - chosen.end_sec < separation
                ):
                    return False
                if (
                    chosen.start_sec >= candidate.end_sec
                    and chosen.start_sec - candidate.end_sec < separation
                ):
                    return False
        return True

    # Separation is only enforced on long videos; short ones cannot
    # spare the timeline. Fall back to plain non-overlap only when
    # spaced candidates cannot fill ``max_hooks``.
    effective_separation = (
        float(min_separation_sec)
        if duration >= 180.0 and min_separation_sec > 0
        else 0.0
    )
    selected: list[ShortHookCandidate] = []
    for candidate in ranked:
        if len(selected) >= max_hooks:
            break
        if _fits(candidate, selected, effective_separation):
            selected.append(candidate)
    if len(selected) < max_hooks and effective_separation > 0:
        selected_ids = {id(item) for item in selected}
        for candidate in ranked:
            if len(selected) >= max_hooks:
                break
            if id(candidate) in selected_ids:
                continue
            if _fits(candidate, selected, 0.0):
                selected.append(candidate)
    return sorted(selected, key=lambda item: item.start_sec)
````

## File: vf-shorts/src/vf_shorts/mcp_server.py
````python
"""FastMCP server for 9:16 Shorts projects."""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
from collections.abc import Callable
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from vf_core import __version__ as vf_core_version
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
)
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from vf_core.mcp_common import load_job_transcript, make_tool_guard
from vf_core.melt import find_melt
from vf_core.nvenc import probe_nvenc
from vf_core.scene_map import load_scene_map
from vf_core.transcript import locate_phrase, resolve_transcript

from . import __version__
from .hook_selector import suggest_short_hooks
from .pipeline import (
    _discover_job_broll_media,
    create_short_project,
    render_short_kdenlive,
)

mcp = FastMCP("vf-shorts", version=__version__)

_FIX_HINTS = {
    "missing_short_input": (
        "Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."
    ),
    "invalid_short_bounds": (
        "Use end_sec > start_sec dentro da duração editada do vídeo."
    ),
    "invalid_split_ratio": "Use split_ratio entre 0.15 e 0.85.",
    "invalid_speaker_x_hint": "Use speaker_x_hint entre 0.0 e 1.0.",
    "invalid_bottom_fit_mode": 'Use bottom_fit_mode "cover" ou "blur_bg".',
    "short_bottom_media_missing": (
        "Confira bottom_media_path: o arquivo precisa existir."
    ),
    "subtitle_not_found": "Confira subtitle_ass_path informado.",
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/"
        "transcript_path."
    ),
    "invalid_transcript_schema": (
        "Regere o edited_transcript.json ou confira schema_version."
    ),
    "melt_not_found": (
        "Instale Kdenlive ou defina VF_MELT_PATH para render opt-in."
    ),
    "output_file_locked": (
        "Feche o arquivo no player/editor e tente novamente."
    ),
    "validation_error": "Revise os parâmetros da tool e os caminhos.",
    "media_error": "Confira FFmpeg/ffprobe, mídia e caminhos informados.",
}


def _error_code(exc: Exception) -> str:
    if isinstance(exc, CoreMediaError):
        if exc.code in {"melt_not_found", "output_file_locked"}:
            return exc.code
        return "media_error"
    if isinstance(exc, FileNotFoundError):
        message = str(exc)
        for code in (
            "transcript_not_found",
            "short_bottom_media_missing",
            "subtitle_not_found",
        ):
            if code in message:
                return code
        return "media_error"
    if isinstance(exc, PermissionError):
        return "output_file_locked"
    message = str(exc)
    for code in (
        "missing_short_input",
        "invalid_short_bounds",
        "invalid_split_ratio",
        "invalid_speaker_x_hint",
        "invalid_bottom_fit_mode",
        "short_bottom_media_missing",
        "subtitle_not_found",
        "transcript_not_found",
        "invalid_transcript_schema",
        "melt_not_found",
        "output_file_locked",
        "validation_error",
        "media_error",
    ):
        if code in message:
            return code
    if isinstance(exc, (ValueError, TypeError)):
        return "validation_error"
    return "media_error"


def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]:
    code = _error_code(exc)
    return {
        "ok": False,
        "error_code": code,
        "message": f"{type(exc).__name__}: {exc}",
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["media_error"]),
    }


def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Guard delegating to ``vf_core.mcp_common.make_tool_guard``.

    Core formats ``{error_code, error}``; this thin wrapper enriches
    failures back to the shorts payload shape (``message`` +
    ``fix_hint`` from ``_FIX_HINTS``), preserving signatures.
    """
    signature = inspect.signature(fn)
    substring_codes = {
        code: code for code in _FIX_HINTS if code != "media_error"
    }
    core_guarded = make_tool_guard(error_codes=substring_codes)(fn)

    @wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = core_guarded(*args, **kwargs)
        if isinstance(result, dict) and result.get("ok") is False:
            code = str(result.get("error_code") or "media_error")
            if code not in _FIX_HINTS:
                code = "media_error"
            return {
                "ok": False,
                "error_code": code,
                "message": str(result.get("error") or ""),
                "fix_hint": _FIX_HINTS.get(
                    code, _FIX_HINTS["media_error"]
                ),
            }
        return result  # type: ignore[return-value]

    guarded.__signature__ = signature  # type: ignore[attr-defined]
    return guarded


def _health_payload() -> dict[str, Any]:
    ffmpeg: str | None = None
    ffprobe: str | None = None
    nvenc_payload: dict[str, object] | None = None
    try:
        ffmpeg = find_ffmpeg()
    except CoreMediaError:
        pass
    try:
        ffprobe = find_ffprobe()
    except CoreMediaError:
        pass
    try:
        nvenc_payload = asdict(probe_nvenc())
    except CoreMediaError:
        pass
    melt = find_melt()
    opencv_version: str | None = None
    if importlib.util.find_spec("cv2") is not None:
        try:
            import cv2

            opencv_version = str(cv2.__version__)
        except Exception:
            opencv_version = None
    return {
        "ok": bool(ffmpeg and ffprobe),
        "version": __version__,
        "vf_core_version": vf_core_version,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "melt_path": str(melt) if melt is not None else None,
        "melt_ok": melt is not None,
        "nvenc": nvenc_payload,
        "opencv_version": opencv_version,
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


def _load_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> EditedTranscript:
    if not job_state_path and not video_path:
        raise ValueError("missing_short_input")
    if job_state_path:
        if not transcript_path:
            loaded = load_job_transcript(job_state_path)
            if loaded is not None:
                return loaded
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = job_path.parent / path
        if not path.is_file():
            raise FileNotFoundError("transcript_not_found")
        try:
            return read_json_model(path, EditedTranscript)
        except ValueError as exc:
            raise ValueError("invalid_transcript_schema") from exc
    video = Path(video_path).expanduser().resolve()
    transcript, _ = resolve_transcript(
        video,
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        work_dir=video.parent,
    )
    return transcript


@tool_guard
def shorts_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, OpenCV and package versions."""
    return _health_payload()


@mcp.tool
def shorts_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, OpenCV and package versions."""
    return shorts_health_impl(work_dir)


@tool_guard
def shorts_suggest_hooks_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_hooks: int = 5,
    min_duration_sec: float = 25.0,
    max_duration_sec: float = 55.0,
) -> dict[str, Any]:
    """Suggest viral hook windows for Shorts from the transcript."""
    transcript = _load_transcript(
        job_state_path,
        video_path,
        transcript_path,
    )
    scene_map = None
    if job_state_path:
        try:
            _job = read_json_model(
                Path(job_state_path).expanduser(), JobState
            )
            scene_map = load_scene_map(_job)
        except Exception:  # noqa: BLE001 - scene_map is best-effort
            scene_map = None
    hooks = suggest_short_hooks(
        transcript,
        max_hooks=max_hooks,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        scene_map=scene_map,
    )
    return {
        "ok": True,
        "hooks": [hook.model_dump(mode="json") for hook in hooks],
        "hook_count": len(hooks),
    }


@mcp.tool
def shorts_suggest_hooks(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_hooks: int = 5,
    min_duration_sec: float = 25.0,
    max_duration_sec: float = 55.0,
) -> dict[str, Any]:
    """Suggest viral hook windows for Shorts from the transcript."""
    return shorts_suggest_hooks_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_hooks=max_hooks,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
    )


@tool_guard
def shorts_create_impl(
    output_dir: str,
    start_sec: float,
    end_sec: float,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    layout: Literal[
        "full_face",
        "split_screen",
        "screen_speaker_split",
        "faceless_broll",
    ] = "full_face",
    bottom_media_path: str = "",
    bottom_media_paths: list[str] | None = None,
    bottom_media_start_sec: float = 0.0,
    bottom_fit_mode: Literal["cover", "blur_bg"] = "cover",
    subtitle_ass_path: str = "",
    track_face: bool = True,
    speaker_x_hint: float | None = None,
    generate_qa_sheet: bool = False,
    qa_timeout_sec: float = 0.0,
    split_ratio: float = 0.50,
    max_loop_repeats: float | None = None,
    short_name: str = "short_01",
) -> dict[str, Any]:
    """Create a 9:16 Short Kdenlive project without generating MP4."""
    effective_bottom_media_path = bottom_media_path
    effective_bottom_media_paths = bottom_media_paths
    if (
        layout in {"split_screen", "faceless_broll"}
        and not effective_bottom_media_path
        and not effective_bottom_media_paths
        and job_state_path
    ):
        _job_path = Path(job_state_path).expanduser()
        if (
            _job_path.is_file()
            and _job_path.suffix.lower() == ".json"
        ):
            _job = read_json_model(_job_path, JobState)
            _discovered = _discover_job_broll_media(
                _job_path, _job
            )
            if _discovered:
                effective_bottom_media_paths = _discovered
    result = create_short_project(
        output_dir=Path(output_dir),
        start_sec=start_sec,
        end_sec=end_sec,
        job_state_path=(
            Path(job_state_path) if job_state_path else None
        ),
        video_path=(
            Path(video_path) if video_path else None
        ),
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        layout=layout,
        bottom_media_path=effective_bottom_media_path,
        bottom_media_paths=effective_bottom_media_paths,
        bottom_media_start_sec=bottom_media_start_sec,
        bottom_fit_mode=bottom_fit_mode,
        subtitle_ass_path=subtitle_ass_path,
        track_face=track_face,
        speaker_x_hint=speaker_x_hint,
        generate_qa_sheet=generate_qa_sheet,
        qa_timeout_sec=qa_timeout_sec,
        split_ratio=split_ratio,
        max_loop_repeats=max_loop_repeats,
        short_name=short_name,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def shorts_create(
    output_dir: str,
    start_sec: float,
    end_sec: float,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    layout: Literal[
        "full_face",
        "split_screen",
        "screen_speaker_split",
        "faceless_broll",
    ] = "full_face",
    bottom_media_path: str = "",
    bottom_media_paths: list[str] | None = None,
    bottom_media_start_sec: float = 0.0,
    bottom_fit_mode: Literal["cover", "blur_bg"] = "cover",
    subtitle_ass_path: str = "",
    track_face: bool = True,
    speaker_x_hint: float | None = None,
    generate_qa_sheet: bool = False,
    qa_timeout_sec: float = 0.0,
    split_ratio: float = 0.50,
    max_loop_repeats: float | None = None,
    short_name: str = "short_01",
) -> dict[str, Any]:
    """Create a 9:16 Short Kdenlive project without generating MP4."""
    return shorts_create_impl(
        output_dir=output_dir,
        start_sec=start_sec,
        end_sec=end_sec,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        layout=layout,
        bottom_media_path=bottom_media_path,
        bottom_media_paths=bottom_media_paths,
        bottom_media_start_sec=bottom_media_start_sec,
        bottom_fit_mode=bottom_fit_mode,
        subtitle_ass_path=subtitle_ass_path,
        track_face=track_face,
        speaker_x_hint=speaker_x_hint,
        generate_qa_sheet=generate_qa_sheet,
        qa_timeout_sec=qa_timeout_sec,
        split_ratio=split_ratio,
        max_loop_repeats=max_loop_repeats,
        short_name=short_name,
    )


@tool_guard
def shorts_locate_phrase_impl(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
    which: Literal["edited", "source"] = "edited",
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    job_path = Path(job_state_path).expanduser()
    if not job_path.is_file():
        raise FileNotFoundError("transcript_not_found")
    job = read_json_model(job_path, JobState)
    matches = locate_phrase(
        job,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
        which=which,
    )
    return {
        "ok": True,
        "query": query,
        "which": which,
        "matches": [m.model_dump(mode="json") for m in matches],
        "count": len(matches),
    }


@mcp.tool
def shorts_locate_phrase(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
    which: Literal["edited", "source"] = "edited",
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    return shorts_locate_phrase_impl(
        job_state_path=job_state_path,
        query=query,
        near_sec=near_sec,
        max_matches=max_matches,
        which=which,
    )


@tool_guard
def shorts_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a Short .kdenlive to MP4 explicitly via melt."""
    result = render_short_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def shorts_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a Short .kdenlive to MP4 explicitly via melt."""
    return shorts_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-shorts-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="print the health JSON and exit",
    )
    args = parser.parse_args(argv)
    if args.check:
        payload = run_self_check()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-shorts/src/vf_shorts/models.py
````python
"""Pydantic contracts for vf-shorts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

ShortLayout = Literal[
    "full_face",
    "split_screen",
    "screen_speaker_split",
    "faceless_broll",
]


class ShortHookCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    duration_sec: float = Field(gt=0.0)
    score: float = 0.0
    text: str = ""
    recommended_layout: ShortLayout = "full_face"
    signals: list[str] = Field(default_factory=list)
    has_face_ratio: float | None = Field(
        default=None, ge=0.0, le=1.0
    )
    pip_corner_ratio: float | None = Field(
        default=None, ge=0.0, le=1.0
    )
    screen_recording_ratio: float | None = Field(
        default=None, ge=0.0, le=1.0
    )
    framing_warning: str = ""

    @model_validator(mode="after")
    def _check_bounds(self) -> ShortHookCandidate:
        if self.end_sec <= self.start_sec:
            raise ValueError("hook_invalid_bounds")
        return self


class FaceTrackPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time_sec: float = Field(ge=0.0)
    cx: float = Field(ge=0.0, le=1.0)
    cy: float = Field(ge=0.0, le=1.0)
    bw: float = Field(default=0.0, ge=0.0, le=1.0)
    bh: float = Field(default=0.0, ge=0.0, le=1.0)
    in_corner: bool = False
    detected: bool = True


class ShortCreateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    short_name: str = ""
    output_dir: str = ""
    kdenlive_path: str = ""
    job_state_path: str = ""
    base_timeline_path: str = ""
    edited_transcript_path: str = ""
    layout: ShortLayout = "full_face"
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    duration_sec: float = Field(default=0.0, ge=0.0)
    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    face_points: int = Field(default=0, ge=0)
    subtitle_ass_path: str = ""
    tracking_method: str = ""
    speaker_cx_median: float = Field(default=0.5, ge=0.0, le=1.0)
    qa_sheet_path: str = ""
    upload_md_path: str = ""
    segment_tracking: list[dict[str, Any]] = Field(
        default_factory=list
    )
    recommended_caption_size: str = "grande"
    recommended_caption_position: str = "lower_third"
    bottom_media_repeat_factor: float = Field(default=0.0, ge=0.0)
    adapted_non_screen_segments_count: int = Field(default=0, ge=0)
    pip_segments_count: int = Field(default=0, ge=0)
    warnings: list[str] = Field(default_factory=list)
````

## File: vf-shorts/src/vf_shorts/pipeline.py
````python
"""9:16 Shorts pipeline: slicing, face-tracked cover and split-screen."""

from __future__ import annotations

import json
import re
import statistics
import time
from datetime import UTC, datetime
from math import ceil, gcd
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError
from pydantic import ValidationError
from vf_core.contracts import (
    AssetEntry,
    AudioEnvelope,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
    map_edited_window_to_source,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
)
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.qa_sheet import generate_qa_contact_sheet
from vf_core.scene_map import SceneMap, load_scene_map
from vf_core.transcript import resolve_transcript
from vf_core.video_cache import (
    clone_cached_base_job,
    compute_video_fingerprint,
)
from vf_core.workspace import (
    ensure_project_layout,
    find_project_file,
    record_stage_metric,
)

from .face_tracker import (
    compute_safe_face_crop,
    track_speaker_from_segments_detailed,
)
from .models import (
    FaceTrackPoint,
    ShortCreateResult,
    ShortLayout,
)

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _load_transcript(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> EditedTranscript:
    raw = (
        str(transcript_path)
        if transcript_path is not None
        else job.edited_transcript_path
    )
    if not raw:
        raise FileNotFoundError("transcript_not_found")
    path = _resolve_path(job_path.parent, raw)
    if not path.is_file():
        raise FileNotFoundError("transcript_not_found")
    try:
        return read_json_model(path, EditedTranscript)
    except (ValidationError, ValueError) as exc:
        raise ValueError("invalid_transcript_schema") from exc


def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline:
    if job.base_timeline_path:
        return read_json_model(
            _resolve_path(job_path.parent, job.base_timeline_path),
            BaseTimeline,
        )
    source = _resolve_path(
        job_path.parent,
        job.base_video or job.source_video,
    )
    return base_timeline_from_video(source)


def _discover_job_broll_media(
    job_path: Path,
    job: JobState,
    *,
    max_items: int = 8,
) -> list[str]:
    """Discover applied B-roll media from the job's ``broll.json``.

    Reads only ``StageManifest`` (never imports ``vf_broll``). Priority:
    ``manifest.meta["applied_video_paths"]`` first, then approved assets
    (video before image), keeping only paths that exist on disk.
    """
    if max_items <= 0:
        return []
    raw_manifest = (job.manifests or {}).get("broll")
    if not raw_manifest:
        return []
    job_file = Path(job_path).expanduser()
    project_dir = Path(job.project_dir).expanduser()
    manifest_candidates = [
        _resolve_path(job_file.resolve().parent, str(raw_manifest)),
        _resolve_path(project_dir, str(raw_manifest))
        if project_dir.is_absolute()
        else project_dir / str(raw_manifest),
        _resolve_path(job_file.parent, str(raw_manifest)),
    ]
    manifest_path = next(
        (item for item in manifest_candidates if item.is_file()),
        manifest_candidates[0],
    )
    if not manifest_path.is_file():
        return []
    try:
        manifest = read_json_model(manifest_path, StageManifest)
    except (OSError, ValueError):
        return []
    if manifest.stage != "broll":
        return []
    discovered: list[str] = []

    def _add(raw_path: object) -> None:
        if len(discovered) >= max_items:
            return
        if not isinstance(raw_path, str) or not raw_path.strip():
            return
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            options = [
                manifest_path.parent / candidate,
                project_dir / candidate,
                job_file.parent / candidate,
            ]
            existing = next(
                (item for item in options if item.is_file()),
                None,
            )
            if existing is None:
                return
            candidate = existing
        if not candidate.is_file():
            return
        resolved = str(candidate.resolve())
        if resolved not in discovered:
            discovered.append(resolved)

    meta = manifest.meta or {}
    applied = meta.get("applied_video_paths")
    if isinstance(applied, list):
        for raw_path in applied:
            _add(raw_path)
    approved = [
        asset for asset in manifest.assets if asset.approved
    ]
    for kind in ("video", "image"):
        for asset in approved:
            if asset.kind != kind:
                continue
            if asset.asset_id.endswith("_bg"):
                continue
            _add(asset.path)
    return discovered[:max_items]


def _frame_at(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(seconds * profile.fps_num / profile.fps_den)),
    )


def slice_base_timeline(
    base: BaseTimeline,
    start_sec: float,
    end_sec: float,
    *,
    target_width: int = 1080,
    target_height: int = 1920,
) -> BaseTimeline:
    """Slice every track to [start, end), reindexed from frame 0."""
    if end_sec <= start_sec:
        raise ValueError("invalid_short_bounds")
    profile = base.profile
    start_frame = _frame_at(start_sec, profile)
    end_frame = _frame_at(end_sec, profile)
    if end_frame <= start_frame:
        raise ValueError("invalid_short_bounds")
    sliced_tracks: list[KdenliveTrackSpec] = []
    for track in base.tracks:
        clips: list[KdenliveClipItem] = []
        for clip in track.clips:
            overlap_start = max(clip.timeline_in_frame, start_frame)
            overlap_end = min(
                clip.timeline_in_frame + clip.duration_frames,
                end_frame,
            )
            if overlap_end <= overlap_start:
                continue
            clips.append(
                clip.model_copy(
                    update={
                        "timeline_in_frame": overlap_start - start_frame,
                        "source_in_frame": (
                            clip.source_in_frame
                            + (overlap_start - clip.timeline_in_frame)
                        ),
                        "duration_frames": overlap_end - overlap_start,
                    }
                )
            )
        sliced_tracks.append(
            track.model_copy(update={"clips": clips})
        )
    target_profile = profile.model_copy(
        update={
            "width": int(target_width),
            "height": int(target_height),
        }
    )
    return BaseTimeline(
        source_video=base.source_video,
        edited_duration_sec=(
            (end_frame - start_frame)
            * profile.fps_den
            / profile.fps_num
        ),
        profile=target_profile,
        assets=[asset.model_copy(deep=True) for asset in base.assets],
        tracks=sliced_tracks,
    )


def slice_edited_transcript(
    transcript: EditedTranscript,
    start_sec: float,
    end_sec: float,
    *,
    target_width: int = 1080,
    target_height: int = 1920,
) -> EditedTranscript:
    """Shift edited times by -start, preserving source times."""
    if end_sec <= start_sec:
        raise ValueError("invalid_short_bounds")
    fps_num = transcript.fps_num
    fps_den = transcript.fps_den
    start_frame = int(round(start_sec * fps_num / fps_den))
    end_frame = int(round(end_sec * fps_num / fps_den))
    if end_frame <= start_frame:
        raise ValueError("invalid_short_bounds")
    start_exact = start_frame * fps_den / fps_num
    duration = (end_frame - start_frame) * fps_den / fps_num
    sentences = []
    for sentence in transcript.sentences:
        words_out: list[EditedWord] = []
        if sentence.words:
            for word in sentence.words:
                if (
                    word.edited_end_sec <= start_exact
                    or word.edited_start_sec >= end_sec
                ):
                    continue
                edited_start = max(
                    0.0, word.edited_start_sec - start_exact
                )
                edited_end = min(
                    duration, word.edited_end_sec - start_exact
                )
                if edited_end < edited_start:
                    edited_end = edited_start
                words_out.append(
                    word.model_copy(
                        update={
                            "edited_start_sec": round(edited_start, 6),
                            "edited_end_sec": round(edited_end, 6),
                        }
                    )
                )
            if not words_out:
                continue
            sent_start = words_out[0].edited_start_sec
            sent_end = words_out[-1].edited_end_sec
        else:
            text = sentence.text.strip()
            if not text:
                continue
            win_start = max(sentence.edited_start_sec, start_exact)
            win_end = min(sentence.edited_end_sec, end_sec)
            if win_end <= win_start:
                continue
            tokens = text.split()
            share = (win_end - win_start) / len(tokens)
            words_out = [
                EditedWord(
                    word=token,
                    edited_start_sec=round(
                        win_start - start_exact + index * share, 6
                    ),
                    edited_end_sec=round(
                        win_start - start_exact + (index + 1) * share,
                        6,
                    ),
                    source_start_sec=round(
                        win_start + index * share, 6
                    ),
                    source_end_sec=round(
                        win_start + (index + 1) * share, 6
                    ),
                )
                for index, token in enumerate(tokens)
            ]
            sent_start = words_out[0].edited_start_sec
            sent_end = words_out[-1].edited_end_sec
        sentences.append(
            sentence.model_copy(
                update={
                    "edited_start_sec": sent_start,
                    "edited_end_sec": sent_end,
                    "words": words_out,
                }
            )
        )
    return transcript.model_copy(
        update={
            "width": int(target_width),
            "height": int(target_height),
            "edited_duration_sec": duration,
            "sentences": sentences,
        }
    )


def _static_rect(
    x: int,
    y: int,
    width: int,
    height: int,
) -> dict[str, Any]:
    return {
        "frame_offset": 0,
        "x": int(x),
        "y": int(y),
        "width": int(width),
        "height": int(height),
        "opacity": 1.0,
        "rotation": 0.0,
    }


def _cover_area_rect(
    *,
    source_width: int,
    source_height: int,
    area_width: int,
    area_height: int,
    origin_x: int = 0,
    origin_y: int = 0,
    center_x_frac: float = 0.5,
    center_y_frac: float = 0.5,
) -> dict[str, Any]:
    """Full-frame cover rect inside an area, for use with ``avfilter.crop``.

    ``qtblend`` scales/positions the *uncropped* producer frame into
    this rect; the crop then cuts the source region, so together they
    fill the area exactly (cover) with no black bars.
    """
    if source_width <= 0 or source_height <= 0:
        return _static_rect(
            origin_x, origin_y, area_width, area_height
        )
    scale = max(
        area_width / source_width,
        area_height / source_height,
    )
    rect_w = int(round(source_width * scale))
    rect_h = int(round(source_height * scale))
    desired_x = int(
        round(origin_x + area_width / 2.0 - center_x_frac * rect_w)
    )
    desired_y = int(
        round(origin_y + area_height / 2.0 - center_y_frac * rect_h)
    )
    x = max(
        origin_x + area_width - rect_w,
        min(origin_x, desired_x),
    )
    y = max(
        origin_y + area_height - rect_h,
        min(origin_y, desired_y),
    )
    return _static_rect(int(x), int(y), rect_w, rect_h)


def _zoom_cover_rect(
    rect: dict[str, Any],
    *,
    zoom: float,
    center_x_frac: float,
    center_y_frac: float,
    area_width: int,
    area_height: int,
) -> dict[str, Any]:
    """Scale a cover rect by ``zoom`` keeping the face point fixed."""
    base_w = int(rect["width"])
    base_h = int(rect["height"])
    new_w = max(1, int(round(base_w * float(zoom))))
    new_h = max(1, int(round(base_h * float(zoom))))
    face_x = float(rect["x"]) + float(center_x_frac) * base_w
    face_y = float(rect["y"]) + float(center_y_frac) * base_h
    new_x = int(round(face_x - float(center_x_frac) * new_w))
    new_y = int(round(face_y - float(center_y_frac) * new_h))
    new_x = max(int(area_width) - new_w, min(0, new_x))
    new_y = max(int(area_height) - new_h, min(0, new_y))
    return {
        **rect,
        "x": new_x,
        "y": new_y,
        "width": new_w,
        "height": new_h,
    }


def _closeup_face_rect(
    *,
    source_width: int,
    source_height: int,
    area_width: int,
    area_height: int,
    cx: float,
    cy: float,
    bw: float,
    bh: float,
) -> dict[str, Any]:
    """Close-up qtblend rect filling the upper half with the face.

    No ``avfilter.crop`` on V1: the rect scales the uncropped
    producer around the face box; V2 covers the bottom half at
    full opacity so MLT never letterboxes the cropped producer.
    """
    if source_width <= 0 or source_height <= 0:
        return _static_rect(0, 0, area_width, area_height)
    eff_bw = float(bw) if float(bw) > 0 else 0.11
    eff_bh = float(bh) if float(bh) > 0 else 0.16
    face_w_px = max(eff_bw, 0.08) * float(source_width)
    face_h_px = max(eff_bh, 0.12) * float(source_height)
    base_cover = max(
        float(area_width) / float(source_width),
        float(area_height) / float(source_height),
    )
    target_scale = min(
        float(area_width) / (face_w_px * 1.75),
        float(area_height) / (face_h_px * 1.55),
    )
    # Keep the qtblend rect within 4x the canvas width: the vf-core
    # framing validator flags wider rects as a double crop.
    scale_cap = min(
        base_cover * 3.80,
        4.0 * float(area_width) / float(source_width),
    )
    scale = max(
        base_cover * 1.35,
        min(target_scale, scale_cap),
    )
    rect_w = int(round(float(source_width) * scale))
    rect_h = int(round(float(source_height) * scale))
    desired_x = int(
        round(float(area_width) * 0.50 - float(cx) * rect_w)
    )
    desired_y = int(
        round(float(area_height) * 0.48 - float(cy) * rect_h)
    )
    x = max(int(area_width) - rect_w, min(0, desired_x))
    y = max(int(area_height) - rect_h, min(0, desired_y))
    return _static_rect(x, y, rect_w, rect_h)


def _segment_face_box(
    points: list[FaceTrackPoint],
    *,
    clip_start: float,
    clip_end: float,
) -> tuple[float, float, float, float]:
    """Median ``(cx, cy, bw, bh)`` of face points inside a clip window."""
    segment_points = [
        point
        for point in points
        if clip_start <= point.time_sec < clip_end
    ] or points
    if not segment_points:
        return 0.5, 0.5, 0.0, 0.0
    return (
        float(statistics.median(point.cx for point in segment_points)),
        float(statistics.median(point.cy for point in segment_points)),
        float(statistics.median(point.bw for point in segment_points)),
        float(statistics.median(point.bh for point in segment_points)),
    )


def _compute_screen_only_crop(
    *,
    source_width: int,
    source_height: int,
    target_width: int,
    bottom_h: int,
    cx: float,
    cy: float,
    bw: float,
    bh: float,
) -> tuple[int, int, int, int]:
    """Return an exact-aspect screen crop (w, h, x, y), facecam-free.

    The crop matches ``target_width / bottom_h`` (9:8) with even
    dimensions, excludes the presenter's facecam band/quadrant
    horizontally, caps the width at 56% of the source and centers
    vertically (moving away from the face when the presenter is
    centered).
    """
    sw = max(2, int(source_width))
    sh = max(2, int(source_height))
    tw = max(1, int(target_width))
    bh_px = max(1, int(bottom_h))
    divisor = gcd(tw, bh_px)
    ratio_w = tw // divisor
    ratio_h = bh_px // divisor
    step_w = ratio_w * 2
    step_h = ratio_h * 2
    max_w = max(2, int(sw * 0.56))
    margin_x = 0.22 if float(bw) <= 0 else max(float(bw) * 1.85, 0.18)
    face_bh = float(bh) if float(bh) > 0 else 0.16
    centered = 0.45 < float(cx) < 0.55
    left_floor = 0
    if float(cx) >= 0.55:
        avail_w = max(
            int(sw * 0.42),
            int((float(cx) - margin_x) * sw),
        )
        crop_x = 0
    elif float(cx) <= 0.45:
        left_floor = min(
            int(sw * 0.58),
            int((float(cx) + margin_x) * sw),
        )
        avail_w = max(int(sw * 0.42), sw - left_floor)
        crop_x = -1
    else:
        avail_w = max_w
        crop_x = 0
    width_limit = min(max_w, avail_w, sw)
    k_max = min(
        width_limit // step_w,
        sh // step_h,
    )
    if k_max >= 1:
        crop_w = k_max * step_w
        crop_h = k_max * step_h
    else:
        fallback_w = max(2, min(width_limit, sw) - min(width_limit, sw) % 2)
        crop_w = fallback_w
        crop_h = max(2, min(sh, int(round(crop_w * bh_px / tw))))
        crop_h -= crop_h % 2
        crop_h = max(2, crop_h)
    if crop_x < 0:
        crop_x = max(left_floor, sw - crop_w)
    crop_x = max(0, min(crop_x, max(0, sw - crop_w)))
    if centered:
        face_top_px = int(
            round(max(0.0, float(cy) - face_bh / 2.0) * sh)
        )
        face_bottom_px = int(
            round(min(1.0, float(cy) + face_bh / 2.0) * sh)
        )
        if sh - face_bottom_px >= crop_h:
            crop_y = face_bottom_px
        elif face_top_px >= crop_h:
            crop_y = face_top_px - crop_h
        else:
            crop_y = max(0, (sh - crop_h) // 2)
    else:
        crop_y = max(0, (sh - crop_h) // 2)
    crop_y = max(0, min(crop_y, max(0, sh - crop_h)))
    return crop_w, crop_h, crop_x, crop_y


def _prepare_screen_split_clip(
    source_video: Path,
    dest_mkv: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    crop_rect: tuple[int, int, int, int],
    target_width: int,
    bottom_h: int,
    fps: float,
) -> Path:
    """Extract a 1080x960 screen-only clip cropped away from the facecam."""
    dest_mkv.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest_mkv.with_name(
        f"{dest_mkv.stem}.tmp.{uuid4().hex}{dest_mkv.suffix}"
    )
    crop_w, crop_h, crop_x, crop_y = crop_rect
    prepare_sec = max(0.0, float(duration_sec)) + 0.12
    graph = (
        f"crop={int(crop_w)}:{int(crop_h)}:{int(crop_x)}:{int(crop_y)},"
        f"scale={int(target_width)}:{int(bottom_h)}:flags=lanczos,"
        f"fps={float(fps):.6f},format=yuv420p"
    )
    args: list[str] = [
        find_ffmpeg(),
        "-y",
        "-ss",
        f"{max(0.0, float(source_in_sec)):.6f}",
        "-i",
        str(source_video),
        "-vf",
        graph,
        "-an",
        "-t",
        f"{prepare_sec:.6f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-metadata:s:v:0",
        "rotate=0",
        str(temporary),
    ]
    try:
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="short_screen_split_clip",
        )
        temporary.replace(dest_mkv)
    except CoreMediaError as exc:
        raise ValueError("invalid_screen_split_clip") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return dest_mkv.resolve()


def _even_ceil(value: float) -> int:
    number = max(2, int(ceil(float(value))))
    return number if number % 2 == 0 else number + 1


def _prepare_bottom_cover_clip(
    source_media: Path,
    dest_mkv: Path,
    *,
    target_width: int,
    target_height: int,
    duration_sec: float,
    fps: float,
    motion_index: int,
    source_in_sec: float = 0.0,
) -> Path:
    """Prepare a cover + Ken Burns bottom clip at exact target geometry."""
    width = int(target_width)
    height = int(target_height)
    if width % 2:
        width += 1
    if height % 2:
        height += 1
    frame_rate = max(1.0, float(fps))
    prepare_sec = max(0.1, float(duration_sec)) + 0.15
    suffix = source_media.suffix.casefold()
    motion = ("zoom_in", "zoom_out", "pan_left", "pan_right")[
        int(motion_index) % 4
    ]
    total_frames = 1
    source_in = 0.0
    if suffix in _IMAGE_EXTENSIONS:
        try:
            with Image.open(source_media) as image:
                image.load()
                oriented = ImageOps.exif_transpose(image)
                source_width, source_height = oriented.size
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("invalid_bottom_media") from exc
        motion_duration = prepare_sec
        total_frames = max(
            1, int(ceil(prepare_sec * frame_rate))
        )
        scale_factor = 1.14
    elif suffix in _VIDEO_EXTENSIONS:
        try:
            probe = probe_media(source_media)
        except CoreMediaError as exc:
            raise ValueError("invalid_bottom_media") from exc
        if not probe.has_video or float(probe.duration_sec) < 0.2:
            raise ValueError("invalid_bottom_media")
        source_width = int(probe.width)
        source_height = int(probe.height)
        if abs(int(getattr(probe, "rotation", 0) or 0)) % 180 == 90:
            source_width, source_height = source_height, source_width
        source_in = max(0.0, float(source_in_sec))
        available_duration = float(probe.duration_sec) - source_in
        if source_in > 0.0 and available_duration <= 0.0:
            raise ValueError("invalid_bottom_media")
        motion_duration = min(
            prepare_sec, max(0.1, available_duration)
        )
        scale_factor = 1.10
    else:
        raise ValueError("invalid_bottom_media")

    pre_w = _even_ceil(width * scale_factor)
    pre_h = _even_ceil(height * scale_factor)
    target_aspect = width / height
    source_aspect = source_width / max(1, source_height)
    if (
        source_aspect < target_aspect
        and motion in {"pan_left", "pan_right"}
    ):
        motion = "pan_up" if motion == "pan_left" else "pan_down"
    scale_prefix = (
        f"scale={pre_w}:{pre_h}:force_original_aspect_ratio=increase"
    )
    if motion in {"zoom_in", "zoom_out"}:
        motion_denom = max(
            1, int(round(motion_duration * frame_rate)) - 1
        )
        if motion == "zoom_in":
            zoom_expr = f"1+0.10*on/{motion_denom}"
        else:
            zoom_expr = f"max(1.0,1.10-0.10*on/{motion_denom})"
        graph = (
            f"{scale_prefix},crop={pre_w}:{pre_h},"
            f"zoompan=z='{zoom_expr}':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={frame_rate:.6f},"
            "format=yuv420p"
        )
    else:
        duration_expr = f"{max(0.1, float(motion_duration)):.6f}"
        if motion == "pan_left":
            pan_x = f"(in_w-out_w)*(1-t/{duration_expr})"
            pan_y = "(in_h-out_h)/2"
        elif motion == "pan_right":
            pan_x = f"(in_w-out_w)*t/{duration_expr}"
            pan_y = "(in_h-out_h)/2"
        elif motion == "pan_up":
            pan_x = "(in_w-out_w)/2"
            pan_y = f"(in_h-out_h)*(1-t/{duration_expr})"
        else:
            pan_x = "(in_w-out_w)/2"
            pan_y = f"(in_h-out_h)*t/{duration_expr}"
        graph = (
            f"{scale_prefix},"
            f"crop={width}:{height}:x='{pan_x}':y='{pan_y}',"
            f"fps={frame_rate:.6f},format=yuv420p"
        )

    dest_mkv.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest_mkv.with_name(
        f"{dest_mkv.stem}.tmp.{uuid4().hex}{dest_mkv.suffix}"
    )
    args: list[str] = [find_ffmpeg(), "-y"]
    if suffix in _IMAGE_EXTENSIONS:
        args += [
            "-loop",
            "1",
            "-framerate",
            f"{frame_rate:.6f}",
            "-t",
            f"{prepare_sec:.6f}",
            "-i",
            str(source_media),
            "-vf",
            graph,
            "-frames:v",
            str(total_frames),
        ]
    else:
        if source_in > 0.0:
            args += ["-ss", f"{source_in:.6f}"]
        args += [
            "-i",
            str(source_media),
            "-vf",
            graph,
            "-t",
            f"{prepare_sec:.6f}",
        ]
    args += [
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "18",
        "-metadata:s:v:0",
        "rotate=0",
        "-pix_fmt",
        "yuv420p",
        str(temporary),
    ]
    try:
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="short_bottom_cover_clip",
        )
        temporary.replace(dest_mkv)
    except CoreMediaError as exc:
        raise ValueError("invalid_bottom_media") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return dest_mkv.resolve()


def _is_corner_face(
    segment_points: list[Any],
    cx: float,
    bw: float,
) -> bool:
    if any(bool(getattr(point, "in_corner", False)) for point in segment_points):
        return True
    return bw < 0.16 and (cx < 0.20 or cx > 0.80)


def _keyframes_for_clip(
    global_keyframes: list[dict[str, Any]],
    clip: KdenliveClipItem,
) -> list[dict[str, Any]]:
    if not global_keyframes:
        return []
    clip_end = clip.timeline_in_frame + clip.duration_frames
    prevailing = global_keyframes[0]
    for keyframe in global_keyframes:
        if int(keyframe["frame_offset"]) <= clip.timeline_in_frame:
            prevailing = keyframe
    points: list[dict[str, Any]] = [
        {
            **prevailing,
            "frame_offset": 0,
        }
    ]
    for keyframe in global_keyframes:
        offset = int(keyframe["frame_offset"])
        if clip.timeline_in_frame < offset < clip_end:
            points.append(
                {
                    **keyframe,
                    "frame_offset": offset - clip.timeline_in_frame,
                }
            )
    return points


def _cover_crop_spec(
    *,
    source_width: int,
    source_height: int,
    aspect: float,
    center_x_frac: float = 0.5,
    center_y_frac: float = 0.5,
) -> KdenliveCropSpec:
    if source_width <= 0 or source_height <= 0 or aspect <= 0:
        return KdenliveCropSpec()
    source_aspect = source_width / source_height
    if source_aspect > aspect:
        crop_w = max(1, int(round(source_height * aspect)))
        crop_h = source_height
    else:
        crop_w = source_width
        crop_h = max(1, int(round(source_width / aspect)))
    center_x = center_x_frac * source_width
    center_y = center_y_frac * source_height
    left = max(
        0,
        min(
            source_width - crop_w,
            int(round(center_x - crop_w / 2.0)),
        ),
    )
    top = max(
        0,
        min(
            source_height - crop_h,
            int(round(center_y - crop_h / 2.0)),
        ),
    )
    return KdenliveCropSpec(
        left=left,
        right=source_width - left - crop_w,
        top=top,
        bottom=source_height - top - crop_h,
    )


def _median_point_values(
    points: list[FaceTrackPoint],
) -> tuple[float, float, float, float, bool]:
    """(cx, cy, bw, bh, in_corner) medians; in_corner if any point is."""
    if not points:
        return 0.5, 0.5, 0.0, 0.0, False
    return (
        float(statistics.median(point.cx for point in points)),
        float(statistics.median(point.cy for point in points)),
        float(statistics.median(point.bw for point in points)),
        float(statistics.median(point.bh for point in points)),
        any(point.in_corner for point in points),
    )


def _safe_face_crop_spec(
    points: list[FaceTrackPoint],
    *,
    source_width: int,
    source_height: int,
    target_width: int,
    target_height: int,
    tight_head: bool = False,
    force: bool = False,
) -> KdenliveCropSpec | None:
    """Safe face crop from median point (None when no size known)."""
    if not points and not force:
        return None
    cx, cy, bw, bh, _corner = _median_point_values(points)
    if not force and bw <= 0 and bh <= 0:
        return None
    crop_w, crop_h, crop_x, crop_y = compute_safe_face_crop(
        int(source_width),
        int(source_height),
        int(target_width),
        int(target_height),
        cx=cx,
        cy=cy,
        bw=bw,
        bh=bh,
        tight_head=tight_head,
    )
    return KdenliveCropSpec(
        left=int(crop_x),
        top=int(crop_y),
        right=int(source_width) - int(crop_x) - int(crop_w),
        bottom=int(source_height) - int(crop_y) - int(crop_h),
    )


def _exact_aspect_crop_spec(
    *,
    source_width: int,
    source_height: int,
    cx_frac: float,
    aspect_w: int,
    aspect_h: int,
) -> KdenliveCropSpec:
    """Single exact cover crop (full source height), centered at cx."""
    crop_w = int(round(source_height * aspect_w / max(1, aspect_h)))
    if crop_w % 2:
        crop_w += 1
    crop_w = max(2, min(int(source_width), crop_w))
    cx = min(1.0, max(0.0, float(cx_frac)))
    left = int(round(cx * source_width - crop_w / 2.0))
    left = max(0, min(int(source_width) - crop_w, left))
    return KdenliveCropSpec(
        left=left,
        right=int(source_width) - left - crop_w,
        top=0,
        bottom=0,
    )


def _slice_audio_envelope(
    original_job: JobState | None,
    original_job_dir: Path | None,
    start_sec: float,
    end_sec: float,
    state_dir: Path,
) -> str:
    """Slice the parent job's AudioEnvelope to the Short window."""
    if original_job is None or original_job_dir is None:
        return ""
    candidates: list[Path] = []
    if original_job.audio_envelope_path:
        candidates.append(
            _resolve_path(
                original_job_dir, original_job.audio_envelope_path
            )
        )
    candidates.append(
        find_project_file(
            original_job_dir, "state", "edited_audio_envelope.json"
        )
    )
    candidates.append(original_job_dir / "edited_audio_envelope.json")
    source_path = next(
        (candidate for candidate in candidates if candidate.is_file()),
        None,
    )
    if source_path is None:
        return ""
    try:
        envelope = read_json_model(source_path, AudioEnvelope)
    except Exception:  # noqa: BLE001 - envelope is optional media
        return ""
    hop_ms = int(envelope.hop_ms or 10)
    start_bin = int(round(float(start_sec) * 1000.0 / hop_ms))
    end_bin = int(round(float(end_sec) * 1000.0 / hop_ms))
    sliced = envelope.model_copy(
        update={
            "rms_db_10ms": envelope.rms_db_10ms[start_bin:end_bin]
        }
    )
    dest = state_dir / "edited_audio_envelope.json"
    write_json_atomic(dest, sliced)
    return str(dest.resolve())



_ALIGNED_SAMPLE_RATE = 48000


def _propagate_aligned_words(
    original_job: JobState | None,
    original_job_dir: Path | None,
    short_dir: Path,
    start_sec: float,
    end_sec: float,
) -> str:
    """Copy vf-cut aligned_words entries overlapping the Short window.

    Discovery mirrors vf-captions: the original job's
    ``cut_aligned_words_path``, then ``aligned_words.json`` under the
    project/job dirs (and their ``work/`` subdirs). Entry timestamps
    are source-clock samples, preserved verbatim so the Short's
    captions stage can reuse CTC timings (source times are kept by
    the sliced transcript).
    """
    if original_job is None or original_job_dir is None:
        return ""
    candidates: list[Path] = []
    if original_job.cut_aligned_words_path:
        candidates.append(
            _resolve_path(
                original_job_dir, original_job.cut_aligned_words_path
            )
        )
    project_dir = _resolve_path(original_job_dir, original_job.project_dir)
    for base in (project_dir, original_job_dir, original_job_dir.parent):
        candidates.extend(
            [
                base / "aligned_words.json",
                base / "work" / "aligned_words.json",
            ]
        )
    source_path = next(
        (candidate for candidate in candidates if candidate.is_file()),
        None,
    )
    if source_path is None:
        return ""
    try:
        payload = json.loads(
            source_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return ""
    if not isinstance(payload, dict):
        return ""

    def _keep(item: object) -> bool:
        if not isinstance(item, dict):
            return False
        start_sample = item.get("start_sample")
        end_sample = item.get("end_sample")
        if (
            isinstance(start_sample, bool)
            or isinstance(end_sample, bool)
            or not isinstance(start_sample, (int, float))
            or not isinstance(end_sample, (int, float))
        ):
            return False
        item_start = float(start_sample) / _ALIGNED_SAMPLE_RATE
        item_end = float(end_sample) / _ALIGNED_SAMPLE_RATE
        return item_end > float(start_sec) - 1.0 and (
            item_start < float(end_sec) + 1.0
        )

    def _with_relative_times(item: object) -> object:
        if not isinstance(item, dict):
            return item
        start_sample = item.get("start_sample")
        end_sample = item.get("end_sample")
        if (
            isinstance(start_sample, bool)
            or isinstance(end_sample, bool)
            or not isinstance(start_sample, (int, float))
            or not isinstance(end_sample, (int, float))
        ):
            return item
        return {
            **item,
            "edited_start_sec": round(
                max(
                    0.0,
                    float(start_sample) / _ALIGNED_SAMPLE_RATE
                    - float(start_sec),
                ),
                6,
            ),
            "edited_end_sec": round(
                max(
                    0.0,
                    float(end_sample) / _ALIGNED_SAMPLE_RATE
                    - float(start_sec),
                ),
                6,
            ),
        }

    def _filter_value(value: object) -> Any:
        if isinstance(value, dict) and isinstance(
            value.get("entries"), list
        ):
            kept = [
                _with_relative_times(item)
                for item in value["entries"]
                if _keep(item)
            ]
            return {**value, "entries": kept}
        if isinstance(value, list):
            return [
                _with_relative_times(item)
                for item in value
                if _keep(item)
            ]
        return value

    entries = payload.get("entries")
    if isinstance(entries, dict):
        filtered_entries = {
            str(key): _filter_value(value)
            for key, value in entries.items()
        }
        out_payload: dict[str, Any] = {
            **payload,
            "entries": filtered_entries,
        }
        has_items = any(
            (
                isinstance(value, list) and bool(value)
            )
            or (
                isinstance(value, dict)
                and bool(value.get("entries"))
            )
            for value in filtered_entries.values()
        )
    else:
        filtered_entries = {
            str(key): _filter_value(value)
            for key, value in payload.items()
            if key != "version"
        }
        out_payload = filtered_entries
        if isinstance(payload.get("version"), str):
            out_payload = {
                "version": payload["version"],
                **filtered_entries,
            }
        has_items = any(
            isinstance(value, list) and bool(value)
            for value in filtered_entries.values()
        )
    if not has_items:
        return ""
    dest = short_dir / "aligned_words.json"
    write_json_atomic(dest, out_payload)
    return str(dest.resolve())

def _prepare_bottom_image_blurbg(
    source: Path,
    dest: Path,
    *,
    width: int,
    height: int,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.png"
    )
    try:
        with Image.open(source) as image:
            image.load()
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            target_size = (int(width), int(height))
            background = ImageOps.fit(
                rgb, target_size, method=Image.LANCZOS
            )
            background = background.filter(
                ImageFilter.GaussianBlur(radius=24)
            )
            background = ImageEnhance.Brightness(background).enhance(0.65)
            foreground = ImageOps.contain(
                rgb, target_size, method=Image.LANCZOS
            )
            canvas = background.copy()
            canvas.paste(
                foreground,
                (
                    (target_size[0] - foreground.width) // 2,
                    (target_size[1] - foreground.height) // 2,
                ),
            )
            canvas.save(temporary, format="PNG")
        temporary.replace(dest)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid_bottom_media") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _prepare_bottom_video_blurbg(
    source: Path,
    dest: Path,
    *,
    width: int,
    height: int,
    start_sec: float,
    duration_sec: float,
    probe: Any,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}"
    )
    graph = (
        "[0:v]split=2[a][b];"
        f"[a]scale={int(width)}:{int(height)}:"
        "force_original_aspect_ratio=increase,"
        f"crop={int(width)}:{int(height)},gblur=sigma=20,"
        "eq=brightness=-0.3[bg];"
        f"[b]scale={int(width)}:{int(height)}:"
        "force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]"
    )
    args: list[str] = [find_ffmpeg(), "-y"]
    if float(probe.duration_sec) < float(start_sec) + float(duration_sec):
        args += ["-stream_loop", "-1"]
    args += [
        "-ss",
        f"{max(0.0, float(start_sec)):.6f}",
        "-t",
        f"{float(duration_sec):.6f}",
        "-i",
        str(source),
        "-filter_complex",
        graph,
        "-map",
        "[v]",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        str(temporary),
    ]
    try:
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="shorts_bottom_blur_bg",
        )
        temporary.replace(dest)
    except CoreMediaError as exc:
        raise ValueError("invalid_bottom_media") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _sanitize_name(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-_")
    return cleaned or "short_01"


def _points_from_scene_map(
    scene_map: SceneMap,
    *,
    start_sec: float,
    end_sec: float,
) -> tuple[list[FaceTrackPoint], list[dict[str, Any]]]:
    """Face points reusing scene-map measurements (no OpenCV pass)."""
    points: list[FaceTrackPoint] = []
    tracking: list[dict[str, Any]] = []
    for index, segment in enumerate(scene_map.segments):
        overlap_start = max(float(segment.start_sec), float(start_sec))
        overlap_end = min(float(segment.end_sec), float(end_sec))
        if overlap_end <= overlap_start:
            continue
        midpoint = (overlap_start + overlap_end) / 2.0
        tracking.append(
            {
                "segment_index": index,
                "start_sec": round(overlap_start - float(start_sec), 6),
                "end_sec": round(overlap_end - float(start_sec), 6),
                "tracking_method": "scene_map",
                "reason": "scene_map_reuse",
                "frames_decoded": 1 if segment.has_face else 0,
                "mean_luma": 0.0,
            }
        )
        if not segment.has_face:
            continue
        points.append(
            FaceTrackPoint(
                time_sec=round(midpoint - float(start_sec), 6),
                cx=float(segment.cx),
                cy=float(segment.cy),
                bw=float(segment.bw),
                bh=float(segment.bh),
                in_corner=bool(segment.in_corner),
                detected=True,
            )
        )
    return points, tracking


def _write_shorts_upload_md(
    short_dir: Path,
    *,
    short_name: str,
    layout: str,
    start_sec: float,
    end_sec: float,
    duration_sec: float,
    transcript: EditedTranscript,
) -> Path:
    """Write publication-ready upload notes for one Short."""
    sentences = [
        " ".join(sentence.text.split())
        for sentence in transcript.sentences
        if sentence.text.strip()
    ]
    title = (sentences[0][:80] if sentences else short_name).strip()
    description = " ".join(sentences)[:300].strip()
    words: dict[str, int] = {}
    for sentence in transcript.sentences:
        for word in sentence.words:
            token = word.word.strip(".,;:!?").casefold()
            if len(token) >= 4 and token.isalpha():
                words[token] = words.get(token, 0) + 1
    hashtags = ["#shorts"]
    for token, _count in sorted(
        words.items(), key=lambda item: (-item[1], item[0])
    )[:4]:
        tag = "#" + token
        if tag not in hashtags:
            hashtags.append(tag)
    body = (
        f"# {title or short_name}\n\n"
        + f"{description}\n\n"
        + f"- Layout: {layout}\n"
        + f"- Janela editada: {float(start_sec):.1f}s–{float(end_sec):.1f}s\n"
        + f"- Duração: {float(duration_sec):.1f}s\n\n"
        + " ".join(hashtags)
        + "\n"
    )
    target = short_dir / "SHORTS_UPLOAD.md"
    target.write_text(body, encoding="utf-8")
    return target


def _rotating_bottom_clips(
    paths: list[Path],
    *,
    clean_name: str,
    output: Path,
    profile: Any,
    top_h: int,
    bottom_h: int,
    target_width: int,
    short_frames: int,
    window_sec: float | None,
    fit_mode: str,
    bottom_media_start_sec: float,
    warnings_out: list[str] | None = None,
) -> tuple[list[Any], list[KdenliveClipItem], list[Path]]:
    """Rotate bottom media items every ``window_sec`` (cover/blur).

    ``window_sec=None`` picks a proportional window
    (``min(6, max(4, duration / len(paths)))``). Each path is
    prepared at most once and reused across loops; paths never
    shown are returned as ``unused_paths``.
    """
    fps = profile.fps_num / max(1, profile.fps_den)
    if window_sec is None:
        duration_sec = short_frames / max(1.0, fps)
        window_sec = min(
            6.0,
            max(4.0, duration_sec / max(1, len(paths))),
        )
    window_frames = max(1, int(round(float(window_sec) * fps)))
    prepared: dict[Path, dict[str, Any]] = {}
    rect = _static_rect(
        0, int(top_h), int(target_width), int(bottom_h)
    )
    clips: list[KdenliveClipItem] = []
    cursor = 0
    window_index = 0
    while cursor < short_frames:
        take_window = min(window_frames, short_frames - cursor)
        path_idx = window_index % len(paths)
        path = paths[path_idx]
        if path not in prepared:
            prepared[path] = _prepare_rotating_asset(
                path,
                index=path_idx,
                clean_name=clean_name,
                output=output,
                profile=profile,
                target_width=int(target_width),
                bottom_h=int(bottom_h),
                fit_mode=fit_mode,
                short_frames=short_frames,
                duration_sec=window_frames / max(1e-6, fps),
                warnings_out=warnings_out,
            )
        entry = prepared[path]
        asset_id = entry["asset_id"]
        if entry["kind"] == "image":
            clips.append(
                KdenliveClipItem(
                    asset_id=asset_id,
                    timeline_in_frame=cursor,
                    source_in_frame=0,
                    duration_frames=take_window,
                    av_group_key=f"{clean_name}_bottom",
                    crop=entry.get("crop"),
                    transform_keyframes=[
                        KdenliveTransformKeyframe.model_validate(
                            dict(entry.get("rect") or rect)
                        )
                    ],
                )
            )
        else:
            usable = entry["usable_frames"]
            source_in = entry["source_in_frame"]
            remaining = take_window
            position = cursor
            while remaining > 0:
                take = min(usable, remaining)
                clips.append(
                    KdenliveClipItem(
                        asset_id=asset_id,
                        timeline_in_frame=position,
                        source_in_frame=source_in,
                        duration_frames=take,
                        av_group_key=f"{clean_name}_bottom",
                        crop=entry.get("crop"),
                        transform_keyframes=[
                            KdenliveTransformKeyframe.model_validate(
                                dict(entry.get("rect") or rect)
                            )
                        ],
                    )
                )
                position += take
                remaining -= take
        cursor += take_window
        window_index += 1
    final_assets = [item["asset"] for item in prepared.values()]
    unused_paths = [
        path for path in paths if path not in prepared
    ]
    return final_assets, clips, unused_paths


def _compute_fallback_pip(
    scene_map: SceneMap | None,
    *,
    start_sec: float,
    end_sec: float,
    points: list[FaceTrackPoint],
) -> tuple[float, float, float, float] | None:
    """Median corner/screen facecam box used when a segment lacks a face."""
    if scene_map is not None and end_sec > start_sec:
        overlapping = [
            segment
            for segment in scene_map.segments
            if min(end_sec, float(segment.end_sec))
            > max(start_sec, float(segment.start_sec))
        ]
        candidates = [
            segment for segment in overlapping if segment.in_corner
        ]
        if not candidates:
            candidates = [
                segment
                for segment in overlapping
                if segment.is_screen_recording and segment.has_face
            ]
        if candidates:
            return (
                float(
                    statistics.median(
                        float(segment.cx) for segment in candidates
                    )
                ),
                float(
                    statistics.median(
                        float(segment.cy) for segment in candidates
                    )
                ),
                float(
                    statistics.median(
                        float(segment.bw) for segment in candidates
                    )
                ),
                float(
                    statistics.median(
                        float(segment.bh) for segment in candidates
                    )
                ),
            )
    corner_points = [point for point in points if point.in_corner]
    if corner_points:
        return (
            float(statistics.median(point.cx for point in corner_points)),
            float(statistics.median(point.cy for point in corner_points)),
            float(statistics.median(point.bw for point in corner_points)),
            float(statistics.median(point.bh for point in corner_points)),
        )
    return None


def _clip_scene_flags(
    scene_map: SceneMap,
    *,
    start_sec: float,
    end_sec: float,
) -> tuple[bool, bool, bool]:
    """Overlap-weighted (screen, face, corner) flags for one clip."""
    duration = max(1e-6, float(end_sec) - float(start_sec))
    screen = face = corner = 0.0
    for segment in scene_map.segments:
        overlap = max(
            0.0,
            min(end_sec, float(segment.end_sec))
            - max(start_sec, float(segment.start_sec)),
        )
        if overlap <= 0:
            continue
        if segment.is_screen_recording:
            screen += overlap
        if segment.has_face:
            face += overlap
        if segment.in_corner:
            corner += overlap
    return (
        screen / duration >= 0.35,
        face / duration >= 0.5,
        corner / duration >= 0.35,
    )


def _normalize_rotated_bottom(
    source: Path,
    dest: Path,
    *,
    target_width: int,
    bottom_h: int,
) -> Path:
    """Re-encode a rotated bottom video upright, cover-cropped."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    width = int(target_width)
    height = int(bottom_h)
    graph = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},format=yuv420p"
    )
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-i",
            str(source),
            "-vf",
            graph,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-metadata:s:v:0",
            "rotate=0",
            str(dest),
        ],
        timeout=360.0,
        stage="short_bottom_autorotate",
    )
    return dest.resolve()


def _prepare_rotating_asset(
    path: Path,
    *,
    index: int,
    clean_name: str,
    output: Path,
    profile: Any,
    target_width: int,
    bottom_h: int,
    fit_mode: str,
    short_frames: int,
    duration_sec: float,
    warnings_out: list[str] | None = None,
) -> dict[str, Any]:
    """Prepare one rotating bottom item (cover MKV or blur proxy)."""
    asset_id = f"{clean_name}_bottom{index}"
    suffix = path.suffix.casefold()
    broll_dir = output / clean_name / "_dados" / "assets" / "broll"
    if fit_mode == "cover":
        if (
            suffix not in _IMAGE_EXTENSIONS
            and suffix not in _VIDEO_EXTENSIONS
        ):
            raise ValueError("invalid_bottom_media")
        if suffix in _VIDEO_EXTENSIONS:
            try:
                probe = probe_media(path)
            except CoreMediaError as exc:
                raise ValueError("invalid_bottom_media") from exc
            if not probe.has_video or float(probe.duration_sec) < 0.2:
                raise ValueError("invalid_bottom_media")
            if int(getattr(probe, "rotation", 0) or 0) % 360 != 0:
                original_name = path.name
                path = _normalize_rotated_bottom(
                    path,
                    broll_dir / f"{asset_id}_upright.mkv",
                    target_width=int(target_width),
                    bottom_h=int(bottom_h),
                )
                if warnings_out is not None:
                    warnings_out.append(
                        f"short_bottom_media_autorotated:"
                        f"{original_name}"
                    )
        fps = profile.fps_num / max(1, profile.fps_den)
        prepared = _prepare_bottom_cover_clip(
            path,
            broll_dir / f"{clean_name}_bottom{index}.mkv",
            target_width=int(target_width),
            target_height=int(bottom_h),
            duration_sec=float(duration_sec),
            fps=fps,
            motion_index=int(index),
        )
        try:
            prepared_probe = probe_media(prepared)
        except CoreMediaError as exc:
            raise ValueError("invalid_bottom_media") from exc
        frames = int(
            prepared_probe.total_frames
            or max(
                1,
                int(
                    round(
                        float(prepared_probe.duration_sec) * fps
                    )
                ),
            )
        )
        asset = KdenliveAsset(
            asset_id=asset_id,
            path=str(prepared),
            kind="video",
            duration_frames=max(1, frames),
            width=int(target_width),
            height=int(bottom_h),
            fps_num=int(
                prepared_probe.fps_num or profile.fps_num
            ),
            fps_den=int(
                prepared_probe.fps_den or profile.fps_den
            ),
            sample_rate=48000,
            channels=0,
            video_index=max(
                0, int(prepared_probe.video_stream_index)
            ),
            audio_index=-1,
        )
        return {
            "asset_id": asset_id,
            "asset": asset,
            "kind": "video",
            "crop": None,
            "rect": None,
            "usable_frames": max(1, frames),
            "source_in_frame": 0,
        }
    if fit_mode == "blur_bg" and suffix in _IMAGE_EXTENSIONS:
        prepared = _prepare_bottom_image_blurbg(
            path,
            broll_dir / f"{clean_name}_bottom{index}.png",
            width=int(target_width),
            height=int(bottom_h),
        )
        asset = KdenliveAsset(
            asset_id=asset_id,
            path=str(prepared),
            kind="image",
            duration_frames=max(1, int(short_frames)),
            width=int(target_width),
            height=int(bottom_h),
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
        )
        return {
            "asset_id": asset_id,
            "asset": asset,
            "kind": "image",
            "crop": None,
            "rect": None,
        }
    if suffix not in _VIDEO_EXTENSIONS:
        raise ValueError("invalid_bottom_media")
    try:
        probe = probe_media(path)
    except CoreMediaError as exc:
        raise ValueError("invalid_bottom_media") from exc
    if not probe.has_video or float(probe.duration_sec) < 0.2:
        raise ValueError("invalid_bottom_media")
    if int(getattr(probe, "rotation", 0) or 0) % 360 != 0:
        original_name = path.name
        path = _normalize_rotated_bottom(
            path,
            broll_dir / f"{asset_id}_upright.mkv",
            target_width=int(target_width),
            bottom_h=int(bottom_h),
        )
        if warnings_out is not None:
            warnings_out.append(
                f"short_bottom_media_autorotated:{original_name}"
            )
        probe = probe_media(path)
    prepared = _prepare_bottom_video_blurbg(
        path,
        broll_dir / f"{clean_name}_bottom{index}.mkv",
        width=int(target_width),
        height=int(bottom_h),
        start_sec=0.0,
        duration_sec=float(probe.duration_sec),
        probe=probe,
    )
    try:
        prepared_probe = probe_media(prepared)
    except CoreMediaError as exc:
        raise ValueError("invalid_bottom_media") from exc
    fps = profile.fps_num / max(1, profile.fps_den)
    frames = int(
        prepared_probe.total_frames
        or max(
            1,
            int(round(float(prepared_probe.duration_sec) * fps)),
        )
    )
    asset = KdenliveAsset(
        asset_id=asset_id,
        path=str(prepared),
        kind="video",
        duration_frames=max(1, frames),
        width=int(target_width),
        height=int(bottom_h),
        fps_num=int(prepared_probe.fps_num or profile.fps_num),
        fps_den=int(prepared_probe.fps_den or profile.fps_den),
        sample_rate=48000,
        channels=0,
        video_index=max(0, int(prepared_probe.video_stream_index)),
        audio_index=-1,
    )
    return {
        "asset_id": asset_id,
        "asset": asset,
        "kind": "video",
        "crop": None,
        "rect": None,
        "usable_frames": max(1, frames),
        "source_in_frame": 0,
    }


def _prepare_single_bottom_cover(
    bottom_path: Path,
    *,
    clean_name: str,
    output: Path,
    profile: Any,
    target_width: int,
    top_h: int,
    bottom_h: int,
    short_duration: float,
    short_frames: int,
    fps: float,
    warnings_out: list[str] | None = None,
    source_in_sec: float = 0.0,
) -> tuple[KdenliveAsset, list[KdenliveClipItem]]:
    """Prepare one bottom media as cover+Ken Burns MKV placed in V2."""
    suffix = bottom_path.suffix.casefold()
    if (
        suffix not in _IMAGE_EXTENSIONS
        and suffix not in _VIDEO_EXTENSIONS
    ):
        raise ValueError("invalid_bottom_media")
    broll_dir = output / clean_name / "_dados" / "assets" / "broll"
    prepared_path = bottom_path
    if suffix in _VIDEO_EXTENSIONS:
        try:
            probe = probe_media(bottom_path)
        except CoreMediaError as exc:
            raise ValueError("invalid_bottom_media") from exc
        if not probe.has_video:
            raise ValueError("invalid_bottom_media")
        if float(probe.duration_sec) < 0.2:
            raise ValueError("short_bottom_media_too_short")
        if int(getattr(probe, "rotation", 0) or 0) % 360 != 0:
            original_name = bottom_path.name
            prepared_path = _normalize_rotated_bottom(
                bottom_path,
                broll_dir / f"{clean_name}_bottom_upright.mkv",
                target_width=int(target_width),
                bottom_h=int(bottom_h),
            )
            if warnings_out is not None:
                warnings_out.append(
                    f"short_bottom_media_autorotated:{original_name}"
                )
            try:
                probe = probe_media(prepared_path)
            except CoreMediaError as exc:
                raise ValueError("invalid_bottom_media") from exc
            if not probe.has_video:
                raise ValueError("invalid_bottom_media")
    prepared = _prepare_bottom_cover_clip(
        prepared_path,
        broll_dir / f"{clean_name}_bottom.mkv",
        target_width=int(target_width),
        target_height=int(bottom_h),
        duration_sec=float(short_duration),
        fps=float(fps),
        motion_index=0,
        source_in_sec=(
            float(source_in_sec) if source_in_sec else 0.0
        ),
    )
    try:
        prepared_probe = probe_media(prepared)
    except CoreMediaError as exc:
        raise ValueError("invalid_bottom_media") from exc
    frames = int(
        prepared_probe.total_frames
        or max(
            1,
            int(
                round(
                    float(prepared_probe.duration_sec) * float(fps)
                )
            ),
        )
    )
    usable = max(1, frames)
    asset = KdenliveAsset(
        asset_id=f"{clean_name}_bottom",
        path=str(prepared),
        kind="video",
        duration_frames=usable,
        width=int(target_width),
        height=int(bottom_h),
        fps_num=int(prepared_probe.fps_num or profile.fps_num),
        fps_den=int(prepared_probe.fps_den or profile.fps_den),
        sample_rate=48000,
        channels=0,
        video_index=max(0, int(prepared_probe.video_stream_index)),
        audio_index=-1,
    )
    rect = _static_rect(
        0, int(top_h), int(target_width), int(bottom_h)
    )
    clips: list[KdenliveClipItem] = []
    cursor = 0
    while cursor < int(short_frames):
        take = min(usable, int(short_frames) - cursor)
        clips.append(
            KdenliveClipItem(
                asset_id=asset.asset_id,
                timeline_in_frame=cursor,
                source_in_frame=0,
                duration_frames=take,
                av_group_key=f"{clean_name}_bottom",
                crop=None,
                transform_keyframes=[
                    KdenliveTransformKeyframe.model_validate(
                        dict(rect)
                    )
                ],
            )
        )
        cursor += take
    return asset, clips


def create_short_project(
    *,
    output_dir: Path,
    start_sec: float,
    end_sec: float,
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    layout: ShortLayout = "full_face",
    bottom_media_path: str = "",
    bottom_media_paths: list[str] | None = None,
    bottom_media_start_sec: float = 0.0,
    bottom_fit_mode: Literal["cover", "blur_bg"] = "cover",
    subtitle_ass_path: str = "",
    track_face: bool = True,
    speaker_x_hint: float | None = None,
    generate_qa_sheet: bool = False,
    qa_timeout_sec: float = 0.0,
    split_ratio: float = 0.50,
    max_loop_repeats: float | None = None,
    short_name: str = "short_01",
    target_width: int = 1080,
    target_height: int = 1920,
) -> ShortCreateResult:
    """Create a 9:16 Short envelope project without generating MP4."""
    _create_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_short_input")
    if end_sec <= start_sec or start_sec < 0:
        raise ValueError("invalid_short_bounds")
    if layout == "split_screen" and not (0.15 <= split_ratio <= 0.85):
        raise ValueError("invalid_split_ratio")
    if bottom_fit_mode not in {"cover", "blur_bg"}:
        raise ValueError("invalid_bottom_fit_mode")
    if speaker_x_hint is not None and not (
        0.0 <= float(speaker_x_hint) <= 1.0
    ):
        raise ValueError("invalid_speaker_x_hint")
    output = Path(output_dir)
    _raw_bottoms = list(bottom_media_paths or [])
    if not _raw_bottoms and bottom_media_path:
        _raw_bottoms = [bottom_media_path]
    subtitle_path: Path | None = None
    if subtitle_ass_path:
        subtitle_path = Path(subtitle_ass_path).expanduser()
        if not subtitle_path.is_absolute():
            subtitle_path = Path.cwd() / subtitle_path
        if not subtitle_path.is_file():
            raise FileNotFoundError("subtitle_not_found")
        subtitle_path = subtitle_path.resolve()

    if job_state_path is not None:
        _candidate = Path(job_state_path).expanduser()
        if _candidate.is_file() and _candidate.suffix.lower() not in {
            ".json"
        }:
            _cloned: dict[str, Any] = {}
            try:
                _cloned = clone_cached_base_job(
                    _candidate.resolve(),
                    output / "_shared_clone",
                )
            except Exception:  # noqa: BLE001 - cache is best-effort
                _cloned = {}
            if _cloned.get("hit") and _cloned.get("job_state_path"):
                job_state_path = Path(
                    str(_cloned["job_state_path"])
                )
            elif _candidate.suffix.lower() in _VIDEO_EXTENSIONS:
                video_path = str(_candidate)
                job_state_path = None
    transcript: EditedTranscript
    base: BaseTimeline
    source_video: Path
    original_job: JobState | None = None
    original_job_dir: Path | None = None
    original_job_path: Path | None = None
    if job_state_path is not None:
        original_job_path = Path(job_state_path).expanduser()
        original_job_dir = original_job_path.resolve().parent
        original_job = read_json_model(original_job_path, JobState)
        base = _load_base_timeline(original_job, original_job_path)
        transcript = _load_transcript(
            original_job,
            original_job_path,
            Path(transcript_path) if transcript_path else None,
        )
        source_video = _resolve_path(
            original_job_path.parent,
            original_job.source_video,
        )
    else:
        video = Path(str(video_path)).expanduser().resolve()
        base = base_timeline_from_video(video)
        transcript, _resolved = resolve_transcript(
            video,
            transcript_path=(
                Path(transcript_path) if transcript_path else None
            ),
            work_dir=output / "work",
        )
        source_video = video

    if (
        not _raw_bottoms
        and layout in {"split_screen", "faceless_broll"}
        and original_job is not None
        and original_job_path is not None
    ):
        _raw_bottoms = _discover_job_broll_media(
            original_job_path, original_job
        )
    bottom_paths: list[Path] = []
    for _raw in _raw_bottoms:
        _candidate = Path(str(_raw)).expanduser()
        if not _candidate.is_absolute():
            _candidate = Path.cwd() / _candidate
        if not _candidate.is_file():
            raise FileNotFoundError("short_bottom_media_missing")
        bottom_paths.append(_candidate.resolve())
    bottom_path: Path | None = bottom_paths[0] if bottom_paths else None
    if layout == "faceless_broll" and not bottom_paths:
        raise ValueError("faceless_broll_requires_media")

    scene_map_obj: SceneMap | None = None
    if original_job is not None:
        _job_profile = resolve_job_profile(original_job)
        if speaker_x_hint is None and _job_profile.speaker_x_hint is not None:
            speaker_x_hint = float(_job_profile.speaker_x_hint)
        scene_map_obj = load_scene_map(original_job)
    edited_duration = float(base.edited_duration_sec)
    if edited_duration <= 0:
        edited_duration = float(transcript.edited_duration_sec)
    if start_sec >= edited_duration:
        raise ValueError("invalid_short_bounds")
    end_sec = min(float(end_sec), edited_duration)
    if end_sec <= start_sec:
        raise ValueError("invalid_short_bounds")

    original_profile = base.profile
    source_asset = next(
        (asset for asset in base.assets if asset.kind == "video"),
        base.assets[0] if base.assets else None,
    )
    source_width = int(
        source_asset.width if source_asset else original_profile.width
    )
    source_height = int(
        source_asset.height if source_asset else original_profile.height
    )
    if source_width <= 0:
        source_width = original_profile.width
    if source_height <= 0:
        source_height = original_profile.height

    sliced_base = slice_base_timeline(
        base,
        float(start_sec),
        float(end_sec),
        target_width=int(target_width),
        target_height=int(target_height),
    )
    sliced_transcript = slice_edited_transcript(
        transcript,
        float(start_sec),
        float(end_sec),
        target_width=int(target_width),
        target_height=int(target_height),
    )
    short_duration = float(sliced_base.edited_duration_sec)
    short_frames = max(
        1,
        _frame_at(short_duration, sliced_base.profile),
    )

    clean_name_early = _sanitize_name(short_name)
    points: list[FaceTrackPoint] = []
    tracking_method = "centered_fallback"
    segment_tracking: list[dict[str, Any]] = []
    short_warnings: list[str] = []
    bottom_media_repeat_factor = 0.0
    adapted_non_screen_segments_count = 0
    pip_segments_count = 0
    if layout in {"split_screen", "faceless_broll"} and bottom_paths:
        _unique_bottom_duration = 0.0
        for _bottom in bottom_paths:
            if _bottom.suffix.lower() in _VIDEO_EXTENSIONS:
                try:
                    _unique_bottom_duration += float(
                        probe_media(_bottom).duration_sec
                    )
                except CoreMediaError:
                    _unique_bottom_duration += 0.0
        if _unique_bottom_duration > 0:
            bottom_media_repeat_factor = round(
                short_duration / max(0.1, _unique_bottom_duration), 2
            )
            if bottom_media_repeat_factor > 3.0:
                if (
                    max_loop_repeats is not None
                    and bottom_media_repeat_factor
                    > float(max_loop_repeats)
                ):
                    raise ValueError(
                        "short_bottom_media_loop_exceeded"
                    )
                short_warnings.append(
                    "short_bottom_media_excessive_loop"
                )
    if speaker_x_hint is not None:
        source_segments = map_edited_window_to_source(
            base,
            float(start_sec),
            float(end_sec),
        )
        points, tracking_method, segment_tracking = (
            track_speaker_from_segments_detailed(
                source_video,
                source_segments,
                speaker_x_hint=float(speaker_x_hint),
            )
        )
    elif track_face and layout != "faceless_broll":
        scene_points: list[FaceTrackPoint] = []
        scene_tracking: list[dict[str, Any]] = []
        if scene_map_obj is not None:
            scene_points, scene_tracking = _points_from_scene_map(
                scene_map_obj,
                start_sec=float(start_sec),
                end_sec=float(end_sec),
            )
        if scene_points:
            points = scene_points
            tracking_method = "scene_map"
            segment_tracking = scene_tracking
        else:
            source_segments = map_edited_window_to_source(
                base,
                float(start_sec),
                float(end_sec),
            )
            points, tracking_method, segment_tracking = (
                track_speaker_from_segments_detailed(
                    source_video,
                    source_segments,
                    progress_dir=output / clean_name_early / "work",
                )
            )
    if tracking_method == "centered_fallback":
        short_warnings.append("face_tracking_fallback_centered")
    if points:
        speaker_cx_median = float(
            statistics.median(point.cx for point in points)
        )
    elif speaker_x_hint is not None:
        speaker_cx_median = float(speaker_x_hint)
    else:
        speaker_cx_median = 0.5

    video_tracks = [
        track for track in sliced_base.tracks if track.kind == "video"
    ]
    if layout == "faceless_broll":
        _assets, _clips, _unused_bottoms = _rotating_bottom_clips(
            bottom_paths,
            clean_name=clean_name_early,
            output=output,
            profile=sliced_base.profile,
            top_h=0,
            bottom_h=int(target_height),
            target_width=int(target_width),
            short_frames=short_frames,
            window_sec=None,
            fit_mode=bottom_fit_mode,
            bottom_media_start_sec=float(bottom_media_start_sec),
        )
        _tracks = []
        for _track in sliced_base.tracks:
            if _track.kind == "video" and _track.name == "V1":
                _tracks.append(
                    _track.model_copy(update={"clips": []})
                )
            else:
                _tracks.append(_track)
        _tracks.append(
            KdenliveTrackSpec(
                name="V2", kind="video", clips=_clips
            )
        )
        if _unused_bottoms:
            short_warnings.append(
                "short_bottom_media_unused:"
                + ",".join(path.name for path in _unused_bottoms)
            )
        sliced_base = sliced_base.model_copy(
            update={
                "tracks": _tracks,
                "assets": [*sliced_base.assets, *_assets],
            }
        )
    elif layout == "full_face":
        # Cover-fill qtblend per clip (no avfilter.crop): the
        # uncropped producer is scaled to cover the whole
        # 1080x1920 canvas (never letterboxed by MLT's crop
        # normalizer) and camera_fx composes cleanly on top via
        # the envelope's base-transform composition.
        _fps_ff = sliced_base.profile.fps_num / max(
            1, sliced_base.profile.fps_den
        )
        _corner_warned = False
        new_tracks: list[KdenliveTrackSpec] = []
        for track in sliced_base.tracks:
            if track.kind != "video":
                new_tracks.append(track)
                continue
            clips = []
            for clip in track.clips:
                _clip_start = clip.timeline_in_frame / _fps_ff
                _clip_end = (
                    clip.timeline_in_frame + clip.duration_frames
                ) / _fps_ff
                _seg_points = [
                    pt
                    for pt in points
                    if _clip_start <= pt.time_sec < _clip_end
                ] or points
                _cx = (
                    float(
                        statistics.median(
                            pt.cx for pt in _seg_points
                        )
                    )
                    if _seg_points
                    else speaker_cx_median
                )
                _cy = (
                    float(
                        statistics.median(
                            pt.cy for pt in _seg_points
                        )
                    )
                    if _seg_points
                    else 0.5
                )
                _bw = (
                    float(
                        statistics.median(
                            pt.bw for pt in _seg_points
                        )
                    )
                    if _seg_points
                    else 0.0
                )
                _rect = _cover_area_rect(
                    source_width=source_width,
                    source_height=source_height,
                    area_width=int(target_width),
                    area_height=int(target_height),
                    origin_x=0,
                    origin_y=0,
                    center_x_frac=_cx,
                    center_y_frac=_cy,
                )
                if _is_corner_face(_seg_points, _cx, _bw):
                    if not _corner_warned:
                        short_warnings.append(
                            "pip_corner_face_detected_"
                            "consider_screen_speaker_split"
                        )
                        _corner_warned = True
                    _rect = _zoom_cover_rect(
                        _rect,
                        zoom=1.45,
                        center_x_frac=_cx,
                        center_y_frac=_cy,
                        area_width=int(target_width),
                        area_height=int(target_height),
                    )
                clips.append(
                    clip.model_copy(
                        update={
                            "crop": None,
                            "transform_keyframes": [
                                KdenliveTransformKeyframe.model_validate(
                                    dict(_rect)
                                )
                            ],
                        }
                    )
                )
            new_tracks.append(
                track.model_copy(update={"clips": clips})
            )
        sliced_base = sliced_base.model_copy(
            update={"tracks": new_tracks}
        )
    else:
        is_speaker_split = layout == "screen_speaker_split"
        if is_speaker_split:
            top_h = int(target_height) // 2
        else:
            top_h = int(round(int(target_height) * float(split_ratio)))
        if top_h % 2:
            top_h -= 1
        top_h = max(2, min(int(target_height) - 2, top_h))
        bottom_h = int(target_height) - top_h
        if points:
            center_x = float(statistics.median(p.cx for p in points))
            center_y = float(statistics.median(p.cy for p in points))
        else:
            center_x = 0.5
            center_y = 0.5
        presenter_crop: KdenliveCropSpec | None = None
        if not is_speaker_split:
            presenter_crop = _safe_face_crop_spec(
                points,
                source_width=source_width,
                source_height=source_height,
                target_width=int(target_width),
                target_height=top_h,
            ) or _cover_crop_spec(
                source_width=source_width,
                source_height=source_height,
                aspect=int(target_width) / top_h,
                center_x_frac=center_x,
                center_y_frac=center_y,
            )
        # Cover rect (not a static rect): MLT's avfilter.crop does
        # not propagate cropped geometry to a following qtblend, so
        # the rect must frame the uncropped producer to cover the
        # top area in every MLT build (Kdenlive included).
        top_rect = _cover_area_rect(
            source_width=source_width,
            source_height=source_height,
            area_width=int(target_width),
            area_height=top_h,
            origin_x=0,
            origin_y=0,
            center_x_frac=center_x,
            center_y_frac=center_y,
        )
        if layout == "split_screen" and points:
            _median_bw = float(
                statistics.median(point.bw for point in points)
            )
            if _is_corner_face(points, center_x, _median_bw):
                short_warnings.append(
                    "pip_corner_face_detected_"
                    "consider_screen_speaker_split"
                )
                top_rect = _zoom_cover_rect(
                    top_rect,
                    zoom=1.45,
                    center_x_frac=center_x,
                    center_y_frac=center_y,
                    area_width=int(target_width),
                    area_height=top_h,
                )
        bottom_rect = _static_rect(
            0, top_h, int(target_width), bottom_h
        )
        new_tracks = []
        _fps = (
            sliced_base.profile.fps_num / sliced_base.profile.fps_den
        )
        _fallback_pip: tuple[float, float, float, float] | None = None
        _seg_full_face: set[tuple[int, int]] = set()
        if is_speaker_split:
            _fallback_pip = _compute_fallback_pip(
                scene_map_obj,
                start_sec=float(start_sec),
                end_sec=float(end_sec),
                points=points,
            )
        if is_speaker_split and scene_map_obj is not None:
            for _track in sliced_base.tracks:
                if _track.kind != "video":
                    continue
                for _clip in _track.clips:
                    _abs_start = float(start_sec) + (
                        _clip.timeline_in_frame / _fps
                    )
                    _abs_end = _abs_start + (
                        _clip.duration_frames / _fps
                    )
                    _key = (
                        _clip.timeline_in_frame,
                        _clip.duration_frames,
                    )
                    _clip_screen, _clip_face, _clip_corner = (
                        _clip_scene_flags(
                            scene_map_obj,
                            start_sec=_abs_start,
                            end_sec=_abs_end,
                        )
                    )
                    if (
                        not _clip_screen
                        and _clip_face
                        and not _clip_corner
                    ):
                        _seg_full_face.add(_key)
            adapted_non_screen_segments_count = len(
                _seg_full_face
            )
        for track in sliced_base.tracks:
            if track.kind != "video":
                new_tracks.append(track)
                continue
            clips = []
            for clip in track.clips:
                if is_speaker_split:
                    _clip_start = clip.timeline_in_frame / _fps
                    _clip_end = (
                        clip.timeline_in_frame
                        + clip.duration_frames
                    ) / _fps
                    _seg_cx, _seg_cy, _seg_bw, _seg_bh = (
                        _segment_face_box(
                            points,
                            clip_start=_clip_start,
                            clip_end=_clip_end,
                        )
                    )
                    _seg_key = (
                        clip.timeline_in_frame,
                        clip.duration_frames,
                    )
                    if _seg_key in _seg_full_face:
                        # Genuine full-presenter camera segment:
                        # cover the whole 9:16 frame.
                        _seg_crop = None
                        _seg_rect = _cover_area_rect(
                            source_width=source_width,
                            source_height=source_height,
                            area_width=int(target_width),
                            area_height=int(target_height),
                            origin_x=0,
                            origin_y=0,
                            center_x_frac=_seg_cx,
                            center_y_frac=_seg_cy,
                        )
                    else:
                        # Screen/no-face segment: pure qtblend
                        # close-up of the presenter face (no
                        # avfilter.crop) using fallback PiP when
                        # available; V2 covers the bottom half.
                        if _fallback_pip is not None:
                            _seg_cx, _seg_cy, _seg_bw, _seg_bh = (
                                _fallback_pip
                            )
                        _seg_crop = None
                        _seg_rect = _closeup_face_rect(
                            source_width=source_width,
                            source_height=source_height,
                            area_width=int(target_width),
                            area_height=top_h,
                            cx=_seg_cx,
                            cy=_seg_cy,
                            bw=_seg_bw,
                            bh=_seg_bh,
                        )
                else:
                    _seg_crop = presenter_crop
                    _seg_rect = top_rect
                clips.append(
                    clip.model_copy(
                        update={
                            "crop": _seg_crop,
                            "transform_keyframes": [
                                KdenliveTransformKeyframe.model_validate(
                                    dict(_seg_rect)
                                )
                            ],
                        }
                    )
                )
            new_tracks.append(
                track.model_copy(update={"clips": clips})
            )
        sliced_base = sliced_base.model_copy(
            update={"tracks": new_tracks}
        )

        clean_name = _sanitize_name(short_name)
        if layout == "split_screen" and len(bottom_paths) >= 2:
            _assets2, _clips2, _unused2 = _rotating_bottom_clips(
                bottom_paths,
                clean_name=clean_name,
                output=output,
                profile=sliced_base.profile,
                top_h=top_h,
                bottom_h=bottom_h,
                target_width=int(target_width),
                short_frames=short_frames,
                window_sec=None,
                fit_mode=bottom_fit_mode,
                bottom_media_start_sec=float(
                    bottom_media_start_sec
                ),
                warnings_out=short_warnings,
            )
            if _unused2:
                short_warnings.append(
                    "short_bottom_media_unused:"
                    + ",".join(path.name for path in _unused2)
                )
            sliced_base = sliced_base.model_copy(
                update={
                    "assets": [*sliced_base.assets, *_assets2],
                    "tracks": [
                        *sliced_base.tracks,
                        KdenliveTrackSpec(
                            name="V2", kind="video", clips=_clips2
                        ),
                    ],
                }
            )
        elif bottom_path is not None:
            if bottom_fit_mode == "cover":
                bottom_asset, bottom_clips = _prepare_single_bottom_cover(
                    bottom_path,
                    clean_name=clean_name,
                    output=output,
                    profile=sliced_base.profile,
                    target_width=int(target_width),
                    top_h=top_h,
                    bottom_h=bottom_h,
                    short_duration=short_duration,
                    short_frames=short_frames,
                    fps=_fps,
                    warnings_out=short_warnings,
                )
            elif bottom_path.suffix.lower() in _IMAGE_EXTENSIONS:
                prepared_bottom = _prepare_bottom_image_blurbg(
                    bottom_path,
                    output
                    / clean_name
                    / "_dados"
                    / "assets"
                    / "broll"
                    / f"{clean_name}_bottom.png",
                    width=int(target_width),
                    height=bottom_h,
                )
                bottom_asset = KdenliveAsset(
                    asset_id=f"{clean_name}_bottom",
                    path=str(prepared_bottom),
                    kind="image",
                    duration_frames=short_frames,
                    width=int(target_width),
                    height=bottom_h,
                    fps_num=sliced_base.profile.fps_num,
                    fps_den=sliced_base.profile.fps_den,
                )
                bottom_clips = [
                    KdenliveClipItem(
                        asset_id=bottom_asset.asset_id,
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=short_frames,
                        av_group_key=f"{clean_name}_bottom",
                        transform_keyframes=[
                            KdenliveTransformKeyframe.model_validate(
                                dict(bottom_rect)
                            )
                        ],
                    )
                ]
            elif bottom_path.suffix.lower() in _VIDEO_EXTENSIONS:
                try:
                    probe = probe_media(bottom_path)
                except CoreMediaError as exc:
                    raise ValueError("invalid_bottom_media") from exc
                if not probe.has_video:
                    raise ValueError("invalid_bottom_media")
                if float(probe.duration_sec) < 0.2:
                    raise ValueError("short_bottom_media_too_short")
                if int(getattr(probe, "rotation", 0) or 0) % 360 != 0:
                    original_name = bottom_path.name
                    bottom_path = _normalize_rotated_bottom(
                        bottom_path,
                        output
                        / clean_name
                        / "_dados"
                        / "assets"
                        / "broll"
                        / f"{clean_name}_bottom_upright.mkv",
                        target_width=int(target_width),
                        bottom_h=bottom_h,
                    )
                    short_warnings.append(
                        "short_bottom_media_autorotated:"
                        f"{original_name}"
                    )
                    try:
                        probe = probe_media(bottom_path)
                    except CoreMediaError as exc:
                        raise ValueError("invalid_bottom_media") from exc
                    if not probe.has_video:
                        raise ValueError("invalid_bottom_media")
                prepared_bottom_video = _prepare_bottom_video_blurbg(
                    bottom_path,
                    output
                    / clean_name
                    / "_dados"
                    / "assets"
                    / "broll"
                    / f"{clean_name}_bottom_blur.mkv",
                    width=int(target_width),
                    height=bottom_h,
                    start_sec=float(bottom_media_start_sec),
                    duration_sec=short_duration,
                    probe=probe,
                )
                try:
                    prepared_probe = probe_media(prepared_bottom_video)
                except CoreMediaError as exc:
                    raise ValueError("invalid_bottom_media") from exc
                bottom_asset = KdenliveAsset(
                    asset_id=f"{clean_name}_bottom",
                    path=str(prepared_bottom_video),
                    kind="video",
                    duration_frames=short_frames,
                    width=int(target_width),
                    height=bottom_h,
                    fps_num=prepared_probe.fps_num
                    or sliced_base.profile.fps_num,
                    fps_den=prepared_probe.fps_den
                    or sliced_base.profile.fps_den,
                    sample_rate=48000,
                    channels=0,
                    video_index=max(
                        0, prepared_probe.video_stream_index
                    ),
                    audio_index=-1,
                )
                bottom_clips = [
                    KdenliveClipItem(
                        asset_id=bottom_asset.asset_id,
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=short_frames,
                        av_group_key=f"{clean_name}_bottom",
                        transform_keyframes=[
                            KdenliveTransformKeyframe.model_validate(
                                dict(bottom_rect)
                            )
                        ],
                    )
                ]
            else:
                raise ValueError("invalid_bottom_media")
            sliced_base = sliced_base.model_copy(
                update={
                    "assets": [
                        *sliced_base.assets,
                        bottom_asset,
                    ],
                    "tracks": [
                        *sliced_base.tracks,
                        KdenliveTrackSpec(
                            name="V2",
                            kind="video",
                            clips=bottom_clips,
                        ),
                    ],
                }
            )
        else:
            first_clip = video_tracks[0].clips[0] if (
                video_tracks and video_tracks[0].clips
            ) else None
            new_bottom_assets: list[KdenliveAsset] = []
            if is_speaker_split and video_tracks and video_tracks[0].clips:
                # Screen segments in V2 are pre-cut 1080x960 MKVs
                # cropped away from the facecam (no avfilter.crop,
                # zero presenter leak) placed with a static rect in
                # the bottom half. Full-presenter segments keep
                # full_face in V1 and stay out of V2.
                _mirror_clips = list(video_tracks[0].clips)
                if scene_map_obj is not None:
                    _mirror_clips = [
                        seg_clip
                        for seg_clip in _mirror_clips
                        if (
                            seg_clip.timeline_in_frame,
                            seg_clip.duration_frames,
                        )
                        not in _seg_full_face
                    ]
                    if not _mirror_clips:
                        short_warnings.append(
                            "screen_speaker_split_no_screen_segments_"
                            "used_full_face"
                        )
                    elif _seg_full_face:
                        short_warnings.append(
                            "screen_speaker_split_adapted_non_screen_"
                            "segments"
                        )
                pip_segments_count = len(_mirror_clips)
                _screen_rect = KdenliveTransformKeyframe.model_validate(
                    dict(
                        _static_rect(
                            0, top_h, int(target_width), bottom_h
                        )
                    )
                )
                bottom_clips: list[KdenliveClipItem] = []
                for _screen_index, seg_clip in enumerate(
                    _mirror_clips, start=1
                ):
                    _seg_cx, _seg_cy, _seg_bw, _seg_bh = (
                        _segment_face_box(
                            points,
                            clip_start=(
                                seg_clip.timeline_in_frame / _fps
                            ),
                            clip_end=(
                                seg_clip.timeline_in_frame
                                + seg_clip.duration_frames
                            ) / _fps,
                        )
                    )
                    if _fallback_pip is not None:
                        _seg_cx, _seg_cy, _seg_bw, _seg_bh = (
                            _fallback_pip
                        )
                    _crop_rect = _compute_screen_only_crop(
                        source_width=source_width,
                        source_height=source_height,
                        target_width=int(target_width),
                        bottom_h=bottom_h,
                        cx=_seg_cx,
                        cy=_seg_cy,
                        bw=_seg_bw,
                        bh=_seg_bh,
                    )
                    _screen_asset_id = (
                        f"{clean_name}_screen{_screen_index}"
                    )
                    _screen_path = _prepare_screen_split_clip(
                        source_video,
                        output
                        / clean_name
                        / "_dados"
                        / "assets"
                        / "broll"
                        / f"{clean_name}_screen_{_screen_index}.mkv",
                        source_in_sec=(
                            seg_clip.source_in_frame / _fps
                        ),
                        duration_sec=(
                            seg_clip.duration_frames / _fps
                        ),
                        crop_rect=_crop_rect,
                        target_width=int(target_width),
                        bottom_h=bottom_h,
                        fps=_fps,
                    )
                    try:
                        _screen_probe = probe_media(_screen_path)
                    except CoreMediaError as exc:
                        raise ValueError(
                            "invalid_screen_split_clip"
                        ) from exc
                    _screen_frames = int(
                        _screen_probe.total_frames
                        or max(
                            1,
                            int(
                                round(
                                    float(_screen_probe.duration_sec)
                                    * _fps
                                )
                            ),
                        )
                    )
                    new_bottom_assets.append(
                        KdenliveAsset(
                            asset_id=_screen_asset_id,
                            path=str(_screen_path),
                            kind="video",
                            duration_frames=max(1, _screen_frames),
                            width=int(_screen_probe.width),
                            height=int(_screen_probe.height),
                            fps_num=int(
                                _screen_probe.fps_num
                                or sliced_base.profile.fps_num
                            ),
                            fps_den=int(
                                _screen_probe.fps_den
                                or sliced_base.profile.fps_den
                            ),
                            sample_rate=48000,
                            channels=0,
                            video_index=max(
                                0,
                                int(_screen_probe.video_stream_index),
                            ),
                            audio_index=-1,
                        )
                    )
                    bottom_clips.append(
                        KdenliveClipItem(
                            asset_id=_screen_asset_id,
                            timeline_in_frame=(
                                seg_clip.timeline_in_frame
                            ),
                            source_in_frame=0,
                            duration_frames=seg_clip.duration_frames,
                            av_group_key=f"{clean_name}_bottom",
                            crop=None,
                            transform_keyframes=[_screen_rect],
                        )
                    )
            else:
                fallback_asset, bottom_clips = (
                    _prepare_single_bottom_cover(
                        source_video,
                        clean_name=clean_name,
                        output=output,
                        profile=sliced_base.profile,
                        target_width=int(target_width),
                        top_h=top_h,
                        bottom_h=bottom_h,
                        short_duration=short_duration,
                        short_frames=short_frames,
                        fps=_fps,
                        warnings_out=short_warnings,
                        source_in_sec=(
                            first_clip.source_in_frame / _fps
                            if first_clip
                            else float(start_sec)
                        ),
                    )
                )
                new_bottom_assets.append(fallback_asset)
            sliced_base = sliced_base.model_copy(
                update={
                    "assets": [
                        *sliced_base.assets,
                        *new_bottom_assets,
                    ],
                    "tracks": [
                        *sliced_base.tracks,
                        KdenliveTrackSpec(
                            name="V2",
                            kind="video",
                            clips=bottom_clips,
                        ),
                    ],
                }
            )

    clean_name = _sanitize_name(short_name)
    short_dir = output / clean_name
    short_dir.mkdir(parents=True, exist_ok=True)
    layout_dados = ensure_project_layout(short_dir)
    base_path = layout_dados.state_dir / f"{clean_name}_base_timeline.json"
    transcript_out = (
        layout_dados.state_dir / f"{clean_name}_edited_transcript.json"
    )
    job_path_out = layout_dados.state_dir / f"{clean_name}_job_state.json"
    kdenlive_path = short_dir / f"{clean_name}.kdenlive"
    write_json_atomic(base_path, sliced_base)
    write_json_atomic(transcript_out, sliced_transcript)

    manifests: dict[str, str] = {}
    completed = ["shorts"]
    if subtitle_path is not None:
        captions_manifest = StageManifest(
            stage="captions",
            base_video=base.source_video,
            assets=[
                AssetEntry(
                    asset_id="short_ass",
                    stage="captions",
                    kind="subtitle",
                    path=str(subtitle_path),
                    start_sec=0.0,
                    end_sec=short_duration,
                    duration_sec=short_duration,
                    z_hint=40,
                    provider="vf-shorts",
                )
            ],
            kdenlive_path=str(kdenlive_path.resolve()),
            created_at_utc=datetime.now(UTC).isoformat(),
        )
        captions_path = layout_dados.manifests_dir / "captions.json"
        write_json_atomic(captions_path, captions_manifest)
        manifests["captions"] = str(captions_path.resolve())
        completed.append("captions")

    aligned_words_path = _propagate_aligned_words(
        original_job,
        original_job_dir,
        layout_dados.state_dir,
        float(start_sec),
        float(end_sec),
    )
    envelope_path = _slice_audio_envelope(
        original_job,
        original_job_dir,
        float(start_sec),
        float(end_sec),
        layout_dados.state_dir,
    )
    try:
        _video_fingerprint = compute_video_fingerprint(source_video)
    except Exception:  # noqa: BLE001 - fingerprint is best-effort
        _video_fingerprint = ""
    job = JobState(
        job_id=clean_name,
        project_dir=str(short_dir.resolve()),
        source_video=str(source_video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_out.resolve()),
        cut_aligned_words_path=aligned_words_path,
        kdenlive_path=str(kdenlive_path.resolve()),
        channel_profile=(
            str(original_job.channel_profile or "")
            if original_job is not None
            else ""
        ),
        hide_v1=layout == "faceless_broll"
        or bool(
            original_job is not None and original_job.hide_v1
        ),
        audio_envelope_path=envelope_path,
        layout_version=2,
        video_fingerprint=_video_fingerprint,
        completed_stages=completed,
        manifests=manifests,
    )
    write_json_atomic(job_path_out, job)
    upload_md_path = _write_shorts_upload_md(
        layout_dados.relatorios_dir,
        short_name=clean_name,
        layout=layout,
        start_sec=float(start_sec),
        end_sec=float(end_sec),
        duration_sec=short_duration,
        transcript=sliced_transcript,
    )
    compile_envelope_kdenlive(job_path_out, kdenlive_path)
    qa_sheet_path_str = ""
    if generate_qa_sheet:
        qa_timestamps: list[float] | None = [
            fraction * short_duration
            for fraction in (0.08, 0.24, 0.42, 0.58, 0.76, 0.92)
        ]
        qa_payload = generate_qa_contact_sheet(
            kdenlive_path,
            short_dir,
            timestamps_sec=qa_timestamps,
            timeout_sec=float(qa_timeout_sec),
            job_state_path=job_path_out,
            min_frames=6,
        )
        if qa_payload.get("ok"):
            qa_sheet_path_str = str(qa_payload.get("qa_sheet_path") or "")
        else:
            short_warnings.append(
                "qa_sheet_failed: "
                + str(qa_payload.get("error_code") or "unknown")
            )
    try:
        record_stage_metric(
            short_dir,
            "shorts",
            time.perf_counter() - _create_started,
            {"layout": layout, "short_name": clean_name},
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        short_warnings.append(
            f"run_metrics_failed: {type(exc).__name__}"
        )
    return ShortCreateResult(
        short_name=clean_name,
        output_dir=str(short_dir.resolve()),
        kdenlive_path=str(kdenlive_path.resolve()),
        job_state_path=str(job_path_out.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_out.resolve()),
        layout=layout,
        start_sec=float(start_sec),
        end_sec=float(end_sec),
        duration_sec=short_duration,
        width=int(target_width),
        height=int(target_height),
        face_points=len(points),
        subtitle_ass_path=(
            str(subtitle_path) if subtitle_path is not None else ""
        ),
        tracking_method=tracking_method,
        speaker_cx_median=speaker_cx_median,
        qa_sheet_path=qa_sheet_path_str,
        upload_md_path=str(upload_md_path.resolve()),
        segment_tracking=segment_tracking,
        recommended_caption_size="grande",
        recommended_caption_position="lower_third",
        bottom_media_repeat_factor=bottom_media_repeat_factor,
        adapted_non_screen_segments_count=(
            adapted_non_screen_segments_count
        ),
        pip_segments_count=pip_segments_count,
        warnings=short_warnings,
    )


def render_short_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render a Short .kdenlive to MP4 explicitly through melt."""
    project = Path(kdenlive_path)
    output = (
        Path(output_mp4_path)
        if output_mp4_path is not None
        else project.with_suffix(".mp4")
    )
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
````

## File: vf-shorts/src/vf_shorts/setup_local.py
````python
"""Register vf-shorts in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-shorts"
_GUIDE_FILENAME = "VF_SHORTS_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-shorts")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-shorts-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-shorts MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-shorts/tests/test_shorts_phase1_hooks_and_tracker.py
````python
from __future__ import annotations

import ast
import math
import statistics
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

import vf_shorts
from vf_shorts import face_tracker
from vf_shorts.face_tracker import (
    build_smoothed_crop_keyframes,
    track_speaker,
    track_speaker_centers,
    track_speaker_centers_from_segments,
    track_speaker_from_segments_detailed,
)
from vf_shorts.hook_selector import (
    _ends_with_dangling_token,
    suggest_short_hooks,
)
from vf_shorts.models import FaceTrackPoint
from vf_shorts.pipeline import (
    slice_base_timeline,
    slice_edited_transcript,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
    "cv2",
    "fastmcp",
    "numpy",
    "PIL",
    "pydantic",
    "vf_core",
}


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / len(tokens)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def test_shorts_isolated_from_sibling_packages() -> None:
    source_dir = Path(vf_shorts.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.level == 0
            ):
                modules = [node.module]
            for module in modules:
                top = module.split(".", 1)[0]
                assert top not in {
                    "vf_cut",
                    "vf_captions",
                    "vf_broll",
                    "vf_audio",
                    "torch",
                }
                assert (
                    top in sys.stdlib_module_names
                    or top in _ALLOWED_THIRD_PARTY
                ), f"{path}:{module}"


def test_suggest_short_hooks_long_video() -> None:
    texts = [
        "cidade à noite com 3 carros",
        "linha calma do roteiro aqui",
        "Atenção: segredo importante!",
        "o projeto segue em linha reta",
        "mais 42 resultados finais agora",
    ]
    sentences = [
        _sentence(index, index * 5.0, index * 5.0 + 4.0, texts[index % 5])
        for index in range(36)
    ]
    transcript = _transcript(sentences, duration=180.0)
    hooks = suggest_short_hooks(transcript, max_hooks=5)
    assert len(hooks) >= 3
    assert hooks == sorted(hooks, key=lambda item: item.start_sec)
    for hook in hooks:
        assert 25.0 <= hook.duration_sec <= 55.0
        assert hook.recommended_layout in {
            "full_face",
            "split_screen",
            "screen_speaker_split",
        }
        assert hook.text
    for previous, following in zip(hooks, hooks[1:], strict=False):
        assert following.start_sec >= previous.end_sec


def test_suggest_short_hooks_short_videos() -> None:
    short = _transcript(
        [
            _sentence(0, 0.0, 6.0, "gancho inicial forte aqui"),
            _sentence(1, 7.0, 13.0, "desenvolvimento do tema agora"),
            _sentence(2, 14.0, 20.0, "fechamento com resultado final"),
        ],
        duration=20.0,
    )
    hooks = suggest_short_hooks(short)
    assert len(hooks) == 1
    # Adapted min duration (12 s) for short videos: shortest valid
    # whole-sentence window wins over the whole 20 s video.
    assert hooks[0].duration_sec >= 12.0

    tiny = _transcript(
        [_sentence(0, 0.0, 5.0, "frase curta demais")],
        duration=5.0,
    )
    assert suggest_short_hooks(tiny) == []


def test_smoothed_keyframes_deadzone_ema_and_cap() -> None:
    jitter = [
        FaceTrackPoint(time_sec=index * 0.5, cx=0.50 + (0.02 if i % 2 else -0.02), cy=0.5)
        for index, i in enumerate(range(20))
    ]
    keyframes = build_smoothed_crop_keyframes(
        jitter,
        duration_sec=10.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    xs = {int(item["x"]) for item in keyframes}  # type: ignore[arg-type]
    assert len(xs) == 1

    moving = [
        FaceTrackPoint(time_sec=index * 0.5, cx=0.2 + index * 0.05, cy=0.5)
        for index in range(13)
    ]
    moving_keyframes = build_smoothed_crop_keyframes(
        moving,
        duration_sec=10.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    moving_xs = [int(item["x"]) for item in moving_keyframes]  # type: ignore[arg-type]
    assert moving_xs == sorted(moving_xs, reverse=True)
    assert all(
        int(item["x"]) >= 1080 - int(item["width"])  # type: ignore[arg-type]
        for item in moving_keyframes
    )

    many = [
        FaceTrackPoint(
            time_sec=index * 0.1,
            cx=0.3 if index % 2 else 0.7,
            cy=0.5,
        )
        for index in range(200)
    ]
    capped = build_smoothed_crop_keyframes(
        many,
        duration_sec=20.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    offsets = [int(item["frame_offset"]) for item in capped]  # type: ignore[arg-type]
    assert len(capped) <= 25
    assert offsets == sorted(set(offsets))
    assert offsets[0] == 0
    assert max(offsets) < 600

    empty = build_smoothed_crop_keyframes(
        [],
        duration_sec=5.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    assert len(empty) == 1
    assert int(empty[0]["width"]) > 1080  # type: ignore[arg-type]


def _make_testsrc(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=30:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=3",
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
        stage="shorts_tracker_video",
    )
    return path


def test_track_speaker_centers_runs_on_real_video(tmp_path: Path) -> None:
    video = _make_testsrc(tmp_path / "tracker.mp4")
    points = track_speaker_centers(video, 0.0, 3.0)
    assert isinstance(points, list)
    for point in points:
        assert 0.0 <= point.cx <= 1.0
        assert 0.0 <= point.cy <= 1.0
        assert 0.0 <= point.time_sec <= 3.0


def _base_multi_clip() -> BaseTimeline:
    profile = KdenliveProfile(
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path="/tmp/source.mp4",
        kind="video",
        duration_frames=300,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=100,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=200,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    return BaseTimeline(
        source_video="/tmp/source.mp4",
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


def test_slice_base_timeline_and_transcript() -> None:
    sliced = slice_base_timeline(_base_multi_clip(), 1.0, 3.0)
    assert sliced.edited_duration_sec == pytest.approx(2.0)
    assert (sliced.profile.width, sliced.profile.height) == (1080, 1920)
    for track in sliced.tracks:
        assert len(track.clips) == 2
        assert track.clips[0].timeline_in_frame == 0
        assert track.clips[0].source_in_frame == 130
        assert track.clips[0].duration_frames == 30
        assert track.clips[1].timeline_in_frame == 30

    transcript = _transcript(
        [
            _sentence(0, 0.0, 2.0, "antes da janela aqui"),
            _sentence(1, 2.0, 4.0, "dentro da janela agora"),
        ],
        duration=4.0,
    )
    sliced_transcript = slice_edited_transcript(transcript, 1.0, 3.0)
    assert len(sliced_transcript.sentences) == 2
    first = sliced_transcript.sentences[0]
    assert first.edited_start_sec == 0.0
    assert first.source_start_sec == 0.0
    second = sliced_transcript.sentences[1]
    assert second.edited_start_sec == pytest.approx(1.0)
    assert second.source_start_sec == pytest.approx(2.0)
    assert sliced_transcript.edited_duration_sec == pytest.approx(2.0)


def _make_black_then_white(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=4:r=30",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=640x360:d=4:r=30",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="shorts_segments_video",
    )
    return path


class _BrightnessCascade:
    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        if float(gray.mean()) > 128:
            return [(10, 10, 80, 80)]
        return []


def test_track_from_segments_samples_source_and_remaps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_black_then_white(tmp_path / "bw.mp4")
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _BrightnessCascade(),
    )

    points = track_speaker_centers_from_segments(
        video,
        [
            {
                "source_start_sec": 4.0,
                "source_end_sec": 6.0,
                "edited_start_sec": 0.0,
                "duration_sec": 2.0,
            },
            {
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "edited_start_sec": 2.0,
                "duration_sec": 2.0,
            },
        ],
    )

    # White source segment (4-6s) remapped to edited [0,2]; the black
    # segment contributes nothing. Sampling edited-as-source [0,4]
    # would find no faces at all.
    assert points
    assert all(point.time_sec < 2.0 for point in points)
    assert track_speaker_centers_from_segments(video, []) == []


def test_hooks_never_end_with_dangling_token() -> None:
    texts = [
        "gancho inicial forte aqui",
        "desenvolvimento calmo do tema",
        "resultado importante revelado",
        "detalhe curioso do processo",
        "contexto completo da historia",
        "ultima frase termina ou",
    ]
    sentences = [
        _sentence(index, index * 7.0, index * 7.0 + 6.0, text)
        for index, text in enumerate(texts)
    ]
    transcript = _transcript(sentences, duration=42.0)

    hooks = suggest_short_hooks(transcript, max_hooks=5)

    assert hooks
    for hook in hooks:
        assert not _ends_with_dangling_token(hook.text)


def test_hooks_adapt_min_duration_on_short_video() -> None:
    sentences = [
        _sentence(
            index,
            index * 7.0,
            index * 7.0 + 6.0,
            f"linha calma numero {index} importante",
        )
        for index in range(10)
    ]
    transcript = _transcript(sentences, duration=60.0)

    hooks = suggest_short_hooks(transcript, max_hooks=3)

    assert len(hooks) == 3
    for hook in hooks:
        assert hook.duration_sec >= 12.0
        assert not _ends_with_dangling_token(hook.text)
    for previous, following in zip(hooks, hooks[1:], strict=False):
        assert following.start_sec >= previous.end_sec
    with pytest.raises(ValueError, match="invalid_short_bounds"):
        slice_base_timeline(_base_multi_clip(), 3.0, 3.0)


class _EmptyCascade:
    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        return []


def test_motion_centroid_displaced_speaker_when_haar_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    for index in range(30):
        tsec = index / 10.0
        x = 360 + int(40 * math.sin(2 * math.pi * tsec / 2.0))
        image = Image.new("RGB", (640, 360), (0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle([x, 60, x + 90, 150], fill=(255, 255, 255))
        image.save(frames_dir / f"frame{index:03d}.png")
    video = tmp_path / "moving.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-framerate",
            "10",
            "-i",
            str(frames_dir / "frame%03d.png"),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_motion_video",
    )
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _EmptyCascade(),
    )

    points, method = track_speaker(video, 0.0, 3.0)

    assert method == "motion_centroid"
    assert points
    median_cx = statistics.median(point.cx for point in points)
    assert median_cx == pytest.approx(0.65, abs=0.06)
    for point in points:
        assert 0.20 <= point.cx <= 0.80


def test_manual_hint_and_centered_fallback_tracker() -> None:
    points, method = track_speaker(
        Path("/tmp/does-not-exist.mp4"),
        0.0,
        2.0,
        speaker_x_hint=0.62,
    )
    assert method == "manual_hint"
    assert points
    assert all(point.cx == pytest.approx(0.62) for point in points)

    with pytest.raises(ValueError, match="invalid_speaker_x_hint"):
        track_speaker(
            Path("/tmp/does-not-exist.mp4"),
            0.0,
            2.0,
            speaker_x_hint=1.4,
        )


def test_static_video_without_face_is_centered_fallback(
    tmp_path: Path,
) -> None:
    video = tmp_path / "static.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=2:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_static_video",
    )

    points, method = track_speaker(video, 0.0, 2.0)

    assert points == []
    assert method == "centered_fallback"


class _CornerOnlyCascade:
    """Face-like hit only inside upscaled corner crops (small images)."""

    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        if gray.shape[1] < 700 and float(gray.mean()) > 15:
            return [(300, 120, 70, 70)]
        return []


def test_corner_facecam_top_right_detected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "pip.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=3:r=30",
            "-vf",
            "drawbox=x=520:y=20:w=100:h=90:color=white:t=fill",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_corner_video",
    )
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _CornerOnlyCascade(),
    )

    points, method = track_speaker(video, 0.0, 3.0)

    assert method == "corner_facecam"
    assert points
    median_cx = statistics.median(point.cx for point in points)
    median_cy = statistics.median(point.cy for point in points)
    assert median_cx == pytest.approx(0.85, abs=0.06)
    assert median_cy == pytest.approx(0.20, abs=0.07)


def test_segment_tracking_two_segments_breakdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_black_then_white(tmp_path / "bw_segments.mp4")
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _BrightnessCascade(),
    )

    points, method, segment_tracking = (
        track_speaker_from_segments_detailed(
            video,
            [
                {
                    "source_start_sec": 4.0,
                    "source_end_sec": 6.0,
                    "edited_start_sec": 0.0,
                    "duration_sec": 2.0,
                },
                {
                    "source_start_sec": 0.0,
                    "source_end_sec": 2.0,
                    "edited_start_sec": 2.0,
                    "duration_sec": 2.0,
                },
            ],
        )
    )

    assert points
    assert method == "haar_face"
    assert len(segment_tracking) == 2
    assert segment_tracking[0]["tracking_method"] == "haar_face"
    assert segment_tracking[0]["points"] > 0
    assert segment_tracking[0]["cx_median"] is not None
    assert segment_tracking[1]["tracking_method"] == (
        "centered_fallback"
    )
    assert segment_tracking[1]["points"] == 0
    assert segment_tracking[0]["reason"] == "detected"
    assert segment_tracking[0]["fallback_used"] is False
    assert segment_tracking[1]["fallback_used"] is True


def _hook_sentence(
    sid: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    step = (end - start) / max(1, len(tokens))
    return EditedSentence(
        id=sid,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=start + index * step,
                edited_end_sec=start + (index + 1) * step,
                source_start_sec=start + index * step,
                source_end_sec=start + (index + 1) * step,
            )
            for index, token in enumerate(tokens)
        ],
    )


def test_hooks_reject_prepositional_fragment_end() -> None:
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=36.0,
        sentences=[
            _hook_sentence(0, 0.0, 12.0, "frase completa um aqui mesmo"),
            _hook_sentence(1, 12.0, 24.0, "outra frase completa dois agora"),
            _hook_sentence(2, 24.0, 36.0, "com Teams"),
        ],
    )
    hooks = suggest_short_hooks(transcript)
    assert hooks
    assert all(not hook.text.endswith("com Teams") for hook in hooks)
    assert any(hook.end_sec == pytest.approx(24.0) for hook in hooks)


def test_face_tracker_ffmpeg_fallback_skin_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "skin.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=3:r=10",
            "-vf",
            "drawbox=x=220:y=30:w=200:h=150:color=0xD9A066:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_skin_video",
    )
    class _UnopenedCapture:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            pass

    monkeypatch.setattr(
        face_tracker.cv2, "VideoCapture", _UnopenedCapture
    )
    points, method, segment_tracking = (
        track_speaker_from_segments_detailed(
            video,
            [
                {
                    "source_start_sec": 0.0,
                    "source_end_sec": 3.0,
                    "edited_start_sec": 0.0,
                    "duration_sec": 3.0,
                }
            ],
        )
    )
    assert method == "skin_region"
    assert points
    entry = segment_tracking[0]
    assert entry["tracking_method"] == "skin_region"
    assert entry["frames_decoded"] > 0
    # v1.5 contract: fallback_used only for centered_fallback.
    assert entry["fallback_used"] is False
    assert entry["mean_luma"] >= 12.0
    assert entry["reason"] == "skin_region_fallback"
    assert entry["suggested_speaker_x_hint"] == pytest.approx(
        0.5, abs=0.15
    )


def test_face_tracker_fallback_single_spawn_and_cascade_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "skin_one_spawn.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=640x360:d=3:r=10",
            "-vf",
            "drawbox=x=220:y=30:w=200:h=150:color=0xD9A066:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_skin_one_spawn_video",
    )
    class _UnopenedCapture:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            pass

    monkeypatch.setattr(
        face_tracker.cv2, "VideoCapture", _UnopenedCapture
    )
    rawvideo_calls = {"count": 0}
    original_subprocess_run = face_tracker.subprocess.run

    def counting_subprocess_run(argv, **kwargs):
        if "rawvideo" in [str(item) for item in argv]:
            rawvideo_calls["count"] += 1
        return original_subprocess_run(argv, **kwargs)

    monkeypatch.setattr(
        face_tracker.subprocess, "run", counting_subprocess_run
    )
    points, method, _tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 3.0,
                "edited_start_sec": 0.0,
                "duration_sec": 3.0,
            }
        ],
    )
    assert method == "skin_region"
    assert points
    assert rawvideo_calls["count"] == 1

    first = face_tracker._load_cascade(
        "haarcascade_frontalface_default.xml"
    )
    second = face_tracker._load_cascade(
        "haarcascade_frontalface_default.xml"
    )
    assert first is not None
    assert first is second
    face_tracker._load_cascade.cache_clear()
    reloaded = face_tracker._load_cascade(
        "haarcascade_frontalface_default.xml"
    )
    assert reloaded is not None


def test_compute_safe_face_crop_keeps_face_inside_at_edges() -> None:
    from vf_shorts.face_tracker import compute_safe_face_crop

    def _contained(cx, cy, bw, bh, *, tight=False, sw=1280, sh=720):
        crop_w, crop_h, crop_x, crop_y = compute_safe_face_crop(
            sw,
            sh,
            1080,
            1920,
            cx=cx,
            cy=cy,
            bw=bw,
            bh=bh,
            tight_head=tight,
        )
        face_left = (cx - bw / 2) * sw
        face_right = (cx + bw / 2) * sw
        face_top = (cy - bh / 2) * sh
        face_bottom = (cy + bh / 2) * sh
        assert 0 <= crop_x and crop_x + crop_w <= sw
        assert 0 <= crop_y and crop_y + crop_h <= sh
        assert crop_x <= face_left
        assert crop_x + crop_w >= face_right
        assert crop_y <= face_top
        assert crop_y + crop_h >= face_bottom
        # Width factor 1.8x face margin, capped by the full-height
        # crop the target aspect allows in this source.
        max_feasible_w = min(bw * sw * 1.8, sh * (1080 / 1920))
        assert crop_w >= max_feasible_w - 1
        return crop_w, crop_h, crop_x, crop_y

    # Face near the right edge (plan case).
    _contained(0.88, 0.45, 0.14, 0.30)
    _contained(0.88, 0.45, 0.14, 0.30, tight=True)
    # Corners and bottom edge.
    _contained(0.06, 0.12, 0.10, 0.20)
    _contained(0.94, 0.80, 0.10, 0.25)
    _contained(0.50, 0.75, 0.25, 0.35)


def test_face_track_point_size_defaults_and_corner() -> None:
    from vf_shorts.face_tracker import _is_corner_position
    from vf_shorts.models import FaceTrackPoint

    point = FaceTrackPoint(time_sec=0.0, cx=0.5, cy=0.5)
    assert point.bw == 0.0
    assert point.bh == 0.0
    assert point.in_corner is False
    assert _is_corner_position(0.85, 0.15, 0.18) is True
    assert _is_corner_position(0.85, 0.15, 0.30) is False
    assert _is_corner_position(0.50, 0.15, 0.18) is False


def test_suggest_short_hooks_screen_terms_pick_speaker_split() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 6.0, "gancho inicial forte aqui"),
            _sentence(
                1,
                7.0,
                13.0,
                "olha aqui na tela o código completo funcionando",
            ),
        ],
        duration=13.0,
    )
    hooks = suggest_short_hooks(transcript)
    assert len(hooks) == 1
    assert hooks[0].recommended_layout == "screen_speaker_split"


def test_suggest_short_hooks_cta_penalty_below_clean_hook() -> None:
    from vf_shorts.hook_selector import _score_window

    clean_score, clean_signals, _screen = _score_window(
        "segredo importante com 42 resultados!", start_sec=100.0
    )
    cta_score, cta_signals, _screen = _score_window(
        "segredo importante com 42 resultados! "
        "deixa o like e seja membro",
        start_sec=100.0,
    )
    assert "cta_penalty" in cta_signals
    assert "cta_penalty" not in clean_signals
    assert cta_score == pytest.approx(clean_score - 2.5)

    sentences = [
        _sentence(
            index,
            index * 6.0,
            index * 6.0 + 5.0,
            "segredo importante com 42 resultados!",
        )
        for index in range(5)
    ]
    sentences += [
        _sentence(
            5 + index,
            30.0 + index * 6.0,
            35.0 + index * 6.0,
            "linha calma do roteiro aqui agora",
        )
        for index in range(15)
    ]
    sentences += [
        _sentence(
            20 + index,
            120.0 + index * 6.0,
            125.0 + index * 6.0,
            "segredo importante com 42 resultados! "
            "deixa o like e seja membro do canal",
        )
        for index in range(5)
    ]
    transcript = _transcript(sentences, duration=300.0)
    hooks = suggest_short_hooks(transcript, max_hooks=1)
    assert hooks
    assert hooks[0].start_sec == 0.0
    assert "like" not in hooks[0].text
    assert "cta_penalty" not in hooks[0].signals


def test_suggest_short_hooks_separation_on_long_video() -> None:
    texts = [
        "cidade à noite com 3 carros",
        "linha calma do roteiro aqui",
        "Atenção: segredo importante!",
        "o projeto segue em linha reta",
        "mais 42 resultados finais agora",
    ]
    sentences = [
        _sentence(index, index * 5.0, index * 5.0 + 4.0, texts[index % 5])
        for index in range(60)
    ]
    transcript = _transcript(sentences, duration=300.0)
    hooks = suggest_short_hooks(transcript, max_hooks=3)
    assert len(hooks) == 3
    for previous, following in zip(hooks, hooks[1:], strict=False):
        assert following.start_sec - previous.end_sec >= 15.0


def test_read_frames_cv2_in_memory_without_png_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_testsrc(tmp_path / "memtracker.mp4")

    frames = face_tracker._read_frames_cv2(video, 0.0, 3.0, 2.0)
    assert len(frames) >= 3
    assert all(image.shape[1] <= 960 for _index, image in frames)
    assert not list(tmp_path.rglob("*.png"))

    real_capture = face_tracker.cv2.VideoCapture
    opened: list[object] = []

    class _CountingCapture:
        def __init__(self, *args: object, **kwargs: object) -> None:
            self._inner = real_capture(*args, **kwargs)
            self.released = False
            opened.append(self)

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

        def release(self) -> None:
            self.released = True
            self._inner.release()

    def _no_fallback(*_args: object, **_kwargs: object) -> None:
        raise AssertionError(
            "ffmpeg fallback must not run when VideoCapture opens"
        )

    monkeypatch.setattr(face_tracker.cv2, "VideoCapture", _CountingCapture)
    monkeypatch.setattr(
        face_tracker, "_extract_frames_fallback", _no_fallback
    )
    points, _method = track_speaker(video, 0.0, 3.0)

    assert isinstance(points, list)
    assert opened
    assert all(
        bool(getattr(capture, "released", False)) for capture in opened
    )
    assert not list(tmp_path.rglob("*.png"))


def test_suggest_hooks_scene_map_ratios_and_pip_penalty() -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    sentences = [
        _sentence(
            index,
            index * 10.0,
            index * 10.0 + 10.0,
            f"linha calma numero {index} aqui agora",
        )
        for index in range(12)
    ]
    transcript = _transcript(sentences, duration=120.0)
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=30.0,
                cx=0.25,
                has_face=True,
                in_corner=True,
            ),
            SceneSegment(
                start_sec=30.0,
                end_sec=60.0,
                cx=0.5,
                has_face=True,
            ),
            SceneSegment(
                start_sec=60.0,
                end_sec=90.0,
                has_face=False,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=90.0,
                end_sec=120.0,
                cx=0.5,
                has_face=True,
            ),
        ],
    )
    top = suggest_short_hooks(
        transcript, max_hooks=1, scene_map=scene_map
    )
    assert len(top) == 1
    # The PiP-corner window at 0s is penalized below the
    # centralized-presenter window starting at 30s.
    assert top[0].start_sec >= 30.0
    assert top[0].framing_warning == ""

    hooks = suggest_short_hooks(
        transcript, max_hooks=5, scene_map=scene_map
    )
    assert hooks
    for hook in hooks:
        assert hook.has_face_ratio is not None
        assert hook.pip_corner_ratio is not None
        assert hook.screen_recording_ratio is not None
        assert 0.0 <= hook.has_face_ratio <= 1.0
        assert 0.0 <= hook.pip_corner_ratio <= 1.0
        assert 0.0 <= hook.screen_recording_ratio <= 1.0
    corner_hooks = [
        hook
        for hook in hooks
        if hook.framing_warning
        == "pip_corner_risk_avoid_full_face_or_split"
    ]
    assert corner_hooks
    assert all(
        hook.pip_corner_ratio and hook.pip_corner_ratio > 0.0
        for hook in corner_hooks
    )
    assert any(
        hook.recommended_layout == "screen_speaker_split"
        and hook.screen_recording_ratio is not None
        and hook.screen_recording_ratio >= 0.5
        for hook in hooks
    )

    plain = suggest_short_hooks(transcript, max_hooks=2)
    assert plain
    for hook in plain:
        assert hook.has_face_ratio is None
        assert hook.pip_corner_ratio is None
        assert hook.screen_recording_ratio is None
        assert hook.framing_warning == ""


def test_suggest_short_hooks_clamps_float_scene_ratios() -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    start = 1.05
    end = 15.901000000000002
    bounds = [
        start + (end - start) * index / 10 for index in range(11)
    ]
    total = end - start
    overlap_sum = sum(
        max(0.0, min(end, bounds[index + 1]) - max(start, bounds[index]))
        for index in range(10)
    )
    assert overlap_sum > total
    transcript = _transcript(
        [
            _sentence(
                0,
                start,
                end,
                "gancho com dez segmentos contiguos agora",
            )
        ],
        duration=20.0,
    )
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=bounds[index],
                end_sec=bounds[index + 1],
                has_face=True,
                in_corner=True,
                is_screen_recording=True,
            )
            for index in range(10)
        ],
    )
    hooks = suggest_short_hooks(
        transcript,
        max_hooks=3,
        scene_map=scene_map,
    )
    assert len(hooks) == 1
    hook = hooks[0]
    assert hook.has_face_ratio is not None
    assert hook.pip_corner_ratio is not None
    assert hook.screen_recording_ratio is not None
    assert hook.has_face_ratio <= 1.0
    assert hook.pip_corner_ratio <= 1.0
    assert hook.screen_recording_ratio <= 1.0
    assert hook.has_face_ratio == 1.0
    assert hook.pip_corner_ratio == 1.0
    assert hook.screen_recording_ratio == 1.0


def test_suggest_short_hooks_screen_open_face_bonus() -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_shorts.hook_selector import _candidate

    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=10.0,
                cx=0.5,
                cy=0.4,
                has_face=True,
            ),
            SceneSegment(
                start_sec=10.0,
                end_sec=20.0,
                has_face=False,
            ),
        ],
    )
    text = "olha aqui na tela o código completo funcionando"
    face_open = _candidate(
        start_sec=0.0,
        end_sec=10.0,
        text=text,
        scene_map=scene_map,
    )
    no_face_open = _candidate(
        start_sec=10.0,
        end_sec=20.0,
        text=text,
        scene_map=scene_map,
    )
    assert face_open.recommended_layout == "screen_speaker_split"
    assert no_face_open.recommended_layout == "screen_speaker_split"
    assert "screen_open_face_bonus" in face_open.signals
    assert "screen_open_face_bonus" not in no_face_open.signals
    assert face_open.score == pytest.approx(
        no_face_open.score + 0.35
    )
    plain = _candidate(
        start_sec=0.0,
        end_sec=10.0,
        text="olha aqui o recado completo funcionando",
        scene_map=scene_map,
    )
    assert plain.recommended_layout == "full_face"
    assert "screen_open_face_bonus" not in plain.signals
````

## File: vf-shorts/tests/test_shorts_phase2_kdenlive_e2e.py
````python
from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt

from vf_shorts import face_tracker
from vf_shorts.pipeline import create_short_project, render_short_kdenlive

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    color: str,
    seconds: float = 8.0,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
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
            "-b:a",
            "128k",
            str(path),
        ],
        timeout=120.0,
        stage="shorts_e2e_video",
    )
    return path


def _make_screen_facecam_video(
    path: Path,
    *,
    facecam_x: int,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x00FF00:s=1920x1080:d=8:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-vf",
            (
                f"drawbox=x={facecam_x}:y=40:w=460:h=380:"
                "color=0xFF0000:t=fill"
            ),
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(path),
        ],
        timeout=120.0,
        stage="shorts_e2e_screen_facecam",
    )
    return path


def _make_pattern_bottom_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x30C050:s=1280x720:d=8:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-vf",
            (
                "drawbox=x=120:y=80:w=220:h=180:"
                "color=0xFF3030:t=fill,"
                "drawbox=x=760:y=300:w=300:h=220:"
                "color=0xFFFF30:t=fill,"
                "drawbox=x=480:y=420:w=240:h=160:"
                "color=0xFFFFFF:t=fill"
            ),
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(path),
        ],
        timeout=120.0,
        stage="shorts_bottom_pattern_video",
    )
    return path


def _make_pattern_bottom_image(path: Path) -> Path:
    image = Image.new("RGB", (800, 600), (230, 120, 20))
    draw = ImageDraw.Draw(image)
    draw.rectangle([60, 60, 260, 240], fill=(255, 240, 40))
    draw.rectangle([460, 300, 740, 540], fill=(220, 40, 160))
    draw.rectangle([500, 80, 700, 220], fill=(250, 250, 250))
    image.save(path, format="PNG")
    return path


def _transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
        )
        for index, token in enumerate(["fala", "do", "short", "agora"])
    ]
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=8.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=6.0,
                source_start_sec=2.0,
                source_end_sec=6.0,
                text="fala do short agora",
                words=words,
            )
        ],
    )


def _job(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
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
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job = JobState(
        job_id="shorts-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _write_ass(path: Path) -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "PlayResX: 720",
                "PlayResY: 1280",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Test",
                "",
                "[V4+ Styles]",
                (
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                    "Spacing, Angle, BorderStyle, Outline, Shadow, "
                    "Alignment, MarginL, MarginR, MarginV, Encoding"
                ),
                (
                    "Style: Test,Arial,52,&H00FFFFFF,&H00FFFFFF,"
                    "&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,"
                    "3,1,2,40,40,40,1"
                ),
                "",
                "[Events]",
                (
                    "Format: Layer, Start, End, Style, Name, MarginL, "
                    "MarginR, MarginV, Effect, Text"
                ),
                (
                    "Dialogue: 0,0:00:00.50,0:00:02.50,Test,,0,0,0,,"
                    "FALA DO SHORT"
                ),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _extract_frame(
    path: Path,
    seconds: float,
    *,
    width: int,
    height: int,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{width}x{height}-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(path),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
    return data.reshape(height, width, 3)


def _xml_property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


@pytest.mark.integration
def test_full_face_short_project_and_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_01",
        target_width=720,
        target_height=1280,
    )
    short_dir = tmp_path / "shorts out" / "short_01"
    assert Path(result.kdenlive_path).is_file()
    assert Path(result.base_timeline_path).is_file()
    assert Path(result.edited_transcript_path).is_file()
    assert Path(result.job_state_path).is_file()
    assert not list(short_dir.rglob("*.mp4"))
    assert (result.width, result.height) == (720, 1280)
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 1
    root = ET.parse(result.kdenlive_path).getroot()
    profile = root.find("profile")
    assert profile is not None
    assert profile.get("width") == "720"
    assert profile.get("height") == "1280"
    services = {
        _xml_property(item, "mlt_service")
        for item in root.findall(".//playlist/entry/filter")
    }
    # full_face is cover-fill qtblend (no avfilter.crop at all).
    assert "qtblend" in services
    assert "avfilter.crop" not in services

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "short_full.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    center = frame[640, 360].astype(int)
    assert center[2] > center[0] + 20


@pytest.mark.integration
def test_split_screen_short_project_and_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(tmp_path / "green.mp4", color="green")
    ass = _write_ass(tmp_path / "short.ass")
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        subtitle_ass_path=str(ass),
        track_face=False,
        split_ratio=0.5,
        short_name="short_02",
        target_width=720,
        target_height=1280,
    )
    short_dir = tmp_path / "shorts out" / "short_02"
    assert not list(short_dir.rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 2
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )
    assert (
        Path(result.kdenlive_path).with_name(
            f"{Path(result.kdenlive_path).name}.ass"
        )
    ).is_file()

    root = ET.parse(result.kdenlive_path).getroot()
    rects = [
        _xml_property(item, "rect")
        for item in root.findall(".//playlist/entry/filter")
        if _xml_property(item, "mlt_service") == "qtblend"
    ]
    crop_services = [
        _xml_property(item, "mlt_service")
        for item in root.findall(".//playlist/entry/filter")
    ]
    # V2 is a prepared 720x640 cover+Ken Burns MKV placed with a
    # static rect (no avfilter.crop on V2).
    sliced = read_json_model(
        Path(result.base_timeline_path), BaseTimeline
    )
    tracks = {track.name: track for track in sliced.tracks}
    v2_clip = tracks["V2"].clips[0]
    assert v2_clip.crop is None
    v2_rect = v2_clip.transform_keyframes[0]
    assert (v2_rect.x, v2_rect.y, v2_rect.width, v2_rect.height) == (
        0,
        640,
        720,
        640,
    )
    v2_asset = next(
        asset
        for asset in sliced.assets
        if asset.asset_id == v2_clip.asset_id
    )
    v2_path = Path(v2_asset.path)
    assert v2_path.is_file()
    assert v2_path.suffix == ".mkv"
    assert v2_path.parent == (
        short_dir / "_dados" / "assets" / "broll"
    )
    assert (v2_asset.width, v2_asset.height) == (720, 640)
    assert crop_services.count("avfilter.crop") == 1
    assert any(
        rect.split("=", 1)[-1].startswith("-209 0 1138 640")
        for rect in rects
    )

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "short_split.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    top_pixel = frame[100, 360].astype(int)
    bottom_pixel = frame[1100, 360].astype(int)
    assert top_pixel[2] > top_pixel[0] + 20
    assert bottom_pixel[1] > bottom_pixel[0] + 20
    # 100% fill: corners of both halves carry media, never black bars.
    top_corner = frame[10, 10].astype(int)
    bottom_corner = frame[1270, 10].astype(int)
    assert top_corner[2] > top_corner[0] + 20
    assert bottom_corner[1] > bottom_corner[0] + 20


@pytest.mark.integration
def test_split_screen_cover_kenburns_mkv_melt_pixels(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", color="blue", seconds=8.0
    )
    bottom_video = _make_pattern_bottom_video(
        tmp_path / "broll16x9.mp4"
    )
    bottom_image = _make_pattern_bottom_image(
        tmp_path / "broll4x3.png"
    )
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(bottom_image), str(bottom_video)],
        track_face=False,
        short_name="cover_kb",
    )
    short_dir = tmp_path / "shorts out" / "cover_kb"
    assert not list(short_dir.rglob("*.mp4"))
    sliced = read_json_model(
        Path(result.base_timeline_path), BaseTimeline
    )
    tracks = {
        track.name: track
        for track in sliced.tracks
        if track.kind == "video"
    }
    v1_clips = tracks["V1"].clips
    v2_clips = tracks["V2"].clips
    assert len(v1_clips) == 2
    assert len(v2_clips) >= 2
    assets = {asset.asset_id: asset for asset in sliced.assets}
    v2_asset_paths: set[str] = set()
    for clip in v2_clips:
        assert clip.crop is None
        rect = clip.transform_keyframes[0]
        assert (
            rect.x,
            rect.y,
            rect.width,
            rect.height,
        ) == (0, 960, 1080, 960)
        asset = assets[clip.asset_id]
        path = Path(asset.path)
        assert path.is_file()
        assert path.suffix == ".mkv"
        assert path.parent == (
            short_dir / "_dados" / "assets" / "broll"
        )
        assert (asset.width, asset.height) == (1080, 960)
        v2_asset_paths.add(str(path))
    assert len(v2_asset_paths) == 2
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 2
    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "cover_kb.mp4",
        mode="preview",
        use_nvenc=False,
    )
    image_a = _extract_frame(
        Path(rendered.output_path),
        0.2,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    image_b = _extract_frame(
        Path(rendered.output_path),
        2.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    video_a = _extract_frame(
        Path(rendered.output_path),
        4.2,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    video_b = _extract_frame(
        Path(rendered.output_path),
        5.8,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    for frame in (image_a, image_b, video_a, video_b):
        bottom = frame[960:]
        black = (bottom < 10).all(axis=2)
        assert float(black.mean()) < 0.01
        top = frame[:960].astype(int)
        blue = (
            (top[:, :, 2] > top[:, :, 0] + 20)
            & (top[:, :, 2] > top[:, :, 1] + 20)
        )
        assert float(blue.mean()) >= 0.99
    image_diff = np.abs(
        image_a[960:].astype(int) - image_b[960:].astype(int)
    )
    assert float(image_diff.mean()) > 0.0
    video_diff = np.abs(
        video_a[960:].astype(int) - video_b[960:].astype(int)
    )
    assert float(video_diff.mean()) > 0.0


def test_create_short_validation_errors(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    with pytest.raises(ValueError, match="invalid_short_bounds"):
        create_short_project(
            output_dir=tmp_path / "bad",
            start_sec=5.0,
            end_sec=5.0,
            job_state_path=job_path,
        )
    with pytest.raises(ValueError, match="invalid_short_bounds"):
        create_short_project(
            output_dir=tmp_path / "bad2",
            start_sec=9.0,
            end_sec=10.0,
            job_state_path=job_path,
        )
    with pytest.raises(
        FileNotFoundError,
        match="short_bottom_media_missing",
    ):
        create_short_project(
            output_dir=tmp_path / "bad3",
            start_sec=1.0,
            end_sec=5.0,
            job_state_path=job_path,
            layout="split_screen",
            bottom_media_path=str(tmp_path / "missing.mp4"),
        )
    with pytest.raises(ValueError, match="missing_short_input"):
        create_short_project(
            output_dir=tmp_path / "bad4",
            start_sec=1.0,
            end_sec=5.0,
        )


@pytest.mark.integration
def test_split_screen_bottom_video_loops_to_fill_short(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(
        tmp_path / "green.mp4",
        color="green",
        seconds=1.5,
    )
    job_path = _job(tmp_path, video)

    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        track_face=False,
        short_name="split_loop",
        target_width=720,
        target_height=1280,
    )

    from vf_core.contracts import read_json_model as _read_model

    sliced = _read_model(Path(result.base_timeline_path), BaseTimeline)
    bottom_track = next(
        track for track in sliced.tracks if track.name == "V2"
    )
    assert len(bottom_track.clips) >= 3
    bottom_asset_id = bottom_track.clips[0].asset_id
    bottom_assets = [
        asset
        for asset in sliced.assets
        if asset.asset_id == bottom_asset_id
    ]
    assert len(bottom_assets) == 1
    bottom_path = Path(bottom_assets[0].path)
    assert bottom_path.is_file()
    assert bottom_path.suffix == ".mkv"
    assert bottom_path.parent == (
        tmp_path
        / "shorts out"
        / "split_loop"
        / "_dados"
        / "assets"
        / "broll"
    )
    assert (bottom_assets[0].width, bottom_assets[0].height) == (
        720,
        640,
    )
    cursor = 0
    for clip in bottom_track.clips:
        assert clip.timeline_in_frame == cursor
        assert clip.asset_id == bottom_asset_id
        assert clip.crop is None
        cursor += clip.duration_frames
    assert cursor == 120

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "split_loop.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        3.5,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    bottom_pixel = frame[1100, 360].astype(int)
    assert bottom_pixel[1] > bottom_pixel[0] + 20
    assert bottom_pixel[1] > bottom_pixel[2] + 20


def test_split_screen_rejects_too_short_bottom_video(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    tiny = _make_video(
        tmp_path / "tiny.mp4",
        color="green",
        seconds=0.15,
    )
    job_path = _job(tmp_path, video)

    with pytest.raises(
        ValueError, match="short_bottom_media_too_short"
    ):
        create_short_project(
            output_dir=tmp_path / "shorts out",
            start_sec=0.0,
            end_sec=4.0,
            job_state_path=job_path,
            layout="split_screen",
            bottom_media_path=str(tiny),
            track_face=True,
            short_name="split_tiny",
            target_width=720,
            target_height=1280,
        )


class _BrightnessCascade:
    def empty(self) -> bool:
        return False

    def detectMultiScale(self, gray, **_kwargs):
        if float(gray.mean()) > 128:
            return [(10, 10, 80, 80)]
        return []


def test_pipeline_face_tracking_uses_source_segments_2b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ffmpeg = find_ffmpeg()
    video = tmp_path / "bw.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"color=c=white:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="shorts_2b_video",
    )
    # Edited timeline shows white source [4,8] first, then black [0,4]:
    # sampling edited-as-source would invert both windows below.
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=120,
            duration_frames=120,
            av_group_key="cut-white",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=120,
            source_in_frame=0,
            duration_frames=120,
            av_group_key="cut-black",
        ),
    ]
    work = tmp_path / "job2b"
    work.mkdir(parents=True, exist_ok=True)
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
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
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job = JobState(
        job_id="shorts-2b",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    monkeypatch.setattr(
        face_tracker.cv2,
        "CascadeClassifier",
        lambda _path: _BrightnessCascade(),
    )

    white_first = create_short_project(
        output_dir=tmp_path / "out2b",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="white_first",
        target_width=720,
        target_height=1280,
    )
    assert white_first.face_points > 0

    black_second = create_short_project(
        output_dir=tmp_path / "out2b",
        start_sec=4.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="black_second",
        target_width=720,
        target_height=1280,
    )
    assert black_second.face_points == 0


def test_short_tracking_manual_hint_and_centered_fallback(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)

    manual = create_short_project(
        output_dir=tmp_path / "manual out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        speaker_x_hint=0.62,
        short_name="short_manual",
        target_width=720,
        target_height=1280,
    )
    assert manual.tracking_method == "manual_hint"
    assert manual.speaker_cx_median == pytest.approx(0.62)
    assert manual.face_points > 0
    assert manual.warnings == []
    assert Path(manual.kdenlive_path).is_file()

    centered = create_short_project(
        output_dir=tmp_path / "centered out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_centered",
        target_width=720,
        target_height=1280,
    )
    assert centered.tracking_method == "centered_fallback"
    assert centered.speaker_cx_median == pytest.approx(0.5)
    assert "face_tracking_fallback_centered" in centered.warnings

    with pytest.raises(ValueError, match="invalid_speaker_x_hint"):
        create_short_project(
            output_dir=tmp_path / "bad hint out",
            start_sec=1.0,
            end_sec=7.0,
            job_state_path=job_path,
            speaker_x_hint=1.5,
        )

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(manual.kdenlive_path),
        tmp_path / "manual.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    center = frame[640, 360].astype(int)
    assert center[2] > center[0] + 20


@pytest.mark.integration
def test_split_screen_bottom_blur_bg_proxy(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(tmp_path / "green.mp4", color="green", seconds=2.0)
    job_path = _job(tmp_path, video)

    result = create_short_project(
        output_dir=tmp_path / "blur out",
        start_sec=0.0,
        end_sec=4.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        bottom_fit_mode="blur_bg",
        track_face=False,
        short_name="split_blur",
        target_width=720,
        target_height=1280,
    )

    from vf_core.contracts import read_json_model as _read_model

    sliced = _read_model(Path(result.base_timeline_path), BaseTimeline)
    bottom_assets = [
        asset
        for asset in sliced.assets
        if asset.path.endswith("_bottom_blur.mkv")
    ]
    assert len(bottom_assets) == 1
    assert (bottom_assets[0].width, bottom_assets[0].height) == (720, 640)
    assert Path(bottom_assets[0].path).is_file()
    bottom_track = next(
        track for track in sliced.tracks if track.name == "V2"
    )
    assert len(bottom_track.clips) == 1
    assert bottom_track.clips[0].duration_frames == 120
    assert bottom_track.clips[0].crop is None

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "split_blur.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        2.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    bottom_pixel = frame[1100, 360].astype(int)
    bottom_corner = frame[1270, 10].astype(int)
    assert bottom_pixel[1] > bottom_pixel[0] + 20
    assert bottom_corner[1] > bottom_corner[0] + 20


@pytest.mark.integration
def test_short_qa_sheet_generated_vertical(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)

    result = create_short_project(
        output_dir=tmp_path / "qa out",
        start_sec=1.0,
        end_sec=5.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        generate_qa_sheet=True,
        short_name="short_qa",
        target_width=720,
        target_height=1280,
    )

    assert result.segment_tracking
    assert Path(result.kdenlive_path).is_file()
    if find_melt() is None:
        assert result.qa_sheet_path == ""
        assert any(
            warning.startswith("qa_sheet_failed:")
            for warning in result.warnings
        )
        return
    sheet = Path(result.qa_sheet_path)
    assert sheet.is_file()
    assert sheet.name == "qa_contact_sheet.png"
    short_root = Path(result.output_dir)
    reports_dir = short_root / "_dados" / "relatorios"
    assert sheet.resolve() == (
        reports_dir / "qa_contact_sheet.png"
    ).resolve()
    assert (reports_dir / "qa_report.html").is_file()
    assert not (short_root / "qa_contact_sheet.png").exists()
    assert not (short_root / "qa_report.html").exists()
    root_files = {
        path.name for path in short_root.iterdir() if path.is_file()
    }
    assert root_files == {Path(result.kdenlive_path).name}
    with Image.open(sheet) as image:
        width, height = image.size
    assert height > width


def test_split_screen_bottom_media_mkv(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green_mkv = _make_video(
        tmp_path / "green.mkv", color="green"
    )
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts mkv out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green_mkv),
        track_face=False,
        split_ratio=0.5,
        short_name="short_mkv",
        target_width=720,
        target_height=1280,
    )
    short_dir = tmp_path / "shorts mkv out" / "short_mkv"
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] == 2
    assert not list(short_dir.rglob("*.mp4"))


@pytest.mark.integration
def test_screen_speaker_split_project_and_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_speaker",
    )
    assert result.layout == "screen_speaker_split"
    assert (result.width, result.height) == (1080, 1920)
    short_dir = tmp_path / "shorts out" / "short_speaker"
    assert not list(short_dir.rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 2

    base = read_json_model(
        Path(result.base_timeline_path), BaseTimeline
    )
    tracks = {track.name: track for track in base.tracks}
    assert "V2" in tracks
    top_rect = tracks["V1"].clips[0].transform_keyframes[0]
    bottom_rect = tracks["V2"].clips[0].transform_keyframes[0]
    # V1 close-up is pure qtblend (no avfilter.crop) and
    # overscans the upper half so MLT shows no letterbox bars.
    assert tracks["V1"].clips[0].crop is None
    assert top_rect.y <= 0
    assert top_rect.y + top_rect.height >= 960
    # V2 is a pre-cut 1080x960 MKV (no avfilter.crop) placed at y=960.
    assert tracks["V2"].clips[0].crop is None
    assert (bottom_rect.x, bottom_rect.y) == (0, 960)
    assert (bottom_rect.width, bottom_rect.height) == (1080, 960)
    assert tracks["V2"].clips[0].source_in_frame == 0
    base_assets = {asset.asset_id: asset for asset in base.assets}
    v2_asset = base_assets[tracks["V2"].clips[0].asset_id]
    v2_path = Path(v2_asset.path)
    assert v2_path.is_file()
    assert v2_path.suffix == ".mkv"
    assert (v2_asset.width, v2_asset.height) == (1080, 960)
    assert v2_path.parent == (
        short_dir / "_dados" / "assets" / "broll"
    )
    root = ET.parse(result.kdenlive_path).getroot()
    services = {
        _xml_property(item, "mlt_service")
        for item in root.findall(".//playlist/entry/filter")
    }
    assert "qtblend" in services
    assert "avfilter.crop" not in services

    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "short_speaker.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    top_pixel = frame[100, 540].astype(int)
    bottom_pixel = frame[1500, 540].astype(int)
    assert top_pixel[2] > top_pixel[0] + 20
    assert bottom_pixel[2] > bottom_pixel[0] + 20


def test_compute_screen_only_crop_contract() -> None:
    from vf_shorts.pipeline import _compute_screen_only_crop

    common = {
        "source_width": 1920,
        "source_height": 1080,
        "target_width": 1080,
        "bottom_h": 960,
        "cy": 0.21,
        "bw": 0.11,
        "bh": 0.17,
    }
    for cx in (0.88, 0.12, 0.50):
        crop_w, crop_h, crop_x, crop_y = _compute_screen_only_crop(
            cx=cx, **common
        )
        assert crop_w >= 2 and crop_w % 2 == 0
        assert crop_h >= 2 and crop_h % 2 == 0
        assert crop_w * 960 == crop_h * 1080
        assert crop_w <= int(1920 * 0.56)
        assert 0 <= crop_x <= 1920 - crop_w
        assert 0 <= crop_y <= 1080 - crop_h
        if cx >= 0.55:
            # Facecam on the right: crop stays on the left screen.
            assert crop_x + crop_w <= int(1920 * 0.42) + 480
        elif cx <= 0.45:
            # Facecam on the left: crop stays on the right screen.
            assert crop_x >= int((cx + 0.18) * 1920) - 1


@pytest.mark.integration
@pytest.mark.parametrize(
    ("facecam_x", "speaker_cx"),
    [(1460, 0.88), (0, 0.12)],
)
def test_screen_speaker_split_melt_pixels_no_facecam_leak(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    facecam_x: int,
    speaker_cx: float,
) -> None:
    from vf_core.validator import validate_final_project

    import vf_shorts.pipeline as pipeline_module
    from vf_shorts.models import FaceTrackPoint

    points = [
        FaceTrackPoint(
            time_sec=1.0,
            cx=speaker_cx,
            cy=0.21,
            bw=0.11,
            bh=0.17,
        ),
        FaceTrackPoint(
            time_sec=4.0,
            cx=speaker_cx,
            cy=0.21,
            bw=0.11,
            bh=0.17,
        ),
    ]

    def fake_track(*_args, **_kwargs):
        return points, "haar_face", []

    monkeypatch.setattr(
        pipeline_module,
        "track_speaker_from_segments_detailed",
        fake_track,
    )
    video = _make_screen_facecam_video(
        tmp_path / f"screen_{facecam_x}.mp4",
        facecam_x=facecam_x,
    )
    job_path = _job1080(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=True,
        short_name="short_pixels",
        target_width=1080,
        target_height=1920,
    )
    assert result.recommended_caption_size == "grande"
    assert result.recommended_caption_position == "lower_third"
    payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8-sig")
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    v1_clip = tracks["V1"]["clips"][0]
    v2_clip = tracks["V2"]["clips"][0]
    assert v1_clip.get("crop") is None
    assert v2_clip.get("crop") is None
    top_rect = v1_clip["transform_keyframes"][0]
    assert top_rect["y"] <= 0
    assert top_rect["y"] + top_rect["height"] >= 960
    bottom_rect = v2_clip["transform_keyframes"][0]
    assert (
        bottom_rect["x"],
        bottom_rect["y"],
        bottom_rect["width"],
        bottom_rect["height"],
    ) == (0, 960, 1080, 960)
    assets = {
        asset["asset_id"]: asset for asset in payload["assets"]
    }
    v2_asset = assets[v2_clip["asset_id"]]
    v2_path = Path(v2_asset["path"])
    assert v2_path.is_file()
    assert (v2_asset["width"], v2_asset["height"]) == (1080, 960)
    assert v2_path.name == "short_pixels_screen_1.mkv"
    assert v2_path.parent == (
        tmp_path
        / "shorts out"
        / "short_pixels"
        / "_dados"
        / "assets"
        / "broll"
    )
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["ok"] is True, report
    assert (
        report["editorial_checks"]["short_letterbox_crop_detected"]
        is False
    )
    assert (
        report["editorial_checks"]["short_double_crop_detected"]
        is False
    )
    if find_melt() is None:
        pytest.skip("melt is required for the pixel proof")
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / f"pixels_{facecam_x}.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    top = frame[:960].astype(int)
    bottom = frame[960:].astype(int)
    red_top = (
        (top[:, :, 0] > 150)
        & (top[:, :, 0] > top[:, :, 1] + 40)
        & (top[:, :, 0] > top[:, :, 2] + 40)
    )
    red_bottom = (
        (bottom[:, :, 0] > 150)
        & (bottom[:, :, 0] > bottom[:, :, 1] + 40)
        & (bottom[:, :, 0] > bottom[:, :, 2] + 40)
    )
    green_bottom = (
        (bottom[:, :, 1] > 120)
        & (bottom[:, :, 1] > bottom[:, :, 0] + 40)
        & (bottom[:, :, 1] > bottom[:, :, 2] + 40)
    )
    black_top = (
        (top[:, :, 0] < 10)
        & (top[:, :, 1] < 10)
        & (top[:, :, 2] < 10)
    )
    assert float(red_top.mean()) >= 0.35
    assert int(black_top.sum()) == 0
    assert float(red_bottom.mean()) < 0.005
    assert float(green_bottom.mean()) >= 0.90


def test_aligned_words_propagated_to_short_job(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    job_dir = job_path.parent
    (job_dir / "aligned_words.json").write_text(
        json.dumps(
            {
                "version": "vf-cut-test",
                "entries": {
                    "clip_a": [
                        {
                            "text": "dentro",
                            "start_sample": 48000,
                            "end_sample": 96000,
                        },
                        {
                            "text": "fora",
                            "start_sample": 48000 * 20,
                            "end_sample": 48000 * 21,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=3.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="short_aligned",
    )
    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.cut_aligned_words_path
    propagated = Path(job.cut_aligned_words_path)
    assert propagated.is_file()
    assert propagated.parent == (
        tmp_path / "shorts out" / "short_aligned" / "_dados" / "state"
    )
    payload = json.loads(propagated.read_text(encoding="utf-8"))
    texts = [
        item["text"]
        for items in payload["entries"].values()
        for item in items
    ]
    assert texts == ["dentro"]

    # Source-clock samples preserved verbatim for the captions CTC
    # reuse pool (vf-captions is not a dependency of this venv).
    item = payload["entries"]["clip_a"][0]
    assert item["text"] == "dentro"
    assert item["start_sample"] == 48000
    assert item["end_sample"] == 96000


def _job_multi_cut(
    tmp_path: Path,
    video: Path,
    *,
    cuts: int,
    width: int = WIDTH,
    height: int = HEIGHT,
) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    total_frames = 240
    per = total_frames // cuts
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * per,
            source_in_frame=index * per,
            duration_frames=(
                per
                if index + 1 < cuts
                else total_frames - index * per
            ),
            av_group_key=f"cut-{index + 1}",
        )
        for index in range(cuts)
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(
            width=width, height=height, fps_num=FPS, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=total_frames,
                width=width,
                height=height,
                fps_num=FPS,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job = JobState(
        job_id="shorts-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_screen_speaker_split_mirrors_v1_segments(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=3)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_parity",
    )
    assert result.layout == "screen_speaker_split"
    payload = json.loads(
        Path(result.base_timeline_path).read_text(
            encoding="utf-8-sig"
        )
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    v1_clips = tracks["V1"]["clips"]
    v2_clips = tracks["V2"]["clips"]
    assets_by_id = {
        asset["asset_id"]: asset for asset in payload["assets"]
    }
    assert len(v1_clips) == 3
    assert len(v2_clips) == 3
    for v1_clip, v2_clip in zip(v1_clips, v2_clips, strict=True):
        assert v2_clip["timeline_in_frame"] == v1_clip["timeline_in_frame"]
        assert v2_clip["source_in_frame"] == 0
        assert (
            v2_clip["duration_frames"] == v1_clip["duration_frames"]
        )
        v2_asset = assets_by_id[v2_clip["asset_id"]]
        assert Path(v2_asset["path"]).suffix == ".mkv"
        assert (v2_asset["width"], v2_asset["height"]) == (1080, 960)


def test_screen_speaker_split_per_segment_crops(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_shorts.pipeline as pipeline_module
    from vf_shorts.models import FaceTrackPoint

    points = [
        FaceTrackPoint(
            time_sec=1.0,
            cx=0.25,
            cy=0.4,
            bw=0.15,
            bh=0.3,
        ),
        FaceTrackPoint(
            time_sec=5.0,
            cx=0.82,
            cy=0.4,
            bw=0.15,
            bh=0.3,
        ),
    ]

    def fake_track(*_args, **_kwargs):
        return points, "haar_face", []

    monkeypatch.setattr(
        pipeline_module,
        "track_speaker_from_segments_detailed",
        fake_track,
    )
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=True,
        short_name="short_segcrop",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(
            encoding="utf-8-sig"
        )
    )
    v1 = next(
        track
        for track in payload["tracks"]
        if track["name"] == "V1"
    )
    v2 = next(
        track
        for track in payload["tracks"]
        if track["name"] == "V2"
    )
    assert len(v1["clips"]) == 2
    assert all(clip.get("crop") is None for clip in v1["clips"])
    rects = [
        clip["transform_keyframes"][0] for clip in v1["clips"]
    ]
    assert rects[0]["x"] != rects[1]["x"]
    assert all(rect["width"] >= WIDTH for rect in rects)
    assert len(v2["clips"]) == 2
    assert all(clip.get("crop") is None for clip in v2["clips"])
    assert v2["clips"][0]["asset_id"] != v2["clips"][1]["asset_id"]
    assets = {
        asset["asset_id"]: asset for asset in payload["assets"]
    }
    v2_paths = [
        assets[clip["asset_id"]]["path"] for clip in v2["clips"]
    ]
    assert len(set(v2_paths)) == 2
    assert all(str(path).endswith(".mkv") for path in v2_paths)


def _ctc_transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
            timing_source="ctc",
        )
        for index, token in enumerate(["fala", "do", "short", "agora"])
    ]
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=8.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=6.0,
                source_start_sec=2.0,
                source_end_sec=6.0,
                text="fala do short agora",
                words=words,
            )
        ],
    )


def test_create_short_reuses_scene_map_without_opencv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    import vf_shorts.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job = read_json_model(job_path, JobState)
    transcript_path = Path(job.edited_transcript_path)
    write_json_atomic(transcript_path, _ctc_transcript(video))
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                cx=0.3,
                cy=0.4,
                bw=0.2,
                bh=0.3,
                has_face=True,
            )
        ],
    )
    scene_path = tmp_path / "job" / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = job.model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    calls = {"count": 0}

    def counting_tracker(*_args, **_kwargs):
        calls["count"] += 1
        raise AssertionError("tracker must not run with scene_map")

    monkeypatch.setattr(
        pipeline_module,
        "track_speaker_from_segments_detailed",
        counting_tracker,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=True,
        short_name="short_scene",
    )
    assert calls["count"] == 0
    assert result.tracking_method == "scene_map"
    assert result.face_points >= 1
    assert result.upload_md_path
    upload_path = Path(result.upload_md_path)
    assert upload_path.is_file()
    assert "SHORTS_UPLOAD" not in upload_path.read_text(
        encoding="utf-8"
    )
    sliced = read_json_model(
        Path(result.edited_transcript_path), EditedTranscript
    )
    sliced_words = [
        word
        for sentence in sliced.sentences
        for word in sentence.words
    ]
    assert sliced_words
    assert all(w.timing_source == "ctc" for w in sliced_words)


def _png_file(path: Path, color: tuple[int, int, int]) -> Path:
    Image.new("RGB", (800, 600), color).save(path, format="PNG")
    return path


def test_faceless_broll_layout_and_requires_media(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    with pytest.raises(
        ValueError, match="faceless_broll_requires_media"
    ):
        create_short_project(
            output_dir=tmp_path / "shorts out",
            start_sec=1.0,
            end_sec=6.0,
            job_state_path=job_path,
            layout="faceless_broll",
            track_face=False,
            short_name="short_dark",
        )
    imgs = [
        _png_file(tmp_path / f"b{i}.png", (220, 30, 30))
        for i in range(2)
    ]
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="faceless_broll",
        bottom_media_paths=[str(p) for p in imgs],
        track_face=False,
        short_name="short_dark",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(
            encoding="utf-8-sig"
        )
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    assert tracks["V1"]["clips"] == []
    assert len(tracks["V2"]["clips"]) >= 2
    assets = {
        asset["asset_id"]: asset for asset in payload["assets"]
    }
    v2_asset_paths = set()
    for clip in tracks["V2"]["clips"]:
        assert clip.get("crop") is None
        rect = clip["transform_keyframes"][0]
        assert (
            rect["x"],
            rect["y"],
            rect["width"],
            rect["height"],
        ) == (0, 0, 1080, 1920)
        asset = assets[clip["asset_id"]]
        path = Path(asset["path"])
        assert path.is_file()
        assert path.suffix == ".mkv"
        assert path.parent == (
            tmp_path
            / "shorts out"
            / "short_dark"
            / "_dados"
            / "assets"
            / "broll"
        )
        assert (asset["width"], asset["height"]) == (1080, 1920)
        v2_asset_paths.add(str(path))
    assert len(v2_asset_paths) == 2
    job = read_json_model(
        Path(result.job_state_path), JobState
    )
    assert job.hide_v1 is True


def test_split_screen_rotates_multiple_brolls(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    imgs = [
        _png_file(tmp_path / f"s{i}.png", (200, 40, 40))
        for i in range(3)
    ]
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(p) for p in imgs],
        track_face=False,
        short_name="short_split",
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(
            encoding="utf-8-sig"
        )
    )
    v2 = next(
        track
        for track in payload["tracks"]
        if track["name"] == "V2"
    )
    asset_ids = {clip["asset_id"] for clip in v2["clips"]}
    assert len(v2["clips"]) >= 2
    assert len(asset_ids) >= 2


def test_split_screen_excessive_loop_warns_and_locks(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    green = _make_video(
        tmp_path / "green.mp4", color="green", seconds=1.5
    )
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        track_face=False,
        short_name="loop_warn",
        target_width=720,
        target_height=1280,
    )
    assert "short_bottom_media_excessive_loop" in result.warnings
    assert result.bottom_media_repeat_factor > 3.0
    assert result.recommended_caption_size == "grande"
    assert result.recommended_caption_position == "lower_third"

    with pytest.raises(
        ValueError, match="short_bottom_media_loop_exceeded"
    ):
        create_short_project(
            output_dir=tmp_path / "shorts out",
            start_sec=0.0,
            end_sec=6.0,
            job_state_path=job_path,
            layout="split_screen",
            bottom_media_path=str(green),
            track_face=False,
            max_loop_repeats=3.0,
            short_name="loop_lock",
            target_width=720,
            target_height=1280,
        )

    clips = [
        _make_video(
            tmp_path / f"clip{i}.mp4",
            color=color,
            seconds=1.5,
        )
        for i, color in enumerate(("green", "red", "blue"))
    ]
    clean = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(clip) for clip in clips],
        track_face=False,
        short_name="loop_clean",
        target_width=720,
        target_height=1280,
    )
    assert (
        "short_bottom_media_excessive_loop" not in clean.warnings
    )
    assert clean.bottom_media_repeat_factor <= 3.0

    speaker = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=5.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="speaker_rec",
    )
    assert speaker.recommended_caption_size == "grande"
    assert speaker.recommended_caption_position == "lower_third"


def _make_offset_subject_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1920x1080:d=8:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-filter_complex",
            "[0:v]drawbox=x=1302:y=340:w=200:h=400:color=white:t=fill[v]",
            "-map",
            "[v]",
            "-map",
            "1:a",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(path),
        ],
        timeout=120.0,
        stage="shorts_e2e_offset_subject",
    )
    return path


def test_full_face_cover_fill_centers_offset_subject(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    video = _make_offset_subject_video(tmp_path / "offset.mp4")
    # Job fixture with true 1920x1080 asset geometry (the shared
    # _job helper declares 1280x720).
    work = tmp_path / "job1080"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base1080 = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(
            width=1920, height=1080, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
                width=1920,
                height=1080,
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
    write_json_atomic(base_path, base1080)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job1080 = JobState(
        job_id="shorts-job-1080",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job1080)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        speaker_x_hint=0.73,
        track_face=False,
        short_name="centered_short",
        target_width=1080,
        target_height=1920,
    )
    short_dir = tmp_path / "shorts out" / "centered_short"
    root_files = sorted(
        path.name for path in short_dir.iterdir() if path.is_file()
    )
    assert root_files == ["centered_short.kdenlive"]
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "3413" in raw
    _short_job = read_json_model(Path(result.job_state_path), JobState)
    assert _short_job.kdenlive_path == str(
        Path(result.kdenlive_path).resolve()
    )
    assert not (tmp_path / "shorts out" / "_shared_clone").exists()
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert (
        report["editorial_checks"]["short_double_crop_detected"]
        is False
    )
    assert (
        report["editorial_checks"][
            "short_letterbox_crop_detected"
        ]
        is False
    )
    if find_melt() is None:
        return
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "centered_preview.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        3.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    mask = (
        (frame[:, :, 0] > 200)
        & (frame[:, :, 1] > 200)
        & (frame[:, :, 2] > 200)
    )
    columns = np.where(mask.any(axis=0))[0]
    assert columns.size > 0
    centroid_x = float(columns.mean())
    assert 540 - 110 <= centroid_x <= 540 + 110
    # Zero black bars: top/bottom rows carry the blue source.
    assert float(frame[10].mean()) > 20
    assert float(frame[1910].mean()) > 20


def test_split_screen_presenter_single_crop_no_double(
    tmp_path: Path,
) -> None:

    video = _make_offset_subject_video(tmp_path / "offset2.mp4")
    green = _make_video(
        tmp_path / "green.mp4", color="green", seconds=6.0
    )
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(green),
        speaker_x_hint=0.73,
        track_face=False,
        short_name="split_centered",
        target_width=1080,
        target_height=1920,
    )
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "3413" not in raw
    assert "avfilter.crop" in raw


def test_short_slices_parent_audio_envelope(tmp_path: Path) -> None:
    from vf_core.contracts import AudioEnvelope

    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job(tmp_path, video)
    envelope_path = tmp_path / "job" / "edited_audio_envelope.json"
    envelope = AudioEnvelope(
        rms_db_10ms=[(index / 1000.0) - 40.0 for index in range(800)]
    )
    write_json_atomic(envelope_path, envelope)
    job = read_json_model(job_path, JobState).model_copy(
        update={"audio_envelope_path": str(envelope_path)}
    )
    write_json_atomic(job_path, job)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=2.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        track_face=False,
        short_name="env_short",
        target_width=720,
        target_height=1280,
    )
    short_job = read_json_model(
        Path(result.job_state_path), JobState
    )
    assert short_job.audio_envelope_path
    sliced = read_json_model(
        Path(short_job.audio_envelope_path), AudioEnvelope
    )
    assert len(sliced.rms_db_10ms) == 400
    assert sliced.rms_db_10ms[0] == pytest.approx(-39.8)
    assert (
        Path(short_job.audio_envelope_path).parent.name == "state"
    )


def _job1080(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job1080"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base1080 = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(
            width=1920, height=1080, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=240,
                width=1920,
                height=1080,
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
    write_json_atomic(base_path, base1080)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    job1080 = JobState(
        job_id="shorts-job-1080",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job1080)
    return job_path


def test_full_face_camera_fx_zoom_no_letterbox_melt(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import StageManifest as _StageManifest
    from vf_core.envelope import compile_envelope_kdenlive

    if find_melt() is None:
        pytest.skip("melt is required for the pixel proof")
    video = _make_offset_subject_video(tmp_path / "offset_fx.mp4")
    job_path = _job1080(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts fx out",
        start_sec=0.0,
        end_sec=6.0,
        job_state_path=job_path,
        layout="full_face",
        speaker_x_hint=0.73,
        track_face=False,
        short_name="fx_short",
        target_width=1080,
        target_height=1920,
    )
    short_job_path = Path(result.job_state_path)
    short_job = read_json_model(short_job_path, JobState)
    motion = _StageManifest(
        stage="motion",
        base_video=str(video.resolve()),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 0.0,
                    "end_sec": 6.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -65,
                            "y": -115,
                            "width": 1210,
                            "height": 2150,
                        }
                    ],
                }
            ]
        },
        created_at_utc="2026-12-13T00:00:00Z",
    )
    motion_path = (
        short_job_path.parent.parent
        / "manifests"
        / "motion.json"
    )
    motion_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(motion_path, motion)
    updated_job = short_job.model_copy(
        update={
            "manifests": {
                **short_job.manifests,
                "motion": str(motion_path.resolve()),
            }
        }
    )
    write_json_atomic(short_job_path, updated_job)
    compile_envelope_kdenlive(
        short_job_path, Path(result.kdenlive_path)
    )

    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "fx_preview.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        3.0,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    assert float(frame[10].mean()) > 20
    assert float(frame[1910].mean()) > 20
    mask = (
        (frame[:, :, 0] > 200)
        & (frame[:, :, 1] > 200)
        & (frame[:, :, 2] > 200)
    )
    columns = np.where(mask.any(axis=0))[0]
    assert columns.size > 0
    centroid_x = float(columns.mean())
    assert 540 - 120 <= centroid_x <= 540 + 120


def _job_long(
    tmp_path: Path, video: Path, *, seconds: float
) -> Path:
    work = tmp_path / "joblong"
    work.mkdir(parents=True, exist_ok=True)
    frames = int(round(seconds * FPS))
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=seconds,
        profile=KdenliveProfile(
            width=WIDTH, height=HEIGHT, fps_num=FPS, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=frames,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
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
    transcript = _transcript(video).model_copy(
        update={"edited_duration_sec": seconds}
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="shorts-job-long",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _bottom_images(tmp_path: Path, count: int) -> list[Path]:
    paths: list[Path] = []
    colors = [
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
        (255, 255, 0),
        (255, 0, 255),
        (0, 255, 255),
        (255, 128, 0),
        (128, 0, 255),
        (0, 128, 255),
        (128, 255, 0),
    ]
    for index in range(count):
        path = tmp_path / f"bottom{index}.png"
        Image.new("RGB", (320, 180), colors[index]).save(path)
        paths.append(path)
    return paths


def test_split_screen_rotating_bottom_uses_all_media(
    tmp_path: Path,
) -> None:
    from vf_core.validator import validate_final_project

    video = _make_video(
        tmp_path / "long.mp4", color="blue", seconds=36.0
    )
    job_path = _job_long(tmp_path, video, seconds=36.0)
    bottoms = _bottom_images(tmp_path, 8)

    result = create_short_project(
        output_dir=tmp_path / "rot out",
        start_sec=1.0,
        end_sec=33.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(path) for path in bottoms],
        track_face=False,
        short_name="rot_short",
        target_width=720,
        target_height=1280,
    )

    assert not any(
        warning.startswith("short_bottom_media_unused")
        for warning in result.warnings
    )
    base_payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    bottom_assets = {
        asset["path"]
        for asset in base_payload["assets"]
        if "_bottom" in str(asset.get("path") or "")
    }
    assert len(bottom_assets) == 8
    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert (
        report["editorial_checks"]["short_double_crop_detected"]
        is False
    )


def test_split_screen_rotating_bottom_warns_unused(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "long20.mp4", color="blue", seconds=22.0
    )
    job_path = _job_long(tmp_path, video, seconds=22.0)
    bottoms = _bottom_images(tmp_path, 10)

    result = create_short_project(
        output_dir=tmp_path / "rot20 out",
        start_sec=1.0,
        end_sec=21.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_paths=[str(path) for path in bottoms],
        track_face=False,
        short_name="rot20_short",
        target_width=720,
        target_height=1280,
    )

    assert any(
        warning.startswith("short_bottom_media_unused")
        for warning in result.warnings
    )


def _with_scene_map(
    job_path: Path,
    segments: list,
    video: Path,
) -> Path:
    from vf_core.scene_map import SceneMap

    scene_map = SceneMap(
        source_video=str(video.resolve()), segments=segments
    )
    scene_path = job_path.parent / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = read_json_model(job_path, JobState).model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    return job_path


def test_screen_speaker_split_only_mirrors_screen_segments(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneSegment

    video = _make_video(tmp_path / "base.mp4", color="blue")
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                has_face=False,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                cx=0.5,
                has_face=True,
            ),
        ],
        video,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_split_scene",
    )
    assert any(
        warning
        == "screen_speaker_split_adapted_non_screen_segments"
        for warning in result.warnings
    )
    assert result.adapted_non_screen_segments_count == 1
    assert result.pip_segments_count == 1
    payload = json.loads(
        Path(result.base_timeline_path).read_text(
            encoding="utf-8-sig"
        )
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    v1_clips = tracks["V1"]["clips"]
    v2_clips = tracks["V2"]["clips"]
    assert len(v1_clips) == 2
    # Only the screen segment (first half) is mirrored in V2.
    assert len(v2_clips) == 1
    assert v2_clips[0]["timeline_in_frame"] == 0
    # Screen segment uses pure qtblend close-up on V1 (no crop)...
    assert v1_clips[0].get("crop") is None
    closeup_rect = v1_clips[0]["transform_keyframes"][0]
    assert closeup_rect["width"] > 1080
    assert v2_clips[0].get("crop") is None
    # ...while the full-presenter segment covers the whole frame.
    assert v1_clips[1].get("crop") is None
    rect = v1_clips[1]["transform_keyframes"][0]
    assert rect["height"] == 1920


@pytest.mark.integration
def test_screen_speaker_split_fallback_pip_first_frame(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneSegment

    video = _make_screen_facecam_video(
        tmp_path / "screen_fallback.mp4",
        facecam_x=1460,
    )
    job_path = _job_multi_cut(
        tmp_path,
        video,
        cuts=2,
        width=1920,
        height=1080,
    )
    job_path = _with_scene_map(
        job_path,
        [
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                cx=0.5,
                cy=0.5,
                has_face=False,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                cx=0.88,
                cy=0.20,
                bw=0.11,
                bh=0.16,
                has_face=True,
                in_corner=True,
                is_screen_recording=True,
            ),
        ],
        video,
    )
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="screen_speaker_split",
        track_face=False,
        short_name="short_fallback",
    )
    assert (
        "screen_speaker_split_adapted_non_screen_segments"
        not in result.warnings
    )
    payload = json.loads(
        Path(result.base_timeline_path).read_text(
            encoding="utf-8-sig"
        )
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    assert len(tracks["V1"]["clips"]) == 2
    assert len(tracks["V2"]["clips"]) == 2
    v1_clip = tracks["V1"]["clips"][0]
    v2_clip = tracks["V2"]["clips"][0]
    assert v1_clip.get("crop") is None
    assert v2_clip.get("crop") is None
    top_rect = v1_clip["transform_keyframes"][0]
    assert top_rect["x"] < 0
    assert top_rect["width"] > 1080
    bottom_rect = v2_clip["transform_keyframes"][0]
    assert (
        bottom_rect["x"],
        bottom_rect["y"],
        bottom_rect["width"],
        bottom_rect["height"],
    ) == (0, 960, 1080, 960)
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    if find_melt() is None:
        pytest.skip("melt is required for the pixel proof")
    rendered = render_short_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "fallback_pip.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        0.5,
        width=1080,
        height=1920,
        tmp_path=tmp_path,
    )
    top = frame[:960].astype(int)
    bottom = frame[960:].astype(int)
    red_top = (
        (top[:, :, 0] > 150)
        & (top[:, :, 0] > top[:, :, 1] + 40)
        & (top[:, :, 0] > top[:, :, 2] + 40)
    )
    red_bottom = (
        (bottom[:, :, 0] > 150)
        & (bottom[:, :, 0] > bottom[:, :, 1] + 40)
        & (bottom[:, :, 0] > bottom[:, :, 2] + 40)
    )
    green_bottom = (
        (bottom[:, :, 1] > 120)
        & (bottom[:, :, 1] > bottom[:, :, 0] + 40)
        & (bottom[:, :, 1] > bottom[:, :, 2] + 40)
    )
    black_top = (
        (top[:, :, 0] < 10)
        & (top[:, :, 1] < 10)
        & (top[:, :, 2] < 10)
    )
    assert float(red_top.mean()) >= 0.35
    assert int(black_top.sum()) == 0
    assert float(red_bottom.mean()) < 0.005
    assert float(green_bottom.mean()) >= 0.90


def _write_rotated_video(path: Path) -> Path:
    import struct as _struct

    _make_video(path, color="green", seconds=4.0)
    payload = bytearray(path.read_bytes())
    tkhd_at = payload.find(b"tkhd")
    assert tkhd_at > 0
    version = payload[tkhd_at + 4]
    matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
    payload[matrix_at : matrix_at + 36] = _struct.pack(
        ">9i",
        0,
        0x00010000,
        0,
        -0x00010000,
        0,
        0,
        0,
        0,
        0x40000000,
    )
    path.write_bytes(bytes(payload))
    return path


def test_split_screen_rotated_bottom_media_autorotated(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", color="blue")
    rotated = _write_rotated_video(tmp_path / "rodado.mp4")
    assert probe_media(rotated).rotation in (90, 270)
    job_path = _job(tmp_path, video)
    result = create_short_project(
        output_dir=tmp_path / "shorts out",
        start_sec=1.0,
        end_sec=7.0,
        job_state_path=job_path,
        layout="split_screen",
        bottom_media_path=str(rotated),
        track_face=False,
        split_ratio=0.5,
        short_name="short_rotated",
        target_width=720,
        target_height=1280,
    )
    assert any(
        warning.startswith("short_bottom_media_autorotated:")
        for warning in result.warnings
    )
    short_dir = tmp_path / "shorts out" / "short_rotated"
    uprights = list(short_dir.rglob("*_upright.mkv"))
    assert len(uprights) == 1
    assert probe_media(uprights[0]).rotation == 0
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


def test_discover_job_broll_media_priority_and_existing_paths(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AssetEntry, StageManifest

    from vf_shorts.pipeline import _discover_job_broll_media

    work = tmp_path / "job"
    work.mkdir()
    meta_video = tmp_path / "meta_video.mkv"
    meta_video.write_bytes(b"meta-video")
    asset_video = tmp_path / "asset_video.mkv"
    asset_video.write_bytes(b"asset-video")
    asset_image = tmp_path / "asset_image.png"
    asset_image.write_bytes(b"asset-image")
    unapproved = tmp_path / "unapproved.mkv"
    unapproved.write_bytes(b"unapproved")
    background = tmp_path / "cover_bg.png"
    background.write_bytes(b"bg")
    missing = tmp_path / "missing.mkv"
    manifest = StageManifest(
        stage="broll",
        base_video="/tmp/base.mp4",
        assets=[
            AssetEntry(
                asset_id="img_approved",
                stage="broll",
                kind="image",
                path=str(asset_image.resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                approved=True,
            ),
            AssetEntry(
                asset_id="vid_approved",
                stage="broll",
                kind="video",
                path=str(asset_video.resolve()),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                approved=True,
            ),
            AssetEntry(
                asset_id="vid_unapproved",
                stage="broll",
                kind="video",
                path=str(unapproved.resolve()),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                approved=False,
            ),
            AssetEntry(
                asset_id="cover_bg",
                stage="broll",
                kind="image",
                path=str(background.resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                approved=True,
            ),
        ],
        created_at_utc="2026-12-17T00:00:00Z",
        meta={
            "applied_video_paths": [
                str(meta_video.resolve()),
                str(missing),
            ]
        },
    )
    manifest_path = work / "manifests" / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = JobState(
        job_id="job",
        project_dir=str(work.resolve()),
        source_video="/tmp/base.mp4",
        manifests={"broll": str(manifest_path.resolve())},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    discovered = _discover_job_broll_media(job_path, job)
    assert discovered == [
        str(meta_video.resolve()),
        str(asset_video.resolve()),
        str(asset_image.resolve()),
    ]
    limited = _discover_job_broll_media(job_path, job, max_items=2)
    assert limited == [
        str(meta_video.resolve()),
        str(asset_video.resolve()),
    ]
    manifest_no_meta = manifest.model_copy(update={"meta": {}})
    write_json_atomic(manifest_path, manifest_no_meta)
    fallback = _discover_job_broll_media(job_path, job)
    assert fallback == [
        str(asset_video.resolve()),
        str(asset_image.resolve()),
    ]


def test_split_screen_auto_loads_broll_manifest_media(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        AssetEntry,
        JobState,
        StageManifest,
        read_json_model,
        write_json_atomic,
    )

    video = _make_video(
        tmp_path / "base.mp4", color="blue", seconds=8.0
    )
    job_path = _job_multi_cut(tmp_path, video, cuts=2)
    broll_clip = _make_video(
        tmp_path / "broll_clip.mkv", color="green", seconds=8.0
    )
    manifest = StageManifest(
        stage="broll",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(broll_clip.resolve()),
                start_sec=0.0,
                end_sec=8.0,
                duration_sec=8.0,
                approved=True,
            )
        ],
        created_at_utc="2026-12-17T00:00:00Z",
        meta={
            "applied_video_paths": [str(broll_clip.resolve())]
        },
    )
    manifest_path = job_path.parent / "manifests" / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = read_json_model(job_path, JobState).model_copy(
        update={
            "manifests": {"broll": str(manifest_path.resolve())},
            "completed_stages": ["cut", "broll"],
        }
    )
    write_json_atomic(job_path, job)
    result = create_short_project(
        output_dir=tmp_path / "shorts auto",
        start_sec=0.0,
        end_sec=8.0,
        job_state_path=job_path,
        layout="split_screen",
        track_face=False,
        short_name="short_auto",
    )
    assert result.layout == "split_screen"
    assert result.adapted_non_screen_segments_count == 0
    assert result.pip_segments_count == 0
    payload = json.loads(
        Path(result.base_timeline_path).read_text(
            encoding="utf-8-sig"
        )
    )
    tracks = {
        track["name"]: track
        for track in payload["tracks"]
        if track["kind"] == "video"
    }
    assert tracks["V2"]["clips"]
    assets_by_id = {
        asset["asset_id"]: asset for asset in payload["assets"]
    }
    v2_assets = [
        assets_by_id[clip["asset_id"]]
        for clip in tracks["V2"]["clips"]
    ]
    assert any(Path(asset["path"]).suffix == ".mkv" for asset in v2_assets)
````

## File: vf-shorts/tests/test_shorts_phase3_mcp_cli_setup.py
````python
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)

from vf_shorts import mcp_server, setup_local

ROOT = Path(__file__).resolve().parents[1]


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / len(tokens)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def _shorts_job(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-shorts source")
    texts = [
        "cidade à noite com 3 carros",
        "linha calma do roteiro aqui",
        "Atenção: segredo importante!",
        "o projeto segue em linha reta",
        "mais 42 resultados finais agora",
        "fechamento calmo do vídeo aqui",
    ]
    sentences = [
        _sentence(index, index * 10.0, index * 10.0 + 6.0, texts[index])
        for index in range(6)
    ]
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=sentences,
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=1800,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=60.0,
        profile=KdenliveProfile(
            width=1280,
            height=720,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source.resolve()),
                kind="video",
                duration_frames=1800,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="shorts-job",
        project_dir=str(tmp_path),
        source_video=str(source.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path, transcript_path


def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)
    output = tmp_path / "out"

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "shorts_health",
                "shorts_suggest_hooks",
                "shorts_create",
                "shorts_locate_phrase",
                "shorts_render",
            }
            health = await client.call_tool("shorts_health", {})
            hooks = await client.call_tool(
                "shorts_suggest_hooks",
                {
                    "job_state_path": str(job_path),
                    "max_hooks": 3,
                },
            )
            created = await client.call_tool(
                "shorts_create",
                {
                    "output_dir": str(output),
                    "start_sec": 1.0,
                    "end_sec": 7.0,
                    "job_state_path": str(job_path),
                    "layout": "full_face",
                    "track_face": False,
                    "short_name": "short_01",
                },
            )
            return health.data, hooks.data, created.data

    health, hooks, created = asyncio.run(_run())
    assert health["ok"] is True
    assert health["version"] == "1.18.0"
    assert health["opencv_version"]
    assert hooks["ok"] is True
    assert hooks["hook_count"] >= 1
    assert hooks["hooks"][0]["recommended_layout"] in {
        "full_face",
        "split_screen",
    }
    assert created["ok"] is True
    assert created["layout"] == "full_face"
    assert created["tracking_method"] == "centered_fallback"
    assert "face_tracking_fallback_centered" in created["warnings"]
    assert (created["width"], created["height"]) == (1080, 1920)
    assert created["adapted_non_screen_segments_count"] == 0
    assert created["pip_segments_count"] == 0
    assert Path(created["kdenlive_path"]).is_file()
    assert Path(created["job_state_path"]).is_file()
    assert Path(created["base_timeline_path"]).is_file()
    assert Path(created["edited_transcript_path"]).is_file()
    assert not list((output).rglob("*.mp4"))
    report = validate_kdenlive_file(Path(created["kdenlive_path"]))
    assert report["ok"] is True
    assert report["video_tracks"] >= 1


def test_mcp_structured_errors(tmp_path: Path) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            no_input = await client.call_tool(
                "shorts_create",
                {
                    "output_dir": str(tmp_path / "no-input"),
                    "start_sec": 1.0,
                    "end_sec": 5.0,
                },
            )
            no_hooks_input = await client.call_tool(
                "shorts_suggest_hooks",
                {},
            )
            bad_bounds = await client.call_tool(
                "shorts_create",
                {
                    "output_dir": str(tmp_path / "bad-bounds"),
                    "start_sec": 5.0,
                    "end_sec": 5.0,
                    "job_state_path": str(job_path),
                },
            )
            return no_input.data, no_hooks_input.data, bad_bounds.data

    no_input, no_hooks_input, bad_bounds = asyncio.run(_run())
    for payload in (no_input, no_hooks_input):
        assert payload["ok"] is False
        assert payload["error_code"] == "missing_short_input"
        assert payload["fix_hint"]
    assert bad_bounds["ok"] is False
    assert bad_bounds["error_code"] == "invalid_short_bounds"


def test_cli_health_and_suggest_subprocess(tmp_path: Path) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)
    health = subprocess.run(
        ["uv", "run", "vf-shorts", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert health.returncode == 0, health.stderr
    health_payload = json.loads(health.stdout)
    assert health_payload["ok"] is True
    assert health_payload["version"] == "1.18.0"
    assert "opencv_version" in health_payload
    assert "melt_ok" in health_payload

    suggest = subprocess.run(
        [
            "uv",
            "run",
            "vf-shorts",
            "suggest-hooks",
            "--job-state",
            str(job_path),
            "--max-hooks",
            "3",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert suggest.returncode == 0, suggest.stderr
    suggest_payload = json.loads(suggest.stdout)
    assert suggest_payload["ok"] is True
    assert suggest_payload["hook_count"] >= 1


def test_setup_local_preserves_vf_cut_and_agents(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    target = tmp_path / "project"
    target.mkdir()
    original_agents = "# existing vf-cut guide\n"
    (target / "AGENTS.md").write_text(
        original_agents,
        encoding="utf-8",
    )
    config = {
        "mcp": {
            "vf-cut": {
                "type": "local",
                "command": ["vf-cut-mcp"],
            }
        }
    }
    (target / "opencode.json").write_text(
        "\ufeff" + json.dumps(config),
        encoding="utf-8",
    )

    summary = setup_local.run(
        target,
        create=True,
        self_check=False,
    )
    assert summary["ok"] is True
    assert summary["backup"]
    persisted = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in persisted["mcp"]
    entry = persisted["mcp"]["vf-shorts"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        original_agents
    )
    assert (target / "VF_SHORTS_GUIDE.md").is_file()
    assert summary["vf_shorts_guide"]
    assert not (target / "opencode.json").read_bytes().startswith(
        b"\xef\xbb\xbf"
    )

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        setup_local.SetupError,
        match="global_config_forbidden",
    ):
        setup_local.run(global_dir, create=True, self_check=False)


def test_wrappers_agents_and_readme_contract() -> None:
    install_wrapper = (ROOT / "instalar_vf_shorts.bat").read_text(
        encoding="utf-8"
    )
    prepare_wrapper = (
        ROOT / "preparar_pasta_vf_shorts.bat"
    ).read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for wrapper in (install_wrapper, prepare_wrapper):
        assert "v1.18.0" in wrapper
        assert "call" in wrapper.lower()
        assert "instalar_vf_studio.bat" in wrapper.lower() or (
            "preparar_pasta_vf_studio.bat" in wrapper.lower()
        )
    assert len(agents.splitlines()) <= 60
    for tool in (
        "shorts_health",
        "shorts_suggest_hooks",
        "shorts_create",
        "shorts_render",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "full_face" in agents and "split_screen" in agents
    assert "face" in agents.lower()
    assert "melt" in readme.lower()


def test_shorts_locate_phrase_and_guard_fix_hint(
    tmp_path: Path,
) -> None:
    job_path, _transcript_path = _shorts_job(tmp_path)
    payload = mcp_server.shorts_locate_phrase_impl(
        str(job_path), "carros"
    )
    assert payload["ok"] is True
    assert payload["count"] >= 1
    assert payload["which"] == "edited"
    missing = mcp_server.shorts_locate_phrase_impl(
        str(tmp_path / "nope.json"), "carros"
    )
    assert missing["ok"] is False
    assert "error_code" in missing
    assert "fix_hint" in missing
````

## File: vf-shorts/AGENTS.md
````markdown
# vf-shorts v1.18.0 — Shorts 9:16 Kdenlive-first

Você opera o `vf-shorts` via MCP. Trabalhe sobre `job_state.json` +
`edited_transcript.json` (modo `2b`) e **não gere MP4** no fluxo normal.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, janela do
Short (`start_sec`/`end_sec`) ou gancho sugerido, layout (`full_face`,
`split_screen` ou `screen_speaker_split`) e mídia inferior/`bottom_media_path` quando aplicável.

## Fluxo obrigatório

1. `shorts_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e OpenCV.
2. `shorts_suggest_hooks`/`shorts_locate_phrase`: peça 3–5 ganchos virais (25–55 s, frases
   completas, não sobrepostos; CTA no meio penaliza −2,5 e vídeos
   ≥180 s exigem 15 s entre hooks) com `recommended_layout` e score
   (`screen_speaker_split` quando o trecho menciona tela/código;
   `scene_map` expõe `has_face/pip_corner/screen_recording_ratio`,
   PiP de canto penaliza com `pip_corner_risk_...`; `screen_speaker_split` com rosto nos primeiros 2,5 s recebe bônus +0,35).
3. `shorts_create`: crie o projeto 9:16 do Short na própria pasta-envelope (internos em `_dados/`, só `short_XX.kdenlive` na raiz; cover-fill `qtblend` sem `avfilter.crop` no `full_face`):
   - fatia `BaseTimeline` + `EditedTranscript` (tempos de fonte preservados);
   - `layout="full_face"`: apresentador em tela cheia com face tracking
     multi-estágio (CLAHE `alt2`/`default`/`profile`/`upperbody` →
     `motion_centroid` → centrado) por segmentos-fonte, deadzone + EMA,
     ≤25 keyframes `qtblend`; retornos trazem `tracking_method`,
     `speaker_cx_median` e `warnings` (`face_tracking_fallback_centered`
     quando centrado); `speaker_x_hint` força `manual_hint`;
   - `layout="split_screen"` (loop de bottom em vídeo >3x avisa; `max_loop_repeats` trava): apresentador na metade superior e
     `bottom_media_path` preparado uma vez em `_dados/assets/broll/*.mkv` (1080x960) com
     cover + Ken Burns por `motion_index % 4`, `crop=None` e rect estático `0 960 1080 960 1.0`
     (zero tarjas/`avfilter.crop` em V2); sem `bottom_media_paths`, carrega automaticamente os B-rolls aprovados de `broll.json` do job pai (`applied_video_paths`/assets, nunca importa `vf_broll`); `bottom_fit_mode="blur_bg"` compõe fundo desfocado em proxy;
   - `layout="screen_speaker_split"`: close-up fechado no rosto do
     apresentador na metade superior V1 (`qtblend` puro sem crop) e a
     tela em zoom na inferior V2 (clipe pré-cortado 1080x960 longe da
     facecam; ou `bottom_media_path`); só adapta a `full_face` se
     `not is_screen_recording and has_face and not in_corner`, senão `fallback_pip`
     mantém apresentador em V1; retorna `adapted_non_screen_segments_count`/`pip_segments_count`; legenda recomendada `grande`/`lower_third` em todos os layouts;
   - `aligned_words.json` do `vf-cut` é fatiado para a pasta do Short e
     apontado em `JobState.cut_aligned_words_path` (reuso CTC nas legendas);
   - `scene_map.json` do job é reutilizado no tracking (sem re-rodar
     OpenCV) e cada Short ganha `SHORTS_UPLOAD.md` pronto para publicar;
   - `subtitle_ass_path` opcional embute o `.ass` 9:16 no envelope.
   - `faceless_broll` (Dark): sem V1, B-rolls 1080x1920 preparados em `.mkv` com cover + Ken Burns
     (`crop=None`, rect `0 0 1080 1920 1.0`); `bottom_media_paths` rotativos a cada 4–6 s; auto-descoberta de `broll.json` quando omitido.
4. Confira `kdenlive_path`, `job_state_path`, layout, janela e
   `face_points` no retorno.
5. Só gere MP4 se o usuário pedir: `shorts_render` (`preview`/`final`).

## Regras

- **Nunca** chame `shorts_render` no fluxo normal; `2b` não cria `.mp4`.
- Cada Short vive em `output_dir/<short_name>/` com base/transcript/job
  próprios fatiados — não altere o job original do vídeo longo.
- Rosto ausente mantém o último centro âncora (sem saltos); sem detecção,
  o cover fica centrado.
- Preserve `opencode.json` local; nunca altere o config global.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre o `.kdenlive` do Short, layout, janela fatiada e se
  o render foi opt-in.
````

## File: vf-shorts/instalar_vf_shorts.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-shorts v1.18.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-shorts/preparar_pasta_vf_shorts.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-shorts v1.18.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-shorts/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-shorts"
version = "1.18.0"
description = "9:16 Shorts projects with face tracking and split-screen for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "opencv-python-headless>=4.10,<5",
    "pillow>=10",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-shorts = "vf_shorts.cli:main"
vf-shorts-mcp = "vf_shorts.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_shorts"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_shorts/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_shorts"]
````

## File: vf-shorts/README.md
````markdown
# vf-shorts v1.18.0

Projetos `.kdenlive` verticais 9:16 (Shorts) a partir do envelope do vídeo
longo, em modo Kdenlive-first (`2b`, sem MP4 intermediário).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll`, `vf-audio` e `vf-shorts`, valida os pacotes e registra os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## CLI

```bash
vf-shorts health
vf-shorts suggest-hooks --job-state ./work/job_state.json --max-hooks 5
vf-shorts create --output-dir ./shorts \
  --job-state ./work/job_state.json \
  --start 12 --end 52 --layout full_face --short-name short_01
vf-shorts create --output-dir ./shorts \
  --job-state ./work/job_state.json \
  --start 70 --end 110 --layout split_screen \
  --bottom-media ./broll/clipe.mp4 --subtitle ./shorts/short_02.ass \
  --short-name short_02
vf-shorts render ./shorts/short_01/short_01.kdenlive ./short_01.mp4 --mode preview
```

`create` **não** gera MP4. `render` é sempre opt-in e usa `melt`.
Em `split_screen`/`faceless_broll`, se `bottom_media_path`/`bottom_media_paths`
forem omitidos, os B-rolls aprovados são descobertos automaticamente no
`broll.json` do job pai (`meta.applied_video_paths` e assets aprovados,
lidos via `StageManifest` sem importar `vf_broll`).

## MCP (4 tools)

- `shorts_health` — FFmpeg, melt, NVENC, OpenCV e versões.
- `shorts_suggest_hooks` — ganchos virais com layout recomendado
  (`screen_speaker_split` quando o trecho menciona tela/código);
  trechos com CTA ("deixa o like", "seja membro"…) penalizam −2,5,
  vídeos ≥180 s mantêm ≥15 s entre hooks selecionados e hooks
  `screen_speaker_split` com rosto nos primeiros 2,5 s recebem +0,35.
- `shorts_create` — fatia timeline/transcript e compila o Short 9:16
  (cover-fill qtblend por segmento sem duplo-crop, envelope de áudio fatiado
  do job pai e internos em `_dados/`, só o `.kdenlive` na raiz)
  (avisa/trava loop excessivo de bottom em vídeo e recomenda
  `caption_size="grande"`/`caption_position="lower_third"` em todos os layouts).
- `shorts_render` — render opt-in via `melt`.

## Modos

- `full_face`: apresentador em tela cheia 9:16 seguindo o rosto rastreado
  (Haar OpenCV, deadzone + EMA, ≤25 keyframes `qtblend`).
- `split_screen`: apresentador recortado na metade superior; metade
  inferior com `bottom_media_path`/`bottom_media_paths` preparados uma
  vez em `_dados/assets/broll/*.mkv` (1080×960) com cover total + Ken
  Burns suave (`motion_index % 4`), `crop=None` e rect estático
  `0 960 1080 960 1.0` (zero tarjas pretas e zero `avfilter.crop` em V2).
  `bottom_fit_mode="blur_bg"` compõe fundo desfocado em proxy.
- `faceless_broll`: sem V1, B-rolls 1080×1920 preparados em `.mkv` com
  cover + Ken Burns, `crop=None` e rect estático `0 0 1080 1920 1.0`.
- `screen_speaker_split`: close-up fechado no rosto do apresentador na
  metade superior V1 (`qtblend` puro, sem `avfilter.crop`) e a tela em
  zoom na metade inferior V2 — clipes `.mkv` 1080×960 pré-cortados longe
  da facecam do canto (zero vazamento do apresentador), ou
  `bottom_media_path` explícito. Só segmentos genuinamente de câmera
  cheia (`not is_screen_recording and has_face and not in_corner`) viram
  `full_face`; os demais usam o `fallback_pip` mediano para manter o
  apresentador em V1 e a tela em V2. O retorno traz
  `adapted_non_screen_segments_count` (segmentos de câmera cheia
  adaptados) e `pip_segments_count` (segmentos espelhados em PiP/V2).
- Rosto nunca cortado na borda: nos layouts com `avfilter.crop`
  (`full_face`/`split_screen`), `compute_safe_face_crop` garante 100%
  da caixa facial (`bw`/`bh` do tracker) dentro do crop; no
  `screen_speaker_split` o close-up `qtblend` de V1 centraliza a caixa
  facial. `aligned_words.json` do `vf-cut` é propagado ao Short para
  reuso CTC nas legendas.
- Cada Short grava `<nome>_base_timeline.json`,
  `<nome>_edited_transcript.json`, `<nome>_job_state.json` e
  `<nome>.kdenlive` em `output_dir/<nome>/`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````
