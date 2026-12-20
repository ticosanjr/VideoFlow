"""Compatibility re-exports for the shared ``vf_core.vault_client`` adapter."""

from __future__ import annotations

from vf_core import vault_client as _vault_client
from vf_core.cli_bridge import run_worker_json

DEFAULT_COOLDOWN_WINDOW = _vault_client.DEFAULT_COOLDOWN_WINDOW
Runner = _vault_client.Runner
VaultAdapter = _vault_client.VaultAdapter
VaultAdapterError = _vault_client.VaultAdapterError
VaultClient = _vault_client.VaultClient
WorkerBridgeError = _vault_client.WorkerBridgeError
catalog_enum = _vault_client.catalog_enum
catalog_enum_payload = _vault_client.catalog_enum_payload
fetch_catalog_enum = _vault_client.fetch_catalog_enum
load_catalog_enum = _vault_client.load_catalog_enum
query_vault = _vault_client.query_vault
query_vault_request = _vault_client.query_vault_request
record_use = _vault_client.record_use
resolve_vault_data_dir = _vault_client.resolve_vault_data_dir
vault_available = _vault_client.vault_available
vault_project_dir = _vault_client.vault_project_dir
query = _vault_client.query
catalog = _vault_client.catalog
record = _vault_client.record

__all__ = [
    "DEFAULT_COOLDOWN_WINDOW",
    "VaultAdapter",
    "VaultAdapterError",
    "VaultClient",
    "catalog_enum",
    "catalog_enum_payload",
    "fetch_catalog_enum",
    "load_catalog_enum",
    "query_vault",
    "query_vault_request",
    "record_use",
    "resolve_vault_data_dir",
    "vault_available",
    "vault_project_dir",
]


_vault_client._register_worker_json_resolver(lambda: run_worker_json)
