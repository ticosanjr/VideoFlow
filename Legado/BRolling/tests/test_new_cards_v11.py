"""Testes da Fase 4 v0.11.0: 4 novos cards, metadados de notícia e wallpapers."""

from __future__ import annotations

import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import pytest
from PIL import Image, ImageChops
from pydantic import ValidationError

import broll_factory.render.cards as cards_module
from broll_factory.extractors import (
    NewsMetadata,
    extract_news_metadata_from_url,
)
from broll_factory.media.ffmpeg import probe_media
from broll_factory.render.cards import (
    CARD_EXAMPLES,
    CARD_REGISTRY,
    ChapterTitleCardPayload,
    LowerThirdCardPayload,
    MetricGridCardPayload,
    MetricGridItem,
    NewsBriefCardPayload,
    get_card_catalog,
    preview_card_png,
    render_card,
)
from broll_factory.render.renderer import RenderOptions
from broll_factory.render.styles_config import EASING_CATALOG
from broll_factory.render.wallpapers import WALLPAPER_PRESETS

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

NEW_KINDS = ["news_brief", "lower_third", "chapter_title", "metric_grid"]
ALL_KINDS = list(CARD_REGISTRY)
SHORT_OPTIONS = RenderOptions(width=640, height=360, fps=8, duration_sec=0.3)


def _new_example(kind: str) -> dict[str, Any]:
    payload = dict(CARD_EXAMPLES[cast(Any, kind)])
    if kind == "lower_third":
        payload["alpha"] = False
    return payload


def _pixel_rgb(image: Image.Image, xy: tuple[int, int]) -> tuple[int, int, int]:
    pixel = image.getpixel(xy)
    assert isinstance(pixel, tuple)
    return (int(pixel[0]), int(pixel[1]), int(pixel[2]))


# -- catálogo, payloads e validação --------------------------------------------------


def test_catalog_has_thirteen_cards_and_new_metadata() -> None:
    catalog: dict[str, Any] = cast(dict[str, Any], get_card_catalog())
    kinds = [card["kind"] for card in catalog["cards"]]
    assert kinds == ALL_KINDS
    assert len(kinds) == 13
    assert kinds[-4:] == NEW_KINDS
    expected_tags = {
        "news_brief": "tipo:news",
        "lower_third": "tipo:lower-third",
        "chapter_title": "tipo:chapter",
        "metric_grid": "tipo:metrics",
    }
    for card in catalog["cards"]:
        assert card["label"]
        assert card["description"]
        assert card["default_tag"].startswith("tipo:")
        if card["kind"] in expected_tags:
            assert card["default_tag"] == expected_tags[card["kind"]]
    for info in CARD_REGISTRY.values():
        info.payload_model.model_validate(dict(info.example))

    easings = cast(list[dict[str, str]], catalog["easings"])
    assert len(easings) == 10
    assert {entry["id"] for entry in easings} == set(EASING_CATALOG)
    assert all(entry["label"] and entry["description"] for entry in easings)
    wallpapers = cast(list[dict[str, str]], catalog["wallpaper_presets"])
    assert len(wallpapers) == 10
    assert {entry["id"] for entry in wallpapers} == set(WALLPAPER_PRESETS)
    assert all(entry["label"] and entry["preview_css"] for entry in wallpapers)
    assert catalog["viewport_modes"] == ["desktop", "mobile", "tablet"]


def test_new_card_payload_defaults_and_validation() -> None:
    brief = NewsBriefCardPayload(source_name="Fonte", headline="Título")
    assert brief.alpha is False
    assert brief.key_points == []
    assert brief.summary == ""
    with pytest.raises(ValidationError):
        NewsBriefCardPayload(
            source_name="Fonte",
            headline="Título",
            key_points=[f"ponto {index}" for index in range(5)],
        )

    lower = LowerThirdCardPayload(title="Nome")
    assert lower.alpha is True
    assert lower.position == "bottom_left"
    assert lower.subtitle == ""
    with pytest.raises(ValidationError):
        LowerThirdCardPayload(title="Nome", position="top_right")  # type: ignore[arg-type]

    chapter = ChapterTitleCardPayload(title="Capítulo")
    assert chapter.chapter_number == "01"
    assert chapter.align == "center"
    assert chapter.alpha is False

    metric = MetricGridCardPayload(
        title="Métricas",
        items=[
            MetricGridItem(label="A", value="1"),
            MetricGridItem(label="B", value="2"),
        ],
    )
    assert metric.columns == 2
    assert metric.stagger_reveal is True
    assert metric.alpha is False
    with pytest.raises(ValidationError):
        MetricGridCardPayload(
            title="Métricas",
            items=[MetricGridItem(label="A", value="1")],
        )
    with pytest.raises(ValidationError):
        MetricGridCardPayload(
            title="Métricas",
            items=[
                MetricGridItem(label=f"Item {index}", value=str(index))
                for index in range(7)
            ],
        )
    with pytest.raises(ValidationError):
        MetricGridCardPayload(
            title="Métricas",
            items=[
                MetricGridItem(label="A", value="1"),
                MetricGridItem(label="B", value="2"),
            ],
            columns=4,  # type: ignore[arg-type]
        )


# -- renderização dos 4 novos cards --------------------------------------------------


@pytest.mark.parametrize("kind", NEW_KINDS)
@pytest.mark.parametrize(
    ("aspect", "expected_size"),
    [
        ("landscape_16_9", (1920, 1080)),
        ("portrait_9_16", (1080, 1920)),
    ],
)
def test_new_card_preview_png_aspects(
    tmp_path: Path, kind: str, aspect: str, expected_size: tuple[int, int]
) -> None:
    output = preview_card_png(
        cast(Any, kind),
        _new_example(kind),
        tmp_path / f"{kind}-{aspect}.png",
        aspect_preset=cast(Any, aspect),
    )
    assert output.is_file() and output.stat().st_size > 0
    with Image.open(output) as image:
        assert image.size == expected_size


@pytest.mark.parametrize("kind", NEW_KINDS)
def test_new_card_render_mp4_short(tmp_path: Path, kind: str) -> None:
    output = tmp_path / f"{kind}.mp4"
    info = render_card(
        cast(Any, kind),
        _new_example(kind),
        output,
        SHORT_OPTIONS,
    )
    assert output.is_file()
    assert (info.width, info.height) == (640, 360)
    assert info.duration_sec > 0


@pytest.mark.parametrize("kind", NEW_KINDS)
def test_new_card_render_mp4_portrait_short(tmp_path: Path, kind: str) -> None:
    output = tmp_path / f"{kind}-portrait.mp4"
    info = render_card(
        cast(Any, kind),
        _new_example(kind),
        output,
        RenderOptions(width=360, height=640, fps=8, duration_sec=0.25),
        aspect_preset="portrait_9_16",
    )
    assert output.is_file()
    assert (info.width, info.height) == (1080, 1920)


@pytest.mark.parametrize("kind", NEW_KINDS)
def test_new_card_alpha_preview_has_transparent_background(
    tmp_path: Path, kind: str
) -> None:
    payload = dict(CARD_EXAMPLES[cast(Any, kind)])
    output = preview_card_png(
        cast(Any, kind),
        payload,
        tmp_path / f"{kind}-alpha.png",
        alpha=True,
    )
    with Image.open(output) as image:
        rgba = image.convert("RGBA")
        hist = rgba.getchannel("A").histogram()
        assert hist[0] > 0
        assert sum(hist[1:]) > 0


def test_lower_third_default_alpha_preserves_transparency(tmp_path: Path) -> None:
    payload = dict(CARD_EXAMPLES["lower_third"])
    assert "alpha" not in payload
    output = preview_card_png("lower_third", payload, tmp_path / "lower-default.png")
    with Image.open(output) as image:
        rgba = image.convert("RGBA")
        hist = rgba.getchannel("A").histogram()
        assert hist[0] > 0
        pixel = rgba.getpixel((4, 4))
        assert isinstance(pixel, tuple)
        assert int(pixel[3]) == 0


def test_new_cards_wallpaper_gradient_preview(tmp_path: Path) -> None:
    payload = _new_example("news_brief")
    payload["style"] = {
        "wallpaper": {
            "mode": "gradient",
            "color_a": "#ff0000",
            "color_b": "#0000ff",
            "angle_deg": 90.0,
        }
    }
    output = preview_card_png(
        "news_brief",
        payload,
        tmp_path / "wallpaper-gradient.png",
    )
    with Image.open(output) as image:
        rgb = image.convert("RGB")
        left = _pixel_rgb(rgb, (4, 4))
        right = _pixel_rgb(rgb, (rgb.width - 5, 4))
        assert left[0] > 150 and left[2] < 120
        assert right[2] > 150 and right[0] < 120


def test_new_cards_custom_curves_and_intensity_change_frames(tmp_path: Path) -> None:
    payload = _new_example("chapter_title")
    base_style: dict[str, object] = {
        "entry_effect": "pop_back",
        "motion_effect": "zoom_in",
        "exit_effect": "none",
        "entry_easing": "linear",
        "motion_easing": "linear",
        "exit_easing": "linear",
        "motion_intensity": 0.0,
    }
    linear_payload = {**payload, "style": dict(base_style)}
    curved_payload = {
        **payload,
        "style": {
            **base_style,
            "entry_easing": "spring_soft",
            "motion_easing": "ease_in_out_quint",
            "motion_intensity": 1.8,
        },
    }
    linear_png = preview_card_png(
        "chapter_title",
        linear_payload,
        tmp_path / "linear.png",
        sample_t=0.1,
    )
    curved_png = preview_card_png(
        "chapter_title",
        curved_payload,
        tmp_path / "curved.png",
        sample_t=0.1,
    )
    with Image.open(linear_png) as linear, Image.open(curved_png) as curved:
        diff = ImageChops.difference(
            linear.convert("RGB"), curved.convert("RGB")
        )
        assert diff.getbbox() is not None


def test_render_card_resolves_image_wallpaper_and_forced_alpha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wallpapers_dir = tmp_path / "wallpapers"
    wallpapers_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), (20, 180, 90)).save(
        wallpapers_dir / "fundo.png", format="PNG"
    )
    captured: dict[str, Any] = {}

    def fake_render_html_template(
        template_path: Path,
        data: dict[str, object],
        output_path: Path,
        options: RenderOptions,
        cancel_event: object = None,
    ) -> str:
        _ = (template_path, cancel_event)
        captured["data"] = data
        captured["options"] = options
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_bytes(b"render")
        return "ok"

    monkeypatch.setattr(
        cards_module, "render_html_template", fake_render_html_template
    )
    image_payload: dict[str, Any] = _new_example("metric_grid")
    image_payload["style"] = {
        "wallpaper": {"mode": "image", "image_name": "fundo.png"}
    }
    result = render_card(
        "metric_grid",
        image_payload,
        tmp_path / "image-render.mp4",
        SHORT_OPTIONS,
        wallpapers_dir=wallpapers_dir,
    )
    assert result == "ok"
    data = cast(dict[str, Any], captured["data"])
    style = cast(dict[str, Any], data["style"])
    wallpaper = cast(dict[str, Any], style["wallpaper"])
    assert str(wallpaper["image_data_uri"]).startswith("data:image/png;base64,")

    transparent_payload: dict[str, Any] = _new_example("chapter_title")
    transparent_payload["style"] = {"wallpaper": {"mode": "transparent"}}
    render_card(
        "chapter_title",
        transparent_payload,
        tmp_path / "transparent.webm",
        SHORT_OPTIONS,
        wallpapers_dir=wallpapers_dir,
    )
    transparent_data = cast(dict[str, Any], captured["data"])
    transparent_options = cast(RenderOptions, captured["options"])
    assert transparent_data["alpha"] is True
    assert transparent_options.alpha is True

    missing_payload: dict[str, Any] = _new_example("news_brief")
    missing_payload["style"] = {
        "wallpaper": {"mode": "image", "image_name": "nao-existe.png"}
    }
    with pytest.raises(FileNotFoundError):
        render_card(
            "news_brief",
            missing_payload,
            tmp_path / "missing.mp4",
            SHORT_OPTIONS,
            wallpapers_dir=wallpapers_dir,
        )
    with pytest.raises(FileNotFoundError):
        preview_card_png(
            "news_brief",
            missing_payload,
            tmp_path / "missing.png",
            wallpapers_dir=wallpapers_dir,
        )


def test_preview_transparent_wallpaper_forces_alpha_and_image_resolves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wallpapers_dir = tmp_path / "wallpapers"
    wallpapers_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), (20, 180, 90)).save(
        wallpapers_dir / "fundo.png", format="PNG"
    )
    captured: dict[str, Any] = {}

    def fake_render_preview_png(
        template_path: Path,
        payload: dict[str, object],
        output_png: Path,
        **kwargs: object,
    ) -> Path:
        _ = template_path
        captured["payload"] = payload
        captured["kwargs"] = kwargs
        Path(output_png).parent.mkdir(parents=True, exist_ok=True)
        Path(output_png).write_bytes(b"preview")
        return Path(output_png)

    monkeypatch.setattr(
        cards_module, "render_preview_png", fake_render_preview_png
    )
    payload = _new_example("news_brief")
    payload["style"] = {
        "wallpaper": {"mode": "image", "image_name": "fundo.png"}
    }
    preview_card_png(
        "news_brief",
        payload,
        tmp_path / "image-preview.png",
        wallpapers_dir=wallpapers_dir,
    )
    captured_payload = cast(dict[str, Any], captured["payload"])
    style = cast(dict[str, Any], captured_payload["style"])
    wallpaper = cast(dict[str, Any], style["wallpaper"])
    assert str(wallpaper["image_data_uri"]).startswith("data:image/png;base64,")

    transparent_payload = _new_example("news_brief")
    transparent_payload["style"] = {"wallpaper": {"mode": "transparent"}}
    preview_card_png(
        "news_brief",
        transparent_payload,
        tmp_path / "transparent-preview.png",
        alpha=False,
    )
    assert cast(dict[str, Any], captured["kwargs"])["alpha"] is True
    assert cast(dict[str, Any], captured["payload"])["alpha"] is True


def test_render_card_transparent_wallpaper_real_alpha_encode(
    tmp_path: Path,
) -> None:
    payload = _new_example("chapter_title")
    payload["style"] = {"wallpaper": {"mode": "transparent"}}
    output = tmp_path / "alpha.webm"
    info = render_card(
        "chapter_title",
        payload,
        output,
        RenderOptions(
            width=320,
            height=180,
            fps=8,
            duration_sec=0.25,
            alpha=False,
            alpha_format="webm",
        ),
    )
    assert output.is_file()
    assert info.has_alpha is True
    probed = probe_media(output)
    assert probed.has_alpha is True


def test_new_templates_offline_safe_and_use_common_helpers() -> None:
    for kind in ALL_KINDS:
        info = CARD_REGISTRY[cast(Any, kind)]
        text = (TEMPLATES_DIR / info.template_name).read_text(encoding="utf-8")
        assert "innerHTML" not in text
        assert 'src="http' not in text
        assert 'href="http' not in text
        assert "@import" not in text
        assert "cdn" not in text.casefold()
        assert "_common.js" in text
        assert "Common.applyCardStyle" in text
        assert "Common.applyWallpaper" in text
        assert "Common.applyCardMotionV2" in text


# -- extração de metadados de notícia ------------------------------------------------


class _NewsHandler(BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, str, bytes]] = {}

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        status, content_type, body = type(self).routes.get(
            path, (404, "text/plain; charset=utf-8", b"not found")
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@contextmanager
def _serve_news(
    routes: dict[str, tuple[int, str, bytes]]
) -> Iterator[str]:
    _NewsHandler.routes = routes
    server = ThreadingHTTPServer(("127.0.0.1", 0), _NewsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _html_route(html: str) -> tuple[int, str, bytes]:
    return (200, "text/html; charset=utf-8", html.encode("utf-8"))


def test_extract_news_metadata_from_url_og_and_jsonld() -> None:
    og_html = """
    <!DOCTYPE html><html><head>
    <title>Título Fallback</title>
    <meta property="og:title" content="Manchete OG">
    <meta property="og:site_name" content="Portal OG">
    <meta property="og:description" content="Resumo objetivo. Segundo ponto curto.">
    <meta property="og:image" content="/img/capa.jpg">
    <meta property="article:published_time" content="2026-01-15T10:00:00Z">
    <meta property="article:section" content="Ciência">
    <script type="application/ld+json">
    {"@type":"NewsArticle","headline":"Manchete JSON-LD",
     "datePublished":"2025-01-01","publisher":{"name":"Portal JSON"}}
    </script>
    </head><body>Corpo completo que não deve ser copiado.</body></html>
    """
    jsonld_html = """
    <html><head><title>Fallback</title>
    <script type="application/ld+json">
    {"@type":"NewsArticle","headline":"Manchete LD",
     "datePublished":"2026-02-02T08:00:00Z",
     "description":"Resumo LD.",
     "publisher":{"name":"Portal LD"},
     "articleSection":"Economia",
     "image":{"url":"https://cdn.example.com/foto.png"}}
    </script></head><body></body></html>
    """
    malformed_html = """
    <html><head><title>Título Simples &amp; Limpo</title>
    <script type="application/ld+json">{ isso não é json </script>
    </head><body></body></html>
    """
    long_headline = "M" * 260 + "FIM_MANCHETE_PROIBIDA"
    long_summary = (
        "Primeira frase curta. Segunda frase curta. "
        + "detalhe " * 80
        + "FIM_RESUMO_PROIBIDO"
    )
    long_html = (
        "<html><head>"
        f'<meta property="og:title" content="{long_headline}">'
        f'<meta property="og:description" content="{long_summary}">'
        "</head><body></body></html>"
    )
    with _serve_news(
        {
            "/og": _html_route(og_html),
            "/ld": _html_route(jsonld_html),
            "/malformed": _html_route(malformed_html),
            "/long": _html_route(long_html),
        }
    ) as base_url:
        og = extract_news_metadata_from_url(f"{base_url}/og")
        assert isinstance(og, NewsMetadata)
        assert og.url == f"{base_url}/og"
        assert og.domain == "127.0.0.1"
        assert og.source_name == "Portal OG"
        assert og.headline == "Manchete OG"
        assert og.summary == "Resumo objetivo. Segundo ponto curto."
        assert og.published_at == "2026-01-15T10:00:00Z"
        assert og.category == "Ciência"
        assert og.image_url == f"{base_url}/img/capa.jpg"
        assert og.key_points == ["Resumo objetivo.", "Segundo ponto curto."]

        ld = extract_news_metadata_from_url(f"{base_url}/ld")
        assert ld.headline == "Manchete LD"
        assert ld.source_name == "Portal LD"
        assert ld.summary == "Resumo LD."
        assert ld.published_at == "2026-02-02T08:00:00Z"
        assert ld.category == "Economia"
        assert ld.image_url == "https://cdn.example.com/foto.png"

        malformed = extract_news_metadata_from_url(f"{base_url}/malformed")
        assert malformed.headline == "Título Simples & Limpo"
        assert malformed.source_name == "127.0.0.1"
        assert malformed.summary == ""
        assert malformed.image_url is None
        assert malformed.key_points == []

        long_meta = extract_news_metadata_from_url(f"{base_url}/long")
        assert len(long_meta.headline) <= 180
        assert len(long_meta.summary) <= 260
        assert "FIM_MANCHETE_PROIBIDA" not in long_meta.headline
        assert "FIM_RESUMO_PROIBIDO" not in long_meta.summary
        assert len(long_meta.key_points) <= 2


def test_extract_news_metadata_limits_html_read_to_2mb() -> None:
    html_prefix = (
        "<html><head><title>Notícia Grande</title>"
        "<meta property=\"og:description\" content=\"Resumo\">"
        "</head><body>"
    )
    late_meta = '<meta property="og:title" content="TARDIO">'
    body = (
        html_prefix.encode("utf-8")
        + b"x" * (2 * 1024 * 1024 + 500)
        + late_meta.encode("utf-8")
        + b"</body></html>"
    )
    with _serve_news({"/big": (200, "text/html; charset=utf-8", body)}) as base_url:
        meta = extract_news_metadata_from_url(f"{base_url}/big")
    assert meta.headline == "Notícia Grande"
    assert meta.headline != "TARDIO"
    assert meta.summary == "Resumo"


def test_extract_news_metadata_rejects_invalid_url() -> None:
    for invalid in ("ftp://example.com/news", "file:///tmp/a.html", "", "exemplo"):
        with pytest.raises(ValueError):
            extract_news_metadata_from_url(invalid)
