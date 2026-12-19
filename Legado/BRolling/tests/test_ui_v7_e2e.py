"""Testes da Fase 5 v0.7: E2E real da WebUI reformulada (Playwright)."""

from __future__ import annotations

import hashlib
import shutil
import socket
import subprocess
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


def _make_app(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, SemanticSearchEngine, FastAPI]:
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
    return settings, repo, engine, app


def _create_video(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    color: str,
    tags: list[str],
    *,
    status: str = "inbox",
) -> int:
    media_path = tmp_path / f"{name}.mp4"
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:d=0.5:r=24",
            "-pix_fmt",
            "yuv420p",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    thumb_path = tmp_path / f"{name}.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb_path, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(name.encode("utf-8")).hexdigest(),
            thumb_path=thumb_path,
            source_type="footage",
            duration_sec=0.5,
            width=640,
            height=360,
            title=name,
        ),
        tags=tags,
    )
    if status != "inbox":
        repo.set_status(record.id, cast(AssetStatus, status))
    return record.id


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


def test_ui_helpers_no_innerhtml_and_served(tmp_path: Path) -> None:
    _settings, _repo, _engine, app = _make_app(tmp_path)
    client = TestClient(app)
    helpers = client.get("/static/ui_helpers.js")
    assert helpers.status_code == 200
    assert "javascript" in helpers.headers.get("content-type", "")
    assert "__BrollUI" in helpers.text
    assert "innerHTML" not in helpers.text
    assert "innerHTML" not in client.get("/static/app.js").text
    assert "64011" not in helpers.text  # smoke: conteúdo é o bundle atual da UI


def test_ui_v7_e2e_journey(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    _settings, repo, _engine, app = _make_app(tmp_path)
    first = _create_video(repo, tmp_path, "inbox-first", "red", ["tipo:footage"])
    second = _create_video(repo, tmp_path, "inbox-second", "orange", ["tipo:footage"])
    gallery_asset = _create_video(
        repo,
        tmp_path,
        "gallery-asset",
        "blue",
        ["ent:ana", "tipo:footage"],
        status="approved",
    )

    console_errors: list[str] = []

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})

            def _on_console(message: object) -> None:
                text = getattr(message, "text", "")
                mtype = getattr(message, "type", "")
                if mtype == "error" and "favicon" not in str(text):
                    console_errors.append(str(text))

            page.on("console", _on_console)
            page.on("pageerror", lambda exc: console_errors.append(str(exc)))

            page.goto(base + "/")
            page.locator(".card").first.wait_for(timeout=15000)

            # Tooltips presentes nas abas principais.
            assert page.locator("[data-tooltip]").count() >= 10

            # Inbox: checkbox preservado + navegação J sem destruir o DOM.
            card1 = page.locator(f'.card[data-asset-id="{first}"]')
            card1.locator(".batch-select").check()
            page.evaluate(
                "window.__card1 = document.querySelector("
                f"'.card[data-asset-id=\"{first}\"]')"
            )
            card1.click(position={"x": 20, "y": 20})
            page.evaluate(
                "() => { if (document.activeElement) { document.activeElement.blur(); } }"
            )
            page.mouse.move(30, 30)

            def _wait_active(expected: int) -> None:
                deadline = time.time() + 5.0
                while time.time() < deadline:
                    active_id = page.evaluate(
                        "() => document.querySelector('.card.active')?.dataset.assetId"
                    )
                    if active_id == str(expected):
                        return
                    time.sleep(0.1)
                raise AssertionError(f"card ativo esperado {expected}, veio {active_id}")

            # Fila vem em ordem newest-first: o card clicado é o último índice,
            # então "k" sobe para o próximo (segundo asset) e "j" volta.
            page.keyboard.press("k")
            _wait_active(second)
            page.keyboard.press("j")
            _wait_active(first)
            page.keyboard.press("k")
            _wait_active(second)
            dom_state = page.evaluate(
                "() => ({"
                "connected: !!(window.__card1 && window.__card1.isConnected), "
                "checked: !!(window.__card1 && window.__card1.querySelector('.batch-select')"
                " && window.__card1.querySelector('.batch-select').checked)"
                "})"
            )
            assert dom_state == {"connected": True, "checked": True}

            # Editor inline do card: salvar tag e remover via chip contra a API real.
            active_card = page.locator(f'.card[data-asset-id="{second}"]')
            tag_input = active_card.locator(".tag-chip-editor-input")
            assert tag_input.is_visible()
            tag_input.fill("ent:teste")
            tag_input.press("Enter")
            deadline = time.time() + 10.0
            while time.time() < deadline:
                record = repo.get_asset(second)
                if record is not None and "ent:teste" in record.tags:
                    break
                time.sleep(0.2)
            record = repo.get_asset(second)
            assert record is not None and "ent:teste" in record.tags

            chip_locator = active_card.locator(
                ".tag-chip-editor-chips .tag-chip", has_text="ent:teste"
            ).first
            chip_locator.locator("button.chip-remove").click()
            deadline = time.time() + 10.0
            while time.time() < deadline:
                record = repo.get_asset(second)
                if record is not None and "ent:teste" not in record.tags:
                    break
                time.sleep(0.2)
            record = repo.get_asset(second)
            assert record is not None and "ent:teste" not in record.tags

            # Galeria + Drawer: editar título/creator persiste; Escape fecha.
            page.locator('[data-tab="gallery"]').click()
            page.locator(".gallery-card").first.wait_for(timeout=15000)
            gallery_card = page.locator(
                f'.gallery-card:has(.batch-select[value="{gallery_asset}"])'
            ).first
            gallery_card.get_by_role("button", name="Detalhes / Editar").click()
            page.locator("#asset-drawer.open").wait_for(timeout=10000)
            page.locator("#drawer-title").fill("Titulo Editado")
            page.locator("#drawer-creator").fill("@ana")
            page.locator("#drawer-save-btn").click()
            deadline = time.time() + 10.0
            while time.time() < deadline:
                record = repo.get_asset(gallery_asset)
                if record is not None and record.title == "Titulo Editado":
                    break
                time.sleep(0.2)
            record = repo.get_asset(gallery_asset)
            assert record is not None
            assert record.title == "Titulo Editado"
            assert record.creator == "@ana"
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            drawer_open = page.evaluate(
                "() => document.querySelector('#asset-drawer')?.classList.contains('open')"
            )
            assert drawer_open is False

            # Ingestão: sub-abas + Estúdio Quote (preview + gerar B-roll).
            page.locator('[data-tab="ingest"]').click()
            page.locator('[data-subtab="upload"]').click()
            page.locator("#upload-dropzone").wait_for(timeout=10000)
            page.locator('[data-subtab="studio"]').click()
            page.locator("#studio-mode").select_option("quote")
            page.locator("#quote-text").fill("Citacao gerada no E2E")
            page.locator("#quote-author").fill("Autor E2E")
            page.locator("#studio-duration").fill("1")
            page.locator("#manual-preview-btn").click()
            preview_img = page.locator("#manual-preview-img")
            preview_img.wait_for(state="visible", timeout=30000)
            deadline = time.time() + 10.0
            natural = 0
            while time.time() < deadline:
                natural = int(
                    page.evaluate(
                        "() => document.querySelector('#manual-preview-img')?.naturalWidth || 0"
                    )
                )
                if natural > 0:
                    break
                time.sleep(0.3)
            assert natural > 0

            page.locator("#quote-generate-btn").click()
            deadline = time.time() + 60.0
            found_quote = False
            while time.time() < deadline:
                quotes = [
                    asset
                    for asset in repo.list_assets(limit=10000)
                    if "tipo:quote" in asset.tags
                ]
                if quotes:
                    found_quote = True
                    break
                time.sleep(0.5)
            assert found_quote

            # Sistema: MCP config + GC dry-run com saída legível.
            page.locator('[data-tab="system"]').click()
            page.locator("#mcp-config-code").wait_for(timeout=15000)
            deadline = time.time() + 10.0
            mcp_text = ""
            while time.time() < deadline:
                mcp_text = page.locator("#mcp-config-code").text_content() or ""
                if "broll-factory" in mcp_text:
                    break
                time.sleep(0.3)
            assert "broll-factory" in mcp_text

            page.locator("#maintenance-gc-dry-btn").click()
            page.locator("#maintenance-output").wait_for(timeout=15000)
            deadline = time.time() + 15.0
            output_text = ""
            while time.time() < deadline:
                output_text = (
                    page.locator("#maintenance-output").text_content() or ""
                )
                if "orphan" in output_text:
                    break
                time.sleep(0.3)
            assert "orphan" in output_text

            # Navega pelas 6 abas sem erros JS no console.
            for tab in ("inbox", "gallery", "ingest", "entities", "script", "system"):
                page.locator(f'[data-tab="{tab}"]').click()
                page.wait_for_timeout(250)
            page.wait_for_timeout(500)
            assert console_errors == []
        finally:
            browser.close()
