"""Testes da Fase 1 v0.12.0: modelos SQLite, Labels, tags por tipo, templates e receitas."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from broll_factory.config import Settings
from broll_factory.db import (
    ALLOWED_TAG_PREFIXES,
    AssetCreate,
    AssetRepository,
    LabelRecord,
    coerce_tag,
    normalize_tag,
)
from broll_factory.logging_utils import redact_secrets


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _create_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    media_type: str = "video",
    tags: list[str] | None = None,
    labels: list[str] | None = None,
    parent_asset_id: int | None = None,
) -> int:
    path = tmp_path / "media" / f"{name}.bin"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"asset-{name}".encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=f"sha-{name}",
            source_type="test",
            duration_sec=1.5,
            width=640,
            height=360,
            media_type=media_type,  # type: ignore[arg-type]
            parent_asset_id=parent_asset_id,
            title=name,
            tags=list(tags or []),
            labels=list(labels or []),
        )
    )
    return int(record.id)


# -- config / .env -----------------------------------------------------------


def test_settings_images_templates_and_web_extension_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        web_extension_dirs=f"~/fetchv; {tmp_path / 'ext2'} ,, ~/ext3 ",
    )
    assert settings.images_dir == tmp_path / "data" / "images"
    assert settings.templates_dir == tmp_path / "data" / "templates"
    assert settings.parsed_web_extension_dirs() == [
        tmp_path / "fetchv",
        tmp_path / "ext2",
        tmp_path / "ext3",
    ]
    settings.ensure_dirs()
    assert settings.images_dir is not None and settings.images_dir.is_dir()
    assert settings.templates_dir is not None and settings.templates_dir.is_dir()
    assert settings.images_dir in settings.all_dirs()
    assert settings.templates_dir in settings.all_dirs()

    custom = Settings(
        data_dir=tmp_path / "other",
        images_dir=tmp_path / "custom-images",
        templates_dir=tmp_path / "custom-templates",
        web_extension_dirs="",
    )
    assert custom.images_dir == tmp_path / "custom-images"
    assert custom.templates_dir == tmp_path / "custom-templates"
    assert custom.parsed_web_extension_dirs() == []


def test_allowed_tag_prefixes_include_new_groups() -> None:
    for prefix in ("ent", "tipo", "tema", "uso", "sfx", "music", "mood"):
        assert prefix in ALLOWED_TAG_PREFIXES
    for prefix in ("fmt", "orient", "src", "img", "vid"):
        assert prefix in ALLOWED_TAG_PREFIXES
        assert normalize_tag(f"{prefix}:demo") == f"{prefix}:demo"
    with pytest.raises(ValueError):
        normalize_tag("desconhecido:demo")


# -- coerce_tag / redação ----------------------------------------------------


def test_coerce_tag_free_input_and_edges() -> None:
    assert coerce_tag("OpenAI Skydive") == "tema:openai-skydive"
    assert coerce_tag("Vídeo Técnico / IA!") == "tema:video-tecnico-ia"
    assert coerce_tag("tema:IA") == "tema:ia"
    assert coerce_tag("ent:Sam Altman") == "ent:sam-altman"
    assert coerce_tag("Canal Paula", default_prefix="src") == "src:canal-paula"
    with pytest.raises(ValueError):
        coerce_tag("   !!!   ")
    with pytest.raises(ValueError):
        coerce_tag("")


def test_redact_secrets_preserves_domain_keys() -> None:
    payload = {
        "anchor_key": "500 credits",
        "musical_key": "Am",
        "sort_key": "newest",
        "api_token": "abc",
        "nested": {"anchor_key": "ok", "secret_value": "xyz"},
    }
    redacted = redact_secrets(payload)
    assert isinstance(redacted, dict)
    assert redacted["anchor_key"] == "500 credits"
    assert redacted["musical_key"] == "Am"
    assert redacted["sort_key"] == "newest"
    assert redacted["api_token"] == "[REDACTED]"
    nested = redacted["nested"]
    assert isinstance(nested, dict)
    assert nested["anchor_key"] == "ok"
    assert nested["secret_value"] == "[REDACTED]"


# -- migração v0.11 -> v0.12 -------------------------------------------------


_OLD_ASSETS_SCHEMA = """
CREATE TABLE assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL UNIQUE,
    thumb_path TEXT,
    source_url TEXT,
    source_type TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    has_alpha INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'inbox',
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    media_type TEXT NOT NULL DEFAULT 'video',
    description TEXT NOT NULL DEFAULT '',
    lufs REAL,
    peak_db REAL,
    canonical_url TEXT NOT NULL DEFAULT '',
    anchor_key TEXT NOT NULL DEFAULT '',
    dhash TEXT,
    bpm REAL,
    musical_key TEXT NOT NULL DEFAULT '',
    peak_offset_sec REAL,
    creator TEXT NOT NULL DEFAULT '',
    license TEXT NOT NULL DEFAULT 'local_curated',
    license_version TEXT NOT NULL DEFAULT '',
    attribution_required INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE asset_tags (
    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (asset_id, tag_id)
);
CREATE TABLE embeddings (
    asset_id INTEGER PRIMARY KEY REFERENCES assets(id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector BLOB NOT NULL
);
CREATE TABLE card_presets (
    name TEXT PRIMARY KEY,
    style_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def test_migration_from_v11_to_v12_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_OLD_ASSETS_SCHEMA)
    conn.execute(
        "INSERT INTO assets (file_path, sha256, source_type, duration_sec, "
        "width, height, title, created_at, media_type) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(tmp_path / "legacy.mp4"),
            "legacy-sha",
            "website",
            2.0,
            1280,
            720,
            "Legacy",
            "2026-01-01T00:00:00+00:00",
            "video",
        ),
    )
    conn.commit()
    conn.close()

    repo = AssetRepository(db_path)
    AssetRepository(db_path)  # idempotente
    with sqlite3.connect(str(db_path)) as check:
        columns = {
            row[1] for row in check.execute("PRAGMA table_info(assets)").fetchall()
        }
        assert "parent_asset_id" in columns
        index_names = {
            row[1]
            for row in check.execute("PRAGMA index_list(assets)").fetchall()
        }
        assert "idx_assets_parent" in index_names
        tables = {
            row[0]
            for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {
            "labels",
            "asset_labels",
            "html_templates",
            "recipes",
        } <= tables
    legacy = repo.get_asset(1)
    assert legacy is not None
    assert legacy.parent_asset_id is None
    assert legacy.labels == []
    image_id = _create_asset(repo, tmp_path, "legacy-child", media_type="image")
    child = _create_asset(
        repo,
        tmp_path,
        "legacy-video",
        parent_asset_id=image_id,
    )
    loaded = repo.get_asset(child)
    assert loaded is not None
    assert loaded.parent_asset_id == image_id


# -- labels ------------------------------------------------------------------


def test_labels_crud_filter_and_batch(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    label = repo.create_label("Canal Paula", color="#FF8800", description="Canal")
    assert isinstance(label, LabelRecord)
    assert label.slug == "canal-paula"
    assert label.color == "#ff8800"
    assert label.asset_count == 0
    with pytest.raises(ValueError):
        repo.create_label("canal-paula")
    with pytest.raises(ValueError):
        repo.create_label("Outra", color="azul")
    with pytest.raises(ValueError):
        repo.create_label("   ")

    repo.create_label("Canal Joao")
    listed = repo.list_labels()
    assert [item.slug for item in listed] == ["canal-joao", "canal-paula"]
    assert all(item.asset_count == 0 for item in listed)

    updated = repo.update_label(
        "canal-paula", name="Canal Paula Oficial", color="#00FF00"
    )
    assert updated.name == "Canal Paula Oficial"
    assert updated.color == "#00ff00"
    with pytest.raises(ValueError):
        repo.update_label("nao-existe", name="X")

    video_id = _create_asset(repo, tmp_path, "video-label", tags=["tema:x"])
    image_id = _create_asset(
        repo, tmp_path, "image-label", media_type="image"
    )
    linked = repo.set_asset_labels(video_id, ["canal-paula", "canal-joao"])
    assert sorted(linked.labels) == ["canal-joao", "canal-paula"]
    repo.set_asset_labels(image_id, ["canal-paula"])
    with pytest.raises(ValueError, match="não cadastrada"):
        repo.set_asset_labels(video_id, ["inexistente"])
    linked_again = repo.get_asset(video_id)
    assert linked_again is not None
    assert sorted(linked_again.labels) == ["canal-joao", "canal-paula"]

    by_label = repo.list_assets(labels=["canal-paula"], limit=50)
    assert {item.id for item in by_label} == {video_id, image_id}
    both = repo.list_assets(
        labels=["canal-paula", "canal-joao"], limit=50
    )
    assert [item.id for item in both] == [video_id]
    batch = repo.get_assets_by_ids([video_id, image_id])
    assert batch[video_id].labels == ["canal-joao", "canal-paula"]
    assert batch[image_id].labels == ["canal-paula"]
    assert repo.count_assets(labels=["canal-paula"]) == 2

    batch_result = repo.batch_update_labels(
        [video_id, 9999],
        add_labels=["canal-joao"],
        remove_labels=["canal-joao"],
    )
    assert batch_result.updated == [video_id]
    assert batch_result.missing == [9999]
    counts_by_slug = {
        item.slug: item.asset_count for item in repo.list_labels()
    }
    assert counts_by_slug["canal-paula"] == 2
    assert counts_by_slug["canal-joao"] == 0
    repo.batch_update_labels([video_id], add_labels=["canal-joao"])
    re_fetched = repo.get_asset(video_id)
    assert re_fetched is not None
    assert "canal-joao" in re_fetched.labels

    assert repo.delete_label("canal-joao") is True
    assert repo.delete_label("canal-joao") is False
    current = repo.get_asset(video_id)
    assert current is not None
    assert current.labels == ["canal-paula"]


def test_create_asset_with_labels_and_stats_image(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.create_label("Canal X")
    asset_id = _create_asset(
        repo,
        tmp_path,
        "img-pai",
        media_type="image",
        labels=["canal-x"],
        tags=["tipo:image", "img:png"],
    )
    record = repo.get_asset(asset_id)
    assert record is not None
    assert record.media_type == "image"
    assert record.labels == ["canal-x"]
    stats = repo.get_stats()
    assert stats.by_media_type["image"] == 1
    with pytest.raises(ValueError, match="não cadastrada"):
        _create_asset(
            repo,
            tmp_path,
            "img-invalida",
            media_type="image",
            labels=["inexistente"],
        )


# -- tags por tipo -----------------------------------------------------------


def test_tags_rename_and_delete_are_isolated_by_media_type(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    video_id = _create_asset(
        repo, tmp_path, "tag-video", tags=["tema:ia", "tipo:footage"]
    )
    image_id = _create_asset(
        repo,
        tmp_path,
        "tag-image",
        media_type="image",
        tags=["tema:ia", "tipo:image"],
    )
    sfx_id = _create_asset(
        repo, tmp_path, "tag-sfx", media_type="sfx", tags=["tema:ia"]
    )
    music_id = _create_asset(
        repo, tmp_path, "tag-music", media_type="music", tags=["tema:ia"]
    )

    video_tags = repo.list_tags_by_media_type("video")
    assert {item["tag"] for item in video_tags} == {"tema:ia", "tipo:footage"}
    assert all(item["media_type"] == "video" for item in video_tags)
    all_tags = repo.list_tags_by_media_type()
    assert any(
        item["tag"] == "tema:ia" and item["media_type"] == "image"
        for item in all_tags
    )
    assert all(
        isinstance(item["count"], int) and item["count"] >= 1 for item in all_tags
    )
    with pytest.raises(ValueError):
        repo.list_tags_by_media_type("invalido")  # type: ignore[arg-type]

    updated = repo.rename_tag("tema:ia", "tema:ai", media_type="video")
    assert updated == 1
    video = repo.get_asset(video_id)
    image = repo.get_asset(image_id)
    sfx = repo.get_asset(sfx_id)
    music = repo.get_asset(music_id)
    assert video is not None and "tema:ai" in video.tags and "tema:ia" not in video.tags
    assert image is not None and "tema:ia" in image.tags and "tema:ai" not in image.tags
    assert sfx is not None and "tema:ia" in sfx.tags
    assert music is not None and "tema:ia" in music.tags

    removed_image = repo.delete_tag("tema:ia", media_type="image")
    assert removed_image == 1
    image_after = repo.get_asset(image_id)
    assert image_after is not None and "tema:ia" not in image_after.tags
    removed_all = repo.delete_tag("tema:ia")
    assert removed_all == 2
    sfx_after = repo.get_asset(sfx_id)
    music_after = repo.get_asset(music_id)
    assert sfx_after is not None and "tema:ia" not in sfx_after.tags
    assert music_after is not None and "tema:ia" not in music_after.tags
    assert "tema:ia" not in repo.list_all_tags()
    assert "tema:ai" in repo.list_all_tags()
    assert repo.rename_tag("tema:nao-existe", "tema:x") == 0
    assert repo.delete_tag("tema:nao-existe") == 0


# -- templates HTML ----------------------------------------------------------


def test_html_templates_crud(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    tpl_path = tmp_path / "templates" / "meu.html"
    created = repo.create_html_template(
        "Meu Template",
        file_path=tpl_path,
        description="desc",
        slug="meu-template",
        sample_data={"title": "Lorem", "items": [1, 2]},
        default_duration_sec=6.5,
        tags=["tema:teste"],
        labels=["canal-x"],
        html_content="<html><body><h1>Olá</h1></body></html>",
    )
    assert created.slug == "meu-template"
    assert created.name == "Meu Template"
    assert created.file_path == tpl_path
    assert tpl_path.read_text(encoding="utf-8") == (
        "<html><body><h1>Olá</h1></body></html>"
    )
    assert created.sample_data == {"title": "Lorem", "items": [1, 2]}
    assert created.default_duration_sec == 6.5
    assert created.tags == ["tema:teste"]
    assert created.labels == ["canal-x"]
    with pytest.raises(ValueError):
        repo.create_html_template(
            "Outro", file_path=tmp_path / "outro.html", slug="meu-template"
        )
    with pytest.raises(ValueError):
        repo.create_html_template("   ", file_path=tmp_path / "vazio.html")

    by_slug = repo.get_html_template("meu-template")
    by_id = repo.get_html_template(created.id)
    assert by_slug is not None and by_slug.id == created.id
    assert by_id is not None and by_id.slug == created.slug
    assert repo.get_html_template("nao-existe") is None
    assert [item.slug for item in repo.list_html_templates()] == ["meu-template"]

    updated = repo.update_html_template(
        "meu-template",
        name="Novo Nome",
        description="nova",
        sample_data={"title": "Novo"},
        default_duration_sec=7.0,
        tags=["tema:novo"],
        labels=["canal-y"],
        html_content="<html>novo</html>",
    )
    assert updated.name == "Novo Nome"
    assert updated.description == "nova"
    assert updated.sample_data == {"title": "Novo"}
    assert updated.default_duration_sec == 7.0
    assert updated.tags == ["tema:novo"]
    assert updated.labels == ["canal-y"]
    assert tpl_path.read_text(encoding="utf-8") == "<html>novo</html>"
    with pytest.raises(ValueError):
        repo.update_html_template("nao-existe", name="X")

    html_content_created = repo.create_html_template(
        "Direto HTML",
        html_content="<div>direto</div>",
        templates_dir=tmp_path / "tpl-dir",
    )
    assert html_content_created.file_path.exists()
    assert html_content_created.file_path.read_text(encoding="utf-8") == (
        "<div>direto</div>"
    )
    assert repo.delete_html_template("meu-template") is True
    assert repo.delete_html_template("meu-template") is False
    assert repo.get_html_template("meu-template") is None


# -- receitas ----------------------------------------------------------------


def test_recipes_crud(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    recipe = repo.save_recipe(
        "meu-fluxo",
        "Meu Fluxo",
        "descrição",
        "website",
        {"duration_sec": 8.0, "options": {"page_zoom": 1.1}},
    )
    assert recipe.slug == "meu-fluxo"
    assert recipe.name == "Meu Fluxo"
    assert recipe.description == "descrição"
    assert recipe.target_kind == "website"
    assert recipe.config == {"duration_sec": 8.0, "options": {"page_zoom": 1.1}}
    assert [item.slug for item in repo.list_custom_recipes()] == ["meu-fluxo"]
    updated = repo.save_recipe(
        "meu-fluxo", "Fluxo Atualizado", "", "any", {"duration_sec": 5.0}
    )
    assert updated.name == "Fluxo Atualizado"
    assert updated.config == {"duration_sec": 5.0}
    assert len(repo.list_custom_recipes()) == 1
    with pytest.raises(ValueError):
        repo.save_recipe("", "Vazio", config={})
    with pytest.raises(ValueError):
        repo.save_recipe("x", "X", config={"invalido": object()})
    assert repo.delete_recipe("meu-fluxo") is True
    assert repo.delete_recipe("meu-fluxo") is False
    raw = json.dumps(recipe.config)
    assert "duration_sec" in raw
