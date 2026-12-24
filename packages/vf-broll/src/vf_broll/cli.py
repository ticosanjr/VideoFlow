"""Command line interface for vf-broll."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli, load_workspace_env

configure_clean_cli()

from .mcp_server import (  # noqa: E402
    broll_apply_impl,
    broll_apply_review_impl,
    broll_cleanup_unused_impl,
    broll_health_impl,
    broll_locate_phrase_impl,
    broll_render_impl,
    broll_search_batch_impl,
    broll_search_impl,
    broll_suggest_slots_impl,
)


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


def _read_items(raw: str) -> list[dict[str, Any]]:
    path = Path(raw).expanduser()
    if path.is_file():
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    else:
        payload = json.loads(raw)
    if not isinstance(payload, list):
        raise ValueError("items must be a JSON list")
    return payload


def main(argv: list[str] | None = None) -> int:
    load_workspace_env()
    parser = argparse.ArgumentParser(prog="vf-broll")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health")

    slots_parser = subparsers.add_parser("suggest-slots")
    slots_parser.add_argument("--job-state", default="")
    slots_parser.add_argument("--video", default="")
    slots_parser.add_argument("--transcript", default="")
    slots_parser.add_argument("--max-slots", type=int, default=0)
    slots_parser.add_argument("--min-gap", type=float, default=10.0)
    slots_parser.add_argument("--slot-duration", type=float, default=4.0)
    slots_parser.add_argument("--density", type=float, default=45.0)
    slots_parser.add_argument(
        "--pair",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="pair_video_and_image",
    )
    slots_parser.add_argument("--pre-roll", type=float, default=0.15, dest="pre_roll_sec")
    slots_parser.add_argument(
        "--variable-pacing",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="variable_pacing",
    )
    slots_parser.add_argument(
        "--min-slot-duration",
        type=float,
        default=None,
        dest="min_slot_duration_sec",
    )
    slots_parser.add_argument(
        "--max-slot-duration",
        type=float,
        default=None,
        dest="max_slot_duration_sec",
    )
    slots_parser.add_argument(
        "--avoid-screen-recording",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="avoid_screen_recording",
    )
    slots_parser.add_argument("--coverage-mode", default="")
    slots_parser.add_argument("--slots-per-45s", type=int, default=0)

    search_parser = subparsers.add_parser("search")
    search_parser.add_argument("--query", required=True)
    search_parser.add_argument("--output-dir", required=True)
    search_parser.add_argument(
        "--kind",
        choices=("any", "video", "image"),
        default="any",
    )
    search_parser.add_argument(
        "--orientation",
        choices=("landscape", "portrait", "any"),
        default="landscape",
    )
    search_parser.add_argument("--limit", type=int, default=5)
    search_parser.add_argument("--local-media-dir", default="")
    search_parser.add_argument("--providers", default="")
    search_parser.add_argument("--allow-ai-generated", action="store_true")
    search_parser.add_argument("--no-cache", action="store_true")
    search_parser.add_argument("--shared-cache-dir", default="")
    search_parser.add_argument(
        "--source-mode",
        choices=(
            "vault_first",
            "vault_only",
            "online_only",
            "auto",
            "approved_only",
        ),
        default="vault_first",
    )
    search_parser.add_argument("--approved-dir", default="")
    search_parser.add_argument("--job-state", default="")
    search_parser.add_argument("--context-text", default="")
    search_parser.add_argument("--exclude-candidate-id", action="append", default=[])
    search_parser.add_argument(
        "--allow-external-fallback",
        dest="allow_external_fallback",
        action="store_true",
        default=None,
    )
    search_parser.add_argument(
        "--no-external-fallback",
        dest="allow_external_fallback",
        action="store_false",
    )
    search_parser.add_argument("--min-score", type=float, default=0.22)
    search_parser.add_argument("--required-tag", action="append", default=[])
    search_parser.add_argument("--prefer-tag", action="append", default=[])
    search_parser.add_argument("--asset-id", action="append", type=int, default=[])
    search_parser.add_argument("--recent-used-id", action="append", type=int, default=[])
    search_parser.add_argument("--cooldown-window", type=int, default=3)
    search_parser.add_argument("--vault-data-dir", default="")
    search_parser.add_argument("--use-vault-broll", action="store_true")

    batch_parser = subparsers.add_parser("search-batch")
    batch_parser.add_argument("--queries-file", required=True)
    batch_parser.add_argument("--output-dir", required=True)
    batch_parser.add_argument(
        "--kind",
        choices=("any", "video", "image"),
        default="any",
    )
    batch_parser.add_argument(
        "--orientation",
        choices=("landscape", "portrait", "any"),
        default="landscape",
    )
    batch_parser.add_argument("--limit", type=int, default=2)
    batch_parser.add_argument("--local-media-dir", default="")
    batch_parser.add_argument("--providers", default="")
    batch_parser.add_argument("--allow-ai-generated", action="store_true")
    batch_parser.add_argument("--no-cache", action="store_true")
    batch_parser.add_argument("--shared-cache-dir", default="")
    batch_parser.add_argument(
        "--source-mode",
        choices=(
            "vault_first",
            "vault_only",
            "online_only",
            "auto",
            "approved_only",
        ),
        default="vault_first",
    )
    batch_parser.add_argument("--approved-dir", default="")
    batch_parser.add_argument("--job-state", default="")
    batch_parser.add_argument("--context-text", default="")
    batch_parser.add_argument("--exclude-candidate-id", action="append", default=[])
    batch_parser.add_argument(
        "--allow-external-fallback",
        dest="allow_external_fallback",
        action="store_true",
        default=None,
    )
    batch_parser.add_argument(
        "--no-external-fallback",
        dest="allow_external_fallback",
        action="store_false",
    )
    batch_parser.add_argument("--min-score", type=float, default=0.22)
    batch_parser.add_argument("--required-tag", action="append", default=[])
    batch_parser.add_argument("--prefer-tag", action="append", default=[])
    batch_parser.add_argument("--asset-id", action="append", type=int, default=[])
    batch_parser.add_argument("--recent-used-id", action="append", type=int, default=[])
    batch_parser.add_argument("--cooldown-window", type=int, default=3)
    batch_parser.add_argument("--vault-data-dir", default="")
    batch_parser.add_argument("--use-vault-broll", action="store_true")

    apply_parser = subparsers.add_parser("apply")
    apply_parser.add_argument("--output-dir", required=True)
    apply_parser.add_argument(
        "--items",
        required=True,
        help="JSON file or literal list of placements",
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
    apply_parser.add_argument("--overrides", default="")
    apply_parser.add_argument("--background-image", default="")
    apply_parser.add_argument(
        "--default-fit-mode",
        choices=("auto", "cover", "blur_bg", "custom_bg"),
        default="auto",
    )
    apply_parser.add_argument(
        "--avoid-screen-recording",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="avoid_screen_recording",
    )
    apply_parser.add_argument(
        "--full-cover",
        action="store_true",
        dest="full_cover",
    )
    apply_parser.add_argument(
        "--ingest-external-to-vault",
        action="store_true",
        dest="ingest_external_to_vault",
        help="envia best-effort B-roll externo aprovado ao inbox do Vault",
    )
    apply_parser.add_argument(
        "--defer-compile",
        action="store_true",
        dest="defer_compile",
        help="prepara mídia e grava manifests/broll.json sem compilar .kdenlive",
    )
    apply_parser.add_argument("--shared-cache-dir", default="")
    apply_parser.add_argument(
        "--forbid-any-source-reuse",
        action="store_true",
        dest="forbid_any_source_reuse",
    )

    locate_parser = subparsers.add_parser("locate-phrase")
    locate_parser.add_argument("job_state")
    locate_parser.add_argument("query")
    locate_parser.add_argument("--near-sec", type=float, default=None)
    locate_parser.add_argument("--max-matches", type=int, default=5)

    review_parser = subparsers.add_parser("apply-review")
    review_parser.add_argument("--job-state", required=True)
    review_parser.add_argument("--overrides", required=True)
    review_parser.add_argument("--output-dir", required=True)
    review_parser.add_argument(
        "--no-compile",
        action="store_true",
        dest="no_compile",
    )
    review_parser.add_argument(
        "--no-refresh-downstream",
        action="store_true",
        dest="no_refresh_downstream",
    )

    cleanup_parser = subparsers.add_parser("cleanup-unused")
    cleanup_parser.add_argument("--output-dir", required=True)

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
    if args.command == "apply-review":
        return _print(
            broll_apply_review_impl(
                job_state_path=args.job_state,
                overrides_path=args.overrides,
                output_dir=args.output_dir,
                compile_kdenlive=not args.no_compile,
                refresh_downstream=not args.no_refresh_downstream,
            )
        )
    if args.command == "cleanup-unused":
        return _print(broll_cleanup_unused_impl(output_dir=args.output_dir))
    if args.command == "health":
        return _print(broll_health_impl(""))
    if args.command == "suggest-slots":
        return _print(
            broll_suggest_slots_impl(
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                max_slots=args.max_slots,
                min_gap_sec=args.min_gap,
                slot_duration_sec=args.slot_duration,
                density_sec=args.density,
                pair_video_and_image=args.pair_video_and_image,
                pre_roll_sec=args.pre_roll_sec,
                variable_pacing=args.variable_pacing,
                min_slot_duration_sec=args.min_slot_duration_sec,
                max_slot_duration_sec=args.max_slot_duration_sec,
                avoid_screen_recording=args.avoid_screen_recording,
                coverage_mode=args.coverage_mode,
                slots_per_45s=args.slots_per_45s,
            )
        )
    if args.command == "search":
        providers = [item.strip() for item in args.providers.split(",") if item.strip()]
        return _print(
            broll_search_impl(
                query=args.query,
                output_dir=args.output_dir,
                kind=args.kind,
                orientation=args.orientation,
                limit=args.limit,
                local_media_dir=args.local_media_dir,
                providers=providers or None,
                allow_ai_generated=args.allow_ai_generated,
                use_cache=not args.no_cache,
                shared_cache_dir=args.shared_cache_dir,
                source_mode=args.source_mode,
                approved_dir=args.approved_dir,
                job_state_path=args.job_state,
                context_text=args.context_text,
                exclude_candidate_ids=args.exclude_candidate_id or None,
                allow_external_fallback=args.allow_external_fallback,
                min_score=args.min_score,
                required_tags=args.required_tag or None,
                prefer_tags=args.prefer_tag or None,
                asset_ids=args.asset_id or None,
                recent_used_ids=args.recent_used_id or None,
                cooldown_window=args.cooldown_window,
                vault_data_dir=args.vault_data_dir or None,
                use_vault_broll=args.use_vault_broll,
            )
        )
    if args.command == "locate-phrase":
        return _print(
            broll_locate_phrase_impl(
                job_state_path=args.job_state,
                query=args.query,
                near_sec=args.near_sec,
                max_matches=args.max_matches,
            )
        )
    if args.command == "search-batch":
        providers = [item.strip() for item in args.providers.split(",") if item.strip()]
        try:
            queries = json.loads(
                Path(args.queries_file).expanduser().read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": f"invalid queries file: {exc}",
                }
            )
        if not isinstance(queries, list):
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": "queries file must be a JSON list",
                }
            )
        return _print(
            broll_search_batch_impl(
                queries=queries,
                output_dir=args.output_dir,
                kind=args.kind,
                orientation=args.orientation,
                limit=args.limit,
                local_media_dir=args.local_media_dir,
                providers=providers or None,
                allow_ai_generated=args.allow_ai_generated,
                use_cache=not args.no_cache,
                shared_cache_dir=args.shared_cache_dir,
                source_mode=args.source_mode,
                approved_dir=args.approved_dir,
                job_state_path=args.job_state,
                context_text=args.context_text,
                exclude_candidate_ids=args.exclude_candidate_id or None,
                allow_external_fallback=args.allow_external_fallback,
                min_score=args.min_score,
                required_tags=args.required_tag or None,
                prefer_tags=args.prefer_tag or None,
                asset_ids=args.asset_id or None,
                recent_used_ids=args.recent_used_id or None,
                cooldown_window=args.cooldown_window,
                vault_data_dir=args.vault_data_dir or None,
                use_vault_broll=args.use_vault_broll,
            )
        )
    if args.command == "apply":
        try:
            items = _read_items(args.items)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use um arquivo JSON com uma lista.",
                }
            )
        if bool(getattr(args, "ingest_external_to_vault", False)) or bool(
            getattr(args, "defer_compile", False)
        ):
            from .pipeline import apply_broll_project

            try:
                result = apply_broll_project(
                    output_dir=Path(args.output_dir),
                    placements=items,
                    job_state_path=(
                        Path(args.job_state) if args.job_state else None
                    ),
                    video_path=Path(args.video) if args.video else None,
                    transcript_path=(
                        Path(args.transcript) if args.transcript else None
                    ),
                    generate_review_html=args.generate_review_html,
                    project_name=args.project_name,
                    overrides_path=(
                        Path(args.overrides) if args.overrides else None
                    ),
                    background_image_path=args.background_image,
                    default_fit_mode=args.default_fit_mode,
                    avoid_screen_recording=args.avoid_screen_recording,
                    full_cover=args.full_cover,
                    ingest_external_to_vault=bool(
                        getattr(args, "ingest_external_to_vault", False)
                    ),
                    defer_compile=bool(
                        getattr(args, "defer_compile", False)
                    ),
                    shared_cache_dir=(
                        args.shared_cache_dir or None
                    ),
                    forbid_any_source_reuse=bool(
                        getattr(args, "forbid_any_source_reuse", False)
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - structured CLI failure
                code = str(
                    getattr(exc, "code", "") or type(exc).__name__
                )
                return _print(
                    {
                        "ok": False,
                        "error_code": code,
                        "message": str(exc),
                    }
                )
            return _print({"ok": True, **result.model_dump()})
        return _print(
            broll_apply_impl(
                output_dir=args.output_dir,
                items=items,
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                generate_review_html=args.generate_review_html,
                project_name=args.project_name,
                overrides_path=args.overrides,
                background_image_path=args.background_image,
                default_fit_mode=args.default_fit_mode,
                avoid_screen_recording=args.avoid_screen_recording,
                full_cover=args.full_cover,
                shared_cache_dir=args.shared_cache_dir,
                forbid_any_source_reuse=bool(
                    getattr(args, "forbid_any_source_reuse", False)
                ),
            )
        )
    if args.command == "render":
        return _print(
            broll_render_impl(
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
