from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError
from vf_core.themes import BrandTheme

from vf_mograph import cache, templates
from vf_mograph.cards_engine import templates_manager
from vf_mograph.cards_engine.compat import HtmlTemplateRecord
from vf_mograph.cards_engine.styles_config import CardStyleConfig
from vf_mograph.models import (
    CameraFxSuggestion,
    MotionApplyResult,
    MotionGraphicSpec,
    MotionPlacement,
    Perspective25DSpec,
    TextBehindSpec,
    WebScrollSpec,
)


def test_models_and_style_config_reject_nan_and_infinity() -> None:
    with pytest.raises(ValidationError, match="allow_inf_nan|finite"):
        MotionGraphicSpec(
            template="kpi_counter",
            params={"value_to": 1},
            duration_sec=float("nan"),
        )
    with pytest.raises(ValidationError):
        WebScrollSpec(
            url="https://example.com",
            scroll_speed_px_s=float("inf"),
        )
    with pytest.raises(ValidationError):
        TextBehindSpec(
            start_sec=0.0,
            end_sec=float("inf"),
            text="texto",
        )
    with pytest.raises(ValidationError):
        Perspective25DSpec(preset="tilt_left", feather=float("nan"))
    with pytest.raises(ValidationError):
        CameraFxSuggestion(
            start_sec=0.0,
            end_sec=1.0,
            effect="zoom_in",
            score=float("inf"),
        )
    with pytest.raises(ValidationError):
        MotionPlacement(
            kind="camera_fx",
            effect="zoom_in",
            start_sec=0.0,
            end_sec=1.0,
            scroll_speed_px_s=float("inf"),
        )
    with pytest.raises(ValidationError):
        MotionApplyResult(eta_sec=float("nan"))
    with pytest.raises(ValidationError):
        CardStyleConfig(motion_intensity=float("nan"))
    with pytest.raises(ValidationError):
        CardStyleConfig(motion_intensity=float("inf"))

    with pytest.raises(
        ValidationError,
        match="invalid_template_param:kpi_counter:value_to",
    ):
        MotionGraphicSpec(
            template="kpi_counter",
            params={"value_to": float("inf")},
        )
    with pytest.raises(
        ValidationError,
        match="invalid_template_param:kpi_counter:value_from",
    ):
        MotionGraphicSpec(
            template="kpi_counter",
            params={"value_to": 10, "value_from": float("nan")},
        )
    with pytest.raises(ValidationError):
        MotionGraphicSpec(
            template="kpi_counter",
            params={"value_to": 10, "value_from": True},
        )
    with pytest.raises(ValidationError):
        MotionGraphicSpec(
            template="bar_chart",
            params={
                "title": "x",
                "bars": [{"label": "a", "value": float("inf")}],
            },
        )
    with pytest.raises(
        ValidationError,
        match="invalid_template_param:line_chart:points",
    ):
        MotionGraphicSpec(
            template="line_chart",
            params={
                "title": "x",
                "points": [
                    {"label": "a", "value": 1},
                    {"label": "b", "value": float("nan")},
                ],
            },
        )
    with pytest.raises(
        ValidationError,
        match="donut_chart_positive_values_required",
    ):
        MotionGraphicSpec(
            template="donut_chart",
            params={
                "title": "x",
                "slices": [
                    {"label": "a", "value": 5},
                    {"label": "b", "value": -1},
                ],
            },
        )
    with pytest.raises(
        ValidationError,
        match="donut_chart_positive_values_required",
    ):
        MotionGraphicSpec(
            template="donut_chart",
            params={
                "title": "x",
                "slices": [
                    {"label": "a", "value": 5},
                    {"label": "b", "value": float("inf")},
                ],
            },
        )
    valid = MotionGraphicSpec(
        template="kpi_counter",
        params={"value_to": 10, "value_from": 0},
    )
    assert valid.template == "kpi_counter"


def test_render_template_escapes_script_close_and_theme_colors(
    tmp_path: Path,
) -> None:
    payload = "</script><script>alert(1)</script>"
    html_content = templates.render_template(
        "kpi_counter",
        {
            "value_to": 1,
            "prefix": payload + "\u2028\u2029",
            "suffix": payload,
        },
        width=640,
        height=360,
        duration_sec=2.0,
    )
    assert "<\\/script>" in html_content
    assert "</script><script>alert(1)" not in html_content
    assert html_content.count("</script>") == 1
    assert "\\u2028" in html_content
    assert "\\u2029" in html_content
    assert "\u2028" not in html_content
    assert "\u2029" not in html_content

    theme_path = tmp_path / "evil-theme.json"
    theme_path.write_text(
        json.dumps(
            {
                "name": "evil",
                "accent_color": "#112233",
                "secondary_color": "#445566",
                "text_color": "#fff}</style><script>",
                "muted_color": "#123}</style>",
            }
        ),
        encoding="utf-8",
    )
    themed = templates.render_template(
        "kpi_counter",
        {"value_to": 2},
        width=640,
        height=360,
        duration_sec=2.0,
        theme_path=str(theme_path),
    )
    assert "--vf-accent:#112233" in themed
    assert "--vf-accent-2:#445566" in themed
    assert "--vf-text:#F8FAFC" in themed
    assert "--vf-muted:#94A3B8" in themed
    assert "#fff}</style><script>" not in themed
    assert "#123}</style>" not in themed
    assert themed.count("</style>") == 1
    assert themed.count("<script>") == 1
    crafted_theme = BrandTheme.model_construct(
        name="crafted",
        accent_color="#112233}</style>",
        secondary_color="#445566}</style>",
        text_color="#fff}</style><script>",
        muted_color="#123}</style>",
    )
    crafted_css = templates._theme_css(crafted_theme)
    assert "--vf-accent:#38BDF8" in crafted_css
    assert "--vf-accent-2:#22D3EE" in crafted_css
    assert "--vf-text:#F8FAFC" in crafted_css
    assert "--vf-muted:#94A3B8" in crafted_css
    assert "</style>" not in crafted_css


def test_cache_rejects_path_traversal_and_nonfinite_params(
    tmp_path: Path,
) -> None:
    for key in ("", "../escape", "a/b", "a\\b", "..", "bad key", "x" * 129):
        with pytest.raises(ValueError, match="invalid_cache_key"):
            cache.cache_file_path(tmp_path, key)
    for suffix in ("/../x", "webm", ".", ".toolong1234567890", ".we-bm"):
        with pytest.raises(ValueError, match="invalid_cache_suffix"):
            cache.cache_file_path(tmp_path, "validkey", suffix=suffix)
    assert cache.cache_file_path(
        tmp_path,
        "valid.key",
        suffix=".webm",
    ) == tmp_path / "valid.key.webm"

    for kwargs in (
        {"fps": 0},
        {"fps": -1},
        {"duration_sec": float("nan")},
        {"duration_sec": float("inf")},
        {"duration_sec": 0.0},
        {"duration_sec": -1.0},
    ):
        with pytest.raises(ValueError, match="invalid_cache_params"):
            cache.compute_cache_key("kpi_counter", **kwargs)
    assert cache.compute_cache_key(
        "kpi_counter",
        fps=30,
        duration_sec=2.0,
    )


def test_templates_manager_blocks_slug_traversal_and_nan_sample_t(
    tmp_path: Path,
) -> None:
    for slug in ("../../evil", "../stat_card", "foo/bar", "foo\\bar"):
        with pytest.raises(ValueError, match="template não encontrado"):
            templates_manager.inspect_any_template_schema(slug)
    record = HtmlTemplateRecord(
        id=1,
        slug="free_html",
        name="Free HTML",
        description="free",
        file_path=tmp_path / "free.html",
        sample_data={},
        default_duration_sec=2.0,
        tags=[],
        labels=[],
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    for sample_t in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="invalid_sample_t"):
            templates_manager.preview_managed_template_lorem(
                record,
                tmp_path / "preview.png",
                sample_t=sample_t,
            )


def test_prepare_animatable_html_uses_atomic_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Path] = []
    original = templates_manager.write_text_atomic

    def tracking_write(path: Path, content: str, **kwargs: object) -> Path:
        calls.append(Path(path))
        return original(path, content, **kwargs)

    monkeypatch.setattr(
        templates_manager,
        "write_text_atomic",
        tracking_write,
    )
    free_output = templates_manager.prepare_animatable_html(
        "<div>livre</div>",
        tmp_path / "free.html",
    )
    assert free_output.is_file()
    assert "__initTemplate" in free_output.read_text(encoding="utf-8")
    raw_output = templates_manager.prepare_animatable_html(
        "<html><script>window.__initTemplate = function () {};"
        "window.__renderFrame = function () {};</script></html>",
        tmp_path / "raw.html",
    )
    assert raw_output.is_file()
    assert calls == [free_output, raw_output]


def test_render_template_rejects_invalid_dimensions_and_duration() -> None:
    for kwargs in (
        {"width": 0},
        {"width": -1},
        {"height": 0},
        {"height": -5},
        {"duration_sec": float("nan")},
        {"duration_sec": float("inf")},
        {"duration_sec": 0.0},
        {"duration_sec": -1.0},
        {"duration_sec": "not-a-number"},
    ):
        with pytest.raises(ValueError, match="invalid_template_dimensions"):
            templates.render_template(
                "kpi_counter",
                {"value_to": 1},
                **kwargs,
            )
    rendered = templates.render_template(
        "kpi_counter",
        {"value_to": 1},
        width=640,
        height=360,
        duration_sec=2.0,
    )
    assert "window.__vfSetTime" in rendered
