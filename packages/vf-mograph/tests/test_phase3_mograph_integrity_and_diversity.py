from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image
from vf_core.contracts import EditedTranscript
from vf_core.ffmpeg import probe_webm_has_alpha
from vf_core.mograph_diversity import ensure_distinct_mograph_items

from vf_mograph.cards_engine import compat as compat_module
from vf_mograph.models import MotionPlacement, MotionRenderError
from vf_mograph.pipeline import _normalize_placements
from vf_mograph.templates import render_template


def _png_bytes(size: tuple[int, int], rgba: tuple[int, int, int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", size, rgba).save(buffer, format="PNG")
    return buffer.getvalue()


def test_encode_png_stream_rejects_fully_transparent_overlay(
    tmp_path: Path,
) -> None:
    out = tmp_path / "transparent.webm"
    with pytest.raises(MotionRenderError) as excinfo:
        compat_module.encode_png_stream(
            [_png_bytes((32, 32), (0, 0, 0, 0))],
            out,
            fps=5,
            alpha=True,
            alpha_format="webm",
        )
    assert excinfo.value.code == "mograph_empty_overlay"
    assert not out.exists()


def test_encode_png_stream_accepts_visible_alpha_and_uses_crf24(
    tmp_path: Path,
) -> None:
    args = compat_module._encode_args(
        alpha=True,
        alpha_format="webm",
        encoder="auto",
    )
    crf_index = args.index("-crf")
    assert args[crf_index + 1] == "24"
    b_index = args.index("-b:v")
    assert args[b_index + 1] == "0"

    out = tmp_path / "visible.webm"
    compat_module.encode_png_stream(
        [
            _png_bytes((32, 32), (0, 0, 0, 0)),
            _png_bytes((32, 32), (255, 16, 16, 128)),
        ],
        out,
        fps=5,
        alpha=True,
        alpha_format="webm",
    )
    assert out.is_file()
    assert probe_webm_has_alpha(out) is True


def test_ensure_distinct_mograph_items_varies_duplicates_only() -> None:
    card_params = {"label": "Receita", "value": 42}
    items = [
        {
            "slot_id": "mograph_01",
            "category": "card",
            "canonical_template": "stat",
            "template": "stat_card",
            "params": card_params,
            "start_sec": 1.0,
            "end_sec": 4.0,
        },
        {
            "slot_id": "mograph_05",
            "category": "card",
            "canonical_template": "stat",
            "template": "stat_card",
            "params": dict(card_params),
            "start_sec": 5.0,
            "end_sec": 8.0,
        },
        {
            "slot_id": "mograph_02",
            "category": "template",
            "canonical_template": "lower_third",
            "template": "lower_third",
            "params": {"name": "Ana"},
            "start_sec": 9.0,
            "end_sec": 11.0,
        },
        {
            "slot_id": "mograph_06",
            "category": "template",
            "canonical_template": "lower_third",
            "template": "lower_third",
            "params": {"name": "Ana"},
            "start_sec": 12.0,
            "end_sec": 14.0,
        },
        {
            "slot_id": "mograph_07",
            "category": "template",
            "canonical_template": "lower_third",
            "template": "lower_third",
            "params": {"name": "Bia"},
            "start_sec": 15.0,
            "end_sec": 17.0,
        },
    ]
    varied = ensure_distinct_mograph_items(items)
    assert varied[0]["params"] == card_params
    assert varied[1]["params"] != varied[0]["params"]
    accent_a = varied[0]["params"].get("style", {}).get(
        "accent_color", "#1d9bf0"
    )
    accent_b = varied[1]["params"]["style"]["accent_color"]
    assert accent_b != accent_a
    assert varied[3]["params"] != varied[2]["params"]
    assert varied[3]["params"]["accent_color"] != varied[2].get(
        "accent_color", "#FFD60A"
    )
    # A genuinely distinct payload is left untouched.
    assert varied[4]["params"] == {"name": "Bia"}


def test_motion_placement_normalization_varies_identical_cards() -> None:
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=12.0,
        sentences=[],
    )
    placements = [
        MotionPlacement(
            asset_id="mograph_01",
            kind="graphic",
            template="lower_third",
            params={"name": "Ana"},
            start_sec=0.5,
            end_sec=3.0,
            enforce_reading_time=False,
        ),
        MotionPlacement(
            asset_id="mograph_05",
            kind="graphic",
            template="lower_third",
            params={"name": "Ana"},
            start_sec=6.0,
            end_sec=8.5,
            enforce_reading_time=False,
        ),
    ]
    normalized, warnings = _normalize_placements(
        placements, transcript, 12.0
    )
    assert warnings == []
    assert len(normalized) == 2
    assert normalized[0].params["name"] == "Ana"
    assert normalized[1].params != normalized[0].params
    assert "accent_color" in normalized[1].params
    assert json.dumps(normalized[0].params, sort_keys=True) != json.dumps(
        normalized[1].params, sort_keys=True
    )


def test_native_template_variant_css_changes_html_for_all_templates() -> None:
    base_params = {
        "lines": ["print('ok')"],
        "title": "VideoFlow",
        "language": "python",
    }
    base_html = render_template(
        "code_block", base_params, duration_sec=2.0
    )
    variant_params = {
        **base_params,
        "accent_color": "#FF5A36",
        "_vf_variant_css": "#FF5A36",
    }
    variant_html = render_template(
        "code_block", variant_params, duration_sec=2.0
    )
    assert base_html != variant_html
    assert "#ff5a36" in variant_html.casefold()
    assert "border-color:#ff5a36" in variant_html.casefold()
