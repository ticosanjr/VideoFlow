"""Testes da Fase 4 v0.5: UI modular (6 abas, estáticos, sem CDN)."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from fastapi.testclient import TestClient

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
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
    return TestClient(app)


def test_root_page_has_seven_tabs(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    body = response.text
    for label in [
        "Curadoria",
        "Collection",
        "Criação &amp; Ingestão",
        "Entidades &amp; YouTube",
        "Roteiro &amp; Sugestões",
        "Preferências &amp; Taxonomia",
        "Diagnóstico &amp; Logs",
    ]:
        assert label in body
    for panel_id in [
        "tab-inbox",
        "tab-gallery",
        "tab-ingest",
        "tab-entities",
        "tab-script",
        "tab-preferences",
        "tab-system",
    ]:
        assert panel_id in body
    assert "/static/styles.css" in body
    assert "/static/icons.js" in body
    assert "/static/curation_ui.js" in body
    assert "/static/app.js" in body


def test_static_css_and_js_served(client: TestClient) -> None:
    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "text/css" in css.headers.get("content-type", "")
    assert ".sidebar" in css.text
    assert ".tab-panel" in css.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "javascript" in js.headers.get("content-type", "")
    assert "apiFetch" in js.text
    assert "/api/jobs/ingest" in js.text
    assert "/api/discover" in js.text
    assert "/api/script/suggest-assets" in js.text
    assert "fcpxml" not in js.text.lower()
    assert "/api/stats" in js.text
    assert "/api/doctor" in js.text
    assert "localStorage" in js.text


def test_static_path_traversal_rejected(client: TestClient) -> None:
    response = client.get("/static/../server.py")
    assert response.status_code == 404


def test_no_external_cdn_anywhere(client: TestClient) -> None:
    combined = (
        client.get("/").text
        + client.get("/static/styles.css").text
        + client.get("/static/app.js").text
    ).lower()
    for marker in ["https://cdn", "unpkg", "jsdelivr", "fonts.googleapis"]:
        assert marker not in combined


def test_ui_flow_markers_present(client: TestClient) -> None:
    body = client.get("/").text
    js = client.get("/static/app.js").text
    combined = body + js
    for marker in [
        "Músicas (BGM)",
        "Efeitos Sonoros (SFX)",
        "Gerar Pack Músicas Inicial (4 beds)",
        "Fatiar para Entidade",
        "Planejar B-rolls",
        "Roteiro &amp; Sugestões",
        "Kdenlive",
        "job-progress-bar",
        "batch-select",
        "Aprovar Selecionados",
        "Rejeitar Selecionados",
        "API Token",
    ]:
        assert marker in combined
    # app.js monta DOM via textContent/createElement (sem innerHTML com dados).
    assert "innerHTML" not in js
