"""Testes da Fase 3 v0.2: preview PNG, headline/quote, presets e paralelo."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PIL import Image

from broll_factory.media.ffmpeg import probe_media
from broll_factory.render.renderer import (
    HeadlineCardPayload,
    QuoteCardPayload,
    RenderJob,
    RenderOptions,
    Site3DPayload,
    TweetCardPayload,
    render_batch_parallel,
    render_headline_card,
    render_preview_png,
    render_quote_card,
    render_site_3d,
    render_tweet_card,
)

pytest.importorskip("playwright")

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

TEMPLATES_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "broll_factory"
    / "render"
    / "templates"
)
SHORT = RenderOptions(width=640, height=360, fps=30, duration_sec=0.34, encoder="libx264")
PREVIEW_PAYLOAD: dict[str, object] = {
    "author_name": "Sam Altman",
    "author_handle": "sama",
    "text": "preview rápido sem renderizar o vídeo inteiro",
    "verified": True,
}


def _headline_payload(**overrides: object) -> HeadlineCardPayload:
    data: dict[str, object] = {
        "source_name": "Tech Daily",
        "headline": "O futuro chega mais rápido do que parece",
        "subtitle": "Modelos locais ficam mais fortes a cada mês.",
        "published_at": "15 jan 2026",
        "highlight_phrase": "mais rápido",
    }
    data.update(overrides)
    return HeadlineCardPayload(**data)  # type: ignore[arg-type]


def _quote_payload(**overrides: object) -> QuoteCardPayload:
    data: dict[str, object] = {
        "quote": "A melhor forma de prever o futuro é inventá-lo",
        "author": "Alan Kay",
        "context": "Engenheiro de computação",
        "source_label": "entrevista, 1971",
        "highlight_phrase": "inventá-lo",
    }
    data.update(overrides)
    return QuoteCardPayload(**data)  # type: ignore[arg-type]


def test_render_preview_png_1920(tmp_path: Path) -> None:
    output = tmp_path / "preview.png"
    result = render_preview_png(
        TEMPLATES_DIR / "tweet_card.html",
        dict(PREVIEW_PAYLOAD),
        output,
        width=1920,
        height=1080,
        sample_t=0.5,
    )
    assert result == output
    assert output.exists() and output.stat().st_size > 0
    with Image.open(output) as image:
        assert image.size == (1920, 1080)


@pytest.mark.parametrize("sample_t", [-0.1, 1.1])
def test_render_preview_png_invalid_sample_t(
    tmp_path: Path, sample_t: float
) -> None:
    with pytest.raises(ValueError):
        render_preview_png(
            TEMPLATES_DIR / "tweet_card.html",
            dict(PREVIEW_PAYLOAD),
            tmp_path / "preview.png",
            sample_t=sample_t,
        )


def test_render_headline_card_mp4(tmp_path: Path) -> None:
    output = tmp_path / "headline.mp4"
    info = render_headline_card(_headline_payload(), output, SHORT)
    assert output.exists()
    assert info.width == 640 and info.height == 360
    assert info.has_alpha is False


def test_render_headline_card_mov_alpha(tmp_path: Path) -> None:
    output = tmp_path / "headline.mov"
    options = RenderOptions(
        width=640,
        height=360,
        fps=30,
        duration_sec=0.34,
        alpha=True,
        alpha_format="mov",
        encoder="libx264",
    )
    info = render_headline_card(_headline_payload(alpha=True), output, options)
    assert output.exists()
    assert info.has_alpha is True


def test_render_quote_card_webm_alpha(tmp_path: Path) -> None:
    output = tmp_path / "quote.webm"
    options = RenderOptions(
        width=640,
        height=360,
        fps=30,
        duration_sec=0.34,
        alpha=True,
        alpha_format="webm",
        encoder="libx264",
    )
    info = render_quote_card(_quote_payload(alpha=True), output, options)
    assert output.exists()
    assert info.has_alpha is True


def test_render_quote_card_mp4(tmp_path: Path) -> None:
    output = tmp_path / "quote.mp4"
    info = render_quote_card(_quote_payload(), output, SHORT)
    assert output.exists()
    assert info.has_alpha is False
    assert probe_media(output).width == 640


def test_new_templates_escape_xss(tmp_path: Path) -> None:
    headline_out = tmp_path / "xss-headline.mp4"
    render_headline_card(
        _headline_payload(headline="<script>alert(1)</script> manchete segura"),
        headline_out,
        SHORT,
    )
    assert headline_out.exists()

    quote_out = tmp_path / "xss-quote.mp4"
    render_quote_card(
        _quote_payload(
            quote="<script>alert(2)</script> citação segura",
            author="<b>Autor</b>",
        ),
        quote_out,
        SHORT,
    )
    assert quote_out.exists()


def test_camera_presets_render(tmp_path: Path) -> None:
    tweet_out = tmp_path / "pan.mp4"
    tweet = TweetCardPayload(
        author_name="Ana",
        author_handle="ana",
        text="preset de câmera pan_left",
        camera_preset="pan_left",
    )
    info = render_tweet_card(tweet, tweet_out, SHORT)
    assert info.width == 640

    screenshot = tmp_path / "shot.png"
    Image.new("RGB", (1200, 1600), (200, 220, 240)).save(screenshot, format="PNG")
    site_out = tmp_path / "site-zoom.mp4"
    site = Site3DPayload(
        screenshot_path=screenshot,
        url_label="example.com",
        camera_preset="zoom_out",
    )
    site_info = render_site_3d(site, site_out, SHORT)
    assert site_info.width == 640


def test_render_batch_parallel_isolates_errors(tmp_path: Path) -> None:
    valid_output = tmp_path / "valid.mp4"
    invalid_output = tmp_path / "invalid.mp4"
    jobs = [
        RenderJob(
            job_id="valid",
            template_path=TEMPLATES_DIR / "tweet_card.html",
            payload=dict(PREVIEW_PAYLOAD),
            output_path=valid_output,
            options=SHORT,
        ),
        RenderJob(
            job_id="invalid",
            template_path=tmp_path / "does-not-exist.html",
            payload=dict(PREVIEW_PAYLOAD),
            output_path=invalid_output,
            options=SHORT,
        ),
    ]
    results = render_batch_parallel(jobs, max_workers=2)
    assert [result.job_id for result in results] == ["valid", "invalid"]

    valid, invalid = results
    assert valid.error is None
    assert valid.info is not None
    assert valid.info.width == 640
    assert valid_output.exists()

    assert invalid.info is None
    assert invalid.error is not None
    assert "FileNotFoundError" in invalid.error
    assert not invalid_output.exists()


def test_render_batch_parallel_sequential_single_worker(tmp_path: Path) -> None:
    output = tmp_path / "sequential.mp4"
    jobs = [
        RenderJob(
            job_id="seq",
            template_path=TEMPLATES_DIR / "quote_card.html",
            payload=_quote_payload().model_dump(mode="json"),
            output_path=output,
            options=SHORT,
        )
    ]
    results = render_batch_parallel(jobs, max_workers=1)
    assert results[0].error is None
    assert results[0].info is not None
    assert output.exists()


@pytest.mark.parametrize("workers", [0, 5])
def test_render_batch_parallel_rejects_worker_count(workers: int) -> None:
    with pytest.raises(ValueError):
        render_batch_parallel([], max_workers=workers)
