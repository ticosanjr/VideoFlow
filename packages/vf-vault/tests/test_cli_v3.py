"""Testes da Fase 5 v0.3: gc em sfx_dir e CLI de SFX/export."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from conftest import FakeEmbedder
from PIL import Image

import vf_vault.cli as cli_module
from vf_vault.cli import main
from vf_vault.config import Settings
from vf_vault.db import AssetCreate, AssetRepository
from vf_vault.media.sfx_synth import synthesize_sfx
from vf_vault.pipeline.maintenance import garbage_collect
from vf_vault.pipeline.sfx import SfxIngestPipeline
from vf_vault.search.embedder import SemanticSearchEngine


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _seeded_video(repo: AssetRepository, tmp_path: Path) -> int:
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
    return record.id


# -- gc em sfx_dir -------------------------------------------------------------------


def test_garbage_collect_sfx_dir_dry_and_apply(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = SfxIngestPipeline(settings, repo, None)
    seeded = pipeline.seed_starter_pack(auto_approve=True)
    assert settings.sfx_dir is not None
    orphan = settings.sfx_dir / "orphan.wav"
    orphan.write_bytes(b"orphan")

    dry = garbage_collect(settings, repo, dry_run=True)
    assert str(orphan) in dry.orphan_sfx_files
    assert orphan.exists()

    applied = garbage_collect(settings, repo, dry_run=False)
    assert str(orphan) in applied.orphan_sfx_files
    assert not orphan.exists()
    for record in seeded:
        assert Path(record.file_path).exists()


def test_garbage_collect_missing_sfx_dir_is_empty(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        sfx_dir=tmp_path / "does-not-exist-sfx",
        video_encoder="libx264",
    )
    repo = AssetRepository(settings)
    report = garbage_collect(settings, repo, dry_run=True)
    assert report.orphan_sfx_files == []


# -- seed / ingest / search ------------------------------------------------------------


def test_cli_seed_sfx_no_embed_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = str(tmp_path / "data")
    code = main(["seed-sfx", "--no-embed", "--json", "--data-dir", data_dir])
    assert code == 0
    records = json.loads(capsys.readouterr().out)
    assert len(records) == 8
    assert all(record["media_type"] == "sfx" for record in records)

    again = main(["seed-sfx", "--no-embed", "--json", "--data-dir", data_dir])
    assert again == 0
    records2 = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in records2] == [r["id"] for r in records]


def test_cli_ingest_sfx_file_and_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = str(tmp_path / "data")
    source = synthesize_sfx("whoosh", tmp_path / "whoosh-extra.wav")
    code = main(
        [
            "ingest-sfx",
            str(source),
            "--approve",
            "--no-embed",
            "--data-dir",
            data_dir,
        ]
    )
    assert code == 0
    assert "#" in capsys.readouterr().out

    folder = tmp_path / "folder"
    folder.mkdir()
    synthesize_sfx("click", folder / "click.wav")
    (folder / "broken.wav").write_bytes(b"corrompido")
    folder_code = main(
        ["ingest-sfx", str(folder), "--no-embed", "--data-dir", data_dir]
    )
    assert folder_code == 2
    captured = capsys.readouterr()
    assert "broken.wav" in captured.err

    missing = main(
        ["ingest-sfx", str(tmp_path / "absent.wav"), "--data-dir", data_dir]
    )
    assert missing == 1
    assert "não encontrada" in capsys.readouterr().err


def test_cli_search_sfx_lexical(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    SfxIngestPipeline(settings, repo, None).seed_starter_pack(auto_approve=True)

    code = main(
        [
            "search-sfx",
            "whoosh",
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    hits = json.loads(capsys.readouterr().out)
    assert hits
    assert "sfx:whoosh" in hits[0]["asset"]["tags"]


# -- export / match --no-sfx / mcp-config -----------------------------------------------


def test_cli_export_plan_json_and_no_sfx_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    video_id = _seeded_video(repo, tmp_path)
    engine.index_asset(video_id)
    SfxIngestPipeline(settings, repo, FakeEmbedder()).seed_starter_pack(
        auto_approve=True
    )
    monkeypatch.setattr(
        cli_module, "SiglipEmbedder", lambda _settings=None: FakeEmbedder()
    )
    srt_path = tmp_path / "roteiro.srt"
    srt_path.write_text(
        "1\n00:00:01,000 --> 00:00:03,500\nred car driving\n", encoding="utf-8"
    )
    out_path = tmp_path / "timeline.json"
    code = main(
        [
            "export-plan-json",
            "--srt",
            str(srt_path),
            "--out",
            str(out_path),
            "--project-name",
            "CLI Test",
            "--aspect-preset",
            "portrait_9_16",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    content = json.loads(out_path.read_text(encoding="utf-8"))
    assert content["kind"] == "kdenlive_plan_draft"
    assert content["project_name"] == "CLI Test"
    assert content["aspect_preset"] == "portrait_9_16"
    assert len(content["brolls"]) == 1
    assert len(content["sfx"]) == 1

    bad_fps = main(
        [
            "export-plan-json",
            "--srt",
            str(srt_path),
            "--out",
            str(tmp_path / "bad.json"),
            "--fps",
            "45",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert bad_fps == 1
    assert "Traceback" not in capsys.readouterr().err

    missing = main(
        [
            "export-plan-json",
            "--srt",
            str(tmp_path / "missing.srt"),
            "--out",
            str(tmp_path / "x.json"),
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert missing == 1

    plan_out = tmp_path / "plan.json"
    no_sfx_code = main(
        [
            "match-script",
            "--srt",
            str(srt_path),
            "--out",
            str(plan_out),
            "--no-sfx",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert no_sfx_code == 0
    plan = json.loads(plan_out.read_text(encoding="utf-8"))
    assert plan["sfx_suggestions"] == []


def test_cli_mcp_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["mcp-config", "--project-dir", str(tmp_path)])
    assert code == 0
    raw = capsys.readouterr().out
    assert "vf-vault" in raw
    config = json.loads(raw)
    server = config["mcpServers"]["vf-vault"]
    assert server["command"].endswith("vf-vault.bat")
    assert server["args"] == ["mcp"]
    assert server["cwd"] == str(tmp_path.resolve())

    capsys.readouterr()
    code2 = main(
        ["mcp-config", "--project-dir", str(tmp_path), "--use-python"]
    )
    assert code2 == 0
    config2 = json.loads(capsys.readouterr().out)
    server2 = config2["mcpServers"]["vf-vault"]
    assert server2["command"] == sys.executable
    assert "-m" in server2["args"]
