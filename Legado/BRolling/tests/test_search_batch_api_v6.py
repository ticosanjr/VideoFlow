"""Testes da Fase 4 v0.6: filtros de busca, search_batch e API REST."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import (
    BatchSearchQuery,
    SemanticSearchEngine,
)


@pytest.fixture()
def env(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, FakePipeline(repo)),
    )
    return settings, repo, engine, TestClient(app)


def _make_video(
    repo: AssetRepository,
    engine: SemanticSearchEngine,
    tmp_path: Path,
    name: str,
    color: tuple[int, int, int],
    *,
    width: int = 1920,
    height: int = 1080,
    duration: float = 10.0,
) -> int:
    media_path = tmp_path / f"{name}.mp4"
    media_path.write_bytes(b"fake-video-" + name.encode("utf-8"))
    thumb_path = tmp_path / f"{name}.png"
    Image.new("RGB", (32, 32), color).save(thumb_path, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(name.encode("utf-8")).hexdigest(),
            thumb_path=thumb_path,
            source_type="footage",
            duration_sec=duration,
            width=width,
            height=height,
            title=name,
        ),
        tags=["ent:sam-altman", "tipo:footage"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    return record.id


def _make_two_red_videos(
    repo: AssetRepository,
    engine: SemanticSearchEngine,
    tmp_path: Path,
) -> tuple[int, int, int]:
    landscape = _make_video(
        repo, engine, tmp_path, "land", (255, 0, 0), width=1920, height=1080, duration=10.0
    )
    portrait = _make_video(
        repo, engine, tmp_path, "port", (255, 0, 0), width=720, height=1280, duration=4.0
    )
    orange = _make_video(
        repo, engine, tmp_path, "orange", (255, 128, 0), width=1920, height=1080, duration=8.0
    )
    return landscape, portrait, orange


# -- engine: filtros ----------------------------------------------------------------------


def test_engine_search_filters_orientation_duration_exclude(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
    tmp_path: Path,
) -> None:
    _settings, repo, engine, _client = env
    landscape, portrait, _orange = _make_two_red_videos(repo, engine, tmp_path)

    land_hits = engine.search("red", min_score=0.0, orientation="landscape", limit=10)
    assert portrait not in [hit.asset_id for hit in land_hits]
    assert landscape in [hit.asset_id for hit in land_hits]

    port_hits = engine.search("red", min_score=0.0, orientation="portrait", limit=10)
    assert [hit.asset_id for hit in port_hits] == [portrait]

    excluded_hits = engine.search(
        "red", min_score=0.0, exclude_ids=[landscape], limit=10
    )
    assert landscape not in [hit.asset_id for hit in excluded_hits]

    long_hits = engine.search("red", min_score=0.0, min_duration_sec=5.0, limit=10)
    assert portrait not in [hit.asset_id for hit in long_hits]
    short_hits = engine.search("red", min_score=0.0, max_duration_sec=5.0, limit=10)
    assert [hit.asset_id for hit in short_hits] == [portrait]

    with pytest.raises(ValueError):
        engine.search(
            "red", min_score=0.0, min_duration_sec=10.0, max_duration_sec=5.0
        )


def test_engine_search_sfx_exclude_ids(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
    tmp_path: Path,
) -> None:
    _settings, repo, engine, _client = env
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "whoosh.wav",
            sha256=hashlib.sha256(b"sfx-whoosh").hexdigest(),
            source_type="sfx",
            duration_sec=1.0,
            title="whoosh transition",
            media_type="sfx",
        ),
        tags=["sfx:whoosh", "tipo:sfx"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    hits = engine.search_sfx("whoosh", limit=5)
    assert record.id in [hit.asset_id for hit in hits]
    excluded = engine.search_sfx("whoosh", limit=5, exclude_ids=[record.id])
    assert excluded == []


def test_engine_search_batch_no_repeat_across_slots(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
    tmp_path: Path,
) -> None:
    _settings, repo, engine, _client = env
    landscape, _portrait, orange = _make_two_red_videos(repo, engine, tmp_path)
    # landscape (vermelho puro) pontua mais que orange para a query "red".
    queries = [BatchSearchQuery(query="red", limit=1) for _ in range(3)]
    response = engine.search_batch(
        queries,
        exclude_ids=[_portrait],
        deduplicate_across_batch=True,
        default_min_score=0.0,
    )
    assert response.query_count == 3
    counts = [len(item.hits) for item in response.results]
    assert counts == [1, 1, 0]
    assert response.results[0].hits[0].asset_id == landscape
    assert response.results[1].hits[0].asset_id == orange
    assert response.claimed_ids == [landscape, orange]

    repeated = engine.search_batch(
        queries,
        exclude_ids=[_portrait],
        deduplicate_across_batch=False,
        default_min_score=0.0,
    )
    assert repeated.results[0].hits[0].asset_id == landscape
    assert repeated.results[1].hits[0].asset_id == landscape
    assert repeated.claimed_ids == []

    with pytest.raises(ValueError):
        engine.search_batch([], default_min_score=0.0)


# -- API ------------------------------------------------------------------------------------


def test_api_search_filters_and_assets_query(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
    tmp_path: Path,
) -> None:
    _settings, _repo, engine, client = env
    landscape, portrait, _orange = _make_two_red_videos(_repo, engine, tmp_path)

    response = client.post(
        "/api/search",
        json={"query": "red", "min_score": 0.0, "orientation": "portrait"},
    )
    assert response.status_code == 200
    assert [hit["asset_id"] for hit in response.json()] == [portrait]

    excluded = client.post(
        "/api/search",
        json={
            "query": "red",
            "min_score": 0.0,
            "orientation": "portrait",
            "exclude_ids": [portrait],
        },
    )
    assert excluded.json() == []

    assets = client.get("/api/assets?orientation=portrait")
    assert assets.status_code == 200
    assert [asset["id"] for asset in assets.json()] == [portrait]

    long_assets = client.get("/api/assets?min_duration_sec=5&orientation=landscape")
    long_ids = [asset["id"] for asset in long_assets.json()]
    assert landscape in long_ids
    assert portrait not in long_ids


def test_api_search_batch_no_repeat_and_errors(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
    tmp_path: Path,
) -> None:
    _settings, repo, engine, client = env
    landscape, portrait, orange = _make_two_red_videos(repo, engine, tmp_path)

    response = client.post(
        "/api/search/batch",
        json={
            "queries": ["red", "red", "red"],
            "exclude_ids": [portrait],
            "default_limit": 1,
            "default_min_score": 0.0,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["query_count"] == 3
    assert [item["count"] for item in payload["results"]] == [1, 1, 0]
    assert payload["results"][0]["hits"][0]["asset_id"] == landscape
    assert payload["results"][1]["hits"][0]["asset_id"] == orange
    assert payload["results"][2]["hits"] == []
    assert payload["claimed_ids"] == [landscape, orange]

    empty = client.post("/api/search/batch", json={"queries": []})
    assert empty.status_code == 400

    too_many = client.post(
        "/api/search/batch", json={"queries": ["red"] * 201}
    )
    assert too_many.status_code == 400

    invalid_range = client.post(
        "/api/search/batch",
        json={
            "queries": [
                {"query": "red", "min_duration_sec": 10.0, "max_duration_sec": 5.0}
            ]
        },
    )
    assert invalid_range.status_code == 400


def test_api_search_batch_requires_token_when_configured(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
    tmp_path: Path,
) -> None:
    settings, repo, engine, _client = env
    _make_two_red_videos(repo, engine, tmp_path)
    settings.api_token = "secret-token"
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, FakePipeline(repo)),
    )
    token_client = TestClient(app)
    body = {"queries": ["red"], "default_min_score": 0.0}
    unauthorized = token_client.post("/api/search/batch", json=body)
    assert unauthorized.status_code == 401
    authorized = token_client.post(
        "/api/search/batch",
        json=body,
        headers={"X-API-Key": "secret-token"},
    )
    assert authorized.status_code == 200


def test_api_patch_asset_credits(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
    tmp_path: Path,
) -> None:
    _settings, repo, engine, client = env
    landscape, _portrait, _orange = _make_two_red_videos(repo, engine, tmp_path)
    response = client.patch(
        f"/api/assets/{landscape}",
        json={
            "creator": "@ana",
            "license": "cc-by",
            "license_version": "4.0",
            "attribution_required": True,
            "peak_offset_sec": 0.25,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["creator"] == "@ana"
    assert payload["license"] == "cc-by"
    assert payload["license_version"] == "4.0"
    assert payload["attribution_required"] is True
    assert payload["peak_offset_sec"] == 0.25

    invalid = client.patch(
        f"/api/assets/{landscape}", json={"peak_offset_sec": -1.0}
    )
    assert invalid.status_code == 400


def test_api_upload_media_with_motion(
    env: tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient],
) -> None:
    _settings, _repo, _engine, client = env
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 800), (40, 90, 160)).save(buffer, format="PNG")
    response = client.post(
        "/api/upload/media",
        files={"file": ("photo.png", buffer.getvalue(), "image/png")},
        data={"tags": "ent:test", "motion": "pan_left", "fit_mode": "auto"},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["media_type"] == "video"
    assert payload["width"] == 1920
    assert payload["height"] == 1080
