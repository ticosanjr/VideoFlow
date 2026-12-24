"""Deterministic multi-source timeline assembler and narrator PiP helpers."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .contracts import (
    AspectPreset,
    AssetEntry,
    MediaInputSpec,
    SafeAreaSpec,
    safe_area_for,
)
from .envelope import BaseTimeline
from .face_framing import (
    FaceAnchor,
    compute_cover_crop_box,
    face_anchor_from_box,
    stabilize_face_anchors,
)
from .ffmpeg import CoreMediaError, MediaProbe, probe_media
from .kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
)
from .scene_map import SceneMap

_PIP_CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")


def choose_safe_pip_corner(
    scene_map: SceneMap | None,
    start_sec: float,
    end_sec: float,
    *,
    has_bottom_captions: bool = True,
) -> str:
    """Pick a PiP corner avoiding the presenter side and bottom captions."""
    default_corner = "top_right" if has_bottom_captions else "bottom_right"
    if scene_map is None:
        return default_corner
    segments = getattr(scene_map, "segments", None)
    if not isinstance(segments, Sequence) or isinstance(segments, (str, bytes)):
        return default_corner
    start = float(start_sec)
    end = float(end_sec)
    if end < start:
        start, end = end, start
    samples: list[tuple[float, float, float]] = []
    for segment in segments:
        if not bool(getattr(segment, "has_face", False)):
            continue
        seg_start = float(getattr(segment, "start_sec", 0.0))
        seg_end = float(getattr(segment, "end_sec", 0.0))
        if end > start:
            overlap = max(
                0.0,
                min(end, seg_end) - max(start, seg_start),
            )
        elif seg_start <= start < seg_end:
            overlap = max(0.0, seg_end - seg_start)
        else:
            overlap = 0.0
        if overlap <= 0:
            continue
        samples.append(
            (
                float(getattr(segment, "cx", 0.5)),
                float(getattr(segment, "cy", 0.5)),
                overlap,
            )
        )
    if not samples:
        return default_corner
    total_weight = sum(weight for _cx, _cy, weight in samples)
    if total_weight <= 0:
        return default_corner
    weighted_cx = (
        sum(cx * weight for cx, _cy, weight in samples) / total_weight
    )
    weighted_cy = (
        sum(cy * weight for _cx, cy, weight in samples) / total_weight
    )
    right_occupied = weighted_cx > 0.58
    if has_bottom_captions:
        return "top_left" if right_occupied else "top_right"
    horizontal = "left" if right_occupied else "right"
    vertical = "top" if weighted_cy >= 0.5 else "bottom"
    corner = f"{vertical}_{horizontal}"
    return corner if corner in _PIP_CORNERS else default_corner


def aspect_preset_for_profile(profile: KdenliveProfile) -> AspectPreset:
    if profile.height > profile.width:
        return "portrait_9_16"
    if profile.width == profile.height:
        return "square_1_1"
    return "landscape_16_9"


def _frame_at(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(float(seconds) * profile.fps_num / profile.fps_den)),
    )


def _sanitize_asset_id(raw: str, used: set[str]) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw).strip("_") or "input"
    base = cleaned[:56]
    candidate = base
    index = 2
    while candidate in used:
        candidate = f"{base}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _trimmed_bounds(
    spec: MediaInputSpec,
    probe: MediaProbe,
) -> tuple[float, float]:
    duration = max(0.0, float(probe.duration_sec))
    start = max(0.0, float(spec.start_sec))
    if duration > 0:
        start = min(start, max(0.0, duration - 0.001))
    end = duration if spec.end_sec is None else float(spec.end_sec)
    if duration > 0:
        end = min(end, duration)
    if end <= start:
        raise ValueError("invalid_input_bounds")
    return start, end


def _input_asset(
    spec: MediaInputSpec,
    *,
    asset_id: str,
    path: Path,
    probe: MediaProbe,
    profile: KdenliveProfile,
) -> KdenliveAsset:
    has_video = bool(probe.has_video)
    duration_frames = max(
        1,
        int(math.floor(float(probe.duration_sec) * profile.fps_num / profile.fps_den)),
    )
    width = int(probe.display_width or probe.width or (profile.width if has_video else 0))
    height = int(probe.display_height or probe.height or (profile.height if has_video else 0))
    fps_num = int(probe.fps_num or profile.fps_num)
    fps_den = int(probe.fps_den or profile.fps_den)
    return KdenliveAsset(
        asset_id=asset_id,
        path=str(path.resolve()),
        kind="video" if has_video else "audio",
        duration_frames=duration_frames,
        width=max(0, width),
        height=max(0, height),
        fps_num=max(1, fps_num),
        fps_den=max(1, fps_den),
        sample_rate=max(1, int(probe.sample_rate or 48000)),
        channels=max(
            0,
            int(probe.channels or (2 if has_video else 1)),
        ),
        video_index=max(0, int(probe.video_stream_index)) if probe.has_video else -1,
        audio_index=max(0, int(probe.audio_stream_index)) if probe.has_audio else -1,
        bit_rate=max(0, int(probe.bit_rate or 0)),
        file_size=max(0, int(probe.file_size or 0)),
    )


def _clip_for_input(
    *,
    asset_id: str,
    spec: MediaInputSpec,
    probe: MediaProbe,
    profile: KdenliveProfile,
    group_key: str = "",
    max_duration_sec: float | None = None,
) -> KdenliveClipItem:
    start, end = _trimmed_bounds(spec, probe)
    if max_duration_sec is not None:
        end = min(end, start + max(0.0, float(max_duration_sec)))
    total_frames = max(
        1,
        int(math.floor(float(probe.duration_sec) * profile.fps_num / profile.fps_den)),
    )
    start_frame = min(_frame_at(start, profile), total_frames - 1)
    end_frame = max(start_frame + 1, min(total_frames, _frame_at(end, profile)))
    duration_frames = max(1, min(total_frames - start_frame, end_frame - start_frame))
    return KdenliveClipItem(
        asset_id=asset_id,
        timeline_in_frame=0,
        source_in_frame=start_frame,
        duration_frames=duration_frames,
        av_group_key=group_key,
    )


def _pick_primary(
    entries: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]]:
    narrators = [e for e in entries if e["spec"].role == "audio_narrator"]
    a_rolls = [e for e in entries if e["spec"].role == "a_roll"]
    primary_voice: dict[str, Any] | None = None
    primary_video: dict[str, Any] | None = None
    auxiliary: list[dict[str, Any]] = []
    if narrators:
        candidate = next(
            (e for e in narrators if e["probe"].has_audio),
            None,
        )
        if candidate is None:
            raise ValueError("missing_primary_audio_source")
        primary_voice = candidate
        primary_video = next(
            (e for e in a_rolls if e["probe"].has_video),
            None,
        )
        for entry in entries:
            if entry is primary_voice or entry is primary_video:
                continue
            if entry["spec"].role == "a_roll" and not entry["probe"].has_video:
                continue
            auxiliary.append(entry)
    else:
        candidate = next(
            (e for e in a_rolls if e["probe"].has_audio),
            None,
        )
        if candidate is None:
            candidate = next(
                (e for e in entries if e["spec"].role == "a_roll" and e["probe"].has_audio),
                None,
            )
        if candidate is None:
            raise ValueError("missing_primary_audio_source")
        primary_voice = candidate
        primary_video = candidate if candidate["probe"].has_video else None
        if primary_video is None:
            primary_video = next(
                (e for e in a_rolls if e["probe"].has_video),
                None,
            )
        for entry in entries:
            if entry is primary_voice or entry is primary_video:
                continue
            if entry["spec"].role == "a_roll" and not entry["probe"].has_video:
                continue
            auxiliary.append(entry)
    return primary_voice, primary_video, auxiliary


def build_multi_source_timeline(
    inputs: Sequence[MediaInputSpec],
    profile: KdenliveProfile,
) -> BaseTimeline:
    """Build a deterministic ``BaseTimeline`` for single/multi-source jobs.

    Roles map to canonical tracks: ``a_roll``/``audio_narrator`` supply
    the primary voice on ``A1``; the primary video fills ``V1``; auxiliary
    ``screen`` / ``b_roll_source`` / secondary ``a_roll`` sources are
    placed on ``V2``+ as trimmed subclips sharing the same timeline.
    """
    specs = [
        item if isinstance(item, MediaInputSpec) else MediaInputSpec.model_validate(item)
        for item in inputs
    ]
    if not specs:
        raise ValueError("missing_primary_audio_source")
    aspect = aspect_preset_for_profile(profile)
    safe_area: SafeAreaSpec = safe_area_for(aspect)
    used_ids: set[str] = set()
    entries: list[dict[str, Any]] = []
    for spec in specs:
        path = Path(spec.path).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        probe = probe_media(path)
        raw_id = spec.label.strip() or spec.role
        asset_id = _sanitize_asset_id(raw_id, used_ids)
        entries.append(
            {
                "spec": spec,
                "path": path.resolve(),
                "probe": probe,
                "asset_id": asset_id,
            }
        )
    primary_voice, primary_video, auxiliary = _pick_primary(entries)
    voice_start, voice_end = _trimmed_bounds(primary_voice["spec"], primary_voice["probe"])
    voice_duration = max(0.0, voice_end - voice_start)
    video_duration = 0.0
    if primary_video is not None:
        video_start, video_end = _trimmed_bounds(primary_video["spec"], primary_video["probe"])
        video_duration = max(0.0, video_end - video_start)
    duration = max(voice_duration, video_duration, 0.01)

    assets: list[KdenliveAsset] = []
    asset_by_id: dict[str, KdenliveAsset] = {}
    for entry in entries:
        asset = _input_asset(
            entry["spec"],
            asset_id=entry["asset_id"],
            path=entry["path"],
            probe=entry["probe"],
            profile=profile,
        )
        assets.append(asset)
        asset_by_id[asset.asset_id] = asset

    video_tracks: list[KdenliveTrackSpec] = []
    v1_clips: list[KdenliveClipItem] = []
    if primary_video is not None:
        same_as_voice = primary_video is primary_voice
        group_key = primary_video["asset_id"] if same_as_voice else ""
        v1_clips.append(
            _clip_for_input(
                asset_id=primary_video["asset_id"],
                spec=primary_video["spec"],
                probe=primary_video["probe"],
                profile=profile,
                group_key=group_key,
                max_duration_sec=duration,
            )
        )
    elif primary_voice["probe"].has_video:
        v1_clips.append(
            _clip_for_input(
                asset_id=primary_voice["asset_id"],
                spec=primary_voice["spec"],
                probe=primary_voice["probe"],
                profile=profile,
                group_key=primary_voice["asset_id"],
                max_duration_sec=duration,
            )
        )
    video_tracks.append(KdenliveTrackSpec(name="V1", kind="video", clips=v1_clips))

    aux_sorted = sorted(
        enumerate(auxiliary),
        key=lambda pair: (
            {
                "screen": 0,
                "b_roll_source": 1,
                "a_roll": 2,
                "audio_narrator": 3,
            }.get(pair[1]["spec"].role, 9),
            pair[0],
        ),
    )
    next_video_number = 2
    for _position, entry in aux_sorted:
        if entry["spec"].role == "b_roll_source":
            # Pool/media asset only: raw b_roll_source never auto-overlays V2.
            continue
        if not entry["probe"].has_video:
            continue
        track_name = f"V{next_video_number}"
        next_video_number += 1
        clip = _clip_for_input(
            asset_id=entry["asset_id"],
            spec=entry["spec"],
            probe=entry["probe"],
            profile=profile,
            max_duration_sec=duration,
        )
        video_tracks.append(
            KdenliveTrackSpec(
                name=track_name,
                kind="video",
                clips=[clip],
            )
        )

    voice_group = primary_voice["asset_id"] if primary_video is primary_voice else ""
    voice_clip = _clip_for_input(
        asset_id=primary_voice["asset_id"],
        spec=primary_voice["spec"],
        probe=primary_voice["probe"],
        profile=profile,
        group_key=voice_group,
        max_duration_sec=duration,
    )
    audio_tracks = [
        KdenliveTrackSpec(
            name="A1",
            kind="audio",
            clips=[voice_clip],
        )
    ]
    tracks = [*audio_tracks, *video_tracks]
    mode = (
        "single_video"
        if len(specs) == 1 and specs[0].role == "a_roll"
        else "multi_source_single_project"
    )
    source_path = primary_video["path"] if primary_video is not None else primary_voice["path"]
    return BaseTimeline(
        source_video=str(source_path),
        edited_duration_sec=duration,
        profile=profile,
        assets=assets,
        tracks=tracks,
        aspect_preset=aspect,
        safe_area=safe_area,
        input_roles=[spec.role for spec in specs],
        multi_source=True,
        multi_source_mode=mode,
    )


def _resolve_input_path(raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def _first_video_track(base: BaseTimeline) -> KdenliveTrackSpec | None:
    for track in base.tracks:
        if track.name == "V1" and track.kind == "video":
            return track
    for track in base.tracks:
        if track.kind == "video":
            return track
    return None


def _has_track_overlap(
    track: KdenliveTrackSpec,
    clip: KdenliveClipItem,
) -> bool:
    start = clip.timeline_in_frame
    end = start + clip.duration_frames
    for existing in track.clips:
        other_start = existing.timeline_in_frame
        other_end = other_start + existing.duration_frames
        if start < other_end and end > other_start:
            return True
    return False


def _next_video_track_name(tracks: Sequence[KdenliveTrackSpec]) -> str:
    used = {track.name for track in tracks}
    index = 2
    while f"V{index}" in used:
        index += 1
    return f"V{index}"


def _media_input_key(spec: MediaInputSpec) -> tuple[str, str]:
    raw = str(spec.path or "").strip()
    try:
        resolved = str(
            Path(raw).expanduser().resolve()
            if raw
            else ""
        )
    except (OSError, ValueError):
        resolved = raw
    return (str(spec.role), resolved)


def merge_media_inputs(
    *groups: Sequence[MediaInputSpec | Mapping[str, Any]] | None,
) -> list[MediaInputSpec]:
    """Merge ``MediaInputSpec`` groups deduplicating ``(role, resolved_path)``.

    The first occurrence wins, preserving labels/bounds/metadata; later
    duplicates are ignored. Empty groups are harmless.
    """
    merged: list[MediaInputSpec] = []
    seen: set[tuple[str, str]] = set()
    for group in groups:
        if not group:
            continue
        for item in group:
            spec = (
                item
                if isinstance(item, MediaInputSpec)
                else MediaInputSpec.model_validate(item)
            )
            key = _media_input_key(spec)
            if key in seen:
                continue
            seen.add(key)
            merged.append(spec)
    return merged


def consolidate_auxiliary_inputs(
    base_timeline: BaseTimeline,
    aux_inputs: Sequence[MediaInputSpec | Mapping[str, Any]],
) -> list[MediaInputSpec]:
    """Return consolidated inputs preserving ``a_roll`` + ``b_roll_source``.

    The primary ``a_roll`` is derived from ``base_timeline.source_video`` when
    not supplied explicitly; auxiliary specs keep their labels and trim
    bounds. Duplicates share the same ``(role, resolved_path)`` identity.
    """
    specs = list(aux_inputs)
    base_source = str(base_timeline.source_video or "").strip()
    if base_source:
        specs.append(
            MediaInputSpec(
                path=base_source,
                role="a_roll",
                label="a_roll",
            )
        )
    merged = merge_media_inputs(specs)
    a_rolls = [spec for spec in merged if spec.role == "a_roll"]
    others = [spec for spec in merged if spec.role != "a_roll"]
    return [*a_rolls, *others]


def attach_auxiliary_inputs(
    base_timeline: BaseTimeline,
    aux_inputs: Sequence[MediaInputSpec | Mapping[str, Any]],
    profile: KdenliveProfile | None = None,
    *,
    return_inputs: bool = False,
) -> BaseTimeline | tuple[BaseTimeline, list[MediaInputSpec]]:
    """Attach auxiliary media inputs without touching decup V1/A1 clips.

    ``b_roll_source`` media is registered in ``assets`` (project FPS) for pool
    slicing/slots and never becomes an automatic ``t=0`` overlay. Explicit
    ``screen`` inputs may populate ``V2``; all existing decup clips in
    ``V1``/``A1`` are preserved byte-for-byte.

    When ``return_inputs`` is true, returns ``(timeline, consolidated_inputs)``
    so callers can persist ``a_roll`` + ``b_roll_source`` in
    ``JobState.inputs`` without losing the decup source.
    """
    result = base_timeline.model_copy(deep=True)
    specs = [
        item if isinstance(item, MediaInputSpec) else MediaInputSpec.model_validate(item)
        for item in aux_inputs
    ]
    if not specs:
        consolidated = consolidate_auxiliary_inputs(result, specs)
        if not result.multi_source:
            roles = {spec.role for spec in consolidated}
            mode = (
                "single_video"
                if roles and roles <= {"a_roll"}
                else "multi_source_single_project"
            )
            result = result.model_copy(
                update={
                    "multi_source": True,
                    "multi_source_mode": result.multi_source_mode or mode,
                }
            )
        if return_inputs:
            return result, consolidated
        return result
    active_profile = profile if profile is not None else result.profile
    used_ids = {asset.asset_id for asset in result.assets}
    assets_by_path: dict[tuple[str, str], KdenliveAsset] = {}
    for asset in result.assets:
        try:
            path_key = str(Path(asset.path).expanduser().resolve())
        except OSError:
            path_key = str(asset.path)
        assets_by_path.setdefault((asset.kind, path_key), asset)
    input_roles = list(result.input_roles)
    for spec in specs:
        if spec.role not in input_roles:
            input_roles.append(spec.role)
        if spec.role not in {"b_roll_source", "screen"}:
            continue
        path = _resolve_input_path(spec.path)
        try:
            probe = probe_media(path)
        except CoreMediaError as exc:
            raise ValueError(
                f"auxiliary_input_probe_failed: {path}"
            ) from exc
        kind = "video" if probe.has_video else "audio"
        asset = assets_by_path.get((kind, str(path)))
        if asset is None:
            asset_id = _sanitize_asset_id(
                spec.label.strip() or spec.role,
                used_ids,
            )
            asset = _input_asset(
                spec,
                asset_id=asset_id,
                path=path,
                probe=probe,
                profile=active_profile,
            )
            result.assets.append(asset)
            assets_by_path[(asset.kind, str(path))] = asset
        if spec.role == "b_roll_source":
            continue
        if not probe.has_video:
            continue
        clip = _clip_for_input(
            asset_id=asset.asset_id,
            spec=spec,
            probe=probe,
            profile=active_profile,
            max_duration_sec=max(0.01, float(result.edited_duration_sec)),
        )
        target = next(
            (
                track
                for track in result.tracks
                if track.name == "V2"
                and track.kind == "video"
                and not _has_track_overlap(track, clip)
            ),
            None,
        )
        if target is None:
            target = next(
                (
                    track
                    for track in result.tracks
                    if track.kind == "video"
                    and track.name.startswith("V")
                    and track.name != "V1"
                    and not _has_track_overlap(track, clip)
                ),
                None,
            )
        if target is None:
            target = KdenliveTrackSpec(
                name=(
                    "V2"
                    if not any(
                        track.name == "V2" and track.kind == "video"
                        for track in result.tracks
                    )
                    else _next_video_track_name(result.tracks)
                ),
                kind="video",
                clips=[],
            )
            result.tracks.append(target)
        target.clips.append(clip)
    mode = result.multi_source_mode or (
        "single_video"
        if input_roles and set(input_roles) <= {"a_roll"}
        else "multi_source_single_project"
    )
    updated = result.model_copy(
        update={
            "input_roles": input_roles,
            "multi_source": True,
            "multi_source_mode": mode,
        }
    )
    consolidated = consolidate_auxiliary_inputs(updated, specs)
    if return_inputs:
        return updated, consolidated
    return updated


def map_edited_window_to_source_clips(
    base_timeline: BaseTimeline,
    start_sec: float,
    end_sec: float,
) -> list[dict[str, Any]]:
    """Map an edited window to exact V1 source clips (frame-accurate).

    Returns one entry per non-empty intersection with a V1 clip, with
    ``source_in_frame = clip.source_in_frame + (overlap_start - clip.timeline_in_frame)``
    so narrator PiP lip-sync remains exact across decup cuts.
    """
    if start_sec < 0:
        raise ValueError("start_sec must be >= 0")
    if end_sec <= start_sec:
        raise ValueError("end_sec must be > start_sec")
    track = _first_video_track(base_timeline)
    if track is None or not track.clips:
        return []
    profile = base_timeline.profile
    fps = profile.fps_num / profile.fps_den
    if fps <= 0:
        return []
    window_start = _frame_at(start_sec, profile)
    window_end = _frame_at(end_sec, profile)
    if window_end <= window_start:
        return []
    segments: list[dict[str, Any]] = []
    ordered = sorted(track.clips, key=lambda clip: clip.timeline_in_frame)
    for clip in ordered:
        clip_start = clip.timeline_in_frame
        clip_end = clip_start + clip.duration_frames
        overlap_start = max(clip_start, window_start)
        overlap_end = min(clip_end, window_end)
        if overlap_end <= overlap_start:
            continue
        duration_frames = overlap_end - overlap_start
        source_in_frame = (
            clip.source_in_frame + (overlap_start - clip_start)
        )
        source_out_frame = source_in_frame + duration_frames
        segments.append(
            {
                "edited_start_frame": overlap_start,
                "edited_end_frame": overlap_end,
                "edited_start_sec": round(overlap_start / fps, 6),
                "edited_end_sec": round(overlap_end / fps, 6),
                "timeline_in_frame": overlap_start,
                "source_in_frame": source_in_frame,
                "source_out_frame": source_out_frame,
                "source_start_frame": source_in_frame,
                "source_end_frame": source_out_frame,
                "source_start_sec": round(source_in_frame / fps, 6),
                "source_end_sec": round(source_out_frame / fps, 6),
                "duration_frames": duration_frames,
                "duration_sec": round(duration_frames / fps, 6),
                "asset_id": clip.asset_id,
            }
        )
    return segments


def _normalize_corner(corner: str | None) -> str:
    cleaned = str(corner or "bottom_right").strip().lower().replace("-", "_")
    if cleaned == "auto" or not cleaned:
        cleaned = "bottom_right"
    if cleaned not in _PIP_CORNERS:
        raise ValueError("invalid_pip_corner")
    return cleaned


def _normalize_face_box(
    face_box: Any,
    *,
    source_width: float,
    source_height: float,
) -> tuple[float, float, float, float]:
    """Normalize a face box to ``(cx, cy, bw, bh)`` in 0..1."""
    raw: list[float]
    if face_box is None:
        return 0.5, 0.35, 0.22, 0.30
    if isinstance(face_box, Mapping):
        if all(key in face_box for key in ("cx", "cy", "bw", "bh")):
            raw = [
                float(face_box["cx"]),
                float(face_box["cy"]),
                float(face_box["bw"]),
                float(face_box["bh"]),
            ]
            return _clamp_face_box(raw)
        if all(key in face_box for key in ("x", "y", "w", "h")):
            x = float(face_box["x"])
            y = float(face_box["y"])
            w = float(face_box["w"])
            h = float(face_box["h"])
        elif all(key in face_box for key in ("left", "top", "width", "height")):
            x = float(face_box["left"])
            y = float(face_box["top"])
            w = float(face_box["width"])
            h = float(face_box["height"])
        else:
            return 0.5, 0.35, 0.22, 0.30
        if max(abs(x), abs(y), abs(w), abs(h)) > 1.0:
            x /= max(1.0, source_width)
            y /= max(1.0, source_height)
            w /= max(1.0, source_width)
            h /= max(1.0, source_height)
        return _clamp_face_box([x + w / 2.0, y + h / 2.0, w, h])
    if isinstance(face_box, Sequence) and not isinstance(face_box, (str, bytes)):
        values = [float(value) for value in face_box]
        if len(values) != 4:
            return 0.5, 0.35, 0.22, 0.30
        if max(abs(value) for value in values) > 1.0:
            # Treat as pixel box x, y, w, h when any value exceeds 1.
            x, y, w, h = values
            values = [
                x + w / 2.0,
                y + h / 2.0,
                w,
                h,
            ]
            values[0] /= max(1.0, source_width)
            values[1] /= max(1.0, source_height)
            values[2] /= max(1.0, source_width)
            values[3] /= max(1.0, source_height)
        return _clamp_face_box(values)
    return 0.5, 0.35, 0.22, 0.30


def _clamp_face_box(values: Sequence[float]) -> tuple[float, float, float, float]:
    cx = min(1.0, max(0.0, float(values[0])))
    cy = min(1.0, max(0.0, float(values[1])))
    bw = min(1.0, max(0.01, float(values[2])))
    bh = min(1.0, max(0.01, float(values[3])))
    return cx, cy, bw, bh


def _source_dimensions(
    source_path: str | Path,
    profile: KdenliveProfile,
) -> tuple[int, int]:
    path = Path(source_path).expanduser()
    if path.is_file():
        try:
            probe = probe_media(path)
            if probe.has_video:
                width = int(probe.display_width or probe.width or profile.width)
                height = int(probe.display_height or probe.height or profile.height)
                if width > 0 and height > 0:
                    return width, height
        except CoreMediaError:
            pass
    return int(profile.width), int(profile.height)


def _pip_crop_spec_for_anchor(
    source_width: int,
    source_height: int,
    anchor: FaceAnchor,
    aspect: float,
) -> KdenliveCropSpec:
    safe_aspect = max(0.01, float(aspect))
    target_h = 10000
    target_w = max(1, int(round(safe_aspect * target_h)))
    face_w = max(1.0, float(anchor.box_w_norm) * source_width)
    face_h = max(1.0, float(anchor.box_h_norm) * source_height)
    desired_w = max(
        face_w * 2.4,
        face_h * 2.4 * safe_aspect,
        source_width * 0.30,
    )
    base_cover_w = min(float(source_width), float(source_height) * safe_aspect)
    zoom = 1.0
    if base_cover_w > 0.0 and desired_w > 0.0:
        zoom = max(1.0, base_cover_w / min(desired_w, base_cover_w))
    left, top, crop_w, crop_h = compute_cover_crop_box(
        int(source_width),
        int(source_height),
        target_w,
        target_h,
        anchor,
        target_eye_y_ratio=0.42,
        zoom=zoom,
    )
    return KdenliveCropSpec(
        left=int(left),
        right=max(0, int(source_width) - int(left) - int(crop_w)),
        top=int(top),
        bottom=max(0, int(source_height) - int(top) - int(crop_h)),
    )


def _pip_rect(
    *,
    profile: KdenliveProfile,
    corner: str,
) -> dict[str, Any]:
    canvas_w = int(profile.width)
    canvas_h = int(profile.height)
    aspect_preset = aspect_preset_for_profile(profile)
    safe = safe_area_for(aspect_preset)
    pip_w = max(2, int(round(canvas_w * 0.30)))
    pip_h = max(2, int(round(pip_w * canvas_h / max(1, canvas_w))))
    left_bound = safe.left_px
    right_bound = max(left_bound, canvas_w - safe.right_px)
    top_bound = safe.top_px
    bottom_bound = max(top_bound, canvas_h - safe.bottom_px)
    if corner == "top_left":
        x, y = left_bound, top_bound
    elif corner == "top_right":
        x, y = right_bound - pip_w, top_bound
    elif corner == "bottom_left":
        x, y = left_bound, bottom_bound - pip_h
    else:
        x, y = right_bound - pip_w, bottom_bound - pip_h
    x = max(0, min(canvas_w - pip_w, x))
    y = max(0, min(canvas_h - pip_h, y))
    return {
        "frame_offset": 0,
        "x": int(x),
        "y": int(y),
        "width": int(pip_w),
        "height": int(pip_h),
        "opacity": 1.0,
        "rotation": 0.0,
    }


def build_narrator_pip_entry(
    source_path: str | Path,
    start_sec: float,
    end_sec: float,
    face_box: Any,
    corner: str,
    profile: KdenliveProfile,
) -> AssetEntry:
    """Build a PiP narrator ``AssetEntry`` (V3, qtblend) for a face box."""
    if end_sec <= start_sec or start_sec < 0:
        raise ValueError("invalid_pip_bounds")
    normalized_corner = _normalize_corner(corner)
    source_w, source_h = _source_dimensions(source_path, profile)
    cx, cy, bw, bh = _normalize_face_box(
        face_box,
        source_width=source_w,
        source_height=source_h,
    )
    raw_anchor = face_anchor_from_box(cx, cy, bw, bh)
    anchor = stabilize_face_anchors([raw_anchor], raw_anchor)[0]
    rect = _pip_rect(profile=profile, corner=normalized_corner)
    crop = _pip_crop_spec_for_anchor(
        source_w,
        source_h,
        anchor,
        float(rect["width"]) / max(1.0, float(rect["height"])),
    )
    duration_frames = max(
        1,
        _frame_at(end_sec, profile) - _frame_at(start_sec, profile),
    )
    timing = {
        "duration_ms": max(0, int(round((end_sec - start_sec) * 1000.0))),
        "peak_frame_ms": 0,
        "aspect": aspect_preset_for_profile(profile),
        "has_alpha": False,
        "content_hash": "",
    }
    return AssetEntry(
        asset_id="narrator_pip",
        stage="broll",
        kind="video",
        path=str(source_path),
        start_sec=float(start_sec),
        end_sec=float(end_sec),
        duration_sec=float(end_sec - start_sec),
        z_hint=15,
        has_alpha=False,
        provider="vf-core",
        license="local_curated",
        approved=True,
        screen_zone="",
        meta={
            "narrator_pip": True,
            "pip": True,
            "pip_corner": normalized_corner,
            "allow_broll_overlap": True,
            "source_in_frame": 0,
            "asset_duration_frames": duration_frames,
            "width": source_w,
            "height": source_h,
            "fps_num": profile.fps_num,
            "fps_den": profile.fps_den,
            "face_box": [
                anchor.cx_norm,
                anchor.cy_norm,
                anchor.box_w_norm,
                anchor.box_h_norm,
            ],
            "crop": crop.model_dump(mode="json"),
            "transform_keyframes": [rect],
            "timing": timing,
        },
    )


def build_narrator_pip_track(
    source_path: str | Path,
    start_sec: float,
    end_sec: float,
    face_box: Any,
    corner: str,
    profile: KdenliveProfile,
) -> KdenliveTrackSpec:
    """Return a ready-to-use ``V3`` track with the narrator PiP clip."""
    entry = build_narrator_pip_entry(
        source_path,
        start_sec,
        end_sec,
        face_box,
        corner,
        profile,
    )
    start_frame = _frame_at(start_sec, profile)
    end_frame = max(start_frame + 1, _frame_at(end_sec, profile))
    meta = entry.meta
    clip = KdenliveClipItem(
        asset_id="narrator_pip",
        timeline_in_frame=start_frame,
        source_in_frame=0,
        duration_frames=end_frame - start_frame,
        av_group_key=f"narrator_pip_{start_frame}",
        crop=KdenliveCropSpec.model_validate(meta.get("crop") or {}),
        transform_keyframes=[
            KdenliveTransformKeyframe.model_validate(item)
            for item in (meta.get("transform_keyframes") or [])
        ],
    )
    return KdenliveTrackSpec(
        name="V3",
        kind="video",
        clips=[clip],
    )


__all__ = [
    "aspect_preset_for_profile",
    "attach_auxiliary_inputs",
    "build_multi_source_timeline",
    "build_narrator_pip_entry",
    "build_narrator_pip_track",
    "choose_safe_pip_corner",
    "consolidate_auxiliary_inputs",
    "map_edited_window_to_source_clips",
    "merge_media_inputs",
]
