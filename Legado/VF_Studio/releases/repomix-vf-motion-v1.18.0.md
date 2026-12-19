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
- Only files matching these patterns are included: vf-motion/src/**/*.py, vf-motion/tests/**/*.py, vf-motion/pyproject.toml, vf-motion/README.md, vf-motion/AGENTS.md, vf-motion/*.bat
- Files matching these patterns are excluded: releases/**, TesteRapido/**, .venv/**, **/__pycache__/**
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded

# User Provided Header
# vf-studio — repomix vf-motion v1.18.0 (pacote completo: src + tests + docs)

# Directory Structure
````
vf-motion/
  src/
    vf_motion/
      __init__.py
      camera_fx.py
      cli.py
      mcp_server.py
      models.py
      pipeline.py
      renderer.py
      setup_local.py
      subject_matte.py
      templates.py
  tests/
    test_motion_phase1_templates_and_render.py
    test_motion_phase2_kdenlive_and_mcp.py
  AGENTS.md
  instalar_vf_motion.bat
  preparar_pasta_vf_motion.bat
  pyproject.toml
  README.md
````

# Files

## File: vf-motion/src/vf_motion/__init__.py
````python
"""Web Animation alpha graphics and Kdenlive motion projects."""

__version__ = "1.18.0"
````

## File: vf-motion/src/vf_motion/camera_fx.py
````python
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
    if effect == "drift_pan":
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
            points.append(
                _rect_keyframe(
                    offset,
                    width=width,
                    height=height,
                    scale=DRIFT_PAN_SCALE,
                    x_shift=-slack * frac + slack / 2.0,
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
        if last_start is not None and start - last_start < min_gap_sec:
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
````

## File: vf-motion/src/vf_motion/cli.py
````python
"""Command line interface for vf-motion."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

configure_clean_cli()

from .mcp_server import (  # noqa: E402
    motion_apply_impl,
    motion_apply_review_impl,
    motion_cancel_impl,
    motion_capture_web_scroll_impl,
    motion_health_impl,
    motion_locate_phrase_impl,
    motion_render_graphic_impl,
    motion_render_impl,
    motion_status_impl,
    motion_suggest_camera_fx_impl,
    motion_templates_impl,
)


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _read_json(raw: str) -> Any:
    if not raw:
        return {}
    path = Path(raw).expanduser()
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8-sig"))
    return json.loads(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-motion")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health_parser = subparsers.add_parser("health")
    health_parser.add_argument(
        "--smoke-matte",
        action="store_true",
        help="run a local rembg smoke test (never downloads weights)",
    )
    subparsers.add_parser("templates")

    locate_parser = subparsers.add_parser("locate-phrase")
    locate_parser.add_argument("job_state")
    locate_parser.add_argument("query")
    locate_parser.add_argument("--near-sec", type=float, default=None)
    locate_parser.add_argument("--max-matches", type=int, default=5)

    camera_fx_parser = subparsers.add_parser("suggest-camera-fx")
    camera_fx_parser.add_argument("--job-state", default="")
    camera_fx_parser.add_argument("--video", default="")
    camera_fx_parser.add_argument("--transcript", default="")
    camera_fx_parser.add_argument(
        "--max-effects", type=int, default=0,
        help="0 = cota proporcional automática",
    )
    camera_fx_parser.add_argument("--min-gap", type=float, default=35.0)
    camera_fx_parser.add_argument("--mode", default="")
    camera_fx_parser.add_argument("--allowed-effects", default="")
    camera_fx_parser.add_argument(
        "--allow-cadence-fill",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="allow_cadence_fill",
    )

    graphic_parser = subparsers.add_parser("render-graphic")
    graphic_parser.add_argument("--output-dir", required=True)
    graphic_parser.add_argument("--template", required=True)
    graphic_parser.add_argument("--params", default="{}")
    graphic_parser.add_argument("--duration", type=float, default=3.5)
    graphic_parser.add_argument("--width", type=int, default=1920)
    graphic_parser.add_argument("--height", type=int, default=1080)
    graphic_parser.add_argument("--fps", type=int, default=30)
    graphic_parser.add_argument("--name", default="graphic_01")
    graphic_parser.add_argument("--theme", default="default")
    graphic_parser.add_argument("--theme-path", default="")
    graphic_parser.add_argument("--dock", default="auto")

    scroll_parser = subparsers.add_parser("capture-web-scroll")
    scroll_parser.add_argument("--output-dir", required=True)
    scroll_parser.add_argument("--url", required=True)
    scroll_parser.add_argument("--duration", type=float, default=5.0)
    scroll_parser.add_argument("--width", type=int, default=1280)
    scroll_parser.add_argument("--height", type=int, default=720)
    scroll_parser.add_argument("--fps", type=int, default=30)
    scroll_parser.add_argument(
        "--scroll-speed", type=float, default=120.0, dest="scroll_speed_px_s"
    )
    scroll_parser.add_argument("--name", default="web_scroll_01")

    apply_parser = subparsers.add_parser("apply")
    apply_parser.add_argument("--output-dir", required=True)
    apply_parser.add_argument(
        "--items",
        required=True,
        help="JSON file or literal list of motion placements",
    )
    apply_parser.add_argument("--job-state", default="")
    apply_parser.add_argument("--video", default="")
    apply_parser.add_argument("--transcript", default="")
    apply_parser.add_argument(
        "--review",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="generate_review_html",
    )
    apply_parser.add_argument("--project-name", default="")
    apply_parser.add_argument(
        "--allow-matte-download",
        action="store_true",
        help="allow rembg to download u2net weights on first matte use",
    )
    apply_parser.add_argument(
        "--fallback-matte-error",
        action="store_true",
        help="text_behind keeps only the sign if matte fails/times out",
    )
    apply_parser.add_argument("--background", action="store_true")
    apply_parser.add_argument(
        "--per-item-timeout", type=float, default=120.0
    )
    apply_parser.add_argument(
        "--matte-timeout",
        "--matte-timeout-sec",
        type=float,
        default=None,
        dest="matte_timeout_sec",
        help="matte extraction timeout in seconds (> 0)",
    )

    review_parser = subparsers.add_parser("apply-review")
    review_parser.add_argument("job_state")
    review_parser.add_argument("overrides")
    review_parser.add_argument("output_dir")
    review_parser.add_argument(
        "--no-refresh-downstream",
        action="store_true",
        dest="no_refresh_downstream",
    )

    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("output_dir")

    cancel_parser = subparsers.add_parser("cancel")
    cancel_parser.add_argument("output_dir")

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
        return _print(
            motion_health_impl("", smoke_matte=args.smoke_matte)
        )
    if args.command == "suggest-camera-fx":
        return _print(
            motion_suggest_camera_fx_impl(
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                max_effects=args.max_effects,
                min_gap_sec=args.min_gap,
                mode=args.mode,
                allowed_effects=(
                    [
                        item.strip()
                        for item in args.allowed_effects.split(",")
                        if item.strip()
                    ]
                    or None
                ),
                allow_cadence_fill=args.allow_cadence_fill,
            )
        )
    if args.command == "templates":
        return _print(motion_templates_impl())
    if args.command == "locate-phrase":
        return _print(
            motion_locate_phrase_impl(
                job_state_path=args.job_state,
                query=args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
            )
        )
    if args.command == "render-graphic":
        try:
            params = _read_json(args.params)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use um JSON de parâmetros válido.",
                }
            )
        if not isinstance(params, dict):
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": "params must be a JSON object",
                    "fix_hint": "Use um objeto JSON de parâmetros.",
                }
            )
        return _print(
            motion_render_graphic_impl(
                output_dir=args.output_dir,
                template=args.template,
                params=params,
                duration_sec=args.duration,
                width=args.width,
                height=args.height,
                fps=args.fps,
                name=args.name,
                theme=args.theme,
                theme_path=args.theme_path,
                dock=args.dock,
            )
        )
    if args.command == "capture-web-scroll":
        return _print(
            motion_capture_web_scroll_impl(
                output_dir=args.output_dir,
                url=args.url,
                duration_sec=args.duration,
                width=args.width,
                height=args.height,
                fps=args.fps,
                scroll_speed_px_s=args.scroll_speed_px_s,
                name=args.name,
            )
        )
    if args.command == "apply":
        try:
            items = _read_json(args.items)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use um arquivo JSON com uma lista.",
                }
            )
        if not isinstance(items, list):
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": "items must be a JSON list",
                    "fix_hint": "Use um arquivo JSON com uma lista.",
                }
            )
        return _print(
            motion_apply_impl(
                output_dir=args.output_dir,
                items=items,
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                generate_review_html=args.generate_review_html,
                project_name=args.project_name,
                fallback_on_matte_error=args.fallback_matte_error,
                allow_matte_download=args.allow_matte_download,
                background=args.background,
                per_item_timeout_sec=args.per_item_timeout,
                matte_timeout_sec=args.matte_timeout_sec,
            )
        )
    if args.command == "apply-review":
        return _print(
            motion_apply_review_impl(
                job_state_path=args.job_state,
                overrides_path=args.overrides,
                output_dir=args.output_dir,
                refresh_downstream=not args.no_refresh_downstream,
            )
        )
    if args.command == "status":
        return _print(motion_status_impl(args.output_dir))
    if args.command == "cancel":
        return _print(motion_cancel_impl(args.output_dir))
    if args.command == "render":
        return _print(
            motion_render_impl(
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

## File: vf-motion/src/vf_motion/mcp_server.py
````python
"""FastMCP server for Web Animation motion graphics."""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from vf_core import __version__ as vf_core_version
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    StageManifest,
    read_json_model,
)
from vf_core.env import configure_clean_cli
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from vf_core.mcp_common import load_job_transcript, resolve_job_profile
from vf_core.melt import find_melt
from vf_core.nvenc import probe_nvenc
from vf_core.transcript import locate_phrase, resolve_transcript

from . import __version__
from .camera_fx import suggest_camera_fx
from .models import (
    MotionDockKind,
    MotionGraphicSpec,
    MotionPlacement,
    MotionTemplateKind,
    WebScrollSpec,
)
from .pipeline import (
    apply_motion_project,
    apply_motion_review,
    cancel_motion_job,
    get_motion_job_status,
    render_motion_kdenlive,
)
from .renderer import (
    capture_web_scroll_mp4,
    probe_webm_has_alpha,
    render_html_alpha_webm,
)
from .subject_matte import matte_health_check
from .templates import list_templates, render_template

mcp = FastMCP("vf-motion", version=__version__)

_TEMPLATE_KINDS: tuple[MotionTemplateKind, ...] = tuple(
    str(item["name"]) for item in list_templates()
)  # type: ignore[assignment]

_FIX_HINTS = {
    "missing_motion_input": (
        "Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."
    ),
    "empty_motion_items": "Envie ao menos um item em items.",
    "motion_asset_missing": (
        "Confira local_path: o arquivo precisa existir antes do apply."
    ),
    "motion_out_of_bounds": (
        "Use start_sec/end_sec dentro da duração do BaseTimeline."
    ),
    "unknown_motion_template": (
        "Use um dos 16 templates: kpi_counter, bar_chart, lower_third, "
        "news_card, kinetic_title, callout_box, line_chart, donut_chart, "
        "comparison_table, timeline_steps, quote_card, bullet_checklist, "
        "code_block, terminal_command, architecture_flow, prompt_card."
    ),
    "browser_not_found": (
        "Instale Edge/Chrome local ou defina o browser do sistema."
    ),
    "matte_dependency_missing": (
        "Instale vf-motion[matte] ou use text_behind sem matte."
    ),
    "matte_window_too_long": "Use janelas text_behind de no máximo 8 s.",
    "invalid_matte_timeout_sec": (
        "Use matte_timeout_sec > 0 (em segundos) ou omita para o "
        "orçamento automático."
    ),
    "matte_model_not_cached": (
        "Baixe o modelo u2net_human_seg com allow_matte_download=True "
        "uma vez ou rode text_behind com fallback_on_matte_error=True."
    ),
    "matte_timeout": (
        "O recorte rembg excedeu o prazo; aumente timeout_sec ou use "
        "fallback_on_matte_error=True para manter só o letreiro."
    ),
    "motion_render_timeout": (
        "O render Playwright excedeu o prazo proporcional; aumente "
        "timeout_sec ou reduza duração/fps."
    ),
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
    if isinstance(exc, TimeoutError):
        message = str(exc)
        if "motion_render_timeout" in message:
            return "motion_render_timeout"
        if "matte_model_not_cached" in message:
            return "matte_model_not_cached"
        if "matte_timeout" in message:
            return "matte_timeout"
    if isinstance(exc, CoreMediaError):
        if exc.code in {
            "melt_not_found",
            "output_file_locked",
            "browser_not_found",
        }:
            return exc.code
        return "media_error"
    if isinstance(exc, RuntimeError) and (
        "matte_dependency_missing" in str(exc)
    ):
        return "matte_dependency_missing"
    if isinstance(exc, FileNotFoundError) and (
        "matte_model_not_cached" in str(exc)
    ):
        return "matte_model_not_cached"
    if isinstance(exc, FileNotFoundError):
        message = str(exc)
        for code in (
            "transcript_not_found",
            "motion_asset_missing",
        ):
            if code in message:
                return code
        return "media_error"
    message = str(exc)
    if "invalid_matte_timeout_sec" in message:
        return "invalid_matte_timeout_sec"
    for code in (
        "missing_motion_input",
        "empty_motion_items",
        "motion_asset_missing",
        "motion_out_of_bounds",
        "unknown_motion_template",
        "browser_not_found",
        "matte_dependency_missing",
        "matte_model_not_cached",
        "matte_timeout",
        "motion_render_timeout",
        "matte_window_too_long",
        "invalid_matte_timeout_sec",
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
    signature = inspect.signature(fn)

    @wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            return _tool_error(fn, exc)

    guarded.__signature__ = signature  # type: ignore[attr-defined]
    return guarded


def _frei0r_corners_ok(melt: Path | None) -> bool:
    if melt is None:
        return False
    try:
        completed = subprocess.run(
            [str(melt), "-query", "filters"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "frei0r.c0rners" in (completed.stdout + completed.stderr)


def _health_payload(smoke_matte: bool = False) -> dict[str, Any]:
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
    browser = find_windows_browser()
    matte_report = matte_health_check(smoke_test=smoke_matte)
    return {
        "ok": bool(ffmpeg and ffprobe),
        "version": __version__,
        "vf_core_version": vf_core_version,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "melt_path": str(melt) if melt is not None else None,
        "melt_ok": melt is not None,
        "nvenc": nvenc_payload,
        "browser_path": str(browser) if browser is not None else None,
        "playwright_ok": (
            importlib.util.find_spec("playwright") is not None
        ),
        "matte_ok": bool(matte_report["ok"]),
        "matte_installed": bool(matte_report.get("deps_ok")),
        "frei0r_corners_ok": _frei0r_corners_ok(melt),
        "matte_health": matte_report,
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


@tool_guard
def motion_health_impl(
    work_dir: str = "",
    smoke_matte: bool = False,
) -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, browser, Playwright and matte."""
    return _health_payload(smoke_matte=smoke_matte)


@mcp.tool
def motion_health(
    work_dir: str = "",
    smoke_matte: bool = False,
) -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, browser, Playwright and matte."""
    return motion_health_impl(work_dir, smoke_matte=smoke_matte)


@tool_guard
def motion_templates_impl() -> dict[str, Any]:
    """List the sixteen Web Animation templates and example parameters."""
    templates = list_templates()
    return {"ok": True, "templates": templates, "count": len(templates)}


@mcp.tool
def motion_templates() -> dict[str, Any]:
    """List the sixteen Web Animation templates and example parameters."""
    return motion_templates_impl()


@tool_guard
def motion_locate_phrase_impl(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    transcript = load_job_transcript(job_state_path)
    if transcript is None:
        raise FileNotFoundError("transcript_not_found")
    matches = locate_phrase(
        transcript,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
    )
    return {
        "ok": True,
        "matches": [m.model_dump(mode="json") for m in matches],
        "count": len(matches),
    }


@mcp.tool
def motion_locate_phrase(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    return motion_locate_phrase_impl(
        job_state_path=job_state_path,
        query=query,
        near_sec=near_sec,
        max_matches=max_matches,
    )


@tool_guard
def motion_render_graphic_impl(
    output_dir: str,
    template: str,
    params: dict[str, Any],
    duration_sec: float = 3.5,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    name: str = "graphic_01",
    theme: str = "default",
    theme_path: str = "",
    dock: MotionDockKind = "auto",
) -> dict[str, Any]:
    """Render one transparent WebM graphic asset."""
    if template not in _TEMPLATE_KINDS:
        raise ValueError("unknown_motion_template")
    spec = MotionGraphicSpec(
        template=template,  # type: ignore[arg-type]
        params=dict(params or {}),
        duration_sec=duration_sec,
        width=width,
        height=height,
        fps=fps,
        dock=dock,
    )
    safe_name = (
        re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-_") or "graphic_01"
    )
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{safe_name}.webm"
    html_content = render_template(
        spec.template,
        spec.params,
        width=spec.width,
        height=spec.height,
        duration_sec=spec.duration_sec,
        theme=theme,
        theme_path=theme_path,
        dock=spec.dock,
    )
    probe = render_html_alpha_webm(
        html_content,
        dest,
        width=spec.width,
        height=spec.height,
        fps=spec.fps,
        duration_sec=spec.duration_sec,
    )
    return {
        "ok": True,
        "path": str(dest.resolve()),
        "template": spec.template,
        "duration_sec": probe.duration_sec,
        "width": probe.width,
        "height": probe.height,
        "pix_fmt": probe.pix_fmt,
        "codec": probe.video_codec,
        "has_alpha": probe_webm_has_alpha(dest),
    }


@mcp.tool
def motion_render_graphic(
    output_dir: str,
    template: str,
    params: dict[str, Any],
    duration_sec: float = 3.5,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    name: str = "graphic_01",
    theme: str = "default",
    theme_path: str = "",
    dock: MotionDockKind = "auto",
) -> dict[str, Any]:
    """Render one transparent WebM graphic asset."""
    return motion_render_graphic_impl(
        output_dir=output_dir,
        template=template,
        params=params,
        duration_sec=duration_sec,
        width=width,
        height=height,
        fps=fps,
        name=name,
        theme=theme,
        theme_path=theme_path,
        dock=dock,
    )


@tool_guard
def motion_capture_web_scroll_impl(
    output_dir: str,
    url: str,
    duration_sec: float = 5.0,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    scroll_speed_px_s: float = 120.0,
    name: str = "web_scroll_01",
) -> dict[str, Any]:
    """Capture a scrolling web page to MP4 via local Edge/Chrome."""
    spec = WebScrollSpec(
        url=url,
        width=width,
        height=height,
        fps=fps,
        duration_sec=duration_sec,
        scroll_speed_px_s=scroll_speed_px_s,
    )
    safe_name = (
        re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-_")
        or "web_scroll_01"
    )
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{safe_name}.mp4"
    probe = capture_web_scroll_mp4(
        spec.url,
        dest,
        width=spec.width,
        height=spec.height,
        fps=spec.fps,
        duration_sec=spec.duration_sec,
        scroll_speed_px_s=spec.scroll_speed_px_s,
    )
    return {
        "ok": True,
        "path": str(dest.resolve()),
        "url": spec.url,
        "duration_sec": probe.duration_sec,
        "width": probe.width,
        "height": probe.height,
        "codec": probe.video_codec,
    }


@mcp.tool
def motion_capture_web_scroll(
    output_dir: str,
    url: str,
    duration_sec: float = 5.0,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    scroll_speed_px_s: float = 120.0,
    name: str = "web_scroll_01",
) -> dict[str, Any]:
    """Capture a scrolling web page to MP4 via local Edge/Chrome."""
    return motion_capture_web_scroll_impl(
        output_dir=output_dir,
        url=url,
        duration_sec=duration_sec,
        width=width,
        height=height,
        fps=fps,
        scroll_speed_px_s=scroll_speed_px_s,
        name=name,
    )


def _resolve_from(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _load_transcript_and_manifests(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> tuple[
    EditedTranscript, StageManifest | None, StageManifest | None
]:
    broll_manifest: StageManifest | None = None
    motion_manifest: StageManifest | None = None
    if job_state_path:
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = _resolve_from(job_path.parent, raw)
        if not path.is_file():
            raise FileNotFoundError("transcript_not_found")
        try:
            transcript = read_json_model(path, EditedTranscript)
        except ValueError as exc:
            raise ValueError("invalid_transcript_schema") from exc
        broll_raw = job.manifests.get("broll")
        if broll_raw:
            broll_path = _resolve_from(job_path.parent, broll_raw)
            if broll_path.is_file():
                try:
                    broll_manifest = read_json_model(
                        broll_path, StageManifest
                    )
                except ValueError:
                    broll_manifest = None
        motion_raw = job.manifests.get("motion")
        if motion_raw:
            motion_path = _resolve_from(job_path.parent, motion_raw)
            if motion_path.is_file():
                try:
                    motion_manifest = read_json_model(
                        motion_path, StageManifest
                    )
                except ValueError:
                    motion_manifest = None
        return transcript, broll_manifest, motion_manifest
    if not video_path:
        raise ValueError("missing_motion_input")
    video = Path(video_path).expanduser().resolve()
    transcript, _resolved = resolve_transcript(
        video,
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        work_dir=video.parent,
    )
    return transcript, None, None


@tool_guard
def motion_suggest_camera_fx_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_effects: int = 0,
    min_gap_sec: float = 35.0,
    mode: str = "",
    allowed_effects: list[str] | None = None,
    allow_cadence_fill: bool = True,
) -> dict[str, Any]:
    """Suggest semantic V1 camera effects, avoiding B-roll and WebMs."""
    transcript, broll_manifest, motion_manifest = (
        _load_transcript_and_manifests(
            job_state_path,
            video_path,
            transcript_path,
        )
    )
    base_timeline = None
    if job_state_path:
        try:
            from .pipeline import _load_base_timeline as _load_base

            _job = read_json_model(
                Path(job_state_path).expanduser(), JobState
            )
            base_timeline = _load_base(
                _job, Path(job_state_path).expanduser()
            )
        except Exception:  # noqa: BLE001 - snap is best-effort here
            base_timeline = None
    _profile = resolve_job_profile(job_state_path or None)
    if not _profile.camera_fx_enabled:
        return {"ok": True, "suggestions": [], "count": 0}
    effective_mode = mode or _profile.camera_fx_mode or "semantic"
    effective_allowed = allowed_effects
    if effective_allowed is None and _profile.camera_fx_styles:
        effective_allowed = list(_profile.camera_fx_styles)
    _occupancy = None
    if job_state_path:
        try:
            from vf_core.timeline_occupancy import (
                load_timeline_occupancy,
            )

            _occupancy = load_timeline_occupancy(
                Path(job_state_path).expanduser()
            )
        except Exception:  # noqa: BLE001 - occupancy is best-effort
            _occupancy = None
    suggestions = suggest_camera_fx(
        transcript,
        broll_manifest=broll_manifest,
        motion_manifest=motion_manifest,
        base_timeline=base_timeline,
        occupancy=_occupancy,
        max_effects=max_effects if max_effects > 0 else None,
        min_gap_sec=min_gap_sec,
        mode=effective_mode,
        allowed_effects=effective_allowed,  # type: ignore[arg-type]
        allow_cadence_fill=bool(allow_cadence_fill),
    )
    return {
        "ok": True,
        "suggestions": [
            item.model_dump(mode="json") for item in suggestions
        ],
        "count": len(suggestions),
    }


@mcp.tool
def motion_suggest_camera_fx(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_effects: int = 0,
    min_gap_sec: float = 35.0,
    mode: str = "",
    allowed_effects: list[str] | None = None,
    allow_cadence_fill: bool = True,
) -> dict[str, Any]:
    """Suggest semantic V1 camera effects, avoiding B-roll and WebMs.

    ``max_effects=0`` usa a cota proporcional automática; gatilhos
    somente em ênfases semânticas reais (hook, pivô, métrica com
    unidade, pergunta direta, fechamento). ``mode`` aceita
    ``semantic`` (default do perfil), ``hybrid`` ou ``cadence``;
    ``allowed_effects`` restringe os efeitos emitidos;
    ``allow_cadence_fill=False`` desliga os preenchimentos periódicos.
    """
    return motion_suggest_camera_fx_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_effects=max_effects,
        min_gap_sec=min_gap_sec,
        mode=mode,
        allowed_effects=allowed_effects,
        allow_cadence_fill=allow_cadence_fill,
    )


@tool_guard
def motion_apply_impl(
    output_dir: str,
    items: list[dict[str, Any]],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    fallback_on_matte_error: bool = False,
    allow_matte_download: bool = False,
    background: bool = False,
    per_item_timeout_sec: float = 120.0,
    matte_timeout_sec: float | None = None,
) -> dict[str, Any]:
    """Apply motion items to a cumulative Kdenlive project."""
    result = apply_motion_project(
        output_dir=Path(output_dir),
        items=items or [],
        job_state_path=(
            Path(job_state_path) if job_state_path else None
        ),
        video_path=(
            Path(video_path) if video_path else None
        ),
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        generate_review_html=generate_review_html,
        project_name=project_name,
        fallback_on_matte_error=fallback_on_matte_error,
        allow_matte_download=allow_matte_download,
        background=background,
        per_item_timeout_sec=float(per_item_timeout_sec),
        matte_timeout_sec=matte_timeout_sec,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def motion_apply(
    output_dir: str,
    items: list[MotionPlacement],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    fallback_on_matte_error: bool = False,
    allow_matte_download: bool = False,
    background: bool = False,
    per_item_timeout_sec: float = 120.0,
    matte_timeout_sec: float | None = None,
) -> dict[str, Any]:
    """Apply motion items to a cumulative Kdenlive project.

    Cada item tem ``kind`` (graphic, perspective_25d, text_behind,
    web_scroll, camera_fx), ``start_sec``/``end_sec`` e ``asset_id``
    opcional (auto g01/persp01/tb01). ``graphic`` aceita ``template``
    com ``params`` (ex.: kpi_counter com ``value_to`` float) ou
    ``local_path`` de WebM pré-renderizado com alfa; ``anchor_text``
    sincroniza o início à palavra falada e
    ``enforce_reading_time`` garante o tempo mínimo de leitura.
    ``perspective_25d`` usa ``preset`` tilt_left/tilt_right (ou
    ``corners`` custom) com ``local_path``.
    """
    return motion_apply_impl(
        output_dir=output_dir,
        items=items,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        generate_review_html=generate_review_html,
        project_name=project_name,
        fallback_on_matte_error=fallback_on_matte_error,
        allow_matte_download=allow_matte_download,
        background=background,
        per_item_timeout_sec=per_item_timeout_sec,
        matte_timeout_sec=matte_timeout_sec,
    )


@tool_guard
def motion_status_impl(output_dir: str) -> dict[str, Any]:
    """Report a motion apply job (running or persisted result)."""
    return get_motion_job_status(Path(output_dir))


@mcp.tool
def motion_status(output_dir: str) -> dict[str, Any]:
    """Report a motion apply job (running or persisted result)."""
    return motion_status_impl(output_dir)


@tool_guard
def motion_cancel_impl(output_dir: str) -> dict[str, Any]:
    """Cancel a running motion apply job in this output directory."""
    return cancel_motion_job(Path(output_dir))


@tool_guard
def motion_apply_review_impl(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply reviewed motion placements and refresh downstream."""
    return apply_motion_review(
        job_state_path,
        overrides_path,
        output_dir,
        refresh_downstream=refresh_downstream,
    )


@mcp.tool
def motion_apply_review(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply reviewed motion placements and refresh downstream."""
    return motion_apply_review_impl(
        job_state_path=job_state_path,
        overrides_path=overrides_path,
        output_dir=output_dir,
        refresh_downstream=refresh_downstream,
    )


@mcp.tool
def motion_cancel(output_dir: str) -> dict[str, Any]:
    """Cancel a running motion apply job in this output directory."""
    return motion_cancel_impl(output_dir)


@tool_guard
def motion_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a motion .kdenlive to MP4 explicitly via melt."""
    result = render_motion_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def motion_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a motion .kdenlive to MP4 explicitly via melt."""
    return motion_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-motion-mcp")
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

## File: vf-motion/src/vf_motion/models.py
````python
"""Pydantic contracts for vf-motion."""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)
from vf_core.kdenlive import KdenliveCornersSpec

MotionTemplateKind = Literal[
    "kpi_counter",
    "bar_chart",
    "lower_third",
    "news_card",
    "kinetic_title",
    "callout_box",
    "line_chart",
    "donut_chart",
    "comparison_table",
    "timeline_steps",
    "quote_card",
    "bullet_checklist",
    "code_block",
    "terminal_command",
    "architecture_flow",
    "prompt_card",
]
TemplateKind = MotionTemplateKind
_TEMPLATE_KIND_NAMES: frozenset[str] = frozenset(
    get_args(MotionTemplateKind)
)
MotionDockKind = Literal[
    "auto",
    "right",
    "left",
    "bottom",
    "top_right",
    "top_left",
    "center",
]
ScreenZone = Literal[
    "bottom",
    "top",
    "left",
    "right",
    "center",
    "fullscreen",
]
MotionPlacementKind = Literal[
    "graphic",
    "perspective_25d",
    "text_behind",
    "web_scroll",
    "camera_fx",
]
CameraFxKind = Literal[
    "zoom_in",
    "zoom_out",
    "punch_in",
    "punch_out",
    "drift_pan",
    "jump_punch_in",
    "snap_zoom_in",
    "snap_zoom_out",
    "micro_drift",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out",
]

CameraFxMode = Literal["semantic", "hybrid", "cadence"]

HYBRID_CAMERA_FX_STYLES: tuple[CameraFxKind, ...] = (
    "zoom_in",
    "zoom_out",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out",
)
PerspectivePreset = Literal["tilt_left", "tilt_right", "custom"]


def _require_param(params: dict[str, Any], key: str, template: str) -> Any:
    value = params.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"missing_template_param:{template}:{key}")
    return value


def _validate_template_params(
    template: str,
    params: dict[str, Any],
) -> None:
    if template == "kpi_counter":
        value_to = _require_param(params, "value_to", template)
        if isinstance(value_to, bool) or not isinstance(
            value_to, (int, float)
        ):
            raise ValueError("invalid_template_param:kpi_counter:value_to")
    elif template == "bar_chart":
        bars = _require_param(params, "bars", template)
        if not isinstance(bars, list) or not bars:
            raise ValueError("invalid_template_param:bar_chart:bars")
        for bar in bars:
            if not isinstance(bar, dict) or "label" not in bar or (
                "value" not in bar
            ):
                raise ValueError("invalid_template_param:bar_chart:bars")
            value = bar.get("value")
            if isinstance(value, bool) or not isinstance(
                value, (int, float)
            ):
                raise ValueError("invalid_template_param:bar_chart:bars")
    elif template == "lower_third":
        _require_param(params, "name", template)
    elif template == "news_card":
        _require_param(params, "headline", template)
    elif template == "kinetic_title":
        _require_param(params, "title", template)
    elif template == "callout_box":
        _require_param(params, "text", template)
    elif template == "line_chart":
        _require_param(params, "title", template)
        points = params.get("points")
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError("line_chart_requires_two_points")
    elif template == "donut_chart":
        _require_param(params, "title", template)
        slices = params.get("slices")
        if not isinstance(slices, list) or len(slices) < 2:
            raise ValueError("invalid_template_param:donut_chart:slices")
        total = 0.0
        for item in slices:
            if isinstance(item, dict):
                try:
                    total += float(item.get("value") or 0.0)
                except (TypeError, ValueError):
                    continue
        if total <= 0:
            raise ValueError("donut_chart_positive_values_required")
    elif template == "comparison_table":
        _require_param(params, "title", template)
        _require_param(params, "left_header", template)
        _require_param(params, "right_header", template)
        rows = _require_param(params, "rows", template)
        if not isinstance(rows, list):
            raise ValueError(
                "invalid_template_param:comparison_table:rows"
            )
    elif template == "timeline_steps":
        _require_param(params, "heading", template)
        steps = params.get("steps")
        if not isinstance(steps, list) or not (2 <= len(steps) <= 5):
            raise ValueError(
                "invalid_template_param:timeline_steps:steps"
            )
    elif template == "quote_card":
        _require_param(params, "quote", template)
        _require_param(params, "author", template)
    elif template == "bullet_checklist":
        _require_param(params, "title", template)
        items = _require_param(params, "items", template)
        if not isinstance(items, list) or not items:
            raise ValueError(
                "invalid_template_param:bullet_checklist:items"
            )
    elif template == "code_block":
        lines = params.get("lines")
        code = params.get("code")
        has_lines = (
            isinstance(lines, list)
            and bool(lines)
            and all(isinstance(line, str) for line in lines)
        )
        has_code = isinstance(code, str) and bool(code.strip())
        if not (has_lines or has_code):
            raise ValueError("invalid_template_param:code_block:lines")
    elif template == "terminal_command":
        _require_param(params, "command", template)
    elif template == "architecture_flow":
        nodes = params.get("nodes")
        if (
            not isinstance(nodes, list)
            or not (2 <= len(nodes) <= 5)
            or any(
                not isinstance(node, dict) or "label" not in node
                for node in nodes
            )
        ):
            raise ValueError(
                "invalid_template_param:architecture_flow:nodes"
            )
    elif template == "prompt_card":
        if not (
            str(params.get("prompt") or "").strip()
            or str(params.get("text") or "").strip()
        ):
            raise ValueError("missing_template_param:prompt_card:prompt")


class MotionGraphicSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dock: MotionDockKind = "auto"
    template: MotionTemplateKind
    params: dict[str, Any] = Field(default_factory=dict)
    duration_sec: float = Field(default=3.5, gt=0.0, le=60.0)
    width: int = Field(default=1920, gt=0)
    height: int = Field(default=1080, gt=0)
    fps: int = Field(default=30, gt=0)

    @model_validator(mode="after")
    def _check_params(self) -> MotionGraphicSpec:
        _validate_template_params(self.template, self.params)
        return self


class WebScrollSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1)
    width: int = Field(default=1280, gt=0)
    height: int = Field(default=720, gt=0)
    fps: int = Field(default=30, gt=0)
    duration_sec: float = Field(default=5.0, gt=0.0, le=120.0)
    scroll_speed_px_s: float = Field(default=120.0, ge=0.0)

    @model_validator(mode="after")
    def _check_url(self) -> WebScrollSpec:
        if not self.url.lower().startswith(("http://", "https://")):
            raise ValueError("invalid_web_scroll_url")
        return self


class TextBehindSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    text: str = Field(min_length=1)
    subtitle: str = ""
    accent_color: str = "#FFD60A"

    @model_validator(mode="after")
    def _check_bounds(self) -> TextBehindSpec:
        if self.end_sec <= self.start_sec:
            raise ValueError("text_behind_invalid_bounds")
        if self.end_sec - self.start_sec > 8.0:
            raise ValueError("matte_window_too_long")
        return self


class Perspective25DSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: PerspectivePreset = "tilt_left"
    corners: KdenliveCornersSpec | None = None
    feather: float = Field(default=0.1, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_preset(self) -> Perspective25DSpec:
        if self.preset == "custom" and self.corners is None:
            raise ValueError("missing_custom_corners")
        return self


class CameraFxSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    effect: CameraFxKind
    reason: str = ""
    score: float = 0.0
    signals: list[str] = Field(default_factory=list)
    spoken_text: str = ""
    trigger_reason: str = ""

    @model_validator(mode="after")
    def _check_bounds(self) -> CameraFxSuggestion:
        if self.end_sec <= self.start_sec:
            raise ValueError("camera_fx_invalid_bounds")
        return self


class MotionPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(
        default="", pattern=r"^[a-zA-Z0-9_-]{0,64}$"
    )
    kind: MotionPlacementKind
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    local_path: str = ""
    anchor_text: str = ""
    enforce_reading_time: bool = True
    allow_broll_overlap: bool = False
    template: MotionTemplateKind | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    duration_sec: float | None = Field(default=None, gt=0.0)
    preset: str = ""
    corners: KdenliveCornersSpec | None = None
    text: str = ""
    subtitle: str = ""
    accent_color: str = "#FFD60A"
    source_start_sec: float = Field(default=0.0, ge=0.0)
    url: str = ""
    scroll_speed_px_s: float = Field(default=120.0, ge=0.0)
    effect: CameraFxKind | None = None
    theme: str = "default"
    theme_path: str = ""
    fallback_on_matte_error: bool = False
    allow_matte_download: bool = False
    screen_zone: ScreenZone | None = None
    dock: MotionDockKind = "auto"
    polish: bool = True
    approved: bool = True
    title: str = ""
    provider: str = "local"
    creator: str = ""
    license: str = "local_curated"
    license_version: str = ""
    source_url: str = ""

    @model_validator(mode="before")
    @classmethod
    def _coerce_template_kind(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        raw_kind = data.get("kind")
        if (
            not isinstance(raw_kind, str)
            or raw_kind not in _TEMPLATE_KIND_NAMES
        ):
            return data
        template = data.get("template")
        if template not in (None, ""):
            # Explicit template conflict: keep both fields untouched so
            # the strict kind literal rejects the payload fail-closed.
            return data
        coerced = dict(data)
        coerced["kind"] = "graphic"
        coerced["template"] = raw_kind
        return coerced

    @model_validator(mode="after")
    def _check_placement(self) -> MotionPlacement:
        if self.duration_sec is not None and not self.end_sec:
            object.__setattr__(
                self,
                "end_sec",
                round(
                    float(self.start_sec + self.duration_sec), 6
                ),
            )
        anchor_derived = (
            not self.end_sec
            and not self.start_sec
            and bool(self.anchor_text.strip())
        )
        if not anchor_derived and self.end_sec <= self.start_sec:
            raise ValueError(
                "placement_invalid_bounds: provide end_sec > "
                "start_sec or duration_sec > 0 "
                f"(got start_sec={self.start_sec}, "
                f"end_sec={self.end_sec}, "
                f"duration_sec={self.duration_sec})"
            )
        if self.kind == "graphic":
            is_webm = self.local_path.casefold().endswith(".webm")
            if self.template is None:
                if not is_webm:
                    raise ValueError("missing_motion_template")
            else:
                _validate_template_params(self.template, self.params)
        if self.kind == "perspective_25d":
            if not self.preset and self.corners is None:
                raise ValueError("missing_perspective_preset")
        if self.kind == "text_behind":
            if not self.text.strip():
                raise ValueError("missing_text_behind_text")
            if self.end_sec - self.start_sec > 8.0:
                raise ValueError("matte_window_too_long")
        if self.kind == "web_scroll":
            if not self.url.lower().startswith(("http://", "https://")):
                raise ValueError("invalid_web_scroll_url")
        if self.kind == "camera_fx" and self.effect is None:
            raise ValueError("missing_camera_fx_effect")
        return self


class MotionApplyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_dir: str = ""
    kdenlive_path: str = ""
    manifest_path: str = ""
    review_html_path: str = ""
    job_state_path: str = ""
    placement_count: int = Field(default=0, ge=0)
    approved_count: int = Field(default=0, ge=0)
    result_json_path: str = ""
    warnings: list[str] = Field(default_factory=list)
    status: Literal["running", "completed", "partial", "failed"] = (
        "completed"
    )
    items_status: list[dict[str, Any]] = Field(default_factory=list)
    items_total: int = Field(default=0, ge=0)
    items_completed: int = Field(default=0, ge=0)
    eta_sec: float | None = None
    caption_collisions_avoided: int = 0
    matte_progress: dict[str, Any] = Field(default_factory=dict)
````

## File: vf-motion/src/vf_motion/pipeline.py
````python
"""Kdenlive-first motion pipeline: graphics, 2.5D and text-behind."""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError
from pydantic import ValidationError
from vf_core.contracts import (
    AssetEntry,
    EditedTranscript,
    JobState,
    ReviewItem,
    StageManifest,
    read_json_model,
    validate_source_url,
    write_json_atomic,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
    map_edited_window_to_source,
    upsert_stage_manifest,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_media,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import KdenliveProfile
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.progress import TaskProgress
from vf_core.review import build_review_html
from vf_core.scene_map import SceneMap, load_scene_map
from vf_core.themes import load_brand_theme
from vf_core.timeline_occupancy import load_timeline_occupancy
from vf_core.transcript import locate_phrase, resolve_transcript
from vf_core.workspace import (
    catalog_search_dirs,
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    refresh_downstream_stages,
    resolve_or_copy_job_state,
    resolve_project_root,
    resolve_target_kdenlive_path,
    write_text_atomic,
)

from .camera_fx import build_camera_fx_keyframes
from .models import (
    MotionApplyResult,
    MotionGraphicSpec,
    MotionPlacement,
)
from .renderer import (
    HtmlBatchRenderJob,
    MotionBrowserSession,
    capture_web_scroll_mp4,
    perspective_preset_corners,
    render_html_alpha_webm,
    render_html_alpha_webm_batch,
    render_html_alpha_webm_isolated,
)
from .subject_matte import (
    SegmentFrameFn,
    detect_face_band_y,
    matte_model_cached,
    render_foreground_alpha_webm_from_segments,
)
from .templates import (
    compute_min_readable_duration,
    render_template,
    resolve_screen_zone,
)

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v"}
_MATTE_FAILURE_CODES = (
    "matte_model_not_cached",
    "matte_timeout",
    "matte_dependency_missing",
)


def _matte_failure_code(exc: BaseException) -> str:
    message = str(exc)
    for code in _MATTE_FAILURE_CODES:
        if code in message:
            return code
    return ""


def _validate_matte_timeout_sec(
    value: float | None,
) -> float | None:
    if value is None:
        return None
    timeout = float(value)
    if timeout <= 0 or timeout != timeout:
        raise ValueError("invalid_matte_timeout_sec")
    return timeout


def _clean_source_url(value: str) -> str:
    try:
        return validate_source_url(value)
    except ValueError:
        return ""


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _frame_at(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(seconds * profile.fps_num / profile.fps_den)),
    )


def _unique_id(raw: str, used: set[str]) -> str:
    candidate = raw
    index = 2
    while candidate in used:
        candidate = f"{raw}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _prepare_job_copy(job_path: Path, output_dir: Path) -> Path:
    return resolve_or_copy_job_state(job_path, output_dir)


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


def _standalone_job(
    output_dir: Path,
    video_path: Path,
    transcript_path: Path | None,
) -> tuple[JobState, Path, EditedTranscript]:
    base = base_timeline_from_video(video_path)
    base_path = output_dir / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript, resolved = resolve_transcript(
        video_path,
        transcript_path=transcript_path,
        work_dir=output_dir / "work",
    )
    job = JobState(
        job_id=output_dir.name or "motion",
        project_dir=str(output_dir),
        source_video=str(video_path.expanduser().resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(resolved),
        completed_stages=[],
        manifests={},
    )
    job_path = output_dir / "job_state.json"
    write_json_atomic(job_path, job)
    return job, job_path, transcript


def _resolve_local(raw: str, output: Path) -> Path:
    local = Path(raw).expanduser()
    if not local.is_absolute():
        local = output / local
    if not local.is_file():
        raise FileNotFoundError("motion_asset_missing")
    return local.resolve()


def _image_size(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as image:
            image.load()
            return image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid_image_asset") from exc


def _render_graphic(
    *,
    template: str,
    params: dict[str, Any],
    duration_sec: float,
    dest: Path,
    profile: KdenliveProfile,
    theme: str = "default",
    theme_path: str = "",
    browser: Any = None,
    bottom_safe_px: int = 72,
    dock: str = "auto",
) -> tuple[Path, Any]:
    spec = MotionGraphicSpec(
        template=template,  # type: ignore[arg-type]
        params=dict(params),
        duration_sec=duration_sec,
        width=profile.width,
        height=profile.height,
        fps=profile.fps_num,
    )
    html_content = render_template(
        spec.template,
        spec.params,
        width=spec.width,
        height=spec.height,
        duration_sec=spec.duration_sec,
        theme=theme,
        theme_path=theme_path,
        bottom_safe_px=int(bottom_safe_px),
        dock=dock,
    )
    try:
        return render_html_alpha_webm_isolated(
            html_content,
            dest,
            width=spec.width,
            height=spec.height,
            fps=spec.fps,
            duration_sec=spec.duration_sec,
        )
    except (TimeoutError, CoreMediaError):
        return render_html_alpha_webm(
            html_content,
            dest,
            width=spec.width,
            height=spec.height,
            fps=spec.fps,
            duration_sec=spec.duration_sec,
            browser=browser,
        )


_DOCK_SCREEN_ZONES: dict[str, str] = {
    "bottom": "bottom",
    "left": "left",
    "right": "right",
    "top": "top",
    "top_left": "top",
    "top_right": "top",
    "center": "center",
}


def _effective_screen_zone(
    placement: MotionPlacement,
    resolved_dock: str = "",
) -> str:
    if placement.screen_zone:
        return str(placement.screen_zone)
    dock_zone = _DOCK_SCREEN_ZONES.get(str(resolved_dock or ""))
    if dock_zone is not None:
        return dock_zone
    if placement.kind == "graphic":
        return resolve_screen_zone(
            placement.template or "", placement.params
        )
    if placement.kind == "web_scroll":
        return "fullscreen"
    return "center"


def _caption_windows(
    job: JobState,
    job_path: Path,
    output: Path,
) -> list[tuple[float, float]]:
    """Active caption windows from captions_plan.json (best-effort)."""
    project_root = resolve_project_root(job_path)
    search_dirs = [
        output / "_dados" / "legendas",
        project_root / "_dados" / "legendas",
        output,
        job_path.parent,
        project_root,
        _resolve_path(job_path.parent, job.project_dir or "."),
    ]
    raw_manifest = (job.manifests or {}).get("captions")
    if raw_manifest:
        search_dirs.append(
            _resolve_path(
                job_path.parent, str(raw_manifest)
            ).parent
        )
    candidates: list[Path] = []
    _seen_candidates: set[str] = set()
    for _dir in search_dirs:
        for _name in ("captions_plan.json", "caption_plan.json"):
            _candidate = _dir / _name
            _key = str(_candidate)
            if _key in _seen_candidates:
                continue
            _seen_candidates.add(_key)
            candidates.append(_candidate)
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(
                candidate.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        windows: list[tuple[float, float]] = []
        for key in ("chunks", "selected_moments"):
            items = payload.get(key)
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                try:
                    start = float(item.get("start_sec") or 0.0)
                    end = float(item.get("end_sec") or 0.0)
                except (TypeError, ValueError):
                    continue
                if end > start:
                    windows.append((start, end))
        if windows:
            return windows
    return []


def _opacity_ramp_keyframes(
    duration_frames: int,
    profile: KdenliveProfile,
) -> list[dict[str, Any]]:
    """Soft 0.25 s fade-in/out opacity ramp for polished clips."""
    fps = profile.fps_num / max(1, profile.fps_den)
    total = max(1, int(duration_frames))
    fade = min(
        max(1, int(round(0.25 * fps))),
        max(1, (total - 1) // 2),
    )

    def kf(offset: int, opacity: float) -> dict[str, Any]:
        return {
            "frame_offset": int(offset),
            "x": 0,
            "y": 0,
            "width": int(profile.width),
            "height": int(profile.height),
            "opacity": float(opacity),
            "rotation": 0.0,
        }

    by_offset: dict[int, dict[str, Any]] = {}
    for entry in (
        kf(0, 0.0),
        kf(fade, 1.0),
        kf(max(fade, total - 1 - fade), 1.0),
        kf(total - 1, 0.0),
    ):
        by_offset[int(entry["frame_offset"])] = entry
    return [by_offset[key] for key in sorted(by_offset)]


def _polish_perspective_image(
    source: Path,
    dest: Path,
    *,
    accent_hex: str,
) -> Path:
    """Rounded-corner framed card with soft shadow on transparency."""
    from PIL import ImageDraw, ImageFilter

    with Image.open(source) as image:
        rgba = image.convert("RGBA")
        width, height = rgba.size
        radius = max(8, int(min(width, height) * 0.04))
        mask = Image.new("L", (width, height), 0)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle(
            [0, 0, width - 1, height - 1], radius=radius, fill=255
        )
        rounded = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        rounded.paste(rgba, (0, 0), mask)
        accent = (
            int(accent_hex[1:3], 16),
            int(accent_hex[3:5], 16),
            int(accent_hex[5:7], 16),
            255,
        ) if accent_hex.startswith("#") and len(accent_hex) == 7 else (
            255, 214, 10, 255,
        )
        border_w = max(3, int(min(width, height) * 0.008))
        border_draw = ImageDraw.Draw(rounded)
        border_draw.rounded_rectangle(
            [
                border_w // 2,
                border_w // 2,
                width - 1 - border_w // 2,
                height - 1 - border_w // 2,
            ],
            radius=radius,
            outline=accent,
            width=border_w,
        )
        pad = max(12, int(min(width, height) * 0.03))
        shadow_alpha = mask.point(lambda value: int(value * 0.45))
        shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        shadow.paste(
            Image.new("RGBA", (width, height), (0, 0, 0, 110)),
            (0, 0),
            shadow_alpha,
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(8))
        canvas = Image.new(
            "RGBA", (width + 2 * pad, height + 2 * pad), (0, 0, 0, 0)
        )
        canvas.paste(shadow, (pad + 10, pad + 14), shadow)
        canvas.paste(rounded, (pad, pad), rounded)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, format="PNG")
    return dest

def _webm_cache_digest(
    placement: MotionPlacement,
    *,
    duration_sec: float,
    bottom_safe_px: int,
    profile: KdenliveProfile,
    dock: str | None = None,
) -> str:
    """Short SHA-256 digest of everything determining the render."""
    theme = load_brand_theme(
        placement.theme or "default",
        theme_path=placement.theme_path or None,
    )
    payload = {
        "template": placement.template,
        "params": json.dumps(
            placement.params,
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        ),
        "duration_sec": round(float(duration_sec), 3),
        "theme": theme.model_dump(mode="json"),
        "dock": dock or getattr(placement, "dock", "auto"),
        "bottom_safe_px": int(bottom_safe_px),
        "width": int(profile.width),
        "height": int(profile.height),
        "fps_num": int(profile.fps_num),
        "fps_den": int(profile.fps_den),
    }
    raw = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, default=str
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _webm_cache_hit(
    assets_dir: Path,
    uid: str,
    digest: str,
) -> bool:
    dest = assets_dir / f"{uid}.webm"
    hash_path = assets_dir / f".{uid}.hash"
    if not dest.is_file() or not hash_path.is_file():
        return False
    try:
        if hash_path.read_text(encoding="utf-8").strip() != digest:
            return False
    except OSError:
        return False
    return probe_webm_has_alpha(dest)


def _html_render_jobs(
    resolved: Sequence[tuple[MotionPlacement, Path | None]],
    uids: Sequence[str],
    assets_dir: Path,
    bottom_safe_by_index: dict[int, int] | None = None,
    cached_indices: frozenset[int] = frozenset(),
    dock_by_index: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    """Independent HTML renders (graphic + text_behind signs)."""
    jobs: list[dict[str, Any]] = []
    for index, ((placement, _local), uid) in enumerate(
        zip(resolved, uids, strict=True)
    ):
        window = float(placement.end_sec - placement.start_sec)
        if placement.kind == "graphic":
            if _local is not None or index in cached_indices:
                continue
            assert placement.template is not None
            jobs.append(
                {
                    "index": index,
                    "template": placement.template,
                    "params": dict(placement.params),
                    "duration_sec": (
                        float(placement.duration_sec)
                        if (placement.duration_sec or 0) > 0
                        else window
                    ),
                    "dest": assets_dir / f"{uid}.webm",
                    "theme": placement.theme,
                    "theme_path": placement.theme_path,
                    "bottom_safe_px": (bottom_safe_by_index or {}).get(
                        index, 72
                    ),
                    "dock": (dock_by_index or {}).get(index, "auto"),
                }
            )
        elif placement.kind == "text_behind":
            jobs.append(
                {
                    "index": index,
                    "template": "kinetic_title",
                    "params": {
                        "title": placement.text,
                        "subtitle": placement.subtitle,
                        "accent_color": placement.accent_color,
                    },
                    "duration_sec": window,
                    "dest": assets_dir / f"{uid}_sign.webm",
                    "theme": placement.theme,
                    "theme_path": placement.theme_path,
                    "bottom_safe_px": (bottom_safe_by_index or {}).get(
                        index, 72
                    ),
                }
            )
    return jobs

def _video_entry_meta(
    probe: Any,
    profile: KdenliveProfile,
) -> dict[str, Any]:
    frames = probe.total_frames or max(
        1,
        int(round(float(probe.duration_sec) * profile.fps_num / profile.fps_den)),
    )
    return {
        "asset_duration_frames": int(frames),
        "width": int(probe.width),
        "height": int(probe.height),
        "fps_num": int(probe.fps_num or profile.fps_num),
        "fps_den": int(probe.fps_den or profile.fps_den),
        "sample_rate": int(probe.sample_rate or 48000),
        "channels": int(probe.channels or 0),
        "video_index": max(0, int(probe.video_stream_index)),
        "audio_index": (
            max(0, int(probe.audio_stream_index))
            if probe.has_audio
            else -1
        ),
        "file_size": int(probe.file_size),
    }


def _aspect_diverges(
    source_width: int,
    source_height: int,
    profile: KdenliveProfile,
) -> bool:
    if source_width <= 0 or source_height <= 0 or profile.height <= 0:
        return False
    src_ar = source_width / source_height
    canvas_ar = profile.width / profile.height
    return abs(src_ar / canvas_ar - 1.0) > 0.22


def _prepare_blur_bg_image(
    source: Path,
    dest: Path,
    profile: KdenliveProfile,
) -> Path:
    target_size = (int(profile.width), int(profile.height))
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}.png")
    try:
        with Image.open(source) as image:
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            background = ImageOps.fit(
                rgb, target_size, method=Image.LANCZOS
            )
            background = background.filter(ImageFilter.GaussianBlur(24))
            background = ImageEnhance.Brightness(background).enhance(0.65)
            foreground = ImageOps.contain(
                rgb, target_size, method=Image.LANCZOS
            )
            canvas = background.copy()
            offset = (
                (target_size[0] - foreground.width) // 2,
                (target_size[1] - foreground.height) // 2,
            )
            canvas.paste(foreground, offset)
        canvas.save(temporary, format="PNG")
        temporary.replace(dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _prepare_blur_bg_video(
    source: Path,
    dest: Path,
    *,
    profile: KdenliveProfile,
    probe: Any,
    start_sec: float,
    duration_sec: float,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}")
    width = int(profile.width)
    height = int(profile.height)
    graph = (
        "[0:v]split=2[a][b];"
        f"[a]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},gblur=sigma=20,"
        "eq=brightness=-0.3[bg];"
        f"[b]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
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
        str(temporary),
    ]
    try:
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="motion_perspective_blur_bg",
        )
        temporary.replace(dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _load_broll_catalogs(
    bases: list[Path],
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Index ``broll_catalog.json`` entries by resolved local path."""
    by_path: dict[str, dict[str, Any]] = {}
    loaded_any = False
    seen: set[str] = set()
    for base_path in catalog_search_dirs(bases):
        if str(base_path) in seen:
            continue
        seen.add(str(base_path))
        catalog_path = base_path / "broll_catalog.json"
        if not catalog_path.is_file():
            continue
        try:
            payload = json.loads(
                catalog_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        loaded_any = True
        for entry in payload.values():
            if not isinstance(entry, dict):
                continue
            local = str(entry.get("local_path") or "")
            if not local:
                continue
            local_path = Path(local).expanduser()
            if not local_path.is_absolute():
                local_path = base_path / local_path
            by_path.setdefault(str(local_path.resolve()), entry)
    return by_path, loaded_any


_ASSET_ID_PREFIXES: dict[str, str] = {
    "graphic": "g",
    "perspective_25d": "persp",
    "text_behind": "tb",
    "web_scroll": "ws",
    "camera_fx": "fx",
}
_V3_KINDS = {"graphic", "perspective_25d", "web_scroll", "text_behind"}



_OVERLAY_KINDS = {"graphic", "perspective_25d", "text_behind"}


def _resolve_overlay_overlaps(
    placements: list[MotionPlacement],
    edited_duration: float,
) -> tuple[list[tuple[int, MotionPlacement]], list[int], list[str]]:
    """Guarantee zero overlap (+0.30 s gap) between motion overlays.

    Approved graphic/perspective/text_behind placements are
    processed in applied-start order: on collision the previous
    end is trimmed when its readable minimum still fits,
    otherwise the current start shifts past it (dropped when
    nothing fits before the video end).
    """
    warnings: list[str] = []
    dropped: list[int] = []
    approved_overlays = sorted(
        (
            (index, placement)
            for index, placement in enumerate(placements)
            if placement.approved and placement.kind in _OVERLAY_KINDS
        ),
        key=lambda pair: (float(pair[1].start_sec), pair[0]),
    )
    kept: list[tuple[int, MotionPlacement]] = []
    for index, placement in approved_overlays:
        if not kept:
            kept.append((index, placement))
            continue
        prev_index, prev = kept[-1]
        if float(placement.start_sec) >= float(prev.end_sec) + 0.30 - 1e-9:
            kept.append((index, placement))
            continue
        trimmed_end = float(placement.start_sec) - 0.30
        if (
            prev.kind == "graphic"
            and prev.template is not None
            and prev.enforce_reading_time
        ):
            min_required = compute_min_readable_duration(
                prev.template, prev.params
            )
        else:
            min_required = 1.0
        if trimmed_end - float(prev.start_sec) >= min_required:
            update: dict[str, Any] = {
                "end_sec": round(float(trimmed_end), 6)
            }
            if (prev.duration_sec or 0) > 0:
                update["duration_sec"] = round(
                    float(trimmed_end) - float(prev.start_sec), 6
                )
            kept[-1] = (
                prev_index,
                prev.model_copy(update=update),
            )
            kept.append((index, placement))
            continue
        shifted_start = float(prev.end_sec) + 0.30
        if shifted_start >= float(edited_duration):
            dropped.append(index)
            warnings.append(
                f"motion_overlay_dropped:{placement.asset_id or index}"
            )
            continue
        new_end = min(float(placement.end_sec), float(edited_duration))
        if new_end - shifted_start < 0.5:
            dropped.append(index)
            warnings.append(
                f"motion_overlay_dropped:{placement.asset_id or index}"
            )
            continue
        kept.append(
            (
                index,
                placement.model_copy(
                    update={
                        "start_sec": round(float(shifted_start), 6),
                        "end_sec": round(float(new_end), 6),
                    }
                ),
            )
        )
    paired: list[tuple[int, MotionPlacement]] = []
    kept_by_index = dict(kept)
    for index, placement in enumerate(placements):
        if index in kept_by_index:
            paired.append((index, kept_by_index[index]))
        elif index in dropped:
            continue
        else:
            paired.append((index, placement))
    paired.sort(
        key=lambda pair: (float(pair[1].start_sec), pair[0])
    )
    return paired, dropped, warnings


def _scene_segment_at(
    scene_map: SceneMap | None,
    at_sec: float,
) -> Any | None:
    if scene_map is None:
        return None
    for segment in scene_map.segments:
        if segment.start_sec <= at_sec < segment.end_sec:
            return segment
    return None


_FOOTER_TEMPLATES = {
    "lower_third",
    "timeline_steps",
    "architecture_flow",
    "comparison_table",
}

_POSITION_DOCKS = {
    "top_left": "top_left",
    "top_right": "top_right",
    "left": "left",
    "right": "right",
    "bottom": "bottom",
    "bottom_center": "bottom",
    "center": "center",
}


def _resolve_face_safe_dock(
    placement: MotionPlacement,
    scene_map: SceneMap | None,
    index: int,
    warnings: list[str] | None = None,
) -> str:
    """Resolve the on-screen dock that never covers the presenter's face.

    Explicit ``dock``/``params.position`` win; footer templates dock
    at the bottom; screen recordings dock at non-intrusive edges
    (bottom for footer templates, top-left otherwise) without a
    warning; face segments dock on the side opposite the face
    (alternating sides for a centralized presenter). ``center`` is
    only ever returned when explicitly requested.
    """
    explicit = str(getattr(placement, "dock", "auto") or "auto")
    if explicit != "auto":
        return explicit
    if placement.kind != "graphic":
        return "bottom"
    position = str((placement.params or {}).get("position") or "").casefold()
    if position in _POSITION_DOCKS:
        return _POSITION_DOCKS[position]
    segment = _scene_segment_at(scene_map, float(placement.start_sec))
    horizontal = placement.template in _FOOTER_TEMPLATES
    if segment is not None and segment.is_screen_recording:
        return "bottom" if horizontal else "top_left"
    if horizontal:
        return "bottom"
    if segment is not None and not segment.has_face:
        return "bottom"
    if segment is not None and segment.has_face:
        cx = float(segment.cx)
    else:
        # No scene_map (or no segment at start): assume a
        # centralized presenter — the safe default.
        cx = 0.5
    if cx < 0.44:
        return "right"
    if cx > 0.56:
        return "left"
    return "right" if index % 2 == 0 else "left"


def _normalize_placements(
    parsed: list[MotionPlacement],
    transcript: EditedTranscript,
    edited_duration: float,
    *,
    profile_theme: str = "",
    scene_map: SceneMap | None = None,
    occupancy: Any = None,
) -> tuple[list[MotionPlacement], list[str]]:
    """Derive ids, align ``anchor_text`` and enforce reading time."""
    warnings: list[str] = []
    counters: dict[str, int] = {}
    staged: list[MotionPlacement] = []
    for placement in parsed:
        update: dict[str, Any] = {}
        if not placement.asset_id.strip():
            prefix = _ASSET_ID_PREFIXES.get(placement.kind, "m")
            counters[placement.kind] = counters.get(placement.kind, 0) + 1
            update["asset_id"] = f"{prefix}{counters[placement.kind]:02d}"
        if (
            profile_theme
            and placement.theme in ("", "default")
            and not placement.theme_path
        ):
            update["theme"] = profile_theme
        if placement.anchor_text.strip():
            matches = locate_phrase(
                transcript,
                placement.anchor_text,
                near_sec=float(placement.start_sec) or None,
                window_sec=(
                    25.0 if float(placement.start_sec) > 0 else None
                ),
            )
            if not matches:
                warnings.append("motion_anchor_text_not_found")
            else:
                aligned = float(matches[0].start_sec)
                duration = float(
                    placement.end_sec - placement.start_sec
                )
                if duration <= 0:
                    duration = float(placement.duration_sec or 0.0)
                if (
                    duration <= 0
                    and placement.kind == "graphic"
                    and placement.template is not None
                ):
                    duration = compute_min_readable_duration(
                        placement.template, placement.params
                    )
                if duration <= 0:
                    duration = 3.5
                new_end = min(edited_duration, aligned + duration)
                if new_end > aligned:
                    update["start_sec"] = round(float(aligned), 6)
                    update["end_sec"] = round(float(new_end), 6)
        if (
            placement.kind == "graphic"
            and placement.template in ("callout_box", "bullet_checklist")
            and "position" not in (placement.params or {})
        ):
            start_for_side = float(
                update.get("start_sec", placement.start_sec)
            )
            segment = _scene_segment_at(scene_map, start_for_side)
            if segment is not None and segment.has_face:
                if segment.cx < 0.45:
                    side = "right"
                elif segment.cx > 0.55:
                    side = "left"
                else:
                    side = ""
                if side:
                    params = dict(placement.params or {})
                    params["position"] = (
                        f"top_{side}"
                        if placement.template == "callout_box"
                        else side
                    )
                    update["params"] = params
        staged.append(
            placement.model_copy(update=update) if update else placement
        )
    v3_starts = sorted(
        float(item.start_sec) for item in staged if item.kind in _V3_KINDS
    )
    normalized: list[MotionPlacement] = []
    for placement in staged:
        if (
            placement.kind == "graphic"
            and placement.template is not None
            and placement.enforce_reading_time
        ):
            minimum = compute_min_readable_duration(
                placement.template, placement.params
            )
            current = float(placement.end_sec - placement.start_sec)
            if current < minimum:
                orig_end = float(placement.end_sec)
                limit = float(edited_duration)
                following = [
                    start for start in v3_starts
                    if start > float(placement.start_sec) + 1e-9
                ]
                if following:
                    limit = min(limit, following[0] - 0.15)
                new_end = min(
                    float(placement.start_sec) + minimum, limit
                )
                if new_end > orig_end and occupancy is not None:
                    try:
                        v2_windows = occupancy.intervals(
                            tracks=("V2",)
                        )
                    except (AttributeError, TypeError, ValueError):
                        v2_windows = []
                    for interval in v2_windows:
                        if isinstance(interval, (tuple, list)):
                            if len(interval) < 2:
                                continue
                            broll_start = float(interval[0])
                        else:
                            broll_start = float(
                                getattr(interval, "start_sec", 0.0)
                            )
                        if (
                            broll_start
                            - float(placement.start_sec)
                            >= 2.0 - 1e-9
                            and orig_end <= broll_start + 1e-9
                            and new_end > broll_start
                        ):
                            new_end = min(
                                new_end,
                                round(broll_start - 0.1, 3),
                            )
                            break
                if new_end > orig_end:
                    new_duration = new_end - float(placement.start_sec)
                    ext: dict[str, Any] = {
                        "end_sec": round(float(new_end), 6),
                    }
                    if (placement.duration_sec or 0) < new_duration:
                        ext["duration_sec"] = round(float(new_duration), 6)
                    placement = placement.model_copy(update=ext)
                    if occupancy is not None:
                        warnings.append(
                            "motion_reading_time_extended:"
                            f"{placement.asset_id}:"
                            f"{orig_end:.2f}->{float(new_end):.2f}"
                        )
        normalized.append(placement)
    return normalized, warnings


def _motion_result_path(output: Path) -> Path:
    """Result JSON path honoring the clean ``_dados/`` layout."""
    state_candidate = (
        Path(output) / "_dados" / "state" / "motion_apply_result.json"
    )
    legacy_candidate = Path(output) / "motion_apply_result.json"
    if state_candidate.is_file():
        return state_candidate
    if legacy_candidate.is_file():
        return legacy_candidate
    if (Path(output) / "_dados").is_dir():
        return state_candidate
    return legacy_candidate


def apply_motion_project(
    *,
    output_dir: Path,
    items: Sequence[MotionPlacement | dict[str, Any]],
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
    matte_segment_fn: SegmentFrameFn | None = None,
    fallback_on_matte_error: bool = False,
    matte_timeout_sec: float | None = None,
    allow_matte_download: bool = False,
    background: bool = False,
    per_item_timeout_sec: float = 120.0,
    cancel_event: threading.Event | None = None,
) -> MotionApplyResult:
    """Apply motion graphics to a cumulative Kdenlive envelope."""
    configure_clean_cli()
    matte_timeout_sec = _validate_matte_timeout_sec(matte_timeout_sec)
    if job_state_path is None and video_path is None:
        raise ValueError("missing_motion_input")
    parsed = [
        item
        if isinstance(item, MotionPlacement)
        else MotionPlacement.model_validate(item)
        for item in items
    ]
    if not parsed:
        raise ValueError("empty_motion_items")
    output = Path(output_dir)
    resolved: list[tuple[MotionPlacement, Path | None]] = []
    for placement in parsed:
        local: Path | None = None
        if placement.kind == "perspective_25d":
            if not placement.local_path:
                raise FileNotFoundError("motion_asset_missing")
            local = _resolve_local(placement.local_path, output)
        elif placement.kind == "graphic" and placement.local_path.casefold().endswith(".webm"):
            local = _resolve_local(placement.local_path, output)
        resolved.append((placement, local))
    output.mkdir(parents=True, exist_ok=True)
    if background:
        _job_id = start_motion_apply_job(
            output_dir=output,
            items=items,
            job_state_path=job_state_path,
            video_path=video_path,
            transcript_path=transcript_path,
            generate_review_html=generate_review_html,
            project_name=project_name,
            matte_segment_fn=matte_segment_fn,
            fallback_on_matte_error=fallback_on_matte_error,
            matte_timeout_sec=matte_timeout_sec,
            allow_matte_download=allow_matte_download,
            per_item_timeout_sec=per_item_timeout_sec,
        )
        return MotionApplyResult(
            output_dir=str(output.resolve()),
            result_json_path=str(
                _motion_result_path(output).resolve()
            ),
            placement_count=len(parsed),
            status="running",
        )

    transcript: EditedTranscript
    if job_state_path is not None:
        job_path = _prepare_job_copy(Path(job_state_path), output)
        job = read_json_model(job_path, JobState)
        transcript = _load_transcript(
            job,
            job_path,
            Path(transcript_path) if transcript_path else None,
        )
        source_video = _resolve_path(job_path.parent, job.source_video)
    else:
        video = Path(str(video_path)).expanduser().resolve()
        job, job_path, transcript = _standalone_job(
            output,
            video,
            Path(transcript_path) if transcript_path else None,
        )
        source_video = video
    _ = transcript
    base = _load_base_timeline(job, job_path)
    profile = base.profile
    edited_duration = float(base.edited_duration_sec)
    if edited_duration <= 0:
        edited_duration = float(transcript.edited_duration_sec)
    _profile = resolve_job_profile(job)
    _scene_map = load_scene_map(job)
    try:
        _occupancy = load_timeline_occupancy(job_path)
    except (OSError, ValueError):
        _occupancy = None
    parsed, _anchor_warnings = _normalize_placements(
        parsed,
        transcript,
        edited_duration,
        profile_theme=_profile.theme,
        scene_map=_scene_map,
        occupancy=_occupancy,
    )
    if not _profile.motion_graphics_enabled:
        before = len(parsed)
        parsed = [item for item in parsed if item.kind != "graphic"]
        if len(parsed) < before:
            _anchor_warnings.append(
                "motion_graphics_disabled_by_profile"
            )
    if not _profile.camera_fx_enabled:
        before = len(parsed)
        parsed = [
            item for item in parsed if item.kind != "camera_fx"
        ]
        if len(parsed) < before:
            _anchor_warnings.append(
                "motion_camera_fx_disabled_by_profile"
            )
    _planned_starts = [float(p.start_sec) for p in parsed]
    _paired_overlays, _dropped_overlay_idx, _overlay_warnings = (
        _resolve_overlay_overlaps(parsed, edited_duration)
    )
    _dropped_placements = [
        (idx, parsed[idx]) for idx in _dropped_overlay_idx
    ]
    parsed = [placement for _idx, placement in _paired_overlays]
    _planned_by_position = [
        _planned_starts[idx] for idx, _placement in _paired_overlays
    ]
    resolved = []
    for placement in parsed:
        local = None
        if placement.kind == "perspective_25d":
            if not placement.local_path:
                raise FileNotFoundError("motion_asset_missing")
            local = _resolve_local(placement.local_path, output)
        elif placement.kind == "graphic" and placement.local_path.casefold().endswith(".webm"):
            local = _resolve_local(placement.local_path, output)
        resolved.append((placement, local))
    for placement in parsed:
        if (
            placement.start_sec >= edited_duration
            or placement.end_sec > edited_duration + 1e-6
        ):
            raise ValueError("motion_out_of_bounds")

    _layout2_motion = int(getattr(job, "layout_version", 1) or 1) >= 2
    _layout_motion = (
        ensure_project_layout(output) if _layout2_motion else None
    )
    assets_dir = (
        _layout_motion.motion_dir
        if _layout_motion is not None
        else output / "assets" / "motion"
    )
    assets_dir.mkdir(parents=True, exist_ok=True)
    entries: list[AssetEntry] = []
    review_items: list[ReviewItem] = []
    used_ids: set[str] = set()
    warnings: list[str] = [
        *_anchor_warnings,
        *_overlay_warnings,
    ]
    camera_fx_items: list[dict[str, Any]] = []
    catalog_by_path, catalog_loaded = _load_broll_catalogs(
        [output, job_path.parent]
    )
    if not catalog_loaded and any(
        item.kind == "perspective_25d" for item in parsed
    ):
        warnings.append("catalog_lookup_skipped")
    progress = TaskProgress(output, "motion_apply", len(parsed))
    progress.update(0, "motion_apply_start")
    uids = [
        _unique_id(placement.asset_id, used_ids)
        for placement, _local in resolved
    ]
    result_path = _motion_result_path(output)
    items_status: list[dict[str, Any]] = []

    snapshot_lock = threading.Lock()
    current_uid = ""
    current_kind = ""
    _apply_job_id = uuid4().hex
    _apply_started = time.monotonic()
    matte_progress_state: dict[str, Any] = {
        "active": False,
        "items_total": 0,
        "items_completed": 0,
        "current_item": "",
        "asset_id": "",
        "current": 0,
        "total": 0,
        "message": "",
        "percent": 0.0,
    }
    matte_results: dict[int, tuple[Any, BaseException | None, str]] = {}
    _batch_progress: dict[str, Any] = {"done": 0, "active": False}
    _batch_items_status: dict[str, dict[str, Any]] = {}
    _batch_done_ids: set[str] = set()
    _batch_item_durations: list[float] = []
    _batch_last_done_at = time.monotonic()

    def _write_result_snapshot(status: str) -> None:
        with snapshot_lock:
            _write_result_snapshot_locked(status)

    def _on_matte_progress(
        _current: int,
        _total: int,
        _message: str,
    ) -> None:
        _write_result_snapshot("running")

    def _write_result_snapshot_locked(status: str) -> None:
        total = len(parsed)
        _done_ids = {
            str(item.get("asset_id") or "")
            for item in items_status
            if str(item.get("asset_id") or "")
        } | set(_batch_done_ids)
        completed = min(total, len(_done_ids))
        elapsed = max(0.0, time.monotonic() - _apply_started)
        eta: float | None = None
        if completed > 0 and total > completed:
            if _batch_item_durations:
                eta = (
                    sum(_batch_item_durations)
                    / len(_batch_item_durations)
                ) * (total - completed)
            else:
                eta = elapsed / completed * (total - completed)
        elif total > 0 and completed >= total:
            eta = 0.0
        _known_ids = {
            str(item.get("asset_id") or "") for item in items_status
        }
        _snapshot_items = list(items_status) + [
            entry
            for entry in _batch_items_status.values()
            if str(entry.get("asset_id") or "") not in _known_ids
        ]
        write_json_atomic(
            result_path,
            {
                "ok": status in ("running", "completed"),
                "job_id": _apply_job_id,
                "status": status,
                "output_dir": str(output.resolve()),
                "result_json_path": str(result_path.resolve()),
                "result_path": str(result_path.resolve()),
                "placement_count": len(parsed),
                "approved_count": sum(
                    1 for item in parsed if item.approved
                ),
                "items_total": total,
                "items_completed": completed,
                "current_item": (
                    current_uid
                    or str(matte_progress_state.get("current_item") or "")
                ),
                "elapsed_sec": round(elapsed, 3),
                "eta_sec": (
                    round(float(eta), 3) if eta is not None else None
                ),
                "items_status": _snapshot_items,
                "warnings": list(warnings),
                "assets": [str(entry.path) for entry in entries],
                "matte_progress": dict(matte_progress_state),
            },
        )

    _write_result_snapshot("running")

    def _cancelled_result() -> MotionApplyResult:
        _write_result_snapshot("cancelled")
        return MotionApplyResult(
            output_dir=str(output.resolve()),
            result_json_path=str(result_path.resolve()),
            placement_count=len(parsed),
            approved_count=sum(1 for item in parsed if item.approved),
            warnings=list(warnings),
            status="cancelled",
            items_status=list(items_status),
            matte_progress=dict(matte_progress_state),
        )

    def _process_item(item_index: int) -> None:
        nonlocal current_kind, current_uid
        placement, local = resolved[item_index]
        current_kind = placement.kind
        current_uid = uids[item_index]
        _write_result_snapshot("running")
        progress.update(
            item_index,
            f"{placement.kind}: {placement.asset_id}",
        )
        current_kind = placement.kind
        uid = uids[item_index]
        current_uid = uid
        _write_result_snapshot("running")
        item_has_alpha = False
        duration = float(placement.end_sec - placement.start_sec)
        if placement.kind == "graphic":
            dest = assets_dir / f"{uid}.webm"
            pre_rendered = local is not None
            pre_rendered_alpha = False
            if pre_rendered:
                assert local is not None
                if local.suffix.casefold() != ".webm":
                    raise ValueError("motion_webm_missing_alpha")
                if not probe_webm_has_alpha(local):
                    raise ValueError("motion_webm_missing_alpha")
                pre_rendered_alpha = True
                dest.parent.mkdir(parents=True, exist_ok=True)
                if local.resolve() != dest.resolve():
                    shutil.copyfile(local, dest)
                try:
                    probe = probe_media(dest)
                except CoreMediaError as exc:
                    raise ValueError("invalid_motion_webm") from exc
            else:
                assert placement.template is not None
                render_duration = (
                    float(placement.duration_sec)
                    if (placement.duration_sec or 0) > 0
                    else duration
                )
                if item_index in cached_indices:
                    try:
                        probe = probe_media(dest)
                    except CoreMediaError as exc:
                        raise ValueError(
                            "invalid_motion_webm"
                        ) from exc
                else:
                    if item_index in render_errors:
                        raise render_errors[item_index]
                    if item_index in rendered_probes:
                        probe = rendered_probes[item_index]
                    else:
                        probe = _render_graphic(
                            template=placement.template,
                            params=placement.params,
                            duration_sec=render_duration,
                            dest=dest,
                            profile=profile,
                            theme=placement.theme,
                            theme_path=placement.theme_path,
                            browser=shared_browser,
                            bottom_safe_px=bottom_safe_by_index.get(
                                item_index, 72
                            ),
                            dock=_dock_by_index.get(
                                item_index, "auto"
                            ),
                        )
                    _digest = webm_digests.get(item_index)
                    if _digest:
                        write_text_atomic(
                            assets_dir / f".{uid}.hash",
                            _digest + "\n",
                        )
                item_has_alpha = bool(
                    pre_rendered_alpha
                    or probe_webm_has_alpha(dest)
                )
            entries.append(
                AssetEntry(
                    asset_id=uid,
                    stage="motion",
                    kind="video",
                    path=str(dest.resolve()),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    duration_sec=duration,
                    z_hint=20,
                    provider=placement.provider,
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    source_url=_clean_source_url(placement.source_url),
                    approved=placement.approved,
                    screen_zone=_effective_screen_zone(
                        placement, _dock_by_index.get(item_index, "")
                    ),
                    meta={
                        **_video_entry_meta(probe, profile),
                        "has_alpha": (
                            True if pre_rendered_alpha else item_has_alpha
                        ),
                        "template": placement.template,
                        "dock": _dock_by_index.get(
                            item_index, "auto"
                        ),
                        "pre_rendered_webm": pre_rendered,
                        "cached": item_index in cached_indices,
                        "allow_broll_overlap": bool(
                            placement.allow_broll_overlap
                        ),
                        **(
                            {"caption_collision_avoided": True}
                            if item_index in bottom_safe_by_index
                            else {}
                        ),
                    },
                )
            )
            review_items.append(
                ReviewItem(
                    asset_id=uid,
                    kind="video",
                    local_path=str(dest.resolve()),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    spoken_context="",
                    title=placement.title
                    or (
                        f"{placement.template}:{uid}"
                        if placement.template
                        else uid
                    ),
                    note=(
                        "graphic pre_rendered_webm"
                        if pre_rendered
                        else f"graphic template={placement.template}"
                    ),
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    provider=placement.provider,
                    source_url=_clean_source_url(placement.source_url),
                )
            )
        elif placement.kind == "perspective_25d":
            assert local is not None
            corners = (
                placement.corners
                if placement.corners is not None
                else perspective_preset_corners(
                    placement.preset or "tilt_left"
                )
            )
            catalog_entry = catalog_by_path.get(str(local.resolve()))
            eff_creator = placement.creator
            eff_license = placement.license
            eff_license_version = placement.license_version
            eff_provider = placement.provider
            eff_source_url = placement.source_url
            if catalog_entry is not None:
                eff_creator = eff_creator or str(
                    catalog_entry.get("creator") or ""
                )
                if eff_license in {"", "local_curated", "unknown"}:
                    eff_license = str(
                        catalog_entry.get("license") or eff_license
                    )
                eff_license_version = eff_license_version or str(
                    catalog_entry.get("license_version") or ""
                )
                if eff_provider == "local":
                    eff_provider = str(
                        catalog_entry.get("provider") or eff_provider
                    )
                eff_source_url = eff_source_url or str(
                    catalog_entry.get("source_url") or ""
                )
            suffix = local.suffix.lower()
            asset_path = local
            blur_bg = False
            if suffix in _IMAGE_EXTENSIONS:
                width, height = _image_size(local)
                if _aspect_diverges(width, height, profile):
                    asset_path = _prepare_blur_bg_image(
                        local,
                        assets_dir / f"{uid}_blur.png",
                        profile,
                    )
                    width, height = _image_size(asset_path)
                    blur_bg = True
                kind: Literal["image", "video"] = "image"
                if placement.polish:
                    _accent = load_brand_theme(
                        placement.theme or "default",
                        theme_path=placement.theme_path or None,
                    ).accent_color
                    asset_path = _polish_perspective_image(
                        asset_path,
                        assets_dir / f"{uid}_polished.png",
                        accent_hex=_accent,
                    )
                    width, height = _image_size(asset_path)
                meta: dict[str, Any] = {
                    "width": width,
                    "height": height,
                    "asset_duration_frames": _frame_at(
                        duration, profile
                    ),
                    "corners": corners.model_dump(mode="json"),
                    "blur_bg": blur_bg,
                    "transform_keyframes": (
                        _opacity_ramp_keyframes(
                            _frame_at(duration, profile), profile
                        )
                        if placement.polish
                        else []
                    ),
                    "polished": bool(placement.polish),
                }
                review_kind: Literal["video", "image"] = "image"
                item_has_alpha = bool(placement.polish)
            elif suffix in _VIDEO_EXTENSIONS:
                kind = "video"
                review_kind = "video"
                item_has_alpha = bool(
                    suffix == ".webm"
                    and probe_webm_has_alpha(local)
                )
                try:
                    probe = probe_media(local)
                except CoreMediaError as exc:
                    raise ValueError("invalid_motion_video") from exc
                if not probe.has_video:
                    raise ValueError("invalid_motion_video")
                source_in_frame = _frame_at(
                    max(0.0, float(placement.source_start_sec)),
                    profile,
                )
                if _aspect_diverges(
                    int(probe.width), int(probe.height), profile
                ):
                    asset_path = _prepare_blur_bg_video(
                        local,
                        assets_dir / f"{uid}_blur.mkv",
                        profile=profile,
                        probe=probe,
                        start_sec=float(placement.source_start_sec),
                        duration_sec=duration,
                    )
                    probe = probe_media(asset_path)
                    source_in_frame = 0
                    blur_bg = True
                meta = {
                    **_video_entry_meta(probe, profile),
                    "corners": corners.model_dump(mode="json"),
                    "blur_bg": blur_bg,
                    "source_in_frame": source_in_frame,
                    **(
                        {
                            "transform_keyframes": (
                                _opacity_ramp_keyframes(
                                    _frame_at(duration, profile),
                                    profile,
                                )
                            )
                        }
                        if placement.polish
                        else {}
                    ),
                }
            else:
                raise ValueError("invalid_motion_media")
            entries.append(
                AssetEntry(
                    asset_id=uid,
                    stage="motion",
                    kind=kind,
                    path=str(asset_path),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    duration_sec=duration,
                    z_hint=15,
                    provider=eff_provider,
                    creator=eff_creator,
                    license=eff_license,
                    license_version=eff_license_version,
                    source_url=_clean_source_url(eff_source_url),
                    approved=placement.approved,
                    screen_zone=_effective_screen_zone(placement),
                    meta={
                        **meta,
                        "allow_broll_overlap": bool(
                            placement.allow_broll_overlap
                        ),
                    },
                )
            )
            review_items.append(
                ReviewItem(
                    asset_id=uid,
                    kind=review_kind,
                    local_path=str(local),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    spoken_context="",
                    title=placement.title or local.stem,
                    note="perspective_25d",
                    creator=eff_creator,
                    license=eff_license,
                    license_version=eff_license_version,
                    provider=eff_provider,
                    source_url=_clean_source_url(eff_source_url),
                )
            )
        elif placement.kind == "web_scroll":
            scroll_dest = assets_dir / f"{uid}.mp4"
            scroll_probe = capture_web_scroll_mp4(
                placement.url,
                scroll_dest,
                width=profile.width,
                height=profile.height,
                fps=profile.fps_num,
                duration_sec=duration,
                scroll_speed_px_s=float(placement.scroll_speed_px_s),
            )
            entries.append(
                AssetEntry(
                    asset_id=uid,
                    stage="motion",
                    kind="video",
                    path=str(scroll_dest.resolve()),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    duration_sec=duration,
                    z_hint=20,
                    provider=placement.provider,
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    source_url=_clean_source_url(placement.url),
                    approved=placement.approved,
                    screen_zone=_effective_screen_zone(placement),
                    meta={
                        **_video_entry_meta(scroll_probe, profile),
                        "has_alpha": (item_has_alpha := probe_webm_has_alpha(scroll_dest)),
                        "web_scroll": True,
                        "allow_broll_overlap": bool(
                            placement.allow_broll_overlap
                        ),
                        "url": placement.url,
                        "scroll_speed_px_s": float(
                            placement.scroll_speed_px_s
                        ),
                    },
                )
            )
            review_items.append(
                ReviewItem(
                    asset_id=uid,
                    kind="video",
                    local_path=str(scroll_dest.resolve()),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    spoken_context=placement.url,
                    title=placement.title or placement.url,
                    note="web_scroll",
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    provider=placement.provider,
                    source_url=_clean_source_url(placement.url),
                )
            )
        elif placement.kind == "camera_fx":
            effect = placement.effect or "zoom_in"
            if duration < 0.5:
                warnings.append(f"camera_fx_clip_too_short:{uid}")
            else:
                duration_frames = max(
                    1,
                    _frame_at(float(placement.end_sec), profile)
                    - _frame_at(float(placement.start_sec), profile),
                )
                camera_fx_items.append(
                    {
                        "asset_id": uid,
                        "start_sec": float(placement.start_sec),
                        "end_sec": float(placement.end_sec),
                        "effect": effect,
                        "keyframes": build_camera_fx_keyframes(
                            effect,
                            duration_frames=duration_frames,
                            width=int(profile.width),
                            height=int(profile.height),
                            fps=max(
                                1,
                                int(
                                    round(
                                        profile.fps_num
                                        / max(1, profile.fps_den)
                                    )
                                ),
                            ),
                        ),
                    }
                )
        else:  # text_behind
            sign_dest = assets_dir / f"{uid}_sign.webm"
            _tb_segment = _scene_segment_at(
                _scene_map, float(placement.start_sec)
            )
            _tb_forced_dock = ""
            _tb_effective_dock = ""
            if _tb_segment is not None and (
                _tb_segment.is_screen_recording
                or not _tb_segment.has_face
                or _tb_segment.in_corner
            ):
                warnings.append(
                    f"text_behind_segment_not_presenter_face:{uid}"
                )
                _tb_forced_dock = (
                    "top_right"
                    if _tb_segment.is_screen_recording
                    else "bottom"
                )
            if item_index in render_errors:
                raise render_errors[item_index]
            if item_index in rendered_probes:
                sign_probe = rendered_probes[item_index]
            else:
                sign_probe = _render_graphic(
                    template="kinetic_title",
                    params={
                        "title": placement.text,
                        "subtitle": placement.subtitle,
                        "accent_color": placement.accent_color,
                    },
                    duration_sec=duration,
                    dest=sign_dest,
                    profile=profile,
                    theme=placement.theme,
                    theme_path=placement.theme_path,
                    browser=shared_browser,
                )
            presenter_dest = assets_dir / f"{uid}_presenter.webm"
            source_segments = map_edited_window_to_source(
                base,
                float(placement.start_sec),
                float(placement.end_sec),
            )
            if not source_segments:
                raise ValueError("motion_out_of_bounds")
            fallback_band = ""
            presenter_probe: Any = None
            matte_probe, matte_error, matte_code = matte_results.get(
                item_index,
                (
                    None,
                    RuntimeError("matte_precompute_missing"),
                    "",
                ),
            )
            if matte_error is None:
                presenter_probe = matte_probe
            if matte_error is not None:
                if matte_code == "matte_model_not_cached":
                    warnings.append(
                        "text_behind_matte_missing_run_baixar_assets_fetch_matte"
                    )
                if (
                    fallback_on_matte_error
                    or placement.fallback_on_matte_error
                ):
                    warnings.append(
                        "text_behind_matte_failed_sign_only_fallback:"
                        f"{matte_code or type(matte_error).__name__}"
                    )
                    presenter_probe = None
                    _seg0 = source_segments[0]
                    _scene_seg = _scene_segment_at(
                        _scene_map, float(placement.start_sec)
                    )
                    if (
                        _scene_seg is not None
                        and _scene_seg.has_face
                        and _scene_seg.bh > 0
                    ):
                        _band_top = float(
                            _scene_seg.cy - _scene_seg.bh / 2.0
                        )
                        _band_bottom = float(
                            _scene_seg.cy + _scene_seg.bh / 2.0
                        )
                    else:
                        _band_top, _band_bottom = detect_face_band_y(
                            source_video,
                            float(
                                _seg0.get("source_start_sec", 0.0)
                            ),
                            float(_seg0.get("source_end_sec", 0.0)),
                        )
                    if _band_bottom > _band_top:
                        _band_center = (_band_top + _band_bottom) / 2.0
                        _sign_position = (
                            "bottom" if _band_center < 0.55 else "top"
                        )
                        fallback_band = _sign_position
                    else:
                        _sign_position = "bottom"
                        fallback_band = "bottom_default"
                    _tb_effective_dock = (
                        _tb_forced_dock or _sign_position
                    )
                    sign_probe = _render_graphic(
                        template="kinetic_title",
                        params={
                            "title": placement.text,
                            "subtitle": placement.subtitle,
                            "accent_color": placement.accent_color,
                            "position": _sign_position,
                        },
                        duration_sec=duration,
                        dest=sign_dest,
                        profile=profile,
                        theme=placement.theme,
                        theme_path=placement.theme_path,
                        browser=shared_browser,
                        dock=_tb_forced_dock or "auto",
                    )
                else:
                    raise matte_error
            item_has_alpha = probe_webm_has_alpha(sign_dest)
            entries.append(
                AssetEntry(
                    asset_id=uid,
                    stage="motion",
                    kind="video",
                    path=str(sign_dest.resolve()),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    duration_sec=duration,
                    z_hint=20,
                    provider=placement.provider,
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    source_url=_clean_source_url(placement.source_url),
                    approved=placement.approved,
                    meta={
                        **_video_entry_meta(sign_probe, profile),
                        "has_alpha": probe_webm_has_alpha(sign_dest),
                        "template": "kinetic_title",
                        "allow_broll_overlap": bool(
                            placement.allow_broll_overlap
                        ),
                        "text_behind": True,
                        **(
                            {"fallback_band": fallback_band}
                            if fallback_band
                            else {}
                        ),
                    },
                    screen_zone=_effective_screen_zone(
                        placement, _tb_effective_dock
                    ),
                )
            )
            if presenter_probe is not None:
                entries.append(
                    AssetEntry(
                        asset_id=f"{uid}_fg"[:64],
                        stage="motion",
                        kind="video",
                        path=str(presenter_dest.resolve()),
                        start_sec=float(placement.start_sec),
                        end_sec=float(placement.end_sec),
                        duration_sec=duration,
                        z_hint=30,
                        provider=placement.provider,
                        creator=placement.creator,
                        license=placement.license,
                        license_version=placement.license_version,
                        source_url=_clean_source_url(placement.source_url),
                        approved=placement.approved,
                        meta={
                            **_video_entry_meta(presenter_probe, profile),
                            "has_alpha": probe_webm_has_alpha(
                                presenter_dest
                            ),
                            "text_behind_presenter": True,
                        },
                    )
                )
            review_items.append(
                ReviewItem(
                    asset_id=uid,
                    kind="video",
                    local_path=str(sign_dest.resolve()),
                    start_sec=float(placement.start_sec),
                    end_sec=float(placement.end_sec),
                    spoken_context=placement.text,
                    title=placement.title or placement.text,
                    note=(
                        "text_behind sign only (matte fallback)"
                        if presenter_probe is None
                        else "text_behind sign+presenter"
                    ),
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    provider=placement.provider,
                    source_url=_clean_source_url(placement.source_url),
                )
            )
        items_status.append(
            {
                "asset_id": uid,
                "kind": placement.kind,
                "status": "ok",
                "planned_start_sec": round(
                    float(_planned_by_position[item_index]), 6
                ),
                "applied_start_sec": round(
                    float(placement.start_sec), 6
                ),
                "anchor_shift_sec": round(
                    float(placement.start_sec)
                    - float(_planned_by_position[item_index]),
                    6,
                ),
                "has_alpha": bool(item_has_alpha),
                "cached": item_index in cached_indices,
            }
        )
        _write_result_snapshot("running")


    browser_session: MotionBrowserSession | None = None
    shared_browser = None
    matte_executor: ThreadPoolExecutor | None = None
    if cancel_event is None:
        cancel_event = threading.Event()
    rendered_probes: dict[int, Any] = {}
    render_errors: dict[int, BaseException] = {}
    try:
        caption_windows = _caption_windows(job, job_path, output)
        _dock_by_index: dict[int, str] = {}
        for _idx, (_placement, _local) in enumerate(resolved):
            if _placement.kind == "graphic" and _local is None:
                _dock_by_index[_idx] = _resolve_face_safe_dock(
                    _placement, _scene_map, _idx, warnings
                )
        bottom_safe_by_index: dict[int, int] = {}
        caption_collisions_avoided = 0
        for _idx, (_placement, _local) in enumerate(resolved):
            if _placement.kind != "graphic":
                continue
            if _local is not None:
                continue
            if _effective_screen_zone(
                _placement, _dock_by_index.get(_idx, "")
            ) != "bottom":
                continue
            if any(
                float(_placement.start_sec) < c_end
                and float(_placement.end_sec) > c_start
                for c_start, c_end in caption_windows
            ):
                bottom_safe_by_index[_idx] = 210
                caption_collisions_avoided += 1
        webm_digests: dict[int, str] = {}
        cached_indices: set[int] = set()
        for _idx, (_placement, _local) in enumerate(resolved):
            if _placement.kind != "graphic" or _local is not None:
                continue
            if _placement.template is None:
                continue
            _window = float(_placement.end_sec - _placement.start_sec)
            _render_duration = (
                float(_placement.duration_sec)
                if (_placement.duration_sec or 0) > 0
                else _window
            )
            _digest = _webm_cache_digest(
                _placement,
                duration_sec=_render_duration,
                bottom_safe_px=bottom_safe_by_index.get(_idx, 72),
                profile=profile,
                dock=_dock_by_index.get(_idx),
            )
            webm_digests[_idx] = _digest
            if _webm_cache_hit(assets_dir, uids[_idx], _digest):
                cached_indices.add(_idx)
        html_jobs = _html_render_jobs(
            resolved,
            uids,
            assets_dir,
            bottom_safe_by_index,
            cached_indices=frozenset(cached_indices),
            dock_by_index=_dock_by_index,
        )
        _early_indices = [
            _idx
            for _idx, (_placement, _local) in enumerate(resolved)
            if _placement.kind in {"camera_fx", "perspective_25d"}
        ]
        _early_set = set(_early_indices)
        for _idx in _early_indices:
            if cancel_event.is_set():
                return _cancelled_result()
            _process_item(_idx)
        matte_indices = [
            _idx
            for _idx, (_placement, _local) in enumerate(resolved)
            if _placement.kind == "text_behind"
        ]
        matte_progress_state["items_total"] = len(matte_indices)
        matte_progress_state["active"] = bool(matte_indices)
        matte_futures: list[tuple[int, Any]] = []
        if matte_indices:
            matte_executor = ThreadPoolExecutor(max_workers=1)
            for _idx in matte_indices:
                _placement, _local = resolved[_idx]
                _uid = uids[_idx]
                _source_segments = map_edited_window_to_source(
                    base,
                    float(_placement.start_sec),
                    float(_placement.end_sec),
                )
                _presenter_dest = assets_dir / f"{_uid}_presenter.webm"
                _effective_allow = bool(
                    allow_matte_download
                    or _placement.allow_matte_download
                )
                if not _source_segments:
                    matte_results[_idx] = (
                        None,
                        ValueError("motion_out_of_bounds"),
                        "",
                    )
                    continue
                if (
                    matte_segment_fn is None
                    and not _effective_allow
                    and not matte_model_cached()
                ):
                    matte_results[_idx] = (
                        None,
                        FileNotFoundError("matte_model_not_cached"),
                        "matte_model_not_cached",
                    )
                    continue

                def _run_matte_task(
                    _idx: int = _idx,
                    _uid: str = _uid,
                    _source_segments: list[dict[str, float]] = _source_segments,
                    _presenter_dest: Path = _presenter_dest,
                    _allow_download: bool = _effective_allow,
                ) -> None:
                    with snapshot_lock:
                        matte_progress_state.update(
                            {
                                "active": True,
                                "current_item": _uid,
                                "asset_id": _uid,
                                "current": 0,
                                "total": 0,
                                "message": "",
                                "percent": 0.0,
                            }
                        )
                        _write_result_snapshot_locked("running")

                    def _matte_cb(
                        _current: int,
                        _total: int,
                        _message: str,
                    ) -> None:
                        with snapshot_lock:
                            _total_int = int(_total)
                            _current_int = int(_current)
                            matte_progress_state.update(
                                {
                                    "active": True,
                                    "current_item": _uid,
                                    "asset_id": _uid,
                                    "current": _current_int,
                                    "total": _total_int,
                                    "message": str(_message),
                                    "percent": (
                                        round(
                                            100.0
                                            * _current_int
                                            / _total_int,
                                            1,
                                        )
                                        if _total_int > 0
                                        else 0.0
                                    ),
                                }
                            )
                            _write_result_snapshot_locked("running")

                    _probe = None
                    _error: BaseException | None = None
                    _code = ""
                    try:
                        _probe = (
                            render_foreground_alpha_webm_from_segments(
                                source_video,
                                _source_segments,
                                _presenter_dest,
                                fps=profile.fps_num,
                                segment_frame_fn=matte_segment_fn,
                                timeout_sec=matte_timeout_sec,
                                allow_matte_download=_allow_download,
                                progress_callback=_matte_cb,
                            )
                        )
                    except (
                        FileNotFoundError,
                        TimeoutError,
                        RuntimeError,
                        ValueError,
                        CoreMediaError,
                        OSError,
                    ) as _exc:
                        _error = _exc
                        _code = _matte_failure_code(_exc)
                    with snapshot_lock:
                        matte_results[_idx] = (_probe, _error, _code)
                        matte_progress_state["items_completed"] = sum(
                            1
                            for _key in matte_indices
                            if _key in matte_results
                        )
                        _write_result_snapshot_locked("running")

                matte_futures.append(
                    (_idx, matte_executor.submit(_run_matte_task))
                )
        if html_jobs:
            if browser_session is None:
                browser_session = MotionBrowserSession()
                browser_session.__enter__()
                shared_browser = browser_session.browser
            batch_jobs: list[HtmlBatchRenderJob] = []
            for _job in html_jobs:
                _spec = MotionGraphicSpec(
                    template=_job["template"],
                    params=dict(_job["params"]),
                    duration_sec=float(_job["duration_sec"]),
                    width=profile.width,
                    height=profile.height,
                    fps=profile.fps_num,
                )
                _html = render_template(
                    _spec.template,
                    _spec.params,
                    width=_spec.width,
                    height=_spec.height,
                    duration_sec=_spec.duration_sec,
                    theme=_job["theme"],
                    theme_path=_job["theme_path"],
                    bottom_safe_px=int(
                        _job.get("bottom_safe_px", 72)
                    ),
                    dock=str(_job.get("dock") or "auto"),
                )
                batch_jobs.append(
                    HtmlBatchRenderJob(
                        html_content=_html,
                        output_webm=_job["dest"],
                        asset_id=str(_job["index"]),
                        width=int(profile.width),
                        height=int(profile.height),
                        fps=int(profile.fps_num),
                        duration_sec=float(_job["duration_sec"]),
                    )
                )

            def _on_batch_event(event: dict[str, Any]) -> None:
                nonlocal current_uid, _batch_last_done_at
                if event.get("type") == "item_started":
                    try:
                        current_uid = uids[int(event["asset_id"])]
                    except (KeyError, IndexError, TypeError, ValueError):
                        current_uid = str(event.get("asset_id") or "")
                elif event.get("type") in ("item_done", "item_failed"):
                    try:
                        _uid = uids[int(event["asset_id"])]
                    except (KeyError, IndexError, TypeError, ValueError):
                        _uid = str(event.get("asset_id") or "")
                    if _uid and _uid not in _batch_done_ids:
                        _batch_done_ids.add(_uid)
                        _batch_progress["done"] = len(_batch_done_ids)
                        _now = time.monotonic()
                        _batch_item_durations.append(
                            max(0.0, _now - _batch_last_done_at)
                        )
                        _batch_last_done_at = _now
                    _batch_items_status[_uid] = {
                        "asset_id": _uid,
                        "kind": current_kind or "graphic",
                        "status": (
                            "done"
                            if event.get("type") == "item_done"
                            else "failed"
                        ),
                    }
                _write_result_snapshot("running")

            _batch_progress["active"] = True
            _batch_last_done_at = time.monotonic()
            try:
                _probes, _errors = render_html_alpha_webm_batch(
                    batch_jobs,
                    per_item_timeout_sec=float(per_item_timeout_sec),
                    cancel_event=cancel_event,
                    progress_callback=_on_batch_event,
                    browser=browser_session,
                )
            finally:
                _batch_progress["active"] = False
            for _key, _probe in _probes.items():
                rendered_probes[int(_key)] = _probe
            for _key, _exc in _errors.items():
                render_errors[int(_key)] = _exc
        for _drop_idx, _drop_placement in _dropped_placements:
            items_status.append(
                {
                    "asset_id": _drop_placement.asset_id
                    or f"overlay_{_drop_idx}",
                    "kind": _drop_placement.kind,
                    "status": "dropped_overlap",
                    "planned_start_sec": round(
                        float(_planned_starts[_drop_idx]), 6
                    ),
                    "applied_start_sec": round(
                        float(_planned_starts[_drop_idx]), 6
                    ),
                    "anchor_shift_sec": 0.0,
                    "has_alpha": False,
                    "cached": False,
                }
            )
        if matte_executor is not None:
            for _matte_idx, _matte_future in matte_futures:
                try:
                    _matte_future.result()
                except BaseException as _matte_exc:
                    if _matte_idx not in matte_results:
                        matte_results[_matte_idx] = (
                            None,
                            _matte_exc,
                            _matte_failure_code(_matte_exc),
                        )
            matte_executor.shutdown(wait=True)
            matte_executor = None
            with snapshot_lock:
                matte_progress_state["active"] = False
                matte_progress_state["items_completed"] = len(
                    matte_results
                )
                _write_result_snapshot_locked("running")
        for item_index, (_placement, _local) in enumerate(resolved):
            if item_index in _early_set:
                continue
            if cancel_event.is_set():
                return _cancelled_result()
            _process_item(item_index)

    except BaseException as exc:  # noqa: BLE001 - persisted, re-raised
        if cancel_event.is_set():
            return _cancelled_result()
        items_status.append(
            {
                "asset_id": current_uid or "unknown",
                "kind": current_kind or "unknown",
                "status": "failed",
                "error": str(exc),
            }
        )
        _write_result_snapshot("failed")
        raise
    finally:
        if matte_executor is not None:
            matte_executor.shutdown(wait=False, cancel_futures=True)
        if browser_session is not None:
            browser_session.__exit__(None, None, None)
    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        output,
        job,
        project_name=project_name,
        stage="motion",
    )
    if project_name:
        stage_path = None
    manifest = StageManifest(
        stage="motion",
        base_video=job.base_video or job.source_video,
        assets=entries,
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "warnings": list(warnings),
            **(
                {"v1_camera_fx": camera_fx_items}
                if camera_fx_items
                else {}
            ),
        },
    )
    manifest_path = (
        _layout_motion.manifests_dir / "motion.json"
        if _layout_motion is not None
        else output / "manifests" / "motion.json"
    )
    upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
        kdenlive_path=kdenlive_path,
    )
    compile_envelope_kdenlive(job_path, kdenlive_path)
    if stage_path is not None:
        stage_path.parent.mkdir(parents=True, exist_ok=True)
        copy_kdenlive_with_sidecar(kdenlive_path, stage_path)

    try:
        record_stage_metric(
            output,
            "motion",
            time.monotonic() - _apply_started,
            {"placement_count": len(parsed)},
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    review_path: Path | None = None
    if generate_review_html and review_items:
        review_path = build_review_html(
            output,
            review_items,
            output_name=(
                "_dados/revisao/review_motion.html"
                if _layout_motion is not None
                else "review_motion.html"
            ),
            title="vf-motion — Revisão de Motion",
        )
    progress.update(len(parsed), "motion_apply_done")
    progress.done("motion_apply_done")
    matte_progress_state["active"] = False
    matte_progress_state["items_total"] = len(
        [
            item
            for item in parsed
            if item.kind == "text_behind"
        ]
    )
    matte_progress_state["items_completed"] = len(matte_results)
    _final_completed = min(
        len(parsed),
        len(
            {
                str(entry.get("asset_id") or "")
                for entry in items_status
                if str(entry.get("asset_id") or "")
            }
            | set(_batch_done_ids)
        ),
    )
    result = MotionApplyResult(
        output_dir=str(output.resolve()),
        kdenlive_path=str(kdenlive_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        review_html_path=(
            str(review_path.resolve()) if review_path is not None else ""
        ),
        job_state_path=str(job_path.resolve()),
        placement_count=len(parsed),
        approved_count=sum(1 for item in parsed if item.approved),
        result_json_path=str(result_path.resolve()),
        warnings=warnings,
        status="completed",
        items_status=list(items_status),
        items_total=len(parsed),
        items_completed=_final_completed,
        eta_sec=0.0 if _final_completed >= len(parsed) else None,
        caption_collisions_avoided=int(caption_collisions_avoided),
        matte_progress=dict(matte_progress_state),
    )
    write_json_atomic(result_path, result)
    return result


_ACTIVE_MOTION_JOBS: dict[str, dict[str, Any]] = {}
_ACTIVE_MOTION_LOCK = threading.Lock()


def _motion_job_key(output_dir: Path) -> str:
    return str(Path(output_dir).expanduser().resolve())


def start_motion_apply_job(
    *,
    output_dir: Path,
    items: Sequence[MotionPlacement | dict[str, Any]],
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
    matte_segment_fn: Any = None,
    fallback_on_matte_error: bool = False,
    matte_timeout_sec: float | None = None,
    allow_matte_download: bool = False,
    per_item_timeout_sec: float = 120.0,
) -> str:
    """Validate placements synchronously, then run apply on a thread.

    Returns the new ``job_id``. Raises ``ValueError`` with
    ``motion_job_already_running: <job_id>`` when a job is already
    active for the same output directory.
    """
    matte_timeout_sec = _validate_matte_timeout_sec(matte_timeout_sec)
    parsed = [
        item
        if isinstance(item, MotionPlacement)
        else MotionPlacement.model_validate(item)
        for item in items
    ]
    if not parsed:
        raise ValueError("empty_motion_items")
    if job_state_path is not None and not Path(
        job_state_path
    ).expanduser().is_file():
        raise FileNotFoundError("job_state_not_found")
    if video_path is None and job_state_path is None:
        raise ValueError("missing_motion_input")
    key = _motion_job_key(Path(output_dir))
    job_id = uuid4().hex
    cancel_event = threading.Event()
    with _ACTIVE_MOTION_LOCK:
        existing = _ACTIVE_MOTION_JOBS.get(key)
        if existing is not None and existing["thread"].is_alive():
            raise ValueError(
                f"motion_job_already_running: {existing['job_id']}"
            )

        def _run() -> None:
            try:
                apply_motion_project(
                    output_dir=Path(output_dir),
                    items=parsed,
                    job_state_path=job_state_path,
                    video_path=video_path,
                    transcript_path=transcript_path,
                    generate_review_html=generate_review_html,
                    project_name=project_name,
                    matte_segment_fn=matte_segment_fn,
                    fallback_on_matte_error=fallback_on_matte_error,
                    matte_timeout_sec=matte_timeout_sec,
                    allow_matte_download=allow_matte_download,
                    background=False,
                    per_item_timeout_sec=float(per_item_timeout_sec),
                    cancel_event=cancel_event,
                )
            except BaseException:  # noqa: BLE001 - persisted to result file
                pass
            finally:
                with _ACTIVE_MOTION_LOCK:
                    _ACTIVE_MOTION_JOBS.pop(key, None)

        thread = threading.Thread(
            target=_run,
            name=f"vf-motion-apply-{job_id[:8]}",
            daemon=True,
        )
        _ACTIVE_MOTION_JOBS[key] = {
            "job_id": job_id,
            "cancel_event": cancel_event,
            "thread": thread,
            "items_total": len(parsed),
            "started_monotonic": time.monotonic(),
        }
        thread.start()
    return job_id


def _read_motion_result(output: Path) -> dict[str, Any] | None:
    result_path = _motion_result_path(output)
    if not result_path.is_file():
        return None
    try:
        payload = json.loads(
            result_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def get_motion_job_status(output_dir: Path) -> dict[str, Any]:
    """Live registry status, falling back to the result file."""
    output = Path(output_dir).expanduser().resolve()
    key = _motion_job_key(output)
    with _ACTIVE_MOTION_LOCK:
        entry = _ACTIVE_MOTION_JOBS.get(key)
    payload = _read_motion_result(output)
    if entry is not None and entry["thread"].is_alive():
        status: dict[str, Any] = dict(payload or {})
        status["ok"] = True
        _started = entry.get("started_monotonic")
        if isinstance(_started, (int, float)):
            status["elapsed_sec"] = round(
                max(0.0, time.monotonic() - float(_started)), 3
            )
        status["status"] = status.get("status") or "running"
        if status["status"] not in ("running", "cancelled"):
            status["status"] = "running"
        status["job_id"] = status.get("job_id") or entry["job_id"]
        status.setdefault("items_total", entry.get("items_total", 0))
        status.setdefault("items_completed", 0)
        status.setdefault("current_item", "")
        status.setdefault("elapsed_sec", 0.0)
        status.setdefault("eta_sec", None)
        status.setdefault("items_status", [])
        status["running"] = True
        return status
    if payload is not None:
        payload["running"] = False
        return payload
    return {
        "ok": False,
        "error_code": "motion_result_not_found",
        "output_dir": str(output),
        "running": False,
    }


def cancel_motion_job(output_dir: Path) -> dict[str, Any]:
    """Signal cancellation and wait briefly for clean shutdown."""
    output = Path(output_dir).expanduser().resolve()
    key = _motion_job_key(output)
    with _ACTIVE_MOTION_LOCK:
        entry = _ACTIVE_MOTION_JOBS.get(key)
    if entry is None or not entry["thread"].is_alive():
        payload = _read_motion_result(output) or {
            "ok": False,
            "error_code": "motion_job_not_found",
            "output_dir": str(output),
        }
        payload["running"] = False
        return payload
    entry["cancel_event"].set()
    entry["thread"].join(timeout=120.0)
    return get_motion_job_status(output)


def apply_motion_review(
    job_state_path: Path | str,
    overrides_path: Path | str,
    output_dir: Path | str,
    *,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply motion placements from a review overrides file.

    The overrides file is a JSON list of full ``MotionPlacement``
    dicts (or ``{"items": [...]}``). After reaplication, audio and
    captions stages present in the job are marked stale and,
    when ``refresh_downstream`` is true, replayed through
    ``vf_core.refresh_downstream_stages`` (no sibling imports).
    """
    payload = json.loads(
        Path(overrides_path).expanduser().read_text(
            encoding="utf-8-sig"
        )
    )
    items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(items, list) or not items:
        raise ValueError("invalid_motion_review_overrides")
    result = apply_motion_project(
        output_dir=Path(output_dir),
        items=items,
        job_state_path=Path(job_state_path),
    )
    downstream_refresh: dict[str, Any] | None = None
    result_job_path = Path(result.job_state_path)
    try:
        updated_job = read_json_model(result_job_path, JobState)
    except Exception:  # noqa: BLE001 - stale marking is best-effort
        updated_job = None
    if updated_job is not None:
        newly_stale = [
            stage
            for stage in ("audio", "captions")
            if stage in (updated_job.manifests or {})
        ]
        merged_stale = list(
            dict.fromkeys(
                [*(updated_job.stale_stages or []), *newly_stale]
            )
        )
        if merged_stale != list(updated_job.stale_stages or []):
            write_json_atomic(
                result_job_path,
                updated_job.model_copy(
                    update={"stale_stages": merged_stale}
                ),
            )
    if refresh_downstream:
        downstream_refresh = refresh_downstream_stages(result_job_path)
    return {
        "ok": True,
        **result.model_dump(mode="json"),
        "downstream_refresh": downstream_refresh,
    }


def render_motion_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render a motion .kdenlive to MP4 explicitly through melt."""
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

## File: vf-motion/src/vf_motion/renderer.py
````python
"""Frame-by-frame alpha WebM rendering via the local system browser."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from vf_core.browser import find_windows_browser
from vf_core.ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    kill_process_tree,
    probe_media,
    probe_webm_has_alpha,
)
from vf_core.kdenlive import KdenliveCornersSpec
from vf_core.progress import TaskProgress, compute_task_timeout


class MotionRenderError(RuntimeError):
    """Render failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


def perspective_preset_corners(
    preset: str,
    *,
    feather: float = 0.1,
) -> KdenliveCornersSpec:
    """Return fixed 2.5D corner presets (tilt_left / tilt_right)."""
    if preset == "tilt_left":
        return KdenliveCornersSpec(
            tl_x=0.12,
            tl_y=0.22,
            tr_x=0.88,
            tr_y=0.05,
            br_x=0.88,
            br_y=0.95,
            bl_x=0.12,
            bl_y=0.78,
            feather=feather,
        )
    if preset == "tilt_right":
        return KdenliveCornersSpec(
            tl_x=0.12,
            tl_y=0.05,
            tr_x=0.88,
            tr_y=0.22,
            br_x=0.88,
            br_y=0.78,
            bl_x=0.12,
            bl_y=0.95,
            feather=feather,
        )
    raise ValueError("unknown_perspective_preset")


def _webm_has_alpha(path: Path) -> bool:
    """Compatibility wrapper over ``vf_core.probe_webm_has_alpha``."""
    return probe_webm_has_alpha(path)


_kill_process_tree = kill_process_tree


def _render_budget(
    total_frames: int,
    timeout_sec: float | None,
) -> float:
    if timeout_sec is not None:
        return float(timeout_sec)
    return compute_task_timeout(
        total_frames,
        base_sec=30.0,
        per_unit_sec=0.5,
        max_sec=240.0,
    )


class _PersistentBrowserAdapter:
    """Adapt a persistent context to the browser calls renderers use.

    ``BrowserContext.new_page`` rejects the ``viewport`` kwarg that
    ``Browser.new_page`` accepts, so the viewport is applied with
    ``set_viewport_size`` right after page creation instead.
    """

    def __init__(self, context: Any) -> None:
        self._context = context

    def new_page(self, *, viewport: Any = None) -> Any:
        page = self._context.new_page()
        if viewport is not None:
            page.set_viewport_size(
                {
                    "width": int(viewport["width"]),
                    "height": int(viewport["height"]),
                }
            )
        return page

    def close(self) -> None:
        self._context.close()


def _launch_browser(
    playwright: object,
    executable: Path,
    *,
    user_data_dir: Path | None = None,
) -> object:
    chromium = playwright.chromium  # type: ignore[attr-defined]
    args = ["--no-sandbox", "--disable-gpu"]
    if user_data_dir is not None:
        # Playwright rejects --user-data-dir on launch(); a dedicated
        # temp profile must go through launch_persistent_context.
        context = chromium.launch_persistent_context(
            str(user_data_dir),
            executable_path=str(executable),
            headless=True,
            args=args,
        )
        return _PersistentBrowserAdapter(context)
    return chromium.launch(
        executable_path=str(executable),
        headless=True,
        args=args,
    )


def _has_running_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class MotionBrowserSession:
    """One Playwright browser reused across multiple graphic renders.

    When entered from a thread with a running asyncio event loop
    (e.g. a FastMCP coroutine), launch, renders and close all run
    on a single dedicated worker thread -- the Playwright Sync API
    is not safe to drive from an event-loop thread. Without a
    running loop everything runs on the calling thread directly.
    """

    def __init__(self, *, browser_path: Path | None = None) -> None:
        self._browser_path = browser_path
        self._playwright_cm: Any = None
        self.browser: Any = None
        self._executor: ThreadPoolExecutor | None = None
        self._profile_dir: Path | None = None

    def _enter_sync(self) -> MotionBrowserSession:
        from playwright.sync_api import sync_playwright

        executable = self._browser_path or find_windows_browser()
        if executable is None:
            raise CoreMediaError(
                "local Edge/Chrome browser not found",
                code="browser_not_found",
            )
        self._playwright_cm = sync_playwright()
        playwright = self._playwright_cm.__enter__()
        self._profile_dir = Path(
            tempfile.mkdtemp(prefix="vf-motion-profile-")
        )
        try:
            self.browser = _launch_browser(
                playwright,
                executable,
                user_data_dir=self._profile_dir,
            )
        except BaseException:
            shutil.rmtree(self._profile_dir, ignore_errors=True)
            self._profile_dir = None
            raise
        return self

    def _exit_sync(self) -> None:
        self._close_browser_and_profile()

    def _close_browser_and_profile(self) -> None:
        try:
            if self.browser is not None:
                try:
                    self.browser.close()
                except Exception:
                    pass
                self.browser = None
        finally:
            if self._playwright_cm is not None:
                try:
                    self._playwright_cm.__exit__(None, None, None)
                except Exception:
                    pass
                self._playwright_cm = None
            if self._profile_dir is not None:
                shutil.rmtree(self._profile_dir, ignore_errors=True)
                self._profile_dir = None

    def _call_on_session_thread(self, func: Any, *args: Any, **kwargs: Any) -> Any:
        if self._executor is None:
            return func(*args, **kwargs)
        return self._executor.submit(func, *args, **kwargs).result()

    def __enter__(self) -> MotionBrowserSession:
        if not _has_running_loop():
            return self._enter_sync()
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="vf-motion-browser",
        )
        try:
            return self._executor.submit(self._enter_sync).result()
        except BaseException:
            self._executor.shutdown(wait=True)
            self._executor = None
            raise

    def __exit__(self, *_exc: Any) -> bool:
        executor = self._executor
        try:
            if executor is None:
                self._exit_sync()
            else:
                executor.submit(self._exit_sync).result()
        finally:
            if executor is not None:
                self._executor = None
                executor.shutdown(wait=True)
        return False


def render_html_alpha_webm(
    html_content: str,
    output_webm: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    duration_sec: float = 3.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    browser: Any = None,
) -> MediaProbe:
    """Render via worker thread when called inside an event loop."""
    if isinstance(browser, MotionBrowserSession):
        return browser._call_on_session_thread(
            _render_html_alpha_webm_sync,
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
            browser=browser.browser,
        )
    if browser is not None:
        # A shared session browser must stay on its creating thread.
        return _render_html_alpha_webm_sync(
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
            browser=browser,
        )
    import asyncio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _render_html_alpha_webm_sync(
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
        )
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(
            _render_html_alpha_webm_sync,
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
        ).result()


def _render_html_alpha_webm_sync(
    html_content: str,
    output_webm: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    duration_sec: float = 3.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    browser: Any = None,
    cancel_event: threading.Event | None = None,
) -> MediaProbe:
    """Render HTML frames to an atomic VP9 yuva420p WebM with real alpha."""
    browser_path: Path | None = None
    if browser is None:
        browser_path = find_windows_browser()
        if browser_path is None:
            raise CoreMediaError(
                "local Edge/Chrome browser not found",
                code="browser_not_found",
            )
    if width <= 0 or height <= 0 or fps <= 0 or duration_sec <= 0:
        raise ValueError("invalid_render_size")
    effective_fps = min(int(fps), 30)
    dest = Path(output_webm).expanduser()
    if dest.suffix.lower() != ".webm":
        dest = dest.with_suffix(".webm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.tmp.webm"
    )
    total_frames = max(1, int(round(duration_sec * effective_fps)))
    budget = _render_budget(total_frames, timeout_sec)
    deadline = time.monotonic() + budget
    progress = TaskProgress(
        progress_dir if progress_dir is not None else dest.parent,
        "motion_render",
        total_frames,
    )
    progress.update(0, "motion_render_start")

    def _check_deadline() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise MotionRenderError("motion_render_cancelled")
        if time.monotonic() > deadline:
            raise TimeoutError("motion_render_timeout")

    ffmpeg = find_ffmpeg()
    page: Any = None
    process: subprocess.Popen[bytes] | None = None
    profile_dir: Path | None = None
    stderr_file: Any = None
    stderr_path: Path | None = None
    try:
        from contextlib import nullcontext

        from playwright.sync_api import sync_playwright

        owns_browser = browser is None
        playwright_cm = (
            sync_playwright() if owns_browser else nullcontext()
        )
        with playwright_cm as playwright:
            if owns_browser:
                assert browser_path is not None
                profile_dir = Path(
                    tempfile.mkdtemp(prefix="vf-motion-profile-")
                )
                browser = _launch_browser(
                    playwright,
                    browser_path,
                    user_data_dir=profile_dir,
                )
            try:
                _check_deadline()
                page = browser.new_page(
                    viewport={"width": int(width), "height": int(height)}
                )
                page.set_default_timeout(15000)
                page.set_content(
                    html_content,
                    wait_until="domcontentloaded",
                )
                stderr_file = tempfile.NamedTemporaryFile(
                    mode="wb",
                    delete=False,
                    dir=dest.parent,
                    prefix=f".{dest.stem}.",
                    suffix=".stderr.log",
                )
                stderr_path = Path(stderr_file.name)
                process = subprocess.Popen(
                    [
                        ffmpeg,
                        "-y",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "png",
                        "-r",
                        str(int(effective_fps)),
                        "-i",
                        "-",
                        "-c:v",
                        "libvpx-vp9",
                        "-pix_fmt",
                        "yuva420p",
                        "-auto-alt-ref",
                        "0",
                        "-lag-in-frames",
                        "0",
                        "-row-mt",
                        "1",
                        "-cpu-used",
                        "4",
                        "-deadline",
                        "good",
                        "-b:v",
                        "0",
                        "-crf",
                        "28",
                        str(temporary),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr_file,
                    start_new_session=True,
                )
                assert process.stdin is not None
                progress_step = min(
                    10, max(1, total_frames // 10)
                )
                last_progress_at = time.monotonic()
                for frame in range(total_frames):
                    _check_deadline()
                    now = time.monotonic()
                    if frame % progress_step == 0 or (
                        now - last_progress_at >= 1.0
                    ):
                        progress.update(frame, f"frame {frame + 1}")
                        last_progress_at = now
                    page.evaluate(
                        "t => window.__vfSetTime(t)",
                        frame / float(effective_fps),
                    )
                    png = page.screenshot(
                        type="png",
                        omit_background=True,
                    )
                    process.stdin.write(png)
                _check_deadline()
                progress.update(total_frames, "encoding webm")
                process.stdin.close()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("motion_render_timeout")
                try:
                    return_code = process.wait(timeout=remaining)
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError(
                        "motion_render_timeout"
                    ) from exc
                progress.done("motion_render_done")
                stderr_tail = b""
                if return_code != 0 and stderr_path is not None:
                    stderr_file.close()
                    stderr_tail = stderr_path.read_bytes()[-500:]
                if return_code != 0:
                    raise CoreMediaError(
                        "alpha webm encode failed: "
                        + stderr_tail.decode(
                            "utf-8", errors="replace"
                        )[-500:],
                        code="ffmpeg_failed",
                    )
            finally:
                if owns_browser:
                    try:
                        browser.close()
                    except Exception:
                        pass
        probe = probe_media(temporary)
        if not probe.has_video or not probe_webm_has_alpha(temporary):
            raise MotionRenderError(
                "motion_webm_missing_alpha",
                "alpha webm encode failed alpha verification: "
                f"{temporary}",
            )
        temporary.replace(dest)
        return probe_media(dest)
    finally:
        if page is not None:
            try:
                page.close()
            except Exception:
                pass
        _kill_process_tree(process)
        if stderr_file is not None:
            try:
                stderr_file.close()
            except Exception:
                pass
        if stderr_path is not None:
            stderr_path.unlink(missing_ok=True)
        if profile_dir is not None:
            shutil.rmtree(profile_dir, ignore_errors=True)
        temporary.unlink(missing_ok=True)


@dataclass
class HtmlBatchRenderJob:
    """One HTML graphic in a persistent-browser batch render."""

    html_content: str
    output_webm: Path
    asset_id: str = ""
    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration_sec: float = 3.0


def _emit_batch_progress(callback: Any, event: dict[str, Any]) -> None:
    if callback is None:
        return
    try:
        callback(event)
    except Exception:  # noqa: BLE001 - progress is best-effort
        pass


def _batch_sync(
    jobs: list[HtmlBatchRenderJob],
    shared_browser: Any,
    *,
    per_item_timeout_sec: float,
    cancel_event: threading.Event | None,
    progress_callback: Any,
) -> tuple[dict[str, MediaProbe], dict[str, BaseException]]:
    probes: dict[str, MediaProbe] = {}
    errors: dict[str, BaseException] = {}
    session: MotionBrowserSession | None = None
    browser = shared_browser
    if browser is None:
        session = MotionBrowserSession()
        session.__enter__()
        browser = session.browser
    try:
        for index, job in enumerate(jobs):
            key = job.asset_id or str(index)
            if cancel_event is not None and cancel_event.is_set():
                errors[key] = MotionRenderError(
                    "motion_render_cancelled"
                )
                _emit_batch_progress(
                    progress_callback,
                    {
                        "type": "item_error",
                        "index": index,
                        "asset_id": job.asset_id,
                        "error": "motion_render_cancelled",
                    },
                )
                continue
            _emit_batch_progress(
                progress_callback,
                {
                    "type": "item_started",
                    "index": index,
                    "asset_id": job.asset_id,
                    "output": str(job.output_webm),
                },
            )
            started = time.monotonic()
            try:
                probe = _render_html_alpha_webm_sync(
                    job.html_content,
                    job.output_webm,
                    width=int(job.width),
                    height=int(job.height),
                    fps=int(job.fps),
                    duration_sec=float(job.duration_sec),
                    timeout_sec=float(per_item_timeout_sec),
                    browser=browser,
                    cancel_event=cancel_event,
                )
                probes[key] = probe
                _emit_batch_progress(
                    progress_callback,
                    {
                        "type": "item_done",
                        "index": index,
                        "asset_id": job.asset_id,
                        "elapsed_sec": round(
                            time.monotonic() - started, 3
                        ),
                    },
                )
            except BaseException as exc:  # noqa: BLE001 - per-item isolation
                errors[key] = exc
                _emit_batch_progress(
                    progress_callback,
                    {
                        "type": "item_error",
                        "index": index,
                        "asset_id": job.asset_id,
                        "error": str(exc),
                    },
                )
    finally:
        if session is not None:
            session.__exit__(None, None, None)
    return probes, errors


def render_html_alpha_webm_batch(
    jobs: list[HtmlBatchRenderJob],
    *,
    per_item_timeout_sec: float = 120.0,
    cancel_event: threading.Event | None = None,
    progress_callback: Any = None,
    browser: Any = None,
) -> tuple[dict[str, MediaProbe], dict[str, BaseException]]:
    """Render a batch reusing ONE Chromium for the whole lote.

    Returns ``(probes, errors)`` keyed by ``asset_id`` (or index).
    Honors ``per_item_timeout_sec`` and ``cancel_event`` per item;
    the shared browser must stay on its creating thread (pass a
    ``MotionBrowserSession`` to reuse an already-open browser).
    """
    if isinstance(browser, MotionBrowserSession):
        return browser._call_on_session_thread(
            _batch_sync,
            jobs,
            browser.browser,
            per_item_timeout_sec=per_item_timeout_sec,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
    if browser is not None:
        return _batch_sync(
            jobs,
            browser,
            per_item_timeout_sec=per_item_timeout_sec,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
    if _has_running_loop():
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(
                _batch_sync,
                jobs,
                None,
                per_item_timeout_sec=per_item_timeout_sec,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
            ).result()
    return _batch_sync(
        jobs,
        None,
        per_item_timeout_sec=per_item_timeout_sec,
        cancel_event=cancel_event,
        progress_callback=progress_callback,
    )


def capture_web_scroll_mp4(
    url: str,
    output_mp4: Path,
    *,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    duration_sec: float = 5.0,
    scroll_speed_px_s: float = 120.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
) -> MediaProbe:
    """Capture scrolling via worker thread inside event loops."""
    import asyncio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _capture_web_scroll_mp4_sync(
            url,
            output_mp4,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            scroll_speed_px_s=scroll_speed_px_s,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
        )
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(
            _capture_web_scroll_mp4_sync,
            url,
            output_mp4,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            scroll_speed_px_s=scroll_speed_px_s,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
        ).result()


def _capture_web_scroll_mp4_sync(
    url: str,
    output_mp4: Path,
    *,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    duration_sec: float = 5.0,
    scroll_speed_px_s: float = 120.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
) -> MediaProbe:
    """Capture a scrolling web page screenshot sequence to MP4."""
    browser_path = find_windows_browser()
    if browser_path is None:
        raise CoreMediaError(
            "local Edge/Chrome browser not found",
            code="browser_not_found",
        )
    if width <= 0 or height <= 0 or fps <= 0 or duration_sec <= 0:
        raise ValueError("invalid_render_size")
    dest = Path(output_mp4).expanduser()
    if dest.suffix.lower() != ".mp4":
        dest = dest.with_suffix(".mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.tmp.mp4"
    )
    total_frames = max(1, int(round(duration_sec * fps)))
    budget = _render_budget(total_frames, timeout_sec)
    deadline = time.monotonic() + budget
    progress = TaskProgress(
        progress_dir if progress_dir is not None else dest.parent,
        "motion_capture",
        total_frames,
    )
    progress.update(0, "motion_capture_start")

    def _check_deadline() -> None:
        if time.monotonic() > deadline:
            raise TimeoutError("motion_render_timeout")

    ffmpeg = find_ffmpeg()
    process: subprocess.Popen[bytes] | None = None
    profile_dir = Path(tempfile.mkdtemp(prefix="vf-motion-profile-"))
    stderr_file: Any = None
    stderr_path: Path | None = None
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = _launch_browser(
                playwright,
                browser_path,
                user_data_dir=profile_dir,
            )
            try:
                _check_deadline()
                page = browser.new_page(
                    viewport={"width": int(width), "height": int(height)}
                )
                page.set_default_timeout(15000)
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                stderr_file = tempfile.NamedTemporaryFile(
                    mode="wb",
                    delete=False,
                    dir=dest.parent,
                    prefix=f".{dest.stem}.",
                    suffix=".stderr.log",
                )
                stderr_path = Path(stderr_file.name)
                process = subprocess.Popen(
                    [
                        ffmpeg,
                        "-y",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "png",
                        "-r",
                        str(int(fps)),
                        "-i",
                        "-",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-pix_fmt",
                        "yuv420p",
                        str(temporary),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr_file,
                    start_new_session=True,
                )
                assert process.stdin is not None
                for frame in range(total_frames):
                    _check_deadline()
                    progress.update(frame, f"frame {frame + 1}")
                    moment = frame / float(fps)
                    page.evaluate(
                        "y => window.scrollTo(0, y)",
                        float(scroll_speed_px_s) * moment,
                    )
                    png = page.screenshot(type="png")
                    process.stdin.write(png)
                _check_deadline()
                progress.update(total_frames, "encoding mp4")
                process.stdin.close()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("motion_render_timeout")
                try:
                    return_code = process.wait(timeout=remaining)
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError(
                        "motion_render_timeout"
                    ) from exc
                progress.done("motion_capture_done")
                stderr_tail = b""
                if return_code != 0 and stderr_path is not None:
                    stderr_file.close()
                    stderr_tail = stderr_path.read_bytes()[-500:]
                if return_code != 0:
                    raise CoreMediaError(
                        "web scroll encode failed: "
                        + stderr_tail.decode(
                            "utf-8", errors="replace"
                        )[-500:],
                        code="ffmpeg_failed",
                    )
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
        probe = probe_media(temporary)
        if not probe.has_video:
            raise ValueError("invalid_scroll_mp4")
        temporary.replace(dest)
        return probe_media(dest)
    finally:
        _kill_process_tree(process)
        if stderr_file is not None:
            try:
                stderr_file.close()
            except Exception:
                pass
        if stderr_path is not None:
            stderr_path.unlink(missing_ok=True)
        shutil.rmtree(profile_dir, ignore_errors=True)
        temporary.unlink(missing_ok=True)


def _worker_main(argv: list[str]) -> int:
    """Render one graphic in an isolated subprocess (``--worker``)."""
    if len(argv) != 2 or argv[0] != "--worker":
        print(
            "usage: python -m vf_motion.renderer --worker <job.json>",
            file=sys.stderr,
        )
        return 2
    spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    _render_html_alpha_webm_sync(
        str(spec["html_content"]),
        Path(str(spec["output_webm"])),
        width=int(spec["width"]),
        height=int(spec["height"]),
        fps=int(spec["fps"]),
        duration_sec=float(spec["duration_sec"]),
        timeout_sec=(
            float(spec["timeout_sec"])
            if spec.get("timeout_sec") is not None
            else None
        ),
    )
    return 0


def render_html_alpha_webm_isolated(
    html_content: str,
    output_webm: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    duration_sec: float = 3.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
) -> MediaProbe:
    """Render via a killable subprocess worker with a hard deadline.

    The worker owns its browser and FFmpeg child processes; on
    timeout the whole tree is killed via ``kill_process_tree`` so
    no Chromium/FFmpeg orphan survives.
    """
    if width <= 0 or height <= 0 or fps <= 0 or duration_sec <= 0:
        raise ValueError("invalid_render_size")
    dest = Path(output_webm).expanduser()
    if dest.suffix.lower() != ".webm":
        dest = dest.with_suffix(".webm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    effective_fps = min(int(fps), 30)
    total_frames = max(1, int(round(float(duration_sec) * effective_fps)))
    budget = (
        float(timeout_sec)
        if timeout_sec is not None
        else compute_task_timeout(
            total_frames,
            base_sec=40,
            per_unit_sec=0.6,
            max_sec=180,
        )
    )
    with tempfile.TemporaryDirectory(prefix="vf-motion-worker-") as raw:
        spec_path = Path(raw) / "job.json"
        stderr_path = Path(raw) / "worker.stderr.log"
        spec_path.write_text(
            json.dumps(
                {
                    "html_content": html_content,
                    "output_webm": str(dest),
                    "width": int(width),
                    "height": int(height),
                    "fps": int(fps),
                    "duration_sec": float(duration_sec),
                    "timeout_sec": budget,
                }
            ),
            encoding="utf-8",
        )
        with open(stderr_path, "wb") as stderr_file:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "vf_motion.renderer",
                    "--worker",
                    str(spec_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=stderr_file,
                start_new_session=True,
            )
            try:
                return_code = process.wait(timeout=budget)
            except subprocess.TimeoutExpired as exc:
                kill_process_tree(process)
                raise TimeoutError("motion_render_timeout") from exc
        if return_code != 0:
            tail = stderr_path.read_bytes()[-2000:].decode(
                "utf-8", errors="replace"
            )
            if "motion_render_timeout" in tail:
                raise TimeoutError("motion_render_timeout")
            raise CoreMediaError(
                "motion_render_worker_failed: " + tail[-500:],
                code="motion_render_failed",
            )
    if not dest.is_file():
        raise CoreMediaError(
            "motion_render_worker_failed: output missing",
            code="motion_render_failed",
        )
    return probe_media(dest)


if __name__ == "__main__":
    raise SystemExit(_worker_main(sys.argv[1:]))
````

## File: vf-motion/src/vf_motion/setup_local.py
````python
"""Register vf-motion in a local OpenCode workspace, never globally."""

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

_SERVER_NAME = "vf-motion"
_GUIDE_FILENAME = "VF_MOTION_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-motion")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-motion-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-motion MCP server in ``target_dir/opencode.json``."""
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

## File: vf-motion/src/vf_motion/subject_matte.py
````python
"""Presenter foreground alpha extraction for text-behind effects."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from importlib.machinery import PathFinder
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from PIL import Image, ImageFilter
from vf_core.ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    probe_media,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)
from vf_core.ffmpeg import kill_process_tree as _kill_process_tree
from vf_core.progress import TaskProgress
from vf_core.workspace import write_text_atomic

_MODEL_FILENAME = "u2net_human_seg.onnx"


def _model_cache_path() -> Path:
    env_home = os.environ.get("U2NET_HOME")
    if env_home:
        return Path(env_home).expanduser() / _MODEL_FILENAME
    return Path.home() / ".u2net" / _MODEL_FILENAME

SegmentFrameFn = Callable[[np.ndarray], Any]
MatteProgressCallback = Callable[[int, int, str], None]


def _emit_matte_progress(
    callback: MatteProgressCallback | None,
    current: int,
    total: int,
    message: str,
) -> None:
    if callback is None:
        return
    try:
        callback(int(current), int(total), str(message))
    except Exception:  # noqa: BLE001 - progress is best-effort
        return


def _rembg_available() -> bool:
    if importlib.util.find_spec("rembg") is not None:
        return True
    extra_paths = [
        entry
        for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep)
        if entry
    ]
    if not extra_paths:
        return False
    return PathFinder.find_spec("rembg", extra_paths) is not None


def matte_model_cached() -> bool:
    """True when the u2net_human_seg weights are already on disk."""
    return _model_cache_path().is_file()


def _default_segment_fn(
    *,
    init_timeout_sec: float = 45.0,
) -> SegmentFrameFn:
    from concurrent.futures import ThreadPoolExecutor

    def _create_session() -> Any:
        try:
            import rembg
        except ImportError as exc:
            raise RuntimeError("matte_dependency_missing") from exc
        return rembg.new_session("u2net_human_seg")

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        session = executor.submit(_create_session).result(
            timeout=float(init_timeout_sec)
        )
    except TimeoutError as exc:
        raise TimeoutError("matte_timeout") from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    def segment(frame_rgb: np.ndarray) -> np.ndarray:
        import rembg

        result = rembg.remove(
            frame_rgb,
            session=session,
            alpha_matting=False,
        )
        return _result_to_alpha(result)

    return segment


def _result_to_alpha(result: Any) -> np.ndarray:
    if isinstance(result, (bytes, bytearray)):
        from io import BytesIO

        with Image.open(BytesIO(bytes(result))) as image:
            array = np.asarray(image.convert("RGBA"))
    elif isinstance(result, Image.Image):
        array = np.asarray(result.convert("RGBA"))
    else:
        array = np.asarray(result)
    if array.ndim == 3 and array.shape[2] >= 4:
        return array[:, :, 3]
    if array.ndim == 3:
        return array[:, :, 0]
    return array


def _downscale_rgb(
    rgb: np.ndarray,
    matte_max_width: int,
) -> np.ndarray:
    if matte_max_width <= 0 or rgb.shape[1] <= matte_max_width:
        return rgb
    seg_height = max(
        1,
        int(round(rgb.shape[0] * matte_max_width / rgb.shape[1])),
    )
    return np.asarray(
        Image.fromarray(rgb).resize(
            (int(matte_max_width), seg_height),
            resample=Image.BILINEAR,
        )
    )


def _compose_rgba(
    rgb: np.ndarray,
    alpha: np.ndarray,
    feather_px: float,
) -> np.ndarray:
    original_shape = (rgb.shape[0], rgb.shape[1])
    if alpha.shape != original_shape:
        alpha = np.asarray(
            Image.fromarray(alpha.astype(np.uint8)).resize(
                (original_shape[1], original_shape[0]),
                resample=Image.BILINEAR,
            )
        )
    if feather_px > 0:
        alpha_image = Image.fromarray(alpha).filter(
            ImageFilter.GaussianBlur(radius=float(feather_px))
        )
        alpha = np.asarray(alpha_image)
    return np.dstack([rgb, alpha]).astype(np.uint8)


def _write_worker_status(status_path: Path, payload: dict[str, Any]) -> None:
    write_text_atomic(status_path, json.dumps(payload) + "\n")


def detect_face_band_y(
    video_path: Path,
    start_sec: float,
    end_sec: float,
) -> tuple[float, float]:
    """Estimate the face vertical band ``(top, bottom)`` fractions.

    Samples a few frames in ``[start_sec, end_sec]``; uses Haar
    faces when OpenCV is installed, otherwise a skin-tone row
    heuristic over ffmpeg-extracted frames. Returns ``(0.0, 0.0)``
    when no face/skin band is found (caller falls back safely).
    """
    source = Path(video_path).expanduser()
    if not source.is_file() or end_sec <= start_sec:
        return 0.0, 0.0
    sample_times = [
        start_sec + (end_sec - start_sec) * frac
        for frac in (0.25, 0.5, 0.75)
    ]
    try:
        import cv2
    except ImportError:
        cv2 = None  # type: ignore[assignment]
    if cv2 is not None:
        try:
            cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades
                + "haarcascade_frontalface_default.xml"
            )
            capture = cv2.VideoCapture(str(source))
            top_frac = 1.0
            bottom_frac = 0.0
            found = False
            for ts in sample_times:
                capture.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
                ok, frame = capture.read()
                if not ok or frame is None:
                    continue
                height = frame.shape[0]
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = cascade.detectMultiScale(
                    gray,
                    scaleFactor=1.1,
                    minNeighbors=4,
                    minSize=(40, 40),
                )
                for _x, y, _w, h in faces:
                    top_frac = min(top_frac, float(y) / height)
                    bottom_frac = max(
                        bottom_frac, float(y + h) / height
                    )
                    found = True
            capture.release()
            if found:
                return (
                    round(max(0.0, top_frac), 6),
                    round(min(1.0, bottom_frac), 6),
                )
        except Exception:  # noqa: BLE001 - detection is best-effort
            pass
    # Fallback: skin-tone row density over extracted frames.
    try:
        from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
    except Exception:  # noqa: BLE001
        return 0.0, 0.0
    top_frac = 1.0
    bottom_frac = 0.0
    found = False
    with tempfile.TemporaryDirectory(
        prefix="vf_motion_faceband_"
    ) as raw:
        frames_dir = Path(raw)
        for idx, ts in enumerate(sample_times):
            frame_path = frames_dir / f"f{idx}.png"
            try:
                run_ffmpeg_safe(
                    [
                        find_ffmpeg(),
                        "-y",
                        "-ss",
                        f"{ts:.3f}",
                        "-i",
                        str(source),
                        "-frames:v",
                        "1",
                        "-vf",
                        "scale=480:-2",
                        str(frame_path),
                    ],
                    timeout=30.0,
                    stage="vf_motion_faceband",
                )
            except Exception:  # noqa: BLE001 - best-effort sampling
                continue
            if not frame_path.is_file():
                continue
            with Image.open(frame_path) as image:
                ycbcr = np.asarray(
                    image.convert("YCbCr"), dtype=np.int16
                )
            if ycbcr.ndim != 3 or ycbcr.shape[0] == 0:
                continue
            height, width = ycbcr.shape[:2]
            cb = ycbcr[:, :, 1]
            cr = ycbcr[:, :, 2]
            skin = (
                (cr >= 133)
                & (cr <= 173)
                & (cb >= 77)
                & (cb <= 127)
            )
            row_frac = skin.mean(axis=1)
            rows = [
                i for i, frac in enumerate(row_frac) if frac > 0.05
            ]
            if rows:
                found = True
                top_frac = min(top_frac, rows[0] / height)
                bottom_frac = max(
                    bottom_frac, (rows[-1] + 1) / height
                )
    if not found:
        return 0.0, 0.0
    return (
        round(max(0.0, top_frac), 6),
        round(min(1.0, bottom_frac), 6),
    )



def _matte_worker_main(argv: list[str]) -> int:
    """Subprocess worker: segment frames with rembg, one alpha PNG each."""
    parser = argparse.ArgumentParser(prog="vf_motion.subject_matte")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--frames-dir", required=True)
    parser.add_argument("--alphas-dir", required=True)
    parser.add_argument("--status-file", required=True)
    parser.add_argument("--max-width", type=int, default=640)
    parser.add_argument("--allow-download", action="store_true")
    args = parser.parse_args(argv)
    frames_dir = Path(args.frames_dir)
    alphas_dir = Path(args.alphas_dir)
    status_path = Path(args.status_file)
    alphas_dir.mkdir(parents=True, exist_ok=True)
    frame_files = sorted(frames_dir.glob("frame*.png"))
    _write_worker_status(
        status_path,
        {"stage": "init", "current": 0, "total": len(frame_files)},
    )
    try:
        import rembg
    except ImportError:
        print("matte_dependency_missing", file=sys.stderr, flush=True)
        return 2
    if not args.allow_download and not matte_model_cached():
        print("matte_model_not_cached", file=sys.stderr, flush=True)
        return 3
    session = rembg.new_session("u2net_human_seg")
    _write_worker_status(
        status_path,
        {"stage": "segment", "current": 0, "total": len(frame_files)},
    )
    for index, frame_path in enumerate(frame_files):
        with Image.open(frame_path) as image:
            rgb = np.asarray(image.convert("RGB"))
        seg_rgb = _downscale_rgb(rgb, int(args.max_width))
        result = rembg.remove(
            seg_rgb,
            session=session,
            alpha_matting=False,
        )
        alpha = _normalize_alpha(
            _result_to_alpha(result),
            (seg_rgb.shape[0], seg_rgb.shape[1]),
        )
        Image.fromarray(alpha).save(
            alphas_dir / frame_path.name, format="PNG"
        )
        _write_worker_status(
            status_path,
            {
                "stage": "segment",
                "current": index + 1,
                "total": len(frame_files),
            },
        )
    return 0


def matte_health_check(
    *,
    smoke_test: bool = False,
    timeout_sec: float = 15.0,
) -> dict[str, Any]:
    """Report matte availability/cache without ever downloading weights."""
    rembg_ok = importlib.util.find_spec("rembg") is not None
    onnx_ok = importlib.util.find_spec("onnxruntime") is not None
    model_path = _model_cache_path()
    model_cached = model_path.is_file()
    deps_ok = bool(rembg_ok and onnx_ok)
    payload: dict[str, Any] = {
        "ok": bool(deps_ok and model_cached),
        "deps_ok": deps_ok,
        "rembg_available": rembg_ok,
        "onnxruntime_available": onnx_ok,
        "model_cached": model_cached,
        "model_path": str(model_path),
        "smoke_tested": False,
    }
    if not smoke_test:
        return payload
    if not (rembg_ok and onnx_ok and model_cached):
        payload["smoke_error"] = "matte_not_ready"
        return payload
    from concurrent.futures import ThreadPoolExecutor

    def _smoke() -> np.ndarray:
        segment = _default_segment_fn()
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        return np.asarray(segment(frame))

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        alpha = executor.submit(_smoke).result(timeout=float(timeout_sec))
    except TimeoutError:
        payload["smoke_error"] = "matte_timeout"
        return payload
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        payload["smoke_error"] = f"{type(exc).__name__}: {exc}"
        return payload
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    payload["smoke_tested"] = True
    payload["ok"] = bool(alpha.size > 0)
    return payload


def _normalize_alpha(raw: Any, shape: tuple[int, int]) -> np.ndarray:
    array = np.asarray(raw)
    if array.ndim == 3 and array.shape[2] >= 4:
        array = array[:, :, 3]
    elif array.ndim == 3:
        array = array[:, :, 0]
    if array.shape != shape:
        image = Image.fromarray(array.astype(np.uint8))
        image = image.resize(
            (shape[1], shape[0]), resample=Image.BILINEAR
        )
        array = np.asarray(image)
    if array.dtype != np.uint8:
        scaled = np.clip(array.astype(np.float64), 0.0, 1.0)
        array = (scaled * 255).astype(np.uint8)
    return array


def _segment_frames_via_worker(
    frame_files: Sequence[Path],
    rgba_dir: Path,
    *,
    feather_px: float,
    matte_max_width: int,
    deadline: float | None,
    progress: TaskProgress | None,
    init_timeout_sec: float,
    allow_download: bool,
    progress_callback: MatteProgressCallback | None = None,
) -> None:
    work_root = rgba_dir.parent / "matte_worker"
    frames_dir = work_root / "frames"
    alphas_dir = work_root / "alphas"
    frames_dir.mkdir(parents=True, exist_ok=True)
    alphas_dir.mkdir(parents=True, exist_ok=True)
    for index, frame_path in enumerate(frame_files):
        shutil.copyfile(
            frame_path, frames_dir / f"frame{index:06d}.png"
        )
    status_path = work_root / "status.json"
    command = [
        sys.executable,
        "-m",
        "vf_motion.subject_matte",
        "--worker",
        "--frames-dir",
        str(frames_dir),
        "--alphas-dir",
        str(alphas_dir),
        "--status-file",
        str(status_path),
        "--max-width",
        str(int(matte_max_width)),
    ]
    if allow_download:
        command.append("--allow-download")
    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.PIPE,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        popen_kwargs["start_new_session"] = True
    process = subprocess.Popen(command, **popen_kwargs)
    started = time.monotonic()
    last_callback_state: tuple[str, int] | None = None
    try:
        while True:
            now = time.monotonic()
            if deadline is not None and now > deadline:
                _kill_process_tree(process)
                raise TimeoutError("matte_timeout")
            stage = ""
            current = 0
            try:
                status = json.loads(
                    status_path.read_text(encoding="utf-8")
                )
                if isinstance(status, dict):
                    stage = str(status.get("stage") or "")
                    current = int(status.get("current") or 0)
            except (OSError, ValueError, json.JSONDecodeError):
                pass
            if progress is not None:
                progress.update(current, f"matte worker {stage}")
            state = (stage, current)
            if state != last_callback_state:
                last_callback_state = state
                _emit_matte_progress(
                    progress_callback,
                    current,
                    len(frame_files),
                    f"matte worker {stage}",
                )
            if (
                stage == "init"
                and now - started > float(init_timeout_sec)
            ):
                _kill_process_tree(process)
                raise TimeoutError("matte_timeout")
            if process.poll() is not None:
                break
            time.sleep(0.05)
    finally:
        if process.poll() is None:
            _kill_process_tree(process)
    stderr_text = ""
    try:
        _out, stderr_bytes = process.communicate(timeout=10)
        stderr_text = (stderr_bytes or b"").decode(
            "utf-8", errors="replace"
        )
    except subprocess.TimeoutExpired:
        _kill_process_tree(process)
    if process.returncode != 0:
        if "matte_dependency_missing" in stderr_text:
            raise RuntimeError("matte_dependency_missing")
        if "matte_model_not_cached" in stderr_text:
            raise FileNotFoundError("matte_model_not_cached")
        raise RuntimeError(
            f"matte_worker_failed: {stderr_text.strip()[-500:]}"
        )
    for index, frame_path in enumerate(frame_files):
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("matte_timeout")
        if progress is not None:
            progress.update(index, f"matte frame {index + 1}")
        _emit_matte_progress(
            progress_callback,
            index + 1,
            len(frame_files),
            f"matte frame {index + 1}",
        )
        with Image.open(frame_path) as image:
            rgb = np.asarray(image.convert("RGB"))
        alpha_path = alphas_dir / f"frame{index:06d}.png"
        with Image.open(alpha_path) as alpha_image:
            alpha = np.asarray(alpha_image.convert("L"))
        rgba = _compose_rgba(rgb, alpha, feather_px)
        Image.fromarray(rgba, mode="RGBA").save(
            rgba_dir / f"frame{index:06d}.png",
            format="PNG",
        )


def _segment_frames_to_rgba(
    frame_files: Sequence[Path],
    rgba_dir: Path,
    *,
    segment: SegmentFrameFn | None,
    feather_px: float,
    matte_max_width: int = 640,
    deadline: float | None = None,
    progress: TaskProgress | None = None,
    init_timeout_sec: float = 45.0,
    allow_download: bool = False,
    progress_callback: MatteProgressCallback | None = None,
) -> None:
    if segment is None:
        _segment_frames_via_worker(
            frame_files,
            rgba_dir,
            feather_px=feather_px,
            matte_max_width=matte_max_width,
            deadline=deadline,
            progress=progress,
            init_timeout_sec=init_timeout_sec,
            allow_download=allow_download,
            progress_callback=progress_callback,
        )
        return
    for index, frame_path in enumerate(frame_files):
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("matte_timeout")
        if progress is not None:
            progress.update(index, f"matte frame {index + 1}")
        _emit_matte_progress(
            progress_callback,
            index + 1,
            len(frame_files),
            f"matte frame {index + 1}",
        )
        with Image.open(frame_path) as image:
            rgb = np.asarray(image.convert("RGB"))
        seg_rgb = _downscale_rgb(rgb, matte_max_width)
        alpha = _normalize_alpha(
            segment(seg_rgb),
            (seg_rgb.shape[0], seg_rgb.shape[1]),
        )
        rgba = _compose_rgba(rgb, alpha, feather_px)
        Image.fromarray(rgba, mode="RGBA").save(
            rgba_dir / f"frame{index:06d}.png",
            format="PNG",
        )


def _encode_alpha_webm(
    ffmpeg: str,
    rgba_dir: Path,
    temporary: Path,
    *,
    fps: int,
    timeout: float = 300.0,
) -> None:
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-framerate",
            str(int(fps)),
            "-i",
            str(rgba_dir / "frame%06d.png"),
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(temporary),
        ],
        timeout=float(timeout),
        stage="vf_motion_matte_encode",
    )


def _extract_frames(
    ffmpeg: str,
    source: Path,
    start_sec: float,
    duration_sec: float,
    frames_dir: Path,
    *,
    fps: int,
    timeout: float = 300.0,
) -> list[Path]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{max(0.0, float(start_sec)):.6f}",
            "-t",
            f"{float(duration_sec):.6f}",
            "-i",
            str(source),
            "-vf",
            f"fps={int(fps)}",
            str(frames_dir / "frame%06d.png"),
        ],
        timeout=float(timeout),
        stage="vf_motion_matte_frames",
    )
    return sorted(frames_dir.glob("frame*.png"))


def _finish_alpha_webm(
    temporary: Path,
    dest: Path,
) -> MediaProbe:
    probe = probe_media(temporary)
    if not probe.has_video or not probe_webm_has_alpha(temporary):
        raise ValueError("invalid_alpha_webm")
    temporary.replace(dest)
    return probe_media(dest)


def render_foreground_alpha_webm(
    source_video: Path,
    source_start_sec: float,
    duration_sec: float,
    output_webm: Path,
    *,
    fps: int = 30,
    max_duration_sec: float = 8.0,
    feather_px: float = 1.5,
    segment_frame_fn: SegmentFrameFn | None = None,
    timeout_sec: float | None = None,
    init_timeout_sec: float = 45.0,
    matte_max_width: int = 640,
    progress_dir: Path | None = None,
    allow_matte_download: bool = False,
    progress_callback: MatteProgressCallback | None = None,
) -> MediaProbe:
    """Render only [start, start+duration] of the presenter with alpha."""
    if duration_sec > max_duration_sec:
        raise ValueError("matte_window_too_long")
    if duration_sec <= 0 or fps <= 0:
        raise ValueError("invalid_matte_duration")
    source = Path(source_video).expanduser()
    if not source.is_file():
        raise FileNotFoundError("video_not_found")
    effective_fps = min(int(fps), 15)
    expected_frames = max(1, int(round(duration_sec * effective_fps)))
    budget = (
        float(timeout_sec)
        if timeout_sec is not None
        else min(600.0, max(180.0, expected_frames * 2.5))
    )
    deadline = time.monotonic() + budget
    if segment_frame_fn is None and not _rembg_available():
        raise RuntimeError("matte_dependency_missing")
    if (
        segment_frame_fn is None
        and not allow_matte_download
        and not matte_model_cached()
    ):
        raise FileNotFoundError("matte_model_not_cached")
    segment = segment_frame_fn
    dest = Path(output_webm).expanduser()
    if dest.suffix.lower() != ".webm":
        dest = dest.with_suffix(".webm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    progress = TaskProgress(
        progress_dir if progress_dir is not None else dest.parent,
        "matte",
        expected_frames,
    )
    progress.update(0, "matte_start")
    _emit_matte_progress(
        progress_callback, 0, expected_frames, "matte_start"
    )

    def _remaining() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("matte_timeout")
        return remaining

    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.tmp.webm"
    )
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(
            prefix="vf_motion_matte_"
        ) as raw_dir:
            work_dir = Path(raw_dir)
            frames_dir = work_dir / "frames"
            rgba_dir = work_dir / "rgba"
            rgba_dir.mkdir()
            frame_files = _extract_frames(
                ffmpeg,
                source,
                float(source_start_sec),
                float(duration_sec),
                frames_dir,
                fps=effective_fps,
                timeout=_remaining(),
            )
            if not frame_files:
                raise ValueError("invalid_matte_source")
            _segment_frames_to_rgba(
                frame_files,
                rgba_dir,
                segment=segment,
                feather_px=feather_px,
                matte_max_width=int(matte_max_width),
                deadline=deadline,
                progress=progress,
                init_timeout_sec=init_timeout_sec,
                allow_download=allow_matte_download,
                progress_callback=progress_callback,
            )
            _encode_alpha_webm(
                ffmpeg,
                rgba_dir,
                temporary,
                fps=effective_fps,
                timeout=_remaining(),
            )
        progress.done("matte_done")
        _emit_matte_progress(
            progress_callback,
            len(frame_files),
            len(frame_files),
            "matte_done",
        )
        return _finish_alpha_webm(temporary, dest)
    except CoreMediaError as exc:
        raise ValueError("invalid_matte_source") from exc
    finally:
        temporary.unlink(missing_ok=True)


def _segment_bounds(segment: Any) -> tuple[float, float] | None:
    if isinstance(segment, dict):
        getter = segment.get
    else:
        getter = lambda key: getattr(segment, key, None)  # noqa: E731
    try:
        start = float(getter("source_start_sec"))
        end = float(getter("source_end_sec"))
    except (TypeError, ValueError):
        return None
    if end <= start or start < 0:
        return None
    return start, end


def render_foreground_alpha_webm_from_segments(
    source_video: Path,
    source_segments: Sequence[Any],
    output_webm: Path,
    *,
    fps: int = 30,
    max_duration_sec: float = 8.0,
    feather_px: float = 1.5,
    segment_frame_fn: SegmentFrameFn | None = None,
    timeout_sec: float | None = None,
    init_timeout_sec: float = 45.0,
    matte_max_width: int = 640,
    progress_dir: Path | None = None,
    allow_matte_download: bool = False,
    progress_callback: MatteProgressCallback | None = None,
) -> MediaProbe:
    """Matte the presenter by stitching real BaseTimeline source segments.

    ``source_segments`` comes from
    ``vf_core.envelope.map_edited_window_to_source``; frames are
    extracted per segment in order, so the alpha track stays frame
    synchronized with the edited (mode ``2b``) timeline across cuts.
    """
    if fps <= 0:
        raise ValueError("invalid_matte_duration")
    bounds = [
        value
        for value in (_segment_bounds(segment) for segment in source_segments)
        if value is not None
    ]
    total_duration = sum(end - start for start, end in bounds)
    if total_duration > max_duration_sec:
        raise ValueError("matte_window_too_long")
    if total_duration <= 0:
        raise ValueError("invalid_matte_duration")
    source = Path(source_video).expanduser()
    if not source.is_file():
        raise FileNotFoundError("video_not_found")
    effective_fps = min(int(fps), 15)
    expected_frames = max(
        1, int(round(total_duration * effective_fps))
    )
    budget = (
        float(timeout_sec)
        if timeout_sec is not None
        else min(600.0, max(180.0, expected_frames * 2.5))
    )
    deadline = time.monotonic() + budget
    if segment_frame_fn is None and not _rembg_available():
        raise RuntimeError("matte_dependency_missing")
    if (
        segment_frame_fn is None
        and not allow_matte_download
        and not matte_model_cached()
    ):
        raise FileNotFoundError("matte_model_not_cached")
    segment = segment_frame_fn
    dest = Path(output_webm).expanduser()
    if dest.suffix.lower() != ".webm":
        dest = dest.with_suffix(".webm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    progress = TaskProgress(
        progress_dir if progress_dir is not None else dest.parent,
        "matte",
        expected_frames,
    )
    progress.update(0, "matte_start")
    _emit_matte_progress(
        progress_callback, 0, expected_frames, "matte_start"
    )

    def _remaining() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("matte_timeout")
        return remaining

    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.tmp.webm"
    )
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(
            prefix="vf_motion_matte_segments_"
        ) as raw_dir:
            work_dir = Path(raw_dir)
            rgba_dir = work_dir / "rgba"
            rgba_dir.mkdir()
            frame_files: list[Path] = []
            for seg_index, (seg_start, seg_end) in enumerate(bounds):
                frame_files.extend(
                    _extract_frames(
                        ffmpeg,
                        source,
                        seg_start,
                        seg_end - seg_start,
                        work_dir / f"seg{seg_index:03d}",
                        fps=effective_fps,
                        timeout=_remaining(),
                    )
                )
            if not frame_files:
                raise ValueError("invalid_matte_source")
            _segment_frames_to_rgba(
                frame_files,
                rgba_dir,
                segment=segment,
                feather_px=feather_px,
                matte_max_width=int(matte_max_width),
                deadline=deadline,
                progress=progress,
                init_timeout_sec=init_timeout_sec,
                allow_download=allow_matte_download,
                progress_callback=progress_callback,
            )
            _encode_alpha_webm(
                ffmpeg,
                rgba_dir,
                temporary,
                fps=effective_fps,
                timeout=_remaining(),
            )
        progress.done("matte_done")
        _emit_matte_progress(
            progress_callback,
            len(frame_files),
            len(frame_files),
            "matte_done",
        )
        return _finish_alpha_webm(temporary, dest)
    except CoreMediaError as exc:
        raise ValueError("invalid_matte_source") from exc
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(_matte_worker_main(sys.argv[1:]))
````

## File: vf-motion/src/vf_motion/templates.py
````python
"""Deterministic offline HTML/CSS/JS templates with a virtual clock."""

from __future__ import annotations

import html
import json
import math
import re
from typing import Any

from vf_core.themes import BrandTheme, load_brand_theme

from .models import MotionTemplateKind

_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

_BASE_CSS = """
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body {
  width: 100%; height: 100%;
  background: transparent !important;
  overflow: hidden;
  font-family: Arial, Helvetica, sans-serif;
  color: #ffffff;
}
.stage { position: relative; width: 100%; height: 100%; display: flex; }
.stage.dock-right { justify-content: flex-end; align-items: center; padding-right: 48px; }
.stage.dock-left { justify-content: flex-start; align-items: center; padding-left: 48px; }
.stage.dock-top-right { justify-content: flex-end; align-items: flex-start;
  padding-top: 48px; padding-right: 48px; }
.stage.dock-top-left { justify-content: flex-start; align-items: flex-start;
  padding-top: 48px; padding-left: 48px; }
.stage.dock-bottom { justify-content: center; align-items: flex-end;
  padding-bottom: var(--vf-bottom-safe, 72px); }
.stage.dock-center { justify-content: center; align-items: center; }
.stage.dock-right > *, .stage.dock-left > * { position: relative !important;
  left: auto !important; right: auto !important; top: auto !important;
  bottom: auto !important; max-width: 38vw; }
.stage.dock-top-right > *, .stage.dock-top-left > * {
  position: relative !important; left: auto !important;
  right: auto !important; top: auto !important; bottom: auto !important;
  max-width: 36vw; }
.stage.dock-bottom > * { position: relative !important;
  left: auto !important; right: auto !important; top: auto !important;
  bottom: auto !important; max-width: 82vw; max-height: 36vh; }
.stage.dock-center > * { position: relative !important;
  left: auto !important; right: auto !important; top: auto !important;
  bottom: auto !important; max-width: 82vw; }
.stage.dock-right .quote-wrap, .stage.dock-left .quote-wrap,
.stage.dock-top-right .quote-wrap, .stage.dock-top-left .quote-wrap,
.stage.dock-bottom .quote-wrap, .stage.dock-center .quote-wrap,
.stage.dock-right .kinetic, .stage.dock-left .kinetic,
.stage.dock-top-right .kinetic, .stage.dock-top-left .kinetic,
.stage.dock-bottom .kinetic, .stage.dock-center .kinetic {
  background: rgba(15, 23, 42, 0.94); border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 18px; padding: 28px 34px;
  box-shadow: 0 12px 40px rgba(0,0,0,0.45);
}
.stage.dock-right .quote-text, .stage.dock-left .quote-text,
.stage.dock-top-right .quote-text, .stage.dock-top-left .quote-text {
  font-size: 32px !important; word-wrap: break-word; overflow-wrap: anywhere;
}
.card {
  max-width: 1580px;
  background: rgba(15, 23, 42, 0.94);
  border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 18px;
  padding: 28px 34px;
  box-shadow: 0 12px 40px rgba(0,0,0,0.45);
}
.bottom-left { position: absolute; left: 48px; bottom: 48px; }
.kpi-label { font-size: 28px; letter-spacing: 3px; text-transform: uppercase; opacity: 0.85; }
.kpi-value { font-size: 84px; font-weight: 800; line-height: 1.05; margin-top: 8px; }
.chart-title { font-size: 54px; font-weight: 800; margin-bottom: 24px; }
.chart { position: absolute; left: 64px; top: 64px; width: 82%;
  max-width: 1580px;
  background: rgba(15, 23, 42, 0.94); border-radius: 18px; padding: 30px 34px; }
.bar-row { display: flex; align-items: center; gap: 16px; margin: 14px 0; }
.bar-label { width: 220px; font-size: 30px; text-align: right; }
.bar-track { flex: 1; height: 26px; background: rgba(255,255,255,0.16);
  border-radius: 13px; overflow: hidden; }
.bar-fill { height: 100%; width: 0%; border-radius: 13px; }
.bar-value { width: 110px; font-size: 30px; font-weight: 700; }
.lower-third { position: absolute; left: 56px; bottom: 64px; display: flex; align-items: stretch; }
.lt-bar { width: 10px; border-radius: 5px; }
.lt-text { background: rgba(15, 23, 42, 0.94); padding: 18px 26px; border-radius: 0 14px 14px 0; }
.lt-name { font-size: 42px; font-weight: 800; }
.lt-role { font-size: 28px; opacity: 0.85; margin-top: 4px; }
.news-card { position: absolute; left: 56px; top: 56px; max-width: 58%; }
.news-source { display: inline-block; font-size: 26px; font-weight: 800;
  letter-spacing: 2px; padding: 8px 14px; border-radius: 8px; color: #111111; }
.news-headline { font-size: 56px; font-weight: 800; line-height: 1.15; margin-top: 16px; }
.kinetic { position: absolute; inset: 0; display: flex; flex-direction: column;
  align-items: center; justify-content: center; text-align: center; }
.kinetic-title { font-size: 96px; font-weight: 900; line-height: 0.94;
  max-width: 78vw; word-wrap: break-word; overflow-wrap: anywhere;
  text-shadow: 0 6px 30px rgba(0,0,0,0.55); }
.kinetic.top { justify-content: flex-start; padding-top: 110px; }
.kinetic.bottom { justify-content: flex-end; padding-bottom: 110px; }
.quote-mark { display: block; line-height: 0.8; margin-bottom: 12px; }
.kinetic-sub { font-size: 36px; margin-top: 18px; opacity: 0.9;
  text-shadow: 0 4px 18px rgba(0,0,0,0.55); }
.callout { position: absolute; max-width: 640px; }
.callout.top_right { top: 48px; right: 48px; }
.callout.top_left { top: 48px; left: 48px; }
.callout.bottom_center { bottom: 48px; left: 50%; }
.callout-badge { display: inline-block; font-size: 26px; font-weight: 800;
  letter-spacing: 2px; padding: 7px 12px; border-radius: 8px; color: #111111; }
.callout-text { font-size: 34px; font-weight: 700; line-height: 1.25; margin-top: 12px; }
.wide-card { position: absolute; left: 64px; top: 64px; width: 82%; max-width: 1580px; }
.kicker { font-size: 26px; letter-spacing: 3px; text-transform: uppercase;
  color: var(--vf-muted, #94A3B8); margin-bottom: 10px; }
.compare-table { width: 100%; border-collapse: collapse; font-size: 32px; margin-top: 18px; }
.compare-table th, .compare-table td { padding: 14px 16px;
  border-bottom: 1px solid var(--vf-border, rgba(148,163,184,0.25)); text-align: left; }
.compare-table td.win { background: var(--vf-accent, #38BDF8); color: #111111;
  font-weight: 800; border-radius: 10px; }
.steps { display: flex; gap: 28px; margin-top: 36px; }
.step { flex: 1; text-align: center; }
.step-dot { width: 54px; height: 54px; border-radius: 50%; margin: 0 auto 14px;
  background: var(--vf-accent, #38BDF8); }
.step.alt .step-dot { background: var(--vf-accent-2, #22D3EE); }
.step-title { font-size: 32px; font-weight: 800; }
.step-sub { font-size: 28px; opacity: 0.85; margin-top: 6px; }
.quote-wrap { position: absolute; inset: 0; display: flex; flex-direction: column;
  align-items: center; justify-content: center; text-align: center; padding: 0 10%; }
.quote-text { font-size: 54px; font-weight: 800; line-height: 1.25; }
.quote-author { font-size: 32px; font-weight: 800; margin-top: 24px; }
.quote-role { font-size: 28px; opacity: 0.85; margin-top: 6px; }
.checklist { position: absolute; top: 64px; max-width: 760px; }
.checklist.right { right: 64px; }
.checklist.left { left: 64px; }
.check-item { display: flex; gap: 14px; font-size: 34px; font-weight: 700; margin: 18px 0; }
.check-mark { color: var(--vf-accent, #38BDF8); font-weight: 900; }
.legend { display: flex; gap: 22px; flex-wrap: wrap; margin-top: 18px; font-size: 28px; }
.legend-dot { width: 16px; height: 16px; border-radius: 4px;
  display: inline-block; margin-right: 8px; }
.donut-val { font-size: 52px; font-weight: 900; text-anchor: middle; }
.donut-lab { font-size: 28px; opacity: 0.85; text-anchor: middle; }
.code-head { display: flex; justify-content: space-between;
  align-items: center; margin-bottom: 14px; }
.code-title { font-size: 28px; font-weight: 800; }
.code-lang { font-size: 26px; color: var(--vf-muted, #94A3B8);
  font-family: ui-monospace, Consolas, monospace; }
.code-body { font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 28px; line-height: 1.5; white-space: pre-wrap; }
.code-line { padding: 2px 10px; border-radius: 8px; }
.code-line.hl { background: var(--vf-accent, #38BDF8); color: #111111; }
.code-no { display: inline-block; width: 44px;
  color: var(--vf-muted, #94A3B8); }
.term-cmd { font-family: ui-monospace, Consolas, monospace; font-size: 28px;
  font-weight: 700; margin: 8px 0; }
.term-mark { color: var(--vf-accent, #38BDF8); margin-right: 12px; }
.term-out { font-family: ui-monospace, Consolas, monospace; font-size: 28px;
  opacity: 0.92; margin: 6px 0; white-space: pre-wrap; }
.term-out.first { color: var(--vf-accent-2, #22D3EE); }
.flow-label { font-size: 30px; font-weight: 800; }
.flow-sub { font-size: 26px; opacity: 0.85; }
.prompt-label { display: inline-block; font-size: 26px; font-weight: 800;
  letter-spacing: 3px; padding: 7px 14px; border-radius: 8px;
  background: var(--vf-accent, #38BDF8); color: #111111; }
.prompt-text { font-size: 36px; font-weight: 700; line-height: 1.3;
  margin-top: 16px; }
.prompt-badge { font-size: 26px; color: var(--vf-muted, #94A3B8);
  margin-top: 12px; }
"""

_COMMON_JS = """
function __vfClamp01(x) { return Math.max(0, Math.min(1, x)); }
function __vfEaseOut(x) { var v = __vfClamp01(x); return 1 - Math.pow(1 - v, 3); }
function __vfInOut(t, dur) {
  var fade = 0.45;
  var pin = __vfEaseOut(t / fade);
  var pout = __vfEaseOut(Math.max(0, dur - t) / fade);
  return Math.min(pin, pout);
}
"""


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _safe_color(value: Any) -> str:
    text = str(value or "")
    return text if _COLOR_RE.match(text) else "#FFD60A"


_RGBA_RE = re.compile(
    r"^rgba\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*,"
    r"\s*(?:0|1|0?\.\d+)\s*\)$"
)
_FONT_RE = re.compile(r"^[A-Za-z0-9 ,\-']+$")


def _accent_for(params: dict[str, Any], theme: BrandTheme | None) -> str:
    raw = params.get("accent_color")
    if isinstance(raw, str) and _COLOR_RE.match(raw):
        return raw
    if theme is not None:
        return theme.accent_color
    return "#FFD60A"


def _theme_css(theme: BrandTheme) -> str:
    bg = theme.bg_rgba if _RGBA_RE.match(theme.bg_rgba) else "rgba(15, 23, 42, 0.94)"
    _alpha_match = re.search(r",\s*([0-9.]+)\s*\)$", bg)
    if _alpha_match and float(_alpha_match.group(1)) < 0.94:
        bg = "rgba(15, 23, 42, 0.94)"
    border = (
        theme.border_rgba
        if _RGBA_RE.match(theme.border_rgba)
        else "rgba(148, 163, 184, 0.25)"
    )
    font = (
        theme.font_family
        if _FONT_RE.match(theme.font_family)
        else "Segoe UI, Arial, sans-serif"
    )
    return (
        ":root{"
        f"--vf-accent:{theme.accent_color};"
        f"--vf-accent-2:{theme.secondary_color};"
        f"--vf-bg:{bg};"
        f"--vf-border:{border};"
        f"--vf-text:{theme.text_color};"
        f"--vf-muted:{theme.muted_color};"
        f"--vf-font:{font};"
        "}"
        "body{font-family:var(--vf-font);color:var(--vf-text);}"
    )


def _number(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


_PORTRAIT_CSS = """
.stage.portrait .card { max-width: 92%; }
.stage.portrait .bottom-left { left: 4%; right: 4%; bottom: 6%; }
.stage.portrait .kpi-value { font-size: 104px; }
.stage.portrait .chart { left: 4%; right: 4%; top: 5%; width: auto; }
.stage.portrait .bar-label { width: 30%; }
.stage.portrait .bar-value { width: 64px; }
.stage.portrait .lower-third { left: 4%; right: 4%; bottom: 8%; }
.stage.portrait .news-card { left: 4%; top: 5%; max-width: 92%; }
.stage.portrait .news-headline { font-size: 40px; }
.stage.portrait .kinetic { padding: 0 6%; }
.stage.portrait .kinetic-title { font-size: 68px; }
.stage.portrait .kinetic-sub { font-size: 30px; }
.stage.portrait .callout { max-width: 72%; }
.stage.portrait .callout.top_right { top: 4%; right: 4%; }
.stage.portrait .callout.top_left { top: 4%; left: 4%; }
.stage.portrait .callout.bottom_center { bottom: 6%; left: 50%; }
.stage.portrait .wide-card { left: 4%; right: 4%; top: 5%; width: auto; }
.stage.portrait .compare-table { font-size: 26px; }
.stage.portrait .steps { flex-direction: column; gap: 18px; }
.stage.portrait .checklist { left: 4%; right: 4%; max-width: none; }
.stage.portrait .quote-text { font-size: 40px; }
.stage.portrait .chart-title { font-size: 34px; }
.stage.portrait.dock-right > *, .stage.portrait.dock-left > * { max-width: 86vw; }
.stage.portrait.dock-top-right > *, .stage.portrait.dock-top-left > * { max-width: 92vw; }
.stage.portrait.dock-bottom { padding-bottom: var(--vf-bottom-safe, 72px); }
.stage.portrait.dock-top-right, .stage.portrait.dock-top-left { align-items: flex-start; }
"""


_DOCK_CLASSES = {
    "right": "dock-right",
    "left": "dock-left",
    "bottom": "dock-bottom",
    "top_right": "dock-top-right",
    "top_left": "dock-top-left",
    "center": "dock-center",
}


def _document(
    body: str,
    script: str,
    *,
    width: int = 1920,
    height: int = 1080,
    theme_css: str = "",
    bottom_safe_px: int = 72,
    dock: str = "auto",
) -> str:
    portrait = height > width
    stage_class = "stage portrait" if portrait else "stage"
    dock_class = _DOCK_CLASSES.get(str(dock or "auto").casefold())
    if dock_class:
        stage_class = f"{stage_class} {dock_class}"
    extra_css = _PORTRAIT_CSS if portrait else ""
    if bottom_safe_px != 72:
        extra_css += f":root{{--vf-bottom-safe: {int(bottom_safe_px)}px}}"
    return (
        "<!doctype html>\n<html><head><meta charset=\"utf-8\">"
        "<style>" + _BASE_CSS + theme_css + extra_css + "</style></head><body>"
        f"<div class=\"{stage_class}\">" + body + "</div>"
        "<script>" + _COMMON_JS + script + "</script>"
        "</body></html>"
    )


def _kpi_counter(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    value_from = _number(params.get("value_from"), 0.0)
    value_to = _number(params.get("value_to"), 0.0)
    accent = _accent_for(params, theme)
    decimals = 0 if float(value_to).is_integer() else 2
    body = (
        '<div class="card bottom-left" id="kpiCard">'
        '<div class="kpi-label" style="color:' + accent + '">'
        + _esc(params.get("label", "")) + "</div>"
        '<div class="kpi-value" style="color:' + accent + '" id="kpiValue"></div>'
        "</div>"
    )
    script = (
        "const FROM=" + json.dumps(value_from)
        + ",TO=" + json.dumps(value_to)
        + ",DEC=" + json.dumps(decimals)
        + ",PRE=" + json.dumps(str(params.get("prefix", "")))
        + ",SUF=" + json.dumps(str(params.get("suffix", ""))) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 1.4);"
        + "var v = FROM + (TO - FROM) * p;"
        + "var el = document.getElementById('kpiValue');"
        + "if (el) { el.textContent = PRE + v.toFixed(DEC) + SUF; }"
        + "var card = document.getElementById('kpiCard');"
        + "if (card) { card.style.opacity = String(p);"
        + "card.style.transform = 'translateY(' + ((1-p)*18) + 'px)'; }"
        + "};"
    )
    return body, script


def _bar_chart(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    bars = params.get("bars")
    if not isinstance(bars, list) or not bars:
        raise ValueError("invalid_template_param:bar_chart:bars")
    cleaned: list[dict[str, Any]] = []
    maximum = 0.0
    for bar in bars:
        if not isinstance(bar, dict):
            raise ValueError("invalid_template_param:bar_chart:bars")
        value = _number(bar.get("value"), 0.0)
        maximum = max(maximum, abs(value))
        cleaned.append(
            {
                "label": _esc(bar.get("label", "")),
                "value": value,
                "color": (
                    bar.get("color")
                    if isinstance(bar.get("color"), str)
                    and _COLOR_RE.match(str(bar.get("color")))
                    else (theme.accent_color if theme else "#FFD60A")
                ),
            }
        )
    rows = ""
    for index, bar in enumerate(cleaned):
        pct = (abs(bar["value"]) / maximum * 100.0) if maximum > 0 else 0.0
        rows += (
            '<div class="bar-row"><div class="bar-label">'
            + bar["label"]
            + '</div><div class="bar-track"><div class="bar-fill" id="bar'
            + str(index)
            + '" style="background:'
            + bar["color"]
            + '"></div></div><div class="bar-value">'
            + _esc(bar["value"])
            + "</div></div>"
        )
        bar["pct"] = pct
    body = (
        '<div class="chart"><div class="chart-title">'
        + _esc(params.get("title", ""))
        + "</div>" + rows + "</div>"
    )
    script = (
        "const PCTS=" + json.dumps([bar["pct"] for bar in cleaned]) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < PCTS.length; i++) {"
        + "var p = __vfEaseOut((t - i * 0.15) / 0.9);"
        + "var el = document.getElementById('bar' + i);"
        + "if (el) { el.style.width = (PCTS[i] * p) + '%'; }"
        + "}};"
    )
    return body, script


def _lower_third(
    params: dict[str, Any], duration: float, theme: BrandTheme | None = None
) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    body = (
        '<div class="lower-third" id="lt">'
        '<div class="lt-bar" style="background:' + accent + '"></div>'
        '<div class="lt-text"><div class="lt-name">'
        + _esc(params.get("name", ""))
        + '</div><div class="lt-role" style="color:' + accent + '">'
        + _esc(params.get("role", ""))
        + "</div></div></div>"
    )
    script = (
        "const DUR=" + json.dumps(float(duration)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "var p = __vfInOut(t, DUR);"
        + "var el = document.getElementById('lt');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateX(' + ((1-p)*-36) + 'px)'; }"
        + "};"
    )
    return body, script


def _news_card(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    source_text = str(params.get("source", "") or "")
    body = (
        '<div class="card news-card" id="news">'
        + (
            '<span class="news-source" style="background:'
            + accent
            + '">'
            + _esc(source_text)
            + "</span>"
            if source_text.strip()
            else ""
        )
        + '<div class="news-headline">'
        + _esc(params.get("headline", ""))
        + ' <span style="color:' + accent + '">'
        + _esc(params.get("highlight", ""))
        + "</span></div></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('news');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateX(' + ((1-p)*-48) + 'px)'; }"
        + "};"
    )
    return body, script


def _balanced_sign_text(value: Any) -> str:
    """Escape a text-behind sign title, balancing long copy into 2 lines."""
    text = str(value or "").strip()
    if len(text) <= 14:
        return _esc(text)
    spaces = [index for index, char in enumerate(text) if char == " "]
    if not spaces:
        return _esc(text)
    center = len(text) / 2.0
    split_at = min(spaces, key=lambda index: (abs(index - center), index))
    left = text[:split_at].strip()
    right = text[split_at + 1 :].strip()
    if not left or not right:
        return _esc(text)
    return f"{_esc(left)}<br>{_esc(right)}"


def _text_behind_sign(
    text: Any = "",
    subtitle: str = "",
    accent_color: str = "#FFD60A",
    *,
    position: str = "",
    params: dict[str, Any] | None = None,
    theme: BrandTheme | None = None,
) -> str:
    """Render the text-behind sign HTML with short balanced lines."""
    values = dict(params or {})
    raw_text = text
    if isinstance(text, dict):
        values = {**dict(text), **values}
        raw_text = values.get("text") or values.get("title") or ""
    elif not str(raw_text or "").strip():
        raw_text = values.get("text") or values.get("title") or ""
    sub = str(values.get("subtitle", subtitle) or "")
    accent = _safe_color(
        values.get("accent_color")
        or accent_color
        or _accent_for(values, theme)
    )
    pos = str(values.get("position", position) or "")
    if pos not in {"top", "bottom"}:
        pos = ""
    wrapped = _balanced_sign_text(raw_text)
    return (
        '<div class="kinetic'
        + (f" {pos}" if pos else "")
        + '" id="kinetic">'
        '<div class="kinetic-title" style="color:'
        + accent
        + '; max-width: 78vw; line-height: 0.94;">'
        + wrapped
        + '</div><div class="kinetic-sub">'
        + _esc(sub)
        + "</div></div>"
    )


def _kinetic_title(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    position = str(params.get("position") or "")
    if position not in {"top", "bottom"}:
        position = ""
    body = (
        '<div class="kinetic'
        + (f" {position}" if position else "")
        + '" id="kinetic">'
        '<div class="kinetic-title" style="color:'
        + accent
        + '; max-width: 78vw; line-height: 0.94;">'
        + _balanced_sign_text(params.get("title", ""))
        + '</div><div class="kinetic-sub">'
        + _esc(params.get("subtitle", ""))
        + "</div></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('kinetic');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'scale(' + (0.92 + 0.08 * p) + ')'; }"
        + "};"
    )
    return body, script


def _callout_box(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    position = str(params.get("position") or "top_right")
    if position not in {"top_right", "top_left", "bottom_center"}:
        position = "top_right"
    badge_text = str(params.get("badge", "") or "")
    body = (
        '<div class="card callout ' + position + '" id="callout">'
        + (
            '<span class="callout-badge" style="background:'
            + accent
            + '">'
            + _esc(badge_text)
            + "</span>"
            if badge_text.strip()
            else ""
        )
        + '<div class="callout-text">'
        + _esc(params.get("text", ""))
        + "</div></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var ease = __vfEaseOut(t / 0.45);"
        + "var pop = 0.82 + 0.18 * ease;"
        + "var el = document.getElementById('callout');"
        + "if (el) { el.style.opacity = String(ease);"
        + "el.style.transform = 'scale(' + pop + ')'; }"
        + "};"
    )
    return body, script




def _line_chart(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    points = params.get("points")
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError("line_chart_requires_two_points")
    accent = _accent_for(params, theme)
    secondary = theme.secondary_color if theme else "#22D3EE"
    cleaned: list[tuple[str, float]] = []
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("line_chart_requires_two_points")
        cleaned.append(
            (_esc(point.get("label", "")), _number(point.get("value")))
        )
    values = [value for _label, value in cleaned]
    low, high = min(values), max(values)
    span = (high - low) or 1.0
    width_vb, height_vb, pad = 800, 340, 40
    coords: list[tuple[float, float]] = []
    for index, (_label, value) in enumerate(cleaned):
        x = pad + index * (width_vb - 2 * pad) / (len(cleaned) - 1)
        y = height_vb - pad - ((value - low) / span) * (height_vb - 2 * pad)
        coords.append((x, y))
    polyline_points = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    elements = ""
    for index, ((label, value), (x, y)) in enumerate(
        zip(cleaned, coords, strict=True)
    ):
        elements += (
            f'<circle id="pt{index}" cx="{x:.1f}" cy="{y:.1f}" r="7" '
            f'fill="{secondary}"/>'
            f'<text x="{x:.1f}" y="{y - 16:.1f}" text-anchor="middle" '
            f'font-size="28" fill="#FFFFFF">{_esc(value)}</text>'
            f'<text x="{x:.1f}" y="{height_vb - 8}" text-anchor="middle" '
            f'font-size="26" fill="#94A3B8">{label}</text>'
        )
    body = (
        '<div class="card wide-card" id="lineCard">'
        '<div class="kicker">' + _esc(params.get("kicker", "")) + "</div>"
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        f'<svg viewBox="0 0 {width_vb} {height_vb}" width="100%">'
        f'<polyline id="linePath" points="{polyline_points}" fill="none" '
        f'stroke="{accent}" stroke-width="5" pathLength="100" '
        'stroke-dasharray="100" stroke-dashoffset="100"/>'
        + elements
        + "</svg>"
        '<div class="kpi-label">' + _esc(params.get("unit", "")) + "</div>"
        "</div>"
    )
    script = (
        "const N=" + json.dumps(len(cleaned)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 1.1);"
        + "var line = document.getElementById('linePath');"
        + "if (line) { line.style.strokeDashoffset = String(100 * (1 - p)); }"
        + "for (var i = 0; i < N; i++) {"
        + "var el = document.getElementById('pt' + i);"
        + "if (el) { el.style.opacity = String(__vfEaseOut((t - i * 0.12) / 0.4)); }"
        + "}"
        + "var card = document.getElementById('lineCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.45)); }"
        + "};"
    )
    return body, script


def _donut_chart(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    slices = params.get("slices")
    if not isinstance(slices, list) or len(slices) < 2:
        raise ValueError("invalid_template_param:donut_chart:slices")
    cleaned: list[dict[str, Any]] = []
    total = 0.0
    for item in slices:
        if not isinstance(item, dict):
            raise ValueError("invalid_template_param:donut_chart:slices")
        value = max(0.0, _number(item.get("value")))
        total += value
        cleaned.append(
            {
                "label": _esc(item.get("label", "")),
                "value": value,
                "color": item.get("color"),
            }
        )
    if total <= 0:
        raise ValueError("donut_chart_positive_values_required")
    accent = _accent_for(params, theme)
    secondary = theme.secondary_color if theme else "#22D3EE"
    palette = [accent, secondary, "#FACC15", "#EC4899", "#A3E635"]
    import math as _math

    circumference = 2 * _math.pi * 130
    arcs = ""
    legend = ""
    start_frac = 0.0
    for index, item in enumerate(cleaned):
        frac = item["value"] / total if total else 0.0
        raw_color = item["color"]
        color = (
            raw_color
            if isinstance(raw_color, str) and _COLOR_RE.match(raw_color)
            else palette[index % len(palette)]
        )
        dash = max(0.0, frac * circumference - 6)
        offset = circumference * 0.25 - start_frac * circumference
        arcs += (
            f'<circle cx="180" cy="180" r="130" fill="none" '
            f'stroke="{color}" stroke-width="52" '
            f'stroke-dasharray="{dash:.1f} {circumference - dash:.1f}" '
            f'stroke-dashoffset="{offset:.1f}"/>'
        )
        legend += (
            '<span><span class="legend-dot" style="background:'
            + color
            + '"></span>'
            + item["label"]
            + f' ({frac * 100:.0f}%)</span>'
        )
        start_frac += frac
    body = (
        '<div class="card wide-card" id="donutCard">'
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        '<svg id="donutSvg" viewBox="0 0 360 360" width="360">'
        + arcs
        + '<text class="donut-val" x="180" y="178" fill="#FFFFFF">'
        + _esc(params.get("center_value", ""))
        + '</text><text class="donut-lab" x="180" y="212" fill="#94A3B8">'
        + _esc(params.get("center_label", ""))
        + "</text></svg>"
        + '<div class="legend">' + legend + "</div>"
        "</div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.9);"
        + "var el = document.getElementById('donutSvg');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'scale(' + (0.92 + 0.08 * p) + ')';"
        + "el.style.transformOrigin = 'center'; }"
        + "var card = document.getElementById('donutCard');"
        + "if (card) { card.style.opacity = String(p); }"
        + "};"
    )
    return body, script


def _comparison_table(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    winner = str(params.get("winner") or "right")
    if winner not in {"left", "right", "none"}:
        winner = "none"
    rows_data = params.get("rows")
    rows = ""
    if isinstance(rows_data, list):
        for row in rows_data:
            if not isinstance(row, dict):
                continue
            left_cls = ' class="win"' if winner == "left" else ""
            right_cls = ' class="win"' if winner == "right" else ""
            rows += (
                "<tr><td>" + _esc(row.get("criterion", "")) + "</td>"
                + f"<td{left_cls}>" + _esc(row.get("left", "")) + "</td>"
                + f"<td{right_cls}>" + _esc(row.get("right", "")) + "</td></tr>"
            )
    body = (
        '<div class="card wide-card" id="compareCard">'
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        '<table class="compare-table"><thead><tr><th></th><th>'
        + _esc(params.get("left_header", ""))
        + "</th><th>"
        + _esc(params.get("right_header", ""))
        + "</th></tr></thead><tbody>"
        + rows
        + "</tbody></table></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('compareCard');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateY(' + ((1-p)*24) + 'px)'; }"
        + "};"
    )
    return body, script


def _timeline_steps(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    steps = params.get("steps")
    if not isinstance(steps, list) or not (2 <= len(steps) <= 5):
        raise ValueError("invalid_template_param:timeline_steps:steps")
    blocks = ""
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError("invalid_template_param:timeline_steps:steps")
        alt = " alt" if index % 2 else ""
        blocks += (
            f'<div class="step{alt}" id="step{index}">'
            '<div class="step-dot"></div>'
            '<div class="step-title">' + _esc(step.get("title", "")) + "</div>"
            '<div class="step-sub">' + _esc(step.get("subtitle", "")) + "</div>"
            "</div>"
        )
    body = (
        '<div class="card wide-card" id="stepsCard">'
        '<div class="chart-title">' + _esc(params.get("heading", "")) + "</div>"
        '<div class="steps">' + blocks + "</div></div>"
    )
    script = (
        "const N=" + json.dumps(len(steps)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.25) / 0.4);"
        + "var el = document.getElementById('step' + i);"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateY(' + ((1-p)*20) + 'px)'; }"
        + "}"
        + "var card = document.getElementById('stepsCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.45)); }"
        + "};"
    )
    return body, script


def _quote_card(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    quote_raw = str(params.get("quote", "") or "")
    if len(quote_raw) > 220:
        cut = quote_raw[:220]
        boundary = cut.rfind(" ")
        quote_text = (cut[:boundary] if boundary > 0 else cut) + "\u2026"
    else:
        quote_text = quote_raw
    if len(quote_text) <= 90:
        quote_px = 44
    elif len(quote_text) <= 150:
        quote_px = 38
    else:
        quote_px = 34
    parts = ['<div class="quote-wrap" id="quoteCard">']
    kicker = str(params.get("kicker") or params.get("source") or "")
    if kicker.strip():
        parts.append(
            '<div class="kicker">' + _esc(kicker) + "</div>"
        )
    parts.append(
        '<div class="quote-mark" style="color:'
        + accent
        + '">&ldquo;</div>'
    )
    parts.append(
        f'<div class="quote-text" style="font-size:{quote_px}px">'
        + _esc(quote_text)
        + "</div>"
    )
    author = str(params.get("author") or "")
    if author.strip():
        parts.append(
            '<div class="quote-author" style="color:'
            + accent
            + '">'
            + _esc(author)
            + "</div>"
        )
    role = str(params.get("role") or "")
    if role.strip():
        parts.append(
            '<div class="quote-role">' + _esc(role) + "</div>"
        )
    parts.append("</div>")
    body = "".join(parts)
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('quoteCard');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'scale(' + (0.94 + 0.06 * p) + ')'; }"
        + "};"
    )
    return body, script



def _bullet_checklist(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    items = params.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("invalid_template_param:bullet_checklist:items")
    position = str(params.get("position") or "right")
    if position not in {"left", "right"}:
        position = "right"
    rows = ""
    for index, item in enumerate(items):
        rows += (
            f'<div class="check-item" id="chk{index}">'
            '<span class="check-mark">&#10003;</span><span>'
            + _esc(item)
            + "</span></div>"
        )
    body = (
        f'<div class="card checklist {position}" id="checkCard">'
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        + rows
        + "</div>"
    )
    script = (
        "const N=" + json.dumps(len(items)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.18) / 0.4);"
        + "var el = document.getElementById('chk' + i);"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateX(' + ((1-p)*24) + 'px)'; }"
        + "}"
        + "var card = document.getElementById('checkCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.45)); }"
        + "};"
    )
    return body, script


def _code_lines(params: dict[str, Any]) -> list[str]:
    lines = params.get("lines")
    if isinstance(lines, list) and lines:
        return [str(line) for line in lines]
    code = str(params.get("code") or "")
    return code.splitlines() or []


def _code_block(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    lines = _code_lines(params)
    if not lines:
        raise ValueError("invalid_template_param:code_block:lines")
    try:
        highlight = {
            int(value)
            for value in (params.get("highlight_lines") or [])
        }
    except (TypeError, ValueError):
        highlight = set()
    rows = ""
    for index, line in enumerate(lines):
        cls = "code-line hl" if (index + 1) in highlight else "code-line"
        rows += (
            f'<div class="{cls}" id="cl{index}">'
            f'<span class="code-no">{index + 1}</span>'
            + _esc(line)
            + "</div>"
        )
    title = str(params.get("title") or "")
    language = str(params.get("language") or "")
    head = ""
    if title or language:
        head = (
            '<div class="code-head">'
            f'<span class="code-title">{_esc(title)}</span>'
            f'<span class="code-lang">{_esc(language)}</span>'
            "</div>"
        )
    body = (
        '<div class="card wide-card" id="codeCard">'
        + head
        + f'<div class="code-body">{rows}</div>'
        + "</div>"
    )
    script = (
        "const N=" + json.dumps(len(lines)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.12) / 0.35);"
        + "var el = document.getElementById('cl' + i);"
        + "if (el) { el.style.opacity = String(p); }"
        + "}"
        + "var card = document.getElementById('codeCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.4)); }"
        + "};"
    )
    return body, script


def _output_lines(params: dict[str, Any]) -> list[str]:
    output = params.get("output")
    if isinstance(output, list):
        return [str(line) for line in output][:5]
    if isinstance(output, str) and output.strip():
        return output.splitlines()[:5]
    return []


def _terminal_command(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    command = str(params.get("command") or "")
    if not command.strip():
        raise ValueError("missing_template_param:terminal_command:command")
    accent = _accent_for(params, theme)
    lines = _output_lines(params)
    rows = ""
    for index, line in enumerate(lines):
        cls = "term-out first" if index == 0 else "term-out"
        rows += f'<div class="{cls}" id="to{index}">' + _esc(line) + "</div>"
    body = (
        '<div class="card wide-card" id="termCard">'
        '<div class="term-cmd"><span class="term-mark" '
        f'style="color:{accent}">$</span>'
        + _esc(command)
        + "</div>"
        + rows
        + "</div>"
    )
    script = (
        "const N=" + json.dumps(len(lines)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - 0.3 - i * 0.18) / 0.35);"
        + "var el = document.getElementById('to' + i);"
        + "if (el) { el.style.opacity = String(p); }"
        + "}"
        + "var card = document.getElementById('termCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.4)); }"
        + "};"
    )
    return body, script


def _architecture_flow(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    nodes = params.get("nodes")
    if (
        not isinstance(nodes, list)
        or not (2 <= len(nodes) <= 5)
        or any(
            not isinstance(node, dict) or "label" not in node
            for node in nodes
        )
    ):
        raise ValueError("invalid_template_param:architecture_flow:nodes")
    accent = _accent_for(params, theme)
    width_vb, height_vb = 1200, 300
    box_w, box_h, gap = 190, 96, 44
    total = len(nodes) * box_w + (len(nodes) - 1) * gap
    start_x = max(20.0, (width_vb - total) / 2.0)
    y = 60.0
    parts = [
        f'<svg viewBox="0 0 {width_vb} {height_vb}" width="100%" '
        f'height="{height_vb}" aria-hidden="true">'
    ]
    for index, node in enumerate(nodes):
        x = start_x + index * (box_w + gap)
        parts.append(
            f'<g id="fn{index}">'
            f'<rect x="{x:.0f}" y="{y:.0f}" width="{box_w}" '
            f'height="{box_h}" rx="16" fill="rgba(255,255,255,0.10)" '
            f'stroke="{accent}" stroke-width="3"/>'
            f'<text x="{x + box_w / 2:.0f}" y="{y + 44:.0f}" '
            f'text-anchor="middle" class="flow-label" '
            f'fill="#FFFFFF">{_esc(node.get("label", ""))}</text>'
        )
        sub = str(node.get("sub") or node.get("subtitle") or "")
        if sub:
            parts.append(
                f'<text x="{x + box_w / 2:.0f}" y="{y + 76:.0f}" '
                f'text-anchor="middle" class="flow-sub" '
                f'fill="#CBD5E1">{_esc(sub)}</text>'
            )
        parts.append("</g>")
        if index + 1 < len(nodes):
            arrow_x1 = x + box_w
            arrow_x2 = arrow_x1 + gap
            mid_y = y + box_h / 2.0
            parts.append(
                f'<path id="fa{index}" d="M {arrow_x1:.0f} {mid_y:.0f} '
                f'L {arrow_x2:.0f} {mid_y:.0f}" stroke="{accent}" '
                f'stroke-width="4" fill="none" '
                f'marker-end="url(#arrowHead)"/>'
            )
    parts.append(
        '<defs><marker id="arrowHead" markerWidth="10" '
        'markerHeight="10" refX="8" refY="3" orient="auto">'
        f'<path d="M0,0 L8,3 L0,6 Z" fill="{accent}"/></marker></defs>'
    )
    parts.append("</svg>")
    title = str(params.get("title") or "")
    head = (
        f'<div class="chart-title">{_esc(title)}</div>' if title else ""
    )
    body = (
        '<div class="card wide-card" id="flowCard">'
        + head
        + "".join(parts)
        + "</div>"
    )
    script = (
        "const N=" + json.dumps(len(nodes)) + ";\n"
        "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.22) / 0.4);"
        + "var el = document.getElementById('fn' + i);"
        + "if (el) { el.style.opacity = String(p); }"
        + "var ar = document.getElementById('fa' + i);"
        + "if (ar) { ar.style.opacity = String(p); }"
        + "}"
        + "var card = document.getElementById('flowCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.4)); }"
        + "};"
    )
    return body, script


def _prompt_card(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    prompt = str(params.get("prompt") or params.get("text") or "")
    if not prompt.strip():
        raise ValueError("missing_template_param:prompt_card:prompt")
    accent = _accent_for(params, theme)
    label = str(params.get("label") or "PROMPT")
    badge = str(params.get("model") or params.get("badge") or "")
    body = (
        '<div class="card wide-card" id="promptCard">'
        '<span class="prompt-label" style="background:' + accent + '">'
        + _esc(label)
        + '</span><div class="prompt-text">'
        + _esc(prompt)
        + "</div>"
        + (
            f'<div class="prompt-badge">{_esc(badge)}</div>'
            if badge.strip()
            else ""
        )
        + "</div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        "var ease = __vfEaseOut(t / 0.45);"
        "var pop = 0.94 + 0.06 * ease;"
        "var el = document.getElementById('promptCard');"
        "if (el) { el.style.opacity = String(ease);"
        "el.style.transform = 'scale(' + pop + ')'; }"
        "};"
    )
    return body, script


_MIN_READABLE_FLOOR_SEC: dict[str, float] = {
    "lower_third": 4.5,
    "kpi_counter": 4.5,
    "kinetic_title": 4.5,
    "callout_box": 5.5,
    "news_card": 5.5,
    "quote_card": 5.5,
    "bar_chart": 6.5,
    "line_chart": 6.5,
    "donut_chart": 6.5,
    "bullet_checklist": 6.5,
    "code_block": 6.5,
    "terminal_command": 5.5,
    "architecture_flow": 6.5,
    "prompt_card": 5.5,
    "comparison_table": 7.5,
    "timeline_steps": 7.5,
}
_SKIP_WORD_KEYS = {"accent_color", "color"}


def _count_param_words(value: Any) -> int:
    if isinstance(value, str):
        return sum(
            1 for token in value.split()
            if any(character.isalnum() for character in token)
        )
    if isinstance(value, dict):
        return sum(
            _count_param_words(item)
            for key, item in value.items()
            if str(key) not in _SKIP_WORD_KEYS
        )
    if isinstance(value, (list, tuple, set)):
        return sum(_count_param_words(item) for item in value)
    return 0


def compute_min_readable_duration(
    template: str,
    params: dict[str, Any] | None = None,
) -> float:
    """Minimum on-screen time so the graphic text can be read."""
    floor = _MIN_READABLE_FLOOR_SEC.get(str(template), 4.5)
    words = _count_param_words(params or {})
    by_words = min(12.0, round(words / 2.5 + 1.8, 1))
    return max(floor, by_words)


TEMPLATE_SCREEN_ZONES: dict[str, str] = {
    "lower_third": "bottom",
    "callout_box": "top",
    "bullet_checklist": "right",
    "news_card": "center",
    "kpi_counter": "center",
    "bar_chart": "center",
    "line_chart": "center",
    "donut_chart": "center",
    "comparison_table": "center",
    "timeline_steps": "center",
    "quote_card": "center",
    "kinetic_title": "center",
    "code_block": "center",
    "terminal_command": "center",
    "architecture_flow": "center",
    "prompt_card": "center",
}


def resolve_screen_zone(template: str, params: dict[str, Any] | None = None) -> str:
    """Effective screen zone for a template + params."""
    values = params or {}
    position = str(values.get("position") or "").casefold()
    if template == "callout_box":
        if "bottom" in position:
            return "bottom"
        return "top"
    if template == "bullet_checklist":
        return "left" if "left" in position else "right"
    return TEMPLATE_SCREEN_ZONES.get(template, "center")

def render_template(
    template: MotionTemplateKind,
    params: dict[str, Any] | None = None,
    *,
    width: int = 1920,
    height: int = 1080,
    duration_sec: float = 3.5,
    theme: str = "default",
    theme_path: str = "",
    bottom_safe_px: int = 72,
    dock: str = "auto",
) -> str:
    """Render one deterministic offline HTML template document."""
    values: dict[str, Any] = dict(params or {})
    brand_theme = load_brand_theme(
        theme or "default",
        theme_path=theme_path or None,
    )
    if template == "kpi_counter":
        body, script = _kpi_counter(values, brand_theme)
    elif template == "bar_chart":
        body, script = _bar_chart(values, brand_theme)
    elif template == "lower_third":
        body, script = _lower_third(values, duration_sec, brand_theme)
    elif template == "news_card":
        body, script = _news_card(values, brand_theme)
    elif template == "kinetic_title":
        body, script = _kinetic_title(values, brand_theme)
    elif template == "callout_box":
        body, script = _callout_box(values, brand_theme)
    elif template == "line_chart":
        body, script = _line_chart(values, brand_theme)
    elif template == "donut_chart":
        body, script = _donut_chart(values, brand_theme)
    elif template == "comparison_table":
        body, script = _comparison_table(values, brand_theme)
    elif template == "timeline_steps":
        body, script = _timeline_steps(values, brand_theme)
    elif template == "quote_card":
        body, script = _quote_card(values, brand_theme)
    elif template == "bullet_checklist":
        body, script = _bullet_checklist(values, brand_theme)
    elif template == "code_block":
        body, script = _code_block(values, brand_theme)
    elif template == "terminal_command":
        body, script = _terminal_command(values, brand_theme)
    elif template == "architecture_flow":
        body, script = _architecture_flow(values, brand_theme)
    elif template == "prompt_card":
        body, script = _prompt_card(values, brand_theme)
    else:
        raise ValueError("unknown_motion_template")
    return _document(
        body,
        script,
        width=width,
        height=height,
        theme_css=_theme_css(brand_theme),
        bottom_safe_px=int(bottom_safe_px),
        dock=dock,
    )


render_template_html = render_template


def list_templates() -> list[dict[str, Any]]:
    """List the 16 templates with required params and examples."""
    return [
        {
            "name": "kpi_counter",
            "required": ["value_to"],
            "example_params": {
                "value_from": 0,
                "value_to": 42,
                "prefix": "R$ ",
                "label": "receita",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "bar_chart",
            "required": ["bars"],
            "example_params": {
                "title": "Vendas",
                "bars": [{"label": "Jan", "value": 10}],
            },
        },
        {
            "name": "lower_third",
            "required": ["name"],
            "example_params": {
                "name": "Ana Silva",
                "role": "Especialista",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "news_card",
            "required": ["headline"],
            "example_params": {
                "source": "VF NEWS",
                "headline": "Mercado em alta",
                "highlight": "hoje",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "kinetic_title",
            "required": ["title"],
            "example_params": {
                "title": "Título Grande",
                "subtitle": "subtítulo",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "callout_box",
            "required": ["text"],
            "example_params": {
                "badge": "NOVO",
                "text": "Veja este detalhe",
                "position": "top_right",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "line_chart",
            "required": ["title", "points"],
            "example_params": {
                "title": "Receita anual",
                "unit": "R$ mil",
                "points": [
                    {"label": "Jan", "value": 10},
                    {"label": "Fev", "value": 18},
                ],
            },
        },
        {
            "name": "donut_chart",
            "required": ["title", "slices"],
            "example_params": {
                "title": "Participação",
                "center_value": "100%",
                "center_label": "total",
                "slices": [
                    {"label": "Desktop", "value": 60},
                    {"label": "Mobile", "value": 40},
                ],
            },
        },
        {
            "name": "comparison_table",
            "required": ["title", "left_header", "right_header", "rows"],
            "example_params": {
                "title": "Antes x depois",
                "left_header": "Antes",
                "right_header": "Depois",
                "winner": "right",
                "rows": [
                    {
                        "criterion": "Tempo",
                        "left": "2h",
                        "right": "20min",
                    }
                ],
            },
        },
        {
            "name": "timeline_steps",
            "required": ["heading", "steps"],
            "example_params": {
                "heading": "Roteiro",
                "steps": [
                    {"title": "Roteiro", "subtitle": "escreva"},
                    {"title": "Grave", "subtitle": "filme"},
                ],
            },
        },
        {
            "name": "quote_card",
            "required": ["quote", "author"],
            "example_params": {
                "quote": "Menos, mas melhor.",
                "author": "Dieter Rams",
                "role": "Designer",
            },
        },
        {
            "name": "bullet_checklist",
            "required": ["title", "items"],
            "example_params": {
                "title": "Checklist",
                "position": "right",
                "items": ["Item um", "Item dois"],
            },
        },
        {
            "name": "code_block",
            "required": ["lines"],
            "example_params": {
                "title": "exemplo.py",
                "language": "python",
                "lines": ["print('ola')", "print('mundo')"],
                "highlight_lines": [1],
            },
        },
        {
            "name": "terminal_command",
            "required": ["command"],
            "example_params": {
                "command": "uv run pytest -q",
                "output": ["156 passed"],
            },
        },
        {
            "name": "architecture_flow",
            "required": ["nodes"],
            "example_params": {
                "title": "Pipeline",
                "nodes": [
                    {"label": "Captura"},
                    {"label": "Transcreve"},
                    {"label": "Publica"},
                ],
            },
        },
        {
            "name": "prompt_card",
            "required": ["prompt"],
            "example_params": {
                "prompt": "Explique o conceito em 3 linhas.",
                "model": "modelo-x",
            },
        },
    ]
````

## File: vf-motion/tests/test_motion_phase1_templates_and_render.py
````python
from __future__ import annotations

import ast
import asyncio
import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    StageManifest,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)

import vf_motion
import vf_motion.subject_matte as subject_matte
from vf_motion.camera_fx import (
    build_camera_fx_keyframes,
    suggest_camera_fx,
)
from vf_motion.models import (
    MotionGraphicSpec,
    MotionPlacement,
    MotionTemplateKind,
    Perspective25DSpec,
    TextBehindSpec,
)
from vf_motion.renderer import (
    MotionBrowserSession,
    perspective_preset_corners,
    render_html_alpha_webm,
)
from vf_motion.subject_matte import (
    matte_health_check,
    render_foreground_alpha_webm,
)
from vf_motion.templates import (
    compute_min_readable_duration,
    list_templates,
    render_template,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
    "cv2",
    "fastmcp",
    "numpy",
    "PIL",
    "playwright",
    "pydantic",
    "vf_core",
    "rembg",
    "onnxruntime",
}

_ALL_KINDS: list[MotionTemplateKind] = [
    "kpi_counter",
    "bar_chart",
    "lower_third",
    "news_card",
    "kinetic_title",
    "callout_box",
]

_VALID_PARAMS: dict[str, dict] = {
    "kpi_counter": {
        "value_from": 0,
        "value_to": 42,
        "prefix": "R$ ",
        "suffix": "",
        "label": "receita",
        "accent_color": "#FFD60A",
    },
    "bar_chart": {
        "title": "Vendas",
        "bars": [
            {"label": "Jan", "value": 10},
            {"label": "Fev", "value": 20, "color": "#00C2FF"},
        ],
    },
    "lower_third": {
        "name": "Ana Silva",
        "role": "Especialista",
        "accent_color": "#FFD60A",
    },
    "news_card": {
        "source": "VF NEWS",
        "headline": "Mercado em alta",
        "highlight": "hoje",
        "accent_color": "#FFD60A",
    },
    "kinetic_title": {
        "title": "Título Grande",
        "subtitle": "subtítulo aqui",
        "accent_color": "#FFD60A",
    },
    "callout_box": {
        "badge": "NOVO",
        "text": "Veja este detalhe importante",
        "position": "top_right",
        "accent_color": "#FFD60A",
    },
}


def test_motion_isolated_from_sibling_packages() -> None:
    source_dir = Path(vf_motion.__file__).parent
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
                    "vf_shorts",
                }
                assert (
                    top in sys.stdlib_module_names
                    or top in _ALLOWED_THIRD_PARTY
                ), f"{path}:{module}"


def test_vf_motion_source_has_no_deprecated_vsync() -> None:
    source_dir = Path(vf_motion.__file__).parent
    offenders = [
        str(path.relative_to(ROOT))
        for path in sorted(source_dir.rglob("*.py"))
        if '"-vsync"' in path.read_text(encoding="utf-8")
        or "'-vsync'" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_all_templates_offline_with_virtual_clock() -> None:
    for kind in _ALL_KINDS:
        html = render_template(
            kind,
            _VALID_PARAMS[kind],
            width=640,
            height=360,
            duration_sec=2.0,
        )
        assert "window.__vfSetTime" in html
        assert "background: transparent" in html
        assert "http://" not in html
        assert "https://" not in html
        assert "cdn" not in html.lower()
        assert "requestAnimationFrame" not in html


def test_templates_are_responsive_portrait_9x16() -> None:
    for kind in _ALL_KINDS:
        portrait = render_template(
            kind,
            _VALID_PARAMS[kind],
            width=1080,
            height=1920,
            duration_sec=2.0,
        )
        assert "stage portrait" in portrait
        assert ".stage.portrait" in portrait
        assert "window.__vfSetTime" in portrait

        landscape = render_template(
            kind,
            _VALID_PARAMS[kind],
            width=1920,
            height=1080,
            duration_sec=2.0,
        )
        assert "stage portrait" not in landscape


def test_render_portrait_alpha_webm_real_browser(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kpi_counter",
        _VALID_PARAMS["kpi_counter"],
        width=1080,
        height=1920,
        duration_sec=1.0,
    )
    output = tmp_path / "kpi_portrait.webm"
    probe = render_html_alpha_webm(
        html_content,
        output,
        width=1080,
        height=1920,
        fps=10,
        duration_sec=1.0,
    )
    assert (probe.width, probe.height) == (1080, 1920)
    frame = _extract_png_rgba(output, 0.5, tmp_path)
    assert frame.shape == (1920, 1080, 4)
    assert int(frame[:, :, 3].min()) == 0


def test_template_escapes_xss_text() -> None:
    html = render_template(
        "kinetic_title",
        {
            "title": "<script>alert(1)</script>",
            "subtitle": "<img src=x onerror=alert(2)>",
            "accent_color": "#FFD60A",
        },
    )
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<img src=x onerror=alert(2)>" not in html


def test_graphic_spec_validation() -> None:
    spec = MotionGraphicSpec(
        template="bar_chart",
        params=_VALID_PARAMS["bar_chart"],
    )
    assert spec.duration_sec == 3.5
    with pytest.raises(ValidationError):
        MotionGraphicSpec(
            template="bar_chart",
            params={"title": "Vazio", "bars": []},
        )
    with pytest.raises(ValidationError):
        MotionGraphicSpec(template="kpi_counter", params={})
    with pytest.raises(ValueError, match="unknown_motion_template"):
        render_template(
            "nope",  # type: ignore[arg-type]
            {},
        )


def test_perspective_presets() -> None:
    left = perspective_preset_corners("tilt_left")
    right = perspective_preset_corners("tilt_right")
    assert (left.tl_x, left.tl_y) == (0.12, 0.22)
    assert (left.tr_x, left.tr_y) == (0.88, 0.05)
    assert (right.tl_y, right.bl_y) == (0.05, 0.95)
    assert left.feather == 0.1
    with pytest.raises(ValueError, match="unknown_perspective_preset"):
        perspective_preset_corners("spin")
    custom = Perspective25DSpec(preset="custom", corners=left)
    assert custom.corners is not None
    with pytest.raises(ValidationError):
        Perspective25DSpec(preset="custom")
    with pytest.raises(ValueError, match="matte_window_too_long"):
        TextBehindSpec(
            start_sec=0.0,
            end_sec=12.0,
            text="Título longo demais",
        )


def _extract_png_rgba(
    video: Path,
    seconds: float,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"alpha-{seconds:.2f}.png"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(video),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    with Image.open(raw) as image:
        return np.asarray(image.convert("RGBA"))


def test_render_html_alpha_webm_real_browser(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kpi_counter",
        _VALID_PARAMS["kpi_counter"],
        width=640,
        height=360,
        duration_sec=2.0,
    )
    output = tmp_path / "kpi.webm"
    probe = render_html_alpha_webm(
        html_content,
        output,
        width=640,
        height=360,
        fps=10,
        duration_sec=2.0,
    )
    assert probe.has_video is True
    # ffprobe reports yuv420p + alpha_mode=1 for VP9a; alpha is
    # verified by decoding with libvpx in _extract_png_rgba below
    assert probe.pix_fmt in {"yuva420p", "yuv420p"}
    early = _extract_png_rgba(output, 0.2, tmp_path)
    late = _extract_png_rgba(output, 1.2, tmp_path)
    assert early.shape == late.shape == (360, 640, 4)
    assert int(early[:, :, 3].min()) == 0
    assert int(early[:, :, 3].max()) > 50
    assert int(late[:, :, 3].max()) > 200
    diff = np.abs(
        early.astype(np.int16) - late.astype(np.int16)
    ).max(axis=2)
    assert float((diff > 10).mean()) > 0.001


def test_render_without_browser_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_motion.renderer.find_windows_browser",
        lambda: None,
    )
    with pytest.raises(CoreMediaError, match="browser"):
        try:
            render_html_alpha_webm(
                "<html></html>",
                tmp_path / "x.webm",
            )
        except CoreMediaError as exc:
            assert exc.code == "browser_not_found"
            raise


def _make_blue_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=3:r=30",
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
        stage="motion_matte_video",
    )
    return path


def test_extract_frames_real_mp4_without_vsync(tmp_path: Path) -> None:
    video = _make_blue_video(tmp_path / "extract.mp4")
    frames_dir = tmp_path / "frames"
    frames = subject_matte._extract_frames(
        find_ffmpeg(),
        video,
        0.0,
        0.5,
        frames_dir,
        fps=10,
        timeout=60.0,
    )
    assert len(frames) >= 4
    assert all(frame.is_file() for frame in frames)


def test_foreground_matte_with_segment_fn(tmp_path: Path) -> None:
    video = _make_blue_video(tmp_path / "presenter.mp4")

    def segment(frame: np.ndarray) -> np.ndarray:
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        mask[45:135, 80:240] = 255
        return mask

    output = tmp_path / "foreground.webm"
    probe = render_foreground_alpha_webm(
        video,
        0.0,
        1.0,
        output,
        fps=10,
        segment_frame_fn=segment,
    )
    assert probe.has_video is True
    assert probe.pix_fmt in {"yuva420p", "yuv420p"}
    frame = _extract_png_rgba(output, 0.2, tmp_path)
    assert int(frame[90, 160, 3]) > 200
    assert int(frame[5, 5, 3]) == 0

    with pytest.raises(ValueError, match="matte_window_too_long"):
        render_foreground_alpha_webm(
            video,
            0.0,
            12.0,
            tmp_path / "too_long.webm",
            segment_frame_fn=segment,
        )


def test_foreground_matte_caps_15fps_and_progress_callback_best_effort(
    tmp_path: Path,
) -> None:
    video = _make_blue_video(tmp_path / "presenter_cap.mp4")
    seen_frames: list[int] = []

    def segment(frame: np.ndarray) -> np.ndarray:
        seen_frames.append(1)
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        mask[45:135, 80:240] = 255
        return mask

    events: list[tuple[int, int, str]] = []
    probe = render_foreground_alpha_webm(
        video,
        0.0,
        1.0,
        tmp_path / "capped_foreground.webm",
        fps=30,
        segment_frame_fn=segment,
        progress_callback=lambda current, total, message: events.append(
            (current, total, message)
        ),
    )
    assert probe.has_video is True
    assert len(seen_frames) == 15
    assert events[0] == (0, 15, "matte_start")
    assert events[-1][2] == "matte_done"
    assert events[-1][0] == events[-1][1] == 15
    assert all(0 <= current <= total for current, total, _msg in events)
    assert all(total > 0 for _current, total, _msg in events)

    def failing_callback(_current: int, _total: int, _message: str) -> None:
        raise OSError("progress file transiently locked")

    fallback_probe = render_foreground_alpha_webm(
        video,
        0.0,
        0.5,
        tmp_path / "callback_error_foreground.webm",
        fps=10,
        segment_frame_fn=segment,
        progress_callback=failing_callback,
    )
    assert fallback_probe.has_video is True


def test_foreground_matte_missing_dependency_fails_closed(
    tmp_path: Path,
) -> None:
    if importlib.util.find_spec("rembg") is not None:
        pytest.skip("rembg installed; missing-dependency path not testable")
    video = _make_blue_video(tmp_path / "presenter2.mp4")
    with pytest.raises(RuntimeError, match="matte_dependency_missing"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "nope.webm",
        )


def test_matte_timeout_slow_segment_fn(tmp_path: Path) -> None:
    video = _make_blue_video(tmp_path / "slow_presenter.mp4")

    def slow_segment(frame: np.ndarray) -> np.ndarray:
        time.sleep(1.0)
        return np.zeros(frame.shape[:2], dtype=np.uint8)

    started = time.monotonic()
    with pytest.raises(TimeoutError, match="matte_timeout"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "slow.webm",
            fps=10,
            segment_frame_fn=slow_segment,
            timeout_sec=0.5,
        )
    assert time.monotonic() - started < 2.0


def test_matte_init_timeout_slow_session_creation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_blue_video(tmp_path / "init_presenter.mp4")
    # The rembg session now runs in a killable subprocess worker, so
    # the fake must be importable by that subprocess via PYTHONPATH.
    fake_dir = tmp_path / "fake_rembg_pkg"
    fake_dir.mkdir()
    (fake_dir / "rembg.py").write_text(
        "\n".join(
            [
                "import time",
                "",
                "def new_session(_name):",
                "    time.sleep(2.0)",
                "    return object()",
                "",
                "def remove(*args, **kwargs):",
                "    return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(fake_dir))

    started = time.monotonic()
    with pytest.raises(TimeoutError, match="matte_timeout"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "init.webm",
            fps=10,
            init_timeout_sec=0.2,
            allow_matte_download=True,
        )
    assert time.monotonic() - started < 2.0


def test_matte_downscale_640_keeps_original_dimensions(
    tmp_path: Path,
) -> None:
    path = tmp_path / "big_presenter.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1280x720:d=1:r=10",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="motion_matte_big_video",
    )
    seen_shapes: list[tuple[int, ...]] = []

    def segment(frame: np.ndarray) -> np.ndarray:
        seen_shapes.append(frame.shape)
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        mask[90:270, 200:440] = 255
        return mask

    output = tmp_path / "big_foreground.webm"
    probe = render_foreground_alpha_webm(
        path,
        0.0,
        1.0,
        output,
        fps=10,
        segment_frame_fn=segment,
    )
    assert probe.width == 1280
    assert probe.height == 720
    assert seen_shapes
    assert all(shape == (360, 640, 3) for shape in seen_shapes)
    frame = _extract_png_rgba(output, 0.2, tmp_path)
    assert frame.shape == (720, 1280, 4)
    assert int(frame[360, 640, 3]) > 200
    assert int(frame[5, 5, 3]) == 0


def test_motion_render_timeout_is_fast_and_typed(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Timeout"},
        width=320,
        height=180,
        duration_sec=2.0,
    )
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="motion_render_timeout"):
        render_html_alpha_webm(
            html_content,
            tmp_path / "slow.webm",
            width=320,
            height=180,
            fps=10,
            duration_sec=5.0,
            timeout_sec=0.5,
        )
    assert time.monotonic() - started < 10.0


def test_matte_health_check_never_downloads() -> None:
    payload = matte_health_check(smoke_test=True)
    assert set(payload) >= {
        "ok",
        "rembg_available",
        "onnxruntime_available",
        "model_cached",
        "model_path",
        "smoke_tested",
    }
    assert payload["model_path"].endswith("u2net_human_seg.onnx")
    if not payload["model_cached"]:
        assert payload["smoke_tested"] is False
        assert payload["smoke_error"] == "matte_not_ready"


def test_camera_fx_keyframes_shapes() -> None:
    width, height, frames = 1280, 720, 90

    def widths(effect: str) -> list[int]:
        return [
            int(item["width"])
            for item in build_camera_fx_keyframes(
                effect,  # type: ignore[arg-type]
                duration_frames=frames,
                width=width,
                height=height,
            )
        ]

    zoom_in = widths("zoom_in")
    assert zoom_in[0] == width
    assert zoom_in[-1] == int(round(width * 1.14))
    zoom_out = widths("zoom_out")
    assert zoom_out[0] == int(round(width * 1.14))
    assert zoom_out[-1] == width
    punch_in = widths("punch_in")
    assert punch_in[0] == width
    assert max(punch_in) == int(round(width * 1.14))
    assert punch_in[-1] == width
    punch_out = widths("punch_out")
    assert punch_out[0] == int(round(width * 1.14))
    assert punch_out[-1] == width
    drift = build_camera_fx_keyframes(
        "drift_pan",
        duration_frames=frames,
        width=width,
        height=height,
    )
    assert {int(item["width"]) for item in drift} == {
        int(round(width * 1.06))
    }
    assert int(drift[0]["x"]) > int(drift[-1]["x"])
    for item in drift:
        assert int(item["x"]) <= 0
        assert int(item["x"]) + int(item["width"]) >= width
    all_kfs = build_camera_fx_keyframes(
        "zoom_in", duration_frames=frames, width=width, height=height
    )
    offsets = [int(item["frame_offset"]) for item in all_kfs]
    assert offsets == sorted(set(offsets))
    assert offsets[-1] <= frames - 1


def _fx_sentence(
    sentence_id: int,
    start: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = 4.0 / len(tokens)
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=start + 4.0,
        source_start_sec=start,
        source_end_sec=start + 4.0,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, token in enumerate(tokens)
        ],
    )


def _fx_transcript(
    specs: list[tuple[float, str]],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[
            _fx_sentence(index, start, text)
            for index, (start, text) in enumerate(specs)
        ],
    )


def _broll_manifest(
    assets: list[tuple[float, float, bool]],
) -> StageManifest:
    return StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id=f"broll_{index}",
                stage="broll",
                kind="video",
                path="/tmp/broll.mp4",
                start_sec=start,
                end_sec=end,
                duration_sec=end - start,
                approved=approved,
            )
            for index, (start, end, approved) in enumerate(assets)
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )


def test_suggest_camera_fx_rules_and_broll_avoidance() -> None:
    transcript = _fx_transcript(
        [
            (0.0, "gancho inicial forte aqui"),
            (40.0, "mas na verdade o segredo e outro"),
            (80.0, "sao 42% de aumento real agora"),
            (120.0, "pergunta importante para voce?"),
            (160.0, "em resumo e isso tudo agora"),
            (200.0, "fechamento final obrigado a todos"),
        ],
        duration=210.0,
    )
    broll = _broll_manifest(
        [
            (120.0, 124.0, True),
            (40.0, 44.0, False),
        ]
    )

    suggestions = suggest_camera_fx(
        transcript, broll_manifest=broll, max_effects=10
    )

    by_start = {round(item.start_sec): item.effect for item in suggestions}
    assert by_start[0] == "snap_zoom_in"
    assert by_start[40] == "jump_punch_in"
    assert by_start[80] == "jump_punch_in"
    assert 120 not in by_start
    assert by_start[160] == "zoom_out"
    assert by_start[200] == "zoom_out"
    assert all(item.score >= 2.5 for item in suggestions)
    pivot = next(item for item in suggestions if item.start_sec == 40.0)
    assert pivot.spoken_text == "mas na verdade o segredo e outro"
    assert pivot.trigger_reason.startswith("semantic_pivot")



def test_suggest_camera_fx_all_broll_covered_returns_empty() -> None:
    transcript = _fx_transcript(
        [
            (0.0, "linha calma continua aqui"),
            (4.0, "linha calma continua sempre"),
            (8.0, "linha calma continua ainda"),
        ],
        duration=12.0,
    )
    broll = _broll_manifest([(0.0, 12.0, True)])

    assert suggest_camera_fx(transcript, broll_manifest=broll) == []


def test_suggest_camera_fx_ignores_generic_continuous_speech() -> None:
    specs = [
        (100.0 + index * 4.0, "linha calma continua sempre")
        for index in range(11)
    ]
    specs.append((200.0, "em resumo final agora"))
    transcript = _fx_transcript(specs, duration=210.0)

    suggestions = suggest_camera_fx(transcript)

    effects = [item.effect for item in suggestions]
    assert "micro_drift" not in effects
    assert [item.effect for item in suggestions] == ["zoom_out"]
    assert suggestions[0].start_sec == pytest.approx(200.0)


def test_suggest_camera_fx_ignores_isolated_number_without_unit() -> None:
    transcript = _fx_transcript(
        [
            (20.0, "sao 42 itens finais agora"),
            (60.0, "em resumo final agora"),
        ],
        duration=70.0,
    )

    suggestions = suggest_camera_fx(transcript)

    assert [item.start_sec for item in suggestions] == [60.0]
    assert suggestions[0].effect == "zoom_out"


def test_suggest_camera_fx_avoids_motion_manifest_windows() -> None:
    transcript = _fx_transcript(
        [
            (0.0, "gancho inicial forte aqui"),
            (40.0, "mas na verdade o segredo e outro"),
            (120.0, "em resumo final agora"),
        ],
        duration=130.0,
    )
    motion = _broll_manifest([(40.0, 44.0, True)]).model_copy(
        update={"stage": "motion"}
    )

    suggestions = suggest_camera_fx(transcript, motion_manifest=motion)

    starts = {round(item.start_sec) for item in suggestions}
    assert starts == {0, 120}


def test_compute_min_readable_duration_floors_and_cap() -> None:
    rows = [
        {"criterion": "Tempo", "left": "2h", "right": "20min"},
        {"criterion": "Custo", "left": "alto", "right": "baixo"},
        {"criterion": "Risco", "left": "maior", "right": "menor"},
        {"criterion": "Escala", "left": "local", "right": "global"},
    ]
    table = compute_min_readable_duration(
        "comparison_table",
        {
            "title": "Antes x depois",
            "left_header": "Antes",
            "right_header": "Depois",
            "rows": rows,
        },
    )
    assert table >= 7.5
    assert (
        compute_min_readable_duration(
            "kpi_counter", {"value_to": 42, "label": "receita"}
        )
        == 4.5
    )
    assert (
        compute_min_readable_duration(
            "timeline_steps",
            {
                "heading": "Roteiro",
                "steps": [
                    {"title": "Um", "subtitle": "dois"},
                    {"title": "Tres", "subtitle": "quatro"},
                ],
            },
        )
        >= 7.5
    )
    many_words = " ".join(["palavra"] * 40)
    assert (
        compute_min_readable_duration(
            "kinetic_title", {"title": many_words}
        )
        == 12.0
    )


def test_no_template_font_below_readable_floor() -> None:
    import re as _re

    all_params = {**_VALID_PARAMS, **_NEW_TEMPLATE_PARAMS}
    assert len(all_params) == 16
    for name, params in all_params.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
        )
        css_sizes = [
            int(value)
            for value in _re.findall(r"font-size:\s*(\d+)px", html_content)
        ]
        svg_sizes = [
            int(value)
            for value in _re.findall(r'font-size="(\d+)"', html_content)
        ]
        assert css_sizes, name
        assert min(css_sizes) >= 26, (name, css_sizes)
        assert all(value >= 26 for value in svg_sizes), (name, svg_sizes)
        assert "max-width: 1580px" in html_content or name in {
            "kinetic_title",
            "quote_card",
            "lower_third",
        }


def test_motion_placement_prerendered_webm_without_template() -> None:
    placement = MotionPlacement(
        kind="graphic",
        start_sec=1.0,
        end_sec=3.0,
        local_path="/tmp/g01.webm",
    )
    assert placement.asset_id == ""
    assert placement.template is None
    assert placement.anchor_text == ""
    assert placement.enforce_reading_time is True
    assert placement.allow_broll_overlap is False
    with pytest.raises(ValidationError, match="missing_motion_template"):
        MotionPlacement(
            kind="graphic",
            start_sec=1.0,
            end_sec=3.0,
        )



def test_matte_preflight_not_cached_fails_fast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_blue_video(tmp_path / "preflight.mp4")
    monkeypatch.setattr(
        subject_matte, "_rembg_available", lambda: True
    )
    monkeypatch.setattr(
        subject_matte, "matte_model_cached", lambda: False
    )
    started = time.monotonic()
    with pytest.raises(
        FileNotFoundError, match="matte_model_not_cached"
    ):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "preflight.webm",
            fps=10,
        )
    assert time.monotonic() - started < 0.5


def test_matte_worker_timeout_kills_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_blue_video(tmp_path / "worker_slow.mp4")
    fake_dir = tmp_path / "fake_rembg_slow"
    fake_dir.mkdir()
    (fake_dir / "rembg.py").write_text(
        "\n".join(
            [
                "import time",
                "",
                "def new_session(_name):",
                "    return object()",
                "",
                "def remove(*args, **kwargs):",
                "    time.sleep(5.0)",
                "    return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(fake_dir))
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="matte_timeout"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "worker_slow.webm",
            fps=10,
            timeout_sec=0.5,
            init_timeout_sec=10.0,
            allow_matte_download=True,
        )
    assert time.monotonic() - started < 2.0


def test_render_html_alpha_webm_fps_cap_and_has_alpha(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Cap"},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    output = tmp_path / "capped.webm"
    probe = render_html_alpha_webm(
        html_content,
        output,
        width=320,
        height=180,
        fps=60,
        duration_sec=1.0,
    )
    assert probe.fps_den > 0
    assert probe.fps_num / probe.fps_den <= 30.0
    assert probe.total_frames <= 31
    assert probe_webm_has_alpha(output) is True


_NEW_TEMPLATE_PARAMS: dict[str, dict] = {
    "line_chart": {
        "title": "Receita",
        "kicker": "2026",
        "unit": "R$ mil",
        "points": [
            {"label": "Jan", "value": 10},
            {"label": "Fev", "value": 18},
        ],
    },
    "donut_chart": {
        "title": "Participação",
        "center_value": "100%",
        "center_label": "total",
        "slices": [
            {"label": "Desktop", "value": 60},
            {"label": "Mobile", "value": 40},
        ],
    },
    "comparison_table": {
        "title": "Antes x depois",
        "left_header": "Antes",
        "right_header": "Depois",
        "winner": "right",
        "rows": [
            {"criterion": "Tempo", "left": "2h", "right": "20min"}
        ],
    },
    "timeline_steps": {
        "heading": "Roteiro",
        "steps": [
            {"title": "Roteiro", "subtitle": "escreva"},
            {"title": "Grave", "subtitle": "filme"},
        ],
    },
    "quote_card": {
        "quote": "Menos, mas melhor.",
        "author": "Dieter Rams",
        "role": "Designer",
    },
    "bullet_checklist": {
        "title": "Checklist",
        "position": "right",
        "items": ["Item um", "Item dois"],
    },
    "code_block": {
        "title": "exemplo.py",
        "language": "python",
        "lines": ["print('ola')", "print('mundo')"],
        "highlight_lines": [1],
    },
    "terminal_command": {
        "command": "uv run pytest -q",
        "output": ["156 passed"],
    },
    "architecture_flow": {
        "title": "Pipeline",
        "nodes": [
            {"label": "Captura"},
            {"label": "Transcreve"},
            {"label": "Publica"},
        ],
    },
    "prompt_card": {
        "prompt": "Explique o conceito em 3 linhas.",
        "model": "modelo-x",
    },
}


def test_twelve_templates_listed_and_rendered() -> None:
    listed = {item["name"]: item for item in list_templates()}
    assert len(listed) == 16
    for name, params in _NEW_TEMPLATE_PARAMS.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=640,
            height=360,
            duration_sec=2.0,
        )
        assert "window.__vfSetTime" in html_content
        assert listed[name]["required"]


def test_new_templates_escape_xss() -> None:
    payload = "<script>alert(1)</script>"
    cases = {
        "line_chart": {**_NEW_TEMPLATE_PARAMS["line_chart"], "title": payload},
        "donut_chart": {
            **_NEW_TEMPLATE_PARAMS["donut_chart"],
            "title": payload,
        },
        "comparison_table": {
            **_NEW_TEMPLATE_PARAMS["comparison_table"],
            "left_header": payload,
        },
        "timeline_steps": {
            **_NEW_TEMPLATE_PARAMS["timeline_steps"],
            "heading": payload,
        },
        "quote_card": {
            **_NEW_TEMPLATE_PARAMS["quote_card"],
            "quote": payload,
        },
        "bullet_checklist": {
            **_NEW_TEMPLATE_PARAMS["bullet_checklist"],
            "items": [payload],
        },
    }
    for name, params in cases.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=640,
            height=360,
            duration_sec=1.0,
        )
        assert "<script>alert(1)" not in html_content


def test_new_template_param_validation() -> None:
    with pytest.raises(
        ValueError, match="line_chart_requires_two_points"
    ):
        render_template(
            "line_chart",
            {"title": "T", "points": [{"label": "A", "value": 1}]},
        )
    with pytest.raises(
        ValueError, match="donut_chart_positive_values_required"
    ):
        render_template(
            "donut_chart",
            {
                "title": "T",
                "slices": [
                    {"label": "A", "value": 0},
                    {"label": "B", "value": 0},
                ],
            },
        )
    with pytest.raises(ValidationError, match="line_chart_requires_two_points"):
        MotionGraphicSpec(
            template="line_chart",
            params={"title": "T", "points": []},
        )


def test_template_theme_injection_and_explicit_accent_priority(
    tmp_path: Path,
) -> None:
    themed = render_template(
        "line_chart",
        _NEW_TEMPLATE_PARAMS["line_chart"],
        theme="bernardes_ai",
    )
    assert "--vf-accent:#38BDF8" in themed

    custom = tmp_path / "tema.json"
    custom.write_text(
        '{"name": "custom", "accent_color": "#112233",'
        ' "secondary_color": "#445566"}',
        encoding="utf-8",
    )
    by_path = render_template(
        "quote_card",
        _NEW_TEMPLATE_PARAMS["quote_card"],
        theme_path=str(custom),
    )
    assert "--vf-accent:#112233" in by_path

    explicit = render_template(
        "kpi_counter",
        {"value_to": 5, "label": "x", "accent_color": "#FF0000"},
        theme="bernardes_ai",
    )
    assert "#FF0000" in explicit


def test_template_portrait_layout() -> None:
    html_content = render_template(
        "comparison_table",
        _NEW_TEMPLATE_PARAMS["comparison_table"],
        width=1080,
        height=1920,
    )
    assert "stage portrait" in html_content
    assert ".stage.portrait .wide-card" in html_content


def test_new_camera_fx_effects_keyframes() -> None:
    def widths(effect: str) -> list[int]:
        return [
            int(item["width"])
            for item in build_camera_fx_keyframes(
                effect,  # type: ignore[arg-type]
                duration_frames=90,
                width=1280,
                height=720,
                fps=30,
            )
        ]

    jump = build_camera_fx_keyframes(
        "jump_punch_in",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert len(jump) == 2
    assert all(
        int(item["width"]) == int(round(1280 * 1.15)) for item in jump
    )

    snap_in = build_camera_fx_keyframes(
        "snap_zoom_in",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert int(snap_in[1]["frame_offset"]) == 6
    assert int(snap_in[1]["width"]) == int(round(1280 * 1.14))

    snap_out = build_camera_fx_keyframes(
        "snap_zoom_out",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert int(snap_out[0]["width"]) == int(round(1280 * 1.18))
    assert int(snap_out[-1]["width"]) == 1280

    micro = build_camera_fx_keyframes(
        "micro_drift",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert 5 <= len(micro) <= 7
    assert all(
        abs(float(item["rotation"])) <= 0.3 for item in micro
    )
    assert any(
        abs(float(item["rotation"])) > 0.05 for item in micro
    )
    assert all(
        int(item["width"]) == int(round(1280 * 1.04)) for item in micro
    )


def test_browser_session_single_launch_two_renders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    launches = {"count": 0}
    original_launch = __import__(
        "vf_motion.renderer", fromlist=["_launch_browser"]
    )._launch_browser

    def counting_launch(playwright, executable, *args, **kwargs):
        launches["count"] += 1
        return original_launch(playwright, executable, *args, **kwargs)

    monkeypatch.setattr(
        "vf_motion.renderer._launch_browser", counting_launch
    )
    with MotionBrowserSession() as session:
        for index in range(2):
            html_content = render_template(
                "kinetic_title",
                {"title": f"T {index}"},
                width=320,
                height=180,
                duration_sec=1.0,
            )
            dest = tmp_path / f"shared{index}.webm"
            probe = render_html_alpha_webm(
                html_content,
                dest,
                width=320,
                height=180,
                fps=10,
                duration_sec=1.0,
                browser=session.browser,
            )
            assert probe.has_video is True
            assert probe_webm_has_alpha(dest) is True
    assert launches["count"] == 1


@pytest.mark.integration
def test_new_template_real_render_has_alpha(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    for name in ("line_chart", "comparison_table"):
        output = tmp_path / f"{name}.webm"
        html_content = render_template(
            name,  # type: ignore[arg-type]
            _NEW_TEMPLATE_PARAMS[name],
            width=640,
            height=360,
            duration_sec=1.5,
        )
        probe = render_html_alpha_webm(
            html_content,
            output,
            width=640,
            height=360,
            fps=10,
            duration_sec=1.5,
        )
        assert probe.has_video is True
        assert probe_webm_has_alpha(output) is True


def test_browser_session_inside_event_loop_single_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    launches = {"count": 0}
    original_launch = __import__(
        "vf_motion.renderer", fromlist=["_launch_browser"]
    )._launch_browser

    def counting_launch(playwright, executable, *args, **kwargs):
        launches["count"] += 1
        return original_launch(playwright, executable, *args, **kwargs)

    monkeypatch.setattr(
        "vf_motion.renderer._launch_browser", counting_launch
    )

    async def _run() -> list[Path]:
        outputs: list[Path] = []
        with MotionBrowserSession() as session:
            assert session._executor is not None
            for index in range(2):
                html_content = render_template(
                    "kinetic_title",
                    {"title": f"A {index}"},
                    width=320,
                    height=180,
                    duration_sec=1.0,
                )
                dest = tmp_path / f"async{index}.webm"
                probe = render_html_alpha_webm(
                    html_content,
                    dest,
                    width=320,
                    height=180,
                    fps=10,
                    duration_sec=1.0,
                    browser=session,
                )
                assert probe.has_video is True
                assert probe_webm_has_alpha(dest) is True
                outputs.append(dest)
            assert session.browser is not None
            assert session._executor is not None
        assert session.browser is None
        assert session._executor is None
        return outputs

    outputs = asyncio.run(_run())
    assert len(outputs) == 2
    assert launches["count"] == 1


def test_isolated_render_real_alpha(tmp_path: Path) -> None:
    from vf_motion.renderer import render_html_alpha_webm_isolated

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Isolado"},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    dest = tmp_path / "isolated.webm"
    probe = render_html_alpha_webm_isolated(
        html_content,
        dest,
        width=320,
        height=180,
        fps=10,
        duration_sec=1.0,
    )
    assert probe.has_video is True
    assert dest.is_file()
    assert probe_webm_has_alpha(dest) is True


def test_isolated_render_timeout_kills_worker_fast(
    tmp_path: Path,
) -> None:
    from vf_motion.renderer import render_html_alpha_webm_isolated

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Lento"},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="motion_render_timeout"):
        render_html_alpha_webm_isolated(
            html_content,
            tmp_path / "slow.webm",
            width=320,
            height=180,
            fps=10,
            duration_sec=1.0,
            timeout_sec=0.05,
        )
    assert time.monotonic() - started < 3.0


def test_render_template_rejects_nan_and_inf_values() -> None:
    line_html = render_template(
        "line_chart",
        {
            "title": "Serie",
            "points": [
                {"label": "jan", "value": float("nan")},
                {"label": "fev", "value": float("inf")},
                {"label": "mar", "value": 3},
            ],
        },
        width=640,
        height=360,
        duration_sec=1.0,
    )
    assert "NaN" not in line_html
    assert "Infinity" not in line_html
    assert "nan" not in line_html.casefold().replace("finance", "")

    donut_html = render_template(
        "donut_chart",
        {
            "title": "Parte",
            "slices": [
                {"label": "a", "value": float("nan")},
                {"label": "b", "value": 2},
            ],
        },
        width=640,
        height=360,
        duration_sec=1.0,
    )
    assert "NaN" not in donut_html
    assert "Infinity" not in donut_html


def test_suggest_camera_fx_snaps_to_v1_cut() -> None:
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_motion.camera_fx import suggest_camera_fx

    def _sentence(sid: int, start: float, end: float, text: str):
        words = text.split()
        step = (end - start) / len(words)
        return EditedSentence(
            id=sid,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            text=text,
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start + i * step,
                    edited_end_sec=start + (i + 1) * step,
                    source_start_sec=start + i * step,
                    source_end_sec=start + (i + 1) * step,
                )
                for i, word in enumerate(words)
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[
            _sentence(0, 10.15, 12.0, "voce ja viu isso aqui?"),
        ],
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=300,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=300,
            source_in_frame=300,
            duration_frames=300,
            av_group_key="cut-2",
        ),
    ]
    base = BaseTimeline(
        source_video="/tmp/source.mp4",
        edited_duration_sec=20.0,
        profile=KdenliveProfile(
            width=1280, height=720, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path="/tmp/source.mp4",
                kind="video",
                duration_frames=600,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
        ],
    )
    suggestions = suggest_camera_fx(
        transcript, base_timeline=base
    )
    assert suggestions
    assert suggestions[0].start_sec == pytest.approx(10.0)


def test_snap_to_v1_boundaries_rejects_blocked_and_shrink() -> None:
    from types import SimpleNamespace

    from vf_motion.camera_fx import _snap_to_v1_boundaries
    from vf_motion.models import CameraFxSuggestion

    def _clip(start_frame: int, duration: int):
        return SimpleNamespace(
            timeline_in_frame=start_frame,
            duration_frames=duration,
        )

    base = SimpleNamespace(
        profile=SimpleNamespace(fps_num=30, fps_den=1),
        tracks=[
            SimpleNamespace(
                kind="video",
                clips=[_clip(0, 300), _clip(300, 300)],
            )
        ],
    )
    blocked = [
        CameraFxSuggestion(
            start_sec=10.15, end_sec=12.0, effect="punch_in"
        )
    ]
    snapped = _snap_to_v1_boundaries(
        blocked, base, blocked_windows=[(9.5, 10.5)], duration_sec=20.0
    )
    # Snapping start to the 10.0 cut would intersect the blocked
    # window, so the original edge is kept.
    assert snapped[0].start_sec == pytest.approx(10.15)

    shrinking = [
        CameraFxSuggestion(
            start_sec=9.9, end_sec=10.4, effect="punch_in"
        )
    ]
    snapped2 = _snap_to_v1_boundaries(
        shrinking, base, blocked_windows=[], duration_sec=20.0
    )
    # Either snap would shrink below 1.0 s: keep original edges.
    assert snapped2[0].start_sec == pytest.approx(9.9)
    assert snapped2[0].end_sec == pytest.approx(10.4)

    beyond = [
        CameraFxSuggestion(
            start_sec=18.0, end_sec=19.9, effect="punch_in"
        )
    ]
    snapped3 = _snap_to_v1_boundaries(
        beyond, base, blocked_windows=[], duration_sec=19.95
    )
    assert snapped3[0].end_sec == pytest.approx(19.9)

    free = [
        CameraFxSuggestion(
            start_sec=10.15, end_sec=12.0, effect="punch_in"
        )
    ]
    snapped4 = _snap_to_v1_boundaries(
        free, base, blocked_windows=[], duration_sec=20.0
    )
    assert snapped4[0].start_sec == pytest.approx(10.0)


def test_quote_card_long_quote_no_overlap_or_header() -> None:
    quote = " ".join(["palavra"] * 30)
    html_content = render_template(
        "quote_card", {"quote": quote}
    )
    assert "FAA" not in html_content
    assert "quote-mark" in html_content
    # Decorative quote glyph is its own block, never absolute.
    mark_block = html_content.split(".quote-mark", 1)[1].split("}", 1)[0]
    assert "display: block" in mark_block
    assert "absolute" not in mark_block
    # 239-char quote truncates at a word boundary with ellipsis
    # and shrinks the font tier.
    assert "font-size:34px" in html_content
    over = render_template(
        "quote_card", {"quote": " ".join(["termo"] * 60)}
    )
    assert "…" in over
    assert "FAA" not in over


def test_real_render_lower_third_and_quote_have_alpha(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    cases = {
        "lower_third": {"name": "Ana Silva", "role": "Especialista"},
        "quote_card": {
            "quote": "Menos, mas melhor sempre.",
            "author": "Dieter Rams",
        },
    }
    for template, params in cases.items():
        html_content = render_template(
            template, params, width=640, height=360
        )
        out = tmp_path / f"{template}.webm"
        probe = render_html_alpha_webm(
            html_content,
            out,
            width=640,
            height=360,
            fps=10,
            duration_sec=0.5,
        )
        assert probe.has_video
        assert probe_webm_has_alpha(out) is True


def test_technical_templates_render_and_escape() -> None:
    code_html = render_template(
        "code_block",
        {
            "language": "python",
            "lines": ["<script>alert(1)</script>", "a & b"],
            "highlight_lines": [1],
        },
    )
    assert "&lt;script&gt;" in code_html
    assert "<script>alert" not in code_html
    assert "code-line hl" in code_html
    flow_html = render_template(
        "architecture_flow",
        {"nodes": [{"label": "A"}, {"label": "B"}, {"label": "C"}]},
    )
    assert "flow-label" in flow_html
    assert flow_html.count("fn0") >= 1
    with pytest.raises(
        ValueError, match="architecture_flow:nodes"
    ):
        render_template("architecture_flow", {"nodes": []})


def test_terminal_command_webm_has_alpha(tmp_path: Path) -> None:
    html_content = render_template(
        "terminal_command",
        {"command": "uv run pytest -q", "output": ["156 passed"]},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    output = tmp_path / "terminal.webm"
    render_html_alpha_webm(
        html_content,
        output,
        width=320,
        height=180,
        fps=30,
        duration_sec=1.0,
    )
    assert probe_webm_has_alpha(output) is True


def test_camera_fx_hard_cut_curves() -> None:
    def scales(effect: str, frames: int = 90):
        kfs = build_camera_fx_keyframes(
            effect,  # type: ignore[arg-type]
            duration_frames=frames,
            width=1920,
            height=1080,
        )
        return [
            (int(k["frame_offset"]), round(int(k["width"]) / 1920, 3))
            for k in kfs
        ]

    drop_in = scales("drop_in")
    assert drop_in[0] == (0, 1.0)
    assert drop_in[1] == (1, 1.14)
    assert drop_in[-1] == (89, 1.14)
    drop_out = scales("drop_out")
    assert drop_out[0] == (0, 1.14)
    assert drop_out[-2] == (88, 1.14)
    assert drop_out[-1] == (89, 1.0)
    combo_in = scales("drop_in_slow_zoom_out")
    assert combo_in[0] == (0, 1.0)
    assert combo_in[1] == (1, 1.14)
    assert combo_in[-1] == (89, 1.0)
    combo_out = scales("slow_zoom_in_drop_out")
    assert combo_out[0] == (0, 1.0)
    assert combo_out[-2] == (88, 1.14)
    assert combo_out[-1] == (89, 1.0)
    tiny = scales("drop_out", frames=2)
    offsets = [offset for offset, _s in tiny]
    assert offsets == sorted(set(offsets))


def test_suggest_camera_fx_hybrid_fills_without_repeat() -> None:
    from vf_motion.camera_fx import suggest_camera_fx

    sentences = []
    for index in range(24):
        start = index * 5.0
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=start + 4.0,
                source_start_sec=start,
                source_end_sec=start + 4.0,
                text=f"frase comum numero {index} aqui",
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start,
                        edited_end_sec=start + 1.0,
                        source_start_sec=start,
                        source_end_sec=start + 1.0,
                    )
                    for token in "frase comum numero aqui".split()
                ],
            )
        )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=120.0,
        sentences=sentences,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=30.0,
                end_sec=60.0,
                duration_sec=30.0,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    allowed = [
        "zoom_in",
        "zoom_out",
        "drop_in",
        "drop_out",
        "drop_in_slow_zoom_out",
        "slow_zoom_in_drop_out",
    ]
    suggestions = suggest_camera_fx(
        transcript,
        broll_manifest=broll,
        max_effects=20,
        mode="hybrid",
        allowed_effects=allowed,  # type: ignore[arg-type]
    )
    assert suggestions
    for item in suggestions:
        assert item.effect in allowed
        assert not (
            item.start_sec < 60.0 and item.end_sec > 30.0
        )
    for previous, current in zip(
        suggestions, suggestions[1:], strict=False
    ):
        assert current.effect != previous.effect
    assert any(item.start_sec < 30.0 for item in suggestions)
    assert any(item.start_sec >= 60.0 for item in suggestions)


def test_suggest_camera_fx_hybrid_spoken_text_and_allow_cadence_fill() -> None:
    specs = [
        (index * 5.0, f"frase comum numero {index} aqui")
        for index in range(24)
    ]
    transcript = _fx_transcript(specs, duration=120.0)
    allowed = [
        "zoom_in",
        "zoom_out",
        "drop_in",
        "drop_out",
        "drop_in_slow_zoom_out",
        "slow_zoom_in_drop_out",
    ]
    suggestions = suggest_camera_fx(
        transcript,
        max_effects=20,
        mode="hybrid",
        allowed_effects=allowed,  # type: ignore[arg-type]
    )
    assert suggestions
    assert any(item.reason == "cadence_fill" for item in suggestions)
    assert all(item.spoken_text.strip() for item in suggestions)
    sentence_texts = {sentence.text for sentence in transcript.sentences}
    for item in suggestions:
        if item.reason == "cadence_fill":
            assert item.spoken_text in sentence_texts

    disabled = suggest_camera_fx(
        transcript,
        max_effects=20,
        mode="hybrid",
        allowed_effects=allowed,  # type: ignore[arg-type]
        allow_cadence_fill=False,
    )
    assert disabled
    assert all(item.reason != "cadence_fill" for item in disabled)
    assert all(item.spoken_text.strip() for item in disabled)

    sparse = _fx_transcript(
        [(0.0, "gancho inicial forte aqui")],
        duration=80.0,
    )
    sparse_suggestions = suggest_camera_fx(
        sparse,
        max_effects=20,
        mode="cadence",
        allowed_effects=allowed,  # type: ignore[arg-type]
    )
    assert all(item.spoken_text.strip() for item in sparse_suggestions)
    assert all(
        item.reason != "cadence_fill" for item in sparse_suggestions
    )


def test_placement_duration_sec_derives_end() -> None:
    placement = MotionPlacement(
        kind="graphic",
        template="lower_third",
        start_sec=5.0,
        duration_sec=4.0,
        params={"name": "Ana"},
    )
    assert placement.end_sec == 9.0
    with pytest.raises(ValidationError) as excinfo:
        MotionPlacement(
            kind="graphic",
            template="lower_third",
            start_sec=5.0,
            params={"name": "Ana"},
        )
    assert "duration_sec" in str(excinfo.value)


def test_batch_render_single_browser_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_motion.renderer as renderer_module
    from vf_motion.renderer import (
        HtmlBatchRenderJob,
        render_html_alpha_webm_batch,
    )
    from vf_motion.templates import render_template

    launches = {"count": 0}
    real_launch = renderer_module._launch_browser

    def counting_launch(*args, **kwargs):
        launches["count"] += 1
        return real_launch(*args, **kwargs)

    monkeypatch.setattr(
        renderer_module, "_launch_browser", counting_launch
    )
    jobs = []
    for index in range(2):
        html = render_template(
            "terminal_command",
            {"command": f"echo {index}", "output": ["ok"]},
            width=320,
            height=180,
            duration_sec=1.0,
        )
        jobs.append(
            HtmlBatchRenderJob(
                html_content=html,
                output_webm=tmp_path / f"batch{index}.webm",
                asset_id=f"g{index}",
                width=320,
                height=180,
                fps=30,
                duration_sec=1.0,
            )
        )
    events: list[dict] = []
    probes, errors = render_html_alpha_webm_batch(
        jobs,
        per_item_timeout_sec=60.0,
        progress_callback=events.append,
    )
    assert errors == {}
    assert launches["count"] == 1
    for index in range(2):
        assert probe_webm_has_alpha(
            tmp_path / f"batch{index}.webm"
        ) is True
    kinds = [event["type"] for event in events]
    assert kinds.count("item_started") == 2
    assert kinds.count("item_done") == 2
    assert probes[f"g{0}"].has_video is True


def test_suggest_camera_fx_avoids_occupancy_windows() -> None:
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    transcript = _fx_transcript(
        [
            (0.0, "gancho inicial forte aqui"),
            (40.0, "mas na verdade o segredo e outro"),
            (200.0, "fechamento final obrigado a todos"),
        ],
        duration=210.0,
    )
    occupancy = TimelineOccupancy(
        windows=[
            OccupancyInterval(track="V2", start_sec=0.0, end_sec=4.0),
            OccupancyInterval(
                track="screen_recording", start_sec=40.0, end_sec=44.0
            ),
            OccupancyInterval(track="V3", start_sec=80.0, end_sec=90.0),
        ]
    )
    suggestions = suggest_camera_fx(
        transcript, occupancy=occupancy, max_effects=10
    )
    starts = [round(item.start_sec) for item in suggestions]
    assert 0 not in starts
    assert 40 not in starts
    assert 200 in starts


def test_all_templates_dock_classes_and_contrast() -> None:
    entries = list_templates()
    assert len(entries) == 16
    for entry in entries:
        name = entry["name"]
        params = entry["example_params"]
        right = render_template(
            name,
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
            dock="right",
        )
        assert "dock-right" in right, name
        assert ".stage.dock-right" in right, name
        assert "max-width: 38vw" in right, name
        assert "rgba(15, 23, 42, 0.94)" in right, name
        bottom = render_template(
            name,
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
            dock="bottom",
        )
        assert "dock-bottom" in bottom, name
        assert ".stage.dock-bottom" in bottom, name
        assert "max-width: 82vw" in bottom, name
        assert "var(--vf-bottom-safe" in bottom, name
        auto = render_template(
            name,
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
        )
        assert 'class="stage dock-center"' not in auto, name
        assert 'class="stage portrait dock-center"' not in auto, name


def test_dock_right_keeps_face_rect_transparent(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    cases = {
        "quote_card": {
            "quote": "Menos, mas melhor.",
            "author": "Dieter Rams",
            "role": "Designer",
        },
        "kpi_counter": _VALID_PARAMS["kpi_counter"],
    }
    for name, params in cases.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=1920,
            height=1080,
            duration_sec=1.0,
            dock="right",
        )
        output = tmp_path / f"{name}_dock.webm"
        render_html_alpha_webm(
            html_content,
            output,
            width=1920,
            height=1080,
            fps=10,
            duration_sec=1.0,
        )
        frame = _extract_png_rgba(output, 0.5, tmp_path)
        assert frame.shape == (1080, 1920, 4), name
        alpha = frame[:, :, 3]
        assert int(alpha.max()) > 0, name
        face_rect = alpha[180:680, 720:1140]
        assert int(face_rect.max()) == 0, name


def test_motion_placement_template_kind_coercion() -> None:
    coerced = MotionPlacement(
        asset_id="g01",
        kind="lower_third",  # type: ignore[arg-type]
        start_sec=0.5,
        end_sec=2.0,
        params={"name": "Ana"},
    )
    assert coerced.kind == "graphic"
    assert coerced.template == "lower_third"
    with pytest.raises(ValidationError):
        MotionPlacement(
            asset_id="g02",
            kind="lower_third",  # type: ignore[arg-type]
            template="bar_chart",
            start_sec=0.5,
            end_sec=2.0,
            params={"name": "Ana"},
        )
    with pytest.raises(ValidationError):
        MotionPlacement(
            asset_id="g03",
            kind="invalido",  # type: ignore[arg-type]
            start_sec=0.5,
            end_sec=2.0,
        )


def test_text_behind_sign_breaks_long_text_balanced() -> None:
    from vf_motion.templates import _text_behind_sign

    long_text = "Uma frase bem longa para o letreiro"
    html = _text_behind_sign(long_text)
    assert html.count("<br>") == 1
    assert "max-width: 78vw" in html
    assert "line-height: 0.94" in html
    left, right = html.split(
        '<div class="kinetic-title"', 1
    )[1].split("</div>", 1)[0].split("<br>")
    left_text = left.rsplit(">", 1)[-1]
    right_text = right
    assert abs(len(left_text) - len(right_text)) <= 6
    short_html = _text_behind_sign("Oi")
    assert "<br>" not in short_html
    rendered = render_template(
        "kinetic_title",
        {"title": long_text},
        width=1920,
        height=1080,
        duration_sec=2.0,
    )
    assert "<br>" in rendered
    assert "max-width: 78vw" in rendered
    assert "line-height: 0.94" in rendered
    params_html = _text_behind_sign(
        {"text": long_text, "subtitle": "sub"}
    )
    assert "<br>" in params_html
    assert "sub" in params_html
````

## File: vf-motion/tests/test_motion_phase2_kdenlive_and_mcp.py
````python
from __future__ import annotations

import asyncio
import json
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from fastmcp import Client
from PIL import Image
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt

from vf_motion import mcp_server, setup_local
from vf_motion.pipeline import apply_motion_project, render_motion_kdenlive
from vf_motion.subject_matte import matte_model_cached

ROOT = Path(__file__).resolve().parents[1]
WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    seconds: float = 6.0,
    color: str = "blue",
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
        stage="motion_e2e_video",
    )
    return path


def _write_ass(path: Path) -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                f"PlayResX: {WIDTH}",
                f"PlayResY: {HEIGHT}",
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
                    "Dialogue: 0,0:00:02.00,0:00:04.00,Test,,0,0,0,,"
                    "LEGENDA"
                ),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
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
                duration_frames=180,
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
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
        )
        for index, token in enumerate(["fala", "simulada"])
    ]
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=4.0,
                source_start_sec=2.0,
                source_end_sec=4.0,
                text="fala simulada",
                words=words,
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)

    ass = _write_ass(work / "captions.ass")
    captions = StageManifest(
        stage="captions",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass.resolve()),
                start_sec=2.0,
                end_sec=4.0,
                duration_sec=2.0,
                z_hint=40,
            )
        ],
        created_at_utc=datetime.now(UTC).isoformat(),
    )
    captions_path = work / "manifests" / "captions.json"
    write_json_atomic(captions_path, captions)

    broll_file = _make_video(
        work / "broll_real.mp4",
        seconds=2.0,
        color="green",
    )
    broll = StageManifest(
        stage="broll",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="broll_one",
                stage="broll",
                kind="video",
                path=str(broll_file.resolve()),
                start_sec=3.0,
                end_sec=4.0,
                duration_sec=1.0,
                z_hint=10,
                meta={"asset_duration_frames": 90},
            )
        ],
        created_at_utc=datetime.now(UTC).isoformat(),
    )
    broll_path = work / "manifests" / "broll.json"
    write_json_atomic(broll_path, broll)

    audio_file = work / "music_dummy.wav"
    audio_file.write_bytes(b"dummy music")
    audio_manifest = StageManifest(
        stage="audio",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="music_bed",
                stage="audio",
                kind="music",
                path=str(audio_file.resolve()),
                start_sec=0.0,
                end_sec=6.0,
                duration_sec=6.0,
            )
        ],
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={"dialogue_gain_db": 0.0},
    )
    audio_path = work / "manifests" / "audio.json"
    write_json_atomic(audio_path, audio_manifest)

    job = JobState(
        job_id="motion-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut", "captions", "broll", "audio"],
        manifests={
            "captions": str(captions_path.resolve()),
            "broll": str(broll_path.resolve()),
            "audio": str(audio_path.resolve()),
        },
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _fake_segment(frame: np.ndarray) -> np.ndarray:
    height, width = frame.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    mask[height // 4 : 3 * height // 4, int(width * 0.4) : int(width * 0.6)] = 255
    return mask


def _raising_segment(frame: np.ndarray) -> np.ndarray:
    raise RuntimeError("matte_dependency_missing")


def _invalid_matte_segment(frame: np.ndarray) -> np.ndarray:
    raise ValueError("invalid_matte_source")


def _extract_rgb(
    path: Path,
    seconds: float,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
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
    return data.reshape(HEIGHT, WIDTH, 3)


@pytest.mark.integration
def test_motion_cumulative_e2e_and_melt_transparency(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    green_image = tmp_path / "green.png"
    Image.new("RGB", (800, 600), (20, 220, 20)).save(
        green_image, format="PNG"
    )
    job_path = _job(tmp_path, video)
    output = tmp_path / "motion out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "kpi_main",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "template": "kpi_counter",
                "params": {
                    "value_from": 0,
                    "value_to": 42,
                    "label": "receita",
                    "accent_color": "#FFD60A",
                },
                "title": "KPI principal",
            },
            {
                "asset_id": "persp_main",
                "kind": "perspective_25d",
                "start_sec": 2.5,
                "end_sec": 4.0,
                "local_path": str(green_image),
                "preset": "tilt_left",
                "title": "Perspectiva 2.5D",
            },
            {
                "asset_id": "behind_main",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "TEXTO ATRAS",
                "title": "Texto atrás",
            },
        ],
        matte_segment_fn=_fake_segment,
    )
    assert not list(output.rglob("*.mp4"))
    assert result.placement_count == 3
    assert Path(result.review_html_path).is_file()
    review = Path(result.review_html_path).read_text(encoding="utf-8")
    assert "KPI principal" in review
    assert "TEXTO ATRAS" in review

    job = read_json_model(Path(result.job_state_path), JobState)
    assert set(job.manifests) == {
        "captions",
        "broll",
        "audio",
        "motion",
    }
    assert "motion" in job.completed_stages
    for stage in ("captions", "broll", "audio"):
        preserved = read_json_model(
            Path(job.manifests[stage]),
            StageManifest,
        )
        assert preserved.stage == stage

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert manifest.stage == "motion"
    by_z = {}
    for asset in manifest.assets:
        by_z.setdefault(asset.z_hint, []).append(asset.asset_id)
    assert 15 in by_z and 20 in by_z and 30 in by_z
    assert len(manifest.assets) == 4
    for asset in manifest.assets:
        assert Path(asset.path).is_file()

    root = ET.parse(result.kdenlive_path).getroot()
    services = {
        prop.text
        for prop in root.findall(
            ".//filter/property[@name='mlt_service']"
        )
    }
    assert "frei0r.c0rners" in services

    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 3
    assert report["subtitle_file"]

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "motion_render.mp4",
        mode="preview",
        use_nvenc=False,
    )
    graphic_frame = _extract_rgb(
        Path(rendered.output_path), 1.0, tmp_path
    )
    # v1.15.0 face-safe dock: with no scene_map the KPI docks to
    # the right (index 0) instead of the old bottom-left corner.
    kpi_asset = next(
        asset for asset in manifest.assets
        if asset.asset_id == "kpi_main"
    )
    assert kpi_asset.meta.get("dock") == "right"
    card_region = graphic_frame[310:410, 950:1230].astype(float)
    assert float(card_region[:, :, 0].mean()) > 8.0
    outside_card = graphic_frame[10, 640].astype(int)
    assert outside_card[2] > outside_card[0] + 20

    perspective_frame = _extract_rgb(
        Path(rendered.output_path), 3.2, tmp_path
    )
    center = perspective_frame[360, 640].astype(int)
    assert center[1] > center[0] + 20

    behind_frame = _extract_rgb(
        Path(rendered.output_path), 5.2, tmp_path
    )
    presenter_center = behind_frame[360, 640].astype(int)
    assert presenter_center[2] > presenter_center[0] + 20
    yellow = (
        (behind_frame[:, :, 0] > 150)
        & (behind_frame[:, :, 1] > 150)
        & (behind_frame[:, :, 2] < 120)
    )
    assert int(yellow.sum()) > 50


def test_mcp_tools_templates_render_and_errors(tmp_path: Path) -> None:
    async def _run() -> tuple[dict, dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "motion_health",
                "motion_templates",
                "motion_render_graphic",
                "motion_capture_web_scroll",
                "motion_apply",
                "motion_render",
                "motion_suggest_camera_fx",
                "motion_locate_phrase",
                "motion_status",
                "motion_cancel",
                "motion_apply_review",
            }
            templates = await client.call_tool("motion_templates", {})
            unknown = await client.call_tool(
                "motion_render_graphic",
                {
                    "output_dir": str(tmp_path / "unknown"),
                    "template": "nope",
                    "params": {},
                },
            )
            health = await client.call_tool("motion_health", {})
            return templates.data, unknown.data, health.data, {}

    templates, unknown, health, _extra = asyncio.run(_run())
    assert templates["ok"] is True
    assert templates["count"] == 16
    assert {item["name"] for item in templates["templates"]} == {
        "kpi_counter",
        "bar_chart",
        "lower_third",
        "news_card",
        "kinetic_title",
        "callout_box",
        "line_chart",
        "donut_chart",
        "comparison_table",
        "timeline_steps",
        "quote_card",
        "bullet_checklist",
        "code_block",
        "terminal_command",
        "architecture_flow",
        "prompt_card",
    }
    assert unknown["ok"] is False
    assert unknown["error_code"] == "unknown_motion_template"
    assert health["ok"] is True
    assert "browser_path" in health
    assert "playwright_ok" in health
    assert "matte_ok" in health
    assert health["matte_ok"] is bool(health["matte_health"]["ok"])
    assert "matte_installed" in health
    assert "matte_health" in health
    assert "model_cached" in health["matte_health"]
    assert "frei0r_corners_ok" in health

    if find_windows_browser() is not None:

        async def _render() -> dict:
            async with Client(mcp_server.mcp) as client:
                rendered = await client.call_tool(
                    "motion_render_graphic",
                    {
                        "output_dir": str(tmp_path / "graphic"),
                        "template": "kpi_counter",
                        "params": {
                            "value_to": 7,
                            "label": "testes",
                        },
                        "duration_sec": 1.0,
                        "width": 640,
                        "height": 360,
                        "fps": 10,
                        "name": "sample",
                    },
                )
                return rendered.data

        rendered = asyncio.run(_render())
        assert rendered["ok"] is True
        assert Path(rendered["path"]).is_file()


def test_mcp_apply_structured_errors(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", seconds=6.0)
    job_path = _job(tmp_path, video)

    async def _run() -> tuple[dict, dict]:
        async with Client(mcp_server.mcp) as client:
            empty = await client.call_tool(
                "motion_apply",
                {
                    "output_dir": str(tmp_path / "empty"),
                    "items": [],
                    "job_state_path": str(job_path),
                },
            )
            out_of_bounds = await client.call_tool(
                "motion_apply",
                {
                    "output_dir": str(tmp_path / "oob"),
                    "job_state_path": str(job_path),
                    "items": [
                        {
                            "asset_id": "behind_late",
                            "kind": "text_behind",
                            "start_sec": 5.0,
                            "end_sec": 9.0,
                            "text": "Tarde demais",
                        }
                    ],
                },
            )
            return empty.data, out_of_bounds.data

    empty, out_of_bounds = asyncio.run(_run())
    assert empty["ok"] is False
    assert empty["error_code"] == "empty_motion_items"
    # duration 4s window itself is within matte limit; timeline bounds
    # (end 9 > edited 6) must be reported as out of bounds by pipeline
    assert out_of_bounds["ok"] is False
    assert out_of_bounds["error_code"] == "motion_out_of_bounds"


def test_cli_health_templates_subprocess() -> None:
    health = subprocess.run(
        ["uv", "run", "vf-motion", "health"],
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
    assert "browser_path" in health_payload

    templates = subprocess.run(
        ["uv", "run", "vf-motion", "templates"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert templates.returncode == 0, templates.stderr
    templates_payload = json.loads(templates.stdout)
    assert templates_payload["count"] == 16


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
    entry = persisted["mcp"]["vf-motion"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        original_agents
    )
    assert (target / "VF_MOTION_GUIDE.md").is_file()
    assert summary["vf_motion_guide"]

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        setup_local.SetupError,
        match="global_config_forbidden",
    ):
        setup_local.run(global_dir, create=True, self_check=False)


def test_wrappers_agents_and_readme_contract() -> None:
    install_wrapper = (ROOT / "instalar_vf_motion.bat").read_text(
        encoding="utf-8"
    )
    prepare_wrapper = (
        ROOT / "preparar_pasta_vf_motion.bat"
    ).read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for wrapper in (install_wrapper, prepare_wrapper):
        assert "v1.18.0" in wrapper
        assert "call" in wrapper.lower()
    assert "instalar_vf_studio.bat" in install_wrapper.lower()
    assert "preparar_pasta_vf_studio.bat" in prepare_wrapper.lower()
    assert len(agents.splitlines()) <= 60
    for tool in (
        "motion_health",
        "motion_templates",
        "motion_render_graphic",
        "motion_apply",
        "motion_render",
        "motion_suggest_camera_fx",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "review_motion.html" in agents
    assert "text_behind" in agents.lower()
    assert "melt" in readme.lower()
    assert "motion_capture_web_scroll" in agents


def _make_red_blue_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=red:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={WIDTH}x{HEIGHT}:d=4:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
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
        stage="motion_2b_video",
    )
    return path


def _job_2b(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "job2b"
    work.mkdir(parents=True, exist_ok=True)
    # Edited: [0,2) shows source red [0,2); [2,6) shows source blue
    # [4,8). Edited-as-source sampling of [2,4] would be red.
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=60,
            av_group_key="cut-red",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=120,
            duration_frames=120,
            av_group_key="cut-blue",
        ),
    ]
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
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
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=4.0,
                source_start_sec=4.0,
                source_end_sec=6.0,
                text="fala simulada",
                words=[
                    EditedWord(
                        word="fala",
                        edited_start_sec=2.0,
                        edited_end_sec=3.0,
                        source_start_sec=4.0,
                        source_end_sec=5.0,
                    )
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="motion-2b",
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


@pytest.mark.integration
def test_text_behind_uses_source_segments_2b_melt(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_red_blue_video(tmp_path / "base2b.mp4")
    job_path = _job_2b(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "motion 2b out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "sign1",
                "kind": "text_behind",
                "start_sec": 2.0,
                "end_sec": 4.0,
                "text": "OI",
                "creator": "Ada Lovelace",
                "license": "CC-BY",
                "license_version": "4.0",
            }
        ],
        matte_segment_fn=_fake_segment,
    )

    assert Path(result.kdenlive_path).name == "base2b_final.kdenlive"
    assert (
        tmp_path
        / "motion 2b out"
        / "stages"
        / "base2b_motion.kdenlive"
    ).is_file()
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    sign_asset = manifest.assets[0]
    assert sign_asset.creator == "Ada Lovelace"
    assert sign_asset.license_version == "4.0"

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "motion2b.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(Path(rendered.output_path), 3.0, tmp_path)
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    # Presenter matte at edited t=1.0 local must come from the blue
    # source segment [4,6], not the red edited-as-source [2,4].
    assert center[2] > center[0] + 30


def test_web_scroll_invalid_url_fails_closed(tmp_path: Path) -> None:
    for bad_url in ("ftp://example.com/page", ""):
        payload = mcp_server.motion_capture_web_scroll_impl(
            str(tmp_path / "scroll"),
            bad_url,
        )
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"


def _write_tall_page(path: Path) -> Path:
    path.write_text(
        "<!doctype html><html><body style='margin:0'>"
        "<div style='height:3000px;background:linear-gradient(#ffffff,#3366ff)'>"
        "pagina longa para rolagem</div></body></html>",
        encoding="utf-8",
    )
    return path


def _serve_page(tmp_path: Path) -> tuple[object, str]:
    import http.server
    import threading
    from functools import partial

    _write_tall_page(tmp_path / "page.html")
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        partial(
            http.server.SimpleHTTPRequestHandler,
            directory=str(tmp_path),
        ),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/page.html"
    return server, url


def test_web_scroll_capture_real_browser(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    server, url = _serve_page(tmp_path)
    try:
        payload = mcp_server.motion_capture_web_scroll_impl(
            str(tmp_path / "scroll"),
            url,
            duration_sec=1.0,
            width=640,
            height=360,
            fps=10,
            scroll_speed_px_s=600.0,
            name="page_scroll",
        )
    finally:
        server.shutdown()  # type: ignore[attr-defined]

    assert payload["ok"] is True
    assert Path(payload["path"]).is_file()
    assert payload["width"] == 640


@pytest.mark.integration
def test_pipeline_web_scroll_kind(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4", seconds=6.0)
    job_path = _job(tmp_path, video)
    server, url = _serve_page(tmp_path)
    try:
        result = apply_motion_project(
            output_dir=tmp_path / "motion scroll out",
            job_state_path=job_path,
            items=[
                {
                    "asset_id": "scroll1",
                    "kind": "web_scroll",
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                    "url": url,
                    "scroll_speed_px_s": 600.0,
                }
            ],
        )
    finally:
        server.shutdown()  # type: ignore[attr-defined]

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.meta.get("web_scroll") is True
    assert asset.source_url == url
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


@pytest.mark.integration
def test_camera_fx_zoom_and_punch_melt_on_v1(tmp_path: Path) -> None:
    # Static white bar on black: zooming V1 moves the bar outward.
    patterned = tmp_path / "pattern.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s={WIDTH}x{HEIGHT}:d=6:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=6",
            "-vf",
            "drawbox=x=1150:y=0:w=40:h=720:color=white:t=fill",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(patterned),
        ],
        timeout=120.0,
        stage="motion_camera_fx_video",
    )
    job_path = _job(tmp_path, patterned)
    output = tmp_path / "camera fx out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "fx_zoom",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 0.5,
                "end_sec": 2.5,
            },
            {
                "asset_id": "fx_punch",
                "kind": "camera_fx",
                "effect": "punch_in",
                "start_sec": 3.0,
                "end_sec": 5.0,
            },
            {
                "asset_id": "fx_tiny",
                "kind": "camera_fx",
                "effect": "zoom_out",
                "start_sec": 5.5,
                "end_sec": 5.8,
            },
        ],
    )
    assert result.warnings == ["camera_fx_clip_too_short:fx_tiny"]
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    fx_items = manifest.meta["v1_camera_fx"]
    assert [item["effect"] for item in fx_items] == [
        "zoom_in",
        "punch_in",
    ]
    punch_widths = [int(kf["width"]) for kf in fx_items[1]["keyframes"]]
    assert max(punch_widths) == int(round(WIDTH * 1.14))
    assert Path(result.kdenlive_path).is_file()

    root = ET.parse(result.kdenlive_path).getroot()
    rects = []
    for item in root.findall(".//playlist/entry/filter"):
        service_el = item.find("property[@name='mlt_service']")
        rect_el = item.find("property[@name='rect']")
        if (
            service_el is not None
            and service_el.text == "qtblend"
            and rect_el is not None
            and rect_el.text
        ):
            rects.append(rect_el.text)
    assert any(str(int(round(WIDTH * 1.14))) in rect for rect in rects)

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "camera_fx.mp4",
        mode="preview",
        use_nvenc=False,
    )

    def bar_centroid(seconds: float) -> float:
        frame = _extract_rgb(Path(rendered.output_path), seconds, tmp_path)
        band = frame[300:420].astype(int)
        white = (
            (band[:, :, 0] > 200)
            & (band[:, :, 1] > 200)
            & (band[:, :, 2] > 200)
        )
        _ys, xs = np.nonzero(white)
        assert len(xs) > 100
        return float(xs.mean())

    early = bar_centroid(0.6)
    late = bar_centroid(2.4)
    assert late > early + 20.0


def test_perspective_blur_bg_prepares_divergent_aspect(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (600, 900), (220, 30, 30)).save(portrait)
    job_path = _job(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "persp blur out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_blur",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            }
        ],
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.path.endswith("_polished.png")
    assert Path(asset.path).is_file()
    assert asset.meta["blur_bg"] is True
    assert asset.meta["width"] > WIDTH
    assert asset.meta["height"] > HEIGHT


@pytest.mark.integration
def test_text_behind_matte_fallback_keeps_sign(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    item = {
        "asset_id": "behind_fb",
        "kind": "text_behind",
        "start_sec": 4.5,
        "end_sec": 6.0,
        "text": "SINAL QUE FICA",
    }

    with pytest.raises(RuntimeError, match="matte_dependency_missing"):
        apply_motion_project(
            output_dir=tmp_path / "behind strict out",
            job_state_path=job_path,
            items=[item],
            matte_segment_fn=_raising_segment,
        )

    result = apply_motion_project(
        output_dir=tmp_path / "behind fallback out",
        job_state_path=job_path,
        items=[item],
        matte_segment_fn=_raising_segment,
        fallback_on_matte_error=True,
    )
    assert result.warnings == [
        "text_behind_matte_failed_sign_only_fallback:"
        "matte_dependency_missing"
    ]
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    sign = manifest.assets[0]
    assert sign.meta.get("text_behind") is True
    assert sign.z_hint == 20
    assert Path(sign.path).is_file()
    assert Path(result.kdenlive_path).is_file()


@pytest.mark.integration
def test_text_behind_invalid_matte_valueerror_fallback_continues_batch(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (220, 30, 30)).save(portrait)
    result = apply_motion_project(
        output_dir=tmp_path / "invalid matte out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_err",
                "kind": "text_behind",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "text": "SINAL FALHA",
                "fallback_on_matte_error": True,
            },
            {
                "asset_id": "persp_next",
                "kind": "perspective_25d",
                "start_sec": 2.5,
                "end_sec": 4.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            },
            {
                "asset_id": "fx_next",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 4.5,
                "end_sec": 5.5,
            },
        ],
        matte_segment_fn=_invalid_matte_segment,
    )
    assert result.status == "completed"
    assert result.items_total == 3
    assert result.items_completed == 3
    assert [entry["status"] for entry in result.items_status] == [
        "ok",
        "ok",
        "ok",
    ]
    assert any(
        warning.startswith(
            "text_behind_matte_failed_sign_only_fallback"
        )
        for warning in result.warnings
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    assert "behind_err" in by_id
    assert "behind_err_fg" not in by_id
    assert by_id["behind_err"].meta.get("text_behind") is True
    assert by_id["behind_err"].meta.get("has_alpha") is True
    assert Path(by_id["behind_err"].path).is_file()
    assert "persp_next" in by_id
    fx_items = manifest.meta.get("v1_camera_fx") or []
    assert [item["asset_id"] for item in fx_items] == ["fx_next"]
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["status"] == "completed"
    assert all(
        entry["status"] == "ok"
        for entry in persisted["items_status"]
    )


def test_apply_writes_intermediate_snapshots_for_non_html_items(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (220, 30, 30)).save(portrait)
    snapshots: list[tuple[int, list[str]]] = []
    original_write = pipeline_module.write_json_atomic

    def recording_write(path, payload, *args, **kwargs):
        if (
            Path(path).name == "motion_apply_result.json"
            and isinstance(payload, dict)
            and payload.get("status") == "running"
        ):
            snapshots.append(
                (
                    int(payload.get("items_completed") or 0),
                    [
                        str(entry.get("asset_id") or "")
                        for entry in payload.get("items_status") or []
                    ],
                )
            )
        return original_write(path, payload, *args, **kwargs)

    monkeypatch.setattr(
        pipeline_module, "write_json_atomic", recording_write
    )
    result = apply_motion_project(
        output_dir=tmp_path / "snapshot out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_snap",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            },
            {
                "asset_id": "fx_snap",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 2.5,
                "end_sec": 4.0,
            },
            {
                "asset_id": "persp_snap2",
                "kind": "perspective_25d",
                "start_sec": 4.5,
                "end_sec": 5.5,
                "local_path": str(portrait),
                "preset": "tilt_right",
            },
        ],
    )
    assert result.status == "completed"
    assert result.items_total == 3
    assert result.items_completed == 3
    progress = [
        (completed, ids)
        for completed, ids in snapshots
        if completed > 0
    ]
    assert list(dict.fromkeys(completed for completed, _ids in progress)) == [
        1,
        2,
        3,
    ]
    latest_by_completed: dict[int, list[str]] = {}
    for completed, ids in progress:
        latest_by_completed[completed] = ids
    assert latest_by_completed[1] == ["persp_snap"]
    assert latest_by_completed[2] == ["persp_snap", "fx_snap"]
    assert latest_by_completed[3] == [
        "persp_snap",
        "fx_snap",
        "persp_snap2",
    ]


def test_apply_matte_timeout_sec_and_live_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.ffmpeg import probe_media

    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(tmp_path / "sign_fixture.webm", alpha=True)
    output = tmp_path / "matte live out"

    def fake_render_graphic(*, dest, **kwargs):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(fixture.read_bytes())
        return probe_media(dest)

    seen: dict = {}

    def fake_matte(source_video, source_segments, output_webm, **kwargs):
        seen["timeout_sec"] = kwargs.get("timeout_sec")
        seen["progress_callback"] = callable(kwargs.get("progress_callback"))
        snap_path = pipeline_module._motion_result_path(output)
        snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
        seen["current_item"] = snapshot.get("current_item")
        seen["eta_present"] = "eta_sec" in snapshot
        callback = kwargs.get("progress_callback")
        if callback is not None:
            callback(1, 15, "matte frame 2")
            updated = json.loads(snap_path.read_text(encoding="utf-8"))
            seen["post_callback_current_item"] = updated.get("current_item")
        output_webm.write_bytes(fixture.read_bytes())
        return probe_media(output_webm)

    monkeypatch.setattr(
        pipeline_module, "_render_graphic", fake_render_graphic
    )
    monkeypatch.setattr(
        pipeline_module, "render_foreground_alpha_webm_from_segments", fake_matte
    )
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "tb01",
                "kind": "text_behind",
                "start_sec": 4.0,
                "end_sec": 6.0,
                "text": "SINAL",
            }
        ],
        matte_timeout_sec=240.0,
        per_item_timeout_sec=45.0,
        matte_segment_fn=_fake_segment,
    )
    assert result.status == "completed"
    assert seen["timeout_sec"] == 240.0
    assert seen["current_item"] == "tb01"
    assert seen["post_callback_current_item"] == "tb01"
    assert seen["progress_callback"] is True
    assert seen["eta_present"] is True


def test_apply_invalid_matte_timeout_sec_fails_closed(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    item = {
        "asset_id": "fx_valid",
        "kind": "camera_fx",
        "effect": "zoom_in",
        "start_sec": 0.5,
        "end_sec": 1.5,
    }
    for index, bad_value in enumerate((0.0, -5.0)):
        with pytest.raises(
            ValueError, match="invalid_matte_timeout_sec"
        ):
            apply_motion_project(
                output_dir=tmp_path / f"invalid matte {index}",
                job_state_path=job_path,
                items=[item],
                matte_timeout_sec=bad_value,
            )
    payload = mcp_server.motion_apply_impl(
        output_dir=str(tmp_path / "invalid matte mcp"),
        items=[item],
        job_state_path=str(job_path),
        matte_timeout_sec=0.0,
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_matte_timeout_sec"


def test_perspective_inherits_creator_from_broll_catalog(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (220, 30, 30)).save(portrait)
    job_path = _job(tmp_path, video)
    output = tmp_path / "persp catalog out"
    output.mkdir(parents=True)
    (output / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": str(portrait.resolve()),
                    "kind": "image",
                    "title": "Portrait",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "provider": "openverse",
                    "source_url": "https://example.test/portrait",
                    "width": 800,
                    "height": 600,
                    "duration_sec": 0.0,
                }
            }
        ),
        encoding="utf-8",
    )

    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_cat",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "local_path": str(portrait),
                "preset": "tilt_left",
            }
        ],
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.creator == "Ada Lovelace"
    assert asset.license == "CC-BY"
    assert asset.license_version == "4.0"
    assert asset.provider == "openverse"
    assert asset.source_url == "https://example.test/portrait"
    assert Path(result.result_json_path).is_file()


@pytest.mark.integration
def test_text_behind_preflight_not_cached_fallback_and_persistence(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    if matte_model_cached():
        pytest.skip("matte model cached; preflight path not active")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "preflight out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_pre",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL PREFLIGHT",
            }
        ],
        fallback_on_matte_error=True,
    )

    assert any(
        "matte_model_not_cached" in warning
        for warning in result.warnings
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    assert manifest.assets[0].meta.get("text_behind") is True
    assert manifest.assets[0].meta.get("has_alpha") is True
    assert manifest.meta["warnings"] == result.warnings
    result_path = Path(result.result_json_path)
    assert result_path.is_file()
    persisted = json.loads(result_path.read_text(encoding="utf-8"))
    assert persisted["warnings"] == result.warnings
    assert persisted["placement_count"] == 1


@pytest.mark.integration
def test_camera_fx_new_effects_melt(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)

    result = apply_motion_project(
        output_dir=tmp_path / "newfx out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "fx_snap",
                "kind": "camera_fx",
                "effect": "snap_zoom_in",
                "start_sec": 0.5,
                "end_sec": 2.5,
            },
            {
                "asset_id": "fx_micro",
                "kind": "camera_fx",
                "effect": "micro_drift",
                "start_sec": 3.0,
                "end_sec": 5.5,
            },
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    fx_items = manifest.meta["v1_camera_fx"]
    assert [item["effect"] for item in fx_items] == [
        "snap_zoom_in",
        "micro_drift",
    ]
    micro_frames = fx_items[1]["keyframes"]
    assert any(
        abs(float(frame["rotation"])) > 0.05 for frame in micro_frames
    )
    assert all(
        abs(float(frame["rotation"])) <= 0.3 for frame in micro_frames
    )

    if find_melt() is None:
        return
    rendered = render_motion_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "newfx.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path), 4.0, tmp_path=tmp_path
    )
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert center[2] > center[0] + 20


def test_apply_three_graphics_isolated_completed(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    items = [
        {
            "asset_id": "g_kpi",
            "kind": "graphic",
            "start_sec": 0.3,
            "end_sec": 1.3,
            "template": "kpi_counter",
            "params": {"value_to": 42, "label": "receita"},
        },
        {
            "asset_id": "g_title",
            "kind": "graphic",
            "start_sec": 1.6,
            "end_sec": 2.6,
            "template": "kinetic_title",
            "params": {"title": "Titulo"},
        },
        {
            "asset_id": "g_lower",
            "kind": "graphic",
            "start_sec": 2.9,
            "end_sec": 3.9,
            "template": "lower_third",
            "params": {"name": "Ana", "role": "fundadora"},
        },
    ]
    result = apply_motion_project(
        output_dir=tmp_path / "isolated apply out",
        job_state_path=job_path,
        items=items,
    )
    assert result.status == "completed"
    assert [entry["status"] for entry in result.items_status] == [
        "ok",
        "ok",
        "ok",
    ]
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 3
    for asset in manifest.assets:
        assert asset.meta.get("has_alpha") is True
        assert Path(asset.path).is_file()
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["status"] == "completed"
    assert persisted["items_status"] == result.items_status


def test_apply_failure_persists_failed_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    calls = {"count": 0}
    original_batch = pipeline_module.render_html_alpha_webm_batch

    def failing_batch(jobs, **kwargs):
        calls["count"] += 1
        probes, errors = original_batch(jobs, **kwargs)
        probes = dict(probes)
        errors = dict(errors)
        probes.pop("1", None)
        errors["1"] = RuntimeError("boom_second_graphic")
        return probes, errors

    monkeypatch.setattr(
        pipeline_module, "render_html_alpha_webm_batch", failing_batch
    )
    output_dir = tmp_path / "failing apply out"
    with pytest.raises(RuntimeError, match="boom_second_graphic"):
        apply_motion_project(
            output_dir=output_dir,
            job_state_path=job_path,
            items=[
                {
                    "asset_id": "g_one",
                    "kind": "graphic",
                    "start_sec": 0.3,
                    "end_sec": 1.3,
                    "template": "kinetic_title",
                    "params": {"title": "Um"},
                },
                {
                    "asset_id": "g_two",
                    "kind": "graphic",
                    "start_sec": 1.6,
                    "end_sec": 2.6,
                    "template": "kinetic_title",
                    "params": {"title": "Dois"},
                },
                {
                    "asset_id": "g_three",
                    "kind": "graphic",
                    "start_sec": 2.9,
                    "end_sec": 3.9,
                    "template": "kinetic_title",
                    "params": {"title": "Tres"},
                },
            ],
        )
    persisted = json.loads(
        (output_dir / "motion_apply_result.json").read_text(
            encoding="utf-8"
        )
    )
    assert persisted["status"] in {"failed", "partial"}
    statuses = {
        entry["asset_id"]: entry["status"]
        for entry in persisted["items_status"]
    }
    assert statuses["g_one"] == "ok"
    assert statuses["g_two"] == "failed"


def test_text_behind_not_cached_exact_sign_fallback_warning(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    if matte_model_cached():
        pytest.skip("matte model cached; preflight path not active")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "sign fallback out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_sign",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL QUE FICA",
            }
        ],
        fallback_on_matte_error=True,
    )
    assert (
        "text_behind_matte_failed_sign_only_fallback:"
        "matte_model_not_cached"
    ) in result.warnings
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    sign = manifest.assets[0]
    assert sign.path.endswith("_sign.webm")
    assert sign.z_hint == 20
    assert sign.meta.get("text_behind") is True
    assert Path(result.kdenlive_path).is_file()


def test_lower_third_caption_collision_raises_bottom_safe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output_dir = tmp_path / "collision out"
    output_dir.mkdir(parents=True)
    (output_dir / "captions_plan.json").write_text(
        json.dumps(
            {"chunks": [{"start_sec": 0.0, "end_sec": 5.0}]}
        ),
        encoding="utf-8",
    )
    captured: list[int] = []
    original_template = pipeline_module.render_template

    def capturing_template(*args, **kwargs):
        captured.append(int(kwargs.get("bottom_safe_px", 72)))
        return original_template(*args, **kwargs)

    monkeypatch.setattr(
        pipeline_module, "render_template", capturing_template
    )
    result = apply_motion_project(
        output_dir=output_dir,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "lower_collide",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "template": "lower_third",
                "params": {"name": "Ana", "role": "fundadora"},
            }
        ],
    )
    assert captured and all(value == 210 for value in captured)
    assert result.caption_collisions_avoided == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.screen_zone == "bottom"
    assert asset.meta.get("caption_collision_avoided") is True


def test_perspective_polished_png_and_ramp(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    image_path = tmp_path / "portrait.png"
    Image.new("RGB", (800, 600), (30, 200, 30)).save(image_path)
    result = apply_motion_project(
        output_dir=tmp_path / "polish out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "persp_polish",
                "kind": "perspective_25d",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "local_path": str(image_path),
                "preset": "tilt_left",
            }
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.path.endswith("_polished.png")
    assert Path(asset.path).is_file()
    assert asset.meta["corners"]
    assert asset.meta["polished"] is True
    ramp = asset.meta["transform_keyframes"]
    assert ramp[0]["opacity"] == 0.0
    assert ramp[-1]["opacity"] == 0.0
    assert any(frame["opacity"] == 1.0 for frame in ramp)
    assert asset.screen_zone == "center"
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    if find_melt() is not None:
        rendered = render_motion_kdenlive(
            Path(result.kdenlive_path),
            tmp_path / "polish_preview.mp4",
            mode="preview",
            use_nvenc=False,
        )
        assert Path(rendered.output_path).is_file()


def _make_webm_fixture(path: Path, *, alpha: bool) -> Path:
    ffmpeg = find_ffmpeg()
    if alpha:
        source = "color=c=red@0.5:s=1280x720:d=2:r=30,format=yuva420p"
        pix_fmt = "yuva420p"
    else:
        source = "color=c=blue:s=1280x720:d=1:r=30"
        pix_fmt = "yuv420p"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            source,
            "-pix_fmt",
            pix_fmt,
            "-c:v",
            "libvpx-vp9",
            "-b:v",
            "200k",
            str(path),
        ],
        timeout=120.0,
        stage="motion_prerendered_fixture",
    )
    return path


def test_apply_anchor_text_aligns_and_missing_warns(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "anchor out",
        job_state_path=job_path,
        items=[
            {
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "template": "kinetic_title",
                "params": {"title": "Titulo"},
                "anchor_text": "simulada",
                "enforce_reading_time": False,
                "allow_broll_overlap": True,
            },
            {
                "kind": "graphic",
                "start_sec": 4.5,
                "end_sec": 5.5,
                "template": "kinetic_title",
                "params": {"title": "Outro"},
                "anchor_text": "palavra ausente",
                "enforce_reading_time": False,
            },
        ],
    )
    assert "motion_anchor_text_not_found" in result.warnings
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    assert set(by_id) == {"g01", "g02"}
    anchored = by_id["g01"]
    # "simulada" is spoken at edited t=3.0; never start before it.
    assert anchored.start_sec == pytest.approx(3.0)
    assert anchored.start_sec >= 2.0
    assert anchored.end_sec == pytest.approx(4.0)
    assert anchored.meta.get("allow_broll_overlap") is True
    assert by_id["g02"].start_sec == pytest.approx(4.5)


def test_apply_enforces_reading_time(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "reading out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "kpi_read",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "template": "kpi_counter",
                "params": {"value_to": 42, "label": "receita"},
            }
        ],
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    # The fixture has a V2 B-roll starting at 3.0 s; the reading-time
    # extension stops at 2.9 s instead of invading it.
    assert asset.duration_sec == pytest.approx(2.4)
    assert asset.end_sec == pytest.approx(2.9)
    assert asset.meta.get("allow_broll_overlap") is False
    assert (
        "motion_reading_time_extended:kpi_read:1.50->2.90"
        in result.warnings
    )


def test_normalize_clamps_reading_extension_before_next_v3_item() -> None:
    from vf_motion.models import MotionPlacement
    from vf_motion.pipeline import _normalize_placements

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=0.0,
                source_end_sec=1.0,
                text="fala",
                words=[
                    EditedWord(
                        word="fala",
                        edited_start_sec=0.0,
                        edited_end_sec=1.0,
                        source_start_sec=0.0,
                        source_end_sec=1.0,
                    )
                ],
            )
        ],
    )
    items = [
        MotionPlacement(
            asset_id="kpi_first",
            kind="graphic",
            start_sec=0.5,
            end_sec=1.5,
            template="kpi_counter",
            params={"value_to": 42, "label": "receita"},
        ),
        MotionPlacement(
            asset_id="next_one",
            kind="graphic",
            start_sec=2.0,
            end_sec=3.0,
            template="kinetic_title",
            params={"title": "Depois"},
            enforce_reading_time=False,
        ),
    ]
    normalized, warnings = _normalize_placements(items, transcript, 6.0)
    assert warnings == []
    assert normalized[0].end_sec == pytest.approx(1.85)
    assert normalized[0].duration_sec == pytest.approx(1.35)


def test_apply_reuses_prerendered_alpha_webm_without_rerender(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(
        tmp_path / "prerendered_g01.webm", alpha=True
    )
    calls = {"count": 0}

    def counting_render(**kwargs):
        calls["count"] += 1
        raise AssertionError("pre-rendered webm must not re-render")

    monkeypatch.setattr(pipeline_module, "_render_graphic", counting_render)
    output_dir = tmp_path / "reuse out"
    result = apply_motion_project(
        output_dir=output_dir,
        job_state_path=job_path,
        items=[
            {
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "local_path": str(fixture),
                "allow_broll_overlap": True,
            }
        ],
    )
    assert calls["count"] == 0
    dest = output_dir / "assets" / "motion" / "g01.webm"
    assert dest.is_file()
    assert dest.read_bytes() == fixture.read_bytes()
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.asset_id == "g01"
    assert asset.path == str(dest.resolve())
    assert asset.meta.get("has_alpha") is True
    assert asset.meta.get("pre_rendered_webm") is True
    assert asset.meta.get("allow_broll_overlap") is True
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True


def test_apply_prerendered_opaque_webm_fails_closed(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(tmp_path / "opaque.webm", alpha=False)
    with pytest.raises(ValueError, match="motion_webm_missing_alpha"):
        apply_motion_project(
            output_dir=tmp_path / "opaque out",
            job_state_path=job_path,
            items=[
                {
                    "kind": "graphic",
                    "start_sec": 0.5,
                    "end_sec": 1.5,
                    "local_path": str(fixture),
                }
            ],
        )


def test_apply_webm_cache_hit_skips_rerender(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    calls = {"count": 0}
    original_batch = pipeline_module.render_html_alpha_webm_batch

    def counting_batch(jobs, **kwargs):
        calls["count"] += len(jobs)
        return original_batch(jobs, **kwargs)

    monkeypatch.setattr(
        pipeline_module,
        "render_html_alpha_webm_batch",
        counting_batch,
    )
    output_dir = tmp_path / "cache out"
    item = {
        "asset_id": "cache_gfx",
        "kind": "graphic",
        "start_sec": 0.5,
        "end_sec": 1.5,
        "template": "kinetic_title",
        "params": {"title": "Titulo"},
        "enforce_reading_time": False,
    }
    first = apply_motion_project(
        output_dir=output_dir, job_state_path=job_path, items=[item]
    )
    assert first.status == "completed"
    assert calls["count"] == 1
    hash_path = output_dir / "assets" / "motion" / ".cache_gfx.hash"
    assert hash_path.is_file()

    second = apply_motion_project(
        output_dir=output_dir, job_state_path=job_path, items=[item]
    )
    assert second.status == "completed"
    assert calls["count"] == 1
    manifest = read_json_model(Path(second.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.meta.get("cached") is True
    assert asset.meta.get("has_alpha") is True

    changed = dict(item)
    changed["params"] = {"title": "Outro titulo"}
    third = apply_motion_project(
        output_dir=output_dir, job_state_path=job_path, items=[changed]
    )
    assert third.status == "completed"
    assert calls["count"] == 2
    manifest3 = read_json_model(
        Path(third.manifest_path), StageManifest
    )
    assert manifest3.assets[0].meta.get("cached") is False


def test_text_behind_fallback_sign_positions_bottom(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    import vf_motion.pipeline as pipeline_module

    monkeypatch.setattr(
        pipeline_module,
        "detect_face_band_y",
        lambda *_args, **_kwargs: (0.05, 0.35),
    )
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "fallback band out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_fb",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL SEGURO",
            }
        ],
        fallback_on_matte_error=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    sign = manifest.assets[0]
    assert sign.meta.get("fallback_band") == "bottom"
    assert sign.meta.get("has_alpha") is True


def test_apply_graphics_zero_overlap_and_item_fields(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "overlap out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "gfx_a",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "template": "kinetic_title",
                "params": {"title": "Titulo A"},
                "anchor_text": "simulada",
                "enforce_reading_time": False,
            },
            {
                "asset_id": "gfx_b",
                "kind": "graphic",
                "start_sec": 3.5,
                "end_sec": 6.0,
                "template": "kinetic_title",
                "params": {"title": "Titulo B"},
                "enforce_reading_time": False,
            },
        ],
    )
    assert result.status == "completed"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    graphics = sorted(
        manifest.assets, key=lambda asset: asset.start_sec
    )
    assert len(graphics) == 2
    assert all(asset.z_hint == 20 for asset in graphics)
    first, second = graphics
    assert second.start_sec >= first.end_sec + 0.30 - 1e-9

    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    by_id = {
        entry["asset_id"]: entry
        for entry in persisted["items_status"]
    }
    for asset_id in ("gfx_a", "gfx_b"):
        entry = by_id[asset_id]
        assert "planned_start_sec" in entry
        assert "applied_start_sec" in entry
        assert "anchor_shift_sec" in entry
        assert entry["has_alpha"] is True
    assert by_id["gfx_b"]["applied_start_sec"] >= (
        by_id["gfx_a"]["applied_start_sec"] + 0.30
    )


def _normalize_transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word=token,
            edited_start_sec=2.0 + index,
            edited_end_sec=3.0 + index,
            source_start_sec=2.0 + index,
            source_end_sec=3.0 + index,
        )
        for index, token in enumerate(["fala", "simulada", "agora"])
    ]
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=5.0,
                source_start_sec=2.0,
                source_end_sec=5.0,
                text="fala simulada agora",
                words=words,
            )
        ],
    )


def test_normalize_anchor_derives_bounds_and_side(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _normalize_placements

    video = tmp_path / "source.mp4"
    video.write_bytes(b"x")
    transcript = _normalize_transcript(video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=6.0,
                cx=0.25,
                cy=0.4,
                bw=0.2,
                bh=0.3,
                has_face=True,
            )
        ],
    )
    placement = _MP(
        kind="graphic",
        template="bullet_checklist",
        anchor_text="simulada",
        params={"title": "Check", "items": ["um"]},
    )
    normalized, warnings = _normalize_placements(
        [placement],
        transcript,
        6.0,
        profile_theme="bernardes_ai",
        scene_map=scene_map,
    )
    assert warnings == []
    item = normalized[0]
    assert item.start_sec == 3.0
    assert item.end_sec > item.start_sec
    assert item.params["position"] == "right"
    assert item.theme == "bernardes_ai"
    explicit = _MP(
        kind="graphic",
        start_sec=1.0,
        end_sec=3.0,
        template="bullet_checklist",
        theme="canal_principal",
        params={
            "title": "Check",
            "items": ["um"],
            "position": "left",
        },
    )
    normalized2, _w2 = _normalize_placements(
        [explicit],
        transcript,
        6.0,
        profile_theme="bernardes_ai",
        scene_map=scene_map,
    )
    assert normalized2[0].params["position"] == "left"
    assert normalized2[0].theme == "canal_principal"


def test_motion_locate_phrase_impl(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    payload = mcp_server.motion_locate_phrase_impl(
        str(job_path), "simulada"
    )
    assert payload["ok"] is True
    assert payload["count"] >= 1
    assert payload["matches"][0]["start_sec"] == pytest.approx(3.0)


@pytest.mark.integration
def test_apply_prompt_card_anchor_e2e(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "motion out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "prompt_main",
                "kind": "graphic",
                "template": "prompt_card",
                "anchor_text": "simulada",
                "params": {
                    "prompt": "Resuma em uma frase.",
                    "model": "modelo-x",
                },
            }
        ],
    )
    assert result.placement_count == 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    asset = manifest.assets[0]
    assert asset.start_sec == pytest.approx(3.0)
    assert asset.end_sec > asset.start_sec


def test_suggest_camera_fx_dark_channel_disabled(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(update={"channel_profile": "dark_channel"})
    write_json_atomic(job_path, job)
    payload = mcp_server.motion_suggest_camera_fx_impl(
        job_state_path=str(job_path),
    )
    assert payload["ok"] is True
    assert payload["suggestions"] == []
    assert payload["count"] == 0


@pytest.mark.integration
def test_apply_camera_fx_drop_in_on_v1(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "drop out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "drop_main",
                "kind": "camera_fx",
                "start_sec": 1.0,
                "end_sec": 3.0,
                "effect": "drop_in",
            }
        ],
    )
    assert result.placement_count == 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    fx = manifest.meta.get("v1_camera_fx") or []
    assert fx
    assert fx[0]["effect"] == "drop_in"


@pytest.mark.integration
def test_apply_background_status_and_cancel(tmp_path: Path) -> None:
    import time as _time

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "bg out"
    items = [
        {
            "asset_id": f"g{index}",
            "kind": "graphic",
            "start_sec": 0.5 + index,
            "duration_sec": 1.5,
            "template": "terminal_command",
            "params": {"command": f"echo {index}"},
        }
        for index in range(3)
    ]
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=items,
        background=True,
    )
    assert result.status == "running"
    seen_running: dict | None = None
    deadline = _time.monotonic() + 120.0
    final: dict = {}
    while _time.monotonic() < deadline:
        final = mcp_server.motion_status_impl(str(output))
        if final.get("running"):
            seen_running = final
            break
        _time.sleep(0.2)
    assert seen_running is not None
    assert seen_running.get("job_id")
    assert "eta_sec" in seen_running
    cancelled = mcp_server.motion_cancel_impl(str(output))
    assert cancelled.get("status") == "cancelled"


@pytest.mark.integration
def test_apply_background_completes(tmp_path: Path) -> None:
    import time as _time

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "bg done"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "g_done",
                "kind": "graphic",
                "start_sec": 0.5,
                "duration_sec": 1.5,
                "template": "lower_third",
                "params": {"name": "Ana"},
            }
        ],
        background=True,
    )
    assert result.status == "running"
    deadline = _time.monotonic() + 180.0
    final: dict = {}
    while _time.monotonic() < deadline:
        final = mcp_server.motion_status_impl(str(output))
        if not final.get("running"):
            break
        _time.sleep(0.3)
    assert final.get("status") == "completed"
    assert len(final.get("items_status") or []) == 1


def test_text_behind_missing_matte_warns_fetch_hint(
    tmp_path: Path,
) -> None:
    from vf_motion.subject_matte import matte_model_cached

    if matte_model_cached():
        pytest.skip("matte model cached in this environment")
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    result = apply_motion_project(
        output_dir=tmp_path / "behind matte warn out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_warn",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL QUE FICA",
            }
        ],
        fallback_on_matte_error=True,
    )
    assert (
        "text_behind_matte_missing_run_baixar_assets_fetch_matte"
        in result.warnings
    )


def test_motion_apply_review_refreshes_downstream(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_motion import pipeline as motion_pipeline
    from vf_motion.pipeline import apply_motion_review

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    work = job_path.parent
    manifests = work / "manifests"
    manifests.mkdir(exist_ok=True)
    extra: dict[str, str] = {}
    for stage in ("audio", "captions"):
        path = manifests / f"{stage}.json"
        write_json_atomic(
            path,
            StageManifest(
                stage=stage,  # type: ignore[arg-type]
                base_video=str(video.resolve()),
                assets=[],
                created_at_utc=datetime.now(UTC).isoformat(),
            ),
        )
        extra[stage] = str(path)
    job = read_json_model(job_path, JobState).model_copy(
        update={"manifests": extra}
    )
    write_json_atomic(job_path, job)
    overrides = tmp_path / "motion_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "kind": "camera_fx",
                        "effect": "zoom_in",
                        "start_sec": 1.0,
                        "end_sec": 3.0,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    seen_stale: list[list[str]] = []

    def fake_refresh(path: Path) -> dict:
        current = read_json_model(Path(path), JobState)
        seen_stale.append(list(current.stale_stages or []))
        return {
            "ok": True,
            "refreshed": list(current.stale_stages or []),
            "skipped": [],
            "remaining_stale": [],
        }

    monkeypatch.setattr(
        motion_pipeline, "refresh_downstream_stages", fake_refresh
    )
    outcome = apply_motion_review(
        job_path,
        overrides,
        tmp_path / "review out",
        refresh_downstream=True,
    )
    assert outcome["ok"] is True
    assert seen_stale == [["audio", "captions"]]
    assert outcome["downstream_refresh"]["refreshed"] == [
        "audio",
        "captions",
    ]


@pytest.mark.integration
def test_motion_status_live_elapsed_and_items(tmp_path: Path) -> None:
    import time as _time

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "live out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": f"live{index}",
                "kind": "graphic",
                "start_sec": 0.5 + index,
                "duration_sec": 1.5,
                "template": "terminal_command",
                "params": {"command": f"echo {index}"},
            }
            for index in range(2)
        ],
        background=True,
    )
    assert result.status == "running"

    first = mcp_server.motion_status_impl(str(output))
    assert first["ok"] is True
    assert first["running"] is True
    assert first["status"] == "running"
    assert float(first["elapsed_sec"]) >= 0.0
    assert isinstance(first.get("items_status"), list)

    _time.sleep(0.5)
    second = mcp_server.motion_status_impl(str(output))
    assert float(second["elapsed_sec"]) > float(first["elapsed_sec"])
    seen_items: list = list(second.get("items_status") or [])
    deadline = _time.monotonic() + 180.0
    while not seen_items and _time.monotonic() < deadline:
        _time.sleep(0.4)
        current = mcp_server.motion_status_impl(str(output))
        seen_items = list(current.get("items_status") or [])
        if not current.get("running"):
            break
    assert seen_items
    mcp_server.motion_cancel_impl(str(output))


@pytest.mark.integration
def test_apply_motion_short_job_naming_and_review_links(
    tmp_path: Path,
) -> None:
    import re as _re

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    input_job_path = _job(tmp_path, video)
    output = tmp_path / "short proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = read_json_model(input_job_path, JobState).model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    short_job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(short_job_path, job)

    result = apply_motion_project(
        output_dir=output,
        job_state_path=short_job_path,
        items=[
            {
                "asset_id": "g_short",
                "kind": "graphic",
                "start_sec": 0.5,
                "duration_sec": 1.5,
                "template": "lower_third",
                "params": {"name": "Ana"},
            }
        ],
    )

    assert result.kdenlive_path == str(short_kdenlive.resolve())
    assert not list(output.glob("*_final.kdenlive"))
    assert not (output / "job_state.json").exists()
    review_path = output / "_dados" / "revisao" / "review_motion.html"
    assert result.review_html_path == str(review_path.resolve())
    assert review_path.is_file()
    review_text = review_path.read_text(encoding="utf-8")
    relative_links = _re.findall(
        r'(?:src|href)="(\.\./[^"]+)"', review_text
    )
    assert relative_links
    for link in relative_links:
        assert (review_path.parent / link).resolve().is_file()


def _dock_segment(
    *,
    cx: float = 0.52,
    has_face: bool = True,
    is_screen_recording: bool = False,
    in_corner: bool = False,
):
    from vf_core.scene_map import SceneSegment

    return SceneSegment(
        start_sec=0.0,
        end_sec=10.0,
        cx=cx,
        cy=0.4,
        bw=0.2,
        bh=0.3,
        has_face=has_face,
        in_corner=in_corner,
        is_screen_recording=is_screen_recording,
    )


def test_resolve_face_safe_dock_sides_and_center_never_auto() -> None:
    from vf_core.scene_map import SceneMap

    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _resolve_face_safe_dock

    valid_params = {
        "quote_card": {"quote": "oi", "author": "eu"},
        "kpi_counter": {"value_to": 42},
        "bar_chart": {"bars": [{"label": "Jan", "value": 1}]},
        "lower_third": {"name": "Ana"},
        "callout_box": {"text": "oi"},
    }

    def placement(template: str, **kwargs):
        kwargs.setdefault("params", dict(valid_params[template]))
        return _MP(
            kind="graphic",
            asset_id="g01",
            template=template,  # type: ignore[arg-type]
            start_sec=1.0,
            end_sec=3.0,
            **kwargs,
        )

    central = SceneMap(segments=[_dock_segment(cx=0.52)])
    assert _resolve_face_safe_dock(
        placement("quote_card"), central, 0
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("quote_card"), central, 1
    ) == "left"
    assert _resolve_face_safe_dock(
        placement("kpi_counter"), central, 2
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("bar_chart"), central, 3
    ) == "left"
    assert _resolve_face_safe_dock(
        placement("quote_card"),
        SceneMap(segments=[_dock_segment(cx=0.72)]),
        0,
    ) == "left"
    assert _resolve_face_safe_dock(
        placement("quote_card"),
        SceneMap(segments=[_dock_segment(cx=0.28)]),
        0,
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("quote_card"), None, 0
    ) == "right"
    assert _resolve_face_safe_dock(
        placement("lower_third"), central, 0
    ) == "bottom"
    assert _resolve_face_safe_dock(
        placement("quote_card", dock="center"), central, 0
    ) == "center"
    assert _resolve_face_safe_dock(
        placement("quote_card", dock="left"), central, 0
    ) == "left"
    assert _resolve_face_safe_dock(
        placement(
            "callout_box",
            params={"position": "top_left", "text": "oi"},
        ),
        central,
        0,
    ) == "top_left"
    assert _resolve_face_safe_dock(
        _MP(kind="text_behind", asset_id="tb01", start_sec=1.0,
            end_sec=3.0, text="oi"),
        central,
        0,
    ) == "bottom"


def test_resolve_face_safe_dock_screen_recording_edges_no_warning() -> None:
    from vf_core.scene_map import SceneMap

    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _resolve_face_safe_dock

    screen = SceneMap(
        segments=[
            _dock_segment(
                has_face=False, is_screen_recording=True
            )
        ]
    )
    warnings: list[str] = []
    graphic = _MP(
        kind="graphic",
        asset_id="g_screen",
        template="quote_card",
        start_sec=1.0,
        end_sec=3.0,
        params={"quote": "oi", "author": "eu"},
    )
    assert _resolve_face_safe_dock(
        graphic, screen, 0, warnings
    ) == "top_left"
    assert warnings == []
    footer = _MP(
        kind="graphic",
        asset_id="g_screen2",
        template="lower_third",
        start_sec=1.0,
        end_sec=3.0,
        params={"name": "Ana"},
    )
    warnings2: list[str] = []
    assert _resolve_face_safe_dock(
        footer, screen, 0, warnings2
    ) == "bottom"
    assert warnings2 == []


def test_webm_cache_digest_includes_dock() -> None:
    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _webm_cache_digest

    profile = KdenliveProfile(
        width=1920, height=1080, fps_num=30, fps_den=1
    )
    base = _MP(
        kind="graphic",
        asset_id="g01",
        template="quote_card",
        start_sec=0.0,
        end_sec=3.0,
        params={"quote": "oi", "author": "eu"},
    )
    docked = base.model_copy(update={"dock": "right"})
    digest_auto = _webm_cache_digest(
        base, duration_sec=3.0, bottom_safe_px=72,
        profile=profile,
    )
    digest_right = _webm_cache_digest(
        docked, duration_sec=3.0, bottom_safe_px=72,
        profile=profile,
    )
    assert digest_auto != digest_right
    assert digest_auto == _webm_cache_digest(
        base, duration_sec=3.0, bottom_safe_px=72,
        profile=profile, dock="auto",
    )


def test_text_behind_screen_segment_warns_and_falls_back(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    from vf_core.scene_map import SceneMap

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            _dock_segment(
                has_face=False, is_screen_recording=True
            )
        ],
    )
    scene_path = job_path.parent / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = read_json_model(job_path, JobState).model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    result = apply_motion_project(
        output_dir=tmp_path / "behind screen out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "behind_safe",
                "kind": "text_behind",
                "start_sec": 4.5,
                "end_sec": 6.0,
                "text": "SINAL SEGURO",
            }
        ],
        matte_segment_fn=_raising_segment,
        fallback_on_matte_error=True,
    )
    assert any(
        warning.startswith(
            "text_behind_segment_not_presenter_face:behind_safe"
        )
        for warning in result.warnings
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    assert Path(manifest.assets[0].path).is_file()


def test_motion_status_camera_fx_only_completed_eta_zero(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    output = tmp_path / "fx only out"
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "fx_zoom",
                "kind": "camera_fx",
                "effect": "zoom_in",
                "start_sec": 0.5,
                "end_sec": 2.5,
            },
            {
                "asset_id": "fx_punch",
                "kind": "camera_fx",
                "effect": "punch_in",
                "start_sec": 3.0,
                "end_sec": 5.0,
            },
        ],
    )
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["items_total"] == 2
    assert persisted["items_completed"] == 2
    assert persisted["eta_sec"] == 0.0
    status = mcp_server.motion_status_impl(str(output))
    assert status["items_completed"] == 2
    assert status["items_total"] == 2
    assert status["running"] is False


def test_caption_windows_reads_dados_legendas(
    tmp_path: Path,
) -> None:
    from vf_motion.pipeline import _caption_windows

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    work = job_path.parent
    legendas = work / "_dados" / "legendas"
    legendas.mkdir(parents=True)
    payload = {
        "chunks": [{"start_sec": 1.0, "end_sec": 2.5}]
    }
    (legendas / "captions_plan.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    assert _caption_windows(job, job_path, tmp_path / "out") == [
        (1.0, 2.5)
    ]

    (legendas / "captions_plan.json").unlink()
    (legendas / "caption_plan.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    assert _caption_windows(job, job_path, tmp_path / "out") == [
        (1.0, 2.5)
    ]


def test_effective_screen_zone_follows_resolved_dock() -> None:
    from vf_motion.models import MotionPlacement as _MP
    from vf_motion.pipeline import _effective_screen_zone

    graphic = _MP(
        kind="graphic",
        asset_id="g01",
        template="comparison_table",
        start_sec=0.0,
        end_sec=3.0,
        params={
            "title": "t",
            "left_header": "a",
            "right_header": "b",
            "rows": [{"criterion": "x", "left": "1", "right": "2"}],
        },
    )
    assert _effective_screen_zone(graphic, "bottom") == "bottom"
    assert _effective_screen_zone(graphic, "right") == "right"
    assert _effective_screen_zone(graphic, "left") == "left"
    assert _effective_screen_zone(graphic, "top_right") == "top"
    assert _effective_screen_zone(graphic, "top") == "top"
    explicit = graphic.model_copy(
        update={"screen_zone": "top"}
    )
    assert _effective_screen_zone(explicit, "bottom") == "top"


def test_apply_bottom_dock_records_screen_zone_and_avoids_caption(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState).model_copy(
        update={"layout_version": 2}
    )
    write_json_atomic(job_path, job)
    legendas = job_path.parent / "_dados" / "legendas"
    legendas.mkdir(parents=True, exist_ok=True)
    (legendas / "captions_plan.json").write_text(
        json.dumps(
            {"chunks": [{"start_sec": 1.0, "end_sec": 3.0}]}
        ),
        encoding="utf-8",
    )
    output = tmp_path / "dock out"
    out_legendas = output / "_dados" / "legendas"
    out_legendas.mkdir(parents=True, exist_ok=True)
    (out_legendas / "captions_plan.json").write_text(
        json.dumps(
            {"chunks": [{"start_sec": 1.0, "end_sec": 3.0}]}
        ),
        encoding="utf-8",
    )
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "table_main",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 4.5,
                "template": "comparison_table",
                "params": {
                    "title": "Antes x depois",
                    "left_header": "Antes",
                    "right_header": "Depois",
                    "rows": [
                        {
                            "criterion": "Tempo",
                            "left": "2h",
                            "right": "20min",
                        }
                    ],
                },
                "enforce_reading_time": False,
            }
        ],
    )
    assert result.caption_collisions_avoided >= 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    asset = next(
        item
        for item in manifest.assets
        if item.asset_id == "table_main"
    )
    assert asset.screen_zone == "bottom"
    assert asset.meta.get("dock") == "bottom"
    assert asset.meta.get("caption_collision_avoided") is True


def test_motion_render_graphic_impl_dock_right_face_free(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    result = mcp_server.motion_render_graphic_impl(
        output_dir=str(tmp_path / "graphic out"),
        template="quote_card",
        params={
            "quote": "Menos, mas melhor.",
            "author": "Dieter Rams",
        },
        duration_sec=1.0,
        width=1920,
        height=1080,
        fps=10,
        name="quote_dock",
        dock="right",
    )
    assert result["ok"] is True
    webm = Path(result["path"])
    raw = tmp_path / "frame.png"
    subprocess.run(
        [
            find_ffmpeg(),
            "-y",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(webm),
            "-ss",
            "0.5",
            "-frames:v",
            "1",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    with Image.open(raw) as image:
        frame = np.asarray(image.convert("RGBA"))
    alpha = frame[:, :, 3]
    assert int(alpha.max()) > 0
    assert int(alpha[180:680, 720:1140].max()) == 0


def test_load_broll_catalogs_finds_state_after_tidy(
    tmp_path: Path,
) -> None:
    from vf_motion.pipeline import _load_broll_catalogs

    out = tmp_path / "proj"
    state = out / "_dados" / "state"
    state.mkdir(parents=True)
    media = tmp_path / "media.mp4"
    media.write_bytes(b"x")
    (state / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": str(media.resolve()),
                    "creator": "Ada",
                    "license": "CC0",
                }
            }
        ),
        encoding="utf-8",
    )
    by_path, loaded = _load_broll_catalogs([out])
    assert loaded is True
    assert str(media.resolve()) in by_path


def test_apply_runs_matte_parallel_with_html_batch_and_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    from vf_core.ffmpeg import probe_media

    import vf_motion.pipeline as pipeline_module

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    fixture = _make_webm_fixture(
        tmp_path / "parallel_fixture.webm", alpha=True
    )
    output = tmp_path / "parallel out"
    matte_started = threading.Event()
    batch_started = threading.Event()
    overlap = {"value": False}
    seen_snapshots: list[dict] = []

    def fake_matte(source_video, source_segments, output_webm, **kwargs):
        matte_started.set()
        if batch_started.is_set():
            overlap["value"] = True
        callback = kwargs.get("progress_callback")
        if callback is not None:
            callback(1, 2, "matte frame 2")
        snapshot_path = pipeline_module._motion_result_path(output)
        seen_snapshots.append(
            json.loads(snapshot_path.read_text(encoding="utf-8"))
        )
        output_webm.write_bytes(fixture.read_bytes())
        return probe_media(output_webm)

    def fake_batch(jobs, **kwargs):
        batch_started.set()
        if matte_started.wait(timeout=5.0):
            overlap["value"] = True
        probes = {}
        for index, job in enumerate(jobs):
            job.output_webm.write_bytes(fixture.read_bytes())
            probes[str(index)] = probe_media(job.output_webm)
        return probes, {}

    monkeypatch.setattr(
        pipeline_module,
        "render_foreground_alpha_webm_from_segments",
        fake_matte,
    )
    monkeypatch.setattr(
        pipeline_module,
        "render_html_alpha_webm_batch",
        fake_batch,
    )
    result = apply_motion_project(
        output_dir=output,
        job_state_path=job_path,
        items=[
            {
                "asset_id": "tb_parallel",
                "kind": "text_behind",
                "start_sec": 4.0,
                "end_sec": 6.0,
                "text": "SINAL PARALELO",
            }
        ],
        matte_segment_fn=_fake_segment,
    )
    assert result.status == "completed"
    assert overlap["value"] is True
    assert seen_snapshots
    during = seen_snapshots[0]
    assert during["matte_progress"]["current_item"] == "tb_parallel"
    assert during["matte_progress"]["current"] == 1
    assert during["matte_progress"]["total"] == 2
    assert during["matte_progress"]["message"] == "matte frame 2"
    persisted = json.loads(
        Path(result.result_json_path).read_text(encoding="utf-8")
    )
    assert persisted["matte_progress"]["items_total"] == 1
    assert persisted["matte_progress"]["items_completed"] == 1
    assert persisted["matte_progress"]["active"] is False
    assert result.matte_progress["items_completed"] == 1


def test_normalize_reading_time_warns_and_clamps_before_v2_without_broll(
    tmp_path: Path,
) -> None:
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    from vf_motion.models import MotionPlacement
    from vf_motion.pipeline import _normalize_placements

    video = _make_video(tmp_path / "base.mp4")
    job_path = _job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    transcript = read_json_model(
        Path(job.edited_transcript_path), EditedTranscript
    )
    items = [
        MotionPlacement(
            asset_id="kpi_room",
            kind="graphic",
            start_sec=0.5,
            end_sec=1.5,
            template="kpi_counter",
            params={"value_to": 42, "label": "receita"},
        )
    ]
    empty = TimelineOccupancy(windows=[])
    normalized, warnings = _normalize_placements(
        items,
        transcript,
        8.0,
        occupancy=empty,
    )
    assert normalized[0].end_sec == pytest.approx(5.0)
    assert (
        "motion_reading_time_extended:kpi_room:1.50->5.00"
        in warnings
    )
    occupied = TimelineOccupancy(
        windows=[
            OccupancyInterval(
                track="V2", start_sec=3.0, end_sec=4.0
            )
        ]
    )
    clamped, clamped_warnings = _normalize_placements(
        items,
        transcript,
        8.0,
        occupancy=occupied,
    )
    assert clamped[0].end_sec == pytest.approx(2.9)
    assert (
        "motion_reading_time_extended:kpi_room:1.50->2.90"
        in clamped_warnings
    )
````

## File: vf-motion/AGENTS.md
````markdown
# vf-motion v1.18.0 — Web Animation Kdenlive-first

Você opera o `vf-motion` via MCP. Trabalhe sobre `job_state.json` +
`edited_transcript.json` (modo `2b`) e **não gere MP4** no fluxo normal.

## Pergunta única no início
Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, quais
gráficos/efeitos entram (template, 2.5D, texto atrás), janelas e mídia
local para perspectiva.

## Fluxo obrigatório

1. `motion_health` (`smoke_matte=True` opcional, sem baixar pesos):
   confira FFmpeg/ffprobe, `melt_ok`, NVENC, browser local, Playwright,
   extra `[matte]`, cache do modelo e `frei0r.c0rners`.
2. `motion_templates`: escolha entre os 16 templates (`kpi_counter`,
   `bar_chart`, `lower_third`, `news_card`, `kinetic_title`, `callout_box`,
   `line_chart`, `donut_chart`, `comparison_table`, `timeline_steps`,
   `quote_card`, `bullet_checklist`, `code_block`, `terminal_command`,
   `architecture_flow`, `prompt_card`), com `theme`/`theme_path` de
   `BrandTheme` (`bernardes_ai`, `canal_principal`, `default`); perfil herdado do `JobState.channel_profile` e `motion_locate_phrase`.
3. `motion_render_graphic` (opcional): gere só o asset WebM VP9 com alfa
   real a partir de template + params (deadline proporcional, sem travar).
   `motion_capture_web_scroll`: capture uma página rolando para MP4.
   `motion_suggest_camera_fx`: sugira efeitos de câmera na V1 só em
   ênfases semânticas reais (hook, pivô, métrica com unidade, pergunta,
   fechamento), desviando de B-roll, WebMs, gráficos V3/V4 e tela (ocupação total);
   `spoken_text` sempre traz a fala real da janela e `allow_cadence_fill=False`
   suprime preenchimentos periódicos.
4. `motion_apply` (`background=True` + polling `motion_status`/`motion_cancel` para lotes longos; snapshot `motion_apply_result.json` ao vivo com `current_item`/`eta_sec`/`matte_progress` separado): `camera_fx` e `perspective_25d` rodam primeiro; matte `text_behind` roda em thread (1 worker) em paralelo com `render_html_alpha_batch`; aplique itens ao envelope cumulativo:
   - `kind="graphic"` (ou `kind=<template>` normalizado para `kind="graphic", template=<valor>`; conflito explícito com `template` falha): Web Animation transparente (`z_hint=20`, sobre V1;
     `screen_zone` + anticolisão com legendas via `--vf-bottom-safe`; renders idênticos reusam cache por hash SHA-256 (`assets/motion/.<id>.hash`, `meta["cached"]`) sem re-renderizar;
     `asset_id` é opcional (auto `g01`/`persp01`/`tb01`), `anchor_text`
     sincroniza o início à palavra falada, `enforce_reading_time=True`
     garante o tempo mínimo de leitura sem invadir B-roll em `V2` (`motion_reading_time_extended:<id>:<orig>-><new>` quando estende) e `local_path` de `.webm` com alfa
     é reusado sem re-renderizar; `allow_broll_overlap` vai para a meta);
   - `kind="perspective_25d"`: mídia com `corners` 2.5D (`z_hint=15`),
     polida por padrão (`polish=True`: PNG emoldurado + `qtblend` suave);
   - `kind="web_scroll"`: captura rolando (`url`, `z_hint=20`);
   - `kind="text_behind"`: letreiro (`z_hint=20`, texto >14 chars em até 2 linhas balanceadas com `<br>`, `max-width: 78vw`, `line-height: 0.94`) + apresentador recortado
     com alfa (`z_hint=30`) — janela ≤ 8 s, exige `[matte]`; matte padrão
     ≤ 15 fps preservando duração em thread paralela ao lote HTML com `matte_progress`; `matte_timeout_sec` (> 0) configura o timeout
     separado de `per_item_timeout_sec`; `fallback_on_matte_error=True`
     mantém só o letreiro com alfa real e warning explícito em
     `ValueError`/`CoreMediaError`/`OSError` sem abortar o lote;
   - `kind="camera_fx"`: movimento de câmera na V1 (`effect` = `zoom_in`,
     `zoom_out`, `punch_in`, `punch_out`, `drift_pan`, `jump_punch_in`,
     `snap_zoom_in`, `snap_zoom_out`, `micro_drift`, `drop_in`, `drop_out`, `drop_in_slow_zoom_out`, `slow_zoom_in_drop_out`) via
     `meta["v1_camera_fx"]`, sem asset próprio (`dock` face-safe: `auto` nunca cobre o rosto; `center` só explícito; gravação de tela usa borda não intrusiva `bottom`/`top_left` sem warning falso; `screen_zone` sincroniza com o dock resolvido).
5. Confira `kdenlive_path`, `manifest_path`, `review_motion.html`,
   `job_state_path` e as contagens no retorno.
6. Só gere MP4 se o usuário pedir: `motion_render` (`preview`/`final`).
## Regras

- **Nunca** chame `motion_render` no fluxo normal; `2b` não cria `.mp4`.
- `motion_apply` preserva `cut`/`captions`/`broll`/`audio` no `job_state.json` e valida itens dentro do `BaseTimeline`.
- Templates são 100% offline (zero CDN) e renderizam frame a frame pelo relógio `__vfSetTime` no Edge/Chrome local — sem baixar Chromium extra.
- Preserve `opencode.json` local; nunca altere o config global.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, itens aplicados e se o render foi opt-in.
````

## File: vf-motion/instalar_vf_motion.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-motion v1.18.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-motion/preparar_pasta_vf_motion.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-motion v1.18.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-motion/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-motion"
version = "1.18.0"
description = "Web Animation alpha graphics and Kdenlive motion for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "numpy>=1.26",
    "pillow>=10",
    "playwright>=1.48",
    "pydantic>=2.8",
    "vf-core",
]

[project.optional-dependencies]
matte = [
    "onnxruntime>=1.19",
    "rembg>=2.0",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-motion = "vf_motion.cli:main"
vf-motion-mcp = "vf_motion.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_motion"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_motion/AGENTS.md"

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
known-first-party = ["vf_motion"]
````

## File: vf-motion/README.md
````markdown
# vf-motion v1.18.0

Gráficos Web Animation com alfa real, perspectiva 2.5D e Texto Atrás do
Apresentador, compilados cumulativamente no `.kdenlive` em modo
Kdenlive-first (`2b`, sem MP4 intermediário).

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll`, `vf-audio`, `vf-shorts` e `vf-motion`, valida os pacotes e
registra os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

O render de templates usa o Edge/Chrome já instalado via Playwright (sem
baixar Chromium). O recorte de apresentador é opcional:
`uv sync --extra matte` instala `rembg`/`onnxruntime`.

## CLI

```bash
vf-motion health
vf-motion templates
vf-motion render-graphic --output-dir ./motion --template kpi_counter \
  --params '{"value_to": 42, "label": "receita"}' --name kpi_01
vf-motion apply --output-dir ./motion \
  --job-state ./work/job_state.json --items ./items.json \
  --matte-timeout 240
vf-motion render ./motion/projeto_motion.kdenlive ./motion/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (5 tools)

- `motion_health` — FFmpeg, melt, NVENC, browser, Playwright e matte.
- `motion_templates` — os 16 templates com parâmetros e exemplos.
- `motion_render_graphic` — gera um WebM VP9 transparente isolado.
- `motion_apply` — gráficos V3, 2.5D e texto atrás (V3+V4) no envelope,
  com cache de WebMs por hash de conteúdo (re-render só quando
  template/params/duração/tema mudam), zero sobreposição entre
  gráficos (`V4` só para o presenter matte real) e alfa VP9a real
  verificado em todo WebM (`yuva420p` fail-closed);
  `asset_id` opcional (auto `g01`/`persp01`/`tb01`), `anchor_text`
  sincroniza à palavra falada, `enforce_reading_time` garante leitura
  mínima e `local_path` de WebM com alfa pré-renderizado é reusado sem
  re-renderizar; `matte_timeout_sec` (> 0) controla o timeout do matte
  separado de `per_item_timeout_sec`, o matte padrão roda até 15 fps
  preservando a duração e snapshots ao vivo (`motion_apply_result.json`)
  atualizam `current_item`/`eta_sec` desde o início de cada item.
- `motion_suggest_camera_fx` — sugere `camera_fx` na V1 (9 efeitos:
  `zoom_in`, `zoom_out`, `punch_in`, `punch_out`, `drift_pan`,
  `jump_punch_in`, `snap_zoom_in`, `snap_zoom_out`, `micro_drift`) somente
  em ênfases semânticas reais da fala (hook, pivô de contraste, métrica
  com unidade, pergunta direta, fechamento/CTA), desviando de B-roll e
  WebMs; toda sugestão carrega `spoken_text` real e `allow_cadence_fill=False`
  desliga os fills periódicos; aplicado via `kind="camera_fx"` no `motion_apply`.
- `motion_render` — render opt-in via `melt`.

## Efeitos

- Gráficos (16 templates: os 6 clássicos + `line_chart`, `donut_chart`,
  `comparison_table`, `timeline_steps`, `quote_card`,
  `bullet_checklist`, `code_block`, `terminal_command`,
  `architecture_flow`, `prompt_card`): WebM VP9 `yuva420p` com alfa real, renderizado
  frame a frame pelo relógio determinístico `__vfSetTime`, com tema de
  marca (`theme`/`theme_path` de `BrandTheme`) e sessão de browser
  reutilizada em applies com vários gráficos.
- 2.5D: presets `tilt_left`/`tilt_right` via `frei0r.c0rners`.
- Texto Atrás do Apresentador: letreiro atrás do apresentador recortado
  (janela ≤ 8 s) com máscara suavizada; matte padrão até 15 fps (duração
  preservada no WebM) e orçamento automático de timeout proporcional;
  `matte_timeout_sec` configurável; com `fallback_on_matte_error=True`,
  falhas de extração do matte (`ValueError`/`CoreMediaError`/`OSError`)
  preservam o letreiro com alfa real e não abortam o lote.
- Dock face-safe: `dock="auto"` nunca cobre o rosto; em gravação de tela
  usa bordas não intrusivas (`bottom`/`top_left`) sem warning falso.

## Correções v1.18.0

- `MotionPlacement(kind="<template>")` (ex.: `lower_third`) normaliza para
  `kind="graphic", template="<template>"`; conflito explícito com `template`
  continua falhando em `ValidationError`.
- Letreiro `text_behind` (e `kinetic_title`) quebra textos com mais de 14
  caracteres em até 2 linhas balanceadas (`<br>` no espaço mais próximo do
  centro, `max-width: 78vw`, `line-height: 0.94`).
- `motion_apply` executa `camera_fx` e `perspective_25d` primeiro, dispara o
  matte dos `text_behind` em `ThreadPoolExecutor(max_workers=1)` em paralelo
  ao lote `render_html_alpha_batch` e grava `matte_progress` separado no
  `motion_apply_result.json` sem congelar `items_completed`/`eta_sec`.
- `enforce_reading_time` não invade o início de um B-roll em `V2`
  (`broll_start - start >= 2.0`): limita `new_end = round(broll_start - 0.1, 3)`
  e registra `motion_reading_time_extended:<asset_id>:<orig>-><new>`.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````
