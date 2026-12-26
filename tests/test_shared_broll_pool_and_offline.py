"""Fase 4 tests: shared B-roll pool/catalog, offline mode and Dark real media."""

from __future__ import annotations

import io
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image
from vf_broll import pipeline as broll_pipeline
from vf_broll import providers
from vf_broll.providers import (
    default_broll_pool_dir,
    load_filter_stats,
    search_broll,
    search_broll_batch,
)
from vf_orchestrator import cli as studio_cli
from vf_orchestrator.models import StudioRunSpec
from vf_orchestrator.runner import StudioRunner

from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import run_full_showcase as showcase_runner  # noqa: E402


def _png_bytes(width: int = 1920, height: int = 1080) -> bytes:
    yy, xx = np.mgrid[0:height, 0:width]
    pattern = (((xx // 24 + yy // 24) % 2) * 30 - 15).astype(np.int16)
    base = np.asarray((30, 120, 200), dtype=np.int16)
    array = np.clip(
        base[None, None, :] + pattern[:, :, None],
        0,
        255,
    ).astype(np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(array, mode="RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _png(path: Path, width: int = 1920, height: int = 1080) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_png_bytes(width, height))
    return path


def _clear_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
        "VF_STUDIO_CACHE_DIR",
        "VF_STUDIO_DISABLE_SHARED_CACHE",
    ):
        monkeypatch.delenv(key, raising=False)


def _openverse_handler(
    calls: dict[str, Any],
    image_bytes: bytes,
) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": f"ov-{index}",
                            "title": f"cidade carro panorama {index}",
                            "license": "cc0",
                            "url": f"https://cdn.test/cidade_{index}.png",
                            "foreign_landing_url": (
                                f"https://openverse.test/{index}"
                            ),
                            "width": 1920,
                            "height": 1080,
                        }
                        for index in range(4)
                    ]
                },
            )
        if request.url.host == "cdn.test":
            return httpx.Response(
                200,
                content=image_bytes,
                headers={"content-type": "image/png"},
            )
        return httpx.Response(404, request=request)

    return handler


def test_default_pool_and_one_shared_catalog_round_serves_five_projects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_api_env(monkeypatch)
    pool_dir = tmp_path / "persistent_pool"
    monkeypatch.setenv("VF_BROLL_POOL_DIR", str(pool_dir))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert default_broll_pool_dir() == pool_dir

    image_bytes = _png_bytes()
    calls = {"http": 0}
    shared_catalog = tmp_path / "shared_broll_catalog.json"
    results, warnings = search_broll_batch(
        [{"query": "cidade carro panorama", "kind": "image", "limit": 2}],
        tmp_path / "batch_out",
        providers=["openverse"],
        transport=httpx.MockTransport(
            _openverse_handler(calls, image_bytes)
        ),
        use_cache=False,
        source_mode="online_only",
        shared_broll_catalog_path=shared_catalog,
    )
    assert warnings == []
    assert len(results[0]["items"]) == 2
    assert calls["http"] >= 3
    assert shared_catalog.is_file()
    assert any(pool_dir.glob("*.png"))
    http_after_batch = calls["http"]

    def forbidden_http(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        raise AssertionError(f"unexpected HTTP after shared batch: {request.url}")

    served = []
    for index in range(5):
        candidates, proj_warnings = search_broll(
            f"projeto tema {index}",
            tmp_path / f"project_{index}",
            kind="image",
            limit=1,
            providers=["openverse"],
            transport=httpx.MockTransport(forbidden_http),
            use_cache=False,
            source_mode="online_only",
            shared_broll_catalog_path=shared_catalog,
        )
        assert proj_warnings == []
        assert len(candidates) == 1
        assert Path(candidates[0].local_path).is_file()
        served.append(candidates[0].candidate_id)
    assert calls["http"] == http_after_batch
    assert len(served) == 5


def test_shared_catalog_deleted_entry_is_ignored_and_offline_stays_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_api_env(monkeypatch)
    monkeypatch.setenv("VF_BROLL_POOL_DIR", str(tmp_path / "empty_pool"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    catalog = tmp_path / "shared_broll_catalog.json"
    write_json_atomic(
        catalog,
        {
            "openverse-missing": {
                "candidate_id": "openverse-missing",
                "kind": "image",
                "provider": "openverse",
                "local_path": str(tmp_path / "deleted.png"),
                "query": "cidade carro panorama",
                "queries": ["cidade carro panorama"],
            }
        },
    )

    def forbidden_http(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"offline must not call HTTP: {request.url}")

    offline_candidates, offline_warnings = search_broll(
        "cidade carro panorama",
        tmp_path / "offline_out",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(forbidden_http),
        use_cache=False,
        source_mode="online_only",
        shared_broll_catalog_path=catalog,
        offline=True,
    )
    assert offline_candidates == []
    assert "gap_unfilled" in offline_warnings

    media_dir = tmp_path / "local_media"
    _png(media_dir / "fallback.png")
    online_candidates, _online_warnings = search_broll(
        "cidade carro panorama",
        tmp_path / "online_out",
        kind="image",
        limit=1,
        local_media_dir=media_dir,
        providers=["local"],
        use_cache=False,
        source_mode="online_only",
        shared_broll_catalog_path=catalog,
    )
    assert [item.candidate_id for item in online_candidates] == [
        "local-fallback"
    ]


def test_offline_uses_vault_pool_only_and_dark_empty_fails_fast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_api_env(monkeypatch)
    pool_dir = tmp_path / "pool"
    _png(pool_dir / "pool_real.png")
    monkeypatch.setenv("VF_BROLL_POOL_DIR", str(pool_dir))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    def forbidden_http(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"offline must not call HTTP: {request.url}")

    candidates, warnings = search_broll(
        "cidade carro panorama",
        tmp_path / "offline_pool_out",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(forbidden_http),
        use_cache=False,
        source_mode="online_only",
        offline=True,
    )
    assert len(candidates) == 1
    assert Path(candidates[0].local_path).is_file()
    assert "gap_unfilled" not in warnings

    empty_pool = tmp_path / "empty_pool"
    empty_home = tmp_path / "empty_home"
    monkeypatch.setenv("VF_BROLL_POOL_DIR", str(empty_pool))
    monkeypatch.setenv("HOME", str(empty_home))
    monkeypatch.setenv("PEXELS_API_KEY", "offline-must-ignore")
    empty_vault = tmp_path / "empty_vault"
    empty_vault.mkdir()
    video = tmp_path / "video.mp4"
    video.write_bytes(b"placeholder")
    calls: list[list[str]] = []

    def never_worker(
        command: list[str],
        **kwargs: Any,
    ) -> dict[str, Any]:
        _ = kwargs
        calls.append(list(command))
        raise AssertionError("offline dark preflight must fail before workers")

    studio = StudioRunner(worker_runner=never_worker, timeout_sec=10.0)
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(video)],
            output_dir=str(tmp_path / "dark_offline_out"),
            channel_profile="bernardes_ai",
            recipe_slug=str(ROOT / "recipes" / "long_dark_full_broll.md"),
            planner_mode="explicit_plan",
            stages=["decup", "broll"],
            offline=True,
            vault_data_dir=str(empty_vault),
            allow_synthetic_broll=False,
            min_free_gb=0.0,
        )
    )
    assert report.ok is False
    assert calls == []
    assert report.errors[0]["code"] == "dark_broll_insufficient_real_media"


def test_duplicate_candidate_excluded_goes_to_filter_stats_not_warnings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_api_env(monkeypatch)
    monkeypatch.setenv("VF_BROLL_POOL_DIR", str(tmp_path / "pool"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    calls = {"http": 0}
    output = tmp_path / "filter_out"
    first, _warnings1 = search_broll(
        "cidade carro panorama",
        output,
        kind="image",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(
            _openverse_handler(calls, _png_bytes())
        ),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(first) == 2
    excluded_id = first[-1].candidate_id
    second, warnings2 = search_broll(
        "cidade carro panorama",
        tmp_path / "filter_out_2",
        kind="image",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(
            _openverse_handler(calls, _png_bytes())
        ),
        use_cache=False,
        source_mode="online_only",
        exclude_candidate_ids=[excluded_id],
    )
    assert all(candidate.candidate_id != excluded_id for candidate in second)
    assert not any(
        "broll_duplicate_candidate_excluded" in warning
        for warning in warnings2
    )
    stats = load_filter_stats(tmp_path / "filter_out_2")
    assert stats["duplicate_candidate_excluded"] >= 1


def test_shared_catalog_builder_uses_one_worker_and_reserves_full_cover(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_api_env(monkeypatch)
    monkeypatch.setenv("PEXELS_API_KEY", "test-key")
    media = _png(tmp_path / "shared_real.png")
    calls: list[dict[str, Any]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: list[str],
        *,
        timeout: float = 0.0,
        env_extra: Any = None,
    ) -> dict[str, Any]:
        _ = workspace, package, binary, timeout, env_extra
        calls.append({"args": list(args)})
        queries_path = Path(args[args.index("--queries-file") + 1])
        queries = json.loads(queries_path.read_text(encoding="utf-8"))
        assert queries
        shared_path = Path(args[args.index("--shared-catalog") + 1])
        write_json_atomic(
            shared_path,
            {
                "pexels-real-1": {
                    "candidate_id": "pexels-real-1",
                    "kind": "image",
                    "provider": "pexels",
                    "local_path": str(media),
                    "query": queries[0]["query"],
                    "queries": [queries[0]["query"]],
                }
            },
        )
        return {
            "ok": True,
            "warnings": [],
            "results": [
                {
                    "query": queries[0]["query"],
                    "candidates": [
                        {
                            "candidate_id": "pexels-real-1",
                            "kind": "image",
                            "provider": "pexels",
                            "local_path": str(media),
                            "width": 1920,
                            "height": 1080,
                            "query": queries[0]["query"],
                        }
                    ],
                }
            ],
        }

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    queries = showcase_runner._shared_broll_queries_from_sources(
        fixture_result={},
        transcript={
            "edited_duration_sec": 120.0,
            "sentences": [
                {
                    "edited_start_sec": 0.0,
                    "edited_end_sec": 4.0,
                    "text": "tecnologia edicao video cidade",
                },
                {
                    "edited_start_sec": 4.0,
                    "edited_end_sec": 8.0,
                    "text": "automacao inteligencia dados",
                },
            ],
        },
    )
    assert any(
        item["kind"] == "video" and int(item["limit"]) >= 14
        for item in queries
    )
    result = showcase_runner.build_shared_broll_catalog(
        workspace=ROOT,
        showcase_out=tmp_path / "showcase_out",
        queries=queries,
        fixture_result={},
    )
    assert len(calls) == 1
    args = calls[0]["args"]
    assert args[0] == "search-batch"
    assert "--shared-catalog" in args
    assert "--allow-external-fallback" in args
    assert result["worker_called"] is True
    assert result["used"] is True
    assert Path(result["catalog_path"]).is_file()
    assert result["api_info"]["candidates"][0]["candidate_id"] == (
        "pexels-real-1"
    )


def test_dark_real_slicer_caps_four_slices_and_dedupes_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "real_dark_source.mp4"
    source.write_bytes(b"real-video")
    slice_calls: list[int] = []

    def fake_slice(
        video_path: Path,
        output_dir: Path,
        *,
        min_sec: float = 3.0,
        max_sec: float = 6.0,
        max_clips: int = 12,
        query: str = "",
        **_kwargs: Any,
    ) -> list[providers.BrollCandidate]:
        _ = min_sec, max_sec, query
        slice_calls.append(int(max_clips))
        output_dir.mkdir(parents=True, exist_ok=True)
        candidates: list[providers.BrollCandidate] = []
        for index in range(min(4, int(max_clips))):
            clip_path = output_dir / f"slice_{index}.mp4"
            clip_path.write_bytes(b"slice")
            candidates.append(
                providers.BrollCandidate(
                    candidate_id=f"slice-{index}",
                    kind="video",
                    provider="local",
                    title=f"Slice {index}",
                    license="local_curated",
                    source_url=str(video_path),
                    download_url=str(clip_path),
                    local_path=str(clip_path),
                    width=1280,
                    height=720,
                    duration_sec=5.0,
                    query="full_cover",
                )
            )
        return candidates

    monkeypatch.setattr(providers, "slice_broll_source", fake_slice)
    original = providers.BrollCandidate(
        candidate_id="long-real",
        kind="video",
        provider="pexels",
        title="Long real",
        license="pexels",
        source_url="https://pexels.test/long",
        download_url="https://pexels.test/long.mp4",
        local_path=str(source),
        width=1280,
        height=720,
        duration_sec=40.0,
        query="dark full cover",
    )
    expanded = providers._expand_real_video_slices(
        [original],
        tmp_path / "slices_out",
        query="dark full cover",
        limit=6,
    )
    assert slice_calls == [4]
    assert len(expanded) == 5
    assert len({item.candidate_id for item in expanded}) == 5
    assert len(
        {
            str(item.source_url)
            for item in expanded
            if item.candidate_id != "long-real"
        }
    ) == 1


def _write_vault_db(data_dir: Path, rows: list[tuple[Any, ...]]) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "broll.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "CREATE TABLE assets ("
            "id INTEGER PRIMARY KEY, file_path TEXT, source_type TEXT, "
            "media_type TEXT, status TEXT, title TEXT)"
        )
        normalized = [
            (row[0], row[1], row[2], row[2], row[3], row[4])
            for row in rows
        ]
        connection.executemany(
            "INSERT INTO assets "
            "(id, file_path, source_type, media_type, status, title) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            normalized,
        )
    return db_path


def _vault_apply_job(tmp_path: Path) -> Path:
    base = tmp_path / "base.mp4"
    base.write_bytes(b"base")
    frames = 120
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut",
    )
    timeline = BaseTimeline(
        source_video=str(base),
        edited_duration_sec=4.0,
        profile=KdenliveProfile(
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(base),
                kind="video",
                duration_frames=frames,
                width=640,
                height=360,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, timeline)
    transcript = EditedTranscript(
        source_video=str(base),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=4.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=4.0,
                source_start_sec=0.0,
                source_end_sec=4.0,
                text="teste vault",
                words=[
                    EditedWord(
                        word="teste",
                        edited_start_sec=0.0,
                        edited_end_sec=2.0,
                        source_start_sec=0.0,
                        source_end_sec=2.0,
                    )
                ],
            )
        ],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="phase4-vault-job",
        project_dir=str(tmp_path),
        source_video=str(base),
        base_video=str(base),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_record_use_only_active_vault_ids_and_no_missing_warning(
    tmp_path: Path,
) -> None:
    job_path = _vault_apply_job(tmp_path)
    real_image = _png(tmp_path / "real_vault.png", 1280, 720)
    synthetic_image = _png(
        tmp_path / "showcase_fixtures" / "synthetic_vault.png",
        1280,
        720,
    )
    vault_dir = tmp_path / "vault_data"
    _write_vault_db(
        vault_dir,
        [
            (7, str(real_image.resolve()), "image", "approved", "Real"),
            (
                8,
                str(synthetic_image.resolve()),
                "image",
                "approved",
                "Showcase Seed Photo 08",
            ),
        ],
    )

    class _Runner:
        def __init__(self) -> None:
            self.recorded_ids: list[int] = []

        def __call__(
            self,
            command: list[str],
            **_kwargs: object,
        ) -> dict[str, Any]:
            if "--request-json" in command:
                request = json.loads(
                    Path(
                        command[command.index("--request-json") + 1]
                    ).read_text(encoding="utf-8")
                )
                if command[command.index("vf-vault") + 1] == "record-use":
                    self.recorded_ids.extend(
                        int(item)
                        for item in request.get("asset_ids", [])
                    )
            return {"ok": True, "recorded": [7], "missing": []}

    runner = _Runner()
    result = broll_pipeline.apply_broll_project(
        output_dir=tmp_path / "broll_out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "valid_real",
                "local_path": str(real_image),
                "kind": "image",
                "start_sec": 0.2,
                "end_sec": 1.2,
                "provider": "vf_vault",
                "candidate_id": "vault-7",
                "vault_asset_id": 7,
            },
            {
                "asset_id": "missing_id",
                "local_path": str(real_image),
                "kind": "image",
                "start_sec": 1.4,
                "end_sec": 2.4,
                "provider": "vf_vault",
                "candidate_id": "vault-999",
                "vault_asset_id": 999,
            },
            {
                "asset_id": "synthetic_id",
                "local_path": str(synthetic_image),
                "kind": "image",
                "start_sec": 2.6,
                "end_sec": 3.6,
                "provider": "vf_vault",
                "candidate_id": "vault-8",
                "vault_asset_id": 8,
            },
        ],
        vault_data_dir=vault_dir,
        vault_runner=runner,
        defer_compile=True,
        generate_review_html=False,
    )
    assert 7 in runner.recorded_ids
    assert 8 not in runner.recorded_ids
    assert 999 not in runner.recorded_ids
    assert not any(
        warning.startswith("vault_asset_id_not_found")
        or warning.startswith("vault_record_use_failed")
        for warning in result.warnings
    )


def test_orchestrator_cli_offline_and_shared_catalog_fields(
    tmp_path: Path,
) -> None:
    parser = studio_cli.build_parser()
    args = parser.parse_args(
        [
            "run",
            str(tmp_path / "video.mp4"),
            "--offline",
            "--shared-broll-catalog",
            str(tmp_path / "shared.json"),
        ]
    )
    spec = studio_cli._spec_from_args(args, mode="single")
    assert spec.offline is True
    assert spec.allow_external_fallback is False
    assert spec.audio_allow_external_fallback is False
    assert spec.shared_broll_catalog_path == str(
        tmp_path / "shared.json"
    )
