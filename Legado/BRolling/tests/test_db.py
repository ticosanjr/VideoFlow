"""Testes da Fase 1: Settings fail-closed e camada SQLite."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetNotFoundError,
    AssetRepository,
    DuplicateAssetError,
    normalize_tag,
)


def _payload(file_path: Path, sha256: str = "a" * 64, **overrides: object) -> AssetCreate:
    data: dict[str, object] = {
        "file_path": file_path,
        "sha256": sha256,
        "source_type": "footage",
        "duration_sec": 5.0,
        "width": 1920,
        "height": 1080,
    }
    data.update(overrides)
    return AssetCreate(**data)  # type: ignore[arg-type]


@pytest.fixture()
def repo(tmp_path: Path) -> AssetRepository:
    repository = AssetRepository(tmp_path / "test.db")
    repository.init_schema()
    return repository


# -- config ---------------------------------------------------------------


def test_settings_defaults_derived_from_data_dir(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    assert settings.db_path == tmp_path / "data" / "broll.db"
    assert settings.media_dir == tmp_path / "data" / "media"
    assert settings.thumb_dir == tmp_path / "data" / "thumbs"
    assert settings.tmp_dir == tmp_path / "data" / "tmp"
    assert settings.video_encoder == "auto"
    assert settings.tweet_provider == "auto"
    assert settings.embed_model_id == "google/siglip-base-patch16-256-multilingual"
    assert settings.api_host == "127.0.0.1"
    assert settings.api_port == 64011


def test_settings_fail_closed_without_key() -> None:
    with pytest.raises(ValidationError):
        Settings(tweet_provider="twitterapi_io", twitterapi_io_key=None)
    with pytest.raises(ValidationError):
        Settings(tweet_provider="twitterapi_io", twitterapi_io_key="  ")


def test_settings_fail_closed_invalid_port() -> None:
    with pytest.raises(ValidationError):
        Settings(api_port=0)
    with pytest.raises(ValidationError):
        Settings(api_port=70000)


def test_settings_ensure_dirs(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    settings.ensure_dirs()
    assert (tmp_path / "data" / "media").is_dir()
    assert (tmp_path / "data" / "thumbs").is_dir()
    assert (tmp_path / "data" / "tmp").is_dir()


# -- tags ------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ["ent:sam-altman", "tipo:footage", "tema:tech", "uso:fullscreen", "uso:alpha"],
)
def test_normalize_tag_valid(raw: str) -> None:
    assert normalize_tag(raw) == raw


@pytest.mark.parametrize(
    "raw",
    [
        "Sam Altman",
        "sam-altman",
        "foo:bar",
        "ent:",
        "ent:-bad",
        "ent:bad-",
        "ent:bad_slug",
        "ent:Bad Slug",
        "ent:two:colons",
        "",
    ],
)
def test_normalize_tag_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_tag(raw)


# -- schema / CRUD ---------------------------------------------------------


def test_schema_tables_exist(repo: AssetRepository) -> None:
    conn = sqlite3.connect(str(repo.db_path))
    try:
        names = {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    finally:
        conn.close()
    assert {"assets", "tags", "asset_tags", "embeddings"} <= names


def test_create_and_get_asset(repo: AssetRepository, tmp_path: Path) -> None:
    created = repo.create_asset(
        _payload(tmp_path / "a.mp4"), tags=["ent:sam-altman", "tipo:footage"]
    )
    assert created.id >= 1
    assert created.status == "inbox"
    assert created.file_path == tmp_path / "a.mp4"
    assert set(created.tags) == {"ent:sam-altman", "tipo:footage"}

    fetched = repo.get_asset(created.id)
    assert fetched is not None
    assert fetched.sha256 == "a" * 64
    assert repo.get_by_sha256("a" * 64) is not None
    assert repo.get_by_sha256("b" * 64) is None
    assert repo.get_asset(9999) is None


def test_create_duplicate_sha_or_path_raises(repo: AssetRepository, tmp_path: Path) -> None:
    repo.create_asset(_payload(tmp_path / "a.mp4", sha256="a" * 64))
    with pytest.raises(DuplicateAssetError):
        repo.create_asset(_payload(tmp_path / "other.mp4", sha256="a" * 64))
    with pytest.raises(DuplicateAssetError):
        repo.create_asset(_payload(tmp_path / "a.mp4", sha256="b" * 64))


def test_create_with_invalid_tag_raises_before_insert(
    repo: AssetRepository, tmp_path: Path
) -> None:
    with pytest.raises(ValueError):
        repo.create_asset(_payload(tmp_path / "a.mp4"), tags=["sem-prefixo"])
    assert repo.list_assets() == []


def test_status_lifecycle_and_not_found(repo: AssetRepository, tmp_path: Path) -> None:
    created = repo.create_asset(_payload(tmp_path / "a.mp4"))
    assert repo.set_status(created.id, "approved").status == "approved"
    assert repo.set_status(created.id, "rejected").status == "rejected"
    assert repo.set_status(created.id, "inbox").status == "inbox"
    with pytest.raises(AssetNotFoundError):
        repo.set_status(4242, "approved")


def test_replace_tags(repo: AssetRepository, tmp_path: Path) -> None:
    created = repo.create_asset(
        _payload(tmp_path / "a.mp4"), tags=["ent:velho", "tipo:footage"]
    )
    replaced = repo.replace_tags(created.id, ["ent:novo", "tema:tech"])
    assert set(replaced.tags) == {"ent:novo", "tema:tech"}
    assert repo.replace_tags(created.id, []).tags == []
    with pytest.raises(AssetNotFoundError):
        repo.replace_tags(4242, ["ent:novo"])
    with pytest.raises(ValueError):
        repo.replace_tags(created.id, ["invalido"])


def test_list_assets_filters(repo: AssetRepository, tmp_path: Path) -> None:
    first = repo.create_asset(
        _payload(tmp_path / "a.mp4", sha256="a" * 64),
        tags=["ent:sam-altman", "tipo:footage"],
    )
    repo.create_asset(
        _payload(tmp_path / "b.mp4", sha256="b" * 64),
        tags=["ent:outra-pessoa", "tipo:tweet"],
    )
    repo.set_status(first.id, "approved")

    assert len(repo.list_assets()) == 2
    assert [a.id for a in repo.list_assets(status="approved")] == [first.id]
    assert len(repo.list_assets(tags=["ent:sam-altman"])) == 1
    assert repo.list_assets(tags=["ent:sam-altman", "tipo:tweet"]) == []
    assert len(repo.list_assets(limit=1, offset=1)) == 1
    with pytest.raises(ValueError):
        repo.list_assets(tags=["invalida"])


def test_mark_used_increments_and_sets_last_used(
    repo: AssetRepository, tmp_path: Path
) -> None:
    created = repo.create_asset(_payload(tmp_path / "a.mp4"))
    when = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    used = repo.mark_used(created.id, used_at=when)
    assert used.use_count == 1
    assert used.last_used_at == when
    assert repo.mark_used(created.id, used_at=when).use_count == 2
    with pytest.raises(AssetNotFoundError):
        repo.mark_used(4242)


def test_upsert_and_load_embeddings(repo: AssetRepository, tmp_path: Path) -> None:
    created = repo.create_asset(_payload(tmp_path / "a.mp4"), tags=["tipo:footage"])
    other = repo.create_asset(
        _payload(tmp_path / "b.mp4", sha256="b" * 64), tags=["tipo:footage"]
    )
    repo.upsert_embedding(created.id, "model-x", b"\x00\x01\x02\x03", dim=2)
    repo.upsert_embedding(other.id, "model-x", b"\x04\x05\x06\x07", dim=2)
    # upsert substitui o vetor do mesmo asset
    repo.upsert_embedding(created.id, "model-y", b"\x09\x09\x09\x09", dim=2)

    # padrão: apenas approved
    assert repo.load_embeddings() == []
    repo.set_status(created.id, "approved")
    rows = repo.load_embeddings()
    assert len(rows) == 1
    assert rows[0].asset_id == created.id
    assert rows[0].model_id == "model-y"
    assert rows[0].dim == 2
    assert rows[0].vector == b"\x09\x09\x09\x09"

    by_tag = repo.load_embeddings(status=None, tags=["tipo:footage"])
    assert len(by_tag) == 2

    with pytest.raises(AssetNotFoundError):
        repo.upsert_embedding(4242, "model-x", b"\x00", dim=1)


def test_delete_asset_cascades(repo: AssetRepository, tmp_path: Path) -> None:
    created = repo.create_asset(_payload(tmp_path / "a.mp4"), tags=["ent:alguem"])
    repo.set_status(created.id, "approved")
    repo.upsert_embedding(created.id, "model-x", b"\x00\x01", dim=1)
    assert repo.delete_asset(created.id) is True
    assert repo.delete_asset(created.id) is False
    assert repo.get_asset(created.id) is None
    assert repo.load_embeddings(status=None) == []


def test_repository_accepts_settings(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    repository = AssetRepository(settings)
    created = repository.create_asset(_payload(tmp_path / "a.mp4"))
    assert repository.get_asset(created.id) is not None
    assert (tmp_path / "data" / "broll.db").exists()
