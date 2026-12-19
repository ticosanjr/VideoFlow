"""Testes da Fase 4 v0.9: API de preview/cancel/logs e WebUI aprimorada."""

from __future__ import annotations

import hashlib
import threading
import time
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any, cast

from conftest import FakeEmbedder
from fastapi.testclient import TestClient

from broll_factory.api.server import create_app
from broll_factory.cancellation import check_cancelled
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.logging_utils import LogStore
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


class _FakePipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []
        self.url_calls: list[dict[str, object]] = []
        self._counter = 0
        self._lock = threading.Lock()

    def ingest_urls_batch(self, urls: list[str], **kwargs: object) -> BatchIngestReport:
        self.batch_calls.append({"urls": urls, **kwargs})
        return BatchIngestReport()

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.url_calls.append({"url": url, **kwargs})
        cancel_event = kwargs.get("cancel_event")
        assert isinstance(cancel_event, (threading.Event, type(None)))
        time.sleep(0.05)
        check_cancelled(cancel_event, "fake_pipeline_api")
        with self._lock:
            self._counter += 1
            counter = self._counter
        media_dir = self.settings.media_dir or (self.settings.data_dir / "media")
        media_dir.mkdir(parents=True, exist_ok=True)
        media_path = media_dir / f"api-fake-{counter}.mp4"
        payload = f"api-fake-{counter}-{url}".encode()
        media_path.write_bytes(payload)
        record = self.repo.create_asset(
            AssetCreate(
                file_path=media_path,
                sha256=hashlib.sha256(payload).hexdigest(),
                source_url=url,
                source_type="website",
                duration_sec=1.0,
                width=320,
                height=180,
            )
        )
        return [record]


def _make_client(
    tmp_path: Path,
    *,
    api_token: str | None = None,
) -> tuple[Settings, AssetRepository, _FakePipeline, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
    )
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake = _FakePipeline(settings, repo)
    app = create_app(settings, repo, engine, cast(IngestPipeline, fake))
    return settings, repo, fake, TestClient(app)


def _log_store(client: TestClient) -> LogStore:
    app_any: Any = client.app
    return cast(LogStore, app_any.state.log_store)


def _wait_job(client: TestClient, job_id: str, status: str) -> dict[str, object]:
    deadline = time.time() + 15.0
    while time.time() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        body: dict[str, object] = response.json()
        if body["status"] == status:
            return body
        time.sleep(0.03)
    raise AssertionError(f"job {job_id} não atingiu status {status}")


def _wait_completed_at_least(
    client: TestClient, job_id: str, minimum: int
) -> dict[str, object]:
    deadline = time.time() + 15.0
    while time.time() < deadline:
        body: dict[str, object] = client.get(f"/api/jobs/{job_id}").json()
        if int(str(body["completed"])) >= minimum and body["status"] == "running":
            return body
        time.sleep(0.03)
    raise AssertionError(f"job {job_id} não atingiu {minimum} itens")


# -- preview-urls ------------------------------------------------------------------


def test_preview_urls_animated_static_and_empty(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    urls = [
        "https://example.com/pagina#:~:text=Trecho%20um",
        "https://example.com/pagina#:~:text=Trecho%20dois",
        "https://www.youtube.com/watch?v=abc123",
        "not-a-url",
    ]
    animated = client.post(
        "/api/ingest/preview-urls",
        json={
            "urls": urls,
            "site_config": {"dedup_mode": "static_anchors_only"},
        },
    )
    assert animated.status_code == 200
    plan = animated.json()
    assert plan["total_urls"] == 4
    assert plan["invalid_count"] == 1
    by_kind = {group["kind"]: group for group in plan["groups"]}
    assert by_kind["video"]["total"] == 1
    assert by_kind["website"]["to_create"] == 1
    assert by_kind["website"]["dedup_in_batch"] == 1

    static = client.post(
        "/api/ingest/preview-urls",
        json={
            "urls": urls,
            "site_config": {
                "animated": False,
                "camera_preset": "static",
                "dedup_mode": "static_anchors_only",
            },
        },
    )
    assert static.status_code == 200
    static_plan = static.json()
    static_by_kind = {group["kind"]: group for group in static_plan["groups"]}
    assert static_by_kind["website"]["to_create"] == 2
    assert static_plan["is_static_anchored_mode"] is True

    empty = client.post("/api/ingest/preview-urls", json={"urls": []})
    assert empty.status_code == 400


def test_preview_urls_reuse_from_db(tmp_path: Path) -> None:
    _settings, repo, _fake, client = _make_client(tmp_path)
    media_path = tmp_path / "existing.mp4"
    media_path.write_bytes(b"existing")
    repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(b"existing-page").hexdigest(),
            canonical_url="https://example.com/pagina",
            anchor_key="",
            source_type="website",
            duration_sec=1.0,
            width=320,
            height=180,
        )
    )
    response = client.post(
        "/api/ingest/preview-urls",
        json={
            "urls": ["https://example.com/pagina#:~:text=Trecho"],
            "site_config": {"dedup_mode": "static_anchors_only"},
        },
    )
    assert response.status_code == 200
    plan = response.json()
    assert plan["to_reuse_db"] == 1
    assert plan["to_create"] == 0


# -- cancelamento de jobs -----------------------------------------------------------


def test_cancel_job_endpoint_running_and_missing(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    missing = client.post("/api/jobs/nao-existe/cancel")
    assert missing.status_code == 404

    submitted = client.post(
        "/api/jobs/ingest",
        json={"urls": [f"https://example.com/item-{i}" for i in range(20)]},
    )
    assert submitted.status_code == 202
    job_id = str(submitted.json()["job_id"])
    _wait_completed_at_least(client, job_id, 1)
    cancelled = client.post(f"/api/jobs/{job_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] in ("cancelling", "cancelled")
    assert cancelled.json()["cancel_requested"] is True
    final = _wait_job(client, job_id, "cancelled")
    assert int(str(final["completed"])) < 20
    assert final["current_stage"] == "cancelado"


# -- logs + exportação ---------------------------------------------------------------


def test_logs_query_export_and_clear(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    store = _log_store(client)
    store.record(
        "INFO",
        "test.api",
        "evento_info",
        "mensagem um",
        job_id="job-x",
        details={"api_token": "segredo-real"},
    )
    store.record(
        "ERROR", "test.api", "evento_erro", "mensagem dois", job_id="job-y"
    )

    all_logs = client.get("/api/logs")
    assert all_logs.status_code == 200
    events = [entry["event"] for entry in all_logs.json()]
    assert "evento_info" in events
    assert "evento_erro" in events

    by_job = client.get("/api/logs?job_id=job-x").json()
    assert [entry["event"] for entry in by_job] == ["evento_info"]
    by_level = client.get("/api/logs?level=ERROR").json()
    assert [entry["event"] for entry in by_level] == ["evento_erro"]
    by_text = client.get("/api/logs?q=MENSAGEM%20DOIS").json()
    assert [entry["event"] for entry in by_text] == ["evento_erro"]

    jsonl = client.get("/api/logs/export?format=jsonl")
    assert jsonl.status_code == 200
    assert "broll-factory.jsonl" in jsonl.headers["content-disposition"]
    assert "evento_info" in jsonl.text
    assert "segredo-real" not in jsonl.text

    txt = client.get("/api/logs/export?format=txt")
    assert txt.status_code == 200
    assert "evento_erro" in txt.text

    bundle = client.get("/api/logs/export?format=zip&include_doctor=true")
    assert bundle.status_code == 200
    assert "broll-factory-debug.zip" in bundle.headers["content-disposition"]
    with zipfile.ZipFile(BytesIO(bundle.content)) as archive:
        names = archive.namelist()
        assert "broll-factory.jsonl" in names
        assert "broll-factory.txt" in names
        assert "stats.json" in names
        assert "jobs.json" in names
        assert "doctor.json" in names
        for name in names:
            assert "segredo-real" not in archive.read(name).decode(
                "utf-8", errors="replace"
            )

    no_doctor = client.get("/api/logs/export?format=zip&include_doctor=false")
    with zipfile.ZipFile(BytesIO(no_doctor.content)) as archive:
        assert "doctor.json" not in archive.namelist()

    bad_format = client.get("/api/logs/export?format=exe")
    assert bad_format.status_code == 400

    cleared = client.delete("/api/logs")
    assert cleared.status_code == 200
    assert int(str(cleared.json()["cleared"])) >= 2
    after = client.get("/api/logs?job_id=job-x").json()
    assert after == []


def test_logs_and_preview_require_token(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(
        tmp_path, api_token="secret-token"
    )
    assert client.get("/api/logs").status_code == 401
    assert (
        client.post(
            "/api/ingest/preview-urls", json={"urls": ["https://example.com/x"]}
        ).status_code
        == 401
    )
    assert client.post("/api/jobs/whatever/cancel").status_code == 401
    authorized = client.get(
        "/api/logs", headers={"X-API-Key": "secret-token"}
    )
    assert authorized.status_code == 200


# -- marcadores da WebUI ---------------------------------------------------------------


def test_ui_v9_controls_present(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    body = client.get("/").text
    for marker in [
        "ingest-group-btn",
        "ingest-groups",
        "ingest-site-window-fit",
        'value="gentle_orbit" selected',
        'value="down" selected',
        'value="adaptive" selected',
        'value="8"',
        "job-cancel-btn",
        "job-progress-meta",
        "logs-level",
        "logs-job-id",
        "logs-q",
        "logs-refresh",
        "logs-export-jsonl",
        "logs-export-txt",
        "logs-export-zip",
        "logs-clear",
        "logs-viewer",
        "Logs &amp; Debug (Exportar)",
        "Analisar &amp; Pré-visualizar Links",
    ]:
        assert marker in body

    app_js = client.get("/static/app.js").text
    helpers_js = client.get("/static/ui_helpers.js").text
    combined = body + app_js + helpers_js
    combined_lower = combined.lower()
    for marker in ["https://cdn", "unpkg", "jsdelivr", "fonts.googleapis"]:
        assert marker not in combined_lower
    assert "innerHTML" not in app_js
    assert "innerHTML" not in helpers_js
    assert "/api/ingest/preview-urls" in app_js
    assert "/api/logs/export" in app_js
    assert "job-cancel-btn" in helpers_js
    assert "Cancelando..." in helpers_js
    assert "window_fit" in app_js
