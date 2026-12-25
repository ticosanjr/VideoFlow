"""Command line interface for vf-captions."""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

configure_clean_cli()

from .mcp_server import (  # noqa: E402
    captions_generate_impl,
    captions_health_impl,
    captions_presets_impl,
    captions_render_impl,
    captions_suggest_smart_impl,
)
from .pipeline import replay_captions_project  # noqa: E402


def _parse_range(raw: str) -> dict[str, Any]:
    parts = raw.split(":")
    if len(parts) not in {2, 3}:
        raise ValueError(f"invalid range: {raw!r}; use START:END[:PRESET]")
    start_sec = float(parts[0])
    end_sec = float(parts[1])
    if (
        not math.isfinite(start_sec)
        or not math.isfinite(end_sec)
        or start_sec < 0.0
        or end_sec <= start_sec
    ):
        raise ValueError(
            f"invalid range: {raw!r}; use START:END[:PRESET] "
            "with finite 0 <= START < END"
        )
    payload: dict[str, Any] = {
        "start_sec": start_sec,
        "end_sec": end_sec,
    }
    if len(parts) == 3 and parts[2]:
        payload["preset"] = parts[2]
    return payload


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _nonfinite_flag(values: dict[str, float]) -> str | None:
    for flag, value in values.items():
        if not math.isfinite(float(value)):
            return flag
    return None


def _parse_text_corrections(raw: str) -> dict[str, str]:
    text = raw
    if raw.startswith("@"):
        text = Path(raw[1:]).read_text(encoding="utf-8-sig")
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("--text-corrections must be a JSON object")
    corrections: dict[str, str] = {}
    for key, value in payload.items():
        key_text = str(key)
        if not key_text.strip():
            raise ValueError("--text-corrections keys must be non-empty")
        corrections[key_text] = str(value)
    return corrections


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vf-captions")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health")

    presets_parser = subparsers.add_parser("presets")
    presets_parser.add_argument(
        "--orientation",
        choices=("all", "16:9", "9:16"),
        default="all",
    )
    presets_parser.add_argument(
        "--include-legacy",
        action="store_true",
    )

    suggest_parser = subparsers.add_parser("suggest-smart")
    suggest_parser.add_argument("--job-state", default="")
    suggest_parser.add_argument("--video", default="")
    suggest_parser.add_argument("--transcript", default="")
    suggest_parser.add_argument("--hook-window", type=float, default=30.0)
    suggest_parser.add_argument("--max-moments", type=int, default=0)
    suggest_parser.add_argument("--max-coverage", type=float, default=0.28)
    suggest_parser.add_argument("--style-rotation", default="")
    suggest_parser.add_argument("--min-gap", type=float, default=18.0)
    suggest_parser.add_argument(
        "--hook-preset",
        default="opus_punch",
    )
    suggest_parser.add_argument(
        "--body-preset",
        default="editorial_gold",
    )

    generate_parser = subparsers.add_parser("generate")
    generate_parser.add_argument("--output-dir", required=True)
    generate_parser.add_argument("--job-state", default="")
    generate_parser.add_argument("--video", default="")
    generate_parser.add_argument("--transcript", default="")
    generate_parser.add_argument("--preset", default="auto")
    generate_parser.add_argument(
        "--range",
        action="append",
        default=[],
        dest="ranges",
        help="START:END[:PRESET]",
    )
    generate_parser.add_argument(
        "--mode",
        choices=("", "full", "first_30s", "smart", "ranges"),
        default="",
        dest="caption_mode",
    )
    generate_parser.add_argument(
        "--first-seconds",
        type=float,
        default=30.0,
    )
    generate_parser.add_argument(
        "--min-gap-sec",
        type=float,
        default=18.0,
        dest="min_gap_sec",
    )
    generate_parser.add_argument(
        "--smart-max-moments",
        type=int,
        default=0,
    )
    generate_parser.add_argument(
        "--smart-hook-preset",
        default="",
    )
    generate_parser.add_argument(
        "--tail-linger",
        type=float,
        default=0.22,
    )
    generate_parser.add_argument(
        "--min-last-word",
        type=float,
        default=0.22,
    )
    generate_parser.add_argument(
        "--offset-ms",
        type=int,
        default=0,
        dest="timing_offset_ms",
    )
    generate_parser.add_argument(
        "--align-words",
        choices=("off", "auto", "ctc"),
        default="off",
    )
    generate_parser.add_argument(
        "--highlight-mode",
        choices=("active_word", "karaoke_fill"),
        default="active_word",
    )
    generate_parser.add_argument("--max-words-per-line", type=int, default=0)
    generate_parser.add_argument("--max-lines", type=int, default=0)
    generate_parser.add_argument(
        "--uppercase",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    generate_parser.add_argument("--language", default="pt")
    generate_parser.add_argument("--glossary", default="")
    generate_parser.add_argument(
        "--allow-fallback-asr",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    generate_parser.add_argument("--project-name", default="")
    generate_parser.add_argument("--style-rotation", default="")
    generate_parser.add_argument("--exclude-terms", default="")
    generate_parser.add_argument("--theme", default="")
    generate_parser.add_argument("--theme-path", default="")
    generate_parser.add_argument("--channel-profile", default="")
    generate_parser.add_argument(
        "--allow-over-broll",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    generate_parser.add_argument(
        "--text-corrections",
        default="",
        help='JSON object {"team minis": "Gemini"} or @caminho.json',
    )
    generate_parser.add_argument(
        "--caption-size",
        choices=("", "pequena", "media", "grande"),
        default="",
        help="vazio: media em 16:9 / grande em 9:16",
    )
    generate_parser.add_argument(
        "--caption-position",
        choices=("", "bottom", "lower_third", "center"),
        default="",
        help="vazio: bottom em 16:9 / lower_third em 9:16",
    )
    generate_parser.add_argument("--size-rotation", default="")

    replay_parser = subparsers.add_parser("replay")
    replay_parser.add_argument("job_state")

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
    return parser


def _cmd_health(_args: argparse.Namespace) -> int:
    return _print(captions_health_impl(""))


def _cmd_presets(args: argparse.Namespace) -> int:
    return _print(
        captions_presets_impl(
            args.orientation,
            args.include_legacy,
        )
    )


def _cmd_suggest_smart(args: argparse.Namespace) -> int:
    invalid_flag = _nonfinite_flag(
        {
            "--hook-window": args.hook_window,
            "--max-coverage": args.max_coverage,
            "--min-gap": args.min_gap,
        }
    )
    if invalid_flag is not None:
        return _print(
            {
                "ok": False,
                "error_code": "validation_error",
                "message": f"{invalid_flag} must be finite",
                "fix_hint": "Use um valor numérico finito (sem NaN/Infinity).",
            }
        )
    return _print(
        captions_suggest_smart_impl(
            job_state_path=args.job_state,
            video_path=args.video,
            transcript_path=args.transcript,
            hook_window_sec=args.hook_window,
            max_moments=args.max_moments,
            max_coverage_ratio=args.max_coverage,
            min_gap_sec=args.min_gap,
            hook_preset=args.hook_preset,
            body_preset=args.body_preset,
            style_rotation=[
                item.strip()
                for item in args.style_rotation.split(",")
                if item.strip()
            ]
            or None,
        )
    )


def _cmd_generate(args: argparse.Namespace) -> int:
    invalid_flag = _nonfinite_flag(
        {
            "--first-seconds": args.first_seconds,
            "--min-gap-sec": args.min_gap_sec,
            "--tail-linger": args.tail_linger,
            "--min-last-word": args.min_last_word,
        }
    )
    if invalid_flag is not None:
        return _print(
            {
                "ok": False,
                "error_code": "validation_error",
                "message": f"{invalid_flag} must be finite",
                "fix_hint": "Use um valor numérico finito (sem NaN/Infinity).",
            }
        )
    try:
        ranges = [_parse_range(raw) for raw in args.ranges]
    except ValueError as exc:
        return _print(
            {
                "ok": False,
                "error_code": "validation_error",
                "message": str(exc),
                "fix_hint": "Use START:END[:PRESET].",
            }
        )
    glossary = [
        item.strip() for item in args.glossary.split(",") if item.strip()
    ]
    try:
        text_corrections = (
            _parse_text_corrections(args.text_corrections)
            if args.text_corrections
            else None
        )
    except (OSError, ValueError) as exc:
        return _print(
            {
                "ok": False,
                "error_code": "validation_error",
                "message": str(exc),
                "fix_hint": 'Use --text-corrections \'{"de": "para"}\'.',
            }
        )
    return _print(
        captions_generate_impl(
            output_dir=args.output_dir,
            job_state_path=args.job_state,
            video_path=args.video,
            transcript_path=args.transcript,
            preset=args.preset,
            ranges=ranges,
            caption_mode=args.caption_mode,
            first_seconds=args.first_seconds,
            smart_max_moments=args.smart_max_moments,
            min_gap_sec=args.min_gap_sec,
            smart_hook_preset=args.smart_hook_preset,
            highlight_mode=args.highlight_mode,
            max_words_per_line=args.max_words_per_line,
            max_lines=args.max_lines,
            uppercase=args.uppercase,
            tail_linger_sec=args.tail_linger,
            min_last_word_sec=args.min_last_word,
            timing_offset_ms=args.timing_offset_ms,
            align_words=args.align_words,
            language=args.language,
            glossary=glossary,
            allow_fallback_asr=args.allow_fallback_asr,
            project_name=args.project_name,
            text_corrections=text_corrections,
            exclude_terms=(
                [
                    term.strip()
                    for term in args.exclude_terms.split(",")
                    if term.strip()
                ]
                if args.exclude_terms
                else None
            ),
            theme=args.theme,
            theme_path=args.theme_path,
            channel_profile=args.channel_profile,
            allow_over_broll=args.allow_over_broll,
            caption_size=args.caption_size,
            caption_position=args.caption_position,
            size_rotation=[
                item.strip()
                for item in args.size_rotation.split(",")
                if item.strip()
            ],
            style_rotation=[
                item.strip()
                for item in args.style_rotation.split(",")
                if item.strip()
            ]
            or None,
        )
    )


def _cmd_replay(args: argparse.Namespace) -> int:
    try:
        replayed = replay_captions_project(Path(args.job_state))
    except (OSError, ValueError) as exc:
        error_code = (
            str(exc)
            if isinstance(exc, ValueError) and str(exc).strip()
            else "captions_replay_spec_missing"
        )
        return _print(
            {
                "ok": False,
                "error_code": error_code,
                "message": str(exc),
                "fix_hint": (
                    "Confira o caminho do job_state.json e gere as "
                    "legendas uma vez para gravar o replay_spec em "
                    "manifests/captions.json."
                ),
            }
        )
    return _print({"ok": True, **replayed.model_dump(mode="json")})


def _cmd_render(args: argparse.Namespace) -> int:
    return _print(
        captions_render_impl(
            kdenlive_path=args.kdenlive_path,
            output_mp4_path=args.output_mp4,
            mode=args.mode,
            use_nvenc=not args.cpu,
            auto_suffix_if_locked=not args.no_auto_suffix,
        )
    )


_COMMAND_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "health": _cmd_health,
    "presets": _cmd_presets,
    "suggest-smart": _cmd_suggest_smart,
    "generate": _cmd_generate,
    "replay": _cmd_replay,
    "render": _cmd_render,
}


def main(argv: list[str] | None = None) -> int:
    try:
        args = _build_parser().parse_args(argv)
        handler = _COMMAND_HANDLERS.get(args.command)
        if handler is None:
            return 2
        return handler(args)
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
