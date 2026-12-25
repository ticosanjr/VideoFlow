"""Gera fixtures determinísticas do Teste Completo Dual do VideoFlow Studio.

Produz mídia sintética via FFmpeg (A-roll com fala flite, B-roll auxiliar,
foto, screenshot de site e Short vertical), semeia o Vault local com packs
procedurais + ativos aprovados, escreve ``golden_reference.json`` e um
``showcase_edit_plan_seed.json`` validado fail-closed contra a ``RecipeSpec``
e o ``VaultEnumCatalog``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import tempfile
import uuid
import wave
from array import array
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from vf_core import (
    DYNAMIC_BROLL_PIPELINE_MOTION,
    DynamicVisualBlock,
    EditPlan,
    GoldenReferenceSpec,
    RecipeSpec,
    VaultEnumCatalog,
    load_recipe_spec,
    normalize_words,
    plan_dynamic_visual_blocks,
    validate_dynamic_visual_blocks,
    validate_edit_plan,
)

ROOT = Path(__file__).resolve().parent.parent
RECIPE_SLUG = "teste_completo"
SAMPLE_RATE = 48000
FIXTURE_VERSION = 6
BROLL_WIDTH = 1920
BROLL_HEIGHT = 1080
SHOWCASE_CAPTION_STYLE_ROTATION: tuple[str, ...] = (
    "opus_punch",
    "editorial_gold",
    "cinema_pill",
    "cyber_neon",
    "mono_terminal",
)
SHOWCASE_CAPTION_SIZE_ROTATION: tuple[str, ...] = (
    "grande",
    "media",
    "pequena",
)
SHOWCASE_REQUIRED_CAMERA_FX: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "drop_in",
    "drop_out",
    "pan_left",
    "pan_right",
)
PHRASES: tuple[str, ...] = (
    "Ola pessoal bem vindos ao VideoFlow Studio.",
    "Tudo bem com voce?",
    "No final vamos comparar os resultados.",
    "Todos os efeitos foram aplicados no VideoFlow Studio.",
)

BROLL_VIDEO_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "vault_clip",
        "filename": "vault_clip.mp4",
        "fps": 30,
        "duration_sec": 5.0,
        "title": "Vault Showcase Clip 1",
        "label": "B-ROLL 1 · TECH",
        "subtitle": "1920x1080 · 30fps",
        "background": "#0f172a",
        "accent": "#38bdf8",
        "shape": "circles",
        "tone_hz": 330.0,
    },
    {
        "key": "vault_clip_2",
        "filename": "vault_clip_2.mp4",
        "fps": 60,
        "duration_sec": 5.0,
        "title": "Vault Showcase Clip 2",
        "label": "B-ROLL 2 · 60FPS",
        "subtitle": "Mixed FPS stress",
        "background": "#1e1b4b",
        "accent": "#f472b6",
        "shape": "bars",
        "tone_hz": 440.0,
    },
    {
        "key": "vault_clip_3",
        "filename": "vault_clip_3.mp4",
        "fps": 30,
        "duration_sec": 5.0,
        "title": "Vault Showcase Clip 3",
        "label": "B-ROLL 3 · STUDIO",
        "subtitle": "Fechamento editorial",
        "background": "#052e16",
        "accent": "#4ade80",
        "shape": "grid",
        "tone_hz": 520.0,
    },
    {
        "key": "vault_clip_4",
        "filename": "vault_clip_4.mp4",
        "fps": 60,
        "duration_sec": 5.0,
        "title": "Vault Showcase Clip 4",
        "label": "B-ROLL 4 · DADOS",
        "subtitle": "Cobertura extra de Shorts",
        "background": "#3b0764",
        "accent": "#c084fc",
        "shape": "bars",
        "tone_hz": 610.0,
    },
    {
        "key": "vault_clip_5",
        "filename": "vault_clip_5.mp4",
        "fps": 30,
        "duration_sec": 5.0,
        "title": "Vault Showcase Clip 5",
        "label": "B-ROLL 5 · CENA",
        "subtitle": "Rotação de mídia inferior",
        "background": "#422006",
        "accent": "#fbbf24",
        "shape": "circles",
        "tone_hz": 700.0,
    },
    {
        "key": "vault_clip_6",
        "filename": "vault_clip_6.mp4",
        "fps": 30,
        "duration_sec": 5.0,
        "title": "Vault Showcase Clip 6",
        "label": "B-ROLL 6 · FINAL",
        "subtitle": "Encerramento sem loop",
        "background": "#172554",
        "accent": "#60a5fa",
        "shape": "grid",
        "tone_hz": 790.0,
    },
)

BROLL_PHOTO_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "broll_photo",
        "filename": "broll_photo.png",
        "title": "Vault Showcase Photo 1",
        "label": "FOTO 1 · KEN BURNS",
        "subtitle": "1920x1080 nativo",
        "background": "#2b1d0e",
        "accent": "#fbbf24",
        "shape": "circles",
    },
    {
        "key": "broll_photo_2",
        "filename": "broll_photo_2.png",
        "title": "Vault Showcase Photo 2",
        "label": "FOTO 2 · PANORAMA",
        "subtitle": "1920x1080 nativo",
        "background": "#172554",
        "accent": "#60a5fa",
        "shape": "bars",
    },
    {
        "key": "broll_photo_3",
        "filename": "broll_photo_3.png",
        "title": "Vault Showcase Photo 3",
        "label": "FOTO 3 · PIP NARRADOR",
        "subtitle": "1920x1080 nativo",
        "background": "#4a044e",
        "accent": "#e879f9",
        "shape": "grid",
    },
)

SFX_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "sfx_whoosh",
        "filename": "sfx_whoosh.wav",
        "title": "Showcase SFX Whoosh",
        "tag": "sfx:whoosh",
        "category": "whoosh",
        "duration_sec": 0.8,
        "peak_offset_sec": 0.4,
        "base_hz": 880.0,
        "noise_mix": 0.55,
        "envelope_power": 1.4,
        "sweep_low": 0.6,
        "sweep_high": 1.4,
    },
    {
        "key": "sfx_whoosh_2",
        "filename": "sfx_whoosh_2.wav",
        "title": "Showcase SFX Whoosh 2",
        "tag": "sfx:whoosh",
        "category": "whoosh",
        "duration_sec": 0.65,
        "peak_offset_sec": 0.32,
        "base_hz": 990.0,
        "noise_mix": 0.42,
        "envelope_power": 1.8,
        "sweep_low": 0.7,
        "sweep_high": 1.6,
    },
    {
        "key": "sfx_whoosh_3",
        "filename": "sfx_whoosh_3.wav",
        "title": "Showcase SFX Whoosh 3",
        "tag": "sfx:whoosh",
        "category": "whoosh",
        "duration_sec": 0.55,
        "peak_offset_sec": 0.24,
        "base_hz": 640.0,
        "noise_mix": 0.68,
        "envelope_power": 1.1,
        "sweep_low": 0.45,
        "sweep_high": 1.15,
    },
    {
        "key": "sfx_whoosh_4",
        "filename": "sfx_whoosh_4.wav",
        "title": "Showcase SFX Whoosh 4",
        "tag": "sfx:whoosh",
        "category": "whoosh",
        "duration_sec": 0.95,
        "peak_offset_sec": 0.5,
        "base_hz": 1180.0,
        "noise_mix": 0.32,
        "envelope_power": 2.0,
        "sweep_low": 0.8,
        "sweep_high": 1.9,
    },
    {
        "key": "sfx_whoosh_5",
        "filename": "sfx_whoosh_5.wav",
        "title": "Showcase SFX Whoosh 5",
        "tag": "sfx:whoosh",
        "category": "whoosh",
        "duration_sec": 0.72,
        "peak_offset_sec": 0.22,
        "base_hz": 760.0,
        "noise_mix": 0.78,
        "envelope_power": 0.9,
        "sweep_low": 0.5,
        "sweep_high": 1.05,
    },
    {
        "key": "sfx_whoosh_6",
        "filename": "sfx_whoosh_6.wav",
        "title": "Showcase SFX Whoosh 6",
        "tag": "sfx:whoosh",
        "category": "whoosh",
        "duration_sec": 0.86,
        "peak_offset_sec": 0.52,
        "base_hz": 1320.0,
        "noise_mix": 0.48,
        "envelope_power": 1.65,
        "sweep_low": 0.72,
        "sweep_high": 1.5,
    },
    {
        "key": "sfx_pop",
        "filename": "sfx_pop.wav",
        "title": "Showcase SFX Pop",
        "tag": "sfx:pop",
        "category": "pop",
        "duration_sec": 0.36,
        "peak_offset_sec": 0.04,
        "base_hz": 620.0,
        "decay": 7.5,
        "noise_mix": 0.0,
        "pitch_drop": 0.08,
    },
    {
        "key": "sfx_pop_2",
        "filename": "sfx_pop_2.wav",
        "title": "Showcase SFX Pop 2",
        "tag": "sfx:pop",
        "category": "pop",
        "duration_sec": 0.28,
        "peak_offset_sec": 0.03,
        "base_hz": 740.0,
        "decay": 9.5,
        "noise_mix": 0.04,
        "pitch_drop": 0.12,
    },
    {
        "key": "sfx_pop_3",
        "filename": "sfx_pop_3.wav",
        "title": "Showcase SFX Pop 3",
        "tag": "sfx:pop",
        "category": "pop",
        "duration_sec": 0.42,
        "peak_offset_sec": 0.05,
        "base_hz": 510.0,
        "decay": 6.2,
        "noise_mix": 0.02,
        "pitch_drop": 0.04,
    },
    {
        "key": "sfx_pop_4",
        "filename": "sfx_pop_4.wav",
        "title": "Showcase SFX Pop 4",
        "tag": "sfx:pop",
        "category": "pop",
        "duration_sec": 0.24,
        "peak_offset_sec": 0.025,
        "base_hz": 860.0,
        "decay": 11.0,
        "noise_mix": 0.08,
        "pitch_drop": 0.16,
    },
    {
        "key": "sfx_pop_5",
        "filename": "sfx_pop_5.wav",
        "title": "Showcase SFX Pop 5",
        "tag": "sfx:pop",
        "category": "pop",
        "duration_sec": 0.33,
        "peak_offset_sec": 0.04,
        "base_hz": 430.0,
        "decay": 8.2,
        "noise_mix": 0.05,
        "pitch_drop": 0.06,
    },
    {
        "key": "sfx_pop_6",
        "filename": "sfx_pop_6.wav",
        "title": "Showcase SFX Pop 6",
        "tag": "sfx:pop",
        "category": "pop",
        "duration_sec": 0.38,
        "peak_offset_sec": 0.035,
        "base_hz": 690.0,
        "decay": 9.0,
        "noise_mix": 0.10,
        "pitch_drop": 0.10,
    },
    {
        "key": "sfx_click",
        "filename": "sfx_click.wav",
        "title": "Showcase SFX Click",
        "tag": "sfx:click",
        "category": "click",
        "duration_sec": 0.22,
        "peak_offset_sec": 0.01,
        "base_hz": 1400.0,
        "decay": 16.0,
        "noise_mix": 0.0,
    },
    {
        "key": "sfx_click_2",
        "filename": "sfx_click_2.wav",
        "title": "Showcase SFX Click 2",
        "tag": "sfx:click",
        "category": "click",
        "duration_sec": 0.18,
        "peak_offset_sec": 0.01,
        "base_hz": 1750.0,
        "decay": 19.0,
        "noise_mix": 0.05,
    },
    {
        "key": "sfx_click_3",
        "filename": "sfx_click_3.wav",
        "title": "Showcase SFX Click 3",
        "tag": "sfx:click",
        "category": "click",
        "duration_sec": 0.13,
        "peak_offset_sec": 0.008,
        "base_hz": 2250.0,
        "decay": 24.0,
        "noise_mix": 0.12,
    },
    {
        "key": "sfx_click_4",
        "filename": "sfx_click_4.wav",
        "title": "Showcase SFX Click 4",
        "tag": "sfx:click",
        "category": "click",
        "duration_sec": 0.24,
        "peak_offset_sec": 0.012,
        "base_hz": 1180.0,
        "decay": 13.0,
        "noise_mix": 0.02,
    },
    {
        "key": "sfx_impact",
        "filename": "sfx_impact.wav",
        "title": "Showcase SFX Impact",
        "tag": "sfx:impact",
        "category": "hit",
        "duration_sec": 0.7,
        "peak_offset_sec": 0.05,
        "base_hz": 110.0,
        "decay": 4.2,
        "noise_mix": 0.22,
    },
    {
        "key": "sfx_hit_2",
        "filename": "sfx_hit_2.wav",
        "title": "Showcase SFX Hit 2",
        "tag": "sfx:impact",
        "category": "hit",
        "duration_sec": 0.55,
        "peak_offset_sec": 0.04,
        "base_hz": 132.0,
        "decay": 5.0,
        "noise_mix": 0.30,
    },
    {
        "key": "sfx_hit_3",
        "filename": "sfx_hit_3.wav",
        "title": "Showcase SFX Hit 3",
        "tag": "sfx:impact",
        "category": "hit",
        "duration_sec": 0.85,
        "peak_offset_sec": 0.06,
        "base_hz": 86.0,
        "decay": 3.6,
        "noise_mix": 0.16,
    },
    {
        "key": "sfx_hit_4",
        "filename": "sfx_hit_4.wav",
        "title": "Showcase SFX Hit 4",
        "tag": "sfx:impact",
        "category": "hit",
        "duration_sec": 0.48,
        "peak_offset_sec": 0.035,
        "base_hz": 164.0,
        "decay": 5.8,
        "noise_mix": 0.36,
    },
    {
        "key": "sfx_click_5",
        "filename": "sfx_click_5.wav",
        "title": "Showcase SFX Click 5",
        "tag": "sfx:click",
        "category": "click",
        "duration_sec": 0.16,
        "peak_offset_sec": 0.009,
        "base_hz": 2600.0,
        "decay": 27.0,
        "noise_mix": 0.16,
    },
    {
        "key": "sfx_click_6",
        "filename": "sfx_click_6.wav",
        "title": "Showcase SFX Click 6",
        "tag": "sfx:click",
        "category": "click",
        "duration_sec": 0.20,
        "peak_offset_sec": 0.010,
        "base_hz": 1600.0,
        "decay": 17.0,
        "noise_mix": 0.08,
    },
)

MUSIC_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "music_tech",
        "filename": "music_01.wav",
        "title": "Showcase Music Tech",
        "tag": "music:tech",
        "duration_sec": 60.0,
        "bpm": 120.0,
        "musical_key": "C",
        "chords": ((261.63, 329.63, 392.0), (293.66, 369.99, 440.0)),
    },
    {
        "key": "music_ambient",
        "filename": "music_02.wav",
        "title": "Showcase Music Ambient",
        "tag": "music:ambient",
        "duration_sec": 60.0,
        "bpm": 70.0,
        "musical_key": "Am",
        "chords": ((220.0, 261.63, 329.63), (196.0, 246.94, 293.66)),
    },
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _clean_float(value: float) -> float:
    return round(float(value), 3)


class FixtureError(RuntimeError):
    """Erro fail-closed na geração de fixtures/showcase."""


def _write_json_atomic(path: Path, payload: Any) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _run(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: float = 300.0,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        completed = subprocess.run(
            list(command),
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            check=False,
        )
    except OSError as exc:
        raise FixtureError(f"command_failed: {command[0]}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise FixtureError(f"command_timeout: {command[0]}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise FixtureError(
            f"command_failed: {' '.join(command[:4])} (exit "
            f"{completed.returncode}): {detail[-800:]}"
        )
    return completed


def _require_tool(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise FixtureError(f"tool_not_found: {name}")
    return found


def _extract_json(text: str) -> Any:
    stripped = text.strip()
    if not stripped:
        raise FixtureError("empty_json_output")
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    starts = [
        index
        for index, character in enumerate(stripped)
        if character in "[{"
    ]
    for start in starts:
        try:
            payload, _end = decoder.raw_decode(stripped[start:])
            return payload
        except json.JSONDecodeError:
            continue
    raise FixtureError(f"invalid_json_output: {stripped[:200]}")


def _write_wave(path: Path, frames: bytes) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(frames)
    return path


def _silence_frames(seconds: float) -> bytes:
    count = max(1, int(round(float(seconds) * SAMPLE_RATE)))
    return b"\x00\x00\x00\x00" * count


def _read_wave_frames(path: Path) -> bytes:
    with wave.open(str(path), "rb") as handle:
        if handle.getframerate() != SAMPLE_RATE:
            raise FixtureError(f"wave_sample_rate_mismatch: {path}")
        if handle.getnchannels() != 2 or handle.getsampwidth() != 2:
            raise FixtureError(f"wave_format_mismatch: {path}")
        return handle.readframes(handle.getnframes())


def _wave_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate() or SAMPLE_RATE)


def _generate_speech_wav(ffmpeg: str, dest: Path, work_dir: Path) -> Path:
    frames = bytearray()
    frames.extend(_silence_frames(0.25))
    for index, phrase in enumerate(PHRASES):
        segment = work_dir / f"phrase_{index:02d}.wav"
        _run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"flite=text='{phrase}':voice=slt",
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(segment),
            ]
        )
        frames.extend(_read_wave_frames(segment))
        if index < len(PHRASES) - 1:
            frames.extend(_silence_frames(1.0))
    frames.extend(_silence_frames(0.30))
    return _write_wave(dest, bytes(frames))


def _hex_rgb(value: str) -> tuple[int, int, int]:
    cleaned = str(value or "#0f172a").lstrip("#")
    if len(cleaned) != 6:
        cleaned = "0f172a"
    return tuple(int(cleaned[index : index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]


def _load_font(size: int) -> Any:
    from PIL import ImageFont

    candidates = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    )
    for candidate in candidates:
        path = Path(candidate)
        if not path.is_file():
            continue
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _create_labeled_png(
    dest: Path,
    *,
    label: str,
    subtitle: str,
    background: str,
    accent: str,
    shape: str,
    width: int = BROLL_WIDTH,
    height: int = BROLL_HEIGHT,
) -> Path:
    """Create a deterministic 1080p (or custom) still with clear on-screen labels."""
    from PIL import Image, ImageDraw

    dest.parent.mkdir(parents=True, exist_ok=True)
    bg = _hex_rgb(background)
    accent_rgb = _hex_rgb(accent)
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    scale = min(width / BROLL_WIDTH, height / BROLL_HEIGHT)
    # Subtle horizontal bands for depth.
    band = max(1, int(8 * scale))
    for index in range(0, height, band):
        factor = 0.86 + 0.14 * (index / max(1, height))
        shade = tuple(int(channel * factor) for channel in bg)
        draw.rectangle([0, index, width, index + band], fill=shade)
    if shape == "circles":
        for index, radius in enumerate((int(260 * scale), int(170 * scale), int(90 * scale))):
            cx = int(width * (0.18 + 0.15 * index))
            cy = int(height * (0.68 - 0.08 * index))
            draw.ellipse(
                [cx - radius, cy - radius, cx + radius, cy + radius],
                outline=accent_rgb,
                width=max(4, int(14 * scale)),
            )
    elif shape == "bars":
        for index in range(6):
            left = int(width * (0.08 + index * 0.14))
            top = int(height * (0.30 + (index % 2) * 0.12))
            draw.rounded_rectangle(
                [left, top, left + int(width * 0.08), height - int(70 * scale)],
                radius=int(18 * scale),
                outline=accent_rgb,
                width=max(4, int(10 * scale)),
            )
    else:
        step = int(min(width, height) * 0.12)
        for x in range(0, width, max(1, step)):
            draw.line([(x, 0), (x + int(height * 0.25), height)], fill=accent_rgb, width=2)
        for y in range(0, height, max(1, step)):
            draw.line([(0, y), (width, y)], fill=accent_rgb, width=2)
    # Header/footer panels and priority labels.
    draw.rectangle([0, 0, width, int(110 * scale)], fill=(6, 10, 22))
    draw.rectangle(
        [0, height - int(150 * scale), width, height],
        fill=(6, 10, 22),
    )
    draw.rectangle(
        [0, 0, int(18 * scale), height],
        fill=accent_rgb,
    )
    label_font = _load_font(max(28, int(112 * scale)))
    subtitle_font = _load_font(max(20, int(48 * scale)))
    header_font = _load_font(max(20, int(44 * scale)))
    draw.text(
        (int(55 * scale), int(28 * scale)),
        "VIDEOFLOW STUDIO · SHOWCASE 1080p",
        font=header_font,
        fill=accent_rgb,
    )
    draw.text(
        (int(55 * scale), int(height * 0.42)),
        label,
        font=label_font,
        fill=(248, 250, 252),
    )
    draw.text(
        (int(55 * scale), height - int(100 * scale)),
        subtitle,
        font=subtitle_font,
        fill=accent_rgb,
    )
    image.save(dest, format="PNG")
    return dest


def _generate_broll_video(
    ffmpeg: str,
    *,
    image_path: Path,
    dest: Path,
    fps: int,
    duration: float,
    tone_hz: float,
) -> Path:
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-loop",
            "1",
            "-framerate",
            str(int(fps)),
            "-i",
            str(image_path),
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={tone_hz:.1f}:sample_rate={SAMPLE_RATE}:duration={duration:.3f}",
            "-t",
            f"{duration:.3f}",
            "-r",
            str(int(fps)),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            str(dest),
        ]
    )
    return dest


def _write_pcm_wave(path: Path, left: array, right: array) -> Path:
    frames = array("h")
    for index in range(min(len(left), len(right))):
        frames.append(int(_clamp(int(left[index]), -32768, 32767)))
        frames.append(int(_clamp(int(right[index]), -32768, 32767)))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(frames.tobytes())
    return path


def _generate_sfx_wave(path: Path, spec: dict[str, Any], index: int) -> Path:
    duration = float(spec["duration_sec"])
    total = max(1, int(round(duration * SAMPLE_RATE)))
    category = str(spec.get("category") or "whoosh")
    base_hz = float(spec.get("base_hz") or 440.0)
    noise_mix = float(spec.get("noise_mix", 0.55 if category == "whoosh" else 0.22))
    decay = float(
        spec.get(
            "decay",
            7.5 if category == "pop" else 4.2 if category in {"impact", "hit"} else 16.0,
        )
    )
    envelope_power = float(spec.get("envelope_power") or 1.4)
    sweep_low = float(spec.get("sweep_low") or 0.6)
    sweep_high = float(spec.get("sweep_high") or 1.4)
    pitch_drop = float(spec.get("pitch_drop") or 0.0)
    tone_mix = max(0.0, 1.0 - min(1.0, max(0.0, noise_mix)))
    rng = random.Random(1000 + index * 7919)
    left = array("h")
    right = array("h")
    two_pi = 2.0 * math.pi
    for sample_index in range(total):
        t = sample_index / SAMPLE_RATE
        progress = t / max(0.001, duration)
        if category == "whoosh":
            envelope = math.sin(math.pi * progress) ** envelope_power
            noise = rng.uniform(-1.0, 1.0)
            sweep_hz = base_hz * (
                sweep_low + (sweep_high - sweep_low) * progress
            )
            sweep = math.sin(two_pi * sweep_hz * t)
            value = (
                noise_mix * noise + tone_mix * sweep
            ) * envelope * 0.72
            pan = 0.35 * math.sin(two_pi * progress)
        elif category == "pop":
            envelope = math.exp(-progress * decay)
            freq = base_hz * max(0.3, 1.0 - pitch_drop * progress)
            value = math.sin(two_pi * freq * t) * envelope * 0.85
            if noise_mix > 0.0:
                value += (
                    noise_mix
                    * rng.uniform(-1.0, 1.0)
                    * math.exp(-progress * decay * 2.2)
                    * 0.35
                )
            pan = 0.0
        elif category in {"impact", "hit"}:
            envelope = math.exp(-progress * decay)
            noise = (
                rng.uniform(-1.0, 1.0)
                * math.exp(-progress * decay * 2.8)
            )
            value = (
                tone_mix * math.sin(two_pi * base_hz * t)
                + noise_mix * noise
            ) * envelope * 0.9
            pan = 0.0
        else:
            envelope = math.exp(-progress * decay)
            noise = (
                rng.uniform(-1.0, 1.0)
                * math.exp(-progress * decay * 2.0)
            )
            value = (
                tone_mix * math.sin(two_pi * base_hz * t)
                + noise_mix * noise
            ) * envelope * 0.8
            pan = 0.0
        # Tiny fade edges guarantee clean tails.
        edge = min(1.0, t / 0.005, max(0.0, duration - t) / 0.012)
        value *= max(0.0, edge)
        amp = value * 32767.0
        left.append(int(amp * (1.0 - max(0.0, pan)) / 1.0))
        right.append(int(amp * (1.0 + min(0.0, pan)) / 1.0))
    return _write_pcm_wave(path, left, right)


def _generate_music_wave(path: Path, spec: dict[str, Any], index: int) -> Path:
    _ = index
    duration = float(spec["duration_sec"])
    total = max(1, int(round(duration * SAMPLE_RATE)))
    chords = tuple(spec.get("chords") or ((261.63, 329.63, 392.0),))
    bpm = float(spec.get("bpm") or 90.0)
    beat_sec = 60.0 / max(30.0, bpm)
    is_tech = "tech" in str(spec.get("tag") or "").lower()
    t = np.arange(total, dtype=np.float64) / float(SAMPLE_RATE)
    chord_span = max(0.5, beat_sec * 4.0)
    chord_indices = (
        (t / chord_span).astype(np.int64) % max(1, len(chords))
    )
    max_voices = max(len(chord) for chord in chords)
    value_l = np.zeros(total, dtype=np.float64)
    value_r = np.zeros(total, dtype=np.float64)
    two_pi = 2.0 * math.pi
    for voice_index in range(max_voices):
        frequencies = np.asarray(
            [
                float(chord[voice_index])
                if voice_index < len(chord)
                else 0.0
                for chord in chords
            ],
            dtype=np.float64,
        )
        freq = frequencies[chord_indices]
        voice_mask = freq > 0.0
        phase = two_pi * freq * t
        slow = 0.72 + 0.28 * np.sin(
            two_pi * (0.22 + 0.03 * voice_index) * t
        )
        value_l += np.where(
            voice_mask,
            np.sin(phase + 0.25 * voice_index) * slow,
            0.0,
        )
        value_r += np.where(
            voice_mask,
            np.sin(phase + 0.55 + 0.35 * voice_index) * slow,
            0.0,
        )
    if is_tech:
        pulse = (t % beat_sec) / beat_sec
        beat = np.exp(-pulse * 9.0)
        bass = np.sin(two_pi * 65.41 * t) * beat * 0.7
        value_l += bass
        value_r += bass
    value_l *= 0.21
    value_r *= 0.21
    edge = np.minimum(
        1.0,
        np.minimum(
            t / 0.08,
            np.maximum(0.0, duration - t) / 0.12,
        ),
    )
    edge = np.maximum(0.0, edge)
    left = np.clip(
        np.rint(value_l * edge * 32767.0),
        -32768,
        32767,
    ).astype(np.int16)
    right = np.clip(
        np.rint(value_r * edge * 32767.0),
        -32768,
        32767,
    ).astype(np.int16)
    stereo = np.empty(total * 2, dtype=np.int16)
    stereo[0::2] = left
    stereo[1::2] = right
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(stereo.tobytes())
    return path


def _media_paths(fixtures_dir: Path) -> dict[str, Any]:
    paths: dict[str, Any] = {
        "a_roll": fixtures_dir / "showcase_video.mp4",
        "b_roll_source": fixtures_dir / "b_roll_source.mp4",
        "site_screenshot": fixtures_dir / "site_screenshot.png",
        "short_vertical": fixtures_dir / "short_vertical.mp4",
        "short_transcript": fixtures_dir / "short_transcript.json",
    }
    video_paths: list[Path] = []
    for spec in BROLL_VIDEO_SPECS:
        path = fixtures_dir / str(spec["filename"])
        paths[str(spec["key"])] = path
        video_paths.append(path)
    paths["vault_clip_1"] = video_paths[0]
    paths["vault_clips"] = video_paths
    photo_paths: list[Path] = []
    for spec in BROLL_PHOTO_SPECS:
        path = fixtures_dir / str(spec["filename"])
        paths[str(spec["key"])] = path
        photo_paths.append(path)
    paths["broll_photo_1"] = photo_paths[0]
    paths["broll_photos"] = photo_paths
    sfx_paths: list[Path] = []
    for spec in SFX_SPECS:
        path = fixtures_dir / str(spec["filename"])
        paths[str(spec["key"])] = path
        sfx_paths.append(path)
    paths["sfx_files"] = sfx_paths
    music_paths: list[Path] = []
    for index, spec in enumerate(MUSIC_SPECS, start=1):
        path = fixtures_dir / str(spec["filename"])
        paths[str(spec["key"])] = path
        paths[f"music_{index:02d}"] = path
        music_paths.append(path)
    paths["music_files"] = music_paths
    return paths


def _ffmpeg_media(
    ffmpeg: str,
    *,
    fixtures_dir: Path,
    work_dir: Path,
) -> dict[str, Any]:
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    paths = _media_paths(fixtures_dir)
    speech_wav = _generate_speech_wav(
        ffmpeg,
        work_dir / "speech.wav",
        work_dir,
    )
    duration = _wave_duration(speech_wav)
    a_roll = paths["a_roll"]
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={BROLL_WIDTH}x{BROLL_HEIGHT}:rate=30:duration={duration:.3f}",
            "-i",
            str(speech_wav),
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            str(a_roll),
        ]
    )
    # Multi-source B-roll pool clip (1920x1080 native).
    b_roll_source = paths["b_roll_source"]
    pool_still = _create_labeled_png(
        work_dir / "b_roll_source.png",
        label="B-ROLL POOL · 1080p",
        subtitle="Multi-source V2 source",
        background="#111827",
        accent="#f97316",
        shape="grid",
    )
    _generate_broll_video(
        ffmpeg,
        image_path=pool_still,
        dest=b_roll_source,
        fps=30,
        duration=5.0,
        tone_hz=330.0,
    )
    # Six distinct 1920x1080 B-roll videos, mixing 30 and 60 fps.
    for spec in BROLL_VIDEO_SPECS:
        still = _create_labeled_png(
            work_dir / f"{spec['key']}.png",
            label=str(spec["label"]),
            subtitle=str(spec["subtitle"]),
            background=str(spec["background"]),
            accent=str(spec["accent"]),
            shape=str(spec["shape"]),
        )
        _generate_broll_video(
            ffmpeg,
            image_path=still,
            dest=paths[str(spec["key"])],
            fps=int(spec["fps"]),
            duration=float(spec["duration_sec"]),
            tone_hz=float(spec["tone_hz"]),
        )
    # Three distinct 1920x1080 photos.
    for spec in BROLL_PHOTO_SPECS:
        _create_labeled_png(
            paths[str(spec["key"])],
            label=str(spec["label"]),
            subtitle=str(spec["subtitle"]),
            background=str(spec["background"]),
            accent=str(spec["accent"]),
            shape=str(spec["shape"]),
        )
    # Site 3D screenshot at 1920x1080.
    _create_labeled_png(
        paths["site_screenshot"],
        label="SITE 3D · VIDEOFLOW",
        subtitle="Demonstração offline WebM VP9 Alpha",
        background="#0b1120",
        accent="#22d3ee",
        shape="bars",
    )
    # 22 distinct SFX variations (6 whoosh/pop/click + 4 hit) and 2 music beds.
    for index, spec in enumerate(SFX_SPECS):
        _generate_sfx_wave(paths[str(spec["key"])], spec, index)
    for index, spec in enumerate(MUSIC_SPECS):
        _generate_music_wave(paths[str(spec["key"])], spec, index)
    # Vertical short fixture: 8 s, 1080x1920, two visual/audio scenes.
    short_vertical = paths["short_vertical"]
    _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1080x1920:rate=30:duration=4.0",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=1080x1920:rate=30:duration=4.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=330:sample_rate=48000:duration=4.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=660:sample_rate=48000:duration=4.0",
            "-filter_complex",
            (
                "[0:v][1:v]concat=n=2:v=1:a=0[v];"
                "[2:a][3:a]concat=n=2:v=0:a=1[a]"
            ),
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-t",
            "8.0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            str(short_vertical),
        ]
    )
    short_transcript = paths["short_transcript"]
    scene_texts = (
        ("Cena", "um", "short", "vertical", "com", "movimento"),
        ("Cena", "dois", "audio", "modulado", "VideoFlow", "Studio"),
    )
    sentences: list[dict[str, Any]] = []
    for scene_index, words in enumerate(scene_texts):
        start_sec = float(scene_index * 4.0)
        end_sec = float((scene_index + 1) * 4.0)
        step = (end_sec - start_sec) / len(words)
        edited_words = [
            {
                "word": word,
                "edited_start_sec": round(start_sec + index * step, 4),
                "edited_end_sec": round(start_sec + (index + 1) * step, 4),
                "source_start_sec": round(start_sec + index * step, 4),
                "source_end_sec": round(start_sec + (index + 1) * step, 4),
                "clip_id": f"short_clip_{scene_index}",
            }
            for index, word in enumerate(words)
        ]
        sentences.append(
            {
                "id": scene_index,
                "clip_id": f"short_clip_{scene_index}",
                "edited_start_sec": start_sec,
                "edited_end_sec": end_sec,
                "source_start_sec": start_sec,
                "source_end_sec": end_sec,
                "text": " ".join(words),
                "words": edited_words,
            }
        )
    _write_json_atomic(
        short_transcript,
        {
            "schema_version": 1,
            "origin": "vf_cut",
            "language": "pt",
            "source_video": str(short_vertical.resolve()),
            "fps_num": 30,
            "fps_den": 1,
            "width": 1080,
            "height": 1920,
            "edited_duration_sec": 8.0,
            "sentences": sentences,
        },
    )
    return {**paths, "speech_wav_duration": duration}


def _worker_command(
    workspace_root: Path,
    package: str,
    binary: str,
    *args: str,
) -> list[str]:
    return [
        "uv",
        "run",
        "--project",
        str(workspace_root / "packages" / package),
        binary,
        *args,
    ]


def _vault_call(
    workspace_root: Path,
    data_dir: Path,
    *args: str,
) -> Any:
    command = _worker_command(
        workspace_root,
        "vf-vault",
        "vf-vault",
        *args,
        "--data-dir",
        str(data_dir),
    )
    completed = _run(command, cwd=workspace_root, timeout=180.0)
    return _extract_json(completed.stdout)


def _query_vault_assets(
    workspace_root: Path,
    vault_data_dir: Path,
    media_type: str,
) -> list[dict[str, Any]]:
    request_dir = Path(tempfile.mkdtemp(prefix="vf_showcase_query_"))
    try:
        request_path = request_dir / f"q_{media_type}.json"
        _write_json_atomic(
            request_path,
            {"media_type": media_type, "limit": 200, "no_embed": True},
        )
        result = _vault_call(
            workspace_root,
            vault_data_dir,
            "query-json",
            "--request-json",
            str(request_path),
            "--no-embed",
        )
    finally:
        shutil.rmtree(request_dir, ignore_errors=True)
    if not isinstance(result, dict) or result.get("ok") is False:
        return []
    return [
        item
        for item in (result.get("results") or [])
        if isinstance(item, dict)
    ]


def _media_group(media: dict[str, Any], list_key: str, scalar_keys: Sequence[str]) -> list[Path]:
    raw_list = media.get(list_key)
    if isinstance(raw_list, (list, tuple)):
        paths = [Path(str(item)) for item in raw_list if str(item).strip()]
        if paths:
            return paths
    paths = []
    for key in scalar_keys:
        raw = media.get(key)
        if raw:
            paths.append(Path(str(raw)))
    return paths


def _fixture_asset_entries(media: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    video_paths = _media_group(
        media,
        "vault_clips",
        [str(spec["key"]) for spec in BROLL_VIDEO_SPECS] + ["vault_clip"],
    )
    for index, spec in enumerate(BROLL_VIDEO_SPECS):
        path = video_paths[index % len(video_paths)] if video_paths else Path(str(spec["filename"]))
        entries.append(
            {
                "file_path": str(Path(path).resolve()),
                "media_type": "video",
                "source_type": "video",
                "status": "approved",
                "title": str(spec["title"]),
                "duration_sec": float(spec["duration_sec"]),
                "width": BROLL_WIDTH,
                "height": BROLL_HEIGHT,
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "tags": [
                    "tema:tech",
                    "tipo:video",
                    "orient:landscape",
                ],
            }
        )
    photo_paths = _media_group(
        media,
        "broll_photos",
        [str(spec["key"]) for spec in BROLL_PHOTO_SPECS] + ["broll_photo"],
    )
    for index, spec in enumerate(BROLL_PHOTO_SPECS):
        path = photo_paths[index % len(photo_paths)] if photo_paths else Path(str(spec["filename"]))
        entries.append(
            {
                "file_path": str(Path(path).resolve()),
                "media_type": "image",
                "source_type": "image",
                "status": "approved",
                "title": str(spec["title"]),
                "duration_sec": 5.0,
                "width": BROLL_WIDTH,
                "height": BROLL_HEIGHT,
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "tags": [
                    "tema:tech",
                    "tipo:image",
                    "orient:landscape",
                ],
            }
        )
    sfx_paths = _media_group(
        media,
        "sfx_files",
        [str(spec["key"]) for spec in SFX_SPECS],
    )
    for index, spec in enumerate(SFX_SPECS):
        if not sfx_paths:
            break
        path = sfx_paths[index % len(sfx_paths)]
        entries.append(
            {
                "file_path": str(Path(path).resolve()),
                "media_type": "sfx",
                "source_type": "sfx",
                "status": "approved",
                "title": str(spec["title"]),
                "duration_sec": float(spec["duration_sec"]),
                "width": 0,
                "height": 0,
                "peak_offset_sec": float(spec["peak_offset_sec"]),
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "tags": [str(spec["tag"]), "tipo:sfx"],
            }
        )
    music_paths = _media_group(
        media,
        "music_files",
        [str(spec["key"]) for spec in MUSIC_SPECS],
    )
    for index, spec in enumerate(MUSIC_SPECS):
        if not music_paths:
            break
        path = music_paths[index % len(music_paths)]
        entries.append(
            {
                "file_path": str(Path(path).resolve()),
                "media_type": "music",
                "source_type": "music",
                "status": "approved",
                "title": str(spec["title"]),
                "duration_sec": float(spec["duration_sec"]),
                "width": 0,
                "height": 0,
                "bpm": float(spec["bpm"]),
                "musical_key": str(spec["musical_key"]),
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "tags": [str(spec["tag"]), "tipo:music"],
            }
        )
    return entries


def _normalize_vault_record(item: dict[str, Any]) -> dict[str, Any] | None:
    raw_id = item.get("id", item.get("asset_id"))
    if isinstance(raw_id, bool):
        return None
    try:
        asset_id = int(raw_id)
    except (TypeError, ValueError):
        return None
    if asset_id <= 0:
        return None
    return {
        "id": asset_id,
        "title": str(item.get("title") or ""),
        "tags": [str(tag) for tag in (item.get("tags") or [])],
    }


def _seed_vault(
    *,
    workspace_root: Path,
    vault_data_dir: Path,
    media: dict[str, Any],
    force: bool = False,
) -> dict[str, Any]:
    db_path = vault_data_dir / "broll.db"
    if force and vault_data_dir.exists():
        shutil.rmtree(vault_data_dir)
    vault_data_dir.mkdir(parents=True, exist_ok=True)
    desired = _fixture_asset_entries(media)
    if not desired:
        raise FixtureError("vault_seed_no_assets")
    records: dict[tuple[str, str], dict[str, Any]] = {}
    had_db = db_path.is_file()
    if had_db:
        for media_type in ("video", "image", "sfx", "music"):
            for item in _query_vault_assets(workspace_root, vault_data_dir, media_type):
                normalized = _normalize_vault_record(item)
                if normalized is None:
                    continue
                records[(media_type, normalized["title"])] = normalized
    missing = [
        entry
        for entry in desired
        if (str(entry["media_type"]), str(entry["title"])) not in records
    ]
    if missing:
        request_path = vault_data_dir / "showcase_ingest.json"
        _write_json_atomic(request_path, {"assets": missing})
        ingested = _vault_call(
            workspace_root,
            vault_data_dir,
            "ingest-json",
            "--request-json",
            str(request_path),
        )
        if not isinstance(ingested, dict) or ingested.get("ok") is not True:
            if had_db and not force:
                return _seed_vault(
                    workspace_root=workspace_root,
                    vault_data_dir=vault_data_dir,
                    media=media,
                    force=True,
                )
            raise FixtureError("vault_ingest_showcase_assets_failed")
        for item in ingested.get("ingested") or []:
            if not isinstance(item, dict):
                continue
            normalized = _normalize_vault_record(item)
            if normalized is None:
                continue
            media_type = ""
            for entry in missing:
                if str(entry["title"]) == normalized["title"]:
                    media_type = str(entry["media_type"])
                    break
            if media_type:
                records[(media_type, normalized["title"])] = normalized
    # Re-query if a concurrent/partial state left gaps.
    for entry in desired:
        key = (str(entry["media_type"]), str(entry["title"]))
        if key in records:
            continue
        for item in _query_vault_assets(workspace_root, vault_data_dir, key[0]):
            normalized = _normalize_vault_record(item)
            if normalized is not None and normalized["title"] == key[1]:
                records[key] = normalized
                break
    missing_keys = [
        (str(entry["media_type"]), str(entry["title"]))
        for entry in desired
        if (str(entry["media_type"]), str(entry["title"])) not in records
    ]
    if missing_keys:
        if not force:
            return _seed_vault(
                workspace_root=workspace_root,
                vault_data_dir=vault_data_dir,
                media=media,
                force=True,
            )
        raise FixtureError(
            "vault_ingest_showcase_assets_missing: "
            + ", ".join(title for _kind, title in missing_keys[:4])
        )
    videos = [
        records[("video", str(spec["title"]))] for spec in BROLL_VIDEO_SPECS
    ]
    images = [
        records[("image", str(spec["title"]))] for spec in BROLL_PHOTO_SPECS
    ]
    sfx_records = [
        records[("sfx", str(spec["title"]))] for spec in SFX_SPECS
    ]
    music_records = [
        records[("music", str(spec["title"]))] for spec in MUSIC_SPECS
    ]
    return _finalize_vault_info(
        workspace_root=workspace_root,
        vault_data_dir=vault_data_dir,
        videos=videos,
        images=images,
        sfx_records=sfx_records,
        music_records=music_records,
    )


def _finalize_vault_info(
    *,
    workspace_root: Path,
    vault_data_dir: Path,
    videos: list[dict[str, Any]],
    images: list[dict[str, Any]],
    sfx_records: list[dict[str, Any]],
    music_records: list[dict[str, Any]],
) -> dict[str, Any]:
    catalog_payload = _vault_call(
        workspace_root,
        vault_data_dir,
        "catalog-enum",
    )
    catalog = VaultEnumCatalog.model_validate(catalog_payload)

    def _info(
        record: dict[str, Any],
        media_type: str,
        fallback: str,
    ) -> dict[str, Any]:
        tags = [str(tag) for tag in (record.get("tags") or [])]
        allowed = set(catalog.tags_by_type.get(media_type, []))
        required = next((tag for tag in tags if tag in allowed), "")
        if not required:
            required = fallback if fallback in allowed else next(iter(sorted(allowed)), fallback)
        return {
            "id": int(record["id"]),
            "title": str(record.get("title") or ""),
            "tags": tags,
            "required_tag": required,
            "status": "approved",
        }

    video_items = [
        _info(record, "video", "tema:tech") for record in videos
    ]
    image_items = [
        _info(record, "image", "tema:tech") for record in images
    ]
    sfx_items: list[dict[str, Any]] = []
    for index, record in enumerate(sfx_records):
        category = (
            str(SFX_SPECS[index]["category"])
            if index < len(SFX_SPECS)
            else f"sfx_{index + 1}"
        )
        sfx_tag = (
            str(SFX_SPECS[index]["tag"])
            if index < len(SFX_SPECS)
            else "sfx:whoosh"
        )
        info = _info(record, "sfx", sfx_tag)
        info["category"] = category
        sfx_items.append(info)
    sfx_by_category: dict[str, dict[str, Any]] = {}
    for item in sfx_items:
        category = str(item.get("category") or "")
        if category and category not in sfx_by_category:
            sfx_by_category[category] = item
    if "impact" not in sfx_by_category and "hit" in sfx_by_category:
        sfx_by_category["impact"] = sfx_by_category["hit"]
    music_items = [
        _info(record, "music", "music:tech") for record in music_records
    ]
    for index, item in enumerate(music_items):
        if index < len(MUSIC_SPECS):
            item["category_tag"] = str(MUSIC_SPECS[index]["tag"])
    return {
        "data_dir": str(vault_data_dir.resolve()),
        "catalog": catalog.model_dump(mode="json"),
        "video": video_items[0],
        "image": image_items[0],
        "videos": video_items,
        "images": image_items,
        "sfx": sfx_by_category,
        "sfx_items": sfx_items,
        "music": music_items[0],
        "music_items": music_items,
        "music_beds": music_items,
    }


def _record_asset_id(record: Any) -> int:
    if not isinstance(record, dict):
        return 0
    raw = record.get("id", record.get("asset_id"))
    if isinstance(raw, bool):
        return 0
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 0
    return value if value > 0 else 0


def _dedupe_records(records: Sequence[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[int] = set()
    for item in records:
        if not isinstance(item, dict):
            continue
        asset_id = _record_asset_id(item)
        if asset_id <= 0 or asset_id in seen:
            continue
        seen.add(asset_id)
        result.append(dict(item))
    return result


def _vault_video_records(vault_info: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[Any] = []
    if isinstance(vault_info.get("videos"), list):
        records.extend(vault_info["videos"])
    records.append(vault_info.get("video"))
    return _dedupe_records(records)


def _vault_image_records(vault_info: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[Any] = []
    if isinstance(vault_info.get("images"), list):
        records.extend(vault_info["images"])
    records.append(vault_info.get("image"))
    return _dedupe_records(records)


def _sfx_record_category(item: dict[str, Any], fallback: str = "") -> str:
    raw_category = str(item.get("category") or "").strip().lower()
    if raw_category in {"whoosh", "pop", "click", "impact", "hit"}:
        return "hit" if raw_category == "impact" else raw_category
    for tag in item.get("tags") or []:
        text = str(tag).strip().lower()
        if text.startswith("sfx:"):
            category = text.split(":", 1)[1]
            if category in {"whoosh", "pop", "click", "impact", "hit"}:
                return "hit" if category == "impact" else category
    title = str(item.get("title") or "").lower()
    for category in ("whoosh", "pop", "click", "impact", "hit"):
        if category in title:
            return "hit" if category == "impact" else category
    return fallback


def _vault_sfx_records(vault_info: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = vault_info.get("sfx_items")
    if isinstance(raw_items, list):
        ordered_items: list[dict[str, Any]] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            if _record_asset_id(item) <= 0:
                continue
            category = _sfx_record_category(item)
            record = dict(item)
            if category:
                record["category"] = category
            ordered_items.append(record)
        if ordered_items:
            return _dedupe_records(ordered_items)
    by_category: dict[str, dict[str, Any]] = {}
    raw = vault_info.get("sfx")
    if isinstance(raw, dict):
        for candidate in raw.values():
            if not isinstance(candidate, dict):
                continue
            asset_id = _record_asset_id(candidate)
            if asset_id <= 0:
                continue
            category = _sfx_record_category(candidate)
            if category and category not in by_category:
                by_category[category] = dict(candidate)
    ordered_categories = (
        "whoosh",
        "pop",
        "click",
        "hit",
        "impact",
        "riser",
        "shutter",
        "sub_drop",
        "ding",
        "glitch",
        "ambience",
    )
    ordered = [
        by_category[key]
        for key in ordered_categories
        if key in by_category
    ]
    if len(ordered) < len(by_category):
        ordered.extend(
            item
            for key, item in by_category.items()
            if key not in ordered_categories
        )
    if not ordered and isinstance(raw, list):
        ordered = _dedupe_records(raw)
    return _dedupe_records(ordered)

def _vault_music_records(vault_info: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[Any] = []
    for key in ("music_items", "music_beds"):
        raw = vault_info.get(key)
        if isinstance(raw, list):
            records.extend(raw)
    raw_music = vault_info.get("music")
    if isinstance(raw_music, list):
        records.extend(raw_music)
    elif isinstance(raw_music, dict):
        records.append(raw_music)
    return _dedupe_records(records)


def _allowed_tags_for(vault_enum: VaultEnumCatalog, media_types: Sequence[str]) -> set[str]:
    allowed: set[str] = set()
    for media_type in media_types:
        allowed.update(
            str(tag) for tag in vault_enum.tags_by_type.get(media_type, [])
        )
    return allowed


def _required_tag_for(
    record: dict[str, Any],
    vault_enum: VaultEnumCatalog,
    media_types: Sequence[str],
    fallback: str,
) -> str:
    allowed = _allowed_tags_for(vault_enum, media_types)
    explicit = str(record.get("required_tag") or "")
    if explicit and explicit in allowed:
        return explicit
    for tag in record.get("tags") or []:
        text = str(tag)
        if text in allowed:
            return text
    if explicit:
        return explicit
    return fallback if fallback in allowed else (sorted(allowed)[0] if allowed else fallback)


def _broll_payload(
    *,
    slot_id: str,
    start: float,
    end: float,
    record: dict[str, Any],
    vault_enum: VaultEnumCatalog,
    motion: str,
    pip_narrator: bool,
    pip_corner: str,
    query: str,
    reason: str,
    kind: str = "",
    transition_in: str = "",
    transition_out: str = "",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "slot_id": slot_id,
        "start_sec": _clean_float(start),
        "end_sec": _clean_float(end),
        "source": "vault_id",
        "vault_asset_id": _record_asset_id(record),
        "required_tags": [
            _required_tag_for(record, vault_enum, ("video", "image"), "tema:tech")
        ],
        "query": query,
        "motion": motion,
        "pip_narrator": bool(pip_narrator),
        "pip_corner": pip_corner,
        "reason": reason,
    }
    if kind:
        payload["kind"] = kind
    if transition_in:
        payload["transition_in"] = transition_in
    if transition_out:
        payload["transition_out"] = transition_out
    return payload


def _mograph_params(template: str, screenshot: str) -> dict[str, Any]:
    if template == "lower_third":
        return {
            "name": "VideoFlow",
            "role": "Showcase",
            "title": "VideoFlow",
            "subtitle": "Showcase",
            "kicker": "Studio",
            "alpha": True,
        }
    if template == "site_3d":
        return {
            "screenshot_path": screenshot,
            "title": "VideoFlow",
            "url_label": "vf",
            "alpha": True,
        }
    if template == "stat_card":
        return {
            "label": "Cortes",
            "value": 12,
            "delta_text": "12%",
            "subtitle": "Fluxo local",
            "source_label": "VideoFlow",
            "alpha": True,
        }
    if template == "chart_card":
        return {
            "title": "Ritmo",
            "items": [
                {"label": "A", "value": 4},
                {"label": "B", "value": 7},
                {"label": "C", "value": 9},
            ],
            "subtitle": "Atos",
            "alpha": True,
        }
    if template == "headline_card":
        return {
            "source_name": "VideoFlow",
            "headline": "Edicao local",
            "subtitle": "Showcase",
            "alpha": True,
        }
    return {"title": "VideoFlow", "alpha": True}


def _mograph_payload(
    *,
    slot_id: str,
    start: float,
    end: float,
    template: str,
    screenshot: str,
    dock: str = "auto",
    sync_sfx_tag: str = "",
    reason: str,
) -> dict[str, Any]:
    return {
        "slot_id": slot_id,
        "start_sec": _clean_float(start),
        "end_sec": _clean_float(end),
        "template": template,
        "params": _mograph_params(template, screenshot),
        "dock": dock,
        "alpha": True,
        "sync_sfx_tag": sync_sfx_tag,
        "reason": reason,
    }


def _camera_cap(duration: float) -> float:
    return min(10.0, max(2.5, float(duration) * 0.04))


def _camera_payload(
    *,
    slot_id: str,
    start: float,
    end: float,
    effect: str,
    reason: str,
    intensity: float = 1.06,
) -> dict[str, Any]:
    return {
        "slot_id": slot_id,
        "start_sec": _clean_float(start),
        "end_sec": _clean_float(end),
        "effect": effect,
        "intensity": intensity,
        "reason": reason,
    }


def _fit_durations(
    durations: Sequence[float],
    minimums: Sequence[float],
    available: float,
    gaps_total: float,
) -> list[float] | None:
    values = [float(item) for item in durations]
    minimum = [float(item) for item in minimums]
    max_sum = float(available) - float(gaps_total)
    if sum(minimum) > max_sum + 1e-9:
        return None
    while sum(values) > max_sum + 1e-9:
        excess = sum(values) - max_sum
        candidates = [
            index
            for index, value in enumerate(values)
            if value > minimum[index] + 1e-9
        ]
        if not candidates:
            return None
        index = max(candidates, key=lambda item: values[item] - minimum[item])
        reducible = values[index] - minimum[index]
        values[index] -= min(reducible, excess)
    return values


def _camera_slots_sequential(
    *,
    effects: Sequence[str],
    available: float,
    start: float,
    duration: float,
    cap: float,
    reason_prefix: str,
    slot_prefix: str = "fx",
) -> list[dict[str, Any]]:
    if not effects or available <= 0.0:
        return []
    gap_min = 0.03
    desired = min(
        float(cap),
        max(
            0.25,
            (available - gap_min * (len(effects) - 1) - 0.02) / len(effects),
        ),
    )
    slots: list[dict[str, Any]] = []
    for index, effect in enumerate(effects, start=1):
        position = start + index * ((available - desired * len(effects)) / (len(effects) + 1))
        if len(effects) == 1:
            position = start + max(0.0, (available - desired) / 2.0)
        end = min(duration, position + desired)
        if end <= position:
            end = min(duration, position + 0.25)
        slots.append(
            _camera_payload(
                slot_id=f"{slot_prefix}_{index:02d}",
                start=position,
                end=end,
                effect=effect,
                reason=f"{reason_prefix}: {effect}",
            )
        )
    # Guarantee non-overlap even when the proportional gap is tiny.
    for index in range(1, len(slots)):
        if slots[index]["start_sec"] < slots[index - 1]["end_sec"]:
            previous = slots[index - 1]["end_sec"]
            slots[index]["start_sec"] = _clean_float(previous)
            if slots[index]["end_sec"] <= slots[index]["start_sec"]:
                slots[index]["end_sec"] = _clean_float(
                    min(duration, slots[index]["start_sec"] + 0.05)
                )
    return slots


def _sfx_slots_with_gap(
    *,
    events: Sequence[dict[str, Any]],
    sfx_records: Sequence[dict[str, Any]],
    vault_enum: VaultEnumCatalog,
    recipe: RecipeSpec,
    duration: float,
) -> list[dict[str, Any]]:
    if not events or not sfx_records:
        return []
    min_gap = float(recipe.sfx_min_gap_sec)
    ordered = sorted(events, key=lambda item: (float(item["at_sec"]), str(item["slot_id"])))
    desired: list[float] = []
    previous = -1e18
    for event in ordered:
        value = _clamp(float(event["at_sec"]), 0.0, max(0.0, duration - 0.02))
        if previous > -1e17:
            value = max(value, previous + min_gap)
        desired.append(value)
        previous = value
    if desired and desired[-1] > duration - 0.02:
        span = max(0.0, duration - 0.06)
        needed = min_gap * (len(desired) - 1)
        if needed <= span:
            desired = [
                0.03 + index * min_gap for index in range(len(desired))
            ]
        else:
            desired = [
                0.03 + (span * index / max(1, len(desired) - 1))
                for index in range(len(desired))
            ]
    slots: list[dict[str, Any]] = []
    for index, event in enumerate(ordered):
        record = sfx_records[index % len(sfx_records)]
        slots.append(
            {
                "slot_id": f"sfx_{index + 1:02d}",
                "at_sec": _clean_float(_clamp(desired[index], 0.0, duration)),
                "vault_asset_id": _record_asset_id(record),
                "required_tags": [
                    _required_tag_for(record, vault_enum, ("sfx",), "sfx:whoosh")
                ],
                "linked_slot_id": str(event["linked_slot_id"]),
                "gain_db": float(event.get("gain_db", -16.0)),
                "reason": str(event.get("reason") or ""),
            }
        )
    return slots


def _music_slots(
    *,
    music_records: Sequence[dict[str, Any]],
    vault_enum: VaultEnumCatalog,
    recipe: RecipeSpec,
    duration: float,
    split_sec: float,
) -> list[dict[str, Any]]:
    if not music_records:
        return []
    base = float(recipe.music_base_gain_db)
    duck = float(recipe.music_duck_gain_db)
    end = max(0.2, duration - 0.05)

    def _slot(slot_id: str, start: float, stop: float, record: dict[str, Any]) -> dict[str, Any]:
        return {
            "slot_id": slot_id,
            "start_sec": _clean_float(max(0.0, start)),
            "end_sec": _clean_float(min(duration, max(start + 0.05, stop))),
            "vault_asset_id": _record_asset_id(record),
            "required_tags": [
                _required_tag_for(record, vault_enum, ("music",), "music:tech")
            ],
            "base_gain_db": base,
            "duck_gain_db": duck,
            "loop": True,
        }

    if len(music_records) >= 2 and 0.2 < split_sec < end - 0.2:
        return [
            _slot("music_01", 0.0, split_sec, music_records[0]),
            _slot("music_02", split_sec, end, music_records[1]),
        ]
    return [_slot("music_01", 0.0, end, music_records[0])]


def _choose_asset(records: Sequence[dict[str, Any]], index: int) -> dict[str, Any]:
    if not records:
        raise FixtureError("vault_missing_broll_assets")
    return records[index % len(records)]


def _short_showcase_layout(
    *,
    duration: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    vault_info: dict[str, Any],
    screenshot: str,
) -> dict[str, Any]:
    videos = _vault_video_records(vault_info)
    images = _vault_image_records(vault_info)
    sfx_records = _vault_sfx_records(vault_info)
    music_records = _vault_music_records(vault_info)
    b_min, b_max = (float(recipe.broll_duration_sec[0]), float(recipe.broll_duration_sec[1]))
    m_min, m_max = (float(recipe.mograph_duration_sec[0]), float(recipe.mograph_duration_sec[1]))
    block_dur = _clamp(
        duration * 0.22,
        max(b_min, m_min),
        min(b_max, m_max),
    )
    margin = min(0.04 * duration, max(0.0, (duration - 2.0 * block_dur) / 4.0))
    block1_start = margin
    block1_end = min(duration, block1_start + block_dur)
    block2_start = max(duration * 0.30, block1_end + 0.04)
    if block2_start + block_dur > duration:
        block2_start = max(block1_end + 0.04, duration - block_dur)
    if block2_start + block_dur > duration + 1e-9:
        block2_start = max(0.0, duration - block_dur)
    block2_end = min(duration, block2_start + block_dur)
    brolls = [
        _broll_payload(
            slot_id="b1",
            start=block1_start,
            end=block1_end,
            record=_choose_asset(videos, 0),
            vault_enum=vault_enum,
            motion="zoom_in",
            pip_narrator=True,
            pip_corner="top_right",
            query="vault showcase clip",
            reason="abertura com B-roll do Vault",
        ),
        _broll_payload(
            slot_id="b2",
            start=block2_start,
            end=block2_end,
            record=_choose_asset(images, 0),
            vault_enum=vault_enum,
            motion="pan_right",
            pip_narrator=True,
            pip_corner="bottom_right",
            query="vault showcase photo",
            reason="foto com Ken Burns e narrador em PiP",
        ),
    ]
    mographs = [
        _mograph_payload(
            slot_id="m1",
            start=block1_start,
            end=block1_end,
            template="lower_third",
            screenshot=screenshot,
            dock="bottom",
            sync_sfx_tag="sfx:whoosh",
            reason="identificacao inicial",
        ),
        _mograph_payload(
            slot_id="m2",
            start=block2_start,
            end=block2_end,
            template="site_3d",
            screenshot=screenshot,
            reason="demonstracao de site 3D offline",
        ),
    ]
    cap = _camera_cap(duration)
    camera_fx: list[dict[str, Any]] = []
    n_effects = len(SHOWCASE_REQUIRED_CAMERA_FX)
    camera_margin = 0.04
    available = max(0.05, duration - 2.0 * camera_margin)
    per = min(cap, max(0.05, (available - 0.03 * (n_effects - 1)) / n_effects))
    cursor = camera_margin
    for index, effect in enumerate(SHOWCASE_REQUIRED_CAMERA_FX, start=1):
        end = min(duration - camera_margin, cursor + per)
        if end <= cursor:
            end = min(duration, cursor + 0.05)
        camera_fx.append(
            _camera_payload(
                slot_id=f"fx_{index:02d}",
                start=cursor,
                end=end,
                effect=effect,
                reason=f"catalogo showcase {effect}",
            )
        )
        cursor = end + 0.03
    sfx_events = [
        {
            "slot_id": "m1",
            "at_sec": mographs[0]["start_sec"] + 0.05,
            "linked_slot_id": "m1",
            "reason": "entrada do lower third",
        },
        {
            "slot_id": "m2",
            "at_sec": mographs[1]["start_sec"] + 0.05,
            "linked_slot_id": "m2",
            "reason": "entrada do card site 3D",
        },
    ]
    sfx = _sfx_slots_with_gap(
        events=sfx_events,
        sfx_records=sfx_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
    )
    music = _music_slots(
        music_records=music_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
        split_sec=duration * 0.5,
    )
    return {
        "brolls": brolls,
        "mographs": mographs,
        "camera_fx": camera_fx,
        "sfx": sfx,
        "music": music,
    }


def _compact_showcase_layout(
    *,
    duration: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    vault_info: dict[str, Any],
    screenshot: str,
) -> dict[str, Any]:
    videos = _vault_video_records(vault_info)
    images = _vault_image_records(vault_info)
    sfx_records = _vault_sfx_records(vault_info)
    music_records = _vault_music_records(vault_info)
    b_min, b_max = (float(recipe.broll_duration_sec[0]), float(recipe.broll_duration_sec[1]))
    m_min, m_max = (float(recipe.mograph_duration_sec[0]), float(recipe.mograph_duration_sec[1]))
    start = 0.05 * duration
    end = 0.92 * duration
    span = max(0.1, end - start)
    b_dur = _clamp(duration * 0.055, b_min, min(b_max, 3.2))
    m_dur = _clamp(duration * 0.06, m_min, min(m_max, 3.4))
    include_stat = span >= (3.0 * b_dur + 3.0 * m_dur + 0.6)
    items: list[tuple[str, str, float]] = [
        ("mograph", "lower_third", m_dur),
        ("broll", "b1", b_dur),
        ("broll", "b2", b_dur),
        ("mograph", "site_3d", m_dur),
    ]
    if include_stat:
        items.append(("mograph", "stat_card", m_dur))
    items.append(("broll", "b3", b_dur))
    total = sum(item[2] for item in items)
    if total > span:
        # Drop the optional card first, then shrink to recipe minimums.
        items = [item for item in items if not (item[0] == "mograph" and item[1] == "stat_card")]
        total = sum(item[2] for item in items)
    if total > span:
        factor = span / total
        items = [
            (
                kind,
                key,
                max(
                    b_min if kind == "broll" else m_min,
                    value * factor,
                ),
            )
            for kind, key, value in items
        ]
        total = sum(item[2] for item in items)
    gaps = max(0.0, (span - total) / (len(items) + 1))
    cursor = start + gaps
    brolls: list[dict[str, Any]] = []
    mographs: list[dict[str, Any]] = []
    for kind, key, item_duration in items:
        item_start = min(end - 0.05, cursor)
        item_end = min(end, item_start + item_duration)
        if item_end <= item_start:
            item_end = min(end, item_start + 0.05)
        if kind == "broll":
            if key == "b1":
                brolls.append(
                    _broll_payload(
                        slot_id="b1",
                        start=item_start,
                        end=item_end,
                        record=_choose_asset(videos, 0),
                        vault_enum=vault_enum,
                        motion="zoom_in",
                        pip_narrator=False,
                        pip_corner="top_right",
                        query="vault showcase clip 1",
                        reason="B-roll video 1 do Vault",
                    )
                )
            elif key == "b2":
                brolls.append(
                    _broll_payload(
                        slot_id="b2",
                        start=item_start,
                        end=item_end,
                        record=_choose_asset(images, 0),
                        vault_enum=vault_enum,
                        motion="pan_right",
                        pip_narrator=True,
                        pip_corner="top_right",
                        query="vault showcase photo 1",
                        reason="B-roll foto 1 com PiP",
                    )
                )
            else:
                brolls.append(
                    _broll_payload(
                        slot_id="b3",
                        start=item_start,
                        end=item_end,
                        record=_choose_asset(videos, 1),
                        vault_enum=vault_enum,
                        motion="pan_left",
                        pip_narrator=True,
                        pip_corner="bottom_right",
                        query="vault showcase clip 2",
                        reason="fechamento com B-roll e PiP",
                    )
                )
        else:
            if key == "lower_third":
                mographs.append(
                    _mograph_payload(
                        slot_id="m1",
                        start=item_start,
                        end=item_end,
                        template="lower_third",
                        screenshot=screenshot,
                        dock="bottom",
                        sync_sfx_tag="sfx:whoosh",
                        reason="abertura lower third",
                    )
                )
            elif key == "site_3d":
                mographs.append(
                    _mograph_payload(
                        slot_id="m2",
                        start=item_start,
                        end=item_end,
                        template="site_3d",
                        screenshot=screenshot,
                        reason="site 3D offline",
                    )
                )
            else:
                mographs.append(
                    _mograph_payload(
                        slot_id="m3",
                        start=item_start,
                        end=item_end,
                        template="stat_card",
                        screenshot=screenshot,
                        dock="center",
                        sync_sfx_tag="sfx:pop",
                        reason="card de metrica",
                    )
                )
        cursor = item_end + gaps
    # Pack all six camera effects into gaps outside B-roll windows.
    cap = _camera_cap(duration)
    broll_windows = sorted(
        (float(item["start_sec"]), float(item["end_sec"])) for item in brolls
    )
    free: list[tuple[float, float]] = []
    cursor = 0.02 * duration
    timeline_end = 0.97 * duration
    for left, right in broll_windows:
        if left > cursor + 0.08:
            free.append((cursor, min(timeline_end, left - 0.03)))
        cursor = max(cursor, right + 0.03)
    if cursor < timeline_end - 0.08:
        free.append((cursor, timeline_end))
    effects = ["zoom_in", "drop_in", "drop_out", "pan_left", "pan_right", "zoom_out"]
    total_free = sum(max(0.0, right - left) for left, right in free)
    gap = 0.04
    desired = min(
        cap,
        max(
            0.3,
            (total_free - gap * (len(effects) - 1) - 0.02)
            / max(1, len(effects)),
        ),
    )
    camera_fx: list[dict[str, Any]] = []
    interval_index = 0
    cursor = free[0][0] if free else 0.0
    for index, effect in enumerate(effects, start=1):
        placed = False
        while interval_index < len(free):
            seg_start, seg_end = free[interval_index]
            cursor = max(cursor, seg_start)
            available = seg_end - cursor
            if available >= desired:
                slot_start = cursor
                slot_end = cursor + desired
                camera_fx.append(
                    _camera_payload(
                        slot_id=f"fx_{index:02d}",
                        start=slot_start,
                        end=slot_end,
                        effect=effect,
                        reason=f"camera FX compacto {effect}",
                    )
                )
                cursor = slot_end + gap
                placed = True
                break
            interval_index += 1
            if interval_index < len(free):
                cursor = free[interval_index][0]
        if not placed:
            camera_fx.append(
                _camera_payload(
                    slot_id=f"fx_{index:02d}",
                    start=max(0.0, min(duration - 0.1, cursor)),
                    end=max(0.05, min(duration, cursor + max(0.25, min(desired, duration * 0.05)))),
                    effect=effect,
                    reason=f"camera FX compacto {effect}",
                )
            )
    # Keep camera effects non-overlapping in fallback path.
    camera_fx.sort(key=lambda item: float(item["start_sec"]))
    for index in range(1, len(camera_fx)):
        if camera_fx[index]["start_sec"] < camera_fx[index - 1]["end_sec"]:
            previous = camera_fx[index - 1]["end_sec"]
            camera_fx[index]["start_sec"] = _clean_float(previous)
            if camera_fx[index]["end_sec"] <= camera_fx[index]["start_sec"]:
                camera_fx[index]["end_sec"] = _clean_float(
                    min(duration, camera_fx[index]["start_sec"] + 0.05)
                )
    sfx_events = []
    for mograph in mographs[: min(4, len(mographs))]:
        sfx_events.append(
            {
                "slot_id": mograph["slot_id"],
                "at_sec": float(mograph["start_sec"]) + 0.05,
                "linked_slot_id": mograph["slot_id"],
                "reason": f"entrada do MoGraph {mograph['slot_id']}",
            }
        )
    sfx = _sfx_slots_with_gap(
        events=sfx_events,
        sfx_records=sfx_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
    )
    music = _music_slots(
        music_records=music_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
        split_sec=duration * 0.5,
    )
    return {
        "brolls": brolls,
        "mographs": mographs,
        "camera_fx": camera_fx,
        "sfx": sfx,
        "music": music,
    }


def _full_showcase_layout(
    *,
    duration: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    vault_info: dict[str, Any],
    screenshot: str,
) -> dict[str, Any]:
    videos = _vault_video_records(vault_info)
    images = _vault_image_records(vault_info)
    sfx_records = _vault_sfx_records(vault_info)
    music_records = _vault_music_records(vault_info)
    b_min, b_max = (float(recipe.broll_duration_sec[0]), float(recipe.broll_duration_sec[1]))
    m_min, m_max = (float(recipe.mograph_duration_sec[0]), float(recipe.mograph_duration_sec[1]))
    weights = (0.07, 0.24, 0.20, 0.18, 0.19, 0.12)
    timeline_start = 0.05 * duration
    span = 0.87 * duration
    boundaries: list[tuple[float, float]] = []
    cursor = timeline_start
    for weight in weights:
        length = span * weight
        boundaries.append((cursor, cursor + length))
        cursor += length
    cap = _camera_cap(duration)
    brolls: list[dict[str, Any]] = []
    mographs: list[dict[str, Any]] = []
    camera_fx: list[dict[str, Any]] = []
    sfx_events: list[dict[str, Any]] = []

    # Act 1: lower_third MoGraph + zoom_in + SFX.
    a1, a1_end = boundaries[0]
    a1_len = max(0.1, a1_end - a1)
    lower_dur = _clamp(min(4.0, a1_len - 0.2), m_min, m_max)
    lower_start = a1 + 0.1
    lower_end = min(a1_end - 0.05, lower_start + lower_dur)
    if lower_end - lower_start < m_min:
        lower_end = min(duration, lower_start + m_min)
    mographs.append(
        _mograph_payload(
            slot_id="m_hook",
            start=lower_start,
            end=lower_end,
            template="lower_third",
            screenshot=screenshot,
            dock="bottom",
            sync_sfx_tag="sfx:whoosh",
            reason="Ato 1 (Abertura/Hook): lower_third alpha",
        )
    )
    zoom_in_dur = min(cap, max(0.5, a1_len - 0.15))
    camera_fx.append(
        _camera_payload(
            slot_id="fx_zoom_in",
            start=a1 + 0.08,
            end=min(duration, a1 + 0.08 + zoom_in_dur),
            effect="zoom_in",
            reason="Ato 1 (Abertura/Hook): zoom_in curto",
        )
    )
    sfx_events.append(
        {
            "slot_id": "m_hook",
            "at_sec": lower_start + 0.05,
            "linked_slot_id": "m_hook",
            "reason": "Ato 1: whoosh de entrada do lower_third",
        }
    )

    # Act 2: presenter only + drop_in/drop_out/pan_left/pan_right.
    a2, a2_end = boundaries[1]
    a2_len = max(0.1, a2_end - a2)
    act2_effects = ["drop_in", "drop_out", "pan_left", "pan_right"]
    gap_min = 0.03
    act2_durs = _fit_durations(
        [cap] * len(act2_effects),
        [0.25] * len(act2_effects),
        a2_len,
        gap_min * (len(act2_effects) + 1),
    )
    if act2_durs is None:
        act2_durs = [
            max(0.1, (a2_len - gap_min * (len(act2_effects) + 1)) / len(act2_effects))
        ] * len(act2_effects)
    act2_gap = max(0.0, (a2_len - sum(act2_durs)) / (len(act2_effects) + 1))
    cursor = a2 + act2_gap
    for index, (effect, effect_dur) in enumerate(
        zip(act2_effects, act2_durs, strict=True), start=1
    ):
        slot_start = cursor
        slot_end = min(duration, slot_start + effect_dur)
        camera_fx.append(
            _camera_payload(
                slot_id=f"fx_act2_{index}",
                start=slot_start,
                end=slot_end,
                effect=effect,
                reason=f"Ato 2: camera FX {effect} sem B-roll",
            )
        )
        cursor = slot_end + act2_gap

    # Act 3: B-roll video 1 + foto 1 + foto 2 (no MoGraph).
    a3, a3_end = boundaries[2]
    a3_len = max(0.1, a3_end - a3)
    base_b = _clamp(duration * 0.045, b_min, min(b_max, 4.5))
    act3_durs = _fit_durations(
        [base_b, max(b_min, base_b * 0.9), min(b_max, base_b * 1.1)],
        [b_min, b_min, b_min],
        a3_len,
        4 * 0.05,
    )
    if act3_durs is None:
        act3_durs = [b_min] * 3
    act3_gap = max(0.0, (a3_len - sum(act3_durs)) / 4.0)
    cursor = a3 + act3_gap
    act3_specs = [
        (
            "b_video_1",
            _choose_asset(videos, 0),
            "zoom_in",
            "vault showcase clip 1",
            "Ato 3: B-roll video 1",
        ),
        (
            "b_photo_1",
            _choose_asset(images, 0),
            "pan_right",
            "vault showcase photo 1",
            "Ato 3: foto 1 Ken Burns",
        ),
        (
            "b_photo_2",
            _choose_asset(images, 1),
            "diagonal_kb",
            "vault showcase photo 2",
            "Ato 3: foto 2 diagonal Ken Burns",
        ),
    ]
    for (slot_id, record, motion, query, reason), item_dur in zip(
        act3_specs, act3_durs, strict=True
    ):
        slot_start = cursor
        slot_end = min(duration, slot_start + item_dur)
        brolls.append(
            _broll_payload(
                slot_id=slot_id,
                start=slot_start,
                end=slot_end,
                record=record,
                vault_enum=vault_enum,
                motion=motion,
                pip_narrator=False,
                pip_corner="top_right",
                query=query,
                reason=reason,
            )
        )
        cursor = slot_end + act3_gap

    # Act 4: B-roll video 2 + foto 3 with narrator PiP + zoom_out outside slots.
    a4, a4_end = boundaries[3]
    a4_len = max(0.1, a4_end - a4)
    base_b4 = _clamp(duration * 0.04, b_min, min(b_max, 4.0))
    act4_durs = _fit_durations(
        [base_b4, max(b_min, base_b4 * 0.9), cap],
        [b_min, b_min, 0.25],
        a4_len,
        4 * 0.05,
    )
    if act4_durs is None:
        act4_durs = [b_min, b_min, 0.25]
    act4_gap = max(0.0, (a4_len - sum(act4_durs)) / 4.0)
    cursor = a4 + act4_gap
    act4_b1_start = cursor
    act4_b1_end = min(duration, cursor + act4_durs[0])
    brolls.append(
        _broll_payload(
            slot_id="b_video_2_pip",
            start=act4_b1_start,
            end=act4_b1_end,
            record=_choose_asset(videos, 1),
            vault_enum=vault_enum,
            motion="zoom_in",
            pip_narrator=True,
            pip_corner="top_right",
            query="vault showcase clip 2",
            reason="Ato 4: B-roll video 2 com PiP narrador",
        )
    )
    cursor = act4_b1_end + act4_gap
    act4_b2_start = cursor
    act4_b2_end = min(duration, cursor + act4_durs[1])
    brolls.append(
        _broll_payload(
            slot_id="b_photo_3_pip",
            start=act4_b2_start,
            end=act4_b2_end,
            record=_choose_asset(images, 2),
            vault_enum=vault_enum,
            motion="pan_left",
            pip_narrator=True,
            pip_corner="bottom_right",
            query="vault showcase photo 3",
            reason="Ato 4: foto 3 com PiP narrador",
        )
    )
    cursor = act4_b2_end + act4_gap
    camera_fx.append(
        _camera_payload(
            slot_id="fx_zoom_out",
            start=cursor,
            end=min(duration, cursor + act4_durs[2]),
            effect="zoom_out",
            reason="Ato 4: zoom_out fora do slot de B-roll",
        )
    )

    # Act 5: MoGraph cards + site_3d spaced, without B-roll.
    a5, a5_end = boundaries[4]
    a5_len = max(0.1, a5_end - a5)
    candidate_templates = ["stat_card", "headline_card", "chart_card", "site_3d"]
    for count in (4, 3):
        chosen = candidate_templates[:count]
        if len(chosen) * m_min + (len(chosen) + 1) * 0.04 <= a5_len:
            templates = chosen
            break
    else:
        templates = ["stat_card", "headline_card", "site_3d"]
    desired_mograph = _clamp(duration * 0.05, m_min, min(m_max, 4.5))
    act5_durs = _fit_durations(
        [desired_mograph] * len(templates),
        [m_min] * len(templates),
        a5_len,
        (len(templates) + 1) * 0.04,
    )
    if act5_durs is None:
        act5_durs = [m_min] * len(templates)
    act5_gap = max(0.0, (a5_len - sum(act5_durs)) / (len(templates) + 1))
    cursor = a5 + act5_gap
    act5_mographs: list[dict[str, Any]] = []
    for index, (template, item_dur) in enumerate(zip(templates, act5_durs, strict=True), start=1):
        slot_id = f"m_act5_{index}"
        slot_start = cursor
        slot_end = min(duration, slot_start + item_dur)
        template_sfx = {
            "stat_card": "sfx:pop",
            "headline_card": "sfx:impact",
            "chart_card": "sfx:impact",
            "site_3d": "sfx:click",
        }.get(template, "")
        mograph = _mograph_payload(
            slot_id=slot_id,
            start=slot_start,
            end=slot_end,
            template=template,
            screenshot=screenshot,
            sync_sfx_tag=template_sfx,
            reason=f"Ato 5: MoGraph {template} sem colisao com B-roll",
        )
        mographs.append(mograph)
        act5_mographs.append(mograph)
        cursor = slot_end + act5_gap
    linked_sfx_targets: list[tuple[str, str]] = []
    if act5_mographs:
        linked_sfx_targets.append((act5_mographs[0]["slot_id"], "Ato 5: SFX no card de metrica"))
    if len(act5_mographs) > 1:
        linked_sfx_targets.append((act5_mographs[1]["slot_id"], "Ato 5: SFX no card de destaque"))
    if len(act5_mographs) > 2:
        linked_sfx_targets.append((act5_mographs[-1]["slot_id"], "Ato 5: SFX no site 3D"))
    for slot_id, reason in linked_sfx_targets:
        mograph = next(item for item in act5_mographs if item["slot_id"] == slot_id)
        sfx_events.append(
            {
                "slot_id": slot_id,
                "at_sec": float(mograph["start_sec"]) + 0.05,
                "linked_slot_id": slot_id,
                "reason": reason,
            }
        )

    # Act 6: editorial breath without B-roll/MoGraph, then closing B-roll.
    a6, a6_end = boundaries[5]
    a6_len = max(0.1, a6_end - a6)
    closing_desired = _clamp(duration * 0.04, b_min, min(b_max, 4.0))
    closing_dur = min(closing_desired, max(b_min, a6_len * 0.5))
    closing_end = a6_end - 0.05
    closing_start = max(a6 + 0.1, closing_end - closing_dur)
    if closing_end - closing_start < b_min:
        closing_end = min(duration, closing_start + b_min)
    brolls.append(
        _broll_payload(
            slot_id="b_closing",
            start=closing_start,
            end=closing_end,
            record=_choose_asset(videos, 2),
            vault_enum=vault_enum,
            motion="zoom_in",
            pip_narrator=False,
            pip_corner="top_right",
            query="vault showcase clip 3",
            reason="Ato 6: fechamento com B-roll apos respiro editorial",
        )
    )
    sfx = _sfx_slots_with_gap(
        events=sfx_events,
        sfx_records=sfx_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
    )
    music = _music_slots(
        music_records=music_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
        split_sec=closing_start,
    )
    return {
        "brolls": brolls,
        "mographs": mographs,
        "camera_fx": camera_fx,
        "sfx": sfx,
        "music": music,
    }


_FULL_COVER_KEN_BURNS: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "tilt_down",
    "diagonal_kb",
)


def _full_cover_slot_boundaries(
    duration: float,
    *,
    b_min: float,
    b_max: float,
) -> list[tuple[float, float]]:
    """Contiguous boundaries from 0 to duration within [b_min, b_max]."""
    total = round(float(duration), 6)
    if total <= 0.0:
        return []
    low = max(0.1, float(b_min))
    high = max(low, float(b_max))
    if total <= high:
        return [(0.0, total)]
    target = min(high, max(low, 4.5))
    count = max(2, int(round(total / target)))
    while count > 1 and total / count < low - 1e-9:
        count -= 1
    while total / count > high + 1e-9:
        count += 1
    base = total / count
    amp = max(0.0, min(0.5, base - low, high - base))
    durations = [base] * count
    for index in range(0, count - 1, 2):
        delta = amp if (index // 2) % 2 == 0 else -amp
        if (
            base + delta > high + 1e-9
            or base - delta < low - 1e-9
        ):
            delta = 0.0
        durations[index] = base + delta
        durations[index + 1] = base - delta

    def _bounds(values: Sequence[float]) -> list[tuple[float, float]]:
        result: list[tuple[float, float]] = []
        cursor = 0.0
        for index, value in enumerate(values):
            end = total if index == len(values) - 1 else round(min(total, cursor + value), 6)
            if end <= cursor:
                return []
            result.append((round(cursor, 6), round(end, 6)))
            cursor = end
        return result

    bounds = _bounds(durations)
    if not bounds or any(
        (end - start) < low - 1e-6 or (end - start) > high + 1e-6
        for start, end in bounds
    ):
        bounds = _bounds([total / count] * count)
    return bounds


def _full_cover_showcase_layout(
    *,
    duration: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    vault_info: dict[str, Any],
    screenshot: str,
) -> dict[str, Any]:
    """Continuous 100% B-roll layout for long dark / narrator-overlay styles."""
    videos = _vault_video_records(vault_info)
    images = _vault_image_records(vault_info)
    sfx_records = _vault_sfx_records(vault_info)
    music_records = _vault_music_records(vault_info)
    b_min, b_max = (
        float(recipe.broll_duration_sec[0]),
        float(recipe.broll_duration_sec[1]),
    )
    m_min, m_max = (
        float(recipe.mograph_duration_sec[0]),
        float(recipe.mograph_duration_sec[1]),
    )
    bounds = _full_cover_slot_boundaries(
        duration,
        b_min=b_min,
        b_max=b_max,
    )
    pip_always = str(getattr(recipe, "pip_mode", "auto")) == "always"
    allow_pip = bool(getattr(recipe, "allow_pip_narrator", True)) and pip_always
    brolls: list[dict[str, Any]] = []
    video_cursor = 0
    image_cursor = 0
    previous_asset_id: int | None = None
    chapter_size = 12
    for index, (start, end) in enumerate(bounds):
        kind = "video" if index % 2 == 0 else "image"
        pool = videos if kind == "video" else images
        if not pool:
            pool = videos or images
        if not pool:
            raise FixtureError("vault_missing_broll_assets")
        if kind == "video":
            record = pool[video_cursor % len(pool)]
            video_cursor += 1
        else:
            record = pool[image_cursor % len(pool)]
            image_cursor += 1
        record_id = _record_asset_id(record)
        if (
            len(pool) > 1
            and record_id == previous_asset_id
        ):
            if kind == "video":
                record = pool[video_cursor % len(pool)]
                video_cursor += 1
            else:
                record = pool[image_cursor % len(pool)]
                image_cursor += 1
            record_id = _record_asset_id(record)
        previous_asset_id = record_id
        motion = _FULL_COVER_KEN_BURNS[index % len(_FULL_COVER_KEN_BURNS)]
        if allow_pip:
            pip_corner = (
                "top_right"
                if (index // chapter_size) % 2 == 0
                else "top_left"
            )
        else:
            pip_corner = "top_right"
        brolls.append(
            _broll_payload(
                slot_id=f"b{index + 1:03d}",
                start=start,
                end=end,
                record=record,
                vault_enum=vault_enum,
                motion=motion,
                pip_narrator=allow_pip,
                pip_corner=pip_corner,
                query=f"cobertura continua {kind} {index + 1:03d}",
                reason=(
                    f"Full-coverage B-roll {kind} "
                    f"{'com narrador em overlay' if allow_pip else 'sem narrador'}"
                ),
            )
        )

    mographs: list[dict[str, Any]] = []
    allowed_templates = [
        str(template)
        for template in (recipe.allowed_mograph_templates or [])
        if str(template).strip()
        and (str(template) != "site_3d" or bool(recipe.allow_site_3d))
    ]
    if bool(recipe.mograph_enabled) and allowed_templates:
        usable = max(0.0, float(duration) - 0.2)
        if duration < 20.0:
            count = 1
        else:
            count = max(3, min(6, int(float(duration) // 90.0) or 1))
        count = max(
            1,
            min(
                count,
                int(usable // max(0.1, m_min)) or 1,
            ),
        )
        slot_span = usable / count
        if duration < 20.0:
            mograph_duration = min(m_max, max(m_min, 2.5))
        else:
            mograph_duration = min(
                m_max,
                max(m_min, min(4.0, slot_span - 0.25)),
            )
        if mograph_duration > slot_span:
            mograph_duration = slot_span
        for index in range(count):
            template = allowed_templates[index % len(allowed_templates)]
            if duration < 20.0:
                start = max(
                    0.1,
                    min(
                        float(duration) - mograph_duration - 0.2,
                        float(duration) * 0.55,
                    ),
                )
            else:
                slot_start = 0.1 + index * slot_span
                start = slot_start + max(
                    0.0,
                    (slot_span - mograph_duration) / 2.0,
                )
            end = min(float(duration), start + mograph_duration)
            if end <= start:
                continue
            mographs.append(
                _mograph_payload(
                    slot_id=f"mograph_{index + 1:02d}",
                    start=start,
                    end=end,
                    template=template,
                    screenshot=screenshot,
                    dock="bottom" if template == "lower_third" else "auto",
                    sync_sfx_tag="sfx:whoosh" if index == 0 else "",
                    reason=f"Full-coverage MoGraph {template}",
                )
            )
    sfx_events: list[dict[str, Any]] = [
        {
            "slot_id": str(item["slot_id"]),
            "at_sec": float(item["start_sec"]) + 0.05,
            "linked_slot_id": str(item["slot_id"]),
            "reason": f"entrada do MoGraph {item['slot_id']}",
        }
        for item in mographs
    ]
    if not sfx_events and brolls:
        sfx_events.extend(
            {
                "slot_id": str(item["slot_id"]),
                "at_sec": float(item["start_sec"]) + 0.05,
                "linked_slot_id": str(item["slot_id"]),
                "reason": f"entrada do B-roll {item['slot_id']}",
            }
            for item in brolls[:2]
        )
    sfx = _sfx_slots_with_gap(
        events=sfx_events,
        sfx_records=sfx_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
    )
    music = _music_slots(
        music_records=music_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
        split_sec=duration * 0.5,
    )
    return {
        "brolls": brolls,
        "mographs": mographs,
        "camera_fx": [],
        "sfx": sfx,
        "music": music,
    }


def _dynamic_layout_required_tags(
    record: dict[str, Any],
    vault_enum: VaultEnumCatalog,
) -> list[str]:
    allowed = _allowed_tags_for(vault_enum, ("video", "image"))
    for raw in (record.get("required_tag"), *(record.get("tags") or [])):
        tag = str(raw or "").strip()
        if tag and tag in allowed:
            return [tag]
    return []


def _dynamic_showcase_layout(
    *,
    duration: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    vault_info: dict[str, Any],
    screenshot: str,
    speech_segments: Sequence[Any] | None = None,
    blocks: Sequence[DynamicVisualBlock] | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Dynamic 4s..8s non-uniform long layout built from the visual planner."""
    videos = _vault_video_records(vault_info)
    images = _vault_image_records(vault_info)
    sfx_records = _vault_sfx_records(vault_info)
    music_records = _vault_music_records(vault_info)
    planned = (
        list(blocks)
        if blocks is not None
        else plan_dynamic_visual_blocks(
            duration,
            speech_segments or (),
            seed=seed,
        )
    )
    issues = validate_dynamic_visual_blocks(planned, duration)
    if issues:
        raise FixtureError(
            "long_dynamic_plan_invalid:" + ",".join(issues[:8])
        )
    if not videos and not images:
        raise FixtureError(
            "long_dynamic_missing_broll_pools: video=0 image=0"
        )
    brolls: list[dict[str, Any]] = []
    camera_fx: list[dict[str, Any]] = []
    mographs: list[dict[str, Any]] = []
    video_cursor = 0
    image_cursor = 0
    previous_video_id: int | None = None
    previous_image_id: int | None = None
    mograph_slot_by_block: dict[int, str] = {}
    broll_slot_by_block: dict[int, str] = {}
    for block in planned:
        if block.modality == "broll_video":
            if not videos:
                raise FixtureError(
                    "long_dynamic_missing_broll_video_pool"
                )
            record = videos[video_cursor % len(videos)]
            record_id = _record_asset_id(record)
            if len(videos) > 1 and record_id == previous_video_id:
                video_cursor += 1
                record = videos[video_cursor % len(videos)]
                record_id = _record_asset_id(record)
            video_cursor += 1
            previous_video_id = record_id
            slot_id = f"b{block.index + 1:03d}"
            broll_slot_by_block[block.index] = slot_id
            motion = DYNAMIC_BROLL_PIPELINE_MOTION.get(
                str(block.ken_burns or ""),
                "zoom_in",
            )
            brolls.append(
                _broll_payload(
                    slot_id=slot_id,
                    start=block.start_sec,
                    end=block.end_sec,
                    record=record,
                    vault_enum=vault_enum,
                    motion=motion,
                    pip_narrator=block.pip_narrator,
                    pip_corner=block.pip_corner or "top_right",
                    query=f"dynamic visual video {block.block_id}",
                    reason=(
                        f"Bloco dinâmico {block.block_id}: B-roll vídeo "
                        f"{block.ken_burns}"
                    ),
                    kind="video",
                    transition_in=block.transition_in,
                    transition_out=block.transition_out,
                )
            )
        elif block.modality == "broll_image":
            if not images:
                raise FixtureError(
                    "long_dynamic_missing_broll_image_pool"
                )
            record = images[image_cursor % len(images)]
            record_id = _record_asset_id(record)
            if len(images) > 1 and record_id == previous_image_id:
                image_cursor += 1
                record = images[image_cursor % len(images)]
                record_id = _record_asset_id(record)
            image_cursor += 1
            previous_image_id = record_id
            slot_id = f"b{block.index + 1:03d}"
            broll_slot_by_block[block.index] = slot_id
            motion = DYNAMIC_BROLL_PIPELINE_MOTION.get(
                str(block.ken_burns or ""),
                "zoom_in",
            )
            brolls.append(
                _broll_payload(
                    slot_id=slot_id,
                    start=block.start_sec,
                    end=block.end_sec,
                    record=record,
                    vault_enum=vault_enum,
                    motion=motion,
                    pip_narrator=block.pip_narrator,
                    pip_corner=block.pip_corner or "top_right",
                    query=f"dynamic visual image {block.block_id}",
                    reason=(
                        f"Bloco dinâmico {block.block_id}: B-roll imagem "
                        f"{block.ken_burns}"
                    ),
                    kind="image",
                    transition_in=block.transition_in,
                    transition_out=block.transition_out,
                )
            )
        elif block.modality == "a_roll_fx":
            if block.camera_fx:
                camera_fx.append(
                    _camera_payload(
                        slot_id=f"fx_{block.index + 1:03d}",
                        start=block.start_sec,
                        end=block.end_sec,
                        effect=block.camera_fx,
                        reason=(
                            f"Bloco dinâmico {block.block_id}: A-roll FX "
                            f"{block.camera_fx}"
                        ),
                    )
                )
        if block.has_mograph:
            assert block.mograph_start_sec is not None
            assert block.mograph_end_sec is not None
            assert block.mograph_template is not None
            mograph_slot = f"mograph_{len(mographs) + 1:02d}"
            mograph_slot_by_block[block.index] = mograph_slot
            mographs.append(
                _mograph_payload(
                    slot_id=mograph_slot,
                    start=block.mograph_start_sec,
                    end=block.mograph_end_sec,
                    template=block.mograph_template,
                    screenshot=screenshot,
                    dock=block.mograph_dock,
                    sync_sfx_tag=(
                        "sfx:whoosh"
                        if len(mographs) % 2 == 0
                        else ""
                    ),
                    reason=(
                        f"MoGraph dinâmico {block.mograph_template} em "
                        f"{block.block_id} com safe-area de legenda"
                    ),
                )
            )

    sfx_events: list[dict[str, Any]] = []
    for block in planned:
        if block.index in mograph_slot_by_block:
            mograph_start = float(block.mograph_start_sec or block.start_sec)
            sfx_events.append(
                {
                    "slot_id": mograph_slot_by_block[block.index],
                    "at_sec": mograph_start + 0.05,
                    "linked_slot_id": mograph_slot_by_block[block.index],
                    "reason": f"MoGraph {block.block_id}",
                }
            )
        elif block.index in broll_slot_by_block and block.index % 5 == 2:
            sfx_events.append(
                {
                    "slot_id": broll_slot_by_block[block.index],
                    "at_sec": block.start_sec + 0.05,
                    "linked_slot_id": broll_slot_by_block[block.index],
                    "reason": f"transição B-roll {block.block_id}",
                }
            )
    sfx_events.sort(key=lambda item: float(item["at_sec"]))
    min_gap = max(10.0, float(recipe.sfx_min_gap_sec))
    selected_events: list[dict[str, Any]] = []
    max_events = max(
        1,
        min(
            len(sfx_records),
            int(math.ceil(duration / 45.0)),
        ),
    ) if sfx_records else 0
    last_at = -1e9
    for event in sfx_events:
        at = float(event["at_sec"])
        if at < 0.0 or at > max(0.0, duration - 0.02):
            continue
        if at - last_at < min_gap - 1e-9:
            continue
        selected_events.append(event)
        last_at = at
        if len(selected_events) >= max_events:
            break
    if not selected_events and sfx_records and duration >= 4.0:
        first_mograph = next(
            (
                float(block.mograph_start_sec or block.start_sec) + 0.05
                for block in planned
                if block.has_mograph
            ),
            0.05,
        )
        if first_mograph <= max(0.0, duration - 0.02):
            selected_events.append(
                {
                    "slot_id": mograph_slot_by_block.get(0, "mograph_01"),
                    "at_sec": first_mograph,
                    "linked_slot_id": mograph_slot_by_block.get(0, "mograph_01"),
                    "reason": "entrada dinâmica",
                }
            )
    sfx = _sfx_slots_with_gap(
        events=selected_events,
        sfx_records=sfx_records[:max_events] if max_events else [],
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
    )
    music = _music_slots(
        music_records=music_records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=duration,
        split_sec=duration * 0.5,
    )
    return {
        "brolls": brolls,
        "mographs": mographs,
        "camera_fx": camera_fx,
        "sfx": sfx,
        "music": music,
        "dynamic_blocks": [block.__dict__ for block in planned],
    }


def build_showcase_edit_plan(
    *,
    edited_duration_sec: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    vault_info: dict[str, Any],
    recipe_slug: str = RECIPE_SLUG,
    screenshot_path: str = "",
    speech_segments: Sequence[Any] | None = None,
    dynamic_blocks: Sequence[DynamicVisualBlock] | None = None,
) -> EditPlan:
    """Build and fail-closed validate the deterministic 6-act EditPlan."""
    duration = float(edited_duration_sec)
    is_dynamic_format = recipe.slug == "long_dynamic_ready_16x9"
    if is_dynamic_format:
        if duration < 4.0 - 1e-9:
            raise FixtureError(
                "long_dynamic_requires_duration_min_4s: "
                f"{duration:.3f}s"
            )
    elif duration < 5.30:
        raise FixtureError(
            f"edited_duration_too_short_for_showcase: {duration:.3f}s"
        )
    screenshot = str(screenshot_path or "")
    full_cover_requested = bool(
        getattr(recipe, "broll_enabled", True)
        and (
            str(getattr(recipe, "pip_mode", "auto")) == "always"
            or float(getattr(recipe, "hide_v1", False))
            or (
                tuple(getattr(recipe, "broll_coverage_target", (0.0, 0.0)))[0]
                >= 0.99
            )
        )
    )
    if is_dynamic_format:
        layout = _dynamic_showcase_layout(
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            screenshot=screenshot,
            speech_segments=speech_segments,
            blocks=dynamic_blocks,
        )
    elif full_cover_requested:
        layout = _full_cover_showcase_layout(
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            screenshot=screenshot,
        )
    elif duration <= 15.0:
        layout = _short_showcase_layout(
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            screenshot=screenshot,
        )
    elif duration < 60.0:
        layout = _compact_showcase_layout(
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            screenshot=screenshot,
        )
    else:
        layout = _full_showcase_layout(
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            screenshot=screenshot,
        )
    plan_payload: dict[str, Any] = {
        "schema_version": 1,
        "recipe_slug": recipe_slug,
        "aspect_preset": recipe.aspect_preset,
        "edited_duration_sec": round(duration, 6),
        "brolls": layout["brolls"],
        "mographs": layout["mographs"],
        "camera_fx": layout["camera_fx"],
        "sfx": layout["sfx"],
        "music": layout["music"],
        "captions": {
            "enabled": recipe.captions_mode != "off",
            "mode": recipe.captions_mode,
            "safe_area_enforced": True,
            "style_rotation": (
                []
                if str(getattr(recipe, "caption_preset", "") or "").strip()
                else list(SHOWCASE_CAPTION_STYLE_ROTATION)
            ),
            "size_rotation": list(SHOWCASE_CAPTION_SIZE_ROTATION),
        },
    }
    plan = EditPlan.model_validate(plan_payload)
    violations = validate_edit_plan(plan, recipe, vault_enum, duration)
    if violations:
        detail = "; ".join(
            f"{item.code}@{item.field_path}: {item.message}"
            for item in violations[:8]
        )
        raise FixtureError(f"showcase_edit_plan_invalid: {detail}")
    return plan


def ensure_full_showcase_plan(
    plan: EditPlan,
    *,
    duration: float,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
) -> EditPlan:
    """Ensure a valid plan keeps the full required camera FX catalog."""
    from vf_core import validate_edit_plan as _validate
    from vf_core.edit_plan import CameraFxIntent

    required = [
        effect for effect in SHOWCASE_REQUIRED_CAMERA_FX if effect in recipe.allowed_camera_fx
    ]
    existing = [item.model_dump(mode="json") for item in plan.camera_fx]
    existing_by_effect = {str(item["effect"]): item for item in existing}
    valid_existing = (
        bool(required)
        and all(effect in existing_by_effect for effect in required)
        and all(
            float(item["end_sec"]) - float(item["start_sec"]) <= 15.0 + 1e-9
            for item in existing
        )
        and all(
            float(item["start_sec"]) >= 0.0
            and float(item["end_sec"]) <= float(duration) + 1e-9
            and float(item["end_sec"]) > float(item["start_sec"])
            for item in existing
        )
    )
    if valid_existing:
        return plan
    # Rebuild camera FX using bounded proportional slots spread across the timeline.
    cap = _camera_cap(duration)
    effects = required or list(SHOWCASE_REQUIRED_CAMERA_FX)
    margin = min(0.10, float(duration) * 0.02)
    usable = max(0.1, float(duration) - 2.0 * margin)
    gap = 0.05
    per = min(cap, max(0.05, (usable - gap * (len(effects) - 1)) / len(effects)))
    leftover = max(0.0, usable - (per * len(effects) + gap * (len(effects) - 1)))
    step_gap = gap + leftover / max(1, len(effects) + 1)
    cursor = margin + step_gap * 0.5
    slots: list[dict[str, Any]] = []
    for index, effect in enumerate(effects, start=1):
        end = min(float(duration), cursor + per)
        if end <= cursor:
            end = min(float(duration), cursor + 0.05)
        slots.append(
            _camera_payload(
                slot_id=f"fx_full_{index:02d}",
                start=cursor,
                end=end,
                effect=effect,
                reason=f"catalogo showcase {effect}",
            )
        )
        cursor = end + step_gap
    candidate = plan.model_copy(
        update={"camera_fx": [CameraFxIntent.model_validate(item) for item in slots]}
    )
    violations = _validate(candidate, recipe, vault_enum, float(duration))
    if violations:
        detail = "; ".join(
            f"{item.code}@{item.field_path}: {item.message}"
            for item in violations[:8]
        )
        raise FixtureError(f"showcase_camera_fx_plan_invalid: {detail}")
    return candidate


def build_golden_reference(video_name: str) -> GoldenReferenceSpec:
    """Golden determinístico alinhado às frases faladas do A-roll sintético."""
    return GoldenReferenceSpec(
        schema_version=1,
        video_name=video_name,
        expected_words=normalize_words(" ".join(PHRASES)),
        retake_phrases=[],
        silence_threshold_db=-42.0,
        max_residual_silence_ms=600,
        max_words_lost_conservative=0,
        max_words_lost_aggressive=2,
    )


def _serialize_media_value(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value.resolve())
    if isinstance(value, (list, tuple)):
        return [_serialize_media_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _serialize_media_value(item)
            for key, item in value.items()
        }
    return value


def _all_media_files_exist(paths: dict[str, Any]) -> bool:
    for value in paths.values():
        if isinstance(value, Path) and not value.is_file():
            return False
        if isinstance(value, (list, tuple)):
            if not all(
                isinstance(item, Path) and item.is_file() for item in value
            ):
                return False
    return True


def generate_showcase_media(
    target_dir: Path | str,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Generate/reuse deterministic synthetic 1080p media (no Vault interaction)."""
    target = Path(target_dir).expanduser().resolve()
    fixtures_dir = target / "showcase_fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    required = _media_paths(fixtures_dir)
    media_manifest = fixtures_dir / "fixture_media.json"
    if (
        not force
        and _all_media_files_exist(required)
        and media_manifest.is_file()
    ):
        try:
            stored = json.loads(media_manifest.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            stored = {}
        if (
            isinstance(stored, dict)
            and stored.get("phrases") == list(PHRASES)
            and int(stored.get("fixture_version") or 0) == FIXTURE_VERSION
        ):
            serialized = _serialize_media_value(required)
            serialized["speech_duration_sec"] = round(
                float(stored.get("speech_duration_sec") or 12.0),
                3,
            )
            return serialized
    ffmpeg = _require_tool("ffmpeg")
    work_dir = Path(tempfile.mkdtemp(prefix="vf_showcase_media_"))
    try:
        generated = _ffmpeg_media(
            ffmpeg,
            fixtures_dir=fixtures_dir,
            work_dir=work_dir,
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    speech_duration = round(
        float(generated.pop("speech_wav_duration")),
        3,
    )
    paths = _serialize_media_value(generated)
    paths["speech_duration_sec"] = speech_duration
    stored_media = {
        **paths,
        "phrases": list(PHRASES),
        "fixture_version": FIXTURE_VERSION,
    }
    _write_json_atomic(media_manifest, stored_media)
    return paths


def generate_fixtures(
    target_dir: Path | str,
    *,
    synthetic: bool = True,
    force: bool = False,
    seed_vault: bool = True,
    vault_data_dir: Path | str | None = None,
    workspace_root: Path | str | None = None,
    recipe_slug: str = RECIPE_SLUG,
    duration_hint: float | None = None,
    screenshot_path: str | None = None,
) -> dict[str, Any]:
    """Generate full showcase fixtures and return a JSON-serializable manifest."""
    target = Path(target_dir).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    workspace = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else ROOT
    )
    media = generate_showcase_media(target, force=force)
    manifest_path = target / "showcase_fixture_manifest.json"
    previous: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                previous = loaded
        except (OSError, ValueError):
            previous = {}
    vault_dir = (
        Path(vault_data_dir).expanduser().resolve()
        if vault_data_dir is not None
        else (target / "showcase_vault").resolve()
    )
    vault_info: dict[str, Any]
    if seed_vault:
        vault_info = _seed_vault(
            workspace_root=workspace,
            vault_data_dir=vault_dir,
            media=media,
            force=force or not (
                vault_dir / "broll.db"
            ).is_file(),
        )
    else:
        vault_info = dict(previous.get("vault") or {})
        vault_info.setdefault("data_dir", str(vault_dir))
        catalog_payload = previous.get("vault_catalog")
        if isinstance(catalog_payload, dict):
            vault_info.setdefault("catalog", catalog_payload)
    recipe_path = workspace / "recipes" / f"{recipe_slug}.md"
    recipe = load_recipe_spec(recipe_path)
    golden_path = target / "golden_reference.json"
    seed_plan_path = target / "showcase_edit_plan_seed.json"
    golden_info: dict[str, Any] = {"path": "", "mode": "auto_baseline"}
    if synthetic:
        golden = build_golden_reference(Path(media["a_roll"]).name)
        _write_json_atomic(golden_path, golden.model_dump(mode="json"))
        golden_info = {
            "path": str(golden_path.resolve()),
            "mode": "explicit_golden",
        }
    elif golden_path.is_file():
        golden_info = {
            "path": str(golden_path.resolve()),
            "mode": "explicit_golden",
        }
    seed_plan_info: dict[str, Any] = {"path": "", "edited_duration_sec": 0.0}
    if vault_info.get("catalog") and synthetic:
        vault_enum = VaultEnumCatalog.model_validate(vault_info["catalog"])
        audio_duration = float(media.get("speech_duration_sec") or 12.0)
        resolved_hint = float(
            duration_hint
            if duration_hint is not None
            else max(8.5, audio_duration * 0.70)
        )
        site_shot = screenshot_path or str(
            Path(media["site_screenshot"]).resolve()
        )
        plan = build_showcase_edit_plan(
            edited_duration_sec=resolved_hint,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            recipe_slug=recipe_slug,
            screenshot_path=site_shot,
        )
        _write_json_atomic(seed_plan_path, plan.model_dump(mode="json"))
        seed_plan_info = {
            "path": str(seed_plan_path.resolve()),
            "edited_duration_sec": float(plan.edited_duration_sec),
        }
    result = {
        "schema_version": 1,
        "target_dir": str(target),
        "synthetic": bool(synthetic),
        "media": media,
        "vault": vault_info,
        "vault_catalog": vault_info.get("catalog"),
        "vault_data_dir": str(vault_dir),
        "golden_reference": golden_info,
        "golden_reference_path": golden_info.get("path", ""),
        "seed_plan": seed_plan_info,
        "showcase_edit_plan_seed_path": seed_plan_info.get("path", ""),
        "manifest_path": str(manifest_path.resolve()),
    }
    _write_json_atomic(manifest_path, result)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default="TesteRapido", help="pasta alvo")
    parser.add_argument("--synthetic", action="store_true", default=True)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-vault", action="store_true")
    parser.add_argument("--recipe", default=RECIPE_SLUG)
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        result = generate_fixtures(
            args.dir,
            synthetic=True,
            force=bool(args.force),
            seed_vault=not bool(args.no_vault),
            recipe_slug=args.recipe,
        )
    except (FixtureError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
