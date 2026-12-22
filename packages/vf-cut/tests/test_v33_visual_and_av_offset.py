from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np

from vf_cut import clips, media


def _rms_with_block() -> np.ndarray:
    rms = np.full(200, -80.0, dtype=np.float64)
    rms[40:80] = -20.0
    return rms


def _probs(n_bins: int) -> np.ndarray:
    return np.ones(n_bins, dtype=np.float64)


def test_probe_gap_visual_motion_classifies_static_and_animated(
    make_mp4,
    ffmpeg: str,
    tmp_path: Path,
) -> None:
    static = tmp_path / "static.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=160x90:d=2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(static),
        ],
        check=True,
    )
    animated = make_mp4("animated.mp4", seconds=2.0, audio="none")

    static_score, static_kind = media.probe_gap_visual_motion(
        static,
        0.2,
        1.8,
    )
    animated_score, animated_kind = media.probe_gap_visual_motion(
        animated,
        0.2,
        1.8,
    )

    assert static_score is not None
    assert static_kind == "static_pause"
    assert animated_score is not None
    assert animated_kind == "active_visual_broll"


def test_probe_gap_visual_motion_uses_cv2_without_ffmpeg_spawns(
    make_mp4,
    monkeypatch,
    tmp_path: Path,
) -> None:
    animated = make_mp4("animated_cv2.mp4", seconds=2.0, audio="none")
    spawns: list[list[str]] = []
    original_run = media.run_ffmpeg_safe

    def counting_run(argv: list[str], **kwargs: object) -> object:
        spawns.append(list(argv))
        return original_run(argv, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(media, "run_ffmpeg_safe", counting_run)
    score, kind = media.probe_gap_visual_motion(animated, 0.2, 1.8)
    assert score is not None
    assert kind == "active_visual_broll"
    assert spawns == []


def test_probe_gap_visual_motion_falls_back_to_ffmpeg_without_cv2(
    make_mp4,
    monkeypatch,
    tmp_path: Path,
) -> None:
    animated = make_mp4("animated_fallback.mp4", seconds=2.0, audio="none")
    monkeypatch.setitem(sys.modules, "cv2", None)
    spawns: list[list[str]] = []
    original_run = media.run_ffmpeg_safe

    def counting_run(argv: list[str], **kwargs: object) -> object:
        spawns.append(list(argv))
        return original_run(argv, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(media, "run_ffmpeg_safe", counting_run)
    score, kind = media.probe_gap_visual_motion(animated, 0.2, 1.8)
    assert score is not None
    assert kind == "active_visual_broll"
    assert len(spawns) >= 2


def test_probe_gap_visual_motion_missing_file_is_unchecked(
    tmp_path: Path,
) -> None:
    assert media.probe_gap_visual_motion(
        tmp_path / "missing.mp4",
        0.0,
        30.0,
    ) == (None, "unchecked")


def test_av_start_offset_shifts_clips_by_1440_samples() -> None:
    rms = _rms_with_block()
    audio = np.zeros(32000, dtype=np.float32)

    base = clips.detect_atomic_clips(
        audio,
        rms,
        vad_probs_fn=lambda _audio: _probs(rms.size),
    )
    shifted = clips.detect_atomic_clips(
        audio,
        rms,
        av_start_offset_sec=0.030,
        vad_probs_fn=lambda _audio: _probs(rms.size),
    )

    assert base
    assert shifted
    assert shifted[0].start_sample == base[0].start_sample + 1440
    assert shifted[0].end_sample == base[0].end_sample + 1440


def test_negative_av_offset_clamps_at_zero() -> None:
    rms = np.full(200, -80.0, dtype=np.float64)
    rms[0:40] = -20.0
    audio = np.zeros(32000, dtype=np.float32)

    shifted = clips.detect_atomic_clips(
        audio,
        rms,
        av_start_offset_sec=-0.050,
        vad_probs_fn=lambda _audio: _probs(rms.size),
    )

    assert shifted
    assert shifted[0].start_sample == 0
