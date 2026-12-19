"""Testes da Fase 7 v0.12.0: MCP inteligente, CLI v0.12 e tools novas."""

from __future__ import annotations

import asyncio
import io
import json
import shutil
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder
from PIL import Image

import broll_factory.cli as cli_module
import broll_factory.mcp_server as mcp_server_module
import broll_factory.pipeline.ingest as ingest_module
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.mcp_server import (
    assign_labels,
    call_guarded,
    configure_mcp,
    generate_broll_from_image,
    ingest_image,
    ingest_music,
    ingest_sfx,
    ingest_urls,
    list_html_templates,
    list_labels,
    list_recipes,
    mcp,
    render_html_template_broll,
    search_all_resources,
    search_broll,
    search_images,
    search_music,
    search_sfx,
)
from broll_factory.media.ffmpeg import (
    MediaInfo,
    encode_png_stream,
    probe_media,
)
from broll_factory.media.music_synth import synthesize_music
from broll_factory.media.sfx_synth import synthesize_sfx
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.render.renderer import RenderOptions, SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

_BUILTIN_RECIPE_SLUGS = (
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


class _BatchCapturingPipeline:
    def __init__(self) -> None:
        self.batch_calls: list[dict[str, object]] = []

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.batch_calls.append({"urls": list(urls), **kwargs})
        return BatchIngestReport()


class _PerUrlPipeline:
    def __init__(self) -> None:
        self.url_calls: list[dict[str, object]] = []
        self.batch_calls: list[dict[str, object]] = []

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.url_calls.append({"url": url, **kwargs})
        if "erro" in url:
            raise RuntimeError("falha controlada")
        return []

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.batch_calls.append({"urls": list(urls), **kwargs})
        return BatchIngestReport()


class _CapturingCLIPipeline:
    last: _CapturingCLIPipeline | None = None

    def __init__(
        self, settings: Settings, repo: AssetRepository, embedder: object = None
    ) -> None:
        _ = (settings, repo, embedder)
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []
        _CapturingCLIPipeline.last = self

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.batch_calls.append({"urls": list(urls), **kwargs})
        return BatchIngestReport()


# -- helpers -------------------------------------------------------------------------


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
    size: tuple[int, int] = (200, 120),
    color: tuple[int, int, int] = (255, 0, 0),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _write_png(
    path: Path,
    size: tuple[int, int] = (200, 120),
    color: tuple[int, int, int] = (255, 0, 0),
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png_bytes(size, color))
    return path


def _write_tiny_video(
    path: Path, color: tuple[int, int, int] = (40, 90, 200)
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = _png_bytes((160, 90), color)
    info = encode_png_stream(iter([frame, frame]), path, fps=4)
    assert info.duration_sec > 0
    return path


def _video_asset(
    repo: AssetRepository,
    tmp_path: Path,
    engine: SemanticSearchEngine,
) -> int:
    thumb = tmp_path / "red-thumb.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "red.mp4",
            sha256="f" * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=3.0,
            width=1920,
            height=1080,
            title="red video",
        ),
        tags=["tipo:footage"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    return record.id


def _fake_ken_burns(
    image_path: Path,
    output_path: Path,
    **kwargs: object,
) -> MediaInfo:
    _ = (image_path, kwargs)
    return probe_media(_write_tiny_video(Path(output_path)))


# -- busca por tipo / labels ---------------------------------------------------------


def test_search_images_only_approved_and_filters_labels(tmp_path: Path) -> None:
    _settings_obj, repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    repo.create_label("Canal A", slug="canal-a")
    red_source = _write_png(tmp_path / "red-city.png", (200, 120), (255, 0, 0))
    blue_source = _write_png(tmp_path / "blue-ocean.png", (200, 120), (0, 0, 255))
    inbox_source = _write_png(tmp_path / "red-inbox.png", (180, 100), (255, 0, 0))

    red = ingest_image(
        str(red_source),
        labels=["canal-a"],
        source_url="https://example.com/foto-red",
        auto_approve=True,
    )
    blue = ingest_image(
        str(blue_source),
        source_url="https://example.com/foto-blue",
        auto_approve=True,
    )
    inbox = ingest_image(str(inbox_source), auto_approve=False)

    assert red["media_type"] == "image"
    assert red["status"] == "approved"
    assert red["source_url"] == "https://example.com/foto-red"
    assert red["labels"] == ["canal-a"]
    red_tags = cast(list[str], red["tags"])
    assert "tipo:image" in red_tags
    assert "fmt:png" in red_tags
    assert "orient:landscape" in red_tags
    assert "src:example" in red_tags
    assert not any(tag.startswith("tipo:footage") for tag in red_tags)
    assert inbox["status"] == "inbox"

    red_id = int(str(red["id"]))
    blue_id = int(str(blue["id"]))
    inbox_id = int(str(inbox["id"]))

    red_hits = search_images("red")
    assert [int(str(hit["id"])) for hit in red_hits] == [red_id]
    assert all(hit["media_type"] == "image" for hit in red_hits)
    assert int(str(red_hits[0]["id"])) != inbox_id

    blue_hits = search_images("blue")
    assert [int(str(hit["id"])) for hit in blue_hits] == [blue_id]

    labeled = search_images("red", labels=["canal-a"])
    assert [int(str(hit["id"])) for hit in labeled] == [red_id]
    assert search_images("red", labels=["nao-existe"]) == []
    assert search_images("red", exclude_ids=[red_id]) == []
    assert search_images("red", limit=0) == []


def test_search_images_with_only_videos_returns_empty(tmp_path: Path) -> None:
    _settings_obj, repo, engine, _pipeline, _embedder = _configure_real(tmp_path)
    _video_asset(repo, tmp_path, engine)
    assert search_images("red") == []
    assert search_images("red", labels=["qualquer"]) == []
    assert search_all_resources("red", limit_per_type=2)["images"] == []


def test_search_labels_and_all_resources_are_separated_by_type(
    tmp_path: Path,
) -> None:
    settings, repo, engine, _pipeline, embedder = _configure_real(tmp_path)
    repo.create_label("Canal A", slug="canal-a")
    video_id = _video_asset(repo, tmp_path, engine)
    repo.set_asset_labels(video_id, ["canal-a"])

    image = ingest_image(
        str(_write_png(tmp_path / "red-image.png", (200, 120), (255, 0, 0))),
        labels=["canal-a"],
        auto_approve=True,
    )
    image_id = int(str(image["id"]))

    sfx_records = SfxIngestPipeline(settings, repo, embedder).seed_starter_pack(
        auto_approve=True
    )
    whoosh = next(record for record in sfx_records if "sfx:whoosh" in record.tags)
    repo.set_asset_labels(whoosh.id, ["canal-a"])

    music_records = MusicIngestPipeline(
        settings, repo, embedder
    ).seed_starter_pack(auto_approve=True)
    tech = next(record for record in music_records if "music:tech" in record.tags)
    repo.set_asset_labels(tech.id, ["canal-a"])

    videos = search_broll("red", min_score=0.0, labels=["canal-a"])
    assert [int(str(hit["id"])) for hit in videos] == [video_id]
    assert videos[0]["labels"] == ["canal-a"]
    assert search_broll("red", min_score=0.0, labels=["canal-b"]) == []
    assert search_broll("red", min_score=0.0, limit=0) == []

    images = search_images("red", labels=["canal-a"])
    assert [int(str(hit["id"])) for hit in images] == [image_id]
    assert images[0]["labels"] == ["canal-a"]

    sfx_hits = search_sfx("whoosh", labels=["canal-a"])
    assert sfx_hits and int(str(sfx_hits[0]["id"])) == whoosh.id
    assert sfx_hits[0]["labels"] == ["canal-a"]
    assert search_sfx("whoosh", labels=["canal-b"]) == []
    assert search_sfx("whoosh", limit=0) == []

    music_hits = search_music("tech", labels=["canal-a"])
    assert music_hits and int(str(music_hits[0]["id"])) == tech.id
    assert music_hits[0]["labels"] == ["canal-a"]
    assert search_music("tech", labels=["canal-b"]) == []
    assert search_music("tech", limit=0) == []

    all_resources = search_all_resources("red", labels=["canal-a"], limit_per_type=3)
    assert set(all_resources) == {"videos", "images", "sfx", "music"}
    video_results = cast(list[dict[str, object]], all_resources["videos"])
    image_results = cast(list[dict[str, object]], all_resources["images"])
    sfx_results = cast(list[dict[str, object]], all_resources["sfx"])
    music_results = cast(list[dict[str, object]], all_resources["music"])
    assert any(int(str(item["id"])) == video_id for item in video_results)
    assert any(int(str(item["id"])) == image_id for item in image_results)
    for item in video_results:
        assert item["media_type"] == "video"
        assert "canal-a" in cast(list[str], item["labels"])
    for item in image_results:
        assert item["media_type"] == "image"
        assert "canal-a" in cast(list[str], item["labels"])
    for item in sfx_results:
        assert item["media_type"] == "sfx"
        assert "canal-a" in cast(list[str], item["labels"])
    for item in music_results:
        assert item["media_type"] == "music"
        assert "canal-a" in cast(list[str], item["labels"])


# -- ingestão MCP --------------------------------------------------------------------


def test_mcp_ingest_image_and_generate_broll_from_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    repo.create_label("Canal A", slug="canal-a")
    monkeypatch.setattr(ingest_module, "image_to_ken_burns", _fake_ken_burns)
    source = _write_png(tmp_path / "foto-cidade.png", (320, 180), (200, 60, 40))

    image = ingest_image(
        str(source),
        extra_tags=["tema:teste"],
        labels=["canal-a"],
        source_url="https://example.com/post/foto",
        auto_approve=True,
    )
    image_id = int(str(image["id"]))
    assert image["media_type"] == "image"
    assert image["status"] == "approved"
    assert image["source_url"] == "https://example.com/post/foto"
    assert image["labels"] == ["canal-a"]
    assert image["parent_asset_id"] is None
    image_tags = cast(list[str], image["tags"])
    assert "tipo:image" in image_tags
    assert "fmt:png" in image_tags
    assert "orient:landscape" in image_tags
    assert "src:example" in image_tags
    assert "tema:teste" in image_tags
    assert Path(str(image["file_path"])).exists()
    assert source.exists()
    assert Path(str(image["file_path"])).is_relative_to(settings.images_dir)  # type: ignore[arg-type]

    child = generate_broll_from_image(
        image_id,
        motion="zoom_in",
        duration_sec=0.5,
        extra_tags=["tema:movimento"],
        auto_approve=True,
    )
    assert child["media_type"] == "video"
    assert child["status"] == "approved"
    assert int(str(child["parent_asset_id"])) == image_id
    assert child["source_url"] == "https://example.com/post/foto"
    child_tags = cast(list[str], child["tags"])
    assert "tipo:kenburns" in child_tags
    assert "fmt:mp4" in child_tags
    assert "tema:movimento" in child_tags
    assert not any(tag.startswith(("sfx:", "music:")) for tag in child_tags)
    assert Path(str(child["file_path"])).exists()

    original = repo.get_asset(image_id)
    assert original is not None
    assert original.media_type == "image"
    assert original.file_path.exists()


def test_mcp_ingest_sfx_music_auto_tagging(tmp_path: Path) -> None:
    _settings_obj, _repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    sfx_source = synthesize_sfx("whoosh", tmp_path / "whoosh-extra.wav")
    sfx = ingest_sfx(
        str(sfx_source),
        extra_tags=["tema:extra"],
        auto_approve=True,
    )
    assert sfx["media_type"] == "sfx"
    assert sfx["status"] == "approved"
    sfx_tags = cast(list[str], sfx["tags"])
    assert "tipo:sfx" in sfx_tags
    assert "sfx:whoosh" in sfx_tags
    assert "tema:extra" in sfx_tags
    assert not any(tag.startswith(("music:", "orient:", "tipo:footage")) for tag in sfx_tags)

    music_source = synthesize_music(
        "tech-pulse",
        tmp_path / "tech-pulse-extra.wav",
        duration_sec=1.0,
    )
    music = ingest_music(
        str(music_source),
        extra_tags=["tema:extra"],
        auto_approve=True,
    )
    assert music["media_type"] == "music"
    assert music["status"] == "approved"
    music_tags = cast(list[str], music["tags"])
    assert "tipo:music" in music_tags
    assert "music:tech" in music_tags
    assert "uso:bgm" in music_tags
    assert "tema:extra" in music_tags
    assert not any(
        tag.startswith(("sfx:", "orient:", "tipo:footage")) for tag in music_tags
    )


def test_mcp_ingest_urls_forwards_recipe_labels_and_url_recipes(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.init_schema()
    embedder = FakeEmbedder()
    engine = SemanticSearchEngine(repo, embedder)

    batch_pipeline = _BatchCapturingPipeline()
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, batch_pipeline),
        embedder=embedder,
    )
    batch_result = ingest_urls(
        ["https://example.com/a", "https://example.com/b"],
        extra_tags=["ent:exemplo"],
        recipe="site_close_clean",
        url_recipes={"https://example.com/b": "site_distant_wallpaper"},
        labels=["canal-a"],
    )
    assert batch_result["created"] == []
    assert batch_result["errors"] == []
    call = batch_pipeline.batch_calls[0]
    assert call["urls"] == ["https://example.com/a", "https://example.com/b"]
    assert call["extra_tags"] == ["ent:exemplo"]
    assert call["recipe"] == "site_close_clean"
    assert call["url_recipes"] == {
        "https://example.com/b": "site_distant_wallpaper"
    }
    assert call["labels"] == ["canal-a"]

    per_url_pipeline = _PerUrlPipeline()
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, per_url_pipeline),
        embedder=embedder,
    )
    per_url_result = ingest_urls(
        ["https://example.com/ok", "https://example.com/erro"],
        extra_tags=["ent:exemplo"],
        recipe="site_close_clean",
        url_recipes={"https://example.com/ok": "image_only"},
        labels=["canal-a"],
    )
    assert per_url_result["created"] == []
    errors = cast(list[list[str]], per_url_result["errors"])
    assert len(errors) == 1
    assert errors[0][0] == "https://example.com/erro"
    assert errors[0][1] == "RuntimeError"
    assert len(per_url_pipeline.url_calls) == 2
    first_call, second_call = per_url_pipeline.url_calls
    assert first_call["url"] == "https://example.com/ok"
    assert first_call["recipe"] == "image_only"
    assert first_call["labels"] == ["canal-a"]
    assert first_call["extra_tags"] == ["ent:exemplo"]
    assert second_call["url"] == "https://example.com/erro"
    assert second_call["recipe"] == "site_close_clean"
    assert second_call["labels"] == ["canal-a"]


# -- labels / receitas / templates ----------------------------------------------------


def test_mcp_labels_recipes_templates_and_render_template_broll(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings_obj, repo, _engine, _pipeline, _embedder = _configure_real(tmp_path)
    repo.create_label("Canal Render", slug="canal-render")
    video_id = _video_asset(repo, tmp_path, _engine)
    assigned = assign_labels(video_id, ["canal-render"])
    assert assigned["labels"] == ["canal-render"]
    labels_payload = list_labels()
    assert len(labels_payload) == 1
    assert labels_payload[0]["slug"] == "canal-render"
    assert int(str(labels_payload[0]["asset_count"])) == 1

    recipes = list_recipes()
    assert len(recipes) == len(_BUILTIN_RECIPE_SLUGS)
    assert {str(item["slug"]) for item in recipes} == set(_BUILTIN_RECIPE_SLUGS)
    assert list_html_templates() == []

    template = repo.create_html_template(
        "Card Render",
        slug="card-render",
        description="card de teste",
        sample_data={"title": "Sample"},
        default_duration_sec=2.0,
        tags=["tema:template"],
        labels=["canal-render"],
        html_content="<div data-slot='title'></div>",
        templates_dir=tmp_path / "templates",
    )
    templates_payload = list_html_templates()
    assert [item["slug"] for item in templates_payload] == ["card-render"]

    render_calls: list[dict[str, object]] = []

    def fake_render(
        template_record: object,
        output_video: Path,
        **kwargs: object,
    ) -> MediaInfo:
        render_calls.append(
            {
                "slug": getattr(template_record, "slug", None),
                "output": output_video,
                **kwargs,
            }
        )
        return probe_media(_write_tiny_video(output_video))

    monkeypatch.setattr(mcp_server_module, "render_managed_template", fake_render)
    rendered = render_html_template_broll(
        template.slug,
        payload={"title": "Oi"},
        source_url="https://example.com/card",
        duration_sec=0.5,
        extra_tags=["tema:extra"],
        labels=["canal-render"],
        auto_approve=True,
    )
    assert rendered["media_type"] == "video"
    assert rendered["status"] == "approved"
    assert rendered["source_url"] == "https://example.com/card"
    assert rendered["labels"] == ["canal-render"]
    tags = cast(list[str], rendered["tags"])
    assert "tema:template" in tags
    assert "tema:extra" in tags
    assert "uso:fullscreen" in tags
    assert "fmt:mp4" in tags
    assert Path(str(rendered["file_path"])).exists()
    assert render_calls
    assert render_calls[0]["slug"] == "card-render"
    assert render_calls[0]["payload"] == {"title": "Oi"}
    options = cast(RenderOptions, render_calls[0]["options"])
    assert options.duration_sec == 0.5
    assert options.fps == 30
    assert options.alpha is False


def test_mcp_new_tools_registered_and_guarded(tmp_path: Path) -> None:
    _configure_real(tmp_path)
    names = {tool.name for tool in asyncio.run(mcp.list_tools())}
    assert {
        "search_images",
        "search_all_resources",
        "ingest_image",
        "generate_broll_from_image",
        "list_labels",
        "assign_labels",
        "list_recipes",
        "list_html_templates",
        "render_html_template_broll",
    } <= names

    bad_query = call_guarded(search_images, "")
    assert bad_query["ok"] is False
    assert bad_query["error_code"] == "validation_error"
    assert bad_query["fix_hint"]

    bad_limit = call_guarded(search_images, "red", limit=-1)
    assert bad_limit["ok"] is False
    assert bad_limit["error_code"] == "validation_error"

    missing_image = call_guarded(
        generate_broll_from_image, 999999, motion="zoom_in", duration_sec=1.0
    )
    assert missing_image["ok"] is False
    assert missing_image["error_code"] == "asset_not_found"

    missing_asset = call_guarded(assign_labels, 999999, ["canal-a"])
    assert missing_asset["ok"] is False
    assert missing_asset["error_code"] == "asset_not_found"

    missing_template = call_guarded(render_html_template_broll, "nao-existe")
    assert missing_template["ok"] is False
    assert missing_template["error_code"] == "validation_error"

    missing_file = call_guarded(
        ingest_image, str(tmp_path / "nao-existe.png")
    )
    assert missing_file["ok"] is False
    assert missing_file["error_code"] == "file_not_found"


# -- CLI v0.12 -----------------------------------------------------------------------


def test_cli_ingest_recipe_page_zoom_window_distance_and_labels(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _CapturingCLIPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingCLIPipeline)
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--recipe",
            "site_close_clean",
            "--page-zoom",
            "1.2",
            "--window-distance",
            "far",
            "--label",
            "canal-a",
            "--label",
            "canal-b",
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    instance = _CapturingCLIPipeline.last
    assert instance is not None
    call = instance.batch_calls[0]
    assert call["urls"] == ["https://example.com/pagina"]
    assert call["recipe"] == "site_close_clean"
    assert call["labels"] == ["canal-a", "canal-b"]
    config = cast(SiteRenderConfig, call["site_config"])
    assert config.page_zoom == pytest.approx(1.2)
    assert config.window_distance == "far"


def test_cli_ingest_image_and_labels_management(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = str(tmp_path / "data")
    monkeypatch.setattr(ingest_module, "image_to_ken_burns", _fake_ken_burns)

    created_label = main(
        [
            "labels",
            "--create",
            "Canal CLI",
            "--slug",
            "canal-cli",
            "--color",
            "#22aa88",
            "--description",
            "canal de teste",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert created_label == 0
    created_payload = json.loads(capsys.readouterr().out)
    assert created_payload["slug"] == "canal-cli"
    assert created_payload["name"] == "Canal CLI"
    assert created_payload["color"] == "#22aa88"

    source = _write_png(tmp_path / "foto-cli.png", (320, 180), (60, 160, 220))
    image_code = main(
        [
            "ingest-image",
            str(source),
            "--label",
            "canal-cli",
            "--tag",
            "tema:teste",
            "--source-url",
            "https://example.com/foto",
            "--generate-broll",
            "--motion",
            "zoom_in",
            "--duration",
            "0.5",
            "--approve",
            "--no-embed",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert image_code == 0
    image_payload = json.loads(capsys.readouterr().out)
    assert image_payload["media_type"] == "image"
    assert image_payload["status"] == "approved"
    assert image_payload["labels"] == ["canal-cli"]
    assert image_payload["source_url"] == "https://example.com/foto"
    image_tags = cast(list[str], image_payload["tags"])
    assert "tipo:image" in image_tags
    assert "fmt:png" in image_tags
    assert "orient:landscape" in image_tags
    assert "tema:teste" in image_tags
    assert "src:example" in image_tags
    assert Path(str(image_payload["file_path"])).exists()
    image_id = int(str(image_payload["id"]))

    settings = Settings(data_dir=Path(data_dir))
    repo = AssetRepository(settings)
    records = repo.list_assets(limit=50)
    children = [
        record
        for record in records
        if record.media_type == "video" and record.parent_asset_id == image_id
    ]
    assert len(children) == 1
    assert "tipo:kenburns" in children[0].tags
    original = repo.get_asset(image_id)
    assert original is not None
    assert original.media_type == "image"

    second_label = main(
        [
            "labels",
            "--create",
            "Canal B",
            "--slug",
            "canal-b",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert second_label == 0
    capsys.readouterr()
    assigned = main(
        [
            "labels",
            "--asset-id",
            str(image_id),
            "--assign",
            "canal-cli",
            "--assign",
            "canal-b",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert assigned == 0
    assigned_payload = json.loads(capsys.readouterr().out)
    assert set(cast(list[str], assigned_payload["labels"])) == {
        "canal-cli",
        "canal-b",
    }

    listed = main(["labels", "--json", "--data-dir", data_dir])
    assert listed == 0
    labels_payload = cast(list[dict[str, object]], json.loads(capsys.readouterr().out))
    by_slug = {str(item["slug"]): item for item in labels_payload}
    assert int(str(by_slug["canal-cli"]["asset_count"])) == 1
    assert int(str(by_slug["canal-b"]["asset_count"])) == 1

    deleted = main(
        ["labels", "--delete", "canal-b", "--json", "--data-dir", data_dir]
    )
    assert deleted == 0
    assert json.loads(capsys.readouterr().out) == {
        "deleted": True,
        "slug": "canal-b",
    }
    missing_delete = main(
        ["labels", "--delete", "canal-b", "--data-dir", data_dir]
    )
    assert missing_delete == 1
    assert "label não encontrada" in capsys.readouterr().err


def test_cli_ingest_image_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = str(tmp_path / "data")
    missing = main(
        [
            "ingest-image",
            str(tmp_path / "absent.png"),
            "--no-embed",
            "--data-dir",
            data_dir,
        ]
    )
    assert missing == 1
    assert "não encontrada" in capsys.readouterr().err

    source = _write_png(tmp_path / "ok.png")
    invalid_tag = main(
        [
            "ingest-image",
            str(source),
            "--tag",
            "tag-invalida",
            "--no-embed",
            "--data-dir",
            data_dir,
        ]
    )
    assert invalid_tag == 2
    assert "tag inválida" in capsys.readouterr().err

    invalid_duration = main(
        [
            "ingest-image",
            str(source),
            "--duration",
            "0",
            "--no-embed",
            "--data-dir",
            data_dir,
        ]
    )
    assert invalid_duration == 2
    assert "duration" in capsys.readouterr().err


def test_cli_recipes_and_templates_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = str(tmp_path / "data")
    code = main(["recipes", "--json", "--data-dir", data_dir])
    assert code == 0
    recipes = cast(list[dict[str, object]], json.loads(capsys.readouterr().out))
    assert {str(item["slug"]) for item in recipes} == set(_BUILTIN_RECIPE_SLUGS)

    text_code = main(["recipes", "--data-dir", data_dir])
    assert text_code == 0
    assert "site_elegant_3d:" in capsys.readouterr().out

    empty_templates = main(["templates", "--json", "--data-dir", data_dir])
    assert empty_templates == 0
    assert json.loads(capsys.readouterr().out) == []

    settings = Settings(data_dir=Path(data_dir))
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    repo.init_schema()
    repo.create_html_template(
        "Template CLI",
        slug="template-cli",
        description="template via cli",
        html_content="<div data-slot='title'></div>",
        templates_dir=settings.templates_dir,
    )
    templates_code = main(["templates", "--json", "--data-dir", data_dir])
    assert templates_code == 0
    templates = cast(
        list[dict[str, object]], json.loads(capsys.readouterr().out)
    )
    assert [item["slug"] for item in templates] == ["template-cli"]

    templates_text_code = main(["templates", "--data-dir", data_dir])
    assert templates_text_code == 0
    assert "template-cli: Template CLI" in capsys.readouterr().out
