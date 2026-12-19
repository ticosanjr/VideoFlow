"""Testes da Fase 3: motor Playwright Tweet/Site 3D (renders curtos)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PIL import Image

from broll_factory.media.ffmpeg import probe_media
from broll_factory.render.renderer import (
    RenderOptions,
    RenderTemplateError,
    Site3DPayload,
    TweetCardPayload,
    render_html_template,
    render_site_3d,
    render_tweet_card,
)

playwright = pytest.importorskip("playwright")

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

SHORT = RenderOptions(width=960, height=540, fps=30, duration_sec=0.5, encoder="libx264")


def _tweet_payload(**overrides: object) -> TweetCardPayload:
    data: dict[str, object] = {
        "author_name": "Sam Altman",
        "author_handle": "sama",
        "text": "O futuro chega mais rápido do que parece.",
        "created_at": "1 jan 2026",
        "verified": True,
        "likes": 1200,
        "retweets": 34,
    }
    data.update(overrides)
    return TweetCardPayload(**data)  # type: ignore[arg-type]


def test_render_tweet_card_mp4(tmp_path: Path) -> None:
    output = tmp_path / "tweet.mp4"
    info = render_tweet_card(_tweet_payload(), output, SHORT)
    assert output.exists() and output.stat().st_size > 0
    assert info.width == 960 and info.height == 540
    assert info.has_alpha is False
    assert info.duration_sec == pytest.approx(0.5, abs=0.3)
    assert probe_media(output).width == 960


def test_render_tweet_card_webm_alpha(tmp_path: Path) -> None:
    output = tmp_path / "tweet.webm"
    options = RenderOptions(
        width=640, height=360, fps=30, duration_sec=0.5, alpha=True, alpha_format="webm"
    )
    info = render_tweet_card(_tweet_payload(alpha=True), output, options)
    assert output.exists()
    assert info.has_alpha is True


def test_render_tweet_card_escapes_html(tmp_path: Path) -> None:
    output = tmp_path / "xss.mp4"
    payload = _tweet_payload(text="<script>alert(1)</script> texto seguro")
    info = render_tweet_card(payload, output, SHORT)
    assert output.exists()
    assert info.width == 960


def test_render_tweet_card_highlight_and_light_theme(tmp_path: Path) -> None:
    output = tmp_path / "highlight.mp4"
    payload = _tweet_payload(
        theme="light",
        highlight_phrase="mais rápido",
        text="O futuro chega mais rápido do que parece.",
    )
    info = render_tweet_card(payload, output, SHORT)
    assert output.exists()
    assert info.has_alpha is False


def test_render_site_3d(tmp_path: Path) -> None:
    screenshot = tmp_path / "site.png"
    Image.new("RGB", (1920, 3600), (220, 232, 245)).save(screenshot, format="PNG")
    output = tmp_path / "site3d.mp4"
    payload = Site3DPayload(
        screenshot_path=screenshot,
        title="Exemplo",
        url_label="exemplo.com",
    )
    info = render_site_3d(payload, output, SHORT)
    assert output.exists() and output.stat().st_size > 0
    assert info.width == 960 and info.height == 540
    assert info.has_alpha is False


def test_render_site_3d_missing_screenshot(tmp_path: Path) -> None:
    payload = Site3DPayload(screenshot_path=tmp_path / "missing.png")
    with pytest.raises(FileNotFoundError):
        render_site_3d(payload, tmp_path / "out.mp4", SHORT)


def test_render_invalid_duration_fails_before_chromium(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        render_tweet_card(
            _tweet_payload(),
            tmp_path / "out.mp4",
            RenderOptions(duration_sec=0, fps=30),
        )
    with pytest.raises(ValueError):
        render_tweet_card(
            _tweet_payload(),
            tmp_path / "out.mp4",
            RenderOptions(duration_sec=1.0, fps=0),
        )


def test_render_html_template_missing_contract(tmp_path: Path) -> None:
    template = tmp_path / "plain.html"
    template.write_text("<html><body>sem contrato</body></html>", encoding="utf-8")
    with pytest.raises(RenderTemplateError):
        render_html_template(template, {}, tmp_path / "out.mp4", SHORT)


def test_render_html_template_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        render_html_template(tmp_path / "nope.html", {}, tmp_path / "out.mp4", SHORT)
