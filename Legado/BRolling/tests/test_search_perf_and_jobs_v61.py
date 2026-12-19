"""Testes da Fase 3 v0.6.1: N+1 SQLite, BPM pré-limit e robustez de jobs."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from conftest import FakeEmbedder
from PIL import Image

from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRecord, AssetRepository
from broll_factory.media.sfx_synth import synthesize_sfx
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.jobs import JobManager
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _make_indexed_video(
    repo: AssetRepository,
    engine: SemanticSearchEngine,
    tmp_path: Path,
    name: str,
) -> int:
    media_path = tmp_path / f"{name}.mp4"
    media_path.write_bytes(b"fake-" + name.encode("utf-8"))
    thumb_path = tmp_path / f"{name}.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb_path, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(name.encode("utf-8")).hexdigest(),
            thumb_path=thumb_path,
            source_type="footage",
            duration_sec=2.0,
            width=1920,
            height=1080,
            title=name,
        ),
        tags=["tipo:footage"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    return record.id


def _wait_finished(manager: JobManager, job_id: str, timeout: float = 10.0) -> object:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = manager.get_job(job_id)
        if job is not None and job.status in ("completed", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError(f"job não terminou a tempo: {job_id}")


class _FakeIngestPipeline:
    def __init__(self, *, fail_slice: bool = False) -> None:
        self.fail_slice = fail_slice
        self.calls: list[dict[str, object]] = []

    def ingest_url(self, url: str, **kwargs: object) -> list[AssetRecord]:
        self.calls.append({"url": url, **kwargs})
        return []

    def ingest_entity_video(
        self, url_or_path: str, entity_slug: str = "", **kwargs: object
    ) -> list[AssetRecord]:
        self.calls.append(
            {"url_or_path": url_or_path, "entity_slug": entity_slug, **kwargs}
        )
        if self.fail_slice:
            raise RuntimeError("falha simulada no fatiamento")
        return []


# -- get_assets_by_ids / N+1 ---------------------------------------------------------------


def test_get_assets_by_ids_empty_and_chunking(tmp_path: Path) -> None:
    repo = AssetRepository(_settings(tmp_path))
    assert repo.get_assets_by_ids([]) == {}

    ids: list[int] = []
    for index in range(501):
        record = repo.create_asset(
            AssetCreate(
                file_path=tmp_path / f"bulk-{index}.mp4",
                sha256=hashlib.sha256(f"bulk-{index}".encode()).hexdigest(),
                source_type="footage",
                duration_sec=1.0,
                width=320,
                height=180,
                title=f"bulk {index}",
            ),
            tags=["tipo:footage"],
        )
        ids.append(record.id)

    loaded = repo.get_assets_by_ids([*ids, ids[0], 999999])
    assert set(loaded) == set(ids)
    assert loaded[ids[0]].tags == ["tipo:footage"]


def test_search_does_not_call_get_asset_per_hit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = AssetRepository(_settings(tmp_path))
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    ids = [
        _make_indexed_video(repo, engine, tmp_path, f"video-{index}")
        for index in range(20)
    ]

    calls = {"count": 0}
    original_get_asset = repo.get_asset

    def counting_get_asset(asset_id: int) -> AssetRecord | None:
        calls["count"] += 1
        return original_get_asset(asset_id)

    monkeypatch.setattr(repo, "get_asset", counting_get_asset)
    hits = engine.search("red", min_score=0.0, limit=20)
    assert len(hits) == 20
    assert {hit.asset_id for hit in hits} == set(ids)
    assert all(hit.asset is not None for hit in hits)
    assert calls["count"] == 0


def test_search_music_bpm_filter_before_limit(tmp_path: Path) -> None:
    repo = AssetRepository(_settings(tmp_path))
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    special_id: int | None = None
    for index in range(60):
        record = repo.create_asset(
            AssetCreate(
                file_path=tmp_path / f"track-{index}.flac",
                sha256=hashlib.sha256(f"track-{index}".encode()).hexdigest(),
                source_type="music",
                duration_sec=30.0,
                title=f"tech track {index}",
                media_type="music",
                bpm=80.0,
            ),
            tags=["music:tech", "tipo:music"],
        )
        repo.set_status(record.id, "approved")
        engine.index_asset(record.id)
    special = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "track-special.flac",
            sha256=hashlib.sha256(b"track-special").hexdigest(),
            source_type="music",
            duration_sec=30.0,
            title="tech track special",
            media_type="music",
            bpm=140.0,
        ),
        tags=["music:tech", "tipo:music"],
    )
    repo.set_status(special.id, "approved")
    engine.index_asset(special.id)
    special_id = special.id

    hits = engine.search_music("tech", min_bpm=130.0, limit=1)
    assert [hit.asset_id for hit in hits] == [special_id]


# -- jobs ------------------------------------------------------------------------------------


def test_job_slice_entity_failure_status(tmp_path: Path) -> None:
    _settings(tmp_path)
    fake = _FakeIngestPipeline(fail_slice=True)
    manager = JobManager(
        cast(IngestPipeline, fake), max_workers=1
    )
    try:
        record = manager.submit_slice_entity(
            "https://youtube.com/watch?v=x", "ana", fit_mode="blur_bg"
        )
        finished = _wait_finished(manager, record.job_id)
    finally:
        manager.shutdown(wait=True)
    assert finished.status == "failed"  # type: ignore[attr-defined]
    assert finished.errors  # type: ignore[attr-defined]
    assert fake.calls and fake.calls[0]["fit_mode"] == "blur_bg"


def test_job_ingest_urls_forwards_fit_mode(tmp_path: Path) -> None:
    _settings(tmp_path)
    fake = _FakeIngestPipeline()
    manager = JobManager(cast(IngestPipeline, fake), max_workers=1)
    try:
        record = manager.submit_ingest_urls(
            ["https://example.com/a"], fit_mode="cover"
        )
        finished = _wait_finished(manager, record.job_id)
    finally:
        manager.shutdown(wait=True)
    assert finished.status == "completed"  # type: ignore[attr-defined]
    assert fake.calls[0]["fit_mode"] == "cover"


def test_job_sfx_folder_progress_per_file(tmp_path: Path) -> None:
    _settings(tmp_path)
    folder = tmp_path / "sfx"
    folder.mkdir(parents=True, exist_ok=True)
    for preset in ("whoosh", "pop", "click"):
        synthesize_sfx(preset, folder / f"{preset}.wav")

    seen_progress: list[float] = []
    manager_ref: dict[str, JobManager] = {}
    job_ref: dict[str, str] = {}

    class FakeSfxPipeline:
        def ingest_file(self, path: Path, **kwargs: object) -> AssetRecord:
            _ = kwargs
            manager = manager_ref["manager"]
            job = manager.get_job(job_ref["job_id"])
            seen_progress.append(float(job.progress_pct) if job is not None else -1.0)
            return cast(
                AssetRecord,
                SimpleNamespace(id=len(seen_progress)),
            )

    manager = JobManager(
        cast(IngestPipeline, _FakeIngestPipeline()),
        sfx_pipeline=cast(SfxIngestPipeline, FakeSfxPipeline()),
        max_workers=1,
    )
    manager_ref["manager"] = manager
    record = manager._new_job("ingest_sfx_folder", 3)
    job_ref["job_id"] = record.job_id
    try:
        manager._run_ingest_sfx_folder(record.job_id, folder, [], False, True, 3)
    finally:
        manager.shutdown(wait=True)

    finished = manager.get_job(record.job_id)
    assert finished is not None
    assert finished.status == "completed"
    assert finished.completed == 3
    assert finished.progress_pct == 100.0
    assert finished.created_ids == [1, 2, 3]
    assert seen_progress == [0.0, 33.3, 66.7]


def test_job_sfx_folder_empty_completes(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    folder = tmp_path / "empty"
    folder.mkdir(parents=True, exist_ok=True)
    manager = JobManager(
        cast(IngestPipeline, _FakeIngestPipeline()),
        sfx_pipeline=SfxIngestPipeline(settings, repo, None),
        max_workers=1,
    )
    try:
        record = manager.submit_ingest_sfx_folder(folder)
        finished = _wait_finished(manager, record.job_id)
    finally:
        manager.shutdown(wait=True)
    assert finished.status == "completed"  # type: ignore[attr-defined]
    assert finished.progress_pct == 100.0  # type: ignore[attr-defined]
    assert finished.created_ids == []  # type: ignore[attr-defined]
    assert finished.errors == []  # type: ignore[attr-defined]


def test_job_manager_max_history_prunes_and_validates(tmp_path: Path) -> None:
    _settings(tmp_path)
    with pytest.raises(ValueError):
        JobManager(
            cast(IngestPipeline, _FakeIngestPipeline()),
            max_workers=1,
            max_history=0,
        )

    manager = JobManager(
        cast(IngestPipeline, _FakeIngestPipeline()),
        max_workers=1,
        max_history=3,
    )
    try:
        for index in range(5):
            record = manager.submit_ingest_urls([f"https://example.com/{index}"])
            _wait_finished(manager, record.job_id)
        jobs = manager.list_jobs(limit=20)
    finally:
        manager.shutdown(wait=True)
    assert len(jobs) == 3
    assert all(job.status in ("completed", "failed") for job in jobs)
