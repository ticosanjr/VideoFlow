"""Testes da Fase 2 v0.12.0: auto-tagging por tipo, imagem vs vídeo e mídia embutida."""

from __future__ import annotations

import base64
import io
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

import broll_factory.pipeline.ingest as ingest_module
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.extractors.tweet import TweetData
from broll_factory.extractors.web import (
    WebCaptureResult,
    WebSessionConfig,
    _open_web_page,
    capture_website,
)
from broll_factory.logging_utils import configure_log_store, get_log_store
from broll_factory.media.ffmpeg import MediaInfo, encode_png_stream, probe_media
from broll_factory.pipeline import infer_smart_tags
from broll_factory.pipeline.ingest import IngestPipeline, classify_url
from broll_factory.pipeline.tagging import (
    domain_to_source_tag,
    extract_content_tags,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

_FORBIDDEN_BY_TYPE: dict[str, tuple[str, ...]] = {
    "video": ("sfx:", "music:", "img:"),
    "image": ("sfx:", "music:", "tipo:footage"),
    "sfx": ("music:", "orient:", "img:", "tema:"),
    "music": ("sfx:", "orient:", "img:", "tema:"),
}


def _png_bytes(
    size: tuple[int, int] = (160, 90),
    color: tuple[int, int, int] = (30, 180, 90),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _write_png(
    path: Path,
    size: tuple[int, int] = (160, 90),
    color: tuple[int, int, int] = (30, 180, 90),
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png_bytes(size, color))
    return path


def _write_tiny_video(
    path: Path, color: tuple[int, int, int] = (40, 90, 200)
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = _png_bytes((160, 90), color)
    encode_png_stream(iter([frame, frame]), path, fps=4)
    return path


def _settings(
    tmp_path: Path, *, web_extension_dirs: str = ""
) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        web_extension_dirs=web_extension_dirs,
    )
    settings.ensure_dirs()
    return settings


def _fake_ken_burns(
    image_path: Path,
    output_path: Path,
    duration_sec: float = 5.0,
    encoder: object = "auto",
    motion: object = "zoom_in",
    look_effect: object = "none",
    transition_effect: object = "none",
    **kwargs: object,
) -> MediaInfo:
    _ = (
        image_path,
        duration_sec,
        encoder,
        motion,
        look_effect,
        transition_effect,
        kwargs,
    )
    return probe_media(_write_tiny_video(Path(output_path)))


def _fake_render_video(
    payload: object,
    output_path: Path,
    options: object = None,
    *args: object,
    **kwargs: object,
) -> MediaInfo:
    _ = (payload, options, args, kwargs)
    return probe_media(_write_tiny_video(Path(output_path)))


# -- infer_smart_tags / helpers ----------------------------------------------


def test_infer_smart_tags_strict_namespace_separation() -> None:
    video_tags = infer_smart_tags(
        media_type="video",
        title="OpenAI Skydive Demo",
        description="Modelo local de vídeo",
        source_url="https://openai.com/blog/skydive",
        file_path=Path("clip.mov"),
        width=1920,
        height=1080,
        has_alpha=True,
    )
    assert "tipo:footage" in video_tags
    assert "fmt:mov" in video_tags
    assert "fmt:alpha" in video_tags
    assert "orient:landscape" in video_tags
    assert "src:openai" in video_tags
    assert "tema:openai" in video_tags
    for forbidden in _FORBIDDEN_BY_TYPE["video"]:
        assert not any(tag.startswith(forbidden) for tag in video_tags)

    image_tags = infer_smart_tags(
        media_type="image",
        title="Vídeo Técnico IA",
        source_url="https://helpx.adobe.com/br/photoshop",
        file_path=Path("foto.JPEG"),
        width=800,
        height=1200,
    )
    assert "tipo:image" in image_tags
    assert "fmt:jpg" in image_tags
    assert "orient:portrait" in image_tags
    assert "src:adobe" in image_tags
    assert "tema:video" in image_tags
    for forbidden in _FORBIDDEN_BY_TYPE["image"]:
        assert not any(tag.startswith(forbidden) for tag in image_tags)

    sfx_tags = infer_smart_tags(
        media_type="sfx",
        title="Whoosh transition",
        source_url="https://example.com/audio/sfx.wav",
        file_path=Path("whoosh.wav"),
    )
    assert "tipo:sfx" in sfx_tags
    assert "sfx:whoosh" in sfx_tags
    assert "fmt:wav" in sfx_tags
    assert "src:example" in sfx_tags
    for forbidden in _FORBIDDEN_BY_TYPE["sfx"]:
        assert not any(tag.startswith(forbidden) for tag in sfx_tags)

    music_tags = infer_smart_tags(
        media_type="music",
        title="Lofi chill beat",
        description="ambient pad",
        source_url="https://www.instagram.com/reel/abc",
        file_path=Path("trilha.flac"),
        bpm=85.0,
    )
    assert "tipo:music" in music_tags
    assert "uso:bgm" in music_tags
    assert "music:lofi" in music_tags
    assert "music:ambient" in music_tags
    assert "mood:calm" in music_tags
    assert "mood:slow" in music_tags
    assert "fmt:flac" in music_tags
    assert "src:instagram" in music_tags
    for forbidden in _FORBIDDEN_BY_TYPE["music"]:
        assert not any(tag.startswith(forbidden) for tag in music_tags)
    assert "mood:mid" in infer_smart_tags(media_type="music", bpm=100.0)
    assert "mood:fast" in infer_smart_tags(media_type="music", bpm=130.0)


def test_domain_source_tags_and_content_tags() -> None:
    assert domain_to_source_tag("https://openai.com/blog") == "src:openai"
    assert domain_to_source_tag("https://youtube.com/watch?v=1") == "src:youtube"
    assert domain_to_source_tag("https://x.com/a/status/1") == "src:x"
    assert domain_to_source_tag("https://instagram.com/p/1") == "src:instagram"
    assert domain_to_source_tag("https://facebook.com/x") == "src:facebook"
    assert domain_to_source_tag("https://helpx.adobe.com/br/x") == "src:adobe"
    assert domain_to_source_tag("not-a-url") == ""
    assert domain_to_source_tag(None) == ""

    tags = extract_content_tags(
        "Vídeo Técnico / IA!",
        max_tags=4,
        title="A OpenAI lança modelo",
        source_url="https://example.com/noticia/skydive",
    )
    assert tags[0] == "tema:video"
    assert "tema:tecnico" in tags
    assert "tema:openai" in tags
    assert len(tags) <= 4
    assert all(tag.startswith("tema:") for tag in tags)
    assert "tema:para" not in extract_content_tags("para com uma dos das")


# -- ingest_image_file / generate_broll_from_image ----------------------------


def test_ingest_image_file_and_generate_broll_from_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.create_label("Canal Teste")
    pipeline = IngestPipeline(settings, repo, None)
    monkeypatch.setattr(ingest_module, "image_to_ken_burns", _fake_ken_burns)
    source = _write_png(tmp_path / "original.png", (200, 120))
    records = pipeline.ingest_image_file(
        source,
        title="Imagem Principal",
        description="Foto de teste",
        source_url="https://example.com/post/foto",
        extra_tags=["tema:teste"],
        labels=["canal-teste"],
        generate_broll=True,
    )
    assert len(records) == 2
    image_record, video_record = records
    assert image_record.media_type == "image"
    assert image_record.source_url == "https://example.com/post/foto"
    assert image_record.file_path.is_relative_to(settings.images_dir)  # type: ignore[arg-type]
    assert image_record.file_path.exists()
    assert source.exists()
    assert image_record.thumb_path is not None and image_record.thumb_path.exists()
    assert image_record.dhash is not None
    assert image_record.labels == ["canal-teste"]
    assert "tipo:image" in image_record.tags
    assert "fmt:png" in image_record.tags
    assert "orient:landscape" in image_record.tags
    assert "src:example" in image_record.tags
    assert "tema:teste" in image_record.tags
    assert not any(tag.startswith("tipo:footage") for tag in image_record.tags)

    assert video_record.media_type == "video"
    assert video_record.parent_asset_id == image_record.id
    assert video_record.source_url == image_record.source_url
    assert video_record.file_path.exists()
    assert "tipo:kenburns" in video_record.tags
    assert "fmt:mp4" in video_record.tags
    assert not any(tag.startswith(("sfx:", "music:", "img:")) for tag in video_record.tags)
    original = repo.get_asset(image_record.id)
    assert original is not None
    assert original.media_type == "image"
    assert original.file_path.exists()

    with pytest.raises(ValueError, match="asset não é imagem"):
        pipeline.generate_broll_from_image(video_record.id)
    with pytest.raises(FileNotFoundError):
        pipeline.ingest_image_file(tmp_path / "missing.png")


def test_ingest_image_file_rejects_invalid_image_and_image_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    monkeypatch.setattr(ingest_module, "image_to_ken_burns", _fake_ken_burns)
    broken = tmp_path / "broken.png"
    broken.write_text("não é imagem", encoding="utf-8")
    with pytest.raises(ValueError):
        pipeline.ingest_image_file(broken)
    source = _write_png(tmp_path / "only.png", (80, 80))
    records = pipeline.ingest_image_file(source, title="Só imagem")
    assert len(records) == 1
    assert records[0].media_type == "image"
    assert "orient:square" in records[0].tags


# -- web extension dirs / captura de imagem e vídeo embutido ------------------


def test_web_extension_dirs_validation_and_launch(tmp_path: Path) -> None:
    missing = tmp_path / "ext-missing"
    session_missing = WebSessionConfig(extension_dirs=[missing])
    with pytest.raises(FileNotFoundError), _open_web_page(
        object(), session_missing, "pt-BR"
    ):
        pass

    extension_dir = tmp_path / "extension"
    extension_dir.mkdir()
    launch_calls: dict[str, Any] = {}

    class _FakePage:
        def close(self) -> None:
            return None

    class _FakeContext:
        def new_page(self) -> _FakePage:
            return _FakePage()

        def add_init_script(self, script: str) -> None:
            launch_calls["init_script"] = script

        def close(self) -> None:
            launch_calls["closed"] = True

    class _FakeChromium:
        def launch_persistent_context(
            self, profile: str, **kwargs: object
        ) -> _FakeContext:
            launch_calls["profile"] = profile
            launch_calls["kwargs"] = kwargs
            return _FakeContext()

    class _FakeDriver:
        chromium = _FakeChromium()

    session = WebSessionConfig(
        extension_dirs=[extension_dir],
        headless=True,
    )
    with _open_web_page(_FakeDriver(), session, "pt-BR") as page:
        assert isinstance(page, _FakePage)
        kwargs = launch_calls["kwargs"]
        assert isinstance(kwargs, dict)
        assert kwargs["headless"] is False
        args = kwargs["args"]
        assert isinstance(args, list)
        assert f"--load-extension={extension_dir}" in args
        assert f"--disable-extensions-except={extension_dir}" in args
    assert launch_calls["closed"] is True
    assert not Path(str(launch_calls["profile"])).exists()

    settings = _settings(tmp_path, web_extension_dirs=str(extension_dir))
    assert WebSessionConfig.from_settings(settings).extension_dirs == [extension_dir]


class _MediaHandler(BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, str, bytes]] = {}

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        status, content_type, body = type(self).routes.get(
            path, (404, "text/plain; charset=utf-8", b"not found")
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.do_GET()

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@contextmanager
def _serve_media(
    routes: dict[str, tuple[int, str, bytes]]
) -> Iterator[str]:
    _MediaHandler.routes = routes
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MediaHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_web_capture_extracts_primary_image_and_embedded_videos(
    tmp_path: Path,
) -> None:
    page_html = """
    <!DOCTYPE html><html><head>
    <meta property="og:image" content="/hero.png">
    <title>Página Mídia</title>
    </head><body>
    <h1>Conteúdo</h1>
    <video controls preload="none">
      <source src="/clip.mp4" type="video/mp4">
      <source src="/clip.webm" type="video/webm">
    </video>
    <iframe src="https://www.youtube.com/embed/abc123"></iframe>
    </body></html>
    """
    routes = {
        "/page": (200, "text/html; charset=utf-8", page_html.encode("utf-8")),
        "/hero.png": (200, "image/png", _png_bytes((320, 180))),
        "/clip.mp4": (
            200,
            "video/mp4",
            _write_tiny_video(tmp_path / "source-clip.mp4").read_bytes(),
        ),
    }
    with _serve_media(routes) as base:
        result = capture_website(
            base + "/page",
            tmp_path / "capture",
            session=WebSessionConfig(headless=True),
        )
    assert result.primary_image_url == base + "/hero.png"
    assert any(url.endswith("/clip.mp4") for url in result.embedded_video_urls)
    assert any(
        "youtube.com/embed/abc123" in url
        for url in result.embedded_video_urls
    )


def test_ingest_website_saves_primary_image_and_embedded_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    hero_bytes = _png_bytes((320, 180), (200, 60, 40))
    clip_bytes = _write_tiny_video(
        tmp_path / "clip-source.mp4", (210, 120, 40)
    ).read_bytes()
    routes = {
        "/hero.png": (200, "image/png", hero_bytes),
        "/clip.mp4": (200, "video/mp4", clip_bytes),
    }
    screenshot = _write_png(tmp_path / "site-shot.png", (160, 90))
    with _serve_media(routes) as base:
        page_url = base + "/article"
        fake_capture_result = WebCaptureResult(
            url=page_url,
            title="Site Mídia",
            screenshot_path=screenshot,
            primary_image_url=base + "/hero.png",
            embedded_video_urls=[base + "/clip.mp4"],
        )
        monkeypatch.setattr(
            ingest_module,
            "capture_website",
            lambda *_args, **_kwargs: fake_capture_result,
        )
        monkeypatch.setattr(ingest_module, "render_site_3d", _fake_render_video)
        records = pipeline.ingest_url(page_url)
    assert len(records) == 3
    site_record = records[0]
    assert site_record.media_type == "video"
    assert site_record.source_url == page_url
    image_records = [r for r in records if r.media_type == "image"]
    assert len(image_records) == 1
    image_record = image_records[0]
    assert image_record.source_url == page_url
    assert image_record.file_path.exists()
    assert "tipo:image" in image_record.tags
    embedded_videos = [
        r for r in records if r.id not in {site_record.id, image_record.id}
    ]
    assert len(embedded_videos) == 1
    assert embedded_videos[0].media_type == "video"
    assert embedded_videos[0].source_url == page_url
    assert "tipo:footage" in embedded_videos[0].tags


# -- social fallback / tweet image / embedded m3u8 warning --------------------


def test_social_photo_fallback_and_classification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    assert classify_url("https://www.instagram.com/p/abc/") == "social"
    assert classify_url("https://facebook.com/watch?v=1") == "video"
    assert classify_url("https://fb.watch/xyz") == "video"
    assert classify_url("https://x.com/a/status/1") == "tweet"

    photo_bytes = _png_bytes((640, 480), (80, 160, 220))
    insta_bytes = _png_bytes((480, 640), (220, 80, 160))
    routes = {
        "/foto.png": (200, "image/png", photo_bytes),
        "/insta.png": (200, "image/png", insta_bytes),
    }
    screenshot = _write_png(tmp_path / "shot.png", (160, 90))

    def _fail_download(*_args: object, **_kwargs: object) -> Path:
        raise RuntimeError("sem stream de vídeo")

    monkeypatch.setattr(ingest_module, "download_video_section", _fail_download)
    with _serve_media(routes) as base:
        page_url = "https://www.facebook.com/photo/123"
        fake_result = WebCaptureResult(
            url=page_url,
            title="Post de Foto",
            screenshot_path=screenshot,
            primary_image_url=base + "/foto.png",
        )
        monkeypatch.setattr(
            ingest_module,
            "capture_website",
            lambda *_args, **_kwargs: fake_result,
        )
        records = pipeline.ingest_url(page_url)
        assert len(records) == 1
        record = records[0]
        assert record.media_type == "image"
        assert record.source_url == page_url
        assert record.file_path.exists()
        assert "tipo:image" in record.tags
        assert "src:facebook" in record.tags

        instagram_url = "https://www.instagram.com/p/foto-instagram/"
        insta_result = WebCaptureResult(
            url=instagram_url,
            title="Post Instagram",
            screenshot_path=screenshot,
            primary_image_url=base + "/insta.png",
        )
        monkeypatch.setattr(
            ingest_module,
            "capture_website",
            lambda *_args, **_kwargs: insta_result,
        )
        insta_records = pipeline.ingest_url(instagram_url)
    assert len(insta_records) == 1
    assert insta_records[0].media_type == "image"
    assert insta_records[0].source_url == instagram_url
    assert "src:instagram" in insta_records[0].tags


def test_ingest_tweet_extracts_primary_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    image_uri = "data:image/png;base64," + base64.b64encode(
        _png_bytes((640, 360), (220, 100, 60))
    ).decode("ascii")

    class _Provider:
        def fetch(self, url_or_id: str) -> TweetData:
            _ = url_or_id
            return TweetData(
                tweet_id="123",
                author_name="Sam Altman",
                author_handle="sama",
                text="Post com imagem",
                created_at="Wed Jan 01 2026",
                verified=True,
                media_urls=["https://example.com/media.png"],
                source_url="https://x.com/sama/status/123",
            )

    monkeypatch.setattr(
        ingest_module, "resolve_tweet_provider", lambda _settings: _Provider()
    )
    monkeypatch.setattr(
        ingest_module,
        "download_image_as_data_uri",
        lambda _url: image_uri,
    )
    monkeypatch.setattr(ingest_module, "render_tweet_card", _fake_render_video)
    records = pipeline.ingest_url("https://x.com/sama/status/123")
    image_records = [record for record in records if record.media_type == "image"]
    card_records = [record for record in records if record.media_type == "video"]
    assert len(image_records) == 1
    assert len(card_records) == 1
    assert image_records[0].source_url == "https://x.com/sama/status/123"
    assert card_records[0].source_url == "https://x.com/sama/status/123"
    assert "tipo:tweet" in card_records[0].tags
    assert "tipo:image" in image_records[0].tags


def test_embedded_m3u8_failure_logs_warning_and_keeps_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    assert settings.log_dir is not None
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    configure_log_store(settings)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    screenshot = _write_png(tmp_path / "site.png", (160, 90))
    page_url = "https://example.com/page-embedded"
    monkeypatch.setattr(ingest_module, "render_site_3d", _fake_render_video)
    fake_result = WebCaptureResult(
        url=page_url,
        title="Site M3U8",
        screenshot_path=screenshot,
        embedded_video_urls=["https://example.com/bad.m3u8"],
    )
    monkeypatch.setattr(
        ingest_module,
        "capture_website",
        lambda *_args, **_kwargs: fake_result,
    )

    def _fail_stream(*_args: object, **_kwargs: object) -> Path:
        raise RuntimeError("m3u8 inacessível")

    monkeypatch.setattr(ingest_module, "download_video_section", _fail_stream)
    records = pipeline.ingest_url(page_url)
    assert len(records) == 1
    assert records[0].media_type == "video"
    assert records[0].source_url == page_url
    store = get_log_store()
    assert store is not None
    entries = store.query(level="WARNING", limit=50)
    assert any(entry.event == "embedded_video_skipped" for entry in entries)
