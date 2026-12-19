"""Testes da Fase 6: API FastAPI, UI estática e tools MCP."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory import __version__
from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetNotFoundError, AssetRepository
from broll_factory.mcp_server import (
    configure_mcp,
    ingest_urls,
    list_entities,
    mark_broll_used,
    search_broll,
)
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


class FakeEmbedder:
    model_id = "fake-model-v1"

    def embed_image(self, image_path: Path) -> np.ndarray:
        with Image.open(Path(image_path)) as image:
            pixel = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
        assert isinstance(pixel, tuple)
        vector = np.zeros(8, dtype=np.float32)
        vector[0] = float(pixel[0]) / 255.0
        vector[1] = float(pixel[1]) / 255.0
        vector[2] = float(pixel[2]) / 255.0
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm > 0 else vector

    def embed_text(self, text: str) -> np.ndarray:
        vector = np.zeros(8, dtype=np.float32)
        lowered = text.lower()
        if "red" in lowered:
            vector[0] = 1.0
        if "green" in lowered:
            vector[1] = 1.0
        if "blue" in lowered:
            vector[2] = 1.0
        if not np.any(vector):
            vector[0] = 1.0
        norm = float(np.linalg.norm(vector))
        return (vector / norm).astype(np.float32) if norm > 0 else vector


class FakePipeline:
    def __init__(self, repo: AssetRepository) -> None:
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.calls: list[dict[str, object]] = []

    def ingest_urls_batch(
        self,
        urls: Sequence[str],
        extra_tags: Sequence[str] = (),
        alpha: bool = False,
        **kwargs: object,
    ) -> BatchIngestReport:
        _ = kwargs
        self.calls.append(
            {"urls": list(urls), "extra_tags": list(extra_tags), "alpha": bool(alpha)}
        )
        report = BatchIngestReport()
        for url in urls:
            if url.startswith("http"):
                existing = self.repo.list_assets(limit=1)
                if existing:
                    report.created.append(existing[0])
            else:
                report.errors.append((str(url), "ValueError", "url inválida"))
        return report


EnvTuple = tuple[Settings, AssetRepository, SemanticSearchEngine, FakePipeline, TestClient]


def _make_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    sha_char: str,
    color: tuple[int, int, int] = (255, 0, 0),
    tags: list[str] | None = None,
    thumb: bool = True,
) -> int:
    media_path = tmp_path / f"{name}.mp4"
    media_path.write_bytes(b"fake-video-content-" + name.encode())
    thumb_path: Path | None = None
    if thumb:
        thumb_path = tmp_path / f"{name}.png"
        Image.new("RGB", (32, 32), color).save(thumb_path, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=sha_char * 64,
            thumb_path=thumb_path,
            source_type="footage",
            duration_sec=2.0,
            width=1920,
            height=1080,
            title=name,
        ),
        tags=tags or ["ent:sam-altman", "tipo:footage"],
    )
    return record.id


@pytest.fixture()
def env(
    tmp_path: Path,
) -> EnvTuple:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake_pipeline = FakePipeline(repo)
    app = create_app(settings, repo, engine, fake_pipeline)  # type: ignore[arg-type]
    client = TestClient(app)
    return settings, repo, engine, fake_pipeline, client


# -- API ---------------------------------------------------------------------


def test_health_and_root_ui(env: EnvTuple) -> None:
    _settings, _repo, _engine, _pipe, client = env
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "version": __version__}

    root = client.get("/")
    assert root.status_code == 200
    assert "<html" in root.text.lower()
    assert "Aprovar" in root.text
    assert "Shift+D" in root.text
    assert 'id="queue"' in root.text
    assert 'id="sidebar-collection-labels"' in root.text
    assert "/api/assets" in root.text


def test_assets_list_approve_reject_tags_mark_used(
    env: EnvTuple, tmp_path: Path
) -> None:
    _settings, repo, _engine, _pipe, client = env
    first = _make_asset(repo, tmp_path, "first", "a")
    second = _make_asset(repo, tmp_path, "second", "b", tags=["ent:outra", "tipo:footage"])

    listed = client.get("/api/assets", params={"status": "inbox"})
    assert listed.status_code == 200
    assert {item["id"] for item in listed.json()} == {first, second}

    by_tag = client.get("/api/assets", params=[("tags", "ent:outra")])
    assert [item["id"] for item in by_tag.json()] == [second]

    approved = client.post(f"/api/assets/{first}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    tagged = client.put(
        f"/api/assets/{second}/tags", json={"tags": ["ent:novo", "tema:tech"]}
    )
    assert tagged.status_code == 200
    assert set(tagged.json()["tags"]) == {"ent:novo", "tema:tech"}

    coerced_tag = client.put(
        f"/api/assets/{second}/tags", json={"tags": ["invalida"]}
    )
    assert coerced_tag.status_code == 200
    assert coerced_tag.json()["tags"] == ["tema:invalida"]

    used = client.post(f"/api/assets/{second}/mark-used")
    assert used.status_code == 200
    assert used.json()["use_count"] == 1

    rejected = client.post(f"/api/assets/{second}/reject")
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    assert client.post("/api/assets/9999/approve").status_code == 404
    assert client.post("/api/assets/9999/reject").status_code == 404
    assert client.put("/api/assets/9999/tags", json={"tags": []}).status_code == 404
    assert client.post("/api/assets/9999/mark-used").status_code == 404


def test_search_endpoint(
    env: EnvTuple, tmp_path: Path
) -> None:
    _settings, repo, engine, _pipe, client = env
    red = _make_asset(repo, tmp_path, "red", "a", color=(255, 0, 0))
    blue = _make_asset(
        repo, tmp_path, "blue", "b", color=(0, 0, 255), tags=["ent:beto", "tipo:footage"]
    )
    for asset_id in (red, blue):
        repo.set_status(asset_id, "approved")
        engine.index_asset(asset_id)

    response = client.post(
        "/api/search", json={"query": "red", "limit": 5, "min_score": 0.0}
    )
    assert response.status_code == 200
    hits = response.json()
    assert hits[0]["asset_id"] == red
    assert hits[0]["score"] > hits[1]["score"]

    empty = client.post("/api/search", json={"query": "  "})
    assert empty.status_code == 400

    missing = client.post("/api/search", json={})
    assert missing.status_code == 422


def test_ingest_endpoint_delegates_to_pipeline(env: EnvTuple) -> None:
    _settings, _repo, _engine, fake_pipeline, client = env
    response = client.post(
        "/api/ingest",
        json={
            "urls": ["https://example.com/a", "bad-url"],
            "extra_tags": ["ent:api"],
            "alpha": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["errors"][0][0] == "bad-url"
    assert fake_pipeline.calls[0]["urls"] == ["https://example.com/a", "bad-url"]
    assert fake_pipeline.calls[0]["extra_tags"] == ["ent:api"]
    assert fake_pipeline.calls[0]["alpha"] is True


def test_media_and_thumb_endpoints(env: EnvTuple, tmp_path: Path) -> None:
    _settings, repo, _engine, _pipe, client = env
    asset_id = _make_asset(repo, tmp_path, "media", "a")
    record = repo.get_asset(asset_id)
    assert record is not None

    media = client.get(f"/media/{asset_id}")
    assert media.status_code == 200
    assert media.content.startswith(b"fake-video-content")

    ranged = client.get(f"/media/{asset_id}", headers={"Range": "bytes=0-3"})
    assert ranged.status_code in (200, 206)

    thumb = client.get(f"/thumbs/{asset_id}")
    assert thumb.status_code == 200
    assert thumb.headers.get("content-type", "").startswith("image/")

    assert client.get("/media/9999").status_code == 404
    assert client.get("/thumbs/9999").status_code == 404

    no_thumb = _make_asset(repo, tmp_path, "nothumb", "c", thumb=False)
    assert client.get(f"/thumbs/{no_thumb}").status_code == 404


def test_reject_delete_file_removes_record_and_files(
    env: EnvTuple, tmp_path: Path
) -> None:
    _settings, repo, _engine, _pipe, client = env
    asset_id = _make_asset(repo, tmp_path, "delete-me", "d")
    record = repo.get_asset(asset_id)
    assert record is not None
    media_path = Path(record.file_path)
    thumb_path = Path(record.thumb_path) if record.thumb_path else None
    assert media_path.exists()

    response = client.post(f"/api/assets/{asset_id}/reject?delete_file=true")
    assert response.status_code == 200
    assert repo.get_asset(asset_id) is None
    assert not media_path.exists()
    assert thumb_path is not None and not thumb_path.exists()
    assert client.get(f"/media/{asset_id}").status_code == 404


# -- MCP ---------------------------------------------------------------------


def test_mcp_tools(env: EnvTuple, tmp_path: Path) -> None:
    settings, repo, engine, fake_pipeline, _client = env
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, fake_pipeline),
        embedder=FakeEmbedder(),
    )
    approved = _make_asset(
        repo, tmp_path, "approved", "a", tags=["ent:sam-altman", "tipo:footage"]
    )
    inbox = _make_asset(
        repo, tmp_path, "inbox", "b", tags=["ent:sam-altman", "tipo:footage"]
    )
    rejected = _make_asset(
        repo, tmp_path, "rejected", "c", tags=["ent:zzz", "tipo:footage"]
    )
    repo.set_status(approved, "approved")
    repo.set_status(rejected, "rejected")
    for asset_id in (approved, inbox, rejected):
        engine.index_asset(asset_id)

    hits = search_broll("red")
    hit_ids = [int(str(hit["id"])) for hit in hits]
    assert approved in hit_ids
    assert inbox not in hit_ids
    assert rejected not in hit_ids
    assert str(hits[0]["file_path"]).endswith(".mp4")
    assert "ent:sam-altman" in cast(list[str], hits[0]["tags"])

    used = mark_broll_used(approved)
    assert used["id"] == approved
    assert used["use_count"] == 1
    with pytest.raises(AssetNotFoundError):
        mark_broll_used(9999)

    entities = list_entities()
    assert entities == sorted(entities)
    assert "ent:sam-altman" in entities
    assert "ent:zzz" in entities

    report = ingest_urls(
        ["https://example.com/x", "bad"], extra_tags=["ent:mcp"], alpha=False
    )
    assert report["errors"]
    assert fake_pipeline.calls[-1]["extra_tags"] == ["ent:mcp"]
