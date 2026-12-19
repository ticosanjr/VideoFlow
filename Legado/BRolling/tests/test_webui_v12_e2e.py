"""Testes E2E v0.12.0: WebUI Collection/Inbox, Receitas, Preview por link e Templates HTML."""

from __future__ import annotations

import hashlib
import shutil
import socket
import subprocess
import threading
import time
import wave
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, cast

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
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine

STATIC_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "broll_factory"
    / "api"
    / "static"
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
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
        embedder=FakeEmbedder(),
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


def _write_video(path: Path, color: str) -> Path:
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
            f"color=c={color}:s=320x180:d=0.2:r=12",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return path


def _write_image(path: Path, color: tuple[int, int, int]) -> Path:
    Image.new("RGB", (800, 450), color).save(path, format="PNG")
    return path


def _write_wav(path: Path) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * 800)
    return path


def _register_asset(
    repo: AssetRepository,
    *,
    path: Path,
    name: str,
    media_type: Literal["video", "image", "sfx", "music"],
    title: str,
    status: str,
    tags: list[str],
    source_url: str | None = None,
    labels: list[str] | None = None,
    width: int = 320,
    height: int = 180,
    duration_sec: float = 0.2,
) -> int:
    thumb = path.with_suffix(".thumb.png")
    Image.new("RGB", (32, 32), (120, 80, 200)).save(thumb, format="PNG")
    digest = hashlib.sha256(f"{name}-{path}".encode()).hexdigest()
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=digest,
            thumb_path=thumb,
            source_url=source_url,
            source_type=media_type,
            duration_sec=duration_sec,
            width=width,
            height=height,
            media_type=media_type,
            title=title,
            labels=list(labels or []),
        ),
        tags=tags,
    )
    if status == "approved":
        repo.set_status(record.id, "approved")
    return int(record.id)


def test_webui_v12_static_favicon_and_safe_assets(tmp_path: Path) -> None:
    _settings_obj, _repo, app = _make_app(tmp_path)
    client = TestClient(app)
    favicon = client.get("/static/favicon.svg")
    assert favicon.status_code == 200
    assert favicon.headers["content-type"].startswith("image/svg+xml")
    assert 'viewBox="0 0 64 64"' in favicon.text
    assert "#0f172a" in favicon.text and "#4f8cff" in favicon.text
    assert "#38bdf8" in favicon.text and "#ffffff" in favicon.text

    for path in sorted(STATIC_DIR.glob("*.js")):
        text = path.read_text(encoding="utf-8")
        assert "innerHTML" not in text, path.name
    combined = "".join(
        path.read_text(encoding="utf-8")
        for path in [
            STATIC_DIR / "index.html",
            STATIC_DIR / "styles.css",
            *sorted(STATIC_DIR.glob("*.js")),
        ]
    ).casefold()
    for marker in ["https://cdn", "unpkg", "jsdelivr", "fonts.googleapis"]:
        assert marker not in combined


def test_webui_v12_e2e_full_flow(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    _settings_obj, repo, app = _make_app(tmp_path)
    repo.create_label("Canal E2E", color="#ff8800", description="label e2e")
    _register_asset(
        repo,
        path=_write_video(tmp_path / "aprovado.mp4", "blue"),
        name="aprovado",
        media_type="video",
        title="Vídeo Aprovado Azul",
        status="approved",
        tags=["tema:video"],
    )
    approved_image = _register_asset(
        repo,
        path=_write_image(tmp_path / "imagem.png", (200, 40, 40)),
        name="imagem",
        media_type="image",
        title="Imagem Aprovada Vermelha",
        status="approved",
        tags=["tipo:image"],
        labels=["canal-e2e"],
        width=800,
        height=450,
        duration_sec=0.0,
    )
    image_path = repo.get_asset(approved_image)
    assert image_path is not None
    original_image_bytes = Path(image_path.file_path).read_bytes()
    _register_asset(
        repo,
        path=_write_wav(tmp_path / "whoosh.wav"),
        name="whoosh",
        media_type="sfx",
        title="SFX Aprovado Whoosh",
        status="approved",
        tags=["sfx:whoosh"],
        width=0,
        height=0,
    )
    _register_asset(
        repo,
        path=_write_wav(tmp_path / "music.wav"),
        name="music",
        media_type="music",
        title="Música Aprovada Tech",
        status="approved",
        tags=["music:tech"],
        width=0,
        height=0,
    )
    inbox_video = _register_asset(
        repo,
        path=_write_video(tmp_path / "inbox.mp4", "red"),
        name="inbox",
        media_type="video",
        title="Vídeo Inbox",
        status="inbox",
        tags=["tema:inbox"],
        source_url="https://example.com/inbox-origem",
    )

    errors: list[str] = []

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.on(
                "pageerror",
                lambda exc: errors.append(f"pageerror: {exc}"),
            )
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )
            page.goto(base + "/")

            brand_img = page.locator(".brand img")
            brand_img.wait_for(timeout=10000)
            assert brand_img.is_visible()
            page.wait_for_function(
                "() => { const img = document.querySelector('.brand img');"
                " return Boolean(img && img.complete && img.naturalWidth > 0); }",
                timeout=10000,
            )

            # -- Collection: somente aprovados, busca live e 4 tipos --------------
            page.locator('[data-tab="gallery"]').click()
            page.locator(".gallery-card").first.wait_for(timeout=15000)
            assert page.locator(".gallery-card").count() == 4
            grid_text = page.locator("#gallery-grid").inner_text()
            assert "Vídeo Inbox" not in grid_text
            assert "Vídeo Aprovado Azul" in grid_text

            page.locator("#gallery-q").fill("Azul")
            page.wait_for_function(
                "() => document.querySelectorAll('.gallery-card').length === 1",
                timeout=10000,
            )
            assert "Vídeo Aprovado Azul" in page.locator("#gallery-grid").inner_text()
            page.locator("#gallery-clear-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('.gallery-card').length === 4",
                timeout=10000,
            )

            expected_tabs = [
                ("video", "Vídeo Aprovado Azul"),
                ("image", "Imagem Aprovada Vermelha"),
                ("sfx", "SFX Aprovado Whoosh"),
                ("music", "Música Aprovada Tech"),
            ]
            for media_type, expected_title in expected_tabs:
                page.locator(
                    f'.gallery-type-tab[data-gallery-type="{media_type}"]'
                ).click()
                page.wait_for_function(
                    "(title) => {"
                    " const cards = document.querySelectorAll('.gallery-card');"
                    " return cards.length === 1"
                    " && (cards[0].textContent || '').includes(title);"
                    " }",
                    arg=expected_title,
                    timeout=10000,
                )
                assert page.locator("#gallery-media-type").input_value() == media_type
                assert expected_title in page.locator("#gallery-grid").inner_text()
            page.locator('.gallery-type-tab[data-gallery-type="image"]').click()
            page.wait_for_function(
                "(title) => {"
                " const cards = document.querySelectorAll('.gallery-card');"
                " return cards.length === 1"
                " && (cards[0].textContent || '').includes(title);"
                " }",
                arg="Imagem Aprovada Vermelha",
                timeout=10000,
            )
            assert page.locator(".gallery-card img.gallery-image").count() == 1

            # Gerar B-roll a partir da imagem aprovada, preservando o original.
            image_card = page.locator(".gallery-card").first
            details = image_card.locator("details.card-details")
            if details.count() and not details.evaluate("node => node.open"):
                details.locator("summary").click()
            generate_btn = page.locator(
                ".gallery-card button", has_text="Gerar B-roll (Vídeo)"
            ).first
            generate_btn.click()
            deadline = time.time() + 60.0
            child = None
            while time.time() < deadline:
                children = [
                    asset
                    for asset in repo.list_assets(limit=50)
                    if asset.parent_asset_id == approved_image
                    and asset.media_type == "video"
                ]
                if children:
                    child = children[0]
                    break
                time.sleep(0.3)
            assert child is not None
            assert child.source_url is None
            assert Path(child.file_path).exists()
            preserved_image = repo.get_asset(approved_image)
            assert preserved_image is not None
            assert preserved_image.media_type == "image"
            assert Path(preserved_image.file_path).read_bytes() == original_image_bytes

            # -- Inbox: edição inline + tags/labels + saída suave -----------------
            page.locator('[data-tab="inbox"]').click()
            inbox_card = page.locator(f'.card[data-asset-id="{inbox_video}"]')
            inbox_card.wait_for(timeout=15000)
            assert inbox_card.locator(".source-link").count() == 1
            assert inbox_card.locator(".inline-edit-box").count() == 1
            inbox_card.locator(".inline-title-input").fill("Título Inline E2E")
            inbox_card.locator(".inline-save-btn").click()
            deadline = time.time() + 10.0
            while time.time() < deadline:
                current = repo.get_asset(inbox_video)
                if current is not None and current.title == "Título Inline E2E":
                    break
                time.sleep(0.2)
            current = repo.get_asset(inbox_video)
            assert current is not None and current.title == "Título Inline E2E"

            tag_input = inbox_card.locator(".tag-chip-editor-input")
            tag_input.fill("OpenAI Mac")
            tag_input.press("Enter")
            deadline = time.time() + 10.0
            while time.time() < deadline:
                current = repo.get_asset(inbox_video)
                if current is not None and "tema:openai-mac" in current.tags:
                    break
                time.sleep(0.2)
            current = repo.get_asset(inbox_video)
            assert current is not None and "tema:openai-mac" in current.tags

            label_pill = inbox_card.locator(".label-pill", has_text="Canal E2E")
            assert label_pill.count() == 1
            label_pill.click()
            deadline = time.time() + 10.0
            while time.time() < deadline:
                current = repo.get_asset(inbox_video)
                if current is not None and "canal-e2e" in current.labels:
                    break
                time.sleep(0.2)
            current = repo.get_asset(inbox_video)
            assert current is not None and "canal-e2e" in current.labels

            inbox_card.locator("button", has_text="Aprovar (A)").click()
            page.wait_for_selector(".card.exiting-approve", timeout=5000)
            deadline = time.time() + 10.0
            while time.time() < deadline:
                current = repo.get_asset(inbox_video)
                if current is not None and current.status == "approved":
                    break
                time.sleep(0.1)
            current = repo.get_asset(inbox_video)
            assert current is not None
            assert current.status == "approved"
            assert current.title == "Título Inline E2E"
            assert "tema:openai-mac" in current.tags
            assert "canal-e2e" in current.labels

            # -- Ingestão: Receitas 1-clique + preview individual por link --------
            page.locator('[data-tab="ingest"]').click()
            page.locator("#ingest-recipe-bar .recipe-pill").first.wait_for(timeout=10000)
            assert page.locator(".recipe-pill").count() >= 11
            assert page.locator(".recipe-pill[data-tooltip]").count() >= 11
            page.locator(
                '.recipe-pill[data-recipe-slug="site_distant_wallpaper"]'
            ).click()
            assert page.locator("#ingest-window-distance").input_value() == "far"

            page.locator("#ingest-recipe-name").fill("Receita E2E")
            page.locator("#ingest-recipe-slug").fill("receita-e2e")
            page.locator("#ingest-save-recipe-btn").click()
            page.locator(
                '.recipe-pill[data-recipe-slug="receita-e2e"]'
            ).wait_for(timeout=10000)
            assert any(
                record.slug == "receita-e2e"
                for record in repo.list_custom_recipes()
            )

            page.locator("#ingest-urls").fill(
                "https://example.com/pagina-a\nhttps://example.com/pagina-b"
            )
            page.locator("#ingest-group-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('.link-recipe-select').length === 2",
                timeout=10000,
            )
            selects = page.locator(".link-recipe-select")
            assert selects.nth(0).input_value() == "site_elegant_3d"
            selects.nth(1).select_option("site_static_anchor")
            assert selects.nth(1).input_value() == "site_static_anchor"
            assert page.locator(".link-preview-row").count() == 2

            # -- Templates HTML: criar, preview Lorem Ipsum e render animado ------
            page.locator('[data-subtab="templates"]').click()
            page.locator("#tpl-name").wait_for(timeout=10000)
            page.locator("#tpl-name").fill("Template E2E")
            page.locator("#tpl-html").fill(
                "<div><h1 data-slot=\"title\"></h1></div>"
            )
            page.locator("#tpl-render-duration").fill("0.3")
            page.locator("#tpl-render-fps").fill("24")
            page.locator("#tpl-source-url").fill("https://example.com/tpl-e2e")
            page.locator("#tpl-save-btn").click()
            page.wait_for_function(
                "() => (document.getElementById('tpl-status')?.textContent || '')"
                ".includes('template-e2e')",
                timeout=10000,
            )
            page.locator("#tpl-preview-btn").click()
            page.wait_for_function(
                "() => { const img = document.getElementById('tpl-preview-img');"
                " return Boolean(img && img.style.display !== 'none'"
                " && img.complete && img.naturalWidth > 0); }",
                timeout=60000,
            )
            page.locator("#tpl-render-btn").click()
            deadline = time.time() + 60.0
            rendered_asset = None
            while time.time() < deadline:
                matches = [
                    asset
                    for asset in repo.list_assets(limit=50)
                    if asset.source_url == "https://example.com/tpl-e2e"
                ]
                if matches:
                    rendered_asset = matches[0]
                    break
                time.sleep(0.3)
            assert rendered_asset is not None
            assert rendered_asset.media_type == "video"
            assert rendered_asset.source_url == "https://example.com/tpl-e2e"
            assert Path(rendered_asset.file_path).exists()
            assert page.locator(
                '.template-card[data-template-slug="template-e2e"]'
            ).count() == 1

            assert errors == [], errors
        finally:
            browser.close()
