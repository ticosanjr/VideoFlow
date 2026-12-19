"""Command line interface for vf-motion."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

configure_clean_cli()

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-motion")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health_parser = subparsers.add_parser("health")
    health_parser.add_argument(
        "--smoke-matte",
        action="store_true",
        help="run a local rembg smoke test (never downloads weights)",
    )
    subparsers.add_parser("templates")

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
        "--max-effects", type=int, default=0,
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
    apply_parser.add_argument(
        "--per-item-timeout", type=float, default=120.0
    )
    apply_parser.add_argument(
        "--matte-timeout",
        "--matte-timeout-sec",
        type=float,
        default=None,
        dest="matte_timeout_sec",
        help="matte extraction timeout in seconds (> 0)",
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

    args = parser.parse_args(argv)
    if args.command == "health":
        return _print(
            motion_health_impl("", smoke_matte=args.smoke_matte)
        )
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
                    [
                        item.strip()
                        for item in args.allowed_effects.split(",")
                        if item.strip()
                    ]
                    or None
                ),
                allow_cadence_fill=args.allow_cadence_fill,
            )
        )
    if args.command == "templates":
        return _print(motion_templates_impl())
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
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
