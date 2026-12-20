"""Shared per-video cache (``_vf_cache/``) reused across projects.

One Whisper/decupagem/scene-map/dialogue analysis per source
video, keyed by a deterministic fingerprint of the file bytes, so
every format/project derived from the same video reuses the same
verified base instead of re-running the expensive stages.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Literal

from .contracts import JobState, write_json_atomic

_FINGERPRINT_CHUNK = 1_048_576

_SHARED_CACHE_DISABLED_VALUES = {"1", "true", "yes", "on"}

_PRUNE_MARKER_DIRS = ("cut_work", "base_export", "audio_cache")


def is_shared_cache_disabled() -> bool:
    """True when ``VF_STUDIO_DISABLE_SHARED_CACHE`` opts out of ``_vf_cache/``."""
    value = os.environ.get("VF_STUDIO_DISABLE_SHARED_CACHE", "").strip().casefold()
    return value in _SHARED_CACHE_DISABLED_VALUES


def compute_video_fingerprint(video_path: Path) -> str:
    """SHA-256 streaming of the whole ``video_path`` file (1 MiB blocks).

    Independent of ``mtime_ns``, path or file name: the same bytes
    copied elsewhere hash identically, and flipping a single byte
    anywhere in the file changes the fingerprint.
    """
    path = Path(video_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"video_not_found: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_FINGERPRINT_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def video_cache_dir_name(video_path: Path, fingerprint: str) -> str:
    stem = Path(video_path).stem or "video"
    return f"{stem}_{fingerprint[:12]}"


def resolve_video_cache_dir(video_path: Path) -> Path:
    """``$VF_STUDIO_VIDEO_CACHE_DIR/<stem>_<fp12>`` or beside the video."""
    video = Path(video_path).expanduser()
    fingerprint = compute_video_fingerprint(video)
    name = video_cache_dir_name(video, fingerprint)
    env_value = os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
    if env_value:
        return Path(env_value).expanduser() / name
    return video.resolve().parent / "_vf_cache" / name


def video_cache_index_path(cache_dir: Path) -> Path:
    return Path(cache_dir) / "cache_index.json"


def read_video_cache_index(cache_dir: Path) -> dict[str, Any]:
    path = video_cache_index_path(Path(cache_dir))
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def update_video_cache_index(cache_dir: Path, updates: dict[str, Any]) -> dict[str, Any]:
    """Merge ``updates`` into ``cache_index.json`` atomically.

    When the shared cache is disabled, nothing is read from or
    written to ``_vf_cache/``; the proposed updates are echoed back
    with ``reason="shared_cache_disabled"`` so callers keep working.
    """
    if is_shared_cache_disabled():
        return {**dict(updates), "reason": "shared_cache_disabled"}
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    index = read_video_cache_index(cache)
    index.update(updates)
    write_json_atomic(video_cache_index_path(cache), index)
    return index


def _cache_dir_size(path: Path) -> int:
    total = 0
    for candidate in path.rglob("*"):
        if candidate.is_file():
            try:
                total += candidate.stat().st_size
            except OSError:
                continue
    return total


def _is_cache_child(path: Path) -> bool:
    if (path / "cache_index.json").is_file():
        return True
    return any((path / name).is_dir() for name in _PRUNE_MARKER_DIRS)


def prune_video_cache(
    cache_root: Path,
    *,
    max_age_days: float = 30.0,
    max_total_gb: float = 10.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Evict stale/oversized per-video cache entries under ``cache_root``.

    Fail-closed: only direct child directories that look like cache
    entries (``cache_index.json`` or a ``cut_work``/``base_export``/
    ``audio_cache`` marker) are ever considered; loose files and
    unrelated folders are left untouched. Entries older than
    ``max_age_days`` (by directory mtime) go first, then the oldest
    remaining entries until the total fits ``max_total_gb``.
    ``dry_run`` computes the same payload without deleting.
    """
    root = Path(cache_root).expanduser()
    empty: dict[str, Any] = {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }
    if not root.is_dir():
        return empty
    if float(max_age_days) < 0 or float(max_total_gb) < 0:
        raise ValueError("invalid_prune_limits")
    now = time.time()
    max_age_sec = float(max_age_days) * 86400.0
    max_total_bytes = int(float(max_total_gb) * (1024**3))
    entries: list[tuple[Path, int, float]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or not _is_cache_child(child):
            continue
        try:
            mtime = child.stat().st_mtime
        except OSError:
            continue
        entries.append((child, _cache_dir_size(child), mtime))
    removed: list[str] = []
    kept: list[str] = []
    freed_bytes = 0
    remaining_bytes = 0
    survivors: list[tuple[Path, int, float]] = []
    for child, size, mtime in entries:
        if now - mtime > max_age_sec:
            removed.append(child.name)
            freed_bytes += size
        else:
            survivors.append((child, size, mtime))
    survivors.sort(key=lambda item: (item[2], item[0].name))
    total_survivors = sum(size for _child, size, _mtime in survivors)
    for child, size, _mtime in survivors:
        if total_survivors > max_total_bytes:
            removed.append(child.name)
            freed_bytes += size
            total_survivors -= size
        else:
            kept.append(child.name)
            remaining_bytes += size
    if not dry_run:
        for name in removed:
            shutil.rmtree(root / name)
    return {
        "ok": True,
        "removed": removed,
        "kept": kept,
        "freed_bytes": int(freed_bytes),
        "remaining_bytes": int(remaining_bytes),
    }


def record_base_export(
    cache_dir: Path,
    *,
    video_fingerprint: str,
    aggressiveness: str,
    cut_mode: str,
    verify_passed: bool,
    base_export_dir: Path,
) -> dict[str, Any]:
    """Append/replace the verified base entry for a decupagem key."""
    cache = Path(cache_dir)
    index = read_video_cache_index(cache)
    bases = [
        item
        for item in index.get("bases", [])
        if isinstance(item, dict)
        and not (
            item.get("video_fingerprint") == video_fingerprint
            and item.get("aggressiveness") == aggressiveness
            and item.get("cut_mode") == cut_mode
        )
    ]
    bases.append(
        {
            "video_fingerprint": video_fingerprint,
            "aggressiveness": aggressiveness,
            "cut_mode": cut_mode,
            "verify_passed": bool(verify_passed),
            "base_export": str(Path(base_export_dir).resolve()),
        }
    )
    return update_video_cache_index(cache, {"bases": bases})


def audio_cache_path(video_path: Path, cache_key: str) -> Path:
    """Deterministic WAV cache slot for a dialogue fingerprint key."""
    safe_key = re.sub(r"[^A-Za-z0-9_-]", "-", str(cache_key)).strip("-_")
    if not safe_key:
        safe_key = hashlib.sha256(str(cache_key).encode("utf-8")).hexdigest()[:16]
    return resolve_video_cache_dir(video_path) / "audio_cache" / f"{safe_key}.wav"


def link_or_copy_file(source: Path, destination: Path) -> Path:
    """Materialize ``destination`` as a hardlink to ``source`` when possible."""
    src = Path(source)
    dest = Path(destination)
    if not src.is_file():
        raise FileNotFoundError(f"cache_source_missing: {src}")
    if dest.exists():
        try:
            if os.path.samefile(src, dest):
                return dest
        except OSError:
            pass
        dest.unlink()
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dest)
    except OSError:
        shutil.copy2(src, dest)
    return dest


materialize_cached_file = link_or_copy_file


def _media_pool_root() -> Path:
    env_value = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR", "").strip()
    if env_value:
        return Path(env_value).expanduser()
    return Path.home() / ".vf-studio" / "pool"


def resolve_shared_media_pool(
    kind: Literal["broll", "audio"],
) -> Path:
    """Global shared media pool dir (``$VF_STUDIO_MEDIA_POOL_DIR/<kind>``
    or ``~/.vf-studio/pool/<kind>``), created on demand."""
    if kind not in {"broll", "audio"}:
        raise ValueError("invalid_media_pool_kind")
    pool = _media_pool_root() / kind
    pool.mkdir(parents=True, exist_ok=True)
    return pool


def prune_media_pool(
    pool_root: Path | None = None,
    *,
    max_age_days: float = 30.0,
    max_total_gb: float = 10.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Evict stale/oversized files from the shared global media pool.

    Only files directly inside ``<pool_root>/broll`` and
    ``<pool_root>/audio`` are considered; loose files and any other
    directory are never touched. Expired files go first, then the
    oldest remaining files until the total fits ``max_total_gb``.
    ``pool_root=None`` resolves ``$VF_STUDIO_MEDIA_POOL_DIR`` or the
    default ``~/.vf-studio/pool``. ``dry_run`` reports the same
    eviction plan without deleting anything.
    """
    root = Path(pool_root).expanduser() if pool_root is not None else _media_pool_root()
    empty: dict[str, Any] = {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }
    if not root.is_dir():
        return empty
    if float(max_age_days) < 0 or float(max_total_gb) < 0:
        raise ValueError("invalid_prune_limits")
    now = time.time()
    max_age_sec = float(max_age_days) * 86400.0
    max_total_bytes = int(float(max_total_gb) * (1024**3))
    entries: list[tuple[Path, str, int, float]] = []
    for kind in ("broll", "audio"):
        kind_dir = root / kind
        if not kind_dir.is_dir():
            continue
        for candidate in sorted(kind_dir.iterdir(), key=lambda path: path.name):
            if not candidate.is_file():
                continue
            try:
                stat = candidate.stat()
            except OSError:
                continue
            entries.append(
                (
                    candidate,
                    f"{kind}/{candidate.name}",
                    int(stat.st_size),
                    float(stat.st_mtime),
                )
            )
    removed: list[str] = []
    removed_paths: list[Path] = []
    kept: list[str] = []
    freed_bytes = 0
    remaining_bytes = 0
    survivors: list[tuple[Path, str, int, float]] = []
    for path, label, size, mtime in entries:
        if now - mtime > max_age_sec:
            removed.append(label)
            removed_paths.append(path)
            freed_bytes += size
        else:
            survivors.append((path, label, size, mtime))
    survivors.sort(key=lambda item: (item[3], item[1]))
    total_survivors = sum(size for _p, _l, size, _m in survivors)
    for path, label, size, _mtime in survivors:
        if total_survivors > max_total_bytes:
            removed.append(label)
            removed_paths.append(path)
            freed_bytes += size
            total_survivors -= size
        else:
            kept.append(label)
            remaining_bytes += size
    if not dry_run:
        for path in removed_paths:
            path.unlink(missing_ok=True)
    return {
        "ok": True,
        "removed": removed,
        "kept": kept,
        "freed_bytes": int(freed_bytes),
        "remaining_bytes": int(remaining_bytes),
    }


def save_scene_map_to_cache(video_path: Path, scene_map_path: Path) -> Path:
    """Mirror ``scene_map_path`` into ``<cache>/base_export/``."""
    cache_dir = resolve_video_cache_dir(Path(video_path).expanduser())
    dest = cache_dir / "base_export" / "scene_map.json"
    source = Path(scene_map_path).expanduser()
    if source.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    return dest


def _available_bases(cache_dir: Path, fingerprint: str) -> list[dict[str, Any]]:
    index = read_video_cache_index(cache_dir)
    available: list[dict[str, Any]] = []
    for entry in index.get("bases", []):
        if not isinstance(entry, dict):
            continue
        if entry.get("video_fingerprint") != fingerprint:
            continue
        available.append(
            {
                "aggressiveness": str(entry.get("aggressiveness") or ""),
                "cut_mode": str(entry.get("cut_mode") or ""),
                "verify_passed": entry.get("verify_passed") is True,
            }
        )
    return available


def _find_verified_base(
    cache_dir: Path,
    fingerprint: str,
    aggressiveness: str | None,
    cut_mode: str | None,
) -> Path | None:
    index = read_video_cache_index(cache_dir)
    bases = index.get("bases", [])
    if not isinstance(bases, list):
        return None
    for entry in reversed(bases):
        if not isinstance(entry, dict):
            continue
        if entry.get("video_fingerprint") != fingerprint:
            continue
        if aggressiveness is not None and (entry.get("aggressiveness") != aggressiveness):
            continue
        if cut_mode is not None and (entry.get("cut_mode") != cut_mode):
            continue
        if entry.get("verify_passed") is not True:
            continue
        base_export = Path(str(entry.get("base_export") or ""))
        if not base_export.is_absolute():
            base_export = cache_dir / base_export
        if (base_export / "base_timeline.json").is_file() and (
            base_export / "edited_transcript.json"
        ).is_file():
            return base_export
    return None


def clone_cached_base_job(
    video_path: Path,
    output_dir: Path,
    *,
    channel_profile: str = "default",
    hide_v1: bool | None = None,
    aggressiveness: str | None = None,
    cut_mode: str | None = None,
) -> dict[str, Any]:
    """Clone a verified cached decupagem into ``output_dir/_dados/``.

    Returns a cache-miss payload (never raises for a miss) when no
    verified base exists for the current video fingerprint; an
    edited source file changes the fingerprint and therefore
    misses instead of reusing a stale transcript.
    """
    from .profiles import load_channel_profile
    from .workspace import ensure_project_layout

    video = Path(video_path).expanduser().resolve()
    fingerprint = compute_video_fingerprint(video)
    cache_dir = resolve_video_cache_dir(video)
    if is_shared_cache_disabled():
        return {
            "ok": False,
            "hit": False,
            "reason": "shared_cache_disabled",
            "cache_dir": str(cache_dir),
            "video_fingerprint": fingerprint,
            "available_bases": [],
        }
    base_export = _find_verified_base(cache_dir, fingerprint, aggressiveness, cut_mode)
    if base_export is None:
        return {
            "ok": False,
            "hit": False,
            "reason": "cache_miss",
            "cache_dir": str(cache_dir),
            "video_fingerprint": fingerprint,
            "available_bases": _available_bases(cache_dir, fingerprint),
        }
    output = Path(output_dir).expanduser().resolve()
    layout = ensure_project_layout(output)
    copied: dict[str, Path] = {}
    for name in (
        "base_timeline.json",
        "edited_transcript.json",
        "source_transcript.json",
        "edited_audio_envelope.json",
        "scene_map.json",
        "aligned_words.json",
    ):
        source = base_export / name
        if source.is_file():
            target = layout.state_dir / name
            shutil.copyfile(source, target)
            copied[name] = target
    script_source = base_export / "edited_script.txt"
    if script_source.is_file():
        shutil.copyfile(script_source, layout.relatorios_dir / "edited_script.txt")
    profile_name = channel_profile or "default"
    try:
        profile = load_channel_profile(profile_name)
        resolved_hide_v1 = profile.hide_v1 if hide_v1 is None else bool(hide_v1)
    except ValueError:
        profile_name = "default"
        resolved_hide_v1 = False if hide_v1 is None else bool(hide_v1)
    base_meta: dict[str, Any] = {}
    meta_source = base_export / "base_meta.json"
    if meta_source.is_file():
        try:
            parsed_meta = json.loads(meta_source.read_text(encoding="utf-8-sig"))
            if isinstance(parsed_meta, dict):
                base_meta = parsed_meta
        except (OSError, ValueError, json.JSONDecodeError):
            base_meta = {}
    raw_corrections = base_meta.get("text_corrections")
    text_corrections = (
        {str(k): str(v) for k, v in raw_corrections.items()}
        if isinstance(raw_corrections, dict)
        else {}
    )
    raw_glossary = base_meta.get("glossary")
    glossary = [str(term) for term in raw_glossary] if isinstance(raw_glossary, list) else []

    def _copied_path(name: str) -> str:
        target = copied.get(name)
        return str(target.resolve()) if target is not None else ""

    stem = video.stem or "video"
    job = JobState(
        job_id=f"{stem}_clone",
        project_dir=str(output),
        source_video=str(video),
        base_video=str(video),
        base_timeline_path=_copied_path("base_timeline.json"),
        edited_transcript_path=_copied_path("edited_transcript.json"),
        source_transcript_path=_copied_path("source_transcript.json"),
        audio_envelope_path=_copied_path("edited_audio_envelope.json"),
        scene_map_path=_copied_path("scene_map.json"),
        cut_aligned_words_path=_copied_path("aligned_words.json"),
        text_corrections=text_corrections,
        glossary=glossary,
        channel_profile=profile_name,
        hide_v1=resolved_hide_v1,
        layout_version=2,
        video_fingerprint=fingerprint,
        completed_stages=["cut"],
        manifests={},
    )
    job_path = layout.state_dir / f"{stem}_job_state.json"
    write_json_atomic(job_path, job)
    return {
        "ok": True,
        "hit": True,
        "job_state_path": str(job_path),
        "base_timeline_path": str(copied.get("base_timeline.json", layout.state_dir)),
        "edited_transcript_path": str(copied.get("edited_transcript.json", layout.state_dir)),
        "scene_map_path": str(copied.get("scene_map.json", "")),
        "video_fingerprint": fingerprint,
        "cache_dir": str(cache_dir),
    }
