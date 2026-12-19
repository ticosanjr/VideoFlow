"""CLI bridge from vf-vault to the isolated vf-mograph worker."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from vf_core.cli_bridge import WorkerBridgeError, run_worker_json

_MOGRAPH_PROJECT_ENV = "VF_MOGRAPH_PROJECT"
_BRIDGE_CACHE: dict[str, dict[str, Any]] = {}


class RenderBridgeError(RuntimeError):
    """Fail-closed error raised by the vf-mograph bridge."""

    def __init__(self, code: str, stderr_tail: str = "") -> None:
        self.code = code
        self.stderr_tail = stderr_tail
        message = f"{code}: {stderr_tail}" if stderr_tail else code
        super().__init__(message)


def _workspace_root() -> Path:
    return Path(__file__).resolve().parents[4]


def mograph_project_dir() -> Path:
    override = os.environ.get(_MOGRAPH_PROJECT_ENV, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return _workspace_root() / "packages" / "vf-mograph"


def mograph_available() -> bool:
    project_dir = mograph_project_dir()
    return (project_dir / "pyproject.toml").is_file() and (
        project_dir / "src" / "vf_mograph"
    ).is_dir()


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    return value


def _options_payload(options: Any) -> dict[str, Any]:
    if options is None:
        return {}
    if isinstance(options, BaseModel):
        return dict(options.model_dump(mode="json"))
    if isinstance(options, Mapping):
        return dict(options)
    raise ValueError("options inválido")


def _run_mograph_command(
    subcommand: str,
    *,
    request: Mapping[str, Any] | None = None,
    args: Sequence[str] = (),
) -> dict[str, Any]:
    project_dir = mograph_project_dir()
    if not mograph_available():
        raise RenderBridgeError(
            "mograph_unavailable",
            f"projeto vf-mograph indisponível em {project_dir}",
        )
    workspace = _workspace_root()
    base_command = [
        "uv",
        "run",
        "--project",
        str(project_dir),
        "vf-mograph",
        subcommand,
        *[str(item) for item in args],
    ]
    if request is None:
        try:
            return run_worker_json(base_command, cwd=workspace)
        except WorkerBridgeError as exc:
            if exc.code == "worker_launch_failed":
                raise RenderBridgeError("mograph_unavailable", exc.stderr_tail) from exc
            raise RenderBridgeError(exc.code, exc.stderr_tail) from exc
    with tempfile.TemporaryDirectory(prefix="vf_vault_mograph_") as raw_dir:
        request_path = Path(raw_dir) / "request.json"
        request_path.write_text(
            json.dumps(_jsonable(dict(request)), ensure_ascii=False),
            encoding="utf-8",
        )
        command = [*base_command, "--request-json", str(request_path)]
        try:
            return run_worker_json(command, cwd=workspace)
        except WorkerBridgeError as exc:
            if exc.code == "worker_launch_failed":
                raise RenderBridgeError("mograph_unavailable", exc.stderr_tail) from exc
            raise RenderBridgeError(exc.code, exc.stderr_tail) from exc


def clear_bridge_cache() -> None:
    """Limpa o cache em memória das consultas de catálogo/schemas/templates."""
    _BRIDGE_CACHE.clear()


def _cached_mograph_payload(
    cache_key: str,
    subcommand: str,
    *,
    args: Sequence[str] = (),
) -> dict[str, Any]:
    cached = _BRIDGE_CACHE.get(cache_key)
    if cached is not None:
        return copy.deepcopy(cached)
    payload = _run_mograph_command(subcommand, args=args)
    if payload.get("ok") is not True:
        code = str(payload.get("error_code") or "mograph_request_failed")
        message = str(payload.get("error") or payload.get("message") or code)
        raise RenderBridgeError(code, message)
    _BRIDGE_CACHE[cache_key] = copy.deepcopy(payload)
    return payload


def cards_catalog_via_mograph() -> dict[str, Any]:
    """Retorna o catálogo de cards/estilos servido pelo worker vf-mograph."""
    return _cached_mograph_payload("cards_catalog", "cards-catalog")


def card_schema_via_mograph(kind: str) -> dict[str, Any]:
    """Retorna o schema JSON de um tipo de card servido pelo vf-mograph."""
    clean = str(kind or "").strip()
    if not clean:
        raise RenderBridgeError("unknown_card_kind", "kind de card vazio")
    try:
        return _cached_mograph_payload(
            f"card_schema:{clean}",
            "card-schema",
            args=("--kind", clean),
        )
    except RenderBridgeError as exc:
        if exc.code != "worker_failed":
            raise
        try:
            catalog = cards_catalog_via_mograph()
        except RenderBridgeError:
            raise exc from None
        raw_cards = catalog.get("cards")
        kinds = (
            {
                str(item.get("kind"))
                for item in raw_cards
                if isinstance(item, Mapping)
                and str(item.get("kind") or "").strip()
            }
            if isinstance(raw_cards, list)
            else set()
        )
        if clean not in kinds:
            raise RenderBridgeError(
                "unknown_card_kind",
                f"kind de card desconhecido: {clean!r}",
            ) from exc
        raise


def builtin_templates_via_mograph() -> dict[str, Any]:
    """Retorna os metadados dos templates HTML embutidos no vf-mograph."""
    return _cached_mograph_payload("builtin_templates", "builtin-templates")


def builtin_template_records_via_mograph() -> list[Any]:
    """Converte os metadados do vf-mograph em ``HtmlTemplateRecord`` locais."""
    from .db import HtmlTemplateRecord

    payload = builtin_templates_via_mograph()
    raw_templates = payload.get("templates")
    if not isinstance(raw_templates, list):
        raise RenderBridgeError(
            "invalid_mograph_response",
            "builtin-templates sem lista templates",
        )
    created_at = datetime(2026, 1, 1, tzinfo=UTC)
    records: list[HtmlTemplateRecord] = []
    for index, raw in enumerate(raw_templates, start=1):
        if not isinstance(raw, Mapping):
            continue
        slug = str(raw.get("slug") or "").strip()
        file_path = str(raw.get("file_path") or "").strip()
        if not slug or not file_path:
            continue
        tags_raw = raw.get("tags")
        tags = [str(tag) for tag in tags_raw] if isinstance(tags_raw, list) else []
        sample_raw = raw.get("sample_data")
        sample_data = dict(sample_raw) if isinstance(sample_raw, Mapping) else {}
        records.append(
            HtmlTemplateRecord(
                id=-index,
                slug=slug,
                name=str(raw.get("name") or slug),
                description=str(raw.get("description") or ""),
                file_path=Path(file_path),
                sample_data=sample_data,
                default_duration_sec=5.0,
                tags=tags,
                labels=[],
                created_at=created_at,
                updated_at=created_at,
            )
        )
    return records


def render_card_via_mograph(
    kind: str,
    payload: Mapping[str, Any] | BaseModel,
    output_path: Path | str,
    *,
    options: Mapping[str, Any] | BaseModel | None = None,
    style_preset: str | None = None,
    aspect_preset: str = "landscape_16_9",
    duration_sec: float | None = None,
    fps: int | None = None,
    alpha: bool | None = None,
    cache_dir: Path | str | None = None,
    use_cache: bool = True,
    wallpapers_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Invoke ``vf-mograph render-card`` via CLI JSON."""
    opts = _options_payload(options)
    request: dict[str, Any] = {
        "kind": str(kind),
        "payload": _jsonable(payload),
        "output_path": str(output_path),
        "aspect_preset": str(aspect_preset),
        "duration_sec": float(
            duration_sec if duration_sec is not None else opts.get("duration_sec", 5.0)
        ),
        "fps": int(fps if fps is not None else opts.get("fps", 30)),
        "alpha": bool(alpha if alpha is not None else opts.get("alpha", True)),
        "style_preset": style_preset,
        "use_cache": bool(use_cache),
    }
    if cache_dir is not None:
        request["cache_dir"] = str(cache_dir)
    if wallpapers_dir is not None:
        request["wallpapers_dir"] = str(wallpapers_dir)
    if opts.get("width"):
        request["width"] = int(opts["width"])
    if opts.get("height"):
        request["height"] = int(opts["height"])
    return _run_mograph_command("render-card", request=request)


def render_site3d_via_mograph(
    payload: Mapping[str, Any] | BaseModel,
    output_path: Path | str,
    *,
    options: Mapping[str, Any] | BaseModel | None = None,
    aspect_preset: str | None = None,
    duration_sec: float | None = None,
    fps: int | None = None,
    alpha: bool | None = None,
    cache_dir: Path | str | None = None,
    use_cache: bool = True,
    wallpapers_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Invoke ``vf-mograph render-site3d`` via CLI JSON."""
    opts = _options_payload(options)
    data = _jsonable(payload)
    if not isinstance(data, dict):
        raise ValueError("payload do site3d deve ser um objeto")
    request: dict[str, Any] = {
        "payload": data,
        "output_path": str(output_path),
        "aspect_preset": (
            str(aspect_preset) if aspect_preset is not None else data.get("aspect_preset")
        ),
        "duration_sec": float(
            duration_sec if duration_sec is not None else opts.get("duration_sec", 5.0)
        ),
        "fps": int(fps if fps is not None else opts.get("fps", 30)),
        "alpha": bool(alpha if alpha is not None else opts.get("alpha", True)),
        "use_cache": bool(use_cache),
    }
    if cache_dir is not None:
        request["cache_dir"] = str(cache_dir)
    if wallpapers_dir is not None:
        request["wallpapers_dir"] = str(wallpapers_dir)
    if opts.get("width"):
        request["width"] = int(opts["width"])
    if opts.get("height"):
        request["height"] = int(opts["height"])
    return _run_mograph_command("render-site3d", request=request)


def render_template_via_mograph(
    template_path: Path | str,
    payload: Mapping[str, Any] | BaseModel | None,
    output_path: Path | str,
    *,
    options: Mapping[str, Any] | BaseModel | None = None,
    aspect_preset: str = "landscape_16_9",
    duration_sec: float | None = None,
    fps: int | None = None,
    alpha: bool | None = None,
    style: Any = None,
    cache_dir: Path | str | None = None,
    use_cache: bool = True,
    wallpapers_dir: Path | str | None = None,
    theme: str = "default",
    theme_path: str = "",
    dock: str = "auto",
) -> dict[str, Any]:
    """Invoke ``vf-mograph render-template`` via CLI JSON."""
    opts = _options_payload(options)
    params = _jsonable(payload or {})
    if not isinstance(params, dict):
        raise ValueError("payload do template deve ser um objeto")
    if style is not None and "style" not in params:
        params = {**params, "style": _jsonable(style)}
    request: dict[str, Any] = {
        "template_path": str(template_path),
        "params": params,
        "output_path": str(output_path),
        "aspect_preset": str(aspect_preset),
        "duration_sec": float(
            duration_sec if duration_sec is not None else opts.get("duration_sec", 5.0)
        ),
        "fps": int(fps if fps is not None else opts.get("fps", 30)),
        "alpha": bool(alpha if alpha is not None else opts.get("alpha", True)),
        "theme": str(theme),
        "theme_path": str(theme_path),
        "dock": str(dock),
        "use_cache": bool(use_cache),
    }
    if cache_dir is not None:
        request["cache_dir"] = str(cache_dir)
    if wallpapers_dir is not None:
        request["wallpapers_dir"] = str(wallpapers_dir)
    if opts.get("width"):
        request["width"] = int(opts["width"])
    if opts.get("height"):
        request["height"] = int(opts["height"])
    return _run_mograph_command("render-template", request=request)


def preview_card_via_mograph(
    kind: str,
    payload: Mapping[str, Any] | BaseModel,
    output_png: Path | str,
    *,
    aspect_preset: str = "landscape_16_9",
    sample_t: float = 0.5,
    alpha: bool | None = None,
    style_preset: str | None = None,
    wallpapers_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Invoke ``vf-mograph preview-card`` via CLI JSON."""
    request: dict[str, Any] = {
        "kind": str(kind),
        "payload": _jsonable(payload),
        "output_path": str(output_png),
        "aspect_preset": str(aspect_preset),
        "sample_t": float(sample_t),
        "style_preset": style_preset,
    }
    if alpha is not None:
        request["alpha"] = bool(alpha)
    if wallpapers_dir is not None:
        request["wallpapers_dir"] = str(wallpapers_dir)
    return _run_mograph_command("preview-card", request=request)


def preview_template_via_mograph(
    template_path: Path | str,
    payload: Mapping[str, Any] | BaseModel | None,
    output_png: Path | str,
    *,
    aspect_preset: str = "landscape_16_9",
    sample_t: float = 0.5,
    alpha: bool = True,
    wallpapers_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Invoke ``vf-mograph preview-template`` via CLI JSON."""
    params = _jsonable(payload or {})
    request: dict[str, Any] = {
        "template_path": str(template_path),
        "params": params if isinstance(params, dict) else {},
        "output_path": str(output_png),
        "aspect_preset": str(aspect_preset),
        "sample_t": float(sample_t),
        "alpha": bool(alpha),
    }
    if wallpapers_dir is not None:
        request["wallpapers_dir"] = str(wallpapers_dir)
    return _run_mograph_command("preview-template", request=request)


def camera_fx_via_mograph(
    effect: str,
    *,
    duration_frames: int = 90,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    intensity: float = 1.14,
) -> dict[str, Any]:
    """Invoke ``vf-mograph camera-fx`` without any browser."""
    request = {
        "effect": str(effect),
        "duration_frames": int(duration_frames),
        "width": int(width),
        "height": int(height),
        "fps": int(fps),
        "intensity": float(intensity),
    }
    return _run_mograph_command("camera-fx", request=request)


def health_via_mograph() -> dict[str, Any]:
    """Invoke ``vf-mograph health``."""
    return _run_mograph_command("health")


def resolve_template_schema_via_mograph(
    slug_or_kind: str,
    *,
    repo: Any = None,
) -> dict[str, Any]:
    """Resolve schema de card/template built-in via vf-mograph, com fallback repo."""
    from .render.templates_manager import inspect_html_template_schema

    clean = str(slug_or_kind or "").strip()
    if not clean:
        raise ValueError("slug_or_kind não pode ser vazio")
    catalog = cards_catalog_via_mograph()
    raw_cards = catalog.get("cards")
    card_kinds = {
        str(item.get("kind"))
        for item in raw_cards
        if isinstance(item, Mapping) and str(item.get("kind") or "").strip()
    } if isinstance(raw_cards, list) else set()
    if clean in card_kinds:
        payload = card_schema_via_mograph(clean)
        schema = payload.get("schema")
        if not isinstance(schema, Mapping):
            raise RenderBridgeError(
                "invalid_mograph_response",
                f"schema inválido para card {clean!r}",
            )
        return dict(schema)
    if repo is not None:
        getter = getattr(repo, "get_html_template", None)
        if callable(getter):
            record = getter(clean)
            if record is not None:
                return inspect_html_template_schema(record)
    for record in builtin_template_records_via_mograph():
        if str(record.slug) == clean:
            return inspect_html_template_schema(record)
    raise ValueError(f"template não encontrado: {clean!r}")


def card_catalog_snapshot() -> dict[str, Any]:
    """Local schema snapshot (non-rendering) preserved for compatibility."""
    from .render.cards import get_card_catalog

    return get_card_catalog({})


__all__ = [
    "RenderBridgeError",
    "builtin_template_records_via_mograph",
    "builtin_templates_via_mograph",
    "camera_fx_via_mograph",
    "card_catalog_snapshot",
    "card_schema_via_mograph",
    "cards_catalog_via_mograph",
    "clear_bridge_cache",
    "health_via_mograph",
    "mograph_available",
    "mograph_project_dir",
    "preview_card_via_mograph",
    "preview_template_via_mograph",
    "render_card_via_mograph",
    "render_site3d_via_mograph",
    "resolve_template_schema_via_mograph",
    "render_template_via_mograph",
]
