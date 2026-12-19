"""Testes da Fase 7: CLI unificada (parsing, exit codes, subcomandos)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import FakeEmbedder
from conftest import FakePipeline as ConftestFakePipeline
from PIL import Image

import broll_factory.cli as cli_module
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.extractors.tweet import TweetData
from broll_factory.search.embedder import SemanticSearchEngine

ALL_COMMANDS = [
    ["--help"],
    ["init", "--help"],
    ["ingest", "--help"],
    ["slice-entity", "--help"],
    ["render-tweet", "--help"],
    ["render-site", "--help"],
    ["search", "--help"],
    ["serve", "--help"],
    ["mcp", "--help"],
]


@pytest.mark.parametrize("argv", ALL_COMMANDS)
def test_help_all_subcommands(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(argv)
    assert exc_info.value.code == 0
    assert capsys.readouterr().out


def test_init_creates_schema(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data_dir = tmp_path / "data"
    assert main(["init", "--data-dir", str(data_dir)]) == 0
    assert (data_dir / "broll.db").exists()
    assert (data_dir / "media").is_dir()

    out = capsys.readouterr().out
    assert "broll.db" in out

    assert main(["init", "--data-dir", str(data_dir), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["db_path"].endswith("broll.db")


def _seed_search_asset(data_dir: Path, tmp_path: Path) -> int:
    settings = Settings(data_dir=data_dir)
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    thumb = tmp_path / "red.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(thumb, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "red.mp4",
            sha256="f" * 64,
            thumb_path=thumb,
            source_type="footage",
            duration_sec=1.0,
            width=1920,
            height=1080,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
        tags=["ent:sam-altman", "tipo:footage"],
    )
    repo.set_status(record.id, "approved")
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    engine.index_asset(record.id)
    return record.id


def test_search_subcommand_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data"
    asset_id = _seed_search_asset(data_dir, tmp_path)
    monkeypatch.setattr(
        cli_module, "SiglipEmbedder", lambda _settings=None: FakeEmbedder()
    )
    code = main(
        ["search", "red", "--data-dir", str(data_dir), "--limit", "5", "--json"]
    )
    assert code == 0
    hits = json.loads(capsys.readouterr().out)
    assert hits and hits[0]["asset_id"] == asset_id


def test_search_invalid_tag_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["search", "red", "--tag", "bogus", "--data-dir", str(tmp_path / "data")]
    )
    assert code == 2
    assert "bogus" in capsys.readouterr().err


def _fake_pipeline_factory(
    settings: Settings, repo: AssetRepository, embedder: object = None
) -> ConftestFakePipeline:
    _ = (settings, embedder)
    return ConftestFakePipeline(repo)


def test_ingest_success_and_partial_exit_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli_module, "IngestPipeline", _fake_pipeline_factory)
    data_dir = str(tmp_path / "data")

    ok = main(
        ["ingest", "https://example.com/a", "--no-embed", "--data-dir", data_dir]
    )
    assert ok == 0
    capsys.readouterr()

    partial = main(
        [
            "ingest",
            "https://example.com/a",
            "bad-url",
            "--no-embed",
            "--data-dir",
            data_dir,
        ]
    )
    assert partial == 2
    captured = capsys.readouterr()
    assert "bad-url" in captured.err


def test_ingest_invalid_tag_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "ingest",
            "https://example.com/a",
            "--tag",
            "invalida",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 2
    assert capsys.readouterr().err


def test_ingest_without_urls_argparse_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # URLs são opcionais no parser (existe --urls-file); o handler retorna 2.
    code = main(["ingest", "--data-dir", str(tmp_path / "data")])
    assert code == 2
    assert "--urls-file" in capsys.readouterr().err


def test_slice_entity_invalid_slug_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "slice-entity",
            "https://youtube.com/watch?v=x",
            "--entity",
            "Bad Slug",
            "--no-embed",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 2
    assert "ent:Bad Slug" in capsys.readouterr().err


def test_render_tweet_offline(tmp_path: Path) -> None:
    tweet = TweetData(
        tweet_id="42",
        author_name="Ana",
        author_handle="ana",
        text="tweet offline renderizado pela CLI",
        created_at="01 jan 2026",
        verified=True,
        source_url="https://x.com/ana/status/42",
    )
    json_path = tmp_path / "tweet.json"
    json_path.write_text(tweet.model_dump_json(), encoding="utf-8")
    output = tmp_path / "tweet.mp4"
    code = main(
        [
            "render-tweet",
            "--json",
            str(json_path),
            "--out",
            str(output),
            "--duration",
            "0.1",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    assert output.exists() and output.stat().st_size > 0


def test_render_tweet_invalid_json_returns_1_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    code = main(
        [
            "render-tweet",
            "--json",
            str(bad),
            "--out",
            str(tmp_path / "out.mp4"),
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 1
    err = capsys.readouterr().err
    assert "Traceback" not in err

    missing = main(
        [
            "render-tweet",
            "--json",
            str(tmp_path / "missing.json"),
            "--out",
            str(tmp_path / "out.mp4"),
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert missing == 1


def test_render_site_offline(tmp_path: Path) -> None:
    screenshot = tmp_path / "shot.png"
    Image.new("RGB", (1200, 800), (30, 90, 200)).save(screenshot, format="PNG")
    output = tmp_path / "site.mp4"
    code = main(
        [
            "render-site",
            "--screenshot",
            str(screenshot),
            "--out",
            str(output),
            "--title",
            "Exemplo",
            "--url-label",
            "example.com",
            "--duration",
            "0.1",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    assert output.exists()

    missing = main(
        [
            "render-site",
            "--screenshot",
            str(tmp_path / "missing.png"),
            "--out",
            str(tmp_path / "x.mp4"),
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert missing == 1
