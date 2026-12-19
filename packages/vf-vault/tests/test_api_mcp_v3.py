"""Testes da Fase 4 v0.3: API SFX/upload/export e tools MCP v3."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from fastapi.testclient import TestClient
from PIL import Image

from vf_vault.api.server import create_app
from vf_vault.config import Settings
from vf_vault.db import AssetCreate, AssetRepository
from vf_vault.mcp_server import (
    configure_mcp,
    export_timeline_plan_json,
    ingest_sfx,
    mark_sfx_used,
    search_sfx,
)
from vf_vault.media.sfx_synth import synthesize_sfx
from vf_vault.pipeline.ingest import IngestPipeline
from vf_vault.pipeline.sfx import SfxIngestPipeline
from vf_vault.search.embedder import SemanticSearchEngine

EnvTuple = tuple[
    Settings, AssetRepository, SemanticSearchEngine, FakePipeline, TestClient
]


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


def _video_asset(
    repo: AssetRepository,
    tmp_path: Path,
    engine: SemanticSearchEngine,
) -> int:
    thumb = tmp_path / "red.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb, format="PNG")
    record = repo.create_asset(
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
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    return record.id


SRT_ONE = "1\n00:00:01,000 --> 00:00:03,500\nred car driving\n"


# -- API SFX ------------------------------------------------------------------------


def test_sfx_seed_and_search_endpoints(env: EnvTuple) -> None:
    _s, repo, _e, _p, client = env
    seeded = client.post("/api/sfx/seed?auto_approve=true")
    assert seeded.status_code == 200
    records = seeded.json()
    assert len(records) == 8
    assert all(record["media_type"] == "sfx" for record in records)
    assert len(repo.list_assets(media_type="sfx", limit=100)) == 8

    search = client.post("/api/sfx/search", json={"query": "whoosh"})
    assert search.status_code == 200
    hits = search.json()
    assert hits
    assert "sfx:whoosh" in hits[0]["asset"]["tags"]

    listed = client.get("/api/assets", params={"media_type": "sfx"})
    assert listed.status_code == 200
    assert len(listed.json()) == 8


def test_upload_sfx_valid_and_rejects_exe(env: EnvTuple, tmp_path: Path) -> None:
    _s, repo, _e, _p, client = env
    wav_bytes = synthesize_sfx("pop", tmp_path / "pop-source.wav").read_bytes()
    ok = client.post(
        "/api/upload/sfx",
        files={"file": ("pop.wav", wav_bytes, "audio/wav")},
        data={"tags": "sfx:pop", "auto_approve": "true"},
    )
    assert ok.status_code == 201
    body = ok.json()
    assert body["media_type"] == "sfx"
    assert "sfx:pop" in body["tags"]
    assert Path(body["file_path"]).exists()

    traversal = client.post(
        "/api/upload/sfx",
        files={"file": ("../../evil.wav", wav_bytes, "audio/wav")},
        data={"tags": "sfx:pop"},
    )
    assert traversal.status_code == 201
    assert "evil" not in Path(traversal.json()["file_path"]).name

    bad = client.post(
        "/api/upload/sfx",
        files={"file": ("evil.exe", b"MZ-oops", "application/octet-stream")},
    )
    assert bad.status_code == 400
    assert len(repo.list_assets(media_type="sfx")) == 1


def test_upload_media_png_ken_burns(env: EnvTuple, tmp_path: Path) -> None:
    _s, repo, _e, _p, client = env
    image_path = tmp_path / "print.png"
    Image.new("RGB", (1000, 800), (40, 90, 180)).save(image_path, format="PNG")
    response = client.post(
        "/api/upload/media",
        files={"file": ("print.png", image_path.read_bytes(), "image/png")},
        data={"tags": "tipo:footage", "ken_burns": "true"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["media_type"] == "video"
    assert body["width"] == 1920 and body["height"] == 1080
    assert Path(body["file_path"]).exists()
    assert len(repo.list_assets(media_type="video")) == 1


def test_match_script_include_sfx_and_export_kdenlive_plan(
    env: EnvTuple, tmp_path: Path
) -> None:
    _s, repo, engine, _p, client = env
    video_id = _video_asset(repo, tmp_path, engine)
    seeded = client.post("/api/sfx/seed?auto_approve=true")
    assert seeded.status_code == 200

    matched = client.post(
        "/api/match-script",
        json={"srt_content": SRT_ONE, "min_score": 0.22, "include_sfx": True},
    )
    assert matched.status_code == 200
    plan = matched.json()
    assert plan["matched_count"] == 1
    assert plan["matched"][0]["asset_id"] == video_id
    assert len(plan["sfx_suggestions"]) == 1

    without_sfx = client.post(
        "/api/match-script",
        json={"srt_content": SRT_ONE, "min_score": 0.22, "include_sfx": False},
    )
    assert without_sfx.json()["sfx_suggestions"] == []

    exported = client.post(
        "/api/export/kdenlive-plan",
        json={
            "plan": plan,
            "project_name": "Teste",
            "aspect_preset": "landscape_16_9",
            "fps": 30,
        },
    )
    assert exported.status_code == 200
    assert exported.headers.get("content-type", "").startswith("application/json")
    exported_payload = exported.json()
    assert exported_payload["kind"] == "kdenlive_plan_draft"
    assert exported_payload["project_name"] == "Teste"
    assert len(exported_payload["brolls"]) == 1
    assert len(exported_payload["sfx"]) == 1

    empty_plan = {
        "total_cues": 0,
        "matched_count": 0,
        "gap_count": 0,
        "coverage_ratio": 0.0,
        "matched": [],
        "gaps": [],
        "sfx_suggestions": [],
    }
    empty = client.post("/api/export/kdenlive-plan", json={"plan": empty_plan})
    assert empty.status_code == 200
    empty_payload = empty.json()
    assert empty_payload["brolls"] == []
    assert empty_payload["sfx"] == []
    assert empty_payload["music"] == []
    assert empty_payload["gaps"] == []


def test_sfx_ingest_folder_missing_is_404(env: EnvTuple) -> None:
    _s, _r, _e, _p, client = env
    response = client.post(
        "/api/sfx/ingest-folder", json={"folder_path": "/tmp/nao-existe-broll"}
    )
    assert response.status_code in (400, 404)


def test_root_ui_has_sfx_tab(env: EnvTuple) -> None:
    _s, _r, _e, _p, client = env
    body = client.get("/").text
    assert "Efeitos Sonoros (SFX)" in body
    scripts = "\n".join(
        client.get(f"/static/{name}").text
        for name in ("app.js", "curation_ui.js", "ui_helpers.js")
    )
    assert "createElement(\"audio\")" in scripts
    assert "Gerar Pack SFX Inicial (8 efeitos)" in body
    assert "/api/upload/sfx" in body
    assert 'id="upload-sfx-btn"' in body


# -- MCP v3 ---------------------------------------------------------------------------


def test_mcp_v3_sfx_tools_and_export(env: EnvTuple, tmp_path: Path) -> None:
    settings, repo, engine, fake_pipeline, _client = env
    sfx_pipeline = SfxIngestPipeline(settings, repo, FakeEmbedder())
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, fake_pipeline),
        embedder=FakeEmbedder(),
        sfx_pipeline=sfx_pipeline,
    )
    seeded = sfx_pipeline.seed_starter_pack(auto_approve=True)
    whoosh = next(
        record for record in seeded if "sfx:whoosh" in record.tags
    )
    video_id = _video_asset(repo, tmp_path, engine)

    hits = search_sfx("whoosh")
    assert hits and int(str(hits[0]["id"])) == whoosh.id

    with pytest.raises(ValueError):
        mark_sfx_used(video_id)
    used = mark_sfx_used(whoosh.id)
    assert used["id"] == whoosh.id
    assert used["use_count"] == 1
    assert used["media_type"] == "sfx"

    single_path = tmp_path / "click-extra.wav"
    synthesize_sfx("click", single_path)
    ingested = ingest_sfx(str(single_path), auto_approve=True)
    assert ingested["media_type"] == "sfx"

    folder = tmp_path / "sfx-folder"
    folder.mkdir()
    synthesize_sfx("riser", folder / "riser.wav")
    folder_report = ingest_sfx(str(folder), auto_approve=True)
    assert folder_report["created"]

    out_plan = tmp_path / "timeline.json"
    summary = export_timeline_plan_json(
        SRT_ONE, str(out_plan), project_name="MCPTest", fps=30, include_sfx=True
    )
    assert out_plan.exists()
    assert summary["matched_count"] == 1
    assert summary["sfx_count"] == 1
    assert summary["output_path"] == str(out_plan)
