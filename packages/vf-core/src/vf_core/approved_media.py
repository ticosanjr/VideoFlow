"""Approved-media libraries (``~/.vf-studio/approved/{sfx,music,broll}``)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

ApprovedSourceMode = Literal["auto", "approved_only", "online_only"]
ApprovedKind = Literal["sfx", "music", "broll"]
MediaFilter = Literal["all", "video", "image", "audio"]

_AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"}
_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_EXTENSIONS_BY_FILTER: dict[str, set[str]] = {
    "audio": _AUDIO_EXTENSIONS,
    "video": _VIDEO_EXTENSIONS,
    "image": _IMAGE_EXTENSIONS,
    "all": _AUDIO_EXTENSIONS | _VIDEO_EXTENSIONS | _IMAGE_EXTENSIONS,
}


def default_approved_root() -> Path:
    """Persistent per-user approved-media root."""
    return Path.home() / ".vf-studio" / "approved"


def resolve_approved_dir(
    kind: ApprovedKind,
    *,
    explicit_dir: str | Path | None = None,
    search_from: str | Path | None = None,
) -> Path:
    """Resolve the approved dir for ``kind`` by precedence.

    explicit_dir -> ``$VF_STUDIO_APPROVED_DIR/<kind>`` ->
    ``<search_from>/approved/<kind>`` (when it exists) ->
    ``~/.vf-studio/approved/<kind>``.
    """
    if explicit_dir:
        return Path(explicit_dir).expanduser()
    env_root = os.environ.get("VF_STUDIO_APPROVED_DIR", "").strip()
    if env_root:
        return Path(env_root).expanduser() / kind
    if search_from is not None:
        base = Path(search_from).expanduser()
        if base.is_file():
            base = base.parent
        local = base / "approved" / kind
        if local.is_dir():
            return local
    return default_approved_root() / kind


def list_approved_media(
    kind: ApprovedKind,
    *,
    explicit_dir: str | Path | None = None,
    search_from: str | Path | None = None,
    media_filter: MediaFilter = "all",
) -> list[Path]:
    """Deterministic valid media files in the approved dir.

    Hidden files, ``.tmp`` leftovers and zero-byte files are
    ignored. Missing directories return ``[]``.
    """
    directory = resolve_approved_dir(
        kind,
        explicit_dir=explicit_dir,
        search_from=search_from,
    )
    if not directory.is_dir():
        return []
    extensions = _EXTENSIONS_BY_FILTER[media_filter]
    found: list[Path] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith(".") or path.name.endswith(".tmp"):
            continue
        if path.suffix.lower() not in extensions:
            continue
        try:
            if path.stat().st_size <= 0:
                continue
        except OSError:
            continue
        found.append(path)
    return found
