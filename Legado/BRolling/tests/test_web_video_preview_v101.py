"""Testes da Fase 1 v0.10.1: proxy de preview web para .mov/ProRes."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeEmbedder
from fastapi.testclient import TestClient
from PIL import Image

import broll_factory.api.server as server_module
from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.media.ffmpeg import (
    WEB_NATIVE_VIDEO_SUFFIXES,
    build_web_preview_mp4,
    encode_png_stream,
    probe_media,
)
from broll_factory.pipeline.maintenance import garbage_collect
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _png_frame(
    size: tuple[int, int] = (160, 120),
    color: tuple[int, int, int, int] = (220, 40, 60, 150),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _make_prores_mov(
    path: Path,
    *,
    size: tuple[int, int] = (160, 120),
    frames: int = 12,
    fps: int = 12,
) -> Path:
    frame = _png_frame(size=size)
    encode_png_stream(
        iter([frame] * frames),
        path,
        fps=fps,
        alpha=True,
        alpha_format="mov",
    )
    return path


def _ffprobe_video_stream(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    assert ffprobe is not None
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,pix_fmt,width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    streams = payload.get("streams") or []
    assert streams
    stream: dict[str, Any] = streams[0]
    return stream


def _setup_app(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, TestClient]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        embedder=FakeEmbedder(),
    )
    return settings, repo, TestClient(app)


def _register_mov(
    repo: AssetRepository,
    path: Path,
    *,
    has_alpha: bool = True,
    title: str = "alpha clip",
) -> int:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=digest,
            source_type="video",
            duration_sec=1.0,
            width=160,
            height=120,
            has_alpha=has_alpha,
            status="inbox",
            title=title,
            media_type="video",
        ),
        tags=["tipo:footage"],
    )
    return int(record.id)


def _proxy_path(settings: Settings, record_id: int, sha256: str) -> Path:
    thumb_dir = Path(settings.thumb_dir or (settings.data_dir / "thumbs"))
    return thumb_dir / f"preview_v2_{record_id}_{sha256[:12]}.mp4"


def test_build_web_preview_mp4_validation_and_atomic(tmp_path: Path) -> None:
    mov_path = _make_prores_mov(tmp_path / "alpha.mov")
    with pytest.raises(FileNotFoundError):
        build_web_preview_mp4(tmp_path / "nao-existe.mov", tmp_path / "x.mp4")
    with pytest.raises(ValueError):
        build_web_preview_mp4(mov_path, tmp_path / "x.mp4", max_width=0)
    with pytest.raises(ValueError):
        build_web_preview_mp4(mov_path, tmp_path / "x.mp4", max_height=-1)

    output = tmp_path / "out" / "preview.mp4"
    built = build_web_preview_mp4(
        mov_path, output, has_alpha=True, max_width=100, max_height=100
    )
    assert built == output
    assert output.exists()
    assert list(output.parent.glob("*.tmp.*")) == []
    stream = _ffprobe_video_stream(output)
    assert stream["codec_name"] == "h264"
    assert stream["pix_fmt"] == "yuv420p"
    assert int(stream["width"]) % 2 == 0
    assert int(stream["height"]) % 2 == 0
    assert int(stream["width"]) <= 100
    assert int(stream["height"]) <= 100
    info = probe_media(output)
    assert info.has_alpha is False
    assert info.has_audio is False

    # Retrato também mantém dimensões pares e proporção sem upscale.
    portrait = _make_prores_mov(tmp_path / "portrait.mov", size=(180, 320))
    portrait_out = tmp_path / "portrait.mp4"
    build_web_preview_mp4(
        portrait, portrait_out, has_alpha=True, max_width=1280, max_height=720
    )
    portrait_stream = _ffprobe_video_stream(portrait_out)
    assert int(portrait_stream["width"]) == 180
    assert int(portrait_stream["height"]) == 320


def test_media_master_and_web_preview_proxy(tmp_path: Path) -> None:
    settings, repo, client = _setup_app(tmp_path)
    mov_path = _make_prores_mov(tmp_path / "alpha.mov")
    original_bytes = mov_path.read_bytes()
    asset_id = _register_mov(repo, mov_path)
    record = repo.get_asset(asset_id)
    assert record is not None
    proxy = _proxy_path(settings, asset_id, record.sha256)
    assert not proxy.exists()

    master = client.get(f"/media/{asset_id}")
    assert master.status_code == 200
    assert master.headers["content-type"].startswith("video/quicktime")
    assert master.content == original_bytes
    assert mov_path.exists()

    preview = client.get(f"/media/{asset_id}?web_preview=1")
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("video/mp4")
    assert preview.content == proxy.read_bytes()
    assert proxy.exists()
    stream = _ffprobe_video_stream(proxy)
    assert stream["codec_name"] == "h264"
    assert stream["pix_fmt"] == "yuv420p"
    assert int(stream["width"]) <= 1280
    assert int(stream["height"]) <= 720
    assert int(stream["width"]) % 2 == 0
    assert int(stream["height"]) % 2 == 0
    info = probe_media(proxy)
    assert info.duration_sec > 0
    assert info.has_alpha is False
    assert mov_path.read_bytes() == original_bytes


def test_web_preview_cache_reuse_and_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, repo, client = _setup_app(tmp_path)
    mov_path = _make_prores_mov(tmp_path / "alpha.mov")
    asset_id = _register_mov(repo, mov_path)
    record = repo.get_asset(asset_id)
    assert record is not None
    proxy = _proxy_path(settings, asset_id, record.sha256)

    first = client.get(f"/media/{asset_id}?web_preview=1")
    assert first.status_code == 200
    assert proxy.exists()

    def _forbidden(*args: object, **kwargs: object) -> Path:
        raise AssertionError("cache deveria evitar novo transcode")

    monkeypatch.setattr(server_module, "build_web_preview_mp4", _forbidden)
    second = client.get(f"/media/{asset_id}?web_preview=1")
    assert second.status_code == 200
    assert second.content == first.content

    ranged = client.get(
        f"/media/{asset_id}?web_preview=1",
        headers={"Range": "bytes=0-1023"},
    )
    assert ranged.status_code == 206
    assert len(ranged.content) == 1024
    assert ranged.headers["content-range"].startswith("bytes 0-1023/")


def test_web_preview_missing_master_returns_404(tmp_path: Path) -> None:
    _settings, repo, client = _setup_app(tmp_path)
    missing_path = tmp_path / "sumiu.mov"
    missing_path.write_bytes(b"fake-mov")
    asset_id = _register_mov(repo, missing_path)
    missing_path.unlink()
    response = client.get(f"/media/{asset_id}?web_preview=1")
    assert response.status_code == 404


def test_web_preview_native_mp4_fast_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, repo, client = _setup_app(tmp_path)
    mp4_path = tmp_path / "native.mp4"
    encode_png_stream(
        iter([_png_frame(color=(30, 90, 160, 255))] * 6),
        mp4_path,
        fps=12,
        alpha=False,
    )
    asset_id = _register_mov(repo, mp4_path, has_alpha=False)
    record = repo.get_asset(asset_id)
    assert record is not None
    proxy = _proxy_path(settings, asset_id, record.sha256)

    def _forbidden(*args: object, **kwargs: object) -> Path:
        raise AssertionError("mp4 nativo não deve passar por transcode")

    monkeypatch.setattr(server_module, "build_web_preview_mp4", _forbidden)
    response = client.get(f"/media/{asset_id}?web_preview=1")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("video/mp4")
    assert not proxy.exists()
    assert ".mp4" in WEB_NATIVE_VIDEO_SUFFIXES


def test_garbage_collect_preserves_active_proxy_and_cleans_orphans(
    tmp_path: Path,
) -> None:
    settings, repo, client = _setup_app(tmp_path)
    assert settings.thumb_dir is not None
    thumb_dir = Path(settings.thumb_dir)
    mov_path = _make_prores_mov(tmp_path / "alpha.mov")
    asset_id = _register_mov(repo, mov_path)
    record = repo.get_asset(asset_id)
    assert record is not None
    proxy = _proxy_path(settings, asset_id, record.sha256)
    assert client.get(f"/media/{asset_id}?web_preview=1").status_code == 200
    assert proxy.exists()

    orphan = thumb_dir / "preview_999_abcdef123456.mp4"
    orphan.write_bytes(b"orphan-proxy")

    report = garbage_collect(settings, repo, dry_run=True)
    orphan_strings = {str(Path(item).resolve()) for item in report.orphan_thumb_files}
    assert str(proxy.resolve()) not in orphan_strings
    assert str(orphan.resolve()) in orphan_strings

    applied = garbage_collect(settings, repo, dry_run=False)
    assert applied.dry_run is False
    assert proxy.exists()
    assert not orphan.exists()

    deleted = client.delete(f"/api/assets/{asset_id}?delete_file=true")
    assert deleted.status_code == 200
    assert not proxy.exists()
    assert not mov_path.exists()


def test_delete_and_reject_remove_proxies(tmp_path: Path) -> None:
    settings, repo, client = _setup_app(tmp_path)
    assert settings.thumb_dir is not None
    thumb_dir = Path(settings.thumb_dir)

    reject_path = tmp_path / "reject.mov"
    reject_path.write_bytes(b"reject-movie")
    reject_id = _register_mov(repo, reject_path, title="reject")
    reject_record = repo.get_asset(reject_id)
    assert reject_record is not None
    reject_proxy = _proxy_path(settings, reject_id, reject_record.sha256)
    reject_proxy.write_bytes(b"proxy-reject")
    response = client.post(f"/api/assets/{reject_id}/reject?delete_file=true")
    assert response.status_code == 200
    assert not reject_proxy.exists()
    assert not reject_path.exists()

    batch_path = tmp_path / "batch.mov"
    batch_path.write_bytes(b"batch-movie")
    batch_id = _register_mov(repo, batch_path, title="batch")
    batch_record = repo.get_asset(batch_id)
    assert batch_record is not None
    batch_proxy = _proxy_path(settings, batch_id, batch_record.sha256)
    batch_proxy.write_bytes(b"proxy-batch")
    batch_response = client.post(
        "/api/assets/batch-status",
        json={
            "asset_ids": [batch_id],
            "status": "rejected",
            "delete_files": True,
        },
    )
    assert batch_response.status_code == 200
    assert not batch_proxy.exists()
    assert not batch_path.exists()

    delete_path = tmp_path / "delete.mov"
    delete_path.write_bytes(b"delete-movie")
    delete_id = _register_mov(repo, delete_path, title="delete")
    delete_record = repo.get_asset(delete_id)
    assert delete_record is not None
    delete_proxy = _proxy_path(settings, delete_id, delete_record.sha256)
    delete_proxy.write_bytes(b"proxy-delete")
    delete_response = client.delete(f"/api/assets/{delete_id}?delete_file=true")
    assert delete_response.status_code == 200
    assert not delete_proxy.exists()
    assert not delete_path.exists()
    assert thumb_dir.exists()


def test_concurrent_web_preview_transcodes_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, repo, client = _setup_app(tmp_path)
    mov_path = _make_prores_mov(tmp_path / "alpha.mov")
    asset_id = _register_mov(repo, mov_path)
    record = repo.get_asset(asset_id)
    assert record is not None
    proxy = _proxy_path(settings, asset_id, record.sha256)
    assert not proxy.exists()

    original_build = build_web_preview_mp4
    calls = {"count": 0}
    lock = threading.Lock()

    def counting_build(*args: Any, **kwargs: Any) -> Path:
        with lock:
            calls["count"] += 1
        return original_build(*args, **kwargs)

    monkeypatch.setattr(server_module, "build_web_preview_mp4", counting_build)
    barrier = threading.Barrier(2)
    results: list[tuple[int, str]] = []
    results_lock = threading.Lock()

    def worker() -> None:
        local_client = TestClient(client.app)
        barrier.wait(timeout=10)
        response = local_client.get(f"/media/{asset_id}?web_preview=1")
        with results_lock:
            results.append((response.status_code, response.headers["content-type"]))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert len(results) == 2
    assert all(code == 200 for code, _ctype in results)
    assert all(ctype.startswith("video/mp4") for _code, ctype in results)
    assert calls["count"] == 1
    assert proxy.exists()
