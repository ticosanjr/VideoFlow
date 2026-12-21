"""Testes da importação em lote do Vault (``import-dir`` / ``vault-import``)."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import wave
from pathlib import Path

import pytest
from PIL import Image

from vf_vault.cli import main
from vf_vault.config import Settings
from vf_vault.db import AssetRepository

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _write_png(path: Path, color: tuple[int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (160, 90), color).save(path, format="PNG")
    return path


def _write_wav(
    path: Path,
    *,
    frequency: float = 440.0,
    duration: float = 0.6,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 48000
    frame_count = int(sample_rate * duration)
    frames = bytearray()
    for index in range(frame_count):
        value = int(
            12000.0
            * math.sin(2.0 * math.pi * frequency * index / sample_rate)
        )
        frames.extend(int(value).to_bytes(2, "little", signed=True))
        frames.extend(int(value).to_bytes(2, "little", signed=True))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(frames))
    return path


def _write_video(path: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=160x90:d=0.5:r=12",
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


def _run_cli(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> tuple[int, dict[str, object]]:
    code = main(argv)
    payload = json.loads(capsys.readouterr().out)
    return code, payload


def test_import_dir_requires_source(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, payload = _run_cli(
        capsys,
        [
            "import-dir",
            "--data-dir",
            str(tmp_path / "data"),
        ],
    )
    assert code == 2
    assert payload == {
        "ok": False,
        "error_code": "no_import_source",
    }


def test_import_dir_batch_is_idempotent_and_updates_catalog_enum(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data"
    videos = tmp_path / "videos"
    images = tmp_path / "images"
    sfx = tmp_path / "sfx"
    music = tmp_path / "music"
    _write_video(videos / "clip.mp4")
    _write_png(images / "foto.png", (40, 90, 200))
    _write_wav(sfx / "boom.wav", frequency=440.0)
    _write_wav(music / "bed.wav", frequency=220.0)
    # Ignorados: oculto, .tmp e 0 bytes.
    _write_png(images / ".oculto.png", (1, 1, 1))
    (videos / "rascunho.mp4.tmp").write_bytes(b"tmp")
    (sfx / "vazio.wav").write_bytes(b"")

    code, _payload = _run_cli(
        capsys,
        [
            "labels",
            "--create",
            "Lote Teste",
            "--slug",
            "lote-teste",
            "--json",
            "--data-dir",
            str(data_dir),
        ],
    )
    assert code == 0

    argv = [
        "import-dir",
        "--videos",
        str(videos),
        "--images",
        str(images),
        "--sfx",
        str(sfx),
        "--music",
        str(music),
        "--tags",
        "tema:lote",
        "--labels",
        "lote-teste",
        "--auto-approve",
        "--no-embed",
        "--data-dir",
        str(data_dir),
    ]
    code, payload = _run_cli(capsys, argv)
    assert code == 0
    assert payload["ok"] is True
    assert payload["imported"] == 4
    assert payload["reused"] == 0
    assert payload["errors"] == []

    code, catalog = _run_cli(
        capsys,
        ["catalog-enum", "--data-dir", str(data_dir)],
    )
    assert code == 0
    tags_by_type = catalog["tags_by_type"]
    assert isinstance(tags_by_type, dict)
    for media_type in ("video", "image", "sfx", "music"):
        assert "tema:lote" in tags_by_type[media_type]
    assert "lote-teste" in catalog["labels"]
    audio_ids = catalog["audio_ids"]
    assert isinstance(audio_ids, dict)
    assert len(audio_ids["sfx"]) == 1
    assert audio_ids["sfx"][0].endswith(":boom")
    assert len(audio_ids["music"]) == 1
    assert audio_ids["music"][0].endswith(":bed")

    repo = AssetRepository(Settings(data_dir=data_dir))
    records = repo.list_assets(limit=100)
    assert len(records) == 4
    assert {record.media_type for record in records} == {
        "video",
        "image",
        "sfx",
        "music",
    }
    assert all(record.status == "approved" for record in records)
    assert all("lote-teste" in record.labels for record in records)

    code, second = _run_cli(capsys, argv)
    assert code == 0
    assert second["ok"] is True
    assert second["imported"] == 0
    assert second["reused"] == 4
    assert second["errors"] == []
    assert len(repo.list_assets(limit=100)) == 4


def test_import_dir_corrupt_file_does_not_abort_batch(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data"
    folder = tmp_path / "mista"
    folder.mkdir()
    (folder / "broken.mp4").write_bytes(b"isto nao e um mp4")
    _write_png(folder / "a.png", (255, 0, 0))
    _write_png(folder / "b.png", (0, 255, 0))

    code, payload = _run_cli(
        capsys,
        [
            "import-dir",
            str(folder),
            "--auto-approve",
            "--no-embed",
            "--data-dir",
            str(data_dir),
        ],
    )
    assert code == 2
    assert payload["ok"] is False
    assert payload["imported"] == 2
    assert payload["reused"] == 0
    errors = payload["errors"]
    assert isinstance(errors, list) and len(errors) == 1
    assert "broken.mp4" in str(errors[0])
    repo = AssetRepository(Settings(data_dir=data_dir))
    records = repo.list_assets(limit=100)
    assert len(records) == 2
    assert {record.media_type for record in records} == {"image"}
    assert all(record.status == "approved" for record in records)


def test_import_dir_from_approved_default_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    approved = home / ".vf-studio" / "approved"
    _write_png(approved / "broll" / "foto.png", (10, 120, 220))
    _write_wav(approved / "sfx" / "boom.wav", frequency=330.0)
    _write_wav(approved / "music" / "bed.wav", frequency=110.0)
    data_dir = tmp_path / "data"
    code, payload = _run_cli(
        capsys,
        [
            "import-dir",
            "--from-approved",
            "--auto-approve",
            "--no-embed",
            "--data-dir",
            str(data_dir),
        ],
    )
    assert code == 0
    assert payload["ok"] is True
    assert payload["imported"] == 3
    assert payload["errors"] == []
    repo = AssetRepository(Settings(data_dir=data_dir))
    records = repo.list_assets(limit=100)
    assert {record.media_type for record in records} == {
        "image",
        "sfx",
        "music",
    }
