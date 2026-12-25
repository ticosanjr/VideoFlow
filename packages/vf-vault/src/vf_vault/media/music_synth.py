"""Sintetizador procedural offline de beds musicais loopáveis (NumPy + wave)."""

from __future__ import annotations

import math
import os
import wave
from pathlib import Path
from uuid import uuid4

import numpy as np
from pydantic import BaseModel

_PEAK_LINEAR = float(10 ** (-2.0 / 20.0))

_CHORDS: dict[str, tuple[float, ...]] = {
    "Am": (110.0, 130.81, 164.81, 220.0),
    "C": (130.81, 164.81, 196.0, 261.63),
    "Dm": (146.83, 174.61, 220.0, 293.66),
    "G": (98.0, 123.47, 146.83, 196.0),
}


class MusicPresetSpec(BaseModel):
    """Especificação de um bed musical sintetizado."""

    preset: str
    title: str
    description: str
    tags: list[str]
    duration_sec: float
    bpm: float
    musical_key: str


MUSIC_PRESETS: tuple[MusicPresetSpec, ...] = (
    MusicPresetSpec(
        preset="tech-pulse",
        title="Tech Pulse",
        description="Pulso tech minimalista para fundos de tecnologia.",
        tags=["music:tech", "mood:focused", "tipo:music", "uso:bgm"],
        duration_sec=16.0,
        bpm=112.0,
        musical_key="Am",
    ),
    MusicPresetSpec(
        preset="calm-ambient",
        title="Calm Ambient",
        description="Pad ambiente calmo para fundos contemplativos.",
        tags=["music:ambient", "mood:calm", "tipo:music", "uso:bgm"],
        duration_sec=16.0,
        bpm=80.0,
        musical_key="C",
    ),
    MusicPresetSpec(
        preset="dark-tension",
        title="Dark Tension",
        description="Drone escuro de tensão para cenas dramáticas.",
        tags=["music:cinematic", "mood:tense", "tipo:music", "uso:bgm"],
        duration_sec=16.0,
        bpm=95.0,
        musical_key="Dm",
    ),
    MusicPresetSpec(
        preset="upbeat-minimal",
        title="Upbeat Minimal",
        description="Bed upbeat minimalista para aberturas e transições.",
        tags=["music:lofi", "mood:upbeat", "tipo:music", "uso:bgm"],
        duration_sec=16.0,
        bpm=120.0,
        musical_key="G",
    ),
)


def _preset_spec(preset: str) -> MusicPresetSpec:
    for spec in MUSIC_PRESETS:
        if spec.preset == preset:
            return spec
    names = ", ".join(spec.preset for spec in MUSIC_PRESETS)
    raise ValueError(f"preset de música desconhecido: {preset!r}; opções: {names}")


def _kick(t: np.ndarray, beat_sec: float) -> np.ndarray:
    tb = np.mod(t, beat_sec)
    phase = 2.0 * np.pi * (120.0 * (1.0 - np.exp(-8.0 * tb)) / 8.0 + 45.0 * tb)
    result: np.ndarray = np.asarray(
        np.sin(phase) * np.exp(-tb * 10.0), dtype=np.float64
    )
    return result


def _pluck(
    freqs: np.ndarray, t: np.ndarray, step_sec: float, decay: float
) -> np.ndarray:
    local_t = np.mod(t, step_sec)
    result: np.ndarray = np.asarray(
        np.sin(2.0 * np.pi * freqs * local_t) * np.exp(-local_t * decay),
        dtype=np.float64,
    )
    return result


def _pad(chord: tuple[float, ...], t: np.ndarray) -> np.ndarray:
    signal = np.zeros_like(t)
    for index, freq in enumerate(chord):
        tremolo = 1.0 + 0.25 * np.sin(2.0 * np.pi * 0.1 * t + float(index))
        signal += np.sin(2.0 * np.pi * freq * t) * tremolo
    return signal / max(1, len(chord))


def _hats(rng: np.random.Generator, t: np.ndarray, beat_sec: float) -> np.ndarray:
    eighth = beat_sec / 2.0
    local_t = np.mod(t, eighth)
    gate = (local_t < eighth * 0.35).astype(np.float64)
    result: np.ndarray = np.asarray(
        rng.standard_normal(t.shape[0]) * gate * np.exp(-local_t * 30.0),
        dtype=np.float64,
    )
    return result


def _synthesize_mono(
    spec: MusicPresetSpec, duration_sec: float, sample_rate: int, seed: int
) -> np.ndarray:
    rng = np.random.default_rng(int(seed))
    frames = max(1, int(round(float(duration_sec) * int(sample_rate))))
    t = np.arange(frames, dtype=np.float64) / float(sample_rate)
    beat_sec = 60.0 / float(spec.bpm)
    chord = _CHORDS[spec.musical_key]
    eighth = beat_sec / 2.0
    step_index = np.floor(t / eighth).astype(int)

    if spec.preset == "tech-pulse":
        pattern = np.array([1.0, 1.0, 1.5, 1.0])
        bass_freqs = chord[0] * pattern[np.mod(step_index, 4)]
        bass = _pluck(bass_freqs, t, eighth, 6.0)
        signal = 0.9 * _kick(t, beat_sec) + 0.55 * bass + 0.25 * _hats(rng, t, beat_sec)
    elif spec.preset == "calm-ambient":
        signal = 0.85 * _pad(chord, t)
        arp_freqs = np.array(chord, dtype=np.float64)[
            np.mod(step_index // 4, len(chord))
        ]
        signal += 0.3 * _pluck(arp_freqs, t, beat_sec * 2.0, 1.5)
    elif spec.preset == "dark-tension":
        drone = _pad((chord[0], chord[0] * 1.5), t)
        tension_freqs = chord[0] * np.where(np.mod(step_index, 2) == 0, 1.0, 2 ** (1 / 12))
        bass = _pluck(tension_freqs, t, eighth, 5.0)
        pulse = 0.75 + 0.25 * np.sin(2.0 * np.pi * t / beat_sec)
        signal = 0.7 * drone * pulse + 0.6 * bass
    elif spec.preset == "upbeat-minimal":
        melody_pattern = np.array([0, 2, 1, 3])
        melody_freqs = np.array(chord, dtype=np.float64)[
            melody_pattern[np.mod(step_index, 4)]
        ]
        melody = _pluck(melody_freqs, t, eighth, 7.0)
        bass_freqs = chord[0] * np.where(np.mod(step_index, 2) == 0, 1.0, 1.5)
        bass = _pluck(bass_freqs, t, eighth, 6.0)
        signal = (
            0.7 * _kick(t, beat_sec)
            + 0.55 * melody
            + 0.4 * bass
            + 0.18 * _hats(rng, t, beat_sec)
        )
    else:  # pragma: no cover - protegido por _preset_spec
        raise ValueError(f"preset não implementado: {spec.preset!r}")
    return np.asarray(signal, dtype=np.float64)


def synthesize_music(
    preset: str,
    output_wav: Path,
    duration_sec: float | None = None,
    sample_rate: int = 48000,
    seed: int = 42,
) -> Path:
    """Gera um WAV estéreo int16 de um bed musical (pico a -2.0 dBFS)."""
    if int(sample_rate) <= 0:
        raise ValueError("sample_rate deve ser > 0")
    spec = _preset_spec(str(preset))
    duration = float(spec.duration_sec if duration_sec is None else duration_sec)
    if not math.isfinite(duration) or duration <= 0.0:
        raise ValueError("duration_sec deve ser finito e > 0")
    destination = Path(output_wav)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_name(
        f".{destination.stem}.{uuid4().hex}.tmp{destination.suffix}"
    )
    try:
        mono = _synthesize_mono(spec, duration, int(sample_rate), int(seed))

        # Fade de 50ms nas bordas para loop limpo.
        fade_frames = min(int(0.05 * int(sample_rate)), mono.size // 2)
        if fade_frames > 0:
            ramp = np.linspace(0.0, 1.0, fade_frames)
            mono[:fade_frames] *= ramp
            mono[-fade_frames:] *= ramp[::-1]

        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
        if peak > 0:
            mono = mono * (_PEAK_LINEAR / peak)

        if spec.preset in ("calm-ambient", "dark-tension"):
            delay = int(0.008 * int(sample_rate))
            right = np.roll(mono, delay)
        else:
            right = mono
        scaled_left = np.clip(mono * 32767.0, -32768, 32767)
        scaled_right = np.clip(right * 32767.0, -32768, 32767)
        stereo = np.column_stack([scaled_left, scaled_right]).astype(np.int16)
        with wave.open(str(tmp_path), "wb") as wav_file:
            wav_file.setnchannels(2)
            wav_file.setsampwidth(2)
            wav_file.setframerate(int(sample_rate))
            wav_file.writeframes(stereo.tobytes())
        os.replace(tmp_path, destination)
    finally:
        tmp_path.unlink(missing_ok=True)
    return destination


__all__ = [
    "MUSIC_PRESETS",
    "MusicPresetSpec",
    "synthesize_music",
]
