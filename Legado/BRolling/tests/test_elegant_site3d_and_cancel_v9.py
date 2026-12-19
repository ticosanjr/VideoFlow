"""Testes da Fase 2 v0.9: presets elegantes, window_fit adaptativo e cancelamento."""

from __future__ import annotations

import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal, get_args

import pytest
from PIL import Image, ImageDraw

import broll_factory.extractors.web as web_module
import broll_factory.logging_utils as logging_module
from broll_factory.cancellation import OperationCancelledError, check_cancelled
from broll_factory.config import Settings
from broll_factory.extractors.web import capture_website, capture_website_passages
from broll_factory.render.renderer import (
    ELEGANT_SITE_PRESETS,
    RenderOptions,
    Site3DPayload,
    SiteCameraPreset,
    SiteRenderConfig,
    SiteWindowFit,
    render_site_3d,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

_TEMPLATE_TEXT = (
    Path(__file__).parent.parent
    / "src"
    / "broll_factory"
    / "render"
    / "templates"
    / "site_3d.html"
).read_text(encoding="utf-8")


@pytest.fixture()
def configured_logs(tmp_path: Path) -> Iterator[logging_module.LogStore]:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    store = logging_module.configure_log_store(settings)
    yield store
    store.close()
    logging_module._STORE = None


def _write_shot(path: Path, size: tuple[int, int] = (640, 360)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", size, (36, 64, 110))
    draw = ImageDraw.Draw(image)
    step = 64
    for x in range(0, size[0], step):
        draw.rectangle([x, 0, x + step // 2, size[1]], fill=(70, 110, 160))
    image.save(path, format="PNG")
    return path


def _options(duration_sec: float = 0.5, fps: int = 12) -> RenderOptions:
    return RenderOptions(
        width=640,
        height=360,
        fps=fps,
        duration_sec=duration_sec,
        encoder="libx264",
    )


def _payload(
    shot: Path,
    *,
    preset: SiteCameraPreset = "gentle_orbit",
    window_fit: SiteWindowFit = "adaptive",
) -> Site3DPayload:
    return Site3DPayload(
        screenshot_path=shot,
        title="Pagina de teste",
        url_label="example.com",
        scroll_start_pct=0.0,
        scroll_end_pct=0.5,
        tilt_x_deg=3.5,
        tilt_y_deg=-6.0,
        camera_preset=preset,
        window_fit=window_fit,
        scroll_mode="down",
    )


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
        yield f"http://127.0.0.1:{server.server_address[1]}/pagina"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


_PAGE_HTML = (
    b"<!DOCTYPE html><html><head><title>Pagina</title></head><body>"
    b"<h1>Texto destacado para captura</h1><p>Outro paragrafo qualquer.</p>"
    b"</body></html>"
)


# -- contratos de modelo/template --------------------------------------------------


def test_elegant_defaults_and_literals() -> None:
    config = SiteRenderConfig()
    assert config.duration_sec == 8.0
    assert config.camera_preset == "gentle_orbit"
    assert config.scroll_mode == "down"
    assert config.window_fit == "fill"
    assert config.tilt_x_deg == 3.5
    assert config.tilt_y_deg == -6.0
    assert ELEGANT_SITE_PRESETS == (
        "gentle_orbit",
        "cinematic_push",
        "drift_left",
        "drift_right",
        "showcase_reveal",
    )
    assert set(get_args(SiteCameraPreset)) == {
        "gentle_orbit",
        "cinematic_push",
        "drift_left",
        "drift_right",
        "showcase_reveal",
        "auto_rotate",
        "static",
        "flat",
        "tilt_left",
        "tilt_right",
        "zoom_in",
        "zoom_out",
        "full_turn",
        "spin_360",
    }
    assert set(get_args(SiteWindowFit)) == {
        "fill",
        "adaptive",
        "wide",
        "compact",
        "fullscreen",
    }
    payload = Site3DPayload(screenshot_path=Path("shot.png"))
    assert payload.window_fit == "fill"


def test_template_declares_presets_and_window_fits() -> None:
    for preset in (*ELEGANT_SITE_PRESETS, "auto_rotate", "full_turn", "spin_360"):
        assert f'"{preset}"' in _TEMPLATE_TEXT
    for fit in ("adaptive", "wide", "compact", "fullscreen"):
        assert f'"{fit}"' in _TEMPLATE_TEXT
    assert "applyWindowFit" in _TEMPLATE_TEXT
    assert "Math.max(480" in _TEMPLATE_TEXT
    assert "95vw" in _TEMPLATE_TEXT


def test_check_cancelled_helper() -> None:
    check_cancelled(None)
    check_cancelled(threading.Event())
    event = threading.Event()
    event.set()
    with pytest.raises(OperationCancelledError):
        check_cancelled(event, "render_frame")
    with pytest.raises(OperationCancelledError, match="cancelada pelo usuário"):
        check_cancelled(event)


# -- renders elegantes e window_fit -----------------------------------------------


@pytest.mark.parametrize("preset", list(ELEGANT_SITE_PRESETS))
def test_render_elegant_presets(tmp_path: Path, preset: SiteCameraPreset) -> None:
    shot = _write_shot(tmp_path / "shot.png")
    output = tmp_path / f"site-{preset}.mp4"
    info = render_site_3d(_payload(shot, preset=preset), output, _options())
    assert output.exists()
    assert info.width == 640
    assert info.height == 360


@pytest.mark.parametrize(
    "fit", ["adaptive", "wide", "compact", "fullscreen"]
)
def test_render_window_fits_short_page(
    tmp_path: Path, fit: SiteWindowFit
) -> None:
    shot = _write_shot(tmp_path / "short.png", size=(640, 240))
    output = tmp_path / f"fit-{fit}.mp4"
    info = render_site_3d(_payload(shot, window_fit=fit), output, _options())
    assert output.exists()
    assert (info.width, info.height) == (640, 360)


def test_render_adaptive_long_page_and_auto_rotate(tmp_path: Path) -> None:
    long_shot = _write_shot(tmp_path / "long.png", size=(640, 1600))
    long_output = tmp_path / "long.mp4"
    render_site_3d(
        _payload(long_shot, preset="gentle_orbit", window_fit="adaptive"),
        long_output,
        _options(),
    )
    assert long_output.exists()

    shot = _write_shot(tmp_path / "shot.png")
    auto_output = tmp_path / "auto.mp4"
    auto_preset: Literal["auto_rotate"] = "auto_rotate"
    render_site_3d(
        _payload(shot, preset=auto_preset), auto_output, _options()
    )
    assert auto_output.exists()


# -- cancelamento no render --------------------------------------------------------


def test_render_cancel_preset_event_leaves_no_partial(tmp_path: Path) -> None:
    shot = _write_shot(tmp_path / "shot.png")
    output = tmp_path / "out" / "cancelled.mp4"
    event = threading.Event()
    event.set()
    with pytest.raises(OperationCancelledError):
        render_site_3d(
            _payload(shot), output, _options(duration_sec=2.0), event
        )
    assert not output.exists()
    assert list(output.parent.glob("*")) == []


def test_render_cancel_midway_leaves_no_partial(
    tmp_path: Path,
    configured_logs: logging_module.LogStore,
) -> None:
    shot = _write_shot(tmp_path / "shot.png")
    output = tmp_path / "out" / "mid.mp4"
    event = threading.Event()
    timer = threading.Timer(0.6, event.set)
    timer.start()
    try:
        with pytest.raises(OperationCancelledError):
            render_site_3d(
                _payload(shot, preset="gentle_orbit"),
                output,
                _options(duration_sec=4.0, fps=30),
                event,
            )
    finally:
        timer.cancel()
        timer.join(timeout=5)
    assert not output.exists()
    assert list(output.parent.glob("*")) == []
    events = [entry.event for entry in configured_logs.query(limit=50)]
    assert "render_cancelled" in events


def test_render_emits_structured_logs(
    tmp_path: Path,
    configured_logs: logging_module.LogStore,
) -> None:
    shot = _write_shot(tmp_path / "shot.png")
    output = tmp_path / "logged.mp4"
    render_site_3d(
        _payload(shot, preset="cinematic_push", window_fit="wide"),
        output,
        _options(),
    )
    events = [entry.event for entry in configured_logs.query(limit=50)]
    assert "site_render_start" in events
    assert "render_start" in events
    assert "render_ok" in events


# -- cancelamento na captura web ----------------------------------------------------


def test_capture_cancel_preset_event(tmp_path: Path) -> None:
    event = threading.Event()
    event.set()
    with _serve(_PAGE_HTML) as url:
        with pytest.raises(OperationCancelledError):
            capture_website(
                url, tmp_path / "cap", cancel_event=event
            )
        with pytest.raises(OperationCancelledError):
            capture_website_passages(
                url, ["Texto destacado"], tmp_path / "caps", cancel_event=event
            )
    assert list((tmp_path / "cap").glob("*.png")) == []
    assert list((tmp_path / "caps").glob("*.png")) == []


def test_capture_passages_cancel_between_passages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    event = threading.Event()
    calls = {"count": 0}

    def fake_highlight(page: Any, highlight_text: str) -> dict[str, Any]:
        _ = page
        calls["count"] += 1
        if calls["count"] == 1:
            event.set()
        return {
            "found": True,
            "top": 120,
            "height": 40,
            "pageHeight": 1200,
            "excerpt": highlight_text,
        }

    monkeypatch.setattr(web_module, "_apply_passage_highlight", fake_highlight)
    with _serve(_PAGE_HTML) as url, pytest.raises(OperationCancelledError):
        capture_website_passages(
            url,
            ["Texto destacado", "Outro paragrafo", "Terceiro"],
            tmp_path / "caps",
            cancel_event=event,
        )
    screenshots = sorted((tmp_path / "caps").glob("*.png"))
    assert len(screenshots) == 1


def test_capture_emits_structured_logs(
    tmp_path: Path,
    configured_logs: logging_module.LogStore,
) -> None:
    with _serve(_PAGE_HTML) as url:
        results = capture_website_passages(
            url,
            ["Texto destacado para captura"],
            tmp_path / "caps",
        )
    assert len(results) == 1
    assert results[0].highlight_found is True
    events = [entry.event for entry in configured_logs.query(limit=50)]
    assert "web_capture_start" in events
    assert "web_passage_highlight" in events
    assert "web_capture_ok" in events
