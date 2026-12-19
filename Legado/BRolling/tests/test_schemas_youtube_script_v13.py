"""Testes da Fase 2 v0.13.0: schemas, estilos aleatórios, YouTube e roteiro."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast, get_args

import pytest

import broll_factory.render.templates_manager as templates_manager_module
from broll_factory.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    HtmlTemplateRecord,
    MediaType,
)
from broll_factory.extractors.video import DiscoveredVideo, search_youtube_urls
from broll_factory.pipeline.matcher import (
    ScriptAssetSuggestion,
    parse_script_or_srt,
    suggest_assets_for_script,
)
from broll_factory.pipeline.recipes import (
    IngestRecipe,
    expand_style_variants,
    randomize_card_style,
    randomize_site_config,
)
from broll_factory.render import (
    CARD_REGISTRY,
    ELEGANT_SITE_PRESETS,
    WALLPAPER_PRESETS,
    CardKind,
    CardStyleConfig,
    SiteRenderConfig,
    get_card_schema,
    inspect_any_template_schema,
    inspect_html_template_schema,
)
from broll_factory.search.embedder import SearchHit

Status = Literal["inbox", "approved", "rejected"]


def _repository(tmp_path: Path) -> AssetRepository:
    repo = AssetRepository(tmp_path / "v13.db")
    repo.init_schema()
    return repo


def _template_record(
    file_path: Path,
    *,
    sample_data: dict[str, object] | None = None,
) -> HtmlTemplateRecord:
    now = datetime.now(UTC)
    return HtmlTemplateRecord(
        id=1,
        slug="template-custom",
        name="Template Custom",
        description="Template de teste",
        file_path=file_path,
        sample_data=dict(sample_data or {}),
        default_duration_sec=6.0,
        tags=["tipo:template"],
        labels=[],
        created_at=now,
        updated_at=now,
    )


def _asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    media_type: MediaType = "video",
    title: str = "",
    description: str = "",
    tags: list[str] | None = None,
    labels: list[str] | None = None,
    status: Status = "approved",
    source_url: str | None = None,
) -> AssetRecord:
    media_path = tmp_path / "media" / f"{name}.bin"
    media_path.parent.mkdir(parents=True, exist_ok=True)
    payload = name.encode("utf-8")
    media_path.write_bytes(payload)
    record = repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(payload).hexdigest(),
            source_type="test",
            duration_sec=4.0,
            width=1280,
            height=720,
            media_type=media_type,
            title=title or name,
            description=description,
            source_url=source_url,
            status=status,
            tags=list(tags or []),
            labels=list(labels or []),
        )
    )
    return record


# -- schemas de cards e templates ------------------------------------------------


def test_get_card_schema_for_all_thirteen_cards() -> None:
    kinds = get_args(CardKind)
    assert len(kinds) == 13
    assert set(kinds) == set(CARD_REGISTRY)
    for kind in kinds:
        schema = get_card_schema(kind)
        assert schema["id"] == kind
        assert schema["category"] == "card"
        assert isinstance(schema["label"], str) and schema["label"]
        assert isinstance(schema["description"], str)
        assert isinstance(schema["default_tag"], str)
        assert schema["supports"] == {
            "wallpaper": True,
            "alpha": True,
            "ken_burns": True,
        }
        assert isinstance(schema["example"], dict)
        fields = cast(list[dict[str, object]], schema["fields"])
        assert fields
        for field in fields:
            assert set(field) == {
                "name",
                "type",
                "required",
                "default",
                "options",
            }
            assert isinstance(field["name"], str) and field["name"]
            assert field["type"] in {
                "string",
                "number",
                "boolean",
                "array",
                "object",
            }
            assert isinstance(field["required"], bool)

    stat_fields = {
        str(field["name"]): field
        for field in cast(list[dict[str, object]], get_card_schema("stat")["fields"])
    }
    assert stat_fields["value"]["required"] is True
    assert stat_fields["value"]["type"] == "number"
    assert stat_fields["value"]["default"] is None
    assert stat_fields["delta_direction"]["options"] == [
        "up",
        "down",
        "neutral",
    ]
    assert stat_fields["delta_direction"]["default"] == "up"
    assert stat_fields["style"]["type"] == "object"

    with pytest.raises(ValueError):
        get_card_schema(cast(CardKind, "nao_existe"))


def test_inspect_html_template_schema_and_unified_resolver(tmp_path: Path) -> None:
    html_path = tmp_path / "custom.html"
    html_path.write_text(
        (
            "<html><body>"
            '<span data-slot="preco"></span>'
            "<h2>{{ produto }}</h2>"
            '<div data-slot="descricao"></div>'
            "</body></html>"
        ),
        encoding="utf-8",
    )
    record = _template_record(html_path)
    schema = inspect_html_template_schema(record)
    assert schema["id"] == "template-custom"
    assert schema["slug"] == "template-custom"
    assert schema["category"] == "html_template"
    assert schema["supports"] == {
        "wallpaper": True,
        "alpha": True,
        "ken_burns": True,
    }
    fields = cast(list[dict[str, object]], schema["fields"])
    assert [field["name"] for field in fields] == [
        "preco",
        "produto",
        "descricao",
    ]
    assert all(field["required"] is False for field in fields)
    assert all(field["type"] == "string" for field in fields)
    lorem = cast(dict[str, object], schema["lorem_sample"])
    for name in ("preco", "produto", "descricao"):
        assert lorem[name] == "Lorem Ipsum"
        assert cast(dict[str, object], schema["example"])[name] == "Lorem Ipsum"

    with_sample = inspect_html_template_schema(
        _template_record(
            html_path,
            sample_data={"preco": "R$ 99", "extra": 3},
        )
    )
    sample_lorem = cast(dict[str, object], with_sample["lorem_sample"])
    assert sample_lorem["preco"] == "R$ 99"
    assert sample_lorem["extra"] == 3
    sample_fields = {
        str(field["name"]): field
        for field in cast(list[dict[str, object]], with_sample["fields"])
    }
    assert sample_fields["preco"]["default"] == "R$ 99"

    card_schema = inspect_any_template_schema("tweet")
    assert card_schema["id"] == "tweet"
    assert card_schema["category"] == "card"

    class _RepoStub:
        def get_html_template(self, slug: str) -> HtmlTemplateRecord | None:
            return record if slug == record.slug else None

    resolved = inspect_any_template_schema(
        "template-custom", repo=cast(Any, _RepoStub())
    )
    assert resolved["slug"] == "template-custom"
    assert resolved["category"] == "html_template"

    with pytest.raises(ValueError):
        inspect_any_template_schema("nao-existe")
    with pytest.raises(ValueError):
        inspect_any_template_schema("   ")


def test_template_preview_supports_ken_burns_and_preserves_style(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    html_path = tmp_path / "free.html"
    html_path.write_text(
        '<div><span data-slot="title"></span></div>',
        encoding="utf-8",
    )
    record = _template_record(html_path)
    captured: dict[str, Any] = {}

    def fake_preview(
        template_path: Path,
        data: dict[str, object],
        output_png: Path,
        **kwargs: object,
    ) -> Path:
        captured["template_path"] = template_path
        captured["data"] = data
        captured["kwargs"] = kwargs
        return output_png

    monkeypatch.setattr(
        templates_manager_module, "render_preview_png", fake_preview
    )
    style = CardStyleConfig(accent_color="#ff8800")
    templates_manager_module.preview_managed_template_lorem(
        record,
        tmp_path / "out.png",
        style=style,
        ken_burns=True,
    )
    payload = cast(dict[str, object], captured["data"])
    assert payload["ken_burns"] is True
    style_payload = cast(dict[str, object], payload["style"])
    assert style_payload["motion_effect"] == "ken_burns_subtle"


# -- estilos aleatórios e variantes ----------------------------------------------


def test_randomize_card_style_is_deterministic_and_valid() -> None:
    first = randomize_card_style(seed=42)
    second = randomize_card_style(seed=42)
    assert isinstance(first, CardStyleConfig)
    assert first == second
    assert first.accent_color.startswith("#")
    assert len(first.accent_color) == 7
    assert first.wallpaper is not None
    assert first.wallpaper.mode == "preset"
    assert first.wallpaper.preset in WALLPAPER_PRESETS
    variants = {randomize_card_style(seed=seed).model_dump_json() for seed in range(5)}
    assert len(variants) > 1


def test_randomize_site_config_deterministic_and_preserves_core() -> None:
    base = SiteRenderConfig(
        duration_sec=12.0,
        dedup_mode="per_page",
        viewport_mode="mobile",
        aspect_preset="portrait_9_16",
        scroll_mode="none",
    )
    first = randomize_site_config(base, seed=42)
    second = randomize_site_config(base, seed=42)
    assert isinstance(first, SiteRenderConfig)
    assert first == second
    assert first.duration_sec == 12.0
    assert first.dedup_mode == "per_page"
    assert first.viewport_mode == "mobile"
    assert first.aspect_preset == "portrait_9_16"
    assert first.scroll_mode == "none"
    assert first.camera_preset in ELEGANT_SITE_PRESETS
    assert first.window_distance in ("close", "medium")
    assert 1.04 <= first.zoom_end <= 1.10
    assert first.wallpaper is not None
    assert first.wallpaper.mode == "preset"
    assert first.wallpaper.preset in WALLPAPER_PRESETS
    assert randomize_site_config(base, seed=42) == first
    assert randomize_site_config(base, seed=43) != first
    default_based = randomize_site_config(seed=42)
    assert default_based.duration_sec == SiteRenderConfig().duration_sec


def test_expand_style_variants_accepts_recipes_and_card_styles() -> None:
    variants = expand_style_variants(
        ["site_elegant_3d", "site_distant_wallpaper"]
    )
    assert [variant.slug for variant in variants] == [
        "site_elegant_3d",
        "site_distant_wallpaper",
    ]
    single = expand_style_variants("tech_dark")
    assert len(single) == 1
    assert single[0].slug == "card_style_tech_dark"
    assert "card_style" in single[0].config
    custom = IngestRecipe(slug="custom", name="Custom", config={"fps": 30})
    assert expand_style_variants(custom)[0].slug == "custom"
    with pytest.raises(ValueError):
        expand_style_variants(["receita-inexistente"])


# -- YouTube discovery -----------------------------------------------------------


def test_search_youtube_urls_enriches_video_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entries = [
        {
            "id": "abc123",
            "title": "Primeiro",
            "duration": 300,
            "channel": "Canal",
        },
        {
            "title": "Sem id explícito",
            "webpage_url": "https://www.youtube.com/watch?v=xyz789",
            "duration": 240,
            "thumbnail": "https://img.example/thumb.jpg",
        },
        {
            "title": "URL curta",
            "url": "https://youtu.be/qqqq11",
            "duration": 180,
        },
    ]
    stdout = "\n".join(json.dumps(entry) for entry in entries)

    def fake_run(
        cmd: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=stdout, stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    results = search_youtube_urls("query", max_results=5)
    assert [video.video_id for video in results] == [
        "abc123",
        "xyz789",
        "qqqq11",
    ]
    assert results[0].thumbnail_url == (
        "https://i.ytimg.com/vi/abc123/hqdefault.jpg"
    )
    assert results[0].embed_url == (
        "https://www.youtube-nocookie.com/embed/abc123"
    )
    assert results[1].thumbnail_url == "https://img.example/thumb.jpg"
    assert results[1].embed_url == (
        "https://www.youtube-nocookie.com/embed/xyz789"
    )
    assert results[2].thumbnail_url == (
        "https://i.ytimg.com/vi/qqqq11/hqdefault.jpg"
    )
    assert results[2].embed_url == (
        "https://www.youtube-nocookie.com/embed/qqqq11"
    )

    empty = DiscoveredVideo(url="https://example.com/video")
    assert empty.video_id == ""
    assert empty.thumbnail_url == ""
    assert empty.embed_url == ""


# -- roteiro: parsing e sugestões -------------------------------------------------


def test_parse_script_or_srt_free_text_and_srt() -> None:
    cues = parse_script_or_srt(
        "<b>Primeira</b> cena\n\nSegunda cena\r\nTerceira cena",
        default_cue_sec=2.5,
    )
    assert [cue.index for cue in cues] == [1, 2, 3]
    assert [cue.text for cue in cues] == [
        "Primeira cena",
        "Segunda cena",
        "Terceira cena",
    ]
    assert cues[0].start_sec == pytest.approx(0.0)
    assert cues[0].end_sec == pytest.approx(2.5)
    assert cues[1].start_sec == pytest.approx(2.5)
    assert cues[2].end_sec == pytest.approx(7.5)

    srt = (
        "1\n"
        "00:00:01,000 --> 00:00:03,000\n"
        "Cena com gato\n\n"
        "2\n"
        "00:00:04,000 --> 00:00:06,000\n"
        "Outra cena\n"
    )
    srt_cues = parse_script_or_srt(srt)
    assert [cue.text for cue in srt_cues] == ["Cena com gato", "Outra cena"]
    assert srt_cues[0].start_sec == pytest.approx(1.0)
    assert srt_cues[1].end_sec == pytest.approx(6.0)

    for invalid in ("", "   \n\n"):
        with pytest.raises(ValueError):
            parse_script_or_srt(invalid)
    with pytest.raises(ValueError):
        parse_script_or_srt("texto", default_cue_sec=0.0)
    with pytest.raises(ValueError):
        parse_script_or_srt("1\n00:00:05,000 --> 00:00:01,000\ninvertido\n")


def test_suggest_assets_for_script_free_text_separates_classes(
    tmp_path: Path,
) -> None:
    repo = _repository(tmp_path)
    video = _asset(
        repo,
        tmp_path,
        "video-gato",
        media_type="video",
        title="gato fofo pulando",
        tags=["tema:gato"],
        source_url="https://example.com/video",
    )
    image = _asset(
        repo,
        tmp_path,
        "image-gato",
        media_type="image",
        title="gato fofo dormindo",
    )
    sfx = _asset(
        repo,
        tmp_path,
        "sfx-gato",
        media_type="sfx",
        title="gato fofo miado",
        tags=["sfx:miao"],
    )
    music = _asset(
        repo,
        tmp_path,
        "music-gato",
        media_type="music",
        title="gato fofo calmo",
        tags=["mood:calmo"],
    )
    inbox = _asset(
        repo,
        tmp_path,
        "inbox-gato",
        media_type="video",
        title="gato fofo rascunho",
        status="inbox",
    )
    approved_unrelated = _asset(
        repo,
        tmp_path,
        "video-other",
        media_type="video",
        title="paisagem montanha",
    )

    report = suggest_assets_for_script(
        "gato fofo\nzzz yyy", repo, max_per_class=3
    )
    assert report.total_cues == 2
    assert len(report.cues) == 2
    first = report.cues[0]
    assert first.cue_index == 1
    assert first.query == "gato fofo"
    assert first.start_sec == pytest.approx(0.0)
    assert first.end_sec == pytest.approx(6.0)
    assert [item.asset_id for item in first.videos] == [video.id]
    assert [item.asset_id for item in first.images] == [image.id]
    assert [item.asset_id for item in first.sfx] == [sfx.id]
    assert [item.asset_id for item in first.music] == [music.id]
    for collection, expected_type in (
        (first.videos, "video"),
        (first.images, "image"),
        (first.sfx, "sfx"),
        (first.music, "music"),
    ):
        assert collection
        for suggestion in collection:
            assert isinstance(suggestion, ScriptAssetSuggestion)
            assert suggestion.media_type == expected_type
            assert suggestion.score >= 0.15
            assert suggestion.reason
    assert first.videos[0].source_url == "https://example.com/video"
    assert all(item.asset_id != inbox.id for item in first.videos)
    assert all(item.asset_id != approved_unrelated.id for item in first.videos)
    second = report.cues[1]
    assert not second.videos
    assert not second.images
    assert not second.sfx
    assert not second.music


def test_suggest_assets_for_script_srt_max_per_class_labels_and_engine(
    tmp_path: Path,
) -> None:
    repo = _repository(tmp_path)
    repo.create_label("Gatos", slug="gatos")
    repo.create_label("Outros", slug="outros")
    labeled_videos = [
        _asset(
            repo,
            tmp_path,
            f"labeled-{index}",
            media_type="video",
            title=f"gato fofo cena {index}",
            labels=["gatos"],
        )
        for index in range(4)
    ]
    unlabeled_video = _asset(
        repo,
        tmp_path,
        "unlabeled",
        media_type="video",
        title="gato fofo sem label",
        labels=["outros"],
    )
    srt = (
        "1\n"
        "00:00:02,000 --> 00:00:04,000\n"
        "gato fofo\n\n"
        "2\n"
        "00:00:05,000 --> 00:00:08,000\n"
        "outra fala\n"
    )
    report = suggest_assets_for_script(
        srt,
        repo,
        max_per_class=2,
        min_score=0.15,
        labels=["gatos"],
    )
    assert report.total_cues == 2
    assert report.cues[0].start_sec == pytest.approx(2.0)
    assert report.cues[0].end_sec == pytest.approx(4.0)
    assert len(report.cues[0].videos) == 2
    allowed_ids = {video.id for video in labeled_videos}
    assert all(item.asset_id in allowed_ids for item in report.cues[0].videos)
    assert all(
        item.asset_id != unlabeled_video.id
        for item in report.cues[0].videos
    )
    assert suggest_assets_for_script(
        "gato fofo", repo, max_per_class=1, labels=["gatos"]
    ).cues[0].videos
    assert not suggest_assets_for_script(
        "gato fofo", repo, max_per_class=1, labels=["inexistente"]
    ).cues[0].videos

    class _FakeEngine:
        def __init__(self, asset_id: int) -> None:
            self.asset_id = asset_id

        def search(
            self, query: str, **kwargs: object
        ) -> list[SearchHit]:
            return [SearchHit(asset_id=self.asset_id, score=0.9)]

        def search_sfx(
            self, query: str, **kwargs: object
        ) -> list[SearchHit]:
            return []

        def search_music(
            self, query: str, **kwargs: object
        ) -> list[SearchHit]:
            return []

    chosen_id = int(labeled_videos[0].id)
    engine = cast(Any, _FakeEngine(chosen_id))
    semantic = suggest_assets_for_script(
        "consulta sem tokens em comum",
        repo,
        engine,
        max_per_class=1,
        min_score=0.2,
        labels=["gatos"],
    )
    assert semantic.cues[0].videos[0].asset_id == chosen_id
    assert semantic.cues[0].videos[0].score == pytest.approx(0.9)
    assert "semântica" in semantic.cues[0].videos[0].reason
    assert not suggest_assets_for_script(
        "outra consulta", repo, engine, labels=["inexistente"]
    ).cues[0].videos

    with pytest.raises(ValueError):
        suggest_assets_for_script("", repo)
    with pytest.raises(ValueError):
        suggest_assets_for_script("   ", repo)
    zero_limit = suggest_assets_for_script(
        "gato fofo", repo, max_per_class=0
    )
    assert zero_limit.total_cues == 1
    assert not zero_limit.cues[0].videos
    assert not zero_limit.cues[0].images
    with pytest.raises(ValueError):
        suggest_assets_for_script("texto", repo, max_per_class=-1)
    with pytest.raises(ValueError):
        suggest_assets_for_script("texto", repo, min_score=1.5)
