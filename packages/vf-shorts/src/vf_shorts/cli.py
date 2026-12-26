"""Command line interface for vf-shorts."""

from __future__ import annotations

import argparse
import json
from typing import Any

from vf_core.env import configure_clean_cli

configure_clean_cli()

from .mcp_server import (  # noqa: E402
    shorts_create_impl,
    shorts_health_impl,
    shorts_locate_phrase_impl,
    shorts_render_impl,
    shorts_suggest_hooks_impl,
)


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    except BrokenPipeError:
        return 0


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-shorts")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health")

    hooks_parser = subparsers.add_parser("suggest-hooks")
    hooks_parser.add_argument("--job-state", default="")
    hooks_parser.add_argument("--video", default="")
    hooks_parser.add_argument("--transcript", default="")
    hooks_parser.add_argument("--max-hooks", type=int, default=5)
    hooks_parser.add_argument("--min-duration", type=float, default=25.0)
    hooks_parser.add_argument("--max-duration", type=float, default=55.0)

    create_parser = subparsers.add_parser("create")
    create_parser.add_argument("--output-dir", required=True)
    create_parser.add_argument("--start", type=float, default=None)
    create_parser.add_argument("--end", type=float, default=None)
    create_parser.add_argument("--job-state", default="")
    create_parser.add_argument("--video", default="")
    create_parser.add_argument("--transcript", default="")
    create_parser.add_argument("--scene-map-path", default="")
    create_parser.add_argument(
        "--layout",
        choices=(
            "auto",
            "full_face",
            "split_screen",
            "screen_speaker_split",
            "faceless_broll",
            "broll_with_face_pip",
        ),
        default="full_face",
    )
    create_parser.add_argument(
        "--source-mode",
        choices=("from_long_job", "standalone_vertical"),
        default="from_long_job",
    )
    create_parser.add_argument(
        "--pip-corner",
        choices=("top_left", "top_right", "bottom_left", "bottom_right"),
        default="bottom_right",
    )
    create_parser.add_argument("--bottom-media", default="")
    create_parser.add_argument(
        "--bottom-media-paths",
        default="",
        help="comma-separated rotating bottom media paths",
    )
    create_parser.add_argument("--bottom-start", type=float, default=0.0)
    create_parser.add_argument(
        "--bottom-fit-mode",
        choices=("cover", "blur_bg"),
        default="cover",
    )
    create_parser.add_argument("--subtitle", default="")
    create_parser.add_argument(
        "--track-face",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    create_parser.add_argument("--split-ratio", type=float, default=0.50)
    create_parser.add_argument("--max-loop-repeats", type=float, default=None)
    create_parser.add_argument("--generate-qa-sheet", action="store_true")
    create_parser.add_argument("--qa-timeout", type=float, default=0.0)
    create_parser.add_argument("--speaker-x", type=float, default=None, dest="speaker_x")
    create_parser.add_argument("--short-name", default="short_01")
    create_parser.add_argument("--shared-cache-dir", default="")

    locate_parser = subparsers.add_parser("locate-phrase")
    locate_parser.add_argument("job_state")
    locate_parser.add_argument("query")
    locate_parser.add_argument("--near-sec", type=float, default=None)
    locate_parser.add_argument("--max-matches", type=int, default=5)
    locate_parser.add_argument("--which", choices=("edited", "source"), default="edited")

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
        return _print(shorts_health_impl(""))
    if args.command == "suggest-hooks":
        return _print(
            shorts_suggest_hooks_impl(
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                max_hooks=args.max_hooks,
                min_duration_sec=args.min_duration,
                max_duration_sec=args.max_duration,
            )
        )
    if args.command == "create":
        return _print(
            shorts_create_impl(
                output_dir=args.output_dir,
                start_sec=args.start,
                end_sec=args.end,
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                scene_map_path=args.scene_map_path,
                layout=args.layout,
                bottom_media_path=args.bottom_media,
                bottom_media_paths=(
                    [item.strip() for item in args.bottom_media_paths.split(",") if item.strip()]
                    or None
                ),
                bottom_media_start_sec=args.bottom_start,
                bottom_fit_mode=args.bottom_fit_mode,
                subtitle_ass_path=args.subtitle,
                track_face=args.track_face,
                speaker_x_hint=args.speaker_x,
                generate_qa_sheet=args.generate_qa_sheet,
                qa_timeout_sec=args.qa_timeout,
                split_ratio=args.split_ratio,
                max_loop_repeats=args.max_loop_repeats,
                short_name=args.short_name,
                source_mode=args.source_mode,
                pip_corner=args.pip_corner,
                shared_cache_dir=(args.shared_cache_dir or None),
            )
        )
    if args.command == "locate-phrase":
        return _print(
            shorts_locate_phrase_impl(
                job_state_path=args.job_state,
                query=args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
                which=args.which,
            )
        )
    if args.command == "render":
        return _print(
            shorts_render_impl(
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
