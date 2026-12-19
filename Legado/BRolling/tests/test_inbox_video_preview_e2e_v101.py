"""Testes da Fase 3 v0.10.1: preview de vídeo no Inbox e Lightbox (Playwright)."""

from __future__ import annotations

import hashlib
import io
import shutil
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
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.media.ffmpeg import encode_png_stream, probe_media
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _write_prores_mov(path: Path) -> Path:
    buffer = io.BytesIO()
    Image.new("RGBA", (160, 120), (30, 144, 255, 160)).save(
        buffer, format="PNG"
    )
    frame = buffer.getvalue()
    encode_png_stream(
        iter([frame] * 12),
        path,
        fps=12,
        alpha=True,
        alpha_format="mov",
    )
    return path


def _register_mov(repo: AssetRepository, mov_path: Path) -> int:
    digest = hashlib.sha256(mov_path.read_bytes()).hexdigest()
    info = probe_media(mov_path)
    record = repo.create_asset(
        AssetCreate(
            file_path=mov_path,
            sha256=digest,
            source_type="website",
            duration_sec=float(info.duration_sec),
            width=int(info.width),
            height=int(info.height),
            has_alpha=True,
            status="inbox",
            title="alpha preview clip",
            media_type="video",
        ),
        tags=["tipo:site3d", "uso:fullscreen"],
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


def test_inbox_video_preview_and_dedup_mode_e2e(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(settings, repo, engine, embedder=FakeEmbedder())
    mov_path = _write_prores_mov(tmp_path / "alpha.mov")
    asset_id = _register_mov(repo, mov_path)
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
            page.locator("#queue video").first.wait_for(timeout=15000)

            controls = page.evaluate(
                "() => { const v = document.querySelector('#queue video');"
                " return v ? v.controls : false; }"
            )
            assert controls is True
            inline_src = page.evaluate(
                "() => { const v = document.querySelector('#queue video');"
                " return v ? v.src : ''; }"
            )
            assert "web_preview=1" in inline_src
            page.wait_for_function(
                "() => { const v = document.querySelector('#queue video');"
                " return Boolean(v && v.readyState >= 1 && v.videoWidth > 0); }",
                timeout=30000,
            )
            assert (
                page.evaluate(
                    "() => document.querySelector('#queue video').videoWidth"
                )
                == 160
            )
            expect(page.locator("#queue")).to_contain_text("ALPHA (master .mov)")

            page.locator(
                "#queue button", has_text="Aprovar (A)"
            ).first.click()
            deadline = time.time() + 10.0
            stored = repo.get_asset(asset_id)
            while time.time() < deadline:
                stored = repo.get_asset(asset_id)
                if stored is not None and stored.status == "approved":
                    break
                time.sleep(0.05)
            assert stored is not None
            assert stored.status == "approved"

            page.locator('[data-tab="ingest"]').click()
            page.locator("#ingest-urls").fill(
                "https://example.com/pagina#:~:text=Um\n"
                "https://example.com/pagina#:~:text=Dois"
            )
            page.locator("#ingest-group-btn").click()
            expect(page.locator("#ingest-groups")).to_contain_text(
                "Criar 2", timeout=10000
            )
            page.locator("#ingest-site-dedup-mode").select_option("per_page")
            page.locator("#ingest-group-btn").click()
            expect(page.locator("#ingest-groups")).to_contain_text(
                "Criar 1", timeout=10000
            )
        finally:
            browser.close()
    assert console_errors == []
