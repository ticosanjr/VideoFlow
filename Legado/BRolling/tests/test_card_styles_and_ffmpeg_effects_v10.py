"""Testes da Fase 1 v0.10: CardStyleConfig, efeitos JS e looks FFmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from broll_factory.media import VideoLookEffect, VideoTransitionEffect
from broll_factory.media.ffmpeg import (
    image_to_ken_burns,
    normalize_video,
    probe_media,
)
from broll_factory.render.renderer import render_preview_png
from broll_factory.render.styles_config import (
    ASPECT_DIMENSIONS,
    CARD_STYLE_PRESETS,
    CardStyleConfig,
    resolve_aspect_dimensions,
)

pytest.importorskip("playwright")

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

TEMPLATES_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "broll_factory"
    / "render"
    / "templates"
)


def _make_video(path: Path, duration: float = 1.0) -> Path:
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
            f"testsrc=duration={duration}:size=640x360:rate=24",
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


def _make_image(path: Path) -> Path:
    Image.new("RGB", (960, 540), (40, 90, 160)).save(path, format="PNG")
    return path


# -- CardStyleConfig --------------------------------------------------------


def test_card_style_defaults() -> None:
    style = CardStyleConfig()
    assert style.theme == "dark"
    assert style.accent_color == "#1d9bf0"
    assert style.background_style == "radial"
    assert style.font_family == "sans"
    assert style.corner_radius == "rounded"
    assert style.shadow_intensity == "deep"
    assert style.entry_effect == "pop_back"
    assert style.exit_effect == "none"
    assert style.motion_effect == "gentle_float"
    assert style.highlight_style == "marker"
    assert style.border_glow is False
    assert style.badge_label == ""
    assert style.watermark_text == ""
    assert style.alpha is False


def test_card_style_accent_normalized_lowercase() -> None:
    style = CardStyleConfig(accent_color="#A855F7")
    assert style.accent_color == "#a855f7"


@pytest.mark.parametrize("bad_color", ["red", "#12345", "#1234567", "1d9bf0", ""])
def test_card_style_invalid_accent_color(bad_color: str) -> None:
    with pytest.raises(ValidationError):
        CardStyleConfig(accent_color=bad_color)


@pytest.mark.parametrize(
    "field", ["badge_label", "watermark_text"]
)
def test_card_style_text_max_length(field: str) -> None:
    with pytest.raises(ValidationError):
        CardStyleConfig(**{field: "x" * 49})  # type: ignore[arg-type]


def test_card_style_presets_all_present() -> None:
    assert set(CARD_STYLE_PRESETS) == {
        "tech_dark",
        "editorial_light",
        "ai_neon",
        "minimal_paper",
        "cinematic_slate",
        "glass_dark",
        "alert_amber",
    }
    for name, preset in CARD_STYLE_PRESETS.items():
        assert isinstance(preset, CardStyleConfig), name


def test_resolve_aspect_dimensions() -> None:
    assert resolve_aspect_dimensions("landscape_16_9") == (1920, 1080)
    assert resolve_aspect_dimensions("portrait_9_16") == (1080, 1920)
    assert resolve_aspect_dimensions("square_1_1") == (1080, 1080)
    assert ASPECT_DIMENSIONS["portrait_9_16"] == (1080, 1920)
    with pytest.raises(ValueError):
        resolve_aspect_dimensions("wide")  # type: ignore[arg-type]


# -- Templates com style customizado ---------------------------------------


def _preview(
    tmp_path: Path,
    template: str,
    payload: dict[str, object],
    *,
    name: str,
    width: int = 640,
    height: int = 360,
    sample_t: float = 0.5,
) -> Path:
    output = render_preview_png(
        TEMPLATES_DIR / template,
        payload,
        tmp_path / name,
        width=width,
        height=height,
        sample_t=sample_t,
    )
    assert output.is_file() and output.stat().st_size > 0
    with Image.open(output) as image:
        assert image.size == (width, height)
    return output


def test_tweet_card_custom_style(tmp_path: Path) -> None:
    payload: dict[str, object] = {
        "author_name": "Sam Altman",
        "author_handle": "sama",
        "text": "um tweet com estilo neon customizado",
        "highlight_phrase": "estilo neon",
        "style": CardStyleConfig(
            theme="neon",
            accent_color="#A855F7",
            entry_effect="flip_in",
            badge_label="NOVO",
            watermark_text="broll-factory",
        ).model_dump(mode="json"),
    }
    output = _preview(
        tmp_path, "tweet_card.html", payload, name="tweet_style.png"
    )
    with Image.open(output) as image:
        assert len(image.convert("RGB").getcolors(maxcolors=100000) or []) > 5


def test_headline_card_custom_style_portrait(tmp_path: Path) -> None:
    payload: dict[str, object] = {
        "source_name": "Tech Daily",
        "headline": "O futuro chega mais rápido do que parece",
        "subtitle": "Modelos locais ficam mais fortes.",
        "highlight_phrase": "mais rápido",
        "style": CARD_STYLE_PRESETS["editorial_light"].model_dump(
            mode="json"
        ),
    }
    _preview(
        tmp_path,
        "headline_card.html",
        payload,
        name="headline_portrait.png",
        width=1080,
        height=1920,
    )


def test_quote_card_custom_style_and_legacy(tmp_path: Path) -> None:
    styled: dict[str, object] = {
        "quote": "A melhor forma de prever o futuro é inventá-lo",
        "author": "Alan Kay",
        "highlight_phrase": "inventá-lo",
        "style": CARD_STYLE_PRESETS["cinematic_slate"].model_dump(
            mode="json"
        ),
    }
    _preview(tmp_path, "quote_card.html", styled, name="quote_style.png")

    legacy: dict[str, object] = {
        "quote": "A melhor forma de prever o futuro é inventá-lo",
        "author": "Alan Kay",
        "highlight_phrase": "inventá-lo",
        "theme": "light",
        "alpha": True,
    }
    _preview(tmp_path, "quote_card.html", legacy, name="quote_legacy.png")


# -- FFmpeg looks/transições/motions ----------------------------------------


def test_normalize_video_look_and_transition(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "src.mp4", duration=1.0)
    output = tmp_path / "out.mp4"
    info = normalize_video(
        source,
        output,
        width=640,
        height=360,
        look_effect="cinematic_warm",
        transition_effect="fade_in_out",
        duration_sec=1.0,
    )
    assert output.is_file()
    assert (info.width, info.height) == (640, 360)


def test_normalize_video_invalid_look_fails_closed(
    tmp_path: Path,
) -> None:
    source = _make_video(tmp_path / "src.mp4", duration=0.5)
    with pytest.raises(ValueError):
        normalize_video(
            source,
            tmp_path / "out.mp4",
            look_effect="invalido",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        normalize_video(
            source,
            tmp_path / "out.mp4",
            transition_effect="invalido",  # type: ignore[arg-type]
        )


def test_image_to_ken_burns_new_motions_and_effects(
    tmp_path: Path,
) -> None:
    image = _make_image(tmp_path / "img.png")
    output = tmp_path / "kb.mp4"
    info = image_to_ken_burns(
        image,
        output,
        duration_sec=0.5,
        fps=24,
        motion="pan_up",
        look_effect="noir_bw",
        transition_effect="fade_in_out",
    )
    assert output.is_file()
    assert (info.width, info.height) == (1920, 1080)


@pytest.mark.parametrize(
    "motion",
    [
        "zoom_in_slow",
        "zoom_out_slow",
        "diagonal_tl_br",
        "diagonal_br_tl",
        "pan_down",
        "static",
    ],
)
def test_image_to_ken_burns_extra_motions(
    tmp_path: Path, motion: str
) -> None:
    image = _make_image(tmp_path / "img.png")
    output = tmp_path / f"kb-{motion}.mp4"
    info = image_to_ken_burns(
        image,
        output,
        duration_sec=0.4,
        fps=24,
        motion=motion,  # type: ignore[arg-type]
    )
    assert output.is_file()
    assert (info.width, info.height) == (1920, 1080)


def test_image_to_ken_burns_invalid_effects_fail_closed(
    tmp_path: Path,
) -> None:
    image = _make_image(tmp_path / "img.png")
    with pytest.raises(ValueError):
        image_to_ken_burns(
            image,
            tmp_path / "kb.mp4",
            duration_sec=0.5,
            look_effect="invalido",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        image_to_ken_burns(
            image,
            tmp_path / "kb.mp4",
            duration_sec=0.5,
            transition_effect="invalido",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        image_to_ken_burns(
            image,
            tmp_path / "kb.mp4",
            duration_sec=0.5,
            motion="invalido",  # type: ignore[arg-type]
        )


def test_effect_literals_exported_from_media_package() -> None:
    assert VideoLookEffect.__args__[0] == "none"  # type: ignore[attr-defined]
    assert "fade_in_out" in VideoTransitionEffect.__args__  # type: ignore[attr-defined]
    assert probe_media is not None
