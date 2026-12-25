"""Hardening regression tests for media, FFmpeg processes and synth atomicity."""

from __future__ import annotations

import io
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import vf_core.ffmpeg as core_ffmpeg
from pydantic import ValidationError

import vf_vault.media.audio as audio_module
import vf_vault.media.ffmpeg as ffmpeg_module
import vf_vault.media.music_synth as music_synth_module
import vf_vault.media.sfx_synth as sfx_synth_module
from vf_vault.media.audio import (
    AudioInfo,
    estimate_bpm,
    normalize_music,
    normalize_sfx,
)
from vf_vault.media.ffmpeg import (
    MediaInfo,
    MediaProcessingError,
    encode_png_stream,
    extract_frames_from_video,
    extract_middle_frame,
    image_to_ken_burns,
    normalize_video,
)
from vf_vault.media.music_synth import synthesize_music
from vf_vault.media.quality import FrameQuality, evaluate_frame_quality
from vf_vault.media.sfx_synth import synthesize_sfx


class _TimeoutProc:
    def __init__(self) -> None:
        self.pid = 12345
        self.returncode: int | None = None
        self.wait_calls: list[float | None] = []

    def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=timeout)

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        self.returncode = -9
        return -9

    def poll(self) -> int | None:
        return self.returncode


class _StreamProc:
    def __init__(self) -> None:
        self.pid = 54321
        self.stdin = io.BytesIO()
        self.returncode: int | None = 0
        self.wait_calls: list[float | None] = []

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        return 0 if self.returncode is None else self.returncode

    def poll(self) -> int | None:
        return self.returncode


def test_estimate_bpm_timeout_kills_process_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "audio.wav"
    source.write_bytes(b"fake-audio")
    proc = _TimeoutProc()
    popen_calls: list[tuple[list[str], dict[str, Any]]] = []
    killed: list[object] = []

    def fake_popen(cmd: list[str], **kwargs: Any) -> _TimeoutProc:
        popen_calls.append((cmd, kwargs))
        return proc

    def fake_kill(target: object) -> None:
        killed.append(target)

    monkeypatch.setattr(audio_module, "require_binary", lambda _name: "ffmpeg")
    monkeypatch.setattr(audio_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(core_ffmpeg, "kill_process_tree", fake_kill)

    with pytest.raises(MediaProcessingError):
        estimate_bpm(source)

    assert killed == [proc]
    assert proc.wait_calls == [5]
    assert len(popen_calls) == 1
    _cmd, kwargs = popen_calls[0]
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.PIPE
    assert kwargs["stderr"] is subprocess.PIPE
    if sys.platform == "win32":
        assert "creationflags" in kwargs
    else:
        assert kwargs["start_new_session"] is True


def test_encode_png_stream_aborts_process_and_cleans_tmp_on_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proc = _StreamProc()
    popen_calls: list[tuple[list[str], dict[str, Any]]] = []
    killed: list[object] = []

    def fake_popen(cmd: list[str], **kwargs: Any) -> _StreamProc:
        popen_calls.append((cmd, kwargs))
        Path(cmd[-1]).write_bytes(b"partial-output")
        return proc

    def fake_kill(target: object) -> None:
        killed.append(target)

    monkeypatch.setattr(ffmpeg_module, "require_binary", lambda _name: "ffmpeg")
    monkeypatch.setattr(ffmpeg_module, "resolve_h264_encoder", lambda _encoder: "libx264")
    monkeypatch.setattr(ffmpeg_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(core_ffmpeg, "kill_process_tree", fake_kill)

    def frames() -> Any:
        yield b"png-frame"
        raise RuntimeError("boom")

    output = tmp_path / "out.mp4"
    with pytest.raises(RuntimeError, match="boom"):
        encode_png_stream(frames(), output, fps=10, encoder="libx264")

    assert killed == [proc]
    assert proc.wait_calls == [5]
    assert proc.stdin is not None and proc.stdin.closed
    assert not output.exists()
    assert list(tmp_path.iterdir()) == []
    assert len(popen_calls) == 1
    _cmd, kwargs = popen_calls[0]
    assert kwargs["stdin"] is subprocess.PIPE
    assert kwargs["stdout"] is subprocess.DEVNULL
    if sys.platform == "win32":
        assert "creationflags" in kwargs
    else:
        assert kwargs["start_new_session"] is True


def test_encode_png_stream_finishes_with_600s_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proc = _StreamProc()
    killed: list[object] = []

    def fake_popen(cmd: list[str], **_kwargs: Any) -> _StreamProc:
        Path(cmd[-1]).write_bytes(b"encoded-output")
        return proc

    monkeypatch.setattr(ffmpeg_module, "require_binary", lambda _name: "ffmpeg")
    monkeypatch.setattr(ffmpeg_module, "resolve_h264_encoder", lambda _encoder: "libx264")
    monkeypatch.setattr(ffmpeg_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(core_ffmpeg, "kill_process_tree", killed.append)
    monkeypatch.setattr(
        ffmpeg_module,
        "probe_media",
        lambda _path: MediaInfo(
            duration_sec=1.0,
            width=320,
            height=180,
            fps=10.0,
            has_audio=False,
            has_alpha=False,
        ),
    )

    output = tmp_path / "ok.mp4"
    info = encode_png_stream(iter([b"png-frame"]), output, fps=10, encoder="libx264")

    assert info.width == 320
    assert output.read_bytes() == b"encoded-output"
    assert proc.wait_calls == [600]
    assert killed == []


def test_media_models_and_functions_reject_nan_and_infinity(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        MediaInfo(
            duration_sec=float("nan"),
            width=1,
            height=1,
            fps=30.0,
            has_audio=False,
            has_alpha=False,
        )
    with pytest.raises(ValidationError):
        AudioInfo(duration_sec=float("inf"), sample_rate=48000, channels=2)
    with pytest.raises(ValidationError):
        FrameQuality(
            mean_luma=float("nan"),
            sharpness=1.0,
            dhash=0,
            accepted=True,
        )

    missing_video = tmp_path / "missing.mp4"
    missing_audio = tmp_path / "missing.wav"
    missing_image = tmp_path / "missing.png"
    with pytest.raises(ValueError):
        evaluate_frame_quality(tmp_path / "missing.png", min_sharpness=float("nan"))
    with pytest.raises(ValueError):
        evaluate_frame_quality(tmp_path / "missing.png", min_luma=float("nan"))
    with pytest.raises(ValueError):
        evaluate_frame_quality(tmp_path / "missing.png", max_luma=float("inf"))
    with pytest.raises(ValueError):
        evaluate_frame_quality(tmp_path / "missing.png", min_sharpness=-1.0)
    with pytest.raises(ValueError):
        normalize_video(missing_video, tmp_path / "out.mp4", start_sec=float("nan"))
    with pytest.raises(ValueError):
        normalize_video(missing_video, tmp_path / "out.mp4", duration_sec=float("inf"))
    with pytest.raises(ValueError):
        extract_middle_frame(
            missing_video,
            tmp_path / "thumb.png",
            duration_sec=float("inf"),
        )
    with pytest.raises(ValueError):
        extract_frames_from_video(
            missing_video,
            tmp_path / "frames",
            timestamps=[float("nan")],
        )
    with pytest.raises(ValueError):
        image_to_ken_burns(
            missing_image,
            tmp_path / "ken.mp4",
            duration_sec=float("inf"),
        )
    with pytest.raises(ValueError):
        image_to_ken_burns(
            missing_image,
            tmp_path / "ken.mp4",
            zoom_end=float("nan"),
        )
    with pytest.raises(ValueError):
        estimate_bpm(missing_audio, min_bpm=float("nan"))
    with pytest.raises(ValueError):
        normalize_sfx(missing_audio, tmp_path / "out.wav", target_lufs=float("nan"))
    with pytest.raises(ValueError):
        normalize_sfx(missing_audio, tmp_path / "out.wav", true_peak_db=float("inf"))
    with pytest.raises(ValueError):
        normalize_sfx(missing_audio, tmp_path / "out.wav", max_duration_sec=float("nan"))
    with pytest.raises(ValueError):
        normalize_sfx(missing_audio, tmp_path / "out.wav", burst_trim_sec=float("inf"))
    with pytest.raises(ValueError):
        normalize_music(missing_audio, tmp_path / "out.flac", target_lufs=float("nan"))
    with pytest.raises(ValueError):
        normalize_music(missing_audio, tmp_path / "out.flac", true_peak_db=float("inf"))
    with pytest.raises(ValueError):
        normalize_music(
            missing_audio,
            tmp_path / "out.flac",
            max_duration_sec=float("nan"),
        )
    for duration in (float("nan"), float("inf"), 0.0):
        with pytest.raises(ValueError, match="duration_sec deve ser finito e > 0"):
            synthesize_music("tech-pulse", tmp_path / "bad.wav", duration_sec=duration)


def test_music_and_sfx_synth_write_atomically_and_clean_tmp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    music_dest = tmp_path / "music.wav"
    music_dest.write_bytes(b"old-music")

    def fail_replace(_src: object, _dst: object) -> None:
        raise OSError("replace failed")

    with monkeypatch.context() as patch:
        patch.setattr(music_synth_module.os, "replace", fail_replace)
        with pytest.raises(OSError, match="replace failed"):
            synthesize_music("tech-pulse", music_dest, duration_sec=0.1, seed=42)
    assert music_dest.read_bytes() == b"old-music"
    assert [path.name for path in tmp_path.iterdir()] == ["music.wav"]

    synthesize_music("tech-pulse", music_dest, duration_sec=0.1, seed=42)
    assert music_dest.read_bytes().startswith(b"RIFF")
    assert [path.name for path in tmp_path.iterdir()] == ["music.wav"]

    sfx_dest = tmp_path / "sfx.wav"
    sfx_dest.write_bytes(b"old-sfx")
    with monkeypatch.context() as patch:
        patch.setattr(sfx_synth_module.os, "replace", fail_replace)
        with pytest.raises(OSError, match="replace failed"):
            synthesize_sfx("pop", sfx_dest, seed=42)
    assert sfx_dest.read_bytes() == b"old-sfx"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["music.wav", "sfx.wav"]

    synthesize_sfx("pop", sfx_dest, seed=42)
    assert sfx_dest.read_bytes().startswith(b"RIFF")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["music.wav", "sfx.wav"]
