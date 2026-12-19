"""Testes da Fase 1 v0.8: sessão web, parser de fragmentos, locale e data URIs."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import cast
from urllib.parse import quote

import pytest
from PIL import Image
from pydantic import ValidationError

from broll_factory.config import Settings
from broll_factory.extractors.web_utils import (
    DATA_URI_MIME_EXT,
    decode_data_uri_to_file,
    detect_block_reason,
    infer_locale_from_url,
    parse_text_fragment,
    parse_text_fragment_parts,
)


def _frag(base: str, text: str) -> str:
    return f"{base}#:~:text={quote(text, safe='')}"


_SKYDIVE = "https://openai.com/index/meet-skydive/"
_SKYDIVE_TEXTS = [
    "December 14, 2026",
    "26× faster",
    "17×",
    "1.6 hours",
    "Meet Sora",
    "Text to video",
    "Simulate real worlds",
    "Create with your imagination",
    "New possibilities",
    "Video generation",
    "Realistic scenes",
    "Character consistency",
    "Longer videos",
    "Higher resolution",
    "Improved physics",
    "Camera control",
    "Storyboard mode",
    "Remix feature",
    "Cameo feature",
    "Download in HD",
    "Share your creations",
    "Built with safety",
    "Red teaming",
    "Responsible deployment",
]
_HELP_TEXTS = [
    "How to create an account",
    "Billing and plans",
    "API keys",
    "Rate limits",
    "Data controls",
    "Privacy policy",
    "Content policy",
    "Troubleshooting login",
]
_LEARN_TEXTS = [
    "Task showcase",
    "Prompt engineering",
    "Getting started",
    "Advanced techniques",
    "Best practices",
    "Examples gallery",
]
_DEPLOY_TEXTS = [
    "10.4.2 System safeguards",
    "Deployment safety",
    "Risk assessment",
    "Monitoring",
]
_SNORKEL_TEXTS = [
    "Data annotation",
    "AI training data",
    "Labeling platform",
    "Quality assurance",
]
_OSWORLD_TEXTS = [
    "Task showcase",
    "Benchmark results",
    "Evaluation suite",
]
_ADOBE_TEXTS = ["painel Camadas"]
_CODEX_TEXTS = ["Pro 100: 5 hours/week"]

REFERENCE_54_LINKS: list[str] = [
    *[_frag(_SKYDIVE, text) for text in _SKYDIVE_TEXTS],
    *[
        _frag("https://help.openai.com/en/articles/1000001", text)
        for text in _HELP_TEXTS
    ],
    *[_frag("https://learn.chatgpt.com/docs/guides/intro", text) for text in _LEARN_TEXTS],
    *[
        _frag("https://deploymentsafety.openai.com/report", text)
        for text in _DEPLOY_TEXTS
    ],
    *[_frag("https://snorkel.ai/blog/data-quality", text) for text in _SNORKEL_TEXTS],
    *[_frag("https://osworld-v2.xlang.ai/benchmark", text) for text in _OSWORLD_TEXTS],
    *[
        _frag("https://helpx.adobe.com/br/photoshop/using/layers.html", text)
        for text in _ADOBE_TEXTS
    ],
    *[_frag("https://openai.com/index/codex/", text) for text in _CODEX_TEXTS],
    "https://www.youtube.com/watch?v=PTuBIC_1tmc",
    "https://www.youtube.com/watch?v=suIHOhNhgao",
    "https://www.youtube.com/watch?v=HyCI00V-rDA",
]


# -- Settings ---------------------------------------------------------------------------------


def test_settings_web_defaults() -> None:
    settings = Settings()
    assert settings.web_browser_channel == ""
    assert settings.web_user_data_dir is None
    assert settings.web_storage_state_path is None
    assert settings.web_cdp_url is None
    assert settings.web_headless is True
    assert settings.web_challenge_wait_sec == 12.0
    assert settings.web_default_locale == "auto"
    assert settings.site_default_duration_sec == 10.0


def test_settings_web_cdp_and_user_data_dir_are_exclusive() -> None:
    with pytest.raises(ValidationError):
        Settings(
            web_cdp_url="http://127.0.0.1:9222",
            web_user_data_dir=Path("profile"),
        )


def test_settings_web_cdp_url_scheme_validated() -> None:
    with pytest.raises(ValidationError):
        Settings(web_cdp_url="ftp://invalid")
    settings = Settings(web_cdp_url="http://127.0.0.1:9222")
    assert settings.web_cdp_url == "http://127.0.0.1:9222"
    empty = Settings(web_cdp_url="", web_user_data_dir=cast(Path, ""))
    assert empty.web_cdp_url is None
    assert empty.web_user_data_dir is None


# -- parse_text_fragment ------------------------------------------------------------------------


def test_parse_text_fragment_variants() -> None:
    base, text = parse_text_fragment(
        "https://openai.com/index/meet-skydive/#:~:text=December%2014%2C%202026"
    )
    assert base == "https://openai.com/index/meet-skydive/"
    assert text == "December 14, 2026"

    base2, start, end = parse_text_fragment_parts(
        "https://example.com/a#anchor:~:text=prefix-,26%C3%97%20faster,ready,-suffix"
    )
    assert base2 == "https://example.com/a"
    assert start == "26× faster"
    assert end == "ready"

    base3, first = parse_text_fragment("https://example.com/a#:~:text=a&text=b")
    assert base3 == "https://example.com/a"
    assert first == "a"

    plain_base, plain_text = parse_text_fragment("https://example.com/article")
    assert plain_base == "https://example.com/article"
    assert plain_text is None


def test_parse_text_fragment_decodes_special_chars() -> None:
    _base, text = parse_text_fragment(
        "https://example.com/p#:~:text=Pro%20100%3A%205%20hours%2Fweek"
    )
    assert text == "Pro 100: 5 hours/week"


# -- locale / bloqueio --------------------------------------------------------------------------


def test_infer_locale_from_url_segments() -> None:
    assert infer_locale_from_url("https://helpx.adobe.com/br/photoshop/x.html") == "pt-BR"
    assert infer_locale_from_url("https://example.com/pt-br/pagina") == "pt-BR"
    assert infer_locale_from_url("https://example.com/es-mx/pagina") == "es-ES"
    assert infer_locale_from_url("https://example.com/it/pagina") == "it-IT"
    assert infer_locale_from_url("https://example.com/fr-fr/pagina") == "fr-FR"
    assert infer_locale_from_url("https://example.com/de-de/seite") == "de-DE"
    assert infer_locale_from_url("https://openai.com/index/meet-skydive/") == "en-US"
    assert infer_locale_from_url("https://help.openai.com/en/x") == "en-US"
    assert (
        infer_locale_from_url("https://example.com/br/x", default_locale="fr-FR")
        == "fr-FR"
    )


def test_detect_block_reason_cloudflare_and_http() -> None:
    assert (
        detect_block_reason(403, "Just a moment...", "Verify you are human")
        == "cloudflare_or_bot_challenge"
    )
    assert detect_block_reason(403, "Blocked", "short") == "http_403_blocked"
    assert detect_block_reason(200, "Article", "normal article text") is None


def test_detect_block_reason_long_article_no_false_positive() -> None:
    long_body = "This article mentions Cloudflare and access denied in prose. " * 100
    assert len(long_body) >= 4000
    assert detect_block_reason(200, "Meet Skydive", long_body) is None


# -- data URI -------------------------------------------------------------------------------------


def test_decode_data_uri_png_and_mp4(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (255, 0, 0)).save(buffer, format="PNG")
    png_bytes = buffer.getvalue()
    png_uri = "data:image/png;base64," + base64.b64encode(png_bytes).decode()
    png_path, png_kind = decode_data_uri_to_file(png_uri, tmp_path, "img")
    assert png_kind == "image"
    assert png_path.suffix == ".png"
    assert png_path.read_bytes() == png_bytes

    mp4_bytes = b"fake-mp4-bytes"
    mp4_uri = "data:video/mp4;base64," + base64.b64encode(mp4_bytes).decode()
    mp4_path, mp4_kind = decode_data_uri_to_file(mp4_uri, tmp_path, "clip")
    assert mp4_kind == "video"
    assert mp4_path.suffix == ".mp4"
    assert mp4_path.read_bytes() == mp4_bytes
    assert DATA_URI_MIME_EXT["video/mp4"] == ".mp4"


def test_decode_data_uri_rejects_bad_mime_and_oversize(tmp_path: Path) -> None:
    html_uri = "data:text/html;base64," + base64.b64encode(b"<html>").decode()
    with pytest.raises(ValueError):
        decode_data_uri_to_file(html_uri, tmp_path, "page")

    big_uri = "data:video/mp4;base64," + base64.b64encode(b"x" * 100).decode()
    with pytest.raises(ValueError):
        decode_data_uri_to_file(big_uri, tmp_path, "clip", max_bytes=10)
    assert list(tmp_path.iterdir()) == []


# -- os 54 links -------------------------------------------------------------------------


def test_reference_54_links_grouping_and_locales() -> None:
    assert len(REFERENCE_54_LINKS) == 54
    youtube = [url for url in REFERENCE_54_LINKS if "youtube.com/watch" in url]
    assert len(youtube) == 3
    for video_id in ("PTuBIC_1tmc", "suIHOhNhgao", "HyCI00V-rDA"):
        assert any(video_id in url for url in youtube)

    web_links = [url for url in REFERENCE_54_LINKS if url not in youtube]
    assert len(web_links) == 51

    bases = {parse_text_fragment(url)[0] for url in web_links}
    assert len(bases) == 8

    highlights = {parse_text_fragment(url)[1] for url in web_links}
    for expected in (
        "December 14, 2026",
        "26× faster",
        "17×",
        "Pro 100: 5 hours/week",
        "10.4.2 System safeguards",
        "painel Camadas",
        "Task showcase",
        "1.6 hours",
    ):
        assert expected in highlights

    locales = [infer_locale_from_url(url) for url in web_links]
    assert locales.count("pt-BR") == 1
    assert locales.count("en-US") == 50
    adobe_link = next(url for url in web_links if "helpx.adobe.com/br" in url)
    assert infer_locale_from_url(adobe_link) == "pt-BR"
