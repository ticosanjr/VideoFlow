"""Deterministic music-bed and SFX cue suggestion from timeline signals."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vf_core.contracts import EditedSentence, EditedTranscript, StageManifest
from vf_core.envelope import BaseTimeline
from vf_core.timeline_occupancy import TimelineOccupancy, subtract_windows

from .models import AudioCueSuggestion, SfxCategory

_NUMBER_RE = re.compile(r"\d")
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


MAX_SFX_REUSES = 3
BASIC_SFX_CATEGORIES: tuple[SfxCategory, ...] = (
    "whoosh",
    "click",
    "pop",
    "hit",
)

SFX_TAXONOMY: dict[SfxCategory, dict[str, Any]] = {
    "whoosh": {
        "gain_db": -18.0,
        "queries": ["whoosh", "swoosh", "transition"],
    },
    "riser": {
        "gain_db": -18.0,
        "queries": ["riser", "swell", "sweep"],
    },
    "hit": {
        "gain_db": -14.0,
        "queries": ["impact", "boom", "hit"],
    },
    "click": {
        "gain_db": -20.0,
        "queries": ["click", "mouse click", "button"],
    },
    "pop": {
        "gain_db": -18.0,
        "queries": ["pop", "bubble", "blip"],
    },
    "typewriter": {
        "gain_db": -20.0,
        "queries": ["keyboard", "typing", "typewriter"],
    },
    "shutter": {
        "gain_db": -18.0,
        "queries": ["shutter", "camera click"],
    },
    "sub_drop": {
        "gain_db": -16.0,
        "queries": ["bass drop", "sub drop", "boom"],
    },
    "ding": {
        "gain_db": -18.0,
        "queries": ["bell", "chime", "ding"],
    },
    "glitch": {
        "gain_db": -18.0,
        "queries": ["glitch", "static"],
    },
    "ambience": {
        "gain_db": -28.0,
        "queries": ["room tone", "ambience"],
    },
}


def _camera_fx_items(
    motion_manifest: StageManifest | None,
) -> list[dict[str, Any]]:
    if motion_manifest is None:
        return []
    fx_items = (motion_manifest.meta or {}).get("v1_camera_fx")
    if not isinstance(fx_items, list):
        return []
    return [item for item in fx_items if isinstance(item, dict)]


def _camera_fx_starts(motion_manifest: StageManifest | None) -> list[float]:
    starts: list[float] = []
    for item in _camera_fx_items(motion_manifest):
        effect = str(item.get("effect") or "")
        if not (
            effect
            in {
                "punch_in",
                "jump_punch_in",
                "snap_zoom_in",
                "drop_in",
            }
            or "punch" in effect
            or "snap" in effect
        ):
            continue
        try:
            start = float(item.get("start_sec"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(start):
            starts.append(start)
    return starts


def _motion_visual_anchors(
    motion_manifest: StageManifest | None,
    *,
    basic_only: bool = True,
) -> list[tuple[float, float, SfxCategory, str, list[str]]]:
    """SFX anchors on real screen changes from the motion manifest."""
    if motion_manifest is None:
        return []
    anchors: list[tuple[float, float, SfxCategory, str, list[str]]] = []
    last_end: float | None = None
    for asset in motion_manifest.assets:
        if not asset.approved:
            continue
        meta = asset.meta or {}
        try:
            start = float(asset.start_sec)
            end_sec = float(asset.end_sec)
        except (TypeError, ValueError):
            continue
        if (
            not math.isfinite(start)
            or not math.isfinite(end_sec)
            or end_sec <= start
        ):
            continue
        template = str(meta.get("template") or "")
        if "corners" in meta:
            category: SfxCategory = "whoosh" if basic_only else "shutter"
            reason = "motion_perspective"
        elif template == "kpi_counter":
            category = "hit"
            reason = "motion_kpi"
        elif meta.get("text_behind"):
            category = "pop"
            reason = "motion_graphic"
        else:
            category = "click"
            reason = "motion_graphic"
        anchors.append((start, 4.0, category, reason, ["motion"]))
        last_end = end_sec if last_end is None else max(last_end, end_sec)
    for fx_start in _camera_fx_starts(motion_manifest):
        anchors.append(
            (
                fx_start,
                4.0,
                "whoosh",
                "motion_camera_fx",
                ["camera_fx"],
            )
        )
    if last_end is not None:
        anchors.append(
            (
                last_end,
                3.0,
                "hit" if basic_only else "sub_drop",
                "motion_block_end",
                ["motion"],
            )
        )
    return anchors


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(word.word for word in sentence.words)


def _caption_anchor_start(item: dict[str, Any]) -> float | None:
    try:
        start = float(item.get("start_sec", -1.0))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(start) or start < 0:
        return None
    if item.get("end_sec") is not None:
        try:
            end = float(item.get("end_sec"))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(end) or end <= start:
            return None
    return start


def _captions_plan_anchors(
    captions_plan_path: Path | None,
) -> list[tuple[float, float, str, str, list[str]]]:
    if captions_plan_path is None:
        return []
    try:
        payload = json.loads(Path(captions_plan_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    if not isinstance(payload, dict):
        return []
    anchors: list[tuple[float, float, SfxCategory, str, list[str]]] = []
    moments = payload.get("selected_moments")
    if isinstance(moments, list):
        for moment in moments:
            if not isinstance(moment, dict) or not moment.get("is_hook"):
                continue
            start = _caption_anchor_start(moment)
            if start is not None:
                anchors.append(
                    (
                        start,
                        5.0,
                        "whoosh",
                        "captions_hook",
                        ["hook", "captions"],
                    )
                )
    if not anchors:
        chunks = payload.get("chunks")
        if isinstance(chunks, list) and chunks:
            first = chunks[0]
            if isinstance(first, dict):
                start = _caption_anchor_start(first)
                if start is not None:
                    anchors.append(
                        (
                            start,
                            3.0,
                            "whoosh",
                            "captions_start",
                            ["captions"],
                        )
                    )
    return anchors


def _v3_suppression_windows(
    motion_manifest: StageManifest | None,
) -> list[tuple[float, float]]:
    """Approved V3 (z 15..25) windows that suppress B-roll."""
    if motion_manifest is None:
        return []
    windows: list[tuple[float, float]] = []
    for asset in motion_manifest.assets:
        if not asset.approved:
            continue
        if not (15 <= int(asset.z_hint) <= 25):
            continue
        if (asset.meta or {}).get("allow_broll_overlap") is True:
            continue
        try:
            start = float(asset.start_sec)
            end = float(asset.end_sec)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(start) or not math.isfinite(end) or end <= start:
            continue
        windows.append((start, end))
    return sorted(windows)


def _free_segment_start(
    start: float,
    end: float,
    windows: Sequence[tuple[float, float]],
) -> float | None:
    """Start of the largest free segment >= 2.0 s, or None."""
    segments = subtract_windows([(start, end)], windows)
    kept = [seg for seg in segments if seg[1] - seg[0] >= 2.0]
    if not kept:
        return None
    return max(kept, key=lambda seg: seg[1] - seg[0])[0]


_CueAnchor = tuple[float, float, SfxCategory, str, list[str]]


def _visual_end_times(
    broll_manifest: StageManifest | None,
    motion_manifest: StageManifest | None,
) -> list[float]:
    ends: list[float] = []
    for manifest in (broll_manifest, motion_manifest):
        if manifest is None:
            continue
        for asset in manifest.assets:
            if not asset.approved:
                continue
            try:
                asset_start = float(asset.start_sec)
                asset_end = float(asset.end_sec)
            except (TypeError, ValueError):
                continue
            if (
                math.isfinite(asset_start)
                and math.isfinite(asset_end)
                and asset_end > asset_start
            ):
                ends.append(asset_end)
        for item in _camera_fx_items(manifest):
            try:
                fx_end = float(item.get("end_sec"))
            except (TypeError, ValueError):
                continue
            if math.isfinite(fx_end) and fx_end >= 0.0:
                ends.append(fx_end)
    return ends


def _music_bed_cue(duration: float) -> AudioCueSuggestion:
    return AudioCueSuggestion(
        start_sec=0.0,
        end_sec=duration,
        kind="music",
        suggested_queries=[
            "ambient instrumental",
            "electronic instrumental",
            "piano instrumental",
        ],
        reason="background_bed",
        score=10.0,
        signals=["background_music"],
        category="ambience",
        gain_db=-18.0,
    )


def _collect_transcript_anchors(
    sentences: Sequence[EditedSentence],
    *,
    basic_only: bool,
) -> list[_CueAnchor]:
    anchors: list[_CueAnchor] = []
    if sentences:
        anchors.append(
            (
                sentences[0].edited_start_sec,
                5.0,
                "whoosh",
                "hook_start",
                ["hook"],
            )
        )
    for sentence in sentences:
        text = _sentence_text(sentence)
        start = float(sentence.edited_start_sec)
        if _NUMBER_RE.search(text):
            anchors.append(
                (
                    start,
                    3.0,
                    "hit",
                    "metric_moment",
                    ["metric"],
                )
            )
        tokens = {
            token.casefold().strip(".,;:!?()[]{}\"'")
            for token in text.split()
        }
        if tokens.intersection(_EDITORIAL_TERMS) or "?" in text or "!" in text:
            anchors.append(
                (
                    start,
                    3.0,
                    "pop" if basic_only else "ding",
                    "editorial_turn",
                    ["editorial_turn"],
                )
            )
    return anchors


def _resolve_v3_windows(
    occupancy: TimelineOccupancy | None,
    motion_manifest: StageManifest | None,
) -> list[tuple[float, float]]:
    if occupancy is None:
        return _v3_suppression_windows(motion_manifest)
    v3_windows = occupancy.intervals(tracks=("V3",))
    if motion_manifest is not None:
        allowed_windows = [
            (float(asset.start_sec), float(asset.end_sec))
            for asset in motion_manifest.assets
            if asset.approved
            and 15 <= int(asset.z_hint) <= 25
            and (asset.meta or {}).get("allow_broll_overlap") is True
        ]
        if allowed_windows:
            v3_windows = subtract_windows(v3_windows, allowed_windows)
    return list(v3_windows)


def _collect_broll_anchors(
    broll_manifest: StageManifest | None,
    v3_windows: Sequence[tuple[float, float]],
) -> list[_CueAnchor]:
    if broll_manifest is None:
        return []
    anchors: list[_CueAnchor] = []
    for asset in broll_manifest.assets:
        if not asset.approved:
            continue
        try:
            asset_start = float(asset.start_sec)
            asset_end = float(asset.end_sec)
        except (TypeError, ValueError):
            continue
        if (
            not math.isfinite(asset_start)
            or not math.isfinite(asset_end)
            or asset_end <= asset_start
        ):
            continue
        anchor_start = _free_segment_start(asset_start, asset_end, v3_windows)
        if anchor_start is None:
            continue
        anchors.append(
            (
                float(anchor_start),
                4.0,
                "whoosh",
                "broll_transition",
                ["broll"],
            )
        )
    return anchors


def _collect_cut_transition_anchors(
    base_timeline: BaseTimeline | None,
) -> list[_CueAnchor]:
    if base_timeline is None:
        return []
    video_track = next(
        (track for track in base_timeline.tracks if track.kind == "video"),
        None,
    )
    if video_track is None:
        return []
    anchors: list[_CueAnchor] = []
    fps_num = base_timeline.profile.fps_num
    fps_den = base_timeline.profile.fps_den
    for clip in sorted(
        video_track.clips,
        key=lambda item: item.timeline_in_frame,
    ):
        moment = clip.timeline_in_frame * fps_den / fps_num
        if moment > 0:
            anchors.append(
                (
                    float(moment),
                    2.0,
                    "whoosh",
                    "cut_transition",
                    ["cut"],
                )
            )
    return anchors


def _visual_event_starts(
    broll_manifest: StageManifest | None,
    motion_manifest: StageManifest | None,
) -> tuple[set[float], bool]:
    visual_starts: set[float] = set()
    has_visual_events = False
    for manifest in (broll_manifest, motion_manifest):
        if manifest is None:
            continue
        for asset in manifest.assets:
            if not asset.approved:
                continue
            try:
                asset_start = float(asset.start_sec)
                asset_end = float(asset.end_sec)
            except (TypeError, ValueError):
                continue
            if (
                not math.isfinite(asset_start)
                or not math.isfinite(asset_end)
                or asset_end <= asset_start
            ):
                continue
            has_visual_events = True
            visual_starts.add(round(asset_start, 6))
    return visual_starts, has_visual_events


def _build_optional_fill_anchors(
    sentences: Sequence[EditedSentence],
    motion_manifest: StageManifest | None,
    *,
    duration: float,
    basic_only: bool,
) -> list[_CueAnchor]:
    optional_fill_anchors: list[_CueAnchor] = []
    for fx_start in _camera_fx_starts(motion_manifest):
        if 0.0 <= fx_start < duration:
            optional_fill_anchors.append(
                (
                    fx_start,
                    4.0,
                    "whoosh",
                    "motion_camera_fx",
                    ["camera_fx"],
                )
            )
    if sentences:
        chapter_spacing = max(60.0, duration / 8.0)
        max_chapter_time = max(0.0, duration - 20.0)
        chapter_times: list[float] = []
        for sentence in sentences:
            marker = float(sentence.edited_start_sec)
            if marker <= 0.0 or marker > max_chapter_time + 1e-9:
                continue
            previous_marker = chapter_times[-1] if chapter_times else 0.0
            if marker - previous_marker < chapter_spacing - 1e-9:
                continue
            chapter_times.append(marker)
            optional_fill_anchors.append(
                (
                    marker,
                    2.0,
                    "pop" if basic_only else "click",
                    "chapter_marker",
                    ["chapter"],
                )
            )
    return optional_fill_anchors


def _valid_cue_anchors(
    anchors: Sequence[_CueAnchor],
    *,
    duration: float,
    visual_starts: set[float],
    has_visual_events: bool,
) -> list[_CueAnchor]:
    visual_reasons = {
        "broll_transition",
        "motion_kpi",
        "motion_graphic",
        "motion_perspective",
        "motion_camera_fx",
        "motion_block_end",
        "cut_transition",
    }
    return [
        anchor
        for anchor in anchors
        if 0 <= anchor[0] < duration
        and (
            anchor[0] >= 0.5
            or round(float(anchor[0]), 6) in visual_starts
        )
        and (not has_visual_events or anchor[3] in visual_reasons)
    ]


def _bucket_rank(anchor: _CueAnchor) -> int:
    reason = str(anchor[3])
    if reason.startswith("motion_"):
        return 0
    if reason == "broll_transition":
        return 1
    return 2


def _select_bucketed_anchors(
    valid_anchors: Sequence[_CueAnchor],
    *,
    effective_max_sfx: int,
    duration: float,
    min_sfx_gap_sec: float,
    basic_only: bool,
    has_visual_events: bool,
) -> list[_CueAnchor]:
    accepted: list[_CueAnchor] = []
    fallback_categories: tuple[SfxCategory, ...] = (
        BASIC_SFX_CATEGORIES if basic_only else ("whoosh", "click", "ding", "hit")
    )
    for bucket in range(effective_max_sfx):
        bucket_start = duration * bucket / effective_max_sfx
        bucket_end = duration * (bucket + 1) / effective_max_sfx
        in_bucket = [
            anchor
            for anchor in valid_anchors
            if bucket_start <= anchor[0] < bucket_end
            or (bucket == effective_max_sfx - 1 and anchor[0] == bucket_end)
        ]
        in_bucket.sort(
            key=lambda item: (-item[1], _bucket_rank(item), item[0])
        )
        chosen: _CueAnchor | None = None
        for anchor in in_bucket:
            if accepted and (anchor[0] - accepted[-1][0] < min_sfx_gap_sec):
                continue
            chosen = anchor
            break
        if chosen is None and has_visual_events:
            continue
        if chosen is None:
            midpoint = (bucket_start + bucket_end) / 2.0
            if accepted:
                midpoint = max(
                    midpoint,
                    accepted[-1][0] + min_sfx_gap_sec,
                )
            if midpoint >= bucket_end or midpoint >= duration:
                continue
            chosen = (
                midpoint,
                1.0,
                fallback_categories[bucket % len(fallback_categories)],
                "uniform_distribution",
                ["uniform"],
            )
        accepted.append(chosen)
    return accepted


def _next_visual_gap_fill(
    accepted: Sequence[_CueAnchor],
    optional_fill_anchors: Sequence[_CueAnchor],
    *,
    duration: float,
    min_visual_gap: float,
    fallback_categories: Sequence[SfxCategory],
) -> _CueAnchor | None:
    starts = sorted(float(item[0]) for item in accepted)
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for moment in starts:
        if moment - cursor > 28.0 + 1e-9:
            gaps.append((cursor, moment))
        cursor = max(cursor, moment)
    if duration - cursor > 28.0 + 1e-9:
        gaps.append((cursor, duration))
    if not gaps:
        return None
    gap_start, gap_end = max(
        gaps,
        key=lambda item: (item[1] - item[0], -item[0]),
    )
    midpoint = (gap_start + gap_end) / 2.0
    optional_candidates = [
        anchor
        for anchor in optional_fill_anchors
        if gap_start + min_visual_gap - 1e-9
        <= float(anchor[0])
        <= gap_end - min_visual_gap + 1e-9
        and all(
            abs(float(anchor[0]) - float(item[0]))
            >= max(min_visual_gap, 4.0) - 1e-9
            for item in accepted
        )
    ]
    if optional_candidates:
        return min(
            optional_candidates,
            key=lambda item: (
                0 if str(item[3]) == "motion_camera_fx" else 1,
                abs(float(item[0]) - midpoint),
                float(item[0]),
            ),
        )
    bias = 0.0
    if gap_start <= 1e-9:
        bias = min(32.0, max(0.0, gap_end - min_visual_gap))
    elif gap_end >= duration - 1e-9:
        bias = max(gap_start, min(gap_end - 32.0, duration - 0.5))
    candidate = (
        bias
        if bias > 0.0
        else min(
            max(midpoint, gap_start + min_visual_gap),
            gap_end - min_visual_gap,
        )
    )
    if (
        candidate <= gap_start + min_visual_gap - 1e-9
        or candidate >= gap_end - min_visual_gap + 1e-9
        or candidate >= duration - 0.5 - 1e-9
        or candidate < 0.5
    ):
        return None
    if any(
        abs(candidate - float(item[0])) < min_visual_gap - 1e-9
        for item in accepted
    ):
        return None
    return (
        round(candidate, 3),
        1.0,
        fallback_categories[len(accepted) % len(fallback_categories)],
        "visual_gap_fill",
        ["visual_gap"],
    )


def _fill_large_visual_gaps(
    accepted: list[_CueAnchor],
    valid_anchors: Sequence[_CueAnchor],
    optional_fill_anchors: Sequence[_CueAnchor],
    *,
    duration: float,
    effective_max_sfx: int,
    min_sfx_gap_sec: float,
    has_visual_events: bool,
    basic_only: bool,
) -> None:
    min_visual_gap = max(float(min_sfx_gap_sec), 4.0)
    visual_entry_anchors = [
        anchor
        for anchor in valid_anchors
        if str(anchor[3])
        in {
            "broll_transition",
            "motion_kpi",
            "motion_graphic",
            "motion_perspective",
        }
    ]
    if not has_visual_events:
        return
    for anchor in sorted(
        visual_entry_anchors,
        key=lambda item: (float(item[0]), str(item[3])),
    ):
        if len(accepted) >= effective_max_sfx:
            break
        anchor_start = float(anchor[0])
        if any(
            abs(anchor_start - float(item[0])) < min_visual_gap - 1e-9
            for item in accepted
        ):
            continue
        accepted.append(anchor)
    if not (optional_fill_anchors or len(visual_entry_anchors) >= 3):
        return
    fallback_categories: tuple[SfxCategory, ...] = (
        BASIC_SFX_CATEGORIES if basic_only else ("whoosh", "click", "ding", "hit")
    )
    while len(accepted) < effective_max_sfx:
        chosen = _next_visual_gap_fill(
            accepted,
            optional_fill_anchors,
            duration=duration,
            min_visual_gap=min_visual_gap,
            fallback_categories=fallback_categories,
        )
        if chosen is None:
            break
        accepted.append(chosen)


def _build_sfx_cues(
    accepted: Sequence[_CueAnchor],
    *,
    duration: float,
    hide_v1: bool,
    last_visual_end: float | None,
) -> list[AudioCueSuggestion]:
    sfx_cues = [
        AudioCueSuggestion(
            start_sec=start,
            end_sec=min(duration, start + 1.5),
            kind="sfx",
            suggested_queries=list(SFX_TAXONOMY[category]["queries"]),
            reason=reason,
            score=score,
            signals=signals,
            category=category,
            gain_db=float(SFX_TAXONOMY[category]["gain_db"]),
        )
        for start, score, category, reason, signals in sorted(
            accepted,
            key=lambda item: item[0],
        )
    ]
    if hide_v1 and last_visual_end is not None:
        sfx_cues = [
            cue for cue in sfx_cues if cue.start_sec <= last_visual_end
        ]
    return sfx_cues


def suggest_audio_cues(
    transcript: EditedTranscript,
    *,
    base_timeline: BaseTimeline | None = None,
    broll_manifest: StageManifest | None = None,
    motion_manifest: StageManifest | None = None,
    captions_plan_path: Path | None = None,
    max_sfx: int = 10,
    min_sfx_gap_sec: float = 6.0,
    basic_only: bool = True,
    occupancy: TimelineOccupancy | None = None,
    hide_v1: bool = False,
) -> list[AudioCueSuggestion]:
    """Suggest one music bed plus spaced SFX cues from timeline signals.

    With ``basic_only=True`` (default) SFX use only whoosh/click/pop/
    hit. When B-roll/motion manifests contain approved events, cues
    land exclusively on real visual-change anchors (never invented
    midpoints) and events before 0.5 s are ignored unless a V2/V3
    overlay actually starts there.
    """
    gap_sec = float(min_sfx_gap_sec)
    if not math.isfinite(gap_sec) or gap_sec < 0:
        raise ValueError("invalid_min_gap")
    min_sfx_gap_sec = gap_sec
    duration = float(transcript.edited_duration_sec)
    if not math.isfinite(duration) or duration <= 0:
        return []
    music = _music_bed_cue(duration)
    effective_max_sfx = min(max_sfx, 200)
    last_visual_end: float | None = None
    if hide_v1:
        proportional = max(4, min(16, int(duration // 45)))
        effective_max_sfx = min(max_sfx, proportional) if max_sfx > 0 else proportional
        effective_max_sfx = min(effective_max_sfx, 200)
        visual_ends = _visual_end_times(broll_manifest, motion_manifest)
        last_visual_end = max(visual_ends) if visual_ends else None
    if max_sfx <= 0 and not hide_v1:
        return [music]
    if hide_v1 and effective_max_sfx <= 0:
        return [music]
    sentences = sorted(transcript.sentences, key=lambda item: item.edited_start_sec)
    anchors = _collect_transcript_anchors(sentences, basic_only=basic_only)
    v3_windows = _resolve_v3_windows(occupancy, motion_manifest)
    anchors.extend(_collect_broll_anchors(broll_manifest, v3_windows))
    anchors.extend(_motion_visual_anchors(motion_manifest, basic_only=basic_only))
    anchors.extend(_captions_plan_anchors(captions_plan_path))
    anchors.extend(_collect_cut_transition_anchors(base_timeline))
    visual_starts, has_visual_events = _visual_event_starts(
        broll_manifest, motion_manifest
    )
    optional_fill_anchors = _build_optional_fill_anchors(
        sentences, motion_manifest, duration=duration, basic_only=basic_only
    )
    valid_anchors = _valid_cue_anchors(
        anchors, duration=duration, visual_starts=visual_starts,
        has_visual_events=has_visual_events,
    )
    accepted = _select_bucketed_anchors(
        valid_anchors, effective_max_sfx=effective_max_sfx, duration=duration,
        min_sfx_gap_sec=min_sfx_gap_sec, basic_only=basic_only,
        has_visual_events=has_visual_events,
    )
    _fill_large_visual_gaps(
        accepted, valid_anchors, optional_fill_anchors, duration=duration,
        effective_max_sfx=effective_max_sfx, min_sfx_gap_sec=min_sfx_gap_sec,
        has_visual_events=has_visual_events, basic_only=basic_only,
    )
    sfx_cues = _build_sfx_cues(
        accepted, duration=duration, hide_v1=hide_v1,
        last_visual_end=last_visual_end,
    )
    return [music, *sfx_cues]
