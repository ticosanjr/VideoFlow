"""9:16 Shorts pipeline: slicing, face-tracked cover and split-screen."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import statistics
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import lru_cache
from math import ceil, gcd
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError
from pydantic import ValidationError
from vf_core.artifact_cache import (
    artifact_cache_path,
    compute_artifact_key,
    get_or_build_artifact,
)
from vf_core.audio import read_wav_mono_float32
from vf_core.contracts import (
    AssetEntry,
    AudioEnvelope,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    safe_area_for,
    validate_source_url,
    write_json_atomic,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
    map_edited_window_to_source,
)
from vf_core.face_framing import (
    FALLBACK_BOX_H_NORM,
    FALLBACK_BOX_W_NORM,
    FALLBACK_CY_NORM,
    FaceAnchor,
    compute_cover_crop_box,
    compute_qtblend_cover_rect,
    face_anchor_from_box,
    fallback_face_anchor,
    stabilize_face_anchors,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    atomic_replace_with_lock_fallback,
    decode_video_frame_rgb,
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
    KdenliveVolumeKeyframe,
    build_slot_ken_burns_keyframes,
)
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.nvenc import nvenc_args, probe_nvenc
from vf_core.parallel import run_parallel_ordered
from vf_core.qa_sheet import generate_qa_contact_sheet
from vf_core.scene_map import SceneMap, load_scene_map
from vf_core.transcript import resolve_transcript
from vf_core.video_cache import (
    clone_cached_base_job,
    compute_video_fingerprint,
    is_shared_cache_disabled,
)
from vf_core.workspace import (
    ensure_project_layout,
    find_project_file,
    record_stage_metric,
    write_text_atomic,
)

from .face_tracker import (
    SCENE_MAP_HINT_REASON,
    TRACKING_MODE_CENTER,
    TRACKING_MODE_FACE,
    TRACKING_MODE_NATIVE_PORTRAIT,
    TRACKING_MODE_PROFILE_HINT,
    TRACKING_MODE_SALIENCY,
    TRACKING_MODE_SCENE_MAP,
    compute_safe_face_crop,
    manual_hint_for_tracking,
    track_speaker_from_segments_detailed,
    tracking_mode_for_method,
)
from .hook_selector import has_real_screen_recording, suggest_short_hooks
from .models import (
    FaceTrackPoint,
    ShortCreateResult,
    ShortLayout,
    ShortSourceMode,
)

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}
_TRACKING_CACHE_LIMIT = 64
_TRACKING_CACHE_LOCK = threading.Lock()
_SAFE_SHORT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TRACKING_WINDOW_CACHE: dict[
    tuple[object, ...],
    tuple[list[FaceTrackPoint], str, list[dict[str, Any]]],
] = {}


def _shorts_prepared_broll_cache_dir(
    shared_cache_dir: str | Path | None = None,
) -> Path | None:
    if is_shared_cache_disabled():
        return None
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        return Path(shared_cache_dir).expanduser() / "prepared_broll"
    env_cache = (
        os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    )
    if env_cache:
        return Path(env_cache).expanduser() / "prepared_broll"
    env_pool = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR", "").strip()
    if env_pool:
        return Path(env_pool).expanduser() / "broll" / "prepared_broll"
    return None


def _short_artifact_digest(path: Path) -> str:
    try:
        digest = hashlib.sha256()
        with Path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return ""


def _short_prepared_cache_path(
    source: Path,
    *,
    operation: str,
    suffix: str,
    params: dict[str, Any],
    shared_cache_dir: str | Path | None = None,
) -> Path | None:
    cache_dir = _shorts_prepared_broll_cache_dir(shared_cache_dir)
    if cache_dir is None:
        return None
    digest = _short_artifact_digest(source)
    if not digest:
        return None
    key = compute_artifact_key(
        digest,
        {"operation": operation, **params},
        version="short_prepared_broll_v1",
    )
    return artifact_cache_path(cache_dir, key, suffix=suffix)


def _short_prepared_file_valid(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _prepare_cached_short_artifact(
    cache_path: Path | None,
    destination: Path,
    *,
    suffix: str,
    build_fn: Any,
) -> Path:
    dest = Path(destination)
    if cache_path is None or is_shared_cache_disabled():
        return Path(build_fn(dest)).resolve()
    return get_or_build_artifact(
        cache_path.parent,
        cache_path.stem,
        lambda staging: build_fn(Path(staging)),
        suffix=suffix,
        validator=_short_prepared_file_valid,
        materialize_to=dest,
        copy_fallback=True,
    )


def _tracking_cache_key(
    video_path: Path,
    source_segments: Sequence[dict[str, Any]],
    *,
    speaker_x_hint: float | None,
    scene_map_speaker_x: float | None,
    native_portrait: bool = False,
    decode_only: bool = False,
) -> tuple[object, ...] | None:
    windows: list[tuple[float, float, float]] = []
    for segment in source_segments:
        if not isinstance(segment, dict):
            return None
        start_raw = segment.get("source_start_sec")
        end_raw = segment.get("source_end_sec")
        edited_raw = segment.get("edited_start_sec")
        if start_raw is None or end_raw is None:
            return None
        try:
            edited_start = (
                0.0 if edited_raw is None else float(edited_raw)
            )
            windows.append(
                (
                    round(float(start_raw), 2),
                    round(float(end_raw), 2),
                    round(edited_start, 2),
                )
            )
        except (TypeError, ValueError):
            return None
    if not windows:
        return None
    return (
        str(Path(video_path).expanduser().resolve()),
        tuple(windows),
        speaker_x_hint,
        scene_map_speaker_x,
        bool(native_portrait),
        bool(decode_only),
    )


def _track_segments_cached(
    video_path: Path,
    source_segments: Sequence[dict[str, Any]],
    *,
    speaker_x_hint: float | None = None,
    scene_map_speaker_x: float | None = None,
    progress_dir: Path | None = None,
    native_portrait: bool = False,
    decode_only: bool = False,
) -> tuple[list[FaceTrackPoint], str, list[dict[str, Any]]]:
    key = _tracking_cache_key(
        video_path,
        source_segments,
        speaker_x_hint=speaker_x_hint,
        scene_map_speaker_x=scene_map_speaker_x,
        native_portrait=native_portrait,
        decode_only=decode_only,
    )
    if key is not None:
        with _TRACKING_CACHE_LOCK:
            cached = _TRACKING_WINDOW_CACHE.get(key)
        if cached is not None:
            cached_points, cached_method, cached_tracking = cached
            return (
                [point.model_copy() for point in cached_points],
                cached_method,
                [dict(entry) for entry in cached_tracking],
            )
    try:
        source_probe = probe_media(video_path)
    except (CoreMediaError, OSError, ValueError):
        source_probe = None
    points, method, segment_tracking = (
        track_speaker_from_segments_detailed(
            video_path,
            source_segments,
            speaker_x_hint=speaker_x_hint,
            scene_map_speaker_x=scene_map_speaker_x,
            progress_dir=progress_dir,
            probe=source_probe,
            native_portrait=native_portrait,
            decode_only=decode_only,
        )
    )
    if key is not None:
        with _TRACKING_CACHE_LOCK:
            _TRACKING_WINDOW_CACHE[key] = (
                [point.model_copy() for point in points],
                method,
                [dict(entry) for entry in segment_tracking],
            )
            while len(_TRACKING_WINDOW_CACHE) > _TRACKING_CACHE_LIMIT:
                _TRACKING_WINDOW_CACHE.pop(
                    next(iter(_TRACKING_WINDOW_CACHE))
                )
    return points, method, segment_tracking


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _transcript_has_speech(transcript: EditedTranscript) -> bool:
    return any(
        bool(str(sentence.text or "").strip()) or bool(sentence.words)
        for sentence in transcript.sentences
    )


def _screen_recording_ranges(
    scene_map: SceneMap | None,
) -> list[tuple[float, float]]:
    if scene_map is None:
        return []
    ranges: list[tuple[float, float]] = []
    for segment in scene_map.segments:
        if not bool(getattr(segment, "is_screen_recording", False)):
            continue
        start = max(0.0, float(getattr(segment, "start_sec", 0.0)))
        end = float(getattr(segment, "end_sec", 0.0))
        if end > start:
            ranges.append((start, end))
    return ranges


def _window_screen_overlap(
    start_sec: float,
    end_sec: float,
    ranges: Sequence[tuple[float, float]],
) -> float:
    return sum(
        max(0.0, min(end_sec, range_end) - max(start_sec, range_start))
        for range_start, range_end in ranges
    )


def _prefer_screen_recording_window(
    *,
    transcript: EditedTranscript,
    duration: float,
    scene_map: SceneMap | None,
    exclude_windows: Sequence[tuple[float, float]],
    min_duration_sec: float,
    max_duration_sec: float,
    fallback: tuple[float, float],
) -> tuple[float, float]:
    ranges = _screen_recording_ranges(scene_map)
    if not ranges or scene_map is None:
        return fallback
    if _window_screen_overlap(fallback[0], fallback[1], ranges) > 0.0:
        return fallback
    hooks = suggest_short_hooks(
        transcript,
        max_hooks=25,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        scene_map=scene_map,
        exclude_windows=exclude_windows,
    )
    overlapping = [
        hook
        for hook in hooks
        if _window_screen_overlap(
            float(hook.start_sec),
            float(hook.end_sec),
            ranges,
        )
        > 0.0
    ]
    if overlapping:
        best = max(
            overlapping,
            key=lambda hook: (
                _window_screen_overlap(
                    float(hook.start_sec),
                    float(hook.end_sec),
                    ranges,
                ),
                -float(hook.start_sec),
            ),
        )
        start = max(
            0.0,
            min(float(best.start_sec), max(0.0, duration - 0.05)),
        )
        end = min(duration, float(best.end_sec))
        if end - start >= 1.0:
            return start, end
    target_duration = min(
        max_duration_sec,
        max(min_duration_sec, sum(max(0.0, b - a) for a, b in ranges)),
    )
    candidates: list[tuple[float, float]] = []
    for range_start, range_end in ranges:
        midpoint = (range_start + range_end) / 2.0
        start = max(0.0, min(midpoint - target_duration / 2.0, duration - target_duration))
        end = min(duration, start + target_duration)
        if end - start >= 1.0:
            candidates.append((start, end))
    if not candidates:
        return fallback
    def _candidate_score(candidate: tuple[float, float]) -> tuple[float, float]:
        candidate_start, candidate_end = candidate
        screen_score = _window_screen_overlap(
            candidate_start,
            candidate_end,
            ranges,
        )
        excluded = sum(
            max(
                0.0,
                min(candidate_end, excluded_end)
                - max(candidate_start, excluded_start),
            )
            for excluded_start, excluded_end in exclude_windows
        )
        return screen_score - excluded, -candidate_start
    screen_start, screen_end = max(candidates, key=_candidate_score)
    if _window_screen_overlap(screen_start, screen_end, ranges) > 0.0:
        return screen_start, screen_end
    return fallback


def _select_auto_short_window(
    transcript: EditedTranscript,
    duration: float,
    scene_map: SceneMap | None,
    source_mode: ShortSourceMode,
    exclude_windows: Sequence[tuple[float, float]] = (),
    *,
    layout: str = "full_face",
) -> tuple[float, float]:
    """Select an editorial hook window when bounds are omitted.

    Long videos (>=30 s) use ``hook_selector``; short fixtures keep the
    useful available duration deterministically without failing.
    """
    if source_mode == "standalone_vertical":
        return 0.0, duration
    if duration >= 30.0:
        hooks = suggest_short_hooks(
            transcript,
            max_hooks=1,
            min_duration_sec=20.0,
            max_duration_sec=45.0,
            scene_map=scene_map,
            exclude_windows=exclude_windows,
        )
        if not hooks:
            hooks = suggest_short_hooks(
                transcript,
                max_hooks=1,
                min_duration_sec=15.0,
                max_duration_sec=55.0,
                scene_map=scene_map,
                exclude_windows=exclude_windows,
            )
        if hooks:
            hook = hooks[0]
            start = max(0.0, min(float(hook.start_sec), max(0.0, duration - 0.05)))
            end = min(duration, float(hook.end_sec))
            if end - start >= 1.0:
                selected = (start, end)
                if layout == "screen_speaker_split":
                    return _prefer_screen_recording_window(
                        transcript=transcript,
                        duration=duration,
                        scene_map=scene_map,
                        exclude_windows=exclude_windows,
                        min_duration_sec=20.0,
                        max_duration_sec=45.0,
                        fallback=selected,
                    )
                return selected
    if duration >= 15.0:
        hooks = suggest_short_hooks(
            transcript,
            max_hooks=1,
            min_duration_sec=15.0,
            max_duration_sec=55.0,
            scene_map=scene_map,
            exclude_windows=exclude_windows,
        )
        if hooks:
            hook = hooks[0]
            start = max(0.0, min(float(hook.start_sec), max(0.0, duration - 0.05)))
            end = min(duration, float(hook.end_sec))
            if end - start >= 1.0:
                selected = (start, end)
                if layout == "screen_speaker_split":
                    return _prefer_screen_recording_window(
                        transcript=transcript,
                        duration=duration,
                        scene_map=scene_map,
                        exclude_windows=exclude_windows,
                        min_duration_sec=15.0,
                        max_duration_sec=55.0,
                        fallback=selected,
                    )
                return selected
    return 0.0, duration


def _format_ass_time(seconds: float) -> str:
    if not math.isfinite(seconds):
        raise ValueError("invalid_timestamp")
    total_cs = max(0, int(round(float(seconds) * 100.0)))
    hours, remainder = divmod(total_cs, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    secs, centis = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _escape_ass_text(text: str) -> str:
    escaped = str(text).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    return escaped.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").strip()


def _portrait_ass_events(
    transcript: EditedTranscript,
    duration: float,
) -> list[tuple[float, float, str]]:
    words: list[tuple[float, float, str]] = []
    for sentence in transcript.sentences:
        if sentence.words:
            for word in sentence.words:
                text = _escape_ass_text(word.word)
                if not text:
                    continue
                start = float(word.edited_start_sec)
                end = float(word.edited_end_sec)
                if 0.0 <= start < duration and end > start:
                    words.append((start, min(duration, end), text))
            continue
        text = str(sentence.text or "").strip()
        if not text:
            continue
        tokens = [token for token in text.split() if token]
        if not tokens:
            continue
        start = max(0.0, float(sentence.edited_start_sec))
        end = min(duration, float(sentence.edited_end_sec))
        if end <= start:
            continue
        share = (end - start) / len(tokens)
        for index, token in enumerate(tokens):
            word_start = min(duration, start + index * share)
            word_end = min(duration, start + (index + 1) * share)
            if word_end > word_start:
                words.append((word_start, word_end, _escape_ass_text(token)))
    if not words:
        return []
    words.sort(key=lambda item: (item[0], item[1]))
    events: list[tuple[float, float, str]] = []
    previous_end = 0.0
    group_size = 3
    for index in range(0, len(words), group_size):
        group = words[index : index + group_size]
        start = max(float(group[0][0]), previous_end)
        if start >= duration - 0.01:
            break
        end = max(start + 0.05, min(duration, float(group[-1][1]) + 0.12))
        if end <= start:
            continue
        text = " ".join(item[2] for item in group).upper()
        events.append((start, end, text))
        previous_end = end
    return events


def _write_portrait_short_ass(
    transcript: EditedTranscript,
    destination: Path,
    duration: float,
) -> Path | None:
    """Write a 9:16 ASS caption file respecting the portrait safe area."""
    events = _portrait_ass_events(transcript, max(0.1, float(duration)))
    if not events:
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)
    style_name = "opus_punch_grande_lower_third"
    style_format = (
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding"
    )
    style_line = (
        f"Style: {style_name},Arial,104,&H00FFFFFF,&H000000FF,"
        "&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4.0,2.0,2,"
        "60,160,480,1"
    )
    default_style = (
        "Style: Default,Arial,104,&H00FFFFFF,&H000000FF,"
        "&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4.0,2.0,2,"
        "60,160,480,1"
    )
    dialogues = "\n".join(
        (
            f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},"
            f"{style_name},,0,0,0,,{text}"
        )
        for start, end, text in events
    )
    content = "\n".join(
        [
            "[Script Info]",
            "; Short captions 9:16 geradas por vf-shorts",
            "; caption_size=grande caption_position=lower_third",
            "; safe_area=portrait_9_16 left_px=60 right_px=160 bottom_px=480",
            "LayoutResX: 1080",
            "LayoutResY: 1920",
            "PlayResX: 1080",
            "PlayResY: 1920",
            "ScaledBorderAndShadow: yes",
            "ScriptType: v4.00+",
            "WrapStyle: 0",
            "",
            "[Kdenlive Extradata]",
            "MaxLayer: 0",
            f"DefaultStyles: {style_name}",
            "",
            "[V4+ Styles]",
            style_format,
            default_style,
            style_line,
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            dialogues,
            "",
        ]
    )
    write_text_atomic(destination, content)
    return destination


def _load_transcript(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> EditedTranscript:
    raw = str(transcript_path) if transcript_path is not None else job.edited_transcript_path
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
    approved = [asset for asset in manifest.assets if asset.approved]
    for kind in ("video", "image"):
        for asset in approved:
            if asset.kind != kind:
                continue
            if asset.asset_id.endswith("_bg"):
                continue
            _add(asset.path)
    return discovered[:max_items]


def _safe_attribution_url(raw: object) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    try:
        validate_source_url(value)
    except ValueError:
        return ""
    return value


def _resolve_media_candidate(raw: str, bases: Sequence[Path]) -> Path | None:
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return candidate.resolve() if candidate.is_file() else None
    for base in bases:
        option = (Path(base) / candidate).resolve()
        if option.is_file():
            return option
    return None


def _build_source_attribution_index(
    original_job: JobState | None,
    original_job_path: Path | None,
) -> dict[str, dict[str, str]]:
    """Index catalog/manifest attribution metadata by path and basename."""
    index: dict[str, dict[str, str]] = {}
    if original_job is None:
        return index
    bases: list[Path] = []
    if original_job_path is not None:
        bases.extend(
            [
                original_job_path.resolve().parent,
                original_job_path.resolve().parent.parent,
            ]
        )
    raw_project = str(original_job.project_dir or "").strip()
    if raw_project:
        project_dir = Path(raw_project).expanduser()
        if not project_dir.is_absolute() and original_job_path is not None:
            project_dir = original_job_path.resolve().parent / project_dir
        bases.append(project_dir.resolve())
    unique_bases: list[Path] = []
    for base in bases:
        if base not in unique_bases:
            unique_bases.append(base)

    def _record(raw_path: object, entry: dict[str, Any], path_bases: Sequence[Path]) -> None:
        if not isinstance(raw_path, str) or not raw_path.strip():
            return
        raw = raw_path.strip()
        metadata = {
            "provider": str(entry.get("provider") or "").strip(),
            "creator": str(
                entry.get("creator")
                or entry.get("author")
                or entry.get("attribution")
                or ""
            ).strip(),
            "license": str(entry.get("license") or "").strip(),
            "license_version": str(entry.get("license_version") or "").strip(),
            "source_url": _safe_attribution_url(entry.get("source_url")),
        }
        if not any(metadata.values()):
            return
        keys = [f"name:{Path(raw).name.casefold()}"]
        resolved = _resolve_media_candidate(raw, path_bases)
        if resolved is not None:
            keys.insert(0, str(resolved).casefold())
        for key in keys:
            existing = index.get(key)
            if existing is None:
                index[key] = dict(metadata)
                continue
            for field_name, field_value in metadata.items():
                if field_value and not existing.get(field_name):
                    existing[field_name] = field_value

    for raw_manifest_path in (original_job.manifests or {}).values():
        raw = str(raw_manifest_path or "").strip()
        if not raw:
            continue
        manifest_path = _resolve_media_candidate(raw, unique_bases)
        if manifest_path is None:
            continue
        try:
            payload = json.loads(
                manifest_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        raw_assets = payload.get("assets")
        if not isinstance(raw_assets, list):
            continue
        manifest_bases = [
            manifest_path.parent,
            *unique_bases,
        ]
        for asset in raw_assets:
            if isinstance(asset, dict):
                _record(asset.get("path"), asset, manifest_bases)
    for base in unique_bases:
        for catalog_candidate in (
            base / "broll_catalog.json",
            base / "_dados" / "manifests" / "broll_catalog.json",
            base / "_dados" / "assets" / "broll" / "broll_catalog.json",
            base / "state" / "broll_catalog.json",
        ):
            if not catalog_candidate.is_file():
                continue
            try:
                payload = json.loads(
                    catalog_candidate.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict):
                continue
            for entry in payload.values():
                if not isinstance(entry, dict):
                    continue
                _record(
                    entry.get("local_path") or entry.get("path"),
                    entry,
                    [catalog_candidate.parent, *unique_bases],
                )
    return index


def _attribution_for_source_media(
    source_path: Path | None,
    attribution_index: dict[str, dict[str, str]],
    *,
    role: str,
) -> dict[str, str]:
    if role in {"face_pip", "screen"}:
        return {
            "provider": "self_aroll",
            "creator": "Original Recording",
            "license": "original_creator",
            "license_version": "",
            "source_url": "",
        }
    entry: dict[str, str] | None = None
    if source_path is not None:
        try:
            resolved_key = str(source_path.expanduser().resolve()).casefold()
        except OSError:
            resolved_key = str(source_path).casefold()
        entry = attribution_index.get(resolved_key) or attribution_index.get(
            f"name:{source_path.name.casefold()}"
        )
    if entry is not None:
        provider = entry.get("provider") or "local_vault"
        creator = entry.get("creator") or (
            "Local Vault" if provider == "local_vault" else "Unknown Creator"
        )
        license_name = entry.get("license") or "royalty_free"
        if license_name.casefold() == "unknown":
            license_name = "royalty_free"
        return {
            "provider": provider,
            "creator": creator,
            "license": license_name,
            "license_version": entry.get("license_version") or "",
            "source_url": _safe_attribution_url(entry.get("source_url")),
        }
    return {
        "provider": "local_vault",
        "creator": "Local Vault",
        "license": "royalty_free",
        "license_version": "",
        "source_url": "",
    }


def _derived_asset_entry(
    *,
    asset_id: str,
    path: str,
    kind: str,
    start_sec: float,
    end_sec: float,
    duration_sec: float,
    z_hint: int,
    role: str,
    attribution: dict[str, str],
) -> AssetEntry:
    meta: dict[str, Any] = {
        "role": role,
        "attribution": attribution.get("creator") or attribution.get("provider") or "",
    }
    if role in {"face_pip", "screen"}:
        meta["author"] = "Original Recording"
    return AssetEntry(
        asset_id=asset_id,
        stage="shorts",
        kind=kind if kind in {"video", "image"} else "video",  # type: ignore[arg-type]
        path=path,
        start_sec=max(0.0, float(start_sec)),
        end_sec=max(float(start_sec) + 1e-6, float(end_sec)),
        duration_sec=max(1e-6, float(duration_sec)),
        z_hint=z_hint,
        provider=attribution["provider"],
        creator=attribution["creator"],
        license=attribution["license"],
        license_version=attribution["license_version"],
        source_url=attribution["source_url"],
        meta=meta,
    )


def _append_bottom_asset_entries(
    entries: list[AssetEntry],
    assets: Sequence[Any],
    source_by_asset: dict[str, Path],
    attribution_index: dict[str, dict[str, str]],
    *,
    short_duration: float,
    role: str,
    z_hint: int = 10,
) -> None:
    for asset in assets:
        asset_id = str(getattr(asset, "asset_id", "") or "")
        if not asset_id:
            continue
        source_path = source_by_asset.get(asset_id)
        attribution = _attribution_for_source_media(
            source_path,
            attribution_index,
            role=role,
        )
        entries.append(
            _derived_asset_entry(
                asset_id=asset_id,
                path=str(getattr(asset, "path", "") or ""),
                kind=str(getattr(asset, "kind", "video") or "video"),
                start_sec=0.0,
                end_sec=float(short_duration),
                duration_sec=float(short_duration),
                z_hint=z_hint,
                role=role,
                attribution=attribution,
            )
        )


def _frame_at(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(seconds * profile.fps_num / profile.fps_den)),
    )


def _sample_transform_keyframe(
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


def _slice_transform_keyframes_for_clip(
    keyframes: Sequence[KdenliveTransformKeyframe],
    *,
    slice_start: int,
    duration_frames: int,
) -> list[KdenliveTransformKeyframe]:
    if not keyframes:
        return []
    ordered = sorted(keyframes, key=lambda item: int(item.frame_offset))
    last_offset = slice_start + max(1, int(duration_frames)) - 1
    start = _sample_transform_keyframe(ordered, slice_start)
    end = _sample_transform_keyframe(ordered, last_offset)
    if start is None or end is None:
        return []
    by_offset: dict[int, KdenliveTransformKeyframe] = {
        0: start.model_copy(update={"frame_offset": 0})
    }
    for keyframe in ordered:
        original = int(keyframe.frame_offset)
        if slice_start < original < last_offset:
            by_offset[original - slice_start] = keyframe.model_copy(
                update={"frame_offset": original - slice_start}
            )
    if last_offset > slice_start:
        by_offset[last_offset - slice_start] = end.model_copy(
            update={"frame_offset": last_offset - slice_start}
        )
    return [by_offset[offset] for offset in sorted(by_offset)]


def _slice_volume_keyframes_for_clip(
    keyframes: Sequence[KdenliveVolumeKeyframe],
    *,
    slice_start: int,
    duration_frames: int,
) -> list[KdenliveVolumeKeyframe]:
    if not keyframes:
        return []
    ordered = sorted(keyframes, key=lambda item: int(item.frame_offset))

    def _sample(offset: int) -> KdenliveVolumeKeyframe:
        prevailing: KdenliveVolumeKeyframe | None = None
        following: KdenliveVolumeKeyframe | None = None
        for keyframe in ordered:
            if int(keyframe.frame_offset) <= offset:
                prevailing = keyframe
            else:
                following = keyframe
                break
        if prevailing is None:
            return ordered[0].model_copy(update={"frame_offset": offset})
        if following is None or int(following.frame_offset) <= int(
            prevailing.frame_offset
        ):
            return prevailing.model_copy(update={"frame_offset": offset})
        span = float(int(following.frame_offset) - int(prevailing.frame_offset))
        fraction = (float(offset) - float(prevailing.frame_offset)) / span
        fraction = min(1.0, max(0.0, fraction))
        return prevailing.model_copy(
            update={
                "frame_offset": offset,
                "db": float(prevailing.db)
                + (float(following.db) - float(prevailing.db)) * fraction,
            }
        )

    last_offset = slice_start + max(1, int(duration_frames)) - 1
    by_offset: dict[int, KdenliveVolumeKeyframe] = {
        0: _sample(slice_start).model_copy(update={"frame_offset": 0})
    }
    for keyframe in ordered:
        original = int(keyframe.frame_offset)
        if slice_start < original < last_offset:
            by_offset[original - slice_start] = keyframe.model_copy(
                update={"frame_offset": original - slice_start}
            )
    if last_offset > slice_start:
        by_offset[last_offset - slice_start] = _sample(
            last_offset
        ).model_copy(update={"frame_offset": last_offset - slice_start})
    return [by_offset[offset] for offset in sorted(by_offset)]


def slice_base_timeline(
    base: BaseTimeline,
    start_sec: float,
    end_sec: float,
    *,
    target_width: int = 1080,
    target_height: int = 1920,
) -> BaseTimeline:
    """Slice every track to [start, end), reindexed from frame 0."""
    if (
        not (math.isfinite(start_sec) and math.isfinite(end_sec))
        or start_sec < 0.0
        or end_sec <= start_sec
    ):
        raise ValueError("invalid_short_bounds")
    if int(target_width) <= 0 or int(target_height) <= 0:
        raise ValueError("invalid_target_size")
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
            local_offset = overlap_start - clip.timeline_in_frame
            new_duration = overlap_end - overlap_start
            clips.append(
                clip.model_copy(
                    update={
                        "timeline_in_frame": overlap_start - start_frame,
                        "source_in_frame": (
                            clip.source_in_frame + local_offset
                        ),
                        "duration_frames": new_duration,
                        "transform_keyframes": _slice_transform_keyframes_for_clip(
                            clip.transform_keyframes,
                            slice_start=local_offset,
                            duration_frames=new_duration,
                        ),
                        "volume_keyframes": _slice_volume_keyframes_for_clip(
                            clip.volume_keyframes,
                            slice_start=local_offset,
                            duration_frames=new_duration,
                        ),
                    }
                )
            )
        sliced_tracks.append(track.model_copy(update={"clips": clips}))
    target_profile = profile.model_copy(
        update={
            "width": int(target_width),
            "height": int(target_height),
        }
    )
    return BaseTimeline(
        source_video=base.source_video,
        edited_duration_sec=((end_frame - start_frame) * profile.fps_den / profile.fps_num),
        profile=target_profile,
        assets=[asset.model_copy(deep=True) for asset in base.assets],
        tracks=sliced_tracks,
        aspect_preset="portrait_9_16",
        safe_area=safe_area_for("portrait_9_16"),
        input_roles=list(base.input_roles),
        multi_source=base.multi_source,
        multi_source_mode=base.multi_source_mode,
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
    if (
        not (math.isfinite(start_sec) and math.isfinite(end_sec))
        or start_sec < 0.0
        or end_sec <= start_sec
    ):
        raise ValueError("invalid_short_bounds")
    if int(target_width) <= 0 or int(target_height) <= 0:
        raise ValueError("invalid_target_size")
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
                if word.edited_end_sec <= start_exact or word.edited_start_sec >= end_sec:
                    continue
                edited_start = max(0.0, word.edited_start_sec - start_exact)
                edited_end = min(duration, word.edited_end_sec - start_exact)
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
                    edited_start_sec=round(win_start - start_exact + index * share, 6),
                    edited_end_sec=round(
                        win_start - start_exact + (index + 1) * share,
                        6,
                    ),
                    source_start_sec=round(win_start + index * share, 6),
                    source_end_sec=round(win_start + (index + 1) * share, 6),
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


_SLOT_KEN_BURNS_MOTIONS: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "diagonal_kb",
)


def _slot_motion_keyframes(
    motion_index: int,
    *,
    slot_x: int,
    slot_y: int,
    slot_w: int,
    slot_h: int,
    duration_frames: int,
    fps: float,
) -> list[KdenliveTransformKeyframe]:
    motion = _SLOT_KEN_BURNS_MOTIONS[
        int(motion_index) % len(_SLOT_KEN_BURNS_MOTIONS)
    ]
    raw = build_slot_ken_burns_keyframes(
        motion,
        slot_x=int(slot_x),
        slot_y=int(slot_y),
        slot_w=int(slot_w),
        slot_h=int(slot_h),
        duration_frames=max(1, int(duration_frames)),
        fps=max(1, int(round(float(fps)))),
    )
    return [
        KdenliveTransformKeyframe.model_validate(item)
        for item in raw
    ]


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
    box_w_frac: float = FALLBACK_BOX_W_NORM,
    box_h_frac: float = FALLBACK_BOX_H_NORM,
    target_eye_y_ratio: float = 0.5,
) -> dict[str, Any]:
    """Full-frame cover rect inside an area, for use with ``avfilter.crop``.

    ``qtblend`` scales/positions the *uncropped* producer frame into
    this rect; the crop then cuts the source region, so together they
    fill the area exactly (cover) with no black bars.
    """
    if source_width <= 0 or source_height <= 0:
        return _static_rect(origin_x, origin_y, area_width, area_height)
    anchor = face_anchor_from_box(
        center_x_frac,
        center_y_frac,
        box_w_frac,
        box_h_frac,
    )
    rect_x, rect_y, rect_w, rect_h = compute_qtblend_cover_rect(
        int(source_width),
        int(source_height),
        int(area_width),
        int(area_height),
        anchor,
        target_eye_y_ratio=target_eye_y_ratio,
    )
    return _static_rect(
        int(origin_x) + int(rect_x),
        int(origin_y) + int(rect_y),
        int(rect_w),
        int(rect_h),
    )


def _anchor_from_face_points(
    points: Sequence[FaceTrackPoint],
    *,
    fallback: FaceAnchor | None = None,
    used_fallback: bool = False,
) -> FaceAnchor:
    if not points:
        return (fallback or fallback_face_anchor()).model_copy(deep=True)
    cx = float(statistics.median(point.cx for point in points))
    cy = float(statistics.median(point.cy for point in points))
    box_w = float(statistics.median(point.bw for point in points))
    box_h = float(statistics.median(point.bh for point in points))
    if box_w > 0.0 and box_h > 0.0:
        aspect = box_w / box_h
        if aspect < 0.55:
            box_h = min(1.0, box_w / 0.60)
        elif aspect > 1.80:
            box_w = min(1.0, box_h * 1.70)
    return face_anchor_from_box(
        cx,
        cy,
        box_w,
        box_h,
        confidence=1.0,
        sample_count=len(points),
        used_fallback=used_fallback,
    )


def _global_face_prior(
    scene_map_obj: SceneMap | None,
    *,
    scene_map_speaker_x: float | None,
    speaker_x_hint: float | None,
) -> FaceAnchor | None:
    raw_x: Any = scene_map_speaker_x
    if raw_x is None:
        raw_x = speaker_x_hint
    if raw_x is None and scene_map_obj is not None:
        raw_x = getattr(scene_map_obj, "dominant_speaker_x", None)
    if raw_x is None:
        return None
    try:
        cx = min(1.0, max(0.0, float(raw_x)))
    except (TypeError, ValueError):
        return None
    raw_y: Any = None
    if scene_map_obj is not None:
        raw_y = getattr(scene_map_obj, "dominant_speaker_y", None)
    try:
        cy = (
            min(1.0, max(0.0, float(raw_y)))
            if raw_y is not None
            else FALLBACK_CY_NORM
        )
    except (TypeError, ValueError):
        cy = FALLBACK_CY_NORM
    return FaceAnchor(
        cx_norm=cx,
        cy_norm=cy,
        box_w_norm=FALLBACK_BOX_W_NORM,
        box_h_norm=FALLBACK_BOX_H_NORM,
        confidence=0.8,
        sample_count=1,
        used_fallback=False,
    )


def _vertical_scale_mult(
    *,
    source_width: int,
    source_height: int,
    canvas_width: int,
    canvas_height: int,
    anchor: FaceAnchor,
    target_eye_y_ratio: float = 0.40,
) -> float:
    base_x, base_y, _base_w, rect_h = compute_qtblend_cover_rect(
        int(source_width),
        int(source_height),
        int(canvas_width),
        int(canvas_height),
        anchor,
        target_eye_y_ratio=target_eye_y_ratio,
    )
    _ = base_x, base_y
    if rect_h <= 0 or anchor.cy_norm <= 0.0:
        return 1.0
    if anchor.box_h_norm >= 0.60:
        return 1.0
    desired_y = (
        float(canvas_height) * target_eye_y_ratio
        - float(anchor.cy_norm) * float(rect_h)
    )
    clamped_y = max(
        float(canvas_height) - float(rect_h),
        min(0.0, desired_y),
    )
    if abs(clamped_y - desired_y) <= max(1.0, float(canvas_height) * 0.01):
        return 1.0
    needed = 1.0
    if anchor.cy_norm < 1.0:
        needed = max(
            needed,
            float(canvas_height)
            * (1.0 - float(target_eye_y_ratio))
            / max(1e-6, float(rect_h) * (1.0 - float(anchor.cy_norm))),
        )
    if anchor.cy_norm > 0.0:
        needed = max(
            needed,
            float(canvas_height)
            * float(target_eye_y_ratio)
            / max(1e-6, float(rect_h) * float(anchor.cy_norm)),
        )
    if needed <= 1.005:
        return 1.0
    max_scale = 2.20
    if anchor.box_h_norm > 0.0:
        face_scale_limit = min(
            2.0 * float(target_eye_y_ratio) / float(anchor.box_h_norm),
            2.0 * (1.0 - float(target_eye_y_ratio)) / float(anchor.box_h_norm),
        )
        if face_scale_limit > 1.0:
            max_scale = min(max_scale, face_scale_limit)
        else:
            return 1.0
    candidate = max(1.05, min(max_scale, needed))
    while candidate > 1.0:
        fx, fy, fw, fh = compute_qtblend_cover_rect(
            int(source_width),
            int(source_height),
            int(canvas_width),
            int(canvas_height),
            anchor,
            scale_mult=candidate,
            target_eye_y_ratio=target_eye_y_ratio,
        )
        face_left = fx + (
            float(anchor.cx_norm) - 0.5 * float(anchor.box_w_norm)
        ) * float(fw)
        face_right = fx + (
            float(anchor.cx_norm) + 0.5 * float(anchor.box_w_norm)
        ) * float(fw)
        face_top = fy + (
            float(anchor.cy_norm) - 0.5 * float(anchor.box_h_norm)
        ) * float(fh)
        face_bottom = fy + (
            float(anchor.cy_norm) + 0.5 * float(anchor.box_h_norm)
        ) * float(fh)
        if (
            face_left >= -0.5
            and face_right <= float(canvas_width) + 0.5
            and face_top >= -0.5
            and face_bottom <= float(canvas_height) + 0.5
        ):
            return candidate
        candidate = 1.0 + (candidate - 1.0) * 0.85
        if candidate <= 1.005:
            return 1.0
    return 1.0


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


def _segment_face_box(
    points: list[FaceTrackPoint],
    *,
    clip_start: float,
    clip_end: float,
) -> tuple[float, float, float, float]:
    """Median ``(cx, cy, bw, bh)`` of face points inside a clip window."""
    segment_points = [
        point for point in points if clip_start <= point.time_sec < clip_end
    ] or points
    if not segment_points:
        return 0.5, 0.5, 0.0, 0.0
    return (
        float(statistics.median(point.cx for point in segment_points)),
        float(statistics.median(point.cy for point in segment_points)),
        float(statistics.median(point.bw for point in segment_points)),
        float(statistics.median(point.bh for point in segment_points)),
    )


_FACE_PIP_ZOOM_FACTOR = 1.35
_FACE_PIP_HEADROOM_FRAC = 0.18
_FACE_PIP_BORDER_COLOR_DEFAULT = "#38BDF8"
_FACE_PIP_OUTER_BORDER_COLOR = "#0F172A"


def _resolve_facepip_accent_color(original_job: JobState | None) -> str:
    try:
        from vf_core.themes import load_brand_theme

        profile = resolve_job_profile(original_job)
        theme_name = str(getattr(profile, "theme", "") or "default").strip()
        search_from: Path | None = None
        if original_job is not None:
            raw_project = str(original_job.project_dir or "").strip()
            if raw_project:
                candidate = Path(raw_project).expanduser()
                search_from = candidate if candidate.is_dir() else None
        theme = load_brand_theme(theme_name or "default", search_from=search_from)
        accent = str(theme.accent_color or "").strip()
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", accent):
            return accent
    except Exception:  # noqa: BLE001 - decorative theme fallback
        pass
    return _FACE_PIP_BORDER_COLOR_DEFAULT


def _ffmpeg_drawbox_color(raw_color: str, alpha: float) -> str:
    base = str(raw_color or "").split("@", 1)[0].strip()
    if not re.fullmatch(r"(#[0-9A-Fa-f]{6}|0x[0-9A-Fa-f]{6})", base):
        base = _FACE_PIP_BORDER_COLOR_DEFAULT
    return f"{base}@{max(0.0, min(1.0, float(alpha))):.2f}"


def _closer_facepip_crop(
    source_width: int,
    source_height: int,
    target_width: int,
    target_height: int,
    *,
    cx: float,
    cy: float,
    bw: float,
    bh: float,
    zoom_factor: float = _FACE_PIP_ZOOM_FACTOR,
    headroom_frac: float = _FACE_PIP_HEADROOM_FRAC,
) -> tuple[int, int, int, int]:
    """Closer 9:16 face crop centered on the face with top headroom."""
    sw = max(2, int(source_width))
    sh = max(2, int(source_height))
    tw = max(2, int(target_width))
    th = max(2, int(target_height))
    raw_cx = float(cx)
    raw_cy = float(cy)
    raw_bw = float(bw)
    raw_bh = float(bh)
    raw_zoom = float(zoom_factor)
    raw_headroom = float(headroom_frac)
    center_x = (
        min(1.0, max(0.0, raw_cx))
        if math.isfinite(raw_cx)
        else 0.5
    )
    center_y = (
        min(1.0, max(0.0, raw_cy))
        if math.isfinite(raw_cy)
        else 0.5
    )
    safe_bw = raw_bw if math.isfinite(raw_bw) else 0.0
    safe_bh = raw_bh if math.isfinite(raw_bh) else 0.0
    _base_w, base_h, _base_x, _base_y = compute_safe_face_crop(
        sw,
        sh,
        tw,
        th,
        cx=center_x,
        cy=center_y,
        bw=safe_bw,
        bh=safe_bh,
    )
    zoom_factor_value = max(
        1.01,
        raw_zoom if math.isfinite(raw_zoom) else _FACE_PIP_ZOOM_FACTOR,
    )
    desired_h = max(2.0, float(base_h) / zoom_factor_value)
    anchor = face_anchor_from_box(
        center_x,
        center_y,
        safe_bw,
        safe_bh,
    )
    _x0, _y0, _cover_w, cover_h = compute_cover_crop_box(
        sw,
        sh,
        tw,
        th,
        anchor,
        target_eye_y_ratio=0.5,
        zoom=1.0,
    )
    zoom = max(1.0, float(cover_h) / desired_h)
    _x, _y, crop_w, crop_h = compute_cover_crop_box(
        sw,
        sh,
        tw,
        th,
        anchor,
        target_eye_y_ratio=0.5,
        zoom=zoom,
    )
    face_h = (
        safe_bh * sh
        if safe_bh > 0
        else (0.25 * sh if safe_bw <= 0 else safe_bw * sw)
    )
    face_top = center_y * sh - face_h / 2.0
    headroom = max(
        0.0,
        min(
            0.5,
            raw_headroom
            if math.isfinite(raw_headroom)
            else _FACE_PIP_HEADROOM_FRAC,
        ),
    )
    desired_y = face_top - headroom * float(crop_h)
    eye_ratio = (center_y * sh - desired_y) / max(1.0, float(crop_h))
    eye_ratio = min(1.0, max(0.0, eye_ratio))
    crop_x, crop_y, crop_w, crop_h = compute_cover_crop_box(
        sw,
        sh,
        tw,
        th,
        anchor,
        target_eye_y_ratio=eye_ratio,
        zoom=zoom,
    )
    return int(crop_w), int(crop_h), int(crop_x), int(crop_y)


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
    raw_cx = float(cx)
    raw_cy = float(cy)
    raw_bw = float(bw)
    raw_bh = float(bh)
    safe_cx = raw_cx if math.isfinite(raw_cx) else 0.5
    safe_cy = raw_cy if math.isfinite(raw_cy) else 0.5
    safe_bw = raw_bw if math.isfinite(raw_bw) else 0.0
    safe_bh = raw_bh if math.isfinite(raw_bh) else 0.0
    divisor = gcd(tw, bh_px)
    ratio_w = tw // divisor
    ratio_h = bh_px // divisor
    step_w = ratio_w * 2
    step_h = ratio_h * 2
    max_w = max(2, int(sw * 0.56))
    margin_x = 0.22 if safe_bw <= 0 else max(safe_bw * 1.85, 0.18)
    face_bh = safe_bh if safe_bh > 0 else 0.16
    centered = 0.45 < safe_cx < 0.55
    left_floor = 0
    if safe_cx >= 0.55:
        avail_w = max(
            int(sw * 0.42),
            int((safe_cx - margin_x) * sw),
        )
        crop_x = 0
    elif safe_cx <= 0.45:
        left_floor = min(
            int(sw * 0.58),
            int((safe_cx + margin_x) * sw),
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
        face_top_px = int(round(max(0.0, safe_cy - face_bh / 2.0) * sh))
        face_bottom_px = int(round(min(1.0, safe_cy + face_bh / 2.0) * sh))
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


@lru_cache(maxsize=4)
def _preview_video_encoder_args_cached(
    probe_fn: Any,
) -> tuple[str, ...]:
    try:
        nvenc_probe = probe_fn()
    except Exception:  # noqa: BLE001 - fallback to CPU encoder
        nvenc_probe = None
    if nvenc_probe is not None and nvenc_probe.available:
        return tuple(
            nvenc_args(
                nvenc_probe,
                quality="preview",
                preset="p3",
                cq=20,
            )
        )
    return (
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "20",
        "-threads",
        "2",
        "-pix_fmt",
        "yuv420p",
    )


def _preview_video_encoder_args() -> list[str]:
    return list(_preview_video_encoder_args_cached(probe_nvenc))


_SHORT_PREPARED_MIN_BYTES_PER_SEC = 20_000.0
_SHORT_PREPARED_MIN_FRAME_STD = 3.0
_SHORT_PREPARED_MIN_BITRATE_SEC = 2.0
_SHORT_MIN_V2_TAIL_SEC = 1.80


def _verify_prepared_mkv(
    path: Path,
    expected_duration_sec: float,
) -> tuple[bool, str]:
    """Validate a prepared clip for duration, density and non-flat frames."""
    if not math.isfinite(expected_duration_sec):
        return False, "invalid_expected_duration"
    target = Path(path)
    if not target.is_file():
        return False, "missing_file"
    try:
        size_bytes = int(target.stat().st_size)
    except OSError as exc:
        return False, f"stat_failed:{type(exc).__name__}"
    if size_bytes <= 0:
        return False, "empty_file"
    try:
        probe = probe_media(target)
    except (CoreMediaError, OSError, ValueError) as exc:
        return False, f"probe_failed:{type(exc).__name__}"
    if not probe.has_video:
        return False, "missing_video"
    duration = float(probe.duration_sec or 0.0)
    if duration <= 0.0:
        return False, "zero_duration"
    expected = max(0.0, float(expected_duration_sec))
    if expected > 0.0 and duration < expected * 0.85:
        return False, (
            f"duration_too_short:{duration:.3f}<{expected * 0.85:.3f}"
        )
    if expected >= _SHORT_PREPARED_MIN_BITRATE_SEC:
        bytes_per_sec = size_bytes / duration
        if bytes_per_sec < _SHORT_PREPARED_MIN_BYTES_PER_SEC:
            return False, (
                f"low_bitrate:{bytes_per_sec:.0f}B/s"
                f"<{int(_SHORT_PREPARED_MIN_BYTES_PER_SEC)}B/s"
            )
    sample_time = min(max(0.0, duration * 0.5), max(0.0, duration - 0.05))
    frame = decode_video_frame_rgb(
        target,
        sample_time,
        width=160,
        height=90,
    )
    if frame is None:
        return False, "frame_decode_failed"
    try:
        frame_std = float(frame.std())
    except (AttributeError, TypeError, ValueError):
        return False, "frame_std_failed"
    if frame_std < _SHORT_PREPARED_MIN_FRAME_STD:
        return False, f"flat_frame:std={frame_std:.3f}"
    return True, "ok"


def _precise_seek_values(source_in_sec: float) -> tuple[float, float]:
    start = max(0.0, float(source_in_sec))
    seek_back = max(0.0, start - 2.0)
    delta = max(0.0, start - seek_back)
    return seek_back, delta


def _append_precise_seek_input(
    args: list[str],
    source: Path,
    source_in_sec: float,
) -> None:
    seek_back, delta = _precise_seek_values(source_in_sec)
    args.extend(
        [
            "-ss",
            f"{seek_back:.6f}",
            "-i",
            str(source),
            "-ss",
            f"{delta:.6f}",
        ]
    )


def _libx264_retry_args(*, fill_bitrate: bool = False) -> list[str]:
    args = [
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
    ]
    if fill_bitrate:
        # Ultra-simple synthetic frames can compress below the minimum
        # density without this constant-rate filler; content is untouched.
        args.extend(
            [
                "-b:v",
                "240k",
                "-minrate",
                "240k",
                "-maxrate",
                "240k",
                "-bufsize",
                "480k",
                "-x264-params",
                "filler=1",
            ]
        )
    args.append("-pix_fmt")
    args.append("yuv420p")
    return args


def _require_verified_prepared_clip(
    path: Path,
    expected_duration_sec: float,
) -> None:
    ok, reason = _verify_prepared_mkv(path, expected_duration_sec)
    if not ok:
        raise RuntimeError(f"short_prepared_clip_corrupt:{reason}")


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
    border_color: str = "",
    border_thickness: int = 0,
    border_outer_color: str = "",
    border_outer_thickness: int = 0,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _short_prepared_cache_path(
        source_video,
        operation="screen_split_clip",
        suffix=".mkv",
        params={
            "source_in_sec": round(float(source_in_sec), 6),
            "duration_sec": round(float(duration_sec), 6),
            "crop_rect": [int(value) for value in crop_rect],
            "target_width": int(target_width),
            "bottom_h": int(bottom_h),
            "fps": round(float(fps), 6),
            "border_color": str(border_color),
            "border_thickness": int(border_thickness),
            "border_outer_color": str(border_outer_color),
            "border_outer_thickness": int(border_outer_thickness),
        },
        shared_cache_dir=shared_cache_dir,
    )
    return _prepare_cached_short_artifact(
        cache_path,
        dest_mkv,
        suffix=".mkv",
        build_fn=lambda target: _build_screen_split_clip(
            source_video,
            Path(target),
            source_in_sec=source_in_sec,
            duration_sec=duration_sec,
            crop_rect=crop_rect,
            target_width=target_width,
            bottom_h=bottom_h,
            fps=fps,
            border_color=border_color,
            border_thickness=border_thickness,
            border_outer_color=border_outer_color,
            border_outer_thickness=border_outer_thickness,
        ),
    )


def _build_screen_split_clip(
    source_video: Path,
    dest_mkv: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    crop_rect: tuple[int, int, int, int],
    target_width: int,
    bottom_h: int,
    fps: float,
    border_color: str = "",
    border_thickness: int = 0,
    border_outer_color: str = "",
    border_outer_thickness: int = 0,
) -> Path:
    """Extract a cropped clip and verify integrity with precise-seek retry."""
    dest_mkv.parent.mkdir(parents=True, exist_ok=True)
    crop_w, crop_h, crop_x, crop_y = crop_rect
    prepare_sec = max(0.0, float(duration_sec)) + 0.12
    graph_parts = [
        f"crop={int(crop_w)}:{int(crop_h)}:{int(crop_x)}:{int(crop_y)}",
        f"scale={int(target_width)}:{int(bottom_h)}:flags=lanczos",
        "setsar=1",
        f"fps={float(fps):.6f}",
    ]
    if border_color and int(border_thickness) > 0:
        graph_parts.append(
            "drawbox=x=0:y=0:w=iw:h=ih:"
            f"color={_ffmpeg_drawbox_color(border_color, 0.95)}:"
            f"t={int(border_thickness)}"
        )
    if border_outer_color and int(border_outer_thickness) > 0:
        graph_parts.append(
            "drawbox=x=0:y=0:w=iw:h=ih:"
            f"color={_ffmpeg_drawbox_color(border_outer_color, 0.70)}:"
            f"t={int(border_outer_thickness)}"
        )
    graph_parts.append("format=yuv420p")
    graph = ",".join(graph_parts)

    def _encode(*, precise: bool, output: Path) -> None:
        args: list[str] = [find_ffmpeg(), "-y"]
        if precise:
            _append_precise_seek_input(args, source_video, source_in_sec)
        else:
            args.extend(
                [
                    "-ss",
                    f"{max(0.0, float(source_in_sec)):.6f}",
                    "-i",
                    str(source_video),
                ]
            )
        args.extend(["-vf", graph, "-an", "-t", f"{prepare_sec:.6f}"])
        if precise:
            args.extend(_libx264_retry_args(fill_bitrate=True))
        else:
            args.extend(_preview_video_encoder_args())
        args.extend(
            [
                "-metadata:s:v:0",
                "rotate=0",
                str(output),
            ]
        )
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="short_screen_split_clip",
        )

    temporary = dest_mkv.with_name(
        f"{dest_mkv.stem}.tmp.{uuid4().hex}{dest_mkv.suffix}"
    )
    final_path = dest_mkv
    try:
        try:
            _encode(precise=False, output=temporary)
            final_path, _warning = atomic_replace_with_lock_fallback(
                temporary,
                dest_mkv,
            )
        except CoreMediaError as exc:
            raise ValueError("invalid_screen_split_clip") from exc
        ok, _reason = _verify_prepared_mkv(final_path, duration_sec)
        if not ok:
            retry_temporary = dest_mkv.with_name(
                f"{dest_mkv.stem}.tmp.{uuid4().hex}{dest_mkv.suffix}"
            )
            try:
                try:
                    _encode(precise=True, output=retry_temporary)
                    final_path, _warning = atomic_replace_with_lock_fallback(
                        retry_temporary,
                        dest_mkv,
                    )
                except CoreMediaError as exc:
                    raise ValueError("invalid_screen_split_clip") from exc
            finally:
                retry_temporary.unlink(missing_ok=True)
            ok, reason = _verify_prepared_mkv(final_path, duration_sec)
            if not ok:
                raise RuntimeError(f"short_prepared_clip_corrupt:{reason}")
    finally:
        temporary.unlink(missing_ok=True)
    return final_path.resolve()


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
    max_loops: int | None = None,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _short_prepared_cache_path(
        source_media,
        operation="bottom_cover_clip",
        suffix=".mkv",
        params={
            "target_width": int(target_width),
            "target_height": int(target_height),
            "duration_sec": round(float(duration_sec), 6),
            "fps": round(float(fps), 6),
            "motion_index": int(motion_index),
            "source_in_sec": round(float(source_in_sec), 6),
            "max_loops": (
                None if max_loops is None else int(max_loops)
            ),
        },
        shared_cache_dir=shared_cache_dir,
    )
    return _prepare_cached_short_artifact(
        cache_path,
        dest_mkv,
        suffix=".mkv",
        build_fn=lambda target: _build_bottom_cover_clip(
            source_media,
            Path(target),
            target_width=target_width,
            target_height=target_height,
            duration_sec=duration_sec,
            fps=fps,
            motion_index=motion_index,
            source_in_sec=source_in_sec,
            max_loops=max_loops,
        ),
    )


def _build_bottom_cover_clip(
    source_media: Path,
    dest_mkv: Path,
    *,
    target_width: int,
    target_height: int,
    duration_sec: float,
    fps: float,
    motion_index: int,
    source_in_sec: float = 0.0,
    max_loops: int | None = None,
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
    motion = ("zoom_in", "zoom_out", "pan_left", "pan_right")[int(motion_index) % 4]
    total_frames = 1
    source_in = 0.0
    loop_count = max(1, int(max_loops)) if max_loops is not None else 1
    tpad_filter = ""
    available_duration = 0.0
    if suffix in _IMAGE_EXTENSIONS:
        try:
            with Image.open(source_media) as image:
                image.load()
                oriented = ImageOps.exif_transpose(image)
                source_width, source_height = oriented.size
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("invalid_bottom_media") from exc
        motion_duration = prepare_sec
        total_frames = max(1, int(ceil(prepare_sec * frame_rate)))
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
        if max_loops is not None:
            motion_duration = prepare_sec
            looped_capacity = max(0.05, available_duration) * loop_count
            if looped_capacity < prepare_sec - 1e-6:
                tpad_filter = (
                    f"tpad=stop_mode=clone:stop_duration={prepare_sec:.6f}"
                )
        else:
            motion_duration = min(prepare_sec, max(0.1, available_duration))
        scale_factor = 1.10
    else:
        raise ValueError("invalid_bottom_media")

    pre_w = _even_ceil(width * scale_factor)
    pre_h = _even_ceil(height * scale_factor)
    target_aspect = width / height
    source_aspect = source_width / max(1, source_height)
    if source_aspect < target_aspect and motion in {"pan_left", "pan_right"}:
        motion = "pan_up" if motion == "pan_left" else "pan_down"
    scale_prefix = f"scale={pre_w}:{pre_h}:force_original_aspect_ratio=increase"
    if motion in {"zoom_in", "zoom_out"}:
        motion_denom = max(1, int(round(motion_duration * frame_rate)) - 1)
        if motion == "zoom_in":
            zoom_expr = f"1+0.10*on/{motion_denom}"
        else:
            zoom_expr = f"max(1.0,1.10-0.10*on/{motion_denom})"
        zoom_prefix = f"{scale_prefix},crop={pre_w}:{pre_h}"
        if tpad_filter:
            zoom_prefix += f",{tpad_filter}"
        graph = (
            f"{zoom_prefix},"
            f"zoompan=z='{zoom_expr}':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={frame_rate:.6f},"
            "setsar=1,format=yuv420p"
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
        pan_prefix = (
            f"{scale_prefix},"
            f"crop={width}:{height}:x='{pan_x}':y='{pan_y}'"
        )
        if tpad_filter:
            pan_prefix += f",{tpad_filter}"
        graph = (
            f"{pan_prefix},"
            f"setsar=1,fps={frame_rate:.6f},format=yuv420p"
        )

    dest_mkv.parent.mkdir(parents=True, exist_ok=True)
    expected_duration = (
        prepare_sec
        if suffix in _IMAGE_EXTENSIONS or max_loops is not None
        else max(0.0, min(prepare_sec, available_duration))
    )

    def _encode(*, precise: bool, output: Path) -> None:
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
            if max_loops is not None and loop_count > 1:
                args += ["-stream_loop", str(loop_count - 1)]
            if precise:
                _append_precise_seek_input(args, source_media, source_in)
            else:
                if source_in > 0.0:
                    args += ["-ss", f"{source_in:.6f}"]
                args += ["-i", str(source_media)]
            args += [
                "-vf",
                graph,
                "-t",
                f"{prepare_sec:.6f}",
            ]
        args.append("-an")
        if precise:
            args.extend(_libx264_retry_args(fill_bitrate=True))
        else:
            args.extend(_preview_video_encoder_args())
        args += [
            "-metadata:s:v:0",
            "rotate=0",
            str(output),
        ]
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="short_bottom_cover_clip",
        )

    temporary = dest_mkv.with_name(
        f"{dest_mkv.stem}.tmp.{uuid4().hex}{dest_mkv.suffix}"
    )
    try:
        try:
            _encode(precise=False, output=temporary)
            temporary.replace(dest_mkv)
        except CoreMediaError as exc:
            raise ValueError("invalid_bottom_media") from exc
        ok, _reason = _verify_prepared_mkv(dest_mkv, expected_duration)
        if not ok:
            retry_temporary = dest_mkv.with_name(
                f"{dest_mkv.stem}.tmp.{uuid4().hex}{dest_mkv.suffix}"
            )
            try:
                try:
                    _encode(precise=True, output=retry_temporary)
                    retry_temporary.replace(dest_mkv)
                except CoreMediaError as exc:
                    raise ValueError("invalid_bottom_media") from exc
            finally:
                retry_temporary.unlink(missing_ok=True)
            ok, reason = _verify_prepared_mkv(dest_mkv, expected_duration)
            if not ok:
                raise RuntimeError(f"short_prepared_clip_corrupt:{reason}")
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


def _even_round(value: float) -> int:
    number = max(2, int(round(float(value))))
    return number if number % 2 == 0 else number + 1


def _closer_split_presenter_crop(
    *,
    source_width: int,
    source_height: int,
    target_width: int,
    top_h: int,
    cx: float,
    cy: float,
    bw: float = FALLBACK_BOX_W_NORM,
    bh: float = FALLBACK_BOX_H_NORM,
) -> KdenliveCropSpec:
    """Closer presenter crop (1080:960) centered on the face point."""
    sw = max(2, int(source_width))
    sh = max(2, int(source_height))
    tw = max(2, int(target_width))
    th = max(2, int(top_h))
    ratio = float(tw) / float(th)
    if (
        sw == 1920
        and sh == 1080
        and abs(ratio - (1080.0 / 960.0)) <= 0.01
    ):
        desired_h = 840.0
    else:
        desired_h = float(min(sh, _even_round(sh * 0.78)))
    center_x = min(1.0, max(0.0, float(cx)))
    center_y = min(1.0, max(0.0, float(cy)))
    anchor = face_anchor_from_box(
        center_x,
        center_y,
        float(bw) if math.isfinite(float(bw)) and float(bw) > 0 else FALLBACK_BOX_W_NORM,
        float(bh) if math.isfinite(float(bh)) and float(bh) > 0 else FALLBACK_BOX_H_NORM,
    )
    _x0, _y0, _cover_w, cover_h = compute_cover_crop_box(
        sw,
        sh,
        tw,
        th,
        anchor,
        target_eye_y_ratio=0.42,
        zoom=1.0,
    )
    zoom = max(1.0, float(cover_h) / max(2.0, desired_h))
    crop_x, crop_y, crop_w, crop_h = compute_cover_crop_box(
        sw,
        sh,
        tw,
        th,
        anchor,
        target_eye_y_ratio=0.42,
        zoom=zoom,
    )
    return KdenliveCropSpec(
        left=int(crop_x),
        top=int(crop_y),
        right=max(0, sw - int(crop_x) - int(crop_w)),
        bottom=max(0, sh - int(crop_y) - int(crop_h)),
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
        candidates.append(_resolve_path(original_job_dir, original_job.audio_envelope_path))
    candidates.append(find_project_file(original_job_dir, "state", "edited_audio_envelope.json"))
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
    sliced = envelope.model_copy(update={"rms_db_10ms": envelope.rms_db_10ms[start_bin:end_bin]})
    dest = state_dir / "edited_audio_envelope.json"
    write_json_atomic(dest, sliced)
    return str(dest.resolve())


def _extract_audio_window_rms_bins(
    media_path: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    state_dir: Path,
) -> list[float]:
    if not media_path.is_file() or duration_sec <= 0.0:
        return []
    temp_wav = state_dir / f".audio_envelope_{uuid4().hex}.wav"
    seek_back = max(0.0, float(source_in_sec) - 2.0)
    delta = max(0.0, float(source_in_sec) - seek_back)
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-ss",
                f"{seek_back:.6f}",
                "-i",
                str(media_path),
                "-ss",
                f"{delta:.6f}",
                "-t",
                f"{max(0.01, float(duration_sec)):.6f}",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(temp_wav),
            ],
            timeout=120.0,
            stage="short_audio_envelope",
        )
        audio, sample_rate = read_wav_mono_float32(temp_wav)
    except (CoreMediaError, OSError, ValueError):
        return []
    finally:
        temp_wav.unlink(missing_ok=True)
    frame_len = max(1, int(round(float(sample_rate) * 0.010)))
    usable = (int(audio.size) // frame_len) * frame_len
    if usable <= 0:
        return []
    frames = np.asarray(audio[:usable], dtype=np.float64).reshape(-1, frame_len)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -80.0)
    return [round(float(value), 3) for value in db]


def _generate_short_audio_envelope(
    *,
    source_video: Path,
    sliced_base: BaseTimeline,
    state_dir: Path,
) -> str:
    """Build ``edited_audio_envelope.json`` for Shorts without a parent one."""
    state_dir.mkdir(parents=True, exist_ok=True)
    fps = sliced_base.profile.fps_num / max(1, sliced_base.profile.fps_den)
    duration = max(0.0, float(sliced_base.edited_duration_sec))
    total_bins = max(0, int(round(duration * 100.0)))
    bins: list[float] = [-80.0] * total_bins
    assets = {asset.asset_id: asset for asset in sliced_base.assets}
    clips: list[KdenliveClipItem] = []
    for track in sliced_base.tracks:
        if track.kind == "audio":
            clips.extend(track.clips)
    if not clips:
        for track in sliced_base.tracks:
            if track.kind == "video":
                clips.extend(track.clips)
        if len(clips) > 1:
            clips = [
                max(
                    clips,
                    key=lambda clip: clip.timeline_in_frame
                    + clip.duration_frames / 2,
                )
            ]
    has_audio_cache: dict[str, bool] = {}
    for clip in sorted(clips, key=lambda item: item.timeline_in_frame):
        asset = assets.get(clip.asset_id)
        raw_path = str(getattr(asset, "path", "") or "").strip()
        media = Path(raw_path).expanduser() if raw_path else source_video
        if not media.is_absolute():
            media = source_video.parent / media
        if not media.is_file():
            media = source_video
        cache_key = str(media)
        if cache_key not in has_audio_cache:
            try:
                has_audio_cache[cache_key] = bool(probe_media(media).has_audio)
            except (CoreMediaError, OSError, ValueError):
                has_audio_cache[cache_key] = False
        if not has_audio_cache[cache_key]:
            continue
        clip_bins = _extract_audio_window_rms_bins(
            media,
            source_in_sec=clip.source_in_frame / max(1e-9, fps),
            duration_sec=clip.duration_frames / max(1e-9, fps),
            state_dir=state_dir,
        )
        if not clip_bins:
            continue
        start_bin = int(round((clip.timeline_in_frame / max(1e-9, fps)) * 100.0))
        if total_bins <= 0:
            bins.extend(clip_bins)
            total_bins = len(bins)
            continue
        for offset, value in enumerate(clip_bins):
            index = start_bin + offset
            if 0 <= index < total_bins:
                bins[index] = value
    valid = [value for value in bins if value > -75.0]
    if not bins:
        noise_floor = -55.0
    elif not valid:
        noise_floor = -65.0
    else:
        percentile = float(np.percentile(np.asarray(valid, dtype=np.float64), 8))
        noise_floor = max(-65.0, min(percentile, -45.0))
    envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=round(float(noise_floor), 3),
        rms_db_10ms=bins,
    )
    dest = state_dir / "edited_audio_envelope.json"
    write_json_atomic(dest, envelope)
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
        candidates.append(_resolve_path(original_job_dir, original_job.cut_aligned_words_path))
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
        payload = json.loads(source_path.read_text(encoding="utf-8-sig"))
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
        return item_end > float(start_sec) - 1.0 and (item_start < float(end_sec) + 1.0)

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
                    float(start_sample) / _ALIGNED_SAMPLE_RATE - float(start_sec),
                ),
                6,
            ),
            "edited_end_sec": round(
                max(
                    0.0,
                    float(end_sample) / _ALIGNED_SAMPLE_RATE - float(start_sec),
                ),
                6,
            ),
        }

    def _filter_value(value: object) -> Any:
        if isinstance(value, dict) and isinstance(value.get("entries"), list):
            kept = [_with_relative_times(item) for item in value["entries"] if _keep(item)]
            return {**value, "entries": kept}
        if isinstance(value, list):
            return [_with_relative_times(item) for item in value if _keep(item)]
        return value

    entries = payload.get("entries")
    if isinstance(entries, dict):
        filtered_entries = {str(key): _filter_value(value) for key, value in entries.items()}
        out_payload: dict[str, Any] = {
            **payload,
            "entries": filtered_entries,
        }
        has_items = any(
            (isinstance(value, list) and bool(value))
            or (isinstance(value, dict) and bool(value.get("entries")))
            for value in filtered_entries.values()
        )
    else:
        filtered_entries = {
            str(key): _filter_value(value) for key, value in payload.items() if key != "version"
        }
        out_payload = filtered_entries
        if isinstance(payload.get("version"), str):
            out_payload = {
                "version": payload["version"],
                **filtered_entries,
            }
        has_items = any(
            isinstance(value, list) and bool(value) for value in filtered_entries.values()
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
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _short_prepared_cache_path(
        source,
        operation="bottom_image_blurbg",
        suffix=".png",
        params={"width": int(width), "height": int(height)},
        shared_cache_dir=shared_cache_dir,
    )
    return _prepare_cached_short_artifact(
        cache_path,
        dest,
        suffix=".png",
        build_fn=lambda target: _build_bottom_image_blurbg(
            source,
            Path(target),
            width=width,
            height=height,
        ),
    )


def _build_bottom_image_blurbg(
    source: Path,
    dest: Path,
    *,
    width: int,
    height: int,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}.png")
    try:
        with Image.open(source) as image:
            image.load()
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            target_size = (int(width), int(height))
            background = ImageOps.fit(rgb, target_size, method=Image.LANCZOS)
            background = background.filter(ImageFilter.GaussianBlur(radius=24))
            background = ImageEnhance.Brightness(background).enhance(0.65)
            foreground = ImageOps.contain(rgb, target_size, method=Image.LANCZOS)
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
    shared_cache_dir: str | Path | None = None,
) -> Path:
    cache_path = _short_prepared_cache_path(
        source,
        operation="bottom_video_blurbg",
        suffix=".mkv",
        params={
            "width": int(width),
            "height": int(height),
            "start_sec": round(float(start_sec), 6),
            "duration_sec": round(float(duration_sec), 6),
        },
        shared_cache_dir=shared_cache_dir,
    )
    return _prepare_cached_short_artifact(
        cache_path,
        dest,
        suffix=".mkv",
        build_fn=lambda target: _build_bottom_video_blurbg(
            source,
            Path(target),
            width=width,
            height=height,
            start_sec=start_sec,
            duration_sec=duration_sec,
            probe=probe,
        ),
    )


def _build_bottom_video_blurbg(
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
    graph = (
        "[0:v]split=2[a][b];"
        f"[a]scale={int(width)}:{int(height)}:"
        "force_original_aspect_ratio=increase,"
        f"crop={int(width)}:{int(height)},setsar=1,gblur=sigma=20,"
        "eq=brightness=-0.3[bg];"
        f"[b]scale={int(width)}:{int(height)}:"
        "force_original_aspect_ratio=decrease,setsar=1[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]"
    )
    needs_loop = (
        float(probe.duration_sec) < float(start_sec) + float(duration_sec)
    )

    def _encode(*, precise: bool, output: Path) -> None:
        args: list[str] = [find_ffmpeg(), "-y"]
        if needs_loop:
            args += ["-stream_loop", "-1"]
        if precise:
            _append_precise_seek_input(args, source, start_sec)
            args += ["-t", f"{float(duration_sec):.6f}"]
        else:
            args += [
                "-ss",
                f"{max(0.0, float(start_sec)):.6f}",
                "-t",
                f"{float(duration_sec):.6f}",
                "-i",
                str(source),
            ]
        args += [
            "-filter_complex",
            graph,
            "-map",
            "[v]",
            "-an",
        ]
        if precise:
            args.extend(_libx264_retry_args(fill_bitrate=True))
        else:
            args.extend(_preview_video_encoder_args())
        args.append(str(output))
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="shorts_bottom_blur_bg",
        )

    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}")
    try:
        try:
            _encode(precise=False, output=temporary)
            temporary.replace(dest)
        except CoreMediaError as exc:
            raise ValueError("invalid_bottom_media") from exc
        ok, _reason = _verify_prepared_mkv(dest, float(duration_sec))
        if not ok:
            retry_temporary = dest.with_name(
                f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}"
            )
            try:
                try:
                    _encode(precise=True, output=retry_temporary)
                    retry_temporary.replace(dest)
                except CoreMediaError as exc:
                    raise ValueError("invalid_bottom_media") from exc
            finally:
                retry_temporary.unlink(missing_ok=True)
            ok, reason = _verify_prepared_mkv(dest, float(duration_sec))
            if not ok:
                raise RuntimeError(f"short_prepared_clip_corrupt:{reason}")
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _sanitize_name(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-_")
    return cleaned or "short_01"


def _load_scene_map_for_job(
    job: JobState | None,
    job_path: Path,
) -> SceneMap | None:
    """Load scene map from the job or standard project locations."""
    if job is not None:
        scene_map = load_scene_map(job)
        if scene_map is not None:
            return scene_map
        raw_scene_path = str(getattr(job, "scene_map_path", "") or "").strip()
        if raw_scene_path:
            direct = Path(raw_scene_path).expanduser()
            candidates = [direct] if direct.is_absolute() else [
                job_path.resolve().parent / direct,
                job_path.resolve().parent.parent / direct,
            ]
            for candidate in candidates:
                if not candidate.is_file():
                    continue
                scene_map = load_scene_map(candidate)
                if scene_map is not None:
                    return scene_map
    roots: list[Path] = []
    if job is not None and str(job.project_dir or "").strip():
        roots.append(Path(job.project_dir).expanduser())
    roots.extend(
        [
            job_path.resolve().parent,
            job_path.resolve().parent.parent,
        ]
    )
    seen: set[Path] = set()
    for root in roots:
        for candidate in (
            root / "_dados" / "state" / "scene_map.json",
            root / "scene_map.json",
        ):
            resolved = candidate.resolve() if candidate.exists() else candidate
            if resolved in seen or not candidate.is_file():
                continue
            seen.add(resolved)
            scene_map = load_scene_map(candidate)
            if scene_map is not None:
                return scene_map
    return None


def _weighted_median_x(
    samples: list[tuple[float, float]],
) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples, key=lambda item: item[0])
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


def _scene_map_speaker_x(
    scene_map: SceneMap | None,
    *,
    start_sec: float,
    end_sec: float,
) -> float | None:
    """Window overlap-weighted speaker X, or the global dominant fallback."""
    if scene_map is None:
        return None
    samples: list[tuple[float, float]] = []
    for segment in scene_map.segments:
        overlap = max(
            0.0,
            min(float(end_sec), float(segment.end_sec))
            - max(float(start_sec), float(segment.start_sec)),
        )
        if (
            overlap <= 0.0
            or not segment.has_face
            or segment.is_screen_recording
        ):
            continue
        samples.append((float(segment.cx), overlap))
    weighted = _weighted_median_x(samples)
    if weighted is not None:
        return round(min(1.0, max(0.0, weighted)), 6)
    if scene_map.dominant_speaker_x is not None:
        return round(
            min(1.0, max(0.0, float(scene_map.dominant_speaker_x))),
            6,
        )
    return None


def _scene_map_segment_cx(
    scene_map: SceneMap | None,
    *,
    start_sec: float,
    end_sec: float,
    fallback: float,
) -> float:
    """Overlap-weighted scene-map speaker X for one clip window."""
    if scene_map is None or end_sec <= start_sec:
        return fallback
    samples: list[tuple[float, float]] = []
    for segment in scene_map.segments:
        overlap = max(
            0.0,
            min(float(end_sec), float(segment.end_sec))
            - max(float(start_sec), float(segment.start_sec)),
        )
        if overlap <= 0.0:
            continue
        samples.append((float(segment.cx), overlap))
    weighted = _weighted_median_x(samples)
    if weighted is None:
        return fallback
    return round(min(1.0, max(0.0, weighted)), 6)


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
        dominant_hint = (
            float(scene_map.dominant_speaker_x)
            if scene_map.dominant_speaker_x is not None
            else None
        )
        suggested_hint = (
            float(segment.cx)
            if segment.has_face
            else (dominant_hint if dominant_hint is not None else 0.5)
        )
        tracking.append(
            {
                "segment_index": index,
                "start_sec": round(overlap_start - float(start_sec), 6),
                "end_sec": round(overlap_end - float(start_sec), 6),
                "tracking_method": "scene_map",
                "tracking_mode": "face" if segment.has_face else "center",
                "tracking_reason": (
                    "haar_frontal"
                    if segment.has_face
                    else "static_frame_center"
                ),
                "reason": "scene_map_reuse",
                "frames_decoded": 1 if segment.has_face else 0,
                "mean_luma": 0.0,
                "suggested_speaker_x_hint": round(suggested_hint, 3),
                "manual_hint": (
                    ""
                    if segment.has_face
                    else manual_hint_for_tracking("centered_fallback")
                ),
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
    for token, _count in sorted(words.items(), key=lambda item: (-item[1], item[0]))[:4]:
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


def _normalize_bottom_clip_durations(
    clips: list[KdenliveClipItem],
    assets: list[Any],
    *,
    short_frames: int,
    min_frames: int,
) -> list[KdenliveClipItem]:
    """Eliminate sub-second bottom clips by absorbing/redistributing tails."""
    if not clips:
        return []
    capacity = {
        str(asset.asset_id): int(getattr(asset, "duration_frames", 0) or 0)
        for asset in assets
    }
    result = [clip.model_copy() for clip in clips]
    changed = True
    guard = 0
    max_guard = max(4, len(result) * 4)
    while changed and guard < max_guard:
        changed = False
        guard += 1
        for index, clip in enumerate(result):
            if clip.duration_frames >= min_frames:
                continue
            if len(result) == 1:
                continue
            if index > 0:
                previous = result[index - 1]
                total = previous.duration_frames + clip.duration_frames
                if capacity.get(previous.asset_id, 0) >= total:
                    result[index - 1] = previous.model_copy(
                        update={"duration_frames": total}
                    )
                    del result[index]
                    changed = True
                    break
                if (
                    total >= 2 * min_frames
                    and capacity.get(previous.asset_id, 0) >= total - min_frames
                    and capacity.get(clip.asset_id, 0) >= min_frames
                ):
                    previous_duration = total - min_frames
                    result[index - 1] = previous.model_copy(
                        update={"duration_frames": previous_duration}
                    )
                    result[index] = clip.model_copy(
                        update={
                            "timeline_in_frame": (
                                previous.timeline_in_frame + previous_duration
                            ),
                            "duration_frames": min_frames,
                        }
                    )
                    changed = True
                    break
            if index + 1 < len(result):
                following = result[index + 1]
                total = clip.duration_frames + following.duration_frames
                if capacity.get(following.asset_id, 0) >= total:
                    result[index + 1] = following.model_copy(
                        update={
                            "timeline_in_frame": clip.timeline_in_frame,
                            "duration_frames": total,
                        }
                    )
                    del result[index]
                    changed = True
                    break
                if (
                    total >= 2 * min_frames
                    and capacity.get(clip.asset_id, 0) >= min_frames
                    and capacity.get(following.asset_id, 0) >= total - min_frames
                ):
                    following_duration = total - min_frames
                    result[index] = clip.model_copy(
                        update={"duration_frames": min_frames}
                    )
                    result[index + 1] = following.model_copy(
                        update={
                            "timeline_in_frame": (
                                clip.timeline_in_frame + min_frames
                            ),
                            "duration_frames": following_duration,
                        }
                    )
                    changed = True
                    break
            if index > 0:
                previous = result[index - 1]
                total = previous.duration_frames + clip.duration_frames
                result[index - 1] = previous.model_copy(
                    update={"duration_frames": total}
                )
                del result[index]
                changed = True
                break
            if index + 1 < len(result):
                following = result[index + 1]
                total = clip.duration_frames + following.duration_frames
                result[index + 1] = following.model_copy(
                    update={
                        "timeline_in_frame": clip.timeline_in_frame,
                        "duration_frames": total,
                    }
                )
                del result[index]
                changed = True
                break
    cursor = 0
    normalized: list[KdenliveClipItem] = []
    for clip in result:
        normalized.append(
            clip.model_copy(update={"timeline_in_frame": cursor})
        )
        cursor += clip.duration_frames
    if normalized and cursor != int(short_frames):
        last = normalized[-1]
        delta = int(short_frames) - cursor
        if last.duration_frames + delta > 0:
            normalized[-1] = last.model_copy(
                update={"duration_frames": last.duration_frames + delta}
            )
    return normalized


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
    source_paths_out: dict[str, Path] | None = None,
    shared_cache_dir: str | Path | None = None,
) -> tuple[list[Any], list[KdenliveClipItem], list[Path]]:
    """Rotate bottom media items round-robin with at most 3 loops each.

    ``window_sec=None`` picks a proportional window
    (``min(6, max(4, duration / len(paths)))``). Each path is
    prepared at most once; after every path reaches 3 occurrences a
    single extended/frozen tail clip fills the remainder. Paths never
    shown are returned as ``unused_paths``.
    """
    fps = profile.fps_num / max(1, profile.fps_den)
    if not paths:
        return [], [], []
    if window_sec is None:
        duration_sec = short_frames / max(1.0, fps)
        window_sec = min(
            6.0,
            max(4.0, duration_sec / max(1, len(paths))),
        )
    window_frames = max(1, int(round(float(window_sec) * fps)))
    prepared: dict[Path, dict[str, Any]] = {}
    occurrences: dict[Path, int] = {path: 0 for path in paths}
    extension_assets: list[Any] = []
    clips: list[KdenliveClipItem] = []
    cursor = 0
    next_index = 0
    max_occurrences = 3
    if short_frames < int(round(2.0 * fps)):
        min_clip_frames = 1
    else:
        min_clip_frames = max(
            2,
            int(ceil(_SHORT_MIN_V2_TAIL_SEC * fps - 1e-9)),
        )
    used_paths: set[Path] = set()

    def _prepare_path(
        item: tuple[int, Path],
    ) -> tuple[Path, dict[str, Any], list[str]]:
        index, path = item
        local_warnings: list[str] = []
        entry = _prepare_rotating_asset(
            path,
            index=index,
            clean_name=clean_name,
            output=output,
            profile=profile,
            target_width=int(target_width),
            bottom_h=int(bottom_h),
            fit_mode=fit_mode,
            short_frames=short_frames,
            duration_sec=window_frames / max(1e-6, fps),
            warnings_out=local_warnings,
            shared_cache_dir=shared_cache_dir,
        )
        return path, entry, local_warnings

    indexed_paths = list(enumerate(paths))
    if len(indexed_paths) <= 1:
        prepared_results = (
            [_prepare_path(indexed_paths[0])] if indexed_paths else []
        )
    else:
        try:
            _nvenc_active = bool(probe_nvenc().available)
        except Exception:  # noqa: BLE001 - CPU fallback concurrency
            _nvenc_active = False
        _worker_cap = (
            2 if _nvenc_active else max(1, min(4, os.cpu_count() or 1))
        )
        prepared_results = run_parallel_ordered(
            indexed_paths,
            _prepare_path,
            limit=max(1, min(_worker_cap, len(indexed_paths))),
        )
    for path, entry, local_warnings in prepared_results:
        prepared[path] = entry
        if source_paths_out is not None:
            source_paths_out[str(entry["asset_id"])] = path
        if warnings_out is not None:
            for warning in local_warnings:
                if warning not in warnings_out:
                    warnings_out.append(warning)

    def _append_clip(entry: dict[str, Any], take: int) -> None:
        keyframes = _slot_motion_keyframes(
            len(clips),
            slot_x=0,
            slot_y=int(top_h),
            slot_w=int(target_width),
            slot_h=int(bottom_h),
            duration_frames=int(take),
            fps=fps,
        )
        clips.append(
            KdenliveClipItem(
                asset_id=entry["asset_id"],
                timeline_in_frame=cursor,
                source_in_frame=(
                    0
                    if entry["kind"] == "image"
                    else int(entry.get("source_in_frame", 0))
                ),
                duration_frames=take,
                av_group_key=f"{clean_name}_bottom",
                crop=entry.get("crop"),
                transform_keyframes=keyframes,
            )
        )

    while cursor < short_frames:
        remaining = int(short_frames) - cursor
        chosen: int | None = None
        for offset in range(len(paths)):
            candidate = (next_index + offset) % len(paths)
            if occurrences.get(paths[candidate], 0) < max_occurrences:
                chosen = candidate
                next_index = (candidate + 1) % len(paths)
                break
        if chosen is None:
            if (
                warnings_out is not None
                and "short_bottom_media_loop_capped" not in warnings_out
            ):
                warnings_out.append("short_bottom_media_loop_capped")
            last_path = paths[(next_index - 1) % len(paths)]
            extension_index = (
                len(paths) + len(prepared) + len(extension_assets) + 1
            )
            extension_entry = _prepare_rotating_asset(
                last_path,
                index=extension_index,
                clean_name=clean_name,
                output=output,
                profile=profile,
                target_width=int(target_width),
                bottom_h=int(bottom_h),
                fit_mode=fit_mode,
                short_frames=short_frames,
                duration_sec=max(remaining, min_clip_frames)
                / max(1e-6, fps),
                warnings_out=warnings_out,
                max_loops=3,
                shared_cache_dir=shared_cache_dir,
            )
            extension_assets.append(extension_entry["asset"])
            if source_paths_out is not None:
                source_paths_out[str(extension_entry["asset_id"])] = last_path
            usable = remaining
            if extension_entry["kind"] != "image":
                usable = int(extension_entry.get("usable_frames") or remaining)
            take = max(1, min(usable, remaining))
            _append_clip(extension_entry, take)
            cursor += take
            if cursor >= int(short_frames):
                break
            continue
        path = paths[chosen]
        entry = prepared[path]
        if entry["kind"] == "image":
            take = min(window_frames, remaining)
        else:
            usable = int(entry.get("usable_frames") or window_frames)
            take = min(window_frames, usable, remaining)
        if take <= 0:
            break
        used_paths.add(path)
        _append_clip(entry, take)
        cursor += take
        occurrences[path] = occurrences.get(path, 0) + 1
    final_assets = [
        prepared[path]["asset"] for path in paths if path in used_paths
    ] + extension_assets
    clips = _normalize_bottom_clip_durations(
        clips,
        final_assets,
        short_frames=int(short_frames),
        min_frames=min_clip_frames,
    )
    unused_paths = [path for path in paths if path not in used_paths]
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
            if min(end_sec, float(segment.end_sec)) > max(start_sec, float(segment.start_sec))
        ]
        candidates = [segment for segment in overlapping if segment.in_corner]
        if not candidates:
            candidates = [
                segment
                for segment in overlapping
                if segment.is_screen_recording and segment.has_face
            ]
        if candidates:
            return (
                float(statistics.median(float(segment.cx) for segment in candidates)),
                float(statistics.median(float(segment.cy) for segment in candidates)),
                float(statistics.median(float(segment.bw) for segment in candidates)),
                float(statistics.median(float(segment.bh) for segment in candidates)),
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
            min(end_sec, float(segment.end_sec)) - max(start_sec, float(segment.start_sec)),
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
        f"crop={width}:{height},setsar=1,format=yuv420p"
    )
    try:
        expected_duration = float(probe_media(source).duration_sec)
    except (CoreMediaError, OSError, ValueError):
        expected_duration = 0.0

    def _encode(*, retry: bool, output: Path) -> None:
        args: list[str] = [
            find_ffmpeg(),
            "-y",
            "-i",
            str(source),
            "-vf",
            graph,
            "-an",
        ]
        if retry:
            args.extend(_libx264_retry_args(fill_bitrate=True))
        else:
            args.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                ]
            )
        args.extend(
            [
                "-metadata:s:v:0",
                "rotate=0",
                str(output),
            ]
        )
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="short_bottom_autorotate",
        )

    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}")
    try:
        _encode(retry=False, output=temporary)
        temporary.replace(dest)
        ok, _reason = _verify_prepared_mkv(dest, expected_duration)
        if not ok:
            retry_temporary = dest.with_name(
                f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}"
            )
            try:
                _encode(retry=True, output=retry_temporary)
                retry_temporary.replace(dest)
            finally:
                retry_temporary.unlink(missing_ok=True)
            ok, reason = _verify_prepared_mkv(dest, expected_duration)
            if not ok:
                raise RuntimeError(f"short_prepared_clip_corrupt:{reason}")
    finally:
        temporary.unlink(missing_ok=True)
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
    max_loops: int | None = None,
    shared_cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Prepare one rotating bottom item (cover MKV or blur proxy)."""
    asset_id = f"{clean_name}_bottom{index}"
    suffix = path.suffix.casefold()
    broll_dir = output / clean_name / "_dados" / "assets" / "broll"
    if fit_mode == "cover":
        if suffix not in _IMAGE_EXTENSIONS and suffix not in _VIDEO_EXTENSIONS:
            raise ValueError("invalid_bottom_media")
        source_duration_sec = 0.0
        if suffix in _VIDEO_EXTENSIONS:
            try:
                probe = probe_media(path)
            except CoreMediaError as exc:
                raise ValueError("invalid_bottom_media") from exc
            if not probe.has_video or float(probe.duration_sec) < 0.2:
                raise ValueError("invalid_bottom_media")
            source_duration_sec = float(probe.duration_sec)
            if int(getattr(probe, "rotation", 0) or 0) % 360 != 0:
                original_name = path.name
                path = _normalize_rotated_bottom(
                    path,
                    broll_dir / f"{asset_id}_upright.mkv",
                    target_width=int(target_width),
                    bottom_h=int(bottom_h),
                )
                if warnings_out is not None:
                    warnings_out.append(f"short_bottom_media_autorotated:{original_name}")
        fps = profile.fps_num / max(1, profile.fps_den)
        prepare_loops = max_loops
        if suffix in _VIDEO_EXTENSIONS and max_loops is None:
            prepare_loops = max(
                1,
                int(
                    ceil(
                        (float(duration_sec) + 0.15)
                        / max(0.05, source_duration_sec)
                    )
                ),
            )
        prepared = _prepare_bottom_cover_clip(
            path,
            broll_dir / f"{clean_name}_bottom{index}.mkv",
            target_width=int(target_width),
            target_height=int(bottom_h),
            duration_sec=float(duration_sec),
            fps=fps,
            motion_index=int(index),
            max_loops=prepare_loops,
            shared_cache_dir=shared_cache_dir,
        )
        try:
            prepared_probe = probe_media(prepared)
        except CoreMediaError as exc:
            raise ValueError("invalid_bottom_media") from exc
        frames = int(
            prepared_probe.total_frames
            or max(
                1,
                int(round(float(prepared_probe.duration_sec) * fps)),
            )
        )
        usable_frames = max(1, frames)
        if suffix in _VIDEO_EXTENSIONS and max_loops is None:
            source_frames = max(
                1,
                int(round(source_duration_sec * fps)),
            )
            tail_floor_frames = max(
                2,
                int(ceil(_SHORT_MIN_V2_TAIL_SEC * fps - 1e-9)),
            )
            usable_frames = min(
                max(1, frames),
                max(source_frames, tail_floor_frames),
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
            "usable_frames": usable_frames,
            "source_in_frame": 0,
        }
    if fit_mode == "blur_bg" and suffix in _IMAGE_EXTENSIONS:
        prepared = _prepare_bottom_image_blurbg(
            path,
            broll_dir / f"{clean_name}_bottom{index}.png",
            width=int(target_width),
            height=int(bottom_h),
            shared_cache_dir=shared_cache_dir,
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
            warnings_out.append(f"short_bottom_media_autorotated:{original_name}")
        probe = probe_media(path)
    prepared = _prepare_bottom_video_blurbg(
        path,
        broll_dir / f"{clean_name}_bottom{index}.mkv",
        width=int(target_width),
        height=int(bottom_h),
        start_sec=0.0,
        duration_sec=float(probe.duration_sec),
        probe=probe,
        shared_cache_dir=shared_cache_dir,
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
    shared_cache_dir: str | Path | None = None,
) -> tuple[KdenliveAsset, list[KdenliveClipItem]]:
    """Prepare one bottom media as cover+Ken Burns MKV placed in V2."""
    suffix = bottom_path.suffix.casefold()
    if suffix not in _IMAGE_EXTENSIONS and suffix not in _VIDEO_EXTENSIONS:
        raise ValueError("invalid_bottom_media")
    broll_dir = output / clean_name / "_dados" / "assets" / "broll"
    prepared_path = bottom_path
    source_duration_sec = 0.0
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
                warnings_out.append(f"short_bottom_media_autorotated:{original_name}")
            try:
                probe = probe_media(prepared_path)
            except CoreMediaError as exc:
                raise ValueError("invalid_bottom_media") from exc
            if not probe.has_video:
                raise ValueError("invalid_bottom_media")
        source_duration_sec = max(
            0.05,
            float(probe.duration_sec) - float(source_in_sec or 0.0),
        )
    prepared = _prepare_bottom_cover_clip(
        prepared_path,
        broll_dir / f"{clean_name}_bottom.mkv",
        target_width=int(target_width),
        target_height=int(bottom_h),
        duration_sec=float(short_duration),
        fps=float(fps),
        motion_index=0,
        source_in_sec=(float(source_in_sec) if source_in_sec else 0.0),
        max_loops=3 if suffix in _VIDEO_EXTENSIONS else None,
        shared_cache_dir=shared_cache_dir,
    )
    try:
        prepared_probe = probe_media(prepared)
    except CoreMediaError as exc:
        raise ValueError("invalid_bottom_media") from exc
    frames = int(
        prepared_probe.total_frames
        or max(
            1,
            int(round(float(prepared_probe.duration_sec) * float(fps))),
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
    rect = _static_rect(0, int(top_h), int(target_width), int(bottom_h))
    transform = [KdenliveTransformKeyframe.model_validate(dict(rect))]
    clips: list[KdenliveClipItem] = []
    cursor = 0
    total_frames_target = int(short_frames)
    loop_frames = 0
    if suffix in _VIDEO_EXTENSIONS:
        loop_frames = max(
            1,
            min(
                total_frames_target,
                int(round(source_duration_sec * float(fps))),
            ),
        )
    if loop_frames > 0:
        source_cursor = 0
        for _loop_index in range(3):
            if cursor >= total_frames_target:
                break
            take = min(loop_frames, total_frames_target - cursor)
            clips.append(
                KdenliveClipItem(
                    asset_id=asset.asset_id,
                    timeline_in_frame=cursor,
                    source_in_frame=source_cursor,
                    duration_frames=take,
                    av_group_key=f"{clean_name}_bottom",
                    crop=None,
                    transform_keyframes=transform,
                )
            )
            cursor += take
            source_cursor += take
        if cursor < total_frames_target:
            if (
                warnings_out is not None
                and "short_bottom_media_loop_capped" not in warnings_out
            ):
                warnings_out.append("short_bottom_media_loop_capped")
            remaining = total_frames_target - cursor
            clips.append(
                KdenliveClipItem(
                    asset_id=asset.asset_id,
                    timeline_in_frame=cursor,
                    source_in_frame=cursor,
                    duration_frames=remaining,
                    av_group_key=f"{clean_name}_bottom",
                    crop=None,
                    transform_keyframes=transform,
                )
            )
            cursor = total_frames_target
    else:
        clips.append(
            KdenliveClipItem(
                asset_id=asset.asset_id,
                timeline_in_frame=0,
                source_in_frame=0,
                duration_frames=total_frames_target,
                av_group_key=f"{clean_name}_bottom",
                crop=None,
                transform_keyframes=transform,
            )
        )
    if short_frames >= int(round(2.0 * float(fps))):
        tail_min_frames = max(
            2,
            int(ceil(_SHORT_MIN_V2_TAIL_SEC * float(fps) - 1e-9)),
        )
        while len(clips) > 1 and clips[-1].duration_frames < tail_min_frames:
            tail = clips[-1]
            previous = clips[-2]
            total = previous.duration_frames + tail.duration_frames
            new_previous_duration = total
            new_tail_duration = 0
            if previous.source_in_frame + new_previous_duration > usable:
                new_tail_duration = min(total, tail_min_frames)
                new_previous_duration = total - new_tail_duration
            if previous.source_in_frame + new_previous_duration > usable:
                break
            if new_tail_duration > 0:
                if tail.source_in_frame + new_tail_duration > usable:
                    break
                clips[-2] = previous.model_copy(
                    update={"duration_frames": new_previous_duration}
                )
                clips[-1] = tail.model_copy(
                    update={
                        "timeline_in_frame": (
                            previous.timeline_in_frame
                            + new_previous_duration
                        ),
                        "duration_frames": new_tail_duration,
                    }
                )
                break
            clips[-2] = previous.model_copy(
                update={"duration_frames": new_previous_duration}
            )
            clips.pop()
    clips = [
        clip.model_copy(
            update={
                "transform_keyframes": _slot_motion_keyframes(
                    clip_index,
                    slot_x=0,
                    slot_y=int(top_h),
                    slot_w=int(target_width),
                    slot_h=int(bottom_h),
                    duration_frames=int(clip.duration_frames),
                    fps=float(fps),
                )
            }
        )
        for clip_index, clip in enumerate(clips)
    ]
    return asset, clips


def _apply_split_divider_drawbox(
    kdenlive_path: Path,
    *,
    accent_color: str,
) -> None:
    """Append a clean 4 px divider to cropped upper V1 entries."""
    path = Path(kdenlive_path)
    if not path.is_file():
        return
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return
    v1_playlist_ids: set[str] = set()
    for tractor in root.findall("tractor"):
        props = {
            str(prop.get("name") or ""): str(prop.text or "")
            for prop in tractor.findall("property")
        }
        track_name = props.get("kdenlive:track_name", "").strip()
        if not (track_name == "V1" or track_name.startswith("V1 ")):
            continue
        for track in tractor.findall("track"):
            playlist_id = str(track.get("producer") or "")
            if playlist_id:
                v1_playlist_ids.add(playlist_id)
    if not v1_playlist_ids:
        return
    max_filter_id = 0
    for filter_element in root.iter("filter"):
        match = re.fullmatch(
            r"filter(\d+)",
            str(filter_element.get("id") or ""),
        )
        if match is not None:
            max_filter_id = max(max_filter_id, int(match.group(1)))
    color = _ffmpeg_drawbox_color(accent_color, 0.95)
    changed = False
    for playlist in root.findall("playlist"):
        if str(playlist.get("id") or "") not in v1_playlist_ids:
            continue
        for entry in playlist.findall("entry"):
            filters = entry.findall("filter")
            crop_index: int | None = None
            has_drawbox = False
            for index, item in enumerate(filters):
                props = {
                    str(prop.get("name") or ""): str(prop.text or "")
                    for prop in item.findall("property")
                }
                service = str(
                    props.get("kdenlive_id")
                    or props.get("mlt_service")
                    or ""
                )
                if service == "avfilter.crop" and crop_index is None:
                    crop_index = index
                if service == "avfilter.drawbox":
                    has_drawbox = True
            if crop_index is None or has_drawbox:
                continue
            max_filter_id += 1
            divider = ET.Element("filter", id=f"filter{max_filter_id}")
            for name, value in (
                ("mlt_service", "avfilter.drawbox"),
                ("kdenlive_id", "avfilter.drawbox"),
                ("av.x", 0),
                ("av.y", "ih-4"),
                ("av.w", "iw"),
                ("av.h", 4),
                ("av.color", color),
                ("av.t", "fill"),
                ("kdenlive:collapsed", 0),
            ):
                prop = ET.SubElement(divider, "property", name=name)
                prop.text = str(value)
            children = list(entry)
            filter_positions = [
                position
                for position, child in enumerate(children)
                if child.tag == "filter"
            ]
            insert_position = filter_positions[crop_index] + 1
            entry.insert(insert_position, divider)
            changed = True
    if not changed:
        return
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        ET.ElementTree(root).write(
            temporary,
            encoding="utf-8",
            xml_declaration=True,
        )
        from vf_core.kdenlive import validate_kdenlive_file

        validate_kdenlive_file(temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def create_short_project(
    *,
    output_dir: Path,
    start_sec: float | None = None,
    end_sec: float | None = None,
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    scene_map_path: Path | str | None = None,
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
    source_mode: ShortSourceMode = "from_long_job",
    pip_corner: str = "bottom_right",
    exclude_windows: Sequence[tuple[float, float]] = (),
    shared_cache_dir: str | Path | None = None,
) -> ShortCreateResult:
    """Create a 9:16 Short envelope project without generating MP4."""
    _create_started = time.perf_counter()
    configure_clean_cli()
    requested_layout = layout
    if (
        not short_name
        or "/" in short_name
        or "\\" in short_name
        or ".." in short_name
        or Path(short_name).name != short_name
        or not _SAFE_SHORT_NAME_RE.fullmatch(short_name)
    ):
        raise ValueError("invalid_short_name")
    if job_state_path is None and video_path is None:
        raise ValueError("missing_short_input")
    if (start_sec is None) != (end_sec is None):
        raise ValueError("invalid_short_bounds")
    if start_sec is not None and end_sec is not None:
        start_bound = float(start_sec)
        end_bound = float(end_sec)
        if (
            not math.isfinite(start_bound)
            or not math.isfinite(end_bound)
            or end_bound <= start_bound
            or start_bound < 0.0
        ):
            raise ValueError("invalid_short_bounds")
    if not math.isfinite(split_ratio):
        raise ValueError("invalid_split_ratio")
    if layout == "split_screen" and not (0.15 <= split_ratio <= 0.85):
        raise ValueError("invalid_split_ratio")
    if (
        not math.isfinite(bottom_media_start_sec)
        or bottom_media_start_sec < 0.0
    ):
        raise ValueError("invalid_bottom_media_start")
    if not math.isfinite(qa_timeout_sec) or qa_timeout_sec < 0.0:
        raise ValueError("invalid_qa_timeout")
    if max_loop_repeats is not None and (
        not math.isfinite(max_loop_repeats) or max_loop_repeats <= 0.0
    ):
        raise ValueError("invalid_max_loop_repeats")
    if bottom_fit_mode not in {"cover", "blur_bg"}:
        raise ValueError("invalid_bottom_fit_mode")
    if speaker_x_hint is not None and not (0.0 <= float(speaker_x_hint) <= 1.0):
        raise ValueError("invalid_speaker_x_hint")
    if source_mode not in {"from_long_job", "standalone_vertical"}:
        raise ValueError("invalid_source_mode")
    if pip_corner not in {
        "top_left",
        "top_right",
        "bottom_left",
        "bottom_right",
    }:
        raise ValueError("invalid_pip_corner")
    output = Path(output_dir)
    _raw_bottoms = list(bottom_media_paths or [])
    if not _raw_bottoms and bottom_media_path:
        _raw_bottoms = [bottom_media_path]
    explicit_bottom_media = bool(_raw_bottoms)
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
        if _candidate.is_file() and _candidate.suffix.lower() not in {".json"}:
            _cloned: dict[str, Any] = {}
            try:
                _cloned = clone_cached_base_job(
                    _candidate.resolve(),
                    output / "_shared_clone",
                )
            except Exception:  # noqa: BLE001 - cache is best-effort
                _cloned = {}
            if _cloned.get("hit") and _cloned.get("job_state_path"):
                job_state_path = Path(str(_cloned["job_state_path"]))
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
        raw_parent_project = str(original_job.project_dir or "").strip()
        if raw_parent_project:
            parent_project_dir = Path(raw_parent_project).expanduser()
            if not parent_project_dir.is_absolute():
                parent_project_dir = original_job_path.parent / parent_project_dir
            if (
                output.expanduser().resolve()
                == parent_project_dir.resolve()
            ):
                raise ValueError("short_output_collides_with_parent_job")
        if not str(original_job.edited_transcript_path or "").strip():
            raise ValueError("missing_source_transcript")
        try:
            base = _load_base_timeline(original_job, original_job_path)
            transcript = _load_transcript(
                original_job,
                original_job_path,
                Path(transcript_path) if transcript_path else None,
            )
        except FileNotFoundError as exc:
            if transcript_path is None:
                raise ValueError("missing_source_transcript") from exc
            raise
        source_video = _resolve_path(
            original_job_path.parent,
            original_job.source_video,
        )
    else:
        video = Path(str(video_path)).expanduser().resolve()
        base = base_timeline_from_video(video)
        transcript, _resolved = resolve_transcript(
            video,
            transcript_path=(Path(transcript_path) if transcript_path else None),
            work_dir=output / "work",
        )
        source_video = video
    preserve_native_framing = source_mode == "standalone_vertical"
    if preserve_native_framing:
        if base.profile.height <= base.profile.width:
            raise ValueError("standalone_vertical_requires_portrait_video")
    attribution_index = _build_source_attribution_index(
        original_job,
        original_job_path,
    )

    if (
        not _raw_bottoms
        and layout in {"split_screen", "faceless_broll", "broll_with_face_pip"}
        and original_job is not None
        and original_job_path is not None
    ):
        _raw_bottoms = _discover_job_broll_media(original_job_path, original_job)
    bottom_paths: list[Path] = []
    for _raw in _raw_bottoms:
        _candidate = Path(str(_raw)).expanduser()
        if not _candidate.is_absolute():
            _candidate = Path.cwd() / _candidate
        if not _candidate.is_file():
            raise FileNotFoundError("short_bottom_media_missing")
        bottom_paths.append(_candidate.resolve())
    if layout == "broll_with_face_pip" and not bottom_paths:
        bottom_paths = [source_video.resolve()]
    bottom_path: Path | None = bottom_paths[0] if bottom_paths else None
    if layout == "faceless_broll" and not bottom_paths:
        raise ValueError("faceless_broll_requires_media")

    scene_map_obj: SceneMap | None = None
    if original_job is not None and original_job_path is not None:
        _job_profile = resolve_job_profile(original_job)
        if speaker_x_hint is None and _job_profile.speaker_x_hint is not None:
            speaker_x_hint = float(_job_profile.speaker_x_hint)
        scene_map_obj = _load_scene_map_for_job(
            original_job,
            original_job_path,
        )
    if scene_map_path is not None and str(scene_map_path).strip():
        explicit_scene_path = Path(str(scene_map_path)).expanduser()
        if not explicit_scene_path.is_absolute():
            explicit_scene_path = Path.cwd() / explicit_scene_path
        if explicit_scene_path.is_file():
            explicit_scene_map = load_scene_map(explicit_scene_path)
            if explicit_scene_map is not None:
                scene_map_obj = explicit_scene_map
    edited_duration = float(base.edited_duration_sec)
    if edited_duration <= 0:
        edited_duration = float(transcript.edited_duration_sec)
    auto_selected = start_sec is None and end_sec is None
    if auto_selected:
        start_value, end_value = _select_auto_short_window(
            transcript,
            edited_duration,
            scene_map_obj,
            source_mode,
            exclude_windows,
            layout=layout,
        )
    else:
        start_value = float(start_sec)  # type: ignore[arg-type]
        end_value = float(end_sec)  # type: ignore[arg-type]
    if start_value < 0 or end_value <= start_value:
        raise ValueError("invalid_short_bounds")
    if start_value >= edited_duration:
        raise ValueError("invalid_short_bounds")
    end_value = min(end_value, edited_duration)
    if end_value <= start_value:
        raise ValueError("invalid_short_bounds")
    start_sec = start_value
    end_sec = end_value
    scene_map_speaker_x = _scene_map_speaker_x(
        scene_map_obj,
        start_sec=float(start_sec),
        end_sec=float(end_sec),
    )

    original_profile = base.profile
    source_asset = next(
        (asset for asset in base.assets if asset.kind == "video"),
        base.assets[0] if base.assets else None,
    )
    source_width = int(source_asset.width if source_asset else original_profile.width)
    source_height = int(source_asset.height if source_asset else original_profile.height)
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
    tracking_mode = TRACKING_MODE_CENTER
    segment_tracking: list[dict[str, Any]] = []
    short_warnings: list[str] = []
    layout_notes: list[str] = []
    bottom_media_repeat_factor = 0.0
    adapted_non_screen_segments_count = 0
    pip_segments_count = 0
    derived_asset_entries: list[AssetEntry] = []
    bottom_source_by_asset: dict[str, Path] = {}
    if layout in {"split_screen", "faceless_broll", "broll_with_face_pip"} and bottom_paths:
        _unique_bottom_duration = 0.0
        for _bottom in bottom_paths:
            if _bottom.suffix.lower() in _VIDEO_EXTENSIONS:
                try:
                    _unique_bottom_duration += float(probe_media(_bottom).duration_sec)
                except CoreMediaError:
                    _unique_bottom_duration += 0.0
        if _unique_bottom_duration > 0:
            bottom_media_repeat_factor = round(
                short_duration / max(0.1, _unique_bottom_duration), 2
            )
            if bottom_media_repeat_factor > 3.0:
                if max_loop_repeats is not None and bottom_media_repeat_factor > float(
                    max_loop_repeats
                ):
                    raise ValueError("short_bottom_media_loop_exceeded")
                short_warnings.append("short_bottom_media_excessive_loop")
    native_portrait_requested = bool(
        preserve_native_framing
        and source_width > 0
        and source_height > 0
        and float(source_width) / float(source_height)
        <= float(target_width) / float(target_height) + 0.03
    )
    source_decodable = False
    try:
        _source_probe = probe_media(source_video)
        source_decodable = bool(
            _source_probe.has_video
            and float(_source_probe.duration_sec) > 0.0
        )
    except (CoreMediaError, OSError, ValueError):
        source_decodable = False
    if speaker_x_hint is not None:
        source_segments = map_edited_window_to_source(
            base,
            float(start_sec),
            float(end_sec),
        )
        points, tracking_method, segment_tracking = _track_segments_cached(
            source_video,
            source_segments,
            speaker_x_hint=float(speaker_x_hint),
            scene_map_speaker_x=scene_map_speaker_x,
            progress_dir=output / clean_name_early / "work",
            native_portrait=native_portrait_requested,
        )
    elif scene_map_obj is not None and not native_portrait_requested:
        scene_points: list[FaceTrackPoint] = []
        scene_tracking: list[dict[str, Any]] = []
        scene_points, scene_tracking = _points_from_scene_map(
            scene_map_obj,
            start_sec=float(start_sec),
            end_sec=float(end_sec),
        )
        scene_reuse_valid = bool(scene_points) and bool(scene_tracking) and all(
            isinstance(entry, dict)
            and int(entry.get("frames_decoded") or 0) > 0
            for entry in scene_tracking
        )
        if scene_reuse_valid:
            points = scene_points
            tracking_method = "scene_map"
            segment_tracking = scene_tracking
        elif source_decodable or track_face:
            source_segments = map_edited_window_to_source(
                base,
                float(start_sec),
                float(end_sec),
            )
            scene_decode_only = bool(
                not track_face
                and not native_portrait_requested
                and speaker_x_hint is None
            )
            points, tracking_method, segment_tracking = _track_segments_cached(
                source_video,
                source_segments,
                scene_map_speaker_x=scene_map_speaker_x,
                progress_dir=output / clean_name_early / "work",
                native_portrait=native_portrait_requested,
                decode_only=scene_decode_only,
            )
    elif (
        native_portrait_requested
        or track_face
        or source_decodable
        or scene_map_obj is not None
    ):
        source_segments = map_edited_window_to_source(
            base,
            float(start_sec),
            float(end_sec),
        )
        decode_only = bool(
            not track_face
            and not native_portrait_requested
            and speaker_x_hint is None
            and scene_map_obj is None
        )
        points, tracking_method, segment_tracking = _track_segments_cached(
            source_video,
            source_segments,
            scene_map_speaker_x=scene_map_speaker_x,
            progress_dir=output / clean_name_early / "work",
            native_portrait=native_portrait_requested,
            decode_only=decode_only,
        )
        if decode_only:
            points = []
    if not segment_tracking:
        fallback_segments = map_edited_window_to_source(
            base,
            float(start_sec),
            float(end_sec),
        )
        if not fallback_segments:
            fallback_segments = [
                {
                    "edited_start_sec": 0.0,
                    "duration_sec": short_duration,
                }
            ]
        cursor = 0.0
        for _seg_index, _segment in enumerate(fallback_segments):
            _edited_start_raw = _segment.get("edited_start_sec")
            _edited_start = (
                cursor
                if _edited_start_raw is None
                else float(_edited_start_raw)
            )
            _seg_duration = max(
                0.0,
                float(_segment.get("duration_sec") or 0.0),
            )
            _fallback_reason = (
                SCENE_MAP_HINT_REASON
                if scene_map_speaker_x is not None
                and tracking_method == "scene_map_hint"
                else "manual_hint"
                if tracking_method == "manual_hint"
                else "static_frame_center"
            )
            segment_tracking.append(
                {
                    "segment_index": _seg_index,
                    "start_sec": round(_edited_start, 6),
                    "end_sec": round(_edited_start + _seg_duration, 6),
                    "tracking_method": tracking_method,
                    "tracking_mode": tracking_mode_for_method(tracking_method),
                    "tracking_reason": _fallback_reason,
                    "frames_decoded": 0,
                    "mean_luma": 0.0,
                    "reason": _fallback_reason,
                    "fallback_used": tracking_method == "centered_fallback",
                    "suggested_speaker_x_hint": round(
                        float(speaker_x_hint)
                        if speaker_x_hint is not None
                        else 0.5,
                        3,
                    ),
                    "manual_hint": manual_hint_for_tracking(tracking_method),
                    "cx_median": None,
                    "points": 0,
                }
            )
            cursor = _edited_start + _seg_duration
    for _entry in segment_tracking:
        if not isinstance(_entry, dict):
            continue
        _method = str(_entry.get("tracking_method") or tracking_method)
        _entry.setdefault("tracking_method", _method)
        _entry.setdefault("tracking_mode", tracking_mode_for_method(_method))
        _entry.setdefault(
            "tracking_reason",
            SCENE_MAP_HINT_REASON
            if _method == "scene_map_hint"
            else "manual_hint"
            if _method == "manual_hint"
            else "static_frame_center"
            if _method == "centered_fallback"
            else "detected",
        )
        _entry.setdefault("reason", str(_entry.get("tracking_reason") or ""))
        _entry.setdefault("frames_decoded", 0)
        _entry.setdefault("mean_luma", 0.0)
        if _entry.get("suggested_speaker_x_hint") is None:
            _cx_median = _entry.get("cx_median")
            _suggested = (
                float(_cx_median)
                if isinstance(_cx_median, (int, float))
                and not isinstance(_cx_median, bool)
                else float(speaker_x_hint)
                if speaker_x_hint is not None
                else 0.5
            )
            _entry["suggested_speaker_x_hint"] = round(_suggested, 3)
        if "manual_hint" not in _entry:
            _entry["manual_hint"] = manual_hint_for_tracking(_method)
    tracking_mode = tracking_mode_for_method(tracking_method)
    tracking_reasons = [
        str(entry.get("tracking_reason") or "")
        for entry in segment_tracking
        if isinstance(entry, dict)
    ]
    if tracking_mode == TRACKING_MODE_FACE:
        if (
            "haar_profile" in tracking_reasons
            and "haar_frontal" not in tracking_reasons
        ):
            tracking_reason = "haar_profile"
        elif "haar_frontal" in tracking_reasons:
            tracking_reason = "haar_frontal"
        elif "manual_hint" in tracking_reasons:
            tracking_reason = "manual_hint"
        else:
            tracking_reason = "haar_frontal"
    elif tracking_mode == TRACKING_MODE_NATIVE_PORTRAIT:
        tracking_reason = "native_portrait_preserved"
    elif tracking_mode == TRACKING_MODE_SALIENCY:
        tracking_reason = "motion_saliency"
    elif tracking_mode == TRACKING_MODE_SCENE_MAP:
        tracking_reason = SCENE_MAP_HINT_REASON
    elif tracking_mode == TRACKING_MODE_PROFILE_HINT:
        tracking_reason = "profile_hint"
    else:
        tracking_reason = "static_frame_center"
    _corner_face_detected = False
    if points:
        _pipeline_cx = float(statistics.median(point.cx for point in points))
        _pipeline_bw = float(statistics.median(point.bw for point in points))
        _corner_face_detected = _is_corner_face(
            points,
            _pipeline_cx,
            _pipeline_bw,
        )
    if layout == "auto":
        layout = (
            "screen_speaker_split"
            if _corner_face_detected
            else "full_face"
        )
    elif (
        _corner_face_detected
        and layout != "screen_speaker_split"
    ):
        layout_notes.append(
            "pip_corner_face_detected_consider_screen_speaker_split"
        )
    effective_layout = layout
    if (
        requested_layout == "screen_speaker_split"
        and layout == "screen_speaker_split"
        and scene_map_obj is not None
        and not explicit_bottom_media
    ):
        _fps_fallback = sliced_base.profile.fps_num / max(
            1, sliced_base.profile.fps_den
        )
        _has_screen_clip = False
        for _track_fallback in sliced_base.tracks:
            if _track_fallback.kind != "video":
                continue
            for _clip_fallback in _track_fallback.clips:
                _fallback_start = float(start_sec) + (
                    _clip_fallback.timeline_in_frame / _fps_fallback
                )
                _fallback_end = _fallback_start + (
                    _clip_fallback.duration_frames / _fps_fallback
                )
                if _clip_scene_flags(
                    scene_map_obj,
                    start_sec=_fallback_start,
                    end_sec=_fallback_end,
                )[0]:
                    _has_screen_clip = True
                    break
            if _has_screen_clip:
                break
        _has_screen_overlap = has_real_screen_recording(
            scene_map_obj,
            float(start_sec),
            float(end_sec),
        )
        if not _has_screen_clip or not _has_screen_overlap:
            _fallback_bottoms: list[str] = []
            if original_job is not None and original_job_path is not None:
                _fallback_bottoms = _discover_job_broll_media(
                    original_job_path,
                    original_job,
                )
            if _fallback_bottoms:
                layout = "split_screen"
                effective_layout = "split_screen"
                bottom_paths = [
                    Path(_raw_bottom).expanduser().resolve()
                    for _raw_bottom in _fallback_bottoms
                ]
                bottom_path = bottom_paths[0]
                _fallback_unique_duration = 0.0
                for _fallback_bottom in bottom_paths:
                    if _fallback_bottom.suffix.lower() in _VIDEO_EXTENSIONS:
                        try:
                            _fallback_unique_duration += float(
                                probe_media(_fallback_bottom).duration_sec
                            )
                        except CoreMediaError:
                            _fallback_unique_duration += 0.0
                if _fallback_unique_duration > 0.0:
                    bottom_media_repeat_factor = round(
                        short_duration
                        / max(0.1, _fallback_unique_duration),
                        2,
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
                layout_notes.append(
                    "screen_speaker_split_degraded_to_split_screen"
                )
            else:
                layout = "full_face"
                effective_layout = "full_face"
                layout_notes.append(
                    "screen_speaker_split_degraded_to_full_face"
                )
    if tracking_mode == TRACKING_MODE_CENTER:
        short_warnings.append("face_tracking_fallback_centered")
    pip_face_box: tuple[float, float, float, float] = (
        0.5,
        0.35,
        0.22,
        0.30,
    )
    if layout == "broll_with_face_pip":
        if points and tracking_mode != TRACKING_MODE_CENTER:
            pip_face_box = _segment_face_box(
                points,
                clip_start=0.0,
                clip_end=short_duration,
            )
        else:
            short_warnings.append("face_not_detected_center_fallback")
    if points:
        speaker_cx_median = float(statistics.median(point.cx for point in points))
    elif speaker_x_hint is not None:
        speaker_cx_median = float(speaker_x_hint)
    else:
        speaker_cx_median = 0.5

    facepip_accent_color = _resolve_facepip_accent_color(original_job)
    video_tracks = [track for track in sliced_base.tracks if track.kind == "video"]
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
            source_paths_out=bottom_source_by_asset,
            shared_cache_dir=shared_cache_dir,
        )
        _append_bottom_asset_entries(
            derived_asset_entries,
            _assets,
            bottom_source_by_asset,
            attribution_index,
            short_duration=short_duration,
            role="broll",
        )
        _tracks = []
        for _track in sliced_base.tracks:
            if _track.kind == "video" and _track.name == "V1":
                _tracks.append(_track.model_copy(update={"clips": []}))
            else:
                _tracks.append(_track)
        _tracks.append(KdenliveTrackSpec(name="V2", kind="video", clips=_clips))
        if _unused_bottoms:
            short_warnings.append(
                "short_bottom_media_unused:" + ",".join(path.name for path in _unused_bottoms)
            )
        sliced_base = sliced_base.model_copy(
            update={
                "tracks": _tracks,
                "assets": [*sliced_base.assets, *_assets],
            }
        )
    elif layout == "broll_with_face_pip":
        _source_video_track_early = next(
            (track for track in sliced_base.tracks if track.kind == "video" and track.name == "V1"),
            next(
                (track for track in sliced_base.tracks if track.kind == "video"),
                None,
            ),
        )
        try:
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
                warnings_out=short_warnings,
                source_paths_out=bottom_source_by_asset,
                shared_cache_dir=shared_cache_dir,
            )
        except (CoreMediaError, ValueError):
            _assets = []
            _unused_bottoms = []
            _full_rect = _static_rect(0, 0, int(target_width), int(target_height))
            _clips = [
                source_clip.model_copy(
                    update={
                        "av_group_key": f"{clean_name_early}_bottom",
                        "crop": None,
                        "transform_keyframes": [
                            KdenliveTransformKeyframe.model_validate(dict(_full_rect))
                        ],
                    }
                )
                for source_clip in (
                    _source_video_track_early.clips if _source_video_track_early is not None else []
                )
            ]
            if not _clips:
                raise
        if _unused_bottoms:
            short_warnings.append(
                "short_bottom_media_unused:" + ",".join(path.name for path in _unused_bottoms)
            )
        safe_pip = safe_area_for("portrait_9_16")
        pip_w = max(2, int(round(int(target_width) * 0.30)))
        pip_h = max(
            2,
            int(round(pip_w * int(target_height) / max(1, int(target_width)))),
        )
        # broll_with_face_pip keeps the facecam in the upper-right safe
        # area (y=200..776 on 1080x1920), fully above lower_third captions.
        pip_x = int(target_width) - safe_pip.right_px - pip_w
        pip_y = safe_pip.top_px + 20
        pip_rect = _static_rect(
            max(0, min(int(target_width) - pip_w, pip_x)),
            max(0, min(int(target_height) - pip_h, pip_y)),
            pip_w,
            pip_h,
        )
        source_video_track = _source_video_track_early
        _fps_pip = sliced_base.profile.fps_num / max(1, sliced_base.profile.fps_den)
        pip_assets: list[KdenliveAsset] = []
        pip_clips: list[KdenliveClipItem] = []
        source_clips = list(source_video_track.clips) if source_video_track is not None else []
        facepip_fallback_anchor = face_anchor_from_box(
            pip_face_box[0],
            pip_face_box[1],
            pip_face_box[2],
            pip_face_box[3],
        )
        facepip_raw_anchors: list[FaceAnchor] = []
        for source_clip in source_clips:
            clip_start = source_clip.timeline_in_frame / _fps_pip
            clip_end = (
                source_clip.timeline_in_frame + source_clip.duration_frames
            ) / _fps_pip
            clip_points = [
                point
                for point in points
                if clip_start <= float(point.time_sec) < clip_end
            ]
            if points and tracking_mode != TRACKING_MODE_CENTER:
                facepip_raw_anchors.append(
                    _anchor_from_face_points(clip_points or points)
                )
            else:
                facepip_raw_anchors.append(
                    facepip_fallback_anchor.model_copy(deep=True)
                )
        facepip_global_prior = _global_face_prior(
            scene_map_obj,
            scene_map_speaker_x=scene_map_speaker_x,
            speaker_x_hint=speaker_x_hint,
        )
        facepip_anchors = stabilize_face_anchors(
            facepip_raw_anchors,
            facepip_global_prior,
        )
        # Native MLT PiP: reference the source video directly with per-clip
        # avfilter.crop + qtblend rect instead of pre-rendering facepip MKVs.
        source_video_ref = str(Path(source_video).expanduser().resolve())
        for pip_index, (source_clip, face_anchor) in enumerate(
            zip(source_clips, facepip_anchors, strict=True),
            start=1,
        ):
            pip_crop = _closer_facepip_crop(
                source_width,
                source_height,
                pip_w,
                pip_h,
                cx=face_anchor.cx_norm,
                cy=face_anchor.cy_norm,
                bw=face_anchor.box_w_norm,
                bh=face_anchor.box_h_norm,
            )
            crop_w, crop_h, crop_x, crop_y = pip_crop
            crop_spec = KdenliveCropSpec(
                left=max(0, int(crop_x)),
                top=max(0, int(crop_y)),
                right=max(
                    0,
                    int(source_width) - int(crop_x) - int(crop_w),
                ),
                bottom=max(
                    0,
                    int(source_height) - int(crop_y) - int(crop_h),
                ),
            )
            _pip_start_sec = source_clip.timeline_in_frame / _fps_pip
            _pip_duration_sec = source_clip.duration_frames / _fps_pip
            asset_id = f"{clean_name_early}_facepip_{pip_index}"
            derived_asset_entries.append(
                _derived_asset_entry(
                    asset_id=asset_id,
                    path=source_video_ref,
                    kind="video",
                    start_sec=_pip_start_sec,
                    end_sec=_pip_start_sec + _pip_duration_sec,
                    duration_sec=_pip_duration_sec,
                    z_hint=35,
                    role="face_pip",
                    attribution=_attribution_for_source_media(
                        None,
                        attribution_index,
                        role="face_pip",
                    ),
                )
            )
            pip_clips.append(
                KdenliveClipItem(
                    asset_id=source_clip.asset_id,
                    timeline_in_frame=source_clip.timeline_in_frame,
                    source_in_frame=source_clip.source_in_frame,
                    duration_frames=source_clip.duration_frames,
                    av_group_key=f"{clean_name_early}_facepip",
                    crop=crop_spec,
                    transform_keyframes=[
                        KdenliveTransformKeyframe.model_validate(dict(pip_rect))
                    ],
                )
            )
        pip_segments_count = len(pip_clips)
        _append_bottom_asset_entries(
            derived_asset_entries,
            _assets,
            bottom_source_by_asset,
            attribution_index,
            short_duration=short_duration,
            role="broll",
        )
        _framed_derived_tracks: list[KdenliveTrackSpec] = []
        for _track in sliced_base.tracks:
            if _track.kind == "video" and _track.name == "V1":
                _framed_clips = [
                    _clip.model_copy(
                        update={
                            "crop": None,
                            "transform_keyframes": [],
                        }
                    )
                    for _clip in _track.clips
                ]
                _framed_derived_tracks.append(
                    _track.model_copy(
                        update={"clips": _framed_clips, "hide": True}
                    )
                )
            else:
                _framed_derived_tracks.append(_track)
        sliced_base = sliced_base.model_copy(
            update={
                "assets": [
                    *sliced_base.assets,
                    *_assets,
                    *pip_assets,
                ],
                "tracks": [
                    *_framed_derived_tracks,
                    KdenliveTrackSpec(
                        name="V2",
                        kind="video",
                        clips=_clips,
                    ),
                    KdenliveTrackSpec(
                        name="V4",
                        kind="video",
                        clips=pip_clips,
                    ),
                ],
            }
        )
    elif layout == "full_face":
        # Cover-fill qtblend per clip (no avfilter.crop): the
        # uncropped producer is scaled to cover the whole
        # 1080x1920 canvas (never letterboxed by MLT's crop
        # normalizer) and camera_fx composes cleanly on top via
        # the envelope's base-transform composition. Clip anchors
        # are stabilized against the global median to reject false
        # positive jumps (e.g. screen faces at cx=0.76).
        _fps_ff = sliced_base.profile.fps_num / max(1, sliced_base.profile.fps_den)
        _corner_warned = False
        _full_face_prior = _global_face_prior(
            scene_map_obj,
            scene_map_speaker_x=scene_map_speaker_x,
            speaker_x_hint=speaker_x_hint,
        )
        _native_anchor = fallback_face_anchor()
        new_tracks: list[KdenliveTrackSpec] = []
        for track in sliced_base.tracks:
            if track.kind != "video":
                new_tracks.append(track)
                continue
            clip_segment_points: list[list[FaceTrackPoint]] = []
            raw_anchors: list[FaceAnchor] = []
            for clip in track.clips:
                _clip_start = clip.timeline_in_frame / _fps_ff
                _clip_end = (clip.timeline_in_frame + clip.duration_frames) / _fps_ff
                _seg_points = [
                    pt for pt in points if _clip_start <= pt.time_sec < _clip_end
                ] or points
                clip_segment_points.append(_seg_points)
                if preserve_native_framing:
                    raw_anchors.append(_native_anchor.model_copy(deep=True))
                elif _seg_points:
                    raw_anchors.append(_anchor_from_face_points(_seg_points))
                else:
                    raw_anchors.append(
                        face_anchor_from_box(
                            speaker_cx_median,
                            FALLBACK_CY_NORM,
                            0.0,
                            0.0,
                            confidence=0.0,
                            sample_count=0,
                            used_fallback=True,
                        )
                    )
            stable_anchors = stabilize_face_anchors(
                raw_anchors,
                None if preserve_native_framing else _full_face_prior,
            )
            clips = []
            for clip, _seg_points, stable_anchor in zip(
                track.clips,
                clip_segment_points,
                stable_anchors,
                strict=True,
            ):
                if preserve_native_framing:
                    clips.append(
                        clip.model_copy(
                            update={
                                "crop": None,
                                "transform_keyframes": _slot_motion_keyframes(
                                    0,
                                    slot_x=0,
                                    slot_y=0,
                                    slot_w=int(target_width),
                                    slot_h=int(target_height),
                                    duration_frames=int(clip.duration_frames),
                                    fps=_fps_ff,
                                ),
                            }
                        )
                    )
                    continue
                else:
                    anchor = stable_anchor
                    _has_measured_box = any(
                        float(point.bw) > 0.0 and float(point.bh) > 0.0
                        for point in _seg_points
                    )
                    scale_mult = (
                        _vertical_scale_mult(
                            source_width=source_width,
                            source_height=source_height,
                            canvas_width=int(target_width),
                            canvas_height=int(target_height),
                            anchor=anchor,
                            target_eye_y_ratio=0.36,
                        )
                        if tracking_mode == TRACKING_MODE_FACE
                        and _has_measured_box
                        else 1.0
                    )
                rect_x, rect_y, rect_w, rect_h = compute_qtblend_cover_rect(
                    int(source_width),
                    int(source_height),
                    int(target_width),
                    int(target_height),
                    anchor,
                    scale_mult=scale_mult,
                    target_eye_y_ratio=0.36,
                )
                _rect = _static_rect(rect_x, rect_y, rect_w, rect_h)
                if not preserve_native_framing and _is_corner_face(
                    _seg_points,
                    anchor.cx_norm,
                    anchor.box_w_norm,
                ):
                    corner_note = (
                        "pip_corner_face_detected_consider_screen_speaker_split"
                    )
                    if not _corner_warned:
                        if corner_note not in layout_notes:
                            layout_notes.append(corner_note)
                        _corner_warned = True
                    _rect = _zoom_cover_rect(
                        _rect,
                        zoom=1.45,
                        center_x_frac=anchor.cx_norm,
                        center_y_frac=anchor.cy_norm,
                        area_width=int(target_width),
                        area_height=int(target_height),
                    )
                clips.append(
                    clip.model_copy(
                        update={
                            "crop": None,
                            "transform_keyframes": [
                                KdenliveTransformKeyframe.model_validate(dict(_rect))
                            ],
                        }
                    )
                )
            new_tracks.append(track.model_copy(update={"clips": clips}))
        sliced_base = sliced_base.model_copy(update={"tracks": new_tracks})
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
        top_rect = _static_rect(0, 0, int(target_width), top_h)
        if layout == "split_screen" and points:
            _median_bw = float(statistics.median(point.bw for point in points))
            if _is_corner_face(points, center_x, _median_bw):
                corner_note = (
                    "pip_corner_face_detected_consider_screen_speaker_split"
                )
                if corner_note not in layout_notes:
                    layout_notes.append(corner_note)
        bottom_rect = _static_rect(0, top_h, int(target_width), bottom_h)
        new_tracks = []
        _fps = sliced_base.profile.fps_num / sliced_base.profile.fps_den
        _fallback_pip: tuple[float, float, float, float] | None = None
        _seg_non_screen: set[tuple[int, int]] = set()
        _any_screen_clip = False
        _split_prior = _global_face_prior(
            scene_map_obj,
            scene_map_speaker_x=scene_map_speaker_x,
            speaker_x_hint=speaker_x_hint,
        )
        _split_drift = 0.50 if tracking_method == "scene_map" else 0.14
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
                    _abs_start = float(start_sec) + (_clip.timeline_in_frame / _fps)
                    _abs_end = _abs_start + (_clip.duration_frames / _fps)
                    _key = (
                        _clip.timeline_in_frame,
                        _clip.duration_frames,
                    )
                    _clip_screen, _, _ = _clip_scene_flags(
                        scene_map_obj,
                        start_sec=_abs_start,
                        end_sec=_abs_end,
                    )
                    if _clip_screen:
                        _any_screen_clip = True
                    else:
                        _seg_non_screen.add(_key)
            adapted_non_screen_segments_count = len(_seg_non_screen)
        _force_screen_crop_fallback = bool(
            is_speaker_split
            and scene_map_obj is not None
            and _seg_non_screen
            and not _any_screen_clip
        )
        for track in sliced_base.tracks:
            if track.kind != "video":
                new_tracks.append(track)
                continue
            clip_samples: list[FaceAnchor] = []
            clip_has_box: list[bool] = []
            for clip in track.clips:
                _clip_start = clip.timeline_in_frame / _fps
                _clip_end = _clip_start + (clip.duration_frames / _fps)
                clip_points = [
                    point
                    for point in points
                    if _clip_start <= float(point.time_sec) < _clip_end
                ]
                if points and tracking_mode != TRACKING_MODE_CENTER:
                    sample_points = clip_points or points
                    clip_has_box.append(
                        any(
                            float(point.bw) > 0.0
                            and float(point.bh) > 0.0
                            for point in sample_points
                        )
                    )
                    clip_samples.append(
                        _anchor_from_face_points(sample_points)
                    )
                elif is_speaker_split and scene_map_obj is not None and not points:
                    _seg_cx = _scene_map_segment_cx(
                        scene_map_obj,
                        start_sec=float(start_sec) + _clip_start,
                        end_sec=float(start_sec) + _clip_end,
                        fallback=center_x,
                    )
                    _seg_bw = FALLBACK_BOX_W_NORM
                    _seg_bh = FALLBACK_BOX_H_NORM
                    for _segment in scene_map_obj.segments:
                        if (
                            min(float(start_sec) + _clip_end, float(_segment.end_sec))
                            > max(float(start_sec) + _clip_start, float(_segment.start_sec))
                        ):
                            if float(getattr(_segment, "bw", 0.0) or 0.0) > 0.0:
                                _seg_bw = float(_segment.bw)
                            if float(getattr(_segment, "bh", 0.0) or 0.0) > 0.0:
                                _seg_bh = float(_segment.bh)
                    clip_has_box.append(
                        _seg_bw != FALLBACK_BOX_W_NORM
                        or _seg_bh != FALLBACK_BOX_H_NORM
                    )
                    clip_samples.append(
                        face_anchor_from_box(
                            _seg_cx,
                            center_y,
                            _seg_bw,
                            _seg_bh,
                        )
                    )
                else:
                    clip_has_box.append(False)
                    clip_samples.append(
                        face_anchor_from_box(
                            center_x,
                            center_y,
                            FALLBACK_BOX_W_NORM,
                            FALLBACK_BOX_H_NORM,
                            confidence=0.0,
                            sample_count=0,
                            used_fallback=True,
                        )
                    )
            stable_split_anchors = stabilize_face_anchors(
                clip_samples,
                _split_prior,
                max_drift_x=_split_drift,
                max_drift_y=_split_drift,
            )
            clips = []
            for clip, anchor, has_measured_box in zip(
                track.clips,
                stable_split_anchors,
                clip_has_box,
                strict=True,
            ):
                _seg_crop: KdenliveCropSpec | None = None
                _seg_rect = top_rect
                if is_speaker_split:
                    if (
                        clip.timeline_in_frame,
                        clip.duration_frames,
                    ) in _seg_non_screen and not _force_screen_crop_fallback:
                        if has_measured_box:
                            _seg_crop = _closer_split_presenter_crop(
                                source_width=source_width,
                                source_height=source_height,
                                target_width=int(target_width),
                                top_h=top_h,
                                cx=anchor.cx_norm,
                                cy=anchor.cy_norm,
                                bw=anchor.box_w_norm,
                                bh=anchor.box_h_norm,
                            )
                            _seg_rect = _static_rect(
                                0, 0, int(target_width), top_h
                            )
                        else:
                            _seg_crop = None
                            _seg_rect = _cover_area_rect(
                                source_width=source_width,
                                source_height=source_height,
                                area_width=int(target_width),
                                area_height=int(target_height),
                                origin_x=0,
                                origin_y=0,
                                center_x_frac=anchor.cx_norm,
                                center_y_frac=anchor.cy_norm,
                                target_eye_y_ratio=0.5,
                            )
                    else:
                        _seg_crop = _closer_split_presenter_crop(
                            source_width=source_width,
                            source_height=source_height,
                            target_width=int(target_width),
                            top_h=top_h,
                            cx=anchor.cx_norm,
                            cy=anchor.cy_norm,
                            bw=anchor.box_w_norm,
                            bh=anchor.box_h_norm,
                        )
                        _seg_rect = _static_rect(
                            0, 0, int(target_width), top_h
                        )
                else:
                    _seg_crop = _closer_split_presenter_crop(
                        source_width=source_width,
                        source_height=source_height,
                        target_width=int(target_width),
                        top_h=top_h,
                        cx=anchor.cx_norm,
                        cy=anchor.cy_norm,
                        bw=anchor.box_w_norm,
                        bh=anchor.box_h_norm,
                    )
                clips.append(
                    clip.model_copy(
                        update={
                            "crop": _seg_crop,
                            "transform_keyframes": [
                                KdenliveTransformKeyframe.model_validate(dict(_seg_rect))
                            ],
                        }
                    )
                )
            new_tracks.append(track.model_copy(update={"clips": clips}))
        sliced_base = sliced_base.model_copy(update={"tracks": new_tracks})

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
                bottom_media_start_sec=float(bottom_media_start_sec),
                warnings_out=short_warnings,
                source_paths_out=bottom_source_by_asset,
                shared_cache_dir=shared_cache_dir,
            )
            if _unused2:
                short_warnings.append(
                    "short_bottom_media_unused:" + ",".join(path.name for path in _unused2)
                )
            _append_bottom_asset_entries(
                derived_asset_entries,
                _assets2,
                bottom_source_by_asset,
                attribution_index,
                short_duration=short_duration,
                role="broll",
            )
            sliced_base = sliced_base.model_copy(
                update={
                    "assets": [*sliced_base.assets, *_assets2],
                    "tracks": [
                        *sliced_base.tracks,
                        KdenliveTrackSpec(name="V2", kind="video", clips=_clips2),
                    ],
                }
            )
        elif bottom_path is not None:
            _bottom_source_path = bottom_path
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
                    shared_cache_dir=shared_cache_dir,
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
                    shared_cache_dir=shared_cache_dir,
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
                            KdenliveTransformKeyframe.model_validate(dict(bottom_rect))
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
                    short_warnings.append(f"short_bottom_media_autorotated:{original_name}")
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
                    shared_cache_dir=shared_cache_dir,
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
                    fps_num=prepared_probe.fps_num or sliced_base.profile.fps_num,
                    fps_den=prepared_probe.fps_den or sliced_base.profile.fps_den,
                    sample_rate=48000,
                    channels=0,
                    video_index=max(0, prepared_probe.video_stream_index),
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
                            KdenliveTransformKeyframe.model_validate(dict(bottom_rect))
                        ],
                    )
                ]
            else:
                raise ValueError("invalid_bottom_media")
            derived_asset_entries.append(
                _derived_asset_entry(
                    asset_id=bottom_asset.asset_id,
                    path=bottom_asset.path,
                    kind=bottom_asset.kind,
                    start_sec=0.0,
                    end_sec=float(short_duration),
                    duration_sec=float(short_duration),
                    z_hint=10,
                    role="broll",
                    attribution=_attribution_for_source_media(
                        _bottom_source_path,
                        attribution_index,
                        role="bottom",
                    ),
                )
            )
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
            first_clip = (
                video_tracks[0].clips[0] if (video_tracks and video_tracks[0].clips) else None
            )
            new_bottom_assets: list[KdenliveAsset] = []
            if is_speaker_split and video_tracks and video_tracks[0].clips:
                # Screen segments in V2 are pre-cut 1080x960 MKVs
                # cropped away from the facecam (no avfilter.crop,
                # zero presenter leak) placed with a static rect in
                # the bottom half. Full-presenter segments keep
                # full_face in V1 and stay out of V2.
                _mirror_clips = list(video_tracks[0].clips)
                if scene_map_obj is not None:
                    if _force_screen_crop_fallback:
                        short_warnings.append(
                            "screen_speaker_split_no_screen_segments_used_screen_crop"
                        )
                    else:
                        _mirror_clips = [
                            seg_clip
                            for seg_clip in _mirror_clips
                            if (
                                seg_clip.timeline_in_frame,
                                seg_clip.duration_frames,
                            )
                            not in _seg_non_screen
                        ]
                        if not _mirror_clips:
                            short_warnings.append(
                                "screen_speaker_split_no_screen_segments_used_screen_crop"
                            )
                            _mirror_clips = list(video_tracks[0].clips)
                        elif _seg_non_screen:
                            short_warnings.append(
                                "screen_speaker_split_adapted_non_screen_segments"
                            )
                pip_segments_count = len(_mirror_clips)
                bottom_clips: list[KdenliveClipItem] = []
                for _screen_index, seg_clip in enumerate(_mirror_clips, start=1):
                    _clip_start = seg_clip.timeline_in_frame / _fps
                    _clip_end = _clip_start + (seg_clip.duration_frames / _fps)
                    _seg_cx, _seg_cy, _seg_bw, _seg_bh = _segment_face_box(
                        points,
                        clip_start=_clip_start,
                        clip_end=_clip_end,
                    )
                    if scene_map_obj is not None and not points:
                        _seg_cx = _scene_map_segment_cx(
                            scene_map_obj,
                            start_sec=float(start_sec) + _clip_start,
                            end_sec=float(start_sec) + _clip_end,
                            fallback=_seg_cx,
                        )
                    if _fallback_pip is not None:
                        _seg_cx, _seg_cy, _seg_bw, _seg_bh = _fallback_pip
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
                    _screen_asset_id = f"{clean_name}_screen{_screen_index}"
                    _screen_path = _prepare_screen_split_clip(
                        source_video,
                        output
                        / clean_name
                        / "_dados"
                        / "assets"
                        / "broll"
                        / f"{clean_name}_screen_{_screen_index}.mkv",
                        source_in_sec=(seg_clip.source_in_frame / _fps),
                        duration_sec=(seg_clip.duration_frames / _fps),
                        crop_rect=_crop_rect,
                        target_width=int(target_width),
                        bottom_h=bottom_h,
                        fps=_fps,
                        shared_cache_dir=shared_cache_dir,
                    )
                    try:
                        _screen_probe = probe_media(_screen_path)
                    except CoreMediaError as exc:
                        raise ValueError("invalid_screen_split_clip") from exc
                    _screen_frames = int(
                        _screen_probe.total_frames
                        or max(
                            1,
                            int(round(float(_screen_probe.duration_sec) * _fps)),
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
                            fps_num=int(_screen_probe.fps_num or sliced_base.profile.fps_num),
                            fps_den=int(_screen_probe.fps_den or sliced_base.profile.fps_den),
                            sample_rate=48000,
                            channels=0,
                            video_index=max(
                                0,
                                int(_screen_probe.video_stream_index),
                            ),
                            audio_index=-1,
                        )
                    )
                    _screen_duration_sec = (
                        seg_clip.duration_frames / max(1e-6, _fps)
                    )
                    derived_asset_entries.append(
                        _derived_asset_entry(
                            asset_id=_screen_asset_id,
                            path=str(_screen_path),
                            kind="video",
                            start_sec=_clip_start,
                            end_sec=_clip_start + _screen_duration_sec,
                            duration_sec=_screen_duration_sec,
                            z_hint=10,
                            role="screen",
                            attribution=_attribution_for_source_media(
                                source_video,
                                attribution_index,
                                role="screen",
                            ),
                        )
                    )
                    bottom_clips.append(
                        KdenliveClipItem(
                            asset_id=_screen_asset_id,
                            timeline_in_frame=(seg_clip.timeline_in_frame),
                            source_in_frame=0,
                            duration_frames=seg_clip.duration_frames,
                            av_group_key=f"{clean_name}_bottom",
                            crop=None,
                            transform_keyframes=_slot_motion_keyframes(
                                _screen_index - 1,
                                slot_x=0,
                                slot_y=int(top_h),
                                slot_w=int(target_width),
                                slot_h=int(bottom_h),
                                duration_frames=int(seg_clip.duration_frames),
                                fps=_fps,
                            ),
                        )
                    )
            else:
                fallback_asset, bottom_clips = _prepare_single_bottom_cover(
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
                        first_clip.source_in_frame / _fps if first_clip else float(start_sec)
                    ),
                    shared_cache_dir=shared_cache_dir,
                )
                new_bottom_assets.append(fallback_asset)
                derived_asset_entries.append(
                    _derived_asset_entry(
                        asset_id=fallback_asset.asset_id,
                        path=fallback_asset.path,
                        kind=fallback_asset.kind,
                        start_sec=0.0,
                        end_sec=float(short_duration),
                        duration_sec=float(short_duration),
                        z_hint=10,
                        role="broll",
                        attribution=_attribution_for_source_media(
                            source_video,
                            attribution_index,
                            role="bottom",
                        ),
                    )
                )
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
    transcript_out = layout_dados.state_dir / f"{clean_name}_edited_transcript.json"
    job_path_out = layout_dados.state_dir / f"{clean_name}_job_state.json"
    kdenlive_path = short_dir / f"{clean_name}.kdenlive"
    write_json_atomic(base_path, sliced_base)
    write_json_atomic(transcript_out, sliced_transcript)
    if (
        subtitle_path is None
        and _transcript_has_speech(sliced_transcript)
        and (auto_selected or edited_duration >= 30.0)
    ):
        auto_ass = layout_dados.legendas_dir / f"{clean_name}.ass"
        generated_ass = _write_portrait_short_ass(
            sliced_transcript,
            auto_ass,
            short_duration,
        )
        if generated_ass is not None:
            subtitle_path = generated_ass.resolve()

    manifests: dict[str, str] = {}
    completed = ["shorts"]
    shorts_manifest = StageManifest(
        stage="shorts",
        base_video=base.source_video,
        assets=list(derived_asset_entries),
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "layout": layout,
            "requested_layout": requested_layout,
            "effective_layout": effective_layout,
            "layout_notes": layout_notes,
            "source_mode": source_mode,
            "tracking_method": tracking_method,
            "tracking_mode": tracking_mode,
            "tracking_reason": tracking_reason,
            "segment_tracking": segment_tracking,
        },
    )
    shorts_manifest_path = layout_dados.manifests_dir / "shorts.json"
    write_json_atomic(shorts_manifest_path, shorts_manifest)
    manifests["shorts"] = str(shorts_manifest_path.resolve())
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
            meta={
                "tracking_method": tracking_method,
                "tracking_mode": tracking_mode,
                "tracking_reason": tracking_reason,
            },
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
    if not envelope_path:
        envelope_path = _generate_short_audio_envelope(
            source_video=source_video,
            sliced_base=sliced_base,
            state_dir=layout_dados.state_dir,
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
            str(original_job.channel_profile or "") if original_job is not None else ""
        ),
        hide_v1=layout == "faceless_broll"
        or bool(original_job is not None and original_job.hide_v1),
        audio_envelope_path=envelope_path,
        aspect_preset="portrait_9_16",
        safe_area=safe_area_for("portrait_9_16"),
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
    if layout in {"split_screen", "screen_speaker_split"}:
        _apply_split_divider_drawbox(
            kdenlive_path,
            accent_color=facepip_accent_color,
        )
    qa_sheet_path_str = ""
    if generate_qa_sheet:
        qa_timestamps: list[float] | None = [
            fraction * short_duration for fraction in (0.08, 0.24, 0.42, 0.58, 0.76, 0.92)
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
                "qa_sheet_failed: " + str(qa_payload.get("error_code") or "unknown")
            )
    try:
        record_stage_metric(
            short_dir,
            "shorts",
            time.perf_counter() - _create_started,
            {"layout": layout, "short_name": clean_name},
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        short_warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    return ShortCreateResult(
        short_name=clean_name,
        output_dir=str(short_dir.resolve()),
        kdenlive_path=str(kdenlive_path.resolve()),
        job_state_path=str(job_path_out.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_out.resolve()),
        layout=layout,
        effective_layout=effective_layout,
        source_mode=source_mode,
        safe_area=safe_area_for("portrait_9_16").model_dump(mode="json"),
        start_sec=float(start_sec),
        end_sec=float(end_sec),
        duration_sec=short_duration,
        width=int(target_width),
        height=int(target_height),
        face_points=len(points),
        subtitle_ass_path=(str(subtitle_path) if subtitle_path is not None else ""),
        tracking_method=tracking_method,
        tracking_mode=tracking_mode,
        speaker_cx_median=speaker_cx_median,
        qa_sheet_path=qa_sheet_path_str,
        upload_md_path=str(upload_md_path.resolve()),
        segment_tracking=segment_tracking,
        recommended_caption_size="grande",
        recommended_caption_position="lower_third",
        bottom_media_repeat_factor=bottom_media_repeat_factor,
        adapted_non_screen_segments_count=(adapted_non_screen_segments_count),
        pip_segments_count=pip_segments_count,
        layout_notes=layout_notes,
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
    output = Path(output_mp4_path) if output_mp4_path is not None else project.with_suffix(".mp4")
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
