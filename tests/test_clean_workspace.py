"""Fase 4 tests: safe workspace cleanup dry-run/apply and protected paths."""

from __future__ import annotations

import importlib.util
import json
import os
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


clean = _load_module("vf_clean_workspace_phase4", ROOT / "tools" / "clean_workspace.py")


def _write_file(path: Path, size: int, *, age_days: float = 0.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * int(size))
    if age_days > 0:
        old = time.time() - float(age_days) * 86400.0
        os.utime(path, (old, old))
    return path


def _make_workspace(tmp_path: Path) -> dict[str, Any]:
    home = tmp_path / "home"
    home.mkdir()
    pool = home / ".vf-studio" / "pool"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    mb = 1024 * 1024

    cache_entry = workspace / "_vf_cache" / "video_old"
    _write_file(cache_entry / "cache_index.json", 2)
    _write_file(cache_entry / "payload.bin", 2 * mb)
    old = time.time() - 60 * 86400.0
    os.utime(cache_entry, (old, old))

    _write_file(pool / "broll" / "old.mp4", 2 * mb, age_days=60)
    fresh_pool = _write_file(pool / "audio" / "fresh.wav", 1 * mb)
    hidden_env = _write_file(home / ".vf-studio" / ".env", 128)
    approved = _write_file(
        home / ".vf-studio" / "approved" / "broll" / "keep.mp4",
        256,
    )

    data_tmp = workspace / "data" / "tmp"
    tmp_fresh = _write_file(data_tmp / "fresh.tmp", 1 * mb)
    tmp_stale = _write_file(data_tmp / "stale.log", 2 * mb, age_days=60)
    tmp_keep = _write_file(data_tmp / "fresh.log", 3 * mb)
    tmp_env = _write_file(data_tmp / ".env", 16)
    tmp_db = _write_file(data_tmp / "vault.db", 16)

    protected = {
        "legado": _write_file(
            workspace / "Legado" / "legacy_file.txt",
            512,
        ),
        "package": _write_file(
            workspace / "packages" / "vf-cut" / "keep.py",
            512,
        ),
        "vault_db": _write_file(workspace / "data" / "vault.db", 512),
        "media": _write_file(
            workspace / "data" / "media" / "keep.mp4",
            512,
        ),
        "sfx": _write_file(workspace / "data" / "sfx" / "keep.wav", 512),
        "music": _write_file(workspace / "data" / "music" / "keep.mp3", 512),
        "images": _write_file(
            workspace / "data" / "images" / "keep.png",
            512,
        ),
        "env": _write_file(workspace / ".env", 128),
    }
    showcase_file = _write_file(
        workspace / "TesteRapido" / "showcase_out" / "result.bin",
        4 * mb,
    )
    return {
        "home": home,
        "pool": pool,
        "workspace": workspace,
        "cache_entry": cache_entry,
        "fresh_pool": fresh_pool,
        "hidden_env": hidden_env,
        "approved": approved,
        "tmp_fresh": tmp_fresh,
        "tmp_stale": tmp_stale,
        "tmp_keep": tmp_keep,
        "tmp_env": tmp_env,
        "tmp_db": tmp_db,
        "protected": protected,
        "showcase_file": showcase_file,
        "showcase_dir": workspace / "TesteRapido" / "showcase_out",
    }


def _cli(
    capsys: pytest.CaptureFixture[str],
    args: list[str],
) -> tuple[int, dict[str, Any]]:
    rc = clean.main(args)
    return rc, json.loads(capsys.readouterr().out)


def test_clean_workspace_dry_run_reports_usage_without_deleting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("VF_STUDIO_MEDIA_POOL_DIR", raising=False)
    fixture = _make_workspace(tmp_path)
    workspace = fixture["workspace"]
    pool = fixture["pool"]
    rc, payload = _cli(
        capsys,
        [
            "--workspace-root",
            str(workspace),
            "--pool-dir",
            str(pool),
            "--max-age-days",
            "30",
            "--max-gb",
            "10",
        ],
    )
    assert rc == 0
    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert payload["freed_mb"] == 0.0
    assert payload["removed_count"] == 0
    assert payload["would_remove_count"] > 0
    assert "--apply" in payload["hint"]
    usage = payload["usage_mb_by_area"]
    assert usage["vf_cache"] == pytest.approx(2.0, abs=0.01)
    assert usage["media_pool"] == pytest.approx(3.0, abs=0.01)
    assert usage["data_tmp"] == pytest.approx(6.0, abs=0.01)
    assert usage["showcase_out"] == pytest.approx(4.0, abs=0.01)
    assert payload["would_free_mb"] == pytest.approx(7.0, abs=0.01)

    assert fixture["cache_entry"].is_dir()
    assert (fixture["pool"] / "broll" / "old.mp4").is_file()
    assert fixture["tmp_fresh"].is_file()
    assert fixture["tmp_stale"].is_file()
    assert fixture["showcase_dir"].is_dir()
    for path in fixture["protected"].values():
        assert path.is_file()


def test_clean_workspace_apply_removes_only_eligible_and_preserves_protected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("VF_STUDIO_MEDIA_POOL_DIR", raising=False)
    fixture = _make_workspace(tmp_path)
    workspace = fixture["workspace"]
    pool = fixture["pool"]
    rc, payload = _cli(
        capsys,
        [
            "--apply",
            "--include-showcase",
            "--workspace-root",
            str(workspace),
            "--pool-dir",
            str(pool),
            "--max-age-days",
            "30",
            "--max-gb",
            "10",
        ],
    )
    assert rc == 0
    assert payload["ok"] is True
    assert payload["dry_run"] is False
    assert payload["freed_mb"] == pytest.approx(11.0, abs=0.01)
    assert payload["removed_count"] > 0

    assert not fixture["cache_entry"].exists()
    assert not (pool / "broll" / "old.mp4").exists()
    assert fixture["fresh_pool"].is_file()
    assert not fixture["tmp_fresh"].exists()
    assert not fixture["tmp_stale"].exists()
    assert fixture["tmp_keep"].is_file()
    assert not fixture["showcase_dir"].exists()
    assert fixture["tmp_env"].is_file()
    assert fixture["tmp_db"].is_file()
    assert fixture["hidden_env"].is_file()
    assert fixture["approved"].is_file()
    for path in fixture["protected"].values():
        assert path.is_file(), path


def test_clean_workspace_function_defaults_to_dry_run(tmp_path: Path) -> None:
    fixture = _make_workspace(tmp_path)
    payload = clean.clean_workspace(
        workspace=fixture["workspace"],
        pool_root=fixture["pool"],
    )
    assert payload["dry_run"] is True
    assert payload["freed_mb"] == 0.0
    assert fixture["cache_entry"].is_dir()
    assert fixture["showcase_dir"].is_dir()
    assert clean.is_protected_path(
        fixture["workspace"] / "data" / "vault.db",
        fixture["workspace"],
    )
    assert clean.is_protected_path(
        fixture["workspace"] / "Legado" / "x.txt",
        fixture["workspace"],
    )
    assert not clean.is_protected_path(
        fixture["workspace"] / "data" / "tmp" / "safe.tmp",
        fixture["workspace"],
    )


def test_clean_workspace_removes_decup_cache_and_completed_progress(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    showcase = workspace / "TesteRapido" / "showcase_out"
    cache_root = showcase / "_decup_cache"
    cache_dir = cache_root / "slot"
    _write_file(cache_dir / "cache.bin", 1024 * 1024)
    other_cache_root = workspace / "other_job" / "_decup_cache"
    other_cache = other_cache_root / "slot"
    _write_file(other_cache / "cache.bin", 512 * 1024)
    final_kdenlive = showcase / "vf_cut" / "final.kdenlive"
    final_kdenlive.parent.mkdir(parents=True, exist_ok=True)
    final_kdenlive.write_text("<mlt/>\n", encoding="utf-8")
    final_ass = final_kdenlive.with_name(f"{final_kdenlive.name}.ass")
    final_ass.write_text("[Events]\n", encoding="utf-8")
    state_dir = showcase / "vf_cut" / "_dados" / "state"
    progress_done = _write_file(
        state_dir / "progress_render.json",
        64,
    )
    progress_done.write_text(
        json.dumps({"status": "running", "percent": 100}),
        encoding="utf-8",
    )
    progress_error = _write_file(
        state_dir / "progress_error.json",
        64,
    )
    progress_error.write_text(
        json.dumps({"status": "error", "percent": 25}),
        encoding="utf-8",
    )
    progress_running = _write_file(
        state_dir / "progress_running.json",
        64,
    )
    progress_running.write_text(
        json.dumps({"status": "running", "percent": 25}),
        encoding="utf-8",
    )
    extra_file = _write_file(showcase / "extra.bin", 128 * 1024)
    legado_cache = workspace / "Legado" / "_decup_cache" / "keep.bin"
    _write_file(legado_cache, 1024)
    legado_progress = workspace / "Legado" / "progress_done.json"
    _write_file(legado_progress, 64)
    legado_progress.write_text(
        json.dumps({"status": "done", "percent": 100}),
        encoding="utf-8",
    )
    git_cache = workspace / ".git" / "_decup_cache" / "keep.bin"
    _write_file(git_cache, 1024)

    dry = clean.clean_workspace(workspace=workspace, pool_root=tmp_path / "pool")
    assert dry["dry_run"] is True
    assert cache_dir.is_dir()
    assert other_cache.is_dir()
    assert str(cache_root) in dry["areas"]["decup_cache"]["eligible"]
    assert str(other_cache_root) in dry["areas"]["decup_cache"]["eligible"]
    assert str(progress_done) in dry["areas"]["progress_json"]["eligible"]
    assert str(progress_error) not in dry["areas"]["progress_json"]["eligible"]
    assert final_kdenlive.is_file()
    assert final_ass.is_file()
    assert legado_cache.is_file()
    assert legado_progress.is_file()
    assert git_cache.is_file()

    applied = clean.clean_workspace(
        workspace=workspace,
        pool_root=tmp_path / "pool",
        apply=True,
    )
    assert not cache_dir.exists()
    assert not other_cache.exists()
    assert not progress_done.exists()
    assert progress_error.is_file()
    assert progress_running.is_file()
    assert final_kdenlive.is_file()
    assert final_ass.is_file()
    assert extra_file.is_file()
    assert legado_cache.is_file()
    assert legado_progress.is_file()
    assert git_cache.is_file()
    assert applied["areas"]["decup_cache"]["removed_count"] >= 2
    assert applied["areas"]["decup_cache"]["freed_bytes"] > 0
    assert applied["areas"]["progress_json"]["removed_count"] == 1
    assert applied["areas"]["progress_json"]["freed_bytes"] > 0

    included = clean.clean_workspace(
        workspace=workspace,
        pool_root=tmp_path / "pool",
        apply=True,
        include_showcase=True,
    )
    assert included["areas"]["showcase_out"]["eligible"] is True
    assert not extra_file.exists()
    assert final_kdenlive.is_file()
    assert final_ass.is_file()
    assert legado_cache.is_file()
    assert legado_progress.is_file()


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--max-age-days", "-1"),
        ("--max-age-days", "nan"),
        ("--max-age-days", "inf"),
        ("--max-cache-gb", "nan"),
        ("--max-cache-gb", "0"),
        ("--max-cache-gb", "-1"),
        ("--max-cache-gb", "inf"),
    ],
)
def test_clean_workspace_rejects_invalid_limits_without_touching_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    flag: str,
    value: str,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.delenv("VF_STUDIO_MEDIA_POOL_DIR", raising=False)
    fixture = _make_workspace(tmp_path)
    rc, payload = _cli(
        capsys,
        [
            "--apply",
            "--include-showcase",
            flag,
            value,
            "--workspace-root",
            str(fixture["workspace"]),
            "--pool-dir",
            str(fixture["pool"]),
        ],
    )
    assert rc != 0
    assert payload["ok"] is False
    assert fixture["cache_entry"].is_dir()
    assert fixture["tmp_stale"].is_file()
    assert fixture["showcase_file"].is_file()
    for path in fixture["protected"].values():
        assert path.is_file()


def test_clean_workspace_retention_flags_prune_prepared_media_and_orphan_tmp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("VF_STUDIO_MEDIA_POOL_DIR", raising=False)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    mb = 1024 * 1024
    prepared = workspace / "_cache" / "prepared_media"
    old_prepared = _write_file(prepared / "old.mp4", 2 * mb, age_days=60)
    fresh_prepared = _write_file(prepared / "fresh.mp4", 64 * 1024)
    protected_prepared = _write_file(
        prepared / "final.kdenlive",
        128,
        age_days=90,
    )
    old_cache = workspace / "_vf_cache" / "old_entry"
    _write_file(old_cache / "cache_index.json", 2)
    _write_file(old_cache / "payload.bin", 2 * mb)
    old = time.time() - 60 * 86400.0
    os.utime(old_cache, (old, old))
    fresh_cache = workspace / "_vf_cache" / "fresh_entry"
    _write_file(fresh_cache / "cache_index.json", 2)
    _write_file(fresh_cache / "payload.bin", 32 * 1024)
    orphan_tmp = _write_file(workspace / "job" / "render.tmp", 1024)
    protected_tmp_env = _write_file(workspace / "job" / ".env", 16)
    final_kdenlive = _write_file(
        workspace / "job" / "edit.kdenlive",
        64,
        age_days=90,
    )
    broll_db = _write_file(
        workspace / "data" / "broll.db",
        64,
        age_days=90,
    )
    media = _write_file(
        workspace / "data" / "media" / "keep.mp4",
        64,
        age_days=90,
    )
    approved = _write_file(
        home / ".vf-studio" / "approved" / "broll" / "keep.mp4",
        64,
        age_days=90,
    )
    dry = clean.clean_workspace(
        workspace=workspace,
        pool_root=tmp_path / "pool",
        max_age_days=30,
        max_cache_gb=10,
    )
    assert str(old_prepared) in dry["areas"]["prepared_media"]["eligible"]
    assert str(orphan_tmp) in dry["areas"]["data_tmp"]["eligible"]
    assert old_prepared.is_file()
    assert orphan_tmp.is_file()
    applied = clean.clean_workspace(
        workspace=workspace,
        pool_root=tmp_path / "pool",
        apply=True,
        max_age_days=30,
        max_cache_gb=10,
    )
    assert not old_prepared.exists()
    assert not old_cache.exists()
    assert not orphan_tmp.exists()
    assert fresh_prepared.is_file()
    assert fresh_cache.is_dir()
    for kept in (
        protected_prepared,
        protected_tmp_env,
        final_kdenlive,
        broll_db,
        media,
        approved,
    ):
        assert kept.is_file(), kept
    assert applied["areas"]["prepared_media"]["removed_count"] >= 1
    assert applied["freed_mb"] > 0

    size_workspace = tmp_path / "size_workspace"
    size_prepared = size_workspace / "_cache" / "prepared_media"
    oldest = _write_file(size_prepared / "oldest.bin", 4096, age_days=10)
    newest = _write_file(size_prepared / "newest.bin", 512, age_days=1)
    size_applied = clean.clean_workspace(
        workspace=size_workspace,
        pool_root=tmp_path / "empty_pool",
        apply=True,
        max_age_days=365,
        max_cache_gb=0.000002,
    )
    assert not oldest.exists()
    assert newest.is_file()
    assert size_applied["areas"]["prepared_media"]["removed"] == ["oldest.bin"]
    assert clean.is_protected_path(
        workspace / "job" / "edit.kdenlive",
        workspace,
    )
