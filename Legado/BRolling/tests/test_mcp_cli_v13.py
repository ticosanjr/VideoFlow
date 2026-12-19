"""Testes da Fase 7 v0.13.0: MCP v0.13, CLI nova e introspecção."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import shutil
from pathlib import Path
from typing import Literal, cast

import pytest
from conftest import FakeEmbedder
from PIL import Image

import broll_factory.cli as cli_module
import broll_factory.mcp_server as mcp_server_module
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    MediaType,
)
from broll_factory.mcp_server import (
    call_guarded,
    configure_mcp,
    copy_tags_between_assets,
    create_label,
    extract_images_from_video,
    ingest_urls,
    inspect_template_schema,
    list_available_templates,
    list_labels,
    mcp,
    render_html_template_broll,
    search_broll,
    search_images,
    search_music,
    search_sfx,
    suggest_assets_for_script,
)
from broll_factory.media.ffmpeg import (
    MediaInfo,
    encode_png_stream,
    probe_media,
)
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.pipeline.recipes import (
    randomize_site_config,
)
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.render.cards import CARD_REGISTRY
from broll_factory.render.renderer import SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

Status = Literal["inbox", "approved", "rejected"]


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _configure_real(
    tmp_path: Path,
) -> tuple[
    Settings,
    AssetRepository,
    SemanticSearchEngine,
    IngestPipeline,
    FakeEmbedder,
]:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.init_schema()
    embedder = FakeEmbedder()
    engine = SemanticSearchEngine(repo, embedder)
    pipeline = IngestPipeline(settings, repo, embedder)
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=pipeline,
        embedder=embedder,
        sfx_pipeline=SfxIngestPipeline(settings, repo, embedder),
        music_pipeline=MusicIngestPipeline(settings, repo, embedder),
    )
    return settings, repo, engine, pipeline, embedder


def _png_bytes(
    color: tuple[int, int, int] = (255, 0, 0),
    size: tuple[int, int] = (160, 90),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _write_tiny_video(
    path: Path,
    *,
    color: tuple[int, int, int] = (30, 120, 210),
    frames: int = 6,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = _png_bytes(color, (160, 90))
    encode_png_stream(iter([frame] * frames), path, fps=4)
    return path


def _make_asset(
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
    color: tuple[int, int, int] = (255, 0, 0),
) -> AssetRecord:
    base = tmp_path / "assets"
    base.mkdir(parents=True, exist_ok=True)
    if media_type == "image":
        media_path = base / f"{name}.png"
        media_path.write_bytes(_png_bytes(color))
        thumb_path: Path | None = media_path
    else:
        suffix = ".wav" if media_type in ("sfx", "music") else ".mp4"
        media_path = base / f"{name}{suffix}"
        media_path.write_bytes(f"asset-{name}".encode())
        thumb_path = None
        if media_type == "video":
            thumb_path = base / f"{name}-thumb.png"
            thumb_path.write_bytes(_png_bytes(color))
    payload = f"asset-{name}".encode()
    return repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(payload).hexdigest(),
            thumb_path=thumb_path,
            source_url=source_url,
            source_type="test",
            duration_sec=3.0 if media_type == "video" else 1.5,
            width=640,
            height=360,
            media_type=media_type,
            status=status,
            title=title or name,
            description=description,
            labels=list(labels or []),
            tags=list(tags or []),
        )
    )


class _StyleBatchPipeline:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.calls.append({"urls": list(urls), **kwargs})
        return BatchIngestReport()


class _LegacyBatchPipeline:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def ingest_urls_batch(
        self,
        urls: list[str],
        extra_tags: list[str] | None = None,
        alpha: bool = False,
        site_config: SiteRenderConfig | None = None,
        slice_long_videos: bool = False,
        clips_per_video: int = 5,
        labels: list[str] | None = None,
        recipe: str | None = None,
    ) -> BatchIngestReport:
        _ = (extra_tags, alpha, site_config, slice_long_videos, clips_per_video, labels)
        self.calls.append({"urls": list(urls), "recipe": recipe})
        return BatchIngestReport()


class _PerUrlStylePipeline:
    def __init__(self) -> None:
        self.url_calls: list[dict[str, object]] = []
        self.batch_calls: list[dict[str, object]] = []

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.url_calls.append({"url": url, **kwargs})
        return []

    def ingest_urls_batch(
        self,
        urls: list[str],
        extra_tags: list[str] | None = None,
        alpha: bool = False,
        site_config: SiteRenderConfig | None = None,
        slice_long_videos: bool = False,
        clips_per_video: int = 5,
        labels: list[str] | None = None,
        recipe: str | None = None,
    ) -> BatchIngestReport:
        _ = (extra_tags, alpha, site_config, slice_long_videos, clips_per_video, labels)
        self.batch_calls.append({"urls": list(urls), "recipe": recipe})
        return BatchIngestReport()


class _CLICapturingPipeline:
    last: _CLICapturingPipeline | None = None

    def __init__(
        self,
        settings: Settings,
        repo: AssetRepository,
        embedder: object = None,
    ) -> None:
        _ = (settings, repo, embedder)
        self.calls: list[dict[str, object]] = []
        _CLICapturingPipeline.last = self

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.calls.append({"urls": list(urls), **kwargs})
        return BatchIngestReport()


class _CLIFallbackPipeline:
    last: _CLIFallbackPipeline | None = None

    def __init__(
        self,
        settings: Settings,
        repo: AssetRepository,
        embedder: object = None,
    ) -> None:
        _ = (settings, repo, embedder)
        self.url_calls: list[dict[str, object]] = []
        _CLIFallbackPipeline.last = self

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.url_calls.append({"url": url, **kwargs})
        return []

    def ingest_urls_batch(
        self,
        urls: list[str],
        extra_tags: list[str] | None = None,
        alpha: bool = False,
        include_ken_burns: bool = False,
        fit_mode: str = "auto",
        site_config: SiteRenderConfig | None = None,
        slice_long_videos: bool = False,
        clips_per_video: int = 5,
        look_effect: str = "none",
        transition_effect: str = "none",
        labels: list[str] | None = None,
        recipe: str | None = None,
    ) -> BatchIngestReport:
        _ = (
            extra_tags,
            alpha,
            include_ken_burns,
            fit_mode,
            site_config,
            slice_long_videos,
            clips_per_video,
            look_effect,
            transition_effect,
            labels,
            recipe,
        )
        return BatchIngestReport()


# -- isolamento de busca e sublabels -------------------------------------------


def test_mcp_search_strict_media_type_isolation_and_sublabel_filters(
    tmp_path: Path,
) -> None:
    _settings_obj, repo, engine, _pipeline, _embedder = _configure_real(tmp_path)
    repo.create_label("Canal", slug="canal")
    repo.create_label("IA", slug="ia", parent_slug="canal")
    repo.create_label("Sub", slug="sub", parent_slug="ia")
    repo.create_label("Outro", slug="outro")

    video_root = _make_asset(
        repo, tmp_path, "video-root", title="red root", labels=["canal"]
    )
    video_child = _make_asset(
        repo, tmp_path, "video-child", title="red child", labels=["sub"]
    )
    video_inbox = _make_asset(
        repo,
        tmp_path,
        "video-inbox",
        title="red inbox",
        labels=["canal"],
        status="inbox",
    )
    whoosh_video = _make_asset(
        repo,
        tmp_path,
        "whoosh-video",
        title="whoosh video",
        labels=["canal"],
    )
    image_root = _make_asset(
        repo,
        tmp_path,
        "image-root",
        media_type="image",
        title="red image root",
        labels=["canal"],
    )
    image_child = _make_asset(
        repo,
        tmp_path,
        "image-child",
        media_type="image",
        title="red image child",
        labels=["ia"],
    )
    sfx_root = _make_asset(
        repo,
        tmp_path,
        "sfx-root",
        media_type="sfx",
        title="whoosh root",
        labels=["canal"],
    )
    sfx_child = _make_asset(
        repo,
        tmp_path,
        "sfx-child",
        media_type="sfx",
        title="whoosh child",
        labels=["sub"],
    )
    music_root = _make_asset(
        repo,
        tmp_path,
        "music-root",
        media_type="music",
        title="tech root calm",
        labels=["canal"],
    )
    music_child = _make_asset(
        repo,
        tmp_path,
        "music-child",
        media_type="music",
        title="tech child calm",
        labels=["ia"],
    )
    for record in (
        video_root,
        video_child,
        video_inbox,
        image_root,
        image_child,
    ):
        engine.index_asset(int(record.id))

    video_hits = search_broll("red", min_score=0.0)
    assert {int(str(hit["id"])) for hit in video_hits} == {
        int(video_root.id),
        int(video_child.id),
    }
    assert all(hit["media_type"] == "video" for hit in video_hits)
    assert all(hit["status"] == "approved" for hit in video_hits)
    assert int(video_inbox.id) not in {
        int(str(hit["id"])) for hit in video_hits
    }
    assert int(whoosh_video.id) not in {
        int(str(hit["id"])) for hit in video_hits
    }
    recursive_videos = search_broll(
        "red", min_score=0.0, labels=["canal"], include_sublabels=True
    )
    assert {int(str(hit["id"])) for hit in recursive_videos} == {
        int(video_root.id),
        int(video_child.id),
    }
    exact_videos = search_broll(
        "red", min_score=0.0, labels=["canal"], include_sublabels=False
    )
    assert [int(str(hit["id"])) for hit in exact_videos] == [
        int(video_root.id)
    ]
    assert search_broll("red", min_score=0.0, labels=["outro"]) == []

    image_hits = search_images("red")
    assert {int(str(hit["id"])) for hit in image_hits} == {
        int(image_root.id),
        int(image_child.id),
    }
    assert all(hit["media_type"] == "image" for hit in image_hits)
    assert all(hit["status"] == "approved" for hit in image_hits)
    recursive_images = search_images("red", labels=["canal"])
    assert {int(str(hit["id"])) for hit in recursive_images} == {
        int(image_root.id),
        int(image_child.id),
    }
    exact_images = search_images(
        "red", labels=["canal"], include_sublabels=False
    )
    assert [int(str(hit["id"])) for hit in exact_images] == [
        int(image_root.id)
    ]

    sfx_hits = search_sfx("whoosh")
    assert {int(str(hit["id"])) for hit in sfx_hits} == {
        int(sfx_root.id),
        int(sfx_child.id),
    }
    assert all(hit["media_type"] == "sfx" for hit in sfx_hits)
    assert all(hit["status"] == "approved" for hit in sfx_hits)
    assert int(whoosh_video.id) not in {
        int(str(hit["id"])) for hit in sfx_hits
    }
    recursive_sfx = search_sfx(
        "whoosh", labels=["canal"], include_sublabels=True
    )
    assert {int(str(hit["id"])) for hit in recursive_sfx} == {
        int(sfx_root.id),
        int(sfx_child.id),
    }
    assert [
        int(str(hit["id"]))
        for hit in search_sfx(
            "whoosh", labels=["canal"], include_sublabels=False
        )
    ] == [int(sfx_root.id)]
    assert search_sfx("whoosh", limit=0) == []

    music_hits = search_music("tech")
    assert {int(str(hit["id"])) for hit in music_hits} == {
        int(music_root.id),
        int(music_child.id),
    }
    assert all(hit["media_type"] == "music" for hit in music_hits)
    assert all(hit["status"] == "approved" for hit in music_hits)
    assert {
        int(str(hit["id"]))
        for hit in search_music("tech", labels=["canal"])
    } == {int(music_root.id), int(music_child.id)}
    assert [
        int(str(hit["id"]))
        for hit in search_music(
            "tech", labels=["canal"], include_sublabels=False
        )
    ] == [int(music_root.id)]
    assert search_music("tech", labels=["outro"]) == []


# -- introspecção de templates e registro MCP --------------------------------


def test_mcp_template_introspection_registration_and_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings_obj, repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    repo.create_label("Canal", slug="canal")
    custom = repo.create_html_template(
        "Card V13",
        slug="template-v13",
        description="template de teste",
        default_duration_sec=4.0,
        tags=["tipo:template"],
        html_content=(
            "<div><h1>{{titulo}}</h1>"
            '<span data-slot="subtitulo"></span></div>'
        ),
    )

    catalog = list_available_templates()
    assert set(catalog) == {"cards", "html_templates"}
    cards = cast(list[dict[str, object]], catalog["cards"])
    assert {str(card["kind"]) for card in cards} == set(CARD_REGISTRY)
    for card in cards:
        assert isinstance(card["description"], str)
        assert isinstance(card["fields"], list) and card["fields"]
        assert isinstance(card["supports"], dict)
    html_templates = cast(
        list[dict[str, object]], catalog["html_templates"]
    )
    by_slug = {str(item["slug"]): item for item in html_templates}
    assert "site_3d" in by_slug
    assert "template-v13" in by_slug
    custom_entry = by_slug["template-v13"]
    assert custom_entry["description"] == "template de teste"
    assert set(cast(list[str], custom_entry["fields"])) == {
        "titulo",
        "subtitulo",
    }

    card_schema = inspect_template_schema("stat")
    assert card_schema["category"] == "card"
    assert card_schema["supports"] == {
        "wallpaper": True,
        "alpha": True,
        "ken_burns": True,
    }
    card_field_names = {
        str(field["name"])
        for field in cast(list[dict[str, object]], card_schema["fields"])
    }
    assert {"label", "value", "delta_direction"} <= card_field_names

    html_schema = inspect_template_schema(custom.slug)
    assert html_schema["category"] == "html_template"
    assert html_schema["slug"] == "template-v13"
    html_field_names = [
        str(field["name"])
        for field in cast(list[dict[str, object]], html_schema["fields"])
    ]
    assert html_field_names == ["titulo", "subtitulo"]
    lorem = cast(dict[str, object], html_schema["lorem_sample"])
    assert lorem["titulo"] == "Lorem Ipsum"
    assert lorem["subtitulo"] == "Lorem Ipsum"
    assert html_schema["supports"] == {
        "wallpaper": True,
        "alpha": True,
        "ken_burns": True,
    }

    missing = call_guarded(inspect_template_schema, "nao-existe")
    assert missing["ok"] is False
    assert missing["error_code"] == "not_found"
    assert missing["fix_hint"]
    blank = call_guarded(inspect_template_schema, "   ")
    assert blank["ok"] is False
    assert blank["error_code"] == "not_found"
    with pytest.raises(LookupError):
        inspect_template_schema("nao-existe")

    names = {tool.name for tool in asyncio.run(mcp.list_tools())}
    assert {
        "search_broll",
        "search_images",
        "search_sfx",
        "search_music",
        "list_available_templates",
        "inspect_template_schema",
        "extract_images_from_video",
        "create_label",
        "copy_tags_between_assets",
        "suggest_assets_for_script",
    } <= names

    payload = cast(dict[str, object], html_schema["example"])

    def fake_render(
        template_record: object,
        output_video: Path,
        **kwargs: object,
    ) -> MediaInfo:
        _ = (template_record, kwargs)
        tiny = _write_tiny_video(output_video)
        info = probe_media(tiny)
        return info

    monkeypatch.setattr(
        mcp_server_module, "render_managed_template", fake_render
    )
    rendered = render_html_template_broll(
        custom.slug,
        payload=payload,
        duration_sec=0.5,
        labels=["canal"],
        auto_approve=True,
    )
    assert rendered["media_type"] == "video"
    assert rendered["status"] == "approved"
    assert rendered["labels"] == ["canal"]
    assert Path(str(rendered["file_path"])).exists()
    rendered_tags = cast(list[str], rendered["tags"])
    assert "tipo:template" in rendered_tags


# -- extração vídeo → imagens e auto-tagging --------------------------------


def test_mcp_extract_images_from_video_and_existing_tag_reuse(
    tmp_path: Path,
) -> None:
    _settings_obj, repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    repo.create_label("Canal", slug="canal")
    repo.create_label("IA", slug="ia", parent_slug="canal")
    _make_asset(
        repo,
        tmp_path,
        "seed-openai-image",
        media_type="image",
        title="OpenAI seed",
        tags=["ent:openai"],
        status="approved",
    )
    video_path = _write_tiny_video(
        tmp_path / "videos" / "openai-clip.mp4"
    )
    video_bytes = video_path.read_bytes()
    video = repo.create_asset(
        AssetCreate(
            file_path=video_path,
            sha256=hashlib.sha256(video_bytes).hexdigest(),
            source_url="https://example.com/video-openai",
            source_type="footage",
            duration_sec=1.5,
            width=160,
            height=90,
            media_type="video",
            status="approved",
            title="OpenAI clipe",
        ),
        tags=["tema:video"],
    )

    extracted = extract_images_from_video(
        int(video.id),
        count=2,
        extra_tags=["tema:frame"],
        labels=["canal"],
        auto_approve=True,
    )
    assert len(extracted) == 2
    for index, frame in enumerate(extracted, start=1):
        assert frame["media_type"] == "image"
        assert frame["status"] == "approved"
        assert frame["parent_asset_id"] == video.id
        assert frame["source_url"] == "https://example.com/video-openai"
        assert frame["labels"] == ["canal"]
        assert f"(frame {index})" in str(frame["title"])
        tags = cast(list[str], frame["tags"])
        assert "tema:frame" in tags
        assert "tipo:image" in tags
        assert "ent:openai" in tags
        assert Path(str(frame["file_path"])).exists()

    original = repo.get_asset(int(video.id))
    assert original is not None
    assert original.media_type == "video"
    assert Path(original.file_path).exists()
    assert Path(original.file_path).read_bytes() == video_bytes

    sfx_asset = _make_asset(
        repo, tmp_path, "not-video", media_type="sfx", title="sfx"
    )
    missing = call_guarded(extract_images_from_video, 999999)
    assert missing["ok"] is False
    assert missing["error_code"] == "asset_not_found"
    wrong_type = call_guarded(extract_images_from_video, int(sfx_asset.id))
    assert wrong_type["ok"] is False
    assert wrong_type["error_code"] == "invalid_media_type"
    bad_count = call_guarded(
        extract_images_from_video, int(video.id), count=0
    )
    assert bad_count["ok"] is False
    assert bad_count["error_code"] == "validation_error"


# -- labels hierárquicas e propagação de tags -------------------------------


def test_mcp_create_label_sublabels_and_copy_tags(tmp_path: Path) -> None:
    _settings_obj, repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    root = create_label(
        "Canal", color="#22aa88", description="canal"
    )
    assert root["slug"] == "canal"
    assert root["parent_slug"] is None
    assert root["full_path"] == "canal"
    assert root["color"] == "#22aa88"
    assert root["description"] == "canal"

    child = create_label("IA", parent_slug="canal")
    assert child["slug"] == "ia"
    assert child["parent_slug"] == "canal"
    assert child["full_path"] == "canal/ia"
    grandchild = create_label("Sub", parent_slug="ia")
    assert grandchild["full_path"] == "canal/ia/sub"

    duplicate = call_guarded(create_label, "Canal")
    assert duplicate["ok"] is False
    assert duplicate["error_code"] == "validation_error"
    orphan = call_guarded(
        create_label, "Órfã", parent_slug="nao-existe"
    )
    assert orphan["ok"] is False
    assert orphan["error_code"] == "validation_error"
    with pytest.raises(ValueError):
        create_label("Canal")

    listed = list_labels()
    assert {str(item["slug"]) for item in listed} == {
        "canal",
        "ia",
        "sub",
    }

    source = _make_asset(
        repo,
        tmp_path,
        "source-tags",
        title="Origem",
        description="desc origem",
        tags=["ent:openai", "tema:ia"],
        labels=["ia"],
        source_url="https://example.com/origem",
    )
    target = _make_asset(
        repo,
        tmp_path,
        "target-tags",
        media_type="image",
        title="Alvo",
        description="desc alvo",
        tags=["tema:base"],
        labels=["canal"],
        source_url="https://example.com/alvo",
    )

    merged = copy_tags_between_assets(
        int(source.id), [int(target.id)]
    )
    assert merged["mode"] == "merge"
    updated = cast(list[dict[str, object]], merged["updated"])
    assert len(updated) == 1
    merged_item = updated[0]
    assert int(str(merged_item["id"])) == int(target.id)
    assert set(cast(list[str], merged_item["tags"])) == {
        "tema:base",
        "ent:openai",
        "tema:ia",
    }
    assert merged_item["labels"] == ["canal"]
    assert merged_item["title"] == "Alvo"
    assert merged_item["description"] == "desc alvo"
    assert merged_item["source_url"] == "https://example.com/alvo"

    replaced = copy_tags_between_assets(
        int(source.id),
        [int(target.id)],
        mode="replace",
        include_labels=True,
    )
    replaced_item = cast(list[dict[str, object]], replaced["updated"])[0]
    assert set(cast(list[str], replaced_item["tags"])) == {
        "ent:openai",
        "tema:ia",
    }
    assert replaced_item["labels"] == ["ia"]
    assert replaced_item["title"] == "Alvo"
    assert replaced_item["description"] == "desc alvo"

    missing_source = call_guarded(
        copy_tags_between_assets, 999999, [int(target.id)]
    )
    assert missing_source["ok"] is False
    assert missing_source["error_code"] == "asset_not_found"
    missing_target = call_guarded(
        copy_tags_between_assets, int(source.id), [999999]
    )
    assert missing_target["ok"] is False
    assert missing_target["error_code"] == "asset_not_found"
    empty_targets = call_guarded(
        copy_tags_between_assets, int(source.id), []
    )
    assert empty_targets["ok"] is False
    assert empty_targets["error_code"] == "validation_error"
    bad_mode = call_guarded(
        copy_tags_between_assets,
        int(source.id),
        [int(target.id)],
        mode=cast(Literal["merge"], "invalido"),
    )
    assert bad_mode["ok"] is False
    assert bad_mode["error_code"] == "validation_error"


# -- roteiro ------------------------------------------------------------------


def test_mcp_suggest_assets_for_script_classes_labels_and_errors(
    tmp_path: Path,
) -> None:
    _settings_obj, repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    repo.create_label("Gatos", slug="gatos")
    repo.create_label("Fofos", slug="fofos", parent_slug="gatos")
    repo.create_label("Outro", slug="outro")

    video = _make_asset(
        repo,
        tmp_path,
        "script-video",
        title="gato fofo pulando",
        labels=["fofos"],
    )
    image = _make_asset(
        repo,
        tmp_path,
        "script-image",
        media_type="image",
        title="gato fofo foto",
        labels=["fofos"],
    )
    sfx = _make_asset(
        repo,
        tmp_path,
        "script-sfx",
        media_type="sfx",
        title="gato fofo miado",
        tags=["sfx:miao"],
        labels=["fofos"],
    )
    music = _make_asset(
        repo,
        tmp_path,
        "script-music",
        media_type="music",
        title="gato fofo calmo",
        tags=["mood:calmo"],
        labels=["fofos"],
    )
    inbox = _make_asset(
        repo,
        tmp_path,
        "script-inbox",
        title="gato fofo rascunho",
        labels=["fofos"],
        status="inbox",
    )
    unrelated = _make_asset(
        repo,
        tmp_path,
        "script-unrelated",
        title="paisagem montanha",
        labels=["outro"],
    )

    report = suggest_assets_for_script(
        "gato fofo\nzzz yyy", max_per_class=2, min_score=0.15
    )
    assert report["total_cues"] == 2
    cues = cast(list[dict[str, object]], report["cues"])
    assert len(cues) == 2
    first = cues[0]
    assert first["cue_index"] == 1
    assert first["query"] == "gato fofo"
    videos = cast(list[dict[str, object]], first["videos"])
    images = cast(list[dict[str, object]], first["images"])
    sfx_items = cast(list[dict[str, object]], first["sfx"])
    music_items = cast(list[dict[str, object]], first["music"])
    assert [int(str(item["asset_id"])) for item in videos] == [int(video.id)]
    assert [int(str(item["asset_id"])) for item in images] == [
        int(image.id)
    ]
    assert [int(str(item["asset_id"])) for item in sfx_items] == [
        int(sfx.id)
    ]
    assert [int(str(item["asset_id"])) for item in music_items] == [
        int(music.id)
    ]
    assert all(item["media_type"] == "video" for item in videos)
    assert all(item["media_type"] == "image" for item in images)
    assert all(item["media_type"] == "sfx" for item in sfx_items)
    assert all(item["media_type"] == "music" for item in music_items)
    all_ids = {
        int(str(item["asset_id"]))
        for group in (videos, images, sfx_items, music_items)
        for item in group
    }
    assert int(inbox.id) not in all_ids
    assert int(unrelated.id) not in all_ids
    second = cues[1]
    for key in ("videos", "images", "sfx", "music"):
        assert cast(list[dict[str, object]], second[key]) == []

    recursive = suggest_assets_for_script(
        "gato fofo",
        max_per_class=1,
        min_score=0.15,
        labels=["gatos"],
    )
    recursive_cue = cast(list[dict[str, object]], recursive["cues"])[0]
    recursive_videos = cast(
        list[dict[str, object]], recursive_cue["videos"]
    )
    assert [int(str(item["asset_id"])) for item in recursive_videos] == [
        int(video.id)
    ]
    excluded = suggest_assets_for_script(
        "gato fofo",
        max_per_class=1,
        labels=["outro"],
    )
    excluded_cue = cast(list[dict[str, object]], excluded["cues"])[0]
    assert cast(list[dict[str, object]], excluded_cue["videos"]) == []

    empty = call_guarded(suggest_assets_for_script, "   ")
    assert empty["ok"] is False
    assert empty["error_code"] == "validation_error"
    negative = call_guarded(
        suggest_assets_for_script, "gato fofo", max_per_class=-1
    )
    assert negative["ok"] is False
    assert negative["error_code"] == "validation_error"
    invalid_score = call_guarded(
        suggest_assets_for_script, "gato fofo", min_score=2.0
    )
    assert invalid_score["ok"] is False
    assert invalid_score["error_code"] == "validation_error"


# -- ingest_urls style_variants / randomize_styles --------------------------


def test_mcp_ingest_urls_style_variants_and_randomize_fallback(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.init_schema()
    embedder = FakeEmbedder()
    engine = SemanticSearchEngine(repo, embedder)
    repo.create_label("Canal", slug="canal")

    style_pipeline = _StyleBatchPipeline()
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, style_pipeline),
        embedder=embedder,
    )
    result = ingest_urls(
        ["https://example.com/a"],
        style_variants=[
            "site_elegant_3d",
            "site_distant_wallpaper",
            "site_elegant_3d",
        ],
        randomize_styles=True,
        labels=["canal"],
    )
    assert result["created"] == []
    assert result["errors"] == []
    assert len(style_pipeline.calls) == 1
    call = style_pipeline.calls[0]
    assert call["style_variants"] == [
        "site_elegant_3d",
        "site_distant_wallpaper",
    ]
    assert call["randomize_styles"] is True
    assert call["labels"] == ["canal"]

    invalid = call_guarded(
        ingest_urls,
        ["https://example.com/a"],
        style_variants=["receita-inexistente"],
    )
    assert invalid["ok"] is False
    assert invalid["error_code"] == "validation_error"
    with pytest.raises(ValueError):
        ingest_urls(
            ["https://example.com/a"],
            style_variants=["receita-inexistente"],
        )

    legacy_pipeline = _LegacyBatchPipeline()
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, legacy_pipeline),
        embedder=embedder,
    )
    legacy_result = ingest_urls(
        ["https://example.com/a"],
        style_variants=["site_elegant_3d", "site_distant_wallpaper"],
    )
    assert legacy_result["errors"] == []
    assert [call["recipe"] for call in legacy_pipeline.calls] == [
        "site_elegant_3d",
        "site_distant_wallpaper",
    ]

    per_url_pipeline = _PerUrlStylePipeline()
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, per_url_pipeline),
        embedder=embedder,
    )
    randomized = ingest_urls(
        ["https://example.com/a", "https://example.com/b"],
        randomize_styles=True,
    )
    assert randomized["errors"] == []
    assert len(per_url_pipeline.url_calls) == 2
    for url_call in per_url_pipeline.url_calls:
        url = str(url_call["url"])
        seed = int.from_bytes(
            hashlib.sha256(url.encode("utf-8")).digest()[:8], "big"
        )
        expected = randomize_site_config(SiteRenderConfig(), seed=seed)
        assert url_call["site_config"] == expected

    per_url_pipeline.url_calls.clear()
    combined = ingest_urls(
        ["https://example.com/a", "https://example.com/b"],
        style_variants=["site_elegant_3d"],
        randomize_styles=True,
    )
    assert combined["errors"] == []
    assert len(per_url_pipeline.url_calls) == 2
    for url_call in per_url_pipeline.url_calls:
        url = str(url_call["url"])
        seed_text = f"{url}|site_elegant_3d|0"
        seed = int.from_bytes(
            hashlib.sha256(seed_text.encode("utf-8")).digest()[:8], "big"
        )
        expected = randomize_site_config(SiteRenderConfig(), seed=seed)
        assert url_call["site_config"] == expected
        assert url_call["recipe"] == "site_elegant_3d"


# -- CLI v0.13 ----------------------------------------------------------------


def test_cli_labels_parent_inspect_template_and_suggest_script(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = str(tmp_path / "data")
    root_code = main(
        [
            "labels",
            "--create",
            "Canal CLI",
            "--slug",
            "canal-cli",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert root_code == 0
    root_payload = json.loads(capsys.readouterr().out)
    assert root_payload["slug"] == "canal-cli"
    assert root_payload["parent_slug"] is None

    child_code = main(
        [
            "labels",
            "--create",
            "IA CLI",
            "--slug",
            "ia-cli",
            "--parent",
            "canal-cli",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert child_code == 0
    child_payload = json.loads(capsys.readouterr().out)
    assert child_payload["parent_slug"] == "canal-cli"
    assert child_payload["full_path"] == "canal-cli/ia-cli"

    listed_code = main(["labels", "--json", "--data-dir", data_dir])
    assert listed_code == 0
    listed = cast(list[dict[str, object]], json.loads(capsys.readouterr().out))
    by_slug = {str(item["slug"]): item for item in listed}
    assert by_slug["ia-cli"]["parent_slug"] == "canal-cli"

    stat_code = main(
        ["inspect-template", "stat", "--json", "--data-dir", data_dir]
    )
    assert stat_code == 0
    stat_schema = json.loads(capsys.readouterr().out)
    assert stat_schema["id"] == "stat"
    assert stat_schema["category"] == "card"
    stat_fields = {
        str(field["name"])
        for field in cast(list[dict[str, object]], stat_schema["fields"])
    }
    assert {"label", "value", "delta_direction"} <= stat_fields

    settings = Settings(data_dir=Path(data_dir))
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    repo.init_schema()
    repo.create_html_template(
        "Template CLI",
        slug="template-cli",
        description="template custom CLI",
        html_content='<div>{{titulo}}</div><span data-slot="texto"></span>',
    )
    template_code = main(
        [
            "inspect-template",
            "template-cli",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert template_code == 0
    template_schema = json.loads(capsys.readouterr().out)
    assert template_schema["category"] == "html_template"
    assert [
        str(field["name"])
        for field in cast(
            list[dict[str, object]], template_schema["fields"]
        )
    ] == ["titulo", "texto"]
    assert template_schema["lorem_sample"]["titulo"] == "Lorem Ipsum"

    text_code = main(
        ["inspect-template", "site_3d", "--data-dir", data_dir]
    )
    assert text_code == 0
    assert "site_3d" in capsys.readouterr().out
    missing_code = main(
        ["inspect-template", "nao-existe", "--data-dir", data_dir]
    )
    assert missing_code == 2
    assert "não encontrado" in capsys.readouterr().err

    video = _make_asset(
        repo, tmp_path, "cli-script-video", title="gato fofo pulando"
    )
    _make_asset(
        repo,
        tmp_path,
        "cli-script-image",
        media_type="image",
        title="gato fofo foto",
    )
    _make_asset(
        repo,
        tmp_path,
        "cli-script-sfx",
        media_type="sfx",
        title="gato fofo miado",
    )
    _make_asset(
        repo,
        tmp_path,
        "cli-script-music",
        media_type="music",
        title="gato fofo calmo",
    )
    inbox = _make_asset(
        repo,
        tmp_path,
        "cli-script-inbox",
        title="gato fofo rascunho",
        status="inbox",
    )
    monkeypatch.setattr(
        cli_module,
        "SiglipEmbedder",
        lambda _settings=None: FakeEmbedder(),
    )

    suggest_code = main(
        [
            "suggest-script",
            "gato fofo",
            "--max-per-class",
            "1",
            "--min-score",
            "0.15",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert suggest_code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["total_cues"] == 1
    cue = cast(list[dict[str, object]], report["cues"])[0]
    suggestions = cast(list[dict[str, object]], cue["videos"])
    assert [int(str(item["asset_id"])) for item in suggestions] == [
        int(video.id)
    ]
    assert all(
        int(str(item["asset_id"])) != int(inbox.id)
        for item in suggestions
    )

    script_file = tmp_path / "roteiro.txt"
    script_file.write_text("gato fofo\n", encoding="utf-8")
    file_code = main(
        [
            "suggest-script",
            "--file",
            str(script_file),
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert file_code == 0
    file_report = json.loads(capsys.readouterr().out)
    assert file_report["total_cues"] == 1

    text_suggest_code = main(
        ["suggest-script", "gato fofo", "--data-dir", data_dir]
    )
    assert text_suggest_code == 0
    assert "trechos: 1" in capsys.readouterr().out
    assert (
        main(["suggest-script", "--data-dir", data_dir]) == 2
    )
    capsys.readouterr()
    assert (
        main(
            [
                "suggest-script",
                "--file",
                str(tmp_path / "sem-roteiro.txt"),
                "--data-dir",
                data_dir,
            ]
        )
        == 1
    )
    capsys.readouterr()


def test_cli_extract_images_and_ingest_style_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = Path(tmp_path / "data")
    settings = Settings(data_dir=data_dir, video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    repo.init_schema()
    repo.create_label("Canal", slug="canal")
    video_path = _write_tiny_video(tmp_path / "cli-video.mp4")
    video = repo.create_asset(
        AssetCreate(
            file_path=video_path,
            sha256=hashlib.sha256(video_path.read_bytes()).hexdigest(),
            source_url="https://example.com/cli-video",
            source_type="footage",
            duration_sec=1.5,
            width=160,
            height=90,
            media_type="video",
            status="approved",
            title="Cli Video",
        ),
        tags=["tema:video"],
    )

    extract_code = main(
        [
            "extract-images",
            str(video.id),
            "--count",
            "2",
            "--label",
            "canal",
            "--tag",
            "tema:cli-frame",
            "--auto-approve",
            "--no-embed",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert extract_code == 0
    frames = cast(list[dict[str, object]], json.loads(capsys.readouterr().out))
    assert len(frames) == 2
    for frame in frames:
        assert frame["media_type"] == "image"
        assert frame["status"] == "approved"
        assert frame["parent_asset_id"] == video.id
        assert frame["labels"] == ["canal"]
        assert "tema:cli-frame" in cast(list[str], frame["tags"])
        assert Path(str(frame["file_path"])).exists()

    missing_code = main(
        [
            "extract-images",
            "999999",
            "--no-embed",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert missing_code == 2
    assert "não encontrado" in capsys.readouterr().err

    _CLICapturingPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CLICapturingPipeline)
    ingest_code = main(
        [
            "ingest",
            "https://example.com/a",
            "--style-variant",
            "site_elegant_3d",
            "--style-variant",
            "site_distant_wallpaper",
            "--randomize-styles",
            "--label",
            "canal",
            "--no-embed",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert ingest_code == 0
    capsys.readouterr()
    instance = _CLICapturingPipeline.last
    assert instance is not None
    assert len(instance.calls) == 1
    call = instance.calls[0]
    assert call["style_variants"] == [
        "site_elegant_3d",
        "site_distant_wallpaper",
    ]
    assert call["randomize_styles"] is True
    assert call["labels"] == ["canal"]

    invalid_code = main(
        [
            "ingest",
            "https://example.com/a",
            "--style-variant",
            "receita-inexistente",
            "--no-embed",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert invalid_code == 2
    assert "receita desconhecida" in capsys.readouterr().err

    _CLIFallbackPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CLIFallbackPipeline)
    fallback_code = main(
        [
            "ingest",
            "https://example.com/a",
            "https://example.com/b",
            "--randomize-styles",
            "--no-embed",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert fallback_code == 0
    capsys.readouterr()
    fallback = _CLIFallbackPipeline.last
    assert fallback is not None
    assert len(fallback.url_calls) == 2
    base_site_config = SiteRenderConfig(
        duration_sec=float(settings.site_default_duration_sec)
    )
    for url_call in fallback.url_calls:
        url = str(url_call["url"])
        seed = int.from_bytes(
            hashlib.sha256(url.encode("utf-8")).digest()[:8], "big"
        )
        expected = randomize_site_config(base_site_config, seed=seed)
        assert url_call["site_config"] == expected


# -- versão e empacotamento ---------------------------------------------------


def test_version_synchronized_and_static_assets_present() -> None:
    from broll_factory import __version__

    assert __version__ == "0.14.0"
    root = Path(__file__).resolve().parent.parent
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "0.14.0"' in pyproject
    static_dir = root / "src" / "broll_factory" / "api" / "static"
    for name in (
        "icons.js",
        "curation_ui.js",
        "favicon.svg",
        "html_templates.js",
        "index.html",
        "styles.css",
        "app.js",
        "ui_helpers.js",
        "card_studio.js",
    ):
        assert (static_dir / name).exists()
    index_html = (static_dir / "index.html").read_text(encoding="utf-8")
    assert "v0.14.0" in index_html
    assert "api/static/*.js" in pyproject
