"""Testes da Fase 5 v0.6: @tool_guard MCP, tools novas e CLI v0.6."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder, FakePipeline
from PIL import Image

import broll_factory.cli as cli_module
from broll_factory import __version__
from broll_factory.cli import build_parser, main
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetNotFoundError,
    AssetRepository,
)
from broll_factory.extractors.tweet import TweetData
from broll_factory.mcp_server import (
    call_guarded,
    configure_mcp,
    health_check,
    mark_broll_used,
    mark_sfx_used,
    mcp,
    search_broll_batch,
    search_sfx,
    tool_guard,
)
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine


def _configure(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, SemanticSearchEngine]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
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


def _make_video(
    repo: AssetRepository,
    engine: SemanticSearchEngine,
    tmp_path: Path,
    name: str,
    color: tuple[int, int, int],
    *,
    width: int = 1920,
    height: int = 1080,
    duration: float = 10.0,
    creator: str = "",
    license: str = "local_curated",
) -> int:
    media_path = tmp_path / f"{name}.mp4"
    media_path.write_bytes(b"fake-video-" + name.encode("utf-8"))
    thumb_path = tmp_path / f"{name}.png"
    Image.new("RGB", (32, 32), color).save(thumb_path, format="PNG")
    record = repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(name.encode("utf-8")).hexdigest(),
            thumb_path=thumb_path,
            source_type="footage",
            duration_sec=duration,
            width=width,
            height=height,
            title=name,
            creator=creator,
            license=license,
        ),
        tags=["ent:sam-altman", "tipo:footage"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    return record.id


# -- tool_guard ---------------------------------------------------------------------------


def test_tool_guard_preserves_signature_and_envelope(tmp_path: Path) -> None:
    _configure(tmp_path)
    guarded = tool_guard(mark_broll_used)
    pure_params = list(inspect.signature(mark_broll_used).parameters.values())
    guarded_params = list(inspect.signature(guarded).parameters.values())
    assert [p.name for p in guarded_params] == [p.name for p in pure_params]
    assert [p.default for p in guarded_params] == [p.default for p in pure_params]
    assert [p.kind for p in guarded_params] == [p.kind for p in pure_params]

    envelope = call_guarded(mark_broll_used, 999999)
    assert envelope["ok"] is False
    assert envelope["error_code"] == "asset_not_found"
    assert envelope["message"].startswith("AssetNotFoundError")
    assert envelope["fix_hint"]

    # Função pura continua lançando a exceção de domínio.
    with pytest.raises(AssetNotFoundError):
        mark_broll_used(999999)


def test_tool_guard_value_error_maps_to_validation(tmp_path: Path) -> None:
    _settings, repo, engine = _configure(tmp_path)
    video_id = _make_video(repo, engine, tmp_path, "vid", (255, 0, 0))
    envelope = call_guarded(mark_sfx_used, video_id)
    assert envelope["ok"] is False
    assert envelope["error_code"] == "invalid_media_type"
    assert envelope["fix_hint"]

    def _bad_query() -> None:
        raise ValueError("query vazia")

    bad_envelope = call_guarded(_bad_query)
    assert bad_envelope["error_code"] == "validation_error"
    assert bad_envelope["fix_hint"]

    with pytest.raises(ValueError):
        mark_sfx_used(video_id)


def test_mcp_tools_registered_with_guard(tmp_path: Path) -> None:
    _configure(tmp_path)
    names = {tool.name for tool in asyncio.run(mcp.list_tools())}
    assert {
        "search_broll",
        "search_broll_batch",
        "health_check",
        "search_sfx",
        "mark_broll_used",
    } <= names


# -- search_broll_batch / health_check / search_sfx ----------------------------------------


def test_search_broll_batch_dedup_and_credits(tmp_path: Path) -> None:
    _settings, repo, engine = _configure(tmp_path)
    first = _make_video(
        repo,
        engine,
        tmp_path,
        "first",
        (255, 0, 0),
        creator="@ana",
        license="cc-by",
    )
    second = _make_video(
        repo, engine, tmp_path, "second", (255, 128, 0), creator="@bob"
    )

    payload = search_broll_batch(
        ["red", {"query": "red", "limit": 1}, "red"],
        default_limit=1,
        min_score=0.0,
    )
    assert payload["query_count"] == 3
    results = payload["results"]
    assert isinstance(results, list)
    counts = [item["count"] for item in results]
    assert counts == [1, 1, 0]
    hit_ids = [item["hits"][0]["id"] for item in results[:2]]
    assert hit_ids == [first, second]
    assert payload["claimed_ids"] == [first, second]
    first_hit = results[0]["hits"][0]
    assert first_hit["creator"] == "@ana"
    assert first_hit["license"] == "cc-by"
    assert "source_url" in first_hit
    assert "peak_offset_sec" in first_hit


def test_health_check(tmp_path: Path) -> None:
    _settings, repo, _engine = _configure(tmp_path)
    payload = health_check()
    assert payload["version"] == __version__
    assert isinstance(payload["ok"], bool)
    checks = payload["checks"]
    assert isinstance(checks, list) and checks
    stats = payload["stats"]
    assert isinstance(stats, dict)
    assert stats["total_assets"] == len(repo.list_assets())


def test_search_sfx_exposes_peak_and_license(tmp_path: Path) -> None:
    _settings, repo, engine = _configure(tmp_path)
    record = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "whoosh.wav",
            sha256=hashlib.sha256(b"sfx-peak").hexdigest(),
            source_type="sfx",
            duration_sec=1.0,
            title="whoosh peak",
            media_type="sfx",
            peak_offset_sec=0.25,
            creator="@ana",
            license="cc-by",
            license_version="4.0",
            attribution_required=True,
        ),
        tags=["sfx:whoosh", "tipo:sfx"],
    )
    repo.set_status(record.id, "approved")
    engine.index_asset(record.id)
    hits = search_sfx("whoosh", limit=5)
    assert hits
    hit = hits[0]
    assert hit["peak_offset_sec"] == 0.25
    assert hit["creator"] == "@ana"
    assert hit["license"] == "cc-by"
    assert hit["attribution_required"] is True


# -- CLI --------------------------------------------------------------------------------------


def test_cli_search_orientation_and_exclude_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _settings, repo, engine = _configure(tmp_path)
    land = _make_video(repo, engine, tmp_path, "land", (255, 0, 0))
    port = _make_video(
        repo, engine, tmp_path, "port", (255, 0, 0), width=720, height=1280, duration=4.0
    )
    monkeypatch.setattr(
        cli_module, "SiglipEmbedder", lambda _settings=None: FakeEmbedder()
    )
    data_dir = str(tmp_path / "data")

    code = main(
        [
            "search",
            "red",
            "--json",
            "--min-score",
            "0",
            "--orientation",
            "portrait",
            "--data-dir",
            data_dir,
        ]
    )
    assert code == 0
    hits = json.loads(capsys.readouterr().out)
    assert [hit["asset_id"] for hit in hits] == [port]

    excluded_code = main(
        [
            "search",
            "red",
            "--json",
            "--min-score",
            "0",
            "--orientation",
            "portrait",
            "--exclude-id",
            str(port),
            "--data-dir",
            data_dir,
        ]
    )
    assert excluded_code == 0
    excluded_hits = json.loads(capsys.readouterr().out)
    assert excluded_hits == []
    _ = land


def test_cli_ingest_fit_mode_forwarded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, object] = {}

    class FakeIngestPipeline:
        def __init__(self, *args: object, **kwargs: object) -> None:
            _ = (args, kwargs)
            captured["constructed"] = True

        def ingest_urls_batch(
            self, urls: list[str], **kwargs: object
        ) -> BatchIngestReport:
            captured["urls"] = urls
            captured["kwargs"] = kwargs
            return BatchIngestReport()

    monkeypatch.setattr(cli_module, "IngestPipeline", FakeIngestPipeline)
    code = main(
        [
            "ingest",
            "https://x.com/ana/status/1",
            "--fit-mode",
            "blur_bg",
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["fit_mode"] == "blur_bg"
    capsys.readouterr()

    args = build_parser().parse_args(
        ["slice-entity", "https://youtube.com/watch?v=x", "--entity", "ana", "--fit-mode", "pad"]
    )
    assert args.fit_mode == "pad"


def test_cli_render_tweet_reads_bom_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = TweetData(
        tweet_id="77",
        author_name="Ana",
        author_handle="ana",
        text="tweet com bom",
        source_url="https://x.com/ana/status/77",
    )
    json_path = tmp_path / "tweet.json"
    json_path.write_bytes(
        b"\xef\xbb\xbf" + payload.model_dump_json().encode("utf-8")
    )
    out_path = tmp_path / "tweet.mp4"
    code = main(
        [
            "render-tweet",
            "--json",
            str(json_path),
            "--out",
            str(out_path),
            "--duration",
            "1.0",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    assert out_path.exists() and out_path.stat().st_size > 0
    capsys.readouterr()
