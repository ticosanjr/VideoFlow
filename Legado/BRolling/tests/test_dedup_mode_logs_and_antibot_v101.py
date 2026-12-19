"""Testes da Fase 2 v0.10.1: SiteDedupMode, logs por item e fallback anti-bot."""

from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_web_utils_and_links import REFERENCE_54_LINKS

import broll_factory.extractors.web as web_module
import broll_factory.logging_utils as logging_module
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRecord, AssetRepository
from broll_factory.extractors.web import (
    WebBlockedError,
    WebCaptureError,
    WebCaptureResult,
    WebSessionConfig,
    capture_website_passages,
)
from broll_factory.pipeline.ingest import (
    group_urls_for_ingest,
    should_dedup_by_anchor,
)
from broll_factory.pipeline.jobs import JobManager
from broll_factory.render.renderer import SiteRenderConfig


@pytest.fixture()
def configured_logs(tmp_path: Path) -> Iterator[logging_module.LogStore]:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    store = logging_module.configure_log_store(settings)
    yield store
    store.close()
    logging_module._STORE = None


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


# -- SiteDedupMode ------------------------------------------------------------------------------


def test_dedup_modes_on_reference_links() -> None:
    default_config = SiteRenderConfig()
    assert default_config.dedup_mode == "per_anchor"
    assert should_dedup_by_anchor(default_config) is True

    plan = group_urls_for_ingest(REFERENCE_54_LINKS)
    assert plan.total_urls == 54
    assert plan.to_create == 54
    assert plan.unique_web_pages == 8
    assert plan.dedup_in_batch == 0
    assert plan.to_reuse_db == 0

    duplicate = (
        "https://www.openai.com/index/meet-skydive?utm_source=x"
        "#:~:text=December%2014%2C%202026"
    )
    plan_dup = group_urls_for_ingest([*REFERENCE_54_LINKS, duplicate])
    assert plan_dup.total_urls == 55
    assert plan_dup.to_create == 54
    assert plan_dup.dedup_in_batch == 1
    dup_by_kind = {bucket.kind: bucket for bucket in plan_dup.groups}
    assert dup_by_kind["website"].dedup_in_batch == 1

    static_only_config = SiteRenderConfig(
        animated=True,
        camera_preset="gentle_orbit",
        dedup_mode="static_anchors_only",
    )
    assert should_dedup_by_anchor(static_only_config) is False
    plan_static_only = group_urls_for_ingest(
        REFERENCE_54_LINKS, site_config=static_only_config
    )
    assert plan_static_only.to_create == 11
    assert plan_static_only.dedup_in_batch == 43

    per_page_config = SiteRenderConfig(dedup_mode="per_page")
    assert should_dedup_by_anchor(per_page_config) is False
    plan_per_page = group_urls_for_ingest(
        REFERENCE_54_LINKS, site_config=per_page_config
    )
    assert plan_per_page.to_create == 11
    assert plan_per_page.dedup_in_batch == 43

    static_per_page_config = SiteRenderConfig(
        animated=False,
        camera_preset="static",
        dedup_mode="per_page",
    )
    plan_static_per_page = group_urls_for_ingest(
        REFERENCE_54_LINKS, site_config=static_per_page_config
    )
    assert plan_static_per_page.to_create == 11
    assert plan_static_per_page.dedup_in_batch == 43

    no_anchor_plan = group_urls_for_ingest(
        [
            "https://example.com/pagina",
            "https://www.example.com/pagina?utm_source=a",
        ]
    )
    assert no_anchor_plan.to_create == 1
    assert no_anchor_plan.dedup_in_batch == 1


def test_should_dedup_by_anchor_static_modes() -> None:
    static_anchored = SiteRenderConfig(
        animated=False,
        camera_preset="static",
        dedup_mode="static_anchors_only",
    )
    assert should_dedup_by_anchor(static_anchored) is True
    per_anchor_static = SiteRenderConfig(
        animated=False,
        camera_preset="flat",
        dedup_mode="per_anchor",
    )
    assert should_dedup_by_anchor(per_anchor_static) is True


# -- logs por item no JobManager ------------------------------------------------------------------


class _JobFakePipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder: Any = None
        self._counter = 0
        self._lock = threading.Lock()

    def ingest_url(self, url: str, **kwargs: object) -> list[AssetRecord]:
        _ = kwargs
        if "bad" in url:
            raise RuntimeError("falha simulada no item")
        with self._lock:
            self._counter += 1
            counter = self._counter
        media_dir = self.settings.media_dir or (self.settings.data_dir / "media")
        media_dir.mkdir(parents=True, exist_ok=True)
        media_path = media_dir / f"log-fake-{counter}.mp4"
        content = f"log-fake-{counter}-{url}".encode()
        media_path.write_bytes(content)
        record = self.repo.create_asset(
            AssetCreate(
                file_path=media_path,
                sha256=hashlib.sha256(content).hexdigest(),
                source_url=url,
                source_type="website",
                duration_sec=1.0,
                width=320,
                height=180,
            )
        )
        return [record]


def _wait_for_job(manager: JobManager, job_id: str, timeout: float = 15.0) -> Any:
    deadline = time.time() + timeout
    while time.time() < deadline:
        snapshot = manager.get_job(job_id)
        if snapshot is not None and snapshot.status in ("completed", "failed", "cancelled"):
            return snapshot
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} não finalizou")


def test_job_manager_logs_each_item_event(
    tmp_path: Path, configured_logs: logging_module.LogStore
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    fake = _JobFakePipeline(settings, repo)
    manager = JobManager(fake, max_workers=1)  # type: ignore[arg-type]
    urls = [
        "https://example.com/pagina#:~:text=trecho",
        "https://www.example.com/pagina#:~:text=trecho",
        "https://example.com/bad-page",
    ]
    try:
        submitted = manager.submit_ingest_urls(urls)
        final = _wait_for_job(manager, submitted.job_id)
        assert final.status == "completed"
        assert len(final.created_ids) == 1
        assert final.reused_ids == [final.created_ids[0]]
        assert final.skipped_count == 1
        assert len(final.errors) == 1

        entries = configured_logs.query(job_id=submitted.job_id, limit=100)
        by_event: dict[str, list[logging_module.LogEntry]] = {}
        for entry in entries:
            by_event.setdefault(entry.event, []).append(entry)

        created_entry = by_event["job_item_created"][0]
        assert created_entry.url == urls[0]
        assert created_entry.details["created_ids"] == final.created_ids
        assert created_entry.details["kind"] == "website"

        deduped_entry = by_event["job_item_deduped"][0]
        assert deduped_entry.url == urls[1]
        assert deduped_entry.details["asset_id"] == final.created_ids[0]
        assert deduped_entry.details["reason"] == "dedup_batch"
        assert deduped_entry.details["dedup_mode"] == "per_anchor"

        error_entry = by_event["job_item_error"][0]
        assert error_entry.url == urls[2]
        assert error_entry.details["error_type"] == "RuntimeError"
        assert "falha simulada" in str(error_entry.details["error"])

        completed_entry = by_event["job_completed"][0]
        assert completed_entry.details["created"] == 1
        assert completed_entry.details["reused"] == 1
        assert completed_entry.details["skipped"] == 1
        assert completed_entry.details["errors"] == 1
        assert completed_entry.details["dedup_mode"] == "per_anchor"
    finally:
        manager.shutdown(wait=True)


# -- anti-bot fallback em web.py ------------------------------------------------------------------


def test_web_session_config_fallback_headed_from_settings(tmp_path: Path) -> None:
    assert WebSessionConfig().fallback_headed is True
    settings = Settings(data_dir=tmp_path / "data", web_fallback_headed=False)
    assert settings.web_fallback_headed is False
    session = WebSessionConfig.from_settings(settings)
    assert session.fallback_headed is False


def test_desktop_user_agent_is_real_chrome() -> None:
    user_agent = getattr(
        web_module,
        "_DESKTOP_USER_AGENT",
        getattr(web_module, "_DESKTOP_UA", ""),
    )
    assert "HeadlessChrome" not in user_agent
    assert "Chrome/" in user_agent
    assert "Windows NT 10.0" in user_agent


def test_capture_passages_retries_headed_when_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    configured_logs: logging_module.LogStore,
) -> None:
    calls: list[WebSessionConfig] = []
    original_error = WebBlockedError(
        "https://helpx.adobe.com/pagina",
        "cloudflare_or_bot_challenge",
        status_code=403,
        title="Just a moment...",
        body_text="Checking your browser before accessing",
    )

    def fake_once(**kwargs: Any) -> list[WebCaptureResult]:
        session = kwargs["session"]
        assert isinstance(session, WebSessionConfig)
        calls.append(session)
        if session.headless:
            raise original_error
        return [
            WebCaptureResult(
                url=str(kwargs["base_url"]),
                title="Pagina",
                screenshot_path=tmp_path / "shot-01.png",
            )
        ]

    monkeypatch.setattr(web_module, "_capture_passages_once", fake_once)
    session = WebSessionConfig(headless=True, fallback_headed=True)
    results = capture_website_passages(
        "https://helpx.adobe.com/pagina#:~:text=trecho",
        ["trecho"],
        tmp_path / "out",
        session=session,
    )
    assert len(results) == 1
    assert len(calls) == 2
    assert calls[0].headless is True
    assert calls[1].headless is False
    assert calls[1].fallback_headed is False

    entries = configured_logs.query(limit=100)
    retry_events = [entry for entry in entries if entry.event == "web_capture_retry_headed"]
    assert len(retry_events) == 1
    assert retry_events[0].details["reason"] == "cloudflare_or_bot_challenge"
    assert retry_events[0].details["headless"] is False
    assert not [entry for entry in entries if entry.event == "web_capture_blocked"]


def test_capture_passages_no_retry_when_fallback_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    configured_logs: logging_module.LogStore,
) -> None:
    calls: list[WebSessionConfig] = []
    original_error = WebBlockedError(
        "https://example.com/pagina",
        "http_403_blocked",
        status_code=403,
        title="Just a moment...",
        body_text="Checking your browser before accessing",
    )

    def fake_once(**kwargs: Any) -> list[WebCaptureResult]:
        session = kwargs["session"]
        assert isinstance(session, WebSessionConfig)
        calls.append(session)
        raise original_error

    monkeypatch.setattr(web_module, "_capture_passages_once", fake_once)
    session = WebSessionConfig(headless=True, fallback_headed=False)
    with pytest.raises(WebBlockedError) as exc_info:
        capture_website_passages(
            "https://example.com/pagina",
            ["trecho"],
            tmp_path / "out",
            session=session,
        )
    assert exc_info.value is original_error
    assert len(calls) == 1
    entries = configured_logs.query(limit=100)
    blocked_events = [entry for entry in entries if entry.event == "web_capture_blocked"]
    assert blocked_events
    details = blocked_events[0].details
    assert details["reason"] == "http_403_blocked"
    assert details["status_code"] == 403
    assert details["title"] == "Just a moment..."
    assert "Checking your browser" in str(details["body_snippet"])
    assert not [
        entry for entry in entries if entry.event == "web_capture_retry_headed"
    ]


def test_capture_passages_retry_failure_propagates_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[WebSessionConfig] = []
    original_error = WebBlockedError(
        "https://example.com/pagina", "cloudflare_or_bot_challenge", status_code=503
    )

    def fake_once(**kwargs: Any) -> list[WebCaptureResult]:
        session = kwargs["session"]
        assert isinstance(session, WebSessionConfig)
        calls.append(session)
        if session.headless:
            raise original_error
        raise WebCaptureError("falha ao abrir janela sem display")

    monkeypatch.setattr(web_module, "_capture_passages_once", fake_once)
    session = WebSessionConfig(
        headless=True,
        fallback_headed=True,
        browser_channel="chrome",
    )
    with pytest.raises(WebBlockedError) as exc_info:
        capture_website_passages(
            "https://example.com/pagina",
            ["trecho"],
            tmp_path / "out",
            session=session,
        )
    assert exc_info.value is original_error
    # 1 tentativa headless + até 2 tentativas visíveis (chrome e fallback chromium)
    assert len(calls) >= 2
    assert all(call.headless is False for call in calls[1:])
    assert not any(call.cdp_url for call in calls)
