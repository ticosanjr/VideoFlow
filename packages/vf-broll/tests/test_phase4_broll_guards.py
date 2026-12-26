"""Phase 4 guards: spacing, full-cover pool reuse, cache and filter stats."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image
from vf_core.contracts import (
    JobState,
    MediaInputSpec,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

from vf_broll.models import BrollPlacement, BrollSlotSuggestion
from vf_broll.pipeline import apply_broll_project
from vf_broll.providers import load_filter_stats, search_broll, search_broll_batch
from vf_broll.slot_selector import (
    enforce_broll_spacing,
    select_broll_pool_sequence,
)

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _slot(start: float, end: float) -> BrollSlotSuggestion:
    return BrollSlotSuggestion(
        start_sec=start,
        end_sec=end,
        suggested_queries=["cidade carro"],
    )


def _make_video(
    path: Path,
    *,
    seconds: float,
    color: str = "blue",
    with_audio: bool = True,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args: list[str] = [
        find_ffmpeg(),
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
    ]
    if with_audio:
        args += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
        ]
    args += [
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    run_ffmpeg_safe(args, timeout=120.0, stage="phase4_test_video")
    return path


def _make_source_clip(path: Path, *, seconds: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=960x540:rate=15:duration={seconds}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="phase4_test_source_video",
    )
    return path


def _make_png(path: Path, color: tuple[int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1920, 1080
    yy, xx = np.mgrid[0:height, 0:width]
    pattern = (((xx // 24 + yy // 24) % 2) * 36 - 18).astype(np.int16)
    base = np.asarray(color, dtype=np.int16)
    array = np.clip(base[None, None, :] + pattern[:, :, None], 0, 255).astype(
        np.uint8
    )
    Image.fromarray(array, mode="RGB").save(path, format="PNG")
    return path


def _job_fixture(
    tmp_path: Path,
    base_video: Path,
    *,
    duration_sec: float,
    inputs: list[MediaInputSpec] | None = None,
) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    total_frames = int(round(duration_sec * FPS))
    asset = KdenliveAsset(
        asset_id="source",
        path=str(base_video.resolve()),
        kind="video",
        duration_frames=total_frames,
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=total_frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(base_video.resolve()),
        edited_duration_sec=duration_sec,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="phase4-job",
        project_dir=str(work),
        source_video=str(base_video.resolve()),
        base_video=str(base_video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        completed_stages=["cut"],
        inputs=list(inputs or []),
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_enforce_broll_spacing_standard_desert_and_micro_gap() -> None:
    slots = enforce_broll_spacing(
        [_slot(5.0, 10.0), _slot(100.0, 105.0)],
        120.0,
        max_gap_sec=35.0,
        min_gap_sec=3.0,
        coverage_mode="standard",
    )
    assert len(slots) >= 3
    gaps = [
        following.start_sec - previous.end_sec
        for previous, following in zip(slots, slots[1:], strict=False)
    ]
    assert all(gap == 0.0 or 3.0 - 1e-6 <= gap <= 35.0 + 1e-6 for gap in gaps)
    assert max(gaps) <= 35.0 + 1e-6

    micro = enforce_broll_spacing(
        [_slot(5.0, 10.0), _slot(12.0, 15.0)],
        60.0,
        coverage_mode="standard",
    )
    assert len(micro) == 2
    assert micro[1].start_sec == micro[0].end_sec
    assert micro[1].end_sec - micro[1].start_sec == 3.0


def test_enforce_broll_spacing_full_cover_target_and_contiguity() -> None:
    for duration in (60.0, 120.0, 660.0):
        slots = enforce_broll_spacing(
            [_slot(0.0, duration)],
            duration,
            coverage_mode="full",
        )
        assert slots
        assert slots[0].start_sec == 0.0
        assert slots[-1].end_sec == duration
        durations = [item.end_sec - item.start_sec for item in slots]
        assert min(durations) >= 5.0 - 1e-6
        assert max(durations) <= 7.5 + 1e-6
        for previous, following in zip(slots, slots[1:], strict=False):
            assert following.start_sec == previous.end_sec
            assert following.transition == "cut"
        assert abs(sum(durations) - duration) < 1e-4


def test_apply_broll_post_clamp_micro_gap_is_removed(tmp_path: Path) -> None:
    base = _make_video(tmp_path / "base.mp4", seconds=12.0)
    clip = _make_video(tmp_path / "short_clip.mp4", seconds=3.8, color="green")
    job_path = _job_fixture(tmp_path, base, duration_sec=12.0)
    output = tmp_path / "out"
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="short_a",
                local_path=str(clip),
                kind="video",
                start_sec=0.0,
                end_sec=3.8,
                source_in_sec=0.0,
                motion="static",
                fit_mode="cover",
            ),
            BrollPlacement(
                asset_id="short_b",
                local_path=str(clip),
                kind="video",
                start_sec=5.0,
                end_sec=8.8,
                source_in_sec=0.0,
                motion="static",
                fit_mode="cover",
            ),
        ],
        allow_duplicates=True,
        generate_review_html=False,
        defer_compile=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    entries = sorted(manifest.assets, key=lambda asset: asset.start_sec)
    assert len(entries) == 2
    gap = entries[1].start_sec - entries[0].end_sec
    assert gap == 0.0 or gap >= 3.0 - 1e-6


def test_full_cover_pool_slicing_and_balanced_round_robin(tmp_path: Path) -> None:
    base = _make_video(tmp_path / "base30.mp4", seconds=30.0)
    source = _make_source_clip(tmp_path / "source18.mp4", seconds=18.0)
    image = _make_png(tmp_path / "photo.png", (40, 120, 200))
    job_path = _job_fixture(
        tmp_path,
        base,
        duration_sec=30.0,
        inputs=[
            MediaInputSpec(path=str(source.resolve()), role="b_roll_source")
        ],
    )
    output = tmp_path / "full_out"
    placements = [
        {
            "asset_id": f"slot_{index}",
            "candidate_id": "same-photo",
            "local_path": str(image),
            "kind": "image",
            "start_sec": index * 3.0,
            "end_sec": (index + 1) * 3.0,
            "motion": "static",
        }
        for index in range(10)
    ]
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=placements,
        full_cover=True,
        allow_duplicates=True,
        generate_review_html=False,
        defer_compile=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    entries = sorted(manifest.assets, key=lambda asset: asset.start_sec)
    assert entries
    assert entries[0].start_sec == 0.0
    assert entries[-1].end_sec == pytest.approx(30.0, abs=1e-3)
    durations = [entry.end_sec - entry.start_sec for entry in entries]
    assert all(5.0 - 1e-3 <= item <= 7.5 + 1e-3 for item in durations)
    for previous, following in zip(entries, entries[1:], strict=False):
        assert following.start_sec <= previous.end_sec + 1e-3
        assert following.start_sec >= previous.end_sec - 1e-3
    resources = [str(entry.meta.get("candidate_id") or entry.path) for entry in entries]
    keys = [Path(entry.path).resolve() for entry in entries]
    assert len(set(keys)) >= 3
    assert all(
        left != right for left, right in zip(keys, keys[1:], strict=False)
    )
    usage: dict[Path, int] = {}
    for key in keys:
        usage[key] = usage.get(key, 0) + 1
    assert max(usage.values()) - min(usage.values()) <= 1
    slice_ids = [
        candidate_id
        for candidate_id in resources
        if str(candidate_id).startswith("brollsrc-")
    ]
    assert len(slice_ids) >= 2
    assert len(set(slice_ids)) >= 2
    catalog = json.loads(
        (output / "broll_catalog.json").read_text(encoding="utf-8")
    ) if (output / "broll_catalog.json").is_file() else {}
    assert isinstance(catalog, dict)


def test_shared_cache_reused_without_reencode_between_projects(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from vf_broll import pipeline as broll_pipeline

    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    base = _make_video(tmp_path / "cache_base.mp4", seconds=6.0)
    clip = _make_video(tmp_path / "cache_clip.mp4", seconds=2.0, color="red")
    image = _make_png(tmp_path / "cache_photo.png", (200, 40, 40))
    job_path = _job_fixture(tmp_path, base, duration_sec=6.0)
    shared_cache = tmp_path / "shared_cache"
    placements = [
        {
            "asset_id": "cache_video",
            "local_path": str(clip),
            "kind": "video",
            "start_sec": 0.0,
            "end_sec": 1.5,
            "motion": "static",
            "fit_mode": "cover",
        },
        {
            "asset_id": "cache_image",
            "local_path": str(image),
            "kind": "image",
            "start_sec": 3.0,
            "end_sec": 4.5,
            "motion": "static",
            "fit_mode": "cover",
        },
    ]
    ffmpeg_prepare_calls: list[str] = []
    original_run = broll_pipeline.run_ffmpeg_safe

    def counting_run(argv, **kwargs):
        stage = str(kwargs.get("stage") or "")
        if stage.startswith("broll_prepare_"):
            ffmpeg_prepare_calls.append(stage)
        return original_run(argv, **kwargs)

    monkeypatch.setattr(broll_pipeline, "run_ffmpeg_safe", counting_run)
    first = apply_broll_project(
        output_dir=tmp_path / "cache_project_1",
        job_state_path=job_path,
        placements=placements,
        shared_cache_dir=shared_cache,
        generate_review_html=False,
        defer_compile=True,
    )
    assert first.manifest_path
    assert len(ffmpeg_prepare_calls) == 1
    second = apply_broll_project(
        output_dir=tmp_path / "cache_project_2",
        job_state_path=job_path,
        placements=placements,
        shared_cache_dir=shared_cache,
        generate_review_html=False,
        defer_compile=True,
    )
    assert second.manifest_path
    assert len(ffmpeg_prepare_calls) == 1
    cached = list((shared_cache / "prepared_broll").glob("*.mkv"))
    assert len(cached) == 1
    first_manifest = read_json_model(Path(first.manifest_path), StageManifest)
    second_manifest = read_json_model(Path(second.manifest_path), StageManifest)
    first_video = next(asset for asset in first_manifest.assets if asset.kind == "video")
    second_video = next(asset for asset in second_manifest.assets if asset.kind == "video")
    assert Path(first_video.path).stat().st_ino == Path(second_video.path).stat().st_ino


def test_filter_stats_records_rejections_without_warning_spam(tmp_path: Path) -> None:
    image_bytes = (tmp_path / "img.png")
    Image.new("RGB", (1920, 1080), (120, 20, 20)).save(image_bytes, format="PNG")
    payload_bytes = image_bytes.read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.openverse.org":
            results = [
                {
                    "id": "ov-good",
                    "title": "cidade carro panorama",
                    "license": "cc0",
                    "url": "https://cdn.test/good.png",
                    "foreign_landing_url": "https://openverse.test/good",
                    "width": 1920,
                    "height": 1080,
                }
            ]
            for index in range(50):
                results.append(
                    {
                        "id": f"ov-noise-{index}",
                        "title": f"zzz unrelated thing {index}",
                        "license": "cc0",
                        "url": f"https://cdn.test/noise{index}.png",
                        "foreign_landing_url": "https://openverse.test/noise",
                        "width": 1920,
                        "height": 1080,
                    }
                )
            return httpx.Response(200, json={"results": results})
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=payload_bytes)
        return httpx.Response(404)

    output = tmp_path / "filter_out"
    results, warnings = search_broll_batch(
        ["cidade carro panorama"],
        output,
        kind="image",
        orientation="landscape",
        limit=7,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert warnings == []
    assert "warnings_truncated_count" not in warnings
    stats = load_filter_stats(output)
    assert stats["low_relevance_match"] == 41
    assert stats["total"] >= 41
    assert results[0]["filter_stats"]["low_relevance_match"] == 41
    queries_doc = json.loads(
        (output / "broll_api_queries.json").read_text(encoding="utf-8")
    )
    assert queries_doc["filter_stats"]["low_relevance_match"] == 41
    assert queries_doc["filter_stats"]["by_query"]["cidade carro panorama"][
        "low_relevance_match"
    ] == 41



def test_enforce_broll_spacing_closes_600s_deserts_everywhere() -> None:
    slots = [
        _slot(5.0, 10.0),
        _slot(74.25, 79.0),
        _slot(133.30, 138.0),
        _slot(500.0, 505.0),
    ]
    spaced = enforce_broll_spacing(
        slots,
        600.0,
        max_gap_sec=35.0,
        min_gap_sec=3.0,
        coverage_mode="sparse",
    )
    assert spaced
    assert spaced[0].start_sec <= 35.0 + 1e-6
    gaps = [
        following.start_sec - previous.end_sec
        for previous, following in zip(spaced, spaced[1:], strict=False)
    ]
    assert all(gap <= 35.0 + 1e-6 for gap in gaps)
    assert max(gaps) <= 35.0 + 1e-6


def test_search_broll_falls_back_to_complementary_video_slices_locally(
    tmp_path: Path,
) -> None:
    pool = tmp_path / "pool"
    pool.mkdir()
    _make_source_clip(pool / "long_pool_source.mp4", seconds=10.0)

    class _EmptyVaultRunner:
        def __init__(self) -> None:
            self.calls = 0

        def __call__(self, command: list[str], **_kwargs: object) -> dict[str, object]:
            self.calls += 1
            subcommand = command[command.index("vf-vault") + 1]
            if subcommand == "query-json":
                return {"ok": True, "count": 0, "results": []}
            if subcommand == "catalog-enum":
                return {
                    "tags_by_type": {
                        "video": [],
                        "image": [],
                        "sfx": [],
                        "music": [],
                    },
                    "labels": [],
                    "audio_ids": {"sfx": [], "music": []},
                    "updated_at_utc": "2026-01-01T00:00:00+00:00",
                }
            return {"ok": True}

    http_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        http_calls["count"] += 1
        return httpx.Response(500, request=request)

    candidates, warnings = search_broll(
        "city street night",
        tmp_path / "search_out",
        kind="image",
        orientation="landscape",
        limit=2,
        local_media_dir=pool,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_only",
        allow_external_fallback=False,
        vault_runner=_EmptyVaultRunner(),
        use_cache=False,
    )
    assert http_calls["count"] == 0
    assert len(candidates) == 2
    assert all(candidate.kind == "video" for candidate in candidates)
    paths = [str(Path(candidate.local_path).resolve()) for candidate in candidates]
    assert len(set(paths)) == 2
    assert all(Path(path).is_file() for path in paths)
    assert "gap_unfilled" not in warnings


def test_apply_broll_closes_sparse_gaps_with_unique_pool(tmp_path: Path) -> None:
    base = _make_video(tmp_path / "base.mp4", seconds=2.0)
    source = _make_source_clip(tmp_path / "source18.mp4", seconds=18.0)
    images = [
        _make_png(tmp_path / f"photo_{index}.png", (30 + index * 25, 90, 150))
        for index in range(5)
    ]
    job_path = _job_fixture(
        tmp_path,
        base,
        duration_sec=180.0,
        inputs=[
            MediaInputSpec(path=str(source.resolve()), role="b_roll_source")
        ],
    )
    placements = [
        {
            "asset_id": f"slot_{index}",
            "local_path": str(images[index]),
            "kind": "image",
            "start_sec": start,
            "end_sec": start + 5.0,
            "motion": "zoom_in",
            "fit_mode": "cover",
        }
        for index, start in enumerate((5.0, 50.0, 100.0, 125.0, 150.0))
    ]
    result = apply_broll_project(
        output_dir=tmp_path / "sparse_out",
        job_state_path=job_path,
        placements=placements,
        forbid_any_source_reuse=True,
        generate_review_html=False,
        defer_compile=True,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    entries = sorted(manifest.assets, key=lambda asset: asset.start_sec)
    assert entries
    assert entries[0].start_sec <= 35.0 + 1e-6
    assert 180.0 - entries[-1].end_sec <= 35.0 + 1e-6
    gaps = [
        following.start_sec - previous.end_sec
        for previous, following in zip(entries, entries[1:], strict=False)
    ]
    assert gaps
    assert max(gaps) <= 35.0 + 1e-6
    resources = [str(Path(entry.path).resolve()) for entry in entries]
    assert len(set(resources)) == len(resources)
    assert not any(
        warning.startswith("broll_duplicate_source_detected")
        for warning in result.warnings
    )


def test_select_broll_pool_sequence_warns_when_reuse_cap_exceeded() -> None:
    warnings: list[str] = []
    descriptors = [
        {
            "local_path": "/tmp/only.png",
            "kind": "image",
            "candidate_id": "only",
        }
    ]
    sequence = select_broll_pool_sequence(
        descriptors,
        10,
        warnings_out=warnings,
        seed=1,
    )
    assert len(sequence) == 10
    assert any(
        warning.startswith("broll_pool_reuse_cap_exceeded")
        for warning in warnings
    )


def _make_portrait_video(path: Path, *, seconds: float = 2.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=green:s=720x1280:d={seconds}:r={FPS}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="phase3_portrait_video",
    )
    return path


def test_online_low_resolution_candidates_rejected_with_filter_stat(
    tmp_path: Path,
) -> None:
    from io import BytesIO

    from PIL import Image

    from vf_broll.providers import load_filter_stats

    def _png(width: int, height: int) -> bytes:
        buffer = BytesIO()
        Image.new("RGB", (width, height), (120, 80, 40)).save(
            buffer,
            format="PNG",
        )
        return buffer.getvalue()

    low_bytes = _png(640, 360)
    hd_bytes = _png(1920, 1080)

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.openverse.org" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-low",
                            "title": "cidade carro panorama",
                            "license": "cc0",
                            "url": "https://cdn.test/low.png",
                            "foreign_landing_url": "https://openverse.test/low",
                            "width": 640,
                            "height": 360,
                        },
                        {
                            "id": "ov-hd",
                            "title": "cidade carro panorama",
                            "license": "cc0",
                            "url": "https://cdn.test/hd.png",
                            "foreign_landing_url": "https://openverse.test/hd",
                            "width": 1920,
                            "height": 1080,
                        },
                    ]
                },
            )
        if str(request.url).endswith("/low.png"):
            return httpx.Response(200, content=low_bytes)
        if str(request.url).endswith("/hd.png"):
            return httpx.Response(200, content=hd_bytes)
        return httpx.Response(404)

    output = tmp_path / "low_res_out"
    results, _warnings = search_broll_batch(
        ["cidade carro panorama"],
        output,
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    items = results[0]["items"]
    assert [item.candidate_id for item in items] == ["openverse-ov-hd"]
    stats = load_filter_stats(output)
    assert stats["low_resolution_rejected"] == 1
    assert results[0]["filter_stats"]["low_resolution_rejected"] == 1


def test_hd_image_pool_passes_with_zero_low_resolution_rejections(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import load_filter_stats

    media = tmp_path / "hd_pool"
    media.mkdir()
    for index in range(4):
        _make_png(media / f"hd_{index}.png", (40 + index * 30, 100, 180))
    output = tmp_path / "hd_out"
    results, _warnings = search_broll(
        "cidade carro panorama",
        output,
        kind="image",
        orientation="landscape",
        limit=10,
        local_media_dir=media,
        providers=["local"],
        source_mode="online_only",
        use_cache=False,
    )
    assert len(results) == 4
    stats = load_filter_stats(output)
    assert stats["low_resolution_rejected"] == 0


def test_apply_broll_varies_motion_and_transition_without_consecutive_repeat(
    tmp_path: Path,
) -> None:
    base = _make_video(tmp_path / "motion_base.mp4", seconds=12.0)
    job_path = _job_fixture(tmp_path, base, duration_sec=12.0)
    images = [
        _make_png(tmp_path / f"motion_{index}.png", (30 + index * 40, 90, 150))
        for index in range(4)
    ]
    placements = [
        {
            "asset_id": f"motion_slot_{index}",
            "local_path": str(image),
            "kind": "image",
            "start_sec": 0.5 + index * 2.5,
            "end_sec": 2.0 + index * 2.5,
        }
        for index, image in enumerate(images)
    ]
    result = apply_broll_project(
        output_dir=tmp_path / "motion_out",
        job_state_path=job_path,
        placements=placements,
        defer_compile=True,
        generate_review_html=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_like = sorted(
        (asset for asset in manifest.assets if asset.kind == "image"),
        key=lambda asset: float(asset.start_sec),
    )
    assert len(music_like) >= 4
    motions = [str(asset.meta.get("motion") or "") for asset in music_like]
    transitions = [str(asset.meta.get("transition") or "") for asset in music_like]
    assert all(
        left != right
        for left, right in zip(motions, motions[1:], strict=False)
    )
    assert all(
        left != right
        for left, right in zip(transitions, transitions[1:], strict=False)
    )


def test_apply_broll_rejects_portrait_video_cover_in_landscape(
    tmp_path: Path,
) -> None:
    base = _make_video(tmp_path / "base_landscape.mp4", seconds=6.0)
    portrait = _make_portrait_video(tmp_path / "portrait.mp4")
    job_path = _job_fixture(tmp_path, base, duration_sec=6.0)
    with pytest.raises(ValueError, match="portrait_video_cover_rejected"):
        apply_broll_project(
            output_dir=tmp_path / "portrait_out",
            job_state_path=job_path,
            placements=[
                BrollPlacement(
                    asset_id="portrait_cover",
                    local_path=str(portrait),
                    kind="video",
                    start_sec=0.5,
                    end_sec=2.0,
                    motion="zoom_in",
                    fit_mode="cover",
                )
            ],
            defer_compile=True,
            generate_review_html=False,
        )


def test_apply_broll_records_vault_use_and_warns_when_vault_offline(
    tmp_path: Path,
) -> None:
    class _RecordRunner:
        def __init__(self, *, fail: bool = False) -> None:
            self.fail = fail
            self.calls: list[tuple[str, dict[str, object] | None]] = []

        def __call__(
            self,
            command: list[str],
            **_kwargs: object,
        ) -> dict[str, object]:
            subcommand = command[command.index("vf-vault") + 1]
            request: dict[str, object] | None = None
            if "--request-json" in command:
                request_path = Path(command[command.index("--request-json") + 1])
                request = json.loads(
                    request_path.read_text(encoding="utf-8")
                )
            self.calls.append((subcommand, request))
            if subcommand == "record-use":
                if self.fail:
                    raise TimeoutError("vault offline")
                ids = request.get("asset_ids", []) if request else []
                return {"ok": True, "recorded": ids, "missing": []}
            return {"ok": True}

    base = _make_video(tmp_path / "vault_base.mp4", seconds=6.0)
    images = [
        _make_png(tmp_path / f"vault_{index}.png", (80 + index * 20, 120, 180))
        for index in range(3)
    ]
    job_path = _job_fixture(tmp_path, base, duration_sec=6.0)
    placements = [
        {
            "asset_id": "vault_a",
            "local_path": str(images[0]),
            "kind": "image",
            "start_sec": 0.2,
            "end_sec": 1.2,
            "provider": "local",
            "vault_asset_id": 42,
        },
        {
            "asset_id": "vault_b",
            "local_path": str(images[1]),
            "kind": "image",
            "start_sec": 1.5,
            "end_sec": 2.5,
            "provider": "vf_vault",
            "vault_asset_id": 43,
        },
        {
            "asset_id": "vault_unapproved",
            "local_path": str(images[2]),
            "kind": "image",
            "start_sec": 3.0,
            "end_sec": 4.0,
            "provider": "vf_vault",
            "approved": False,
            "vault_asset_id": 44,
        },
    ]
    runner = _RecordRunner()
    result = apply_broll_project(
        output_dir=tmp_path / "vault_out",
        job_state_path=job_path,
        placements=placements,
        vault_data_dir=tmp_path / "vault-data",
        vault_runner=runner,
        defer_compile=True,
        generate_review_html=False,
    )
    record_calls = [
        request
        for subcommand, request in runner.calls
        if subcommand == "record-use"
    ]
    assert record_calls
    recorded_ids = {
        int(item)
        for request in record_calls
        for item in (request or {}).get("asset_ids", [])
    }
    assert {42, 43} <= recorded_ids
    assert 44 not in recorded_ids
    assert not any(
        warning.startswith("vault_record_use_failed")
        for warning in result.warnings
    )

    offline_runner = _RecordRunner(fail=True)
    offline = apply_broll_project(
        output_dir=tmp_path / "vault_offline_out",
        job_state_path=job_path,
        placements=placements[:1],
        vault_data_dir=tmp_path / "vault-data",
        vault_runner=offline_runner,
        defer_compile=True,
        generate_review_html=False,
    )
    assert any(
        warning.startswith("vault_record_use_failed")
        for warning in offline.warnings
    )
