"""Thin rendering wrapper calling vf-mograph through the JSON CLI bridge."""

from __future__ import annotations

import base64
import mimetypes
import threading
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from vf_vault.media.ffmpeg import AlphaFormat, MediaInfo, VideoEncoder
from vf_vault.render.styles_config import (
    AspectPreset,
    CardStyleConfig,
    EasingCurve,
    resolve_aspect_dimensions,
)
from vf_vault.render.wallpapers import WallpaperConfig
from vf_vault.render_bridge import (
    preview_template_via_mograph,
    render_card_via_mograph,
    render_site3d_via_mograph,
    render_template_via_mograph,
)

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
    """Configuração reutilizável de renderização de sites."""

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
    viewport_mode: Any = "desktop"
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
    """Template inválido ou falha na ponte de renderização."""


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
    viewport_mode: Any = "desktop"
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


def _validate_options(options: RenderOptions) -> int:
    if options.duration_sec <= 0 or options.fps <= 0:
        raise ValueError("duration_sec e fps devem ser > 0")
    if options.width <= 0 or options.height <= 0:
        raise ValueError("width e height devem ser > 0")
    total_frames = int(round(options.duration_sec * options.fps))
    if total_frames < 1:
        raise ValueError("duration_sec * fps deve resultar em ao menos 1 frame")
    return total_frames


def _aspect_from_dimensions(width: int, height: int) -> AspectPreset:
    if int(height) > int(width):
        return "portrait_9_16"
    if int(width) == int(height):
        return "square_1_1"
    return "landscape_16_9"


def _data_uri_for_file(path: Path) -> str:
    mime, _encoding = mimetypes.guess_type(str(path))
    if mime is None or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _ensure_data_uri(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    uri = value.strip()
    if uri.startswith("data:"):
        return uri
    if uri.startswith(("http://", "https://")):
        return uri
    local = Path(uri)
    if local.exists():
        return _data_uri_for_file(local)
    return uri


def _media_info_from_result(
    result: dict[str, Any],
    options: RenderOptions,
) -> MediaInfo:
    return MediaInfo(
        duration_sec=float(result.get("duration_sec", options.duration_sec)),
        width=int(result.get("width", options.width)),
        height=int(result.get("height", options.height)),
        fps=float(options.fps),
        has_audio=False,
        has_alpha=bool(result.get("has_alpha", bool(options.alpha))),
    )


@contextmanager
def reuse_render_browser() -> Iterator[Any]:
    """Compatibility no-op: workers run in isolated CLI processes."""
    yield None


def render_html_template(
    template_path: Path,
    payload: dict[str, object],
    output_path: Path,
    options: RenderOptions,
    cancel_event: threading.Event | None = None,
) -> MediaInfo:
    """Render an HTML template by delegating to ``vf-mograph``."""
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("operação cancelada pelo usuário (render_start)")
    template = Path(template_path)
    if not template.exists():
        raise FileNotFoundError(f"template não encontrado: {template}")
    template_text = template.read_text(encoding="utf-8-sig")
    if "__initTemplate" not in template_text or "__renderFrame" not in template_text:
        raise RenderTemplateError(
            "template sem o contrato JS obrigatório "
            "(__initTemplate/__renderFrame): " + str(template)
        )
    _validate_options(options)
    aspect = _aspect_from_dimensions(options.width, options.height)
    try:
        result = render_template_via_mograph(
            template_path,
            payload,
            output_path,
            options=options,
            aspect_preset=aspect,
            duration_sec=options.duration_sec,
            fps=options.fps,
            alpha=options.alpha,
        )
    except Exception as exc:
        raise RenderTemplateError(str(exc)) from exc
    return _media_info_from_result(result, options)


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
) -> MediaInfo:
    """Renderiza um card de Tweet (WebM/MOV com alpha ou MP4)."""
    resolved, effective_alpha = _effective_options(
        payload.alpha or bool(payload.style and payload.style.alpha),
        options,
    )
    data: dict[str, object] = payload.model_dump(mode="json")
    data["avatar_data_uri"] = _ensure_data_uri(payload.avatar_data_uri)
    data["media_data_uri"] = _ensure_data_uri(payload.media_data_uri)
    data["alpha"] = effective_alpha
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    try:
        result = render_card_via_mograph(
            "tweet",
            data,
            Path(output_path),
            options=encode_options,
            aspect_preset=_aspect_from_dimensions(
                encode_options.width,
                encode_options.height,
            ),
        )
    except Exception as exc:
        raise RenderTemplateError(str(exc)) from exc
    return _media_info_from_result(result, encode_options)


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
        raise FileNotFoundError("wallpaper em modo image exige image_name ou image_data_uri")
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
) -> MediaInfo:
    """Renderiza um site em perspectiva 3D delegando ao vf-mograph."""
    screenshot = Path(payload.screenshot_path)
    if not screenshot.exists():
        raise FileNotFoundError(f"screenshot não encontrado: {screenshot}")
    if not (0.0 <= payload.scroll_start_pct <= 1.0):
        raise ValueError("scroll_start_pct deve estar entre 0 e 1")
    if not (0.0 <= payload.scroll_end_pct <= 1.0):
        raise ValueError("scroll_end_pct deve estar entre 0 e 1")
    if payload.scroll_end_pct < payload.scroll_start_pct:
        raise ValueError("scroll_end_pct deve ser >= scroll_start_pct")
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("operação cancelada pelo usuário (render_start)")
    transparent_wallpaper = bool(
        payload.wallpaper is not None and payload.wallpaper.mode == "transparent"
    )
    if options is None:
        aspect_width, aspect_height = resolve_aspect_dimensions(payload.aspect_preset)
        options = RenderOptions(
            width=aspect_width,
            height=aspect_height,
            alpha=bool(payload.alpha or transparent_wallpaper),
        )
    resolved, effective_alpha = _effective_options(
        bool(payload.alpha or transparent_wallpaper),
        options,
    )
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    try:
        result = render_site3d_via_mograph(
            payload,
            output_path,
            options=encode_options,
            aspect_preset=payload.aspect_preset,
            duration_sec=encode_options.duration_sec,
            fps=encode_options.fps,
            alpha=effective_alpha,
            wallpapers_dir=wallpapers_dir,
        )
    except Exception as exc:
        raise RenderTemplateError(str(exc)) from exc
    return _media_info_from_result(result, encode_options)


def render_headline_card(
    payload: HeadlineCardPayload,
    output_path: Path,
    options: RenderOptions | None = None,
) -> MediaInfo:
    """Renderiza um card de manchete delegando ao vf-mograph."""
    resolved, effective_alpha = _effective_options(
        payload.alpha or bool(payload.style and payload.style.alpha),
        options,
    )
    data: dict[str, object] = payload.model_dump(mode="json")
    data["image_data_uri"] = _ensure_data_uri(payload.image_data_uri)
    data["alpha"] = effective_alpha
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    try:
        result = render_card_via_mograph(
            "headline",
            data,
            Path(output_path),
            options=encode_options,
            aspect_preset=_aspect_from_dimensions(
                encode_options.width,
                encode_options.height,
            ),
        )
    except Exception as exc:
        raise RenderTemplateError(str(exc)) from exc
    return _media_info_from_result(result, encode_options)


def render_quote_card(
    payload: QuoteCardPayload,
    output_path: Path,
    options: RenderOptions | None = None,
) -> MediaInfo:
    """Renderiza um card de citação delegando ao vf-mograph."""
    resolved, effective_alpha = _effective_options(
        payload.alpha or bool(payload.style and payload.style.alpha),
        options,
    )
    data: dict[str, object] = payload.model_dump(mode="json")
    data["alpha"] = effective_alpha
    encode_options = resolved.model_copy(update={"alpha": effective_alpha})
    try:
        result = render_card_via_mograph(
            "quote",
            data,
            Path(output_path),
            options=encode_options,
            aspect_preset=_aspect_from_dimensions(
                encode_options.width,
                encode_options.height,
            ),
        )
    except Exception as exc:
        raise RenderTemplateError(str(exc)) from exc
    return _media_info_from_result(result, encode_options)


def render_preview_png(
    template_path: Path,
    payload: dict[str, object],
    output_png: Path,
    width: int = 1920,
    height: int = 1080,
    sample_t: float = 0.5,
    alpha: bool = False,
) -> Path:
    """Gera um preview PNG delegando ao vf-mograph."""
    if not (0.0 <= float(sample_t) <= 1.0):
        raise ValueError("sample_t deve estar entre 0.0 e 1.0")
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("width e height devem ser > 0")
    template = Path(template_path)
    if not template.exists():
        raise FileNotFoundError(f"template não encontrado: {template}")
    try:
        result = preview_template_via_mograph(
            template,
            payload,
            output_png,
            aspect_preset=_aspect_from_dimensions(width, height),
            sample_t=float(sample_t),
            alpha=bool(alpha),
        )
    except Exception as exc:
        raise RenderTemplateError(str(exc)) from exc
    return Path(str(result.get("path", output_png)))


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


def _run_render_job(job: RenderJob) -> RenderJobResult:
    try:
        info = render_html_template(
            job.template_path,
            job.payload,
            job.output_path,
            job.options,
        )
        return RenderJobResult(
            job_id=job.job_id,
            output_path=job.output_path,
            info=info,
        )
    except Exception as exc:
        return RenderJobResult(
            job_id=job.job_id,
            output_path=job.output_path,
            error=f"{type(exc).__name__}: {exc}",
        )


def render_batch_parallel(
    jobs: Sequence[RenderJob],
    max_workers: int = 2,
) -> list[RenderJobResult]:
    """Renderiza jobs em paralelo delegando cada um ao worker CLI."""
    if isinstance(max_workers, bool) or not (1 <= int(max_workers) <= 4):
        raise ValueError("max_workers deve estar entre 1 e 4")
    job_list = list(jobs)
    if not job_list:
        return []
    with ThreadPoolExecutor(max_workers=int(max_workers)) as executor:
        return list(executor.map(_run_render_job, job_list))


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
    "WindowDistance",
    "render_batch_parallel",
    "render_headline_card",
    "render_html_template",
    "render_preview_png",
    "render_quote_card",
    "render_site_3d",
    "render_tweet_card",
    "reuse_render_browser",
]
