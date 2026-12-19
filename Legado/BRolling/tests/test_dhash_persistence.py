"""Testes da Fase 3 v0.4: persistência de dHash e dedupe offline."""

from __future__ import annotations

import io
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

import broll_factory.pipeline.ingest as ingest_module
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetNotFoundError,
    AssetRepository,
    format_dhash,
    parse_dhash,
)
from broll_factory.media.ffmpeg import encode_png_stream
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.maintenance import backfill_dhashes

LEGACY_V03_SCHEMA = """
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
    status TEXT NOT NULL CHECK(status IN ('inbox','approved','rejected')) DEFAULT 'inbox',
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    media_type TEXT NOT NULL DEFAULT 'video',
    description TEXT NOT NULL DEFAULT '',
    lufs REAL,
    peak_db REAL
);
"""


# -- formato ------------------------------------------------------------------------


def test_format_and_parse_dhash_roundtrip() -> None:
    assert format_dhash(0) == "0000000000000000"
    assert format_dhash(0xFFFFFFFFFFFFFFFF) == "ffffffffffffffff"
    assert parse_dhash("ffffffffffffffff") == 0xFFFFFFFFFFFFFFFF
    assert parse_dhash("FFFFFFFFFFFFFFFF") == 0xFFFFFFFFFFFFFFFF
    assert parse_dhash(format_dhash(123456789)) == 123456789


@pytest.mark.parametrize("value", [-1, 1 << 64, True])
def test_format_dhash_out_of_range(value: object) -> None:
    with pytest.raises(ValueError):
        format_dhash(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("raw", ["xyz", "123", "g" * 16, "", "0" * 17])
def test_parse_dhash_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_dhash(raw)


def test_asset_create_dhash_validation(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        AssetCreate(
            file_path=tmp_path / "x.mp4",
            sha256="a" * 64,
            source_type="footage",
            dhash="xyz",
        )
    created = AssetCreate(
        file_path=tmp_path / "x.mp4",
        sha256="a" * 64,
        source_type="footage",
        dhash="FFFFFFFFFFFFFFFF",
    )
    assert created.dhash == "ffffffffffffffff"


# -- migração / repositório -----------------------------------------------------------


def test_migration_from_v03_schema_without_dhash(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(LEGACY_V03_SCHEMA)
        conn.execute(
            "INSERT INTO assets (file_path, sha256, source_type, duration_sec, "
            "width, height, title, created_at, media_type) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(tmp_path / "old.mp4"),
                "b" * 64,
                "footage",
                4.0,
                1920,
                1080,
                "legado",
                "2026-01-01T00:00:00+00:00",
                "video",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    repo = AssetRepository(db_path)
    record = repo.get_by_sha256("b" * 64)
    assert record is not None
    assert record.dhash is None
    assert record.media_type == "video"
    repo.init_schema()  # idempotente


def test_dhash_max_value_roundtrip_without_overflow(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "dhash.db")
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "max.mp4",
            sha256="c" * 64,
            source_type="footage",
            duration_sec=1.0,
            width=1920,
            height=1080,
            dhash=format_dhash(0xFFFFFFFFFFFFFFFF),
        )
    )
    assert record.dhash == "ffffffffffffffff"
    listed = repo.list_dhashes()
    assert listed == [(record.id, 0xFFFFFFFFFFFFFFFF)]

    updated = repo.update_dhash(record.id, "00000000000000FF")
    assert updated.dhash == "00000000000000ff"
    assert repo.list_dhashes() == [(record.id, 0xFF)]

    with pytest.raises(AssetNotFoundError):
        repo.update_dhash(9999, "00000000000000ff")
    with pytest.raises(ValueError):
        repo.update_dhash(record.id, "xyz")


def test_list_dhashes_status_and_media_filters(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "filters.db")

    def make(name: str, sha: str, media_type: str, status: str) -> int:
        record = repo.create_asset(
            AssetCreate(
                file_path=tmp_path / f"{name}.bin",
                sha256=sha,
                source_type=media_type,
                duration_sec=1.0,
                width=0,
                height=0,
                media_type=media_type,  # type: ignore[arg-type]
                dhash="0000000000000001",
            )
        )
        if status != "inbox":
            repo.set_status(record.id, status)  # type: ignore[arg-type]
        return record.id

    video_inbox = make("v1", "a" * 64, "video", "inbox")
    video_rejected = make("v2", "b" * 64, "video", "rejected")
    make("s1", "c" * 64, "sfx", "approved")

    assert repo.list_dhashes() == [(video_inbox, 1)]
    assert repo.list_dhashes(statuses=("inbox", "approved", "rejected")) == [
        (video_inbox, 1),
        (video_rejected, 1),
    ]
    assert repo.list_dhashes(media_type="sfx") == [
        (repo.list_assets(media_type="sfx")[0].id, 1)
    ]


# -- dedupe offline na ingestão ----------------------------------------------------------


def _write_solid_video(path: Path, color: tuple[int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)

    def frames() -> Iterator[bytes]:
        buffer = io.BytesIO()
        Image.new("RGB", (320, 180), color).save(buffer, format="PNG")
        frame = buffer.getvalue()
        for _index in range(10):
            yield frame

    encode_png_stream(frames(), path, fps=10, encoder="libx264")
    return path


def _fake_download_by_url(url: str, output_dir: Path, **kwargs: object) -> Path:
    _ = kwargs
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    # Vermelhos quase idênticos: sha256 distinto, mesma imagem visual (dhash 0).
    color = (255, 0, 0) if "v1" in url else (254, 0, 0)
    target = target_dir / "downloaded.mp4"
    return _write_solid_video(target, color)


def test_pipeline_dedupes_by_dhash_without_embedder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    repo = AssetRepository(settings)
    monkeypatch.setattr(ingest_module, "download_video_section", _fake_download_by_url)
    pipeline = IngestPipeline(settings, repo, embedder=None)

    first = pipeline.ingest_url("https://youtube.com/watch?v=v1")
    second = pipeline.ingest_url("https://youtube.com/watch?v=v2")
    assert first[0].dhash is not None
    assert second[0].id == first[0].id
    assert len(repo.list_assets()) == 1

    # Opt-out explícito: novo asset é criado.
    third = pipeline.ingest_url(
        "https://youtube.com/watch?v=v2", max_dhash_distance=None
    )
    assert third[0].id != first[0].id
    assert len(repo.list_assets()) == 2


def test_pipeline_max_dhash_distance_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    repo = AssetRepository(settings)
    called = {"value": False}

    def counting_download(url: str, output_dir: Path, **kwargs: object) -> Path:
        _ = kwargs
        called["value"] = True
        return Path(output_dir) / "x.mp4"

    monkeypatch.setattr(ingest_module, "download_video_section", counting_download)
    pipeline = IngestPipeline(settings, repo, embedder=None)
    with pytest.raises(ValueError):
        pipeline.ingest_url(
            "https://youtube.com/watch?v=x", max_dhash_distance=-1
        )
    assert called["value"] is False


# -- backfill --------------------------------------------------------------------------------


def _checker_thumb(path: Path) -> Path:
    array = np.zeros((64, 64, 3), dtype=np.uint8)
    yy, xx = np.mgrid[0:64, 0:64]
    array[((xx // 8 + yy // 8) % 2) == 0] = [220, 30, 30]
    Image.fromarray(array).save(path, format="PNG")
    return path


def test_backfill_dhashes(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "backfill.db")
    thumb = _checker_thumb(tmp_path / "checker.png")
    pending = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "pending.mp4",
            sha256="a" * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=1.0,
            width=1920,
            height=1080,
        )
    )
    already = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "already.mp4",
            sha256="b" * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=1.0,
            width=1920,
            height=1080,
            dhash="0000000000000001",
        )
    )
    repo.set_status(already.id, "approved")
    broken = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "broken.mp4",
            sha256="c" * 64,
            thumb_path=tmp_path / "missing.png",
            source_type="footage",
            duration_sec=1.0,
            width=1920,
            height=1080,
        )
    )

    report = backfill_dhashes(repo)
    assert report.updated == 1
    assert report.skipped == 1
    assert [asset_id for asset_id, _msg in report.errors] == [broken.id]

    refreshed = repo.get_asset(pending.id)
    assert refreshed is not None
    assert refreshed.dhash is not None
    assert len(refreshed.dhash) == 16

    second = backfill_dhashes(repo)
    assert second.updated == 0
    assert second.skipped == 2
