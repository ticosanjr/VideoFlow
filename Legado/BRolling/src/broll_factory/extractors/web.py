"""Captura limpa de sites e imagens grandes via Playwright (com sessão real)."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urljoin, urlparse

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

from broll_factory.cancellation import OperationCancelledError, check_cancelled
from broll_factory.config import Settings
from broll_factory.extractors.web_utils import (
    canonicalize_url,
    detect_block_reason,
    infer_locale_from_url,
    is_svg_url,
    parse_text_fragment,
)
from broll_factory.http_utils import build_http_client, request_with_retry
from broll_factory.logging_utils import log_event

_MAX_HEIGHT_PX = 8000
_VIEWPORT_WIDTH = 1920
_VIEWPORT_HEIGHT = 1080
_DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_DESKTOP_UA = _DESKTOP_USER_AGENT
_HIDE_CSS = """
html, body { overflow: auto !important; overflow-y: auto !important; height: auto !important; }
[id*="cookie"], [class*="cookie"], [id*="consent"], [class*="consent"],
[aria-label*="cookie" i], [id*="onetrust"], [class*="onetrust"],
[id*="didomi"], [class*="didomi"], [id*="cmp"], [class*="modal-backdrop"],
[id*="locale-modal"], [class*="region-banner"],
.intercom-lightweight-app, #intercom-container {
  display: none !important;
}
"""
_SUFFIX_BY_FORMAT = {
    "PNG": ".png",
    "JPEG": ".jpg",
    "WEBP": ".webp",
    "GIF": ".gif",
}


class WebCaptureError(RuntimeError):
    """Falha ao capturar um site com o Playwright."""


class WebBlockedError(WebCaptureError):
    """Página bloqueada (Cloudflare/CAPTCHA/HTTP) após a espera de challenge."""

    def __init__(
        self,
        url: str,
        reason: str,
        *,
        status_code: int | None = None,
        title: str = "",
        body_text: str = "",
    ) -> None:
        self.url = url
        self.reason = reason
        self.status_code = status_code
        self.title = str(title)
        self.body_text = str(body_text)
        super().__init__(
            f"página bloqueada ({reason}) ao capturar {url}; "
            f"faça login com 'broll-factory web-login {url}' ou configure "
            "WEB_CDP_URL/WEB_USER_DATA_DIR com uma sessão real"
        )

    def diagnostics(self) -> dict[str, object]:
        """Detalhes diagnósticos do bloqueio para o log estruturado."""
        return {
            "reason": self.reason,
            "status_code": self.status_code,
            "title": self.title[:160],
            "body_snippet": self.body_text.strip()[:300],
        }


WebBrowserChannel = Literal["", "chrome", "msedge", "chromium"]
ViewportMode = Literal["desktop", "mobile", "tablet"]

_MOBILE_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)
_VIEWPORTS: dict[str, dict[str, object]] = {
    "desktop": {
        "width": _VIEWPORT_WIDTH,
        "height": _VIEWPORT_HEIGHT,
        "device_scale_factor": 1,
        "is_mobile": False,
        "has_touch": False,
    },
    "mobile": {
        "width": 430,
        "height": 932,
        "device_scale_factor": 2,
        "is_mobile": True,
        "has_touch": True,
    },
    "tablet": {
        "width": 1024,
        "height": 1366,
        "device_scale_factor": 1,
        "is_mobile": True,
        "has_touch": True,
    },
}


def _resolve_viewport(viewport_mode: str) -> dict[str, object]:
    spec = _VIEWPORTS.get(str(viewport_mode))
    if spec is None:
        raise ValueError(f"viewport_mode inválido: {viewport_mode!r}")
    return spec


class WebSessionConfig(BaseModel):
    """Sessão de navegador para capturas (real/CDP/perfil salvo ou padrão)."""

    browser_channel: WebBrowserChannel = ""
    user_data_dir: Path | None = None
    storage_state_path: Path | None = None
    cdp_url: str | None = None
    headless: bool = True
    fallback_headed: bool = True
    challenge_wait_sec: float = 12.0
    locale: str = "auto"
    extension_dirs: list[Path] = Field(default_factory=list)

    @classmethod
    def from_settings(cls, settings: Settings) -> WebSessionConfig:
        return cls(
            browser_channel=settings.web_browser_channel,
            user_data_dir=settings.web_user_data_dir,
            storage_state_path=settings.web_storage_state_path,
            cdp_url=settings.web_cdp_url,
            headless=settings.web_headless,
            fallback_headed=settings.web_fallback_headed,
            challenge_wait_sec=settings.web_challenge_wait_sec,
            locale=settings.web_default_locale,
            extension_dirs=settings.parsed_web_extension_dirs(),
        )


class WebCaptureResult(BaseModel):
    """Resultado de uma captura de site."""

    url: str
    title: str
    screenshot_path: Path
    extracted_images: list[Path] = Field(default_factory=list)
    highlight_text: str | None = None
    highlight_found: bool = False
    recommended_scroll_start_pct: float = 0.0
    recommended_scroll_end_pct: float = 0.65
    matched_excerpt: str = ""
    primary_image_url: str | None = None
    embedded_video_urls: list[str] = Field(default_factory=list)


def _validate_http_url(url: str) -> str:
    candidate = str(url).strip()
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(
            f"URL inválida para captura (apenas http/https): {url!r}"
        )
    return candidate


def _slug_for_url(url: str) -> str:
    parsed = urlparse(url)
    raw = f"{parsed.netloc}{parsed.path}".strip("/")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-").lower()
    return slug[:80] or "website"


def _save_image_bytes(
    content: bytes, output_dir: Path, index: int, min_width: int
) -> Path | None:
    if not content:
        return None
    try:
        with Image.open(io.BytesIO(content)) as image:
            image.load()
            fmt = str(image.format or "PNG")
            transposed = ImageOps.exif_transpose(image)
            width = int(transposed.size[0])
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    if width < min_width:
        return None
    suffix = _SUFFIX_BY_FORMAT.get(fmt.upper(), ".png")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"image_{index:02d}{suffix}"
    target.write_bytes(content)
    return target


def extract_large_images(
    page_images: Sequence[Mapping[str, object]],
    output_dir: Path,
    min_image_width: int = 800,
    max_images: int = 5,
    max_image_bytes: int = 15 * 1024 * 1024,
) -> list[Path]:
    """Baixa/decodifica imagens elegíveis (lista vinda da página) como arquivos."""
    destination_dir = Path(output_dir)
    results: list[Path] = []
    with contextlib.ExitStack() as stack:
        client: httpx.Client | None = None
        for item in page_images:
            if len(results) >= max_images:
                break
            src_obj = item.get("src")
            if not isinstance(src_obj, str) or not src_obj.strip():
                continue
            src = src_obj.strip()
            natural_width = item.get("naturalWidth", item.get("natural_width"))
            if isinstance(natural_width, (int, float)) and int(natural_width) < min_image_width:
                continue
            content: bytes | None = None
            if src.startswith("data:"):
                header, comma, payload = src.partition(",")
                if comma and ";base64" in header:
                    try:
                        content = base64.b64decode(payload, validate=False)
                    except ValueError:
                        continue
                    if len(content) > int(max_image_bytes):
                        continue
            elif src.startswith(("http://", "https://")):
                if client is None:
                    client = stack.enter_context(build_http_client(timeout=15.0))
                try:
                    response = request_with_retry(client, src)
                except httpx.HTTPError:
                    continue
                if response.status_code != 200:
                    continue
                length_header = response.headers.get("content-length")
                if length_header is not None:
                    try:
                        if int(length_header) > int(max_image_bytes):
                            continue
                    except ValueError:
                        pass
                content = response.content
                if len(content) > int(max_image_bytes):
                    continue
            else:
                continue
            if content is None:
                continue
            saved = _save_image_bytes(
                content, destination_dir, len(results) + 1, min_image_width
            )
            if saved is not None:
                results.append(saved)
    return results


def _warmup_lazy_images(page: Any) -> None:
    """Rola a página para disparar lazy-load e volta ao topo (best-effort)."""
    try:
        height_value = page.evaluate("document.documentElement.scrollHeight")
        scroll_height = int(height_value) if isinstance(height_value, (int, float)) else 0
        target = min(scroll_height, _MAX_HEIGHT_PX)
        position = 0
        for _step in range(4):
            position += _VIEWPORT_HEIGHT
            page.evaluate(f"window.scrollTo(0, {int(position)})")
            page.wait_for_timeout(250)
            if position >= target:
                break
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(1500)
    except Exception:
        return


def _validated_storage_state(path: Path | None) -> str | None:
    if path is None:
        return None
    candidate = Path(path)
    if not candidate.exists():
        return None
    try:
        json.loads(candidate.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise WebCaptureError(
            f"storage_state inválido em {candidate}: {exc}"
        ) from exc
    return str(candidate)


StealthScript = """
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
Object.defineProperty(navigator, 'languages', { get: () => __LANGUAGES__ });
"""


@contextlib.contextmanager
def _open_web_page(
    driver: Any,
    session: WebSessionConfig,
    locale: str,
    viewport_mode: ViewportMode = "desktop",
) -> Iterator[Any]:
    """Abre uma página com a sessão configurada (CDP/perfil persistente/padrão)."""
    channel = session.browser_channel or None
    stealth_args = ["--disable-blink-features=AutomationControlled"]
    languages_json = json.dumps([locale, "en"])
    viewport_spec = _resolve_viewport(viewport_mode)
    viewport_obj = {
        "width": int(str(viewport_spec["width"])),
        "height": int(str(viewport_spec["height"])),
    }
    dsf = int(str(viewport_spec["device_scale_factor"]))
    is_mobile = bool(viewport_spec["is_mobile"])
    has_touch = bool(viewport_spec["has_touch"])
    user_agent = (
        _MOBILE_USER_AGENT
        if viewport_mode == "mobile"
        else _DESKTOP_USER_AGENT
    )
    extension_paths: list[Path] = []
    if session.extension_dirs and not session.cdp_url:
        for raw_dir in session.extension_dirs:
            candidate = Path(raw_dir).expanduser()
            if not candidate.exists() or not candidate.is_dir():
                raise FileNotFoundError(
                    f"diretório de extensão web não encontrado: {candidate}"
                )
            extension_paths.append(candidate)
    extension_args = list(stealth_args)
    if extension_paths:
        joined = ",".join(str(path) for path in extension_paths)
        extension_args.extend(
            [
                f"--disable-extensions-except={joined}",
                f"--load-extension={joined}",
            ]
        )
    browser: Any = None
    context: Any = None
    page: Any = None
    owns_browser = False
    owns_context = False
    is_cdp = False
    temp_profile_dir: Path | None = None
    try:
        if session.cdp_url:
            is_cdp = True
            try:
                browser = driver.chromium.connect_over_cdp(session.cdp_url)
            except Exception as exc:
                raise WebCaptureError(
                    "falha ao conectar via CDP em "
                    f"{session.cdp_url}; abra o Chrome/Edge com "
                    "--remote-debugging-port=9222 e tente novamente: " + str(exc)
                ) from exc
            contexts = list(getattr(browser, "contexts", []) or [])
            if contexts:
                context = contexts[0]
            else:
                context = browser.new_context(
                    viewport=viewport_obj,
                    device_scale_factor=dsf,
                    is_mobile=is_mobile,
                    has_touch=has_touch,
                    locale=locale,
                    user_agent=user_agent,
                )
                owns_context = True
            page = context.new_page()
            if viewport_mode != "desktop":
                with contextlib.suppress(Exception):
                    page.set_viewport_size(viewport_obj)
        elif extension_paths:
            if session.user_data_dir is not None:
                profile_dir = Path(session.user_data_dir)
                profile_dir.mkdir(parents=True, exist_ok=True)
            else:
                temp_profile_dir = Path(
                    tempfile.mkdtemp(prefix="broll-web-ext-")
                )
                profile_dir = temp_profile_dir
            try:
                context = driver.chromium.launch_persistent_context(
                    str(profile_dir),
                    headless=False,
                    channel=channel,
                    viewport=viewport_obj,
                    device_scale_factor=dsf,
                    is_mobile=is_mobile,
                    has_touch=has_touch,
                    user_agent=user_agent,
                    locale=locale,
                    args=extension_args,
                )
            except Exception as exc:
                raise WebCaptureError(
                    "falha ao abrir contexto com extensões web "
                    f"({', '.join(str(p) for p in extension_paths)}): {exc}"
                ) from exc
            owns_context = True
            page = context.new_page()
        elif session.user_data_dir is not None:
            user_data_dir = Path(session.user_data_dir)
            user_data_dir.mkdir(parents=True, exist_ok=True)
            try:
                context = driver.chromium.launch_persistent_context(
                    str(user_data_dir),
                    headless=bool(session.headless),
                    channel=channel,
                    viewport=viewport_obj,
                    device_scale_factor=dsf,
                    is_mobile=is_mobile,
                    has_touch=has_touch,
                    user_agent=user_agent,
                    locale=locale,
                    args=stealth_args,
                )
            except Exception as exc:
                raise WebCaptureError(
                    f"falha ao abrir perfil persistente {user_data_dir}: {exc}"
                ) from exc
            owns_context = True
            page = context.new_page()
        else:
            storage_state = _validated_storage_state(session.storage_state_path)
            try:
                browser = driver.chromium.launch(
                    headless=bool(session.headless),
                    channel=channel,
                    args=stealth_args,
                )
            except Exception as exc:
                raise WebCaptureError(
                    "falha ao iniciar o Chromium; execute "
                    "'playwright install chromium': " + str(exc)
                ) from exc
            owns_browser = True
            context = browser.new_context(
                viewport=viewport_obj,
                device_scale_factor=dsf,
                is_mobile=is_mobile,
                has_touch=has_touch,
                locale=locale,
                storage_state=storage_state,
                user_agent=user_agent,
                extra_http_headers={"Accept-Language": f"{locale},en;q=0.9"},
            )
            owns_context = True
            page = context.new_page()
        with contextlib.suppress(Exception):
            context.add_init_script(
                StealthScript.replace("__LANGUAGES__", languages_json)
            )
        yield page
    finally:
        if page is not None:
            with contextlib.suppress(Exception):
                page.close()
        if owns_context and context is not None and not is_cdp:
            with contextlib.suppress(Exception):
                context.close()
        if owns_browser and browser is not None:
            with contextlib.suppress(Exception):
                browser.close()
        if temp_profile_dir is not None:
            with contextlib.suppress(OSError):
                shutil.rmtree(temp_profile_dir, ignore_errors=True)


def _page_title_and_body(page: Any) -> tuple[str, str]:
    try:
        title = str(page.title() or "")
    except Exception:
        title = ""
    try:
        body_text = page.evaluate(
            "() => (document.body ? document.body.innerText : '')"
        )
    except Exception:
        body_text = ""
    return (title, str(body_text or ""))


def _detect_block_on_page(page: Any, status_code: int | None) -> str | None:
    title, body_text = _page_title_and_body(page)
    return detect_block_reason(status_code, title, body_text)


def _safe_canonical(url: str) -> str:
    try:
        return canonicalize_url(url)
    except ValueError:
        return str(url)


def _navigate_and_verify(
    page: Any,
    url: str,
    timeout_ms: int,
    challenge_wait_sec: float,
    cancel_event: threading.Event | None = None,
) -> int | None:
    check_cancelled(cancel_event, "web_navigate")
    response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    status_code = int(response.status) if response is not None else None
    with contextlib.suppress(Exception):
        page.wait_for_load_state("networkidle", timeout=4000)
    reason = _detect_block_on_page(page, status_code)
    waited = 0.0
    while reason is not None and waited < float(challenge_wait_sec):
        check_cancelled(cancel_event, "web_challenge_wait")
        page.wait_for_timeout(1000)
        waited += 1.0
        reason = _detect_block_on_page(page, status_code)
    if reason is not None:
        title, body_text = _page_title_and_body(page)
        raise WebBlockedError(
            url,
            reason,
            status_code=status_code,
            title=title,
            body_text=body_text,
        )
    return status_code


_HIGHLIGHT_SCRIPT = """
(needleRaw) => {
  const MARK_STYLE =
    "background:rgba(255,213,79,.55);color:inherit;border-radius:3px;padding:0 2px;";
  document.querySelectorAll('mark[data-broll-hl="1"]').forEach((mark) => {
    const parent = mark.parentNode;
    if (!parent) { return; }
    while (mark.firstChild) { parent.insertBefore(mark.firstChild, mark); }
    parent.removeChild(mark);
    parent.normalize();
  });
  const pageHeight = document.documentElement.scrollHeight || 0;
  const notFound = { found: false, top: 0, height: 0, pageHeight: pageHeight, excerpt: "" };
  function mapChar(ch) {
    if (ch === "×" || ch === "✕" || ch === "✖") { return "x"; }
    if (ch === "‘" || ch === "’" || ch === "‚") { return "'"; }
    if (ch === "“" || ch === "”" || ch === "„") { return '"'; }
    return ch;
  }
  function buildNorm(text) {
    const src = String(text || "");
    let norm = "";
    const map = [];
    for (let i = 0; i < src.length; i++) {
      let ch = mapChar(src[i]);
      if (/\\s/.test(ch)) {
        if (norm && !norm.endsWith(" ")) { norm += " "; map.push(i); }
        continue;
      }
      ch = ch.toLowerCase();
      norm += ch;
      map.push(i);
    }
    while (norm.endsWith(" ")) { norm = norm.slice(0, -1); map.pop(); }
    return { norm: norm, map: map };
  }
  const needle = buildNorm(needleRaw).norm;
  if (!needle || !document.body) { return notFound; }
  function markRange(node, start, end) {
    const mark = document.createElement("mark");
    mark.setAttribute("data-broll-hl", "1");
    mark.setAttribute("style", MARK_STYLE);
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, end);
    range.surroundContents(mark);
    return mark;
  }
  function collectTextNodes(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    const nodes = [];
    let current = walker.nextNode();
    while (current) {
      if (current.textContent && current.textContent.trim()) { nodes.push(current); }
      current = walker.nextNode();
    }
    return nodes;
  }
  function resultFor(element, excerptText) {
    const rect = element.getBoundingClientRect();
    return {
      found: true,
      top: rect.top + window.scrollY,
      height: rect.height || 0,
      pageHeight: pageHeight,
      excerpt: String(excerptText || "").slice(0, 240),
    };
  }
  // Passo A: ocorrência em um único nó de texto.
  const allNodes = collectTextNodes(document.body);
  for (const node of allNodes) {
    const built = buildNorm(node.textContent);
    const idx = built.norm.indexOf(needle);
    if (idx >= 0) {
      const origStart = built.map[idx];
      const origEnd = built.map[idx + needle.length - 1] + 1;
      try {
        const mark = markRange(node, origStart, origEnd);
        return resultFor(mark, node.textContent);
      } catch (e) { /* tenta o fallback cross-node */ }
    }
  }
  // Passo B: cross-node dentro do menor bloco semântico que contém o trecho.
  const blocks = Array.from(
    document.querySelectorAll(
      "p, li, td, th, tr, table, section, article, h1, h2, h3, h4, blockquote, dd, dt, div"
    )
  ).filter((block) => block.innerText && block.innerText.trim());
  blocks.sort((a, b) => (a.innerText || "").length - (b.innerText || "").length);
  for (const block of blocks) {
    const blockNodes = collectTextNodes(block);
    const parts = [];
    let combined = "";
    let combinedMap = [];
    blockNodes.forEach((node, partIndex) => {
      const built = buildNorm(node.textContent);
      if (partIndex > 0) {
        combined += " ";
        combinedMap.push(null);
      }
      const base = combined.length;
      combined += built.norm;
      built.map.forEach((origIndex, localIndex) => {
        combinedMap.push({ part: partIndex, local: localIndex, base: base });
      });
      parts.push({ node: node, built: built, base: base });
    });
    const idx = combined.indexOf(needle);
    if (idx < 0) { continue; }
    const matchEnd = idx + needle.length;
    const segments = [];
    parts.forEach((part, partIndex) => {
      const segStart = Math.max(idx, part.base);
      const segEnd = Math.min(matchEnd, part.base + part.built.norm.length);
      if (segEnd <= segStart) { return; }
      const localStart = segStart - part.base;
      const localEnd = segEnd - part.base;
      segments.push({
        partIndex: partIndex,
        node: part.node,
        built: part.built,
        origStart: part.built.map[localStart],
        origEnd: part.built.map[localEnd - 1] + 1,
      });
    });
    const excerptStart = Math.max(0, idx - 40);
    const excerptEnd = Math.min(combined.length, matchEnd + 80);
    const excerpt = combined.slice(excerptStart, excerptEnd);
    let firstMark = null;
    try {
      for (let s = segments.length - 1; s >= 0; s--) {
        const segment = segments[s];
        const mark = markRange(segment.node, segment.origStart, segment.origEnd);
        if (s === 0) { firstMark = mark; }
      }
    } catch (e) { firstMark = null; }
    if (firstMark) { return resultFor(firstMark, excerpt); }
    block.setAttribute("data-broll-hl", "1");
    block.setAttribute("style", MARK_STYLE);
    return resultFor(block, excerpt);
  }
  return notFound;
}
"""


def _apply_passage_highlight(page: Any, highlight_text: str) -> dict[str, Any]:
    try:
        result = page.evaluate(_HIGHLIGHT_SCRIPT, highlight_text)
    except Exception:
        return {"found": False, "top": 0, "height": 0, "pageHeight": 0, "excerpt": ""}
    return result if isinstance(result, dict) else {}


def _recommended_window(info: dict[str, Any]) -> tuple[float, float]:
    if not info.get("found"):
        return (0.0, 0.65)
    page_height = float(info.get("pageHeight") or 0)
    if page_height <= 0:
        return (0.0, 0.65)
    center = (float(info.get("top") or 0) + float(info.get("height") or 0) / 2.0) / page_height
    span = 0.3
    start = min(max(center - span / 2.0, 0.0), 1.0 - span)
    return (round(start, 4), round(start + span, 4))


def _take_screenshot(page: Any, path: Path, page_height: int, clip_y: int = 0) -> None:
    if page_height > _MAX_HEIGHT_PX:
        start_y = max(0, min(int(clip_y), page_height - _MAX_HEIGHT_PX))
        page.screenshot(
            path=str(path),
            full_page=True,
            clip={
                "x": 0,
                "y": start_y,
                "width": _VIEWPORT_WIDTH,
                "height": min(_MAX_HEIGHT_PX, page_height - start_y),
            },
        )
    else:
        page.screenshot(path=str(path), full_page=True)


def _resolve_session_and_locale(
    url: str, locale: str | None, session: WebSessionConfig | None
) -> tuple[WebSessionConfig, str]:
    resolved_session = session or WebSessionConfig.from_settings(Settings())
    requested = locale if locale is not None else resolved_session.locale
    resolved_locale = infer_locale_from_url(url, requested or "auto")
    return resolved_session, resolved_locale


def _collect_page_image_infos(page: Any) -> list[Mapping[str, object]]:
    infos: list[Mapping[str, object]] = []
    try:
        raw_images = page.evaluate(
            """() => Array.from(document.images).map((img) => ({
                src: img.currentSrc || img.src,
                naturalWidth: img.naturalWidth
            }))"""
        )
    except Exception:
        return infos
    if isinstance(raw_images, list):
        for entry in raw_images:
            if isinstance(entry, dict):
                infos.append({str(k): v for k, v in entry.items()})
    return infos


_VIDEO_RESPONSE_CONTENT_TYPES: tuple[str, ...] = (
    "video/mp4",
    "video/webm",
    "application/vnd.apple.mpegurl",
    "application/x-mpegurl",
)


def _normalize_media_url(raw: object, base_url: str) -> str:
    if not isinstance(raw, str):
        return ""
    value = raw.strip()
    if not value or value.startswith(("data:", "blob:", "javascript:")):
        return ""
    resolved = urljoin(base_url, value)
    parsed = urlparse(resolved)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return resolved


def _canonical_media_key(url: str) -> str:
    try:
        return canonicalize_url(url)
    except ValueError:
        return ""


def _append_unique_url(
    items: list[str], value: str, seen: set[str] | None = None
) -> None:
    if not value or not value.startswith(("http://", "https://")):
        return
    key = _canonical_media_key(value) or value
    if seen is not None:
        if key in seen:
            return
        seen.add(key)
    else:
        existing_keys = {_canonical_media_key(item) or item for item in items}
        if key in existing_keys:
            return
    items.append(value)


def _response_is_video(response: Any) -> bool:
    url = ""
    with contextlib.suppress(Exception):
        url = str(response.url or "")
    if not url:
        return False
    content_type = ""
    with contextlib.suppress(Exception):
        headers = response.headers
        if isinstance(headers, Mapping):
            content_type = str(headers.get("content-type", "")).lower()
    if any(marker in content_type for marker in _VIDEO_RESPONSE_CONTENT_TYPES):
        return True
    path = urlparse(url).path.lower()
    return path.endswith((".mp4", ".webm", ".m3u8"))


def _track_video_response(response: Any, tracked: list[str]) -> None:
    try:
        if not _response_is_video(response):
            return
        url = str(response.url or "").strip()
        _append_unique_url(tracked, url)
    except Exception:
        return


def _attach_video_response_listener(page: Any, tracked: list[str]) -> None:
    try:
        page.on(
            "response",
            lambda response: _track_video_response(response, tracked),
        )
    except Exception:
        return


_MEDIA_INFO_SCRIPT = """
() => {
  const metaCandidates = [];
  document.querySelectorAll(
    'meta[property="og:image"], meta[name="og:image"], ' +
    'meta[name="twitter:image"], meta[property="twitter:image"]'
  ).forEach((meta) => {
    const content = String(meta.getAttribute("content") || "").trim();
    if (content) { metaCandidates.push(content); }
  });
  let hero = "";
  const explicit = document.querySelector(
    'article img, main img, img[class*="hero" i], img[id*="hero" i]'
  );
  if (explicit) {
    hero = explicit.currentSrc || explicit.src || explicit.getAttribute("src") || "";
  }
  let bestRaster = "";
  let bestArea = -1;
  document.querySelectorAll("img").forEach((img) => {
    const src = img.currentSrc || img.src || img.getAttribute("src") || "";
    const width = Number(img.naturalWidth || 0);
    const height = Number(img.naturalHeight || 0);
    if (!src || width < 320 || height < 180) { return; }
    const area = width * height;
    if (area > bestArea) {
      bestArea = area;
      bestRaster = src;
    }
  });
  if (!hero && !metaCandidates.length) { hero = bestRaster; }
  const videos = [];
  document.querySelectorAll("video").forEach((v) => {
    const src = v.currentSrc || v.src || v.getAttribute("src") || "";
    if (src) { videos.push(src); }
  });
  document.querySelectorAll("video source[src]").forEach((s) => {
    const src = s.src || s.getAttribute("src") || "";
    if (src) { videos.push(src); }
  });
  document.querySelectorAll("iframe[src]").forEach((frame) => {
    const src = frame.src || frame.getAttribute("src") || "";
    if (/youtube(?:-nocookie)?\\.com|youtu\\.be|vimeo\\.com/i.test(src)) {
      videos.push(src);
    }
  });
  return {
    primary: metaCandidates.length ? metaCandidates[0] : hero,
    primary_candidates: metaCandidates,
    best_raster: bestRaster,
    videos: videos
  };
}
"""


def _is_svg_candidate(value: str) -> bool:
    return is_svg_url(value) or value.strip().casefold().startswith(
        "data:image/svg"
    )


def _select_primary_image_url(
    raw_info: Mapping[str, object], base_url: str
) -> str | None:
    candidates: list[object] = []
    raw_candidates = raw_info.get("primary_candidates")
    if isinstance(raw_candidates, list):
        candidates.extend(raw_candidates)
    primary_raw = raw_info.get("primary")
    if primary_raw is not None:
        candidates.append(primary_raw)
    for candidate_obj in candidates:
        if not isinstance(candidate_obj, str):
            continue
        candidate = candidate_obj.strip()
        if not candidate or _is_svg_candidate(candidate):
            continue
        normalized = _normalize_media_url(candidate, base_url)
        if normalized and not is_svg_url(normalized):
            return normalized
    best_raster = raw_info.get("best_raster")
    if isinstance(best_raster, str):
        best = best_raster.strip()
        if best and not _is_svg_candidate(best):
            normalized_best = _normalize_media_url(best, base_url)
            if normalized_best and not is_svg_url(normalized_best):
                return normalized_best
    return None


def _collect_page_media_info(
    page: Any,
    base_url: str,
    response_urls: Sequence[str],
) -> tuple[str | None, list[str]]:
    raw_info: object = {}
    try:
        raw_info = page.evaluate(_MEDIA_INFO_SCRIPT)
    except Exception:
        raw_info = {}
    primary_image_url: str | None = None
    embedded_video_urls: list[str] = []
    seen_video_keys: set[str] = set()
    if isinstance(raw_info, dict):
        primary_image_url = _select_primary_image_url(raw_info, base_url)
        raw_videos = raw_info.get("videos")
        if isinstance(raw_videos, list):
            for raw_video in raw_videos:
                normalized = _normalize_media_url(raw_video, base_url)
                _append_unique_url(
                    embedded_video_urls, normalized, seen_video_keys
                )
    for raw_url in response_urls:
        normalized = _normalize_media_url(raw_url, base_url)
        _append_unique_url(embedded_video_urls, normalized, seen_video_keys)
    return primary_image_url, embedded_video_urls


def _page_height(page: Any) -> int:
    try:
        value = page.evaluate("document.documentElement.scrollHeight")
    except Exception:
        return 0
    return int(value) if isinstance(value, (int, float)) else 0


def capture_website(
    url: str,
    output_dir: Path,
    extract_images: bool = False,
    min_image_width: int = 800,
    max_images: int = 5,
    timeout_ms: int = 25000,
    *,
    highlight_text: str | None = None,
    locale: str | None = None,
    session: WebSessionConfig | None = None,
    viewport_mode: ViewportMode = "desktop",
    cancel_event: threading.Event | None = None,
) -> WebCaptureResult:
    """Captura um site (tela cheia ou janela do destaque), ocultando banners."""
    target_url = _validate_http_url(url)
    if timeout_ms <= 0:
        raise ValueError("timeout_ms deve ser > 0")
    if max_images < 0 or min_image_width < 0:
        raise ValueError("max_images e min_image_width devem ser >= 0")
    _resolve_viewport(viewport_mode)
    base_url, fragment_text = parse_text_fragment(target_url)
    effective_highlight = highlight_text if highlight_text is not None else fragment_text
    resolved_session, resolved_locale = _resolve_session_and_locale(
        target_url, locale, session
    )
    destination_dir = Path(output_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = destination_dir / f"{_slug_for_url(base_url)}.png"
    check_cancelled(cancel_event, "web_capture_start")
    started_at = time.monotonic()
    log_event(
        "INFO",
        "web",
        "web_capture_start",
        f"captura de {base_url}",
        url=base_url,
        canonical_url=_safe_canonical(base_url),
        stage="web_capture",
        details={"extract_images": bool(extract_images)},
    )

    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise WebCaptureError(
            "Playwright não instalado; execute 'pip install playwright' e "
            "'playwright install chromium'"
        ) from exc

    title = ""
    page_image_infos: list[Mapping[str, object]] = []
    highlight_info: dict[str, Any] = {}
    response_video_urls: list[str] = []
    primary_image_url: str | None = None
    embedded_video_urls: list[str] = []
    try:
        with sync_playwright() as driver, _open_web_page(
            driver, resolved_session, resolved_locale, viewport_mode=viewport_mode
        ) as page:
                _attach_video_response_listener(page, response_video_urls)
                _navigate_and_verify(
                    page,
                    base_url,
                    timeout_ms,
                    resolved_session.challenge_wait_sec,
                    cancel_event,
                )
                page.add_style_tag(content=_HIDE_CSS)
                _warmup_lazy_images(page)
                title = str(page.title() or "")
                primary_image_url, embedded_video_urls = _collect_page_media_info(
                    page, base_url, response_video_urls
                )
                if extract_images:
                    page_image_infos = _collect_page_image_infos(page)
                if effective_highlight:
                    highlight_info = _apply_passage_highlight(
                        page, effective_highlight
                    )
                    found_word = (
                        "encontrado" if highlight_info.get("found") else "não encontrado"
                    )
                    log_event(
                        "DEBUG",
                        "web",
                        "web_passage_highlight",
                        f"destaque {found_word}",
                        url=base_url,
                        canonical_url=_safe_canonical(base_url),
                        stage="web_highlight",
                        details={
                            "highlight_found": bool(highlight_info.get("found")),
                            "highlight_text": str(effective_highlight),
                        },
                    )
                page_height = _page_height(page)
                clip_y = 0
                if page_height > _MAX_HEIGHT_PX and highlight_info.get("found"):
                    clip_y = int(
                        float(highlight_info.get("top") or 0) - _VIEWPORT_HEIGHT * 0.25
                    )
                _take_screenshot(page, screenshot_path, page_height, clip_y)
    except OperationCancelledError:
        log_event(
            "WARNING",
            "web",
            "web_capture_cancelled",
            f"captura cancelada: {base_url}",
            url=base_url,
            canonical_url=_safe_canonical(base_url),
            stage="web_capture",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
        )
        raise
    except WebBlockedError as exc:
        log_event(
            "WARNING",
            "web",
            "web_capture_blocked",
            f"página bloqueada ({exc.reason}): {base_url}",
            url=base_url,
            canonical_url=_safe_canonical(base_url),
            stage="web_capture",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
            details=exc.diagnostics(),
        )
        raise
    except WebCaptureError:
        raise
    except PlaywrightError as exc:
        raise WebCaptureError(f"falha ao capturar {target_url}: {exc}") from exc

    extracted: list[Path] = []
    if extract_images:
        extracted = extract_large_images(
            page_image_infos,
            destination_dir / "images",
            min_image_width=min_image_width,
            max_images=max_images,
        )
    start_pct, end_pct = _recommended_window(highlight_info)
    log_event(
        "INFO",
        "web",
        "web_capture_ok",
        f"captura concluída: {base_url}",
        url=base_url,
        canonical_url=_safe_canonical(base_url),
        stage="web_capture",
        duration_ms=(time.monotonic() - started_at) * 1000.0,
        details={"highlight_found": bool(highlight_info.get("found"))},
    )
    return WebCaptureResult(
        url=target_url,
        title=title,
        screenshot_path=screenshot_path,
        extracted_images=extracted,
        highlight_text=effective_highlight,
        highlight_found=bool(highlight_info.get("found")),
        recommended_scroll_start_pct=start_pct,
        recommended_scroll_end_pct=end_pct,
        matched_excerpt=str(highlight_info.get("excerpt") or ""),
        primary_image_url=primary_image_url,
        embedded_video_urls=embedded_video_urls,
    )


def _capture_passages_once(
    *,
    target_url: str,
    base_url: str,
    passages: Sequence[str | None],
    fragment_text: str | None,
    destination_dir: Path,
    slug: str,
    session: WebSessionConfig,
    locale: str,
    timeout_ms: int,
    cancel_event: threading.Event | None,
    viewport_mode: ViewportMode = "desktop",
) -> list[WebCaptureResult]:
    """Executa um ciclo único de captura (abre o navegador e tira as passagens)."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise WebCaptureError(
            "Playwright não instalado; execute 'pip install playwright' e "
            "'playwright install chromium'"
        ) from exc

    results: list[WebCaptureResult] = []
    response_video_urls: list[str] = []
    try:
        with sync_playwright() as driver, _open_web_page(
            driver, session, locale, viewport_mode=viewport_mode
        ) as page:
            _attach_video_response_listener(page, response_video_urls)
            _navigate_and_verify(
                page,
                base_url,
                timeout_ms,
                session.challenge_wait_sec,
                cancel_event,
            )
            page.add_style_tag(content=_HIDE_CSS)
            _warmup_lazy_images(page)
            title = str(page.title() or "")
            primary_image_url, embedded_video_urls = _collect_page_media_info(
                page, base_url, response_video_urls
            )
            page_height = _page_height(page)
            for index, passage in enumerate(passages, start=1):
                check_cancelled(cancel_event, "web_passage")
                effective_highlight = (
                    passage if passage is not None else fragment_text
                )
                highlight_info: dict[str, Any] = {}
                if effective_highlight:
                    highlight_info = _apply_passage_highlight(
                        page, effective_highlight
                    )
                    found_word = (
                        "encontrado"
                        if highlight_info.get("found")
                        else "não encontrado"
                    )
                    log_event(
                        "DEBUG",
                        "web",
                        "web_passage_highlight",
                        f"passagem {index}: destaque {found_word}",
                        url=base_url,
                        canonical_url=_safe_canonical(base_url),
                        stage="web_highlight",
                        details={
                            "passage_index": int(index),
                            "highlight_found": bool(highlight_info.get("found")),
                            "highlight_text": str(effective_highlight),
                        },
                    )
                clip_y = 0
                if page_height > _MAX_HEIGHT_PX and highlight_info.get("found"):
                    clip_y = int(
                        float(highlight_info.get("top") or 0)
                        - _VIEWPORT_HEIGHT * 0.25
                    )
                shot_path = destination_dir / f"{slug}-{index:02d}.png"
                _take_screenshot(page, shot_path, page_height, clip_y)
                start_pct, end_pct = _recommended_window(highlight_info)
                results.append(
                    WebCaptureResult(
                        url=base_url,
                        title=title,
                        screenshot_path=shot_path,
                        extracted_images=[],
                        highlight_text=effective_highlight,
                        highlight_found=bool(highlight_info.get("found")),
                        recommended_scroll_start_pct=start_pct,
                        recommended_scroll_end_pct=end_pct,
                        matched_excerpt=str(highlight_info.get("excerpt") or ""),
                        primary_image_url=primary_image_url,
                        embedded_video_urls=list(embedded_video_urls),
                    )
                )
    except (OperationCancelledError, WebBlockedError, WebCaptureError):
        raise
    except PlaywrightError as exc:
        raise WebCaptureError(f"falha ao capturar {target_url}: {exc}") from exc
    return results


def _should_retry_headed(session: WebSessionConfig) -> bool:
    return bool(session.headless and session.fallback_headed and not session.cdp_url)


def _headed_retry_session(session: WebSessionConfig) -> WebSessionConfig:
    channel: WebBrowserChannel = (
        session.browser_channel
        if session.browser_channel in ("chrome", "msedge")
        else ""
    )
    return session.model_copy(
        update={
            "headless": False,
            "fallback_headed": False,
            "browser_channel": channel,
        }
    )


def capture_website_passages(
    url: str,
    passages: Sequence[str | None],
    output_dir: Path,
    *,
    timeout_ms: int = 25000,
    locale: str | None = None,
    session: WebSessionConfig | None = None,
    viewport_mode: ViewportMode = "desktop",
    cancel_event: threading.Event | None = None,
) -> list[WebCaptureResult]:
    """Abre ``base_url`` uma vez e gera 1 screenshot por passagem, na ordem."""
    target_url = _validate_http_url(url)
    if timeout_ms <= 0:
        raise ValueError("timeout_ms deve ser > 0")
    _resolve_viewport(viewport_mode)
    base_url, fragment_text = parse_text_fragment(target_url)
    resolved_session, resolved_locale = _resolve_session_and_locale(
        target_url, locale, session
    )
    destination_dir = Path(output_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    slug = _slug_for_url(base_url)
    check_cancelled(cancel_event, "web_capture_start")
    started_at = time.monotonic()
    log_event(
        "INFO",
        "web",
        "web_capture_start",
        f"captura de {len(passages)} passagem(ns): {base_url}",
        url=base_url,
        canonical_url=_safe_canonical(base_url),
        stage="web_capture",
        details={"passages": int(len(passages))},
    )
    results: list[WebCaptureResult] = []
    try:
        try:
            results = _capture_passages_once(
                target_url=target_url,
                base_url=base_url,
                passages=passages,
                fragment_text=fragment_text,
                destination_dir=destination_dir,
                slug=slug,
                session=resolved_session,
                locale=resolved_locale,
                timeout_ms=timeout_ms,
                cancel_event=cancel_event,
                viewport_mode=viewport_mode,
            )
        except WebBlockedError as blocked:
            if not _should_retry_headed(resolved_session):
                raise
            retry_session = _headed_retry_session(resolved_session)
            log_event(
                "WARNING",
                "web",
                "web_capture_retry_headed",
                f"bloqueio ({blocked.reason}); tentando modo visível: {base_url}",
                url=base_url,
                canonical_url=_safe_canonical(base_url),
                stage="web_retry_headed",
                details={
                    "reason": blocked.reason,
                    "headless": False,
                    "channel": retry_session.browser_channel,
                },
            )
            try:
                results = _capture_passages_once(
                    target_url=target_url,
                    base_url=base_url,
                    passages=passages,
                    fragment_text=fragment_text,
                    destination_dir=destination_dir,
                    slug=slug,
                    session=retry_session,
                    locale=resolved_locale,
                    timeout_ms=timeout_ms,
                    cancel_event=cancel_event,
                    viewport_mode=viewport_mode,
                )
            except OperationCancelledError:
                raise
            except Exception:
                if retry_session.browser_channel:
                    try:
                        chromium_session = retry_session.model_copy(
                            update={"browser_channel": ""}
                        )
                        results = _capture_passages_once(
                            target_url=target_url,
                            base_url=base_url,
                            passages=passages,
                            fragment_text=fragment_text,
                            destination_dir=destination_dir,
                            slug=slug,
                            session=chromium_session,
                            locale=resolved_locale,
                            timeout_ms=timeout_ms,
                            cancel_event=cancel_event,
                            viewport_mode=viewport_mode,
                        )
                    except OperationCancelledError:
                        raise
                    except Exception:
                        raise blocked from None
                else:
                    raise blocked from None
    except OperationCancelledError:
        log_event(
            "WARNING",
            "web",
            "web_capture_cancelled",
            f"captura cancelada: {base_url}",
            url=base_url,
            canonical_url=_safe_canonical(base_url),
            stage="web_capture",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
            details={"passages_completed": int(len(results))},
        )
        raise
    except WebBlockedError as exc:
        log_event(
            "WARNING",
            "web",
            "web_capture_blocked",
            f"página bloqueada ({exc.reason}): {base_url}",
            url=base_url,
            canonical_url=_safe_canonical(base_url),
            stage="web_capture",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
            details=exc.diagnostics(),
        )
        raise
    except WebCaptureError:
        raise
    log_event(
        "INFO",
        "web",
        "web_capture_ok",
        f"captura de {len(results)} passagem(ns) concluída: {base_url}",
        url=base_url,
        canonical_url=_safe_canonical(base_url),
        stage="web_capture",
        duration_ms=(time.monotonic() - started_at) * 1000.0,
        details={"passages": int(len(results))},
    )
    return results

def open_interactive_login_session(
    url: str,
    *,
    storage_state_path: Path | None = None,
    user_data_dir: Path | None = None,
    browser_channel: WebBrowserChannel = "",
    wait_for_enter: Callable[[], None] | None = None,
) -> Path:
    """Abre janela visível para login manual e salva a sessão (state ou perfil)."""
    target_url = _validate_http_url(url)
    if storage_state_path is None and user_data_dir is None:
        raise ValueError(
            "informe storage_state_path ou user_data_dir para salvar a sessão"
        )
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise WebCaptureError(
            "Playwright não instalado; execute 'pip install playwright' e "
            "'playwright install chromium'"
        ) from exc
    channel = browser_channel or None
    saved_path: Path | None = None
    with sync_playwright() as driver:
        browser: Any = None
        context: Any = None
        page: Any = None
        try:
            if user_data_dir is not None:
                profile_dir = Path(user_data_dir)
                profile_dir.mkdir(parents=True, exist_ok=True)
                context = driver.chromium.launch_persistent_context(
                    str(profile_dir),
                    headless=False,
                    channel=channel,
                    viewport={"width": _VIEWPORT_WIDTH, "height": _VIEWPORT_HEIGHT},
                    locale="pt-BR",
                )
                page = context.new_page()
                saved_path = profile_dir
            else:
                browser = driver.chromium.launch(headless=False, channel=channel)
                context = browser.new_context(
                    viewport={"width": _VIEWPORT_WIDTH, "height": _VIEWPORT_HEIGHT},
                    locale="pt-BR",
                )
                page = context.new_page()
            with contextlib.suppress(Exception):
                page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
            if wait_for_enter is not None:
                wait_for_enter()
            else:
                input(
                    "Conclua o login/verificação na janela aberta e pressione Enter aqui..."
                )
            if storage_state_path is not None:
                dest = Path(storage_state_path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=str(dest))
                saved_path = dest
        finally:
            if page is not None:
                with contextlib.suppress(Exception):
                    page.close()
            if context is not None:
                with contextlib.suppress(Exception):
                    context.close()
            if browser is not None:
                with contextlib.suppress(Exception):
                    browser.close()
    assert saved_path is not None
    return saved_path


# Alias usado em descrições anteriores do plano.
capture_website_fullpage = capture_website


__all__ = [
    "ViewportMode",
    "WebBlockedError",
    "WebCaptureError",
    "WebCaptureResult",
    "WebSessionConfig",
    "capture_website",
    "capture_website_fullpage",
    "capture_website_passages",
    "extract_large_images",
    "open_interactive_login_session",
]
