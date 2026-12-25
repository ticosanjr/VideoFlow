"""Deterministic SHA-256 render cache for MoGraph assets."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from uuid import uuid4

from vf_core.ffmpeg import probe_webm_has_alpha

CACHE_SCHEMA_VERSION = "1"
CACHE_DIR_ENV = "VF_MOGRAPH_CACHE_DIR"
_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_SAFE_SUFFIX_RE = re.compile(r"^\.[A-Za-z0-9]{1,16}$")


def canonical_json(value: Any) -> str:
    """Serialize ``value`` deterministically for hashing."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def _style_json(style: Any) -> Any:
    if style is None:
        return None
    if hasattr(style, "model_dump"):
        return style.model_dump(mode="json")
    if isinstance(style, Mapping):
        return dict(style)
    return style


def compute_cache_key(
    template: str,
    version: str = CACHE_SCHEMA_VERSION,
    params: Mapping[str, Any] | None = None,
    style: Any = None,
    aspect_preset: str = "landscape_16_9",
    fps: int = 30,
    duration_sec: float = 3.5,
    alpha: bool = True,
    *,
    extra: Mapping[str, Any] | None = None,
) -> str:
    """SHA-256 of the canonical render configuration."""
    try:
        fps_value = int(fps)
        duration_value = float(duration_sec)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("invalid_cache_params") from exc
    if (
        fps_value <= 0
        or not math.isfinite(duration_value)
        or duration_value <= 0.0
    ):
        raise ValueError("invalid_cache_params")
    payload = {
        "template": str(template),
        "version": str(version),
        "params": dict(params or {}),
        "style": _style_json(style),
        "aspect_preset": str(aspect_preset),
        "fps": fps_value,
        "duration_sec": duration_value,
        "alpha": bool(alpha),
    }
    if extra:
        payload.update(extra)
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def default_cache_dir() -> Path:
    """Resolve the default cache directory from env or user home."""
    override = os.environ.get(CACHE_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cache" / "vf-mograph"


def cache_file_path(
    cache_dir: Path | str,
    key: str,
    *,
    suffix: str = ".webm",
) -> Path:
    if (
        not isinstance(key, str)
        or not key
        or ".." in key
        or "/" in key
        or "\\" in key
        or not _SAFE_KEY_RE.match(key)
    ):
        raise ValueError("invalid_cache_key")
    if not isinstance(suffix, str) or not _SAFE_SUFFIX_RE.match(suffix):
        raise ValueError("invalid_cache_suffix")
    return Path(cache_dir).expanduser() / f"{key}{suffix}"


def validate_cache_file(
    path: Path | str,
    *,
    require_alpha: bool = False,
) -> bool:
    """Validate a cache file exists, is non-empty and optionally has alpha."""
    target = Path(path)
    try:
        if not target.is_file():
            return False
        if target.stat().st_size <= 0:
            return False
    except OSError:
        return False
    if require_alpha and target.suffix.lower() == ".webm":
        return bool(probe_webm_has_alpha(target))
    return True


def sha256_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cache_lookup(
    cache_dir: Path | str,
    key: str,
    *,
    suffix: str = ".webm",
    require_alpha: bool = False,
) -> Path | None:
    """Return the cached file on a valid hit, otherwise ``None``."""
    target = cache_file_path(cache_dir, key, suffix=suffix)
    if validate_cache_file(target, require_alpha=require_alpha):
        return target
    return None


def cache_store(
    cache_dir: Path | str,
    key: str,
    source_path: Path | str,
    *,
    suffix: str = ".webm",
) -> Path:
    """Atomically store an existing rendered file in the cache."""
    source = Path(source_path)
    if not source.is_file() or source.stat().st_size <= 0:
        raise ValueError("cache_store requires a non-empty rendered file")
    destination = cache_file_path(cache_dir, key, suffix=suffix)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


class RenderCache:
    """Small object-oriented wrapper around the deterministic cache."""

    def __init__(self, cache_dir: Path | str | None = None) -> None:
        self.cache_dir = (
            Path(cache_dir).expanduser() if cache_dir is not None else default_cache_dir()
        )

    def lookup(
        self,
        key: str,
        *,
        suffix: str = ".webm",
        require_alpha: bool = False,
    ) -> Path | None:
        return cache_lookup(
            self.cache_dir,
            key,
            suffix=suffix,
            require_alpha=require_alpha,
        )

    def store(
        self,
        key: str,
        source_path: Path | str,
        *,
        suffix: str = ".webm",
    ) -> Path:
        return cache_store(
            self.cache_dir,
            key,
            source_path,
            suffix=suffix,
        )


__all__ = [
    "CACHE_DIR_ENV",
    "CACHE_SCHEMA_VERSION",
    "RenderCache",
    "cache_file_path",
    "cache_lookup",
    "cache_store",
    "canonical_json",
    "compute_cache_key",
    "default_cache_dir",
    "sha256_file",
    "validate_cache_file",
]
