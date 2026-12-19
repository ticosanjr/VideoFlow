"""Testes da Fase 3 v0.11.0: curvas/zoom, viewport mobile e wallpaper em sites."""

from __future__ import annotations

import base64
import io
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import pytest
from PIL import Image, ImageChops

import vf_vault.pipeline.ingest as ingest_module
from vf_vault.config import Settings
from vf_vault.db import AssetRepository
from vf_vault.extractors.web import capture_website
from vf_vault.media.ffmpeg import encode_png_stream
from vf_vault.pipeline.ingest import IngestPipeline
from vf_vault.render.renderer import (
    RenderOptions,
    Site3DPayload,
    SiteRenderConfig,
    render_preview_png,
    render_site_3d,
)
from vf_vault.render.wallpapers import WallpaperConfig

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

def _site_template_path() -> Path:
    from vf_vault.render_bridge import builtin_templates_via_mograph

    templates = builtin_templates_via_mograph().get("templates") or []
    for item in templates:
        if isinstance(item, dict) and item.get("slug") == "site_3d":
            return Path(str(item["file_path"]))
    raise AssertionError("template site_3d não encontrado no vf-mograph")


_SITE_TEMPLATE = _site_template_path()


def _png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _data_uri(image: Image.Image) -> str:
    return "data:image/png;base64," + base64.b64encode(
        _png_bytes(image)
    ).decode("ascii")


def _options(
    *,
    width: int = 160,
    height: int = 90,
    duration_sec: float = 0.3,
    alpha: bool = False,
) -> RenderOptions:
    return RenderOptions(
        width=width,
        height=height,
        fps=10,
        duration_sec=duration_sec,
        alpha=alpha,
        alpha_format="mov" if alpha else "webm",
        encoder="libx264",
    )


# -- viewport mobile ----------------------------------------------------------------


class _PageHandler(BaseHTTPRequestHandler):
    html: bytes = b""

    def do_GET(self) -> None:
        body = type(self).html
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@contextmanager
def _serve(html: bytes) -> Iterator[str]:
    _PageHandler.html = html
    server = ThreadingHTTPServer(("127.0.0.1", 0), _PageHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


_MOBILE_HTML = b"""<!DOCTYPE html>
<html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
html, body { margin: 0; padding: 0; min-height: 100vh; }
body { background: #0000ff; }
@media (max-width: 600px) { body { background: #ff0000; } }
</style></head><body></body></html>"""


def test_capture_website_mobile_viewport_media_query(tmp_path: Path) -> None:
    with _serve(_MOBILE_HTML) as url:
        result = capture_website(
            url, tmp_path / "mobile", viewport_mode="mobile"
        )
    screenshot = result.screenshot_path
    assert screenshot.exists()
    with Image.open(screenshot) as image:
        rgb = image.convert("RGB")
        assert rgb.width == 860
        assert rgb.height >= 900
        pixel = rgb.getpixel((20, 20))
        assert isinstance(pixel, tuple)
        assert int(pixel[0]) > 200 and int(pixel[1]) < 80 and int(pixel[2]) < 80


# -- curvas de easing, zoom e preenchimento ------------------------------------------


def test_site3d_scroll_easing_changes_displacement(tmp_path: Path) -> None:
    screenshot = Image.new("RGB", (400, 1200), (10, 40, 120))
    for x in range(400):
        for y in range(100, 170):
            screenshot.putpixel((x, y), (255, 255, 255))
    uri = _data_uri(screenshot)
    base_payload: dict[str, object] = {
        "screenshot_data_uri": uri,
        "title": "T",
        "url_label": "example.com",
        "scroll_start_pct": 0.0,
        "scroll_end_pct": 0.5,
        "scroll_mode": "down",
        "tilt_x_deg": 0.0,
        "tilt_y_deg": 0.0,
        "camera_preset": "static",
        "alpha": False,
        "window_fit": "fill",
        "animated": True,
        "enable_3d": False,
        "enable_scroll": True,
        "show_chrome": False,
        "camera_easing": "ease_in_out_cubic",
        "zoom_easing": "ease_in_out_sine",
        "zoom_start": 1.0,
        "zoom_end": 1.0,
        "viewport_mode": "desktop",
        "aspect_preset": "landscape_16_9",
        "wallpaper": None,
    }
    slow_png = tmp_path / "slow.png"
    linear_png = tmp_path / "linear.png"
    render_preview_png(
        _SITE_TEMPLATE,
        {**base_payload, "scroll_easing": "slow_fast_slow"},
        slow_png,
        width=640,
        height=360,
        sample_t=0.1,
    )
    render_preview_png(
        _SITE_TEMPLATE,
        {**base_payload, "scroll_easing": "linear"},
        linear_png,
        width=640,
        height=360,
        sample_t=0.1,
    )
    with Image.open(slow_png) as slow_image, Image.open(linear_png) as linear_image:
        diff = ImageChops.difference(
            slow_image.convert("RGB"), linear_image.convert("RGB")
        )
        bbox = diff.getbbox()
        assert bbox is not None


def test_site3d_fill_without_chrome_occupies_full_frame(tmp_path: Path) -> None:
    screenshot = Image.new("RGB", (640, 360), (0, 220, 0))
    payload: dict[str, object] = {
        "screenshot_data_uri": _data_uri(screenshot),
        "title": "",
        "url_label": "",
        "scroll_start_pct": 0.0,
        "scroll_end_pct": 0.0,
        "scroll_mode": "none",
        "tilt_x_deg": 0.0,
        "tilt_y_deg": 0.0,
        "camera_preset": "static",
        "alpha": False,
        "window_fit": "fill",
        "animated": False,
        "enable_3d": False,
        "enable_scroll": False,
        "show_chrome": False,
        "scroll_easing": "linear",
        "camera_easing": "linear",
        "zoom_easing": "linear",
        "zoom_start": 1.0,
        "zoom_end": 1.0,
        "viewport_mode": "desktop",
        "aspect_preset": "landscape_16_9",
        "wallpaper": None,
    }
    out = tmp_path / "fill.png"
    render_preview_png(
        _SITE_TEMPLATE,
        payload,
        out,
        width=640,
        height=360,
        sample_t=0.5,
    )
    with Image.open(out) as image:
        rgb = image.convert("RGB")
        for xy in ((4, 4), (320, 180), (635, 355)):
            pixel = rgb.getpixel(xy)
            assert isinstance(pixel, tuple)
            assert int(pixel[0]) < 60
            assert int(pixel[1]) > 170
            assert int(pixel[2]) < 60


def test_site3d_zoom_custom_changes_scale(tmp_path: Path) -> None:
    screenshot = Image.new("RGB", (400, 300), (40, 80, 160))
    payload: dict[str, object] = {
        "screenshot_data_uri": _data_uri(screenshot),
        "title": "Zoom",
        "url_label": "example.com",
        "scroll_start_pct": 0.0,
        "scroll_end_pct": 0.0,
        "scroll_mode": "none",
        "tilt_x_deg": 0.0,
        "tilt_y_deg": 0.0,
        "camera_preset": "static",
        "alpha": False,
        "window_fit": "compact",
        "animated": True,
        "enable_3d": False,
        "enable_scroll": False,
        "show_chrome": False,
        "scroll_easing": "linear",
        "camera_easing": "linear",
        "zoom_easing": "linear",
        "zoom_start": 0.8,
        "zoom_end": 1.4,
        "viewport_mode": "desktop",
        "aspect_preset": "landscape_16_9",
        "wallpaper": None,
    }
    start_png = tmp_path / "zoom-start.png"
    end_png = tmp_path / "zoom-end.png"
    render_preview_png(
        _SITE_TEMPLATE, payload, start_png, width=480, height=270, sample_t=0.0
    )
    render_preview_png(
        _SITE_TEMPLATE, payload, end_png, width=480, height=270, sample_t=1.0
    )
    with Image.open(start_png) as start_image, Image.open(end_png) as end_image:
        diff = ImageChops.difference(
            start_image.convert("RGB"), end_image.convert("RGB")
        )
        assert diff.getbbox() is not None


# -- render_site_3d wallpaper e ingestão --------------------------------------------


def _write_shot(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (160, 120), (60, 100, 150)).save(path, format="PNG")
    return path


def test_render_site_3d_with_wallpaper_modes(tmp_path: Path) -> None:
    shot = _write_shot(tmp_path / "shot.png")
    gradient_output = tmp_path / "gradient.mp4"
    gradient_payload = Site3DPayload(
        screenshot_path=shot,
        title="Gradiente",
        url_label="example.com",
        scroll_start_pct=0.0,
        scroll_end_pct=0.2,
        tilt_x_deg=0.0,
        tilt_y_deg=0.0,
        camera_preset="static",
        window_fit="fill",
        animated=False,
        enable_3d=False,
        enable_scroll=False,
        show_chrome=False,
        wallpaper=WallpaperConfig(
            mode="gradient", color_a="#ff0000", color_b="#0000ff"
        ),
    )
    info = render_site_3d(
        gradient_payload, gradient_output, _options(width=160, height=90)
    )
    assert gradient_output.exists()
    assert info.width == 160 and info.height == 90
    assert info.has_alpha is False

    transparent_output = tmp_path / "transparent.mov"
    transparent_payload = Site3DPayload(
        screenshot_path=shot,
        title="Alpha",
        url_label="example.com",
        scroll_start_pct=0.0,
        scroll_end_pct=0.2,
        tilt_x_deg=0.0,
        tilt_y_deg=0.0,
        camera_preset="static",
        window_fit="fill",
        animated=False,
        enable_3d=False,
        enable_scroll=False,
        show_chrome=False,
        wallpaper=WallpaperConfig(mode="transparent"),
    )
    transparent_info = render_site_3d(
        transparent_payload,
        transparent_output,
        _options(width=160, height=90, alpha=True),
    )
    assert transparent_output.exists()
    assert transparent_info.has_alpha is True

    wallpapers_dir = tmp_path / "wallpapers"
    wallpapers_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), (20, 160, 90)).save(
        wallpapers_dir / "fundo.png", format="PNG"
    )
    image_output = tmp_path / "image.mp4"
    image_payload = gradient_payload.model_copy(
        update={
            "wallpaper": WallpaperConfig(mode="image", image_name="fundo.png")
        }
    )
    image_info = render_site_3d(
        image_payload,
        image_output,
        _options(width=160, height=90),
        wallpapers_dir=wallpapers_dir,
    )
    assert image_output.exists()
    assert image_info.width == 160
    missing_payload = gradient_payload.model_copy(
        update={
            "wallpaper": WallpaperConfig(mode="image", image_name="nao.png")
        }
    )
    with pytest.raises(FileNotFoundError):
        render_site_3d(
            missing_payload,
            tmp_path / "missing.mp4",
            _options(width=160, height=90),
            wallpapers_dir=wallpapers_dir,
        )


def test_ingest_propagates_site3d_new_options_and_wallpaper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    assert settings.wallpapers_dir is not None
    settings.wallpapers_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), (200, 80, 40)).save(
        settings.wallpapers_dir / "bg.png", format="PNG"
    )
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    captured: dict[str, Any] = {}

    def fake_capture(url: str, output_dir: Path, **kwargs: object) -> Any:
        captured["capture_kwargs"] = kwargs
        shot = Path(output_dir) / "shot.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (320, 180), (20, 40, 80)).save(shot, format="PNG")
        from vf_vault.extractors.web import WebCaptureResult

        return WebCaptureResult(
            url=url, title="Pagina", screenshot_path=shot
        )

    def fake_render(
        payload: Site3DPayload,
        output_path: Path,
        options: RenderOptions | None = None,
        cancel_event: object = None,
    ) -> None:
        _ = cancel_event
        captured["payload"] = payload
        captured["options"] = options
        frame = _png_bytes(Image.new("RGB", (160, 90), (30, 80, 150)))
        encode_png_stream(
            iter([frame] * 2),
            Path(output_path),
            fps=10,
            alpha=False,
        )

    monkeypatch.setattr(ingest_module, "capture_website", fake_capture)
    monkeypatch.setattr(ingest_module, "render_site_3d", fake_render)
    config = SiteRenderConfig(
        duration_sec=2.0,
        camera_preset="gentle_orbit",
        scroll_easing="linear",
        camera_easing="ease_out_cubic",
        zoom_easing="spring_soft",
        zoom_start=1.2,
        zoom_end=1.0,
        viewport_mode="mobile",
        aspect_preset="portrait_9_16",
        show_chrome=False,
        wallpaper=WallpaperConfig(mode="image", image_name="bg.png"),
        window_fit="fill",
        dedup_mode="per_page",
    )
    records = pipeline.ingest_url(
        "https://example.com/pagina",
        site_config=config,
        max_dhash_distance=None,
        max_duplicate_sim=None,
    )
    assert len(records) == 1
    capture_kwargs = cast(dict[str, object], captured["capture_kwargs"])
    assert capture_kwargs["viewport_mode"] == "mobile"
    payload = cast(Site3DPayload, captured["payload"])
    assert payload.scroll_easing == "linear"
    assert payload.camera_easing == "ease_out_cubic"
    assert payload.zoom_easing == "spring_soft"
    assert payload.zoom_start == pytest.approx(1.2)
    assert payload.zoom_end == pytest.approx(1.0)
    assert payload.viewport_mode == "mobile"
    assert payload.aspect_preset == "portrait_9_16"
    assert payload.show_chrome is False
    assert payload.window_fit == "fill"
    assert payload.wallpaper is not None
    assert payload.wallpaper.image_data_uri is not None
    assert payload.wallpaper.image_data_uri.startswith("data:image/png;base64,")
    options = cast(RenderOptions, captured["options"])
    assert options.width == 1080
    assert options.height == 1920
    assert options.duration_sec == pytest.approx(2.0)
