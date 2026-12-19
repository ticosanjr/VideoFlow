"""Testes da Fase 6 v0.11.0: CLI/MCP v0.11 e E2E Playwright final."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import shutil
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder, FakePipeline
from fastapi import FastAPI
from PIL import Image

import broll_factory.cli as cli_module
from broll_factory.api.server import create_app
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.mcp_server import (
    apply_wallpaper_to_broll,
    call_guarded,
    configure_mcp,
    extract_news_brief_metadata,
    mcp,
)
from broll_factory.media.ffmpeg import encode_png_stream, probe_media
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.render.renderer import SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


class _CapturingPipeline:
    last: _CapturingPipeline | None = None

    def __init__(
        self, settings: Settings, repo: AssetRepository, embedder: object = None
    ) -> None:
        _ = (settings, repo, embedder)
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []
        _CapturingPipeline.last = self

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.batch_calls.append({"urls": urls, **kwargs})
        return BatchIngestReport()


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _write_alpha_mov(path: Path) -> Path:
    buffer = io.BytesIO()
    Image.new("RGBA", (160, 120), (40, 160, 220, 180)).save(
        buffer, format="PNG"
    )
    frames = [buffer.getvalue()] * 6
    encode_png_stream(
        iter(frames),
        path,
        fps=8,
        alpha=True,
        alpha_format="mov",
    )
    return path


def _register_alpha_asset(
    repo: AssetRepository,
    mov_path: Path,
    *,
    status: str = "inbox",
) -> int:
    thumb = mov_path.with_suffix(".png")
    Image.new("RGB", (32, 32), (80, 120, 200)).save(thumb, format="PNG")
    info = probe_media(mov_path)
    record = repo.create_asset(
        AssetCreate(
            file_path=mov_path,
            sha256=hashlib.sha256(mov_path.read_bytes()).hexdigest(),
            thumb_path=thumb,
            source_type="website",
            duration_sec=float(info.duration_sec),
            width=int(info.width),
            height=int(info.height),
            has_alpha=True,
            status=cast(Any, status),
            title="alpha e2e clip",
            media_type="video",
        ),
        tags=["tipo:site3d", "uso:alpha"],
    )
    return int(record.id)


def _register_opaque_asset(repo: AssetRepository, path: Path) -> int:
    path.write_bytes(b"opaque-video")
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            source_type="footage",
            duration_sec=1.0,
            width=160,
            height=120,
            has_alpha=False,
            title="opaque clip",
            media_type="video",
        ),
        tags=["tipo:footage", "uso:fullscreen"],
    )
    return int(record.id)


# -- CLI -----------------------------------------------------------------------------


def test_cli_ingest_new_site_flags_forwarded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _CapturingPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingPipeline)
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--scroll-easing",
            "linear",
            "--camera-easing",
            "ease_in_out_quint",
            "--zoom-easing",
            "spring_soft",
            "--zoom-start",
            "1.2",
            "--zoom-end",
            "0.95",
            "--viewport-mode",
            "mobile",
            "--site-aspect",
            "portrait_9_16",
            "--no-chrome",
            "--wallpaper-preset",
            "sunset_warm",
            "--window-fit",
            "fill",
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    instance = _CapturingPipeline.last
    assert instance is not None
    config = cast(SiteRenderConfig, instance.batch_calls[0]["site_config"])
    assert config.scroll_easing == "linear"
    assert config.camera_easing == "ease_in_out_quint"
    assert config.zoom_easing == "spring_soft"
    assert config.zoom_start == pytest.approx(1.2)
    assert config.zoom_end == pytest.approx(0.95)
    assert config.viewport_mode == "mobile"
    assert config.aspect_preset == "portrait_9_16"
    assert config.show_chrome is False
    assert config.window_fit == "fill"
    assert config.wallpaper is not None
    assert config.wallpaper.mode == "preset"
    assert config.wallpaper.preset == "sunset_warm"


def test_cli_ingest_wallpaper_image_path_becomes_data_uri(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _CapturingPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingPipeline)
    image_path = tmp_path / "fundo.png"
    Image.new("RGB", (32, 24), (10, 20, 30)).save(image_path, format="PNG")
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--wallpaper-image",
            str(image_path),
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    instance = _CapturingPipeline.last
    assert instance is not None
    config = cast(SiteRenderConfig, instance.batch_calls[0]["site_config"])
    assert config.wallpaper is not None
    assert config.wallpaper.mode == "image"
    assert config.wallpaper.image_data_uri is not None
    assert config.wallpaper.image_data_uri.startswith("data:image/png;base64,")


def test_cli_apply_wallpaper_creates_new_mp4_and_preserves_master(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = tmp_path / "data"
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    mov_path = _write_alpha_mov(tmp_path / "master.mov")
    asset_id = _register_alpha_asset(repo, mov_path)
    code = main(
        [
            "apply-wallpaper",
            str(asset_id),
            "--preset",
            "ocean_deep",
            "--blur",
            "2",
            "--dim",
            "0.2",
            "--approve",
            "--tag",
            "tema:cli",
            "--no-embed",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    created = json.loads(out)
    assert created["id"] != asset_id
    assert created["has_alpha"] is False
    assert created["status"] == "approved"
    assert "uso:fullscreen" in created["tags"]
    assert "tema:cli" in created["tags"]
    assert "uso:alpha" not in created["tags"]
    created_path = Path(created["file_path"])
    assert created_path.exists()
    assert created_path.suffix == ".mp4"
    info = probe_media(created_path)
    assert info.has_alpha is False
    master = repo.get_asset(asset_id)
    assert master is not None
    assert master.has_alpha is True
    assert Path(master.file_path).exists()


def test_cli_apply_wallpaper_missing_asset_returns_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "apply-wallpaper",
            "9999",
            "--no-embed",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 1
    captured = capsys.readouterr()
    assert "não encontrado" in captured.err.lower()
    assert "Traceback" not in captured.err


def test_cli_card_accepts_new_kinds_preview(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload_path = tmp_path / "news.json"
    payload_path.write_text(
        json.dumps(
            {
                "source_name": "Portal",
                "headline": "Manchete CLI v0.11",
                "summary": "Resumo.",
            }
        ),
        encoding="utf-8",
    )
    preview = tmp_path / "news.png"
    code = main(
        [
            "card",
            "news_brief",
            "--payload-json",
            str(payload_path),
            "--preview-out",
            str(preview),
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    assert preview.is_file()


# -- MCP -----------------------------------------------------------------------------


def _configure_real(tmp_path: Path) -> tuple[Settings, AssetRepository]:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=IngestPipeline(settings, repo, FakeEmbedder()),
        embedder=FakeEmbedder(),
    )
    return settings, repo


def test_mcp_apply_wallpaper_to_broll_and_validation(tmp_path: Path) -> None:
    _settings_obj, repo = _configure_real(tmp_path)
    mov_path = _write_alpha_mov(tmp_path / "mcp-master.mov")
    asset_id = _register_alpha_asset(repo, mov_path)
    result = call_guarded(
        apply_wallpaper_to_broll,
        asset_id,
        {
            "mode": "gradient",
            "color_a": "#ff0000",
            "color_b": "#0000ff",
        },
        ["tema:mcp"],
        True,
    )
    assert result["ok"] is True, result
    assert result["has_alpha"] is False
    assert result["status"] == "approved"
    assert "uso:fullscreen" in result["tags"]
    assert "tema:mcp" in result["tags"]
    assert Path(str(result["file_path"])).exists()

    opaque_id = _register_opaque_asset(repo, tmp_path / "opaque.mp4")
    invalid = call_guarded(
        apply_wallpaper_to_broll,
        opaque_id,
        {"mode": "gradient"},
    )
    assert invalid["ok"] is False
    assert invalid["error_code"] == "validation_error"
    missing = call_guarded(
        apply_wallpaper_to_broll, 9999, {"mode": "gradient"}
    )
    assert missing["ok"] is False
    assert missing["error_code"] == "asset_not_found"


def test_mcp_extract_news_brief_metadata(tmp_path: Path) -> None:
    _settings_obj, _repo = _configure_real(tmp_path)
    html = """
    <html><head>
    <meta property="og:title" content="Manchete MCP">
    <meta property="og:site_name" content="Portal MCP">
    <meta property="og:description" content="Resumo MCP.">
    </head><body></body></html>
    """
    with _serve_news(html) as url:
        direct = extract_news_brief_metadata(url)
        assert direct["headline"] == "Manchete MCP"
        assert direct["source_name"] == "Portal MCP"
        guarded = call_guarded(extract_news_brief_metadata, url)
        assert guarded["ok"] is True
        assert guarded["headline"] == "Manchete MCP"
    invalid = call_guarded(
        extract_news_brief_metadata, "ftp://example.com/noticia"
    )
    assert invalid["ok"] is False
    assert invalid["error_code"] == "validation_error"


def test_mcp_new_tools_registered(tmp_path: Path) -> None:
    _configure_real(tmp_path)
    names = {tool.name for tool in asyncio.run(mcp.list_tools())}
    assert {
        "apply_wallpaper_to_broll",
        "extract_news_brief_metadata",
    } <= names


# -- E2E Playwright v0.11.0 ----------------------------------------------------------


class _NewsHandler(BaseHTTPRequestHandler):
    body: bytes = b""

    def do_GET(self) -> None:
        body = type(self).body
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@contextmanager
def _serve_news(html: str) -> Iterator[str]:
    _NewsHandler.body = html.encode("utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _NewsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/noticia"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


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


def test_e2e_v11_studio_news_ingest_controls_and_drawer_wallpaper(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, FakePipeline(repo)),
        embedder=FakeEmbedder(),
    )
    mov_path = _write_alpha_mov(tmp_path / "drawer-alpha.mov")
    asset_id = _register_alpha_asset(repo, mov_path, status="approved")
    news_html = """
    <html><head>
    <meta property="og:title" content="Manchete E2E">
    <meta property="og:site_name" content="Portal E2E">
    <meta property="og:description" content="Primeiro ponto. Segundo ponto.">
    <meta property="article:published_time" content="2026-04-01T12:00:00Z">
    <meta property="article:section" content="Tecnologia">
    </head><body></body></html>
    """
    js_errors: list[str] = []
    with (
        _serve_news(news_html) as news_url,
        _running_server(app) as base,
        sync_playwright() as pw,
    ):
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.on("pageerror", lambda exc: js_errors.append(str(exc)))
            page.on(
                "console",
                lambda msg: js_errors.append(msg.text)
                if msg.type == "error" and "favicon" not in msg.text
                else None,
            )
            page.goto(base + "/")
            page.wait_for_selector('[data-tab="ingest"]', timeout=15000)

            # Ingestão: curvas, zoom, mobile e wallpaper.
            page.locator('[data-tab="ingest"]').click()
            page.locator("#ingest-scroll-easing").select_option("linear")
            page.locator("#ingest-camera-easing").select_option(
                "ease_in_out_quint"
            )
            page.locator("#ingest-zoom-easing").select_option("spring_soft")
            page.locator("#ingest-zoom-start").fill("1.2")
            page.locator("#ingest-zoom-end").fill("0.95")
            page.locator("#ingest-viewport-mode").select_option("mobile")
            page.locator("#ingest-site-aspect").select_option("portrait_9_16")
            page.locator("#ingest-show-chrome").uncheck()
            page.locator("#ingest-site-window-fit").select_option("fill")
            page.locator("#ingest-wallpaper-mode").select_option("gradient")
            page.locator("#ingest-wallpaper-preset").select_option(
                "sunset_warm"
            )
            assert page.locator("#ingest-viewport-mode").input_value() == "mobile"
            assert (
                page.locator("#ingest-wallpaper-mode").input_value()
                == "gradient"
            )

            # Estúdio: 13 cards + news_brief + extração de metadados.
            page.locator('[data-subtab="studio"]').click()
            page.wait_for_selector(
                '[data-card-kind="news_brief"]', timeout=15000
            )
            assert page.locator("[data-card-kind]").count() == 13
            page.locator('[data-card-kind="news_brief"]').click()
            page.wait_for_selector("#studio-news-fetch", state="visible")
            page.locator("#studio-news-url").fill(news_url)
            page.locator("#studio-extract-news-btn").click()
            page.wait_for_function(
                "() => { const n = document.querySelector("
                "'[data-studio-field=\"headline\"]');"
                " return Boolean(n && n.value === 'Manchete E2E'); }",
                timeout=15000,
            )
            source_value = page.locator(
                '[data-studio-field="source_name"]'
            ).input_value()
            assert source_value == "Portal E2E"
            page.locator("#studio-entry-easing").select_option("spring_soft")
            page.locator("#studio-motion-intensity").fill("1.5")
            page.locator("#studio-wallpaper-mode").select_option("gradient")
            style = page.evaluate("() => window.CardStudio.collectStyle()")
            assert style["entry_easing"] == "spring_soft"
            assert float(style["motion_intensity"]) == pytest.approx(1.5)
            assert style["wallpaper"]["mode"] == "gradient"

            # Drawer: Aplicar Wallpaper em asset alpha gera novo MP4.
            page.locator('[data-tab="gallery"]').click()
            page.wait_for_selector(".gallery-card", timeout=15000)
            gallery_card = page.locator(
                f'.gallery-card:has(.batch-select[value="{asset_id}"])'
            ).first
            gallery_card.get_by_role(
                "button", name="Detalhes / Editar"
            ).click()
            page.wait_for_selector("#asset-drawer.open", timeout=10000)
            page.wait_for_selector(
                "#drawer-wallpaper-section", state="visible", timeout=10000
            )
            page.locator("#drawer-wallpaper-mode").select_option("gradient")
            page.locator("#drawer-apply-wallpaper-btn").click()
            deadline = time.time() + 30.0
            created_records = []
            while time.time() < deadline:
                assets = repo.list_assets(limit=20)
                created_records = [
                    asset for asset in assets if asset.id != asset_id
                ]
                if created_records:
                    break
                time.sleep(0.25)
            assert created_records, "asset composto não foi criado"
            created = created_records[0]
            assert created.has_alpha is False
            assert "uso:fullscreen" in created.tags
            assert Path(created.file_path).exists()
            master = repo.get_asset(asset_id)
            assert master is not None and master.has_alpha is True
            page.keyboard.press("Escape")
            assert js_errors == [], js_errors
        finally:
            browser.close()
