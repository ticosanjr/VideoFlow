"""High-level cached render services with safe areas and timing metadata."""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel
from vf_core.contracts import (
    AspectPreset,
    AssetTimingMeta,
    safe_area_for,
    write_json_atomic,
)
from vf_core.ffmpeg import probe_webm_has_alpha

from .cache import (
    CACHE_SCHEMA_VERSION,
    cache_lookup,
    cache_store,
    compute_cache_key,
    default_cache_dir,
    sha256_file,
)
from .cards_engine.cards import render_card as _render_card
from .cards_engine.compat import HtmlTemplateRecord
from .cards_engine.renderer import (
    RenderOptions,
    Site3DPayload,
    current_render_browser,
    reuse_render_browser,
)
from .cards_engine.renderer import render_html_template as _render_card_html
from .cards_engine.renderer import render_site_3d as _render_site_3d
from .cards_engine.styles_config import (
    resolve_aspect_dimensions,
)
from .cards_engine.templates_manager import (
    prepare_animatable_html,
    render_managed_template,
)
from .models import (
    MotionGraphicSpec,
    MotionRenderError,
    MotionRenderManifest,
)
from .renderer import (
    render_html_alpha_webm,
)
from .templates import render_template

DEFAULT_PEAK_FRAME_RATIO = 0.16
RenderAlphaFormat = Literal["webm", "mov"]
_SCREEN_ZONE_VALUES = frozenset(
    {"bottom", "top", "left", "right", "center", "fullscreen"}
)

# Backwards-compatible alias used by older call domains.
CARD_PEAK_FRAME_RATIO = DEFAULT_PEAK_FRAME_RATIO


def resolve_motion_screen_zone(
    template: str,
    params: Mapping[str, Any] | None = None,
    *,
    explicit: str | None = None,
) -> str:
    """Derive the screen zone deterministically from template + params."""
    values = params or {}
    raw_explicit = explicit if explicit is not None else values.get(
        "screen_zone"
    )
    explicit_text = str(raw_explicit or "").strip().casefold()
    if explicit_text in _SCREEN_ZONE_VALUES:
        return explicit_text
    name = str(template or "").strip()
    if name == "site_3d":
        return "fullscreen"
    position = str(values.get("position") or "").strip().casefold()
    if name == "lower_third":
        if position.startswith("top"):
            return "top"
        if position.startswith("bottom"):
            return "bottom"
        if position.startswith("left"):
            return "left"
        if position.startswith("right"):
            return "right"
        if position == "center":
            return "center"
        return "bottom"
    if name == "callout_box":
        return "bottom" if "bottom" in position else "top"
    if name == "bullet_checklist":
        return "left" if "left" in position else "right"
    if position.startswith("top"):
        return "top"
    if position.startswith("bottom"):
        return "bottom"
    if position in {"left", "right", "fullscreen"}:
        return position
    return "center"


def _jsonable_params(params: Any) -> dict[str, Any]:
    if params is None:
        return {}
    if isinstance(params, BaseModel):
        return dict(params.model_dump(mode="json"))
    if isinstance(params, Mapping):
        return dict(params)
    raise ValueError("params deve ser um objeto")


def _resolve_output_path(output_path: Path | str, *, alpha: bool) -> Path:
    target = Path(output_path).expanduser()
    if alpha and target.suffix.lower() != ".webm":
        target = target.with_suffix(".webm")
    return target


def _copy_atomic(source: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        try:
            if os.path.samefile(source, destination):
                return destination
        except OSError:
            pass
    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        try:
            os.link(source, temporary)
            os.replace(temporary, destination)
            return destination
        except OSError:
            temporary.unlink(missing_ok=True)
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def _peak_frame_ms(duration_sec: float, ratio: float = DEFAULT_PEAK_FRAME_RATIO) -> int:
    return int(round(float(duration_sec) * float(ratio) * 1000.0))


def _is_alpha_error(exc: MotionRenderError) -> bool:
    return exc.code in {"alpha_channel_missing", "mograph_alpha_missing"}


def _normalize_alpha_error(exc: MotionRenderError) -> MotionRenderError:
    if _is_alpha_error(exc):
        return MotionRenderError("mograph_alpha_missing", str(exc))
    return exc


def _require_verified_alpha(path: Path, label: str) -> None:
    if not probe_webm_has_alpha(path):
        path.unlink(missing_ok=True)
        raise MotionRenderError(
            "mograph_alpha_missing",
            f"{label} has no verified WebM VP9 alpha channel: {path}",
        )


def _build_result(
    *,
    final_path: Path,
    template_name: str,
    aspect_preset: AspectPreset,
    duration_sec: float,
    alpha: bool,
    has_alpha: bool,
    cache_hit: bool,
    cache_key: str,
    peak_frame_ms: int,
    width: int,
    height: int,
    media: Any = None,
    screen_zone: str = "",
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    safe = safe_area_for(aspect_preset)
    content_hash = sha256_file(final_path) if final_path.is_file() else ""
    timing = AssetTimingMeta(
        duration_ms=int(round(float(duration_sec) * 1000.0)),
        peak_frame_ms=int(peak_frame_ms),
        aspect=aspect_preset,
        has_alpha=bool(has_alpha),
        content_hash=content_hash,
    )
    manifest = MotionRenderManifest(
        path=str(final_path),
        template=template_name,
        aspect_preset=aspect_preset,
        safe_area=safe,
        alpha_format="webm",
        has_alpha=bool(has_alpha),
        cache_hit=bool(cache_hit),
        cache_key=cache_key,
        timing=timing,
    )
    manifest_path = Path(f"{final_path}.manifest.json")
    write_json_atomic(manifest_path, manifest)
    media_payload: dict[str, Any]
    if media is None:
        media_payload = {}
    elif hasattr(media, "model_dump"):
        media_payload = dict(media.model_dump(mode="json"))
    elif isinstance(media, Mapping):
        media_payload = dict(media)
    else:
        media_payload = {"value": str(media)}
    result: dict[str, Any] = {
        "ok": True,
        "path": str(final_path),
        "template": template_name,
        "aspect_preset": aspect_preset,
        "safe_area": safe.model_dump(mode="json"),
        "width": int(width),
        "height": int(height),
        "duration_sec": float(duration_sec),
        "duration_ms": timing.duration_ms,
        "peak_frame_ms": timing.peak_frame_ms,
        "alpha_format": "webm" if alpha else "mp4",
        "has_alpha": bool(has_alpha),
        "cache_hit": bool(cache_hit),
        "cache_key": cache_key,
        "timing": timing.model_dump(mode="json"),
        "manifest_path": str(manifest_path),
        "media": media_payload,
        "screen_zone": str(screen_zone or "center"),
    }
    if extra:
        result.update(extra)
    return result


def _cache_dir_or_default(cache_dir: Path | str | None) -> Path:
    return Path(cache_dir).expanduser() if cache_dir is not None else default_cache_dir()


def _render_alpha_with_shared_browser(
    html_content: str,
    output_path: Path,
    **kwargs: Any,
) -> Any:
    browser = current_render_browser()
    if browser is None:
        return render_html_alpha_webm(html_content, output_path, **kwargs)
    return render_html_alpha_webm(
        html_content,
        output_path,
        browser=browser,
        **kwargs,
    )


def render_card_asset(
    kind: str,
    payload: Mapping[str, Any] | BaseModel,
    output_path: Path | str,
    *,
    aspect_preset: AspectPreset = "landscape_16_9",
    duration_sec: float = 5.0,
    fps: int = 30,
    alpha: bool = True,
    style_preset: str | None = None,
    cache_dir: Path | str | None = None,
    use_cache: bool = True,
    wallpapers_dir: Path | str | None = None,
    width: int | None = None,
    height: int | None = None,
    screen_zone: str | None = None,
) -> dict[str, Any]:
    """Render a unified card to verified WebM alpha with deterministic cache."""
    params = _jsonable_params(payload)
    resolved_screen_zone = resolve_motion_screen_zone(
        f"card:{kind}",
        params,
        explicit=screen_zone,
    )
    style_value = style_preset if style_preset is not None else params.get("style")
    key = compute_cache_key(
        template=f"card:{kind}",
        version=CACHE_SCHEMA_VERSION,
        params=params,
        style=style_value,
        aspect_preset=aspect_preset,
        fps=int(fps),
        duration_sec=float(duration_sec),
        alpha=bool(alpha),
    )
    cache_root = _cache_dir_or_default(cache_dir)
    final_path = _resolve_output_path(output_path, alpha=alpha)
    suffix = ".webm" if alpha else ".mp4"
    aspect_width, aspect_height = resolve_aspect_dimensions(aspect_preset)
    if aspect_preset == "landscape_16_9" and width and height:
        resolved_width, resolved_height = int(width), int(height)
    else:
        resolved_width, resolved_height = aspect_width, aspect_height
    width, height = resolved_width, resolved_height
    if (int(width), int(height)) != (aspect_width, aspect_height):
        use_cache = False
    if use_cache:
        hit = cache_lookup(
            cache_root,
            key,
            suffix=suffix,
            require_alpha=bool(alpha),
        )
        if hit is not None:
            _copy_atomic(hit, final_path)
            if alpha:
                _require_verified_alpha(final_path, "cached card")
            return _build_result(
                final_path=final_path,
                template_name=f"card:{kind}",
                aspect_preset=aspect_preset,
                duration_sec=duration_sec,
                alpha=alpha,
                has_alpha=bool(alpha),
                cache_hit=True,
                cache_key=key,
                peak_frame_ms=_peak_frame_ms(duration_sec),
                width=width,
                height=height,
                media=None,
                screen_zone=resolved_screen_zone,
                extra={"kind": kind},
            )
    options = RenderOptions(
        width=width,
        height=height,
        fps=int(fps),
        duration_sec=float(duration_sec),
        alpha=bool(alpha),
        alpha_format="webm",
    )
    try:
        media = _render_card(
            kind,  # type: ignore[arg-type]
            payload,
            final_path,
            options,
            style_preset=style_preset,
            aspect_preset=aspect_preset,
            wallpapers_dir=Path(wallpapers_dir) if wallpapers_dir else None,
        )
    except MotionRenderError as exc:
        if alpha:
            final_path.unlink(missing_ok=True)
        raise _normalize_alpha_error(exc) from exc
    if alpha:
        _require_verified_alpha(final_path, "rendered card")
    if use_cache:
        cache_store(cache_root, key, final_path, suffix=suffix)
    return _build_result(
        final_path=final_path,
        template_name=f"card:{kind}",
        aspect_preset=aspect_preset,
        duration_sec=duration_sec,
        alpha=alpha,
        has_alpha=bool(alpha),
        cache_hit=False,
        cache_key=key,
        peak_frame_ms=_peak_frame_ms(duration_sec),
        width=width,
        height=height,
        media=media,
        screen_zone=resolved_screen_zone,
        extra={"kind": kind},
    )


def render_site3d_asset(
    payload: Mapping[str, Any] | BaseModel,
    output_path: Path | str,
    *,
    aspect_preset: AspectPreset | None = None,
    duration_sec: float = 5.0,
    fps: int = 30,
    alpha: bool = True,
    cache_dir: Path | str | None = None,
    use_cache: bool = True,
    wallpapers_dir: Path | str | None = None,
    width: int | None = None,
    height: int | None = None,
    screen_zone: str | None = None,
) -> dict[str, Any]:
    """Render a 3D website card to verified WebM alpha with cache."""
    raw_site_params = (
        payload.model_dump(mode="json")
        if isinstance(payload, BaseModel)
        else dict(payload)
    )
    resolved_screen_zone = resolve_motion_screen_zone(
        "site_3d",
        raw_site_params,
        explicit=screen_zone,
    )
    site = (
        payload
        if isinstance(payload, Site3DPayload)
        else Site3DPayload.model_validate(
            payload.model_dump(mode="json") if isinstance(payload, BaseModel) else dict(payload)
        )
    )
    resolved_aspect = aspect_preset or site.aspect_preset
    params = site.model_dump(mode="json")
    key = compute_cache_key(
        template="site_3d",
        version=CACHE_SCHEMA_VERSION,
        params=params,
        style={"wallpaper": params.get("wallpaper")},
        aspect_preset=resolved_aspect,
        fps=int(fps),
        duration_sec=float(duration_sec),
        alpha=bool(alpha),
    )
    cache_root = _cache_dir_or_default(cache_dir)
    final_path = _resolve_output_path(output_path, alpha=alpha)
    suffix = ".webm" if alpha else ".mp4"
    aspect_width, aspect_height = resolve_aspect_dimensions(resolved_aspect)
    resolved_width = int(width) if width else aspect_width
    resolved_height = int(height) if height else aspect_height
    width, height = resolved_width, resolved_height
    if (int(width), int(height)) != (aspect_width, aspect_height):
        use_cache = False
    if use_cache:
        hit = cache_lookup(
            cache_root,
            key,
            suffix=suffix,
            require_alpha=bool(alpha),
        )
        if hit is not None:
            _copy_atomic(hit, final_path)
            if alpha:
                _require_verified_alpha(final_path, "cached site3d")
            return _build_result(
                final_path=final_path,
                template_name="site_3d",
                aspect_preset=resolved_aspect,
                duration_sec=duration_sec,
                alpha=alpha,
                has_alpha=bool(alpha),
                cache_hit=True,
                cache_key=key,
                peak_frame_ms=_peak_frame_ms(duration_sec),
                width=width,
                height=height,
                media=None,
                screen_zone=resolved_screen_zone,
            )
    options = RenderOptions(
        width=width,
        height=height,
        fps=int(fps),
        duration_sec=float(duration_sec),
        alpha=bool(alpha),
        alpha_format="webm",
    )
    try:
        media = _render_site_3d(
            site,
            final_path,
            options,
            wallpapers_dir=Path(wallpapers_dir) if wallpapers_dir else None,
        )
    except MotionRenderError as exc:
        if alpha:
            final_path.unlink(missing_ok=True)
        raise _normalize_alpha_error(exc) from exc
    if alpha:
        _require_verified_alpha(final_path, "rendered site3d")
    if use_cache:
        cache_store(cache_root, key, final_path, suffix=suffix)
    return _build_result(
        final_path=final_path,
        template_name="site_3d",
        aspect_preset=resolved_aspect,
        duration_sec=duration_sec,
        alpha=alpha,
        has_alpha=bool(alpha),
        cache_hit=False,
        cache_key=key,
        peak_frame_ms=_peak_frame_ms(duration_sec),
        width=width,
        height=height,
        media=media,
        screen_zone=resolved_screen_zone,
    )


def render_motion_template_asset(
    template: str,
    params: Mapping[str, Any] | None,
    output_path: Path | str,
    *,
    aspect_preset: AspectPreset = "landscape_16_9",
    duration_sec: float = 3.5,
    fps: int = 30,
    theme: str = "default",
    theme_path: str = "",
    dock: str = "auto",
    cache_dir: Path | str | None = None,
    use_cache: bool = True,
    screen_zone: str | None = None,
) -> dict[str, Any]:
    """Render one of the 16 MoGraph templates with safe area + cache."""
    values = _jsonable_params(params)
    resolved_screen_zone = resolve_motion_screen_zone(
        str(template),
        values,
        explicit=screen_zone,
    )
    spec = MotionGraphicSpec(
        template=template,  # type: ignore[arg-type]
        params=values,
        duration_sec=float(duration_sec),
        width=resolve_aspect_dimensions(aspect_preset)[0],
        height=resolve_aspect_dimensions(aspect_preset)[1],
        fps=int(fps),
        dock=dock,  # type: ignore[arg-type]
        aspect_preset=aspect_preset,
    )
    style_payload = {"theme": theme, "theme_path": theme_path, "dock": dock}
    key = compute_cache_key(
        template=f"motion:{template}",
        version=CACHE_SCHEMA_VERSION,
        params=values,
        style=style_payload,
        aspect_preset=aspect_preset,
        fps=int(fps),
        duration_sec=float(duration_sec),
        alpha=True,
    )
    cache_root = _cache_dir_or_default(cache_dir)
    final_path = _resolve_output_path(output_path, alpha=True)
    if use_cache:
        hit = cache_lookup(cache_root, key, suffix=".webm", require_alpha=True)
        if hit is not None:
            _copy_atomic(hit, final_path)
            _require_verified_alpha(final_path, "cached motion template")
            timing = spec.timing_meta(content_hash=sha256_file(final_path))
            return _build_result(
                final_path=final_path,
                template_name=str(template),
                aspect_preset=aspect_preset,
                duration_sec=duration_sec,
                alpha=True,
                has_alpha=True,
                cache_hit=True,
                cache_key=key,
                peak_frame_ms=timing.peak_frame_ms,
                width=spec.width,
                height=spec.height,
                media=None,
                screen_zone=resolved_screen_zone,
                extra={"safe_area_css": True},
            )
    html_content = render_template(
        spec.template,
        spec.params,
        width=spec.width,
        height=spec.height,
        duration_sec=spec.duration_sec,
        theme=theme,
        theme_path=theme_path,
        dock=spec.dock,
        aspect_preset=aspect_preset,
    )
    try:
        probe = _render_alpha_with_shared_browser(
            html_content,
            final_path,
            width=spec.width,
            height=spec.height,
            fps=spec.fps,
            duration_sec=spec.duration_sec,
            aspect_preset=aspect_preset,
        )
    except MotionRenderError as exc:
        final_path.unlink(missing_ok=True)
        raise _normalize_alpha_error(exc) from exc
    _require_verified_alpha(final_path, "rendered motion template")
    if use_cache:
        cache_store(cache_root, key, final_path, suffix=".webm")
    timing = spec.timing_meta(content_hash=sha256_file(final_path))
    return _build_result(
        final_path=final_path,
        template_name=str(template),
        aspect_preset=aspect_preset,
        duration_sec=duration_sec,
        alpha=True,
        has_alpha=True,
        cache_hit=False,
        cache_key=key,
        peak_frame_ms=timing.peak_frame_ms,
        width=spec.width,
        height=spec.height,
        media=probe,
        screen_zone=resolved_screen_zone,
        extra={"pix_fmt": probe.pix_fmt, "codec": probe.video_codec},
    )


def render_custom_template_asset(
    template_path: Path | str,
    payload: Mapping[str, Any] | None,
    output_path: Path | str,
    *,
    aspect_preset: AspectPreset = "landscape_16_9",
    duration_sec: float = 5.0,
    fps: int = 30,
    alpha: bool = True,
    style: Any = None,
    theme: str = "default",
    cache_dir: Path | str | None = None,
    use_cache: bool = True,
    wallpapers_dir: Path | str | None = None,
    width: int | None = None,
    height: int | None = None,
    screen_zone: str | None = None,
) -> dict[str, Any]:
    """Render a managed/custom HTML template to verified WebM alpha."""
    source = Path(template_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"template não encontrado: {source}")
    raw_html = source.read_text(encoding="utf-8-sig")
    values = _jsonable_params(payload)
    resolved_screen_zone = resolve_motion_screen_zone(
        source.stem,
        values,
        explicit=screen_zone,
    )
    key = compute_cache_key(
        template=f"template:{source.name}",
        version=CACHE_SCHEMA_VERSION,
        params=values,
        style=style,
        aspect_preset=aspect_preset,
        fps=int(fps),
        duration_sec=float(duration_sec),
        alpha=bool(alpha),
    )
    cache_root = _cache_dir_or_default(cache_dir)
    final_path = _resolve_output_path(output_path, alpha=alpha)
    suffix = ".webm" if alpha else ".mp4"
    aspect_width, aspect_height = resolve_aspect_dimensions(aspect_preset)
    resolved_width = int(width) if width else aspect_width
    resolved_height = int(height) if height else aspect_height
    width, height = resolved_width, resolved_height
    if (int(width), int(height)) != (aspect_width, aspect_height):
        use_cache = False
    if use_cache:
        hit = cache_lookup(
            cache_root,
            key,
            suffix=suffix,
            require_alpha=bool(alpha),
        )
        if hit is not None:
            _copy_atomic(hit, final_path)
            if alpha:
                _require_verified_alpha(final_path, "cached custom template")
            return _build_result(
                final_path=final_path,
                template_name=source.name,
                aspect_preset=aspect_preset,
                duration_sec=duration_sec,
                alpha=alpha,
                has_alpha=bool(alpha),
                cache_hit=True,
                cache_key=key,
                peak_frame_ms=_peak_frame_ms(duration_sec),
                width=width,
                height=height,
                media=None,
                screen_zone=resolved_screen_zone,
            )
    try:
        if "__initTemplate" in raw_html and "__renderFrame" in raw_html:
            record = HtmlTemplateRecord(
                slug=source.stem,
                name=source.stem,
                file_path=source,
                sample_data=values,
            )
            options = RenderOptions(
                width=width,
                height=height,
                fps=int(fps),
                duration_sec=float(duration_sec),
                alpha=bool(alpha),
                alpha_format="webm",
            )
            media = render_managed_template(
                record,
                final_path,
                payload=values,
                style=style,
                options=options,
                aspect_preset=aspect_preset,
                wallpapers_dir=Path(wallpapers_dir) if wallpapers_dir else None,
            )
        elif "__vfSetTime" in raw_html:
            from .renderer import inject_safe_area_html

            html_content = inject_safe_area_html(
                raw_html,
                width,
                height,
                aspect_preset,
            )
            media = _render_alpha_with_shared_browser(
                html_content,
                final_path,
                width=width,
                height=height,
                fps=int(fps),
                duration_sec=float(duration_sec),
                aspect_preset=aspect_preset,
            )
        else:
            prepared = final_path.with_name(f".{final_path.stem}.prepared.html")
            try:
                prepare_animatable_html(raw_html, prepared)
                options = RenderOptions(
                    width=width,
                    height=height,
                    fps=int(fps),
                    duration_sec=float(duration_sec),
                    alpha=bool(alpha),
                    alpha_format="webm",
                )
                media = _render_card_html(
                    prepared,
                    values,
                    final_path,
                    options,
                )
            finally:
                prepared.unlink(missing_ok=True)
    except MotionRenderError as exc:
        if alpha:
            final_path.unlink(missing_ok=True)
        raise _normalize_alpha_error(exc) from exc
    if alpha:
        _require_verified_alpha(final_path, "rendered custom template")
    if use_cache:
        cache_store(cache_root, key, final_path, suffix=suffix)
    return _build_result(
        final_path=final_path,
        template_name=source.name,
        aspect_preset=aspect_preset,
        duration_sec=duration_sec,
        alpha=alpha,
        has_alpha=bool(alpha),
        cache_hit=False,
        cache_key=key,
        peak_frame_ms=_peak_frame_ms(duration_sec),
        width=width,
        height=height,
        media=media,
        screen_zone=resolved_screen_zone,
        extra={"motion_theme": theme},
    )


def preview_card_asset(
    kind: str,
    payload: Mapping[str, Any] | BaseModel,
    output_png: Path | str,
    *,
    aspect_preset: AspectPreset = "landscape_16_9",
    sample_t: float = 0.5,
    alpha: bool | None = None,
    style_preset: str | None = None,
    wallpapers_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Render a single preview PNG for a unified card."""
    from .cards_engine.cards import preview_card_png as _preview_card

    values = payload if isinstance(payload, BaseModel) else dict(payload)
    path = _preview_card(
        kind,  # type: ignore[arg-type]
        values,
        Path(output_png),
        sample_t=float(sample_t),
        style_preset=style_preset,
        aspect_preset=aspect_preset,
        alpha=alpha,
        wallpapers_dir=Path(wallpapers_dir) if wallpapers_dir else None,
    )
    return {
        "ok": True,
        "path": str(path),
        "kind": kind,
        "aspect_preset": aspect_preset,
    }


def preview_template_asset(
    template_path: Path | str,
    payload: Mapping[str, Any] | None,
    output_png: Path | str,
    *,
    aspect_preset: AspectPreset = "landscape_16_9",
    sample_t: float = 0.5,
    alpha: bool = True,
    wallpapers_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Render a preview PNG from a managed/custom HTML template."""
    from .cards_engine.renderer import render_preview_png
    from .cards_engine.templates_manager import (
        HtmlTemplateRecord,
        preview_managed_template_lorem,
    )
    from .renderer import inject_safe_area_html

    source = Path(template_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"template não encontrado: {source}")
    raw_html = source.read_text(encoding="utf-8-sig")
    values = _jsonable_params(payload)
    width, height = resolve_aspect_dimensions(aspect_preset)
    destination = Path(output_png)
    if "__initTemplate" in raw_html and "__renderFrame" in raw_html:
        record = HtmlTemplateRecord(
            slug=source.stem,
            name=source.stem,
            file_path=source,
            sample_data=values,
        )
        path = preview_managed_template_lorem(
            record,
            destination,
            sample_data=values or None,
            aspect_preset=aspect_preset,
            sample_t=float(sample_t),
            wallpapers_dir=Path(wallpapers_dir) if wallpapers_dir else None,
        )
    else:
        prepared = destination.with_name(f".{destination.stem}.prepared.html")
        try:
            prepared.write_text(
                inject_safe_area_html(raw_html, width, height, aspect_preset),
                encoding="utf-8",
            )
            path = render_preview_png(
                prepared,
                values,
                destination,
                width=width,
                height=height,
                sample_t=float(sample_t),
                alpha=bool(alpha),
            )
        finally:
            prepared.unlink(missing_ok=True)
    return {
        "ok": True,
        "path": str(path),
        "template_path": str(source),
        "aspect_preset": aspect_preset,
    }


__all__ = [
    "CARD_PEAK_FRAME_RATIO",
    "DEFAULT_PEAK_FRAME_RATIO",
    "RenderAlphaFormat",
    "preview_card_asset",
    "preview_template_asset",
    "render_card_asset",
    "render_custom_template_asset",
    "render_motion_template_asset",
    "render_site3d_asset",
    "resolve_motion_screen_zone",
    "reuse_render_browser",
]
