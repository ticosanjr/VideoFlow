"""Testes da Fase 5 v0.9: CLI export-logs/elegante, MCP v0.9 e E2E Playwright."""

from __future__ import annotations

import hashlib
import json
import shutil
import socket
import threading
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder
from fastapi import FastAPI

import broll_factory.cli as cli_module
import broll_factory.logging_utils as logging_module
from broll_factory.api.server import create_app
from broll_factory.cancellation import check_cancelled
from broll_factory.cli import main
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.mcp_server import (
    call_guarded,
    cancel_job,
    configure_mcp,
    export_debug_logs,
    group_urls,
)
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.pipeline.jobs import JobManager
from broll_factory.render.renderer import SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine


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

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        _ = (url, kwargs)
        return []


class _SlowFakePipeline:
    def __init__(
        self, settings: Settings, repo: AssetRepository, delay: float = 0.3
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.delay = delay
        self._counter = 0
        self._lock = threading.Lock()

    def ingest_url(self, url: str, **kwargs: object) -> list[Any]:
        cancel_event = kwargs.get("cancel_event")
        assert isinstance(cancel_event, (threading.Event, type(None)))
        time.sleep(self.delay)
        check_cancelled(cancel_event, "slow_fake_e2e")
        with self._lock:
            self._counter += 1
            counter = self._counter
        media_dir = self.settings.media_dir or (self.settings.data_dir / "media")
        media_dir.mkdir(parents=True, exist_ok=True)
        media_path = media_dir / f"slow-{counter}.mp4"
        payload = f"slow-{counter}-{url}".encode()
        media_path.write_bytes(payload)
        record = self.repo.create_asset(
            AssetCreate(
                file_path=media_path,
                sha256=hashlib.sha256(payload).hexdigest(),
                source_url=url,
                source_type="website",
                duration_sec=1.0,
                width=320,
                height=180,
            )
        )
        return [record]

    def ingest_urls_batch(
        self, urls: list[str], **kwargs: object
    ) -> BatchIngestReport:
        report = BatchIngestReport()
        for url in urls:
            report.created.extend(self.ingest_url(url, **kwargs))
        return report


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _seed_log_file(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    log_dir = settings.log_dir
    assert log_dir is not None
    entries = [
        {
            "timestamp_utc": "2026-01-01T00:00:00Z",
            "level": "INFO",
            "logger": "test.seed",
            "event": "seed_info",
            "message": "ola http://x/?token=abc123",
            "job_id": "job-seed",
            "details": {"api_token": "segredo-seed"},
        },
        {
            "timestamp_utc": "2026-01-01T00:00:01Z",
            "level": "ERROR",
            "logger": "test.seed",
            "event": "seed_error",
            "message": "falha simulada",
            "job_id": "job-seed",
        },
    ]
    (log_dir / "broll-factory.jsonl").write_text(
        "".join(json.dumps(entry) + "\n" for entry in entries),
        encoding="utf-8",
    )
    return settings


# -- CLI: flags elegantes e group-preview ------------------------------------------


def test_ingest_elegant_flags_forwarded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _CapturingPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingPipeline)
    code = main(
        [
            "ingest",
            "https://example.com/pagina",
            "--window-fit",
            "adaptive",
            "--site-camera",
            "gentle_orbit",
            "--site-scroll",
            "down",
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
    assert config.window_fit == "adaptive"
    assert config.camera_preset == "gentle_orbit"
    assert config.scroll_mode == "down"


def test_ingest_group_preview_json_and_human(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _CapturingPipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingPipeline)
    urls = [
        "https://example.com/pagina#:~:text=Um",
        "https://example.com/pagina#:~:text=Dois",
        "https://www.youtube.com/watch?v=abc123",
    ]
    code = main(
        [
            "ingest",
            *urls,
            "--group-preview",
            "--dedup-mode",
            "static_anchors_only",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    by_kind = {group["kind"]: group for group in payload["groups"]}
    assert by_kind["website"]["to_create"] == 1
    assert by_kind["website"]["dedup_in_batch"] == 1
    assert by_kind["video"]["total"] == 1
    assert _CapturingPipeline.last is None

    human_code = main(
        [
            "ingest",
            *urls,
            "--group-preview",
            "--dedup-mode",
            "static_anchors_only",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert human_code == 0
    human_out = capsys.readouterr().out
    assert "Sites & Artigos" in human_out
    assert "total=3" in human_out


# -- CLI: verify-urls com canonical/grupos --------------------------------------------


def test_verify_urls_shows_canonical_and_groups(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "verify-urls",
            "https://www.youtube.com/watch?v=PTuBIC_1tmc&utm_source=x",
            "https://openai.com/index/meet-skydive/#:~:text=Sky",
            "https://www.openai.com/index/meet-skydive?utm_source=y",
            "--json",
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["groups"] == {"video": 1, "website": 2}
    by_url = {entry["url"]: entry for entry in payload["results"]}
    youtube = by_url["https://www.youtube.com/watch?v=PTuBIC_1tmc&utm_source=x"]
    assert youtube["canonical_url"] == "https://www.youtube.com/watch?v=PTuBIC_1tmc"
    skydive = by_url["https://openai.com/index/meet-skydive/#:~:text=Sky"]
    assert skydive["canonical_url"] == "https://openai.com/index/meet-skydive"


# -- CLI: export-logs --------------------------------------------------------------------


def test_export_logs_zip_jsonl_txt_and_invalid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_log_file(tmp_path)
    data_dir = str(tmp_path / "data")

    zip_out = tmp_path / "debug.zip"
    assert main(["export-logs", "--out", str(zip_out), "--data-dir", data_dir]) == 0
    capsys.readouterr()
    with zipfile.ZipFile(zip_out) as archive:
        names = archive.namelist()
        assert "broll-factory.jsonl" in names
        assert "broll-factory.txt" in names
        assert "stats.json" in names
        assert "doctor.json" in names
        for name in names:
            decoded = archive.read(name).decode("utf-8", errors="replace")
            assert "segredo-seed" not in decoded
            assert "abc123" not in decoded

    no_doctor_out = tmp_path / "nodebug.zip"
    assert (
        main(
            [
                "export-logs",
                "--out",
                str(no_doctor_out),
                "--no-doctor",
                "--data-dir",
                data_dir,
            ]
        )
        == 0
    )
    capsys.readouterr()
    with zipfile.ZipFile(no_doctor_out) as archive:
        assert "doctor.json" not in archive.namelist()

    jsonl_out = tmp_path / "logs.jsonl"
    assert (
        main(["export-logs", "--out", str(jsonl_out), "--data-dir", data_dir]) == 0
    )
    capsys.readouterr()
    lines = [
        json.loads(line)
        for line in jsonl_out.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert {entry["event"] for entry in lines} == {"seed_info", "seed_error"}

    only_errors = tmp_path / "errors.jsonl"
    assert (
        main(
            [
                "export-logs",
                "--out",
                str(only_errors),
                "--level",
                "ERROR",
                "--data-dir",
                data_dir,
            ]
        )
        == 0
    )
    capsys.readouterr()
    error_lines = only_errors.read_text(encoding="utf-8")
    assert "seed_error" in error_lines
    assert "seed_info" not in error_lines

    txt_out = tmp_path / "logs.txt"
    assert main(["export-logs", "--out", str(txt_out), "--data-dir", data_dir]) == 0
    capsys.readouterr()
    assert "seed_info" in txt_out.read_text(encoding="utf-8")

    bad_code = main(
        ["export-logs", "--out", str(tmp_path / "debug.exe"), "--data-dir", data_dir]
    )
    assert bad_code == 2
    assert "formato não suportado" in capsys.readouterr().err


# -- MCP: group_urls, cancel_job, export_debug_logs -------------------------------------


def test_mcp_group_urls_and_export_debug_logs(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    slow = _SlowFakePipeline(settings, repo, delay=0.01)
    manager = JobManager(cast(IngestPipeline, slow))
    store = logging_module.configure_log_store(settings)
    try:
        logging_module.log_event(
            "INFO",
            "test.mcp",
            "mcp_seed",
            "ola",
            details={"api_token": "segredo-mcp"},
        )
        configure_mcp(
            settings=settings,
            repo=repo,
            search_engine=engine,
            pipeline=cast(IngestPipeline, slow),
            embedder=FakeEmbedder(),
            job_manager=manager,
        )
        plan = group_urls(
            [
                "https://example.com/pagina#:~:text=Um",
                "https://example.com/pagina#:~:text=Dois",
                "https://www.youtube.com/watch?v=abc123",
            ],
            site_config={"dedup_mode": "static_anchors_only"},
        )
        plan_groups = cast(list[dict[str, Any]], plan["groups"])
        by_kind = {group["kind"]: group for group in plan_groups}
        assert by_kind["website"]["to_create"] == 1
        assert by_kind["website"]["dedup_in_batch"] == 1
        assert by_kind["video"]["total"] == 1

        out_path = tmp_path / "mcp-debug.zip"
        result = export_debug_logs(str(out_path), fmt="zip")
        assert result["format"] == "zip"
        assert int(str(result["size_bytes"])) == out_path.stat().st_size
        assert int(str(result["entry_count"])) >= 1
        with zipfile.ZipFile(out_path) as archive:
            assert "stats.json" in archive.namelist()
            assert "doctor.json" in archive.namelist()
            for name in archive.namelist():
                decoded = archive.read(name).decode("utf-8", errors="replace")
                assert "segredo-mcp" not in decoded

        with pytest.raises(ValueError):
            export_debug_logs(str(tmp_path / "x.zip"), fmt="invalid")  # type: ignore[arg-type]
        guarded = call_guarded(export_debug_logs, str(tmp_path / "y.zip"), "invalid")
        assert guarded["ok"] is False
        assert guarded["error_code"] == "validation_error"
    finally:
        manager.shutdown(wait=True)
        store.close()
        logging_module._STORE = None


def test_mcp_cancel_job(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    slow = _SlowFakePipeline(settings, repo, delay=0.3)
    manager = JobManager(cast(IngestPipeline, slow), max_workers=1)
    try:
        configure_mcp(
            settings=settings,
            repo=repo,
            search_engine=engine,
            pipeline=cast(IngestPipeline, slow),
            embedder=FakeEmbedder(),
            job_manager=manager,
        )
        submitted = manager.submit_ingest_urls(
            [f"https://example.com/cancel-{index}" for index in range(6)]
        )
        deadline = time.time() + 10.0
        while time.time() < deadline:
            snapshot = manager.get_job(submitted.job_id)
            if snapshot is not None and snapshot.completed >= 1:
                break
            time.sleep(0.02)
        cancelled = cancel_job(submitted.job_id)
        assert cancelled is not None
        assert cancelled["status"] in ("cancelling", "cancelled")
        deadline = time.time() + 10.0
        final_status = ""
        while time.time() < deadline:
            snapshot = manager.get_job(submitted.job_id)
            if snapshot is not None:
                final_status = snapshot.status
                if final_status == "cancelled":
                    break
            time.sleep(0.03)
        assert final_status == "cancelled"
        assert cancel_job("inexistente") is None
    finally:
        manager.shutdown(wait=True)


# -- E2E real no Playwright ---------------------------------------------------------------


@contextmanager
def _running_server(app: FastAPI) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    healthy = False
    while time.time() < deadline:
        try:
            with httpx.Client(timeout=1.0) as client:
                if client.get(base + "/api/health").status_code == 200:
                    healthy = True
                    break
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    try:
        if not healthy:
            raise RuntimeError("servidor E2E não subiu em 10s")
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=5)


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="ffmpeg ausente no PATH"
)
def test_e2e_grouping_stop_button_and_logs(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    slow = _SlowFakePipeline(settings, repo, delay=0.8)
    app = create_app(
        settings, repo, engine, cast(IngestPipeline, slow)
    )
    console_errors: list[str] = []

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})

            def _on_console(message: object) -> None:
                text = getattr(message, "text", "")
                mtype = getattr(message, "type", "")
                if mtype == "error" and "favicon" not in str(text):
                    console_errors.append(str(text))

            page.on("console", _on_console)
            page.on("pageerror", lambda exc: console_errors.append(str(exc)))
            page.goto(base + "/")
            page.locator('[data-tab="ingest"]').click()

            urls = [f"https://example.com/pagina-{index}" for index in range(4)]
            page.locator("#ingest-urls").fill("\n".join(urls))
            page.locator("#ingest-group-btn").click()
            expect(page.locator("#ingest-groups")).to_contain_text(
                "Sites & Artigos", timeout=10000
            )
            expect(page.locator("#ingest-groups")).to_contain_text(
                "Criar 4", timeout=10000
            )

            page.locator("#ingest-btn").click()
            expect(page.locator("#job-cancel-btn")).to_be_visible(timeout=10000)
            page.locator("#job-cancel-btn").click()
            expect(page.locator("#job-progress-label")).to_contain_text(
                "cancelled", timeout=15000
            )
            expect(page.locator("#ingest-report")).to_contain_text(
                "Cancelado", timeout=15000
            )

            page.locator('[data-tab="system"]').click()
            expect(page.locator("#logs-viewer")).to_contain_text(
                "job_cancelled", timeout=10000
            )

            download_path = tmp_path / "e2e-debug.zip"
            with page.expect_download(timeout=10000) as download_info:
                page.locator("#logs-export-zip").click()
            download_info.value.save_as(str(download_path))
            with zipfile.ZipFile(download_path) as archive:
                names = archive.namelist()
                assert "broll-factory.jsonl" in names
                assert "stats.json" in names
                assert "jobs.json" in names
                assert "doctor.json" in names
        finally:
            browser.close()
    assert console_errors == []
