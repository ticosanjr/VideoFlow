"""Testes da Fase 2 v0.11.0: curvas de easing, wallpapers e pós-composição alpha."""

from __future__ import annotations

import base64
import io
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import get_args

import pytest
from PIL import Image
from pydantic import ValidationError

from broll_factory.media.ffmpeg import (
    compose_video_over_wallpaper,
    encode_png_stream,
    probe_media,
)
from broll_factory.render.styles_config import (
    EASING_CATALOG,
    CardStyleConfig,
    EasingCurve,
    apply_easing,
)
from broll_factory.render.wallpapers import (
    WALLPAPER_PRESETS,
    WallpaperConfig,
    WallpaperPreset,
    delete_wallpaper_image,
    list_saved_wallpapers,
    render_wallpaper_png,
    resolve_wallpaper_css,
    save_wallpaper_image,
)

COMMON_JS = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "broll_factory"
    / "render"
    / "templates"
    / "_common.js"
)


def _png_bytes(
    size: tuple[int, int] = (64, 48),
    color: tuple[int, int, int] = (20, 180, 90),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _pixel_rgb(image: Image.Image, xy: tuple[int, int]) -> tuple[int, int, int]:
    pixel = image.getpixel(xy)
    assert isinstance(pixel, tuple)
    return (int(pixel[0]), int(pixel[1]), int(pixel[2]))


# -- Easing -------------------------------------------------------------------------


def test_easing_catalog_python_curves_and_edges() -> None:
    names = get_args(EasingCurve)
    assert len(names) == 10
    assert set(EASING_CATALOG) == set(names)
    for name in names:
        entry = EASING_CATALOG[name]
        assert entry["label"]
        assert entry["description"]
        assert apply_easing(name, 0.0) == pytest.approx(0.0, abs=1e-9)
        assert apply_easing(name, 1.0) == pytest.approx(1.0, abs=1e-9)
        for x in (0.1, 0.25, 0.5, 0.75, 0.9):
            value = apply_easing(name, x)
            assert math.isfinite(value)
    assert apply_easing("linear", 0.3) == pytest.approx(0.3)
    assert apply_easing("slow_fast_slow", 0.1) == pytest.approx(8 * 0.1**4)
    assert apply_easing("slow_fast_slow", 0.75) == pytest.approx(
        1 - ((-2 * 0.75 + 2) ** 4) / 2
    )
    assert apply_easing("ease_in_out_cubic", 0.5) == pytest.approx(0.5)
    assert apply_easing("ease_in_out_quint", 0.5) == pytest.approx(0.5)
    assert apply_easing("ease_in_out_sine", 0.5) == pytest.approx(0.5)
    assert apply_easing("ease_in_cubic", 0.5) == pytest.approx(0.125)
    assert apply_easing("ease_out_cubic", 0.5) == pytest.approx(0.875)
    assert apply_easing("ease_out_expo", 0.0) == pytest.approx(0.0)
    assert apply_easing("ease_out_expo", 1.0) == pytest.approx(1.0)
    assert apply_easing("ease_out_back", 0.5) == pytest.approx(1.0876975, abs=1e-4)
    assert apply_easing("spring_soft", 0.0) == 0.0
    assert apply_easing("spring_soft", 1.0) == 1.0
    assert apply_easing("linear", -1.0) == 0.0
    assert apply_easing("linear", 2.0) == 1.0
    assert apply_easing("linear", float("nan")) == 0.0


def test_easing_and_wallpaper_js_helpers(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node indisponível para validar _common.js")
    curves = list(EASING_CATALOG)
    script = tmp_path / "check_common.js"
    script.write_text(
        "\n".join(
            [
                "global.window = {};",
                "const fs = require('fs');",
                f"eval(fs.readFileSync({json.dumps(str(COMMON_JS))}, 'utf8'));",
                "const c = window.__BrollCommon;",
                f"const curves = {json.dumps(curves)};",
                "const out = {};",
                "for (const name of curves) {",
                "  out[name] = [0, 0.1, 0.5, 0.9, 1].map(x => c.applyEasing(name, x));",
                "}",
                "const stage = {style: {}};",
                "c.applyWallpaper(stage, {mode: 'gradient', color_a: '#ff0000',"
                " color_b: '#0000ff', angle_deg: 90});",
                "const stageTransparent = {style: {}};",
                "c.applyWallpaper(stageTransparent, {mode: 'transparent'});",
                "const stageImage = {style: {}};",
                "c.applyWallpaper(stageImage, {mode: 'image',"
                " image_data_uri: 'data:image/png;base64,AAAA'});",
                "const stagePreset = {style: {}};",
                "c.applyWallpaper(stagePreset, {mode: 'preset', preset: 'sunset_warm'});",
                "const card = {style: {}};",
                "c.applyCardMotionV2(card, null, {accent_color: '#1d9bf0',"
                " entry_effect: 'none', motion_effect: 'zoom_in', exit_effect: 'none',"
                " entry_easing: 'linear', motion_easing: 'linear', exit_easing: 'linear',"
                " motion_intensity: 0}, 5, 11);",
                "console.log(JSON.stringify({out, grad: stage.style.background,"
                " transparent: stageTransparent.style.background,"
                " image: stageImage.style.backgroundImage,"
                " preset: stagePreset.style.background,"
                " zeroTransform: card.style.transform}));",
            ]
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        [node, str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    js_curves = payload["out"]
    for name in curves:
        values = js_curves[name]
        assert values[0] == pytest.approx(0.0, abs=1e-9)
        assert values[-1] == pytest.approx(1.0, abs=1e-9)
        for py_x, js_value in zip(
            (0.0, 0.1, 0.5, 0.9, 1.0), values, strict=True
        ):
            assert js_value == pytest.approx(apply_easing(name, py_x), abs=1e-6)
    assert "linear-gradient(90deg" in payload["grad"]
    assert "#ff0000" in payload["grad"]
    assert "#0000ff" in payload["grad"]
    assert payload["transparent"] == "transparent"
    assert "data:image/png;base64,AAAA" in payload["image"]
    assert "gradient" in payload["preset"]
    assert "scale(1.00000)" in payload["zeroTransform"]
    assert "NaN" not in payload["zeroTransform"]


def test_card_style_new_fields_defaults_and_validation() -> None:
    style = CardStyleConfig()
    assert style.entry_easing == "ease_out_back"
    assert style.motion_easing == "ease_in_out_sine"
    assert style.exit_easing == "ease_in_cubic"
    assert style.motion_intensity == 1.0
    assert style.wallpaper is None
    zero = CardStyleConfig(motion_intensity=0.0)
    assert zero.motion_intensity == 0.0
    nested = CardStyleConfig(
        wallpaper=WallpaperConfig(
            mode="gradient", color_a="#ff0000", color_b="#0000ff"
        )
    )
    assert nested.wallpaper is not None
    assert nested.wallpaper.mode == "gradient"
    with pytest.raises(ValidationError):
        CardStyleConfig(motion_intensity=9.0)
    with pytest.raises(ValidationError):
        CardStyleConfig(entry_easing="curva_inexistente")  # type: ignore[arg-type]


# -- Wallpapers ---------------------------------------------------------------------


def test_wallpaper_config_validation_presets_and_css() -> None:
    config = WallpaperConfig()
    assert config.mode == "preset"
    assert config.preset == "studio_dark"
    assert set(WALLPAPER_PRESETS) == set(get_args(WallpaperPreset))
    assert len(WALLPAPER_PRESETS) == 10
    for preset_name, preset in WALLPAPER_PRESETS.items():
        assert preset["label"]
        assert "gradient" in str(preset["preview_css"])
        assert preset_name in WALLPAPER_PRESETS
    with pytest.raises(ValidationError):
        WallpaperConfig(color_a="red")
    with pytest.raises(ValidationError):
        WallpaperConfig(image_name="../../etc/passwd")
    with pytest.raises(ValidationError):
        WallpaperConfig(image_name="sub/dir.png")
    with pytest.raises(ValidationError):
        WallpaperConfig(image_name="..\\evil.png")
    assert WallpaperConfig(image_name="fundo.png").image_name == "fundo.png"
    gradient_css = resolve_wallpaper_css(
        WallpaperConfig(mode="gradient", color_a="#ff0000", color_b="#0000ff", angle_deg=90)
    )
    assert "#ff0000" in gradient_css and "#0000ff" in gradient_css
    assert resolve_wallpaper_css(WallpaperConfig(mode="transparent")) == "transparent"
    assert resolve_wallpaper_css(WallpaperConfig(mode="solid", color_a="#112233")) == "#112233"
    assert "gradient" in resolve_wallpaper_css(WallpaperConfig(mode="preset"))


def test_wallpaper_save_list_delete_and_errors(tmp_path: Path) -> None:
    wallpapers_dir = tmp_path / "wallpapers"
    png = _png_bytes()
    saved = save_wallpaper_image(wallpapers_dir, "fundo.png", png)
    assert saved.exists()
    assert saved.name == "fundo.png"
    listed = list_saved_wallpapers(wallpapers_dir)
    assert [item.name for item in listed] == ["fundo.png"]
    assert delete_wallpaper_image(wallpapers_dir, "fundo.png") is True
    assert not saved.exists()
    assert delete_wallpaper_image(wallpapers_dir, "fundo.png") is False
    assert list_saved_wallpapers(wallpapers_dir) == []

    with pytest.raises(ValueError):
        save_wallpaper_image(wallpapers_dir, "falso.png", b"not an image")
    assert not (wallpapers_dir / "falso.png").exists()
    with pytest.raises(ValueError):
        save_wallpaper_image(wallpapers_dir, "grande.png", png, max_bytes=10)
    with pytest.raises(ValueError):
        save_wallpaper_image(wallpapers_dir, "arquivo.exe", png)
    with pytest.raises(ValueError):
        save_wallpaper_image(wallpapers_dir, "../../evil.png", png)
    assert not (tmp_path / "evil.png").exists()
    with pytest.raises(ValueError):
        delete_wallpaper_image(wallpapers_dir, "../x.png")
    sanitized = save_wallpaper_image(wallpapers_dir, "meu fundo.png", png)
    assert sanitized.name == "meu-fundo.png"
    assert sanitized.exists()


def test_render_wallpaper_png_modes(tmp_path: Path) -> None:
    solid_path = tmp_path / "solid.png"
    render_wallpaper_png(
        WallpaperConfig(mode="solid", color_a="#112233"),
        solid_path,
        120,
        80,
    )
    with Image.open(solid_path) as solid:
        assert solid.size == (120, 80)
        assert solid.convert("RGB").getpixel((10, 10)) == (17, 34, 51)

    gradient_path = tmp_path / "gradient.png"
    render_wallpaper_png(
        WallpaperConfig(
            mode="gradient",
            color_a="#ff0000",
            color_b="#0000ff",
            angle_deg=0.0,
        ),
        gradient_path,
        160,
        90,
    )
    with Image.open(gradient_path) as gradient:
        rgb = gradient.convert("RGB")
        pixels = [
            _pixel_rgb(rgb, (x, y)) for x in (0, 80, 159) for y in (0, 45, 89)
        ]
        assert any(pixel[0] > 150 and pixel[2] < 100 for pixel in pixels)
        assert any(pixel[2] > 150 and pixel[0] < 100 for pixel in pixels)

    preset_path = tmp_path / "preset.png"
    render_wallpaper_png(
        WallpaperConfig(mode="preset", preset="ocean_deep"),
        preset_path,
        160,
        90,
    )
    with Image.open(preset_path) as preset_image:
        assert preset_image.size == (160, 90)

    wallpapers_dir = tmp_path / "wallpapers"
    save_wallpaper_image(wallpapers_dir, "foto.png", _png_bytes((120, 90), (30, 200, 60)))
    image_path = tmp_path / "image-mode.png"
    render_wallpaper_png(
        WallpaperConfig(
            mode="image",
            image_name="foto.png",
            blur_px=2.0,
            dim_opacity=0.4,
        ),
        image_path,
        120,
        80,
        wallpapers_dir=wallpapers_dir,
    )
    with Image.open(image_path) as image_wallpaper:
        assert image_wallpaper.size == (120, 80)
        pixel = _pixel_rgb(image_wallpaper.convert("RGB"), (60, 40))
        assert pixel[1] > 40
    with pytest.raises(ValueError):
        render_wallpaper_png(
            WallpaperConfig(mode="transparent"), tmp_path / "t.png", 10, 10
        )
    with pytest.raises(FileNotFoundError):
        render_wallpaper_png(
            WallpaperConfig(mode="image", image_name="nao-existe.png"),
            tmp_path / "missing.png",
            10,
            10,
            wallpapers_dir=wallpapers_dir,
        )
    data_uri = "data:image/png;base64," + base64.b64encode(_png_bytes()).decode()
    uri_path = tmp_path / "uri.png"
    render_wallpaper_png(
        WallpaperConfig(mode="image", image_data_uri=data_uri),
        uri_path,
        64,
        48,
    )
    assert uri_path.exists()


def test_compose_video_over_wallpaper_real_alpha(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    Image.new("RGBA", (160, 120), (230, 90, 50, 170)).save(buffer, format="PNG")
    frame = buffer.getvalue()
    alpha_video = tmp_path / "alpha.mov"
    encode_png_stream(
        iter([frame] * 6),
        alpha_video,
        fps=12,
        alpha=True,
        alpha_format="mov",
    )
    source_info = probe_media(alpha_video)
    wallpaper_png = tmp_path / "wallpaper.png"
    render_wallpaper_png(
        WallpaperConfig(
            mode="gradient", color_a="#ff0000", color_b="#0000ff", angle_deg=135.0
        ),
        wallpaper_png,
        160,
        120,
    )
    output = tmp_path / "composed.mp4"
    result = compose_video_over_wallpaper(alpha_video, wallpaper_png, output)
    assert output.exists()
    assert result.width == source_info.width
    assert result.height == source_info.height
    assert result.has_alpha is False
    assert result.duration_sec >= source_info.duration_sec * 0.8
    probed = probe_media(output)
    assert probed.width == source_info.width
    assert probed.height == source_info.height
    assert probed.has_alpha is False
    resized = tmp_path / "composed-resized.mp4"
    resized_info = compose_video_over_wallpaper(
        alpha_video, wallpaper_png, resized, width=320, height=180
    )
    assert resized_info.width == 320
    assert resized_info.height == 180
    assert resized_info.has_alpha is False
    with pytest.raises(FileNotFoundError):
        compose_video_over_wallpaper(
            tmp_path / "nao-existe.mov", wallpaper_png, tmp_path / "x.mp4"
        )
    with pytest.raises(FileNotFoundError):
        compose_video_over_wallpaper(
            alpha_video, tmp_path / "nao-existe.png", tmp_path / "x.mp4"
        )
