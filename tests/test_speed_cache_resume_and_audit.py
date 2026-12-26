"""Fase 5: fast-seek, cache quente, fallback NVENC, --resume e auditoria.

Cobre deterministicamente:
1. ``-ss`` antes de ``-i`` e clamp de EOF em 100% das extrações FFmpeg de
   ``vf_core.qa_sheet`` (QA sheet, fallback MKV e thumbnails);
2. reuso cross-projeto de ``prepared_broll``, ``prepared_motion`` (incluindo
   ``dock`` na chave) e ``prepared_audio`` sem re-encode/re-render;
3. fallback automático ``h264_nvenc`` -> ``libx264 -preset ultrafast -crf 20``
   e teto de concorrência via ``VF_MAX_FFMPEG_WORKERS``;
4. retomada granular ``--resume`` pulando projetos válidos e executando apenas
   o estilo/Short pendente;
5. deduplicação SHA-256 de ``.kdenlive`` em ``results_audit.py``;
6. edge cases de cache (``.tmp`` órfão / ``.webm`` 0 bytes, ``dock`` diferente
   e ``.kdenlive`` com conteúdo diferente).
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image
from vf_audio import dialogue as dialogue_module
from vf_audio import providers as providers_module
from vf_broll import pipeline as broll_pipeline
from vf_broll.models import BrollPlacement
from vf_orchestrator.runner import StudioRunner

from vf_core import results_audit as audit_module
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    StageManifest,
    VaultEnumCatalog,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline, base_timeline_from_video
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.nvenc import NvencProbe
from vf_core.results_audit import audit_results

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import run_full_showcase as showcase_runner  # noqa: E402


def _make_video(
    path: Path,
    *,
    seconds: float = 1.0,
    color: str = "blue",
    with_audio: bool = False,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args: list[str] = [find_ffmpeg(), "-y"]
    args += [
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=320x180:r=30:d={seconds}",
    ]
    if with_audio:
        args += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-c:a",
            "aac",
            "-shortest",
        ]
    args += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "ultrafast",
        str(path),
    ]
    run_ffmpeg_safe(args, timeout=60.0, stage="test_make_video")
    return path


def _make_tone_wav(
    path: Path,
    *,
    seconds: float = 0.6,
    freq: float = 440.0,
    rate: int = 48000,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(rate * seconds)
    pcm: list[bytes] = []
    for index in range(frames):
        value = int(9000 * math.sin(2.0 * math.pi * freq * index / rate))
        pcm.extend([struct.pack("<hh", value, value)])
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(b"".join(pcm))
    return path


def _motion_job_fixture(tmp_path: Path) -> Path:
    work = tmp_path / "motion_job"
    work.mkdir(parents=True, exist_ok=True)
    video = work / "base.mp4"
    video.write_bytes(b"fake-base-video")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
        profile=KdenliveProfile(
            width=320,
            height=180,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=180,
                width=320,
                height=180,
                fps_num=30,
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
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[],
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="speed-motion-cache",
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


def _fake_motion_probe() -> SimpleNamespace:
    return SimpleNamespace(
        duration_sec=2.0,
        total_frames=60,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        video_stream_index=0,
        audio_stream_index=-1,
        has_audio=False,
        has_video=True,
        file_size=9,
    )


def _vault_catalog() -> VaultEnumCatalog:
    return VaultEnumCatalog(
        schema_version=1,
        tags_by_type={
            "video": ["tema:tech", "tipo:video", "orient:landscape"],
            "image": ["tema:tech", "tipo:image", "orient:landscape"],
            "sfx": [
                "sfx:whoosh",
                "sfx:pop",
                "sfx:impact",
                "sfx:click",
                "tipo:sfx",
            ],
            "music": ["music:tech", "music:ambient", "tipo:music"],
        },
        labels=[],
        audio_ids={
            "sfx": ["1:Pop", "2:Whoosh", "3:Click", "5:Impact"],
            "music": ["9:Tech Pulse", "10:Ambient Bed"],
        },
        updated_at_utc="2026-01-01T00:00:00+00:00",
    )


def _vault_info() -> dict[str, Any]:
    catalog = _vault_catalog()

    def _video(index: int) -> dict[str, Any]:
        return {
            "id": 13 + index,
            "title": f"Vault Clip {index + 1}",
            "tags": ["tema:tech", "tipo:video", "orient:landscape"],
            "required_tag": "tema:tech",
        }

    def _image(index: int) -> dict[str, Any]:
        return {
            "id": 123 + index,
            "title": f"Vault Photo {index + 1}",
            "tags": ["tema:tech", "tipo:image", "orient:landscape"],
            "required_tag": "tema:tech",
        }

    sfx = {
        "whoosh": {
            "id": 2,
            "title": "Whoosh",
            "tags": ["sfx:whoosh", "tipo:sfx"],
            "required_tag": "sfx:whoosh",
        },
        "pop": {
            "id": 1,
            "title": "Pop",
            "tags": ["sfx:pop", "tipo:sfx"],
            "required_tag": "sfx:pop",
        },
        "impact": {
            "id": 5,
            "title": "Impact",
            "tags": ["sfx:impact", "tipo:sfx"],
            "required_tag": "sfx:impact",
        },
        "click": {
            "id": 3,
            "title": "Click",
            "tags": ["sfx:click", "tipo:sfx"],
            "required_tag": "sfx:click",
        },
    }
    music_items = [
        {
            "id": 9,
            "title": "Tech Pulse",
            "tags": ["music:tech", "tipo:music"],
            "required_tag": "music:tech",
        },
        {
            "id": 10,
            "title": "Ambient Bed",
            "tags": ["music:ambient", "tipo:music"],
            "required_tag": "music:ambient",
        },
    ]
    return {
        "data_dir": "/tmp/showcase_vault",
        "catalog": catalog.model_dump(mode="json"),
        "video": _video(0),
        "image": _image(0),
        "videos": [_video(index) for index in range(18)],
        "images": [_image(index) for index in range(18)],
        "sfx": sfx,
        "sfx_items": list(sfx.values()),
        "music": music_items[0],
        "music_items": music_items,
        "music_beds": music_items,
    }


def _fake_fixture_result(target: Path) -> dict[str, Any]:
    fixtures_dir = target / "showcase_fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for name in (
        "a_roll",
        "b_roll_source",
        "vault_clip",
        "broll_photo",
        "site_screenshot",
        "short_vertical",
        "short_transcript",
    ):
        path = fixtures_dir / f"{name}.bin"
        path.write_bytes(b"fixture")
        paths[name] = path
    seed_plan_path = target / "showcase_edit_plan_seed.json"
    seed_plan_path.write_text("{}", encoding="utf-8")
    return {
        "schema_version": 1,
        "target_dir": str(target),
        "synthetic": True,
        "media": {key: str(value) for key, value in paths.items()},
        "vault": _vault_info(),
        "vault_catalog": _vault_catalog().model_dump(mode="json"),
        "vault_data_dir": str(target / "showcase_vault"),
        "golden_reference": {
            "path": str(target / "golden_reference.json"),
            "mode": "explicit_golden",
        },
        "seed_plan": {"path": str(seed_plan_path), "edited_duration_sec": 9.0},
        "manifest_path": str(target / "showcase_fixture_manifest.json"),
    }


def _write_resumable_project(
    project_dir: Path,
    *,
    name: str,
    engine: str,
    job_name: str,
    source_video: Path,
    kdenlive_name: str,
) -> dict[str, Path]:
    state_dir = project_dir / "_dados" / "state"
    relatorios = project_dir / "_dados" / "relatorios"
    state_dir.mkdir(parents=True, exist_ok=True)
    relatorios.mkdir(parents=True, exist_ok=True)
    base_path = state_dir / f"{name}_base_timeline.json"
    base_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "source_video": str(source_video),
                "edited_duration_sec": 9.0,
                "profile": {
                    "width": 1920,
                    "height": 1080,
                    "fps_num": 30,
                    "fps_den": 1,
                },
                "assets": [],
                "tracks": [],
            }
        ),
        encoding="utf-8",
    )
    transcript_path = state_dir / f"{name}_edited_transcript.json"
    transcript_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "source_video": str(source_video),
                "edited_duration_sec": 9.0,
                "width": 1920,
                "height": 1080,
                "fps_num": 30,
                "fps_den": 1,
                "sentences": [
                    {
                        "id": index,
                        "edited_start_sec": float(index),
                        "edited_end_sec": float(index + 1),
                        "source_start_sec": float(index),
                        "source_end_sec": float(index + 1),
                        "text": f"frase {index}",
                        "words": [],
                    }
                    for index in range(9)
                ],
            }
        ),
        encoding="utf-8",
    )
    final_path = project_dir / kdenlive_name
    final_path.write_text(
        '<mlt LC_NUMERIC="en_US.UTF-8">'
        '<profile frame_rate_num="30" frame_rate_den="1" '
        'width="1920" height="1080"/>'
        '<tractor id="tractor0">'
        '<property name="kdenlive:producer_type">17</property>'
        '<property name="kdenlive:duration">00:00:09.000</property>'
        "</tractor></mlt>",
        encoding="utf-8",
    )
    job_path = state_dir / job_name
    write_json_atomic(
        job_path,
        {
            "schema_version": 1,
            "job_id": f"{name}-resume",
            "project_dir": str(project_dir.resolve()),
            "source_video": str(source_video),
            "base_timeline_path": str(base_path.resolve()),
            "edited_transcript_path": str(transcript_path.resolve()),
            "kdenlive_path": str(final_path.resolve()),
            "decup_engine": engine,
            "layout_version": 2,
            "completed_stages": ["cut", "decup", "finalize"],
            "manifests": {},
        },
    )
    report_path = relatorios / "final_validation_report.json"
    report_path.write_text(
        json.dumps(
            {
                "ok": True,
                "errors": [],
                "warnings": [],
                "editorial_checks": {},
            }
        ),
        encoding="utf-8",
    )
    summary_path = project_dir / "run_summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "ok": True,
                "validation_ok": True,
                "validation_errors": [],
                "warnings": [],
                "timings_sec": {"total": 0.02},
                "artifacts": {"kdenlive_path": str(final_path.resolve())},
            }
        ),
        encoding="utf-8",
    )
    return {
        "job_path": job_path,
        "final_path": final_path,
        "summary_path": summary_path,
        "report_path": report_path,
    }


def test_qa_sheet_fast_seek_clamps_every_ffmpeg_frame_extraction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import qa_sheet as qa_module

    commands: list[list[str]] = []

    def fake_run(argv: Any, **_kwargs: Any) -> Any:
        command = [str(part) for part in argv]
        commands.append(command)
        dest = Path(command[-1])
        dest.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 36), (40, 120, 190)).save(dest)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(qa_module, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    monkeypatch.setattr(qa_module, "run_ffmpeg_safe", fake_run)

    mkv = tmp_path / "fallback.mkv"
    mkv.write_bytes(b"mkv")
    assert qa_module._extract_frame_from_mkv(
        mkv,
        tmp_path / "frame.png",
        frame=90,
        fps=30.0,
        timeout_sec=5.0,
        max_timestamp_sec=1.9,
    )
    mp4 = tmp_path / "source.mp4"
    mp4.write_bytes(b"mp4")
    assert qa_module._grab_frame_png(
        mp4,
        99.0,
        tmp_path / "thumb.png",
        max_timestamp_sec=1.9,
    )

    def fake_render_mkv(_melt: Path, _project: Path, dest: Path, **_kwargs: Any) -> bool:
        dest.write_bytes(b"mkv")
        return True

    project = tmp_path / "project.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")
    monkeypatch.setattr(qa_module, "_render_project_mkv", fake_render_mkv)
    assert qa_module._fallback_frame_via_mkv(
        Path("/fake/melt"),
        project,
        frame=90,
        dest_png=tmp_path / "fallback.png",
        timeout_sec=5.0,
        fps=30.0,
        max_timestamp_sec=1.9,
    )

    monkeypatch.setattr(qa_module, "_grab_frames_via_opencv", lambda *_a, **_k: None)
    monkeypatch.setattr(
        qa_module,
        "probe_media",
        lambda _path: SimpleNamespace(duration_sec=0.5),
    )
    thumbs = qa_module.extract_thumbnail_candidates(
        mp4,
        tmp_path / "thumbs",
        count=5,
    )
    assert thumbs["ok"] is True, thumbs

    assert len(commands) >= 4
    ss_values: list[float] = []
    for command in commands:
        assert "-ss" in command and "-i" in command, command
        assert command.index("-ss") < command.index("-i"), command
        assert "-frames:v" in command, command
        assert command[command.index("-frames:v") + 1] == "1", command
        ss_values.append(float(command[command.index("-ss") + 1]))
    assert max(ss_values) <= 1.9 + 1e-9
    assert any(abs(value - 1.9) < 1e-9 for value in ss_values)
    assert any(abs(value - 0.4) < 1e-9 for value in ss_values)

    def fake_timing(_project: Path) -> tuple[Any, int, int, int]:
        root = qa_module.ET.Element("mlt")
        profile = qa_module.ET.SubElement(root, "profile")
        profile.set("width", "1920")
        profile.set("height", "1080")
        profile.set("frame_rate_num", "30")
        profile.set("frame_rate_den", "1")
        return root, 30, 1, 60

    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(qa_module, "_parse_project_timing", fake_timing)

    def fake_extract(_melt: Any, _project: Path, frame: int, dest_png: Path, **_k: Any) -> bool:
        Image.new("RGB", (64, 36), (30 + frame % 180, 90, 150)).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)
    sheet = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "qa_out",
        timestamps_sec=[0.2, 0.6, 1.2, 99.0],
        timeout_sec=0.0,
    )
    assert sheet["ok"] is True, sheet
    assert sheet["frames"] == [6, 18, 36, 57]
    assert sheet["max_workers"] == max(
        1,
        min(4, os.cpu_count() or 1, 4),
    )
    assert max(sheet["timestamps_sec"]) <= 1.9


def test_second_project_reuses_broll_mograph_audio_and_recovers_cache_edges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_mograph import pipeline as mograph_pipeline

    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_VIDEO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_SHARED_CACHE_DIR", raising=False)
    shared_cache = tmp_path / "shared_cache"

    # 1) B-roll: 2nd project hits prepared_broll with zero extra encodes.
    base_video = _make_video(tmp_path / "base.mp4", seconds=1.0)
    clip_video = _make_video(tmp_path / "clip.mp4", seconds=0.8, color="green")
    transcript_path = tmp_path / "transcript.json"
    write_json_atomic(
        transcript_path,
        {
            "source_video": str(base_video.resolve()),
            "width": 320,
            "height": 180,
            "fps_num": 30,
            "fps_den": 1,
            "edited_duration_sec": 1.0,
            "sentences": [
                {
                    "id": 0,
                    "edited_start_sec": 0.0,
                    "edited_end_sec": 1.0,
                    "source_start_sec": 0.0,
                    "source_end_sec": 1.0,
                    "text": "cache",
                    "words": [],
                }
            ],
        },
    )
    broll_prepare_calls: list[str] = []
    original_broll_run = broll_pipeline.run_ffmpeg_safe

    def counting_broll_run(argv: Any, **kwargs: Any) -> Any:
        stage = str(kwargs.get("stage") or "")
        if stage.startswith("broll_prepare_"):
            broll_prepare_calls.append(stage)
        return original_broll_run(argv, **kwargs)

    monkeypatch.setattr(broll_pipeline, "run_ffmpeg_safe", counting_broll_run)
    placement = BrollPlacement(
        asset_id="clip_cache",
        local_path=str(clip_video.resolve()),
        kind="video",
        start_sec=0.0,
        end_sec=0.5,
        motion="static",
        fit_mode="cover",
    )
    for project_name in ("project_1", "project_2"):
        result = broll_pipeline.apply_broll_project(
            output_dir=tmp_path / project_name,
            video_path=base_video,
            transcript_path=transcript_path,
            placements=[placement],
            generate_review_html=False,
            defer_compile=True,
            shared_cache_dir=shared_cache,
        )
        assert result.manifest_path
    assert len(broll_prepare_calls) == 1
    broll_cache_files = list((shared_cache / "prepared_broll").glob("*.mkv"))
    assert len(broll_cache_files) == 1

    # 2) MoGraph: same template+params+dock hits prepared_motion; different dock misses.
    motion_job = _motion_job_fixture(tmp_path)
    render_jobs: list[int] = []

    def fake_batch(jobs: Any, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        del kwargs
        render_jobs.append(len(jobs))
        probes: dict[str, Any] = {}
        for job in jobs:
            job.output_webm.parent.mkdir(parents=True, exist_ok=True)
            job.output_webm.write_bytes(b"fake-alpha-webm")
            probes[str(job.asset_id)] = _fake_motion_probe()
        return probes, {}

    monkeypatch.setattr(mograph_pipeline, "render_html_alpha_webm_batch", fake_batch)
    monkeypatch.setattr(
        mograph_pipeline,
        "probe_media",
        lambda _path: _fake_motion_probe(),
    )
    monkeypatch.setattr(
        mograph_pipeline,
        "probe_webm_has_alpha",
        lambda _path: True,
    )
    item = {
        "asset_id": "mograph_shared",
        "kind": "graphic",
        "template": "kinetic_title",
        "params": {"title": "Cache compartilhado"},
        "dock": "bottom",
        "start_sec": 0.5,
        "end_sec": 2.5,
        "enforce_reading_time": False,
    }
    first_motion = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_a",
        job_state_path=motion_job,
        items=[item],
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    second_motion = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_b",
        job_state_path=motion_job,
        items=[item],
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    assert first_motion.status == "completed"
    assert second_motion.status == "completed"
    assert render_jobs == [1]
    motion_cache_dir = shared_cache / "prepared_motion"
    shared_webms = sorted(motion_cache_dir.glob("*.webm"))
    assert len(shared_webms) == 1
    assert len(list(motion_cache_dir.glob("*.webm.manifest.json"))) == 1
    second_manifest = json.loads(
        Path(second_motion.manifest_path).read_text(encoding="utf-8")
    )
    assert second_manifest["assets"][0]["meta"]["cached"] is True

    # Edge: 0-byte cached .webm + órfão .tmp -> miss, cleanup e rebuild atômico.
    shared_webms[0].write_bytes(b"")
    orphan_tmp = motion_cache_dir / f".{shared_webms[0].stem}.orphan.tmp.webm"
    orphan_tmp.write_bytes(b"")
    recovered_motion = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_recover",
        job_state_path=motion_job,
        items=[item],
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    assert recovered_motion.status == "completed"
    assert render_jobs == [1, 1]
    assert shared_webms[0].stat().st_size > 0
    assert not orphan_tmp.exists()
    assert not list(motion_cache_dir.glob("*.tmp*"))

    # Edge: different dock uses a different cache key (no wrong quadrant reuse).
    different_dock = {**item, "dock": "top_left"}
    dock_motion = mograph_pipeline.apply_motion_project(
        output_dir=tmp_path / "motion_top_left",
        job_state_path=motion_job,
        items=[different_dock],
        generate_review_html=False,
        shared_cache_dir=shared_cache,
    )
    assert dock_motion.status == "completed"
    assert render_jobs == [1, 1, 1]
    assert len(list(motion_cache_dir.glob("*.webm"))) == 2
    assert len(list(motion_cache_dir.glob("*.webm.manifest.json"))) == 2

    # Edge: 0-byte prepared_broll + .tmp -> rebuild without failing the batch.
    broll_cache_files[0].write_bytes(b"")
    orphan_broll_tmp = (
        broll_cache_files[0].parent
        / f".{broll_cache_files[0].stem}.dead.tmp.mkv"
    )
    orphan_broll_tmp.write_bytes(b"")
    broll_pipeline.apply_broll_project(
        output_dir=tmp_path / "project_3",
        video_path=base_video,
        transcript_path=transcript_path,
        placements=[placement],
        generate_review_html=False,
        defer_compile=True,
        shared_cache_dir=shared_cache,
    )
    assert len(broll_prepare_calls) == 2
    assert broll_cache_files[0].stat().st_size > 0
    assert not orphan_broll_tmp.exists()

    # 3) Audio: normalized dialogue + normalized music are not rebuilt.
    dialogue_video = _make_video(
        tmp_path / "dialogue.mp4",
        seconds=0.8,
        with_audio=True,
    )
    timeline = base_timeline_from_video(dialogue_video)
    dialogue_calls: list[str] = []
    original_dialogue_run = dialogue_module.run_ffmpeg_safe

    def counting_dialogue_run(argv: Any, **kwargs: Any) -> Any:
        dialogue_calls.append(str(kwargs.get("stage") or ""))
        return original_dialogue_run(argv, **kwargs)

    monkeypatch.setattr(dialogue_module, "run_ffmpeg_safe", counting_dialogue_run)
    first_dialogue = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        tmp_path / "project_1" / "dialogue.wav",
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    calls_after_first = len(dialogue_calls)
    assert calls_after_first >= 1
    second_dialogue = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        tmp_path / "project_2" / "dialogue.wav",
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    assert len(dialogue_calls) == calls_after_first
    assert second_dialogue["measured_lufs"] == first_dialogue["measured_lufs"]

    music_source = _make_tone_wav(tmp_path / "music.wav")
    normalize_calls: list[str] = []
    original_normalize = providers_module.normalize_loudness_2pass

    def counting_normalize(*args: Any, **kwargs: Any) -> Any:
        normalize_calls.append("normalize")
        return original_normalize(*args, **kwargs)

    monkeypatch.setattr(
        providers_module,
        "normalize_loudness_2pass",
        counting_normalize,
    )
    first_music, _probe = providers_module.prepare_audio_wav(
        music_source,
        tmp_path / "project_1" / "music_prepared.wav",
        target_lufs=-16.0,
        shared_cache_dir=shared_cache,
    )
    assert len(normalize_calls) == 1
    second_music, _probe2 = providers_module.prepare_audio_wav(
        music_source,
        tmp_path / "project_2" / "music_prepared.wav",
        target_lufs=-16.0,
        shared_cache_dir=shared_cache,
    )
    assert len(normalize_calls) == 1
    assert first_music.is_file() and second_music.is_file()


def test_nvenc_session_failure_falls_back_to_libx264_ultrafast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_MAX_FFMPEG_WORKERS", raising=False)
    assert broll_pipeline._broll_ffmpeg_worker_cap(nvenc_active=True) == 2
    assert broll_pipeline._broll_ffmpeg_worker_cap(nvenc_active=False) == max(
        1,
        min(3, os.cpu_count() or 1),
    )
    monkeypatch.setenv("VF_MAX_FFMPEG_WORKERS", "6")
    assert broll_pipeline._broll_ffmpeg_worker_cap(nvenc_active=True) == 6
    assert broll_pipeline._broll_ffmpeg_worker_cap(nvenc_active=False) == 6
    monkeypatch.delenv("VF_MAX_FFMPEG_WORKERS", raising=False)

    monkeypatch.setattr(
        broll_pipeline,
        "probe_nvenc",
        lambda: NvencProbe(
            available=True,
            encoder="h264_nvenc",
            aq=True,
            reason="test",
        ),
    )
    broll_pipeline._preview_video_encoder_args_cached.cache_clear()
    calls: list[list[str]] = []

    def flaky_ffmpeg(argv: Any, **kwargs: Any) -> Any:
        command = [str(part) for part in argv]
        calls.append(command)
        if "h264_nvenc" in command:
            raise CoreMediaError(
                "Cannot open session: out of memory (NVENC)",
                code="ffmpeg_failed",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(broll_pipeline, "run_ffmpeg_safe", flaky_ffmpeg)
    try:
        broll_pipeline._run_preview_video_encode(
            lambda encoder_args: ["ffmpeg", *encoder_args, "clip.mkv"],
            stage="broll_prepare_test",
        )
    finally:
        broll_pipeline._preview_video_encoder_args_cached.cache_clear()

    assert len(calls) == 2
    assert "h264_nvenc" in calls[0]
    fallback = calls[1]
    assert "h264_nvenc" not in fallback
    assert "libx264" in fallback
    assert fallback[fallback.index("-preset") + 1] == "ultrafast"
    assert fallback[fallback.index("-crf") + 1] == "20"


def test_audit_dedupes_kdenlive_by_sha256_and_keeps_distinct_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "audit_out"
    canonical = target / "kdenlive" / "duplicate.kdenlive"
    canonical.parent.mkdir(parents=True, exist_ok=True)
    canonical.write_text("<broken-xml", encoding="utf-8")
    duplicate = target / "vf_cut" / "copy.kdenlive"
    duplicate.parent.mkdir(parents=True, exist_ok=True)
    duplicate.write_bytes(canonical.read_bytes())
    distinct = target / "kdenlive" / "distinct.kdenlive"
    distinct.write_text(
        '<mlt LC_NUMERIC="en_US.UTF-8">'
        '<profile frame_rate_num="30" frame_rate_den="1" '
        'width="1920" height="1080"/>'
        "</mlt>",
        encoding="utf-8",
    )

    calls: list[Path] = []
    real_audit = audit_module.audit_kdenlive_xml

    def counting_audit(path: Any, **kwargs: Any) -> Any:
        calls.append(Path(path))
        return real_audit(path, **kwargs)

    monkeypatch.setattr(audit_module, "audit_kdenlive_xml", counting_audit)
    payload = audit_results(target, write_markdown=False)

    assert len(calls) == 2
    assert canonical.resolve() in {path.resolve() for path in calls}
    assert duplicate.resolve() not in {path.resolve() for path in calls}
    assert distinct.resolve() in {path.resolve() for path in calls}
    assert "vf_cut/copy.kdenlive" not in payload["artifacts_scanned"]
    assert "kdenlive/distinct.kdenlive" in payload["artifacts_scanned"]
    invalid_inc = [
        item
        for item in payload["inconsistencies_and_frictions"]
        if item.get("category") == "invalid_kdenlive_xml"
    ]
    assert len(invalid_inc) == 1
    refs = [str(ref) for ref in invalid_inc[0].get("references", [])]
    assert any("kdenlive/duplicate.kdenlive" in ref for ref in refs)
    assert any("vf_cut/copy.kdenlive" in ref for ref in refs)


def test_audit_self_healing_screen_recording_is_info_and_overlap_is_warning(
    tmp_path: Path,
) -> None:
    target = tmp_path / "audit_warn"
    write_json_atomic(
        target / "showcase_report.json",
        {
            "ok": True,
            "pipeline_ok": True,
            "all_gates_passed": True,
            "composite_status": "PASS",
            "warnings": [
                "broll_repositioned_screen_recording",
                "broll:over_screen_recording",
            ],
            "errors": [],
        },
    )
    payload = audit_results(target, write_markdown=False)
    items = payload["problems_and_warnings"]
    repositioned = next(
        item
        for item in items
        if "repositioned_screen_recording" in str(item.get("detail") or "")
    )
    over = next(
        item
        for item in items
        if "over_screen_recording" in str(item.get("detail") or "")
    )
    assert repositioned["severity"] == "info"
    assert over["severity"] == "warn"


def test_showcase_resume_skips_valid_engines_and_runs_only_pending_style(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteResume"
    target.mkdir()
    fixture_result = _fake_fixture_result(target)
    a_roll = Path(fixture_result["media"]["a_roll"]).resolve()
    showcase_out = target / "showcase_out"
    for engine in ("vf_cut", "vf_decup"):
        _write_resumable_project(
            showcase_out / engine,
            name=f"showcase_video_{engine}",
            engine=engine,
            job_name=f"showcase_video_{engine}_job_state.json",
            source_video=a_roll,
            kdenlive_name=f"showcase_video_{engine}_final.kdenlive",
        )
    _write_resumable_project(
        showcase_out / "long_dark_full_broll",
        name="showcase_video_vf_cut",
        engine="vf_cut",
        job_name="showcase_video_vf_cut_job_state.json",
        source_video=a_roll,
        kdenlive_name="showcase_video_long_dark_full_broll_final.kdenlive",
    )

    captured_engine_calls: list[str] = []

    def fake_run_engine(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        captured_engine_calls.append(engine)
        out_dir = Path(kwargs["showcase_out"]) / engine
        out_dir.mkdir(parents=True, exist_ok=True)
        final = out_dir / f"showcase_video_{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        job_path = out_dir / "job_state.json"
        job_path.write_text("{}", encoding="utf-8")
        return {
            "ok": True,
            "engine": engine,
            "key": engine,
            "status": "completed",
            "execution_mode": "native",
            "decup_execution_mode": "native",
            "output_dir": str(out_dir),
            "job_state_path": str(job_path),
            "edited_transcript_path": "",
            "audio_envelope_path": "",
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": 4,
            "words_kept": 25,
            "elapsed_sec": 0.1,
            "kdenlive_valid": True,
            "plan_path": str(showcase_out / f"{engine}_edit_plan.json"),
            "metrics": {},
        }

    all_checks = (
        "camera_fx_v1",
        *(f"camera_fx_{effect}" for effect in showcase_runner._REQUIRED_CAMERA_FX),
        "broll_video",
        "broll_image_ken_burns",
        "narrator_pip_v3",
        "pip_v3_synthesized",
        "multi_source_b_roll_source",
        "mograph_webm_alpha",
        "mograph_cards",
        "mograph_site_3d",
        "audio_dialogue_normalized",
        "audio_music_ducked",
        "audio_sfx_peak_synced",
        "captions_ass_safe_area",
    )

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        summary = kwargs["summary"]
        if summary.get("ok") is not True:
            return {"engine": engine, "ok": False, "checks": {}, "counts": {}}
        return {
            "engine": engine,
            "ok": True,
            "checks": {name: True for name in all_checks},
            "counts": {},
        }

    def fake_comparison(
        *,
        showcase_out: Path,
        engines: dict[str, dict[str, Any]],
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], Path, Path]:
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        html_path.write_text("<html>comparison</html>\n", encoding="utf-8")
        json_path.write_text(
            json.dumps(
                {
                    "ok": True,
                    "pipeline_ok": True,
                    "all_gates_passed": True,
                    "composite_status": "PASS",
                }
            ),
            encoding="utf-8",
        )
        return (
            {
                "winner": "vf_cut",
                "ok": True,
                "golden_mode": "explicit_golden",
                "reference_mode": "golden_file",
                "engines": {
                    "vf_cut": {"passed": True, "failure_reasons": []},
                    "vf_decup": {"passed": True, "failure_reasons": []},
                },
            },
            html_path,
            json_path,
        )

    shorts_calls: list[dict[str, Any]] = []

    def fake_shorts(**kwargs: Any) -> tuple[dict[str, str], list[str]]:
        shorts_calls.append(dict(kwargs))
        shorts_dir = Path(kwargs["showcase_out"]) / "shorts"
        shorts_dir.mkdir(parents=True, exist_ok=True)
        derived = shorts_dir / "short_derived_9x16.kdenlive"
        standalone = shorts_dir / "short_standalone_9x16.kdenlive"
        derived.write_text("<mlt/>", encoding="utf-8")
        standalone.write_text("<mlt/>", encoding="utf-8")
        outputs = {"derived": str(derived), "standalone": str(standalone)}
        (shorts_dir / "shorts_meta.json").write_text(
            json.dumps(
                {
                    "jobs": {},
                    "warnings": [],
                    "effects": {
                        "derived": {
                            "mograph_manifest_path": str(derived),
                            "project_dir": str(derived.parent),
                            "error_details": [],
                        },
                        "standalone": {
                            "mograph_manifest_path": str(standalone),
                            "project_dir": str(standalone.parent),
                            "error_details": [],
                        },
                    },
                    "errors": [],
                    "error_details": [],
                }
            ),
            encoding="utf-8",
        )
        return outputs, []

    def fake_validate(
        kdenlive_path: Path | str,
        job_state_path: Path | str,
        output_dir: Path,
    ) -> dict[str, Any]:
        _ = job_state_path, output_dir
        if not str(kdenlive_path or "").strip() or not Path(
            str(kdenlive_path)
        ).is_file():
            return {
                "ok": False,
                "errors": ["kdenlive_missing"],
                "warnings": [],
                "editorial_checks": {},
            }
        return {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_letterbox_crop_detected": False,
                "short_double_crop_detected": False,
            },
        }

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        lambda target_dir, **_kwargs: _fake_fixture_result(Path(target_dir)),
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", fake_run_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", fake_comparison)
    monkeypatch.setattr(showcase_runner, "_create_shorts", fake_shorts)
    monkeypatch.setattr(
        showcase_runner,
        "_validate_published_project",
        fake_validate,
    )
    monkeypatch.setattr(
        showcase_runner,
        "_seed_showcase_vault_diversity",
        lambda **_kwargs: dict(_kwargs.get("vault_info") or _vault_info()),
    )
    monkeypatch.setattr(
        showcase_runner,
        "_showcase_mcp_protocol_probe",
        lambda _workspace: {
            "ok": True,
            "errors": [],
            "latency": {},
            "handshake": {},
        },
    )
    monkeypatch.setattr(
        showcase_runner,
        "_write_legacy_deliverables",
        lambda **_kwargs: ({}, []),
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
        resume=True,
    )

    assert set(captured_engine_calls) == {
        "long_broll_narrator_overlay",
        "long_dynamic_ready_16x9",
    }
    assert "vf_cut" not in captured_engine_calls
    assert "vf_decup" not in captured_engine_calls
    assert "long_dark_full_broll" not in captured_engine_calls
    assert report["engines"]["vf_cut"]["resumed"] is True
    assert report["engines"]["vf_decup"]["resumed"] is True
    assert report["style_projects"]["long_dark_full_broll"]["resumed"] is True
    assert shorts_calls and shorts_calls[0]["resume"] is True
    assert report["ok"] is True, report.get("errors")


def test_create_shorts_resume_skips_valid_short_and_runs_pending_ones(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.envelope as envelope_module

    showcase_out = tmp_path / "showcase_out"
    shorts_dir = showcase_out / "shorts"
    projects_dir = shorts_dir / "_projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    vf_cut_job = tmp_path / "vf_cut_job.json"
    write_json_atomic(
        vf_cut_job,
        {
            "schema_version": 1,
            "job_id": "cut-resume",
            "project_dir": str(tmp_path),
            "source_video": str(tmp_path / "video.mp4"),
            "manifests": {},
        },
    )

    def _make_short_job(short_name: str) -> Path:
        project_dir = projects_dir / short_name
        state_dir = project_dir / "_dados" / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        manifest = project_dir / "_dados" / "manifests" / "shorts.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("{}", encoding="utf-8")
        job_path = state_dir / f"{short_name}_job_state.json"
        write_json_atomic(
            job_path,
            {
                "schema_version": 1,
                "job_id": short_name,
                "project_dir": str(project_dir.resolve()),
                "source_video": str((tmp_path / "video.mp4").resolve()),
                "manifests": {"shorts": str(manifest.resolve())},
                "completed_stages": ["shorts"],
                "layout_version": 2,
            },
        )
        return job_path

    derived_job = _make_short_job("short_derived_9x16")
    derived_project = projects_dir / "short_derived_9x16"
    mograph_manifest = derived_project / "_dados" / "manifests" / "motion.json"
    mograph_manifest.parent.mkdir(parents=True, exist_ok=True)
    mograph_manifest.write_text("{}", encoding="utf-8")
    derived_output = shorts_dir / "short_derived_9x16.kdenlive"
    derived_output.write_text("<mlt/>", encoding="utf-8")
    write_json_atomic(
        shorts_dir / "shorts_meta.json",
        {
            "jobs": {"derived": str(derived_job.resolve())},
            "warnings": [],
            "effects": {
                "derived": {
                    "mograph_manifest_path": str(mograph_manifest.resolve()),
                    "project_dir": str(derived_project.resolve()),
                    "error_details": [],
                }
            },
            "errors": [],
            "error_details": [],
        },
    )
    pending_job_paths = {
        "short_standalone_9x16": _make_short_job("short_standalone_9x16"),
        "short_01": _make_short_job("short_01"),
        "short_02": _make_short_job("short_02"),
        "short_03": _make_short_job("short_03"),
    }
    invoked_short_names: list[str] = []

    def fake_invoke_worker_json(
        workspace: Path,
        package: str,
        binary: str,
        args: Any,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        _ = workspace, package, binary
        args_list = [str(item) for item in args]
        short_name = args_list[args_list.index("--short-name") + 1]
        invoked_short_names.append(short_name)
        job_path = pending_job_paths[short_name]
        return {
            "ok": True,
            "job_state_path": str(job_path.resolve()),
            "output_dir": str(job_path.parent.parent.parent.resolve()),
            "warnings": [],
        }

    def fake_compile(_job_path: Path, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<mlt/>", encoding="utf-8")
        return target

    monkeypatch.setattr(
        showcase_runner,
        "_invoke_worker_json",
        fake_invoke_worker_json,
    )
    monkeypatch.setattr(
        showcase_runner,
        "_enrich_showcase_short",
        lambda **_kwargs: ({}, [], []),
    )
    monkeypatch.setattr(
        envelope_module,
        "compile_envelope_kdenlive",
        fake_compile,
    )

    outputs, errors = showcase_runner._create_shorts(
        workspace=ROOT,
        showcase_out=showcase_out,
        shorts_media={},
        vf_cut_job_path=vf_cut_job,
        vf_cut_duration=9.0,
        b_roll_source=tmp_path / "broll.mp4",
        recipe=None,
        shared_cache_dir=showcase_out / "_cache" / "prepared_media",
        resume=True,
    )

    assert errors == []
    assert "short_derived_9x16" not in invoked_short_names
    assert set(invoked_short_names) == {
        "short_standalone_9x16",
        "short_01",
        "short_02",
        "short_03",
    }
    assert set(outputs) == {
        "derived",
        "standalone",
        "short_01",
        "short_02",
        "short_03",
    }
    meta = json.loads((shorts_dir / "shorts_meta.json").read_text(encoding="utf-8"))
    assert meta["effects"]["derived"]["resumed"] is True
    assert meta["jobs"]["derived"] == str(derived_job.resolve())


def test_runner_resume_rejects_zero_byte_manifest_asset(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AssetEntry

    project_dir = tmp_path / "artifact_project"
    state_dir = project_dir / "_dados" / "state"
    manifests_dir = project_dir / "_dados" / "manifests"
    state_dir.mkdir(parents=True)
    manifests_dir.mkdir(parents=True)
    asset = project_dir / "_dados" / "assets" / "motion" / "card.webm"
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b"alpha")
    manifest_path = manifests_dir / "motion.json"
    manifest = StageManifest(
        stage="motion",
        base_video=str(tmp_path / "video.mp4"),
        created_at_utc="2026-01-01T00:00:00+00:00",
        assets=[
            AssetEntry(
                asset_id="card",
                stage="motion",
                kind="video",
                path=str(asset.resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                approved=True,
            )
        ],
    )
    write_json_atomic(manifest_path, manifest)
    job_path = state_dir / "video_job_state.json"
    write_json_atomic(
        job_path,
        {
            "schema_version": 1,
            "job_id": "resume-manifest",
            "project_dir": str(project_dir.resolve()),
            "source_video": str(tmp_path / "video.mp4"),
            "manifests": {"motion": str(manifest_path.resolve())},
        },
    )
    job = JobState(
        job_id="resume-manifest",
        project_dir=str(project_dir.resolve()),
        source_video=str(tmp_path / "video.mp4"),
        manifests={"motion": str(manifest_path.resolve())},
    )
    studio = StudioRunner(workspace_root=ROOT)
    assert studio._resume_manifest_assets_ready(
        job=job,
        job_path=job_path,
        layout=SimpleNamespace(manifests_dir=manifests_dir),
        output_dir=project_dir,
        manifest_key="motion",
    ) is True
    asset.write_bytes(b"")
    assert studio._resume_manifest_assets_ready(
        job=job,
        job_path=job_path,
        layout=SimpleNamespace(manifests_dir=manifests_dir),
        output_dir=project_dir,
        manifest_key="motion",
    ) is False
