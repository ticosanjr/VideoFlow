"""Fase 4: probe cache consolidation, QA parallel parity and scene_map reuse."""

from __future__ import annotations

import json
import os
import shutil
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from vf_shorts import face_tracker
from vf_shorts.face_tracker import (
    build_smoothed_crop_keyframes,
    track_speaker_from_segments_detailed,
)

import vf_core.ffmpeg as ffmpeg_module
from vf_core.ffmpeg import (
    clear_probe_cache,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.scene_map import SceneMap, SceneSegment


def _make_video(path: Path, *, seconds: float = 0.4) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s=160x90:d={seconds}:r=10",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=60.0,
        stage="phase4_perf_gap_video",
    )
    return path


def test_probe_media_consolidates_index_and_hits_without_ffprobe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_dir = tmp_path / "probe_cache"
    monkeypatch.setenv("VF_PROBE_CACHE_DIR", str(cache_dir))
    clear_probe_cache()
    source = _make_video(tmp_path / "probe_source.mp4")
    copies: list[Path] = []
    for index in range(2):
        target = tmp_path / f"probe_copy_{index}.mp4"
        shutil.copyfile(source, target)
        copies.append(target)
    spawns: list[list[str]] = []
    original_run = ffmpeg_module.run_ffmpeg_safe

    def counting_run(argv: list[str], **kwargs: object) -> object:
        if argv and "ffprobe" in Path(str(argv[0])).name:
            spawns.append(list(argv))
        return original_run(argv, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(ffmpeg_module, "run_ffmpeg_safe", counting_run)
    try:
        for index in range(50):
            probe = probe_media(copies[index % len(copies)])
            assert probe.has_video is True
        assert len(spawns) == len(copies)
        cache_files = sorted(path.name for path in cache_dir.iterdir())
        assert cache_files == ["probe_cache_index.json"]
        individual = [
            path
            for path in cache_dir.glob("probe_*.json")
            if path.name != "probe_cache_index.json"
        ]
        assert individual == []
        stored = json.loads(
            (cache_dir / "probe_cache_index.json").read_text(
                encoding="utf-8"
            )
        )
        assert stored["schema_version"] == 2
        assert len(stored["entries"]) == len(copies)

        clear_probe_cache()
        spawns_before_hits = len(spawns)
        for index in range(50):
            probe = probe_media(copies[index % len(copies)])
            assert probe.has_video is True
        assert len(spawns) == spawns_before_hits
        assert sorted(path.name for path in cache_dir.iterdir()) == [
            "probe_cache_index.json"
        ]

        index_path = cache_dir / "probe_cache_index.json"
        index_path.write_text("{corrupted-index", encoding="utf-8")
        clear_probe_cache()
        recovered = probe_media(copies[0])
        assert recovered.has_video is True
        assert len(spawns) == spawns_before_hits + 1
        assert sorted(path.name for path in cache_dir.iterdir()) == [
            "probe_cache_index.json"
        ]
        rebuilt = json.loads(index_path.read_text(encoding="utf-8"))
        assert rebuilt["resolved_path"] == str(copies[0].resolve())
    finally:
        clear_probe_cache()


def test_qa_sheet_parallel_matches_sequential_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import qa_sheet as qa_module

    project = tmp_path / "parallel_sheet.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")

    def fake_timing(_project: Path):
        root = ET.Element("mlt")
        profile = ET.SubElement(root, "profile")
        profile.set("width", "1920")
        profile.set("height", "1080")
        profile.set("frame_rate_num", "30")
        profile.set("frame_rate_den", "1")
        return root, 30, 1, 60

    def fake_extract(_melt, _project, frame, dest_png, **_kwargs):
        time.sleep(max(0.005, 0.05 - (frame % 4) * 0.01))
        Image.new(
            "RGB",
            (64, 36),
            (frame * 4 % 255, 80, 160),
        ).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(qa_module, "_parse_project_timing", fake_timing)
    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)
    timestamps = [0.2, 0.8, 1.4, 1.9]
    sequential = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "sheet_sequential",
        timestamps_sec=timestamps,
        max_workers=1,
        timeout_sec=0.0,
    )
    parallel = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "sheet_parallel",
        timestamps_sec=timestamps,
        max_workers=3,
        timeout_sec=0.0,
    )
    default = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "sheet_default",
        timestamps_sec=timestamps,
        timeout_sec=0.0,
    )
    assert sequential["ok"] is True, sequential
    assert parallel["ok"] is True, parallel
    assert default["ok"] is True, default
    expected_frames = [6, 24, 42, 57]
    assert sequential["frames"] == expected_frames
    assert parallel["frames"] == expected_frames
    assert parallel["labels"] == sequential["labels"]
    assert parallel["timestamps_sec"] == sequential["timestamps_sec"]
    assert parallel["visual_qa"]["frames"] == sequential["visual_qa"]["frames"]
    assert Path(parallel["qa_sheet_path"]).read_bytes() == Path(
        sequential["qa_sheet_path"]
    ).read_bytes()
    worker_cap = min(3, os.cpu_count() or 1)
    assert default["max_workers"] == worker_cap


def test_face_tracker_scene_map_reuses_anchors_without_videocapture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "scene_source.mp4"
    video.write_bytes(b"fake-video-not-opened-when-scene-map-covers")
    calls: list[float] = []

    class _UnexpectedCapture:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            calls.append(1.0)

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            pass

    monkeypatch.setattr(face_tracker.cv2, "VideoCapture", _UnexpectedCapture)
    scene_map = SceneMap(
        source_video=str(video),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                source_start_sec=0.0,
                source_end_sec=4.0,
                cx=0.31,
                cy=0.42,
                bw=0.2,
                bh=0.3,
                has_face=True,
            )
        ],
    )
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 4.0,
                "edited_start_sec": 0.0,
                "duration_sec": 4.0,
            }
        ],
        sample_fps=2.0,
        scene_map=scene_map,
    )
    assert calls == []
    assert method == "scene_map"
    assert points
    assert all(point.cx == pytest.approx(0.31) for point in points)
    assert all(point.cy == pytest.approx(0.42) for point in points)
    entry = tracking[0]
    assert entry["tracking_method"] == "scene_map"
    assert entry["tracking_mode"] == "face"
    assert entry["reason"] == "scene_map_reuse"
    assert entry["frames_decoded"] > 0
    assert entry["decode_backend"] == "scene_map"
    assert entry["fallback_used"] is False
    keyframes = build_smoothed_crop_keyframes(
        points,
        duration_sec=4.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    assert keyframes
    assert keyframes[0]["frame_offset"] == 0
    assert all(int(item["width"]) > 1080 for item in keyframes)

    calls.clear()
    monkeypatch.setattr(
        face_tracker,
        "_load_detectors",
        lambda: (
            {
                "alt2": None,
                "default": None,
                "profile": None,
                "upperbody": None,
            },
            "ffmpeg",
        ),
    )

    class _CoveredCapture:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            calls.append(1.0)

        def isOpened(self) -> bool:
            return True

        def get(self, *_args: object, **_kwargs: object) -> float:
            return 30.0

        def set(self, *_args: object, **_kwargs: object) -> bool:
            return True

        def read(self) -> tuple[bool, np.ndarray]:
            return True, np.zeros((32, 32, 3), dtype=np.uint8)

        def release(self) -> None:
            pass

    monkeypatch.setattr(face_tracker.cv2, "VideoCapture", _CoveredCapture)
    partial_map = SceneMap(
        source_video=str(video),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=2.0,
                source_start_sec=0.0,
                source_end_sec=2.0,
                cx=0.31,
                cy=0.42,
                bw=0.2,
                bh=0.3,
                has_face=True,
            )
        ],
    )
    partial_points, _partial_method, partial_tracking = (
        track_speaker_from_segments_detailed(
            video,
            [
                {
                    "source_start_sec": 0.0,
                    "source_end_sec": 2.0,
                    "edited_start_sec": 0.0,
                    "duration_sec": 2.0,
                },
                {
                    "source_start_sec": 2.0,
                    "source_end_sec": 4.0,
                    "edited_start_sec": 2.0,
                    "duration_sec": 2.0,
                },
            ],
            sample_fps=2.0,
            scene_map=partial_map,
        )
    )
    assert len(calls) == 1
    assert partial_points
    assert partial_tracking[0]["tracking_method"] == "scene_map"
    assert partial_tracking[1]["tracking_method"] != "scene_map"
