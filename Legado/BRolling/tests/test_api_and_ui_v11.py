"""Testes da Fase 5 v0.11.0: endpoints de wallpapers, pós-composição e UI."""

from __future__ import annotations

import hashlib
import io
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import FakeEmbedder
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.media.ffmpeg import (
    encode_png_stream,
    probe_media,
)
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.render.cards import CARD_EXAMPLES
from broll_factory.render.wallpapers import WALLPAPER_PRESETS
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

STATIC_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "broll_factory"
    / "api"
    / "static"
)


class _FakePipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        _ = (urls, kwargs)
        return BatchIngestReport()

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        _ = (url, kwargs)
        return []


def _make_client(
    tmp_path: Path, *, api_token: str | None = None
) -> tuple[Settings, AssetRepository, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
    )
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake = _FakePipeline(settings, repo)
    app = create_app(
        settings,
        repo,
        engine,
        cast(IngestPipeline, fake),
        embedder=FakeEmbedder(),
    )
    return settings, repo, TestClient(app)


def _png_bytes(
    size: tuple[int, int] = (64, 48),
    color: tuple[int, int, int] = (20, 180, 90),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _write_alpha_mov(path: Path) -> Path:
    buffer = io.BytesIO()
    Image.new("RGBA", (160, 120), (30, 144, 255, 170)).save(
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


def _register_video(
    repo: AssetRepository,
    path: Path,
    *,
    has_alpha: bool,
    media_type: str = "video",
    tags: list[str] | None = None,
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(b"dummy-media-" + path.name.encode("utf-8"))
    thumb = path.with_suffix(".png")
    Image.new("RGB", (32, 32), (120, 80, 200)).save(thumb, format="PNG")
    digest = hashlib.sha256(
        (path.name + str(has_alpha) + media_type).encode("utf-8")
    ).hexdigest()
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=digest,
            thumb_path=thumb,
            source_type="website",
            duration_sec=0.75,
            width=160,
            height=120,
            has_alpha=has_alpha,
            status="inbox",
            title="alpha master clip",
            media_type=cast(Any, media_type),
        ),
        tags=tags or ["tipo:site3d", "uso:alpha"],
    )
    return int(record.id)


# -- /api/wallpapers e /wallpapers/{name} --------------------------------------------


def test_wallpapers_upload_list_get_delete_and_errors(tmp_path: Path) -> None:
    settings, _repo, client = _make_client(tmp_path)
    listed = client.get("/api/wallpapers")
    assert listed.status_code == 200
    body = listed.json()
    assert len(body["presets"]) == len(WALLPAPER_PRESETS)
    assert {item["id"] for item in body["presets"]} == set(WALLPAPER_PRESETS)
    assert all(
        item["label"] and item["preview_css"] for item in body["presets"]
    )
    assert body["images"] == []

    png = _png_bytes()
    upload = client.post(
        "/api/wallpapers",
        files={"file": ("fundo.png", png, "image/png")},
    )
    assert upload.status_code == 201, upload.text
    saved = upload.json()
    assert saved["name"] == "fundo.png"
    assert saved["size_bytes"] == len(png)
    assert saved["url"] == "/wallpapers/fundo.png"
    wallpapers_dir = settings.wallpapers_dir
    assert wallpapers_dir is not None
    assert (wallpapers_dir / "fundo.png").exists()

    listed_after = client.get("/api/wallpapers").json()
    assert listed_after["images"] == [
        {
            "name": "fundo.png",
            "size_bytes": len(png),
            "url": "/wallpapers/fundo.png",
        }
    ]

    served = client.get("/wallpapers/fundo.png")
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/png")
    assert served.content == png

    assert client.get("/wallpapers/nao-existe.png").status_code == 404
    traversal = client.get("/wallpapers/..%2F..%2Fsecret.txt")
    assert traversal.status_code in (400, 404)

    invalid_ext = client.post(
        "/api/wallpapers",
        files={"file": ("programa.exe", png, "application/octet-stream")},
    )
    assert invalid_ext.status_code == 400
    fake_image = client.post(
        "/api/wallpapers",
        files={"file": ("falso.png", b"nao sou imagem", "image/png")},
    )
    assert fake_image.status_code == 400
    assert not (wallpapers_dir / "falso.png").exists()

    deleted = client.delete("/api/wallpapers/fundo.png")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "name": "fundo.png"}
    assert not (wallpapers_dir / "fundo.png").exists()
    assert client.delete("/api/wallpapers/fundo.png").status_code == 404


def test_new_endpoints_require_token(tmp_path: Path) -> None:
    _settings, _repo, client = _make_client(tmp_path, api_token="segredo")
    png = _png_bytes()
    assert client.get("/api/wallpapers").status_code == 401
    assert client.post(
        "/api/wallpapers",
        files={"file": ("fundo.png", png, "image/png")},
    ).status_code == 401
    assert client.delete("/api/wallpapers/x.png").status_code == 401
    assert client.get("/wallpapers/x.png").status_code == 401
    assert client.post(
        "/api/assets/1/apply-wallpaper",
        json={"wallpaper": {"mode": "gradient"}},
    ).status_code == 401
    assert client.post(
        "/api/cards/extract-news-meta",
        json={"url": "https://example.com/news"},
    ).status_code == 401
    authorized = client.get(
        "/api/wallpapers", headers={"X-API-Key": "segredo"}
    )
    assert authorized.status_code == 200


# -- /api/assets/{id}/apply-wallpaper ------------------------------------------------


def test_apply_wallpaper_creates_opaque_mp4_and_preserves_master(
    tmp_path: Path,
) -> None:
    _settings, repo, client = _make_client(tmp_path)
    mov_path = _write_alpha_mov(tmp_path / "alpha.mov")
    asset_id = _register_video(repo, mov_path, has_alpha=True)
    response = client.post(
        f"/api/assets/{asset_id}/apply-wallpaper",
        json={
            "wallpaper": {
                "mode": "gradient",
                "color_a": "#ff0000",
                "color_b": "#0000ff",
                "angle_deg": 135.0,
            },
            "extra_tags": ["tema:wallpaper"],
            "auto_approve": True,
        },
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["id"] != asset_id
    assert created["media_type"] == "video"
    assert created["has_alpha"] is False
    assert created["status"] == "approved"
    assert "uso:fullscreen" in created["tags"]
    assert "uso:alpha" not in created["tags"]
    assert "tema:wallpaper" in created["tags"]
    created_path = Path(created["file_path"])
    assert created_path.exists()
    assert created_path.suffix == ".mp4"
    info = probe_media(created_path)
    assert info.has_alpha is False
    assert (info.width, info.height) == (160, 120)
    assert created["thumb_path"] is not None
    assert Path(created["thumb_path"]).exists()
    assert created["dhash"]

    master = repo.get_asset(asset_id)
    assert master is not None
    assert master.has_alpha is True
    assert Path(master.file_path).exists()
    assert "uso:alpha" in master.tags


def test_apply_wallpaper_rejects_invalid_asset_and_mode(tmp_path: Path) -> None:
    _settings, repo, client = _make_client(tmp_path)
    missing = client.post(
        "/api/assets/9999/apply-wallpaper",
        json={"wallpaper": {"mode": "gradient"}},
    )
    assert missing.status_code == 404

    opaque_id = _register_video(
        repo,
        tmp_path / "opaque.mp4",
        has_alpha=False,
        tags=["tipo:footage", "uso:fullscreen"],
    )
    opaque = client.post(
        f"/api/assets/{opaque_id}/apply-wallpaper",
        json={"wallpaper": {"mode": "gradient"}},
    )
    assert opaque.status_code == 400
    assert (
        "transparência" in opaque.json()["detail"].lower()
        or "alpha" in opaque.json()["detail"].lower()
    )

    audio_id = _register_video(
        repo,
        tmp_path / "audio.mov",
        has_alpha=True,
        media_type="sfx",
        tags=["sfx:click"],
    )
    audio = client.post(
        f"/api/assets/{audio_id}/apply-wallpaper",
        json={"wallpaper": {"mode": "gradient"}},
    )
    assert audio.status_code == 400

    alpha_id = _register_video(
        repo, tmp_path / "alpha2.mov", has_alpha=True
    )
    transparent = client.post(
        f"/api/assets/{alpha_id}/apply-wallpaper",
        json={"wallpaper": {"mode": "transparent"}},
    )
    assert transparent.status_code == 400


# -- /api/cards/extract-news-meta + cards com wallpapers_dir -------------------------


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


def test_extract_news_meta_endpoint(tmp_path: Path) -> None:
    _settings, _repo, client = _make_client(tmp_path)
    html = """
    <html><head>
    <meta property="og:title" content="Manchete da API">
    <meta property="og:site_name" content="Portal Teste">
    <meta property="og:description" content="Resumo curto. Outro ponto.">
    <meta property="article:published_time" content="2026-03-01T10:00:00Z">
    <meta property="article:section" content="Tecnologia">
    <script type="application/ld+json">
    {"@type":"NewsArticle","publisher":{"name":"Portal LD"}}
    </script>
    </head><body>Corpo completo da matéria.</body></html>
    """
    with _serve_news(html) as url:
        response = client.post(
            "/api/cards/extract-news-meta", json={"url": url}
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["headline"] == "Manchete da API"
    assert body["source_name"] == "Portal Teste"
    assert body["summary"] == "Resumo curto. Outro ponto."
    assert body["published_at"] == "2026-03-01T10:00:00Z"
    assert body["category"] == "Tecnologia"
    assert body["key_points"] == ["Resumo curto.", "Outro ponto."]
    invalid = client.post(
        "/api/cards/extract-news-meta",
        json={"url": "ftp://example.com/noticia"},
    )
    assert invalid.status_code == 400


def test_cards_preview_and_generate_repass_wallpapers_dir(
    tmp_path: Path,
) -> None:
    settings, repo, client = _make_client(tmp_path)
    png = _png_bytes((80, 60), (200, 80, 40))
    upload = client.post(
        "/api/wallpapers",
        files={"file": ("fundo.png", png, "image/png")},
    )
    assert upload.status_code == 201
    payload: dict[str, Any] = dict(CARD_EXAMPLES["news_brief"])
    payload["style"] = {
        "wallpaper": {"mode": "image", "image_name": "fundo.png"}
    }
    preview = client.post(
        "/api/cards/preview",
        json={"kind": "news_brief", "payload": payload},
    )
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-type"] == "image/png"
    assert preview.content.startswith(b"\x89PNG")

    transparent = client.post(
        "/api/cards/preview",
        json={
            "kind": "chapter_title",
            "payload": {
                "title": "Capítulo",
                "alpha": False,
                "style": {"wallpaper": {"mode": "transparent"}},
            },
        },
    )
    assert transparent.status_code == 200, transparent.text
    with Image.open(io.BytesIO(transparent.content)) as image:
        rgba = image.convert("RGBA")
        pixel = rgba.getpixel((4, 4))
        assert isinstance(pixel, tuple)
        assert int(pixel[3]) == 0

    generated = client.post(
        "/api/cards/generate",
        json={
            "kind": "news_brief",
            "payload": payload,
            "duration_sec": 0.25,
            "fps": 24,
            "auto_approve": True,
        },
    )
    assert generated.status_code == 201, generated.text
    record = generated.json()
    assert "tipo:news" in record["tags"]
    assert "uso:fullscreen" in record["tags"]
    assert record["status"] == "approved"
    assert record["has_alpha"] is False
    assert Path(record["file_path"]).exists()
    assert settings.wallpapers_dir is not None
    assert len(repo.list_assets(limit=20)) >= 1


# -- WebUI v0.11: marcadores, curvas/zoom/wallpapers e segurança estática -----------


def test_ui_v11_markers_and_safe_static_files(tmp_path: Path) -> None:
    _settings, _repo, client = _make_client(tmp_path)
    html = client.get("/").text
    for marker in [
        "v0.11",
        "ingest-scroll-easing",
        "ingest-camera-easing",
        "ingest-zoom-easing",
        "ingest-zoom-start",
        "ingest-zoom-end",
        "ingest-viewport-mode",
        "ingest-site-aspect",
        "ingest-show-chrome",
        "ingest-wallpaper-mode",
        "ingest-wallpaper-preset",
        "ingest-wallpaper-image",
        "ingest-wallpaper-color-a",
        "ingest-wallpaper-color-b",
        "ingest-wallpaper-file",
        "ingest-wallpaper-upload-btn",
        "ingest-wallpaper-remove-btn",
        'value="fill" selected',
        'value="adaptive" selected',
        'value="slow_fast_slow" selected',
        'value="ease_in_out_cubic" selected',
        'value="ease_in_out_sine" selected',
        'value="desktop" selected',
        "drawer-wallpaper-section",
        "drawer-wallpaper-mode",
        "drawer-wallpaper-preset",
        "drawer-wallpaper-image",
        "drawer-apply-wallpaper-btn",
        "Aplicar Wallpaper (criar versão opaca MP4)",
        "studio-card-types",
        "studio-news-url",
        "studio-extract-news-btn",
        "Puxar dados da URL",
        "studio-entry-easing",
        "studio-motion-easing",
        "studio-exit-easing",
        "studio-motion-intensity",
        "studio-wallpaper-mode",
        "studio-wallpaper-preset",
        "studio-wallpaper-image",
        "studio-wallpaper-file",
        "13 tipos de card",
    ]:
        assert marker in html, marker

    app_js = client.get("/static/app.js").text
    helpers_js = client.get("/static/ui_helpers.js").text
    studio_js = client.get("/static/card_studio.js").text
    for name, text in [
        ("app.js", app_js),
        ("ui_helpers.js", helpers_js),
        ("card_studio.js", studio_js),
    ]:
        assert "innerHTML" not in text, name

    for field in [
        "scroll_easing",
        "camera_easing",
        "zoom_easing",
        "zoom_start",
        "zoom_end",
        "viewport_mode",
        "aspect_preset",
        "show_chrome",
        "wallpaper",
    ]:
        assert field in app_js, field
    assert "/api/wallpapers" in app_js
    assert "/api/wallpapers" in helpers_js
    assert "/api/assets/" in helpers_js
    assert "apply-wallpaper" in helpers_js
    assert "drawer-apply-wallpaper-btn" in helpers_js
    assert "/api/cards/extract-news-meta" in studio_js
    assert "entry_easing" in studio_js
    assert "motion_easing" in studio_js
    assert "exit_easing" in studio_js
    assert "motion_intensity" in studio_js
    for kind in ["news_brief", "lower_third", "chapter_title", "metric_grid"]:
        assert kind in studio_js, kind
    assert "Notícia Resumida" in studio_js
    for kind in ["news_brief", "lower_third", "chapter_title", "metric_grid"]:
        assert kind in helpers_js, kind

    css = client.get("/static/styles.css").text
    assert ".wallpaper-grid" in css
    assert ".wallpaper-thumb" in css
    assert ".drawer-wallpaper-section" in css
    assert ".compact-controls" in css
    combined = (html + css).casefold()
    for marker in ["cdn", "https://cdn", "unpkg", "jsdelivr", "fonts.googleapis"]:
        assert marker not in combined, marker
