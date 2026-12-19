"""Testes da Fase 5 v0.10: CLI card/card-catalog e tools MCP de cards."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import FakeEmbedder
from PIL import Image

import broll_factory.cli as cli_module
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.mcp_server import (
    call_guarded,
    configure_mcp,
    generate_card_broll,
    list_card_types_and_effects,
    mcp,
    preview_card_broll,
)
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.render.cards import CARD_EXAMPLES, CardKind
from broll_factory.search.embedder import SemanticSearchEngine


class _CapturingPipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.batch_calls.append({"urls": urls, **kwargs})
        return BatchIngestReport()


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _write_payload(tmp_path: Path, kind: str) -> Path:
    payload_path = tmp_path / f"payload-{kind}.json"
    payload_path.write_text(
        json.dumps(CARD_EXAMPLES[cast(CardKind, kind)], ensure_ascii=False),
        encoding="utf-8",
    )
    return payload_path


def test_cli_card_catalog_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(
        ["card-catalog", "--json", "--data-dir", str(tmp_path / "data")]
    )
    assert rc == 0
    catalog = json.loads(capsys.readouterr().out)
    assert [card["kind"] for card in catalog["cards"]] == [
        "tweet",
        "headline",
        "quote",
        "stat",
        "comparison",
        "chart",
        "code",
        "list_timeline",
        "social_comment",
        "news_brief",
        "lower_third",
        "chapter_title",
        "metric_grid",
    ]
    assert "cinematic_warm" in catalog["look_effects"]


def test_cli_card_preview_out(tmp_path: Path) -> None:
    payload_path = _write_payload(tmp_path, "stat")
    preview_out = tmp_path / "stat-cli.png"
    rc = main(
        [
            "card",
            "stat",
            "--payload-json",
            str(payload_path),
            "--preview-out",
            str(preview_out),
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert rc == 0
    assert preview_out.is_file()
    with Image.open(preview_out) as image:
        assert image.size == (1920, 1080)


def test_cli_card_generate_and_approve(tmp_path: Path) -> None:
    payload_path = _write_payload(tmp_path, "chart")
    rc = main(
        [
            "card",
            "chart",
            "--payload-json",
            str(payload_path),
            "--duration",
            "0.5",
            "--fps",
            "24",
            "--approve",
            "--no-embed",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert rc == 0
    repo = AssetRepository(Settings(data_dir=tmp_path / "data"))
    matches = [
        record
        for record in repo.list_assets(limit=50)
        if "tipo:chart" in record.tags
    ]
    assert matches
    assert matches[0].status == "approved"


def test_cli_card_invalid_json_returns_2(tmp_path: Path) -> None:
    rc = main(
        [
            "card",
            "stat",
            "--payload-json",
            "{json invalido",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert rc == 2


def test_cli_ingest_forwards_look_and_transition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: dict[str, Any] = {}

    def fake_build_pipeline(
        settings: Settings, repo: AssetRepository, no_embed: bool = False
    ) -> _CapturingPipeline:
        fake = _CapturingPipeline(settings, repo)
        created["fake"] = fake
        return fake

    monkeypatch.setattr(cli_module, "_build_pipeline", fake_build_pipeline)
    rc = main(
        [
            "ingest",
            "https://example.com/clipe.mp4",
            "--look-effect",
            "cinematic_warm",
            "--transition-effect",
            "fade_in_out",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert rc == 0
    fake = cast(_CapturingPipeline, created["fake"])
    assert fake.batch_calls[0]["look_effect"] == "cinematic_warm"
    assert fake.batch_calls[0]["transition_effect"] == "fade_in_out"


def _configure_real(tmp_path: Path) -> tuple[Settings, AssetRepository]:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=IngestPipeline(settings, repo, FakeEmbedder()),
        embedder=FakeEmbedder(),
    )
    return settings, repo


def test_mcp_list_and_preview_cards(tmp_path: Path) -> None:
    _settings_obj, _repo = _configure_real(tmp_path)
    catalog = call_guarded(list_card_types_and_effects)
    assert catalog["ok"] is True
    kinds = [card["kind"] for card in catalog["cards"]]
    assert len(kinds) == 13
    assert "tech_dark" in catalog["style_presets"]

    preview_path = tmp_path / "mcp-stat.png"
    preview = call_guarded(
        preview_card_broll,
        "stat",
        dict(CARD_EXAMPLES["stat"]),
        str(preview_path),
    )
    assert preview["ok"] is True
    assert preview["output_path"] == str(preview_path)
    assert preview_path.is_file()


def test_mcp_generate_card_broll(tmp_path: Path) -> None:
    _settings_obj, repo = _configure_real(tmp_path)
    result = call_guarded(
        generate_card_broll,
        "stat",
        dict(CARD_EXAMPLES["stat"]),
        ["tema:demo"],
        0.5,
        24,
        None,
        "landscape_16_9",
        True,
    )
    assert result["ok"] is True
    assert "tipo:stat" in result["tags"]
    assert "tema:demo" in result["tags"]
    assert result["status"] == "approved"
    stored = repo.get_asset(int(result["id"]))
    assert stored is not None
    assert stored.id == result["id"]


def test_mcp_generate_card_custom_preset(tmp_path: Path) -> None:
    _settings_obj, repo = _configure_real(tmp_path)
    from broll_factory.render.styles_config import CardStyleConfig

    repo.save_card_preset(
        "meu-neon", CardStyleConfig(accent_color="#ff8800", theme="neon")
    )
    payload = dict(CARD_EXAMPLES["stat"])
    preview_path = tmp_path / "mcp-custom.png"
    preview = call_guarded(
        preview_card_broll,
        "stat",
        payload,
        str(preview_path),
        0.5,
        "meu-neon",
    )
    assert preview["ok"] is True
    assert preview_path.is_file()


def test_mcp_card_tools_registered_with_guard(tmp_path: Path) -> None:
    _configure_real(tmp_path)
    names = {tool.name for tool in asyncio.run(mcp.list_tools())}
    assert {
        "list_card_types_and_effects",
        "preview_card_broll",
        "generate_card_broll",
    } <= names


def test_mcp_card_validation_errors_are_guarded(tmp_path: Path) -> None:
    _configure_real(tmp_path)
    unknown = call_guarded(generate_card_broll, "invalido", {})
    assert unknown["ok"] is False
    assert unknown["error_code"] == "validation_error"

    invalid_chart = call_guarded(
        generate_card_broll,
        "chart",
        {"title": "X", "items": [{"label": "A", "value": 1}]},
    )
    assert invalid_chart["ok"] is False
    assert invalid_chart["error_code"] == "validation_error"
