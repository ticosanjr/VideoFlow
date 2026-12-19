"""Testes da Fase 3 v0.12.1: GET template, Drawer tags e edição de templates HTML."""

from __future__ import annotations

import hashlib
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.search.embedder import SemanticSearchEngine


def _settings(tmp_path: Path, *, api_token: str | None = None) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
    )
    settings.ensure_dirs()
    return settings


def _make_app(
    tmp_path: Path, *, api_token: str | None = None
) -> tuple[Settings, AssetRepository, FastAPI]:
    settings = _settings(tmp_path, api_token=api_token)
    repo = AssetRepository(settings)
    embedder = FakeEmbedder()
    engine = SemanticSearchEngine(repo, embedder)
    app = create_app(settings, repo, engine, embedder=embedder)
    return settings, repo, app


def _write_png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 36), (20, 140, 220)).save(path, format="PNG")
    return path


def _create_image_asset(repo: AssetRepository, tmp_path: Path) -> int:
    image_path = _write_png(tmp_path / "assets" / "drawer.png")
    record = repo.create_asset(
        AssetCreate(
            file_path=image_path,
            sha256=hashlib.sha256(image_path.read_bytes()).hexdigest(),
            thumb_path=image_path,
            source_type="image",
            duration_sec=0.0,
            width=64,
            height=36,
            media_type="image",
            title="Imagem Drawer",
            status="inbox",
        ),
        tags=["tema:teste"],
    )
    return int(record.id)


@contextmanager
def _running_server(app: FastAPI) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    healthy = False
    while time.time() < deadline:
        try:
            with httpx.Client(timeout=1.0) as client:
                if client.get(base + "/api/health").status_code == 200:
                    healthy = True
                    break
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    try:
        if not healthy:
            raise RuntimeError("servidor E2E não subiu em 10s")
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_get_template_by_slug_custom_builtin_and_404(tmp_path: Path) -> None:
    settings, repo, app = _make_app(tmp_path)
    with TestClient(app) as client:
        record = repo.create_html_template(
            "Template HTTP",
            slug="template-http",
            description="custom",
            sample_data={"title": "Original"},
            default_duration_sec=4.0,
            tags=["tema:http"],
            html_content="<div>Original</div>",
            templates_dir=settings.templates_dir,
        )
        Path(record.file_path).write_text(
            "<div data-slot='title'>Editado no disco</div>", encoding="utf-8"
        )
        response = client.get("/api/templates/template-http")
        assert response.status_code == 200, response.text
        payload = response.json()
        for key in (
            "id",
            "slug",
            "name",
            "description",
            "file_path",
            "sample_data",
            "default_duration_sec",
            "tags",
            "labels",
            "created_at",
            "updated_at",
            "html_content",
        ):
            assert key in payload
        assert payload["slug"] == "template-http"
        assert payload["name"] == "Template HTTP"
        assert payload["tags"] == ["tema:http"]
        assert payload["html_content"] == (
            "<div data-slot='title'>Editado no disco</div>"
        )

        builtin = client.get("/api/templates/tweet")
        assert builtin.status_code == 200, builtin.text
        builtin_payload = builtin.json()
        assert builtin_payload["slug"] == "tweet"
        assert isinstance(builtin_payload["html_content"], str)
        assert "<" in builtin_payload["html_content"]
        assert len(builtin_payload["html_content"]) > 100

        assert client.get("/api/templates/nao-existe").status_code == 404


def test_get_template_is_protected_by_api_token(tmp_path: Path) -> None:
    _settings_obj, repo, app = _make_app(tmp_path, api_token="segredo")
    repo.create_html_template(
        "Protegido",
        slug="protegido",
        html_content="<div>ok</div>",
        templates_dir=tmp_path / "data" / "templates",
    )
    with TestClient(app) as client:
        assert client.get("/api/templates/protegido").status_code == 401
        with_header = client.get(
            "/api/templates/protegido",
            headers={"X-API-Key": "segredo"},
        )
        assert with_header.status_code == 200
        assert with_header.json()["html_content"] == "<div>ok</div>"
        with_query = client.get("/api/templates/protegido?token=segredo")
        assert with_query.status_code == 200


def test_webui_drawer_tags_template_edit_and_builtin_select(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    settings, repo, app = _make_app(tmp_path)
    asset_id = _create_image_asset(repo, tmp_path)
    template_record = repo.create_html_template(
        "Template E2E V121",
        slug="template-e2e-v121",
        description="custom",
        tags=["tema:tpl"],
        html_content="<div>Original</div>",
        templates_dir=settings.templates_dir,
    )
    Path(template_record.file_path).write_text(
        "<div data-slot='title'>HTML real do disco</div>", encoding="utf-8"
    )
    asset = repo.get_asset(asset_id)
    assert asset is not None
    asset_payload = asset.model_dump(mode="json")

    js_errors: list[str] = []
    template_requests: list[tuple[str, str]] = []

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.on(
                "pageerror",
                lambda exc: js_errors.append(f"pageerror: {exc}"),
            )
            page.on(
                "console",
                lambda msg: js_errors.append(f"console: {msg.text}")
                if msg.type == "error" and "favicon" not in msg.text
                else None,
            )
            page.on(
                "request",
                lambda request: template_requests.append(
                    (request.method, request.url)
                )
                if "/api/templates" in request.url
                else None,
            )
            page.goto(base + "/")

            # Drawer: aceitar prefixos novos e coerção de texto livre.
            page.evaluate(
                "(asset) => window.__BrollUI.openAssetDrawer(asset, null)",
                asset_payload,
            )
            page.locator("#asset-drawer.open").wait_for(timeout=10000)

            for raw_tag, expected_tag in (
                ("fmt:mp4", "fmt:mp4"),
                ("src:openai", "src:openai"),
                ("Inteligência Artificial", "tema:inteligencia-artificial"),
            ):
                page.locator("#drawer-tags-input").fill(raw_tag)
                page.locator("#drawer-tags-add-btn").click()
                deadline = time.time() + 10.0
                while time.time() < deadline:
                    current = repo.get_asset(asset_id)
                    if current is not None and expected_tag in current.tags:
                        break
                    time.sleep(0.1)
                current = repo.get_asset(asset_id)
                assert current is not None
                assert expected_tag in current.tags

            page.evaluate("() => window.__BrollUI.closeAssetDrawer()")
            page.wait_for_function(
                "() => !document.getElementById('asset-drawer')"
                ".classList.contains('open')",
                timeout=5000,
            )

            # Templates: editar custom carrega o HTML real do disco.
            page.locator('[data-tab="ingest"]').click()
            page.locator('[data-subtab="templates"]').click()
            card = page.locator(
                '.template-card[data-template-slug="template-e2e-v121"]'
            )
            card.wait_for(timeout=10000)
            card.locator("button", has_text="Editar").click()
            page.wait_for_function(
                "() => (document.getElementById('tpl-html')?.value || '')"
                ".includes('HTML real do disco')",
                timeout=10000,
            )
            assert "HTML real do disco" in page.locator("#tpl-html").input_value()

            # Selecionar built-in não habilita PUT; preview usa activeSlug.
            builtin_card = page.locator(
                '.template-card[data-template-slug="tweet"]'
            )
            builtin_card.wait_for(timeout=10000)
            builtin_card.locator("button", has_text="Selecionar").click()
            assert page.locator("#tpl-save-btn").inner_text().strip() == "Criar Template"
            template_requests.clear()
            page.locator("#tpl-preview-btn").click()
            page.wait_for_function(
                "() => { const img = document.getElementById('tpl-preview-img');"
                " return Boolean(img && img.style.display !== 'none'"
                " && img.complete && img.naturalWidth > 0); }",
                timeout=60000,
            )
            deadline = time.time() + 10.0
            while time.time() < deadline and not template_requests:
                time.sleep(0.05)
            assert any(
                method == "POST" and url.endswith("/api/templates/tweet/preview")
                for method, url in template_requests
            )
            assert not any(method == "PUT" for method, _url in template_requests)
            assert not any(
                method == "POST" and url.rstrip("/").endswith("/api/templates")
                for method, url in template_requests
            )
            assert js_errors == [], js_errors
        finally:
            browser.close()
