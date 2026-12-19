"""Testes da Fase 5 v0.4: fila de jobs e aprovação em lote."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder
from fastapi.testclient import TestClient

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRecord, AssetRepository
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.jobs import JobManager
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


class FakeIngestPipeline:
    """Pipeline fake: cria assets reais no repo por URL (erro se 'bad' no texto)."""

    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.counter = 0

    def _create(self, status: str = "inbox") -> AssetRecord:
        self.counter += 1
        media = self.settings.media_dir or (self.settings.data_dir / "media")
        media.mkdir(parents=True, exist_ok=True)
        media_path = media / f"job-{self.counter}.mp4"
        media_path.write_bytes(f"job-{self.counter}".encode())
        digest = hashlib.sha256(f"job-{self.counter}".encode()).hexdigest()
        return self.repo.create_asset(
            AssetCreate(
                file_path=media_path,
                sha256=digest,
                source_type="footage",
                duration_sec=1.0,
                width=320,
                height=180,
                status=status,  # type: ignore[arg-type]
            ),
            tags=["tipo:footage"],
        )

    def ingest_url(
        self,
        url: str,
        extra_tags: Sequence[str] = (),
        alpha: bool = False,
        include_ken_burns: bool = False,
        **kwargs: object,
    ) -> list[AssetRecord]:
        _ = (extra_tags, alpha, include_ken_burns, kwargs)
        if "bad" in url:
            raise ValueError("url inválida (fake)")
        return [self._create()]

    def ingest_entity_video(
        self,
        url_or_path: str,
        entity_slug: str,
        max_clips: int = 30,
        auto_approve: bool = False,
        **kwargs: object,
    ) -> list[AssetRecord]:
        _ = (url_or_path, entity_slug, max_clips, kwargs)
        return [self._create(status="approved" if auto_approve else "inbox")]


def _make_app(tmp_path: Path) -> tuple[Settings, AssetRepository, TestClient]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake_pipeline = FakeIngestPipeline(settings, repo)
    sfx_pipeline = SfxIngestPipeline(settings, repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, fake_pipeline),
        sfx_pipeline=sfx_pipeline,
    )
    return settings, repo, TestClient(app)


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


def _repo_asset(repo: AssetRepository, tmp_path: Path, name: str, sha_char: str) -> int:
    media = tmp_path / f"{name}.mp4"
    media.write_bytes(b"media-" + name.encode())
    thumb = tmp_path / f"{name}.png"
    thumb.write_bytes(b"thumb-" + name.encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=media,
            sha256=sha_char * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=1.0,
            width=320,
            height=180,
            title=name,
        ),
        tags=["tipo:footage"],
    )
    return record.id


# -- JobManager direto ---------------------------------------------------------------


def test_job_manager_validation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    repo = AssetRepository(settings)
    fake = FakeIngestPipeline(settings, repo)
    with pytest.raises(ValueError):
        JobManager(cast(IngestPipeline, fake), max_workers=0)
    with pytest.raises(ValueError):
        JobManager(cast(IngestPipeline, fake), max_workers=5)

    manager = JobManager(cast(IngestPipeline, fake))
    try:
        with pytest.raises(ValueError):
            manager.submit_ingest_urls([])
        with pytest.raises(ValueError):
            manager.submit_ingest_urls(["https://example.com/a"], extra_tags=["bad"])
        with pytest.raises(ValueError):
            manager.submit_slice_entity("https://example.com/a", "Bad Slug")
        assert manager.get_job("nao-existe") is None
        assert manager.list_jobs(limit=5) == []
    finally:
        manager.shutdown(wait=True)


# -- endpoints de jobs -------------------------------------------------------------------


def test_jobs_ingest_partial_completion(tmp_path: Path) -> None:
    _settings, _repo, client = _make_app(tmp_path)
    try:
        response = client.post(
            "/api/jobs/ingest",
            json={
                "urls": [
                    "https://example.com/good-1",
                    "https://example.com/bad",
                    "https://example.com/good-2",
                ]
            },
        )
        assert response.status_code == 202
        job = response.json()
        assert job["status"] in ("queued", "running", "completed")
        finished = _wait_job(client, str(job["job_id"]))
        assert finished["status"] == "completed"
        assert finished["total"] == 3
        assert finished["completed"] == 3
        assert finished["progress_pct"] == 100.0
        created_ids = cast(list[int], finished["created_ids"])
        job_errors = cast(list[list[str]], finished["errors"])
        assert len(created_ids) == 2
        assert len(job_errors) == 1
        assert job_errors[0][0] == "https://example.com/bad"
        assert job_errors[0][1] == "ValueError"

        listing = client.get("/api/jobs?limit=5")
        assert listing.status_code == 200
        assert any(item["job_id"] == job["job_id"] for item in listing.json())
    finally:
        client.close()


def test_jobs_ingest_validation(tmp_path: Path) -> None:
    _s, _r, client = _make_app(tmp_path)
    try:
        assert client.post("/api/jobs/ingest", json={"urls": []}).status_code == 400
        bad_tag = client.post(
            "/api/jobs/ingest",
            json={"urls": ["https://example.com/a"], "extra_tags": ["invalida"]},
        )
        assert bad_tag.status_code == 400
        assert client.get("/api/jobs/nao-existe").status_code == 404
    finally:
        client.close()


def test_jobs_slice_entity(tmp_path: Path) -> None:
    _s, _r, client = _make_app(tmp_path)
    try:
        bad = client.post(
            "/api/jobs/slice-entity",
            json={"url_or_path": "https://example.com/v", "entity_slug": "Bad Slug"},
        )
        assert bad.status_code == 400

        ok = client.post(
            "/api/jobs/slice-entity",
            json={
                "url_or_path": "https://youtube.com/watch?v=entity",
                "entity_slug": "sam-altman",
            },
        )
        assert ok.status_code == 202
        finished = _wait_job(client, str(ok.json()["job_id"]))
        assert finished["status"] == "completed"
        assert len(cast(list[int], finished["created_ids"])) == 1
    finally:
        client.close()


# -- batch status -------------------------------------------------------------------------


def test_batch_status_approve_and_missing(tmp_path: Path) -> None:
    _s, repo, client = _make_app(tmp_path)
    try:
        first = _repo_asset(repo, tmp_path, "first", "a")
        second = _repo_asset(repo, tmp_path, "second", "b")
        response = client.post(
            "/api/assets/batch-status",
            json={"asset_ids": [first, second, 9999], "status": "approved"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["updated"] == [first, second]
        assert body["missing"] == [9999]
        got = repo.get_asset(first)
        assert got is not None and got.status == "approved"

        empty = client.post(
            "/api/assets/batch-status",
            json={"asset_ids": [], "status": "approved"},
        )
        assert empty.status_code == 400
    finally:
        client.close()


def test_batch_status_reject_delete_files(tmp_path: Path) -> None:
    _s, repo, client = _make_app(tmp_path)
    try:
        asset_id = _repo_asset(repo, tmp_path, "delete-me", "c")
        record = repo.get_asset(asset_id)
        assert record is not None
        media_path = Path(record.file_path)
        thumb_path = Path(record.thumb_path) if record.thumb_path else None
        assert media_path.exists()

        response = client.post(
            "/api/assets/batch-status",
            json={
                "asset_ids": [asset_id],
                "status": "rejected",
                "delete_files": True,
            },
        )
        assert response.status_code == 200
        assert response.json()["updated"] == [asset_id]
        assert repo.get_asset(asset_id) is None
        assert not media_path.exists()
        assert thumb_path is not None and not thumb_path.exists()
    finally:
        client.close()


def test_root_ui_has_jobs_progress_and_batch_controls(tmp_path: Path) -> None:
    _s, _r, client = _make_app(tmp_path)
    try:
        body = client.get("/").text
    finally:
        client.close()
    assert "job-progress-bar" in body
    assert "/api/jobs/ingest" in body
    assert "/api/assets/batch-status" in body
    assert "Aprovar Selecionados" in body
    assert "Rejeitar Selecionados" in body
    assert "batch-select" in body
