"""Phase 6 tests: ASS Margins respect vf_core safe areas."""

from __future__ import annotations

from vf_core.contracts import safe_area_for

from vf_captions.ass_writer import render_ass
from vf_captions.models import CaptionChunk, CaptionWordTiming
from vf_captions.presets import apply_size_and_position, resolve_preset


def _style_fields(document: str) -> list[str]:
    line = next(item for item in document.splitlines() if item.startswith("Style: editorial_gold,"))
    return line.split(",")


def test_presets_respect_safe_area_margins_for_landscape_and_portrait() -> None:
    landscape = resolve_preset("editorial_gold", 1920, 1080)
    safe_landscape = safe_area_for("landscape_16_9")
    assert landscape.margin_v >= safe_landscape.bottom_px
    assert landscape.margin_l >= safe_landscape.left_px
    assert landscape.margin_r >= safe_landscape.right_px

    portrait = resolve_preset("editorial_gold", 1080, 1920)
    safe_portrait = safe_area_for("portrait_9_16")
    assert portrait.margin_v >= safe_portrait.bottom_px
    assert portrait.margin_l >= safe_portrait.left_px
    assert portrait.margin_r >= safe_portrait.right_px

    lower = apply_size_and_position(portrait, position="lower_third")
    assert lower.margin_v >= safe_portrait.bottom_px
    assert lower.margin_r >= safe_portrait.right_px


def test_render_ass_enforces_safe_area_even_for_legacy_preset_margins() -> None:
    portrait = resolve_preset("editorial_gold", 1080, 1920).model_copy(
        update={"margin_v": 10, "margin_l": 4, "margin_r": 4}
    )
    chunk = CaptionChunk(
        words=[
            CaptionWordTiming(
                text="teste",
                start_sec=0.0,
                end_sec=1.0,
                line_index=0,
            )
        ],
        start_sec=0.0,
        end_sec=1.0,
        preset=portrait,
    )
    fields = _style_fields(render_ass([chunk]))
    assert int(fields[19]) >= safe_area_for("portrait_9_16").left_px
    assert int(fields[20]) >= safe_area_for("portrait_9_16").right_px
    assert int(fields[21]) >= safe_area_for("portrait_9_16").bottom_px
