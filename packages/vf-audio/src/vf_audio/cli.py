"""Command line interface for vf-audio."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli, load_workspace_env

configure_clean_cli()

from .mcp_server import (  # noqa: E402
    audio_apply_impl,
    audio_cleanup_unused_impl,
    audio_health_impl,
    audio_render_impl,
    audio_search_batch_impl,
    audio_search_impl,
    audio_suggest_cues_impl,
)
from .pipeline import replay_audio_project  # noqa: E402


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _read_items(raw: str) -> list[dict[str, Any]]:
    if not raw:
        return []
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
    parser = argparse.ArgumentParser(prog="vf-audio")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health")

    cues_parser = subparsers.add_parser("suggest-cues")
    cues_parser.add_argument("--job-state", default="")
    cues_parser.add_argument("--video", default="")
    cues_parser.add_argument("--transcript", default="")
    cues_parser.add_argument("--max-sfx", type=int, default=10)
    cues_parser.add_argument("--min-gap", type=float, default=6.0)
    cues_parser.add_argument(
        "--basic",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="basic_only",
    )

    search_parser = subparsers.add_parser("search")
    search_parser.add_argument("--query", required=True)
    search_parser.add_argument("--output-dir", required=True)
    search_parser.add_argument(
        "--kind",
        choices=("music", "sfx"),
        default="music",
    )
    search_parser.add_argument("--limit", type=int, default=5)
    search_parser.add_argument(
        "--min-duration",
        type=float,
        default=None,
        dest="min_duration_sec",
        help="default: 60 s música / 0 s SFX",
    )
    search_parser.add_argument(
        "--max-duration",
        type=float,
        default=None,
        dest="max_duration_sec",
        help="teto de duração-fonte de SFX (default 3.5 s)",
    )
    search_parser.add_argument("--shared-cache-dir", default="")
    search_parser.add_argument(
        "--source-mode",
        choices=(
            "vault_only",
            "vault_first",
            "online_only",
            "auto",
            "approved_only",
        ),
        default="vault_only",
    )
    search_parser.add_argument("--approved-dir", default="")
    search_parser.add_argument(
        "--allow-external-fallback",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    search_parser.add_argument("--min-score", type=float, default=0.22)
    search_parser.add_argument("--required-tag", action="append", default=[])
    search_parser.add_argument("--prefer-tag", action="append", default=[])
    search_parser.add_argument("--asset-id", action="append", type=int, default=[])
    search_parser.add_argument("--exclude-id", action="append", type=int, default=[])
    search_parser.add_argument("--recent-used-id", action="append", type=int, default=[])
    search_parser.add_argument("--cooldown-window", type=int, default=3)
    search_parser.add_argument("--vault-data-dir", default="")
    search_parser.add_argument("--local-audio-dir", default="")
    search_parser.add_argument(
        "--prefer-local",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    search_parser.add_argument(
        "--allow-attribution",
        action="store_true",
    )
    search_parser.add_argument("--providers", default="")
    search_parser.add_argument(
        "--allow-vocals",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    search_parser.add_argument("--no-cache", action="store_true")

    batch_parser = subparsers.add_parser("search-batch")
    batch_parser.add_argument("--queries-file", default="")
    batch_parser.add_argument("--queries", default="")
    batch_parser.add_argument("--output-dir", required=True)
    batch_parser.add_argument(
        "--kind",
        choices=("music", "sfx"),
        default="music",
    )
    batch_parser.add_argument("--limit", type=int, default=2)
    batch_parser.add_argument("--local-audio-dir", default="")
    batch_parser.add_argument(
        "--prefer-local",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    batch_parser.add_argument(
        "--allow-attribution",
        action="store_true",
    )
    batch_parser.add_argument("--providers", default="")
    batch_parser.add_argument(
        "--allow-vocals",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    batch_parser.add_argument("--no-cache", action="store_true")
    batch_parser.add_argument(
        "--min-duration",
        type=float,
        default=None,
        dest="min_duration_sec",
    )
    batch_parser.add_argument(
        "--max-duration",
        type=float,
        default=None,
        dest="max_duration_sec",
    )
    batch_parser.add_argument("--shared-cache-dir", default="")
    batch_parser.add_argument(
        "--source-mode",
        choices=(
            "vault_only",
            "vault_first",
            "online_only",
            "auto",
            "approved_only",
        ),
        default="vault_only",
    )
    batch_parser.add_argument("--approved-dir", default="")
    batch_parser.add_argument(
        "--allow-external-fallback",
        action=argparse.BooleanOptionalAction,
        default=False,
    )
    batch_parser.add_argument("--min-score", type=float, default=0.22)
    batch_parser.add_argument("--required-tag", action="append", default=[])
    batch_parser.add_argument("--prefer-tag", action="append", default=[])
    batch_parser.add_argument("--asset-id", action="append", type=int, default=[])
    batch_parser.add_argument("--exclude-id", action="append", type=int, default=[])
    batch_parser.add_argument("--recent-used-id", action="append", type=int, default=[])
    batch_parser.add_argument("--cooldown-window", type=int, default=3)
    batch_parser.add_argument("--vault-data-dir", default="")
    batch_parser.add_argument("--job-state", default="")
    batch_parser.add_argument("--max-workers", type=int, default=4)

    apply_parser = subparsers.add_parser("apply")
    apply_parser.add_argument("--output-dir", required=True)
    apply_parser.add_argument(
        "--music",
        default="",
        help="JSON file or literal list of music placements",
    )
    apply_parser.add_argument(
        "--sfx",
        default="",
        help="JSON file or literal list of SFX placements",
    )
    apply_parser.add_argument("--job-state", default="")
    apply_parser.add_argument("--video", default="")
    apply_parser.add_argument("--transcript", default="")
    apply_parser.add_argument(
        "--normalize-dialogue",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    apply_parser.add_argument(
        "--target-lufs",
        type=float,
        default=-16.0,
    )
    apply_parser.add_argument(
        "--dialogue-mode",
        choices=("auto", "track_gain", "normalized_wav"),
        default="auto",
    )
    apply_parser.add_argument(
        "--gain-override",
        type=float,
        default=None,
    )
    apply_parser.add_argument(
        "--review",
        action=argparse.BooleanOptionalAction,
        default=True,
        dest="generate_review_html",
    )
    apply_parser.add_argument("--project-name", default="")
    apply_parser.add_argument("--vault-data-dir", default="")
    apply_parser.add_argument("--shared-cache-dir", default="")
    apply_parser.add_argument("--music-tracks", default="")
    apply_parser.add_argument("--crossfade", type=float, default=2.0, dest="crossfade_sec")
    apply_parser.add_argument(
        "--voice-polish",
        choices=("off", "clean", "broadcast"),
        default=None,
        dest="voice_polish",
    )
    apply_parser.add_argument(
        "--ducking-mode",
        choices=("standard", "tight_adaptive"),
        default=None,
        dest="ducking_mode",
    )

    replay_parser = subparsers.add_parser("replay")
    replay_parser.add_argument("job_state")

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
    if args.command == "health":
        return _print(audio_health_impl(""))
    if args.command == "suggest-cues":
        return _print(
            audio_suggest_cues_impl(
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                max_sfx=args.max_sfx,
                min_sfx_gap_sec=args.min_gap,
                basic_only=args.basic_only,
            )
        )
    if args.command == "search":
        providers = [item.strip() for item in args.providers.split(",") if item.strip()]
        return _print(
            audio_search_impl(
                query=args.query,
                output_dir=args.output_dir,
                kind=args.kind,
                limit=args.limit,
                local_audio_dir=args.local_audio_dir,
                prefer_local=args.prefer_local,
                allow_attribution=args.allow_attribution,
                providers=providers or None,
                allow_vocals=args.allow_vocals,
                use_cache=not args.no_cache,
                min_duration_sec=args.min_duration_sec,
                max_duration_sec=args.max_duration_sec,
                shared_cache_dir=args.shared_cache_dir,
                source_mode=args.source_mode,
                approved_dir=args.approved_dir,
                allow_external_fallback=args.allow_external_fallback,
                min_score=args.min_score,
                required_tags=args.required_tag or None,
                prefer_tags=args.prefer_tag or None,
                asset_ids=args.asset_id or None,
                exclude_ids=args.exclude_id or None,
                recent_used_ids=args.recent_used_id or None,
                cooldown_window=args.cooldown_window,
                vault_data_dir=args.vault_data_dir,
            )
        )
    if args.command == "search-batch":
        raw_queries = args.queries
        if args.queries_file:
            queries_path = Path(args.queries_file).expanduser()
            if not queries_path.is_file():
                return _print(
                    {
                        "ok": False,
                        "error_code": "validation_error",
                        "message": "queries_file_not_found",
                        "fix_hint": "Informe um JSON com a lista de queries.",
                    }
                )
            raw_queries = queries_path.read_text(encoding="utf-8-sig")
        try:
            parsed_queries = json.loads(raw_queries) if raw_queries else []
            if isinstance(parsed_queries, dict) and isinstance(parsed_queries.get("queries"), list):
                queries = parsed_queries["queries"]
            else:
                queries = parsed_queries
            if not isinstance(queries, list):
                raise ValueError("queries must be a JSON list")
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use um arquivo JSON com uma lista de queries.",
                }
            )
        providers = [item.strip() for item in args.providers.split(",") if item.strip()]
        return _print(
            audio_search_batch_impl(
                queries=queries,
                output_dir=args.output_dir,
                kind=args.kind,
                limit=args.limit,
                local_audio_dir=args.local_audio_dir,
                prefer_local=args.prefer_local,
                allow_attribution=args.allow_attribution,
                providers=providers or None,
                allow_vocals=args.allow_vocals,
                use_cache=not args.no_cache,
                min_duration_sec=args.min_duration_sec,
                max_duration_sec=args.max_duration_sec,
                shared_cache_dir=args.shared_cache_dir,
                source_mode=args.source_mode,
                approved_dir=args.approved_dir,
                job_state_path=args.job_state,
                max_workers=args.max_workers,
                allow_external_fallback=args.allow_external_fallback,
                min_score=args.min_score,
                required_tags=args.required_tag or None,
                prefer_tags=args.prefer_tag or None,
                asset_ids=args.asset_id or None,
                exclude_ids=args.exclude_id or None,
                recent_used_ids=args.recent_used_id or None,
                cooldown_window=args.cooldown_window,
                vault_data_dir=args.vault_data_dir,
            )
        )
    if args.command == "apply":
        try:
            music = _read_items(args.music)
            music_tracks = _read_items(args.music_tracks) if args.music_tracks else None
            sfx = _read_items(args.sfx)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": "validation_error",
                    "message": str(exc),
                    "fix_hint": "Use um arquivo JSON com uma lista.",
                }
            )
        return _print(
            audio_apply_impl(
                output_dir=args.output_dir,
                job_state_path=args.job_state,
                video_path=args.video,
                transcript_path=args.transcript,
                music=music,
                music_tracks=music_tracks,
                crossfade_sec=args.crossfade_sec,
                sfx=sfx,
                voice_polish=args.voice_polish,
                ducking_mode=args.ducking_mode,
                normalize_dialogue=args.normalize_dialogue,
                dialogue_target_lufs=args.target_lufs,
                dialogue_mode=args.dialogue_mode,
                dialogue_gain_db_override=args.gain_override,
                generate_review_html=args.generate_review_html,
                project_name=args.project_name,
                vault_data_dir=args.vault_data_dir,
                shared_cache_dir=args.shared_cache_dir,
            )
        )
    if args.command == "replay":
        try:
            replayed = replay_audio_project(Path(args.job_state))
        except ValueError as exc:
            return _print(
                {
                    "ok": False,
                    "error_code": str(exc),
                    "fix_hint": (
                        "Rode audio_apply uma vez para gravar o "
                        "replay_spec em manifests/audio.json."
                    ),
                }
            )
        return _print({"ok": True, **replayed.model_dump(mode="json")})
    if args.command == "cleanup-unused":
        return _print(audio_cleanup_unused_impl(output_dir=args.output_dir))
    if args.command == "render":
        return _print(
            audio_render_impl(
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
