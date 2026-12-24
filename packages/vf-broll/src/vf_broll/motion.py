"""Deterministic Ken Burns keyframes for the MLT qtblend filter."""

from __future__ import annotations

from typing import Any

from vf_core.kdenlive import (
    build_slot_ken_burns_keyframes as _build_slot_ken_burns_keyframes,
)

from .models import KenBurnsMotion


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
    if zoom_factor < 1.0:
        raise ValueError("invalid_zoom_factor")

    def keyframe(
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

    if duration_frames == 1:
        return [keyframe(0, 0, 0, canvas_width, canvas_height)]

    scaled_width = int(round(canvas_width * zoom_factor))
    scaled_height = int(round(canvas_height * zoom_factor))
    dx = scaled_width - canvas_width
    dy = scaled_height - canvas_height
    end_offset = max(1, duration_frames - 1)
    center_x = -dx // 2
    center_y = -dy // 2

    if motion == "static":
        return [
            keyframe(
                0,
                0,
                0,
                canvas_width,
                canvas_height,
            )
        ]
    if motion == "zoom_in":
        return [
            keyframe(
                0,
                0,
                0,
                canvas_width,
                canvas_height,
            ),
            keyframe(
                end_offset,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "zoom_out":
        return [
            keyframe(
                0,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
            keyframe(
                end_offset,
                0,
                0,
                canvas_width,
                canvas_height,
            ),
        ]
    if motion == "pan_left":
        return [
            keyframe(
                0,
                0,
                center_y,
                scaled_width,
                scaled_height,
            ),
            keyframe(
                end_offset,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "pan_right":
        return [
            keyframe(
                0,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
            keyframe(
                end_offset,
                0,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion in {"tilt_up", "tilt_down"}:
        tilt_scale = max(float(zoom_factor), 1.12)
        tilt_w = int(round(canvas_width * tilt_scale))
        tilt_h = int(round(canvas_height * tilt_scale))
        tilt_dx = tilt_w - canvas_width
        tilt_dy = tilt_h - canvas_height
        tilt_x = -tilt_dx // 2
        if motion == "tilt_up":
            return [
                keyframe(0, tilt_x, 0, tilt_w, tilt_h),
                keyframe(end_offset, tilt_x, -tilt_dy, tilt_w, tilt_h),
            ]
        return [
            keyframe(0, tilt_x, -tilt_dy, tilt_w, tilt_h),
            keyframe(end_offset, tilt_x, 0, tilt_w, tilt_h),
        ]
    if motion == "diagonal_kb":
        start_scale = 1.04
        end_scale = min(float(zoom_factor) + 0.04, 1.18)
        start_w = int(round(canvas_width * start_scale))
        start_h = int(round(canvas_height * start_scale))
        end_w = int(round(canvas_width * end_scale))
        end_h = int(round(canvas_height * end_scale))
        return [
            keyframe(0, 0, 0, start_w, start_h),
            keyframe(
                end_offset,
                -(end_w - canvas_width),
                -(end_h - canvas_height),
                end_w,
                end_h,
            ),
        ]
    if motion in {"slide_in_right", "slide_in_bottom"}:
        safe_fps = max(1, int(fps))
        duration_sec = float(duration_frames) / float(safe_fps)
        if duration_sec < 0.5:
            enter_sec = min(0.30, 0.20, duration_sec * 0.4)
        else:
            enter_sec = 0.30
        frame_enter = min(
            end_offset,
            max(1, int(round(enter_sec * safe_fps))),
        )
        if motion == "slide_in_right":
            start = keyframe(
                0,
                canvas_width,
                0,
                canvas_width,
                canvas_height,
                opacity=0.0,
            )
        else:
            start = keyframe(
                0,
                0,
                canvas_height,
                canvas_width,
                canvas_height,
                opacity=0.0,
            )
        entered = keyframe(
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
                keyframe(
                    end_offset,
                    drift_x,
                    drift_y,
                    drift_w,
                    drift_h,
                    opacity=1.0,
                )
            )
        return frames
    raise ValueError("unknown_ken_burns_motion")
