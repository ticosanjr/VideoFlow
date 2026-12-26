"""Fase 3: B-roll real obrigatório para vídeos Dark (Vault + APIs, sem sintético)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image
from vf_core.contracts import (
    JobState,
    read_json_model,
    write_json_atomic,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

from test_vault_first_and_pip import _broll_job
from vf_broll.pipeline import (
    DARK_BROLL_INSUFFICIENT_ERROR_CODE,
    DARK_BROLL_INSUFFICIENT_FIX_HINT,
    DarkBrollInsufficientRealMediaError,
    apply_broll_project,
)
from vf_broll.providers import DARK_BROLL_INSUFFICIENT_ERROR_CODE as PROVIDER_DARK_CODE
from vf_broll.providers import DarkBrollInsufficientRealMediaError as ProviderDarkError
from vf_broll.providers import search_broll

_API_ENV_KEYS = (
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "UNSPLASH_ACCESS_KEY",
    "COVERR_API_KEY",
)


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


def _png(path: Path, width: int = 1920, height: int = 1080) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png_bytes(width, height))
    return path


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
                {
                    **json.loads(
                        request_path.read_text(encoding="utf-8")
                    ),
                    "command": list(command),
                }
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
        if subcommand == "catalog-enum":
            return {
                "tags_by_type": {
                    "video": ["tema:tech", "tipo:video"],
                    "image": ["tema:tech", "tipo:image", "tipo:synthetic"],
                    "sfx": [],
                    "music": [],
                },
                "labels": [],
                "audio_ids": {"sfx": [], "music": []},
                "updated_at_utc": "2026-12-26T00:00:00+00:00",
            }
        return {"ok": True}


def _reset_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _API_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)


def _write_user_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    keys: dict[str, str] | None = None,
) -> Path:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    env_path = home / ".vf-studio" / ".env"
    env_path.parent.mkdir(parents=True, exist_ok=True)
    values = keys or {
        "PEXELS_API_KEY": "pexels-secret-1234",
        "PIXABAY_API_KEY": "pixabay-secret-5678",
        "UNSPLASH_ACCESS_KEY": "unsplash-secret-9012",
        "COVERR_API_KEY": "coverr-secret-3456",
    }
    lines = [
        f'{key}="{value}"'
        for key, value in values.items()
    ]
    # UTF-8 BOM + quoted values must still load securely.
    env_path.write_text("\ufeff" + "\n".join(lines) + "\n", encoding="utf-8")
    return env_path


def _image_handler(
    provider: str,
    png: bytes,
    calls: dict[str, Any],
) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        calls["providers"].append(provider)
        host = request.url.host
        if provider == "pexels" and host == "api.pexels.com":
            calls["authorization"] = request.headers.get("Authorization", "")
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 771,
                            "alt": "dark tech workspace city",
                            "photographer": "Editor Real",
                            "url": "https://pexels.test/foto/771",
                            "width": 1920,
                            "height": 1080,
                            "src": {"original": "https://cdn.test/pexels.png"},
                        }
                    ]
                },
            )
        if provider == "pixabay" and host == "pixabay.com":
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 772,
                            "tags": "dark tech workspace city",
                            "user": "Editor Real",
                            "pageURL": "https://pixabay.test/foto/772",
                            "fullHDURL": "https://cdn.test/pixabay.png",
                            "imageWidth": 1920,
                            "imageHeight": 1080,
                        }
                    ]
                },
            )
        if provider == "unsplash" and host == "api.unsplash.com":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "u773",
                            "alt_description": "dark tech workspace city",
                            "width": 1920,
                            "height": 1080,
                            "urls": {"raw": "https://cdn.test/unsplash.png"},
                            "links": {
                                "html": "https://unsplash.test/foto/u773",
                                "download_location": "",
                            },
                            "user": {"name": "Editor Real"},
                        }
                    ]
                },
            )
        if host == "cdn.test":
            if request.method == "HEAD":
                return httpx.Response(200, headers={"content-length": str(len(png))})
            return httpx.Response(200, content=png)
        return httpx.Response(404, request=request)

    return handler


def test_dark_uses_approved_vault_real_media_first(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _write_user_env(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    real_image = _png(tmp_path / "dark_tech_real.png")
    calls = {"http": 0, "providers": [], "authorization": ""}
    runner = _VaultRunner(
        results=[
            {
                "asset_id": 41,
                "file_path": str(real_image.resolve()),
                "media_type": "image",
                "title": "dark tech real workspace",
                "tags": ["tema:tech", "tipo:image"],
                "license": "local_curated",
                "score": 0.94,
            }
        ]
    )
    candidates, warnings = search_broll(
        "dark tech workspace",
        tmp_path / "out_vault",
        kind="image",
        limit=1,
        providers=["pexels"],
        transport=httpx.MockTransport(_image_handler("pexels", _png_bytes(), calls)),
        source_mode="vault_first",
        reject_synthetic_media=True,
        vault_runner=runner,
    )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.provider == "vf_vault"
    assert candidate.candidate_id == "vault-41"
    assert Path(candidate.local_path) == real_image.resolve()
    assert calls["http"] == 0
    assert "broll_vault_fallback_to_external" not in warnings
    assert "dark_broll_insufficient_real_media" not in warnings


@pytest.mark.parametrize(
    ("provider", "env_key"),
    [
        ("pexels", "PEXELS_API_KEY"),
        ("pixabay", "PIXABAY_API_KEY"),
        ("unsplash", "UNSPLASH_ACCESS_KEY"),
    ],
)
def test_dark_vault_gap_falls_back_to_configured_image_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    env_key: str,
) -> None:
    _reset_api_env(monkeypatch)
    _write_user_env(
        tmp_path,
        monkeypatch,
        keys={env_key: f"{provider}-secret-key"},
    )
    monkeypatch.chdir(tmp_path)
    synthetic_image = _png(
        tmp_path / "showcase_fixtures" / "synthetic_gap.png"
    )
    calls = {"http": 0, "providers": [], "authorization": ""}
    vault_runner = _VaultRunner(
        results=[
            {
                "asset_id": 50,
                "file_path": str(synthetic_image.resolve()),
                "media_type": "image",
                "title": "Showcase Seed Photo 01",
                "tags": ["tipo:synthetic"],
                "license": "local_curated",
                "score": 0.99,
            }
        ]
    )
    candidates, warnings = search_broll(
        "dark tech workspace",
        tmp_path / f"out_{provider}",
        kind="image",
        limit=1,
        providers=[provider],
        transport=httpx.MockTransport(
            _image_handler(provider, _png_bytes(), calls)
        ),
        source_mode="vault_first",
        reject_synthetic_media=True,
        vault_runner=vault_runner,
        use_cache=False,
    )
    assert len(candidates) == 1
    assert candidates[0].provider == provider
    assert calls["http"] >= 2
    assert {provider} <= set(calls["providers"])
    assert "broll_vault_fallback_to_external" in warnings
    assert "broll_synthetic_media_blocked:vault-50" in warnings
    assert "dark_broll_insufficient_real_media" not in warnings
    for secret in ("pexels-secret-key", "pixabay-secret-key", "unsplash-secret-key"):
        assert secret not in " ".join(warnings)


def test_dark_vault_gap_falls_back_to_configured_coverr_video_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _write_user_env(
        tmp_path,
        monkeypatch,
        keys={"COVERR_API_KEY": "coverr-secret-key"},
    )
    monkeypatch.chdir(tmp_path)
    clip = tmp_path / "covered.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1280x720:d=0.8:r=15",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        timeout=120.0,
        stage="dark_real_broll_coverr_fixture",
    )
    video_bytes = clip.read_bytes()
    calls = {"http": 0, "authorization": ""}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        if request.url.host == "coverr.co":
            calls["authorization"] = request.headers.get("Authorization", "")
            return httpx.Response(
                200,
                json={
                    "videos": [
                        {
                            "id": "cov-1",
                            "title": "dark tech office real video",
                            "creator": "Editor Real",
                            "page_url": "https://coverr.test/v/1",
                            "url": "https://cdn.test/coverr.mp4",
                            "width": 1280,
                            "height": 720,
                            "duration": 0.8,
                        }
                    ]
                },
            )
        if request.url.host == "cdn.test":
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={
                        "content-length": str(len(video_bytes)),
                        "content-type": "video/mp4",
                    },
                )
            return httpx.Response(
                200,
                content=video_bytes,
                headers={"content-type": "video/mp4"},
            )
        return httpx.Response(404, request=request)

    candidates, warnings = search_broll(
        "dark tech office",
        tmp_path / "out_coverr",
        kind="video",
        limit=1,
        providers=["coverr"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        reject_synthetic_media=True,
        vault_runner=_VaultRunner(results=[]),
        use_cache=False,
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "coverr"
    assert calls["authorization"] == "Bearer coverr-secret-key"
    assert calls["http"] >= 2
    assert "coverr-secret-key" not in " ".join(warnings)


def test_dark_rejects_synthetic_generated_and_synthetic_local_media(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _write_user_env(tmp_path, monkeypatch, keys={})
    monkeypatch.chdir(tmp_path)
    synthetic_vault = _png(
        tmp_path / "generated_broll" / "vault_generated.png"
    )
    tagged_vault = _png(tmp_path / "normal_path_synthetic_tag.png")
    real_vault = _png(tmp_path / "real_dark_tech_asset.png")
    runner = _VaultRunner(
        results=[
            {
                "asset_id": 61,
                "file_path": str(synthetic_vault.resolve()),
                "media_type": "image",
                "title": "Normal title",
                "source_type": "synthetic",
                "score": 0.99,
            },
            {
                "asset_id": 62,
                "file_path": str(tagged_vault.resolve()),
                "media_type": "image",
                "title": "Normal title",
                "tags": ["tipo:synthetic"],
                "score": 0.98,
            },
            {
                "asset_id": 63,
                "file_path": str(real_vault.resolve()),
                "media_type": "image",
                "title": "dark tech real asset",
                "tags": ["tema:tech", "tipo:image"],
                "score": 0.90,
            },
        ]
    )
    candidates, warnings = search_broll(
        "dark tech",
        tmp_path / "out_reject",
        kind="image",
        limit=3,
        providers=["openverse"],
        transport=httpx.MockTransport(
            lambda request: httpx.Response(500, request=request)
        ),
        source_mode="vault_first",
        allow_external_fallback=False,
        reject_synthetic_media=True,
        vault_runner=runner,
        use_cache=False,
    )
    assert [candidate.candidate_id for candidate in candidates] == ["vault-63"]
    assert any(
        warning.startswith("broll_synthetic_media_blocked:vault-61")
        for warning in warnings
    )
    assert any(
        warning.startswith("broll_synthetic_media_blocked:vault-62")
        for warning in warnings
    )

    synthetic_dir = tmp_path / "synthetic_fixtures"
    synthetic_dir.mkdir(parents=True, exist_ok=True)
    _png(synthetic_dir / "local_fixture.png")
    local_candidates, local_warnings = search_broll(
        "dark tech local",
        tmp_path / "out_local_reject",
        kind="image",
        limit=2,
        providers=["local"],
        local_media_dir=synthetic_dir,
        source_mode="online_only",
        reject_synthetic_media=True,
        use_cache=False,
    )
    assert local_candidates == []
    assert PROVIDER_DARK_CODE in local_warnings


def test_dark_without_vault_network_or_apis_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_api_env(monkeypatch)
    _write_user_env(tmp_path, monkeypatch, keys={})
    monkeypatch.chdir(tmp_path)
    calls = {"http": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        return httpx.Response(503, request=request)

    candidates, warnings = search_broll(
        "dark tech workspace",
        tmp_path / "out_fail",
        kind="image",
        limit=1,
        providers=["openverse", "wikimedia"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        reject_synthetic_media=True,
        vault_runner=_VaultRunner(results=[]),
        use_cache=False,
    )
    assert candidates == []
    assert PROVIDER_DARK_CODE in warnings
    assert "gap_unfilled" in warnings
    assert PROVIDER_DARK_CODE == DARK_BROLL_INSUFFICIENT_ERROR_CODE
    assert (
        DARK_BROLL_INSUFFICIENT_FIX_HINT
        == ProviderDarkError.fix_hint
        == DarkBrollInsufficientRealMediaError.fix_hint
    )


def test_dark_pipeline_rejects_synthetic_and_hidden_v1_sources(
    tmp_path: Path,
) -> None:
    job_path = _broll_job(tmp_path)
    synthetic_image = _png(
        tmp_path / "synthetic_fixtures" / "dark_fake.png"
    )
    with pytest.raises(DarkBrollInsufficientRealMediaError) as synthetic_exc:
        apply_broll_project(
            output_dir=tmp_path / "out_synth",
            job_state_path=job_path,
            placements=[
                {
                    "asset_id": "synthetic_slot",
                    "candidate_id": "fixture-1",
                    "local_path": str(synthetic_image),
                    "kind": "image",
                    "start_sec": 0.0,
                    "end_sec": 4.0,
                    "motion": "static",
                }
            ],
            full_cover=True,
            generate_review_html=False,
            defer_compile=True,
            reject_synthetic_media=True,
        )
    assert synthetic_exc.value.code == DARK_BROLL_INSUFFICIENT_ERROR_CODE
    assert synthetic_exc.value.fix_hint == DARK_BROLL_INSUFFICIENT_FIX_HINT

    job = read_json_model(job_path, JobState).model_copy(
        update={"hide_v1": True}
    )
    write_json_atomic(job_path, job)
    with pytest.raises(DarkBrollInsufficientRealMediaError) as v1_exc:
        apply_broll_project(
            output_dir=tmp_path / "out_v1",
            job_state_path=job_path,
            placements=[
                {
                    "asset_id": "v1_slot",
                    "candidate_id": "v1-slice",
                    "local_path": str(job.source_video),
                    "kind": "video",
                    "start_sec": 0.0,
                    "end_sec": 4.0,
                    "motion": "static",
                }
            ],
            full_cover=True,
            generate_review_html=False,
            defer_compile=True,
            reject_synthetic_media=True,
        )
    assert v1_exc.value.code == DARK_BROLL_INSUFFICIENT_ERROR_CODE

    real_image = _png(tmp_path / "real_dark_frame.png")
    with pytest.raises(DarkBrollInsufficientRealMediaError) as gap_exc:
        apply_broll_project(
            output_dir=tmp_path / "out_gap",
            job_state_path=job_path,
            placements=[
                {
                    "asset_id": "partial_real",
                    "candidate_id": "real-1",
                    "local_path": str(real_image),
                    "kind": "image",
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                    "motion": "static",
                }
            ],
            full_cover=True,
            generate_review_html=False,
            defer_compile=True,
            reject_synthetic_media=True,
        )
    assert gap_exc.value.code == DARK_BROLL_INSUFFICIENT_ERROR_CODE

    with pytest.raises(DarkBrollInsufficientRealMediaError):
        apply_broll_project(
            output_dir=tmp_path / "out_empty",
            job_state_path=job_path,
            placements=[],
            generate_review_html=False,
            defer_compile=True,
            reject_synthetic_media=True,
        )
