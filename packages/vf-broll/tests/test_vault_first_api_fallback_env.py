"""Fase 2: Vault-first com fallback automático para APIs configuradas."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image
from vf_core.env import _parse_env_file

from vf_broll.providers import providers_status, search_broll

ROOT = Path(__file__).resolve().parents[3]


def _png_bytes(width: int = 1920, height: int = 1080) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (30, 120, 200)).save(
        buffer,
        format="PNG",
    )
    return buffer.getvalue()


class _VaultRunner:
    def __init__(
        self,
        *,
        results: list[dict[str, Any]] | None = None,
        error_code: str = "",
    ) -> None:
        self.results = list(results or [])
        self.error_code = error_code
        self.requests: list[dict[str, Any]] = []

    def __call__(self, command: list[str], **_kwargs: Any) -> dict[str, Any]:
        subcommand = command[command.index("vf-vault") + 1]
        if subcommand == "query-json":
            request_path = Path(command[command.index("--request-json") + 1])
            self.requests.append(
                json.loads(request_path.read_text(encoding="utf-8"))
            )
            if self.error_code:
                return {
                    "ok": False,
                    "error_code": self.error_code,
                    "error": self.error_code,
                }
            return {
                "ok": True,
                "results": list(self.results),
                "items": list(self.results),
                "assets": list(self.results),
            }
        if subcommand == "record-use":
            return {"ok": True, "recorded": [], "missing": []}
        return {"ok": True}


def _reset_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
    ):
        monkeypatch.delenv(key, raising=False)


def _user_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    env_path = home / ".vf-studio" / ".env"
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text(
        "PEXELS_API_KEY=pexels-secret-key-1234\n",
        encoding="utf-8",
    )
    return env_path


def _pexels_handler(calls: dict[str, Any]) -> Any:
    png = _png_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        if request.url.host == "api.pexels.com":
            calls["authorization"] = request.headers.get("Authorization", "")
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 77,
                            "alt": "cidade movimentada",
                            "photographer": "Editor Local",
                            "url": "https://pexels.test/foto/77",
                            "width": 1920,
                            "height": 1080,
                            "src": {
                                "original": "https://cdn.test/cidade.png"
                            },
                        }
                    ]
                },
            )
        if request.url.host == "cdn.test":
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={"content-length": str(len(png))},
                )
            return httpx.Response(200, content=png)
        return httpx.Response(404)

    return handler


def test_vault_hit_never_calls_http_with_default_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _user_env(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    image = tmp_path / "cidade.png"
    image.write_bytes(_png_bytes(1920, 1080))
    calls = {"http": 0, "authorization": ""}
    runner = _VaultRunner(
        results=[
            {
                "asset_id": 7,
                "file_path": str(image.resolve()),
                "media_type": "image",
                "title": "Cidade",
                "duration_ms": 0,
                "tags": ["tema:tech"],
                "license": "local_curated",
                "score": 0.91,
            }
        ]
    )
    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["pexels"],
        transport=httpx.MockTransport(_pexels_handler(calls)),
        vault_runner=runner,
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "vf_vault"
    assert calls["http"] == 0
    assert "broll_vault_fallback_to_external" not in warnings


def test_vault_empty_auto_fallback_reads_user_env_and_uses_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _user_env(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert providers_status()["pexels"]["configured"] is True
    calls = {"http": 0, "authorization": ""}
    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["pexels"],
        transport=httpx.MockTransport(_pexels_handler(calls)),
        vault_runner=_VaultRunner(results=[]),
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "pexels"
    assert calls["http"] >= 2
    assert calls["authorization"] == "pexels-secret-key-1234"
    assert "broll_vault_fallback_to_external" in warnings
    assert "gap_unfilled" not in warnings


def test_vault_below_min_score_or_unavailable_falls_back_externally(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _user_env(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    image = tmp_path / "low.png"
    image.write_bytes(_png_bytes(1920, 1080))
    low_score_runner = _VaultRunner(
        results=[
            {
                "asset_id": 9,
                "file_path": str(image.resolve()),
                "media_type": "image",
                "title": "Cidade",
                "score": 0.05,
                "license": "local_curated",
            }
        ]
    )
    calls = {"http": 0, "authorization": ""}
    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out-low",
        kind="image",
        limit=1,
        providers=["pexels"],
        transport=httpx.MockTransport(_pexels_handler(calls)),
        vault_runner=low_score_runner,
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "pexels"
    assert candidates[0].asset_id == 0
    assert "broll_vault_fallback_to_external" in warnings

    calls_unavailable = {"http": 0, "authorization": ""}
    fallback, unavailable_warnings = search_broll(
        "cidade",
        tmp_path / "out-unavailable",
        kind="image",
        limit=1,
        providers=["pexels"],
        transport=httpx.MockTransport(
            _pexels_handler(calls_unavailable)
        ),
        vault_runner=_VaultRunner(
            error_code="vault_not_initialized",
        ),
    )
    assert len(fallback) == 1
    assert fallback[0].provider == "pexels"
    assert "broll_vault_unavailable_fallback_external" in (
        unavailable_warnings
    )


def test_vault_only_or_explicit_no_fallback_blocks_http(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _user_env(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    calls = {"http": 0, "authorization": ""}
    blocked, blocked_warnings = search_broll(
        "cidade",
        tmp_path / "blocked",
        kind="image",
        limit=1,
        providers=["pexels"],
        transport=httpx.MockTransport(_pexels_handler(calls)),
        source_mode="vault_first",
        allow_external_fallback=False,
        vault_runner=_VaultRunner(results=[]),
    )
    assert blocked == []
    assert calls["http"] == 0
    assert "gap_unfilled" in blocked_warnings

    vault_only, only_warnings = search_broll(
        "cidade",
        tmp_path / "vault_only",
        kind="image",
        limit=1,
        providers=["pexels"],
        transport=httpx.MockTransport(_pexels_handler(calls)),
        source_mode="vault_only",
        vault_runner=_VaultRunner(results=[]),
    )
    assert vault_only == []
    assert calls["http"] == 0
    assert "vault_empty_no_fallback" in only_warnings
    assert "gap_unfilled" in only_warnings


def _load_configure_apis() -> Any:
    path = ROOT / "tools" / "configure_apis.py"
    spec = importlib.util.spec_from_file_location(
        "vf_configure_apis_phase2_test",
        path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_import_legacy_preserves_existing_and_masks_values(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_apis = _load_configure_apis()
    legacy = tmp_path / "legacy.env"
    legacy.write_text(
        "PEXELS_API_KEY=legacy-secret-1234\n"
        "PIXABAY_API_KEY=pixabay-secret-5678\n",
        encoding="utf-8",
    )
    user_env = tmp_path / "user.env"
    user_env.write_text(
        "PEXELS_API_KEY=existing-secret-9999\n",
        encoding="utf-8",
    )
    rc = configure_apis.main(
        [
            "--import-legacy",
            str(legacy),
            "--env-file",
            str(user_env),
        ]
    )
    assert rc == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["ok"] is True
    assert payload["imported"] == ["PIXABAY_API_KEY"]
    assert payload["skipped"] == ["PEXELS_API_KEY"]
    assert "legacy-secret-1234" not in output
    assert "pixabay-secret-5678" not in output
    assert "existing-secret-9999" not in output
    values = _parse_env_file(user_env)
    assert values["PEXELS_API_KEY"] == "existing-secret-9999"
    assert values["PIXABAY_API_KEY"] == "pixabay-secret-5678"

    missing_rc = configure_apis.main(
        [
            "--import-legacy",
            str(tmp_path / "missing.env"),
            "--env-file",
            str(user_env),
        ]
    )
    assert missing_rc == 0
    missing_payload = json.loads(capsys.readouterr().out)
    assert missing_payload == {
        "ok": True,
        "imported": [],
        "skipped_reason": "legacy_env_not_found",
    }
