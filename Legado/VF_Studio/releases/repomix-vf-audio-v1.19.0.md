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
- Only files matching these patterns are included: vf-audio/src/**/*.py, vf-audio/tests/**/*.py, vf-audio/pyproject.toml, vf-audio/README.md, vf-audio/AGENTS.md, vf-audio/*.bat
- Files matching these patterns are excluded: releases/**, TesteRapido/**, .venv/**, **/__pycache__/**
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded

# User Provided Header
# vf-studio — repomix vf-audio v1.19.0 (pacote completo: src + tests + docs)

# Directory Structure
````
vf-audio/
  src/
    vf_audio/
      __init__.py
      cli.py
      cues.py
      dialogue.py
      ducking.py
      mcp_server.py
      models.py
      pipeline.py
      providers.py
      setup_local.py
  tests/
    conftest.py
    test_audio_phase1_providers.py
    test_audio_phase2_ducking_and_cues.py
    test_audio_phase3_kdenlive_e2e.py
    test_audio_phase4_mcp_cli_setup.py
  AGENTS.md
  instalar_vf_audio.bat
  preparar_pasta_vf_audio.bat
  pyproject.toml
  README.md
````

# Files

## File: vf-audio/src/vf_audio/__init__.py
````python
"""Free music/SFX search, dialogue gain and ducking for VF Studio."""

__version__ = "1.19.0"
````

## File: vf-audio/src/vf_audio/cli.py
````python
"""Command line interface for vf-audio."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from vf_core.env import configure_clean_cli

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
        choices=("auto", "approved_only", "online_only"),
        default="auto",
    )
    search_parser.add_argument("--approved-dir", default="")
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
    search_parser.add_argument(
        "--no-cache", action="store_true"
    )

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
        choices=("auto", "approved_only", "online_only"),
        default="auto",
    )
    batch_parser.add_argument("--approved-dir", default="")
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
    apply_parser.add_argument("--music-tracks", default="")
    apply_parser.add_argument(
        "--crossfade", type=float, default=2.0, dest="crossfade_sec"
    )
    apply_parser.add_argument(
        "--voice-polish", default=None, dest="voice_polish"
    )
    apply_parser.add_argument(
        "--ducking-mode", default=None, dest="ducking_mode"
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
        providers = [
            item.strip()
            for item in args.providers.split(",")
            if item.strip()
        ]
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
            parsed_queries = (
                json.loads(raw_queries) if raw_queries else []
            )
            if (
                isinstance(parsed_queries, dict)
                and isinstance(parsed_queries.get("queries"), list)
            ):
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
        providers = [
            item.strip()
            for item in args.providers.split(",")
            if item.strip()
        ]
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
            )
        )
    if args.command == "apply":
        try:
            music = _read_items(args.music)
            music_tracks = (
                _read_items(args.music_tracks)
                if args.music_tracks
                else None
            )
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
        return _print(
            audio_cleanup_unused_impl(output_dir=args.output_dir)
        )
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
````

## File: vf-audio/src/vf_audio/cues.py
````python
"""Deterministic music-bed and SFX cue suggestion from timeline signals."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vf_core.contracts import EditedSentence, EditedTranscript, StageManifest
from vf_core.envelope import BaseTimeline
from vf_core.timeline_occupancy import TimelineOccupancy, subtract_windows

from .models import AudioCueSuggestion, SfxCategory

_NUMBER_RE = re.compile(r"\d")
_EDITORIAL_TERMS = {
    "mas",
    "porem",
    "porém",
    "contudo",
    "entretanto",
    "however",
    "but",
    "atencao",
    "atenção",
    "importante",
    "segredo",
    "erro",
    "verdade",
    "cuidado",
    "incrivel",
    "incrível",
    "surpreendente",
}


BASIC_SFX_CATEGORIES: tuple[SfxCategory, ...] = (
    "whoosh",
    "click",
    "pop",
    "hit",
)

SFX_TAXONOMY: dict[SfxCategory, dict[str, Any]] = {
    "whoosh": {
        "gain_db": -18.0,
        "queries": ["whoosh", "swoosh", "swish"],
    },
    "riser": {
        "gain_db": -18.0,
        "queries": ["riser", "swell", "sweep"],
    },
    "hit": {
        "gain_db": -14.0,
        "queries": ["impact", "boom", "hit"],
    },
    "click": {
        "gain_db": -20.0,
        "queries": ["click", "mouse click", "button"],
    },
    "pop": {
        "gain_db": -18.0,
        "queries": ["pop", "bubble", "blip"],
    },
    "typewriter": {
        "gain_db": -20.0,
        "queries": ["keyboard", "typing", "typewriter"],
    },
    "shutter": {
        "gain_db": -18.0,
        "queries": ["shutter", "camera click"],
    },
    "sub_drop": {
        "gain_db": -16.0,
        "queries": ["bass drop", "sub drop", "boom"],
    },
    "ding": {
        "gain_db": -18.0,
        "queries": ["bell", "chime", "ding"],
    },
    "glitch": {
        "gain_db": -18.0,
        "queries": ["glitch", "static"],
    },
    "ambience": {
        "gain_db": -28.0,
        "queries": ["room tone", "ambience"],
    },
}

def _motion_visual_anchors(
    motion_manifest: StageManifest | None,
    *,
    basic_only: bool = True,
) -> list[tuple[float, float, SfxCategory, str, list[str]]]:
    """SFX anchors on real screen changes from the motion manifest."""
    if motion_manifest is None:
        return []
    anchors: list[tuple[float, float, SfxCategory, str, list[str]]] = []
    last_end: float | None = None
    for asset in motion_manifest.assets:
        if not asset.approved:
            continue
        meta = asset.meta or {}
        start = float(asset.start_sec)
        template = str(meta.get("template") or "")
        if "corners" in meta:
            category: SfxCategory = "whoosh" if basic_only else "shutter"
            reason = "motion_perspective"
        elif template == "kpi_counter":
            category = "hit"
            reason = "motion_kpi"
        elif meta.get("text_behind"):
            category = "pop"
            reason = "motion_graphic"
        else:
            category = "click"
            reason = "motion_graphic"
        anchors.append((start, 4.0, category, reason, ["motion"]))
        end_sec = float(asset.end_sec)
        last_end = end_sec if last_end is None else max(last_end, end_sec)
    fx_items = (motion_manifest.meta or {}).get("v1_camera_fx")
    if isinstance(fx_items, list):
        for item in fx_items:
            if not isinstance(item, dict):
                continue
            effect = str(item.get("effect") or "")
            if "punch" in effect or "snap" in effect:
                anchors.append(
                    (
                        float(item.get("start_sec") or 0.0),
                        4.0,
                        "whoosh",
                        "motion_camera_fx",
                        ["camera_fx"],
                    )
                )
    if last_end is not None:
        anchors.append(
            (
                last_end,
                3.0,
                "hit" if basic_only else "sub_drop",
                "motion_block_end",
                ["motion"],
            )
        )
    return anchors


def _sentence_text(sentence: EditedSentence) -> str:
    return sentence.text.strip() or " ".join(
        word.word for word in sentence.words
    )


def _captions_plan_anchors(
    captions_plan_path: Path | None,
) -> list[tuple[float, float, str, str, list[str]]]:
    if captions_plan_path is None:
        return []
    try:
        payload = json.loads(
            Path(captions_plan_path).read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return []
    if not isinstance(payload, dict):
        return []
    anchors: list[tuple[float, float, SfxCategory, str, list[str]]] = []
    moments = payload.get("selected_moments")
    if isinstance(moments, list):
        for moment in moments:
            if not isinstance(moment, dict) or not moment.get("is_hook"):
                continue
            try:
                start = float(moment.get("start_sec", -1.0))
            except (TypeError, ValueError):
                continue
            if start >= 0:
                anchors.append(
                    (
                        start,
                        5.0,
                        "whoosh",
                        "captions_hook",
                        ["hook", "captions"],
                    )
                )
    if not anchors:
        chunks = payload.get("chunks")
        if isinstance(chunks, list) and chunks:
            first = chunks[0]
            if isinstance(first, dict):
                try:
                    start = float(first.get("start_sec", -1.0))
                except (TypeError, ValueError):
                    start = -1.0
                if start >= 0:
                    anchors.append(
                        (
                            start,
                            3.0,
                            "whoosh",
                            "captions_start",
                            ["captions"],
                        )
                    )
    return anchors


def _v3_suppression_windows(
    motion_manifest: StageManifest | None,
) -> list[tuple[float, float]]:
    """Approved V3 (z 15..25) windows that suppress B-roll."""
    if motion_manifest is None:
        return []
    windows: list[tuple[float, float]] = []
    for asset in motion_manifest.assets:
        if not asset.approved:
            continue
        if not (15 <= int(asset.z_hint) <= 25):
            continue
        if (asset.meta or {}).get("allow_broll_overlap") is True:
            continue
        windows.append((float(asset.start_sec), float(asset.end_sec)))
    return sorted(windows)


def _free_segment_start(
    start: float,
    end: float,
    windows: Sequence[tuple[float, float]],
) -> float | None:
    """Start of the largest free segment >= 2.0 s, or None."""
    segments: list[tuple[float, float]] = [(start, end)]
    for win_start, win_end in windows:
        remaining: list[tuple[float, float]] = []
        for seg_start, seg_end in segments:
            if win_end <= seg_start or win_start >= seg_end:
                remaining.append((seg_start, seg_end))
                continue
            if win_start > seg_start:
                remaining.append((seg_start, min(win_start, seg_end)))
            if win_end < seg_end:
                remaining.append((max(win_end, seg_start), seg_end))
        segments = remaining
        if not segments:
            break
    kept = [seg for seg in segments if seg[1] - seg[0] >= 2.0]
    if not kept:
        return None
    return max(kept, key=lambda seg: seg[1] - seg[0])[0]


def suggest_audio_cues(
    transcript: EditedTranscript,
    *,
    base_timeline: BaseTimeline | None = None,
    broll_manifest: StageManifest | None = None,
    motion_manifest: StageManifest | None = None,
    captions_plan_path: Path | None = None,
    max_sfx: int = 10,
    min_sfx_gap_sec: float = 6.0,
    basic_only: bool = True,
    occupancy: TimelineOccupancy | None = None,
    hide_v1: bool = False,
) -> list[AudioCueSuggestion]:
    """Suggest one music bed plus spaced SFX cues from timeline signals.

    With ``basic_only=True`` (default) SFX use only whoosh/click/pop/
    hit. When B-roll/motion manifests contain approved events, cues
    land exclusively on real visual-change anchors (never invented
    midpoints) and events before 0.5 s are ignored unless a V2/V3
    overlay actually starts there.
    """
    if min_sfx_gap_sec < 0:
        raise ValueError("invalid_min_gap")
    duration = float(transcript.edited_duration_sec)
    if duration <= 0:
        return []
    music = AudioCueSuggestion(
        start_sec=0.0,
        end_sec=duration,
        kind="music",
        suggested_queries=[
            "ambient instrumental",
            "electronic instrumental",
            "piano instrumental",
        ],
        reason="background_bed",
        score=10.0,
        signals=["background_music"],
        category="ambience",
        gain_db=-18.0,
    )
    effective_max_sfx = max_sfx
    last_broll_end: float | None = None
    if hide_v1:
        proportional = max(4, min(16, int(duration // 45)))
        effective_max_sfx = (
            min(max_sfx, proportional) if max_sfx > 0 else proportional
        )
        if broll_manifest is not None:
            ends = [
                float(asset.end_sec)
                for asset in broll_manifest.assets
                if asset.approved
            ]
            last_broll_end = max(ends) if ends else None
    if max_sfx <= 0 and not hide_v1:
        return [music]
    if hide_v1 and effective_max_sfx <= 0:
        return [music]

    anchors: list[tuple[float, float, SfxCategory, str, list[str]]] = []
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    if sentences:
        anchors.append(
            (
                sentences[0].edited_start_sec,
                5.0,
                "whoosh",
                "hook_start",
                ["hook"],
            )
        )
    for sentence in sentences:
        text = _sentence_text(sentence)
        start = float(sentence.edited_start_sec)
        if _NUMBER_RE.search(text):
            anchors.append(
                (
                    start,
                    3.0,
                    "hit",
                    "metric_moment",
                    ["metric"],
                )
            )
        tokens = {
            token.casefold().strip(".,;:!?()[]{}\"'")
            for token in text.split()
        }
        if tokens.intersection(_EDITORIAL_TERMS) or "?" in text or "!" in text:
            anchors.append(
                (
                    start,
                    3.0,
                    "pop" if basic_only else "ding",
                    "editorial_turn",
                    ["editorial_turn"],
                )
            )
    if occupancy is not None:
        v3_windows = occupancy.intervals(tracks=("V3",))
        if motion_manifest is not None:
            allowed_windows = [
                (float(asset.start_sec), float(asset.end_sec))
                for asset in motion_manifest.assets
                if asset.approved
                and 15 <= int(asset.z_hint) <= 25
                and (asset.meta or {}).get("allow_broll_overlap") is True
            ]
            if allowed_windows:
                v3_windows = subtract_windows(v3_windows, allowed_windows)
    else:
        v3_windows = _v3_suppression_windows(motion_manifest)
    if broll_manifest is not None:
        for asset in broll_manifest.assets:
            if not asset.approved:
                continue
            anchor_start = _free_segment_start(
                float(asset.start_sec), float(asset.end_sec), v3_windows
            )
            if anchor_start is None:
                continue
            anchors.append(
                (
                    float(anchor_start),
                    4.0,
                    "whoosh",
                    "broll_transition",
                    ["broll"],
                )
            )
    anchors.extend(_motion_visual_anchors(motion_manifest, basic_only=basic_only))
    anchors.extend(_captions_plan_anchors(captions_plan_path))
    if base_timeline is not None:
        video_track = next(
            (
                track
                for track in base_timeline.tracks
                if track.kind == "video"
            ),
            None,
        )
        if video_track is not None:
            fps_num = base_timeline.profile.fps_num
            fps_den = base_timeline.profile.fps_den
            for clip in sorted(
                video_track.clips,
                key=lambda item: item.timeline_in_frame,
            ):
                moment = clip.timeline_in_frame * fps_den / fps_num
                if moment > 0:
                    anchors.append(
                        (
                            float(moment),
                            2.0,
                            "whoosh",
                            "cut_transition",
                            ["cut"],
                        )
                    )

    # Uniform distribution: one cue per equal bucket across the whole
    # timeline, so late buckets are never starved by dense early anchors.
    # With visual manifests present, buckets without a real anchor
    # stay empty: SFX only where the screen actually changes.
    visual_starts: set[float] = set()
    has_visual_events = False
    for manifest in (broll_manifest, motion_manifest):
        if manifest is None:
            continue
        for asset in manifest.assets:
            if asset.approved:
                has_visual_events = True
                visual_starts.add(round(float(asset.start_sec), 6))
    _visual_reasons = {
        "broll_transition",
        "motion_kpi",
        "motion_graphic",
        "motion_perspective",
        "motion_camera_fx",
        "motion_block_end",
        "cut_transition",
    }
    valid_anchors = [
        anchor
        for anchor in anchors
        if 0 <= anchor[0] < duration
        and (
            anchor[0] >= 0.5
            or round(float(anchor[0]), 6) in visual_starts
        )
        and (not has_visual_events or anchor[3] in _visual_reasons)
    ]
    accepted: list[tuple[float, float, SfxCategory, str, list[str]]] = []
    fallback_categories: tuple[SfxCategory, ...] = (
        BASIC_SFX_CATEGORIES
        if basic_only
        else ("whoosh", "click", "ding", "hit")
    )
    for bucket in range(effective_max_sfx):
        bucket_start = duration * bucket / effective_max_sfx
        bucket_end = duration * (bucket + 1) / effective_max_sfx
        in_bucket = [
            anchor
            for anchor in valid_anchors
            if bucket_start <= anchor[0] < bucket_end
            or (bucket == effective_max_sfx - 1 and anchor[0] == bucket_end)
        ]
        def _bucket_rank(item: tuple) -> int:
            reason = str(item[3])
            if reason.startswith("motion_"):
                return 0
            if reason == "broll_transition":
                return 1
            return 2

        in_bucket.sort(
            key=lambda item: (-item[1], _bucket_rank(item), item[0])
        )
        chosen: tuple[float, float, SfxCategory, str, list[str]] | None = None
        for anchor in in_bucket:
            if accepted and (
                anchor[0] - accepted[-1][0] < min_sfx_gap_sec
            ):
                continue
            chosen = anchor
            break
        if chosen is None and has_visual_events:
            continue
        if chosen is None:
            midpoint = (bucket_start + bucket_end) / 2.0
            if accepted:
                midpoint = max(
                    midpoint,
                    accepted[-1][0] + min_sfx_gap_sec,
                )
            if midpoint >= bucket_end or midpoint >= duration:
                continue
            chosen = (
                midpoint,
                1.0,
                fallback_categories[
                    bucket % len(fallback_categories)
                ],
                "uniform_distribution",
                ["uniform"],
            )
        accepted.append(chosen)

    sfx_cues = [
        AudioCueSuggestion(
            start_sec=start,
            end_sec=min(duration, start + 1.5),
            kind="sfx",
            suggested_queries=list(
                SFX_TAXONOMY[category]["queries"]
            ),
            reason=reason,
            score=score,
            signals=signals,
            category=category,
            gain_db=float(SFX_TAXONOMY[category]["gain_db"]),
        )
        for start, score, category, reason, signals in sorted(
            accepted,
            key=lambda item: item[0],
        )
    ]
    if hide_v1 and last_broll_end is not None:
        sfx_cues = [
            cue for cue in sfx_cues if cue.start_sec <= last_broll_end
        ]
    return [music, *sfx_cues]
````

## File: vf-audio/src/vf_audio/dialogue.py
````python
"""Dialogue loudness measurement for mode 2b without rendering video."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import tempfile
import time
import wave
from pathlib import Path
from typing import Any
from uuid import uuid4

from vf_core.audio import measure_loudness, normalize_loudness_2pass
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import (
    CoreMediaError,
    build_filter_complex_args,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import KdenliveClipItem
from vf_core.progress import TaskProgress, compute_task_timeout
from vf_core.video_cache import (
    audio_cache_path,
    compute_video_fingerprint,
    is_shared_cache_disabled,
)
from vf_core.workspace import write_text_atomic


def _skipped_result() -> dict[str, Any]:
    return {
        "measured_lufs": None,
        "true_peak_dbtp": None,
        "dialogue_gain_db": 0.0,
        "skipped": True,
    }


def _extract_segment(
    ffmpeg: str,
    source: Path,
    dest: Path,
    *,
    start_sec: float,
    duration_sec: float,
    channels: int = 1,
    timeout: float = 120.0,
) -> None:
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{max(0.0, start_sec):.6f}",
            "-t",
            f"{max(0.0, duration_sec):.6f}",
            "-i",
            str(source),
            "-vn",
            "-ac",
            str(channels),
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=float(timeout),
        stage="vf_audio_dialogue_extract",
    )


def _concat_segments(
    ffmpeg: str,
    parts: list[Path],
    dest: Path,
    work_dir: Path,
    *,
    timeout: float = 120.0,
) -> Path:
    if len(parts) == 1:
        return parts[0]
    list_path = work_dir / "concat.txt"
    lines = [
        "file '" + part.name.replace("'", "'\\''") + "'"
        for part in parts
    ]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=float(timeout),
        stage="vf_audio_dialogue_concat",
    )
    return dest


def _extract_batch(
    ffmpeg: str,
    source: Path,
    batch: list[KdenliveClipItem],
    dest: Path,
    *,
    fps_num: int,
    fps_den: int,
    work_dir: Path,
    timeout: float = 600.0,
) -> Path:
    """Extract up to 16 A1 clips (with internal silences) in one spawn."""
    inputs: list[str] = [ffmpeg, "-y", "-i", str(source)]
    segments: list[tuple[int, float | None, float]] = []
    cursor_frame = batch[0].timeline_in_frame
    gap_input = 1
    for gap_position, clip in enumerate(batch):
        gap_frames = clip.timeline_in_frame - cursor_frame
        if gap_frames > 0:
            gap_sec = gap_frames * fps_den / fps_num
            silence_path = work_dir / f"batchgap{gap_position}.wav"
            _write_silence(silence_path, duration_sec=gap_sec)
            inputs += ["-i", str(silence_path)]
            segments.append((gap_input, None, gap_sec))
            gap_input += 1
        start_sec = clip.source_in_frame * fps_den / fps_num
        end_sec = start_sec + clip.duration_frames * fps_den / fps_num
        segments.append((0, start_sec, end_sec))
        cursor_frame = clip.timeline_in_frame + clip.duration_frames
    graph_parts: list[str] = []
    for index, (input_index, start_sec, end_sec) in enumerate(segments):
        if start_sec is None:
            graph_parts.append(
                f"[{input_index}:a]asetpts=PTS-STARTPTS[a{index}]"
            )
        else:
            graph_parts.append(
                f"[0:a]atrim=start={start_sec:.6f}:end={end_sec:.6f},"
                f"asetpts=PTS-STARTPTS[a{index}]"
            )
    graph_parts.append(
        "".join(f"[a{index}]" for index in range(len(segments)))
        + f"concat=n={len(segments)}:v=0:a=1[out]"
    )
    command = [
        *inputs,
        *build_filter_complex_args(
            ";".join(graph_parts),
            work_dir,
            f"filter_{dest.stem}.txt",
        ),
        "-map",
        "[out]",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-c:a",
        "pcm_s16le",
        str(dest),
    ]
    run_ffmpeg_safe(
        command,
        timeout=float(timeout),
        stage="vf_audio_dialogue_batch_extract",
    )
    return dest


def _extract_segments_batch(
    ffmpeg: str,
    source: Path,
    segments: list[tuple[float, float]],
    dest: Path,
    work_dir: Path,
) -> Path:
    """Extract up to 16 (start, duration) slices in one ffmpeg spawn."""
    graph_parts: list[str] = []
    for index, (start_sec, duration_sec) in enumerate(segments):
        graph_parts.append(
            f"[0:a]atrim=start={max(0.0, start_sec):.6f}:"
            f"end={max(0.0, start_sec) + max(0.0, duration_sec):.6f},"
            f"asetpts=PTS-STARTPTS[a{index}]"
        )
    graph_parts.append(
        "".join(f"[a{i}]" for i in range(len(segments)))
        + f"concat=n={len(segments)}:v=0:a=1[out]"
    )
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            *build_filter_complex_args(
                ";".join(graph_parts),
                work_dir,
                f"filter_{dest.stem}.txt",
            ),
            "-map",
            "[out]",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=600.0,
        stage="vf_audio_dialogue_batch_extract",
    )
    return dest

def measure_dialogue_gain_db(
    base_timeline: BaseTimeline,
    *,
    target_lufs: float = -16.0,
    true_peak_cap_dbtp: float = -1.5,
    max_sample_sec: float = 90.0,
) -> dict[str, Any]:
    """Measure A1 dialogue loudness and return a safe clamped gain."""
    audio_track = next(
        (track for track in base_timeline.tracks if track.kind == "audio"),
        None,
    )
    if audio_track is None or not audio_track.clips:
        return _skipped_result()
    if max_sample_sec <= 0:
        return _skipped_result()
    source = Path(base_timeline.source_video).expanduser()
    if not source.is_absolute():
        source = (Path.cwd() / source).resolve()
    if not source.is_file():
        return _skipped_result()
    try:
        probe = probe_media(source)
    except CoreMediaError:
        return _skipped_result()
    if not probe.has_audio:
        return _skipped_result()

    profile = base_timeline.profile
    segments: list[tuple[float, float]] = []
    remaining = float(max_sample_sec)
    for clip in audio_track.clips:
        if remaining <= 0:
            break
        take_frames = min(
            clip.duration_frames,
            max(
                1,
                int(round(remaining * profile.fps_num / profile.fps_den)),
            ),
        )
        take_sec = take_frames * profile.fps_den / profile.fps_num
        start_sec = (
            clip.source_in_frame * profile.fps_den / profile.fps_num
        )
        segments.append((start_sec, take_sec))
        remaining -= take_sec
    if not segments:
        return _skipped_result()

    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(
            prefix="vf_audio_dialogue_"
        ) as raw_dir:
            work_dir = Path(raw_dir)
            parts: list[Path] = []
            for group_start in range(0, len(segments), 16):
                group = segments[group_start : group_start + 16]
                part = work_dir / f"group{group_start // 16}.wav"
                _extract_segments_batch(
                    ffmpeg, source, group, part, work_dir
                )
                parts.append(part)
            combined = _concat_segments(
                ffmpeg,
                parts,
                work_dir / "combined.wav",
                work_dir,
            )
            measured_lufs, true_peak_dbtp = measure_loudness(combined)
    except (CoreMediaError, OSError):
        return _skipped_result()

    if not (math.isfinite(measured_lufs) and math.isfinite(true_peak_dbtp)):
        return _skipped_result()
    raw_gain = target_lufs - measured_lufs
    peak_headroom = true_peak_cap_dbtp - true_peak_dbtp
    applied_gain_db = round(
        max(-12.0, min(18.0, raw_gain, peak_headroom)),
        2,
    )
    return {
        "measured_lufs": round(measured_lufs, 2),
        "true_peak_dbtp": round(true_peak_dbtp, 2),
        "dialogue_gain_db": applied_gain_db,
        "skipped": False,
        "target_lufs": target_lufs,
        "sampled_sec": round(
            sum(duration for _start, duration in segments),
            3,
        ),
    }


def _write_silence(dest: Path, *, duration_sec: float) -> None:
    total_samples = max(0, int(round(duration_sec * 48000)))
    chunk_seconds = 1.0
    chunk = b"\x00\x00" * int(48000 * chunk_seconds * 2)
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(48000)
        remaining = total_samples
        while remaining > 0:
            take = min(remaining, 48000)
            frames_to_write = chunk if take == 48000 else b"\x00\x00" * take * 2
            handle.writeframes(frames_to_write)
            remaining -= take


def build_normalized_dialogue_wav(
    base_timeline: BaseTimeline,
    dest_wav_path: Path,
    *,
    target_lufs: float = -16.0,
    true_peak_dbtp: float = -1.5,
    timeout_sec: float | None = None,
    voice_polish: str = "clean",
) -> dict[str, Any]:
    """Stitch the full A1 audio in frame sync and normalize it.

    Every A1 clip is extracted (audio only, stereo 48 kHz) at its exact
    source position, gaps become exact silence, the parts are
    concatenated and normalized with the two-pass loudnorm to
    ``target_lufs`` / ``true_peak_dbtp`` written atomically to dest.
    """
    audio_track = next(
        (track for track in base_timeline.tracks if track.kind == "audio"),
        None,
    )
    if audio_track is None or not audio_track.clips:
        raise ValueError("dialogue_track_missing")
    source = Path(base_timeline.source_video).expanduser()
    if not source.is_absolute():
        source = (Path.cwd() / source).resolve()
    if not source.is_file():
        raise FileNotFoundError("audio_asset_missing")
    try:
        source_probe = probe_media(source)
    except CoreMediaError as exc:
        raise ValueError("invalid_dialogue_audio") from exc
    if not source_probe.has_audio:
        raise ValueError("dialogue_audio_missing")

    profile = base_timeline.profile
    clips = sorted(
        audio_track.clips,
        key=lambda clip: clip.timeline_in_frame,
    )
    expected_frames = max(
        clip.timeline_in_frame + clip.duration_frames for clip in clips
    )
    expected_duration = (
        expected_frames * profile.fps_den / profile.fps_num
    )
    dest = Path(dest_wav_path).expanduser()
    if dest.suffix.lower() != ".wav":
        dest = dest.with_suffix(".wav")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _cache_path: Path | None = None
    if not is_shared_cache_disabled():
        try:
            _fingerprint = compute_video_fingerprint(source)
            _timeline_key = hashlib.sha256(
                json.dumps(
                    [
                        [
                            [
                                clip.timeline_in_frame,
                                clip.source_in_frame,
                                clip.duration_frames,
                            ]
                            for clip in clips
                        ],
                        voice_polish,
                        float(target_lufs),
                        float(true_peak_dbtp),
                        _fingerprint,
                    ],
                    ensure_ascii=False,
                ).encode("utf-8")
            ).hexdigest()
            _cache_path = audio_cache_path(
                source, f"dialogue_{_timeline_key[:24]}"
            )
        except Exception:  # noqa: BLE001 - cache is best-effort
            _cache_path = None
    if _cache_path is not None and _cache_path.is_file():
        try:
            _cached_probe = probe_media(_cache_path)
        except CoreMediaError:
            _cached_probe = None
        if (
            _cached_probe is not None
            and _cached_probe.has_audio
            and abs(_cached_probe.duration_sec - expected_duration) <= 0.15
        ):
            shutil.copy2(_cache_path, dest)
            _sidecar = _cache_path.with_suffix(".json")
            _measured: float | None = None
            _measured_tp: float | None = None
            if _sidecar.is_file():
                try:
                    _meta = json.loads(
                        _sidecar.read_text(encoding="utf-8-sig")
                    )
                    _measured = _meta.get("measured_lufs")
                    _measured_tp = _meta.get("true_peak_dbtp")
                except (OSError, ValueError, json.JSONDecodeError):
                    _measured = None
            if _measured is None:
                try:
                    _measured, _measured_tp = measure_loudness(dest)
                except CoreMediaError:
                    _measured, _measured_tp = None, None
            _final_probe = probe_media(dest)
            return {
                "path": str(dest.resolve()),
                "duration_sec": _final_probe.duration_sec,
                "expected_duration_sec": round(expected_duration, 3),
                "sample_rate": _final_probe.sample_rate,
                "channels": _final_probe.channels,
                "measured_lufs": _measured,
                "true_peak_dbtp": _measured_tp,
                "target_lufs": target_lufs,
                "voice_polish": voice_polish,
            }
    total_timeout = (
        float(timeout_sec)
        if timeout_sec is not None
        else compute_task_timeout(
            expected_duration,
            base_sec=120.0,
            per_unit_sec=2.0,
            max_sec=1800.0,
        )
    )
    deadline = time.monotonic() + total_timeout
    progress = TaskProgress(
        dest.parent,
        "dialogue_normalize",
        len(clips),
    )
    progress.update(0, "dialogue_normalize_start")

    def _remaining() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("dialogue_normalize_timeout")
        return remaining

    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.wav"
    )
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(
            prefix="vf_audio_dialogue_norm_"
        ) as raw_dir:
            work_dir = Path(raw_dir)
            parts: list[Path] = []
            cursor_frame = 0
            batch_start = 0
            while batch_start < len(clips):
                _remaining()
                progress.update(
                    batch_start,
                    f"extracting clips {batch_start + 1}-"
                    f"{min(len(clips), batch_start + 16)} of {len(clips)}",
                )
                batch = clips[batch_start : batch_start + 16]
                gap_frames = batch[0].timeline_in_frame - cursor_frame
                if gap_frames > 0:
                    silence = work_dir / f"silence{batch_start}.wav"
                    _write_silence(
                        silence,
                        duration_sec=(
                            gap_frames
                            * profile.fps_den
                            / profile.fps_num
                        ),
                    )
                    parts.append(silence)
                if len(batch) == 1:
                    clip = batch[0]
                    part = work_dir / f"part{batch_start}.wav"
                    _extract_segment(
                        ffmpeg,
                        source,
                        part,
                        start_sec=(
                            clip.source_in_frame
                            * profile.fps_den
                            / profile.fps_num
                        ),
                        duration_sec=(
                            clip.duration_frames
                            * profile.fps_den
                            / profile.fps_num
                        ),
                        channels=2,
                        timeout=_remaining(),
                    )
                else:
                    part = _extract_batch(
                        ffmpeg,
                        source,
                        batch,
                        work_dir / f"batch{batch_start}.wav",
                        fps_num=profile.fps_num,
                        fps_den=profile.fps_den,
                        work_dir=work_dir,
                        timeout=_remaining(),
                    )
                parts.append(part)
                cursor_frame = (
                    batch[-1].timeline_in_frame
                    + batch[-1].duration_frames
                )
                batch_start += len(batch)
            _remaining()
            progress.update(len(clips), "normalizing dialogue")
            stitched = _concat_segments(
                ffmpeg,
                parts,
                work_dir / "stitched.wav",
                work_dir,
                timeout=_remaining(),
            )
            _remaining()
            polish_graphs = {
                "clean": (
                    "highpass=f=80,"
                    "acompressor=threshold=-20dB:ratio=2.0:"
                    "attack=12:release=120:makeup=1"
                ),
                "broadcast": (
                    "highpass=f=85,afftdn=nf=-25,"
                    "acompressor=threshold=-18dB:ratio=2.5:"
                    "attack=10:release=110:makeup=2,"
                    "alimiter=limit=-1.5dB"
                ),
            }
            polish_graph = ""
            if voice_polish != "off":
                if voice_polish not in polish_graphs:
                    raise ValueError("invalid_voice_polish")
                polish_graph = polish_graphs[voice_polish]
            # Fused polish+loudnorm via the shared core implementation:
            # the polish graph runs inside both loudnorm passes as
            # pre_filter (no intermediate polished.wav round-trip and
            # no manual loudnorm stderr JSON parsing here).
            normalize_loudness_2pass(
                stitched,
                temporary,
                target_lufs=float(target_lufs),
                true_peak_dbtp=float(true_peak_dbtp),
                sample_rate=48000,
                pre_filter=polish_graph,
            )
        probe = probe_media(temporary)
        if not probe.has_audio or probe.duration_sec <= 0:
            raise ValueError("invalid_dialogue_audio")
        if abs(probe.duration_sec - expected_duration) > 0.25:
            raise ValueError("dialogue_wav_duration_mismatch")
        temporary.replace(dest)
        if _cache_path is not None:
            _cache_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, _cache_path)
            _measured_final, _tp_final = measure_loudness(dest)
            write_text_atomic(
                _cache_path.with_suffix(".json"),
                json.dumps(
                    {
                        "measured_lufs": round(float(_measured_final), 2),
                        "true_peak_dbtp": round(float(_tp_final), 2),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
            )
        progress.done("dialogue_normalize_done")
    except CoreMediaError as exc:
        raise ValueError("invalid_dialogue_audio") from exc
    finally:
        temporary.unlink(missing_ok=True)
    final_probe = probe_media(dest)
    try:
        measured_lufs, measured_tp = measure_loudness(dest)
    except CoreMediaError:
        measured_lufs, measured_tp = None, None
    return {
        "path": str(dest.resolve()),
        "duration_sec": final_probe.duration_sec,
        "expected_duration_sec": round(expected_duration, 3),
        "sample_rate": final_probe.sample_rate,
        "channels": final_probe.channels,
        "measured_lufs": (
            round(measured_lufs, 2)
            if measured_lufs is not None and math.isfinite(measured_lufs)
            else None
        ),
        "true_peak_dbtp": (
            round(measured_tp, 2)
            if measured_tp is not None and math.isfinite(measured_tp)
            else None
        ),
        "target_lufs": target_lufs,
        "voice_polish": voice_polish,
    }
````

## File: vf-audio/src/vf_audio/ducking.py
````python
"""Speech intervals, smooth ducking keyframes and music loop segments."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from vf_core.audio import read_wav_mono_float32
from vf_core.contracts import AudioEnvelope, EditedTranscript


def build_speech_intervals(
    transcript: EditedTranscript,
    *,
    merge_pause_sec: float = 0.40,
    audio_envelope: AudioEnvelope | None = None,
) -> list[tuple[float, float]]:
    """Merge sentence bounds separated by pauses below the threshold.

    With a non-empty ``audio_envelope``, speech spans come from the
    edited RMS bins (real pauses at/below noise floor + 6 dB);
    the transcript is only the fallback when the envelope is absent.
    """
    if audio_envelope is not None and audio_envelope.rms_db_10ms:
        derived = _speech_intervals_from_envelope(
            audio_envelope,
            clip_start_sec=0.0,
            clip_end_sec=max(
                float(transcript.edited_duration_sec),
                len(audio_envelope.rms_db_10ms)
                * max(1, int(audio_envelope.hop_ms))
                / 1000.0,
            ),
        )
        if derived:
            return derived
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    intervals: list[tuple[float, float]] = []
    for sentence in sentences:
        start = float(sentence.edited_start_sec)
        end = float(sentence.edited_end_sec)
        if end <= start:
            continue
        if intervals and start - intervals[-1][1] < merge_pause_sec:
            previous_start, previous_end = intervals[-1]
            intervals[-1] = (previous_start, max(previous_end, end))
        else:
            intervals.append((start, end))
    return intervals


def _merge_relative_intervals(
    intervals: Sequence[tuple[float, float]],
    *,
    clip_duration_sec: float,
) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        clipped_start = max(0.0, start)
        clipped_end = min(clip_duration_sec, end)
        if clipped_end <= clipped_start:
            continue
        if merged and clipped_start <= merged[-1][1]:
            merged[-1] = (
                merged[-1][0],
                max(merged[-1][1], clipped_end),
            )
        else:
            merged.append((clipped_start, clipped_end))
    return merged


def analyze_sfx_envelope(wav_path: Path) -> tuple[float, float]:
    """Return (leading_silence_sec, peak_offset_after_trim_sec).

    RMS 10 ms bins over the mono signal; silence floor is the 10th
    percentile + 8 dB. Silent input (peak <= -70 dBFS) returns
    ``(0.0, 0.0)``. Peak offset is measured from the trim point
    ``max(0, leading - 0.015)``.
    """
    try:
        audio, sample_rate = read_wav_mono_float32(wav_path)
    except Exception:  # noqa: BLE001 - envelope is best-effort
        return 0.0, 0.0
    audio = np.asarray(audio, dtype=np.float64).reshape(-1)
    if audio.size == 0 or sample_rate <= 0:
        return 0.0, 0.0
    bin_len = max(1, int(round(sample_rate * 0.010)))
    usable = (audio.size // bin_len) * bin_len
    if usable <= 0:
        return 0.0, 0.0
    frames = audio[:usable].reshape(-1, bin_len)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -120.0)
    if float(db.max()) <= -70.0:
        return 0.0, 0.0
    floor_db = float(np.percentile(db, 10))
    threshold_db = floor_db + 8.0
    bin_sec = bin_len / float(sample_rate)
    active = [i for i, value in enumerate(db) if value > threshold_db]
    if not active:
        return 0.0, 0.0
    leading = active[0] * bin_sec
    peak_bin = int(np.argmax(db))
    trim_start = max(0.0, leading - 0.015)
    peak_offset = max(0.0, peak_bin * bin_sec - trim_start)
    return round(float(leading), 6), round(float(peak_offset), 6)

def _speech_intervals_from_envelope(
    envelope: AudioEnvelope,
    *,
    clip_start_sec: float,
    clip_end_sec: float,
) -> list[tuple[float, float]]:
    """Speech spans from edited RMS bins above the noise floor."""
    hop_sec = max(1, int(envelope.hop_ms)) / 1000.0
    # Real pauses: bins at/below noise floor + 6 dB for >= 0.55 s
    # split speech (shorter blips are merged back below).
    threshold = float(envelope.noise_floor_db) + 6.0
    raw: list[tuple[float, float]] = []
    start: float | None = None
    prev_end = 0.0
    for index, db in enumerate(envelope.rms_db_10ms):
        bin_start = index * hop_sec
        bin_end = bin_start + hop_sec
        if float(db) > threshold:
            if start is None:
                start = bin_start
            prev_end = bin_end
        elif start is not None:
            raw.append((start, prev_end))
            start = None
    if start is not None:
        raw.append((start, prev_end))
    merged: list[tuple[float, float]] = []
    for seg_start, seg_end in raw:
        seg_start = max(seg_start, clip_start_sec)
        seg_end = min(seg_end, clip_end_sec)
        if seg_end <= seg_start:
            continue
        # Pauses shorter than 0.90 s stay ducked (no pumping):
        # base gain only returns after a real >= 0.90 s pause.
        if merged and seg_start - merged[-1][1] < 0.90:
            merged[-1] = (merged[-1][0], max(merged[-1][1], seg_end))
        else:
            merged.append((seg_start, seg_end))
    if merged and 0.0 < clip_end_sec - merged[-1][1] < 0.50:
        # No rise into base gain in the last 0.50 s (fadeout zone).
        merged[-1] = (merged[-1][0], float(clip_end_sec))
    return merged


def build_ducking_keyframes(
    clip_timeline_start_sec: float,
    clip_duration_sec: float,
    speech_intervals: Sequence[tuple[float, float]],
    *,
    fps_num: int,
    fps_den: int,
    base_gain_db: float = -18.0,
    duck_gain_db: float = -30.0,
    ramp_down_sec: float = 0.18,
    ramp_up_sec: float = 0.45,
    ducking_mode: str = "standard",
    breath_points_sec: Sequence[float] = (),
    audio_envelope: AudioEnvelope | None = None,
) -> list[dict[str, object]]:
    """Build strictly increasing MLT volume keyframes for one clip."""
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("invalid_fps")
    if clip_duration_sec <= 0:
        return []
    duration_frames = max(
        1,
        int(round(clip_duration_sec * fps_num / fps_den)),
    )
    effective_intervals = speech_intervals
    if audio_envelope is not None and audio_envelope.rms_db_10ms:
        envelope_intervals = _speech_intervals_from_envelope(
            audio_envelope,
            clip_start_sec=clip_timeline_start_sec,
            clip_end_sec=clip_timeline_start_sec + clip_duration_sec,
        )
        if envelope_intervals:
            effective_intervals = envelope_intervals
    relative = [
        (start - clip_timeline_start_sec, end - clip_timeline_start_sec)
        for start, end in effective_intervals
    ]
    intervals = _merge_relative_intervals(
        relative,
        clip_duration_sec=clip_duration_sec,
    )
    # Unified anti-pumping (envelope and sentence paths alike):
    # pauses shorter than 0.90 s stay ducked, so the bed only
    # returns to base gain after a real >= 0.90 s pause (leaving a
    # >= 0.25 s plateau after the ramps).
    merged_unified: list[tuple[float, float]] = []
    for start, end in intervals:
        if merged_unified and start - merged_unified[-1][1] < 0.90:
            prev_start, prev_end = merged_unified[-1]
            merged_unified[-1] = (prev_start, max(prev_end, end))
        else:
            merged_unified.append((start, end))
    intervals = merged_unified
    if intervals and clip_duration_sec - intervals[-1][1] < 0.50:
        # Never rise inside the final 0.50 s (fadeout zone).
        intervals[-1] = (intervals[-1][0], clip_duration_sec)
    points: list[tuple[float, float]] = []

    envelope_lo = min(float(base_gain_db), float(duck_gain_db))
    envelope_hi = max(float(base_gain_db), float(duck_gain_db))

    def add(moment: float, db: float) -> None:
        clamped = max(0.0, min(clip_duration_sec, moment))
        bounded_db = max(envelope_lo, min(envelope_hi, float(db)))
        points.append((clamped, bounded_db))

    if not intervals:
        add(0.0, base_gain_db)
    else:
        initial_db = (
            duck_gain_db
            if intervals[0][0] <= ramp_down_sec
            else base_gain_db
        )
        add(0.0, initial_db)
        for index, (start, end) in enumerate(intervals):
            if not (index == 0 and start <= ramp_down_sec):
                add(start - ramp_down_sec, base_gain_db)
                add(start, duck_gain_db)
            add(end, duck_gain_db)
            up_end = end + ramp_up_sec
            if index + 1 < len(intervals):
                up_end = min(
                    up_end,
                    intervals[index + 1][0] - ramp_down_sec,
                )
            up_end = min(up_end, clip_duration_sec)
            if up_end > end:
                add(up_end, base_gain_db)

    if ducking_mode == "tight_adaptive":
        elevated = min(float(base_gain_db), float(duck_gain_db) + 4.5)
        boundaries = [
            edge for iv_start, iv_end in intervals
            for edge in (iv_start, iv_end)
        ]
        for breath in breath_points_sec:
            rel = float(breath) - clip_timeline_start_sec
            if not (0.0 <= rel < clip_duration_sec):
                continue
            if not any(
                iv_start <= rel < iv_end for iv_start, iv_end in intervals
            ):
                continue
            # No breath envelope near a pause transition: the
            # natural ramp already handles those edges smoothly.
            if any(abs(rel - edge) <= 1.5 for edge in boundaries):
                continue
            # Symmetric smooth envelope: ramp in 0.35 s, plateau
            # 0.40 s at the elevated level, ramp out 0.35 s.
            add(rel - 0.35, duck_gain_db)
            add(rel, elevated)
            add(rel + 0.40, elevated)
            add(rel + 0.75, duck_gain_db)

    keyframes: list[dict[str, object]] = []
    for moment, db in sorted(points, key=lambda item: item[0]):
        frame_offset = min(
            duration_frames - 1,
            max(0, int(round(moment * fps_num / fps_den))),
        )
        entry: dict[str, object] = {
            "frame_offset": frame_offset,
            "db": round(float(db), 2),
        }
        if keyframes and keyframes[-1]["frame_offset"] == frame_offset:
            keyframes[-1] = entry
        else:
            keyframes.append(entry)
    return keyframes


def build_looped_music_segments(
    start_sec: float,
    end_sec: float,
    track_duration_sec: float,
    *,
    loop: bool = True,
    loop_fade_sec: float = 0.40,
    fps_num: int | None = None,
    fps_den: int | None = None,
) -> list[tuple[float, float, float, float]]:
    """Split a music bed into consecutive non-overlapping segments.

    With an fps given, the usable loop length is floored to whole
    frames (``floor(duration * fps) / fps``) so segment durations
    rounded to frames never exceed the prepared asset.
    """
    if track_duration_sec <= 0.2:
        raise ValueError("audio_track_too_short")
    if end_sec <= start_sec:
        return []
    total = end_sec - start_sec
    fade = max(0.0, loop_fade_sec)
    effective_duration = track_duration_sec
    if fps_num and fps_den and fps_num > 0 and fps_den > 0:
        fps = fps_num / fps_den
        usable_frames = math.floor(track_duration_sec * fps)
        effective_duration = max(0.2, usable_frames / fps)
    if not loop:
        return [(start_sec, start_sec + min(effective_duration, total), 0.0, 0.0)]
    if effective_duration >= total:
        return [(start_sec, end_sec, 0.0, 0.0)]
    segments: list[tuple[float, float, float, float]] = []
    cursor = start_sec
    index = 0
    while cursor < end_sec - 1e-9:
        segment_end = min(end_sec, cursor + effective_duration)
        segment_duration = segment_end - cursor
        effective_fade = min(fade, segment_duration)
        fade_in = effective_fade if index > 0 else 0.0
        fade_out = (
            effective_fade if segment_end < end_sec else 0.0
        )
        segments.append((cursor, segment_end, fade_in, fade_out))
        cursor = segment_end
        index += 1
    return segments


def build_playlist_music_segments(
    track_durations_sec: Sequence[float],
    total_start_sec: float,
    total_end_sec: float,
    *,
    crossfade_sec: float = 2.0,
    fps_num: int | None = None,
    fps_den: int | None = None,
) -> list[tuple[int, float, float, float, float]]:
    """Alternate >=2 tracks across a window with crossfade joints.

    Returns ``(track_index, seg_start, seg_end, fade_in, fade_out)``
    tuples: strictly sequential, non-overlapping; the joint between
    tracks gets ``crossfade_sec / 2`` fade-out + fade-in. Within a
    track span the audio loops at its (frame-floored) duration.
    """
    durations = [max(0.21, float(d)) for d in track_durations_sec]
    if not durations or total_end_sec <= total_start_sec:
        return []
    total = total_end_sec - total_start_sec
    span = total / len(durations)
    half_fade = max(0.0, float(crossfade_sec)) / 2.0
    segments: list[tuple[int, float, float, float, float]] = []
    for track_index, duration in enumerate(durations):
        span_start = total_start_sec + track_index * span
        span_end = total_end_sec if track_index == len(durations) - 1 else span_start + span
        effective = duration
        if fps_num and fps_den and fps_num > 0 and fps_den > 0:
            fps = fps_num / fps_den
            effective = max(0.2, math.floor(duration * fps) / fps)
        cursor = span_start
        while cursor < span_end - 1e-9:
            seg_end = min(span_end, cursor + effective)
            fade_in = half_fade if (
                track_index > 0 and cursor == span_start
            ) else 0.0
            fade_out = half_fade if (
                track_index < len(durations) - 1 and seg_end >= span_end
            ) else 0.0
            segments.append(
                (track_index, cursor, seg_end, fade_in, fade_out)
            )
            cursor = seg_end
    return segments
````

## File: vf-audio/src/vf_audio/mcp_server.py
````python
"""FastMCP server for free music/SFX and Kdenlive audio projects."""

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
    StageManifest,
    read_json_model,
)
from vf_core.env import configure_clean_cli
from vf_core.envelope import BaseTimeline, base_timeline_from_video
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import find_melt
from vf_core.nvenc import probe_nvenc
from vf_core.timeline_occupancy import load_timeline_occupancy
from vf_core.transcript import resolve_transcript
from vf_core.workspace import resolve_project_root

from . import __version__
from .cues import suggest_audio_cues
from .models import MusicPlacement, SfxPlacement
from .pipeline import apply_audio_project, render_audio_kdenlive
from .providers import (
    cleanup_unused_audio_pool,
    providers_status,
    search_audio,
    search_audio_batch,
)

mcp = FastMCP("vf-audio", version=__version__)

_FIX_HINTS = {
    "missing_audio_input": (
        "Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."
    ),
    "empty_audio_plan": (
        "Envie music/sfx ou mantenha normalize_dialogue=True."
    ),
    "audio_asset_missing": (
        "Confira local_path: o arquivo precisa existir antes do apply."
    ),
    "audio_manifest_missing": (
        "Rode audio_apply antes de limpar o pool: falta "
        "manifests/audio.json no output_dir."
    ),
    "audio_candidate_not_found": (
        "Busque com audio_search antes e envie um candidate_id "
        "presente em audio_catalog.json, ou informe local_path."
    ),
    "sfx_out_of_bounds": "Use at_sec menor que a duração editada do vídeo.",
    "music_out_of_bounds": (
        "Use start_sec menor que a duração editada do vídeo."
    ),
    "audio_track_too_short": "Use uma faixa de áudio com mais de 0,2 s.",
    "missing_audio_query": "Informe uma query curta para a busca.",
    "invalid_kind": "Use kind music ou sfx.",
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
        if "audio_asset_missing" in str(exc):
            return "audio_asset_missing"
        if "audio_manifest_missing" in str(exc):
            return "audio_manifest_missing"
        return "media_error"
    if isinstance(exc, PermissionError):
        return "output_file_locked"
    message = str(exc)
    for code in (
        "missing_audio_input",
        "empty_audio_plan",
        "audio_asset_missing",
        "audio_candidate_not_found",
        "audio_manifest_missing",
        "sfx_out_of_bounds",
        "music_out_of_bounds",
        "audio_track_too_short",
        "missing_audio_query",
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
    return {
        "sfx_dir": str(resolve_approved_dir("sfx")),
        "sfx_count": len(list_approved_media("sfx")),
        "music_dir": str(resolve_approved_dir("music")),
        "music_count": len(list_approved_media("music")),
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
    keyed = [
        name
        for name in ("freesound", "jamendo", "coverr")
        if provider_status[name]["configured"]
    ]
    keyless = [
        name
        for name in ("openverse", "wikimedia", "archive", "local")
        if provider_status[name]["configured"]
    ]
    capability_summary = {
        "keyed_providers": keyed,
        "keyless_providers": keyless,
        "degraded_keyless": not keyed,
        "hint": (
            "Sem FREESOUND/JAMENDO/COVERR configurados: a busca usa "
            "apenas provedores keyless/locais (openverse/wikimedia/"
            "archive), com menor cobertura de SFX/música curada."
            if not keyed
            else "Provedores com chave configurados."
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


def _resolve_from(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _load_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> tuple[EditedTranscript, JobState | None, Path | None]:
    if not job_state_path and not video_path:
        raise ValueError("missing_audio_input")
    if job_state_path:
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = _resolve_from(job_path.parent, raw)
        if not path.is_file():
            raise FileNotFoundError("transcript_not_found")
        try:
            transcript = read_json_model(path, EditedTranscript)
        except ValueError as exc:
            raise ValueError("invalid_transcript_schema") from exc
        return transcript, job, job_path
    video = Path(video_path).expanduser().resolve()
    transcript, _ = resolve_transcript(
        video,
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        work_dir=video.parent,
    )
    return transcript, None, None


def _load_base_timeline(
    job: JobState | None,
    job_path: Path | None,
    video_path: str,
) -> BaseTimeline | None:
    try:
        if job is not None and job_path is not None:
            if job.base_timeline_path:
                return read_json_model(
                    _resolve_from(job_path.parent, job.base_timeline_path),
                    BaseTimeline,
                )
            source = _resolve_from(
                job_path.parent,
                job.base_video or job.source_video,
            )
            return base_timeline_from_video(source)
        if video_path:
            return base_timeline_from_video(
                Path(video_path).expanduser().resolve()
            )
    except Exception:
        return None
    return None


def _load_manifest(
    job: JobState | None,
    job_path: Path | None,
    stage: str,
) -> StageManifest | None:
    if job is None or job_path is None:
        return None
    raw = job.manifests.get(stage)
    if not raw:
        return None
    try:
        return read_json_model(
            _resolve_from(job_path.parent, raw),
            StageManifest,
        )
    except Exception:
        return None


def _find_captions_plan(
    job: JobState | None,
    job_path: Path | None,
) -> Path | None:
    if job is None or job_path is None:
        return None
    project_root = resolve_project_root(job_path)
    search_dirs = [
        project_root / "_dados" / "legendas",
        job_path.parent / "_dados" / "legendas",
        job_path.parent / "assets" / "captions",
        job_path.parent,
        project_root,
    ]
    captions_raw = job.manifests.get("captions")
    if captions_raw:
        manifest_path = _resolve_from(job_path.parent, captions_raw)
        search_dirs.append(
            manifest_path.parent.parent / "assets" / "captions"
        )
        search_dirs.append(manifest_path.parent)
    candidates: list[Path] = []
    _seen: set[str] = set()
    for _dir in search_dirs:
        for _name in ("captions_plan.json", "caption_plan.json"):
            _candidate = _dir / _name
            _key = str(_candidate)
            if _key in _seen:
                continue
            _seen.add(_key)
            candidates.append(_candidate)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


@tool_guard
def audio_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return _health_payload()


@mcp.tool
def audio_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, providers and package versions."""
    return audio_health_impl(work_dir)


@tool_guard
def audio_suggest_cues_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_sfx: int = 10,
    min_sfx_gap_sec: float = 6.0,
    basic_only: bool = True,
) -> dict[str, Any]:
    """Suggest one music bed plus spaced SFX cues from the timeline."""
    transcript, job, job_path = _load_transcript(
        job_state_path,
        video_path,
        transcript_path,
    )
    _profile = resolve_job_profile(
        Path(job_state_path) if job_state_path else None
    )
    occupancy = (
        load_timeline_occupancy(job_path) if job_path else None
    )
    cues = suggest_audio_cues(
        transcript,
        base_timeline=_load_base_timeline(job, job_path, video_path),
        broll_manifest=_load_manifest(job, job_path, "broll"),
        motion_manifest=_load_manifest(job, job_path, "motion"),
        captions_plan_path=_find_captions_plan(job, job_path),
        max_sfx=max_sfx,
        min_sfx_gap_sec=min_sfx_gap_sec,
        basic_only=basic_only,
        occupancy=occupancy,
        hide_v1=bool(getattr(_profile, "hide_v1", False)),
    )
    if not _profile.music_enabled:
        cues = [cue for cue in cues if cue.kind != "music"]
    if not _profile.sfx_enabled:
        cues = [cue for cue in cues if cue.kind != "sfx"]
    return {
        "ok": True,
        "cues": [cue.model_dump(mode="json") for cue in cues],
        "cue_count": len(cues),
        "music_count": sum(1 for cue in cues if cue.kind == "music"),
        "sfx_count": sum(1 for cue in cues if cue.kind == "sfx"),
    }


@mcp.tool
def audio_suggest_cues(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_sfx: int = 10,
    min_sfx_gap_sec: float = 6.0,
    basic_only: bool = True,
) -> dict[str, Any]:
    """Suggest one music bed plus spaced SFX cues from the timeline."""
    return audio_suggest_cues_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_sfx=max_sfx,
        min_sfx_gap_sec=min_sfx_gap_sec,
        basic_only=basic_only,
    )


@tool_guard
def audio_search_impl(
    query: str,
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 5,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
) -> dict[str, Any]:
    """Search free providers in cascade and download valid audio."""
    effective_min = min_duration_sec
    effective_local = local_audio_dir
    if job_state_path:
        _profile = resolve_job_profile(job_state_path)
        if effective_min is None and kind == "music":
            effective_min = _profile.music_min_duration_sec
        if not effective_local:
            effective_local = (
                _profile.local_music_dir
                if kind == "music"
                else _profile.local_sfx_dir
            )
    candidates, warnings = search_audio(
        query,
        Path(output_dir),
        kind=kind,
        limit=limit,
        local_audio_dir=effective_local or None,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        min_duration_sec=effective_min,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=approved_dir or None,
        use_cache=use_cache,
    )
    return {
        "ok": True,
        "query": query,
        "kind": kind,
        "candidates": [
            candidate.model_dump(mode="json")
            for candidate in candidates
        ],
        "count": len(candidates),
        "warnings": warnings,
    }


@mcp.tool
def audio_search(
    query: str,
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 5,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
) -> dict[str, Any]:
    """Search free providers in cascade and download valid audio."""
    return audio_search_impl(
        query=query,
        output_dir=output_dir,
        kind=kind,
        limit=limit,
        local_audio_dir=local_audio_dir,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        use_cache=use_cache,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
    )


@tool_guard
def audio_search_batch_impl(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 2,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
    max_workers: int = 4,
) -> dict[str, Any]:
    """Search several music/SFX queries in parallel sharing one catalog."""
    effective_min = min_duration_sec
    effective_local = local_audio_dir
    if job_state_path:
        _profile = resolve_job_profile(job_state_path)
        if effective_min is None and kind == "music":
            effective_min = _profile.music_min_duration_sec
        if not effective_local:
            effective_local = (
                _profile.local_music_dir
                if kind == "music"
                else _profile.local_sfx_dir
            )
    results, warnings = search_audio_batch(
        queries,
        Path(output_dir),
        kind=kind,
        limit=limit,
        local_audio_dir=effective_local or None,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        use_cache=use_cache,
        min_duration_sec=effective_min,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir or None,
        source_mode=source_mode,
        approved_dir=approved_dir or None,
        max_workers=max_workers,
    )
    catalog_path = Path(output_dir) / "audio_catalog.json"
    serialized_results: list[dict[str, Any]] = []
    for entry in results:
        serialized_candidates = [
            candidate.model_dump(mode="json")
            for candidate in entry["items"]
        ]
        serialized_results.append(
            {
                "query": entry["query"],
                "kind": entry["kind"],
                "candidates": serialized_candidates,
                "items": serialized_candidates,
                "count": len(serialized_candidates),
                "warnings": entry["warnings"],
            }
        )
    return {
        "ok": True,
        "results": serialized_results,
        "query_count": len(results),
        "warnings": warnings,
        "catalog_path": (
            str(catalog_path.resolve())
            if catalog_path.is_file()
            else None
        ),
    }


@mcp.tool
def audio_search_batch(
    queries: list[dict[str, Any]] | list[str],
    output_dir: str,
    kind: Literal["music", "sfx"] = "music",
    limit: int = 2,
    local_audio_dir: str = "",
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: list[str] | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str = "",
    source_mode: Literal["auto", "approved_only", "online_only"] = "auto",
    approved_dir: str = "",
    job_state_path: str = "",
    max_workers: int = 4,
) -> dict[str, Any]:
    """Search several music/SFX queries in parallel sharing one catalog."""
    return audio_search_batch_impl(
        queries=queries,
        output_dir=output_dir,
        kind=kind,
        limit=limit,
        local_audio_dir=local_audio_dir,
        prefer_local=prefer_local,
        allow_attribution=allow_attribution,
        providers=providers,
        allow_vocals=allow_vocals,
        use_cache=use_cache,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        shared_cache_dir=shared_cache_dir,
        source_mode=source_mode,
        approved_dir=approved_dir,
        job_state_path=job_state_path,
        max_workers=max_workers,
    )


@tool_guard
def audio_apply_impl(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    music: list[dict[str, Any]] | None = None,
    music_tracks: list[dict[str, Any]] | None = None,
    crossfade_sec: float = 2.0,
    sfx: list[dict[str, Any]] | None = None,
    voice_polish: str | None = None,
    ducking_mode: str | None = None,
    normalize_dialogue: bool = True,
    dialogue_target_lufs: float = -16.0,
    dialogue_mode: Literal["auto", "track_gain", "normalized_wav"] = "auto",
    dialogue_gain_db_override: float | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
) -> dict[str, Any]:
    """Apply dialogue gain, ducked music and SFX without generating MP4."""
    result = apply_audio_project(
        output_dir=Path(output_dir),
        job_state_path=(
            Path(job_state_path) if job_state_path else None
        ),
        video_path=(
            Path(video_path) if video_path else None
        ),
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        music=music or (),
        music_tracks=music_tracks,
        crossfade_sec=crossfade_sec,
        sfx=sfx or (),
        voice_polish=voice_polish,  # type: ignore[arg-type]
        ducking_mode=ducking_mode,  # type: ignore[arg-type]
        normalize_dialogue=normalize_dialogue,
        dialogue_target_lufs=dialogue_target_lufs,
        dialogue_mode=dialogue_mode,
        dialogue_gain_db_override=dialogue_gain_db_override,
        generate_review_html=generate_review_html,
        project_name=project_name,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def audio_apply(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    music: list[MusicPlacement] | None = None,
    music_tracks: list[MusicPlacement] | None = None,
    crossfade_sec: float = 2.0,
    sfx: list[SfxPlacement] | None = None,
    voice_polish: str | None = None,
    ducking_mode: str | None = None,
    normalize_dialogue: bool = True,
    dialogue_target_lufs: float = -16.0,
    dialogue_mode: Literal["auto", "track_gain", "normalized_wav"] = "auto",
    dialogue_gain_db_override: float | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
) -> dict[str, Any]:
    """Apply dialogue gain, ducked music and SFX without generating MP4.

    ``music``/``music_tracks`` são ``MusicPlacement`` (``asset_id``
    opcional: derivado de ``candidate_id``, do stem de ``local_path``
    ou ``music_XX``) e ``sfx`` são ``SfxPlacement``
    (``at_sec``/``max_duration_sec``/``category``); ``candidate_id``
    puro resolve ``local_path`` e créditos via ``audio_catalog.json``.
    """
    return audio_apply_impl(
        output_dir=output_dir,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        music=music,
        music_tracks=music_tracks,
        crossfade_sec=crossfade_sec,
        sfx=sfx,
        voice_polish=voice_polish,
        ducking_mode=ducking_mode,
        normalize_dialogue=normalize_dialogue,
        dialogue_target_lufs=dialogue_target_lufs,
        dialogue_mode=dialogue_mode,
        dialogue_gain_db_override=dialogue_gain_db_override,
        generate_review_html=generate_review_html,
        project_name=project_name,
    )


@tool_guard
def audio_cleanup_unused_impl(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``audio_pool/``."""
    return cleanup_unused_audio_pool(Path(output_dir))


@mcp.tool
def audio_cleanup_unused(output_dir: str) -> dict[str, Any]:
    """Remove unreferenced downloads from ``audio_pool/``."""
    return audio_cleanup_unused_impl(output_dir)


@tool_guard
def audio_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render an audio .kdenlive to MP4 explicitly via melt."""
    result = render_audio_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def audio_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render an audio .kdenlive to MP4 explicitly via melt."""
    return audio_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-audio-mcp")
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

## File: vf-audio/src/vf_audio/models.py
````python
"""Pydantic contracts for vf-audio."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

AudioKind = Literal["music", "sfx"]
VoicePolishPreset = Literal["off", "clean", "broadcast"]
DuckingMode = Literal["standard", "tight_adaptive"]
SfxCategory = Literal[
    "whoosh",
    "riser",
    "hit",
    "click",
    "pop",
    "typewriter",
    "shutter",
    "sub_drop",
    "ding",
    "glitch",
    "ambience",
]
AudioProvider = Literal[
    "approved",
    "local",
    "freesound",
    "jamendo",
    "coverr",
    "openverse",
    "wikimedia",
    "archive",
]
DialogueNormMode = Literal["auto", "track_gain", "normalized_wav"]


class AudioCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str = Field(min_length=1)
    kind: AudioKind
    provider: AudioProvider
    title: str = ""
    creator: str = ""
    license: str = "unknown"
    license_version: str = ""
    license_safe: bool
    attribution_required: bool = False
    source_url: str = ""
    download_url: str = ""
    local_path: str = ""
    duration_sec: float = Field(default=0.0, ge=0.0)
    sample_rate: int = Field(default=0, ge=0)
    channels: int = Field(default=0, ge=0)
    query: str = ""


class MusicPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(
        default="", pattern=r"^[a-zA-Z0-9_-]{0,64}$"
    )
    candidate_id: str = ""
    local_path: str = ""
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    loop: bool = True
    base_gain_db: float = Field(default=-18.0, ge=-48.0, le=0.0)
    duck_gain_db: float = Field(default=-30.0, ge=-54.0, le=-6.0)
    fade_in_sec: float = Field(default=1.0, ge=0.0, le=5.0)
    fade_out_sec: float = Field(default=1.5, ge=0.0, le=8.0)
    approved: bool = True
    title: str = ""
    provider: str = "local"
    creator: str = ""
    license: str = "local_curated"
    license_version: str = ""
    source_url: str = ""

    @model_validator(mode="after")
    def _check_bounds(self) -> MusicPlacement:
        if not self.local_path and not self.candidate_id:
            raise ValueError("missing_audio_path")
        if self.end_sec != 0.0 and self.end_sec <= self.start_sec:
            raise ValueError("placement_invalid_bounds")
        if self.duck_gain_db > self.base_gain_db:
            raise ValueError("duck_gain_db_must_not_exceed_base_gain_db")
        return self


class SfxPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    candidate_id: str = ""
    local_path: str = ""
    at_sec: float = Field(ge=0.0)

    @model_validator(mode="before")
    @classmethod
    def _apply_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        merged = dict(data)
        if "start_sec" in merged:
            if "at_sec" not in merged:
                merged["at_sec"] = merged.pop("start_sec")
            else:
                merged.pop("start_sec")
        if "max_duration_sec" not in merged:
            if "duration_sec" in merged:
                merged["max_duration_sec"] = merged.pop("duration_sec")
            elif "end_sec" in merged:
                merged["max_duration_sec"] = float(merged["end_sec"]) - float(
                    merged.get("at_sec") or 0.0
                )
        else:
            merged.pop("duration_sec", None)
        merged.pop("end_sec", None)
        return merged

    @model_validator(mode="after")
    def _check_path(self) -> SfxPlacement:
        if not self.local_path and not self.candidate_id:
            raise ValueError("missing_audio_path")
        return self
    max_duration_sec: float = Field(default=2.5, gt=0.05, le=15.0)
    category: SfxCategory = "whoosh"
    align_peak: bool = True
    gain_db: float = Field(default=-18.0, ge=-48.0, le=6.0)
    fade_in_sec: float = Field(default=0.01, ge=0.0, le=0.5)
    fade_out_sec: float = Field(default=0.08, ge=0.0, le=1.0)
    approved: bool = True
    reason: str = ""
    title: str = ""
    provider: str = "local"
    creator: str = ""
    license: str = "local_curated"
    license_version: str = ""
    source_url: str = ""


class AudioCueSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    kind: AudioKind
    suggested_queries: list[str] = Field(
        default_factory=list,
        min_length=1,
        max_length=3,
    )
    reason: str = ""
    score: float = 0.0
    signals: list[str] = Field(default_factory=list)
    category: SfxCategory = "whoosh"
    gain_db: float = -18.0

    @model_validator(mode="after")
    def _check_bounds(self) -> AudioCueSuggestion:
        if self.end_sec <= self.start_sec:
            raise ValueError("cue_invalid_bounds")
        return self


class AudioApplyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_dir: str = ""
    kdenlive_path: str = ""
    manifest_path: str = ""
    review_html_path: str = ""
    job_state_path: str = ""
    music_count: int = Field(default=0, ge=0)
    sfx_count: int = Field(default=0, ge=0)
    approved_count: int = Field(default=0, ge=0)
    dialogue_gain_db: float | None = None
    measured_lufs: float | None = None
    true_peak_dbtp: float | None = None
    effective_lufs: float | None = None
    target_reached: bool = True
    dialogue_mode_used: str = ""
    dialogue_wav_path: str = ""
    warnings: list[str] = Field(default_factory=list)
    voice_polish: VoicePolishPreset = "clean"
    ducking_mode: DuckingMode = "tight_adaptive"
````

## File: vf-audio/src/vf_audio/pipeline.py
````python
"""Kdenlive-first audio pipeline: dialogue gain, ducking and SFX."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError
from vf_core.contracts import (
    AssetEntry,
    EditedTranscript,
    JobState,
    ReviewItem,
    StageManifest,
    load_audio_envelope,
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
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe
from vf_core.kdenlive import KdenliveProfile
from vf_core.mcp_common import resolve_job_profile
from vf_core.melt import MeltRenderResult, render_kdenlive_mp4
from vf_core.review import build_review_html
from vf_core.transcript import resolve_transcript
from vf_core.workspace import (
    catalog_search_dirs,
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    record_stage_metric,
    resolve_or_copy_job_state,
    resolve_target_kdenlive_path,
    uses_dados_layout,
)

from .cues import suggest_audio_cues
from .dialogue import build_normalized_dialogue_wav, measure_dialogue_gain_db
from .ducking import (
    analyze_sfx_envelope,
    build_ducking_keyframes,
    build_looped_music_segments,
    build_playlist_music_segments,
    build_speech_intervals,
)
from .models import (
    AudioApplyResult,
    DialogueNormMode,
    DuckingMode,
    MusicPlacement,
    SfxPlacement,
    VoicePolishPreset,
)
from .providers import prepare_audio_wav


def _clean_source_url(value: str) -> str:
    try:
        return validate_source_url(value)
    except ValueError:
        return ""


def _resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _frames(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(seconds * profile.fps_num / profile.fps_den)),
    )


def _asset_frames(duration_sec: float, profile: KdenliveProfile) -> int:
    return max(1, _frames(duration_sec, profile))


def _unique_id(raw: str, used: set[str]) -> str:
    candidate = raw
    index = 2
    while candidate in used:
        candidate = f"{raw}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _segment_id(asset_id: str, index: int, total: int) -> str:
    if total == 1:
        return asset_id
    return f"{asset_id}_s{index + 1}"[:64]


def _prepare_job_copy(job_path: Path, output_dir: Path) -> Path:
    return resolve_or_copy_job_state(job_path, output_dir)


def _load_transcript(
    job: JobState,
    job_path: Path,
    transcript_path: Path | None,
) -> EditedTranscript:
    raw = (
        str(transcript_path)
        if transcript_path is not None
        else job.edited_transcript_path
    )
    if not raw:
        raise FileNotFoundError("transcript_not_found")
    path = _resolve_path(job_path.parent, raw)
    if not path.is_file():
        raise FileNotFoundError("transcript_not_found")
    try:
        return read_json_model(path, EditedTranscript)
    except (ValidationError, ValueError) as exc:
        raise ValueError("invalid_transcript_schema") from exc


def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline:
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
        job_id=output_dir.name or "audio",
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


def _resolve_local(placement_path: str, output: Path) -> Path:
    local = Path(placement_path).expanduser()
    if not local.is_absolute():
        local = output / local
    if not local.is_file():
        raise FileNotFoundError("audio_asset_missing")
    return local.resolve()


def _prepare_music_file(
    local: Path,
    dest: Path,
    target_lufs: float,
) -> tuple[Path, Any]:
    # The bed is normalized to the dialogue target; placement gains
    # live exclusively in the volume keyframes (absolute dB), so the
    # XML envelope reads base_gain_db/duck_gain_db directly.
    try:
        return prepare_audio_wav(
            local,
            dest,
            target_lufs=float(target_lufs),
        )
    except ValueError:
        return prepare_audio_wav(local, dest)


def _load_audio_catalogs(
    bases: list[Path],
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for base in catalog_search_dirs(bases):
        catalog_path = Path(base) / "audio_catalog.json"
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


def _catalog_entry_for(
    *,
    candidate_id: str,
    local_path: str,
    catalog: dict[str, dict[str, Any]],
    output: Path | None,
) -> dict[str, Any] | None:
    if candidate_id:
        entry = catalog.get(candidate_id)
        if entry is not None:
            return entry
        if local_path:
            return None
        raise ValueError("audio_candidate_not_found")
    if local_path and output is not None:
        try:
            target = str(_resolve_local(local_path, output).resolve())
        except (FileNotFoundError, OSError):
            return None
        for entry in catalog.values():
            raw = str(entry.get("local_path") or "")
            if not raw:
                continue
            candidate = Path(raw)
            if not candidate.is_absolute():
                candidate = output / candidate
            if str(candidate.resolve()) == target:
                return entry
    return None


def _catalog_credit_update(
    placement: Any,
    entry: dict[str, Any],
) -> dict[str, Any]:
    update: dict[str, Any] = {}
    if not placement.local_path and entry.get("local_path"):
        update["local_path"] = str(entry["local_path"])
    if not placement.candidate_id and entry.get("candidate_id"):
        update["candidate_id"] = str(entry["candidate_id"])
    for field in ("creator", "license_version", "source_url"):
        value = entry.get(field)
        if value:
            update[field] = str(value)
        elif getattr(placement, field, ""):
            update[field] = getattr(placement, field)
    entry_license = str(entry.get("license") or "")
    if entry_license and not (
        entry_license == "local_curated"
        and placement.license not in ("", "local_curated", "unknown")
    ):
        update["license"] = entry_license
    elif placement.license:
        update["license"] = placement.license
    if entry.get("provider"):
        update["provider"] = str(entry["provider"])
    elif placement.provider:
        update["provider"] = placement.provider
    update["title"] = placement.title or str(entry.get("title") or "")
    return update


def _resolve_music_candidate(
    placement: MusicPlacement,
    catalog: dict[str, dict[str, Any]],
    output: Path | None = None,
) -> MusicPlacement:
    entry = _catalog_entry_for(
        candidate_id=placement.candidate_id,
        local_path=placement.local_path,
        catalog=catalog,
        output=output,
    )
    if entry is None:
        return placement
    return placement.model_copy(
        update=_catalog_credit_update(placement, entry)
    )


def _resolve_sfx_candidate(
    placement: SfxPlacement,
    catalog: dict[str, dict[str, Any]],
    output: Path | None = None,
) -> SfxPlacement:
    entry = _catalog_entry_for(
        candidate_id=placement.candidate_id,
        local_path=placement.local_path,
        catalog=catalog,
        output=output,
    )
    if entry is None:
        return placement
    return placement.model_copy(
        update=_catalog_credit_update(placement, entry)
    )


def _derive_music_asset_id(
    placement: MusicPlacement,
    index: int,
) -> MusicPlacement:
    """Auto-fill empty music asset_id (candidate, stem, or music_XX)."""
    if placement.asset_id:
        return placement
    raw = placement.candidate_id or (
        Path(placement.local_path).stem if placement.local_path else ""
    )
    sanitized = re.sub(r"[^A-Za-z0-9_-]", "-", raw).strip("-_")[:64]
    derived = sanitized or f"music_{index + 1:02d}"
    return placement.model_copy(update={"asset_id": derived})


def apply_audio_project(
    *,
    output_dir: Path,
    job_state_path: Path | None = None,
    video_path: Path | None = None,
    transcript_path: Path | None = None,
    music: Sequence[MusicPlacement | dict[str, Any]] = (),
    music_tracks: Sequence[MusicPlacement | dict[str, Any]] | None = None,
    crossfade_sec: float = 2.0,
    sfx: Sequence[SfxPlacement | dict[str, Any]] = (),
    voice_polish: VoicePolishPreset | None = None,
    ducking_mode: DuckingMode | None = None,
    normalize_dialogue: bool = True,
    dialogue_target_lufs: float = -16.0,
    dialogue_mode: DialogueNormMode = "auto",
    dialogue_gain_db_override: float | None = None,
    generate_review_html: bool = True,
    project_name: str = "",
) -> AudioApplyResult:
    """Apply dialogue gain, ducked music and SFX to a Kdenlive envelope."""
    _apply_started = time.perf_counter()
    configure_clean_cli()
    if job_state_path is None and video_path is None:
        raise ValueError("missing_audio_input")
    parsed_music = [
        item
        if isinstance(item, MusicPlacement)
        else MusicPlacement.model_validate(item)
        for item in music
    ]
    if music_tracks is not None:
        parsed_music = [
            item
            if isinstance(item, MusicPlacement)
            else MusicPlacement.model_validate(item)
            for item in music_tracks
        ]
    parsed_sfx = [
        item
        if isinstance(item, SfxPlacement)
        else SfxPlacement.model_validate(item)
        for item in sfx
    ]
    _pre_profile = (
        resolve_job_profile(job_state_path)
        if job_state_path is not None
        else None
    )
    _voice_only = (
        _pre_profile is not None
        and not _pre_profile.music_enabled
        and not _pre_profile.sfx_enabled
    )
    if (
        not parsed_music
        and not parsed_sfx
        and not normalize_dialogue
        and dialogue_gain_db_override is None
        and dialogue_mode != "normalized_wav"
        and not _voice_only
    ):
        raise ValueError("empty_audio_plan")
    output = Path(output_dir)
    for placement in [*parsed_music, *parsed_sfx]:
        if not placement.local_path:
            continue
        _resolve_local(placement.local_path, output)
    output.mkdir(parents=True, exist_ok=True)

    transcript: EditedTranscript
    original_job_dir: Path | None = None
    if job_state_path is not None:
        original_job_dir = Path(job_state_path).expanduser().parent
        job_path = _prepare_job_copy(Path(job_state_path), output)
        job = read_json_model(job_path, JobState)
        transcript = _load_transcript(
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
    if voice_polish is None:
        voice_polish = channel_profile.voice_polish
    if ducking_mode is None:
        ducking_mode = channel_profile.ducking_mode
    _voice_only_profile = (
        not channel_profile.music_enabled
        and not channel_profile.sfx_enabled
    )
    audio_envelope = load_audio_envelope(job)
    catalog_bases = [output, job_path.parent]
    if original_job_dir is not None:
        catalog_bases.append(original_job_dir)
    catalog = _load_audio_catalogs(catalog_bases)
    parsed_music = [
        _derive_music_asset_id(
            _resolve_music_candidate(placement, catalog, output), index
        )
        for index, placement in enumerate(parsed_music)
    ]
    parsed_sfx = [
        _resolve_sfx_candidate(placement, catalog, output)
        for placement in parsed_sfx
    ]
    resolved_music = [
        (placement, _resolve_local(placement.local_path, output))
        for placement in parsed_music
    ]
    resolved_sfx = [
        (placement, _resolve_local(placement.local_path, output))
        for placement in parsed_sfx
    ]
    base = _load_base_timeline(job, job_path)
    profile = base.profile
    edited_duration = float(transcript.edited_duration_sec)
    if edited_duration <= 0:
        edited_duration = float(base.edited_duration_sec)

    measured_lufs: float | None = None
    true_peak_dbtp: float | None = None
    if dialogue_gain_db_override is not None:
        dialogue_gain_db = float(dialogue_gain_db_override)
    elif normalize_dialogue:
        info = measure_dialogue_gain_db(
            base,
            target_lufs=dialogue_target_lufs,
        )
        dialogue_gain_db = float(info.get("dialogue_gain_db") or 0.0)
        raw_measured = info.get("measured_lufs")
        measured_lufs = (
            float(raw_measured) if raw_measured is not None else None
        )
        raw_peak = info.get("true_peak_dbtp")
        true_peak_dbtp = (
            float(raw_peak) if raw_peak is not None else None
        )
    else:
        dialogue_gain_db = 0.0

    use_normalized_wav = False
    if dialogue_mode == "normalized_wav":
        use_normalized_wav = True
    elif (
        dialogue_mode == "auto"
        and dialogue_gain_db_override is None
        and measured_lufs is not None
    ):
        projected = measured_lufs + dialogue_gain_db
        if dialogue_target_lufs - projected > 1.5:
            use_normalized_wav = True
    if use_normalized_wav:
        dialogue_mode_used = "normalized_wav"
    elif normalize_dialogue or dialogue_gain_db_override is not None:
        dialogue_mode_used = "track_gain"
    else:
        dialogue_mode_used = "off"

    for placement in parsed_sfx:
        if placement.at_sec >= edited_duration:
            raise ValueError("sfx_out_of_bounds")
    for placement in parsed_music:
        if placement.start_sec >= edited_duration:
            raise ValueError("music_out_of_bounds")

    speech_intervals = build_speech_intervals(
        transcript,
        merge_pause_sec=(
            0.22 if ducking_mode == "tight_adaptive" else 0.40
        ),
        audio_envelope=audio_envelope,
    )
    breath_points_sec: list[float] = []
    if ducking_mode == "tight_adaptive":
        breath_points_sec = [0.0, max(0.0, edited_duration - 0.8)]
        grid = 90.0
        while grid < edited_duration:
            breath_points_sec.append(grid)
            grid += 90.0
    _layout2_audio = int(getattr(job, "layout_version", 1) or 1) >= 2
    _layout_audio = (
        ensure_project_layout(output) if _layout2_audio else None
    )
    assets_dir = (
        _layout_audio.audio_dir
        if _layout_audio is not None
        else output / "assets" / "audio"
    )
    assets_dir.mkdir(parents=True, exist_ok=True)

    dialogue_wav_path_str = ""
    if use_normalized_wav:
        dialogue_dest = assets_dir / "dialogue_a1_norm.wav"
        built = build_normalized_dialogue_wav(
            base,
            dialogue_dest,
            target_lufs=dialogue_target_lufs,
            true_peak_dbtp=-1.5,
            voice_polish=voice_polish,
        )
        dialogue_wav_path_str = str(dialogue_dest.resolve())
        raw_measured = built.get("measured_lufs")
        if raw_measured is not None:
            measured_lufs = float(raw_measured)
        raw_peak = built.get("true_peak_dbtp")
        if raw_peak is not None:
            true_peak_dbtp = float(raw_peak)
        dialogue_gain_db = 0.0

    if use_normalized_wav:
        effective_lufs = measured_lufs
    elif (
        measured_lufs is not None
        and normalize_dialogue
        and dialogue_gain_db_override is None
    ):
        effective_lufs = round(measured_lufs + dialogue_gain_db, 2)
    else:
        effective_lufs = None
    if not normalize_dialogue or effective_lufs is None:
        target_reached = True
    else:
        target_reached = (
            abs(effective_lufs - dialogue_target_lufs) <= 1.5
        )
    warnings: list[str] = []
    if not target_reached:
        warnings.append("dialogue_lufs_target_not_reached")
    _sfx_file_counts: dict[str, int] = {}
    _sfx_file_labels: dict[str, str] = {}
    for _placement, _local in resolved_sfx:
        _key = os.path.normcase(str(_local.resolve()))
        _sfx_file_counts[_key] = _sfx_file_counts.get(_key, 0) + 1
        _sfx_file_labels.setdefault(_key, Path(_local).name)
    for _key, _count in _sfx_file_counts.items():
        if _count >= 3:
            warnings.append(
                "audio_sfx_repeated_same_file:"
                f"{_sfx_file_labels[_key]}:{_count}x"
            )

    entries: list[AssetEntry] = []
    review_items: list[ReviewItem] = []
    used_ids: set[str] = set()

    playlist_spans: dict[int, list[tuple[int, float, float, float, float]]] = {}
    if music_tracks is not None and len(resolved_music) >= 2:
        _durations = [
            float(probe_media(local).duration_sec)
            for _placement, local in resolved_music
        ]
        _total_start = min(
            float(pl.start_sec) for pl, _loc in resolved_music
        )
        _total_end = max(
            float(pl.end_sec) if pl.end_sec != 0.0 else edited_duration
            for pl, _loc in resolved_music
        )
        _total_end = min(_total_end, edited_duration)
        for _seg in build_playlist_music_segments(
            _durations,
            _total_start,
            _total_end,
            crossfade_sec=float(crossfade_sec),
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
        ):
            playlist_spans.setdefault(_seg[0], []).append(_seg)

    for music_index, (placement, local) in enumerate(resolved_music):
        uid = _unique_id(placement.asset_id, used_ids)
        prepared, probe = _prepare_music_file(
            local,
            assets_dir / f"{uid}.wav",
            dialogue_target_lufs,
        )
        start_sec = float(placement.start_sec)
        end_sec = (
            float(placement.end_sec)
            if placement.end_sec != 0.0
            else edited_duration
        )
        end_sec = min(end_sec, edited_duration)
        if music_index in playlist_spans:
            raw_segments = playlist_spans[music_index]
            segments = [
                (seg[1], seg[2], seg[3], seg[4]) for seg in raw_segments
            ]
        else:
            segments = build_looped_music_segments(
                start_sec,
                end_sec,
                float(probe.duration_sec),
                loop=placement.loop,
                loop_fade_sec=0.40,
                fps_num=profile.fps_num,
                fps_den=profile.fps_den,
            )
        for index, segment in enumerate(segments):
            seg_start, seg_end, seg_fade_in, seg_fade_out = segment
            is_first = index == 0
            is_last = index == len(segments) - 1
            fade_in_sec = placement.fade_in_sec if is_first else seg_fade_in
            fade_out_sec = (
                placement.fade_out_sec if is_last else seg_fade_out
            )
            keyframes = build_ducking_keyframes(
                seg_start,
                seg_end - seg_start,
                speech_intervals,
                fps_num=profile.fps_num,
                fps_den=profile.fps_den,
                base_gain_db=float(placement.base_gain_db),
                duck_gain_db=float(placement.duck_gain_db),
                ducking_mode=ducking_mode,
                breath_points_sec=breath_points_sec,
                audio_envelope=audio_envelope,
            )
            entries.append(
                AssetEntry(
                    asset_id=_segment_id(uid, index, len(segments)),
                    stage="audio",
                    kind="music",
                    path=str(prepared),
                    start_sec=seg_start,
                    end_sec=seg_end,
                    duration_sec=seg_end - seg_start,
                    provider=placement.provider,
                    creator=placement.creator,
                    license=placement.license,
                    license_version=placement.license_version,
                    source_url=_clean_source_url(placement.source_url),
                    approved=placement.approved,
                    meta={
                        "source_in_frame": 0,
                        "asset_duration_frames": _asset_frames(
                            float(probe.duration_sec),
                            profile,
                        ),
                        "sample_rate": probe.sample_rate,
                        "channels": probe.channels,
                        "fade_in_frames": _frames(fade_in_sec, profile),
                        "fade_out_frames": _frames(
                            fade_out_sec,
                            profile,
                        ),
                        "volume_keyframes": keyframes,
                    },
                )
            )
        if not any(
            start < end_sec and end > start_sec
            for start, end in speech_intervals
        ):
            warnings.append("music_ducking_no_speech_intervals")
        review_items.append(
            ReviewItem(
                asset_id=uid,
                kind="audio",
                local_path=str(prepared),
                start_sec=start_sec,
                end_sec=end_sec,
                spoken_context="",
                title=placement.title or uid,
                note=(
                    f"music base={placement.base_gain_db} "
                    f"duck={placement.duck_gain_db} loop={placement.loop}"
                ),
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
            )
        )

    sfx_uids = [
        _unique_id(placement.asset_id, used_ids)
        for placement, _local in resolved_sfx
    ]
    sfx_jobs: dict[tuple[str, float], tuple[Path, Path]] = {}
    sfx_keys: list[tuple[str, float]] = []
    for (placement, local), uid in zip(
        resolved_sfx, sfx_uids, strict=True
    ):
        key = (
            os.path.normcase(str(local.resolve())),
            round(float(placement.max_duration_sec), 3),
        )
        sfx_keys.append(key)
        if key not in sfx_jobs:
            sfx_jobs[key] = (local, assets_dir / f"{uid}.wav")
    sfx_cancel = threading.Event()

    def _prepare_sfx_job(
        item: tuple[tuple[str, float], tuple[Path, Path]],
    ) -> tuple[Path, Any, float, float]:
        if sfx_cancel.is_set():
            raise RuntimeError("sfx_prepare_cancelled")
        _key, (src_path, dest_path) = item
        max_duration = float(_key[1])
        prepared_path, _probe = prepare_audio_wav(
            src_path, dest_path, kind="sfx"
        )
        leading_silence, peak_offset = analyze_sfx_envelope(
            prepared_path
        )
        trim_start = 0.0
        if leading_silence > 0.02:
            trim_start = max(0.0, leading_silence - 0.015)
        source_duration = float(_probe.duration_sec)
        if source_duration > max_duration:
            # Long SFX fallback: extract the peak-centered window
            # (peak - 0.35s .. +max_duration) with short fades.
            peak_sec = trim_start + float(peak_offset)
            win_start = max(0.0, peak_sec - 0.35)
            win_end = min(
                source_duration, win_start + max_duration
            )
            fade_out_start = max(win_start, win_end - 0.06)
            trimmed = dest_path.with_name(
                dest_path.stem + ".trimmed.wav"
            )
            run_ffmpeg_safe(
                [
                    find_ffmpeg(),
                    "-y",
                    "-i",
                    str(prepared_path),
                    "-af",
                    f"atrim=start={win_start:.6f}:end={win_end:.6f},"
                    "asetpts=PTS-STARTPTS,"
                    "afade=t=in:st=0:d=0.02,"
                    f"afade=t=out:st={fade_out_start - win_start:.6f}:d=0.06",
                    "-c:a",
                    "pcm_s16le",
                    str(trimmed),
                ],
                timeout=180.0,
                stage="vf_audio_sfx_trim",
            )
            trimmed.replace(dest_path)
            _lead2, peak2 = analyze_sfx_envelope(dest_path)
            return (
                prepared_path,
                probe_media(dest_path),
                round(float(win_start), 6),
                round(float(peak2), 6),
            )
        if trim_start > 0.0:
            trimmed = dest_path.with_name(
                dest_path.stem + ".trimmed.wav"
            )
            run_ffmpeg_safe(
                [
                    find_ffmpeg(),
                    "-y",
                    "-i",
                    str(prepared_path),
                    "-af",
                    f"atrim=start={trim_start:.6f},"
                    "asetpts=PTS-STARTPTS",
                    "-c:a",
                    "pcm_s16le",
                    str(trimmed),
                ],
                timeout=180.0,
                stage="vf_audio_sfx_trim",
            )
            trimmed.replace(dest_path)
        return (
            prepared_path,
            probe_media(dest_path),
            round(float(trim_start), 6),
            round(float(peak_offset), 6),
        )

    sfx_prepared: dict[tuple[str, float], tuple[Path, Any, float, float]] = {}
    if len(sfx_jobs) <= 1:
        for item in sfx_jobs.items():
            sfx_prepared[item[0]] = _prepare_sfx_job(item)
    else:
        sfx_errors: dict[tuple[str, float], BaseException] = {}
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {
                executor.submit(_prepare_sfx_job, item): item[0]
                for item in sfx_jobs.items()
            }
            for fut in as_completed(futures):
                job_key = futures[fut]
                if fut.cancelled():
                    continue
                try:
                    sfx_prepared[job_key] = fut.result()
                except RuntimeError as exc:
                    if str(exc) == "sfx_prepare_cancelled":
                        continue
                    sfx_errors[job_key] = exc
                    sfx_cancel.set()
                    for pending in futures:
                        pending.cancel()
                except BaseException as exc:  # noqa: BLE001
                    sfx_errors[job_key] = exc
                    sfx_cancel.set()
                    for pending in futures:
                        pending.cancel()
        if sfx_errors:
            first_key = next(
                key for key in sfx_jobs if key in sfx_errors
            )
            raise sfx_errors[first_key]
    for (placement, _local), uid, sfx_key in zip(
        resolved_sfx, sfx_uids, sfx_keys, strict=True
    ):
        prepared, probe, leading_trimmed, peak_offset = sfx_prepared[
            sfx_key
        ]
        timeline_at = float(placement.at_sec)
        if placement.align_peak and placement.category in {
            "whoosh",
            "riser",
            "hit",
            "shutter",
            "sub_drop",
        }:
            timeline_at = max(
                0.0,
                placement.at_sec - min(float(peak_offset), 0.60),
            )
        room = edited_duration - timeline_at
        duration_sec = max(
            0.05,
            min(
                placement.max_duration_sec,
                float(probe.duration_sec),
                room,
            ),
        )
        end_sec = timeline_at + duration_sec
        entries.append(
            AssetEntry(
                asset_id=uid,
                stage="audio",
                kind="sfx",
                path=str(prepared),
                start_sec=float(timeline_at),
                end_sec=end_sec,
                duration_sec=duration_sec,
                provider=placement.provider,
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                source_url=_clean_source_url(placement.source_url),
                approved=placement.approved,
                meta={
                    "source_in_frame": 0,
                    "asset_duration_frames": _asset_frames(
                        float(probe.duration_sec),
                        profile,
                    ),
                    "sample_rate": probe.sample_rate,
                    "channels": probe.channels,
                    "gain_db": placement.gain_db,
                    "leading_silence_trimmed_sec": leading_trimmed,
                    "peak_offset_sec": peak_offset,
                    "fade_in_frames": _frames(
                        placement.fade_in_sec,
                        profile,
                    ),
                    "fade_out_frames": _frames(
                        placement.fade_out_sec,
                        profile,
                    ),
                },
            )
        )
        review_items.append(
            ReviewItem(
                asset_id=uid,
                kind="audio",
                local_path=str(prepared),
                start_sec=float(timeline_at),
                end_sec=end_sec,
                spoken_context=placement.reason,
                title=placement.title or uid,
                note=f"sfx gain={placement.gain_db}",
                creator=placement.creator,
                license=placement.license,
                license_version=placement.license_version,
                provider=placement.provider,
                source_url=_clean_source_url(placement.source_url),
            )
        )

    kdenlive_path, stage_path = resolve_target_kdenlive_path(
        output,
        job,
        project_name=project_name,
        stage="audio",
    )
    if project_name:
        stage_path = None
    manifest = StageManifest(
        stage="audio",
        base_video=job.base_video or job.source_video,
        assets=entries,
        kdenlive_path=str(kdenlive_path.resolve()),
        created_at_utc=datetime.now(UTC).isoformat(),
        meta={
            "dialogue_gain_db": dialogue_gain_db,
            "measured_lufs": measured_lufs,
            "true_peak_dbtp": true_peak_dbtp,
            "effective_lufs": effective_lufs,
            "target_reached": target_reached,
            "target_lufs": dialogue_target_lufs,
            "dialogue_mode": dialogue_mode_used,
            "dialogue_wav_path": dialogue_wav_path_str,
            "replay_spec": {
                "output_dir": str(output.resolve()),
                "music": [
                    item.model_dump(mode="json") for item in parsed_music
                ],
                "sfx": [
                    item.model_dump(mode="json") for item in parsed_sfx
                ],
                "max_sfx": len(parsed_sfx),
                "crossfade_sec": crossfade_sec,
                "voice_polish": voice_polish,
                "ducking_mode": ducking_mode,
                "normalize_dialogue": normalize_dialogue,
                "dialogue_target_lufs": dialogue_target_lufs,
                "dialogue_mode": dialogue_mode,
                "dialogue_gain_db_override": dialogue_gain_db_override,
                "generate_review_html": generate_review_html,
                "project_name": project_name,
            },
        },
    )
    manifest_path = (
        _layout_audio.manifests_dir / "audio.json"
        if _layout_audio is not None
        else output / "manifests" / "audio.json"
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

    review_path: Path | None = None
    if generate_review_html and review_items:
        review_path = build_review_html(
            output,
            review_items,
            output_name=(
                "_dados/revisao/review_audio.html"
                if uses_dados_layout(output, job)
                else "review_audio.html"
            ),
            title="vf-audio — Revisão de Áudio",
        )
    approved_count = sum(
        1 for placement in parsed_music if placement.approved
    ) + sum(1 for placement in parsed_sfx if placement.approved)
    try:
        record_stage_metric(
            output,
            "audio",
            time.perf_counter() - _apply_started,
            {
                "music_count": len(parsed_music),
                "sfx_count": len(parsed_sfx),
            },
        )
    except Exception as exc:  # noqa: BLE001 - reported in warnings
        warnings.append(f"run_metrics_failed: {type(exc).__name__}")
    return AudioApplyResult(
        output_dir=str(output.resolve()),
        kdenlive_path=str(kdenlive_path.resolve()),
        manifest_path=str(manifest_path.resolve()),
        review_html_path=(
            str(review_path.resolve()) if review_path is not None else ""
        ),
        job_state_path=str(job_path.resolve()),
        music_count=len(parsed_music),
        sfx_count=len(parsed_sfx),
        approved_count=approved_count,
        dialogue_gain_db=dialogue_gain_db,
        measured_lufs=measured_lufs,
        true_peak_dbtp=true_peak_dbtp,
        effective_lufs=effective_lufs,
        target_reached=target_reached,
        dialogue_mode_used=dialogue_mode_used,
        dialogue_wav_path=dialogue_wav_path_str,
        warnings=warnings,
        voice_polish=voice_polish,
        ducking_mode=ducking_mode,
    )


def _load_stage_manifest(
    job: JobState, job_path: Path, stage: str
) -> StageManifest | None:
    raw = (job.manifests or {}).get(stage)
    if not raw:
        return None
    manifest_path = _resolve_path(job_path.parent, raw)
    if not manifest_path.is_file():
        return None
    try:
        return read_json_model(manifest_path, StageManifest)
    except ValueError:
        return None


def _sfx_file_key(placement: SfxPlacement) -> str:
    if placement.local_path:
        return os.path.normcase(
            str(Path(placement.local_path).expanduser().resolve())
        )
    return f"candidate:{placement.candidate_id}"


def _remap_replay_sfx(
    spec_sfx: Sequence[SfxPlacement],
    fresh_cues: Sequence[Any],
) -> list[SfxPlacement]:
    """Remap replay SFX onto fresh cues, rotating files per category.

    The same-category candidate whose file differs from the last
    file used in that category is preferred, so the same sound is
    never repeated consecutively when an alternative exists.
    """
    unused = list(spec_sfx)
    remapped: list[SfxPlacement] = []
    last_file_by_category: dict[str, str] = {}
    for cue in fresh_cues:
        same_category = [
            item for item in unused if item.category == cue.category
        ]
        candidates = same_category or unused
        if not candidates:
            break
        last_file = last_file_by_category.get(cue.category)
        pick = next(
            (
                item
                for item in candidates
                if _sfx_file_key(item) != last_file
            ),
            candidates[0],
        )
        unused.remove(pick)
        last_file_by_category[cue.category] = _sfx_file_key(pick)
        remapped.append(
            pick.model_copy(
                update={
                    "at_sec": cue.start_sec,
                    "gain_db": cue.gain_db,
                    "category": cue.category,
                    "reason": cue.reason or pick.reason,
                }
            )
        )
    return remapped


def replay_audio_project(
    job_state_path: Path | str,
) -> AudioApplyResult:
    """Re-run audio apply from the stored ``replay_spec``.

    SFX placements are remapped onto fresh ``suggest_audio_cues``
    anchors computed from the *current* broll/motion manifests
    (same downloaded files, same category preferred, ``max_sfx``
    respected); music and voice parameters are replayed as-is.
    Raises ``ValueError("audio_replay_spec_missing")`` fail-closed
    when the audio manifest carries no spec.
    """
    job_path = Path(job_state_path).expanduser().resolve()
    job = read_json_model(job_path, JobState)
    manifest = _load_stage_manifest(job, job_path, "audio")
    spec = (manifest.meta or {}).get("replay_spec") if manifest else None
    if not isinstance(spec, dict) or not spec:
        raise ValueError("audio_replay_spec_missing")
    spec = dict(spec)
    output_dir = Path(str(spec.pop("output_dir", job_path.parent)))
    music_spec = spec.pop("music", [])
    sfx_spec = spec.pop("sfx", [])
    max_sfx = int(spec.pop("max_sfx", len(sfx_spec)) or 0)
    spec_sfx = [
        SfxPlacement.model_validate(item) for item in sfx_spec
    ]
    replay_sfx: list[SfxPlacement] = spec_sfx
    if spec_sfx:
        transcript = _load_transcript(job, job_path, None)
        cues = suggest_audio_cues(
            transcript,
            base_timeline=_load_base_timeline(job, job_path),
            broll_manifest=_load_stage_manifest(job, job_path, "broll"),
            motion_manifest=_load_stage_manifest(job, job_path, "motion"),
            max_sfx=max_sfx if max_sfx > 0 else len(spec_sfx),
        )
        fresh = [cue for cue in cues if cue.kind == "sfx"]
        if fresh:
            replay_sfx = _remap_replay_sfx(spec_sfx, fresh)
    return apply_audio_project(
        output_dir=output_dir,
        job_state_path=job_path,
        music=music_spec,
        sfx=replay_sfx,
        **spec,
    )


def render_audio_kdenlive(
    kdenlive_path: Path,
    output_mp4_path: Path | None = None,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render an audio .kdenlive to MP4 explicitly through melt."""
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

## File: vf-audio/src/vf_audio/providers.py
````python
"""Free music/SFX provider cascade with keyless fallbacks and WAV prep."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import time
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx
import numpy as np
from vf_core.approved_media import (
    ApprovedSourceMode,
    list_approved_media,
)
from vf_core.audio import normalize_loudness_2pass, read_wav_mono_float32
from vf_core.env import load_workspace_env
from vf_core.ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.progress import compute_task_timeout
from vf_core.video_cache import (
    is_shared_cache_disabled,
    resolve_shared_media_pool,
)
from vf_core.workspace import SearchCache, resolve_shared_cache_dir

from .cues import SFX_TAXONOMY
from .models import AudioCandidate, AudioKind, AudioProvider

USER_AGENT = (
    "VFStudio/2.0 (https://github.com/ticosanjr/vf-studio; "
    "contact@bernardes.ai) httpx"
)
HTTP_TIMEOUT_SEC = 20.0
MAX_SFX_DURATION_SEC = 45.0
SFX_MAX_SOURCE_DURATION_SEC = 3.5
SFX_TRIM_FALLBACK_MAX_SEC = 12.0
_SFX_REJECT_TERMS = (
    "laser",
    "alien",
    "horror",
    "scream",
    "monster",
    "siren",
    "alarm",
    "explosion",
    "gun",
    "laugh",
    "voice",
    "speech",
    "pack",
    "collection",
    "compilation",
    "loop",
    "ambience",
    "music",
    "song",
    "melody",
)
SFX_TRIM_MAX_SEC = 2.5
MIN_MUSIC_DURATION_SEC = 10.0
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS = (0.4, 1.2)
_VOCAL_BLOCKLIST = frozenset(
    {
        "vocal",
        "vocals",
        "vocalist",
        "lyrics",
        "lyric",
        "singing",
        "singer",
        "choir",
        "rap",
        "spoken",
        "voice",
        "acapella",
    }
)
_SFX_WEATHER_BLOCKLIST = ("wind", "snow", "rain", "storm", "sonification")
_WHOOSH_SYNONYMS = {
    "whoosh": ("swoosh", "swish"),
    "swoosh": ("whoosh", "swish"),
    "swish": ("whoosh", "swoosh"),
}
_SFX_SPEECH_BLOCKLIST = (
    "lingua libre",
    "ll-q",
    "pronunciation",
    "pronounced",
    "spoken",
    "speech",
    "voice",
    "vocal",
    "saying",
    "en-us-",
    "en-uk-",
    "fr-",
    "pt-",
    "es-",
    "de-",
)
AUDIO_EXTENSIONS = {".mp3", ".ogg", ".wav", ".flac", ".m4a"}
OPENVERSE_AUDIO_API = "https://api.openverse.org/v1/audio/"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"


def providers_status() -> dict[str, Any]:
    """Report optional API keys and keyless/local provider availability."""
    load_workspace_env()
    return {
        "freesound": {
            "configured": bool(os.environ.get("FREESOUND_API_KEY")),
            "requires_key": True,
        },
        "jamendo": {
            "configured": bool(os.environ.get("JAMENDO_CLIENT_ID")),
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
        "local": {
            "configured": True,
            "requires_key": False,
        },
        "archive": {
            "configured": True,
            "requires_key": False,
        },
        "coverr": {
            "configured": bool(os.environ.get("COVERR_API_KEY")),
            "requires_key": True,
        },
    }


def _classify_license(
    raw: object,
    *,
    allow_attribution: bool,
) -> tuple[str, bool, bool] | None:
    text = " ".join(str(raw or "").upper().split())
    if not text:
        return None
    if text == "LOCAL_CURATED":
        return ("local_curated", True, False)
    if (
        "/ZERO/" in text
        or "PUBLICDOMAIN" in text
        or "PUBLIC DOMAIN" in text
    ):
        label = "Public Domain" if "PUBLIC DOMAIN" in text else "CC0"
        return (label, True, False)
    if "NC" in text or "ND" in text:
        return None
    slug_match = re.search(r"/LICENSES/([A-Z0-9-]+)", text)
    if slug_match:
        slug = slug_match.group(1)
        if slug in {"BY", "BY-SA"}:
            if allow_attribution:
                return (f"CC-{slug}", True, True)
            return None
    if (
        text in {"CC0", "PDM"}
        or text.startswith("PUBLIC DOMAIN")
        or "CC0" in text
        or "CREATIVE COMMONS 0" in text
        or "CREATIVE COMMONS ZERO" in text
        or "CC PDM" in text
    ):
        label = "Public Domain" if "PUBLIC DOMAIN" in text else "CC0"
        return (label, True, False)
    if (
        "CC-BY-SA" in text
        or "CC BY-SA" in text
        or text == "BY-SA"
    ):
        if allow_attribution:
            return ("CC-BY-SA", True, True)
        return None
    if (
        "CC-BY" in text
        or "CC BY" in text
        or text == "BY"
    ):
        if allow_attribution:
            return ("CC-BY", True, True)
        return None
    return None


def _duration_acceptable(kind: AudioKind, duration_sec: float) -> bool:
    if kind == "music":
        return duration_sec >= MIN_MUSIC_DURATION_SEC
    if duration_sec <= 0:
        return True
    return duration_sec <= MAX_SFX_DURATION_SEC


def _is_speech_blocked(
    *fields: str,
) -> bool:
    folded = " ".join(str(field or "") for field in fields).casefold()
    if not folded.strip():
        return False
    return any(term in folded for term in _SFX_SPEECH_BLOCKLIST)


def _is_rejected_sfx(*fields: str) -> bool:
    folded = " ".join(str(field or "") for field in fields).casefold()
    if not folded.strip():
        return False
    return any(term in folded for term in _SFX_REJECT_TERMS)


def _online_candidate(
    *,
    candidate_id: str,
    kind: AudioKind,
    provider: AudioProvider,
    title: str,
    raw_license: object,
    source_url: str,
    download_url: str,
    duration_sec: float,
    sample_rate: int,
    channels: int,
    query: str,
    allow_attribution: bool,
    creator: str = "",
    license_version: str = "",
) -> AudioCandidate | None:
    classified = _classify_license(
        raw_license,
        allow_attribution=allow_attribution,
    )
    if classified is None:
        return None
    if not _duration_acceptable(kind, duration_sec):
        return None
    if kind == "sfx" and _is_speech_blocked(
        title,
        source_url,
        download_url,
        creator,
    ):
        return None
    license_label, license_safe, attribution = classified
    return AudioCandidate(
        candidate_id=candidate_id,
        kind=kind,
        provider=provider,
        title=title,
        creator=creator,
        license=license_label,
        license_version=license_version,
        license_safe=license_safe,
        attribution_required=attribution,
        source_url=_clean_source_url(source_url),
        download_url=download_url,
        duration_sec=max(0.0, duration_sec),
        sample_rate=max(0, sample_rate),
        channels=max(0, channels),
        query=query,
    )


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


def _clean_source_url(value: object) -> str:
    text = str(value or "").strip()
    if not text or "..." in text:
        return ""
    if any(character.isspace() for character in text):
        return ""
    if not text.startswith(("http://", "https://")):
        return ""
    return text


def _license_version_from_text(raw: object) -> str:
    match = re.search(r"(\d+\.\d+)", str(raw or ""))
    return match.group(1) if match else ""


def _clean_creator(raw: object) -> str:
    if isinstance(raw, (list, tuple)):
        raw = ", ".join(str(item) for item in raw if str(item).strip())
    text = re.sub(r"<[^>]+>", " ", str(raw or ""))
    text = " ".join(html.unescape(text).split())
    return text or "Unknown"


def _is_vocal_title(title: str) -> bool:
    folded = unicodedata.normalize("NFKD", title.casefold())
    folded = "".join(
        character
        for character in folded
        if not unicodedata.combining(character)
    )
    tokens = set(re.findall(r"[a-z0-9]+", folded))
    if tokens & _VOCAL_BLOCKLIST:
        return True
    return any(
        phrase in folded
        for phrase in ("hip hop vocal", "feat.", "ft.", "feat ", "ft ")
    )


def _safe_stem(value: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-_")
    return (stem or "audio")[:60]


def _freesound_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    key = os.environ.get("FREESOUND_API_KEY", "")
    if not key:
        return []
    payload = _get_json(
        client,
        "https://freesound.org/apiv2/search/text/",
        params={
            "query": query,
            "token": key,
            "page_size": max(1, limit),
            "fields": "id,name,duration,license,previews,url,username",
        },
    )
    candidates: list[AudioCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        previews = item.get("previews") or {}
        download_url = previews.get("preview-hq-mp3")
        if not download_url:
            continue
        candidate = _online_candidate(
            candidate_id=f"freesound-{item.get('id')}",
            kind=kind,
            provider="freesound",
            title=str(item.get("name") or query),
            raw_license=item.get("license"),
            source_url=str(item.get("url") or ""),
            download_url=str(download_url),
            duration_sec=float(item.get("duration") or 0.0),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(item.get("username")),
            license_version=_license_version_from_text(
                item.get("license")
            ),
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _jamendo_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    client_id = os.environ.get("JAMENDO_CLIENT_ID", "")
    if not client_id:
        return []
    payload = _get_json(
        client,
        "https://api.jamendo.com/v3.0/tracks/",
        params={
            "client_id": client_id,
            "format": "json",
            "limit": max(1, limit),
            "search": query,
            "audioformat": "mp32",
        },
    )
    candidates: list[AudioCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        allowed = item.get("audiodownload_allowed")
        if allowed in {True, "true", "1"} and item.get("audiodownload"):
            download_url = str(item["audiodownload"])
        else:
            download_url = str(item.get("audio") or "")
        if not download_url:
            continue
        raw_license = (
            item.get("license")
            or item.get("license_ccurl")
            or item.get("license_cc_url")
            or ""
        )
        candidate = _online_candidate(
            candidate_id=f"jamendo-{item.get('id')}",
            kind=kind,
            provider="jamendo",
            title=str(item.get("name") or query),
            raw_license=raw_license,
            source_url=str(item.get("shareurl") or item.get("url") or ""),
            download_url=download_url,
            duration_sec=float(item.get("duration") or 0.0),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(
                item.get("artist_displayname")
                or item.get("artist_name")
            ),
            license_version=_license_version_from_text(raw_license),
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _openverse_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    payload = _get_json(
        client,
        OPENVERSE_AUDIO_API,
        params={"q": query, "page_size": max(1, limit)},
    )
    candidates: list[AudioCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        download_url = item.get("url")
        if not download_url:
            continue
        candidate = _online_candidate(
            candidate_id=f"openverse-{item.get('id')}",
            kind=kind,
            provider="openverse",
            title=str(item.get("title") or query),
            raw_license=item.get("license"),
            source_url=str(item.get("foreign_landing_url") or ""),
            download_url=str(download_url),
            duration_sec=float(item.get("duration") or 0.0),
            sample_rate=int(item.get("sample_rate") or 0),
            channels=int(item.get("channels") or 0),
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(item.get("creator")),
            license_version=str(
                item.get("license_version")
                or _license_version_from_text(item.get("license"))
                or ""
            ),
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _wikimedia_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    payload = _get_json(
        client,
        WIKIMEDIA_API,
        params={
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": 6,
            "gsrsearch": f"{query} filetype:audio",
            "gsrlimit": max(1, limit),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iilimit": 1,
        },
    )
    pages = (payload.get("query") or {}).get("pages") or {}
    candidates: list[AudioCandidate] = []
    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "")
        download_url = info.get("url")
        if not mime.startswith("audio/") or not download_url:
            continue
        metadata = info.get("extmetadata") or {}
        raw_license = (
            metadata.get("LicenseShortName") or {}
        ).get("value")
        candidate = _online_candidate(
            candidate_id=f"wikimedia-{page.get('pageid')}",
            kind=kind,
            provider="wikimedia",
            title=str(page.get("title") or query),
            raw_license=raw_license,
            source_url=str(info.get("descriptionurl") or ""),
            download_url=str(download_url),
            duration_sec=float(info.get("duration") or 0.0),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(
                (metadata.get("Artist") or {}).get("value")
                or (metadata.get("Credit") or {}).get("value")
            ),
            license_version=_license_version_from_text(raw_license),
        )
        if candidate is not None:
            candidates.append(candidate)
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


def _archive_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    payload = _get_json(
        client,
        "https://archive.org/advancedsearch.php",
        params={
            "q": f"{query} AND mediatype:audio",
            "fl[]": ["identifier", "title", "license", "duration"],
            "rows": max(1, limit),
            "page": "1",
            "output": "json",
        },
    )
    docs = ((payload.get("response") or {}).get("docs") or [])[:limit]
    candidates: list[AudioCandidate] = []
    for doc in docs:
        identifier = str(doc.get("identifier") or "")
        if not identifier:
            continue
        metadata_payload = _get_json(
            client,
            f"https://archive.org/metadata/{quote(identifier, safe='')}",
        )
        metadata = metadata_payload.get("metadata") or {}
        files = metadata_payload.get("files") or []
        audio_files = [
            entry
            for entry in files
            if str(entry.get("name") or "")
            .lower()
            .rsplit(".", 1)[-1]
            in {"mp3", "ogg", "wav", "flac", "m4a"}
        ]
        if not audio_files:
            continue

        def _size(entry: dict[str, Any]) -> int:
            try:
                return int(entry.get("size") or 0)
            except (TypeError, ValueError):
                return 0

        mp3_files = [
            entry
            for entry in audio_files
            if str(entry.get("name") or "").lower().endswith(".mp3")
        ]
        pool = mp3_files or audio_files
        chosen = max(pool, key=_size)
        filename = str(chosen.get("name") or "")
        if not filename:
            continue
        download_url = (
            "https://archive.org/download/"
            f"{quote(identifier, safe='')}/{quote(filename, safe='')}"
        )
        raw_license = (
            metadata.get("license") or doc.get("license") or ""
        )
        duration_sec = _parse_ia_duration(
            metadata.get("duration") or doc.get("duration")
        )
        candidate = _online_candidate(
            candidate_id=f"archive-{identifier}",
            kind=kind,
            provider="archive",
            title=str(
                metadata.get("title") or doc.get("title") or query
            ),
            raw_license=raw_license,
            creator=_clean_creator(
                metadata.get("creator") or doc.get("creator")
            ),
            license_version=_license_version_from_text(raw_license),
            source_url=(
                f"https://archive.org/details/{quote(identifier, safe='')}"
            ),
            download_url=download_url,
            duration_sec=duration_sec,
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _local_candidates(
    query: str,
    kind: AudioKind,
    limit: int,
    local_audio_dir: Path | str | None,
) -> list[AudioCandidate]:
    if not local_audio_dir:
        return []
    root = Path(local_audio_dir).expanduser()
    if not root.is_dir():
        return []
    collected: list[AudioCandidate] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        parent_name = path.parent.name.casefold()
        if parent_name in {"music", "sfx"} and parent_name != kind:
            continue
        try:
            probe = probe_media(path)
        except CoreMediaError:
            continue
        if not probe.has_audio or probe.duration_sec <= 0:
            continue
        if not _duration_acceptable(kind, probe.duration_sec):
            continue
        if kind == "sfx" and _is_speech_blocked(
            path.name,
            str(path),
        ):
            continue
        collected.append(
            AudioCandidate(
                candidate_id=_safe_stem(f"local-{path.stem}"),
                kind=kind,
                provider="local",
                title=path.stem,
                license="local_curated",
                license_safe=True,
                attribution_required=False,
                source_url=str(path.resolve()),
                download_url=str(path.resolve()),
                local_path=str(path.resolve()),
                duration_sec=probe.duration_sec,
                sample_rate=probe.sample_rate,
                channels=probe.channels,
                query=query,
            )
        )
    tokens = [
        token.casefold()
        for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
        if len(token) >= 2 or token.isdigit()
    ]
    matching = [
        candidate
        for candidate in collected
        if any(
            token in Path(candidate.local_path).stem.casefold()
            for token in tokens
        )
    ]
    pool = matching if matching else collected
    return pool[:limit]


def _convert_to_wav(
    source: Path,
    dest: Path,
    *,
    timeout: float = 180.0,
) -> None:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=float(timeout),
        stage="vf_audio_prepare_wav",
    )


def _first_burst_onset_sec(
    audio: np.ndarray,
    sample_rate: int,
) -> float | None:
    """First 10 ms frame ≥ noise floor (10th pct) + 12 dB, in seconds."""
    if audio.size == 0 or sample_rate <= 0:
        return None
    frame = max(1, int(round(sample_rate * 0.010)))
    usable = (audio.size // frame) * frame
    if usable <= 0:
        return None
    frames = audio[:usable].astype(np.float64).reshape(-1, frame)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -80.0)
    floor_db = float(np.percentile(db, 10))
    hits = np.flatnonzero(db >= floor_db + 12.0)
    if hits.size == 0:
        return None
    return float(hits[0]) * frame / float(sample_rate)


def _trim_sfx_burst(
    source_wav: Path,
    dest_wav: Path,
    *,
    trim_sfx_max_sec: float = SFX_TRIM_MAX_SEC,
    timeout: float = 120.0,
) -> None:
    """Cut the first burst ([onset−0,05, onset+trim]) with 0,08 s fade-out."""
    audio, sample_rate = read_wav_mono_float32(source_wav)
    onset = _first_burst_onset_sec(audio, sample_rate)
    if onset is None:
        raise ValueError("sfx_pure_silence")
    start_sec = max(0.0, onset - 0.05)
    end_sec = onset + float(trim_sfx_max_sec)
    duration_sec = max(0.05, end_sec - start_sec)
    fade_start = max(0.0, duration_sec - 0.08)
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{start_sec:.6f}",
            "-i",
            str(source_wav),
            "-t",
            f"{duration_sec:.6f}",
            "-vn",
            "-af",
            f"afade=t=out:st={fade_start:.6f}:d=0.080000",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest_wav),
        ],
        timeout=float(timeout),
        stage="vf_audio_sfx_trim",
    )


def prepare_audio_wav(
    source_path: Path,
    dest_wav_path: Path,
    *,
    target_lufs: float | None = None,
    kind: AudioKind | None = None,
    trim_sfx_max_sec: float = SFX_TRIM_MAX_SEC,
    timeout_sec: float | None = None,
) -> tuple[Path, MediaProbe]:
    """Convert valid audio to atomic PCM16 48 kHz stereo WAV.

    Long SFX (15–45 s) with ``kind="sfx"`` are trimmed to the first
    RMS burst (≤ ``trim_sfx_max_sec``); pure-silence SFX are rejected.
    """
    source = Path(source_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError("audio_asset_missing")
    dest = Path(dest_wav_path).expanduser()
    if dest.suffix.lower() != ".wav":
        dest = dest.with_suffix(".wav")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if timeout_sec is None:
        try:
            source_duration = float(probe_media(source).duration_sec)
        except CoreMediaError:
            source_duration = 60.0
        timeout_sec = compute_task_timeout(
            source_duration,
            base_sec=120.0,
            per_unit_sec=1.0,
            max_sec=600.0,
        )
    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.wav"
    )
    try:
        if target_lufs is not None:
            intermediate = dest.with_name(
                f"{dest.stem}.norm.{uuid4().hex}.wav"
            )
            try:
                normalize_loudness_2pass(
                    source,
                    intermediate,
                    target_lufs=float(target_lufs),
                    true_peak_dbtp=-1.5,
                    sample_rate=48000,
                )
                _convert_to_wav(
                    intermediate,
                    temporary,
                    timeout=float(timeout_sec),
                )
            finally:
                intermediate.unlink(missing_ok=True)
        else:
            _convert_to_wav(
                source,
                temporary,
                timeout=float(timeout_sec),
            )
        probe = probe_media(temporary)
        if not probe.has_audio or probe.duration_sec <= 0:
            raise ValueError("invalid_audio_asset")
        if (
            kind == "sfx"
            and 15.0 < probe.duration_sec <= MAX_SFX_DURATION_SEC
        ):
            trimmed = dest.with_name(
                f"{dest.stem}.trim.{uuid4().hex}.wav"
            )
            try:
                _trim_sfx_burst(
                    temporary,
                    trimmed,
                    trim_sfx_max_sec=float(trim_sfx_max_sec),
                    timeout=float(timeout_sec),
                )
                trimmed.replace(temporary)
            finally:
                trimmed.unlink(missing_ok=True)
        temporary.replace(dest)
        return dest.resolve(), probe_media(dest)
    except CoreMediaError as exc:
        raise ValueError("invalid_audio_asset") from exc
    finally:
        temporary.unlink(missing_ok=True)


def _audio_suffix(url: str) -> str:
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    return suffix if suffix in AUDIO_EXTENSIONS else ".mp3"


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
        return resolve_shared_media_pool("audio")
    return (
        resolve_shared_cache_dir(output_dir, shared_cache_dir)
        / "downloads"
    )


def _cached_download(
    downloads_dir: Path | None,
    safe_id: str,
) -> Path | None:
    """First non-empty cached download for ``safe_id``, if any."""
    if downloads_dir is None or not downloads_dir.is_dir():
        return None
    for candidate in sorted(downloads_dir.glob(f"{safe_id}.*")):
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            continue
    return None


def _store_in_download_cache(
    downloads_dir: Path | None,
    safe_id: str,
    prepared_wav: Path,
) -> None:
    if downloads_dir is None:
        return
    downloads_dir.mkdir(parents=True, exist_ok=True)
    dest = downloads_dir / f"{safe_id}.wav"
    temporary = downloads_dir / f".{safe_id}.{uuid4().hex}.tmp"
    try:
        shutil.copyfile(prepared_wav, temporary)
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)

def _download_prepared(
    candidate: AudioCandidate,
    output_dir: Path,
    client: httpx.Client,
    *,
    downloads_dir: Path | None = None,
) -> AudioCandidate:
    pool_dir = Path(output_dir) / "audio_pool"
    pool_dir.mkdir(parents=True, exist_ok=True)
    stem = _safe_stem(candidate.candidate_id)
    dest = pool_dir / f"{stem}.wav"
    cached = _cached_download(downloads_dir, stem)
    if cached is not None:
        try:
            shutil.copyfile(cached, dest)
            probe = probe_media(dest)
        except (OSError, CoreMediaError):
            dest.unlink(missing_ok=True)
        else:
            if (
                candidate.kind == "sfx"
                and probe.duration_sec > MAX_SFX_DURATION_SEC
            ):
                dest.unlink(missing_ok=True)
            elif (
                candidate.kind == "music"
                and probe.duration_sec < MIN_MUSIC_DURATION_SEC
            ):
                dest.unlink(missing_ok=True)
            else:
                return candidate.model_copy(
                    update={
                        "local_path": str(dest.resolve()),
                        "duration_sec": probe.duration_sec,
                        "sample_rate": probe.sample_rate,
                        "channels": probe.channels,
                    }
                )
    raw_temp = pool_dir / (
        f".{stem}.tmp.{uuid4().hex}{_audio_suffix(candidate.download_url)}"
    )
    download_timeout = compute_task_timeout(
        1,
        base_sec=30.0,
        per_unit_sec=30.0,
        max_sec=120.0,
    )
    try:
        response = _request_with_retry(
            client,
            candidate.download_url,
            timeout=download_timeout,
        )
        response.raise_for_status()
        raw_temp.write_bytes(response.content)
        _prepared, probe = prepare_audio_wav(
            raw_temp,
            dest,
            kind=candidate.kind,
        )
        if (
            candidate.kind == "music"
            and probe.duration_sec < MIN_MUSIC_DURATION_SEC
        ):
            raise ValueError("asset_below_min_duration")
        if (
            candidate.kind == "sfx"
            and probe.duration_sec > MAX_SFX_DURATION_SEC
        ):
            raise ValueError("asset_above_max_duration")
        validated = candidate.model_copy(
            update={
                "local_path": str(dest.resolve()),
                "duration_sec": probe.duration_sec,
                "sample_rate": probe.sample_rate,
                "channels": probe.channels,
            }
        )
        _store_in_download_cache(downloads_dir, stem, dest)
        return validated
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    finally:
        raw_temp.unlink(missing_ok=True)


_VOCAL_TERMS = _VOCAL_BLOCKLIST


_COVERR_MUSIC_UNAVAILABLE = False


def _set_coverr_music_unavailable() -> None:
    global _COVERR_MUSIC_UNAVAILABLE
    _COVERR_MUSIC_UNAVAILABLE = True


def _coverr_music_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    allow_attribution: bool,
    allow_vocals: bool = False,
) -> list[AudioCandidate]:
    key = os.environ.get("COVERR_API_KEY", "")
    if not key:
        return []
    payload = _get_json(
        client,
        "https://coverr.co/api/music",
        params={"query": query, "page_size": max(1, limit)},
        headers={"Authorization": f"Bearer {key}"},
    )
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = (
            payload.get("music")
            or payload.get("tracks")
            or payload.get("results")
            or payload.get("hits")
            or []
        )
    else:
        items = []
    candidates: list[AudioCandidate] = []
    for item in list(items)[:limit]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or query)
        tags = item.get("tags") or []
        tag_text = (
            " ".join(str(tag) for tag in tags)
            if isinstance(tags, list)
            else str(tags)
        )
        description = str(item.get("description") or "")
        if not allow_vocals and _is_vocal_title(
            f"{title} {tag_text} {description}"
        ):
            continue
        download_url = ""
        for field in (
            "download_url",
            "audio_url",
            "mp3_url",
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
        raw_license = item.get("license") or "CC0"
        candidate = _online_candidate(
            candidate_id=f"coverr-{item.get('id')}",
            kind="music",
            provider="coverr",
            title=title,
            raw_license=raw_license,
            source_url=str(
                item.get("page_url") or item.get("url") or ""
            ),
            download_url=download_url,
            duration_sec=_parse_ia_duration(item.get("duration")),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(creator_raw or "Coverr"),
            license_version=_license_version_from_text(raw_license),
        )
        if candidate is None:
            continue
        candidates.append(
            candidate.model_copy(
                update={
                    "license": "Coverr",
                    "attribution_required": True,
                }
            )
        )
    return candidates


def _search_coverr_music(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    allow_attribution: bool,
    allow_vocals: bool = False,
) -> list[AudioCandidate]:
    try:
        return _coverr_music_candidates(
            client,
            query,
            limit,
            allow_attribution=allow_attribution,
            allow_vocals=allow_vocals,
        )
    except httpx.HTTPStatusError as exc:
        status = (
            exc.response.status_code
            if exc.response is not None
            else 0
        )
        if status in {404, 410}:
            _set_coverr_music_unavailable()
        raise


def _provider_order(
    kind: AudioKind,
    providers: Sequence[str] | None,
    *,
    prefer_local: bool,
) -> list[str]:
    if kind == "sfx":
        default = [
            "local",
            "freesound",
            "openverse",
            "wikimedia",
            "archive",
        ]
        if not prefer_local:
            default = [
                "freesound",
                "openverse",
                "wikimedia",
                "archive",
                "local",
            ]
    else:
        default = [
            "freesound",
            "jamendo",
            "coverr",
            "openverse",
            "wikimedia",
            "archive",
            "local",
        ]
        if prefer_local:
            default = ["local", *default]
    if providers is None:
        return default
    ordered: list[str] = []
    for name in providers:
        if name in default and name not in ordered:
            ordered.append(name)
    return ordered


def _persist_audio_catalog(
    output_dir: Path,
    candidates: Sequence[AudioCandidate],
) -> None:
    catalog_path = Path(output_dir) / "audio_catalog.json"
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
        catalog[candidate.candidate_id] = {
            "candidate_id": candidate.candidate_id,
            "local_path": candidate.local_path,
            "kind": candidate.kind,
            "provider": candidate.provider,
            "title": candidate.title,
            "creator": candidate.creator,
            "license": candidate.license,
            "license_version": candidate.license_version,
            "license_safe": candidate.license_safe,
            "attribution_required": candidate.attribution_required,
            "source_url": candidate.source_url,
            "download_url": candidate.download_url,
            "duration_sec": candidate.duration_sec,
            "needs_peak_trim": bool(
                candidate.kind == "sfx"
                and candidate.duration_sec > SFX_MAX_SOURCE_DURATION_SEC
            ),
            "sample_rate": candidate.sample_rate,
            "channels": candidate.channels,
        }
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


def _norm(value: str) -> str:
    return value.casefold()


_AUDIO_POOL_DELETION_EXTENSIONS = frozenset(
    {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"}
)


def cleanup_unused_audio_pool(output_dir: Path) -> dict[str, Any]:
    """Delete unreferenced audio files from ``audio_pool/``.

    Fails closed when ``manifests/audio.json`` is missing. Only audio
    extensions are ever considered for deletion; JSON/HTML/TXT
    metadata (``progress*.json``, catalogs, reports) is never touched.
    """
    output = Path(output_dir)
    manifest_path = next(
        (
            candidate
            for candidate in (
                output / "_dados" / "manifests" / "audio.json",
                output / "manifests" / "audio.json",
            )
            if candidate.is_file()
        ),
        output / "manifests" / "audio.json",
    )
    if not manifest_path.is_file():
        raise FileNotFoundError("audio_manifest_missing")
    payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    referenced_paths: set[str] = set()
    referenced_names: set[str] = set()

    def _add_reference(raw: object) -> None:
        if not isinstance(raw, str) or not raw:
            return
        resolved = Path(raw).expanduser()
        if not resolved.is_absolute():
            resolved = output / resolved
        referenced_paths.add(_norm(str(resolved.resolve())))
        referenced_names.add(_norm(Path(raw).name))

    assets = payload.get("assets") if isinstance(payload, dict) else None
    if isinstance(assets, list):
        for asset in assets:
            if isinstance(asset, dict):
                _add_reference(asset.get("path"))
    from vf_core.workspace import collect_referenced_media_paths

    _shared_paths, _shared_names = collect_referenced_media_paths(
        output
    )
    referenced_paths |= {_norm(p) for p in _shared_paths}
    referenced_names |= {_norm(n) for n in _shared_names}
    meta = payload.get("meta") if isinstance(payload, dict) else None
    if isinstance(meta, dict):
        _add_reference(meta.get("dialogue_wav_path"))
    pool_dir = output / "audio_pool"
    removed: list[str] = []
    _pool_dirs = [pool_dir, output / "_dados" / "assets" / "audio"]
    for _pool in _pool_dirs:
        if not _pool.is_dir():
            continue
        for candidate in sorted(_pool.iterdir()):
            if not candidate.is_file():
                continue
            if (
                candidate.suffix.casefold()
                not in _AUDIO_POOL_DELETION_EXTENSIONS
            ):
                continue
            if candidate.name == "audio_catalog.json":
                continue
            if _norm(str(candidate.resolve())) in referenced_paths:
                continue
            if _norm(candidate.name) in referenced_names:
                continue
            candidate.unlink()
            removed.append(candidate.name)
    return {
        "ok": True,
        "pool_dir": str(pool_dir.resolve()),
        "removed": removed,
        "removed_count": len(removed),
        "retention_reason": (
            "pool_originals_removed_processed_assets_kept"
        ),
    }


def _approved_audio_candidates(
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    approved_dir: str | Path | None,
    search_from: Path,
) -> list[AudioCandidate]:
    """Ranked candidates from the approved-media folder."""
    files = list_approved_media(
        kind,
        explicit_dir=approved_dir,
        search_from=search_from,
    )
    tokens = [
        token.casefold()
        for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
        if len(token) >= 2 or token.isdigit()
    ]

    def _score(path: Path) -> int:
        haystack = f"{path.parent.name} {path.stem}".casefold()
        return sum(1 for token in tokens if token in haystack)

    ranked = sorted(files, key=lambda p: (-_score(p), str(p)))
    candidates: list[AudioCandidate] = []
    for path in ranked:
        if len(candidates) >= limit:
            break
        try:
            probe = probe_media(path)
        except CoreMediaError:
            continue
        if not probe.has_audio or probe.duration_sec <= 0:
            continue
        if kind == "sfx" and _is_speech_blocked(
            path.name, str(path)
        ):
            continue
        suffix_hash = hashlib.sha1(
            str(path.resolve()).encode("utf-8")
        ).hexdigest()[:6]
        candidates.append(
            AudioCandidate(
                candidate_id=_safe_stem(
                    f"approved-{path.stem}-{suffix_hash}"
                ),
                kind=kind,
                provider="approved",
                title=path.stem,
                creator="Unknown",
                license="local_curated",
                license_safe=True,
                attribution_required=False,
                source_url=str(path.resolve()),
                download_url=str(path.resolve()),
                local_path=str(path.resolve()),
                duration_sec=probe.duration_sec,
                sample_rate=probe.sample_rate,
                channels=probe.channels,
                query=query,
            )
        )
    return candidates


def search_audio(
    query: str,
    output_dir: Path,
    *,
    kind: AudioKind = "music",
    limit: int = 5,
    local_audio_dir: Path | str | None = None,
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str | Path | None = None,
    source_mode: ApprovedSourceMode = "auto",
    approved_dir: str | Path | None = None,
    persist_catalog: bool = True,
    client: httpx.Client | None = None,
) -> tuple[list[AudioCandidate], list[str]]:
    """Cascade free providers, download valid audio and return warnings."""
    load_workspace_env()
    query = query.strip()
    if not query:
        raise ValueError("missing_audio_query")
    if kind not in {"music", "sfx"}:
        raise ValueError("invalid_kind")
    if limit <= 0:
        return [], []
    resolved_min_duration = (
        float(min_duration_sec)
        if min_duration_sec is not None
        else (60.0 if kind == "music" else 0.0)
    )
    sfx_max_duration = (
        float(max_duration_sec)
        if max_duration_sec is not None
        else SFX_MAX_SOURCE_DURATION_SEC
    )
    order = _provider_order(
        kind,
        providers,
        prefer_local=prefer_local,
    )
    if (
        kind == "music"
        and providers is not None
        and any(
            name in order for name in ("freesound", "jamendo", "coverr")
        )
    ):
        for _keyless in ("wikimedia", "archive"):
            if _keyless not in order:
                order.append(_keyless)
    output = Path(output_dir)
    results: list[AudioCandidate] = []
    warnings: list[str] = []
    if source_mode != "online_only":
        _approved = _approved_audio_candidates(
            query,
            kind,
            limit,
            approved_dir=approved_dir,
            search_from=output,
        )
        if _approved:
            results = _approved[:limit]
            if persist_catalog:
                _persist_audio_catalog(output, results)
            return results, warnings
        if source_mode == "approved_only":
            warnings.append("approved_audio_dir_empty")
            return [], warnings
    if kind == "sfx" and providers and "coverr" in providers:
        warnings.append("coverr_supports_music_only")
    cache = (
        SearchCache(
            resolve_shared_cache_dir(output, shared_cache_dir),
            ttl_sec=86400.0,
        )
        if use_cache
        else None
    )
    sfx_long_filtered = {"value": False}
    deferred_sfx: list[tuple[str, AudioCandidate, str]] = []
    cache_key = "|".join(
        [
            kind,
            ",".join(providers or []),
            f"attr={allow_attribution}",
            f"vocals={allow_vocals}",
            f"prefer={prefer_local}",
            f"limit={limit}",
            f"local={local_audio_dir}",
            f"mindur={resolved_min_duration}",
            f"maxdur={sfx_max_duration if kind == 'sfx' else '' }",
            f"mode={source_mode}",
            query,
        ]
    )
    if cache is not None:
        cached_items = cache.get("audio", cache_key)
        if cached_items is not None:
            restored: list[AudioCandidate] = []
            cache_valid = True
            for raw_item in cached_items:
                try:
                    restored_candidate = (
                        AudioCandidate.model_validate(raw_item)
                    )
                except Exception:  # noqa: BLE001 - stale cache refetches
                    cache_valid = False
                    break
                if not restored_candidate.local_path or not Path(
                    restored_candidate.local_path
                ).is_file():
                    cache_valid = False
                    break
                restored.append(restored_candidate)
            if cache_valid and restored:
                if persist_catalog:
                    _persist_audio_catalog(output, restored[:limit])
                return restored[:limit], []

    def collect(effective_query: str, client: httpx.Client) -> None:
        provider_query = effective_query
        if (
            kind == "music"
            and not allow_vocals
            and "instrumental" not in effective_query.casefold()
        ):
            provider_query = f"{effective_query} instrumental"
        for provider in order:
            if len(results) >= limit:
                break
            remaining = limit - len(results)
            try:
                if provider == "local":
                    candidates = _local_candidates(
                        effective_query,
                        kind,
                        remaining,
                        local_audio_dir,
                    )
                elif provider == "freesound":
                    candidates = _freesound_candidates(
                        client,
                        provider_query,
                        kind,
                        remaining,
                        allow_attribution=allow_attribution,
                    )
                elif provider == "coverr":
                    if _COVERR_MUSIC_UNAVAILABLE:
                        candidates = []
                    else:
                        try:
                            candidates = _search_coverr_music(
                                client,
                                provider_query,
                                remaining,
                                allow_attribution=allow_attribution,
                                allow_vocals=allow_vocals,
                            )
                        except httpx.HTTPStatusError as exc:
                            status = (
                                exc.response.status_code
                                if exc.response is not None
                                else 0
                            )
                            if status in {401, 403}:
                                warnings.append("coverr_auth_error")
                                candidates = []
                            elif status in {404, 410}:
                                _set_coverr_music_unavailable()
                                warnings.append(
                                    "coverr_music_endpoint_unavailable"
                                )
                                candidates = []
                            else:
                                raise
                elif provider == "jamendo":
                    candidates = _jamendo_candidates(
                        client,
                        provider_query,
                        kind,
                        remaining,
                        allow_attribution=allow_attribution,
                    )
                elif provider == "openverse":
                    candidates = _openverse_candidates(
                        client,
                        provider_query,
                        kind,
                        remaining,
                        allow_attribution=allow_attribution,
                    )
                elif provider == "archive":
                    candidates = _archive_candidates(
                        client,
                        provider_query,
                        kind,
                        remaining,
                        allow_attribution=allow_attribution,
                    )
                else:
                    candidates = _wikimedia_candidates(
                        client,
                        provider_query,
                        kind,
                        remaining,
                        allow_attribution=allow_attribution,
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
                continue
            for candidate in candidates:
                if len(results) >= limit:
                    break
                if (
                    kind == "music"
                    and not allow_vocals
                    and _is_vocal_title(candidate.title)
                ):
                    continue
                if kind == "sfx" and _is_rejected_sfx(
                    candidate.title,
                    candidate.source_url,
                    candidate.download_url,
                    candidate.creator,
                    candidate.local_path,
                ):
                    continue
                if (
                    kind == "sfx"
                    and candidate.duration_sec > sfx_max_duration
                    and candidate.duration_sec > 0
                ):
                    if (
                        candidate.duration_sec
                        <= SFX_TRIM_FALLBACK_MAX_SEC
                    ):
                        deferred_sfx.append(
                            (provider, candidate, effective_query)
                        )
                    else:
                        sfx_long_filtered["value"] = True
                    continue
                if kind == "sfx" and _is_speech_blocked(
                    candidate.title,
                    candidate.source_url,
                    candidate.download_url,
                    candidate.creator,
                    candidate.local_path,
                ):
                    continue
                if kind == "sfx" and any(
                    family in effective_query.casefold()
                    for family in _WHOOSH_SYNONYMS
                ) and any(
                    term in candidate.title.casefold()
                    for term in _SFX_WEATHER_BLOCKLIST
                ):
                    continue
                if provider == "local":
                    results.append(candidate)
                    continue
                try:
                    validated = _download_prepared(
                        candidate,
                        output,
                        client,
                        downloads_dir=_shared_downloads_dir(
                            output, shared_cache_dir
                        ),
                    )
                except (
                    httpx.HTTPError,
                    OSError,
                    ValueError,
                ) as exc:
                    warnings.append(
                        f"{provider}: {type(exc).__name__}: {exc}"
                    )
                    continue
                if (
                    kind == "sfx"
                    and validated.duration_sec > sfx_max_duration
                    and validated.duration_sec
                    > SFX_TRIM_FALLBACK_MAX_SEC
                ):
                    sfx_long_filtered["value"] = True
                    Path(validated.local_path).unlink(missing_ok=True)
                    continue
                if validated.query != effective_query:
                    validated = validated.model_copy(
                        update={"query": effective_query}
                    )
                results.append(validated)

    from contextlib import nullcontext

    client_ctx = (
        nullcontext(client)
        if client is not None
        else _build_client(transport)
    )
    with client_ctx as active_client:
        collect(query, active_client)
        if kind == "sfx" and not results:
            tokens = [
                token
                for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
                if len(token) >= 2 or token.isdigit()
            ]
            known = {
                token
                for token in tokens
                if token.casefold()
                in {"whoosh", "click", "pop", "bell", "chime"}
            }
            fallback_tokens = list(known) or tokens[:1]
            family_token = next(
                (
                    token
                    for token in tokens
                    if token.casefold() in _WHOOSH_SYNONYMS
                ),
                None,
            )
            if family_token is not None:
                for synonym in _WHOOSH_SYNONYMS[
                    family_token.casefold()
                ]:
                    if synonym.casefold() not in {
                        item.casefold() for item in fallback_tokens
                    }:
                        fallback_tokens.append(synonym)
            for token in fallback_tokens:
                if token.casefold() == query.casefold():
                    continue
                before = len(results)
                collect(token, active_client)
                for index in range(before, len(results)):
                    results[index] = results[index].model_copy(
                        update={"query": query}
                    )
                if results:
                    break
        if kind == "sfx" and not results:
            folded_query = query.casefold()
            matched: list[str] = []
            for category, spec in SFX_TAXONOMY.items():
                terms = [category, *spec["queries"]]
                if any(
                    term.casefold() in folded_query for term in terms
                ):
                    matched.append(category)
            for category in matched:
                for short_query in SFX_TAXONOMY[category]["queries"]:
                    if short_query.casefold() == folded_query:
                        continue
                    before = len(results)
                    collect(short_query, active_client)
                    for index in range(before, len(results)):
                        results[index] = results[index].model_copy(
                            update={"query": query}
                        )
                    if results:
                        break
                if results:
                    break
    if kind == "sfx" and deferred_sfx and len(results) < limit:
        _trim_warned = False
        for _provider, _cand, _eff_query in deferred_sfx:
            if len(results) >= limit:
                break
            if _provider == "local":
                results.append(_cand)
                if not _trim_warned:
                    warnings.append(
                        "sfx_long_candidate_will_trim_to_peak"
                    )
                    _trim_warned = True
                continue
            try:
                with _build_client(transport) as _client:
                    _validated = _download_prepared(
                        _cand,
                        output,
                        _client,
                        downloads_dir=_shared_downloads_dir(
                            output, shared_cache_dir
                        ),
                    )
            except (
                httpx.HTTPError,
                OSError,
                ValueError,
            ) as _exc:
                warnings.append(
                    f"{_provider}: {type(_exc).__name__}: {_exc}"
                )
                continue
            if _validated.duration_sec > SFX_TRIM_FALLBACK_MAX_SEC:
                Path(_validated.local_path).unlink(missing_ok=True)
                continue
            if _validated.query != _eff_query:
                _validated = _validated.model_copy(
                    update={"query": _eff_query}
                )
            results.append(_validated)
            if not _trim_warned:
                warnings.append("sfx_long_candidate_will_trim_to_peak")
                _trim_warned = True
    if kind == "music" and results and resolved_min_duration > 0:
        long_tracks = [
            c
            for c in results
            if c.duration_sec >= resolved_min_duration
        ]
        if long_tracks:
            results = long_tracks
        else:
            results = sorted(
                results, key=lambda c: -c.duration_sec
            )
            warnings.append("music_short_track_fallback")
    if cache is not None and results:
        cache.set(
            "audio",
            cache_key,
            [
                candidate.model_dump(mode="json")
                for candidate in results
            ],
        )
    if kind == "sfx" and not results and sfx_long_filtered["value"]:
        warnings.append("sfx_candidates_exceeded_max_duration")
    if not results:
        warnings.append(f"audio_search_no_results: {query}")
    if persist_catalog:
        _persist_audio_catalog(output, results)
    return results, warnings

def search_audio_batch(
    queries: Sequence[dict[str, Any] | str],
    output_dir: Path,
    *,
    kind: AudioKind = "music",
    limit: int = 2,
    local_audio_dir: Path | str | None = None,
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str | Path | None = None,
    source_mode: ApprovedSourceMode = "auto",
    approved_dir: str | Path | None = None,
    max_workers: int = 4,
    client: httpx.Client | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Run music/SFX searches in parallel and persist one catalog.

    ``queries`` accepts strings or dicts with ``query`` (or ``category``)
    and optional ``kind``, ``limit``, ``providers``, ``local_audio_dir``,
    ``allow_attribution``, ``allow_vocals``, ``min_duration_sec`` and
    ``max_duration_sec``.
    """
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import nullcontext

    output = Path(output_dir)
    parsed: list[dict[str, Any]] = []
    for entry in queries:
        if isinstance(entry, dict):
            raw_query = (
                entry.get("query")
                or entry.get("category")
                or ""
            )
            entry_kind = entry.get("kind") or kind
            if (
                "kind" not in entry
                and "category" in entry
                and entry.get("category")
            ):
                entry_kind = "sfx"
            parsed.append(
                {
                    "query": str(raw_query),
                    "kind": entry_kind,
                    "limit": int(entry.get("limit") or limit),
                    "local_audio_dir": entry.get(
                        "local_audio_dir", local_audio_dir
                    ),
                    "prefer_local": bool(
                        entry.get("prefer_local", prefer_local)
                    ),
                    "allow_attribution": bool(
                        entry.get("allow_attribution", allow_attribution)
                    ),
                    "providers": entry.get("providers", providers),
                    "allow_vocals": bool(
                        entry.get("allow_vocals", allow_vocals)
                    ),
                    "use_cache": bool(
                        entry.get("use_cache", use_cache)
                    ),
                    "min_duration_sec": entry.get(
                        "min_duration_sec", min_duration_sec
                    ),
                    "max_duration_sec": entry.get(
                        "max_duration_sec", max_duration_sec
                    ),
                }
            )
        else:
            parsed.append(
                {
                    "query": str(entry),
                    "kind": kind,
                    "limit": int(limit),
                    "local_audio_dir": local_audio_dir,
                    "prefer_local": bool(prefer_local),
                    "allow_attribution": bool(allow_attribution),
                    "providers": providers,
                    "allow_vocals": bool(allow_vocals),
                    "use_cache": bool(use_cache),
                    "min_duration_sec": min_duration_sec,
                    "max_duration_sec": max_duration_sec,
                }
            )
    if not parsed:
        return [], []

    def _run_one(
        item: dict[str, Any],
        shared_client: httpx.Client | None,
    ) -> tuple[list[AudioCandidate], list[str]]:
        query = str(item["query"])
        if not query.strip():
            return [], ["missing_audio_query"]
        try:
            return search_audio(
                query,
                output,
                kind=item["kind"],
                limit=int(item["limit"]),
                local_audio_dir=item["local_audio_dir"],
                prefer_local=bool(item["prefer_local"]),
                allow_attribution=bool(item["allow_attribution"]),
                providers=item["providers"],
                transport=transport,
                allow_vocals=bool(item["allow_vocals"]),
                use_cache=bool(item["use_cache"]),
                min_duration_sec=item["min_duration_sec"],
                max_duration_sec=item["max_duration_sec"],
                shared_cache_dir=shared_cache_dir,
                source_mode=source_mode,
                approved_dir=approved_dir,
                persist_catalog=False,
                client=shared_client,
            )
        except ValueError as exc:
            return [], [str(exc)]

    workers = max(1, min(int(max_workers), len(parsed)))
    results_models: list[tuple[list[AudioCandidate], list[str]]] = [
        ([], []) for _ in parsed
    ]
    client_ctx = (
        nullcontext(client)
        if client is not None
        else _build_client(transport)
    )
    with client_ctx as shared_client:
        if workers <= 1:
            for index, item in enumerate(parsed):
                results_models[index] = _run_one(item, shared_client)
        else:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(
                        _run_one, item, shared_client
                    ): index
                    for index, item in enumerate(parsed)
                }
                for future, index in futures.items():
                    results_models[index] = future.result()
    all_candidates: list[AudioCandidate] = []
    for items, _warnings in results_models:
        all_candidates.extend(items)
    if all_candidates:
        _persist_audio_catalog(output, all_candidates)
    results_by_query: list[dict[str, Any]] = []
    all_warnings: list[str] = []
    for item, (items, item_warnings) in zip(
        parsed, results_models, strict=True
    ):
        results_by_query.append(
            {
                "query": item["query"],
                "kind": item["kind"],
                "items": items,
                "candidates": items,
                "warnings": item_warnings,
            }
        )
        all_warnings.extend(item_warnings)
    return results_by_query, all_warnings
````

## File: vf-audio/src/vf_audio/setup_local.py
````python
"""Register vf-audio in a local OpenCode workspace, never globally."""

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

_SERVER_NAME = "vf-audio"
_GUIDE_FILENAME = "VF_AUDIO_GUIDE.md"


def _global_config_dirs() -> list[Path]:
    return default_global_config_dirs()


def _project_root() -> Path | None:
    return find_package_project_root(Path(__file__), "vf-audio")


def _mcp_command() -> list[str]:
    return build_mcp_uv_command(_project_root(), "vf-audio-mcp")


def _guide_source() -> Path:
    return find_package_guide(Path(__file__))


def run(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
) -> dict[str, Any]:
    """Register the vf-audio MCP server in ``target_dir/opencode.json``."""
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

## File: vf-audio/tests/conftest.py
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

## File: vf-audio/tests/test_audio_phase1_providers.py
````python
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from vf_core.audio import measure_loudness
from vf_core.ffmpeg import find_ffmpeg, probe_media, run_ffmpeg_safe

import vf_audio
from vf_audio.models import (
    AudioCandidate,
    AudioCueSuggestion,
    MusicPlacement,
    SfxPlacement,
)
from vf_audio.providers import (
    cleanup_unused_audio_pool,
    prepare_audio_wav,
    providers_status,
    search_audio,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {"fastmcp", "httpx", "numpy", "pydantic", "vf_core"}


def _make_tone(
    path: Path,
    *,
    seconds: float,
    freq: int = 440,
    sample_rate: int = 22050,
    channels: int = 1,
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
            (
                f"sine=frequency={freq}:sample_rate={sample_rate}:"
                f"duration={seconds}"
            ),
            "-ac",
            str(channels),
            "-ar",
            str(sample_rate),
            "-c:a",
            "libmp3lame" if path.suffix == ".mp3" else "pcm_s16le",
            str(path),
        ],
        timeout=120.0,
        stage="audio_test_tone",
    )
    return path


def _tone_bytes(
    tmp_path: Path,
    name: str,
    *,
    seconds: float,
    freq: int = 440,
) -> bytes:
    return _make_tone(
        tmp_path / name,
        seconds=seconds,
        freq=freq,
    ).read_bytes()


def _clear_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)


def test_audio_isolated_and_no_procedural_synthesis() -> None:
    source_dir = Path(vf_audio.__file__).parent
    combined = ""
    for path in sorted(source_dir.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        combined += text + "\n"
        tree = ast.parse(text)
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
                assert top not in {"vf_cut", "vf_captions", "vf_broll"}
                assert (
                    top in sys.stdlib_module_names
                    or top in _ALLOWED_THIRD_PARTY
                ), f"{path}:{module}"
    folded = combined.casefold()
    for token in (
        "sine=",
        "lavfi",
        "aevalsrc",
        "anoisesrc",
        "sawtooth",
        "numpy.random",
    ):
        assert token not in folded
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'vf-audio = "vf_audio.cli:main"' in pyproject
    assert 'vf-audio-mcp = "vf_audio.mcp_server:main"' in pyproject


def test_audio_models_validation() -> None:
    music = MusicPlacement(
        asset_id="music_1",
        local_path="/tmp/music.wav",
    )
    assert music.base_gain_db == -18.0
    assert music.duck_gain_db == -30.0
    assert music.end_sec == 0.0
    with pytest.raises(ValidationError, match="duck_gain_db"):
        MusicPlacement(
            asset_id="music_1",
            local_path="/tmp/music.wav",
            base_gain_db=-24.0,
            duck_gain_db=-18.0,
        )
    with pytest.raises(ValidationError, match="placement_invalid_bounds"):
        MusicPlacement(
            asset_id="music_1",
            local_path="/tmp/music.wav",
            start_sec=5.0,
            end_sec=5.0,
        )
    sfx = SfxPlacement(
        asset_id="sfx_1",
        local_path="/tmp/sfx.wav",
        at_sec=1.5,
    )
    assert sfx.max_duration_sec == 2.5
    assert sfx.gain_db == -18.0
    with pytest.raises(ValidationError):
        SfxPlacement(
            asset_id="sfx_1",
            local_path="/tmp/sfx.wav",
            at_sec=1.5,
            max_duration_sec=20.0,
        )
    with pytest.raises(ValidationError):
        AudioCandidate(
            candidate_id="x",
            kind="music",
            provider="local",
        )
    cue = AudioCueSuggestion(
        start_sec=0.0,
        end_sec=3.0,
        kind="sfx",
        suggested_queries=["whoosh soft"],
    )
    assert cue.kind == "sfx"
    with pytest.raises(ValidationError, match="cue_invalid_bounds"):
        AudioCueSuggestion(
            start_sec=3.0,
            end_sec=3.0,
            kind="sfx",
            suggested_queries=["whoosh soft"],
        )


def test_providers_status_keyless(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_keys(monkeypatch)
    status = providers_status()
    assert status["freesound"] == {
        "configured": False,
        "requires_key": True,
    }
    assert status["jamendo"]["configured"] is False
    assert status["openverse"] == {
        "configured": True,
        "requires_key": False,
    }
    assert status["wikimedia"]["requires_key"] is False
    assert status["local"]["requires_key"] is False
    assert status["archive"] == {
        "configured": True,
        "requires_key": False,
    }
    monkeypatch.setenv("FREESOUND_API_KEY", "secret")
    monkeypatch.setenv("JAMENDO_CLIENT_ID", "secret")
    configured = providers_status()
    assert configured["freesound"]["configured"] is True
    assert configured["jamendo"]["configured"] is True


def test_keyless_openverse_then_wikimedia_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "short.mp3", seconds=2.0)

    def openverse_ok(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov1",
                            "title": "whoosh",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/short.mp3",
                            "foreign_landing_url": "https://ov.test/1",
                        },
                        {
                            "id": "ov2",
                            "title": "nc whoosh",
                            "duration": 2,
                            "license": "by-nc",
                            "url": "https://cdn.test/short.mp3",
                            "foreign_landing_url": "https://ov.test/2",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        transport=httpx.MockTransport(openverse_ok),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert candidates[0].license == "CC0"
    assert candidates[0].license_safe is True
    assert candidates[0].local_path.endswith(".wav")
    probe = probe_media(candidates[0].local_path)
    assert probe.sample_rate == 48000
    assert probe.channels == 2

    def failing_then_wikimedia(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(500, json={"error": "boom"})
        if "commons.wikimedia.org" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "7": {
                                "pageid": 7,
                                "title": "File:Whoosh.ogg",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/short.mp3",
                                        "mime": "audio/mpeg",
                                        "duration": 2.0,
                                        "descriptionurl": (
                                            "https://commons.test/7"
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
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse", "wikimedia"],
        transport=httpx.MockTransport(failing_then_wikimedia),
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "wikimedia"
    assert any("openverse" in item and "500" in item for item in warnings)


def test_freesound_preview_hq_and_nc_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FREESOUND_API_KEY", "token")
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)
    short_bytes = _tone_bytes(tmp_path, "fs.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "freesound.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 11,
                            "name": "nc sound",
                            "duration": 2.0,
                            "license": "Attribution Noncommercial",
                            "url": "https://fs.test/11",
                            "previews": {
                                "preview-hq-mp3": (
                                    "https://cdn.test/nc.mp3"
                                )
                            },
                        },
                        {
                            "id": 12,
                            "name": "free whoosh",
                            "duration": 2.0,
                            "license": "Creative Commons 0",
                            "url": "https://fs.test/12",
                            "previews": {
                                "preview": "https://cdn.test/preview.mp3",
                                "preview-hq-mp3": (
                                    "https://cdn.test/preview-hq.mp3"
                                ),
                            },
                        },
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=5,
        providers=["freesound"],
        transport=httpx.MockTransport(handler),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].candidate_id == "freesound-12"
    assert candidates[0].download_url.endswith("preview-hq.mp3")
    assert candidates[0].license == "CC0"


def test_freesound_429_falls_back_to_openverse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FREESOUND_API_KEY", "token")
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)
    short_bytes = _tone_bytes(tmp_path, "fb.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "freesound.org" in url:
            return httpx.Response(429, json={"detail": "slow down"})
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov9",
                            "title": "whoosh",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/short.mp3",
                            "foreign_landing_url": "https://ov.test/9",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["freesound", "openverse"],
        transport=httpx.MockTransport(handler),
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert any("freesound" in item and "429" in item for item in warnings)


def test_jamendo_attribution_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.setenv("JAMENDO_CLIENT_ID", "client")
    long_bytes = _tone_bytes(tmp_path, "long.mp3", seconds=11.0, freq=220)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.jamendo.com" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 99,
                            "name": "corporate bed",
                            "duration": 180,
                            "license_ccurl": (
                                "https://creativecommons.org/licenses/by/3.0/"
                            ),
                            "shareurl": "https://jamendo.test/99",
                            "audiodownload_allowed": False,
                            "audiodownload": "",
                            "audio": "https://cdn.test/long.mp3",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=long_bytes)

    denied, _denied_warnings = search_audio(
        "corporate",
        tmp_path / "denied",
        kind="music",
        limit=1,
        providers=["jamendo"],
        transport=httpx.MockTransport(handler),
    )
    assert denied == []

    allowed, warnings = search_audio(
        "corporate",
        tmp_path / "allowed",
        min_duration_sec=0,
        kind="music",
        limit=1,
        providers=["jamendo"],
        allow_attribution=True,
        transport=httpx.MockTransport(handler),
    )
    assert warnings == []
    assert len(allowed) == 1
    assert allowed[0].provider == "jamendo"
    assert allowed[0].license == "CC-BY"
    assert allowed[0].attribution_required is True
    assert allowed[0].source_url == "https://jamendo.test/99"
    assert allowed[0].local_path.endswith(".wav")


def test_local_audio_dir_kind_and_duration(
    tmp_path: Path,
) -> None:
    media = tmp_path / "media"
    music = _make_tone(
        media / "music" / "corporate ambient.wav",
        seconds=11.0,
        freq=220,
    )
    _make_tone(
        media / "music" / "short bed.wav",
        seconds=2.0,
        freq=330,
    )
    sfx = _make_tone(
        media / "sfx" / "whoosh soft.mp3",
        seconds=1.0,
        freq=880,
    )
    music_candidates, music_warnings = search_audio(
        "corporate",
        tmp_path / "music-out",
        kind="music",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
        min_duration_sec=0,
    )
    assert music_warnings == []
    assert [item.local_path for item in music_candidates] == [
        str(music.resolve())
    ]
    assert music_candidates[0].license == "local_curated"
    assert music_candidates[0].license_safe is True
    assert music_candidates[0].duration_sec >= 10.0

    sfx_candidates, sfx_warnings = search_audio(
        "whoosh",
        tmp_path / "sfx-out",
        kind="sfx",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
    )
    assert sfx_warnings == []
    assert [item.local_path for item in sfx_candidates] == [
        str(sfx.resolve())
    ]
    assert sfx_candidates[0].kind == "sfx"


def test_corrupt_download_discarded_without_leftovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "bad1",
                            "title": "corrupt",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/bad.mp3",
                            "foreign_landing_url": "https://ov.test/bad",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            content=b"<html>not audio</html>",
            headers={"content-type": "text/html"},
        )

    output = tmp_path / "out"
    candidates, warnings = search_audio(
        "corrupt",
        output,
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )
    assert candidates == []
    assert any("openverse" in item for item in warnings)
    leftovers = [
        path
        for path in output.rglob("*")
        if path.is_file()
    ]
    assert leftovers == []


def test_prepare_audio_wav_converts_and_rejects_corrupt(
    tmp_path: Path,
) -> None:
    source = _make_tone(
        tmp_path / "source.mp3",
        seconds=2.0,
        freq=440,
        sample_rate=22050,
        channels=1,
    )
    dest = tmp_path / "prepared.wav"
    prepared, probe = prepare_audio_wav(source, dest)
    assert prepared == dest.resolve()
    assert probe.sample_rate == 48000
    assert probe.channels == 2
    assert probe.has_audio is True
    assert 1.8 <= probe.duration_sec <= 2.2

    normalized_dest = tmp_path / "normalized.wav"
    _path, normalized_probe = prepare_audio_wav(
        source,
        normalized_dest,
        target_lufs=-16.0,
    )
    assert normalized_probe.sample_rate == 48000
    assert normalized_probe.channels == 2
    measured_lufs, _tp = measure_loudness(normalized_dest)
    assert abs(measured_lufs - (-16.0)) <= 2.5

    corrupt = tmp_path / "corrupt.mp3"
    corrupt.write_bytes(b"not an mp3 at all")
    bad_dest = tmp_path / "bad.wav"
    with pytest.raises(ValueError, match="invalid_audio_asset"):
        prepare_audio_wav(corrupt, bad_dest)
    assert not bad_dest.exists()
    assert not list(tmp_path.glob("*.tmp.*"))

    with pytest.raises(FileNotFoundError, match="audio_asset_missing"):
        prepare_audio_wav(tmp_path / "missing.mp3", tmp_path / "x.wav")


def test_wikimedia_user_agent_headers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "ua.mp3", seconds=2.0)
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        url = str(request.url)
        if "commons.wikimedia.org" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "3": {
                                "pageid": 3,
                                "title": "File:Whoosh.ogg",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/ua.mp3",
                                        "mime": "audio/mpeg",
                                        "duration": 2.0,
                                        "descriptionurl": (
                                            "https://commons.test/3"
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
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["wikimedia"],
        transport=httpx.MockTransport(handler),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert seen_headers
    for headers in seen_headers:
        user_agent = headers.get("user-agent", "")
        assert user_agent.startswith("VFStudio/2.0 (")
        assert "github.com/ticosanjr/vf-studio" in user_agent
        assert headers.get("api-user-agent") == user_agent


def test_archive_keyless_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "ia.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "archive.org/advancedsearch.php" in url:
            return httpx.Response(
                200,
                json={
                    "response": {
                        "docs": [
                            {
                                "identifier": "whoosh_item",
                                "title": "Soft Whoosh",
                                "duration": "0:02",
                            }
                        ]
                    },
                },
            )
        if "archive.org/metadata/" in url:
            return httpx.Response(
                200,
                json={
                    "metadata": {
                        "title": "Soft Whoosh",
                        "license": "publicdomain",
                        "duration": "0:02",
                    },
                    "files": [
                        {
                            "name": "whoosh_item.ogg",
                            "size": "2048",
                        },
                        {
                            "name": "whoosh_item.mp3",
                            "size": "4096",
                        },
                    ],
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["archive"],
        transport=httpx.MockTransport(handler),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "archive"
    assert candidates[0].license in {"CC0", "Public Domain"}
    assert candidates[0].download_url.endswith("whoosh_item.mp3")
    assert Path(candidates[0].local_path).is_file()


def test_sfx_short_token_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    short_bytes = _tone_bytes(tmp_path, "fb.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "")
            if "cinematic" in query:
                return httpx.Response(200, json={"results": []})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ovfb",
                            "title": "whoosh",
                            "duration": 2,
                            "license": "cc0",
                            "url": "https://cdn.test/fb.mp3",
                            "foreign_landing_url": "https://ov.test/fb",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=short_bytes)

    candidates, warnings = search_audio(
        "whoosh cinematic",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].query == "whoosh cinematic"


def test_openverse_504_retries_then_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    music_bytes = _tone_bytes(tmp_path, "music.mp3", seconds=12.0)
    calls = {"openverse": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            calls["openverse"] += 1
            if calls["openverse"] < 3:
                return httpx.Response(
                    504, json={"error": "gateway timeout"}
                )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-retry",
                            "title": "calm piano loop",
                            "creator": None,
                            "duration": 30,
                            "license": "by",
                            "license_version": "4.0",
                            "url": "https://cdn.test/music.mp3",
                            "foreign_landing_url": "https://ov.test/retry",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=music_bytes)

    candidates, warnings = search_audio(
        "calm piano",
        tmp_path / "out",
        kind="music",
        limit=1,
        allow_attribution=True,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )

    assert calls["openverse"] == 3
    assert len(candidates) == 1
    assert candidates[0].creator == "Unknown"
    assert candidates[0].license_version == "4.0"
    assert candidates[0].query == "calm piano"


def test_anti_vocal_rejects_vocal_music_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    music_bytes = _tone_bytes(tmp_path, "bed.mp3", seconds=12.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-vocal",
                            "title": "Electro Vocal Mix",
                            "duration": 30,
                            "license": "cc0",
                            "url": "https://cdn.test/vocal.mp3",
                            "foreign_landing_url": "https://ov.test/vocal",
                        },
                        {
                            "id": "ov-calm",
                            "title": "Calm Instrumental Bed",
                            "duration": 30,
                            "license": "cc0",
                            "url": "https://cdn.test/calm.mp3",
                            "foreign_landing_url": "https://ov.test/calm",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=music_bytes)

    candidates, _warnings = search_audio(
        "electronic",
        tmp_path / "out",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )
    assert [candidate.title for candidate in candidates] == [
        "Calm Instrumental Bed"
    ]

    candidates_allowed, _warnings_allowed = search_audio(
        "electronic",
        tmp_path / "out2",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        allow_vocals=True,
    )
    assert {candidate.title for candidate in candidates_allowed} == {
        "Electro Vocal Mix",
        "Calm Instrumental Bed",
    }


def test_sfx_long_burst_trim_and_duration_limits(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    from vf_audio import providers as audio_providers

    assert audio_providers._duration_acceptable("sfx", 22.0) is True
    assert audio_providers._duration_acceptable("sfx", 50.0) is False

    def write_wav(path: Path, bursts: list[tuple[int, int]]) -> Path:
        sample_rate = 48000
        total = 22 * sample_rate
        samples = bytearray(total * 2)
        for start_sec, end_sec in bursts:
            for index in range(
                start_sec * sample_rate, end_sec * sample_rate
            ):
                value = int(16000 * (1 if index % 2 == 0 else -1))
                samples[index * 2 : index * 2 + 2] = value.to_bytes(
                    2, "little", signed=True
                )
        with wav_module.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            handle.writeframes(bytes(samples))
        return path

    burst_source = write_wav(tmp_path / "burst.wav", [(10, 12)])
    dest = tmp_path / "trimmed.wav"
    prepared, probe = prepare_audio_wav(
        burst_source,
        dest,
        kind="sfx",
    )
    assert prepared == dest.resolve()
    assert 2.4 <= probe.duration_sec <= 2.6

    silence_source = write_wav(tmp_path / "silence.wav", [])
    with pytest.raises(ValueError, match="sfx_pure_silence"):
        prepare_audio_wav(
            silence_source,
            tmp_path / "silence_out.wav",
            kind="sfx",
        )


def test_sfx_speech_blocklist_and_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ll1",
                            "title": (
                                "LL-Q1860 (eng)-Vealhurl-whoosh.wav"
                            ),
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/ll1"
                            ),
                            "creator": "Vealhurl",
                        },
                        {
                            "id": "pron1",
                            "title": "Pronunciation of whoosh",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/pron1"
                            ),
                            "creator": "Someone",
                        },
                        {
                            "id": "clean1",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/clean1"
                            ),
                            "creator": "Ada Lovelace",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=5,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )

    assert [c.candidate_id for c in candidates] == ["openverse-clean1"]
    catalog = json.loads(
        (tmp_path / "out" / "audio_catalog.json").read_text(
            encoding="utf-8"
        )
    )
    assert set(catalog) == {"openverse-clean1"}
    entry = catalog["openverse-clean1"]
    assert entry["creator"] == "Ada Lovelace"
    assert entry["provider"] == "openverse"
    assert Path(entry["local_path"]).is_file()


def test_placement_requires_local_path_or_candidate() -> None:
    with pytest.raises(ValidationError, match="missing_audio_path"):
        MusicPlacement(asset_id="music_1")
    with pytest.raises(ValidationError, match="missing_audio_path"):
        SfxPlacement(asset_id="sfx_1", at_sec=1.0)
    by_candidate = SfxPlacement(
        asset_id="sfx_1",
        candidate_id="openverse-clean1",
        at_sec=1.0,
    )
    assert by_candidate.local_path == ""
    assert by_candidate.candidate_id == "openverse-clean1"


def test_search_downloads_into_audio_pool_and_zero_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "pool1",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/pool1"
                            ),
                            "creator": "Ada Lovelace",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )
    assert len(candidates) == 1
    assert Path(candidates[0].local_path).parent.name == "audio_pool"
    assert not list((tmp_path / "out").glob("*.wav"))

    empty_dir = tmp_path / "empty media"
    empty_dir.mkdir()
    none_candidates, none_warnings = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        local_audio_dir=empty_dir,
        providers=["local"],
    )
    assert none_candidates == []
    assert any(
        "audio_search_no_results" in warning
        for warning in none_warnings
    )


def test_whoosh_weather_titles_blocked(tmp_path: Path) -> None:
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "snow1",
                            "title": "snow wind whoosh loop",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/snow1"
                            ),
                            "creator": "Snow Person",
                        },
                        {
                            "id": "clean1",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/clean1"
                            ),
                            "creator": "Ada Lovelace",
                        },
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "weather out",
        kind="sfx",
        limit=5,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )
    assert [c.candidate_id for c in candidates] == [
        "openverse-clean1"
    ]


def test_cleanup_unused_audio_pool(tmp_path: Path) -> None:
    output = tmp_path / "cleanup out"
    pool = output / "audio_pool"
    pool.mkdir(parents=True)
    (pool / "used.wav").write_bytes(b"used")
    (pool / "unused.wav").write_bytes(b"unused")
    (pool / "audio_catalog.json").write_text("{}", encoding="utf-8")
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "audio.json").write_text(
        json.dumps(
            {
                "stage": "audio",
                "assets": [
                    {
                        "asset_id": "used",
                        "path": str((pool / "used.wav").resolve()),
                    }
                ],
                "meta": {},
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert result["removed"] == ["unused.wav"]
    assert (pool / "used.wav").is_file()
    assert (pool / "audio_catalog.json").is_file()

    with pytest.raises(
        FileNotFoundError, match="audio_manifest_missing"
    ):
        cleanup_unused_audio_pool(tmp_path / "missing manifest out")


def test_cleanup_unused_audio_pool_preserves_non_audio_files(
    tmp_path: Path,
) -> None:
    output = tmp_path / "cleanup protected out"
    pool = output / "audio_pool"
    pool.mkdir(parents=True)
    (pool / "used.wav").write_bytes(b"used")
    (pool / "orphan.wav").write_bytes(b"orphan")
    (pool / "orphan_upper.MP3").write_bytes(b"orphan-mp3")
    (pool / "progress.json").write_text("{}", encoding="utf-8")
    (pool / "progress_audio.json").write_text(
        "{}", encoding="utf-8"
    )
    (pool / "audio_catalog.json").write_text("{}", encoding="utf-8")
    (pool / "review_audio.html").write_text(
        "<html></html>", encoding="utf-8"
    )
    (pool / "notes.txt").write_text("keep", encoding="utf-8")
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "audio.json").write_text(
        json.dumps(
            {
                "stage": "audio",
                "assets": [
                    {
                        "asset_id": "used",
                        "path": str((pool / "used.wav").resolve()),
                    }
                ],
                "meta": {},
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert sorted(result["removed"]) == ["orphan.wav", "orphan_upper.MP3"]
    assert (pool / "used.wav").is_file()
    for preserved in (
        "progress.json",
        "progress_audio.json",
        "audio_catalog.json",
        "review_audio.html",
        "notes.txt",
    ):
        assert (pool / preserved).is_file(), preserved


def _coverr_handler(
    music_bytes: bytes, calls: dict[str, int]
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "coverr.co/api/music" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "tracks": [
                        {
                            "id": 1,
                            "title": "Happy song with vocals",
                            "tags": ["vocals", "pop"],
                            "description": "Upbeat vocal track",
                            "duration": 30,
                            "license": "CC0",
                            "download_url": (
                                "https://cdn.test/vocal.mp3"
                            ),
                        },
                        {
                            "id": 2,
                            "title": (
                                "Corporate uplifting instrumental"
                            ),
                            "tags": ["corporate", "bright"],
                            "description": "Instrumental bed",
                            "duration": 32,
                            "license": "CC0",
                            "download_url": (
                                "https://cdn.test/bed.mp3"
                            ),
                        },
                    ]
                },
            )
        return httpx.Response(200, content=music_bytes)

    return httpx.MockTransport(handler)


def test_coverr_music_filters_vocals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    music_bytes = _tone_bytes(
        tmp_path, "bed.mp3", seconds=11.0, freq=330
    )
    calls = {"api": 0}
    transport = _coverr_handler(music_bytes, calls)

    candidates, _warnings = search_audio(
        "corporate",
        tmp_path / "coverr out",
        kind="music",
        limit=5,
        providers=["coverr"],
        transport=transport,
    )
    assert [c.candidate_id for c in candidates] == ["coverr-2"]
    assert candidates[0].provider == "coverr"
    assert candidates[0].license == "Coverr"
    assert candidates[0].attribution_required is True
    assert Path(candidates[0].local_path).parent.name == "audio_pool"

    with_vocals, _w = search_audio(
        "corporate",
        tmp_path / "coverr vocals out",
        kind="music",
        limit=5,
        providers=["coverr"],
        allow_vocals=True,
        transport=transport,
    )
    assert {c.candidate_id for c in with_vocals} == {
        "coverr-1",
        "coverr-2",
    }


def test_coverr_sfx_only_warning(tmp_path: Path) -> None:
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "sfx coverr out",
        kind="sfx",
        limit=1,
        providers=["coverr"],
    )
    assert candidates == []
    assert "coverr_supports_music_only" in warnings


def test_search_cache_hit_skips_second_http_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)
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
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/cache"
                            ),
                            "creator": "Ada Lovelace",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    transport = httpx.MockTransport(handler)
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "cache out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
    )
    assert calls["api"] == 1
    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "cache out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
    )
    assert second[0].candidate_id == first[0].candidate_id
    assert calls["api"] == 1


def test_sfx_taxonomy_fallback_multiword_query(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "riser.mp3", seconds=2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "")
            if query == "riser":
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "riser-1",
                                "title": "riser swell",
                                "duration": 2,
                                "license": "cc0",
                                "url": "https://cdn.test/riser.mp3",
                                "foreign_landing_url": (
                                    "https://ov.test/riser"
                                ),
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, content=tone_bytes)

    candidates, _warnings = search_audio(
        "cinematic riser",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert candidates[0].query == "cinematic riser"


def test_search_music_min_duration_preference_and_fallback(
    tmp_path: Path,
) -> None:
    media = tmp_path / "media"
    long_tone = _make_tone(
        media / "music" / "long bed.wav", seconds=65.0, freq=220
    )
    _make_tone(
        media / "music" / "short.wav", seconds=11.0, freq=330
    )
    candidates, warnings = search_audio(
        "bed",
        tmp_path / "out",
        kind="music",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
        min_duration_sec=60.0,
        use_cache=False,
    )
    assert [c.local_path for c in candidates] == [
        str(long_tone.resolve())
    ]
    assert "music_short_track_fallback" not in warnings

    short_only = tmp_path / "short_only"
    short = _make_tone(
        short_only / "music" / "tiny.wav", seconds=11.0, freq=440
    )
    candidates2, warnings2 = search_audio(
        "tiny",
        tmp_path / "out2",
        kind="music",
        limit=5,
        local_audio_dir=short_only,
        providers=["local"],
        min_duration_sec=60.0,
        use_cache=False,
    )
    assert [c.local_path for c in candidates2] == [
        str(short.resolve())
    ]
    assert "music_short_track_fallback" in warnings2


def _sfx_openverse_handler(
    tmp_path: Path,
    *,
    duration: float,
    title: str,
):
    tone = _tone_bytes(tmp_path, "sfx_dl.mp3", seconds=duration)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-sfx-1",
                            "title": title,
                            "duration": duration,
                            "license": "cc0",
                            "url": "https://cdn.test/sfx.mp3",
                            "foreign_landing_url": "https://ov.test/sfx",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    return handler


def test_search_sfx_short_accepted_without_min_duration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(
            _sfx_openverse_handler(
                tmp_path, duration=0.8, title="whoosh soft"
            )
        ),
    )
    assert len(candidates) == 1
    assert candidates[0].duration_sec <= 3.5
    catalog = json.loads(
        (tmp_path / "out" / "audio_catalog.json").read_text(
            encoding="utf-8"
        )
    )
    entry = catalog[candidates[0].candidate_id]
    assert entry["candidate_id"] == candidates[0].candidate_id


def test_search_sfx_long_source_rejected_unless_max_raised(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    handler = _sfx_openverse_handler(
        tmp_path, duration=7.0, title="whoosh soft"
    )
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
    )
    # v1.10 rescue: 7 s clean whoosh is accepted as trim fallback
    # (<= 12 s) instead of being discarded.
    assert len(candidates) == 1
    assert candidates[0].duration_sec > 3.5
    assert "sfx_long_candidate_will_trim_to_peak" in warnings

    accepted, _w = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        max_duration_sec=10.0,
        use_cache=False,
    )
    assert len(accepted) == 1
    assert accepted[0].duration_sec > 3.5


def test_search_sfx_reject_terms(tmp_path: Path) -> None:
    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(
            _sfx_openverse_handler(
                tmp_path, duration=0.8, title="laser compilation whoosh"
            )
        ),
    )
    assert candidates == []


def test_search_music_default_min_duration_is_60(tmp_path: Path) -> None:
    media = tmp_path / "media"
    short = _make_tone(
        media / "music" / "tiny.wav", seconds=11.0, freq=440
    )
    candidates, warnings = search_audio(
        "tiny",
        tmp_path / "out",
        kind="music",
        limit=5,
        local_audio_dir=media,
        providers=["local"],
        use_cache=False,
    )
    # Default resolves to 60 s: no long track -> fallback warning,
    # but the short track is still returned (existing fallback rule).
    assert [c.local_path for c in candidates] == [
        str(short.resolve())
    ]
    assert "music_short_track_fallback" in warnings


def test_search_sfx_shared_downloads_cache_single_http(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone = _tone_bytes(tmp_path, "dl.mp3", seconds=0.8)
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dl-1",
                            "title": "whoosh soft",
                            "duration": 0.8,
                            "license": "cc0",
                            "url": "https://cdn.test/dl.mp3",
                            "foreign_landing_url": "https://ov.test/dl",
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(200, content=tone)

    transport = httpx.MockTransport(handler)
    shared = tmp_path / "shared"
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "out1",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
    )
    assert len(first) == 1
    assert calls["cdn"] == 1
    cached_files = list((shared / "downloads").glob("*.wav"))
    assert len(cached_files) == 1
    assert cached_files[0].stat().st_size > 0

    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
    )
    assert len(second) == 1
    # Served from the shared downloads cache: no second HTTP fetch.
    assert calls["cdn"] == 1
    assert second[0].local_path.startswith(
        str((tmp_path / "out2").resolve())
    )
    assert Path(second[0].local_path).is_file()


def test_search_sfx_corrupt_shared_download_redownloads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    shared = tmp_path / "shared"
    downloads = shared / "downloads"
    downloads.mkdir(parents=True)
    (downloads / "openverse-ov-dl-1.wav").write_bytes(b"")  # corrupt/empty
    tone = _tone_bytes(tmp_path, "dl2.mp3", seconds=0.8)
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dl-1",
                            "title": "whoosh soft",
                            "duration": 0.8,
                            "license": "cc0",
                            "url": "https://cdn.test/dl.mp3",
                            "foreign_landing_url": "https://ov.test/dl",
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(200, content=tone)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        shared_cache_dir=str(shared),
    )
    assert len(candidates) == 1
    assert calls["cdn"] == 1
    assert (downloads / "openverse-ov-dl-1.wav").stat().st_size > 0


def test_search_sfx_approved_auto_strict_no_http(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    approved = tmp_path / "approved" / "sfx"
    approved.mkdir(parents=True)
    _make_tone(approved / "whoosh_clean.wav", seconds=0.8, freq=660)
    _make_tone(approved / "click_soft.wav", seconds=0.5, freq=880)
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
    )
    assert calls["total"] == 0
    assert [c.title for c in candidates] == [
        "whoosh_clean",
        "click_soft",
    ]
    assert all(c.provider == "approved" for c in candidates)


def test_search_sfx_approved_empty_falls_back_online(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    empty = tmp_path / "approved_empty"
    empty.mkdir()
    tone = _tone_bytes(tmp_path, "fb.mp3", seconds=0.8)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-fb",
                            "title": "whoosh soft",
                            "duration": 0.8,
                            "license": "cc0",
                            "url": "https://cdn.test/fb.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/fb"
                            ),
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    candidates, _warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(empty),
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"


def test_search_music_approved_auto_strict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    approved = tmp_path / "approved" / "music"
    approved.mkdir(parents=True)
    _make_tone(approved / "bed.mp3", seconds=12.0, freq=220)
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    candidates, _warnings = search_audio(
        "ambient",
        tmp_path / "out",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
    )
    assert calls["total"] == 0
    assert [c.title for c in candidates] == ["bed"]
    assert candidates[0].provider == "approved"


def test_search_sfx_long_whoosh_rescued_with_trim_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone = _tone_bytes(tmp_path, "longwhoosh.mp3", seconds=6.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-long6",
                            "title": "whoosh soft long",
                            "duration": 6.0,
                            "license": "cc0",
                            "url": "https://cdn.test/long6.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/long6"
                            ),
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
    )
    assert len(candidates) == 1
    assert candidates[0].duration_sec > 3.5
    assert "sfx_long_candidate_will_trim_to_peak" in warnings
    catalog = json.loads(
        (tmp_path / "out" / "audio_catalog.json").read_text(
            encoding="utf-8"
        )
    )
    entry = catalog[candidates[0].candidate_id]
    assert entry["needs_peak_trim"] is True


def test_search_music_rejects_vocal_titles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone = _tone_bytes(tmp_path, "bed12.mp3", seconds=12.0, freq=220)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-vocal",
                            "title": "ambient vocals feat. singer",
                            "duration": 120,
                            "license": "cc0",
                            "url": "https://cdn.test/vocal.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/vocal"
                            ),
                        },
                        {
                            "id": "ov-clean",
                            "title": "ambient instrumental",
                            "duration": 120,
                            "license": "cc0",
                            "url": "https://cdn.test/clean.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/clean"
                            ),
                        },
                    ]
                },
            )
        return httpx.Response(200, content=tone)

    candidates, _warnings = search_audio(
        "ambient instrumental",
        tmp_path / "out",
        kind="music",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        allow_vocals=False,
    )
    assert [c.title for c in candidates] == ["ambient instrumental"]


def test_coverr_music_404_breaker_skips_second_search(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.providers as providers_module

    monkeypatch.setattr(
        providers_module, "_COVERR_MUSIC_UNAVAILABLE", False
    )
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    hits = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "coverr.co/api/music" in str(request.url):
            hits["count"] += 1
            return httpx.Response(404)
        return httpx.Response(404)

    from vf_audio.providers import search_audio

    _c1, w1 = search_audio(
        "ambient",
        tmp_path / "out1",
        kind="music",
        limit=1,
        providers=["coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert "coverr_music_endpoint_unavailable" in w1
    _c2, w2 = search_audio(
        "ambient",
        tmp_path / "out2",
        kind="music",
        limit=1,
        providers=["coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert hits["count"] == 1
    assert providers_module._COVERR_MUSIC_UNAVAILABLE is True


def test_search_audio_reuses_global_pool_without_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    monkeypatch.setenv(
        "VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool")
    )
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    monkeypatch.delenv(
        "VF_STUDIO_DISABLE_SHARED_CACHE", raising=False
    )
    short_bytes = _tone_bytes(tmp_path, "pool_short.mp3", seconds=2.0)

    def make_handler(downloads: list[str]):
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "api.openverse.org" in url:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "ov-pool",
                                "title": "whoosh",
                                "duration": 2,
                                "license": "cc0",
                                "url": "https://cdn.test/pool.mp3",
                                "foreign_landing_url": (
                                    "https://ov.test/pool"
                                ),
                            }
                        ]
                    },
                )
            downloads.append(url)
            return httpx.Response(200, content=short_bytes)

        return handler

    downloads1: list[str] = []
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "proj1",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(make_handler(downloads1)),
        use_cache=False,
    )
    assert len(first) == 1
    assert downloads1 == ["https://cdn.test/pool.mp3"]
    assert (tmp_path / "pool" / "audio").is_dir()

    downloads2: list[str] = []
    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "proj2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(make_handler(downloads2)),
        use_cache=False,
    )
    assert len(second) == 1
    assert downloads2 == []
    assert Path(second[0].local_path).is_file()


def test_search_audio_cache_hit_persists_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_keys(monkeypatch)
    tone_bytes = _tone_bytes(tmp_path, "whoosh.mp3", seconds=1.0)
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
                            "id": "ov-cache-cat",
                            "title": "Whoosh transition",
                            "duration": 1,
                            "license": "cc0",
                            "url": "https://cdn.test/whoosh.mp3",
                            "foreign_landing_url": (
                                "https://ov.test/cache"
                            ),
                            "creator": "Ada Lovelace",
                        }
                    ]
                },
            )
        return httpx.Response(200, content=tone_bytes)

    transport = httpx.MockTransport(handler)
    shared = tmp_path / "shared"
    first, _w1 = search_audio(
        "whoosh",
        tmp_path / "out1",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
    )
    assert len(first) == 1
    calls_after_first = calls["api"]
    second, _w2 = search_audio(
        "whoosh",
        tmp_path / "out2",
        kind="sfx",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
    )
    assert calls["api"] == calls_after_first
    assert second[0].candidate_id == first[0].candidate_id
    catalog_path = tmp_path / "out2" / "audio_catalog.json"
    assert catalog_path.is_file()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert first[0].candidate_id in catalog


def test_cleanup_audio_pool_case_insensitive_refs(
    tmp_path: Path,
) -> None:
    output = tmp_path / "cleanup case out"
    pool = output / "audio_pool"
    pool.mkdir(parents=True)
    (pool / "audio_file.wav").write_bytes(b"used")
    (pool / "dialogue_a1_norm.wav").write_bytes(b"dialogue")
    (pool / "unused.wav").write_bytes(b"unused")
    manifests_dir = output / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "audio.json").write_text(
        json.dumps(
            {
                "stage": "audio",
                "assets": [
                    {
                        "asset_id": "used",
                        "path": str(
                            (pool / "AUDIO_FILE.WAV").resolve()
                        ),
                    }
                ],
                "meta": {
                    "dialogue_wav_path": str(
                        (pool / "DIALOGUE_A1_NORM.WAV").resolve()
                    )
                },
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert result["removed"] == ["unused.wav"]
    assert (pool / "audio_file.wav").is_file()
    assert (pool / "dialogue_a1_norm.wav").is_file()


def test_load_audio_catalogs_finds_dados_state(
    tmp_path: Path,
) -> None:
    from vf_audio.pipeline import _load_audio_catalogs

    out = tmp_path / "proj"
    state = out / "_dados" / "state"
    state.mkdir(parents=True)
    (state / "audio_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/media.wav",
                    "creator": "Ada",
                    "license": "CC0",
                }
            }
        ),
        encoding="utf-8",
    )
    merged = _load_audio_catalogs([out])
    assert merged["cand-1"]["creator"] == "Ada"


def test_search_audio_batch_runs_music_and_sfx_in_parallel(
    tmp_path: Path,
) -> None:
    from vf_audio.providers import search_audio_batch

    music_bytes = _tone_bytes(
        tmp_path, "batch_music.mp3", seconds=12.0, freq=220
    )
    whoosh_bytes = _tone_bytes(
        tmp_path, "batch_whoosh.mp3", seconds=0.8, freq=440
    )
    click_bytes = _tone_bytes(
        tmp_path, "batch_click.mp3", seconds=0.6, freq=660
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "").casefold()
            if "ambient" in query:
                item = {
                    "id": "batch-music",
                    "title": "Ambient instrumental bed",
                    "duration": 120,
                    "license": "cc0",
                    "url": "https://cdn.test/batch_music.mp3",
                    "foreign_landing_url": "https://ov.test/music",
                }
            elif "whoosh" in query:
                item = {
                    "id": "batch-whoosh",
                    "title": "whoosh soft transition",
                    "duration": 1,
                    "license": "cc0",
                    "url": "https://cdn.test/batch_whoosh.mp3",
                    "foreign_landing_url": "https://ov.test/whoosh",
                }
            else:
                item = {
                    "id": "batch-click",
                    "title": "click interface",
                    "duration": 1,
                    "license": "cc0",
                    "url": "https://cdn.test/batch_click.mp3",
                    "foreign_landing_url": "https://ov.test/click",
                }
            return httpx.Response(200, json={"results": [item]})
        if url.endswith("batch_music.mp3"):
            return httpx.Response(200, content=music_bytes)
        if url.endswith("batch_whoosh.mp3"):
            return httpx.Response(200, content=whoosh_bytes)
        if url.endswith("batch_click.mp3"):
            return httpx.Response(200, content=click_bytes)
        return httpx.Response(404)

    output = tmp_path / "batch out"
    results, _warnings = search_audio_batch(
        [
            {"query": "ambient", "kind": "music", "limit": 1},
            {"query": "whoosh", "kind": "sfx", "limit": 1},
            {"query": "click", "kind": "sfx", "limit": 1},
        ],
        output,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
        min_duration_sec=10.0,
        max_workers=3,
    )
    assert len(results) == 3
    assert [entry["kind"] for entry in results] == [
        "music",
        "sfx",
        "sfx",
    ]
    assert [entry["items"][0].title for entry in results] == [
        "Ambient instrumental bed",
        "whoosh soft transition",
        "click interface",
    ]
    assert [entry["candidates"][0] for entry in results] == [
        entry["items"][0] for entry in results
    ]
    catalog = json.loads(
        (output / "audio_catalog.json").read_text(encoding="utf-8")
    )
    expected_ids = {
        entry["items"][0].candidate_id for entry in results
    }
    assert set(catalog) == expected_ids
    for entry in results:
        assert Path(entry["items"][0].local_path).is_file()


def test_coverr_404_falls_back_to_keyless_wikimedia(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.providers as providers_module

    monkeypatch.setattr(
        providers_module, "_COVERR_MUSIC_UNAVAILABLE", False
    )
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    monkeypatch.delenv("FREESOUND_API_KEY", raising=False)
    monkeypatch.delenv("JAMENDO_CLIENT_ID", raising=False)
    keyless_bytes = _tone_bytes(
        tmp_path, "keyless_music.mp3", seconds=12.0, freq=220
    )
    hits = {"coverr": 0, "wikimedia": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "coverr.co/api/music" in url:
            hits["coverr"] += 1
            return httpx.Response(404)
        if "commons.wikimedia.org" in url:
            hits["wikimedia"] += 1
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "71": {
                                "pageid": 71,
                                "title": (
                                    "File:Ambient instrumental bed.ogg"
                                ),
                                "imageinfo": [
                                    {
                                        "url": (
                                            "https://cdn.test/keyless.mp3"
                                        ),
                                        "mime": "audio/mpeg",
                                        "duration": 30.0,
                                        "descriptionurl": (
                                            "https://commons.test/71"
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
        if url.endswith("keyless.mp3"):
            return httpx.Response(200, content=keyless_bytes)
        return httpx.Response(404)

    output = tmp_path / "coverr fallback out"
    first, first_warnings = search_audio(
        "ambient",
        output,
        kind="music",
        limit=1,
        providers=["freesound", "jamendo", "coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
        min_duration_sec=10.0,
    )
    assert first
    assert first[0].provider == "wikimedia"
    assert "coverr_music_endpoint_unavailable" in first_warnings
    assert hits["coverr"] == 1
    assert hits["wikimedia"] >= 1

    second, _second_warnings = search_audio(
        "ambient",
        tmp_path / "coverr fallback out 2",
        kind="music",
        limit=1,
        providers=["freesound", "jamendo", "coverr"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
        min_duration_sec=10.0,
    )
    assert second
    assert second[0].provider == "wikimedia"
    assert hits["coverr"] == 1
    assert providers_module._COVERR_MUSIC_UNAVAILABLE is True
````

## File: vf-audio/tests/test_audio_phase2_ducking_and_cues.py
````python
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    StageManifest,
)
from vf_core.envelope import base_timeline_from_video
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import KdenliveClipItem, KdenliveTrackSpec

from vf_audio.cues import SFX_TAXONOMY, suggest_audio_cues
from vf_audio.dialogue import (
    build_normalized_dialogue_wav,
    measure_dialogue_gain_db,
)
from vf_audio.ducking import (
    build_ducking_keyframes,
    build_looped_music_segments,
    build_speech_intervals,
)


def _make_video(
    path: Path,
    *,
    seconds: float = 4.0,
    volume_db: int,
    silent: bool = False,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    if silent:
        audio_filter = "anullsrc=channel_layout=mono:sample_rate=48000"
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            audio_filter,
        ]
        extra_audio_args: list[str] = []
    else:
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
        ]
        extra_audio_args = ["-af", f"volume={volume_db}dB"]
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s=320x180:d={seconds}:r=30",
            *audio_input,
            *extra_audio_args,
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
            str(path),
        ],
        timeout=120.0,
        stage="audio_dialogue_test_video",
    )
    return path


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split() or ["palavra"]
    share = (end - start) / len(tokens)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float = 60.0,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def test_dialogue_gain_quiet_video_boosts_toward_target(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "quiet.mp4", volume_db=-7)
    result = measure_dialogue_gain_db(base_timeline_from_video(video))
    assert result["skipped"] is False
    assert -31.0 <= result["measured_lufs"] <= -25.0
    assert result["dialogue_gain_db"] > 5.0
    projected = result["measured_lufs"] + result["dialogue_gain_db"]
    assert abs(projected - (-16.0)) <= 3.0
    assert result["true_peak_dbtp"] + result["dialogue_gain_db"] <= -1.4


def test_dialogue_gain_loud_video_attenuates(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "loud.mp4", volume_db=12)
    result = measure_dialogue_gain_db(base_timeline_from_video(video))
    assert result["skipped"] is False
    assert result["measured_lufs"] >= -14.0
    assert result["dialogue_gain_db"] < 0.0


def test_dialogue_gain_silence_and_no_audio_are_skipped(
    tmp_path: Path,
) -> None:
    silence = _make_video(
        tmp_path / "silence.mp4",
        seconds=2.0,
        volume_db=0,
        silent=True,
    )
    result = measure_dialogue_gain_db(base_timeline_from_video(silence))
    assert result == {
        "measured_lufs": None,
        "true_peak_dbtp": None,
        "dialogue_gain_db": 0.0,
        "skipped": True,
    }
    for value in result.values():
        if isinstance(value, float):
            assert math.isfinite(value)


def test_speech_intervals_merge_short_pauses() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 2.0, "frase um aqui"),
            _sentence(1, 2.3, 4.0, "frase dois aqui"),
            _sentence(2, 6.5, 8.0, "frase tres aqui"),
        ]
    )
    # default merge_pause_sec=0.40: gap of 0.3 merges, gap of 2.5 stays
    assert build_speech_intervals(transcript) == [
        (0.0, 4.0),
        (6.5, 8.0),
    ]
    # a 0.6 s pause is NOT merged at the default threshold, so ducking
    # can recover to base level between the sentences
    spaced = _transcript(
        [
            _sentence(0, 1.0, 2.0, "frase um aqui"),
            _sentence(1, 2.6, 3.6, "frase dois aqui"),
        ]
    )
    assert build_speech_intervals(spaced) == [
        (1.0, 2.0),
        (2.6, 3.6),
    ]
    keyframes = build_ducking_keyframes(
        0.0,
        6.0,
        build_speech_intervals(spaced),
        fps_num=30,
        fps_den=1,
        base_gain_db=0.0,
        duck_gain_db=-12.0,
    )
    keyframe_dbs = [float(item["db"]) for item in keyframes]  # type: ignore[arg-type]
    assert 0.0 in keyframe_dbs
    assert -12.0 in keyframe_dbs
    empty = _transcript([])
    assert build_speech_intervals(empty) == []


def _offsets(keyframes: list[dict[str, object]]) -> list[int]:
    return [int(item["frame_offset"]) for item in keyframes]


def test_ducking_keyframes_ramp_and_strict_offsets() -> None:
    keyframes = build_ducking_keyframes(
        0.0,
        10.0,
        [(3.0, 6.0)],
        fps_num=30,
        fps_den=1,
    )
    offsets = _offsets(keyframes)
    assert offsets == sorted(set(offsets))
    assert offsets[0] == 0
    assert keyframes[0]["db"] == -18.0
    by_offset = {
        int(item["frame_offset"]): float(item["db"])  # type: ignore[arg-type]
        for item in keyframes
    }
    # default ramps: down 0.18 s (2.82s) and up 0.45 s (6.45s)
    assert by_offset[round(2.82 * 30)] == -18.0
    assert by_offset[90] == -30.0
    assert by_offset[round(6.45 * 30)] == -18.0
    assert max(offsets) <= 299


def test_ducking_keyframes_speech_at_start_and_clamp() -> None:
    at_start = build_ducking_keyframes(
        0.0,
        10.0,
        [(0.0, 3.0)],
        fps_num=30,
        fps_den=1,
    )
    assert at_start[0] == {"frame_offset": 0, "db": -30.0}

    early = build_ducking_keyframes(
        0.0,
        10.0,
        [(0.05, 2.0)],
        fps_num=30,
        fps_den=1,
    )
    offsets = _offsets(early)
    assert offsets[0] == 0
    assert offsets == sorted(set(offsets))
    assert early[0]["db"] == -30.0

    silent = build_ducking_keyframes(
        0.0,
        10.0,
        [],
        fps_num=30,
        fps_den=1,
    )
    assert silent == [{"frame_offset": 0, "db": -18.0}]


def test_looped_music_segments_cover_without_overlap() -> None:
    segments = build_looped_music_segments(0.0, 120.0, 45.0)
    assert len(segments) == 3
    assert segments[0][:2] == (0.0, 45.0)
    assert segments[1][:2] == (45.0, 90.0)
    assert segments[2][:2] == (90.0, 120.0)
    for start, end, _fade_in, _fade_out in segments:
        assert end - start <= 45.0
    for previous, following in zip(segments, segments[1:], strict=False):
        assert previous[1] == following[0]

    single = build_looped_music_segments(5.0, 25.0, 45.0)
    assert single == [(5.0, 25.0, 0.0, 0.0)]

    no_loop = build_looped_music_segments(
        0.0,
        120.0,
        45.0,
        loop=False,
    )
    assert no_loop == [(0.0, 45.0, 0.0, 0.0)]

    with pytest.raises(ValueError, match="audio_track_too_short"):
        build_looped_music_segments(0.0, 10.0, 0.2)


def test_suggest_audio_cues_music_broll_and_gaps(tmp_path: Path) -> None:
    transcript = _transcript(
        [
            _sentence(0, 2.0, 5.0, "são 3 erros graves"),
            _sentence(1, 12.0, 15.0, "Atenção: segredo importante!"),
            _sentence(2, 30.0, 33.0, "linha calma do roteiro"),
            _sentence(3, 44.0, 47.0, "mais 42 resultados finais"),
        ],
        duration=60.0,
    )
    broll_manifest = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="broll_one",
                stage="broll",
                kind="video",
                path="/tmp/broll.mp4",
                start_sec=20.0,
                end_sec=24.0,
                duration_sec=4.0,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    plan_path = tmp_path / "captions_plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "selected_moments": [
                    {"start_sec": 38.0, "is_hook": True}
                ],
                "chunks": [{"start_sec": 38.0}],
            }
        ),
        encoding="utf-8",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll_manifest,
        captions_plan_path=plan_path,
        max_sfx=5,
        min_sfx_gap_sec=6.0,
    )
    music = [cue for cue in cues if cue.kind == "music"]
    sfx = [cue for cue in cues if cue.kind == "sfx"]
    assert len(music) == 1
    assert music[0].start_sec == 0.0
    assert music[0].end_sec == 60.0
    assert "ambient instrumental" in music[0].suggested_queries
    # B-roll manifest present: only real visual-change anchors cue,
    # never invented midpoints (buckets 24-36 and 48-60 stay empty).
    assert len(sfx) == 1
    assert sfx[0].start_sec == 20.0
    assert sfx[0].category == "whoosh"
    assert all(
        cue.category in {"whoosh", "click", "pop", "hit"} for cue in sfx
    )
    assert {
        query
        for cue in sfx
        for query in cue.suggested_queries
    } <= {
        query
        for spec in SFX_TAXONOMY.values()
        for query in spec["queries"]
    }
    for previous, following in zip(sfx, sfx[1:], strict=False):
        assert following.start_sec - previous.start_sec >= 6.0

    only_music = suggest_audio_cues(transcript, max_sfx=0)
    assert [cue.kind for cue in only_music] == ["music"]


def test_build_normalized_dialogue_wav_batches_twenty_clips(
    tmp_path: Path,
) -> None:
    video = _make_video(
        tmp_path / "batch20.mp4",
        seconds=20.0,
        volume_db=-10,
    )
    base = base_timeline_from_video(video)
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 15,
            source_in_frame=index * 15,
            duration_frames=15,
            av_group_key=f"cut-{index}",
        )
        for index in range(20)
    ]
    batched = base.model_copy(
        update={
            "tracks": [
                KdenliveTrackSpec(
                    name="A1",
                    kind="audio",
                    clips=clips,
                )
            ]
        }
    )

    built = build_normalized_dialogue_wav(
        batched,
        tmp_path / "dialogue_batch20.wav",
    )

    assert abs(built["duration_sec"] - 10.0) <= 0.25
    assert built["measured_lufs"] is not None
    assert built["channels"] == 2


def test_build_normalized_dialogue_wav(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "quiet_norm.mp4", volume_db=-7)
    dest = tmp_path / "dialogue_a1_norm.wav"
    built = build_normalized_dialogue_wav(
        base_timeline_from_video(video),
        dest,
    )
    assert Path(built["path"]) == dest.resolve()
    assert abs(built["duration_sec"] - 4.0) <= 0.25
    assert built["sample_rate"] == 48000
    assert built["channels"] == 2
    assert built["measured_lufs"] is not None
    assert abs(built["measured_lufs"] - (-16.0)) <= 2.5


def test_suggest_audio_cues_uniform_distribution_900s() -> None:
    transcript = _transcript(
        [
            _sentence(0, 0.0, 4.0, "gancho inicial forte aqui"),
            _sentence(1, 450.0, 454.0, "Atenção: segredo importante!"),
            _sentence(2, 890.0, 894.0, "fechamento calmo final agora"),
        ],
        duration=900.0,
    )

    cues = suggest_audio_cues(
        transcript,
        max_sfx=10,
        min_sfx_gap_sec=6.0,
    )

    music = [cue for cue in cues if cue.kind == "music"]
    sfx = [cue for cue in cues if cue.kind == "sfx"]
    assert len(music) == 1
    assert music[0].suggested_queries == [
        "ambient instrumental",
        "electronic instrumental",
        "piano instrumental",
    ]
    assert len(sfx) == 10
    starts = [cue.start_sec for cue in sfx]
    assert starts[0] < 90.0
    assert starts[-1] >= 810.0
    for bucket in range(10):
        assert any(
            bucket * 90.0 <= start < (bucket + 1) * 90.0
            for start in starts
        ), f"bucket {bucket} sem SFX: {starts}"
    for previous, following in zip(sfx, sfx[1:], strict=False):
        assert following.start_sec - previous.start_sec >= 6.0
    assert {
        query
        for cue in sfx
        for query in cue.suggested_queries
    } <= {
        query
        for spec in SFX_TAXONOMY.values()
        for query in spec["queries"]
    }


def test_sfx_placement_aliases_and_defaults() -> None:
    from vf_audio.models import SfxPlacement

    aliased = SfxPlacement(
        asset_id="s1",
        local_path="/tmp/x.wav",
        start_sec=2.0,
        duration_sec=1.0,
    )
    assert aliased.at_sec == 2.0
    assert aliased.max_duration_sec == 1.0
    assert aliased.gain_db == -18.0
    assert aliased.category == "whoosh"

    both = SfxPlacement(
        asset_id="s2",
        local_path="/tmp/x.wav",
        at_sec=2.0,
        start_sec=9.0,
        end_sec=3.5,
    )
    assert both.at_sec == 2.0
    assert both.max_duration_sec == 1.5


def test_suggest_cues_anchored_to_visual_changes() -> None:
    from vf_audio.cues import SFX_TAXONOMY, suggest_audio_cues

    assert all(
        -28.0 <= spec["gain_db"] <= -14.0
        for spec in SFX_TAXONOMY.values()
    )

    def _sentence(sid: int, start: float, end: float, text: str):
        return EditedSentence(
            id=sid,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            text=text,
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start,
                    edited_end_sec=end,
                    source_start_sec=start,
                    source_end_sec=end,
                )
                for word in text.split()
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/x.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=30.0,
        sentences=[
            _sentence(0, 0.0, 3.0, "ola mundo"),
            _sentence(1, 10.0, 13.0, "numero 42 aqui"),
        ],
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=5.0,
                end_sec=9.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            )
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m1.webm",
                start_sec=15.0,
                end_sec=19.0,
                duration_sec=4.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            ),
            AssetEntry(
                asset_id="m2",
                stage="motion",
                kind="video",
                path="/tmp/m2.mp4",
                start_sec=22.0,
                end_sec=26.0,
                duration_sec=4.0,
                z_hint=15,
                approved=True,
                meta={"corners": {"tl_x": 0.1}},
            ),
        ],
        kdenlive_path="",
        created_at_utc="2026-01-01T00:00:00Z",
        meta={
            "v1_camera_fx": [
                {
                    "asset_id": "fx",
                    "start_sec": 27.0,
                    "end_sec": 28.0,
                    "effect": "snap_zoom_in",
                }
            ]
        },
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    by_start = {
        round(cue.start_sec, 1): cue
        for cue in cues
        if cue.kind == "sfx"
    }
    assert by_start[5.0].category == "whoosh"
    assert by_start[5.0].reason == "broll_transition"
    assert by_start[15.0].category == "hit"
    assert by_start[22.0].category == "whoosh"  # basic_only: perspective
    assert by_start[27.0].category == "whoosh"
    assert by_start[27.0].reason == "motion_camera_fx"
    for cue in cues:
        if cue.kind == "sfx":
            assert -20.0 <= cue.gain_db <= -14.0


def test_loop_segments_minus_one_frame_margin() -> None:
    import math

    segments = build_looped_music_segments(
        0.0,
        12.0,
        3.355,
        loop=True,
        fps_num=60,
        fps_den=1,
    )
    usable_frames = math.floor(3.355 * 60)
    assert usable_frames == 201
    for seg_start, seg_end, _fi, _fo in segments:
        assert round((seg_end - seg_start) * 60) <= usable_frames + 1
    assert segments[0][1] == pytest.approx(201 / 60, abs=0.01)


def test_measure_dialogue_gain_db_batched_extraction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    import vf_audio.dialogue as dialogue_module

    source = tmp_path / "tone.wav"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=20",
            "-c:a",
            "pcm_s16le",
            str(source),
        ],
        timeout=120.0,
        stage="audio_batch_measure_src",
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 30,
            source_in_frame=index * 60,
            duration_frames=30,
            av_group_key=f"c{index}",
        )
        for index in range(5)
    ]
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=5.0,
        profile=KdenliveProfile(
            width=1280, height=720, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=600,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
                audio_index=0,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips)
        ],
    )
    baseline = dialogue_module.measure_dialogue_gain_db(timeline)

    original_run = dialogue_module.run_ffmpeg_safe
    extract_calls = {"count": 0}

    def counting_run(argv, **kwargs):
        if kwargs.get("stage") == "vf_audio_dialogue_batch_extract":
            extract_calls["count"] += 1
        return original_run(argv, **kwargs)

    monkeypatch.setattr(
        dialogue_module, "run_ffmpeg_safe", counting_run
    )
    measured = dialogue_module.measure_dialogue_gain_db(timeline)
    assert extract_calls["count"] == 1
    assert measured["skipped"] is False
    assert measured["dialogue_gain_db"] == baseline["dialogue_gain_db"]
    assert measured["measured_lufs"] == baseline["measured_lufs"]


def test_voice_polish_clean_and_broadcast_loudness(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "polish.mp4", volume_db=-7)
    base = base_timeline_from_video(video)
    for preset in ("clean", "broadcast"):
        built = build_normalized_dialogue_wav(
            base,
            tmp_path / f"polished_{preset}.wav",
            voice_polish=preset,
        )
        assert built["voice_polish"] == preset
        assert built["measured_lufs"] is not None
        assert -17.5 <= built["measured_lufs"] <= -14.5
        assert built["true_peak_dbtp"] is not None
        assert built["true_peak_dbtp"] <= -1.0


def test_analyze_sfx_envelope_leading_silence_and_peak(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    from vf_audio.ducking import analyze_sfx_envelope

    sample_rate = 48000
    samples = np.zeros(int(1.5 * sample_rate), dtype=np.float64)
    burst_start = int(0.55 * sample_rate)
    burst_end = int(0.75 * sample_rate)
    samples[burst_start:burst_end] = (
        np.sin(
            2
            * np.pi
            * 880
            * np.arange(burst_end - burst_start)
            / sample_rate
        )
        * 0.8
    )
    path = tmp_path / "whoosh.wav"
    with wav_module.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(
            (samples * 32767).astype("<i2").tobytes()
        )
    leading, peak_offset = analyze_sfx_envelope(path)
    assert leading == pytest.approx(0.55, abs=0.03)
    assert peak_offset == pytest.approx(0.035, abs=0.03)

    silent = tmp_path / "silent.wav"
    with wav_module.open(str(silent), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(np.zeros(4800, dtype="<i2").tobytes())
    assert analyze_sfx_envelope(silent) == (0.0, 0.0)


def test_suggest_cues_visual_manifests_only_basic_at_visual_starts() -> None:
    from vf_audio.cues import BASIC_SFX_CATEGORIES, suggest_audio_cues

    transcript = _transcript(
        [
            _sentence(0, 0.0, 3.0, "gancho inicial generico"),
            _sentence(1, 50.0, 54.0, "numero 42 importante aqui"),
            _sentence(2, 80.0, 84.0, "atencao segredo final"),
        ],
        duration=100.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=10.0,
                end_sec=14.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m.webm",
                start_sec=60.0,
                end_sec=64.0,
                duration_sec=4.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    sfx = [cue for cue in cues if cue.kind == "sfx"]
    assert {cue.category for cue in sfx} <= set(BASIC_SFX_CATEGORIES)
    starts = {cue.start_sec for cue in sfx}
    # Visual starts (10, 60) plus the motion block end (64) only.
    assert starts <= {10.0, 60.0, 64.0}
    assert 10.0 in starts and 60.0 in starts
    assert all(cue.start_sec >= 0.5 for cue in sfx)
    assert all(cue.reason != "uniform_distribution" for cue in sfx)


def test_tight_adaptive_no_pumping_on_short_pauses() -> None:
    keyframes = build_ducking_keyframes(
        0.0,
        12.0,
        [(0.0, 3.0), (3.25, 6.0), (6.25, 9.0)],
        fps_num=30,
        fps_den=1,
        ducking_mode="tight_adaptive",
    )
    # Pauses of 0.25 s never rise back to base gain (-18 dB).
    between = [
        item
        for item in keyframes
        if 90 < int(item["frame_offset"]) < 270  # type: ignore[arg-type]
    ]
    assert all(float(item["db"]) == -30.0 for item in between)  # type: ignore[arg-type]
    base_frames = [
        int(item["frame_offset"])  # type: ignore[arg-type]
        for item in keyframes
        if float(item["db"]) == -18.0  # type: ignore[arg-type]
    ]
    assert base_frames == [284]  # only after the final interval


def test_tight_adaptive_breath_smooth_envelope() -> None:
    keyframes = build_ducking_keyframes(
        0.0,
        30.0,
        [(0.0, 25.0)],
        fps_num=30,
        fps_den=1,
        ducking_mode="tight_adaptive",
        breath_points_sec=[10.0],
    )
    by_frame = {
        int(item["frame_offset"]): float(item["db"])  # type: ignore[arg-type]
        for item in keyframes
    }
    # Elevated plateau at duck+4.5 = -25.5 around the breath point,
    # with duck-level points 0.35 s before/after the ramps.
    assert by_frame[300] == -25.5
    assert by_frame[312] == -25.5
    assert by_frame[290] == -30.0 or by_frame[289] == -30.0
    assert by_frame[322] == -30.0 or by_frame[323] == -30.0
    # No single-frame jump: consecutive keyframe deltas near the
    # breath are the ramp steps, never duck->elevated in one frame.
    frames_sorted = sorted(by_frame)
    for prev, cur in zip(frames_sorted, frames_sorted[1:], strict=False):
        if 280 <= cur <= 330:
            assert abs(by_frame[cur] - by_frame[prev]) <= 4.5


def test_cues_skip_broll_suppressed_by_motion_v3() -> None:
    from vf_audio.cues import suggest_audio_cues

    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "frase generica inicial aqui")],
        duration=100.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b_suppressed",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=10.0,
                end_sec=13.0,
                duration_sec=3.0,
                z_hint=10,
                approved=True,
            ),
            AssetEntry(
                asset_id="b_kept",
                stage="broll",
                kind="video",
                path="/tmp/b2.mp4",
                start_sec=30.0,
                end_sec=34.0,
                duration_sec=4.0,
                z_hint=10,
                approved=True,
            ),
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m.webm",
                start_sec=9.0,
                end_sec=15.0,
                duration_sec=6.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    sfx_starts = {cue.start_sec for cue in cues if cue.kind == "sfx"}
    assert 10.0 not in sfx_starts
    assert 30.0 in sfx_starts
    assert 9.0 in sfx_starts


def test_cues_bucket_tie_prefers_motion_over_broll() -> None:
    from vf_audio.cues import suggest_audio_cues

    transcript = _transcript(
        [_sentence(0, 0.0, 4.0, "frase generica inicial aqui")],
        duration=100.0,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=10.0,
                end_sec=12.0,
                duration_sec=2.0,
                z_hint=10,
                approved=True,
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/x.mp4",
        assets=[
            AssetEntry(
                asset_id="m1",
                stage="motion",
                kind="video",
                path="/tmp/m.webm",
                start_sec=13.0,
                end_sec=15.0,
                duration_sec=2.0,
                z_hint=20,
                approved=True,
                meta={"template": "kpi_counter"},
            )
        ],
        created_at_utc="2026-01-01T00:00:00Z",
    )
    cues = suggest_audio_cues(
        transcript,
        broll_manifest=broll,
        motion_manifest=motion,
        max_sfx=10,
        min_sfx_gap_sec=1.0,
    )
    in_bucket = [
        cue
        for cue in cues
        if cue.kind == "sfx" and 10.0 <= cue.start_sec < 20.0
    ]
    assert len(in_bucket) == 1
    assert in_bucket[0].start_sec == 13.0
    assert in_bucket[0].category == "hit"


def test_ducking_keyframes_use_audio_envelope_pauses() -> None:
    from vf_core.contracts import AudioEnvelope

    bins = [-20.0] * 200 + [-60.0] * 200 + [-20.0] * 200
    envelope = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=bins)
    with_envelope = build_ducking_keyframes(
        0.0,
        6.0,
        [(0.0, 6.0)],
        fps_num=30,
        fps_den=1,
        audio_envelope=envelope,
    )
    by_offset = {
        int(item["frame_offset"]): float(item["db"])
        for item in with_envelope
    }
    assert any(
        db == -18.0 and offset >= 75
        for offset, db in by_offset.items()
    )
    without = build_ducking_keyframes(
        0.0, 6.0, [(0.0, 6.0)], fps_num=30, fps_den=1
    )
    assert all(float(item["db"]) == -30.0 for item in without[1:])


def test_build_speech_intervals_from_envelope() -> None:
    from vf_core.contracts import AudioEnvelope

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=6.0,
                source_start_sec=0.0,
                source_end_sec=6.0,
                text="fala continua",
                words=[
                    EditedWord(
                        word="fala",
                        edited_start_sec=0.0,
                        edited_end_sec=6.0,
                        source_start_sec=0.0,
                        source_end_sec=6.0,
                    )
                ],
            )
        ],
    )
    envelope = AudioEnvelope(
        noise_floor_db=-55.0,
        rms_db_10ms=([-20.0] * 200 + [-60.0] * 200 + [-20.0] * 200),
    )
    intervals = build_speech_intervals(
        transcript, audio_envelope=envelope
    )
    assert len(intervals) == 2
    assert intervals[0][0] == pytest.approx(0.0)
    assert intervals[0][1] == pytest.approx(2.0, abs=0.05)
    assert intervals[1][0] == pytest.approx(4.0, abs=0.05)
    empty = AudioEnvelope(noise_floor_db=-55.0, rms_db_10ms=[])
    fallback = build_speech_intervals(
        transcript, audio_envelope=empty
    )
    assert fallback == [(0.0, 6.0)]


def test_ducking_envelope_short_pause_no_pumping() -> None:
    from vf_core.contracts import AudioEnvelope

    # Speech 0-2s, short pause 0.6s, speech 2.6-5.7s, tail pause 0.3s.
    bins = (
        [-20.0] * 200
        + [-60.0] * 60
        + [-20.0] * 310
        + [-60.0] * 30
    )
    envelope = AudioEnvelope(
        noise_floor_db=-55.0, rms_db_10ms=bins
    )
    keyframes = build_ducking_keyframes(
        0.0,
        6.0,
        [(0.0, 6.0)],
        fps_num=30,
        fps_den=1,
        audio_envelope=envelope,
    )
    by_offset = {
        int(item["frame_offset"]): float(item["db"])
        for item in keyframes
    }
    # No return to base gain during the 0.6 s pause (frames 60-78).
    for offset in range(60, 79):
        if offset in by_offset:
            assert by_offset[offset] == -30.0
    # No rise in the last 0.40 s (frames >= 168).
    for offset, db in by_offset.items():
        if offset >= 168:
            assert db == -30.0


def test_ducking_sentence_path_unified_anti_pumping() -> None:
    # Pause of 0.55 s between sentences: stays ducked (no rise).
    keyframes = build_ducking_keyframes(
        0.0,
        6.0,
        [(1.0, 3.0), (3.55, 5.0)],
        fps_num=30,
        fps_den=1,
    )
    by_offset = {
        int(item["frame_offset"]): float(item["db"])
        for item in keyframes
    }
    for offset in range(90, 107):
        if offset in by_offset:
            assert by_offset[offset] == -30.0

    # Tail pause of 0.30 s: never rises in the final 0.50 s.
    tail = build_ducking_keyframes(
        0.0,
        2.4,
        [(1.0, 2.1)],
        fps_num=30,
        fps_den=1,
    )
    tail_by_offset = {
        int(item["frame_offset"]): float(item["db"]) for item in tail
    }
    for offset, db in tail_by_offset.items():
        if offset >= 57:
            assert db == -30.0


def test_build_normalized_dialogue_wav_cache_reuse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_audio import dialogue as dialogue_module

    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "sharedcache")
    )
    video = _make_video(tmp_path / "quiet_cache.mp4", volume_db=-7)
    base = base_timeline_from_video(video)
    dest1 = tmp_path / "one" / "dialogue_a1_norm.wav"
    dest2 = tmp_path / "two" / "dialogue_a1_norm.wav"
    calls = {"count": 0}
    real_run = dialogue_module.run_ffmpeg_safe

    def counting_run(*args, **kwargs):
        calls["count"] += 1
        return real_run(*args, **kwargs)

    monkeypatch.setattr(
        dialogue_module, "run_ffmpeg_safe", counting_run
    )
    first = build_normalized_dialogue_wav(base, dest1)
    assert dest1.is_file()
    assert calls["count"] > 0
    after_first = calls["count"]
    second = build_normalized_dialogue_wav(base, dest2)
    assert dest2.is_file()
    assert calls["count"] == after_first
    assert second["measured_lufs"] == first["measured_lufs"]
````

## File: vf-audio/tests/test_audio_phase3_kdenlive_e2e.py
````python
from __future__ import annotations

import json
import math
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from vf_core.audio import measure_loudness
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
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt

from vf_audio.pipeline import apply_audio_project, render_audio_kdenlive

WIDTH = 1280
HEIGHT = 720
FPS = 30


def _make_video(
    path: Path,
    *,
    seconds: float = 6.0,
    speech: bool = True,
) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    if speech:
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
        ]
        audio_filter = [
            "-af",
            "volume=-7dB,volume=enable='between(t,2,4)':eval=frame",
        ]
    else:
        audio_input = [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=mono:sample_rate=48000",
        ]
        audio_filter = []
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=blue:s={WIDTH}x{HEIGHT}:d={seconds}:r={FPS}",
            *audio_input,
            *audio_filter,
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
            str(path),
        ],
        timeout=120.0,
        stage="audio_e2e_video",
    )
    return path


def _make_tone_wav(
    path: Path,
    *,
    seconds: float,
    freq: int,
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
            f"sine=frequency={freq}:sample_rate=44100:duration={seconds}",
            "-ac",
            "1",
            "-ar",
            "44100",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        timeout=120.0,
        stage="audio_e2e_tone",
    )
    return path


def _transcript(video: Path) -> EditedTranscript:
    words = [
        EditedWord(
            word="fala",
            edited_start_sec=2.0,
            edited_end_sec=3.0,
            source_start_sec=2.0,
            source_end_sec=3.0,
        ),
        EditedWord(
            word="simulada",
            edited_start_sec=3.0,
            edited_end_sec=4.0,
            source_start_sec=3.0,
            source_end_sec=4.0,
        ),
    ]
    return EditedTranscript(
        source_video=str(video.resolve()),
        width=WIDTH,
        height=HEIGHT,
        fps_num=FPS,
        fps_den=1,
        edited_duration_sec=6.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=2.0,
                edited_end_sec=4.0,
                source_start_sec=2.0,
                source_end_sec=4.0,
                text="fala simulada",
                words=words,
            )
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
                    "Dialogue: 0,0:00:02.00,0:00:04.00,Test,,0,0,0,,"
                    "FALA SIMULADA"
                ),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job(
    tmp_path: Path,
    video: Path,
    *,
    with_layers: bool,
) -> tuple[Path, Path]:
    work = tmp_path / "job"
    work.mkdir(parents=True, exist_ok=True)
    frames = 180
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video.resolve()),
        edited_duration_sec=6.0,
        profile=KdenliveProfile(
            width=WIDTH,
            height=HEIGHT,
            fps_num=FPS,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video.resolve()),
                kind="video",
                duration_frames=frames,
                width=WIDTH,
                height=HEIGHT,
                fps_num=FPS,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = work / "base_timeline.json"
    write_json_atomic(base_path, base)
    transcript_path = work / "edited_transcript.json"
    write_json_atomic(transcript_path, _transcript(video))
    manifests: dict[str, str] = {}
    completed = ["cut"]
    if with_layers:
        ass_path = _write_ass(work / "captions.ass")
        captions = StageManifest(
            stage="captions",
            base_video=str(video.resolve()),
            assets=[
                AssetEntry(
                    asset_id="captions_ass",
                    stage="captions",
                    kind="subtitle",
                    path=str(ass_path.resolve()),
                    start_sec=2.0,
                    end_sec=4.0,
                    duration_sec=2.0,
                    z_hint=40,
                )
            ],
            created_at_utc=datetime.now(UTC).isoformat(),
        )
        captions_path = work / "manifests" / "captions.json"
        write_json_atomic(captions_path, captions)
        broll_file = work / "broll_dummy.mp4"
        broll_file.write_bytes(b"dummy broll")
        broll = StageManifest(
            stage="broll",
            base_video=str(video.resolve()),
            assets=[
                AssetEntry(
                    asset_id="broll_one",
                    stage="broll",
                    kind="video",
                    path=str(broll_file.resolve()),
                    start_sec=0.5,
                    end_sec=2.0,
                    duration_sec=1.5,
                    meta={"asset_duration_frames": 90},
                )
            ],
            created_at_utc=datetime.now(UTC).isoformat(),
        )
        broll_path = work / "manifests" / "broll.json"
        write_json_atomic(broll_path, broll)
        manifests = {
            "captions": str(captions_path.resolve()),
            "broll": str(broll_path.resolve()),
        }
        completed.extend(["captions", "broll"])
    job = JobState(
        job_id="audio-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=completed,
        manifests=manifests,
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path, ass_path if with_layers else work / "captions.ass"


def _xml_property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _extract_audio(path: Path) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    completed = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return np.frombuffer(completed.stdout, dtype=np.float32).copy()


def _rms_db_between(
    samples: np.ndarray,
    start_sec: float,
    end_sec: float,
) -> float:
    start = int(start_sec * 48000)
    end = int(end_sec * 48000)
    window = samples[start:end]
    rms = float(np.sqrt(np.mean(np.square(window))))
    return 20.0 * math.log10(max(rms, 1e-12))


@pytest.mark.integration
def test_apply_audio_cumulative_envelope_no_mp4(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    music_wav = _make_tone_wav(
        tmp_path / "music.wav",
        seconds=3.0,
        freq=220,
    )
    sfx_wav = _make_tone_wav(
        tmp_path / "whoosh.wav",
        seconds=0.5,
        freq=880,
    )
    job_path, ass_path = _job(tmp_path, video, with_layers=True)
    output = tmp_path / "audio out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.2,
                "fade_out_sec": 0.2,
                "title": "Cama musical",
            }
        ],
        sfx=[
            {
                "asset_id": "whoosh_sfx",
                "local_path": str(sfx_wav),
                "at_sec": 1.5,
                "gain_db": -10.0,
                "reason": "whoosh soft",
            }
        ],
        normalize_dialogue=True,
    )
    assert not list(output.rglob("*.mp4"))
    assert result.music_count == 1
    assert result.sfx_count == 1
    assert result.approved_count == 2
    assert result.dialogue_gain_db is not None
    assert result.dialogue_mode_used in {"track_gain", "normalized_wav"}
    assert result.measured_lufs is not None
    assert Path(result.review_html_path).is_file()
    review = Path(result.review_html_path).read_text(encoding="utf-8")
    assert "Cama musical" in review
    assert "whoosh soft" in review

    job = read_json_model(Path(result.job_state_path), JobState)
    assert job.completed_stages == ["cut", "captions", "broll", "audio"]
    assert set(job.manifests) == {"captions", "broll", "audio"}
    for stage in ("captions", "broll"):
        manifest = read_json_model(
            Path(job.manifests[stage]),
            StageManifest,
        )
        assert manifest.stage == stage

    manifest = read_json_model(
        Path(result.manifest_path),
        StageManifest,
    )
    assert manifest.stage == "audio"
    assert manifest.meta["dialogue_gain_db"] == result.dialogue_gain_db
    assert manifest.meta["dialogue_mode"] == result.dialogue_mode_used
    assert manifest.meta["dialogue_wav_path"] == result.dialogue_wav_path
    assert manifest.meta["target_lufs"] == -16.0
    music_entries = [
        asset for asset in manifest.assets if asset.kind == "music"
    ]
    sfx_entries = [
        asset for asset in manifest.assets if asset.kind == "sfx"
    ]
    assert len(music_entries) == 2
    assert len(sfx_entries) == 1
    for entry in music_entries:
        assert Path(entry.path).is_file()
        assert entry.meta["volume_keyframes"]
        assert entry.meta["asset_duration_frames"] == 90
    assert sfx_entries[0].meta["gain_db"] == -10.0
    for entry in music_entries:
        prepared_lufs, _tp = measure_loudness(Path(entry.path))
        # Bed is normalized to the dialogue target; placement gains
        # live in the absolute volume keyframes.
        assert prepared_lufs == pytest.approx(-16.0, abs=2.0)
        for frame in entry.meta["volume_keyframes"]:
            assert -30.0 <= float(frame["db"]) <= -18.0
    prepared = list((output / "assets" / "audio").glob("*.wav"))
    assert len(prepared) >= 2

    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["audio_tracks"] == 3
    assert report["video_tracks"] == 2
    assert report["subtitle_file"] == (
        f"{Path(result.kdenlive_path).name}.ass"
    )

    root = ET.parse(result.kdenlive_path).getroot()
    gain_levels = {
        _xml_property(item, "level")
        for item in root.findall(".//tractor/filter")
        if _xml_property(item, "mlt_service") == "volume"
    }
    if result.dialogue_mode_used == "track_gain":
        assert f"{result.dialogue_gain_db:.2f}" in gain_levels
    else:
        assert result.dialogue_wav_path
        assert Path(result.dialogue_wav_path).is_file()

    # music loop segments share a single Project Bin asset
    producers = {
        element.get("id") or "": element
        for element in root
        if element.get("id")
    }
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    music_filename = Path(music_entries[0].path).name
    bin_hits = 0
    for entry in main_bin.findall("entry"):
        producer = producers.get(entry.get("producer") or "")
        if producer is not None and _xml_property(
            producer, "resource"
        ).endswith(music_filename):
            bin_hits += 1
    assert bin_hits == 1

    original = read_json_model(job_path, JobState)
    assert original.completed_stages == ["cut", "captions", "broll"]


@pytest.mark.integration
def test_ducking_rms_real_melt(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the ducking render test"
        )
    video = _make_video(tmp_path / "silent.mp4", speech=False)
    music_wav = _make_tone_wav(
        tmp_path / "music.wav",
        seconds=6.0,
        freq=220,
    )
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "duck out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.05,
                "fade_out_sec": 0.05,
            }
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    assert not list(output.rglob("*.mp4"))
    rendered = render_audio_kdenlive(
        Path(result.kdenlive_path),
        tmp_path / "ducked.mp4",
        mode="preview",
        use_nvenc=False,
    )
    samples = _extract_audio(Path(rendered.output_path))
    outside_db = _rms_db_between(samples, 0.3, 1.3)
    inside_db = _rms_db_between(samples, 2.5, 3.5)
    assert inside_db - outside_db <= -6.0


def test_apply_audio_validation_errors(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "tone.wav", seconds=3.0, freq=220)
    job_path, _ass = _job(tmp_path, video, with_layers=False)

    with pytest.raises(ValueError, match="missing_audio_input"):
        apply_audio_project(
            output_dir=tmp_path / "missing-input",
            music=[
                {
                    "asset_id": "music_bed",
                    "local_path": str(tone),
                }
            ],
        )
    with pytest.raises(ValueError, match="empty_audio_plan"):
        apply_audio_project(
            output_dir=tmp_path / "empty",
            job_state_path=job_path,
            normalize_dialogue=False,
        )
    missing_output = tmp_path / "missing-asset"
    with pytest.raises(FileNotFoundError, match="audio_asset_missing"):
        apply_audio_project(
            output_dir=missing_output,
            job_state_path=job_path,
            music=[
                {
                    "asset_id": "music_bed",
                    "local_path": str(tmp_path / "missing.wav"),
                }
            ],
        )
    assert not missing_output.exists()
    with pytest.raises(ValueError, match="sfx_out_of_bounds"):
        apply_audio_project(
            output_dir=tmp_path / "sfx-out",
            job_state_path=job_path,
            sfx=[
                {
                    "asset_id": "whoosh_sfx",
                    "local_path": str(tone),
                    "at_sec": 6.0,
                }
            ],
            normalize_dialogue=False,
        )


def test_apply_audio_unapproved_music_and_long_track(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=False)
    long_tone = _make_tone_wav(
        tmp_path / "long.wav",
        seconds=8.0,
        freq=220,
    )
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    rejected = apply_audio_project(
        output_dir=tmp_path / "rejected out",
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(long_tone),
                "approved": False,
                "title": "Musica rejeitada",
            }
        ],
        normalize_dialogue=False,
    )
    manifest = read_json_model(
        Path(rejected.manifest_path),
        StageManifest,
    )
    assert manifest.assets
    assert all(not asset.approved for asset in manifest.assets)
    assert len(manifest.assets) == 1
    assert manifest.assets[0].end_sec == 6.0
    report = validate_kdenlive_file(Path(rejected.kdenlive_path))
    assert report["ok"] is True
    assert report["audio_tracks"] == 1
    review = Path(rejected.review_html_path).read_text(encoding="utf-8")
    assert "Musica rejeitada" in review


def _make_crest_video(path: Path) -> Path:
    # Quiet continuous tone (about -29 LUFS) plus short full-scale
    # impulses every 0.5 s: integrated loudness stays low while the
    # true peak sits near -2 dBTP, so linear gain cannot reach -16 LUFS.
    import wave

    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 48000
    total_samples = sample_rate * 6
    moments = np.arange(total_samples) / sample_rate
    samples = 0.05 * np.sin(2 * np.pi * 440 * moments)
    impulse = 0.79 * np.exp(-np.arange(3) * 1.5)
    for start in range(0, total_samples, sample_rate // 2):
        samples[start : start + 3] += impulse
    samples = np.clip(samples, -1.0, 1.0)
    wav_path = path.with_suffix(".wav")
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(
            (samples * 32767).astype(np.int16).tobytes()
        )
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=6:r=30",
            "-i",
            str(wav_path),
            "-map",
            "0:v",
            "-map",
            "1:a",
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
            str(path),
        ],
        timeout=120.0,
        stage="audio_crest_video",
    )
    return path


def test_dialogue_auto_uses_normalized_wav_when_peak_limited(
    tmp_path: Path,
) -> None:
    video = _make_crest_video(tmp_path / "crest.mp4")
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "auto norm out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="auto",
    )
    assert result.dialogue_mode_used == "normalized_wav"
    assert result.dialogue_gain_db == 0.0
    assert result.dialogue_wav_path.endswith("dialogue_a1_norm.wav")
    wav_path = Path(result.dialogue_wav_path)
    assert wav_path.is_file()
    measured_lufs, true_peak = measure_loudness(wav_path)
    assert -19.0 <= measured_lufs <= -13.0
    assert true_peak <= -1.0
    assert not list(output.rglob("*.mp4"))
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 1


def test_dialogue_track_gain_peak_limited_misses_target(
    tmp_path: Path,
) -> None:
    video = _make_crest_video(tmp_path / "crest_track.mp4")
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "track gain out"

    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        normalize_dialogue=True,
        dialogue_mode="track_gain",
    )

    assert result.dialogue_mode_used == "track_gain"
    assert result.measured_lufs is not None
    assert result.true_peak_dbtp is not None
    assert result.effective_lufs is not None
    assert result.effective_lufs <= -17.5
    assert result.target_reached is False
    assert "dialogue_lufs_target_not_reached" in result.warnings
    manifest = json.loads(
        Path(result.manifest_path).read_text(encoding="utf-8")
    )
    assert manifest["meta"]["target_reached"] is False
    assert manifest["meta"]["true_peak_dbtp"] is not None
    assert manifest["meta"]["effective_lufs"] is not None
    assert Path(result.kdenlive_path).name == "crest_track_final.kdenlive"
    assert (
        output / "stages" / "crest_track_audio.kdenlive"
    ).is_file()


def test_apply_audio_by_candidate_id(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "tone.wav", seconds=1.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "candidate out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "sfx-whoosh-1": {
                    "local_path": str(tone.resolve()),
                    "kind": "sfx",
                    "provider": "openverse",
                    "title": "Whoosh transition",
                    "creator": "Ada Lovelace",
                    "license": "CC0",
                    "license_version": "",
                    "source_url": "https://ov.test/whoosh",
                    "duration_sec": 1.5,
                }
            }
        ),
        encoding="utf-8",
    )

    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": "whoosh_sfx",
                "candidate_id": "sfx-whoosh-1",
                "at_sec": 0.5,
            }
        ],
        normalize_dialogue=False,
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    assert len(manifest.assets) == 1
    asset = manifest.assets[0]
    assert asset.kind == "sfx"
    assert asset.creator == "Ada Lovelace"
    assert asset.provider == "openverse"
    assert asset.license == "CC0"
    assert Path(asset.path).is_file()

    with pytest.raises(ValueError, match="audio_candidate_not_found"):
        apply_audio_project(
            output_dir=tmp_path / "candidate missing out",
            job_state_path=job_path,
            sfx=[
                {
                    "asset_id": "whoosh_sfx",
                    "candidate_id": "sfx-nao-existe",
                    "at_sec": 0.5,
                }
            ],
            normalize_dialogue=False,
        )


def test_music_loop_ducking_absolute_envelope(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "tone.wav", seconds=0.8, freq=440)
    job_path, _ass = _job(tmp_path, video, with_layers=False)

    result = apply_audio_project(
        output_dir=tmp_path / "loops out",
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(tone),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.05,
                "fade_out_sec": 0.05,
            }
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )

    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [
        asset for asset in manifest.assets if asset.kind == "music"
    ]
    assert len(music_assets) >= 7
    all_dbs = [
        float(frame["db"])
        for asset in music_assets
        for frame in asset.meta["volume_keyframes"]
    ]
    assert all_dbs
    assert all(-30.0 <= db <= -18.0 for db in all_dbs)
    assert any(db == -30.0 for db in all_dbs)
    last_keyframes = music_assets[-1].meta["volume_keyframes"]
    assert float(last_keyframes[-1]["db"]) <= -18.0
    assert "music_ducking_no_speech_intervals" not in result.warnings


def test_apply_music_license_from_catalog_never_downgraded(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "bed.wav", seconds=8.0, freq=220)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "license out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "mus-1": {
                    "local_path": str(tone.resolve()),
                    "kind": "music",
                    "provider": "freesound",
                    "title": "Bed One",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "source_url": "https://example.test/bed1",
                    "duration_sec": 8.0,
                },
                "mus-2": {
                    "local_path": str(tone.resolve()),
                    "kind": "music",
                    "provider": "local",
                    "title": "Bed Two",
                    "creator": "",
                    "license": "local_curated",
                    "license_version": "",
                    "source_url": "",
                    "duration_sec": 8.0,
                },
            }
        ),
        encoding="utf-8",
    )
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "bed_one",
                "candidate_id": "mus-1",
                "local_path": str(tone),
                "start_sec": 0.0,
                "end_sec": 3.0,
            },
            {
                "asset_id": "bed_two",
                "candidate_id": "mus-2",
                "local_path": str(tone),
                "start_sec": 3.5,
                "end_sec": 5.5,
                "license": "CC-BY",
                "creator": "Explicit Creator",
            },
        ],
        normalize_dialogue=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    assert by_id["bed_one"].license == "CC-BY"
    assert by_id["bed_one"].creator == "Ada Lovelace"
    assert by_id["bed_one"].provider == "freesound"
    assert by_id["bed_one"].source_url == "https://example.test/bed1"
    assert by_id["bed_two"].license == "CC-BY"
    assert by_id["bed_two"].license != "local_curated"


def test_apply_sfx_dedup_prepares_reused_sound_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_audio.pipeline as audio_pipeline

    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "whoosh.wav", seconds=1.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    original_prepare = audio_pipeline.prepare_audio_wav
    prepare_calls = {"count": 0}

    def counting_prepare(*args, **kwargs):
        prepare_calls["count"] += 1
        return original_prepare(*args, **kwargs)

    monkeypatch.setattr(
        audio_pipeline, "prepare_audio_wav", counting_prepare
    )
    result = apply_audio_project(
        output_dir=tmp_path / "sfx dedup out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": f"s{index}",
                "local_path": str(tone),
                "at_sec": at_sec,
            }
            for index, at_sec in enumerate((0.5, 2.0, 3.5))
        ],
        normalize_dialogue=False,
    )
    assert prepare_calls["count"] == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    paths = [asset.path for asset in manifest.assets if asset.kind == "sfx"]
    assert len(paths) == 3
    assert len(set(paths)) == 1


def test_apply_playlist_tight_ducking_breathes(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone_a = _make_tone_wav(tmp_path / "bed_a.wav", seconds=8.0, freq=220)
    tone_b = _make_tone_wav(tmp_path / "bed_b.wav", seconds=8.0, freq=330)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    result = apply_audio_project(
        output_dir=tmp_path / "playlist out",
        job_state_path=job_path,
        music_tracks=[
            {
                "asset_id": "track_a",
                "local_path": str(tone_a),
                "start_sec": 0.0,
                "end_sec": 6.0,
            },
            {
                "asset_id": "track_b",
                "local_path": str(tone_b),
                "start_sec": 0.0,
                "end_sec": 6.0,
            },
        ],
        ducking_mode="tight_adaptive",
        normalize_dialogue=False,
    )
    assert result.ducking_mode == "tight_adaptive"
    assert result.voice_polish == "clean"
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [
        asset for asset in manifest.assets if asset.kind == "music"
    ]
    assert music_assets
    paths = {asset.path for asset in music_assets}
    assert len(paths) == 2
    keyframe_dbs = {
        float(entry["db"])
        for asset in music_assets
        for entry in asset.meta.get("volume_keyframes", [])
    }
    assert keyframe_dbs
    assert max(keyframe_dbs) > -30.0
    assert len(keyframe_dbs) > 1


def test_apply_sfx_peak_alignment_trims_silence(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    sample_rate = 48000
    samples = np.zeros(int(1.5 * sample_rate), dtype=np.float64)
    burst_start = int(0.55 * sample_rate)
    burst_end = int(0.75 * sample_rate)
    samples[burst_start:burst_end] = (
        np.sin(
            2
            * np.pi
            * 880
            * np.arange(burst_end - burst_start)
            / sample_rate
        )
        * 0.8
    )
    sfx_wav = tmp_path / "whoosh_peak.wav"
    with wav_module.open(str(sfx_wav), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes((samples * 32767).astype("<i2").tobytes())

    result = apply_audio_project(
        output_dir=tmp_path / "peak out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": "whoosh_peak",
                "local_path": str(sfx_wav),
                "at_sec": 2.0,
                "category": "whoosh",
            }
        ],
        normalize_dialogue=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.meta["leading_silence_trimmed_sec"] > 0.30
    assert asset.meta["peak_offset_sec"] == pytest.approx(
        0.035, abs=0.03
    )
    assert asset.start_sec == pytest.approx(
        2.0 - asset.meta["peak_offset_sec"], abs=0.03
    )


def test_apply_music_without_asset_id_by_local_path(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    bed = _make_tone_wav(tmp_path / "bed_tone.wav", seconds=3.0, freq=220)
    result = apply_audio_project(
        output_dir=tmp_path / "noasset out",
        job_state_path=job_path,
        music=[{"local_path": str(bed), "title": "Sem asset id"}],
        normalize_dialogue=False,
    )
    assert result.music_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [a for a in manifest.assets if a.kind == "music"]
    assert music_assets
    # Derived from the local file stem (loop segments append _s1/_s2).
    bases = {a.asset_id.rsplit("_s", 1)[0] for a in music_assets}
    assert bases == {"bed_tone"}


def test_apply_music_candidate_id_pure_without_asset_id(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    bed = _make_tone_wav(tmp_path / "bed_cand.wav", seconds=3.0, freq=220)
    output = tmp_path / "cand out"
    output.mkdir(parents=True)
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "cand-99": {
                    "candidate_id": "cand-99",
                    "local_path": str(bed),
                    "kind": "music",
                    "provider": "local",
                    "title": "Cama catalogada",
                    "creator": "Studio",
                    "license": "local_curated",
                    "license_version": "",
                    "license_safe": True,
                    "attribution_required": False,
                    "source_url": "",
                    "download_url": "",
                    "duration_sec": 3.0,
                    "sample_rate": 48000,
                    "channels": 1,
                }
            }
        ),
        encoding="utf-8",
    )
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[{"candidate_id": "cand-99"}],
        normalize_dialogue=False,
    )
    assert result.music_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    music_assets = [a for a in manifest.assets if a.kind == "music"]
    assert music_assets
    # Derived from candidate_id; local_path resolved via catalog.
    bases = {a.asset_id.rsplit("_s", 1)[0] for a in music_assets}
    assert bases == {"cand-99"}
    assert music_assets[0].creator == "Studio"


def test_apply_sfx_long_trimmed_to_peak_window(
    tmp_path: Path,
) -> None:
    import wave as wav_module

    from vf_core.ffmpeg import probe_media

    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    long_sfx = tmp_path / "whoosh_long.wav"
    sample_rate = 48000
    total = 6 * sample_rate
    samples = bytearray(total * 2)
    for index in range(
        int(2.8 * sample_rate), int(3.2 * sample_rate)
    ):
        value = int(16000 * (1 if index % 2 == 0 else -1))
        samples[index * 2 : index * 2 + 2] = value.to_bytes(
            2, "little", signed=True
        )
    with wav_module.open(str(long_sfx), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(samples))

    result = apply_audio_project(
        output_dir=tmp_path / "trim out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": "whoosh_long",
                "local_path": str(long_sfx),
                "at_sec": 1.0,
                "max_duration_sec": 1.5,
                "category": "whoosh",
                "align_peak": True,
            }
        ],
        normalize_dialogue=False,
    )
    assert result.sfx_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.duration_sec <= 1.5
    prepared_probe = probe_media(asset.path)
    assert prepared_probe.duration_sec <= 1.6


def test_apply_inherits_profile_and_envelope_ducking(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import AudioEnvelope

    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    job = read_json_model(job_path, JobState)
    envelope = AudioEnvelope(
        noise_floor_db=-55.0,
        rms_db_10ms=([-20.0] * 200 + [-60.0] * 200 + [-20.0] * 200),
    )
    env_path = Path(job.project_dir) / "edited_audio_envelope.json"
    write_json_atomic(env_path, envelope)
    job = job.model_copy(
        update={
            "channel_profile": "bernardes_ai",
            "audio_envelope_path": str(env_path.resolve()),
        }
    )
    write_json_atomic(job_path, job)
    music_wav = _make_tone_wav(
        tmp_path / "music.wav", seconds=8.0, freq=220
    )
    result = apply_audio_project(
        output_dir=tmp_path / "out",
        job_state_path=job_path,
        music=[
            {
                "local_path": str(music_wav),
                "start_sec": 0.0,
                "end_sec": 6.0,
                "loop": False,
            }
        ],
        normalize_dialogue=False,
    )
    assert result.music_count == 1
    manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    music_assets = [a for a in manifest.assets if a.kind == "music"]
    assert music_assets
    gains = {
        float(kf["db"])
        for kf in music_assets[0].meta["volume_keyframes"]
        if isinstance(kf, dict) and "db" in kf
    }
    assert -18.0 in gains


def test_apply_voice_only_profile_normalizes_a1(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    job = read_json_model(job_path, JobState)
    job = job.model_copy(
        update={"channel_profile": "paula_simples"}
    )
    write_json_atomic(job_path, job)
    result = apply_audio_project(
        output_dir=tmp_path / "voice out",
        job_state_path=job_path,
        normalize_dialogue=True,
    )
    assert result.music_count == 0
    assert result.sfx_count == 0
    assert Path(result.kdenlive_path).is_file()
    assert Path(result.manifest_path).is_file()


@pytest.mark.integration
def test_replay_audio_project_realines_sfx(tmp_path: Path) -> None:
    from vf_audio.cues import suggest_audio_cues
    from vf_audio.pipeline import replay_audio_project

    video = _make_video(tmp_path / "base.mp4", speech=True)
    music_wav = _make_tone_wav(
        tmp_path / "music.wav", seconds=3.0, freq=220
    )
    sfx_wav = _make_tone_wav(
        tmp_path / "whoosh.wav", seconds=0.5, freq=880
    )
    job_path, _ass = _job(tmp_path, video, with_layers=True)
    output = tmp_path / "audio replay out"
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "fade_in_sec": 0.2,
                "fade_out_sec": 0.2,
            }
        ],
        sfx=[
            {
                "asset_id": "whoosh_sfx",
                "local_path": str(sfx_wav),
                "at_sec": 0.5,
                "gain_db": -10.0,
                "category": "whoosh",
            }
        ],
        normalize_dialogue=True,
    )
    first_manifest = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    assert first_manifest.meta["replay_spec"]["sfx"][0][
        "at_sec"
    ] == pytest.approx(0.5)

    job = read_json_model(Path(result.job_state_path), JobState)
    broll_path = Path(job.manifests["broll"])
    broll = read_json_model(broll_path, StageManifest)
    moved = broll.assets[0].model_copy(
        update={
            "start_sec": 3.0,
            "end_sec": 5.5,
            "duration_sec": 2.5,
        }
    )
    moved_broll = broll.model_copy(update={"assets": [moved]})
    write_json_atomic(broll_path, moved_broll)
    expected_cues = suggest_audio_cues(
        _transcript(video), broll_manifest=moved_broll, max_sfx=1
    )
    expected_start = [
        cue for cue in expected_cues if cue.kind == "sfx"
    ][0].start_sec
    assert expected_start != pytest.approx(0.5)

    replayed = replay_audio_project(Path(result.job_state_path))
    replay_manifest = read_json_model(
        Path(replayed.manifest_path), StageManifest
    )
    sfx_assets = [
        asset for asset in replay_manifest.assets if asset.kind == "sfx"
    ]
    assert sfx_assets
    assert sfx_assets[0].start_sec == pytest.approx(expected_start)

    bare_job, _unused = _job(
        tmp_path / "bare", video, with_layers=False
    )
    with pytest.raises(
        ValueError, match="audio_replay_spec_missing"
    ):
        replay_audio_project(bare_job)


def test_dialogue_broadcast_loudness_via_core_and_cache_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.envelope import base_timeline_from_video

    from vf_audio.dialogue import build_normalized_dialogue_wav

    shared_root = tmp_path / "sharedcache"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(shared_root))
    video = _make_video(tmp_path / "broadcast.mp4", speech=True)
    base = base_timeline_from_video(video)

    dest = tmp_path / "broadcast_norm.wav"
    built = build_normalized_dialogue_wav(
        base, dest, voice_polish="broadcast"
    )
    assert dest.is_file()
    lufs, _true_peak = measure_loudness(dest)
    assert abs(lufs - (-16.0)) <= 0.5
    assert built["measured_lufs"] is not None
    assert abs(float(built["measured_lufs"]) - (-16.0)) <= 0.5
    assert shared_root.exists()

    # Cache removed + disabled: the rebuild must neither read nor
    # recreate anything under _vf_cache/.
    import shutil as _shutil

    _shutil.rmtree(shared_root)
    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "1")
    dest2 = tmp_path / "broadcast_norm2.wav"
    build_normalized_dialogue_wav(base, dest2, voice_polish="broadcast")
    assert dest2.is_file()
    lufs2, _tp2 = measure_loudness(dest2)
    assert abs(lufs2 - (-16.0)) <= 0.5
    assert not shared_root.exists()


def test_apply_audio_short_job_naming_and_review_dados(
    tmp_path: Path,
) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    music_wav = _make_tone_wav(
        tmp_path / "music.wav", seconds=3.0, freq=220
    )
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    output = tmp_path / "short proj"
    state_dir = output / "_dados" / "state"
    state_dir.mkdir(parents=True)
    short_kdenlive = output / "short_01.kdenlive"
    short_kdenlive.write_text("<mlt/>", encoding="utf-8")
    job = read_json_model(job_path, JobState).model_copy(
        update={
            "project_dir": str(output),
            "layout_version": 2,
            "kdenlive_path": str(short_kdenlive.resolve()),
        }
    )
    short_job_path = state_dir / "short_01_job_state.json"
    write_json_atomic(short_job_path, job)

    result = apply_audio_project(
        output_dir=output,
        job_state_path=short_job_path,
        music=[
            {
                "asset_id": "music_bed",
                "local_path": str(music_wav),
                "loop": True,
                "base_gain_db": -18.0,
                "duck_gain_db": -30.0,
                "title": "Cama musical",
            }
        ],
        normalize_dialogue=True,
    )

    assert result.kdenlive_path == str(short_kdenlive.resolve())
    assert not list(output.glob("*_final.kdenlive"))
    assert not (output / "job_state.json").exists()
    assert not (output / "short_01_job_state.json").exists()
    review_path = output / "_dados" / "revisao" / "review_audio.html"
    assert result.review_html_path == str(review_path.resolve())
    assert review_path.is_file()
    review_text = review_path.read_text(encoding="utf-8")
    import re as _re

    relative_links = _re.findall(
        r'(?:src|href)="(\.\./[^"]+)"', review_text
    )
    assert relative_links
    for link in relative_links:
        assert (review_path.parent / link).resolve().is_file()


def test_cleanup_unused_audio_in_dados_layout(
    tmp_path: Path,
) -> None:
    from vf_audio.providers import cleanup_unused_audio_pool

    output = tmp_path / "proj"
    manifests_dir = output / "_dados" / "manifests"
    assets_dir = output / "_dados" / "assets" / "audio"
    manifests_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)
    used = assets_dir / "used.wav"
    used.write_bytes(b"used")
    unused = assets_dir / "unused.wav"
    unused.write_bytes(b"unused!")
    catalog = assets_dir / "audio_catalog.json"
    catalog.write_text("{}", encoding="utf-8")
    (manifests_dir / "audio.json").write_text(
        json.dumps(
            {
                "assets": [
                    {"path": str(used), "asset_id": "used-1"}
                ]
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_unused_audio_pool(output)

    assert result["ok"] is True
    assert used.is_file()
    assert catalog.is_file()
    assert not unused.exists()


def test_apply_sfx_repeated_same_file_warns(tmp_path: Path) -> None:
    video = _make_video(tmp_path / "base.mp4", speech=True)
    tone = _make_tone_wav(tmp_path / "click.wav", seconds=1.5, freq=880)
    job_path, _ass = _job(tmp_path, video, with_layers=False)
    result = apply_audio_project(
        output_dir=tmp_path / "sfx repeat out",
        job_state_path=job_path,
        sfx=[
            {
                "asset_id": f"s{index}",
                "local_path": str(tone),
                "at_sec": at_sec,
            }
            for index, at_sec in enumerate((0.5, 2.0, 3.5))
        ],
        normalize_dialogue=False,
    )
    assert (
        "audio_sfx_repeated_same_file:click.wav:3x"
        in result.warnings
    )


def test_replay_sfx_remap_rotates_files_per_category() -> None:
    from types import SimpleNamespace

    from vf_audio.models import SfxPlacement
    from vf_audio.pipeline import _remap_replay_sfx

    spec = [
        SfxPlacement(
            asset_id=f"s{index}",
            local_path=f"/tmp/{name}.wav",
            at_sec=float(index),
            category="click",
        )
        for index, name in enumerate(("a", "a", "b", "a"))
    ]
    cues = [
        SimpleNamespace(
            category="click",
            start_sec=float(index * 2),
            gain_db=-18.0,
            reason="",
        )
        for index in range(4)
    ]
    remapped = _remap_replay_sfx(spec, cues)
    files = [Path(item.local_path).name for item in remapped]
    assert files[0] == "a.wav"
    assert files[1] == "b.wav"
    assert files[2] == "a.wav"
    assert [item.at_sec for item in remapped] == [0.0, 2.0, 4.0, 6.0]
````

## File: vf-audio/tests/test_audio_phase4_mcp_cli_setup.py
````python
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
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
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    validate_kdenlive_file,
)

from vf_audio import mcp_server, setup_local

ROOT = Path(__file__).resolve().parents[1]


def _tone_wav(
    path: Path,
    *,
    seconds: float,
    freq: int,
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
            f"sine=frequency={freq}:sample_rate=44100:duration={seconds}",
            "-ac",
            "1",
            "-ar",
            "44100",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        timeout=120.0,
        stage="audio_mcp_test_tone",
    )
    return path


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = (end - start) / len(tokens)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def _audio_job(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-audio source")
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=2.0,
        sentences=[
            _sentence(0, 0.2, 0.8, "são 3 erros graves"),
            _sentence(1, 1.2, 1.8, "atenção importante agora"),
        ],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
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
        profile=KdenliveProfile(
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
        ),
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
        job_id="audio-job",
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


def test_mcp_tools_registered_and_full_flow(tmp_path: Path) -> None:
    job_path, _transcript_path = _audio_job(tmp_path)
    media = tmp_path / "media"
    sfx_file = _tone_wav(media / "sfx" / "whoosh.wav", seconds=1.0, freq=880)
    music_file = _tone_wav(
        media / "music" / "bed.wav",
        seconds=11.0,
        freq=220,
    )
    output = tmp_path / "out"

    async def _run() -> tuple[dict, dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {
                "audio_health",
                "audio_suggest_cues",
                "audio_search",
                "audio_search_batch",
                "audio_apply",
                "audio_render",
                "audio_cleanup_unused",
            }
            health = await client.call_tool("audio_health", {})
            suggestions = await client.call_tool(
                "audio_suggest_cues",
                {
                    "job_state_path": str(job_path),
                    "max_sfx": 4,
                    "min_sfx_gap_sec": 0.5,
                },
            )
            search = await client.call_tool(
                "audio_search",
                {
                    "query": "whoosh",
                    "output_dir": str(output / "search"),
                    "kind": "sfx",
                    "limit": 1,
                    "local_audio_dir": str(media),
                    "providers": ["local"],
                },
            )
            candidate = search.data["candidates"][0]
            applied = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(output / "apply"),
                    "job_state_path": str(job_path),
                    "music": [
                        {
                            "asset_id": "music_bed",
                            "local_path": str(music_file),
                            "title": "Cama",
                            "fade_in_sec": 0.1,
                            "fade_out_sec": 0.1,
                        }
                    ],
                    "sfx": [
                        {
                            "asset_id": "whoosh_sfx",
                            "local_path": candidate["local_path"],
                            "at_sec": 0.3,
                            "gain_db": -10.0,
                            "reason": "whoosh soft",
                        }
                    ],
                    "dialogue_mode": "track_gain",
                },
            )
            return (
                health.data,
                suggestions.data,
                search.data,
                applied.data,
            )

    health, suggestions, search, applied = asyncio.run(_run())
    assert health["ok"] is True
    assert health["version"] == "1.19.0"
    assert health["providers"]["openverse"]["configured"] is True
    assert health["providers"]["freesound"]["requires_key"] is True
    assert suggestions["ok"] is True
    assert suggestions["music_count"] == 1
    assert suggestions["sfx_count"] >= 1
    assert search["ok"] is True
    assert search["count"] == 1
    assert search["candidates"][0]["local_path"] == str(sfx_file.resolve())
    assert applied["ok"] is True
    assert applied["music_count"] == 1
    assert applied["sfx_count"] == 1
    assert applied["approved_count"] == 2
    assert applied["dialogue_mode_used"] == "track_gain"
    assert Path(applied["kdenlive_path"]).is_file()
    assert Path(applied["manifest_path"]).is_file()
    assert Path(applied["review_html_path"]).is_file()
    assert not list((output / "apply").rglob("*.mp4"))
    report = validate_kdenlive_file(Path(applied["kdenlive_path"]))
    assert report["ok"] is True
    assert report["audio_tracks"] >= 3
    manifest = read_json_model(
        Path(applied["manifest_path"]),
        StageManifest,
    )
    assert manifest.stage == "audio"
    assert {asset.kind for asset in manifest.assets} == {"music", "sfx"}


def test_mcp_structured_errors(tmp_path: Path) -> None:
    job_path, _transcript_path = _audio_job(tmp_path)
    tone = _tone_wav(tmp_path / "tone.wav", seconds=1.0, freq=440)

    async def _run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            no_input = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(tmp_path / "no-input"),
                    "music": [
                        {
                            "asset_id": "music_bed",
                            "local_path": str(tone),
                        }
                    ],
                },
            )
            empty = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(tmp_path / "empty"),
                    "job_state_path": str(job_path),
                    "music": [],
                    "sfx": [],
                    "normalize_dialogue": False,
                },
            )
            empty_query = await client.call_tool(
                "audio_search",
                {
                    "query": "  ",
                    "output_dir": str(tmp_path / "search"),
                    "kind": "sfx",
                    "providers": ["local"],
                },
            )
            return no_input.data, empty.data, empty_query.data

    no_input, empty, empty_query = asyncio.run(_run())
    assert no_input["ok"] is False
    assert no_input["error_code"] == "missing_audio_input"
    assert no_input["fix_hint"]
    assert empty["ok"] is False
    assert empty["error_code"] == "empty_audio_plan"
    assert empty_query["ok"] is False
    assert empty_query["error_code"] == "missing_audio_query"


def test_cli_health_and_suggest_subprocess(tmp_path: Path) -> None:
    job_path, _transcript_path = _audio_job(tmp_path)
    health = subprocess.run(
        ["uv", "run", "vf-audio", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert health.returncode == 0, health.stderr
    health_payload = json.loads(health.stdout)
    assert health_payload["ok"] is True
    assert health_payload["version"] == "1.19.0"
    assert "providers" in health_payload
    assert "melt_ok" in health_payload

    suggest = subprocess.run(
        [
            "uv",
            "run",
            "vf-audio",
            "suggest-cues",
            "--job-state",
            str(job_path),
            "--max-sfx",
            "4",
            "--min-gap",
            "0.5",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert suggest.returncode == 0, suggest.stderr
    suggest_payload = json.loads(suggest.stdout)
    assert suggest_payload["ok"] is True
    assert suggest_payload["music_count"] == 1
    assert suggest_payload["sfx_count"] >= 1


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
    entry = persisted["mcp"]["vf-audio"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        original_agents
    )
    assert (target / "VF_AUDIO_GUIDE.md").is_file()
    assert summary["vf_audio_guide"]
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
    install_wrapper = (ROOT / "instalar_vf_audio.bat").read_text(
        encoding="utf-8"
    )
    prepare_wrapper = (
        ROOT / "preparar_pasta_vf_audio.bat"
    ).read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for wrapper in (install_wrapper, prepare_wrapper):
        assert "v1.19.0" in wrapper
        assert "call" in wrapper.lower()
    assert "instalar_vf_studio.bat" in install_wrapper.lower()
    assert "preparar_pasta_vf_studio.bat" in prepare_wrapper.lower()

    assert len(agents.splitlines()) <= 60
    for tool in (
        "audio_health",
        "audio_suggest_cues",
        "audio_search",
        "audio_apply",
        "audio_render",
    ):
        assert tool in agents
        assert tool in readme
    assert "2b" in agents
    assert "MP4" in agents or "mp4" in agents
    assert "review_audio.html" in agents
    assert "ducking" in agents.lower()
    assert "-16 LUFS" in agents
    assert "openverse" in agents and "wikimedia" in agents
    assert "FREESOUND_API_KEY" in agents
    assert "JAMENDO_CLIENT_ID" in agents
    assert "keyless" in readme.lower()
    assert "FREESOUND_API_KEY" in readme
    assert "JAMENDO_CLIENT_ID" in readme


def test_mcp_candidate_not_found_error_code(tmp_path: Path) -> None:
    job_path, _transcript_path = _audio_job(tmp_path)

    async def _run() -> dict:
        async with Client(mcp_server.mcp) as client:
            applied = await client.call_tool(
                "audio_apply",
                {
                    "output_dir": str(tmp_path / "candidate-missing"),
                    "job_state_path": str(job_path),
                    "sfx": [
                        {
                            "asset_id": "whoosh_sfx",
                            "candidate_id": "sfx-nao-existe",
                            "at_sec": 0.3,
                        }
                    ],
                    "normalize_dialogue": False,
                },
            )
            return applied.data

    payload = asyncio.run(_run())
    assert payload["ok"] is False
    assert payload["error_code"] == "audio_candidate_not_found"
    assert payload["fix_hint"]


def test_health_capability_summary_keyless(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ("FREESOUND_API_KEY", "JAMENDO_CLIENT_ID", "COVERR_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    payload = mcp_server.audio_health_impl("")
    summary = payload["capability_summary"]
    assert summary["keyed_providers"] == []
    assert summary["degraded_keyless"] is True
    assert "FREESOUND" in summary["hint"]
    monkeypatch.setenv("FREESOUND_API_KEY", "test-key")
    payload = mcp_server.audio_health_impl("")
    assert payload["capability_summary"]["keyed_providers"] == [
        "freesound"
    ]
    assert payload["capability_summary"]["degraded_keyless"] is False


def test_search_inherits_profile_min_duration_and_local_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.profiles import ChannelProfile

    captured: dict[str, object] = {}
    profile = ChannelProfile(
        name="custom",
        music_min_duration_sec=42.0,
        local_music_dir=str(tmp_path / "music_local"),
        local_sfx_dir=str(tmp_path / "sfx_local"),
    )
    monkeypatch.setattr(
        mcp_server, "resolve_job_profile",
        lambda _src=None: profile,
    )

    def fake_search(_query, _out, **kwargs):
        captured.update(kwargs)
        return [], []

    monkeypatch.setattr(mcp_server, "search_audio", fake_search)
    job_path = tmp_path / "job_state.json"
    job_path.write_text("{}", encoding="utf-8")
    payload = mcp_server.audio_search_impl(
        "ambient",
        str(tmp_path / "out"),
        kind="music",
        job_state_path=str(job_path),
    )
    assert payload["ok"] is True
    assert captured["min_duration_sec"] == 42.0
    assert captured["local_audio_dir"] == str(
        tmp_path / "music_local"
    )


def test_find_captions_plan_dados_legendas(tmp_path: Path) -> None:
    from vf_core.contracts import JobState as _JobState

    from vf_audio.mcp_server import _find_captions_plan

    work = tmp_path / "proj"
    legendas = work / "_dados" / "legendas"
    legendas.mkdir(parents=True)
    job = _JobState(
        job_id="audio-job",
        project_dir=str(work),
        source_video="/tmp/source.mp4",
        manifests={},
    )
    job_path = work / "_dados" / "state" / "job_state.json"
    job_path.parent.mkdir(parents=True, exist_ok=True)
    job_path.write_text("{}", encoding="utf-8")

    (legendas / "captions_plan.json").write_text(
        "{}", encoding="utf-8"
    )
    assert _find_captions_plan(job, job_path) == (
        legendas / "captions_plan.json"
    )

    (legendas / "captions_plan.json").unlink()
    (legendas / "caption_plan.json").write_text(
        "{}", encoding="utf-8"
    )
    assert _find_captions_plan(job, job_path) == (
        legendas / "caption_plan.json"
    )


def test_audio_search_batch_mcp_and_cli(tmp_path: Path) -> None:
    media = tmp_path / "media"
    music_file = _tone_wav(
        media / "music" / "bed.wav", seconds=11.0, freq=220
    )
    whoosh_file = _tone_wav(
        media / "sfx" / "whoosh.wav", seconds=1.0, freq=880
    )
    queries = [
        {"query": "bed", "kind": "music", "limit": 1},
        {"query": "whoosh", "kind": "sfx", "limit": 1},
    ]
    output = tmp_path / "mcp batch out"
    payload = mcp_server.audio_search_batch_impl(
        queries=queries,
        output_dir=str(output),
        local_audio_dir=str(media),
        providers=["local"],
        min_duration_sec=10.0,
        use_cache=False,
        max_workers=2,
    )
    assert payload["ok"] is True
    assert payload["query_count"] == 2
    assert [entry["kind"] for entry in payload["results"]] == [
        "music",
        "sfx",
    ]
    assert payload["results"][0]["candidates"][0]["local_path"] == str(
        music_file.resolve()
    )
    assert payload["results"][1]["candidates"][0]["local_path"] == str(
        whoosh_file.resolve()
    )
    catalog_path = output / "audio_catalog.json"
    assert catalog_path.is_file()
    assert payload["catalog_path"] == str(catalog_path.resolve())
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert len(catalog) == 2

    queries_file = tmp_path / "queries.json"
    queries_file.write_text(
        json.dumps(queries), encoding="utf-8"
    )
    cli_output = tmp_path / "cli batch out"
    completed = subprocess.run(
        [
            "uv",
            "run",
            "vf-audio",
            "search-batch",
            "--queries-file",
            str(queries_file),
            "--output-dir",
            str(cli_output),
            "--local-audio-dir",
            str(media),
            "--providers",
            "local",
            "--min-duration",
            "10",
            "--no-cache",
            "--max-workers",
            "2",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    cli_payload = json.loads(completed.stdout)
    assert cli_payload["ok"] is True
    assert cli_payload["query_count"] == 2
    assert (cli_output / "audio_catalog.json").is_file()
````

## File: vf-audio/AGENTS.md
````markdown
# vf-audio v1.19.0 — Áudio free Kdenlive-first

Você opera o `vf-audio` via MCP. O padrão é **modo `2b`**: trabalhe sobre `job_state.json` + `edited_transcript.json` e **não gere MP4**.

## Pergunta única no início

Confirme: pasta do projeto (`job_state.json`) ou vídeo avulso, se quer cama
musical e/ou SFX, pasta local curada (se houver) e se aceita crédito (`allow_attribution`) em faixas CC-BY.

## Fluxo obrigatório

1. `audio_health`: confira FFmpeg/ffprobe, `melt_ok`, NVENC e provedores.
2. `audio_suggest_cues`: 1 cama musical + SFX básicos sutis (`whoosh`,
   `click`, `pop`, `hit`) só em mudanças reais na tela (B-roll →
   `whoosh`, gráfico/card/tabela → `click`, callout/bullet/quote →
   `pop`, KPI → `hit`); com manifestos visuais, zero cue em midpoint.
3. `audio_search`: busque música/SFX free em cascata e baixe só o validado; `audio_search_batch`
   roda música + categorias SFX em paralelo (`max_workers`) com um único `audio_catalog.json`
   deduplicado e Coverr 404/410 marca `_COVERR_MUSIC_UNAVAILABLE` (pula Coverr e usa
   fallback keyless `wikimedia`/`archive` quando faltar música).
   - `FREESOUND_API_KEY`/`JAMENDO_CLIENT_ID`/`COVERR_API_KEY` são opcionais; sem chaves, usa `openverse`/`wikimedia` (keyless) e `local_audio_dir`;
   - zero síntese procedural; se nada for válido, retorne `warnings`.
   - licença: sem atribuição só `CC0`/`PDM`/`Public Domain`/`local_curated`;
     `CC-BY` exige `allow_attribution=True`; `NC`/`ND` são rejeitadas;
   - música: `allow_vocals=False` (default) rejeita faixas com voz/letra.
   - SFX/música aprovados: `source_mode="auto"` usa **só** os arquivos de `~/.vf-studio/approved/{sfx,music}` se existirem (zero HTTP); vazia ⇒ online com resgate por trim de pico (≤12 s; compilações seguem bloqueadas); `min_duration_sec=None` resolve 60 s/0 s; `shared_cache_dir` compartilha cache de buscas e downloads;
   - resultados persistem `audio_catalog.json` (`candidate_id` reutilizável no apply).
4. `audio_apply` (respeita `music_enabled`/`sfx_enabled` do perfil: `False` = só voz tratada): envie `music`/`sfx` aprovados por `local_path` ou `candidate_id`
   do catálogo (ou só `normalize_dialogue`); `MusicPlacement.asset_id` é
   opcional (deriva de `candidate_id`/stem/`music_XX`).
   - A1: ganho de diálogo para `-16 LUFS` (com teto de true peak);
     confira `true_peak_dbtp`/`effective_lufs`/`target_reached`;
     `voice_polish` (`clean`/`broadcast`) limpa a voz antes do loudnorm;
   - A2: música em loop preparada em WAV 48 kHz, normalizada e com
     ducking (`base_gain_db`/`duck_gain_db`, rampas suaves sob a fala);
     `music_tracks` alterna trilhas com crossfade e
     `ducking_mode="tight_adaptive"` faz a cama respirar nos cortes
     (sem pumping unificado (envelope ou sentenças): só sobe à base após pausa ≥ 0,90 s e nunca nos últimos 0,50 s; breaths com
     envelope suave de 1,1 s);
   - A3: SFX com schema `at_sec`/`max_duration_sec`/`category`/`gain_db`
     sutil (`-20` a `-14 dB`; aliases `start_sec`/`duration_sec` aceitos);
     `align_peak` apara o silêncio inicial e alinha o pico ao corte; reutilizar o mesmo arquivo ≥3× emite `audio_sfx_repeated_same_file`.
5. Confira `kdenlive_path`, `manifest_path`, `review_html_path`,
   `job_state_path`, `music_count`, `sfx_count` e `dialogue_gain_db` (`vf-audio replay <job_state>` recalcula SFX pelo `replay_spec`).
6. `audio_cleanup_unused` (opcional): remove downloads não usados do
   `audio_pool/` após o apply (exige `manifests/audio.json`).
7. Só gere MP4 se o usuário pedir: `audio_render` (`preview`/`final`).

## Regras

- **Nunca** chame `audio_render` no fluxo normal; `2b` não cria `.mp4`.
- `audio_apply` valida `100%` dos `local_path` antes de gravar e preserva
  `cut`/`captions`/`broll`/outros manifestos no `job_state.json`.
- `review_audio.html` lista contexto, licença e provedor; `approved=False`
  aparece na revisão mas não entra no `.kdenlive`.
- preserve créditos de faixas com atribuição no relatório final.
- Preserve `opencode.json` local; nunca altere o config global nem grave
  chaves de API em texto ou logs.
- Em erro, use `error_code`/`fix_hint`; não apague artefatos.
- Ao terminar, mostre paths gerados, contagens, ganho aplicado e licenças.
````

## File: vf-audio/instalar_vf_audio.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-audio v1.19.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-audio/preparar_pasta_vf_audio.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-audio v1.19.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-audio/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-audio"
version = "1.19.0"
description = "Free music/SFX search, dialogue gain and ducking for VF Studio"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.12,<3",
    "httpx>=0.27",
    "numpy>=1.26",
    "pydantic>=2.8",
    "vf-core",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-audio = "vf_audio.cli:main"
vf-audio-mcp = "vf_audio.mcp_server:main"

[tool.uv.sources]
vf-core = { path = "../vf-core", editable = true }

[tool.hatch.build.targets.wheel]
packages = ["src/vf_audio"]

[tool.hatch.build.targets.wheel.force-include]
"AGENTS.md" = "vf_audio/AGENTS.md"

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
known-first-party = ["vf_audio"]
````

## File: vf-audio/README.md
````markdown
# vf-audio v1.19.0

Música e SFX free, ganho de diálogo `-16 LUFS`, ducking e compilação
Kdenlive-first (`2b`, sem MP4 intermediário) para o VF Studio.

## Instalação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que instala `vf-core`, `vf-cut`, `vf-captions`,
`vf-broll` e `vf-audio`, valida os pacotes e registra todos os MCPs.

1. No Windows, execute `instalar_vf_studio.bat` na raiz do bundle.
2. Para preparar outra pasta de edição:
   ```bat
   preparar_pasta_vf_studio.bat "C:\Edicao\MeuProjeto"
   ```

## Chaves opcionais

- `FREESOUND_API_KEY` habilita o Freesound (usa `preview-hq-mp3`).
- `COVERR_API_KEY` habilita a música do Coverr (instrumental filtrado
  por `allow_vocals=False` por padrão).
- `JAMENDO_CLIENT_ID` habilita o Jamendo para música.
- Sem chaves, a cascata usa `openverse` e `wikimedia` (keyless) e depois a
  pasta local curada (`local_audio_dir`, com licença `local_curated`).
- Nenhuma chave é gravada em `opencode.json` nem impressa em erros/logs.
- Use `providers_status()` ou `audio_health` para ver o que está disponível.

## Licenças

- Padrão (`allow_attribution=False`): só `CC0`, `PDM`, `Public Domain` e
  `local_curated`.
- Com `allow_attribution=True`: também `CC-BY`/`CC-BY-SA`, com crédito/URL no
  candidato (`attribution_required=True`) — preserve o crédito no relatório.
- Licenças `NC`/`ND` ou desconhecidas são rejeitadas nas buscas online.

## CLI

```bash
vf-audio health
vf-audio suggest-cues --job-state ./work/job_state.json --max-sfx 4
vf-audio search --query "corporate ambient" --output-dir ./audio \
  --kind music --limit 3
vf-audio search --query "whoosh" --output-dir ./audio \
  --kind sfx --local-audio-dir ./media
vf-audio search-batch --queries-file ./queries.json --output-dir ./audio \
  --local-audio-dir ./media --max-workers 4
vf-audio apply --output-dir ./audio \
  --job-state ./work/job_state.json \
  --music ./music.json --sfx ./sfx.json
vf-audio render ./audio/projeto_audio.kdenlive ./audio/preview.mp4 --mode preview
```

`apply` **não** gera MP4. `render` é sempre opt-in e usa `melt`.

## MCP (7 tools)

- `audio_health` — FFmpeg, melt, NVENC, provedores, versões e
  `capability_summary` (avisa sem chaves FREESOUND/JAMENDO/COVERR).
- `audio_suggest_cues` — cama musical + SFX básicos (`whoosh`/`click`/
  `pop`/`hit`) só em mudanças reais na tela; com manifestos visuais,
  zero cue inventado em midpoint (`basic_only` desliga o filtro).
- `audio_search` — cascata free/keyless/local + download validado;
  `source_mode="auto"` usa **somente** os aprovados de
  `~/.vf-studio/approved/{sfx,music}` quando a pasta tem arquivos
  (zero HTTP), senão busca online (SFX longos ≤ 12 s são resgatados
  com trim ao pico no apply);
  `min_duration_sec=None` resolve 60 s (música) / 0 s (SFX), SFX com
  fonte > 3.5 s ou termos estranhos são rejeitados e
  `shared_cache_dir` compartilha o cache de buscas **e** de downloads
  (`<shared>/downloads/` reusado entre vídeos, sem re-baixar).
- `audio_search_batch` — busca música + categorias SFX em paralelo
  (`ThreadPoolExecutor`, `max_workers=4`) via `httpx` compartilhado e
  consolida um único `audio_catalog.json` deduplicado; Coverr 404/410
  fica indisponível na sessão e o fallback keyless (`wikimedia`/`archive`)
  cobre `kind="music"` quando as fontes com chave retornam menos que `limit`.
- Ducking `tight_adaptive` sem pumping: só volta à base após pausa
  ≥ 0,55 s e os breaths usam envelope suave (rampas de 0,35 s +
  platô de 0,40 s a `duck+4,5 dB`, longe de transições de pausa).
- `audio_apply` — ganho A1, ducking A2 (anti-pumping unificado), SFX A3,
  manifesto e `.kdenlive` (diálogo normalizado com cache em `_vf_cache/`)
  (grava `replay_spec`; `vf-audio replay` realinha os SFX);
  `MusicPlacement.asset_id` é opcional (deriva de `candidate_id`/stem).
- `audio_render` — render opt-in via `melt`.
- `audio_cleanup_unused` — remove downloads não referenciados de `audio_pool/`.

## Áudio

- Diálogo (A1): medição 2b para `-16 LUFS` com teto de true peak, sem render.
- Música (A2): loop + ducking determinístico sob intervalos de fala;
  preparada em WAV PCM 48 kHz estéreo normalizada para `-16 LUFS`.
- SFX (A3): schema `at_sec`/`max_duration_sec`/`category`/`gain_db` sutil
  (`-20` a `-14 dB`; categorias whoosh/riser/hit/click/pop/typewriter/
  shutter/sub_drop/ding/glitch/ambience com queries curtas testadas).
- `review_audio.html` lista contexto, licença e provedor de cada item.

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````
