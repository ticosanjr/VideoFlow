"""Camera effects on the main ``V1`` track, synced to spoken content."""

from __future__ import annotations

import math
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



def _rect_keyframe(
    frame_offset: int,
    *,
    width: int,
    height: int,
    scale: float,
    x_shift: float = 0.0,
    y_shift: float = 0.0,
    rotation: float = 0.0,
) -> dict[str, Any]:
    rect_w = max(2, int(round(width * scale)))
    rect_h = max(2, int(round(height * scale)))
    return {
        "frame_offset": int(frame_offset),
        "x": int(round((width - rect_w) / 2.0 + x_shift)),
        "y": int(round((height - rect_h) / 2.0 + y_shift)),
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


def build_camera_fx_keyframes(
    effect: CameraFxKind,
    *,
    duration_frames: int,
    width: int,
    height: int,
    intensity: float = PUNCH_IN_INTENSITY,
    fps: int = 30,
) -> list[dict[str, Any]]:
    """Build scale keyframes (offsets relative to the fx window start)."""
    duration = max(1, int(duration_frames))
    last = duration - 1

    def sample(scale_at: Any, count: int = 9) -> list[dict[str, Any]]:
        points: list[dict[str, Any]] = []
        steps = max(2, min(count, duration))
        for step in range(steps):
            offset = (
                last
                if step == steps - 1
                else int(round(step * last / (steps - 1)))
            )
            frac = offset / last if last > 0 else 1.0
            points.append(
                _rect_keyframe(
                    offset,
                    width=width,
                    height=height,
                    scale=float(scale_at(frac)),
                )
            )
        return _dedupe_sorted(points)

    if effect == "zoom_in":
        return sample(lambda frac: 1.0 + (intensity - 1.0) * frac)
    if effect == "zoom_out":
        return sample(lambda frac: intensity - (intensity - 1.0) * frac)
    if effect == "drop_in":
        return _dedupe_sorted(
            [
                _rect_keyframe(0, width=width, height=height, scale=1.0),
                _rect_keyframe(
                    min(1, last), width=width, height=height, scale=intensity
                ),
                _rect_keyframe(last, width=width, height=height, scale=intensity),
            ]
        )
    if effect == "drop_out":
        return _dedupe_sorted(
            [
                _rect_keyframe(0, width=width, height=height, scale=intensity),
                _rect_keyframe(
                    max(0, last - 1),
                    width=width,
                    height=height,
                    scale=intensity,
                ),
                _rect_keyframe(last, width=width, height=height, scale=1.0),
            ]
        )
    if effect == "drop_in_slow_zoom_out":
        if last <= 1:
            return _dedupe_sorted(
                [
                    _rect_keyframe(
                        0, width=width, height=height, scale=1.0
                    ),
                    _rect_keyframe(
                        last, width=width, height=height, scale=intensity
                    ),
                ]
            )
        points = [
            _rect_keyframe(0, width=width, height=height, scale=1.0),
            _rect_keyframe(1, width=width, height=height, scale=intensity),
        ]
        steps = max(2, min(9, last))
        for step in range(steps):
            offset = 1 + int(round(step * (last - 1) / (steps - 1))) if steps > 1 else last
            frac = (offset - 1) / max(1, last - 1)
            points.append(
                _rect_keyframe(
                    offset,
                    width=width,
                    height=height,
                    scale=intensity - (intensity - 1.0) * frac,
                )
            )
        return _dedupe_sorted(points)
    if effect == "slow_zoom_in_drop_out":
        if last <= 1:
            return _dedupe_sorted(
                [
                    _rect_keyframe(
                        0, width=width, height=height, scale=1.0
                    ),
                    _rect_keyframe(
                        last, width=width, height=height, scale=intensity
                    ),
                ]
            )
        points = []
        steps = max(2, min(9, last))
        for step in range(steps):
            offset = int(round(step * (last - 1) / (steps - 1))) if steps > 1 else last - 1
            frac = offset / max(1, last - 1)
            points.append(
                _rect_keyframe(
                    offset,
                    width=width,
                    height=height,
                    scale=1.0 + (intensity - 1.0) * frac,
                )
            )
        points.append(
            _rect_keyframe(last, width=width, height=height, scale=1.0)
        )
        return _dedupe_sorted(points)
    if effect == "punch_in":
        ramp = max(1, min(duration // 3, int(round(duration * 0.12)) or 1))
        return _dedupe_sorted(
            [
                _rect_keyframe(0, width=width, height=height, scale=1.0),
                _rect_keyframe(
                    min(ramp, last), width=width, height=height, scale=intensity
                ),
                _rect_keyframe(
                    max(0, last - ramp),
                    width=width,
                    height=height,
                    scale=intensity,
                ),
                _rect_keyframe(last, width=width, height=height, scale=1.0),
            ]
        )
    if effect == "punch_out":
        ramp = max(1, min(duration // 3, int(round(duration * 0.12)) or 1))
        return _dedupe_sorted(
            [
                _rect_keyframe(0, width=width, height=height, scale=intensity),
                _rect_keyframe(
                    min(ramp, last), width=width, height=height, scale=1.0
                ),
                _rect_keyframe(last, width=width, height=height, scale=1.0),
            ]
        )
    if effect in ("drift_pan", "pan_left", "pan_right"):
        rect_w = max(2, int(round(width * DRIFT_PAN_SCALE)))
        slack = max(0, rect_w - width)
        points = []
        steps = max(2, min(9, duration))
        for step in range(steps):
            offset = (
                last
                if step == steps - 1
                else int(round(step * last / (steps - 1)))
            )
            frac = offset / last if last > 0 else 1.0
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
                    scale=DRIFT_PAN_SCALE,
                    x_shift=shift,
                )
            )
        return _dedupe_sorted(points)
    if effect == "jump_punch_in":
        return _dedupe_sorted(
            [
                _rect_keyframe(
                    0, width=width, height=height, scale=1.15
                ),
                _rect_keyframe(
                    last, width=width, height=height, scale=1.15
                ),
            ]
        )
    if effect == "snap_zoom_in":
        ramp = max(
            1,
            min(
                duration // 3,
                int(round(0.20 * max(1, int(fps)))),
            ),
        )
        return _dedupe_sorted(
            [
                _rect_keyframe(0, width=width, height=height, scale=1.0),
                _rect_keyframe(
                    min(ramp, last),
                    width=width,
                    height=height,
                    scale=1.14,
                ),
                _rect_keyframe(
                    max(0, last - ramp),
                    width=width,
                    height=height,
                    scale=1.14,
                ),
                _rect_keyframe(last, width=width, height=height, scale=1.0),
            ]
        )
    if effect == "snap_zoom_out":
        ramp = max(
            1,
            min(
                duration // 3,
                int(round(0.25 * max(1, int(fps)))),
            ),
        )
        return _dedupe_sorted(
            [
                _rect_keyframe(
                    0, width=width, height=height, scale=1.18
                ),
                _rect_keyframe(
                    min(ramp, last),
                    width=width,
                    height=height,
                    scale=1.0,
                ),
                _rect_keyframe(last, width=width, height=height, scale=1.0),
            ]
        )
    if effect == "micro_drift":
        steps = max(2, min(7, duration))
        points = []
        for step in range(steps):
            offset = (
                last
                if step == steps - 1
                else int(round(step * last / (steps - 1)))
            )
            frac = offset / last if last > 0 else 1.0
            points.append(
                _rect_keyframe(
                    offset,
                    width=width,
                    height=height,
                    scale=1.04,
                    x_shift=12.0 * math.sin(2 * math.pi * frac),
                    y_shift=8.0 * math.sin(4 * math.pi * frac),
                    rotation=0.3 * math.sin(2 * math.pi * frac + math.pi / 2),
                )
            )
        return _dedupe_sorted(points)
    raise ValueError("unknown_camera_fx_effect")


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
        candidates.append(
            (
                float(start),
                float(end),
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
    return selected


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
            effect = next(
                (
                    candidate
                    for candidate in allowed_effects
                    if candidate != last_effect
                ),
                allowed_effects[0],
            )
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
