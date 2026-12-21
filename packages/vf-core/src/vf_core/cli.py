"""vf-core command line interface."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .browser import find_windows_browser
from .contracts import JobState, read_json_model, write_json_atomic
from .env import configure_clean_cli
from .ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from .fonts import prepare_isolated_fonts_dir
from .melt import find_melt, render_kdenlive_mp4
from .nvenc import probe_nvenc
from .profiles import list_channel_profiles
from .qa_sheet import extract_thumbnail_candidates, generate_qa_contact_sheet
from .review import build_transcript_check_html
from .scene_map import build_scene_map, load_scene_map
from .themes import list_brand_themes
from .transcript import locate_phrase, resolve_transcript
from .validator import build_validation_summary, validate_final_project
from .video_cache import (
    clone_cached_base_job,
    compute_video_fingerprint,
    prune_media_pool,
    prune_video_cache,
    read_video_cache_index,
    resolve_video_cache_dir,
    save_scene_map_to_cache,
)
from .workspace import (
    build_project_dashboard_html,
    build_youtube_upload_md,
    clean_project_cache,
    export_portable_kdenlive,
    refresh_downstream_stages,
    resolve_project_root,
    tidy_project_output,
)


def _health(work_dir: Path | None) -> dict[str, object]:
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None
    nvenc_payload: dict[str, object] | None = None
    try:
        ffmpeg_path = find_ffmpeg()
    except CoreMediaError:
        pass
    try:
        ffprobe_path = find_ffprobe()
    except CoreMediaError:
        pass
    try:
        nvenc_payload = asdict(probe_nvenc())
    except CoreMediaError:
        nvenc_payload = None

    fonts_ok = False
    temporary: tempfile.TemporaryDirectory | None = None
    if work_dir is None:
        temporary = tempfile.TemporaryDirectory()
        font_root = Path(temporary.name)
    else:
        font_root = Path(work_dir)
    try:
        prepare_isolated_fonts_dir(font_root)
        fonts_ok = True
    except CoreMediaError:
        fonts_ok = False
    finally:
        if temporary is not None:
            temporary.cleanup()

    browser = find_windows_browser()
    melt = find_melt()
    asr_available = importlib.util.find_spec("faster_whisper") is not None
    ok = bool(ffmpeg_path and ffprobe_path and fonts_ok)
    return {
        "ok": ok,
        "version": __version__,
        "ffmpeg": ffmpeg_path,
        "ffprobe": ffprobe_path,
        "nvenc": nvenc_payload,
        "melt_path": str(melt) if melt is not None else None,
        "melt_ok": melt is not None,
        "fonts_ok": fonts_ok,
        "browser_path": str(browser) if browser is not None else None,
        "asr_available": asr_available,
    }


def _error_code(exc: Exception) -> str:
    if isinstance(exc, CoreMediaError):
        return exc.code
    message = str(exc)
    for code in (
        "manifests_not_found",
        "unknown_brand_theme",
        "transcript_not_found",
        "video_not_found",
        "invalid_transcript_schema",
        "asr_dependency_missing",
        "invalid_kdenlive_file",
        "invalid_kdenlive_project",
        "missing_resource",
        "project_not_found",
        "unsafe_organize_target_workspace",
        "unsafe_organize_target_not_project",
    ):
        if code in message:
            return code
    return "error"


def _check_transcript(args: argparse.Namespace) -> int:
    video = Path(args.video)
    transcript_path = Path(args.transcript) if args.transcript else None
    try:
        transcript, found = resolve_transcript(
            video,
            transcript_path=transcript_path,
            allow_fallback_asr=bool(args.fallback_asr),
        )
        output = Path(args.out) if args.out else video.parent / "transcript_check.html"
        html_path = build_transcript_check_html(
            video,
            found,
            output,
        )
        payload = {
            "ok": True,
            "html_path": str(html_path.resolve()),
            "sentence_count": len(transcript.sentences),
            "word_count": sum(len(sentence.words) for sentence in transcript.sentences),
            "edited_duration_sec": transcript.edited_duration_sec,
        }
    except Exception as exc:
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _render_kdenlive(args: argparse.Namespace) -> int:
    try:
        result = render_kdenlive_mp4(
            Path(args.project),
            Path(args.output),
            mode=args.mode,
            use_nvenc=not args.cpu,
        )
    except Exception as exc:
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    payload = {"ok": True, **result.model_dump()}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _qa_sheet(args: argparse.Namespace) -> int:
    try:
        project_raw = getattr(args, "kdenlive", "") or getattr(args, "project", "")
        project = Path(project_raw)
        raw_output = getattr(args, "output_dir", "") or ""
        output_dir = Path(raw_output) if raw_output else project.expanduser().resolve().parent
        payload = generate_qa_contact_sheet(
            project,
            output_dir,
            max_frames=int(args.max_frames),
            timeout_sec=float(args.timeout),
            job_state_path=(Path(args.job_state) if args.job_state else None),
        )
    except Exception as exc:
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _validate_project(args: argparse.Namespace) -> int:
    try:
        payload = validate_final_project(
            Path(args.kdenlive),
            Path(args.job_state),
            output_dir=Path(args.output_dir) if args.output_dir else None,
            require_zero_mp4=not args.allow_mp4,
        )
    except Exception as exc:
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    if getattr(args, "summary", False) and isinstance(payload, dict):
        summary = build_validation_summary(payload)
        print(json.dumps(summary, ensure_ascii=False))
        return 0 if payload.get("ok") is True else 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _themes(args: argparse.Namespace) -> int:
    themes = [theme.model_dump(mode="json") for theme in list_brand_themes()]
    print(
        json.dumps(
            {"ok": True, "themes": themes, "count": len(themes)},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _dashboard(args: argparse.Namespace) -> int:
    try:
        path = build_project_dashboard_html(
            Path(args.output_dir),
            job_state_path=(Path(args.job_state) if args.job_state else None),
        )
        payload = {"ok": True, "dashboard_path": str(path.resolve())}
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _export_portable(args: argparse.Namespace) -> int:
    try:
        payload = export_portable_kdenlive(
            Path(args.kdenlive),
            Path(args.out),
            hardlink=bool(getattr(args, "hardlink", False)),
        )
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
            "message": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _clean_cache(args: argparse.Namespace) -> int:
    try:
        payload = clean_project_cache(Path(args.output_dir), dry_run=bool(args.dry_run))
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _cache_status(args: argparse.Namespace) -> int:
    video = Path(args.video)
    try:
        cache_dir = resolve_video_cache_dir(video)
        fingerprint = compute_video_fingerprint(video)
    except FileNotFoundError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error_code": "video_not_found",
                    "error": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    index = read_video_cache_index(cache_dir)
    bases = index.get("bases") if isinstance(index, dict) else []
    print(
        json.dumps(
            {
                "ok": True,
                "video_fingerprint": fingerprint,
                "cache_dir": str(cache_dir),
                "bases": bases if isinstance(bases, list) else [],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _clone_base_job(args: argparse.Namespace) -> int:
    try:
        payload = clone_cached_base_job(
            Path(args.video),
            Path(args.output_dir),
            channel_profile=args.channel_profile,
            hide_v1=args.hide_v1,
            aggressiveness=args.aggressiveness,
            cut_mode=args.cut_mode,
        )
    except FileNotFoundError as exc:
        payload = {
            "ok": False,
            "hit": False,
            "reason": "video_not_found",
            "error": str(exc),
        }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


def _cache_prune(args: argparse.Namespace) -> int:
    try:
        include_pool = bool(getattr(args, "include_pool", False))
        cache_root = getattr(args, "cache_root", None)
        if cache_root is None and not include_pool:
            raise ValueError("missing_cache_root")
        if cache_root is not None:
            payload = prune_video_cache(
                Path(cache_root),
                max_age_days=float(args.max_age_days),
                max_total_gb=float(args.max_total_gb),
                dry_run=bool(args.dry_run),
            )
        else:
            payload = {
                "ok": True,
                "removed": [],
                "kept": [],
                "freed_bytes": 0,
                "remaining_bytes": 0,
            }
        if include_pool:
            pool_result = prune_media_pool(
                None,
                max_age_days=float(args.max_age_days),
                max_total_gb=float(args.max_total_gb),
                dry_run=bool(args.dry_run),
            )
            payload["media_pool"] = pool_result
            payload["removed"] = [
                *payload.get("removed", []),
                *pool_result["removed"],
            ]
            payload["kept"] = [
                *payload.get("kept", []),
                *pool_result["kept"],
            ]
            payload["freed_bytes"] = int(payload.get("freed_bytes", 0)) + int(
                pool_result["freed_bytes"]
            )
            payload["remaining_bytes"] = int(payload.get("remaining_bytes", 0)) + int(
                pool_result["remaining_bytes"]
            )
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


def _organize_output(args: argparse.Namespace) -> int:
    try:
        payload = tidy_project_output(
            Path(args.output_dir),
            dry_run=bool(getattr(args, "dry_run", False)),
            force=bool(getattr(args, "force", False)),
        )
    except ValueError as exc:
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


def _refresh_downstream(args: argparse.Namespace) -> int:
    payload = refresh_downstream_stages(Path(args.job_state))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


def _profiles(args: argparse.Namespace) -> int:
    profiles = [profile.model_dump(mode="json") for profile in list_channel_profiles()]
    print(
        json.dumps(
            {"ok": True, "profiles": profiles, "count": len(profiles)},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _locate_phrase(args: argparse.Namespace) -> int:
    try:
        matches = locate_phrase(
            Path(args.source),
            str(args.query),
            near_sec=(float(args.near_sec) if args.near_sec is not None else None),
            max_matches=int(args.max_matches),
            which=str(getattr(args, "which", "edited") or "edited"),
        )
        payload = {
            "ok": True,
            "count": len(matches),
            "matches": [m.model_dump(mode="json") for m in matches],
        }
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _script(args: argparse.Namespace) -> int:
    import sys as _sys

    from .transcript import _load_transcript_source, render_compact_script

    which = str(getattr(args, "which", "edited") or "edited")
    try:
        transcript = _load_transcript_source(
            Path(args.source),
            which=which,  # type: ignore[arg-type]
        )
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(
            json.dumps(payload, ensure_ascii=False, indent=2),
            file=_sys.stderr,
        )
        return 1
    if transcript is None:
        payload = {
            "ok": False,
            "error_code": "transcript_not_found",
            "error": "source_transcript_path missing",
        }
        print(
            json.dumps(payload, ensure_ascii=False, indent=2),
            file=_sys.stderr,
        )
        return 1
    print(
        render_compact_script(
            transcript,
            include_sentence_times=not bool(args.no_times),
        )
    )
    return 0


def _scene_map(args: argparse.Namespace) -> int:
    try:
        from .envelope import _load_base_timeline

        job_path = Path(args.job_state).expanduser().resolve()
        job = read_json_model(job_path, JobState)
        project_root = resolve_project_root(job_path)

        def _resolve_raw(raw: str) -> Path:
            candidate = Path(raw).expanduser()
            if candidate.is_absolute():
                return candidate.resolve()
            for base in (project_root, job_path.parent):
                if (base / candidate).exists():
                    return (base / candidate).resolve()
            return (project_root / candidate).resolve()

        if job.base_timeline_path and not Path(job.base_timeline_path).is_absolute():
            job = job.model_copy(
                update={"base_timeline_path": str(_resolve_raw(job.base_timeline_path))}
            )
        base = _load_base_timeline(job, job_path)
        video_for_cache: Path | None = None
        raw_video = job.source_video or base.source_video
        if raw_video:
            resolved_video = _resolve_raw(str(raw_video))
            if resolved_video.is_file():
                video_for_cache = resolved_video
        if args.output:
            output = Path(args.output).expanduser()
        elif job.layout_version >= 2 or (project_root / "_dados").is_dir():
            output = project_root / "_dados" / "state" / "scene_map.json"
        elif job.scene_map_path:
            output = _resolve_raw(job.scene_map_path)
        else:
            output = job_path.parent / "scene_map.json"
        output = output.resolve()
        cache_map: Path | None = None
        if video_for_cache is not None:
            cache_map = resolve_video_cache_dir(video_for_cache) / "base_export" / "scene_map.json"
        force = bool(getattr(args, "force", False))
        reused = False
        if (
            not force
            and cache_map is not None
            and cache_map.is_file()
            and cache_map.resolve() != output
        ):
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cache_map, output)
            scene_map = load_scene_map(output)
            reused = True
        else:
            if cache_map is not None and cache_map.resolve() == output:
                scene_map = load_scene_map(output)
                reused = True
            else:
                scene_map = build_scene_map(base, output)
        if video_for_cache is not None and not reused:
            try:
                save_scene_map_to_cache(video_for_cache, output)
            except Exception:  # noqa: BLE001 - cache mirror is best-effort
                pass
        absolute_output = str(output.resolve())
        if job.scene_map_path != absolute_output:
            write_json_atomic(
                job_path,
                job.model_copy(update={"scene_map_path": absolute_output}),
            )
        payload = {
            "ok": True,
            "scene_map_path": absolute_output,
            "reused_from_cache": reused,
            "segment_count": len(scene_map.segments),
            "screen_recording_count": sum(
                1 for seg in scene_map.segments if seg.is_screen_recording
            ),
        }
    except CoreMediaError as exc:
        payload = {
            "ok": False,
            "error_code": exc.code,
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _melt_path(args: argparse.Namespace) -> int:
    melt = find_melt()
    payload = {"ok": bool(melt), "melt_path": str(melt or "")}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if melt else 1


def _extract_thumbnails(args: argparse.Namespace) -> int:
    try:
        payload = extract_thumbnail_candidates(
            Path(args.source),
            Path(args.output_dir),
            job_state_path=(Path(args.job_state) if args.job_state else None),
            count=int(args.count),
        )
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _youtube_pack(args: argparse.Namespace) -> int:
    try:
        path = build_youtube_upload_md(
            Path(args.output_dir),
            job_state_path=(Path(args.job_state) if args.job_state else None),
        )
        payload = {"ok": True, "youtube_upload_path": str(path.resolve())}
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        payload = {
            "ok": False,
            "error_code": _error_code(exc),
            "error": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _main_inner(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-core")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health_parser = subparsers.add_parser("health")
    health_parser.add_argument("--work-dir", default=None)

    check_parser = subparsers.add_parser("check-transcript")
    check_parser.add_argument("video")
    check_parser.add_argument("--transcript", default=None)
    check_parser.add_argument("--out", default=None)
    check_parser.add_argument("--fallback-asr", action="store_true")

    render_parser = subparsers.add_parser("render-kdenlive")
    render_parser.add_argument("project")
    render_parser.add_argument("output")
    render_parser.add_argument(
        "--mode",
        choices=("preview", "final"),
        default="final",
    )
    render_parser.add_argument("--cpu", action="store_true")

    validate_parser = subparsers.add_parser("validate-project")
    validate_parser.add_argument("kdenlive")
    validate_parser.add_argument("--job-state", required=True)
    validate_parser.add_argument("--output-dir", default=None)
    validate_parser.add_argument("--allow-mp4", action="store_true")
    validate_parser.add_argument("--summary", action="store_true")

    subparsers.add_parser("themes")
    subparsers.add_parser("profiles")

    youtube_pack_parser = subparsers.add_parser("youtube-pack")
    youtube_pack_parser.add_argument("output_dir")
    youtube_pack_parser.add_argument("--job-state", default=None)

    dashboard_parser = subparsers.add_parser("dashboard")
    dashboard_parser.add_argument("output_dir")
    dashboard_parser.add_argument("--job-state", default=None)

    export_parser = subparsers.add_parser(
        "export-portable",
        help="exportar bundle Kdenlive autocontido com caminhos relativos",
    )
    export_parser.add_argument("kdenlive")
    export_parser.add_argument("--out", required=True)
    export_parser.add_argument("--hardlink", action="store_true")

    clean_parser = subparsers.add_parser("clean-cache")
    clean_parser.add_argument("output_dir")
    clean_parser.add_argument("--dry-run", action="store_true")

    refresh_parser = subparsers.add_parser("refresh-downstream")
    refresh_parser.add_argument("job_state")

    cache_status_parser = subparsers.add_parser("cache-status")
    cache_status_parser.add_argument("video")

    clone_parser = subparsers.add_parser("clone-base-job")
    clone_parser.add_argument("video")
    clone_parser.add_argument("output_dir")
    clone_parser.add_argument("--channel-profile", default="default")
    clone_parser.add_argument("--hide-v1", action="store_true", default=None)
    clone_parser.add_argument("--aggressiveness", default=None)
    clone_parser.add_argument("--cut-mode", default=None)

    cache_prune_parser = subparsers.add_parser("cache-prune")
    cache_prune_parser.add_argument("cache_root", nargs="?", default=None)
    cache_prune_parser.add_argument("--max-age-days", type=float, default=30.0)
    cache_prune_parser.add_argument("--max-total-gb", type=float, default=10.0)
    cache_prune_parser.add_argument("--dry-run", action="store_true")
    cache_prune_parser.add_argument("--include-pool", action="store_true")

    organize_parser = subparsers.add_parser("organize-output")
    organize_parser.add_argument("output_dir")
    organize_parser.add_argument("--dry-run", action="store_true")
    organize_parser.add_argument("--force", action="store_true")

    locate_parser = subparsers.add_parser("locate-phrase")
    locate_parser.add_argument("source")
    locate_parser.add_argument("query")
    locate_parser.add_argument("--near-sec", type=float, default=None)
    locate_parser.add_argument("--max-matches", type=int, default=5)
    locate_parser.add_argument("--which", choices=("edited", "source"), default="edited")

    script_parser = subparsers.add_parser("script")
    script_parser.add_argument("source")
    script_parser.add_argument("--which", choices=("edited", "source"), default="edited")
    script_parser.add_argument("--no-times", action="store_true")

    scene_map_parser = subparsers.add_parser("scene-map")
    scene_map_parser.add_argument("job_state")
    scene_map_parser.add_argument("--output", default=None)
    scene_map_parser.add_argument("--force", action="store_true")

    thumbs_parser = subparsers.add_parser("extract-thumbnails")
    thumbs_parser.add_argument("source")
    thumbs_parser.add_argument("output_dir")
    thumbs_parser.add_argument("--job-state", default=None)
    thumbs_parser.add_argument("--count", type=int, default=5)

    subparsers.add_parser("melt-path")

    qa_parser = subparsers.add_parser("qa-sheet")
    qa_parser.add_argument("kdenlive")
    qa_parser.add_argument("--output-dir", default="")
    qa_parser.add_argument("--max-frames", type=int, default=8)
    qa_parser.add_argument("--timeout", type=float, default=0.0)
    qa_parser.add_argument("--job-state", default=None)

    args = parser.parse_args(argv)
    if args.command == "health":
        payload = _health(Path(args.work_dir) if args.work_dir else None)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1
    if args.command == "check-transcript":
        return _check_transcript(args)
    if args.command == "render-kdenlive":
        return _render_kdenlive(args)
    if args.command == "validate-project":
        return _validate_project(args)
    if args.command == "themes":
        return _themes(args)
    if args.command == "profiles":
        return _profiles(args)
    if args.command == "youtube-pack":
        return _youtube_pack(args)
    if args.command == "dashboard":
        return _dashboard(args)
    if args.command == "export-portable":
        return _export_portable(args)
    if args.command == "clean-cache":
        return _clean_cache(args)
    if args.command == "cache-status":
        return _cache_status(args)
    if args.command == "clone-base-job":
        return _clone_base_job(args)
    if args.command == "cache-prune":
        return _cache_prune(args)
    if args.command == "organize-output":
        return _organize_output(args)
    if args.command == "refresh-downstream":
        return _refresh_downstream(args)
    if args.command == "melt-path":
        return _melt_path(args)
    if args.command == "qa-sheet":
        return _qa_sheet(args)
    if args.command == "extract-thumbnails":
        return _extract_thumbnails(args)
    if args.command == "locate-phrase":
        return _locate_phrase(args)
    if args.command == "script":
        return _script(args)
    if args.command == "scene-map":
        return _scene_map(args)
    return 2


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint; a closed downstream pipe is not an error."""
    try:
        return _main_inner(argv)
    except BrokenPipeError:
        try:
            sys.stdout.flush()
        except (BrokenPipeError, OSError):
            pass
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except (AttributeError, OSError, ValueError):
            pass
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
