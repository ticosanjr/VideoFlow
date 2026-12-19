"""Testes da Fase 6 v0.2: manutenção do banco e CLI v2."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

import pytest
from conftest import FakeEmbedder
from PIL import Image

import broll_factory.cli as cli_module
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.extractors.video import DiscoveredVideo
from broll_factory.pipeline.maintenance import (
    backup_database,
    garbage_collect,
    reindex_embeddings,
)
from broll_factory.render.renderer import HeadlineCardPayload, QuoteCardPayload
from broll_factory.search.embedder import SemanticSearchEngine


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    sha_char: str,
    *,
    status: str = "inbox",
    thumb_exists: bool = True,
    file_exists: bool = True,
) -> int:
    thumb = tmp_path / f"{name}.png"
    if thumb_exists:
        Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb, format="PNG")
    media = tmp_path / f"{name}.mp4"
    if file_exists:
        media.write_bytes(b"media-" + name.encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=media,
            sha256=sha_char * 64,
            thumb_path=thumb if thumb_exists else tmp_path / f"{name}-missing.png",
            source_type="footage",
            duration_sec=1.0,
            width=320,
            height=180,
            title=name,
        ),
        tags=["tipo:footage"],
    )
    if status != "inbox":
        repo.set_status(record.id, status)  # type: ignore[arg-type]
    return record.id


# -- reindex -------------------------------------------------------------------


def test_reindex_incremental_force_and_errors(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    indexed = _asset(repo, tmp_path, "indexed", "a")
    engine.index_asset(indexed)
    _asset(repo, tmp_path, "missing", "b", status="approved")
    wrong_model = _asset(repo, tmp_path, "wrong", "c")
    repo.upsert_embedding(wrong_model, "other-model", b"\x00\x00\x80\x3f" * 8, dim=8)
    broken = _asset(repo, tmp_path, "broken", "d", thumb_exists=False)
    rejected = _asset(repo, tmp_path, "rejected", "e", status="rejected")

    report = reindex_embeddings(repo, engine)
    assert report.indexed == 2
    assert report.skipped == 1
    assert [asset_id for asset_id, _msg in report.errors] == [broken]
    assert rejected not in [asset_id for asset_id, _msg in report.errors]
    assert repo.get_by_sha256("e" * 64) is not None

    forced = reindex_embeddings(repo, engine, force=True)
    assert forced.indexed == 3
    assert forced.skipped == 0
    assert [asset_id for asset_id, _msg in forced.errors] == [broken]


# -- gc ------------------------------------------------------------------------


def test_garbage_collect_dry_run_and_apply(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    good = _asset(repo, tmp_path, "good", "a")
    orphan_row = _asset(repo, tmp_path, "orphanrow", "b", file_exists=False)
    good_record = repo.get_asset(good)
    assert good_record is not None
    orphan_row_record = repo.get_asset(orphan_row)
    assert orphan_row_record is not None

    assert settings.media_dir is not None and settings.thumb_dir is not None
    assert settings.tmp_dir is not None
    orphan_media = settings.media_dir / "orphan-extra.mp4"
    orphan_media.write_bytes(b"orphan")
    orphan_thumb = settings.thumb_dir / "orphan-extra.png"
    orphan_thumb.write_bytes(b"orphan")
    tmp_file = settings.tmp_dir / "leftover.tmp"
    tmp_file.write_bytes(b"tmp")
    old_ts = time.time() - 7200.0
    os.utime(tmp_file, (old_ts, old_ts))

    dry = garbage_collect(settings, repo, dry_run=True)
    assert dry.dry_run is True
    assert dry.orphan_db_rows == [orphan_row]
    assert str(orphan_media) in dry.orphan_media_files
    assert str(orphan_thumb) in dry.orphan_thumb_files
    assert dry.tmp_files_removed == 0
    assert orphan_media.exists() and orphan_thumb.exists() and tmp_file.exists()
    assert repo.get_asset(orphan_row) is not None

    applied = garbage_collect(settings, repo, dry_run=False)
    assert applied.dry_run is False
    assert applied.tmp_files_removed >= 1
    assert repo.get_asset(orphan_row) is None
    assert repo.get_asset(good) is not None
    assert not orphan_media.exists()
    assert not orphan_thumb.exists()
    assert not tmp_file.exists()
    assert Path(good_record.file_path).exists()


# -- backup ----------------------------------------------------------------------


def test_backup_database_roundtrip_and_guards(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    asset_id = _asset(repo, tmp_path, "backed", "a")
    assert settings.db_path is not None
    dest = tmp_path / "backups" / "copy.db"
    result = backup_database(settings.db_path, dest)
    assert result == dest
    assert dest.exists()

    backup_repo = AssetRepository(dest)
    assert backup_repo.get_asset(asset_id) is not None

    conn = sqlite3.connect(str(dest))
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
    finally:
        conn.close()
    assert row is not None and row[0] == "ok"

    with pytest.raises(ValueError):
        backup_database(settings.db_path, settings.db_path)
    with pytest.raises(FileNotFoundError):
        backup_database(tmp_path / "absent.db", tmp_path / "x.db")


# -- CLI -------------------------------------------------------------------------


def test_cli_doctor_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["doctor", "--data-dir", str(tmp_path / "data"), "--json"])
    assert code in (0, 1)
    payload = json.loads(capsys.readouterr().out)
    assert "checks" in payload
    assert any(check["name"] == "sqlite_db" for check in payload["checks"])


def test_cli_doctor_fail_exit_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("YTDLP_COOKIES_FILE", str(tmp_path / "missing-cookies.txt"))
    code = main(["doctor", "--data-dir", str(tmp_path / "data"), "--json"])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_cli_discover_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, object] = {}

    def fake_search(query: str, **kwargs: object) -> list[DiscoveredVideo]:
        captured["query"] = query
        captured["kwargs"] = kwargs
        return [
            DiscoveredVideo(
                url="https://www.youtube.com/watch?v=abc",
                title="Video Descoberto",
                duration_sec=600.0,
                channel="Canal X",
            )
        ]

    monkeypatch.setattr(cli_module, "search_youtube_urls", fake_search)
    code = main(
        [
            "discover",
            "cinematic broll",
            "--max-results",
            "3",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["title"] == "Video Descoberto"
    assert captured["query"] == "cinematic broll"


def test_cli_render_headline_and_quote(tmp_path: Path) -> None:
    headline_path = tmp_path / "headline.json"
    headline_path.write_text(
        HeadlineCardPayload(
            source_name="Tech Daily",
            headline="Manchete via CLI v2",
            subtitle="detalhes",
        ).model_dump_json(),
        encoding="utf-8",
    )
    headline_out = tmp_path / "headline.mp4"
    assert (
        main(
            [
                "render-headline",
                "--json",
                str(headline_path),
                "--out",
                str(headline_out),
                "--duration",
                "0.1",
                "--data-dir",
                str(tmp_path / "data"),
            ]
        )
        == 0
    )
    assert headline_out.exists()

    quote_path = tmp_path / "quote.json"
    quote_path.write_text(
        QuoteCardPayload(quote="Citação via CLI", author="Autora").model_dump_json(),
        encoding="utf-8",
    )
    quote_out = tmp_path / "quote.mp4"
    assert (
        main(
            [
                "render-quote",
                "--json",
                str(quote_path),
                "--out",
                str(quote_out),
                "--duration",
                "0.1",
                "--data-dir",
                str(tmp_path / "data"),
            ]
        )
        == 0
    )
    assert quote_out.exists()


def test_cli_reindex_gc_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data"
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    asset_id = _asset(repo, tmp_path, "cliasset", "a")
    _ = asset_id
    monkeypatch.setattr(
        cli_module, "SiglipEmbedder", lambda _settings=None: FakeEmbedder()
    )

    assert main(["reindex", "--data-dir", str(data_dir)]) == 0
    out = capsys.readouterr().out
    assert "indexed: 1" in out

    assert settings.tmp_dir is not None
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    leftover = settings.tmp_dir / "cli-leftover.tmp"
    leftover.write_bytes(b"x")
    old_ts = time.time() - 7200.0
    os.utime(leftover, (old_ts, old_ts))
    assert main(["gc", "--data-dir", str(data_dir)]) == 0
    capsys.readouterr()
    assert leftover.exists()
    assert main(["gc", "--apply", "--data-dir", str(data_dir)]) == 0
    capsys.readouterr()
    assert not leftover.exists()

    backup_out = tmp_path / "cli-backup.db"
    assert (
        main(["backup", "--out", str(backup_out), "--data-dir", str(data_dir)]) == 0
    )
    assert backup_out.exists()


def test_cli_match_script_and_search_hybrid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data"
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    thumb = tmp_path / "red.png"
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
        ),
        tags=["ent:ana", "tipo:footage"],
    )
    repo.set_status(record.id, "approved")
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    engine.index_asset(record.id)
    monkeypatch.setattr(
        cli_module, "SiglipEmbedder", lambda _settings=None: FakeEmbedder()
    )

    search_code = main(
        [
            "search",
            "red",
            "--prefer-tag",
            "ent:ana",
            "--min-score",
            "0.22",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert search_code == 0
    hits = json.loads(capsys.readouterr().out)
    assert hits[0]["asset_id"] == record.id

    srt_path = tmp_path / "roteiro.srt"
    srt_path.write_text(
        "1\n00:00:01,000 --> 00:00:03,500\nred car driving\n",
        encoding="utf-8",
    )
    plan_out = tmp_path / "plan.json"
    match_code = main(
        [
            "match-script",
            "--srt",
            str(srt_path),
            "--out",
            str(plan_out),
            "--data-dir",
            str(data_dir),
        ]
    )
    assert match_code == 0
    plan = json.loads(plan_out.read_text(encoding="utf-8"))
    assert plan["matched_count"] == 1
    capsys.readouterr()

    missing_code = main(
        [
            "match-script",
            "--srt",
            str(tmp_path / "missing.srt"),
            "--data-dir",
            str(data_dir),
        ]
    )
    assert missing_code == 1
    assert "Traceback" not in capsys.readouterr().err
