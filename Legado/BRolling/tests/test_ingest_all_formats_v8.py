"""Testes da Fase 4 v0.8: ingestão multi-formato e agrupamento por base_url."""

from __future__ import annotations

import base64
import io
import shutil
import subprocess
import threading
from collections.abc import Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image
from test_web_utils_and_links import REFERENCE_54_LINKS

import broll_factory.pipeline.ingest as ingest_module
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.extractors.web import WebCaptureResult
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.render.renderer import RenderOptions, Site3DPayload, SiteRenderConfig

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _write_video(
    path: Path, duration: float = 0.5, color: str = "red", *, grid: bool = False
) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    vf_args: list[str] = []
    if grid:
        vf_args = ["-vf", "drawgrid=width=80:height=80:color=black@0.8:thickness=2"]
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:d={duration}:r=24",
            *vf_args,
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


def _png_bytes(size: tuple[int, int] = (1200, 800)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (40, 90, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


# -- lote dos 54 links (mocks determinísticos) ----------------------------------------------------


def test_batch_54_links_grouped_by_base_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)

    capture_calls: list[tuple[str, list[str | None]]] = []
    render_calls: list[tuple[Site3DPayload, RenderOptions | None]] = []
    download_calls: list[str] = []

    def fake_passages(
        url: str,
        passages: Sequence[str | None],
        output_dir: Path,
        **kwargs: object,
    ) -> list[WebCaptureResult]:
        _ = kwargs
        capture_calls.append((url, list(passages)))
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        results: list[WebCaptureResult] = []
        for index, passage in enumerate(passages, start=1):
            shot = out_dir / f"shot-{index:02d}.png"
            Image.new("RGB", (320, 180), (30 + index * 7, 80, 140)).save(
                shot, format="PNG"
            )
            results.append(
                WebCaptureResult(
                    url=url,
                    title="Pagina",
                    screenshot_path=shot,
                    highlight_text=passage,
                    highlight_found=True,
                    recommended_scroll_start_pct=0.1,
                    recommended_scroll_end_pct=0.6,
                    matched_excerpt=passage or "",
                )
            )
        return results

    def fake_render_site(
        payload: Site3DPayload,
        output_path: Path,
        options: RenderOptions | None = None,
    ) -> None:
        render_calls.append((payload, options))
        _write_video(Path(output_path), duration=0.5, color="blue")

    def fake_download(
        url: str, output_dir: Path, **kwargs: object
    ) -> Path:
        _ = kwargs
        download_calls.append(url)
        target = Path(output_dir) / "downloaded.mp4"
        return _write_video(target, duration=0.5, color="green")

    monkeypatch.setattr(ingest_module, "capture_website_passages", fake_passages)
    monkeypatch.setattr(ingest_module, "render_site_3d", fake_render_site)
    monkeypatch.setattr(ingest_module, "download_video_section", fake_download)

    report = pipeline.ingest_urls_batch(
        REFERENCE_54_LINKS,
        site_config=SiteRenderConfig(
            duration_sec=12.0,
            camera_preset="full_turn",
            scroll_mode="down_up",
        ),
    )

    assert report.errors == []
    assert len(report.created) == 54
    assert len(capture_calls) == 8
    assert len({base for base, _passages in capture_calls}) == 8
    assert sum(len(passages) for _base, passages in capture_calls) == 51
    skydive_passages = next(
        passages
        for base, passages in capture_calls
        if base.endswith("/index/meet-skydive/")
    )
    assert len(skydive_passages) == 24
    assert len(download_calls) == 3
    assert render_calls
    first_payload, first_options = render_calls[0]
    assert first_payload.camera_preset == "full_turn"
    assert first_payload.scroll_mode == "down_up"
    assert first_options is not None and first_options.duration_sec == 12.0


def test_site_config_static_propagates_to_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    captured: dict[str, object] = {}

    def fake_capture(url: str, output_dir: Path, **kwargs: object) -> WebCaptureResult:
        captured["kwargs"] = kwargs
        shot = Path(output_dir) / "shot.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (320, 180), (90, 40, 120)).save(shot, format="PNG")
        return WebCaptureResult(
            url=url,
            title="Pagina",
            screenshot_path=shot,
            highlight_text="trecho",
            highlight_found=True,
            recommended_scroll_start_pct=0.2,
            recommended_scroll_end_pct=0.5,
            matched_excerpt="trecho",
        )

    def fake_render(
        payload: Site3DPayload,
        output_path: Path,
        options: RenderOptions | None = None,
    ) -> None:
        captured["payload"] = payload
        captured["options"] = options
        _write_video(Path(output_path), duration=0.5, color="purple")

    monkeypatch.setattr(ingest_module, "capture_website", fake_capture)
    monkeypatch.setattr(ingest_module, "render_site_3d", fake_render)

    config = SiteRenderConfig(
        duration_sec=4.0,
        animated=False,
        enable_3d=False,
        enable_scroll=False,
        camera_preset="flat",
        scroll_mode="none",
    )
    records = pipeline.ingest_url(
        "https://example.com/pagina#:~:text=trecho",
        site_config=config,
        max_dhash_distance=None,
        max_duplicate_sim=None,
    )
    assert len(records) == 1
    payload = captured["payload"]
    assert isinstance(payload, Site3DPayload)
    assert payload.animated is False
    assert payload.enable_3d is False
    assert payload.enable_scroll is False
    assert payload.camera_preset == "flat"
    options = captured["options"]
    assert isinstance(options, RenderOptions)
    assert options.duration_sec == 4.0


# -- formatos reais ------------------------------------------------------------------------


def test_ingest_data_video_and_data_image_real(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)

    video_file = _write_video(tmp_path / "clip.mp4", duration=0.5)
    video_uri = "data:video/mp4;base64," + base64.b64encode(
        video_file.read_bytes()
    ).decode()
    video_records = pipeline.ingest_url(video_uri, max_dhash_distance=None)
    assert len(video_records) == 1
    assert "tipo:footage" in video_records[0].tags

    image_uri = "data:image/png;base64," + base64.b64encode(_png_bytes()).decode()
    image_records = pipeline.ingest_url(image_uri, max_dhash_distance=None)
    assert len(image_records) == 1
    assert image_records[0].media_type == "image"
    assert "tipo:image" in image_records[0].tags
    assert "tipo:kenburns" not in image_records[0].tags


class _ImageHandler(BaseHTTPRequestHandler):
    png: bytes = b""

    def do_GET(self) -> None:
        body = type(self).png
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


def test_ingest_http_direct_image(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    _ImageHandler.png = _png_bytes()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ImageHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/foto.png"
        records = pipeline.ingest_url(url, max_dhash_distance=None)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert len(records) == 1
    assert records[0].media_type == "image"
    assert "tipo:image" in records[0].tags
    assert "tipo:kenburns" not in records[0].tags


def test_ingest_long_video_sliced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    long_video = _write_video(
        tmp_path / "long.mp4", duration=21.0, color="yellow", grid=True
    )

    def fake_download(url: str, output_dir: Path, **kwargs: object) -> Path:
        _ = (url, kwargs)
        return long_video

    monkeypatch.setattr(ingest_module, "download_video_section", fake_download)
    records = pipeline.ingest_url(
        "https://www.youtube.com/watch?v=longvideo",
        slice_long_videos=True,
        long_video_threshold_sec=20.0,
        clips_per_video=5,
        max_dhash_distance=None,
        max_duplicate_sim=None,
    )
    assert len(records) >= 2
    assert all("tipo:footage" in record.tags for record in records)
