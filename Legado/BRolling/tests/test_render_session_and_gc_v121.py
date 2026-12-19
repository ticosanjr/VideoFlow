"""Testes da Fase 4 v0.12.1: sessão Chromium reutilizada no render e GC de tmp."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import pytest

import broll_factory.render.renderer as renderer_module
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.media.ffmpeg import MediaInfo
from broll_factory.pipeline.maintenance import garbage_collect
from broll_factory.render.renderer import RenderOptions, reuse_render_browser


class _FakePage:
    def __init__(self, context: _FakeContext) -> None:
        self.context = context
        self.closed = False

    def goto(self, url: str, wait_until: str = "load") -> None:
        _ = (url, wait_until)

    def evaluate(self, script: str, arg: object = None) -> object:
        _ = (script, arg)
        return True

    def screenshot(self, type: str = "png", omit_background: bool = False) -> bytes:
        _ = (type, omit_background)
        return b"fake-png"

    def close(self) -> None:
        self.closed = True


class _FakeContext:
    def __init__(self, browser: _FakeBrowser) -> None:
        self.browser = browser
        self.pages: list[_FakePage] = []
        self.closed = False

    def new_page(self) -> _FakePage:
        page = _FakePage(self)
        self.pages.append(page)
        return page

    def close(self) -> None:
        self.closed = True
        for page in self.pages:
            page.close()


class _FakeBrowser:
    def __init__(self, state: _FakeState) -> None:
        self.state = state
        self.contexts: list[_FakeContext] = []
        self.closed = False
        self.connected = True

    def new_context(self, **kwargs: object) -> _FakeContext:
        _ = kwargs
        context = _FakeContext(self)
        self.contexts.append(context)
        return context

    def is_connected(self) -> bool:
        return bool(self.connected) and not self.closed

    def close(self) -> None:
        self.closed = True
        self.connected = False
        for context in self.contexts:
            context.close()


class _FakeChromium:
    def __init__(self, state: _FakeState) -> None:
        self.state = state

    def launch(self) -> _FakeBrowser:
        self.state.launch_count += 1
        browser = _FakeBrowser(self.state)
        self.state.browsers.append(browser)
        return browser


class _FakePlaywright:
    def __init__(self, state: _FakeState) -> None:
        self.state = state
        self.chromium = _FakeChromium(state)
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True
        self.state.drivers.append(self)


class _FakePlaywrightManager:
    def __init__(self, state: _FakeState) -> None:
        self.state = state
        self.driver: _FakePlaywright | None = None

    def __enter__(self) -> _FakePlaywright:
        self.driver = _FakePlaywright(self.state)
        return self.driver

    def __exit__(self, *args: object) -> None:
        _ = args
        if self.driver is not None:
            self.driver.stop()


class _FakeState:
    def __init__(self) -> None:
        self.launch_count = 0
        self.browsers: list[_FakeBrowser] = []
        self.drivers: list[_FakePlaywright] = []


def _install_fake_playwright(
    monkeypatch: pytest.MonkeyPatch,
) -> _FakeState:
    state = _FakeState()
    import playwright.sync_api as playwright_sync_api

    monkeypatch.setattr(
        playwright_sync_api,
        "sync_playwright",
        lambda: _FakePlaywrightManager(state),
    )

    def fake_encode(
        frames: Any,
        output_path: Path,
        **kwargs: object,
    ) -> MediaInfo:
        _ = kwargs
        consumed = list(frames)
        assert consumed
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"fake-video")
        return MediaInfo(
            duration_sec=0.5,
            width=640,
            height=360,
            fps=24.0,
            has_audio=False,
            has_alpha=False,
        )

    monkeypatch.setattr(renderer_module, "encode_png_stream", fake_encode)
    return state


def _template_file(tmp_path: Path, name: str = "template.html") -> Path:
    path = tmp_path / name
    path.write_text(
        "<html><body><div id='card'></div>"
        "<script>window.__initTemplate = async function(){ return true; };"
        "window.__renderFrame = function(){ return true; };</script>"
        "</body></html>",
        encoding="utf-8",
    )
    return path


def _options() -> RenderOptions:
    return RenderOptions(width=640, height=360, duration_sec=0.2, fps=4)


def test_reuse_render_browser_single_launch_and_page_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _install_fake_playwright(monkeypatch)
    template = _template_file(tmp_path)
    first_out = tmp_path / "first.mp4"
    second_out = tmp_path / "second.mp4"

    with reuse_render_browser() as browser:
        assert browser is not None
        assert state.launch_count == 1
        with reuse_render_browser():
            assert state.launch_count == 1
        assert state.browsers[0].closed is False

        renderer_module.render_html_template(
            template, {"title": "A"}, first_out, _options()
        )
        renderer_module.render_html_template(
            template, {"title": "B"}, second_out, _options()
        )
        assert first_out.read_bytes() == b"fake-video"
        assert second_out.read_bytes() == b"fake-video"
        assert state.launch_count == 1

    browser = state.browsers[0]
    assert browser.closed is True
    assert len(browser.contexts) == 2
    assert browser.contexts[0] is not browser.contexts[1]
    assert browser.contexts[0].closed is True
    assert browser.contexts[1].closed is True
    assert browser.contexts[0].pages[0] is not browser.contexts[1].pages[0]
    assert len(state.drivers) == 1
    assert state.drivers[0].stopped is True


def test_reuse_render_browser_closes_on_exception_and_recovers_disconnect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _install_fake_playwright(monkeypatch)
    template = _template_file(tmp_path)
    out_first = tmp_path / "one.mp4"
    out_after_crash = tmp_path / "two.mp4"

    with pytest.raises(RuntimeError), reuse_render_browser():
        raise RuntimeError("falha no lote")

    assert state.launch_count == 1
    assert state.browsers[0].closed is True
    assert state.drivers[0].stopped is True

    with reuse_render_browser():
        renderer_module.render_html_template(
            template, {"title": "1"}, out_first, _options()
        )
        assert state.launch_count == 2
        state.browsers[1].connected = False
        renderer_module.render_html_template(
            template, {"title": "2"}, out_after_crash, _options()
        )
        assert state.launch_count == 3
        assert state.browsers[1].closed is True

    assert state.browsers[2].closed is True
    assert state.drivers[2].stopped is True


def test_render_outside_reuse_opens_and_closes_standalone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _install_fake_playwright(monkeypatch)
    template = _template_file(tmp_path)
    output = tmp_path / "standalone.mp4"
    renderer_module.render_html_template(
        template, {"title": "Solo"}, output, _options()
    )
    assert output.exists()
    assert state.launch_count == 1
    assert state.browsers[0].closed is True
    assert state.drivers[0].stopped is True


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp-work",
        video_encoder="libx264",
    )
    settings.ensure_dirs()
    return settings


def test_garbage_collect_cleans_only_stale_tmp_entries(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    assert settings.tmp_dir is not None
    tmp_dir = settings.tmp_dir
    old_time = time.time() - 7200.0

    old_file = tmp_dir / "old-leftover.tmp"
    old_file.write_bytes(b"old")
    os.utime(old_file, (old_time, old_time))
    old_dir = tmp_dir / "old-job"
    old_dir.mkdir()
    (old_dir / "artifact.bin").write_bytes(b"x")
    os.utime(old_dir, (old_time, old_time))
    recent_file = tmp_dir / "recent-active.tmp"
    recent_file.write_bytes(b"recent")
    recent_dir = tmp_dir / "active-job"
    recent_dir.mkdir()
    (recent_dir / "live.bin").write_bytes(b"live")

    dry = garbage_collect(settings, repo, dry_run=True)
    assert dry.dry_run is True
    assert set(dry.stale_tmp_entries) == {str(old_file), str(old_dir)}
    assert dry.tmp_files_removed == 0
    assert old_file.exists() and old_dir.exists()
    assert recent_file.exists() and recent_dir.exists()

    applied = garbage_collect(settings, repo, dry_run=False)
    assert applied.dry_run is False
    assert set(applied.stale_tmp_entries) == {str(old_file), str(old_dir)}
    assert applied.tmp_files_removed == 2
    assert not old_file.exists() and not old_dir.exists()
    assert recent_file.exists() and recent_dir.exists()

    # O limiar é configurável e respeita entradas mais antigas que o corte.
    aged_file = tmp_dir / "mid-age.tmp"
    aged_file.write_bytes(b"mid")
    aged_time = time.time() - 120.0
    os.utime(aged_file, (aged_time, aged_time))
    report = garbage_collect(
        settings, repo, dry_run=True, stale_tmp_age_sec=60.0
    )
    assert str(aged_file) in report.stale_tmp_entries
    assert str(recent_file) not in report.stale_tmp_entries
