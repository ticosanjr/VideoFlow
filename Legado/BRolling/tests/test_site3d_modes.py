"""Testes da Fase 3 v0.8: modos de câmera/scroll do site_3d configurável."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

import broll_factory.render.renderer as renderer_module
from broll_factory.render.renderer import (
    RenderOptions,
    Site3DPayload,
    SiteRenderConfig,
    render_preview_png,
    render_site_3d,
)

SHORT_OPTIONS = RenderOptions(
    width=640, height=360, fps=10, duration_sec=0.5, encoder="libx264"
)


@pytest.fixture(scope="module")
def tall_screenshot(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("shots") / "tall.png"
    width, height = 1920, 4000
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = (np.arange(height, dtype=np.uint16)[:, None] * 255 // height).astype(
        np.uint8
    )
    arr[:, :, 1] = (
        np.arange(width, dtype=np.uint16)[None, :] * 255 // width
    ).astype(np.uint8)
    arr[:, :, 2] = 128
    Image.fromarray(arr).save(path, format="PNG")
    return path


def _payload(screenshot: Path, **overrides: object) -> Site3DPayload:
    data: dict[str, object] = {
        "screenshot_path": screenshot,
        "title": "Pagina de teste",
        "url_label": "example.com",
    }
    data.update(overrides)
    return Site3DPayload(**data)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "preset",
    [
        "static",
        "flat",
        "tilt_left",
        "tilt_right",
        "zoom_in",
        "zoom_out",
        "full_turn",
        "spin_360",
    ],
)
def test_site3d_all_camera_presets_render(
    tmp_path: Path, tall_screenshot: Path, preset: str
) -> None:
    output = tmp_path / f"{preset}.mp4"
    info = render_site_3d(
        _payload(tall_screenshot, camera_preset=preset),
        output,
        SHORT_OPTIONS,
    )
    assert output.exists()
    assert (info.width, info.height) == (640, 360)
    assert info.duration_sec == pytest.approx(0.5, abs=0.4)


@pytest.mark.parametrize("scroll_mode", ["none", "down", "up", "down_up", "up_down"])
def test_site3d_all_scroll_modes_render(
    tmp_path: Path, tall_screenshot: Path, scroll_mode: str
) -> None:
    output = tmp_path / f"scroll-{scroll_mode}.mp4"
    info = render_site_3d(
        _payload(tall_screenshot, scroll_mode=scroll_mode),
        output,
        SHORT_OPTIONS,
    )
    assert output.exists()
    assert (info.width, info.height) == (640, 360)


def test_site3d_static_flat_frames_identical(
    tmp_path: Path, tall_screenshot: Path
) -> None:
    payload_data: dict[str, object] = {
        "screenshot_data_uri": renderer_module._data_uri_for_file(tall_screenshot),
        "title": "Pagina de teste",
        "url_label": "example.com",
        "scroll_start_pct": 0.0,
        "scroll_end_pct": 0.65,
        "tilt_x_deg": 6.0,
        "tilt_y_deg": -12.0,
        "camera_preset": "spin_360",
        "scroll_mode": "down_up",
        "animated": False,
        "enable_3d": False,
        "enable_scroll": True,
        "alpha": False,
    }
    first = render_preview_png(
        renderer_module._SITE_TEMPLATE,
        payload_data,
        tmp_path / "first.png",
        width=640,
        height=360,
        sample_t=0.0,
    )
    last = render_preview_png(
        renderer_module._SITE_TEMPLATE,
        payload_data,
        tmp_path / "last.png",
        width=640,
        height=360,
        sample_t=1.0,
    )
    first_arr = np.asarray(Image.open(first).convert("RGB"), dtype=np.float32)
    last_arr = np.asarray(Image.open(last).convert("RGB"), dtype=np.float32)
    assert float(np.abs(first_arr - last_arr).max()) == 0.0


def test_site_render_config_defaults_and_validation() -> None:
    config = SiteRenderConfig()
    assert config.duration_sec == 8.0
    assert config.camera_preset == "gentle_orbit"
    assert config.scroll_mode == "down"
    assert config.window_fit == "fill"

    with pytest.raises(ValidationError):
        SiteRenderConfig(duration_sec=0)
    with pytest.raises(ValidationError):
        SiteRenderConfig(scroll_start_pct=0.8, scroll_end_pct=0.2)
    with pytest.raises(ValidationError):
        SiteRenderConfig(tilt_x_deg=99.0)
