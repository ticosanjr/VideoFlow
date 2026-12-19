"""Testes da Fase 4 v0.10: Estúdio Visual de Cards + paleta Ctrl+K (Playwright)."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder, FakePipeline
from fastapi import FastAPI

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine

STATIC_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "broll_factory"
    / "api"
    / "static"
)


def _make_app(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, FastAPI]:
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


def test_ui_v10_static_no_innerhtml_or_cdn() -> None:
    for name in ("card_studio.js", "app.js", "ui_helpers.js"):
        text = (STATIC_DIR / name).read_text(encoding="utf-8")
        assert "innerHTML" not in text, name
    combined = (
        (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        + (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
    ).casefold()
    for marker in ["https://cdn", "unpkg", "jsdelivr", "fonts.googleapis"]:
        assert marker not in combined


def test_ui_v10_studio_flow_and_command_palette(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    _settings, repo, app = _make_app(tmp_path)
    js_errors: list[str] = []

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
            page.goto(base + "/")

            # Estúdio de Cards: selecionar stat + exemplo + customização.
            page.locator('[data-tab="ingest"]').click()
            page.locator('[data-subtab="studio"]').click()
            page.wait_for_selector(
                '[data-card-kind="stat"]', timeout=15000
            )
            page.locator('[data-card-kind="stat"]').click()
            page.locator("#studio-load-example-btn").click()
            label_value = page.locator(
                '[data-studio-field="label"]'
            ).input_value()
            assert label_value

            page.locator("#studio-style-theme").select_option("neon")
            page.locator("#studio-entry-effect").select_option("flip_in")
            page.evaluate(
                "() => { const input = document.getElementById("
                "'studio-accent-color'); input.value = '#ff8800';"
                " input.dispatchEvent(new Event('input', {bubbles: true})); }"
            )

            # Salvar preset customizado e conferir persistência.
            page.locator("#studio-preset-name").fill("meu-estilo-e2e")
            page.locator("#studio-save-preset-btn").click()
            page.wait_for_function(
                "() => [...document.querySelectorAll("
                "'#studio-preset option')].some("
                "o => o.value === 'meu-estilo-e2e')",
                timeout=15000,
            )
            assert any(
                record.name == "meu-estilo-e2e"
                for record in repo.list_card_presets()
            )

            # Scrubber + preview PNG.
            page.evaluate(
                "() => { const s = document.getElementById("
                "'studio-sample-t'); s.value = '70';"
                " s.dispatchEvent(new Event('input', {bubbles: true})); }"
            )
            assert "70%" in page.locator(
                "#studio-sample-t-label"
            ).inner_text()
            page.locator("#studio-preview-btn").click()
            page.wait_for_function(
                "() => { const img = document.getElementById("
                "'studio-preview-img'); return img && img.style.display"
                " !== 'none' && img.naturalWidth > 0; }",
                timeout=30000,
            )

            # Gerar B-roll real via API do Estúdio.
            page.locator("#studio-generate-btn").click()
            deadline = time.time() + 90.0
            generated = None
            while time.time() < deadline:
                matches = [
                    record
                    for record in repo.list_assets(limit=50)
                    if "tipo:stat" in record.tags
                ]
                if matches:
                    generated = matches[0]
                    break
                time.sleep(0.25)
            assert generated is not None

            # Excluir o preset customizado.
            page.locator("#studio-preset").select_option("meu-estilo-e2e")
            page.locator("#studio-delete-preset-btn").click()
            page.wait_for_function(
                "() => ![...document.querySelectorAll("
                "'#studio-preset option')].some("
                "o => o.value === 'meu-estilo-e2e')",
                timeout=15000,
            )
            assert repo.list_card_presets() == []

            # Paleta Ctrl+K: filtrar "gráfico" e abrir o card chart.
            page.keyboard.press("Control+k")
            page.wait_for_selector("#cmd-palette", state="visible", timeout=5000)
            page.locator("#cmd-palette-input").fill("gráfico")
            page.locator(".cmd-item", has_text="Gráfico").first.click()
            page.wait_for_function(
                "() => document.querySelector("
                "'[data-card-kind=\"chart\"]')?.classList.contains('active')",
                timeout=10000,
            )
            page.keyboard.press("Escape")

            assert js_errors == [], js_errors
        finally:
            browser.close()


def test_ui_v10_all_tabs_without_js_errors(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    _settings, _repo, app = _make_app(tmp_path)
    js_errors: list[str] = []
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
            page.goto(base + "/")
            for tab in (
                "inbox",
                "gallery",
                "ingest",
                "entities",
                "script",
                "system",
            ):
                page.locator(f'[data-tab="{tab}"]').click()
                page.wait_for_timeout(300)
            page.locator('[data-tab="ingest"]').click()
            for subtab in ("urls", "upload", "studio"):
                page.locator(f'[data-subtab="{subtab}"]').click()
                page.wait_for_timeout(300)
            assert js_errors == [], js_errors
        finally:
            browser.close()
