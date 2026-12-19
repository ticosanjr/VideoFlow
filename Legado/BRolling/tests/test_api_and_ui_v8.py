"""Testes da Fase 5 v0.8: API de sites/sessão web e controles da UI."""

from __future__ import annotations

import time
from pathlib import Path
from typing import cast

from conftest import FakeEmbedder
from fastapi.testclient import TestClient

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.render.renderer import SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine


class _FakePipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []
        self.url_calls: list[dict[str, object]] = []

    def ingest_urls_batch(self, urls: list[str], **kwargs: object) -> BatchIngestReport:
        self.batch_calls.append({"urls": urls, **kwargs})
        return BatchIngestReport()

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.url_calls.append({"url": url, **kwargs})
        return []


def _make_client(
    tmp_path: Path,
    *,
    api_token: str | None = None,
    storage_state_path: Path | None = None,
) -> tuple[Settings, AssetRepository, _FakePipeline, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
        web_storage_state_path=storage_state_path,
    )
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake = _FakePipeline(settings, repo)
    app = create_app(settings, repo, engine, cast(IngestPipeline, fake))
    return settings, repo, fake, TestClient(app)


def _wait_job(client: TestClient, job_id: str) -> dict[str, object]:
    deadline = time.time() + 10.0
    while time.time() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        body: dict[str, object] = response.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"job não terminou a tempo: {job_id}")


def test_jobs_ingest_forwards_site_config(tmp_path: Path) -> None:
    _settings, _repo, fake, client = _make_client(tmp_path)
    response = client.post(
        "/api/jobs/ingest",
        json={
            "urls": ["https://example.com/pagina"],
            "site_config": {
                "duration_sec": 12.0,
                "camera_preset": "full_turn",
                "scroll_mode": "down_up",
                "animated": False,
            },
            "slice_long_videos": True,
            "clips_per_video": 3,
        },
    )
    assert response.status_code == 202
    job = _wait_job(client, str(response.json()["job_id"]))
    assert job["status"] == "completed"
    assert fake.url_calls
    call = fake.url_calls[0]
    site_config = cast(SiteRenderConfig, call["site_config"])
    assert site_config.duration_sec == 12.0
    assert site_config.camera_preset == "full_turn"
    assert site_config.animated is False
    assert call["slice_long_videos"] is True
    assert call["clips_per_video"] == 3


def test_ingest_endpoint_forwards_site_config(tmp_path: Path) -> None:
    _settings, _repo, fake, client = _make_client(tmp_path)
    response = client.post(
        "/api/ingest",
        json={
            "urls": ["https://example.com/pagina"],
            "site_config": {"duration_sec": 8.0, "camera_preset": "flat"},
            "slice_long_videos": True,
            "clips_per_video": 2,
        },
    )
    assert response.status_code == 200
    assert fake.batch_calls
    call = fake.batch_calls[0]
    batch_config = cast(SiteRenderConfig, call["site_config"])
    assert batch_config.duration_sec == 8.0
    assert batch_config.camera_preset == "flat"
    assert call["slice_long_videos"] is True
    assert call["clips_per_video"] == 2


def test_jobs_ingest_invalid_site_config_rejected(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    bad_duration = client.post(
        "/api/jobs/ingest",
        json={
            "urls": ["https://example.com/pagina"],
            "site_config": {"duration_sec": 0},
        },
    )
    assert bad_duration.status_code in (400, 422)
    bad_clips = client.post(
        "/api/jobs/ingest",
        json={"urls": ["https://example.com/pagina"], "clips_per_video": 100},
    )
    assert bad_clips.status_code in (400, 422)
    assert client.get("/api/jobs").json() == []


def test_web_session_status_defaults(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    response = client.get("/api/web/session-status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["browser_channel"] == ""
    assert payload["cdp_configured"] is False
    assert payload["user_data_dir_exists"] is False
    assert payload["storage_state_exists"] is False
    assert payload["headless"] is True
    assert payload["default_locale"] == "auto"
    assert payload["site_default_duration_sec"] == 10.0
    assert "web-login" in payload["hint"]


def test_web_session_status_storage_exists_and_token(tmp_path: Path) -> None:
    state_path = tmp_path / "web_session.json"
    state_path.write_text('{"cookies": [], "origins": []}', encoding="utf-8")
    _settings, _repo, _fake, client = _make_client(
        tmp_path, api_token="secret-token", storage_state_path=state_path
    )
    assert client.get("/api/web/session-status").status_code == 401
    authorized = client.get(
        "/api/web/session-status", headers={"X-API-Key": "secret-token"}
    )
    assert authorized.status_code == 200
    assert authorized.json()["storage_state_exists"] is True


def test_ui_site_controls_present(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    body = client.get("/").text
    for marker in [
        "ingest-site-duration",
        "ingest-site-camera",
        "ingest-site-scroll",
        "ingest-site-animated",
        "ingest-site-3d",
        "ingest-site-highlight",
        "ingest-slice-long",
        "ingest-clips-per-video",
        "web-session-badge",
        "Opções de Sites",
    ]:
        assert marker in body
    combined = body + client.get("/static/app.js").text
    combined_lower = combined.lower()
    for marker in ["https://cdn", "unpkg", "jsdelivr", "fonts.googleapis"]:
        assert marker not in combined_lower
    assert "innerHTML" not in client.get("/static/app.js").text
