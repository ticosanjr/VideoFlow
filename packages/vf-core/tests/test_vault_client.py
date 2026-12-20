"""Fase 1: shared VaultClient CLI adapter, atomic history and fail-closed CLI."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from vf_core import (
    DEFAULT_COOLDOWN_WINDOW,
    VaultAdapter,
    VaultAdapterError,
    VaultClient,
)
from vf_core.cli_bridge import WorkerBridgeError


def _vault_workspace(tmp_path: Path) -> tuple[Path, Path, Path]:
    workspace = tmp_path / "workspace"
    project = workspace / "packages" / "vf-vault"
    (project / "src" / "vf_vault").mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[project]\nname = "vf-vault"\nversion = "0.4.0"\n',
        encoding="utf-8",
    )
    data_dir = workspace / "data"
    data_dir.mkdir()
    return workspace, project, data_dir


def _request_path(command: list[str]) -> Path:
    return Path(command[command.index("--request-json") + 1])


def test_record_use_concurrent_history_writes_are_atomic(
    tmp_path: Path,
) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    request_paths: list[Path] = []

    def runner(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        request_path = _request_path(command)
        request_paths.append(request_path)
        payload = json.loads(request_path.read_text(encoding="utf-8"))
        assert payload["asset_ids"]
        return {"ok": True}

    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
        runner=runner,
    )
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [
            executor.submit(
                adapter.record_use,
                [index],
                media_types={index: "sfx"},
            )
            for index in range(8)
        ]
        for future in futures:
            assert future.result() == {"ok": True}

    history_path = data_dir / ".vf_usage_history.json"
    history = json.loads(history_path.read_text(encoding="utf-8"))
    assert sorted(history["sfx"]) == list(range(8))
    assert not [path for path in data_dir.iterdir() if ".tmp" in path.name]
    assert len(request_paths) == 8
    assert all(
        not path.exists() and not path.parent.exists()
        for path in request_paths
    )


def test_worker_bridge_errors_are_wrapped_and_temp_is_cleaned(
    tmp_path: Path,
) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    seen_requests: list[Path] = []

    def runner(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        seen_requests.append(_request_path(command))
        raise WorkerBridgeError(
            "worker_timeout",
            returncode=None,
            stderr_tail="slow vault",
        )

    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
        runner=runner,
    )
    with pytest.raises(VaultAdapterError) as exc_info:
        adapter.query("sfx", "whoosh")
    assert exc_info.value.code == "worker_timeout"
    assert exc_info.value.stderr_tail == "slow vault"
    assert "vf-vault query-json falhou" in str(exc_info.value)
    assert seen_requests
    assert not seen_requests[0].exists()
    assert not seen_requests[0].parent.exists()


def test_worker_payload_contract_fails_closed(tmp_path: Path) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    responses: list[Any] = [[], {"ok": False, "error_code": "invalid_enum_tag", "error": "tag"}]

    def runner(_command: list[str], **_kwargs: Any) -> Any:
        return responses.pop(0)

    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
        runner=runner,
    )
    with pytest.raises(VaultAdapterError) as invalid_json:
        adapter.query("sfx", "whoosh")
    assert invalid_json.value.code == "invalid_worker_json"

    with pytest.raises(VaultAdapterError) as rejected:
        adapter.query("sfx", "whoosh")
    assert rejected.value.code == "invalid_enum_tag"


def test_corrupt_history_is_ignored_and_cooldown_window_preserved(
    tmp_path: Path,
) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    history_path = data_dir / ".vf_usage_history.json"
    history_path.write_text("{broken", encoding="utf-8")
    captured: dict[str, Any] = {}

    def runner(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        subcommand = command[command.index("vf-vault") + 1]
        if subcommand == "record-use":
            return {"ok": True}
        captured.update(json.loads(_request_path(command).read_text(encoding="utf-8")))
        return {"ok": True, "results": []}

    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
        runner=runner,
    )
    assert VaultClient is VaultAdapter
    assert DEFAULT_COOLDOWN_WINDOW == 3
    adapter.query("sfx", "whoosh")
    assert captured["cooldown_window"] == DEFAULT_COOLDOWN_WINDOW
    assert captured["recent_used_ids"] == []

    adapter.record_use(7, media_type="sfx")
    history = json.loads(history_path.read_text(encoding="utf-8"))
    assert history == {"sfx": [7]}
    adapter.query("sfx", "whoosh")
    assert captured["recent_used_ids"] == [7]
    assert captured["cooldown_window"] == DEFAULT_COOLDOWN_WINDOW
