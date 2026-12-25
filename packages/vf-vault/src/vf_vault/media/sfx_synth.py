"""Sintetizador procedural offline de SFX (NumPy + wave, custo 0)."""

from __future__ import annotations

import os
import wave
from pathlib import Path
from uuid import uuid4

import numpy as np
from pydantic import BaseModel

_PEAK_LINEAR = float(10 ** (-1.5 / 20.0))


class SfxPresetSpec(BaseModel):
    """Especificação de um preset de efeito sonoro sintetizado."""

    preset: str
    title: str
    description: str
    tags: list[str]
    duration_sec: float


SFX_PRESETS: tuple[SfxPresetSpec, ...] = (
    SfxPresetSpec(
        preset="pop",
        title="Pop de aparição",
        description="Aparição de tweet/card com estalo suave.",
        tags=["sfx:pop", "tipo:sfx", "uso:overlay"],
        duration_sec=0.35,
    ),
    SfxPresetSpec(
        preset="whoosh",
        title="Whoosh de transição",
        description="Movimento de site 3D / transição de cena.",
        tags=["sfx:whoosh", "tipo:sfx", "uso:transition"],
        duration_sec=0.7,
    ),
    SfxPresetSpec(
        preset="click",
        title="Clique de interface",
        description="Clique seco de interface/citação.",
        tags=["sfx:click", "tipo:sfx", "uso:ui"],
        duration_sec=0.18,
    ),
    SfxPresetSpec(
        preset="riser",
        title="Riser de tensão",
        description="Subida de tensão curta.",
        tags=["sfx:riser", "tipo:sfx", "uso:transition"],
        duration_sec=1.2,
    ),
    SfxPresetSpec(
        preset="impact",
        title="Impacto grave",
        description="Batida grave para manchete (accent).",
        tags=["sfx:impact", "tipo:sfx", "uso:accent"],
        duration_sec=0.8,
    ),
    SfxPresetSpec(
        preset="glitch",
        title="Glitch digital",
        description="Corte digital tech com falhas.",
        tags=["sfx:glitch", "tipo:sfx", "uso:accent"],
        duration_sec=0.45,
    ),
    SfxPresetSpec(
        preset="typing",
        title="Teclado rápido",
        description="Rajada curta de teclas.",
        tags=["sfx:typing", "tipo:sfx", "uso:ui"],
        duration_sec=1.0,
    ),
    SfxPresetSpec(
        preset="notification",
        title="Notificação dupla",
        description="Sino duplo suave de alerta.",
        tags=["sfx:notification", "tipo:sfx", "uso:overlay"],
        duration_sec=0.9,
    ),
)


def _preset_spec(preset: str) -> SfxPresetSpec:
    for spec in SFX_PRESETS:
        if spec.preset == preset:
            return spec
    names = ", ".join(spec.preset for spec in SFX_PRESETS)
    raise ValueError(f"preset SFX desconhecido: {preset!r}; opções: {names}")


def _moving_average(signal: np.ndarray, window: int) -> np.ndarray:
    if window <= 1 or signal.size == 0:
        return signal
    kernel = np.ones(int(window), dtype=np.float64) / float(window)
    return np.convolve(signal, kernel, mode="same")


def _synthesize_signal(spec: SfxPresetSpec, sample_rate: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(int(seed))
    frames = max(1, int(round(float(spec.duration_sec) * int(sample_rate))))
    t = np.arange(frames, dtype=np.float64) / float(sample_rate)
    duration = float(spec.duration_sec)
    progress = np.clip(t / duration, 0.0, 1.0) if duration > 0 else np.zeros_like(t)

    if spec.preset == "pop":
        phase = 2.0 * np.pi * (300.0 * t + 300.0 * (t * t) / max(duration, 0.01))
        signal = np.sin(phase) * np.exp(-t * 9.0)
    elif spec.preset == "whoosh":
        noise = rng.standard_normal(frames)
        signal = _moving_average(noise, 48) * np.sin(np.pi * progress) ** 2
    elif spec.preset == "click":
        noise = rng.standard_normal(frames)
        signal = noise * np.exp(-t * 70.0) + np.sin(2.0 * np.pi * 1500.0 * t) * np.exp(
            -t * 55.0
        )
    elif spec.preset == "riser":
        freq = 200.0 * (10.0**progress)
        phase = 2.0 * np.pi * np.cumsum(freq) / float(sample_rate)
        signal = np.sin(phase) * (progress**1.5)
    elif spec.preset == "impact":
        freq = 120.0 * np.exp(-t * 3.0) + 40.0
        phase = 2.0 * np.pi * np.cumsum(freq) / float(sample_rate)
        noise = _moving_average(rng.standard_normal(frames), 64)
        signal = np.sin(phase) * np.exp(-t * 4.0) + noise * np.exp(-t * 9.0)
    elif spec.preset == "glitch":
        segment = max(1, int(sample_rate * 0.04))
        freqs = rng.choice(
            np.array([220.0, 440.0, 880.0, 1320.0]), size=int(np.ceil(frames / segment))
        )
        gates = np.where(rng.random(size=freqs.shape[0]) > 0.25, 1.0, 0.0)
        signal = np.zeros(frames, dtype=np.float64)
        for index, base in enumerate(range(0, frames, segment)):
            end = min(frames, base + segment)
            local_t = np.arange(end - base, dtype=np.float64) / float(sample_rate)
            square = np.sign(np.sin(2.0 * np.pi * float(freqs[index]) * local_t))
            signal[base:end] = square * float(gates[index])
        signal *= np.exp(-t * 1.5)
    elif spec.preset == "typing":
        noise = rng.standard_normal(frames)
        pulse_phase = (t * 11.0) % 1.0
        gate = (pulse_phase < 0.35).astype(np.float64)
        signal = _moving_average(noise, 6) * gate * np.exp(-t * 0.8)
    elif spec.preset == "notification":
        signal = np.zeros(frames, dtype=np.float64)
        half = frames // 2
        first_t = t[:half]
        second_t = t[half:]
        signal[:half] = np.sin(2.0 * np.pi * 880.0 * first_t) * np.exp(-first_t * 5.0)
        signal[half:] = np.sin(2.0 * np.pi * 1318.0 * second_t) * np.exp(
            -second_t * 5.0
        )
    else:  # pragma: no cover - protegido por _preset_spec
        raise ValueError(f"preset não implementado: {spec.preset!r}")
    return np.asarray(signal, dtype=np.float64)


def synthesize_sfx(
    preset: str,
    output_wav: Path,
    sample_rate: int = 48000,
    seed: int = 42,
) -> Path:
    """Gera um WAV estéreo int16 de um preset (pico normalizado a -1.5 dBFS)."""
    if int(sample_rate) <= 0:
        raise ValueError("sample_rate deve ser > 0")
    spec = _preset_spec(str(preset))
    destination = Path(output_wav)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_name(
        f".{destination.stem}.{uuid4().hex}.tmp{destination.suffix}"
    )
    try:
        mono = _synthesize_signal(spec, int(sample_rate), int(seed))
        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
        if peak > 0:
            mono = mono * (_PEAK_LINEAR / peak)
        scaled = np.clip(mono * 32767.0, -32768, 32767)
        stereo = np.column_stack([scaled, scaled]).astype(np.int16)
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
    "SFX_PRESETS",
    "SfxPresetSpec",
    "synthesize_sfx",
]
