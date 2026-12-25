"""Fase 5: cache content-addressed, dedup de input, PiP nativo e timings."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = ROOT / "tools"
for extra_path in (ROOT, TESTS_DIR, TOOLS_DIR):
    if str(extra_path) not in sys.path:
        sys.path.insert(0, str(extra_path))

import run_full_showcase as showcase_runner  # noqa: E402

from vf_core.artifact_cache import (  # noqa: E402
    artifact_cache_path,
    get_artifact_cache_stats,
    get_or_build_artifact,
    lookup_cached_artifact,
    materialize_cached_artifact,
    reset_artifact_cache_stats,
    store_artifact_file,
)
from vf_core.contracts import (  # noqa: E402
    EditedSentence,
    EditedTranscript,
    EditedWord,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline  # noqa: E402
from vf_core.kdenlive import (  # noqa: E402
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.scene_map import (  # noqa: E402
    SceneMap,
    build_scene_map_cached,
)


def test_artifact_cache_hit_once_and_atomic_failure_cleanup(
    tmp_path: Path,
) -> None:
    reset_artifact_cache_stats()
    cache_dir = tmp_path / "cache"
    calls = {"count": 0}

    def builder(staging: Path) -> Path:
        calls["count"] += 1
        staging.write_text("artifact-body", encoding="utf-8")
        return staging

    first = get_or_build_artifact(
        cache_dir,
        "same-key",
        builder,
        suffix=".txt",
    )
    second = get_or_build_artifact(
        cache_dir,
        "same-key",
        builder,
        suffix=".txt",
    )
    assert first == second
    assert first.read_text(encoding="utf-8") == "artifact-body"
    assert calls["count"] == 1
    stats = get_artifact_cache_stats()
    assert stats == {"hits": 1, "misses": 1}

    def failing_builder(staging: Path) -> Path:
        staging.write_text("partial", encoding="utf-8")
        raise RuntimeError("builder_boom")

    with pytest.raises(RuntimeError, match="builder_boom"):
        get_or_build_artifact(
            cache_dir,
            "broken-key",
            failing_builder,
            suffix=".txt",
        )
    broken_target = artifact_cache_path(cache_dir, "broken-key", suffix=".txt")
    assert not broken_target.exists()
    assert not list(cache_dir.glob(".*.tmp*"))
    assert sorted(path.name for path in cache_dir.iterdir()) == ["same-key.txt"]
    retry = get_or_build_artifact(
        cache_dir,
        "broken-key",
        lambda staging: staging.write_text("good", encoding="utf-8") or staging,
        suffix=".txt",
    )
    assert retry.read_text(encoding="utf-8") == "good"


def test_artifact_cache_concurrent_calls_build_only_once(tmp_path: Path) -> None:
    reset_artifact_cache_stats()
    cache_dir = tmp_path / "cache"
    start = threading.Event()
    calls = {"count": 0}
    guard = threading.Lock()

    def slow_builder(staging: Path) -> Path:
        with guard:
            calls["count"] += 1
        start.wait(timeout=2.0)
        staging.write_text("concurrent-body", encoding="utf-8")
        return staging

    results: list[Path] = []
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            results.append(
                get_or_build_artifact(
                    cache_dir,
                    "concurrent-key",
                    slow_builder,
                    suffix=".txt",
                )
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    time.sleep(0.05)
    start.set()
    for thread in threads:
        thread.join(timeout=5.0)
    assert not errors
    assert len(results) == 4
    assert calls["count"] == 1
    assert len({path.resolve() for path in results}) == 1


def test_materialize_cached_artifact_hardlink_and_direct_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_dir = tmp_path / "cache"
    source = get_or_build_artifact(
        cache_dir,
        "link-key",
        lambda staging: staging.write_text("data", encoding="utf-8") or staging,
        suffix=".bin",
    )
    hardlink_dest = tmp_path / "copy.bin"
    materialized = materialize_cached_artifact(source, hardlink_dest)
    assert materialized == hardlink_dest.resolve()
    assert os.path.samefile(source, materialized)

    real_link = os.link

    def fail_link(_src: object, _dst: object) -> None:
        raise OSError("cross-device link")

    monkeypatch.setattr(os, "link", fail_link)
    direct_dest = tmp_path / "direct.bin"
    direct = materialize_cached_artifact(
        source,
        direct_dest,
        copy_fallback=False,
    )
    assert direct == source.resolve()
    assert not direct_dest.exists()
    copied_dest = tmp_path / "copied.bin"
    copied = materialize_cached_artifact(
        source,
        copied_dest,
        copy_fallback=True,
    )
    assert copied == copied_dest.resolve()
    assert copied.read_text(encoding="utf-8") == "data"
    assert not os.path.samefile(source, copied)
    monkeypatch.setattr(os, "link", real_link)

    reset_artifact_cache_stats()
    assert lookup_cached_artifact(cache_dir, "link-key", suffix=".bin") == source
    assert get_artifact_cache_stats()["hits"] == 1
    stored = tmp_path / "stored.bin"
    stored.write_text("stored", encoding="utf-8")
    stored_cache = store_artifact_file(
        cache_dir,
        "stored-key",
        stored,
        suffix=".bin",
    )
    assert stored_cache.is_file()
    assert os.path.samefile(stored, stored_cache)


def test_continuous_music_wav_shared_cache_reuses_hardlink(
    tmp_path: Path,
) -> None:
    from vf_audio.pipeline import _render_continuous_music_wav

    source = tmp_path / "music.wav"
    rate = 8000
    frames = rate
    values = (
        0.2 * np.sin(2.0 * np.pi * 220.0 * np.arange(frames) / rate) * 32767
    ).astype("<i2")
    stereo = np.repeat(values.reshape(-1, 1), 2, axis=1)
    with wave.open(str(source), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(stereo.tobytes())

    shared_cache = tmp_path / "shared_cache"
    tiled_cache = shared_cache / "music_tiled"
    reset_artifact_cache_stats()
    first = _render_continuous_music_wav(
        source,
        tmp_path / "project_a" / "music_tiled.wav",
        duration_sec=2.0,
        crossfade_sec=0.25,
        cache_dir=tiled_cache,
    )
    second = _render_continuous_music_wav(
        source,
        tmp_path / "project_b" / "music_tiled.wav",
        duration_sec=2.0,
        crossfade_sec=0.25,
        cache_dir=tiled_cache,
    )
    assert first.is_file() and second.is_file()
    assert os.path.samefile(first, second)
    assert first.read_bytes() == second.read_bytes()
    with wave.open(str(second), "rb") as reader:
        assert reader.getnframes() / float(reader.getframerate()) >= 2.0
    stats = get_artifact_cache_stats()
    assert stats == {"hits": 1, "misses": 1}
    assert len(list((shared_cache / "music_tiled").glob("*.wav"))) == 1


def test_prepared_audio_wav_shared_cache_reuses_hardlink(
    tmp_path: Path,
) -> None:
    from vf_audio.providers import prepare_audio_wav

    source = tmp_path / "tone.wav"
    rate = 48000
    frames = int(rate * 0.4)
    values = (
        0.25 * np.sin(2.0 * np.pi * 440.0 * np.arange(frames) / rate) * 32767
    ).astype("<i2")
    stereo = np.repeat(values.reshape(-1, 1), 2, axis=1)
    with wave.open(str(source), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(stereo.tobytes())
    shared_cache = tmp_path / "shared_audio"
    first_path, first_probe = prepare_audio_wav(
        source,
        tmp_path / "project_a" / "music.wav",
        shared_cache_dir=shared_cache,
    )
    second_path, second_probe = prepare_audio_wav(
        source,
        tmp_path / "project_b" / "music.wav",
        shared_cache_dir=shared_cache,
    )
    assert first_path.is_file() and second_path.is_file()
    assert os.path.samefile(first_path, second_path)
    assert first_probe.has_audio and second_probe.has_audio
    assert len(list((shared_cache / "prepared_audio").glob("*.wav"))) == 1


def test_scene_map_cache_reuses_analysis_across_projects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.scene_map as scene_map_module

    source = tmp_path / "source.mp4"
    source.write_bytes(b"source-video")
    profile = KdenliveProfile(width=320, height=180, fps_num=30, fps_den=1)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=2.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=60,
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
    calls = {"count": 0}

    def fake_build(base_timeline: BaseTimeline, output_path: Path) -> SceneMap:
        calls["count"] += 1
        payload = SceneMap(source_video=str(base_timeline.source_video))
        write_json_atomic(output_path, payload)
        return payload

    monkeypatch.setattr(scene_map_module, "build_scene_map", fake_build)
    reset_artifact_cache_stats()
    shared_cache = tmp_path / "shared_cache"
    out_a = tmp_path / "a" / "scene_map.json"
    out_b = tmp_path / "b" / "scene_map.json"
    first = build_scene_map_cached(
        base,
        out_a,
        cache_dir=shared_cache / "scene_maps",
        source_fingerprint="same-content",
    )
    second = build_scene_map_cached(
        base,
        out_b,
        cache_dir=shared_cache / "scene_maps",
        source_fingerprint="same-content",
    )
    assert first.source_video == str(source)
    assert second.source_video == str(source)
    assert calls["count"] == 1
    assert out_a.is_file() and out_b.is_file()
    assert os.path.samefile(out_a, out_b)
    stats = get_artifact_cache_stats()
    assert stats == {"hits": 1, "misses": 1}


def test_mograph_shared_cache_reuses_render_across_projects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_mograph.pipeline as pipeline_module
    from test_editorial_quality import _fake_motion_probe, _motion_job_fixture
    from vf_mograph.pipeline import apply_motion_project

    job_path = _motion_job_fixture(tmp_path)
    monkeypatch.setenv("VF_STUDIO_CACHE_DIR", str(tmp_path / "shared_cache"))
    monkeypatch.delenv("VF_MOGRAPH_CACHE_DIR", raising=False)
    render_jobs: list[int] = []

    def fake_batch(jobs, **kwargs):
        del kwargs
        render_jobs.append(len(jobs))
        probes = {}
        for job in jobs:
            job.output_webm.parent.mkdir(parents=True, exist_ok=True)
            job.output_webm.write_bytes(b"fake-alpha-webm")
            probes[str(job.asset_id)] = _fake_motion_probe()
        return probes, {}

    monkeypatch.setattr(
        pipeline_module,
        "render_html_alpha_webm_batch",
        fake_batch,
    )
    monkeypatch.setattr(
        pipeline_module,
        "probe_media",
        lambda _path: _fake_motion_probe(),
    )
    monkeypatch.setattr(
        pipeline_module,
        "probe_webm_has_alpha",
        lambda _path: True,
    )
    reset_artifact_cache_stats()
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
    first = apply_motion_project(
        output_dir=tmp_path / "project_a",
        job_state_path=job_path,
        items=[item],
        generate_review_html=False,
    )
    assert first.status == "completed"
    assert render_jobs == [1]
    second = apply_motion_project(
        output_dir=tmp_path / "project_b",
        job_state_path=job_path,
        items=[item],
        generate_review_html=False,
    )
    assert second.status == "completed"
    assert render_jobs == [1]
    manifest_a = json.loads(Path(first.manifest_path).read_text(encoding="utf-8"))
    manifest_b = json.loads(Path(second.manifest_path).read_text(encoding="utf-8"))
    path_a = Path(manifest_a["assets"][0]["path"])
    path_b = Path(manifest_b["assets"][0]["path"])
    assert path_a.is_file() and path_b.is_file()
    assert os.path.samefile(path_a, path_b)
    assert manifest_b["assets"][0]["meta"]["cached"] is True
    stats = get_artifact_cache_stats()
    assert stats["misses"] >= 1
    assert stats["hits"] >= 1


def test_engine_inputs_hardlink_or_direct_reference_without_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    a_roll = tmp_path / "source_a.mp4"
    a_roll.write_bytes(b"input-video-bytes")
    b_roll = tmp_path / "broll.mp4"
    b_roll.write_bytes(b"broll-bytes")

    cut_inputs = showcase_runner._engine_inputs(
        project_root,
        engine="vf_cut",
        a_roll=a_roll,
        b_roll_source=b_roll,
        stem="video",
    )
    decup_inputs = showcase_runner._engine_inputs(
        project_root,
        engine="vf_decup",
        a_roll=a_roll,
        b_roll_source=b_roll,
        stem="video",
    )
    cut_path = Path(cut_inputs[0].path)
    decup_path = Path(decup_inputs[0].path)
    assert cut_path.is_file() and decup_path.is_file()
    assert os.path.samefile(cut_path, a_roll)
    assert os.path.samefile(decup_path, a_roll)
    assert showcase_runner._discover_input_copies(
        project_root / "showcase_out",
        source_path=a_roll,
    ) == []

    def fail_link(_source: object, _destination: object) -> None:
        raise OSError("cross-device link unsupported")

    monkeypatch.setattr(showcase_runner.os, "link", fail_link)
    fallback_inputs = showcase_runner._engine_inputs(
        project_root,
        engine="vf_fallback",
        a_roll=a_roll,
        b_roll_source=b_roll,
        stem="video",
    )
    fallback_path = Path(fallback_inputs[0].path)
    assert fallback_path == a_roll.resolve()
    fallback_dir = project_root / "showcase_out" / "inputs" / "vf_fallback"
    assert not list(fallback_dir.glob("*.mp4"))


def test_facepip_uses_direct_mlt_crop_without_prerendered_mkv(
    tmp_path: Path,
) -> None:
    from vf_shorts.pipeline import create_short_project

    ffmpeg = showcase_runner.shutil.which("ffmpeg")
    assert ffmpeg is not None

    def make_video(path: Path, color: str) -> Path:
        completed = showcase_runner.subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s=640x360:d=1.2:r=30",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        return path

    presenter = make_video(tmp_path / "presenter.mp4", "blue")
    broll = make_video(tmp_path / "broll.mp4", "green")
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.1,
        edited_end_sec=1.0,
        source_start_sec=0.1,
        source_end_sec=1.0,
        text="short derivado sem prerender",
        words=[
            EditedWord(
                word="short",
                edited_start_sec=0.1,
                edited_end_sec=0.35,
                source_start_sec=0.1,
                source_end_sec=0.35,
            ),
            EditedWord(
                word="derivado",
                edited_start_sec=0.35,
                edited_end_sec=0.65,
                source_start_sec=0.35,
                source_end_sec=0.65,
            ),
            EditedWord(
                word="prerender",
                edited_start_sec=0.65,
                edited_end_sec=1.0,
                source_start_sec=0.65,
                source_end_sec=1.0,
            ),
        ],
    )
    transcript = EditedTranscript(
        source_video=str(presenter.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=1.2,
        sentences=[sentence],
    )
    transcript_path = tmp_path / "transcript.json"
    write_json_atomic(transcript_path, transcript)
    result = create_short_project(
        output_dir=tmp_path / "short_derived_9x16_out",
        start_sec=0.0,
        end_sec=1.0,
        video_path=presenter,
        transcript_path=transcript_path,
        layout="broll_with_face_pip",
        bottom_media_path=str(broll),
        track_face=False,
        short_name="short_derived_9x16",
    )
    assert result.pip_segments_count >= 1
    facepip_mkvs = [
        path
        for path in Path(result.output_dir).rglob("*.mkv")
        if re.search(r"_facepip_\d+\.mkv$", path.name.casefold())
    ]
    assert facepip_mkvs == []
    base_payload = json.loads(
        Path(result.base_timeline_path).read_text(encoding="utf-8")
    )
    tracks = {
        track["name"]: track
        for track in base_payload["tracks"]
        if track["kind"] == "video"
    }
    v1_clips = tracks["V1"]["clips"]
    v4_clips = tracks["V4"]["clips"]
    assert v4_clips
    for clip in v4_clips:
        assert clip["asset_id"] == "source"
        assert clip["crop"] is not None
        assert clip["crop"]["left"] >= 0
        assert clip["crop"]["top"] >= 0
        assert clip["transform_keyframes"]
        rect = clip["transform_keyframes"][0]
        assert rect["width"] > 0 and rect["height"] > 0
    assert [
        (
            int(clip["timeline_in_frame"]),
            int(clip["source_in_frame"]),
            int(clip["duration_frames"]),
        )
        for clip in v4_clips
    ] == [
        (
            int(clip["timeline_in_frame"]),
            int(clip["source_in_frame"]),
            int(clip["duration_frames"]),
        )
        for clip in v1_clips
    ]
    job = json.loads(Path(result.job_state_path).read_text(encoding="utf-8"))
    manifest = json.loads(
        Path(job["manifests"]["shorts"]).read_text(encoding="utf-8")
    )
    facepip_assets = [
        asset
        for asset in manifest["assets"]
        if "facepip" in str(asset["asset_id"])
    ]
    assert facepip_assets
    assert all(
        Path(asset["path"]).resolve() == presenter.resolve()
        for asset in facepip_assets
    )
    assert validate_kdenlive_file(Path(result.kdenlive_path))["ok"] is True


def test_timings_cache_stats_payload_reports_hits_and_rate() -> None:
    payload = showcase_runner._timing_cache_stats(
        [
            {
                "pipeline_report": {
                    "artifacts": {
                        "cache_stats": {
                            "mograph": {"hits": 2, "misses": 1},
                            "decup": {"hits": 1, "misses": 0},
                        }
                    }
                }
            }
        ],
        {"hits": 3, "misses": 2},
    )
    assert payload["hits"] == 6
    assert payload["misses"] == 3
    assert payload["total"] == 9
    assert payload["hit_rate"] == pytest.approx(0.6667, abs=1e-4)
    assert payload["buckets"]["artifact_cache"] == {"hits": 3, "misses": 2}
