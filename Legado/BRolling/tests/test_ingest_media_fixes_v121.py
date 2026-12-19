"""Testes da Fase 1 v0.12.1: mídia embutida/SVG, nocookie e dedupe por página."""

from __future__ import annotations

import io
import shutil
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from PIL import Image

import broll_factory.pipeline.ingest as ingest_module
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.extractors.web import WebCaptureResult, _collect_page_media_info
from broll_factory.extractors.web_utils import canonicalize_url, is_svg_url
from broll_factory.media.ffmpeg import (
    MediaInfo,
    encode_png_stream,
    probe_media,
)
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.jobs import JobManager
from broll_factory.render.renderer import (
    RenderOptions,
    Site3DPayload,
    SiteRenderConfig,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _png_bytes(
    size: tuple[int, int] = (320, 180),
    color: tuple[int, int, int] = (40, 90, 200),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _write_png(
    path: Path,
    size: tuple[int, int] = (320, 180),
    color: tuple[int, int, int] = (40, 90, 200),
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png_bytes(size, color))
    return path


def _write_tiny_video(
    path: Path, color: tuple[int, int, int] = (40, 90, 200)
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = _png_bytes((320, 180), color)
    encode_png_stream(iter([frame, frame, frame]), path, fps=4)
    return path


def _media_dir(settings: Settings) -> Path:
    directory = Path(settings.media_dir or (settings.data_dir / "media"))
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _images_dir(settings: Settings) -> Path:
    directory = Path(settings.images_dir or (settings.data_dir / "images"))
    directory.mkdir(parents=True, exist_ok=True)
    return directory


@contextmanager
def _serve_media(
    routes: dict[str, tuple[int, str, bytes]],
) -> Iterator[tuple[str, dict[str, int]]]:
    counts = {path: 0 for path in routes}

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlparse(self.path).path
            counts[path] = counts.get(path, 0) + 1
            route = routes.get(path)
            if route is None:
                self.send_response(404)
                self.end_headers()
                return
            status, content_type, body = route
            self.send_response(status)
            if content_type:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield base, counts
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _make_capture(
    screenshot: Path,
    *,
    primary_url: str | None = None,
    embedded_urls: Sequence[str] = (),
    highlight_found: bool = False,
) -> Any:
    calls: list[dict[str, object]] = []

    def fake_capture(
        url: str,
        output_dir: Path,
        **kwargs: object,
    ) -> WebCaptureResult:
        _ = output_dir
        calls.append({"url": url, **kwargs})
        return WebCaptureResult(
            url=url,
            title="Página Teste",
            screenshot_path=screenshot,
            highlight_found=highlight_found,
            recommended_scroll_start_pct=0.0,
            recommended_scroll_end_pct=0.5,
            primary_image_url=primary_url,
            embedded_video_urls=list(embedded_urls),
        )

    return fake_capture, calls


def _make_render_site() -> Any:
    counter = {"index": 0}
    colors = [(40, 90, 200), (200, 90, 40), (90, 200, 40), (160, 60, 180)]

    def fake_render(
        payload: Site3DPayload,
        output_path: Path,
        options: RenderOptions | None = None,
        *args: object,
        **kwargs: object,
    ) -> MediaInfo:
        _ = (payload, options, args, kwargs)
        color = colors[counter["index"] % len(colors)]
        counter["index"] += 1
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        frame = _png_bytes((320, 180), color)
        encode_png_stream(iter([frame, frame, frame]), destination, fps=4)
        return probe_media(destination)

    return fake_render


class _FakePage:
    def __init__(self, payload: object) -> None:
        self.payload = payload

    def evaluate(self, script: str) -> object:
        _ = script
        return self.payload


def test_youtube_nocookie_canonicalization_and_svg_helper() -> None:
    assert canonicalize_url(
        "https://www.youtube-nocookie.com/embed/suIHOhNhgao?autoplay=0&controls=1"
    ) == "https://www.youtube.com/watch?v=suIHOhNhgao"
    assert canonicalize_url(
        "https://youtube-nocookie.com/embed/suIHOhNhgao?autoplay=0"
    ) == "https://www.youtube.com/watch?v=suIHOhNhgao"
    assert is_svg_url("https://cdn.example.com/logo.SVG?x=1#frag")
    assert is_svg_url("data:image/svg+xml;base64,AAAA")
    assert not is_svg_url("https://cdn.example.com/logo.png")
    assert not is_svg_url("")


def test_collect_page_media_info_filters_svg_and_dedupes_videos() -> None:
    page = _FakePage(
        {
            "primary_candidates": [
                "https://cdn.example.com/logo.svg",
                "https://cdn.example.com/hero.png",
            ],
            "primary": "https://cdn.example.com/logo.svg",
            "best_raster": "https://cdn.example.com/big.jpg",
            "videos": [
                "https://www.youtube-nocookie.com/embed/abc?autoplay=0",
                "https://www.youtube.com/watch?v=abc",
                "javascript:alert(1)",
                "/clip.mp4",
                "https://example.com/clip.mp4",
            ],
        }
    )
    primary, videos = _collect_page_media_info(
        page,
        "https://example.com/page",
        [
            "https://example.com/clip.mp4",
            "https://cdn.example.com/movie.webm",
        ],
    )
    assert primary == "https://cdn.example.com/hero.png"
    assert videos == [
        "https://www.youtube-nocookie.com/embed/abc?autoplay=0",
        "https://example.com/clip.mp4",
        "https://cdn.example.com/movie.webm",
    ]

    svg_only = _FakePage(
        {
            "primary_candidates": ["https://cdn.example.com/logo.svg"],
            "primary": "https://cdn.example.com/logo.svg",
            "best_raster": "https://cdn.example.com/big.jpg",
            "videos": [],
        }
    )
    assert _collect_page_media_info(
        svg_only, "https://example.com/page", []
    )[0] == "https://cdn.example.com/big.jpg"

    no_raster = _FakePage(
        {
            "primary_candidates": ["data:image/svg+xml;base64,AAAA"],
            "primary": "data:image/svg+xml;base64,AAAA",
            "best_raster": "",
            "videos": [],
        }
    )
    assert _collect_page_media_info(no_raster, "https://example.com/page", [])[0] is None


def test_embedded_html_rejected_without_orphan_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    screenshot = _write_png(tmp_path / "shot.png", (160, 90), (90, 90, 90))

    with _serve_media(
        {
            "/embed.mp4": (
                200,
                "text/html; charset=utf-8",
                b"<html><body>nao e video</body></html>",
            )
        }
    ) as (base, counts):
        capture, _calls = _make_capture(
            screenshot,
            embedded_urls=[base + "/embed.mp4"],
        )
        monkeypatch.setattr(ingest_module, "capture_website", capture)
        monkeypatch.setattr(ingest_module, "render_site_3d", _make_render_site())
        records = pipeline.ingest_url(
            "https://example.com/article",
            _extracted_media_pages=set(),
        )

    assert len(records) == 1
    assert records[0].source_type == "website"
    assert counts["/embed.mp4"] == 1
    media_files = [path for path in _media_dir(settings).iterdir() if path.is_file()]
    assert len(media_files) == 1
    assert media_files[0].suffix == ".mp4"
    assert media_files[0].stat().st_size > 0
    assert len(repo.list_assets(media_type="video", limit=50)) == 1


def test_primary_svg_url_and_content_type_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    screenshot = _write_png(tmp_path / "shot.png", (160, 90), (90, 90, 90))
    svg_bytes = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'

    with _serve_media(
        {
            "/logo.svg": (200, "image/svg+xml", svg_bytes),
            "/logo": (200, "image/svg+xml", svg_bytes),
        }
    ) as (base, counts):
        capture_svg_url, _calls = _make_capture(
            screenshot,
            primary_url=base + "/logo.svg",
        )
        monkeypatch.setattr(ingest_module, "capture_website", capture_svg_url)
        monkeypatch.setattr(ingest_module, "render_site_3d", _make_render_site())
        records = pipeline.ingest_url(
            "https://example.com/page-svg",
            _extracted_media_pages=set(),
        )
        assert len(records) == 1
        assert counts["/logo.svg"] == 0

        capture_svg_type, _calls2 = _make_capture(
            screenshot,
            primary_url=base + "/logo",
        )
        monkeypatch.setattr(ingest_module, "capture_website", capture_svg_type)
        records2 = pipeline.ingest_url(
            "https://example.com/page-svg-type",
            _extracted_media_pages=set(),
        )
        assert len(records2) == 1
        assert counts["/logo"] == 1

    assert list(_images_dir(settings).iterdir()) == []
    assert repo.list_assets(media_type="image", limit=50) == []


def test_embedded_youtube_nocookie_dedupes_and_uses_yt_dlp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    screenshot = _write_png(tmp_path / "shot.png", (160, 90), (90, 90, 90))
    ytdlp_calls: list[str] = []

    def fake_download_video_section(
        url: str, output_dir: Path, **kwargs: object
    ) -> Path:
        _ = kwargs
        ytdlp_calls.append(url)
        target = Path(output_dir) / f"embed-{len(ytdlp_calls)}.mp4"
        return _write_tiny_video(target, (30, 120, 220))

    def fail_direct(*args: object, **kwargs: object) -> None:
        _ = (args, kwargs)
        raise AssertionError("embed YouTube não deve usar download direto")

    monkeypatch.setattr(
        ingest_module, "download_video_section", fake_download_video_section
    )
    monkeypatch.setattr(ingest_module, "download_with_limit", fail_direct)
    monkeypatch.setattr(ingest_module, "render_site_3d", _make_render_site())
    capture, _calls = _make_capture(
        screenshot,
        embedded_urls=[
            "https://www.youtube-nocookie.com/embed/suIHOhNhgao?autoplay=0",
            "https://www.youtube.com/watch?v=suIHOhNhgao",
        ],
    )
    monkeypatch.setattr(ingest_module, "capture_website", capture)
    records = pipeline.ingest_url(
        "https://example.com/page-video",
        _extracted_media_pages=set(),
    )

    assert ytdlp_calls == ["https://www.youtube.com/watch?v=suIHOhNhgao"]
    embedded = [
        record
        for record in records
        if record.media_type == "video" and record.source_type == "video"
    ]
    assert len(embedded) == 1
    assert embedded[0].canonical_url == "https://www.youtube.com/watch?v=suIHOhNhgao"
    assert embedded[0].source_url == "https://example.com/page-video"
    assert "tipo:footage" in embedded[0].tags

    reused_records = pipeline.ingest_url(
        "https://example.com/page-video-2",
        _extracted_media_pages=set(),
    )
    assert len(ytdlp_calls) == 1
    assert embedded[0].id in pipeline.last_reused_ids()
    assert len(reused_records) == 2
    assert any(record.id == embedded[0].id for record in reused_records)


def test_three_passages_extract_media_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    screenshot = _write_png(tmp_path / "shot.png", (160, 90), (90, 90, 90))
    clip_source = _write_tiny_video(
        tmp_path / "clip-source.mp4", (40, 120, 220)
    )
    clip_bytes = clip_source.read_bytes()

    with _serve_media(
        {
            "/hero.png": (200, "image/png", _png_bytes((320, 180), (50, 160, 90))),
            "/clip.mp4": (200, "video/mp4", clip_bytes),
        }
    ) as (base, counts):
        capture, _calls = _make_capture(
            screenshot,
            primary_url=base + "/hero.png",
            embedded_urls=[base + "/clip.mp4"],
            highlight_found=True,
        )
        monkeypatch.setattr(ingest_module, "capture_website", capture)
        monkeypatch.setattr(ingest_module, "render_site_3d", _make_render_site())
        extracted_pages: set[str] = set()
        urls = [
            "https://example.com/article#:~:text=primeira",
            "https://example.com/article#:~:text=segunda",
            "https://example.com/article#:~:text=terceira",
        ]
        results = [
            pipeline.ingest_url(
                url,
                site_config=SiteRenderConfig(dedup_mode="per_anchor"),
                _extracted_media_pages=extracted_pages,
            )
            for url in urls
        ]

    assert counts["/hero.png"] == 1
    assert counts["/clip.mp4"] == 1
    assert "https://example.com/article" in extracted_pages
    assert [len(records) for records in results] == [3, 1, 1]
    assert all(records[0].source_type == "website" for records in results)
    first_media_types = {record.media_type for record in results[0]}
    assert "image" in first_media_types
    assert "video" in first_media_types
    assert all(len(records) == 1 for records in results[1:])
    assert len({records[0].id for records in results}) == 3
    assert len(repo.list_assets(media_type="image", limit=50)) == 1


def test_job_separates_created_and_reused_ids_per_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    screenshot = _write_png(tmp_path / "shot.png", (160, 90), (90, 90, 90))
    hero_bytes = _png_bytes((320, 180), (50, 160, 90))
    clip_source = _write_tiny_video(
        tmp_path / "clip-source.mp4", (40, 120, 220)
    )
    clip_bytes = clip_source.read_bytes()
    seed_image_path = tmp_path / "seed-hero.png"
    seed_image_path.write_bytes(hero_bytes)
    seed_image_record = pipeline.ingest_image_file(
        seed_image_path, title="Hero Existente"
    )[0]

    with _serve_media(
        {
            "/hero.png": (200, "image/png", hero_bytes),
            "/clip.mp4": (200, "video/mp4", clip_bytes),
        }
    ) as (base, counts):
        capture, _calls = _make_capture(
            screenshot,
            primary_url=base + "/hero.png",
            embedded_urls=[base + "/clip.mp4"],
            highlight_found=True,
        )
        monkeypatch.setattr(ingest_module, "capture_website", capture)
        monkeypatch.setattr(ingest_module, "render_site_3d", _make_render_site())
        monkeypatch.setattr(
            pipeline,
            "pre_capture_websites",
            lambda *_args, **_kwargs: {},
        )
        manager = JobManager(pipeline)
        try:
            job = manager.submit_ingest_urls(
                [
                    "https://example.com/job#:~:text=um",
                    "https://example.com/job#:~:text=dois",
                    "https://example.com/job#:~:text=tres",
                ],
                site_config=SiteRenderConfig(dedup_mode="per_anchor"),
            )
            deadline = time.time() + 60.0
            snapshot = manager.get_job(job.job_id)
            while (
                snapshot is not None
                and snapshot.status in ("queued", "running")
                and time.time() < deadline
            ):
                time.sleep(0.05)
                snapshot = manager.get_job(job.job_id)
        finally:
            manager.shutdown(wait=True)

    assert snapshot is not None
    assert snapshot.status == "completed", snapshot.errors
    assert counts["/hero.png"] == 1
    assert counts["/clip.mp4"] == 1
    created_ids = snapshot.created_ids
    reused_ids = snapshot.reused_ids
    assert len(created_ids) == 4
    assert len(set(created_ids)) == 4
    assert seed_image_record.id not in created_ids
    assert reused_ids.count(seed_image_record.id) == 1
    assert len([r for r in repo.list_assets(limit=50) if r.source_type == "website"]) == 3
    assert len(repo.list_assets(media_type="image", limit=50)) == 1
    embedded_videos = [
        record
        for record in repo.list_assets(limit=50)
        if record.media_type == "video" and record.source_type == "video"
    ]
    assert len(embedded_videos) == 1
