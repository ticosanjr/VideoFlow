"""Testes da Fase 2 v0.10: 6 novos cards + registro unificado."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, cast

import pytest
from PIL import Image
from pydantic import ValidationError

from broll_factory.media.ffmpeg import probe_media
from broll_factory.render.cards import (
    CARD_EXAMPLES,
    CARD_REGISTRY,
    CardKind,
    ChartCardPayload,
    ComparisonCardPayload,
    get_card_catalog,
    preview_card_png,
    render_card,
)
from broll_factory.render.renderer import RenderOptions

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

NEW_KINDS = ["stat", "comparison", "chart", "code", "list_timeline", "social_comment"]
SHORT_OPTIONS = RenderOptions(width=640, height=360, fps=10, duration_sec=0.3)


def _preview_ok(tmp_path: Path, kind: str, name: str) -> Path:
    output = preview_card_png(
        kind,  # type: ignore[arg-type]
        dict(CARD_EXAMPLES[cast(CardKind, kind)]),
        tmp_path / name,
    )
    assert output.is_file() and output.stat().st_size > 0
    with Image.open(output) as image:
        assert image.size == (1920, 1080)
    return output


@pytest.mark.parametrize("kind", NEW_KINDS)
def test_new_card_preview_png(tmp_path: Path, kind: str) -> None:
    _preview_ok(tmp_path, kind, f"{kind}.png")


@pytest.mark.parametrize("kind", NEW_KINDS)
def test_new_card_render_mp4_short(tmp_path: Path, kind: str) -> None:
    output = tmp_path / f"{kind}.mp4"
    info = render_card(
        kind,  # type: ignore[arg-type]
        dict(CARD_EXAMPLES[cast(CardKind, kind)]),
        output,
        SHORT_OPTIONS,
    )
    assert output.is_file()
    assert (info.width, info.height) == (640, 360)


def test_stat_counter_animates_between_samples(tmp_path: Path) -> None:
    first = preview_card_png(
        "stat",
        dict(CARD_EXAMPLES["stat"]),
        tmp_path / "stat_t0.png",
        sample_t=0.0,
    )
    last = preview_card_png(
        "stat",
        dict(CARD_EXAMPLES["stat"]),
        tmp_path / "stat_t1.png",
        sample_t=1.0,
    )
    assert first.read_bytes() != last.read_bytes()


def test_stat_portrait_render_dimensions(tmp_path: Path) -> None:
    output = tmp_path / "stat_portrait.mp4"
    info = render_card(
        "stat",
        dict(CARD_EXAMPLES["stat"]),
        output,
        RenderOptions(fps=10, duration_sec=0.3),
        aspect_preset="portrait_9_16",
    )
    assert (info.width, info.height) == (1080, 1920)


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
def test_chart_orientations(tmp_path: Path, orientation: str) -> None:
    payload = dict(CARD_EXAMPLES["chart"])
    payload["chart_orientation"] = orientation
    output = preview_card_png("chart", payload, tmp_path / f"chart-{orientation}.png")
    assert output.is_file() and output.stat().st_size > 0


def test_chart_invalid_payloads_fail_closed() -> None:
    with pytest.raises(ValidationError):
        ChartCardPayload.model_validate({"title": "X", "items": []})
    with pytest.raises(ValidationError):
        ChartCardPayload.model_validate(
            {
                "title": "X",
                "items": [
                    {"label": "A", "value": 1},
                    {"label": "B", "value": -1},
                ],
            }
        )


def test_comparison_invalid_item_counts_fail_closed() -> None:
    base = {
        "title": "T",
        "left_title": "A",
        "right_title": "B",
    }
    with pytest.raises(ValidationError):
        ComparisonCardPayload.model_validate({**base, "items": []})
    with pytest.raises(ValidationError):
        ComparisonCardPayload.model_validate(
            {
                **base,
                "items": [
                    {"label": str(i), "left_value": "1", "right_value": "2"}
                    for i in range(9)
                ],
            }
        )


def test_code_card_escapes_script_payload(tmp_path: Path) -> None:
    payload = dict(CARD_EXAMPLES["code"])
    payload["code"] = '<script>alert(1)</script>\nprint("oi")'
    output = preview_card_png("code", payload, tmp_path / "code-xss.png")
    assert output.is_file() and output.stat().st_size > 0
    template_text = (TEMPLATES_DIR / "code_card.html").read_text(
        encoding="utf-8"
    )
    assert "innerHTML" not in template_text


def test_render_card_unknown_kind_and_preset(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        render_card(
            "desconhecido",  # type: ignore[arg-type]
            {},
            tmp_path / "x.mp4",
            SHORT_OPTIONS,
        )
    with pytest.raises(ValueError):
        render_card(
            "stat",
            dict(CARD_EXAMPLES["stat"]),
            tmp_path / "x.mp4",
            SHORT_OPTIONS,
            style_preset="inexistente",
        )


def test_render_card_with_style_preset(tmp_path: Path) -> None:
    output = tmp_path / "stat_preset.mp4"
    info = render_card(
        "stat",
        dict(CARD_EXAMPLES["stat"]),
        output,
        SHORT_OPTIONS,
        style_preset="ai_neon",
    )
    assert output.is_file()
    assert info.width == 640


def test_stat_alpha_preview(tmp_path: Path) -> None:
    payload = dict(CARD_EXAMPLES["stat"])
    payload["alpha"] = True
    output = preview_card_png("stat", payload, tmp_path / "stat_alpha.png")
    assert output.is_file() and output.stat().st_size > 0


def test_catalog_covers_nine_kinds_and_presets() -> None:
    catalog: dict[str, Any] = cast(dict[str, Any], get_card_catalog())
    kinds = [card["kind"] for card in catalog["cards"]]
    assert kinds == list(CARD_REGISTRY)
    assert len(kinds) == 13
    for card in catalog["cards"]:
        assert card["label"]
        assert card["description"]
        assert card["default_tag"].startswith("tipo:")
        assert card["example"]
    assert "tech_dark" in catalog["style_presets"]
    assert "cinematic_warm" in catalog["look_effects"]
    assert "fade_in_out" in catalog["transition_effects"]
    assert "portrait_9_16" in catalog["aspects"]
    assert probe_media is not None


@pytest.mark.parametrize("kind", NEW_KINDS)
def test_new_template_files_offline_and_safe(kind: str) -> None:
    template = TEMPLATES_DIR / f"{kind}_card.html"
    text = template.read_text(encoding="utf-8")
    assert "innerHTML" not in text
    assert 'src="http' not in text
    assert "href=\"http" not in text
    assert "@import" not in text
    assert "cdn" not in text.casefold()
