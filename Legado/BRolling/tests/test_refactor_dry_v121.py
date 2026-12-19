"""Testes da Fase 2 v0.12.1: refatoração DRY e correções de tagging/wallpapers/templates."""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository, HtmlTemplateRecord
from broll_factory.pipeline.matcher import (
    MatchedSlot,
    MatchPlan,
    _desired_sfx_tags,
    attach_sfx_suggestions,
)
from broll_factory.pipeline.music import infer_music_tags_from_name
from broll_factory.pipeline.sfx import infer_sfx_tags_from_name
from broll_factory.pipeline.tagging import (
    infer_music_tags_from_text,
    infer_sfx_tags_from_text,
    infer_smart_tags,
)
from broll_factory.render.templates_manager import (
    prepare_animatable_html,
    preview_managed_template_lorem,
)
from broll_factory.render.wallpapers import (
    WallpaperConfig,
    file_to_data_uri,
    resolve_wallpaper_for_render,
)


@pytest.mark.parametrize(
    ("source_type", "expected_tag"),
    [
        ("site3d", "tipo:site3d"),
        ("tweet", "tipo:tweet"),
        ("tweet_video", "tipo:tweet-video"),
        ("headline", "tipo:headline"),
        ("quote", "tipo:quote"),
        ("kenburns", "tipo:kenburns"),
        ("html_template", "tipo:template"),
        ("template", "tipo:template"),
    ],
)
def test_infer_smart_tags_video_source_type_mapping(
    source_type: str, expected_tag: str
) -> None:
    tags = infer_smart_tags(
        media_type="video",
        title="Teste",
        source_type=source_type,
        file_path=Path("clip.mp4"),
        width=1920,
        height=1080,
    )
    assert expected_tag in tags
    assert "tipo:footage" not in tags


def test_infer_smart_tags_card_and_default_video_source_types() -> None:
    card_tags = infer_smart_tags(
        media_type="video",
        title="Card Stat",
        source_type="card",
        file_path=Path("card.mp4"),
        width=1920,
        height=1080,
    )
    assert not any(tag.startswith("tipo:") for tag in card_tags)
    assert not any(tag == "tipo:footage" for tag in card_tags)

    for source_type in ("", "youtube", "video", "upload", "outro"):
        tags = infer_smart_tags(
            media_type="video",
            title="Clipe",
            source_type=source_type,
            file_path=Path("clip.mp4"),
        )
        assert "tipo:footage" in tags


@pytest.mark.parametrize(
    ("name", "expected_keyword_tag"),
    [
        ("whoosh transition", "sfx:whoosh"),
        ("pop bubble", "sfx:pop"),
        ("click tap", "sfx:click"),
        ("riser build", "sfx:riser"),
        ("impact boom", "sfx:impact"),
        ("glitch static", "sfx:glitch"),
        ("typing keyboard", "sfx:typing"),
        ("notification ding", "sfx:notification"),
        ("sem palavra chave", ""),
    ],
)
def test_infer_sfx_tags_from_name_delegates_to_tagging(
    name: str, expected_keyword_tag: str
) -> None:
    tags = infer_sfx_tags_from_name(name)
    assert tags == infer_sfx_tags_from_text(name)
    assert tags[0] == "tipo:sfx"
    if expected_keyword_tag:
        assert expected_keyword_tag in tags


@pytest.mark.parametrize(
    ("name", "expected_keyword_tag"),
    [
        ("lofi chill beat", "music:lofi"),
        ("tech cyber pulse", "music:tech"),
        ("ambient pad drone", "music:ambient"),
        ("epic cinematic orchestral", "music:cinematic"),
        ("upbeat happy energetic", "mood:upbeat"),
        ("sem palavra chave", ""),
    ],
)
def test_infer_music_tags_from_name_delegates_to_tagging(
    name: str, expected_keyword_tag: str
) -> None:
    tags = infer_music_tags_from_name(name)
    assert tags == infer_music_tags_from_text(name)
    assert tags[:2] == ["tipo:music", "uso:bgm"]
    if expected_keyword_tag:
        assert expected_keyword_tag in tags


def test_resolve_wallpaper_for_render_and_file_to_data_uri(
    tmp_path: Path,
) -> None:
    wallpapers_dir = tmp_path / "wallpapers"
    wallpapers_dir.mkdir()
    png_path = wallpapers_dir / "bg.png"
    Image.new("RGB", (24, 16), (10, 20, 30)).save(png_path, format="PNG")
    jpg_path = wallpapers_dir / "bg.jpg"
    Image.new("RGB", (24, 16), (40, 50, 60)).save(jpg_path, format="JPEG")

    config = WallpaperConfig(mode="image", image_name="bg.png")
    resolved, transparent = resolve_wallpaper_for_render(config, wallpapers_dir)
    assert transparent is False
    assert resolved.image_name == "bg.png"
    assert resolved.image_data_uri is not None
    assert resolved.image_data_uri.startswith("data:image/png;base64,")
    encoded = resolved.image_data_uri.split(",", 1)[1]
    assert base64.b64decode(encoded) == png_path.read_bytes()
    assert file_to_data_uri(png_path).startswith("data:image/png;base64,")
    assert file_to_data_uri(jpg_path).startswith("data:image/jpeg;base64,")

    resolved_transparent, is_transparent = resolve_wallpaper_for_render(
        WallpaperConfig(mode="transparent"), wallpapers_dir
    )
    assert is_transparent is True
    assert resolved_transparent.mode == "transparent"

    with pytest.raises(FileNotFoundError):
        resolve_wallpaper_for_render(
            WallpaperConfig(mode="image", image_name="missing.png"),
            wallpapers_dir,
        )
    with pytest.raises(FileNotFoundError):
        resolve_wallpaper_for_render(config, None)
    with pytest.raises(FileNotFoundError):
        file_to_data_uri(tmp_path / "missing.png")


def test_free_html_harness_preserves_custom_css_without_style(
    tmp_path: Path,
) -> None:
    raw_html = (
        "<div style='width:100vw;height:100vh;background:#ff00aa;color:#fff'>"
        "Teste CSS Livre</div>"
    )
    prepared = prepare_animatable_html(raw_html, tmp_path / "prepared.html")
    prepared_text = prepared.read_text(encoding="utf-8")
    assert "Object.keys(styleObj).length > 0" in prepared_text
    assert "Common.applyCardStyle(cardEl, styleObj || {}, state)" not in prepared_text

    pytest.importorskip("playwright.sync_api")
    raw_path = tmp_path / "raw-css.html"
    raw_path.write_text(raw_html, encoding="utf-8")
    now = datetime.now(UTC)
    record = HtmlTemplateRecord(
        id=1,
        slug="livre-css",
        name="Livre CSS",
        description="",
        file_path=raw_path,
        sample_data={},
        default_duration_sec=5.0,
        tags=[],
        labels=[],
        created_at=now,
        updated_at=now,
    )
    preview = preview_managed_template_lorem(
        record,
        tmp_path / "preview.png",
        sample_data={"text": "Teste CSS Livre"},
        style=None,
        sample_t=0.5,
    )
    with Image.open(preview) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    mask = (rgb[:, :, 0] > 200) & (rgb[:, :, 1] < 60) & (rgb[:, :, 2] > 120)
    assert int(mask.sum()) > 5000


def _slot(
    cue_index: int, start_sec: float, tags: list[str], query: str = "cena"
) -> MatchedSlot:
    return MatchedSlot(
        cue_index=cue_index,
        start_sec=start_sec,
        end_sec=start_sec + 2.0,
        query=query,
        asset_id=100 + cue_index,
        file_path=f"asset-{cue_index}.mp4",
        duration_sec=2.0,
        has_alpha=False,
        tags=tags,
        score=1.0,
        base_similarity=1.0,
    )


def _create_sfx_asset(
    repo: AssetRepository, tmp_path: Path, name: str, tags: list[str]
) -> int:
    path = tmp_path / f"{name}.wav"
    path.write_bytes(f"fake-{name}".encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=hashlib.sha256(name.encode()).hexdigest(),
            source_type="sfx",
            duration_sec=0.5,
            width=0,
            height=0,
            media_type="sfx",
            title=name,
        ),
        tags=tags,
    )
    repo.set_status(record.id, "approved")
    return int(record.id)


def test_matcher_sfx_mapping_for_card_tags(tmp_path: Path) -> None:
    assert _desired_sfx_tags(_slot(1, 0.0, ["tipo:stat"])) == (
        ["sfx:pop", "sfx:click"],
        "tipo:stat",
    )
    news_desired, news_trigger = _desired_sfx_tags(_slot(1, 0.0, ["tipo:news"]))
    stat_desired, stat_trigger = _desired_sfx_tags(_slot(2, 0.0, ["tipo:stat"]))
    code_desired, code_trigger = _desired_sfx_tags(_slot(3, 0.0, ["tipo:code"]))
    assert news_desired == ["sfx:impact", "sfx:whoosh"]
    assert news_trigger == "tipo:news"
    assert stat_desired == ["sfx:pop", "sfx:click"]
    assert stat_trigger == "tipo:stat"
    assert code_desired == ["sfx:typing", "sfx:click"]
    assert code_trigger == "tipo:code"

    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    _create_sfx_asset(repo, tmp_path, "impact", ["tipo:sfx", "sfx:impact"])
    _create_sfx_asset(repo, tmp_path, "pop", ["tipo:sfx", "sfx:pop"])
    _create_sfx_asset(repo, tmp_path, "typing", ["tipo:sfx", "sfx:typing"])
    plan = MatchPlan(
        total_cues=3,
        matched_count=3,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[
            _slot(1, 0.0, ["tipo:news"]),
            _slot(2, 10.0, ["tipo:stat"]),
            _slot(3, 20.0, ["tipo:code"]),
        ],
    )
    attach_sfx_suggestions(plan, repo, min_gap_sec=1.0)
    assert len(plan.sfx_suggestions) == 3
    by_cue = {item.cue_index: item for item in plan.sfx_suggestions}
    assert "tipo:news" in by_cue[1].trigger_reason
    assert "sfx:impact" in by_cue[1].tags
    assert "tipo:stat" in by_cue[2].trigger_reason
    assert any(tag in by_cue[2].tags for tag in ("sfx:pop", "sfx:click"))
    assert "tipo:code" in by_cue[3].trigger_reason
    assert any(tag in by_cue[3].tags for tag in ("sfx:typing", "sfx:click"))
