"""Testes da Fase 2 v0.6.1: E2E real da UI (Playwright) + tags/bpm da API."""

from __future__ import annotations

import hashlib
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
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.media.music_synth import synthesize_music
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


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
    color: tuple[int, int, int],
    tags: list[str],
) -> int:
    media_path = tmp_path / f"{name}.mp4"
    media_path.write_bytes(b"fake-video-" + name.encode("utf-8"))
    thumb_path = tmp_path / f"{name}.png"
    Image.new("RGB", (32, 32), color).save(thumb_path, format="PNG")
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
        ),
        tags=tags,
    )
    return record.id


def _status(repo: AssetRepository, asset_id: int) -> str:
    record = repo.get_asset(asset_id)
    assert record is not None
    return record.status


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


def test_ui_e2e_hover_preserves_dom_and_keyboard_guard(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    _settings, repo, _engine, app = _make_app(tmp_path)
    first = _create_video(repo, tmp_path, "first", (255, 0, 0), ["tipo:footage"])
    second = _create_video(repo, tmp_path, "second", (255, 128, 0), ["tipo:footage"])

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(base + "/")
            page.locator(".card").first.wait_for(timeout=10000)
            card1 = page.locator(f'.card[data-asset-id="{first}"]')
            card2 = page.locator(f'.card[data-asset-id="{second}"]')
            card1.locator(".batch-select").check()
            page.evaluate(
                "window.__card1 = document.querySelector("
                f"'.card[data-asset-id=\"{first}\"]')"
            )
            card2.hover()
            dom_state = page.evaluate(
                "() => ({"
                "connected: !!(window.__card1 && window.__card1.isConnected), "
                "checked: !!(window.__card1 && window.__card1.querySelector('.batch-select')"
                " && window.__card1.querySelector('.batch-select').checked)"
                "})"
            )
            assert dom_state == {"connected": True, "checked": True}

            page.evaluate(
                "() => { const node = document.querySelector("
                f"'.card[data-asset-id=\"{second}\"]');"
                " if (node) { node.dispatchEvent("
                "new MouseEvent('mouseenter', { bubbles: false })); } }"
            )
            assert page.evaluate(
                "() => document.querySelector('.card.active')?.dataset.assetId"
            ) == str(second)

            page.locator('[data-tab="gallery"]').click()
            page.wait_for_timeout(300)
            page.keyboard.press("a")
            page.wait_for_timeout(500)
            assert _status(repo, first) == "inbox"
            assert _status(repo, second) == "inbox"

            page.locator('[data-tab="inbox"]').click()
            card2.hover()
            assert (
                page.evaluate(
                    "() => document.querySelector('.card.active')?.dataset.assetId"
                )
                == str(second)
            )
            page.keyboard.press("a")
            deadline = time.time() + 5.0
            while time.time() < deadline and _status(repo, second) != "approved":
                time.sleep(0.1)
            assert _status(repo, second) == "approved"
        finally:
            browser.close()


def test_assets_tags_accepts_comma_and_repeated_params(tmp_path: Path) -> None:
    _settings, repo, _engine, app = _make_app(tmp_path)
    both = _create_video(
        repo, tmp_path, "both", (255, 0, 0), ["ent:ana", "tipo:footage"]
    )
    _create_video(repo, tmp_path, "only-ent", (0, 255, 0), ["ent:ana"])
    _create_video(repo, tmp_path, "only-tipo", (0, 0, 255), ["tipo:footage"])

    client = TestClient(app)
    comma = client.get("/api/assets", params={"tags": "ent:ana,tipo:footage"})
    assert comma.status_code == 200
    assert [asset["id"] for asset in comma.json()] == [both]

    repeated = client.get(
        "/api/assets", params=[("tags", "ent:ana"), ("tags", "tipo:footage")]
    )
    assert repeated.status_code == 200
    assert [asset["id"] for asset in repeated.json()] == [both]


def test_upload_music_empty_bpm_uses_estimate(tmp_path: Path) -> None:
    _settings, _repo, _engine, app = _make_app(tmp_path)
    source = synthesize_music("tech-pulse", tmp_path / "bed.wav", duration_sec=2.0)
    payload = source.read_bytes()
    client = TestClient(app)

    created = client.post(
        "/api/upload/music",
        files={"file": ("bed.wav", payload, "audio/wav")},
        data={"bpm": ""},
    )
    assert created.status_code == 201
    assert created.json()["media_type"] == "music"

    bad = client.post(
        "/api/upload/music",
        files={"file": ("bed.wav", payload, "audio/wav")},
        data={"bpm": "abc"},
    )
    assert bad.status_code == 400
