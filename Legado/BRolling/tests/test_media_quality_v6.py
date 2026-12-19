"""Testes da Fase 2 v0.6: blur_bg, EXIF, Ken Burns, envelope/ganho linear SFX."""

from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageOps

from broll_factory.media.audio import (
    analyze_sfx_envelope,
    is_rejected_sfx,
    is_speech_blocked,
    is_vocal_title,
    normalize_sfx,
)
from broll_factory.media.ffmpeg import (
    KenBurnsMotion,
    image_to_ken_burns,
    normalize_video,
    probe_media,
)
from broll_factory.media.quality import compute_dhash, evaluate_frame_quality

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _ffmpeg_ok(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-y", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr


def _make_color_video(path: Path, size: str = "360x640", duration: float = 1.0) -> Path:
    _ffmpeg_ok(
        [
            "-f",
            "lavfi",
            "-i",
            f"color=c=red:s={size}:d={duration}:r=24",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ]
    )
    return path


def _pixel_at(
    video: Path, tmp_path: Path, xy: tuple[int, int], when: float = 0.5
) -> tuple[int, ...]:
    frame = tmp_path / f"frame-{xy[0]}-{xy[1]}.png"
    _ffmpeg_ok(
        ["-ss", str(when), "-i", str(video), "-frames:v", "1", str(frame)]
    )
    with Image.open(frame) as image:
        pixel = image.convert("RGB").getpixel(xy)
    assert isinstance(pixel, tuple)
    return pixel


def _write_wav(path: Path, samples: np.ndarray, sample_rate: int = 48000) -> Path:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())
    return path


def _tone(seconds: float, amplitude: float, freq: float = 440.0, sr: int = 48000) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / float(sr)
    return amplitude * np.sin(2 * np.pi * freq * t)


def _silence(seconds: float, sr: int = 48000) -> np.ndarray:
    return np.zeros(int(seconds * sr), dtype=np.float64)


def _make_gradient_image(path: Path, size: tuple[int, int] = (1200, 800)) -> Path:
    width, height = size
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = (
        np.arange(width, dtype=np.uint16) * 255 // max(1, width - 1)
    ).astype(np.uint8)
    arr[:, :, 1] = (
        np.arange(height, dtype=np.uint16)[:, None] * 255 // max(1, height - 1)
    ).astype(np.uint8)
    arr[:, :, 2] = 128
    Image.fromarray(arr).save(path, format="PNG")
    return path


def _make_exif_image(path: Path) -> Path:
    width, height = 600, 1000
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[:, :, 0] = (
        np.arange(height, dtype=np.uint16)[:, None] * 255 // (height - 1)
    ).astype(np.uint8)
    arr[:, :, 1] = (
        np.arange(width, dtype=np.uint16)[None, :] * 255 // (width - 1)
    ).astype(np.uint8)
    arr[:, :, 2] = 90
    image = Image.fromarray(arr)
    exif = Image.Exif()
    exif[274] = 6  # Orientation: rotacionar 90° a partir da stored orientation
    image.save(path, format="JPEG", quality=92, exif=exif.tobytes())
    return path


# -- blur_bg / pad --------------------------------------------------------------------


def test_normalize_video_auto_blur_bg_no_black_bars(tmp_path: Path) -> None:
    source = _make_color_video(tmp_path / "vertical.mp4")
    output = tmp_path / "auto.mp4"
    info = normalize_video(source, output, encoder="libx264", fit_mode="auto")
    assert (info.width, info.height) == (1920, 1080)
    pixel = _pixel_at(output, tmp_path, (10, 540))
    assert pixel != (0, 0, 0)
    assert sum(pixel) > 30


def test_normalize_video_pad_keeps_black_bars(tmp_path: Path) -> None:
    source = _make_color_video(tmp_path / "vertical.mp4")
    output = tmp_path / "pad.mp4"
    normalize_video(source, output, encoder="libx264", fit_mode="pad")
    pixel = _pixel_at(output, tmp_path, (10, 540))
    assert max(pixel) <= 8


def test_normalize_video_invalid_fit_mode(tmp_path: Path) -> None:
    source = _make_color_video(tmp_path / "vertical.mp4", duration=0.5)
    with pytest.raises(ValueError):
        normalize_video(
            source,
            tmp_path / "out.mp4",
            encoder="libx264",
            fit_mode="banana",  # type: ignore[arg-type]
        )


# -- EXIF ------------------------------------------------------------------------------


def test_exif_transpose_in_quality(tmp_path: Path) -> None:
    stored = _make_exif_image(tmp_path / "photo.jpg")
    reference = tmp_path / "photo-transposed.png"
    with Image.open(stored) as image:
        ImageOps.exif_transpose(image).save(reference, format="PNG")
    assert compute_dhash(stored) == compute_dhash(reference)
    quality_stored = evaluate_frame_quality(stored)
    quality_ref = evaluate_frame_quality(reference)
    assert quality_stored.dhash == quality_ref.dhash
    assert quality_stored.mean_luma == pytest.approx(quality_ref.mean_luma, abs=1.0)


def test_exif_transpose_in_ken_burns(tmp_path: Path) -> None:
    stored = _make_exif_image(tmp_path / "photo.jpg")
    output = tmp_path / "ken.mp4"
    info = image_to_ken_burns(
        stored,
        output,
        duration_sec=0.5,
        fps=10,
        min_width=800,
        encoder="libx264",
    )
    assert output.exists()
    assert (info.width, info.height) == (1920, 1080)


# -- Ken Burns motions -----------------------------------------------------------------


@pytest.mark.parametrize(
    "motion",
    ["zoom_in", "zoom_out", "pan_left", "pan_right", "diagonal_kb"],
)
def test_ken_burns_all_motions(tmp_path: Path, motion: KenBurnsMotion) -> None:
    image = _make_gradient_image(tmp_path / "photo.png")
    output = tmp_path / f"{motion}.mp4"
    info = image_to_ken_burns(
        image,
        output,
        duration_sec=0.5,
        fps=10,
        encoder="libx264",
        motion=motion,
    )
    assert output.exists()
    probe = probe_media(output)
    assert (probe.width, probe.height) == (1920, 1080)
    assert info.duration_sec == pytest.approx(0.5, abs=0.4)


def test_ken_burns_invalid_motion(tmp_path: Path) -> None:
    image = _make_gradient_image(tmp_path / "photo.png")
    with pytest.raises(ValueError):
        image_to_ken_burns(
            image,
            tmp_path / "out.mp4",
            duration_sec=0.5,
            fps=10,
            motion="spin",  # type: ignore[arg-type]
        )


# -- envelope + normalize_sfx ----------------------------------------------------------


def test_analyze_sfx_envelope_leading_silence(tmp_path: Path) -> None:
    samples = np.concatenate([_silence(0.3), _tone(0.5, 0.5)])
    wav_path = _write_wav(tmp_path / "envelope.wav", samples)
    leading, peak_offset = analyze_sfx_envelope(wav_path)
    assert leading == pytest.approx(0.3, abs=0.02)
    assert 0.0 <= peak_offset <= 0.08


def test_analyze_sfx_envelope_silence(tmp_path: Path) -> None:
    wav_path = _write_wav(tmp_path / "silence.wav", _silence(0.5))
    assert analyze_sfx_envelope(wav_path) == (0.0, 0.0)


def test_normalize_sfx_short_linear_gain(tmp_path: Path) -> None:
    samples = np.concatenate([_silence(0.05), _tone(0.75, 0.1)])
    source = _write_wav(tmp_path / "short.wav", samples)
    output = tmp_path / "short-normalized.wav"
    info = normalize_sfx(source, output)
    assert output.exists()
    assert info.peak_offset_sec >= 0.0
    assert info.lufs is not None
    assert info.peak_db is not None and info.peak_db <= 0.0
    assert info.duration_sec == pytest.approx(0.785, abs=0.15)


def test_normalize_sfx_long_burst_trim_around_peak(tmp_path: Path) -> None:
    sr = 48000
    samples = _tone(8.0, 0.05)
    burst_start = int(3.0 * sr)
    burst_len = int(0.2 * sr)
    samples[burst_start : burst_start + burst_len] = _tone(0.2, 0.9)
    source = _write_wav(tmp_path / "long.wav", samples, sr)
    output = tmp_path / "long-normalized.wav"
    info = normalize_sfx(source, output, burst_trim_sec=2.5)
    assert output.exists()
    assert info.duration_sec <= 2.6
    assert info.duration_sec == pytest.approx(2.5, abs=0.2)
    assert info.peak_offset_sec >= 0.0


def test_normalize_sfx_silence_returns_zero_peak_offset(tmp_path: Path) -> None:
    source = _write_wav(tmp_path / "silence.wav", _silence(1.0))
    output = tmp_path / "silence-normalized.wav"
    info = normalize_sfx(source, output)
    assert output.exists()
    assert info.peak_offset_sec == 0.0
    assert info.lufs is None
    assert info.peak_db is None


# -- filtros de conteúdo -----------------------------------------------------------------


def test_content_filters() -> None:
    assert is_speech_blocked("Pronunciation practice en-US")
    assert is_speech_blocked("title", "spoken word recording")
    assert not is_speech_blocked("whoosh transition")
    assert is_rejected_sfx("summer pack vol 1")
    assert is_rejected_sfx("ambient loop 120bpm")
    assert not is_rejected_sfx("whoosh")
    assert is_vocal_title("Lo-Fi Chill (feat. Vocalist)")
    assert is_vocal_title("Singing Bowl Remix")
    assert not is_vocal_title("Chill Instrumental Beats")
