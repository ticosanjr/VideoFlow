"""Deterministic Kdenlive 26.08.2 (MLT 7.43.0) project compiler."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import threading
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import KdenliveGuide
from .ffmpeg import CoreMediaError, MediaProbe, probe_media

MLT_VERSION = "7.43.0"
KDENLIVE_VERSION = "26.08.2"
DOCUMENT_VERSION = "1.1"
KDENLIVE_SEQUENCE_TYPE = "17"
HASH_EDGE_BYTES = 1_000_000
HASH_FULL_LIMIT = 2_000_000
MIN_CAMERA_FX_CLIP_SEC = 0.50

_PROFILE_IDS = {
    (1920, 1080, 24, 1): "atsc_1080p_24",
    (1920, 1080, 25, 1): "atsc_1080p_25",
    (1920, 1080, 30, 1): "atsc_1080p_30",
    (1920, 1080, 50, 1): "atsc_1080p_50",
    (1920, 1080, 60, 1): "atsc_1080p_60",
    (1920, 1080, 24000, 1001): "atsc_1080p_2398",
    (1920, 1080, 30000, 1001): "atsc_1080p_2997",
    (1920, 1080, 60000, 1001): "atsc_1080p_5994",
    (1280, 720, 24, 1): "atsc_720p_24",
    (1280, 720, 25, 1): "atsc_720p_25",
    (1280, 720, 30, 1): "atsc_720p_30",
    (1280, 720, 50, 1): "atsc_720p_50",
    (1280, 720, 60, 1): "atsc_720p_60",
    (1280, 720, 24000, 1001): "atsc_720p_2398",
    (1280, 720, 30000, 1001): "atsc_720p_2997",
    (1280, 720, 60000, 1001): "atsc_720p_5994",
    (1080, 1920, 30, 1): "vertical_hd_30",
    (1080, 1920, 60, 1): "vertical_hd_60",
    (3840, 2160, 24, 1): "uhd_2160p_24",
    (3840, 2160, 25, 1): "uhd_2160p_25",
    (3840, 2160, 30, 1): "uhd_2160p_30",
    (3840, 2160, 50, 1): "uhd_2160p_50",
    (3840, 2160, 60, 1): "uhd_2160p_60",
}


class KdenliveProfile(BaseModel):
    """Project profile with automatically reduced display aspect."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    description: str = ""
    profile_id: str = ""
    colorspace: int = Field(default=709, ge=0)

    @property
    def display_aspect_num(self) -> int:
        divisor = math.gcd(self.width, self.height)
        return self.width // divisor

    @property
    def display_aspect_den(self) -> int:
        divisor = math.gcd(self.width, self.height)
        return self.height // divisor

    @property
    def resolved_profile_id(self) -> str:
        if self.profile_id:
            return self.profile_id
        known = _PROFILE_IDS.get((self.width, self.height, self.fps_num, self.fps_den))
        if known:
            return known
        return f"{self.width}x{self.height}_{self.fps_num}_{self.fps_den}"

    @property
    def resolved_description(self) -> str:
        if self.description:
            return self.description
        return f"{self.width}x{self.height} {self.fps_num}/{self.fps_den} fps"


class KdenliveAsset(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    asset_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    kind: Literal["video", "audio", "image"]
    duration_frames: int = Field(gt=0)
    width: int = Field(default=0, ge=0)
    height: int = Field(default=0, ge=0)
    fps_num: int = Field(default=0, ge=0)
    fps_den: int = Field(default=1, gt=0)
    sample_rate: int = Field(default=48000, gt=0)
    channels: int = Field(default=2, ge=0)
    video_index: int = 0
    audio_index: int = 1
    bit_rate: int = Field(default=0, ge=0)
    file_size: int = Field(default=0, ge=0)


class KdenliveTransformKeyframe(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    frame_offset: int = Field(ge=0)
    x: int
    y: int
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    rotation: float = 0.0


class KdenliveVolumeKeyframe(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    frame_offset: int = Field(ge=0)
    db: float


class KdenliveCropSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    left: int = Field(default=0, ge=0)
    right: int = Field(default=0, ge=0)
    top: int = Field(default=0, ge=0)
    bottom: int = Field(default=0, ge=0)


class KdenliveCornersSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    tl_x: float = Field(ge=0.0, le=1.0)
    tl_y: float = Field(ge=0.0, le=1.0)
    tr_x: float = Field(ge=0.0, le=1.0)
    tr_y: float = Field(ge=0.0, le=1.0)
    br_x: float = Field(ge=0.0, le=1.0)
    br_y: float = Field(ge=0.0, le=1.0)
    bl_x: float = Field(ge=0.0, le=1.0)
    bl_y: float = Field(ge=0.0, le=1.0)
    feather: float = Field(default=0.0, ge=0.0, le=1.0)


class KdenliveClipItem(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    asset_id: str = Field(min_length=1)
    timeline_in_frame: int = Field(ge=0)
    source_in_frame: int = Field(ge=0)
    duration_frames: int = Field(gt=0)
    av_group_key: str = ""
    fade_in_frames: int = Field(default=0, ge=0)
    fade_out_frames: int = Field(default=0, ge=0)
    video_fade_in_frames: int = Field(default=0, ge=0)
    video_fade_out_frames: int = Field(default=0, ge=0)
    transform_keyframes: list[KdenliveTransformKeyframe] = Field(default_factory=list)
    volume_keyframes: list[KdenliveVolumeKeyframe] = Field(default_factory=list)
    gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)
    crop: KdenliveCropSpec | None = None
    corners: KdenliveCornersSpec | None = None


class KdenliveTrackSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    name: str = Field(min_length=1)
    kind: Literal["audio", "video"]
    clips: list[KdenliveClipItem] = Field(default_factory=list)
    mute: bool = False
    hide: bool = False
    gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)


class KdenliveProjectSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    profile: KdenliveProfile
    assets: list[KdenliveAsset]
    tracks: list[KdenliveTrackSpec]
    subtitle_ass_path: str = ""
    sequence_name: str = "Sequence 1"
    guides: list[KdenliveGuide] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_project(self) -> KdenliveProjectSpec:
        if not any(track.kind == "audio" for track in self.tracks):
            raise ValueError("kdenlive_project_requires_audio_track")
        if not any(track.kind == "video" for track in self.tracks):
            raise ValueError("kdenlive_project_requires_video_track")
        asset_ids = [asset.asset_id for asset in self.assets]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("kdenlive_duplicate_asset_id")
        known = set(asset_ids)
        for track in self.tracks:
            for clip in track.clips:
                if clip.asset_id not in known:
                    raise ValueError(f"kdenlive_unknown_asset_id: {clip.asset_id}")
        return self


def frames_to_mlt_timecode(
    frame: int,
    fps_num: int,
    fps_den: int,
) -> str:
    """Convert an integral frame boundary to an MLT HH:MM:SS.mmm timecode."""
    if frame < 0:
        raise ValueError("frame must be >= 0")
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("fps must be positive")
    total_ms = int(round((frame * fps_den * 1000) / fps_num))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


_KDENLIVE_HASH_CACHE_LIMIT = 1024
_KDENLIVE_HASH_CACHE: dict[tuple[str, int, int], str] = {}
_KDENLIVE_HASH_LOCK = threading.Lock()


_KDENLIVE_ASSET_CACHE_LIMIT = 2048
_KDENLIVE_ASSET_CACHE: dict[
    tuple[str, int, int],
    tuple[int, str, MediaProbe | None],
] = {}
_KDENLIVE_ASSET_CACHE_LOCK = threading.Lock()


def clear_kdenlive_asset_cache() -> None:
    """Clear the stat-keyed Kdenlive asset metadata cache."""
    with _KDENLIVE_ASSET_CACHE_LOCK:
        _KDENLIVE_ASSET_CACHE.clear()


def clear_kdenlive_hash_cache() -> None:
    """Clear the stat-keyed Kdenlive referenced-file hash cache."""
    with _KDENLIVE_HASH_LOCK:
        _KDENLIVE_HASH_CACHE.clear()
    clear_kdenlive_asset_cache()


def compute_kdenlive_file_hash(path: Path) -> str:
    """Hash a Kdenlive referenced file using the edge rule for large files."""
    file_path = Path(path)
    try:
        resolved = file_path.expanduser().resolve()
        is_file = resolved.is_file()
    except OSError:
        resolved = file_path.expanduser()
        is_file = False
    if not is_file:
        return hashlib.md5(file_path.as_posix().encode("utf-8")).hexdigest()
    stat = resolved.stat()
    cache_key = (
        os.path.normcase(str(resolved)),
        int(stat.st_size),
        int(stat.st_mtime_ns),
    )
    with _KDENLIVE_HASH_LOCK:
        cached = _KDENLIVE_HASH_CACHE.pop(cache_key, None)
        if cached is not None:
            _KDENLIVE_HASH_CACHE[cache_key] = cached
            return cached
    size = int(stat.st_size)
    if size > HASH_FULL_LIMIT:
        with resolved.open("rb") as handle:
            first = handle.read(HASH_EDGE_BYTES)
            handle.seek(-HASH_EDGE_BYTES, os.SEEK_END)
            last = handle.read(HASH_EDGE_BYTES)
        digest = hashlib.md5(first + last).hexdigest()
    else:
        digest = hashlib.md5(resolved.read_bytes()).hexdigest()
    with _KDENLIVE_HASH_LOCK:
        _KDENLIVE_HASH_CACHE[cache_key] = digest
        if len(_KDENLIVE_HASH_CACHE) > _KDENLIVE_HASH_CACHE_LIMIT:
            _KDENLIVE_HASH_CACHE.pop(next(iter(_KDENLIVE_HASH_CACHE)))
    return digest


def _asset_cache_key(
    resolved: Path,
) -> tuple[tuple[str, int, int], os.stat_result] | None:
    try:
        stat = resolved.stat()
    except OSError:
        return None
    return (
        (
            os.path.normcase(str(resolved)),
            int(stat.st_size),
            int(stat.st_mtime_ns),
        ),
        stat,
    )


def _load_kdenlive_asset_metadata(
    path: Path,
    *,
    file_size_hint: int = 0,
) -> tuple[int, str, MediaProbe | None]:
    """Return cached ``(file_size, file_hash, probe)`` for an asset path."""
    expanded = Path(path).expanduser()
    try:
        resolved = expanded.resolve()
        is_file = resolved.is_file()
    except OSError:
        resolved = expanded
        is_file = False
    if not is_file:
        return (
            int(file_size_hint or 0),
            compute_kdenlive_file_hash(expanded),
            None,
        )
    key_info = _asset_cache_key(resolved)
    if key_info is None:
        return (
            int(file_size_hint or 0),
            compute_kdenlive_file_hash(expanded),
            None,
        )
    cache_key, stat = key_info
    with _KDENLIVE_ASSET_CACHE_LOCK:
        cached = _KDENLIVE_ASSET_CACHE.get(cache_key)
    if cached is not None:
        return cached
    file_size = int(stat.st_size)
    file_hash = compute_kdenlive_file_hash(resolved)
    probe: MediaProbe | None
    try:
        probe = probe_media(resolved)
    except (CoreMediaError, OSError, ValueError):
        probe = None
    metadata = (file_size, file_hash, probe)
    with _KDENLIVE_ASSET_CACHE_LOCK:
        _KDENLIVE_ASSET_CACHE[cache_key] = metadata
        if len(_KDENLIVE_ASSET_CACHE) > _KDENLIVE_ASSET_CACHE_LIMIT:
            _KDENLIVE_ASSET_CACHE.pop(
                next(iter(_KDENLIVE_ASSET_CACHE))
            )
    return metadata


def load_kdenlive_asset_metadata(
    path: Path,
    *,
    file_size_hint: int = 0,
) -> tuple[int, str, MediaProbe | None]:
    """Public wrapper around the shared stat-keyed asset metadata cache."""
    return _load_kdenlive_asset_metadata(
        path,
        file_size_hint=file_size_hint,
    )


def _prefetch_kdenlive_asset_metadata(
    assets: list[KdenliveAsset],
) -> dict[str, tuple[int, str, MediaProbe | None]]:
    """Resolve unique asset paths/metadata in parallel with caching."""
    requested: list[
        tuple[str, tuple[str, int, int] | None, Path, int]
    ] = []
    unique_jobs: dict[tuple[str, int, int], Path] = {}
    hints: dict[tuple[str, int, int], int] = {}
    for asset in assets:
        expanded = Path(asset.path).expanduser()
        try:
            resolved = expanded.resolve()
            is_file = resolved.is_file()
        except OSError:
            resolved = expanded
            is_file = False
        path_for_fs = resolved if is_file else expanded
        key_info = _asset_cache_key(path_for_fs) if is_file else None
        cache_key = key_info[0] if key_info is not None else None
        if cache_key is not None:
            with _KDENLIVE_ASSET_CACHE_LOCK:
                cached = _KDENLIVE_ASSET_CACHE.get(cache_key)
            if cached is not None:
                requested.append(
                    (asset.asset_id, cache_key, path_for_fs, cached[0])
                )
                continue
            unique_jobs.setdefault(cache_key, path_for_fs)
            hints[cache_key] = max(
                hints.get(cache_key, 0),
                int(asset.file_size or 0),
            )
        requested.append(
            (
                asset.asset_id,
                cache_key,
                path_for_fs,
                int(asset.file_size or 0),
            )
        )
    computed: dict[tuple[str, int, int], tuple[int, str, MediaProbe | None]] = {}
    if len(unique_jobs) == 1:
        key, resolved = next(iter(unique_jobs.items()))
        computed[key] = _load_kdenlive_asset_metadata(
            resolved,
            file_size_hint=hints.get(key, 0),
        )
    elif unique_jobs:
        max_workers = min(4, os.cpu_count() or 2)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                key: executor.submit(
                    _load_kdenlive_asset_metadata,
                    resolved,
                    file_size_hint=hints.get(key, 0),
                )
                for key, resolved in unique_jobs.items()
            }
            for key, future in futures.items():
                computed[key] = future.result()
    result: dict[str, tuple[int, str, MediaProbe | None]] = {}
    unresolved: list[tuple[str, Path, int]] = []
    for asset_id, cache_key, resolved, size_hint in requested:
        if cache_key is not None and cache_key in computed:
            result[asset_id] = computed[cache_key]
        elif cache_key is not None:
            with _KDENLIVE_ASSET_CACHE_LOCK:
                cached = _KDENLIVE_ASSET_CACHE.get(cache_key)
            if cached is not None:
                result[asset_id] = cached
            else:
                unresolved.append((asset_id, resolved, size_hint))
        else:
            unresolved.append((asset_id, resolved, size_hint))
    for asset_id, resolved, size_hint in unresolved:
        result[asset_id] = _load_kdenlive_asset_metadata(
            resolved,
            file_size_hint=size_hint,
        )
    return result


def _property(parent: ET.Element, name: str, value: object) -> None:
    prop = ET.SubElement(parent, "property", name=name)
    prop.text = str(value)


def _asset_path(
    raw_path: str,
    output_dir: Path,
    *,
    use_relative_inside_root: bool,
) -> str:
    path = Path(raw_path).expanduser()
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    if use_relative_inside_root:
        try:
            return resolved.relative_to(output_dir.resolve()).as_posix()
        except ValueError:
            pass
    return resolved.as_posix()


def _asset_clip_type(asset: KdenliveAsset) -> str:
    if asset.kind == "audio":
        return "1"
    if asset.kind == "image":
        return "2"
    return "0"


def _asset_file_size(asset: KdenliveAsset) -> int:
    if asset.file_size > 0:
        return asset.file_size
    path = Path(asset.path).expanduser()
    return path.stat().st_size if path.is_file() else 0


_BIN_FOLDERS = (
    (10, "A-Roll"),
    (11, "Audio"),
    (12, "B-Roll"),
    (13, "Motion"),
)


def _asset_folder_id(asset: KdenliveAsset) -> int:
    if asset.kind == "audio":
        return 11
    path_text = asset.path.replace("\\", "/").casefold()
    asset_id = asset.asset_id.casefold()
    path_parts = {part.casefold() for part in Path(path_text).parts}
    haystack = f"{path_text} {asset_id}"
    if (
        "motion" in path_parts
        or "mograph" in path_parts
        or "motion" in asset_id
        or "mograph" in asset_id
        or "motion" in Path(path_text).name.casefold()
    ):
        return 13
    if (
        "broll" in path_parts
        or "b-roll" in path_parts
        or "b_roll" in path_parts
        or "broll" in asset_id
        or "b-roll" in asset_id
        or "b_roll" in asset_id
        or any(
            marker in Path(path_text).name.casefold()
            for marker in ("broll", "b-roll", "b_roll")
        )
    ):
        return 12
    if asset_id == "source" or any(
        marker in haystack for marker in ("a_roll", "a-roll", "aroll")
    ):
        return 10
    return -1


def _append_asset_element(
    parent: ET.Element,
    asset: KdenliveAsset,
    *,
    profile: KdenliveProfile,
    mlt_id: str,
    kdenlive_id: int,
    control_uuid: str,
    path_string: str,
    folder_id: int = -1,
    clone: bool = False,
    test_audio: str = "0",
    test_image: str = "0",
    file_size: int | None = None,
    file_hash: str | None = None,
) -> ET.Element:
    asset_length = max(1, int(asset.duration_frames))
    out = frames_to_mlt_timecode(
        asset_length - 1,
        profile.fps_num,
        profile.fps_den,
    )
    if asset.kind == "image":
        element = ET.SubElement(
            parent,
            "producer",
            id=mlt_id,
            out=out,
            mlt_service="qimage",
        )
        _property(element, "mlt_service", "qimage")
        _property(element, "length", asset_length)
        _property(element, "eof", "pause")
        _property(element, "ttl", 1)
        _property(element, "aspect_ratio", 1)
    else:
        element = ET.SubElement(
            parent,
            "chain",
            id=mlt_id,
            out=out,
        )
        _property(element, "mlt_service", "avformat-novalidate")
        _property(element, "audio_index", asset.audio_index if asset.channels > 0 else -1)
        _property(element, "video_index", asset.video_index)
        _property(element, "mute_on_pause", 0)
    _property(element, "resource", path_string)
    _property(element, "kdenlive:clipname", Path(path_string).name)
    _property(element, "kdenlive:id", kdenlive_id)
    _property(element, "kdenlive:control_uuid", control_uuid)
    _property(element, "kdenlive:folderid", folder_id)
    _property(element, "kdenlive:clip_type", _asset_clip_type(asset))
    resolved_file_size = (
        int(file_size)
        if file_size is not None
        else _asset_file_size(asset)
    )
    _property(element, "kdenlive:file_size", resolved_file_size)
    _property(
        element,
        "kdenlive:file_hash",
        (
            file_hash
            if file_hash is not None
            else compute_kdenlive_file_hash(
                Path(asset.path).expanduser()
            )
        ),
    )
    _property(
        element,
        "kdenlive:duration",
        frames_to_mlt_timecode(
            asset_length,
            profile.fps_num,
            profile.fps_den,
        ),
    )
    if clone:
        _property(element, "xml", "was here")
        _property(element, "set.test_audio", test_audio)
        _property(element, "set.test_image", test_image)
    else:
        _property(element, "set.test_audio", "0")
    return element


def _source_range(
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
) -> tuple[int, int]:
    source_in = clip.source_in_frame
    source_out = source_in + clip.duration_frames - 1
    return source_in, source_out


def _effective_audio_fade_frames(
    clip: KdenliveClipItem,
    *,
    fade_in: bool,
) -> int:
    requested = clip.fade_in_frames if fade_in else clip.fade_out_frames
    if requested <= 0 or clip.duration_frames < 2:
        return 0
    effective = min(requested, clip.duration_frames)
    return effective if effective >= 2 else 0


def _append_audio_fade(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
    fade_in: bool,
) -> None:
    duration = _effective_audio_fade_frames(clip, fade_in=fade_in)
    if duration < 2:
        return
    source_in = clip.source_in_frame
    source_out = source_in + clip.duration_frames - 1
    if fade_in:
        start = source_in
        end = min(source_out, source_in + duration - 1)
        level = (
            f"{frames_to_mlt_timecode(start, profile.fps_num, profile.fps_den)}"
            "=-60;"
            f"{frames_to_mlt_timecode(end, profile.fps_num, profile.fps_den)}"
            "=0"
        )
        kdenlive_id = "fadein"
        gain_value = "0"
        end_value = "1"
    else:
        start = max(source_in, source_out - duration + 1)
        end = source_out
        level = (
            f"{frames_to_mlt_timecode(start, profile.fps_num, profile.fps_den)}"
            "=0;"
            f"{frames_to_mlt_timecode(end, profile.fps_num, profile.fps_den)}"
            "=-60"
        )
        kdenlive_id = "fadeout"
        gain_value = "1"
        end_value = "0"
    fade_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                start,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                end,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(fade_filter, "window", "75")
    _property(fade_filter, "max_gain", "20dB")
    _property(fade_filter, "channel_mask", "-1")
    _property(fade_filter, "mlt_service", "volume")
    _property(fade_filter, "kdenlive_id", kdenlive_id)
    _property(fade_filter, "gain", gain_value)
    _property(fade_filter, "end", end_value)
    _property(fade_filter, "level", level)
    _property(fade_filter, "kdenlive:collapsed", 0)


def _serialized_guides(
    guides: list[KdenliveGuide],
) -> list[dict[str, Any]]:
    """Guides sorted by pos, deduplicated by (pos, comment)."""
    seen: set[tuple[int, str]] = set()
    serialized: list[dict[str, Any]] = []
    for guide in sorted(guides, key=lambda item: item.pos):
        key = (guide.pos, guide.comment)
        if key in seen:
            continue
        seen.add(key)
        serialized.append(
            {
                "pos": int(guide.pos),
                "comment": guide.comment,
                "type": int(guide.type),
            }
        )
    return serialized


def _effective_video_fade_frames(
    clip: KdenliveClipItem,
    *,
    fade_in: bool,
) -> int:
    """Return a non-degenerate fade length in frames (0 disables fade)."""
    requested = (
        clip.video_fade_in_frames if fade_in else clip.video_fade_out_frames
    )
    if requested <= 0 or clip.duration_frames < 3:
        return 0
    if requested >= clip.duration_frames:
        return clip.duration_frames
    if clip.duration_frames <= 2 * requested:
        return 0
    effective = min(requested, clip.duration_frames - 1)
    return effective if effective >= 2 else 0


def _append_video_fade(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
    fade_in: bool,
) -> None:
    effective = _effective_video_fade_frames(clip, fade_in=fade_in)
    if effective < 2:
        return
    source_in = clip.source_in_frame
    source_out = source_in + clip.duration_frames - 1
    if fade_in:
        start = source_in
        end = min(source_out, source_in + effective - 1)
        kdenlive_id = "fade_from_black"
        alpha_start = 0
        alpha_end = 1
    else:
        start = max(source_in, source_out - effective + 1)
        end = source_out
        kdenlive_id = "fade_to_black"
        alpha_start = 1
        alpha_end = 0
    if end <= start:
        return
    end_tc = frames_to_mlt_timecode(
        max(0, effective - 1),
        profile.fps_num,
        profile.fps_den,
    )
    alpha = f"00:00:00.000={alpha_start};{end_tc}={alpha_end}"
    fade_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                start,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                end,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(fade_filter, "mlt_service", "brightness")
    _property(fade_filter, "kdenlive_id", kdenlive_id)
    _property(fade_filter, "start", 1)
    _property(fade_filter, "level", 1)
    _property(fade_filter, "alpha", alpha)


def _clamped_transform_keyframes(
    clip: KdenliveClipItem,
) -> list[KdenliveTransformKeyframe]:
    """Return keyframes clamped to clip bounds, sorted, unique, closing on out."""
    if not clip.transform_keyframes:
        return []
    last_frame = max(0, clip.duration_frames - 1)
    by_offset: dict[int, KdenliveTransformKeyframe] = {}
    for keyframe in clip.transform_keyframes:
        offset = max(0, min(last_frame, int(keyframe.frame_offset)))
        by_offset[offset] = keyframe.model_copy(update={"frame_offset": offset})
    ordered = [by_offset[offset] for offset in sorted(by_offset)]
    if not ordered:
        return []
    if ordered[0].frame_offset > 0:
        ordered.insert(
            0,
            ordered[0].model_copy(update={"frame_offset": 0}),
        )
    if ordered[-1].frame_offset < last_frame:
        ordered.append(
            ordered[-1].model_copy(update={"frame_offset": last_frame})
        )
    return ordered


def enforce_ducking_keyframe_spacing(
    points: Sequence[tuple[int, float]],
    *,
    duration_frames: int,
    fps_num: int,
    fps_den: int,
) -> list[tuple[int, float]]:
    """Enforce the max 3 dB change inside fewer than 3 frames rule."""
    if not points:
        return []
    last_frame = max(0, int(duration_frames) - 1)
    fps = float(fps_num) / max(1, float(fps_den))
    min_gap_frames = max(3, int(math.ceil(0.05 * fps - 1e-9)))
    by_frame: dict[int, float] = {}
    for raw_frame, raw_db in points:
        frame = max(0, min(last_frame, int(raw_frame)))
        db = float(raw_db)
        existing = by_frame.get(frame)
        if existing is None or db < existing:
            by_frame[frame] = db
    result: list[list[float]] = [
        [int(frame), float(by_frame[frame])]
        for frame in sorted(by_frame)
    ]
    index = 1
    guard = 0
    max_guard = max(8, len(result) * 4)
    while index < len(result) and guard < max_guard:
        guard += 1
        previous = result[index - 1]
        current = result[index]
        if (
            abs(current[1] - previous[1]) <= 3.0 + 1e-9
            or current[0] - previous[0] >= min_gap_frames
        ):
            index += 1
            continue
        next_offset = (
            result[index + 1][0]
            if index + 1 < len(result)
            else last_frame + 1
        )
        current_is_last_anchor = (
            index == len(result) - 1 and current[0] == last_frame
        )
        shifted = False
        if not current_is_last_anchor:
            target = int(previous[0]) + min_gap_frames
            if target < next_offset and target <= last_frame:
                current[0] = target
                shifted = True
        if not shifted:
            previous_target = int(current[0]) - min_gap_frames
            previous_previous_offset = (
                result[index - 2][0] if index >= 2 else -1
            )
            if (
                previous[0] != 0
                and previous_target > previous_previous_offset
                and previous_target >= 0
            ):
                previous[0] = previous_target
                shifted = True
        if shifted:
            index = max(1, index - 1)
            continue
        if not current_is_last_anchor:
            if current[1] < previous[1]:
                previous[1] = current[1]
            result.pop(index)
            continue
        previous[1] = current[1]
        index += 1
    result.sort(key=lambda item: item[0])
    cleaned: list[list[float]] = []
    for frame, db in result:
        if cleaned and int(frame) <= int(cleaned[-1][0]):
            cleaned[-1][1] = min(float(cleaned[-1][1]), float(db))
            continue
        cleaned.append([int(frame), float(db)])
    return [(int(frame), float(db)) for frame, db in cleaned]


def _adjusted_volume_db(
    keyframe: KdenliveVolumeKeyframe,
    clip: KdenliveClipItem,
) -> float:
    return max(-60.0, min(24.0, keyframe.db + clip.gain_db))


def _clamped_volume_keyframes(
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
) -> list[KdenliveVolumeKeyframe]:
    """Return volume keyframes clamped to clip bounds, sorted and unique."""
    if not clip.volume_keyframes:
        return []
    last_frame = max(0, clip.duration_frames - 1)
    by_offset: dict[int, KdenliveVolumeKeyframe] = {}
    for keyframe in clip.volume_keyframes:
        offset = max(0, min(last_frame, int(keyframe.frame_offset)))
        candidate = keyframe.model_copy(update={"frame_offset": offset})
        existing = by_offset.get(offset)
        if existing is None or _adjusted_volume_db(candidate, clip) < _adjusted_volume_db(
            existing, clip
        ):
            by_offset[offset] = candidate
    ordered = [by_offset[offset] for offset in sorted(by_offset)]
    if not ordered:
        return []
    if ordered[0].frame_offset > 0:
        ordered.insert(
            0,
            ordered[0].model_copy(update={"frame_offset": 0}),
        )
    if ordered[-1].frame_offset < last_frame:
        ordered.append(
            ordered[-1].model_copy(update={"frame_offset": last_frame})
        )
    spaced = enforce_ducking_keyframe_spacing(
        [(keyframe.frame_offset, keyframe.db) for keyframe in ordered],
        duration_frames=clip.duration_frames,
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
    )
    return [
        KdenliveVolumeKeyframe(frame_offset=offset, db=db)
        for offset, db in spaced
    ]


def _append_transform_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
) -> None:
    keyframes = _clamped_transform_keyframes(clip)
    if not keyframes:
        return
    source_in, source_out = _source_range(clip, profile)
    rect_values: list[str] = []
    rotation_values: list[str] = []
    for keyframe in keyframes:
        frame = min(source_out, max(source_in, source_in + keyframe.frame_offset))
        timecode = frames_to_mlt_timecode(
            frame,
            profile.fps_num,
            profile.fps_den,
        )
        rect_values.append(
            f"{timecode}={keyframe.x} {keyframe.y} "
            f"{keyframe.width} {keyframe.height} "
            f"{keyframe.opacity:.6f}"
        )
        rotation_values.append(f"{timecode}={keyframe.rotation:.6g}")
    transform_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
    )
    _property(transform_filter, "rotate_center", "0")
    _property(transform_filter, "mlt_service", "qtblend")
    _property(transform_filter, "kdenlive_id", "qtblend")
    _property(transform_filter, "compositing", "0")
    _property(transform_filter, "distort", "0")
    _property(transform_filter, "rect", ";".join(rect_values))
    _property(transform_filter, "rotate_anchor", "0.5 0.5")
    _property(transform_filter, "rotation", ";".join(rotation_values))
    _property(transform_filter, "kdenlive:collapsed", "0")


def build_slot_ken_burns_keyframes(
    motion: str,
    *,
    slot_x: int,
    slot_y: int,
    slot_w: int,
    slot_h: int,
    duration_frames: int,
    fps: int = 30,
) -> list[dict[str, Any]]:
    """Build slot-confined uniform Ken Burns qtblend keyframes.

    Every zoom/pan scales width and height by the same factor ``s`` so
    ``distort="0"`` keeps the source aspect ratio. Vertical growth is
    centered on the slot (``y = base_y - (h - base_h) // 2``); lower-half
    slots are clipped to ``y >= slot_y`` so they never leak into the
    upper half of a split screen.
    """
    width = int(slot_w)
    height = int(slot_h)
    if width <= 0 or height <= 0:
        raise ValueError("invalid_slot")
    if int(duration_frames) <= 0:
        raise ValueError("invalid_duration_frames")
    if int(fps) <= 0:
        raise ValueError("invalid_fps")
    origin_x = int(slot_x)
    origin_y = int(slot_y)

    def frame(
        offset: int,
        x: int,
        y: int,
        w: int,
        h: int,
        opacity: float = 1.0,
    ) -> dict[str, Any]:
        return {
            "frame_offset": int(offset),
            "x": int(x),
            "y": int(y),
            "width": int(w),
            "height": int(h),
            "opacity": float(opacity),
            "rotation": 0.0,
        }

    supported = {
        "static",
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "tilt_up",
        "tilt_down",
        "diagonal_kb",
        "slide_in_right",
        "slide_in_bottom",
    }
    if motion not in supported:
        raise ValueError("unknown_ken_burns_motion")
    start = frame(0, origin_x, origin_y, width, height)
    end_offset = int(duration_frames) - 1
    if end_offset <= 0 or motion == "static":
        return [start]
    zoom = 1.06
    scaled_w = max(width, int(round(width * zoom)))
    scaled_h = max(height, int(round(height * zoom)))
    delta_w = max(0, scaled_w - width)
    delta_h = max(0, scaled_h - height)
    centered_x = origin_x - (delta_w // 2)
    right_x = origin_x - delta_w
    centered_y = origin_y - (delta_h // 2)
    if origin_y > 0:
        # Lower split-screen panel: clip so it never leaks above slot top.
        centered_y = max(origin_y, centered_y)
    if motion in {"zoom_in", "slide_in_right"}:
        end = frame(end_offset, centered_x, centered_y, scaled_w, scaled_h)
    elif motion in {"zoom_out", "slide_in_bottom"}:
        end = frame(end_offset, origin_x, centered_y, scaled_w, scaled_h)
    elif motion in {"pan_left", "tilt_up"}:
        end = frame(end_offset, right_x, centered_y, scaled_w, scaled_h)
    elif motion in {"pan_right", "tilt_down"}:
        end = frame(end_offset, origin_x, centered_y, scaled_w, scaled_h)
    else:
        end = frame(end_offset, right_x, centered_y, scaled_w, scaled_h)
    return [start, end]


def _crop_active(clip: KdenliveClipItem) -> bool:
    crop = clip.crop
    return crop is not None and any(
        value > 0 for value in (crop.left, crop.right, crop.top, crop.bottom)
    )


def _append_crop_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
    asset: KdenliveAsset | None = None,
) -> None:
    if not _crop_active(clip) or clip.crop is None:
        return
    crop = clip.crop
    src_w = asset.width if asset is not None and asset.width > 0 else profile.width
    src_h = asset.height if asset is not None and asset.height > 0 else profile.height
    crop_w = max(2, min(src_w, src_w - crop.left - crop.right))
    crop_h = max(2, min(src_h, src_h - crop.top - crop.bottom))
    crop_x = min(max(0, crop.left), max(0, src_w - crop_w))
    crop_y = min(max(0, crop.top), max(0, src_h - crop_h))
    crop_filter = ET.SubElement(entry, "filter", id=f"filter{filter_id}")
    _property(crop_filter, "mlt_service", "avfilter.crop")
    _property(crop_filter, "kdenlive_id", "avfilter.crop")
    _property(crop_filter, "av.w", crop_w)
    _property(crop_filter, "av.h", crop_h)
    _property(crop_filter, "av.x", crop_x)
    _property(crop_filter, "av.y", crop_y)
    _property(crop_filter, "kdenlive:collapsed", "0")


def _append_corners_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
) -> None:
    if clip.corners is None:
        return
    corners = clip.corners
    source_in, source_out = _source_range(clip, profile)
    corners_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                source_in,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                source_out,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(corners_filter, "mlt_service", "frei0r.c0rners")
    _property(corners_filter, "kdenlive_id", "frei0r.c0rners")
    coordinates = (
        corners.tl_x,
        corners.tl_y,
        corners.tr_x,
        corners.tr_y,
        corners.br_x,
        corners.br_y,
        corners.bl_x,
        corners.bl_y,
    )
    for index, value in enumerate(coordinates):
        _property(corners_filter, str(index), f"{value:.6f}")
    _property(corners_filter, "8", "0.333333")
    _property(corners_filter, "9", "0.333333")
    _property(corners_filter, "10", "0")
    _property(corners_filter, "11", f"{corners.feather:.6f}")
    _property(corners_filter, "kdenlive:collapsed", "0")


def _append_volume_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
) -> None:
    if not clip.volume_keyframes and abs(clip.gain_db) < 0.05:
        return
    source_in, source_out = _source_range(clip, profile)
    keyframes = _clamped_volume_keyframes(clip, profile)
    if keyframes:
        level_parts: list[str] = []
        for keyframe in keyframes:
            adjusted_db = _adjusted_volume_db(keyframe, clip)
            frame = min(
                source_out,
                max(source_in, source_in + keyframe.frame_offset),
            )
            timecode = frames_to_mlt_timecode(
                frame,
                profile.fps_num,
                profile.fps_den,
            )
            level_parts.append(f"{timecode}={adjusted_db:.6g}")
        levels = ";".join(level_parts)
    else:
        levels = f"{clip.gain_db:.2f}"
    volume_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                source_in,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                source_out,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(volume_filter, "window", "75")
    _property(volume_filter, "max_gain", "20dB")
    _property(volume_filter, "channel_mask", "-1")
    _property(volume_filter, "mlt_service", "volume")
    _property(volume_filter, "kdenlive_id", "volume")
    _property(volume_filter, "level", levels)
    _property(volume_filter, "kdenlive:collapsed", "0")


def _append_clip_filters(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    kind: Literal["audio", "video"],
    filter_ids: list[int],
    asset: KdenliveAsset | None = None,
) -> None:
    if kind == "audio":
        if _effective_audio_fade_frames(clip, fade_in=True) >= 2:
            filter_ids[0] += 1
            _append_audio_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=True,
            )
        if _effective_audio_fade_frames(clip, fade_in=False) >= 2:
            filter_ids[0] += 1
            _append_audio_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=False,
            )
        if clip.volume_keyframes or abs(clip.gain_db) >= 0.05:
            filter_ids[0] += 1
            _append_volume_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
            )
    else:
        if _crop_active(clip):
            filter_ids[0] += 1
            _append_crop_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                asset=asset,
            )
        if clip.corners is not None:
            filter_ids[0] += 1
            _append_corners_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
            )
        if _effective_video_fade_frames(clip, fade_in=True) >= 2:
            filter_ids[0] += 1
            _append_video_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=True,
            )
        if _effective_video_fade_frames(clip, fade_in=False) >= 2:
            filter_ids[0] += 1
            _append_video_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=False,
            )
        if clip.transform_keyframes:
            filter_ids[0] += 1
            _append_transform_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
            )


def _bounded_clip_for_asset(
    clip: KdenliveClipItem,
    asset: KdenliveAsset | None,
) -> KdenliveClipItem:
    """Clamp entry source range inside the producer's frame bounds."""
    if asset is None:
        return clip
    length = max(1, int(asset.duration_frames))
    bounded_in = min(max(0, int(clip.source_in_frame)), length - 1)
    max_duration = max(1, length - bounded_in)
    bounded_duration = min(max(1, int(clip.duration_frames)), max_duration)
    if (
        bounded_in == clip.source_in_frame
        and bounded_duration == clip.duration_frames
    ):
        return clip
    return clip.model_copy(
        update={
            "source_in_frame": bounded_in,
            "duration_frames": bounded_duration,
        }
    )


def _append_playlist(
    parent: ET.Element,
    *,
    playlist_id: str,
    clips: list[KdenliveClipItem],
    profile: KdenliveProfile,
    kind: Literal["audio", "video"],
    producers: dict[str, str],
    kdenlive_ids: dict[str, int],
    filter_ids: list[int],
    audio_track: bool,
    assets: dict[str, KdenliveAsset] | None = None,
) -> None:
    playlist = ET.SubElement(parent, "playlist", id=playlist_id)
    if audio_track:
        _property(playlist, "kdenlive:audio_track", 1)
    cursor = 0
    for clip in clips:
        asset = assets.get(clip.asset_id) if assets else None
        if (
            asset is not None
            and asset.kind in {"video", "audio"}
            and clip.source_in_frame + clip.duration_frames > asset.duration_frames
        ):
            raise ValueError(
                "clip_exceeds_asset_duration: "
                f"asset_id={clip.asset_id} path={asset.path} "
                f"source_in={clip.source_in_frame} "
                f"duration={clip.duration_frames} "
                f"asset_duration={asset.duration_frames}"
            )
        effective_clip = _bounded_clip_for_asset(clip, asset)
        gap = effective_clip.timeline_in_frame - cursor
        if gap > 0:
            ET.SubElement(
                playlist,
                "blank",
                length=frames_to_mlt_timecode(
                    gap,
                    profile.fps_num,
                    profile.fps_den,
                ),
            )
        source_in = max(0, int(effective_clip.source_in_frame))
        source_out = source_in + max(1, int(effective_clip.duration_frames)) - 1
        entry = ET.SubElement(
            playlist,
            "entry",
            producer=producers[effective_clip.asset_id],
            **{
                "in": frames_to_mlt_timecode(
                    source_in,
                    profile.fps_num,
                    profile.fps_den,
                ),
                "out": frames_to_mlt_timecode(
                    source_out,
                    profile.fps_num,
                    profile.fps_den,
                ),
            },
        )
        _property(entry, "kdenlive:id", kdenlive_ids[effective_clip.asset_id])
        _append_clip_filters(
            entry,
            effective_clip,
            profile,
            kind=kind,
            filter_ids=filter_ids,
            asset=asset,
        )
        cursor = effective_clip.timeline_in_frame + effective_clip.duration_frames


def _sorted_clips(clips: list[KdenliveClipItem]) -> list[KdenliveClipItem]:
    ordered = sorted(clips, key=lambda clip: clip.timeline_in_frame)
    previous_end = 0
    for clip in ordered:
        if clip.timeline_in_frame < previous_end:
            raise ValueError("kdenlive_track_overlap")
        previous_end = clip.timeline_in_frame + clip.duration_frames
    return ordered


def _append_track_tractor(
    parent: ET.Element,
    *,
    tractor_id: str,
    track_name: str,
    playlists: tuple[str, str],
    kind: Literal["audio", "video"],
    mute: bool,
    hide: bool,
    gain_db: float = 0.0,
    seq_out: str,
    filter_ids: list[int],
) -> None:
    tractor = ET.SubElement(
        parent,
        "tractor",
        **{
            "id": tractor_id,
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    if kind == "audio":
        _property(tractor, "kdenlive:audio_track", 1)
    _property(tractor, "kdenlive:track_name", track_name)
    _property(tractor, "kdenlive:trackheight", 67)
    _property(tractor, "kdenlive:timeline_active", 1)
    _property(tractor, "kdenlive:collapsed", 0)
    _property(tractor, "kdenlive:thumbs_format", "")
    _property(tractor, "kdenlive:audio_rec", "")
    if mute:
        _property(tractor, "kdenlive:mute", 1)
    if hide:
        _property(tractor, "kdenlive:hide", 1)
    hide_video = kind == "audio"
    for playlist_id in playlists:
        ET.SubElement(
            tractor,
            "track",
            producer=playlist_id,
            hide="video" if hide_video else "audio",
        )
    if kind != "audio":
        return
    for name, values in (
        (
            "volume",
            (("window", "75"), ("max_gain", "20dB")),
        ),
        (
            "panner",
            (("channel", "-1"), ("start", "0.5")),
        ),
        (
            "audiolevel",
            (("iec_scale", "0"), ("peak", "1")),
        ),
    ):
        filter_ids[0] += 1
        audio_filter = ET.SubElement(
            tractor,
            "filter",
            id=f"filter{filter_ids[0]}",
        )
        _property(audio_filter, "mlt_service", name)
        for prop_name, prop_value in values:
            _property(audio_filter, prop_name, prop_value)
        _property(audio_filter, "internal_added", 237)
        _property(audio_filter, "disable", 1)
    if abs(gain_db) < 0.05:
        return
    filter_ids[0] += 1
    gain_filter = ET.SubElement(
        tractor,
        "filter",
        id=f"filter{filter_ids[0]}",
    )
    _property(gain_filter, "window", "75")
    _property(gain_filter, "max_gain", "20dB")
    _property(gain_filter, "channel_mask", "-1")
    _property(gain_filter, "mlt_service", "volume")
    _property(gain_filter, "kdenlive_id", "volume")
    _property(gain_filter, "level", f"{gain_db:.2f}")
    _property(gain_filter, "kdenlive:collapsed", "0")
    _property(gain_filter, "disable", 0)


def _av_groups(
    ordered_tracks: list[KdenliveTrackSpec],
) -> list[dict[str, Any]]:
    audio: dict[str, tuple[int, KdenliveClipItem]] = {}
    video: dict[str, tuple[int, KdenliveClipItem]] = {}
    track_index = 0
    for track in ordered_tracks:
        for clip in track.clips:
            if not clip.av_group_key:
                continue
            target = audio if track.kind == "audio" else video
            target.setdefault(clip.av_group_key, (track_index, clip))
        track_index += 1
    groups: list[dict[str, Any]] = []
    for key in sorted(set(audio).intersection(video)):
        audio_track, audio_clip = audio[key]
        video_track, video_clip = video[key]
        groups.append(
            {
                "children": [
                    {
                        "data": (f"{audio_track}:{audio_clip.timeline_in_frame}:-1"),
                        "leaf": "clip",
                        "type": "Leaf",
                    },
                    {
                        "data": (f"{video_track}:{video_clip.timeline_in_frame}:-1"),
                        "leaf": "clip",
                        "type": "Leaf",
                    },
                ],
                "type": "AVSplit",
            }
        )
    return groups


def _validate_subtitle_file(path: Path) -> None:
    if not path.is_file():
        raise ValueError("invalid_subtitle_ass")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError("invalid_subtitle_ass") from exc
    if "[Events]" not in text:
        raise ValueError("invalid_subtitle_ass")
    if not any(line.strip().startswith("Dialogue:") for line in text.splitlines()):
        raise ValueError("invalid_subtitle_ass")


def _append_profile(root: ET.Element, profile: KdenliveProfile) -> None:
    ET.SubElement(
        root,
        "profile",
        frame_rate_num=str(profile.fps_num),
        frame_rate_den=str(profile.fps_den),
        width=str(profile.width),
        height=str(profile.height),
        progressive="1",
        sample_aspect_num="1",
        sample_aspect_den="1",
        display_aspect_num=str(profile.display_aspect_num),
        display_aspect_den=str(profile.display_aspect_den),
        colorspace=str(profile.colorspace),
        description=profile.resolved_description,
    )


def _referenced_assets(
    spec: KdenliveProjectSpec,
) -> list[KdenliveAsset]:
    referenced = {
        clip.asset_id
        for track in spec.tracks
        for clip in track.clips
    }
    return [
        asset for asset in spec.assets if asset.asset_id in referenced
    ]


def _append_bin_assets(
    root: ET.Element,
    spec: KdenliveProjectSpec,
    output_dir: Path,
    *,
    use_relative_inside_root: bool,
    asset_meta: dict[
        str, tuple[int, str, MediaProbe | None]
    ] | None = None,
) -> dict[str, tuple[str, int, str]]:
    bin_info: dict[str, tuple[str, int, str]] = {}
    active_assets = _referenced_assets(spec)
    if asset_meta is None:
        asset_meta = _prefetch_kdenlive_asset_metadata(active_assets)
    canonical_by_key: dict[
        tuple[str, str], tuple[str, int, str]
    ] = {}
    unique_index = 0
    for asset in active_assets:
        metadata = asset_meta.get(asset.asset_id)
        if metadata is None:
            metadata = _load_kdenlive_asset_metadata(
                Path(asset.path).expanduser(),
                file_size_hint=int(asset.file_size or 0),
            )
        file_size, file_hash, _probe = metadata
        dedupe_key = (file_hash, asset.kind)
        existing = canonical_by_key.get(dedupe_key)
        if existing is not None:
            bin_info[asset.asset_id] = existing
            continue
        mlt_id = (
            f"chain{unique_index}"
            if asset.kind != "image"
            else f"qimage{unique_index}"
        )
        kdenlive_id = unique_index + 4
        control_uuid = f"{{{uuid4()}}}"
        path_string = _asset_path(
            asset.path,
            output_dir,
            use_relative_inside_root=use_relative_inside_root,
        )
        _append_asset_element(
            root,
            asset,
            profile=spec.profile,
            mlt_id=mlt_id,
            kdenlive_id=kdenlive_id,
            control_uuid=control_uuid,
            path_string=path_string,
            folder_id=_asset_folder_id(asset),
            file_size=file_size,
            file_hash=file_hash,
        )
        bin_info[asset.asset_id] = (
            mlt_id,
            kdenlive_id,
            control_uuid,
        )
        canonical_by_key[dedupe_key] = bin_info[asset.asset_id]
        unique_index += 1
    return bin_info


def _append_black_track(root: ET.Element, seq_out: str) -> None:
    black_track = ET.SubElement(
        root,
        "producer",
        **{
            "id": "producer0",
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(black_track, "length", 2147483647)
    _property(black_track, "eof", "continue")
    _property(black_track, "resource", "black")
    _property(black_track, "mlt_service", "color")
    _property(black_track, "kdenlive:playlistid", "black_track")
    _property(black_track, "mlt_image_format", "rgba")
    _property(black_track, "set.test_audio", 0)


def _clone_track_assets(
    root: ET.Element,
    *,
    track: KdenliveTrackSpec,
    track_index: int,
    asset_by_id: dict[str, KdenliveAsset],
    bin_info: dict[str, tuple[str, int, str]],
    profile: KdenliveProfile,
    output_dir: Path,
    use_relative_inside_root: bool,
    asset_meta: dict[
        str, tuple[int, str, MediaProbe | None]
    ] | None = None,
) -> dict[str, str]:
    producers: dict[str, str] = {}
    clone_by_bin_id: dict[str, str] = {}
    for asset_id in dict.fromkeys(clip.asset_id for clip in track.clips):
        asset = asset_by_id[asset_id]
        bin_mlt_id, kdenlive_id, control_uuid = bin_info[asset_id]
        existing_clone = clone_by_bin_id.get(bin_mlt_id)
        if existing_clone is not None:
            producers[asset_id] = existing_clone
            continue
        metadata = (
            asset_meta.get(asset_id)
            if asset_meta is not None
            else None
        )
        if metadata is None:
            metadata = _load_kdenlive_asset_metadata(
                Path(asset.path).expanduser(),
                file_size_hint=int(asset.file_size or 0),
            )
        file_size, file_hash, _probe = metadata
        clone_id = f"{bin_mlt_id}_t{track_index}"
        path_string = _asset_path(
            asset.path,
            output_dir,
            use_relative_inside_root=use_relative_inside_root,
        )
        _append_asset_element(
            root,
            asset,
            profile=profile,
            mlt_id=clone_id,
            kdenlive_id=kdenlive_id,
            control_uuid=control_uuid,
            path_string=path_string,
            folder_id=_asset_folder_id(asset),
            clone=True,
            test_audio="1" if track.kind == "video" else "0",
            test_image="0" if track.kind == "video" else "1",
            file_size=file_size,
            file_hash=file_hash,
        )
        producers[asset_id] = clone_id
        clone_by_bin_id[bin_mlt_id] = clone_id
    return producers


def _append_tracks(
    root: ET.Element,
    *,
    spec: KdenliveProjectSpec,
    ordered_tracks: list[KdenliveTrackSpec],
    bin_info: dict[str, tuple[str, int, str]],
    output_dir: Path,
    use_relative_inside_root: bool,
    seq_out: str,
    filter_ids: list[int],
    asset_meta: dict[
        str, tuple[int, str, MediaProbe | None]
    ] | None = None,
) -> tuple[list[str], list[tuple[str, int]]]:
    asset_by_id = {asset.asset_id: asset for asset in spec.assets}
    track_tractors: list[str] = []
    track_transitions: list[tuple[str, int]] = []
    for track_index, track in enumerate(ordered_tracks, start=1):
        clips = _sorted_clips(track.clips)
        producers = _clone_track_assets(
            root,
            track=track,
            track_index=track_index,
            asset_by_id=asset_by_id,
            bin_info=bin_info,
            profile=spec.profile,
            output_dir=output_dir,
            use_relative_inside_root=use_relative_inside_root,
            asset_meta=asset_meta,
        )
        playlist_a = f"playlist{track_index * 2 - 2}"
        playlist_b = f"playlist{track_index * 2 - 1}"
        _append_playlist(
            root,
            playlist_id=playlist_a,
            clips=clips,
            profile=spec.profile,
            kind=track.kind,
            producers=producers,
            kdenlive_ids={asset_id: info[1] for asset_id, info in bin_info.items()},
            filter_ids=filter_ids,
            audio_track=track.kind == "audio",
            assets=asset_by_id,
        )
        empty_playlist = ET.SubElement(root, "playlist", id=playlist_b)
        if track.kind == "audio":
            _property(empty_playlist, "kdenlive:audio_track", 1)
        tractor_id = f"tractor{track_index}"
        _append_track_tractor(
            root,
            tractor_id=tractor_id,
            track_name=track.name.strip() or f"Track {track_index}",
            playlists=(playlist_a, playlist_b),
            kind=track.kind,
            mute=track.mute,
            hide=track.hide,
            gain_db=track.gain_db,
            seq_out=seq_out,
            filter_ids=filter_ids,
        )
        track_tractors.append(tractor_id)
        track_transitions.append((track.kind, track_index))
    return track_tractors, track_transitions


def _append_sequence(
    root: ET.Element,
    *,
    spec: KdenliveProjectSpec,
    ordered_tracks: list[KdenliveTrackSpec],
    track_tractors: list[str],
    track_transitions: list[tuple[str, int]],
    filter_ids: list[int],
    sequence_uuid: str,
    seq_out: str,
    duration_tc: str,
    total_frames: int,
    subtitle_sidecar: Path | None = None,
) -> None:
    sequence = ET.SubElement(
        root,
        "tractor",
        **{
            "id": sequence_uuid,
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(sequence, "kdenlive:uuid", sequence_uuid)
    _property(sequence, "kdenlive:clipname", spec.sequence_name)
    _property(sequence, "kdenlive:sequenceproperties.hasAudio", 1)
    _property(sequence, "kdenlive:sequenceproperties.hasVideo", 1)
    _property(sequence, "kdenlive:sequenceproperties.activeTrack", 1)
    _property(
        sequence,
        "kdenlive:sequenceproperties.tracksCount",
        len(ordered_tracks),
    )
    _property(
        sequence,
        "kdenlive:sequenceproperties.documentuuid",
        sequence_uuid,
    )
    _property(sequence, "kdenlive:duration", duration_tc)
    _property(sequence, "kdenlive:maxduration", total_frames)
    _property(
        sequence,
        "kdenlive:producer_type",
        KDENLIVE_SEQUENCE_TYPE,
    )
    _property(sequence, "kdenlive:id", 3)
    _property(sequence, "kdenlive:clip_type", 0)
    _property(
        sequence,
        "kdenlive:file_hash",
        hashlib.md5(sequence_uuid.encode("utf-8")).hexdigest(),
    )
    _property(sequence, "kdenlive:folderid", 2)
    _property(sequence, "kdenlive:control_uuid", sequence_uuid)
    _property(
        sequence,
        "kdenlive:sequenceproperties.groups",
        json.dumps(_av_groups(ordered_tracks), ensure_ascii=False),
    )
    _property(
        sequence,
        "kdenlive:sequenceproperties.guides",
        json.dumps(_serialized_guides(spec.guides), ensure_ascii=False),
    )
    _property(
        sequence,
        "kdenlive:sequenceproperties.globalSubtitleStyles",
        "[]",
    )

    subtitle_file = ""
    if spec.subtitle_ass_path:
        subtitle_path = Path(spec.subtitle_ass_path).expanduser()
        _validate_subtitle_file(subtitle_path)
        sidecar_ass = subtitle_sidecar or subtitle_path
        subtitle_file = sidecar_ass.resolve().as_posix()
        _property(
            sequence,
            "kdenlive:sequenceproperties.subtitlesList",
            json.dumps(
                [
                    {
                        "file": sidecar_ass.name,
                        "id": 0,
                        "name": "Subtitles",
                    }
                ],
                ensure_ascii=False,
            ),
        )

    ET.SubElement(sequence, "track", producer="producer0")
    for tractor_id in track_tractors:
        ET.SubElement(sequence, "track", producer=tractor_id)
    _append_sequence_transitions(
        sequence,
        track_transitions=track_transitions,
        filter_ids=filter_ids,
    )
    _append_sequence_filters(
        sequence,
        filter_ids=filter_ids,
        subtitle_file=subtitle_file,
    )


def _append_sequence_transitions(
    sequence: ET.Element,
    *,
    track_transitions: list[tuple[str, int]],
    filter_ids: list[int],
) -> None:
    for kind, track_index in track_transitions:
        transition = ET.SubElement(
            sequence,
            "transition",
            id=f"transition{filter_ids[0]}",
        )
        filter_ids[0] += 1
        _property(transition, "a_track", 0)
        _property(transition, "b_track", track_index)
        if kind == "audio":
            _property(transition, "mlt_service", "mix")
            _property(transition, "kdenlive_id", "mix")
            _property(transition, "internal_added", 237)
            _property(transition, "always_active", 1)
            _property(transition, "accepts_blanks", 1)
            _property(transition, "sum", 1)
        else:
            _property(transition, "mlt_service", "qtblend")
            _property(transition, "kdenlive_id", "qtblend")
            _property(transition, "compositing", 0)
            _property(transition, "distort", 0)
            _property(transition, "rotate_center", 0)
            _property(transition, "internal_added", 237)
            _property(transition, "always_active", 1)


def _append_sequence_filters(
    sequence: ET.Element,
    *,
    filter_ids: list[int],
    subtitle_file: str,
) -> None:
    for name, values in (
        ("volume", (("window", "75"), ("max_gain", "20dB"))),
        ("panner", (("channel", "-1"), ("start", "0.5"))),
    ):
        filter_ids[0] += 1
        master_filter = ET.SubElement(
            sequence,
            "filter",
            id=f"filter{filter_ids[0]}",
        )
        _property(master_filter, "mlt_service", name)
        for prop_name, prop_value in values:
            _property(master_filter, prop_name, prop_value)
        _property(master_filter, "internal_added", 237)
        _property(master_filter, "disable", 1)
    if subtitle_file:
        filter_ids[0] += 1
        subtitle_filter = ET.SubElement(
            sequence,
            "filter",
            id=f"filter{filter_ids[0]}",
        )
        _property(subtitle_filter, "mlt_service", "avfilter.subtitles")
        _property(subtitle_filter, "av.alpha", 1)
        _property(subtitle_filter, "internal_added", 237)
        _property(subtitle_filter, "av.filename", subtitle_file)


def _append_main_bin(
    root: ET.Element,
    *,
    spec: KdenliveProjectSpec,
    bin_info: dict[str, tuple[str, int, str]],
    sequence_uuid: str,
    seq_out: str,
) -> None:
    main_bin = ET.SubElement(root, "playlist", id="main_bin")
    _property(main_bin, "kdenlive:folder.-1.2", "Sequences")
    active_folder_ids = {
        _asset_folder_id(asset) for asset in _referenced_assets(spec)
    }
    for folder_id, folder_name in _BIN_FOLDERS:
        if folder_id in active_folder_ids:
            _property(
                main_bin,
                f"kdenlive:folder.-1.{folder_id}",
                folder_name,
            )
    _property(main_bin, "kdenlive:sequenceFolder", 2)
    _property(
        main_bin,
        "kdenlive:docproperties.activetimeline",
        sequence_uuid,
    )
    _property(
        main_bin,
        "kdenlive:docproperties.opensequences",
        sequence_uuid,
    )
    _property(main_bin, "kdenlive:docproperties.uuid", sequence_uuid)
    _property(
        main_bin,
        "kdenlive:docproperties.version",
        DOCUMENT_VERSION,
    )
    _property(
        main_bin,
        "kdenlive:docproperties.kdenliveversion",
        KDENLIVE_VERSION,
    )
    _property(main_bin, "kdenlive:docproperties.audioChannels", 2)
    _property(
        main_bin,
        "kdenlive:docproperties.profile",
        spec.profile.resolved_profile_id,
    )
    _property(main_bin, "xml_retain", 1)
    sequence_entry = ET.SubElement(
        main_bin,
        "entry",
        **{
            "producer": sequence_uuid,
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(sequence_entry, "kdenlive:id", 3)
    seen_producers: set[str] = set()
    for asset in _referenced_assets(spec):
        mlt_id, kdenlive_id, _ = bin_info[asset.asset_id]
        if mlt_id in seen_producers:
            continue
        seen_producers.add(mlt_id)
        asset_entry = ET.SubElement(
            main_bin,
            "entry",
            **{
                "producer": mlt_id,
                "in": "00:00:00.000",
                "out": frames_to_mlt_timecode(
                    asset.duration_frames - 1,
                    spec.profile.fps_num,
                    spec.profile.fps_den,
                ),
            },
        )
        _property(asset_entry, "kdenlive:id", kdenlive_id)


def _append_project_tractor(
    root: ET.Element,
    *,
    sequence_uuid: str,
    seq_out: str,
) -> None:
    project_tractor = ET.SubElement(
        root,
        "tractor",
        **{
            "id": "tractor_project",
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(project_tractor, "kdenlive:projectTractor", 1)
    ET.SubElement(
        project_tractor,
        "track",
        **{
            "in": "00:00:00.000",
            "out": seq_out,
            "producer": sequence_uuid,
        },
    )


def _build_project_tree(
    spec: KdenliveProjectSpec,
    output_path: Path,
    *,
    use_relative_inside_root: bool,
) -> ET.Element:
    profile = spec.profile
    output_dir = output_path.parent
    audio_tracks = [
        track for track in spec.tracks if track.kind == "audio"
    ]

    def _video_track_order_key(
        indexed_track: tuple[int, KdenliveTrackSpec],
    ) -> tuple[int, int, int]:
        index, track = indexed_track
        lowered = track.name.strip().casefold()
        digits = ""
        stripped = lowered[1:] if lowered.startswith("v") else lowered
        for character in stripped:
            if not character.isdigit():
                break
            digits += character
        number = int(digits) if digits else 9
        if "motion" in lowered or "mograph" in lowered:
            semantic = 3
        elif "pip" in lowered:
            semantic = 4
        elif "b-roll" in lowered or "broll" in lowered or "b_roll" in lowered:
            semantic = 2
        elif "principal" in lowered:
            semantic = 1
        elif "caption" in lowered or "subtitle" in lowered:
            semantic = 5
        elif 1 <= number <= 5:
            semantic = number
        else:
            semantic = 9
        return (semantic, number, index)

    video_tracks = [
        track
        for _index, track in sorted(
            (
                (index, track)
                for index, track in enumerate(spec.tracks)
                if track.kind == "video"
            ),
            key=_video_track_order_key,
        )
    ]
    ordered_tracks = [*audio_tracks, *video_tracks]
    total_frames = max(
        (
            clip.timeline_in_frame + clip.duration_frames
            for track in ordered_tracks
            for clip in track.clips
        ),
        default=1,
    )
    total_frames = max(1, total_frames)
    seq_out = frames_to_mlt_timecode(
        total_frames - 1,
        profile.fps_num,
        profile.fps_den,
    )
    duration_tc = frames_to_mlt_timecode(
        total_frames,
        profile.fps_num,
        profile.fps_den,
    )
    sequence_uuid = f"{{{uuid4()}}}"
    filter_ids = [0]

    root = ET.Element(
        "mlt",
        **{
            "LC_NUMERIC": "en_US.UTF-8",
            "producer": "main_bin",
            "root": output_dir.resolve().as_posix(),
            "version": MLT_VERSION,
        },
    )
    _append_profile(root, profile)
    active_assets = _referenced_assets(spec)
    asset_meta = _prefetch_kdenlive_asset_metadata(active_assets)
    bin_info = _append_bin_assets(
        root,
        spec,
        output_dir,
        use_relative_inside_root=use_relative_inside_root,
        asset_meta=asset_meta,
    )
    _append_black_track(root, seq_out)
    track_tractors, track_transitions = _append_tracks(
        root,
        spec=spec,
        ordered_tracks=ordered_tracks,
        bin_info=bin_info,
        output_dir=output_dir,
        use_relative_inside_root=use_relative_inside_root,
        seq_out=seq_out,
        filter_ids=filter_ids,
        asset_meta=asset_meta,
    )
    _append_sequence(
        root,
        spec=spec,
        ordered_tracks=ordered_tracks,
        track_tractors=track_tractors,
        track_transitions=track_transitions,
        filter_ids=filter_ids,
        sequence_uuid=sequence_uuid,
        seq_out=seq_out,
        duration_tc=duration_tc,
        total_frames=total_frames,
        subtitle_sidecar=(
            output_path.with_name(f"{output_path.name}.ass") if spec.subtitle_ass_path else None
        ),
    )
    _append_main_bin(
        root,
        spec=spec,
        bin_info=bin_info,
        sequence_uuid=sequence_uuid,
        seq_out=seq_out,
    )
    _append_project_tractor(
        root,
        sequence_uuid=sequence_uuid,
        seq_out=seq_out,
    )
    return root


def _property_text(parent: ET.Element, name: str) -> str:
    prop = parent.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _qtblend_rect_samples(
    filter_element: ET.Element,
) -> list[tuple[float, float, float, float, float]]:
    raw = ""
    for prop in filter_element.findall("property"):
        if prop.get("name") == "rect":
            raw = prop.text or ""
            break
    samples: list[tuple[float, float, float, float, float]] = []
    for part in raw.split(";"):
        tokens = part.split("=", 1)[-1].split()
        if len(tokens) < 4:
            continue
        try:
            x, y, w, h = (float(value) for value in tokens[:4])
            opacity = float(tokens[4]) if len(tokens) >= 5 else 1.0
        except ValueError:
            continue
        samples.append((x, y, w, h, opacity))
    return samples


def validate_no_black_bars_and_motion(
    root: ET.Element,
    profile: KdenliveProfile | None = None,
) -> list[str]:
    """Return coverage issues for full-canvas V1/V2 qtblend keyframes."""
    canvas_w = int(profile.width) if profile is not None else 0
    canvas_h = int(profile.height) if profile is not None else 0
    if canvas_w <= 0 or canvas_h <= 0:
        profile_element = root.find("profile")
        if profile_element is not None:
            try:
                canvas_w = int(profile_element.get("width") or 0)
                canvas_h = int(profile_element.get("height") or 0)
            except ValueError:
                canvas_w = canvas_h = 0
    if canvas_w <= 0 or canvas_h <= 0:
        return []
    playlists = {
        str(playlist.get("id") or ""): playlist
        for playlist in root.findall("playlist")
    }
    issues: list[str] = []
    for tractor in root.findall("tractor"):
        tracks = tractor.findall("track")
        if not tracks:
            continue
        if _property_text(tractor, "kdenlive:audio_track") == "1":
            continue
        if _property_text(tractor, "kdenlive:projectTractor") == "1":
            continue
        if not any(track.get("hide") for track in tracks):
            continue
        track_name = _property_text(tractor, "kdenlive:track_name").strip()
        lower_name = track_name.casefold()
        is_v1 = lower_name.startswith("v1") or "principal" in lower_name
        is_v2 = lower_name.startswith("v2") or "b-roll" in lower_name
        if not (is_v1 or is_v2):
            continue
        for track in tracks:
            playlist = playlists.get(str(track.get("producer") or ""))
            if playlist is None:
                continue
            for entry in playlist.findall("entry"):
                rects: list[tuple[float, float, float, float, float]] = []
                for item in entry.findall("filter"):
                    service = _property_text(item, "mlt_service") or _property_text(
                        item,
                        "kdenlive_id",
                    )
                    if service != "qtblend":
                        continue
                    rects.extend(_qtblend_rect_samples(item))
                if not rects:
                    continue
                steady = [rect for rect in rects if rect[4] >= 0.999]
                if not steady:
                    continue
                if max(rect[3] for rect in steady) < float(canvas_h) * 0.90:
                    continue
                for x, y, w, h, _opacity in steady:
                    if w <= 0 or h <= 0:
                        issues.append(
                            f"qtblend_black_bars:{track_name}:invalid_size"
                        )
                        continue
                    if (
                        x > 0
                        or y > 0
                        or x + w < float(canvas_w)
                        or y + h < float(canvas_h)
                    ):
                        issues.append(
                            f"qtblend_black_bars:{track_name}:"
                            f"{int(round(x))},{int(round(y))},"
                            f"{int(round(w))},{int(round(h))}"
                        )
    return issues


def validate_kdenlive_file(
    path: Path,
    *,
    parsed_root: Any = None,
) -> dict[str, Any]:
    """Validate the generated Kdenlive document and return a compact report.

    ``parsed_root`` may carry an already-parsed XML tree (single-parse
    callers such as the final-project validator); when given, the file
    is not parsed again.
    """
    if parsed_root is not None:
        root = parsed_root
    else:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as exc:
            raise ValueError(f"invalid_kdenlive_file: {exc}") from exc
    if root.tag != "mlt":
        raise ValueError("invalid_kdenlive_file: mlt root missing")
    main_bin = root.find("playlist[@id='main_bin']")
    if main_bin is None:
        raise ValueError("invalid_kdenlive_file: main_bin missing")
    version = _property_text(main_bin, "kdenlive:docproperties.version")
    if version != DOCUMENT_VERSION:
        raise ValueError("invalid_kdenlive_file: docversion")
    project_tractors = [
        tractor
        for tractor in root.findall("tractor")
        if _property_text(tractor, "kdenlive:projectTractor") == "1"
    ]
    if not project_tractors:
        raise ValueError("invalid_kdenlive_file: project tractor missing")
    sequence = next(
        (
            tractor
            for tractor in root.findall("tractor")
            if _property_text(tractor, "kdenlive:producer_type") == KDENLIVE_SEQUENCE_TYPE
        ),
        None,
    )
    if sequence is None:
        raise ValueError("invalid_kdenlive_file: sequence tractor missing")
    if not any(
        _property_text(element, "kdenlive:playlistid") == "black_track" for element in root.iter()
    ):
        raise ValueError("invalid_kdenlive_file: black_track missing")
    sequence_uuid = _property_text(sequence, "kdenlive:uuid")
    active_timeline = _property_text(
        main_bin,
        "kdenlive:docproperties.activetimeline",
    )
    if not sequence_uuid or sequence_uuid != active_timeline:
        raise ValueError("invalid_kdenlive_file: activetimeline mismatch")

    track_tractors = [
        tractor
        for tractor in root.findall("tractor")
        if tractor is not sequence
        and tractor not in project_tractors
        and any(track.get("hide") for track in tractor.findall("track"))
    ]
    audio_track_tractors = [
        tractor
        for tractor in track_tractors
        if _property_text(tractor, "kdenlive:audio_track") == "1"
    ]
    video_track_tractors = [
        tractor for tractor in track_tractors if tractor not in audio_track_tractors
    ]
    playlists = {playlist.get("id"): playlist for playlist in root.findall("playlist")}

    def _count_clips(tractors: list[ET.Element]) -> int:
        total = 0
        for tractor in tractors:
            for track in tractor.findall("track"):
                playlist = playlists.get(track.get("producer", ""))
                if playlist is not None:
                    total += len(playlist.findall("entry"))
        return total

    audio_clips = _count_clips(audio_track_tractors)
    video_clips = _count_clips(video_track_tractors)

    subtitles_raw = _property_text(
        sequence,
        "kdenlive:sequenceproperties.subtitlesList",
    )
    subtitle_file = ""
    if subtitles_raw:
        try:
            subtitles = json.loads(subtitles_raw)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid_kdenlive_file: subtitlesList") from exc
        if subtitles:
            if not isinstance(subtitles, list) or not subtitles[0].get("file"):
                raise ValueError("invalid_kdenlive_file: subtitlesList")
            subtitle_file = str(subtitles[0]["file"])
            _resolved_subtitle = Path(subtitle_file).expanduser()
            if not _resolved_subtitle.is_absolute():
                _resolved_subtitle = path.parent / _resolved_subtitle
            if not _resolved_subtitle.is_file():
                raise ValueError("invalid_kdenlive_file: subtitlesList file missing")
            if not any(
                _property_text(item, "mlt_service") == "avfilter.subtitles"
                for item in sequence.findall("filter")
            ):
                raise ValueError("invalid_kdenlive_file: subtitles filter missing")

    coverage_issues = validate_no_black_bars_and_motion(root)
    if coverage_issues:
        raise ValueError(
            f"invalid_kdenlive_file: {coverage_issues[0]}"
        )
    total_frames = int(_property_text(sequence, "kdenlive:maxduration") or 0)
    return {
        "ok": True,
        "version": version,
        "audio_tracks": len(audio_track_tractors),
        "video_tracks": len(video_track_tractors),
        "audio_clips": audio_clips,
        "video_clips": video_clips,
        "subtitle_file": subtitle_file,
        "total_frames": total_frames,
    }


def compile_kdenlive_project(
    spec: KdenliveProjectSpec,
    output_path: Path,
    *,
    use_relative_inside_root: bool = True,
) -> Path:
    """Compile a project atomically and validate it before replacing output."""
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _source_ass: Path | None = None
    if spec.subtitle_ass_path:
        _source_ass = Path(spec.subtitle_ass_path).expanduser()
        _validate_subtitle_file(_source_ass)
    root = _build_project_tree(
        spec,
        output,
        use_relative_inside_root=use_relative_inside_root,
    )
    if _source_ass is not None:
        _sidecar = output.with_name(f"{output.name}.ass")
        if _source_ass.resolve() != _sidecar.resolve():
            _tmp_sidecar = _sidecar.with_name(f".{_sidecar.name}.{uuid4().hex}.tmp")
            try:
                shutil.copyfile(_source_ass, _tmp_sidecar)
                os.replace(_tmp_sidecar, _sidecar)
            finally:
                _tmp_sidecar.unlink(missing_ok=True)
    temporary = output.with_name(f".{output.name}.{uuid4().hex}.tmp")
    try:
        ET.ElementTree(root).write(
            temporary,
            encoding="utf-8",
            xml_declaration=True,
        )
        validate_kdenlive_file(temporary)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return output
