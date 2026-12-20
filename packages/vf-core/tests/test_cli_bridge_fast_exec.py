"""Fase 2: fast worker command resolution, bridge isolation and Vault cache."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from vf_core import cli_bridge as cli_bridge_module
from vf_core import transactional_stage
from vf_core import vault_client as vault_client_module
from vf_core.cli_bridge import (
    WorkerBridgeError,
    build_worker_command,
    run_worker_json,
)
from vf_core.vault_client import VaultAdapter

_CATALOG: dict[str, Any] = {
    "schema_version": 1,
    "tags_by_type": {"video": ["tema:tech"], "sfx": ["sfx:whoosh"]},
    "labels": ["demo"],
    "audio_ids": {"sfx": ["1:Whoosh"], "music": []},
    "updated_at_utc": "2026-12-20T00:00:00+00:00",
}


def _vault_workspace(tmp_path: Path, name: str = "workspace") -> tuple[Path, Path, Path]:
    workspace = tmp_path / name
    project = workspace / "packages" / "vf-vault"
    (project / "src" / "vf_vault").mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[project]\nname = "vf-vault"\nversion = "0.4.0"\n',
        encoding="utf-8",
    )
    data_dir = workspace / "data"
    data_dir.mkdir()
    return workspace, project, data_dir


def test_build_worker_command_prefers_venv_executable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bin_dir = tmp_path / "venv" / "bin"
    bin_dir.mkdir(parents=True)
    executable = bin_dir / "vf-cut"
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.delenv("VF_FORCE_UV_RUN", raising=False)
    monkeypatch.setattr(
        cli_bridge_module.sys,
        "executable",
        str(bin_dir / "python"),
    )
    command = build_worker_command(
        tmp_path / "packages" / "vf-cut",
        "vf-cut",
        "vf_cut.cli",
        ["health"],
    )
    assert command == [str(executable), "health"]


def test_build_worker_command_falls_back_to_python_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bin_dir = tmp_path / "venv" / "bin"
    bin_dir.mkdir(parents=True)
    monkeypatch.delenv("VF_FORCE_UV_RUN", raising=False)
    python_path = str(bin_dir / "python")
    monkeypatch.setattr(cli_bridge_module.sys, "executable", python_path)
    command = build_worker_command(
        tmp_path / "packages" / "vf-cut",
        "vf-cut-missing-entry",
        "vf_core.cli",
        ["health"],
    )
    assert command == [python_path, "-m", "vf_core.cli", "health"]


def test_build_worker_command_falls_back_to_uv_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bin_dir = tmp_path / "venv" / "bin"
    bin_dir.mkdir(parents=True)
    monkeypatch.delenv("VF_FORCE_UV_RUN", raising=False)
    monkeypatch.setattr(
        cli_bridge_module.sys,
        "executable",
        str(bin_dir / "python"),
    )
    package_dir = tmp_path / "packages" / "vf-cut"
    command = build_worker_command(
        package_dir,
        "vf-cut",
        "vf_core._module_que_nao_existe",
        ["health"],
    )
    assert command == [
        "uv",
        "run",
        "--project",
        str(package_dir),
        "vf-cut",
        "health",
    ]


def test_build_worker_command_force_uv_run_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VF_FORCE_UV_RUN", "1")
    package_dir = tmp_path / "packages" / "vf-cut"
    command = build_worker_command(
        package_dir,
        "vf-cut",
        "vf_cut.cli",
        ["protocol-run"],
    )
    assert command == [
        "uv",
        "run",
        "--project",
        str(package_dir),
        "vf-cut",
        "protocol-run",
    ]


def test_run_worker_json_isolates_stdout_and_stderr() -> None:
    noisy = [
        sys.executable,
        "-c",
        (
            "import sys; sys.stderr.write('debug log\\n'); "
            "print('{\"ok\": true, \"value\": 2}')"
        ),
    ]
    assert run_worker_json(noisy) == {"ok": True, "value": 2}

    polluted = [
        sys.executable,
        "-c",
        "print('not-json')",
    ]
    with pytest.raises(WorkerBridgeError) as exc_info:
        run_worker_json(polluted)
    assert exc_info.value.code == "invalid_worker_json"


def test_run_worker_json_extracts_structured_error_from_stdout() -> None:
    error_payload = {
        "ok": False,
        "error_code": "validation_error",
        "error": "clip_exceeds_asset_duration: asset=aux duration=180",
        "fix_hint": "Ajuste a duração do clipe ao asset.",
    }
    script = (
        "import json, sys; "
        f"print(json.dumps({error_payload!r})); "
        "sys.exit(1)"
    )
    with pytest.raises(WorkerBridgeError) as exc_info:
        run_worker_json([sys.executable, "-c", script], timeout_sec=10.0)
    error = exc_info.value
    assert error.code == "validation_error"
    assert error.worker_error_code == "validation_error"
    assert "clip_exceeds_asset_duration" in error.worker_error
    assert "clip_exceeds_asset_duration" in str(error)
    assert error.fix_hint == "Ajuste a duração do clipe ao asset."
    assert error.stderr_tail == ""
    assert "clip_exceeds_asset_duration" in error.stdout_tail
    assert error.returncode == 1


def test_transactional_stage_restores_bytes_and_removes_partial_files(
    tmp_path: Path,
) -> None:
    job_path = tmp_path / "state" / "job_state.json"
    manifest_path = tmp_path / "manifests" / "broll.json"
    job_path.parent.mkdir(parents=True)
    manifest_path.parent.mkdir(parents=True)
    original_job = b'{"completed_stages": ["cut"], "manifests": {}}\r\n'
    original_manifest = b'{"old": true}\n'
    job_path.write_bytes(original_job)
    manifest_path.write_bytes(original_manifest)

    with pytest.raises(RuntimeError, match="compile_envelope_kdenlive failed"):
        with transactional_stage(job_path, manifest_path):
            job_path.write_bytes(
                b'{"completed_stages": ["cut", "broll"], "manifests": {"broll": "x"}}\n'
            )
            manifest_path.write_bytes(b'{"partial": true}\n')
            raise RuntimeError("compile_envelope_kdenlive failed")

    assert job_path.read_bytes() == original_job
    assert manifest_path.read_bytes() == original_manifest

    new_manifest = tmp_path / "manifests" / "motion.json"
    with pytest.raises(ValueError, match="partial failure"):
        with transactional_stage(job_path, new_manifest):
            job_path.write_bytes(b"mutated")
            new_manifest.write_bytes(b"partial")
            raise ValueError("partial failure")
    assert job_path.read_bytes() == original_job
    assert not new_manifest.exists()

    new_job = tmp_path / "state" / "new_job.json"
    with pytest.raises(ValueError, match="job creation failed"):
        with transactional_stage(new_job, None):
            new_job.write_bytes(b"partial")
            raise ValueError("job creation failed")
    assert not new_job.exists()

    with transactional_stage(job_path, manifest_path):
        job_path.write_bytes(b'{"completed_stages": ["cut", "broll"]}\n')
        manifest_path.write_bytes(b'{"new": true}\n')
    assert job_path.read_bytes() == b'{"completed_stages": ["cut", "broll"]}\n'
    assert manifest_path.read_bytes() == b'{"new": true}\n'


def test_vault_catalog_cache_hit_force_refresh_and_record_invalidation(
    tmp_path: Path,
) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    catalog_calls = {"count": 0}

    def runner(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        subcommand = command[command.index("vf-vault") + 1]
        if subcommand == "catalog-enum":
            catalog_calls["count"] += 1
            return json.loads(json.dumps(_CATALOG))
        if subcommand == "record-use":
            return {"ok": True, "recorded": [1], "missing": []}
        raise AssertionError(command)

    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
        runner=runner,
    )
    first = adapter.catalog_enum()
    second = adapter.catalog_enum()
    assert first == second
    assert catalog_calls["count"] == 1

    mutable = adapter.catalog_payload()
    mutable["labels"].append("mutated")
    assert "mutated" not in adapter.catalog_payload()["labels"]

    refreshed = adapter.catalog_payload(force_refresh=True)
    assert refreshed["labels"] == ["demo"]
    assert catalog_calls["count"] == 2

    adapter.record_use(1, media_type="sfx")
    adapter.catalog_enum()
    assert catalog_calls["count"] == 3


def test_vault_catalog_cache_is_scoped_per_instance(tmp_path: Path) -> None:
    workspace_one, project_one, data_one = _vault_workspace(tmp_path, "one")
    workspace_two, project_two, data_two = _vault_workspace(tmp_path, "two")
    calls: list[str] = []

    def make_runner(label: str) -> Any:
        def runner(command: list[str], **_kwargs: Any) -> dict[str, Any]:
            subcommand = command[command.index("vf-vault") + 1]
            calls.append(f"{label}:{subcommand}")
            return json.loads(json.dumps(_CATALOG))

        return runner

    first = VaultAdapter(
        data_dir=data_one,
        project_dir=project_one,
        workspace_root=workspace_one,
        runner=make_runner("one"),
    )
    second = VaultAdapter(
        data_dir=data_two,
        project_dir=project_two,
        workspace_root=workspace_two,
        runner=make_runner("two"),
    )
    first.catalog_enum()
    first.catalog_enum()
    second.catalog_enum()
    assert calls == ["one:catalog-enum", "two:catalog-enum"]


def test_vault_adapter_uses_fast_command_when_runner_is_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    captured: dict[str, Any] = {}

    def fake_build(
        package_dir: Path | str,
        entry_script: str,
        module_name: str,
        args: list[str],
    ) -> list[str]:
        captured["build"] = (package_dir, entry_script, module_name, list(args))
        return ["/fast/vf-vault", *args]

    def fake_bridge(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        captured["command"] = list(command)
        return {"ok": True, "results": []}

    monkeypatch.setattr(
        vault_client_module,
        "build_worker_command",
        fake_build,
    )
    monkeypatch.setattr(
        vault_client_module,
        "_active_run_worker_json",
        lambda: fake_bridge,
    )
    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
    )
    adapter.query_request({"media_type": "sfx", "query": "whoosh"})
    assert captured["build"][1] == "vf-vault"
    assert captured["build"][2] == "vf_vault.cli"
    assert captured["command"][:2] == ["/fast/vf-vault", "query-json"]
