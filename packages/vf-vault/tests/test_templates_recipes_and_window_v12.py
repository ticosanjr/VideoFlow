"""Testes da Fase 3 v0.12.0: janela/zoom de sites, templates gerenciados e receitas."""

from __future__ import annotations

import base64
import hashlib
import io
import shutil
import threading
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast, get_args

import numpy as np
import pytest
from PIL import Image, ImageChops
from pydantic import ValidationError

import vf_vault.pipeline.jobs as jobs_module
import vf_vault.render.templates_manager as templates_manager_module
from vf_vault.config import Settings
from vf_vault.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    HtmlTemplateRecord,
    RecipeRecord,
)
from vf_vault.extractors.news_meta import NewsMetadata
from vf_vault.media.ffmpeg import probe_media
from vf_vault.pipeline import (
    BUILTIN_RECIPES,
    IngestRecipe,
    list_all_recipes,
    resolve_recipe,
    suggest_recipe_for_url,
)
from vf_vault.pipeline.ingest import IngestPipeline, group_urls_for_ingest
from vf_vault.pipeline.jobs import JobManager, JobRecord
from vf_vault.pipeline.recipes import apply_recipe_to_ingest_kwargs
from vf_vault.render import (
    LOREM_IPSUM_SAMPLE,
    WindowDistance,
    prepare_animatable_html,
    preview_managed_template_lorem,
    render_managed_template,
)
from vf_vault.render.renderer import (
    RenderOptions,
    Site3DPayload,
    SiteRenderConfig,
    render_preview_png,
)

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
_EXPECTED_RECIPE_SLUGS: tuple[str, ...] = (
    "site_elegant_3d",
    "site_close_clean",
    "site_distant_wallpaper",
    "site_static_anchor",
    "site_mobile_vertical",
    "site_alpha_transparent",
    "site_news_card",
    "social_full_media",
    "video_smart_slice",
    "image_only",
    "image_to_broll",
)
_SHORT_OPTIONS = RenderOptions(
    width=320,
    height=180,
    fps=8,
    duration_sec=0.3,
    encoder="libx264",
)


# -- helpers -------------------------------------------------------------------------


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _data_uri(image: Image.Image) -> str:
    return "data:image/png;base64," + base64.b64encode(
        _png_bytes(image)
    ).decode("ascii")


def _site_payload(
    screenshot: Image.Image,
    **overrides: object,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "screenshot_data_uri": _data_uri(screenshot),
        "title": "Exemplo",
        "url_label": "example.com",
        "scroll_start_pct": 0.0,
        "scroll_end_pct": 0.0,
        "scroll_mode": "none",
        "tilt_x_deg": 0.0,
        "tilt_y_deg": 0.0,
        "camera_preset": "static",
        "alpha": False,
        "window_fit": "fill",
        "window_distance": "close",
        "window_scale": None,
        "page_zoom": 1.08,
        "animated": False,
        "enable_3d": True,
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
    payload.update(overrides)
    return payload


def _green_bbox(output_png: Path) -> tuple[int, int, int, int]:
    with Image.open(output_png) as image:
        array = np.asarray(image.convert("RGB"), dtype=np.int16)
    mask = (
        (array[:, :, 1] > 150)
        & (array[:, :, 0] < 100)
        & (array[:, :, 2] < 100)
    )
    ys, xs = np.where(mask)
    assert len(xs) > 0, "nenhum pixel verde encontrado"
    x_values = xs.tolist()
    y_values = ys.tolist()
    return (
        min(x_values),
        min(y_values),
        max(x_values),
        max(y_values),
    )


def _count_white_pixels(output_png: Path) -> int:
    with Image.open(output_png) as image:
        array = np.asarray(image.convert("RGB"), dtype=np.int16)
    mask = (array[:, :, 0] > 220) & (array[:, :, 1] > 220) & (array[:, :, 2] > 220)
    return int(mask.sum())


def _template_record(
    file_path: Path,
    *,
    sample_data: Mapping[str, object] | None = None,
) -> HtmlTemplateRecord:
    now = datetime.now(UTC)
    return HtmlTemplateRecord(
        id=1,
        slug="template-teste",
        name="Template Teste",
        description="template de teste",
        file_path=file_path,
        sample_data=dict(sample_data or {}),
        default_duration_sec=5.0,
        tags=[],
        labels=[],
        created_at=now,
        updated_at=now,
    )


def _wait_job(manager: JobManager, job_id: str, timeout: float = 15.0) -> JobRecord:
    deadline = time.time() + timeout
    while time.time() < deadline:
        snapshot = manager.get_job(job_id)
        if snapshot is not None and snapshot.status in (
            "completed",
            "failed",
            "cancelled",
        ):
            return snapshot
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} não finalizou")


# -- site_3d: page_zoom / window_distance / window_scale -----------------------------


def test_window_fields_validation_and_exports(tmp_path: Path) -> None:
    assert get_args(WindowDistance) == ("close", "medium", "far")
    config = SiteRenderConfig()
    assert config.page_zoom == pytest.approx(1.08)
    assert config.window_distance == "close"
    assert config.window_scale is None
    payload = Site3DPayload(screenshot_path=tmp_path / "shot.png")
    assert payload.page_zoom == pytest.approx(1.08)
    assert payload.window_distance == "close"
    assert payload.window_scale is None

    for bad_zoom in (0.84, 1.61):
        with pytest.raises(ValidationError):
            SiteRenderConfig(page_zoom=bad_zoom)
        with pytest.raises(ValidationError):
            Site3DPayload(screenshot_path=tmp_path / "shot.png", page_zoom=bad_zoom)
    for bad_scale in (0.54, 1.16):
        with pytest.raises(ValidationError):
            SiteRenderConfig(window_scale=bad_scale)
        with pytest.raises(ValidationError):
            Site3DPayload(
                screenshot_path=tmp_path / "shot.png", window_scale=bad_scale
            )
    invalid_distance = cast(
        Literal["close", "medium", "far"], cast(Any, "gigante")
    )
    with pytest.raises(ValidationError):
        SiteRenderConfig(window_distance=invalid_distance)


def test_site3d_window_distance_close_vs_far_changes_window_size(
    tmp_path: Path,
) -> None:
    screenshot = Image.new("RGB", (640, 360), (0, 220, 0))
    close_png = tmp_path / "close.png"
    far_png = tmp_path / "far.png"
    render_preview_png(
        _SITE_TEMPLATE,
        _site_payload(screenshot, window_distance="close"),
        close_png,
        width=320,
        height=180,
        sample_t=0.5,
    )
    render_preview_png(
        _SITE_TEMPLATE,
        _site_payload(screenshot, window_distance="far"),
        far_png,
        width=320,
        height=180,
        sample_t=0.5,
    )
    close_bbox = _green_bbox(close_png)
    far_bbox = _green_bbox(far_png)
    close_width = close_bbox[2] - close_bbox[0] + 1
    far_width = far_bbox[2] - far_bbox[0] + 1
    assert close_width > far_width * 1.15
    assert close_width > 280
    assert far_width < 265
    with Image.open(close_png) as close_image, Image.open(far_png) as far_image:
        diff = ImageChops.difference(
            close_image.convert("RGB"), far_image.convert("RGB")
        )
        assert diff.getbbox() is not None


def test_site3d_page_zoom_crops_side_margins(tmp_path: Path) -> None:
    screenshot = Image.new("RGB", (640, 352), (255, 255, 255))
    for x in range(160, 480):
        for y in range(352):
            screenshot.putpixel((x, y), (20, 80, 180))
    base_png = tmp_path / "zoom-100.png"
    zoom_png = tmp_path / "zoom-120.png"
    render_preview_png(
        _SITE_TEMPLATE,
        _site_payload(screenshot, page_zoom=1.0),
        base_png,
        width=320,
        height=180,
        sample_t=0.5,
    )
    render_preview_png(
        _SITE_TEMPLATE,
        _site_payload(screenshot, page_zoom=1.2),
        zoom_png,
        width=320,
        height=180,
        sample_t=0.5,
    )
    base_white = _count_white_pixels(base_png)
    zoom_white = _count_white_pixels(zoom_png)
    assert base_white > 0
    assert zoom_white < base_white * 0.85
    with Image.open(base_png) as base_image, Image.open(zoom_png) as zoom_image:
        diff = ImageChops.difference(
            base_image.convert("RGB"), zoom_image.convert("RGB")
        )
        assert diff.getbbox() is not None


# -- templates HTML gerenciados ------------------------------------------------------


def test_lorem_sample_and_prepare_animatable_html(tmp_path: Path) -> None:
    assert "Lorem Ipsum" in str(LOREM_IPSUM_SAMPLE["title"])
    assert "lorem ipsum" in str(LOREM_IPSUM_SAMPLE["headline"]).lower()
    assert "lorem ipsum" in str(LOREM_IPSUM_SAMPLE["text"]).lower()
    for key in (
        "title",
        "subtitle",
        "headline",
        "text",
        "quote",
        "author",
        "source_name",
        "label",
        "value",
        "items",
        "code",
        "style",
    ):
        assert key in LOREM_IPSUM_SAMPLE

    raw = (
        "<style>.box{padding:24px}</style>"
        "<div class='box'><h1 data-slot='title'>Placeholder</h1>"
        "<p>{{text}}</p></div>"
    )
    prepared = prepare_animatable_html(raw, tmp_path / "raw-prepared.html")
    raw_text = prepared.read_text(encoding="utf-8")
    assert "window.__initTemplate" in raw_text
    assert "window.__renderFrame" in raw_text
    assert "Common.applyCardMotionV2" in raw_text
    assert "textContent" in raw_text
    assert "_common.js" in raw_text
    assert "http://" not in raw_text
    assert "https://" not in raw_text
    assert "data-broll-raw-style" in raw_text

    complete = (
        "<!DOCTYPE html><html><body><div id='custom-complete'>ok</div>"
        '<script src="templates/_common.js"></script>'
        "<script>window.__initTemplate=async function(){return true;};"
        "window.__renderFrame=function(){return true;};</script></body></html>"
    )
    complete_prepared = prepare_animatable_html(
        complete, tmp_path / "complete-prepared.html"
    )
    complete_text = complete_prepared.read_text(encoding="utf-8")
    assert complete_text.startswith("<!DOCTYPE html>")
    assert "custom-complete" in complete_text
    assert 'src="templates/_common.js"' not in complete_text
    assert "file://" in complete_text
    assert "_common.js" in complete_text
    assert "data-broll-raw-style" not in complete_text


def test_preview_managed_template_uses_lorem_and_sample_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_path = tmp_path / "raw.html"
    raw_path.write_text("<div data-slot='title'></div>", encoding="utf-8")
    record = _template_record(raw_path)
    calls: list[dict[str, object]] = []

    def fake_preview(
        template_path: Path,
        payload: dict[str, object],
        output_png: Path,
        width: int = 1920,
        height: int = 1080,
        sample_t: float = 0.5,
        alpha: bool = False,
    ) -> Path:
        calls.append(
            {
                "template_text": template_path.read_text(encoding="utf-8"),
                "payload": dict(payload),
                "width": width,
                "height": height,
                "sample_t": sample_t,
                "alpha": alpha,
            }
        )
        return Path(output_png)

    monkeypatch.setattr(
        templates_manager_module, "render_preview_png", fake_preview
    )
    preview_managed_template_lorem(record, tmp_path / "preview.png")
    first_payload = cast(Mapping[str, object], calls[0]["payload"])
    assert first_payload["title"] == LOREM_IPSUM_SAMPLE["title"]
    assert "lorem ipsum" in str(first_payload["headline"]).lower()
    assert calls[0]["width"] == 1920
    assert calls[0]["height"] == 1080
    assert calls[0]["sample_t"] == pytest.approx(0.5)
    assert calls[0]["alpha"] is False
    template_text = str(calls[0]["template_text"])
    assert "window.__initTemplate" in template_text

    preview_managed_template_lorem(
        record,
        tmp_path / "custom.png",
        sample_data={"title": "Título Custom"},
        sample_t=0.25,
    )
    custom_payload = cast(Mapping[str, object], calls[1]["payload"])
    assert custom_payload["title"] == "Título Custom"
    assert calls[1]["sample_t"] == pytest.approx(0.25)

    record_with_sample = _template_record(
        raw_path, sample_data={"title": "Do Registro"}
    )
    preview_managed_template_lorem(record_with_sample, tmp_path / "record.png")
    record_payload = cast(Mapping[str, object], calls[2]["payload"])
    assert record_payload["title"] == "Do Registro"

    preview_managed_template_lorem(
        record,
        tmp_path / "alpha.png",
        style={"wallpaper": {"mode": "transparent"}},
    )
    assert calls[3]["alpha"] is True


def test_managed_raw_html_preview_and_animated_video(tmp_path: Path) -> None:
    raw_path = tmp_path / "raw-card.html"
    raw_path.write_text(
        "<style>"
        ".box{background:#102030;color:#f5f5f5;padding:48px;font-size:42px;"
        "border-radius:24px}"
        "h1{margin-bottom:16px}"
        "</style>"
        "<div class='box'><h1 data-slot='title'>Placeholder</h1>"
        "<p>{{text}}</p></div>",
        encoding="utf-8",
    )
    record = _template_record(raw_path)
    preview = preview_managed_template_lorem(
        record, tmp_path / "preview.png", sample_t=0.5
    )
    assert preview.exists() and preview.stat().st_size > 1000
    with Image.open(preview) as image:
        assert image.size == (1920, 1080)
        array = np.asarray(image.convert("RGB"))
        assert int(np.unique(array.reshape(-1, 3), axis=0).shape[0]) > 5

    video = tmp_path / "raw-card.mp4"
    info = render_managed_template(record, video, options=_SHORT_OPTIONS)
    assert video.exists() and video.stat().st_size > 0
    assert info.width == 320 and info.height == 180
    probed = probe_media(video)
    assert probed.width == 320 and probed.height == 180
    assert probed.duration_sec > 0


def test_managed_complete_template_render(tmp_path: Path) -> None:
    complete_path = tmp_path / "complete-card.html"
    complete_path.write_text(
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<style>body{margin:0;background:#123456;color:#fff;"
        "display:grid;place-items:center;height:100vh;font-size:48px}</style>"
        "</head><body><div id='title'></div>"
        '<script src="_common.js"></script>'
        "<script>"
        "window.__initTemplate = async function(state) {"
        "document.getElementById('title').textContent = state.title || '';"
        "return true;};"
        "window.__renderFrame = function(frame, total) {"
        "var t = Math.min(1, frame / Math.max(1, total - 1));"
        "document.getElementById('title').style.opacity = String(0.25 + 0.75 * t);"
        "return true;};"
        "</script></body></html>",
        encoding="utf-8",
    )
    record = _template_record(complete_path)
    output = tmp_path / "complete.mp4"
    info = render_managed_template(record, output, options=_SHORT_OPTIONS)
    assert output.exists() and output.stat().st_size > 0
    assert info.width == 320 and info.height == 180


# -- receitas ------------------------------------------------------------------------


def test_builtin_recipes_catalog_lookup_and_custom() -> None:
    assert len(BUILTIN_RECIPES) == 11
    assert tuple(BUILTIN_RECIPES) == _EXPECTED_RECIPE_SLUGS
    for slug in _EXPECTED_RECIPE_SLUGS:
        recipe = resolve_recipe(slug)
        assert isinstance(recipe, IngestRecipe)
        assert recipe.slug == slug
        assert recipe.name
        applied = apply_recipe_to_ingest_kwargs(
            slug, {}, SiteRenderConfig()
        )
        assert isinstance(applied, dict)

    now = datetime.now(UTC)
    custom = RecipeRecord(
        slug="meu-site-custom",
        name="Meu Site Custom",
        description="custom",
        target_kind="website",
        config={"window_distance": "far", "page_zoom": 1.2},
        created_at=now,
        updated_at=now,
    )
    listed = list_all_recipes([custom])
    assert [recipe.slug for recipe in listed] == [
        *_EXPECTED_RECIPE_SLUGS,
        "meu-site-custom",
    ]
    resolved_custom = resolve_recipe("meu-site-custom", [custom])
    assert resolved_custom.config["page_zoom"] == 1.2
    with pytest.raises(ValueError, match="receita desconhecida"):
        resolve_recipe("receita-inexistente")
    with pytest.raises(ValueError, match="receita desconhecida"):
        resolve_recipe("receita-inexistente", [custom])


def test_suggest_recipe_for_url_and_group_items() -> None:
    expected = {
        "https://example.com/artigo": "site_elegant_3d",
        "https://www.youtube.com/watch?v=abc": "video_smart_slice",
        "https://x.com/user/status/123": "social_full_media",
        "https://example.com/foto.jpg": "image_to_broll",
    }
    for url, slug in expected.items():
        assert suggest_recipe_for_url(url) == slug
    plan = group_urls_for_ingest(list(expected))
    suggested = {
        item.raw_url: item.suggested_recipe
        for bucket in plan.groups
        for item in bucket.items
    }
    assert suggested == expected


def test_apply_recipe_to_ingest_kwargs_merges_site_and_ingest() -> None:
    close = apply_recipe_to_ingest_kwargs(
        "site_close_clean", {"alpha": True}, SiteRenderConfig()
    )
    close_site = cast(SiteRenderConfig, close["site_config"])
    assert close_site.page_zoom == pytest.approx(1.12)
    assert close_site.show_chrome is False
    assert close_site.window_distance == "close"
    assert close["alpha"] is False

    base_site = SiteRenderConfig(dedup_mode="per_page", duration_sec=3.0)
    static = apply_recipe_to_ingest_kwargs(
        "site_static_anchor", {}, base_site
    )
    static_site = cast(SiteRenderConfig, static["site_config"])
    assert static_site.dedup_mode == "per_page"
    assert static_site.duration_sec == pytest.approx(5.0)
    assert static_site.camera_preset == "static"
    assert static_site.scroll_mode == "none"
    assert static_site.animated is False
    assert static_site.enable_scroll is False

    distant = apply_recipe_to_ingest_kwargs(
        "site_distant_wallpaper", {}, SiteRenderConfig()
    )
    distant_site = cast(SiteRenderConfig, distant["site_config"])
    assert distant_site.window_distance == "far"
    assert distant_site.wallpaper is not None
    assert distant_site.wallpaper.mode == "preset"
    assert distant_site.wallpaper.preset == "studio_dark"

    mobile = apply_recipe_to_ingest_kwargs(
        "site_mobile_vertical", {}, SiteRenderConfig()
    )
    mobile_site = cast(SiteRenderConfig, mobile["site_config"])
    assert mobile_site.viewport_mode == "mobile"
    assert mobile_site.aspect_preset == "portrait_9_16"

    alpha = apply_recipe_to_ingest_kwargs(
        "site_alpha_transparent", {}, SiteRenderConfig()
    )
    alpha_site = cast(SiteRenderConfig, alpha["site_config"])
    assert alpha["alpha"] is True
    assert alpha_site.wallpaper is not None
    assert alpha_site.wallpaper.mode == "transparent"

    social = apply_recipe_to_ingest_kwargs("social_full_media", {}, None)
    assert social["extract_media"] is True
    assert social["extract_primary_image"] is True
    assert social["extract_embedded_videos"] is True
    assert social["max_embedded_videos"] == 3
    assert "site_config" not in social

    image_only = apply_recipe_to_ingest_kwargs(
        "image_only", {"generate_broll": True}, None
    )
    assert image_only["generate_broll"] is False
    image_broll = apply_recipe_to_ingest_kwargs(
        "image_to_broll", {"generate_broll": False}, None
    )
    assert image_broll["generate_broll"] is True


# -- JobManager com receitas por link ------------------------------------------------


class _RecipeFakePipeline:
    """Pipeline mínimo com repo real para testar receitas por link no JobManager."""

    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.ingest_calls: list[tuple[str, dict[str, object]]] = []
        self.register_calls: list[dict[str, object]] = []
        self._counter = 0
        self._lock = threading.Lock()

    def _new_record(
        self,
        *,
        source_url: str,
        source_type: str,
        title: str,
        tags: Sequence[str],
        temp_file: Path | None = None,
    ) -> AssetRecord:
        media_dir = Path(
            self.settings.media_dir or (self.settings.data_dir / "media")
        )
        media_dir.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._counter += 1
            index = self._counter
        destination = media_dir / f"recipe-fake-{index}.mp4"
        if temp_file is not None and temp_file.exists():
            destination.write_bytes(temp_file.read_bytes())
        else:
            destination.write_bytes(f"fake-{index}-{source_url}".encode())
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        return self.repo.create_asset(
            AssetCreate(
                file_path=destination,
                sha256=digest,
                source_url=source_url,
                source_type=source_type,
                duration_sec=1.0,
                width=320,
                height=180,
                title=title,
                media_type="video",
                tags=list(tags),
                labels=[],
            )
        )

    def ingest_url(self, url: str, **kwargs: object) -> list[AssetRecord]:
        self.ingest_calls.append((url, dict(kwargs)))
        return [
            self._new_record(
                source_url=url,
                source_type="website",
                title=f"site {url}",
                tags=["tipo:site3d"],
            )
        ]

    def _register_file(
        self,
        *,
        temp_file: Path,
        source_url: str | None,
        source_type: str,
        title: str,
        tags: Sequence[str],
        **kwargs: object,
    ) -> AssetRecord:
        self.register_calls.append(
            {
                "temp_file": temp_file,
                "source_url": source_url,
                "source_type": source_type,
                "title": title,
                "tags": list(tags),
                "kwargs": dict(kwargs),
            }
        )
        return self._new_record(
            source_url=source_url or "",
            source_type=source_type,
            title=title,
            tags=tags,
            temp_file=temp_file,
        )


def test_job_manager_processes_two_links_with_different_recipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    fake = _RecipeFakePipeline(settings, repo)
    news_url = "https://news.example.com/materia-especial"
    static_url = "https://docs.example.com/guia#:~:text=resumo"
    metadata = NewsMetadata(
        url=news_url,
        domain="news.example.com",
        source_name="News Example",
        headline="Manchete Lorem Ipsum",
        summary="Resumo da notícia",
        published_at="2026-12-16",
        category="Tech",
        image_url=None,
        key_points=["Ponto 1"],
    )

    def fake_extract(url: str) -> NewsMetadata:
        assert url == news_url
        return metadata

    rendered_cards: list[dict[str, object]] = []

    def fake_render_card(
        kind: str,
        payload: Mapping[str, object],
        output_path: Path,
        options: RenderOptions | None = None,
        *,
        aspect_preset: str = "landscape_16_9",
        wallpapers_dir: Path | None = None,
        **kwargs: object,
    ) -> object:
        rendered_cards.append(
            {
                "kind": kind,
                "payload": dict(payload),
                "options": options,
                "aspect_preset": aspect_preset,
                "wallpapers_dir": wallpapers_dir,
                "kwargs": dict(kwargs),
            }
        )
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_bytes(b"fake-news-card-mp4")
        return None

    monkeypatch.setattr(
        jobs_module, "extract_news_metadata_from_url", fake_extract
    )
    monkeypatch.setattr(jobs_module, "render_card", fake_render_card)
    manager = JobManager(cast(IngestPipeline, fake), max_workers=1)
    try:
        submitted = manager.submit_ingest_urls(
            [news_url, static_url],
            default_recipe="site_static_anchor",
            url_recipes={news_url: "site_news_card"},
        )
        final = _wait_job(manager, submitted.job_id)
        assert final.status == "completed"
        assert final.errors == []
        assert len(final.created_ids) == 2

        assert len(rendered_cards) == 1
        card = rendered_cards[0]
        assert card["kind"] == "news_brief"
        card_payload = cast(Mapping[str, object], card["payload"])
        assert card_payload["headline"] == metadata.headline
        assert card_payload["source_domain"] == metadata.domain
        assert card_payload["summary"] == metadata.summary
        assert card["aspect_preset"] == "landscape_16_9"

        assert len(fake.register_calls) == 1
        registered = fake.register_calls[0]
        assert registered["source_url"] == news_url
        assert registered["source_type"] == "news_brief"
        assert registered["title"] == metadata.headline
        registered_tags = cast(list[str], registered["tags"])
        assert "tipo:news" in registered_tags
        assert "uso:fullscreen" in registered_tags
        assert "tipo:footage" in registered_tags
        assert "orient:landscape" in registered_tags

        assert len(fake.ingest_calls) == 1
        called_url, static_kwargs = fake.ingest_calls[0]
        assert called_url == static_url
        static_site = static_kwargs.get("site_config")
        assert isinstance(static_site, SiteRenderConfig)
        assert static_site.camera_preset == "static"
        assert static_site.scroll_mode == "none"
        assert static_site.animated is False
        assert static_site.enable_scroll is False
        assert static_site.duration_sec == pytest.approx(5.0)
        assert static_site.window_distance == "close"
        assert static_site.page_zoom == pytest.approx(1.08)

        assets = repo.list_assets(limit=10)
        assert {asset.source_url for asset in assets} == {news_url, static_url}
    finally:
        manager.shutdown(wait=True)


def test_job_manager_unknown_recipe_fails_fast_before_enqueue(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    fake = _RecipeFakePipeline(settings, repo)
    url = "https://example.com/artigo"
    manager = JobManager(cast(IngestPipeline, fake), max_workers=1)
    try:
        with pytest.raises(ValueError, match="receita desconhecida"):
            manager.submit_ingest_urls([url], default_recipe="nao-existe")
        with pytest.raises(ValueError, match="receita desconhecida"):
            manager.submit_ingest_urls(
                [url], url_recipes={url: "nao-existe-tambem"}
            )
        assert fake.ingest_calls == []
        assert manager.list_jobs() == []
        assert repo.list_assets(limit=10) == []
    finally:
        manager.shutdown(wait=True)
