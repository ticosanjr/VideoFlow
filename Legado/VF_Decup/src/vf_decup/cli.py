"""Thin command-line entrypoint for vf_decup."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

# Suppress third-party import-time warnings (FastMCP/authlib below)
# before they can reach stderr; main() re-applies the same setup.
configure_clean_cli()

from . import __version__  # noqa: E402
from .mcp_server import (  # noqa: E402
    ExportTarget,
    _analyze_impl,
    _apply_impl,
    _export_impl,
    _health_impl,
    _locate_phrase_impl,
    _plan_impl,
    _reuse_or_status_impl,
    _review_impl,
    _run_impl,
    _transcript_impl,
)


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _parse_json(value: str, label: str) -> Any:
    text = value
    if value.startswith("@"):
        path = Path(value[1:])
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError as exc:
            raise FileNotFoundError(
                f"file_not_found: {path}"
            ) from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} must be valid JSON: {exc}") from exc


def _parse_json_items(value: str, label: str) -> list[Any]:
    parsed = _parse_json(value, label)
    if isinstance(parsed, list):
        return parsed
    return [parsed]


def _parse_output_names(values: list[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    for value in values:
        target, separator, name = value.partition("=")
        if not separator or not target or not name:
            raise ValueError("--output-name must use TARGET=NAME")
        names[target] = name
    return names


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vf_decup")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    health = subparsers.add_parser("health")
    health.add_argument("--work-dir", default="")
    health.add_argument(
        "--probe-aligner",
        action=argparse.BooleanOptionalAction,
        default=True,
    )

    transcript = subparsers.add_parser("transcript")
    transcript.add_argument("work_dir")
    transcript.add_argument("--offset", type=int, default=0)
    transcript.add_argument("--limit", type=int, default=40)
    transcript.add_argument("--include-words", action="store_true")
    transcript.add_argument("--overlap", type=int, default=None)
    transcript.add_argument("--compact", action="store_true")

    analyze = subparsers.add_parser("analyze")
    analyze.add_argument("video_path")
    analyze.add_argument("work_dir")
    analyze.add_argument("--language", default="pt")
    analyze.add_argument("--model-size", default="large-v3")
    analyze.add_argument("--force", action="store_true")
    analyze.add_argument("--initial-prompt", default="")
    analyze.add_argument("--glossary", action="append", default=[])
    analyze.add_argument("--channel-profile", default="")
    analyze.add_argument("--topic", default="")
    analyze.add_argument(
        "--asr-backend",
        choices=["faster_whisper", "crisper_whisper"],
        default="faster_whisper",
    )
    analyze.add_argument("--min-silence-ms", type=int, default=220)
    analyze.add_argument("--silence-threshold-db", type=float, default=None)
    analyze.add_argument("--sample-only", action="store_true")

    plan = subparsers.add_parser("plan")
    plan.add_argument("work_dir")
    plan.add_argument(
        "--discard-range",
        action="append",
        default=[],
        help="JSON object with start_sec/end_sec or samples.",
    )
    plan.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default="tight",
    )
    plan.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    plan.add_argument("--cut-offset-ms", type=int, default=120)
    plan.add_argument("--no-handle-check", action="store_true")
    plan.add_argument("--word-gap-ms", type=int)
    plan.add_argument("--sentence-gap-ms", type=int)
    plan.add_argument("--min-cut-silence-ms", type=int)
    plan.add_argument("--edge-guard-ms", type=int)
    plan.add_argument("--max-pause-ms", type=int)
    plan.add_argument("--min-silence-ms", type=int)
    plan.add_argument("--pad-before-ms", type=int)
    plan.add_argument("--pad-after-ms", type=int)
    plan.add_argument("--no-auto-drop-hallucinations", action="store_true")
    plan.add_argument("--auto-drop-retakes", action="store_true")
    plan.add_argument("--discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--add-discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--remove-discard-word-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-keep-clip-id", action="append", type=int, default=[])
    plan.add_argument(
        "--update-mode",
        choices=["replace", "merge"],
        default="replace",
    )
    plan.add_argument("--add-discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--remove-discard-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-keep-clip-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-drop-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-drop-clip-id", action="append", type=int, default=[])
    plan.add_argument("--confirm-verify-clip-id", action="append", type=int, default=[])
    plan.add_argument("--add-confirm-verify-clip-id", action="append", type=int, default=[])
    plan.add_argument("--no-inspect-long-gaps", action="store_true")
    plan.add_argument("--verify-audio", action="store_true")
    plan.add_argument("--auto-apply-safe-actions", action="store_true")
    plan.add_argument("--force-verify", action="store_true")
    plan.add_argument("--full-verify", action="store_true")
    plan.add_argument("--dry-run", action="store_true")
    plan.add_argument(
        "--trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    plan.add_argument(
        "--add-trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    plan.add_argument(
        "--remove-trim-clip-id",
        action="append",
        type=int,
        default=[],
    )
    plan.add_argument(
        "--discard-ranges",
        action="append",
        default=[],
        help="DiscardRange JSON object/list or @caminho.json.",
    )
    plan.add_argument(
        "--require-full-read",
        action=argparse.BooleanOptionalAction,
        default=False,
    )

    review = subparsers.add_parser("review")
    review.add_argument("work_dir")
    review.add_argument("--include-clean-words", action="store_true")

    apply = subparsers.add_parser("apply")
    apply.add_argument("work_dir")
    apply.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default="tight",
    )
    apply.add_argument("--word-gap-ms", type=int)
    apply.add_argument("--sentence-gap-ms", type=int)
    apply.add_argument("--min-cut-silence-ms", type=int)
    apply.add_argument("--edge-guard-ms", type=int)
    apply.add_argument("--crossfade-ms", type=int)
    apply.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    apply.add_argument("--cut-offset-ms", type=int, default=120)
    apply.add_argument("--drop-word-id", action="append", type=int, default=[])
    apply.add_argument("--keep-word-id", action="append", type=int, default=[])
    apply.add_argument("--drop-clip-id", action="append", type=int, default=[])
    apply.add_argument("--keep-clip-id", action="append", type=int, default=[])
    apply.add_argument(
        "--confirm-drop-clip-id",
        action="append",
        type=int,
        default=[],
    )
    apply.add_argument(
        "--confirm-verify-clip-id",
        action="append",
        type=int,
        default=[],
    )
    apply.add_argument(
        "--trim-clips",
        action="append",
        default=[],
        help="ClipTrim JSON object/list or @caminho.json (PT-BR safe).",
    )
    apply.add_argument(
        "--discard-ranges",
        action="append",
        default=[],
        help="DiscardRange JSON object/list or @caminho.json.",
    )
    apply.add_argument(
        "--mode",
        choices=["merge", "replace"],
        default="merge",
    )
    apply.add_argument(
        "--auto-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    apply.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    apply.add_argument(
        "--full-verify",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    apply.add_argument("--dry-run", action="store_true")

    run = subparsers.add_parser("run")
    run.add_argument("video_path")
    run.add_argument("work_dir", nargs="?", default="")
    run.add_argument("--output-dir", default="")
    run.add_argument("--language", default="pt")
    run.add_argument("--model-size", default="large-v3")
    run.add_argument("--glossary", action="append", default=[])
    run.add_argument("--topic", default="")
    run.add_argument("--channel-profile", default="")
    run.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight"],
        default="tight",
    )
    run.add_argument("--word-gap-ms", type=int)
    run.add_argument("--sentence-gap-ms", type=int)
    run.add_argument("--min-cut-silence-ms", type=int)
    run.add_argument("--edge-guard-ms", type=int)
    run.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut"],
        default="hard",
    )
    run.add_argument(
        "--target",
        action="append",
        choices=["kdenlive", "preview", "final"],
        default=None,
    )
    run.add_argument(
        "--auto-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    run.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    run.add_argument(
        "--full-verify",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    run.add_argument("--force", action="store_true")

    export = subparsers.add_parser("export")
    export.add_argument("work_dir")
    export.add_argument("--output-dir", default="")
    export.add_argument(
        "--target",
        action="append",
        choices=[
            "kdenlive",
            "preview",
            "final",
        ],
        default=None,
    )
    export.add_argument("--dry-run", action="store_true")
    export.add_argument("--preview-height", type=int, default=480)
    export.add_argument("--preview-fps", type=int, default=30)
    export.add_argument("--preview-preset", default="p1")
    export.add_argument("--preview-cq", type=int, default=28)
    export.add_argument("--normalize-preview-audio", action="store_true")
    export.add_argument("--no-cleanup-temp", action="store_true")
    export.add_argument("--output-name", action="append", default=[])
    export.add_argument("--filename-prefix", default="")
    export.add_argument("--no-auto-suffix", action="store_true")
    export.add_argument("--cleanup-analysis-wav", action="store_true")
    export.add_argument("--channel-profile", default="")
    export.add_argument("--text-corrections", default="")
    export.add_argument("--intermediate", action="store_true")

    reuse = subparsers.add_parser("reuse-or-status")
    reuse.add_argument("video_path")
    reuse.add_argument("--output-dir", default="")
    reuse.add_argument("--channel-profile", default="")
    reuse.add_argument(
        "--aggressiveness",
        choices=["relaxed", "balanced", "tight", ""],
        default="",
    )
    reuse.add_argument(
        "--cut-mode",
        choices=["hard", "j_cut", "l_cut", ""],
        default="",
    )

    locate = subparsers.add_parser("locate-phrase")
    locate.add_argument("work_dir")
    locate.add_argument("query")
    locate.add_argument("--near-sec", type=float, default=None)
    locate.add_argument("--max-matches", type=int, default=5)
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "health":
            payload = _health_impl(
                args.work_dir,
                probe_aligner=args.probe_aligner,
            )
        elif args.command == "transcript":
            payload = _transcript_impl(
                args.work_dir,
                args.offset,
                args.limit,
                include_words=args.include_words,
                overlap=args.overlap,
                compact=args.compact,
            )
        elif args.command == "analyze":
            payload = _analyze_impl(
                args.video_path,
                args.work_dir,
                args.language,
                args.model_size,
                args.force,
                initial_prompt=args.initial_prompt,
                glossary=args.glossary,
                topic=args.topic,
                asr_backend=args.asr_backend,
                min_silence_ms=args.min_silence_ms,
                silence_threshold_db=args.silence_threshold_db,
                sample_only=args.sample_only,
                channel_profile=args.channel_profile,
            )
        elif args.command == "reuse-or-status":
            payload = _reuse_or_status_impl(
                args.video_path,
                args.output_dir,
                channel_profile=args.channel_profile,
                aggressiveness=args.aggressiveness,
                cut_mode=args.cut_mode,
            )
        elif args.command == "locate-phrase":
            payload = _locate_phrase_impl(
                args.work_dir,
                args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
            )
        elif args.command == "review":
            payload = _review_impl(
                args.work_dir,
                include_clean_words=args.include_clean_words,
            )
        elif args.command == "apply":
            payload = _apply_impl(
                args.work_dir,
                aggressiveness=args.aggressiveness,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                crossfade_ms=args.crossfade_ms,
                cut_mode=args.cut_mode,
                cut_offset_ms=args.cut_offset_ms,
                drop_word_ids=args.drop_word_id,
                keep_word_ids=args.keep_word_id,
                drop_clip_ids=args.drop_clip_id,
                keep_clip_ids=args.keep_clip_id,
                confirm_drop_clip_ids=args.confirm_drop_clip_id,
                confirm_verify_clip_ids=args.confirm_verify_clip_id,
                trim_clips=(
                    [
                        item
                        for value in args.trim_clips
                        for item in _parse_json_items(value, "--trim-clips")
                    ]
                    if args.trim_clips
                    else None
                ),
                discard_ranges=(
                    [
                        item
                        for value in args.discard_ranges
                        for item in _parse_json_items(
                            value,
                            "--discard-ranges",
                        )
                    ]
                    if args.discard_ranges
                    else None
                ),
                mode=args.mode,
                auto_clean=args.auto_clean,
                verify=args.verify,
                full_verify=args.full_verify,
                dry_run=args.dry_run,
            )
        elif args.command == "run":
            payload = _run_impl(
                args.video_path,
                args.work_dir,
                args.output_dir,
                language=args.language,
                model_size=args.model_size,
                glossary=args.glossary,
                topic=args.topic,
                channel_profile=args.channel_profile,
                aggressiveness=args.aggressiveness,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                cut_mode=args.cut_mode,
                targets=list(args.target) if args.target else None,
                auto_clean=args.auto_clean,
                verify=args.verify,
                full_verify=args.full_verify,
                force=args.force,
            )
        elif args.command == "plan":
            payload = _plan_impl(
                args.work_dir,
                args.aggressiveness,
                args.cut_mode,
                args.cut_offset_ms,
                not args.no_handle_check,
                args.max_pause_ms,
                args.min_silence_ms,
                args.pad_before_ms,
                args.pad_after_ms,
                not args.no_auto_drop_hallucinations,
                args.auto_drop_retakes,
                args.dry_run,
                discard_ranges=[
                    item
                    for value in [
                        *args.discard_range,
                        *args.discard_ranges,
                    ]
                    for item in _parse_json_items(value, "--discard-ranges")
                ],
                discard_clip_ids=args.discard_clip_id,
                discard_word_ids=args.discard_word_id,
                add_discard_word_ids=args.add_discard_word_id,
                remove_discard_word_ids=args.remove_discard_word_id,
                confirm_keep_clip_ids=args.confirm_keep_clip_id,
                update_mode=args.update_mode,
                add_discard_clip_ids=args.add_discard_clip_id,
                remove_discard_clip_ids=args.remove_discard_clip_id,
                add_confirm_keep_clip_ids=args.add_confirm_keep_clip_id,
                confirm_drop_clip_ids=args.confirm_drop_clip_id,
                add_confirm_drop_clip_ids=args.add_confirm_drop_clip_id,
                confirm_verify_clip_ids=args.confirm_verify_clip_id,
                add_confirm_verify_clip_ids=args.add_confirm_verify_clip_id,
                inspect_long_gaps=not args.no_inspect_long_gaps,
                require_full_read=args.require_full_read,
                trim_clips=(
                    [
                        item
                        for value in args.trim_clips
                        for item in _parse_json_items(value, "--trim-clips")
                    ]
                    if args.trim_clips
                    else None
                ),
                add_trim_clips=[
                    item
                    for value in args.add_trim_clips
                    for item in _parse_json_items(
                        value, "--add-trim-clips"
                    )
                ],
                remove_trim_clip_ids=args.remove_trim_clip_id,
                verify_audio=args.verify_audio,
                auto_apply_safe_actions=args.auto_apply_safe_actions,
                force_verify=args.force_verify,
                word_gap_ms=args.word_gap_ms,
                sentence_gap_ms=args.sentence_gap_ms,
                min_cut_silence_ms=args.min_cut_silence_ms,
                edge_guard_ms=args.edge_guard_ms,
                full_verify=args.full_verify,
            )
        else:
            targets: list[ExportTarget] | None = (
                list(args.target) if args.target else None
            )
            payload = _export_impl(
                args.work_dir,
                args.output_dir,
                targets,
                args.dry_run,
                preview_height=args.preview_height,
                preview_fps=args.preview_fps,
                preview_preset=args.preview_preset,
                preview_cq=args.preview_cq,
                normalize_preview_audio=args.normalize_preview_audio,
                cleanup_temp=not args.no_cleanup_temp,
                output_names=_parse_output_names(args.output_name),
                filename_prefix=args.filename_prefix,
                auto_suffix_if_locked=not args.no_auto_suffix,
                cleanup_analysis_wav=args.cleanup_analysis_wav,
                channel_profile=args.channel_profile,
                text_corrections=(
                    json.loads(args.text_corrections)
                    if args.text_corrections
                    else None
                ),
                intermediate=args.intermediate,
                require_verify=True,
            )
    except Exception as exc:
        if isinstance(exc, FileNotFoundError):
            error_code = (
                "source_missing"
                if args.command == "reuse-or-status"
                else "file_not_found"
            )
        else:
            error_code = "cli_error"
        print(
            _json(
                {
                    "ok": False,
                    "error_code": error_code,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        )
        return 1
    print(_json(payload))
    return 0 if payload.get("ok") is True else 1


if __name__ == "__main__":
    sys.exit(main())
