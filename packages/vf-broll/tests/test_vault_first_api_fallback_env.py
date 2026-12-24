"""Fase 2: Vault-first com fallback automático para APIs configuradas."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image
from vf_core.env import _parse_env_file
from vf_core.video_cache import resolve_shared_media_pool

from test_vault_first_and_pip import _broll_job
from vf_broll.models import BrollPlacement
from vf_broll.pipeline import apply_broll_project
from vf_broll.providers import providers_status, search_broll

ROOT = Path(__file__).resolve().parents[3]


def _png_bytes(width: int = 1920, height: int = 1080) -> bytes:
    buffer = io.BytesIO()
    yy, xx = np.mgrid[0:height, 0:width]
    pattern = (((xx // 16 + yy // 16) % 2) * 36 - 18).astype(np.int16)
    base = np.asarray((30, 120, 200), dtype=np.int16)
    array = np.clip(base[None, None, :] + pattern[:, :, None], 0, 255).astype(
        np.uint8
    )
    Image.fromarray(array, mode="RGB").save(buffer, format="PNG")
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


def test_import_legacy_auto_is_non_destructive_and_masks_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_apis = _load_configure_apis()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
        "VF_LLM_BASE_URL",
        "VF_LLM_MODEL",
        "VF_LLM_API_KEY",
    ):
        monkeypatch.setenv(key, "")
    env_path = home / ".vf-studio" / ".env"
    env_path.parent.mkdir(parents=True)
    env_path.write_text(
        "PEXELS_API_KEY=existing-secret-9999\n",
        encoding="utf-8",
    )
    work = tmp_path / "work"
    vf_legacy = work / "Legado" / "VF_Studio" / ".env"
    br_legacy = work / "Legado" / "BRolling" / ".env"
    vf_legacy.parent.mkdir(parents=True)
    br_legacy.parent.mkdir(parents=True)
    vf_legacy.write_text(
        "PEXELS_API_KEY=legacy-secret-1234\n"
        "PIXABAY_API_KEY=pixabay-secret-5678\n"
        "OUTRA_CHAVE=nao-importar\n"
        "VF_LLM_BASE_URL=http://llm.local/v1\n",
        encoding="utf-8",
    )
    br_legacy.write_text(
        "UNSPLASH_ACCESS_KEY=unsplash-secret-7777\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(work)
    rc = configure_apis.main(["--import-legacy-auto"])
    assert rc == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["ok"] is True
    assert payload["imported_keys"] == [
        "PIXABAY_API_KEY",
        "VF_LLM_BASE_URL",
        "UNSPLASH_ACCESS_KEY",
    ]
    assert payload["skipped_existing_keys"] == ["PEXELS_API_KEY"]
    assert payload["legacy_env_detected"] is True
    assert len(payload["sources_checked"]) == 2
    assert str(vf_legacy.resolve()) in payload["sources_checked"]
    assert str(br_legacy.resolve()) in payload["sources_checked"]
    values = _parse_env_file(env_path)
    assert values["PEXELS_API_KEY"] == "existing-secret-9999"
    assert values["PIXABAY_API_KEY"] == "pixabay-secret-5678"
    assert values["UNSPLASH_ACCESS_KEY"] == "unsplash-secret-7777"
    assert values["VF_LLM_BASE_URL"] == "http://llm.local/v1"
    assert "OUTRA_CHAVE" not in values
    for secret in (
        "existing-secret-9999",
        "legacy-secret-1234",
        "pixabay-secret-5678",
        "unsplash-secret-7777",
    ):
        assert secret not in output

    clean_work = tmp_path / "clean_work"
    clean_work.mkdir()
    monkeypatch.chdir(clean_work)
    clean_env = tmp_path / "clean.env"
    clean_rc = configure_apis.main(
        ["--import-legacy-auto", "--env-file", str(clean_env)]
    )
    assert clean_rc == 0
    clean_payload = json.loads(capsys.readouterr().out)
    assert clean_payload["ok"] is True
    assert clean_payload["imported_keys"] == []
    assert clean_payload["legacy_env_detected"] is False
    assert clean_payload["sources_checked"] == []
    assert not clean_env.exists()


def test_shared_media_pool_reuses_downloaded_file_without_refetch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _user_env(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    pool_root = tmp_path / "media_pool"
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(pool_root))
    shared_dir = resolve_shared_media_pool("broll")
    assert shared_dir.resolve() == (pool_root / "broll").resolve()
    png = _png_bytes()
    calls = {"api": 0, "cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.pexels.com":
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 99,
                            "alt": "cidade compartilhada",
                            "photographer": "Editor Local",
                            "url": "https://pexels.test/foto/99",
                            "width": 1920,
                            "height": 1080,
                            "src": {"original": "https://cdn.test/shared.png"},
                        }
                    ]
                },
            )
        if request.url.host == "cdn.test":
            calls["cdn"] += 1
            return httpx.Response(200, content=png)
        return httpx.Response(404)

    kwargs = {
        "kind": "image",
        "limit": 1,
        "providers": ["pexels"],
        "transport": httpx.MockTransport(handler),
        "use_cache": False,
        "source_mode": "vault_first",
        "allow_external_fallback": True,
        "shared_cache_dir": str(shared_dir),
    }
    first, _warnings = search_broll(
        "cidade compartilhada",
        tmp_path / "first_out",
        vault_runner=_VaultRunner(results=[]),
        **kwargs,  # type: ignore[arg-type]
    )
    second, _warnings2 = search_broll(
        "cidade compartilhada",
        tmp_path / "second_out",
        vault_runner=_VaultRunner(results=[]),
        **kwargs,  # type: ignore[arg-type]
    )
    assert len(first) == 1 and len(second) == 1
    assert first[0].provider == "pexels"
    assert second[0].provider == "pexels"
    assert Path(first[0].local_path).is_file()
    assert Path(second[0].local_path).is_file()
    assert Path(second[0].local_path).name == Path(first[0].local_path).name
    assert calls["api"] == 2
    assert calls["cdn"] == 1


class _IngestVaultRunner(_VaultRunner):
    def __init__(self, *, ingest_response: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.ingest_response = ingest_response or {
            "ok": True,
            "count": 1,
            "ingested": [{"id": 1}],
        }
        self.ingest_calls: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, command: list[str], **kwargs: Any) -> dict[str, Any]:
        subcommand = command[command.index("vf-vault") + 1]
        if subcommand == "ingest-json":
            request_path = Path(command[command.index("--request-json") + 1])
            payload = json.loads(request_path.read_text(encoding="utf-8"))
            self.ingest_calls.append((list(command), payload))
            return dict(self.ingest_response)
        return super().__call__(command, **kwargs)


def _external_placement(tmp_path: Path) -> BrollPlacement:
    image = tmp_path / "pexels_external.png"
    image.write_bytes(_png_bytes(1280, 720))
    return BrollPlacement(
        asset_id="pexels_ext",
        candidate_id="pexels-image-77",
        local_path=str(image),
        kind="image",
        provider="pexels",
        title="Cidade externa",
        creator="Editor Local",
        license="Pexels License",
        source_url="https://pexels.test/foto/77",
        query="cidade externa",
        start_sec=0.5,
        end_sec=2.0,
        motion="zoom_in",
    )


def test_apply_ingest_external_to_vault_sends_inbox_payload_best_effort(
    tmp_path: Path,
) -> None:
    job_path = _broll_job(tmp_path)
    placement = _external_placement(tmp_path)
    runner = _IngestVaultRunner()
    result = apply_broll_project(
        output_dir=tmp_path / "apply_ingest",
        placements=[placement],
        job_state_path=job_path,
        vault_runner=runner,
        ingest_external_to_vault=True,
    )
    assert result.placement_count == 1
    assert Path(result.kdenlive_path).is_file()
    assert len(runner.ingest_calls) == 1
    command, payload = runner.ingest_calls[0]
    assert command[command.index("vf-vault") + 1] == "ingest-json"
    assert payload["status"] == "inbox"
    assert payload["file_path"] == str(placement.local_path)
    assert payload["media_type"] == "image"
    assert payload["source_type"] == "pexels"
    assert payload["title"] == "Cidade externa"
    assert payload["creator"] == "Editor Local"
    assert payload["source_url"] == "https://pexels.test/foto/77"
    assert not any(
        warning.startswith("vault_ingest_external_failed:")
        for warning in result.warnings
    )

    failing_runner = _IngestVaultRunner(
        ingest_response={"ok": False, "error_code": "vault_busy"}
    )
    failed = apply_broll_project(
        output_dir=tmp_path / "apply_ingest_failed",
        placements=[placement],
        job_state_path=job_path,
        vault_runner=failing_runner,
        ingest_external_to_vault=True,
    )
    assert Path(failed.kdenlive_path).is_file()
    assert len(failing_runner.ingest_calls) == 1
    assert any(
        warning.startswith("vault_ingest_external_failed:")
        and warning.endswith(":vault_busy")
        for warning in failed.warnings
    )
