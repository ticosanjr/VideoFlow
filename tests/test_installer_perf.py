"""Testes da Fase 6: otimizações de hot paths do instalador."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import threading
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


setup = _load_module("vf_studio_setup_phase6_perf", ROOT / "tools" / "vf_studio_setup.py")
configure_apis = _load_module(
    "vf_configure_apis_phase6_perf",
    ROOT / "tools" / "configure_apis.py",
)


def _make_health_workspace(
    workspace: Path,
    count: int,
) -> list[dict[str, Any]]:
    packages: list[dict[str, Any]] = []
    for index in range(count):
        name = f"vf-p{index}"
        project = workspace / "packages" / name
        project.mkdir(parents=True, exist_ok=True)
        (project / "pyproject.toml").write_text(
            f'[project]\nname = "{name}"\nversion = "0.0.0"\n',
            encoding="utf-8",
        )
        packages.append(
            {
                "name": name,
                "path": f"packages/{name}",
                "extras": [],
                "health_entry": f"{name}-health",
                "health_args": ["health"],
            }
        )
    return packages


def _fake_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    registry_path = workspace / "mcp_registry.json"
    shutil.copyfile(ROOT / "mcp_registry.json", registry_path)
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    for package in registry["packages"]:
        project = workspace / str(package["path"])
        project.mkdir(parents=True, exist_ok=True)
        (project / "pyproject.toml").write_text(
            f'[project]\nname = "{package["name"]}"\nversion = "0.0.0"\n',
            encoding="utf-8",
        )
        (project / "AGENTS.md").write_text(
            f"# {package['name']} guide\n",
            encoding="utf-8",
        )
    for recipe in registry["recipes"]:
        destination = workspace / str(recipe["source"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        source = ROOT / str(recipe["source"])
        if source.is_file():
            shutil.copyfile(source, destination)
        else:
            destination.write_text(
                f"# {recipe['name']}\n",
                encoding="utf-8",
            )
    source_command = ROOT / ".opencode" / "commands" / "resultados.md"
    if source_command.is_file():
        destination = workspace / ".opencode" / "commands" / "resultados.md"
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_command, destination)
    return workspace


def test_health_packages_parallel_preserves_order_and_strict_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    packages = _make_health_workspace(workspace, 4)
    monkeypatch.setattr(
        setup,
        "load_registry",
        lambda _base: {"packages": packages},
    )
    monkeypatch.setattr(setup, "_uv", lambda: "uv")
    lock = threading.Lock()

    def make_runner(
        failures: set[str],
        seen: list[str] | None = None,
    ) -> Any:
        def runner(command: list[str], **kwargs: Any) -> Any:
            _ = kwargs
            project = Path(command[command.index("--project") + 1]).name
            if seen is not None:
                with lock:
                    seen.append(project)
            if project == "vf-p0":
                time.sleep(0.01)
            if project in failures:
                return subprocess.CompletedProcess(
                    command,
                    1,
                    "",
                    f"fail:{project}",
                )
            return subprocess.CompletedProcess(command, 0, "", "")

        return runner

    seen: list[str] = []
    commands = setup.health_packages(
        workspace,
        runner=make_runner({"vf-p2"}, seen),
        strict=False,
        max_workers=4,
    )
    assert [Path(cmd[cmd.index("--project") + 1]).name for cmd in commands] == [
        f"vf-p{i}" for i in range(4)
    ]
    assert all(cmd[-1] == "health" for cmd in commands)
    assert sorted(seen) == [f"vf-p{i}" for i in range(4)]

    seen.clear()
    with pytest.raises(subprocess.CalledProcessError) as exc_info:
        setup.health_packages(
            workspace,
            runner=make_runner({"vf-p1", "vf-p3"}, seen),
            strict=True,
            max_workers=4,
        )
    failed_command = exc_info.value.cmd
    assert Path(
        failed_command[failed_command.index("--project") + 1]
    ).name == "vf-p1"

    seen.clear()
    dry_commands = setup.health_packages(
        workspace,
        runner=make_runner(set(), seen),
        dry_run=True,
    )
    assert len(dry_commands) == 4
    assert seen == []

    real_executor = setup.ThreadPoolExecutor
    workers_seen: list[int | None] = []

    class _SpyExecutor(real_executor):
        def __init__(
            self,
            max_workers: int | None = None,
            *args: Any,
            **kwargs: Any,
        ) -> None:
            workers_seen.append(max_workers)
            super().__init__(*args, max_workers=max_workers, **kwargs)

    monkeypatch.setattr(setup, "ThreadPoolExecutor", _SpyExecutor)
    setup.health_packages(
        workspace,
        runner=make_runner(set()),
        max_workers=0,
    )
    assert workers_seen == [1]


def test_register_mcps_idempotent_rerun_performs_zero_disk_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "target"
    first = setup.register_mcps(
        target,
        root=workspace,
        create=True,
        profile="all",
    )
    assert first["ok"] is True
    first_files = sorted(path for path in target.rglob("*") if path.is_file())
    snapshot = {
        path.relative_to(target): (
            path.stat().st_mtime_ns,
            path.read_bytes(),
        )
        for path in first_files
    }

    original_replace = setup.os.replace
    replacements: list[tuple[Path, Path]] = []

    def counting_replace(src: object, dst: object) -> Any:
        replacements.append((Path(str(src)), Path(str(dst))))
        return original_replace(src, dst)

    monkeypatch.setattr(setup.os, "replace", counting_replace)
    second = setup.register_mcps(
        target,
        root=workspace,
        create=True,
        profile="all",
    )
    assert second["ok"] is True
    assert replacements == []
    after_files = sorted(path for path in target.rglob("*") if path.is_file())
    assert [path.relative_to(target) for path in after_files] == [
        path.relative_to(target) for path in first_files
    ]
    for path in after_files:
        relative = path.relative_to(target)
        assert (
            path.stat().st_mtime_ns,
            path.read_bytes(),
        ) == snapshot[relative]

    config_path = target / "opencode.json"
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    config["mcp"]["vf-cut"]["enabled"] = False
    modified_bytes = (
        json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    config_path.write_bytes(modified_bytes)
    replacements.clear()

    third = setup.register_mcps(
        target,
        root=workspace,
        create=True,
        profile="all",
    )
    assert third["ok"] is True
    assert replacements
    assert (target / "opencode.json.bak").read_bytes() == modified_bytes
    updated = json.loads(config_path.read_text(encoding="utf-8-sig"))
    assert updated["mcp"]["vf-cut"]["enabled"] is True


def test_write_text_atomic_skips_unchanged_and_honors_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "file.txt"
    target.write_text("same", encoding="utf-8")
    before = target.stat().st_mtime_ns
    calls: list[tuple[Path, Path]] = []
    original_replace = setup.os.replace

    def counting_replace(src: object, dst: object) -> Any:
        calls.append((Path(str(src)), Path(str(dst))))
        return original_replace(src, dst)

    monkeypatch.setattr(setup.os, "replace", counting_replace)
    setup._write_text_atomic(target, "same")
    assert calls == []
    assert target.stat().st_mtime_ns == before
    setup._write_text_atomic(target, "same", skip_if_unchanged=False)
    assert len(calls) == 1
    assert target.read_text(encoding="utf-8") == "same"


def test_configure_apis_parallel_test_preserves_spec_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    delays = {
        "pixabay": 0.06,
        "coverr": 0.04,
        "unsplash": 0.04,
        "pexels": 0.04,
        "freesound": 0.04,
        "jamendo": 0.005,
    }
    calls: list[tuple[str, float]] = []
    call_lock = threading.Lock()

    def fake_test_provider_key(
        provider_id: str,
        key: str,
        *,
        http_get_fn: Any = None,
        timeout_sec: float = 10.0,
    ) -> dict[str, Any]:
        _ = (key, http_get_fn)
        with call_lock:
            calls.append((provider_id, timeout_sec))
        time.sleep(delays[provider_id])
        ok = provider_id != "unsplash"
        return {
            "ok": ok,
            "provider": provider_id,
            "status_code": 200 if ok else 429,
            "message": "ok" if ok else "rate_limit",
        }

    monkeypatch.setattr(
        configure_apis,
        "test_provider_key",
        fake_test_provider_key,
    )
    real_executor = configure_apis.ThreadPoolExecutor
    workers_seen: list[int | None] = []

    class _SpyExecutor(real_executor):
        def __init__(
            self,
            max_workers: int | None = None,
            *args: Any,
            **kwargs: Any,
        ) -> None:
            workers_seen.append(max_workers)
            super().__init__(*args, max_workers=max_workers, **kwargs)

    monkeypatch.setattr(configure_apis, "ThreadPoolExecutor", _SpyExecutor)
    values = {
        str(spec["env_key"]): f"key-{spec['id']}"
        for spec in configure_apis.API_SPECS
    }
    started = time.monotonic()
    results = configure_apis._test_providers_ordered(
        configure_apis.API_SPECS,
        values,
        http_get_fn=lambda *_args, **_kwargs: None,
        timeout_sec=5.0,
    )
    elapsed = time.monotonic() - started
    expected_ids = [
        str(spec["id"]) for spec in configure_apis.API_SPECS
    ]
    assert [str(spec["id"]) for spec, _ in results] == expected_ids
    assert workers_seen == [6]
    assert [timeout for _, timeout in calls] == [5.0] * 6
    assert elapsed < 0.20
    assert [
        result["ok"] for _, result in results
    ] == [True, True, False, True, True, True]

    workers_seen.clear()
    single = configure_apis._test_providers_ordered(
        configure_apis.API_SPECS,
        {"PIXABAY_API_KEY": "single-key"},
        http_get_fn=lambda *_args, **_kwargs: None,
        timeout_sec=5.0,
    )
    assert [str(spec["id"]) for spec, _ in single] == ["pixabay"]
    assert workers_seen == []

    env_path = tmp_path / ".env"
    env_path.write_text(
        "\n".join(
            f"{spec['env_key']}=key-{spec['id']}"
            for spec in configure_apis.API_SPECS
        )
        + "\n",
        encoding="utf-8",
    )
    rc = configure_apis.main(
        ["--test", "--env-file", str(env_path)],
        http_get_fn=lambda *_args, **_kwargs: None,
    )
    assert rc == 1
    cli_lines = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.strip()
    ]
    assert [
        line.split(":", 1)[0] for line in cli_lines
    ] == expected_ids
    assert "unsplash: rate_limit (HTTP 429)" in cli_lines

    menu_lines: list[str] = []
    configure_apis._test_configured_providers(
        values,
        print_fn=menu_lines.append,
        http_get_fn=lambda *_args, **_kwargs: None,
    )
    assert [
        line.split(":", 1)[0] for line in menu_lines
    ] == expected_ids


def test_import_legacy_auto_batches_env_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work = tmp_path / "work"
    legacy = work / "Legado" / "VF_Studio" / ".env"
    legacy.parent.mkdir(parents=True)
    keys = list(configure_apis.LEGACY_AUTO_KEYS)
    assert len(keys) == 9
    legacy.write_text(
        "\n".join(
            f"{key}=secret-{index}"
            for index, key in enumerate(keys)
        )
        + "\n",
        encoding="utf-8",
    )
    env_path = tmp_path / ".env"
    env_path.write_text(
        "# keep comment\nOUTRA_CHAVE=manter\n",
        encoding="utf-8",
    )
    writes: list[tuple[Path, str]] = []
    original_write = configure_apis.write_text_atomic

    def counting_write(
        path: Path,
        content: str,
        *,
        encoding: str = "utf-8",
    ) -> Path:
        writes.append((Path(path), content))
        return original_write(path, content, encoding=encoding)

    monkeypatch.setattr(configure_apis, "write_text_atomic", counting_write)
    payload = configure_apis.import_legacy_auto(
        env_path=env_path,
        root=work,
    )
    assert payload["ok"] is True
    assert payload["imported_keys"] == keys
    assert payload["skipped_existing_keys"] == []
    assert payload["legacy_env_detected"] is True
    assert len(writes) == 1
    written_path, content = writes[0]
    assert written_path == env_path
    assert "# keep comment" in content
    assert "OUTRA_CHAVE=manter" in content
    parsed = configure_apis._parse_env_file(env_path)
    assert parsed["OUTRA_CHAVE"] == "manter"
    for index, key in enumerate(keys):
        assert parsed[key] == f"secret-{index}"


def test_import_legacy_env_batches_env_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy = tmp_path / "legacy.env"
    legacy.write_text(
        "PEXELS_API_KEY=pexels-secret\n"
        "PIXABAY_API_KEY=pixabay-secret\n"
        "UNSPLASH_ACCESS_KEY=unsplash-secret\n",
        encoding="utf-8",
    )
    env_path = tmp_path / ".env"
    writes: list[tuple[Path, str]] = []
    original_write = configure_apis.write_text_atomic

    def counting_write(
        path: Path,
        content: str,
        *,
        encoding: str = "utf-8",
    ) -> Path:
        writes.append((Path(path), content))
        return original_write(path, content, encoding=encoding)

    monkeypatch.setattr(configure_apis, "write_text_atomic", counting_write)
    payload = configure_apis.import_legacy_env(legacy, env_path=env_path)
    assert payload["ok"] is True
    assert payload["imported"] == [
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
    ]
    assert len(writes) == 1
    parsed = configure_apis._parse_env_file(env_path)
    assert parsed["PEXELS_API_KEY"] == "pexels-secret"
    assert parsed["PIXABAY_API_KEY"] == "pixabay-secret"
    assert parsed["UNSPLASH_ACCESS_KEY"] == "unsplash-secret"
