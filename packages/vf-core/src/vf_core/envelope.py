"""Cumulative Kdenlive envelope compiler for staged assets."""

from __future__ import annotations

import math
import os
import re
import warnings
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import (
    AspectPreset,
    AssetEntry,
    JobState,
    KdenliveGuide,
    SafeAreaSpec,
    StageManifest,
    read_json_model,
    safe_area_for,
    write_json_atomic,
)
from .face_framing import (
    FaceAnchor,
    compute_cover_crop_box,
    face_anchor_from_box,
    is_plausible_face_anchor,
    stabilize_face_anchors,
)
from .ffmpeg import CoreMediaError, probe_media
from .kdenlive import (
    MIN_CAMERA_FX_CLIP_SEC,
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCornersSpec,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    KdenliveVolumeKeyframe,
    compile_kdenlive_project,
)
from .timeline_occupancy import subtract_windows
from .workspace import extract_chapters_from_job


class BaseTimeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    source_video: str = Field(min_length=1)
    edited_duration_sec: float = Field(ge=0.0)
    profile: KdenliveProfile
    assets: list[KdenliveAsset] = Field(default_factory=list)
    tracks: list[KdenliveTrackSpec] = Field(default_factory=list)
    aspect_preset: AspectPreset = "landscape_16_9"
    safe_area: SafeAreaSpec | None = None
    input_roles: list[str] = Field(default_factory=list)
    multi_source: bool = False
    multi_source_mode: Literal[
        "",
        "single_video",
        "multi_source_single_project",
    ] = ""


def base_timeline_from_video(video_path: Path) -> BaseTimeline:
    """Build a two-track timeline preserving the whole source video."""
    video = Path(video_path).expanduser().resolve()
    probe = probe_media(video)
    if not probe.has_video or probe.total_frames <= 0:
        raise CoreMediaError(
            f"invalid video for base timeline: {video}",
            code="invalid_video",
        )
    duration_frames = probe.total_frames
    profile = KdenliveProfile(
        width=probe.width,
        height=probe.height,
        fps_num=probe.fps_num,
        fps_den=probe.fps_den,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video),
        kind="video",
        duration_frames=duration_frames,
        width=probe.width,
        height=probe.height,
        fps_num=probe.fps_num,
        fps_den=probe.fps_den,
        sample_rate=probe.sample_rate,
        channels=probe.channels or 2,
        video_index=max(0, probe.video_stream_index),
        audio_index=max(0, probe.audio_stream_index),
        bit_rate=probe.bit_rate,
        file_size=probe.file_size,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=duration_frames,
        av_group_key="source",
    )
    audio_clips = [clip] if probe.has_audio else []
    return BaseTimeline(
        source_video=str(video),
        edited_duration_sec=(duration_frames * probe.fps_den / probe.fps_num),
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=audio_clips,
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[clip],
            ),
        ],
    )


def upsert_stage_manifest(
    job_state_path: Path,
    manifest: StageManifest,
    manifest_path: Path,
    *,
    kdenlive_path: Path | None = None,
) -> JobState:
    """Write a stage manifest and merge it into an existing JobState."""
    job_path = Path(job_state_path)
    manifest_file = Path(manifest_path)
    write_json_atomic(manifest_file, manifest)
    job = read_json_model(job_path, JobState)
    completed = list(job.completed_stages)
    if manifest.stage not in completed:
        completed.append(manifest.stage)
    manifests = dict(job.manifests)
    manifests[manifest.stage] = str(manifest_file.resolve())
    update: dict[str, Any] = {
        "completed_stages": completed,
        "manifests": manifests,
    }
    if kdenlive_path is not None:
        update["kdenlive_path"] = str(Path(kdenlive_path).resolve())
    updated = job.model_copy(update=update)
    write_json_atomic(job_path, updated)
    return updated


def _resolve_from_job(job_path: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else job_path.parent / path


def _profile_for_inputs(job: JobState) -> KdenliveProfile:
    for spec in job.inputs:
        candidate = Path(spec.path).expanduser()
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        if not candidate.is_file():
            continue
        try:
            probe = probe_media(candidate)
        except CoreMediaError:
            continue
        if probe.has_video and probe.width > 0 and probe.height > 0:
            return KdenliveProfile(
                width=int(probe.display_width or probe.width),
                height=int(probe.display_height or probe.height),
                fps_num=max(1, int(probe.fps_num or 30)),
                fps_den=max(1, int(probe.fps_den or 1)),
            )
    dimensions = {
        "portrait_9_16": (1080, 1920),
        "square_1_1": (1080, 1080),
        "landscape_16_9": (1920, 1080),
    }
    width, height = dimensions.get(job.aspect_preset, (1920, 1080))
    return KdenliveProfile(
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
    )


def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline:
    if job.base_timeline_path:
        return read_json_model(
            _resolve_from_job(job_path, job.base_timeline_path),
            BaseTimeline,
        )
    if job.inputs:
        from .multi_source import build_multi_source_timeline

        return build_multi_source_timeline(
            list(job.inputs),
            _profile_for_inputs(job),
        )
    source = job.base_video or job.source_video
    return base_timeline_from_video(_resolve_from_job(job_path, source))


def _frame_at(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(seconds * profile.fps_num / profile.fps_den)),
    )


def strip_final_suffix(stem: str) -> str:
    """Remove repeated trailing ``_final`` suffixes from a stem."""
    result = str(stem)
    while result.endswith("_final"):
        result = result[: -len("_final")]
    return result


def canonical_final_kdenlive_path(output_dir: Path, stem: str) -> Path:
    """Single cumulative project path: ``<output_dir>/<stem>_final.kdenlive``."""
    return Path(output_dir) / f"{strip_final_suffix(stem)}_final.kdenlive"


def stage_kdenlive_path(output_dir: Path, stem: str, stage: str) -> Path:
    """Per-stage snapshot path (``_dados/intermediarios/stages/`` when
    the `_dados/` layout exists, else ``<output_dir>/stages/``)."""
    if (Path(output_dir) / "_dados").is_dir():
        return (
            Path(output_dir) / "_dados" / "intermediarios" / "stages" / f"{stem}_{stage}.kdenlive"
        )
    return Path(output_dir) / "stages" / f"{stem}_{stage}.kdenlive"


def _first_video_track(base: BaseTimeline) -> KdenliveTrackSpec | None:
    for track in base.tracks:
        if track.name == "V1" and track.kind == "video":
            return track
    for track in base.tracks:
        if track.kind == "video":
            return track
    return None


def map_edited_window_to_source(
    base: BaseTimeline,
    start_sec: float,
    end_sec: float,
) -> list[dict[str, float]]:
    """Map an edited-timeline window to real source segments on ``V1``.

    Walks the clips of the first video track intersecting
    ``[start_sec, end_sec)`` (frame-accurate via the base profile fps)
    and returns contiguous segments with edited/source bounds, so mode
    ``2b`` consumers (shorts face tracking, motion text-behind) sample
    the *source* video exactly where the edited timeline shows it.
    Returns ``[]`` when nothing intersects (no video track / outside).
    """
    if start_sec < 0:
        raise ValueError("start_sec must be >= 0")
    if end_sec <= start_sec:
        raise ValueError("end_sec must be > start_sec")
    track = _first_video_track(base)
    if track is None:
        return []
    fps = base.profile.fps_num / base.profile.fps_den
    window_start = _frame_at(start_sec, base.profile)
    window_end = _frame_at(end_sec, base.profile)
    segments: list[dict[str, float]] = []
    ordered = sorted(track.clips, key=lambda clip: clip.timeline_in_frame)
    for clip in ordered:
        clip_start = clip.timeline_in_frame
        clip_end = clip_start + clip.duration_frames
        start = max(clip_start, window_start)
        end = min(clip_end, window_end)
        if end <= start:
            continue
        duration_sec = (end - start) / fps
        source_start_sec = (clip.source_in_frame + (start - clip_start)) / fps
        segments.append(
            {
                "edited_start_sec": start / fps,
                "edited_end_sec": end / fps,
                "source_start_sec": source_start_sec,
                "source_end_sec": source_start_sec + duration_sec,
                "duration_sec": duration_sec,
            }
        )
    return segments


def _unique_id(raw: str, used: set[str]) -> str:
    candidate = raw
    index = 2
    while candidate in used:
        candidate = f"{raw}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _entry_frames(
    entry: AssetEntry,
    profile: KdenliveProfile,
) -> tuple[int, int]:
    start = _frame_at(entry.start_sec, profile)
    end = _frame_at(entry.end_sec, profile)
    return start, max(1, end - start)


def _meta_int(meta: dict[str, Any], key: str, default: int = 0) -> int:
    try:
        return int(meta.get(key, default) or default)
    except (TypeError, ValueError):
        return default


def _meta_float(
    meta: dict[str, Any],
    key: str,
    default: float = 0.0,
) -> float:
    raw = meta.get(key, default)
    if isinstance(raw, bool):
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


def _crop_spec(raw: Any) -> KdenliveCropSpec | None:
    if raw is None:
        return None
    if isinstance(raw, KdenliveCropSpec):
        return raw
    return KdenliveCropSpec.model_validate(raw)


def _corners_spec(raw: Any) -> KdenliveCornersSpec | None:
    if raw is None:
        return None
    if isinstance(raw, KdenliveCornersSpec):
        return raw
    return KdenliveCornersSpec.model_validate(raw)


def _bin_key(kind: str, raw_path: str) -> tuple[str, str]:
    resolved = Path(raw_path).expanduser().resolve().as_posix()
    return (kind, resolved)


def _transform_keyframes(
    meta: dict[str, Any],
) -> list[KdenliveTransformKeyframe]:
    raw = meta.get("transform_keyframes") or []
    if not isinstance(raw, list):
        return []
    return [KdenliveTransformKeyframe.model_validate(item) for item in raw]


def _volume_keyframes(
    meta: dict[str, Any],
) -> list[KdenliveVolumeKeyframe]:
    raw = meta.get("volume_keyframes") or []
    if not isinstance(raw, list):
        return []
    return [KdenliveVolumeKeyframe.model_validate(item) for item in raw]


def _asset_from_entry(
    entry: AssetEntry,
    *,
    asset_id: str,
    kind: Literal["video", "audio", "image"],
    duration_frames: int,
    profile: KdenliveProfile,
) -> KdenliveAsset:
    meta = entry.meta
    if kind == "audio":
        video_index = -1
        audio_index = _meta_int(meta, "audio_index", 0)
    elif kind == "image":
        video_index = 0
        audio_index = -1
    else:
        video_index = _meta_int(meta, "video_index", 0)
        audio_index = _meta_int(meta, "audio_index", 1)
    return KdenliveAsset(
        asset_id=asset_id,
        path=entry.path,
        kind=kind,
        duration_frames=max(1, duration_frames),
        width=_meta_int(meta, "width", 0),
        height=_meta_int(meta, "height", 0),
        fps_num=max(1, _meta_int(meta, "fps_num", profile.fps_num)),
        fps_den=max(1, _meta_int(meta, "fps_den", profile.fps_den)),
        sample_rate=max(1, _meta_int(meta, "sample_rate", 48000)),
        channels=max(0, _meta_int(meta, "channels", 2)),
        video_index=video_index,
        audio_index=audio_index,
        bit_rate=_meta_int(meta, "bit_rate", 0),
        file_size=_meta_int(meta, "file_size", 0),
    )


def _clip_from_entry(
    entry: AssetEntry,
    *,
    asset_id: str,
    kind: Literal["video", "audio", "image"],
    profile: KdenliveProfile,
) -> KdenliveClipItem:
    timeline_in, duration = _entry_frames(entry, profile)
    meta = entry.meta
    source_in = max(0, _meta_int(meta, "source_in_frame", 0))
    asset_duration = _meta_int(meta, "asset_duration_frames", 0)
    if asset_duration > 0 and kind in {"audio", "video"}:
        excess = source_in + duration - asset_duration
        if 0 < excess <= 2:
            duration = max(1, asset_duration - source_in)
    if asset_duration > 0:
        source_in = min(source_in, max(0, asset_duration - duration))
    av_group_key = str(meta.get("av_group_key") or entry.asset_id)
    if kind == "audio":
        return KdenliveClipItem(
            asset_id=asset_id,
            timeline_in_frame=timeline_in,
            source_in_frame=source_in,
            duration_frames=duration,
            av_group_key=av_group_key,
            fade_in_frames=max(0, _meta_int(meta, "fade_in_frames", 0)),
            fade_out_frames=max(0, _meta_int(meta, "fade_out_frames", 0)),
            volume_keyframes=_volume_keyframes(meta),
            gain_db=max(
                -60.0,
                min(24.0, _meta_float(meta, "gain_db", 0.0)),
            ),
        )
    crop_spec = _crop_spec(meta.get("crop"))
    # Legitimate split-screen / screen-speaker clips combine an
    # avfilter.crop with an oversized cover transform; never
    # discard transform keyframes based on width alone.
    transform_keyframes = _transform_keyframes(meta)
    return KdenliveClipItem(
        asset_id=asset_id,
        timeline_in_frame=timeline_in,
        source_in_frame=source_in,
        duration_frames=duration,
        av_group_key=av_group_key,
        video_fade_in_frames=max(
            0,
            _meta_int(
                meta,
                "video_fade_in_frames",
                _meta_int(meta, "fade_in_frames", 0),
            ),
        ),
        video_fade_out_frames=max(
            0,
            _meta_int(
                meta,
                "video_fade_out_frames",
                _meta_int(meta, "fade_out_frames", 0),
            ),
        ),
        transform_keyframes=transform_keyframes,
        crop=crop_spec,
        corners=_corners_spec(meta.get("corners")),
    )


def _next_track_number(existing: set[str], prefix: str) -> int:
    numbers = [
        int(name[len(prefix) :])
        for name in existing
        if name.startswith(prefix) and name[len(prefix) :].isdigit()
    ]
    return max(numbers, default=1) + 1


def _next_suffixed_track_name(existing: set[str], base: str) -> str:
    for suffix in "bcdefghijklmnopqrstuvwxyz":
        candidate = f"{base}{suffix}"
        if candidate not in existing:
            return candidate
    index = 2
    while f"{base}b{index}" in existing:
        index += 1
    return f"{base}b{index}"


def _overlaps(
    intervals: list[tuple[int, int]],
    start: int,
    end: int,
) -> bool:
    return any(start < other_end and end > other_start for other_start, other_end in intervals)


def _allocate_tracks(
    entries: list[tuple[str, AssetEntry]],
    *,
    kind: Literal["audio", "video", "image"],
    prefix: str,
    profile: KdenliveProfile,
    used_asset_ids: set[str],
    existing_names: set[str],
    assets_out: list[KdenliveAsset],
    bin_asset_ids: dict[tuple[str, str], str] | None = None,
    preferred_first_name: str | None = None,
    reserved_names: set[str] | None = None,
    overflow_style: Literal["numeric", "suffix"] = "numeric",
) -> list[KdenliveTrackSpec]:
    if bin_asset_ids is None:
        bin_asset_ids = {}
    buckets: list[tuple[KdenliveTrackSpec, list[tuple[int, int]]]] = []
    for stage, entry in sorted(
        entries,
        key=lambda item: (item[1].z_hint, item[1].start_sec, item[0]),
    ):
        entry_kind = _asset_kind(entry) or kind
        bin_key = _bin_key(entry_kind, entry.path)
        known_asset_id = bin_asset_ids.get(bin_key)
        if known_asset_id is not None:
            asset_id = known_asset_id
            reused_asset = True
        else:
            asset_id = _unique_id(
                f"{stage}_{entry.asset_id}",
                used_asset_ids,
            )
            bin_asset_ids[bin_key] = asset_id
            reused_asset = False
        start, duration = _entry_frames(entry, profile)
        end = start + duration
        source_in = max(0, _meta_int(entry.meta, "source_in_frame", 0))
        asset_frames = max(
            source_in + duration,
            _meta_int(entry.meta, "asset_duration_frames", 0),
        )
        clip = _clip_from_entry(
            entry,
            asset_id=asset_id,
            kind=entry_kind,
            profile=profile,
        )
        target: KdenliveTrackSpec | None = None
        for track, intervals in buckets:
            if not _overlaps(intervals, start, end):
                target = track
                intervals.append((start, end))
                break
        if target is None:
            if (
                not buckets
                and preferred_first_name is not None
                and preferred_first_name not in existing_names
            ):
                name = preferred_first_name
            elif overflow_style == "suffix" and preferred_first_name is not None:
                name = _next_suffixed_track_name(existing_names, preferred_first_name)
            else:
                number = _next_track_number(existing_names, prefix)
                name = f"{prefix}{number}"
                while reserved_names and name in reserved_names:
                    number += 1
                    name = f"{prefix}{number}"
            existing_names.add(name)
            target = KdenliveTrackSpec(
                name=name,
                kind="audio" if kind == "audio" else "video",
                clips=[],
            )
            buckets.append((target, [(start, end)]))
        target.clips.append(clip)
        if not reused_asset:
            assets_out.append(
                _asset_from_entry(
                    entry,
                    asset_id=asset_id,
                    kind=entry_kind,
                    duration_frames=asset_frames,
                    profile=profile,
                )
            )
    return [track for track, _ in buckets]


def _asset_kind(entry: AssetEntry) -> Literal["video", "audio", "image"] | None:
    if entry.kind == "video":
        return "video"
    if entry.kind == "image":
        return "image"
    if entry.kind in {"audio", "music", "sfx"}:
        return "audio"
    return None


def _apply_dialogue_wav(
    tracks: list[KdenliveTrackSpec],
    assets: list[KdenliveAsset],
    *,
    wav_path: Path,
    profile: KdenliveProfile,
    used_asset_ids: set[str],
    existing_names: set[str],
    bin_asset_ids: dict[tuple[str, str], str],
) -> None:
    if not wav_path.is_file():
        raise FileNotFoundError("dialogue_wav_missing")
    total_frames = max(
        (clip.timeline_in_frame + clip.duration_frames for track in tracks for clip in track.clips),
        default=0,
    )
    if total_frames <= 0:
        total_frames = max(
            1,
            int(round(profile.fps_num / profile.fps_den)),
        )
    sample_rate = 48000
    channels = 2
    asset_frames = total_frames
    try:
        probe = probe_media(wav_path)
    except CoreMediaError:
        probe = None
    if probe is not None and probe.has_audio:
        sample_rate = max(1, probe.sample_rate or 48000)
        channels = max(0, probe.channels or 2)
        probed_frames = int(round(probe.duration_sec * profile.fps_num / profile.fps_den))
        asset_frames = max(asset_frames, probed_frames)
    bin_key = _bin_key("audio", str(wav_path))
    asset_id = bin_asset_ids.get(bin_key)
    if asset_id is None:
        asset_id = _unique_id("audio_dialogue_wav", used_asset_ids)
        bin_asset_ids[bin_key] = asset_id
        assets.append(
            KdenliveAsset(
                asset_id=asset_id,
                path=str(wav_path.resolve()),
                kind="audio",
                duration_frames=max(1, asset_frames),
                fps_num=profile.fps_num,
                fps_den=profile.fps_den,
                sample_rate=sample_rate,
                channels=channels,
                video_index=-1,
                audio_index=0,
            )
        )
    dialogue_clip = KdenliveClipItem(
        asset_id=asset_id,
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=max(1, total_frames),
        av_group_key="",
    )
    for index, track in enumerate(tracks):
        if track.kind == "audio":
            tracks[index] = track.model_copy(update={"clips": [dialogue_clip], "gain_db": 0.0})
            return
    existing_names.add("A1")
    tracks.insert(
        0,
        KdenliveTrackSpec(
            name="A1",
            kind="audio",
            clips=[dialogue_clip],
        ),
    )


def _validated_keyframe(
    raw: dict[str, Any],
) -> KdenliveTransformKeyframe | None:
    try:
        return KdenliveTransformKeyframe.model_validate(raw)
    except ValidationError:
        return None


def _validated_keyframe_sequence(
    keyframes: Sequence[object],
) -> list[KdenliveTransformKeyframe]:
    by_offset: dict[int, KdenliveTransformKeyframe] = {}
    for raw in keyframes:
        if not isinstance(raw, dict):
            continue
        try:
            offset = int(raw.get("frame_offset", 0))
        except (TypeError, ValueError):
            continue
        candidate = _validated_keyframe(
            {**raw, "frame_offset": max(0, offset)}
        )
        if candidate is not None:
            by_offset[int(candidate.frame_offset)] = candidate
    return [by_offset[offset] for offset in sorted(by_offset)]


def _sample_keyframe_sequence(
    keyframes: Sequence[KdenliveTransformKeyframe],
    offset: int,
) -> KdenliveTransformKeyframe | None:
    if not keyframes:
        return None
    target = int(offset)
    prevailing: KdenliveTransformKeyframe | None = None
    following: KdenliveTransformKeyframe | None = None
    for keyframe in keyframes:
        if int(keyframe.frame_offset) <= target:
            prevailing = keyframe
        else:
            following = keyframe
            break
    if prevailing is None:
        first = keyframes[0]
        return first.model_copy(update={"frame_offset": target})
    if following is None or int(following.frame_offset) <= int(
        prevailing.frame_offset
    ):
        return prevailing.model_copy(update={"frame_offset": target})
    span = float(int(following.frame_offset) - int(prevailing.frame_offset))
    fraction = (float(target) - float(prevailing.frame_offset)) / span
    fraction = min(1.0, max(0.0, fraction))
    return prevailing.model_copy(
        update={
            "frame_offset": target,
            "x": int(
                round(
                    float(prevailing.x)
                    + (float(following.x) - float(prevailing.x)) * fraction
                )
            ),
            "y": int(
                round(
                    float(prevailing.y)
                    + (float(following.y) - float(prevailing.y)) * fraction
                )
            ),
            "width": max(
                1,
                int(
                    round(
                        float(prevailing.width)
                        + (
                            float(following.width)
                            - float(prevailing.width)
                        )
                        * fraction
                    )
                ),
            ),
            "height": max(
                1,
                int(
                    round(
                        float(prevailing.height)
                        + (
                            float(following.height)
                            - float(prevailing.height)
                        )
                        * fraction
                    )
                ),
            ),
            "opacity": float(prevailing.opacity)
            + (float(following.opacity) - float(prevailing.opacity))
            * fraction,
            "rotation": float(prevailing.rotation)
            + (float(following.rotation) - float(prevailing.rotation))
            * fraction,
        }
    )


def _slice_transform_keyframes(
    keyframes: Sequence[KdenliveTransformKeyframe],
    slice_start: int,
    slice_end: int,
) -> list[KdenliveTransformKeyframe]:
    """Exact boundary-interpolated keyframes for ``[slice_start, slice_end)``."""
    if not keyframes or slice_end <= slice_start:
        return []
    ordered = sorted(
        keyframes, key=lambda item: int(item.frame_offset)
    )
    last_offset = slice_end - 1
    start = _sample_keyframe_sequence(ordered, slice_start)
    end = _sample_keyframe_sequence(ordered, last_offset)
    if start is None or end is None:
        return []
    by_offset: dict[int, KdenliveTransformKeyframe] = {
        0: start.model_copy(update={"frame_offset": 0})
    }
    for keyframe in ordered:
        original_offset = int(keyframe.frame_offset)
        if slice_start < original_offset < last_offset:
            by_offset[original_offset - slice_start] = keyframe.model_copy(
                update={"frame_offset": original_offset - slice_start}
            )
    if last_offset > slice_start:
        by_offset[last_offset - slice_start] = end.model_copy(
            update={"frame_offset": last_offset - slice_start}
        )
    return [by_offset[offset] for offset in sorted(by_offset)]


def _neutral_transform_keyframe(
    offset: int,
    profile: KdenliveProfile,
) -> KdenliveTransformKeyframe:
    return KdenliveTransformKeyframe(
        frame_offset=int(offset),
        x=0,
        y=0,
        width=int(profile.width),
        height=int(profile.height),
        opacity=1.0,
        rotation=0.0,
    )


def _is_neutral_transform_keyframe(
    keyframe: KdenliveTransformKeyframe,
    profile: KdenliveProfile,
) -> bool:
    return (
        int(keyframe.x) == 0
        and int(keyframe.y) == 0
        and int(keyframe.width) == int(profile.width)
        and int(keyframe.height) == int(profile.height)
        and abs(float(keyframe.opacity) - 1.0) <= 1e-6
        and abs(float(keyframe.rotation)) <= 1e-6
    )


def _inject_hold_snap_keyframe(
    sliced: list[KdenliveTransformKeyframe],
    validated: Sequence[KdenliveTransformKeyframe],
    *,
    seg_start: int,
    seg_end: int,
    fx_start_frame: int,
    profile: KdenliveProfile,
    force_neutral: bool,
) -> list[KdenliveTransformKeyframe]:
    if not sliced or not validated:
        return sliced
    peak_width = max(int(item.width) for item in validated)
    if peak_width <= int(profile.width):
        return sliced
    hold_candidates = [
        item
        for item in validated
        if int(item.width) == peak_width
        and not _is_neutral_transform_keyframe(item, profile)
    ]
    if not hold_candidates:
        return sliced
    max_local = max(0, (seg_end - seg_start) - 1)
    if force_neutral:
        attack_offset = max(1, int(hold_candidates[0].frame_offset))
        attack_offset = min(attack_offset, max_local)
        if attack_offset <= 0:
            return sliced
        hold_pose = hold_candidates[0].model_copy(
            update={"frame_offset": attack_offset}
        )
        existing = next(
            (
                item
                for item in sliced
                if int(item.frame_offset) == attack_offset
            ),
            None,
        )
        if existing is None:
            updated = [*sliced, hold_pose]
        elif (
            int(existing.width) == peak_width
            and int(existing.height) == int(hold_candidates[0].height)
            and int(existing.x) == int(hold_candidates[0].x)
            and int(existing.y) == int(hold_candidates[0].y)
        ):
            return sliced
        else:
            updated = [
                hold_pose
                if int(item.frame_offset) == attack_offset
                else item
                for item in sliced
            ]
        updated.sort(key=lambda item: int(item.frame_offset))
        return updated
    effect_end_frame = fx_start_frame + int(validated[-1].frame_offset)
    if not (seg_start <= effect_end_frame < seg_end):
        return sliced
    hold_keyframe = hold_candidates[-1]
    hold_global = fx_start_frame + int(hold_keyframe.frame_offset)
    if hold_global < seg_start or hold_global >= seg_end:
        return sliced
    inject_offset = hold_global - seg_start
    if any(
        int(item.frame_offset) == inject_offset for item in sliced
    ):
        return sliced
    hold_pose = hold_keyframe.model_copy(
        update={"frame_offset": inject_offset}
    )
    updated = [*sliced, hold_pose]
    updated.sort(key=lambda item: int(item.frame_offset))
    return updated

def _fx_segment_keyframes(
    fx_start_frame: int,
    keyframes: list[dict[str, Any]],
    seg_start: int,
    seg_end: int,
    *,
    effect: str = "",
    profile: KdenliveProfile | None = None,
    force_neutral: bool = False,
) -> list[KdenliveTransformKeyframe]:
    validated = _validated_keyframe_sequence(keyframes)
    if not validated:
        return []
    sliced = _slice_transform_keyframes(
        validated,
        seg_start - fx_start_frame,
        seg_end - fx_start_frame,
    )
    if not sliced:
        return []
    if profile is not None and force_neutral:
        neutral = _neutral_transform_keyframe(0, profile)
        sliced = [
            neutral,
            *[
                item
                for item in sliced[1:]
                if int(item.frame_offset) > 0
            ],
        ]
    if profile is not None and effect in {"punch_in", "jump_punch_in"}:
        sliced = _inject_hold_snap_keyframe(
            sliced,
            validated,
            seg_start=seg_start,
            seg_end=seg_end,
            fx_start_frame=fx_start_frame,
            profile=profile,
            force_neutral=force_neutral,
        )
    return sliced


def _remap_original_keyframes(
    clip: KdenliveClipItem,
    seg_start: int,
    seg_end: int,
) -> list[KdenliveTransformKeyframe]:
    clip_start = clip.timeline_in_frame
    prevailing: KdenliveTransformKeyframe | None = None
    inside: list[tuple[int, KdenliveTransformKeyframe]] = []
    for keyframe in clip.transform_keyframes:
        global_frame = clip_start + int(keyframe.frame_offset)
        if global_frame <= seg_start:
            prevailing = keyframe
        elif global_frame < seg_end:
            inside.append((global_frame, keyframe))
    remapped: list[KdenliveTransformKeyframe] = []
    if prevailing is not None:
        remapped.append(prevailing.model_copy(update={"frame_offset": 0}))
    for global_frame, keyframe in inside:
        remapped.append(keyframe.model_copy(update={"frame_offset": global_frame - seg_start}))
    return remapped


def _base_rect_at(
    base_keyframes: list[KdenliveTransformKeyframe],
    frame_offset: int,
) -> tuple[float, float, float, float]:
    """Interpolated base rect ``(x, y, width, height)`` at an offset."""
    prevailing: KdenliveTransformKeyframe | None = None
    following: KdenliveTransformKeyframe | None = None
    for keyframe in base_keyframes:
        if keyframe.frame_offset <= frame_offset:
            prevailing = keyframe
        else:
            following = keyframe
            break
    if prevailing is None:
        first = base_keyframes[0]
        return (
            float(first.x),
            float(first.y),
            float(first.width),
            float(first.height),
        )
    if following is None or following.frame_offset <= prevailing.frame_offset:
        return (
            float(prevailing.x),
            float(prevailing.y),
            float(prevailing.width),
            float(prevailing.height),
        )
    span = float(following.frame_offset - prevailing.frame_offset)
    fraction = (float(frame_offset) - float(prevailing.frame_offset)) / span
    fraction = min(1.0, max(0.0, fraction))
    return (
        float(prevailing.x) + (float(following.x) - float(prevailing.x)) * fraction,
        float(prevailing.y) + (float(following.y) - float(prevailing.y)) * fraction,
        float(prevailing.width) + (float(following.width) - float(prevailing.width)) * fraction,
        float(prevailing.height) + (float(following.height) - float(prevailing.height)) * fraction,
    )


def _compose_fx_keyframe(
    fx_keyframe: KdenliveTransformKeyframe,
    base_rect: tuple[float, float, float, float],
    profile: KdenliveProfile,
) -> KdenliveTransformKeyframe:
    """Compose a camera-fx rect over a clip's base cover transform.

    ``scale = fx.width / W`` expands the base rect around the
    centralized face anchor (canvas center x, 0.40 eye-line y),
    then the fx translation is added -- a 1.14x zoom over a
    3413x1920 cover stays centered on the presenter instead of
    collapsing to canvas size or pushing the face off-center.
    Full-canvas base transforms are clamped so every composed
    keyframe still covers the canvas (zero black bars).
    """
    base_x, base_y, base_w, base_h = base_rect
    canvas_w = float(profile.width)
    canvas_h = float(profile.height)
    pivot_x = canvas_w / 2.0
    pivot_y = canvas_h * 0.40
    scale = float(fx_keyframe.width) / canvas_w
    new_w = max(1, int(round(base_w * scale)))
    new_h = max(1, int(round(base_h * scale)))
    new_x = int(
        round(
            pivot_x
            + (base_x - pivot_x) * scale
            + (float(fx_keyframe.x) - (canvas_w - float(fx_keyframe.width)) / 2.0)
        )
    )
    new_y = int(
        round(
            pivot_y
            + (base_y - pivot_y) * scale
            + (float(fx_keyframe.y) - (canvas_h - float(fx_keyframe.height)) / 2.0)
        )
    )
    base_covers_canvas = (
        base_x <= 0.0
        and base_y <= 0.0
        and base_x + base_w >= canvas_w
        and base_y + base_h >= canvas_h
    )
    if base_covers_canvas:
        new_x = max(int(canvas_w) - new_w, min(0, new_x))
        new_y = max(int(canvas_h) - new_h, min(0, new_y))
    return fx_keyframe.model_copy(update={"x": new_x, "y": new_y, "width": new_w, "height": new_h})



def _smooth_orphan_drop_out_keyframes(
    keyframes: list[dict[str, Any]],
    *,
    fx_start: int,
    fx_end: int,
    profile: KdenliveProfile,
) -> list[dict[str, Any]]:
    """Ramp a standalone drop_out from identity to avoid a 1.0 -> 1.14 jump."""
    validated = _validated_keyframe_sequence(keyframes)
    if not validated:
        return keyframes
    first = validated[0]
    if (
        first.x == 0
        and first.y == 0
        and first.width <= profile.width
        and first.height <= profile.height
    ):
        return keyframes
    duration = max(1, fx_end - fx_start)
    if duration <= 2:
        return keyframes
    ramp_frames = min(8, max(1, duration // 8), duration - 1)
    last_offset = duration - 1
    span = max(1, last_offset - ramp_frames)
    original_last = max(1, int(validated[-1].frame_offset))
    identity = first.model_copy(
        update={
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": profile.width,
            "height": profile.height,
        }
    )
    mapped_by_offset: dict[int, KdenliveTransformKeyframe] = {
        0: identity,
    }
    for keyframe in validated:
        mapped = ramp_frames + int(
            round(float(keyframe.frame_offset) * span / original_last)
        )
        mapped = max(1, min(last_offset, mapped))
        mapped_by_offset[mapped] = keyframe.model_copy(
            update={"frame_offset": mapped}
        )
    return [
        keyframe.model_dump(mode="json")
        for _offset, keyframe in sorted(mapped_by_offset.items())
    ]


_CAMERA_FX_FLASH_MIN_GAP_SEC = 2.0


def _bridge_rect_keyframe(
    start: KdenliveTransformKeyframe,
    end: KdenliveTransformKeyframe,
    fraction: float,
) -> KdenliveTransformKeyframe:
    value = min(1.0, max(0.0, float(fraction)))
    return start.model_copy(
        update={
            "frame_offset": 0,
            "x": int(round(float(start.x) + (float(end.x) - float(start.x)) * value)),
            "y": int(round(float(start.y) + (float(end.y) - float(start.y)) * value)),
            "width": max(
                1,
                int(
                    round(
                        float(start.width)
                        + (float(end.width) - float(start.width)) * value
                    )
                ),
            ),
            "height": max(
                1,
                int(
                    round(
                        float(start.height)
                        + (float(end.height) - float(start.height)) * value
                    )
                ),
            ),
            "opacity": float(start.opacity)
            + (float(end.opacity) - float(start.opacity)) * value,
            "rotation": float(start.rotation)
            + (float(end.rotation) - float(start.rotation)) * value,
        }
    )


def _continuity_bridge_keyframes(
    start_rect: KdenliveTransformKeyframe,
    end_rect: KdenliveTransformKeyframe,
    duration_frames: int,
    start_fraction: float,
    end_fraction: float,
) -> list[KdenliveTransformKeyframe]:
    frames = max(1, int(duration_frames))
    if frames <= 1:
        return [_bridge_rect_keyframe(start_rect, end_rect, start_fraction)]
    first = _bridge_rect_keyframe(start_rect, end_rect, start_fraction)
    last = _bridge_rect_keyframe(start_rect, end_rect, end_fraction)
    return [
        first,
        last.model_copy(update={"frame_offset": frames - 1}),
    ]


def _min_camera_fx_clip_frames(profile: KdenliveProfile) -> int:
    """Minimum V1 clip length strictly greater than 0.50 s."""
    fps = profile.fps_num / max(1, profile.fps_den)
    return max(
        1,
        int(math.floor(MIN_CAMERA_FX_CLIP_SEC * fps + 1e-9)) + 1,
    )


def _heal_camera_fx_flash_gaps(
    clips: Sequence[KdenliveClipItem],
    profile: KdenliveProfile,
    *,
    min_gap_sec: float = _CAMERA_FX_FLASH_MIN_GAP_SEC,
) -> list[KdenliveClipItem]:
    """Bridge short V1 runs without qtblend between two transformed clips."""
    fps = profile.fps_num / max(1, profile.fps_den)
    min_gap_frames = max(1, int(round(float(min_gap_sec) * fps)))
    min_fx_clip_frames = _min_camera_fx_clip_frames(profile)
    result = list(clips)
    index = 0
    while index < len(result):
        if result[index].transform_keyframes:
            index += 1
            continue
        run_start = index
        while index < len(result) and not result[index].transform_keyframes:
            index += 1
        run_end = index
        if run_start == 0 or run_end >= len(result):
            continue
        previous = result[run_start - 1]
        following = result[run_end]
        if not previous.transform_keyframes or not following.transform_keyframes:
            continue
        run_clips = result[run_start:run_end]
        run_frames = sum(
            max(1, int(clip.duration_frames)) for clip in run_clips
        )
        previous_end = int(previous.timeline_in_frame) + int(
            previous.duration_frames
        )
        following_start = int(following.timeline_in_frame)
        span_frames = max(0, following_start - previous_end)
        if run_frames >= min_gap_frames and span_frames >= min_gap_frames:
            continue
        start_rect = previous.transform_keyframes[-1]
        end_rect = following.transform_keyframes[0]
        total_frames = max(1, run_frames)
        cumulative = 0
        for offset, clip in enumerate(run_clips, start=run_start):
            clip_frames = max(1, int(clip.duration_frames))
            start_fraction = cumulative / total_frames
            cumulative += clip_frames
            end_fraction = cumulative / total_frames
            if clip_frames < min_fx_clip_frames:
                continue
            keyframes = _continuity_bridge_keyframes(
                start_rect,
                end_rect,
                int(clip.duration_frames),
                start_fraction,
                end_fraction,
            )
            result[offset] = clip.model_copy(
                update={"transform_keyframes": keyframes}
            )
    return result


_CAMERA_FX_FLANKED_MAX_SEC = 2.0


def _close_transform_segment_neutral(
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
) -> KdenliveClipItem:
    """Force the last keyframe of a camera_fx segment to neutral 1.0x."""
    if not clip.transform_keyframes:
        return clip
    keyframes = list(clip.transform_keyframes)
    last = keyframes[-1]
    keyframes[-1] = _neutral_fx_keyframe(
        int(last.frame_offset),
        [],
        profile,
    )
    return clip.model_copy(update={"transform_keyframes": keyframes})


def _strip_flanked_camera_fx_gaps(
    clips: Sequence[KdenliveClipItem],
    profile: KdenliveProfile,
    *,
    max_flanked_sec: float = _CAMERA_FX_FLANKED_MAX_SEC,
) -> list[KdenliveClipItem]:
    """Drop the shorter camera_fx block around an unfilled micro clip.

    A clip without qtblend shorter than ``max_flanked_sec`` flanked by
    transformed clips produces ``camera_fx_flash_gap`` and
    ``camera_fx_micro_gap`` findings. Removing the shorter contiguous
    effect block keeps the micro clip intact and closes the remaining
    block smoothly in neutral.
    """
    fps = profile.fps_num / max(1, profile.fps_den)
    threshold_frames = float(max_flanked_sec) * fps
    result = list(clips)
    for _pass in range(len(result) + 4):
        changed = False
        for index in range(1, len(result) - 1):
            current = result[index]
            if current.transform_keyframes:
                continue
            previous = result[index - 1]
            following = result[index + 1]
            if not (
                previous.transform_keyframes
                and following.transform_keyframes
            ):
                continue
            current_frames = max(1, int(current.duration_frames))
            previous_end = int(previous.timeline_in_frame) + int(
                previous.duration_frames
            )
            span_frames = max(
                0,
                int(following.timeline_in_frame) - previous_end,
            )
            if (
                current_frames >= threshold_frames - 1e-9
                and span_frames >= threshold_frames - 1e-9
            ):
                continue
            left_start = index - 1
            while (
                left_start > 0
                and result[left_start - 1].transform_keyframes
            ):
                left_start -= 1
            right_end = index + 1
            while (
                right_end + 1 < len(result)
                and result[right_end + 1].transform_keyframes
            ):
                right_end += 1
            left_frames = sum(
                max(1, int(item.duration_frames))
                for item in result[left_start:index]
            )
            right_frames = sum(
                max(1, int(item.duration_frames))
                for item in result[index + 1 : right_end + 1]
            )
            if left_frames <= right_frames:
                remove_start, remove_end = left_start, index - 1
                keep_last = right_end
            else:
                remove_start, remove_end = index + 1, right_end
                keep_last = index - 1
            for offset in range(remove_start, remove_end + 1):
                result[offset] = result[offset].model_copy(
                    update={"transform_keyframes": []}
                )
            result[keep_last] = _close_transform_segment_neutral(
                result[keep_last],
                profile,
            )
            changed = True
            break
        if not changed:
            break
    return result


def _is_identity_transform_keyframe(
    keyframe: KdenliveTransformKeyframe,
    profile: KdenliveProfile,
) -> bool:
    return (
        int(keyframe.x) == 0
        and int(keyframe.y) == 0
        and int(keyframe.width) == int(profile.width)
        and int(keyframe.height) == int(profile.height)
        and abs(float(keyframe.rotation)) <= 1e-6
        and abs(float(keyframe.opacity) - 1.0) <= 1e-6
    )


def _is_identity_transform_sequence(
    keyframes: Sequence[KdenliveTransformKeyframe],
    profile: KdenliveProfile,
) -> bool:
    return bool(keyframes) and all(
        _is_identity_transform_keyframe(keyframe, profile)
        for keyframe in keyframes
    )


def _strip_identity_transform_keyframes(
    track: KdenliveTrackSpec,
    profile: KdenliveProfile,
) -> KdenliveTrackSpec:
    changed = False
    clips: list[KdenliveClipItem] = []
    for clip in track.clips:
        if _is_identity_transform_sequence(
            clip.transform_keyframes,
            profile,
        ):
            clips.append(clip.model_copy(update={"transform_keyframes": []}))
            changed = True
        else:
            clips.append(clip)
    return track.model_copy(update={"clips": clips}) if changed else track


def _strip_camera_fx_micro_clips(
    track: KdenliveTrackSpec,
    profile: KdenliveProfile,
) -> KdenliveTrackSpec:
    """Remove qtblend keyframes from V1 clips <= 0.50 s."""
    min_frames = _min_camera_fx_clip_frames(profile)
    changed = False
    clips: list[KdenliveClipItem] = []
    for clip in track.clips:
        if clip.transform_keyframes and clip.duration_frames < min_frames:
            clips.append(clip.model_copy(update={"transform_keyframes": []}))
            changed = True
        else:
            clips.append(clip)
    return track.model_copy(update={"clips": clips}) if changed else track


def _aspect_preset_for_profile(profile: KdenliveProfile) -> AspectPreset:
    if int(profile.width) > int(profile.height):
        return "landscape_16_9"
    if int(profile.height) > int(profile.width):
        return "portrait_9_16"
    return "square_1_1"


_V1_MIN_FX_CLIP_SEC = MIN_CAMERA_FX_CLIP_SEC
_V1_FX_EDGE_SNAP_SEC = 0.50
_V1_MIN_FX_CONTINUOUS_SEC = 1.2


def _adjust_v1_camera_fx_windows(
    windows: Sequence[tuple[Any, ...]],
    clips: Sequence[KdenliveClipItem],
    profile: KdenliveProfile,
) -> list[tuple[Any, ...]]:
    """Snap/trim FX windows against V1 cuts to prevent micro-slivers."""
    ordered = sorted(clips, key=lambda clip: clip.timeline_in_frame)
    if not ordered:
        return list(windows)
    fps = profile.fps_num / max(1, profile.fps_den)
    min_clip_frames = _min_camera_fx_clip_frames(profile)
    snap_frames = max(1, int(round(_V1_FX_EDGE_SNAP_SEC * fps)))
    clipped: list[tuple[Any, ...]] = []
    for raw in windows:
        raw_start, raw_end, keyframes = raw[0], raw[1], raw[2]
        tail = tuple(raw[3:])
        start = int(raw_start)
        end = int(raw_end)
        for _pass in range(4):
            if end <= start:
                break
            changed = False
            for clip in ordered:
                clip_start = int(clip.timeline_in_frame)
                clip_end = clip_start + int(clip.duration_frames)
                if clip_end - clip_start < min_clip_frames:
                    continue
                if (
                    clip_start < start <= clip_start + snap_frames
                    and start < clip_end
                ):
                    start = clip_start
                    changed = True
                if (
                    clip_end - snap_frames <= end < clip_end
                    and end > clip_start
                ):
                    end = clip_end
                    changed = True
            if changed:
                continue
            for clip in ordered:
                clip_start = int(clip.timeline_in_frame)
                clip_end = clip_start + int(clip.duration_frames)
                if clip_end - clip_start < min_clip_frames:
                    continue
                overlap_start = max(start, clip_start)
                overlap_end = min(end, clip_end)
                if overlap_end <= overlap_start:
                    continue
                if overlap_end - overlap_start >= min_clip_frames:
                    continue
                if start >= clip_start and start < clip_end and end > clip_end:
                    start = clip_end
                    changed = True
                    break
                if start < clip_start and clip_start < end <= clip_end:
                    end = clip_start
                    changed = True
                    break
            if not changed:
                break
        if end - start < min_clip_frames:
            continue
        clipped.append((start, end, keyframes, *tail))
    return clipped


def _fx_pose_matches(
    left: KdenliveTransformKeyframe,
    right: KdenliveTransformKeyframe,
) -> bool:
    return (
        int(left.x) == int(right.x)
        and int(left.y) == int(right.y)
        and int(left.width) == int(right.width)
        and int(left.height) == int(right.height)
        and abs(float(left.opacity) - float(right.opacity)) <= 1e-6
        and abs(float(left.rotation) - float(right.rotation)) <= 1e-6
    )


def _neutral_fx_keyframe(
    offset: int,
    base_keyframes: Sequence[KdenliveTransformKeyframe],
    profile: KdenliveProfile,
) -> KdenliveTransformKeyframe:
    if base_keyframes:
        sample = _sample_keyframe_sequence(base_keyframes, int(offset))
        if sample is not None:
            return sample.model_copy(update={"frame_offset": int(offset)})
    return KdenliveTransformKeyframe(
        frame_offset=int(offset),
        x=0,
        y=0,
        width=int(profile.width),
        height=int(profile.height),
        opacity=1.0,
        rotation=0.0,
    )


def _apply_v1_camera_fx(
    v1_track: KdenliveTrackSpec,
    fx_items: Sequence[Any],
    profile: KdenliveProfile,
    *,
    clear_group_key: bool = True,
) -> KdenliveTrackSpec:
    """Split ``V1`` clips at camera-fx boundaries and attach keyframes.

    Items look like ``{"start_sec", "end_sec", "effect", "keyframes"}``
    with keyframe ``frame_offset`` relative to the fx window start.
    Overlapping items after the first are ignored. Total frames and
    ``source_in_frame`` continuity are preserved exactly.
    """
    accepted: list[tuple[int, int, list[dict[str, Any]], str]] = []
    for raw in fx_items:
        if not isinstance(raw, dict):
            continue
        try:
            start_sec = float(raw["start_sec"])
            end_sec = float(raw["end_sec"])
        except (KeyError, TypeError, ValueError):
            continue
        fx_start = _frame_at(start_sec, profile)
        fx_end = _frame_at(end_sec, profile)
        if fx_end <= fx_start:
            continue
        if any(
            fx_start < acc_end and fx_end > acc_start
            for acc_start, acc_end, _kfs, _eff in accepted
        ):
            continue
        raw_keyframes = raw.get("keyframes")
        keyframes = (
            [item for item in raw_keyframes if isinstance(item, dict)]
            if isinstance(raw_keyframes, list)
            else []
        )
        effect = str(raw.get("effect") or "").strip().casefold()
        accepted.append((fx_start, fx_end, keyframes, effect))
    if not accepted:
        return _strip_camera_fx_micro_clips(
            _strip_identity_transform_keyframes(v1_track, profile),
            profile,
        )
    accepted.sort(key=lambda item: item[0])
    fps_value = profile.fps_num / max(1, profile.fps_den)
    min_fx_gap_frames = max(1, int(round(2.0 * fps_value)))
    legacy_pair_gap_frames = int(round(1.2 * fps_value))
    filtered: list[tuple[int, int, list[dict[str, Any]], str]] = []
    for fx_start, fx_end, keyframes, effect in accepted:
        if not filtered:
            filtered.append((fx_start, fx_end, keyframes, effect))
            continue
        previous_start, previous_end, _previous_keyframes, previous_effect = (
            filtered[-1]
        )
        gap_frames = fx_start - previous_end
        paired_drop = (
            previous_effect == "drop_in"
            and effect == "drop_out"
            and fx_start == previous_end
        )
        legacy_zoom_pair = (
            previous_effect == "zoom_in"
            and effect == "zoom_out"
            and gap_frames > legacy_pair_gap_frames
        )
        if (
            gap_frames < min_fx_gap_frames
            and not paired_drop
            and not legacy_zoom_pair
        ):
            continue
        filtered.append((fx_start, fx_end, keyframes, effect))
    accepted = filtered
    accepted_windows: list[tuple[int, int, list[dict[str, Any]], str]] = []
    for index, (fx_start, fx_end, keyframes, effect) in enumerate(accepted):
        effective_keyframes = keyframes
        preceded_by_drop_in = (
            index > 0
            and accepted[index - 1][3] == "drop_in"
            and accepted[index - 1][1] == fx_start
        )
        if effect == "drop_out" and not preceded_by_drop_in:
            effective_keyframes = _smooth_orphan_drop_out_keyframes(
                keyframes,
                fx_start=fx_start,
                fx_end=fx_end,
                profile=profile,
            )
        accepted_windows.append((fx_start, fx_end, effective_keyframes, effect))

    adjusted_windows = _adjust_v1_camera_fx_windows(
        accepted_windows,
        v1_track.clips,
        profile,
    )
    accepted_windows = []
    min_continuous_frames = max(
        1,
        int(round(_V1_MIN_FX_CONTINUOUS_SEC * fps_value)),
    )
    for raw in adjusted_windows:
        fx_start, fx_end, kfs = int(raw[0]), int(raw[1]), raw[2]
        effect = str(raw[3]) if len(raw) > 3 else ""
        if fx_end - fx_start < max(
            min_continuous_frames,
            _min_camera_fx_clip_frames(profile),
        ):
            continue
        accepted_windows.append((fx_start, fx_end, kfs, effect))
    min_sliver_frames = _min_camera_fx_clip_frames(profile)
    applied_window_ids: set[int] = set()
    new_clips: list[KdenliveClipItem] = []
    applied_window_segments: dict[
        int,
        list[tuple[int, KdenliveTransformKeyframe]],
    ] = {}
    ordered = sorted(v1_track.clips, key=lambda clip: clip.timeline_in_frame)
    for clip in ordered:
        clip_start = clip.timeline_in_frame
        clip_end = clip_start + clip.duration_frames
        if clip.duration_frames < min_sliver_frames:
            if clip.transform_keyframes:
                new_clips.append(
                    clip.model_copy(update={"transform_keyframes": []})
                )
            else:
                new_clips.append(clip)
            continue
        clip_windows: list[
            tuple[int, int, int, int, list[dict[str, Any]], str]
        ] = []
        for window_index, (fx_start, fx_end, kfs, effect) in enumerate(
            accepted_windows
        ):
            if fx_end <= clip_start or fx_start >= clip_end:
                continue
            adj_start = fx_start
            adj_end = fx_end
            if (
                0 < adj_start - clip_start < min_sliver_frames
            ):
                adj_start = clip_start
            if (
                0 < clip_end - adj_end < min_sliver_frames
            ):
                adj_end = clip_end
            if adj_end <= adj_start:
                continue
            if adj_end - adj_start < min_continuous_frames:
                continue
            clip_windows.append(
                (adj_start, adj_end, fx_start, window_index, kfs, effect)
            )
        boundaries = {clip_start, clip_end}
        for adj_start, adj_end, _orig, _window_index, _kfs, _eff in clip_windows:
            for boundary in (adj_start, adj_end):
                if clip_start < boundary < clip_end:
                    boundaries.add(boundary)
        ordered_bounds = sorted(boundaries)
        if len(ordered_bounds) > 2 and any(
            right - left < min_sliver_frames
            for left, right in zip(
                ordered_bounds,
                ordered_bounds[1:],
                strict=False,
            )
        ):
            new_clips.append(clip)
            continue
        for seg_start, seg_end in zip(ordered_bounds, ordered_bounds[1:], strict=False):
            if seg_end <= seg_start:
                continue
            fx = next(
                (
                    item
                    for item in clip_windows
                    if item[0] <= seg_start and seg_end <= item[1]
                ),
                None,
            )
            update: dict[str, Any] = {
                "timeline_in_frame": seg_start,
                "source_in_frame": (clip.source_in_frame + (seg_start - clip_start)),
                "duration_frames": seg_end - seg_start,
            }
            if clear_group_key:
                update["av_group_key"] = ""
            fx_applied = False
            neutral_keyframe: KdenliveTransformKeyframe | None = None
            if fx is not None and fx[4]:
                first_appearance = fx[3] not in applied_window_ids
                fx_keyframes = _fx_segment_keyframes(
                    fx[2],
                    fx[4],
                    seg_start,
                    seg_end,
                    effect=fx[5] if len(fx) > 5 else "",
                    profile=profile,
                    force_neutral=(
                        first_appearance or seg_start > fx[2]
                    ),
                )
                base_keyframes = (
                    _remap_original_keyframes(clip, seg_start, seg_end)
                    if clip.transform_keyframes
                    else []
                )
                if fx_keyframes and base_keyframes:
                    fx_keyframes = [
                        _compose_fx_keyframe(
                            fx_keyframe,
                            _base_rect_at(
                                base_keyframes,
                                fx_keyframe.frame_offset,
                            ),
                            profile,
                        )
                        for fx_keyframe in fx_keyframes
                    ]
                leading_identity_sliver = bool(
                    fx_keyframes
                    and seg_start == fx[2]
                    and clip_start == fx[2]
                    and (seg_end - seg_start) < min_sliver_frames
                    and fx_keyframes[0].x == 0
                    and fx_keyframes[0].y == 0
                    and fx_keyframes[0].width == profile.width
                    and fx_keyframes[0].height == profile.height
                )
                if (
                    fx_keyframes
                    and not leading_identity_sliver
                    and not _is_identity_transform_sequence(
                        fx_keyframes,
                        profile,
                    )
                ):
                    update["transform_keyframes"] = fx_keyframes
                    fx_applied = True
                    applied_window_ids.add(fx[3])
                    neutral_keyframe = _neutral_fx_keyframe(
                        (seg_end - seg_start) - 1,
                        base_keyframes,
                        profile,
                    )
            if not fx_applied and clip.transform_keyframes:
                remapped = _remap_original_keyframes(
                    clip,
                    seg_start,
                    seg_end,
                )
                if not _is_identity_transform_sequence(remapped, profile):
                    update["transform_keyframes"] = remapped
            new_index = len(new_clips)
            new_clips.append(clip.model_copy(update=update))
            if (
                fx_applied
                and neutral_keyframe is not None
                and fx is not None
            ):
                applied_window_segments.setdefault(
                    fx[3],
                    [],
                ).append((new_index, neutral_keyframe))
    for window_index, window_segments in sorted(
        applied_window_segments.items()
    ):
        if not window_segments:
            continue
        last_clip_index, neutral_keyframe = window_segments[-1]
        if not 0 <= last_clip_index < len(new_clips):
            continue
        last_clip = new_clips[last_clip_index]
        keyframes = list(last_clip.transform_keyframes)
        if not keyframes:
            continue
        last_keyframe = keyframes[-1]
        if _fx_pose_matches(last_keyframe, neutral_keyframe):
            continue
        next_segments = applied_window_segments.get(window_index + 1)
        if next_segments:
            next_clip_index, _next_neutral = next_segments[0]
            if 0 <= next_clip_index < len(new_clips):
                next_clip = new_clips[next_clip_index]
                next_keyframes = list(next_clip.transform_keyframes)
                current_end = (
                    last_clip.timeline_in_frame
                    + last_clip.duration_frames
                )
                if (
                    next_clip.timeline_in_frame == current_end
                    and next_keyframes
                    and _fx_pose_matches(
                        last_keyframe,
                        next_keyframes[0],
                    )
                ):
                    continue
        last_offset = int(last_keyframe.frame_offset)
        keyframes[-1] = neutral_keyframe.model_copy(
            update={"frame_offset": last_offset}
        )
        new_clips[last_clip_index] = last_clip.model_copy(
            update={"transform_keyframes": keyframes}
        )
    healed = _heal_camera_fx_flash_gaps(new_clips, profile)
    stripped = _strip_camera_fx_micro_clips(
        _strip_identity_transform_keyframes(
            v1_track.model_copy(update={"clips": healed}),
            profile,
        ),
        profile,
    )
    resolved = _strip_flanked_camera_fx_gaps(
        stripped.clips,
        profile,
    )
    return _strip_camera_fx_micro_clips(
        _strip_identity_transform_keyframes(
            stripped.model_copy(update={"clips": resolved}),
            profile,
        ),
        profile,
    )


def _video_z_band(z_hint: int) -> str:
    """Logical video band for a ``z_hint`` (see envelope contract)."""
    if z_hint <= 0:
        return "source"
    if z_hint <= 14:
        return "V2"
    if z_hint <= 25:
        return "V3"
    return "V4"


def _is_semantic_pip_entry(entry: AssetEntry) -> bool:
    meta = entry.meta if isinstance(entry.meta, dict) else {}
    role = str(meta.get("role") or "").strip().casefold()
    if role in {"narrator_pip", "face_pip"}:
        return True
    if meta.get("narrator_pip") or meta.get("pip"):
        return True
    kind = str(meta.get("kind") or "").strip().casefold()
    if kind in {"narrator_pip", "face_pip"}:
        return True
    asset_id = str(entry.asset_id or "").casefold()
    filename = (
        str(entry.path or "")
        .replace("\\", "/")
        .rsplit("/", 1)[-1]
        .casefold()
    )
    return (
        "pip" in asset_id
        or "facepip" in filename
        or "_pip" in filename
    )


def _semantic_video_band(entry: AssetEntry) -> str:
    if _is_semantic_pip_entry(entry):
        return "V4"
    z_hint = int(entry.z_hint)
    stage = str(entry.stage or "").strip().casefold()
    if z_hint >= 30:
        return "V4"
    if stage == "motion":
        return "V3"
    if stage == "broll":
        return "V2"
    if 15 <= z_hint <= 25:
        return "V3"
    if z_hint <= 14:
        return "V2"
    return "V3"


def _broll_guide_comment(provider: str, query: str) -> str:
    """B-roll guide text <= 60 chars, word-boundary, quotes closed."""
    if not query:
        return f"B-roll [{provider}]"
    prefix = f'B-roll [{provider}] "'
    budget = max(1, 60 - len(prefix) - 1)
    text = query.strip()
    if len(text) > budget:
        cut = text[:budget]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        text = cut.rstrip()
    return f'{prefix}{text}"'


def _envelope_guides(
    video_entries: Sequence[tuple[str, AssetEntry]],
    camera_fx_items: Sequence[Any],
    profile: KdenliveProfile,
    *,
    max_guides: int | None = None,
) -> list[KdenliveGuide]:
    """Native guides from manifests, prioritizing motion without truncation."""
    typed: list[tuple[int, int, str]] = []
    typed.append((0, 0, "00:00 Início"))
    broll_guide_frames: list[int] = []
    for stage, entry in video_entries:
        if not entry.approved:
            continue
        pos = _frame_at(float(entry.start_sec), profile)
        if stage == "broll":
            meta = entry.meta if isinstance(entry.meta, dict) else {}
            if (
                _is_pip_v3_entry(entry)
                or bool(meta.get("narrator_pip"))
                or bool(meta.get("pip"))
                or str(meta.get("kind") or "") == "narrator_pip"
            ):
                continue
            provider = str(meta.get("provider") or entry.provider or "local")
            if provider.casefold() in {"vf-core", "vf_core"}:
                continue
            if any(abs(pos - existing) <= 2 for existing in broll_guide_frames):
                continue
            broll_guide_frames.append(pos)
            query = str(
                meta.get("query") or meta.get("search_query") or meta.get("anchor_word") or ""
            ).strip()
            comment = _broll_guide_comment(provider, query)
            typed.append((pos, 1, comment))
        elif stage == "motion":
            typed.append((pos, 2, f"Motion {entry.asset_id}"))
    for raw in camera_fx_items:
        if not isinstance(raw, dict):
            continue
        try:
            start_sec = float(raw.get("start_sec") or 0.0)
        except (TypeError, ValueError):
            continue
        effect = str(raw.get("effect") or "fx")
        typed.append((_frame_at(start_sec, profile), 3, f"camera_fx {effect}"))
    priority = {0: 0, 2: 1, 3: 2, 1: 3}
    ordered = sorted(typed, key=lambda item: (priority[item[1]], item[0]))
    kept = ordered if max_guides is None else ordered[:max_guides]
    guides = [
        KdenliveGuide(pos=pos, comment=comment, type=guide_type)
        for pos, guide_type, comment in kept
    ]
    return sorted(guides, key=lambda guide: guide.pos)


_READABLE_TRACK_NAMES = {
    "A1": "A1 Voz",
    "A2": "A2 SFX",
    "A3": "A3 Música",
    "V1": "V1 Principal",
    "V2": "V2 B-Roll",
    "V3": "V3 Motion",
    "V4": "V4 PiP",
}
_READABLE_VIDEO_SUFFIX_LABELS = {
    "V2": "B-Roll",
    "V3": "Motion",
    "V4": "PiP",
}


def _readable_track_name(name: str) -> str:
    cleaned = str(name or "")
    mapped = _READABLE_TRACK_NAMES.get(cleaned)
    if mapped is not None:
        return mapped
    if len(cleaned) >= 3 and cleaned[0] == "V" and cleaned[1] in "234":
        base = cleaned[:2]
        return f"{cleaned} {_READABLE_VIDEO_SUFFIX_LABELS[base]}"
    return cleaned


def _timestamp_seconds(stamp: str) -> float | None:
    parts = str(stamp or "").strip().split(":")
    if len(parts) not in {2, 3}:
        return None
    total = 0.0
    try:
        for part in parts:
            total = total * 60.0 + float(part)
    except ValueError:
        return None
    if not math.isfinite(total) or total < 0:
        return None
    return total


def _chapter_guides(
    job_state_path: Path,
    profile: KdenliveProfile,
    existing: Sequence[KdenliveGuide],
) -> list[KdenliveGuide]:
    """Chapter guides synchronized 1:1 with ``YOUTUBE_UPLOAD.md``."""
    seen = {(guide.pos, guide.comment) for guide in existing}
    guides: list[KdenliveGuide] = []
    for stamp, title in extract_chapters_from_job(job_state_path):
        seconds = _timestamp_seconds(stamp)
        if seconds is None:
            continue
        pos = _frame_at(seconds, profile)
        comment = f"{stamp} {title}".strip()
        key = (pos, comment)
        if key in seen:
            continue
        seen.add(key)
        guides.append(KdenliveGuide(pos=pos, comment=comment, type=0))
    return guides


def _subtract_v2_windows(
    camera_fx_items: list[dict[str, Any]],
    v2_windows_sec: Sequence[tuple[float, float]],
    profile: KdenliveProfile,
) -> list[dict[str, Any]]:
    """Split camera-fx items around V2 (B-roll) windows (frame-exact).

    Keyframe offsets are rebased per surviving sub-window so no
    `camera_fx` ever lands under B-roll regardless of stage order.
    """
    fps = profile.fps_num / max(1, profile.fps_den)
    windows = [
        (_frame_at(start, profile), _frame_at(end, profile)) for start, end in v2_windows_sec
    ]
    result: list[dict[str, Any]] = []
    for item in camera_fx_items:
        try:
            start_frame = _frame_at(float(item["start_sec"]), profile)
            end_frame = _frame_at(float(item["end_sec"]), profile)
        except (KeyError, TypeError, ValueError):
            continue
        if end_frame <= start_frame:
            continue
        segments = [(start_frame, end_frame)]
        for win_start, win_end in windows:
            remaining: list[tuple[int, int]] = []
            for seg_start, seg_end in segments:
                if win_end <= seg_start or win_start >= seg_end:
                    remaining.append((seg_start, seg_end))
                    continue
                if win_start > seg_start:
                    remaining.append((seg_start, win_start))
                if win_end < seg_end:
                    remaining.append((win_end, seg_end))
            segments = remaining
            if not segments:
                break
        raw_keyframes = item.get("keyframes")
        keyframes = (
            [kf for kf in raw_keyframes if isinstance(kf, dict)]
            if isinstance(raw_keyframes, list)
            else []
        )
        validated_keyframes = _validated_keyframe_sequence(keyframes)
        effect = str(item.get("effect") or "").strip().casefold()
        min_continuous_frames = max(
            1,
            int(math.ceil(_V1_MIN_FX_CONTINUOUS_SEC * fps - 1e-9)),
        )
        for seg_start, seg_end in segments:
            if seg_end - seg_start < min_continuous_frames:
                continue
            sliced_keyframes = _slice_transform_keyframes(
                validated_keyframes,
                seg_start - start_frame,
                seg_end - start_frame,
            )
            if not sliced_keyframes:
                continue
            force_neutral = seg_start > start_frame
            if force_neutral or not _is_neutral_transform_keyframe(
                sliced_keyframes[0],
                profile,
            ):
                sliced_keyframes[0] = _neutral_transform_keyframe(0, profile)
            if effect in {"punch_in", "jump_punch_in"}:
                sliced_keyframes = _inject_hold_snap_keyframe(
                    sliced_keyframes,
                    validated_keyframes,
                    seg_start=seg_start,
                    seg_end=seg_end,
                    fx_start_frame=start_frame,
                    profile=profile,
                    force_neutral=force_neutral,
                )
            rebased = [
                keyframe.model_dump(mode="json")
                for keyframe in sliced_keyframes
            ]
            result.append(
                {
                    **item,
                    "start_sec": seg_start / fps,
                    "end_sec": seg_end / fps,
                    "keyframes": rebased,
                }
            )
    return result


def _close_hide_v1_gaps(
    video_entries: list[tuple[str, AssetEntry]],
    *,
    hide_v1: bool,
    profile: KdenliveProfile,
) -> list[tuple[str, AssetEntry]]:
    """Close ``<= 0.25 s`` gaps between consecutive V2 B-rolls.

    With ``hide_v1`` there is no presenter underneath, so any
    gap renders as a black flash; extending the previous clip
    (bounded by its available source) and shifting the next
    clip earlier keeps V2 frame-contiguous (zero ``<blank>``).
    """
    if not hide_v1:
        return video_entries
    fps = profile.fps_num / max(1, profile.fps_den)
    result = list(video_entries)
    v2_ordered = sorted(
        (
            (index, entry)
            for index, (_stage, entry) in enumerate(result)
            if _semantic_video_band(entry) == "V2"
        ),
        key=lambda item: (item[1].start_sec, item[0]),
    )
    for (prev_index, _prev), (curr_index, _curr) in zip(v2_ordered, v2_ordered[1:], strict=False):
        prev_stage, prev = result[prev_index]
        curr_stage, curr = result[curr_index]
        gap = curr.start_sec - prev.end_sec
        if gap <= 0 or gap > 0.25:
            continue
        prev_meta = dict(prev.meta or {})
        asset_duration = _meta_int(prev_meta, "asset_duration_frames", 0)
        source_in = _meta_int(prev_meta, "source_in_frame", 0)
        if asset_duration > 0:
            available_end = prev.start_sec + max(0, asset_duration - source_in) / fps
            new_end = min(curr.start_sec, available_end)
        else:
            new_end = curr.start_sec
        if new_end > prev.end_sec:
            prev = prev.model_copy(
                update={
                    "end_sec": round(float(new_end), 6),
                    "duration_sec": round(float(new_end) - float(prev.start_sec), 6),
                }
            )
            result[prev_index] = (prev_stage, prev)
        remaining = curr.start_sec - new_end
        if remaining > 0:
            curr_meta = dict(curr.meta or {})
            curr_source_in = _meta_int(curr_meta, "source_in_frame", 0)
            shift_frames = int(round(remaining * fps))
            if curr_source_in >= shift_frames:
                curr_meta["source_in_frame"] = curr_source_in - shift_frames
                curr = curr.model_copy(
                    update={
                        "start_sec": round(float(new_end), 6),
                        "duration_sec": round(float(curr.end_sec) - float(new_end), 6),
                        "meta": curr_meta,
                    }
                )
                result[curr_index] = (curr_stage, curr)
    return result


def _strip_glued_v2_fades(
    video_entries: list[tuple[str, AssetEntry]],
    *,
    hide_v1: bool = False,
) -> list[tuple[str, AssetEntry]]:
    """Drop black fades at glued B-roll seams on ``V2``.

    Consecutive V2 entries whose gap is ``<= 0.10 s`` (or entries
    with ``meta["transition"] == "cut"``) must not fade to/from
    black at the seam — otherwise back-to-back B-rolls flash
    black. Outer fades (first entry in, last entry out) and fades
    across real V1-visible gaps are preserved.
    """
    strip_in: set[int] = set()
    strip_out: set[int] = set()
    v2_ordered = sorted(
        (
            (index, entry)
            for index, (_stage, entry) in enumerate(video_entries)
            if _semantic_video_band(entry) == "V2"
        ),
        key=lambda item: (item[1].start_sec, item[0]),
    )
    for (prev_index, prev), (curr_index, curr) in zip(v2_ordered, v2_ordered[1:], strict=False):
        seam_limit = 0.25 if hide_v1 else 0.10
        if abs(curr.start_sec - prev.end_sec) <= seam_limit:
            strip_out.add(prev_index)
            strip_in.add(curr_index)
    result: list[tuple[str, AssetEntry]] = []
    for index, (stage, entry) in enumerate(video_entries):
        is_cut = str((entry.meta or {}).get("transition") or "") == "cut"
        if not (is_cut or index in strip_in or index in strip_out):
            result.append((stage, entry))
            continue
        meta = dict(entry.meta or {})
        if is_cut or index in strip_in:
            meta["video_fade_in_frames"] = 0
            meta["fade_in_frames"] = 0
        if is_cut or index in strip_out:
            meta["video_fade_out_frames"] = 0
            meta["fade_out_frames"] = 0
        result.append((stage, entry.model_copy(update={"meta": meta})))
    return result


def _is_pip_v3_entry(entry: AssetEntry) -> bool:
    return _is_semantic_pip_entry(entry)


def _filter_short_pip_edges(
    video_entries: Sequence[tuple[str, AssetEntry]],
    profile: KdenliveProfile,
    *,
    timeline_duration_sec: float = 0.0,
) -> list[tuple[str, AssetEntry]]:
    """Drop only sub-threshold PiP edges/gaps, keeping internal micro clips.

    Internal V1 sub-segments inside an active PiP window are required to
    avoid ``<blank>`` holes in the V4 PiP track. A contiguous PiP group
    spanning the whole timeline (``pip_mode="always"``) is never trimmed
    at the outer edges either, because doing so would create an uncovered
    frame at the start/end of the sequence.
    """
    entries = list(video_entries)
    fps = profile.fps_num / max(1, profile.fps_den)
    contiguous_tolerance = max(0.02, 1.5 / max(1.0, fps))
    pip_items = sorted(
        (
            (index, entry)
            for index, (_stage, entry) in enumerate(entries)
            if _is_semantic_pip_entry(entry)
        ),
        key=lambda item: (float(item[1].start_sec), item[0]),
    )
    drop_indices: set[int] = set()
    groups: list[list[tuple[int, AssetEntry]]] = []
    for item in pip_items:
        if (
            groups
            and float(item[1].start_sec)
            <= float(groups[-1][-1][1].end_sec) + contiguous_tolerance
        ):
            groups[-1].append(item)
        else:
            groups.append([item])
    for group in groups:
        def _short(entry: AssetEntry) -> bool:
            return (
                float(entry.end_sec) - float(entry.start_sec)
                < _MIN_PIP_CLIP_SEC - 1e-9
            )

        if (
            float(timeline_duration_sec) > 0.0
            and float(group[0][1].start_sec) <= contiguous_tolerance
            and float(group[-1][1].end_sec)
            >= float(timeline_duration_sec) - contiguous_tolerance
        ):
            continue
        start = 0
        end = len(group)
        if len(group) == 1:
            if _short(group[0][1]):
                drop_indices.add(group[0][0])
            continue
        while start < end - 1 and _short(group[start][1]):
            drop_indices.add(group[start][0])
            start += 1
        while end - 1 > start and _short(group[end - 1][1]):
            drop_indices.add(group[end - 1][0])
            end -= 1
    return [
        item for index, item in enumerate(entries) if index not in drop_indices
    ]


_MIN_PIP_CLIP_SEC = 0.25
_PIP_FADE_SEC = 0.183


def _scene_map_for_pip(job: JobState) -> Any:
    from .scene_map import SceneMap, load_scene_map

    try:
        scene_map = load_scene_map(job)
    except (OSError, ValueError, ValidationError):
        scene_map = None
    if scene_map is not None:
        return scene_map
    raw_project = str(job.project_dir or "").strip()
    if not raw_project:
        return None
    candidate = Path(raw_project).expanduser() / "scene_map.json"
    if not candidate.is_file():
        return None
    try:
        return read_json_model(candidate, SceneMap)
    except (OSError, ValueError, ValidationError):
        return None


def _pip_fade_frames(
    profile: KdenliveProfile,
    duration_frames: int,
) -> int:
    fps = profile.fps_num / max(1, profile.fps_den)
    base = max(1, int(round(_PIP_FADE_SEC * fps)))
    if int(duration_frames) <= 2 * base:
        return 0
    return min(base, max(0, int(duration_frames) - 1))


def _even_nearest(value: float) -> int:
    return max(2, int(round(float(value) / 2.0)) * 2)


def _pip_crop_zoom(
    src_w: int,
    src_h: int,
    profile: KdenliveProfile,
) -> float:
    width = max(2, int(src_w))
    height = max(2, int(src_h))
    target_aspect = float(profile.width) / max(1.0, float(profile.height))
    if target_aspect <= 0.0:
        target_aspect = float(width) / max(1.0, float(height))
    base_cover_w = min(float(width), float(height) * target_aspect)
    desired_w = float(min(width, _even_nearest(width * 0.54)))
    if base_cover_w <= 0.0 or desired_w <= 0.0:
        return 1.0
    return max(1.0, base_cover_w / min(desired_w, base_cover_w))


def _speaker_coordinate(
    scene_map: Any,
    attr: str,
    fallback: float,
) -> float:
    if scene_map is None:
        return fallback
    raw = getattr(scene_map, attr, None)
    if raw is None or isinstance(raw, bool):
        return fallback
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(value):
        return fallback
    return min(1.0, max(0.0, value))


def _scene_map_prior_anchor(scene_map: Any) -> FaceAnchor:
    speaker_x = _speaker_coordinate(
        scene_map,
        "dominant_speaker_x",
        0.50,
    )
    speaker_y = _speaker_coordinate(
        scene_map,
        "dominant_speaker_y",
        0.36,
    )
    return FaceAnchor(
        cx_norm=speaker_x,
        cy_norm=speaker_y,
        box_w_norm=0.22,
        box_h_norm=0.30,
        confidence=0.7,
        sample_count=1,
        used_fallback=False,
    )


def _entry_face_anchor(entry: AssetEntry) -> FaceAnchor | None:
    meta = entry.meta if isinstance(entry.meta, dict) else {}
    raw = meta.get("face_box")
    if (
        isinstance(raw, Sequence)
        and not isinstance(raw, (str, bytes))
        and len(raw) == 4
    ):
        try:
            cx, cy, bw, bh = (float(value) for value in raw)
        except (TypeError, ValueError):
            return None
        anchor = face_anchor_from_box(cx, cy, bw, bh)
        return anchor if is_plausible_face_anchor(anchor) else None
    return None


def _pip_face_segment_anchor(
    entry: AssetEntry,
    scene_map: Any,
) -> tuple[FaceAnchor, list[FaceAnchor]]:
    """Return stabilized per-segment anchor + segment anchors for entry."""
    prior = _scene_map_prior_anchor(scene_map)
    segments = getattr(scene_map, "segments", None)
    if not (
        isinstance(segments, Sequence)
        and not isinstance(segments, (str, bytes))
    ):
        return prior, []
    entry_start = float(entry.start_sec)
    entry_end = float(entry.end_sec)
    weighted: list[tuple[float, FaceAnchor, Any]] = []
    for segment in segments:
        if not bool(getattr(segment, "has_face", False)):
            continue
        seg_start = float(getattr(segment, "start_sec", 0.0))
        seg_end = float(getattr(segment, "end_sec", 0.0))
        if entry_end > entry_start:
            overlap = max(
                0.0,
                min(entry_end, seg_end) - max(entry_start, seg_start),
            )
        elif seg_start <= entry_start < seg_end:
            overlap = max(0.0, seg_end - seg_start)
        else:
            overlap = 0.0
        if overlap <= 0.0:
            continue
        cx = float(getattr(segment, "cx", 0.5))
        cy = float(getattr(segment, "cy", 0.5))
        bw = float(getattr(segment, "bw", 0.0) or 0.0)
        bh = float(getattr(segment, "bh", 0.0) or 0.0)
        sample = face_anchor_from_box(
            cx,
            cy,
            bw if bw > 0.0 else 0.22,
            bh if bh > 0.0 else 0.30,
            confidence=min(
                1.0,
                max(0.5, overlap / max(1e-6, seg_end - seg_start)),
            ),
            sample_count=1,
        )
        if is_plausible_face_anchor(sample):
            weighted.append((overlap, sample, segment))
    if not weighted:
        return prior, []
    preferred = [
        item
        for item in weighted
        if not bool(getattr(item[2], "is_screen_recording", False))
        and not bool(getattr(item[2], "in_corner", False))
    ]
    chosen = preferred or weighted
    has_dominant = scene_map is not None and (
        getattr(scene_map, "dominant_speaker_x", None) is not None
        or getattr(scene_map, "dominant_speaker_y", None) is not None
    )
    entry_anchor = _entry_face_anchor(entry)
    effective_prior = (
        prior
        if has_dominant
        else entry_anchor
        if entry_anchor is not None
        else None
    )
    stable = stabilize_face_anchors(
        [sample for _overlap, sample, _segment in chosen],
        effective_prior,
    )
    if not stable:
        return prior, []
    best_index = max(
        range(len(chosen)),
        key=lambda index: chosen[index][0],
    )
    candidate = stable[min(best_index, len(stable) - 1)]
    if is_plausible_face_anchor(candidate):
        return candidate, stable
    return prior, stable


def _pip_anchor_for_entry(entry: AssetEntry, scene_map: Any) -> FaceAnchor:
    prior = _scene_map_prior_anchor(scene_map)
    anchor, stable = _pip_face_segment_anchor(entry, scene_map)
    if stable and is_plausible_face_anchor(anchor):
        return anchor
    has_dominant = scene_map is not None and (
        getattr(scene_map, "dominant_speaker_x", None) is not None
        or getattr(scene_map, "dominant_speaker_y", None) is not None
    )
    if has_dominant:
        return prior
    return _entry_face_anchor(entry) or prior


def _apply_pip_scene_crop(
    entry: AssetEntry,
    scene_map: Any,
    profile: KdenliveProfile,
) -> AssetEntry:
    meta = dict(entry.meta or {})
    src_w = max(2, _meta_int(meta, "width", 0) or profile.width)
    src_h = max(2, _meta_int(meta, "height", 0) or profile.height)
    face_anchor, face_segments = _pip_face_segment_anchor(entry, scene_map)
    anchor = (
        face_anchor
        if face_segments
        else _pip_anchor_for_entry(entry, scene_map)
    )
    zoom = _pip_crop_zoom(src_w, src_h, profile)
    eye_ratio = 0.40 if face_segments else 0.42
    av_x, av_y, crop_w, crop_h = compute_cover_crop_box(
        int(src_w),
        int(src_h),
        int(profile.width),
        int(profile.height),
        anchor,
        target_eye_y_ratio=eye_ratio,
        zoom=zoom,
    )
    meta["crop"] = {
        "left": int(av_x),
        "right": max(0, int(src_w) - int(crop_w) - int(av_x)),
        "top": int(av_y),
        "bottom": max(0, int(src_h) - int(crop_h) - int(av_y)),
    }
    return entry.model_copy(update={"meta": meta})


def _pip_border_accent(job: JobState) -> str:
    try:
        from .profiles import load_channel_profile
        from .themes import load_brand_theme

        channel = str(job.channel_profile or "default").strip() or "default"
        try:
            channel_profile = load_channel_profile(channel)
        except ValueError:
            channel_profile = load_channel_profile("default")
        theme_name = (
            str(getattr(channel_profile, "theme", "") or "default").strip()
            or "default"
        )
        search_from: Path | None = None
        project_dir = str(job.project_dir or "").strip()
        if project_dir:
            candidate = Path(project_dir).expanduser()
            search_from = candidate if candidate.is_dir() else None
        theme = load_brand_theme(theme_name, search_from=search_from)
        accent = str(theme.accent_color or "").strip()
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", accent):
            return accent
    except Exception:  # noqa: BLE001 - theme is decorative fallback
        pass
    return "#38BDF8"


def _filter_properties(element: ET.Element) -> dict[str, str]:
    return {
        str(prop.get("name") or ""): str(prop.text or "")
        for prop in element.findall("property")
    }


def _normalized_pip_resource_key(raw: str, base_dir: Path) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    try:
        return os.path.normcase(str(path.resolve()))
    except OSError:
        return os.path.normcase(str(path))


def _pip_filter_rank(filter_element: ET.Element) -> int:
    props = _filter_properties(filter_element)
    service = str(
        props.get("kdenlive_id") or props.get("mlt_service") or ""
    ).casefold()
    if service == "avfilter.crop":
        return 0
    if service == "avfilter.drawbox":
        return 1
    if service == "fade_from_black":
        return 2
    if service == "fade_to_black":
        return 3
    if service == "qtblend":
        return 5
    return 4


def _apply_v4_pip_drawbox_filters(
    output_path: Path,
    *,
    job: JobState,
    profile: KdenliveProfile,
    baked_border_paths: Sequence[str | Path] = (),
) -> None:
    output = Path(output_path)
    if not output.is_file():
        return
    try:
        root = ET.parse(output).getroot()
    except (ET.ParseError, OSError):
        return
    pip_playlists: set[str] = set()
    for tractor in root.findall("tractor"):
        props = _filter_properties(tractor)
        track_name = props.get("kdenlive:track_name", "")
        if "pip" not in track_name.casefold():
            continue
        for track in tractor.findall("track"):
            playlist_id = str(track.get("producer") or "")
            if playlist_id:
                pip_playlists.add(playlist_id)
    if not pip_playlists:
        return
    base_dir = output.parent
    baked_keys = {
        _normalized_pip_resource_key(str(path), base_dir)
        for path in baked_border_paths
        if str(path or "").strip()
    }
    producer_properties: dict[str, dict[str, str]] = {}
    for element in root.iter():
        if element.tag not in {"chain", "producer"}:
            continue
        element_id = str(element.get("id") or "")
        if element_id:
            producer_properties[element_id] = _filter_properties(element)
    max_filter_id = 0
    for filter_element in root.iter("filter"):
        match = re.fullmatch(
            r"filter(\d+)",
            str(filter_element.get("id") or ""),
        )
        if match is not None:
            max_filter_id = max(max_filter_id, int(match.group(1)))
    accent = _pip_border_accent(job)
    default_crop_w = max(2, int(round(float(profile.width) * 0.54)))
    changed = False
    for playlist in root.findall("playlist"):
        if str(playlist.get("id") or "") not in pip_playlists:
            continue
        for entry in playlist.findall("entry"):
            filters = entry.findall("filter")
            existing = {
                str(
                    _filter_properties(item).get("kdenlive_id")
                    or _filter_properties(item).get("mlt_service")
                    or ""
                )
                for item in filters
            }
            producer_id = str(entry.get("producer") or "")
            chain_props = producer_properties.get(producer_id, {})
            entry_props = _filter_properties(entry)
            resource = str(
                chain_props.get("resource")
                or entry_props.get("resource")
                or ""
            )
            clip_name = str(
                chain_props.get("kdenlive:clipname")
                or entry_props.get("kdenlive:clipname")
                or ""
            )
            baked = bool(
                "_facepip_" in f"{resource} {clip_name}".casefold()
                or (
                    resource
                    and _normalized_pip_resource_key(
                        resource,
                        base_dir,
                    )
                    in baked_keys
                )
            )
            if not baked and "avfilter.drawbox" not in existing:
                crop_w = default_crop_w
                for item in filters:
                    props = _filter_properties(item)
                    if props.get("mlt_service") == "avfilter.crop":
                        try:
                            parsed = int(float(props.get("av.w") or 0))
                        except (TypeError, ValueError):
                            parsed = 0
                        if parsed > 0:
                            crop_w = parsed
                thickness = max(8, int(round(float(crop_w) * 0.012)))
                max_filter_id += 1
                drawbox = ET.Element(
                    "filter",
                    id=f"filter{max_filter_id}",
                )
                for name, value in (
                    ("mlt_service", "avfilter.drawbox"),
                    ("kdenlive_id", "avfilter.drawbox"),
                    ("av.x", 0),
                    ("av.y", 0),
                    ("av.w", "iw"),
                    ("av.h", "ih"),
                    ("av.color", f"{accent}@0.95"),
                    ("av.t", thickness),
                    ("kdenlive:collapsed", 0),
                ):
                    prop = ET.SubElement(drawbox, "property", name=name)
                    prop.text = str(value)
                entry.append(drawbox)
                filters = entry.findall("filter")
                changed = True
            if baked:
                for item in list(filters):
                    props = _filter_properties(item)
                    service = str(
                        props.get("kdenlive_id")
                        or props.get("mlt_service")
                        or ""
                    ).casefold()
                    if service == "avfilter.drawbox":
                        entry.remove(item)
                        changed = True
                filters = entry.findall("filter")
            ranked = sorted(
                enumerate(filters),
                key=lambda pair: (
                    _pip_filter_rank(pair[1]),
                    pair[0],
                ),
            )
            ordered_filters = [item for _index, item in ranked]
            if [id(item) for item in filters] != [
                id(item) for item in ordered_filters
            ]:
                for item in filters:
                    entry.remove(item)
                for item in ordered_filters:
                    entry.append(item)
                changed = True
    if not changed:
        return
    temporary = output.with_name(f".{output.name}.{uuid4().hex}.tmp")
    try:
        ET.ElementTree(root).write(
            temporary,
            encoding="utf-8",
            xml_declaration=True,
        )
        from .kdenlive import validate_kdenlive_file

        validate_kdenlive_file(temporary)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


def _overlaps_interval(
    start_sec: float,
    end_sec: float,
    interval: tuple[float, float],
) -> bool:
    return start_sec < interval[1] and end_sec > interval[0]


def _is_v3_motion_entry(stage: str, entry: AssetEntry) -> bool:
    if not entry.approved or _is_semantic_pip_entry(entry):
        return False
    if str(entry.stage or stage or "").strip().casefold() == "motion":
        return True
    return _semantic_video_band(entry) == "V4"


def _is_face_pip_entry(entry: AssetEntry) -> bool:
    meta = entry.meta if isinstance(entry.meta, dict) else {}
    role = str(meta.get("role") or "").strip().casefold()
    kind = str(meta.get("kind") or "").strip().casefold()
    if role == "face_pip" or kind == "face_pip":
        return True
    filename = (
        str(entry.path or "")
        .replace("\\", "/")
        .rsplit("/", 1)[-1]
        .casefold()
    )
    return "facepip" in filename


def _portrait_face_pip_rect(
    profile: KdenliveProfile,
) -> tuple[int, int, int, int]:
    width = max(1, int(profile.width))
    height = max(1, int(profile.height))
    x = int(round(596.0 * width / 1080.0))
    y = int(round(200.0 * height / 1920.0))
    w = max(2, int(round(324.0 * width / 1080.0)))
    h = max(2, int(round(576.0 * height / 1920.0)))
    return x, y, w, h


def _guard_portrait_face_pip_motion(
    entries: Sequence[tuple[str, AssetEntry]],
    profile: KdenliveProfile,
) -> list[tuple[str, AssetEntry]]:
    if int(profile.height) <= int(profile.width):
        return list(entries)
    face_pip_windows = [
        (float(entry.start_sec), float(entry.end_sec))
        for _stage, entry in entries
        if entry.approved and _is_face_pip_entry(entry)
    ]
    if not face_pip_windows:
        return list(entries)
    _pip_x, pip_y, _pip_w, pip_h = _portrait_face_pip_rect(profile)
    new_y = min(int(profile.height) - 1, pip_y + pip_h + 1)
    new_h = max(1, int(profile.height) - new_y)
    safe_rect = {
        "frame_offset": 0,
        "x": 0,
        "y": int(new_y),
        "width": int(profile.width),
        "height": int(new_h),
        "opacity": 1.0,
        "rotation": 0.0,
    }
    result: list[tuple[str, AssetEntry]] = []
    for stage, entry in entries:
        if not _is_v3_motion_entry(stage, entry):
            result.append((stage, entry))
            continue
        overlaps = any(
            float(entry.start_sec) < pip_end
            and float(entry.end_sec) > pip_start
            for pip_start, pip_end in face_pip_windows
        )
        if not overlaps:
            result.append((stage, entry))
            continue
        meta = dict(entry.meta or {})
        duration_frames = _entry_frames(entry, profile)[1]
        meta["transform_keyframes"] = [
            dict(safe_rect),
            {
                **safe_rect,
                "frame_offset": max(0, int(duration_frames) - 1),
            },
        ]
        result.append((stage, entry.model_copy(update={"meta": meta})))
    return result


_PIP_CORNER_DWELL_SEC = 4.0


def _pip_corner_side(corner: str) -> str:
    return "left" if str(corner).strip().casefold().endswith("left") else "right"


def _subtract_intervals(
    start: float,
    end: float,
    blocked: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    segments = [(float(start), float(end))]
    for block_start, block_end in blocked:
        remaining: list[tuple[float, float]] = []
        for seg_start, seg_end in segments:
            if block_end <= seg_start or block_start >= seg_end:
                remaining.append((seg_start, seg_end))
                continue
            if block_start > seg_start:
                remaining.append((seg_start, min(seg_end, block_start)))
            if block_end < seg_end:
                remaining.append((max(seg_start, block_end), seg_end))
        segments = remaining
        if not segments:
            break
    return [(seg_start, seg_end) for seg_start, seg_end in segments if seg_end > seg_start]


def _pip_piece_at_time(
    pieces: Sequence[dict[str, Any]],
    time_sec: float,
) -> dict[str, Any]:
    chosen = pieces[0]
    for piece in pieces:
        if float(piece["start"]) <= float(time_sec) + 1e-6:
            chosen = piece
        else:
            break
    return chosen


def _intervals_cover_timeline(
    intervals: Sequence[tuple[float, float]],
    duration_sec: float,
    tolerance: float = 0.26,
) -> bool:
    if duration_sec <= 0.0 or not intervals:
        return False
    ordered = sorted(
        (max(0.0, float(start)), min(duration_sec, float(end)))
        for start, end in intervals
        if float(end) > float(start)
    )
    if not ordered or ordered[0][0] > tolerance:
        return False
    cursor = ordered[0][1]
    for start, end in ordered[1:]:
        if start > cursor + tolerance:
            return False
        cursor = max(cursor, end)
    return cursor >= duration_sec - tolerance


def _is_full_broll_pip_chain(
    base: BaseTimeline,
    video_entries: Sequence[tuple[str, AssetEntry]],
) -> bool:
    duration = float(base.edited_duration_sec or 0.0)
    if duration <= 0.0:
        return False
    broll_windows: list[tuple[float, float]] = []
    pip_windows: list[tuple[float, float]] = []
    for stage, entry in video_entries:
        if stage != "broll" or not entry.approved:
            continue
        window = (float(entry.start_sec), float(entry.end_sec))
        if _is_semantic_pip_entry(entry):
            pip_windows.append(window)
            continue
        broll_windows.append(window)
        if isinstance(entry.meta, dict) and entry.meta.get("pip_narrator") is True:
            pip_windows.append(window)
    return _intervals_cover_timeline(
        broll_windows,
        duration,
    ) and _intervals_cover_timeline(pip_windows, duration)


def _synthesize_broll_pip_entries(
    base: BaseTimeline,
    job: JobState,
    video_entries: Sequence[tuple[str, AssetEntry]],
) -> list[tuple[str, AssetEntry]]:
    """Synthesize continuous narrator PiP entries following A-roll cuts.

    Requested B-roll PiP windows are merged across B-roll seams so the
    PiP track is cut only at A-roll transitions, has no internal fades
    or sub-0.25 s micro clips, and honors a minimum corner dwell.
    """
    entries = list(video_entries)
    if job.hide_v1:
        has_requested_pip = any(
            stage == "broll"
            and entry.approved
            and (entry.meta or {}).get("pip_narrator") is True
            for stage, entry in video_entries
        )
        if has_requested_pip:
            warnings.warn(
                "pip_skipped_hide_v1",
                RuntimeWarning,
                stacklevel=2,
            )
        return _guard_portrait_face_pip_motion(entries, base.profile)

    from .multi_source import (
        build_narrator_pip_entry,
        map_edited_window_to_source_clips,
    )

    profile = base.profile
    fps = profile.fps_num / max(1, profile.fps_den)
    base_source = Path(base.source_video).expanduser()
    scene_map = _scene_map_for_pip(job)
    existing_pip_windows = sorted(
        (float(entry.start_sec), float(entry.end_sec))
        for stage, entry in entries
        if stage == "broll" and entry.approved and _is_pip_v3_entry(entry)
    )
    source_cache: dict[str, Path | None] = {}

    def _resolve_pip_source(raw_source_path: str) -> Path | None:
        raw = raw_source_path.strip()
        if not raw:
            return base_source
        if raw in source_cache:
            return source_cache[raw]
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            project_dir = (
                Path(job.project_dir).expanduser()
                if str(job.project_dir or "").strip()
                else Path.cwd()
            )
            candidate = project_dir / candidate
        if not candidate.is_file():
            warnings.warn(
                f"broll_pip_source_invalid: {candidate}",
                RuntimeWarning,
                stacklevel=2,
            )
            source_cache[raw] = None
            return None
        try:
            probe = probe_media(candidate)
        except (CoreMediaError, OSError):
            warnings.warn(
                f"broll_pip_source_invalid: {candidate}",
                RuntimeWarning,
                stacklevel=2,
            )
            source_cache[raw] = None
            return None
        if not probe.has_video:
            warnings.warn(
                f"broll_pip_source_without_video: {candidate}",
                RuntimeWarning,
                stacklevel=2,
            )
            source_cache[raw] = None
            return None
        resolved = candidate.resolve()
        source_cache[raw] = resolved
        return resolved

    chain_tolerance = 0.05
    pieces: list[dict[str, Any]] = []
    for stage, entry in list(video_entries):
        if stage != "broll" or not entry.approved:
            continue
        meta = entry.meta if isinstance(entry.meta, dict) else {}
        if meta.get("pip_narrator") is not True:
            continue
        entry_start = float(entry.start_sec)
        entry_end = float(entry.end_sec)
        if entry_end <= entry_start:
            continue
        source_video = _resolve_pip_source(
            str(meta.get("pip_source_path") or "")
        )
        if source_video is None:
            continue
        corner = str(meta.get("pip_corner") or "bottom_right")
        surviving = _subtract_intervals(
            entry_start,
            entry_end,
            existing_pip_windows,
        )
        for seg_start, seg_end in surviving:
            pieces.append(
                {
                    "start": seg_start,
                    "end": seg_end,
                    "meta": meta,
                    "corner": corner,
                    "source_video": source_video,
                }
            )

    ordered_pieces = sorted(
        pieces,
        key=lambda piece: (float(piece["start"]), float(piece["end"])),
    )
    groups: list[dict[str, Any]] = []
    for piece in ordered_pieces:
        if groups and float(piece["start"]) <= float(groups[-1]["end"]) + chain_tolerance:
            group = groups[-1]
            group["end"] = max(float(group["end"]), float(piece["end"]))
            group["pieces"].append(piece)
        else:
            groups.append(
                {
                    "start": float(piece["start"]),
                    "end": float(piece["end"]),
                    "pieces": [piece],
                }
            )

    active_corner: str | None = None
    last_corner_switch_sec: float | None = None

    def _choose_corner(requested: str, at_sec: float) -> str:
        nonlocal active_corner, last_corner_switch_sec
        if active_corner is None:
            active_corner = requested
            last_corner_switch_sec = at_sec
            return requested
        if requested == active_corner:
            return active_corner
        if (
            last_corner_switch_sec is not None
            and at_sec - last_corner_switch_sec < _PIP_CORNER_DWELL_SEC - 1e-9
        ):
            return active_corner
        active_corner = requested
        last_corner_switch_sec = at_sec
        return requested

    min_frames = max(1, int(math.ceil(_MIN_PIP_CLIP_SEC * fps - 1e-9)))
    for group in groups:
        group_start = max(0.0, float(group["start"]))
        group_end = float(group["end"])
        if group_end <= group_start:
            continue
        raw_segments = map_edited_window_to_source_clips(
            base,
            group_start,
            group_end,
        )
        segments: list[dict[str, int]] = []
        for raw in raw_segments:
            seg_start_f = _frame_at(float(raw["edited_start_sec"]), profile)
            seg_end_f = _frame_at(float(raw["edited_end_sec"]), profile)
            if seg_end_f <= seg_start_f:
                continue
            segments.append(
                {
                    "start_f": seg_start_f,
                    "end_f": seg_end_f,
                    "source_in_frame": int(raw["source_in_frame"]),
                }
            )
        if not segments:
            continue
        while len(segments) > 1:
            micro_index = next(
                (
                    index
                    for index, segment in enumerate(segments)
                    if segment["end_f"] - segment["start_f"] < min_frames
                ),
                None,
            )
            if micro_index is None:
                break
            if micro_index > 0:
                previous = segments[micro_index - 1]
                current = segments[micro_index]
                previous["end_f"] = current["end_f"]
                segments.pop(micro_index)
            else:
                first = segments[0]
                following = segments[1]
                shift = first["end_f"] - first["start_f"]
                following["start_f"] = first["start_f"]
                following["source_in_frame"] = max(
                    0,
                    int(following["source_in_frame"]) - shift,
                )
                segments.pop(0)

        window_pips: list[AssetEntry] = []
        for segment in segments:
            seg_start_sec = round(
                segment["start_f"] * profile.fps_den / profile.fps_num,
                6,
            )
            seg_end_sec = round(
                segment["end_f"] * profile.fps_den / profile.fps_num,
                6,
            )
            if seg_end_sec <= seg_start_sec:
                continue
            piece = _pip_piece_at_time(group["pieces"], seg_start_sec)
            meta = piece["meta"]
            requested_corner = str(piece.get("corner") or "bottom_right")
            segment_corner = _choose_corner(requested_corner, seg_start_sec)
            face_box = meta.get("pip_face_box")
            source_video = piece["source_video"]
            try:
                pip_entry = build_narrator_pip_entry(
                    source_path=source_video,
                    start_sec=seg_start_sec,
                    end_sec=seg_end_sec,
                    face_box=face_box,
                    corner=segment_corner,
                    profile=profile,
                )
            except ValueError:
                continue
            duration_frames = int(segment["end_f"]) - int(segment["start_f"])
            pip_meta = dict(pip_entry.meta or {})
            pip_meta["kind"] = "narrator_pip"
            pip_meta["pip_corner"] = segment_corner
            if meta.get("baked_border") is True:
                pip_meta["baked_border"] = True
            pip_meta["source_in_frame"] = int(segment["source_in_frame"])
            pip_meta["asset_duration_frames"] = int(
                segment["source_in_frame"] + duration_frames
            )
            pip_meta["allow_broll_overlap"] = True
            pip_entry = pip_entry.model_copy(
                update={"z_hint": 20, "meta": pip_meta}
            )
            pip_entry = _apply_pip_scene_crop(
                pip_entry,
                scene_map,
                profile,
            )
            window_pips.append(pip_entry)

        if window_pips:
            first_meta = dict(window_pips[0].meta or {})
            first_frames = _entry_frames(window_pips[0], profile)[1]
            fade_in_frames = _pip_fade_frames(profile, first_frames)
            if fade_in_frames > 0:
                first_meta["video_fade_in_frames"] = fade_in_frames
            window_pips[0] = window_pips[0].model_copy(
                update={"meta": first_meta}
            )
            last_meta = dict(window_pips[-1].meta or {})
            last_frames = _entry_frames(window_pips[-1], profile)[1]
            fade_out_frames = _pip_fade_frames(profile, last_frames)
            if fade_out_frames > 0:
                last_meta["video_fade_out_frames"] = fade_out_frames
            window_pips[-1] = window_pips[-1].model_copy(
                update={"meta": last_meta}
            )
            entries.extend(("broll", pip_entry) for pip_entry in window_pips)

    return _guard_portrait_face_pip_motion(entries, profile)


def _canonical_video_band(
    entry: AssetEntry,
    *,
    canonical: bool,
) -> str:
    _ = canonical
    return _semantic_video_band(entry)


def _is_canonical_envelope(
    job: JobState,
    base: BaseTimeline,
    video_entries: Sequence[tuple[str, AssetEntry]],
) -> bool:
    if bool(getattr(job, "inputs", None)):
        return True
    if bool(getattr(base, "multi_source", False)) or bool(getattr(base, "multi_source_mode", "")):
        return True
    if any(track.name not in {"A1", "V1"} for track in base.tracks):
        return True
    return any(
        bool(
            isinstance(entry.meta, dict)
            and (
                entry.meta.get("narrator_pip")
                or entry.meta.get("pip")
                or entry.meta.get("subject_matte")
            )
        )
        for _stage, entry in video_entries
    )


def compile_envelope_kdenlive(
    job_state_path: Path,
    output_kdenlive_path: Path,
    *,
    sequence_name: str = "Sequence 1",
    use_relative_inside_root: bool = False,
) -> Path:
    """Compile a cumulative Kdenlive project from a JobState envelope."""
    job_path = Path(job_state_path)
    job = read_json_model(job_path, JobState)
    base = _load_base_timeline(job, job_path)
    assets = [asset.model_copy(deep=True) for asset in base.assets]
    tracks = [track.model_copy(deep=True) for track in base.tracks]
    # Drop empty auxiliary placeholder tracks (e.g. reserved V2 before any
    # approved B-roll slot) so allocation never shifts V2 to V3.
    tracks = [
        track
        for track in tracks
        if track.clips or track.name in {"A1", "V1"}
    ]
    used_asset_ids = {asset.asset_id for asset in assets}
    existing_names = {track.name for track in tracks}
    bin_asset_ids: dict[tuple[str, str], str] = {
        _bin_key(asset.kind, asset.path): asset.asset_id for asset in assets
    }
    subtitle_ass_path = ""
    video_entries: list[tuple[str, AssetEntry]] = []
    music_entries: list[tuple[str, AssetEntry]] = []
    sfx_entries: list[tuple[str, AssetEntry]] = []
    dialogue_gain_db: float | None = None
    dialogue_wav_raw: str = ""
    camera_fx_items: list[dict[str, Any]] = []

    for stage, raw_manifest in job.manifests.items():
        manifest_path = _resolve_from_job(job_path, raw_manifest)
        if not manifest_path.is_file():
            raise FileNotFoundError("manifest_missing")
        manifest = read_json_model(manifest_path, StageManifest)
        raw_camera_fx = manifest.meta.get("v1_camera_fx")
        if isinstance(raw_camera_fx, list):
            camera_fx_items.extend(item for item in raw_camera_fx if isinstance(item, dict))
        stage = manifest.stage
        approved = [asset for asset in manifest.assets if asset.approved]
        if stage == "captions":
            subtitle = next(
                (
                    asset
                    for asset in approved
                    if asset.kind == "subtitle" and asset.path.lower().endswith(".ass")
                ),
                None,
            )
            if subtitle is not None:
                subtitle_ass_path = str(Path(subtitle.path).expanduser().resolve())
        elif stage in {"broll", "motion"}:
            for entry in approved:
                if _asset_kind(entry) in {"video", "image"}:
                    video_entries.append((stage, entry))
        elif stage == "audio":
            raw_dialogue_wav = manifest.meta.get("dialogue_wav_path")
            if isinstance(raw_dialogue_wav, str) and raw_dialogue_wav:
                dialogue_wav_raw = raw_dialogue_wav
            raw_gain = manifest.meta.get("dialogue_gain_db")
            if not isinstance(raw_gain, bool):
                try:
                    gain_value = float(raw_gain)  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    gain_value = 0.0
                if math.isfinite(gain_value) and abs(gain_value) >= 0.05:
                    dialogue_gain_db = max(
                        -12.0,
                        min(18.0, gain_value),
                    )
            for entry in approved:
                if entry.kind == "music":
                    music_entries.append((stage, entry))
                elif entry.kind in {"sfx", "audio"}:
                    sfx_entries.append((stage, entry))

    if dialogue_gain_db is not None:
        audio_index = next(
            (
                index
                for index, track in enumerate(tracks)
                if track.kind == "audio" and track.name == "A1"
            ),
            next(
                (index for index, track in enumerate(tracks) if track.kind == "audio"),
                None,
            ),
        )
        if audio_index is not None:
            tracks[audio_index] = tracks[audio_index].model_copy(
                update={"gain_db": dialogue_gain_db}
            )

    if dialogue_wav_raw:
        _apply_dialogue_wav(
            tracks,
            assets,
            wav_path=_resolve_from_job(job_path, dialogue_wav_raw),
            profile=base.profile,
            used_asset_ids=used_asset_ids,
            existing_names=existing_names,
            bin_asset_ids=bin_asset_ids,
        )

    assets_out: list[KdenliveAsset] = []
    # Canonical audio order: A1=voice, A2=SFX, A3=music.
    sfx_tracks = _allocate_tracks(
        sfx_entries,
        kind="audio",
        prefix="A",
        profile=base.profile,
        used_asset_ids=used_asset_ids,
        existing_names=existing_names,
        assets_out=assets_out,
        bin_asset_ids=bin_asset_ids,
        preferred_first_name="A2",
        reserved_names={"A3"},
    )
    tracks.extend(sfx_tracks)
    assets.extend(assets_out)
    assets_out = []
    music_tracks = _allocate_tracks(
        music_entries,
        kind="audio",
        prefix="A",
        profile=base.profile,
        used_asset_ids=used_asset_ids,
        existing_names=existing_names,
        assets_out=assets_out,
        bin_asset_ids=bin_asset_ids,
        preferred_first_name="A3",
        reserved_names={"A2"},
    )
    tracks.extend(music_tracks)
    assets.extend(assets_out)
    assets_out = []
    canonical_envelope = _is_canonical_envelope(job, base, video_entries)
    video_entries = sorted(
        video_entries,
        key=lambda item: (item[1].z_hint, item[1].start_sec, item[0]),
    )
    # Anticollision V2 x V4 (Motion): B-roll clips overlapping motion
    # windows (unless allow_broll_overlap) are trimmed to the longest
    # free segment of >= 2.0 s, or suppressed entirely. PiP (V3) sits
    # below Motion (V4) and never trims B-roll.
    _motion_windows = sorted(
        (float(entry.start_sec), float(entry.end_sec))
        for _stage, entry in video_entries
        if _canonical_video_band(entry, canonical=canonical_envelope) == "V4"
        and not (entry.meta or {}).get("allow_broll_overlap")
        and not (entry.meta or {}).get("narrator_pip")
        and not (entry.meta or {}).get("pip")
    )
    if _motion_windows:
        _filtered: list[tuple[str, AssetEntry]] = []
        for _stage_name, _entry in video_entries:
            if _canonical_video_band(_entry, canonical=canonical_envelope) != "V2":
                _filtered.append((_stage_name, _entry))
                continue
            _segments = subtract_windows(
                [(float(_entry.start_sec), float(_entry.end_sec))],
                _motion_windows,
            )
            if not any(
                _entry.start_sec < _we and _entry.end_sec > _ws
                for _ws, _we in _motion_windows
            ):
                _filtered.append((_stage_name, _entry))
                continue
            _segments = [seg for seg in _segments if seg[1] - seg[0] >= 2.0]
            if not _segments:
                continue
            _seg_start, _seg_end = max(_segments, key=lambda seg: seg[1] - seg[0])
            if _seg_start == float(_entry.start_sec) and _seg_end == float(_entry.end_sec):
                _filtered.append((_stage_name, _entry))
                continue
            _meta = dict(_entry.meta or {})
            _meta["source_in_frame"] = int(_meta.get("source_in_frame") or 0) + _frame_at(
                _seg_start - float(_entry.start_sec), base.profile
            )
            _filtered.append(
                (
                    _stage_name,
                    _entry.model_copy(
                        update={
                            "start_sec": _seg_start,
                            "end_sec": _seg_end,
                            "duration_sec": _seg_end - _seg_start,
                            "meta": _meta,
                        }
                    ),
                )
            )
        video_entries = _filtered
    hide_v1_effective = bool(job.hide_v1) or _is_full_broll_pip_chain(
        base,
        video_entries,
    )
    if hide_v1_effective:
        tracks = [
            track.model_copy(update={"clips": [], "hide": True})
            if track.name == "V1" and track.kind == "video"
            else track
            for track in tracks
        ]
    video_entries = _close_hide_v1_gaps(
        video_entries,
        hide_v1=hide_v1_effective,
        profile=base.profile,
    )
    video_entries = _strip_glued_v2_fades(
        video_entries,
        hide_v1=hide_v1_effective,
    )
    video_entries = _synthesize_broll_pip_entries(base, job, video_entries)
    video_entries = _filter_short_pip_edges(
        video_entries,
        base.profile,
        timeline_duration_sec=float(base.edited_duration_sec or 0.0),
    )
    scene_map_for_pip = _scene_map_for_pip(job)
    video_entries = [
        (
            stage_name,
            _apply_pip_scene_crop(
                entry_value,
                scene_map_for_pip,
                base.profile,
            )
            if _is_semantic_pip_entry(entry_value)
            else entry_value,
        )
        for stage_name, entry_value in video_entries
    ]
    # Canonical video bands: V1=base/A-roll, V2=B-roll/screen,
    # V3=PiP, V4=MoGraph/Motion, Subtitles sidecar on top.
    band_groups: dict[str, list[tuple[str, AssetEntry]]] = {
        "V2": [],
        "V3": [],
        "V4": [],
        "source": [],
    }
    for item in video_entries:
        band = _canonical_video_band(item[1], canonical=canonical_envelope)
        band_groups[band].append(item)
    reserved_video_names = {"V2", "V3", "V4", "V5"}
    for band in ("V2", "V3", "V4", "source"):
        band_entries = band_groups[band]
        if not band_entries:
            continue
        band_reserved = reserved_video_names - {band}
        band_tracks = _allocate_tracks(
            band_entries,
            kind="video",
            prefix="V",
            profile=base.profile,
            used_asset_ids=used_asset_ids,
            existing_names=existing_names,
            assets_out=assets_out,
            bin_asset_ids=bin_asset_ids,
            preferred_first_name=band if band != "source" else None,
            reserved_names=band_reserved,
            overflow_style="suffix",
        )
        tracks.extend(band_tracks)
    assets.extend(assets_out)

    if camera_fx_items and not hide_v1_effective:
        v2_windows = [
            (float(entry.start_sec), float(entry.end_sec))
            for _stage_name, entry in video_entries
            if _canonical_video_band(entry, canonical=canonical_envelope) == "V2"
        ]
        if v2_windows:
            camera_fx_items = _subtract_v2_windows(camera_fx_items, v2_windows, base.profile)
    if camera_fx_items and not hide_v1_effective:
        v1_index = next(
            (
                index
                for index, track in enumerate(tracks)
                if track.name == "V1" and track.kind == "video"
            ),
            next(
                (index for index, track in enumerate(tracks) if track.kind == "video"),
                None,
            ),
        )
        if v1_index is not None:
            tracks[v1_index] = _apply_v1_camera_fx(
                tracks[v1_index],
                camera_fx_items,
                base.profile,
                clear_group_key=not dialogue_wav_raw,
            )

    image_asset_ids = {
        asset.asset_id for asset in assets if asset.kind == "image"
    }
    if image_asset_ids:
        image_max_frames: dict[str, int] = {}
        for track in tracks:
            for clip in track.clips:
                if clip.asset_id not in image_asset_ids:
                    continue
                required = max(
                    1,
                    int(clip.source_in_frame) + int(clip.duration_frames),
                )
                image_max_frames[clip.asset_id] = max(
                    image_max_frames.get(clip.asset_id, 0),
                    required,
                )
        if image_max_frames:
            assets = [
                asset.model_copy(
                    update={
                        "duration_frames": max(
                            300,
                            image_max_frames.get(asset.asset_id, 0),
                        )
                    }
                )
                if asset.kind == "image"
                and asset.asset_id in image_max_frames
                else asset
                for asset in assets
            ]

    required_audio_video_frames: dict[str, int] = {}
    for track in tracks:
        for clip in track.clips:
            required = max(
                1,
                int(clip.source_in_frame) + int(clip.duration_frames),
            )
            required_audio_video_frames[clip.asset_id] = max(
                required_audio_video_frames.get(clip.asset_id, 0),
                required,
            )
    if required_audio_video_frames:
        assets = [
            asset.model_copy(
                update={
                    "duration_frames": max(
                        int(asset.duration_frames),
                        required_audio_video_frames[asset.asset_id],
                    )
                }
            )
            if asset.kind in {"video", "audio"}
            and asset.duration_frames
            < required_audio_video_frames.get(asset.asset_id, 0)
            else asset
            for asset in assets
        ]

    normalized_tracks: list[KdenliveTrackSpec] = []
    for track in tracks:
        if track.kind == "video":
            hide_v1_track = hide_v1_effective and (
                track.name == "V1" or track.name.startswith("V1 ")
            )
            if hide_v1_track or bool(getattr(track, "hide", False)):
                track = track.model_copy(
                    update={
                        "clips": [
                            clip.model_copy(
                                update={"transform_keyframes": []}
                            )
                            for clip in track.clips
                        ]
                    }
                )
            else:
                track = _strip_identity_transform_keyframes(
                    track,
                    base.profile,
                )
        normalized_tracks.append(track)
    tracks = normalized_tracks
    audio_order = {"A1": 0, "A2": 1, "A3": 2}

    def _video_order(name: str) -> int:
        if name.startswith("V") and len(name) > 1 and name[1].isdigit():
            digits = ""
            for character in name[1:]:
                if not character.isdigit():
                    break
                digits += character
            if digits:
                return max(0, int(digits) - 1)
        return 9

    def _track_order(track: KdenliveTrackSpec) -> tuple[int, int, str]:
        if track.kind == "audio":
            return (0, audio_order.get(track.name, 9), track.name)
        return (1, _video_order(track.name), track.name)

    tracks = sorted(tracks, key=_track_order)
    tracks = [
        track.model_copy(update={"name": _readable_track_name(track.name)})
        for track in tracks
    ]
    guides = list(_envelope_guides(video_entries, camera_fx_items, base.profile))
    effective_aspect = _aspect_preset_for_profile(base.profile)
    candidate_safe = job.safe_area or base.safe_area
    safe = (
        candidate_safe
        if candidate_safe is not None
        and candidate_safe.aspect == effective_aspect
        else safe_area_for(effective_aspect)
    )
    guides.append(
        KdenliveGuide(
            pos=0,
            comment=(
                f"safe_area {safe.aspect} "
                f"{safe.top_px}/{safe.bottom_px}/"
                f"{safe.left_px}/{safe.right_px}"
            ),
            type=4,
        )
    )
    guides.extend(_chapter_guides(job_path, base.profile, guides))
    guides.sort(key=lambda guide: guide.pos)
    spec = KdenliveProjectSpec(
        profile=base.profile,
        assets=assets,
        tracks=tracks,
        subtitle_ass_path=subtitle_ass_path,
        sequence_name=sequence_name,
        guides=guides,
    )
    baked_border_paths = [
        str(entry.path)
        for _stage, entry in video_entries
        if isinstance(entry.meta, dict)
        and bool(entry.meta.get("baked_border"))
    ]
    compiled = compile_kdenlive_project(
        spec,
        Path(output_kdenlive_path),
        use_relative_inside_root=use_relative_inside_root,
    )
    _apply_v4_pip_drawbox_filters(
        compiled,
        job=job,
        profile=base.profile,
        baked_border_paths=baked_border_paths,
    )
    return compiled
