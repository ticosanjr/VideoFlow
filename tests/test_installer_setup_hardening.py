"""Testes da Fase 2 do instalador: hardening de vf_studio_setup.py."""

from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_setup_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "vf_studio_setup_hardening",
        ROOT / "tools" / "vf_studio_setup.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


setup = _load_setup_module()


def _minimal_workspace(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "videoflow-studio"\nversion = "1.0.15"\n',
        encoding="utf-8",
    )
    package = root / "packages" / "vf-core" / "pyproject.toml"
    package.parent.mkdir(parents=True)
    package.write_text(
        '[project]\nname = "vf-core"\nversion = "1.20.0"\n',
        encoding="utf-8",
    )
    return root


def _create_venv_python(root: Path) -> Path:
    python_path = setup.venv_python_path(root)
    python_path.parent.mkdir(parents=True, exist_ok=True)
    python_path.write_text("#!/bin/sh\n", encoding="utf-8")
    return python_path


def test_vf_studio_setup_is_strictly_stdlib_only() -> None:
    tree = ast.parse(
        (ROOT / "tools" / "vf_studio_setup.py").read_text(encoding="utf-8")
    )
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    non_stdlib = sorted(
        name
        for name in imported
        if name != "__future__" and name not in sys.stdlib_module_names
    )
    assert non_stdlib == []


def test_install_stamp_separates_lite_full_and_uv_lock_changes(
    tmp_path: Path,
) -> None:
    root = _minimal_workspace(tmp_path / "workspace")
    lock = root / "uv.lock"
    lock.write_text("lock-v1\n", encoding="utf-8")
    _create_venv_python(root)

    lite_stamp = setup.compute_install_stamp(root, lite=True)
    full_stamp = setup.compute_install_stamp(root, lite=False)
    assert lite_stamp != full_stamp

    stamp_path = setup.write_install_stamp(root, lite=True)
    assert stamp_path.is_file()
    assert setup.is_install_stamp_valid(root, lite=True) is True
    assert setup.is_install_stamp_valid(root, lite=False) is False

    setup.write_install_stamp(root, lite=False)
    assert setup.is_install_stamp_valid(root, lite=False) is True
    lock.write_text("lock-v2\n", encoding="utf-8")
    assert setup.is_install_stamp_valid(root, lite=False) is False


def test_sync_workspace_timeout_or_failure_never_writes_stamp(
    tmp_path: Path,
) -> None:
    root = _minimal_workspace(tmp_path / "workspace")
    _create_venv_python(root)
    stamp_path = root / ".venv" / ".vf_install_stamp"

    def timeout_runner(command: list[str], **kwargs: Any) -> Any:
        _ = (command, kwargs)
        raise subprocess.TimeoutExpired(command, timeout=1.8)

    with pytest.raises(setup.SetupError, match="sync_failed"):
        setup.sync_workspace(root, runner=timeout_runner)
    assert not stamp_path.exists()

    def failed_runner(command: list[str], **kwargs: Any) -> Any:
        _ = kwargs
        raise subprocess.CalledProcessError(1, command, stderr="boom")

    with pytest.raises(setup.SetupError, match="sync_failed"):
        setup.sync_workspace(root, runner=failed_runner, lite=True)
    assert not stamp_path.exists()

    calls: list[tuple[list[str], dict[str, Any]]] = []

    def ok_runner(command: list[str], **kwargs: Any) -> Any:
        calls.append((list(command), dict(kwargs)))
        return subprocess.CompletedProcess(command, 0, "", "")

    result = setup.sync_workspace(root, runner=ok_runner, lite=True)
    assert result["skipped"] is False
    assert result["stamp_hit"] is False
    assert result["command"][1:4] == ["sync", "--all-packages", "--all-groups"]
    assert "--all-extras" not in result["command"]
    assert calls and calls[0][1]["timeout"] == 1800.0
    assert calls[0][1]["cwd"] == root
    assert stamp_path.is_file()
    assert setup.is_install_stamp_valid(root, lite=True) is True

    skipped_calls: list[list[str]] = []

    def skipped_runner(command: list[str], **kwargs: Any) -> Any:
        _ = kwargs
        skipped_calls.append(list(command))
        return subprocess.CompletedProcess(command, 0, "", "")

    skipped = setup.sync_workspace(root, runner=skipped_runner, lite=True)
    assert skipped == {
        "skipped": True,
        "stamp_hit": True,
        "command": result["command"],
        "stamp": result["stamp"],
    }
    assert skipped_calls == []

    forced = setup.sync_workspace(
        root, runner=ok_runner, lite=True, force=True
    )
    assert forced["stamp_hit"] is False
    assert len(calls) == 2
    assert setup.sync_packages(root, runner=skipped_runner, lite=True) == []


def test_register_mcps_rejects_empty_and_all_global_config_dirs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    with pytest.raises(setup.SetupError, match="invalid_target_dir"):
        setup.register_mcps("   ", root=root, create=True)
    with pytest.raises(setup.SetupError, match="invalid_target_dir"):
        setup.prepare_folder("   ", root=root, create=True, sync=False)

    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    appdata = tmp_path / "appdata"
    localappdata = tmp_path / "localappdata"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("LOCALAPPDATA", str(localappdata))

    global_targets = [
        home / ".config" / "opencode",
        xdg / "opencode",
        appdata / "opencode",
        localappdata / "opencode",
    ]
    for global_target in global_targets:
        with pytest.raises(setup.SetupError, match="global_config_forbidden"):
            setup.register_mcps(
                global_target, root=root, create=True
            )
        with pytest.raises(setup.SetupError, match="global_config_forbidden"):
            setup.register_mcps(
                global_target / "child", root=root, create=True
            )
        with pytest.raises(setup.SetupError, match="global_config_forbidden"):
            setup.prepare_folder(
                global_target / "child",
                root=root,
                create=True,
                sync=True,
                runner=lambda *_args, **_kwargs: pytest.fail(
                    "runner não deveria ser chamado"
                ),
            )


def test_install_chromium_skips_when_cached_and_respects_force(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    browsers = tmp_path / "browsers"
    chrome = browsers / "chromium-1234" / "chrome-win64" / "chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"chrome")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "empty-localappdata"))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(browsers))
    root = _minimal_workspace(tmp_path / "workspace")
    _create_venv_python(root)

    assert setup.find_cached_chromium() == chrome
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def runner(command: list[str], **kwargs: Any) -> Any:
        calls.append((list(command), dict(kwargs)))
        return subprocess.CompletedProcess(command, 0, "", "")

    assert setup.install_chromium(root, runner=runner) == []
    assert calls == []

    force_command = setup.install_chromium(root, runner=runner, force=True)
    assert force_command
    assert len(calls) == 1
    assert calls[0][0][-3:] == ["playwright", "install", "chromium"]
    assert calls[0][1]["timeout"] == 600.0

    def timeout_runner(command: list[str], **kwargs: Any) -> Any:
        _ = kwargs
        raise subprocess.TimeoutExpired(command, timeout=600.0)

    with pytest.raises(setup.SetupError, match="chromium_install_failed"):
        setup.install_chromium(
            root, runner=timeout_runner, force=True, timeout_sec=600.0
        )


def test_write_text_atomic_cleans_temp_on_replace_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "nested" / "file.txt"

    def always_permission_error(_src: object, _dst: object) -> None:
        raise PermissionError(13, "denied")

    monkeypatch.setattr(setup.os, "replace", always_permission_error)
    monkeypatch.setattr(setup.time, "sleep", lambda _delay: None)
    with pytest.raises(PermissionError):
        setup._write_text_atomic(target, "conteudo")
    assert not target.exists()
    assert list(tmp_path.rglob("*.tmp")) == []

    monkeypatch.undo()
    setup._write_text_atomic(target, "conteudo")
    assert target.read_text(encoding="utf-8") == "conteudo"
    assert list(tmp_path.rglob("*.tmp")) == []


def test_health_packages_forwards_timeout_when_supported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = {
        "packages": [
            {
                "name": "vf-fake",
                "path": "packages/vf-fake",
                "extras": [],
                "health_entry": "vf-fake",
                "health_args": ["health"],
            }
        ]
    }
    monkeypatch.setattr(setup, "load_registry", lambda _base: registry)
    monkeypatch.setattr(setup, "_uv", lambda: "uv")
    (tmp_path / "packages" / "vf-fake").mkdir(parents=True)
    calls: list[dict[str, Any]] = []

    def runner(command: list[str], **kwargs: Any) -> Any:
        calls.append({"command": list(command), **kwargs})
        return subprocess.CompletedProcess(command, 0, "", "")

    commands = setup.health_packages(tmp_path, runner=runner)
    assert len(commands) == 1
    assert calls[0]["timeout"] == 60.0

    legacy_calls: list[list[str]] = []

    def legacy_runner(command: list[str], *, check: bool = True) -> Any:
        _ = check
        legacy_calls.append(list(command))
        return subprocess.CompletedProcess(command, 0, "", "")

    setup.health_packages(tmp_path, runner=legacy_runner)
    assert len(legacy_calls) == 1
