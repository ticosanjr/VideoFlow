"""Browser discovery for local HTML review pages."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def find_windows_browser() -> Path | None:
    candidates: list[Path] = []
    if sys.platform == "win32":
        roots = [
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")),
            Path(
                os.environ.get(
                    "PROGRAMFILES(X86)",
                    "C:/Program Files (x86)",
                )
            ),
            Path(os.environ.get("LOCALAPPDATA", "")),
        ]
        relative = (
            "Microsoft/Edge/Application/msedge.exe",
            "Google/Chrome/Application/chrome.exe",
        )
        for root in roots:
            for item in relative:
                candidates.append(root / item)
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None
