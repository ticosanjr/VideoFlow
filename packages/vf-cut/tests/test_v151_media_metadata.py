from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from vf_core.ffmpeg import MediaProbe

from vf_cut import media, models


def test_probe_media_extracts_stream_metadata(
    make_mp4, tmp_path: Path
) -> None:
    video = make_mp4(name="metadata.mp4", seconds=2.0)
    info = media.probe_media(video)

    assert Path(info.path).is_absolute()
    assert info.bit_rate > 0
    assert info.audio_duration_samples > 0
    assert abs(
        info.audio_duration_samples / info.sample_rate - info.duration_sec
    ) < 0.1
    assert info.audio_nb_frames > 0
    assert info.video_start_time_sec == 0.0
    assert info.audio_start_time_sec == 0.0
    assert info.video_stream_index == 0
    assert info.audio_stream_index == 1


def test_probe_media_preserves_nonstandard_stream_indexes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "fake.mp4"
    source.write_bytes(b"x" * 1000)
    payload = {
        "streams": [
            {
                "codec_type": "video",
                "index": 1,
                "nb_frames": "300",
                "r_frame_rate": "30/1",
                "width": 640,
                "height": 360,
                "bit_rate": "100000",
                "duration": "10.0",
                "start_time": "-0.020000",
            },
            {
                "codec_type": "audio",
                "index": 2,
                "sample_rate": "48000",
                "channels": 2,
                "time_base": "1/48000",
                "duration_ts": 480000,
                "duration": "10.0",
                "start_time": "0.030000",
                "nb_frames": "469",
            },
        ],
        "format": {"duration": "10.0", "bit_rate": "120000"},
    }
    monkeypatch.setattr(media, "find_ffprobe", lambda: "ffprobe")
    monkeypatch.setattr(
        media,
        "_core_probe_media",
        lambda source: MediaProbe(
            path=str(source),
            duration_sec=10.0,
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
            total_frames=300,
            has_video=True,
            has_audio=True,
            sample_rate=48000,
            channels=2,
            bit_rate=100000,
            video_stream_index=1,
            audio_stream_index=2,
        ),
    )
    monkeypatch.setattr(
        media,
        "_run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout=json.dumps(payload)
        ),
    )

    info = media.probe_media(source)

    assert info.video_stream_index == 1
    assert info.audio_stream_index == 2
    assert info.bit_rate == 100000
    assert info.audio_duration_samples == 480000
    assert info.audio_nb_frames == 469
    assert info.video_start_time_sec == -0.02
    assert info.audio_start_time_sec == 0.03


def test_probe_media_uses_fallbacks_for_legacy_ffprobe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "fake.mp4"
    source.write_bytes(b"x" * 1000)
    payload = {
        "streams": [
            {
                "codec_type": "video",
                "index": 0,
                "nb_frames": "300",
                "r_frame_rate": "30/1",
                "width": 640,
                "height": 360,
                "duration": "10.0",
            },
            {
                "codec_type": "audio",
                "index": 1,
                "sample_rate": "48000",
                "channels": 2,
                "duration": "9.5",
            },
        ],
        "format": {"duration": "10.0"},
    }
    monkeypatch.setattr(media, "find_ffprobe", lambda: "ffprobe")
    monkeypatch.setattr(
        media,
        "_core_probe_media",
        lambda source: MediaProbe(
            path=str(source),
            duration_sec=10.0,
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
            total_frames=300,
            has_video=True,
            has_audio=True,
            sample_rate=48000,
            channels=2,
            bit_rate=800,
            video_stream_index=0,
            audio_stream_index=1,
        ),
    )
    monkeypatch.setattr(
        media,
        "_run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout=json.dumps(payload)
        ),
    )

    info = media.probe_media(source)

    assert info.bit_rate == 800
    assert info.audio_duration_samples == 456000
    assert info.audio_nb_frames == max(1, 456000 // 1024)


def test_media_info_legacy_defaults() -> None:
    info = models.MediaInfo(
        path="/tmp/video.mp4",
        duration_sec=1.0,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        total_frames=30,
    )

    assert info.bit_rate == 0
    assert info.audio_duration_samples == 0
    assert info.audio_nb_frames == 0
    assert info.video_stream_index == 0
    assert info.audio_stream_index == 1
