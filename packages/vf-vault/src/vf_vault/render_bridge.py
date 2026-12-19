"""CLI bridge from vf-vault to the isolated vf-mograph worker."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from vf_core.cli_bridge import WorkerBridgeError, run_worker_json

_MOGRAPH_PROJECT_ENV = "VF_MOGRAPH_PROJECT"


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
) -> dict[str, Any]:
    project_dir = mograph_project_dir()
    if not project_dir.is_dir():
        raise RenderBridgeError(
            "worker_not_available",
            f"projeto vf-mograph ausente em {project_dir}",
        )
    workspace = _workspace_root()
    if request is None:
        command = [
            "uv",
            "run",
            "--project",
            str(project_dir),
            "vf-mograph",
            subcommand,
        ]
        try:
            return run_worker_json(command, cwd=workspace)
        except WorkerBridgeError as exc:
            raise RenderBridgeError(exc.code, exc.stderr_tail) from exc
    with tempfile.TemporaryDirectory(prefix="vf_vault_mograph_") as raw_dir:
        request_path = Path(raw_dir) / "request.json"
        request_path.write_text(
            json.dumps(_jsonable(dict(request)), ensure_ascii=False),
            encoding="utf-8",
        )
        command = [
            "uv",
            "run",
            "--project",
            str(project_dir),
            "vf-mograph",
            subcommand,
            "--request-json",
            str(request_path),
        ]
        try:
            return run_worker_json(command, cwd=workspace)
        except WorkerBridgeError as exc:
            raise RenderBridgeError(exc.code, exc.stderr_tail) from exc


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


def card_catalog_snapshot() -> dict[str, Any]:
    """Local schema snapshot (non-rendering) preserved for compatibility."""
    from .render.cards import get_card_catalog

    return get_card_catalog({})


__all__ = [
    "RenderBridgeError",
    "camera_fx_via_mograph",
    "card_catalog_snapshot",
    "health_via_mograph",
    "mograph_available",
    "mograph_project_dir",
    "preview_card_via_mograph",
    "preview_template_via_mograph",
    "render_card_via_mograph",
    "render_site3d_via_mograph",
    "render_template_via_mograph",
]
