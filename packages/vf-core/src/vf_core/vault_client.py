"""Fail-closed CLI JSON adapter shared by VF packages to talk to vf-vault."""

from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from .cli_bridge import (
    WorkerBridgeError,
    build_worker_command,
    run_worker_json,
)
from .contracts import VaultEnumCatalog

DEFAULT_COOLDOWN_WINDOW = 3
_CATALOG_CACHE_TTL_SEC = 30.0
_VAULT_PROJECT_ENV = "VF_VAULT_PROJECT"
_VAULT_DATA_ENV = "VF_VAULT_DATA_DIR"
_HISTORY_LOCK = threading.Lock()
_ORIGINAL_RUN_WORKER_JSON = run_worker_json
_WORKER_JSON_RESOLVERS: list[
    Callable[[], Callable[..., dict[str, Any]]]
] = []

Runner = Callable[..., dict[str, Any]]


def _register_worker_json_resolver(
    resolver: Callable[[], Callable[..., dict[str, Any]]],
) -> None:
    """Allow compatibility shims to resolve monkeypatched CLI bridge globals."""
    if resolver not in _WORKER_JSON_RESOLVERS:
        _WORKER_JSON_RESOLVERS.append(resolver)


def _shim_runner_patched() -> bool:
    if run_worker_json is not _ORIGINAL_RUN_WORKER_JSON:
        return True
    return any(
        resolver() is not _ORIGINAL_RUN_WORKER_JSON
        for resolver in _WORKER_JSON_RESOLVERS
    )


def _active_run_worker_json() -> Callable[..., dict[str, Any]]:
    if run_worker_json is not _ORIGINAL_RUN_WORKER_JSON:
        return run_worker_json
    for resolver in _WORKER_JSON_RESOLVERS:
        candidate = resolver()
        if candidate is not _ORIGINAL_RUN_WORKER_JSON:
            return candidate
    return _ORIGINAL_RUN_WORKER_JSON


class VaultAdapterError(RuntimeError):
    """Fail-closed error raised while consulting vf-vault via CLI JSON."""

    def __init__(
        self,
        code: str,
        message: str = "",
        stderr_tail: str = "",
    ) -> None:
        self.code = code
        self.stderr_tail = stderr_tail
        text = f"{code}: {message}" if message else code
        super().__init__(text)


def _workspace_root() -> Path:
    return Path(__file__).resolve().parents[4]


def vault_project_dir(
    workspace_root: Path | str | None = None,
    project_dir: Path | str | None = None,
) -> Path:
    if project_dir is not None:
        return Path(project_dir).expanduser().resolve()
    override = os.environ.get(_VAULT_PROJECT_ENV, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    root = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else _workspace_root()
    )
    return root / "packages" / "vf-vault"


def vault_available(
    *,
    workspace_root: Path | str | None = None,
    project_dir: Path | str | None = None,
) -> bool:
    directory = vault_project_dir(workspace_root, project_dir)
    return (
        (directory / "pyproject.toml").is_file()
        and (directory / "src" / "vf_vault").is_dir()
    )


def resolve_vault_data_dir(
    data_dir: Path | str | None = None,
    *,
    workspace_root: Path | str | None = None,
) -> Path:
    root = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else _workspace_root()
    )
    raw = data_dir
    if raw is None or not str(raw).strip():
        env_value = os.environ.get(_VAULT_DATA_ENV, "").strip()
        raw = env_value or None
    if raw is None:
        return (root / "data").resolve()
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def _id_list(values: Sequence[int | str] | int | str | None) -> list[int | str]:
    if values is None:
        return []
    if isinstance(values, (str, int)):
        return [values]
    return list(values)


def _invoke_runner(
    runner: Runner | None,
    command: list[str],
    *,
    cwd: Path,
    timeout_sec: float,
) -> dict[str, Any]:
    if runner is None:
        return _active_run_worker_json()(
            command,
            cwd=cwd,
            timeout_sec=timeout_sec,
        )
    try:
        payload = runner(command, cwd=cwd, timeout_sec=timeout_sec)
    except TypeError:
        payload = runner(command)
    if not isinstance(payload, dict):
        raise VaultAdapterError("invalid_worker_json")
    return payload


class VaultAdapter:
    """Injectable client for ``vf-vault catalog-enum/query-json/record-use``."""

    def __init__(
        self,
        *,
        data_dir: Path | str | None = None,
        project_dir: Path | str | None = None,
        workspace_root: Path | str | None = None,
        runner: Runner | None = None,
        timeout_sec: float = 120.0,
    ) -> None:
        self.workspace_root = (
            Path(workspace_root).expanduser().resolve()
            if workspace_root is not None
            else _workspace_root()
        )
        self.project_dir = vault_project_dir(self.workspace_root, project_dir)
        self.data_dir = resolve_vault_data_dir(
            data_dir,
            workspace_root=self.workspace_root,
        )
        self.runner = runner
        self.timeout_sec = float(timeout_sec)
        self._catalog_cache: dict[str, Any] | None = None
        self._catalog_cache_at = 0.0

    def _run(
        self,
        subcommand: str,
        *,
        request: Mapping[str, Any] | None = None,
        extra_args: Sequence[str] = (),
    ) -> dict[str, Any]:
        if not vault_available(project_dir=self.project_dir):
            raise VaultAdapterError(
                "vault_unavailable",
                f"projeto vf-vault ausente em {self.project_dir}",
            )
        temporary_dir = Path(tempfile.mkdtemp(prefix="vf_vault_client_"))
        try:
            request_path: Path | None = None
            if request is not None:
                request_path = temporary_dir / "request.json"
                request_path.write_text(
                    json.dumps(dict(request), ensure_ascii=False),
                    encoding="utf-8",
                )
            worker_args = [
                subcommand,
                "--data-dir",
                str(self.data_dir),
                *extra_args,
            ]
            if request_path is not None:
                worker_args.extend(["--request-json", str(request_path)])
            fast_command = build_worker_command(
                self.project_dir,
                "vf-vault",
                "vf_vault.cli",
                worker_args,
            )
            if self.runner is not None or _shim_runner_patched():
                command = [
                    "uv",
                    "run",
                    "--project",
                    str(self.project_dir),
                    "vf-vault",
                    *worker_args,
                ]
            else:
                command = fast_command
            try:
                payload = _invoke_runner(
                    self.runner,
                    command,
                    cwd=self.workspace_root,
                    timeout_sec=self.timeout_sec,
                )
            except VaultAdapterError:
                raise
            except WorkerBridgeError as exc:
                detail = f"vf-vault {subcommand} falhou"
                if exc.worker_error:
                    detail = f"{detail}: {exc.worker_error}"
                raise VaultAdapterError(
                    exc.worker_error_code or exc.code,
                    detail,
                    exc.stderr_tail,
                ) from exc
            except (OSError, ValueError) as exc:
                raise VaultAdapterError(
                    "vault_unavailable",
                    f"{type(exc).__name__}: {exc}",
                ) from exc
        finally:
            shutil.rmtree(temporary_dir, ignore_errors=True)
        return payload

    def query_request(self, request: Mapping[str, Any]) -> dict[str, Any]:
        payload = self._run("query-json", request=request)
        if not payload.get("ok", False):
            raise VaultAdapterError(
                str(payload.get("error_code") or "vault_query_failed"),
                str(payload.get("error") or payload.get("message") or ""),
            )
        return payload

    def _normalize_batch_query(
        self,
        request: Mapping[str, Any],
    ) -> dict[str, Any]:
        normalized = dict(request)
        media_type = normalized.get("media_type")
        if (
            media_type is not None
            and (
                "recent_used_ids" not in normalized
                or normalized.get("recent_used_ids") is None
            )
        ):
            normalized["recent_used_ids"] = self._load_history(
                str(media_type)
            )
        return normalized

    def query_batch(
        self,
        queries: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        """Run multiple queries in one vault process with legacy fallback."""
        if not queries:
            return []
        prepared = [self._normalize_batch_query(query) for query in queries]
        try:
            payload = self._run(
                "query-batch-json",
                request={"queries": prepared},
            )
        except VaultAdapterError:
            return self._query_batch_fallback(prepared)
        raw_results = payload.get("results")
        if (
            not payload.get("ok", False)
            or not isinstance(raw_results, list)
            or len(raw_results) != len(prepared)
        ):
            return self._query_batch_fallback(prepared)
        results: list[dict[str, Any]] = []
        for index, raw_entry in enumerate(raw_results):
            if not isinstance(raw_entry, dict):
                results.append(
                    {
                        "index": index,
                        "ok": False,
                        "error_code": "invalid_worker_json",
                        "items": [],
                        "results": [],
                    }
                )
                continue
            entry = dict(raw_entry)
            entry["index"] = index
            if "ok" not in entry:
                entry["ok"] = True
            if not isinstance(entry.get("items"), list):
                raw_items = entry.get("results")
                entry["items"] = (
                    list(raw_items) if isinstance(raw_items, list) else []
                )
            results.append(entry)
        return results

    def _query_batch_fallback(
        self,
        queries: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for index, request in enumerate(queries):
            try:
                payload = self.query_request(request)
            except VaultAdapterError as exc:
                results.append(
                    {
                        "index": index,
                        "ok": False,
                        "error_code": exc.code,
                        "error": str(exc),
                        "items": [],
                        "results": [],
                    }
                )
                continue
            entry = dict(payload)
            entry["index"] = index
            entry["ok"] = bool(entry.get("ok", True))
            if not isinstance(entry.get("items"), list):
                raw_items = entry.get("results")
                entry["items"] = (
                    list(raw_items) if isinstance(raw_items, list) else []
                )
            results.append(entry)
        return results

    def _history_path(self) -> Path:
        return self.data_dir / ".vf_usage_history.json"

    def _load_history(self, media_type: str) -> list[int | str]:
        path = self._history_path()
        with _HISTORY_LOCK:
            if not path.is_file():
                return []
            try:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                return []
        if not isinstance(payload, dict):
            return []
        merged: list[int | str] = []
        for key in ("all", str(media_type)):
            values = payload.get(key)
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, (int, str)) and value not in merged:
                        merged.append(value)
        return merged[-50:]

    def _record_history(
        self,
        asset_ids: Sequence[int | str],
        *,
        media_type: str | None,
        media_types: Mapping[int | str, str] | None,
    ) -> None:
        if not self.data_dir.is_dir():
            return
        path = self._history_path()
        with _HISTORY_LOCK:
            payload: dict[str, list[int | str]] = {}
            if path.is_file():
                try:
                    existing = json.loads(path.read_text(encoding="utf-8-sig"))
                except (OSError, ValueError):
                    existing = None
                if isinstance(existing, dict):
                    for key, values in existing.items():
                        if isinstance(values, list):
                            payload[str(key)] = [
                                item
                                for item in values
                                if isinstance(item, (int, str))
                            ]
            for asset_id in asset_ids:
                bucket = "all"
                if media_types and asset_id in media_types:
                    bucket = str(media_types[asset_id])
                elif media_type:
                    bucket = str(media_type)
                entries = payload.setdefault(bucket, [])
                if isinstance(asset_id, (int, str)):
                    entries.append(asset_id)
                payload[bucket] = entries[-50:]
            temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
            try:
                temporary.write_text(
                    json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8",
                )
                os.replace(temporary, path)
            except OSError as exc:
                raise VaultAdapterError(
                    "vault_history_write_failed",
                    str(exc),
                ) from exc
            finally:
                temporary.unlink(missing_ok=True)

    def query(
        self,
        media_type: str,
        query: str = "",
        *,
        required_tags: Sequence[str] = (),
        prefer_tags: Sequence[str] = (),
        asset_ids: Sequence[int | str] | int | str | None = None,
        orientation: str = "any",
        min_score: float = 0.0,
        limit: int = 10,
        exclude_ids: Sequence[int | str] | int | str | None = None,
        recent_used_ids: Sequence[int | str] | int | str | None = None,
        cooldown_window: int = DEFAULT_COOLDOWN_WINDOW,
        strict_enum: bool = True,
        no_embed: bool = False,
    ) -> dict[str, Any]:
        if recent_used_ids is None:
            recent_ids = self._load_history(str(media_type))
        else:
            recent_ids = _id_list(recent_used_ids)
        request: dict[str, Any] = {
            "media_type": str(media_type),
            "query": str(query),
            "required_tags": [str(tag) for tag in required_tags],
            "prefer_tags": [str(tag) for tag in prefer_tags],
            "asset_ids": _id_list(asset_ids),
            "orientation": str(orientation),
            "min_score": float(min_score),
            "limit": int(limit),
            "exclude_ids": _id_list(exclude_ids),
            "recent_used_ids": recent_ids,
            "cooldown_window": int(cooldown_window),
            "strict_enum": bool(strict_enum),
            "no_embed": bool(no_embed),
        }
        return self.query_request(request)

    query_vault = query

    def catalog_payload(self, *, force_refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if (
            not force_refresh
            and self._catalog_cache is not None
            and now - self._catalog_cache_at <= _CATALOG_CACHE_TTL_SEC
        ):
            return copy.deepcopy(self._catalog_cache)
        payload = self._run("catalog-enum")
        try:
            normalized = VaultEnumCatalog.model_validate(payload).model_dump(
                mode="json"
            )
        except ValidationError as exc:
            raise VaultAdapterError(
                "invalid_catalog_payload",
                str(exc),
            ) from exc
        self._catalog_cache = normalized
        self._catalog_cache_at = time.monotonic()
        return copy.deepcopy(normalized)

    def catalog_enum(self, *, force_refresh: bool = False) -> VaultEnumCatalog:
        return VaultEnumCatalog.model_validate(
            self.catalog_payload(force_refresh=force_refresh)
        )

    catalog = catalog_enum

    def record_use(
        self,
        asset_ids: Sequence[int | str] | int | str,
        *,
        media_type: str | None = None,
        media_types: Mapping[int | str, str] | None = None,
    ) -> dict[str, Any]:
        ids = _id_list(asset_ids)
        payload = self._run(
            "record-use",
            request={"asset_ids": ids},
        )
        if not payload.get("ok", False):
            raise VaultAdapterError(
                str(payload.get("error_code") or "vault_record_use_failed"),
                str(
                    payload.get("error")
                    or payload.get("message")
                    or ""
                ),
            )
        result = dict(payload)
        if "recorded_ids" not in result:
            recorded = result.get("recorded")
            if isinstance(recorded, list):
                result["recorded_ids"] = list(recorded)
        self._catalog_cache = None
        self._catalog_cache_at = 0.0
        self._record_history(
            ids,
            media_type=media_type,
            media_types=media_types,
        )
        return result

    record = record_use


def _adapter_from_kwargs(
    adapter: VaultAdapter | None,
    *,
    data_dir: Path | str | None,
    project_dir: Path | str | None,
    workspace_root: Path | str | None,
    runner: Runner | None,
) -> VaultAdapter:
    if adapter is not None:
        return adapter
    return VaultAdapter(
        data_dir=data_dir,
        project_dir=project_dir,
        workspace_root=workspace_root,
        runner=runner,
    )


def query_vault(
    media_type: str | Mapping[str, Any],
    query: str = "",
    *,
    required_tags: Sequence[str] = (),
    prefer_tags: Sequence[str] = (),
    asset_ids: Sequence[int | str] | int | str | None = None,
    orientation: str = "any",
    min_score: float = 0.0,
    limit: int = 10,
    exclude_ids: Sequence[int | str] | int | str | None = None,
    recent_used_ids: Sequence[int | str] | int | str | None = None,
    cooldown_window: int = DEFAULT_COOLDOWN_WINDOW,
    strict_enum: bool = True,
    no_embed: bool = False,
    data_dir: Path | str | None = None,
    project_dir: Path | str | None = None,
    workspace_root: Path | str | None = None,
    runner: Runner | None = None,
    adapter: VaultAdapter | None = None,
) -> dict[str, Any]:
    """Query ``vf-vault query-json`` and return its strict JSON payload."""
    client = _adapter_from_kwargs(
        adapter,
        data_dir=data_dir,
        project_dir=project_dir,
        workspace_root=workspace_root,
        runner=runner,
    )
    if isinstance(media_type, Mapping):
        request = dict(media_type)
        return client.query_request(request)
    return client.query(
        media_type,
        query,
        required_tags=required_tags,
        prefer_tags=prefer_tags,
        asset_ids=asset_ids,
        orientation=orientation,
        min_score=min_score,
        limit=limit,
        exclude_ids=exclude_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        strict_enum=strict_enum,
        no_embed=no_embed,
    )


def query_vault_request(
    request: Mapping[str, Any],
    *,
    data_dir: Path | str | None = None,
    project_dir: Path | str | None = None,
    workspace_root: Path | str | None = None,
    runner: Runner | None = None,
    adapter: VaultAdapter | None = None,
) -> dict[str, Any]:
    client = _adapter_from_kwargs(
        adapter,
        data_dir=data_dir,
        project_dir=project_dir,
        workspace_root=workspace_root,
        runner=runner,
    )
    return client.query_request(request)


def catalog_enum_payload(
    *,
    data_dir: Path | str | None = None,
    project_dir: Path | str | None = None,
    workspace_root: Path | str | None = None,
    runner: Runner | None = None,
    adapter: VaultAdapter | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    client = _adapter_from_kwargs(
        adapter,
        data_dir=data_dir,
        project_dir=project_dir,
        workspace_root=workspace_root,
        runner=runner,
    )
    return client.catalog_payload(force_refresh=force_refresh)


def catalog_enum(
    *,
    data_dir: Path | str | None = None,
    project_dir: Path | str | None = None,
    workspace_root: Path | str | None = None,
    runner: Runner | None = None,
    adapter: VaultAdapter | None = None,
    force_refresh: bool = False,
) -> VaultEnumCatalog:
    client = _adapter_from_kwargs(
        adapter,
        data_dir=data_dir,
        project_dir=project_dir,
        workspace_root=workspace_root,
        runner=runner,
    )
    return client.catalog_enum(force_refresh=force_refresh)


def record_use(
    asset_ids: Sequence[int | str] | int | str,
    *,
    media_type: str | None = None,
    media_types: Mapping[int | str, str] | None = None,
    data_dir: Path | str | None = None,
    project_dir: Path | str | None = None,
    workspace_root: Path | str | None = None,
    runner: Runner | None = None,
    adapter: VaultAdapter | None = None,
) -> dict[str, Any]:
    client = _adapter_from_kwargs(
        adapter,
        data_dir=data_dir,
        project_dir=project_dir,
        workspace_root=workspace_root,
        runner=runner,
    )
    return client.record_use(
        asset_ids,
        media_type=media_type,
        media_types=media_types,
    )


fetch_catalog_enum = catalog_enum_payload
load_catalog_enum = catalog_enum
VaultClient = VaultAdapter
query = query_vault
catalog = catalog_enum
record = record_use

__all__ = [
    "DEFAULT_COOLDOWN_WINDOW",
    "Runner",
    "VaultAdapter",
    "VaultAdapterError",
    "VaultClient",
    "catalog",
    "catalog_enum",
    "catalog_enum_payload",
    "fetch_catalog_enum",
    "load_catalog_enum",
    "query",
    "query_vault",
    "query_vault_request",
    "record",
    "record_use",
    "resolve_vault_data_dir",
    "vault_available",
    "vault_project_dir",
]
