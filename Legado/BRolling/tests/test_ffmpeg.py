"""Testes da Fase 2: normalizador FFmpeg, Ken Burns e encode de frames."""

from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from PIL import Image

import broll_factory.media.ffmpeg as ffmpeg_module
from broll_factory.media.ffmpeg import (
    EncoderUnavailableError,
    FfmpegNotFoundError,
    MediaProcessingError,
    compute_sha256,
    encode_png_stream,
    extract_middle_frame,
    image_to_ken_burns,
    list_ffmpeg_encoders,
    normalize_video,
    probe_media,
    require_binary,
    resolve_h264_encoder,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _make_video(path: Path, duration: float = 2.0, size: str = "640x360") -> Path:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={duration}:size={size}:rate=24",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return path


def _png_frames(count: int, size: tuple[int, int], rgba: bool = False) -> Iterator[bytes]:
    mode = "RGBA" if rgba else "RGB"
    color: tuple[int, ...] = (200, 30, 30, 128) if rgba else (30, 200, 30)
    for index in range(count):
        image = Image.new(mode, size, color)
        image.putpixel((0, 0), (index, 10, 20, 200) if rgba else (index, 10, 20))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        yield buffer.getvalue()


def _make_image(path: Path, size: tuple[int, int]) -> Path:
    Image.new("RGB", size, (40, 80, 160)).save(path, format="PNG")
    return path


# -- binários / encoder ----------------------------------------------------


def test_require_binary_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    with pytest.raises(FfmpegNotFoundError):
        require_binary("ffmpeg")


def test_resolve_h264_encoder() -> None:
    assert resolve_h264_encoder("libx264") == "libx264"
    assert resolve_h264_encoder("auto") in ("h264_nvenc", "libx264")
    try:
        explicit = resolve_h264_encoder("h264_nvenc")
    except EncoderUnavailableError:
        pass
    else:
        assert explicit == "h264_nvenc"


# -- probe / sha -----------------------------------------------------------


def test_probe_media_synthetic(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "in.mp4", duration=1.0)
    info = probe_media(video)
    assert info.width == 640
    assert info.height == 360
    assert info.duration_sec == pytest.approx(1.0, abs=0.3)
    assert info.fps == pytest.approx(24.0, abs=1.0)
    assert info.has_audio is False
    assert info.has_alpha is False


def test_probe_media_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        probe_media(tmp_path / "nope.mp4")


def test_compute_sha256(tmp_path: Path) -> None:
    target = tmp_path / "blob.bin"
    target.write_bytes(b"broll-factory" * 5000)
    expected = hashlib.sha256(b"broll-factory" * 5000).hexdigest()
    assert compute_sha256(target) == expected
    with pytest.raises(FileNotFoundError):
        compute_sha256(tmp_path / "missing.bin")


# -- normalize / middle frame ----------------------------------------------


def test_normalize_video(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "in.mp4", duration=1.0)
    output = tmp_path / "normalized.mp4"
    info = normalize_video(
        source, output, encoder="libx264", width=320, height=180, fps=30
    )
    assert output.exists()
    assert info.width == 320
    assert info.height == 180
    assert info.fps == pytest.approx(30.0, abs=1.5)
    assert info.has_audio is False
    assert info.has_alpha is False
    assert info.duration_sec == pytest.approx(1.0, abs=0.4)


def test_normalize_video_missing_input(tmp_path: Path) -> None:
    output = tmp_path / "out.mp4"
    with pytest.raises(FileNotFoundError):
        normalize_video(tmp_path / "missing.mp4", output)
    assert not output.exists()


def test_normalize_video_corrupt_input(tmp_path: Path) -> None:
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    output = tmp_path / "out.mp4"
    with pytest.raises(MediaProcessingError):
        normalize_video(bad, output, encoder="libx264")
    assert not output.exists()


def test_extract_middle_frame(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "in.mp4", duration=2.0)
    output = tmp_path / "thumb.png"
    result = extract_middle_frame(source, output)
    assert result == output
    assert output.exists() and output.stat().st_size > 0
    with Image.open(output) as image:
        assert image.size == (640, 360)


def test_extract_middle_frame_with_duration_skips_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _make_video(tmp_path / "in.mp4", duration=2.0)

    def failing_probe(_path: Path) -> object:
        raise AssertionError("probe_media não deveria ser chamado")

    monkeypatch.setattr(ffmpeg_module, "probe_media", failing_probe)
    output = tmp_path / "thumb.png"
    result = extract_middle_frame(source, output, duration_sec=2.0)
    assert result == output
    assert output.exists()


def test_extract_middle_frame_negative_duration_raises(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "in.mp4", duration=1.0)
    with pytest.raises(ValueError):
        extract_middle_frame(source, tmp_path / "thumb.png", duration_sec=-1.0)


def test_list_ffmpeg_encoders_cached() -> None:
    encoders = list_ffmpeg_encoders()
    assert isinstance(encoders, frozenset)
    assert "libx264" in encoders
    assert list_ffmpeg_encoders() is encoders


# -- Ken Burns -------------------------------------------------------------


def test_image_to_ken_burns(tmp_path: Path) -> None:
    image = _make_image(tmp_path / "photo.png", (1200, 800))
    output = tmp_path / "ken.mp4"
    info = image_to_ken_burns(
        image, output, duration_sec=1.0, fps=10, encoder="libx264"
    )
    assert output.exists()
    assert info.width == 1920
    assert info.height == 1080
    assert info.duration_sec == pytest.approx(1.0, abs=0.5)
    assert info.has_audio is False


def test_image_to_ken_burns_rejects_small_image(tmp_path: Path) -> None:
    image = _make_image(tmp_path / "small.png", (799, 600))
    output = tmp_path / "ken.mp4"
    with pytest.raises(ValueError):
        image_to_ken_burns(image, output, duration_sec=1.0, fps=10)
    assert not output.exists()


# -- encode_png_stream -----------------------------------------------------


def test_encode_png_stream_mp4(tmp_path: Path) -> None:
    output = tmp_path / "frames.mp4"
    info = encode_png_stream(
        _png_frames(15, (320, 180)), output, fps=15, encoder="libx264"
    )
    assert output.exists()
    assert info.width == 320
    assert info.height == 180
    assert info.has_alpha is False
    assert info.duration_sec == pytest.approx(1.0, abs=0.4)


def test_encode_png_stream_webm_alpha(tmp_path: Path) -> None:
    output = tmp_path / "frames.webm"
    info = encode_png_stream(
        _png_frames(10, (160, 90), rgba=True),
        output,
        fps=10,
        alpha=True,
        alpha_format="webm",
    )
    assert output.exists()
    assert info.width == 160
    assert info.height == 90
    assert info.has_alpha is True


def test_encode_png_stream_mov_alpha(tmp_path: Path) -> None:
    output = tmp_path / "frames.mov"
    info = encode_png_stream(
        _png_frames(5, (160, 90), rgba=True),
        output,
        fps=10,
        alpha=True,
        alpha_format="mov",
    )
    assert output.exists()
    assert info.has_alpha is True


def test_encode_png_stream_empty_raises_and_cleans(tmp_path: Path) -> None:
    output = tmp_path / "empty.mp4"
    with pytest.raises(ValueError):
        encode_png_stream(iter(()), output, fps=15)
    assert not output.exists()


def test_encode_png_stream_invalid_frame_raises_and_cleans(tmp_path: Path) -> None:
    output = tmp_path / "bad.mp4"

    def bad_frames() -> Iterator[bytes]:
        yield b"not-a-png"

    with pytest.raises(MediaProcessingError):
        encode_png_stream(bad_frames(), output, fps=10, encoder="libx264")
    assert not output.exists()
