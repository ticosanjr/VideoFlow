"""Command line interface for vf-mograph."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from vf_core.env import configure_clean_cli

configure_clean_cli()

from .camera_fx import build_camera_fx_keyframes  # noqa: E402
from .cards_engine.cards import (  # noqa: E402
    CARD_REGISTRY,
    get_card_catalog,
    get_card_schema,
)
from .mcp_server import (  # noqa: E402
    motion_apply_impl,
    motion_apply_review_impl,
    motion_cancel_impl,
    motion_capture_web_scroll_impl,
    motion_health_impl,
    motion_locate_phrase_impl,
    motion_render_graphic_impl,
    motion_render_impl,
    motion_status_impl,
    motion_suggest_camera_fx_impl,
    motion_templates_impl,
)
from .models import MotionRenderError  # noqa: E402
from .pipeline import apply_motion_project  # noqa: E402
from .service import (  # noqa: E402
    preview_card_asset,
    preview_template_asset,
    render_card_asset,
    render_custom_template_asset,
    render_motion_template_asset,
    render_site3d_asset,
)
from .templates import list_templates  # noqa: E402


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _read_json(raw: str) -> Any:
    if not raw:
        return {}
    path = Path(raw).expanduser()
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8-sig"))
    return json.loads(raw)


def _parse_json_object(raw: object, label: str) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        if not raw.strip():
            return {}
        parsed = _read_json(raw)
        if isinstance(parsed, dict):
            return parsed
        raise ValueError(f"{label} deve ser um objeto JSON")
    raise ValueError(f"{label} deve ser um objeto JSON")


def _render_error_code(exc: BaseException) -> str:
    code = getattr(exc, "code", "")
    if isinstance(exc, MotionRenderError) and code:
        return str(code)
    return "validation_error" if isinstance(exc, (ValueError, ValidationError)) else "render_failed"


def _handle_render_card_args(args: argparse.Namespace) -> dict[str, Any]:
    req = _parse_json_object(args.request_json, "request-json") if args.request_json else {}
    kind = args.kind or str(req.get("kind") or req.get("template") or "")
    if not kind:
        raise ValueError("kind é obrigatório")
    raw_payload = args.payload_json or req.get("payload") or req.get("params") or {}
    payload = _parse_json_object(raw_payload, "payload")
    out = args.out or req.get("output_path") or req.get("out")
    if not out:
        raise ValueError("out é obrigatório")
    aspect = args.aspect_preset or str(req.get("aspect_preset") or "landscape_16_9")
    duration = (
        float(args.duration)
        if args.duration is not None
        else float(req.get("duration_sec", req.get("duration", 5.0)))
    )
    fps = int(args.fps if args.fps is not None else req.get("fps", 30))
    alpha = bool(args.alpha) if args.alpha is not None else bool(req.get("alpha", True))
    use_cache = False if args.no_cache else bool(req.get("use_cache", True))
    return {
        "kind": kind,
        "payload": payload,
        "output_path": str(out),
        "aspect_preset": aspect,
        "duration_sec": duration,
        "fps": fps,
        "alpha": alpha,
        "style_preset": args.style_preset
        if args.style_preset is not None
        else req.get("style_preset"),
        "cache_dir": args.cache_dir or req.get("cache_dir"),
        "use_cache": use_cache,
        "wallpapers_dir": args.wallpapers_dir or req.get("wallpapers_dir"),
        "width": int(
            args.width if getattr(args, "width", None) is not None else req.get("width", 0)
        )
        or None,
        "height": int(
            args.height if getattr(args, "height", None) is not None else req.get("height", 0)
        )
        or None,
    }


def _handle_render_site3d_args(args: argparse.Namespace) -> dict[str, Any]:
    req = _parse_json_object(args.request_json, "request-json") if args.request_json else {}
    raw_payload = args.payload_json or req.get("payload") or req.get("params") or req
    payload = _parse_json_object(raw_payload, "payload")
    out = args.out or req.get("output_path") or req.get("out")
    if not out:
        raise ValueError("out é obrigatório")
    aspect = args.aspect_preset or req.get("aspect_preset")
    duration = (
        float(args.duration)
        if args.duration is not None
        else float(req.get("duration_sec", req.get("duration", 5.0)))
    )
    fps = int(args.fps if args.fps is not None else req.get("fps", 30))
    alpha = bool(args.alpha) if args.alpha is not None else bool(req.get("alpha", True))
    use_cache = False if args.no_cache else bool(req.get("use_cache", True))
    return {
        "payload": payload,
        "output_path": str(out),
        "aspect_preset": aspect,
        "duration_sec": duration,
        "fps": fps,
        "alpha": alpha,
        "cache_dir": args.cache_dir or req.get("cache_dir"),
        "use_cache": use_cache,
        "wallpapers_dir": args.wallpapers_dir or req.get("wallpapers_dir"),
        "width": int(
            args.width if getattr(args, "width", None) is not None else req.get("width", 0)
        )
        or None,
        "height": int(
            args.height if getattr(args, "height", None) is not None else req.get("height", 0)
        )
        or None,
    }


def _handle_render_template_args(args: argparse.Namespace) -> dict[str, Any]:
    req = _parse_json_object(args.request_json, "request-json") if args.request_json else {}
    template_name = args.template or str(req.get("template") or "")
    template_path = args.template_path or req.get("template_path") or req.get("template_file")
    raw_params = args.params or req.get("params") or req.get("payload") or req.get("data") or {}
    params = _parse_json_object(raw_params, "params")
    out = args.out or req.get("output_path") or req.get("out")
    if not out:
        raise ValueError("out é obrigatório")
    return {
        "template_name": template_name,
        "template_path": template_path,
        "params": params,
        "output_path": str(out),
        "aspect_preset": args.aspect_preset or req.get("aspect_preset"),
        "duration": args.duration
        if args.duration is not None
        else req.get("duration_sec", req.get("duration")),
        "fps": int(args.fps if args.fps is not None else req.get("fps", 30)),
        "alpha": bool(args.alpha) if args.alpha is not None else bool(req.get("alpha", True)),
        "theme": args.theme or str(req.get("theme") or "default"),
        "theme_path": args.theme_path or str(req.get("theme_path") or ""),
        "dock": args.dock or str(req.get("dock") or "auto"),
        "style_preset": args.style_preset
        if args.style_preset is not None
        else req.get("style_preset"),
        "cache_dir": args.cache_dir or req.get("cache_dir"),
        "use_cache": False if args.no_cache else bool(req.get("use_cache", True)),
        "wallpapers_dir": args.wallpapers_dir or req.get("wallpapers_dir"),
        "width": int(
            args.width if getattr(args, "width", None) is not None else req.get("width", 0)
        )
        or None,
        "height": int(
            args.height if getattr(args, "height", None) is not None else req.get("height", 0)
        )
        or None,
    }


def _builtin_templates_payload() -> dict[str, Any]:
    """Metadados dos templates HTML embutidos no cards_engine do vf-mograph."""
    templates_dir = Path(__file__).resolve().parent / "cards_engine" / "templates"
    card_by_file = {info.template_name: info for info in CARD_REGISTRY.values()}
    templates: list[dict[str, Any]] = []
    for path in sorted(templates_dir.glob("*.html"), key=lambda item: item.name):
        resolved = path.resolve()
        info = card_by_file.get(path.name)
        if info is not None:
            slug = str(info.kind)
            name = info.label
            description = info.description
            tags = [info.default_tag]
            sample_data = dict(info.example)
        elif path.name == "site_3d.html":
            slug = "site_3d"
            name = "Site 3D"
            description = "Página web em perspectiva 3D com scroll suave."
            tags = ["tipo:template"]
            sample_data = {}
        else:
            slug = path.stem
            name = path.stem.replace("_", " ").title()
            description = "Template HTML built-in."
            tags = ["tipo:template"]
            sample_data = {}
        templates.append(
            {
                "slug": slug,
                "name": name,
                "description": description,
                "file_path": str(resolved),
                "tags": tags,
                "sample_data": sample_data,
            }
        )
    return {"ok": True, "templates": templates}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-mograph")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health_parser = subparsers.add_parser("health")
    health_parser.add_argument(
        "--smoke-matte",
        action="store_true",
        help="run a local rembg smoke test (never downloads weights)",
    )
    subparsers.add_parser("templates")
    subparsers.add_parser(
        "cards-catalog", help="list built-in cards catalog + style presets (JSON)"
    )
    card_schema_parser = subparsers.add_parser(
        "card-schema", help="show introspectable schema for a card kind (JSON)"
    )
    card_schema_parser.add_argument("--kind", default="")
    card_schema_parser.add_argument("--request-json", default="")
    subparsers.add_parser(
        "builtin-templates", help="list built-in HTML template metadata (JSON)"
    )

    locate_parser = subparsers.add_parser("locate-phrase")
    locate_parser.add_argument("job_state")
    locate_parser.add_argument("query")
    locate_parser.add_argument("--near-sec", type=float, default=None)
    locate_parser.add_argument("--max-matches", type=int, default=5)

    camera_fx_parser = subparsers.add_parser("suggest-camera-fx")
    camera_fx_parser.add_argument("--job-state", default="")
    camera_fx_parser.add_argument("--video", default="")
    camera_fx_parser.add_argument("--transcript", default="")
    camera_fx_parser.add_argument(
        "--max-effects",
        type=int,
        default=0,
        help="0 = cota proporcional automática",
    )
    camera_fx_parser.add_argument("--min-gap", type=float, default=35.0)
    camera_fx_parser.add_argument("--mode", default="")
    camera_fx_parser.add_argument("--allowed-effects", default="")
    camera_fx_parser.add_argument(
        "--allow-cadence-fill",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="allow_cadence_fill",
    )

    graphic_parser = subparsers.add_parser("render-graphic")
    graphic_parser.add_argument("--output-dir", required=True)
    graphic_parser.add_argument("--template", required=True)
    graphic_parser.add_argument("--params", default="{}")
    graphic_parser.add_argument("--duration", type=float, default=3.5)
    graphic_parser.add_argument("--width", type=int, default=1920)
    graphic_parser.add_argument("--height", type=int, default=1080)
    graphic_parser.add_argument("--fps", type=int, default=30)
    graphic_parser.add_argument("--name", default="graphic_01")
    graphic_parser.add_argument("--theme", default="default")
    graphic_parser.add_argument("--theme-path", default="")
    graphic_parser.add_argument("--dock", default="auto")

    scroll_parser = subparsers.add_parser("capture-web-scroll")
    scroll_parser.add_argument("--output-dir", required=True)
    scroll_parser.add_argument("--url", required=True)
    scroll_parser.add_argument("--duration", type=float, default=5.0)
    scroll_parser.add_argument("--width", type=int, default=1280)
    scroll_parser.add_argument("--height", type=int, default=720)
    scroll_parser.add_argument("--fps", type=int, default=30)
    scroll_parser.add_argument(
        "--scroll-speed", type=float, default=120.0, dest="scroll_speed_px_s"
    )
    scroll_parser.add_argument("--name", default="web_scroll_01")

    apply_parser = subparsers.add_parser("apply")
    apply_parser.add_argument("--output-dir", required=True)
    apply_parser.add_argument(
        "--items",
        required=True,
        help="JSON file or literal list of motion placements",
    )
    apply_parser.add_argument("--job-state", default="")
    apply_parser.add_argument("--video", default="")
    apply_parser.add_argument("--transcript", default="")
    apply_parser.add_argument(
        "--review",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="generate_review_html",
    )
    apply_parser.add_argument("--project-name", default="")
    apply_parser.add_argument("--shared-cache-dir", default="")
    apply_parser.add_argument(
        "--allow-matte-download",
        action="store_true",
        help="allow rembg to download u2net weights on first matte use",
    )
    apply_parser.add_argument(
        "--fallback-matte-error",
        action="store_true",
        help="text_behind keeps only the sign if matte fails/times out",
    )
    apply_parser.add_argument("--background", action="store_true")
    apply_parser.add_argument("--per-item-timeout", type=float, default=120.0)
    apply_parser.add_argument(
        "--matte-timeout",
        "--matte-timeout-sec",
        type=float,
        default=None,
        dest="matte_timeout_sec",
        help="matte extraction timeout in seconds (> 0)",
    )
    apply_parser.add_argument(
        "--defer-compile",
        action="store_true",
        help="render WebMs and write manifests/motion.json without compiling .kdenlive",
    )

    review_parser = subparsers.add_parser("apply-review")
    review_parser.add_argument("job_state")
    review_parser.add_argument("overrides")
    review_parser.add_argument("output_dir")
    review_parser.add_argument(
        "--no-refresh-downstream",
        action="store_true",
        dest="no_refresh_downstream",
    )

    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("output_dir")

    cancel_parser = subparsers.add_parser("cancel")
    cancel_parser.add_argument("output_dir")

    render_parser = subparsers.add_parser("render")
    render_parser.add_argument("kdenlive_path")
    render_parser.add_argument("output_mp4", nargs="?", default="")
    render_parser.add_argument(
        "--mode",
        choices=("preview", "final"),
        default="final",
    )
    render_parser.add_argument("--cpu", action="store_true")
    render_parser.add_argument(
        "--no-auto-suffix",
        action="store_true",
    )

    p_render_card = subparsers.add_parser(
        "render-card", help="render a unified card as verified WebM alpha (JSON)"
    )
    p_render_card.add_argument("--request-json", default="")
    p_render_card.add_argument("--kind", default="")
    p_render_card.add_argument("--payload-json", default="")
    p_render_card.add_argument("--out", "--output", dest="out", default=None)
    p_render_card.add_argument("--aspect-preset", default=None)
    p_render_card.add_argument("--duration", type=float, default=None)
    p_render_card.add_argument("--fps", type=int, default=None)
    p_render_card.add_argument("--width", type=int, default=None)
    p_render_card.add_argument("--height", type=int, default=None)
    p_render_card.add_argument("--style-preset", default=None)
    p_render_card.add_argument("--cache-dir", default=None)
    p_render_card.add_argument("--no-cache", action="store_true")
    p_render_card.add_argument(
        "--alpha",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p_render_card.add_argument("--wallpapers-dir", default=None)

    p_render_site3d = subparsers.add_parser(
        "render-site3d", help="render a 3D site card as verified WebM alpha (JSON)"
    )
    p_render_site3d.add_argument("--request-json", default="")
    p_render_site3d.add_argument("--payload-json", default="")
    p_render_site3d.add_argument("--out", "--output", dest="out", default=None)
    p_render_site3d.add_argument("--aspect-preset", default=None)
    p_render_site3d.add_argument("--duration", type=float, default=None)
    p_render_site3d.add_argument("--fps", type=int, default=None)
    p_render_site3d.add_argument("--width", type=int, default=None)
    p_render_site3d.add_argument("--height", type=int, default=None)
    p_render_site3d.add_argument("--cache-dir", default=None)
    p_render_site3d.add_argument("--no-cache", action="store_true")
    p_render_site3d.add_argument(
        "--alpha",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p_render_site3d.add_argument("--wallpapers-dir", default=None)

    p_render_template = subparsers.add_parser(
        "render-template", help="render a motion/custom HTML template (JSON)"
    )
    p_render_template.add_argument("--request-json", default="")
    p_render_template.add_argument("--template", default="")
    p_render_template.add_argument("--template-path", default=None)
    p_render_template.add_argument("--params", default="")
    p_render_template.add_argument("--out", "--output", dest="out", default=None)
    p_render_template.add_argument("--aspect-preset", default=None)
    p_render_template.add_argument("--duration", type=float, default=None)
    p_render_template.add_argument("--fps", type=int, default=None)
    p_render_template.add_argument("--width", type=int, default=None)
    p_render_template.add_argument("--height", type=int, default=None)
    p_render_template.add_argument("--theme", default=None)
    p_render_template.add_argument("--theme-path", default=None)
    p_render_template.add_argument("--dock", default=None)
    p_render_template.add_argument("--style-preset", default=None)
    p_render_template.add_argument("--cache-dir", default=None)
    p_render_template.add_argument("--no-cache", action="store_true")
    p_render_template.add_argument(
        "--alpha",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p_render_template.add_argument("--wallpapers-dir", default=None)

    p_apply_stage = subparsers.add_parser(
        "apply-stage", help="apply motion placements to a Kdenlive stage (JSON)"
    )
    p_apply_stage.add_argument("--request-json", default="")
    p_apply_stage.add_argument("--output-dir", default=None)
    p_apply_stage.add_argument("--items", default="")
    p_apply_stage.add_argument("--job-state", default=None)
    p_apply_stage.add_argument("--video", default=None)
    p_apply_stage.add_argument("--transcript", default=None)
    p_apply_stage.add_argument("--project-name", default=None)
    p_apply_stage.add_argument("--fallback-matte-error", action="store_true")
    p_apply_stage.add_argument("--allow-matte-download", action="store_true")
    p_apply_stage.add_argument("--background", action="store_true")
    p_apply_stage.add_argument("--per-item-timeout", type=float, default=None)
    p_apply_stage.add_argument("--matte-timeout", type=float, default=None)
    p_apply_stage.add_argument("--shared-cache-dir", default="")
    p_apply_stage.add_argument(
        "--defer-compile",
        action="store_true",
        help="render WebMs and write manifests/motion.json without compiling .kdenlive",
    )

    p_camera_fx = subparsers.add_parser(
        "camera-fx", help="build V1 camera FX keyframes without launching Chromium"
    )
    p_camera_fx.add_argument("--request-json", default="")
    p_camera_fx.add_argument("--effect", default="")
    p_camera_fx.add_argument("--duration-frames", type=int, default=None)
    p_camera_fx.add_argument("--duration-sec", type=float, default=None)
    p_camera_fx.add_argument("--width", type=int, default=None)
    p_camera_fx.add_argument("--height", type=int, default=None)
    p_camera_fx.add_argument("--fps", type=int, default=None)
    p_camera_fx.add_argument("--intensity", type=float, default=None)

    p_preview_card = subparsers.add_parser(
        "preview-card", help="render a single preview PNG for a card (JSON)"
    )
    p_preview_card.add_argument("--request-json", default="")
    p_preview_card.add_argument("--kind", default="")
    p_preview_card.add_argument("--payload-json", default="")
    p_preview_card.add_argument("--out", "--output", dest="out", default=None)
    p_preview_card.add_argument("--aspect-preset", default=None)
    p_preview_card.add_argument("--sample-t", type=float, default=None)
    p_preview_card.add_argument("--style-preset", default=None)
    p_preview_card.add_argument("--alpha", action=argparse.BooleanOptionalAction, default=None)
    p_preview_card.add_argument("--wallpapers-dir", default=None)

    p_preview_template = subparsers.add_parser(
        "preview-template", help="render a single preview PNG for a template (JSON)"
    )
    p_preview_template.add_argument("--request-json", default="")
    p_preview_template.add_argument("--template-path", default=None)
    p_preview_template.add_argument("--params", default="")
    p_preview_template.add_argument("--out", "--output", dest="out", default=None)
    p_preview_template.add_argument("--aspect-preset", default=None)
    p_preview_template.add_argument("--sample-t", type=float, default=None)
    p_preview_template.add_argument("--alpha", action=argparse.BooleanOptionalAction, default=None)
    p_preview_template.add_argument("--wallpapers-dir", default=None)

    args = parser.parse_args(argv)
    if args.command == "health":
        return _print(motion_health_impl("", smoke_matte=args.smoke_matte))
    if args.command == "suggest-camera-fx":
        return _print(
            motion_suggest_camera_fx_impl(
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                max_effects=args.max_effects,
                min_gap_sec=args.min_gap,
                mode=args.mode,
                allowed_effects=(
                    [item.strip() for item in args.allowed_effects.split(",") if item.strip()]
                    or None
                ),
                allow_cadence_fill=args.allow_cadence_fill,
            )
        )
    if args.command == "templates":
        return _print(motion_templates_impl())
    if args.command == "cards-catalog":
        catalog = get_card_catalog()
        return _print(
            {
                "ok": True,
                **catalog,
                "presets": catalog["style_presets"],
            }
        )
    if args.command == "card-schema":
        try:
            req = (
                _parse_json_object(args.request_json, "request-json")
                if args.request_json
                else {}
            )
            kind = str(args.kind or req.get("kind") or "").strip()
            if not kind or kind not in CARD_REGISTRY:
                return _print(
                    {
                        "ok": False,
                        "error_code": "unknown_card_kind",
                        "error": f"kind de card desconhecido: {kind!r}",
                    }
                )
            return _print({"ok": True, "schema": get_card_schema(kind)})
        except (ValueError, ValidationError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "unknown_card_kind",
                    "error": str(exc),
                }
            )
    if args.command == "builtin-templates":
        return _print(_builtin_templates_payload())
    if args.command == "locate-phrase":
        return _print(
            motion_locate_phrase_impl(
                job_state_path=args.job_state,
                query=args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
            )
        )
    if args.command == "render-graphic":
        try:
            params = _read_json(args.params)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use um JSON de parâmetros válido.",
                }
            )
        if not isinstance(params, dict):
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": "params must be a JSON object",
                    "fix_hint": "Use um objeto JSON de parâmetros.",
                }
            )
        return _print(
            motion_render_graphic_impl(
                output_dir=args.output_dir,
                template=args.template,
                params=params,
                duration_sec=args.duration,
                width=args.width,
                height=args.height,
                fps=args.fps,
                name=args.name,
                theme=args.theme,
                theme_path=args.theme_path,
                dock=args.dock,
            )
        )
    if args.command == "capture-web-scroll":
        return _print(
            motion_capture_web_scroll_impl(
                output_dir=args.output_dir,
                url=args.url,
                duration_sec=args.duration,
                width=args.width,
                height=args.height,
                fps=args.fps,
                scroll_speed_px_s=args.scroll_speed_px_s,
                name=args.name,
            )
        )
    if args.command == "apply":
        try:
            items = _read_json(args.items)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use um arquivo JSON com uma lista.",
                }
            )
        if not isinstance(items, list):
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": "items must be a JSON list",
                    "fix_hint": "Use um arquivo JSON com uma lista.",
                }
            )
        if bool(args.defer_compile):
            try:
                result = apply_motion_project(
                    output_dir=Path(args.output_dir),
                    items=items,
                    job_state_path=(
                        Path(args.job_state) if args.job_state else None
                    ),
                    video_path=(
                        Path(args.video) if args.video else None
                    ),
                    transcript_path=(
                        Path(args.transcript) if args.transcript else None
                    ),
                    generate_review_html=args.generate_review_html,
                    project_name=args.project_name,
                    fallback_on_matte_error=args.fallback_matte_error,
                    allow_matte_download=args.allow_matte_download,
                    background=args.background,
                    per_item_timeout_sec=float(args.per_item_timeout),
                    matte_timeout_sec=args.matte_timeout_sec,
                    defer_compile=True,
                    shared_cache_dir=(
                        args.shared_cache_dir
                        if str(args.shared_cache_dir).strip()
                        else None
                    ),
                )
                return _print(
                    {"ok": True, **result.model_dump(mode="json")}
                )
            except (
                MotionRenderError,
                ValidationError,
                OSError,
                RuntimeError,
                ValueError,
            ) as exc:
                return _print(
                    {
                        "ok": False,
                        "error_code": _render_error_code(exc),
                        "error": str(exc),
                    }
                )
        return _print(
            motion_apply_impl(
                output_dir=args.output_dir,
                items=items,
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                generate_review_html=args.generate_review_html,
                project_name=args.project_name,
                fallback_on_matte_error=args.fallback_matte_error,
                allow_matte_download=args.allow_matte_download,
                background=args.background,
                per_item_timeout_sec=args.per_item_timeout,
                matte_timeout_sec=args.matte_timeout_sec,
                shared_cache_dir=(
                    args.shared_cache_dir
                    if str(args.shared_cache_dir).strip()
                    else None
                ),
            )
        )
    if args.command == "apply-review":
        return _print(
            motion_apply_review_impl(
                job_state_path=args.job_state,
                overrides_path=args.overrides,
                output_dir=args.output_dir,
                refresh_downstream=not args.no_refresh_downstream,
            )
        )
    if args.command == "status":
        return _print(motion_status_impl(args.output_dir))
    if args.command == "cancel":
        return _print(motion_cancel_impl(args.output_dir))
    if args.command == "render":
        return _print(
            motion_render_impl(
                kdenlive_path=args.kdenlive_path,
                output_mp4_path=args.output_mp4,
                mode=args.mode,
                use_nvenc=not args.cpu,
                auto_suffix_if_locked=not args.no_auto_suffix,
            )
        )
    if args.command == "render-card":
        try:
            kwargs = _handle_render_card_args(args)
            return _print(render_card_asset(**kwargs))
        except (MotionRenderError, ValidationError, OSError, ValueError) as exc:
            return _print({"ok": False, "error_code": _render_error_code(exc), "error": str(exc)})
    if args.command == "render-site3d":
        try:
            kwargs = _handle_render_site3d_args(args)
            return _print(render_site3d_asset(**kwargs))
        except (MotionRenderError, ValidationError, OSError, ValueError) as exc:
            return _print({"ok": False, "error_code": _render_error_code(exc), "error": str(exc)})
    if args.command == "render-template":
        try:
            spec = _handle_render_template_args(args)
            out = spec["output_path"]
            aspect = spec["aspect_preset"] or "landscape_16_9"
            template_path = spec["template_path"]
            template_name = spec["template_name"]
            motion_names = {str(item["name"]) for item in list_templates()}
            if template_path or (
                template_name
                and template_name not in motion_names
                and template_name not in CARD_REGISTRY
                and Path(template_name).expanduser().is_file()
            ):
                resolved_path = Path(template_path or template_name).expanduser()
                duration = float(spec["duration"] if spec["duration"] is not None else 5.0)
                result = render_custom_template_asset(
                    resolved_path,
                    spec["params"],
                    out,
                    aspect_preset=aspect,
                    duration_sec=duration,
                    fps=spec["fps"],
                    alpha=spec["alpha"],
                    style=spec["style_preset"],
                    theme=spec["theme"],
                    cache_dir=spec["cache_dir"],
                    use_cache=spec["use_cache"],
                    wallpapers_dir=spec["wallpapers_dir"],
                    width=spec.get("width"),
                    height=spec.get("height"),
                )
            elif template_name in CARD_REGISTRY:
                duration = float(spec["duration"] if spec["duration"] is not None else 5.0)
                result = render_card_asset(
                    template_name,
                    spec["params"],
                    out,
                    aspect_preset=aspect,
                    duration_sec=duration,
                    fps=spec["fps"],
                    alpha=spec["alpha"],
                    style_preset=spec["style_preset"],
                    cache_dir=spec["cache_dir"],
                    use_cache=spec["use_cache"],
                    wallpapers_dir=spec["wallpapers_dir"],
                    width=spec.get("width"),
                    height=spec.get("height"),
                )
            elif template_name in motion_names:
                duration = float(spec["duration"] if spec["duration"] is not None else 3.5)
                result = render_motion_template_asset(
                    template_name,
                    spec["params"],
                    out,
                    aspect_preset=aspect,
                    duration_sec=duration,
                    fps=spec["fps"],
                    theme=spec["theme"],
                    theme_path=spec["theme_path"],
                    dock=spec["dock"],
                    cache_dir=spec["cache_dir"],
                    use_cache=spec["use_cache"],
                )
            else:
                raise ValueError(f"template desconhecido: {template_name!r}")
            return _print(result)
        except (MotionRenderError, ValidationError, OSError, ValueError) as exc:
            return _print({"ok": False, "error_code": _render_error_code(exc), "error": str(exc)})
    if args.command == "apply-stage":
        try:
            req = _parse_json_object(args.request_json, "request-json") if args.request_json else {}
            output_dir = args.output_dir or req.get("output_dir") or req.get("output")
            if not output_dir:
                raise ValueError("output_dir é obrigatório")
            raw_items = args.items or req.get("items") or []
            items = _read_json(raw_items) if isinstance(raw_items, str) and raw_items else raw_items
            if not isinstance(items, list):
                raise ValueError("items deve ser uma lista JSON")
            kwargs: dict[str, Any] = {
                "output_dir": str(output_dir),
                "items": items,
                "job_state_path": str(
                    args.job_state or req.get("job_state_path") or req.get("job_state") or ""
                ),
                "video_path": str(args.video or req.get("video_path") or req.get("video") or ""),
                "transcript_path": str(
                    args.transcript or req.get("transcript_path") or req.get("transcript") or ""
                ),
                "generate_review_html": bool(req.get("generate_review_html", True)),
                "project_name": str(args.project_name or req.get("project_name") or ""),
                "fallback_on_matte_error": bool(
                    args.fallback_matte_error or req.get("fallback_on_matte_error", False)
                ),
                "allow_matte_download": bool(
                    args.allow_matte_download or req.get("allow_matte_download", False)
                ),
                "background": bool(args.background or req.get("background", False)),
                "per_item_timeout_sec": float(
                    args.per_item_timeout
                    if args.per_item_timeout is not None
                    else req.get("per_item_timeout_sec", 120.0)
                ),
                "matte_timeout_sec": args.matte_timeout
                if args.matte_timeout is not None
                else req.get("matte_timeout_sec"),
                "shared_cache_dir": (
                    args.shared_cache_dir
                    or req.get("shared_cache_dir")
                    or None
                ),
            }
            defer_compile = bool(
                args.defer_compile or req.get("defer_compile", False)
            )
            if defer_compile:
                result = apply_motion_project(
                    output_dir=Path(str(output_dir)),
                    items=items,
                    job_state_path=(
                        Path(kwargs["job_state_path"])
                        if kwargs["job_state_path"]
                        else None
                    ),
                    video_path=(
                        Path(kwargs["video_path"])
                        if kwargs["video_path"]
                        else None
                    ),
                    transcript_path=(
                        Path(kwargs["transcript_path"])
                        if kwargs["transcript_path"]
                        else None
                    ),
                    generate_review_html=bool(
                        kwargs["generate_review_html"]
                    ),
                    project_name=str(kwargs["project_name"]),
                    fallback_on_matte_error=bool(
                        kwargs["fallback_on_matte_error"]
                    ),
                    allow_matte_download=bool(
                        kwargs["allow_matte_download"]
                    ),
                    background=bool(kwargs["background"]),
                    per_item_timeout_sec=float(
                        kwargs["per_item_timeout_sec"]
                    ),
                    matte_timeout_sec=kwargs["matte_timeout_sec"],
                    defer_compile=True,
                    shared_cache_dir=kwargs["shared_cache_dir"],
                )
                return _print(
                    {"ok": True, **result.model_dump(mode="json")}
                )
            return _print(motion_apply_impl(**kwargs))
        except (MotionRenderError, ValidationError, OSError, RuntimeError, ValueError) as exc:
            return _print({"ok": False, "error_code": _render_error_code(exc), "error": str(exc)})
    if args.command == "camera-fx":
        try:
            req = _parse_json_object(args.request_json, "request-json") if args.request_json else {}
            effect = args.effect or str(req.get("effect") or "")
            if not effect:
                raise ValueError("effect é obrigatório")
            fps = int(args.fps if args.fps is not None else req.get("fps", 30))
            if args.duration_frames is not None:
                frames = int(args.duration_frames)
            elif req.get("duration_frames") is not None:
                frames = int(req["duration_frames"])
            elif args.duration_sec is not None or req.get("duration_sec") is not None:
                duration_sec = float(
                    args.duration_sec if args.duration_sec is not None else req["duration_sec"]
                )
                frames = max(1, int(round(duration_sec * fps)))
            else:
                frames = 90
            width = int(args.width if args.width is not None else req.get("width", 1920))
            height = int(args.height if args.height is not None else req.get("height", 1080))
            intensity = float(
                args.intensity if args.intensity is not None else req.get("intensity", 1.14)
            )
            keyframes = build_camera_fx_keyframes(
                effect,  # type: ignore[arg-type]
                duration_frames=frames,
                width=width,
                height=height,
                intensity=intensity,
                fps=fps,
            )
            return _print(
                {
                    "ok": True,
                    "effect": effect,
                    "duration_frames": frames,
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "intensity": intensity,
                    "browser_used": False,
                    "keyframes": keyframes,
                }
            )
        except (ValueError, ValidationError) as exc:
            return _print({"ok": False, "error_code": "validation_error", "error": str(exc)})
    if args.command == "preview-card":
        try:
            req = _parse_json_object(args.request_json, "request-json") if args.request_json else {}
            kind = args.kind or str(req.get("kind") or req.get("template") or "")
            if not kind:
                raise ValueError("kind é obrigatório")
            payload = _parse_json_object(
                args.payload_json or req.get("payload") or req.get("params") or {},
                "payload",
            )
            out = args.out or req.get("output_path") or req.get("out")
            if not out:
                raise ValueError("out é obrigatório")
            return _print(
                preview_card_asset(
                    kind,
                    payload,
                    str(out),
                    aspect_preset=str(
                        args.aspect_preset or req.get("aspect_preset") or "landscape_16_9"
                    ),
                    sample_t=float(
                        args.sample_t if args.sample_t is not None else req.get("sample_t", 0.5)
                    ),
                    alpha=args.alpha if args.alpha is not None else req.get("alpha"),
                    style_preset=args.style_preset
                    if args.style_preset is not None
                    else req.get("style_preset"),
                    wallpapers_dir=args.wallpapers_dir or req.get("wallpapers_dir"),
                )
            )
        except (MotionRenderError, ValidationError, OSError, ValueError) as exc:
            return _print({"ok": False, "error_code": _render_error_code(exc), "error": str(exc)})
    if args.command == "preview-template":
        try:
            req = _parse_json_object(args.request_json, "request-json") if args.request_json else {}
            template_path = (
                args.template_path or req.get("template_path") or req.get("template_file")
            )
            if not template_path:
                raise ValueError("template_path é obrigatório")
            payload = _parse_json_object(
                args.params or req.get("params") or req.get("payload") or {}, "params"
            )
            out = args.out or req.get("output_path") or req.get("out")
            if not out:
                raise ValueError("out é obrigatório")
            return _print(
                preview_template_asset(
                    str(template_path),
                    payload,
                    str(out),
                    aspect_preset=str(
                        args.aspect_preset or req.get("aspect_preset") or "landscape_16_9"
                    ),
                    sample_t=float(
                        args.sample_t if args.sample_t is not None else req.get("sample_t", 0.5)
                    ),
                    alpha=bool(args.alpha)
                    if args.alpha is not None
                    else bool(req.get("alpha", True)),
                    wallpapers_dir=args.wallpapers_dir or req.get("wallpapers_dir"),
                )
            )
        except (MotionRenderError, ValidationError, OSError, ValueError) as exc:
            return _print({"ok": False, "error_code": _render_error_code(exc), "error": str(exc)})
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
