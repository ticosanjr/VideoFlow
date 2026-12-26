"""Deterministic Ken Burns keyframes for the MLT qtblend filter."""

from __future__ import annotations

import math
from typing import Any

from vf_core.kdenlive import (
    build_slot_ken_burns_keyframes as _build_slot_ken_burns_keyframes,
)

from .models import KenBurnsMotion

KEN_BURNS_MOTION_CYCLE: tuple[KenBurnsMotion, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "diagonal_kb",
    "tilt_up",
    "tilt_down",
)

_TRANSITION_CYCLE: tuple[str, ...] = ("fade", "cut")


def next_ken_burns_motion(
    previous: str | None,
    *,
    fallback_index: int = 0,
) -> KenBurnsMotion:
    """Return the next cycle motion, never equal to ``previous``."""
    previous_value = str(previous or "").strip()
    if previous_value in KEN_BURNS_MOTION_CYCLE:
        index = KEN_BURNS_MOTION_CYCLE.index(
            previous_value  # type: ignore[arg-type]
        )
        return KEN_BURNS_MOTION_CYCLE[
            (index + 1) % len(KEN_BURNS_MOTION_CYCLE)
        ]
    return KEN_BURNS_MOTION_CYCLE[
        max(0, int(fallback_index)) % len(KEN_BURNS_MOTION_CYCLE)
    ]


def next_broll_transition(previous: str | None) -> str:
    """Alternate transitions so consecutive placements never repeat one."""
    previous_value = str(previous or "").strip().lower()
    if previous_value in _TRANSITION_CYCLE:
        index = _TRANSITION_CYCLE.index(previous_value)
        return _TRANSITION_CYCLE[(index + 1) % len(_TRANSITION_CYCLE)]
    return _TRANSITION_CYCLE[0]


def build_slot_ken_burns_keyframes(
    motion: KenBurnsMotion | str,
    *,
    slot_x: int,
    slot_y: int,
    slot_w: int,
    slot_h: int,
    duration_frames: int,
    fps: int = 30,
) -> list[dict[str, Any]]:
    """Slot-confined Ken Burns keyframes for ``qtblend`` sub-rectangles."""
    return _build_slot_ken_burns_keyframes(
        str(motion),
        slot_x=slot_x,
        slot_y=slot_y,
        slot_w=slot_w,
        slot_h=slot_h,
        duration_frames=duration_frames,
        fps=fps,
    )


def _keyframe(
    frame_offset: int,
    x: int,
    y: int,
    width: int,
    height: int,
    opacity: float = 1.0,
) -> dict[str, Any]:
    return {
        "frame_offset": frame_offset,
        "x": int(x),
        "y": int(y),
        "width": int(width),
        "height": int(height),
        "opacity": float(opacity),
        "rotation": 0.0,
    }


def _slide_in_keyframes(
    motion: KenBurnsMotion,
    *,
    canvas_width: int,
    canvas_height: int,
    duration_frames: int,
    end_offset: int,
    zoom_factor: float,
    fps: float,
) -> list[dict[str, Any]]:
    safe_fps = max(1, int(fps))
    duration_sec = float(duration_frames) / float(safe_fps)
    if duration_sec < 0.5:
        enter_sec = min(0.20, duration_sec * 0.4)
    else:
        enter_sec = 0.30
    frame_enter = min(
        end_offset,
        max(1, int(round(enter_sec * safe_fps))),
    )
    if motion == "slide_in_right":
        start = _keyframe(
            0,
            canvas_width,
            0,
            canvas_width,
            canvas_height,
            opacity=0.0,
        )
    else:
        start = _keyframe(
            0,
            0,
            canvas_height,
            canvas_width,
            canvas_height,
            opacity=0.0,
        )
    entered = _keyframe(
        frame_enter,
        0,
        0,
        canvas_width,
        canvas_height,
        opacity=1.0,
    )
    frames = [start, entered]
    if frame_enter < end_offset:
        drift_scale = (
            float(zoom_factor)
            if float(zoom_factor) > 1.0
            else 1.06
        )
        drift_w = max(
            canvas_width,
            int(round(canvas_width * drift_scale)),
        )
        drift_h = max(
            canvas_height,
            int(round(canvas_height * drift_scale)),
        )
        drift_x = -(drift_w - canvas_width) // 2
        drift_y = -(drift_h - canvas_height) // 2
        frames.append(
            _keyframe(
                end_offset,
                drift_x,
                drift_y,
                drift_w,
                drift_h,
                opacity=1.0,
            )
        )
    return frames


def _pan_zoom_keyframes(
    motion: KenBurnsMotion,
    *,
    canvas_width: int,
    canvas_height: int,
    end_offset: int,
    zoom_factor: float,
    scaled_width: int,
    scaled_height: int,
    dx: int,
    dy: int,
    center_x: int,
    center_y: int,
) -> list[dict[str, Any]] | None:
    if motion == "static":
        return [
            _keyframe(
                0,
                0,
                0,
                canvas_width,
                canvas_height,
            )
        ]
    if motion == "zoom_in":
        return [
            _keyframe(
                0,
                0,
                0,
                canvas_width,
                canvas_height,
            ),
            _keyframe(
                end_offset,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "zoom_out":
        return [
            _keyframe(
                0,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
            _keyframe(
                end_offset,
                0,
                0,
                canvas_width,
                canvas_height,
            ),
        ]
    if motion == "pan_left":
        return [
            _keyframe(
                0,
                0,
                center_y,
                scaled_width,
                scaled_height,
            ),
            _keyframe(
                end_offset,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "pan_right":
        return [
            _keyframe(
                0,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
            _keyframe(
                end_offset,
                0,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    return None


def _static_or_camera_keyframes(
    motion: KenBurnsMotion,
    *,
    canvas_width: int,
    canvas_height: int,
    end_offset: int,
    zoom_factor: float,
    scaled_width: int,
    scaled_height: int,
    dx: int,
    dy: int,
    center_x: int,
    center_y: int,
) -> list[dict[str, Any]]:
    fixed = _pan_zoom_keyframes(
        motion,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        end_offset=end_offset,
        zoom_factor=zoom_factor,
        scaled_width=scaled_width,
        scaled_height=scaled_height,
        dx=dx,
        dy=dy,
        center_x=center_x,
        center_y=center_y,
    )
    if fixed is not None:
        return fixed
    if motion in {"tilt_up", "tilt_down"}:
        tilt_scale = max(float(zoom_factor), 1.12)
        tilt_w = int(round(canvas_width * tilt_scale))
        tilt_h = int(round(canvas_height * tilt_scale))
        tilt_dx = tilt_w - canvas_width
        tilt_dy = tilt_h - canvas_height
        tilt_x = -tilt_dx // 2
        if motion == "tilt_up":
            return [
                _keyframe(0, tilt_x, 0, tilt_w, tilt_h),
                _keyframe(end_offset, tilt_x, -tilt_dy, tilt_w, tilt_h),
            ]
        return [
            _keyframe(0, tilt_x, -tilt_dy, tilt_w, tilt_h),
            _keyframe(end_offset, tilt_x, 0, tilt_w, tilt_h),
        ]
    if motion == "diagonal_kb":
        start_scale = 1.04
        end_scale = min(float(zoom_factor) + 0.04, 1.18)
        start_w = int(round(canvas_width * start_scale))
        start_h = int(round(canvas_height * start_scale))
        end_w = int(round(canvas_width * end_scale))
        end_h = int(round(canvas_height * end_scale))
        return [
            _keyframe(0, 0, 0, start_w, start_h),
            _keyframe(
                end_offset,
                -(end_w - canvas_width),
                -(end_h - canvas_height),
                end_w,
                end_h,
            ),
        ]
    raise ValueError("unknown_ken_burns_motion")


def build_ken_burns_keyframes(
    motion: KenBurnsMotion,
    *,
    canvas_width: int,
    canvas_height: int,
    duration_frames: int,
    zoom_factor: float = 1.06,
    fps: int = 30,
) -> list[dict[str, Any]]:
    """Return qtblend ``rect`` keyframes covering the whole canvas."""
    if canvas_width <= 0 or canvas_height <= 0:
        raise ValueError("invalid_canvas")
    if duration_frames <= 0:
        raise ValueError("invalid_duration_frames")
    fps_value = float(fps)
    if not math.isfinite(fps_value) or int(fps_value) <= 0:
        raise ValueError("invalid_fps")
    if not math.isfinite(float(zoom_factor)) or zoom_factor < 1.0:
        raise ValueError("invalid_zoom_factor")
    if duration_frames == 1:
        return [_keyframe(0, 0, 0, canvas_width, canvas_height)]
    scaled_width = int(round(canvas_width * zoom_factor))
    scaled_height = int(round(canvas_height * zoom_factor))
    dx = scaled_width - canvas_width
    dy = scaled_height - canvas_height
    end_offset = max(1, duration_frames - 1)
    center_x = -dx // 2
    center_y = -dy // 2
    if motion in {"slide_in_right", "slide_in_bottom"}:
        return _slide_in_keyframes(
            motion,
            canvas_width=canvas_width,
            canvas_height=canvas_height,
            duration_frames=duration_frames,
            end_offset=end_offset,
            zoom_factor=zoom_factor,
            fps=fps_value,
        )
    return _static_or_camera_keyframes(
        motion,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        end_offset=end_offset,
        zoom_factor=zoom_factor,
        scaled_width=scaled_width,
        scaled_height=scaled_height,
        dx=dx,
        dy=dy,
        center_x=center_x,
        center_y=center_y,
    )
