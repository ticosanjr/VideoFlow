"""Testes da Fase 4 v0.10.1: --dedup-mode CLI, MCP e Repomix versionado."""

from __future__ import annotations

import importlib.util
import json
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import FakeEmbedder

import broll_factory.cli as cli_module
from broll_factory import __version__
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.mcp_server import configure_mcp, group_urls
from broll_factory.pipeline.ingest import BatchIngestReport
from broll_factory.render.renderer import SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine

ROOT = Path(__file__).resolve().parent.parent


class _CapturingPipeline:
    last: _CapturingPipeline | None = None

    def __init__(
        self, settings: Settings, repo: AssetRepository, embedder: object = None
    ) -> None:
        _ = (settings, repo, embedder)
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []
        _CapturingPipeline.last = self

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.batch_calls.append({"urls": urls, **kwargs})
        return BatchIngestReport()


def _install_capturing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _CapturingPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingPipeline)


def test_cli_ingest_dedup_mode_forwarded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _install_capturing(monkeypatch)
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--dedup-mode",
            "per_page",
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    instance = _CapturingPipeline.last
    assert instance is not None
    config = cast(SiteRenderConfig, instance.batch_calls[0]["site_config"])
    assert config.dedup_mode == "per_page"


def test_cli_ingest_dedup_mode_defaults_per_anchor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _install_capturing(monkeypatch)
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    instance = _CapturingPipeline.last
    assert instance is not None
    config = cast(SiteRenderConfig, instance.batch_calls[0]["site_config"])
    assert config.dedup_mode == "per_anchor"


def test_cli_group_preview_respects_dedup_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    urls = [
        "https://example.com/pagina#:~:text=Um",
        "https://example.com/pagina#:~:text=Dois",
    ]
    per_page_code = main(
        [
            "ingest",
            *urls,
            "--group-preview",
            "--dedup-mode",
            "per_page",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert per_page_code == 0
    per_page_plan = json.loads(capsys.readouterr().out)
    per_page_groups = {
        group["kind"]: group for group in per_page_plan["groups"]
    }
    assert per_page_groups["website"]["to_create"] == 1

    default_code = main(
        [
            "ingest",
            *urls,
            "--group-preview",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert default_code == 0
    default_plan = json.loads(capsys.readouterr().out)
    default_groups = {group["kind"]: group for group in default_plan["groups"]}
    assert default_groups["website"]["to_create"] == 2


def test_mcp_group_urls_accepts_dedup_mode(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        embedder=FakeEmbedder(),
    )
    plan = group_urls(
        [
            "https://example.com/pagina#:~:text=Um",
            "https://example.com/pagina#:~:text=Dois",
        ],
        site_config={"dedup_mode": "per_page"},
    )
    groups = cast(list[dict[str, Any]], plan["groups"])
    by_kind = {group["kind"]: group for group in groups}
    assert by_kind["website"]["to_create"] == 1
    assert by_kind["website"]["dedup_in_batch"] == 1


def test_version_and_repomix_config_consistency() -> None:
    assert __version__ == "0.14.0"
    pyproject = tomllib.loads(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert pyproject["project"]["version"] == __version__

    config = json.loads(
        (ROOT / "repomix.config.json").read_text(encoding="utf-8")
    )
    expected_name = f"repomix-broll-factory-v{__version__}.md"
    assert config["output"]["filePath"] == expected_name
    assert config["output"]["style"] == "markdown"
    patterns = set(config["ignore"]["customPatterns"])
    for required in ("repomix-*.md", "repomix-*.xml", "repomix-output*"):
        assert required in patterns

    gitignore_lines = {
        line.strip()
        for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    for required in ("repomix-*.md", "repomix-*.xml", "repomix-output*"):
        assert required in gitignore_lines


def test_pack_repomix_script_helpers() -> None:
    script_path = ROOT / "scripts" / "pack_repomix.py"
    assert script_path.exists()
    spec = importlib.util.spec_from_file_location(
        "pack_repomix_v101", script_path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module_any: Any = module
    assert module_any.read_version(ROOT) == __version__
    assert (
        module_any.target_name_for(__version__)
        == f"repomix-broll-factory-v{__version__}.md"
    )
