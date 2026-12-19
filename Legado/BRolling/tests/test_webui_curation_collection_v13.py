"""Testes E2E da Fase 5 v0.13: Curadoria, Collection, Preferências, YouTube e Roteiro."""

from __future__ import annotations

import hashlib
import json
import shutil
import socket
import subprocess
import threading
import time
import wave
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import uvicorn
from conftest import FakeEmbedder
from fastapi import FastAPI
from PIL import Image

import broll_factory.api.server as server_module
from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    AssetStatus,
    MediaType,
)
from broll_factory.extractors.video import DiscoveredVideo
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


def _make_app(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, FastAPI]:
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
    return settings, repo, app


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
            f"color=c={color}:s=640x360:d=0.5:r=24",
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


def _write_png(path: Path, color: tuple[int, int, int] = (30, 120, 200)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (160, 90), color).save(path, format="PNG")
    return path


def _write_wav(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 1600)
    return path


def _register_asset(
    repo: AssetRepository,
    path: Path,
    name: str,
    *,
    media_type: str = "video",
    title: str = "",
    status: str = "inbox",
    tags: list[str] | None = None,
    labels: list[str] | None = None,
    source_url: str | None = None,
    description: str = "",
) -> int:
    thumb = path.with_suffix("").with_name(path.stem + "-thumb.png")
    _write_png(thumb, (200, 60, 20))
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=hashlib.sha256((name + str(path)).encode()).hexdigest(),
            thumb_path=thumb,
            source_url=source_url,
            source_type="test",
            duration_sec=0.5 if media_type in ("video", "sfx", "music") else 0.0,
            width=640 if media_type == "video" else 0,
            height=360 if media_type == "video" else 0,
            media_type=cast(MediaType, media_type),
            status=cast(AssetStatus, status),
            title=title or name,
            description=description,
            tags=list(tags or []),
            labels=list(labels or []),
        )
    )
    return int(record.id)


def _wait_repo_asset(
    repo: AssetRepository, asset_id: int, timeout: float = 10.0
) -> AssetRecord:
    deadline = time.time() + timeout
    while time.time() < deadline:
        record = repo.get_asset(asset_id)
        if record is not None:
            return record
        time.sleep(0.1)
    raise AssertionError(f"asset {asset_id} não encontrado")


def _wait_until(
    predicate: Callable[[], bool],
    timeout: float = 20.0,
    message: str = "timeout",
) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(0.15)
    raise AssertionError(message)


def test_curation_collection_preferences_v13_e2e(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    _settings, repo, app = _make_app(tmp_path)
    repo.create_label("Canal Paula", slug="canal-paula")
    repo.create_label(
        "IA Notícias", slug="ia-noticias", parent_slug="canal-paula"
    )

    target_id = _register_asset(
        repo,
        _write_video(tmp_path / "alvo.mp4", "green"),
        "alvo",
        title="Alvo Curadoria",
        description="Descrição alvo",
        source_url="https://example.com/alvo",
        tags=["tema:alvo"],
    )
    source_id = _register_asset(
        repo,
        _write_video(tmp_path / "fonte.mp4", "red"),
        "fonte",
        title="Fonte Curadoria",
        description="Descrição fonte",
        source_url="https://example.com/fonte",
        tags=["ent:openai", "tema:origem"],
    )
    reject_id = _register_asset(
        repo,
        _write_video(tmp_path / "rejeitar.mp4", "yellow"),
        "rejeitar",
        title="Rejeitar Curadoria",
        tags=["tema:lixo"],
    )
    approved_video_id = _register_asset(
        repo,
        _write_video(tmp_path / "aprovado.mp4", "blue"),
        "aprovado-video",
        title="Vídeo Aprovado Skydive",
        status="approved",
        tags=["tema:video"],
        labels=["ia-noticias"],
    )
    approved_image_id = _register_asset(
        repo,
        _write_png(tmp_path / "imagem.png", (200, 40, 40)),
        "aprovado-image",
        media_type="image",
        title="Imagem Aprovada Skydive",
        status="approved",
        tags=["tipo:image"],
        labels=["ia-noticias"],
        source_url="https://example.com/imagem-origem",
    )
    _register_asset(
        repo,
        _write_wav(tmp_path / "sfx.wav"),
        "aprovado-sfx",
        media_type="sfx",
        title="SFX Aprovado Pop",
        status="approved",
        tags=["sfx:pop"],
    )
    _register_asset(
        repo,
        _write_wav(tmp_path / "music.wav"),
        "aprovado-music",
        media_type="music",
        title="Música Aprovada Tech",
        status="approved",
        tags=["music:tech"],
    )
    reject_path = Path(_wait_repo_asset(repo, reject_id).file_path)

    errors: list[str] = []
    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950})
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )
            page.goto(base + "/")
            source_card = page.locator(f'.card[data-asset-id="{source_id}"]')
            source_card.wait_for(timeout=15000)

            # Curadoria: preview inline, sem botão Visualizar.
            assert page.locator("#queue button", has_text="Visualizar").count() == 0
            video = source_card.locator("video")
            assert video.count() == 1
            assert video.evaluate("node => node.controls") is True
            assert "web_preview=1" in (video.get_attribute("src") or "")
            assert video.get_attribute("poster") is not None

            details = source_card.locator("details.card-details")
            assert details.count() == 1
            details.locator("summary").click()
            assert details.evaluate("node => node.open") is True
            details.locator("summary").click()
            assert details.evaluate("node => node.open") is False

            # Painel rápido de tags sugeridas.
            source_card.get_by_role(
                "button", name="Tags sugeridas"
            ).click()
            option = source_card.locator(
                '.tag-quick-panel .tag-quick-option[data-tag="tema:alvo"]'
            )
            option.wait_for(timeout=10000)
            option.click()
            _wait_until(
                lambda: "tema:alvo"
                in (_wait_repo_asset(repo, source_id).tags or []),
                message="tag tema:alvo não aplicada via painel rápido",
            )
            source_tags = set(_wait_repo_asset(repo, source_id).tags or [])

            # Propagar tags: Mesclar e Substituir preservando metadados.
            source_card.get_by_role(
                "button", name="→ Próx. Mesclar"
            ).click()
            _wait_until(
                lambda: source_tags <= set(_wait_repo_asset(repo, target_id).tags or []),
                message="merge de tags não aplicado ao próximo",
            )
            merged = _wait_repo_asset(repo, target_id)
            assert merged.title == "Alvo Curadoria"
            assert merged.description == "Descrição alvo"
            assert merged.source_url == "https://example.com/alvo"
            assert "tema:alvo" in merged.tags

            page.wait_for_timeout(250)
            source_card = page.locator(f'.card[data-asset-id="{source_id}"]')
            source_card.get_by_role(
                "button", name="→ Próx. Substituir"
            ).click()
            _wait_until(
                lambda: set(_wait_repo_asset(repo, target_id).tags or [])
                == source_tags,
                message="replace de tags não aplicado ao próximo",
            )
            replaced = _wait_repo_asset(repo, target_id)
            assert replaced.title == "Alvo Curadoria"
            assert replaced.description == "Descrição alvo"
            assert replaced.source_url == "https://example.com/alvo"

            # Último item da fila: toast informativo claro, sem erro.
            page.wait_for_timeout(250)
            target_card = page.locator(f'.card[data-asset-id="{target_id}"]')
            target_card.get_by_role(
                "button", name="→ Próx. Mesclar"
            ).click()
            expect(page.locator("#toast")).to_contain_text(
                "Não há próximo item na fila.", timeout=5000
            )

            # Rejeitar na Curadoria apaga do banco e do disco.
            reject_card = page.locator(f'.card[data-asset-id="{reject_id}"]')
            reject_card.get_by_role(
                "button", name="Rejeitar (D)"
            ).click()
            page.wait_for_selector(".card.exiting-reject", timeout=5000)
            _wait_until(
                lambda: repo.get_asset(reject_id) is None,
                timeout=10.0,
                message="asset rejeitado não foi removido do banco",
            )
            assert not reject_path.exists()
            with httpx.Client(timeout=5.0) as client:
                logs_resp = client.get(
                    base + "/api/logs",
                    params={"q": "asset_rejected_deleted"},
                )
                assert logs_resp.status_code == 200
                events = [
                    item for item in logs_resp.json()
                    if item.get("event") == "asset_rejected_deleted"
                ]
                assert events
                assert events[0]["details"]["asset_id"] == reject_id
                approved_resp = client.get(
                    base + "/api/assets", params={"status": "approved"}
                )
                assert reject_id not in {
                    item["id"] for item in approved_resp.json()
                }

            # Collection: sublinks de Labels/Sublabels + busca preservada.
            page.locator('[data-tab="gallery"]').click()
            page.locator(".gallery-card").first.wait_for(timeout=15000)
            tree_item = page.locator(
                '#gallery-label-tree .label-tree-item'
                '[data-label-slug="ia-noticias"]'
            )
            tree_item.wait_for(timeout=10000)
            assert page.locator(
                '#gallery-label-tree .label-tree-children'
                ' .label-tree-item[data-label-slug="ia-noticias"]'
            ).count() == 1
            tree_item.click()
            page.wait_for_function(
                "() => document.querySelectorAll('.gallery-card').length === 2",
                timeout=10000,
            )

            page.locator("#gallery-q").fill("Skydive")
            page.wait_for_function(
                "() => document.querySelectorAll('.gallery-card').length === 2",
                timeout=10000,
            )
            gallery_requests: list[str] = []
            page.on(
                "request",
                lambda req: gallery_requests.append(req.url)
                if "/api/assets?" in req.url
                else None,
            )
            page.locator(
                '.gallery-type-tab[data-gallery-type="image"]'
            ).click()
            page.wait_for_function(
                "() => document.querySelectorAll('.gallery-card').length === 1",
                timeout=10000,
            )
            assert page.locator("#gallery-q").input_value() == "Skydive"
            assert page.locator("#gallery-media-type").input_value() == "image"
            assert page.locator(
                '#gallery-label-tree .label-tree-item.active'
                '[data-label-slug="ia-noticias"]'
            ).count() == 1
            assert gallery_requests
            last_gallery_url = gallery_requests[-1]
            assert "media_type=image" in last_gallery_url
            assert "q=Skydive" in last_gallery_url
            assert "labels=ia-noticias" in last_gallery_url
            image_card = page.locator(
                f'.gallery-card[data-asset-id="{approved_image_id}"]'
            )
            assert image_card.locator("img.gallery-image").count() == 1
            assert image_card.locator(
                "button", has_text="Visualizar"
            ).count() == 0
            assert image_card.locator("details.card-details").count() == 1

            # Collection: propagar tags para selecionado (Substituir).
            page.locator("#gallery-clear-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('.gallery-card').length >= 4",
                timeout=10000,
            )
            page.locator(".gallery-type-tab[data-gallery-type='']").click()
            page.locator(
                f'.gallery-card[data-asset-id="{approved_image_id}"]'
                " .batch-select"
            ).check()
            video_card = page.locator(
                f'.gallery-card[data-asset-id="{approved_video_id}"]'
            )
            video_card.get_by_role(
                "button",
                name="Copiar tags para selecionados (Substituir)",
            ).click()
            _wait_until(
                lambda: set(_wait_repo_asset(repo, approved_image_id).tags or [])
                == set(_wait_repo_asset(repo, approved_video_id).tags or []),
                message="copy-tags replace na Collection não aplicado",
            )
            image_after_copy = _wait_repo_asset(repo, approved_image_id)
            assert image_after_copy.title == "Imagem Aprovada Skydive"
            assert image_after_copy.source_url == "https://example.com/imagem-origem"

            # Collection: Vídeo -> Imagens.
            page.wait_for_timeout(300)
            page.locator(
                '.gallery-type-tab[data-gallery-type="video"]'
            ).click()
            page.wait_for_function(
                "(id) => Boolean(document.querySelector("
                "'.gallery-card[data-asset-id=\"' + id + '\"]'))",
                arg=approved_video_id,
                timeout=10000,
            )
            video_card = page.locator(
                f'.gallery-card[data-asset-id="{approved_video_id}"]'
            )
            video_card.locator("details.card-details summary").click()
            video_card.get_by_role(
                "button", name="Extrair Imagens"
            ).click()
            _wait_until(
                lambda: any(
                    asset.media_type == "image"
                    and asset.parent_asset_id == approved_video_id
                    and "frame" in asset.title
                    for asset in repo.list_assets(limit=100)
                ),
                timeout=40.0,
                message="frames extraídos não apareceram no banco",
            )
            extracted = [
                asset
                for asset in repo.list_assets(limit=100)
                if asset.media_type == "image"
                and asset.parent_asset_id == approved_video_id
            ]
            assert extracted
            assert all(asset.status == "approved" for asset in extracted)
            assert all(Path(asset.file_path).exists() for asset in extracted)

            # Preferências & Taxonomia: labels/sublabels, tags e wallpapers.
            page.locator('[data-tab="preferences"]').click()
            page.locator("#wallpaper-library-grid .wallpaper-thumb").first.wait_for(
                timeout=10000
            )
            page.locator("#labels-manager-list .label-manage-row").first.wait_for(
                timeout=10000
            )
            page.locator("#tags-manage-list .tag-manage-row").first.wait_for(
                timeout=10000
            )
            page.locator("#label-create-name").fill("Sublabel UI")
            page.locator("#label-create-slug").fill("sublabel-ui")
            page.locator("#label-create-parent").select_option("canal-paula")
            page.locator("#label-create-save").click()
            _wait_until(
                lambda: any(
                    item.slug == "sublabel-ui"
                    and item.parent_slug == "canal-paula"
                    and item.full_path == "canal-paula/sublabel-ui"
                    for item in repo.list_labels()
                ),
                timeout=10.0,
                message="sublabel criada pela UI não foi persistida",
            )
            upload_png = _write_png(
                tmp_path / "wallpaper-ui.png", (80, 40, 160)
            )
            page.locator("#preferences-wallpaper-file").set_input_files(
                str(upload_png)
            )
            page.locator("#preferences-wallpaper-upload-btn").click()
            page.locator(
                "#wallpaper-library-grid .wallpaper-thumb[data-wallpaper-image]"
            ).first.wait_for(timeout=15000)
            assert errors == [], errors
        finally:
            browser.close()


def test_entities_youtube_and_script_suggestions_v13_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    settings, repo, app = _make_app(tmp_path)
    discovered = [
        DiscoveredVideo(
            url="https://www.youtube.com/watch?v=abc111",
            title="Entrevista Um",
            duration_sec=300.0,
            channel="Canal A",
            video_id="abc111",
            thumbnail_url="https://i.ytimg.com/vi/abc111/hqdefault.jpg",
            embed_url="https://www.youtube-nocookie.com/embed/abc111",
        ),
        DiscoveredVideo(
            url="https://www.youtube.com/watch?v=xyz222",
            title="Entrevista Dois",
            duration_sec=420.0,
            channel="Canal B",
            video_id="xyz222",
            thumbnail_url="https://i.ytimg.com/vi/xyz222/hqdefault.jpg",
            embed_url="https://www.youtube-nocookie.com/embed/xyz222",
        ),
    ]
    monkeypatch.setattr(
        server_module,
        "search_youtube_urls",
        lambda query, **kwargs: list(discovered),
    )
    assert settings is not None

    _register_asset(
        repo,
        _write_video(tmp_path / "vid.mp4", "purple"),
        "script-video",
        title="gato fofo vídeo",
        status="approved",
        tags=["tema:gato"],
    )
    _register_asset(
        repo,
        _write_png(tmp_path / "img.png", (10, 180, 90)),
        "script-image",
        media_type="image",
        title="gato fofo imagem",
        status="approved",
        tags=["tipo:image"],
    )
    _register_asset(
        repo,
        _write_wav(tmp_path / "sfx.wav"),
        "script-sfx",
        media_type="sfx",
        title="gato fofo som",
        status="approved",
        tags=["sfx:pop"],
    )
    _register_asset(
        repo,
        _write_wav(tmp_path / "music.wav"),
        "script-music",
        media_type="music",
        title="gato fofo música",
        status="approved",
        tags=["music:tech"],
    )
    errors: list[str] = []
    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950})
            thumb_bytes = _write_png(tmp_path / "yt-thumb.png").read_bytes()
            page.route(
                "https://i.ytimg.com/**",
                lambda route: route.fulfill(
                    status=200,
                    content_type="image/png",
                    body=thumb_bytes,
                ),
            )
            page.route(
                "https://www.youtube-nocookie.com/**",
                lambda route: route.fulfill(
                    status=200,
                    content_type="text/html",
                    body="<html><body>embed</body></html>",
                ),
            )
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )
            page.goto(base + "/")

            # Entidades & YouTube: thumbnail + embed exclusivo.
            page.locator('[data-tab="entities"]').click()
            page.locator("#discover-query").fill("entrevista")
            page.locator("#discover-btn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('.discover-item').length === 2",
                timeout=10000,
            )
            thumbs = page.locator("#discover-results .yt-thumb")
            assert thumbs.count() == 2
            assert thumbs.nth(0).get_attribute("src") == (
                "https://i.ytimg.com/vi/abc111/hqdefault.jpg"
            )
            assert thumbs.nth(1).get_attribute("src") == (
                "https://i.ytimg.com/vi/xyz222/hqdefault.jpg"
            )
            preview_btns = page.locator(
                "#discover-results .yt-preview-btn"
            )
            preview_btns.nth(1).click()
            page.wait_for_selector("#discover-results iframe.yt-embed")
            iframes = page.locator("#discover-results iframe.yt-embed")
            assert iframes.count() == 1
            assert iframes.first.get_attribute("src") == (
                "https://www.youtube-nocookie.com/embed/xyz222"
            )
            preview_btns.nth(0).click()
            page.wait_for_function(
                "() => { const frames = document.querySelectorAll("
                "'#discover-results iframe.yt-embed');"
                " return frames.length === 1 && frames[0].src.includes('abc111'); }",
                timeout=10000,
            )
            assert page.locator(
                "#discover-results iframe.yt-embed"
            ).count() == 1

            # Roteiro & Sugestões: multi-asset separado por classe.
            page.locator('[data-tab="script"]').click()
            page.locator("#script-srt").fill("gato fofo")
            page.locator("#script-match-btn").click()
            page.locator(
                "#script-matched-list .script-suggestion"
            ).first.wait_for(timeout=15000)
            for tab_name, panel_id, expected_type in [
                ("matched", "script-matched-list", "video"),
                ("gaps", "script-gaps-list", "image"),
                ("sfx", "script-sfx-list", "sfx"),
                ("music", "script-music-list", "music"),
            ]:
                page.locator(
                    f'.script-subtab-btn[data-script-tab="{tab_name}"]'
                ).click()
                suggestion = page.locator(
                    f"#{panel_id} .script-suggestion"
                ).first
                suggestion.wait_for(timeout=10000)
                assert suggestion.get_attribute("data-media-type") == expected_type
                assert suggestion.locator(
                    "button", has_text="Copiar caminho (Kdenlive)"
                ).count() >= 1
                assert suggestion.locator(
                    "button", has_text="Copiar JSON (MCP/API)"
                ).count() >= 1
                if expected_type == "video":
                    assert suggestion.locator("video").count() == 1
                elif expected_type == "image":
                    assert suggestion.locator("img").count() == 1
                else:
                    assert suggestion.locator("audio").count() == 1
            assert "FCPXML" not in page.locator("#tab-script").inner_text()
            page.locator(
                '.script-subtab-btn[data-script-tab="matched"]'
            ).click()
            page.locator(
                "#script-matched-list .script-suggestion"
            ).first.get_by_role(
                "button", name="Copiar JSON (MCP/API)"
            ).click()
            page.locator(
                "#script-matched-list .script-suggestion"
            ).first.get_by_role(
                "button", name="Copiar caminho (Kdenlive)"
            ).click()
            assert errors == [], errors
        finally:
            browser.close()


def test_curation_v14_icons_clipboard_dnd_image_controls_and_autosave(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    _settings, repo, app = _make_app(tmp_path)
    repo.create_label("Canal DnD", slug="canal-dnd")
    repo.create_label("Sub DnD", slug="sub-dnd", parent_slug="canal-dnd")

    video_a = _register_asset(
        repo,
        _write_video(tmp_path / "a.mp4", "red"),
        "video-a-v14",
        title="Vídeo A v14",
        description="Descrição A",
        source_url="https://example.com/a",
        tags=["tema:origem", "ent:ana"],
    )
    video_b = _register_asset(
        repo,
        _write_video(tmp_path / "b.mp4", "blue"),
        "video-b-v14",
        title="Vídeo B v14",
        description="Descrição B",
        source_url="https://example.com/b",
        tags=["tema:destino"],
    )
    image_c = _register_asset(
        repo,
        _write_png(tmp_path / "c.png", (220, 120, 20)),
        "image-c-v14",
        media_type="image",
        title="Imagem C v14",
        tags=["tipo:image"],
        source_url="https://example.com/imagem-c",
    )
    approved_video = _register_asset(
        repo,
        _write_video(tmp_path / "aprovado.mp4", "green"),
        "aprovado-v14",
        title="Aprovado v14",
        status="approved",
        tags=["tema:aprovado"],
        labels=["canal-dnd"],
    )
    approved_image = _register_asset(
        repo,
        _write_png(tmp_path / "aprovado-img.png", (80, 150, 40)),
        "aprovado-image-v14",
        media_type="image",
        title="Aprovado Imagem v14",
        status="approved",
        tags=["tipo:image"],
    )

    errors: list[str] = []
    with _running_server(app) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 950})
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )
            page.goto(base + "/")
            card_a = page.locator(f'.card[data-asset-id="{video_a}"]')
            card_a.wait_for(timeout=15000)
            page.locator(f'.card[data-asset-id="{video_b}"]').wait_for(timeout=10000)

            # Todos os botões/badges dos cards têm ícone SVG e data-tooltip.
            page.wait_for_function(
                """() => {
                    const cards = Array.from(document.querySelectorAll(
                        '.asset-card-v13'
                    ));
                    if (cards.length < 2) { return false; }
                    const buttons = cards.flatMap(
                        card => Array.from(card.querySelectorAll('button'))
                    );
                    const badges = cards.flatMap(
                        card => Array.from(card.querySelectorAll(
                            '.badge, .class-badge, .card-id-chip'
                        ))
                    );
                    return buttons.length > 0
                        && buttons.every(btn => btn.querySelector('svg.ui-icon'))
                        && buttons.every(btn => btn.getAttribute('data-tooltip'))
                        && badges.every(badge => badge.querySelector('svg.ui-icon'))
                        && badges.every(badge => badge.getAttribute('data-tooltip'));
                }""",
                timeout=15000,
            )
            assert card_a.get_attribute("draggable") == "true"

            # Copiar tags no clipboard interno e colar mesclando/substituindo.
            card_a.get_by_role("button", name="Copiar tags").click()
            clipboard = page.evaluate("() => window.__BrollTagClipboard")
            assert clipboard is not None
            assert clipboard["sourceId"] == video_a
            assert clipboard["mediaType"] == "video"
            assert set(clipboard["tags"]) == {"tema:origem", "ent:ana"}
            card_a = page.locator(f'.card[data-asset-id="{video_a}"]')
            card_b = page.locator(f'.card[data-asset-id="{video_b}"]')
            assert card_a.get_by_role("button", name="Colar: Mesclar").is_disabled()
            assert card_b.get_by_role("button", name="Colar: Mesclar").is_enabled()
            card_b.get_by_role("button", name="Colar: Mesclar").click()
            _wait_until(
                lambda: {"tema:origem", "ent:ana", "tema:destino"}
                <= set(_wait_repo_asset(repo, video_b).tags or []),
                message="colar mesclar não aplicou tags no card de destino",
            )
            merged_b = _wait_repo_asset(repo, video_b)
            assert merged_b.title == "Vídeo B v14"
            assert merged_b.description == "Descrição B"
            assert merged_b.source_url == "https://example.com/b"

            page.locator(
                f'.card[data-asset-id="{video_b}"] .tag-chip',
                has_text="tema:origem",
            ).wait_for(timeout=5000)
            with httpx.Client(timeout=5.0) as client:
                response = client.put(
                    base + f"/api/assets/{video_b}/tags",
                    json={"tags": ["tema:extra"]},
                )
                assert response.status_code == 200
            page.locator(
                f'.card[data-asset-id="{video_b}"]'
            ).get_by_role("button", name="Colar: Substituir").click()
            _wait_until(
                lambda: set(_wait_repo_asset(repo, video_b).tags or [])
                == {"tema:origem", "ent:ana"},
                message="colar substituir não substituiu as tags do destino",
            )
            replaced_b = _wait_repo_asset(repo, video_b)
            assert replaced_b.title == "Vídeo B v14"
            assert replaced_b.source_url == "https://example.com/b"

            # Drag and drop card -> card (mesma classe) mescla tags.
            with httpx.Client(timeout=5.0) as client:
                response = client.put(
                    base + f"/api/assets/{video_b}/tags",
                    json={"tags": ["tema:extra"]},
                )
                assert response.status_code == 200
            drag_result = page.evaluate(
                """({sourceId, targetId}) => {
                    const source = document.querySelector(
                        '.card[data-asset-id="' + sourceId + '"]'
                    );
                    const target = document.querySelector(
                        '.card[data-asset-id="' + targetId + '"]'
                    );
                    const dt = new DataTransfer();
                    const opts = {
                        bubbles: true, cancelable: true, dataTransfer: dt
                    };
                    source.dispatchEvent(new DragEvent('dragstart', opts));
                    const raw = dt.getData('application/x-broll-asset');
                    target.dispatchEvent(new DragEvent('dragover', opts));
                    const highlighted = target.classList.contains(
                        'drop-target-active'
                    );
                    target.dispatchEvent(new DragEvent('drop', opts));
                    return {
                        payload: JSON.parse(raw),
                        highlighted,
                        afterDrop: target.classList.contains(
                            'drop-target-active'
                        )
                    };
                }""",
                {"sourceId": video_a, "targetId": video_b},
            )
            assert drag_result == {
                "payload": {"id": video_a, "media_type": "video"},
                "highlighted": True,
                "afterDrop": False,
            }
            _wait_until(
                lambda: {"tema:origem", "ent:ana", "tema:extra"}
                <= set(_wait_repo_asset(repo, video_b).tags or []),
                message="drop card->card não mesclou tags",
            )

            # Drop em sublink da sidebar atribui a Label/Sublabel.
            sublink = page.locator(
                '#sidebar-collection-labels '
                '.sidebar-sublink[data-label-slug="sub-dnd"]'
            )
            sublink.wait_for(timeout=10000)
            sublink_drop = page.evaluate(
                """({sourceId}) => {
                    const source = document.querySelector(
                        '.card[data-asset-id="' + sourceId + '"]'
                    );
                    const target = document.querySelector(
                        '#sidebar-collection-labels '
                        + '.sidebar-sublink[data-label-slug="sub-dnd"]'
                    );
                    const dt = new DataTransfer();
                    const opts = {
                        bubbles: true, cancelable: true, dataTransfer: dt
                    };
                    source.dispatchEvent(new DragEvent('dragstart', opts));
                    target.dispatchEvent(new DragEvent('dragover', opts));
                    const highlighted = target.classList.contains(
                        'drop-target-active'
                    );
                    target.dispatchEvent(new DragEvent('drop', opts));
                    return highlighted;
                }""",
                {"sourceId": video_a},
            )
            assert sublink_drop is True
            _wait_until(
                lambda: "sub-dnd" in (_wait_repo_asset(repo, video_a).labels or []),
                message="drop na sidebar não atribuiu a subgroup label",
            )

            # Collection: drop de card em botão da árvore de Labels.
            page.locator('[data-tab="gallery"]').click()
            gallery_card = page.locator(
                f'.gallery-card[data-asset-id="{approved_video}"]'
            )
            gallery_card.wait_for(timeout=15000)
            approved_image_card = page.locator(
                f'.gallery-card[data-asset-id="{approved_image}"]'
            )
            approved_image_card.wait_for(timeout=10000)
            # Classe diferente: ignora com toast warn e preserva tags.
            page.evaluate(
                """({sourceId, targetId}) => {
                    const source = document.querySelector(
                        '.gallery-card[data-asset-id="' + sourceId + '"]'
                    );
                    const target = document.querySelector(
                        '.gallery-card[data-asset-id="' + targetId + '"]'
                    );
                    const dt = new DataTransfer();
                    const opts = {
                        bubbles: true, cancelable: true, dataTransfer: dt
                    };
                    source.dispatchEvent(new DragEvent('dragstart', opts));
                    target.dispatchEvent(new DragEvent('drop', opts));
                }""",
                {"sourceId": approved_video, "targetId": approved_image},
            )
            expect(page.locator("#toast")).to_contain_text(
                "Só é possível copiar tags entre assets da mesma classe.",
                timeout=5000,
            )
            assert set(_wait_repo_asset(repo, approved_image).tags or []) == {
                "tipo:image"
            }
            tree_button = page.locator(
                '#gallery-label-tree '
                '.label-tree-item[data-label-slug="sub-dnd"]'
            )
            tree_button.wait_for(timeout=10000)
            page.evaluate(
                """({sourceId}) => {
                    const source = document.querySelector(
                        '.gallery-card[data-asset-id="' + sourceId + '"]'
                    );
                    const target = document.querySelector(
                        '#gallery-label-tree '
                        + '.label-tree-item[data-label-slug="sub-dnd"]'
                    );
                    const dt = new DataTransfer();
                    const opts = {
                        bubbles: true, cancelable: true, dataTransfer: dt
                    };
                    source.dispatchEvent(new DragEvent('dragstart', opts));
                    target.dispatchEvent(new DragEvent('drop', opts));
                }""",
                {"sourceId": approved_video},
            )
            _wait_until(
                lambda: "sub-dnd"
                in (_wait_repo_asset(repo, approved_video).labels or []),
                message="drop na árvore da Collection não atribuiu a label",
            )

            # Auto-save do título em Enter e blur.
            page.locator('[data-tab="inbox"]').click()
            card_a = page.locator(f'.card[data-asset-id="{video_a}"]')
            card_a.wait_for(timeout=15000)
            title_input = card_a.locator(".inline-title-input")
            title_input.fill("Título Salvo Enter")
            title_input.press("Enter")
            _wait_until(
                lambda: _wait_repo_asset(repo, video_a).title
                == "Título Salvo Enter",
                message="título não foi salvo ao pressionar Enter",
            )
            title_input = page.locator(
                f'.card[data-asset-id="{video_a}"] .inline-title-input'
            )
            title_input.fill("Título Salvo Blur")
            title_input.blur()
            _wait_until(
                lambda: _wait_repo_asset(repo, video_a).title
                == "Título Salvo Blur",
                message="título não foi salvo no blur",
            )

            # Card de imagem: seletor de animação + alpha no payload.
            page.locator('.mode-btn[data-media-type="image"]').click()
            image_card = page.locator(f'.card[data-asset-id="{image_c}"]')
            image_card.wait_for(timeout=15000)
            assert image_card.get_by_role(
                "button", name="Colar: Mesclar"
            ).is_disabled()
            details = image_card.locator("details.card-details")
            details.locator("summary").click()
            assert details.evaluate("node => node.open") is True
            animation_select = image_card.locator(".image-animation-mode")
            options = animation_select.locator("option").evaluate_all(
                "els => els.map(el => el.value)"
            )
            assert options == ["ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"]
            animation_select.select_option("3d_orbit")
            image_card.locator(".image-animation-alpha").check()
            captured_broll: list[dict[str, object]] = []

            def _capture_broll(route: Any) -> None:
                request = route.request
                post_data = str(getattr(request, "post_data", "") or "{}")
                captured_broll.append(json.loads(post_data))
                route.fulfill(
                    status=201,
                    content_type="application/json",
                    body=json.dumps({"id": 999999, "media_type": "video"}),
                )

            page.route(
                f"**/api/assets/{image_c}/generate-broll",
                _capture_broll,
            )
            image_card.get_by_role(
                "button", name="Gerar B-roll (Vídeo)"
            ).click()
            _wait_until(
                lambda: bool(captured_broll),
                message="payload de generate-broll não foi enviado",
            )
            payload = captured_broll[0]
            assert payload["animation_mode"] == "3d_orbit"
            assert payload["alpha"] is True
            assert errors == [], errors
        finally:
            browser.close()


def test_collection_templates_script_download_and_logs_summary_v14_e2e(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect, sync_playwright

    settings, repo, app = _make_app(tmp_path)
    assert settings.templates_dir is not None
    repo.create_label("Templates v14", slug="tpl-label")
    thumb_bytes = _write_png(
        tmp_path / "tpl-thumb.png", (20, 140, 180)
    ).read_bytes()
    errors: list[str] = []
    with _running_server(app) as base, sync_playwright() as pw:
        with httpx.Client(timeout=10.0) as client:
            created = client.post(
                base + "/api/templates",
                json={
                    "name": "Template Collection v14",
                    "slug": "tpl-collection-v14",
                    "description": "Card inline na Collection v14",
                    "html_content": '<div><h1 data-slot="title"></h1></div>',
                    "sample_data": {"title": "Olá v14"},
                    "tags": ["tipo:template", "tema:ui"],
                    "labels": ["tpl-label"],
                },
            )
            assert created.status_code == 201, created.text
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 950})
            page.route(
                "**/api/templates/*/thumb*",
                lambda route: route.fulfill(
                    status=200,
                    content_type="image/png",
                    body=thumb_bytes,
                ),
            )
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on(
                "console",
                lambda message: errors.append(f"console: {message.text}")
                if message.type == "error" and "favicon" not in message.text
                else None,
            )
            page.goto(base + "/")
            page.locator('[data-tab="gallery"]').click()
            page.locator(
                '.gallery-type-tab[data-gallery-type="template"]'
            ).click()
            page.locator(".template-collection-card").first.wait_for(
                timeout=15000
            )
            assert page.locator(".template-collection-card").count() >= 2
            first_thumb = page.locator(
                ".template-collection-card img.template-card-thumb"
            ).first
            assert "/api/templates/" in (first_thumb.get_attribute("src") or "")
            page.locator("#gallery-q").fill("Template Collection v14")
            page.wait_for_function(
                "() => document.querySelectorAll("
                "'.template-collection-card').length === 1",
                timeout=10000,
            )
            custom_card = page.locator(
                ".template-collection-card"
                '[data-template-slug="tpl-collection-v14"]'
            )
            custom_card.wait_for(timeout=10000)
            assert page.locator(".template-collection-card").count() == 1
            thumb = custom_card.locator("img.template-card-thumb")
            assert "/api/templates/tpl-collection-v14/thumb" in (
                thumb.get_attribute("src") or ""
            )
            page.wait_for_function(
                "() => { const img = document.querySelector("
                "'.template-collection-card img.template-card-thumb');"
                " return Boolean(img && img.complete && img.naturalWidth > 0); }",
                timeout=10000,
            )
            assert custom_card.get_by_role(
                "button", name="Abrir no Editor de Templates"
            ).count() == 1
            schema_btn = custom_card.get_by_role(
                "button", name="Copiar Schema (MCP)"
            )
            assert schema_btn.count() == 1
            assert schema_btn.locator("svg.ui-icon").count() == 1
            schema_btn.click()
            expect(page.locator("#toast")).to_contain_text(
                "Schema", timeout=5000
            )

            custom_card.get_by_role(
                "button", name="Abrir no Editor de Templates"
            ).click()
            page.wait_for_function(
                "() => document.getElementById('tab-ingest')"
                ".classList.contains('active')"
                " && document.querySelector("
                "'#tab-ingest .subtab-btn[data-subtab=\"templates\"]')"
                ".classList.contains('active')",
                timeout=10000,
            )
            _wait_until(
                lambda: page.locator("#tpl-name").input_value()
                == "Template Collection v14",
                timeout=10000,
                message="template não foi aberto no editor",
            )

            # Roteiro: barra superior com Copiar JSON e Baixar JSON.
            page.locator('[data-tab="script"]').click()
            assert page.locator("#script-export-btn").inner_text().strip() == (
                "Copiar JSON (MCP/API)"
            )
            download_btn = page.locator("#script-download-btn")
            assert download_btn.count() == 1
            assert download_btn.inner_text().strip() == "Baixar JSON"
            assert download_btn.locator("svg.ui-icon").count() == 1
            page.locator("#script-srt").fill("gato fofo roteiro")
            page.locator("#script-match-btn").click()
            page.locator("#script-summary").filter(
                has_text="Trechos:"
            ).wait_for(timeout=15000)
            with page.expect_download(timeout=10000) as download_info:
                download_btn.click()
            download = download_info.value
            assert download.suggested_filename == "broll-script-plan.json"
            download_path = tmp_path / "script-plan.json"
            download.save_as(str(download_path))
            payload = json.loads(download_path.read_text(encoding="utf-8"))
            assert payload["project_name"] == "broll_plan"
            assert payload["fps"] == 30
            assert "report" in payload
            assert "FCPXML" not in page.locator("#tab-script").inner_text()

            # Logs: resumo com contadores e filtro de categoria.
            page.locator('[data-tab="system"]').click()
            summary = page.locator("#logs-summary")
            summary.wait_for(timeout=15000)
            expect(summary).to_contain_text("Total:", timeout=10000)
            assert int(summary.get_attribute("data-total") or "0") >= 1
            assert page.locator("#logs-logger-filter").count() == 1
            assert "Categorias:" in summary.inner_text()
            assert errors == [], errors
        finally:
            browser.close()
