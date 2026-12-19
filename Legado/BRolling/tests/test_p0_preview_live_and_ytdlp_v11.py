"""Testes da Fase 1 v0.11.0: preview real .mov, Inbox ao vivo e yt-dlp Windows."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

import broll_factory.extractors.video as video_module
from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRecord, AssetRepository
from broll_factory.media.ffmpeg import (
    build_web_preview_mp4,
    encode_png_stream,
    extract_middle_frame,
    probe_media,
)
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.jobs import JobManager
from broll_factory.pipeline.maintenance import garbage_collect
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _frame_png(
    color: tuple[int, int, int, int],
    size: tuple[int, int] = (160, 120),
    marker: int = 0,
) -> bytes:
    image = Image.new("RGBA", size, color)
    marker_x = 8 + (marker * 5) % max(1, size[0] - 36)
    marker_y = 12 + (marker * 3) % max(1, size[1] - 30)
    for x in range(marker_x, min(size[0], marker_x + 26)):
        for y in range(marker_y, min(size[1], marker_y + 18)):
            image.putpixel((x, y), (255, 255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _make_prores_mov(
    path: Path,
    *,
    frames: int = 30,
    fps: int = 30,
    size: tuple[int, int] = (160, 120),
) -> Path:
    payload = [
        _frame_png((230, 90, 50, 190), size=size, marker=index)
        for index in range(frames)
    ]
    encode_png_stream(iter(payload), path, fps=fps, alpha=True, alpha_format="mov")
    return path


def _tiny_mp4(path: Path, color: tuple[int, int, int, int]) -> Path:
    frame = _frame_png(color)
    encode_png_stream(iter([frame] * 4), path, fps=12, alpha=False)
    return path


def _setup_app(
    tmp_path: Path,
    *,
    pipeline: Any = None,
    job_manager: JobManager | None = None,
) -> tuple[Settings, AssetRepository, TestClient]:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        pipeline=cast(IngestPipeline, pipeline) if pipeline is not None else None,
        embedder=FakeEmbedder(),
        job_manager=job_manager,
    )
    return settings, repo, TestClient(app)


def _register_mov(repo: AssetRepository, mov_path: Path) -> int:
    digest = hashlib.sha256(mov_path.read_bytes()).hexdigest()
    info = probe_media(mov_path)
    record = repo.create_asset(
        AssetCreate(
            file_path=mov_path,
            sha256=digest,
            source_type="website",
            duration_sec=float(info.duration_sec),
            width=int(info.width),
            height=int(info.height),
            has_alpha=True,
            status="inbox",
            title="alpha clip",
            media_type="video",
        ),
        tags=["tipo:site3d", "uso:fullscreen"],
    )
    return int(record.id)


def _proxy_path_v2(settings: Settings, asset_id: int, sha256: str) -> Path:
    thumb_dir = Path(settings.thumb_dir or (settings.data_dir / "thumbs"))
    return thumb_dir / f"preview_v2_{asset_id}_{sha256[:12]}.mp4"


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
            "stream=codec_name,pix_fmt,profile,width,height",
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
    streams = json.loads(result.stdout).get("streams") or []
    assert streams
    stream: dict[str, Any] = streams[0]
    return stream


# -- preview web .mov/ProRes ---------------------------------------------------------


def test_preview_v2_real_prores_duration_motion_and_gc(tmp_path: Path) -> None:
    settings, repo, client = _setup_app(tmp_path)
    mov_path = _make_prores_mov(tmp_path / "alpha.mov")
    asset_id = _register_mov(repo, mov_path)
    record = repo.get_asset(asset_id)
    assert record is not None
    proxy = _proxy_path_v2(settings, asset_id, record.sha256)
    thumb_dir = proxy.parent
    old_proxy = thumb_dir / f"preview_{asset_id}_{record.sha256[:12]}.mp4"
    old_proxy.write_bytes(b"broken-old-proxy")

    preview = client.get(f"/media/{asset_id}?web_preview=1")
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("video/mp4")
    assert proxy.exists()
    stream = _ffprobe_video_stream(proxy)
    assert stream["codec_name"] == "h264"
    assert stream["pix_fmt"] == "yuv420p"
    assert str(stream["profile"]).lower() == "high"
    out_info = probe_media(proxy)
    assert out_info.duration_sec >= 0.8
    assert out_info.has_alpha is False
    assert out_info.width % 2 == 0 and out_info.height % 2 == 0
    assert out_info.width <= 1280 and out_info.height <= 720

    middle = tmp_path / "middle.png"
    extract_middle_frame(proxy, middle, duration_sec=float(out_info.duration_sec))
    image = Image.open(middle).convert("RGB")
    pixels = list(image.getdata())
    brightness = [sum(pixel) / 3.0 for pixel in pixels]
    assert max(brightness) > 80
    assert max(brightness) - min(brightness) > 30
    assert sum(brightness) / len(brightness) > 20

    master = client.get(f"/media/{asset_id}")
    assert master.status_code == 200
    assert master.headers["content-type"].startswith("video/quicktime")

    report = garbage_collect(settings, repo, dry_run=True)
    orphan_resolved = {
        str(Path(item).resolve()) for item in report.orphan_thumb_files
    }
    assert str(old_proxy.resolve()) in orphan_resolved
    assert str(proxy.resolve()) not in orphan_resolved
    garbage_collect(settings, repo, dry_run=False)
    assert not old_proxy.exists()
    assert proxy.exists()


def test_web_preview_error_returns_no_store(tmp_path: Path) -> None:
    settings, repo, client = _setup_app(tmp_path)
    corrupt = tmp_path / "corrupt.mov"
    corrupt.write_bytes(b"not a real video")
    digest = hashlib.sha256(corrupt.read_bytes()).hexdigest()
    record = repo.create_asset(
        AssetCreate(
            file_path=corrupt,
            sha256=digest,
            source_type="website",
            duration_sec=1.0,
            width=320,
            height=180,
            has_alpha=True,
            status="inbox",
            title="corrupt",
            media_type="video",
        )
    )
    response = client.get(f"/media/{record.id}?web_preview=1")
    assert response.status_code == 500
    assert response.headers.get("cache-control") == "no-store"
    assert not _proxy_path_v2(settings, int(record.id), digest).exists()


def test_build_web_preview_portrait_alpha_even_dimensions(tmp_path: Path) -> None:
    portrait = _make_prores_mov(
        tmp_path / "portrait.mov", frames=3, fps=3, size=(720, 1280)
    )
    output = tmp_path / "portrait.mp4"
    build_web_preview_mp4(
        portrait, output, has_alpha=True, max_width=1280, max_height=720
    )
    info = probe_media(output)
    assert info.width % 2 == 0 and info.height % 2 == 0
    assert info.width <= 1280 and info.height <= 720
    assert info.height > info.width
    assert info.duration_sec >= 0.5


# -- E2E Playwright: reprodução contínua e Inbox ao vivo -----------------------------


@contextmanager
def _running_server(app: FastAPI) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    healthy = False
    while time.time() < deadline:
        try:
            with httpx.Client(timeout=1.0) as client:
                if client.get(base + "/api/health").status_code == 200:
                    healthy = True
                    break
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    try:
        if not healthy:
            raise RuntimeError("servidor E2E não subiu em 10s")
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_chromium_plays_prores_preview_continuously(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(settings, repo, engine, embedder=FakeEmbedder())
    mov_path = _make_prores_mov(tmp_path / "alpha.mov")
    _register_mov(repo, mov_path)
    console_errors: list[str] = []

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})

            def _on_console(message: object) -> None:
                text = getattr(message, "text", "")
                mtype = getattr(message, "type", "")
                if mtype == "error" and "favicon" not in str(text):
                    console_errors.append(str(text))

            page.on("console", _on_console)
            page.on("pageerror", lambda exc: console_errors.append(str(exc)))
            page.goto(base + "/")
            page.wait_for_function(
                "() => { const v = document.querySelector('#queue video');"
                " return Boolean(v && v.readyState >= 1 && v.videoWidth > 0); }",
                timeout=30000,
            )
            page.evaluate(
                "() => { const v = document.querySelector('#queue video');"
                " v.muted = true; v.loop = false;"
                " const p = v.play(); if (p && p.catch) { p.catch(function () {}); } }"
            )
            page.wait_for_function(
                "() => { const v = document.querySelector('#queue video');"
                " return Boolean(v && v.currentTime > 0.25); }",
                timeout=10000,
            )
            stats = page.evaluate(
                """() => {
                  const v = document.querySelector('#queue video');
                  const c = document.createElement('canvas');
                  c.width = 160; c.height = 120;
                  const ctx = c.getContext('2d');
                  ctx.drawImage(v, 0, 0, c.width, c.height);
                  const data = ctx.getImageData(0, 0, c.width, c.height).data;
                  let min = 255, max = 0, sum = 0, nonBlack = 0;
                  const total = data.length / 4;
                  for (let i = 0; i < data.length; i += 4) {
                    const lum = (data[i] + data[i + 1] + data[i + 2]) / 3;
                    if (lum < min) { min = lum; }
                    if (lum > max) { max = lum; }
                    sum += lum;
                    if (data[i] + data[i + 1] + data[i + 2] > 60) { nonBlack += 1; }
                  }
                  return {
                    min: min, max: max, avg: sum / total,
                    nonBlack: nonBlack, total: total,
                    currentTime: v.currentTime, duration: v.duration
                  };
                }"""
            )
            assert float(stats["currentTime"]) > 0.25
            assert float(stats["duration"]) >= 0.8
            assert float(stats["max"]) > 60
            assert float(stats["max"]) - float(stats["min"]) > 25
            assert float(stats["avg"]) > 15
            assert int(stats["nonBlack"]) > 100
        finally:
            browser.close()
    assert console_errors == []


class _SlowLivePipeline:
    def __init__(
        self,
        settings: Settings,
        repo: AssetRepository,
        media_files: list[Path],
        delay: float = 0.8,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.media_files = media_files
        self.delay = delay
        self._counter = 0
        self._lock = threading.Lock()

    def ingest_url(self, url: str, **kwargs: object) -> list[AssetRecord]:
        _ = kwargs
        time.sleep(self.delay)
        with self._lock:
            index = self._counter
            self._counter += 1
        media_path = self.media_files[index]
        digest = hashlib.sha256(media_path.read_bytes()).hexdigest()
        record = self.repo.create_asset(
            AssetCreate(
                file_path=media_path,
                sha256=digest,
                source_url=url,
                source_type="website",
                duration_sec=0.33,
                width=160,
                height=120,
                status="inbox",
                title=f"live {index}",
                media_type="video",
            ),
            tags=["tipo:footage", "uso:fullscreen"],
        )
        return [record]


def test_inbox_updates_live_during_running_job(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    media_files = [
        _tiny_mp4(tmp_path / "live-1.mp4", (220, 50, 50, 255)),
        _tiny_mp4(tmp_path / "live-2.mp4", (50, 90, 220, 255)),
    ]
    fake_pipeline = _SlowLivePipeline(settings, repo, media_files, delay=0.8)
    manager = JobManager(cast(IngestPipeline, fake_pipeline), max_workers=1)
    app = create_app(
        settings,
        repo,
        engine,
        pipeline=cast(IngestPipeline, fake_pipeline),
        embedder=FakeEmbedder(),
        job_manager=manager,
    )
    console_errors: list[str] = []

    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})

            def _on_console(message: object) -> None:
                text = getattr(message, "text", "")
                mtype = getattr(message, "type", "")
                if mtype == "error" and "favicon" not in str(text):
                    console_errors.append(str(text))

            page.on("console", _on_console)
            page.on("pageerror", lambda exc: console_errors.append(str(exc)))
            page.goto(base + "/")
            page.locator('[data-tab="ingest"]').click()
            page.locator("#ingest-urls").fill(
                "https://example.com/live-1\nhttps://example.com/live-2"
            )
            page.locator("#ingest-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('#queue .card').length >= 1"
                " && document.querySelector('#badge-inbox-count')"
                ".textContent.trim() === '1'",
                timeout=8000,
            )
            running = manager.list_jobs(limit=1)[0]
            assert running.status == "running"
            assert len(running.created_ids) == 1
            assert running.completed < 2
            page.wait_for_function(
                "() => document.querySelectorAll('#queue .card').length >= 2",
                timeout=10000,
            )
            deadline = time.time() + 10.0
            final = manager.list_jobs(limit=1)[0]
            while time.time() < deadline:
                final = manager.list_jobs(limit=1)[0]
                if final.status == "completed":
                    break
                time.sleep(0.05)
            assert final.status == "completed"
            assert len(final.created_ids) == 2
            assert final.errors == []
        finally:
            browser.close()
    assert console_errors == []


# -- yt-dlp Windows ------------------------------------------------------------------


def test_build_ytdlp_auth_args_autodetect_runtime_and_remote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_which(name: str) -> str | None:
        if name == "deno":
            return "/usr/bin/deno"
        return None

    monkeypatch.setattr(shutil, "which", fake_which)
    args = video_module.build_ytdlp_auth_args(remote_components="ejs:github")
    assert "--js-runtimes" in args
    assert args[args.index("--js-runtimes") + 1] == "deno"
    assert "--remote-components" in args
    assert args[args.index("--remote-components") + 1] == "ejs:github"
    no_remote = video_module.build_ytdlp_auth_args(remote_components="")
    assert "--remote-components" not in no_remote

    def fake_which_node(name: str) -> str | None:
        if name == "node":
            return "/usr/bin/node"
        return None

    monkeypatch.setattr(shutil, "which", fake_which_node)
    node_args = video_module.build_ytdlp_auth_args()
    assert node_args[node_args.index("--js-runtimes") + 1] == "node"


def test_download_video_section_remote_components_template_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    dl_dir = tmp_path / "dl"
    real_file = dl_dir / "suIHOhNhgao.mp4"

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        real_file.parent.mkdir(parents=True, exist_ok=True)
        real_file.write_bytes(b"real-video-payload-1234")
        (dl_dir / "suIHOhNhgao.mp4.part").write_bytes(b"partial" * 100)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout="C:\\Users\\user\\AppData\\Local\\Temp\\suIHOhNhgao [suIHOhNhgao].mp4\n",
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = video_module.download_video_section(
        "https://www.youtube.com/watch?v=suIHOhNhgao", dl_dir
    )
    assert result == real_file
    cmd = cast(list[str], captured["cmd"])
    assert "--remote-components" in cmd
    assert cmd[cmd.index("--remote-components") + 1] == "ejs:github"
    output_index = cmd.index("-o")
    assert cmd[output_index + 1] == str(dl_dir / "%(id)s.%(ext)s")
    kwargs = cast(dict[str, object], captured["kwargs"])
    env = cast(dict[str, str], kwargs["env"])
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PYTHONUTF8"] == "1"

    captured.clear()
    opt_dir = tmp_path / "dl2"
    opt_file = opt_dir / "opt.mp4"

    def fake_run_opt(
        cmd: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        opt_file.parent.mkdir(parents=True, exist_ok=True)
        opt_file.write_bytes(b"opt-out-video")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{opt_file}\n", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run_opt)
    opt_out = video_module.download_video_section(
        "https://www.youtube.com/watch?v=suIHOhNhgao",
        opt_dir,
        remote_components="",
    )
    assert opt_out == opt_file
    cmd_opt_out = cast(list[str], captured["cmd"])
    assert "--remote-components" not in cmd_opt_out


def test_download_audio_section_template_fallback_and_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    dl_dir = tmp_path / "audio-dl"
    real_file = dl_dir / "abc123.wav"

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        real_file.parent.mkdir(parents=True, exist_ok=True)
        real_file.write_bytes(b"RIFF" + b"x" * 64)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout="C:\\Temp\\nao-existe.wav\n",
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = video_module.download_audio_section(
        "https://example.com/track", dl_dir, remote_components="ejs:github"
    )
    assert result == real_file
    cmd = cast(list[str], captured["cmd"])
    assert "--remote-components" in cmd
    output_index = cmd.index("-o")
    assert cmd[output_index + 1] == str(dl_dir / "%(id)s.%(ext)s")
    kwargs = cast(dict[str, object], captured["kwargs"])
    env = cast(dict[str, str], kwargs["env"])
    assert env["PYTHONUTF8"] == "1"
    assert env["PYTHONIOENCODING"] == "utf-8"
