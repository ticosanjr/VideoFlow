"""Fase 5: cache compartilhado, paralelismo determinístico e probe index."""

from __future__ import annotations

import json
import math
import shutil
import struct
import threading
import time
import wave
from pathlib import Path

import pytest
from vf_audio import dialogue as dialogue_module
from vf_audio import providers as providers_module
from vf_broll import pipeline as broll_pipeline
from vf_broll.models import BrollPlacement
from vf_orchestrator import runner as studio_runner
from vf_orchestrator.models import StudioRunReport, StudioRunSpec
from vf_shorts import pipeline as shorts_pipeline

from vf_core.artifact_cache import (
    get_artifact_cache_stats,
    reset_artifact_cache_stats,
)
from vf_core.contracts import JobState, write_json_atomic
from vf_core.envelope import base_timeline_from_video
from vf_core.ffmpeg import (
    clear_probe_cache,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)


def _make_video(
    path: Path,
    *,
    seconds: float = 2.0,
    color: str = "blue",
    with_audio: bool = False,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args: list[str] = [find_ffmpeg(), "-y"]
    args += [
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=320x180:d={seconds}:r=30",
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
    run_ffmpeg_safe(args, timeout=120.0, stage="phase5_perf_test_video")
    return path


def _make_tone_wav(
    path: Path,
    *,
    seconds: float = 0.6,
    freq: float = 440.0,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 48000
    frames = int(round(seconds * rate))
    pcm = bytearray()
    for index in range(frames):
        value = int(
            9000 * math.sin(2.0 * math.pi * freq * index / rate)
        )
        pcm.extend(struct.pack("<hh", value, value))
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(bytes(pcm))
    return path


def test_shared_cache_reuses_prepared_broll_and_audio_without_reencode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_VIDEO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_MEDIA_POOL_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    shared_cache = tmp_path / "shared_cache"
    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=2.0,
        color="blue",
    )
    clip_video = _make_video(
        tmp_path / "clip.mp4",
        seconds=1.5,
        color="green",
    )
    transcript = {
        "source_video": str(base_video.resolve()),
        "width": 320,
        "height": 180,
        "fps_num": 30,
        "fps_den": 1,
        "edited_duration_sec": 2.0,
        "sentences": [
            {
                "id": 0,
                "edited_start_sec": 0.0,
                "edited_end_sec": 2.0,
                "source_start_sec": 0.0,
                "source_end_sec": 2.0,
                "text": "teste de cache broll",
                "words": [],
            }
        ],
    }
    transcript_path = tmp_path / "transcript.json"
    write_json_atomic(transcript_path, transcript)
    prepare_calls: list[str] = []
    original_run = broll_pipeline.run_ffmpeg_safe

    def counting_broll_run(argv, **kwargs):
        stage = str(kwargs.get("stage") or "")
        if stage.startswith("broll_prepare_"):
            prepare_calls.append(stage)
        return original_run(argv, **kwargs)

    monkeypatch.setattr(
        broll_pipeline,
        "run_ffmpeg_safe",
        counting_broll_run,
    )
    reset_artifact_cache_stats()
    placement = BrollPlacement(
        asset_id="clip_cache",
        local_path=str(clip_video),
        kind="video",
        start_sec=0.0,
        end_sec=1.0,
        motion="static",
        fit_mode="cover",
    )
    first_broll = broll_pipeline.apply_broll_project(
        output_dir=tmp_path / "project_cut",
        video_path=base_video,
        transcript_path=transcript_path,
        placements=[placement],
        generate_review_html=False,
        defer_compile=True,
        shared_cache_dir=shared_cache,
    )
    second_broll = broll_pipeline.apply_broll_project(
        output_dir=tmp_path / "project_decup",
        video_path=base_video,
        transcript_path=transcript_path,
        placements=[placement],
        generate_review_html=False,
        defer_compile=True,
        shared_cache_dir=shared_cache,
    )
    assert len(prepare_calls) == 1
    assert len(list((shared_cache / "prepared_broll").glob("*.mkv"))) == 1
    first_manifest = json.loads(
        Path(first_broll.manifest_path).read_text(encoding="utf-8")
    )
    second_manifest = json.loads(
        Path(second_broll.manifest_path).read_text(encoding="utf-8")
    )
    first_video = next(
        asset for asset in first_manifest["assets"] if asset["kind"] == "video"
    )
    second_video = next(
        asset for asset in second_manifest["assets"] if asset["kind"] == "video"
    )
    assert Path(first_video["path"]).stat().st_ino == Path(
        second_video["path"]
    ).stat().st_ino
    assert get_artifact_cache_stats()["hits"] >= 1

    # Prepared music/normalized audio cache.
    music_source = _make_tone_wav(
        tmp_path / "music_source.wav",
        seconds=0.6,
        freq=220.0,
    )
    convert_calls: list[str] = []
    original_convert = providers_module._convert_to_wav

    def counting_convert(*args, **kwargs):
        convert_calls.append("convert")
        return original_convert(*args, **kwargs)

    monkeypatch.setattr(
        providers_module,
        "_convert_to_wav",
        counting_convert,
    )
    first_music_path, _first_probe = providers_module.prepare_audio_wav(
        music_source,
        tmp_path / "project_cut" / "music.wav",
        shared_cache_dir=shared_cache,
    )
    second_music_path, _second_probe = providers_module.prepare_audio_wav(
        music_source,
        tmp_path / "project_decup" / "music.wav",
        shared_cache_dir=shared_cache,
    )
    assert len(convert_calls) == 1
    assert first_music_path.stat().st_ino == second_music_path.stat().st_ino
    assert len(list((shared_cache / "prepared_audio").glob("*.wav"))) == 1

    # Normalized dialogue cache hit across engines/projects.
    dialogue_video = _make_video(
        tmp_path / "dialogue_base.mp4",
        seconds=1.2,
        color="blue",
        with_audio=True,
    )
    timeline = base_timeline_from_video(dialogue_video)
    dialogue_calls: list[str] = []
    real_dialogue_run = dialogue_module.run_ffmpeg_safe

    def counting_dialogue_run(argv, **kwargs):
        dialogue_calls.append(str(kwargs.get("stage") or ""))
        return real_dialogue_run(argv, **kwargs)

    monkeypatch.setattr(
        dialogue_module,
        "run_ffmpeg_safe",
        counting_dialogue_run,
    )
    first_dialogue = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        tmp_path / "project_cut" / "dialogue.wav",
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    calls_after_first = len(dialogue_calls)
    assert calls_after_first >= 1
    second_dialogue = dialogue_module.build_normalized_dialogue_wav(
        timeline,
        tmp_path / "project_decup" / "dialogue.wav",
        voice_polish="clean",
        shared_cache_dir=shared_cache,
    )
    assert len(dialogue_calls) == calls_after_first
    assert second_dialogue["measured_lufs"] == first_dialogue["measured_lufs"]
    assert (
        len(
            list(
                (shared_cache / "prepared_audio").glob(
                    "dialogue_*.wav"
                )
            )
        )
        == 1
    )


def test_finalize_parallel_matches_sequential_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_dir = tmp_path / "finalize_out"
    output_dir.mkdir(parents=True)
    job_path = output_dir / "job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="finalize-perf",
            project_dir=str(output_dir.resolve()),
            source_video=str((tmp_path / "source.mp4").resolve()),
        ),
    )
    final_path = output_dir / "video_final.kdenlive"

    def fake_compile(_job_path: Path, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            '<mlt><profile width="320" height="180" '
            'frame_rate_num="30" frame_rate_den="1"/></mlt>',
            encoding="utf-8",
        )
        return target

    monkeypatch.setattr(
        studio_runner,
        "compile_envelope_kdenlive",
        fake_compile,
    )
    monkeypatch.setattr(
        studio_runner,
        "validate_kdenlive_file",
        lambda *_args, **_kwargs: {
            "ok": True,
            "errors": [],
            "warnings": [],
        },
    )
    monkeypatch.setattr(
        studio_runner,
        "refresh_run_summary",
        lambda _report: None,
    )

    lock = threading.Lock()
    state = {"active": 0, "peak": 0}

    def _enter() -> None:
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])

    def _leave() -> None:
        with lock:
            state["active"] -= 1

    def fake_qa(_final: Path, out_dir: Path, **_kwargs) -> dict[str, object]:
        _enter()
        try:
            time.sleep(0.02)
            sheet = Path(out_dir) / "qa_contact_sheet.png"
            sheet.write_bytes(b"qa-sheet")
            return {"ok": True, "qa_sheet_path": str(sheet)}
        finally:
            _leave()

    def fake_thumbnails(
        _final: Path,
        out_dir: Path,
        **_kwargs,
    ) -> dict[str, object]:
        _enter()
        try:
            time.sleep(0.02)
            sheet = Path(out_dir) / "thumbnails_sheet.png"
            sheet.write_bytes(b"thumbnails")
            return {
                "ok": True,
                "sheet_path": str(sheet),
                "thumbnails": [str(sheet)],
            }
        finally:
            _leave()

    def fake_validate(
        _final: Path,
        _job: Path,
        **kwargs,
    ) -> dict[str, object]:
        _enter()
        try:
            time.sleep(0.02)
            out_dir = Path(kwargs.get("output_dir") or output_dir)
            report_path = out_dir / "final_validation_report.json"
            payload: dict[str, object] = {
                "ok": True,
                "errors": [],
                "warnings": [],
                "report_path": str(report_path),
            }
            report_path.write_text(
                json.dumps(payload, sort_keys=True),
                encoding="utf-8",
            )
            return payload
        finally:
            _leave()

    def fake_dashboard(out_dir: Path, **_kwargs) -> Path:
        _enter()
        try:
            time.sleep(0.02)
            target = Path(out_dir) / "dashboard.html"
            target.write_text("<html>dashboard</html>", encoding="utf-8")
            return target
        finally:
            _leave()

    def fake_youtube(out_dir: Path, **_kwargs) -> Path:
        _enter()
        try:
            time.sleep(0.02)
            target = Path(out_dir) / "YOUTUBE_UPLOAD.md"
            target.write_text("# YouTube\n", encoding="utf-8")
            return target
        finally:
            _leave()

    monkeypatch.setattr(
        studio_runner,
        "generate_qa_contact_sheet",
        fake_qa,
    )
    monkeypatch.setattr(
        studio_runner,
        "extract_thumbnail_candidates",
        fake_thumbnails,
    )
    monkeypatch.setattr(
        studio_runner,
        "validate_final_project",
        fake_validate,
    )
    monkeypatch.setattr(
        studio_runner,
        "build_project_dashboard_html",
        fake_dashboard,
    )
    monkeypatch.setattr(
        studio_runner,
        "build_youtube_upload_md",
        fake_youtube,
    )
    studio = studio_runner.StudioRunner(workspace_root=tmp_path)
    spec = StudioRunSpec(
        inputs=[str(tmp_path / "source.mp4")],
        output_dir=str(output_dir),
        stages=["finalize"],
        qa_timeout_sec=0.0,
    )
    job = JobState.model_validate_json(
        job_path.read_text(encoding="utf-8")
    )

    def _run_once(parallel: bool) -> tuple[dict[str, object], dict[str, bytes]]:
        state["active"] = 0
        state["peak"] = 0
        report = StudioRunReport(ok=True)
        if parallel:
            runner_fn = _ORIGINAL_RUN_PARALLEL_ORDERED
        else:
            def runner_fn(items, worker_fn, **_kwargs):
                return [worker_fn(item) for item in items]

        monkeypatch.setattr(
            studio_runner,
            "run_parallel_ordered",
            runner_fn,
        )
        studio._run_finalize_stage(
            spec=spec,
            job_path=job_path,
            job=job,
            output_dir=output_dir,
            primary=final_path,
            profile=None,  # type: ignore[arg-type]
            report=report,
        )
        files = {
            name: (output_dir / name).read_bytes()
            for name in (
                "qa_contact_sheet.png",
                "thumbnails_sheet.png",
                "final_validation_report.json",
                "dashboard.html",
                "YOUTUBE_UPLOAD.md",
            )
        }
        payload = {
            "artifacts": report.artifacts,
            "validation": report.validation,
            "qa_sheet_path": report.qa_sheet_path,
            "dashboard_path": report.dashboard_path,
            "youtube_upload_path": report.youtube_upload_path,
            "warnings": report.warnings,
        }
        return payload, files

    _ORIGINAL_RUN_PARALLEL_ORDERED = studio_runner.run_parallel_ordered
    sequential_payload, sequential_files = _run_once(parallel=False)
    sequential_peak = state["peak"]
    parallel_payload, parallel_files = _run_once(parallel=True)
    parallel_peak = state["peak"]
    monkeypatch.setattr(
        studio_runner,
        "run_parallel_ordered",
        _ORIGINAL_RUN_PARALLEL_ORDERED,
    )
    assert sequential_peak == 1
    assert parallel_peak >= 2
    assert parallel_payload == sequential_payload
    assert parallel_files == sequential_files


def test_probe_cache_consolidates_index_and_recovers_corruption(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_dir = tmp_path / "probe_cache"
    monkeypatch.setenv("VF_PROBE_CACHE_DIR", str(cache_dir))
    clear_probe_cache()
    source = _make_video(
        tmp_path / "probe_source.mp4",
        seconds=0.4,
        color="red",
    )
    copies: list[Path] = []
    for index in range(6):
        target = tmp_path / f"probe_copy_{index}.mp4"
        shutil.copyfile(source, target)
        copies.append(target)
    try:
        for candidate in copies:
            probe = probe_media(candidate)
            assert probe.has_video is True
        files = sorted(path.name for path in cache_dir.iterdir())
        assert files == ["probe_cache_index.json"]
        index_payload = json.loads(
            (cache_dir / "probe_cache_index.json").read_text(
                encoding="utf-8"
            )
        )
        assert index_payload["schema_version"] == 2
        assert len(index_payload["entries"]) == 6
        assert list(cache_dir.glob("probe_*.json")) == [
            cache_dir / "probe_cache_index.json"
        ]

        index_path = cache_dir / "probe_cache_index.json"
        index_path.write_text("{corrupted-index", encoding="utf-8")
        clear_probe_cache()
        recovered = probe_media(copies[0])
        assert recovered.has_video is True
        rewritten = json.loads(index_path.read_text(encoding="utf-8"))
        assert rewritten["schema_version"] == 2
        assert rewritten["resolved_path"] == str(copies[0].resolve())
        assert len(list(cache_dir.iterdir())) == 1
    finally:
        clear_probe_cache()

def test_shorts_prepared_broll_cache_reuses_bottom_clip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    shared_cache = tmp_path / "shared_cache"
    source = _make_video(
        tmp_path / "bottom_source.mp4",
        seconds=1.0,
        color="green",
    )
    encode_calls: list[str] = []
    original_run = shorts_pipeline.run_ffmpeg_safe

    def counting_run(argv, **kwargs):
        stage = str(kwargs.get("stage") or "")
        if stage == "short_bottom_cover_clip":
            encode_calls.append(stage)
        return original_run(argv, **kwargs)

    monkeypatch.setattr(
        shorts_pipeline,
        "run_ffmpeg_safe",
        counting_run,
    )
    first = shorts_pipeline._prepare_bottom_cover_clip(
        source,
        tmp_path / "short_a" / "_dados" / "assets" / "broll" / "a.mkv",
        target_width=320,
        target_height=180,
        duration_sec=0.6,
        fps=30.0,
        motion_index=0,
        shared_cache_dir=shared_cache,
    )
    second = shorts_pipeline._prepare_bottom_cover_clip(
        source,
        tmp_path / "short_b" / "_dados" / "assets" / "broll" / "b.mkv",
        target_width=320,
        target_height=180,
        duration_sec=0.6,
        fps=30.0,
        motion_index=0,
        shared_cache_dir=shared_cache,
    )
    assert encode_calls == ["short_bottom_cover_clip"]
    assert first.is_file() and second.is_file()
    assert first.stat().st_ino == second.stat().st_ino
    assert len(list((shared_cache / "prepared_broll").glob("*.mkv"))) == 1
