"""Testes da Fase 5 v0.5: MCP de música/stats, gc music_dir e CLI v0.5."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from PIL import Image

import vf_vault.cli as cli_module
from vf_vault.cli import main
from vf_vault.config import Settings
from vf_vault.db import AssetCreate, AssetRepository
from vf_vault.mcp_server import (
    configure_mcp,
    export_timeline_plan_json,
    get_library_stats,
    ingest_music,
    mark_music_used,
    search_music,
)
from vf_vault.media.music_synth import synthesize_music
from vf_vault.pipeline.ingest import IngestPipeline
from vf_vault.pipeline.maintenance import garbage_collect
from vf_vault.pipeline.music import MusicIngestPipeline
from vf_vault.search.embedder import SemanticSearchEngine


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _video_asset(
    repo: AssetRepository, tmp_path: Path, engine: SemanticSearchEngine
) -> int:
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
            title="red video",
        ),
        tags=["tipo:tweet"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    return record.id


SRT_ONE = "1\n00:00:01,000 --> 00:00:03,500\nred car driving\n"


# -- gc em music_dir ------------------------------------------------------------------


def test_garbage_collect_music_dir(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    seeded = MusicIngestPipeline(settings, repo, None).seed_starter_pack(
        auto_approve=True
    )
    assert settings.music_dir is not None
    orphan = settings.music_dir / "orphan.flac"
    orphan.write_bytes(b"orphan")

    dry = garbage_collect(settings, repo, dry_run=True)
    assert str(orphan) in dry.orphan_music_files
    assert orphan.exists()

    applied = garbage_collect(settings, repo, dry_run=False)
    assert str(orphan) in applied.orphan_music_files
    assert not orphan.exists()
    for record in seeded:
        assert Path(record.file_path).exists()


def test_garbage_collect_missing_music_dir(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        music_dir=tmp_path / "absent-music",
        video_encoder="libx264",
    )
    repo = AssetRepository(settings)
    report = garbage_collect(settings, repo, dry_run=True)
    assert report.orphan_music_files == []


# -- MCP -------------------------------------------------------------------------------


def _configure_mcp(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, SemanticSearchEngine]:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, FakePipeline(repo)),
        embedder=FakeEmbedder(),
        music_pipeline=MusicIngestPipeline(settings, repo, FakeEmbedder()),
    )
    return settings, repo, engine


def test_mcp_music_tools(tmp_path: Path) -> None:
    _settings_obj, repo, engine = _configure_mcp(tmp_path)
    seeded = MusicIngestPipeline(_settings_obj, repo, FakeEmbedder()).seed_starter_pack(
        auto_approve=True
    )
    tech = next(r for r in seeded if "music:tech" in r.tags)
    video_id = _video_asset(repo, tmp_path, engine)

    hits = search_music("tech")
    assert hits and int(str(hits[0]["id"])) == tech.id

    with pytest.raises(ValueError):
        mark_music_used(video_id)
    used = mark_music_used(tech.id)
    assert used["id"] == tech.id
    assert used["media_type"] == "music"
    assert used["use_count"] == 1

    stats = get_library_stats()
    assert int(str(stats["total_assets"])) >= 5
    assert cast(dict[str, int], stats["by_media_type"])["music"] == 4


def test_mcp_ingest_music_and_export_with_music(
    tmp_path: Path,
) -> None:
    settings, repo, engine = _configure_mcp(tmp_path)
    video_id = _video_asset(repo, tmp_path, engine)
    _ = video_id
    MusicIngestPipeline(settings, repo, FakeEmbedder()).seed_starter_pack(
        auto_approve=True
    )

    source = synthesize_music(
        "tech-pulse", tmp_path / "extra-bed.wav", duration_sec=8.0, seed=99
    )
    ingested = ingest_music(str(source), auto_approve=True)
    assert ingested["media_type"] == "music"

    out = tmp_path / "timeline.json"
    summary = export_timeline_plan_json(
        SRT_ONE, str(out), include_music=True, music_query="tech"
    )
    assert out.exists()
    assert summary["matched_count"] == 1
    assert summary["music_count"] == 1
    content = json.loads(out.read_text(encoding="utf-8"))
    assert len(content["music"]) == 1
    music_path = Path(str(content["music"][0]["file_path"]))
    assert music_path.is_file()


# -- CLI -----------------------------------------------------------------------------------


def test_cli_seed_and_search_music(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = str(tmp_path / "data")
    code = main(["seed-music", "--no-embed", "--json", "--data-dir", data_dir])
    assert code == 0
    records = json.loads(capsys.readouterr().out)
    assert len(records) == 4
    assert all(record["media_type"] == "music" for record in records)

    again = main(["seed-music", "--no-embed", "--json", "--data-dir", data_dir])
    assert again == 0
    records2 = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in records2] == [r["id"] for r in records]

    search_code = main(
        [
            "search-music",
            "tech",
            "--no-embed",
            "--json",
            "--data-dir",
            data_dir,
        ]
    )
    assert search_code == 0
    hits = json.loads(capsys.readouterr().out)
    assert hits and "music:tech" in hits[0]["asset"]["tags"]

    bad_range = main(
        [
            "search-music",
            "tech",
            "--no-embed",
            "--min-bpm",
            "140",
            "--max-bpm",
            "100",
            "--data-dir",
            data_dir,
        ]
    )
    assert bad_range == 2
    capsys.readouterr()


def test_cli_ingest_music_file_and_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = str(tmp_path / "data")
    source = synthesize_music("calm-ambient", tmp_path / "ambient-bed.wav")
    code = main(
        [
            "ingest-music",
            str(source),
            "--bpm",
            "82",
            "--key",
            "C",
            "--approve",
            "--no-embed",
            "--data-dir",
            data_dir,
        ]
    )
    assert code == 0
    assert "#" in capsys.readouterr().out

    missing = main(
        ["ingest-music", str(tmp_path / "absent.wav"), "--data-dir", data_dir]
    )
    assert missing == 1
    assert "não encontrada" in capsys.readouterr().err


def test_cli_stats_and_export_fcpxml_include_music(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    _video_asset(repo, tmp_path, engine)
    MusicIngestPipeline(settings, repo, FakeEmbedder()).seed_starter_pack(
        auto_approve=True
    )
    monkeypatch.setattr(
        cli_module, "SiglipEmbedder", lambda _settings=None: FakeEmbedder()
    )

    stats_code = main(["stats", "--json", "--data-dir", str(tmp_path / "data")])
    assert stats_code == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["total_assets"] >= 5
    assert stats["by_media_type"]["music"] == 4

    srt_path = tmp_path / "roteiro.srt"
    srt_path.write_text(SRT_ONE, encoding="utf-8")
    out_path = tmp_path / "timeline.json"
    export_code = main(
        [
            "export-plan-json",
            "--srt",
            str(srt_path),
            "--out",
            str(out_path),
            "--include-music",
            "--music-query",
            "tech",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert export_code == 0
    content = json.loads(out_path.read_text(encoding="utf-8"))
    assert len(content["music"]) == 1
    assert content["music"][0]["file_path"]
