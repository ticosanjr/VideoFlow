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
import threading
import time
from collections.abc import Mapping, Sequence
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


_FINGERPRINT_CACHE_LIMIT = 512
_FINGERPRINT_MEMORY_CACHE: dict[tuple[str, int, int], str] = {}
_FINGERPRINT_INODE_CACHE: dict[tuple[int, int, int, int], str] = {}
_FINGERPRINT_CACHE_LOCK = threading.Lock()


def clear_fingerprint_cache() -> None:
    """Clear the in-memory stat/inode-keyed video fingerprint caches."""
    with _FINGERPRINT_CACHE_LOCK:
        _FINGERPRINT_MEMORY_CACHE.clear()
        _FINGERPRINT_INODE_CACHE.clear()


def _video_cache_root_env() -> str:
    for name in ("VF_STUDIO_VIDEO_CACHE_DIR", "VF_SHARED_CACHE_DIR"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def _fingerprint_cache_path(video_path: Path) -> Path:
    env_value = _video_cache_root_env()
    if env_value:
        return Path(env_value).expanduser() / "_fingerprints.json"
    return (
        Path(video_path).expanduser().resolve().parent
        / "_vf_cache"
        / "_fingerprints.json"
    )


def _fingerprint_disk_key(path_key: str, mtime_ns: int, size: int) -> str:
    return f"{path_key}|{int(mtime_ns)}|{int(size)}"


def _read_persistent_fingerprints(path: Path) -> dict[str, str]:
    try:
        if not path.is_file():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    raw_entries = (
        payload.get("entries")
        if isinstance(payload.get("entries"), dict)
        else payload
    )
    if not isinstance(raw_entries, dict):
        return {}
    entries: dict[str, str] = {}
    for key, value in raw_entries.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        candidate = value.strip().lower()
        if len(candidate) != 64:
            continue
        try:
            int(candidate, 16)
        except ValueError:
            continue
        entries[key] = candidate
    return entries


def _remember_fingerprint_locked(
    memory_key: tuple[str, int, int],
    fingerprint: str,
) -> None:
    _FINGERPRINT_MEMORY_CACHE[memory_key] = fingerprint
    if len(_FINGERPRINT_MEMORY_CACHE) > _FINGERPRINT_CACHE_LIMIT:
        oldest = next(iter(_FINGERPRINT_MEMORY_CACHE))
        _FINGERPRINT_MEMORY_CACHE.pop(oldest, None)


def _store_persistent_fingerprint(
    cache_path: Path,
    disk_key: str,
    fingerprint: str,
) -> None:
    entries = _read_persistent_fingerprints(cache_path)
    entries[disk_key] = fingerprint
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(cache_path, entries)
    except OSError:
        return


def compute_video_fingerprint(video_path: Path) -> str:
    """SHA-256 streaming of the whole ``video_path`` file (1 MiB blocks).

    Independent of ``mtime_ns``, path or file name: the same bytes
    copied elsewhere hash identically, and flipping a single byte
    anywhere in the file changes the fingerprint. Repeated calls for
    the same path/mtime/size reuse memory or the lightweight
    ``_fingerprints.json`` sidecar; disabled shared cache never reads
    or writes that sidecar.
    """
    path = Path(video_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"video_not_found: {path}")
    try:
        stat = path.stat()
    except OSError as exc:
        raise FileNotFoundError(f"video_not_found: {path}") from exc
    resolved = path.resolve()
    path_key = os.path.normcase(str(resolved))
    mtime_ns = int(stat.st_mtime_ns)
    size = int(stat.st_size)
    memory_key = (path_key, mtime_ns, size)
    device = int(getattr(stat, "st_dev", 0) or 0)
    inode = int(getattr(stat, "st_ino", 0) or 0)
    inode_key = (device, inode, mtime_ns, size) if inode else None
    with _FINGERPRINT_CACHE_LOCK:
        cached = _FINGERPRINT_MEMORY_CACHE.get(memory_key)
        if cached is None and inode_key is not None:
            cached = _FINGERPRINT_INODE_CACHE.get(inode_key)
            if cached is not None:
                _FINGERPRINT_MEMORY_CACHE[memory_key] = cached
    if cached is not None:
        return cached
    disk_enabled = not is_shared_cache_disabled()
    persisted = ""
    cache_path = _fingerprint_cache_path(resolved)
    disk_key = _fingerprint_disk_key(path_key, mtime_ns, size)
    if disk_enabled:
        with _FINGERPRINT_CACHE_LOCK:
            persisted = _read_persistent_fingerprints(cache_path).get(
                disk_key,
                "",
            )
            if persisted:
                _remember_fingerprint_locked(memory_key, persisted)
        if persisted:
            return persisted
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_FINGERPRINT_CHUNK):
            digest.update(chunk)
    fingerprint = digest.hexdigest()
    with _FINGERPRINT_CACHE_LOCK:
        _remember_fingerprint_locked(memory_key, fingerprint)
        if inode_key is not None:
            _FINGERPRINT_INODE_CACHE[inode_key] = fingerprint
            if len(_FINGERPRINT_INODE_CACHE) > _FINGERPRINT_CACHE_LIMIT:
                oldest_inode = next(iter(_FINGERPRINT_INODE_CACHE))
                _FINGERPRINT_INODE_CACHE.pop(oldest_inode, None)
        if disk_enabled:
            _store_persistent_fingerprint(
                cache_path,
                disk_key,
                fingerprint,
            )
    return fingerprint


def video_cache_dir_name(video_path: Path, fingerprint: str) -> str:
    stem = Path(video_path).stem or "video"
    return f"{stem}_{fingerprint[:12]}"


def resolve_video_cache_dir(video_path: Path) -> Path:
    """``$VF_STUDIO_VIDEO_CACHE_DIR/<stem>_<fp12>`` or beside the video."""
    video = Path(video_path).expanduser()
    fingerprint = compute_video_fingerprint(video)
    name = video_cache_dir_name(video, fingerprint)
    env_value = _video_cache_root_env()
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


_SHARED_ASR_CACHE_SCHEMA_VERSION = 1
_SHARED_ASR_CACHE_DIR = "asr_shared"


def _safe_asr_cache_component(value: object, fallback: str) -> str:
    cleaned = re.sub(
        r"[^A-Za-z0-9._-]+",
        "_",
        str(value or "").strip(),
    ).strip("._")
    return cleaned[:80] or fallback


def shared_asr_cache_path(
    video_path: Path | str,
    model_name: str,
    language: str,
) -> Path:
    """Return ``<cache_root>/video_<fp>/asr_shared/asr_<model>_<lang>.json``.

    The path is keyed only by the full SHA-256 video fingerprint, never by
    the file name, so identical bytes under different names share the cache.
    """
    video = Path(video_path).expanduser()
    model_part = _safe_asr_cache_component(model_name, "model")
    language_part = _safe_asr_cache_component(language, "auto")
    fingerprint = compute_video_fingerprint(video)
    env_value = _video_cache_root_env()
    root = (
        Path(env_value).expanduser()
        if env_value
        else video.resolve().parent / "_vf_cache"
    )
    return (
        root
        / f"video_{fingerprint}"
        / _SHARED_ASR_CACHE_DIR
        / f"asr_{model_part}_{language_part}.json"
    )


def shared_asr_glossary_hash(
    glossary: Sequence[str] | str | None = None,
    *,
    glossary_hash: str | None = None,
) -> str:
    """Return a deterministic hash for the auto-baseline glossary key."""
    if glossary_hash is not None:
        return str(glossary_hash).strip().casefold()
    if glossary is None:
        return ""
    raw_items: Sequence[object]
    if isinstance(glossary, str):
        raw_items = [glossary]
    else:
        raw_items = list(glossary)
    normalized = sorted(
        {
            " ".join(str(item).strip().casefold().split())
            for item in raw_items
            if str(item or "").strip()
        }
    )
    if not normalized:
        return ""
    return hashlib.sha256(
        "|".join(normalized).encode("utf-8")
    ).hexdigest()


def load_shared_asr_cache(
    video_path: Path | str,
    model_name: str = "",
    language: str = "",
    *,
    model_size: str | None = None,
    glossary: Sequence[str] | str | None = None,
    glossary_hash: str | None = None,
) -> dict[str, Any] | None:
    """Load a validated shared ASR cache payload, else fail-closed miss."""
    if is_shared_cache_disabled():
        return None
    if not model_name and model_size:
        model_name = model_size
    first_path = Path(str(video_path)).expanduser()
    direct_json = (
        not model_name
        and not language
        and first_path.suffix.casefold() == ".json"
    )
    if direct_json:
        try:
            payload = json.loads(
                first_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        words = payload.get("words")
        segments = payload.get("segments")
        if not isinstance(words, list) or not isinstance(segments, list):
            return None
        if not str(payload.get("video_fingerprint") or "").strip():
            return None
        return payload
    video = Path(video_path).expanduser()
    if not video.is_file():
        return None
    try:
        current_fingerprint = compute_video_fingerprint(video)
    except OSError:
        return None
    path = shared_asr_cache_path(video, model_name, language)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if str(payload.get("video_fingerprint") or "") != current_fingerprint:
        return None
    stored_model = str(payload.get("model_name") or "")
    if stored_model and stored_model != str(model_name):
        return None
    stored_language = str(payload.get("language") or "")
    if stored_language and stored_language != str(language or ""):
        return None
    expected_glossary = shared_asr_glossary_hash(
        glossary,
        glossary_hash=glossary_hash,
    )
    stored_glossary = str(payload.get("glossary_hash") or "")
    if stored_glossary != expected_glossary:
        return None
    words = payload.get("words")
    segments = payload.get("segments")
    if not isinstance(words, list) or not isinstance(segments, list):
        return None
    return payload


def save_shared_asr_cache(
    video_path: Path | str,
    model_name: str = "",
    language: str = "",
    payload: Mapping[str, Any] | None = None,
    *,
    model_size: str | None = None,
    words: Sequence[Mapping[str, Any]] | None = None,
    segments: Sequence[Mapping[str, Any]] | None = None,
    glossary: Sequence[str] | str | None = None,
    glossary_hash: str | None = None,
    **extra: Any,
) -> Path | None:
    """Atomically persist a neutral ``words``/``segments`` ASR cache."""
    if is_shared_cache_disabled():
        return None
    if (
        isinstance(model_name, Mapping)
        and not language
        and payload is None
    ):
        # Support ``save_shared_asr_cache(cache_path, payload)``.
        candidate = Path(str(video_path)).expanduser()
        if candidate.suffix.casefold() == ".json":
            stored = dict(model_name)
            stored.setdefault("schema_version", 1)
            stored.setdefault("words", [])
            stored.setdefault("segments", [])
            return write_json_atomic(candidate, stored)
    if not model_name and model_size:
        model_name = model_size
    video = Path(video_path).expanduser()
    try:
        fingerprint = compute_video_fingerprint(video)
    except OSError:
        return None
    path = shared_asr_cache_path(video, model_name, language)
    stored_payload: dict[str, Any] = (
        dict(payload) if isinstance(payload, Mapping) else {}
    )
    for key, value in extra.items():
        if key not in stored_payload and value is not None:
            stored_payload[key] = value
    if words is not None:
        stored_payload["words"] = [dict(item) for item in words]
    else:
        raw_words = stored_payload.get("words")
        stored_payload["words"] = (
            list(raw_words) if isinstance(raw_words, list) else []
        )
    if segments is not None:
        stored_payload["segments"] = [dict(item) for item in segments]
    else:
        raw_segments = stored_payload.get("segments")
        stored_payload["segments"] = (
            list(raw_segments) if isinstance(raw_segments, list) else []
        )
    stored_payload["schema_version"] = (
        _SHARED_ASR_CACHE_SCHEMA_VERSION
    )
    stored_payload["video_fingerprint"] = fingerprint
    stored_payload["model_name"] = str(model_name)
    stored_payload["model_size"] = str(
        model_size or stored_payload.get("model_size") or model_name
    )
    stored_payload["language"] = str(language or "")
    if glossary_hash is not None or glossary is not None:
        stored_payload["glossary_hash"] = shared_asr_glossary_hash(
            glossary,
            glossary_hash=glossary_hash,
        )
    else:
        stored_payload["glossary_hash"] = str(
            stored_payload.get("glossary_hash") or ""
        )
    return write_json_atomic(path, stored_payload)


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
