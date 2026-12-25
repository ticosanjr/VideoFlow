"""Isolated OS font discovery and copying."""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from .ffmpeg import CoreMediaError

_DEFAULT_FONT_NAMES = (
    "arial.ttf",
    "segoeui.ttf",
    "DejaVuSans.ttf",
    "LiberationSans-Regular.ttf",
)


def _font_dirs() -> list[Path]:
    home = Path.home()
    if sys.platform == "win32":
        roots: list[Path] = []
        windir = os.environ.get("WINDIR", "").strip()
        if windir:
            roots.append(Path(windir) / "Fonts")
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            roots.append(Path(local_app_data) / "Microsoft/Windows/Fonts")
    elif sys.platform == "darwin":
        roots = [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            home / "Library/Fonts",
        ]
    else:
        roots = [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            home / ".fonts",
            home / ".local/share/fonts",
        ]
    return [root for root in roots if str(root)]


@lru_cache(maxsize=1)
def _discover_font_files() -> dict[str, Path]:
    """Map casefolded .ttf filenames to paths (scanned once)."""
    available: dict[str, Path] = {}
    for root in _font_dirs():
        if not root.is_dir():
            continue
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                entries = sorted(os.scandir(current), key=lambda entry: entry.name)
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.name.casefold().endswith(".ttf"):
                    available.setdefault(entry.name.casefold(), Path(entry.path))
    return available


def prepare_isolated_fonts_dir(
    work_dir: Path,
    font_names: Sequence[str] = _DEFAULT_FONT_NAMES,
) -> Path:
    target_dir = Path(work_dir) / "fonts"
    target_dir.mkdir(parents=True, exist_ok=True)
    available = _discover_font_files()
    copied = 0
    seen: set[str] = set()
    for name in font_names:
        if copied >= 3:
            break
        key = name.casefold()
        if key in seen:
            continue
        source = available.get(key)
        if source is None:
            continue
        seen.add(key)
        destination = target_dir / source.name
        if not destination.exists():
            shutil.copy2(source, destination)
        copied += 1
    if copied == 0:
        raise CoreMediaError(
            "no usable .ttf font found on this system",
            code="font_not_found",
        )
    return target_dir
