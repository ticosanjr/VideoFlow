"""Kdenlive-first motion pipeline: graphics, 2.5D and text-behind."""

from __future__ import annotations

import hashlib
import json
import math
import os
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
from vf_core.artifact_cache import (
    artifact_cache_path,
    lookup_cached_artifact,
    materialize_cached_artifact,
    store_artifact_file,
)
from vf_core.contracts import (
    AssetEntry,
    AssetTimingMeta,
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
from vf_core.kdenlive import MIN_CAMERA_FX_CLIP_SEC, KdenliveProfile
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.mograph_diversity import ensure_distinct_mograph_items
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
    MotionRenderManifest,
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
from .renderer import ensure_motion_asset_manifest as _ensure_motion_asset_manifest
from .subject_matte import (
    SegmentFrameFn,
    detect_face_band_y,
    matte_model_cached,
    render_foreground_alpha_webm_from_segments,
)
from .templates import (
    compute_min_readable_duration,
    render_template,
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
    from .service import resolve_motion_screen_zone

    if placement.screen_zone:
        return str(placement.screen_zone)
    params = placement.params or {}
    explicit_param = str(params.get("screen_zone") or "").strip()
    if explicit_param:
        return resolve_motion_screen_zone(
            placement.template or "",
            params,
            explicit=explicit_param,
        )
    for raw_dock in (resolved_dock, getattr(placement, "dock", "")):
        dock_value = str(raw_dock or "").strip().casefold()
        if not dock_value or dock_value == "auto":
            continue
        dock_zone = _DOCK_SCREEN_ZONES.get(dock_value)
        if dock_zone is not None:
            return dock_zone
    if placement.kind == "graphic":
        return resolve_motion_screen_zone(
            placement.template or "",
            params,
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


_DOCK_ZONE_RECTS: dict[str, tuple[float, float, float, float]] = {
    "top_left": (0.06, 0.06, 0.44, 0.34),
    "top_right": (0.56, 0.06, 0.94, 0.34),
    "left": (0.04, 0.36, 0.36, 0.78),
    "right": (0.64, 0.36, 0.96, 0.78),
    "bottom": (0.10, 0.72, 0.90, 0.94),
}
_DOCK_PIP_RECTS: dict[str, tuple[float, float, float, float]] = {
    "top_left": (0.06, 0.08, 0.32, 0.34),
    "top_right": (0.68, 0.08, 0.94, 0.34),
}
_DOCK_CAPTION_BANDS: dict[str, tuple[float, float, float, float]] = {
    "bottom": (0.05, 0.80, 0.95, 0.98),
    "lower_third": (0.05, 0.72, 0.95, 0.88),
    "center": (0.05, 0.42, 0.95, 0.58),
}


def _dock_rects_collide(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
    *,
    threshold: float = 0.15,
) -> bool:
    left_x0, left_y0, left_x1, left_y1 = left
    right_x0, right_y0, right_x1, right_y1 = right
    ix0 = max(left_x0, right_x0)
    iy0 = max(left_y0, right_y0)
    ix1 = min(left_x1, right_x1)
    iy1 = min(left_y1, right_y1)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    intersection = (ix1 - ix0) * (iy1 - iy0)
    left_area = max(0.0, left_x1 - left_x0) * max(
        0.0, left_y1 - left_y0
    )
    right_area = max(0.0, right_x1 - right_x0) * max(
        0.0, right_y1 - right_y0
    )
    if left_area <= 0.0 or right_area <= 0.0:
        return False
    union = left_area + right_area - intersection
    iou = intersection / union if union > 0.0 else 0.0
    overlap_ratio = intersection / min(left_area, right_area)
    return max(iou, overlap_ratio) > threshold


def _dock_windows_overlap(
    start_sec: float,
    end_sec: float,
    windows: Sequence[tuple[float, float]],
) -> bool:
    return any(
        start_sec < window_end and end_sec > window_start
        for window_start, window_end in windows
    )


def _pip_windows(
    job: JobState,
    job_path: Path,
    output: Path,
) -> list[tuple[float, float, str]]:
    project_root = resolve_project_root(job_path)
    search_dirs = [
        output / "_dados" / "manifests",
        job_path.parent / "_dados" / "manifests",
        project_root / "_dados" / "manifests",
        output,
        job_path.parent,
        project_root,
        _resolve_path(job_path.parent, job.project_dir or "."),
    ]
    candidates: list[Path] = []
    seen: set[str] = set()
    for raw_manifest in (job.manifests or {}).values():
        if not isinstance(raw_manifest, str) or not raw_manifest.strip():
            continue
        candidate = _resolve_path(job_path.parent, raw_manifest.strip())
        key = str(candidate)
        if key not in seen:
            seen.add(key)
            candidates.append(candidate)
    for directory in search_dirs:
        for name in ("broll.json", "shorts.json", "motion.json"):
            candidate = directory / name
            key = str(candidate)
            if key in seen:
                continue
            seen.add(key)
            if candidate.is_file():
                candidates.append(candidate)
    windows: list[tuple[float, float, str]] = []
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
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            if asset.get("approved") is False:
                continue
            meta = asset.get("meta")
            meta_dict = meta if isinstance(meta, dict) else {}
            role = str(meta_dict.get("role") or "").strip().casefold()
            asset_id = str(asset.get("asset_id") or "").casefold()
            is_pip = bool(
                meta_dict.get("pip_narrator")
                or meta_dict.get("face_pip")
                or meta_dict.get("pip")
                or role in {"face_pip", "narrator_pip", "pip_narrator"}
                or "facepip" in asset_id
                or "face_pip" in asset_id
            )
            if not is_pip:
                continue
            try:
                start_sec = float(asset.get("start_sec") or 0.0)
                end_sec = float(asset.get("end_sec") or 0.0)
            except (TypeError, ValueError):
                continue
            if (
                not math.isfinite(start_sec)
                or not math.isfinite(end_sec)
                or end_sec <= start_sec
            ):
                continue
            corner = str(
                meta_dict.get("pip_corner")
                or meta_dict.get("corner")
                or asset.get("screen_zone")
                or "top_right"
            ).strip().casefold().replace("-", "_")
            if corner == "top":
                corner = "top_right"
            if corner not in _DOCK_PIP_RECTS:
                corner = "top_right"
            windows.append((start_sec, end_sec, corner))
    return sorted(set(windows))


def _caption_position(
    job: JobState,
    job_path: Path,
    output: Path,
) -> str:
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
            _resolve_path(job_path.parent, str(raw_manifest)).parent
        )
    for directory in search_dirs:
        for name in ("captions_plan.json", "caption_plan.json"):
            candidate = directory / name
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
            raw_position = str(
                payload.get("caption_position") or ""
            ).strip().casefold()
            if raw_position in {"lower-third", "lowerthird"}:
                raw_position = "lower_third"
            if raw_position in _DOCK_CAPTION_BANDS:
                return raw_position
    if raw_manifest:
        manifest_path = _resolve_path(job_path.parent, str(raw_manifest))
        if manifest_path.is_file():
            try:
                payload = json.loads(
                    manifest_path.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError):
                payload = {}
            meta = payload.get("meta") if isinstance(payload, dict) else {}
            replay = meta.get("replay_spec") if isinstance(meta, dict) else {}
            if isinstance(replay, dict):
                raw_position = str(
                    replay.get("caption_position") or ""
                ).strip().casefold()
                if raw_position in {"lower-third", "lowerthird"}:
                    raw_position = "lower_third"
                if raw_position in _DOCK_CAPTION_BANDS:
                    return raw_position
    return "bottom"


def _active_pip_corner(
    pip_windows: Sequence[tuple[float, float, str]],
    start_sec: float,
    end_sec: float,
) -> str:
    for window_start, window_end, corner in pip_windows:
        if start_sec < window_end and end_sec > window_start:
            return corner
    return ""


def _dock_collider_rects(
    placement: MotionPlacement,
    scene_map: SceneMap | None,
    *,
    pip_corner: str = "",
    pip_windows: Sequence[tuple[float, float, str]] = (),
    caption_position: str = "",
    caption_windows: Sequence[tuple[float, float]] = (),
) -> list[tuple[float, float, float, float]]:
    start_sec = float(placement.start_sec)
    end_sec = float(placement.end_sec)
    colliders: list[tuple[float, float, float, float]] = []
    active_corners: set[str] = set()
    if pip_corner and pip_corner in _DOCK_PIP_RECTS:
        active_corners.add(pip_corner)
    for window_start, window_end, corner in pip_windows:
        if start_sec < window_end and end_sec > window_start:
            if corner in _DOCK_PIP_RECTS:
                active_corners.add(corner)
    for corner in active_corners:
        colliders.append(_DOCK_PIP_RECTS[corner])
    if caption_windows:
        caption_active = _dock_windows_overlap(
            start_sec,
            end_sec,
            caption_windows,
        )
    else:
        caption_active = bool(caption_position)
    if caption_active:
        colliders.append(
            _DOCK_CAPTION_BANDS.get(
                caption_position,
                _DOCK_CAPTION_BANDS["bottom"],
            )
        )
    if scene_map is not None:
        for segment in scene_map.segments:
            if not bool(getattr(segment, "has_face", False)):
                continue
            if bool(getattr(segment, "is_screen_recording", False)):
                continue
            if bool(getattr(segment, "in_corner", False)):
                continue
            seg_start = float(getattr(segment, "start_sec", 0.0))
            seg_end = float(getattr(segment, "end_sec", 0.0))
            if end_sec <= seg_start or start_sec >= seg_end:
                continue
            cx = float(getattr(segment, "cx", 0.5))
            cy = float(getattr(segment, "cy", 0.5))
            bw = float(getattr(segment, "bw", 0.0) or 0.22)
            bh = float(getattr(segment, "bh", 0.0) or 0.30)
            if bw <= 0.0:
                bw = 0.22
            if bh <= 0.0:
                bh = 0.30
            colliders.append(
                (
                    max(0.0, cx - bw / 2.0),
                    max(0.0, cy - bh / 2.0),
                    min(1.0, cx + bw / 2.0),
                    min(1.0, cy + bh / 2.0),
                )
            )
    return colliders


def _forbidden_dock_zones(
    placement: MotionPlacement,
    scene_map: SceneMap | None,
    *,
    pip_corner: str = "",
    pip_windows: Sequence[tuple[float, float, str]] = (),
    caption_position: str = "",
    caption_windows: Sequence[tuple[float, float]] = (),
) -> set[str]:
    colliders = _dock_collider_rects(
        placement,
        scene_map,
        pip_corner=pip_corner,
        pip_windows=pip_windows,
        caption_position=caption_position,
        caption_windows=caption_windows,
    )
    forbidden: set[str] = set()
    for zone, rect in _DOCK_ZONE_RECTS.items():
        if any(
            _dock_rects_collide(rect, collider)
            for collider in colliders
        ):
            forbidden.add(zone)
    return forbidden


def _is_dynamic_ready_context(*values: Any) -> bool:
    for value in values:
        if "long_dynamic_ready_16x9" in str(value or "").casefold():
            return True
    return False


def _placement_is_site_3d(placement: MotionPlacement) -> bool:
    raw_template = str(getattr(placement, "template", "") or "").strip().casefold()
    if raw_template == "site_3d":
        return True
    local_path = str(getattr(placement, "local_path", "") or "").casefold()
    return "site_3d" in Path(local_path).name


def _preferred_face_side(
    placement: MotionPlacement,
    scene_map: SceneMap | None,
    index: int,
) -> str:
    segment = _scene_segment_at(scene_map, float(placement.start_sec))
    if segment is not None and bool(getattr(segment, "has_face", False)):
        cx = float(getattr(segment, "cx", 0.5))
    else:
        cx = 0.5
    if cx < 0.44:
        return "right"
    if cx > 0.56:
        return "left"
    return "right" if index % 2 == 0 else "left"


def _reassigned_centered_dock(
    forbidden: set[str],
    *,
    prefer_bottom: bool = False,
    preferred: str = "",
) -> str:
    candidate_order = ("top_left", "top_right", "left", "right", "bottom")
    free = [zone for zone in candidate_order if zone not in forbidden]
    if prefer_bottom:
        both_sides_blocked = (
            "left" in forbidden and "right" in forbidden
        )
        no_side_free = not any(
            zone in {"left", "right"} for zone in free
        )
        if (
            (both_sides_blocked or no_side_free)
            and "bottom" in free
        ):
            return "bottom"
    if preferred and preferred not in forbidden:
        return preferred
    if free:
        return free[0]
    if prefer_bottom:
        return "bottom"
    return candidate_order[0]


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


def _shared_mograph_cache_dir(
    shared_cache_dir: str | Path | None = None,
) -> Path | None:
    """Session/workspace shared MoGraph cache when explicitly configured."""
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        return Path(shared_cache_dir).expanduser() / "prepared_motion"
    shared_env = os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
    if shared_env:
        return Path(shared_env).expanduser() / "prepared_motion"
    explicit = os.environ.get("VF_MOGRAPH_CACHE_DIR", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    studio_cache = os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    if studio_cache:
        return Path(studio_cache).expanduser() / "prepared_motion"
    return None


def _shared_mograph_cache_path(
    cache_dir: Path | None,
    digest: str,
) -> Path | None:
    if cache_dir is None or not digest:
        return None
    return artifact_cache_path(
        cache_dir,
        digest,
        suffix=".webm",
    )


def _is_valid_alpha_webm(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size <= 0:
            return False
        return bool(probe_webm_has_alpha(path))
    except Exception:  # noqa: BLE001 - corrupted cache is a miss
        return False


def _is_valid_cached_motion_artifact(path: Path) -> bool:
    """Validate a prepared_motion cache hit: alpha WebM + valid manifest JSON."""
    if not _is_valid_alpha_webm(path):
        return False
    sidecar = _motion_timing_sidecar(path)
    try:
        if not sidecar.is_file() or sidecar.stat().st_size <= 0:
            return False
        manifest = read_json_model(sidecar, MotionRenderManifest)
    except Exception:  # noqa: BLE001 - corrupted cache is a miss
        return False
    return manifest.timing is not None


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


_PEAK_FRAME_RATIO = 0.16
_MIN_CAMERA_FX_CONTINUOUS_SEC = 1.2


def _motion_aspect_preset(profile: KdenliveProfile) -> str:
    if profile.width > profile.height:
        return "landscape_16_9"
    if profile.width < profile.height:
        return "portrait_9_16"
    return "square_1_1"


def _motion_timing_sidecar(path: Path) -> Path:
    return path.with_name(f"{path.name}.manifest.json")


def _copy_manifest_sidecar(source: Path | None, dest: Path) -> None:
    if source is None:
        return
    src_sidecar = _motion_timing_sidecar(source)
    dst_sidecar = _motion_timing_sidecar(dest)
    if not src_sidecar.is_file() or dst_sidecar.is_file():
        return
    try:
        materialize_cached_artifact(
            src_sidecar,
            dst_sidecar,
            copy_fallback=True,
        )
    except (OSError, ValueError):
        return


def _graphic_manifest_spec(
    placement: MotionPlacement,
    *,
    duration_sec: float,
    profile: KdenliveProfile,
) -> MotionGraphicSpec | None:
    if placement.kind != "graphic" or placement.template is None:
        return None
    try:
        return MotionGraphicSpec(
            template=placement.template,
            params=dict(placement.params or {}),
            duration_sec=float(duration_sec),
            width=int(profile.width),
            height=int(profile.height),
            fps=max(1, int(round(profile.fps_num / max(1, profile.fps_den)))),
        )
    except ValidationError:
        return None


def _graphic_timing_payload(
    *,
    local: Path | None,
    dest: Path,
    duration_sec: float,
    has_alpha: bool,
    profile: KdenliveProfile,
    uid: str,
    warnings: list[str],
) -> dict[str, Any]:
    """Preserve rendered timing from the sidecar; fallback closed."""
    dest_sidecar = _motion_timing_sidecar(dest)
    if dest_sidecar.is_file():
        sidecar = dest_sidecar
    else:
        source = local if local is not None else dest
        sidecar = _motion_timing_sidecar(source)
    if not sidecar.is_file():
        warnings.append(f"motion_manifest_missing:{uid}")
    else:
        try:
            manifest = read_json_model(sidecar, MotionRenderManifest)
        except (OSError, ValueError, ValidationError):
            warnings.append(f"motion_manifest_invalid:{uid}")
        else:
            if manifest.timing is not None:
                return manifest.timing.model_dump(mode="json")
            warnings.append(f"motion_manifest_timing_missing:{uid}")
    fallback = AssetTimingMeta(
        duration_ms=int(round(float(duration_sec) * 1000.0)),
        peak_frame_ms=int(
            round(float(duration_sec) * _PEAK_FRAME_RATIO * 1000.0)
        ),
        aspect=_motion_aspect_preset(profile),  # type: ignore[arg-type]
        has_alpha=bool(has_alpha),
        content_hash="",
    )
    return fallback.model_dump(mode="json")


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


def _camera_fx_face_anchor(
    scene_map: SceneMap | None,
    at_sec: float,
) -> dict[str, float] | None:
    """Return the presenter face pivot for V1 camera FX from scene_map."""
    segment = _scene_segment_at(scene_map, at_sec)
    if (
        segment is not None
        and bool(getattr(segment, "has_face", False))
        and not bool(getattr(segment, "is_screen_recording", False))
        and not bool(getattr(segment, "in_corner", False))
    ):
        return {
            "cx_norm": float(getattr(segment, "cx", 0.5)),
            "cy_norm": float(getattr(segment, "cy", 0.42)),
        }
    if scene_map is not None:
        raw_x = getattr(scene_map, "dominant_speaker_x", None)
        raw_y = getattr(scene_map, "dominant_speaker_y", None)
        if raw_x is not None or raw_y is not None:
            return {
                "cx_norm": float(raw_x) if raw_x is not None else 0.5,
                "cy_norm": float(raw_y) if raw_y is not None else 0.42,
            }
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
    *,
    pip_corner: str = "",
    pip_windows: Sequence[tuple[float, float, str]] = (),
    caption_position: str = "",
    caption_windows: Sequence[tuple[float, float]] = (),
    relocate_centered: bool = False,
    prefer_bottom: bool = False,
) -> str:
    """Resolve the on-screen dock that never covers the presenter's face.

    Explicit non-central docks win; centered cards (``dock="center"`` or
    ``template="site_3d"``) are reassigned to a free quadrant when they
    overlap active face/PiP/caption windows (``relocate_centered`` is
    used by the render pipeline; ``prefer_bottom`` favors the bottom
    band for ``long_dynamic_ready_16x9`` when both sides are blocked).
    Footer templates dock at the bottom; screen recordings dock at
    non-intrusive edges; face segments dock on the side opposite the
    face (alternating sides for a centralized presenter). Candidate
    zones avoid spatial collisions with PiP, captions and the face box.
    """
    explicit = str(getattr(placement, "dock", "auto") or "auto")
    params = getattr(placement, "params", None) or {}
    is_site_3d = _placement_is_site_3d(placement)
    position = str(params.get("position") or "").casefold()
    centered_explicit = explicit == "center" or (
        explicit == "auto"
        and position in _POSITION_DOCKS
        and _POSITION_DOCKS[position] == "center"
    )
    if explicit != "auto":
        if centered_explicit and (relocate_centered or is_site_3d):
            colliders = _dock_collider_rects(
                placement,
                scene_map,
                pip_corner=pip_corner,
                pip_windows=pip_windows,
                caption_position=caption_position,
                caption_windows=caption_windows,
            )
            if colliders:
                forbidden = _forbidden_dock_zones(
                    placement,
                    scene_map,
                    pip_corner=pip_corner,
                    pip_windows=pip_windows,
                    caption_position=caption_position,
                    caption_windows=caption_windows,
                )
                return _reassigned_centered_dock(
                    forbidden,
                    prefer_bottom=prefer_bottom,
                    preferred=_preferred_face_side(
                        placement, scene_map, index
                    ),
                )
        return explicit
    if placement.kind != "graphic":
        return "bottom"
    if position in _POSITION_DOCKS:
        position_dock = _POSITION_DOCKS[position]
        if (
            position_dock == "center"
            and (relocate_centered or is_site_3d)
            and _dock_collider_rects(
                placement,
                scene_map,
                pip_corner=pip_corner,
                pip_windows=pip_windows,
                caption_position=caption_position,
                caption_windows=caption_windows,
            )
        ):
            forbidden = _forbidden_dock_zones(
                placement,
                scene_map,
                pip_corner=pip_corner,
                pip_windows=pip_windows,
                caption_position=caption_position,
                caption_windows=caption_windows,
            )
            return _reassigned_centered_dock(
                forbidden,
                prefer_bottom=prefer_bottom,
                preferred=_preferred_face_side(
                    placement, scene_map, index
                ),
            )
        return position_dock
    forbidden = _forbidden_dock_zones(
        placement,
        scene_map,
        pip_corner=pip_corner,
        pip_windows=pip_windows,
        caption_position=caption_position,
        caption_windows=caption_windows,
    )
    start_sec = float(placement.start_sec)
    end_sec = float(placement.end_sec)
    dynamic_collision_context = bool(
        pip_corner
        or _dock_windows_overlap(
            start_sec,
            end_sec,
            [
                (window_start, window_end)
                for window_start, window_end, _corner in pip_windows
            ],
        )
        or caption_windows
        and _dock_windows_overlap(
            start_sec,
            end_sec,
            caption_windows,
        )
        or (caption_position and not caption_windows)
        or is_site_3d
    )
    candidate_order = ("top_left", "top_right", "left", "right", "bottom")
    if dynamic_collision_context:
        return _reassigned_centered_dock(
            forbidden,
            prefer_bottom=prefer_bottom,
        )
    segment = _scene_segment_at(scene_map, float(placement.start_sec))
    horizontal = placement.template in _FOOTER_TEMPLATES
    if segment is not None and segment.is_screen_recording:
        preferred = "bottom" if horizontal else "top_left"
    elif horizontal:
        preferred = "bottom"
    elif segment is not None and not segment.has_face:
        preferred = "bottom"
    else:
        if segment is not None and segment.has_face:
            cx = float(segment.cx)
        else:
            # No scene_map (or no segment at start): assume a
            # centralized presenter — the safe default.
            cx = 0.5
        if cx < 0.44:
            preferred = "right"
        elif cx > 0.56:
            preferred = "left"
        else:
            preferred = "right" if index % 2 == 0 else "left"
    if preferred not in forbidden:
        return preferred
    for zone in candidate_order:
        if zone not in forbidden:
            return zone
    return candidate_order[0]


def _normalize_placements(
    parsed: list[MotionPlacement],
    transcript: EditedTranscript,
    edited_duration: float,
    *,
    profile_theme: str = "",
    scene_map: SceneMap | None = None,
    occupancy: Any = None,
    ensure_distinct: bool = True,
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
    graphic_indices: list[int] = []
    graphic_items: list[dict[str, Any]] = []
    for index, placement in enumerate(normalized):
        if placement.kind != "graphic" or placement.template is None:
            continue
        window = max(
            0.0, float(placement.end_sec - placement.start_sec)
        )
        duration_sec = (
            float(placement.duration_sec)
            if (placement.duration_sec or 0.0) > 0.0
            else window
        )
        graphic_indices.append(index)
        graphic_items.append(
            {
                "asset_id": placement.asset_id,
                "family": "template",
                "template": placement.template,
                "params": dict(placement.params or {}),
                "duration_sec": duration_sec,
                "dock": placement.dock,
                "theme": placement.theme,
                "theme_path": placement.theme_path,
            }
        )
    if graphic_items and ensure_distinct:
        varied_items = ensure_distinct_mograph_items(graphic_items)
        for index, varied_item in zip(
            graphic_indices, varied_items, strict=True
        ):
            current = normalized[index]
            varied_params = varied_item.get("params")
            if (
                isinstance(varied_params, dict)
                and varied_params != current.params
            ):
                normalized[index] = current.model_copy(
                    update={"params": varied_params}
                )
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
    defer_compile: bool = False,
    shared_cache_dir: str | Path | None = None,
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
            shared_cache_dir=shared_cache_dir,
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
    min_camera_fx_continuous = max(
        float(MIN_CAMERA_FX_CLIP_SEC),
        min(
            _MIN_CAMERA_FX_CONTINUOUS_SEC,
            edited_duration / 24.0,
        ),
    )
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
        ensure_distinct=False,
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
            dest = artifact_path_by_index.get(
                item_index,
                assets_dir / f"{uid}.webm",
            )
            pre_rendered = local is not None
            pre_rendered_alpha = False
            _shared_stored_path: Path | None = None
            duplicate_owner = duplicate_map.get(item_index)
            if duplicate_owner is not None:
                dest = artifact_path_by_index.get(
                    duplicate_owner,
                    assets_dir / f"{uids[duplicate_owner]}.webm",
                )
                pre_rendered_alpha = local is not None
                _copy_manifest_sidecar(local, dest)
                try:
                    probe = probe_media(dest)
                except CoreMediaError as exc:
                    raise ValueError("invalid_motion_webm") from exc
                item_has_alpha = bool(probe_webm_has_alpha(dest))
            elif pre_rendered:
                assert local is not None
                if local.suffix.casefold() != ".webm":
                    raise ValueError("motion_webm_missing_alpha")
                if not probe_webm_has_alpha(local):
                    raise ValueError("motion_webm_missing_alpha")
                pre_rendered_alpha = True
                local_hash = hashlib.sha256(local.read_bytes()).hexdigest()
                existing_local = local_webm_owner.get(local_hash)
                if existing_local is not None:
                    local_owner, local_dest = existing_local
                    duplicate_map[item_index] = local_owner
                    dest = local_dest
                    artifact_path_by_index[item_index] = local_dest
                    _copy_manifest_sidecar(local, dest)
                    try:
                        probe = probe_media(dest)
                    except CoreMediaError as exc:
                        raise ValueError("invalid_motion_webm") from exc
                    item_has_alpha = bool(probe_webm_has_alpha(dest))
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if local.resolve() != dest.resolve():
                        materialize_cached_artifact(
                            local,
                            dest,
                            copy_fallback=True,
                        )
                    _copy_manifest_sidecar(local, dest)
                    local_webm_owner[local_hash] = (item_index, dest)
                    try:
                        probe = probe_media(dest)
                    except CoreMediaError as exc:
                        raise ValueError("invalid_motion_webm") from exc
                    item_has_alpha = bool(probe_webm_has_alpha(dest))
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
                        _shared_path = _shared_mograph_cache_path(
                            shared_mograph_cache_dir,
                            _digest,
                        )
                        if _shared_path is not None:
                            try:
                                _shared_stored_path = store_artifact_file(
                                    shared_mograph_cache_dir,  # type: ignore[arg-type]
                                    _digest,
                                    dest,
                                    suffix=".webm",
                                    validator=_is_valid_alpha_webm,
                                )
                            except (OSError, ValueError, RuntimeError):
                                pass
                item_has_alpha = bool(
                    pre_rendered_alpha
                    or probe_webm_has_alpha(dest)
                )
            timing_duration = (
                float(placement.duration_sec)
                if (placement.duration_sec or 0) > 0
                else duration
            )
            _graphic_spec = _graphic_manifest_spec(
                placement,
                duration_sec=timing_duration,
                profile=profile,
            )
            _ensure_motion_asset_manifest(
                dest,
                _graphic_spec,
                template_name=str(placement.template or ""),
                has_alpha=bool(item_has_alpha),
                duration_sec=timing_duration,
                width=int(profile.width),
                height=int(profile.height),
            )
            timing_payload = _graphic_timing_payload(
                local=local,
                dest=dest,
                duration_sec=timing_duration,
                has_alpha=bool(item_has_alpha),
                profile=profile,
                uid=uid,
                warnings=warnings,
            )
            _ensure_motion_asset_manifest(
                dest,
                _graphic_spec,
                timing=timing_payload,
                template_name=str(placement.template or ""),
                has_alpha=bool(item_has_alpha),
                duration_sec=timing_duration,
                width=int(profile.width),
                height=int(profile.height),
            )
            if (
                _shared_stored_path is not None
                and _shared_stored_path.is_file()
            ):
                try:
                    _ensure_motion_asset_manifest(
                        _shared_stored_path,
                        _graphic_spec,
                        timing=timing_payload,
                        template_name=str(placement.template or ""),
                        has_alpha=bool(item_has_alpha),
                        duration_sec=timing_duration,
                        width=int(profile.width),
                        height=int(profile.height),
                    )
                except (OSError, ValueError):
                    pass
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
                        "timing": timing_payload,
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
            if duration < min_camera_fx_continuous - 1e-9:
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
                            anchor=_camera_fx_face_anchor(
                                _scene_map,
                                float(placement.start_sec),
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
            _ensure_motion_asset_manifest(
                sign_dest,
                template_name="kinetic_title",
                has_alpha=bool(item_has_alpha),
                duration_sec=duration,
                width=int(profile.width),
                height=int(profile.height),
            )
            if presenter_dest.is_file():
                _ensure_motion_asset_manifest(
                    presenter_dest,
                    duration_sec=duration,
                    width=int(profile.width),
                    height=int(profile.height),
                )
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
        caption_position = _caption_position(job, job_path, output)
        pip_windows = _pip_windows(job, job_path, output)
        dynamic_ready_context = _is_dynamic_ready_context(
            output,
            job_path,
            job.job_id,
            job.project_dir,
            job.channel_profile,
            job.source_video,
            job.base_video,
            getattr(_scene_map, "source_video", "") if _scene_map else "",
            *(job.manifests or {}).values(),
        )
        has_face_context = bool(
            _scene_map is not None
            and any(
                bool(getattr(segment, "has_face", False))
                and not bool(
                    getattr(segment, "is_screen_recording", False)
                )
                and not bool(getattr(segment, "in_corner", False))
                for segment in _scene_map.segments
            )
        )
        _dock_by_index: dict[int, str] = {}
        for _idx, (_placement, _local) in enumerate(resolved):
            if _placement.kind != "graphic":
                continue
            active_pip_corner = _active_pip_corner(
                pip_windows,
                float(_placement.start_sec),
                float(_placement.end_sec),
            )
            params = getattr(_placement, "params", None) or {}
            explicit_centered = (
                str(getattr(_placement, "dock", "auto") or "auto")
                == "center"
                or _placement_is_site_3d(_placement)
                or str(params.get("position") or "").casefold() == "center"
            )
            footer_auto = (
                str(getattr(_placement, "dock", "auto") or "auto")
                == "auto"
                and not explicit_centered
                and getattr(_placement, "template", None)
                in _FOOTER_TEMPLATES
                and str(params.get("position") or "").casefold()
                not in _POSITION_DOCKS
            )
            spatial_context = (
                active_pip_corner
                or has_face_context
                or explicit_centered
                or not footer_auto
            )
            dock_kwargs: dict[str, Any] = {}
            if active_pip_corner:
                dock_kwargs["pip_corner"] = active_pip_corner
            if pip_windows and spatial_context:
                dock_kwargs["pip_windows"] = pip_windows
            if caption_windows and spatial_context:
                dock_kwargs["caption_position"] = caption_position
                dock_kwargs["caption_windows"] = caption_windows
            _dock_by_index[_idx] = _resolve_face_safe_dock(
                _placement,
                _scene_map,
                _idx,
                warnings,
                relocate_centered=True,
                prefer_bottom=dynamic_ready_context,
                **dock_kwargs,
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
        duplicate_map: dict[int, int] = {}
        digest_owner: dict[str, int] = {}
        local_webm_owner: dict[str, tuple[int, Path]] = {}
        artifact_path_by_index: dict[int, Path] = {}
        disk_digest_owner: dict[str, Path] = {}
        shared_mograph_cache_dir = _shared_mograph_cache_dir(
            shared_cache_dir
        )
        for _sidecar in sorted(assets_dir.glob(".*.hash")):
            _owner_uid = _sidecar.name[1:-len(".hash")]
            _owner_path = assets_dir / f"{_owner_uid}.webm"
            if not _owner_uid or not _owner_path.is_file():
                continue
            try:
                _sidecar_digest = _sidecar.read_text(
                    encoding="utf-8"
                ).strip()
            except OSError:
                continue
            if _sidecar_digest:
                disk_digest_owner.setdefault(_sidecar_digest, _owner_path)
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
            existing_owner = digest_owner.get(_digest)
            if existing_owner is not None:
                duplicate_map[_idx] = existing_owner
                artifact_path_by_index[_idx] = artifact_path_by_index.get(
                    existing_owner,
                    assets_dir / f"{uids[existing_owner]}.webm",
                )
                continue
            digest_owner[_digest] = _idx
            _own_dest = assets_dir / f"{uids[_idx]}.webm"
            if _webm_cache_hit(assets_dir, uids[_idx], _digest):
                cached_indices.add(_idx)
                artifact_path_by_index[_idx] = _own_dest
                continue
            _disk_owner = disk_digest_owner.get(_digest)
            if _disk_owner is not None and probe_webm_has_alpha(
                _disk_owner
            ):
                cached_indices.add(_idx)
                artifact_path_by_index[_idx] = _disk_owner
                continue
            _shared_path = (
                lookup_cached_artifact(
                    shared_mograph_cache_dir,
                    _digest,
                    suffix=".webm",
                    validator=_is_valid_cached_motion_artifact,
                )
                if shared_mograph_cache_dir is not None
                else None
            )
            if _shared_path is not None:
                try:
                    materialize_cached_artifact(
                        _shared_path,
                        _own_dest,
                        copy_fallback=True,
                    )
                    _copy_manifest_sidecar(_shared_path, _own_dest)
                    write_text_atomic(
                        assets_dir / f".{uids[_idx]}.hash",
                        _digest + "\n",
                    )
                    cached_indices.add(_idx)
                    artifact_path_by_index[_idx] = _own_dest
                    continue
                except OSError:
                    pass
            artifact_path_by_index[_idx] = _own_dest
        html_jobs = _html_render_jobs(
            resolved,
            uids,
            assets_dir,
            bottom_safe_by_index,
            cached_indices=frozenset(cached_indices | set(duplicate_map)),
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
            rendered_owners: dict[str, tuple[int, Path]] = {}
            for _key in sorted(rendered_probes):
                owner_index = int(_key)
                if owner_index in duplicate_map:
                    continue
                owner_dest = assets_dir / f"{uids[owner_index]}.webm"
                if not owner_dest.is_file():
                    continue
                try:
                    file_digest = hashlib.sha256(
                        owner_dest.read_bytes()
                    ).hexdigest()
                except OSError:
                    continue
                existing = rendered_owners.get(file_digest)
                if existing is None:
                    rendered_owners[file_digest] = (owner_index, owner_dest)
                    continue
                canonical_owner, _canonical_path = existing
                if owner_dest.is_file():
                    duplicate_map[owner_index] = canonical_owner
                    artifact_path_by_index[owner_index] = _canonical_path
                    owner_dest.unlink(missing_ok=True)
                    (assets_dir / f".{uids[owner_index]}.hash").unlink(
                        missing_ok=True
                    )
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
    for entry in entries:
        entry_path = Path(str(entry.path or "")).expanduser()
        if entry_path.suffix.casefold() != ".webm":
            continue
        entry_meta = entry.meta if isinstance(entry.meta, dict) else {}
        raw_timing = entry_meta.get("timing")
        _ensure_motion_asset_manifest(
            entry_path,
            timing=raw_timing if isinstance(raw_timing, dict) else None,
            template_name=str(entry_meta.get("template") or ""),
            has_alpha=bool(
                entry.has_alpha
                or entry_meta.get("has_alpha") is True
            ),
        )
    asset_timings = {
        entry.asset_id: dict(entry.meta["timing"])
        for entry in entries
        if isinstance(entry.meta, dict)
        and isinstance(entry.meta.get("timing"), dict)
    }
    manifest = StageManifest(
        stage="motion",
        base_video=job.base_video or job.source_video,
        assets=entries,
        kdenlive_path="" if defer_compile else str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "warnings": list(warnings),
            "asset_timings": asset_timings,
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
    if defer_compile:
        write_json_atomic(manifest_path, manifest)
    else:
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

    if not defer_compile:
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
        kdenlive_path="" if defer_compile else str(kdenlive_path.resolve()),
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
    shared_cache_dir: str | Path | None = None,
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
                    shared_cache_dir=shared_cache_dir,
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

