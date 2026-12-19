"""Testes da Fase 1 v0.3: schema SFX, áudio FFmpeg e sintetizador."""

from __future__ import annotations

import math
import shutil
import sqlite3
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

import broll_factory.media.audio as audio_module
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository, normalize_tag
from broll_factory.media.audio import (
    SUPPORTED_AUDIO_EXTENSIONS,
    generate_waveform_png,
    normalize_sfx,
    probe_audio,
)
from broll_factory.media.ffmpeg import MediaProcessingError, run_ffmpeg
from broll_factory.media.sfx_synth import SFX_PRESETS, synthesize_sfx

EXPECTED_PRESETS = [
    "pop",
    "whoosh",
    "click",
    "riser",
    "impact",
    "glitch",
    "typing",
    "notification",
]


# -- Settings ---------------------------------------------------------------------


def test_settings_sfx_defaults_and_ranges(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    assert settings.sfx_dir == tmp_path / "data" / "sfx"
    assert settings.sfx_target_lufs == pytest.approx(-16.0)
    assert settings.sfx_true_peak_db == pytest.approx(-1.5)
    settings.ensure_dirs()
    assert (tmp_path / "data" / "sfx").is_dir()

    with pytest.raises(ValidationError):
        Settings(sfx_target_lufs=-2.0)
    with pytest.raises(ValidationError):
        Settings(sfx_target_lufs=-40.0)
    with pytest.raises(ValidationError):
        Settings(sfx_true_peak_db=1.0)
    with pytest.raises(ValidationError):
        Settings(sfx_true_peak_db=-7.0)


# -- migração / db ------------------------------------------------------------------


LEGACY_SCHEMA = """
CREATE TABLE assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL UNIQUE,
    thumb_path TEXT,
    source_url TEXT,
    source_type TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    has_alpha INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('inbox','approved','rejected')) DEFAULT 'inbox',
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0
);
"""


def test_migration_from_legacy_v02_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(LEGACY_SCHEMA)
        conn.execute(
            "INSERT INTO assets (file_path, sha256, source_type, duration_sec, "
            "width, height, title, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(tmp_path / "old.mp4"),
                "a" * 64,
                "footage",
                5.0,
                1920,
                1080,
                "legado",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    repo = AssetRepository(db_path)
    record = repo.get_by_sha256("a" * 64)
    assert record is not None
    assert record.media_type == "video"
    assert record.description == ""
    assert record.lufs is None
    assert record.peak_db is None
    assert record.title == "legado"

    # Idempotente: abrir de novo não quebra nem duplica colunas.
    repo.init_schema()
    again = AssetRepository(db_path)
    assert again.get_asset(record.id) is not None


def test_sfx_tag_prefix_and_media_type_isolation(tmp_path: Path) -> None:
    assert normalize_tag("sfx:whoosh") == "sfx:whoosh"
    repo = AssetRepository(tmp_path / "sfx.db")
    video = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "video.mp4",
            sha256="a" * 64,
            source_type="footage",
            duration_sec=3.0,
            width=1920,
            height=1080,
        ),
        tags=["tipo:footage"],
    )
    sfx = repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "whoosh.wav",
            sha256="b" * 64,
            source_type="sfx",
            duration_sec=0.7,
            width=0,
            height=0,
            media_type="sfx",
            description="Whoosh de transição",
            lufs=-16.2,
            peak_db=-1.4,
            title="Whoosh",
        ),
        tags=["sfx:whoosh", "tipo:sfx"],
    )
    assert sfx.media_type == "sfx"
    assert sfx.description == "Whoosh de transição"
    assert sfx.lufs == pytest.approx(-16.2)
    assert sfx.peak_db == pytest.approx(-1.4)

    assert {a.id for a in repo.list_assets(media_type="video")} == {video.id}
    assert {a.id for a in repo.list_assets(media_type="sfx")} == {sfx.id}
    assert len(repo.list_assets()) == 2

    repo.set_status(sfx.id, "approved")
    found = repo.search_assets_by_text("WHOOSH")
    assert [a.id for a in found] == [sfx.id]
    found_by_desc = repo.search_assets_by_text("transição", media_type="sfx")
    assert [a.id for a in found_by_desc] == [sfx.id]
    assert repo.search_assets_by_text("whoosh", media_type="video") == []


# -- sintetizador -------------------------------------------------------------------


def test_sfx_presets_catalog() -> None:
    assert [spec.preset for spec in SFX_PRESETS] == EXPECTED_PRESETS
    for spec in SFX_PRESETS:
        assert f"sfx:{spec.preset}" in spec.tags
        assert "tipo:sfx" in spec.tags
        assert spec.duration_sec > 0


@pytest.mark.parametrize("preset", EXPECTED_PRESETS)
def test_synthesize_each_preset_wav(preset: str, tmp_path: Path) -> None:
    output = synthesize_sfx(preset, tmp_path / f"{preset}.wav")
    assert output.exists()
    with wave.open(str(output), "rb") as wav_file:
        assert wav_file.getnchannels() == 2
        assert wav_file.getsampwidth() == 2
        assert wav_file.getframerate() == 48000
        assert wav_file.getnframes() > 0
        raw = wav_file.readframes(wav_file.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16)
    peak = float(np.max(np.abs(samples.astype(np.float64)))) / 32768.0
    assert 0.5 < peak <= 0.85


def test_synthesize_unknown_preset_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        synthesize_sfx("desconhecido", tmp_path / "x.wav")


def test_synthesize_deterministic(tmp_path: Path) -> None:
    first = synthesize_sfx("glitch", tmp_path / "a.wav", seed=7)
    second = synthesize_sfx("glitch", tmp_path / "b.wav", seed=7)
    assert first.read_bytes() == second.read_bytes()


# -- áudio FFmpeg ---------------------------------------------------------------------


def test_probe_and_normalize_sfx_and_waveform(tmp_path: Path) -> None:
    source = synthesize_sfx("whoosh", tmp_path / "raw.wav")
    info = probe_audio(source)
    assert info.sample_rate == 48000
    assert info.channels == 2
    assert info.duration_sec == pytest.approx(0.7, abs=0.1)

    output = tmp_path / "normalized.wav"
    normalized = normalize_sfx(source, output)
    assert output.exists()
    assert normalized.sample_rate == 48000
    assert normalized.channels == 2
    assert normalized.duration_sec > 0.05
    assert normalized.lufs is not None
    assert -20.0 < normalized.lufs < -12.0
    assert normalized.peak_db is not None
    assert normalized.peak_db <= 0.0

    waveform = generate_waveform_png(output, tmp_path / "wave.png")
    assert waveform.exists() and waveform.stat().st_size > 0
    from PIL import Image

    with Image.open(waveform) as image:
        assert image.size == (640, 160)


def test_probe_audio_muted_video_raises(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    video = tmp_path / "muted.mp4"
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=320x180:rate=10",
            "-an",
            str(video),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0
    with pytest.raises(MediaProcessingError):
        probe_audio(video)


def test_normalize_sfx_silence_fallback(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    silence = tmp_path / "silence.wav"
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-t",
            "1",
            str(silence),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0
    output = tmp_path / "silence-normalized.wav"
    info = normalize_sfx(silence, output)
    assert output.exists()
    assert info.duration_sec > 0.05
    # Silêncio: loudnorm emite -inf -> métricas devem virar None (nunca -inf).
    assert info.lufs is None or math.isfinite(info.lufs)
    assert info.peak_db is None or math.isfinite(info.peak_db)


def test_normalize_sfx_envelope_multi_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = synthesize_sfx("whoosh", tmp_path / "raw.wav")
    calls = {"count": 0}

    def counting_run_ffmpeg(
        cmd: list[str], *, cleanup: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        calls["count"] += 1
        return run_ffmpeg(cmd, cleanup=cleanup)

    monkeypatch.setattr(audio_module, "run_ffmpeg", counting_run_ffmpeg)
    info = normalize_sfx(source, tmp_path / "normalized.wav")
    # v0.6: decode + medição linear + passe final + medição final (>= 3 passes).
    assert calls["count"] >= 3
    assert info.lufs is None or math.isfinite(info.lufs)
    assert info.peak_db is None or math.isfinite(info.peak_db)


def test_supported_audio_extensions() -> None:
    assert SUPPORTED_AUDIO_EXTENSIONS == (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac")
