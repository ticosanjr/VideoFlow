"""Fail-closed workspace disk hygiene for VideoFlow Studio.

Default mode is a dry-run that reports disk usage and reclaimable bytes per
area. Only ``--apply`` deletes anything, and deletions are restricted to
cache/pool pruning via ``vf_core.video_cache`` plus explicit temporary and
optional showcase output directories.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import time
from pathlib import Path
from typing import Any

from vf_core.video_cache import prune_media_pool, prune_video_cache

_MB = 1024 * 1024
_DEFAULT_MAX_AGE_DAYS = 30.0
_DEFAULT_MAX_GB = 10.0
_PROTECTED_DATA_DIRS = frozenset({"media", "sfx", "music", "images"})
_PROTECTED_TOP_DIRS = frozenset({"legado", "packages", ".git"})
_SCAN_PRUNED_DIR_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "legado",
        "packages",
        "releases",
        "_vf_cache",
        "node_modules",
    }
)


def workspace_root() -> Path:
    override = os.environ.get("VF_WORKSPACE_ROOT", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parents[1]


def _pool_root() -> Path:
    override = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".vf-studio" / "pool"


def _dir_size_bytes(root: Path) -> int:
    if not root.exists():
        return 0
    if root.is_symlink():
        return 0
    if root.is_file():
        try:
            return int(root.stat().st_size)
        except OSError:
            return 0
    total = 0
    try:
        entries = list(root.rglob("*"))
    except OSError:
        return 0
    for entry in entries:
        try:
            if entry.is_symlink() or not entry.is_file():
                continue
            total += int(entry.stat().st_size)
        except OSError:
            continue
    return total


def _count_files(root: Path) -> int:
    if not root.exists() or root.is_symlink():
        return 0
    if root.is_file():
        return 1
    try:
        return sum(
            1
            for entry in root.rglob("*")
            if entry.is_file() and not entry.is_symlink()
        )
    except OSError:
        return 0


def is_protected_path(path: Path, workspace: Path) -> bool:
    """True for paths that must never be deleted by workspace cleanup."""
    candidate = Path(path).expanduser()
    try:
        resolved = candidate.resolve(strict=False)
        workspace_resolved = Path(workspace).expanduser().resolve()
    except OSError:
        resolved = candidate
        workspace_resolved = Path(workspace).expanduser()
    name = resolved.name.casefold()
    if (
        name == ".env"
        or name.endswith(".env")
        or name.endswith(".db")
        or name.endswith(".kdenlive")
        or name.endswith(".kdenlive.ass")
    ):
        return True
    try:
        relative = resolved.relative_to(workspace_resolved)
    except ValueError:
        relative = None
    if relative is not None and relative.parts:
        parts = [part.casefold() for part in relative.parts]
        if parts[0] in _PROTECTED_TOP_DIRS:
            return True
        if ".git" in parts:
            return True
        if parts[0] == "data":
            if len(parts) >= 2 and parts[1] in _PROTECTED_DATA_DIRS:
                return True
            if len(parts) == 2 and parts[1].endswith(".db"):
                return True
        if ".env" in parts:
            return True
    try:
        hidden_root = (Path.home() / ".vf-studio").resolve()
        hidden_rel = resolved.relative_to(hidden_root)
    except (OSError, ValueError):
        hidden_rel = None
    if hidden_rel is not None and hidden_rel.parts:
        first = hidden_rel.parts[0].casefold()
        if first in {"approved"} or first == ".env" or first.endswith(".env"):
            return True
    return False


def _is_kdenlive_path(path: Path) -> bool:
    name = path.name.casefold()
    return name.endswith(".kdenlive") or name.endswith(".kdenlive.ass")


def _tree_contains_protected(
    root: Path,
    workspace: Path,
    *,
    include_kdenlive: bool = True,
) -> bool:
    def protected(entry: Path) -> bool:
        if not include_kdenlive and _is_kdenlive_path(entry):
            return False
        return is_protected_path(entry, workspace)

    if not root.is_dir() or root.is_symlink():
        return bool(protected(root))
    for entry in [root, *root.rglob("*")]:
        if entry.is_symlink() or protected(entry):
            return True
    return False


def _path_within(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except (OSError, ValueError):
        return False


def _contains_final_kdenlive(root: Path) -> bool:
    if not root.is_dir() or root.is_symlink():
        return False
    try:
        entries = list(root.rglob("*"))
    except OSError:
        return False
    for entry in entries:
        if entry.is_symlink():
            continue
        if entry.name.casefold().endswith(".kdenlive"):
            return True
    return False


def _is_completed_progress_file(path: Path) -> bool:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        return False
    if not isinstance(payload, dict):
        return False
    status = str(payload.get("status") or "").strip().casefold()
    if status in {"done", "ok", "completed"}:
        return True
    percent = payload.get("percent")
    if isinstance(percent, bool) or not isinstance(percent, (int, float)):
        return False
    return float(percent) >= 100.0


def _collect_decup_and_progress_targets(
    base: Path,
) -> tuple[list[Path], list[Path]]:
    decup_targets: list[Path] = []
    progress_targets: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        current = Path(dirpath)
        if current != base and (
            current.is_symlink() or is_protected_path(current, base)
        ):
            dirnames[:] = []
            continue
        kept_dirs: list[str] = []
        for name in sorted(dirnames):
            child = current / name
            folded = name.casefold()
            if child.is_symlink() or is_protected_path(child, base):
                continue
            if folded in _SCAN_PRUNED_DIR_NAMES:
                continue
            if folded == "_decup_cache":
                if (
                    not _tree_contains_protected(child, base)
                    and not _contains_final_kdenlive(child)
                ):
                    decup_targets.append(child)
                continue
            kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for name in sorted(filenames):
            folded = name.casefold()
            if not (folded.startswith("progress") and folded.endswith(".json")):
                continue
            path = current / name
            if path.is_symlink() or is_protected_path(path, base):
                continue
            if _is_completed_progress_file(path):
                progress_targets.append(path)
    return decup_targets, progress_targets


def _collect_showcase_removable_targets(
    showcase: Path,
    workspace: Path,
) -> list[Path]:
    targets: list[Path] = []
    if not showcase.is_dir() or showcase.is_symlink():
        return targets
    for dirpath, _dirnames, filenames in os.walk(
        showcase,
        followlinks=False,
    ):
        parent = Path(dirpath)
        for name in sorted(filenames):
            path = parent / name
            if path.is_symlink() or is_protected_path(path, workspace):
                continue
            lowered = name.casefold()
            if lowered.endswith(".kdenlive") or lowered.endswith(
                ".kdenlive.ass"
            ):
                continue
            targets.append(path)
    return targets


def _prune_empty_dirs(root: Path) -> None:
    if not root.is_dir() or root.is_symlink():
        return
    for dirpath, _dirnames, _filenames in os.walk(
        root,
        topdown=False,
        followlinks=False,
    ):
        current = Path(dirpath)
        if current.is_symlink():
            continue
        try:
            if not any(current.iterdir()):
                current.rmdir()
        except OSError:
            continue


def _collect_data_tmp_targets(
    data_tmp: Path,
    workspace: Path,
    *,
    max_age_days: float,
    now: float | None = None,
) -> list[Path]:
    if not data_tmp.is_dir() or data_tmp.is_symlink():
        return []
    current = time.time() if now is None else float(now)
    cutoff = current - max(0.0, float(max_age_days)) * 86400.0
    targets: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(data_tmp, followlinks=False):
        parent = Path(dirpath)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if not (parent / name).is_symlink()
            and not is_protected_path(parent / name, workspace)
        )
        for name in sorted(filenames):
            path = parent / name
            if path.is_symlink() or is_protected_path(path, workspace):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            lowered = name.casefold()
            is_temporary = lowered.endswith((".tmp", ".part"))
            is_stale = stat.st_mtime < cutoff
            if is_temporary or is_stale:
                targets.append(path)
    return targets


def _entry_size_bytes(path: Path) -> int:
    if path.is_dir() and not path.is_symlink():
        return _dir_size_bytes(path)
    try:
        return int(path.stat().st_size)
    except OSError:
        return 0


def _safe_removable_entry(path: Path, workspace: Path) -> bool:
    if path.is_symlink() or is_protected_path(path, workspace):
        return False
    if path.is_dir():
        if _tree_contains_protected(path, workspace):
            return False
        if _contains_final_kdenlive(path):
            return False
    return True


def _collect_loose_cache_tmp(root: Path, workspace: Path) -> list[Path]:
    if not root.is_dir() or root.is_symlink():
        return []
    targets: list[Path] = []
    try:
        children = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    for child in children:
        if child.is_symlink() or not child.is_file():
            continue
        if not child.name.casefold().endswith((".tmp", ".part")):
            continue
        if is_protected_path(child, workspace):
            continue
        targets.append(child)
    return targets


def _collect_orphan_tmp_targets(
    workspace: Path,
    *,
    include_showcase: bool,
) -> list[Path]:
    """Collect orphan ``*.tmp``/``*.part`` files outside protected areas."""
    if not workspace.is_dir() or workspace.is_symlink():
        return []
    skipped_dirs = frozenset(
        {
            ".git",
            ".venv",
            "__pycache__",
            ".pytest_cache",
            ".ruff_cache",
            ".mypy_cache",
            "legado",
            "packages",
            "releases",
            "node_modules",
            "_vf_cache",
            "_cache",
            "data",
        }
    )
    targets: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(
        workspace,
        followlinks=False,
    ):
        parent = Path(dirpath)
        kept_dirs: list[str] = []
        for name in sorted(dirnames):
            child = parent / name
            folded = name.casefold()
            if child.is_symlink() or is_protected_path(child, workspace):
                continue
            if folded in skipped_dirs:
                continue
            if folded == "showcase_out" or _path_within(
                child,
                workspace / "TesteRapido" / "showcase_out",
            ):
                continue
            kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for name in sorted(filenames):
            if not name.casefold().endswith((".tmp", ".part")):
                continue
            path = parent / name
            if path.is_symlink() or is_protected_path(path, workspace):
                continue
            targets.append(path)
    return targets


def _prune_prepared_media(
    root: Path,
    workspace: Path,
    *,
    max_age_days: float,
    max_cache_gb: float,
    apply: bool,
    now: float | None = None,
) -> dict[str, Any]:
    """Safely prune old/oversized files under ``_cache/prepared_media``."""
    result: dict[str, Any] = {
        "eligible": [],
        "removed": [],
        "kept": [],
        "would_free_bytes": 0,
        "removed_count": 0,
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }
    if not root.is_dir() or root.is_symlink():
        return result
    current = time.time() if now is None else float(now)
    max_age_sec = float(max_age_days) * 86400.0
    max_total_bytes = int(float(max_cache_gb) * (1024**3))
    entries: list[tuple[Path, int, float, bool]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        parent = Path(dirpath)
        kept_dirs: list[str] = []
        for name in sorted(dirnames):
            child = parent / name
            if child.is_symlink() or is_protected_path(child, workspace):
                continue
            if _contains_final_kdenlive(child):
                continue
            kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for name in sorted(filenames):
            path = parent / name
            if path.is_symlink() or is_protected_path(path, workspace):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            is_temporary = name.casefold().endswith((".tmp", ".part"))
            entries.append(
                (
                    path,
                    int(stat.st_size),
                    float(stat.st_mtime),
                    is_temporary,
                )
            )
    removed: list[Path] = []
    survivors: list[tuple[Path, int, float]] = []
    planned_bytes = 0
    for path, size, mtime, is_temporary in entries:
        if is_temporary or current - mtime > max_age_sec:
            removed.append(path)
            planned_bytes += size
        else:
            survivors.append((path, size, mtime))
    survivors.sort(
        key=lambda item: (
            item[2],
            item[0].relative_to(root).as_posix(),
        )
    )
    total_survivors = sum(size for _path, size, _mtime in survivors)
    kept: list[str] = []
    for path, size, _mtime in survivors:
        if total_survivors > max_total_bytes:
            removed.append(path)
            planned_bytes += size
            total_survivors -= size
        else:
            kept.append(path.relative_to(root).as_posix())
    removed_labels = [
        path.relative_to(root).as_posix() for path in removed
    ]
    result["eligible"] = [str(path) for path in removed]
    result["removed"] = removed_labels
    result["kept"] = kept
    result["would_free_bytes"] = int(planned_bytes)
    result["remaining_bytes"] = int(total_survivors)
    if not apply:
        return result
    removed_count = 0
    freed_bytes = 0
    for path in removed:
        if path.is_symlink() or is_protected_path(path, workspace):
            continue
        try:
            size = int(path.stat().st_size)
            path.unlink()
        except OSError:
            continue
        removed_count += 1
        freed_bytes += size
    for dirpath, _dirnames, _filenames in os.walk(
        root,
        topdown=False,
        followlinks=False,
    ):
        current_dir = Path(dirpath)
        if current_dir == root or current_dir.is_symlink():
            continue
        if is_protected_path(current_dir, workspace):
            continue
        try:
            if not any(current_dir.iterdir()):
                current_dir.rmdir()
        except OSError:
            continue
    result["removed_count"] = int(removed_count)
    result["freed_bytes"] = int(freed_bytes)
    return result


def _mb(value: int | float) -> float:
    return round(float(value) / _MB, 2)


def clean_workspace(
    *,
    workspace: Path | None = None,
    pool_root: Path | None = None,
    apply: bool = False,
    max_age_days: float = _DEFAULT_MAX_AGE_DAYS,
    max_gb: float = _DEFAULT_MAX_GB,
    max_cache_gb: float | None = None,
    include_showcase: bool = False,
) -> dict[str, Any]:
    """Inspect and optionally clean the allowlisted cache/temp areas."""
    age_days = float(max_age_days)
    cache_gb = float(max_gb if max_cache_gb is None else max_cache_gb)
    if not math.isfinite(age_days) or age_days < 0.0:
        raise ValueError("invalid_max_age_days")
    if not math.isfinite(cache_gb) or cache_gb <= 0.0:
        raise ValueError("invalid_max_cache_gb")
    base = Path(workspace).expanduser().resolve() if workspace is not None else workspace_root()
    pool = Path(pool_root).expanduser() if pool_root is not None else _pool_root()
    vf_cache = base / "_vf_cache"
    prepared_media = base / "_cache" / "prepared_media"
    data_tmp = base / "data" / "tmp"
    showcase = base / "TesteRapido" / "showcase_out"

    showcase_eligible = bool(
        include_showcase
        and showcase.exists()
        and not showcase.is_symlink()
        and not _tree_contains_protected(
            showcase,
            base,
            include_kdenlive=False,
        )
    )
    showcase_targets = (
        _collect_showcase_removable_targets(showcase, base)
        if showcase_eligible
        else []
    )
    decup_targets, progress_targets = _collect_decup_and_progress_targets(base)
    if showcase_eligible:
        decup_targets = [
            path
            for path in decup_targets
            if not _path_within(path, showcase)
        ]
        progress_targets = [
            path
            for path in progress_targets
            if not _path_within(path, showcase)
        ]

    def _file_size(path: Path) -> int:
        try:
            return int(path.stat().st_size)
        except OSError:
            return 0

    usage_bytes = {
        "vf_cache": _dir_size_bytes(vf_cache),
        "prepared_media": _dir_size_bytes(prepared_media),
        "media_pool": _dir_size_bytes(pool),
        "data_tmp": _dir_size_bytes(data_tmp),
        "showcase_out": _dir_size_bytes(showcase),
        "decup_cache": sum(
            _dir_size_bytes(path) for path in decup_targets
        ),
        "progress_json": sum(_file_size(path) for path in progress_targets),
    }

    vf_plan = prune_video_cache(
        vf_cache,
        max_age_days=age_days,
        max_total_gb=cache_gb,
        dry_run=True,
    )
    vf_result = dict(vf_plan)
    planned_vf_removed = [
        str(name)
        for name in (vf_plan.get("removed") or [])
    ]
    safe_vf_removed: list[str] = []
    skipped_vf: list[str] = []
    skipped_vf_bytes = 0
    for name in planned_vf_removed:
        child = vf_cache / name
        if _safe_removable_entry(child, base):
            safe_vf_removed.append(name)
        else:
            skipped_vf.append(name)
            skipped_vf_bytes += _entry_size_bytes(child)
    vf_planned_freed = sum(
        _entry_size_bytes(vf_cache / name) for name in safe_vf_removed
    )
    if apply:
        actual_vf_removed: list[str] = []
        actual_vf_freed = 0
        for name in safe_vf_removed:
            child = vf_cache / name
            if not _safe_removable_entry(child, base):
                skipped_vf.append(name)
                skipped_vf_bytes += _entry_size_bytes(child)
                continue
            size = _entry_size_bytes(child)
            try:
                shutil.rmtree(child)
            except OSError:
                continue
            actual_vf_removed.append(name)
            actual_vf_freed += size
        vf_result["removed"] = actual_vf_removed
        vf_result["freed_bytes"] = int(actual_vf_freed)
        vf_result["remaining_bytes"] = int(
            int(vf_plan.get("remaining_bytes") or 0)
            + skipped_vf_bytes
        )
    else:
        vf_result["removed"] = safe_vf_removed
        vf_result["freed_bytes"] = int(vf_planned_freed)
        vf_result["remaining_bytes"] = int(
            int(vf_plan.get("remaining_bytes") or 0)
            + skipped_vf_bytes
        )
    vf_result["kept"] = list(vf_plan.get("kept") or []) + skipped_vf

    pool_plan = prune_media_pool(
        pool,
        max_age_days=age_days,
        max_total_gb=cache_gb,
        dry_run=True,
    )
    pool_result = dict(pool_plan)
    safe_pool_removed: list[str] = []
    skipped_pool: list[str] = []
    skipped_pool_bytes = 0
    for label in pool_plan.get("removed") or []:
        candidate = pool / str(label)
        if _safe_removable_entry(candidate, base):
            safe_pool_removed.append(str(label))
        else:
            skipped_pool.append(str(label))
            skipped_pool_bytes += _entry_size_bytes(candidate)
    pool_planned_freed = sum(
        _entry_size_bytes(pool / label) for label in safe_pool_removed
    )
    if apply:
        actual_pool_removed: list[str] = []
        actual_pool_freed = 0
        for label in safe_pool_removed:
            candidate = pool / label
            if not _safe_removable_entry(candidate, base):
                skipped_pool.append(label)
                skipped_pool_bytes += _entry_size_bytes(candidate)
                continue
            size = _entry_size_bytes(candidate)
            try:
                candidate.unlink()
            except OSError:
                continue
            actual_pool_removed.append(label)
            actual_pool_freed += size
        pool_result["removed"] = actual_pool_removed
        pool_result["freed_bytes"] = int(actual_pool_freed)
        pool_result["remaining_bytes"] = int(
            int(pool_plan.get("remaining_bytes") or 0)
            + skipped_pool_bytes
        )
    else:
        pool_result["removed"] = safe_pool_removed
        pool_result["freed_bytes"] = int(pool_planned_freed)
        pool_result["remaining_bytes"] = int(
            int(pool_plan.get("remaining_bytes") or 0)
            + skipped_pool_bytes
        )
    pool_result["kept"] = list(pool_plan.get("kept") or []) + skipped_pool

    prepared_result = _prune_prepared_media(
        prepared_media,
        base,
        max_age_days=age_days,
        max_cache_gb=cache_gb,
        apply=apply,
    )

    tmp_targets = _collect_data_tmp_targets(
        data_tmp,
        base,
        max_age_days=age_days,
    )
    loose_cache_tmp = _collect_loose_cache_tmp(vf_cache, base)
    orphan_tmp_targets = _collect_orphan_tmp_targets(
        base,
        include_showcase=include_showcase,
    )
    seen_tmp = {path for path in tmp_targets}
    for path in (*loose_cache_tmp, *orphan_tmp_targets):
        if path in seen_tmp:
            continue
        seen_tmp.add(path)
        tmp_targets.append(path)
    if decup_targets:
        tmp_targets = [
            path
            for path in tmp_targets
            if not any(_path_within(path, root) for root in decup_targets)
        ]
    if prepared_result.get("eligible"):
        prepared_removed_dirs = [
            Path(path)
            for path in prepared_result["eligible"]
        ]
        tmp_targets = [
            path
            for path in tmp_targets
            if not any(
                _path_within(path, root) and root.is_dir()
                for root in prepared_removed_dirs
            )
        ]
    tmp_targets_set = set(tmp_targets)
    progress_targets = [
        path for path in progress_targets if path not in tmp_targets_set
    ]
    tmp_planned_bytes = sum(_file_size(path) for path in tmp_targets)
    tmp_removed_count = 0
    tmp_freed_bytes = 0
    if apply:
        for path in tmp_targets:
            if is_protected_path(path, base):
                continue
            try:
                size = int(path.stat().st_size)
                path.unlink()
            except OSError:
                continue
            tmp_removed_count += 1
            tmp_freed_bytes += size

    decup_planned_files = sum(
        _count_files(path) for path in decup_targets
    )
    decup_planned_bytes = sum(
        _dir_size_bytes(path) for path in decup_targets
    )
    decup_removed_count = 0
    decup_freed_bytes = 0
    if apply:
        for directory in decup_targets:
            if is_protected_path(directory, base):
                continue
            if _contains_final_kdenlive(directory):
                continue
            size = _dir_size_bytes(directory)
            files = _count_files(directory)
            try:
                shutil.rmtree(directory)
            except OSError:
                continue
            decup_removed_count += files or 1
            decup_freed_bytes += size

    progress_planned_bytes = sum(
        _file_size(path) for path in progress_targets
    )
    progress_removed_count = 0
    progress_freed_bytes = 0
    if apply:
        for path in progress_targets:
            if is_protected_path(path, base):
                continue
            try:
                size = int(path.stat().st_size)
                path.unlink()
            except OSError:
                continue
            progress_removed_count += 1
            progress_freed_bytes += size

    showcase_planned_bytes = sum(
        _file_size(path) for path in showcase_targets
    )
    showcase_planned_files = len(showcase_targets)
    showcase_removed_count = 0
    showcase_freed_bytes = 0
    if apply and showcase_eligible:
        for path in showcase_targets:
            if is_protected_path(path, base):
                continue
            try:
                size = int(path.stat().st_size)
                path.unlink()
            except OSError:
                continue
            showcase_removed_count += 1
            showcase_freed_bytes += size
        _prune_empty_dirs(showcase)
        if not showcase.exists() and showcase_removed_count == 0:
            showcase_removed_count = 1

    planned_free_bytes = (
        int(vf_result.get("freed_bytes") or 0)
        + int(pool_result.get("freed_bytes") or 0)
        + int(prepared_result.get("would_free_bytes") or 0)
        + tmp_planned_bytes
        + decup_planned_bytes
        + progress_planned_bytes
        + showcase_planned_bytes
    )
    planned_count = (
        len(vf_result.get("removed") or [])
        + len(pool_result.get("removed") or [])
        + len(prepared_result.get("removed") or [])
        + len(tmp_targets)
        + decup_planned_files
        + len(progress_targets)
        + showcase_planned_files
    )
    if apply:
        freed_bytes = (
            int(vf_result.get("freed_bytes") or 0)
            + int(pool_result.get("freed_bytes") or 0)
            + int(prepared_result.get("freed_bytes") or 0)
            + tmp_freed_bytes
            + decup_freed_bytes
            + progress_freed_bytes
            + showcase_freed_bytes
        )
        removed_count = (
            len(vf_result.get("removed") or [])
            + len(pool_result.get("removed") or [])
            + int(prepared_result.get("removed_count") or 0)
            + tmp_removed_count
            + decup_removed_count
            + progress_removed_count
            + showcase_removed_count
        )
    else:
        freed_bytes = 0
        removed_count = 0
    payload: dict[str, Any] = {
        "ok": True,
        "dry_run": not bool(apply),
        "workspace_root": str(base),
        "pool_root": str(pool),
        "max_age_days": age_days,
        "max_gb": cache_gb,
        "max_cache_gb": cache_gb,
        "include_showcase": bool(include_showcase),
        "usage_mb_by_area": {
            area: _mb(size) for area, size in usage_bytes.items()
        },
        "usage_bytes_by_area": usage_bytes,
        "would_free_mb": _mb(planned_free_bytes),
        "freed_mb": _mb(freed_bytes),
        "would_remove_count": int(planned_count),
        "removed_count": int(removed_count),
        "areas": {
            "vf_cache": vf_result,
            "media_pool": pool_result,
            "prepared_media": prepared_result,
            "data_tmp": {
                "eligible": [str(path) for path in tmp_targets],
                "would_free_bytes": int(tmp_planned_bytes),
                "removed_count": int(tmp_removed_count),
                "freed_bytes": int(tmp_freed_bytes),
            },
            "decup_cache": {
                "eligible": [str(path) for path in decup_targets],
                "would_free_bytes": int(decup_planned_bytes),
                "removed_count": int(decup_removed_count),
                "freed_bytes": int(decup_freed_bytes),
            },
            "progress_json": {
                "eligible": [str(path) for path in progress_targets],
                "would_free_bytes": int(progress_planned_bytes),
                "removed_count": int(progress_removed_count),
                "freed_bytes": int(progress_freed_bytes),
            },
            "showcase_out": {
                "eligible": bool(showcase_eligible),
                "would_free_bytes": int(showcase_planned_bytes),
                "removed_count": int(showcase_removed_count),
                "freed_bytes": int(showcase_freed_bytes),
            },
        },
    }
    if not apply:
        payload["hint"] = (
            "Dry-run: nenhum arquivo foi removido. Use --apply para remover "
            "os itens elegíveis."
        )
    return payload


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clean_workspace",
        description=(
            "Higiene segura de caches/temporários do VideoFlow "
            "(dry-run por padrão)."
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--apply",
        action="store_true",
        help="remove os itens elegíveis (default: apenas dry-run)",
    )
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="força dry-run sem remover nada (default)",
    )
    parser.add_argument(
        "--max-age-days",
        type=float,
        default=_DEFAULT_MAX_AGE_DAYS,
        help="idade máxima em dias para caches (>= 0, finito)",
    )
    parser.add_argument(
        "--max-cache-gb",
        "--max-gb",
        dest="max_cache_gb",
        type=float,
        default=_DEFAULT_MAX_GB,
        help="tamanho máximo de cache em GB (> 0, finito)",
    )
    parser.add_argument(
        "--include-showcase",
        action="store_true",
        help="inclui TesteRapido/showcase_out na limpeza",
    )
    parser.add_argument("--workspace-root", default="")
    parser.add_argument("--pool-dir", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    apply = bool(args.apply and not args.dry_run)
    try:
        payload = clean_workspace(
            workspace=(
                Path(args.workspace_root).expanduser()
                if str(args.workspace_root or "").strip()
                else None
            ),
            pool_root=(
                Path(args.pool_dir).expanduser()
                if str(args.pool_dir or "").strip()
                else None
            ),
            apply=apply,
            max_age_days=float(args.max_age_days),
            max_cache_gb=float(args.max_cache_gb),
            include_showcase=bool(args.include_showcase),
        )
    except (OSError, ValueError) as exc:
        payload = {
            "ok": False,
            "error_code": str(getattr(exc, "code", "") or type(exc).__name__),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
