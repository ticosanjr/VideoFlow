"""Extração leve de metadados base de notícias (sem baixar o corpo da matéria)."""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Iterator
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel, Field

from vf_vault.http_utils import (
    RETRY_DELAYS,
    RETRY_STATUS_CODES,
    build_http_client,
    request_with_retry,
)

_MAX_HTML_BYTES = 2 * 1024 * 1024
_MAX_HEADLINE_CHARS = 180
_MAX_SUMMARY_CHARS = 260
_MAX_KEY_POINT_CHARS = 140
_BINARY_CONTENT_TYPES = frozenset(
    {
        "application/octet-stream",
        "application/pdf",
        "application/zip",
    }
)


class NewsMetadata(BaseModel):
    """Dados base de uma notícia (veículo, título, data, resumo e imagem OG)."""

    url: str
    domain: str
    source_name: str
    headline: str
    summary: str = ""
    published_at: str = ""
    category: str = ""
    image_url: str | None = None
    key_points: list[str] = Field(default_factory=list)


class _NewsHTMLParser(HTMLParser):
    """Parser stdlib que coleta apenas metadados no ``<head>`` e JSON-LD."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.json_ld_blocks: list[str] = []
        self._in_title = False
        self._in_json_ld = False
        self._json_ld_parts: list[str] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        tag_name = tag.lower()
        attr_map = {
            name.lower(): (value or "") for name, value in attrs
        }
        if tag_name == "meta":
            key = (
                attr_map.get("property")
                or attr_map.get("name")
                or attr_map.get("itemprop")
                or ""
            ).strip().lower()
            content = attr_map.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
            return
        if tag_name == "title":
            self._in_title = True
            return
        if tag_name == "script":
            script_type = attr_map.get("type", "").strip().lower()
            if script_type == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_parts = []

    def handle_endtag(self, tag: str) -> None:
        tag_name = tag.lower()
        if tag_name == "title":
            self._in_title = False
        elif tag_name == "script" and self._in_json_ld:
            block = "".join(self._json_ld_parts).strip()
            if block:
                self.json_ld_blocks.append(block)
            self._in_json_ld = False
            self._json_ld_parts = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if self._in_json_ld:
            self._json_ld_parts.append(data)

    @property
    def title(self) -> str:
        return "".join(self.title_parts)


def _clean_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    if limit <= 1:
        return value[:limit]
    return value[: limit - 1].rstrip() + "…"


def _iter_jsonld_dicts(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for nested in value.values():
            yield from _iter_jsonld_dicts(nested)
    elif isinstance(value, list):
        for entry in value:
            yield from _iter_jsonld_dicts(entry)


def _is_news_article(item: dict[str, Any]) -> bool:
    raw_type = item.get("@type")
    types = raw_type if isinstance(raw_type, list) else [raw_type]
    return any(
        isinstance(entry, str) and "article" in entry.casefold()
        for entry in types
    )


def _find_jsonld_article(blocks: list[str]) -> dict[str, Any] | None:
    parsed_dicts: list[dict[str, Any]] = []
    for block in blocks:
        try:
            parsed = json.loads(block)
        except (TypeError, ValueError):
            continue
        parsed_dicts.extend(_iter_jsonld_dicts(parsed))
    for item in parsed_dicts:
        if _is_news_article(item):
            return item
    for item in parsed_dicts:
        if any(
            key in item
            for key in ("headline", "datePublished", "publisher", "description")
        ):
            return item
    return None


def _publisher_name(item: dict[str, Any]) -> str:
    raw = item.get("publisher")
    candidates = raw if isinstance(raw, list) else [raw]
    for candidate in candidates:
        if isinstance(candidate, str):
            cleaned = _clean_text(candidate)
            if cleaned:
                return cleaned
        if isinstance(candidate, dict):
            cleaned = _clean_text(candidate.get("name"))
            if cleaned:
                return cleaned
    return ""


def _jsonld_image(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("url", "contentUrl", "@id"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    if isinstance(value, list):
        for entry in value:
            candidate = _jsonld_image(entry)
            if candidate:
                return candidate
    return ""


def _extract_key_points(summary: str) -> list[str]:
    if not summary:
        return []
    points: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", summary):
        cleaned = sentence.strip(" -•\t")
        if not cleaned or len(cleaned) > _MAX_KEY_POINT_CHARS:
            continue
        points.append(_truncate(cleaned, _MAX_KEY_POINT_CHARS))
        if len(points) >= 2:
            break
    return points


def _is_binary_content_type(content_type: str) -> bool:
    mime = content_type.split(";")[0].strip().lower()
    if not mime:
        return False
    return mime.startswith(("video/", "audio/", "image/")) or mime in (
        _BINARY_CONTENT_TYPES
    )


def _decode_html(raw: bytes, encoding: str | None) -> str:
    selected = encoding or "utf-8"
    try:
        return raw.decode(selected, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _read_limited_stream(response: httpx.Response) -> bytes:
    data = bytearray()
    for chunk in response.iter_bytes():
        if not chunk:
            continue
        remaining = _MAX_HTML_BYTES - len(data)
        if remaining <= 0:
            break
        data.extend(chunk[:remaining])
        if len(data) >= _MAX_HTML_BYTES:
            break
    return bytes(data)


def _retry_after_delay(
    response: httpx.Response,
    fallback: float,
    max_retry_after: float = 5.0,
) -> float:
    raw = response.headers.get("retry-after")
    if raw is not None:
        try:
            value = float(raw)
        except ValueError:
            return float(fallback)
        if math.isfinite(value) and value > 0:
            return min(value, float(max_retry_after))
    return float(fallback)


def _fetch_news_html(
    http_client: httpx.Client,
    url: str,
    timeout: float,
) -> tuple[str, str]:
    stream_method = getattr(http_client, "stream", None)
    if not callable(stream_method):
        response = request_with_retry(http_client, url, timeout=timeout)
        response.raise_for_status()
        if _is_binary_content_type(response.headers.get("content-type", "")):
            raise ValueError("content_type_nao_html")
        raw = bytes(response.content or b"")[:_MAX_HTML_BYTES]
        final_url = str(getattr(response, "url", "") or url)
        encoding = getattr(response, "encoding", None) or getattr(
            response, "charset_encoding", None
        )
        return _decode_html(raw, encoding), final_url
    delays = RETRY_DELAYS
    for attempt in range(len(delays) + 1):
        retry_delay: float | None = None
        try:
            with stream_method("GET", url, timeout=timeout) as response:
                if (
                    response.status_code in RETRY_STATUS_CODES
                    and attempt < len(delays)
                ):
                    retry_delay = _retry_after_delay(response, delays[attempt])
                else:
                    response.raise_for_status()
                    if _is_binary_content_type(
                        response.headers.get("content-type", "")
                    ):
                        raise ValueError("content_type_nao_html")
                    raw = _read_limited_stream(response)
                    final_url = str(getattr(response, "url", "") or url)
                    encoding = getattr(response, "encoding", None) or getattr(
                        response, "charset_encoding", None
                    )
                    return _decode_html(raw, encoding), final_url
        except httpx.TimeoutException:
            if attempt >= len(delays):
                raise
            time.sleep(delays[attempt])
            continue
        if retry_delay is not None:
            time.sleep(retry_delay)
            continue
    raise RuntimeError("stream de notícia sem resposta")  # pragma: no cover


def _extract_metadata(
    http_client: httpx.Client,
    url: str,
    timeout: float,
) -> NewsMetadata:
    html, final_url = _fetch_news_html(http_client, url, timeout)
    return _parse_news_html(html, url=url, final_url=final_url)


def _parse_news_html(html: str, *, url: str, final_url: str) -> NewsMetadata:
    parser = _NewsHTMLParser()
    parser.feed(html)
    parser.close()
    meta = parser.meta

    article = _find_jsonld_article(parser.json_ld_blocks) or {}
    parsed_url = urlparse(url)
    domain = (parsed_url.hostname or "").lower()

    ld_headline = _clean_text(article.get("headline"))
    ld_description = _clean_text(article.get("description"))
    ld_date = _clean_text(article.get("datePublished"))
    ld_section = _clean_text(article.get("articleSection"))
    ld_publisher = _publisher_name(article)

    title = _clean_text(parser.title)
    raw_headline = (
        _clean_text(meta.get("og:title"))
        or _clean_text(meta.get("twitter:title"))
        or ld_headline
        or title
        or domain
    )
    headline = _truncate(raw_headline, _MAX_HEADLINE_CHARS) or domain

    raw_summary = (
        _clean_text(meta.get("og:description"))
        or _clean_text(meta.get("description"))
        or _clean_text(meta.get("twitter:description"))
        or ld_description
    )
    summary = _truncate(raw_summary, _MAX_SUMMARY_CHARS)

    source_name = (
        _clean_text(meta.get("og:site_name"))
        or ld_publisher
        or domain
    )
    published_at = (
        _clean_text(meta.get("article:published_time"))
        or ld_date
    )
    category = (
        _clean_text(meta.get("article:section"))
        or ld_section
    )
    raw_image = (
        _clean_text(meta.get("og:image"))
        or _clean_text(meta.get("twitter:image"))
        or _jsonld_image(article.get("image"))
    )
    image_url: str | None = None
    if raw_image:
        candidate = urljoin(final_url or url, raw_image)
        candidate_parsed = urlparse(candidate)
        if candidate_parsed.scheme in ("http", "https") and candidate_parsed.netloc:
            image_url = candidate

    return NewsMetadata(
        url=url,
        domain=domain,
        source_name=source_name,
        headline=headline,
        summary=summary,
        published_at=published_at,
        category=category,
        image_url=image_url,
        key_points=_extract_key_points(summary),
    )


def extract_news_metadata_from_url(
    url: str,
    *,
    timeout: float = 15.0,
    client: httpx.Client | None = None,
) -> NewsMetadata:
    """Extrai metadados base de uma notícia via GET limitado a 2 MB de HTML."""
    try:
        timeout_value = float(timeout)
    except (TypeError, ValueError) as exc:
        raise ValueError("timeout deve ser finito e > 0") from exc
    if not math.isfinite(timeout_value) or timeout_value <= 0.0:
        raise ValueError("timeout deve ser finito e > 0")
    cleaned_url = str(url).strip()
    parsed = urlparse(cleaned_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"URL de notícia inválida (use http/https): {url!r}")
    if client is not None:
        return _extract_metadata(client, cleaned_url, timeout_value)
    with build_http_client(timeout=timeout_value) as owned_client:
        return _extract_metadata(owned_client, cleaned_url, timeout_value)


__all__ = ["NewsMetadata", "extract_news_metadata_from_url"]
