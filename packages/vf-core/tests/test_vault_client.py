"""Fase 1: shared VaultClient CLI adapter, atomic history and fail-closed CLI."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from vf_core import (
    DEFAULT_COOLDOWN_WINDOW,
    VaultAdapter,
    VaultAdapterError,
    VaultClient,
    load_json_arg,
)
from vf_core.cli_bridge import WorkerBridgeError
from vf_core.video_cache import link_or_copy_file

ROOT = Path(__file__).resolve().parents[3]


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


def test_record_use_and_direct_asset_query_real_vault_cli(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "vault-data"
    media = tmp_path / "whoosh.wav"
    media.write_bytes(b"fake-wav")
    ingest_request = tmp_path / "ingest.json"
    ingest_request.write_text(
        json.dumps(
            {
                "file_path": str(media),
                "media_type": "sfx",
                "source_type": "sfx",
                "title": "Whoosh Real",
                "duration_sec": 0.75,
                "tags": ["sfx:whoosh", "tipo:sfx"],
                "license": "local_curated",
            }
        ),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_vault.cli",
            "ingest-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(ingest_request),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    asset_id = int(
        json.loads(completed.stdout)["ingested"][0]["id"]
    )

    adapter = VaultAdapter(
        data_dir=data_dir,
        workspace_root=ROOT,
        timeout_sec=120.0,
    )
    recorded = adapter.record_use([asset_id], media_type="sfx")
    assert recorded["ok"] is True
    assert recorded["recorded_ids"] == [asset_id]
    with sqlite3.connect(data_dir / "broll.db") as connection:
        row = connection.execute(
            "SELECT use_count, last_used_at FROM assets WHERE id = ?",
            (asset_id,),
        ).fetchone()
    assert row is not None
    assert int(row[0]) == 1
    assert row[1]
    history = json.loads(
        (data_dir / ".vf_usage_history.json").read_text(
            encoding="utf-8"
        )
    )
    assert history["sfx"] == [asset_id]

    queried = adapter.query(
        "sfx",
        "",
        asset_ids=[asset_id],
        no_embed=True,
    )
    assert queried["search_mode"] == "asset_ids"
    assert queried["results"][0]["asset_id"] == asset_id
    assert queried["results"][0]["score"] == 1.0

    with pytest.raises(VaultAdapterError) as missing:
        adapter.record_use([999_999])
    assert missing.value.code == "asset_not_found"


def test_link_or_copy_file_hardlinks_and_falls_back_on_exdev(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "cache" / "dialogue_a1_norm.wav"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"normalized-dialogue" * 128)
    destination = tmp_path / "project_a" / "dialogue_a1_norm.wav"

    result = link_or_copy_file(source, destination)

    assert result == destination
    assert destination.read_bytes() == source.read_bytes()
    assert os.stat(destination).st_ino == os.stat(source).st_ino

    def _exdev(*_args: object, **_kwargs: object) -> None:
        raise OSError(18, "Invalid cross-device link")

    monkeypatch.setattr(os, "link", _exdev)
    fallback = tmp_path / "project_b" / "dialogue_a1_norm.wav"
    linked = link_or_copy_file(source, fallback)
    assert linked == fallback
    assert fallback.read_bytes() == source.read_bytes()
    assert os.stat(fallback).st_ino != os.stat(source).st_ino


def test_query_batch_uses_single_runner_invocation(
    tmp_path: Path,
) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    captured: list[dict[str, Any]] = []

    def runner(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        subcommand = command[command.index("vf-vault") + 1]
        assert subcommand == "query-batch-json"
        payload = json.loads(_request_path(command).read_text(encoding="utf-8"))
        captured.append(payload)
        return {
            "ok": True,
            "count": len(payload["queries"]),
            "results": [
                {
                    "index": index,
                    "ok": True,
                    "items": [{"asset_id": index + 1}],
                    "results": [{"asset_id": index + 1}],
                }
                for index in range(len(payload["queries"]))
            ],
        }

    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
        runner=runner,
    )
    queries = [
        {"media_type": "sfx", "query": "whoosh", "no_embed": True},
        {"media_type": "music", "query": "tech", "no_embed": True},
        {"media_type": "video", "query": "office", "no_embed": True},
    ]
    results = adapter.query_batch(queries)
    assert len(captured) == 1
    assert captured[0]["queries"] == [
        {**query, "recent_used_ids": []} for query in queries
    ]
    assert len(results) == 3
    assert [entry["index"] for entry in results] == [0, 1, 2]
    assert all(entry["ok"] is True for entry in results)
    assert [entry["items"][0]["asset_id"] for entry in results] == [1, 2, 3]

    assert adapter.query_batch([]) == []
    assert len(captured) == 1


def test_query_batch_falls_back_for_legacy_runner(
    tmp_path: Path,
) -> None:
    workspace, project, data_dir = _vault_workspace(tmp_path)
    commands: list[str] = []
    single_requests: list[dict[str, Any]] = []

    def runner(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        subcommand = command[command.index("vf-vault") + 1]
        commands.append(subcommand)
        if subcommand == "query-batch-json":
            raise WorkerBridgeError(
                "invalid_choice",
                returncode=2,
                stderr_tail="invalid choice: query-batch-json",
            )
        request = json.loads(
            _request_path(command).read_text(encoding="utf-8")
        )
        single_requests.append(request)
        return {
            "ok": True,
            "items": [{"asset_id": len(commands)}],
            "results": [{"asset_id": len(commands)}],
        }

    adapter = VaultAdapter(
        data_dir=data_dir,
        project_dir=project,
        workspace_root=workspace,
        runner=runner,
    )
    results = adapter.query_batch(
        [
            {"media_type": "sfx", "query": "whoosh"},
            {"media_type": "music", "query": "tech"},
        ]
    )
    assert commands == ["query-batch-json", "query-json", "query-json"]
    assert len(single_requests) == 2
    assert [request["query"] for request in single_requests] == [
        "whoosh",
        "tech",
    ]
    assert [entry["index"] for entry in results] == [0, 1]
    assert all(entry["ok"] is True for entry in results)
    assert [entry["items"][0]["asset_id"] for entry in results] == [2, 3]


def test_load_json_arg_inline_utf8_utf16_and_missing(
    tmp_path: Path,
) -> None:
    assert load_json_arg('{"a": 1}') == {"a": 1}
    utf8_path = tmp_path / "utf8.json"
    utf8_path.write_text(
        json.dumps([1, 2], ensure_ascii=False), encoding="utf-8-sig"
    )
    assert load_json_arg(f"@{utf8_path}") == [1, 2]
    utf16_path = tmp_path / "powershell.json"
    utf16_path.write_bytes(
        json.dumps({"b": 2}, ensure_ascii=False).encode("utf-16")
    )
    assert load_json_arg(f"@{utf16_path}") == {"b": 2}
    with pytest.raises(FileNotFoundError, match="file_not_found"):
        load_json_arg(f"@{tmp_path / 'missing.json'}")
    with pytest.raises(ValueError, match="invalid_json"):
        load_json_arg("{broken")
