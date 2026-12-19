from __future__ import annotations

import math
import wave
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pytest

from vf_decup import models


@pytest.fixture
def make_wav_16k(tmp_path: Path) -> Callable[..., Path]:
    """Write a deterministic mono 16 kHz PCM16 WAV file."""

    def _make(
        path: str | Path | None = None,
        *,
        seconds: float = 1.0,
        samples: Sequence[float] | np.ndarray | None = None,
        sample_rate: int = models.ANALYSIS_SAMPLE_RATE,
        tone_hz: float | None = 440.0,
        amplitude: float = 0.25,
    ) -> Path:
        target = Path(path) if path is not None else tmp_path / "audio_16k.wav"
        target.parent.mkdir(parents=True, exist_ok=True)
        if samples is None:
            count = max(1, int(round(seconds * sample_rate)))
            if tone_hz is None:
                data = np.zeros(count, dtype=np.float64)
            else:
                timestamps = np.arange(count, dtype=np.float64) / sample_rate
                data = amplitude * np.sin(2.0 * math.pi * tone_hz * timestamps)
        else:
            data = np.asarray(samples, dtype=np.float64)
        pcm = np.clip(np.round(data * 32767.0), -32768, 32767).astype("<i2")
        with wave.open(str(target), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            handle.writeframes(pcm.tobytes())
        return target

    return _make


@pytest.fixture
def synthetic_media(tmp_path: Path) -> models.MediaInfo:
    """Build a deterministic synthetic MediaInfo backed by a dummy file."""
    source = tmp_path / "synthetic_source.mp4"
    source.write_bytes(b"vf_decup synthetic media fixture")
    return models.MediaInfo(
        path=str(source),
        duration_sec=300 * 1001 / 30000,
        width=1920,
        height=1080,
        fps_num=30000,
        fps_den=1001,
        sample_rate=models.SAMPLE_RATE,
        channels=2,
        total_frames=300,
        has_audio=True,
        bit_rate=2_000_000,
        audio_duration_samples=models.seconds_to_samples(300 * 1001 / 30000),
    )


@pytest.fixture
def make_word_graph() -> Callable[..., models.WordGraph]:
    """Build a WordGraph from explicit WordNodes and AtomicClips."""

    def _make(
        words: Sequence[models.WordNode] = (),
        *,
        clips: Sequence[models.AtomicClip] = (),
        duration_samples: int = models.SAMPLE_RATE,
        noise_floor_db: float = -60.0,
        hf_noise_floor_db: float = -70.0,
    ) -> models.WordGraph:
        return models.WordGraph(
            duration_samples=duration_samples,
            noise_floor_db=noise_floor_db,
            hf_noise_floor_db=hf_noise_floor_db,
            words=list(words),
            clips=list(clips),
        )

    return _make
