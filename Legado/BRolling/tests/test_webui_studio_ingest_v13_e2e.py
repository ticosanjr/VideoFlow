"""Testes E2E da Fase 6 v0.13: auto-preview, multi-estilo e logs verbosos."""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder, FakePipeline
from fastapi import FastAPI

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


def _make_app(
    tmp_path: Path, *, pipeline: object | None = None
) -> tuple[Settings, AssetRepository, FastAPI]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    resolved_pipeline = pipeline if pipeline is not None else FakePipeline(repo)
    app = create_app(
        settings,
        repo,
        engine,
        pipeline=cast(IngestPipeline, resolved_pipeline),
    )
    return settings, repo, app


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


class _NoopPipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        _ = (url, kwargs)
        return []

    def ingest_urls_batch(self, urls: list[str], **kwargs: object) -> object:
        _ = (urls, kwargs)
        return None


def test_studio_auto_preview_random_style_and_template_schema_v13_e2e(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    settings, repo, app = _make_app(tmp_path)
    assert settings.templates_dir is not None
    repo.create_html_template(
        "Template Schema V13",
        slug="tpl-schema-v13",
        description="Template com mustache e data-slot",
        html_content=(
            "<div><h1>{{titulo}}</h1>"
            '<p data-slot="subtitulo"></p></div>'
        ),
        templates_dir=settings.templates_dir,
    )
    errors: list[str] = []
    preview_requests: list[dict[str, object]] = []
    template_requests: list[tuple[str, str]] = []
    template_preview_bodies: list[dict[str, object]] = []
    thumb_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
        "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950})
            page.route(
                "**/api/templates/*/thumb*",
                lambda route: route.fulfill(
                    status=200,
                    content_type="image/png",
                    body=thumb_png,
                ),
            )
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )
            def _capture_card_preview(request: object) -> None:
                url = str(getattr(request, "url", ""))
                method = str(getattr(request, "method", ""))
                if method != "POST" or not url.endswith("/api/cards/preview"):
                    return
                raw = getattr(request, "post_data", None)
                if not raw:
                    return
                try:
                    parsed = json.loads(str(raw))
                except ValueError:
                    return
                if isinstance(parsed, dict):
                    preview_requests.append(cast(dict[str, object], parsed))

            page.on("request", _capture_card_preview)
            page.on(
                "request",
                lambda request: template_requests.append(
                    (request.method, request.url)
                )
                if "/api/templates" in request.url
                else None,
            )

            def _capture_template_preview(request: object) -> None:
                url = str(getattr(request, "url", ""))
                method = str(getattr(request, "method", ""))
                if (
                    method != "POST"
                    or not url.endswith("/api/templates/tpl-schema-v13/preview")
                ):
                    return
                raw = getattr(request, "post_data", None)
                if not raw:
                    return
                try:
                    parsed = json.loads(str(raw))
                except ValueError:
                    return
                if isinstance(parsed, dict):
                    template_preview_bodies.append(
                        cast(dict[str, object], parsed)
                    )

            page.on("request", _capture_template_preview)
            page.goto(base + "/")
            page.locator('[data-tab="ingest"]').click()
            page.locator('[data-subtab="studio"]').click()
            page.locator('[data-card-kind="chart"]').wait_for(timeout=15000)
            page.wait_for_function(
                "() => document.querySelectorAll("
                "'#studio-card-types [data-card-kind]').length === 13",
                timeout=10000,
            )
            type_buttons = page.evaluate(
                """() => Array.from(document.querySelectorAll(
                    '#studio-card-types [data-card-kind]'
                )).map(btn => ({
                    kind: btn.getAttribute('data-card-kind'),
                    hasIcon: Boolean(btn.querySelector('svg.ui-icon')),
                    tooltip: btn.getAttribute('data-tooltip') || ''
                }))"""
            )
            assert len(type_buttons) == 13
            assert all(item["hasIcon"] and item["tooltip"] for item in type_buttons)
            variants_btn = page.locator("#studio-generate-variants-btn")
            assert variants_btn.count() == 1
            assert variants_btn.locator("svg.ui-icon").count() == 1
            assert variants_btn.get_attribute("data-tooltip")
            assert variants_btn.inner_text().strip() == "Gerar 3 Variações"
            tooltip_controls = page.evaluate(
                """() => [
                    'studio-style-theme', 'studio-wallpaper-mode',
                    'studio-wallpaper-preset', 'studio-ken-burns',
                    'studio-transparent', 'studio-gen-alpha',
                    'studio-motion-effect', 'studio-entry-effect'
                ].every(id => {
                    const node = document.getElementById(id);
                    return Boolean(node && node.getAttribute('data-tooltip'));
                })"""
            )
            assert tooltip_controls is True

            # Auto-preview ao clicar no card, sem clicar em Preview.
            page.locator('[data-card-kind="chart"]').click()
            page.wait_for_function(
                "() => { const img = document.getElementById("
                "'studio-preview-img'); return Boolean(img && "
                "img.style.display !== 'none' && img.complete && "
                "img.naturalWidth > 0); }",
                timeout=30000,
            )
            badge = page.locator("#studio-preview-example-badge")
            expect(badge).to_be_visible(timeout=5000)
            expect(badge).to_contain_text("Preview com dados de exemplo")
            assert any(
                request.get("kind") == "chart" for request in preview_requests
            )

            # Tooltips de schema aplicados aos campos derivados.
            page.wait_for_function(
                "() => { const input = document.querySelector("
                "'[data-studio-field=\"title\"]');"
                " return Boolean(input && input.getAttribute('data-tooltip')); }",
                timeout=10000,
            )
            title_tip = page.locator(
                '[data-studio-field="title"]'
            ).get_attribute("data-tooltip")
            assert title_tip

            # Controles Ken Burns / Wallpaper / Transparência.
            assert page.locator("#studio-ken-burns").count() == 1
            assert page.locator("#studio-transparent").count() == 1
            assert page.locator("#studio-wallpaper-mode").count() == 1
            page.locator("#studio-ken-burns").check()
            page.locator("#studio-transparent").check()
            style = page.evaluate("() => window.CardStudio.collectStyle()")
            assert style["ken_burns"] is True
            assert style["motion_effect"] == "ken_burns_subtle"
            assert style["alpha"] is True

            # Estilo Aleatório altera os controles e agenda preview.
            before = page.evaluate(
                "() => ({"
                " theme: document.getElementById('studio-style-theme').value,"
                " accent: document.getElementById('studio-accent-color').value,"
                " effect: document.getElementById('studio-entry-effect').value,"
                " motion: document.getElementById('studio-motion-effect').value,"
                " wp: document.getElementById('studio-wallpaper-preset').value"
                "})"
            )
            page.locator("#studio-random-style-btn").click()
            after = page.evaluate(
                "() => ({"
                " theme: document.getElementById('studio-style-theme').value,"
                " accent: document.getElementById('studio-accent-color').value,"
                " effect: document.getElementById('studio-entry-effect').value,"
                " motion: document.getElementById('studio-motion-effect').value,"
                " wp: document.getElementById('studio-wallpaper-preset').value"
                "})"
            )
            assert before != after

            # Edição de campo esconde badge de exemplo e agenda preview debounced.
            previous_src = page.locator("#studio-preview-img").get_attribute("src")
            page.locator('[data-studio-field="title"]').fill("Título Editado E2E")
            expect(badge).to_be_hidden(timeout=5000)
            page.wait_for_function(
                "() => (document.getElementById('studio-preview-status')"
                "?.textContent || '').includes('Preview automático atualizado')",
                timeout=15000,
            )
            page.wait_for_function(
                "(previous) => (document.getElementById('studio-preview-img')"
                "?.getAttribute('src') || '') !== previous",
                arg=previous_src,
                timeout=15000,
            )
            assert page.evaluate(
                "() => window.CardStudio.collectPayload().title"
            ) == "Título Editado E2E"

            # Templates HTML: schema dinâmico + auto-preview sem botão Preview.
            page.locator('[data-subtab="templates"]').click()
            template_card = page.locator(
                '.template-card[data-template-slug="tpl-schema-v13"]'
            )
            template_card.wait_for(timeout=10000)
            template_cards = page.locator("#tpl-list .template-card")
            assert template_cards.count() >= 2
            for card_index in range(template_cards.count()):
                list_card = template_cards.nth(card_index)
                list_slug = list_card.get_attribute("data-template-slug") or ""
                thumb = list_card.locator("img.template-card-thumb")
                assert thumb.count() == 1
                assert thumb.get_attribute("loading") == "lazy"
                assert thumb.get_attribute("alt") == "Preview"
                thumb_src = thumb.get_attribute("src") or ""
                assert thumb_src.startswith(
                    f"/api/templates/{list_slug}/thumb?v="
                )
                actions_ok = list_card.locator(
                    ".template-actions button"
                ).evaluate_all(
                    "els => els.length > 0 && els.every(btn => "
                    "Boolean(btn.querySelector('svg.ui-icon')) && "
                    "Boolean(btn.getAttribute('data-tooltip')))"
                )
                assert actions_ok, list_slug
                list_card.scroll_into_view_if_needed()
                deadline = time.time() + 5.0
                thumb_loaded = False
                while time.time() < deadline:
                    if thumb.evaluate(
                        "img => Boolean(img && img.complete && img.naturalWidth > 0)"
                    ):
                        thumb_loaded = True
                        break
                    page.wait_for_timeout(50)
                assert thumb_loaded, f"thumb não carregou para {list_slug}"
            template_card.locator("button", has_text="Selecionar").click()
            page.wait_for_function(
                "() => document.querySelectorAll("
                "'#tpl-schema-fields input[data-tpl-schema-field]').length === 2",
                timeout=10000,
            )
            schema_inputs = page.locator(
                "#tpl-schema-fields input[data-tpl-schema-field]"
            )
            assert [
                schema_inputs.nth(i).get_attribute("data-tpl-schema-field")
                for i in range(2)
            ] == ["titulo", "subtitulo"]
            page.wait_for_function(
                "() => { const img = document.getElementById('tpl-preview-img');"
                " return Boolean(img && img.style.display !== 'none' && "
                "img.complete && img.naturalWidth > 0); }",
                timeout=60000,
            )
            # Regressão schemaFields: campo dinâmico digitado vai no sample_data.
            schema_inputs.nth(0).fill("Título Schema Exato V14")
            deadline = time.time() + 15.0
            schema_value_sent = False
            while time.time() < deadline:
                page.wait_for_timeout(100)
                for preview_body in template_preview_bodies:
                    sample = preview_body.get("sample_data")
                    if (
                        isinstance(sample, dict)
                        and sample.get("titulo") == "Título Schema Exato V14"
                    ):
                        schema_value_sent = True
                        break
                if schema_value_sent:
                    break
            assert schema_value_sent, template_preview_bodies
            body_count = len(template_preview_bodies)
            schema_inputs.nth(0).fill("")
            deadline = time.time() + 15.0
            schema_cleared = False
            while time.time() < deadline:
                page.wait_for_timeout(100)
                for preview_body in template_preview_bodies[body_count:]:
                    sample = preview_body.get("sample_data")
                    if not isinstance(sample, dict) or not sample.get("titulo"):
                        schema_cleared = True
                        break
                if schema_cleared:
                    break
            assert schema_cleared, template_preview_bodies[body_count:]
            assert any(
                method == "GET" and url.endswith("/api/templates/tpl-schema-v13/schema")
                for method, url in template_requests
            )
            assert any(
                method == "POST"
                and url.endswith("/api/templates/tpl-schema-v13/preview")
                for method, url in template_requests
            )
            assert page.locator("#tpl-ken-burns").count() == 1
            assert page.locator("#tpl-transparent").count() == 1
            assert page.locator("#tpl-wallpaper-preset").count() == 1
            new_btn = page.locator("#tpl-new-btn")
            expect(new_btn).to_contain_text("+ Novo Template HTML")
            for button_id in (
                "tpl-save-btn",
                "tpl-clear-btn",
                "tpl-preview-btn",
                "tpl-render-btn",
                "tpl-new-btn",
            ):
                editor_btn = page.locator(f"#{button_id}")
                assert editor_btn.locator("svg.ui-icon").count() == 1, button_id
            page.locator("#tpl-name").fill("Vai Limpar")
            new_btn.click()
            assert page.locator("#tpl-name").input_value() == ""
            assert errors == [], errors
        finally:
            browser.close()


def test_ingest_style_variants_randomize_and_logs_viewer_v13_e2e(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    settings, repo, app = _make_app(tmp_path)
    noop = _NoopPipeline(settings, repo)
    app = create_app(
        settings,
        repo,
        SemanticSearchEngine(repo, FakeEmbedder()),
        pipeline=cast(IngestPipeline, noop),
    )
    media_dir = tmp_path / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    approved_path = media_dir / "approved.mp4"
    approved_path.write_bytes(b"approved-video")
    reject_path = media_dir / "reject.mp4"
    reject_path.write_bytes(b"reject-video")
    approved_record = repo.create_asset(
        AssetCreate(
            file_path=approved_path,
            sha256=hashlib.sha256(b"approved-video").hexdigest(),
            source_type="test",
            duration_sec=1.0,
            width=320,
            height=180,
            status="inbox",
            title="Aprovado Logs",
        )
    )
    reject_record = repo.create_asset(
        AssetCreate(
            file_path=reject_path,
            sha256=hashlib.sha256(b"reject-video").hexdigest(),
            source_type="test",
            duration_sec=1.0,
            width=320,
            height=180,
            status="inbox",
            title="Rejeitado Logs",
        )
    )
    errors: list[str] = []
    captured_payloads: list[dict[str, object]] = []

    with _running_server(app) as base, sync_playwright() as pw:
        with httpx.Client(timeout=5.0) as client:
            approved_response = client.post(
                f"{base}/api/assets/{approved_record.id}/approve"
            )
            assert approved_response.status_code == 200
            rejected_response = client.post(
                f"{base}/api/assets/{reject_record.id}/reject"
            )
            assert rejected_response.status_code == 200
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950})
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )

            def _capture_ingest(request: object) -> None:
                url = getattr(request, "url", "")
                method = getattr(request, "method", "")
                if method == "POST" and str(url).endswith("/api/jobs/ingest"):
                    post_data = getattr(request, "post_data_json", None)
                    if isinstance(post_data, dict):
                        captured_payloads.append(
                            cast(dict[str, object], post_data)
                        )

            page.on("request", _capture_ingest)
            page.goto(base + "/")
            page.locator('[data-tab="ingest"]').click()
            page.locator("#ingest-recipe-bar .recipe-pill").first.wait_for(
                timeout=10000
            )
            page.locator("#ingest-urls").fill("https://example.com/artigo")
            page.locator("#ingest-style-variants").select_option(
                ["site_elegant_3d", "site_distant_wallpaper"]
            )
            page.locator("#ingest-randomize-btn").click()
            expect(page.locator("#ingest-randomize-styles")).to_be_checked()
            assert (
                page.locator("#ingest-randomize-btn").get_attribute(
                    "aria-pressed"
                )
                == "true"
            )
            page.locator("#ingest-btn").click()
            deadline = time.time() + 10.0
            while time.time() < deadline and not captured_payloads:
                time.sleep(0.05)
            assert captured_payloads
            payload = captured_payloads[0]
            assert payload["style_variants"] == [
                "site_elegant_3d",
                "site_distant_wallpaper",
            ]
            assert payload["randomize_styles"] is True

            # Logs verbosos: filtro por categoria + detalhes expansíveis.
            page.locator('[data-tab="system"]').click()
            page.locator("#logs-viewer").wait_for(timeout=15000)
            logger_filter = page.locator("#logs-logger-filter")
            logger_filter.wait_for(timeout=10000)
            options_text = page.evaluate(
                "() => Array.from(document.querySelectorAll("
                "'#logs-logger-filter option')).map(o => o.textContent)"
            )
            assert options_text == [
                "Todos",
                "Curadoria",
                "Ingestão",
                "Jobs",
                "Render",
                "Web",
            ]
            logger_filter.select_option("curation")
            page.wait_for_function(
                "() => { const box = document.getElementById('logs-viewer');"
                " const text = box ? box.textContent : '';"
                " return text.includes('asset_approved') && "
                "text.includes('asset_rejected_deleted'); }",
                timeout=15000,
            )
            entries = page.locator("#logs-viewer details.log-entry")
            assert entries.count() >= 2
            assert "asset_approved" in page.locator("#logs-viewer").inner_text()
            assert (
                "asset_rejected_deleted"
                in page.locator("#logs-viewer").inner_text()
            )
            first_details = entries.first.locator("summary")
            first_details.click()
            open_details = entries.first.locator(".log-details-json")
            assert open_details.is_visible()
            assert '"asset_id"' in open_details.inner_text()
            assert errors == [], errors
        finally:
            browser.close()


def test_studio_variants_and_smart_dropzone_v14_e2e(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    _settings, repo, app = _make_app(tmp_path)
    errors: list[str] = []
    variant_payloads: list[dict[str, object]] = []
    uploads: list[dict[str, str]] = []

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 950})
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )

            def _capture_variants(request: object) -> None:
                url = str(getattr(request, "url", ""))
                method = str(getattr(request, "method", ""))
                if (
                    method != "POST"
                    or not url.endswith("/api/cards/generate-variants")
                ):
                    return
                raw = getattr(request, "post_data", None)
                if not raw:
                    return
                try:
                    parsed = json.loads(str(raw))
                except ValueError:
                    return
                if isinstance(parsed, dict):
                    variant_payloads.append(cast(dict[str, object], parsed))

            page.on("request", _capture_variants)
            page.goto(base + "/")
            page.locator('[data-tab="ingest"]').click()
            page.locator('[data-subtab="studio"]').click()
            page.locator('[data-card-kind="stat"]').wait_for(timeout=15000)
            page.locator('[data-card-kind="stat"]').click()
            page.wait_for_function(
                "() => { const img = document.getElementById("
                "'studio-preview-img'); return Boolean(img && "
                "img.style.display !== 'none' && img.complete && "
                "img.naturalWidth > 0); }",
                timeout=30000,
            )

            # Gerar 3 Variações cria 3 assets distintos com randomize=true.
            page.locator("#studio-gen-duration").fill("0.3")
            page.locator("#studio-gen-fps").fill("24")
            page.locator("#studio-gen-tags").fill("tema:variantes-v14")
            page.locator("#studio-generate-variants-btn").click()
            deadline = time.time() + 90.0
            variants: list[object] = []
            while time.time() < deadline:
                page.wait_for_timeout(200)
                variants = [
                    asset
                    for asset in repo.list_assets(limit=100)
                    if "tema:variantes-v14" in (asset.tags or [])
                ]
                if len(variants) >= 3:
                    break
            assert len(variants) == 3, variants
            variant_ids = {getattr(item, "id", None) for item in variants}
            variant_paths = {str(getattr(item, "file_path", "")) for item in variants}
            assert len(variant_ids) == 3
            assert len(variant_paths) == 3
            assert variant_payloads
            first_variant_payload = variant_payloads[0]
            assert first_variant_payload["kind"] == "stat"
            assert first_variant_payload["count"] == 3
            assert first_variant_payload["randomize"] is True
            expect(page.locator("#studio-report")).to_contain_text(
                "3", timeout=5000
            )

            # Smart Dropzone unificada: imagem, vídeo, áudio e HTML.
            page.locator('[data-subtab="upload"]').click()
            page.locator("#smart-dropzone-panel").wait_for(timeout=5000)
            drop_script = """({name, content, mime}) => {
                const file = new File([content], name, { type: mime });
                const dt = new DataTransfer();
                dt.items.add(file);
                const zone = document.getElementById('upload-dropzone');
                const opts = {
                    bubbles: true, cancelable: true, dataTransfer: dt
                };
                zone.dispatchEvent(new DragEvent('dragover', opts));
                zone.dispatchEvent(new DragEvent('drop', opts));
            }"""

            page.evaluate(
                drop_script,
                {"name": "foto-smart.png", "content": "png", "mime": "image/png"},
            )
            page.wait_for_function(
                "() => document.getElementById('upload-dropzone')"
                ".dataset.smartKind === 'image'",
                timeout=5000,
            )
            assert page.evaluate(
                "() => { const btn = document.getElementById('upload-image-btn');"
                " return btn.classList.contains('smart-primary') && "
                "btn.getAttribute('data-smart-route') === '/api/upload/image'; }"
            )
            assert page.locator("#smart-image-options").is_visible()
            checkbox = page.get_by_label("Gerar B-roll animado")
            assert checkbox.count() == 1
            checkbox.check()
            animation_select = page.locator("#smart-image-animation-mode")
            option_labels = animation_select.locator("option").evaluate_all(
                "els => els.map(el => el.textContent)"
            )
            assert option_labels == [
                "Ken Burns",
                "3D Orbit",
                "3D Tilt",
                "3D Zoom",
            ]
            animation_select.select_option("3d_orbit")

            def _handle_upload(route: Any) -> None:
                req = route.request
                raw = req.post_data_buffer or b""
                uploads.append(
                    {
                        "url": req.url,
                        "body": raw.decode("utf-8", "ignore"),
                    }
                )
                route.fulfill(
                    status=201,
                    content_type="application/json",
                    body="[]",
                )

            page.route("**/api/upload/image", _handle_upload)
            page.locator("#upload-image-btn").click()
            deadline = time.time() + 10.0
            while time.time() < deadline and not uploads:
                page.wait_for_timeout(100)
            assert uploads
            assert uploads[0]["url"].endswith("/api/upload/image")
            upload_body = uploads[0]["body"]
            assert 'name="file"' in upload_body
            assert 'name="generate_broll"' in upload_body
            assert "true" in upload_body
            assert 'name="animation_mode"' in upload_body
            assert "3d_orbit" in upload_body

            page.evaluate(
                drop_script,
                {"name": "clipe-smart.mp4", "content": "mp4", "mime": "video/mp4"},
            )
            page.wait_for_function(
                "() => document.getElementById('upload-dropzone')"
                ".dataset.smartKind === 'video'",
                timeout=5000,
            )
            assert page.evaluate(
                "() => { const btn = document.getElementById('upload-media-btn');"
                " return btn.classList.contains('smart-primary') && "
                "btn.getAttribute('data-smart-route') === '/api/upload/media'; }"
            )
            assert page.locator("#smart-image-options").is_hidden()

            page.evaluate(
                drop_script,
                {"name": "trilha-smart.wav", "content": "wav", "mime": "audio/wav"},
            )
            page.wait_for_function(
                "() => document.getElementById('upload-dropzone')"
                ".dataset.smartKind === 'audio'",
                timeout=5000,
            )
            audio_hint = page.locator("#smart-dropzone-hint").inner_text()
            assert "SFX" in audio_hint
            assert "Música (BGM)" in audio_hint
            assert page.evaluate(
                "() => ['upload-sfx-btn', 'upload-music-btn'].every(id => "
                "document.getElementById(id).classList.contains('smart-choice'))"
            )

            html_content = "<main><h2>Smart Drop HTML V14</h2></main>"
            page.evaluate(
                drop_script,
                {
                    "name": "smart-drop-v14.html",
                    "content": html_content,
                    "mime": "text/html",
                },
            )
            page.wait_for_function(
                "() => document.getElementById('tab-ingest')"
                ".classList.contains('active') && document.querySelector("
                "'#tab-ingest .subtab-btn[data-subtab=\"templates\"]')"
                ".classList.contains('active') && "
                "document.getElementById('tpl-html').value.includes("
                "'Smart Drop HTML V14')",
                timeout=10000,
            )
            assert page.locator("#tpl-html").input_value() == html_content
            assert page.locator("#tpl-name").input_value() == "smart-drop-v14"
            expect(page.locator("#toast")).to_contain_text("HTML", timeout=5000)

            page.evaluate(
                """({content}) => {
                    const file = new File(
                        [content], 'editor-drop.html', { type: 'text/html' }
                    );
                    const dt = new DataTransfer();
                    dt.items.add(file);
                    const area = document.getElementById('tpl-html');
                    const opts = {
                        bubbles: true, cancelable: true, dataTransfer: dt
                    };
                    area.dispatchEvent(new DragEvent('dragover', opts));
                    area.dispatchEvent(new DragEvent('drop', opts));
                }""",
                {"content": "<p>Editor Drop V14</p>"},
            )
            page.wait_for_function(
                "() => document.getElementById('tpl-html')"
                ".value.includes('Editor Drop V14') && "
                "document.getElementById('tpl-name').value === 'editor-drop'",
                timeout=10000,
            )
            assert errors == [], errors
        finally:
            browser.close()
