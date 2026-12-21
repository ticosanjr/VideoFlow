"""Motor determinístico HTML → vídeo via Playwright (frame a frame)."""

from __future__ import annotations

import base64
import contextlib
import json
import mimetypes
import shutil
import threading
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from vf_core.browser import find_windows_browser
from vf_core.ffmpeg import probe_webm_has_alpha

from ..models import MotionRenderError
from ..renderer import safe_area_css
from .compat import (
    AlphaFormat,
    MediaInfo,
    OperationCancelledError,
    VideoEncoder,
    ViewportMode,
    check_cancelled,
    download_image_as_data_uri,
    encode_png_stream,
    log_event,
    write_bytes_atomic,
)
from .styles_config import (
    AspectPreset,
    CardStyleConfig,
    EasingCurve,
    resolve_aspect_dimensions,
)
from .wallpapers import WallpaperConfig

TweetTheme = Literal["dark", "light"]
TweetCameraPreset = Literal["center", "pan_left", "pan_right", "zoom_in", "zoom_out"]
SiteCameraPreset = Literal[
    "gentle_orbit",
    "cinematic_push",
    "drift_left",
    "drift_right",
    "showcase_reveal",
    "auto_rotate",
    "static",
    "flat",
    "tilt_left",
    "tilt_right",
    "zoom_in",
    "zoom_out",
    "full_turn",
    "spin_360",
]
SiteScrollMode = Literal["none", "down", "up", "down_up", "up_down"]
SiteWindowFit = Literal["fill", "adaptive", "wide", "compact", "fullscreen"]
WindowDistance = Literal["close", "medium", "far"]
SiteDedupMode = Literal["per_anchor", "static_anchors_only", "per_page"]

ELEGANT_SITE_PRESETS: tuple[SiteCameraPreset, ...] = (
    "gentle_orbit",
    "cinematic_push",
    "drift_left",
    "drift_right",
    "showcase_reveal",
)


class SiteRenderConfig(BaseModel):
    """Configuração reutilizável de renderização de sites (API/CLI/MCP/ingest)."""

    duration_sec: float = Field(default=8.0, gt=0.0, le=60.0)
    camera_preset: SiteCameraPreset = "gentle_orbit"
    scroll_mode: SiteScrollMode = "down"
    window_fit: SiteWindowFit = "fill"
    dedup_mode: SiteDedupMode = "per_anchor"
    animated: bool = True
    enable_3d: bool = True
    enable_scroll: bool = True
    enable_highlight: bool = True
    tilt_x_deg: float = Field(default=3.5, ge=-45.0, le=45.0)
    tilt_y_deg: float = Field(default=-6.0, ge=-45.0, le=45.0)
    scroll_start_pct: float | None = Field(default=None, ge=0.0, le=1.0)
    scroll_end_pct: float | None = Field(default=None, ge=0.0, le=1.0)
    scroll_easing: EasingCurve = "slow_fast_slow"
    camera_easing: EasingCurve = "ease_in_out_cubic"
    zoom_easing: EasingCurve = "ease_in_out_sine"
    zoom_start: float = Field(default=1.0, ge=0.8, le=1.6)
    zoom_end: float = Field(default=1.06, ge=0.8, le=1.6)
    viewport_mode: ViewportMode = "desktop"
    aspect_preset: AspectPreset = "landscape_16_9"
    show_chrome: bool = True
    wallpaper: WallpaperConfig | None = None
    page_zoom: float = Field(default=1.08, ge=0.85, le=1.60)
    window_distance: WindowDistance = "close"
    window_scale: float | None = Field(default=None, ge=0.55, le=1.15)

    @model_validator(mode="after")
    def _validate_scroll_range(self) -> SiteRenderConfig:
        if (
            self.scroll_start_pct is not None
            and self.scroll_end_pct is not None
            and float(self.scroll_end_pct) < float(self.scroll_start_pct)
        ):
            raise ValueError("scroll_end_pct deve ser >= scroll_start_pct")
        return self


class RenderTemplateError(RuntimeError):
    """Template inválido, contrato JS ausente ou Chromium indisponível."""


class TweetCardPayload(BaseModel):
    """Payload do template de card de Tweet."""

    author_name: str
    author_handle: str
    text: str
    created_at: str = ""
    verified: bool = True
    avatar_data_uri: str | None = None
    media_data_uri: str | None = None
    highlight_phrase: str | None = None
    likes: int | None = None
    retweets: int | None = None
    theme: TweetTheme = "dark"
    camera_preset: TweetCameraPreset = "zoom_in"
    alpha: bool = False
    style: CardStyleConfig | None = None


class Site3DPayload(BaseModel):
    """Payload do template de site em perspectiva 3D."""

    screenshot_path: Path
    title: str = ""
    url_label: str = ""
    scroll_start_pct: float = 0.0
    scroll_end_pct: float = 0.65
    tilt_x_deg: float = 6.0
    tilt_y_deg: float = -12.0
    camera_preset: SiteCameraPreset = "tilt_left"
    alpha: bool = False
    scroll_mode: SiteScrollMode = "down"
    window_fit: SiteWindowFit = "fill"
    animated: bool = True
    enable_3d: bool = True
    enable_scroll: bool = True
    scroll_easing: EasingCurve = "slow_fast_slow"
    camera_easing: EasingCurve = "ease_in_out_cubic"
    zoom_easing: EasingCurve = "ease_in_out_sine"
    zoom_start: float = Field(default=1.0, ge=0.8, le=1.6)
    zoom_end: float = Field(default=1.06, ge=0.8, le=1.6)
    viewport_mode: ViewportMode = "desktop"
    aspect_preset: AspectPreset = "landscape_16_9"
    show_chrome: bool = True
    wallpaper: WallpaperConfig | None = None
    page_zoom: float = Field(default=1.08, ge=0.85, le=1.60)
    window_distance: WindowDistance = "close"
    window_scale: float | None = Field(default=None, ge=0.55, le=1.15)


class HeadlineCardPayload(BaseModel):
    """Payload do template de manchete/artigo."""

    source_name: str
    headline: str
    subtitle: str = ""
    published_at: str = ""
    highlight_phrase: str | None = None
    image_data_uri: str | None = None
    theme: TweetTheme = "dark"
    camera_preset: TweetCameraPreset = "zoom_in"
    alpha: bool = False
    style: CardStyleConfig | None = None


class QuoteCardPayload(BaseModel):
    """Payload do template de citação/comentário."""

    quote: str
    author: str
    context: str = ""
    source_label: str = ""
    highlight_phrase: str | None = None
    theme: TweetTheme = "dark"
    camera_preset: TweetCameraPreset = "zoom_in"
    alpha: bool = False
    style: CardStyleConfig | None = None


class RenderOptions(BaseModel):
    """Opções de renderização/encode."""

    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration_sec: float = 5.0
    alpha: bool = False
    alpha_format: AlphaFormat = "webm"
    encoder: VideoEncoder = "auto"


_TEMPLATES_DIR = Path(__file__).parent / "templates"
_TWEET_TEMPLATE = _TEMPLATES_DIR / "tweet_card.html"
_SITE_TEMPLATE = _TEMPLATES_DIR / "site_3d.html"
_HEADLINE_TEMPLATE = _TEMPLATES_DIR / "headline_card.html"
_QUOTE_TEMPLATE = _TEMPLATES_DIR / "quote_card.html"


def _normalize_alpha_error(exc: MotionRenderError) -> MotionRenderError:
    if exc.code in {"alpha_channel_missing", "mograph_alpha_missing"}:
        return MotionRenderError("mograph_alpha_missing", str(exc))
    return exc


def _require_verified_alpha(path: Path, label: str) -> None:
    if not probe_webm_has_alpha(path):
        path.unlink(missing_ok=True)
        raise MotionRenderError(
            "mograph_alpha_missing",
            f"{label} has no verified WebM VP9 alpha channel: {path}",
        )


def _validate_options(options: RenderOptions) -> int:
    if options.duration_sec <= 0 or options.fps <= 0:
        raise ValueError("duration_sec e fps devem ser > 0")
    if options.width <= 0 or options.height <= 0:
        raise ValueError("width e height devem ser > 0")
    total_frames = int(round(options.duration_sec * options.fps))
    if total_frames < 1:
        raise ValueError("duration_sec * fps deve resultar em ao menos 1 frame")
    return total_frames


def _data_uri_for_file(path: Path) -> str:
    mime, _encoding = mimetypes.guess_type(str(path))
    if mime is None or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _new_cdp_session(page: Any) -> Any | None:
    try:
        return page.context.new_cdp_session(page)
    except Exception:
        return None


def _capture_png(page: Any, *, alpha: bool, cdp: Any | None = None) -> bytes:
    """Captura PNG rápido via CDP, com fallback para page.screenshot."""
    session = cdp if cdp is not None else _new_cdp_session(page)
    if session is not None:
        try:
            if alpha:
                session.send(
                    "Emulation.setDefaultBackgroundColorOverride",
                    {"color": {"r": 0, "g": 0, "b": 0, "a": 0}},
                )
            result = session.send(
                "Page.captureScreenshot",
                {
                    "format": "png",
                    "fromSurface": True,
                    "captureBeyondViewport": False,
                    "optimizeForSpeed": True,
                },
            )
            data = result.get("data") if isinstance(result, dict) else None
            if isinstance(data, str) and data:
                return base64.b64decode(data)
        except Exception:
            pass
    return bytes(page.screenshot(type="png", omit_background=alpha))


def _ensure_data_uri(value: str | None) -> str | None:
    """Converte imagem local/externa para data URI (offline, sem CORS)."""
    if value is None or not value.strip():
        return None
    uri = value.strip()
    if uri.startswith("data:"):
        return uri
    if uri.startswith(("http://", "https://")):
        # download_image_as_data_uri: User-Agent + limite de 10MB em stream.
        return download_image_as_data_uri(uri)
    local = Path(uri)
    if local.exists():
        return _data_uri_for_file(local)
    return uri


_REUSE_BROWSER_LOCAL = threading.local()


def _open_render_browser_session() -> tuple[contextlib.ExitStack, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RenderTemplateError(
            "Playwright não instalado; instale com 'pip install playwright' "
            "e 'playwright install chromium'"
        ) from exc
    stack = contextlib.ExitStack()
    driver = stack.enter_context(sync_playwright())
    launch_errors: list[str] = []
    try:
        browser = driver.chromium.launch(headless=True)
    except Exception as exc:
        launch_errors.append(str(exc))
        executable = find_windows_browser() or Path(
            shutil.which("google-chrome")
            or shutil.which("google-chrome-stable")
            or shutil.which("chromium")
            or shutil.which("chromium-browser")
            or ""
        )
        if not str(executable) or str(executable) == ".":
            stack.close()
            raise RenderTemplateError(
                "falha ao iniciar o Chromium do Playwright; execute "
                "'playwright install chromium': " + "; ".join(launch_errors)
            ) from exc
        try:
            browser = driver.chromium.launch(
                executable_path=str(executable),
                headless=True,
                args=["--no-sandbox", "--disable-gpu"],
            )
        except Exception as fallback_exc:
            stack.close()
            raise RenderTemplateError(
                "falha ao iniciar o Chromium do Playwright; execute "
                "'playwright install chromium': "
                + str(fallback_exc)
            ) from fallback_exc
    return stack, browser


def _close_render_browser_session(state: Any) -> None:
    browser = getattr(state, "browser", None)
    stack = getattr(state, "stack", None)
    state.browser = None
    state.stack = None
    if browser is not None:
        with contextlib.suppress(Exception):
            browser.close()
    if stack is not None:
        with contextlib.suppress(Exception):
            stack.close()


@contextlib.contextmanager
def reuse_render_browser() -> Iterator[Any]:
    """Mantém um único Chromium lazy por thread durante renders em lote.

    O browser só é aberto no primeiro render que realmente precisar dele;
    lotes 100% cache-hit não iniciam Chromium. O fechamento ocorre sempre
    no ``finally`` do escopo externo, inclusive em exceção.
    """
    state = _REUSE_BROWSER_LOCAL
    depth = int(getattr(state, "depth", 0))
    if depth == 0:
        state.stack = None
        state.browser = None
    state.depth = depth + 1
    try:
        yield getattr(state, "browser", None)
    finally:
        state.depth = depth
        if depth == 0:
            _close_render_browser_session(state)


def _active_reused_browser() -> Any | None:
    state = _REUSE_BROWSER_LOCAL
    if int(getattr(state, "depth", 0)) <= 0:
        return None
    browser = getattr(state, "browser", None)
    connected = False
    if browser is not None:
        try:
            checker = getattr(browser, "is_connected", None)
            connected = bool(checker()) if callable(checker) else True
        except Exception:
            connected = False
    if connected:
        return browser
    _close_render_browser_session(state)
    stack, fresh_browser = _open_render_browser_session()
    state.stack = stack
    state.browser = fresh_browser
    return fresh_browser


def current_render_browser() -> Any | None:
    """Return/open the shared browser inside an active reuse scope."""
    if int(getattr(_REUSE_BROWSER_LOCAL, "depth", 0)) <= 0:
        return None
    return _active_reused_browser()


@contextlib.contextmanager
def _render_browser_scope(browser: Any = None) -> Iterator[Any]:
    if browser is not None:
        yield browser
        return
    active = _active_reused_browser()
    if active is not None:
        yield active
        return
    stack, standalone_browser = _open_render_browser_session()
    try:
        yield standalone_browser
    finally:
        with contextlib.suppress(Exception):
            standalone_browser.close()
        with contextlib.suppress(Exception):
            stack.close()


@contextlib.contextmanager
def _open_template_page(
    browser: Any,
    template: Path,
    payload: dict[str, object],
    width: int,
    height: int,
    alpha: bool,
) -> Iterator[Any]:
    """Abre página do template já inicializada (contexto novo por chamada)."""
    from playwright.sync_api import Error as PlaywrightError

    payload_for_template: dict[str, object] = dict(payload)
    payload_for_template.setdefault("alpha", bool(alpha))
    payload_json = json.dumps(payload_for_template, ensure_ascii=False, default=str)
    context = browser.new_context(
        viewport={"width": int(width), "height": int(height)},
        device_scale_factor=1,
    )
    page = context.new_page()
    page_errors: list[str] = []
    on_error = getattr(page, "on", None)
    if callable(on_error):
        on_error("pageerror", lambda err: page_errors.append(str(err)))
    try:
        try:
            page.goto(template.resolve().as_uri(), wait_until="load")
            add_style_tag = getattr(page, "add_style_tag", None)
            if callable(add_style_tag):
                add_style_tag(content=safe_area_css(width, height))
            has_init = bool(
                page.evaluate("typeof window.__initTemplate === 'function'")
            )
            has_render = bool(
                page.evaluate("typeof window.__renderFrame === 'function'")
            )
            if not has_init or not has_render:
                raise RenderTemplateError(
                    "template sem o contrato JS obrigatório "
                    "(__initTemplate/__renderFrame): " + str(template)
                )
            init_result = page.evaluate(
                "(json) => window.__initTemplate(JSON.parse(json))",
                payload_json,
            )
            if page_errors:
                raise MotionRenderError(
                    "template_js_error",
                    page_errors[0],
                )
        except MotionRenderError:
            raise
        except RenderTemplateError:
            raise
        except PlaywrightError as exc:
            if page_errors:
                raise MotionRenderError(
                    "template_js_error",
                    page_errors[0],
                ) from exc
            raise RenderTemplateError(
                f"falha ao carregar/inicializar template: {exc}"
            ) from exc
        if init_result is not True:
            raise RenderTemplateError(
                "__initTemplate não retornou true: " + str(template)
            )
        yield page
    finally:
        context.close()


def render_html_template(
    template_path: Path,
    payload: dict[str, object],
    output_path: Path,
    options: RenderOptions,
    cancel_event: threading.Event | None = None,
    *,
    browser: Any = None,
) -> MediaInfo:
    """Renderiza um template HTML para vídeo, frame a frame, via Chromium."""
    template = Path(template_path)
    destination = Path(output_path)
    if not template.exists():
        raise FileNotFoundError(f"template não encontrado: {template}")
    total_frames = _validate_options(options)
    check_cancelled(cancel_event, "render_start")
    started_at = time.monotonic()
    log_event(
        "INFO",
        "renderer",
        "render_start",
        f"template={template.name} frames={total_frames}",
        stage="render",
        details={"template": template.name, "total_frames": int(total_frames)},
    )
    effective_alpha = bool(options.alpha)

    try:
        from playwright.sync_api import Error as PlaywrightError
    except ImportError as exc:
        raise RenderTemplateError(
            "Playwright não instalado; instale com 'pip install playwright' "
            "e 'playwright install chromium'"
        ) from exc

    payload_for_template: dict[str, object] = dict(payload)
    payload_for_template.setdefault("alpha", effective_alpha)

    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with _render_browser_scope(browser) as active_browser, _open_template_page(
            active_browser,
            template,
            payload_for_template,
            options.width,
            options.height,
            effective_alpha,
        ) as page:

            cdp_session = _new_cdp_session(page)

            def frame_pngs() -> Iterator[bytes]:
                for index in range(total_frames):
                    check_cancelled(cancel_event, "render_frame")
                    try:
                        page.evaluate(
                            "([i, n]) => window.__renderFrame(i, n)",
                            [index, total_frames],
                        )
                        png = _capture_png(
                            page,
                            alpha=effective_alpha,
                            cdp=cdp_session,
                        )
                    except PlaywrightError as exc:
                        raise RenderTemplateError(
                            f"falha ao renderizar frame {index}: {exc}"
                        ) from exc
                    yield png

            try:
                result = encode_png_stream(
                    frame_pngs(),
                    destination,
                    fps=options.fps,
                    alpha=effective_alpha,
                    alpha_format=options.alpha_format,
                    encoder=options.encoder,
                )
            except MotionRenderError as exc:
                if effective_alpha:
                    destination.unlink(missing_ok=True)
                raise _normalize_alpha_error(exc) from exc
            if (
                effective_alpha
                and options.alpha_format == "webm"
            ):
                _require_verified_alpha(destination, "rendered template")
            log_event(
                "INFO",
                "renderer",
                "render_ok",
                f"template={template.name} frames={total_frames}",
                stage="render",
                duration_ms=(time.monotonic() - started_at) * 1000.0,
                details={
                    "template": template.name,
                    "total_frames": int(total_frames),
                    "output": str(destination),
                },
            )
            return result
    except OperationCancelledError:
        log_event(
            "WARNING",
            "renderer",
            "render_cancelled",
            f"template={template.name} cancelado pelo usuário",
            stage="render_frame",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
            details={"template": template.name},
        )
        raise
    except RenderTemplateError:
        raise
    return _fail_unreachable()


def _fail_unreachable() -> MediaInfo:
    raise RenderTemplateError("renderização concluída sem resultado")


def _effective_options(
    payload_alpha: bool, options: RenderOptions | None
) -> tuple[RenderOptions, bool]:
    resolved = RenderOptions(alpha=payload_alpha) if options is None else options
    _validate_options(resolved)
    return resolved, bool(payload_alpha or resolved.alpha)


def render_tweet_card(
    payload: TweetCardPayload,
    output_path: Path,
    options: RenderOptions | None = None,
    *,
    browser: Any = None,
) -> MediaInfo:
    """Renderiza um card de Tweet (MP4 ou WebM/MOV com alpha)."""
    resolved, effective_alpha = _effective_options(
        payload.alpha or bool(payload.style and payload.style.alpha), options
    )
    data: dict[str, object] = payload.model_dump(mode="json")
    data["avatar_data_uri"] = _ensure_data_uri(payload.avatar_data_uri)
    data["media_data_uri"] = _ensure_data_uri(payload.media_data_uri)
    data["alpha"] = effective_alpha
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    return render_html_template(
        _TWEET_TEMPLATE,
        data,
        Path(output_path),
        encode_options,
        browser=browser,
    )


def resolve_site_wallpaper_payload(
    wallpaper: WallpaperConfig | None,
    wallpapers_dir: Path | None = None,
) -> dict[str, object] | None:
    """Resolve ``wallpaper.image_name`` para data URI (fail-closed)."""
    if wallpaper is None:
        return None
    data = wallpaper.model_dump(mode="json")
    if wallpaper.mode != "image":
        return data
    if wallpaper.image_data_uri:
        return data
    if not wallpaper.image_name:
        raise FileNotFoundError(
            "wallpaper em modo image exige image_name ou image_data_uri"
        )
    base = Path(wallpapers_dir) if wallpapers_dir is not None else Path(".")
    image_path = base / wallpaper.image_name
    if not image_path.exists():
        raise FileNotFoundError(f"imagem de wallpaper não encontrada: {image_path}")
    data["image_data_uri"] = _data_uri_for_file(image_path)
    return data


def render_site_3d(
    payload: Site3DPayload,
    output_path: Path,
    options: RenderOptions | None = None,
    cancel_event: threading.Event | None = None,
    wallpapers_dir: Path | None = None,
    *,
    browser: Any = None,
) -> MediaInfo:
    """Renderiza uma página web em perspectiva 3D com scroll suave."""
    screenshot = Path(payload.screenshot_path)
    if not screenshot.exists():
        raise FileNotFoundError(f"screenshot não encontrado: {screenshot}")
    if not (0.0 <= payload.scroll_start_pct <= 1.0):
        raise ValueError("scroll_start_pct deve estar entre 0 e 1")
    if not (0.0 <= payload.scroll_end_pct <= 1.0):
        raise ValueError("scroll_end_pct deve estar entre 0 e 1")
    if payload.scroll_end_pct < payload.scroll_start_pct:
        raise ValueError("scroll_end_pct deve ser >= scroll_start_pct")
    check_cancelled(cancel_event, "render_start")
    effective_preset: SiteCameraPreset = (
        "gentle_orbit" if payload.camera_preset == "auto_rotate" else payload.camera_preset
    )
    transparent_wallpaper = bool(
        payload.wallpaper is not None and payload.wallpaper.mode == "transparent"
    )
    wallpaper_payload = resolve_site_wallpaper_payload(
        payload.wallpaper, wallpapers_dir
    )
    if options is None:
        aspect_width, aspect_height = resolve_aspect_dimensions(payload.aspect_preset)
        options = RenderOptions(
            width=aspect_width,
            height=aspect_height,
            alpha=bool(payload.alpha or transparent_wallpaper),
        )
    log_event(
        "INFO",
        "renderer",
        "site_render_start",
        f"preset={effective_preset} window_fit={payload.window_fit}",
        stage="render",
        details={
            "camera_preset": effective_preset,
            "camera_preset_requested": payload.camera_preset,
            "window_fit": payload.window_fit,
            "scroll_mode": payload.scroll_mode,
            "viewport_mode": payload.viewport_mode,
        },
    )
    resolved, effective_alpha = _effective_options(
        bool(payload.alpha or transparent_wallpaper), options
    )
    data: dict[str, object] = {
        "screenshot_data_uri": _data_uri_for_file(screenshot),
        "title": payload.title,
        "url_label": payload.url_label or payload.title,
        "scroll_start_pct": float(payload.scroll_start_pct),
        "scroll_end_pct": float(payload.scroll_end_pct),
        "tilt_x_deg": float(payload.tilt_x_deg),
        "tilt_y_deg": float(payload.tilt_y_deg),
        "camera_preset": effective_preset,
        "alpha": effective_alpha,
        "scroll_mode": payload.scroll_mode,
        "window_fit": payload.window_fit,
        "animated": bool(payload.animated),
        "enable_3d": bool(payload.enable_3d),
        "enable_scroll": bool(payload.enable_scroll),
        "scroll_easing": payload.scroll_easing,
        "camera_easing": payload.camera_easing,
        "zoom_easing": payload.zoom_easing,
        "zoom_start": float(payload.zoom_start),
        "zoom_end": float(payload.zoom_end),
        "viewport_mode": payload.viewport_mode,
        "aspect_preset": payload.aspect_preset,
        "show_chrome": bool(payload.show_chrome),
        "wallpaper": wallpaper_payload,
        "page_zoom": float(payload.page_zoom),
        "window_distance": payload.window_distance,
        "window_scale": (
            float(payload.window_scale)
            if payload.window_scale is not None
            else None
        ),
    }
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    return render_html_template(
        _SITE_TEMPLATE,
        data,
        Path(output_path),
        encode_options,
        cancel_event,
        browser=browser,
    )


def render_headline_card(
    payload: HeadlineCardPayload,
    output_path: Path,
    options: RenderOptions | None = None,
    *,
    browser: Any = None,
) -> MediaInfo:
    """Renderiza um card de manchete (MP4 ou WebM/MOV com alpha)."""
    resolved, effective_alpha = _effective_options(
        payload.alpha or bool(payload.style and payload.style.alpha), options
    )
    data: dict[str, object] = payload.model_dump(mode="json")
    data["image_data_uri"] = _ensure_data_uri(payload.image_data_uri)
    data["alpha"] = effective_alpha
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    return render_html_template(
        _HEADLINE_TEMPLATE,
        data,
        Path(output_path),
        encode_options,
        browser=browser,
    )


def render_quote_card(
    payload: QuoteCardPayload,
    output_path: Path,
    options: RenderOptions | None = None,
    *,
    browser: Any = None,
) -> MediaInfo:
    """Renderiza um card de citação (MP4 ou WebM/MOV com alpha)."""
    resolved, effective_alpha = _effective_options(
        payload.alpha or bool(payload.style and payload.style.alpha), options
    )
    data: dict[str, object] = payload.model_dump(mode="json")
    data["alpha"] = effective_alpha
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    return render_html_template(
        _QUOTE_TEMPLATE,
        data,
        Path(output_path),
        encode_options,
        browser=browser,
    )


def render_preview_png(
    template_path: Path,
    payload: dict[str, object],
    output_png: Path,
    width: int = 1920,
    height: int = 1080,
    sample_t: float = 0.5,
    alpha: bool = False,
) -> Path:
    """Gera um preview PNG único de um template em ``sample_t`` (barato)."""
    if not (0.0 <= float(sample_t) <= 1.0):
        raise ValueError("sample_t deve estar entre 0.0 e 1.0")
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("width e height devem ser > 0")
    template = Path(template_path)
    destination = Path(output_png)
    if not template.exists():
        raise FileNotFoundError(f"template não encontrado: {template}")
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RenderTemplateError(
            "Playwright não instalado; instale com 'pip install playwright' "
            "e 'playwright install chromium'"
        ) from exc
    payload_for_template: dict[str, object] = dict(payload)
    payload_for_template.setdefault("alpha", bool(alpha))
    try:
        with sync_playwright() as driver:
            try:
                browser = driver.chromium.launch()
            except Exception as exc:
                raise RenderTemplateError(
                    "falha ao iniciar o Chromium do Playwright; execute "
                    "'playwright install chromium': " + str(exc)
                ) from exc
            try:
                with _open_template_page(
                    browser, template, payload_for_template, width, height, alpha
                ) as page:
                    try:
                        page.evaluate(
                            "([i, n]) => window.__renderFrame(i, n)",
                            [int(float(sample_t) * 100), 101],
                        )
                        png_bytes = _capture_png(page, alpha=bool(alpha))
                    except PlaywrightError as exc:
                        raise RenderTemplateError(
                            f"falha ao gerar preview de {template}: {exc}"
                        ) from exc
                    write_bytes_atomic(destination, bytes(png_bytes))
            finally:
                browser.close()
    except RenderTemplateError:
        raise
    return destination


class RenderJob(BaseModel):
    """Um job de renderização em lote."""

    job_id: str
    template_path: Path
    payload: dict[str, object]
    output_path: Path
    options: RenderOptions


class RenderJobResult(BaseModel):
    """Resultado de um job (erro isolado por job, sem derrubar o lote)."""

    job_id: str
    output_path: Path
    info: MediaInfo | None = None
    error: str | None = None


def _run_render_job(job_json: str) -> str:
    """Executa um job serializado; top-level e picklable para spawn."""
    job = RenderJob.model_validate_json(job_json)
    try:
        info = render_html_template(
            job.template_path, job.payload, job.output_path, job.options
        )
        result = RenderJobResult(
            job_id=job.job_id, output_path=job.output_path, info=info
        )
    except Exception as exc:
        result = RenderJobResult(
            job_id=job.job_id,
            output_path=job.output_path,
            error=f"{type(exc).__name__}: {exc}",
        )
    return result.model_dump_json()


def _render_job_with_browser(browser: Any, job: RenderJob) -> MediaInfo:
    """Renderiza um job reutilizando o Chromium do worker (novo contexto/página)."""
    from playwright.sync_api import Error as PlaywrightError

    template = Path(job.template_path)
    if not template.exists():
        raise FileNotFoundError(f"template não encontrado: {template}")
    total_frames = _validate_options(job.options)
    effective_alpha = bool(job.options.alpha)
    with _open_template_page(
        browser,
        template,
        dict(job.payload),
        job.options.width,
        job.options.height,
        effective_alpha,
    ) as page:
        cdp_session = _new_cdp_session(page)

        def frame_pngs() -> Iterator[bytes]:
            for index in range(total_frames):
                try:
                    page.evaluate(
                        "([i, n]) => window.__renderFrame(i, n)",
                        [index, total_frames],
                    )
                    png = _capture_png(
                        page, alpha=effective_alpha, cdp=cdp_session
                    )
                except PlaywrightError as exc:
                    raise RenderTemplateError(
                        f"falha ao renderizar frame {index}: {exc}"
                    ) from exc
                yield png

        try:
            result = encode_png_stream(
                frame_pngs(),
                Path(job.output_path),
                fps=job.options.fps,
                alpha=effective_alpha,
                alpha_format=job.options.alpha_format,
                encoder=job.options.encoder,
            )
        except MotionRenderError as exc:
            if effective_alpha:
                Path(job.output_path).unlink(missing_ok=True)
            raise _normalize_alpha_error(exc) from exc
        if effective_alpha and job.options.alpha_format == "webm":
            _require_verified_alpha(
                Path(job.output_path),
                "rendered batch template",
            )
        return result


def _run_render_chunk(chunk_json: str) -> str:
    """Executa um chunk com UM Chromium por worker; top-level e picklable."""
    raw_indexed = json.loads(chunk_json)
    indexed: list[tuple[int, str]] = [
        (int(pair[0]), str(pair[1])) for pair in raw_indexed
    ]
    results: list[tuple[int, str]] = []
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None  # type: ignore[assignment]
    if sync_playwright is None:
        for index, job_json in indexed:
            job = RenderJob.model_validate_json(job_json)
            failed = RenderJobResult(
                job_id=job.job_id,
                output_path=job.output_path,
                error=(
                    "RenderTemplateError: Playwright não instalado; "
                    "instale com 'pip install playwright'"
                ),
            )
            results.append((index, failed.model_dump_json()))
        return json.dumps(results)
    with sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except Exception as exc:
            for index, job_json in indexed:
                job = RenderJob.model_validate_json(job_json)
                failed = RenderJobResult(
                    job_id=job.job_id,
                    output_path=job.output_path,
                    error=f"{type(exc).__name__}: {exc}",
                )
                results.append((index, failed.model_dump_json()))
            return json.dumps(results)
        try:
            for index, job_json in indexed:
                job = RenderJob.model_validate_json(job_json)
                try:
                    info = _render_job_with_browser(browser, job)
                    result = RenderJobResult(
                        job_id=job.job_id, output_path=job.output_path, info=info
                    )
                except Exception as exc:
                    result = RenderJobResult(
                        job_id=job.job_id,
                        output_path=job.output_path,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                results.append((index, result.model_dump_json()))
        finally:
            browser.close()
    return json.dumps(results)


def render_batch_parallel(
    jobs: Sequence[RenderJob], max_workers: int = 2
) -> list[RenderJobResult]:
    """Renderiza jobs em paralelo (1 Chromium por worker), preservando a ordem."""
    if isinstance(max_workers, bool) or not (1 <= int(max_workers) <= 4):
        raise ValueError("max_workers deve estar entre 1 e 4")
    job_list = list(jobs)
    if not job_list:
        return []
    job_jsons = [job.model_dump_json() for job in job_list]
    worker_count = min(int(max_workers), len(job_list))
    chunk_size = -(-len(job_list) // worker_count)
    chunks: list[str] = []
    for start in range(0, len(job_list), chunk_size):
        indexed_chunk = [
            [index, job_jsons[index]]
            for index in range(start, min(start + chunk_size, len(job_list)))
        ]
        chunks.append(json.dumps(indexed_chunk))
    if worker_count == 1:
        chunk_results = [_run_render_chunk(chunk) for chunk in chunks]
    else:
        with ProcessPoolExecutor(max_workers=worker_count) as executor:
            chunk_results = list(executor.map(_run_render_chunk, chunks))
    by_index: dict[int, RenderJobResult] = {}
    for chunk_result in chunk_results:
        for index, result_json in json.loads(chunk_result):
            by_index[int(index)] = RenderJobResult.model_validate_json(
                str(result_json)
            )
    return [by_index[index] for index in range(len(job_list))]


__all__ = [
    "ELEGANT_SITE_PRESETS",
    "HeadlineCardPayload",
    "QuoteCardPayload",
    "RenderJob",
    "RenderJobResult",
    "RenderOptions",
    "RenderTemplateError",
    "Site3DPayload",
    "SiteCameraPreset",
    "SiteDedupMode",
    "SiteRenderConfig",
    "SiteScrollMode",
    "SiteWindowFit",
    "TweetCameraPreset",
    "TweetCardPayload",
    "TweetTheme",
    "current_render_browser",
    "render_batch_parallel",
    "render_headline_card",
    "render_html_template",
    "render_preview_png",
    "render_quote_card",
    "render_site_3d",
    "render_tweet_card",
    "reuse_render_browser",
]
