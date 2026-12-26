"""Content-addressed artifact cache with atomic promotion and hardlink reuse."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import shutil
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from uuid import uuid4

ArtifactValidator = Callable[[Path], bool]
_STATS_LOCK = threading.Lock()
_STATS: dict[str, int] = {"hits": 0, "misses": 0}
_LOCKS_GUARD = threading.Lock()
_KEY_LOCKS: dict[str, threading.Lock] = {}


def reset_artifact_cache_stats() -> None:
    """Reset process-local artifact cache counters (diagnostics/tests)."""
    with _STATS_LOCK:
        _STATS["hits"] = 0
        _STATS["misses"] = 0


def get_artifact_cache_stats() -> dict[str, int]:
    """Return a snapshot of process-local cache hits/misses."""
    with _STATS_LOCK:
        return {"hits": int(_STATS["hits"]), "misses": int(_STATS["misses"])}


def _bump_stat(key: str, amount: int = 1) -> None:
    with _STATS_LOCK:
        _STATS[key] = int(_STATS.get(key, 0)) + int(amount)


def compute_artifact_key(
    inputs_hash: str,
    params: Mapping[str, Any] | None = None,
    *,
    version: str = "v1",
) -> str:
    """Build a deterministic SHA-256 key from input hash + canonical params."""
    payload = {
        "version": str(version),
        "inputs_hash": str(inputs_hash),
        "params": dict(params or {}),
    }
    raw = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _safe_cache_name(key: str, suffix: str = "") -> str:
    raw = str(key or "").strip()
    if not raw:
        raw = hashlib.sha256(b"empty-key").hexdigest()
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._-") or hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()
    if len(safe) > 180:
        digest = hashlib.sha256(safe.encode("utf-8")).hexdigest()[:32]
        safe = safe[:140] + "_" + digest
    normalized_suffix = str(suffix or "")
    if normalized_suffix and not normalized_suffix.startswith("."):
        normalized_suffix = "." + normalized_suffix
    if normalized_suffix and not safe.casefold().endswith(normalized_suffix.casefold()):
        safe += normalized_suffix
    return safe


def artifact_cache_path(
    cache_dir: Path | str,
    key: str,
    *,
    suffix: str = "",
) -> Path:
    """Resolve the deterministic cache path for ``key``."""
    return Path(cache_dir).expanduser() / _safe_cache_name(key, suffix)


def _key_lock(target: Path) -> threading.Lock:
    lock_key = os.path.normcase(str(target))
    with _LOCKS_GUARD:
        lock = _KEY_LOCKS.get(lock_key)
        if lock is None:
            lock = threading.Lock()
            _KEY_LOCKS[lock_key] = lock
        return lock


def _cleanup_stale_staging(target: Path) -> None:
    """Remove interrupted ``.tmp`` staging siblings for one cache key."""
    parent = target.parent
    if not parent.is_dir():
        return
    prefix = f".{target.stem}."
    suffix = f".tmp{target.suffix}"
    try:
        candidates = list(parent.glob(f"{prefix}*{suffix}"))
    except OSError:
        return
    for candidate in candidates:
        try:
            if candidate.is_file():
                candidate.unlink(missing_ok=True)
        except OSError:
            continue


def _is_valid_artifact(path: Path, validator: ArtifactValidator | None = None) -> bool:
    try:
        if not path.is_file() or path.stat().st_size <= 0:
            return False
    except OSError:
        return False
    if validator is not None:
        try:
            return bool(validator(path))
        except Exception:  # noqa: BLE001 - invalid cache is a miss
            return False
    return True


def _call_builder(builder_fn: Callable[..., Any], staging: Path) -> Any:
    try:
        signature = inspect.signature(builder_fn)
    except (TypeError, ValueError):
        return builder_fn(staging)
    positional = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    has_varargs = any(
        parameter.kind is inspect.Parameter.VAR_POSITIONAL
        for parameter in signature.parameters.values()
    )
    if has_varargs or positional:
        return builder_fn(staging)
    return builder_fn()


def lookup_cached_artifact(
    cache_dir: Path | str,
    key: str,
    *,
    suffix: str = "",
    validator: ArtifactValidator | None = None,
) -> Path | None:
    """Return a valid cached artifact path (recording a hit) or ``None``."""
    target = artifact_cache_path(cache_dir, key, suffix=suffix)
    if _is_valid_artifact(target, validator):
        _bump_stat("hits")
        return target
    return None


def materialize_cached_artifact(
    source: Path | str,
    destination: Path | str | None = None,
    *,
    copy_fallback: bool = True,
) -> Path:
    """Reuse a cached artifact via direct reference, hardlink, or copy.

    ``destination=None`` returns the read-only cache path directly. When a
    local destination is required, a hardlink is attempted first; on
    cross-device/unsupported filesystems it either copies atomically
    (``copy_fallback=True``) or falls back to the direct cache reference.
    """
    src = Path(source).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"artifact_cache_source_missing: {src}")
    if destination is None:
        return src
    dest = Path(destination).expanduser()
    if dest.exists():
        try:
            if os.path.samefile(src, dest):
                return dest.resolve()
        except OSError:
            pass
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(f".{dest.name}.{uuid4().hex}.tmp")
    try:
        try:
            os.link(src, temporary)
            os.replace(temporary, dest)
            return dest.resolve()
        except OSError:
            temporary.unlink(missing_ok=True)
            if not copy_fallback:
                return src
            shutil.copy2(src, temporary)
            os.replace(temporary, dest)
            return dest.resolve()
    finally:
        temporary.unlink(missing_ok=True)


def _promote_staging(
    staging: Path,
    target: Path,
    produced: Any,
    *,
    validator: ArtifactValidator | None,
) -> None:
    source = staging
    if isinstance(produced, (str, Path)) and str(produced).strip():
        candidate = Path(produced).expanduser()
        if candidate.is_file():
            source = candidate
    if not _is_valid_artifact(source, validator):
        raise RuntimeError("artifact_builder_produced_no_valid_file")
    if source.resolve() != staging.resolve():
        staging.unlink(missing_ok=True)
        materialize_cached_artifact(
            source,
            staging,
            copy_fallback=True,
        )
    if not _is_valid_artifact(staging, validator):
        raise RuntimeError("artifact_builder_produced_no_valid_file")
    os.replace(staging, target)


def get_or_build_artifact(
    cache_dir: Path | str,
    key: str,
    builder_fn: Callable[..., Any],
    *,
    suffix: str = "",
    validator: ArtifactValidator | None = None,
    materialize_to: Path | str | None = None,
    copy_fallback: bool = True,
) -> Path:
    """Return a content-addressed cached artifact, building it on miss.

    The builder receives a unique staging path with the target suffix when it
    accepts an argument (or a zero-argument callable returning a file path).
    Staging is promoted with ``os.replace`` only after validation; failures
    remove the partial file and never publish an invalid cache entry.
    """
    target = artifact_cache_path(cache_dir, key, suffix=suffix)
    if _is_valid_artifact(target, validator):
        _bump_stat("hits")
        return materialize_cached_artifact(
            target,
            materialize_to,
            copy_fallback=copy_fallback,
        )
    lock = _key_lock(target)
    with lock:
        if _is_valid_artifact(target, validator):
            _bump_stat("hits")
            return materialize_cached_artifact(
                target,
                materialize_to,
                copy_fallback=copy_fallback,
            )
        _bump_stat("misses")
        target.parent.mkdir(parents=True, exist_ok=True)
        _cleanup_stale_staging(target)
        staging = target.with_name(
            f".{target.stem}.{uuid4().hex}.tmp{target.suffix}"
        )
        try:
            produced = _call_builder(builder_fn, staging)
            _promote_staging(
                staging,
                target,
                produced,
                validator=validator,
            )
        except BaseException:
            staging.unlink(missing_ok=True)
            raise
        finally:
            staging.unlink(missing_ok=True)
        return materialize_cached_artifact(
            target,
            materialize_to,
            copy_fallback=copy_fallback,
        )


def store_artifact_file(
    cache_dir: Path | str,
    key: str,
    source: Path | str,
    *,
    suffix: str = "",
    validator: ArtifactValidator | None = None,
) -> Path:
    """Atomically store an existing non-empty artifact under ``key``."""
    src = Path(source).expanduser()
    if not _is_valid_artifact(src, None):
        raise ValueError("artifact_source_missing_or_empty")
    target = artifact_cache_path(cache_dir, key, suffix=suffix)
    if _is_valid_artifact(target, validator):
        _bump_stat("hits")
        return target
    lock = _key_lock(target)
    with lock:
        if _is_valid_artifact(target, validator):
            _bump_stat("hits")
            return target
        _bump_stat("misses")
        target.parent.mkdir(parents=True, exist_ok=True)
        _cleanup_stale_staging(target)
        staging = target.with_name(
            f".{target.stem}.{uuid4().hex}.tmp{target.suffix}"
        )
        try:
            materialize_cached_artifact(src, staging, copy_fallback=True)
            if not _is_valid_artifact(staging, validator):
                raise RuntimeError("artifact_store_source_invalid")
            os.replace(staging, target)
        finally:
            staging.unlink(missing_ok=True)
        return target


__all__ = [
    "ArtifactValidator",
    "artifact_cache_path",
    "compute_artifact_key",
    "get_artifact_cache_stats",
    "get_or_build_artifact",
    "lookup_cached_artifact",
    "materialize_cached_artifact",
    "reset_artifact_cache_stats",
    "store_artifact_file",
]
