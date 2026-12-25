"""Testes da Fase 4: resiliência de pipelines e contratos JSON."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

import vf_vault.pipeline.ingest as ingest_module
from vf_vault.cancellation import OperationCancelledError
from vf_vault.config import Settings
from vf_vault.db import AssetRepository
from vf_vault.pipeline.export_plan import (
    build_match_plan_draft,
    export_match_plan_json,
)
from vf_vault.pipeline.ingest import IngestPipeline
from vf_vault.pipeline.jobs import JobManager, JobRecord
from vf_vault.pipeline.matcher import MatchedSlot, MatchPlan


def test_job_manager_cleans_precapture_dir_on_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    captured_dirs: list[Path] = []

    def cancel_precapture(
        urls: list[str],
        precapture_dir: Path,
        **kwargs: object,
    ) -> dict[str, object]:
        _ = (urls, kwargs)
        captured_dirs.append(Path(precapture_dir))
        assert Path(precapture_dir).exists()
        raise OperationCancelledError("cancelado no precapture")

    monkeypatch.setattr(pipeline, "pre_capture_websites", cancel_precapture)
    manager = JobManager(pipeline, max_workers=1)
    try:
        submitted = manager.submit_ingest_urls(
            ["https://example.com/noticia"]
        )
        deadline = time.time() + 10.0
        snapshot = manager.get_job(submitted.job_id)
        while (
            snapshot is not None
            and snapshot.status in ("queued", "running")
            and time.time() < deadline
        ):
            time.sleep(0.02)
            snapshot = manager.get_job(submitted.job_id)
    finally:
        manager.shutdown(wait=True)
    assert snapshot is not None
    assert snapshot.status == "cancelled"
    assert len(captured_dirs) == 1
    assert not captured_dirs[0].exists()
    tmp_root = Path(settings.tmp_dir or (settings.data_dir / "tmp"))
    assert list(tmp_root.glob("jobs-precapture-*")) == []


def test_job_record_rejects_nonfinite_progress() -> None:
    with pytest.raises(ValidationError):
        JobRecord(
            job_id="job-nan",
            kind="ingest_urls",
            status="queued",
            total=1,
            progress_pct=float("nan"),
            created_at=datetime.now(UTC),
        )


class _UnreadableBodyStream(httpx.SyncByteStream):
    def __iter__(self) -> Iterator[bytes]:
        raise AssertionError("body não deveria ser consumido")


def test_download_media_rejects_oversized_content_length_early(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "content-length": "999999999",
                "content-type": "image/png",
            },
            stream=_UnreadableBodyStream(),
        )

    def fake_build_client(timeout: float = 30.0) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout
        )

    monkeypatch.setattr(ingest_module, "build_http_client", fake_build_client)
    destination = tmp_path / "download.bin"
    with pytest.raises(ValueError, match="download excede 1024 bytes"):
        ingest_module._download_media_to_work_dir(
            "https://example.com/big.png",
            destination,
            max_bytes=1024,
        )
    assert not destination.exists()


def _slot(start: float, end: float, score: float = 0.9) -> MatchedSlot:
    return MatchedSlot(
        cue_index=1,
        start_sec=start,
        end_sec=end,
        query="cena",
        asset_id=1,
        file_path="/tmp/video.mp4",
        duration_sec=3.0,
        has_alpha=False,
        tags=["tipo:footage"],
        score=score,
        base_similarity=0.5,
    )


def test_export_plan_rejects_nan_and_infinity(tmp_path: Path) -> None:
    nan_plan = MatchPlan(
        total_cues=1,
        matched_count=1,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[_slot(float("nan"), 3.0)],
    )
    output = tmp_path / "plan.json"
    with pytest.raises(ValueError, match="não finito"):
        export_match_plan_json(nan_plan, output)
    assert not output.exists()
    with pytest.raises(ValueError, match="não finito"):
        build_match_plan_draft(nan_plan)

    inf_plan = MatchPlan(
        total_cues=1,
        matched_count=1,
        gap_count=0,
        coverage_ratio=1.0,
        matched=[_slot(0.0, 3.0, score=float("inf"))],
    )
    with pytest.raises(ValueError):
        export_match_plan_json(inf_plan, output)
    assert not output.exists()
    with pytest.raises(ValueError):
        build_match_plan_draft(inf_plan)


def test_ingest_rejects_nonfinite_duration_and_threshold(
    tmp_path: Path,
) -> None:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    pipeline = IngestPipeline(settings, repo, None)
    missing_image = tmp_path / "missing.png"
    for invalid in (float("nan"), float("inf"), 0.0, -1.0):
        with pytest.raises(ValueError, match="duration_sec"):
            pipeline.ingest_image_file(missing_image, duration_sec=invalid)
        with pytest.raises(ValueError, match="duration_sec"):
            pipeline.generate_broll_from_image(1, duration_sec=invalid)
        with pytest.raises(ValueError, match="long_video_threshold_sec"):
            pipeline.ingest_url(
                "https://example.com/video.mp4",
                long_video_threshold_sec=invalid,
            )
        with pytest.raises(ValueError, match="long_video_threshold_sec"):
            pipeline.ingest_urls_batch(
                ["https://example.com/video.mp4"],
                long_video_threshold_sec=invalid,
            )
