"""Validate the layered test tiers and runner contract (Phase 1)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "scripts" / "run_tests.py"


def _load_runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "vf_run_tests_phase1",
        RUNNER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run_runner(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RUNNER_PATH), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _collected_ids(stdout: str) -> list[str]:
    ids: list[str] = []
    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if "::" not in line:
            continue
        file_part = line.split("::", 1)[0]
        if file_part.startswith(("packages/", "tests/")):
            ids.append(line)
    return ids


def _files_from(ids: list[str]) -> set[str]:
    return {item.split("::", 1)[0] for item in ids}


@pytest.fixture(scope="session")
def collected_by_profile() -> Any:
    cache: dict[str, list[str]] = {}

    def get(profile: str) -> list[str]:
        if profile not in cache:
            completed = _run_runner("--collect-only", profile)
            assert completed.returncode == 0, completed.stdout + completed.stderr
            ids = _collected_ids(completed.stdout)
            assert ids, completed.stdout + completed.stderr
            cache[profile] = ids
        return cache[profile]

    return get


def test_smoke_collect_only_is_limited_to_critical_files(
    collected_by_profile: Any,
) -> None:
    runner = _load_runner()
    ids = collected_by_profile("smoke")
    files = _files_from(ids)
    assert files <= set(runner.SMOKE_TEST_FILES)
    assert {
        "tests/test_import_boundaries.py",
        "tests/test_all_recipes_valid.py",
        "packages/vf-core/tests/test_vault_client.py",
        "packages/vf-core/tests/test_decup_protocol.py",
        "packages/vf-vault/tests/test_vault_enum_and_cooldown.py",
        "packages/vf-planner/tests/test_planner_and_repair.py",
        "packages/vf-orchestrator/tests/test_orchestrator_edit_plan.py",
    } <= files
    assert not any("test_v38_" in path for path in files)


def test_core_collect_only_excludes_extended_and_integration(
    collected_by_profile: Any,
) -> None:
    core_ids = set(collected_by_profile("core"))
    extended_ids = set(collected_by_profile("extended"))
    integration_ids = set(collected_by_profile("integration"))
    assert core_ids
    assert extended_ids
    assert integration_ids
    assert core_ids.isdisjoint(extended_ids)
    assert core_ids.isdisjoint(integration_ids)
    core_files = _files_from(list(core_ids))
    assert {
        "packages/vf-vault/tests/test_vault_enum_and_cooldown.py",
        "packages/vf-vault/tests/test_vault_mograph_dedup_and_plan_export.py",
        "packages/vf-cut/tests/test_smoke.py",
        "tests/test_import_boundaries.py",
    } <= core_files
    assert "packages/vf-vault/tests/test_api_mcp_v2.py" not in core_files
    assert (
        "packages/vf-cut/tests/test_v38_fuzzy_restart_verify_and_guards.py"
        not in core_files
    )


def test_extended_collects_historical_vf_cut_and_vault_tests_intact(
    collected_by_profile: Any,
) -> None:
    files = _files_from(collected_by_profile("extended"))
    assert "packages/vf-vault/tests/test_api_mcp_v2.py" in files
    assert "packages/vf-vault/tests/test_ui_v5.py" in files
    assert (
        "packages/vf-cut/tests/test_v38_fuzzy_restart_verify_and_guards.py"
        in files
    )
    assert (
        "packages/vf-cut/tests/test_v44_concurrency_and_verify_safety.py"
        in files
    )
    assert "packages/vf-vault/tests/test_vault_enum_and_cooldown.py" not in files
    assert (
        "packages/vf-vault/tests/test_vault_mograph_dedup_and_plan_export.py"
        not in files
    )
    assert "packages/vf-cut/tests/test_smoke.py" not in files
    assert (
        "packages/vf-cut/tests/test_v45_cli_parity_health_and_gates.py"
        not in files
    )


def test_pyproject_registers_markers_and_strict_markers() -> None:
    payload = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    options = payload["tool"]["pytest"]["ini_options"]
    assert "--strict-markers" in str(options["addopts"])
    registered = " ".join(str(item) for item in options["markers"])
    for marker in ("smoke", "core", "extended", "integration", "ui"):
        assert marker in registered


def test_invalid_package_returns_two_with_valid_package_list() -> None:
    runner = _load_runner()
    completed = _run_runner("pkg", "nao_existe", "--collect-only")
    assert completed.returncode == 2
    output = completed.stdout + completed.stderr
    for package in runner.valid_packages(ROOT):
        assert package in output


def test_missing_smoke_path_raises_file_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = _load_runner()
    monkeypatch.setattr(
        runner,
        "SMOKE_TEST_FILES",
        ("tests/arquivo_que_nao_existe.py",),
    )
    with pytest.raises(FileNotFoundError, match="arquivo_que_nao_existe"):
        runner.smoke_test_paths(ROOT)
