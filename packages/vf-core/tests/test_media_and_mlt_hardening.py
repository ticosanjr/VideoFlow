from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

import vf_core.audio as audio_module
import vf_core.ctc_utils as ctc_module
from vf_core.audio import normalize_loudness_2pass, read_wav_mono_float32
from vf_core.ctc_utils import viterbi_align_tokens
from vf_core.face_framing import (
    FALLBACK_CX_NORM,
    FALLBACK_CY_NORM,
    FaceAnchor,
    face_anchor_from_box,
    stabilize_face_anchors,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    KdenliveVolumeKeyframe,
    compile_kdenlive_project,
    frames_to_mlt_timecode,
)
from vf_core.timeline_occupancy import (
    OccupancyInterval,
    load_timeline_occupancy,
    merge_windows,
)


def _property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _profile() -> KdenliveProfile:
    return KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)


def _spec_with_clips(
    tmp_path: Path,
    *,
    audio_clips: list[KdenliveClipItem],
    video_clips: list[KdenliveClipItem],
) -> KdenliveProjectSpec:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    return KdenliveProjectSpec(
        profile=_profile(),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=200,
                width=1920,
                height=1080,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=audio_clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=video_clips),
        ],
    )


def _filter_by_id(root: ET.Element, kdenlive_id: str) -> ET.Element:
    for item in root.findall(".//playlist/entry/filter"):
        if _property(item, "kdenlive_id") == kdenlive_id:
            return item
    raise AssertionError(f"filter not found: {kdenlive_id}")


def test_kdenlive_clamps_transform_and_volume_keyframes_to_clip_out(
    tmp_path: Path,
) -> None:
    audio_clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=10,
        duration_frames=30,
        gain_db=-2.0,
        volume_keyframes=[
            KdenliveVolumeKeyframe(frame_offset=0, db=0.0),
            KdenliveVolumeKeyframe(frame_offset=999, db=-20.0),
            KdenliveVolumeKeyframe(frame_offset=29, db=-5.0),
        ],
    )
    video_clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=10,
        duration_frames=30,
        transform_keyframes=[
            KdenliveTransformKeyframe(
                frame_offset=0,
                x=0,
                y=0,
                width=1920,
                height=1080,
            ),
            KdenliveTransformKeyframe(
                frame_offset=999,
                x=0,
                y=0,
                width=1920,
                height=1080,
                opacity=0.5,
            ),
        ],
    )
    output = tmp_path / "keyframes.kdenlive"
    compile_kdenlive_project(
        _spec_with_clips(
            tmp_path,
            audio_clips=[audio_clip],
            video_clips=[video_clip],
        ),
        output,
    )
    root = ET.parse(output).getroot()
    last_timecode = frames_to_mlt_timecode(39, 30, 1)
    volume = _filter_by_id(root, "volume")
    levels = _property(volume, "level")
    assert f"{last_timecode}=-22" in levels
    assert "00:00:01.333" not in levels
    transform = _filter_by_id(root, "qtblend")
    rect = _property(transform, "rect")
    assert f"{last_timecode}=0 0 1920 1080 0.500000" in rect
    assert "00:00:01.333" not in rect

    with pytest.raises(ValidationError):
        KdenliveVolumeKeyframe(frame_offset=0, db=float("nan"))
    with pytest.raises(ValidationError):
        KdenliveTransformKeyframe(
            frame_offset=0,
            x=0,
            y=0,
            width=10,
            height=10,
            rotation=float("inf"),
        )


def test_kdenlive_video_fade_clamps_alpha_to_clip_duration(
    tmp_path: Path,
) -> None:
    video_clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=5,
        duration_frames=10,
        video_fade_in_frames=50,
        video_fade_out_frames=50,
    )
    output = tmp_path / "fade.kdenlive"
    compile_kdenlive_project(
        _spec_with_clips(
            tmp_path,
            audio_clips=[],
            video_clips=[video_clip],
        ),
        output,
    )
    root = ET.parse(output).getroot()
    expected_in = frames_to_mlt_timecode(5, 30, 1)
    expected_out = frames_to_mlt_timecode(14, 30, 1)
    expected_end_tc = frames_to_mlt_timecode(9, 30, 1)
    fade_in = _filter_by_id(root, "fade_from_black")
    assert fade_in.get("in") == expected_in
    assert fade_in.get("out") == expected_out
    assert _property(fade_in, "alpha") == f"00:00:00.000=0;{expected_end_tc}=1"
    fade_out = _filter_by_id(root, "fade_to_black")
    assert fade_out.get("in") == expected_in
    assert fade_out.get("out") == expected_out
    assert _property(fade_out, "alpha") == f"00:00:00.000=1;{expected_end_tc}=0"


def test_kdenlive_crop_never_exceeds_source_bounds(tmp_path: Path) -> None:
    video_clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=30,
        crop=KdenliveCropSpec(left=2000, top=1200),
    )
    output = tmp_path / "crop.kdenlive"
    compile_kdenlive_project(
        _spec_with_clips(
            tmp_path,
            audio_clips=[],
            video_clips=[video_clip],
        ),
        output,
    )
    root = ET.parse(output).getroot()
    crop = _filter_by_id(root, "avfilter.crop")
    x = int(_property(crop, "av.x") or 0)
    y = int(_property(crop, "av.y") or 0)
    width = int(_property(crop, "av.w") or 0)
    height = int(_property(crop, "av.h") or 0)
    assert width >= 2 and height >= 2
    assert x >= 0 and y >= 0
    assert x + width <= 1920
    assert y + height <= 1080


def test_viterbi_rejects_nan_and_uses_int32_backpointers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nan_probs = np.zeros((5, 4), dtype=np.float64)
    nan_probs[2, 1] = np.nan
    assert viterbi_align_tokens(nan_probs, [1], 0) == []

    original_full = ctc_module.np.full
    captured_dtypes: list[np.dtype[object]] = []

    def tracking_full(
        shape: object,
        fill_value: object,
        *args: object,
        **kwargs: object,
    ) -> np.ndarray:
        dtype = kwargs.get("dtype")
        if dtype is not None:
            captured_dtypes.append(np.dtype(dtype))
        return original_full(shape, fill_value, *args, **kwargs)

    monkeypatch.setattr(ctc_module.np, "full", tracking_full)
    log_probs = original_full((7, 4), -10.0, dtype=np.float64)
    log_probs[:, 0] = -5.0
    log_probs[1:3, 1] = 0.0
    log_probs[4:6, 2] = 0.0
    spans = viterbi_align_tokens(log_probs, [1, 2], 0)
    assert spans
    assert np.dtype(np.int32) in captured_dtypes
    assert np.dtype(np.int16) not in captured_dtypes


def test_face_framing_guards_nan_inputs() -> None:
    anchor = face_anchor_from_box(
        float("nan"),
        float("inf"),
        0.2,
        0.3,
        confidence=float("nan"),
    )
    assert anchor.cx_norm == FALLBACK_CX_NORM
    assert anchor.cy_norm == FALLBACK_CY_NORM
    assert anchor.confidence == 0.0
    assert anchor.box_w_norm == pytest.approx(0.2)
    assert anchor.box_h_norm == pytest.approx(0.3)
    with pytest.raises(ValidationError):
        FaceAnchor(cx_norm=float("nan"))

    def _anchor(cx: float) -> FaceAnchor:
        return FaceAnchor(
            cx_norm=cx,
            cy_norm=0.40,
            box_w_norm=0.22,
            box_h_norm=0.30,
            confidence=1.0,
            sample_count=1,
        )

    valid = [_anchor(0.43) for _ in range(4)]
    outlier = _anchor(0.76)
    stabilized = stabilize_face_anchors(
        [*valid, outlier],
        None,
        max_drift_x=float("nan"),
        max_drift_y=float("inf"),
    )
    assert len(stabilized) == 5
    assert abs(stabilized[-1].cx_norm - 0.43) <= 0.08
    assert all(abs(item.cx_norm - 0.43) <= 0.08 for item in stabilized)


def test_audio_rejects_invalid_loudness_params_and_handles_truncated_wav(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = tmp_path / "missing.wav"
    output = tmp_path / "normalized.wav"
    with pytest.raises(ValueError, match="invalid_loudness_params"):
        normalize_loudness_2pass(missing, output, sample_rate=0)
    with pytest.raises(ValueError, match="invalid_loudness_params"):
        normalize_loudness_2pass(missing, output, target_lufs=float("nan"))
    with pytest.raises(ValueError, match="invalid_loudness_params"):
        normalize_loudness_2pass(
            missing,
            output,
            true_peak_dbtp=float("inf"),
        )

    class _TruncatedWave:
        def __enter__(self) -> _TruncatedWave:
            return self

        def __exit__(self, *args: object) -> bool:
            return False

        def getnchannels(self) -> int:
            return 2

        def getsampwidth(self) -> int:
            return 2

        def getframerate(self) -> int:
            return 16000

        def getnframes(self) -> int:
            return 2

        def readframes(self, _count: int) -> bytes:
            return b"\x00\x01\x02\x03\x04\x05\x06"

    monkeypatch.setattr(
        audio_module.wave,
        "open",
        lambda *args, **kwargs: _TruncatedWave(),
    )
    samples, rate = read_wav_mono_float32(tmp_path / "truncated.wav")
    assert rate == 16000
    assert samples.dtype == np.float32
    assert samples.size == 1


def test_timeline_occupancy_skips_malformed_scene_map_segments(
    tmp_path: Path,
) -> None:
    scene_path = tmp_path / "scene_map.json"
    scene_path.write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 10.0,
                        "end_sec": 5.0,
                        "is_screen_recording": True,
                    },
                    {
                        "start_sec": "bad",
                        "end_sec": 6.0,
                        "is_screen_recording": True,
                    },
                    {
                        "start_sec": 2.5,
                        "end_sec": 4.5,
                        "is_screen_recording": True,
                    },
                    {
                        "start_sec": 4.5,
                        "end_sec": 6.0,
                        "is_screen_recording": False,
                    },
                    {
                        "start_sec": float("nan"),
                        "end_sec": 3.0,
                        "is_screen_recording": True,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "occupancy-hardening",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "scene_map_path": str(scene_path),
            }
        ),
        encoding="utf-8",
    )
    occupancy = load_timeline_occupancy(job_path)
    assert occupancy.intervals(tracks=["screen_recording"]) == [(2.5, 4.5)]

    assert merge_windows(
        [
            (0.0, float("nan")),
            (float("inf"), 2.0),
            (3.0, 3.0),
            (1.0, 4.0),
        ]
    ) == [(1.0, 4.0)]
    with pytest.raises(ValidationError):
        OccupancyInterval(
            track="V2",
            start_sec=0.0,
            end_sec=float("nan"),
        )
