"""Testes da Fase 3 v0.9: deduplicação por canonização/âncora, agrupamento e jobs canceláveis."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from test_web_utils_and_links import REFERENCE_54_LINKS

import broll_factory.logging_utils as logging_module
import broll_factory.pipeline.ingest as ingest_module
from broll_factory.cancellation import check_cancelled
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.extractors.web import WebCaptureResult
from broll_factory.pipeline.ingest import IngestPipeline, group_urls_for_ingest
from broll_factory.pipeline.jobs import JobManager
from broll_factory.render.renderer import (
    ELEGANT_SITE_PRESETS,
    RenderOptions,
    Site3DPayload,
    SiteRenderConfig,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

_COLORS = ["red", "green", "blue", "yellow", "purple", "orange"]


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


def _write_video(path: Path, color: str = "red", duration: float = 0.5) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:d={duration}:r=24",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return path


def _shot(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), (40, 80, 140)).save(path, format="PNG")
    return path


class _CaptureFake:
    """Fake de captura/render com contagem de chamadas e vídeo único por render."""

    def __init__(self, *, highlight_found: bool = True) -> None:
        self.highlight_found = highlight_found
        self.capture_calls = 0
        self.passage_calls: list[list[str | None]] = []
        self.payloads: list[Site3DPayload] = []
        self._renders = 0

    def capture(
        self, url: str, output_dir: Path, **kwargs: object
    ) -> WebCaptureResult:
        _ = kwargs
        self.capture_calls += 1
        shot = _shot(Path(output_dir) / "shot.png")
        return WebCaptureResult(
            url=url,
            title="Pagina",
            screenshot_path=shot,
            highlight_text="trecho",
            highlight_found=self.highlight_found,
            recommended_scroll_start_pct=0.1,
            recommended_scroll_end_pct=0.6,
            matched_excerpt="trecho",
        )

    def passages(
        self,
        url: str,
        passages: Sequence[str | None],
        output_dir: Path,
        **kwargs: object,
    ) -> list[WebCaptureResult]:
        _ = kwargs
        self.passage_calls.append(list(passages))
        return [
            WebCaptureResult(
                url=url,
                title="Pagina",
                screenshot_path=_shot(Path(output_dir) / f"shot-{index:02d}.png"),
                highlight_text=passage,
                highlight_found=self.highlight_found,
                recommended_scroll_start_pct=0.1,
                recommended_scroll_end_pct=0.6,
                matched_excerpt=passage or "",
            )
            for index, passage in enumerate(passages, start=1)
        ]

    def render(
        self,
        payload: Site3DPayload,
        output_path: Path,
        options: RenderOptions | None = None,
        cancel_event: object = None,
    ) -> None:
        _ = (options, cancel_event)
        self.payloads.append(payload)
        color = _COLORS[self._renders % len(_COLORS)]
        self._renders += 1
        _write_video(Path(output_path), color=color)


def _install_fakes(
    monkeypatch: pytest.MonkeyPatch, fake: _CaptureFake
) -> None:
    monkeypatch.setattr(ingest_module, "capture_website", fake.capture)
    monkeypatch.setattr(ingest_module, "capture_website_passages", fake.passages)
    monkeypatch.setattr(ingest_module, "render_site_3d", fake.render)


def _same_page_links() -> list[str]:
    return [
        "https://openai.com/index/meet-skydive/#:~:text=December%2014%2C%202026",
        "https://www.openai.com/index/meet-skydive?utm_source=x#:~:text=26x%20faster",
        "https://openai.com/index/meet-skydive/#:~:text=Something%20else",
        "https://openai.com/index/meet-skydive",
        "https://openai.com/index/meet-skydive/?fbclid=zzz#:~:text=December%2014%2C%202026",
    ]


# -- deduplicação animado vs estático ----------------------------------------------


def test_animated_same_page_captures_once_and_reuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    fake = _CaptureFake(highlight_found=True)
    _install_fakes(monkeypatch, fake)

    config = SiteRenderConfig(
        animated=True,
        camera_preset="gentle_orbit",
        dedup_mode="static_anchors_only",
    )
    returned_ids: list[int] = []
    for url in _same_page_links():
        records = pipeline.ingest_url(
            url, site_config=config, max_dhash_distance=None, max_duplicate_sim=None
        )
        assert len(records) == 1
        returned_ids.append(int(records[0].id))

    assert fake.capture_calls == 1
    assert len(set(returned_ids)) == 1
    asset = repo.find_by_canonical_url("https://openai.com/index/meet-skydive")
    assert asset is not None
    assert asset.anchor_key == ""
    assert pipeline.last_reused_ids() == [int(asset.id)]


def test_static_anchored_distinct_anchors_create_and_repeat_reuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    fake = _CaptureFake(highlight_found=True)
    _install_fakes(monkeypatch, fake)

    config = SiteRenderConfig(animated=False, camera_preset="static")
    links = [
        "https://example.com/pagina#:~:text=Primeiro%20trecho",
        "https://example.com/pagina#:~:text=Segundo%20trecho",
        "https://example.com/pagina#:~:text=Terceiro%20trecho",
        "https://example.com/pagina#:~:text=Primeiro%20trecho",
    ]
    returned_ids: list[int] = []
    for url in links:
        records = pipeline.ingest_url(
            url, site_config=config, max_dhash_distance=None, max_duplicate_sim=None
        )
        returned_ids.append(int(records[0].id))

    assert fake.capture_calls == 3
    assert len(set(returned_ids)) == 3
    assert returned_ids[3] == returned_ids[0]
    anchors = {
        repo.get_asset(asset_id).anchor_key  # type: ignore[union-attr]
        for asset_id in set(returned_ids)
    }
    assert anchors == {"primeiro trecho", "segundo trecho", "terceiro trecho"}


def test_static_without_highlight_found_creates_single_page_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    fake = _CaptureFake(highlight_found=False)
    _install_fakes(monkeypatch, fake)

    config = SiteRenderConfig(animated=False, camera_preset="flat")
    returned_ids: list[int] = []
    for url in [
        "https://example.com/pagina#:~:text=Ancora%20um",
        "https://example.com/pagina#:~:text=Ancora%20dois",
    ]:
        records = pipeline.ingest_url(
            url, site_config=config, max_dhash_distance=None, max_duplicate_sim=None
        )
        returned_ids.append(int(records[0].id))

    assert len(set(returned_ids)) == 1
    asset = repo.get_asset(returned_ids[0])
    assert asset is not None
    assert asset.anchor_key == ""


def test_auto_rotate_resolves_to_elegant_preset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    fake = _CaptureFake(highlight_found=True)
    _install_fakes(monkeypatch, fake)

    config = SiteRenderConfig(animated=True, camera_preset="auto_rotate")
    pipeline.ingest_url(
        "https://example.com/uma-pagina",
        site_config=config,
        max_dhash_distance=None,
        max_duplicate_sim=None,
    )
    assert fake.payloads
    assert fake.payloads[0].camera_preset in ELEGANT_SITE_PRESETS
    assert fake.payloads[0].camera_preset != "auto_rotate"


# -- agrupamento por tipo -------------------------------------------------------------


def test_grouping_54_links_animated_and_static() -> None:
    animated = group_urls_for_ingest(
        REFERENCE_54_LINKS,
        site_config=SiteRenderConfig(dedup_mode="static_anchors_only"),
    )
    assert [bucket.kind for bucket in animated.groups] == [
        "video",
        "social",
        "website",
        "tweet",
        "image",
        "data_video",
        "data_image",
        "invalid",
    ]
    by_kind = {bucket.kind: bucket for bucket in animated.groups}
    assert by_kind["social"].total == 0
    assert by_kind["video"].total == 3
    assert by_kind["website"].total == 51
    assert by_kind["website"].to_create == 8
    assert by_kind["website"].dedup_in_batch == 43
    assert animated.unique_web_pages == 8
    assert animated.is_static_anchored_mode is False

    static_config = SiteRenderConfig(
        animated=False,
        camera_preset="static",
        dedup_mode="static_anchors_only",
    )
    static_plan = group_urls_for_ingest(
        REFERENCE_54_LINKS, site_config=static_config
    )
    static_by_kind = {bucket.kind: bucket for bucket in static_plan.groups}
    assert static_by_kind["website"].to_create == 51
    assert static_by_kind["website"].dedup_in_batch == 0
    assert static_plan.is_static_anchored_mode is True


def test_grouping_reuse_db_and_invalid(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    media_path = tmp_path / "existing.mp4"
    media_path.write_bytes(b"fake-video")
    repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(b"existing-page").hexdigest(),
            source_url="https://openai.com/index/meet-skydive/",
            canonical_url="https://openai.com/index/meet-skydive",
            anchor_key="",
            source_type="website",
            duration_sec=1.0,
            width=320,
            height=180,
        )
    )
    plan = group_urls_for_ingest(
        [*REFERENCE_54_LINKS, "not-a-url"],
        repo=repo,
        site_config=SiteRenderConfig(dedup_mode="static_anchors_only"),
    )
    by_kind = {bucket.kind: bucket for bucket in plan.groups}
    assert by_kind["website"].to_reuse == 24
    assert by_kind["website"].to_create == 7
    assert plan.to_reuse_db == 24
    assert plan.invalid_count == 1
    assert by_kind["invalid"].items[0].action == "invalid"


# -- jobs canceláveis ----------------------------------------------------------------


class _SlowPipeline:
    def __init__(self, settings: Settings, repo: AssetRepository, delay: float) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder: Any = None
        self.delay = delay
        self._counter = 0
        self._lock = threading.Lock()

    def ingest_url(self, url: str, **kwargs: object) -> list[Any]:
        cancel_event = kwargs.get("cancel_event")
        assert isinstance(cancel_event, (threading.Event, type(None)))
        time.sleep(self.delay)
        check_cancelled(cancel_event, "fake_slow")
        with self._lock:
            self._counter += 1
            counter = self._counter
        media_dir = self.settings.media_dir or (self.settings.data_dir / "media")
        media_dir.mkdir(parents=True, exist_ok=True)
        media_path = media_dir / f"slow-{counter}.mp4"
        payload_bytes = f"slow-{counter}-{url}".encode()
        media_path.write_bytes(payload_bytes)
        record = self.repo.create_asset(
            AssetCreate(
                file_path=media_path,
                sha256=hashlib.sha256(payload_bytes).hexdigest(),
                source_url=url,
                source_type="video",
                duration_sec=1.0,
                width=320,
                height=180,
            )
        )
        return [record]


def _wait_for(
    manager: JobManager, job_id: str, predicate: Any, timeout: float = 15.0
) -> Any:
    deadline = time.time() + timeout
    while time.time() < deadline:
        snapshot = manager.get_job(job_id)
        if snapshot is not None and predicate(snapshot):
            return snapshot
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} não atingiu o estado esperado")


def test_cancel_job_running_marks_cancelled_and_logs(
    tmp_path: Path,
    configured_logs: logging_module.LogStore,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    slow = _SlowPipeline(settings, repo, delay=0.05)
    manager = JobManager(slow, max_workers=1)  # type: ignore[arg-type]
    try:
        urls = [f"https://example.com/pagina-{index}" for index in range(30)]
        submitted = manager.submit_ingest_urls(urls)
        _wait_for(manager, submitted.job_id, lambda snap: snap.completed >= 1)
        cancelled_snapshot = manager.cancel_job(submitted.job_id)
        assert cancelled_snapshot is not None
        assert cancelled_snapshot.status in ("cancelling", "cancelled")
        final = _wait_for(
            manager, submitted.job_id, lambda snap: snap.status == "cancelled"
        )
        assert final.completed < 30
        assert final.errors == []
        assert final.current_stage == "cancelado"
        assert final.cancel_requested is True
        assert len(final.created_ids) == final.completed
        events = [
            entry.event
            for entry in configured_logs.query(job_id=submitted.job_id, limit=100)
        ]
        assert "job_cancelled" in events
        assert manager.cancel_job("inexistente") is None
        again = manager.cancel_job(submitted.job_id)
        assert again is not None
        assert again.status == "cancelled"
    finally:
        manager.shutdown(wait=True)


def test_cancel_job_queued_and_completed_unchanged(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    slow = _SlowPipeline(settings, repo, delay=0.2)
    manager = JobManager(slow, max_workers=1)  # type: ignore[arg-type]
    try:
        first = manager.submit_ingest_urls(
            [f"https://example.com/primeiro-{index}" for index in range(3)]
        )
        second = manager.submit_ingest_urls(["https://example.com/segundo-0"])
        cancelled = manager.cancel_job(second.job_id)
        assert cancelled is not None
        assert cancelled.status == "cancelled"
        first_done = _wait_for(
            manager, first.job_id, lambda snap: snap.status == "completed"
        )
        assert first_done.status == "completed"
        second_after = manager.get_job(second.job_id)
        assert second_after is not None
        assert second_after.status == "cancelled"
        assert second_after.completed == 0
        completed_again = manager.cancel_job(first.job_id)
        assert completed_again is not None
        assert completed_again.status == "completed"
    finally:
        manager.shutdown(wait=True)


def test_job_snapshot_eta_elapsed_and_stage(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    slow = _SlowPipeline(settings, repo, delay=0.15)
    manager = JobManager(slow, max_workers=1)  # type: ignore[arg-type]
    try:
        submitted = manager.submit_ingest_urls(
            [f"https://example.com/item-{index}" for index in range(12)]
        )
        running = _wait_for(
            manager,
            submitted.job_id,
            lambda snap: snap.completed >= 2 and snap.status == "running",
        )
        assert running.started_at is not None
        assert running.elapsed_sec > 0
        assert running.eta_sec is not None
        assert running.eta_sec >= 0
        assert running.current_item.startswith("https://example.com/item-")
        assert running.current_stage == "processando"
        assert running.group_counts == {"website": 12}
        manager.cancel_job(submitted.job_id)
        _wait_for(
            manager, submitted.job_id, lambda snap: snap.status == "cancelled"
        )
    finally:
        manager.shutdown(wait=True)


def test_jobs_dedup_same_page_one_create_four_reused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    fake = _CaptureFake(highlight_found=True)
    _install_fakes(monkeypatch, fake)
    manager = JobManager(pipeline, max_workers=1)
    try:
        submitted = manager.submit_ingest_urls(
            _same_page_links(),
            site_config=SiteRenderConfig(dedup_mode="static_anchors_only"),
        )
        final = _wait_for(
            manager, submitted.job_id, lambda snap: snap.status == "completed"
        )
        assert final.errors == []
        assert len(final.created_ids) == 1
        assert len(final.reused_ids) == 4
        assert set(final.reused_ids) == {final.created_ids[0]}
        assert final.skipped_count == 4
        assert sum(len(call) for call in fake.passage_calls) == 1
        assert fake.capture_calls == 0
    finally:
        manager.shutdown(wait=True)
