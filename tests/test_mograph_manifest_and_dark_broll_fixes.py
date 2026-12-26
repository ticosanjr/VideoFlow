"""Fase 2: camera_fx sem micro gaps, manifests MoGraph e B-roll Dark real."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image
from vf_broll import providers
from vf_broll.pipeline import apply_broll_project
from vf_mograph.models import MotionRenderManifest
from vf_mograph.pipeline import (
    _ensure_motion_asset_manifest,
    apply_motion_project,
)

from vf_core.contracts import (
    AssetTimingMeta,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.edit_plan import BrollIntent, EditPlan
from vf_core.envelope import (
    BaseTimeline,
    _apply_v1_camera_fx,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.recipe_spec import load_recipe_spec
from vf_core.results_audit import audit_kdenlive_xml

ROOT = Path(__file__).resolve().parents[1]
WIDTH = 320
HEIGHT = 180
FPS = 30


def _make_alpha_webm(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            find_ffmpeg(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=64x64:d=0.2:r=5",
            "-vf",
            "format=rgba,geq=r=255:g=0:b=0:a='if(lt(X,W/2),0,255)'",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    return path


def _motion_job(tmp_path: Path, duration_sec: float = 30.0) -> Path:
    work = tmp_path / "motion_job"
    work.mkdir(parents=True, exist_ok=True)
    video = work / "base.mp4"
    video.write_bytes(b"fake-base")
    frames = int(round(duration_sec * FPS))
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=duration_sec,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=frames,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=duration_sec,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=duration_sec,
                source_start_sec=0.0,
                source_end_sec=duration_sec,
                text="teste de manifests",
                words=[
                    EditedWord(
                        word="teste",
                        edited_start_sec=0.0,
                        edited_end_sec=duration_sec,
                        source_start_sec=0.0,
                        source_end_sec=duration_sec,
                    )
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="phase2-motion-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video=str(video.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
        inputs=[],
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_camera_fx_micro_clip_between_long_clips_audits_clean(
    tmp_path: Path,
) -> None:
    profile = KdenliveProfile(
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    clip_specs = [(0, 90), (90, 11), (101, 90)]
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=start,
            duration_frames=duration,
            av_group_key=f"cut-{index}",
        )
        for index, (start, duration) in enumerate(clip_specs)
    ]
    keyframes = [
        {"frame_offset": 0, "x": 0, "y": 0, "width": 1280, "height": 720},
        {"frame_offset": 40, "x": -64, "y": -36, "width": 1408, "height": 792},
        {"frame_offset": 115, "x": -64, "y": -36, "width": 1408, "height": 792},
        {"frame_offset": 155, "x": -64, "y": -36, "width": 1408, "height": 792},
        {"frame_offset": 190, "x": -64, "y": -36, "width": 1408, "height": 792},
    ]
    camera_items = [
        {
            "start_sec": 0.0,
            "end_sec": 191 / 30,
            "effect": "zoom_in",
            "keyframes": keyframes,
        }
    ]
    applied = _apply_v1_camera_fx(
        KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        camera_items,
        profile,
    )
    assert sum(clip.duration_frames for clip in applied.clips) == 191
    micro = next(
        clip for clip in applied.clips if clip.timeline_in_frame == 90
    )
    assert micro.duration_frames == 11
    assert micro.transform_keyframes == []
    transformed = [
        clip for clip in applied.clips if clip.transform_keyframes
    ]
    assert len(transformed) == 1
    last = transformed[0].transform_keyframes[-1]
    assert (last.x, last.y, last.width, last.height) == (0, 0, 1280, 720)

    source = tmp_path / "source.mp4"
    source.write_bytes(b"camera fx source")
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=round(191 / 30, 6),
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=191,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = tmp_path / "base_gap.json"
    write_json_atomic(base_path, timeline)
    motion_path = tmp_path / "motion_gap.json"
    write_json_atomic(
        motion_path,
        StageManifest(
            stage="motion",
            base_video=str(source),
            assets=[],
            created_at_utc=datetime.now(UTC).isoformat(),
            meta={"v1_camera_fx": camera_items},
        ),
    )
    job = JobState(
        job_id="phase2-camera-gap",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path.resolve()),
        completed_stages=["cut"],
        manifests={"motion": str(motion_path.resolve())},
    )
    job_path = tmp_path / "job_gap.json"
    write_json_atomic(job_path, job)
    output = tmp_path / "camera_gap.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    findings = audit_kdenlive_xml(output)
    camera_codes = {
        str(item.get("code") or "")
        for item in findings
        if str(item.get("code") or "").startswith(("camera_fx_", "qtblend_"))
    }
    assert camera_codes == set()


def test_motion_apply_writes_manifest_for_all_12_webm_assets(
    tmp_path: Path,
) -> None:
    job_path = _motion_job(tmp_path, duration_sec=30.0)
    template_webm = _make_alpha_webm(tmp_path / "card_source.webm")
    items: list[dict[str, Any]] = []
    for index in range(1, 13):
        dest = tmp_path / f"mograph_{index:02d}.webm"
        dest.write_bytes(template_webm.read_bytes())
        write_json_atomic(
            Path(f"{dest}.manifest.json"),
            MotionRenderManifest(
                path=str(dest.resolve()),
                template="site_3d" if index == 12 else "stat",
                has_alpha=True,
                timing=AssetTimingMeta(
                    duration_ms=1000,
                    peak_frame_ms=160,
                    aspect="landscape_16_9",
                    has_alpha=True,
                    content_hash="hash-mograph",
                ),
            ),
        )
        items.append(
            {
                "asset_id": f"mograph_{index:02d}",
                "kind": "graphic",
                "start_sec": float((index - 1) * 2.0),
                "end_sec": float((index - 1) * 2.0 + 1.0),
                "local_path": str(dest),
                "allow_broll_overlap": True,
            }
        )
    result = apply_motion_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        items=items,
        generate_review_html=False,
    )
    assert result.status == "completed"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    webm_assets = [
        asset
        for asset in manifest.assets
        if asset.path.casefold().endswith(".webm")
    ]
    assert len(webm_assets) == 12
    for asset in webm_assets:
        sidecar = Path(f"{asset.path}.manifest.json")
        assert sidecar.is_file(), asset.asset_id
        parsed = read_json_model(sidecar, MotionRenderManifest)
        assert parsed.timing is not None, asset.asset_id
    ids = {asset.asset_id for asset in webm_assets}
    assert "mograph_12" in ids
    assert "motion_manifest_missing:mograph_12" not in result.warnings


def test_ensure_motion_asset_manifest_creates_atomic_sidecar_for_site3d(
    tmp_path: Path,
) -> None:
    webm = _make_alpha_webm(tmp_path / "site3d.webm")
    sidecar = _ensure_motion_asset_manifest(
        webm,
        template_name="site_3d",
        has_alpha=True,
        duration_sec=2.0,
        width=320,
        height=180,
    )
    assert sidecar == Path(f"{webm}.manifest.json")
    parsed = read_json_model(sidecar, MotionRenderManifest)
    assert parsed.template == "site_3d"
    assert parsed.has_alpha is True
    assert parsed.timing is not None
    assert parsed.timing.duration_ms == 2000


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


def test_vault_record_use_skips_missing_synthetic_and_keeps_valid_real(
    tmp_path: Path,
) -> None:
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
        profile=KdenliveProfile(width=640, height=360, fps_num=30, fps_den=1),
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
        job_id="phase2-vault-job",
        project_dir=str(tmp_path),
        source_video=str(base),
        base_video=str(base),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    import numpy as np

    yy, xx = np.mgrid[0:720, 0:1280]
    pattern = (((xx // 16 + yy // 16) % 2) * 36 - 18).astype(np.int16)
    base_px = np.asarray((30, 120, 200), dtype=np.int16)
    pixels = np.clip(
        base_px[None, None, :] + pattern[:, :, None], 0, 255
    ).astype(np.uint8)
    real_image = tmp_path / "real.png"
    Image.fromarray(pixels, mode="RGB").save(real_image, format="PNG")
    synthetic_image = (
        tmp_path / "showcase_fixtures" / "vault_clip_fake.png"
    )
    synthetic_image.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(pixels, mode="RGB").save(
        synthetic_image,
        format="PNG",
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
            self.calls: list[dict[str, Any]] = []

        def __call__(
            self,
            command: list[str],
            **_kwargs: object,
        ) -> dict[str, Any]:
            if "--request-json" in command:
                request = json.loads(
                    Path(command[command.index("--request-json") + 1]).read_text(
                        encoding="utf-8"
                    )
                )
                self.calls.append(request)
            return {"ok": True, "recorded": [7], "missing": []}

    runner = _Runner()
    placements = [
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
    ]
    result = apply_broll_project(
        output_dir=tmp_path / "broll_out",
        job_state_path=job_path,
        placements=placements,
        vault_data_dir=vault_dir,
        vault_runner=runner,
        defer_compile=True,
        generate_review_html=False,
    )
    assert result.placement_count == 3
    recorded = [
        item
        for request in runner.calls
        for item in request.get("asset_ids", [])
    ]
    assert 7 in recorded
    assert 999 not in recorded
    assert 8 not in recorded
    assert not any(
        warning.startswith("vault_asset_id_not_found")
        for warning in result.warnings
    )
    assert not any(
        warning.startswith("vault_record_use_failed")
        for warning in result.warnings
    )


def test_runner_plan_strips_fixture_vault_ids_and_guards_synthetic_ids() -> None:
    import sys

    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import run_full_showcase as showcase_runner
    from vf_orchestrator.runner import (
        _vault_asset_is_active,
        _vault_has_real_broll_assets,
    )

    from vf_core.contracts import VaultEnumCatalog

    vault_enum = VaultEnumCatalog(
        schema_version=1,
        tags_by_type={
            "video": ["tema:tech"],
            "image": ["tema:tech"],
            "sfx": ["sfx:whoosh"],
            "music": ["music:tech"],
        },
        labels=[],
        audio_ids={"sfx": [], "music": []},
        updated_at_utc="2026-01-01T00:00:00+00:00",
    )
    plan = EditPlan(
        schema_version=1,
        recipe_slug="long_dark_full_broll",
        aspect_preset="landscape_16_9",
        edited_duration_sec=10.0,
        brolls=[
            BrollIntent(
                slot_id="b1",
                start_sec=0.0,
                end_sec=4.0,
                source="vault_id",
                kind="video",
                vault_asset_id=1,
                required_tags=["tema:tech"],
                query="",
            ),
            BrollIntent(
                slot_id="b2",
                start_sec=4.0,
                end_sec=8.0,
                source="vault_id",
                kind="image",
                vault_asset_id=2,
                required_tags=["tema:tech"],
                query="",
            ),
        ],
    )
    stripped = showcase_runner._strip_synthetic_broll_vault_ids(
        plan,
        vault_enum=vault_enum,
    )
    assert all(item.vault_asset_id is None for item in stripped.brolls)
    assert all(item.source == "vault_tags" for item in stripped.brolls)
    assert all(item.query for item in stripped.brolls)

    import tempfile

    with tempfile.TemporaryDirectory() as raw:
        data_dir = Path(raw) / "vault"
        real_file = Path(raw) / "real.png"
        real_file.write_bytes(b"real")
        fake_file = Path(raw) / "showcase_fixtures" / "vault_clip_01.png"
        fake_file.parent.mkdir(parents=True, exist_ok=True)
        fake_file.write_bytes(b"fake")
        _write_vault_db(
            data_dir,
            [
                (1, str(fake_file), "image", "approved", "Vault Showcase Photo 1"),
                (2, str(real_file), "image", "approved", "Real approved photo"),
                (3, str(real_file), "image", "inbox", "Inbox photo"),
            ],
        )
        assert _vault_asset_is_active(data_dir, 1) is False
        assert _vault_asset_is_active(data_dir, 2) is True
        assert _vault_asset_is_active(data_dir, 3) is False
        assert _vault_asset_is_active(data_dir, 999) is False
        assert _vault_has_real_broll_assets(data_dir) is True


def test_broll_search_batch_respects_timeout_budget_under_slow_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PEXELS_API_KEY", "test-pexels")
    monkeypatch.setenv("PIXABAY_API_KEY", "test-pixabay")
    for key in ("UNSPLASH_ACCESS_KEY", "COVERR_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    calls = {"count": 0}

    def slow_handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        time.sleep(0.16)
        return httpx.Response(
            200,
            json={"videos": [], "photos": [], "hits": []},
            request=request,
        )

    started = time.monotonic()
    results, warnings = providers.search_broll_batch(
        [
            {"query": f"dark tech office {index}", "kind": "video", "limit": 1}
            for index in range(4)
        ],
        tmp_path / "slow_out",
        providers=["pexels", "pixabay"],
        source_mode="online_only",
        use_cache=False,
        transport=httpx.MockTransport(slow_handler),
        batch_timeout_sec=0.35,
    )
    elapsed = time.monotonic() - started
    assert elapsed < 1.5
    assert len(results) == 4
    assert calls["count"] >= 1
    flat_warnings = [
        str(item)
        for entry in results
        for item in entry.get("warnings") or []
    ] + [str(item) for item in warnings]
    assert not any("worker_timeout" in item for item in flat_warnings)
    assert providers.MAX_REQUEST_TIMEOUT_SEC <= 12.0
    assert providers.DEFAULT_BATCH_TIMEOUT_SEC <= 45.0


def _make_real_video(path: Path, seconds: float = 12.0) -> Path:
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=960x540:rate=10:duration={seconds:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="phase2_dark_real_video",
    )
    return path


def test_dark_full_cover_slices_real_videos_before_insufficient_error(
    tmp_path: Path,
) -> None:
    base = _make_real_video(tmp_path / "base_dark.mp4", seconds=24.0)
    clip_a = _make_real_video(tmp_path / "api_real_a.mp4", seconds=12.0)
    clip_b = _make_real_video(tmp_path / "api_real_b.mp4", seconds=12.0)
    duration = 24.0
    frames = int(round(duration * 30))
    source_clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut",
    )
    timeline = BaseTimeline(
        source_video=str(base.resolve()),
        edited_duration_sec=duration,
        profile=KdenliveProfile(width=960, height=540, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(base.resolve()),
                kind="video",
                duration_frames=frames,
                width=960,
                height=540,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[source_clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[source_clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, timeline)
    transcript = EditedTranscript(
        source_video=str(base.resolve()),
        width=960,
        height=540,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=duration,
                source_start_sec=0.0,
                source_end_sec=duration,
                text="cobertura dark com videos reais",
                words=[
                    EditedWord(
                        word="cobertura",
                        edited_start_sec=0.0,
                        edited_end_sec=duration,
                        source_start_sec=0.0,
                        source_end_sec=duration,
                    )
                ],
            )
        ],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="phase2-dark-full-cover",
        project_dir=str(tmp_path),
        source_video=str(base.resolve()),
        base_video=str(base.resolve()),
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        hide_v1=True,
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    result = apply_broll_project(
        output_dir=tmp_path / "dark_out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "partial_a",
                "candidate_id": "pexels-video-a",
                "local_path": str(clip_a),
                "kind": "video",
                "start_sec": 0.0,
                "end_sec": 5.0,
                "motion": "static",
                "provider": "pexels",
                "license": "Pexels License",
            },
            {
                "asset_id": "partial_b",
                "candidate_id": "pexels-video-b",
                "local_path": str(clip_b),
                "kind": "video",
                "start_sec": 5.0,
                "end_sec": 10.0,
                "motion": "static",
                "provider": "pixabay",
                "license": "Pixabay License",
            },
        ],
        full_cover=True,
        allow_duplicates=True,
        reject_synthetic_media=True,
        defer_compile=True,
        generate_review_html=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    entries = sorted(manifest.assets, key=lambda item: item.start_sec)
    assert entries
    assert entries[0].start_sec == pytest.approx(0.0, abs=1e-3)
    assert entries[-1].end_sec == pytest.approx(duration, abs=0.05)
    covered = sum(
        max(0.0, item.end_sec - item.start_sec) for item in entries
    )
    assert covered >= duration - 0.05
    slice_files = sorted(
        (tmp_path / "dark_out" / "broll_source_slices").glob("*.mp4")
    )
    assert slice_files
    slice_durations = [
        float(probe_media(path).duration_sec) for path in slice_files[:2]
    ]
    assert all(4.0 - 0.2 <= value <= 8.0 + 0.2 for value in slice_durations)
    assert any(
        str(entry.meta.get("candidate_id") or "").startswith("brollsrc-")
        for entry in entries
    )


def test_long_dynamic_scene_map_fit_keeps_brolls_off_screen_recording(
    tmp_path: Path,
) -> None:
    import sys

    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import run_full_showcase as showcase_runner

    from vf_core.edit_plan import CameraFxIntent, MoGraphIntent
    from vf_core.scene_map import SceneMap, SceneSegment

    recipe = load_recipe_spec(ROOT / "recipes" / "long_dynamic_ready_16x9.md")
    assert recipe.slug == "long_dynamic_ready_16x9"
    plan = EditPlan(
        schema_version=1,
        recipe_slug="long_dynamic_ready_16x9",
        aspect_preset="landscape_16_9",
        edited_duration_sec=60.0,
        brolls=[
            BrollIntent(
                slot_id="b1",
                start_sec=2.0,
                end_sec=8.0,
                source="vault_tags",
                kind="video",
                required_tags=["tema:tech"],
                query="tech office",
            ),
            BrollIntent(
                slot_id="b2",
                start_sec=22.0,
                end_sec=28.0,
                source="vault_tags",
                kind="image",
                required_tags=["tema:tech"],
                query="tech office",
            ),
        ],
        mographs=[
            MoGraphIntent(
                slot_id="m1",
                start_sec=30.0,
                end_sec=35.0,
                template="lower_third",
                params={"name": "Teste"},
            )
        ],
        camera_fx=[
            CameraFxIntent(
                slot_id="c1",
                start_sec=36.0,
                end_sec=40.0,
                effect="zoom_in",
            )
        ],
        captions={
            "enabled": True,
            "mode": "smart",
            "safe_area_enforced": True,
        },
    )
    scene_map = SceneMap(
        source_video=str(tmp_path / "source.mp4"),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=15.0,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=15.0,
                end_sec=45.0,
                is_screen_recording=False,
            ),
            SceneSegment(
                start_sec=45.0,
                end_sec=60.0,
                is_screen_recording=False,
            ),
        ],
    )
    fitted = showcase_runner._fit_dynamic_plan_to_scene_map(
        plan,
        scene_map,
        duration=60.0,
        recipe=recipe,
    )
    screen_windows = [(0.0, 15.0)]
    for broll in fitted.brolls:
        assert not any(
            broll.start_sec < end - 1e-9 and broll.end_sec > start + 1e-9
            for start, end in screen_windows
        )
    assert [item.slot_id for item in fitted.brolls] == ["b2"]
    assert any(
        camera.start_sec == pytest.approx(2.0)
        and camera.end_sec == pytest.approx(8.0)
        and camera.effect in recipe.allowed_camera_fx
        for camera in fitted.camera_fx
    )


def test_high_retention_plan_covers_at_least_10_of_13_windows_with_sliced_videos(
    tmp_path: Path,
) -> None:
    import sys

    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import run_full_showcase as showcase_runner

    duration = 585.0
    sentences = [
        {
            "edited_start_sec": float(start),
            "edited_end_sec": min(duration, float(start) + 4.2),
            "text": f"Tecnologia dados escritorio cena {index}",
        }
        for index, start in enumerate(range(0, int(duration), 5))
    ]
    transcript = {
        "edited_duration_sec": duration,
        "sentences": sentences,
    }
    vault_enum = showcase_runner._default_vault_enum()
    videos = [
        {
            "id": 13 + index,
            "title": f"Vault Real Video {index:02d}",
            "tags": ["tema:tech", "tipo:video", "orient:landscape"],
            "required_tag": "tema:tech",
            "duration_sec": 12.0,
        }
        for index in range(10)
    ]
    images = [
        {
            "id": 123 + index,
            "title": f"Vault Real Image {index:02d}",
            "tags": ["tema:tech", "tipo:image", "orient:landscape"],
            "required_tag": "tema:tech",
        }
        for index in range(13)
    ]
    vault_info = {
        "catalog": vault_enum.model_dump(mode="json"),
        "video": videos[0],
        "image": images[0],
        "videos": videos,
        "images": images,
        "sfx": {},
        "sfx_items": [],
        "music": None,
        "music_items": [],
    }
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=duration,
        recipe=load_recipe_spec(ROOT / "recipes" / "teste_completo.md"),
        vault_enum=vault_enum,
        screenshot_path=str(tmp_path / "site.png"),
    )
    eligible = showcase_runner._high_retention_windows(duration, [])
    assert len(eligible) == 13
    video_windows = [
        (float(item.start_sec), float(item.end_sec))
        for item in plan.brolls
        if "foto" not in str(item.reason or "").casefold()
        and "imagem" not in str(item.reason or "").casefold()
        and "image" not in str(item.reason or "").casefold()
        and "photo" not in str(item.reason or "").casefold()
    ]
    image_windows = [
        (float(item.start_sec), float(item.end_sec))
        for item in plan.brolls
        if "foto" in str(item.reason or "").casefold()
        or "imagem" in str(item.reason or "").casefold()
        or "image" in str(item.reason or "").casefold()
        or "photo" in str(item.reason or "").casefold()
    ]
    covered = sum(
        1
        for start, end in eligible
        if any(b_start < end and b_end > start for b_start, b_end in video_windows)
        and any(b_start < end and b_end > start for b_start, b_end in image_windows)
    )
    assert covered >= 10
