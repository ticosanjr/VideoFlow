from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from vf_cut import asr, media


class _FakeInfo:
    language = "en"
    language_probability = 0.95
    duration = 1.0


class _FakeWord:
    word = " hello"
    start = 0.0
    end = 0.5
    probability = 0.9


class _FakeSegment:
    start = 0.0
    end = 1.0
    text = " hello"
    words = [_FakeWord()]


class _FakeModel:
    def __init__(self) -> None:
        self.audio: object = None

    def transcribe(self, audio: object, **kwargs: object):
        self.audio = audio
        return iter([_FakeSegment()]), _FakeInfo()


def test_analysis_cache_reuses_wav_and_rms(
    make_mp4,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = make_mp4(seconds=1.0, audio="sine")
    work = tmp_path / "work"

    first = media.ensure_analysis_assets(video, work)
    assert first.cached is False
    assert (work / "analysis_16k.wav").is_file()
    assert (work / "rms_10ms.npy").is_file()
    assert (work / "media.json").is_file()
    assert (work / "analysis.json").is_file()
    assert (work / "analysis_cache.json").is_file()

    analysis = json.loads((work / "analysis.json").read_text(encoding="utf-8"))
    assert analysis["source_path"] == str(video.resolve())
    assert analysis["source_size"] == video.stat().st_size
    assert analysis["source_mtime_ns"] == video.stat().st_mtime_ns
    rms = np.load(work / "rms_10ms.npy")
    assert rms.ndim == 1 and rms.size > 0

    wav_mtime = (work / "analysis_16k.wav").stat().st_mtime_ns
    rms_mtime = (work / "rms_10ms.npy").stat().st_mtime_ns

    def fail_if_ffmpeg(*args: object, **kwargs: object) -> None:
        raise AssertionError("FFmpeg must not run on a cache hit")

    monkeypatch.setattr(media, "_run", fail_if_ffmpeg)
    second = media.ensure_analysis_assets(video, work)

    assert second.cached is True
    assert (work / "analysis_16k.wav").stat().st_mtime_ns == wav_mtime
    assert (work / "rms_10ms.npy").stat().st_mtime_ns == rms_mtime


def test_load_wav_float32_without_importing_av(
    make_mp4,
    tmp_path: Path,
) -> None:
    video = make_mp4(seconds=1.0, audio="sine")
    wav = media.extract_analysis_wav(video, tmp_path / "analysis_16k.wav")
    audio = media.load_wav_16k_float32(wav)

    assert audio.dtype == np.float32
    assert audio.ndim == 1
    assert 15000 <= audio.size <= 17000
    assert -1.0 <= float(audio.min()) <= float(audio.max()) <= 1.0

    code = (
        "import sys; "
        "from vf_cut.media import load_wav_16k_float32; "
        f"load_wav_16k_float32({str(wav)!r}); "
        "print('av' in sys.modules)"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
    )
    assert completed.stdout.strip() == "False"


def test_ffmpeg_timeout_is_dynamic_and_env_overridable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_CUT_FFMPEG_TIMEOUT", raising=False)
    assert media._ffmpeg_timeout(100.0) == 600
    assert media._ffmpeg_timeout(1000.0) == 1500

    monkeypatch.setenv("VF_CUT_FFMPEG_TIMEOUT", "42")
    assert media._ffmpeg_timeout(1000.0) == 42

    monkeypatch.setenv("VF_CUT_FFMPEG_TIMEOUT", "invalid")
    assert media._ffmpeg_timeout(1000.0) == 1500


def test_windows_cuda_registration_is_noop_on_linux() -> None:
    if sys.platform != "win32":
        assert media.register_windows_cuda_dlls() == []


def test_detect_cuda_registers_dlls_before_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(
        asr,
        "register_windows_cuda_dlls",
        lambda: calls.append(1) or [],
    )
    asr.detect_cuda_available()
    assert calls == [1]
