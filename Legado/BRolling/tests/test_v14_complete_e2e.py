"""Testes completos v0.14.0: MCP/CLI, layout, DnD, templates, roteiro e qualidade."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, cast

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder, FakePipeline
from fastapi import FastAPI
from PIL import Image

import broll_factory.cli as cli_module
from broll_factory.api.server import create_app
from broll_factory.cli import main as cli_main
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    MediaType,
)
from broll_factory.mcp_server import (
    call_guarded,
    configure_mcp,
    generate_broll_from_image,
    generate_card_variants,
    list_related_tags,
    mcp,
    search_videos,
)
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.pipeline.music import MusicIngestPipeline
from broll_factory.pipeline.sfx import SfxIngestPipeline
from broll_factory.render.wallpapers import WallpaperConfig
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

STATIC_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "broll_factory"
    / "api"
    / "static"
)

Status = Literal["inbox", "approved", "rejected"]

_THUMB_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _make_app(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, FastAPI]:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        pipeline=cast(IngestPipeline, FakePipeline(repo)),
        embedder=FakeEmbedder(),
    )
    return settings, repo, app


def _configure_mcp_real(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, SemanticSearchEngine, IngestPipeline]:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    repo.init_schema()
    embedder = FakeEmbedder()
    engine = SemanticSearchEngine(repo, embedder)
    pipeline = IngestPipeline(settings, repo, embedder)
    configure_mcp(
        settings=settings,
        repo=repo,
        search_engine=engine,
        pipeline=pipeline,
        embedder=embedder,
        sfx_pipeline=SfxIngestPipeline(settings, repo, embedder),
        music_pipeline=MusicIngestPipeline(settings, repo, embedder),
    )
    return settings, repo, engine, pipeline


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


def _write_video(path: Path, color: str = "blue") -> Path:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=320x180:d=0.4:r=24",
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


def _write_png(
    path: Path,
    color: tuple[int, int, int] = (200, 60, 20),
    size: tuple[int, int] = (160, 90),
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="PNG")
    return path


def _write_wav(path: Path, frames: int = 1600) -> Path:
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * frames)
    return path


def _register_asset(
    repo: AssetRepository,
    path: Path,
    name: str,
    *,
    media_type: MediaType = "video",
    title: str = "",
    description: str = "",
    status: Status = "inbox",
    tags: Sequence[str] = (),
    labels: Sequence[str] = (),
    source_url: str | None = None,
    thumb_path: Path | None = None,
) -> AssetRecord:
    resolved_thumb = thumb_path
    if resolved_thumb is None:
        resolved_thumb = path.with_name(path.stem + "-thumb.png")
        _write_png(resolved_thumb, (210, 80, 30))
    return repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=hashlib.sha256((name + str(path)).encode()).hexdigest(),
            thumb_path=resolved_thumb,
            source_url=source_url,
            source_type="test",
            duration_sec=1.0 if media_type in ("video", "sfx", "music") else 0.0,
            width=320 if media_type == "video" else 0,
            height=180 if media_type == "video" else 0,
            media_type=media_type,
            status=status,
            title=title or name,
            description=description,
            tags=list(tags),
            labels=list(labels),
        )
    )


def _wait_until(
    predicate: Any,
    timeout: float = 15.0,
    message: str = "timeout",
) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(0.15)
    raise AssertionError(message)


def test_mcp_v14_tools_search_related_variants_and_image_params(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings_obj, repo, engine, pipeline = _configure_mcp_real(tmp_path)
    repo.create_label("Canal V14", slug="canal-v14")
    repo.create_label("Sub V14", slug="sub-v14", parent_slug="canal-v14")

    video_one = _register_asset(
        repo,
        _write_video(tmp_path / "video-one.mp4", "red"),
        "video-one",
        title="red video one",
        status="approved",
        tags=["tema:ia", "ent:openai"],
        labels=["canal-v14"],
    )
    video_two = _register_asset(
        repo,
        _write_video(tmp_path / "video-two.mp4", "red"),
        "video-two",
        title="red video two",
        status="approved",
        tags=["tema:ia", "fmt:mp4"],
        labels=["sub-v14"],
    )
    inbox_video = _register_asset(
        repo,
        _write_video(tmp_path / "video-inbox.mp4", "red"),
        "video-inbox",
        title="red inbox",
        status="inbox",
        tags=["tema:ia", "ent:openai"],
    )
    image = _register_asset(
        repo,
        _write_png(tmp_path / "image-v14.png", (220, 20, 20)),
        "image-v14",
        media_type="image",
        title="red image",
        status="approved",
        tags=["tema:ia", "tipo:image"],
    )
    sfx = _register_asset(
        repo,
        _write_wav(tmp_path / "sfx-v14.wav"),
        "sfx-v14",
        media_type="sfx",
        title="whoosh",
        status="approved",
        tags=["tema:ia", "sfx:pop"],
    )
    for record in (video_one, video_two, inbox_video, image, sfx):
        engine.index_asset(int(record.id))

    names = {tool.name for tool in asyncio.run(mcp.list_tools())}
    assert {"search_videos", "list_related_tags", "generate_card_variants"} <= names

    video_hits = search_videos("red", min_score=0.0, limit=10)
    assert {int(str(hit["id"])) for hit in video_hits} == {
        int(video_one.id),
        int(video_two.id),
    }
    assert all(hit["media_type"] == "video" for hit in video_hits)
    assert all(hit["status"] == "approved" for hit in video_hits)
    assert call_guarded(search_videos, "")["error_code"] == "validation_error"

    related = list_related_tags("video", current_tags=["tema:ia"])
    assert {str(item["tag"]) for item in related} == {
        "ent:openai",
        "fmt:mp4",
    }
    assert all(item["media_type"] == "video" for item in related)
    assert list_related_tags("video", current_tags=["tema:ia"], limit=0) == []
    invalid_media = call_guarded(list_related_tags, "invalido")
    assert invalid_media["ok"] is False
    assert invalid_media["error_code"] == "validation_error"
    invalid_limit = call_guarded(list_related_tags, "video", limit=-1)
    assert invalid_limit["ok"] is False
    assert invalid_limit["error_code"] == "validation_error"

    variants = call_guarded(
        generate_card_variants,
        "stat",
        {"label": "Usuários", "value": 10, "delta_direction": "up"},
        count=2,
        randomize=True,
        duration_sec=0.3,
        fps=24,
        extra_tags=["tema:variantes-v14"],
        labels=["canal-v14"],
        auto_approve=False,
    )
    assert isinstance(variants, list)
    variant_list = cast(list[dict[str, object]], variants)
    assert len(variant_list) == 2
    assert len({str(item["id"]) for item in variant_list}) == 2
    assert len({str(item["file_path"]) for item in variant_list}) == 2
    for item in variant_list:
        assert item["media_type"] == "video"
        assert item["labels"] == ["canal-v14"]
        assert "tema:variantes-v14" in cast(list[str], item["tags"])
        assert Path(str(item["file_path"])).exists()
    too_many = call_guarded(
        generate_card_variants,
        "stat",
        {"label": "X", "value": 1},
        count=99,
    )
    assert too_many["ok"] is False
    assert too_many["error_code"] == "validation_error"

    captured: dict[str, object] = {}

    def _fake_pipeline_broll(
        image_asset_id: int, **kwargs: object
    ) -> dict[str, object]:
        captured["image_asset_id"] = image_asset_id
        captured.update(kwargs)
        return {
            "id": 999,
            "media_type": "video",
            "title": "fake 3d",
            "file_path": str(tmp_path / "fake-3d.mp4"),
            "tags": ["tema:broll"],
            "status": "approved",
        }

    monkeypatch.setattr(
        pipeline, "generate_broll_from_image", _fake_pipeline_broll
    )
    converted = call_guarded(
        generate_broll_from_image,
        int(image.id),
        motion="zoom_in",
        duration_sec=0.5,
        animation_mode="3d_orbit",
        wallpaper={"mode": "preset", "preset": "sunset_warm"},
        alpha=True,
        easing="ease_in_out_cubic",
        extra_tags=["tema:broll"],
    )
    assert converted["id"] == 999
    assert captured["image_asset_id"] == int(image.id)
    assert captured["animation_mode"] == "3d_orbit"
    assert captured["alpha"] is True
    assert captured["easing"] == "ease_in_out_cubic"
    wallpaper_arg = captured["wallpaper"]
    assert isinstance(wallpaper_arg, WallpaperConfig)
    assert wallpaper_arg.mode == "preset"
    assert wallpaper_arg.preset == "sunset_warm"
    assert "tema:broll" in cast(list[str], captured["extra_tags"])
    invalid_mode = call_guarded(
        generate_broll_from_image,
        int(image.id),
        animation_mode="invalido",
    )
    assert invalid_mode["ok"] is False
    assert invalid_mode["error_code"] == "validation_error"


class _CapturingImagePipeline:
    last: _CapturingImagePipeline | None = None

    def __init__(
        self,
        settings: Settings,
        repo: AssetRepository,
        embedder: object = None,
    ) -> None:
        _ = embedder
        self.settings = settings
        self.repo = repo
        self.calls: dict[str, object] = {}
        _CapturingImagePipeline.last = self

    def ingest_image_file(
        self,
        image_path: Path,
        *,
        title: str = "",
        description: str = "",
        source_url: str | None = None,
        extra_tags: Sequence[str] = (),
        labels: Sequence[str] = (),
        auto_approve: bool = False,
        generate_broll: bool = False,
        motion: str = "zoom_in",
        duration_sec: float = 5.0,
        look_effect: str = "none",
        transition_effect: str = "none",
        parent_asset_id: int | None = None,
    ) -> list[AssetRecord]:
        _ = (
            description,
            source_url,
            extra_tags,
            labels,
            auto_approve,
            motion,
            duration_sec,
            look_effect,
            transition_effect,
            parent_asset_id,
        )
        self.calls["ingest"] = {
            "path": str(image_path),
            "title": title,
            "generate_broll": generate_broll,
        }
        record = self.repo.create_asset(
            AssetCreate(
                file_path=Path(image_path),
                sha256=hashlib.sha256(Path(image_path).read_bytes()).hexdigest(),
                source_type="image",
                media_type="image",
                status="inbox",
                title=title or "Imagem CLI",
                duration_sec=0.0,
                width=160,
                height=90,
            )
        )
        return [record]

    def generate_broll_from_image(
        self, image_asset_id: int, **kwargs: object
    ) -> AssetRecord:
        self.calls["broll"] = {"image_asset_id": image_asset_id, **kwargs}
        record = self.repo.get_asset(int(image_asset_id))
        assert record is not None
        return record


def test_cli_v14_ingest_image_conversion_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data-cli-image"
    source = _write_png(tmp_path / "foto-cli-v14.png")
    _CapturingImagePipeline.last = None
    monkeypatch.setattr(cli_module, "IngestPipeline", _CapturingImagePipeline)
    code = cli_main(
        [
            "ingest-image",
            str(source),
            "--title",
            "Imagem Flags",
            "--generate-broll",
            "--animation-mode",
            "3d_orbit",
            "--wallpaper-preset",
            "sunset_warm",
            "--alpha",
            "--duration",
            "0.5",
            "--no-embed",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["media_type"] == "image"
    instance = _CapturingImagePipeline.last
    assert instance is not None
    ingest_call = cast(dict[str, object], instance.calls["ingest"])
    assert ingest_call["generate_broll"] is False
    broll_call = cast(dict[str, object], instance.calls["broll"])
    assert broll_call["animation_mode"] == "3d_orbit"
    assert broll_call["alpha"] is True
    wallpaper = broll_call["wallpaper"]
    assert isinstance(wallpaper, WallpaperConfig)
    assert wallpaper.mode == "preset"
    assert wallpaper.preset == "sunset_warm"


def test_cli_v14_card_variants_creates_distinct_assets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data-cli-card"
    payload = json.dumps(
        {"label": "Usuários ativos", "value": 1234, "delta_direction": "up"}
    )
    code = cli_main(
        [
            "card",
            "stat",
            "--payload-json",
            payload,
            "--variants",
            "3",
            "--duration",
            "0.3",
            "--fps",
            "24",
            "--no-embed",
            "--json",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert code == 0
    records = cast(list[dict[str, object]], json.loads(capsys.readouterr().out))
    assert len(records) == 3
    assert len({str(item["id"]) for item in records}) == 3
    assert len({str(item["file_path"]) for item in records}) == 3
    for item in records:
        assert item["media_type"] == "video"
        assert "tipo:stat" in cast(list[str], item["tags"])
        assert Path(str(item["file_path"])).exists()
    invalid = cli_main(
        [
            "card",
            "stat",
            "--payload-json",
            payload,
            "--variants",
            "9",
            "--no-embed",
            "--data-dir",
            str(data_dir),
        ]
    )
    assert invalid == 2
    capsys.readouterr()


def test_v14_complete_e2e_playwright(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    static_text = ""
    for name in (
        "index.html",
        "styles.css",
        "app.js",
        "curation_ui.js",
        "ui_helpers.js",
        "html_templates.js",
        "card_studio.js",
    ):
        static_text += (STATIC_DIR / name).read_text(encoding="utf-8")
    for name in (
        "app.js",
        "curation_ui.js",
        "ui_helpers.js",
        "html_templates.js",
        "card_studio.js",
    ):
        assert "innerHTML" not in (STATIC_DIR / name).read_text(encoding="utf-8")
    lowered_static = static_text.casefold()
    for marker in ("https://cdn", "unpkg", "jsdelivr", "fonts.googleapis"):
        assert marker not in lowered_static
    assert "v0.14.0" in (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    settings, repo, app = _make_app(tmp_path)
    assert settings.templates_dir is not None
    repo.create_label("Canal V14", slug="canal-v14")
    repo.create_label("Sub V14", slug="sub-v14", parent_slug="canal-v14")

    inbox_one = _register_asset(
        repo,
        _write_video(tmp_path / "inbox-one.mp4", "red"),
        "inbox-one-v14",
        title="Inbox A v14",
        description="Descrição A",
        source_url="https://example.com/inbox-a",
        status="inbox",
        tags=["tema:origem", "ent:ana"],
    )
    inbox_two = _register_asset(
        repo,
        _write_video(tmp_path / "inbox-two.mp4", "blue"),
        "inbox-two-v14",
        title="Inbox B v14",
        description="Descrição B",
        source_url="https://example.com/inbox-b",
        status="inbox",
        tags=["tema:destino"],
    )
    approved_video = _register_asset(
        repo,
        _write_video(tmp_path / "approved-video.mp4", "green"),
        "approved-video-v14",
        title="Aprovado Sub v14",
        status="approved",
        tags=["tema:video"],
        labels=["sub-v14"],
    )
    _register_asset(
        repo,
        _write_png(tmp_path / "approved-image.png", (30, 140, 200)),
        "approved-image-v14",
        media_type="image",
        title="Aprovado Imagem v14",
        status="approved",
        tags=["tipo:image"],
        labels=["canal-v14"],
    )
    _register_asset(
        repo,
        _write_wav(tmp_path / "approved-sfx.wav"),
        "approved-sfx-v14",
        media_type="sfx",
        title="Aprovado SFX v14",
        status="approved",
        tags=["sfx:pop"],
    )
    _register_asset(
        repo,
        _write_wav(tmp_path / "approved-music.wav"),
        "approved-music-v14",
        media_type="music",
        title="Aprovado Música v14",
        status="approved",
        tags=["music:tech"],
    )
    repo.create_html_template(
        "Template V14 E2E",
        slug="tpl-v14-e2e",
        description="Template inline e schema v14",
        html_content=(
            "<div><h1>{{titulo}}</h1>"
            '<p data-slot="subtitulo"></p></div>'
        ),
        sample_data={"titulo": "Olá V14"},
        tags=["tipo:template", "tema:ui"],
        labels=["sub-v14"],
        templates_dir=settings.templates_dir,
    )

    errors: list[str] = []
    preview_bodies: list[dict[str, object]] = []
    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 950})
            page.route(
                "**/api/templates/*/thumb*",
                lambda route: route.fulfill(
                    status=200,
                    content_type="image/png",
                    body=_THUMB_PNG,
                ),
            )

            def _capture_preview(route: Any) -> None:
                raw = route.request.post_data
                if raw:
                    try:
                        parsed = json.loads(str(raw))
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, dict):
                        preview_bodies.append(cast(dict[str, object], parsed))
                route.fulfill(
                    status=200,
                    content_type="image/png",
                    body=_THUMB_PNG,
                )

            page.route(
                "**/api/templates/tpl-v14-e2e/preview", _capture_preview
            )
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "response",
                lambda response: errors.append(
                    f"http {response.status} {response.url}"
                )
                if response.status >= 400
                else None,
            )
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )
            page.goto(base + "/")
            card_one = page.locator(f'.card[data-asset-id="{inbox_one.id}"]')
            card_two = page.locator(f'.card[data-asset-id="{inbox_two.id}"]')
            card_one.wait_for(timeout=15000)
            card_two.wait_for(timeout=10000)

            # Curadoria em 2+ colunas em 1440px, sem inspetor lateral.
            assert page.locator("#inbox-inspector").count() == 0
            boxes = page.locator("#queue .card").evaluate_all(
                "els => els.map(e => {"
                " const r = e.getBoundingClientRect();"
                " return {x: r.x, y: r.y, width: r.width}; })"
            )
            assert len(boxes) >= 2
            assert abs(float(boxes[0]["y"]) - float(boxes[1]["y"])) < 5.0
            assert float(boxes[0]["x"]) != float(boxes[1]["x"])

            page.wait_for_function(
                """() => {
                    const cards = Array.from(document.querySelectorAll(
                        '.asset-card-v13'
                    ));
                    if (cards.length < 2) { return false; }
                    const buttons = cards.flatMap(
                        card => Array.from(card.querySelectorAll('button'))
                    );
                    return buttons.length > 0
                        && buttons.every(btn => btn.querySelector('svg.ui-icon'))
                        && buttons.every(btn => btn.getAttribute('data-tooltip'));
                }""",
                timeout=15000,
            )
            assert (
                page.locator(
                    f'.card[data-asset-id="{inbox_one.id}"] .badge svg.ui-icon'
                ).count()
                >= 1
            )

            # Copiar/colar tags pela UI atualiza o card destino e preserva metadados.
            card_one.get_by_role("button", name="Copiar tags").click()
            clipboard = page.evaluate("() => window.__BrollTagClipboard")
            assert clipboard is not None
            assert clipboard["sourceId"] == int(inbox_one.id)
            card_two.get_by_role("button", name="Colar: Mesclar").click()
            _wait_until(
                lambda: {"tema:origem", "ent:ana"}
                <= set(repo.get_asset(int(inbox_two.id)).tags or []),  # type: ignore[union-attr]
                message="colar tags não atualizou o card destino",
            )
            updated_two = repo.get_asset(int(inbox_two.id))
            assert updated_two is not None
            assert updated_two.title == "Inbox B v14"
            assert updated_two.source_url == "https://example.com/inbox-b"

            # Arrastar card para sublink de Label/Sublabel na sidebar.
            sidebar_sub = page.locator(
                '#sidebar-collection-labels '
                '.sidebar-sublink[data-label-slug="sub-v14"]'
            )
            sidebar_sub.wait_for(timeout=10000)
            assert sidebar_sub.get_attribute("data-depth") == "1"
            page.evaluate(
                """({sourceId}) => {
                    const source = document.querySelector(
                        '.card[data-asset-id="' + sourceId + '"]'
                    );
                    const target = document.querySelector(
                        '#sidebar-collection-labels '
                        + '.sidebar-sublink[data-label-slug="sub-v14"]'
                    );
                    const dt = new DataTransfer();
                    const opts = {
                        bubbles: true, cancelable: true, dataTransfer: dt
                    };
                    source.dispatchEvent(new DragEvent('dragstart', opts));
                    target.dispatchEvent(new DragEvent('drop', opts));
                }""",
                {"sourceId": int(inbox_one.id)},
            )
            _wait_until(
                lambda: "sub-v14"
                in (repo.get_asset(int(inbox_one.id)).labels or []),  # type: ignore[union-attr]
                message="drop no sublink não atribuiu a label",
            )

            # Clicar no sublink filtra a Collection pela Label/Sublabel.
            sidebar_sub = page.locator(
                '#sidebar-collection-labels '
                '.sidebar-sublink[data-label-slug="sub-v14"]'
            )
            sidebar_sub.click()
            page.wait_for_function(
                "() => document.getElementById('tab-gallery')"
                ".classList.contains('active')",
                timeout=10000,
            )
            page.locator(
                f'.gallery-card[data-asset-id="{approved_video.id}"]'
            ).wait_for(timeout=15000)
            assert page.evaluate(
                "() => window.__BrollApp.state.galleryLabels"
            ) == ["sub-v14"]

            page.locator("#gallery-clear-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('.gallery-card').length >= 4",
                timeout=15000,
            )

            # 5 classes/abas em Collection, incluindo Templates & Overlays HTML.
            type_values = page.locator(".gallery-type-tab").evaluate_all(
                "els => els.map(el => el.getAttribute('data-gallery-type'))"
            )
            assert type_values == [
                "",
                "video",
                "image",
                "sfx",
                "music",
                "template",
            ]
            page.locator(
                '.gallery-type-tab[data-gallery-type="template"]'
            ).click()
            template_card = page.locator(
                '.template-collection-card'
                '[data-template-slug="tpl-v14-e2e"]'
            )
            template_card.wait_for(timeout=15000)
            thumb = template_card.locator("img.template-card-thumb")
            assert thumb.count() == 1
            assert "/api/templates/tpl-v14-e2e/thumb" in (
                thumb.get_attribute("src") or ""
            )
            page.wait_for_function(
                "() => { const img = document.querySelector("
                "'.template-collection-card[data-template-slug=\"tpl-v14-e2e\"] "
                "img.template-card-thumb');"
                " return Boolean(img && img.complete && img.naturalWidth > 0); }",
                timeout=10000,
            )

            # Abrir no editor e regressão do schemaFields no preview.
            template_card.get_by_role(
                "button", name="Abrir no Editor de Templates"
            ).click()
            page.wait_for_function(
                "() => document.getElementById('tab-ingest')"
                ".classList.contains('active') && document.querySelector("
                "'#tab-ingest .subtab-btn[data-subtab=\"templates\"]')"
                ".classList.contains('active')",
                timeout=10000,
            )
            _wait_until(
                lambda: page.locator("#tpl-name").input_value()
                == "Template V14 E2E",
                timeout=10000,
                message="editor de template não abriu o template da Collection",
            )
            schema_input = page.locator(
                '#tpl-schema-fields input[data-tpl-schema-field="titulo"]'
            )
            schema_input.wait_for(timeout=10000)
            schema_input.fill("Valor Schema V14")
            deadline = time.time() + 15.0
            schema_sent = False
            while time.time() < deadline:
                page.wait_for_timeout(100)
                for body in preview_bodies:
                    sample = body.get("sample_data")
                    if (
                        isinstance(sample, dict)
                        and sample.get("titulo") == "Valor Schema V14"
                    ):
                        schema_sent = True
                        break
                if schema_sent:
                    break
            assert schema_sent, preview_bodies

            # Tooltip '?' clicável e fechável com Escape.
            help_tip = page.locator("#tab-ingest .help-tip").first
            help_tip.scroll_into_view_if_needed()
            page.wait_for_timeout(200)
            help_tip.click()
            popover = page.locator(".help-popover")
            expect(popover).to_be_visible(timeout=5000)
            assert popover.inner_text().strip()
            page.keyboard.press("Escape")
            expect(popover).to_be_hidden(timeout=5000)

            page.locator('[data-tab="script"]').click()
            assert "FCPXML" not in page.locator("#tab-script").inner_text()
            assert errors == [], errors
        finally:
            browser.close()
