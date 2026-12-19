"""Testes da Fase 6 v0.8: CLI web-login/verify-urls/site e MCP ingest_urls."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder
from test_web_utils_and_links import REFERENCE_54_LINKS

import broll_factory.cli as cli_module
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.mcp_server import configure_mcp, ingest_urls
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.render.renderer import SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine


class _CapturingPipeline:
    last: _CapturingPipeline | None = None

    def __init__(self, settings: Settings, repo: AssetRepository, embedder: object = None) -> None:
        _ = (settings, repo, embedder)
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []
        self.url_calls: list[dict[str, object]] = []
        _CapturingPipeline.last = self

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        self.batch_calls.append({"urls": urls, **kwargs})
        return BatchIngestReport()

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.url_calls.append({"url": url, **kwargs})
        return []


def _install_capturing_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> type[_CapturingPipeline]:
    _CapturingPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingPipeline)
    return _CapturingPipeline


def test_verify_urls_offline_with_54_links(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    links_file = tmp_path / "links.txt"
    links_file.write_text(
        "# comentario ignorado\n\n" + "\n".join(REFERENCE_54_LINKS) + "\n",
        encoding="utf-8",
    )
    code = main(
        [
            "verify-urls",
            "--urls-file",
            str(links_file),
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 54
    assert payload["valid"] == 54
    assert payload["invalid"] == []
    assert payload["unique_base_url_count"] == 8
    assert payload["youtube_count"] == 3
    by_url = {entry["url"]: entry for entry in payload["results"]}
    adobe = next(url for url in REFERENCE_54_LINKS if "helpx.adobe.com/br" in url)
    assert by_url[adobe]["locale"] == "pt-BR"
    skydive = next(url for url in REFERENCE_54_LINKS if "meet-skydive" in url)
    assert by_url[skydive]["locale"] == "en-US"
    assert by_url[skydive]["highlight_text"] is not None


def test_verify_urls_invalid_entry_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "verify-urls",
            "https://example.com/ok",
            "not-a-url",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["invalid"] == ["not-a-url"]


def test_ingest_site_flags_forwarded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pipeline_cls = _install_capturing_pipeline(monkeypatch)
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--site-duration",
            "12",
            "--site-camera",
            "full_turn",
            "--site-scroll",
            "down_up",
            "--slice-long",
            "--no-embed",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    instance = pipeline_cls.last
    assert instance is not None
    call = instance.batch_calls[0]
    config = cast(SiteRenderConfig, call["site_config"])
    assert config.duration_sec == 12.0
    assert config.camera_preset == "full_turn"
    assert config.scroll_mode == "down_up"
    assert config.animated is True
    assert call["slice_long_videos"] is True
    assert call["clips_per_video"] == 5


def test_ingest_static_flat_no_scroll_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pipeline_cls = _install_capturing_pipeline(monkeypatch)
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--site-static",
            "--site-flat",
            "--no-site-scroll",
            "--no-site-highlight",
            "--no-embed",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    capsys.readouterr()
    instance = pipeline_cls.last
    assert instance is not None
    config = cast(SiteRenderConfig, instance.batch_calls[0]["site_config"])
    assert config.animated is False
    assert config.enable_3d is False
    assert config.enable_scroll is False
    assert config.enable_highlight is False


def test_ingest_without_urls_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["ingest", "--data-dir", str(tmp_path / "data")])
    assert code == 2
    assert "--urls-file" in capsys.readouterr().err


def test_web_login_calls_open_session_and_prints_hint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, object] = {}
    state_path = tmp_path / "web_session.json"

    def fake_open(url: str, **kwargs: object) -> Path:
        captured["url"] = url
        captured.update(kwargs)
        state_path.write_text('{"cookies": []}', encoding="utf-8")
        return state_path

    monkeypatch.setattr(cli_module, "open_interactive_login_session", fake_open)
    code = main(
        [
            "web-login",
            "https://example.com/login",
            "--storage-state",
            str(state_path),
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert str(state_path) in out
    assert "WEB_STORAGE_STATE_PATH" in out
    assert captured["url"] == "https://example.com/login"
    assert Path(str(captured["storage_state_path"])) == state_path


def test_web_login_invalid_url_returns_1_without_browser(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    called = {"value": False}

    def fake_open(url: str, **kwargs: object) -> Path:
        called["value"] = True
        return tmp_path / "state.json"

    monkeypatch.setattr(cli_module, "open_interactive_login_session", fake_open)
    code = main(
        ["web-login", "ftp://invalid", "--data-dir", str(tmp_path / "data")]
    )
    assert code == 1
    assert called["value"] is False
    capsys.readouterr()


def test_mcp_ingest_urls_forwards_site_config(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake = _CapturingPipeline(settings, repo)
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=cast(IngestPipeline, fake),
        embedder=FakeEmbedder(),
    )
    result = ingest_urls(
        ["https://example.com/pagina"],
        site_config={
            "duration_sec": 9.0,
            "camera_preset": "spin_360",
            "scroll_mode": "up",
            "animated": False,
        },
        slice_long_videos=True,
        clips_per_video=4,
    )
    assert result["created"] == []
    assert fake.batch_calls
    call = fake.batch_calls[0]
    config = cast(SiteRenderConfig, call["site_config"])
    assert config.duration_sec == 9.0
    assert config.camera_preset == "spin_360"
    assert config.scroll_mode == "up"
    assert config.animated is False
    assert call["slice_long_videos"] is True
    assert call["clips_per_video"] == 4
