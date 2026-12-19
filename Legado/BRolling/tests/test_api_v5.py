"""Testes da Fase 3 v0.5: segurança LAN, galeria, música e stats."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from fastapi.testclient import TestClient
from PIL import Image

import broll_factory.api.server as server_module
from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.doctor import run_doctor
from broll_factory.extractors.video import DiscoveredVideo
from broll_factory.media.music_synth import synthesize_music
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


def _make_client(
    tmp_path: Path,
    *,
    api_token: str | None = None,
    cors_origins: str = "",
    api_host: str = "127.0.0.1",
) -> tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
        cors_origins=cors_origins,
        api_host=api_host,
    )
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake_pipeline = FakePipeline(repo)
    music_pipeline = MusicIngestPipeline(settings, repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, fake_pipeline),
        sfx_pipeline=SfxIngestPipeline(settings, repo, FakeEmbedder()),
        music_pipeline=music_pipeline,
    )
    return settings, repo, engine, TestClient(app)


def _asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    sha_char: str,
    *,
    media_type: str = "video",
    tags: list[str] | None = None,
    bpm: float | None = None,
) -> int:
    media = tmp_path / f"{name}.bin"
    media.write_bytes(b"media-" + name.encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=media,
            sha256=sha_char * 64,
            source_type=media_type,
            duration_sec=3.0,
            width=320,
            height=180,
            media_type=media_type,  # type: ignore[arg-type]
            title=name,
            bpm=bpm,
        ),
        tags=tags or ["tipo:footage"],
    )
    return record.id


# -- auth / CORS ---------------------------------------------------------------------


def test_api_token_required_except_public_routes(tmp_path: Path) -> None:
    _s, repo, _e, client = _make_client(tmp_path, api_token="secret")
    _asset(repo, tmp_path, "a", "a")

    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/api/assets").status_code == 401
    assert client.get("/api/assets", headers={"Authorization": "Bearer secret"}).status_code == 200
    assert client.get("/api/assets", headers={"X-API-Key": "secret"}).status_code == 200
    assert client.get("/api/assets", params={"token": "secret"}).status_code == 200
    assert client.get("/api/assets", headers={"Authorization": "Bearer errada"}).status_code == 401

    asset_id = repo.list_assets()[0].id
    assert client.get(f"/media/{asset_id}").status_code == 401
    assert client.get(f"/media/{asset_id}", params={"token": "secret"}).status_code == 200


def test_cors_origins_when_configured(tmp_path: Path) -> None:
    _s, _r, _e, client = _make_client(
        tmp_path, cors_origins="https://example.com"
    )
    response = client.options(
        "/api/assets",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.headers.get("access-control-allow-origin") == "https://example.com"


def test_doctor_network_security(tmp_path: Path) -> None:
    exposed = Settings(
        data_dir=tmp_path / "data", api_host="0.0.0.0", api_token=None
    )
    check = next(
        item for item in run_doctor(exposed).checks if item.name == "network_security"
    )
    assert check.status == "warn"

    protected = Settings(
        data_dir=tmp_path / "data2", api_host="0.0.0.0", api_token="secret"
    )
    check2 = next(
        item for item in run_doctor(protected).checks if item.name == "network_security"
    )
    assert check2.status == "ok"


# -- galeria: PATCH / batch-tags / stats / listagem ---------------------------------------


def test_patch_asset_metadata(tmp_path: Path) -> None:
    _s, repo, _e, client = _make_client(tmp_path)
    asset_id = _asset(repo, tmp_path, "meta", "a")
    response = client.patch(
        f"/api/assets/{asset_id}",
        json={"title": "Novo título", "bpm": 128.0, "musical_key": "G"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Novo título"
    assert body["bpm"] == 128.0
    assert body["musical_key"] == "G"

    assert client.patch("/api/assets/9999", json={"title": "x"}).status_code == 404
    assert client.patch(f"/api/assets/{asset_id}", json={"bpm": 500.0}).status_code == 400


def test_batch_tags_endpoint(tmp_path: Path) -> None:
    _s, repo, _e, client = _make_client(tmp_path)
    first = _asset(repo, tmp_path, "one", "a", tags=["tipo:footage"])
    second = _asset(repo, tmp_path, "two", "b", tags=["tipo:footage"])

    response = client.post(
        "/api/assets/batch-tags",
        json={
            "asset_ids": [first, second, 9999],
            "add_tags": ["mood:calm"],
            "remove_tags": ["tipo:footage"],
        },
    )
    assert response.status_code == 200
    assert response.json() == {"updated": [first, second], "missing": [9999]}
    record = repo.get_asset(first)
    assert record is not None and "mood:calm" in record.tags
    assert record is not None and "tipo:footage" not in record.tags

    empty_both = client.post(
        "/api/assets/batch-tags", json={"asset_ids": [first]}
    )
    assert empty_both.status_code == 400
    coerced_tag = client.post(
        "/api/assets/batch-tags",
        json={"asset_ids": [first], "add_tags": ["invalida"]},
    )
    assert coerced_tag.status_code == 200
    updated_first = repo.get_asset(first)
    assert updated_first is not None
    assert "tema:invalida" in updated_first.tags
    empty_ids = client.post(
        "/api/assets/batch-tags",
        json={"asset_ids": [], "add_tags": ["mood:calm"]},
    )
    assert empty_ids.status_code == 400


def test_list_assets_total_count_and_sort(tmp_path: Path) -> None:
    _s, repo, _e, client = _make_client(tmp_path)
    _asset(repo, tmp_path, "slow", "a", media_type="music", bpm=80.0)
    _asset(repo, tmp_path, "fast", "b", media_type="music", bpm=140.0)
    response = client.get(
        "/api/assets",
        params={"media_type": "music", "sort_by": "bpm_asc", "limit": 1},
    )
    assert response.status_code == 200
    assert response.headers.get("x-total-count") == "2"
    assert len(response.json()) == 1
    assert response.json()[0]["bpm"] == 80.0


def test_stats_endpoint(tmp_path: Path) -> None:
    _s, repo, _e, client = _make_client(tmp_path)
    _asset(repo, tmp_path, "video", "a", tags=["ent:ana"])
    _asset(repo, tmp_path, "bed", "b", media_type="music", tags=["mood:calm"])
    response = client.get("/api/stats")
    assert response.status_code == 200
    body = response.json()
    assert body["total_assets"] == 2
    assert body["by_media_type"]["music"] == 1
    assert set(body["disk_usage_mb"]) == {"media", "sfx", "music", "thumbs", "db", "total"}
    assert all(value >= 0 for value in body["disk_usage_mb"].values())


# -- discover --------------------------------------------------------------------------------


def test_discover_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _s, _r, _e, client = _make_client(tmp_path)
    captured: dict[str, object] = {}

    def fake_search(query: str, **kwargs: object) -> list[DiscoveredVideo]:
        captured["query"] = query
        captured["kwargs"] = kwargs
        return [
            DiscoveredVideo(
                url="https://www.youtube.com/watch?v=abc",
                title="Descoberto",
                duration_sec=600.0,
                channel="Canal",
            )
        ]

    monkeypatch.setattr(server_module, "search_youtube_urls", fake_search)
    response = client.get(
        "/api/discover", params={"query": "cinematic", "max_results": 3}
    )
    assert response.status_code == 200
    assert response.json()[0]["title"] == "Descoberto"
    assert captured["query"] == "cinematic"
    assert client.get("/api/discover", params={"query": ""}).status_code == 400
    assert (
        client.get(
            "/api/discover", params={"query": "x", "max_results": 50}
        ).status_code
        == 400
    )


# -- música HTTP ------------------------------------------------------------------------------


def test_music_seed_search_and_upload(tmp_path: Path) -> None:
    _s, repo, _e, client = _make_client(tmp_path)
    seeded = client.post("/api/music/seed?auto_approve=true")
    assert seeded.status_code == 200
    assert len(seeded.json()) == 4

    search = client.post(
        "/api/music/search",
        json={"query": "tech", "min_bpm": 100.0, "max_bpm": 120.0},
    )
    assert search.status_code == 200
    hits = search.json()
    assert hits and "music:tech" in hits[0]["asset"]["tags"]

    wav_bytes = synthesize_music(
        "tech-pulse", tmp_path / "upload.wav", duration_sec=8.0
    ).read_bytes()
    upload = client.post(
        "/api/upload/music",
        files={"file": ("minha-tech.wav", wav_bytes, "audio/wav")},
        data={"title": "Minha Tech", "tags": "mood:focused", "bpm": "103"},
    )
    assert upload.status_code == 201
    assert upload.json()["media_type"] == "music"
    assert upload.json()["bpm"] == 103.0

    traversal = client.post(
        "/api/upload/music",
        files={"file": ("../../evil.wav", wav_bytes, "audio/wav")},
    )
    assert traversal.status_code == 201
    assert "evil" not in Path(traversal.json()["file_path"]).name

    bad_ext = client.post(
        "/api/upload/music",
        files={"file": ("evil.exe", b"MZ", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400
    bad_bpm = client.post(
        "/api/upload/music",
        files={"file": ("ok.wav", wav_bytes, "audio/wav")},
        data={"bpm": "999"},
    )
    assert bad_bpm.status_code == 400
    # Seed (4) + upload válido (1); traversal é dedupe por sha do mesmo WAV.
    assert len(repo.list_assets(media_type="music", limit=100)) == 5


def test_music_ingest_folder_missing_404(tmp_path: Path) -> None:
    _s, _r, _e, client = _make_client(tmp_path)
    response = client.post(
        "/api/music/ingest-folder", json={"folder_path": "/tmp/nao-existe-broll-music"}
    )
    assert response.status_code in (400, 404)


def test_match_script_include_music(tmp_path: Path) -> None:
    _s, repo, engine, client = _make_client(tmp_path)
    thumb = tmp_path / "red.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb, format="PNG")
    video = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "red.mp4",
            sha256="f" * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=3.0,
            width=1920,
            height=1080,
            title="red video",
        ),
        tags=["tipo:tweet"],
    )
    repo.set_status(video.id, "approved")
    engine.index_asset(video.id)
    assert client.post("/api/music/seed?auto_approve=true").status_code == 200

    srt = "1\n00:00:01,000 --> 00:00:03,500\nred car driving\n"
    without = client.post(
        "/api/match-script", json={"srt_content": srt, "min_score": 0.22}
    )
    assert without.json()["music_tracks"] == []

    with_music = client.post(
        "/api/match-script",
        json={
            "srt_content": srt,
            "min_score": 0.22,
            "include_music": True,
            "music_query": "tech",
        },
    )
    assert with_music.status_code == 200
    plan = with_music.json()
    assert plan["matched_count"] == 1
    assert len(plan["music_tracks"]) == 1
