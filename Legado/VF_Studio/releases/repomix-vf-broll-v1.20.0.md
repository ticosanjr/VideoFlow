This file is a merged representation of a subset of the codebase, containing specifically included files and files not matching ignore patterns, combined into a single document by Repomix.

# File Summary

## Purpose
This file contains a packed representation of a subset of the repository's contents that is considered the most important context.
It is designed to be easily consumable by AI systems for analysis, code review,
or other automated processes.

## File Format
The content is organized as follows:
1. This summary section
2. Repository information
3. Directory structure
4. Repository files (if enabled)
5. Multiple file entries, each consisting of:
  a. A header with the file path (## File: path/to/file)
  b. The full contents of the file in a code block

## Usage Guidelines
- This file should be treated as read-only. Any changes should be made to the
  original repository files, not this packed version.
- When processing this file, use the file path to distinguish
  between different files in the repository.
- Be aware that this file may contain sensitive information. Handle it with
  the same level of security as you would the original repository.
- Pay special attention to the Repository Description. These contain important context and guidelines specific to this project.

## Notes
- Some files may have been excluded based on .gitignore rules and Repomix's configuration
- Binary files are not included in this packed representation. Please refer to the Repository Structure section for a complete list of file paths, including binary files
- Only files matching these patterns are included: vf-broll/src/**/*.py, vf-broll/tests/**/*.py, vf-broll/pyproject.toml, vf-broll/README.md, vf-broll/AGENTS.md, vf-broll/*.bat
- Files matching these patterns are excluded: releases/**, TesteRapido/**, .venv/**, **/__pycache__/**
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded

# User Provided Header
# vf-studio — repomix vf-broll v1.20.0 (pacote completo: src + tests + docs)

# Directory Structure
````
vf-broll/
  src/
    vf_broll/
      __init__.py
      cli.py
      mcp_server.py
      models.py
      motion.py
      pipeline.py
      providers.py
      setup_local.py
      slot_selector.py
  tests/
    conftest.py
    test_broll_phase1_providers_and_motion.py
    test_broll_phase2_kdenlive_e2e.py
    test_broll_phase3_mcp_cli_setup.py
  AGENTS.md
  instalar_vf_broll.bat
  preparar_pasta_vf_broll.bat
  pyproject.toml
  README.md
````

# Files

## File: vf-broll/src/vf_broll/__init__.py
````python
"""Free B-roll search and Ken Burns Kdenlive projects."""

__version__ = "1.20.0"
````

## File: vf-broll/src/vf_broll/cli.py
````python
"""Command line interface for vf-broll."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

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
    slots_parser.add_argument(
        "--pre-roll", type=float, default=0.15, dest="pre_roll_sec"
    )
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
    slots_parser.add_argument(
        "--slots-per-45s", type=int, default=0
    )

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
    search_parser.add_argument(
        "--allow-ai-generated", action="store_true"
    )
    search_parser.add_argument("--no-cache", action="store_true")
    search_parser.add_argument("--shared-cache-dir", default="")
    search_parser.add_argument(
        "--source-mode",
        choices=("auto", "approved_only", "online_only"),
        default="auto",
    )
    search_parser.add_argument("--approved-dir", default="")
    search_parser.add_argument("--job-state", default="")
    search_parser.add_argument("--context-text", default="")
    search_parser.add_argument("--exclude-candidate-id", action="append", default=[])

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
    batch_parser.add_argument(
        "--allow-ai-generated", action="store_true"
    )
    batch_parser.add_argument("--no-cache", action="store_true")
    batch_parser.add_argument("--shared-cache-dir", default="")
    batch_parser.add_argument(
        "--source-mode",
        choices=("auto", "approved_only", "online_only"),
        default="auto",
    )
    batch_parser.add_argument("--approved-dir", default="")
    batch_parser.add_argument("--job-state", default="")
    batch_parser.add_argument("--context-text", default="")
    batch_parser.add_argument("--exclude-candidate-id", action="append", default=[])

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
        return _print(
            broll_cleanup_unused_impl(output_dir=args.output_dir)
        )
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
        providers = [
            item.strip()
            for item in args.providers.split(",")
            if item.strip()
        ]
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
        providers = [
            item.strip()
            for item in args.providers.split(",")
            if item.strip()
        ]
        try:
            queries = json.loads(
                Path(args.queries_file)
                .expanduser()
                .read_text(encoding="utf-8-sig")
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
````

## File: vf-broll/src/vf_broll/mcp_server.py
````python
"""FastMCP server for free B-roll search and Kdenlive projects."""

from __future__ import annotations

import argparse
import inspect
import json
from collections.abc import Callable
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from vf_core import __version__ as vf_core_version
from vf_core.approved_media import (
    list_approved_media,
    resolve_approved_dir,
)
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
)
from vf_core.env import configure_clean_cli
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from vf_core.mcp_common import load_job_transcript, resolve_job_profile
from vf_core.melt import find_melt
from vf_core.nvenc import probe_nvenc
from vf_core.scene_map import load_scene_map
from vf_core.transcript import locate_phrase, resolve_transcript

from . import __version__
from .pipeline import (
    apply_broll_project,
    apply_broll_review_overrides,
    cleanup_unused_broll_pool,
    render_broll_kdenlive,
)
from .providers import (
    providers_status,
    search_broll,
    search_broll_batch,
)
from .slot_selector import suggest_broll_slots

mcp = FastMCP("vf-broll", version=__version__)

_FIX_HINTS = {
    "missing_broll_input": (
        "Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."
    ),
    "empty_broll_placements": (
        "Envie ao menos um placement em items."
    ),
    "broll_asset_missing": (
        "Confira local_path: o arquivo precisa existir antes do apply."
    ),
    "broll_video_too_short": (
        "Use um vídeo B-roll com pelo menos 0,2 s."
    ),
    "broll_duplicate_source_detected": (
        "Reutilize a mesma mídia só com allow_duplicates ou remova "
        "o placement duplicado; com reject_duplicates=True o apply falha."
    ),
    "broll_manifest_missing": (
        "Rode broll_apply antes de limpar o pool: falta "
        "manifests/broll.json no output_dir."
    ),
    "missing_broll_query": "Informe uma query curta para a busca.",
    "broll_anchor_phrase_not_found": (
        "A anchor_phrase não foi encontrada no transcript; "
        "use broll_locate_phrase ou informe start_sec/end_sec."
    ),
    "invalid_orientation": "Use landscape, portrait ou any.",
    "invalid_kind": "Use any, video ou image.",
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/"
        "transcript_path."
    ),
    "invalid_transcript_schema": (
        "Regere o edited_transcript.json ou confira schema_version."
    ),
    "melt_not_found": (
        "Instale Kdenlive ou defina VF_MELT_PATH para render opt-in."
    ),
    "output_file_locked": (
        "Feche o arquivo no player/editor e tente novamente."
    ),
    "validation_error": "Revise os parâmetros da tool e os caminhos.",
    "media_error": "Confira FFmpeg/ffprobe, mídia e caminhos informados.",
}


def _error_code(exc: Exception) -> str:
    if isinstance(exc, CoreMediaError):
        if exc.code in {"melt_not_found", "output_file_locked"}:
            return exc.code
        return "media_error"
    if isinstance(exc, FileNotFoundError):
        if "transcript_not_found" in str(exc):
            return "transcript_not_found"
        if "broll_asset_missing" in str(exc):
            return "broll_asset_missing"
        if "broll_manifest_missing" in str(exc):
            return "broll_manifest_missing"
        return "media_error"
    if isinstance(exc, PermissionError):
        return "output_file_locked"
    message = str(exc)
    for code in (
        "missing_broll_input",
        "empty_broll_placements",
        "broll_asset_missing",
        "broll_video_too_short",
        "broll_duplicate_source_detected",
        "broll_manifest_missing",
        "missing_broll_query",
        "broll_anchor_phrase_not_found",
        "invalid_orientation",
        "invalid_kind",
        "transcript_not_found",
        "invalid_transcript_schema",
        "melt_not_found",
        "output_file_locked",
        "validation_error",
        "media_error",
    ):
        if code in message:
            return code
    if isinstance(exc, (ValueError, TypeError)):
        return "validation_error"
    return "media_error"


def _tool_error(fn: Callable[..., Any], exc: Exception) -> dict[str, Any]:
    code = _error_code(exc)
    return {
        "ok": False,
        "error_code": code,
        "message": f"{type(exc).__name__}: {exc}",
        "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["media_error"]),
    }


def tool_guard(fn: Callable[..., Any]) -> Callable[..., Any]:
    signature = inspect.signature(fn)

    @wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            return _tool_error(fn, exc)

    guarded.__signature__ = signature  # type: ignore[attr-defined]
    return guarded


def _approved_media_health() -> dict[str, Any]:
    directory = resolve_approved_dir("broll")
    return {
        "dir": str(directory),
        "video_count": len(
            list_approved_media("broll", media_filter="video")
        ),
        "image_count": len(
            list_approved_media("broll", media_filter="image")
        ),
    }


def _health_payload() -> dict[str, Any]:
    ffmpeg: str | None = None
    ffprobe: str | None = None
    nvenc_payload: dict[str, object] | None = None
    try:
        ffmpeg = find_ffmpeg()
    except CoreMediaError:
        pass
    try:
        ffprobe = find_ffprobe()
    except CoreMediaError:
        pass
    try:
        nvenc_payload = asdict(probe_nvenc())
    except CoreMediaError:
        pass
    melt = find_melt()
    provider_status = providers_status()
    video_keyed = [
        name
        for name in ("pexels", "pixabay", "coverr")
        if provider_status[name]["configured"]
    ]
    image_keyed = [
        name
        for name in ("pexels", "pixabay", "unsplash")
        if provider_status[name]["configured"]
    ]
    video_degraded = not video_keyed
    capability_summary = {
        "video_keyed_providers": video_keyed,
        "image_keyed_providers": image_keyed,
        "video_degraded_keyless": video_degraded,
        "hint": (
            "Nenhuma chave de vídeo (PEXELS/PIXABAY/COVERR): a busca de "
            "vídeo usa os provedores keyless (wikimedia/archive) e a "
            "qualidade pode degradar até configurar uma chave."
            if video_degraded
            else "Provedores de vídeo com chave configurados."
        ),
    }
    return {
        "ok": bool(ffmpeg and ffprobe),
        "version": __version__,
        "vf_core_version": vf_core_version,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "melt_path": str(melt) if melt is not None else None,
        "melt_ok": melt is not None,
        "nvenc": nvenc_payload,
        "providers": provider_status,
        "capability_summary": capability_summary,
        "approved_media": _approved_media_health(),
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


def _load_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> EditedTranscript:
    if not job_state_path and not video_path:
        raise ValueError("missing_broll_input")
    if job_state_path:
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = job_path.parent / path
        if not path.is_file():
            raise FileNotFoundError("transcript_not_found")
        try:
            return read_json_model(path, EditedTranscript)
        except ValueError as exc:
            raise ValueError("invalid_transcript_schema") from exc
    video = Path(video_path).expanduser().resolve()
    transcript, _ = resolve_transcript(
        video,
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        work_dir=video.parent,
    )
    return transcript


@tool_guard
def broll_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return _health_payload()


@mcp.tool
def broll_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return broll_health_impl(work_dir)


@tool_guard
def broll_suggest_slots_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_slots: int = 0,
    min_gap_sec: float = 10.0,
    slot_duration_sec: float = 4.0,
    density_sec: float = 45.0,
    pair_video_and_image: bool = True,
    pre_roll_sec: float = 0.5,
    variable_pacing: bool = True,
    min_slot_duration_sec: float | None = None,
    max_slot_duration_sec: float | None = None,
    avoid_screen_recording: bool = True,
    coverage_mode: str = "",
    slots_per_45s: int = 0,
) -> dict[str, Any]:
    """Suggest B-roll slots from the edited transcript."""
    transcript = _load_transcript(
        job_state_path,
        video_path,
        transcript_path,
    )
    profile = resolve_job_profile(job_state_path or None)
    effective_min = (
        min_slot_duration_sec
        if min_slot_duration_sec is not None
        else profile.broll_min_duration_sec
    )
    effective_max = (
        max_slot_duration_sec
        if max_slot_duration_sec is not None
        else profile.broll_max_duration_sec
    )
    scene_map = None
    occupancy = None
    job: JobState | None = None
    if job_state_path:
        try:
            job = read_json_model(
                Path(job_state_path).expanduser(), JobState
            )
        except Exception:  # noqa: BLE001 - transcript load already raised
            job = None
    if job is not None:
        scene_map = load_scene_map(job)
        try:
            from vf_core.timeline_occupancy import (
                load_timeline_occupancy,
            )

            occupancy = load_timeline_occupancy(
                Path(job_state_path).expanduser()
            )
        except Exception:  # noqa: BLE001 - occupancy is best-effort
            occupancy = None
    _slot_warnings: list[str] = []
    slots = suggest_broll_slots(
        transcript,
        max_slots=max_slots,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        density_sec=density_sec,
        pair_video_and_image=pair_video_and_image,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=effective_min,
        max_slot_duration_sec=effective_max,
        scene_map=scene_map,
        avoid_screen_recording=avoid_screen_recording,
        occupancy=occupancy,
        coverage_mode=coverage_mode or profile.broll_coverage_mode,
        slots_per_45s=(
            int(slots_per_45s)
            if slots_per_45s > 0
            else int(profile.broll_slots_per_45s)
        ),
        warnings_out=_slot_warnings,
    )
    warnings: list[str] = list(_slot_warnings)
    if (
        scene_map is not None
        and scene_map.segments
        and all(seg.is_screen_recording for seg in scene_map.segments)
        and not slots
    ):
        warnings.append("broll_all_segments_screen_recording")
    return {
        "ok": True,
        "warnings": warnings,
        "slots": [
            slot.model_dump(mode="json") for slot in slots
        ],
        "slot_count": len(slots),
        "video_count": sum(
            1 for slot in slots if slot.recommended_kind == "video"
        ),
        "image_count": sum(
            1 for slot in slots if slot.recommended_kind == "image"
        ),
        "total_suggested_sec": sum(
            slot.end_sec - slot.start_sec for slot in slots
        ),
    }


@mcp.tool
def broll_suggest_slots(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_slots: int = 0,
    min_gap_sec: float = 10.0,
    slot_duration_sec: float = 4.0,
    density_sec: float = 45.0,
    pair_video_and_image: bool = True,
    pre_roll_sec: float = 0.5,
    variable_pacing: bool = True,
    min_slot_duration_sec: float | None = None,
    max_slot_duration_sec: float | None = None,
    avoid_screen_recording: bool = True,
    coverage_mode: str = "",
    slots_per_45s: int = 0,
) -> dict[str, Any]:
    """Suggest B-roll slots from the edited transcript."""
    return broll_suggest_slots_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_slots=max_slots,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        density_sec=density_sec,
        pair_video_and_image=pair_video_and_image,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
        avoid_screen_recording=avoid_screen_recording,
        coverage_mode=coverage_mode,
        slots_per_45s=slots_per_45s,
    )


@tool_guard
def broll_locate_phrase_impl(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    transcript = load_job_transcript(job_state_path)
    if transcript is None:
        raise FileNotFoundError("transcript_not_found")
    matches = locate_phrase(
        transcript,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
    )
    return {
        "ok": True,
        "matches": [m.model_dump(mode="json") for m in matches],
        "count": len(matches),
    }


@mcp.tool
def broll_locate_phrase(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    return broll_locate_phrase_impl(
        job_state_path=job_state_path,
        query=query,
        near_sec=near_sec,
        max_matches=max_matches,
    )


@tool_guard
def broll_search_impl(
    query: str,
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 5,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Search free providers in cascade and download valid media."""
    effective_approved = approved_dir
    if not effective_approved and job_state_path:
        effective_approved = resolve_job_profile(
            job_state_path
        ).local_broll_dir
    candidates, warnings = search_broll(
        query,
        Path(output_dir),
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir or None,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=effective_approved or None,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
    )
    return {
        "ok": True,
        "query": query,
        "kind": kind,
        "orientation": orientation,
        "candidates": [
            candidate.model_dump(mode="json")
            for candidate in candidates
        ],
        "count": len(candidates),
        "warnings": warnings,
    }


@mcp.tool
def broll_search(
    query: str,
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 5,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Search free providers in cascade and download valid media."""
    return broll_search_impl(
        query=query,
        output_dir=output_dir,
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
    )


@tool_guard
def broll_search_batch_impl(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 2,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Search several queries in batch sharing one HTTP client.

    ``queries`` aceita strings ou dicts
    ``{"query": str, "kind": "any"|"video"|"image",
    "limit": int, "orientation": str}``; circuit-breaker 429 por
    provedor e warnings do lote deduplicados (máx. 25).
    """
    effective_approved = approved_dir
    if not effective_approved and job_state_path:
        effective_approved = resolve_job_profile(
            job_state_path
        ).local_broll_dir
    results_by_query, warnings = search_broll_batch(
        queries,
        Path(output_dir),
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir or None,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=effective_approved or None,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
    )
    _warnings_log = Path(output_dir) / "cache" / "broll_warnings.json"
    return {
        "ok": True,
        "results": [
            {
                "query": entry["query"],
                "kind": entry.get("kind", kind),
                "candidates": [
                    {
                        **candidate.model_dump(mode="json"),
                        "low_relevance": (
                            candidate.relevance_score < 0.18
                        ),
                    }
                    for candidate in entry["items"]
                ],
                "count": len(entry["items"]),
                "warnings": entry["warnings"],
            }
            for entry in results_by_query
        ],
        "query_count": len(results_by_query),
        "candidates_html_path": next(
            (
                str(candidate)
                for candidate in (
                    Path(output_dir)
                    / "_dados"
                    / "revisao"
                    / "broll_candidates.html",
                    Path(output_dir) / "broll_candidates.html",
                )
                if candidate.is_file()
            ),
            None,
        ),
        "warnings": warnings,
        "warnings_log_path": (
            str(_warnings_log)
            if "warnings_truncated_count" in warnings
            and _warnings_log.is_file()
            else None
        ),
    }


@mcp.tool
def broll_search_batch(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["any", "video", "image"] = "any",
    orientation: Literal[
        "landscape",
        "portrait",
        "any",
    ] = "landscape",
    limit: int = 2,
    local_media_dir: str = "",
    providers: list[str] | None = None,
    allow_ai_generated: bool = False,
    use_cache: bool = True,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
    context_text: str = "",
    exclude_candidate_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Search several queries in batch sharing one HTTP client."""
    return broll_search_batch_impl(
        queries=queries,
        output_dir=output_dir,
        kind=kind,
        orientation=orientation,
        limit=limit,
        local_media_dir=local_media_dir,
        providers=providers,
        allow_ai_generated=allow_ai_generated,
        use_cache=use_cache,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
        context_text=context_text,
        exclude_candidate_ids=exclude_candidate_ids,
    )


@tool_guard
def broll_apply_impl(
    output_dir: str,
    items: list[dict[str, Any]],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    overrides_path: str = "",
    background_image_path: str = "",
    default_fit_mode: str = "auto",
    avoid_screen_recording: bool = True,
    full_cover: bool = False,
    reject_duplicates: bool = False,
) -> dict[str, Any]:
    """Apply approved B-roll placements to a cumulative Kdenlive project."""
    result = apply_broll_project(
        output_dir=Path(output_dir),
        placements=items,
        job_state_path=(
            Path(job_state_path) if job_state_path else None
        ),
        video_path=(
            Path(video_path) if video_path else None
        ),
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        generate_review_html=generate_review_html,
        project_name=project_name,
        overrides_path=Path(overrides_path) if overrides_path else None,
        background_image_path=background_image_path,
        default_fit_mode=default_fit_mode,
        avoid_screen_recording=avoid_screen_recording,
        full_cover=full_cover,
        reject_duplicates=reject_duplicates,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def broll_apply(
    output_dir: str,
    items: list[dict[str, Any]],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    overrides_path: str = "",
    background_image_path: str = "",
    default_fit_mode: str = "auto",
    avoid_screen_recording: bool = True,
    full_cover: bool = False,
    reject_duplicates: bool = False,
) -> dict[str, Any]:
    """Apply approved B-roll placements to a cumulative Kdenlive project."""
    return broll_apply_impl(
        output_dir=output_dir,
        items=items,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        generate_review_html=generate_review_html,
        project_name=project_name,
        overrides_path=overrides_path,
        background_image_path=background_image_path,
        default_fit_mode=default_fit_mode,
        avoid_screen_recording=avoid_screen_recording,
        full_cover=full_cover,
        reject_duplicates=reject_duplicates,
    )


@tool_guard
def broll_apply_review_impl(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    compile_kdenlive: bool = True,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply review overrides, recompile, validate and dashboard."""
    return apply_broll_review_overrides(
        job_state_path,
        overrides_path,
        output_dir,
        compile_kdenlive=compile_kdenlive,
        refresh_downstream=refresh_downstream,
    )


@mcp.tool
def broll_apply_review(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    compile_kdenlive: bool = True,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply review overrides, recompile, validate and dashboard."""
    return broll_apply_review_impl(
        job_state_path=job_state_path,
        overrides_path=overrides_path,
        output_dir=output_dir,
        compile_kdenlive=compile_kdenlive,
        refresh_downstream=refresh_downstream,
    )


@tool_guard
def broll_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a B-roll .kdenlive to MP4 explicitly via melt."""
    result = render_broll_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def broll_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a B-roll .kdenlive to MP4 explicitly via melt."""
    return broll_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


@tool_guard
def broll_cleanup_unused_impl(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``broll_pool/``."""
    return cleanup_unused_broll_pool(Path(output_dir))


@mcp.tool
def broll_cleanup_unused(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``broll_pool/``."""
    return broll_cleanup_unused_impl(output_dir)


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-broll-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="print the health JSON and exit",
    )
    args = parser.parse_args(argv)
    if args.check:
        payload = run_self_check()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-broll/src/vf_broll/models.py
````python
"""Pydantic contracts for vf-broll."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

FitMode = Literal["auto", "cover", "blur_bg", "custom_bg"]
KenBurnsMotion = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "tilt_down",
    "diagonal_kb",
    "slide_in_right",
    "slide_in_bottom",
    "static",
]
BrollKind = Literal["video", "image"]
BrollProvider = Literal[
    "approved",
    "pexels",
    "pixabay",
    "unsplash",
    "coverr",
    "openverse",
    "wikimedia",
    "archive",
    "nasa",
    "local",
]


class BrollCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str = Field(min_length=1)
    kind: BrollKind
    provider: BrollProvider
    title: str = ""
    creator: str = ""
    license: str = "unknown"
    license_version: str = ""
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)
    attribution_required: bool = False
    download_location: str = ""
    source_url: str = ""
    download_url: str = ""
    local_path: str = ""
    width: int = Field(default=0, ge=0)
    height: int = Field(default=0, ge=0)
    duration_sec: float = Field(default=0.0, ge=0.0)
    query: str = ""


class BrollSlotSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    spoken_context: str = ""
    suggested_queries: list[str] = Field(
        default_factory=list,
        min_length=1,
        max_length=3,
    )
    recommended_kind: BrollKind = "video"
    suggested_motion: KenBurnsMotion = "zoom_in"
    score: float = 0.0
    signals: list[str] = Field(default_factory=list)
    anchor_word: str = ""
    anchor_word_sec: float = 0.0
    anchor_lead_sec: float = Field(default=0.5, ge=0.0, le=1.0)
    covered_text: str = ""
    transition: Literal["auto", "fade", "cut"] = "auto"

    @model_validator(mode="after")
    def _check_bounds(self) -> BrollSlotSuggestion:
        if self.end_sec <= self.start_sec:
            raise ValueError("slot_invalid_bounds")
        return self


class BrollPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(
        default="", pattern=r"^[a-zA-Z0-9_-]{0,64}$"
    )
    candidate_id: str = ""
    local_path: str = ""
    kind: BrollKind = "video"
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    source_in_sec: float = Field(default=0.0, ge=0.0)
    motion: KenBurnsMotion = "zoom_in"
    zoom_factor: float = Field(default=1.06, ge=1.0, le=1.18)
    fade_in_sec: float = Field(default=0.20, ge=0.0, le=1.0)
    fade_out_sec: float = Field(default=0.20, ge=0.0, le=1.0)
    transition: Literal["auto", "fade", "cut"] = "auto"
    z_hint: int = Field(default=10, ge=1, le=35)
    approved: bool = True
    spoken_context: str = ""
    title: str = ""
    provider: str = "local"
    creator: str = ""
    license: str = "unknown"
    license_version: str = ""
    source_url: str = ""
    fit_mode: FitMode = "auto"
    background_image_path: str = ""
    anchor_word: str = ""
    anchor_word_sec: float | None = None
    anchor_lead_sec: float = Field(default=0.5, ge=0.0, le=1.0)
    covered_text: str = ""
    query: str = ""
    anchor_phrase: str = ""
    duration_sec: float | None = Field(default=None, gt=0.0)
    alternatives: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_bounds(self) -> BrollPlacement:
        if self.anchor_phrase:
            # Bounds are resolved at apply time via locate_phrase;
            # explicit bounds, when given, must still be valid.
            if self.end_sec and self.end_sec <= self.start_sec:
                raise ValueError("placement_invalid_bounds")
        elif self.end_sec <= self.start_sec:
            raise ValueError("placement_invalid_bounds")
        if not self.local_path and not self.candidate_id:
            raise ValueError("missing_broll_local_path")
        return self


class BrollApplyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_dir: str = ""
    kdenlive_path: str = ""
    manifest_path: str = ""
    review_html_path: str = ""
    job_state_path: str = ""
    placement_count: int = Field(default=0, ge=0)
    approved_count: int = Field(default=0, ge=0)
    warnings: list[str] = Field(default_factory=list)
    duplicate_sources: list[str] = Field(default_factory=list)
    applied_video_paths: list[str] = Field(default_factory=list)
````

## File: vf-broll/src/vf_broll/motion.py
````python
"""Deterministic Ken Burns keyframes for the MLT qtblend filter."""

from __future__ import annotations

from typing import Any

from .models import KenBurnsMotion


def build_ken_burns_keyframes(
    motion: KenBurnsMotion,
    *,
    canvas_width: int,
    canvas_height: int,
    duration_frames: int,
    zoom_factor: float = 1.06,
    fps: int = 30,
) -> list[dict[str, Any]]:
    """Return qtblend ``rect`` keyframes covering the whole canvas."""
    if canvas_width <= 0 or canvas_height <= 0:
        raise ValueError("invalid_canvas")
    if duration_frames <= 0:
        raise ValueError("invalid_duration_frames")
    if zoom_factor < 1.0:
        raise ValueError("invalid_zoom_factor")

    scaled_width = int(round(canvas_width * zoom_factor))
    scaled_height = int(round(canvas_height * zoom_factor))
    dx = scaled_width - canvas_width
    dy = scaled_height - canvas_height
    end_offset = max(1, duration_frames - 1)
    center_x = -dx // 2
    center_y = -dy // 2

    def keyframe(
        frame_offset: int,
        x: int,
        y: int,
        width: int,
        height: int,
        opacity: float = 1.0,
    ) -> dict[str, Any]:
        return {
            "frame_offset": frame_offset,
            "x": int(x),
            "y": int(y),
            "width": int(width),
            "height": int(height),
            "opacity": float(opacity),
            "rotation": 0.0,
        }

    if motion == "static":
        return [
            keyframe(
                0,
                0,
                0,
                canvas_width,
                canvas_height,
            )
        ]
    if motion == "zoom_in":
        return [
            keyframe(
                0,
                0,
                0,
                canvas_width,
                canvas_height,
            ),
            keyframe(
                end_offset,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "zoom_out":
        return [
            keyframe(
                0,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
            keyframe(
                end_offset,
                0,
                0,
                canvas_width,
                canvas_height,
            ),
        ]
    if motion == "pan_left":
        return [
            keyframe(
                0,
                0,
                center_y,
                scaled_width,
                scaled_height,
            ),
            keyframe(
                end_offset,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "pan_right":
        return [
            keyframe(
                0,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
            keyframe(
                end_offset,
                0,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion in {"tilt_up", "tilt_down"}:
        tilt_scale = max(float(zoom_factor), 1.12)
        tilt_w = int(round(canvas_width * tilt_scale))
        tilt_h = int(round(canvas_height * tilt_scale))
        tilt_dx = tilt_w - canvas_width
        tilt_dy = tilt_h - canvas_height
        tilt_x = -tilt_dx // 2
        if motion == "tilt_up":
            return [
                keyframe(0, tilt_x, 0, tilt_w, tilt_h),
                keyframe(end_offset, tilt_x, -tilt_dy, tilt_w, tilt_h),
            ]
        return [
            keyframe(0, tilt_x, -tilt_dy, tilt_w, tilt_h),
            keyframe(end_offset, tilt_x, 0, tilt_w, tilt_h),
        ]
    if motion == "diagonal_kb":
        start_scale = 1.04
        end_scale = min(float(zoom_factor) + 0.04, 1.18)
        start_w = int(round(canvas_width * start_scale))
        start_h = int(round(canvas_height * start_scale))
        end_w = int(round(canvas_width * end_scale))
        end_h = int(round(canvas_height * end_scale))
        return [
            keyframe(0, 0, 0, start_w, start_h),
            keyframe(
                end_offset,
                -(end_w - canvas_width),
                -(end_h - canvas_height),
                end_w,
                end_h,
            ),
        ]
    if motion in {"slide_in_right", "slide_in_bottom"}:
        safe_fps = max(1, int(fps))
        frame_enter = min(
            max(1, int(round(0.30 * safe_fps))), end_offset
        )
        if motion == "slide_in_right":
            start = keyframe(
                0,
                canvas_width,
                0,
                canvas_width,
                canvas_height,
                opacity=0.0,
            )
        else:
            start = keyframe(
                0,
                0,
                canvas_height,
                canvas_width,
                canvas_height,
                opacity=0.0,
            )
        entered = keyframe(
            frame_enter,
            0,
            0,
            canvas_width,
            canvas_height,
            opacity=1.0,
        )
        frames = [start, entered]
        if frame_enter < end_offset:
            frames.append(
                keyframe(
                    end_offset,
                    0,
                    0,
                    canvas_width,
                    canvas_height,
                    opacity=1.0,
                )
            )
        return frames
    raise ValueError("unknown_ken_burns_motion")
````

## File: vf-broll/src/vf_broll/pipeline.py
````python
"""Kdenlive-first B-roll pipeline with opt-in melt rendering."""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError
from vf_core.contracts import (
    AssetEntry,
    EditedTranscript,
    JobState,
    ReviewItem,
    StageManifest,
    read_json_model,
    validate_source_url,
    write_json_atomic,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    compile_envelope_kdenlive,
    upsert_stage_manifest,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import KdenliveProfile
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.progress import TaskProgress
from vf_core.review import build_review_html
from vf_core.scene_map import SceneMap, load_scene_map
from vf_core.transcript import locate_phrase, resolve_transcript
from vf_core.validator import validate_final_project
from vf_core.workspace import (
    build_project_dashboard_html,
    catalog_search_dirs,
    collect_referenced_media_paths,
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    refresh_downstream_stages,
    resolve_or_copy_job_state,
    resolve_target_kdenlive_path,
)

from .models import BrollApplyResult, BrollCandidate, BrollPlacement
from .motion import build_ken_burns_keyframes
from .slot_selector import (
    DEFAULT_ANCHOR_LEAD_SEC,
    MAX_ANCHOR_LEAD_SEC,
    _pick_anchor_word,
)


def _clean_source_url(value: str) -> str:
    try:
        return validate_source_url(value)
    except ValueError:
        return ""


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _frame_at(
    seconds: float,
    fps_num: int,
    fps_den: int,
) -> int:
    return max(
        0,
        int(round(seconds * fps_num / fps_den)),
    )


def _load_base_timeline(
    job: JobState,
    job_path: Path,
) -> BaseTimeline:
    if job.base_timeline_path:
        return read_json_model(
            _resolve_path(job_path.parent, job.base_timeline_path),
            BaseTimeline,
        )
    source = _resolve_path(
        job_path.parent,
        job.base_video or job.source_video,
    )
    return base_timeline_from_video(source)


def _prepare_job_copy(
    job_path: Path,
    output_dir: Path,
) -> Path:
    return resolve_or_copy_job_state(job_path, output_dir)


def _standalone_job(
    output_dir: Path,
    video_path: Path,
    transcript_path: Path | None,
) -> tuple[JobState, Path, EditedTranscript]:
    base = base_timeline_from_video(video_path)
    base_path = output_dir / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript, resolved = resolve_transcript(
        video_path,
        transcript_path=transcript_path,
        work_dir=output_dir / "work",
    )
    job = JobState(
        job_id=output_dir.name or "broll",
        project_dir=str(output_dir),
        source_video=str(video_path.expanduser().resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(resolved),
        completed_stages=[],
        manifests={},
    )
    job_path = output_dir / "job_state.json"
    write_json_atomic(job_path, job)
    return job, job_path, transcript


def _unique_id(raw: str, used: set[str]) -> str:
    candidate = raw
    index = 2
    while candidate in used:
        candidate = f"{raw}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _even_dimension(value: float) -> int:
    rounded = int(round(value))
    return max(2, rounded - (rounded % 2))


def _prepare_cover_image(
    source: Path,
    dest: Path,
    profile: KdenliveProfile,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    target_size = (
        _even_dimension(profile.width * 1.20),
        _even_dimension(profile.height * 1.20),
    )
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.png"
    )
    try:
        with Image.open(source) as image:
            image.load()
            fitted = ImageOps.fit(
                ImageOps.exif_transpose(image).convert("RGB"),
                target_size,
                method=Image.LANCZOS,
            )
            fitted.save(temporary, format="PNG")
        temporary.replace(dest)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid_image_asset") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _image_size(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as image:
            image.load()
            return image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid_image_asset") from exc


def _video_frames(
    total_frames: int,
    duration_sec: float,
    fps_num: int,
    fps_den: int,
) -> int:
    if total_frames > 0:
        return total_frames
    if fps_num <= 0 or fps_den <= 0:
        return 1
    return max(
        1,
        int(round(duration_sec * fps_num / fps_den)),
    )


def _save_png_atomic(image: Image.Image, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.png"
    )
    try:
        image.save(temporary, format="PNG")
        temporary.replace(dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _prepare_blur_bg_image(
    source: Path,
    dest: Path,
    profile: KdenliveProfile,
) -> Path:
    target_size = (
        _even_dimension(profile.width * 1.20),
        _even_dimension(profile.height * 1.20),
    )
    with Image.open(source) as image:
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        background = ImageOps.fit(rgb, target_size, method=Image.LANCZOS)
        background = background.filter(ImageFilter.GaussianBlur(24))
        background = ImageEnhance.Brightness(background).enhance(0.65)
        foreground = ImageOps.contain(rgb, target_size, method=Image.LANCZOS)
        canvas = background.convert("RGBA")
        offset = (
            (target_size[0] - foreground.width) // 2,
            (target_size[1] - foreground.height) // 2,
        )
        canvas.paste(foreground, offset)
    return _save_png_atomic(canvas.convert("RGB"), dest)


def _prepare_contain_rgba(
    source: Path,
    dest: Path,
    profile: KdenliveProfile,
) -> Path:
    target_size = (
        _even_dimension(profile.width * 1.20),
        _even_dimension(profile.height * 1.20),
    )
    with Image.open(source) as image:
        rgba = ImageOps.exif_transpose(image).convert("RGBA")
        foreground = ImageOps.contain(
            rgba, target_size, method=Image.LANCZOS
        )
        canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
        offset = (
            (target_size[0] - foreground.width) // 2,
            (target_size[1] - foreground.height) // 2,
        )
        canvas.paste(foreground, offset, foreground)
    return _save_png_atomic(canvas, dest)


def _prepare_video_clip(
    source: Path,
    dest: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    probe: Any,
    profile: KdenliveProfile,
) -> Path:
    """Cut one placement window, normalized to the exact canvas frame.

    The prepared ``.mkv`` already carries the cover crop (scale +
    center crop to canvas size), so envelope clips must never add a
    second ``avfilter.crop`` on top of it. The output duration is
    the exact slot duration (looped when the source window is short).
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}"
    )
    width = int(profile.width)
    height = int(profile.height)
    fps_value = max(
        1, int(round(profile.fps_num / max(1, profile.fps_den)))
    )
    graph = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps_value},format=yuv420p"
    )
    available_sec = float(probe.duration_sec) - float(source_in_sec)
    prepare_sec = float(duration_sec) + 0.12
    args: list[str] = [find_ffmpeg(), "-y"]
    if available_sec < float(duration_sec) + 0.15:
        args += ["-stream_loop", "-1"]
    args += [
        "-ss",
        f"{max(0.0, float(source_in_sec)):.6f}",
        "-i",
        str(source),
        "-vf",
        graph,
        "-an",
        "-t",
        f"{prepare_sec:.6f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-metadata:s:v:0",
        "rotate=0",
        str(temporary),
    ]
    try:
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="broll_prepare_video_clip",
        )
        temporary.replace(dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _prepare_blur_bg_video(
    source: Path,
    dest: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    profile: KdenliveProfile,
    probe: Any,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}"
    )
    width = int(profile.width)
    height = int(profile.height)
    graph = (
        "[0:v]split=2[a][b];"
        f"[a]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},gblur=sigma=20,"
        "eq=brightness=-0.3[bg];"
        f"[b]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]"
    )
    args: list[str] = [find_ffmpeg(), "-y"]
    if float(probe.duration_sec) < source_in_sec + duration_sec:
        args += ["-stream_loop", "-1"]
    args += [
        "-ss",
        f"{max(0.0, float(source_in_sec)):.6f}",
        "-t",
        f"{float(duration_sec):.6f}",
        "-i",
        str(source),
        "-filter_complex",
        graph,
        "-map",
        "[v]",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "18",
        "-metadata:s:v:0",
        "rotate=0",
        str(temporary),
    ]
    try:
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="broll_prepare_blur_bg_video",
        )
        temporary.replace(dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _prepare_custom_fg_video(
    source: Path,
    dest: Path,
    *,
    source_in_sec: float,
    duration_sec: float,
    profile: KdenliveProfile,
    probe: Any,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}{dest.suffix}"
    )
    width = int(profile.width)
    height = int(profile.height)
    fps_value = max(1, int(round(profile.fps_num / max(1, profile.fps_den))))
    graph = (
        "[0:v]format=yuva420p,geq=r='0':g='0':b='0':a='0'[bg];"
        f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        "format=yuva420p,setpts=PTS-STARTPTS[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuva420p[v]"
    )
    args: list[str] = [
        find_ffmpeg(),
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=black@0.0:s={width}x{height}:d={float(duration_sec):.6f}:r={fps_value}",
    ]
    if float(probe.duration_sec) < source_in_sec + duration_sec:
        args += ["-stream_loop", "-1"]
    args += [
        "-ss",
        f"{max(0.0, float(source_in_sec)):.6f}",
        "-t",
        f"{float(duration_sec):.6f}",
        "-i",
        str(source),
        "-filter_complex",
        graph,
        "-map",
        "[v]",
        "-an",
        "-c:v",
        "libvpx-vp9",
        "-pix_fmt",
        "yuva420p",
        "-auto-alt-ref",
        "0",
        "-b:v",
        "0",
        "-crf",
        "30",
        str(temporary),
    ]
    try:
        run_ffmpeg_safe(
            args,
            timeout=360.0,
            stage="broll_prepare_custom_fg_video",
        )
        temporary.replace(dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()


def _background_asset_entry(
    placement: BrollPlacement,
    bg_prepared: Path,
    profile: KdenliveProfile,
    *,
    asset_id: str,
    duration_frames: int,
) -> AssetEntry:
    width, height = _image_size(bg_prepared)
    return AssetEntry(
        asset_id=asset_id,
        stage="broll",
        kind="image",
        path=str(bg_prepared),
        start_sec=placement.start_sec,
        end_sec=placement.end_sec,
        duration_sec=placement.end_sec - placement.start_sec,
        z_hint=max(0, placement.z_hint - 1),
        screen_zone="fullscreen",
        provider=placement.provider,
        creator=placement.creator,
        license=placement.license,
        license_version=placement.license_version,
        source_url="",
        approved=placement.approved,
        meta={
            "motion": placement.motion,
            "fit_mode": "custom_bg",
            "candidate_id": str(placement.candidate_id or ""),
            "anchor_word": str(placement.anchor_word or ""),
            "anchor_word_sec": (
                float(placement.anchor_word_sec)
                if placement.anchor_word_sec is not None
                else None
            ),
            "anchor_lead_sec": round(
                max(
                    0.0,
                    min(
                        MAX_ANCHOR_LEAD_SEC,
                        float(placement.anchor_lead_sec),
                    ),
                ),
                3,
            ),
            "width": width,
            "height": height,
            "asset_duration_frames": duration_frames,
            "transform_keyframes": [
                {
                    "frame_offset": 0,
                    "x": 0,
                    "y": 0,
                    "width": profile.width,
                    "height": profile.height,
                    "opacity": 1.0,
                    "rotation": 0.0,
                }
            ],
        },
    )


def _probe_cached(
    path: Path,
    cache: dict[str, Any] | None,
    lock: threading.Lock | None,
) -> Any:
    """``probe_media`` memoized by resolved path for one apply call."""
    if cache is None:
        return probe_media(path)
    key = str(Path(path).resolve())
    if lock is not None:
        with lock:
            hit = cache.get(key)
    else:
        hit = cache.get(key)
    if hit is not None:
        return hit
    probed = probe_media(path)
    if lock is not None:
        with lock:
            cache[key] = probed
    else:
        cache[key] = probed
    return probed


def _asset_from_placement(
    placement: BrollPlacement,
    local: Path,
    profile: KdenliveProfile,
    *,
    asset_id: str,
    prepared_dir: Path,
    fit_mode: str,
    background_path: Path | None = None,
    probe_cache: dict[str, Any] | None = None,
    probe_lock: threading.Lock | None = None,
) -> tuple[AssetEntry, AssetEntry | None]:
    duration_frames = max(
        1,
        _frame_at(
            placement.end_sec,
            profile.fps_num,
            profile.fps_den,
        )
        - _frame_at(
            placement.start_sec,
            profile.fps_num,
            profile.fps_den,
        ),
    )
    fade_in_frames = (
        0
        if placement.motion in ("slide_in_right", "slide_in_bottom")
        else _frame_at(
            placement.fade_in_sec,
            profile.fps_num,
            profile.fps_den,
        )
    )
    fade_out_frames = _frame_at(
        placement.fade_out_sec,
        profile.fps_num,
        profile.fps_den,
    )
    meta: dict[str, object] = {
        "motion": placement.motion,
        "fit_mode": str(fit_mode),
        "candidate_id": str(placement.candidate_id or ""),
        "anchor_word": str(placement.anchor_word or ""),
        "anchor_word_sec": (
            float(placement.anchor_word_sec)
            if placement.anchor_word_sec is not None
            else None
        ),
        "anchor_lead_sec": round(
            max(
                0.0,
                min(
                    MAX_ANCHOR_LEAD_SEC,
                    float(placement.anchor_lead_sec),
                ),
            ),
            3,
        ),
        "video_fade_in_frames": fade_in_frames,
        "video_fade_out_frames": fade_out_frames,
        "transition": placement.transition,
        "query": placement.query,
        "provider": placement.provider,
    }
    if placement.anchor_phrase:
        meta["anchor_phrase"] = placement.anchor_phrase
        meta["anchor_resolved_sec"] = round(
            float(placement.anchor_word_sec or placement.start_sec),
            6,
        )
    bg_entry: AssetEntry | None = None
    if placement.kind == "image":
        if fit_mode == "blur_bg":
            prepared = _prepare_blur_bg_image(
                local,
                prepared_dir / f"{asset_id}.png",
                profile,
            )
        elif fit_mode == "custom_bg":
            if background_path is None or not background_path.is_file():
                raise FileNotFoundError("broll_background_missing")
            bg_prepared = _prepare_cover_image(
                background_path,
                prepared_dir / f"{asset_id}_bg.png",
                profile,
            )
            bg_entry = _background_asset_entry(
                placement,
                bg_prepared,
                profile,
                asset_id=f"{asset_id}_bg"[:64],
                duration_frames=duration_frames,
            )
            prepared = _prepare_contain_rgba(
                local,
                prepared_dir / f"{asset_id}.png",
                profile,
            )
        else:
            prepared = _prepare_cover_image(
                local,
                prepared_dir / f"{asset_id}.png",
                profile,
            )
        width, height = _image_size(prepared)
        meta.update(
            {
                "width": width,
                "height": height,
                "asset_duration_frames": duration_frames,
            }
        )
        meta["transform_keyframes"] = build_ken_burns_keyframes(
            placement.motion,
            canvas_width=profile.width,
            canvas_height=profile.height,
            duration_frames=duration_frames,
            zoom_factor=placement.zoom_factor,
            fps=max(
                1,
                int(round(profile.fps_num / max(1, profile.fps_den))),
            ),
        )
        asset_path = prepared
        kind: Literal["image", "video"] = "image"
    else:
        probe = _probe_cached(local, probe_cache, probe_lock)
        if not probe.has_video:
            raise ValueError("invalid_broll_video")
        if probe.duration_sec < 0.2:
            raise ValueError("broll_video_too_short")
        if probe.duration_sec > 180.0:
            raise ValueError("broll_video_too_long")
        clip_seconds = placement.end_sec - placement.start_sec
        source_in_sec = min(
            placement.source_in_sec,
            max(0.0, float(probe.duration_sec) - clip_seconds),
        )
        if fit_mode == "custom_bg":
            if background_path is None or not background_path.is_file():
                raise FileNotFoundError("broll_background_missing")
            bg_prepared = _prepare_cover_image(
                background_path,
                prepared_dir / f"{asset_id}_bg.png",
                profile,
            )
            bg_entry = _background_asset_entry(
                placement,
                bg_prepared,
                profile,
                asset_id=f"{asset_id}_bg"[:64],
                duration_frames=duration_frames,
            )
            prepared = _prepare_custom_fg_video(
                local,
                prepared_dir / f"{asset_id}.webm",
                source_in_sec=source_in_sec,
                duration_sec=clip_seconds,
                profile=profile,
                probe=probe,
            )
        elif fit_mode == "blur_bg":
            prepared = _prepare_blur_bg_video(
                local,
                prepared_dir / f"{asset_id}.mkv",
                source_in_sec=source_in_sec,
                duration_sec=clip_seconds,
                profile=profile,
                probe=probe,
            )
        else:
            prepared = _prepare_video_clip(
                local,
                prepared_dir / f"{asset_id}.mkv",
                source_in_sec=source_in_sec,
                duration_sec=clip_seconds,
                probe=probe,
                profile=profile,
            )
        prepared_probe = _probe_cached(
            prepared, probe_cache, probe_lock
        )
        meta.update(
            {
                "source_in_frame": 0,
                "asset_duration_frames": duration_frames,
                "width": prepared_probe.width,
                "height": prepared_probe.height,
                "fps_num": prepared_probe.fps_num or profile.fps_num,
                "fps_den": prepared_probe.fps_den or profile.fps_den,
                "video_index": max(0, prepared_probe.video_stream_index),
                "audio_index": (
                    max(0, prepared_probe.audio_stream_index)
                    if prepared_probe.has_audio
                    else -1
                ),
                "file_size": prepared_probe.file_size,
                "bit_rate": prepared_probe.bit_rate,
            }
        )
        if placement.motion != "static":
            meta["transform_keyframes"] = build_ken_burns_keyframes(
                placement.motion,
                canvas_width=profile.width,
                canvas_height=profile.height,
                duration_frames=duration_frames,
                zoom_factor=placement.zoom_factor,
                fps=max(
                    1,
                    int(round(profile.fps_num / max(1, profile.fps_den))),
                ),
            )
        asset_path = prepared
        kind = "video"
    entry = AssetEntry(
        asset_id=asset_id,
        stage="broll",
        kind=kind,
        path=str(asset_path),
        start_sec=placement.start_sec,
        end_sec=placement.end_sec,
        duration_sec=placement.end_sec - placement.start_sec,
        z_hint=placement.z_hint,
        provider=placement.provider,
        creator=placement.creator,
        license=placement.license,
        license_version=placement.license_version,
        source_url=_clean_source_url(placement.source_url),
        approved=placement.approved,
        screen_zone="fullscreen",
        meta=meta,
    )
    return entry, bg_entry


def _prepare_single_placement(
    index: int,
    placement: BrollPlacement,
    local: Path,
    *,
    asset_id: str,
    profile: KdenliveProfile,
    prepared_dir: Path,
    default_fit_mode: str,
    background_image_path: str,
    output: Path,
    cancel_event: threading.Event,
    progress: TaskProgress,
    probe_cache: dict[str, Any] | None = None,
    probe_lock: threading.Lock | None = None,
) -> tuple[AssetEntry, AssetEntry | None, str | None]:
    """Prepare one placement in isolation (safe for worker threads).

    Returns ``(entry, bg_entry, upscaled_warning)``; the caller
    consolidates results by original index so assets, review items
    and warnings keep the exact sequential order.
    """
    if cancel_event.is_set():
        raise RuntimeError("broll_prepare_cancelled")
    warning: str | None = None
    if placement.kind == "image":
        source_width, source_height = _image_size(local)
        if source_width < min(profile.width, 1200):
            warning = (
                f"broll_image_upscaled: {local.name} "
                f"{source_width}x{source_height} -> canvas "
                f"{profile.width}x{profile.height}"
            )
    fit_mode = _resolve_fit_mode(
        placement,
        default_fit_mode,
        local,
        profile,
        probe_cache=probe_cache,
        probe_lock=probe_lock,
    )
    bg_path = (
        _resolve_background_path(
            placement,
            background_image_path,
            output,
        )
        if fit_mode == "custom_bg"
        else None
    )
    entry, bg_entry = _asset_from_placement(
        placement,
        local,
        profile,
        asset_id=asset_id,
        prepared_dir=prepared_dir,
        fit_mode=fit_mode,
        background_path=bg_path,
        probe_cache=probe_cache,
        probe_lock=probe_lock,
    )
    progress.update(
        index + 1,
        f"{placement.kind}: {placement.asset_id}",
    )
    return entry, bg_entry, warning


def _load_transcript_for_broll(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> EditedTranscript | None:
    if transcript_path is not None:
        return read_json_model(transcript_path, EditedTranscript)
    if not job.edited_transcript_path:
        return None
    resolved = _resolve_path(job_path.parent, job.edited_transcript_path)
    if not resolved.is_file():
        return None
    return read_json_model(resolved, EditedTranscript)


def _spoken_context_for(
    transcript: EditedTranscript | None,
    start_sec: float,
) -> str:
    if transcript is None:
        return ""
    for sentence in transcript.sentences:
        if sentence.edited_start_sec <= start_sec < sentence.edited_end_sec:
            return sentence.text.strip()
    return ""


def _load_broll_catalogs(
    output_dir: Path,
    job_path: Path,
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for base in catalog_search_dirs([Path(output_dir), job_path.parent]):
        catalog_path = base / "broll_catalog.json"
        if not catalog_path.is_file():
            continue
        try:
            payload = json.loads(
                catalog_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        for key, value in payload.items():
            if isinstance(value, dict):
                merged[str(key)] = value
    return merged


def _resolve_candidate(
    placement: BrollPlacement,
    catalog: dict[str, dict[str, Any]],
) -> BrollPlacement:
    """Merge catalog credits onto a placement (catalog wins).

    With a ``candidate_id`` present, non-empty catalog fields
    (creator/license/version/source_url/provider) replace stale or
    placeholder placement values so prepared assets never carry
    ``unknown`` credits for catalogued media. Unknown ids fail
    closed unless an explicit ``local_path`` is also given.
    """
    if not placement.candidate_id:
        return placement
    entry = catalog.get(placement.candidate_id)
    if entry is None:
        if placement.local_path:
            return placement
        raise ValueError("broll_candidate_not_found")

    def _pick(field: str, current: str) -> str:
        value = entry.get(field)
        return str(value) if value not in (None, "") else current

    return placement.model_copy(
        update={
            "local_path": _pick("local_path", placement.local_path),
            "creator": _pick("creator", placement.creator),
            "license": _pick("license", placement.license),
            "license_version": _pick(
                "license_version", placement.license_version
            ),
            "source_url": _pick("source_url", placement.source_url),
            "provider": _pick("provider", placement.provider),
            "query": placement.query
            or str(entry.get("query") or ""),
            "title": placement.title
            or str(entry.get("title") or ""),
        }
    )


def _catalog_alternatives(
    placement: BrollPlacement,
    catalog: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Other catalog candidates from the same query/kind (max 4)."""
    if not placement.candidate_id:
        return []
    own = catalog.get(placement.candidate_id) or {}
    own_query = str(own.get("query") or "")
    if not own_query:
        return []
    alternatives: list[dict[str, Any]] = []
    for candidate_id, entry in catalog.items():
        if candidate_id == placement.candidate_id:
            continue
        if str(entry.get("query") or "") != own_query:
            continue
        if str(entry.get("kind") or "") != placement.kind:
            continue
        alternatives.append(
            {
                "candidate_id": candidate_id,
                "local_path": str(entry.get("local_path") or ""),
                "title": str(entry.get("title") or ""),
                "creator": str(entry.get("creator") or ""),
                "provider": str(entry.get("provider") or ""),
            }
        )
        if len(alternatives) >= 4:
            break
    return alternatives


def _apply_review_overrides(
    placements: list[BrollPlacement],
    overrides_path: Path,
) -> list[BrollPlacement]:
    try:
        payload = json.loads(
            Path(overrides_path).read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError) as exc:
        raise ValueError("invalid_review_overrides") from exc
    items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(items, list) or not items:
        return placements
    by_asset = {placement.asset_id: placement for placement in placements}

    def slot_key(pair: tuple[int, object]) -> tuple[int, int]:
        position, item = pair
        raw_slot = item.get("slot_index") if isinstance(item, dict) else None
        slot = (
            raw_slot
            if isinstance(raw_slot, int) and not isinstance(raw_slot, bool)
            else position
        )
        return (slot, position)

    result: list[BrollPlacement] = []
    for _position, item in sorted(enumerate(items), key=slot_key):
        if not isinstance(item, dict):
            continue
        base_placement = by_asset.get(str(item.get("asset_id") or ""))
        if base_placement is None:
            raise ValueError("broll_candidate_not_found")
        update: dict[str, Any] = {}
        if item.get("start_sec") is not None:
            update["start_sec"] = float(item["start_sec"])  # type: ignore[arg-type]
        if item.get("end_sec") is not None:
            update["end_sec"] = float(item["end_sec"])  # type: ignore[arg-type]
        if isinstance(item.get("approved"), bool):
            update["approved"] = item["approved"]
        if item.get("motion"):
            update["motion"] = str(item["motion"])
        if item.get("candidate_id"):
            update["candidate_id"] = str(item["candidate_id"])
            update["local_path"] = ""
            update.update(
                {
                    "creator": "",
                    "license": "unknown",
                    "license_version": "",
                    "source_url": "",
                    "provider": "local",
                    "title": "",
                }
            )
        if item.get("local_path"):
            update["local_path"] = str(item["local_path"])
        result.append(base_placement.model_copy(update=update))
    return result or placements


def _resolve_fit_mode(
    placement: BrollPlacement,
    default_fit_mode: str,
    local: Path,
    profile: KdenliveProfile,
    probe_cache: dict[str, Any] | None = None,
    probe_lock: threading.Lock | None = None,
) -> str:
    mode = placement.fit_mode
    if mode == "auto" and default_fit_mode != "auto":
        mode = default_fit_mode
    if mode != "auto":
        return mode
    try:
        if placement.kind == "image":
            src_w, src_h = _image_size(local)
        else:
            probed = _probe_cached(local, probe_cache, probe_lock)
            src_w, src_h = int(probed.width), int(probed.height)
    except (CoreMediaError, OSError, ValueError):
        return "cover"
    if src_w <= 0 or src_h <= 0 or profile.height <= 0:
        return "cover"
    src_ar = src_w / src_h
    canvas_ar = profile.width / profile.height
    return (
        "blur_bg"
        if abs(src_ar / canvas_ar - 1.0) > 0.22
        else "cover"
    )


def _resolve_background_path(
    placement: BrollPlacement,
    default_background: str,
    output: Path,
) -> Path:
    raw = placement.background_image_path or default_background
    if not raw:
        raise FileNotFoundError("broll_background_missing")
    resolved = Path(raw).expanduser()
    if not resolved.is_absolute():
        resolved = output / resolved
    if not resolved.is_file():
        raise FileNotFoundError("broll_background_missing")
    return resolved.resolve()


def cleanup_unused_broll_pool(output_dir: Path) -> dict[str, Any]:
    """Delete ``broll_pool/`` downloads not referenced by the manifest.

    Fails closed when ``manifests/broll.json`` is missing. The pool
    catalog JSON is never removed.
    """
    output = Path(output_dir)
    manifest_path = next(
        (
            candidate
            for candidate in (
                output / "_dados" / "manifests" / "broll.json",
                output / "manifests" / "broll.json",
            )
            if candidate.is_file()
        ),
        output / "manifests" / "broll.json",
    )
    if not manifest_path.is_file():
        raise FileNotFoundError("broll_manifest_missing")
    payload = json.loads(
        manifest_path.read_text(encoding="utf-8-sig")
    )
    referenced_paths: set[str] = set()
    referenced_names: set[str] = set()
    assets = payload.get("assets") if isinstance(payload, dict) else None
    if isinstance(assets, list):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            raw = str(asset.get("path") or "")
            if not raw:
                continue
            resolved = Path(raw).expanduser()
            if not resolved.is_absolute():
                resolved = output / resolved
            referenced_paths.add(str(resolved.resolve()).casefold())
            referenced_names.add(Path(raw).name.casefold())
    _shared_paths, _shared_names = collect_referenced_media_paths(
        output
    )
    referenced_paths |= _shared_paths
    referenced_names |= {
        name.casefold() for name in _shared_names
    }
    pool_dir = output / "broll_pool"
    removed: list[str] = []
    freed_bytes = 0
    kept_referenced_count = 0
    pool_dirs = [pool_dir, output / "_dados" / "assets" / "broll"]
    for _pool in pool_dirs:
        if not _pool.is_dir():
            continue
        for candidate in sorted(_pool.iterdir()):
            if not candidate.is_file():
                continue
            if candidate.name == "broll_catalog.json":
                continue
            if (
                str(candidate.resolve()).casefold() in referenced_paths
                or candidate.name.casefold() in referenced_names
            ):
                kept_referenced_count += 1
                continue
            freed_bytes += candidate.stat().st_size
            candidate.unlink()
            removed.append(candidate.name)
    return {
        "ok": True,
        "pool_dir": str(pool_dir.resolve()),
        "removed": removed,
        "removed_count": len(removed),
        "freed_bytes": freed_bytes,
        "kept_referenced_count": kept_referenced_count,
        "retention_reason": (
            "pool_originals_removed_processed_assets_kept"
        ),
    }


def _merged_ranges(
    ranges: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    ordered = sorted(
        (float(start), float(end))
        for start, end in ranges
        if float(end) > float(start)
    )
    merged: list[tuple[float, float]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _free_ranges(
    start: float,
    end: float,
    blockers: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    gaps: list[tuple[float, float]] = []
    cursor = float(start)
    limit = float(end)
    for block_start, block_end in _merged_ranges(blockers):
        if block_end <= start or block_start >= limit:
            continue
        clipped_start = max(block_start, start)
        clipped_end = min(block_end, limit)
        if clipped_start > cursor:
            gaps.append((cursor, clipped_start))
        cursor = max(cursor, clipped_end)
        if cursor >= limit:
            break
    if cursor < limit:
        gaps.append((cursor, limit))
    return gaps


def _reposition_placements_out_of_screen(
    placements: list[BrollPlacement],
    *,
    scene_map: SceneMap | None,
    duration_sec: float,
) -> tuple[list[BrollPlacement], list[str]]:
    warnings: list[str] = []
    if scene_map is None:
        return placements, warnings
    screen_windows = [
        (float(segment.start_sec), float(segment.end_sec))
        for segment in scene_map.segments
        if segment.is_screen_recording
        and float(segment.end_sec) > float(segment.start_sec)
    ]
    if not screen_windows:
        return placements, warnings
    duration = max(
        float(duration_sec),
        max((float(item.end_sec) for item in placements), default=0.0),
    )
    if duration <= 0:
        return placements, warnings
    result = list(placements)
    for index, placement in enumerate(placements):
        start = float(placement.start_sec)
        end = float(placement.end_sec)
        overlap = any(
            start < screen_end and end > screen_start
            for screen_start, screen_end in screen_windows
        )
        if not overlap:
            continue
        span = end - start
        if span <= 0:
            continue
        blockers = list(screen_windows)
        for other_index, other in enumerate(result):
            if other_index == index:
                continue
            if float(other.end_sec) > float(other.start_sec):
                blockers.append(
                    (float(other.start_sec), float(other.end_sec))
                )
        best_start: float | None = None
        best_distance: float | None = None
        for gap_start, gap_end in _free_ranges(0.0, duration, blockers):
            if gap_end - gap_start < span - 1e-9:
                continue
            candidate_start = max(
                gap_start,
                min(
                    min(max(start, gap_start), gap_end - span),
                    gap_end - span,
                ),
            )
            distance = abs(candidate_start - start)
            if (
                best_distance is None
                or distance < best_distance - 1e-9
                or (
                    abs(distance - best_distance) <= 1e-9
                    and best_start is not None
                    and candidate_start < best_start
                )
            ):
                best_start = candidate_start
                best_distance = distance
        if best_start is None:
            if "broll_over_screen_recording" not in warnings:
                warnings.append("broll_over_screen_recording")
            continue
        new_start = round(best_start, 6)
        new_end = round(best_start + span, 6)
        delta = new_start - start
        update: dict[str, Any] = {
            "start_sec": new_start,
            "end_sec": new_end,
        }
        if placement.anchor_word_sec is not None:
            update["anchor_word_sec"] = round(
                min(
                    max(float(placement.anchor_word_sec) + delta, new_start),
                    new_end,
                ),
                6,
            )
        result[index] = placement.model_copy(update=update)
        if "broll_repositioned_screen_recording" not in warnings:
            warnings.append("broll_repositioned_screen_recording")
    return result, warnings


def _resolve_v2_overlaps(
    placements: list[BrollPlacement],
    *,
    min_gap_sec: float = 0.10,
) -> tuple[list[BrollPlacement], list[str]]:
    """Guarantee strict non-overlap of approved placements in V2.

    Approved placements are processed in start order: when the next
    starts before ``prev.end + 0.10``, the previous end is trimmed if
    it keeps >= 1.8 s; otherwise the next start is pushed to
    ``prev.end + 0.10`` if it keeps >= 1.5 s, else it is dropped with
    a ``broll_overlap_dropped`` warning. Unapproved placements keep
    their windows (review-only). Output is chronological.
    """
    warnings: list[str] = []
    approved = sorted(
        (item for item in placements if item.approved),
        key=lambda item: (float(item.start_sec), float(item.end_sec)),
    )
    kept_approved: list[BrollPlacement] = []
    for placement in approved:
        if not kept_approved:
            kept_approved.append(placement)
            continue
        previous = kept_approved[-1]
        if (
            float(placement.start_sec)
            >= float(previous.end_sec) + min_gap_sec - 1e-9
        ):
            kept_approved.append(placement)
            continue
        trimmed_end = float(placement.start_sec) - min_gap_sec
        if trimmed_end - float(previous.start_sec) >= 1.8:
            kept_approved[-1] = previous.model_copy(
                update={"end_sec": round(trimmed_end, 6)}
            )
            kept_approved.append(placement)
            continue
        pushed_start = float(previous.end_sec) + min_gap_sec
        if float(placement.end_sec) - pushed_start >= 1.5:
            kept_approved.append(
                placement.model_copy(
                    update={"start_sec": round(pushed_start, 6)}
                )
            )
            continue
        warnings.append("broll_overlap_dropped")
    # Unapproved placements keep their windows; output chronological.
    normalized = [
        item for item in placements if not item.approved
    ] + kept_approved
    return (
        sorted(
            normalized,
            key=lambda item: (float(item.start_sec), float(item.end_sec)),
        ),
        warnings,
    )

def _resolve_anchor_phrases(
    placements: list[BrollPlacement],
    transcript: EditedTranscript,
) -> list[BrollPlacement]:
    """Resolve ``anchor_phrase`` placements via ``locate_phrase``."""
    resolved: list[BrollPlacement] = []
    for placement in placements:
        if not placement.anchor_phrase:
            resolved.append(placement)
            continue
        matches = locate_phrase(
            transcript,
            placement.anchor_phrase,
            near_sec=placement.start_sec or None,
            window_sec=30.0,
        )
        explicit_ok = placement.end_sec > placement.start_sec > 0
        if not matches:
            if not explicit_ok:
                raise ValueError("broll_anchor_phrase_not_found")
            resolved.append(placement)
            continue
        match = matches[0]
        lead = min(
            MAX_ANCHOR_LEAD_SEC,
            max(0.0, float(placement.anchor_lead_sec)),
        )
        start = max(0.0, float(match.start_sec) - lead)
        duration = float(placement.duration_sec or 3.2)
        actual_lead = round(
            max(0.0, float(match.start_sec) - start), 3
        )
        update: dict[str, Any] = {
            "start_sec": round(start, 6),
            "end_sec": round(start + duration, 6),
            "anchor_word_sec": float(match.start_sec),
            "anchor_lead_sec": min(MAX_ANCHOR_LEAD_SEC, actual_lead),
            "covered_text": match.matched_text or placement.covered_text,
        }
        if not placement.anchor_word and match.matched_text:
            update["anchor_word"] = match.matched_text.split()[0]
        resolved.append(placement.model_copy(update=update))
    return resolved


def _resolve_anchor_lead(
    placements: list[BrollPlacement],
) -> tuple[list[BrollPlacement], list[str]]:
    warnings: list[str] = []
    updated = list(placements)
    for index, placement in enumerate(placements):
        anchored = bool(placement.anchor_phrase or placement.anchor_word)
        if not anchored or placement.anchor_word_sec is None:
            continue
        anchor_sec = float(placement.anchor_word_sec)
        start_sec = float(placement.start_sec)
        if anchor_sec - start_sec <= MAX_ANCHOR_LEAD_SEC:
            actual_lead = round(
                max(0.0, anchor_sec - start_sec), 3
            )
            if actual_lead != float(placement.anchor_lead_sec):
                updated[index] = placement.model_copy(
                    update={"anchor_lead_sec": actual_lead}
                )
            continue
        duration = max(
            0.0, float(placement.end_sec) - start_sec
        )
        new_start = max(
            0.0,
            round(anchor_sec - DEFAULT_ANCHOR_LEAD_SEC, 3),
        )
        new_end = round(new_start + duration, 6)
        collision = any(
            other_index != index
            and new_start < float(other.end_sec)
            and new_end > float(other.start_sec)
            for other_index, other in enumerate(updated)
        )
        if collision:
            warnings.append(
                "broll_anchor_lead_exceeded:"
                f"{placement.asset_id or placement.candidate_id or f'broll_{index:02d}'}"
            )
            continue
        new_lead = round(max(0.0, anchor_sec - new_start), 3)
        updated[index] = placement.model_copy(
            update={
                "start_sec": new_start,
                "end_sec": new_end,
                "anchor_lead_sec": min(
                    MAX_ANCHOR_LEAD_SEC, new_lead
                ),
            }
        )
    return updated, warnings


def _close_full_cover_gaps(
    placements: list[BrollPlacement],
    duration_sec: float,
) -> list[BrollPlacement]:
    """Close micro-gaps (< 0.5 s) for continuous full coverage."""
    if not placements:
        return placements
    ordered = sorted(placements, key=lambda item: item.start_sec)
    closed: list[BrollPlacement] = []
    for index, placement in enumerate(ordered):
        start = float(placement.start_sec)
        end = float(placement.end_sec)
        if index == 0 and 0.0 < start < 0.5:
            start = 0.0
        if index + 1 < len(ordered):
            next_start = float(ordered[index + 1].start_sec)
            if 0.0 <= next_start - end < 0.5:
                end = next_start
        if (
            index == len(ordered) - 1
            and duration_sec > 0
            and 0.0 < duration_sec - end < 0.5
        ):
            end = float(duration_sec)
        if end > start:
            closed.append(
                placement.model_copy(
                    update={
                        "start_sec": round(start, 6),
                        "end_sec": round(end, 6),
                        "transition": "cut",
                    }
                )
            )
        else:
            closed.append(placement)
    return closed


def apply_broll_project(
    *,
    output_dir: Path,
    placements: Sequence[BrollPlacement | dict[str, object]],
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
    overrides_path: Path | None = None,
    default_fit_mode: str = "auto",
    background_image_path: str = "",
    allow_duplicates: bool = False,
    avoid_screen_recording: bool = True,
    full_cover: bool = False,
    allow_ai_generated: bool = False,
    reject_duplicates: bool = False,
) -> BrollApplyResult:
    """Compile B-roll placements into a cumulative Kdenlive project."""
    _apply_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_broll_input")
    parsed = [
        item
        if isinstance(item, BrollPlacement)
        else BrollPlacement.model_validate(item)
        for item in placements
    ]
    if not parsed:
        raise ValueError("empty_broll_placements")
    output = Path(output_dir)
    for placement in parsed:
        if not placement.local_path:
            continue
        candidate_local = Path(placement.local_path).expanduser()
        if not candidate_local.is_absolute():
            candidate_local = output / candidate_local
        if not candidate_local.is_file():
            raise FileNotFoundError("broll_asset_missing")
    output.mkdir(parents=True, exist_ok=True)
    transcript: EditedTranscript | None
    if job_state_path is not None:
        job_path = _prepare_job_copy(Path(job_state_path), output)
        job = read_json_model(job_path, JobState)
        transcript = _load_transcript_for_broll(
            job,
            job_path,
            Path(transcript_path) if transcript_path else None,
        )
    else:
        video = Path(str(video_path)).expanduser().resolve()
        job, job_path, transcript = _standalone_job(
            output,
            video,
            Path(transcript_path) if transcript_path else None,
        )
    channel_profile = resolve_job_profile(job)
    if transcript is not None:
        parsed = _resolve_anchor_phrases(parsed, transcript)
    is_full_cover = bool(
        full_cover
        or job.hide_v1
        or channel_profile.broll_coverage_mode == "full_cover"
    )
    if overrides_path is not None:
        parsed = _apply_review_overrides(parsed, Path(overrides_path))
    parsed, _anchor_warnings = _resolve_anchor_lead(parsed)
    parsed, _overlap_warnings = _resolve_v2_overlaps(
        parsed, min_gap_sec=0.0 if is_full_cover else 0.10
    )
    if is_full_cover:
        parsed = _close_full_cover_gaps(
            parsed,
            float(transcript.edited_duration_sec)
            if transcript is not None
            else 0.0,
        )
    base = _load_base_timeline(job, job_path)
    profile = base.profile
    if avoid_screen_recording:
        scene_map = load_scene_map(job)
        if scene_map is not None:
            screen_duration = (
                float(transcript.edited_duration_sec)
                if transcript is not None
                else float(base.edited_duration_sec)
            )
            parsed, _screen_warnings = _reposition_placements_out_of_screen(
                parsed,
                scene_map=scene_map,
                duration_sec=screen_duration,
            )
            _overlap_warnings.extend(_screen_warnings)
    catalog = _load_broll_catalogs(output, job_path)
    resolved: list[tuple[BrollPlacement, Path]] = []
    for placement_index, placement in enumerate(parsed):
        placement = _resolve_candidate(placement, catalog)
        if not placement.asset_id:
            raw_id = placement.candidate_id or (
                f"broll_{placement_index:02d}"
            )
            sanitized = re.sub(
                r"[^A-Za-z0-9_-]", "-", raw_id
            ).strip("-")[:64]
            placement = placement.model_copy(
                update={
                    "asset_id": sanitized
                    or f"broll_{placement_index:02d}"
                }
            )
        if not allow_ai_generated:
            from .providers import is_ai_generated_candidate

            _probe = BrollCandidate(
                candidate_id=placement.candidate_id or placement.asset_id,
                kind=placement.kind,
                provider=placement.provider,  # type: ignore[arg-type]
                title=placement.title,
                creator=placement.creator,
                license=placement.license,
                source_url=placement.source_url,
                query=placement.query,
            )
            if is_ai_generated_candidate(_probe):
                raise ValueError("broll_ai_generated_blocked")
        local = Path(placement.local_path).expanduser()
        if not local.is_absolute():
            local = output / local
        if not local.is_file() and channel_profile.local_broll_dir:
            fallback = (
                Path(channel_profile.local_broll_dir).expanduser()
                / local.name
            )
            if fallback.is_file():
                local = fallback
        if not local.is_file():
            raise FileNotFoundError("broll_asset_missing")
        resolved.append((placement, local.resolve()))
    _layout2 = int(getattr(job, "layout_version", 1) or 1) >= 2
    _layout = ensure_project_layout(output) if _layout2 else None
    prepared_dir = (
        _layout.broll_dir
        if _layout is not None
        else output / "assets" / "broll"
    )
    prepared_dir.mkdir(parents=True, exist_ok=True)
    assets: list[AssetEntry] = []
    review_items: list[ReviewItem] = []
    warnings: list[str] = [*_overlap_warnings, *_anchor_warnings]
    _seen_sources: set[str] = set()
    duplicate_sources: list[str] = []
    for _placement, _local in resolved:
        _keys: list[str] = []
        if _placement.candidate_id:
            _keys.append(f"candidate:{_placement.candidate_id}")
        if _placement.source_url:
            _keys.append(f"url:{_placement.source_url}")
        _keys.append(f"path:{_local.resolve()}")
        _duplicate_hit = next(
            (_key for _key in _keys if _key in _seen_sources),
            None,
        )
        _seen_sources.update(_keys)
        if _duplicate_hit is None:
            continue
        if _duplicate_hit.startswith("candidate:"):
            _dup = _duplicate_hit.split(":", 1)[1]
        elif _duplicate_hit.startswith("url:"):
            _dup = _duplicate_hit.split(":", 1)[1]
        else:
            _dup = _local.name
        if _dup not in duplicate_sources:
            duplicate_sources.append(_dup)
        if reject_duplicates:
            raise ValueError(
                f"broll_duplicate_source_detected: {_dup}"
            )
        _warning = f"broll_duplicate_source_detected: {_dup}"
        if not allow_duplicates and _warning not in warnings:
            warnings.append(_warning)
    used_ids: set[str] = set()
    tasks: list[tuple[BrollPlacement, Path, str]] = [
        (placement, local, _unique_id(placement.asset_id, used_ids))
        for placement, local in resolved
    ]
    progress = TaskProgress(output, "broll_apply", len(tasks))
    progress.update(0, "broll_apply_start")
    cancel_event = threading.Event()
    prepared: dict[
        int, tuple[AssetEntry, AssetEntry | None, str | None]
    ] = {}

    probe_cache: dict[str, Any] = {}
    probe_lock = threading.Lock()

    def _run_one(
        task_index: int,
        placement: BrollPlacement,
        local: Path,
        asset_id: str,
    ) -> tuple[AssetEntry, AssetEntry | None, str | None]:
        return _prepare_single_placement(
            task_index,
            placement,
            local,
            asset_id=asset_id,
            profile=profile,
            prepared_dir=prepared_dir,
            default_fit_mode=default_fit_mode,
            background_image_path=background_image_path,
            output=output,
            cancel_event=cancel_event,
            progress=progress,
            probe_cache=probe_cache,
            probe_lock=probe_lock,
        )

    if len(tasks) <= 1:
        for task_index, (placement, local, asset_id) in enumerate(tasks):
            prepared[task_index] = _run_one(
                task_index, placement, local, asset_id
            )
    else:
        errors: dict[int, BaseException] = {}
        with ThreadPoolExecutor(
            max_workers=min(3, len(tasks))
        ) as executor:
            futures = {
                executor.submit(
                    _run_one,
                    task_index,
                    placement,
                    local,
                    asset_id,
                ): task_index
                for task_index, (placement, local, asset_id) in enumerate(
                    tasks
                )
            }
            for future in as_completed(futures):
                task_index = futures[future]
                if future.cancelled():
                    continue
                try:
                    prepared[task_index] = future.result()
                except RuntimeError as exc:
                    if str(exc) == "broll_prepare_cancelled":
                        continue
                    errors[task_index] = exc
                    cancel_event.set()
                    for pending in futures:
                        pending.cancel()
                except BaseException as exc:  # noqa: BLE001 - re-raised below
                    errors[task_index] = exc
                    cancel_event.set()
                    for pending in futures:
                        pending.cancel()
        if errors:
            raise errors[min(errors)]
    progress.done("broll_apply_done")
    for task_index, (placement, local, asset_id) in enumerate(tasks):
        entry, bg_entry, upscaled_warning = prepared[task_index]
        if upscaled_warning is not None:
            warnings.append(upscaled_warning)
        anchor_word = placement.anchor_word
        anchor_word_sec = placement.anchor_word_sec
        auto_anchored = False
        if (
            transcript is not None
            and not anchor_word
            and not placement.anchor_phrase
            and anchor_word_sec is None
        ):
            for sentence in transcript.sentences:
                if not (
                    (
                        sentence.edited_start_sec
                        <= placement.start_sec
                        < sentence.edited_end_sec
                    )
                    or (
                        sentence.edited_start_sec < placement.end_sec
                        and sentence.edited_end_sec > placement.start_sec
                    )
                ):
                    continue
                picked = _pick_anchor_word(
                    sentence,
                    window=(
                        float(placement.start_sec),
                        float(placement.end_sec),
                    ),
                )
                if picked is not None:
                    anchor_word = picked.word
                    anchor_word_sec = min(
                        max(
                            float(picked.edited_start_sec),
                            float(placement.start_sec),
                        ),
                        float(placement.end_sec),
                    )
                    auto_anchored = True
                    break
        covered_text = placement.covered_text
        if not covered_text and transcript is not None:
            covered_text = " ".join(
                word.word
                for sentence in transcript.sentences
                for word in sentence.words
                if word.edited_start_sec < placement.end_sec
                and word.edited_end_sec > placement.start_sec
            )
        has_anchor = bool(
            anchor_word or placement.anchor_phrase
        ) or anchor_word_sec is not None
        if not has_anchor:
            lead_actual = 0.0
        elif anchor_word_sec is not None:
            raw_lead = max(
                0.0,
                float(anchor_word_sec) - float(placement.start_sec),
            )
            if auto_anchored:
                raw_lead = min(MAX_ANCHOR_LEAD_SEC, raw_lead)
            lead_actual = round(raw_lead, 3)
        else:
            lead_actual = round(
                max(
                    0.0,
                    min(
                        MAX_ANCHOR_LEAD_SEC,
                        float(placement.anchor_lead_sec),
                    ),
                ),
                3,
            )
        resolved_meta: dict[str, object] = {
            "motion": placement.motion,
            "fit_mode": str(
                entry.meta.get("fit_mode") or "cover"
            ),
            "candidate_id": str(placement.candidate_id or ""),
            "anchor_word": str(anchor_word or ""),
            "anchor_word_sec": (
                float(anchor_word_sec)
                if anchor_word_sec is not None
                else None
            ),
            "anchor_lead_sec": lead_actual,
        }
        entry = entry.model_copy(
            update={"meta": {**entry.meta, **resolved_meta}}
        )
        if bg_entry is not None:
            bg_entry = bg_entry.model_copy(
                update={
                    "meta": {
                        **bg_entry.meta,
                        **resolved_meta,
                        "fit_mode": str(
                            bg_entry.meta.get("fit_mode")
                            or resolved_meta["fit_mode"]
                        ),
                    }
                }
            )
            assets.append(bg_entry)
        assets.append(entry)
        alternatives = placement.alternatives or _catalog_alternatives(
            placement, catalog
        )
        review_items.append(
            ReviewItem(
                asset_id=asset_id,
                kind=placement.kind,
                local_path=entry.path,
                start_sec=placement.start_sec,
                end_sec=placement.end_sec,
                spoken_context=placement.spoken_context
                or _spoken_context_for(transcript, placement.start_sec),
                title=placement.title or local.stem,
                note=f"motion={placement.motion}",
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
                motion=placement.motion,
                candidate_id=placement.candidate_id,
                anchor_word=anchor_word,
                anchor_word_sec=anchor_word_sec,
                covered_text=covered_text,
                alternatives=alternatives,
            )
        )
    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        output,
        job,
        project_name=project_name,
        stage="broll",
    )
    if project_name:
        stage_path = None
    applied_video_paths: list[str] = []
    for asset in assets:
        if asset.kind != "video" or not asset.approved:
            continue
        raw_asset_path = Path(asset.path).expanduser()
        if not raw_asset_path.is_absolute():
            raw_asset_path = output / raw_asset_path
        if not raw_asset_path.is_file():
            continue
        resolved_path = str(raw_asset_path.resolve())
        if resolved_path not in applied_video_paths:
            applied_video_paths.append(resolved_path)
    manifest = StageManifest(
        stage="broll",
        base_video=job.base_video or job.source_video,
        assets=assets,
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={"applied_video_paths": applied_video_paths},
    )
    manifest_path = (
        _layout.manifests_dir / "broll.json"
        if _layout is not None
        else output / "manifests" / "broll.json"
    )
    upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
        kdenlive_path=kdenlive_path,
    )
    compile_envelope_kdenlive(job_path, kdenlive_path)
    if stage_path is not None:
        stage_path.parent.mkdir(parents=True, exist_ok=True)
        copy_kdenlive_with_sidecar(kdenlive_path, stage_path)
    try:
        record_stage_metric(
            output,
            "broll",
            time.perf_counter() - _apply_started,
            {"placement_count": len(assets)},
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    review_path: Path | None = None
    if generate_review_html:
        review_path = build_review_html(
            output,
            review_items,
            output_name=(
                "_dados/revisao/review_broll.html"
                if _layout is not None
                else "review_broll.html"
            ),
            title="vf-broll — Revisão de B-roll",
        )
    return BrollApplyResult(
        output_dir=str(output.resolve()),
        kdenlive_path=str(kdenlive_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        review_html_path=(
            str(review_path.resolve()) if review_path is not None else ""
        ),
        job_state_path=str(job_path.resolve()),
        placement_count=len(assets),
        approved_count=sum(1 for asset in assets if asset.approved),
        warnings=warnings,
        duplicate_sources=duplicate_sources,
        applied_video_paths=applied_video_paths,
    )


def _placements_from_manifest(
    manifest: StageManifest,
    catalog: dict[str, dict[str, Any]],
    profile: KdenliveProfile,
) -> list[BrollPlacement]:
    """Rebuild placements from persisted broll manifest assets."""
    fps = profile.fps_num / max(1, profile.fps_den)
    by_local: dict[str, str] = {}
    by_source: dict[str, str] = {}
    for candidate_id, entry in catalog.items():
        local = str(entry.get("local_path") or "")
        if local:
            by_local[local] = candidate_id
        source_url = str(entry.get("source_url") or "")
        if source_url:
            by_source.setdefault(source_url, candidate_id)
    asset_ids = {asset.asset_id for asset in manifest.assets}
    placements: list[BrollPlacement] = []
    for asset in manifest.assets:
        if asset.asset_id.endswith("_bg") and (
            asset.asset_id[:-3] in asset_ids
        ):
            continue
        meta = asset.meta or {}
        motion = str(meta.get("motion") or "zoom_in")
        if motion not in {
            "zoom_in",
            "zoom_out",
            "pan_left",
            "pan_right",
            "tilt_up",
            "tilt_down",
            "diagonal_kb",
            "slide_in_right",
            "slide_in_bottom",
            "static",
        }:
            motion = "zoom_in"
        transition = str(meta.get("transition") or "auto")
        if transition not in {"auto", "fade", "cut"}:
            transition = "auto"
        candidate_id = (
            by_local.get(asset.path)
            or by_source.get(asset.source_url or "", "")
            or ""
        )
        placements.append(
            BrollPlacement(
                asset_id=asset.asset_id,
                candidate_id=candidate_id,
                local_path=asset.path,
                kind="image" if asset.kind == "image" else "video",
                start_sec=float(asset.start_sec),
                end_sec=float(asset.end_sec),
                motion=motion,  # type: ignore[arg-type]
                fade_in_sec=(
                    int(meta.get("video_fade_in_frames") or 0) / fps
                ),
                fade_out_sec=(
                    int(meta.get("video_fade_out_frames") or 0) / fps
                ),
                transition=transition,  # type: ignore[arg-type]
                z_hint=int(asset.z_hint),
                approved=bool(asset.approved),
                provider=asset.provider,
                creator=asset.creator,
                license=asset.license,
                license_version=asset.license_version,
                source_url=asset.source_url,
            )
        )
    return placements


def apply_broll_review_overrides(
    job_state_path: Path | str,
    overrides_path: Path | str,
    output_dir: Path | str,
    *,
    theme: str = "",
    compile_kdenlive: bool = True,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply review overrides in one step (compile+validate+dash).

    Reads the persisted ``manifests/broll.json`` items, applies the
    ``review_overrides.json`` diff (candidate/local swap, approved,
    motion, window), re-runs the apply, validates the final project
    (refreshing ``CREDITS.md``) and regenerates the dashboard.
    """
    _ = theme
    _ = compile_kdenlive
    job_path = Path(job_state_path).expanduser().resolve()
    job = read_json_model(job_path, JobState)
    raw_manifest = (job.manifests or {}).get("broll")
    if not raw_manifest:
        raise FileNotFoundError("broll_manifest_missing")
    manifest_path = _resolve_path(job_path.parent, raw_manifest)
    if not manifest_path.is_file():
        raise FileNotFoundError("broll_manifest_missing")
    manifest = read_json_model(manifest_path, StageManifest)
    output = Path(output_dir)
    base = _load_base_timeline(job, job_path)
    catalog = _load_broll_catalogs(output, job_path)
    placements = _placements_from_manifest(
        manifest, catalog, base.profile
    )
    overridden = _apply_review_overrides(
        placements, Path(overrides_path)
    )
    result = apply_broll_project(
        output_dir=output,
        placements=overridden,
        job_state_path=job_path,
    )
    downstream_refresh: dict[str, Any] | None = None
    result_job_path = Path(result.job_state_path)
    try:
        updated_job = read_json_model(result_job_path, JobState)
    except Exception:  # noqa: BLE001 - stale marking is best-effort
        updated_job = None
    if updated_job is not None:
        newly_stale = [
            stage
            for stage in ("audio", "captions")
            if stage in (updated_job.manifests or {})
        ]
        merged_stale = list(
            dict.fromkeys(
                [*(updated_job.stale_stages or []), *newly_stale]
            )
        )
        if merged_stale != list(updated_job.stale_stages or []):
            write_json_atomic(
                result_job_path,
                updated_job.model_copy(
                    update={"stale_stages": merged_stale}
                ),
            )
    if refresh_downstream:
        downstream_refresh = refresh_downstream_stages(
            result_job_path
        )
    validation = validate_final_project(
        Path(result.kdenlive_path), Path(result.job_state_path)
    )
    dashboard = build_project_dashboard_html(
        output, job_state_path=Path(result.job_state_path)
    )
    return {
        "ok": True,
        "kdenlive_path": result.kdenlive_path,
        "credits_path": str(
            validation.get("credits_path")
            or (output / "CREDITS.md").resolve()
        ),
        "dashboard_path": str(dashboard.resolve()),
        "validation_ok": bool(validation.get("ok")),
        "applied_count": sum(
            1 for placement in overridden if placement.approved
        ),
        "downstream_refresh": downstream_refresh,
    }

def render_broll_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render a B-roll .kdenlive to MP4 explicitly through melt."""
    project = Path(kdenlive_path)
    output = (
        Path(output_mp4_path)
        if output_mp4_path is not None
        else project.with_suffix(".mp4")
    )
    return render_kdenlive_mp4(
        project,
        output,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
````

## File: vf-broll/src/vf_broll/providers.py
````python
"""Free B-roll provider cascade with keyless fallbacks and safe downloads."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import threading
import time
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote
from uuid import uuid4

import httpx
from PIL import Image, UnidentifiedImageError
from vf_core.approved_media import (
    ApprovedSourceMode,
    list_approved_media,
)
from vf_core.env import load_workspace_env
from vf_core.ffmpeg import CoreMediaError, probe_media
from vf_core.transcript import fold_text as _fold
from vf_core.video_cache import (
    is_shared_cache_disabled,
    resolve_shared_media_pool,
)
from vf_core.workspace import SearchCache, resolve_shared_cache_dir

from .models import BrollCandidate
from .slot_selector import _GENERIC_BANNED_FOLDED, _scene_for_folded

USER_AGENT = (
    "VFStudio/2.0 (https://github.com/ticosanjr/vf-studio; "
    "contact@bernardes.ai) httpx"
)
_DEFAULT_MAX_VIDEO_BYTES = 40 * 1024 * 1024
MAX_VIDEO_BYTES = _DEFAULT_MAX_VIDEO_BYTES
MAX_DOWNLOAD_BYTES = _DEFAULT_MAX_VIDEO_BYTES
MAX_VIDEO_DURATION_SEC = 180.0


def _max_video_bytes_limit() -> int:
    if MAX_DOWNLOAD_BYTES != _DEFAULT_MAX_VIDEO_BYTES:
        return int(MAX_DOWNLOAD_BYTES)
    return int(MAX_VIDEO_BYTES)
_UNSAFE_CONTENT_TERMS = (
    "shooting",
    "gunman",
    "murder",
    "homicide",
    "assassination",
    "massacre",
    "terrorist",
    "dead body",
    "corpse",
    "gore",
    "bloodshed",
    "cctv crime",
    "nsfw",
    "porn",
    "xxx",
    "nude",
    "naked",
    "prostitution",
    "red light district",
    "strip club",
    "execution",
    "suicide",
)
ARCHIVE_MAX_VIDEO_BYTES = MAX_VIDEO_BYTES
HTTP_TIMEOUT_SEC = 20.0
MIN_LONG_SIDE = 640
MIN_VIDEO_LONG_SIDE = 960
_SPACE_QUERY_TERMS = (
    "space",
    "nasa",
    "orbit",
    "satellite",
    "mars",
    "moon",
    "planet",
    "galaxy",
    "rocket",
    "astronaut",
    "earth",
    "solar",
    "cosmos",
    "iss",
    "telescope",
)
SearchKind = Literal["any", "video", "image"]
Orientation = Literal["landscape", "portrait", "any"]

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_OPENVERSE_LICENSES = ("cc0", "pdm", "by", "by-sa")
_WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS = (0.4, 1.2)
_RATE_LIMIT_THRESHOLD = 3
_MAX_BATCH_WARNINGS = 25


class _RateLimitBreaker:
    """Per-batch circuit breaker: opens after 3 HTTP 429 per provider."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}
        self._open: set[str] = set()

    def is_open(self, provider: str) -> bool:
        with self._lock:
            return provider in self._open

    def record_rate_limit(self, provider: str) -> bool:
        """Count one 429 failure; True only on the transition to open."""
        with self._lock:
            if provider in self._open:
                return False
            self._counts[provider] = self._counts.get(provider, 0) + 1
            if self._counts[provider] >= _RATE_LIMIT_THRESHOLD:
                self._open.add(provider)
                return True
            return False


def _is_rate_limit_error(exc: BaseException) -> bool:
    response = getattr(exc, "response", None)
    return bool(
        isinstance(exc, httpx.HTTPStatusError)
        and response is not None
        and response.status_code == 429
    )


def _cap_batch_warnings(warnings: Sequence[str]) -> list[str]:
    """Deduplicate (order-preserving) and cap batch warnings at 25."""
    unique = list(dict.fromkeys(warnings))
    if len(unique) <= _MAX_BATCH_WARNINGS:
        return unique
    return unique[: _MAX_BATCH_WARNINGS - 1] + [
        "warnings_truncated_count"
    ]


def providers_status() -> dict[str, Any]:
    """Report optional API keys and the always-available keyless providers."""
    load_workspace_env()
    return {
        "pexels": {
            "configured": bool(os.environ.get("PEXELS_API_KEY")),
            "requires_key": True,
        },
        "pixabay": {
            "configured": bool(os.environ.get("PIXABAY_API_KEY")),
            "requires_key": True,
        },
        "openverse": {
            "configured": True,
            "requires_key": False,
        },
        "wikimedia": {
            "configured": True,
            "requires_key": False,
        },
        "archive": {
            "configured": True,
            "requires_key": False,
        },
        "nasa": {
            "configured": True,
            "requires_key": False,
        },
        "unsplash": {
            "configured": bool(os.environ.get("UNSPLASH_ACCESS_KEY")),
            "requires_key": True,
        },
        "coverr": {
            "configured": bool(os.environ.get("COVERR_API_KEY")),
            "requires_key": True,
        },
    }


def _build_client(
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client:
    return httpx.Client(
        headers={
            "User-Agent": USER_AGENT,
            "Api-User-Agent": USER_AGENT,
        },
        timeout=HTTP_TIMEOUT_SEC,
        follow_redirects=True,
        transport=transport,
    )


def _request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retry_delays: Sequence[float] | None = None,
    timeout: float | None = None,
) -> httpx.Response:
    delays = list(RETRY_DELAYS if retry_delays is None else retry_delays)
    while True:
        try:
            request_kwargs: dict[str, Any] = {
                "params": params,
                "headers": headers,
            }
            if timeout is not None:
                request_kwargs["timeout"] = timeout
            response = client.get(url, **request_kwargs)
        except httpx.TimeoutException:
            if not delays:
                raise
            time.sleep(delays.pop(0))
            continue
        if response.status_code in RETRY_STATUS_CODES and delays:
            time.sleep(delays.pop(0))
            continue
        return response


def _get_json(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retry_delays: Sequence[float] | None = None,
) -> Any:
    response = _request_with_retry(
        client,
        url,
        params=params,
        headers=headers,
        retry_delays=retry_delays,
    )
    response.raise_for_status()
    return response.json()


def _orientation_matches(
    width: int,
    height: int,
    orientation: Orientation,
) -> bool:
    if orientation == "any" or width <= 0 or height <= 0:
        return True
    if orientation == "landscape":
        return width >= height
    return height > width


def _safe_stem(value: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-_")
    return (stem or "broll")[:60]


def _clean_source_url(value: object) -> str:
    """Drop truncated/malformed source URLs instead of propagating them."""
    text = str(value or "").strip()
    if not text or "..." in text:
        return ""
    if any(character.isspace() for character in text):
        return ""
    if not text.startswith(("http://", "https://")):
        return ""
    return text


def _fold_tokens(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(
        character
        for character in folded
        if not unicodedata.combining(character)
    )
    return [
        token
        for token in re.findall(r"[a-z0-9]+", folded)
        if len(token) >= 3
    ]


_NEGATIVE_MISMATCH_TERMS: dict[str, tuple[str, ...]] = {
    "developer": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "programmer": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "programming": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "coding": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "code": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "typing": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "laptop": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "software": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "computer": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "monitor": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "keyboard": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "interface": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "workspace": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "website": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "browser": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
    "data": (
        "axe",
        "woodworking",
        "carpenter",
        "carpentry",
        "saw",
        "lumber",
        "timber",
        "furniture",
        "welding",
        "farming",
        "tractor",
        "cooking",
    ),
}


def _negative_mismatch_hits(query: str, title: str) -> list[str]:
    """Title terms that contradict the query domain (negative filter)."""
    query_tokens = set(_fold_tokens(query))
    if not query_tokens:
        return []
    negative: set[str] = set()
    for domain, terms in _NEGATIVE_MISMATCH_TERMS.items():
        if domain in query_tokens:
            negative.update(_fold_tokens(" ".join(terms)))
    if not negative:
        return []
    title_tokens = set(_fold_tokens(title))
    return sorted(negative & title_tokens)


def _relevance_score(query: str, title: str) -> float:
    query_tokens = set(_fold_tokens(query))
    if not query_tokens:
        return 0.0
    if _negative_mismatch_hits(query, title):
        return 0.0
    title_tokens = set(_fold_tokens(title))
    matched = len(query_tokens & title_tokens)
    return matched / len(query_tokens)


def _resolution_bonus(width: int) -> float:
    """Deterministic image-resolution ranking bonus (tie-break)."""
    if width >= 1920:
        return 3.0
    if width >= 1600:
        return 0.0
    return -1.5


def _license_version_from_text(raw: object) -> str:
    match = re.search(r"(\d+\.\d+)", str(raw or ""))
    return match.group(1) if match else ""


def _split_license_version(label: str) -> tuple[str, str]:
    match = re.match(r"^(.*?)\s+(\d+\.\d+(?:\.\d+)?)$", label.strip())
    if match:
        return match.group(1).strip(), match.group(2)
    return label.strip(), ""


def _clean_creator(raw: object) -> str:
    if isinstance(raw, (list, tuple)):
        raw = ", ".join(str(item) for item in raw if str(item).strip())
    text = re.sub(r"<[^>]+>", " ", str(raw or ""))
    text = " ".join(html.unescape(text).split())
    return text or "Unknown"


def _pexels_candidates(
    client: httpx.Client,
    query: str,
    kind: Literal["video", "image"],
    orientation: Orientation,
    limit: int,
) -> list[BrollCandidate]:
    key = os.environ.get("PEXELS_API_KEY", "")
    if not key:
        return []
    headers = {"Authorization": key}
    params: dict[str, Any] = {"query": query, "per_page": max(1, limit)}
    if orientation != "any":
        params["orientation"] = orientation
    if kind == "video":
        payload = _get_json(
            client,
            "https://api.pexels.com/videos/search",
            params=params,
            headers=headers,
        )
        candidates: list[BrollCandidate] = []
        for item in (payload.get("videos") or [])[:limit]:
            files = [
                entry
                for entry in item.get("video_files") or []
                if entry.get("link")
            ]
            if not files:
                continue
            chosen = max(
                files,
                key=lambda entry: (
                    entry.get("width") or 0,
                    entry.get("height") or 0,
                ),
            )
            user = item.get("user") or {}
            candidates.append(
                BrollCandidate(
                    candidate_id=f"pexels-video-{item.get('id')}",
                    kind="video",
                    provider="pexels",
                    title=f"Pexels video {item.get('id')}",
                    creator=str(user.get("name") or "") if isinstance(user, dict) else "",
                    license="Pexels License",
                    source_url=_clean_source_url(item.get("url")),
                    download_url=str(chosen["link"]),
                    width=int(chosen.get("width") or 0),
                    height=int(chosen.get("height") or 0),
                    duration_sec=float(item.get("duration") or 0.0),
                    query=query,
                )
            )
        return candidates
    payload = _get_json(
        client,
        "https://api.pexels.com/v1/search",
        params=params,
        headers=headers,
    )
    candidates = []
    for item in (payload.get("photos") or [])[:limit]:
        source = item.get("src") or {}
        url = (
            source.get("original")
            or source.get("large2x")
            or source.get("large")
        )
        if not url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"pexels-image-{item.get('id')}",
                kind="image",
                provider="pexels",
                title=str(item.get("alt") or f"Pexels photo {item.get('id')}"),
                creator=str(item.get("photographer") or ""),
                license="Pexels License",
                source_url=_clean_source_url(item.get("url")),
                download_url=str(url),
                width=int(item.get("width") or 0),
                height=int(item.get("height") or 0),
                query=query,
            )
        )
    return candidates


def _pixabay_stream_size(entry: dict[str, Any]) -> int:
    raw = entry.get("size")
    try:
        return int(raw) if raw not in (None, "") else 0
    except (TypeError, ValueError):
        return 0


def _pixabay_stream_fits(entry: dict[str, Any]) -> bool:
    if not entry.get("url"):
        return False
    size = _pixabay_stream_size(entry)
    return size <= _max_video_bytes_limit()


def _pixabay_medium_dims_ok(entry: dict[str, Any]) -> bool:
    try:
        width = int(entry.get("width") or 0)
        height = int(entry.get("height") or 0)
    except (TypeError, ValueError):
        return False
    return width >= 1280 and height >= 720


def _pixabay_video_stream(
    videos: Any,
) -> dict[str, Any] | None:
    if not isinstance(videos, dict):
        return None
    large = videos.get("large")
    medium = videos.get("medium")
    large = large if isinstance(large, dict) else {}
    medium = medium if isinstance(medium, dict) else {}
    if large.get("url"):
        if _pixabay_stream_fits(large):
            return large
        if medium.get("url") and _pixabay_medium_dims_ok(medium):
            return medium
    for name in ("large", "medium", "small", "tiny"):
        entry = videos.get(name)
        if not isinstance(entry, dict) or not entry.get("url"):
            continue
        if name == "large" and not _pixabay_stream_fits(entry):
            continue
        if name == "medium" and not _pixabay_medium_dims_ok(entry):
            continue
        if _pixabay_stream_fits(entry):
            return entry
    for name in ("medium", "large"):
        entry = videos.get(name)
        if isinstance(entry, dict) and entry.get("url"):
            return entry
    return None


def _pixabay_candidates(
    client: httpx.Client,
    query: str,
    kind: Literal["video", "image"],
    orientation: Orientation,
    limit: int,
    *,
    allow_ai_generated: bool = False,
) -> list[BrollCandidate]:
    key = os.environ.get("PIXABAY_API_KEY", "")
    if not key:
        return []
    per_page = max(1, min(limit, 200))
    if kind == "video":
        payload = _get_json(
            client,
            "https://pixabay.com/api/videos/",
            params={
                "key": key,
                "q": query,
                "per_page": per_page,
                "safesearch": "true",
            },
        )
        candidates: list[BrollCandidate] = []
        for item in (payload.get("hits") or [])[:limit]:
            if not allow_ai_generated and _is_ai_generated_item(
                item,
                str(item.get("tags") or ""),
                item.get("tags"),
            ):
                continue
            chosen = _pixabay_video_stream(item.get("videos"))
            if chosen is None:
                continue
            candidates.append(
                BrollCandidate(
                    candidate_id=f"pixabay-video-{item.get('id')}",
                    kind="video",
                    provider="pixabay",
                    title=str(item.get("tags") or f"Pixabay video {item.get('id')}"),
                    creator=str(item.get("user") or ""),
                    license="Pixabay License",
                    source_url=_clean_source_url(item.get("pageURL")),
                    download_url=str(chosen["url"]),
                    width=int(chosen.get("width") or 0),
                    height=int(chosen.get("height") or 0),
                    duration_sec=float(item.get("duration") or 0.0),
                    query=query,
                )
            )
        return candidates
    params: dict[str, Any] = {
        "key": key,
        "q": query,
        "image_type": "photo",
        "per_page": per_page,
        "safesearch": "true",
    }
    if orientation == "landscape":
        params["orientation"] = "horizontal"
    elif orientation == "portrait":
        params["orientation"] = "vertical"
    payload = _get_json(
        client,
        "https://pixabay.com/api/",
        params=params,
    )
    candidates = []
    for item in (payload.get("hits") or [])[:limit]:
        if not allow_ai_generated and _is_ai_generated_item(
            item,
            str(item.get("tags") or ""),
            item.get("tags"),
        ):
            continue
        url = (
            item.get("fullHDURL")
            or item.get("imageURL")
            or item.get("largeImageURL")
        )
        if not url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"pixabay-image-{item.get('id')}",
                kind="image",
                provider="pixabay",
                title=str(item.get("tags") or f"Pixabay image {item.get('id')}"),
                creator=str(item.get("user") or ""),
                license="Pixabay License",
                source_url=_clean_source_url(item.get("pageURL")),
                download_url=str(url),
                width=int(item.get("imageWidth") or 0),
                height=int(item.get("imageHeight") or 0),
                query=query,
            )
        )
    return candidates


def _openverse_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
) -> list[BrollCandidate]:
    payload = _get_json(
        client,
        "https://api.openverse.org/v1/images/",
        params={
            "q": query,
            "license": ",".join(_OPENVERSE_LICENSES),
            "page_size": max(1, limit),
        },
    )
    candidates: list[BrollCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        license_name = str(item.get("license") or "").lower()
        url = item.get("url")
        if license_name not in _OPENVERSE_LICENSES or not url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"openverse-{item.get('id')}",
                kind="image",
                provider="openverse",
                title=str(item.get("title") or query),
                creator=_clean_creator(item.get("creator")),
                license=license_name.upper(),
                license_version=str(
                    item.get("license_version")
                    or _license_version_from_text(item.get("license"))
                    or ""
                ),
                source_url=_clean_source_url(
                    item.get("foreign_landing_url")
                ),
                download_url=str(url),
                width=int(item.get("width") or 0),
                height=int(item.get("height") or 0),
                query=query,
            )
        )
    return candidates


def _wikimedia_candidates(
    client: httpx.Client,
    query: str,
    kind: Literal["video", "image"],
    limit: int,
) -> list[BrollCandidate]:
    filetype = "video" if kind == "video" else "bitmap"
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:{filetype}",
        "gsrlimit": max(1, limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iilimit": 1,
    }
    info_key = "imageinfo"
    mime_prefix = "video/" if kind == "video" else "image/"
    payload = _get_json(client, _WIKIMEDIA_API, params=params)
    pages = (payload.get("query") or {}).get("pages") or {}
    candidates: list[BrollCandidate] = []
    for page in pages.values():
        infos = page.get(info_key) or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "")
        url = info.get("url")
        if not mime.startswith(mime_prefix) or not url:
            continue
        metadata = info.get("extmetadata") or {}
        license_label, license_version = _split_license_version(
            str(
                (metadata.get("LicenseShortName") or {}).get("value")
                or "Wikimedia Commons"
            )
        )
        candidates.append(
            BrollCandidate(
                candidate_id=f"wikimedia-{page.get('pageid')}",
                kind=kind,
                provider="wikimedia",
                title=str(page.get("title") or query),
                creator=_clean_creator(
                    (metadata.get("Artist") or {}).get("value")
                    or (metadata.get("Credit") or {}).get("value")
                    or (metadata.get("Attribution") or {}).get("value")
                ),
                license=license_label,
                license_version=license_version,
                source_url=_clean_source_url(info.get("descriptionurl")),
                download_url=str(url),
                width=int(info.get("width") or 0),
                height=int(info.get("height") or 0),
                duration_sec=float(info.get("duration") or 0.0),
                query=query,
            )
        )
    return candidates


def _parse_ia_duration(raw: object) -> float:
    if isinstance(raw, bool) or raw is None:
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return 0.0
    if ":" in text:
        total = 0.0
        for part in text.split(":"):
            try:
                total = total * 60.0 + float(part)
            except ValueError:
                return 0.0
        return total
    try:
        return float(text)
    except ValueError:
        return 0.0


def _archive_license_label(raw: object) -> str | None:
    text = " ".join(str(raw or "").upper().split())
    if not text:
        return None
    if "NC" in text or "ND" in text:
        return None
    if (
        "PUBLICDOMAIN" in text
        or "PUBLIC DOMAIN" in text
        or "/ZERO/" in text
        or "CC0" in text
    ):
        return "CC0"
    if "CC-BY-SA" in text or "CC BY-SA" in text or text == "BY-SA":
        return "CC-BY-SA"
    if "CC-BY" in text or "CC BY" in text or text == "BY":
        return "CC-BY"
    return None


def _archive_video_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
) -> list[BrollCandidate]:
    payload = _get_json(
        client,
        "https://archive.org/advancedsearch.php",
        params={
            "q": f"{query} AND mediatype:video",
            "fl[]": ["identifier", "title", "license", "duration"],
            "rows": max(1, limit),
            "page": "1",
            "output": "json",
        },
    )
    docs = ((payload.get("response") or {}).get("docs") or [])[:limit]
    candidates: list[BrollCandidate] = []
    for doc in docs:
        identifier = str(doc.get("identifier") or "")
        if not identifier:
            continue
        metadata_payload = _get_json(
            client,
            f"https://archive.org/metadata/{quote(identifier, safe='')}",
        )
        metadata = metadata_payload.get("metadata") or {}
        license_label = _archive_license_label(
            metadata.get("license") or doc.get("license")
        )
        if license_label is None:
            continue
        files = metadata_payload.get("files") or []

        def _mp4_size(entry: dict[str, Any]) -> int:
            try:
                return int(entry.get("size") or 0)
            except (TypeError, ValueError):
                return 0

        mp4_files = [
            entry
            for entry in files
            if str(entry.get("name") or "")
            .lower()
            .endswith(".mp4")
            and _mp4_size(entry) <= ARCHIVE_MAX_VIDEO_BYTES
        ]
        if not mp4_files:
            continue
        chosen = max(mp4_files, key=_mp4_size)
        filename = str(chosen.get("name") or "")
        if not filename:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"archive-{identifier}",
                kind="video",
                provider="archive",
                title=str(
                    metadata.get("title") or doc.get("title") or query
                ),
                creator=_clean_creator(
                    metadata.get("creator") or doc.get("creator")
                ),
                license=license_label,
                license_version=_license_version_from_text(
                    metadata.get("license") or doc.get("license")
                ),
                source_url=(
                    "https://archive.org/details/"
                    f"{quote(identifier, safe='')}"
                ),
                download_url=(
                    "https://archive.org/download/"
                    f"{quote(identifier, safe='')}/{quote(filename, safe='')}"
                ),
                duration_sec=_parse_ia_duration(
                    metadata.get("duration") or doc.get("duration")
                ),
                query=query,
            )
        )
    return candidates


def _nasa_video_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
) -> list[BrollCandidate]:
    payload = _get_json(
        client,
        "https://images-api.nasa.gov/search",
        params={
            "q": query,
            "media_type": "video",
            "page_size": max(1, limit),
        },
    )
    items = ((payload.get("collection") or {}).get("items") or [])[:limit]
    candidates: list[BrollCandidate] = []
    for item in items:
        data_list = item.get("data") or []
        if not data_list:
            continue
        data = data_list[0]
        if str(data.get("media_type") or "video") != "video":
            continue
        nasa_id = str(data.get("nasa_id") or "")
        collection_url = str(item.get("href") or "")
        download_url = ""
        if collection_url.lower().endswith(".mp4"):
            download_url = collection_url
        elif collection_url:
            listing = _get_json(client, collection_url)
            urls = (
                [entry for entry in listing if isinstance(entry, str)]
                if isinstance(listing, list)
                else []
            )
            mp4_urls = [
                url for url in urls if url.lower().endswith(".mp4")
            ]
            preferred = [
                url for url in mp4_urls if "orig" in url.lower()
            ]
            chosen_pool = preferred or mp4_urls
            if chosen_pool:
                download_url = chosen_pool[0]
        if not download_url:
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=f"nasa-{nasa_id or len(candidates)}",
                kind="video",
                provider="nasa",
                title=str(data.get("title") or query),
                creator=str(data.get("creator") or ""),
                license="Public Domain",
                source_url=(
                    f"https://images.nasa.gov/details/{quote(nasa_id, safe='')}"
                    if nasa_id
                    else collection_url
                ),
                download_url=download_url,
                duration_sec=0.0,
                query=query,
            )
        )
    return candidates


def _local_candidates(
    query: str,
    kind: Literal["video", "image"],
    orientation: Orientation,
    limit: int,
    local_media_dir: Path | str | None,
    warnings_out: list[str] | None = None,
) -> list[BrollCandidate]:
    if not local_media_dir:
        return []
    root = Path(local_media_dir).expanduser()
    if not root.is_dir():
        return []
    extensions = VIDEO_EXTENSIONS if kind == "video" else IMAGE_EXTENSIONS
    candidates: list[BrollCandidate] = []
    for path in sorted(root.iterdir()):
        if len(candidates) >= limit:
            break
        if not path.is_file() or path.suffix.lower() not in extensions:
            continue
        rotation = 0
        try:
            if kind == "video":
                probe = probe_media(path)
                if not probe.has_video or probe.duration_sec <= 0:
                    continue
                width, height = _display_dims(probe)
                rotation = int(getattr(probe, "rotation", 0) or 0)
                duration = probe.duration_sec
            else:
                with Image.open(path) as image:
                    image.load()
                    width, height = image.size
                duration = 0.0
        except (CoreMediaError, OSError, UnidentifiedImageError):
            continue
        if max(width, height) < MIN_LONG_SIDE:
            continue
        if not _orientation_matches(width, height, orientation):
            if (
                kind == "video"
                and rotation in (90, 270)
                and warnings_out is not None
            ):
                _warning = (
                    "broll_video_rotated_orientation_mismatch:"
                    + _safe_stem(f"local-{path.stem}")
                )
                if _warning not in warnings_out:
                    warnings_out.append(_warning)
            continue
        candidates.append(
            BrollCandidate(
                candidate_id=_safe_stem(f"local-{path.stem}"),
                kind=kind,
                provider="local",
                title=path.stem,
                license="local",
                source_url=str(path),
                download_url=str(path),
                local_path=str(path.resolve()),
                width=width,
                height=height,
                duration_sec=duration,
                query=query,
            )
        )
    return candidates


def _validate_image_file(
    path: Path,
    min_long_side: int,
) -> tuple[int, int]:
    try:
        with Image.open(path) as image:
            image.load()
            width, height = image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid_image_asset") from exc
    if max(width, height) < min_long_side:
        raise ValueError("asset_below_min_resolution")
    return width, height


def _display_dims(probe: Any) -> tuple[int, int]:
    """Physical display dimensions (post-rotation metadata)."""
    return (
        int(getattr(probe, "display_width", 0) or probe.width),
        int(getattr(probe, "display_height", 0) or probe.height),
    )


def _validate_video_file(
    path: Path,
    min_long_side: int,
    orientation: Orientation = "any",
) -> tuple[int, int, float]:
    try:
        probe = probe_media(path)
    except CoreMediaError as exc:
        raise ValueError("invalid_video_asset") from exc
    if not probe.has_video or probe.duration_sec <= 0:
        raise ValueError("invalid_video_asset")
    width, height = _display_dims(probe)
    if max(width, height) < max(
        min_long_side, MIN_VIDEO_LONG_SIDE
    ):
        raise ValueError("asset_below_min_resolution")
    if (
        int(getattr(probe, "rotation", 0) or 0) in (90, 270)
        and not _orientation_matches(width, height, orientation)
    ):
        raise ValueError("broll_video_rotated_orientation_mismatch")
    return width, height, probe.duration_sec


def _video_suffix(url: str) -> str:
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    return suffix if suffix in VIDEO_EXTENSIONS else ".mp4"


def _candidate_filename(candidate: BrollCandidate) -> str:
    stem = _safe_stem(candidate.candidate_id)
    if candidate.kind == "image":
        return f"{stem}.png"
    return f"{stem}{_video_suffix(candidate.download_url)}"


def _download_with_limit(
    client: httpx.Client,
    url: str,
    dest_tmp: Path,
    *,
    is_video: bool,
) -> int:
    max_video_bytes = _max_video_bytes_limit()
    if is_video:
        try:
            head = client.head(url, timeout=60.0)
        except httpx.HTTPError:
            head = None
        if head is not None and head.status_code < 400:
            length_header = head.headers.get("content-length")
            if length_header is not None:
                try:
                    declared = int(length_header)
                except ValueError:
                    declared = 0
                if declared > max_video_bytes:
                    raise ValueError("broll_video_too_large")
    total = 0
    with client.stream("GET", url, timeout=60.0) as response:
        response.raise_for_status()
        with dest_tmp.open("wb") as handle:
            for chunk in response.iter_bytes():
                if not chunk:
                    continue
                total += len(chunk)
                if is_video and total > max_video_bytes:
                    raise ValueError("broll_video_too_large")
                handle.write(chunk)
    return total


def _shared_downloads_dir(
    output_dir: Path,
    shared_cache_dir: str | Path | None,
) -> Path | None:
    """Shared downloads dir when a shared cache is active."""
    if shared_cache_dir is None and not os.environ.get(
        "VF_STUDIO_CACHE_DIR", ""
    ).strip():
        if is_shared_cache_disabled():
            return None
        return resolve_shared_media_pool("broll")
    return (
        resolve_shared_cache_dir(output_dir, shared_cache_dir)
        / "downloads"
    )


def _cached_download_file(
    downloads_dir: Path | None,
    filename: str,
) -> Path | None:
    if downloads_dir is None:
        return None
    candidate = downloads_dir / filename
    try:
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    except OSError:
        return None
    return None


def _store_in_download_cache(
    downloads_dir: Path | None,
    filename: str,
    prepared: Path,
) -> None:
    if downloads_dir is None:
        return
    downloads_dir.mkdir(parents=True, exist_ok=True)
    dest = downloads_dir / filename
    temporary = downloads_dir / f".{filename}.{uuid4().hex}.tmp"
    try:
        shutil.copyfile(prepared, temporary)
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)


def _validated_candidate(
    candidate: BrollCandidate,
    destination_dir: Path,
    client: httpx.Client,
    *,
    min_long_side: int,
    orientation: Orientation,
    downloads_dir: Path | None = None,
) -> BrollCandidate:
    if candidate.provider == "local":
        local = Path(candidate.local_path or candidate.download_url)
        if not local.is_file():
            raise FileNotFoundError("broll_asset_missing")
        if candidate.kind == "image":
            width, height = _validate_image_file(local, min_long_side)
            duration = candidate.duration_sec
        else:
            width, height, duration = _validate_video_file(
                local,
                min_long_side,
                orientation,
            )
        if not _orientation_matches(width, height, orientation):
            raise ValueError("asset_orientation_mismatch")
        return candidate.model_copy(
            update={
                "local_path": str(local.resolve()),
                "width": width,
                "height": height,
                "duration_sec": duration,
            }
        )
    if not candidate.download_url:
        raise ValueError("missing_download_url")
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / _candidate_filename(candidate)
    temporary = destination.with_name(
        f"{destination.name}.tmp.{uuid4().hex}"
    )
    try:
        cached = _cached_download_file(
            downloads_dir, destination.name
        )
        if cached is not None:
            shutil.copyfile(cached, temporary)
        else:
            _download_with_limit(
                client,
                candidate.download_url,
                temporary,
                is_video=candidate.kind == "video",
            )
        if candidate.kind == "image":
            width, height = _validate_image_file(
                temporary,
                min_long_side,
            )
            if not _orientation_matches(width, height, orientation):
                raise ValueError("asset_orientation_mismatch")
            converted = destination.with_name(
                f"{destination.stem}.tmp.{uuid4().hex}.png"
            )
            try:
                with Image.open(temporary) as image:
                    image.convert("RGB").save(
                        converted,
                        format="PNG",
                    )
                converted.replace(destination)
            finally:
                converted.unlink(missing_ok=True)
            duration = candidate.duration_sec
        else:
            width, height, duration = _validate_video_file(
                temporary,
                min_long_side,
                orientation,
            )
            if duration > MAX_VIDEO_DURATION_SEC:
                raise ValueError("broll_video_too_long")
            if not _orientation_matches(width, height, orientation):
                raise ValueError("asset_orientation_mismatch")
            temporary.replace(destination)
        validated = candidate.model_copy(
            update={
                "local_path": str(destination.resolve()),
                "width": width,
                "height": height,
                "duration_sec": duration,
            }
        )
        _store_in_download_cache(
            downloads_dir, destination.name, destination
        )
        return validated
    finally:
        temporary.unlink(missing_ok=True)


def download_candidate(
    candidate: BrollCandidate,
    destination_dir: Path,
    *,
    transport: httpx.BaseTransport | None = None,
    min_long_side: int = MIN_LONG_SIDE,
    orientation: Orientation = "any",
    shared_cache_dir: str | Path | None = None,
) -> BrollCandidate:
    """Download and validate one candidate into ``destination_dir``."""
    dest_dir = Path(destination_dir)
    with _build_client(transport) as client:
        return _validated_candidate(
            candidate,
            dest_dir,
            client,
            min_long_side=min_long_side,
            orientation=orientation,
            downloads_dir=_shared_downloads_dir(
                dest_dir, shared_cache_dir
            ),
        )


def _is_space_query(query: str) -> bool:
    folded = unicodedata.normalize("NFKD", (query or "").casefold())
    folded = "".join(
        character
        for character in folded
        if not unicodedata.combining(character)
    )
    return any(
        re.search(rf"\b{re.escape(term)}\b", folded)
        for term in _SPACE_QUERY_TERMS
    )


def _unsplash_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
) -> list[BrollCandidate]:
    key = os.environ.get("UNSPLASH_ACCESS_KEY", "")
    if not key:
        return []
    payload = _get_json(
        client,
        "https://api.unsplash.com/search/photos",
        params={"query": query, "per_page": max(1, limit)},
        headers={
            "Authorization": f"Client-ID {key}",
            "Accept-Version": "v1",
        },
    )
    candidates: list[BrollCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        if not isinstance(item, dict):
            continue
        urls = item.get("urls") or {}
        download_url = (
            urls.get("raw") or urls.get("full") or urls.get("regular")
        )
        if not download_url:
            continue
        links = item.get("links") or {}
        user = item.get("user") or {}
        candidates.append(
            BrollCandidate(
                candidate_id=f"unsplash-{item.get('id')}",
                kind="image",
                provider="unsplash",
                title=str(
                    item.get("alt_description")
                    or item.get("description")
                    or f"Unsplash photo {item.get('id')}"
                ),
                creator=_clean_creator(
                    user.get("name") if isinstance(user, dict) else ""
                ),
                license="Unsplash",
                attribution_required=True,
                source_url=_clean_source_url(links.get("html")),
                download_url=str(download_url),
                download_location=str(
                    links.get("download_location") or ""
                ),
                width=int(item.get("width") or 0),
                height=int(item.get("height") or 0),
                query=query,
            )
        )
    return candidates


def _coverr_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    allow_ai_generated: bool = False,
) -> tuple[list[BrollCandidate], int]:
    key = os.environ.get("COVERR_API_KEY", "")
    if not key:
        return [], 0
    payload = _get_json(
        client,
        "https://coverr.co/api/videos",
        params={"query": query, "page_size": max(1, limit)},
        headers={"Authorization": f"Bearer {key}"},
    )
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = (
            payload.get("videos")
            or payload.get("results")
            or payload.get("hits")
            or []
        )
    else:
        items = []
    candidates: list[BrollCandidate] = []
    filtered_ai = 0
    for item in list(items)[: max(1, limit) + 50]:
        if not isinstance(item, dict):
            continue
        is_ai = item.get("is_ai") is True or (
            item.get("ai_generated") is True
        )
        if is_ai and not allow_ai_generated:
            filtered_ai += 1
            continue
        download_url = ""
        for field in (
            "download_url",
            "video_url",
            "mp4_url",
            "file_url",
            "url",
        ):
            value = item.get(field)
            if isinstance(value, str) and value.startswith(
                ("http://", "https://")
            ):
                download_url = value
                break
        if not download_url:
            continue
        creator_raw = (
            item.get("creator")
            or item.get("author")
            or (item.get("user") or {}).get("name")
            if isinstance(item.get("user"), dict)
            else item.get("creator") or item.get("author")
        )
        candidates.append(
            BrollCandidate(
                candidate_id=f"coverr-{item.get('id')}",
                kind="video",
                provider="coverr",
                title=str(
                    item.get("title")
                    or item.get("name")
                    or f"Coverr video {item.get('id')}"
                ),
                creator=_clean_creator(creator_raw or "Coverr"),
                license="Coverr",
                attribution_required=True,
                source_url=_clean_source_url(
                    item.get("page_url") or item.get("url")
                ),
                download_url=download_url,
                width=int(item.get("width") or 0),
                height=int(item.get("height") or 0),
                duration_sec=_parse_ia_duration(item.get("duration")),
                query=query,
            )
        )
        if len(candidates) >= limit:
            break
    return candidates, filtered_ai


def _provider_order(
    kind: Literal["video", "image"],
    providers: Sequence[str] | None,
    query: str = "",
) -> list[str]:
    if kind == "image":
        image_allowed = {
            "unsplash",
            "pexels",
            "pixabay",
            "openverse",
            "wikimedia",
            "local",
        }
        image_base = [
            "unsplash",
            "pexels",
            "pixabay",
            "openverse",
            "wikimedia",
            "local",
        ]
        priority = [
            name
            for name, env_name in (
                ("unsplash", "UNSPLASH_ACCESS_KEY"),
                ("pexels", "PEXELS_API_KEY"),
                ("pixabay", "PIXABAY_API_KEY"),
            )
            if os.environ.get(env_name)
        ]
        default = [
            *priority,
            *(
                name
                for name in image_base
                if name not in priority
            ),
        ]
        if providers is None:
            return default
        return [
            name for name in providers if name in image_allowed
        ]
    default = ["pexels", "pixabay"]
    default.extend(
        ["coverr", "wikimedia", "archive", "nasa", "local"]
    )
    if providers is None:
        # Explicit allowlist always wins; without one, NASA only
        # serves space-themed queries.
        if not _is_space_query(query):
            default = [name for name in default if name != "nasa"]
        return default
    allowed = set(default)
    return [name for name in providers if name in allowed]



def _is_unsafe_content(candidate: BrollCandidate) -> bool:
    """True when title/creator/URLs match unsafe-content terms."""
    folded = unicodedata.normalize(
        "NFKD",
        " ".join(
            str(field or "")
            for field in (
                candidate.title,
                candidate.creator,
                candidate.source_url,
                candidate.download_url,
            )
        ).casefold(),
    )
    folded = "".join(
        character
        for character in folded
        if not unicodedata.combining(character)
    )
    return any(
        re.search(rf"\b{re.escape(term)}\b", folded)
        for term in _UNSAFE_CONTENT_TERMS
    )


def _mark_used(
    used_ids: set[str] | None,
    used_lock: threading.Lock | None,
    candidate_id: str,
) -> None:
    if used_ids is None:
        return
    if used_lock is not None:
        with used_lock:
            used_ids.add(candidate_id)
    else:
        used_ids.add(candidate_id)


def _claim_used(
    used_ids: set[str] | None,
    used_lock: threading.Lock | None,
    candidate_id: str,
) -> bool:
    """Atomically claim ``candidate_id``; True when newly claimed."""
    if used_ids is None:
        return True
    if used_lock is not None:
        with used_lock:
            if candidate_id in used_ids:
                return False
            used_ids.add(candidate_id)
            return True
    if candidate_id in used_ids:
        return False
    used_ids.add(candidate_id)
    return True


def _approved_candidates(
    query: str,
    kind: SearchKind,
    orientation: Orientation,
    *,
    approved_dir: str | Path | None,
    search_from: Path,
    warnings_out: list[str] | None = None,
) -> list[BrollCandidate]:
    """Ranked approved-folder candidates (provider="approved")."""
    media_filter = kind if kind in {"video", "image"} else "all"
    files = list_approved_media(
        "broll",
        explicit_dir=approved_dir,
        search_from=search_from,
        media_filter=media_filter,  # type: ignore[arg-type]
    )
    candidates: list[BrollCandidate] = []
    for path in files:
        suffix = path.suffix.lower()
        is_video = suffix in VIDEO_EXTENSIONS
        rotation = 0
        try:
            if is_video:
                probe = probe_media(path)
                if not probe.has_video or probe.duration_sec <= 0:
                    continue
                if probe.duration_sec > MAX_VIDEO_DURATION_SEC:
                    continue
                width, height = _display_dims(probe)
                rotation = int(getattr(probe, "rotation", 0) or 0)
                duration = float(probe.duration_sec)
                cand_kind: Literal["video", "image"] = "video"
            else:
                with Image.open(path) as image:
                    image.load()
                    width, height = image.size
                duration = 0.0
                cand_kind = "image"
        except (CoreMediaError, OSError, UnidentifiedImageError):
            continue
        if max(width, height) < MIN_LONG_SIDE:
            continue
        if not _orientation_matches(width, height, orientation):
            if (
                is_video
                and rotation in (90, 270)
                and warnings_out is not None
            ):
                _warning = (
                    "broll_video_rotated_orientation_mismatch:"
                    + _safe_stem(f"approved-{path.stem}")
                )
                if _warning not in warnings_out:
                    warnings_out.append(_warning)
            continue
        suffix_hash = hashlib.sha1(
            str(path.resolve()).encode("utf-8")
        ).hexdigest()[:6]
        scoring_text = f"{path.parent.name} {path.stem}"
        candidates.append(
            BrollCandidate(
                candidate_id=_safe_stem(
                    f"approved-{path.stem}-{suffix_hash}"
                ),
                kind=cand_kind,
                provider="approved",
                title=path.stem,
                creator="Unknown",
                license="local_curated",
                source_url=str(path.resolve()),
                download_url=str(path.resolve()),
                local_path=str(path.resolve()),
                width=int(width),
                height=int(height),
                duration_sec=duration,
                query=query,
                relevance_score=_relevance_score(query, scoring_text),
            )
        )
    candidates.sort(
        key=lambda item: (-item.relevance_score, item.local_path)
    )
    return candidates


def _persist_catalog(
    output_dir: Path,
    candidates: Sequence[BrollCandidate],
    extra_queries: dict[str, list[str]] | None = None,
) -> None:
    catalog_path = Path(output_dir) / "broll_catalog.json"
    catalog: dict[str, Any] = {}
    if catalog_path.is_file():
        try:
            existing = json.loads(
                catalog_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            existing = None
        if isinstance(existing, dict):
            catalog = existing
    for candidate in candidates:
        if not candidate.local_path:
            continue
        _existing = catalog.get(candidate.candidate_id)
        _queries: list[str] = []
        if isinstance(_existing, dict):
            _prev = _existing.get("queries")
            if isinstance(_prev, list):
                _queries = [str(q) for q in _prev]
            elif _existing.get("query"):
                _queries = [str(_existing["query"])]
        if candidate.query and candidate.query not in _queries:
            _queries.append(candidate.query)
        for _extra_q in (extra_queries or {}).get(
            candidate.candidate_id, []
        ):
            if _extra_q and _extra_q not in _queries:
                _queries.append(_extra_q)
        catalog[candidate.candidate_id] = {
            "queries": _queries,
            "queries_matched": list(_queries),
            "candidate_id": candidate.candidate_id,
            "local_path": candidate.local_path,
            "kind": candidate.kind,
            "title": candidate.title,
            "creator": candidate.creator,
            "license": candidate.license,
            "license_version": candidate.license_version,
            "source_url": candidate.source_url,
            "width": candidate.width,
            "height": candidate.height,
                "duration_sec": candidate.duration_sec,
                "attribution_required": (
                    candidate.attribution_required
                ),
                "download_location": candidate.download_location,
            "provider": candidate.provider,
            "query": candidate.query,
            }
    for _cid, _qs in (extra_queries or {}).items():
        _entry = catalog.get(_cid)
        if not isinstance(_entry, dict):
            continue
        _merged = [str(q) for q in (_entry.get("queries") or [])]
        for _q in _qs:
            if _q and _q not in _merged:
                _merged.append(_q)
        _entry["queries"] = _merged
        _entry["queries_matched"] = list(_merged)
    if not catalog:
        return
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = catalog_path.with_name(
        f".{catalog_path.name}.tmp.{uuid4().hex}"
    )
    try:
        temporary.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(catalog_path)
    finally:
        temporary.unlink(missing_ok=True)


_AI_GENERATED_MARKERS = (
    "ai generated",
    "ai-generated",
    "midjourney",
    "dall-e",
    "dalle",
    "stable diffusion",
    "sora",
    "generative ai",
    "generated by ai",
    "ai art",
)


def is_ai_generated_candidate(candidate: BrollCandidate) -> bool:
    """True for unambiguously AI-generated media (never approved).

    Approved local media is always trusted; detection requires
    explicit phrases/markers, never the bare token ``ai``.
    """
    if candidate.provider == "approved":
        return False
    haystack = " ".join(
        [
            candidate.title or "",
            candidate.creator or "",
            candidate.query or "",
            candidate.source_url or "",
        ]
    ).casefold()
    haystack = haystack.replace("_", " ").replace("-", " ")
    return any(marker in haystack for marker in _AI_GENERATED_MARKERS)


_AI_GENERATED_BOOL_KEYS = (
    "is_ai",
    "ai_generated",
    "isAiGenerated",
    "aiGenerated",
)
_AI_GENERATED_TEXT_RE = re.compile(
    r"\bai[\s_-]?generated\b|midjourney|stable\s+diffusion|"
    r"dall-?e|generative\s+ai",
    re.IGNORECASE,
)


def _is_ai_generated_item(
    raw_payload: dict[str, Any] | None,
    title: str,
    tags: str | list[str] | None = None,
) -> bool:
    """Structural AI-generated check on raw provider payloads.

    True when boolean AI flags are set, ``content_type == "ai"``,
    or title/tags text carries explicit AI-generation markers.
    """
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    for key in _AI_GENERATED_BOOL_KEYS:
        if payload.get(key) is True:
            return True
    if str(payload.get("content_type") or "").casefold() == "ai":
        return True
    if isinstance(tags, list):
        tags_text = " ".join(str(tag) for tag in tags)
    else:
        tags_text = str(tags or "")
    haystack = " ".join(
        [
            str(title or ""),
            tags_text,
            str(payload.get("tags") or ""),
            str(payload.get("title") or ""),
            str(payload.get("alt_description") or ""),
        ]
    )
    return bool(_AI_GENERATED_TEXT_RE.search(haystack))


_GENERIC_SCENE_FALLBACKS: dict[str, str] = {
    "person": "portrait person natural light",
    "people": "crowd walking city street",
    "man": "man working laptop office",
    "woman": "woman smiling portrait sunlight",
    "human": "human hands working tools",
    "thing": "everyday objects wooden table",
    "tech": "technology circuit board macro",
    "technology": "technology circuit board macro",
    "ai": "robotic arm laboratory closeup",
    "data": "data center server room",
    "work": "person working laptop office",
    "business": "business meeting office glass",
    "money": "coins wallet wooden table",
    "world": "earth globe space view",
    "time": "hourglass time passing sand",
    "life": "daily life morning routine",
    "video": "cinema camera filming scene",
    "image": "photography camera lens studio",
    "system": "computer system screens monitoring",
    "pessoa": "portrait person natural light",
    "pessoas": "crowd walking city street",
    "tecnologia": "technology circuit board macro",
    "trabalho": "person working laptop office",
    "dinheiro": "coins wallet wooden table",
    "mundo": "earth globe space view",
    "tempo": "hourglass time passing sand",
}


def _sanitize_visual_query(
    query: str, *, context_text: str = ""
) -> tuple[str, bool]:
    """Expand single generic terms into concrete visual scenes.

    Returns ``(query, expanded)``; only 1-token queries in the
    banned set are rewritten (context keywords win, then the
    per-term fallback scene).
    """
    tokens = _fold_tokens(query)
    if len(tokens) != 1 or tokens[0] not in _GENERIC_BANNED_FOLDED:
        return query, False
    scene = _scene_for_folded(f"{query} {context_text}")
    if scene is None:
        scene = _GENERIC_SCENE_FALLBACKS.get(tokens[0])
    if scene is None:
        return query, False
    return scene, True


def search_broll(
    query: str,
    output_dir: Path,
    *,
    kind: SearchKind = "any",
    orientation: Orientation = "landscape",
    limit: int = 5,
    local_media_dir: Path | str | None = None,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    min_long_side: int = MIN_LONG_SIDE,
    allow_ai_generated: bool = False,
    use_cache: bool = True,
    client: httpx.Client | None = None,
    persist_catalog: bool = True,
    shared_cache_dir: str | Path | None = None,
    rate_limit_state: _RateLimitBreaker | None = None,
    source_mode: ApprovedSourceMode = "auto",
    approved_dir: str | Path | None = None,
    _used_ids: set[str] | None = None,
    _used_lock: threading.Lock | None = None,
    context_text: str = "",
    min_relevance_score: float = 0.18,
    exclude_candidate_ids: Sequence[str] | None = None,
) -> tuple[list[BrollCandidate], list[str]]:
    """Cascade free providers, download valid media and return warnings."""
    load_workspace_env()
    query = query.strip()
    if not query:
        raise ValueError("missing_broll_query")
    query, _generic_expanded = _sanitize_visual_query(
        query, context_text=context_text
    )
    if kind not in {"any", "video", "image"}:
        raise ValueError("invalid_kind")
    if orientation not in {"landscape", "portrait", "any"}:
        raise ValueError("invalid_orientation")
    if limit <= 0:
        return [], []
    kinds: list[Literal["video", "image"]] = (
        ["video", "image"] if kind == "any" else [kind]
    )
    output = Path(output_dir)
    excluded_ids = set(exclude_candidate_ids or [])
    excluded_queries: dict[str, list[str]] = {}
    _warned_excluded: set[str] = set()
    results: list[BrollCandidate] = []
    warnings: list[str] = []
    if _generic_expanded:
        warnings.append("broll_generic_query_expanded")
    if source_mode != "online_only":
        for _cand in _approved_candidates(
            query,
            kind,
            orientation,
            approved_dir=approved_dir,
            search_from=output,
            warnings_out=warnings,
        ):
            if len(results) >= limit:
                break
            if _negative_mismatch_hits(query, _cand.title):
                if "broll_negative_mismatch_filtered" not in warnings:
                    warnings.append("broll_negative_mismatch_filtered")
                continue
            if _cand.candidate_id in excluded_ids:
                continue
            if not _claim_used(
                _used_ids,
                _used_lock,
                f"{_cand.candidate_id}|{_cand.local_path}",
            ):
                continue
            results.append(_cand)
    if source_mode == "approved_only":
        if not results:
            warnings.append("approved_broll_dir_empty")
        if persist_catalog and results:
            _persist_catalog(output, results, excluded_queries)
        return results[:limit], warnings
    if len(results) >= limit:
        if persist_catalog:
            _persist_catalog(output, results[:limit], excluded_queries)
        return results[:limit], warnings
    cache = (
        SearchCache(
            resolve_shared_cache_dir(output, shared_cache_dir),
            ttl_sec=86400.0,
        )
        if use_cache
        else None
    )
    cache_namespace = "broll"
    cache_key = "|".join(
        [
            kind,
            orientation,
            ",".join(providers or []),
            f"ai={allow_ai_generated}",
            f"min={min_long_side}",
            f"limit={limit}",
            f"excl={','.join(sorted(excluded_ids))}",
            f"mode={source_mode}",
            query,
        ]
    )
    if cache is not None:
        cached_items = cache.get(cache_namespace, cache_key)
        if cached_items is not None:
            restored: list[BrollCandidate] = []
            cache_valid = True
            for raw_item in cached_items:
                try:
                    restored_candidate = BrollCandidate.model_validate(
                        raw_item
                    )
                except Exception:  # noqa: BLE001 - stale cache refetches
                    cache_valid = False
                    break
                if not restored_candidate.local_path or not Path(
                    restored_candidate.local_path
                ).is_file():
                    cache_valid = False
                    break
                if restored_candidate.candidate_id in excluded_ids:
                    continue
                _claim_key = (
                    f"{restored_candidate.candidate_id}|"
                    f"{restored_candidate.download_url or restored_candidate.local_path}"
                )
                if not _claim_used(
                    _used_ids, _used_lock, _claim_key
                ):
                    continue
                restored.append(restored_candidate)
            if cache_valid and restored:
                if persist_catalog:
                    _persist_catalog(output, restored[:limit])
                return restored[:limit], []

    def collect(
        effective_query: str,
        current_kind: Literal["video", "image"],
        client: httpx.Client,
    ) -> None:
        order = _provider_order(
            current_kind, providers, query=effective_query
        )
        for provider in order:
            if len(results) >= limit:
                break
            if provider == "local" and not local_media_dir:
                continue
            if rate_limit_state is not None and rate_limit_state.is_open(
                provider
            ):
                continue
            remaining = limit - len(results)
            fetch_limit = min(50, max(remaining * 6, 12))
            try:
                if provider == "local":
                    candidates = _local_candidates(
                        effective_query,
                        current_kind,
                        orientation,
                        remaining,
                        local_media_dir,
                        warnings_out=warnings,
                    )
                elif provider == "pexels":
                    candidates = _pexels_candidates(
                        client,
                        effective_query,
                        current_kind,
                        orientation,
                        fetch_limit,
                    )
                elif provider == "pixabay":
                    candidates = _pixabay_candidates(
                        client,
                        effective_query,
                        current_kind,
                        orientation,
                        fetch_limit,
                        allow_ai_generated=allow_ai_generated,
                    )
                elif provider == "openverse":
                    candidates = _openverse_candidates(
                        client,
                        effective_query,
                        fetch_limit,
                    )
                elif provider == "archive":
                    candidates = _archive_video_candidates(
                        client,
                        effective_query,
                        fetch_limit,
                    )
                elif provider == "unsplash":
                    candidates = _unsplash_candidates(
                        client,
                        effective_query,
                        fetch_limit,
                    )
                elif provider == "coverr":
                    (
                        candidates,
                        filtered_ai,
                    ) = _coverr_candidates(
                        client,
                        effective_query,
                        fetch_limit,
                        allow_ai_generated=allow_ai_generated,
                    )
                    if filtered_ai:
                        warnings.append("coverr_filtered_ai_videos")
                elif provider == "nasa":
                    candidates = _nasa_video_candidates(
                        client,
                        effective_query,
                        fetch_limit,
                    )
                else:
                    candidates = _wikimedia_candidates(
                        client,
                        effective_query,
                        current_kind,
                        fetch_limit,
                    )
            except (
                httpx.HTTPError,
                AttributeError,
                KeyError,
                TypeError,
                ValueError,
            ) as exc:
                warnings.append(
                    f"{provider}: {type(exc).__name__}: {exc}"
                )
                if rate_limit_state is not None and _is_rate_limit_error(
                    exc
                ):
                    if rate_limit_state.record_rate_limit(provider):
                        warnings.append(
                            f"{provider}_rate_limited_circuit_open"
                        )
                continue
            mismatched = [
                candidate
                for candidate in candidates
                if _negative_mismatch_hits(
                    effective_query, candidate.title
                )
            ]
            if mismatched:
                candidates = [
                    candidate
                    for candidate in candidates
                    if not _negative_mismatch_hits(
                        effective_query, candidate.title
                    )
                ]
                if "broll_negative_mismatch_filtered" not in warnings:
                    warnings.append("broll_negative_mismatch_filtered")
            if current_kind == "video":
                kept_videos: list[BrollCandidate] = []
                for candidate in candidates:
                    if candidate.duration_sec > MAX_VIDEO_DURATION_SEC:
                        warnings.append(
                            f"{provider}: broll_video_too_long "
                            f"dropped {candidate.candidate_id}"
                        )
                        continue
                    kept_videos.append(candidate)
                candidates = kept_videos
            if provider != "local":
                candidates = [
                    candidate.model_copy(
                        update={
                            "relevance_score": _relevance_score(
                                effective_query,
                                candidate.title,
                            )
                        }
                    )
                    for candidate in candidates
                ]
                relevant = [
                    candidate
                    for candidate in candidates
                    if candidate.relevance_score > 0
                ]
                if relevant:
                    for dropped in candidates:
                        if dropped.relevance_score <= 0:
                            warnings.append(
                                f"{provider}: low_relevance_match "
                                f"dropped {dropped.candidate_id}"
                            )
                    candidates = sorted(
                        relevant,
                        key=lambda item: -item.relevance_score,
                    )
                _specific_tokens = [
                    token
                    for token in _fold_tokens(effective_query)
                    if token not in _GENERIC_BANNED_FOLDED
                ]
                if len(_specific_tokens) >= 2 and min_relevance_score > 0:
                    def _passes_relevance(
                        candidate: BrollCandidate,
                        _tokens: tuple[str, ...] = tuple(
                            _specific_tokens
                        ),
                        _min: float = float(min_relevance_score),
                    ) -> bool:
                        if candidate.relevance_score >= _min:
                            return True
                        folded_title = _fold(candidate.title or "")
                        return any(
                            token in folded_title
                            for token in _tokens
                        )

                    kept = [
                        candidate
                        for candidate in candidates
                        if _passes_relevance(candidate)
                    ]
                    if len(kept) < len(candidates):
                        warnings.append("broll_low_relevance_filtered")
                    candidates = kept
                if current_kind == "image":
                    candidates = sorted(
                        candidates,
                        key=lambda item: -(
                            item.relevance_score
                            + _resolution_bonus(item.width)
                        ),
                    )
            for candidate in candidates:
                if len(results) >= limit:
                    break
                if candidate.candidate_id in excluded_ids:
                    excluded_queries.setdefault(
                        candidate.candidate_id, []
                    ).append(effective_query)
                    if candidate.candidate_id not in _warned_excluded:
                        _warned_excluded.add(candidate.candidate_id)
                        warnings.append(
                            "broll_duplicate_candidate_excluded: "
                            + candidate.candidate_id
                        )
                    continue
                if (
                    not allow_ai_generated
                    and provider != "local"
                    and is_ai_generated_candidate(candidate)
                ):
                    warnings.append(
                        f"{provider}: ai_generated_dropped "
                        f"{candidate.candidate_id}"
                    )
                    continue
                if provider != "local" and _is_unsafe_content(candidate):
                    warnings.append(
                        f"{provider}: unsafe_content_dropped "
                        f"{candidate.candidate_id}"
                    )
                    continue
                _claim_key = (
                    f"{candidate.candidate_id}|"
                    f"{candidate.download_url or candidate.local_path}"
                )
                if not _claim_used(
                    _used_ids, _used_lock, _claim_key
                ):
                    excluded_queries.setdefault(
                        candidate.candidate_id, []
                    ).append(effective_query)
                    if candidate.candidate_id not in _warned_excluded:
                        _warned_excluded.add(candidate.candidate_id)
                        warnings.append(
                            "broll_duplicate_candidate_excluded: "
                            + candidate.candidate_id
                        )
                    continue
                try:
                    validated = _validated_candidate(
                        candidate,
                        output / "broll_pool",
                        client,
                        min_long_side=min_long_side,
                        orientation=orientation,
                        downloads_dir=_shared_downloads_dir(
                            output, shared_cache_dir
                        ),
                    )
                except (
                    httpx.HTTPError,
                    OSError,
                    ValueError,
                ) as exc:
                    if (
                        isinstance(exc, ValueError)
                        and "broll_video_too_large" in str(exc)
                    ):
                        warnings.append(
                            "broll_video_too_large_skipped:"
                            f"{candidate.candidate_id}"
                        )
                    else:
                        warnings.append(
                            f"{provider}: "
                            f"{type(exc).__name__}: {exc}"
                        )
                    continue
                results.append(validated)
                if (
                    validated.kind == "image"
                    and max(validated.width, validated.height) < 1600
                ):
                    _warning = (
                        "broll_image_below_hd_resolution:"
                        f"{validated.candidate_id}:"
                        f"{validated.width}x{validated.height}"
                    )
                    if _warning not in warnings:
                        warnings.append(_warning)
                _mark_used(
                    _used_ids,
                    _used_lock,
                    f"{validated.candidate_id}|"
                    f"{validated.download_url or validated.local_path}",
                )
                if (
                    validated.provider == "unsplash"
                    and validated.download_location
                ):
                    try:
                        client.get(
                            validated.download_location,
                            timeout=5.0,
                        )
                    except httpx.HTTPError:
                        warnings.append(
                            "unsplash: download_location_ping_failed"
                        )

    from contextlib import nullcontext

    client_ctx = (
        nullcontext(client) if client is not None else _build_client(transport)
    )
    with client_ctx as client:
        for current_kind in kinds:
            collect(query, current_kind, client)
        if kind == "video" and not results:
            tokens = [
                token
                for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
                if len(token) >= 2 or token.isdigit()
            ]
            if len(tokens) > 1:
                before = len(results)
                collect(tokens[0], "video", client)
                for index in range(before, len(results)):
                    results[index] = results[index].model_copy(
                        update={"query": query}
                    )
    if cache is not None and results:
        cache.set(
            cache_namespace,
            cache_key,
            [
                candidate.model_dump(mode="json")
                for candidate in results
            ],
        )
    if persist_catalog:
        _persist_catalog(output, results, excluded_queries)
    return results, warnings


def _candidates_html(
    output: Path,
    results_by_query: list[dict[str, Any]],
) -> Path:
    """Write an offline top-3-per-query candidate curation page."""
    import html as _html

    sections: list[str] = []
    for entry in results_by_query:
        items = list(entry.get("items") or [])[:3]
        if not items:
            continue
        query = _html.escape(str(entry.get("query") or ""))
        cards: list[str] = []
        for item in items:
            local = str(getattr(item, "local_path", "") or "")
            local_path = Path(local).expanduser() if local else None
            preview = ""
            if local_path is not None and local_path.is_file():
                try:
                    uri = local_path.resolve().as_uri()
                except (OSError, ValueError):
                    uri = ""
                if uri:
                    if getattr(item, "kind", "") == "video":
                        preview = (
                            f'<video controls muted preload="metadata" '
                            f'src="{_html.escape(uri, quote=True)}">'
                            f"</video>"
                        )
                    else:
                        preview = (
                            f'<img loading="lazy" '
                            f'src="{_html.escape(uri, quote=True)}" '
                            f'alt="">'
                        )
            width = int(getattr(item, "width", 0) or 0)
            height = int(getattr(item, "height", 0) or 0)
            resolution = (
                f"{width}x{height}" if width and height else "-"
            )
            duration = float(getattr(item, "duration_sec", 0.0) or 0.0)
            duration_label = (
                f"{duration:.1f}s" if duration > 0 else "-"
            )
            candidate_id = str(
                getattr(item, "candidate_id", "") or ""
            )
            title_html = _html.escape(
                str(getattr(item, "title", "") or "")
            )
            provider_html = _html.escape(
                str(getattr(item, "provider", "") or "")
            )
            license_html = _html.escape(
                str(getattr(item, "license", "") or "")
            )
            cards.append(
                "<article>"
                + preview
                + f"<h3>{title_html}</h3>"
                + "<dl>"
                + f"<dt>Provedor</dt><dd>{provider_html}</dd>"
                + f"<dt>Resolução</dt><dd>{resolution}</dd>"
                + f"<dt>Duração</dt><dd>{duration_label}</dd>"
                + f"<dt>Licença</dt><dd>{license_html}</dd>"
                + "</dl>"
                + '<code data-candidate-id="'
                + _html.escape(candidate_id, quote=True)
                + '">'
                + _html.escape(candidate_id)
                + "</code>"
                + '<button type="button" '
                + 'onclick="navigator.clipboard.writeText('
                + "this.previousElementSibling.dataset.candidateId)"
                + '">Copiar candidate_id</button>'
                + "</article>"
            )
        sections.append(
            f"<section><h2>Query: {query}</h2><div>"
            + "".join(cards)
            + "</div></section>"
        )
    document = (
        '<!DOCTYPE html><html lang="pt-BR"><head>'
        '<meta charset="utf-8">'
        "<title>B-roll candidates</title>"
        "<style>body{font-family:sans-serif;margin:2rem}"
        "div{display:flex;gap:1rem;flex-wrap:wrap}"
        "article{max-width:320px;border:1px solid #ccc;"
        "border-radius:8px;padding:1rem}"
        "img,video{max-width:100%;height:auto}</style>"
        "</head><body><h1>Top candidatos por query</h1>"
        + "".join(sections)
        + "</body></html>"
    )
    target = (
        output / "_dados" / "revisao" / "broll_candidates.html"
        if (output / "_dados").is_dir()
        else output / "broll_candidates.html"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(document, encoding="utf-8")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def search_broll_batch(
    queries: Sequence[dict[str, Any] | str],
    output_dir: Path,
    *,
    kind: SearchKind = "any",
    orientation: Orientation = "landscape",
    limit: int = 2,
    local_media_dir: Path | str | None = None,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    allow_ai_generated: bool = False,
    use_cache: bool = True,
    client: httpx.Client | None = None,
    shared_cache_dir: str | Path | None = None,
    source_mode: ApprovedSourceMode = "auto",
    approved_dir: str | Path | None = None,
    context_text: str = "",
    min_relevance_score: float = 0.18,
    exclude_candidate_ids: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Run N searches sharing one HTTP client and one catalog write.

    Identical queries (normalized query/kind/orientation/limit) are
    deduplicated to a single execution within the batch; unique
    queries run with at most 2 concurrent workers. The catalog is
    persisted exactly once at the end. Output order and count match
    the input list exactly, duplicates included.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from contextlib import nullcontext

    output = Path(output_dir)
    parsed: list[dict[str, Any]] = []
    for entry in queries:
        if isinstance(entry, dict):
            parsed.append(
                {
                    "query": str(entry.get("query") or ""),
                    "kind": entry.get("kind") or kind,
                    "limit": int(entry.get("limit") or limit),
                    "orientation": entry.get("orientation") or orientation,
                    "context_text": str(
                        entry.get("context_text") or context_text
                    ),
                }
            )
        else:
            parsed.append(
                {
                    "query": str(entry),
                    "kind": kind,
                    "limit": limit,
                    "orientation": orientation,
                    "context_text": context_text,
                }
            )

    def dedup_key(item: dict[str, Any]) -> tuple[str, str, str, int]:
        normalized_query = " ".join(item["query"].casefold().split())
        return (
            normalized_query,
            str(item["kind"]),
            str(item["orientation"]),
            int(item["limit"]),
        )

    unique: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    for item in parsed:
        unique.setdefault(dedup_key(item), item)

    def run_one(item: dict[str, Any]) -> tuple[list[BrollCandidate], list[str]]:
        if not item["query"].strip():
            return [], ["missing_broll_query"]
        try:
            return search_broll(
                item["query"],
                output,
                kind=item["kind"],
                orientation=item["orientation"],
                limit=item["limit"],
                local_media_dir=local_media_dir,
                providers=providers,
                allow_ai_generated=allow_ai_generated,
                use_cache=use_cache,
                client=shared_client,
                persist_catalog=False,
                shared_cache_dir=shared_cache_dir,
                rate_limit_state=breaker,
                source_mode=source_mode,
                approved_dir=approved_dir,
                _used_ids=used_ids,
                _used_lock=used_lock,
                context_text=str(item.get("context_text") or ""),
                min_relevance_score=min_relevance_score,
                exclude_candidate_ids=exclude_candidate_ids,
            )
        except ValueError as exc:
            return [], [str(exc)]

    results_by_key: dict[tuple[str, str, str, int], tuple[list[BrollCandidate], list[str]]] = {}
    breaker = _RateLimitBreaker()
    used_ids: set[str] = set()
    used_lock = threading.Lock()
    client_ctx = (
        nullcontext(client)
        if client is not None
        else _build_client(transport)
    )
    with client_ctx as shared_client:
        if len(unique) <= 1:
            for key, item in unique.items():
                results_by_key[key] = run_one(item)
        else:
            with ThreadPoolExecutor(
                max_workers=min(2, len(unique))
            ) as executor:
                futures = {
                    executor.submit(run_one, item): key
                    for key, item in unique.items()
                }
                for fut in as_completed(futures):
                    results_by_key[futures[fut]] = fut.result()
    all_candidates = [
        candidate
        for item in unique.values()
        for candidate in results_by_key[dedup_key(item)][0]
    ]
    if all_candidates:
        _persist_catalog(output, all_candidates)
    results_by_query: list[dict[str, Any]] = []
    all_warnings: list[str] = []
    for item in parsed:
        items, warnings = results_by_key[dedup_key(item)]
        results_by_query.append(
            {
                "query": item["query"],
                "kind": item["kind"],
                "items": items,
                "warnings": warnings,
            }
        )
        all_warnings.extend(warnings)
    if all_candidates:
        _candidates_html(output, results_by_query)
    capped = _cap_batch_warnings(all_warnings)
    if len(set(all_warnings)) > 25:
        log_path = output / "cache" / "broll_warnings.json"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = log_path.with_name(
            f".{log_path.name}.{uuid4().hex}.tmp"
        )
        try:
            temporary.write_text(
                json.dumps(
                    list(dict.fromkeys(all_warnings)),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            temporary.replace(log_path)
        finally:
            temporary.unlink(missing_ok=True)
    return results_by_query, capped
````

## File: vf-broll/src/vf_broll/setup_local.py
````python
"""Register vf-broll in a local OpenCode workspace, never globally."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vf_core.setup_local import (
    SetupError,
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)

from . import __version__
from .mcp_server import run_self_check

__all__ = [
    "SetupError",
    "main",
    "run",
    "run_self_check",
]

_SERVER_NAME = "vf-broll"
_GUIDE_FILENAME = "VF_BROLL_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-broll")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-broll-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-broll MCP server in ``target_dir/opencode.json``."""
    return register_mcp_package(
        target_dir,
        create=create,
        self_check=self_check,
        server_name=_SERVER_NAME,
        version=__version__,
        global_config_dirs_fn=_global_config_dirs,
        mcp_command_fn=_mcp_command,
        guide_source_fn=_guide_source,
        run_self_check_fn=run_self_check,
        guide_filename=_GUIDE_FILENAME,
        preserve_bom=False,
    )


def main(argv: list[str] | None = None) -> int:
    return mcp_setup_cli(
        argv,
        prog=f"{_SERVER_NAME}-setup-local",
        register_fn=run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-broll/src/vf_broll/slot_selector.py
````python
"""Deterministic B-roll slot suggestion from an edited transcript."""

from __future__ import annotations

import math
import re
from typing import Any

from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
)
from vf_core.scene_map import SceneMap
from vf_core.transcript import fold_text

from .models import BrollKind, BrollSlotSuggestion, KenBurnsMotion

_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_UPPER_ENTITY_RE = re.compile(r"\b[A-Z]{2,}\b")
DEFAULT_ANCHOR_LEAD_SEC = 0.5
MAX_ANCHOR_LEAD_SEC = 1.0

_STOPWORDS = {
    "a",
    "à",
    "ao",
    "aos",
    "as",
    "às",
    "aquela",
    "aquele",
    "aquilo",
    "bem",
    "como",
    "com",
    "da",
    "das",
    "de",
    "depois",
    "do",
    "dos",
    "e",
    "é",
    "ela",
    "ele",
    "eles",
    "elas",
    "em",
    "então",
    "essa",
    "esse",
    "esta",
    "está",
    "este",
    "eu",
    "foi",
    "há",
    "isso",
    "isto",
    "já",
    "mais",
    "mas",
    "meu",
    "minha",
    "muito",
    "na",
    "não",
    "nas",
    "no",
    "nos",
    "nossa",
    "nosso",
    "o",
    "os",
    "ou",
    "para",
    "pela",
    "pelo",
    "pelos",
    "pelas",
    "por",
    "qual",
    "quando",
    "que",
    "quem",
    "se",
    "seu",
    "sua",
    "suas",
    "seus",
    "só",
    "sobre",
    "são",
    "também",
    "tem",
    "ter",
    "tipo",
    "um",
    "uma",
    "vai",
    "você",
    "about",
    "all",
    "an",
    "and",
    "any",
    "are",
    "at",
    "be",
    "but",
    "by",
    "can",
    "could",
    "for",
    "from",
    "had",
    "has",
    "have",
    "here",
    "how",
    "in",
    "into",
    "is",
    "it",
    "its",
    "more",
    "most",
    "not",
    "of",
    "off",
    "on",
    "or",
    "our",
    "out",
    "over",
    "should",
    "some",
    "that",
    "the",
    "their",
    "them",
    "there",
    "they",
    "this",
    "to",
    "under",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "would",
    "you",
    "your",
}

_VISUAL_TERMS = {
    "academia",
    "água",
    "agua",
    "animal",
    "árvore",
    "arvore",
    "avião",
    "aviao",
    "barco",
    "bicicleta",
    "café",
    "cafe",
    "carro",
    "casa",
    "cachorro",
    "celular",
    "céu",
    "ceu",
    "chuva",
    "cidade",
    "comida",
    "computador",
    "corrida",
    "criança",
    "crianca",
    "dados",
    "dia",
    "dinheiro",
    "escritório",
    "escritorio",
    "esporte",
    "estrada",
    "floresta",
    "fogo",
    "gato",
    "gráfico",
    "grafico",
    "janela",
    "livro",
    "loja",
    "luz",
    "mapa",
    "mar",
    "mercado",
    "mesa",
    "montanha",
    "música",
    "musica",
    "neve",
    "noite",
    "oceano",
    "parque",
    "pessoa",
    "pessoas",
    "praia",
    "prédio",
    "predio",
    "show",
    "tela",
    "trem",
    "treino",
    "viagem",
}


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(
        word.word for word in sentence.words
    )


def _content_terms(text: str) -> list[str]:
    terms: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        normalized = raw.casefold()
        if normalized in _STOPWORDS:
            continue
        if len(normalized) < 2 and not normalized.isdigit():
            continue
        if normalized not in terms:
            terms.append(normalized)
    return terms


def _score(
    sentence: EditedSentence,
) -> tuple[float, list[str], list[str]]:
    text = _sentence_text(sentence)
    terms = _content_terms(text)
    signals: list[str] = []
    score = 1.0
    if any(term.isdigit() for term in terms):
        score += 2.0
        signals.append("number")
    if _UPPER_ENTITY_RE.search(text):
        score += 1.0
        signals.append("entity")
    visual = [term for term in terms if term in _VISUAL_TERMS]
    if visual:
        score += 1.5 * min(len(visual), 2)
        signals.append("visual_term")
    if len(terms) >= 3:
        score += 1.0
        signals.append("rich_terms")
    if "?" in text or "!" in text:
        score += 1.0
        signals.append("emphasis")
    return score, terms, signals


_fold = fold_text


_STOPWORDS_FOLDED = {_fold(term) for term in _STOPWORDS} | {
    "coisa",
    "gente",
    "pior",
    "propria",
    "fora",
    "entao",
    "porque",
    "agora",
    "assim",
    "quando",
    "onde",
    "sobre",
    "muito",
    "mais",
    "menos",
    "tudo",
    "nada",
    "tipo",
    "fala",
    "falava",
    "falando",
    "usando",
    "fazendo",
    "vamos",
    "pode",
    "quer",
    "sabe",
    "hoje",
    "sempre",
    "nunca",
    "depois",
    "antes",
    "ainda",
    "melhor",
    "dele",
    "dela",
    "deles",
    "delas",
    "tenta",
    "tentar",
    "pensar",
    "debater",
    "devolver",
    "colar",
    "proximo",
    "proxima",
    "nova",
    "novo",
    "gratis",
    "gratuito",
    "perder",
    "ganhar",
    "venceu",
    "anos",
    "vez",
    "parte",
    "forma",
    "jeito",
    "lado",
    "ponto",
    "estao",
    "vao",
    "tava",
    "usar",
    "usou",
    "fazer",
    "fez",
}
_VISUAL_FOLDED = {_fold(term) for term in _VISUAL_TERMS}


def _clean_token(word: str) -> str:
    return word.strip(".,;:!?\"'()[]{}")


_TECH_ACRONYMS = {"ia", "ai", "api", "gpu", "llm", "sql", "svg", "cli"}


def _is_valid_anchor_word(word: str) -> bool:
    """True for alphabetic anchors (len >= 3) or known tech acronyms.

    Rejects punctuation/digit artefacts such as ".5", ".168" or "3,"
    (cleaned to pure digits) and one-letter tokens.
    """
    folded = _fold(_clean_token(word))
    if not folded:
        return False
    if folded in _TECH_ACRONYMS:
        return True
    if not any(character.isalpha() for character in folded):
        return False
    letters = sum(1 for character in folded if character.isalpha())
    return letters >= 3 and letters == len(folded)


def _pick_anchor_word(
    sentence: EditedSentence,
    *,
    window: tuple[float, float] | None = None,
) -> EditedWord | None:
    """Best visual/entity anchor word (never a stopword), or None.

    With ``window=(start, end)`` only words overlapping the window
    are considered, so the anchor always belongs to the slot's
    covered text.
    """
    best: EditedWord | None = None
    best_key: tuple[int, int, int, int] | None = None
    for index, word in enumerate(sentence.words):
        if window is not None and not (
            word.edited_start_sec < window[1]
            and word.edited_end_sec > window[0]
        ):
            continue
        cleaned = _clean_token(word.word)
        if not _is_valid_anchor_word(cleaned):
            continue
        folded = _fold(cleaned)
        if word.word.casefold() in _STOPWORDS:
            continue
        if folded in _STOPWORDS_FOLDED:
            continue
        visual = 1 if folded in _VISUAL_FOLDED else 0
        entity = 1 if (
            index > 0 and word.word[:1].isupper()
        ) or _UPPER_ENTITY_RE.fullmatch(cleaned) else 0
        key = (visual, entity, len(folded), index)
        if best_key is None or key > best_key:
            best_key = key
            best = word
    return best



def _covered_text(
    transcript: EditedTranscript,
    start: float,
    end: float,
) -> str:
    words: list[str] = []
    for sentence in transcript.sentences:
        for word in sentence.words:
            if (
                word.edited_start_sec < end
                and word.edited_end_sec > start
            ):
                words.append(word.word)
    return " ".join(words)


def _anchor_fields(
    transcript: EditedTranscript,
    sentence: EditedSentence,
    start: float,
    end: float,
) -> tuple[str, float, str]:
    covered = _covered_text(transcript, start, end)
    anchor = _pick_anchor_word(sentence, window=(start, end))
    if anchor is not None:
        return (
            anchor.word,
            min(max(float(anchor.edited_start_sec), start), end),
            covered,
        )
    # No content word inside the window: fall back to the first
    # valid token of the covered text itself (never a word from
    # outside [start, end]).
    for sentence_item in transcript.sentences:
        for word in sentence_item.words:
            if not (
                word.edited_start_sec < end
                and word.edited_end_sec > start
            ):
                continue
            if _is_valid_anchor_word(_clean_token(word.word)):
                return (
                    word.word,
                    min(max(float(word.edited_start_sec), start), end),
                    covered,
                )
    return "", (start + end) / 2.0, covered


_PT_EN_TERMS: dict[str, str] = {
    "academia": "gym",
    "agua": "water",
    "animal": "animal",
    "arvore": "tree",
    "aviao": "airplane",
    "barco": "boat",
    "bicicleta": "bicycle",
    "cafe": "coffee",
    "café": "coffee",
    "carro": "car",
    "carros": "cars",
    "casa": "house",
    "cachorro": "dog",
    "celular": "smartphone",
    "ceu": "sky",
    "céu": "sky",
    "chuva": "rain",
    "cidade": "city",
    "codigo": "code",
    "comida": "food",
    "computador": "computer",
    "corrida": "running",
    "crianca": "child",
    "criança": "child",
    "dados": "data",
    "dia": "person working desk morning laptop",
    "manha": "person working desk morning laptop",
    "manhã": "person working desk morning laptop",
    "dinheiro": "money",
    "drone": "drone",
    "equipe": "team",
    "escritorio": "office",
    "escritório": "office",
    "esporte": "sport",
    "estrada": "road",
    "floresta": "forest",
    "fogo": "fire",
    "gato": "cat",
    "grafico": "chart",
    "gráfico": "chart",
    "inteligencia": "intelligence",
    "internet": "data center server room technology",
    "janela": "window",
    "livro": "book",
    "loja": "store",
    "luz": "light",
    "mapa": "map",
    "mar": "sea",
    "mercado": "digital business analytics laptop",
    "mesa": "desk",
    "montanha": "mountain",
    "musica": "music",
    "música": "music",
    "neve": "snow",
    "notebook": "laptop",
    "noite": "night",
    "oceano": "ocean",
    "parque": "park",
    "pessoa": "person",
    "pessoas": "people",
    "praia": "beach",
    "predio": "building",
    "prédio": "building",
    "programacao": "programming",
    "robo": "robot",
    "robô": "robot",
    "satelite": "satellite",
    "servidor": "server",
    "servidores": "servers",
    "show": "concert",
    "software": "software",
    "tela": "screen",
    "tecnologia": "technology",
    "trem": "train",
    "treino": "training",
    "viagem": "travel",
    "empresa": "company office building",
    "negocio": "business meeting office",
    "trabalho": "person working office laptop",
    "familia": "family home smiling",
    "escola": "school classroom students",
    "universidade": "university campus students",
    "hospital": "hospital medical team",
    "medico": "doctor medical consultation",
    "video": "video camera filming",
    "foto": "photography camera lens",
    "festa": "party celebration people",
    "restaurante": "restaurant table",
    "reserva": "restaurant table",
    "rua": "city street traffic",
    "transito": "traffic city street",
    "onibus": "bus city transport",
    "metro": "subway train station",
    "jornal": "newspaper reading news",
    "noticia": "news studio presenter",
    "livros": "books stack reading",
    "criancas": "children playing park",
    "praca": "city square people",
    "ferramenta": "developer typing laptop code",
    "ferramentas": "developer typing laptop code",
    "integracao": "software workflow",
    "integracoes": "software workflow",
    "agente": "artificial intelligence assistant",
    "agentes": "artificial intelligence assistant",
    "telefone": "phone call smartphone",
    "telefonica": "phone call smartphone",
    "ligacao": "phone call smartphone",
    "email": "email inbox laptop",
    "pagamento": "online payment shopping",
    "pagamentos": "online payment shopping",
    "compras": "online payment shopping",
    "compra": "online payment shopping",
    "reuniao": "business meeting office",
    "reunioes": "business meeting office",
    "senha": "cybersecurity password laptop",
    "aplicativo": "smartphone apps",
    "aplicativos": "smartphone apps",
    "apps": "smartphone apps",
    "estrategia": "business strategy",
    "controle": "dashboard screen",
    "cliques": "computer mouse clicking",
    "clique": "computer mouse clicking",
    "site": "website browser laptop",
    "entrega": "delivery box",
    "entregas": "delivery box",
    "cliente": "customer service",
    "clientes": "customer service",
    "navegador": "web browser laptop",
    "google": "search engine laptop screen",
    "gemini": "artificial intelligence assistant screen",
    "openai": "artificial intelligence research lab",
    "anthropic": "artificial intelligence research lab",
    "amazon": "online shopping delivery boxes",
    "meta": "social media smartphone",
    "projeto": "project planning",
    "linha": "line",
    "reta": "straight line",
    "modelagem": "computer monitor interface workspace",
    "3d": "computer monitor interface workspace",
}

_CONCEPT_QUERIES: tuple[tuple[str, str], ...] = (
    ("corrida de ia", "artificial intelligence chip technology"),
    ("modelagem 3d", "computer monitor interface workspace"),
    ("centro de dados", "data center server room"),
    ("sala de servidores", "data center server room"),
    ("data center", "data center server room"),
    ("inteligencia artificial", "artificial intelligence technology"),
    ("chip", "microchip processor technology"),
    ("processador", "microchip processor technology"),
    ("robo", "robot artificial intelligence"),
    ("em casa", "home interior living room"),
    ("equipe", "office laptop team"),
    ("escritorio", "office laptop team"),
    ("notebook", "person using laptop office"),
    ("trabalhando", "office laptop team"),
    ("praia", "beach ocean waves"),
    ("montanha", "mountain landscape nature"),
    ("floresta", "forest nature trees"),
    ("cidade", "city skyline streets"),
    ("carro", "car driving road"),
    ("viagem", "travel landscape journey"),
)

_BLOCKED_QUERIES = frozenset(
    {
        "b-roll footage",
        "day footage",
        "house footage",
        "running footage",
        "stock footage",
        "technology innovation",
        "abstract background",
    }
)
_FALLBACK_QUERIES = (
    "person working modern desk laptop",
    "hands typing keyboard monitor",
    "minimalist workspace computer screen",
    "office desk notebook coffee laptop",
    "smartphone screen hands desk",
)


def _fallback_query(window_index: int) -> str:
    return _FALLBACK_QUERIES[int(window_index) % len(_FALLBACK_QUERIES)]

_GENERIC_BANNED_QUERIES = frozenset(
    {
        "person",
        "people",
        "man",
        "woman",
        "human",
        "thing",
        "tech",
        "technology",
        "ai",
        "data",
        "work",
        "business",
        "money",
        "world",
        "time",
        "life",
        "video",
        "image",
        "system",
        "pessoa",
        "pessoas",
        "tecnologia",
        "trabalho",
        "dinheiro",
        "mundo",
        "tempo",
    }
)

_GENERIC_BANNED_FOLDED = frozenset(
    _fold(term) for term in _GENERIC_BANNED_QUERIES
)
_ABSTRACT_SINGLE_NOUNS = frozenset(
    {
        "market",
        "internet",
        "software",
        "system",
        "ai",
        "cloud",
        "network",
        "economy",
        "screen",
        "day",
        "data",
        "digital",
    }
)

_SCENE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("ferramenta", "ferramentas"), "developer typing laptop code"),
    (("modelagem", "3d"), "computer monitor interface workspace"),
    (("integracao", "integracoes"), "software workflow"),
    (("agente", "agentes"), "artificial intelligence assistant"),
    (("telefone", "telefonica", "ligacao"), "phone call smartphone"),
    (("email",), "email inbox laptop"),
    (("pagamento", "compras", "compra"), "online payment shopping"),
    (("reuniao", "reunioes"), "business meeting office"),
    (("senha",), "cybersecurity password laptop"),
    (("aplicativo", "aplicativos", "apps"), "smartphone apps"),
    (("restaurante", "reserva"), "restaurant table"),
    (("estrategia",), "business strategy"),
    (("controle",), "dashboard screen"),
    (("cliques", "clique"), "computer mouse clicking"),
    (("site",), "website browser laptop"),
    (("entrega", "entregas"), "delivery box"),
    (("cliente", "clientes"), "customer service"),
    (("navegador",), "web browser laptop"),
    (("google",), "search engine laptop screen"),
    (("gemini",), "artificial intelligence assistant screen"),
    (("openai", "anthropic"), "artificial intelligence research lab"),
    (("amazon",), "online shopping delivery boxes"),
    (("meta",), "social media smartphone"),
    (
        ("codigo", "code", "terminal", "progamacao", "programming",
         "python", "script", "console"),
        "programmer coding dark monitor",
    ),
    (
        ("aviao", "airplane", "plane", "voo", "flight"),
        "commercial airplane takeoff runway",
    ),
    (
        ("carteira", "wallet", "dinheiro", "money", "financ",
         "conta", "coins", "moedas"),
        "empty wallet coins wooden table",
    ),
    (
        ("seguranca", "cybersecurity", "risco", "security", "hack"),
        "cybersecurity server room rack",
    ),
    (
        ("robo", "robot", "inteligencia artificial",
         "artificial intelligence"),
        "robotic arm laboratory closeup",
    ),
    (
        ("dados", "data center", "servidor", "server"),
        "data center server room",
    ),
    (
        ("person", "people", "pessoa", "pessoas", "human", "humanos"),
        "portrait person natural light",
    ),
    (
        ("woman", "mulher"),
        "woman smiling portrait sunlight",
    ),
    (
        ("man", "homem"),
        "man working laptop office",
    ),
    (
        ("casa", "home", "sala", "quarto"),
        "home interior living room",
    ),
    (
        ("cidade", "city"),
        "city skyline streets aerial",
    ),
    (
        ("praia", "beach"),
        "beach ocean waves sunset",
    ),
    (
        ("montanha", "mountain"),
        "mountain landscape nature trail",
    ),
    (
        ("carro", "car"),
        "car driving road trip",
    ),
    (
        ("trabalho", "work", "escritorio", "office"),
        "person working laptop office",
    ),
    (
        ("tecnologia", "technology", "tech", "sistema", "system"),
        "technology circuit board macro",
    ),
)


_EN_VISUAL_WHITELIST = frozenset(
    {
        "daily",
        "life",
        "scene",
        "closeup",
        "view",
        "aerial",
        "airplane",
        "animal",
        "apps",
        "artificial",
        "assistant",
        "beach",
        "bicycle",
        "boat",
        "book",
        "box",
        "browser",
        "building",
        "business",
        "car",
        "center",
        "chart",
        "city",
        "clicking",
        "cloud",
        "code",
        "computer",
        "customer",
        "dashboard",
        "data",
        "delivery",
        "email",
        "engine",
        "forest",
        "gym",
        "inbox",
        "intelligence",
        "internet",
        "lab",
        "laptop",
        "meeting",
        "mouse",
        "office",
        "online",
        "password",
        "payment",
        "phone",
        "restaurant",
        "screen",
        "search",
        "server",
        "shopping",
        "smartphone",
        "social",
        "software",
        "table",
        "team",
        "tool",
        "website",
        "workflow",
    }
    | {
        token
        for value in (
            *_PT_EN_TERMS.values(),
            *_FALLBACK_QUERIES,
            *(value for _phrase, value in _CONCEPT_QUERIES),
            *(scene for _keys, scene in _SCENE_RULES),
        )
        for token in _TOKEN_RE.findall(_fold(value))
    }
)


def _is_allowed_untranslated_token(folded: str) -> bool:
    if folded in _TECH_ACRONYMS:
        return True
    return folded.isascii() and folded in _EN_VISUAL_WHITELIST


def _query_is_clean_english(query: str) -> bool:
    tokens = _TOKEN_RE.findall(_fold(query))
    if not tokens:
        return False
    for token in tokens:
        if token.isdigit():
            continue
        if token in _TECH_ACRONYMS:
            continue
        if token.isascii() and token in _EN_VISUAL_WHITELIST:
            continue
        return False
    return True


def _scene_for_folded(folded_text: str) -> str | None:
    """Concrete 2-4 word EN scene for folded text, by keyword."""
    padded = f" {_fold(folded_text)} "
    for keys, scene in _SCENE_RULES:
        for key in keys:
            if f" {key} " in padded or key in padded:
                return scene
    return None


def _ensure_concrete_queries(
    queries: list[str],
    folded_text: str,
    *,
    window_index: int = 0,
) -> list[str]:
    """Guarantee >= 2 concrete words and zero banned single terms."""
    out: list[str] = []
    for query in queries:
        if query in out:
            continue
        folded = _fold(query)
        words = query.split()
        if folded in _GENERIC_BANNED_FOLDED:
            scene = _scene_for_folded(folded_text) or _scene_for_folded(
                folded
            )
            if scene and scene not in out:
                out.append(scene)
            continue
        if len(words) < 2:
            scene = _scene_for_folded(folded) or _scene_for_folded(
                folded_text
            )
            if folded in _ABSTRACT_SINGLE_NOUNS:
                expanded = scene or ""
            else:
                expanded = scene or f"{query} closeup view"
            if expanded and expanded not in out:
                out.append(expanded)
            continue
        out.append(query)
    if not out:
        scene = _scene_for_folded(folded_text)
        out.append(scene or _fallback_query(window_index))
    return out[:3]


def _queries(
    terms: list[str],
    text: str,
    anchor_word: str = "",
    covered_text: str = "",
    *,
    window_index: int = 0,
) -> list[str]:
    """Derive 1-3 short English visual-noun queries (never generics)."""
    queries: list[str] = []
    folded_text = _fold(f"{text} {covered_text}")
    for phrase, english in _CONCEPT_QUERIES:
        if phrase in folded_text and english not in queries:
            queries.append(english)
    nouns: list[str] = []

    def _add_noun(raw: str, *, allow_untranslated: bool = False) -> None:
        folded = _fold(_clean_token(raw))
        if not folded or folded in _STOPWORDS_FOLDED:
            return
        english = _PT_EN_TERMS.get(folded)
        if english:
            noun = english
        elif allow_untranslated and _is_allowed_untranslated_token(
            folded
        ):
            noun = folded
        else:
            noun = ""
        if noun and noun not in nouns:
            nouns.append(noun)

    covered_terms = _content_terms(covered_text)
    if anchor_word:
        _add_noun(anchor_word)
    for term in covered_terms:
        _add_noun(term)
    for term in terms:
        _add_noun(term)
    if len(nouns) < 2:
        # No EN dictionary coverage for these terms: fall back to the
        # original nominal terms so the slot still gets a real query.
        if anchor_word:
            _add_noun(anchor_word, allow_untranslated=True)
        for term in covered_terms:
            _add_noun(term, allow_untranslated=True)
        for term in terms:
            _add_noun(term, allow_untranslated=True)
    if len(nouns) >= 2:
        queries.append(f"{nouns[0]} {nouns[1]}")
    queries.extend(nouns)
    cleaned: list[str] = []
    for query in queries:
        if query.casefold() in _BLOCKED_QUERIES or query in cleaned:
            continue
        if not _query_is_clean_english(query):
            continue
        cleaned.append(query)
    if not cleaned:
        scene = _scene_for_folded(folded_text)
        if scene and _query_is_clean_english(scene):
            cleaned.append(scene)
        else:
            cleaned.append(_fallback_query(window_index))
    concrete = _ensure_concrete_queries(
        cleaned, folded_text, window_index=window_index
    )
    validated = [
        query for query in concrete if _query_is_clean_english(query)
    ]
    return validated or [_fallback_query(window_index)]



def _interval_distance(
    first_start: float,
    first_end: float,
    second_start: float,
    second_end: float,
) -> float:
    if first_end <= second_start:
        return second_start - first_end
    if second_end <= first_start:
        return first_start - second_end
    return 0.0


_MOTIONS: tuple[KenBurnsMotion, ...] = (
    "zoom_in",
    "pan_left",
    "zoom_out",
    "pan_right",
)


def _clamp_start(
    wanted: float,
    *,
    half_start: float,
    half_end: float,
    slot_duration_sec: float,
) -> float:
    latest = half_end - slot_duration_sec
    if latest < half_start:
        return half_start
    return max(half_start, min(wanted, latest))


def _anchor_lead_for(
    anchor_word: str,
    anchor_word_sec: float,
    start_sec: float,
) -> float:
    if not anchor_word:
        return 0.0
    return round(
        min(
            MAX_ANCHOR_LEAD_SEC,
            max(0.0, float(anchor_word_sec) - float(start_sec)),
        ),
        3,
    )


def _make_slot(
    *,
    start: float,
    end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    text: str,
    terms: list[str],
    score: float,
    signals: list[str],
    anchor_word: str = "",
    anchor_word_sec: float = 0.0,
    covered_text: str = "",
    anchor_lead_sec: float | None = None,
    window_index: int = 0,
) -> BrollSlotSuggestion:
    if anchor_word:
        anchor_word_sec = min(max(anchor_word_sec, start), end)
        if anchor_lead_sec is None:
            anchor_lead_sec = _anchor_lead_for(
                anchor_word, anchor_word_sec, start
            )
    else:
        anchor_lead_sec = 0.0 if anchor_lead_sec is None else anchor_lead_sec
    anchor_lead_sec = round(
        min(MAX_ANCHOR_LEAD_SEC, max(0.0, float(anchor_lead_sec))),
        3,
    )
    return BrollSlotSuggestion(
        start_sec=start,
        end_sec=end,
        spoken_context=text,
        suggested_queries=_queries(
            terms,
            text,
            anchor_word,
            covered_text,
            window_index=window_index,
        ),
        recommended_kind=kind,
        suggested_motion=motion,
        score=score,
        signals=signals,
        anchor_word=anchor_word,
        anchor_word_sec=anchor_word_sec,
        anchor_lead_sec=anchor_lead_sec,
        covered_text=covered_text,
    )


def _effective_slot_duration(
    start: float,
    anchor: EditedWord | None,
    *,
    slot_duration_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
) -> float:
    """Sentence-arc duration clamped to the pacing bounds."""
    if not variable_pacing or anchor is None:
        return slot_duration_sec
    raw = anchor.edited_end_sec + 1.4 - start
    return max(
        float(min_slot_duration_sec),
        min(float(max_slot_duration_sec), raw),
    )

def _slot_min_duration(
    transcript: EditedTranscript,
    *,
    min_slot_duration_sec: float,
    half_end: float,
    allow_start: float,
) -> float:
    half_span = max(0.0, float(half_end) - float(allow_start))
    floor = min(2.0, float(transcript.edited_duration_sec))
    return min(max(float(min_slot_duration_sec), floor), half_span)


def _minimum_slot_floor(duration: float) -> float:
    return min(2.0, max(0.0, float(duration)))


def _best_slot_in_half(
    transcript: EditedTranscript,
    *,
    half_start: float,
    half_end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    avoid_sentence_start: float | None = None,
    window_index: int = 0,
) -> BrollSlotSuggestion | None:
    allow_start = max(half_start, min(skip_initial_sec, half_end))
    best: tuple[float, EditedSentence, list[str], list[str]] | None = None
    fallback: tuple[float, EditedSentence, list[str], list[str]] | None = None
    for sentence in transcript.sentences:
        if sentence.edited_end_sec <= allow_start:
            continue
        if sentence.edited_start_sec >= half_end:
            continue
        score, terms, signals = _score(sentence)
        candidate_key = (score, -sentence.edited_start_sec)
        entry = (score, sentence, terms, signals)
        is_avoided = (
            avoid_sentence_start is not None
            and abs(
                float(sentence.edited_start_sec)
                - float(avoid_sentence_start)
            )
            < 0.01
        )
        target = fallback if is_avoided else best
        current = target
        if current is None or candidate_key > (
            current[0],
            -current[1].edited_start_sec,
        ):
            if is_avoided:
                fallback = entry
            else:
                best = entry
    if best is None:
        best = fallback
    if best is None:
        return None
    score, sentence, terms, signals = best
    anchor = _pick_anchor_word(sentence, window=(allow_start, half_end))
    sentence_floor = float(sentence.edited_start_sec)
    lower_bound = max(allow_start, sentence_floor)
    anchor_word = ""
    anchor_sec_value: float | None = None
    if anchor is not None:
        anchor_word = anchor.word
        anchor_sec_value = min(
            max(float(anchor.edited_start_sec), allow_start),
            half_end,
        )
        start = max(
            lower_bound,
            round(anchor_sec_value - DEFAULT_ANCHOR_LEAD_SEC, 3),
        )
    else:
        start = _clamp_start(
            max(sentence_floor, lower_bound),
            half_start=lower_bound,
            half_end=half_end,
            slot_duration_sec=slot_duration_sec,
        )
    effective = _effective_slot_duration(
        start,
        anchor,
        slot_duration_sec=slot_duration_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
    )
    end = min(half_end, start + effective)
    min_dur = _slot_min_duration(
        transcript,
        min_slot_duration_sec=min_slot_duration_sec,
        half_end=half_end,
        allow_start=allow_start,
    )
    if end - start < min_dur:
        earliest = lower_bound
        if anchor_sec_value is not None:
            earliest = max(
                earliest, anchor_sec_value - MAX_ANCHOR_LEAD_SEC
            )
        start = max(earliest, float(half_end) - min_dur)
        end = min(float(half_end), max(end, start + min_dur))
    if end <= start:
        return None
    if (
        float(transcript.edited_duration_sec) >= 2.0
        and end - start < 2.0 - 1e-9
    ):
        return None
    if anchor_word and anchor_sec_value is not None:
        covered = _covered_text(transcript, start, end)
    else:
        anchor_word, anchor_sec_value, covered = _anchor_fields(
            transcript, sentence, start, end
        )
    return _make_slot(
        start=start,
        end=end,
        kind=kind,
        motion=motion,
        text=_sentence_text(sentence),
        terms=terms,
        score=score,
        signals=signals,
        anchor_word=anchor_word,
        anchor_word_sec=(
            float(anchor_sec_value)
            if anchor_sec_value is not None
            else (start + end) / 2.0
        ),
        covered_text=covered,
        window_index=window_index,
    )


def _anchor_slot(
    transcript: EditedTranscript,
    *,
    half_start: float,
    half_end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    window_index: int = 0,
) -> BrollSlotSuggestion | None:
    allow_start = max(half_start, min(skip_initial_sec, half_end))
    if half_end <= allow_start:
        return None
    center = (half_start + half_end) / 2.0
    overlapping = [
        sentence
        for sentence in transcript.sentences
        if sentence.edited_start_sec <= center < sentence.edited_end_sec
    ]
    sentence = overlapping[0] if overlapping else None
    anchor = (
        _pick_anchor_word(sentence, window=(allow_start, half_end))
        if sentence
        else None
    )
    sentence_floor = (
        float(sentence.edited_start_sec) if sentence is not None else allow_start
    )
    lower_bound = max(allow_start, sentence_floor)
    anchor_word = ""
    anchor_sec_value: float | None = None
    if anchor is not None:
        anchor_word = anchor.word
        anchor_sec_value = min(
            max(float(anchor.edited_start_sec), allow_start),
            half_end,
        )
        start = max(
            lower_bound,
            round(anchor_sec_value - DEFAULT_ANCHOR_LEAD_SEC, 3),
        )
    else:
        start = _clamp_start(
            max(center - slot_duration_sec / 2.0, lower_bound),
            half_start=lower_bound,
            half_end=half_end,
            slot_duration_sec=slot_duration_sec,
        )
    effective = _effective_slot_duration(
        start,
        anchor,
        slot_duration_sec=slot_duration_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
    )
    end = min(half_end, start + effective)
    min_dur = _slot_min_duration(
        transcript,
        min_slot_duration_sec=min_slot_duration_sec,
        half_end=half_end,
        allow_start=allow_start,
    )
    if end - start < min_dur:
        earliest = lower_bound
        if anchor_sec_value is not None:
            earliest = max(
                earliest, anchor_sec_value - MAX_ANCHOR_LEAD_SEC
            )
        start = max(earliest, float(half_end) - min_dur)
        end = min(float(half_end), max(end, start + min_dur))
    if end <= start:
        return None
    if (
        float(transcript.edited_duration_sec) >= 2.0
        and end - start < 2.0 - 1e-9
    ):
        return None
    text = _sentence_text(sentence) if sentence else ""
    terms = _content_terms(text)
    if anchor_word and anchor_sec_value is not None:
        covered = _covered_text(transcript, start, end)
    elif sentence is not None:
        anchor_word, anchor_sec_value, covered = _anchor_fields(
            transcript, sentence, start, end
        )
    else:
        anchor_word, anchor_sec_value, covered = "", center, ""
    return _make_slot(
        start=start,
        end=end,
        kind=kind,
        motion=motion,
        text=text,
        terms=terms,
        score=0.5,
        signals=["density_anchor"],
        anchor_word=anchor_word,
        anchor_word_sec=(
            float(anchor_sec_value)
            if anchor_sec_value is not None
            else center
        ),
        covered_text=covered,
        window_index=window_index,
    )


def _filter_min_slot_duration(
    slots: list[BrollSlotSuggestion],
    duration: float,
) -> list[BrollSlotSuggestion]:
    floor = _minimum_slot_floor(duration)
    if floor <= 0:
        return slots
    return [
        slot
        for slot in slots
        if slot.end_sec - slot.start_sec >= floor - 1e-9
    ]


def _truncate_balanced(
    slots: list[BrollSlotSuggestion],
    max_slots: int,
) -> list[BrollSlotSuggestion]:
    if max_slots <= 0 or len(slots) <= max_slots:
        return slots
    videos = [s for s in slots if s.recommended_kind == "video"]
    images = [s for s in slots if s.recommended_kind == "image"]
    result: list[BrollSlotSuggestion] = []
    video_index = 0
    image_index = 0
    while len(result) < max_slots:
        prefer_video = len(result) % 2 == 0
        if prefer_video and video_index < len(videos):
            result.append(videos[video_index])
            video_index += 1
        elif image_index < len(images):
            result.append(images[image_index])
            image_index += 1
        elif video_index < len(videos):
            result.append(videos[video_index])
            video_index += 1
        else:
            break
    return sorted(result, key=lambda item: item.start_sec)


def _free_intervals(
    start: float,
    end: float,
    blocked: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Sub-intervals of ``[start, end]`` not covered by ``blocked``."""
    gaps: list[tuple[float, float]] = []
    cursor = start
    for block_start, block_end in sorted(blocked):
        block_start = max(block_start, start)
        block_end = min(block_end, end)
        if block_end <= block_start:
            continue
        if block_start > cursor:
            gaps.append((cursor, block_start))
        cursor = max(cursor, block_end)
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def _hits_windows(
    start_sec: float,
    end_sec: float,
    windows: list[tuple[float, float]],
) -> bool:
    return any(
        start_sec < window_end and end_sec > window_start
        for window_start, window_end in windows
    )


def _paired_slots(
    transcript: EditedTranscript,
    *,
    duration: float,
    density_sec: float,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    scene_map: SceneMap | None = None,
    avoid_screen_recording: bool = True,
    warnings_out: list[str] | None = None,
) -> list[BrollSlotSuggestion]:
    if duration >= density_sec:
        full_windows = int(math.floor(duration / density_sec))
        tail_sec = duration - full_windows * density_sec
        window_count = max(
            1,
            full_windows + (1 if tail_sec >= 20.0 else 0),
        )
    else:
        window_count = 1
    paired: list[BrollSlotSuggestion] = []
    screen_windows = (
        _screen_windows(scene_map) if avoid_screen_recording else []
    )
    for window in range(window_count):
        window_start = window * density_sec
        window_end = min((window + 1) * density_sec, duration)
        if window_end <= window_start:
            continue
        midpoint = (window_start + window_end) / 2.0
        halves: list[tuple[BrollKind, float, float, KenBurnsMotion]] = [
            (
                "video",
                window_start,
                midpoint,
                _MOTIONS[(window * 2) % len(_MOTIONS)],
            ),
            (
                "image",
                midpoint,
                window_end,
                _MOTIONS[(window * 2 + 1) % len(_MOTIONS)],
            ),
        ]
        _avoid_start: float | None = None
        for kind, half_start, half_end, motion in halves:
            slot = _best_slot_in_half(
                transcript,
                avoid_sentence_start=_avoid_start,
                half_start=half_start,
                half_end=half_end,
                kind=kind,
                motion=motion,
                slot_duration_sec=slot_duration_sec,
                skip_initial_sec=skip_initial_sec,
                pre_roll_sec=pre_roll_sec,
                variable_pacing=variable_pacing,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                window_index=window,
            )
            if slot is None:
                slot = _anchor_slot(
                    transcript,
                    half_start=half_start,
                    half_end=half_end,
                    kind=kind,
                    motion=motion,
                    slot_duration_sec=slot_duration_sec,
                    skip_initial_sec=skip_initial_sec,
                    pre_roll_sec=pre_roll_sec,
                    variable_pacing=variable_pacing,
                    min_slot_duration_sec=min_slot_duration_sec,
                    max_slot_duration_sec=max_slot_duration_sec,
                    window_index=window,
                )
            if (
                slot is not None
                and screen_windows
                and _hits_windows(
                    float(slot.start_sec), float(slot.end_sec),
                    screen_windows,
                )
            ):
                # Shift inside the same density window: search the
                # free (non-screen, unoccupied) sub-intervals before
                # giving up on this half's slot.
                occupied = [
                    (float(item.start_sec), float(item.end_sec))
                    for item in paired
                    if item.end_sec > window_start
                    and item.start_sec < window_end
                ]
                replacement: BrollSlotSuggestion | None = None
                for gap_start, gap_end in _free_intervals(
                    window_start,
                    window_end,
                    [*screen_windows, *occupied],
                ):
                    if gap_end - gap_start < max(
                        min_slot_duration_sec,
                        _minimum_slot_floor(duration),
                    ):
                        continue
                    replacement = _best_slot_in_half(
                        transcript,
                        avoid_sentence_start=_avoid_start,
                        half_start=gap_start,
                        half_end=gap_end,
                        kind=kind,
                        motion=motion,
                        slot_duration_sec=slot_duration_sec,
                        skip_initial_sec=skip_initial_sec,
                        pre_roll_sec=pre_roll_sec,
                        variable_pacing=variable_pacing,
                        min_slot_duration_sec=min_slot_duration_sec,
                        max_slot_duration_sec=max_slot_duration_sec,
                        window_index=window,
                    )
                    if replacement is None:
                        replacement = _anchor_slot(
                            transcript,
                            half_start=gap_start,
                            half_end=gap_end,
                            kind=kind,
                            motion=motion,
                            slot_duration_sec=slot_duration_sec,
                            skip_initial_sec=skip_initial_sec,
                            pre_roll_sec=pre_roll_sec,
                            variable_pacing=variable_pacing,
                            min_slot_duration_sec=min_slot_duration_sec,
                            max_slot_duration_sec=max_slot_duration_sec,
                            window_index=window,
                        )
                    if replacement is not None and not _hits_windows(
                        float(replacement.start_sec),
                        float(replacement.end_sec),
                        screen_windows,
                    ):
                        break
                    replacement = None
                slot = replacement
                if slot is None and warnings_out is not None:
                    _warning = "broll_skipped_screen_recording_windows"
                    if _warning not in warnings_out:
                        warnings_out.append(_warning)
            if slot is None:
                continue
            if kind == "video":
                _anchor_sentence = _sentence_at(
                    transcript, float(slot.anchor_word_sec)
                )
                if _anchor_sentence is not None:
                    _avoid_start = float(
                        _anchor_sentence.edited_start_sec
                    )
            if paired:
                previous = paired[-1]
                distance = _interval_distance(
                    previous.start_sec,
                    previous.end_sec,
                    slot.start_sec,
                    slot.end_sec,
                )
                if distance < min_gap_sec:
                    shifted_start = previous.end_sec + min_gap_sec
                    shifted_end = shifted_start + (
                        slot.end_sec - slot.start_sec
                    )
                    if shifted_end <= half_end:
                        updated_anchor_sec = (
                            min(
                                max(
                                    float(slot.anchor_word_sec),
                                    shifted_start,
                                ),
                                shifted_end,
                            )
                            if slot.anchor_word
                            else float(slot.anchor_word_sec)
                        )
                        slot = slot.model_copy(
                            update={
                                "start_sec": shifted_start,
                                "end_sec": shifted_end,
                                "anchor_word_sec": updated_anchor_sec,
                                "anchor_lead_sec": _anchor_lead_for(
                                    slot.anchor_word,
                                    updated_anchor_sec,
                                    shifted_start,
                                ),
                                "covered_text": _covered_text(
                                    transcript, shifted_start, shifted_end
                                ),
                            }
                        )
            paired.append(slot)
    return sorted(paired, key=lambda item: item.start_sec)


def _legacy_slots(
    transcript: EditedTranscript,
    *,
    max_slots: int,
    min_gap_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
) -> list[BrollSlotSuggestion]:
    duration = transcript.edited_duration_sec
    candidates: list[BrollSlotSuggestion] = []
    for sentence in transcript.sentences:
        if sentence.edited_start_sec < skip_initial_sec:
            continue
        allow_start = max(
            float(sentence.edited_start_sec), float(skip_initial_sec)
        )
        anchor = _pick_anchor_word(sentence, window=(allow_start, duration))
        sentence_floor = float(sentence.edited_start_sec)
        lower_bound = max(allow_start, sentence_floor)
        anchor_word = ""
        anchor_sec_value: float | None = None
        if anchor is not None:
            anchor_word = anchor.word
            anchor_sec_value = min(
                max(float(anchor.edited_start_sec), allow_start),
                duration,
            )
            start = max(
                lower_bound,
                round(anchor_sec_value - DEFAULT_ANCHOR_LEAD_SEC, 3),
            )
        else:
            start = min(max(lower_bound, sentence_floor), duration)
        effective = _effective_slot_duration(
            start,
            anchor,
            slot_duration_sec=slot_duration_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
        )
        end = min(duration, start + effective)
        if end <= start:
            continue
        text = _sentence_text(sentence)
        score, terms, signals = _score(sentence)
        kind = (
            "video"
            if "visual_term" in signals or score >= 3.0
            else "image"
        )
        if anchor_word and anchor_sec_value is not None:
            covered = _covered_text(transcript, start, end)
        else:
            anchor_word, anchor_sec_value, covered = _anchor_fields(
                transcript, sentence, start, end
            )
        anchor_sec = (
            float(anchor_sec_value)
            if anchor_sec_value is not None
            else (start + end) / 2.0
        )
        candidates.append(
            _make_slot(
                start=start,
                end=end,
                kind=kind,
                motion="zoom_in",
                text=text,
                terms=terms,
                score=score,
                signals=signals,
                anchor_word=anchor_word,
                anchor_word_sec=anchor_sec,
                covered_text=covered,
                window_index=int(float(start) // 45.0),
            )
        )
    cap = max_slots if max_slots > 0 else len(candidates)
    selected: list[BrollSlotSuggestion] = []
    for candidate in sorted(
        candidates,
        key=lambda item: (-item.score, item.start_sec),
    ):
        if len(selected) >= cap:
            break
        if any(
            _interval_distance(
                candidate.start_sec,
                candidate.end_sec,
                chosen.start_sec,
                chosen.end_sec,
            )
            < min_gap_sec
            for chosen in selected
        ):
            continue
        selected.append(candidate)
    ordered = sorted(selected, key=lambda item: item.start_sec)
    return [
        slot.model_copy(
            update={
                "suggested_motion": _MOTIONS[index % len(_MOTIONS)]
            }
        )
        for index, slot in enumerate(ordered)
    ]


def _screen_windows(
    scene_map: SceneMap | None,
) -> list[tuple[float, float]]:
    if scene_map is None:
        return []
    return [
        (float(segment.start_sec), float(segment.end_sec))
        for segment in scene_map.segments
        if segment.is_screen_recording
        and segment.end_sec > segment.start_sec
    ]


def _drop_screen_slots(
    slots: list[BrollSlotSuggestion],
    scene_map: SceneMap | None,
    *,
    avoid_screen_recording: bool,
    warnings_out: list[str] | None = None,
) -> list[BrollSlotSuggestion]:
    if not avoid_screen_recording:
        return slots
    windows = _screen_windows(scene_map)
    if not windows:
        return slots
    kept = [
        slot
        for slot in slots
        if not any(
            slot.start_sec < end and slot.end_sec > start
            for start, end in windows
        )
    ]
    if len(kept) < len(slots) and warnings_out is not None:
        if "broll_skipped_screen_recording_windows" not in warnings_out:
            warnings_out.append("broll_skipped_screen_recording_windows")
    return kept


def _occupancy_windows(occupancy: Any) -> list[tuple[float, float]]:
    """Occupied intervals that B-roll slots must avoid (V3/camera_fx)."""
    if occupancy is None:
        return []
    try:
        return [
            (float(start), float(end))
            for start, end in occupancy.intervals(
                tracks=(
                    "v1_camera_fx",
                    "V2",
                    "V3",
                    "V4",
                    "screen_recording",
                )
            )
            if end > start
        ]
    except (AttributeError, TypeError, ValueError):
        return []


def _drop_occupancy_slots(
    slots: list[BrollSlotSuggestion],
    occupancy: Any,
) -> list[BrollSlotSuggestion]:
    """Drop slots overlapping ``v1_camera_fx``/V3 occupancy windows."""
    windows = _occupancy_windows(occupancy)
    if not windows:
        return slots
    return [
        slot
        for slot in slots
        if not any(
            slot.start_sec < end and slot.end_sec > start
            for start, end in windows
        )
    ]


def _window_bounds(
    duration: float,
    density_sec: float,
) -> list[tuple[float, float]]:
    if duration >= density_sec:
        full_windows = int(math.floor(duration / density_sec))
        tail_sec = duration - full_windows * density_sec
        window_count = max(
            1,
            full_windows + (1 if tail_sec >= 20.0 else 0),
        )
    else:
        window_count = 1
    windows: list[tuple[float, float]] = []
    for window in range(window_count):
        window_start = window * density_sec
        window_end = min((window + 1) * density_sec, duration)
        if window_end > window_start:
            windows.append((window_start, window_end))
    return windows


def _forced_fill_slot(
    transcript: EditedTranscript,
    *,
    start: float,
    end: float,
    kind: BrollKind,
    motion: KenBurnsMotion,
    window_index: int,
) -> BrollSlotSuggestion:
    sentence = _sentence_at(transcript, (start + end) / 2.0)
    if sentence is not None:
        text = _sentence_text(sentence)
        terms = _content_terms(text)
        score, _terms2, signals = _score(sentence)
        anchor_word, anchor_sec, covered = _anchor_fields(
            transcript, sentence, start, end
        )
    else:
        text = _covered_text(transcript, start, end)
        terms = _content_terms(text)
        score, signals = 0.5, ["density_fill"]
        anchor_word, anchor_sec, covered = "", (start + end) / 2.0, text
    return _make_slot(
        start=round(float(start), 6),
        end=round(float(end), 6),
        kind=kind,
        motion=motion,
        text=text,
        terms=terms,
        score=score,
        signals=signals,
        anchor_word=anchor_word,
        anchor_word_sec=float(anchor_sec),
        covered_text=covered,
        window_index=window_index,
    )


def _fill_paired_window_slots(
    transcript: EditedTranscript,
    slots: list[BrollSlotSuggestion],
    *,
    duration: float,
    density_sec: float,
    slot_duration_sec: float,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
    scene_map: SceneMap | None,
    avoid_screen_recording: bool,
    occupancy: Any,
    warnings_out: list[str] | None,
) -> list[BrollSlotSuggestion]:
    """Second pass: close 1 video + 1 image per eligible window."""
    filled = list(slots)
    screen_windows = (
        _screen_windows(scene_map) if avoid_screen_recording else []
    )
    occupancy_windows = _occupancy_windows(occupancy)
    required = max(
        float(min_slot_duration_sec),
        _minimum_slot_floor(duration),
    )
    fill_gap = 0.8
    windows = _window_bounds(duration, density_sec)
    for window_index, (win_start, win_end) in enumerate(windows):
        present = {
            item.recommended_kind
            for item in filled
            if item.start_sec < win_end and item.end_sec > win_start
        }
        missing = [
            kind
            for kind in ("video", "image")
            if kind not in present
        ]
        if not missing:
            continue
        allow_start = max(
            win_start, min(float(skip_initial_sec), win_end)
        )
        base_blockers = [*screen_windows, *occupancy_windows]
        for kind in missing:
            blockers = list(base_blockers)
            for existing in filled:
                blockers.append(
                    (
                        float(existing.start_sec) - fill_gap,
                        float(existing.end_sec) + fill_gap,
                    )
                )
            motion = _MOTIONS[
                (window_index * 2 + (0 if kind == "video" else 1))
                % len(_MOTIONS)
            ]
            chosen: BrollSlotSuggestion | None = None
            for gap_start, gap_end in _free_intervals(
                allow_start, win_end, blockers
            ):
                if gap_end - gap_start < required - 1e-9:
                    continue
                slot = _best_slot_in_half(
                    transcript,
                    half_start=gap_start,
                    half_end=gap_end,
                    kind=kind,
                    motion=motion,
                    slot_duration_sec=slot_duration_sec,
                    skip_initial_sec=skip_initial_sec,
                    pre_roll_sec=pre_roll_sec,
                    variable_pacing=variable_pacing,
                    min_slot_duration_sec=min_slot_duration_sec,
                    max_slot_duration_sec=max_slot_duration_sec,
                    window_index=window_index,
                )
                if slot is None:
                    slot = _anchor_slot(
                        transcript,
                        half_start=gap_start,
                        half_end=gap_end,
                        kind=kind,
                        motion=motion,
                        slot_duration_sec=slot_duration_sec,
                        skip_initial_sec=skip_initial_sec,
                        pre_roll_sec=pre_roll_sec,
                        variable_pacing=variable_pacing,
                        min_slot_duration_sec=min_slot_duration_sec,
                        max_slot_duration_sec=max_slot_duration_sec,
                        window_index=window_index,
                    )
                valid = (
                    slot is not None
                    and slot.end_sec - slot.start_sec >= required - 1e-9
                    and slot.start_sec >= win_start - 1e-9
                    and slot.end_sec <= win_end + 1e-9
                    and not _hits_windows(
                        float(slot.start_sec),
                        float(slot.end_sec),
                        base_blockers,
                    )
                    and all(
                        _interval_distance(
                            float(slot.start_sec),
                            float(slot.end_sec),
                            float(other.start_sec),
                            float(other.end_sec),
                        )
                        >= fill_gap - 1e-9
                        for other in filled
                    )
                )
                if not valid and slot is not None:
                    span = min(
                        gap_end - gap_start,
                        max(
                            required,
                            min(
                                float(max_slot_duration_sec),
                                max(
                                    float(slot_duration_sec),
                                    required,
                                ),
                            ),
                        ),
                    )
                    if span >= required - 1e-9:
                        forced = _forced_fill_slot(
                            transcript,
                            start=gap_start,
                            end=gap_start + span,
                            kind=kind,
                            motion=motion,
                            window_index=window_index,
                        )
                        if (
                            forced.end_sec - forced.start_sec
                            >= required - 1e-9
                            and not _hits_windows(
                                float(forced.start_sec),
                                float(forced.end_sec),
                                base_blockers,
                            )
                        ):
                            slot = forced
                            valid = True
                if valid and slot is not None:
                    chosen = slot
                    break
            if chosen is not None:
                filled.append(chosen)
            elif (
                warnings_out is not None
                and screen_windows
                and any(
                    start < win_end and end > win_start
                    for start, end in screen_windows
                )
                and "broll_windows_screen_skipped" not in warnings_out
            ):
                warnings_out.append("broll_windows_screen_skipped")
    return sorted(filled, key=lambda item: item.start_sec)


def suggest_broll_slots(
    transcript: EditedTranscript,
    *,
    max_slots: int = 0,
    min_gap_sec: float = 10.0,
    slot_duration_sec: float = 4.0,
    skip_initial_sec: float = 2.0,
    density_sec: float = 45.0,
    pair_video_and_image: bool = True,
    pre_roll_sec: float = DEFAULT_ANCHOR_LEAD_SEC,
    variable_pacing: bool = True,
    min_slot_duration_sec: float = 2.5,
    max_slot_duration_sec: float = 5.5,
    scene_map: SceneMap | None = None,
    avoid_screen_recording: bool = True,
    warnings_out: list[str] | None = None,
    occupancy: Any = None,
    coverage_mode: str = "sparse",
    slots_per_45s: int = 2,
) -> list[BrollSlotSuggestion]:
    """Suggest deterministic B-roll windows from edited sentences.

    With ``pair_video_and_image=True`` (default) every ``density_sec``
    window yields one ``video`` slot in its first half and one ``image``
    slot in its second half, guaranteeing at least that density.
    ``max_slots=0`` means unlimited (density-based); a positive value
    truncates keeping video/image balance.
    """
    if max_slots < 0:
        raise ValueError("invalid_max_slots")
    if slot_duration_sec <= 0:
        raise ValueError("invalid_slot_duration")
    if min_gap_sec < 0:
        raise ValueError("invalid_min_gap")
    if density_sec <= 0:
        raise ValueError("invalid_density")
    pre_roll_sec = max(0.0, min(0.35, float(pre_roll_sec)))
    if (
        min_slot_duration_sec < 0
        or max_slot_duration_sec < min_slot_duration_sec
    ):
        raise ValueError("invalid_slot_duration_bounds")
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return []
    if coverage_mode == "off":
        return []
    if coverage_mode == "full_cover":
        return _filter_min_slot_duration(
            _full_cover_slots(
                transcript,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
            ),
            duration,
        )
    if coverage_mode == "dense":
        dense_slots = _dense_slots(
            transcript,
            density_sec=density_sec,
            slots_per_45s=max(1, int(slots_per_45s)),
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
        )
        dense_slots = _drop_screen_slots(
            dense_slots,
            scene_map,
            avoid_screen_recording=avoid_screen_recording,
            warnings_out=warnings_out,
        )
        dense_slots = _drop_occupancy_slots(dense_slots, occupancy)
        dense_slots = _filter_min_slot_duration(dense_slots, duration)
        return _truncate_balanced(dense_slots, max_slots)
    if pair_video_and_image:
        slots = _paired_slots(
            transcript,
            duration=duration,
            density_sec=density_sec,
            min_gap_sec=min_gap_sec,
            slot_duration_sec=slot_duration_sec,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            scene_map=scene_map,
            avoid_screen_recording=avoid_screen_recording,
            warnings_out=warnings_out,
        )
        slots = _drop_screen_slots(
            slots,
            scene_map,
            avoid_screen_recording=avoid_screen_recording,
            warnings_out=warnings_out,
        )
        slots = _drop_occupancy_slots(slots, occupancy)
        slots = _filter_min_slot_duration(slots, duration)
        slots = _fill_paired_window_slots(
            transcript,
            slots,
            duration=duration,
            density_sec=density_sec,
            slot_duration_sec=slot_duration_sec,
            skip_initial_sec=skip_initial_sec,
            pre_roll_sec=pre_roll_sec,
            variable_pacing=variable_pacing,
            min_slot_duration_sec=min_slot_duration_sec,
            max_slot_duration_sec=max_slot_duration_sec,
            scene_map=scene_map,
            avoid_screen_recording=avoid_screen_recording,
            occupancy=occupancy,
            warnings_out=warnings_out,
        )
        return _truncate_balanced(slots, max_slots)
    legacy = _legacy_slots(
        transcript,
        max_slots=max_slots,
        min_gap_sec=min_gap_sec,
        slot_duration_sec=slot_duration_sec,
        skip_initial_sec=skip_initial_sec,
        pre_roll_sec=pre_roll_sec,
        variable_pacing=variable_pacing,
        min_slot_duration_sec=min_slot_duration_sec,
        max_slot_duration_sec=max_slot_duration_sec,
    )
    legacy = _drop_screen_slots(
        legacy,
        scene_map,
        avoid_screen_recording=avoid_screen_recording,
        warnings_out=warnings_out,
    )
    legacy = _drop_occupancy_slots(legacy, occupancy)
    return _filter_min_slot_duration(legacy, duration)


def _dense_slots(
    transcript: EditedTranscript,
    *,
    density_sec: float,
    slots_per_45s: int,
    skip_initial_sec: float,
    pre_roll_sec: float,
    variable_pacing: bool,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
) -> list[BrollSlotSuggestion]:
    """2-3 slots of min..max seconds per density window."""
    duration = float(transcript.edited_duration_sec)
    parts_n = max(1, min(4, int(slots_per_45s)))
    mid_duration = (min_slot_duration_sec + max_slot_duration_sec) / 2.0
    slots: list[BrollSlotSuggestion] = []
    window_start = 0.0
    window_index = 0
    while window_start < duration - 1e-9:
        window_end = min(duration, window_start + density_sec)
        window_len = window_end - window_start
        effective_parts = max(
            1,
            min(
                parts_n,
                int(window_len // max(1.0, min_slot_duration_sec)),
            ),
        )
        part_len = window_len / effective_parts
        for part in range(effective_parts):
            part_start = window_start + part * part_len
            part_end = window_start + (part + 1) * part_len
            kind: BrollKind = (
                "video"
                if (window_index * effective_parts + part) % 2 == 0
                else "image"
            )
            motion = _MOTIONS[
                (window_index * effective_parts + part)
                % len(_MOTIONS)
            ]
            slot = _best_slot_in_half(
                transcript,
                half_start=part_start,
                half_end=part_end,
                kind=kind,
                motion=motion,
                slot_duration_sec=mid_duration,
                skip_initial_sec=skip_initial_sec,
                pre_roll_sec=pre_roll_sec,
                variable_pacing=variable_pacing,
                min_slot_duration_sec=min_slot_duration_sec,
                max_slot_duration_sec=max_slot_duration_sec,
                window_index=window_index,
            )
            if slot is None:
                slot = _anchor_slot(
                    transcript,
                    half_start=part_start,
                    half_end=part_end,
                    kind=kind,
                    motion=motion,
                    slot_duration_sec=mid_duration,
                    skip_initial_sec=skip_initial_sec,
                    pre_roll_sec=pre_roll_sec,
                    variable_pacing=variable_pacing,
                    min_slot_duration_sec=min_slot_duration_sec,
                    max_slot_duration_sec=max_slot_duration_sec,
                    window_index=window_index,
                )
            if slot is None:
                continue
            if (
                slot.end_sec - slot.start_sec
                < min_slot_duration_sec - 1e-9
            ):
                new_start = max(
                    part_start,
                    min(
                        slot.start_sec,
                        part_end - min_slot_duration_sec,
                    ),
                )
                new_end = min(
                    part_end, new_start + min_slot_duration_sec
                )
                rounded_start = round(float(new_start), 6)
                rounded_end = round(float(new_end), 6)
                updated_anchor_sec = (
                    min(
                        max(
                            float(slot.anchor_word_sec),
                            rounded_start,
                        ),
                        rounded_end,
                    )
                    if slot.anchor_word
                    else float(slot.anchor_word_sec)
                )
                slot = slot.model_copy(
                    update={
                        "start_sec": rounded_start,
                        "end_sec": rounded_end,
                        "anchor_word_sec": updated_anchor_sec,
                        "anchor_lead_sec": _anchor_lead_for(
                            slot.anchor_word,
                            updated_anchor_sec,
                            rounded_start,
                        ),
                    }
                )
            if slot.end_sec <= slot.start_sec:
                continue
            slots.append(slot)
        window_start = window_end
        window_index += 1
    return sorted(slots, key=lambda item: item.start_sec)


def _sentence_at(
    transcript: EditedTranscript,
    at_sec: float,
) -> EditedSentence | None:
    for sentence in transcript.sentences:
        if (
            sentence.edited_start_sec <= at_sec
            < sentence.edited_end_sec
        ):
            return sentence
    return None


def _full_cover_slots(
    transcript: EditedTranscript,
    *,
    min_slot_duration_sec: float,
    max_slot_duration_sec: float,
) -> list[BrollSlotSuggestion]:
    """Contiguous 100% coverage in min..max blocks (zero gaps)."""
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return []
    target = min(
        max(
            (min_slot_duration_sec + max_slot_duration_sec) / 2.0,
            min_slot_duration_sec,
        ),
        max_slot_duration_sec,
    )
    boundaries = [0.0]
    cursor = 0.0
    sentence_starts = sorted(
        float(sentence.edited_start_sec)
        for sentence in transcript.sentences
    )
    while cursor < duration - 1e-9:
        remaining = duration - cursor
        if remaining <= max_slot_duration_sec:
            end = duration
        else:
            end = cursor + target
            snapped = [
                point
                for point in sentence_starts
                if abs(point - end) <= 1.0
                and point > cursor + min_slot_duration_sec * 0.5
                and point < cursor + max_slot_duration_sec
            ]
            if snapped:
                end = min(
                    snapped,
                    key=lambda point: abs(point - end),
                )
            if duration - end < 3.0:
                end = duration
            end = max(end, cursor + min_slot_duration_sec)
            end = min(end, cursor + max_slot_duration_sec)
            if duration - end < 3.0:
                end = duration
        boundaries.append(round(float(end), 6))
        cursor = float(end)
    slots: list[BrollSlotSuggestion] = []
    for index in range(len(boundaries) - 1):
        block_start = boundaries[index]
        block_end = boundaries[index + 1]
        if block_end <= block_start:
            continue
        kind: BrollKind = "video" if index % 2 == 0 else "image"
        motion = _MOTIONS[index % len(_MOTIONS)]
        midpoint = (block_start + block_end) / 2.0
        sentence = _sentence_at(transcript, midpoint)
        if sentence is not None:
            anchor_word, anchor_sec, covered = _anchor_fields(
                transcript, sentence, block_start, block_end
            )
            text = _sentence_text(sentence)
            terms = _content_terms(text)
            score, _terms2, signals = _score(sentence)
        else:
            anchor_word, anchor_sec, covered = "", midpoint, ""
            text = _covered_text(transcript, block_start, block_end)
            terms = _content_terms(text)
            score, signals = 0.5, ["full_cover"]
        slot = _make_slot(
            start=block_start,
            end=block_end,
            kind=kind,
            motion=motion,
            text=text,
            terms=terms,
            score=score,
            signals=signals,
            anchor_word=anchor_word,
            anchor_word_sec=anchor_sec,
            covered_text=covered,
            window_index=index,
        )
        slots.append(
            slot.model_copy(update={"transition": "cut"})
        )
    return slots
````

## File: vf-broll/tests/conftest.py
````python
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_media_pool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "media-pool")
    )
````

## File: vf-broll/tests/test_broll_phase1_providers_and_motion.py
````python
from __future__ import annotations

import ast
import json
import sys
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError
from vf_core.contracts import EditedTranscript, EditedWord
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import KdenliveTransformKeyframe

import vf_broll
from vf_broll.models import BrollCandidate, BrollPlacement, BrollSlotSuggestion
from vf_broll.motion import build_ken_burns_keyframes
from vf_broll.providers import (
    _download_with_limit,
    download_candidate,
    providers_status,
    search_broll,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
    "fastmcp",
    "httpx",
    "numpy",
    "PIL",
    "pydantic",
    "vf_core",
}


def _png_bytes(width: int, height: int) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), (200, 30, 40)).save(
        buffer,
        format="PNG",
    )
    return buffer.getvalue()


def _write_png(path: Path, width: int, height: int) -> Path:
    path.write_bytes(_png_bytes(width, height))
    return path


def _write_mp4(path: Path, *, seconds: float = 2.0) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=green:s=1280x720:d={seconds}:r=30",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=330:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            str(path),
        ],
        timeout=120.0,
        stage="broll_test_video",
    )
    return path


def test_broll_isolated_from_sibling_packages() -> None:
    source_dir = Path(vf_broll.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.level == 0
            ):
                modules = [node.module]
            for module in modules:
                top = module.split(".", 1)[0]
                assert top not in {"vf_cut", "vf_captions"}
                assert (
                    top in sys.stdlib_module_names
                    or top in _ALLOWED_THIRD_PARTY
                ), f"{path}:{module}"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'vf-broll = "vf_broll.cli:main"' in pyproject
    assert 'vf-broll-mcp = "vf_broll.mcp_server:main"' in pyproject


def test_contracts_and_placement_validation() -> None:
    placement = BrollPlacement(
        asset_id="broll_1",
        local_path="/tmp/a.png",
        kind="image",
        start_sec=0.5,
        end_sec=2.5,
    )
    assert placement.motion == "zoom_in"
    assert placement.zoom_factor == 1.06
    assert placement.approved is True
    assert placement.anchor_lead_sec == 0.5
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="broll_1",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
            anchor_lead_sec=1.1,
        )
    with pytest.raises(
        ValidationError,
        match="placement_invalid_bounds",
    ):
        BrollPlacement(
            asset_id="broll_1",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=2.5,
            end_sec=2.5,
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="bad id!",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="broll_1",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
            zoom_factor=1.5,
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="broll_1",
            local_path="",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
        )
    slot = BrollSlotSuggestion(
        start_sec=1.0,
        end_sec=2.0,
        suggested_queries=["cidade", "rua"],
    )
    assert slot.recommended_kind == "video"
    assert slot.anchor_lead_sec == 0.5
    with pytest.raises(ValidationError):
        BrollSlotSuggestion(
            start_sec=1.0,
            end_sec=2.0,
            suggested_queries=["city street"],
            anchor_lead_sec=1.1,
        )
    with pytest.raises(ValidationError, match="slot_invalid_bounds"):
        BrollSlotSuggestion(
            start_sec=2.0,
            end_sec=2.0,
            suggested_queries=["x"],
        )


def _expected_keyframes(
    motion: str,
    canvas_width: int,
    canvas_height: int,
    duration_frames: int,
    zoom_factor: float,
) -> list[dict[str, object]]:
    scaled_width = int(round(canvas_width * zoom_factor))
    scaled_height = int(round(canvas_height * zoom_factor))
    dx = scaled_width - canvas_width
    dy = scaled_height - canvas_height
    end = max(1, duration_frames - 1)
    center_x = -dx // 2
    center_y = -dy // 2

    def frame(
        offset: int,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> dict[str, object]:
        return {
            "frame_offset": offset,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "opacity": 1.0,
            "rotation": 0.0,
        }

    if motion == "static":
        return [frame(0, 0, 0, canvas_width, canvas_height)]
    if motion == "zoom_in":
        return [
            frame(0, 0, 0, canvas_width, canvas_height),
            frame(
                end,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "zoom_out":
        return [
            frame(
                0,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
            frame(end, 0, 0, canvas_width, canvas_height),
        ]
    if motion == "pan_left":
        return [
            frame(0, 0, center_y, scaled_width, scaled_height),
            frame(
                end,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    return [
        frame(0, -dx, center_y, scaled_width, scaled_height),
        frame(end, 0, center_y, scaled_width, scaled_height),
    ]


@pytest.mark.parametrize(
    ("motion", "canvas_width", "canvas_height"),
    [
        ("zoom_in", 1920, 1080),
        ("zoom_out", 1920, 1080),
        ("pan_left", 1920, 1080),
        ("pan_right", 1920, 1080),
        ("static", 1920, 1080),
        ("zoom_in", 1080, 1920),
        ("zoom_out", 1080, 1920),
        ("pan_left", 1080, 1920),
        ("pan_right", 1080, 1920),
        ("static", 1080, 1920),
    ],
)
def test_ken_burns_exact_geometry(
    motion: str,
    canvas_width: int,
    canvas_height: int,
) -> None:
    keyframes = build_ken_burns_keyframes(
        motion,  # type: ignore[arg-type]
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        duration_frames=120,
        zoom_factor=1.06,
    )
    expected = _expected_keyframes(
        motion,
        canvas_width,
        canvas_height,
        120,
        1.06,
    )
    assert keyframes == expected
    for keyframe in keyframes:
        parsed = KdenliveTransformKeyframe.model_validate(keyframe)
        assert parsed.opacity == 1.0
    if motion == "static":
        assert len(keyframes) == 1
        return
    for keyframe in keyframes:
        assert keyframe["x"] <= 0
        assert keyframe["y"] <= 0
        assert keyframe["x"] + keyframe["width"] >= canvas_width
        assert keyframe["y"] + keyframe["height"] >= canvas_height
    if motion == "pan_left":
        assert keyframes[0]["x"] == 0
        assert keyframes[-1]["x"] == -(
            keyframes[0]["width"] - canvas_width
        )
    if motion == "pan_right":
        assert keyframes[0]["x"] == -(
            keyframes[0]["width"] - canvas_width
        )
        assert keyframes[-1]["x"] == 0


def test_ken_burns_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="invalid_canvas"):
        build_ken_burns_keyframes(
            "zoom_in",
            canvas_width=0,
            canvas_height=1080,
            duration_frames=30,
        )
    with pytest.raises(ValueError, match="invalid_duration_frames"):
        build_ken_burns_keyframes(
            "zoom_in",
            canvas_width=1920,
            canvas_height=1080,
            duration_frames=0,
        )
    with pytest.raises(ValueError, match="invalid_zoom_factor"):
        build_ken_burns_keyframes(
            "zoom_in",
            canvas_width=1920,
            canvas_height=1080,
            duration_frames=30,
            zoom_factor=0.9,
        )
    with pytest.raises(ValueError, match="unknown_ken_burns_motion"):
        build_ken_burns_keyframes(
            "spin",  # type: ignore[arg-type]
            canvas_width=1920,
            canvas_height=1080,
            duration_frames=30,
        )


def test_keyless_fallback_downloads_openverse_and_wikimedia(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    status = providers_status()
    assert status["pexels"]["configured"] is False
    assert status["pixabay"]["configured"] is False
    assert status["openverse"] == {
        "configured": True,
        "requires_key": False,
    }
    assert status["wikimedia"] == {
        "configured": True,
        "requires_key": False,
    }
    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-1",
                            "title": "Cidade",
                            "license": "cc0",
                            "url": "https://cdn.test/ov.png",
                            "foreign_landing_url": (
                                "https://openverse.test/ov"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        if url.startswith("https://commons.wikimedia.org/w/api.php"):
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": {
                                "pageid": 1,
                                "title": "File:Cidade.jpg",
                                "imageinfo": [
                                    {
                                        "url": (
                                            "https://cdn.test/wm.png"
                                        ),
                                        "width": 1024,
                                        "height": 768,
                                        "mime": "image/jpeg",
                                        "descriptionurl": (
                                            "https://commons.test/1"
                                        ),
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        transport=httpx.MockTransport(handler),
    )
    assert [candidate.provider for candidate in candidates] == [
        "openverse",
        "wikimedia",
    ]
    assert [
        warning
        for warning in warnings
        if not warning.startswith(
            "broll_image_below_hd_resolution:"
        )
    ] == []
    assert len(
        [
            warning
            for warning in warnings
            if warning.startswith(
                "broll_image_below_hd_resolution:"
            )
        ]
    ) == 2
    for candidate in candidates:
        assert Path(candidate.local_path).is_file()
        assert candidate.local_path.endswith(".png")
        assert (candidate.width, candidate.height) == (800, 600)
        assert candidate.query == "cidade"


def test_pexels_429_falls_back_to_openverse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PEXELS_API_KEY", "secret")
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.pexels.com/"):
            return httpx.Response(429, json={"error": "rate limited"})
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-2",
                            "title": "Rua",
                            "license": "by",
                            "url": "https://cdn.test/ov2.png",
                            "foreign_landing_url": (
                                "https://openverse.test/ov2"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "rua",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        transport=httpx.MockTransport(handler),
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert any(
        "pexels" in warning and "429" in warning
        for warning in warnings
    )


def test_local_media_dir_finds_real_files(tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    video = _write_mp4(media / "clipe.mp4")
    _write_png(media / "foto.png", 800, 600)
    _write_png(media / "tiny.png", 100, 100)

    videos, video_warnings = search_broll(
        "local",
        tmp_path / "video-out",
        kind="video",
        local_media_dir=media,
        providers=["local"],
    )
    assert video_warnings == []
    assert len(videos) == 1
    assert videos[0].provider == "local"
    assert Path(videos[0].local_path) == video.resolve()
    assert (videos[0].width, videos[0].height) == (1280, 720)
    assert 1.8 <= videos[0].duration_sec <= 2.2

    images, image_warnings = search_broll(
        "local",
        tmp_path / "image-out",
        kind="image",
        local_media_dir=media,
        providers=["local"],
    )
    assert any(
        warning.startswith("broll_image_below_hd_resolution:")
        for warning in image_warnings
    )
    assert len(images) == 1
    assert images[0].provider == "local"
    assert Path(images[0].local_path).name == "foto.png"
    assert (images[0].width, images[0].height) == (800, 600)


def test_local_fallback_when_keyless_network_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    media = tmp_path / "media"
    media.mkdir()
    _write_png(media / "foto.png", 800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    candidates, warnings = search_broll(
        "local",
        tmp_path / "out",
        kind="image",
        local_media_dir=media,
        transport=httpx.MockTransport(handler),
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "local"
    assert any("openverse" in warning for warning in warnings)
    assert any("wikimedia" in warning for warning in warnings)


def test_image_download_converts_webp_to_rgb_png(
    tmp_path: Path,
) -> None:
    buffer = BytesIO()
    Image.new("RGB", (800, 600), (10, 20, 30)).save(
        buffer,
        format="WEBP",
    )
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=buffer.getvalue())
    )
    candidate = BrollCandidate(
        candidate_id="webp",
        kind="image",
        provider="wikimedia",
        download_url="https://cdn.test/webp.webp",
    )
    downloaded = download_candidate(
        candidate,
        tmp_path / "out",
        transport=transport,
    )
    path = Path(downloaded.local_path)
    assert path.suffix == ".png"
    with Image.open(path) as image:
        assert image.format == "PNG"
        assert image.mode == "RGB"
        assert image.size == (800, 600)


def test_download_rejects_corrupt_and_small_images(
    tmp_path: Path,
) -> None:
    candidate = BrollCandidate(
        candidate_id="bad",
        kind="image",
        provider="openverse",
        download_url="https://cdn.test/bad.png",
    )
    corrupt = httpx.MockTransport(
        lambda request: httpx.Response(200, content=b"not an image")
    )
    with pytest.raises(ValueError, match="invalid_image_asset"):
        download_candidate(
            candidate,
            tmp_path / "bad",
            transport=corrupt,
        )
    assert not [
        path
        for path in (tmp_path / "bad").iterdir()
        if path.is_file()
    ]
    small = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            content=_png_bytes(100, 100),
        )
    )
    with pytest.raises(
        ValueError,
        match="asset_below_min_resolution",
    ):
        download_candidate(
            candidate,
            tmp_path / "small",
            transport=small,
        )


def _archive_handler(
    video_bytes: bytes,
    *,
    query: str = "ocean",
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "archive.org/advancedsearch.php" in url:
            if "cinematic" in url:
                return httpx.Response(
                    200,
                    json={"response": {"docs": []}},
                )
            return httpx.Response(
                200,
                json={
                    "response": {
                        "docs": [
                            {
                                "identifier": "ocean_item",
                                "title": "Ocean Waves",
                                "duration": "0:02",
                            }
                        ]
                    }
                },
            )
        if "archive.org/metadata/" in url:
            return httpx.Response(
                200,
                json={
                    "metadata": {
                        "title": "Ocean Waves",
                        "license": "publicdomain",
                        "duration": "0:02",
                    },
                    "files": [
                        {"name": "ocean_big.mp4", "size": "99999999"},
                        {"name": "ocean_small.mp4", "size": "4096"},
                        {"name": "ocean_thumb.jpg", "size": "1024"},
                    ],
                },
            )
        return httpx.Response(200, content=video_bytes)

    return httpx.MockTransport(handler)


def test_archive_video_keyless_provider(tmp_path: Path) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["archive"],
        transport=_archive_handler(video_bytes),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "archive"
    assert candidates[0].license == "CC0"
    assert candidates[0].download_url.endswith("ocean_small.mp4")
    assert Path(candidates[0].local_path).is_file()


def test_nasa_video_keyless_provider(tmp_path: Path) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "images-api.nasa.gov/search" in url:
            return httpx.Response(
                200,
                json={
                    "collection": {
                        "items": [
                            {
                                "href": "https://nasa.test/collection.json",
                                "data": [
                                    {
                                        "media_type": "video",
                                        "nasa_id": "earth001",
                                        "title": "Earthorbit",
                                    }
                                ],
                            }
                        ]
                    }
                },
            )
        if "nasa.test/collection.json" in url:
            return httpx.Response(
                200,
                json=[
                    "https://cdn.test/earth_preview.mp4",
                    "https://cdn.test/earth_orig.mp4",
                ],
            )
        return httpx.Response(200, content=video_bytes)

    candidates, warnings = search_broll(
        "earth orbit",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["nasa"],
        transport=httpx.MockTransport(handler),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "nasa"
    assert candidates[0].license == "Public Domain"
    assert candidates[0].download_url.endswith("earth_orig.mp4")


def test_wikimedia_video_user_agent_and_imageinfo(
    tmp_path: Path,
) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    seen: list[tuple[dict[str, str], dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                dict(request.headers),
                dict(request.url.params),
            )
        )
        url = str(request.url)
        if "commons.wikimedia.org" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "9": {
                                "pageid": 9,
                                "title": "File:Ocean.webm",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/wm.mp4",
                                        "width": 1280,
                                        "height": 720,
                                        "mime": "video/mp4",
                                        "duration": 2.0,
                                        "descriptionurl": (
                                            "https://commons.test/9"
                                        ),
                                        "extmetadata": {
                                            "LicenseShortName": {
                                                "value": "CC0"
                                            }
                                        },
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        return httpx.Response(200, content=video_bytes)

    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["wikimedia"],
        transport=httpx.MockTransport(handler),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "wikimedia"
    assert seen
    headers, params = seen[0]
    assert params.get("prop") == "imageinfo"
    assert "filetype:video" in params.get("gsrsearch", "")
    user_agent = headers.get("user-agent", "")
    assert user_agent.startswith("VFStudio/2.0 (")
    assert headers.get("api-user-agent") == user_agent


def test_video_short_query_fallback(tmp_path: Path) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    candidates, warnings = search_broll(
        "ocean waves cinematic",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["archive"],
        transport=_archive_handler(video_bytes),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "archive"
    assert candidates[0].query == "ocean waves cinematic"


def test_openverse_504_retries_then_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(800, 600)
    calls = {"openverse": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            calls["openverse"] += 1
            if calls["openverse"] < 3:
                return httpx.Response(504, json={"error": "gateway timeout"})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-retry",
                            "title": "Cidade",
                            "creator": None,
                            "license": "by",
                            "license_version": "4.0",
                            "url": "https://cdn.test/retry.png",
                            "foreign_landing_url": (
                                "https://openverse.test/retry"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )

    assert calls["openverse"] == 3
    assert len(candidates) == 1
    assert candidates[0].creator == "Unknown"
    assert candidates[0].license_version == "4.0"
    assert candidates[0].relevance_score == pytest.approx(1.0)


def test_overfetch_skips_wrong_orientation_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    seen_page_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            seen_page_sizes.append(int(request.url.params.get("page_size", 0)))
            results = []
            for index in range(3):
                results.append(
                    {
                        "id": f"ov-portrait-{index}",
                        "title": "Cidade vertical",
                        "license": "cc0",
                        "url": f"https://cdn.test/p{index}.png",
                        "foreign_landing_url": (
                            f"https://openverse.test/p{index}"
                        ),
                        "width": 600,
                        "height": 800,
                    }
                )
            for index in range(2):
                results.append(
                    {
                        "id": f"ov-landscape-{index}",
                        "title": "Cidade horizontal",
                        "license": "cc0",
                        "url": f"https://cdn.test/l{index}.png",
                        "foreign_landing_url": (
                            f"https://openverse.test/l{index}"
                        ),
                        "width": 800,
                        "height": 600,
                    }
                )
            return httpx.Response(200, json={"results": results})
        if url.startswith("https://cdn.test/p"):
            return httpx.Response(200, content=_png_bytes(600, 800))
        if url.startswith("https://cdn.test/l"):
            return httpx.Response(200, content=_png_bytes(800, 600))
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )

    assert seen_page_sizes and seen_page_sizes[0] >= 12
    assert len(candidates) == 2
    assert all(candidate.width >= candidate.height for candidate in candidates)
    assert any("orientation" in warning for warning in warnings)


def test_relevance_drops_offtopic_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-goggles",
                            "title": "Google Goggles invention history",
                            "license": "cc0",
                            "url": "https://cdn.test/goggles.png",
                            "foreign_landing_url": (
                                "https://openverse.test/goggles"
                            ),
                            "width": 800,
                            "height": 600,
                        },
                        {
                            "id": "ov-datacenter",
                            "title": "data center server room racks",
                            "license": "cc0",
                            "url": "https://cdn.test/dc.png",
                            "foreign_landing_url": (
                                "https://openverse.test/dc"
                            ),
                            "width": 800,
                            "height": 600,
                        },
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=_png_bytes(800, 600))
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "data center server room",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )

    assert [candidate.candidate_id for candidate in candidates] == [
        "openverse-ov-datacenter"
    ]
    assert candidates[0].relevance_score == pytest.approx(1.0)
    assert any("low_relevance_match" in warning for warning in warnings)


def test_wikimedia_creator_license_version_and_truncated_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://commons.wikimedia.org/w/api.php"):
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "7": {
                                "pageid": 7,
                                "title": "File:Cidade.jpg",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/wm2.png",
                                        "width": 1024,
                                        "height": 768,
                                        "mime": "image/jpeg",
                                        "descriptionurl": (
                                            "https://commons.wikimedia.org/wiki/"
                                            "File:City.jpg..."
                                        ),
                                        "extmetadata": {
                                            "LicenseShortName": {
                                                "value": "CC BY-SA 4.0"
                                            },
                                            "Artist": {
                                                "value": (
                                                    '<a href="https://example.test">'
                                                    "Ada Lovelace</a>"
                                                )
                                            },
                                        },
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=_png_bytes(1024, 768))
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["wikimedia"],
        transport=httpx.MockTransport(handler),
    )

    assert len(candidates) == 1
    assert candidates[0].creator == "Ada Lovelace"
    assert candidates[0].license == "CC BY-SA"
    assert candidates[0].license_version == "4.0"
    assert candidates[0].source_url == ""


def test_download_head_over_40mb_rejected_before_get(
    tmp_path: Path,
) -> None:
    calls = {"head": 0, "get": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            calls["head"] += 1
            return httpx.Response(
                200,
                headers={"content-length": str(41 * 1024 * 1024)},
            )
        calls["get"] += 1
        return httpx.Response(200, content=b"x" * 1024)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(ValueError, match="broll_video_too_large"):
        _download_with_limit(
            client,
            "https://cdn.test/huge.mp4",
            tmp_path / "huge.mp4.tmp",
            is_video=True,
        )
    assert calls["head"] == 1
    assert calls["get"] == 0


def test_archive_video_over_180s_rejected(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "archive.org/advancedsearch.php" in url:
            return httpx.Response(
                200,
                json={
                    "response": {
                        "docs": [
                            {
                                "identifier": "long_item",
                                "title": "Long Ocean Film",
                                "duration": "3:30",
                            }
                        ]
                    }
                },
            )
        if "archive.org/metadata/" in url:
            return httpx.Response(
                200,
                json={
                    "metadata": {
                        "title": "Long Ocean Film",
                        "license": "publicdomain",
                        "duration": "3:30",
                    },
                    "files": [
                        {"name": "long.mp4", "size": "4096"},
                    ],
                },
            )
        return httpx.Response(200, content=b"video-bytes")

    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["archive"],
        transport=httpx.MockTransport(handler),
    )

    assert candidates == []
    assert any(
        "broll_video_too_long" in warning for warning in warnings
    )


def test_search_persists_broll_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cat",
                            "title": "Cidade",
                            "creator": "Ada Lovelace",
                            "license": "cc0",
                            "url": "https://cdn.test/cat.png",
                            "foreign_landing_url": (
                                "https://openverse.test/cat"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )

    assert len(candidates) == 1
    catalog = json.loads(
        (tmp_path / "out" / "broll_catalog.json").read_text(
            encoding="utf-8"
        )
    )
    entry = catalog[candidates[0].candidate_id]
    assert entry["creator"] == "Ada Lovelace"
    assert Path(entry["local_path"]).is_file()


def test_search_downloads_into_broll_pool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-pool",
                            "title": "Cidade",
                            "creator": "Ada Lovelace",
                            "license": "cc0",
                            "url": "https://cdn.test/pool.png",
                            "foreign_landing_url": (
                                "https://openverse.test/pool"
                            ),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )

    assert len(candidates) == 1
    local = Path(candidates[0].local_path)
    assert local.parent.name == "broll_pool"
    assert local.is_file()
    root_media = [
        path
        for path in (tmp_path / "out").iterdir()
        if path.is_file()
        and path.suffix.lower()
        in {".mp4", ".webm", ".png", ".jpg", ".jpeg", ".webp"}
    ]
    assert root_media == []


def test_nasa_blocked_non_space_unless_explicit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    nasa_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "images-api.nasa.gov/search" in url:
            nasa_calls["count"] += 1
            return httpx.Response(
                200,
                json={
                    "collection": {
                        "items": [
                            {
                                "href": (
                                    "https://nasa.test/collection.json"
                                ),
                                "data": [
                                    {
                                        "media_type": "video",
                                        "nasa_id": "earth001",
                                        "title": "Earth orbit",
                                    }
                                ],
                            }
                        ]
                    }
                },
            )
        if "nasa.test/collection.json" in url:
            return httpx.Response(
                200,
                json=[
                    "https://cdn.test/earth_preview.mp4",
                    "https://cdn.test/earth_orig.mp4",
                ],
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=video_bytes)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    blocked, _warnings = search_broll(
        "computer work",
        tmp_path / "blocked out",
        kind="video",
        orientation="landscape",
        limit=1,
        transport=transport,
    )
    assert blocked == []
    assert nasa_calls["count"] == 0

    allowed, _warnings = search_broll(
        "computer work",
        tmp_path / "allowed out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["nasa"],
        transport=transport,
    )
    assert nasa_calls["count"] >= 1
    assert len(allowed) == 1
    assert allowed[0].provider == "nasa"


def test_local_video_below_960_rejected(tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    small = media / "small.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=640x360:d=2:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(small),
        ],
        timeout=120.0,
        stage="broll_small_video",
    )

    candidates, warnings = search_broll(
        "small",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        local_media_dir=media,
        providers=["local"],
    )

    assert candidates == []
    assert any(
        "asset_below_min_resolution" in warning for warning in warnings
    )


def test_unsplash_search_with_download_location_ping(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", "test-key")
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)
    pings = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.unsplash.com/search/photos" in url:
            assert request.headers.get("Authorization") == (
                "Client-ID test-key"
            )
            assert request.headers.get("Accept-Version") == "v1"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "photo1",
                            "alt_description": "Ocean waves",
                            "width": 1280,
                            "height": 720,
                            "user": {"name": "Ada Lovelace"},
                            "urls": {
                                "raw": "https://cdn.test/photo.png"
                            },
                            "links": {
                                "html": "https://unsplash.test/p1",
                                "download_location": (
                                    "https://unsplash.test/dl"
                                ),
                            },
                        }
                    ]
                },
            )
        if "unsplash.test/dl" in url:
            pings["count"] += 1
            return httpx.Response(200)
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "ocean",
        tmp_path / "unsplash out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["unsplash"],
        transport=httpx.MockTransport(handler),
    )

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.provider == "unsplash"
    assert candidate.license == "Unsplash"
    assert candidate.attribution_required is True
    assert candidate.creator == "Ada Lovelace"
    assert candidate.source_url == "https://unsplash.test/p1"
    assert pings["count"] == 1
    assert Path(candidate.local_path).is_file()


def _coverr_handler(
    video_bytes: bytes, calls: dict[str, int]
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "coverr.co/api/videos" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "videos": [
                        {
                            "id": 1,
                            "title": "Ocean waves",
                            "duration": 12,
                            "download_url": (
                                "https://cdn.test/coverr1.mp4"
                            ),
                            "is_ai": False,
                        },
                        {
                            "id": 2,
                            "title": "Ocean storm",
                            "duration": 9,
                            "download_url": (
                                "https://cdn.test/coverr2.mp4"
                            ),
                            "is_ai": True,
                        },
                    ]
                },
            )
        return httpx.Response(200, content=video_bytes)

    return httpx.MockTransport(handler)


def test_coverr_filters_ai_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    calls = {"api": 0}
    transport = _coverr_handler(video_bytes, calls)

    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "coverr out",
        kind="video",
        orientation="landscape",
        limit=5,
        providers=["coverr"],
        transport=transport,
    )
    assert [c.candidate_id for c in candidates] == ["coverr-1"]
    assert candidates[0].license == "Coverr"
    assert candidates[0].attribution_required is True
    assert "coverr_filtered_ai_videos" in warnings

    allowed, _warnings = search_broll(
        "ocean",
        tmp_path / "coverr ai out",
        kind="video",
        orientation="landscape",
        limit=5,
        providers=["coverr"],
        allow_ai_generated=True,
        transport=transport,
    )
    assert {c.candidate_id for c in allowed} == {
        "coverr-1",
        "coverr-2",
    }


def test_search_cache_hit_skips_second_http_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)
    calls = {"api": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cache",
                            "title": "Cidade",
                            "creator": "Ada Lovelace",
                            "license": "cc0",
                            "url": "https://cdn.test/cache.png",
                            "foreign_landing_url": (
                                "https://openverse.test/cache"
                            ),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    transport = httpx.MockTransport(handler)
    first, _w1 = search_broll(
        "cidade",
        tmp_path / "cache out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
    )
    assert calls["api"] == 1
    second, _w2 = search_broll(
        "cidade",
        tmp_path / "cache out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
    )
    assert second[0].candidate_id == first[0].candidate_id
    assert calls["api"] == 1


def test_all_ten_motion_presets_cover_canvas() -> None:
    motions = [
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "tilt_up",
        "tilt_down",
        "diagonal_kb",
        "slide_in_right",
        "slide_in_bottom",
        "static",
    ]
    for motion in motions:
        keyframes = build_ken_burns_keyframes(
            motion,  # type: ignore[arg-type]
            canvas_width=1280,
            canvas_height=720,
            duration_frames=90,
        )
        assert keyframes
        offsets = [int(item["frame_offset"]) for item in keyframes]
        assert offsets == sorted(set(offsets))
        assert offsets[0] == 0
        last = keyframes[-1]
        if motion.startswith("slide_in"):
            assert keyframes[0]["opacity"] == 0.0
            assert keyframes[1]["frame_offset"] == 9
            assert keyframes[1]["opacity"] == 1.0
            continue
        assert int(last["x"]) <= 0
        assert int(last["y"]) <= 0
        assert int(last["x"]) + int(last["width"]) >= 1280
        assert int(last["y"]) + int(last["height"]) >= 720


def test_search_broll_batch_one_client_and_fullhd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_broll.providers as providers_module
    from vf_broll.providers import search_broll_batch

    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    image_bytes = _png_bytes(1280, 720)
    client_builds = {"count": 0}
    original_build = providers_module._build_client

    def counting_build(transport=None):
        client_builds["count"] += 1
        return original_build(transport)

    monkeypatch.setattr(
        providers_module, "_build_client", counting_build
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/"):
            query = request.url.params.get("q", "")
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 7,
                            "tags": f"{query} scene",
                            "user": "Ada",
                            "pageURL": "https://pixabay.test/p/7",
                            "fullHDURL": (
                                f"https://cdn.test/full-{query}.png"
                            ),
                            "largeImageURL": (
                                f"https://cdn.test/large-{query}.png"
                            ),
                            "imageWidth": 1280,
                            "imageHeight": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    results, warnings = search_broll_batch(
        ["alpha scene", "beta scene", ""],
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert client_builds["count"] == 1
    assert [
        warning
        for warning in warnings
        if not warning.startswith(
            "broll_image_below_hd_resolution:"
        )
    ] == ["missing_broll_query"]
    assert any(
        warning.startswith("broll_image_below_hd_resolution:")
        for warning in warnings
    )
    assert len(results) == 3
    assert results[2]["items"] == []
    for entry in results[:2]:
        assert len(entry["items"]) == 1
        candidate = entry["items"][0]
        assert candidate.download_url.endswith(
            f"full-{entry['query']}.png"
        )
        assert Path(candidate.local_path).is_file()


def test_search_broll_batch_dedup_and_single_catalog_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_broll.providers as providers_module
    from vf_broll.providers import search_broll_batch

    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    image_bytes = _png_bytes(1280, 720)
    api_queries: list[str] = []
    persist_calls = {"count": 0}
    original_persist = providers_module._persist_catalog

    def counting_persist(output_dir, candidates):
        persist_calls["count"] += 1
        return original_persist(output_dir, candidates)

    monkeypatch.setattr(
        providers_module, "_persist_catalog", counting_persist
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/"):
            query = request.url.params.get("q", "")
            api_queries.append(query)
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 9,
                            "tags": f"{query} scene",
                            "user": "Ada",
                            "pageURL": "https://pixabay.test/p/9",
                            "fullHDURL": "https://cdn.test/full.png",
                            "imageWidth": 1280,
                            "imageHeight": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    results, _warnings = search_broll_batch(
        ["alpha scene", "ALPHA  scene", "beta scene"],
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert len(results) == 3
    assert [entry["query"] for entry in results] == [
        "alpha scene",
        "ALPHA  scene",
        "beta scene",
    ]
    # Cross-query dedup: exactly one of alpha/beta claims the shared
    # hit (batch workers race); the duplicate query mirrors the winner.
    assert results[0]["items"] == results[1]["items"]
    assert len(results[0]["items"]) + len(results[2]["items"]) == 1
    assert sorted(set(api_queries)) == ["alpha scene", "beta scene"]
    assert persist_calls["count"] == 1
    catalog = json.loads(
        (tmp_path / "out" / "broll_catalog.json").read_text(
            encoding="utf-8"
        )
    )
    assert catalog


def test_suggest_slots_variable_pacing_varies() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def sentence(
        sid: int,
        words: list[tuple[str, float, float]],
    ) -> EditedSentence:
        return EditedSentence(
            id=sid,
            edited_start_sec=words[0][1],
            edited_end_sec=words[-1][2],
            source_start_sec=words[0][1],
            source_end_sec=words[-1][2],
            text=" ".join(word for word, _s, _e in words),
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start,
                    edited_end_sec=end,
                    source_start_sec=start,
                    source_end_sec=end,
                )
                for word, start, end in words
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=[
            sentence(0, [("hoje", 0.0, 0.5), ("gato", 0.5, 2.5)]),
            sentence(
                1,
                [
                    ("o", 20.0, 20.3),
                    ("xadrez", 20.3, 20.6),
                    ("final", 20.6, 22.6),
                ],
            ),
            sentence(2, [("casa", 45.0, 45.3)]),
        ],
    )
    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=True,
    )
    assert len(slots) == 3
    durations = [slot.end_sec - slot.start_sec for slot in slots]
    assert all(2.5 - 1e-9 <= d <= 5.5 + 1e-9 for d in durations)
    assert len({round(d, 3) for d in durations}) > 1
    for slot in slots:
        assert slot.start_sec <= slot.anchor_word_sec <= slot.end_sec
    for prev, nxt in zip(slots, slots[1:], strict=False):
        assert nxt.start_sec >= prev.end_sec

    fixed = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=False,
        slot_duration_sec=4.0,
    )
    assert fixed
    assert all(
        abs((s.end_sec - s.start_sec) - 4.0) < 1e-6
        or s.end_sec >= 55.0
        for s in fixed
    )

    with pytest.raises(ValueError, match="invalid_slot_duration_bounds"):
        suggest_broll_slots(
            transcript,
            variable_pacing=True,
            min_slot_duration_sec=6.0,
            max_slot_duration_sec=2.0,
        )


def test_anchor_word_sanitization_and_sentence_floor() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import (
        _is_valid_anchor_word,
        _pick_anchor_word,
        suggest_broll_slots,
    )

    assert not _is_valid_anchor_word(".5")
    assert not _is_valid_anchor_word(".168")
    assert not _is_valid_anchor_word("3,")
    assert not _is_valid_anchor_word("42")
    assert _is_valid_anchor_word("IA")
    assert _is_valid_anchor_word("mercado")

    def _sentence(sid: int, start: float, specs: list[tuple[str, float, float]]):
        return EditedSentence(
            id=sid,
            edited_start_sec=start,
            edited_end_sec=specs[-1][2],
            source_start_sec=start,
            source_end_sec=specs[-1][2],
            text=" ".join(word for word, _s, _e in specs),
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=s,
                    edited_end_sec=e,
                    source_start_sec=s,
                    source_end_sec=e,
                )
                for word, s, e in specs
            ],
        )

    first = _sentence(
        0,
        10.0,
        [
            ("hoje", 10.0, 10.5),
            (".5", 10.5, 10.8),
            ("3,", 10.8, 11.1),
            ("mercado", 11.1, 11.9),
            ("subiu", 11.9, 12.4),
        ],
    )
    picked = _pick_anchor_word(first)
    assert picked is not None
    assert picked.word == "mercado"

    anchor_first = _sentence(
        1,
        30.0,
        [
            ("cidade", 30.0, 30.6),
            ("grande", 30.6, 31.4),
            ("agora", 31.4, 32.0),
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=40.0,
        sentences=[first, anchor_first],
    )
    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=False,
        slot_duration_sec=4.0,
    )
    by_anchor = {slot.anchor_word: slot for slot in slots}
    assert by_anchor["mercado"].start_sec == pytest.approx(
        11.1 - 0.5
    )
    assert by_anchor["mercado"].anchor_lead_sec == pytest.approx(0.5)
    # Anchor is the first word: start never precedes the sentence.
    city_slot = by_anchor["cidade"]
    assert city_slot.start_sec == pytest.approx(30.0)
    assert city_slot.start_sec >= 30.0
    assert city_slot.anchor_lead_sec == pytest.approx(0.0)
    banned = {"stock footage", "technology innovation", "abstract background"}
    for slot in slots:
        assert not (set(slot.suggested_queries) & banned)
    assert "city" in " ".join(by_anchor["cidade"].suggested_queries)


def test_anchor_lead_half_second_on_long_sentence() -> None:
    from vf_core.contracts import EditedSentence as _Sentence

    from vf_broll.slot_selector import suggest_broll_slots

    words = [
        _word_at("hoje", 0.0, 0.5),
        _word_at("eu", 0.5, 0.8),
        _word_at("falei", 0.8, 1.4),
        _word_at("muito", 1.4, 2.0),
        _word_at("sobre", 2.0, 2.6),
        _word_at("cidade", 3.8, 4.2),
        _word_at("isso", 4.2, 4.6),
        _word_at("aqui", 4.6, 5.0),
    ]
    sentence = _Sentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=5.0,
        source_start_sec=0.0,
        source_end_sec=5.0,
        text=" ".join(word.word for word in words),
        words=words,
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[sentence],
    )
    slots = suggest_broll_slots(
        transcript,
        max_slots=1,
        min_gap_sec=0.0,
        skip_initial_sec=0.0,
    )
    assert slots
    slot = slots[0]
    assert slot.anchor_word == "cidade"
    assert slot.anchor_word_sec == pytest.approx(3.8)
    assert slot.start_sec == pytest.approx(3.3)
    assert slot.anchor_lead_sec == pytest.approx(0.5)
    assert 0.0 <= slot.anchor_word_sec - slot.start_sec <= 1.0


def _openverse_handler(calls: dict | None = None, title_infix: str = ""):
    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls["total"] = calls.get("total", 0) + 1
            if "api.openverse.org" in url:
                calls["api"] = calls.get("api", 0) + 1
        if url.startswith("https://api.openverse.org/v1/images/"):
            query = request.url.params.get("q", "")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cat-1",
                            "title": f"{query} {title_infix}".strip(),
                            "license": "cc0",
                            "url": "https://cdn.test/cat.png",
                            "foreign_landing_url": (
                                "https://openverse.test/cat"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    return handler


def test_catalog_entries_carry_candidate_id(tmp_path: Path) -> None:
    candidates, _warnings = search_broll(
        "gato",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(_openverse_handler()),
    )
    assert len(candidates) == 1
    catalog = json.loads(
        (tmp_path / "out" / "broll_catalog.json").read_text(
            encoding="utf-8"
        )
    )
    entry = catalog[candidates[0].candidate_id]
    assert entry["candidate_id"] == candidates[0].candidate_id


def test_search_batch_429_circuit_breaker_opens(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    from vf_broll.providers import search_broll_batch

    monkeypatch.setenv("PEXELS_API_KEY", "secret")
    counts = {"pexels": 0}
    lock = threading.Lock()
    base_handler = _openverse_handler()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.pexels.com/"):
            with lock:
                counts["pexels"] += 1
            return httpx.Response(429, json={"error": "rate limited"})
        return base_handler(request)

    queries = [f"tema{index} gato" for index in range(5)]
    results, warnings = search_broll_batch(
        queries,
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["pexels", "openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert warnings.count("pexels_rate_limited_circuit_open") == 1
    # Without a breaker every query would retry pexels (>= 15 calls);
    # the breaker opens after 3 failed invocations (<= 12 raw calls).
    assert counts["pexels"] <= 12
    # Cross-query dedup: the shared fallback candidate is
    # claimed once; at least one slot proves the fallback.
    assert any(entry["items"] for entry in results)


def test_search_batch_warnings_deduped_and_capped(tmp_path: Path) -> None:
    from vf_broll.providers import search_broll_batch

    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            query = request.url.params.get("q", "")
            results = [
                {
                    "id": f"ov-{query}-ok",
                    "title": f"{query} foto",
                    "license": "cc0",
                    "url": "https://cdn.test/ok.png",
                    "foreign_landing_url": "https://openverse.test/ok",
                    "width": 800,
                    "height": 600,
                }
            ]
            for index in range(6):
                results.append(
                    {
                        "id": f"ov-{query}-noise-{index}",
                        "title": "zzz unrelated thing",
                        "license": "cc0",
                        "url": f"https://cdn.test/noise{index}.png",
                        "foreign_landing_url": (
                            "https://openverse.test/noise"
                        ),
                        "width": 800,
                        "height": 600,
                    }
                )
            return httpx.Response(200, json={"results": results})
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    queries = [f"tema{index}" for index in range(5)]
    _results, warnings = search_broll_batch(
        queries,
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert len(warnings) <= 25
    assert len(set(warnings)) == len(warnings)
    assert warnings[-1] == "warnings_truncated_count"


def test_search_broll_shared_cache_dir_across_outputs(
    tmp_path: Path,
) -> None:
    calls: dict = {}
    transport = httpx.MockTransport(_openverse_handler(calls))
    shared = tmp_path / "shared-cache"
    first, _w1 = search_broll(
        "gato",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
    )
    assert len(first) == 1
    assert (shared / "search_cache.json").is_file()
    calls_after_first = calls.get("api", 0)
    second, _w2 = search_broll(
        "gato",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
    )
    assert second[0].candidate_id == first[0].candidate_id
    assert calls.get("api", 0) == calls_after_first


def test_search_broll_shared_downloads_cache_single_http(
    tmp_path: Path,
) -> None:
    image_bytes = _png_bytes(800, 600)
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dl-1",
                            "title": "Cidade",
                            "license": "cc0",
                            "url": "https://cdn.test/city.png",
                            "foreign_landing_url": (
                                "https://openverse.test/city"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            calls["cdn"] += 1
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    shared = tmp_path / "shared"
    first, _w1 = search_broll(
        "cidade",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
    )
    assert len(first) == 1
    assert calls["cdn"] == 1
    assert list((shared / "downloads").glob("*"))
    second, _w2 = search_broll(
        "cidade",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
    )
    assert len(second) == 1
    assert calls["cdn"] == 1
    assert second[0].local_path.startswith(
        str((tmp_path / "out2").resolve())
    )
    assert Path(second[0].local_path).is_file()


def test_provider_order_and_resolution_band_bonus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll.providers import _provider_order, _resolution_bonus

    assert _resolution_bonus(1920) == 3.0
    assert _resolution_bonus(1600) == 0.0
    assert _resolution_bonus(1599) == -1.5
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", "u-key")
    monkeypatch.setenv("PEXELS_API_KEY", "p-key")
    monkeypatch.setenv("PIXABAY_API_KEY", "x-key")
    order = _provider_order("image", None)
    assert order.index("unsplash") < order.index("pexels")
    assert order.index("pexels") < order.index("pixabay")


def test_search_broll_image_ranking_prefers_higher_resolution(
    tmp_path: Path,
) -> None:
    small_bytes = _png_bytes(1280, 720)
    big_bytes = _png_bytes(1920, 1080)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-small",
                            "title": "cidade pequena",
                            "license": "cc0",
                            "url": "https://cdn.test/small.png",
                            "foreign_landing_url": (
                                "https://openverse.test/small"
                            ),
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "id": "ov-big",
                            "title": "cidade grande",
                            "license": "cc0",
                            "url": "https://cdn.test/big.png",
                            "foreign_landing_url": (
                                "https://openverse.test/big"
                            ),
                            "width": 1920,
                            "height": 1080,
                        },
                    ]
                },
            )
        if url.endswith("small.png"):
            return httpx.Response(200, content=small_bytes)
        if url.endswith("big.png"):
            return httpx.Response(200, content=big_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert [c.width for c in candidates] == [1920, 1280]


def _approved_dir(tmp_path: Path, names: list[str]) -> Path:
    directory = tmp_path / "approved_broll"
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        _write_png(directory / name, 800, 600)
    return directory


def test_search_broll_unsafe_content_rejected_before_download(
    tmp_path: Path,
) -> None:
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-unsafe",
                            "title": "CCTV shooting footage",
                            "license": "cc0",
                            "url": "https://cdn.test/u.png",
                            "foreign_landing_url": (
                                "https://openverse.test/u"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(200, content=_png_bytes(800, 600))

    candidates, _warnings = search_broll(
        "city",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert candidates == []
    assert calls["cdn"] == 0


def test_search_broll_long_video_metadata_prefiltered(
    tmp_path: Path,
) -> None:
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-long",
                            "title": "city timelapse long",
                            "duration": 400,
                            "license": "cc0",
                            "url": "https://cdn.test/long.mp4",
                            "foreign_landing_url": (
                                "https://openverse.test/long"
                            ),
                            "width": 1920,
                            "height": 1080,
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "city timelapse",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert candidates == []
    assert calls["cdn"] == 0


def test_search_batch_approved_auto_zero_http_when_enough(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    approved = _approved_dir(
        tmp_path, ["alpha.png", "beta.png", "gamma.png"]
    )
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    results, _warnings = search_broll_batch(
        ["alpha", "beta", "gamma"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
    )
    assert calls["total"] == 0
    all_items = [entry["items"][0] for entry in results]
    assert len(all_items) == 3
    assert all(item.provider == "approved" for item in all_items)
    assert len({item.candidate_id for item in all_items}) == 3


def test_search_batch_approved_auto_completes_online(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    approved = _approved_dir(
        tmp_path, ["alpha.png", "beta.png", "gamma.png"]
    )
    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": f"ov-{query}",
                            "title": f"{query} online",
                            "license": "cc0",
                            "url": f"https://cdn.test/{query}.png",
                            "foreign_landing_url": (
                                "https://openverse.test/x"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    results, _warnings = search_broll_batch(
        ["alpha", "beta", "gamma", "delta", "epsilon"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
    )
    all_items = [entry["items"][0] for entry in results]
    assert len(all_items) == 5
    assert (
        sum(1 for item in all_items if item.provider == "approved") == 3
    )
    assert (
        sum(1 for item in all_items if item.provider == "openverse") == 2
    )
    assert len({item.candidate_id for item in all_items}) == 5


def test_search_broll_approved_only_empty_dir_no_http(
    tmp_path: Path,
) -> None:
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    empty = tmp_path / "empty_approved"
    empty.mkdir()
    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="approved_only",
        approved_dir=str(empty),
    )
    assert candidates == []
    assert "approved_broll_dir_empty" in warnings
    assert calls["total"] == 0


def test_search_batch_cross_query_dedup_and_catalog_queries(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-shared",
                            "title": "cidade azul verde",
                            "license": "cc0",
                            "url": "https://cdn.test/shared.png",
                            "foreign_landing_url": (
                                "https://openverse.test/shared"
                            ),
                            "width": 800,
                            "height": 600,
                        },
                        {
                            "id": "ov-second",
                            "title": "cidade azul",
                            "license": "cc0",
                            "url": "https://cdn.test/second.png",
                            "foreign_landing_url": (
                                "https://openverse.test/second"
                            ),
                            "width": 800,
                            "height": 600,
                        },
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    results, _warnings = search_broll_batch(
        ["cidade azul", "cidade verde"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    ids = [entry["items"][0].candidate_id for entry in results]
    assert len(ids) == 2
    assert len(set(ids)) == 2

    catalog = json.loads(
        (tmp_path / "out" / "broll_catalog.json").read_text(
            encoding="utf-8"
        )
    )
    shared_entry = next(
        entry
        for entry in catalog.values()
        if entry.get("candidate_id") == ids[0]
        or "shared" in str(entry.get("local_path") or "")
    )
    assert shared_entry["queries"]
    assert shared_entry["provider"]


def test_search_batch_generates_candidates_html(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    approved = _approved_dir(tmp_path, ["a&b.png", "beta.png"])
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    results, _warnings = search_broll_batch(
        ["a&b", "beta"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
    )
    html_path = tmp_path / "out" / "broll_candidates.html"
    assert html_path.is_file()
    content = html_path.read_text(encoding="utf-8")
    assert "a&amp;b" in content
    assert "<img" in content
    for entry in results:
        for item in entry["items"]:
            assert item.candidate_id in content


def test_search_generic_query_expanded_before_http(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll

    seen_queries: list[str] = []
    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            seen_queries.append(
                str(request.url.params.get("q", ""))
            )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-person",
                            "title": "portrait person natural light",
                            "duration": 0,
                            "license": "cc0",
                            "url": "https://cdn.test/person.png",
                            "foreign_landing_url": (
                                "https://ov.test/person"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    candidates, warnings = search_broll(
        "person",
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert "broll_generic_query_expanded" in warnings
    assert seen_queries
    assert all(q != "person" for q in seen_queries)
    assert candidates


def test_search_low_relevance_filtered(tmp_path: Path) -> None:
    from vf_broll.providers import search_broll

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dance",
                            "title": "traditional dance festival",
                            "duration": 0,
                            "license": "cc0",
                            "url": "https://cdn.test/dance.png",
                            "foreign_landing_url": (
                                "https://ov.test/dance"
                            ),
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "empty wallet coins wooden table",
        tmp_path / "out",
        kind="image",
        limit=3,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert candidates == []
    assert "broll_low_relevance_filtered" in warnings


def _slots_transcript(duration: float, step: float):
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    sentences = []
    cursor = 0.0
    index = 0
    while cursor < duration - 1e-9:
        end = min(duration, cursor + step)
        words = [
            EditedWord(
                word=f"palavra{index}",
                edited_start_sec=cursor + frac * (end - cursor) / 3,
                edited_end_sec=cursor + (frac + 1) * (end - cursor) / 3,
                source_start_sec=cursor + frac * (end - cursor) / 3,
                source_end_sec=cursor + (frac + 1) * (end - cursor) / 3,
            )
            for frac in range(3)
        ]
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=cursor,
                edited_end_sec=end,
                source_start_sec=cursor,
                source_end_sec=end,
                text=f"frase calma numero {index} aqui",
                words=words,
            )
        )
        cursor = end
        index += 1
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def test_full_cover_slots_contiguous_no_cap() -> None:
    from vf_broll.slot_selector import suggest_broll_slots

    transcript = _slots_transcript(660.0, 8.0)
    slots = suggest_broll_slots(
        transcript,
        coverage_mode="full_cover",
        min_slot_duration_sec=4.0,
        max_slot_duration_sec=8.0,
    )
    assert slots[0].start_sec == 0.0
    assert slots[-1].end_sec == 660.0
    assert len(slots) > 80
    for previous, following in zip(slots, slots[1:], strict=False):
        assert following.start_sec == previous.end_sec
    assert all(slot.transition == "cut" for slot in slots)


def test_sparse_slots_avoid_v1_camera_fx_windows() -> None:
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    transcript = _slots_transcript(60.0, 4.0)
    occupancy = TimelineOccupancy(
        windows=[
            OccupancyInterval(
                track="v1_camera_fx", start_sec=10.0, end_sec=20.0
            )
        ]
    )
    slots = suggest_broll_slots(
        transcript,
        coverage_mode="sparse",
        occupancy=occupancy,
    )
    assert slots
    assert all(
        slot.end_sec <= 10.0 or slot.start_sec >= 20.0
        for slot in slots
    )


def _pixabay_handler(hits: list[dict], downloads: list[str]):
    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/"):
            return httpx.Response(200, json={"hits": hits})
        if url.startswith("https://cdn.test/"):
            downloads.append(url)
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    return handler


def _pixabay_hit(item_id: int, tags: str, **extra: object) -> dict:
    hit: dict = {
        "id": item_id,
        "tags": tags,
        "user": "tester",
        "pageURL": f"https://pixabay.test/{item_id}",
        "fullHDURL": f"https://cdn.test/{item_id}.png",
        "imageWidth": 800,
        "imageHeight": 600,
    }
    hit.update(extra)
    return hit


def test_search_broll_filters_ai_generated_pixabay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv(
        "VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool")
    )
    downloads: list[str] = []
    hits = [
        _pixabay_hit(101, "robot, ai generated, art"),
        _pixabay_hit(102, "robot, technology"),
        _pixabay_hit(103, "robot, machine", is_ai=True),
    ]

    candidates, _warnings = search_broll(
        "robot",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=5,
        providers=["pixabay"],
        transport=httpx.MockTransport(_pixabay_handler(hits, downloads)),
        allow_ai_generated=False,
        use_cache=False,
    )

    assert [c.candidate_id for c in candidates] == ["pixabay-image-102"]
    assert downloads == ["https://cdn.test/102.png"]


def test_search_broll_exclude_candidate_ids_and_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv(
        "VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool")
    )
    hits = [
        _pixabay_hit(201, "robot, technology"),
        _pixabay_hit(202, "robot, machine"),
    ]
    downloads: list[str] = []
    transport = httpx.MockTransport(_pixabay_handler(hits, downloads))
    output = tmp_path / "out"

    first, _w1 = search_broll(
        "robot",
        output,
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["pixabay"],
        transport=transport,
        use_cache=False,
    )
    assert {c.candidate_id for c in first} == {
        "pixabay-image-201",
        "pixabay-image-202",
    }

    second, warnings2 = search_broll(
        "robot",
        output,
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["pixabay"],
        transport=transport,
        use_cache=False,
        exclude_candidate_ids=["pixabay-image-202"],
    )
    assert [c.candidate_id for c in second] == ["pixabay-image-201"]
    assert any(
        "broll_duplicate_candidate_excluded" in warning
        for warning in warnings2
    )
    catalog = json.loads(
        (output / "broll_catalog.json").read_text(encoding="utf-8")
    )
    entry = catalog["pixabay-image-202"]
    assert "robot" in entry["queries_matched"]


def test_search_broll_reuses_global_pool_without_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv(
        "VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool")
    )
    monkeypatch.delenv(
        "VF_STUDIO_DISABLE_SHARED_CACHE", raising=False
    )
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    hits = [_pixabay_hit(301, "robot, technology")]
    downloads1: list[str] = []
    first, _w1 = search_broll(
        "robot",
        tmp_path / "proj1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(
            _pixabay_handler(hits, downloads1)
        ),
        use_cache=False,
    )
    assert len(first) == 1
    assert downloads1 == ["https://cdn.test/301.png"]
    assert (tmp_path / "pool" / "broll").is_dir()

    downloads2: list[str] = []
    second, _w2 = search_broll(
        "robot",
        tmp_path / "proj2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(
            _pixabay_handler(hits, downloads2)
        ),
        use_cache=False,
    )
    assert len(second) == 1
    assert downloads2 == []
    assert Path(second[0].local_path).is_file()


def test_pixabay_video_large_too_big_falls_back_to_medium(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_broll.providers as providers_module

    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv(
        "VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool")
    )
    video_bytes = _write_mp4(tmp_path / "source.mp4", seconds=1.0).read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/videos/"):
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 501,
                            "tags": "robot machine",
                            "user": "tester",
                            "pageURL": "https://pixabay.test/501",
                            "duration": 2,
                            "videos": {
                                "large": {
                                    "url": "https://cdn.test/501-large.mp4",
                                    "width": 1920,
                                    "height": 1080,
                                    "size": (
                                        providers_module.MAX_DOWNLOAD_BYTES
                                        + 1
                                    ),
                                },
                                "medium": {
                                    "url": "https://cdn.test/501-medium.mp4",
                                    "width": 1280,
                                    "height": 720,
                                    "size": 1024,
                                },
                            },
                        }
                    ]
                },
            )
        if url.endswith("/501-large.mp4"):
            raise AssertionError("large stream must not be downloaded")
        if url.endswith("/501-medium.mp4"):
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={
                        "content-length": str(len(video_bytes))
                    },
                )
            return httpx.Response(200, content=video_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "robot",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.candidate_id == "pixabay-video-501"
    assert candidate.download_url.endswith("501-medium.mp4")
    assert (candidate.width, candidate.height) == (1280, 720)
    assert Path(candidate.local_path).is_file()
    assert not any("too_large" in warning for warning in warnings)


def test_pixabay_video_too_large_skips_only_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv(
        "VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool")
    )
    video_bytes = _write_mp4(tmp_path / "source.mp4", seconds=1.0).read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/videos/"):
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 601,
                            "tags": "robot machine",
                            "user": "tester",
                            "pageURL": "https://pixabay.test/601",
                            "duration": 2,
                            "videos": {
                                "large": {
                                    "url": "https://cdn.test/601-large.mp4",
                                    "width": 1920,
                                    "height": 1080,
                                }
                            },
                        },
                        {
                            "id": 602,
                            "tags": "robot technology",
                            "user": "tester",
                            "pageURL": "https://pixabay.test/602",
                            "duration": 2,
                            "videos": {
                                "large": {
                                    "url": "https://cdn.test/602-large.mp4",
                                    "width": 1920,
                                    "height": 1080,
                                }
                            },
                        },
                    ]
                },
            )
        if url.endswith("/601-large.mp4"):
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={
                        "content-length": str(
                            41 * 1024 * 1024
                        )
                    },
                )
            raise AssertionError("oversized GET must not run")
        if url.endswith("/602-large.mp4"):
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={
                        "content-length": str(len(video_bytes))
                    },
                )
            return httpx.Response(200, content=video_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "robot",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=2,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert [c.candidate_id for c in candidates] == [
        "pixabay-video-602"
    ]
    assert (
        "broll_video_too_large_skipped:pixabay-video-601"
        in warnings
    )


def test_suggest_slots_min_two_seconds_near_half_end() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def _sentence(
        sentence_id: int,
        start: float,
        end: float,
        text: str,
    ) -> EditedSentence:
        tokens = text.split()
        share = (end - start) / max(1, len(tokens))
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            text=text,
            words=[
                EditedWord(
                    word=token,
                    edited_start_sec=start + index * share,
                    edited_end_sec=start + (index + 1) * share,
                    source_start_sec=start + index * share,
                    source_end_sec=start + (index + 1) * share,
                )
                for index, token in enumerate(tokens)
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=600.0,
        sentences=[
            _sentence(0, 0.0, 10.0, "cidade movimentada no centro"),
            _sentence(1, 44.7, 45.0, "ponto final"),
        ],
    )
    slots = suggest_broll_slots(transcript, max_slots=0)
    assert slots
    for slot in slots:
        assert slot.end_sec - slot.start_sec >= 2.0 - 1e-9

    short = _slots_transcript(1.5, 1.5)
    short_slots = suggest_broll_slots(
        short,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        min_slot_duration_sec=1.0,
        max_slot_duration_sec=1.5,
    )
    assert all(
        slot.end_sec - slot.start_sec >= 1.5 - 1e-9
        for slot in short_slots
    )


def test_queries_never_mix_portuguese_verbs_or_stopwords() -> None:
    from vf_broll.slot_selector import (
        _PT_EN_TERMS,
        _STOPWORDS_FOLDED,
        _queries,
    )

    for term in (
        "dele",
        "dela",
        "deles",
        "delas",
        "tenta",
        "tentar",
        "pensar",
        "debater",
        "devolver",
        "colar",
        "proximo",
        "proxima",
        "nova",
        "novo",
        "gratis",
        "gratuito",
        "perder",
        "ganhar",
        "venceu",
        "anos",
        "vez",
        "parte",
        "forma",
        "jeito",
        "lado",
        "ponto",
        "estao",
        "vao",
        "tava",
        "usar",
        "usou",
        "fazer",
        "fez",
    ):
        assert term in _STOPWORDS_FOLDED
    assert _PT_EN_TERMS["ferramenta"] == "developer typing laptop code"
    assert _PT_EN_TERMS["integracao"] == "software workflow"
    assert _PT_EN_TERMS["agente"] == "artificial intelligence assistant"
    assert _PT_EN_TERMS["telefone"] == "phone call smartphone"
    assert _PT_EN_TERMS["email"] == "email inbox laptop"
    assert _PT_EN_TERMS["pagamento"] == "online payment shopping"
    assert _PT_EN_TERMS["reuniao"] == "business meeting office"
    assert _PT_EN_TERMS["senha"] == "cybersecurity password laptop"
    assert _PT_EN_TERMS["aplicativo"] == "smartphone apps"
    assert _PT_EN_TERMS["restaurante"] == "restaurant table"
    assert _PT_EN_TERMS["reserva"] == "restaurant table"
    assert _PT_EN_TERMS["estrategia"] == "business strategy"
    assert _PT_EN_TERMS["controle"] == "dashboard screen"
    assert _PT_EN_TERMS["cliques"] == "computer mouse clicking"
    assert _PT_EN_TERMS["site"] == "website browser laptop"
    assert _PT_EN_TERMS["entrega"] == "delivery box"
    assert _PT_EN_TERMS["cliente"] == "customer service"
    assert _PT_EN_TERMS["navegador"] == "web browser laptop"

    banned = {
        "dele",
        "dela",
        "tenta",
        "tentar",
        "gratis",
        "gratuito",
        "venceu",
        "perder",
        "anos",
        "google",
        "gemini",
        "openai",
        "anthropic",
        "amazon",
        "meta",
    }
    for phrase in (
        "dele tenta",
        "ferramenta gratis",
        "google venceu",
        "money perder",
        "internet anos",
    ):
        queries = _queries(phrase.split(), phrase)
        assert queries
        for query in queries:
            assert query.isascii()
            assert not (set(query.casefold().split()) & banned)
            assert len(query.split()) >= 2


def test_queries_clean_abstract_translations() -> None:
    from vf_broll.slot_selector import _PT_EN_TERMS, _queries

    assert (
        _PT_EN_TERMS["mercado"]
        == "digital business analytics laptop"
    )
    assert (
        _PT_EN_TERMS["dia"]
        == "person working desk morning laptop"
    )
    assert (
        _PT_EN_TERMS["manha"]
        == "person working desk morning laptop"
    )
    assert (
        _PT_EN_TERMS["internet"]
        == "data center server room technology"
    )
    forbidden = {
        "market closeup view",
        "screen day",
        "internet closeup view",
    }
    for phrase in ("mercado", "dia na tela", "internet"):
        queries = _queries(phrase.split(), phrase)
        assert queries
        assert not (set(queries) & forbidden)
        assert all(
            query.isascii() and len(query.split()) >= 2
            for query in queries
        )
    abstract_terms = {
        "market",
        "internet",
        "software",
        "system",
        "ai",
        "cloud",
        "network",
        "economy",
        "screen",
        "day",
        "data",
        "digital",
    }
    for term in abstract_terms:
        queries = _queries([term], term)
        assert queries
        assert all(
            not query.casefold().endswith(" closeup view")
            or query.casefold().removesuffix(" closeup view")
            not in abstract_terms
            for query in queries
        )


def test_suggest_slots_visual_english_queries_and_anchor() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def sentence(
        sentence_id: int,
        words: list[tuple[str, float, float]],
    ) -> EditedSentence:
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=words[0][1],
            edited_end_sec=words[-1][2],
            source_start_sec=words[0][1],
            source_end_sec=words[-1][2],
            text=" ".join(word for word, _s, _e in words),
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start,
                    edited_end_sec=end,
                    source_start_sec=start,
                    source_end_sec=end,
                )
                for word, start, end in words
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=30.0,
        sentences=[
            sentence(
                0,
                [
                    ("entao", 0.0, 0.4),
                    ("o", 0.4, 0.5),
                    ("SamAltman", 0.5, 1.2),
                    ("falava", 1.2, 1.8),
                    ("sobre", 1.8, 2.2),
                    ("inteligencia", 2.2, 3.0),
                    ("artificial", 3.0, 3.8),
                    ("usando", 3.8, 4.4),
                    ("computador", 4.4, 5.2),
                ],
            )
        ],
    )

    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=True,
    )

    assert slots
    for slot in slots:
        assert slot.start_sec <= slot.anchor_word_sec <= slot.end_sec
        for query in slot.suggested_queries:
            for fragment in ("falava", "usando", "entao"):
                assert fragment not in query.casefold()


def _write_rotated_mp4(path: Path) -> Path:
    """1280x720 MP4 whose tkhd matrix rotates it 90 degrees.

    ffmpeg 6.1 ignores ``rotate=90`` metadata on encode, so patch
    the first tkhd display matrix (what real phones carry).
    """
    import struct as _struct

    _write_mp4(path)
    payload = bytearray(path.read_bytes())
    tkhd_at = payload.find(b"tkhd")
    assert tkhd_at > 0
    version = payload[tkhd_at + 4]
    matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
    payload[matrix_at : matrix_at + 36] = _struct.pack(
        ">9i",
        0,
        0x00010000,
        0,
        -0x00010000,
        0,
        0,
        0,
        0,
        0x40000000,
    )
    path.write_bytes(bytes(payload))
    return path


def test_rotated_video_rejected_landscape_accepted_portrait(
    tmp_path: Path,
) -> None:
    from vf_core.ffmpeg import probe_media

    media = tmp_path / "media"
    media.mkdir()
    rotated = _write_rotated_mp4(media / "rodado.mp4")
    probe = probe_media(rotated)
    assert probe.rotation in (90, 270)
    assert (probe.display_width, probe.display_height) == (
        720,
        1280,
    )

    landscape, warnings = search_broll(
        "local",
        tmp_path / "out-landscape",
        kind="video",
        orientation="landscape",
        local_media_dir=media,
        providers=["local"],
    )
    assert landscape == []
    assert any(
        warning.startswith(
            "broll_video_rotated_orientation_mismatch"
        )
        for warning in warnings
    )

    portrait, _portrait_warnings = search_broll(
        "local",
        tmp_path / "out-portrait",
        kind="video",
        orientation="portrait",
        local_media_dir=media,
        providers=["local"],
    )
    assert len(portrait) == 1
    assert (portrait[0].width, portrait[0].height) == (720, 1280)


def test_search_image_below_hd_resolution_warns(
    tmp_path: Path,
) -> None:
    media = tmp_path / "media"
    media.mkdir()
    _write_png(media / "foto.png", 1280, 853)
    candidates, warnings = search_broll(
        "local",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        local_media_dir=media,
        providers=["local"],
    )
    assert len(candidates) == 1
    assert any(
        warning.startswith("broll_image_below_hd_resolution:")
        and warning.endswith(":1280x853")
        for warning in warnings
    )


def _word_at(text: str, start: float, end: float) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
    )


def test_anchor_fields_stays_inside_window() -> None:
    from vf_core.contracts import EditedSentence as _Sentence

    from vf_broll.slot_selector import _anchor_fields, _fold

    sentence = _Sentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=20.0,
        source_start_sec=0.0,
        source_end_sec=20.0,
        text="montanha altissima e depois floresta cresceu muito",
        words=[
            _word_at("montanha", 1.0, 2.0),
            _word_at("altissima", 2.0, 3.0),
            _word_at("e", 10.2, 10.4),
            _word_at("floresta", 11.0, 12.0),
            _word_at("cresceu", 12.0, 13.0),
            _word_at("muito", 13.0, 14.0),
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[sentence],
    )
    anchor_word, anchor_sec, covered = _anchor_fields(
        transcript, sentence, 10.0, 14.0
    )
    assert anchor_word == "floresta"
    assert 10.0 <= anchor_sec <= 14.0
    assert _fold(anchor_word) in _fold(covered)
    assert "montanha" not in covered


def test_paired_slots_shift_around_screen_recording() -> None:
    from vf_core.contracts import EditedSentence as _Sentence
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_broll.slot_selector import _paired_slots

    visuals = [
        "carro",
        "cachorro",
        "floresta",
        "praia",
        "montanha",
        "cidade",
        "bicicleta",
        "barco",
        "comida",
    ]
    sentences = []
    for index, visual in enumerate(visuals):
        start = index * 5.0
        words = [
            _word_at("fala", start + 0.5, start + 1.5),
            _word_at(visual, start + 2.0, start + 3.0),
            _word_at("importante", start + 3.5, start + 4.5),
        ]
        sentences.append(
            _Sentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=start + 5.0,
                source_start_sec=start,
                source_end_sec=start + 5.0,
                text=" ".join(word.word for word in words),
                words=words,
            )
        )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=45.0,
        sentences=sentences,
    )
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=15.0,
                is_screen_recording=True,
            )
        ],
    )
    slots = _paired_slots(
        transcript,
        duration=45.0,
        density_sec=45.0,
        min_gap_sec=0.0,
        slot_duration_sec=4.0,
        skip_initial_sec=0.0,
        variable_pacing=False,
        scene_map=scene_map,
        avoid_screen_recording=True,
    )
    assert len(slots) == 2
    assert {slot.recommended_kind for slot in slots} == {
        "video",
        "image",
    }
    for slot in slots:
        assert slot.start_sec >= 15.0
        assert slot.end_sec <= 45.0


def test_search_broll_cache_hit_persists_catalog(tmp_path: Path) -> None:
    calls: dict = {}
    transport = httpx.MockTransport(_openverse_handler(calls))
    shared = tmp_path / "shared-cache"
    first, _w1 = search_broll(
        "gato",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
    )
    assert len(first) == 1
    second, _w2 = search_broll(
        "gato",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
    )
    assert second[0].candidate_id == first[0].candidate_id
    catalog_path = tmp_path / "out2" / "broll_catalog.json"
    assert catalog_path.is_file()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert first[0].candidate_id in catalog


def test_search_broll_cache_hit_respects_used_ids(
    tmp_path: Path,
) -> None:
    import threading as _threading

    calls: dict = {}
    transport = httpx.MockTransport(_openverse_handler(calls))
    shared = tmp_path / "shared-cache"
    used_ids: set[str] = set()
    used_lock = _threading.Lock()
    first, _w1 = search_broll(
        "gato",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        _used_ids=used_ids,
        _used_lock=used_lock,
    )
    assert len(first) == 1
    # Same claimed ids: the cache hit must not re-return the used
    # candidate (it falls through to the normal collect path).
    second, _w2 = search_broll(
        "gato",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        _used_ids=used_ids,
        _used_lock=used_lock,
    )
    assert second == []
    third, _w3 = search_broll(
        "gato",
        tmp_path / "out3",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
    )
    assert third[0].candidate_id == first[0].candidate_id


def test_candidates_html_dados_layout(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from vf_broll.providers import _candidates_html

    entry = {
        "query": "gato",
        "items": [
            SimpleNamespace(
                local_path="",
                kind="image",
                width=800,
                height=600,
                duration_sec=0.0,
                candidate_id="cand-1",
                title="Gato",
                provider="local",
                license="CC0",
            )
        ],
    }
    dados_out = tmp_path / "dados out"
    (dados_out / "_dados" / "revisao").mkdir(parents=True)
    target = _candidates_html(dados_out, [entry])
    assert target == (
        dados_out / "_dados" / "revisao" / "broll_candidates.html"
    )
    assert target.is_file()

    legacy_out = tmp_path / "legacy out"
    legacy_out.mkdir()
    legacy_target = _candidates_html(legacy_out, [entry])
    assert legacy_target == legacy_out / "broll_candidates.html"
    assert legacy_target.is_file()


def test_load_broll_catalogs_finds_dados_state(
    tmp_path: Path,
) -> None:
    from vf_broll.pipeline import _load_broll_catalogs

    out = tmp_path / "proj"
    state = out / "_dados" / "state"
    state.mkdir(parents=True)
    (state / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/media.mp4",
                    "creator": "Ada",
                    "license": "CC0",
                }
            }
        ),
        encoding="utf-8",
    )
    merged = _load_broll_catalogs(out, out / "job_state.json")
    assert merged["cand-1"]["creator"] == "Ada"


def test_queries_clean_new_mappings_and_rotating_fallback() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import (
        _FALLBACK_QUERIES,
        _PT_EN_TERMS,
        _queries,
        suggest_broll_slots,
    )

    assert (
        _PT_EN_TERMS["ferramenta"]
        == "developer typing laptop code"
    )
    assert (
        _PT_EN_TERMS["modelagem"]
        == "computer monitor interface workspace"
    )
    tool_queries = _queries(["ferramenta"], "ferramenta")
    assert "developer typing laptop code" in tool_queries
    assert "software tool" not in tool_queries
    model_queries = _queries(
        ["modelagem", "3d"], "modelagem 3d"
    )
    assert "computer monitor interface workspace" in model_queries
    assert "3d modeling design computer screen" not in model_queries

    sentences = []
    for index in range(18):
        start = index * 10.0
        text = "e o a de que em"
        tokens = text.split()
        step = 5.0 / len(tokens)
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=start + 5.0,
                source_start_sec=start,
                source_end_sec=start + 5.0,
                text=text,
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start + i * step,
                        edited_end_sec=start + (i + 1) * step,
                        source_start_sec=start + i * step,
                        source_end_sec=start + (i + 1) * step,
                    )
                    for i, token in enumerate(tokens)
                ],
            )
        )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=180.0,
        sentences=sentences,
    )
    slots = suggest_broll_slots(transcript, density_sec=45.0)
    windows = sorted({int(slot.start_sec // 45.0) for slot in slots})
    assert windows == [0, 1, 2, 3]
    fallback_by_window: dict[int, str] = {}
    for slot in slots:
        query = slot.suggested_queries[0]
        assert query != "daily life scene"
        assert query in _FALLBACK_QUERIES
        fallback_by_window[int(slot.start_sec // 45.0)] = query
    ordered = [fallback_by_window[index] for index in range(4)]
    assert all(
        left != right
        for left, right in zip(ordered, ordered[1:], strict=False)
    )


def test_suggest_slots_fill_pass_closes_window_after_occupancy() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def sentence(index: int) -> EditedSentence:
        start = index * 9.0
        text = f"cidade carro praia montanha radio numero {index}"
        tokens = text.split()
        step = 8.0 / len(tokens)
        return EditedSentence(
            id=index,
            edited_start_sec=start,
            edited_end_sec=start + 8.0,
            source_start_sec=start,
            source_end_sec=start + 8.0,
            text=text,
            words=[
                EditedWord(
                    word=token,
                    edited_start_sec=start + i * step,
                    edited_end_sec=start + (i + 1) * step,
                    source_start_sec=start + i * step,
                    source_end_sec=start + (i + 1) * step,
                )
                for i, token in enumerate(tokens)
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=180.0,
        sentences=[sentence(index) for index in range(20)],
    )
    occupancy = TimelineOccupancy(
        windows=[
            OccupancyInterval(
                track="V3", start_sec=45.0, end_sec=67.5
            )
        ]
    )
    slots = suggest_broll_slots(
        transcript,
        density_sec=45.0,
        occupancy=occupancy,
    )
    assert len(slots) == 8
    for window in range(4):
        window_slots = [
            slot
            for slot in slots
            if window * 45.0 <= slot.start_sec < (window + 1) * 45.0
        ]
        assert sorted(slot.recommended_kind for slot in window_slots) == [
            "image",
            "video",
        ]
        for slot in window_slots:
            assert not (slot.start_sec < 67.5 and slot.end_sec > 45.0)
        ordered = sorted(window_slots, key=lambda item: item.start_sec)
        assert ordered[1].start_sec - ordered[0].end_sec >= 0.8 - 1e-6


def test_suggest_slots_all_screen_window_warns_skipped() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_broll.slot_selector import suggest_broll_slots

    text = "cidade carro praia montanha"
    tokens = text.split()
    step = 4.0 / len(tokens)
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=4.0,
        source_start_sec=0.0,
        source_end_sec=4.0,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=20.0 + i * step,
                edited_end_sec=20.0 + (i + 1) * step,
                source_start_sec=20.0 + i * step,
                source_end_sec=20.0 + (i + 1) * step,
            )
            for i, token in enumerate(tokens)
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=45.0,
        sentences=[sentence],
    )
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=45.0,
                is_screen_recording=True,
            )
        ],
    )
    warnings: list[str] = []
    slots = suggest_broll_slots(
        transcript,
        density_sec=45.0,
        scene_map=scene_map,
        avoid_screen_recording=True,
        warnings_out=warnings,
    )
    assert slots == []
    assert "broll_windows_screen_skipped" in warnings


def test_search_negative_mismatch_filter_drops_woodworking_tool(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import (
        _negative_mismatch_hits,
        _relevance_score,
    )

    image_bytes = _png_bytes(800, 600)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-bad",
                            "title": "axe woodworking tool",
                            "license": "cc0",
                            "url": "https://cdn.test/bad.png",
                            "foreign_landing_url": (
                                "https://openverse.test/bad"
                            ),
                            "width": 800,
                            "height": 600,
                        },
                        {
                            "id": "ov-good",
                            "title": (
                                "developer typing laptop code desk"
                            ),
                            "license": "cc0",
                            "url": "https://cdn.test/good.png",
                            "foreign_landing_url": (
                                "https://openverse.test/good"
                            ),
                            "width": 800,
                            "height": 600,
                        },
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    query = "developer typing laptop code"
    assert _relevance_score(query, "axe woodworking tool") == 0.0
    assert set(_negative_mismatch_hits(query, "axe woodworking tool")) >= {
        "axe",
        "woodworking",
    }
    candidates, warnings = search_broll(
        query,
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert [candidate.candidate_id for candidate in candidates] == [
        "openverse-ov-good"
    ]
    assert "broll_negative_mismatch_filtered" in warnings
````

## File: vf-broll/tests/test_broll_phase2_kdenlive_e2e.py
````python
from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt, render_kdenlive_mp4

from vf_broll.models import BrollPlacement
from vf_broll.pipeline import (
    apply_broll_project,
    cleanup_unused_broll_pool,
    render_broll_kdenlive,
)
from vf_broll.slot_selector import suggest_broll_slots

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    seconds: float,
    color: str,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(path),
        ],
        timeout=120.0,
        stage="broll_test_video",
    )
    return path


def _make_red_square_png(path: Path) -> Path:
    image = Image.new("RGB", (1920, 1080), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((1400, 440, 1750, 640), fill=(230, 20, 20))
    image.save(path, format="PNG")
    return path


def _make_small_png(path: Path, color: tuple[int, int, int]) -> Path:
    Image.new("RGB", (800, 600), color).save(path, format="PNG")
    return path


def _base_timeline(
    video: Path,
    *,
    duration_sec: float,
    cuts: int = 2,
) -> BaseTimeline:
    total_frames = int(round(duration_sec * FPS))
    cut_frames = total_frames // cuts
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * cut_frames,
            source_in_frame=index * cut_frames,
            duration_frames=(
                cut_frames
                if index + 1 < cuts
                else total_frames - index * cut_frames
            ),
            av_group_key=f"cut-{index + 1}",
        )
        for index in range(cuts)
    ]
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=total_frames,
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
    )
    return BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=duration_sec,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


def _write_ass(path: Path) -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                f"PlayResX: {WIDTH}",
                f"PlayResY: {HEIGHT}",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Test",
                "",
                "[V4+ Styles]",
                (
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                    "Spacing, Angle, BorderStyle, Outline, Shadow, "
                    "Alignment, MarginL, MarginR, MarginV, Encoding"
                ),
                (
                    "Style: Test,Arial,52,&H00FFFFFF,&H00FFFFFF,"
                    "&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,"
                    "3,1,2,40,40,40,1"
                ),
                "",
                "[Events]",
                (
                    "Format: Layer, Start, End, Style, Name, MarginL, "
                    "MarginR, MarginV, Effect, Text"
                ),
                (
                    "Dialogue: 0,0:00:04.20,0:00:05.40,Test,,0,0,0,,"
                    "LEGENDA PRESERVADA"
                ),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job_fixture(
    tmp_path: Path,
    video: Path,
    *,
    duration_sec: float,
    cuts: int = 2,
    with_captions: bool = False,
) -> Path:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    base_path = work / "base_timeline.json"
    write_json_atomic(
        base_path,
        _base_timeline(video, duration_sec=duration_sec, cuts=cuts),
    )
    manifests: dict[str, str] = {}
    completed = ["cut"]
    if with_captions:
        ass_path = _write_ass(work / "captions.ass")
        captions_manifest = StageManifest(
            stage="captions",
            base_video=str(video.resolve()),
            assets=[
                AssetEntry(
                    asset_id="captions_ass",
                    stage="captions",
                    kind="subtitle",
                    path=str(ass_path.resolve()),
                    start_sec=4.2,
                    end_sec=5.4,
                    duration_sec=1.2,
                    z_hint=40,
                    provider="test",
                    license="test",
                )
            ],
            created_at_utc=datetime.now(UTC).isoformat(),
        )
        captions_path = work / "manifests" / "captions.json"
        write_json_atomic(captions_path, captions_manifest)
        manifests["captions"] = str(captions_path.resolve())
        completed.append("captions")
    job = JobState(
        job_id="broll-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path="",
        completed_stages=completed,
        manifests=manifests,
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def _extract_rgb(
    path: Path,
    seconds: float,
    *,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(path),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    data = np.frombuffer(raw.read_bytes(), dtype=np.uint8)
    return data.reshape(HEIGHT, WIDTH, 3)


def _changed_ratio(
    first: np.ndarray,
    second: np.ndarray,
    *,
    threshold: int = 10,
) -> float:
    diff = np.abs(
        first.astype(np.int16) - second.astype(np.int16)
    ).max(axis=2)
    return float((diff > threshold).mean())


def test_suggest_broll_slots_contract() -> None:
    def sentence(
        sentence_id: int,
        start: float,
        text: str,
    ) -> EditedSentence:
        words = text.split()
        share = 4.0 / len(words)
        edited_words = [
            EditedWord(
                word=word,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, word in enumerate(words)
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=edited_words,
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=[
            sentence(0, 0.0, "3 carros na cidade à noite"),
            sentence(1, 3.0, "cidade à noite com 3 carros"),
            sentence(2, 20.0, "o projeto segue em linha reta"),
            sentence(3, 40.0, "atenção: o resultado final"),
        ],
    )
    slots = suggest_broll_slots(
        transcript,
        max_slots=2,
        min_gap_sec=10.0,
        slot_duration_sec=4.0,
        skip_initial_sec=2.0,
    )
    assert 1 <= len(slots) <= 2
    assert slots == sorted(slots, key=lambda item: item.start_sec)
    for slot in slots:
        assert slot.start_sec >= 2.0
        assert slot.end_sec <= 60.0
        assert slot.end_sec - slot.start_sec <= 4.0
        assert 2 <= len(slot.suggested_queries) <= 3
        assert all(slot.suggested_queries)
        assert slot.spoken_context
        assert slot.recommended_kind in {"video", "image"}
    for previous, following in zip(slots, slots[1:], strict=False):
        assert following.start_sec - previous.end_sec >= 10.0
    unlimited = suggest_broll_slots(transcript, max_slots=0)
    assert len(unlimited) >= 2
    assert {slot.recommended_kind for slot in unlimited} == {
        "video",
        "image",
    }
    assert all(slot.suggested_motion for slot in unlimited)
    with pytest.raises(ValueError, match="invalid_slot_duration"):
        suggest_broll_slots(transcript, slot_duration_sec=0.0)
    stopwords_only = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=10.0,
        sentences=[sentence(0, 3.0, "e o a de que em")],
    )
    filler = suggest_broll_slots(
        stopwords_only,
        max_slots=1,
        min_gap_sec=0.0,
    )
    assert len(filler[0].suggested_queries) == 1
    assert "stock footage" not in filler[0].suggested_queries[0]


def test_apply_broll_validation_errors(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=2.5,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=2.0,
        cuts=1,
    )
    image = _make_small_png(tmp_path / "ok.png", (200, 40, 40))
    placement = {
        "asset_id": "broll_1",
        "local_path": str(image),
        "kind": "image",
        "start_sec": 0.2,
        "end_sec": 1.2,
    }
    with pytest.raises(ValueError, match="empty_broll_placements"):
        apply_broll_project(
            output_dir=tmp_path / "empty",
            job_state_path=job_path,
            placements=[],
        )
    with pytest.raises(ValueError, match="missing_broll_input"):
        apply_broll_project(
            output_dir=tmp_path / "missing-input",
            placements=[placement],
        )
    missing = dict(placement, local_path=str(tmp_path / "missing.png"))
    with pytest.raises(FileNotFoundError, match="broll_asset_missing"):
        apply_broll_project(
            output_dir=tmp_path / "missing-asset",
            job_state_path=job_path,
            placements=[missing],
        )
    assert not (tmp_path / "missing-asset").exists()

    short_video = _make_video(
        tmp_path / "short.mp4",
        seconds=0.1,
        color="green",
    )
    with pytest.raises(ValueError, match="broll_video_too_short"):
        apply_broll_project(
            output_dir=tmp_path / "short-out",
            job_state_path=job_path,
            placements=[
                {
                    "asset_id": "broll_short",
                    "local_path": str(short_video),
                    "kind": "video",
                    "start_sec": 0.0,
                    "end_sec": 0.1,
                }
            ],
        )


def test_approved_false_and_overlap_tracks(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=2.5,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=2.0,
        cuts=1,
    )
    rejected = _make_small_png(tmp_path / "rejected.png", (255, 0, 0))
    first = _make_small_png(tmp_path / "first.png", (0, 255, 0))
    second = _make_small_png(tmp_path / "second.png", (0, 0, 255))
    result = apply_broll_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "broll_rejected",
                "local_path": str(rejected),
                "kind": "image",
                "start_sec": 0.2,
                "end_sec": 1.2,
                "approved": False,
                "spoken_context": "rejeitado",
                "license": "cc0",
                "provider": "openverse",
            },
            {
                "asset_id": "broll_first",
                "local_path": str(first),
                "kind": "image",
                "start_sec": 0.4,
                "end_sec": 1.4,
            },
            {
                "asset_id": "broll_second",
                "local_path": str(second),
                "kind": "image",
                "start_sec": 0.8,
                "end_sec": 1.8,
            },
        ],
    )
    # Approved V2 windows never overlap: the second clip cannot keep
    # >= 1.5 s after being pushed past the first, so it is dropped.
    # The unapproved review-only placement is untouched.
    assert result.placement_count == 2
    assert result.approved_count == 1
    assert "broll_overlap_dropped" in result.warnings
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    review = Path(result.review_html_path).read_text(encoding="utf-8")
    assert "rejeitado" in review
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 2
    assert [asset.approved for asset in manifest.assets] == [
        False,
        True,
    ]
    approved = [a for a in manifest.assets if a.approved]
    for previous, following in zip(approved, approved[1:], strict=False):
        assert following.start_sec >= previous.end_sec


def test_apply_resolves_v2_overlap_trim_and_push(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=8.0,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=8.0,
        cuts=1,
    )
    first = _make_small_png(tmp_path / "first.png", (0, 255, 0))
    second = _make_small_png(tmp_path / "second.png", (0, 0, 255))
    third = _make_small_png(tmp_path / "third.png", (255, 255, 0))
    result = apply_broll_project(
        output_dir=tmp_path / "overlap out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "ov_first",
                "local_path": str(first),
                "kind": "image",
                "start_sec": 0.5,
                "end_sec": 3.5,
            },
            {
                "asset_id": "ov_second",
                "local_path": str(second),
                "kind": "image",
                "start_sec": 3.0,
                "end_sec": 6.0,
            },
            {
                "asset_id": "ov_third",
                "local_path": str(third),
                "kind": "image",
                "start_sec": 5.8,
                "end_sec": 7.8,
            },
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    main = [
        asset
        for asset in manifest.assets
        if not asset.asset_id.endswith("_bg")
    ]
    by_id = {asset.asset_id: asset for asset in main}
    # Trim branch: first end trimmed to 3.0 - 0.10 keeping >= 1.8 s.
    assert by_id["ov_first"].end_sec == pytest.approx(2.9)
    assert by_id["ov_second"].start_sec == pytest.approx(3.0)
    # Push branch: third trimmed would keep < 1.8 s on the second, so
    # it is pushed to second.end + 0.10 instead (keeps >= 1.5 s) --
    # unless trimming wins; either way windows must not overlap.
    ordered = sorted(main, key=lambda asset: asset.start_sec)
    for previous, following in zip(ordered, ordered[1:], strict=False):
        assert following.start_sec >= previous.end_sec
        assert following.start_sec - previous.end_sec >= 0.10 - 1e-9



@pytest.mark.integration
def test_broll_cumulative_kdenlive_and_melt(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    image = _make_red_square_png(tmp_path / "red_square.png")
    green = _make_video(
        tmp_path / "green.mp4",
        seconds=2.0,
        color="green",
    )
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
        with_captions=True,
    )
    output = tmp_path / "broll out"
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="broll_image",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="pan_left",
                zoom_factor=1.10,
                spoken_context="a cidade à noite",
                title="Cidade",
                provider="openverse",
                license="cc0",
                source_url="https://example.test/cidade",
            ),
            BrollPlacement(
                asset_id="broll_video",
                local_path=str(green),
                kind="video",
                start_sec=3.0,
                end_sec=4.0,
                source_in_sec=0.0,
                motion="static",
                spoken_context="o resultado final",
                title="Resultado",
                provider="local",
                license="local",
            ),
        ],
    )
    assert not list(output.rglob("*.mp4"))
    review_path = Path(result.review_html_path)
    assert review_path.is_file()
    review = review_path.read_text(encoding="utf-8")
    assert "a cidade à noite" in review
    assert "o resultado final" in review
    assert "openverse" in review
    assert "cc0" in review

    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["cut", "captions", "broll"]
    assert set(job.manifests) == {"captions", "broll"}
    assert all(Path(path).is_file() for path in job.manifests.values())
    original = read_json_model(job_path, JobState)
    assert original.completed_stages == ["cut", "captions"]

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert manifest.stage == "broll"
    assert len(manifest.assets) == 2
    image_asset, video_asset = manifest.assets
    assert image_asset.kind == "image"
    assert image_asset.approved is True
    assert len(image_asset.meta["transform_keyframes"]) == 2
    assert (image_asset.meta["width"], image_asset.meta["height"]) == (
        1536,
        864,
    )
    assert video_asset.kind == "video"
    assert video_asset.meta["source_in_frame"] == 0
    assert video_asset.meta["asset_duration_frames"] == 30

    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 2
    assert report["audio_tracks"] >= 1
    stage_manifest = read_json_model(
        Path(job.manifests["captions"]),
        StageManifest,
    )
    assert stage_manifest.assets[0].kind == "subtitle"
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )

    if find_melt() is None:
        return
    baseline = compile_envelope_kdenlive(
        job_path,
        tmp_path / "baseline.kdenlive",
    )
    render_kdenlive_mp4(
        baseline,
        tmp_path / "baseline.mp4",
        mode="preview",
        use_nvenc=False,
    )
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "broll.mp4",
        mode="preview",
        use_nvenc=False,
    )
    assert rendered.duration_sec >= 5.8

    first_move = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    second_move = _extract_rgb(
        Path(rendered.output_path),
        2.0,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(first_move, second_move) > 0.005

    baseline_green = _extract_rgb(
        tmp_path / "baseline.mp4",
        3.5,
        tmp_path=tmp_path,
    )
    broll_green = _extract_rgb(
        Path(rendered.output_path),
        3.5,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(baseline_green, broll_green) > 0.05
    assert float(broll_green[:, :, 1].mean()) > 80.0

    no_caption = _extract_rgb(
        Path(rendered.output_path),
        0.2,
        tmp_path=tmp_path,
    )
    with_caption = _extract_rgb(
        Path(rendered.output_path),
        4.8,
        tmp_path=tmp_path,
    )
    assert _changed_ratio(no_caption, with_caption) > 0.001


def test_standalone_video_builds_job(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "standalone.mp4",
        seconds=2.5,
        color="blue",
    )
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=2.5,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=0.0,
                source_end_sec=1.0,
                text="teste",
                words=[
                    EditedWord(
                        word="teste",
                        edited_start_sec=0.0,
                        edited_end_sec=1.0,
                        source_start_sec=0.0,
                        source_end_sec=1.0,
                    )
                ],
            )
        ],
    )
    transcript_path = tmp_path / "standalone_transcript.json"
    write_json_atomic(transcript_path, transcript)
    image = _make_small_png(tmp_path / "image.png", (20, 160, 60))
    result = apply_broll_project(
        output_dir=tmp_path / "standalone out",
        video_path=video,
        transcript_path=transcript_path,
        placements=[
            {
                "asset_id": "broll_img",
                "local_path": str(image),
                "kind": "image",
                "start_sec": 0.2,
                "end_sec": 1.2,
            }
        ],
    )
    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["broll"]
    assert Path(job.base_timeline_path).is_file()
    assert job.edited_transcript_path
    assert Path(job.edited_transcript_path).is_file()
    assert not list(Path(result.output_dir).rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["video_tracks"] >= 2


def test_density_guarantees_video_and_image_per_45s() -> None:
    def make_sentence(
        sentence_id: int,
        start: float,
    ) -> EditedSentence:
        text = "cidade noite carros 3"
        tokens = text.split()
        words = [
            EditedWord(
                word=token,
                edited_start_sec=start + index,
                edited_end_sec=start + index + 1.0,
                source_start_sec=start + index,
                source_end_sec=start + index + 1.0,
            )
            for index, token in enumerate(tokens[:4])
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=words,
        )

    sentences: list[EditedSentence] = []
    for window in range(20):
        sentences.append(make_sentence(window * 2, window * 45 + 5.0))
        sentences.append(make_sentence(window * 2 + 1, window * 45 + 27.0))
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=900.0,
        sentences=sentences,
    )
    slots = suggest_broll_slots(transcript)
    videos = [s for s in slots if s.recommended_kind == "video"]
    images = [s for s in slots if s.recommended_kind == "image"]
    assert len(videos) >= 20
    assert len(images) >= 20
    assert slots == sorted(slots, key=lambda item: item.start_sec)
    assert len({slot.suggested_motion for slot in slots}) >= 3
    for previous, following in zip(slots, slots[1:], strict=False):
        assert following.start_sec >= previous.end_sec


@pytest.mark.integration
def test_cover_image_full_frame_melt(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    vertical = Image.new("RGB", (736, 1472), (230, 20, 20))
    draw = ImageDraw.Draw(vertical)
    draw.rectangle((368, 0, 735, 1471), fill=(20, 220, 20))
    image_path = tmp_path / "vertical.png"
    vertical.save(image_path, format="PNG")
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
        with_captions=False,
    )
    result = apply_broll_project(
        output_dir=tmp_path / "cover out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "broll_cover",
                "local_path": str(image_path),
                "kind": "image",
                "start_sec": 0.5,
                "end_sec": 2.5,
                "motion": "zoom_in",
                "title": "Vertical",
            }
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 1
    prepared = Path(manifest.assets[0].path)
    assert prepared.is_file()
    with Image.open(prepared) as prepared_image:
        assert prepared_image.size == (1536, 864)
        assert prepared_image.mode == "RGB"
    assert manifest.assets[0].meta["width"] == 1536
    assert manifest.assets[0].meta["height"] == 864

    root = ET.parse(result.kdenlive_path).getroot()
    for entry in root.findall(".//playlist/entry"):
        for item in entry.findall("filter"):
            props = {
                prop.get("name") or "": prop.text or ""
                for prop in item.findall("property")
            }
            assert "internal_added" not in props

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "cover.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    top_left = frame[10, 10].astype(int)
    right_center = frame[360, 1270].astype(int)
    assert top_left[0] > top_left[1] + 20
    assert right_center[1] > right_center[0] + 20


def test_suggest_slots_queries_in_english() -> None:
    def sentence(
        sentence_id: int,
        start: float,
        text: str,
    ) -> EditedSentence:
        words = text.split()
        share = 4.0 / len(words)
        edited_words = [
            EditedWord(
                word=word,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, word in enumerate(words)
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=edited_words,
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=[
            sentence(0, 0.0, "o centro de dados ficou lento"),
            sentence(1, 20.0, "a equipe usa notebook no escritorio"),
        ],
    )

    slots = suggest_broll_slots(transcript, max_slots=0)
    all_queries = [
        query for slot in slots for query in slot.suggested_queries
    ]

    assert "data center server room" in all_queries
    assert "office laptop team" in all_queries
    assert all(query.isascii() for query in all_queries)


def test_apply_broll_upscale_warning_attribution_and_final_path(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    image = _make_small_png(tmp_path / "small.png", (10, 200, 30))
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
    )
    output = tmp_path / "broll out2"

    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="small_image",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="zoom_in",
                creator="Ada Lovelace",
                license="CC-BY",
                license_version="4.0",
                source_url="https://example.test/photos/123...",
            )
        ],
    )

    assert any(
        warning.startswith("broll_image_upscaled:")
        for warning in result.warnings
    )
    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    asset = manifest.assets[0]
    assert asset.creator == "Ada Lovelace"
    assert asset.license_version == "4.0"
    assert asset.source_url == ""
    assert Path(result.kdenlive_path).name == "base_final.kdenlive"
    stage_path = output / "stages" / "base_broll.kdenlive"
    assert stage_path.is_file()
    assert stage_path.read_bytes() == Path(result.kdenlive_path).read_bytes()


def test_apply_by_candidate_id_and_missing_candidate(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    green = _make_video(
        tmp_path / "green.mp4",
        seconds=2.0,
        color="green",
    )
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    output = tmp_path / "candidate out"
    output.mkdir(parents=True)
    (output / "broll_catalog.json").write_text(
        json.dumps(
            {
                "vid-1": {
                    "local_path": str(green.resolve()),
                    "kind": "video",
                    "title": "Green clip",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "source_url": "https://example.test/green",
                    "width": WIDTH,
                    "height": HEIGHT,
                    "duration_sec": 2.0,
                }
            }
        ),
        encoding="utf-8",
    )

    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="clip1",
                candidate_id="vid-1",
                kind="video",
                start_sec=0.5,
                end_sec=1.5,
                motion="static",
            )
        ],
    )

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    asset = manifest.assets[0]
    assert asset.creator == "Ada Lovelace"
    assert asset.license_version == "4.0"
    assert asset.path.endswith(".mkv")
    assert Path(asset.path).is_file()

    with pytest.raises(
        ValueError, match="broll_candidate_not_found"
    ):
        apply_broll_project(
            output_dir=tmp_path / "missing candidate out",
            job_state_path=job_path,
            placements=[
                BrollPlacement(
                    asset_id="clip2",
                    candidate_id="nao-existe",
                    kind="video",
                    start_sec=0.5,
                    end_sec=1.5,
                )
            ],
        )

    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="bad1",
            kind="video",
            start_sec=0.0,
            end_sec=1.0,
        )


@pytest.mark.integration
def test_blur_bg_portrait_image_melt_no_black_bars(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    portrait = tmp_path / "portrait.png"
    Image.new("RGB", (600, 900), (220, 30, 30)).save(portrait)
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "blur out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="portrait1",
                local_path=str(portrait),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="static",
                fit_mode="blur_bg",
            )
        ],
    )
    assert Path(result.kdenlive_path).is_file()

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "blur.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    corner = frame[8, 8].astype(int)
    assert center[0] > 150
    assert corner[0] > 15


@pytest.mark.integration
def test_custom_bg_video_43_melt(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    clip43 = tmp_path / "clip43.mp4"
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=red:s=800x600:d=2:r={FPS}",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            str(clip43),
        ],
        timeout=120.0,
        stage="broll_custom_bg_video",
    )
    background = tmp_path / "bg.png"
    Image.new("RGB", (1280, 720), (20, 20, 220)).save(background)
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "custom out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="clip43",
                local_path=str(clip43),
                kind="video",
                start_sec=0.5,
                end_sec=2.5,
                motion="static",
                fit_mode="custom_bg",
                background_image_path=str(background),
            )
        ],
    )

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert len(manifest.assets) == 2
    assert Path(result.kdenlive_path).is_file()

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "custom.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(
        Path(rendered.output_path),
        1.0,
        tmp_path=tmp_path,
    )
    corner = frame[8, 8].astype(int)
    center = frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert corner[2] > corner[0] + 40
    assert center[0] > center[2] + 40


def test_review_overrides_swap_and_spoken_context(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    image_a = _make_small_png(tmp_path / "a.png", (220, 30, 30))
    image_b = _make_small_png(tmp_path / "b.png", (30, 220, 30))
    job_path = _job_fixture(
        tmp_path,
        video,
        duration_sec=6.0,
        with_captions=True,
    )
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "img_b",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.5,
                        "approved": True,
                        "motion": "zoom_out",
                    },
                    {
                        "asset_id": "img_a",
                        "slot_index": 1,
                        "start_sec": 3.0,
                        "end_sec": 5.0,
                        "approved": False,
                        "motion": "static",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=6.0,
                source_start_sec=0.0,
                source_end_sec=6.0,
                text="fala do short agora",
                words=[],
            )
        ],
    )
    transcript_path = job_path.parent / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job_data = read_json_model(job_path, JobState).model_copy(
        update={"edited_transcript_path": str(transcript_path)}
    )
    write_json_atomic(job_path, job_data)

    result = apply_broll_project(
        output_dir=tmp_path / "overrides out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="img_a",
                local_path=str(image_a),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
            ),
            BrollPlacement(
                asset_id="img_b",
                local_path=str(image_b),
                kind="image",
                start_sec=3.0,
                end_sec=5.0,
            ),
        ],
        overrides_path=overrides,
    )

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    first, second = manifest.assets
    assert first.asset_id == "img_b"
    assert first.start_sec == 0.5
    assert first.meta["motion"] == "zoom_out"
    assert second.asset_id == "img_a"
    assert second.approved is False
    review_text = Path(result.review_html_path).read_text(
        encoding="utf-8"
    )
    assert "fala do short agora" in review_text


def test_suggest_slots_conceptual_queries_and_tail_window() -> None:
    def sentence(
        sentence_id: int,
        start: float,
        text: str,
    ) -> EditedSentence:
        words = text.split()
        share = 4.0 / len(words)
        edited_words = [
            EditedWord(
                word=word,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, word in enumerate(words)
        ]
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=start + 4.0,
            source_start_sec=start,
            source_end_sec=start + 4.0,
            text=text,
            words=edited_words,
        )

    sentences = [sentence(0, 0.0, "corrida de ia muito rapida")]
    sentences += [
        sentence(index, index * 45.0, "linha calma do roteiro")
        for index in range(1, 20)
    ]
    sentences.append(sentence(20, 860.0, "fechamento calmo final"))
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=895.0,
        sentences=sentences,
    )

    slots = suggest_broll_slots(transcript, max_slots=0)
    all_queries = [
        query for slot in slots for query in slot.suggested_queries
    ]

    assert "artificial intelligence chip technology" in all_queries
    for blocked in (
        "day footage",
        "b-roll footage",
        "house footage",
        "running footage",
    ):
        assert blocked not in all_queries
    assert any(slot.start_sec >= 855.0 for slot in slots)
    assert any(slot.end_sec > 855.0 for slot in slots)


def test_video_clip_exact_duration_no_crop_and_duplicate_warning(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    short_clip = _make_video(
        tmp_path / "short38.mp4",
        seconds=3.8,
        color="green",
    )
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "exact out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="clip38",
                local_path=str(short_clip),
                kind="video",
                start_sec=0.5,
                end_sec=4.5,
                motion="static",
                fit_mode="cover",
                source_url="https://example.test/dup",
            ),
            BrollPlacement(
                asset_id="clip38b",
                local_path=str(short_clip),
                kind="video",
                start_sec=4.6,
                end_sec=5.6,
                motion="static",
                fit_mode="cover",
                source_url="https://example.test/dup",
            ),
        ],
    )

    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    first = manifest.assets[0]
    assert first.path.endswith(".mkv")
    assert "crop" not in first.meta
    prepared = probe_media(first.path)
    # Prepared .mkv carries the +0.12 s safety margin over the
    # exact 4.0 s slot (manifest end stays exact).
    assert abs(float(prepared.duration_sec) - 4.0) < 0.25
    assert (prepared.width, prepared.height) == (WIDTH, HEIGHT)
    assert any(
        warning.startswith("broll_duplicate_source_detected:")
        for warning in result.warnings
    )

    root = ET.parse(result.kdenlive_path).getroot()
    services = []
    for item in root.findall(".//playlist/entry/filter"):
        prop = item.find("property[@name='mlt_service']")
        services.append(prop.text if prop is not None else "")
    assert "avfilter.crop" not in services


def test_cleanup_unused_broll_pool(tmp_path: Path) -> None:
    output = tmp_path / "pool out"
    pool = output / "broll_pool"
    pool.mkdir(parents=True)
    (pool / "used.mp4").write_bytes(b"used")
    (pool / "unused.mp4").write_bytes(b"unused")
    (pool / "broll_catalog.json").write_text("{}", encoding="utf-8")
    manifest = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="used",
                stage="broll",
                kind="video",
                path=str((pool / "used.mp4").resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    write_json_atomic(manifests_dir / "broll.json", manifest)

    result = cleanup_unused_broll_pool(output)

    assert result["removed"] == ["unused.mp4"]
    assert (pool / "used.mp4").is_file()
    assert (pool / "broll_catalog.json").is_file()
    assert not (pool / "unused.mp4").exists()

    with pytest.raises(FileNotFoundError, match="broll_manifest_missing"):
        cleanup_unused_broll_pool(tmp_path / "no manifest out")


@pytest.mark.integration
def test_new_motions_diagonal_and_slide_melt(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    green = _make_small_png(tmp_path / "green.png", (30, 220, 30))
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)

    result = apply_broll_project(
        output_dir=tmp_path / "motions out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="diag1",
                local_path=str(green),
                kind="image",
                start_sec=0.5,
                end_sec=2.5,
                motion="diagonal_kb",
            ),
            BrollPlacement(
                asset_id="slide1",
                local_path=str(green),
                kind="image",
                start_sec=3.0,
                end_sec=5.0,
                motion="slide_in_right",
            ),
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    slide_frames = manifest.assets[1].meta["transform_keyframes"]
    assert slide_frames[0]["opacity"] == 0.0
    assert slide_frames[1]["x"] == 0

    if find_melt() is None:
        return
    rendered = render_broll_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "motions.mp4",
        mode="preview",
        use_nvenc=False,
    )
    diag_frame = _extract_rgb(
        Path(rendered.output_path), 1.5, tmp_path=tmp_path
    )
    center = diag_frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert center[1] > center[0] + 40
    slide_frame = _extract_rgb(
        Path(rendered.output_path), 4.5, tmp_path=tmp_path
    )
    center = slide_frame[HEIGHT // 2, WIDTH // 2].astype(int)
    assert center[1] > center[0] + 40


def test_parallel_prepare_order_duration_and_failure(
    tmp_path: Path,
) -> None:
    from vf_core.ffmpeg import CoreMediaError

    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=8.0,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    clips = [
        _make_video(
            tmp_path / f"clip{index}.mp4",
            seconds=2.0,
            color=color,
        )
        for index, color in enumerate(
            ("red", "green", "yellow", "magenta")
        )
    ]

    def _placement(index: int, clip: Path) -> BrollPlacement:
        start = 0.2 + index * 1.1
        return BrollPlacement(
            asset_id=f"par_{index}",
            local_path=str(clip),
            kind="video",
            start_sec=start,
            end_sec=start + 0.9,
            motion="static",
            fit_mode="cover",
        )

    result = apply_broll_project(
        output_dir=tmp_path / "parallel out",
        job_state_path=job_path,
        placements=[_placement(i, clip) for i, clip in enumerate(clips)],
    )

    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    assert [asset.asset_id for asset in manifest.assets] == [
        "par_0",
        "par_1",
        "par_2",
        "par_3",
    ]
    for asset in manifest.assets:
        assert asset.path.endswith(".mkv")
        assert Path(asset.path).is_file()
        prepared = probe_media(asset.path)
        assert abs(float(prepared.duration_sec) - 0.9) < 0.15
        assert (prepared.width, prepared.height) == (WIDTH, HEIGHT)
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert not list((tmp_path / "parallel out").rglob("*.tmp.*"))

    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a real video")
    mixed_clips = [clips[0], broken, clips[2], clips[3]]
    fail_output = tmp_path / "parallel fail out"
    with pytest.raises((CoreMediaError, ValueError, OSError)):
        apply_broll_project(
            output_dir=fail_output,
            job_state_path=job_path,
            placements=[
                _placement(i, clip) for i, clip in enumerate(mixed_clips)
            ],
        )
    assert not list(fail_output.rglob("*.tmp.*"))
    assert not (fail_output / "manifests" / "broll.json").exists()
    read_json_model(job_path, JobState)


def test_slot_anchor_word_preroll_and_covered() -> None:
    from vf_broll.slot_selector import suggest_broll_slots

    words = [
        ("hoje", 8.0, 8.4),
        ("eu", 8.4, 8.6),
        ("joguei", 8.6, 9.0),
        ("xadrez", 10.0, 10.5),
        ("com", 10.5, 10.7),
        ("meu", 10.7, 11.0),
        ("irmao", 11.0, 11.5),
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=8.0,
        edited_end_sec=11.5,
        source_start_sec=8.0,
        source_end_sec=11.5,
        text=" ".join(word for word, _s, _e in words),
        words=[
            EditedWord(
                word=word,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
            )
            for word, start, end in words
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=12.0,
        sentences=[sentence],
    )
    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
    )
    assert len(slots) == 1
    slot = slots[0]
    assert slot.anchor_word == "xadrez"
    assert slot.anchor_word_sec == pytest.approx(10.0)
    # Default anchor lead is 0.5 s (maximum 1.0 s): 10.0 - 0.5.
    assert slot.start_sec == pytest.approx(9.5)
    assert slot.anchor_lead_sec == pytest.approx(0.5)
    assert slot.end_sec >= 11.5
    assert slot.covered_text == "xadrez com meu irmao"


def _catalog_fixture(
    tmp_path: Path,
    output: Path,
) -> tuple[Path, Path]:
    pool = output / "broll_pool"
    pool.mkdir(parents=True, exist_ok=True)
    clip_a = _make_video(pool / "clip_a.mp4", seconds=3.0, color="red")
    clip_b = _make_video(pool / "clip_b.mp4", seconds=3.0, color="green")
    catalog = {
        "cand-1": {
            "local_path": str(clip_a),
            "kind": "video",
            "title": "Clipe um",
            "creator": "Ada Lovelace",
            "license": "CC-BY",
            "license_version": "4.0",
            "source_url": "https://example.test/um",
            "provider": "pixabay",
            "query": "xadrez jogo",
            "width": WIDTH,
            "height": HEIGHT,
            "duration_sec": 3.0,
        },
        "cand-2": {
            "local_path": str(clip_b),
            "kind": "video",
            "title": "Clipe dois",
            "creator": "Grace Hopper",
            "license": "CC-BY",
            "license_version": "4.0",
            "source_url": "https://example.test/dois",
            "provider": "pexels",
            "query": "xadrez jogo",
            "width": WIDTH,
            "height": HEIGHT,
            "duration_sec": 3.0,
        },
    }
    (output / "broll_catalog.json").write_text(
        json.dumps(catalog), encoding="utf-8"
    )
    return clip_a, clip_b


def test_apply_candidate_id_pure_propagates_credits(
    tmp_path: Path,
) -> None:
    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    output = tmp_path / "candidate out"
    _catalog_fixture(tmp_path, output)

    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
            }
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.asset_id == "cand-1"
    assert asset.path.endswith(".mkv")
    assert asset.creator == "Ada Lovelace"
    assert asset.license == "CC-BY"
    assert asset.license_version == "4.0"
    assert asset.source_url == "https://example.test/um"
    assert asset.provider == "pixabay"
    assert asset.license != "unknown"
    review_text = Path(result.review_html_path).read_text(
        encoding="utf-8"
    )
    assert 'class="alternative-picker"' in review_text
    assert "cand-2" in review_text


def test_apply_overrides_candidate_swap(tmp_path: Path) -> None:
    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    output = tmp_path / "swap out"
    _catalog_fixture(tmp_path, output)
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "clip",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.0,
                        "approved": True,
                        "motion": "static",
                        "candidate_id": "cand-2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    result = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "clip",
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "motion": "static",
                "fit_mode": "cover",
            }
        ],
        overrides_path=overrides,
    )
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    asset = manifest.assets[0]
    assert asset.creator == "Grace Hopper"
    assert asset.provider == "pexels"
    assert asset.source_url == "https://example.test/dois"
    assert asset.path.endswith(".mkv")


def test_slide_in_zero_fade_from_black(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    clip = _make_video(
        tmp_path / "slide.mp4",
        seconds=4.0,
        color="red",
    )
    job_path = _job_fixture(tmp_path, video, duration_sec=6.0)
    result = apply_broll_project(
        output_dir=tmp_path / "slide out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="slide1",
                local_path=str(clip),
                kind="video",
                start_sec=0.5,
                end_sec=3.5,
                motion="slide_in_right",
                fit_mode="cover",
                fade_in_sec=0.5,
                fade_out_sec=0.5,
            )
        ],
    )
    document = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "fade_from_black" not in document
    assert "fade_to_black" in document
    assert "qtblend" in document


def test_apply_broll_review_overrides_one_step(
    tmp_path: Path,
) -> None:
    from vf_broll.pipeline import apply_broll_review_overrides

    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(tmp_path, base_video, duration_sec=6.0)
    output = tmp_path / "review step out"
    _catalog_fixture(tmp_path, output)
    first = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
            }
        ],
    )
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "cand-1",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.0,
                        "approved": True,
                        "motion": "static",
                        "candidate_id": "cand-2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    outcome = apply_broll_review_overrides(
        Path(first.job_state_path), overrides, output
    )
    assert outcome["ok"] is True
    assert outcome["validation_ok"] is True
    assert outcome["applied_count"] == 1
    assert Path(outcome["kdenlive_path"]).is_file()
    assert Path(outcome["credits_path"]).is_file()
    assert Path(outcome["dashboard_path"]).is_file()
    manifest = read_json_model(
        Path(first.manifest_path), StageManifest
    )
    assert manifest.assets[0].creator == "Grace Hopper"
    credits = Path(outcome["credits_path"]).read_text(encoding="utf-8")
    assert "Grace Hopper" in credits


def test_apply_broll_review_marks_stale_and_refreshes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll import pipeline as broll_pipeline
    from vf_broll.pipeline import apply_broll_review_overrides

    base_video = _make_video(
        tmp_path / "base.mp4",
        seconds=6.5,
        color="blue",
    )
    job_path = _job_fixture(
        tmp_path,
        base_video,
        duration_sec=6.0,
        with_captions=True,
    )
    output = tmp_path / "review stale out"
    _catalog_fixture(tmp_path, output)
    first = apply_broll_project(
        output_dir=output,
        job_state_path=job_path,
        placements=[
            {
                "candidate_id": "cand-1",
                "kind": "video",
                "start_sec": 0.5,
                "end_sec": 2.0,
                "transition": "cut",
            }
        ],
    )
    manifest = read_json_model(
        Path(first.manifest_path), StageManifest
    )
    assert manifest.assets[0].meta["transition"] == "cut"

    audio_manifest = StageManifest(
        stage="audio",
        base_video=str(base_video.resolve()),
        assets=[],
        created_at_utc=datetime.now(UTC).isoformat(),
    )
    audio_path = (
        Path(first.job_state_path).parent / "manifests" / "audio.json"
    )
    write_json_atomic(audio_path, audio_manifest)
    job = read_json_model(Path(first.job_state_path), JobState)
    job = job.model_copy(
        update={
            "manifests": {
                **(job.manifests or {}),
                "audio": str(audio_path),
            }
        }
    )
    write_json_atomic(Path(first.job_state_path), job)

    seen_stale: list[list[str]] = []

    def fake_refresh(path: Path) -> dict:
        current = read_json_model(Path(path), JobState)
        seen_stale.append(list(current.stale_stages or []))
        return {
            "ok": True,
            "refreshed": list(current.stale_stages or []),
            "skipped": [],
            "remaining_stale": [],
        }

    monkeypatch.setattr(
        broll_pipeline, "refresh_downstream_stages", fake_refresh
    )
    overrides = tmp_path / "review_overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": [
                    {
                        "asset_id": "cand-1",
                        "slot_index": 0,
                        "start_sec": 0.5,
                        "end_sec": 2.0,
                        "approved": True,
                        "motion": "static",
                        "candidate_id": "cand-2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    outcome = apply_broll_review_overrides(
        Path(first.job_state_path), overrides, output
    )
    assert seen_stale == [["audio", "captions"]]
    assert outcome["downstream_refresh"]["refreshed"] == [
        "audio",
        "captions",
    ]
    # Review reapply preserves the persisted transition meta.
    manifest_after = read_json_model(
        Path(first.manifest_path), StageManifest
    )
    assert manifest_after.assets[0].meta.get("transition") == "cut"


def test_apply_records_query_provider_meta_and_guide(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=2.5, color="blue"
    )
    job_path = _job_fixture(
        tmp_path, video, duration_sec=2.0, cuts=1
    )
    image = _make_small_png(tmp_path / "typing.png", (40, 200, 40))
    result = apply_broll_project(
        output_dir=tmp_path / "meta out",
        job_state_path=job_path,
        placements=[
            {
                "asset_id": "broll_meta",
                "local_path": str(image),
                "kind": "image",
                "start_sec": 0.5,
                "end_sec": 1.5,
                "query": "typing keyboard",
                "provider": "wikimedia",
            }
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    main = [
        a for a in manifest.assets if not a.asset_id.endswith("_bg")
    ]
    assert main[0].meta.get("query") == "typing keyboard"
    assert main[0].meta.get("provider") == "wikimedia"
    for key in (
        "motion",
        "fit_mode",
        "candidate_id",
        "anchor_lead_sec",
    ):
        assert key in main[0].meta
        assert main[0].meta[key] is not None
    assert isinstance(main[0].meta["candidate_id"], str)
    root = ET.parse(result.kdenlive_path).getroot()
    guides_prop = root.find(
        ".//property[@name='kdenlive:sequenceproperties.guides']"
    )
    assert guides_prop is not None
    guide_comments = [
        str(item.get("comment") or "")
        for item in json.loads(guides_prop.text or "[]")
        if isinstance(item, dict)
    ]
    assert 'B-roll [wikimedia] "typing keyboard"' in guide_comments


def _anchor_transcript(video: Path) -> EditedTranscript:
    specs = [
        (0, "a inteligência artificial transforma tudo", 0.0, 4.0),
        (1, "outra frase qualquer aqui", 5.0, 8.0),
    ]
    sentences = []
    for sid, text, start, end in specs:
        tokens = text.split()
        step = (end - start) / len(tokens)
        sentences.append(
            EditedSentence(
                id=sid,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=text,
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start + i * step,
                        edited_end_sec=start + (i + 1) * step,
                        source_start_sec=start + i * step,
                        source_end_sec=start + (i + 1) * step,
                    )
                    for i, token in enumerate(tokens)
                ],
            )
        )
    return EditedTranscript(
        source_video=str(video.resolve()),
        fps_num=FPS,
        fps_den=1,
        width=WIDTH,
        height=HEIGHT,
        edited_duration_sec=8.0,
        sentences=sentences,
    )


def _anchor_job(tmp_path: Path, video: Path) -> Path:
    work = tmp_path / "anchorjob"
    work.mkdir(parents=True, exist_ok=True)
    base_path = work / "base_timeline.json"
    write_json_atomic(
        base_path, _base_timeline(video, duration_sec=8.0)
    )
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(
        transcript_path, _anchor_transcript(video)
    )
    job = JobState(
        job_id="anchor-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_suggest_slots_skips_screen_recording(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    transcript = _anchor_transcript(video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.5,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.5,
                end_sec=8.0,
                is_screen_recording=False,
            ),
        ],
    )
    slots = suggest_broll_slots(
        transcript,
        density_sec=4.0,
        scene_map=scene_map,
        avoid_screen_recording=True,
    )
    assert slots
    for slot in slots:
        assert not (
            slot.start_sec < 4.5 and slot.end_sec > 0.0
        )
    all_screen = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                is_screen_recording=True,
            )
        ],
    )
    assert (
        suggest_broll_slots(
            transcript,
            density_sec=4.0,
            scene_map=all_screen,
            avoid_screen_recording=True,
        )
        == []
    )


def test_apply_anchor_phrase_resolves_position(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    result = apply_broll_project(
        output_dir=tmp_path / "out",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="inteligência artificial",
                duration_sec=3.5,
            )
        ],
        job_state_path=job_path,
    )
    assert result.placement_count == 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    asset = manifest.assets[0]
    assert asset.meta["anchor_phrase"] == "inteligência artificial"
    assert abs(asset.start_sec - 0.5) < 1.0
    assert abs(
        asset.meta["anchor_resolved_sec"] - asset.start_sec
    ) < 1.0
    assert asset.duration_sec == pytest.approx(3.5, abs=0.05)


def test_apply_anchor_phrase_not_found_fails_closed(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    with pytest.raises(
        ValueError, match="broll_anchor_phrase_not_found"
    ):
        apply_broll_project(
            output_dir=tmp_path / "out",
            placements=[
                BrollPlacement(
                    local_path=str(image),
                    kind="image",
                    anchor_phrase="frase que nao existe aqui",
                    duration_sec=3.0,
                )
            ],
            job_state_path=job_path,
        )


def test_apply_warns_over_screen_recording(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    job = read_json_model(job_path, JobState)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=8.0,
                is_screen_recording=True,
            )
        ],
    )
    scene_path = tmp_path / "anchorjob" / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = job.model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    image = _make_red_square_png(tmp_path / "img.png")
    result = apply_broll_project(
        output_dir=tmp_path / "out",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="inteligência artificial",
                duration_sec=2.0,
            )
        ],
        job_state_path=job_path,
    )
    assert "broll_over_screen_recording" in result.warnings


def test_anchor_phrase_duration_none_defaults_32(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    result = apply_broll_project(
        output_dir=tmp_path / "out_none",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="inteligência artificial",
            )
        ],
        job_state_path=job_path,
    )
    assert result.placement_count == 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    assert manifest.assets[0].duration_sec == pytest.approx(
        3.2, abs=0.05
    )


def test_apply_anchor_lead_default_custom_and_validation(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    image = _make_red_square_png(tmp_path / "img.png")
    match_start = 2.4

    default_result = apply_broll_project(
        output_dir=tmp_path / "out_default",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="transforma tudo",
                duration_sec=2.0,
            )
        ],
        job_state_path=job_path,
    )
    default_manifest = read_json_model(
        Path(default_result.manifest_path), StageManifest
    )
    default_asset = default_manifest.assets[0]
    assert default_asset.start_sec == pytest.approx(
        match_start - 0.5, abs=1e-6
    )
    assert default_asset.meta["anchor_lead_sec"] == pytest.approx(0.5)
    assert default_asset.meta["anchor_word_sec"] == pytest.approx(
        match_start
    )
    assert default_asset.meta["fit_mode"] is not None
    assert default_asset.meta["candidate_id"] == ""

    custom_result = apply_broll_project(
        output_dir=tmp_path / "out_custom",
        placements=[
            BrollPlacement(
                local_path=str(image),
                kind="image",
                anchor_phrase="transforma tudo",
                anchor_lead_sec=0.8,
                duration_sec=2.0,
            )
        ],
        job_state_path=job_path,
    )
    custom_manifest = read_json_model(
        Path(custom_result.manifest_path), StageManifest
    )
    custom_asset = custom_manifest.assets[0]
    assert custom_asset.start_sec == pytest.approx(
        match_start - 0.8, abs=1e-6
    )
    assert custom_asset.meta["anchor_lead_sec"] == pytest.approx(0.8)

    with pytest.raises(ValidationError):
        BrollPlacement(
            local_path=str(image),
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
            anchor_lead_sec=1.1,
        )


def test_apply_adjusts_anchor_word_lead_and_warns_on_collision(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    first = _make_red_square_png(tmp_path / "first.png")
    second = _make_small_png(tmp_path / "second.png", (20, 180, 40))

    adjusted = apply_broll_project(
        output_dir=tmp_path / "out_adjusted",
        placements=[
            BrollPlacement(
                asset_id="far",
                local_path=str(first),
                kind="image",
                start_sec=1.0,
                end_sec=3.0,
                anchor_word="transforma",
                anchor_word_sec=5.0,
            )
        ],
        job_state_path=job_path,
    )
    adjusted_manifest = read_json_model(
        Path(adjusted.manifest_path), StageManifest
    )
    far_asset = adjusted_manifest.assets[0]
    assert far_asset.start_sec == pytest.approx(4.5)
    assert far_asset.end_sec == pytest.approx(6.5)
    assert far_asset.meta["anchor_lead_sec"] == pytest.approx(0.5)

    collided = apply_broll_project(
        output_dir=tmp_path / "out_collided",
        placements=[
            BrollPlacement(
                asset_id="far",
                local_path=str(first),
                kind="image",
                start_sec=1.0,
                end_sec=3.0,
                anchor_word="transforma",
                anchor_word_sec=5.0,
            ),
            BrollPlacement(
                asset_id="blocker",
                local_path=str(second),
                kind="image",
                start_sec=5.0,
                end_sec=7.0,
            ),
        ],
        job_state_path=job_path,
    )
    assert "broll_anchor_lead_exceeded:far" in collided.warnings
    collided_manifest = read_json_model(
        Path(collided.manifest_path), StageManifest
    )
    by_id = {
        asset.asset_id: asset for asset in collided_manifest.assets
    }
    assert by_id["far"].start_sec == pytest.approx(1.0)
    assert by_id["far"].end_sec == pytest.approx(3.0)
    assert float(by_id["far"].meta["anchor_lead_sec"]) > 1.0


def test_suggest_slots_screen_warnings_out(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    transcript = _anchor_transcript(video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.5,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.5,
                end_sec=8.0,
                is_screen_recording=False,
            ),
        ],
    )
    warnings: list[str] = []
    slots = suggest_broll_slots(
        transcript,
        density_sec=4.0,
        scene_map=scene_map,
        avoid_screen_recording=True,
        warnings_out=warnings,
    )
    assert slots
    assert "broll_skipped_screen_recording_windows" in warnings


def test_suggest_slots_coverage_modes(tmp_path: Path) -> None:
    from vf_broll.slot_selector import _GENERIC_BANNED_QUERIES

    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    transcript = _anchor_transcript(video)
    dense = suggest_broll_slots(
        transcript,
        coverage_mode="dense",
        slots_per_45s=3,
        min_slot_duration_sec=4.0,
        max_slot_duration_sec=8.0,
    )
    assert dense
    for slot in dense:
        duration = slot.end_sec - slot.start_sec
        assert 3.9 <= duration <= 8.1
    full = suggest_broll_slots(
        transcript,
        coverage_mode="full_cover",
        min_slot_duration_sec=4.0,
        max_slot_duration_sec=8.0,
    )
    assert full
    assert full[0].start_sec == 0.0
    assert full[-1].end_sec == pytest.approx(8.0)
    for previous, current in zip(full, full[1:], strict=False):
        assert current.start_sec == pytest.approx(
            previous.end_sec
        )
    assert (
        suggest_broll_slots(transcript, coverage_mode="off") == []
    )
    for slot in suggest_broll_slots(transcript):
        for query in slot.suggested_queries:
            assert len(query.split()) >= 2
            assert query.casefold() not in _GENERIC_BANNED_QUERIES


def test_cleanup_broll_preserves_short_referenced_media(
    tmp_path: Path,
) -> None:
    output = tmp_path / "pool out"
    pool = output / "broll_pool"
    pool.mkdir(parents=True)
    (pool / "shared.mp4").write_bytes(b"shared")
    (pool / "orphan.mp4").write_bytes(b"orphan")
    (pool / "broll_catalog.json").write_text("{}", encoding="utf-8")
    manifest = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="main_clip",
                stage="broll",
                kind="video",
                path=str((pool / "shared.mp4").resolve()),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    write_json_atomic(manifests_dir / "broll.json", manifest)
    short_dir = output / "short_02"
    short_dir.mkdir()
    (short_dir / "short_02.kdenlive").write_text(
        '<property name="resource">'
        "../broll_pool/shared.mp4"
        "</property>",
        encoding="utf-8",
    )
    result = cleanup_unused_broll_pool(output)
    assert (pool / "shared.mp4").is_file()
    assert result["removed"] == ["orphan.mp4"]
    assert result["freed_bytes"] == len(b"orphan")
    assert result["kept_referenced_count"] == 1


def test_apply_blocks_ai_generated_candidate(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    image = _make_small_png(tmp_path / "ai.png", (10, 200, 10))
    with pytest.raises(ValueError, match="broll_ai_generated_blocked"):
        apply_broll_project(
            output_dir=tmp_path / "out_ai",
            placements=[
                BrollPlacement(
                    local_path=str(image),
                    kind="image",
                    start_sec=1.0,
                    end_sec=3.0,
                    title="AI generated futuristic city",
                )
            ],
            job_state_path=job_path,
            allow_ai_generated=False,
        )


def test_paired_slots_diversify_anchors(tmp_path: Path) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    specs = [
        (0, "cidade grande outra coisa qualquer", 0.0, 10.0),
        (1, "praia bonita ondas do mar azul", 12.0, 22.0),
        (2, "montanha alta neve no topo", 24.0, 34.0),
        (3, "carro vermelho estrada longa", 36.0, 46.0),
    ]
    sentences = []
    for sid, text, start, end in specs:
        tokens = text.split()
        step = (end - start) / len(tokens)
        sentences.append(
            EditedSentence(
                id=sid,
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=text,
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start + i * step,
                        edited_end_sec=start + (i + 1) * step,
                        source_start_sec=start + i * step,
                        source_end_sec=start + (i + 1) * step,
                    )
                    for i, token in enumerate(tokens)
                ],
            )
        )
    transcript = EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=46.0,
        sentences=sentences,
    )
    slots = suggest_broll_slots(transcript, density_sec=45.0)
    assert len(slots) >= 2
    first_pair = slots[:2]
    assert first_pair[0].anchor_word != first_pair[1].anchor_word


def test_full_cover_dark_channel_zero_gaps(tmp_path: Path) -> None:
    from vf_core.validator import validate_final_project

    base_video = _make_video(
        tmp_path / "dark_base.mp4", seconds=20.0, color="blue"
    )
    job_path = _job_fixture(
        tmp_path, base_video, duration_sec=20.0
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"hide_v1": True, "channel_profile": "dark_channel"}
    )
    write_json_atomic(job_path, job)
    placements: list[dict[str, object]] = []
    for index in range(10):
        start = index * 2.0 + (0.05 if index else 0.0)
        end = (index + 1) * 2.0
        if index % 2 == 0:
            media = _make_video(
                tmp_path / f"dark_clip{index}.mp4",
                seconds=2.0,
                color="green",
            )
            kind = "video"
        else:
            media = _make_small_png(
                tmp_path / f"dark_img{index}.png", (255, 0, 0)
            )
            kind = "image"
        placements.append(
            {
                "candidate_id": f"dark-{index}",
                "kind": kind,
                "local_path": str(media),
                "start_sec": start,
                "end_sec": end,
            }
        )
    output = tmp_path / "dark_out"

    result = apply_broll_project(
        output_dir=output,
        placements=placements,
        job_state_path=job_path,
        full_cover=True,
    )

    report = validate_final_project(
        Path(result.kdenlive_path),
        Path(result.job_state_path),
        write_reports=False,
    )
    assert report["ok"] is True, report["errors"]
    assert report["editorial_checks"]["dark_channel_black_gaps"] == 0
    assert (
        report["editorial_checks"]["dark_channel_coverage_pct"]
        >= 99.9
    )
    raw = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "<blank" not in raw


def test_apply_broll_preserves_short_kdenlive_name(
    tmp_path: Path,
) -> None:
    base_video = _make_video(
        tmp_path / "short_base.mp4", seconds=6.5, color="blue"
    )
    input_job_path = _job_fixture(
        tmp_path, base_video, duration_sec=6.0
    )
    output = tmp_path / "short_proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    source_job = read_json_model(input_job_path, JobState)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = source_job.model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(job_path, job)
    clip = _make_video(
        tmp_path / "short_clip.mp4", seconds=2.0, color="green"
    )

    result = apply_broll_project(
        output_dir=output,
        placements=[
            {
                "candidate_id": "short-clip",
                "kind": "video",
                "local_path": str(clip),
                "start_sec": 0.5,
                "end_sec": 2.0,
            }
        ],
        job_state_path=job_path,
    )

    assert Path(result.kdenlive_path) == short_kdenlive.resolve()
    assert not list(output.glob("*_final.kdenlive"))
    assert not (output / "short_01_job_state.json").exists()
    assert not (output / "job_state.json").exists()
    assert Path(result.job_state_path) == job_path.resolve()


def test_cleanup_unused_broll_in_dados_layout(
    tmp_path: Path,
) -> None:
    output = tmp_path / "proj"
    manifests_dir = output / "_dados" / "manifests"
    assets_dir = output / "_dados" / "assets" / "broll"
    manifests_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)
    used = assets_dir / "used.mp4"
    used.write_bytes(b"used")
    unused = assets_dir / "unused.mp4"
    unused.write_bytes(b"unused!")
    catalog = assets_dir / "broll_catalog.json"
    catalog.write_text("{}", encoding="utf-8")
    (manifests_dir / "broll.json").write_text(
        json.dumps(
            {
                "assets": [
                    {"path": str(used), "asset_id": "used-1"}
                ]
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_broll_pool(output)

    assert result["ok"] is True
    assert used.is_file()
    assert catalog.is_file()
    assert not unused.exists()


def test_prepare_video_clip_zeroes_rotation(tmp_path: Path) -> None:
    import struct as _struct

    from vf_broll.pipeline import _prepare_video_clip

    source = _make_video(
        tmp_path / "rodado.mp4", seconds=2.0, color="blue"
    )
    payload = bytearray(source.read_bytes())
    tkhd_at = payload.find(b"tkhd")
    assert tkhd_at > 0
    version = payload[tkhd_at + 4]
    matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
    payload[matrix_at : matrix_at + 36] = _struct.pack(
        ">9i",
        0,
        0x00010000,
        0,
        -0x00010000,
        0,
        0,
        0,
        0,
        0x40000000,
    )
    source.write_bytes(bytes(payload))
    probe = probe_media(source)
    assert probe.rotation in (90, 270)

    dest = tmp_path / "assets" / "broll" / "clip.mkv"
    profile = KdenliveProfile(
        width=WIDTH, height=HEIGHT, fps_num=FPS, fps_den=1
    )
    _prepare_video_clip(
        source,
        dest,
        source_in_sec=0.0,
        duration_sec=2.0,
        probe=probe,
        profile=profile,
    )
    prepared = probe_media(dest)
    assert prepared.rotation == 0
    assert (prepared.width, prepared.height) == (WIDTH, HEIGHT)


def test_apply_anchor_word_inside_placement_window(
    tmp_path: Path,
) -> None:
    import re as _re

    from vf_broll.slot_selector import _pick_anchor_word

    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    transcript = _anchor_transcript(video)
    sentence = transcript.sentences[0]
    overall = _pick_anchor_word(sentence)
    windowed = _pick_anchor_word(sentence, window=(2.0, 4.0))
    assert overall is not None and windowed is not None

    image = _make_small_png(tmp_path / "img.png", (10, 200, 10))
    result = apply_broll_project(
        output_dir=tmp_path / "anchor out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="anchor_img",
                local_path=str(image),
                kind="image",
                start_sec=2.0,
                end_sec=4.0,
                motion="static",
            )
        ],
    )
    review = Path(result.review_html_path).read_text(
        encoding="utf-8"
    )
    marked = _re.search(r"<mark[^>]*>([^<]+)</mark>", review)
    assert marked is not None
    assert marked.group(1) == windowed.word
    assert marked.group(1) != overall.word
    assert 2.0 <= float(windowed.edited_start_sec) or (
        windowed.edited_start_sec < 4.0
        and windowed.edited_end_sec > 2.0
    )


def test_apply_manual_anchor_lead_and_applied_video_paths(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    image = _make_small_png(tmp_path / "manual.png", (10, 200, 10))
    result = apply_broll_project(
        output_dir=tmp_path / "manual_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="manual_speech",
                local_path=str(image),
                kind="image",
                start_sec=1.0,
                end_sec=3.0,
            )
        ],
    )
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    speech_asset = manifest.assets[0]
    assert speech_asset.meta["anchor_word"]
    assert float(speech_asset.meta["anchor_lead_sec"]) <= 1.0

    silent_result = apply_broll_project(
        output_dir=tmp_path / "silent_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="manual_silent",
                local_path=str(image),
                kind="image",
                start_sec=4.15,
                end_sec=4.85,
            )
        ],
    )
    silent_manifest = read_json_model(
        Path(silent_result.manifest_path), StageManifest
    )
    silent_asset = silent_manifest.assets[0]
    assert silent_asset.meta["anchor_word"] == ""
    assert float(silent_asset.meta["anchor_lead_sec"]) == 0.0

    clip = _make_video(
        tmp_path / "clip.mp4", seconds=2.0, color="green"
    )
    video_result = apply_broll_project(
        output_dir=tmp_path / "video_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="manual_video",
                local_path=str(clip),
                kind="video",
                start_sec=0.5,
                end_sec=2.0,
                motion="static",
            )
        ],
    )
    video_manifest = read_json_model(
        Path(video_result.manifest_path), StageManifest
    )
    applied = video_manifest.meta["applied_video_paths"]
    assert applied
    assert video_result.applied_video_paths == applied
    for raw in applied:
        path = Path(raw)
        assert path.is_absolute()
        assert path.is_file()
    main_video = [
        asset
        for asset in video_manifest.assets
        if asset.kind == "video"
    ]
    assert str(Path(main_video[0].path).resolve()) in applied


def test_apply_duplicate_source_warning_and_reject(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    image = _make_small_png(tmp_path / "dup.png", (200, 20, 20))
    placements = [
        BrollPlacement(
            asset_id="dup_a",
            local_path=str(image),
            kind="image",
            start_sec=0.5,
            end_sec=1.5,
        ),
        BrollPlacement(
            asset_id="dup_b",
            local_path=str(image),
            kind="image",
            start_sec=2.0,
            end_sec=3.0,
        ),
    ]
    result = apply_broll_project(
        output_dir=tmp_path / "dup_out",
        job_state_path=job_path,
        placements=placements,
    )
    assert any(
        warning.startswith("broll_duplicate_source_detected:")
        for warning in result.warnings
    )
    assert result.duplicate_sources
    with pytest.raises(
        ValueError, match="broll_duplicate_source_detected"
    ):
        apply_broll_project(
            output_dir=tmp_path / "dup_reject",
            job_state_path=job_path,
            placements=placements,
            reject_duplicates=True,
        )


def test_apply_repositions_placement_out_of_screen_recording(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    video = _make_video(
        tmp_path / "base.mp4", seconds=8.0, color="blue"
    )
    job_path = _anchor_job(tmp_path, video)
    scene_map = SceneMap(
        source_video=str(video.resolve()),
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=4.0,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=4.0,
                end_sec=8.0,
                is_screen_recording=False,
            ),
        ],
    )
    scene_path = job_path.parent / "scene_map.json"
    write_json_atomic(scene_path, scene_map)
    job = read_json_model(job_path, JobState).model_copy(
        update={"scene_map_path": str(scene_path.resolve())}
    )
    write_json_atomic(job_path, job)
    image = _make_small_png(tmp_path / "move.png", (20, 20, 200))
    result = apply_broll_project(
        output_dir=tmp_path / "reposition_out",
        job_state_path=job_path,
        placements=[
            BrollPlacement(
                asset_id="moved",
                local_path=str(image),
                kind="image",
                start_sec=0.5,
                end_sec=1.5,
            )
        ],
        avoid_screen_recording=True,
    )
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    moved = manifest.assets[0]
    assert moved.start_sec >= 4.0 - 1e-6
    assert moved.end_sec <= 8.0 + 1e-6
    assert "broll_over_screen_recording" not in result.warnings
    assert "broll_repositioned_screen_recording" in result.warnings
````

## File: vf-broll/tests/test_broll_phase3_mcp_cli_setup.py
````python
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
from PIL import Image
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)

from vf_broll import mcp_server, setup_local

ROOT = Path(__file__).resolve().parents[1]


def _broll_job(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-broll source")
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=3.0,
                edited_end_sec=6.0,
                source_start_sec=3.0,
                source_end_sec=6.0,
                text="cidade à noite com 3 carros",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=3.0 + index * 0.75,
                        edited_end_sec=3.0 + (index + 1) * 0.75,
                        source_start_sec=3.0 + index * 0.75,
                        source_end_sec=3.0 + (index + 1) * 0.75,
                    )
                    for index, word in enumerate(
                        "cidade à noite com 3 carros".split()
                    )
                ],
            ),
            EditedSentence(
                id=1,
                edited_start_sec=8.0,
                edited_end_sec=11.0,
                source_start_sec=8.0,
                source_end_sec=11.0,
                text="o projeto segue em linha reta",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=8.0 + index * 0.75,
                        edited_end_sec=8.0 + (index + 1) * 0.75,
                        source_start_sec=8.0 + index * 0.75,
                        source_end_sec=8.0 + (index + 1) * 0.75,
                    )
                    for index, word in enumerate(
                        "o projeto segue em linha reta".split()
                    )
                ],
            ),
        ],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    profile = KdenliveProfile(
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=2.0,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source.resolve()),
                kind="video",
                duration_frames=60,
                width=640,
                height=360,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="broll-job",
        project_dir=str(tmp_path),
        source_video=str(source.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path, transcript_path


def _write_png(path: Path) -> Path:
    Image.new("RGB", (800, 600), (180, 40, 40)).save(
        path,
        format="PNG",
    )
    return path


def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None:
    job_path, _transcript_path = _broll_job(tmp_path)
    media = tmp_path / "media"
    media.mkdir()
    _write_png(media / "cidade.png")
    output = tmp_path / "out"

    async def _run() -> tuple[dict, dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "broll_health",
                "broll_suggest_slots",
                "broll_locate_phrase",
                "broll_search",
                "broll_search_batch",
                "broll_apply",
                "broll_apply_review",
                "broll_render",
                "broll_cleanup_unused",
            }
            health = await client.call_tool("broll_health", {})
            slots = await client.call_tool(
                "broll_suggest_slots",
                {
                    "job_state_path": str(job_path),
                    "max_slots": 2,
                    "min_gap_sec": 1.0,
                },
            )
            search = await client.call_tool(
                "broll_search",
                {
                    "query": "cidade",
                    "output_dir": str(output / "search"),
                    "kind": "image",
                    "orientation": "landscape",
                    "limit": 1,
                    "local_media_dir": str(media),
                    "providers": ["local"],
                },
            )
            candidate = search.data["candidates"][0]
            applied = await client.call_tool(
                "broll_apply",
                {
                    "output_dir": str(output / "apply"),
                    "job_state_path": str(job_path),
                    "items": [
                        {
                            "asset_id": "broll_cidade",
                            "local_path": candidate["local_path"],
                            "kind": "image",
                            "start_sec": 0.3,
                            "end_sec": 1.3,
                            "motion": "pan_left",
                            "spoken_context": "cidade à noite",
                            "title": "Cidade",
                            "provider": "local",
                            "license": "local",
                        }
                    ],
                },
            )
            return (
                health.data,
                slots.data,
                search.data,
                applied.data,
            )

    health, slots, search, applied = asyncio.run(_run())
    assert health["ok"] is True
    assert health["version"] == "1.20.0"
    assert health["providers"]["openverse"]["configured"] is True
    assert health["providers"]["wikimedia"]["configured"] is True
    assert slots["ok"] is True
    assert slots["slot_count"] == len(slots["slots"])
    assert slots["slot_count"] >= 1
    assert slots["slots"][0]["suggested_queries"]
    assert search["ok"] is True
    assert search["count"] == 1
    assert search["candidates"][0]["provider"] == "local"
    assert Path(search["candidates"][0]["local_path"]).is_file()
    assert applied["ok"] is True
    assert applied["placement_count"] == 1
    assert applied["approved_count"] == 1
    assert Path(applied["kdenlive_path"]).is_file()
    assert Path(applied["manifest_path"]).is_file()
    assert Path(applied["review_html_path"]).is_file()
    assert not list((output / "apply").rglob("*.mp4"))
    report = validate_kdenlive_file(
        Path(applied["kdenlive_path"])
    )
    assert report["ok"] is True
    assert report["video_tracks"] >= 2
    manifest = read_json_model(
        Path(applied["manifest_path"]),
        StageManifest,
    )
    assert manifest.stage == "broll"
    assert len(manifest.assets) == 1


def test_mcp_structured_errors(tmp_path: Path) -> None:
    job_path, _transcript_path = _broll_job(tmp_path)
    image = _write_png(tmp_path / "ok.png")
    missing = tmp_path / "missing.png"

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            no_input = await client.call_tool(
                "broll_apply",
                {
                    "output_dir": str(tmp_path / "no-input"),
                    "items": [
                        {
                            "asset_id": "x",
                            "local_path": str(image),
                            "kind": "image",
                            "start_sec": 0.1,
                            "end_sec": 0.9,
                        }
                    ],
                },
            )
            missing_asset = await client.call_tool(
                "broll_apply",
                {
                    "output_dir": str(tmp_path / "missing"),
                    "job_state_path": str(job_path),
                    "items": [
                        {
                            "asset_id": "x",
                            "local_path": str(missing),
                            "kind": "image",
                            "start_sec": 0.1,
                            "end_sec": 0.9,
                        }
                    ],
                },
            )
            empty_query = await client.call_tool(
                "broll_search",
                {
                    "query": "  ",
                    "output_dir": str(tmp_path / "search"),
                    "providers": ["local"],
                },
            )
            return (
                no_input.data,
                missing_asset.data,
                empty_query.data,
            )

    no_input, missing_asset, empty_query = asyncio.run(_run())
    assert no_input["ok"] is False
    assert no_input["error_code"] == "missing_broll_input"
    assert no_input["fix_hint"]
    assert missing_asset["ok"] is False
    assert missing_asset["error_code"] == "broll_asset_missing"
    assert empty_query["ok"] is False
    assert empty_query["error_code"] == "missing_broll_query"


def test_cli_health_subprocess() -> None:
    result = subprocess.run(
        ["uv", "run", "vf-broll", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["version"] == "1.20.0"
    assert "providers" in payload
    assert "melt_ok" in payload


def test_setup_local_preserves_vf_cut_and_agents(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    target = tmp_path / "project"
    target.mkdir()
    original_agents = "# existing vf-cut guide\n"
    (target / "AGENTS.md").write_text(
        original_agents,
        encoding="utf-8",
    )
    config = {
        "mcp": {
            "vf-cut": {
                "type": "local",
                "command": ["vf-cut-mcp"],
            }
        }
    }
    (target / "opencode.json").write_text(
        "\ufeff" + json.dumps(config),
        encoding="utf-8",
    )

    summary = setup_local.run(
        target,
        create=True,
        self_check=False,
    )
    assert summary["ok"] is True
    assert summary["backup"]
    persisted = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in persisted["mcp"]
    entry = persisted["mcp"]["vf-broll"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        original_agents
    )
    assert (target / "VF_BROLL_GUIDE.md").is_file()
    assert summary["vf_broll_guide"]
    assert not (target / "opencode.json").read_bytes().startswith(
        b"\xef\xbb\xbf"
    )

    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        setup_local.SetupError,
        match="global_config_forbidden",
    ):
        setup_local.run(global_dir, create=True, self_check=False)


def test_wrappers_agents_and_readme_contract() -> None:
    install_wrapper = (ROOT / "instalar_vf_broll.bat").read_text(
        encoding="utf-8"
    )
    prepare_wrapper = (
        ROOT / "preparar_pasta_vf_broll.bat"
    ).read_text(encoding="utf-8")
    unified_install = (
        ROOT.parent / "instalar_vf_studio.bat"
    ).read_text(encoding="utf-8")
    unified_prepare = (
        ROOT.parent / "preparar_pasta_vf_studio.bat"
    ).read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for wrapper in (install_wrapper, prepare_wrapper):
        assert "v1.20.0" in wrapper
        assert "call" in wrapper.lower()
    assert "instalar_vf_studio.bat" in install_wrapper.lower()
    assert "preparar_pasta_vf_studio.bat" in prepare_wrapper.lower()
    assert "taskkill /f /im vf-broll-mcp.exe" in (
        unified_install.lower()
    )
    assert "vf-broll" in unified_install.lower()
    assert "v3.7.0" in unified_install
    assert "v3.7.0" in unified_prepare
    assert "chcp 65001" in unified_install.lower()
    assert 'set "pythonutf8=1"' in unified_install.lower()
    assert 'set "pythonioencoding=utf-8"' in unified_install.lower()

    assert len(agents.splitlines()) <= 60
    for tool in (
        "broll_health",
        "broll_suggest_slots",
        "broll_search",
        "broll_apply",
        "broll_render",
        "broll_cleanup_unused",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "review.html" in agents
    assert "qtblend" in agents or "Ken Burns" in agents
    assert "openverse" in agents and "wikimedia" in agents
    assert "PEXELS_API_KEY" in agents
    assert "PIXABAY_API_KEY" in agents
    assert "keyless" in readme.lower()
    assert "openverse" in readme and "wikimedia" in readme


def test_health_capability_summary_keyless_degradation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    payload = mcp_server.broll_health_impl("")
    summary = payload["capability_summary"]
    assert summary["video_keyed_providers"] == []
    assert summary["video_degraded_keyless"] is True
    assert "PEXELS" in summary["hint"]
    monkeypatch.setenv("PEXELS_API_KEY", "test-key")
    payload = mcp_server.broll_health_impl("")
    summary = payload["capability_summary"]
    assert summary["video_keyed_providers"] == ["pexels"]
    assert summary["video_degraded_keyless"] is False


def test_broll_locate_phrase_impl(tmp_path: Path) -> None:
    job_path, _transcript_path = _broll_job(tmp_path)
    payload = mcp_server.broll_locate_phrase_impl(
        str(job_path), "carros", max_matches=3
    )
    assert payload["ok"] is True
    assert payload["count"] >= 1
    assert payload["matches"][0]["start_sec"] == pytest.approx(6.75)


def test_suggest_slots_inherits_profile_durations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.profiles import ChannelProfile

    job_path, _transcript_path = _broll_job(tmp_path)
    profile = ChannelProfile(
        name="custom",
        broll_min_duration_sec=9.0,
        broll_max_duration_sec=10.0,
    )
    monkeypatch.setattr(
        mcp_server, "resolve_job_profile", lambda _src=None: profile
    )
    payload = mcp_server.broll_suggest_slots_impl(
        job_state_path=str(job_path),
    )
    assert payload["ok"] is True
    durations = [
        slot["end_sec"] - slot["start_sec"]
        for slot in payload["slots"]
    ]
    assert durations
    # Profile bounds (9-10 s) exceed the old 5.5 s ceiling.
    assert max(durations) > 5.5


def test_search_impl_inherits_profile_local_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.profiles import ChannelProfile

    captured: dict[str, object] = {}
    profile = ChannelProfile(
        name="custom", local_broll_dir=str(tmp_path / "approved")
    )
    monkeypatch.setattr(
        mcp_server, "resolve_job_profile", lambda _src=None: profile
    )

    def fake_search(_query, _out, **kwargs):
        captured.update(kwargs)
        return [], []

    monkeypatch.setattr(mcp_server, "search_broll", fake_search)
    payload = mcp_server.broll_search_impl(
        "cidade",
        str(tmp_path / "out"),
        job_state_path=str(tmp_path / "job_state.json"),
    )
    assert payload["ok"] is True
    assert captured["approved_dir"] == str(
        tmp_path / "approved"
    )
````

## File: vf-broll/AGENTS.md
````markdown
# vf-broll v1.20.0 — B-roll free Kdenlive-first

Você opera o `vf-broll` via MCP. O padrão é **modo `2b`**: trabalhe sobre
`job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, tema/cena,
quantidade de inserções e se aceita o fallback keyless sem chaves de API.

## Fluxo obrigatório

1. `broll_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e provedores.
2. `broll_suggest_slots`/`broll_locate_phrase`: slots do transcript com `spoken_context` (slots pulam gravações de tela do `scene_map`; perfil do canal herdado do `JobState.channel_profile`),
   `suggested_queries`, `anchor_word` (lead padrão `0.5 s`, teto `1.0 s` antes da palavra; `anchor_lead_sec`),
   `covered_text`, pacing variável (`variable_pacing`, 2.5–5.5 s), piso de 2.0 s por slot e queries 100% EN visuais sem `closeup view` abstrato; 2ª passagem fecha 1 vídeo + 1 imagem por janela elegível de `density_sec` (gap >= 0,8 s, respeitando `screen_recording`/V3), fallback rotativo por janela (`person/workspace/desk`), sem `"software tool"`/`"3d modeling design computer screen"`/`"daily life scene"`.
3. `broll_search`: busque mídia free em cascata e baixe só o que for validado.
   - `PEXELS_API_KEY`/`PIXABAY_API_KEY`/`UNSPLASH_ACCESS_KEY`/
     `COVERR_API_KEY` são opcionais (Unsplash fotos, Coverr vídeo;
     cache de busca de 24 h em `cache/search_cache.json`);
   - sem chaves, usa `openverse`/`wikimedia` (keyless) e `local_media_dir`;
   - busca com retry/backoff (429/5xx), queries em inglês e relevância
     por título; downloads vão para `broll_pool/` (nada solto na raiz);
     imagem menor que o canvas gera `broll_image_upscaled`;
   - nunca invente mídia procedural; se nada for válido, retorne `warnings`.
   - imagem: bônus de score `+3.0` se `width>=1920`, `0.0` em `1600..1919`, `-1.5` se `<1600`; provedores de imagem com chave põem `unsplash`/`pexels` antes de `pixabay`; Pixabay vídeo troca `large` por `medium` `>=1280x720` quando `size` excede 40 MB e falha de tamanho vira warning por candidato `broll_video_too_large_skipped:<candidate_id>` sem abortar o provedor.
   - `broll_search_batch`: lote de queries com 1 cliente/catálogo (`limit=2` por slot), circuit-breaker 429 por provedor (3× abre) e warnings deduplicados (máx. 25, log completo em `cache/broll_warnings.json`); `shared_cache_dir` compartilha cache de busca **e** downloads (`<shared>/downloads/`, sem re-baixar a mesma mídia) e `broll_health.capability_summary` avisa vídeo keyless degradado.
   - Mídia aprovada: `source_mode="auto"` (default) usa todos os aprovados de `~/.vf-studio/approved/broll` primeiro e só completa online o que faltar (zero HTTP se bastarem); `"approved_only"`/`"online_only"` forçam o lado; candidatos online com termos de violência/NSFW (`_UNSAFE_CONTENT_TERMS`) ou vídeo > 180 s nos metadados nunca são baixados; guias Kdenlive mostram `B-roll [provedor] "busca"`; queries genéricas de 1 palavra viram cenas visuais (`broll_generic_query_expanded`), candidatos online abaixo da relevância mínima caem (`broll_low_relevance_filtered`), filtro negativo por domínio descarta mismatch (`broll_negative_mismatch_filtered`, ex.: `axe woodworking tool` para `developer typing laptop code`) e os modos `dense`/`full_cover` vêm de `broll_coverage_mode` do perfil (`full_cover`: blocos contíguos gap 0 até o fim do vídeo com `transition="cut"`; `sparse`/`dense` fora das janelas `v1_camera_fx`).
4. `broll_apply`: envie os `items` aprovados por `local_path` ou
   `candidate_id` puro (ou `anchor_phrase`+`duration_sec` resolvidos via `locate_phrase`; `anchor_lead_sec` default 0.5, máximo 1.0; créditos do catálogo `broll_catalog.json`; placement manual sem `anchor_word` recebe auto-âncora com `anchor_lead_sec <= 1.0` e `0.0` sem fala), janelas aprovadas sem sobreposição em V2 (apara/empurra/descarta) e fora de `screen_recording` quando `avoid_screen_recording=True` (reposiciona; avisa `broll_over_screen_recording` só se não houver espaço), duplicado gera `broll_duplicate_source_detected` e falha com `reject_duplicates=True`; `broll.json` grava `meta.applied_video_paths` com caminhos absolutos existentes dos vídeos aprovados, com `start_sec`,
   `end_sec`, `kind`, `motion` (10 movimentos: `zoom_in`, `zoom_out`,
   `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `diagonal_kb`,
   `slide_in_right`, `slide_in_bottom` ou `static`), `transition` (`auto`/`fade`/`cut`) e fades **dentro de cada item**. Mídia que
   não preenche o frame usa `fit_mode` (`cover`, `blur_bg` com fundo
   desfocado ou `custom_bg` com `background_image_path`); imagens usam
   Ken Burns no `qtblend` e vídeos são pré-cortados em `.mkv` (limites
   40 MB/180 s na busca; `slide_in_*` sem fade duplo). Cada `AssetEntry` grava em `meta` `motion`, `fit_mode`, `candidate_id`, `anchor_word`, `anchor_word_sec` e `anchor_lead_sec` (nunca `motion`/`fit_mode`/`candidate_id` nulos). Após revisar, reaplique com `broll_apply_review` (1 passo; recalcula áudio/legendas via `refresh_downstream=True`) ou `overrides_path`.
5. Confira `kdenlive_path`, `manifest_path`, `review_html_path`,
   `job_state_path`, `placement_count` e `approved_count`.
6. Só gere MP4 se o usuário pedir: `broll_render` (`preview`/`final`).

## Regras

- **Nunca** chame `broll_render` no fluxo normal; `2b` não cria `.mp4`.
- `broll_apply` valida `100%` dos `local_path` antes de gravar e preserva
  `cut`/`captions`/outros manifestos no `job_state.json`.
- `review.html` lista contexto/licença/provedor, destaca a `anchor_word` e
  as palavras cobertas e troca a mídia por alternativas no card;
  `approved=False` aparece na revisão mas não entra no `.kdenlive`.
- Imagem: quadrado/padrão deve cobrir o canvas; use `zoom_factor` 1.06–1.18.
- Vídeo B-roll: `source_in_sec` é clampado; vídeo inteiro < 0,2 s falha com
  `broll_video_too_short`.
- `broll_cleanup_unused` remove downloads do `broll_pool/` não referenciados (exige `broll_apply` prévio; retorna `freed_bytes`/`kept_referenced_count`, preserva referências de qualquer `.kdenlive` incl. `short_*`; vídeo 90°/270° rejeitado em `landscape` e imagem <1600px avisada).
- Preserve `opencode.json` local; nunca altere o config global nem grave
  chaves de API em texto.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, slots, licenças, provedores e se o
  render foi opt-in.
````

## File: vf-broll/instalar_vf_broll.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-broll v1.20.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-broll/preparar_pasta_vf_broll.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-broll v1.20.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-broll/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-broll"
version = "1.20.0"
description = "Free B-roll search and Ken Burns Kdenlive projects for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "httpx>=0.27",
    "numpy>=1.26",
    "pillow>=10",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-broll = "vf_broll.cli:main"
vf-broll-mcp = "vf_broll.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_broll"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_broll/AGENTS.md"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
markers = [
    "integration: tests that require melt or long media jobs",
]

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_broll"]
````

## File: vf-broll/README.md
````markdown
# vf-broll v1.20.0

Busca de B-roll free, revisão e compilação Kdenlive-first (`2b`, sem MP4
intermediário), com Ken Burns via `qtblend`.

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions` e
`vf-broll`, valida os quatro e registra todos os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## Chaves opcionais

- `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `UNSPLASH_ACCESS_KEY` e
  `COVERR_API_KEY` habilitam os provedores com chave (Unsplash:
  fotos com tracking `download_location`; Coverr: vídeos, com
  `allow_ai_generated=False` por padrão). Configure pelo
  `configurar_apis.bat` da raiz.
- Sem chaves, a cascata usa `openverse` e `wikimedia` (keyless) e depois
  `local_media_dir`. Nenhuma chave é gravada em `opencode.json` nem logada.
- Use `providers_status()` ou `broll_health` para ver o que está disponível.

## CLI

```bash
vf-broll health
vf-broll suggest-slots --job-state ./work/job_state.json
vf-broll search --query "cidade à noite" --output-dir ./broll \
  --kind image --orientation landscape --limit 5
vf-broll apply --output-dir ./broll \
  --job-state ./work/job_state.json --items ./items.json
vf-broll render ./broll/projeto_broll.kdenlive ./broll/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (9 tools)

`broll_locate_phrase` localiza palavras/frases no transcript do job;
`anchor_phrase` + `duration_sec` posicionam placements por frase,
slots evitam gravação de tela (`scene_map`) e o lote gera
`broll_candidates.html` para curadoria visual.

- `broll_health` — FFmpeg, melt, NVENC, provedores, versões e
  `capability_summary` (avisa vídeo keyless degradado sem chaves).
- `broll_suggest_slots` — janelas de B-roll a partir do transcript, alinhadas
  à palavra-chave (`anchor_word`) com `anchor_lead_sec` padrão de `0,5 s`
  (teto rígido de `1,0 s` antes da palavra, nunca antes da sentença),
  piso de 2,0 s por slot e queries visuais em inglês (sem misturar
  stopwords/verbos em português nem sufixo `closeup view` abstrato).
- `broll_search` — cascata free + download validado + warnings;
  `shared_cache_dir` compartilha o cache de buscas **e** de downloads
  (`<shared>/downloads/` reusado entre vídeos, sem re-baixar a mesma
  mídia); ranking de imagens com bônus de score (`+3,0` para `>=1920px`,
  `0,0` em `1600..1919px`, `-1,5` abaixo de `1600px`), provedores de
  imagem com `unsplash`/`pexels` antes de `pixabay`, fallback Pixabay
  `large`→`medium` (`>=1280x720`) acima de 40 MB e skip por candidato
  `broll_video_too_large_skipped:<candidate_id>`. `source_mode`
  (`auto` default): aprovados de `~/.vf-studio/approved/broll` primeiro
  (zero HTTP se bastarem), completa online só o que faltar; candidatos
  com violência/NSFW ou vídeo > 180 s (metadados) nunca são baixados.
- `broll_search_batch` — lote de queries com 1 cliente HTTP/catálogo,
  circuit-breaker 429 por provedor, warnings deduplicados (máx. 25,
  log completo em `cache/broll_warnings.json`) e dedup cross-query
  (mesmo candidato nunca se repete entre slots).
- `broll_apply` — manifesto, `review.html` (âncora destacada + alternativas)
  e `.kdenlive` cumulativo em V2/V3; aceita `candidate_id` puro,
  `anchor_phrase` com `anchor_lead_sec` (`0,5 s` default, `0,8 s`
  configurável, teto `1,0 s`, ajuste de lead >1 s com aviso
  `broll_anchor_lead_exceeded:<asset_id>` se colidir) e grava em cada
  `AssetEntry.meta` `motion`, `fit_mode`, `candidate_id`, `anchor_word`,
  `anchor_word_sec` e `anchor_lead_sec`; garante zero sobreposição entre
  janelas aprovadas em V2.
- `broll_apply_review` — reaplica `review_overrides.json` em 1 passo
  (`full_cover` sem teto de slots e `sparse`/`dense` fora de
  `v1_camera_fx`; layout `_dados/` em jobs v2);
  placements aceitam `transition` (`auto`/`fade`/`cut`, sem flash preto
  na emenda) e o review recalcula áudio/legendas (`refresh_downstream`)
  (recompila, atualiza `CREDITS.md` e o `dashboard.html`).
- `broll_render` — render opt-in via `melt`.
- `broll_cleanup_unused` — remove downloads não referenciados de `broll_pool/`.

## Movimentos

- `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `diagonal_kb`, `slide_in_right`, `slide_in_bottom` e `static`.
- Imagens: keyframes `qtblend` (`frame_offset`, `x`, `y`, `width`, `height`,
  `opacity`, `rotation`) com `zoom_factor` entre `1.00` e `1.18`.
- Vídeos: `source_in_sec` clampado e fades configuráveis.
- Pacing variável de slots (`variable_pacing`, 2.5–5.5 s ao redor da
  `anchor_word`); sincronia B-roll↔palavra com lead padrão de `0,5 s`
  (`0,0 <= anchor_word_sec - start_sec <= 1,0`); `slide_in_*` sem fade
  duplo (só a rampa `qtblend`).

## Correções v1.20.0

- `broll_suggest_slots`: 2ª passagem garante 1 vídeo + 1 imagem por janela
  elegível de `density_sec` (gap mínimo 0,8 s), mesmo quando a 1ª metade
  está ocupada (V3/`v1_camera_fx`/gravação de tela). Janela inteira em
  gravação de tela continua pulada (`broll_windows_screen_skipped`).
- Queries: `"developer typing laptop code"` substitui `"software tool"`,
  `"computer monitor interface workspace"` substitui a query de modelagem
  3D e o fallback fixo virou pool rotativo por janela.
- `broll_search`: filtro negativo por domínio (`_NEGATIVE_MISMATCH_TERMS`)
  descarta mismatch como `axe woodworking tool` para query de código
  (`broll_negative_mismatch_filtered`).
- `broll_apply`: auto-âncora em placement manual (`anchor_lead_sec <= 1,0`
  com fala; `0,0` sem fala), reposicionamento fora de `screen_recording`,
  deduplicação com aviso `broll_duplicate_source_detected` (falha com
  `reject_duplicates=True`) e `manifest.meta["applied_video_paths"]` com
  caminhos absolutos dos vídeos preparados.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````
