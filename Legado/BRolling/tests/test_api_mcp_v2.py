"""Testes da Fase 5 v0.2: endpoints novos, UI manual e MCP v2."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.mcp_server import (
    configure_mcp,
    match_script_brolls,
    search_broll,
)
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine

EnvTuple = tuple[Settings, AssetRepository, SemanticSearchEngine, FakePipeline, TestClient]


@pytest.fixture()
def env(tmp_path: Path) -> EnvTuple:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake_pipeline = FakePipeline()
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, fake_pipeline),
    )
    return settings, repo, engine, fake_pipeline, TestClient(app)


def _asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    color: tuple[int, int, int],
    sha_char: str,
    tags: list[str],
) -> int:
    thumb = tmp_path / f"{name}.png"
    Image.new("RGB", (32, 32), color).save(thumb, format="PNG")
    media = tmp_path / f"{name}.mp4"
    media.write_bytes(b"fake-" + name.encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=media,
            sha256=sha_char * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=2.0,
            width=1920,
            height=1080,
            title=name,
        ),
        tags=tags,
    )
    repo.set_status(record.id, "approved")
    return record.id


SRT_SAMPLE = (
    "1\n00:00:01,000 --> 00:00:03,500\nred car driving\n\n"
    "2\n00:00:04,000 --> 00:00:05,250\nred car driving\n"
)


# -- doctor / health / UI ------------------------------------------------------


def test_doctor_endpoint(env: EnvTuple) -> None:
    _settings, _repo, _engine, _pipe, client = env
    response = client.get("/api/doctor")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["ok"], bool)
    names = [check["name"] for check in body["checks"]]
    assert names[0] == "python_version"
    assert "sqlite_db" in names
    assert "torch_cuda" in names


def test_root_ui_has_manual_creation_section(env: EnvTuple) -> None:
    _s, _r, _e, _p, client = env
    body = client.get("/").text
    assert "Criar Manual (Tweet / Headline)" in body
    assert "Preview PNG" in body
    assert "/api/preview/tweet" in body
    assert "/api/ingest/manual-tweet" in body
    assert "/api/ingest/headline" in body


# -- search híbrida ------------------------------------------------------------


def test_search_endpoint_min_score_and_prefer_tags(
    env: EnvTuple, tmp_path: Path
) -> None:
    _s, repo, engine, _p, client = env
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    blue = _asset(repo, tmp_path, "blue", (0, 0, 255), "b", ["ent:beto"])
    engine.index_asset(red)
    engine.index_asset(blue)

    response = client.post(
        "/api/search",
        json={
            "query": "red",
            "prefer_tags": ["ent:beto"],
            "min_score": 0.99,
            "limit": 5,
        },
    )
    assert response.status_code == 200
    assert [hit["asset_id"] for hit in response.json()] == [red]

    default_min = client.post("/api/search", json={"query": "blue"})
    assert default_min.status_code == 200
    assert default_min.json()[0]["asset_id"] == blue


# -- match-script ----------------------------------------------------------------


def test_match_script_via_srt(env: EnvTuple, tmp_path: Path) -> None:
    _s, repo, engine, _p, client = env
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    engine.index_asset(red)
    response = client.post(
        "/api/match-script", json={"srt_content": SRT_SAMPLE, "min_score": 0.22}
    )
    assert response.status_code == 200
    plan = response.json()
    assert plan["total_cues"] == 2
    assert plan["matched_count"] == 1
    assert plan["gap_count"] == 1
    assert plan["coverage_ratio"] == pytest.approx(0.5)
    assert plan["matched"][0]["asset_id"] == red


def test_match_script_via_cues(env: EnvTuple, tmp_path: Path) -> None:
    _s, repo, engine, _p, client = env
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    engine.index_asset(red)
    response = client.post(
        "/api/match-script",
        json={
            "cues": [
                {
                    "index": 1,
                    "start_sec": 0.0,
                    "end_sec": 3.0,
                    "text": "red car driving",
                }
            ],
            "min_score": 0.22,
        },
    )
    assert response.status_code == 200
    assert response.json()["matched_count"] == 1


def test_match_script_both_or_neither_is_400(env: EnvTuple) -> None:
    _s, _r, _e, _p, client = env
    both = client.post(
        "/api/match-script",
        json={"srt_content": SRT_SAMPLE, "cues": []},
    )
    assert both.status_code == 400
    neither = client.post("/api/match-script", json={})
    assert neither.status_code == 400
    invalid = client.post(
        "/api/match-script", json={"srt_content": "sem timestamps"}
    )
    assert invalid.status_code == 400


# -- preview + manuais ------------------------------------------------------------


def test_preview_tweet_endpoint(env: EnvTuple) -> None:
    settings, _r, _e, _p, client = env
    response = client.post(
        "/api/preview/tweet",
        json={
            "author_name": "Sam Altman",
            "author_handle": "sama",
            "text": "preview via API",
            "verified": True,
        },
    )
    assert response.status_code == 200
    assert response.headers.get("content-type", "").startswith("image/png")
    assert response.content.startswith(b"\x89PNG")
    assert settings.tmp_dir is not None
    assert list(settings.tmp_dir.glob("preview-tweet-*")) == []


def test_manual_tweet_endpoint(env: EnvTuple, tmp_path: Path) -> None:
    _s, repo, _e, _p, client = env
    response = client.post(
        "/api/ingest/manual-tweet",
        json={
            "payload": {
                "author_name": "Sam Altman",
                "author_handle": "sama",
                "text": "tweet manual via API",
                "verified": True,
            },
            "extra_tags": ["ent:sam-altman"],
            "duration_sec": 0.34,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "inbox"
    assert "tipo:tweet" in body["tags"]
    assert "ent:sam-altman" in body["tags"]
    assert Path(body["file_path"]).exists()
    assert body["thumb_path"] and Path(body["thumb_path"]).exists()
    assert len(repo.load_embeddings(status="inbox")) == 1


def test_manual_tweet_invalid_tag_is_400_before_render(
    env: EnvTuple,
) -> None:
    _s, repo, _e, _p, client = env
    response = client.post(
        "/api/ingest/manual-tweet",
        json={
            "payload": {
                "author_name": "Sam Altman",
                "author_handle": "sama",
                "text": "não deve renderizar",
            },
            "extra_tags": ["bogus"],
            "duration_sec": 0.34,
        },
    )
    assert response.status_code == 400
    assert repo.list_assets() == []


def test_manual_headline_endpoint(env: EnvTuple) -> None:
    _s, repo, _e, _p, client = env
    response = client.post(
        "/api/ingest/headline",
        json={
            "payload": {
                "source_name": "Tech Daily",
                "headline": "Manchete manual via API",
                "subtitle": "subtítulo",
            },
            "extra_tags": ["tema:tech"],
            "duration_sec": 0.34,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert "tipo:headline" in body["tags"]
    assert "tema:tech" in body["tags"]
    assert Path(body["file_path"]).exists()
    assert len(repo.list_assets()) == 1


# -- MCP v2 -----------------------------------------------------------------------


def test_mcp_search_broll_min_score_empty(env: EnvTuple, tmp_path: Path) -> None:
    settings, repo, engine, fake_pipeline, _client = env
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, fake_pipeline),
        embedder=FakeEmbedder(),
    )
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    engine.index_asset(red)

    below = search_broll("blue", min_score=0.99)
    assert below == []

    hits = search_broll("red", prefer_tags=["ent:ana"], min_score=0.22)
    assert hits and int(str(hits[0]["id"])) == red
    assert float(str(hits[0]["base_similarity"])) == pytest.approx(1.0, abs=0.01)


def test_mcp_match_script_brolls(env: EnvTuple, tmp_path: Path) -> None:
    settings, repo, engine, fake_pipeline, _client = env
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, fake_pipeline),
        embedder=FakeEmbedder(),
    )
    red = _asset(repo, tmp_path, "red", (255, 0, 0), "a", ["ent:ana"])
    engine.index_asset(red)

    plan = match_script_brolls(SRT_SAMPLE, min_score=0.22)
    assert plan["total_cues"] == 2
    assert plan["matched_count"] == 1
    assert plan["gap_count"] == 1
    matched = cast(list[dict[str, object]], plan["matched"])
    assert matched[0]["asset_id"] == red
