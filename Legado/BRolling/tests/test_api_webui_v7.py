"""Testes da Fase 1 v0.7: endpoints da API para a nova WebUI."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository, AssetStatus
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _make_client(
    tmp_path: Path, *, api_token: str | None = None
) -> tuple[Settings, AssetRepository, SemanticSearchEngine, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
    )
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


def _make_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    status: AssetStatus = "approved",
    with_dhash: bool = False,
) -> tuple[int, Path, Path]:
    media_path = tmp_path / f"{name}.mp4"
    media_path.write_bytes(b"fake-video-" + name.encode("utf-8"))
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
            dhash="0000000000000000" if with_dhash else None,
        ),
        tags=["tipo:footage"],
    )
    if status != "inbox":
        repo.set_status(record.id, status)
    return record.id, media_path, thumb_path


# -- previews ---------------------------------------------------------------------------------


def test_preview_headline_and_quote_png(tmp_path: Path) -> None:
    _settings, _repo, _engine, client = _make_client(tmp_path)
    headline = client.post(
        "/api/preview/headline",
        json={"source_name": "Fonte", "headline": "Manchete de teste"},
    )
    assert headline.status_code == 200
    assert headline.headers["content-type"].startswith("image/png")
    assert headline.content.startswith(b"\x89PNG")

    quote = client.post(
        "/api/preview/quote",
        json={"quote": "Citacao de teste", "author": "Autor"},
    )
    assert quote.status_code == 200
    assert quote.headers["content-type"].startswith("image/png")
    assert quote.content.startswith(b"\x89PNG")

    tmp_dir = _settings.tmp_dir or (_settings.data_dir / "tmp")
    assert list(tmp_dir.glob("preview-*.png")) == []


# -- ingest quote --------------------------------------------------------------------------------


def test_ingest_quote_creates_asset(tmp_path: Path) -> None:
    _settings, repo, _engine, client = _make_client(tmp_path)
    response = client.post(
        "/api/ingest/quote",
        json={
            "payload": {"quote": "Uma citacao", "author": "Autor"},
            "extra_tags": ["ent:ana"],
            "duration_sec": 1.0,
        },
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "inbox"
    assert "tipo:quote" in payload["tags"]
    assert "ent:ana" in payload["tags"]
    assert repo.get_asset(int(payload["id"])) is not None


def test_ingest_quote_validates_before_render(tmp_path: Path) -> None:
    _settings, repo, _engine, client = _make_client(tmp_path)
    bad_tag = client.post(
        "/api/ingest/quote",
        json={
            "payload": {"quote": "Uma citacao", "author": "Autor"},
            "extra_tags": ["tag-invalida"],
            "duration_sec": 1.0,
        },
    )
    assert bad_tag.status_code == 400
    bad_duration = client.post(
        "/api/ingest/quote",
        json={
            "payload": {"quote": "Uma citacao", "author": "Autor"},
            "extra_tags": [],
            "duration_sec": 0,
        },
    )
    assert bad_duration.status_code == 400
    assert repo.list_assets() == []


# -- status / delete ------------------------------------------------------------------------------


def test_asset_status_transition_and_404(tmp_path: Path) -> None:
    _settings, repo, _engine, client = _make_client(tmp_path)
    asset_id, _media, _thumb = _make_asset(repo, tmp_path, "status-video")

    response = client.post(
        f"/api/assets/{asset_id}/status", json={"status": "inbox"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "inbox"

    missing = client.post("/api/assets/9999/status", json={"status": "inbox"})
    assert missing.status_code == 404


def test_asset_delete_with_and_without_files(tmp_path: Path) -> None:
    _settings, repo, _engine, client = _make_client(tmp_path)
    keep_id, keep_media, keep_thumb = _make_asset(repo, tmp_path, "keep-files")
    gone_id, gone_media, gone_thumb = _make_asset(repo, tmp_path, "gone-files")

    kept = client.delete(f"/api/assets/{keep_id}", params={"delete_file": False})
    assert kept.status_code == 200
    assert kept.json() == {
        "deleted": True,
        "asset_id": keep_id,
        "files_removed": False,
    }
    assert keep_media.exists() and keep_thumb.exists()
    assert repo.get_asset(keep_id) is None

    removed = client.delete(f"/api/assets/{gone_id}")
    assert removed.status_code == 200
    assert removed.json()["files_removed"] is True
    assert not gone_media.exists() and not gone_thumb.exists()
    assert repo.get_asset(gone_id) is None

    missing = client.delete("/api/assets/9999")
    assert missing.status_code == 404


# -- manutenção --------------------------------------------------------------------------


def test_maintenance_reindex_backfills_dhash(tmp_path: Path) -> None:
    _settings, repo, _engine, client = _make_client(tmp_path)
    asset_id, _media, _thumb = _make_asset(
        repo, tmp_path, "reindex-video", status="inbox", with_dhash=False
    )
    response = client.post("/api/maintenance/reindex", json={"force": False})
    assert response.status_code == 200
    payload = response.json()
    assert payload["dhashes_updated"] >= 1
    assert payload["indexed"] >= 1
    record = repo.get_asset(asset_id)
    assert record is not None and record.dhash


def test_maintenance_gc_dry_run_and_apply(tmp_path: Path) -> None:
    settings, repo, _engine, client = _make_client(tmp_path)
    _make_asset(repo, tmp_path, "gc-video")
    media_dir = settings.media_dir or (settings.data_dir / "media")
    media_dir.mkdir(parents=True, exist_ok=True)
    orphan = media_dir / "orphan.mp4"
    orphan.write_bytes(b"orphan")

    dry = client.post("/api/maintenance/gc", json={"dry_run": True})
    assert dry.status_code == 200
    assert str(orphan) in dry.json()["orphan_media_files"]
    assert orphan.exists()

    applied = client.post("/api/maintenance/gc", json={"dry_run": False})
    assert applied.status_code == 200
    assert not orphan.exists()


def test_maintenance_backup_and_missing_db(tmp_path: Path) -> None:
    settings, repo, _engine, client = _make_client(tmp_path)
    _make_asset(repo, tmp_path, "backup-video")

    response = client.post("/api/maintenance/backup")
    assert response.status_code == 200
    payload = response.json()
    backup_path = Path(str(payload["backup_path"]))
    assert backup_path.exists()
    assert int(payload["size_bytes"]) > 0
    conn = sqlite3.connect(str(backup_path))
    try:
        count = conn.execute("SELECT COUNT(*) FROM assets").fetchone()
    finally:
        conn.close()
    assert count is not None and int(count[0]) == 1

    assert settings.db_path is not None
    Path(settings.db_path).unlink()
    missing = client.post("/api/maintenance/backup")
    assert missing.status_code == 404
    _ = repo


# -- mcp-config + token ------------------------------------------------------------------


def test_mcp_config_payload(tmp_path: Path) -> None:
    _settings, _repo, _engine, client = _make_client(tmp_path)
    response = client.get("/api/mcp-config")
    assert response.status_code == 200
    payload = response.json()
    server = payload["mcpServers"]["broll-factory"]
    assert str(server["command"]).endswith("broll-factory.bat")
    assert server["args"] == ["mcp"]
    assert server["cwd"] == str(Path.cwd().resolve())


def test_webui_endpoints_require_token(tmp_path: Path) -> None:
    _settings, _repo, _engine, client = _make_client(tmp_path, api_token="secret-token")
    assert client.get("/api/mcp-config").status_code == 401
    assert client.post("/api/maintenance/gc", json={}).status_code == 401
    authorized = client.get(
        "/api/mcp-config", headers={"X-API-Key": "secret-token"}
    )
    assert authorized.status_code == 200
