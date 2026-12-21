"""Fase 3: timing de motion preservado via sidecar ``.webm.manifest.json``."""

from __future__ import annotations

import subprocess
from pathlib import Path

from vf_core.contracts import (
    AssetEntry,
    AssetTimingMeta,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, probe_webm_has_alpha
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

from vf_mograph.models import MotionRenderManifest
from vf_mograph.pipeline import apply_motion_project

WIDTH = 320
HEIGHT = 180
FPS = 30


def _make_alpha_webm(path: Path) -> Path:
    command = [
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
    ]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    assert probe_webm_has_alpha(path) is True
    return path


def _job_path(tmp_path: Path) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    video = work / "base.mp4"
    video.write_bytes(b"fake-base")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=120,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=4.0,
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
                duration_frames=120,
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
        edited_duration_sec=4.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=4.0,
                source_start_sec=0.0,
                source_end_sec=4.0,
                text="teste de timing",
                words=[
                    EditedWord(
                        word="teste",
                        edited_start_sec=0.0,
                        edited_end_sec=2.0,
                        source_start_sec=0.0,
                        source_end_sec=2.0,
                    ),
                    EditedWord(
                        word="timing",
                        edited_start_sec=2.0,
                        edited_end_sec=4.0,
                        source_start_sec=2.0,
                        source_end_sec=4.0,
                    ),
                ],
            )
        ],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="motion-timing-job",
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


def _write_sidecar(
    webm: Path,
    *,
    peak_frame_ms: int,
    duration_ms: int,
    content_hash: str,
) -> None:
    manifest = MotionRenderManifest(
        path=str(webm.resolve()),
        template="card:stat",
        aspect_preset="landscape_16_9",
        has_alpha=True,
        timing=AssetTimingMeta(
            duration_ms=duration_ms,
            peak_frame_ms=peak_frame_ms,
            aspect="landscape_16_9",
            has_alpha=True,
            content_hash=content_hash,
        ),
    )
    write_json_atomic(Path(f"{webm.resolve()}.manifest.json"), manifest)


def _graphic_asset(manifest: StageManifest, asset_id: str) -> AssetEntry:
    return next(asset for asset in manifest.assets if asset.asset_id == asset_id)


def test_apply_motion_project_preserves_sidecar_timing(tmp_path: Path) -> None:
    job_path = _job_path(tmp_path)
    webm = _make_alpha_webm(tmp_path / "card_source.webm")
    _write_sidecar(
        webm,
        peak_frame_ms=777,
        duration_ms=2000,
        content_hash="hash-card-abc",
    )
    result = apply_motion_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "card_timing",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "local_path": str(webm),
                "allow_broll_overlap": True,
            }
        ],
        generate_review_html=False,
    )
    assert result.status == "completed"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = _graphic_asset(manifest, "card_timing")
    timing = asset.meta["timing"]
    assert timing["peak_frame_ms"] == 777
    assert timing["duration_ms"] == 2000
    assert timing["content_hash"] == "hash-card-abc"
    assert timing["has_alpha"] is True
    assert manifest.meta["asset_timings"]["card_timing"] == timing


def test_apply_motion_project_missing_sidecar_falls_back_with_warning(
    tmp_path: Path,
) -> None:
    job_path = _job_path(tmp_path)
    webm = _make_alpha_webm(tmp_path / "card_missing.webm")
    result = apply_motion_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "card_missing",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "local_path": str(webm),
            }
        ],
        generate_review_html=False,
    )
    assert result.status == "completed"
    assert "motion_manifest_missing:card_missing" in result.warnings
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = _graphic_asset(manifest, "card_missing")
    timing = asset.meta["timing"]
    assert timing["peak_frame_ms"] == 320
    assert timing["duration_ms"] == 2000
    assert manifest.meta["asset_timings"]["card_missing"] == timing


def test_apply_motion_project_corrupt_sidecar_falls_back_with_warning(
    tmp_path: Path,
) -> None:
    job_path = _job_path(tmp_path)
    webm = _make_alpha_webm(tmp_path / "card_corrupt.webm")
    Path(f"{webm.resolve()}.manifest.json").write_text(
        "{not-json",
        encoding="utf-8",
    )
    result = apply_motion_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "card_corrupt",
                "kind": "graphic",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "local_path": str(webm),
            }
        ],
        generate_review_html=False,
    )
    assert result.status == "completed"
    assert "motion_manifest_invalid:card_corrupt" in result.warnings
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = _graphic_asset(manifest, "card_corrupt")
    timing = asset.meta["timing"]
    assert timing["peak_frame_ms"] == 320
    assert timing["duration_ms"] == 2000
    assert manifest.meta["asset_timings"]["card_corrupt"] == timing


def test_lower_third_manifest_records_screen_zone_for_caption_anticollision(
    tmp_path: Path,
) -> None:
    from vf_mograph.service import resolve_motion_screen_zone

    assert (
        resolve_motion_screen_zone(
            "lower_third",
            {"position": "bottom_left"},
        )
        == "bottom"
    )
    assert (
        resolve_motion_screen_zone(
            "lower_third",
            {"position": "top_left"},
        )
        == "top"
    )
    assert resolve_motion_screen_zone("kpi_counter", {}) == "center"
    assert resolve_motion_screen_zone("site_3d", {}) == "fullscreen"

    job_path = _job_path(tmp_path)
    webm = _make_alpha_webm(tmp_path / "lower_source.webm")
    result = apply_motion_project(
        output_dir=tmp_path / "out_screen_zone",
        job_state_path=job_path,
        items=[
            {
                "asset_id": "lt_bottom",
                "kind": "graphic",
                "template": "lower_third",
                "params": {
                    "name": "Teste",
                    "position": "bottom_left",
                },
                "start_sec": 0.2,
                "end_sec": 1.2,
                "local_path": str(webm),
                "enforce_reading_time": False,
            },
            {
                "asset_id": "lt_top",
                "kind": "graphic",
                "template": "lower_third",
                "params": {
                    "name": "Teste",
                    "position": "top_left",
                },
                "start_sec": 2.0,
                "end_sec": 3.0,
                "local_path": str(webm),
                "enforce_reading_time": False,
            },
        ],
        generate_review_html=False,
    )
    assert result.status == "completed"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    bottom_asset = _graphic_asset(manifest, "lt_bottom")
    top_asset = _graphic_asset(manifest, "lt_top")
    assert bottom_asset.screen_zone == "bottom"
    assert top_asset.screen_zone == "top"
    bottom_windows = [
        (asset.start_sec, asset.end_sec)
        for asset in manifest.assets
        if asset.screen_zone == "bottom"
    ]
    assert bottom_windows == [(0.2, 1.2)]
