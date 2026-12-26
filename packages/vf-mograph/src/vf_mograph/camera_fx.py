"""Camera effects on the main ``V1`` track, synced to spoken content."""

from __future__ import annotations

import math
import random
import re
from collections.abc import Sequence
from typing import Any

from vf_core.contracts import EditedSentence, EditedTranscript, StageManifest
from vf_core.transcript import fold_text

from .models import CameraFxKind, CameraFxSuggestion

PUNCH_IN_INTENSITY = 1.14
ZOOM_IN_END_SCALE = 1.12
DRIFT_PAN_SCALE = 1.06
MIN_CAMERA_FX_GAP_SEC = 2.5
_MAX_CAMERA_FX_WINDOW_SEC = 5.0

_PIVOT_PHRASES = (
    "mas na verdade",
    "o problema",
    "so que",
    "a verdade",
    "o segredo",
    "porem",
    "na pratica",
    "cuidado",
    "atencao",
    "olha isso",
)
_CLOSING_MARKERS = (
    "portanto",
    "conclusao",
    "em resumo",
    "resumindo",
    "por fim",
    "para concluir",
    "finalmente",
)
_METRIC_UNIT_RE = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:%|(?:x|mil|milhoes|bilhoes|vezes|"
    r"dolares|reais|horas|minutos|segundos|dias)\b)"
)
_MIN_SEMANTIC_SCORE = 2.5



DEFAULT_CAMERA_FX_PIVOT: tuple[float, float] = (0.5, 0.42)


def _resolve_camera_fx_pivot(
    anchor: Any = None,
    face_anchor: Any = None,
    anchor_cx: float | None = None,
    anchor_cy: float | None = None,
) -> tuple[float, float]:
    """Resolve a face pivot ``(cx, cy)`` with safe fallback ``(0.5, 0.42)``."""
    source = anchor if anchor is not None else face_anchor
    cx: float | None = None
    cy: float | None = None
    if source is not None:
        if isinstance(source, dict):
            raw_cx = source.get("cx_norm", source.get("cx"))
            raw_cy = source.get("cy_norm", source.get("cy"))
        elif isinstance(source, (tuple, list)):
            if len(source) >= 2:
                raw_cx, raw_cy = source[0], source[1]
            else:
                raw_cx = raw_cy = None
        else:
            raw_cx = getattr(source, "cx_norm", getattr(source, "cx", None))
            raw_cy = getattr(source, "cy_norm", getattr(source, "cy", None))
        try:
            if raw_cx is not None:
                cx = float(raw_cx)
            if raw_cy is not None:
                cy = float(raw_cy)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_camera_fx_anchor") from exc
    if anchor_cx is not None:
        try:
            cx = float(anchor_cx)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_camera_fx_anchor") from exc
    if anchor_cy is not None:
        try:
            cy = float(anchor_cy)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_camera_fx_anchor") from exc
    if cx is not None and not math.isfinite(cx):
        raise ValueError("invalid_camera_fx_anchor")
    if cy is not None and not math.isfinite(cy):
        raise ValueError("invalid_camera_fx_anchor")
    resolved_cx = (
        min(1.0, max(0.0, cx))
        if cx is not None
        else DEFAULT_CAMERA_FX_PIVOT[0]
    )
    resolved_cy = (
        min(1.0, max(0.0, cy))
        if cy is not None
        else DEFAULT_CAMERA_FX_PIVOT[1]
    )
    return resolved_cx, resolved_cy


def _rect_keyframe(
    frame_offset: int,
    *,
    width: int,
    height: int,
    scale: float,
    x_shift: float = 0.0,
    y_shift: float = 0.0,
    rotation: float = 0.0,
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> dict[str, Any]:
    rect_w = max(2, int(round(width * scale)))
    rect_h = max(2, int(round(height * scale)))
    pivot_x, pivot_y = pivot
    desired_x = int(
        round(pivot_x * float(width - rect_w) + float(x_shift))
    )
    desired_y = int(
        round(pivot_y * float(height - rect_h) + float(y_shift))
    )
    x = max(int(width) - rect_w, min(0, desired_x))
    y = max(int(height) - rect_h, min(0, desired_y))
    return {
        "frame_offset": int(frame_offset),
        "x": int(x),
        "y": int(y),
        "width": rect_w,
        "height": rect_h,
        "opacity": 1.0,
        "rotation": round(float(rotation), 3),
    }


def _dedupe_sorted(keyframes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_offset: dict[int, dict[str, Any]] = {}
    for keyframe in keyframes:
        by_offset[int(keyframe["frame_offset"])] = keyframe
    return [by_offset[offset] for offset in sorted(by_offset)]


def _max_camera_fx_frames(fps: int) -> int:
    return max(1, int(round(_MAX_CAMERA_FX_WINDOW_SEC * max(1, int(fps)))))


def _ramp_frames(duration: int, fps: int, *, max_sec: float = 0.30) -> int:
    last = duration - 1
    if last <= 0:
        return 0
    raw = int(
        round(
            min(
                max(0.0, float(max_sec)) * max(1, int(fps)),
                max(0.0, float(duration)) * 0.25,
            )
        )
    )
    return max(1, min(raw, max(1, last - 1)))


def _identity_keyframe(
    offset: int,
    *,
    width: int,
    height: int,
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> dict[str, Any]:
    return _rect_keyframe(
        offset,
        width=width,
        height=height,
        scale=1.0,
        pivot=pivot,
    )


def _pulse_keyframes(
    peak_scale: float,
    *,
    duration: int,
    width: int,
    height: int,
    fps: int,
    max_ramp_sec: float = 0.30,
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> list[dict[str, Any]]:
    last = duration - 1
    if last <= 0:
        return [_identity_keyframe(0, width=width, height=height, pivot=pivot)]
    if duration == 2:
        return [
            _identity_keyframe(0, width=width, height=height, pivot=pivot),
            _identity_keyframe(last, width=width, height=height, pivot=pivot),
        ]
    ramp = _ramp_frames(duration, fps, max_sec=max_ramp_sec)
    peak = max(1.0, float(peak_scale))
    points = [
        _identity_keyframe(0, width=width, height=height, pivot=pivot),
        _rect_keyframe(
            ramp,
            width=width,
            height=height,
            scale=peak,
            pivot=pivot,
        ),
    ]
    hold_end = last - ramp
    if hold_end > ramp:
        points.append(
            _rect_keyframe(
                hold_end,
                width=width,
                height=height,
                scale=peak,
                pivot=pivot,
            )
        )
    points.append(_identity_keyframe(last, width=width, height=height, pivot=pivot))
    return _dedupe_sorted(points)


def _edge_envelope(
    offset: int,
    *,
    last: int,
    ramp: int,
) -> float:
    if offset <= 0 or offset >= last:
        return 0.0
    if ramp <= 0:
        return 1.0
    if offset < ramp:
        return max(0.0, min(1.0, float(offset) / float(ramp)))
    if offset > last - ramp:
        return max(
            0.0,
            min(1.0, float(last - offset) / float(ramp)),
        )
    return 1.0


def _pan_keyframes(
    effect: CameraFxKind,
    *,
    duration: int,
    width: int,
    height: int,
    fps: int,
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> list[dict[str, Any]]:
    last = duration - 1
    if last <= 0:
        return [_identity_keyframe(0, width=width, height=height, pivot=pivot)]
    if duration == 2:
        return [
            _identity_keyframe(0, width=width, height=height, pivot=pivot),
            _identity_keyframe(last, width=width, height=height, pivot=pivot),
        ]
    ramp = _ramp_frames(duration, fps, max_sec=0.30)
    offsets = {0, ramp, last - ramp, last}
    if last - ramp > ramp:
        offsets.add((ramp + (last - ramp)) // 2)
    rect_w = max(2, int(round(width * DRIFT_PAN_SCALE)))
    slack = max(0, rect_w - width)
    points: list[dict[str, Any]] = []
    for offset in sorted(offsets):
        if offset <= 0 or offset >= last:
            points.append(
                _identity_keyframe(offset, width=width, height=height, pivot=pivot)
            )
            continue
        envelope = _edge_envelope(offset, last=last, ramp=ramp)
        frac = float(offset) / float(last) if last > 0 else 1.0
        if effect == "pan_left":
            shift = -slack / 2.0 + slack * frac
        elif effect == "pan_right":
            shift = slack / 2.0 - slack * frac
        else:
            shift = -slack * frac + slack / 2.0
        points.append(
            _rect_keyframe(
                offset,
                width=width,
                height=height,
                scale=1.0 + (DRIFT_PAN_SCALE - 1.0) * envelope,
                x_shift=shift * envelope,
                pivot=pivot,
            )
        )
    return _dedupe_sorted(points)


def _micro_drift_keyframes(
    *,
    duration: int,
    width: int,
    height: int,
    fps: int,
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> list[dict[str, Any]]:
    last = duration - 1
    if last <= 0:
        return [_identity_keyframe(0, width=width, height=height, pivot=pivot)]
    if duration == 2:
        return [
            _identity_keyframe(0, width=width, height=height, pivot=pivot),
            _identity_keyframe(last, width=width, height=height, pivot=pivot),
        ]
    ramp = _ramp_frames(duration, fps, max_sec=0.30)
    offsets = {0, ramp, last - ramp, last}
    interior_span = last - 2 * ramp
    if interior_span >= 3:
        for step in range(1, 4):
            offsets.add(ramp + int(round(interior_span * step / 4)))
    points: list[dict[str, Any]] = []
    for offset in sorted(offsets):
        if offset <= 0 or offset >= last:
            points.append(
                _identity_keyframe(offset, width=width, height=height, pivot=pivot)
            )
            continue
        envelope = _edge_envelope(offset, last=last, ramp=ramp)
        frac = float(offset) / float(last) if last > 0 else 1.0
        points.append(
            _rect_keyframe(
                offset,
                width=width,
                height=height,
                scale=1.0 + 0.04 * envelope,
                x_shift=12.0 * math.sin(2 * math.pi * frac) * envelope,
                y_shift=8.0 * math.sin(4 * math.pi * frac) * envelope,
                rotation=(
                    0.3
                    * math.sin(2 * math.pi * frac + math.pi / 2.0)
                    * envelope
                ),
                pivot=pivot,
            )
        )
    return _dedupe_sorted(points)


def _scaled_peak(target_scale: float, peak: float) -> float:
    """Scale a default 1.14-based target by the requested intensity."""
    base_span = PUNCH_IN_INTENSITY - 1.0
    if base_span <= 0.0:
        return 1.0
    factor = (float(target_scale) - 1.0) / base_span
    return max(1.0, 1.0 + (float(peak) - 1.0) * factor)


def _curve_keyframes(
    *,
    duration: int,
    width: int,
    height: int,
    peak: float,
    samples: Sequence[tuple[int, float, float, float, float]],
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> list[dict[str, Any]]:
    if duration <= 1:
        return [_identity_keyframe(0, width=width, height=height, pivot=pivot)]
    if duration == 2:
        return [
            _identity_keyframe(0, width=width, height=height, pivot=pivot),
            _identity_keyframe(1, width=width, height=height, pivot=pivot),
        ]
    last = duration - 1
    points: dict[int, dict[str, Any]] = {
        0: _identity_keyframe(0, width=width, height=height, pivot=pivot),
        last: _identity_keyframe(last, width=width, height=height, pivot=pivot),
    }
    for offset, target_scale, x_shift, y_shift, rotation in samples:
        if offset <= 0 or offset >= last:
            continue
        scale = _scaled_peak(target_scale, peak)
        points[int(offset)] = _rect_keyframe(
            int(offset),
            width=width,
            height=height,
            scale=scale,
            x_shift=float(x_shift),
            y_shift=float(y_shift),
            rotation=float(rotation),
            pivot=pivot,
        )
    return _dedupe_sorted(list(points.values()))


def _drift_pan_keyframes(
    *,
    duration: int,
    width: int,
    height: int,
    fps: int,
    peak: float,
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> list[dict[str, Any]]:
    last = duration - 1
    if last <= 0:
        return [_identity_keyframe(0, width=width, height=height, pivot=pivot)]
    if duration == 2:
        return [
            _identity_keyframe(0, width=width, height=height, pivot=pivot),
            _identity_keyframe(1, width=width, height=height, pivot=pivot),
        ]
    ramp = _ramp_frames(duration, fps, max_sec=0.30)
    offsets = {0, ramp, last - ramp, last}
    for step in range(1, 6):
        candidate = int(round(last * step / 6.0))
        if ramp < candidate < last - ramp:
            offsets.add(candidate)
    scale = _scaled_peak(1.06, peak)
    rect_w = max(2, int(round(width * scale)))
    rect_h = max(2, int(round(height * scale)))
    slack_x = max(0.0, float(rect_w - width))
    slack_y = max(0.0, float(rect_h - height))
    points: list[dict[str, Any]] = []
    for offset in sorted(offsets):
        if offset <= 0 or offset >= last:
            points.append(
                _identity_keyframe(offset, width=width, height=height, pivot=pivot)
            )
            continue
        envelope = _edge_envelope(offset, last=last, ramp=ramp)
        progress = float(offset) / float(last)
        x_shift = (-slack_x / 2.0 + slack_x * progress) * envelope
        y_shift = (-slack_y / 2.0 + slack_y * progress) * envelope
        points.append(
            _rect_keyframe(
                offset,
                width=width,
                height=height,
                scale=1.0 + (scale - 1.0) * envelope,
                x_shift=x_shift,
                y_shift=y_shift,
                pivot=pivot,
            )
        )
    return _dedupe_sorted(points)


def _style_keyframes(
    effect: CameraFxKind,
    *,
    duration: int,
    width: int,
    height: int,
    fps: int,
    peak: float,
    pivot: tuple[float, float] = DEFAULT_CAMERA_FX_PIVOT,
) -> list[dict[str, Any]]:
    if duration <= 1:
        return [_identity_keyframe(0, width=width, height=height, pivot=pivot)]
    last = duration - 1
    samples: list[tuple[int, float, float, float, float]] = []

    def add(
        offset: int,
        target_scale: float,
        *,
        x_shift: float = 0.0,
        y_shift: float = 0.0,
        rotation: float = 0.0,
    ) -> None:
        if 0 < int(offset) < last:
            samples.append(
                (
                    int(offset),
                    float(target_scale),
                    float(x_shift),
                    float(y_shift),
                    float(rotation),
                )
            )

    def add_fraction(
        fraction: float,
        target_scale: float,
        *,
        x_shift: float = 0.0,
        y_shift: float = 0.0,
        rotation: float = 0.0,
    ) -> None:
        add(
            int(round(float(fraction) * last)),
            target_scale,
            x_shift=x_shift,
            y_shift=y_shift,
            rotation=rotation,
        )

    def frames(seconds: float) -> int:
        return max(1, int(round(max(0.0, float(seconds)) * fps)))

    if effect == "zoom_in":
        for fraction in (0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.85):
            progress = fraction / 0.85
            add_fraction(fraction, 1.0 + 0.14 * progress)
        add_fraction(0.925, 1.0 + 0.14 * 0.45)
    elif effect == "zoom_out":
        attack = min(last - 1, frames(0.18))
        add(attack, 1.14)
        span = max(1, last - attack)
        for progress in (0.15, 0.30, 0.45, 0.60, 0.75, 0.88):
            offset = attack + int(round(span * progress))
            add(offset, 1.14 - 0.14 * progress)
    elif effect == "punch_in":
        attack = min(last - 1, frames(0.12))
        exit_start = max(attack, last - min(last - 1, frames(0.15)))
        add(attack, 1.14)
        add(exit_start, 1.14)
        if exit_start < last - 1:
            add(
                (exit_start + last) // 2,
                1.14 - 0.07,
            )
    elif effect == "punch_out":
        attack = min(last - 1, frames(0.12))
        step = max(attack + 1, min(last - 1, int(round(last * 0.50))))
        exit_start = max(step, last - min(last - 1, frames(0.15)))
        add(attack, 1.14)
        add(step, 1.08)
        add(exit_start, 1.08)
        if exit_start < last - 1:
            add((exit_start + last) // 2, 1.04)
    elif effect == "drop_in":
        attack = min(last - 1, frames(0.15))
        settle = min(
            last - 1,
            attack + max(1, frames(0.12)),
        )
        exit_start = max(
            settle,
            last - min(last - 1, frames(0.25)),
        )
        add(attack, 1.14, y_shift=24.0)
        add(settle, 1.10)
        add(exit_start, 1.10)
        if exit_start < last - 1:
            add((exit_start + last) // 2, 1.05)
    elif effect == "drop_out":
        entrance = min(last - 1, frames(0.20))
        add(entrance, 1.14, y_shift=-18.0)
        span = max(1, last - entrance)
        for progress in (0.25, 0.50, 0.75):
            offset = entrance + int(round(span * progress))
            add(
                offset,
                1.14 - 0.14 * progress,
                y_shift=-18.0 * (1.0 - progress),
            )
    elif effect == "drop_in_slow_zoom_out":
        impact = min(last - 1, frames(0.15))
        add(impact, 1.14)
        span = max(1, last - impact)
        for progress in (0.20, 0.40, 0.60, 0.80):
            offset = impact + int(round(span * progress))
            add(offset, 1.14 - 0.14 * progress)
    elif effect == "slow_zoom_in_drop_out":
        ramp_end = max(1, min(last - 1, int(round(last * 0.85))))
        for fraction in (0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80):
            offset = int(round(fraction * last))
            add(offset, 1.0 + 0.14 * (fraction / 0.85))
        add(ramp_end, 1.14)
        if ramp_end < last - 1:
            add((ramp_end + last) // 2, 1.07)
    elif effect == "snap_zoom_in":
        attack = min(last - 1, frames(0.20))
        overshoot = min(last - 1, attack + max(1, frames(0.06)))
        exit_start = max(
            overshoot,
            last - min(last - 1, frames(0.15)),
        )
        add(attack, 1.14)
        add(overshoot, 1.10)
        add(exit_start, 1.10)
        if exit_start < last - 1:
            add((exit_start + last) // 2, 1.05)
    elif effect == "snap_zoom_out":
        attack = min(last - 1, frames(0.10))
        recuo = min(last - 1, attack + max(1, frames(0.25)))
        add(attack, 1.18)
        add(recuo, 1.04)
        if recuo < last - 1:
            add((recuo + last) // 2, 1.02)
    elif effect == "jump_punch_in":
        attack = min(last - 1, frames(0.08))
        exit_start = max(
            attack,
            last - min(last - 1, frames(0.12)),
        )
        add(attack, 1.15)
        add(exit_start, 1.15)
        if exit_start < last - 1:
            add((exit_start + last) // 2, 1.075)
    else:
        raise ValueError("unknown_camera_fx_effect")
    return _curve_keyframes(
        duration=duration,
        width=width,
        height=height,
        peak=peak,
        samples=samples,
        pivot=pivot,
    )


def camera_fx_effect_sequence(
    allowed_effects: Sequence[CameraFxKind],
    count: int,
    *,
    seed: int = 0,
    avoid_first: str | None = None,
) -> list[CameraFxKind]:
    """Return a deterministic non-cyclic effect sequence without repeats.

    Each pass shuffles the full allowed pool with a deterministic RNG and
    rotates/reorders to avoid consecutive duplicates, so long sequences do
    not repeat a fixed 15-effect cyclic order.
    """
    total = max(0, int(count))
    pool = list(dict.fromkeys(str(effect) for effect in allowed_effects if str(effect).strip()))
    if total <= 0 or not pool:
        return []
    rng = random.Random(int(seed))
    result: list[CameraFxKind] = []
    cycle = 0
    while len(result) < total:
        deck = list(pool)
        rng.shuffle(deck)
        if not deck:
            break
        previous = result[-1] if result else avoid_first
        if previous is not None and deck[0] == previous:
            for swap_index in range(1, len(deck)):
                if deck[swap_index] != previous:
                    deck[0], deck[swap_index] = deck[swap_index], deck[0]
                    break
        if len(deck) > 1 and result and deck[0] == result[-1]:
            deck.append(deck.pop(0))
        for effect in deck:
            if result and effect == result[-1]:
                continue
            result.append(effect)  # type: ignore[arg-type]
            if len(result) >= total:
                break
        cycle += 1
        if cycle > total + 4:
            break
    while len(result) < total and pool:
        previous = result[-1] if result else avoid_first
        candidate = next((item for item in pool if item != previous), pool[0])
        result.append(candidate)  # type: ignore[arg-type]
    return result


def _pivot_from_scene_map_or_job(
    scene_map: Any = None,
    job_state: Any = None,
) -> tuple[float, float] | None:
    source = scene_map
    if source is None and job_state is not None:
        if isinstance(job_state, dict):
            raw_values = (
                job_state.get("dominant_speaker_x"),
                job_state.get("dominant_speaker_y"),
            )
        else:
            raw_values = (
                getattr(job_state, "dominant_speaker_x", None),
                getattr(job_state, "dominant_speaker_y", None),
            )
        if raw_values[0] is not None or raw_values[1] is not None:
            return _resolve_camera_fx_pivot(
                anchor=None,
                anchor_cx=raw_values[0],
                anchor_cy=raw_values[1],
            )
        return None
    if source is None:
        return None
    if isinstance(source, dict):
        raw_cx = source.get("dominant_speaker_x")
        raw_cy = source.get("dominant_speaker_y")
    else:
        raw_cx = getattr(source, "dominant_speaker_x", None)
        raw_cy = getattr(source, "dominant_speaker_y", None)
    if raw_cx is None and raw_cy is None:
        return None
    return _resolve_camera_fx_pivot(
        anchor=None,
        anchor_cx=raw_cx,
        anchor_cy=raw_cy,
    )


def build_camera_fx_keyframes(
    effect: CameraFxKind,
    *,
    duration_frames: int,
    width: int,
    height: int,
    intensity: float = PUNCH_IN_INTENSITY,
    fps: int = 30,
    anchor: Any = None,
    face_anchor: Any = None,
    anchor_cx: float | None = None,
    anchor_cy: float | None = None,
    scene_map: Any = None,
    job_state: Any = None,
) -> list[dict[str, Any]]:
    """Build scale keyframes (offsets relative to the fx window start).

    Standalone effects always leave and return to the identity frame
    (``0 0 W H``, rotation 0) with smooth ramps so adjacent clips never
    jump-cut. Zoom/pan motion pivots on the supplied face anchor
    (falling back to ``(0.5, 0.42)``) and is clamped to full canvas
    coverage (zero black bars). Windows are capped at ``5.0 s``.
    """
    fps_value = max(1, int(fps))
    duration = max(
        1,
        min(int(duration_frames), _max_camera_fx_frames(fps_value)),
    )
    peak = max(1.0, float(intensity))
    pivot = _resolve_camera_fx_pivot(
        anchor=anchor,
        face_anchor=face_anchor,
        anchor_cx=anchor_cx,
        anchor_cy=anchor_cy,
    )
    if (
        anchor is None
        and face_anchor is None
        and anchor_cx is None
        and anchor_cy is None
    ):
        fallback_pivot = _pivot_from_scene_map_or_job(scene_map, job_state)
        if fallback_pivot is not None:
            pivot = fallback_pivot
    if effect in {"pan_left", "pan_right"}:
        return _pan_keyframes(
            effect,
            duration=duration,
            width=width,
            height=height,
            fps=fps_value,
            pivot=pivot,
        )
    if effect == "drift_pan":
        return _drift_pan_keyframes(
            duration=duration,
            width=width,
            height=height,
            fps=fps_value,
            peak=peak,
            pivot=pivot,
        )
    if effect == "micro_drift":
        return _micro_drift_keyframes(
            duration=duration,
            width=width,
            height=height,
            fps=fps_value,
            pivot=pivot,
        )
    return _style_keyframes(
        effect,
        duration=duration,
        width=width,
        height=height,
        fps=fps_value,
        peak=peak,
        pivot=pivot,
    )

_fold = fold_text


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(
        word.word for word in sentence.words
    )


def _manifest_windows(
    manifest: StageManifest | None,
) -> list[tuple[float, float]]:
    if manifest is None:
        return []
    windows: list[tuple[float, float]] = []
    for asset in manifest.assets:
        if not asset.approved:
            continue
        windows.append((float(asset.start_sec), float(asset.end_sec)))
    return windows


def _intersects_windows(
    start: float,
    end: float,
    windows: Sequence[tuple[float, float]],
) -> bool:
    return any(
        start < win_end and end > win_start
        for win_start, win_end in windows
    )




def _snap_to_v1_boundaries(
    suggestions: list[CameraFxSuggestion],
    base_timeline: Any,
    *,
    blocked_windows: Sequence[tuple[float, float]] = (),
    duration_sec: float | None = None,
) -> list[CameraFxSuggestion]:
    """Snap fx edges to nearest V1 cut within 0.25 s.

    Each edge snap is rejected individually when it would make
    the interval intersect ``blocked_windows``, exceed
    ``duration_sec``, or shrink below 1.0 s; the original edge
    is kept in that case.
    """
    profile = getattr(base_timeline, "profile", None)
    fps_num = int(getattr(profile, "fps_num", 0) or 0)
    fps_den = int(getattr(profile, "fps_den", 0) or 1)
    if fps_num <= 0 or fps_den <= 0:
        return suggestions
    fps = fps_num / fps_den
    boundaries: set[float] = {0.0}
    for track in getattr(base_timeline, "tracks", []) or []:
        if getattr(track, "kind", "") != "video":
            continue
        for clip in getattr(track, "clips", []) or []:
            start = clip.timeline_in_frame / fps
            boundaries.add(round(float(start), 6))
            boundaries.add(
                round(
                    float(
                        clip.timeline_in_frame
                        + clip.duration_frames
                    )
                    / fps,
                    6,
                )
            )
        break
    if not boundaries:
        return suggestions

    def snap(value: float) -> float:
        nearest = min(boundaries, key=lambda b: abs(b - value))
        return nearest if abs(nearest - value) <= 0.25 else value

    def _snap_ok(start: float, end: float) -> bool:
        if end - start < 1.0:
            return False
        if start < 0.0:
            return False
        if duration_sec is not None and end > float(duration_sec) + 1e-9:
            return False
        return not _intersects_windows(start, end, blocked_windows)

    snapped: list[CameraFxSuggestion] = []
    for suggestion in suggestions:
        orig_start = float(suggestion.start_sec)
        orig_end = float(suggestion.end_sec)
        cand_start = snap(orig_start)
        new_start = (
            cand_start if _snap_ok(cand_start, orig_end) else orig_start
        )
        cand_end = snap(orig_end)
        new_end = (
            cand_end if _snap_ok(new_start, cand_end) else orig_end
        )
        if new_end <= new_start:
            snapped.append(suggestion)
        else:
            snapped.append(
                suggestion.model_copy(
                    update={
                        "start_sec": round(new_start, 6),
                        "end_sec": round(new_end, 6),
                    }
                )
            )
    return snapped

def _word_count(folded: str) -> int:
    return sum(
        1
        for token in folded.split()
        if token.strip(".,;:!?()[]{}'\"")
    )


def suggest_camera_fx(
    transcript: EditedTranscript,
    *,
    broll_manifest: StageManifest | None = None,
    motion_manifest: StageManifest | None = None,
    base_timeline: Any = None,
    max_effects: int | None = None,
    min_gap_sec: float = 35.0,
    mode: str = "semantic",
    allowed_effects: Sequence[CameraFxKind] | None = None,
    occupancy: Any = None,
    allow_cadence_fill: bool = True,
) -> list[CameraFxSuggestion]:
    """Suggest V1 camera effects on semantic emphasis (default).

    Triggers (score >= 2.5): hook opening (< 15 s, snap_zoom_in
    3.5), explicit contrast pivot (jump_punch_in 3.2), metric with
    a real unit (jump_punch_in 3.0), direct question with >= 4 words
    (punch_in 2.8) and final closing/CTA (zoom_out 3.0). Generic
    speech and isolated numbers never trigger. Hybrid/cadence modes
    add periodic fills (~18 s) in free stretches. Windows covered by
    approved B-roll (V2) or motion graphics (V3) are avoided.
    """
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return []
    min_gap_sec = max(MIN_CAMERA_FX_GAP_SEC, float(min_gap_sec))
    if max_effects is None:
        quota = max(3, min(10, int(duration // 75)))
    else:
        quota = int(max_effects)
    if quota <= 0:
        return []
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    if not sentences:
        return []
    blocked_windows = _manifest_windows(broll_manifest) + _manifest_windows(
        motion_manifest
    )
    if occupancy is not None:
        try:
            blocked_windows = blocked_windows + occupancy.intervals(
                tracks=["V2", "V3", "V4", "screen_recording"]
            )
        except Exception:  # noqa: BLE001 - occupancy is best-effort
            pass
    from .models import HYBRID_CAMERA_FX_STYLES

    fill_effects: tuple[CameraFxKind, ...] = (
        tuple(allowed_effects)
        if allowed_effects
        else HYBRID_CAMERA_FX_STYLES
    )

    def usable(start: float, end: float) -> bool:
        end = min(end, duration)
        if end - start < 0.5:
            return False
        return not _intersects_windows(start, end, blocked_windows)

    candidates: list[
        tuple[float, float, CameraFxKind, str, float, list[str], str, str]
    ] = []

    def consider(
        start: float,
        end: float,
        effect: CameraFxKind,
        reason: str,
        score: float,
        signals: list[str],
        spoken_text: str,
        trigger_reason: str,
    ) -> None:
        if not spoken_text.strip():
            return
        start_value = float(start)
        end_value = min(
            float(end),
            start_value + _MAX_CAMERA_FX_WINDOW_SEC,
        )
        if end_value <= start_value:
            return
        candidates.append(
            (
                start_value,
                end_value,
                effect,
                reason,
                score,
                signals,
                spoken_text,
                trigger_reason,
            )
        )

    last_index = len(sentences) - 1
    for index, sentence in enumerate(sentences):
        text = _sentence_text(sentence)
        folded = _fold(text)
        start = float(sentence.edited_start_sec)
        end = float(sentence.edited_end_sec)
        pivot = next(
            (
                phrase
                for phrase in _PIVOT_PHRASES
                if re.search(r"\b" + re.escape(phrase) + r"\b", folded)
            ),
            None,
        )
        if pivot is not None:
            consider(
                start, end, "jump_punch_in", "pivot", 3.2,
                ["pivot"], text, f"semantic_pivot:{pivot}",
            )
            continue
        if _METRIC_UNIT_RE.search(folded):
            consider(
                start, end, "jump_punch_in", "metric", 3.0,
                ["metric"], text, "metric_with_unit",
            )
            continue
        if "?" in text and _word_count(folded) >= 4:
            consider(
                start, end, "punch_in", "question", 2.8,
                ["question"], text, "direct_question",
            )
            continue
        is_closing = index == last_index or any(
            marker in folded for marker in _CLOSING_MARKERS
        )
        if is_closing:
            consider(
                start, end, "zoom_out", "closing", 3.0,
                ["closing"], text, "closing_cta",
            )
            continue
        if start < 15.0:
            consider(
                start, end, "snap_zoom_in", "hook", 3.5,
                ["hook"], text, "hook_opening",
            )

    # Chronological greedy pass: earlier (then higher-score) candidates
    # win; min_gap and V2/V3 coverage prune the rest.
    candidates.sort(key=lambda item: (item[0], -item[4]))
    suggestions: list[CameraFxSuggestion] = []
    last_start: float | None = None
    last_end: float | None = None
    for (
        start,
        end,
        effect,
        reason,
        score,
        signals,
        spoken_text,
        trigger_reason,
    ) in candidates:
        if len(suggestions) >= quota:
            break
        if score < _MIN_SEMANTIC_SCORE:
            continue
        if allowed_effects and effect not in allowed_effects:
            continue
        end = min(end, duration)
        if not usable(start, end):
            continue
        if (
            last_start is not None
            and start - last_start < min_gap_sec - 1e-9
        ):
            continue
        if last_end is not None and start < last_end + min_gap_sec - 1e-9:
            continue
        suggestions.append(
            CameraFxSuggestion(
                start_sec=float(start),
                end_sec=float(end),
                effect=effect,
                reason=reason,
                score=score,
                signals=signals,
                spoken_text=spoken_text,
                trigger_reason=trigger_reason,
            )
        )
        last_start = float(start)
        last_end = float(end)

    suggestions.sort(key=lambda item: item.start_sec)
    selected = suggestions[:quota]
    if (
        allow_cadence_fill
        and mode in ("hybrid", "cadence")
        and len(selected) < quota
    ):
        selected = _cadence_fill(
            transcript,
            selected,
            blocked_windows=blocked_windows,
            allowed_effects=fill_effects,
            quota=quota,
        )
    if base_timeline is not None:
        selected = _snap_to_v1_boundaries(
            selected,
            base_timeline,
            blocked_windows=blocked_windows,
            duration_sec=duration,
        )
    capped: list[CameraFxSuggestion] = []
    for item in selected:
        start = float(item.start_sec)
        end = min(float(item.end_sec), start + _MAX_CAMERA_FX_WINDOW_SEC)
        if end < float(item.end_sec):
            capped.append(item.model_copy(update={"end_sec": round(end, 6)}))
        else:
            capped.append(item)
    return capped


def _sentence_covering(
    sentences: Sequence[EditedSentence],
    at_sec: float,
) -> EditedSentence | None:
    for sentence in sentences:
        if (
            float(sentence.edited_start_sec)
            <= at_sec
            < float(sentence.edited_end_sec)
        ):
            return sentence
    return None


def _cadence_fill(
    transcript: EditedTranscript,
    selected: list[CameraFxSuggestion],
    *,
    blocked_windows: Sequence[tuple[float, float]],
    allowed_effects: Sequence[CameraFxKind],
    quota: int,
) -> list[CameraFxSuggestion]:
    """Fill free stretches every ~18 s without repeating effects.

    Each fill carries the real spoken text of the sentence covering the
    fill start; stretches without speech are skipped (never silent).
    """
    if not allowed_effects:
        return selected
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    duration = float(transcript.edited_duration_sec)
    occupied = sorted(
        [(float(item.start_sec), float(item.end_sec)) for item in selected]
        + [(float(s), float(e)) for s, e in blocked_windows]
    )
    free: list[tuple[float, float]] = []
    cursor = 0.0
    for win_start, win_end in occupied:
        if win_start > cursor:
            free.append((cursor, min(win_start, duration)))
        cursor = max(cursor, win_end)
    if cursor < duration:
        free.append((cursor, duration))
    result = list(selected)
    last_effect = result[-1].effect if result else None
    fill_sequence = camera_fx_effect_sequence(
        allowed_effects,
        quota,
        seed=int(round(float(duration) * 1000.0)),
        avoid_first=last_effect,
    )
    fill_index = 0
    for free_start, free_end in free:
        at = free_start + 18.0
        while len(result) < quota and at + 3.0 <= free_end + 1e-9:
            sentence = _sentence_covering(sentences, at)
            spoken_text = (
                _sentence_text(sentence).strip()
                if sentence is not None
                else ""
            )
            if not spoken_text:
                at += 18.0
                continue
            if fill_index < len(fill_sequence):
                effect = fill_sequence[fill_index]
                fill_index += 1
            else:
                effect = next(
                    (
                        candidate
                        for candidate in allowed_effects
                        if candidate != last_effect
                    ),
                    allowed_effects[0],
                )
            if effect == last_effect and len(allowed_effects) > 1:
                effect = next(
                    candidate
                    for candidate in allowed_effects
                    if candidate != last_effect
                )
                fill_index = max(0, fill_index - 1)
            result.append(
                CameraFxSuggestion(
                    start_sec=round(float(at), 6),
                    end_sec=round(float(at + 3.0), 6),
                    effect=effect,
                    reason="cadence_fill",
                    score=1.0,
                    signals=["cadence"],
                    spoken_text=spoken_text,
                    trigger_reason="cadence_fill_18s",
                )
            )
            last_effect = effect
            at += 18.0
    result.sort(key=lambda item: item.start_sec)
    # Enforce zero consecutive repeats after sorting (semantic picks
    # may sit between fills): reassign fill effects when colliding.
    for index in range(1, len(result)):
        if result[index].effect == result[index - 1].effect:
            replacement = next(
                (
                    candidate
                    for candidate in allowed_effects
                    if candidate != result[index].effect
                ),
                result[index].effect,
            )
            result[index] = result[index].model_copy(
                update={"effect": replacement}
            )
    return result
