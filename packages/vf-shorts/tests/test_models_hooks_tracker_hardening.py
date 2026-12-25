"""Hardening regression tests for models, hook selector and face tracker."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from vf_core.contracts import EditedSentence, EditedTranscript

from vf_shorts import face_tracker
from vf_shorts.face_tracker import (
    build_smoothed_crop_keyframes,
    compute_safe_face_crop,
    track_speaker,
    track_speaker_from_segments_detailed,
)
from vf_shorts.hook_selector import (
    _normalize_exclude_windows,
    suggest_short_hooks,
)
from vf_shorts.models import (
    FaceTrackPoint,
    ShortCreateResult,
    ShortHookCandidate,
)


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
    )


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def test_models_reject_nan_infinity_and_inverted_result_bounds() -> None:
    with pytest.raises(ValidationError):
        ShortHookCandidate(
            start_sec=0.0,
            end_sec=10.0,
            duration_sec=10.0,
            score=float("nan"),
        )
    with pytest.raises(ValidationError):
        FaceTrackPoint(time_sec=0.0, cx=float("inf"), cy=0.5)
    with pytest.raises(ValidationError):
        ShortCreateResult(duration_sec=float("nan"))
    with pytest.raises(ValidationError, match="short_result_invalid_bounds"):
        ShortCreateResult(start_sec=5.0, end_sec=2.0)
    assert ShortCreateResult(start_sec=5.0, end_sec=0.0).end_sec == 0.0
    assert ShortCreateResult(start_sec=2.0, end_sec=5.0).end_sec == 5.0


def test_suggest_short_hooks_rejects_nonfinite_params_and_filters_inf_excludes() -> None:
    transcript = _transcript(
        [_sentence(0, 0.0, 10.0, "gancho inicial forte aqui")],
        duration=10.0,
    )
    for kwargs in (
        {"min_duration_sec": float("nan")},
        {"max_duration_sec": float("inf")},
        {"min_duration_sec": 0.0},
        {"min_duration_sec": 20.0, "max_duration_sec": 10.0},
    ):
        with pytest.raises(ValueError, match="invalid_hook_duration_bounds"):
            suggest_short_hooks(transcript, **kwargs)
    for separation in (float("inf"), float("nan"), -1.0):
        with pytest.raises(ValueError, match="invalid_hook_separation"):
            suggest_short_hooks(transcript, min_separation_sec=separation)
    assert _normalize_exclude_windows(
        [
            (0.0, float("inf")),
            (1.0, 5.0),
            (float("nan"), 4.0),
            (-1.0, 2.0),
        ]
    ) == [(1.0, 5.0)]
    zero_end = _transcript(
        [_sentence(0, 0.0, 0.0, "gancho sem duracao")],
        duration=10.0,
    )
    assert suggest_short_hooks(zero_end, max_hooks=1) == []


def test_face_tracker_rejects_invalid_timeout_and_nonfinite_inputs() -> None:
    missing = Path("/tmp/vf-shorts-does-not-exist.mp4")
    segment = {
        "source_start_sec": 0.0,
        "source_end_sec": 2.0,
        "edited_start_sec": 0.0,
        "duration_sec": 2.0,
    }
    for timeout in (float("nan"), float("inf"), 0.0, -1.0):
        with pytest.raises(ValueError, match="invalid_tracking_timeout"):
            track_speaker(missing, 0.0, 2.0, timeout_sec=timeout)
        with pytest.raises(ValueError, match="invalid_tracking_timeout"):
            track_speaker_from_segments_detailed(
                missing,
                [segment],
                timeout_sec=timeout,
            )
    assert track_speaker(
        missing,
        0.0,
        2.0,
        sample_fps=float("nan"),
    ) == ([], "centered_fallback")
    assert track_speaker(missing, float("nan"), 2.0) == (
        [],
        "centered_fallback",
    )
    assert track_speaker(missing, 0.0, float("inf")) == (
        [],
        "centered_fallback",
    )
    assert track_speaker(missing, 2.0, 2.0) == ([], "centered_fallback")
    assert track_speaker_from_segments_detailed(
        missing,
        [segment],
        sample_fps=float("nan"),
    ) == ([], "centered_fallback", [])
    with pytest.raises(ValueError, match="invalid_speaker_x_hint"):
        track_speaker(missing, 0.0, 2.0, speaker_x_hint=float("nan"))
    with pytest.raises(ValueError, match="invalid_speaker_x_hint"):
        face_tracker._validate_hint(float("inf"))
    assert face_tracker._segment_values(
        {
            "source_start_sec": 0.0,
            "source_end_sec": float("nan"),
            "duration_sec": 2.0,
        }
    ) is None
    assert face_tracker._segment_values(
        {
            "source_start_sec": 0.0,
            "source_end_sec": 2.0,
            "edited_start_sec": float("inf"),
            "duration_sec": 2.0,
        }
    ) is None
    assert face_tracker._segment_values(
        SimpleNamespace(
            source_start_sec=0.0,
            source_end_sec=2.0,
            edited_start_sec=0.0,
            duration_sec=float("nan"),
        )
    ) is None
    assert face_tracker._segment_values(
        SimpleNamespace(
            source_start_sec=0.0,
            source_end_sec=2.0,
            edited_start_sec=0.0,
            duration_sec=2.0,
        )
    ) == (0.0, 2.0, 0.0, 2.0)
    keyframe_kwargs: dict[str, Any] = {
        "fps_num": 30,
        "fps_den": 1,
        "source_width": 1920,
        "source_height": 1080,
        "target_width": 1080,
        "target_height": 1920,
    }
    for duration in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="invalid_duration_sec"):
            build_smoothed_crop_keyframes(
                [],
                duration_sec=duration,
                **keyframe_kwargs,
            )
    assert build_smoothed_crop_keyframes(
        [],
        duration_sec=0.0,
        **keyframe_kwargs,
    ) == []
    assert build_smoothed_crop_keyframes(
        [],
        duration_sec=-1.0,
        **keyframe_kwargs,
    ) == []
    sanitized = compute_safe_face_crop(
        1920,
        1080,
        1080,
        1920,
        cx=float("nan"),
        cy=float("inf"),
        bw=float("nan"),
        bh=float("inf"),
    )
    fallback = compute_safe_face_crop(
        1920,
        1080,
        1080,
        1920,
        cx=0.5,
        cy=0.5,
        bw=0.0,
        bh=0.0,
    )
    assert sanitized == fallback


def test_face_tracker_parallel_segments_share_progress_without_tempdir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake-video")
    progress_dir = tmp_path / "progress"
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    created: list[tuple[Path, str, int]] = []
    tempdir_calls = {"count": 0}

    class RecordingTaskProgress(face_tracker.TaskProgress):
        def __init__(
            self,
            work_dir: Path,
            stage: str,
            total: int,
            **kwargs: Any,
        ) -> None:
            created.append((Path(work_dir), str(stage), int(total)))
            super().__init__(work_dir, stage, total, **kwargs)

    def fail_tempdir(*_args: Any, **_kwargs: Any) -> Any:
        tempdir_calls["count"] += 1
        raise AssertionError("TemporaryDirectory should not be opened")

    monkeypatch.setattr(face_tracker, "TaskProgress", RecordingTaskProgress)
    monkeypatch.setattr(face_tracker.tempfile, "TemporaryDirectory", fail_tempdir)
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
    monkeypatch.setattr(face_tracker, "probe_media", lambda _source: None)
    monkeypatch.setattr(
        face_tracker,
        "_read_frames_cv2",
        lambda *_args, **_kwargs: [(0, frame), (1, frame)],
    )
    segments = [
        {
            "source_start_sec": float(index),
            "source_end_sec": float(index + 1),
            "edited_start_sec": float(index),
            "duration_sec": 1.0,
        }
        for index in range(4)
    ]
    points, method, tracking = track_speaker_from_segments_detailed(
        video,
        segments,
        sample_fps=2.0,
        progress_dir=progress_dir,
    )
    assert points == []
    assert method == "centered_fallback"
    assert len(tracking) == 4
    assert created == [(progress_dir, "face_tracking", 12)]
    assert tempdir_calls["count"] == 0
    progress_path = progress_dir / "progress.json"
    assert progress_path.is_file()
    payload = json.loads(progress_path.read_text(encoding="utf-8"))
    assert payload["stage"] == "face_tracking"
    assert payload["total"] == 12
    assert payload["current"] == 12
    assert payload["percent"] == 100.0


def test_track_points_in_range_progress_dir_skips_tempdir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake-video")
    progress_dir = tmp_path / "progress_single"
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    created: list[tuple[Path, str, int]] = []
    tempdir_calls = {"count": 0}

    class RecordingTaskProgress(face_tracker.TaskProgress):
        def __init__(
            self,
            work_dir: Path,
            stage: str,
            total: int,
            **kwargs: Any,
        ) -> None:
            created.append((Path(work_dir), str(stage), int(total)))
            super().__init__(work_dir, stage, total, **kwargs)

    def fail_tempdir(*_args: Any, **_kwargs: Any) -> Any:
        tempdir_calls["count"] += 1
        raise AssertionError("TemporaryDirectory should not be opened")

    monkeypatch.setattr(face_tracker, "TaskProgress", RecordingTaskProgress)
    monkeypatch.setattr(face_tracker.tempfile, "TemporaryDirectory", fail_tempdir)
    monkeypatch.setattr(
        face_tracker,
        "_read_frames_cv2",
        lambda *_args, **_kwargs: [(0, frame), (1, frame)],
    )
    points, counts, stats = face_tracker._track_points_in_range(
        video,
        {
            "alt2": None,
            "default": None,
            "profile": None,
            "upperbody": None,
        },
        "ffmpeg",
        source_start_sec=0.0,
        source_end_sec=1.0,
        sample_fps=2.0,
        edited_start_sec=0.0,
        timeout_sec=5.0,
        progress_dir=progress_dir,
    )
    assert points == []
    assert sum(counts.values()) == 0
    assert stats["frames_decoded"] == 2
    assert created == [(progress_dir, "face_tracking", 3)]
    assert tempdir_calls["count"] == 0
    assert (progress_dir / "progress.json").is_file()
