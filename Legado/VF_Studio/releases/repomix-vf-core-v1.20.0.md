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
- Only files matching these patterns are included: vf-core/src/**/*.py, vf-core/tests/**/*.py, vf-core/pyproject.toml, vf-core/README.md, vf-core/*.bat
- Files matching these patterns are excluded: releases/**, TesteRapido/**, .venv/**, **/__pycache__/**
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded

# User Provided Header
# vf-studio — repomix vf-core v1.20.0 (pacote completo: src + tests + docs)

# Directory Structure
````
vf-core/
  src/
    vf_core/
      __init__.py
      approved_media.py
      audio.py
      browser.py
      cli.py
      contracts.py
      env.py
      envelope.py
      ffmpeg.py
      fonts.py
      kdenlive.py
      mcp_common.py
      melt.py
      nvenc.py
      profiles.py
      progress.py
      qa_sheet.py
      review.py
      scene_map.py
      setup_local.py
      themes.py
      timeline_occupancy.py
      transcript.py
      validator.py
      video_cache.py
      workspace.py
  tests/
    test_configure_apis.py
    test_core_phase1_media.py
    test_core_phase2_kdenlive_and_melt.py
    test_core_phase3_transcript_review_cli.py
    test_core_phase4_envelope.py
    test_core_phase5_validator_and_mapping.py
    test_core_phase6_themes_env_workspace.py
    test_fetch_assets.py
    test_setup_local.py
    test_studio_setup.py
  instalar_vf_core.bat
  preparar_pasta_vf_core.bat
  pyproject.toml
  README.md
````

# Files

## File: vf-core/src/vf_core/__init__.py
````python
"""vf-core: shared media, transcript and review primitives."""

__version__ = "1.20.0"

from .approved_media import (
    ApprovedKind,
    ApprovedSourceMode,
    default_approved_root,
    list_approved_media,
    resolve_approved_dir,
)
from .contracts import (
    AudioEnvelope,
    CaptionPosition,
    CaptionSize,
    KdenliveGuide,
    load_audio_envelope,
)
from .env import (
    configure_clean_cli,
    load_workspace_env,
    mask_secret,
    resolve_workspace_env_path,
    upsert_env_key,
    user_env_path,
)
from .envelope import (
    BaseTimeline,
    base_timeline_from_video,
    canonical_final_kdenlive_path,
    compile_envelope_kdenlive,
    map_edited_window_to_source,
    stage_kdenlive_path,
    strip_final_suffix,
    upsert_stage_manifest,
)
from .ffmpeg import (
    kill_process_tree,
    probe_webm_has_alpha,
    wrap_audio_to_black_mkv,
)
from .kdenlive import (
    KdenliveCornersSpec,
    KdenliveCropSpec,
    compile_kdenlive_project,
    validate_kdenlive_file,
)
from .melt import render_kdenlive_mp4
from .profiles import (
    ChannelProfile,
    list_channel_profiles,
    load_channel_profile,
)
from .progress import TaskProgress, compute_task_timeout
from .qa_sheet import extract_thumbnail_candidates, generate_qa_contact_sheet
from .review import build_review_html, build_transcript_check_html
from .scene_map import SceneMap, SceneSegment, build_scene_map, load_scene_map
from .setup_local import (
    build_mcp_uv_command,
    default_global_config_dirs,
    find_package_guide,
    find_package_project_root,
    mcp_setup_cli,
    register_mcp_package,
)
from .themes import (
    BrandTheme,
    hex_to_ass_color,
    list_brand_themes,
    load_brand_theme,
)
from .timeline_occupancy import (
    OccupancyInterval,
    TimelineOccupancy,
    load_timeline_occupancy,
)
from .transcript import (
    PhraseMatch,
    fold_text,
    locate_phrase,
    render_compact_script,
    resolve_transcript,
    sanitize_transcript_text,
)
from .validator import (
    FinalValidationReport,
    build_validation_summary,
    validate_final_project,
)
from .video_cache import (
    audio_cache_path,
    clone_cached_base_job,
    compute_video_fingerprint,
    is_shared_cache_disabled,
    prune_media_pool,
    prune_video_cache,
    read_video_cache_index,
    resolve_shared_media_pool,
    resolve_video_cache_dir,
    save_scene_map_to_cache,
    update_video_cache_index,
)
from .workspace import (
    ProjectLayout,
    SearchCache,
    build_project_dashboard_html,
    build_youtube_upload_md,
    catalog_search_dirs,
    clean_project_cache,
    collect_referenced_media_paths,
    copy_kdenlive_with_sidecar,
    ensure_project_layout,
    find_project_file,
    record_stage_metric,
    refresh_downstream_stages,
    resolve_or_copy_job_state,
    resolve_project_root,
    resolve_shared_cache_dir,
    resolve_target_kdenlive_path,
    tidy_project_output,
    uses_dados_layout,
    write_text_atomic,
)

__all__ = [
    "__version__",
    "list_approved_media",
    "resolve_approved_dir",
    "default_approved_root",
    "ApprovedKind",
    "ApprovedSourceMode",
    "find_package_project_root",
    "find_package_guide",
    "default_global_config_dirs",
    "build_mcp_uv_command",
    "resolve_shared_cache_dir",
    "user_env_path",
    "load_channel_profile",
    "list_channel_profiles",
    "build_youtube_upload_md",
    "KdenliveGuide",
    "ChannelProfile",
    "fold_text",
    "write_text_atomic",
    "register_mcp_package",
    "mcp_setup_cli",
    "kill_process_tree",
    "upsert_env_key",
    "resolve_workspace_env_path",
    "mask_secret",
    "load_brand_theme",
    "list_brand_themes",
    "hex_to_ass_color",
    "clean_project_cache",
    "refresh_downstream_stages",
    "ProjectLayout",
    "ensure_project_layout",
    "find_project_file",
    "tidy_project_output",
    "record_stage_metric",
    "resolve_or_copy_job_state",
    "resolve_target_kdenlive_path",
    "resolve_project_root",
    "uses_dados_layout",
    "compute_video_fingerprint",
    "is_shared_cache_disabled",
    "resolve_shared_media_pool",
    "save_scene_map_to_cache",
    "prune_media_pool",
    "prune_video_cache",
    "resolve_video_cache_dir",
    "read_video_cache_index",
    "update_video_cache_index",
    "clone_cached_base_job",
    "audio_cache_path",
    "CaptionSize",
    "CaptionPosition",
    "build_project_dashboard_html",
    "catalog_search_dirs",
    "copy_kdenlive_with_sidecar",
    "SearchCache",
    "collect_referenced_media_paths",
    "BrandTheme",
    "BaseTimeline",
    "KdenliveCornersSpec",
    "KdenliveCropSpec",
    "base_timeline_from_video",
    "build_review_html",
    "build_transcript_check_html",
    "canonical_final_kdenlive_path",
    "compile_envelope_kdenlive",
    "compile_kdenlive_project",
    "compute_task_timeout",
    "configure_clean_cli",
    "generate_qa_contact_sheet",
    "extract_thumbnail_candidates",
    "load_workspace_env",
    "probe_webm_has_alpha",
    "wrap_audio_to_black_mkv",
    "map_edited_window_to_source",
    "render_kdenlive_mp4",
    "resolve_transcript",
    "stage_kdenlive_path",
    "strip_final_suffix",
    "TaskProgress",
    "upsert_stage_manifest",
    "FinalValidationReport",
    "build_validation_summary",
    "validate_final_project",
    "validate_kdenlive_file",
    "PhraseMatch",
    "locate_phrase",
    "render_compact_script",
    "sanitize_transcript_text",
    "TimelineOccupancy",
    "OccupancyInterval",
    "load_timeline_occupancy",
    "SceneSegment",
    "SceneMap",
    "build_scene_map",
    "load_scene_map",
    "AudioEnvelope",
    "load_audio_envelope",
]
````

## File: vf-core/src/vf_core/approved_media.py
````python
"""Approved-media libraries (``~/.vf-studio/approved/{sfx,music,broll}``)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

ApprovedSourceMode = Literal["auto", "approved_only", "online_only"]
ApprovedKind = Literal["sfx", "music", "broll"]
MediaFilter = Literal["all", "video", "image", "audio"]

_AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"}
_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_EXTENSIONS_BY_FILTER: dict[str, set[str]] = {
    "audio": _AUDIO_EXTENSIONS,
    "video": _VIDEO_EXTENSIONS,
    "image": _IMAGE_EXTENSIONS,
    "all": _AUDIO_EXTENSIONS | _VIDEO_EXTENSIONS | _IMAGE_EXTENSIONS,
}


def default_approved_root() -> Path:
    """Persistent per-user approved-media root."""
    return Path.home() / ".vf-studio" / "approved"


def resolve_approved_dir(
    kind: ApprovedKind,
    *,
    explicit_dir: str | Path | None = None,
    search_from: str | Path | None = None,
) -> Path:
    """Resolve the approved dir for ``kind`` by precedence.

    explicit_dir -> ``$VF_STUDIO_APPROVED_DIR/<kind>`` ->
    ``<search_from>/approved/<kind>`` (when it exists) ->
    ``~/.vf-studio/approved/<kind>``.
    """
    if explicit_dir:
        return Path(explicit_dir).expanduser()
    env_root = os.environ.get("VF_STUDIO_APPROVED_DIR", "").strip()
    if env_root:
        return Path(env_root).expanduser() / kind
    if search_from is not None:
        base = Path(search_from).expanduser()
        if base.is_file():
            base = base.parent
        local = base / "approved" / kind
        if local.is_dir():
            return local
    return default_approved_root() / kind


def list_approved_media(
    kind: ApprovedKind,
    *,
    explicit_dir: str | Path | None = None,
    search_from: str | Path | None = None,
    media_filter: MediaFilter = "all",
) -> list[Path]:
    """Deterministic valid media files in the approved dir.

    Hidden files, ``.tmp`` leftovers and zero-byte files are
    ignored. Missing directories return ``[]``.
    """
    directory = resolve_approved_dir(
        kind,
        explicit_dir=explicit_dir,
        search_from=search_from,
    )
    if not directory.is_dir():
        return []
    extensions = _EXTENSIONS_BY_FILTER[media_filter]
    found: list[Path] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith(".") or path.name.endswith(".tmp"):
            continue
        if path.suffix.lower() not in extensions:
            continue
        try:
            if path.stat().st_size <= 0:
                continue
        except OSError:
            continue
        found.append(path)
    return found
````

## File: vf-core/src/vf_core/audio.py
````python
"""Loudness measurement, two-pass normalization and WAV reading."""

from __future__ import annotations

import json
import os
import wave
from pathlib import Path
from uuid import uuid4

import numpy as np

from .ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe


def _extract_last_json(text: str) -> dict[str, object]:
    start = text.rfind("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise CoreMediaError(
            "could not find loudnorm JSON in ffmpeg output",
            code="loudnorm_failed",
            stderr_tail=text[-1000:],
        )
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise CoreMediaError(
            "invalid loudnorm JSON in ffmpeg output",
            code="loudnorm_failed",
            stderr_tail=text[-1000:],
        ) from exc
    if not isinstance(payload, dict):
        raise CoreMediaError(
            "invalid loudnorm JSON in ffmpeg output",
            code="loudnorm_failed",
        )
    return payload


def _pre_filter_prefix(pre_filter: str) -> str:
    cleaned = str(pre_filter or "").strip()
    return f"{cleaned}," if cleaned else ""


def _measure_payload(
    path: Path,
    *,
    target_lufs: float,
    true_peak: float,
    lra: float,
    pre_filter: str = "",
) -> dict[str, object]:
    ffmpeg = find_ffmpeg()
    completed = run_ffmpeg_safe(
        [
            ffmpeg,
            "-i",
            str(path),
            "-af",
            (
                f"{_pre_filter_prefix(pre_filter)}"
                f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}"
                ":print_format=json"
            ),
            "-f",
            "null",
            "-",
        ],
        timeout=120.0,
        stage="loudness_measure",
    )
    return _extract_last_json(completed.stderr)


def measure_loudness(path: Path) -> tuple[float, float]:
    payload = _measure_payload(
        Path(path),
        target_lufs=-16.0,
        true_peak=-1.5,
        lra=9.0,
    )
    return float(payload["input_i"]), float(payload["input_tp"])


def normalize_loudness_2pass(
    source_path: Path,
    output_path: Path,
    *,
    target_lufs: float = -16.0,
    true_peak_dbtp: float = -1.5,
    sample_rate: int = 48000,
    pre_filter: str = "",
) -> dict[str, float]:
    source = Path(source_path)
    output = Path(output_path)
    if not source.is_file():
        raise CoreMediaError(
            f"source audio not found: {source}",
            code="media_not_found",
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    first = _measure_payload(
        source,
        target_lufs=target_lufs,
        true_peak=true_peak_dbtp,
        lra=9.0,
        pre_filter=pre_filter,
    )
    required = {
        "input_i",
        "input_tp",
        "input_lra",
        "input_thresh",
        "target_offset",
    }
    missing = required.difference(first)
    if missing:
        raise CoreMediaError(
            f"loudnorm payload missing keys: {sorted(missing)}",
            code="loudnorm_failed",
        )
    temporary = output.with_name(
        f".{output.stem}.{uuid4().hex}.tmp{output.suffix}"
    )
    cleaned: list[Path] = [temporary]
    try:
        ffmpeg = find_ffmpeg()
        graph = (
            f"{_pre_filter_prefix(pre_filter)}"
            f"loudnorm=I={target_lufs}:TP={true_peak_dbtp}:LRA=9:"
            f"measured_I={first['input_i']}:"
            f"measured_TP={first['input_tp']}:"
            f"measured_LRA={first['input_lra']}:"
            f"measured_thresh={first['input_thresh']}:"
            f"offset={first['target_offset']}:linear=true,"
            f"aresample={sample_rate}"
        )
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-i",
                str(source),
                "-af",
                graph,
                "-c:a",
                "pcm_s24le",
                "-ar",
                str(sample_rate),
                str(temporary),
            ],
            timeout=180.0,
            stage="loudness_pass1",
        )
        measured, _ = measure_loudness(temporary)
        applied_gain = 0.0
        correction = target_lufs - measured
        if abs(correction) > 0.6:
            corrected = output.with_name(
                f".{output.stem}.{uuid4().hex}.corrected"
                f"{output.suffix}"
            )
            cleaned.append(corrected)
            run_ffmpeg_safe(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(temporary),
                    "-af",
                    f"volume={correction:.3f}dB,"
                    f"aresample={sample_rate}",
                    "-c:a",
                    "pcm_s24le",
                    "-ar",
                    str(sample_rate),
                    str(corrected),
                ],
                timeout=180.0,
                stage="loudness_correction",
            )
            temporary.unlink(missing_ok=True)
            temporary = corrected
            applied_gain = correction
            measured, _ = measure_loudness(temporary)
        os.replace(temporary, output)
        return {
            "input_lufs": float(first["input_i"]),
            "output_lufs": measured,
            "applied_gain_db": applied_gain,
        }
    finally:
        for item in cleaned:
            item.unlink(missing_ok=True)


def read_wav_mono_float32(
    path: Path,
) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        sample_width = handle.getsampwidth()
        frame_rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
    if handle.getnframes() == 0:
        return np.empty(0, dtype=np.float32), frame_rate
    if channels <= 0:
        return np.empty(0, dtype=np.float32), frame_rate
    if sample_width == 2:
        values = np.frombuffer(raw, dtype="<i2").astype(np.float32)
        values /= 32768.0
    elif sample_width == 3:
        usable = len(raw) - (len(raw) % 3)
        octets = np.frombuffer(
            raw[:usable],
            dtype=np.uint8,
        ).reshape(-1, 3).astype(np.int32)
        values = (
            octets[:, 0]
            | (octets[:, 1] << 8)
            | (octets[:, 2] << 16)
        )
        values = np.where(
            values & 0x800000,
            values - 0x1000000,
            values,
        ).astype(np.float32)
        values /= 8388608.0
    elif sample_width == 4:
        values = np.frombuffer(raw, dtype="<i4").astype(np.float32)
        values /= 2147483648.0
    else:
        raise ValueError(
            f"unsupported WAV sample width: {sample_width} bytes"
        )
    if channels > 1:
        values = values.reshape(-1, channels).mean(axis=1)
    return values.astype(np.float32), frame_rate
````

## File: vf-core/src/vf_core/browser.py
````python
"""Browser discovery for local HTML review pages."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def find_windows_browser() -> Path | None:
    candidates: list[Path] = []
    if sys.platform == "win32":
        roots = [
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")),
            Path(
                os.environ.get(
                    "PROGRAMFILES(X86)",
                    "C:/Program Files (x86)",
                )
            ),
            Path(os.environ.get("LOCALAPPDATA", "")),
        ]
        relative = (
            "Microsoft/Edge/Application/msedge.exe",
            "Google/Chrome/Application/chrome.exe",
        )
        for root in roots:
            for item in relative:
                candidates.append(root / item)
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None
````

## File: vf-core/src/vf_core/cli.py
````python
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
        "project_not_found",
        "unsafe_organize_target_workspace",
        "unsafe_organize_target_not_project",
    ):
        if code in message:
            return code
    return "error"


def _check_transcript(args: argparse.Namespace) -> int:
    video = Path(args.video)
    transcript_path = (
        Path(args.transcript) if args.transcript else None
    )
    try:
        transcript, found = resolve_transcript(
            video,
            transcript_path=transcript_path,
            allow_fallback_asr=bool(args.fallback_asr),
        )
        output = (
            Path(args.out)
            if args.out
            else video.parent / "transcript_check.html"
        )
        html_path = build_transcript_check_html(
            video,
            found,
            output,
        )
        payload = {
            "ok": True,
            "html_path": str(html_path.resolve()),
            "sentence_count": len(transcript.sentences),
            "word_count": sum(
                len(sentence.words)
                for sentence in transcript.sentences
            ),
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
        project_raw = getattr(args, "kdenlive", "") or getattr(
            args, "project", ""
        )
        project = Path(project_raw)
        raw_output = getattr(args, "output_dir", "") or ""
        output_dir = (
            Path(raw_output)
            if raw_output
            else project.expanduser().resolve().parent
        )
        payload = generate_qa_contact_sheet(
            project,
            output_dir,
            max_frames=int(args.max_frames),
            timeout_sec=float(args.timeout),
            job_state_path=(
                Path(args.job_state) if args.job_state else None
            ),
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
            job_state_path=(
                Path(args.job_state) if args.job_state else None
            ),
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


def _clean_cache(args: argparse.Namespace) -> int:
    try:
        payload = clean_project_cache(
            Path(args.output_dir), dry_run=bool(args.dry_run)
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
            payload["freed_bytes"] = int(
                payload.get("freed_bytes", 0)
            ) + int(pool_result["freed_bytes"])
            payload["remaining_bytes"] = int(
                payload.get("remaining_bytes", 0)
            ) + int(pool_result["remaining_bytes"])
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
    profiles = [
        profile.model_dump(mode="json")
        for profile in list_channel_profiles()
    ]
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
            near_sec=(
                float(args.near_sec) if args.near_sec is not None else None
            ),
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
            Path(args.source), which=which  # type: ignore[arg-type]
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

        if job.base_timeline_path and not Path(
            job.base_timeline_path
        ).is_absolute():
            job = job.model_copy(
                update={
                    "base_timeline_path": str(
                        _resolve_raw(job.base_timeline_path)
                    )
                }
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
        elif job.layout_version >= 2 or (
            project_root / "_dados"
        ).is_dir():
            output = project_root / "_dados" / "state" / "scene_map.json"
        elif job.scene_map_path:
            output = _resolve_raw(job.scene_map_path)
        else:
            output = job_path.parent / "scene_map.json"
        output = output.resolve()
        cache_map: Path | None = None
        if video_for_cache is not None:
            cache_map = (
                resolve_video_cache_dir(video_for_cache)
                / "base_export"
                / "scene_map.json"
            )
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
                job.model_copy(
                    update={"scene_map_path": absolute_output}
                ),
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
            job_state_path=(
                Path(args.job_state) if args.job_state else None
            ),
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
            job_state_path=(
                Path(args.job_state) if args.job_state else None
            ),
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
    cache_prune_parser.add_argument(
        "--max-age-days", type=float, default=30.0
    )
    cache_prune_parser.add_argument(
        "--max-total-gb", type=float, default=10.0
    )
    cache_prune_parser.add_argument("--dry-run", action="store_true")
    cache_prune_parser.add_argument(
        "--include-pool", action="store_true"
    )

    organize_parser = subparsers.add_parser("organize-output")
    organize_parser.add_argument("output_dir")
    organize_parser.add_argument("--dry-run", action="store_true")
    organize_parser.add_argument("--force", action="store_true")

    locate_parser = subparsers.add_parser("locate-phrase")
    locate_parser.add_argument("source")
    locate_parser.add_argument("query")
    locate_parser.add_argument("--near-sec", type=float, default=None)
    locate_parser.add_argument("--max-matches", type=int, default=5)
    locate_parser.add_argument(
        "--which", choices=("edited", "source"), default="edited"
    )

    script_parser = subparsers.add_parser("script")
    script_parser.add_argument("source")
    script_parser.add_argument(
        "--which", choices=("edited", "source"), default="edited"
    )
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
        payload = _health(
            Path(args.work_dir) if args.work_dir else None
        )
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
````

## File: vf-core/src/vf_core/contracts.py
````python
"""Universal Pydantic contracts and atomic JSON I/O."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal, TypeVar
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

T = TypeVar("T", bound=BaseModel)

CaptionSize = Literal["pequena", "media", "grande"]
CaptionPosition = Literal["bottom", "lower_third", "center"]


def validate_source_url(value: str) -> str:
    """Reject malformed/truncated source URLs (empty means unknown)."""
    if not value:
        return value
    if any(character.isspace() for character in value):
        raise ValueError("source_url must not contain whitespace")
    if not value.startswith(("http://", "https://")):
        raise ValueError("source_url must start with http:// or https://")
    if "..." in value:
        raise ValueError("source_url looks truncated ('...')")
    return value


class EditedWord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    word: str
    edited_start_sec: float = Field(ge=0.0)
    edited_end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(ge=0.0)
    clip_id: str = ""
    prob: float = Field(default=1.0, ge=0.0, le=1.0)
    timing_source: Literal["whisper", "ctc"] = "whisper"

    @model_validator(mode="after")
    def _check_bounds(self) -> EditedWord:
        if self.edited_end_sec < self.edited_start_sec:
            raise ValueError("edited_end_sec must be >= edited_start_sec")
        if self.source_end_sec < self.source_start_sec:
            raise ValueError("source_end_sec must be >= source_start_sec")
        return self


class EditedSentence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(ge=0)
    clip_id: str = ""
    edited_start_sec: float = Field(ge=0.0)
    edited_end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(ge=0.0)
    text: str
    words: list[EditedWord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_bounds(self) -> EditedSentence:
        if self.edited_end_sec < self.edited_start_sec:
            raise ValueError("edited_end_sec must be >= edited_start_sec")
        if self.source_end_sec < self.source_start_sec:
            raise ValueError("source_end_sec must be >= source_start_sec")
        return self


class EditedTranscript(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    origin: Literal["vf_cut", "fallback_asr"] = "vf_cut"
    language: str = "pt"
    source_video: str = Field(min_length=1)
    edited_video: str = ""
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    edited_duration_sec: float = Field(ge=0.0)
    sentences: list[EditedSentence] = Field(default_factory=list)


class AssetEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    stage: Literal["captions", "broll", "motion", "audio", "shorts"]
    kind: Literal["video", "image", "card", "audio", "music", "sfx", "subtitle"]
    path: str = Field(min_length=1)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    duration_sec: float = Field(gt=0.0)
    z_hint: int = Field(default=10, ge=0, le=50)
    has_alpha: bool = False
    provider: str = "local"
    creator: str = ""
    license: str = "unknown"
    license_version: str = ""
    source_url: str = ""
    approved: bool = True
    screen_zone: Literal[
        "bottom", "top", "left", "right", "center", "fullscreen", ""
    ] = ""
    meta: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_range(self) -> AssetEntry:
        if self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be > start_sec")
        validate_source_url(self.source_url)
        return self


class StageManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    stage: Literal["captions", "broll", "motion", "audio", "shorts"]
    base_video: str = Field(min_length=1)
    assets: list[AssetEntry] = Field(default_factory=list)
    kdenlive_path: str = ""
    preview_path: str = ""
    created_at_utc: str = Field(min_length=1)
    meta: dict[str, Any] = Field(default_factory=dict)


class JobState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    job_id: str = Field(min_length=1)
    project_dir: str = Field(min_length=1)
    source_video: str = Field(min_length=1)
    base_video: str = ""
    base_timeline_path: str = ""
    edited_transcript_path: str = ""
    source_transcript_path: str = ""
    audio_envelope_path: str = ""
    scene_map_path: str = ""
    channel_profile: str = ""
    hide_v1: bool = False
    text_corrections: dict[str, str] = Field(default_factory=dict)
    glossary: list[str] = Field(default_factory=list)
    cut_aligned_words_path: str = ""
    kdenlive_path: str = ""
    completed_stages: list[str] = Field(default_factory=list)
    skipped_stages: list[str] = Field(default_factory=list)
    stale_stages: list[str] = Field(default_factory=list)
    layout_version: int = 1
    video_fingerprint: str = ""
    manifests: dict[str, str] = Field(default_factory=dict)


class AudioEnvelope(BaseModel):
    """Edited-timeline RMS envelope shared via the JobState bus."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    sample_rate: int = 16000
    hop_ms: int = 10
    noise_floor_db: float = -55.0
    rms_db_10ms: list[float] = Field(default_factory=list)


def _resolve_bus_path(job: JobState, raw: str) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    return Path(job.project_dir).expanduser() / path


def load_audio_envelope(
    source: JobState | Path | str,
) -> AudioEnvelope | None:
    """Load the edited audio envelope referenced by a job, if any.

    Accepts a ``JobState``, a path to a job-state JSON or a direct
    path to an envelope JSON. Returns ``None`` when the bus field is
    empty or the file does not exist (never raises).
    """
    if isinstance(source, JobState):
        if not source.audio_envelope_path:
            return None
        target = _resolve_bus_path(source, source.audio_envelope_path)
        if not target.is_file():
            return None
        return read_json_model(target, AudioEnvelope)
    path = Path(source).expanduser()
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if "audio_envelope_path" in payload or "job_id" in payload:
        try:
            job = JobState.model_validate(payload)
        except ValidationError:
            return None
        return load_audio_envelope(job)
    try:
        return AudioEnvelope.model_validate(payload)
    except ValidationError:
        return None


class ReviewItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    kind: Literal["video", "image", "audio", "card"]
    local_path: str = Field(min_length=1)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    spoken_context: str = ""
    title: str = ""
    note: str = ""
    creator: str = ""
    license: str = ""
    license_version: str = ""
    provider: str = ""
    source_url: str = ""
    motion: str = ""
    slot_index: int = Field(default=-1)
    candidate_id: str = ""
    anchor_word: str = ""
    anchor_word_sec: float | None = None
    covered_text: str = ""
    alternatives: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_source_url(self) -> ReviewItem:
        validate_source_url(self.source_url)
        return self



class KdenliveGuide(BaseModel):
    """Native Kdenlive timeline guide marker."""

    model_config = ConfigDict(extra="forbid")

    pos: int = Field(ge=0)
    comment: str = Field(min_length=1)
    type: int = Field(default=0, ge=0, le=8)


def write_json_atomic(
    path: Path,
    model_or_dict: BaseModel | dict[str, Any],
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        model_or_dict.model_dump(mode="json")
        if isinstance(model_or_dict, BaseModel)
        else model_or_dict
    )
    temporary = target.with_name(
        f".{target.name}.{uuid4().hex}.tmp"
    )
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def read_json_model(path: Path, model_cls: type[T]) -> T:
    text = Path(path).read_text(encoding="utf-8-sig")
    return model_cls.model_validate_json(text)
````

## File: vf-core/src/vf_core/env.py
````python
"""Workspace ``.env`` loading without leaking secret values."""

from __future__ import annotations

import os
import re
import sys
import warnings
from pathlib import Path

from .workspace import write_text_atomic

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_THIRD_PARTY_WARNING_MODULE = r"^(?!vf_).*"


def configure_clean_cli() -> None:
    """Keep CLI stderr clean: UTF-8/replace streams, no third-party noise.

    Suppresses ``DeprecationWarning`` raised outside ``vf_*`` packages and
    reconfigures stdout/stderr to UTF-8 with ``errors="replace"`` so
    PT-BR output never crashes on legacy consoles. Streams without a
    ``reconfigure`` method (captured/replaced streams) are left alone.
    """
    try:
        # authlib.deprecate registers simplefilter("always") for its
        # DeprecationWarning subclass at import time; importing it
        # first lets the ignore filter below (inserted at the front)
        # win over that later "always" during FastMCP/authlib imports.
        import authlib.deprecate  # noqa: F401
    except ImportError:
        pass
    warnings.filterwarnings(
        "ignore",
        category=DeprecationWarning,
        module=_THIRD_PARTY_WARNING_MODULE,
    )
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def _start_dir(search_from: Path | None) -> Path:
    if search_from is None:
        return Path(__file__).resolve().parent
    candidate = Path(search_from).expanduser()
    if candidate.is_dir():
        return candidate.resolve()
    return candidate.resolve().parent


def _candidate_dirs(search_from: Path | None) -> list[Path]:
    dirs: list[Path] = []

    def add(path: Path) -> None:
        resolved = path.resolve()
        if resolved not in dirs:
            dirs.append(resolved)

    add(Path.cwd())
    current = _start_dir(search_from)
    for _level in range(4):
        add(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    return dirs


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not _KEY_RE.match(key):
            continue
        value = value.strip()
        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in {"'", '"'}
        ):
            value = value[1:-1]
        values[key] = value
    return values


def mask_secret(value: str) -> str:
    """Mask a secret for display: empty, ``****`` or ``abcd...wxyz``."""
    text = str(value or "")
    if not text:
        return ""
    if len(text) <= 8:
        return "****"
    return f"{text[:4]}...{text[-4:]}"


def resolve_workspace_env_path(
    search_from: Path | None = None,
) -> Path:
    """First existing ``.env`` in the workspace search dirs (or cwd target)."""
    dirs = _candidate_dirs(search_from)
    for directory in dirs:
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    return dirs[0] / ".env" if dirs else Path.cwd() / ".env"


def upsert_env_key(env_path: Path, key: str, value: str) -> Path:
    """Atomically set ``key=value`` in an env file, preserving other lines.

    Comments and the order of unrelated lines are preserved. An empty
    value writes a bare ``KEY=`` line (removal semantics).
    """

    name = str(key or "").strip()
    if not _KEY_RE.match(name):
        raise ValueError("invalid_env_key")
    text_value = str(value or "")
    if "\n" in text_value or "\r" in text_value:
        raise ValueError("invalid_env_value")
    target = Path(env_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = (
        target.read_text(encoding="utf-8").splitlines()
        if target.is_file()
        else []
    )
    key_line_re = re.compile(
        r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*="
    )
    replaced = False
    output_lines: list[str] = []
    for line in lines:
        if key_line_re.match(line):
            if not replaced:
                output_lines.append(f"{name}={text_value}")
                replaced = True
            continue
        output_lines.append(line)
    if not replaced:
        output_lines.append(f"{name}={text_value}")
    content = "\n".join(output_lines) + "\n"
    return write_text_atomic(target, content)


def user_env_path() -> Path:
    """Persistent per-user .env that survives studio updates."""
    return Path.home() / ".vf-studio" / ".env"


def load_workspace_env(search_from: Path | None = None) -> list[str]:
    """Load the first ``.env`` found, filling only absent/empty values.

    Returns the names of the keys that were actually set (never values).
    """
    for directory in _candidate_dirs(search_from):
        env_path = directory / ".env"
        if not env_path.is_file():
            continue
        loaded: list[str] = []
        for key, value in _parse_env_file(env_path).items():
            if os.environ.get(key):
                continue
            os.environ[key] = value
            loaded.append(key)
        _fill_from_user_env(loaded)
        return loaded
    loaded = _fill_from_user_env([])
    return loaded


def _fill_from_user_env(loaded: list[str]) -> list[str]:
    user_path = user_env_path()
    if not user_path.is_file():
        return loaded
    for key, value in _parse_env_file(user_path).items():
        # Fill absent *and empty* values (an empty local KEY= must
        # not shadow a real user value); never overwrite non-empty.
        if os.environ.get(key):
            continue
        if not value:
            continue
        os.environ[key] = value
        if key not in loaded:
            loaded.append(key)
    return loaded
````

## File: vf-core/src/vf_core/envelope.py
````python
"""Cumulative Kdenlive envelope compiler for staged assets."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import (
    AssetEntry,
    JobState,
    KdenliveGuide,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from .ffmpeg import CoreMediaError, probe_media
from .kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCornersSpec,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    KdenliveVolumeKeyframe,
    compile_kdenlive_project,
)
from .timeline_occupancy import subtract_windows


class BaseTimeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    source_video: str = Field(min_length=1)
    edited_duration_sec: float = Field(ge=0.0)
    profile: KdenliveProfile
    assets: list[KdenliveAsset] = Field(default_factory=list)
    tracks: list[KdenliveTrackSpec] = Field(default_factory=list)


def base_timeline_from_video(video_path: Path) -> BaseTimeline:
    """Build a two-track timeline preserving the whole source video."""
    video = Path(video_path).expanduser().resolve()
    probe = probe_media(video)
    if not probe.has_video or probe.total_frames <= 0:
        raise CoreMediaError(
            f"invalid video for base timeline: {video}",
            code="invalid_video",
        )
    duration_frames = probe.total_frames
    profile = KdenliveProfile(
        width=probe.width,
        height=probe.height,
        fps_num=probe.fps_num,
        fps_den=probe.fps_den,
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video),
        kind="video",
        duration_frames=duration_frames,
        width=probe.width,
        height=probe.height,
        fps_num=probe.fps_num,
        fps_den=probe.fps_den,
        sample_rate=probe.sample_rate,
        channels=probe.channels or 2,
        video_index=max(0, probe.video_stream_index),
        audio_index=max(0, probe.audio_stream_index),
        bit_rate=probe.bit_rate,
        file_size=probe.file_size,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=duration_frames,
        av_group_key="source",
    )
    audio_clips = [clip] if probe.has_audio else []
    return BaseTimeline(
        source_video=str(video),
        edited_duration_sec=(
            duration_frames * probe.fps_den / probe.fps_num
        ),
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=audio_clips,
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[clip],
            ),
        ],
    )


def upsert_stage_manifest(
    job_state_path: Path,
    manifest: StageManifest,
    manifest_path: Path,
    *,
    kdenlive_path: Path | None = None,
) -> JobState:
    """Write a stage manifest and merge it into an existing JobState."""
    job_path = Path(job_state_path)
    manifest_file = Path(manifest_path)
    write_json_atomic(manifest_file, manifest)
    job = read_json_model(job_path, JobState)
    completed = list(job.completed_stages)
    if manifest.stage not in completed:
        completed.append(manifest.stage)
    manifests = dict(job.manifests)
    manifests[manifest.stage] = str(manifest_file.resolve())
    update: dict[str, Any] = {
        "completed_stages": completed,
        "manifests": manifests,
    }
    if kdenlive_path is not None:
        update["kdenlive_path"] = str(Path(kdenlive_path).resolve())
    updated = job.model_copy(update=update)
    write_json_atomic(job_path, updated)
    return updated


def _resolve_from_job(job_path: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else job_path.parent / path


def _load_base_timeline(job: JobState, job_path: Path) -> BaseTimeline:
    if job.base_timeline_path:
        return read_json_model(
            _resolve_from_job(job_path, job.base_timeline_path),
            BaseTimeline,
        )
    source = job.base_video or job.source_video
    return base_timeline_from_video(
        _resolve_from_job(job_path, source)
    )


def _frame_at(seconds: float, profile: KdenliveProfile) -> int:
    return max(
        0,
        int(round(seconds * profile.fps_num / profile.fps_den)),
    )


def strip_final_suffix(stem: str) -> str:
    """Remove repeated trailing ``_final`` suffixes from a stem."""
    result = str(stem)
    while result.endswith("_final"):
        result = result[: -len("_final")]
    return result


def canonical_final_kdenlive_path(output_dir: Path, stem: str) -> Path:
    """Single cumulative project path: ``<output_dir>/<stem>_final.kdenlive``."""
    return Path(output_dir) / f"{strip_final_suffix(stem)}_final.kdenlive"


def stage_kdenlive_path(output_dir: Path, stem: str, stage: str) -> Path:
    """Per-stage snapshot path (``_dados/intermediarios/stages/`` when
    the `_dados/` layout exists, else ``<output_dir>/stages/``)."""
    if (Path(output_dir) / "_dados").is_dir():
        return (
            Path(output_dir)
            / "_dados"
            / "intermediarios"
            / "stages"
            / f"{stem}_{stage}.kdenlive"
        )
    return Path(output_dir) / "stages" / f"{stem}_{stage}.kdenlive"


def _first_video_track(base: BaseTimeline) -> KdenliveTrackSpec | None:
    for track in base.tracks:
        if track.name == "V1" and track.kind == "video":
            return track
    for track in base.tracks:
        if track.kind == "video":
            return track
    return None


def map_edited_window_to_source(
    base: BaseTimeline,
    start_sec: float,
    end_sec: float,
) -> list[dict[str, float]]:
    """Map an edited-timeline window to real source segments on ``V1``.

    Walks the clips of the first video track intersecting
    ``[start_sec, end_sec)`` (frame-accurate via the base profile fps)
    and returns contiguous segments with edited/source bounds, so mode
    ``2b`` consumers (shorts face tracking, motion text-behind) sample
    the *source* video exactly where the edited timeline shows it.
    Returns ``[]`` when nothing intersects (no video track / outside).
    """
    if start_sec < 0:
        raise ValueError("start_sec must be >= 0")
    if end_sec <= start_sec:
        raise ValueError("end_sec must be > start_sec")
    track = _first_video_track(base)
    if track is None:
        return []
    fps = base.profile.fps_num / base.profile.fps_den
    window_start = _frame_at(start_sec, base.profile)
    window_end = _frame_at(end_sec, base.profile)
    segments: list[dict[str, float]] = []
    ordered = sorted(track.clips, key=lambda clip: clip.timeline_in_frame)
    for clip in ordered:
        clip_start = clip.timeline_in_frame
        clip_end = clip_start + clip.duration_frames
        start = max(clip_start, window_start)
        end = min(clip_end, window_end)
        if end <= start:
            continue
        duration_sec = (end - start) / fps
        source_start_sec = (
            clip.source_in_frame + (start - clip_start)
        ) / fps
        segments.append(
            {
                "edited_start_sec": start / fps,
                "edited_end_sec": end / fps,
                "source_start_sec": source_start_sec,
                "source_end_sec": source_start_sec + duration_sec,
                "duration_sec": duration_sec,
            }
        )
    return segments


def _unique_id(raw: str, used: set[str]) -> str:
    candidate = raw
    index = 2
    while candidate in used:
        candidate = f"{raw}_{index}"
        index += 1
    used.add(candidate)
    return candidate


def _entry_frames(
    entry: AssetEntry,
    profile: KdenliveProfile,
) -> tuple[int, int]:
    start = _frame_at(entry.start_sec, profile)
    end = _frame_at(entry.end_sec, profile)
    return start, max(1, end - start)


def _meta_int(meta: dict[str, Any], key: str, default: int = 0) -> int:
    try:
        return int(meta.get(key, default) or default)
    except (TypeError, ValueError):
        return default


def _meta_float(
    meta: dict[str, Any],
    key: str,
    default: float = 0.0,
) -> float:
    raw = meta.get(key, default)
    if isinstance(raw, bool):
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


def _crop_spec(raw: Any) -> KdenliveCropSpec | None:
    if raw is None:
        return None
    if isinstance(raw, KdenliveCropSpec):
        return raw
    return KdenliveCropSpec.model_validate(raw)


def _corners_spec(raw: Any) -> KdenliveCornersSpec | None:
    if raw is None:
        return None
    if isinstance(raw, KdenliveCornersSpec):
        return raw
    return KdenliveCornersSpec.model_validate(raw)


def _bin_key(kind: str, raw_path: str) -> tuple[str, str]:
    resolved = Path(raw_path).expanduser().resolve().as_posix()
    return (kind, resolved)


def _transform_keyframes(
    meta: dict[str, Any],
) -> list[KdenliveTransformKeyframe]:
    raw = meta.get("transform_keyframes") or []
    if not isinstance(raw, list):
        return []
    return [
        KdenliveTransformKeyframe.model_validate(item)
        for item in raw
    ]


def _volume_keyframes(
    meta: dict[str, Any],
) -> list[KdenliveVolumeKeyframe]:
    raw = meta.get("volume_keyframes") or []
    if not isinstance(raw, list):
        return []
    return [
        KdenliveVolumeKeyframe.model_validate(item)
        for item in raw
    ]


def _asset_from_entry(
    entry: AssetEntry,
    *,
    asset_id: str,
    kind: Literal["video", "audio", "image"],
    duration_frames: int,
    profile: KdenliveProfile,
) -> KdenliveAsset:
    meta = entry.meta
    if kind == "audio":
        video_index = -1
        audio_index = _meta_int(meta, "audio_index", 0)
    elif kind == "image":
        video_index = 0
        audio_index = -1
    else:
        video_index = _meta_int(meta, "video_index", 0)
        audio_index = _meta_int(meta, "audio_index", 1)
    return KdenliveAsset(
        asset_id=asset_id,
        path=entry.path,
        kind=kind,
        duration_frames=max(1, duration_frames),
        width=_meta_int(meta, "width", 0),
        height=_meta_int(meta, "height", 0),
        fps_num=max(1, _meta_int(meta, "fps_num", profile.fps_num)),
        fps_den=max(1, _meta_int(meta, "fps_den", profile.fps_den)),
        sample_rate=max(1, _meta_int(meta, "sample_rate", 48000)),
        channels=max(0, _meta_int(meta, "channels", 2)),
        video_index=video_index,
        audio_index=audio_index,
        bit_rate=_meta_int(meta, "bit_rate", 0),
        file_size=_meta_int(meta, "file_size", 0),
    )


def _clip_from_entry(
    entry: AssetEntry,
    *,
    asset_id: str,
    kind: Literal["video", "audio", "image"],
    profile: KdenliveProfile,
) -> KdenliveClipItem:
    timeline_in, duration = _entry_frames(entry, profile)
    meta = entry.meta
    source_in = max(0, _meta_int(meta, "source_in_frame", 0))
    asset_duration = _meta_int(meta, "asset_duration_frames", 0)
    if asset_duration > 0 and kind in {"audio", "video"}:
        excess = source_in + duration - asset_duration
        if 0 < excess <= 2:
            duration = max(1, asset_duration - source_in)
    if asset_duration > 0:
        source_in = min(
            source_in, max(0, asset_duration - duration)
        )
    av_group_key = str(meta.get("av_group_key") or entry.asset_id)
    if kind == "audio":
        return KdenliveClipItem(
            asset_id=asset_id,
            timeline_in_frame=timeline_in,
            source_in_frame=source_in,
            duration_frames=duration,
            av_group_key=av_group_key,
            fade_in_frames=max(0, _meta_int(meta, "fade_in_frames", 0)),
            fade_out_frames=max(0, _meta_int(meta, "fade_out_frames", 0)),
            volume_keyframes=_volume_keyframes(meta),
            gain_db=max(
                -60.0,
                min(24.0, _meta_float(meta, "gain_db", 0.0)),
            ),
        )
    crop_spec = _crop_spec(meta.get("crop"))
    # Legitimate split-screen / screen-speaker clips combine an
    # avfilter.crop with an oversized cover transform; never
    # discard transform keyframes based on width alone.
    transform_keyframes = _transform_keyframes(meta)
    return KdenliveClipItem(
        asset_id=asset_id,
        timeline_in_frame=timeline_in,
        source_in_frame=source_in,
        duration_frames=duration,
        av_group_key=av_group_key,
        video_fade_in_frames=max(
            0,
            _meta_int(
                meta,
                "video_fade_in_frames",
                _meta_int(meta, "fade_in_frames", 0),
            ),
        ),
        video_fade_out_frames=max(
            0,
            _meta_int(
                meta,
                "video_fade_out_frames",
                _meta_int(meta, "fade_out_frames", 0),
            ),
        ),
        transform_keyframes=transform_keyframes,
        crop=crop_spec,
        corners=_corners_spec(meta.get("corners")),
    )


def _next_track_number(existing: set[str], prefix: str) -> int:
    numbers = [
        int(name[len(prefix):])
        for name in existing
        if name.startswith(prefix)
        and name[len(prefix):].isdigit()
    ]
    return max(numbers, default=1) + 1


def _overlaps(
    intervals: list[tuple[int, int]],
    start: int,
    end: int,
) -> bool:
    return any(start < other_end and end > other_start for other_start, other_end in intervals)


def _allocate_tracks(
    entries: list[tuple[str, AssetEntry]],
    *,
    kind: Literal["audio", "video", "image"],
    prefix: str,
    profile: KdenliveProfile,
    used_asset_ids: set[str],
    existing_names: set[str],
    assets_out: list[KdenliveAsset],
    bin_asset_ids: dict[tuple[str, str], str] | None = None,
    preferred_first_name: str | None = None,
    reserved_names: set[str] | None = None,
) -> list[KdenliveTrackSpec]:
    if bin_asset_ids is None:
        bin_asset_ids = {}
    buckets: list[tuple[KdenliveTrackSpec, list[tuple[int, int]]]] = []
    for stage, entry in sorted(
        entries,
        key=lambda item: (item[1].z_hint, item[1].start_sec, item[0]),
    ):
        entry_kind = _asset_kind(entry) or kind
        bin_key = _bin_key(entry_kind, entry.path)
        known_asset_id = bin_asset_ids.get(bin_key)
        if known_asset_id is not None:
            asset_id = known_asset_id
            reused_asset = True
        else:
            asset_id = _unique_id(
                f"{stage}_{entry.asset_id}",
                used_asset_ids,
            )
            bin_asset_ids[bin_key] = asset_id
            reused_asset = False
        start, duration = _entry_frames(entry, profile)
        end = start + duration
        source_in = max(0, _meta_int(entry.meta, "source_in_frame", 0))
        asset_frames = max(
            source_in + duration,
            _meta_int(entry.meta, "asset_duration_frames", 0),
        )
        clip = _clip_from_entry(
            entry,
            asset_id=asset_id,
            kind=entry_kind,
            profile=profile,
        )
        target: KdenliveTrackSpec | None = None
        for track, intervals in buckets:
            if not _overlaps(intervals, start, end):
                target = track
                intervals.append((start, end))
                break
        if target is None:
            if (
                not buckets
                and preferred_first_name is not None
                and preferred_first_name not in existing_names
            ):
                name = preferred_first_name
            else:
                number = _next_track_number(existing_names, prefix)
                name = f"{prefix}{number}"
                while reserved_names and name in reserved_names:
                    number += 1
                    name = f"{prefix}{number}"
            existing_names.add(name)
            target = KdenliveTrackSpec(
                name=name,
                kind="audio" if kind == "audio" else "video",
                clips=[],
            )
            buckets.append((target, [(start, end)]))
        target.clips.append(clip)
        if not reused_asset:
            assets_out.append(
                _asset_from_entry(
                    entry,
                    asset_id=asset_id,
                    kind=entry_kind,
                    duration_frames=asset_frames,
                    profile=profile,
                )
            )
    return [track for track, _ in buckets]


def _asset_kind(entry: AssetEntry) -> Literal["video", "audio", "image"] | None:
    if entry.kind == "video":
        return "video"
    if entry.kind == "image":
        return "image"
    if entry.kind in {"audio", "music", "sfx"}:
        return "audio"
    return None


def _apply_dialogue_wav(
    tracks: list[KdenliveTrackSpec],
    assets: list[KdenliveAsset],
    *,
    wav_path: Path,
    profile: KdenliveProfile,
    used_asset_ids: set[str],
    existing_names: set[str],
    bin_asset_ids: dict[tuple[str, str], str],
) -> None:
    if not wav_path.is_file():
        raise FileNotFoundError("dialogue_wav_missing")
    total_frames = max(
        (
            clip.timeline_in_frame + clip.duration_frames
            for track in tracks
            for clip in track.clips
        ),
        default=0,
    )
    if total_frames <= 0:
        total_frames = max(
            1,
            int(round(profile.fps_num / profile.fps_den)),
        )
    sample_rate = 48000
    channels = 2
    asset_frames = total_frames
    try:
        probe = probe_media(wav_path)
    except CoreMediaError:
        probe = None
    if probe is not None and probe.has_audio:
        sample_rate = max(1, probe.sample_rate or 48000)
        channels = max(0, probe.channels or 2)
        probed_frames = int(
            round(probe.duration_sec * profile.fps_num / profile.fps_den)
        )
        asset_frames = max(asset_frames, probed_frames)
    bin_key = _bin_key("audio", str(wav_path))
    asset_id = bin_asset_ids.get(bin_key)
    if asset_id is None:
        asset_id = _unique_id("audio_dialogue_wav", used_asset_ids)
        bin_asset_ids[bin_key] = asset_id
        assets.append(
            KdenliveAsset(
                asset_id=asset_id,
                path=str(wav_path.resolve()),
                kind="audio",
                duration_frames=max(1, asset_frames),
                fps_num=profile.fps_num,
                fps_den=profile.fps_den,
                sample_rate=sample_rate,
                channels=channels,
                video_index=-1,
                audio_index=0,
            )
        )
    dialogue_clip = KdenliveClipItem(
        asset_id=asset_id,
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=max(1, total_frames),
        av_group_key="",
    )
    for index, track in enumerate(tracks):
        if track.kind == "audio":
            tracks[index] = track.model_copy(
                update={"clips": [dialogue_clip], "gain_db": 0.0}
            )
            return
    existing_names.add("A1")
    tracks.insert(
        0,
        KdenliveTrackSpec(
            name="A1",
            kind="audio",
            clips=[dialogue_clip],
        ),
    )


def _validated_keyframe(
    raw: dict[str, Any],
) -> KdenliveTransformKeyframe | None:
    try:
        return KdenliveTransformKeyframe.model_validate(raw)
    except ValidationError:
        return None


def _fx_segment_keyframes(
    fx_start_frame: int,
    keyframes: list[dict[str, Any]],
    seg_start: int,
    seg_end: int,
) -> list[KdenliveTransformKeyframe]:
    prevailing: dict[str, Any] | None = None
    inside: list[tuple[int, dict[str, Any]]] = []
    for raw in keyframes:
        try:
            offset = int(raw.get("frame_offset", 0))
        except (TypeError, ValueError):
            continue
        global_frame = fx_start_frame + offset
        if global_frame <= seg_start:
            prevailing = raw
        elif global_frame < seg_end:
            inside.append((global_frame, raw))
    remapped: list[KdenliveTransformKeyframe] = []
    if prevailing is not None:
        candidate = _validated_keyframe(
            {**prevailing, "frame_offset": 0}
        )
        if candidate is not None:
            remapped.append(candidate)
    for global_frame, raw in inside:
        candidate = _validated_keyframe(
            {**raw, "frame_offset": global_frame - seg_start}
        )
        if candidate is not None:
            remapped.append(candidate)
    return remapped


def _remap_original_keyframes(
    clip: KdenliveClipItem,
    seg_start: int,
    seg_end: int,
) -> list[KdenliveTransformKeyframe]:
    clip_start = clip.timeline_in_frame
    prevailing: KdenliveTransformKeyframe | None = None
    inside: list[tuple[int, KdenliveTransformKeyframe]] = []
    for keyframe in clip.transform_keyframes:
        global_frame = clip_start + int(keyframe.frame_offset)
        if global_frame <= seg_start:
            prevailing = keyframe
        elif global_frame < seg_end:
            inside.append((global_frame, keyframe))
    remapped: list[KdenliveTransformKeyframe] = []
    if prevailing is not None:
        remapped.append(
            prevailing.model_copy(update={"frame_offset": 0})
        )
    for global_frame, keyframe in inside:
        remapped.append(
            keyframe.model_copy(
                update={"frame_offset": global_frame - seg_start}
            )
        )
    return remapped


def _base_rect_at(
    base_keyframes: list[KdenliveTransformKeyframe],
    frame_offset: int,
) -> tuple[float, float, float, float]:
    """Interpolated base rect ``(x, y, width, height)`` at an offset."""
    prevailing: KdenliveTransformKeyframe | None = None
    following: KdenliveTransformKeyframe | None = None
    for keyframe in base_keyframes:
        if keyframe.frame_offset <= frame_offset:
            prevailing = keyframe
        else:
            following = keyframe
            break
    if prevailing is None:
        first = base_keyframes[0]
        return (
            float(first.x),
            float(first.y),
            float(first.width),
            float(first.height),
        )
    if following is None or following.frame_offset <= prevailing.frame_offset:
        return (
            float(prevailing.x),
            float(prevailing.y),
            float(prevailing.width),
            float(prevailing.height),
        )
    span = float(following.frame_offset - prevailing.frame_offset)
    fraction = (float(frame_offset) - float(prevailing.frame_offset)) / span
    fraction = min(1.0, max(0.0, fraction))
    return (
        float(prevailing.x)
        + (float(following.x) - float(prevailing.x)) * fraction,
        float(prevailing.y)
        + (float(following.y) - float(prevailing.y)) * fraction,
        float(prevailing.width)
        + (float(following.width) - float(prevailing.width)) * fraction,
        float(prevailing.height)
        + (float(following.height) - float(prevailing.height)) * fraction,
    )


def _compose_fx_keyframe(
    fx_keyframe: KdenliveTransformKeyframe,
    base_rect: tuple[float, float, float, float],
    profile: KdenliveProfile,
) -> KdenliveTransformKeyframe:
    """Compose a camera-fx rect over a clip's base cover transform.

    ``scale = fx.width / W`` expands the base rect around the
    canvas center, then the fx translation is added -- a 1.14x
    zoom over a 3413x1920 cover stays 3891x2189 centered on the
    presenter instead of collapsing to canvas size.
    """
    base_x, base_y, base_w, base_h = base_rect
    canvas_w = float(profile.width)
    canvas_h = float(profile.height)
    scale = float(fx_keyframe.width) / canvas_w
    new_w = max(1, int(round(base_w * scale)))
    new_h = max(1, int(round(base_h * scale)))
    new_x = int(
        round(
            canvas_w / 2.0
            + (base_x - canvas_w / 2.0) * scale
            + (
                float(fx_keyframe.x)
                - (canvas_w - float(fx_keyframe.width)) / 2.0
            )
        )
    )
    new_y = int(
        round(
            canvas_h / 2.0
            + (base_y - canvas_h / 2.0) * scale
            + (
                float(fx_keyframe.y)
                - (canvas_h - float(fx_keyframe.height)) / 2.0
            )
        )
    )
    return fx_keyframe.model_copy(
        update={"x": new_x, "y": new_y, "width": new_w, "height": new_h}
    )


def _apply_v1_camera_fx(
    v1_track: KdenliveTrackSpec,
    fx_items: Sequence[Any],
    profile: KdenliveProfile,
    *,
    clear_group_key: bool = True,
) -> KdenliveTrackSpec:
    """Split ``V1`` clips at camera-fx boundaries and attach keyframes.

    Items look like ``{"start_sec", "end_sec", "effect", "keyframes"}``
    with keyframe ``frame_offset`` relative to the fx window start.
    Overlapping items after the first are ignored. Total frames and
    ``source_in_frame`` continuity are preserved exactly.
    """
    accepted: list[tuple[int, int, list[dict[str, Any]]]] = []
    for raw in fx_items:
        if not isinstance(raw, dict):
            continue
        try:
            start_sec = float(raw["start_sec"])
            end_sec = float(raw["end_sec"])
        except (KeyError, TypeError, ValueError):
            continue
        fx_start = _frame_at(start_sec, profile)
        fx_end = _frame_at(end_sec, profile)
        if fx_end <= fx_start:
            continue
        if any(
            fx_start < acc_end and fx_end > acc_start
            for acc_start, acc_end, _kfs in accepted
        ):
            continue
        raw_keyframes = raw.get("keyframes")
        keyframes = (
            [item for item in raw_keyframes if isinstance(item, dict)]
            if isinstance(raw_keyframes, list)
            else []
        )
        accepted.append((fx_start, fx_end, keyframes))
    if not accepted:
        return v1_track
    accepted.sort(key=lambda item: item[0])

    fps_value = profile.fps_num / max(1, profile.fps_den)
    min_sliver_frames = max(12, int(round(0.20 * fps_value)))
    new_clips: list[KdenliveClipItem] = []
    ordered = sorted(
        v1_track.clips, key=lambda clip: clip.timeline_in_frame
    )
    for clip in ordered:
        clip_start = clip.timeline_in_frame
        clip_end = clip_start + clip.duration_frames
        # Snap fx edges that would leave < min_sliver orphan frames
        # on either side of this clip into the clip edges.
        clip_windows: list[tuple[int, int, int, list[dict[str, Any]]]] = []
        for fx_start, fx_end, kfs in accepted:
            if fx_end <= clip_start or fx_start >= clip_end:
                continue
            adj_start = fx_start
            adj_end = fx_end
            if fx_start - clip_start < min_sliver_frames:
                adj_start = clip_start
            if clip_end - fx_end < min_sliver_frames:
                adj_end = clip_end
            clip_windows.append((adj_start, adj_end, fx_start, kfs))
        boundaries = {clip_start, clip_end}
        for adj_start, adj_end, _orig, _kfs in clip_windows:
            for boundary in (adj_start, adj_end):
                if clip_start < boundary < clip_end:
                    boundaries.add(boundary)
        ordered_bounds = sorted(boundaries)
        for seg_start, seg_end in zip(
            ordered_bounds, ordered_bounds[1:], strict=False
        ):
            if seg_end <= seg_start:
                continue
            fx = next(
                (
                    item
                    for item in clip_windows
                    if item[0] <= seg_start and seg_end <= item[1]
                ),
                None,
            )
            update: dict[str, Any] = {
                "timeline_in_frame": seg_start,
                "source_in_frame": (
                    clip.source_in_frame + (seg_start - clip_start)
                ),
                "duration_frames": seg_end - seg_start,
            }
            if clear_group_key:
                update["av_group_key"] = ""
            if fx is not None and fx[3]:
                fx_keyframes = _fx_segment_keyframes(
                    fx[2], fx[3], seg_start, seg_end
                )
                if fx_keyframes and clip.transform_keyframes:
                    base_keyframes = _remap_original_keyframes(
                        clip, seg_start, seg_end
                    )
                    if base_keyframes:
                        fx_keyframes = [
                            _compose_fx_keyframe(
                                fx_keyframe,
                                _base_rect_at(
                                    base_keyframes,
                                    fx_keyframe.frame_offset,
                                ),
                                profile,
                            )
                            for fx_keyframe in fx_keyframes
                        ]
                update["transform_keyframes"] = fx_keyframes
            elif clip.transform_keyframes:
                update["transform_keyframes"] = (
                    _remap_original_keyframes(clip, seg_start, seg_end)
                )
            new_clips.append(clip.model_copy(update=update))
    return v1_track.model_copy(update={"clips": new_clips})


def _video_z_band(z_hint: int) -> str:
    """Logical video band for a ``z_hint`` (see envelope contract)."""
    if z_hint <= 0:
        return "source"
    if z_hint <= 14:
        return "V2"
    if z_hint <= 25:
        return "V3"
    return "V4"


def _broll_guide_comment(provider: str, query: str) -> str:
    """B-roll guide text <= 60 chars, word-boundary, quotes closed."""
    if not query:
        return f"B-roll [{provider}]"
    prefix = f'B-roll [{provider}] "'
    budget = max(1, 60 - len(prefix) - 1)
    text = query.strip()
    if len(text) > budget:
        cut = text[:budget]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        text = cut.rstrip()
    return f'{prefix}{text}"'


def _envelope_guides(
    video_entries: Sequence[tuple[str, AssetEntry]],
    camera_fx_items: Sequence[Any],
    profile: KdenliveProfile,
    *,
    max_guides: int = 80,
) -> list[KdenliveGuide]:
    """Native guides from manifests, capped prioritizing motion."""
    typed: list[tuple[int, int, str]] = []
    typed.append((0, 0, "00:00 Início"))
    for stage, entry in video_entries:
        if not entry.approved:
            continue
        pos = _frame_at(float(entry.start_sec), profile)
        if stage == "broll":
            meta = entry.meta or {}
            provider = str(
                meta.get("provider") or entry.provider or "local"
            )
            query = str(
                meta.get("query")
                or meta.get("search_query")
                or meta.get("anchor_word")
                or ""
            ).strip()
            comment = _broll_guide_comment(provider, query)
            typed.append((pos, 1, comment))
        elif stage == "motion":
            typed.append((pos, 2, f"Motion {entry.asset_id}"))
    for raw in camera_fx_items:
        if not isinstance(raw, dict):
            continue
        try:
            start_sec = float(raw.get("start_sec") or 0.0)
        except (TypeError, ValueError):
            continue
        effect = str(raw.get("effect") or "fx")
        typed.append(
            (_frame_at(start_sec, profile), 3, f"camera_fx {effect}")
        )
    priority = {0: 0, 2: 1, 3: 2, 1: 3}
    ordered = sorted(typed, key=lambda item: (priority[item[1]], item[0]))
    kept = ordered[:max_guides]
    guides = [
        KdenliveGuide(pos=pos, comment=comment, type=guide_type)
        for pos, guide_type, comment in kept
    ]
    return sorted(guides, key=lambda guide: guide.pos)

def _subtract_v2_windows(
    camera_fx_items: list[dict[str, Any]],
    v2_windows_sec: Sequence[tuple[float, float]],
    profile: KdenliveProfile,
) -> list[dict[str, Any]]:
    """Split camera-fx items around V2 (B-roll) windows (frame-exact).

    Keyframe offsets are rebased per surviving sub-window so no
    `camera_fx` ever lands under B-roll regardless of stage order.
    """
    fps = profile.fps_num / max(1, profile.fps_den)
    windows = [
        (_frame_at(start, profile), _frame_at(end, profile))
        for start, end in v2_windows_sec
    ]
    result: list[dict[str, Any]] = []
    for item in camera_fx_items:
        try:
            start_frame = _frame_at(float(item["start_sec"]), profile)
            end_frame = _frame_at(float(item["end_sec"]), profile)
        except (KeyError, TypeError, ValueError):
            continue
        if end_frame <= start_frame:
            continue
        segments = [(start_frame, end_frame)]
        for win_start, win_end in windows:
            remaining: list[tuple[int, int]] = []
            for seg_start, seg_end in segments:
                if win_end <= seg_start or win_start >= seg_end:
                    remaining.append((seg_start, seg_end))
                    continue
                if win_start > seg_start:
                    remaining.append((seg_start, win_start))
                if win_end < seg_end:
                    remaining.append((win_end, seg_end))
            segments = remaining
            if not segments:
                break
        raw_keyframes = item.get("keyframes")
        keyframes = (
            [kf for kf in raw_keyframes if isinstance(kf, dict)]
            if isinstance(raw_keyframes, list)
            else []
        )
        for seg_start, seg_end in segments:
            if seg_end <= seg_start:
                continue
            rebased: list[dict[str, Any]] = []
            prevailing: dict[str, Any] | None = None
            for raw in keyframes:
                try:
                    offset = int(raw.get("frame_offset", 0))
                except (TypeError, ValueError):
                    continue
                global_frame = start_frame + offset
                if global_frame <= seg_start:
                    prevailing = {
                        **raw,
                        "frame_offset": 0,
                    }
                elif global_frame < seg_end:
                    rebased.append(
                        {
                            **raw,
                            "frame_offset": global_frame - seg_start,
                        }
                    )
            if prevailing is not None:
                rebased.insert(0, prevailing)
            result.append(
                {
                    **item,
                    "start_sec": seg_start / fps,
                    "end_sec": seg_end / fps,
                    "keyframes": rebased,
                }
            )
    return result


def _close_hide_v1_gaps(
    video_entries: list[tuple[str, AssetEntry]],
    *,
    hide_v1: bool,
    profile: KdenliveProfile,
) -> list[tuple[str, AssetEntry]]:
    """Close ``<= 0.25 s`` gaps between consecutive V2 B-rolls.

    With ``hide_v1`` there is no presenter underneath, so any
    gap renders as a black flash; extending the previous clip
    (bounded by its available source) and shifting the next
    clip earlier keeps V2 frame-contiguous (zero ``<blank>``).
    """
    if not hide_v1:
        return video_entries
    fps = profile.fps_num / max(1, profile.fps_den)
    result = list(video_entries)
    v2_ordered = sorted(
        (
            (index, entry)
            for index, (_stage, entry) in enumerate(result)
            if _video_z_band(entry.z_hint) == "V2"
        ),
        key=lambda item: (item[1].start_sec, item[0]),
    )
    for (prev_index, _prev), (curr_index, _curr) in zip(
        v2_ordered, v2_ordered[1:], strict=False
    ):
        prev_stage, prev = result[prev_index]
        curr_stage, curr = result[curr_index]
        gap = curr.start_sec - prev.end_sec
        if gap <= 0 or gap > 0.25:
            continue
        prev_meta = dict(prev.meta or {})
        asset_duration = _meta_int(prev_meta, "asset_duration_frames", 0)
        source_in = _meta_int(prev_meta, "source_in_frame", 0)
        if asset_duration > 0:
            available_end = prev.start_sec + max(
                0, asset_duration - source_in
            ) / fps
            new_end = min(curr.start_sec, available_end)
        else:
            new_end = curr.start_sec
        if new_end > prev.end_sec:
            prev = prev.model_copy(
                update={
                    "end_sec": round(float(new_end), 6),
                    "duration_sec": round(
                        float(new_end) - float(prev.start_sec), 6
                    ),
                }
            )
            result[prev_index] = (prev_stage, prev)
        remaining = curr.start_sec - new_end
        if remaining > 0:
            curr_meta = dict(curr.meta or {})
            curr_source_in = _meta_int(
                curr_meta, "source_in_frame", 0
            )
            shift_frames = int(round(remaining * fps))
            if curr_source_in >= shift_frames:
                curr_meta["source_in_frame"] = (
                    curr_source_in - shift_frames
                )
                curr = curr.model_copy(
                    update={
                        "start_sec": round(float(new_end), 6),
                        "duration_sec": round(
                            float(curr.end_sec) - float(new_end), 6
                        ),
                        "meta": curr_meta,
                    }
                )
                result[curr_index] = (curr_stage, curr)
    return result


def _strip_glued_v2_fades(
    video_entries: list[tuple[str, AssetEntry]],
    *,
    hide_v1: bool = False,
) -> list[tuple[str, AssetEntry]]:
    """Drop black fades at glued B-roll seams on ``V2``.

    Consecutive V2 entries whose gap is ``<= 0.10 s`` (or entries
    with ``meta["transition"] == "cut"``) must not fade to/from
    black at the seam — otherwise back-to-back B-rolls flash
    black. Outer fades (first entry in, last entry out) and fades
    across real V1-visible gaps are preserved.
    """
    strip_in: set[int] = set()
    strip_out: set[int] = set()
    v2_ordered = sorted(
        (
            (index, entry)
            for index, (_stage, entry) in enumerate(video_entries)
            if _video_z_band(entry.z_hint) == "V2"
        ),
        key=lambda item: (item[1].start_sec, item[0]),
    )
    for (prev_index, prev), (curr_index, curr) in zip(
        v2_ordered, v2_ordered[1:], strict=False
    ):
        seam_limit = 0.25 if hide_v1 else 0.10
        if abs(curr.start_sec - prev.end_sec) <= seam_limit:
            strip_out.add(prev_index)
            strip_in.add(curr_index)
    result: list[tuple[str, AssetEntry]] = []
    for index, (stage, entry) in enumerate(video_entries):
        is_cut = str((entry.meta or {}).get("transition") or "") == "cut"
        if not (
            is_cut
            or index in strip_in
            or index in strip_out
        ):
            result.append((stage, entry))
            continue
        meta = dict(entry.meta or {})
        if is_cut or index in strip_in:
            meta["video_fade_in_frames"] = 0
            meta["fade_in_frames"] = 0
        if is_cut or index in strip_out:
            meta["video_fade_out_frames"] = 0
            meta["fade_out_frames"] = 0
        result.append(
            (stage, entry.model_copy(update={"meta": meta}))
        )
    return result


def compile_envelope_kdenlive(
    job_state_path: Path,
    output_kdenlive_path: Path,
    *,
    sequence_name: str = "Sequence 1",
    use_relative_inside_root: bool = False,
) -> Path:
    """Compile a cumulative Kdenlive project from a JobState envelope."""
    job_path = Path(job_state_path)
    job = read_json_model(job_path, JobState)
    base = _load_base_timeline(job, job_path)
    assets = [asset.model_copy(deep=True) for asset in base.assets]
    tracks = [track.model_copy(deep=True) for track in base.tracks]
    if job.hide_v1:
        tracks = [
            track.model_copy(update={"clips": []})
            if track.name == "V1" and track.kind == "video"
            else track
            for track in tracks
        ]
    used_asset_ids = {asset.asset_id for asset in assets}
    existing_names = {track.name for track in tracks}
    bin_asset_ids: dict[tuple[str, str], str] = {
        _bin_key(asset.kind, asset.path): asset.asset_id
        for asset in assets
    }
    subtitle_ass_path = ""
    video_entries: list[tuple[str, AssetEntry]] = []
    music_entries: list[tuple[str, AssetEntry]] = []
    sfx_entries: list[tuple[str, AssetEntry]] = []
    dialogue_gain_db: float | None = None
    dialogue_wav_raw: str = ""
    camera_fx_items: list[dict[str, Any]] = []

    for stage, raw_manifest in job.manifests.items():
        manifest_path = _resolve_from_job(job_path, raw_manifest)
        if not manifest_path.is_file():
            raise FileNotFoundError("manifest_missing")
        manifest = read_json_model(manifest_path, StageManifest)
        raw_camera_fx = manifest.meta.get("v1_camera_fx")
        if isinstance(raw_camera_fx, list):
            camera_fx_items.extend(
                item for item in raw_camera_fx if isinstance(item, dict)
            )
        stage = manifest.stage
        approved = [
            asset for asset in manifest.assets if asset.approved
        ]
        if stage == "captions":
            subtitle = next(
                (
                    asset
                    for asset in approved
                    if asset.kind == "subtitle"
                    and asset.path.lower().endswith(".ass")
                ),
                None,
            )
            if subtitle is not None:
                subtitle_ass_path = str(
                    Path(subtitle.path).expanduser().resolve()
                )
        elif stage in {"broll", "motion"}:
            for entry in approved:
                if _asset_kind(entry) in {"video", "image"}:
                    video_entries.append((stage, entry))
        elif stage == "audio":
            raw_dialogue_wav = manifest.meta.get("dialogue_wav_path")
            if isinstance(raw_dialogue_wav, str) and raw_dialogue_wav:
                dialogue_wav_raw = raw_dialogue_wav
            raw_gain = manifest.meta.get("dialogue_gain_db")
            if not isinstance(raw_gain, bool):
                try:
                    gain_value = float(raw_gain)  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    gain_value = 0.0
                if math.isfinite(gain_value) and abs(gain_value) >= 0.05:
                    dialogue_gain_db = max(
                        -12.0,
                        min(18.0, gain_value),
                    )
            for entry in approved:
                if entry.kind == "music":
                    music_entries.append((stage, entry))
                elif entry.kind in {"sfx", "audio"}:
                    sfx_entries.append((stage, entry))

    if dialogue_gain_db is not None:
        for index, track in enumerate(tracks):
            if track.kind == "audio":
                tracks[index] = track.model_copy(
                    update={"gain_db": dialogue_gain_db}
                )
                break

    if dialogue_wav_raw:
        _apply_dialogue_wav(
            tracks,
            assets,
            wav_path=_resolve_from_job(job_path, dialogue_wav_raw),
            profile=base.profile,
            used_asset_ids=used_asset_ids,
            existing_names=existing_names,
            bin_asset_ids=bin_asset_ids,
        )

    assets_out: list[KdenliveAsset] = []
    music_tracks = _allocate_tracks(
        music_entries,
        kind="audio",
        prefix="A",
        profile=base.profile,
        used_asset_ids=used_asset_ids,
        existing_names=existing_names,
        assets_out=assets_out,
        bin_asset_ids=bin_asset_ids,
    )
    tracks.extend(music_tracks)
    assets.extend(assets_out)
    assets_out = []
    if sfx_entries and not music_entries and "A2" not in existing_names:
        existing_names.add("A2")
    sfx_tracks = _allocate_tracks(
        sfx_entries,
        kind="audio",
        prefix="A",
        profile=base.profile,
        used_asset_ids=used_asset_ids,
        existing_names=existing_names,
        assets_out=assets_out,
        bin_asset_ids=bin_asset_ids,
    )
    tracks.extend(sfx_tracks)
    assets.extend(assets_out)
    assets_out = []
    video_entries = sorted(
        video_entries,
        key=lambda item: (item[1].z_hint, item[1].start_sec, item[0]),
    )
    # Anticollision V2 x V3: B-roll clips overlapping motion
    # windows (unless allow_broll_overlap) are trimmed to the
    # longest free segment of >= 2.0 s, or suppressed entirely.
    _v3_windows = sorted(
        (float(entry.start_sec), float(entry.end_sec))
        for _stage, entry in video_entries
        if _video_z_band(entry.z_hint) == "V3"
        and not (entry.meta or {}).get("allow_broll_overlap")
    )
    if _v3_windows:
        _filtered: list[tuple[str, AssetEntry]] = []
        for _stage_name, _entry in video_entries:
            if _video_z_band(_entry.z_hint) != "V2":
                _filtered.append((_stage_name, _entry))
                continue
            _segments = subtract_windows(
                [(float(_entry.start_sec), float(_entry.end_sec))],
                _v3_windows,
            )
            if not any(
                _entry.start_sec < _we and _entry.end_sec > _ws
                for _ws, _we in _v3_windows
            ):
                _filtered.append((_stage_name, _entry))
                continue
            _segments = [
                seg for seg in _segments if seg[1] - seg[0] >= 2.0
            ]
            if not _segments:
                continue
            _seg_start, _seg_end = max(
                _segments, key=lambda seg: seg[1] - seg[0]
            )
            if (
                _seg_start == float(_entry.start_sec)
                and _seg_end == float(_entry.end_sec)
            ):
                _filtered.append((_stage_name, _entry))
                continue
            _meta = dict(_entry.meta or {})
            _meta["source_in_frame"] = int(
                _meta.get("source_in_frame") or 0
            ) + _frame_at(
                _seg_start - float(_entry.start_sec), base.profile
            )
            _filtered.append(
                (
                    _stage_name,
                    _entry.model_copy(
                        update={
                            "start_sec": _seg_start,
                            "end_sec": _seg_end,
                            "duration_sec": _seg_end - _seg_start,
                            "meta": _meta,
                        }
                    ),
                )
            )
        video_entries = _filtered
    video_entries = _close_hide_v1_gaps(
        video_entries, hide_v1=job.hide_v1, profile=base.profile
    )
    video_entries = _strip_glued_v2_fades(
        video_entries, hide_v1=job.hide_v1
    )
    # Logical bands: z 1..14 (B-roll) -> V2, 15..25 (graphics /
    # perspective / web_scroll / sign) -> V3, 26+ (presenter matte)
    # -> V4. Bands never share a bucket track; V4 is only allocated
    # when a >=26 entry exists. Overflow inside a band skips the
    # reserved names of the other bands.
    band_groups: dict[str, list[tuple[str, AssetEntry]]] = {
        "V2": [],
        "V3": [],
        "V4": [],
        "source": [],
    }
    for item in video_entries:
        band_groups[_video_z_band(item[1].z_hint)].append(item)
    reserved_video_names = {"V2", "V3", "V4"}
    for band in ("V2", "V3", "V4", "source"):
        band_entries = band_groups[band]
        if not band_entries:
            continue
        band_reserved = reserved_video_names - {band}
        band_tracks = _allocate_tracks(
            band_entries,
            kind="video",
            prefix="V",
            profile=base.profile,
            used_asset_ids=used_asset_ids,
            existing_names=existing_names,
            assets_out=assets_out,
            bin_asset_ids=bin_asset_ids,
            preferred_first_name=band if band != "source" else None,
            reserved_names=band_reserved,
        )
        tracks.extend(band_tracks)
    assets.extend(assets_out)

    if camera_fx_items:
        v2_windows = [
            (float(entry.start_sec), float(entry.end_sec))
            for _stage_name, entry in video_entries
            if _video_z_band(entry.z_hint) == "V2"
        ]
        if v2_windows:
            camera_fx_items = _subtract_v2_windows(
                camera_fx_items, v2_windows, base.profile
            )
    if camera_fx_items:
        v1_index = next(
            (
                index
                for index, track in enumerate(tracks)
                if track.name == "V1" and track.kind == "video"
            ),
            next(
                (
                    index
                    for index, track in enumerate(tracks)
                    if track.kind == "video"
                ),
                None,
            ),
        )
        if v1_index is not None:
            tracks[v1_index] = _apply_v1_camera_fx(
                tracks[v1_index],
                camera_fx_items,
                base.profile,
                clear_group_key=not dialogue_wav_raw,
            )

    spec = KdenliveProjectSpec(
        profile=base.profile,
        assets=assets,
        tracks=tracks,
        subtitle_ass_path=subtitle_ass_path,
        sequence_name=sequence_name,
        guides=_envelope_guides(
            video_entries, camera_fx_items, base.profile
        ),
    )
    return compile_kdenlive_project(
        spec,
        Path(output_kdenlive_path),
        use_relative_inside_root=use_relative_inside_root,
    )
````

## File: vf-core/src/vf_core/ffmpeg.py
````python
"""Safe FFmpeg/ffprobe primitives and media probing."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

FFMPEG_INSTALL_HINT = (
    "ffmpeg not found. Install it and make sure it is on PATH "
    "(Windows: winget install Gyan.FFmpeg; Linux: apt install ffmpeg)."
)


class CoreMediaError(RuntimeError):
    """Raised when a media tool or media file cannot be used."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "media_error",
        command: str = "",
        stderr_tail: str = "",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.command = command
        self.stderr_tail = stderr_tail


class MediaProbe(BaseModel):
    """Metadata extracted from a media file by ffprobe."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    duration_sec: float = Field(ge=0.0)
    width: int = Field(default=0, ge=0)
    height: int = Field(default=0, ge=0)
    fps_num: int = Field(default=0, ge=0)
    fps_den: int = Field(default=1, gt=0)
    total_frames: int = Field(default=0, ge=0)
    has_video: bool = False
    has_audio: bool = False
    sample_rate: int = Field(default=0, ge=0)
    channels: int = Field(default=0, ge=0)
    bit_rate: int = Field(default=0, ge=0)
    audio_bit_rate: int = Field(default=0, ge=0)
    rotation: int = 0
    display_width: int = Field(default=0, ge=0)
    display_height: int = Field(default=0, ge=0)
    video_stream_index: int = -1
    audio_stream_index: int = -1
    video_codec: str = ""
    audio_codec: str = ""
    pix_fmt: str = ""
    file_size: int = Field(default=0, ge=0)


def find_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        raise CoreMediaError(
            FFMPEG_INSTALL_HINT,
            code="ffmpeg_not_found",
        )
    return path


def find_ffprobe() -> str:
    path = shutil.which("ffprobe")
    if path is None:
        raise CoreMediaError(
            FFMPEG_INSTALL_HINT.replace("ffmpeg", "ffprobe"),
            code="ffprobe_not_found",
        )
    return path


def _command_preview(argv: list[str], limit: int = 500) -> str:
    text = " ".join(argv)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _stderr_tail(text: str, lines: int = 15) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _with_stdin_guards(argv: list[str]) -> list[str]:
    if not argv:
        raise CoreMediaError("empty command", code="validation_error")
    command = list(argv)
    executable = Path(command[0]).name.lower()
    guards = ["-nostdin", "-hide_banner", "-nostats"]
    if "ffprobe" in executable:
        guards = ["-hide_banner"]
    missing = [guard for guard in guards if guard not in command]
    return [command[0], *missing, *command[1:]]


def kill_process_tree(process: subprocess.Popen[Any] | None) -> None:
    """Kill a process tree; safe for ``None`` or finished processes."""
    if process is None:
        return
    try:
        if process.poll() is not None:
            return
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=getattr(
                    subprocess, "CREATE_NO_WINDOW", 0
                ),
            )
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
    else:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        process.kill()
    except (ProcessLookupError, OSError):
        pass
    try:
        process.wait(timeout=5)
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass


_kill_process_tree = kill_process_tree


def _communicate_after_kill(
    process: subprocess.Popen[str],
) -> tuple[str, str]:
    try:
        return process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
            return process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            return ("", "")


def run_ffmpeg_safe(
    argv: list[str],
    *,
    timeout: float = 120.0,
    cancel_event: threading.Event | None = None,
    stage: str = "ffmpeg",
) -> subprocess.CompletedProcess[str]:
    if timeout <= 0:
        raise CoreMediaError(
            "timeout must be positive",
            code="validation_error",
        )
    command = _with_stdin_guards(argv)
    preview = _command_preview(command)
    popen_kwargs: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        popen_kwargs["start_new_session"] = True

    try:
        process = subprocess.Popen(
            command,
            **popen_kwargs,  # type: ignore[arg-type]
        )
    except FileNotFoundError as exc:
        raise CoreMediaError(
            f"executable not found: {command[0]}",
            code="executable_not_found",
            command=preview,
        ) from exc
    except OSError as exc:
        raise CoreMediaError(
            f"could not start {command[0]}: {exc}",
            code="ffmpeg_start_failed",
            command=preview,
        ) from exc

    deadline = time.monotonic() + timeout
    stdout = ""
    stderr = ""
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                _kill_process_tree(process)
                _, stderr = _communicate_after_kill(process)
                raise CoreMediaError(
                    f"{stage} cancelled",
                    code="render_cancelled",
                    command=preview,
                    stderr_tail=_stderr_tail(stderr),
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill_process_tree(process)
                _, stderr = _communicate_after_kill(process)
                raise CoreMediaError(
                    f"{stage} timed out after {timeout:.1f}s",
                    code="ffmpeg_timeout",
                    command=preview,
                    stderr_tail=_stderr_tail(stderr),
                )
            try:
                stdout, stderr = process.communicate(
                    timeout=min(0.25, remaining)
                )
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if process.poll() is None:
            _kill_process_tree(process)
            _communicate_after_kill(process)

    completed = subprocess.CompletedProcess(
        command,
        process.returncode,
        stdout,
        stderr,
    )
    if completed.returncode != 0:
        tail = _stderr_tail(completed.stderr or "")
        raise CoreMediaError(
            f"{stage} failed (exit {completed.returncode}): {preview}"
            + (f"\n{tail}" if tail else ""),
            code="ffmpeg_failed",
            command=preview,
            stderr_tail=tail,
        )
    return completed


@lru_cache(maxsize=1)
def _supports_filter_complex_file() -> bool:
    ffmpeg = find_ffmpeg()
    try:
        completed = run_ffmpeg_safe(
            [ffmpeg, "-h"],
            timeout=15.0,
            stage="ffmpeg_help",
        )
    except CoreMediaError:
        return False
    return "-/filter_complex" in (completed.stdout or "")


def build_filter_complex_args(
    graph: str,
    work_dir: Path,
    name: str = "filter.txt",
) -> list[str]:
    if len(graph) <= 5000:
        return ["-filter_complex", graph]
    directory = Path(work_dir)
    directory.mkdir(parents=True, exist_ok=True)
    script_path = directory / name
    temporary = script_path.with_name(
        f".{script_path.name}.{uuid4().hex}.tmp"
    )
    try:
        temporary.write_text(graph, encoding="utf-8")
        os.replace(temporary, script_path)
    finally:
        temporary.unlink(missing_ok=True)
    if _supports_filter_complex_file():
        return ["-/filter_complex", str(script_path)]
    return ["-filter_complex_script", str(script_path)]


def atomic_replace_with_lock_fallback(
    tmp_path: Path,
    target_path: Path,
    *,
    auto_suffix_if_locked: bool = True,
) -> tuple[Path, str | None]:
    source = Path(tmp_path)
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    candidates = [target]
    if auto_suffix_if_locked:
        candidates.extend(
            target.with_name(f"{target.stem}_{index}{target.suffix}")
            for index in range(2, 100)
        )
    delays = (0.02, 0.05, 0.10, 0.20, 0.40)
    for candidate_index, candidate in enumerate(candidates):
        # The real target gets a Windows-lock retry before falling
        # back to suffixed names; suffixed candidates try once.
        max_attempts = len(delays) + 1 if candidate_index == 0 else 1
        for attempt in range(max_attempts):
            try:
                os.replace(source, candidate)
            except PermissionError:
                if attempt + 1 < max_attempts:
                    time.sleep(delays[attempt])
                    continue
                break
            if candidate == target:
                return candidate, None
            return candidate, "output_file_locked_used_suffix"
    raise CoreMediaError(
        "output file is locked; close it in the player before "
        "exporting again",
        code="output_file_locked",
    )


def _as_float(value: object, default: float = 0.0) -> float:
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return parsed if parsed == parsed else default


def _as_int(value: object, default: int = 0) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _parse_rate(value: object) -> tuple[int, int]:
    text = str(value or "").strip()
    if not text:
        return 0, 1
    if "/" in text:
        numerator_text, denominator_text = text.split("/", 1)
        numerator = _as_int(numerator_text)
        denominator = _as_int(denominator_text, 1)
        if numerator > 0 and denominator > 0:
            return numerator, denominator
        return 0, 1
    numerator = _as_int(text)
    return (numerator, 1) if numerator > 0 else (0, 1)


def probe_webm_has_alpha(path: str | Path) -> bool:
    """True only for VP9a-style WebM with a real transparent frame.

    Requires the ``alpha_mode=1`` stream tag (or an alpha pixel
    format) from ffprobe *and* one frame decoded with ``libvpx-vp9``
    (the native VP9 decoder drops alpha) whose alpha channel is not
    fully opaque. Missing/corrupt files return ``False``.
    """
    try:
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            return False
        ffprobe = find_ffprobe()
        completed = run_ffmpeg_safe(
            [
                ffprobe,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_entries",
                "stream=index,codec_type,width,height,pix_fmt:"
                "stream_tags=alpha_mode",
                str(source),
            ],
            timeout=60.0,
            stage="ffprobe_alpha",
        )
        payload = json.loads(completed.stdout)
        streams = payload.get("streams") if isinstance(payload, dict) else None
        if not isinstance(streams, list):
            return False
        video_stream = next(
            (
                stream
                for stream in streams
                if isinstance(stream, dict)
                and stream.get("codec_type") == "video"
            ),
            None,
        )
        if video_stream is None:
            return False
        width = _as_int(video_stream.get("width"))
        height = _as_int(video_stream.get("height"))
        if width <= 0 or height <= 0:
            return False
        tags = video_stream.get("tags")
        tag_ok = (
            isinstance(tags, dict) and str(tags.get("alpha_mode")) == "1"
        ) or str(video_stream.get("alpha_mode")) in {"1", "True"}
        pix_fmt = str(video_stream.get("pix_fmt") or "")
        if not tag_ok:
            tag_ok = pix_fmt.startswith(
                ("yuva", "argb", "rgba", "abgr", "bgra")
            )
        if not tag_ok:
            return False
        ffmpeg = find_ffmpeg()
        decode_kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "capture_output": True,
            "timeout": 15.0,
            "check": False,
        }
        if sys.platform == "win32":
            decode_kwargs["creationflags"] = getattr(
                subprocess, "CREATE_NO_WINDOW", 0
            )
        decoded = subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-c:v",
                "libvpx-vp9",
                "-i",
                str(source),
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgba",
                "-",
            ],
            **decode_kwargs,
        )
        if decoded.returncode != 0:
            return False
        expected = width * height * 4
        if len(decoded.stdout) < expected:
            return False
        alpha = np.frombuffer(
            decoded.stdout, dtype=np.uint8, count=expected
        )[3::4]
        return bool(alpha.size) and int(alpha.min()) < 255
    except (
        CoreMediaError,
        OSError,
        ValueError,
        subprocess.TimeoutExpired,
    ):
        return False


def probe_media(path: str | Path) -> MediaProbe:
    source = Path(path).resolve()
    if not source.is_file():
        raise CoreMediaError(
            f"media file not found: {source}",
            code="media_not_found",
        )
    ffprobe = find_ffprobe()
    completed = run_ffmpeg_safe(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(source),
        ],
        timeout=60.0,
        stage="ffprobe",
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise CoreMediaError(
            "invalid ffprobe JSON",
            code="invalid_media",
            stderr_tail=_stderr_tail(completed.stderr),
        ) from exc
    streams = payload.get("streams", [])
    format_info = payload.get("format", {})
    if not isinstance(streams, list):
        streams = []
    if not isinstance(format_info, dict):
        format_info = {}
    video = next(
        (
            stream
            for stream in streams
            if stream.get("codec_type") == "video"
            and not stream.get("disposition", {}).get("attached_pic", 0)
        ),
        None,
    )
    audio = next(
        (stream for stream in streams if stream.get("codec_type") == "audio"),
        None,
    )
    if video is None and audio is None:
        raise CoreMediaError(
            f"no media streams found in {source}",
            code="no_media_stream",
        )
    duration = _as_float(format_info.get("duration"))
    if duration <= 0 and video is not None:
        duration = _as_float(video.get("duration"))
    if duration <= 0 and audio is not None:
        duration = _as_float(audio.get("duration"))
    if duration <= 0:
        raise CoreMediaError(
            f"could not determine duration of {source}",
            code="invalid_media",
        )

    width = 0
    height = 0
    fps_num = 0
    fps_den = 1
    total_frames = 0
    video_stream_index = -1
    video_codec = ""
    pix_fmt = ""
    if video is not None:
        width = _as_int(video.get("width"))
        height = _as_int(video.get("height"))
        if width <= 0 or height <= 0:
            raise CoreMediaError(
                f"invalid video dimensions in {source}",
                code="invalid_media",
            )
        fps_num, fps_den = _parse_rate(video.get("r_frame_rate"))
        if fps_num <= 0:
            fps_num, fps_den = _parse_rate(video.get("avg_frame_rate"))
        if fps_num <= 0:
            raise CoreMediaError(
                f"could not determine frame rate of {source}",
                code="invalid_media",
            )
        total_frames = _as_int(video.get("nb_frames"))
        if total_frames <= 0:
            total_frames = int(round(duration * fps_num / fps_den))
        video_stream_index = _as_int(video.get("index"), -1)
        video_codec = str(video.get("codec_name") or "")
        pix_fmt = str(video.get("pix_fmt") or "")

    sample_rate = _as_int(audio.get("sample_rate"), 0) if audio else 48000
    if sample_rate <= 0:
        sample_rate = 48000
    channels = _as_int(audio.get("channels"), 0) if audio else 0
    audio_stream_index = _as_int(audio.get("index"), -1) if audio else -1
    audio_codec = str(audio.get("codec_name") or "") if audio else ""
    audio_bit_rate = _as_int(audio.get("bit_rate"), 0) if audio else 0

    file_size = _as_int(format_info.get("size"), 0)
    if file_size <= 0:
        file_size = source.stat().st_size
    bit_rate = _as_int(format_info.get("bit_rate"), 0)
    if bit_rate <= 0 and video is not None:
        bit_rate = _as_int(video.get("bit_rate"), 0)
    if bit_rate <= 0 and duration > 0:
        bit_rate = int(round(file_size * 8 / duration))

    rotation = 0
    if video is not None:
        _raw_rotation: Any = None
        _tags = video.get("tags")
        if isinstance(_tags, dict) and _tags.get("rotate") is not None:
            _raw_rotation = _tags.get("rotate")
        if _raw_rotation is None:
            for _side in video.get("side_data_list") or []:
                if isinstance(_side, dict) and _side.get("rotation") is not None:
                    _raw_rotation = _side.get("rotation")
                    break
        if _raw_rotation is not None:
            try:
                _degrees = int(round(float(_raw_rotation))) % 360
            except (TypeError, ValueError):
                _degrees = 0
            rotation = (int(round(_degrees / 90.0)) % 4) * 90
    if video is not None and rotation in (90, 270):
        display_width, display_height = height, width
    else:
        display_width, display_height = width, height

    return MediaProbe(
        path=str(source),
        duration_sec=duration,
        width=width,
        height=height,
        fps_num=fps_num,
        fps_den=fps_den,
        total_frames=total_frames,
        has_video=video is not None,
        has_audio=audio is not None,
        sample_rate=sample_rate,
        channels=channels,
        bit_rate=bit_rate,
        audio_bit_rate=audio_bit_rate,
        video_stream_index=video_stream_index,
        audio_stream_index=audio_stream_index,
        video_codec=video_codec,
        audio_codec=audio_codec,
        pix_fmt=pix_fmt,
        file_size=file_size,
        rotation=rotation,
        display_width=display_width,
        display_height=display_height,
    )


def wrap_audio_to_black_mkv(
    audio_path: str | Path,
    output_mkv: str | Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> Path:
    """Wrap pure audio into a black-video ``.mkv`` (never ``.mp4``).

    Deterministic canvas for audio-only inputs: silent black video
    at the requested geometry plus the source audio (re-encoded to
    AAC), stopped at the audio end via ``-shortest``. Written to a
    UUID temp file and atomically replaced; the temp is always
    cleaned up in ``finally``.
    """
    dest = Path(output_mkv).expanduser()
    if dest.suffix.casefold() != ".mkv":
        raise ValueError("output_must_be_mkv")
    source = Path(audio_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"media file not found: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.mkv"
    )
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c=black:s={int(width)}x{int(height)}:r={int(fps)}",
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(temporary),
            ],
            timeout=600.0,
            stage="wrap_audio_black_mkv",
        )
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)
    return dest.resolve()
````

## File: vf-core/src/vf_core/fonts.py
````python
"""Isolated OS font discovery and copying."""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from .ffmpeg import CoreMediaError

_DEFAULT_FONT_NAMES = (
    "arial.ttf",
    "segoeui.ttf",
    "DejaVuSans.ttf",
    "LiberationSans-Regular.ttf",
)


def _font_dirs() -> list[Path]:
    home = Path.home()
    if sys.platform == "win32":
        roots = [
            Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Microsoft/Windows/Fonts",
        ]
    elif sys.platform == "darwin":
        roots = [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            home / "Library/Fonts",
        ]
    else:
        roots = [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            home / ".fonts",
            home / ".local/share/fonts",
        ]
    return [root for root in roots if str(root)]


@lru_cache(maxsize=1)
def _discover_font_files() -> dict[str, Path]:
    """Map casefolded .ttf filenames to paths (scanned once)."""
    available: dict[str, Path] = {}
    for root in _font_dirs():
        if not root.is_dir():
            continue
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                entries = sorted(
                    os.scandir(current), key=lambda entry: entry.name
                )
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.name.casefold().endswith(".ttf"):
                    available.setdefault(
                        entry.name.casefold(), Path(entry.path)
                    )
    return available


def prepare_isolated_fonts_dir(
    work_dir: Path,
    font_names: Sequence[str] = _DEFAULT_FONT_NAMES,
) -> Path:
    target_dir = Path(work_dir) / "fonts"
    target_dir.mkdir(parents=True, exist_ok=True)
    available = _discover_font_files()
    copied = 0
    seen: set[str] = set()
    for name in font_names:
        if copied >= 3:
            break
        key = name.casefold()
        if key in seen:
            continue
        source = available.get(key)
        if source is None:
            continue
        seen.add(key)
        destination = target_dir / source.name
        if not destination.exists():
            shutil.copy2(source, destination)
        copied += 1
    if copied == 0:
        raise CoreMediaError(
            "no usable .ttf font found on this system",
            code="font_not_found",
        )
    return target_dir
````

## File: vf-core/src/vf_core/kdenlive.py
````python
"""Deterministic Kdenlive 26.08.2 (MLT 7.43.0) project compiler."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import KdenliveGuide

MLT_VERSION = "7.43.0"
KDENLIVE_VERSION = "26.08.2"
DOCUMENT_VERSION = "1.1"
KDENLIVE_SEQUENCE_TYPE = "17"
HASH_EDGE_BYTES = 1_000_000
HASH_FULL_LIMIT = 2_000_000

_PROFILE_IDS = {
    (1920, 1080, 24, 1): "atsc_1080p_24",
    (1920, 1080, 25, 1): "atsc_1080p_25",
    (1920, 1080, 30, 1): "atsc_1080p_30",
    (1920, 1080, 50, 1): "atsc_1080p_50",
    (1920, 1080, 60, 1): "atsc_1080p_60",
    (1920, 1080, 24000, 1001): "atsc_1080p_2398",
    (1920, 1080, 30000, 1001): "atsc_1080p_2997",
    (1920, 1080, 60000, 1001): "atsc_1080p_5994",
    (1280, 720, 24, 1): "atsc_720p_24",
    (1280, 720, 25, 1): "atsc_720p_25",
    (1280, 720, 30, 1): "atsc_720p_30",
    (1280, 720, 50, 1): "atsc_720p_50",
    (1280, 720, 60, 1): "atsc_720p_60",
    (1280, 720, 24000, 1001): "atsc_720p_2398",
    (1280, 720, 30000, 1001): "atsc_720p_2997",
    (1280, 720, 60000, 1001): "atsc_720p_5994",
    (1080, 1920, 30, 1): "vertical_hd_30",
    (1080, 1920, 60, 1): "vertical_hd_60",
    (3840, 2160, 24, 1): "uhd_2160p_24",
    (3840, 2160, 25, 1): "uhd_2160p_25",
    (3840, 2160, 30, 1): "uhd_2160p_30",
    (3840, 2160, 50, 1): "uhd_2160p_50",
    (3840, 2160, 60, 1): "uhd_2160p_60",
}


class KdenliveProfile(BaseModel):
    """Project profile with automatically reduced display aspect."""

    model_config = ConfigDict(extra="forbid")

    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    description: str = ""
    profile_id: str = ""
    colorspace: int = Field(default=709, ge=0)

    @property
    def display_aspect_num(self) -> int:
        divisor = math.gcd(self.width, self.height)
        return self.width // divisor

    @property
    def display_aspect_den(self) -> int:
        divisor = math.gcd(self.width, self.height)
        return self.height // divisor

    @property
    def resolved_profile_id(self) -> str:
        if self.profile_id:
            return self.profile_id
        known = _PROFILE_IDS.get(
            (self.width, self.height, self.fps_num, self.fps_den)
        )
        if known:
            return known
        return f"{self.width}x{self.height}_{self.fps_num}_{self.fps_den}"

    @property
    def resolved_description(self) -> str:
        if self.description:
            return self.description
        return f"{self.width}x{self.height} {self.fps_num}/{self.fps_den} fps"


class KdenliveAsset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    kind: Literal["video", "audio", "image"]
    duration_frames: int = Field(gt=0)
    width: int = Field(default=0, ge=0)
    height: int = Field(default=0, ge=0)
    fps_num: int = Field(default=0, ge=0)
    fps_den: int = Field(default=1, gt=0)
    sample_rate: int = Field(default=48000, gt=0)
    channels: int = Field(default=2, ge=0)
    video_index: int = 0
    audio_index: int = 1
    bit_rate: int = Field(default=0, ge=0)
    file_size: int = Field(default=0, ge=0)


class KdenliveTransformKeyframe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frame_offset: int = Field(ge=0)
    x: int
    y: int
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    rotation: float = 0.0


class KdenliveVolumeKeyframe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frame_offset: int = Field(ge=0)
    db: float


class KdenliveCropSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    left: int = Field(default=0, ge=0)
    right: int = Field(default=0, ge=0)
    top: int = Field(default=0, ge=0)
    bottom: int = Field(default=0, ge=0)


class KdenliveCornersSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tl_x: float = Field(ge=0.0, le=1.0)
    tl_y: float = Field(ge=0.0, le=1.0)
    tr_x: float = Field(ge=0.0, le=1.0)
    tr_y: float = Field(ge=0.0, le=1.0)
    br_x: float = Field(ge=0.0, le=1.0)
    br_y: float = Field(ge=0.0, le=1.0)
    bl_x: float = Field(ge=0.0, le=1.0)
    bl_y: float = Field(ge=0.0, le=1.0)
    feather: float = Field(default=0.0, ge=0.0, le=1.0)


class KdenliveClipItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(min_length=1)
    timeline_in_frame: int = Field(ge=0)
    source_in_frame: int = Field(ge=0)
    duration_frames: int = Field(gt=0)
    av_group_key: str = ""
    fade_in_frames: int = Field(default=0, ge=0)
    fade_out_frames: int = Field(default=0, ge=0)
    video_fade_in_frames: int = Field(default=0, ge=0)
    video_fade_out_frames: int = Field(default=0, ge=0)
    transform_keyframes: list[KdenliveTransformKeyframe] = Field(
        default_factory=list
    )
    volume_keyframes: list[KdenliveVolumeKeyframe] = Field(
        default_factory=list
    )
    gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)
    crop: KdenliveCropSpec | None = None
    corners: KdenliveCornersSpec | None = None


class KdenliveTrackSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    kind: Literal["audio", "video"]
    clips: list[KdenliveClipItem] = Field(default_factory=list)
    mute: bool = False
    hide: bool = False
    gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)


class KdenliveProjectSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: KdenliveProfile
    assets: list[KdenliveAsset]
    tracks: list[KdenliveTrackSpec]
    subtitle_ass_path: str = ""
    sequence_name: str = "Sequence 1"
    guides: list[KdenliveGuide] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_project(self) -> KdenliveProjectSpec:
        if not any(track.kind == "audio" for track in self.tracks):
            raise ValueError("kdenlive_project_requires_audio_track")
        if not any(track.kind == "video" for track in self.tracks):
            raise ValueError("kdenlive_project_requires_video_track")
        asset_ids = [asset.asset_id for asset in self.assets]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("kdenlive_duplicate_asset_id")
        known = set(asset_ids)
        for track in self.tracks:
            for clip in track.clips:
                if clip.asset_id not in known:
                    raise ValueError(
                        f"kdenlive_unknown_asset_id: {clip.asset_id}"
                    )
        return self


def frames_to_mlt_timecode(
    frame: int,
    fps_num: int,
    fps_den: int,
) -> str:
    """Convert an integral frame boundary to an MLT HH:MM:SS.mmm timecode."""
    if frame < 0:
        raise ValueError("frame must be >= 0")
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("fps must be positive")
    total_ms = int(round((frame * fps_den * 1000) / fps_num))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1_000)
    return (
        f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"
    )


def compute_kdenlive_file_hash(path: Path) -> str:
    """Hash a Kdenlive referenced file using the edge rule for large files."""
    file_path = Path(path)
    if file_path.is_file():
        size = file_path.stat().st_size
        if size > HASH_FULL_LIMIT:
            with file_path.open("rb") as handle:
                first = handle.read(HASH_EDGE_BYTES)
                handle.seek(-HASH_EDGE_BYTES, os.SEEK_END)
                last = handle.read(HASH_EDGE_BYTES)
            return hashlib.md5(first + last).hexdigest()
        return hashlib.md5(file_path.read_bytes()).hexdigest()
    return hashlib.md5(file_path.as_posix().encode("utf-8")).hexdigest()


def _property(parent: ET.Element, name: str, value: object) -> None:
    prop = ET.SubElement(parent, "property", name=name)
    prop.text = str(value)


def _asset_path(
    raw_path: str,
    output_dir: Path,
    *,
    use_relative_inside_root: bool,
) -> str:
    path = Path(raw_path).expanduser()
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    if use_relative_inside_root:
        try:
            return resolved.relative_to(output_dir.resolve()).as_posix()
        except ValueError:
            pass
    return resolved.as_posix()


def _asset_clip_type(asset: KdenliveAsset) -> str:
    if asset.kind == "audio":
        return "1"
    if asset.kind == "image":
        return "2"
    return "0"


def _asset_file_size(asset: KdenliveAsset) -> int:
    if asset.file_size > 0:
        return asset.file_size
    path = Path(asset.path).expanduser()
    return path.stat().st_size if path.is_file() else 0


def _append_asset_element(
    parent: ET.Element,
    asset: KdenliveAsset,
    *,
    profile: KdenliveProfile,
    mlt_id: str,
    kdenlive_id: int,
    control_uuid: str,
    path_string: str,
    clone: bool = False,
    test_audio: str = "0",
    test_image: str = "0",
) -> ET.Element:
    out = frames_to_mlt_timecode(
        asset.duration_frames - 1,
        profile.fps_num,
        profile.fps_den,
    )
    if asset.kind == "image":
        element = ET.SubElement(
            parent,
            "producer",
            id=mlt_id,
            out=out,
            mlt_service="qimage",
        )
        _property(element, "mlt_service", "qimage")
        _property(element, "length", asset.duration_frames)
        _property(element, "eof", "pause")
        _property(element, "ttl", 1)
        _property(element, "aspect_ratio", 1)
    else:
        element = ET.SubElement(
            parent,
            "chain",
            id=mlt_id,
            out=out,
        )
        _property(element, "mlt_service", "avformat-novalidate")
        _property(element, "audio_index", asset.audio_index if asset.channels > 0 else -1)
        _property(element, "video_index", asset.video_index)
        _property(element, "mute_on_pause", 0)
    _property(element, "resource", path_string)
    _property(element, "kdenlive:clipname", Path(path_string).name)
    _property(element, "kdenlive:id", kdenlive_id)
    _property(element, "kdenlive:control_uuid", control_uuid)
    _property(element, "kdenlive:folderid", -1)
    _property(element, "kdenlive:clip_type", _asset_clip_type(asset))
    _property(element, "kdenlive:file_size", _asset_file_size(asset))
    _property(
        element,
        "kdenlive:file_hash",
        compute_kdenlive_file_hash(Path(asset.path).expanduser()),
    )
    _property(
        element,
        "kdenlive:duration",
        frames_to_mlt_timecode(
            asset.duration_frames,
            profile.fps_num,
            profile.fps_den,
        ),
    )
    if clone:
        _property(element, "xml", "was here")
        _property(element, "set.test_audio", test_audio)
        _property(element, "set.test_image", test_image)
    else:
        _property(element, "set.test_audio", "0")
    return element


def _source_range(
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
) -> tuple[int, int]:
    source_in = clip.source_in_frame
    source_out = source_in + clip.duration_frames - 1
    return source_in, source_out


def _append_audio_fade(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
    fade_in: bool,
) -> None:
    duration = clip.fade_in_frames if fade_in else clip.fade_out_frames
    if duration <= 0:
        return
    source_in = clip.source_in_frame
    source_out = source_in + clip.duration_frames - 1
    if fade_in:
        start = source_in
        end = min(source_out, source_in + duration - 1)
        level = (
            f"{frames_to_mlt_timecode(start, profile.fps_num, profile.fps_den)}"
            "=-60;"
            f"{frames_to_mlt_timecode(start + duration, profile.fps_num, profile.fps_den)}"
            "=0"
        )
        kdenlive_id = "fadein"
        gain_value = "0"
        end_value = "1"
    else:
        start = max(source_in, source_out - duration + 1)
        end = source_out
        level = (
            f"{frames_to_mlt_timecode(start, profile.fps_num, profile.fps_den)}"
            "=0;"
            f"{frames_to_mlt_timecode(end + 1, profile.fps_num, profile.fps_den)}"
            "=-60"
        )
        kdenlive_id = "fadeout"
        gain_value = "1"
        end_value = "0"
    fade_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                start,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                end,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(fade_filter, "window", "75")
    _property(fade_filter, "max_gain", "20dB")
    _property(fade_filter, "channel_mask", "-1")
    _property(fade_filter, "mlt_service", "volume")
    _property(fade_filter, "kdenlive_id", kdenlive_id)
    _property(fade_filter, "gain", gain_value)
    _property(fade_filter, "end", end_value)
    _property(fade_filter, "level", level)
    _property(fade_filter, "kdenlive:collapsed", 0)


def _serialized_guides(
    guides: list[KdenliveGuide],
) -> list[dict[str, Any]]:
    """Guides sorted by pos, deduplicated by (pos, comment)."""
    seen: set[tuple[int, str]] = set()
    serialized: list[dict[str, Any]] = []
    for guide in sorted(guides, key=lambda item: item.pos):
        key = (guide.pos, guide.comment)
        if key in seen:
            continue
        seen.add(key)
        serialized.append(
            {
                "pos": int(guide.pos),
                "comment": guide.comment,
                "type": int(guide.type),
            }
        )
    return serialized

def _append_video_fade(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
    fade_in: bool,
) -> None:
    duration = (
        clip.video_fade_in_frames if fade_in else clip.video_fade_out_frames
    )
    if duration <= 0:
        return
    source_in = clip.source_in_frame
    source_out = source_in + clip.duration_frames - 1
    end_tc = frames_to_mlt_timecode(
        max(0, duration - 1),
        profile.fps_num,
        profile.fps_den,
    )
    if fade_in:
        start = source_in
        end = min(source_out, source_in + duration - 1)
        alpha = (
            "00:00:00.000=1"
            if duration <= 1
            else f"00:00:00.000=0;{end_tc}=1"
        )
        kdenlive_id = "fade_from_black"
    else:
        start = max(source_in, source_out - duration + 1)
        end = source_out
        alpha = (
            "00:00:00.000=0"
            if duration <= 1
            else f"00:00:00.000=1;{end_tc}=0"
        )
        kdenlive_id = "fade_to_black"
    fade_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                start,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                end,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(fade_filter, "mlt_service", "brightness")
    _property(fade_filter, "kdenlive_id", kdenlive_id)
    _property(fade_filter, "start", 1)
    _property(fade_filter, "level", 1)
    _property(fade_filter, "alpha", alpha)


def _append_transform_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
) -> None:
    if not clip.transform_keyframes:
        return
    source_in, _source_out = _source_range(clip, profile)
    rect_values: list[str] = []
    rotation_values: list[str] = []
    for keyframe in clip.transform_keyframes:
        frame = source_in + keyframe.frame_offset
        timecode = frames_to_mlt_timecode(
            frame,
            profile.fps_num,
            profile.fps_den,
        )
        rect_values.append(
            f"{timecode}={keyframe.x} {keyframe.y} "
            f"{keyframe.width} {keyframe.height} "
            f"{keyframe.opacity:.6f}"
        )
        rotation_values.append(f"{timecode}={keyframe.rotation:.6g}")
    transform_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
    )
    _property(transform_filter, "rotate_center", "0")
    _property(transform_filter, "mlt_service", "qtblend")
    _property(transform_filter, "kdenlive_id", "qtblend")
    _property(transform_filter, "compositing", "0")
    _property(transform_filter, "distort", "0")
    _property(transform_filter, "rect", ";".join(rect_values))
    _property(transform_filter, "rotate_anchor", "0.5 0.5")
    _property(transform_filter, "rotation", ";".join(rotation_values))
    _property(transform_filter, "kdenlive:collapsed", "0")


def _crop_active(clip: KdenliveClipItem) -> bool:
    crop = clip.crop
    return crop is not None and any(
        value > 0
        for value in (crop.left, crop.right, crop.top, crop.bottom)
    )


def _append_crop_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
    asset: KdenliveAsset | None = None,
) -> None:
    if not _crop_active(clip) or clip.crop is None:
        return
    crop = clip.crop
    src_w = asset.width if asset is not None and asset.width > 0 else profile.width
    src_h = (
        asset.height
        if asset is not None and asset.height > 0
        else profile.height
    )
    crop_w = max(2, src_w - crop.left - crop.right)
    crop_h = max(2, src_h - crop.top - crop.bottom)
    crop_filter = ET.SubElement(entry, "filter", id=f"filter{filter_id}")
    _property(crop_filter, "mlt_service", "avfilter.crop")
    _property(crop_filter, "kdenlive_id", "avfilter.crop")
    _property(crop_filter, "av.w", crop_w)
    _property(crop_filter, "av.h", crop_h)
    _property(crop_filter, "av.x", crop.left)
    _property(crop_filter, "av.y", crop.top)
    _property(crop_filter, "kdenlive:collapsed", "0")


def _append_corners_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
) -> None:
    if clip.corners is None:
        return
    corners = clip.corners
    source_in, source_out = _source_range(clip, profile)
    corners_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                source_in,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                source_out,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(corners_filter, "mlt_service", "frei0r.c0rners")
    _property(corners_filter, "kdenlive_id", "frei0r.c0rners")
    coordinates = (
        corners.tl_x,
        corners.tl_y,
        corners.tr_x,
        corners.tr_y,
        corners.br_x,
        corners.br_y,
        corners.bl_x,
        corners.bl_y,
    )
    for index, value in enumerate(coordinates):
        _property(corners_filter, str(index), f"{value:.6f}")
    _property(corners_filter, "8", "0.333333")
    _property(corners_filter, "9", "0.333333")
    _property(corners_filter, "10", "0")
    _property(corners_filter, "11", f"{corners.feather:.6f}")
    _property(corners_filter, "kdenlive:collapsed", "0")


def _append_volume_filter(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    filter_id: int,
) -> None:
    if not clip.volume_keyframes and abs(clip.gain_db) < 0.05:
        return
    source_in, source_out = _source_range(clip, profile)
    if clip.volume_keyframes:
        level_parts: list[str] = []
        for keyframe in clip.volume_keyframes:
            adjusted_db = max(
                -60.0,
                min(24.0, keyframe.db + clip.gain_db),
            )
            timecode = frames_to_mlt_timecode(
                source_in + keyframe.frame_offset,
                profile.fps_num,
                profile.fps_den,
            )
            level_parts.append(f"{timecode}={adjusted_db:.6g}")
        levels = ";".join(level_parts)
    else:
        levels = f"{clip.gain_db:.2f}"
    volume_filter = ET.SubElement(
        entry,
        "filter",
        id=f"filter{filter_id}",
        **{
            "in": frames_to_mlt_timecode(
                source_in,
                profile.fps_num,
                profile.fps_den,
            ),
            "out": frames_to_mlt_timecode(
                source_out,
                profile.fps_num,
                profile.fps_den,
            ),
        },
    )
    _property(volume_filter, "window", "75")
    _property(volume_filter, "max_gain", "20dB")
    _property(volume_filter, "channel_mask", "-1")
    _property(volume_filter, "mlt_service", "volume")
    _property(volume_filter, "kdenlive_id", "volume")
    _property(volume_filter, "level", levels)
    _property(volume_filter, "kdenlive:collapsed", "0")


def _append_clip_filters(
    entry: ET.Element,
    clip: KdenliveClipItem,
    profile: KdenliveProfile,
    *,
    kind: Literal["audio", "video"],
    filter_ids: list[int],
    asset: KdenliveAsset | None = None,
) -> None:
    if kind == "audio":
        if clip.fade_in_frames > 0:
            filter_ids[0] += 1
            _append_audio_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=True,
            )
        if clip.fade_out_frames > 0:
            filter_ids[0] += 1
            _append_audio_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=False,
            )
        if clip.volume_keyframes or abs(clip.gain_db) >= 0.05:
            filter_ids[0] += 1
            _append_volume_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
            )
    else:
        if clip.video_fade_in_frames > 0:
            filter_ids[0] += 1
            _append_video_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=True,
            )
        if clip.video_fade_out_frames > 0:
            filter_ids[0] += 1
            _append_video_fade(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                fade_in=False,
            )
        if _crop_active(clip):
            filter_ids[0] += 1
            _append_crop_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
                asset=asset,
            )
        if clip.corners is not None:
            filter_ids[0] += 1
            _append_corners_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
            )
        if clip.transform_keyframes:
            filter_ids[0] += 1
            _append_transform_filter(
                entry,
                clip,
                profile,
                filter_id=filter_ids[0],
            )


def _append_playlist(
    parent: ET.Element,
    *,
    playlist_id: str,
    clips: list[KdenliveClipItem],
    profile: KdenliveProfile,
    kind: Literal["audio", "video"],
    producers: dict[str, str],
    kdenlive_ids: dict[str, int],
    filter_ids: list[int],
    audio_track: bool,
    assets: dict[str, KdenliveAsset] | None = None,
) -> None:
    playlist = ET.SubElement(parent, "playlist", id=playlist_id)
    if audio_track:
        _property(playlist, "kdenlive:audio_track", 1)
    cursor = 0
    for clip in clips:
        asset = assets.get(clip.asset_id) if assets else None
        if (
            asset is not None
            and asset.kind in {"video", "audio"}
            and clip.source_in_frame + clip.duration_frames
            > asset.duration_frames
        ):
            raise ValueError(
                "clip_exceeds_asset_duration: "
                f"asset_id={clip.asset_id} path={asset.path} "
                f"source_in={clip.source_in_frame} "
                f"duration={clip.duration_frames} "
                f"asset_duration={asset.duration_frames}"
            )
        gap = clip.timeline_in_frame - cursor
        if gap > 0:
            ET.SubElement(
                playlist,
                "blank",
                length=frames_to_mlt_timecode(
                    gap,
                    profile.fps_num,
                    profile.fps_den,
                ),
            )
        entry = ET.SubElement(
            playlist,
            "entry",
            producer=producers[clip.asset_id],
            **{
                "in": frames_to_mlt_timecode(
                    clip.source_in_frame,
                    profile.fps_num,
                    profile.fps_den,
                ),
                "out": frames_to_mlt_timecode(
                    clip.source_in_frame + clip.duration_frames - 1,
                    profile.fps_num,
                    profile.fps_den,
                ),
            },
        )
        _property(entry, "kdenlive:id", kdenlive_ids[clip.asset_id])
        _append_clip_filters(
            entry,
            clip,
            profile,
            kind=kind,
            filter_ids=filter_ids,
            asset=asset,
        )
        cursor = clip.timeline_in_frame + clip.duration_frames


def _sorted_clips(clips: list[KdenliveClipItem]) -> list[KdenliveClipItem]:
    ordered = sorted(clips, key=lambda clip: clip.timeline_in_frame)
    previous_end = 0
    for clip in ordered:
        if clip.timeline_in_frame < previous_end:
            raise ValueError("kdenlive_track_overlap")
        previous_end = clip.timeline_in_frame + clip.duration_frames
    return ordered


def _append_track_tractor(
    parent: ET.Element,
    *,
    tractor_id: str,
    playlists: tuple[str, str],
    kind: Literal["audio", "video"],
    mute: bool,
    hide: bool,
    gain_db: float = 0.0,
    seq_out: str,
    filter_ids: list[int],
) -> None:
    tractor = ET.SubElement(
        parent,
        "tractor",
        **{
            "id": tractor_id,
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    if kind == "audio":
        _property(tractor, "kdenlive:audio_track", 1)
    _property(tractor, "kdenlive:trackheight", 67)
    _property(tractor, "kdenlive:timeline_active", 1)
    _property(tractor, "kdenlive:collapsed", 0)
    _property(tractor, "kdenlive:thumbs_format", "")
    _property(tractor, "kdenlive:audio_rec", "")
    if mute:
        _property(tractor, "kdenlive:mute", 1)
    if hide:
        _property(tractor, "kdenlive:hide", 1)
    hide_video = kind == "audio"
    for playlist_id in playlists:
        ET.SubElement(
            tractor,
            "track",
            producer=playlist_id,
            hide="video" if hide_video else "audio",
        )
    if kind != "audio":
        return
    for name, values in (
        (
            "volume",
            (("window", "75"), ("max_gain", "20dB")),
        ),
        (
            "panner",
            (("channel", "-1"), ("start", "0.5")),
        ),
        (
            "audiolevel",
            (("iec_scale", "0"), ("peak", "1")),
        ),
    ):
        filter_ids[0] += 1
        audio_filter = ET.SubElement(
            tractor,
            "filter",
            id=f"filter{filter_ids[0]}",
        )
        _property(audio_filter, "mlt_service", name)
        for prop_name, prop_value in values:
            _property(audio_filter, prop_name, prop_value)
        _property(audio_filter, "internal_added", 237)
        _property(audio_filter, "disable", 1)
    if abs(gain_db) < 0.05:
        return
    filter_ids[0] += 1
    gain_filter = ET.SubElement(
        tractor,
        "filter",
        id=f"filter{filter_ids[0]}",
    )
    _property(gain_filter, "window", "75")
    _property(gain_filter, "max_gain", "20dB")
    _property(gain_filter, "channel_mask", "-1")
    _property(gain_filter, "mlt_service", "volume")
    _property(gain_filter, "kdenlive_id", "volume")
    _property(gain_filter, "level", f"{gain_db:.2f}")
    _property(gain_filter, "kdenlive:collapsed", "0")
    _property(gain_filter, "disable", 0)


def _av_groups(
    ordered_tracks: list[KdenliveTrackSpec],
) -> list[dict[str, Any]]:
    audio: dict[str, tuple[int, KdenliveClipItem]] = {}
    video: dict[str, tuple[int, KdenliveClipItem]] = {}
    track_index = 0
    for track in ordered_tracks:
        for clip in track.clips:
            if not clip.av_group_key:
                continue
            target = audio if track.kind == "audio" else video
            target.setdefault(clip.av_group_key, (track_index, clip))
        track_index += 1
    groups: list[dict[str, Any]] = []
    for key in sorted(set(audio).intersection(video)):
        audio_track, audio_clip = audio[key]
        video_track, video_clip = video[key]
        groups.append(
            {
                "children": [
                    {
                        "data": (
                            f"{audio_track}:{audio_clip.timeline_in_frame}:-1"
                        ),
                        "leaf": "clip",
                        "type": "Leaf",
                    },
                    {
                        "data": (
                            f"{video_track}:{video_clip.timeline_in_frame}:-1"
                        ),
                        "leaf": "clip",
                        "type": "Leaf",
                    },
                ],
                "type": "AVSplit",
            }
        )
    return groups


def _validate_subtitle_file(path: Path) -> None:
    if not path.is_file():
        raise ValueError("invalid_subtitle_ass")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError("invalid_subtitle_ass") from exc
    if "[Events]" not in text:
        raise ValueError("invalid_subtitle_ass")
    if not any(
        line.strip().startswith("Dialogue:")
        for line in text.splitlines()
    ):
        raise ValueError("invalid_subtitle_ass")


def _append_profile(root: ET.Element, profile: KdenliveProfile) -> None:
    ET.SubElement(
        root,
        "profile",
        frame_rate_num=str(profile.fps_num),
        frame_rate_den=str(profile.fps_den),
        width=str(profile.width),
        height=str(profile.height),
        progressive="1",
        sample_aspect_num="1",
        sample_aspect_den="1",
        display_aspect_num=str(profile.display_aspect_num),
        display_aspect_den=str(profile.display_aspect_den),
        colorspace=str(profile.colorspace),
        description=profile.resolved_description,
    )


def _append_bin_assets(
    root: ET.Element,
    spec: KdenliveProjectSpec,
    output_dir: Path,
    *,
    use_relative_inside_root: bool,
) -> dict[str, tuple[str, int, str]]:
    bin_info: dict[str, tuple[str, int, str]] = {}
    for index, asset in enumerate(spec.assets):
        mlt_id = (
            f"chain{index}"
            if asset.kind != "image"
            else f"qimage{index}"
        )
        kdenlive_id = index + 4
        control_uuid = f"{{{uuid4()}}}"
        path_string = _asset_path(
            asset.path,
            output_dir,
            use_relative_inside_root=use_relative_inside_root,
        )
        _append_asset_element(
            root,
            asset,
            profile=spec.profile,
            mlt_id=mlt_id,
            kdenlive_id=kdenlive_id,
            control_uuid=control_uuid,
            path_string=path_string,
        )
        bin_info[asset.asset_id] = (
            mlt_id,
            kdenlive_id,
            control_uuid,
        )
    return bin_info


def _append_black_track(root: ET.Element, seq_out: str) -> None:
    black_track = ET.SubElement(
        root,
        "producer",
        **{
            "id": "producer0",
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(black_track, "length", 2147483647)
    _property(black_track, "eof", "continue")
    _property(black_track, "resource", "black")
    _property(black_track, "mlt_service", "color")
    _property(black_track, "kdenlive:playlistid", "black_track")
    _property(black_track, "mlt_image_format", "rgba")
    _property(black_track, "set.test_audio", 0)


def _clone_track_assets(
    root: ET.Element,
    *,
    track: KdenliveTrackSpec,
    track_index: int,
    asset_by_id: dict[str, KdenliveAsset],
    bin_info: dict[str, tuple[str, int, str]],
    profile: KdenliveProfile,
    output_dir: Path,
    use_relative_inside_root: bool,
) -> dict[str, str]:
    producers: dict[str, str] = {}
    for asset_id in dict.fromkeys(
        clip.asset_id for clip in track.clips
    ):
        asset = asset_by_id[asset_id]
        bin_mlt_id, kdenlive_id, control_uuid = bin_info[asset_id]
        clone_id = f"{bin_mlt_id}_t{track_index}"
        path_string = _asset_path(
            asset.path,
            output_dir,
            use_relative_inside_root=use_relative_inside_root,
        )
        _append_asset_element(
            root,
            asset,
            profile=profile,
            mlt_id=clone_id,
            kdenlive_id=kdenlive_id,
            control_uuid=control_uuid,
            path_string=path_string,
            clone=True,
            test_audio="1" if track.kind == "video" else "0",
            test_image="0" if track.kind == "video" else "1",
        )
        producers[asset_id] = clone_id
    return producers


def _append_tracks(
    root: ET.Element,
    *,
    spec: KdenliveProjectSpec,
    ordered_tracks: list[KdenliveTrackSpec],
    bin_info: dict[str, tuple[str, int, str]],
    output_dir: Path,
    use_relative_inside_root: bool,
    seq_out: str,
    filter_ids: list[int],
) -> tuple[list[str], list[tuple[str, int]]]:
    asset_by_id = {asset.asset_id: asset for asset in spec.assets}
    track_tractors: list[str] = []
    track_transitions: list[tuple[str, int]] = []
    for track_index, track in enumerate(ordered_tracks, start=1):
        clips = _sorted_clips(track.clips)
        producers = _clone_track_assets(
            root,
            track=track,
            track_index=track_index,
            asset_by_id=asset_by_id,
            bin_info=bin_info,
            profile=spec.profile,
            output_dir=output_dir,
            use_relative_inside_root=use_relative_inside_root,
        )
        playlist_a = f"playlist{track_index * 2 - 2}"
        playlist_b = f"playlist{track_index * 2 - 1}"
        _append_playlist(
            root,
            playlist_id=playlist_a,
            clips=clips,
            profile=spec.profile,
            kind=track.kind,
            producers=producers,
            kdenlive_ids={
                asset_id: info[1]
                for asset_id, info in bin_info.items()
            },
            filter_ids=filter_ids,
            audio_track=track.kind == "audio",
            assets=asset_by_id,
        )
        empty_playlist = ET.SubElement(root, "playlist", id=playlist_b)
        if track.kind == "audio":
            _property(empty_playlist, "kdenlive:audio_track", 1)
        tractor_id = f"tractor{track_index}"
        _append_track_tractor(
            root,
            tractor_id=tractor_id,
            playlists=(playlist_a, playlist_b),
            kind=track.kind,
            mute=track.mute,
            hide=track.hide,
            gain_db=track.gain_db,
            seq_out=seq_out,
            filter_ids=filter_ids,
        )
        track_tractors.append(tractor_id)
        track_transitions.append((track.kind, track_index))
    return track_tractors, track_transitions


def _append_sequence(
    root: ET.Element,
    *,
    spec: KdenliveProjectSpec,
    ordered_tracks: list[KdenliveTrackSpec],
    track_tractors: list[str],
    track_transitions: list[tuple[str, int]],
    filter_ids: list[int],
    sequence_uuid: str,
    seq_out: str,
    duration_tc: str,
    total_frames: int,
    subtitle_sidecar: Path | None = None,
) -> None:
    sequence = ET.SubElement(
        root,
        "tractor",
        **{
            "id": sequence_uuid,
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(sequence, "kdenlive:uuid", sequence_uuid)
    _property(sequence, "kdenlive:clipname", spec.sequence_name)
    _property(sequence, "kdenlive:sequenceproperties.hasAudio", 1)
    _property(sequence, "kdenlive:sequenceproperties.hasVideo", 1)
    _property(sequence, "kdenlive:sequenceproperties.activeTrack", 1)
    _property(
        sequence,
        "kdenlive:sequenceproperties.tracksCount",
        len(ordered_tracks),
    )
    _property(
        sequence,
        "kdenlive:sequenceproperties.documentuuid",
        sequence_uuid,
    )
    _property(sequence, "kdenlive:duration", duration_tc)
    _property(sequence, "kdenlive:maxduration", total_frames)
    _property(
        sequence,
        "kdenlive:producer_type",
        KDENLIVE_SEQUENCE_TYPE,
    )
    _property(sequence, "kdenlive:id", 3)
    _property(sequence, "kdenlive:clip_type", 0)
    _property(
        sequence,
        "kdenlive:file_hash",
        hashlib.md5(sequence_uuid.encode("utf-8")).hexdigest(),
    )
    _property(sequence, "kdenlive:folderid", 2)
    _property(sequence, "kdenlive:control_uuid", sequence_uuid)
    _property(
        sequence,
        "kdenlive:sequenceproperties.groups",
        json.dumps(_av_groups(ordered_tracks), ensure_ascii=False),
    )
    _property(
        sequence,
        "kdenlive:sequenceproperties.guides",
        json.dumps(_serialized_guides(spec.guides), ensure_ascii=False),
    )
    _property(
        sequence,
        "kdenlive:sequenceproperties.globalSubtitleStyles",
        "[]",
    )

    subtitle_file = ""
    if spec.subtitle_ass_path:
        subtitle_path = Path(spec.subtitle_ass_path).expanduser()
        _validate_subtitle_file(subtitle_path)
        sidecar_ass = subtitle_sidecar or subtitle_path
        subtitle_file = sidecar_ass.resolve().as_posix()
        _property(
            sequence,
            "kdenlive:sequenceproperties.subtitlesList",
            json.dumps(
                [
                    {
                        "file": sidecar_ass.name,
                        "id": 0,
                        "name": "Subtitles",
                    }
                ],
                ensure_ascii=False,
            ),
        )

    ET.SubElement(sequence, "track", producer="producer0")
    for tractor_id in track_tractors:
        ET.SubElement(sequence, "track", producer=tractor_id)
    _append_sequence_transitions(
        sequence,
        track_transitions=track_transitions,
        filter_ids=filter_ids,
    )
    _append_sequence_filters(
        sequence,
        filter_ids=filter_ids,
        subtitle_file=subtitle_file,
    )


def _append_sequence_transitions(
    sequence: ET.Element,
    *,
    track_transitions: list[tuple[str, int]],
    filter_ids: list[int],
) -> None:
    for kind, track_index in track_transitions:
        transition = ET.SubElement(
            sequence,
            "transition",
            id=f"transition{filter_ids[0]}",
        )
        filter_ids[0] += 1
        _property(transition, "a_track", 0)
        _property(transition, "b_track", track_index)
        if kind == "audio":
            _property(transition, "mlt_service", "mix")
            _property(transition, "kdenlive_id", "mix")
            _property(transition, "internal_added", 237)
            _property(transition, "always_active", 1)
            _property(transition, "accepts_blanks", 1)
            _property(transition, "sum", 1)
        else:
            _property(transition, "mlt_service", "qtblend")
            _property(transition, "kdenlive_id", "qtblend")
            _property(transition, "compositing", 0)
            _property(transition, "distort", 0)
            _property(transition, "rotate_center", 0)
            _property(transition, "internal_added", 237)
            _property(transition, "always_active", 1)


def _append_sequence_filters(
    sequence: ET.Element,
    *,
    filter_ids: list[int],
    subtitle_file: str,
) -> None:
    for name, values in (
        ("volume", (("window", "75"), ("max_gain", "20dB"))),
        ("panner", (("channel", "-1"), ("start", "0.5"))),
    ):
        filter_ids[0] += 1
        master_filter = ET.SubElement(
            sequence,
            "filter",
            id=f"filter{filter_ids[0]}",
        )
        _property(master_filter, "mlt_service", name)
        for prop_name, prop_value in values:
            _property(master_filter, prop_name, prop_value)
        _property(master_filter, "internal_added", 237)
        _property(master_filter, "disable", 1)
    if subtitle_file:
        filter_ids[0] += 1
        subtitle_filter = ET.SubElement(
            sequence,
            "filter",
            id=f"filter{filter_ids[0]}",
        )
        _property(subtitle_filter, "mlt_service", "avfilter.subtitles")
        _property(subtitle_filter, "av.alpha", 1)
        _property(subtitle_filter, "internal_added", 237)
        _property(subtitle_filter, "av.filename", subtitle_file)


def _append_main_bin(
    root: ET.Element,
    *,
    spec: KdenliveProjectSpec,
    bin_info: dict[str, tuple[str, int, str]],
    sequence_uuid: str,
    seq_out: str,
) -> None:
    main_bin = ET.SubElement(root, "playlist", id="main_bin")
    _property(main_bin, "kdenlive:folder.-1.2", "Sequences")
    _property(main_bin, "kdenlive:sequenceFolder", 2)
    _property(
        main_bin,
        "kdenlive:docproperties.activetimeline",
        sequence_uuid,
    )
    _property(
        main_bin,
        "kdenlive:docproperties.opensequences",
        sequence_uuid,
    )
    _property(main_bin, "kdenlive:docproperties.uuid", sequence_uuid)
    _property(
        main_bin,
        "kdenlive:docproperties.version",
        DOCUMENT_VERSION,
    )
    _property(
        main_bin,
        "kdenlive:docproperties.kdenliveversion",
        KDENLIVE_VERSION,
    )
    _property(main_bin, "kdenlive:docproperties.audioChannels", 2)
    _property(
        main_bin,
        "kdenlive:docproperties.profile",
        spec.profile.resolved_profile_id,
    )
    _property(main_bin, "xml_retain", 1)
    sequence_entry = ET.SubElement(
        main_bin,
        "entry",
        **{
            "producer": sequence_uuid,
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(sequence_entry, "kdenlive:id", 3)
    for asset in spec.assets:
        mlt_id, kdenlive_id, _ = bin_info[asset.asset_id]
        asset_entry = ET.SubElement(
            main_bin,
            "entry",
            **{
                "producer": mlt_id,
                "in": "00:00:00.000",
                "out": frames_to_mlt_timecode(
                    asset.duration_frames - 1,
                    spec.profile.fps_num,
                    spec.profile.fps_den,
                ),
            },
        )
        _property(asset_entry, "kdenlive:id", kdenlive_id)


def _append_project_tractor(
    root: ET.Element,
    *,
    sequence_uuid: str,
    seq_out: str,
) -> None:
    project_tractor = ET.SubElement(
        root,
        "tractor",
        **{
            "id": "tractor_project",
            "in": "00:00:00.000",
            "out": seq_out,
        },
    )
    _property(project_tractor, "kdenlive:projectTractor", 1)
    ET.SubElement(
        project_tractor,
        "track",
        **{
            "in": "00:00:00.000",
            "out": seq_out,
            "producer": sequence_uuid,
        },
    )


def _build_project_tree(
    spec: KdenliveProjectSpec,
    output_path: Path,
    *,
    use_relative_inside_root: bool,
) -> ET.Element:
    profile = spec.profile
    output_dir = output_path.parent
    ordered_tracks = [
        *[track for track in spec.tracks if track.kind == "audio"],
        *[track for track in spec.tracks if track.kind == "video"],
    ]
    total_frames = max(
        (
            clip.timeline_in_frame + clip.duration_frames
            for track in ordered_tracks
            for clip in track.clips
        ),
        default=1,
    )
    total_frames = max(1, total_frames)
    seq_out = frames_to_mlt_timecode(
        total_frames - 1,
        profile.fps_num,
        profile.fps_den,
    )
    duration_tc = frames_to_mlt_timecode(
        total_frames,
        profile.fps_num,
        profile.fps_den,
    )
    sequence_uuid = f"{{{uuid4()}}}"
    filter_ids = [0]

    root = ET.Element(
        "mlt",
        **{
            "LC_NUMERIC": "en_US.UTF-8",
            "producer": "main_bin",
            "root": output_dir.resolve().as_posix(),
            "version": MLT_VERSION,
        },
    )
    _append_profile(root, profile)
    bin_info = _append_bin_assets(
        root,
        spec,
        output_dir,
        use_relative_inside_root=use_relative_inside_root,
    )
    _append_black_track(root, seq_out)
    track_tractors, track_transitions = _append_tracks(
        root,
        spec=spec,
        ordered_tracks=ordered_tracks,
        bin_info=bin_info,
        output_dir=output_dir,
        use_relative_inside_root=use_relative_inside_root,
        seq_out=seq_out,
        filter_ids=filter_ids,
    )
    _append_sequence(
        root,
        spec=spec,
        ordered_tracks=ordered_tracks,
        track_tractors=track_tractors,
        track_transitions=track_transitions,
        filter_ids=filter_ids,
        sequence_uuid=sequence_uuid,
        seq_out=seq_out,
        duration_tc=duration_tc,
        total_frames=total_frames,
        subtitle_sidecar=(
            output_path.with_name(f"{output_path.name}.ass")
            if spec.subtitle_ass_path
            else None
        ),
    )
    _append_main_bin(
        root,
        spec=spec,
        bin_info=bin_info,
        sequence_uuid=sequence_uuid,
        seq_out=seq_out,
    )
    _append_project_tractor(
        root,
        sequence_uuid=sequence_uuid,
        seq_out=seq_out,
    )
    return root


def _property_text(parent: ET.Element, name: str) -> str:
    prop = parent.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def validate_kdenlive_file(
    path: Path,
    *,
    parsed_root: Any = None,
) -> dict[str, Any]:
    """Validate the generated Kdenlive document and return a compact report.

    ``parsed_root`` may carry an already-parsed XML tree (single-parse
    callers such as the final-project validator); when given, the file
    is not parsed again.
    """
    if parsed_root is not None:
        root = parsed_root
    else:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as exc:
            raise ValueError(f"invalid_kdenlive_file: {exc}") from exc
    if root.tag != "mlt":
        raise ValueError("invalid_kdenlive_file: mlt root missing")
    main_bin = root.find("playlist[@id='main_bin']")
    if main_bin is None:
        raise ValueError("invalid_kdenlive_file: main_bin missing")
    version = _property_text(main_bin, "kdenlive:docproperties.version")
    if version != DOCUMENT_VERSION:
        raise ValueError("invalid_kdenlive_file: docversion")
    project_tractors = [
        tractor
        for tractor in root.findall("tractor")
        if _property_text(tractor, "kdenlive:projectTractor") == "1"
    ]
    if not project_tractors:
        raise ValueError("invalid_kdenlive_file: project tractor missing")
    sequence = next(
        (
            tractor
            for tractor in root.findall("tractor")
            if _property_text(tractor, "kdenlive:producer_type")
            == KDENLIVE_SEQUENCE_TYPE
        ),
        None,
    )
    if sequence is None:
        raise ValueError("invalid_kdenlive_file: sequence tractor missing")
    if not any(
        _property_text(element, "kdenlive:playlistid") == "black_track"
        for element in root.iter()
    ):
        raise ValueError("invalid_kdenlive_file: black_track missing")
    sequence_uuid = _property_text(sequence, "kdenlive:uuid")
    active_timeline = _property_text(
        main_bin,
        "kdenlive:docproperties.activetimeline",
    )
    if not sequence_uuid or sequence_uuid != active_timeline:
        raise ValueError("invalid_kdenlive_file: activetimeline mismatch")

    track_tractors = [
        tractor
        for tractor in root.findall("tractor")
        if tractor is not sequence
        and tractor not in project_tractors
        and any(track.get("hide") for track in tractor.findall("track"))
    ]
    audio_track_tractors = [
        tractor
        for tractor in track_tractors
        if _property_text(tractor, "kdenlive:audio_track") == "1"
    ]
    video_track_tractors = [
        tractor
        for tractor in track_tractors
        if tractor not in audio_track_tractors
    ]
    playlists = {
        playlist.get("id"): playlist
        for playlist in root.findall("playlist")
    }

    def _count_clips(tractors: list[ET.Element]) -> int:
        total = 0
        for tractor in tractors:
            for track in tractor.findall("track"):
                playlist = playlists.get(track.get("producer", ""))
                if playlist is not None:
                    total += len(playlist.findall("entry"))
        return total

    audio_clips = _count_clips(audio_track_tractors)
    video_clips = _count_clips(video_track_tractors)

    subtitles_raw = _property_text(
        sequence,
        "kdenlive:sequenceproperties.subtitlesList",
    )
    subtitle_file = ""
    if subtitles_raw:
        try:
            subtitles = json.loads(subtitles_raw)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid_kdenlive_file: subtitlesList") from exc
        if subtitles:
            if not isinstance(subtitles, list) or not subtitles[0].get("file"):
                raise ValueError("invalid_kdenlive_file: subtitlesList")
            subtitle_file = str(subtitles[0]["file"])
            _resolved_subtitle = Path(subtitle_file).expanduser()
            if not _resolved_subtitle.is_absolute():
                _resolved_subtitle = path.parent / _resolved_subtitle
            if not _resolved_subtitle.is_file():
                raise ValueError(
                    "invalid_kdenlive_file: subtitlesList file missing"
                )
            if not any(
                _property_text(item, "mlt_service")
                == "avfilter.subtitles"
                for item in sequence.findall("filter")
            ):
                raise ValueError(
                    "invalid_kdenlive_file: subtitles filter missing"
                )

    total_frames = int(
        _property_text(sequence, "kdenlive:maxduration") or 0
    )
    return {
        "ok": True,
        "version": version,
        "audio_tracks": len(audio_track_tractors),
        "video_tracks": len(video_track_tractors),
        "audio_clips": audio_clips,
        "video_clips": video_clips,
        "subtitle_file": subtitle_file,
        "total_frames": total_frames,
    }


def compile_kdenlive_project(
    spec: KdenliveProjectSpec,
    output_path: Path,
    *,
    use_relative_inside_root: bool = True,
) -> Path:
    """Compile a project atomically and validate it before replacing output."""
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    if spec.subtitle_ass_path:
        _source_ass = Path(spec.subtitle_ass_path).expanduser()
        _validate_subtitle_file(_source_ass)
        _sidecar = output.with_name(f"{output.name}.ass")
        if _source_ass.resolve() != _sidecar.resolve():
            _tmp_sidecar = _sidecar.with_name(
                f".{_sidecar.name}.{uuid4().hex}.tmp"
            )
            try:
                shutil.copyfile(_source_ass, _tmp_sidecar)
                os.replace(_tmp_sidecar, _sidecar)
            finally:
                _tmp_sidecar.unlink(missing_ok=True)
    root = _build_project_tree(
        spec,
        output,
        use_relative_inside_root=use_relative_inside_root,
    )
    temporary = output.with_name(f".{output.name}.{uuid4().hex}.tmp")
    try:
        ET.ElementTree(root).write(
            temporary,
            encoding="utf-8",
            xml_declaration=True,
        )
        validate_kdenlive_file(temporary)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return output
````

## File: vf-core/src/vf_core/mcp_common.py
````python
"""Optional DRY helpers shared by the sibling MCP servers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import wraps
from pathlib import Path
from typing import Any, TypeVar

from .contracts import EditedTranscript, JobState, read_json_model
from .ffmpeg import CoreMediaError
from .profiles import ChannelProfile, load_channel_profile

F = TypeVar("F", bound=Callable[..., Any])


def _coerce_job(source: JobState | Path | str | None) -> JobState | None:
    if source is None:
        return None
    if isinstance(source, JobState):
        return source
    path = Path(source).expanduser()
    if not path.is_file():
        return None
    try:
        return read_json_model(path, JobState)
    except Exception:  # noqa: BLE001 - optional bus lookup
        return None


def resolve_job_profile(
    source: JobState | Path | str | None = None,
    *,
    explicit: str = "",
    default: str = "default",
) -> ChannelProfile:
    """Resolve the channel profile for a job (bus-first precedence).

    Explicit argument wins, then ``JobState.channel_profile``, then
    the package default. Unknown names fall back to ``default``
    instead of raising, keeping MCP tools resilient.
    """
    wanted = str(explicit or "").strip()
    if not wanted:
        job = _coerce_job(source)
        if job is not None:
            wanted = str(job.channel_profile or "").strip()
    if not wanted:
        wanted = str(default or "default").strip() or "default"
    try:
        return load_channel_profile(wanted)
    except ValueError:
        return load_channel_profile(default or "default")


def load_job_transcript(
    source: JobState | Path | str,
) -> EditedTranscript | None:
    """Load the edited transcript referenced by a job, if present."""
    job = _coerce_job(source)
    if job is None or not job.edited_transcript_path:
        return None
    target = Path(job.edited_transcript_path).expanduser()
    if not target.is_absolute():
        target = Path(job.project_dir).expanduser() / target
    if not target.is_file():
        return None
    try:
        return read_json_model(target, EditedTranscript)
    except Exception:  # noqa: BLE001 - optional bus lookup
        return None


def make_tool_guard(
    *,
    error_codes: Mapping[str, str] | None = None,
) -> Callable[[F], F]:
    """Wrap an MCP tool so exceptions become structured payloads.

    Success results pass through untouched (signatures and payload
    shapes are preserved). Failures return
    ``{"ok": False, "error_code": ..., "error": ...}`` where the
    code comes from ``CoreMediaError.code``, a substring match in
    ``error_codes`` or ``"error"``.
    """
    mapping = dict(error_codes or {})

    def _code_for(exc: Exception) -> str:
        if isinstance(exc, CoreMediaError):
            return exc.code
        message = str(exc)
        for needle, code in mapping.items():
            if needle in message:
                return code
        return "error"

    def decorator(func: F) -> F:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - MCP guard boundary
                return {
                    "ok": False,
                    "error_code": _code_for(exc),
                    "error": str(exc),
                }

        return wrapper  # type: ignore[return-value]

    return decorator
````

## File: vf-core/src/vf_core/melt.py
````python
"""Locate and run the Kdenlive ``melt`` renderer."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .ffmpeg import (
    CoreMediaError,
    _command_preview,
    _stderr_tail,
    atomic_replace_with_lock_fallback,
    probe_media,
)
from .ffmpeg import (
    kill_process_tree as _kill_process_tree,
)
from .kdenlive import validate_kdenlive_file
from .nvenc import probe_nvenc


class MeltRenderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_path: str = Field(min_length=1)
    output_path: str = Field(min_length=1)
    mode: Literal["preview", "final"]
    codec: str = Field(min_length=1)
    duration_sec: float = Field(ge=0.0)
    total_frames: int = Field(ge=0)
    nvenc: bool = False
    warning: str | None = None


def find_melt() -> Path | None:
    """Find melt in the override, PATH or usual Kdenlive locations."""
    override = os.environ.get("VF_MELT_PATH")
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_file():
            return candidate
    for name in ("melt", "melt-7"):
        found = shutil.which(name)
        if found:
            return Path(found)
    roots = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
        / "kdenlive"
        / "bin",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Programs"
        / "kdenlive"
        / "bin",
    ]
    for root in roots:
        if root.is_dir():
            for candidate in sorted(root.glob("melt*.exe")):
                if candidate.is_file():
                    return candidate
    return None


def _run_melt(
    argv: list[str],
    *,
    cwd: Path,
    timeout: float,
    env: dict[str, str] | None = None,
) -> None:
    preview = _command_preview(argv)
    stderr_file = tempfile.NamedTemporaryFile(
        mode="wb", delete=False, suffix=".stderr.log"
    )
    stderr_path = Path(stderr_file.name)
    popen_kwargs: dict[str, object] = {
        "cwd": str(cwd),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": stderr_file,
    }
    if env is not None:
        popen_kwargs["env"] = env
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        popen_kwargs["start_new_session"] = True
    process: subprocess.Popen[bytes] | None = None
    timed_out = False
    try:
        try:
            process = subprocess.Popen(
                argv,
                **popen_kwargs,  # type: ignore[arg-type]
            )
        except OSError as exc:
            raise CoreMediaError(
                f"could not start melt: {exc}",
                code="melt_start_failed",
                command=preview,
            ) from exc
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                _kill_process_tree(process)
                break
            try:
                process.wait(timeout=min(0.25, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if process is not None and process.poll() is None:
            _kill_process_tree(process)
        try:
            stderr_file.close()
        except Exception:
            pass
    # stderr_file was closed in the finally above (Windows-safe
    # unlink/read); close again defensively before touching the path.
    try:
        stderr_file.close()
    except Exception:  # noqa: BLE001 - already closed in finally
        pass
    stderr_text = ""
    try:
        if stderr_path.is_file():
            stderr_text = stderr_path.read_text(
                encoding="utf-8", errors="replace"
            )
    finally:
        stderr_path.unlink(missing_ok=True)
    if timed_out:
        raise CoreMediaError(
            f"melt timed out after {timeout:.1f}s",
            code="melt_timeout",
            command=preview,
            stderr_tail=_stderr_tail(stderr_text),
        )
    assert process is not None
    if process.returncode != 0:
        raise CoreMediaError(
            f"melt failed (exit {process.returncode}): {preview}"
            + (f"\n{_stderr_tail(stderr_text)}" if stderr_text else ""),
            code="melt_failed",
            command=preview,
            stderr_tail=_stderr_tail(stderr_text),
        )


def _fps_from_root(root: Any) -> tuple[int, int]:
    profile = root.find("profile")
    if profile is None:
        raise CoreMediaError(
            "Kdenlive profile missing",
            code="invalid_kdenlive_file",
        )
    try:
        fps_num = int(profile.get("frame_rate_num", "25"))
        fps_den = int(profile.get("frame_rate_den", "1"))
    except ValueError as exc:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        ) from exc
    if fps_num <= 0 or fps_den <= 0:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        )
    return fps_num, fps_den


def _profile_fps(project_path: Path) -> tuple[int, int]:
    try:
        root = ET.parse(project_path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise CoreMediaError(
            f"could not read Kdenlive profile: {exc}",
            code="invalid_kdenlive_file",
        ) from exc
    return _fps_from_root(root)


def _codec_properties(
    mode: Literal["preview", "final"],
    *,
    use_nvenc: bool,
) -> tuple[str, dict[str, str]]:
    if use_nvenc:
        probe = probe_nvenc()
        if probe.available:
            return "h264_nvenc", {
                "preset": "p1" if mode == "preview" else "p4",
                "cq": "28" if mode == "preview" else "19",
            }
    return "libx264", {
        "preset": "medium" if mode == "preview" else "slow",
        "crf": "20" if mode == "preview" else "14",
    }


def render_kdenlive_mp4(
    project_path: Path,
    output_path: Path,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    timeout: float = 900.0,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render a validated Kdenlive project to MP4 through melt."""
    project = Path(project_path).resolve()
    try:
        parsed_root = ET.parse(project).getroot()
    except (ET.ParseError, OSError) as exc:
        raise CoreMediaError(
            f"could not read Kdenlive project: {exc}",
            code="invalid_kdenlive_file",
        ) from exc
    validation = validate_kdenlive_file(
        project, parsed_root=parsed_root
    )
    if not validation["ok"]:
        raise CoreMediaError(
            "invalid Kdenlive project",
            code="invalid_kdenlive_file",
        )
    melt = find_melt()
    if melt is None:
        raise CoreMediaError(
            "melt executable not found; set VF_MELT_PATH or install Kdenlive",
            code="melt_not_found",
        )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    fps_num, fps_den = _fps_from_root(parsed_root)
    total_frames = int(validation["total_frames"])
    expected_duration = (
        total_frames * fps_den / fps_num if total_frames > 0 else 0.0
    )
    codec, codec_props = _codec_properties(mode, use_nvenc=use_nvenc)
    temporary = output.parent / f".tmp.{uuid4().hex}.mp4"
    command = [
        str(melt),
        str(project),
        "-consumer",
        f"avformat:{temporary}",
        "f=mp4",
        f"vcodec={codec}",
        "pix_fmt=yuv420p",
        "acodec=aac",
        f"ab={'128k' if mode == 'preview' else '192k'}",
        "terminate_on_pause=1",
        *[
            f"{key}={value}"
            for key, value in codec_props.items()
        ],
    ]
    environment = os.environ.copy()
    environment["PATH"] = (
        str(melt.parent)
        + os.pathsep
        + environment.get("PATH", "")
    )
    try:
        _run_melt(
            command,
            cwd=project.parent,
            timeout=timeout,
            env=environment,
        )
        probe = probe_media(temporary)
        tolerance = max(2.0 * fps_den / fps_num, 0.20)
        if total_frames > 0 and (
            abs(probe.duration_sec - expected_duration) > tolerance
        ):
            raise CoreMediaError(
                (
                    "rendered duration mismatch: "
                    f"{probe.duration_sec:.3f}s != "
                    f"{expected_duration:.3f}s"
                ),
                code="melt_duration_mismatch",
            )
        actual_path, warning = atomic_replace_with_lock_fallback(
            temporary,
            output,
            auto_suffix_if_locked=auto_suffix_if_locked,
        )
        return MeltRenderResult(
            project_path=str(project),
            output_path=str(actual_path),
            mode=mode,
            codec=codec,
            duration_sec=probe.duration_sec,
            total_frames=total_frames,
            nvenc=codec == "h264_nvenc",
            warning=warning,
        )
    finally:
        temporary.unlink(missing_ok=True)
````

## File: vf-core/src/vf_core/nvenc.py
````python
"""NVENC capability probing and encoder argument builders."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from .ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe


@dataclass(frozen=True)
class NvencProbe:
    available: bool
    encoder: str
    aq: bool
    reason: str


def _short_reason(error: BaseException, limit: int = 300) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


@lru_cache(maxsize=1)
def probe_nvenc() -> NvencProbe:
    ffmpeg = find_ffmpeg()
    base = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=256x144:d=0.2",
        "-frames:v",
        "2",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "h264_nvenc",
    ]
    try:
        run_ffmpeg_safe(
            base + ["-spatial-aq", "1", "-f", "null", "-"],
            timeout=30.0,
            stage="nvenc_probe",
        )
        return NvencProbe(
            available=True,
            encoder="h264_nvenc",
            aq=True,
            reason="NVENC available with spatial AQ",
        )
    except CoreMediaError as spatial_error:
        try:
            run_ffmpeg_safe(
                base + ["-f", "null", "-"],
                timeout=30.0,
                stage="nvenc_probe",
            )
            return NvencProbe(
                available=True,
                encoder="h264_nvenc",
                aq=False,
                reason="NVENC available without spatial AQ",
            )
        except CoreMediaError as plain_error:
            return NvencProbe(
                available=False,
                encoder="libx264",
                aq=False,
                reason=_short_reason(plain_error or spatial_error),
            )


def nvenc_args(
    probe: NvencProbe,
    *,
    quality: Literal["preview", "final"] = "final",
    preset: str = "",
    cq: int | None = None,
) -> list[str]:
    if probe.available:
        effective_cq = (
            cq
            if cq is not None
            else (23 if quality == "preview" else 16)
        )
        args = [
            "-c:v",
            "h264_nvenc",
            "-preset",
            preset or ("p5" if quality == "preview" else "p7"),
            "-cq",
            str(effective_cq),
            "-b:v",
            "0",
            "-pix_fmt",
            "yuv420p",
        ]
        if probe.aq:
            args.extend(["-spatial-aq", "1"])
        return args
    crf = (
        cq
        if cq is not None
        else (20 if quality == "preview" else 14)
    )
    return [
        "-c:v",
        "libx264",
        "-preset",
        "medium" if quality == "preview" else "slow",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
    ]
````

## File: vf-core/src/vf_core/profiles.py
````python
"""Channel profiles: per-channel editorial defaults for the studio."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import CaptionPosition, CaptionSize


class ChannelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str = ""
    theme: str = "default"
    caption_preset: str = "yt_bold_karaoke"
    caption_size: CaptionSize = "media"
    caption_position: CaptionPosition = "bottom"
    caption_mode: Literal[
        "smart", "first_seconds", "full", "ranges"
    ] = "smart"
    voice_polish: Literal["off", "clean", "broadcast"] = "clean"
    ducking_mode: Literal["standard", "tight_adaptive"] = (
        "tight_adaptive"
    )
    music_min_duration_sec: float = 60.0
    broll_min_duration_sec: float = 2.5
    broll_max_duration_sec: float = 5.5
    speaker_x_hint: float | None = None
    local_music_dir: str = ""
    local_sfx_dir: str = ""
    local_broll_dir: str = ""
    default_glossary: list[str] = Field(default_factory=list)
    smart_captions_per_min: float | None = None
    smart_captions_window_sec: float = 60.0
    captions_allow_over_broll: bool = False
    camera_fx_enabled: bool = True
    camera_fx_mode: Literal["semantic", "hybrid", "cadence"] = (
        "semantic"
    )
    camera_fx_styles: list[str] = Field(default_factory=list)
    broll_coverage_mode: Literal[
        "off", "sparse", "dense", "full_cover"
    ] = "sparse"
    broll_slots_per_45s: int = 2
    motion_graphics_enabled: bool = True
    music_enabled: bool = True
    sfx_enabled: bool = True
    hide_v1: bool = False

    @model_validator(mode="after")
    def _check_broll_bounds(self) -> ChannelProfile:
        if self.broll_min_duration_sec > self.broll_max_duration_sec:
            raise ValueError("invalid_broll_duration_bounds")
        return self


_AI_TECH_GLOSSARY = [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM",
]


_BUILTIN_PROFILES: dict[str, ChannelProfile] = {
    "default": ChannelProfile(name="default"),
    "bernardes_ai": ChannelProfile(
        name="bernardes_ai",
        description=(
            "Bernardes AI — tecnologia e manutenção com "
            "acabamento de canal"
        ),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_size="media",
        caption_position="bottom",
        voice_polish="broadcast",
        default_glossary=list(_AI_TECH_GLOSSARY),
    ),
    "canal_principal": ChannelProfile(
        name="canal_principal",
        description="Canal principal — vídeos longos de YouTube",
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_size="media",
        caption_position="bottom",
        voice_polish="clean",
        default_glossary=["Bernardes AI", *_AI_TECH_GLOSSARY],
    ),
    "paula_simples": ChannelProfile(
        name="paula_simples",
        description="Paula Simples — vídeos limpos só com voz e legendas contidas",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_mode="smart",
        smart_captions_per_min=2.5,
        captions_allow_over_broll=False,
        voice_polish="clean",
        music_enabled=False,
        sfx_enabled=False,
        broll_coverage_mode="off",
        motion_graphics_enabled=False,
        camera_fx_enabled=True,
        camera_fx_mode="hybrid",
        camera_fx_styles=[
            "zoom_in",
            "zoom_out",
            "drop_in",
            "drop_out",
            "drop_in_slow_zoom_out",
            "slow_zoom_in_drop_out",
        ],
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "paula_full": ChannelProfile(
        name="paula_full",
        description="Paula Full — vídeos completos com B-roll denso, música e legendas frequentes",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_mode="smart",
        smart_captions_per_min=4.0,
        captions_allow_over_broll=True,
        voice_polish="clean",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="dense",
        broll_slots_per_45s=3,
        broll_min_duration_sec=4.0,
        broll_max_duration_sec=8.0,
        motion_graphics_enabled=False,
        camera_fx_enabled=True,
        camera_fx_mode="hybrid",
        camera_fx_styles=[
            "zoom_in",
            "zoom_out",
            "drop_in",
            "drop_out",
            "drop_in_slow_zoom_out",
            "slow_zoom_in_drop_out",
        ],
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "dark_channel": ChannelProfile(
        name="dark_channel",
        description="Dark Channel — narração sem apresentador, B-roll em tela cheia",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_mode="smart",
        smart_captions_per_min=4.0,
        smart_captions_window_sec=45.0,
        captions_allow_over_broll=True,
        voice_polish="broadcast",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="full_cover",
        broll_min_duration_sec=4.0,
        broll_max_duration_sec=8.0,
        motion_graphics_enabled=False,
        camera_fx_enabled=False,
        caption_size="media",
        caption_position="bottom",
        hide_v1=True,
    ),
    "tech_demo": ChannelProfile(
        name="tech_demo",
        description="Tech Demo — demonstrações técnicas com gráficos de tela",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_mode="smart",
        smart_captions_per_min=2.5,
        captions_allow_over_broll=False,
        voice_polish="broadcast",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="sparse",
        broll_slots_per_45s=2,
        motion_graphics_enabled=True,
        camera_fx_enabled=True,
        camera_fx_mode="semantic",
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "news_rapido": ChannelProfile(
        name="news_rapido",
        description="News Rápido — notícias curtas em ritmo acelerado",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_mode="smart",
        smart_captions_per_min=3.5,
        captions_allow_over_broll=True,
        voice_polish="clean",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="sparse",
        broll_slots_per_45s=2,
        motion_graphics_enabled=True,
        camera_fx_enabled=True,
        camera_fx_mode="hybrid",
        camera_fx_styles=[
            "zoom_in",
            "zoom_out",
            "drop_in",
            "drop_out",
            "drop_in_slow_zoom_out",
            "slow_zoom_in_drop_out",
        ],
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "aula_limpa": ChannelProfile(
        name="aula_limpa",
        description="Aula Limpa — aulas diretas só com voz, sem distração visual",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_mode="smart",
        smart_captions_per_min=1.5,
        captions_allow_over_broll=False,
        voice_polish="broadcast",
        music_enabled=False,
        sfx_enabled=False,
        broll_coverage_mode="off",
        motion_graphics_enabled=True,
        camera_fx_enabled=True,
        camera_fx_mode="semantic",
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
}


def list_channel_profiles() -> list[ChannelProfile]:
    """Return the built-in channel profiles (default first)."""
    return list(_BUILTIN_PROFILES.values())


def _load_profile_file(path: Path) -> ChannelProfile:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError("invalid_channel_profile") from exc
    if not isinstance(payload, dict):
        raise ValueError("invalid_channel_profile")
    data: dict[str, Any] = dict(payload)
    data.setdefault("name", path.stem)
    return ChannelProfile.model_validate(data)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def load_channel_profile(
    name: str = "default",
    *,
    profile_path: Path | None = None,
    search_from: Path | None = None,
) -> ChannelProfile:
    """Load a channel profile by precedence.

    ``profile_path`` -> ``<search_from>/channel_profile.json`` ->
    ``<repo_root>/channels/<name>.json`` -> built-in preset.
    Unknown names raise ``ValueError("unknown_channel_profile")``.
    """
    wanted = str(name or "default").strip() or "default"
    if profile_path is not None:
        explicit = Path(profile_path).expanduser()
        if not explicit.is_absolute() and search_from is not None:
            base = Path(search_from).expanduser()
            if base.is_file():
                base = base.parent
            explicit = base / explicit
        return _load_profile_file(explicit)
    if search_from is not None:
        local = (
            Path(search_from).expanduser() / "channel_profile.json"
        )
        if local.is_file():
            return _load_profile_file(local)
        for parent in Path(search_from).expanduser().resolve().parents:
            candidate = parent / "channels" / f"{wanted}.json"
            if candidate.is_file():
                return _load_profile_file(candidate)
    repo_file = _repo_root() / "channels" / f"{wanted}.json"
    if repo_file.is_file():
        return _load_profile_file(repo_file)
    builtin = _BUILTIN_PROFILES.get(wanted)
    if builtin is None:
        raise ValueError("unknown_channel_profile")
    return builtin
````

## File: vf-core/src/vf_core/progress.py
````python
"""Proportional task timeouts and atomic heartbeat progress files."""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from .workspace import write_text_atomic


def compute_task_timeout(
    work_units: float,
    *,
    base_sec: float = 30.0,
    per_unit_sec: float = 1.0,
    max_sec: float = 300.0,
) -> float:
    """Deadline scaled by work size: ``min(max, base + units * per_unit)``."""
    return min(
        float(max_sec),
        float(base_sec) + max(0.0, float(work_units)) * float(per_unit_sec),
    )


class TaskProgress:
    """Heartbeat writer for long tasks (atomic ``progress.json``)."""

    def __init__(
        self,
        work_dir: Path,
        stage: str,
        total: int,
        *,
        filename: str = "progress.json",
    ) -> None:
        self.work_dir = Path(work_dir)
        self.stage = str(stage)
        self.total = max(0, int(total))
        self.filename = filename
        self._started = time.monotonic()
        self._lock = threading.Lock()
        self._last_write_error = ""
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def _write(self, current: int, message: str) -> None:
        # Serialized so concurrent ThreadPoolExecutor workers cannot
        # interleave temp files or corrupt the heartbeat JSON.
        with self._lock:
            self._write_locked(current, message)

    def _write_locked(self, current: int, message: str) -> None:
        current = max(0, int(current))
        percent = (
            round(current * 100.0 / self.total, 2)
            if self.total > 0
            else 100.0
        )
        payload = {
            "stage": self.stage,
            "current": current,
            "total": self.total,
            "percent": percent,
            "message": str(message),
            "updated_at_utc": datetime.now(UTC).isoformat(),
            "elapsed_sec": round(time.monotonic() - self._started, 3),
        }
        payload_text = (
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        )
        targets = [self.work_dir / self.filename]
        if self.filename == "progress.json":
            safe_stage = (
                re.sub(r"[^A-Za-z0-9_-]+", "_", self.stage).strip("_")
                or "stage"
            )
            stage_target = (
                self.work_dir / f"progress_{safe_stage}.json"
            )
            if stage_target != targets[0]:
                targets.append(stage_target)
        for target in targets:
            try:
                write_text_atomic(target, payload_text)
            except PermissionError as exc:
                # Heartbeat is best-effort: a transiently locked file
                # (antivirus/indexer) must not abort long renders.
                self._last_write_error = str(exc)
                continue
            self._last_write_error = ""

    def update(self, current: int, message: str = "") -> None:
        self._write(current, message)

    def done(self, message: str = "ok") -> None:
        self._write(self.total, message)
````

## File: vf-core/src/vf_core/qa_sheet.py
````python
"""Visual QA contact sheets rendered from real Kdenlive frames."""

from __future__ import annotations

import html
import json
import math
import os
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, UnidentifiedImageError

from .ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from .kdenlive import validate_kdenlive_file
from .melt import _run_melt, find_melt
from .workspace import resolve_project_root, uses_dados_layout


def _parse_project_timing(
    project: Path,
) -> tuple[Any, int, int, int]:
    """Single XML parse returning (root, fps_num, fps_den, total_frames)."""
    try:
        root = ET.parse(project).getroot()
    except (ET.ParseError, OSError) as exc:
        raise CoreMediaError(
            f"could not read Kdenlive profile: {exc}",
            code="invalid_kdenlive_file",
        ) from exc
    profile = root.find("profile")
    if profile is None:
        raise CoreMediaError(
            "Kdenlive profile missing",
            code="invalid_kdenlive_file",
        )
    try:
        fps_num = int(profile.get("frame_rate_num", "25"))
        fps_den = int(profile.get("frame_rate_den", "1"))
    except ValueError as exc:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        ) from exc
    if fps_num <= 0 or fps_den <= 0:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        )
    try:
        report = validate_kdenlive_file(project, parsed_root=root)
        total_frames = int(report.get("total_frames") or 0)
    except (OSError, ValueError):
        total_frames = 0
    return root, fps_num, fps_den, total_frames


def _sample_frame_indices(
    total_frames: int,
    count: int,
) -> list[int]:
    if total_frames <= 0 or count <= 0:
        return []
    count = min(count, total_frames)
    if count == 1:
        return [total_frames // 2]
    indices = {
        int(round(index * (total_frames - 1) / (count - 1)))
        for index in range(count)
    }
    return sorted(indices)


def _melt_env(melt: Path) -> dict[str, str]:
    environment = os.environ.copy()
    environment["PATH"] = (
        str(melt.parent) + os.pathsep + environment.get("PATH", "")
    )
    return environment


def _extract_frame_png(
    melt: Path,
    project: Path,
    frame: int,
    dest_png: Path,
    *,
    timeout_sec: float,
    cancel_event: threading.Event | None = None,
) -> bool:
    if cancel_event is not None and cancel_event.is_set():
        return False
    command = [
        str(melt),
        str(project),
        f"in={frame}",
        f"out={frame}",
        "-consumer",
        f"avformat:{dest_png}",
        "f=image2",
        "terminate_on_pause=1",
    ]
    try:
        _run_melt(
            command,
            cwd=project.parent,
            timeout=float(timeout_sec),
            env=_melt_env(melt),
        )
    except CoreMediaError as exc:
        if exc.code == "melt_timeout":
            raise
        return False
    return dest_png.is_file() and dest_png.stat().st_size > 0


def _fallback_frame_via_mkv(
    melt: Path,
    project: Path,
    frame: int,
    dest_png: Path,
    *,
    timeout_sec: float,
    fps: float,
    cancel_event: threading.Event | None = None,
) -> bool:
    if cancel_event is not None and cancel_event.is_set():
        return False
    with tempfile.TemporaryDirectory(prefix="vf_core_qa_mkv_") as raw:
        mkv_path = Path(raw) / "project.mkv"
        command = [
            str(melt),
            str(project),
            "-consumer",
            f"avformat:{mkv_path}",
            "f=matroska",
            "vcodec=libx264",
            "pix_fmt=yuv420p",
            "acodec=aac",
            "terminate_on_pause=1",
        ]
        _run_melt(
            command,
            cwd=project.parent,
            timeout=float(timeout_sec),
            env=_melt_env(melt),
        )
        if not mkv_path.is_file():
            return False
        timestamp = frame / fps if fps > 0 else 0.0
        ffmpeg = find_ffmpeg()
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-ss",
                f"{timestamp:.6f}",
                "-i",
                str(mkv_path),
                "-frames:v",
                "1",
                str(dest_png),
            ],
            timeout=float(timeout_sec),
            stage="vf_core_qa_fallback_frame",
        )
    return dest_png.is_file() and dest_png.stat().st_size > 0


def _qa_time_budget(
    frame_count: int,
    total_sec: float,
    timeout_sec: float,
) -> tuple[float, float]:
    """Adaptive budget: ``timeout_sec <= 0`` scales with work size."""
    count = max(1, int(frame_count))
    if timeout_sec is not None and float(timeout_sec) > 0:
        budget = float(timeout_sec)
        return budget, max(25.0, budget / count)
    budget = max(120.0, 20.0 * count + max(0.0, total_sec) * 0.05)
    return budget, max(25.0, budget / count)


def _load_job_payload(
    job_state_path: Path | str | None,
) -> dict[str, Any]:
    if not job_state_path:
        return {}
    try:
        payload = json.loads(
            Path(job_state_path).expanduser().read_text(
                encoding="utf-8-sig"
            )
        )
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _resolve_under(
    raw: str | Path, bases: Sequence[Path]
) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    candidates = [Path(base) / path for base in bases]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0] if candidates else path


def _format_cell_timestamp(timestamp_sec: float) -> str:
    total = max(0.0, float(timestamp_sec))
    minutes = int(total // 60)
    seconds = total % 60
    return f"{minutes:02d}:{seconds:04.1f}"


def _ass_time_to_sec(value: str) -> float | None:
    parts = value.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
    except ValueError:
        return None
    return hours * 3600.0 + minutes * 60.0 + seconds


def _caption_style_windows(
    ass_path: Path,
) -> dict[str, tuple[float, float]]:
    """First ``Dialogue`` window per ASS style in ``ass_path``."""
    try:
        lines = ass_path.read_text(
            encoding="utf-8-sig"
        ).splitlines()
    except (OSError, ValueError):
        return {}
    windows: dict[str, tuple[float, float]] = {}
    for line in lines:
        if not line.startswith("Dialogue:"):
            continue
        parts = line[len("Dialogue:"):].split(",", 3)
        if len(parts) < 4:
            continue
        style = parts[3].split(",", 1)[0].strip() or "Default"
        start = _ass_time_to_sec(parts[1])
        end = _ass_time_to_sec(parts[2])
        if start is None or end is None or end <= start:
            continue
        windows.setdefault(style, (start, end))
    return windows


def _directed_samples(
    job_state_path: Path | str,
    *,
    total_frames: int,
    fps: float,
    max_frames: int,
    motion_multiview: bool = False,
) -> list[tuple[int, str]]:
    """Sample frames at real broll/motion/camera_fx asset windows.

    Motion assets are guaranteed: every approved motion item is
    sampled once at ``start + min(1.8, max(0.3, span * 0.45))``
    (middle of its static readable state) before any other
    samples are distributed, up to a 24-frame cap. Caption styles
    present in the active ``.ass`` each get one sample (up to 6)
    right after motion, without dropping mandatory motion frames.
    """
    try:
        job_path = Path(job_state_path).expanduser().resolve()
        if not job_state_path or not job_path.is_file():
            return []
        job = json.loads(job_path.read_text(encoding="utf-8-sig"))
        raw_manifests = job.get("manifests") if isinstance(job, dict) else None
        if not isinstance(raw_manifests, dict):
            return []
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    project_root = resolve_project_root(job_path)
    total_sec = total_frames / fps if fps > 0 and total_frames > 0 else 0.0

    def _to_frame(ts: float) -> int:
        clamped = max(0.0, ts)
        if total_sec > 0:
            clamped = min(clamped, total_sec)
        frame = int(round(clamped * fps)) if fps > 0 else 0
        if total_frames > 0:
            frame = max(0, min(frame, total_frames - 1))
        return frame

    motion_by_frame: dict[int, str] = {}
    other_by_frame: dict[int, str] = {}
    ass_candidates: list[Path] = []

    def add_window(
        target: dict[int, str], start: float, end: float, label: str
    ) -> None:
        if end <= start:
            return
        span = end - start
        inset = min(0.3, span * 0.1)
        for ts in (
            start + inset,
            (start + end) / 2.0,
            max(start, end - inset),
        ):
            target.setdefault(_to_frame(ts), label)

    for stage, raw_path in raw_manifests.items():
        if not isinstance(raw_path, str) or not raw_path:
            continue
        manifest_path = _resolve_under(
            raw_path, [project_root, job_path.parent]
        )
        if not manifest_path.is_file():
            continue
        try:
            payload = json.loads(
                manifest_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        assets = payload.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                if asset.get("approved") is False:
                    continue
                kind = str(asset.get("kind") or "")
                if kind == "subtitle":
                    raw_asset_path = str(asset.get("path") or "")
                    if raw_asset_path:
                        candidate = _resolve_under(
                            raw_asset_path,
                            [project_root, job_path.parent],
                        )
                        ass_candidates.append(candidate)
                if stage not in {"broll", "motion"} and kind not in {
                    "video",
                    "image",
                    "card",
                }:
                    continue
                try:
                    start = float(asset.get("start_sec", 0.0))
                    end = float(asset.get("end_sec", 0.0))
                except (TypeError, ValueError):
                    continue
                if end <= start:
                    continue
                asset_id = str(asset.get("asset_id") or "asset")
                if stage == "motion":
                    span = end - start
                    stable_ts = start + min(
                        max(0.8, span * 0.50),
                        max(0.3, span - 0.50),
                    )
                    sample_stamps = [stable_ts]
                    if motion_multiview:
                        sample_stamps = [
                            start + 0.6,
                            stable_ts,
                            max(start + 0.6, end - 0.6),
                        ]
                    for ts in sample_stamps:
                        ts = min(max(ts, start), end)
                        motion_by_frame.setdefault(
                            _to_frame(ts), f"{asset_id} @{ts:.1f}s"
                        )
                else:
                    add_window(
                        other_by_frame, start, end, f"{stage}:{asset_id}"
                    )
        meta = payload.get("meta")
        camera_fx = meta.get("v1_camera_fx") if isinstance(meta, dict) else None
        if isinstance(camera_fx, list):
            for item in camera_fx:
                if not isinstance(item, dict):
                    continue
                try:
                    start = float(item.get("start_sec", 0.0))
                    end = float(item.get("end_sec", 0.0))
                except (TypeError, ValueError):
                    continue
                effect = str(item.get("effect") or "camera_fx")
                add_window(
                    other_by_frame, start, end, f"camera_fx:{effect}"
                )
    caption_samples: list[tuple[int, str]] = []
    ass_path = next(
        (candidate for candidate in ass_candidates if candidate.is_file()),
        None,
    )
    if ass_path is None and isinstance(job, dict):
        raw_kdenlive = str(job.get("kdenlive_path") or "")
        if raw_kdenlive:
            kdenlive_candidate = _resolve_under(
                raw_kdenlive, [project_root, job_path.parent]
            )
            ass_fallbacks = [
                Path(str(kdenlive_candidate) + ".ass"),
                kdenlive_candidate.with_suffix(".ass"),
                project_root
                / "_dados"
                / "legendas"
                / f"{kdenlive_candidate.stem}.ass",
                project_root
                / "_dados"
                / "legendas"
                / f"{kdenlive_candidate.name}.ass",
            ]
            ass_path = next(
                (
                    candidate
                    for candidate in ass_fallbacks
                    if candidate.is_file()
                ),
                None,
            )
    if ass_path is None:
        legendas_dir = project_root / "_dados" / "legendas"
        if legendas_dir.is_dir():
            ass_path = next(
                iter(sorted(legendas_dir.glob("*.ass"))), None
            )
    if ass_path is None:
        ass_path = next(
            iter(sorted(job_path.parent.glob("*.ass"))), None
        )
    if ass_path is not None and ass_path.is_file():
        for style, (start, end) in _caption_style_windows(
            ass_path
        ).items():
            if len(caption_samples) >= 6:
                break
            ts = (start + end) / 2.0
            caption_samples.append(
                (_to_frame(ts), f"caption {style} @{ts:.1f}s")
            )
    motion_ordered = sorted(motion_by_frame.items())
    other_ordered = sorted(other_by_frame.items())
    if not motion_ordered and not other_ordered and not caption_samples:
        return []
    cap = max(0, int(max_frames))
    effective_cap = max(cap, min(24, len(motion_ordered)))
    if motion_ordered and len(motion_ordered) + len(other_ordered) <= 24:
        effective_cap = max(effective_cap, min(24, len(motion_ordered) + len(other_ordered)))
    caption_chosen: list[tuple[int, str]] = []
    if caption_samples and len(motion_ordered) < 24:
        caption_chosen = sorted(caption_samples)[:6]
        effective_cap = max(
            effective_cap,
            min(24, len(motion_ordered) + len(caption_chosen)),
        )
    if effective_cap <= 0:
        return motion_ordered
    if len(motion_ordered) >= effective_cap:
        picked = motion_ordered
        if len(picked) > effective_cap:
            if effective_cap == 1:
                picked = [picked[len(picked) // 2]]
            else:
                idxs = {
                    int(round(i * (len(picked) - 1) / (effective_cap - 1)))
                    for i in range(effective_cap)
                }
                picked = [
                    picked[i] for i in range(len(picked)) if i in idxs
                ]
        return sorted(picked)
    remaining = (
        effective_cap - len(motion_ordered) - len(caption_chosen)
    )
    chosen_other: list[tuple[int, str]] = []
    if remaining > 0 and other_ordered:
        if len(other_ordered) <= remaining:
            chosen_other = other_ordered
        elif remaining == 1:
            chosen_other = [other_ordered[len(other_ordered) // 2]]
        else:
            idxs = {
                int(round(i * (len(other_ordered) - 1) / (remaining - 1)))
                for i in range(remaining)
            }
            chosen_other = [
                other_ordered[i]
                for i in range(len(other_ordered))
                if i in idxs
            ]
    return sorted(motion_ordered + caption_chosen + chosen_other)



def generate_qa_contact_sheet(
    kdenlive_path: Path,
    output_dir: Path,
    *,
    timestamps_sec: Sequence[float] | None = None,
    max_frames: int = 8,
    timeout_sec: float = 0.0,
    job_state_path: Path | str | None = None,
    min_frames: int = 6,
    motion_multiview: bool = False,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """Extract real frames via melt and build a contact-sheet grid."""
    project = Path(kdenlive_path).expanduser().resolve()
    output = Path(output_dir).expanduser()
    melt = find_melt()
    if melt is None:
        return {"ok": False, "error_code": "melt_not_found"}
    if not project.is_file():
        return {
            "ok": False,
            "error_code": "invalid_kdenlive_file",
            "message": f"project not found: {project}",
        }
    try:
        _root, fps_num, fps_den, total_frames = _parse_project_timing(
            project
        )
    except CoreMediaError as exc:
        return {
            "ok": False,
            "error_code": exc.code,
            "message": str(exc),
        }
    fps = fps_num / fps_den if fps_den else 30.0
    _profile_el = _root.find("profile")
    _canvas_w = (
        int(_profile_el.get("width") or 0)
        if _profile_el is not None
        else 0
    )
    _canvas_h = (
        int(_profile_el.get("height") or 0)
        if _profile_el is not None
        else 0
    )
    _is_portrait = _canvas_h > _canvas_w > 0
    labelled: list[tuple[int, str]]
    if timestamps_sec is not None:
        frame_indices = [
            int(round(float(ts) * fps)) for ts in timestamps_sec
        ]
        if total_frames > 0:
            frame_indices = [
                max(0, min(frame, total_frames - 1))
                for frame in frame_indices
            ]
        labelled = [(frame, f"frame {frame}") for frame in frame_indices]
    elif job_state_path:
        labelled = _directed_samples(
            job_state_path,
            total_frames=total_frames,
            fps=fps,
            max_frames=int(max_frames),
            motion_multiview=motion_multiview,
        )
        if not labelled:
            labelled = [
                (frame, "uniform")
                for frame in _sample_frame_indices(
                    total_frames,
                    max(1, int(max_frames)),
                )
            ]
    else:
        labelled = [
            (frame, "uniform")
            for frame in _sample_frame_indices(
                total_frames,
                max(1, int(max_frames)),
            )
        ]
    if timestamps_sec is None and total_frames > 0:
        target_frames = min(
            max(0, int(min_frames)), max(1, int(total_frames))
        )
        _total_sec_now = total_frames / fps if fps > 0 else 0.0
        _first_third_only = bool(
            _is_portrait
            and labelled
            and _total_sec_now > 0
            and max(frame for frame, _l in labelled) / fps
            < _total_sec_now / 3.0
        )
        if _first_third_only:
            _existing_frames = {frame for frame, _l in labelled}
            for _frac in (0.08, 0.24, 0.42, 0.58, 0.76, 0.92):
                _ts = _frac * _total_sec_now
                _frame = max(
                    0,
                    min(
                        int(round(_ts * fps)),
                        total_frames - 1,
                    ),
                )
                if _frame not in _existing_frames:
                    _existing_frames.add(_frame)
                    labelled.append((_frame, f"t={_ts:.1f}s"))
            labelled.sort(key=lambda item: item[0])
        if len(labelled) < target_frames:
            total_sec_now = total_frames / fps if fps > 0 else 0.0
            existing = {frame for frame, _label in labelled}
            needed = target_frames - len(labelled)
            span_count = max(needed * 3, needed)
            for slot in range(span_count):
                if len(labelled) >= target_frames:
                    break
                fraction = (
                    0.08 + 0.84 * (slot / max(1, span_count - 1))
                    if span_count > 1
                    else 0.5
                )
                ts = fraction * total_sec_now
                frame = int(round(ts * fps))
                frame = max(0, min(frame, total_frames - 1))
                if frame in existing:
                    continue
                existing.add(frame)
                labelled.append((frame, f"t={ts:.1f}s"))
            labelled.sort(key=lambda item: item[0])
    frame_indices = [frame for frame, _label in labelled]
    if not frame_indices:
        return {
            "ok": False,
            "error_code": "qa_sheet_no_frames",
            "message": "no frames available for QA sheet",
        }
    total_sec = total_frames / fps if fps > 0 else 0.0
    budget_sec, per_frame_timeout = _qa_time_budget(
        len(frame_indices),
        total_sec,
        float(timeout_sec),
    )
    output.mkdir(parents=True, exist_ok=True)
    job_payload = _load_job_payload(job_state_path)
    reports_dir = (
        output / "_dados" / "relatorios"
        if uses_dados_layout(output, job_payload)
        else output
    )
    extracted: list[tuple[int, Path, str]] = []
    deadline = time.monotonic() + budget_sec
    cancel_event = threading.Event()

    def _extract_one(
        position: int,
        frame: int,
        label: str,
        frames_dir: Path,
    ) -> tuple[int, Path, str, str, BaseException | None]:
        if cancel_event.is_set() or time.monotonic() > deadline:
            cancel_event.set()
            return position, frame, label, "timeout", None
        dest_png = frames_dir / f"frame{position:03d}.png"
        try:
            ok = _extract_frame_png(
                melt,
                project,
                frame,
                dest_png,
                timeout_sec=per_frame_timeout,
                cancel_event=cancel_event,
            )
            if not ok:
                ok = _fallback_frame_via_mkv(
                    melt,
                    project,
                    frame,
                    dest_png,
                    timeout_sec=per_frame_timeout,
                    fps=fps,
                    cancel_event=cancel_event,
                )
        except CoreMediaError as exc:
            cancel_event.set()
            kind = "timeout" if exc.code == "melt_timeout" else "error"
            return position, frame, label, kind, exc
        if not ok:
            cancel_event.set()
            return position, frame, label, "failed", None
        try:
            with Image.open(dest_png) as image:
                image.load()
                retained = frames_dir / f"keep{position:03d}.png"
                image.convert("RGB").save(retained, format="PNG")
        except OSError:
            cancel_event.set()
            return position, frame, label, "invalid", None
        return position, frame, label, "ok", retained  # type: ignore[return-value]

    try:
        with tempfile.TemporaryDirectory(
            prefix="vf_core_qa_frames_"
        ) as raw:
            frames_dir = Path(raw)
            if max_workers is None:
                workers = max(1, min(3, len(labelled)))
            else:
                workers = max(1, min(int(max_workers), len(labelled)))
            results: dict[int, tuple[int, Path, str, str, Any]] = {}
            if workers == 1:
                for position, (frame, label) in enumerate(labelled):
                    outcome = _extract_one(
                        position, frame, label, frames_dir
                    )
                    results[position] = outcome
                    if outcome[3] != "ok":
                        break
            else:
                with ThreadPoolExecutor(
                    max_workers=workers
                ) as executor:
                    futures = {
                        executor.submit(
                            _extract_one,
                            position,
                            frame,
                            label,
                            frames_dir,
                        ): position
                        for position, (frame, label) in enumerate(
                            labelled
                        )
                    }
                    for future in as_completed(futures):
                        outcome = future.result()
                        results[outcome[0]] = outcome
                        if outcome[3] != "ok":
                            cancel_event.set()
            for position in range(len(labelled)):
                outcome = results.get(position)
                if outcome is None:
                    if cancel_event.is_set() or (
                        time.monotonic() > deadline
                    ):
                        return {
                            "ok": False,
                            "error_code": "qa_sheet_timeout",
                            "message": "qa sheet extraction timed out",
                        }
                    continue
                _pos, frame, label, kind, payload = outcome
                if kind == "timeout":
                    message = (
                        str(payload)
                        if isinstance(payload, BaseException)
                        else "qa sheet extraction timed out"
                    )
                    return {
                        "ok": False,
                        "error_code": "qa_sheet_timeout",
                        "message": message,
                    }
                if kind == "error" and isinstance(
                    payload, CoreMediaError
                ):
                    return {
                        "ok": False,
                        "error_code": payload.code,
                        "message": str(payload),
                    }
                if kind == "failed":
                    return {
                        "ok": False,
                        "error_code": "qa_sheet_frame_failed",
                        "message": f"frame {frame} extraction failed",
                        "frame": frame,
                    }
                if kind == "invalid":
                    return {
                        "ok": False,
                        "error_code": "qa_sheet_frame_failed",
                        "message": f"frame {frame} is not a valid PNG",
                        "frame": frame,
                    }
                extracted.append((frame, payload, label))
            sheet_path = _build_contact_sheet(
                extracted,
                fps=fps,
                output_dir=reports_dir,
            )
    except CoreMediaError as exc:
        if exc.code == "melt_timeout":
            return {
                "ok": False,
                "error_code": "qa_sheet_timeout",
                "message": str(exc),
            }
        return {
            "ok": False,
            "error_code": exc.code,
            "message": str(exc),
        }
    report_path = _write_qa_report(
        reports_dir,
        sheet_path,
        extracted_frames=[
            frame for frame, _path, _label in extracted
        ],
        fps=fps,
        labels=[label for _frame, _path, label in extracted],
    )
    return {
        "ok": True,
        "qa_sheet_path": str(sheet_path.resolve()),
        "qa_report_path": str(report_path.resolve()),
        "frame_count": len(extracted),
        "timestamps_sec": [
            round(frame / fps, 3) if fps > 0 else 0.0
            for frame, _path, _label in extracted
        ],
        "frames": [frame for frame, _path, _label in extracted],
        "labels": [label for _frame, _path, label in extracted],
        "budget_sec": budget_sec,
        "per_frame_timeout_sec": per_frame_timeout,
        "max_workers": workers,
    }


def _build_contact_sheet(
    extracted: list[tuple[int, Path, str]],
    *,
    fps: float,
    output_dir: Path,
) -> Path:
    cell_width = 480
    with Image.open(extracted[0][1]) as first:
        first_w, first_h = first.size
    scale = cell_width / max(1, first_w)
    cell_height = max(1, int(round(first_h * scale)))
    columns = max(1, int(math.ceil(math.sqrt(len(extracted)))))
    rows = int(math.ceil(len(extracted) / columns))
    sheet = Image.new(
        "RGB",
        (columns * cell_width, rows * (cell_height + 28)),
        color=(24, 24, 24),
    )
    draw = ImageDraw.Draw(sheet)
    for position, (frame, frame_path, label) in enumerate(extracted):
        column = position % columns
        row = position // columns
        x0 = column * cell_width
        y0 = row * (cell_height + 28)
        with Image.open(frame_path) as image:
            cell = image.convert("RGB").resize(
                (cell_width, cell_height), Image.LANCZOS
            )
        sheet.paste(cell, (x0, y0 + 28))
        timestamp = frame / fps if fps > 0 else 0.0
        draw.rectangle([x0, y0, x0 + cell_width, y0 + 28], fill=(0, 0, 0))
        draw.text(
            (x0 + 8, y0 + 6),
            f"{_format_cell_timestamp(timestamp)} | {label}",
            fill=(255, 255, 255),
        )
    sheet_path = output_dir / "qa_contact_sheet.png"
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path, format="PNG")
    return sheet_path


def _write_qa_report(
    output_dir: Path,
    sheet_path: Path,
    *,
    extracted_frames: list[int],
    fps: float,
    labels: list[str] | None = None,
) -> Path:
    safe_labels = list(labels or [])
    rows = "".join(
        "<tr>"
        f"<td>{frame}</td>"
        f"<td>{frame / fps if fps > 0 else 0.0:.3f}</td>"
        f"<td>{html.escape(safe_labels[i]) if i < len(safe_labels) else ''}</td>"
        "</tr>"
        for i, frame in enumerate(extracted_frames)
    )
    document = (
        "<!doctype html>\n<html lang=\"pt-BR\"><head>"
        "<meta charset=\"utf-8\">"
        "<title>VF Core — QA Visual</title></head><body>"
        "<h1>QA Visual</h1>"
        f"<p>Folha: {html.escape(sheet_path.name)}</p>"
        "<table><thead><tr><th>Frame</th><th>Segundos</th><th>Rótulo</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        "</body></html>\n"
    )
    report_path = output_dir / "qa_report.html"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(document, encoding="utf-8")
    return report_path


def _laplacian_variance(gray: Any) -> float:
    """Sharpness score without OpenCV (pure numpy Laplacian)."""
    import numpy as _np

    arr = _np.asarray(gray, dtype=_np.float64)
    if arr.size < 9:
        return 0.0
    lap = (
        -4.0 * arr[1:-1, 1:-1]
        + arr[:-2, 1:-1]
        + arr[2:, 1:-1]
        + arr[1:-1, :-2]
        + arr[1:-1, 2:]
    )
    return float(lap.var())


@lru_cache(maxsize=1)
def _load_face_cascade() -> Any | None:
    """Haar face cascade loaded once (None without OpenCV)."""
    try:
        import cv2 as _cv2  # noqa: PLC0415 - optional accel
    except ImportError:
        return None
    cascade = _cv2.CascadeClassifier(
        str(
            Path(_cv2.data.haarcascades)
            / "haarcascade_frontalface_default.xml"
        )
    )
    if cascade.empty():
        return None
    return cascade


def _thumbnail_score(image: Image.Image) -> float:
    import numpy as _np

    gray = image.convert("L")
    sharpness = _laplacian_variance(_np.asarray(gray))
    mean = float(_np.asarray(gray, dtype=_np.float64).mean())
    # Balanced exposure: full credit inside [40, 215], linear decay.
    if 40.0 <= mean <= 215.0:
        exposure = 1.0
    elif mean < 40.0:
        exposure = max(0.0, mean / 40.0)
    else:
        exposure = max(0.0, (255.0 - mean) / 40.0)
    score = float(_np.log1p(sharpness)) * (0.35 + 0.65 * exposure)
    try:
        cascade = _load_face_cascade()
        if cascade is not None:
            faces = cascade.detectMultiScale(
                _np.asarray(gray), scaleFactor=1.1, minNeighbors=5
            )
            if len(faces):
                score += 2.0
    except Exception:  # noqa: BLE001 - face term is optional
        pass
    return float(score)


def _grab_frame_png(
    source: Path,
    at_sec: float,
    dest_png: Path,
    *,
    timeout_sec: float = 60.0,
) -> bool:
    ffmpeg = find_ffmpeg()
    try:
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-ss",
                f"{max(0.0, float(at_sec)):.6f}",
                "-i",
                str(source),
                "-frames:v",
                "1",
                str(dest_png),
            ],
            timeout=float(timeout_sec),
            stage="vf_core_thumbnail_frame",
        )
    except CoreMediaError:
        return False
    return dest_png.is_file() and dest_png.stat().st_size > 0


def _cover_1920x1080(image: Image.Image) -> Image.Image:
    target_ratio = 16.0 / 9.0
    width, height = image.size
    ratio = width / max(1, height)
    if ratio > target_ratio:
        new_width = int(height * target_ratio)
        left = (width - new_width) // 2
        cropped = image.crop(
            (left, 0, left + new_width, height)
        )
    else:
        new_height = int(width / target_ratio)
        top = (height - new_height) // 2
        cropped = image.crop((0, top, width, top + new_height))
    return cropped.resize(
        (1920, 1080), Image.LANCZOS
    )


def extract_thumbnail_candidates(
    video_or_kdenlive_path: Path,
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
    count: int = 5,
) -> dict[str, Any]:
    """Extract scored 1920x1080 thumbnail candidates from a video.

    Samples candidate frames (skipping B-roll/motion/screen windows
    from the job bus when available), scores sharpness + balanced
    exposure (+ frontal face when OpenCV exists), and writes the
    top ``count`` PNGs plus a contact sheet. Never writes MP4.
    """
    source = Path(video_or_kdenlive_path).expanduser().resolve()
    output = Path(output_dir).expanduser()
    if not source.is_file():
        return {
            "ok": False,
            "error_code": "thumbnail_source_not_found",
            "thumbnails": [],
            "sheet_path": "",
        }
    if source.suffix.casefold() == ".kdenlive":
        return _extract_thumbnails_from_project(
            source,
            output,
            count=int(count),
            job_state_path=job_state_path,
        )
    count = max(1, int(count))
    try:
        probe = probe_media(source)
    except CoreMediaError as exc:
        return {
            "ok": False,
            "error_code": exc.code,
            "thumbnails": [],
            "sheet_path": "",
        }
    duration = float(probe.duration_sec)
    if duration <= 0:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    blocked: list[tuple[float, float]] = []
    if job_state_path is not None:
        try:
            from .timeline_occupancy import load_timeline_occupancy

            occupancy = load_timeline_occupancy(
                Path(job_state_path).expanduser()
            )
            blocked = occupancy.intervals(
                tracks=("V2", "V3", "screen_recording")  # type: ignore[arg-type]
            )
        except Exception:  # noqa: BLE001 - blocking is best-effort
            blocked = []
    sample_total = min(count * 4, max(count, int(duration)))
    if duration < 2.0:
        sample_total = count
    stamps: list[float] = []
    for index in range(sample_total):
        at = duration * (index + 0.5) / sample_total
        if any(start <= at < end for start, end in blocked):
            continue
        stamps.append(round(float(at), 3))
    if not stamps:
        stamps = [
            round(duration * (i + 0.5) / sample_total, 3)
            for i in range(sample_total)
        ]
    thumbs_dir = (
        output / "_dados" / "relatorios" / "thumbnails"
        if uses_dados_layout(
            output, _load_job_payload(job_state_path)
        )
        else output / "thumbnails"
    )
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    scored: list[tuple[float, float, Path]] = []
    with tempfile.TemporaryDirectory(
        prefix="vf_core_thumbs_"
    ) as raw:
        raw_dir = Path(raw)
        for index, at in enumerate(stamps):
            probe_png = raw_dir / f"cand{index:03d}.png"
            if not _grab_frame_png(source, at, probe_png):
                continue
            try:
                with Image.open(probe_png) as image:
                    score = _thumbnail_score(image)
            except (OSError, UnidentifiedImageError):
                continue
            scored.append((score, at, probe_png))
        if not scored:
            return {
                "ok": False,
                "error_code": "thumbnail_no_frames",
                "thumbnails": [],
                "sheet_path": "",
            }
        scored.sort(key=lambda item: (-item[0], item[1]))
        winners: list[tuple[float, Path]] = []
        for _score, at, probe_png in scored:
            if any(abs(at - chosen_at) < 1.0 for chosen_at, _ in winners):
                continue
            winners.append((at, probe_png))
            if len(winners) >= count:
                break
        winners.sort(key=lambda item: item[0])
        written: list[Path] = []
        for position, (_at, probe_png) in enumerate(winners, start=1):
            dest = thumbs_dir / f"thumb_{position:02d}.png"
            try:
                with Image.open(probe_png) as image:
                    converted = _cover_1920x1080(
                        image.convert("RGB")
                    )
                    converted.save(dest, format="PNG")
            except (OSError, UnidentifiedImageError):
                continue
            written.append(dest)
    if not written:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    sheet = _write_thumbnail_sheet(written, thumbs_dir)
    return {
        "ok": True,
        "thumbnails": [str(path.resolve()) for path in written],
        "sheet_path": str(sheet.resolve()),
    }


def _write_thumbnail_sheet(
    thumbs: list[Path],
    thumbs_dir: Path,
) -> Path:
    cols = 2
    cell_w, cell_h = 480, 270
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new(
        "RGB", (cols * cell_w, rows * cell_h), (15, 23, 42)
    )
    for index, thumb in enumerate(thumbs):
        try:
            with Image.open(thumb) as image:
                resized = image.convert("RGB").resize(
                    (cell_w, cell_h), Image.LANCZOS
                )
        except (OSError, UnidentifiedImageError):
            continue
        x = (index % cols) * cell_w
        y = (index // cols) * cell_h
        sheet.paste(resized, (x, y))
    dest = thumbs_dir / "thumbnails_sheet.png"
    sheet.save(dest, format="PNG")
    return dest


def _extract_thumbnails_from_project(
    project: Path,
    output: Path,
    *,
    count: int,
    job_state_path: Path | None = None,
) -> dict[str, Any]:
    """Kdenlive variant: grab melt frames, then score like video."""
    melt = find_melt()
    if melt is None:
        return {
            "ok": False,
            "error_code": "melt_not_found",
            "thumbnails": [],
            "sheet_path": "",
        }
    try:
        _root, fps_num, fps_den, total_frames = _parse_project_timing(
            project
        )
    except CoreMediaError as exc:
        return {
            "ok": False,
            "error_code": exc.code,
            "thumbnails": [],
            "sheet_path": "",
        }
    fps = fps_num / fps_den if fps_den else 30.0
    frames = _sample_frame_indices(
        total_frames, max(1, count * 4)
    )
    if job_state_path is not None and frames:
        try:
            from .timeline_occupancy import load_timeline_occupancy

            occupancy = load_timeline_occupancy(
                Path(job_state_path).expanduser()
            )
            blocked = occupancy.intervals(
                tracks=("V2", "V3", "screen_recording")  # type: ignore[arg-type]
            )
        except Exception:  # noqa: BLE001 - blocking is best-effort
            blocked = []
        if blocked:
            free_frames = [
                frame
                for frame in frames
                if not any(
                    start <= frame / fps < end
                    for start, end in blocked
                )
            ]
            if free_frames:
                frames = free_frames
    if not frames:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    thumbs_dir = (
        output / "_dados" / "relatorios" / "thumbnails"
        if uses_dados_layout(
            output, _load_job_payload(job_state_path)
        )
        else output / "thumbnails"
    )
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    scored: list[tuple[float, int, Path]] = []
    with tempfile.TemporaryDirectory(
        prefix="vf_core_thumbs_proj_"
    ) as raw:
        raw_dir = Path(raw)
        for index, frame in enumerate(frames):
            probe_png = raw_dir / f"cand{index:03d}.png"
            ok = _extract_frame_png(
                melt, project, int(frame), probe_png, timeout_sec=60.0
            )
            if not ok:
                ok = _fallback_frame_via_mkv(
                    melt,
                    project,
                    int(frame),
                    probe_png,
                    timeout_sec=60.0,
                    fps=fps,
                )
            if not ok:
                continue
            try:
                with Image.open(probe_png) as image:
                    score = _thumbnail_score(image)
            except (OSError, UnidentifiedImageError):
                continue
            scored.append((score, int(frame), probe_png))
        if not scored:
            return {
                "ok": False,
                "error_code": "thumbnail_no_frames",
                "thumbnails": [],
                "sheet_path": "",
            }
        scored.sort(key=lambda item: (-item[0], item[1]))
        picked = scored[: max(1, int(count))]
        picked.sort(key=lambda item: item[1])
        written: list[Path] = []
        for position, (_score, _frame, probe_png) in enumerate(
            picked, start=1
        ):
            dest = thumbs_dir / f"thumb_{position:02d}.png"
            try:
                with Image.open(probe_png) as image:
                    converted = _cover_1920x1080(
                        image.convert("RGB")
                    )
                    converted.save(dest, format="PNG")
            except (OSError, UnidentifiedImageError):
                continue
            written.append(dest)
    if not written:
        return {
            "ok": False,
            "error_code": "thumbnail_no_frames",
            "thumbnails": [],
            "sheet_path": "",
        }
    sheet = _write_thumbnail_sheet(written, thumbs_dir)
    return {
        "ok": True,
        "thumbnails": [str(path.resolve()) for path in written],
        "sheet_path": str(sheet.resolve()),
    }
````

## File: vf-core/src/vf_core/review.py
````python
"""Static HTML review and transcript-sync check pages."""

from __future__ import annotations

import html
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .contracts import EditedTranscript, ReviewItem, read_json_model


def _format_clock(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _asset_uri(path: Path, base_dir: Path) -> str:
    resolved = path.resolve()
    base = base_dir.resolve()
    try:
        relative = os.path.relpath(resolved, base)
    except ValueError:
        return resolved.as_uri()
    return Path(relative).as_posix()


def _validated_items(
    project_dir: Path,
    items: Sequence[ReviewItem | dict[str, Any]],
) -> list[tuple[ReviewItem, Path]]:
    validated: list[tuple[ReviewItem, Path]] = []
    for raw in items:
        item = ReviewItem.model_validate(raw)
        local = Path(item.local_path)
        if not local.is_absolute():
            local = project_dir / local
        if not local.is_file():
            raise FileNotFoundError(f"asset_missing: {local}")
        validated.append((item, local.resolve()))
    return validated


def _asset_markup(
    item: ReviewItem,
    local_path: Path,
    uri_base: Path,
) -> str:
    uri = html.escape(_asset_uri(local_path, uri_base), quote=True)
    if item.kind == "video":
        return (
            '<video class="asset" controls muted preload="metadata" '
            f'src="{uri}"></video>'
        )
    if item.kind == "audio":
        return (
            '<audio class="asset" controls preload="metadata" '
            f'src="{uri}"></audio>'
        )
    if item.kind == "image":
        return (
            '<img class="asset" loading="lazy" '
            f'alt="{html.escape(item.title or item.asset_id, quote=True)}" '
            f'src="{uri}">'
        )
    return (
        '<div class="asset card">'
        f"{html.escape(item.title or item.asset_id)}"
        "</div>"
    )


def _find_span(text: str, needle: str) -> tuple[int, int] | None:
    """Locate ``needle`` in ``text`` (exact, then case-insensitive)."""
    if not needle:
        return None
    start = text.find(needle)
    if start >= 0:
        return start, start + len(needle)
    lowered = text.casefold().find(needle.casefold())
    if lowered < 0:
        return None
    return lowered, lowered + len(needle)


def _mark_highlight(text: str, needle: str) -> tuple[str, bool]:
    span = _find_span(text, needle)
    if span is None:
        return html.escape(text), False
    start, end = span
    return (
        html.escape(text[:start])
        + '<mark class="anchor-word">'
        + html.escape(text[start:end])
        + "</mark>"
        + html.escape(text[end:]),
        True,
    )


def _context_markup(item: ReviewItem) -> str:
    """Spoken context with covered span and anchor word highlighted."""
    base_text = item.spoken_context or item.covered_text
    anchor = item.anchor_word
    highlighted = False
    inner = ""
    if base_text:
        covered = item.covered_text
        if covered and covered in base_text:
            start = base_text.index(covered)
            before = base_text[:start]
            after = base_text[start + len(covered):]
            if anchor and _find_span(covered, anchor) is not None:
                covered_html, highlighted = _mark_highlight(
                    covered, anchor
                )
            else:
                covered_html = html.escape(covered)
            inner = (
                html.escape(before)
                + f'<span class="covered-text">{covered_html}</span>'
                + html.escape(after)
            )
        elif anchor and _find_span(base_text, anchor) is not None:
            inner, highlighted = _mark_highlight(base_text, anchor)
        else:
            inner = html.escape(base_text)
    extras = ""
    if item.anchor_word_sec is not None:
        extras += (
            ' <span class="anchor-timecode">['
            f"{_format_clock(item.anchor_word_sec)}]</span>"
        )
    if anchor and not highlighted:
        extras += (
            f' <span class="anchor-badge">{html.escape(anchor)}</span>'
        )
    if not inner and not extras:
        return ""
    return f'<p class="context">{inner}{extras}</p>'


def _alternatives_markup(
    item: ReviewItem,
    asset_id: str,
    project_dir: Path,
    uri_base: Path,
) -> str:
    if not item.alternatives:
        return ""
    options = '<option value="" selected>Original</option>'
    usable = 0
    for alternative in item.alternatives:
        if not isinstance(alternative, dict):
            continue
        raw_path = str(
            alternative.get("local_path") or alternative.get("path") or ""
        )
        candidate_id = str(
            alternative.get("candidate_id") or alternative.get("id") or ""
        )
        if not raw_path and not candidate_id:
            continue
        label = str(
            alternative.get("title")
            or alternative.get("creator")
            or candidate_id
            or raw_path
        )
        uri = ""
        if raw_path:
            alt_path = Path(raw_path)
            if not alt_path.is_absolute():
                alt_path = project_dir / alt_path
            uri = _asset_uri(alt_path, uri_base)
        options += (
            f'<option value="{html.escape(uri, quote=True)}" '
            f'data-candidate-id="{html.escape(candidate_id, quote=True)}" '
            f'data-local-path="{html.escape(raw_path, quote=True)}">'
            f"{html.escape(label)}</option>"
        )
        usable += 1
    if usable == 0:
        return ""
    return (
        '<div class="alternatives"><label>Alternativa '
        f'<select class="alternative-picker" '
        f'data-asset-id="{asset_id}">{options}</select>'
        "</label></div>"
    )


def build_review_html(
    project_dir: Path,
    items: Sequence[ReviewItem | dict[str, Any]],
    *,
    output_name: str = "review.html",
    title: str = "VF Studio — Revisão de Assets",
) -> Path:
    base = Path(project_dir).resolve()
    output = base / output_name
    uri_base = output.parent
    validated = _validated_items(base, items)
    cards: list[str] = []
    for slot_position, (item, local_path) in enumerate(validated):
        clock = (
            f"[{_format_clock(item.start_sec)}–"
            f"{_format_clock(item.end_sec)}]"
        )
        context = _context_markup(item)
        license_label = " ".join(
            value
            for value in (item.license, item.license_version)
            if value
        ).strip()
        metadata = " · ".join(
            value
            for value in (item.creator, license_label, item.provider)
            if value
        )
        source_link = ""
        if item.source_url:
            source_href = html.escape(item.source_url, quote=True)
            source_link = (
                '<p class="source"><a href="'
                f'{source_href}" target="_blank" rel="noopener">'
                f"{html.escape(item.source_url)}</a></p>"
            )
        asset_id = html.escape(item.asset_id, quote=True)
        slot_index = (
            item.slot_index if item.slot_index >= 0 else slot_position
        )
        timecode = (
            f"{_format_clock(item.start_sec)} \u2192 "
            f"{_format_clock(item.end_sec)}"
        )
        motion_badge = (
            f'<span class="motion-badge">{html.escape(item.motion)}</span>'
            if item.motion
            else ""
        )
        motion_options = ""
        for motion_value in (
            "zoom_in",
            "zoom_out",
            "pan_left",
            "pan_right",
            "static",
        ):
            selected = (
                " selected"
                if (item.motion or "zoom_in") == motion_value
                else ""
            )
            motion_options += (
                f'<option value="{motion_value}"{selected}>'
                f"{motion_value}</option>"
            )
        motion_select = (
            '<select class="motion-select" '
            f'data-asset-id="{asset_id}">{motion_options}</select>'
        )
        candidate_id = html.escape(item.candidate_id, quote=True)
        local_path_attr = html.escape(item.local_path, quote=True)
        alternatives = _alternatives_markup(
            item, asset_id, base, uri_base
        )
        cards.append(
            '<article class="item" '
            f'data-asset-id="{asset_id}" '
            f'data-candidate-id="{candidate_id}" '
            f'data-local-path="{local_path_attr}" '
            f'data-start-sec="{item.start_sec}" '
            f'data-end-sec="{item.end_sec}" '
            f'data-slot-index="{slot_index}" '
            'draggable="true">'
            f'<div class="asset-media" data-media-owner="{asset_id}">'
            f"{_asset_markup(item, local_path, uri_base)}</div>"
            f'<div class="badge">{clock} '
            f'<span class="timecode">{timecode}</span> {motion_badge}</div>'
            f"<h2>{html.escape(item.title or item.asset_id)}</h2>"
            f"{context}"
            f'<p class="meta">{html.escape(metadata)}</p>'
            f"{source_link}"
            f'<p class="note">{html.escape(item.note)}</p>'
            f"{motion_select}"
            f"{alternatives}"
            '<div class="actions">'
            f'<button type="button" data-decision="approve" '
            f'data-asset-id="{asset_id}">Aprovar</button>'
            f'<button type="button" data-decision="reject" '
            f'data-asset-id="{asset_id}">Rejeitar</button>'
            "</div>"
            "</article>"
        )

    document = f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 0; background: #f5f5f4; color: #1c1917; }}
header {{ padding: 24px; background: #1c1917; color: #fafaf9; }}
main {{
  display: grid; gap: 16px; padding: 24px;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
}}
.item {{ background: white; border-radius: 12px; padding: 14px; box-shadow: 0 2px 10px #0001; }}
.asset {{
  width: 100%; max-height: 260px; object-fit: contain;
  background: #e7e5e4; border-radius: 8px;
}}
.card {{ min-height: 120px; display: grid; place-items: center; font-size: 24px; }}
.badge {{ font-variant-numeric: tabular-nums; color: #57534e; margin-top: 8px; }}
h2 {{ font-size: 17px; margin: 8px 0; }}
.context, .note, .meta, .source {{ color: #57534e; font-size: 14px; }}
.source a {{ color: #2563eb; word-break: break-all; }}
.actions {{ display: flex; gap: 8px; }}
button {{ border: 0; border-radius: 8px; padding: 8px 14px; cursor: pointer; }}
[data-decision="approve"] {{ background: #dcfce7; color: #166534; }}
[data-decision="reject"] {{ background: #fee2e2; color: #991b1b; }}
.item.approved {{ outline: 3px solid #16a34a; }}
.item.rejected {{ outline: 3px solid #dc2626; }}
#copy-decisions {{ background: #1c1917; color: white; }}
#decision-fallback {{ width: 100%; min-height: 100px; margin-top: 12px; }}
.context {{ background: #fef9c3; border-radius: 6px; padding: 6px 8px; }}
.timecode {{ font-variant-numeric: tabular-nums; font-weight: 700; }}
.motion-badge {{ background: #dbeafe; color: #1d4ed8; border-radius: 999px;
  padding: 1px 8px; font-size: 12px; }}
.motion-select {{ margin-top: 8px; padding: 4px 6px; }}
.covered-text {{ background: #fde68a; border-radius: 4px; padding: 0 3px; }}
.anchor-word {{ background: #ea580c; color: white; border-radius: 4px;
  padding: 0 4px; font-weight: 700; }}
.anchor-badge {{ background: #ea580c; color: white; border-radius: 999px;
  padding: 1px 8px; font-size: 12px; font-weight: 700; }}
.anchor-timecode {{ font-variant-numeric: tabular-nums; font-weight: 700; }}
.alternatives {{ margin-top: 8px; font-size: 13px; color: #57534e; }}
.alternative-picker {{ margin-left: 6px; max-width: 100%; }}
.item[draggable="true"] {{ cursor: grab; }}
.item.drag-over {{ outline: 3px dashed #2563eb; }}
</style>
</head>
<body>
<header>
<h1>{html.escape(title)}</h1>
<button id="copy-decisions" type="button">Copiar Decisões (JSON)</button>
<button id="download-overrides" type="button">Baixar review_overrides.json</button>
<button id="copy-overrides" type="button">Copiar JSON</button>
<textarea id="decision-fallback" hidden></textarea>
</header>
<main>
{"".join(cards)}
</main>
<script>
const decisions = {{ approved: [], rejected: [] }};
function setDecision(assetId, decision) {{
  decisions.approved = decisions.approved.filter((id) => id !== assetId);
  decisions.rejected = decisions.rejected.filter((id) => id !== assetId);
  decisions[decision].push(assetId);
  const item = document.querySelector('[data-asset-id="' + assetId + '"]');
  if (item) {{
    item.classList.toggle('approved', decision === 'approved');
    item.classList.toggle('rejected', decision === 'rejected');
  }}
}}
document.querySelectorAll('[data-decision]').forEach((button) => {{
  button.addEventListener('click', () => {{
    const decision = button.dataset.decision === 'approve'
      ? 'approved' : 'rejected';
    setDecision(button.dataset.assetId, decision);
  }});
}});
function collectOverrides() {{
  const items = [];
  document.querySelectorAll('.item').forEach((card) => {{
    const media = card.querySelector('.asset-media');
    const select = card.querySelector('.motion-select');
    items.push({{
      asset_id: media ? media.dataset.mediaOwner : card.dataset.assetId,
      slot_index: parseInt(card.dataset.slotIndex, 10),
      start_sec: parseFloat(card.dataset.startSec),
      end_sec: parseFloat(card.dataset.endSec),
      approved: !card.classList.contains('rejected'),
      motion: select ? select.value : '',
      candidate_id: card.dataset.candidateId || '',
      local_path: card.dataset.localPath || '',
    }});
  }});
  return {{ schema_version: 1, items: items }};
}}
function swapCardMedia(sourceCard, targetCard) {{
  const sourceMedia = sourceCard.querySelector('.asset-media');
  const targetMedia = targetCard.querySelector('.asset-media');
  if (!sourceMedia || !targetMedia || sourceMedia === targetMedia) {{
    return;
  }}
  const sourceHtml = sourceMedia.innerHTML;
  const sourceOwner = sourceMedia.dataset.mediaOwner;
  sourceMedia.innerHTML = targetMedia.innerHTML;
  sourceMedia.dataset.mediaOwner = targetMedia.dataset.mediaOwner;
  targetMedia.innerHTML = sourceHtml;
  targetMedia.dataset.mediaOwner = sourceOwner;
}}
document.querySelectorAll('.item[draggable="true"]').forEach((card) => {{
  card.addEventListener('dragstart', (event) => {{
    event.dataTransfer.setData('text/plain', card.dataset.assetId);
    event.dataTransfer.effectAllowed = 'move';
  }});
  card.addEventListener('dragover', (event) => {{
    event.preventDefault();
    card.classList.add('drag-over');
  }});
  card.addEventListener('dragleave', () => {{
    card.classList.remove('drag-over');
  }});
  card.addEventListener('drop', (event) => {{
    event.preventDefault();
    card.classList.remove('drag-over');
    const dragged = document.querySelector(
      '.item[data-asset-id="' + event.dataTransfer.getData('text/plain') + '"]'
    );
    if (dragged && dragged !== card) {{
      swapCardMedia(dragged, card);
    }}
  }});
}});
document.querySelectorAll('.alternative-picker').forEach((picker) => {{
  picker.addEventListener('change', () => {{
    const card = picker.closest('.item');
    if (!card) {{ return; }}
    const option = picker.options[picker.selectedIndex];
    const localPath = option && option.dataset.localPath
      ? option.dataset.localPath : (card.dataset.localPath || '');
    const candidateId = option && option.dataset.candidateId
      ? option.dataset.candidateId : (card.dataset.candidateId || '');
    card.dataset.localPath = localPath;
    card.dataset.candidateId = candidateId;
    const preview = card.querySelector('.asset-media .asset');
    if (preview && option && option.value) {{ preview.src = option.value; }}
    const media = card.querySelector('.asset-media');
    if (media && candidateId) {{ media.dataset.candidateId = candidateId; }}
  }});
}});
document.getElementById('download-overrides').addEventListener('click', () => {{
  const blob = new Blob(
    [JSON.stringify(collectOverrides(), null, 2)],
    {{ type: 'application/json' }}
  );
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = 'review_overrides.json';
  link.click();
  URL.revokeObjectURL(link.href);
}});
document.getElementById('copy-overrides').addEventListener('click', async () => {{
  const payload = JSON.stringify(collectOverrides(), null, 2);
  try {{
    await navigator.clipboard.writeText(payload);
  }} catch (error) {{
    const fallback = document.getElementById('decision-fallback');
    fallback.value = payload;
    fallback.hidden = false;
    fallback.focus();
    fallback.select();
  }}
}});
document.getElementById('copy-decisions').addEventListener('click', async () => {{
  const payload = JSON.stringify(decisions, null, 2);
  try {{
    await navigator.clipboard.writeText(payload);
  }} catch (error) {{
    const fallback = document.getElementById('decision-fallback');
    fallback.value = payload;
    fallback.hidden = false;
    fallback.focus();
    fallback.select();
  }}
}});
</script>
</body>
</html>
"""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    return output


def build_transcript_check_html(
    video_path: Path,
    transcript_path: Path,
    output_html: Path,
) -> Path:
    video = Path(video_path)
    if not video.is_file():
        raise FileNotFoundError("video_not_found")
    transcript = read_json_model(
        Path(transcript_path),
        EditedTranscript,
    )
    output = Path(output_html)
    output.parent.mkdir(parents=True, exist_ok=True)
    video_uri = html.escape(
        _asset_uri(video, output.parent),
        quote=True,
    )
    rows: list[str] = []
    for sentence in transcript.sentences:
        clock = _format_clock(sentence.edited_start_sec)
        words = " ".join(
            '<span class="word" '
            f'data-start="{word.edited_start_sec}" '
            f'data-end="{word.edited_end_sec}">'
            f"{html.escape(word.word)}</span>"
            for word in sentence.words
        )
        rows.append(
            '<div class="sentence" '
            f'data-start="{sentence.edited_start_sec}" '
            f'data-end="{sentence.edited_end_sec}">'
            f'<button class="sentence-button" type="button" '
            f'data-start="{sentence.edited_start_sec}">'
            f"{clock}</button>"
            f'<span class="sentence-text">'
            f"{html.escape(sentence.text)}</span>"
            f'<div class="words">{words}</div>'
            "</div>"
        )
    document = f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VF Core — Conferência de Sincronia</title>
<style>
body {{ margin: 0; background: #0c0a09; color: #fafaf9; font-family: system-ui, sans-serif; }}
main {{
  display: grid; gap: 18px; padding: 18px;
  grid-template-columns: minmax(320px, 1fr) minmax(320px, 1fr);
}}
video {{ width: 100%; max-height: 70vh; background: black; border-radius: 10px; }}
.transcript {{ max-height: 78vh; overflow: auto; padding-right: 6px; }}
.sentence {{ border-bottom: 1px solid #292524; padding: 10px 8px; border-radius: 8px; }}
.sentence.active {{ background: #292524; }}
.sentence-button {{
  border: 0; border-radius: 6px; padding: 4px 8px; margin-right: 8px;
  cursor: pointer; background: #44403c; color: white;
  font-variant-numeric: tabular-nums;
}}
.sentence-text {{ font-size: 16px; }}
.words {{ margin-top: 6px; color: #d6d3d1; }}
.word {{ cursor: pointer; padding: 1px 3px; border-radius: 4px; }}
.word.active {{ background: #fbbf24; color: #1c1917; }}
@media (max-width: 800px) {{ main {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<main>
<div><video id="player" controls preload="metadata" src="{video_uri}"></video></div>
<div class="transcript" id="transcript">
{"".join(rows)}
</div>
</main>
<script>
const player = document.getElementById('player');
const sentences = Array.from(document.querySelectorAll('.sentence'));
const words = Array.from(document.querySelectorAll('.word'));
document.querySelectorAll('[data-start]').forEach((element) => {{
  element.addEventListener('click', () => {{
    player.currentTime = parseFloat(element.dataset.start);
    player.play();
  }});
}});
function updateActive() {{
  const time = player.currentTime;
  sentences.forEach((sentence) => {{
    const start = parseFloat(sentence.dataset.start);
    const end = parseFloat(sentence.dataset.end);
    sentence.classList.toggle('active', time >= start && time <= end);
  }});
  words.forEach((word) => {{
    const start = parseFloat(word.dataset.start);
    const end = parseFloat(word.dataset.end);
    word.classList.toggle('active', time >= start && time <= end);
  }});
}}
player.addEventListener('timeupdate', updateActive);
player.addEventListener('loadedmetadata', updateActive);
</script>
</body>
</html>
"""
    output.write_text(document, encoding="utf-8")
    return output
````

## File: vf-core/src/vf_core/scene_map.py
````python
"""Per-segment face/screen analysis of the edited timeline."""

from __future__ import annotations

import statistics
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import JobState, read_json_model, write_json_atomic
from .envelope import BaseTimeline
from .ffmpeg import CoreMediaError


class SceneSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(default=0.0, ge=0.0)
    source_end_sec: float = Field(default=0.0, ge=0.0)
    cx: float = 0.5
    cy: float = 0.5
    bw: float = 0.0
    bh: float = 0.0
    has_face: bool = False
    in_corner: bool = False
    is_screen_recording: bool = False
    edge_density: float = 0.0

    @model_validator(mode="after")
    def _check_bounds(self) -> SceneSegment:
        if self.end_sec < self.start_sec:
            raise ValueError("end_sec must be >= start_sec")
        return self


class SceneMap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    source_video: str = ""
    segments: list[SceneSegment] = Field(default_factory=list)


def _classify_segment(
    *,
    cx: float,
    cy: float,
    bw: float,
    has_face: bool,
    edge_density: float,
) -> tuple[bool, bool]:
    """Return ``(in_corner, is_screen_recording)`` for one segment."""
    in_corner = bool(
        has_face
        and bw < 0.22
        and (cx <= 0.28 or cx >= 0.72)
        and (cy <= 0.45 or cy >= 0.55)
    )
    dense_ui = edge_density >= 0.06 and (not has_face or bw < 0.16)
    return in_corner, bool(in_corner or dense_ui)


def _import_cv2() -> Any:
    try:
        import cv2
    except ImportError as exc:
        raise CoreMediaError(
            "opencv_unavailable: install opencv-python to build scene maps",
            code="opencv_unavailable",
        ) from exc
    return cv2


def _load_cascade_file(filename: str) -> Any | None:
    cv2 = _import_cv2()
    cascade_path = Path(cv2.data.haarcascades) / filename
    cascade = cv2.CascadeClassifier(str(cascade_path))
    if cascade.empty():
        return None
    return cascade


@lru_cache(maxsize=1)
def _load_face_cascade_alt2() -> Any | None:
    """Alt2 Haar face cascade loaded once (None when unavailable)."""
    return _load_cascade_file("haarcascade_frontalface_alt2.xml")


@lru_cache(maxsize=1)
def _load_face_cascade() -> Any | None:
    """Default Haar face cascade loaded once (None when unavailable)."""
    return _load_cascade_file("haarcascade_frontalface_default.xml")


def _detect_faces(
    gray: Any,
    cascades: tuple[Any | None, ...],
) -> list[Any]:
    for cascade in cascades:
        if cascade is None:
            continue
        faces = cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5
        )
        if len(faces) > 0:
            return list(faces)
    return []


def _normalized_face(
    x: float,
    y: float,
    w: float,
    h: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float]:
    return (
        (x + w / 2.0) / float(width),
        (y + h / 2.0) / float(height),
        w / float(width),
        h / float(height),
    )


def _detect_corner_face(
    cv2: Any,
    gray: Any,
    width: int,
    height: int,
    cascades: tuple[Any | None, ...],
) -> tuple[float, float, float, float] | None:
    """Scan the four corner quadrants (36% x 42%, upscaled 1.5x)."""
    quadrant_w = max(1, int(round(width * 0.36)))
    quadrant_h = max(1, int(round(height * 0.42)))
    upscale = 1.5
    upscale_w = max(1, int(round(quadrant_w * upscale)))
    upscale_h = max(1, int(round(quadrant_h * upscale)))
    interpolation = getattr(cv2, "INTER_LINEAR", 1)
    best: tuple[float, float, float, float] | None = None
    best_area = 0.0
    corners = (
        (0, 0),
        (width - quadrant_w, 0),
        (0, height - quadrant_h),
        (width - quadrant_w, height - quadrant_h),
    )
    for offset_x, offset_y in corners:
        crop = gray[
            offset_y : offset_y + quadrant_h,
            offset_x : offset_x + quadrant_w,
        ]
        if getattr(crop, "size", 0) == 0:
            continue
        upscaled = cv2.resize(
            crop,
            (upscale_w, upscale_h),
            interpolation=interpolation,
        )
        for face in _detect_faces(upscaled, cascades):
            fx, fy, fw, fh = (float(value) for value in face)
            mapped_x = offset_x + fx / upscale
            mapped_y = offset_y + fy / upscale
            mapped_w = fw / upscale
            mapped_h = fh / upscale
            area = mapped_w * mapped_h
            if area > best_area:
                best_area = area
                best = (mapped_x, mapped_y, mapped_w, mapped_h)
    return best


def _detect_face(
    cv2: Any, frame: Any
) -> tuple[float, float, float, float, bool]:
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0:
        return 0.5, 0.5, 0.0, 0.0, False
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    clahe_factory = getattr(cv2, "createCLAHE", None)
    if clahe_factory is not None:
        clahe = clahe_factory(clipLimit=2.0, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
    cascades = (_load_face_cascade_alt2(), _load_face_cascade())
    faces = _detect_faces(gray, cascades)
    if faces:
        x, y, w, h = max(
            faces, key=lambda box: int(box[2]) * int(box[3])
        )
        cx, cy, bw, bh = _normalized_face(
            float(x), float(y), float(w), float(h), width, height
        )
        return cx, cy, bw, bh, True
    corner = _detect_corner_face(
        cv2, gray, width, height, cascades
    )
    if corner is not None:
        x, y, w, h = corner
        cx, cy, bw, bh = _normalized_face(
            x, y, w, h, width, height
        )
        return cx, cy, bw, bh, True
    return 0.5, 0.5, 0.0, 0.0, False


def _edge_density(cv2: Any, frame: Any) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    if edges.size == 0:
        return 0.0
    return float((edges > 0).mean())


def build_scene_map(
    base_timeline: BaseTimeline,
    output_path: Path,
) -> SceneMap:
    """Analyze each edited ``V1`` segment with one light OpenCV pass.

    Samples the source frame at each segment midpoint, detects the
    largest face (Haar cascade) and edge density, and classifies
    screen-recording segments. The capture handle is always
    released. Raises ``CoreMediaError("opencv_unavailable")`` when
    OpenCV is not installed.
    """
    cv2 = _import_cv2()
    profile = base_timeline.profile
    fps = profile.fps_num / max(1, profile.fps_den)
    video_track = next(
        (
            track
            for track in base_timeline.tracks
            if track.name == "V1" and track.kind == "video"
        ),
        next(
            (
                track
                for track in base_timeline.tracks
                if track.kind == "video"
            ),
            None,
        ),
    )
    if video_track is None or not video_track.clips:
        scene_map = SceneMap(source_video=str(base_timeline.source_video))
        write_json_atomic(Path(output_path), scene_map)
        return scene_map
    capture = cv2.VideoCapture(str(base_timeline.source_video))
    segments: list[SceneSegment] = []
    try:
        if not capture.isOpened():
            raise CoreMediaError(
                "scene_map_video_unreadable",
                code="scene_map_video_unreadable",
            )
        ordered = sorted(
            video_track.clips, key=lambda clip: clip.timeline_in_frame
        )
        for clip in ordered:
            edited_start = clip.timeline_in_frame / fps
            source_start = clip.source_in_frame / fps
            duration_sec = clip.duration_frames / fps
            if duration_sec <= 8.0:
                sample_offsets = [max(0, clip.duration_frames // 2)]
            else:
                sample_offsets = []
                rel_sec = 2.25
                while rel_sec < duration_sec:
                    sample_offsets.append(
                        min(
                            clip.duration_frames - 1,
                            int(round(rel_sec * fps)),
                        )
                    )
                    rel_sec += 4.5
            samples: list[dict[str, float]] = []
            for offset in sample_offsets:
                capture.set(
                    cv2.CAP_PROP_POS_FRAMES,
                    int(clip.source_in_frame + offset),
                )
                ok, frame = capture.read()
                if not ok or frame is None:
                    cx_i, cy_i, bw_i, bh_i, face_i = (
                        0.5,
                        0.5,
                        0.0,
                        0.0,
                        False,
                    )
                    density_i = 0.0
                else:
                    cx_i, cy_i, bw_i, bh_i, face_i = _detect_face(
                        cv2, frame
                    )
                    density_i = _edge_density(cv2, frame)
                corner_i, screen_i = _classify_segment(
                    cx=cx_i,
                    cy=cy_i,
                    bw=bw_i,
                    has_face=face_i,
                    edge_density=density_i,
                )
                samples.append(
                    {
                        "rel_sec": offset / fps,
                        "cx": float(cx_i),
                        "cy": float(cy_i),
                        "bw": float(bw_i),
                        "bh": float(bh_i),
                        "has_face": 1.0 if face_i else 0.0,
                        "in_corner": 1.0 if corner_i else 0.0,
                        "is_screen": 1.0 if screen_i else 0.0,
                        "density": float(density_i),
                    }
                )
            # Group consecutive samples by screen-recording flag;
            # group bounds sit at midpoints between sample instants.
            groups: list[list[dict[str, float]]] = []
            for sample in samples:
                if (
                    groups
                    and groups[-1][-1]["is_screen"]
                    == sample["is_screen"]
                ):
                    groups[-1].append(sample)
                else:
                    groups.append([sample])
            boundaries = [0.0]
            for left, right in zip(groups, groups[1:], strict=False):
                boundaries.append(
                    (
                        left[-1]["rel_sec"] + right[0]["rel_sec"]
                    )
                    / 2.0
                )
            boundaries.append(duration_sec)
            for group_index, group in enumerate(groups):
                rel_start = boundaries[group_index]
                rel_end = boundaries[group_index + 1]
                face_samples = [
                    item for item in group if item["has_face"]
                ]
                if face_samples:
                    cx_g = statistics.median(
                        item["cx"] for item in face_samples
                    )
                    cy_g = statistics.median(
                        item["cy"] for item in face_samples
                    )
                    bw_g = statistics.median(
                        item["bw"] for item in face_samples
                    )
                    bh_g = statistics.median(
                        item["bh"] for item in face_samples
                    )
                else:
                    cx_g, cy_g, bw_g, bh_g = 0.5, 0.5, 0.0, 0.0
                segments.append(
                    SceneSegment(
                        start_sec=round(
                            float(edited_start + rel_start), 6
                        ),
                        end_sec=round(
                            float(edited_start + rel_end), 6
                        ),
                        source_start_sec=round(
                            float(source_start + rel_start), 6
                        ),
                        source_end_sec=round(
                            float(source_start + rel_end), 6
                        ),
                        cx=round(float(cx_g), 6),
                        cy=round(float(cy_g), 6),
                        bw=round(float(bw_g), 6),
                        bh=round(float(bh_g), 6),
                        has_face=bool(face_samples),
                        in_corner=any(
                            item["in_corner"] for item in group
                        ),
                        is_screen_recording=bool(
                            group[0]["is_screen"]
                        ),
                        edge_density=round(
                            float(
                                statistics.median(
                                    item["density"] for item in group
                                )
                            ),
                            6,
                        ),
                    )
                )
    finally:
        capture.release()
    scene_map = SceneMap(
        source_video=str(base_timeline.source_video),
        segments=segments,
    )
    write_json_atomic(Path(output_path), scene_map)
    return scene_map


def load_scene_map(
    source: JobState | Path | str,
) -> SceneMap | None:
    """Load a scene map from a job or direct path; ``None`` if absent."""
    if isinstance(source, JobState):
        if not source.scene_map_path:
            return None
        target = Path(source.scene_map_path).expanduser()
        if not target.is_absolute():
            target = Path(source.project_dir).expanduser() / target
        if not target.is_file():
            return None
        return read_json_model(target, SceneMap)
    path = Path(source).expanduser()
    if not path.is_file():
        return None
    import json as _json

    try:
        payload = _json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if isinstance(payload, dict) and (
        "job_id" in payload or "scene_map_path" in payload
    ):
        try:
            job = JobState.model_validate(payload)
        except Exception:  # noqa: BLE001 - sniffing only
            return None
        return load_scene_map(job)
    try:
        return SceneMap.model_validate(payload)
    except Exception:  # noqa: BLE001 - sniffing only
        return None
````

## File: vf-core/src/vf_core/setup_local.py
````python
"""Prepare a local vf-core workspace without touching global config."""

from __future__ import annotations

import argparse
import codecs
import json
import os
import re
import shutil
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .contracts import write_json_atomic
from .workspace import write_text_atomic


class SetupError(RuntimeError):
    """Raised when the local vf-core workspace cannot be prepared."""


def _global_config_dir() -> Path:
    return (Path.home() / ".config" / "opencode").resolve()


def _guide_text() -> str:
    return """# vf-core — guia local

Esta pasta foi preparada para usar o `vf-core` de forma isolada.

## Estrutura

- `work/` — arquivos de trabalho e transcrições geradas
- `output/` — revisões e HTMLs de conferência
- `vf_core.json` — metadados desta pasta
- `VF_CORE_GUIDE.md` — este guia

## Comandos

```bash
vf-core health
vf-core check-transcript video.mp4 --transcript caminho/edited_transcript.json
```

O `vf-core` não registra MCP global e não altera `~/.config/opencode/`.
"""



def _default_global_config_dirs() -> list[Path]:
    roots = [(Path.home() / ".config" / "opencode").resolve()]
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append((Path(appdata) / "opencode").resolve())
    return roots


def default_global_config_dirs() -> list[Path]:
    """Global OpenCode config dirs that must never be written to."""
    return _default_global_config_dirs()


def find_package_project_root(
    module_file: str | Path,
    package_name: str,
) -> Path | None:
    """Walk up from ``module_file`` to the dir owning ``package_name``.

    Matches the first ancestor (closest first) whose
    ``pyproject.toml`` declares ``name = "<package_name>"``.
    """
    name_re = re.compile(
        r'^name\s*=\s*"' + re.escape(str(package_name)) + r'"',
        re.MULTILINE,
    )
    for parent in Path(module_file).expanduser().resolve().parents:
        pyproject = parent / "pyproject.toml"
        if not pyproject.is_file():
            continue
        try:
            text = pyproject.read_text(encoding="utf-8")
        except OSError:
            continue
        if name_re.search(text):
            return parent
    return None


def build_mcp_uv_command(
    project_root: Path | None,
    entry_point: str,
    *,
    extras: Sequence[str] = (),
) -> list[str]:
    """Build the MCP launch command (uv project or module fallback).

    ``entry_point`` is the console script (e.g. ``vf-motion-mcp``);
    the fallback derives the ``<pkg>.mcp_server`` module from it.
    """
    if project_root is not None and shutil.which("uv") is not None:
        command = ["uv", "run", "--project", str(project_root)]
        for extra in extras:
            command.extend(["--extra", str(extra)])
        command.append(str(entry_point))
        return command
    entry = str(entry_point)
    if "." in entry and not entry.endswith("-mcp"):
        module = entry
    else:
        base = entry[: -len("-mcp")] if entry.endswith("-mcp") else entry
        module = base.replace("-", "_") + ".mcp_server"
    return [str(Path(sys.executable).resolve()), "-m", module]


def find_package_guide(module_file: str | Path) -> Path:
    """Locate a package ``AGENTS.md`` guide from its module file."""
    start = Path(module_file).expanduser().resolve()
    if len(start.parents) > 2:
        repository_guide = start.parents[2] / "AGENTS.md"
        if repository_guide.is_file():
            return repository_guide
    packaged_guide = start.parent / "AGENTS.md"
    if packaged_guide.is_file():
        return packaged_guide
    raise SetupError(
        "AGENTS.md not found; reinstall the package with its "
        "package data"
    )

def _read_mcp_config(path: Path) -> tuple[dict[str, Any], bool]:
    """Read opencode.json preserving whether a UTF-8 BOM was present."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SetupError(f"cannot read {path}: {exc}") from exc
    had_bom = raw.startswith(codecs.BOM_UTF8)
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SetupError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError(f"{path} must contain a JSON object")
    return payload, had_bom


def register_mcp_package(
    target_dir: str | Path,
    *,
    create: bool = False,
    self_check: bool = True,
    server_name: str,
    version: str,
    global_config_dirs_fn: Callable[[], list[Path]] | None = None,
    mcp_command_fn: Callable[[], list[str]] | None = None,
    guide_source_fn: Callable[[], Path] | None = None,
    run_self_check_fn: Callable[[], Any] | None = None,
    guide_filename: str | None = None,
    preserve_bom: bool = True,
) -> dict[str, Any]:
    """Register one MCP server in a local OpenCode workspace (DRY core).

    Mirrors the per-package ``setup_local.run`` contract: refuses
    global config dirs, backs up ``opencode.json`` before writing,
    preserves other servers/environment, injects UTF-8 env vars,
    preserves BOM when present, and never overwrites an existing
    ``AGENTS.md`` (writes the package guide instead).
    """
    target = Path(target_dir).expanduser().resolve()
    global_dirs = (
        global_config_dirs_fn()
        if global_config_dirs_fn is not None
        else _default_global_config_dirs()
    )
    for global_dir in global_dirs:
        resolved_global = Path(global_dir).resolve()
        if target == resolved_global or resolved_global in target.parents:
            raise SetupError("global_config_forbidden")
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists():
        if not create:
            raise SetupError(f"target directory does not exist: {target}")
        target.mkdir(parents=True, exist_ok=True)
    if mcp_command_fn is None:
        raise SetupError("mcp_command_fn is required")

    config_path = target / "opencode.json"
    backup_path = target / "opencode.json.bak"
    warnings: list[str] = []
    backup: str | None = None
    had_bom = False
    if config_path.is_file():
        payload, had_bom = _read_mcp_config(config_path)
        mcp_config = payload.get("mcp")
        if mcp_config is None:
            mcp_config = {}
            payload["mcp"] = mcp_config
        if not isinstance(mcp_config, dict):
            raise SetupError(f"mcp in {config_path} must be a JSON object")
        shutil.copy2(config_path, backup_path)
        backup = str(backup_path.resolve())
    else:
        payload = {"$schema": "https://opencode.ai/config.json", "mcp": {}}
        mcp_config = payload["mcp"]

    existing = mcp_config.get(server_name)
    entry: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    environment = entry.get("environment")
    environment = dict(environment) if isinstance(environment, dict) else {}
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    entry.update(
        {
            "type": "local",
            "command": mcp_command_fn(),
            "enabled": True,
            "environment": environment,
        }
    )
    mcp_config[server_name] = entry
    write_text_atomic(
        config_path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8-sig" if had_bom and preserve_bom else "utf-8",
    )

    if guide_source_fn is None:
        raise SetupError("guide_source_fn is required")
    guide_source = guide_source_fn()
    upper_name = server_name.replace("-", "_").upper()
    short_name = (
        upper_name.removeprefix("VF_") if upper_name.startswith("VF_") else upper_name
    )
    guide_name = guide_filename or f"VF_{short_name}_GUIDE.md"
    agents_path = target / "AGENTS.md"
    guide_path = target / guide_name
    agents_created: str | None = None
    guide_created: str | None = None
    if not agents_path.exists():
        shutil.copyfile(guide_source, agents_path)
        agents_created = str(agents_path.resolve())
    else:
        shutil.copyfile(guide_source, guide_path)
        guide_created = str(guide_path.resolve())
        warnings.append(
            f"AGENTS.md already exists; wrote {guide_name} instead "
            "(the existing AGENTS.md was not modified)."
        )

    check = (
        run_self_check_fn()
        if self_check and run_self_check_fn is not None
        else None
    )
    guide_key = f"{server_name.replace('-', '_')}_guide"
    return {
        "ok": True,
        "version": version,
        "target_dir": str(target),
        "opencode_json": str(config_path.resolve()),
        "backup": backup,
        "agents_md": agents_created,
        guide_key: guide_created,
        "mcp": {server_name: mcp_config[server_name]},
        "warnings": warnings,
        "self_check": check,
    }


def mcp_setup_cli(
    argv: list[str] | None = None,
    *,
    prog: str,
    register_fn: Callable[..., dict[str, Any]],
) -> int:
    """Shared argparse CLI for per-package setup_local wrappers."""
    parser = argparse.ArgumentParser(prog=prog)
    parser.add_argument(
        "target_dir", help="local OpenCode project directory"
    )
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    parser.add_argument(
        "--no-self-check",
        action="store_true",
        help="skip the package self-check",
    )
    args = parser.parse_args(argv)
    display = prog.removesuffix("-setup-local")
    try:
        summary = register_fn(
            args.target_dir,
            create=args.create,
            self_check=not args.no_self_check,
        )
    except Exception as exc:  # noqa: BLE001 - CLI reports, never raises
        print(f"{display} setup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for warning in summary.get("warnings") or []:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0

def run(target_dir: str | Path, *, create: bool = False) -> dict[str, Any]:
    target = Path(target_dir).expanduser().resolve()
    global_dir = _global_config_dir()
    if target == global_dir or global_dir in target.parents:
        raise SetupError(
            "refusing to prepare the global OpenCode config directory; "
            "choose a local project directory instead"
        )
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists():
        if not create:
            raise SetupError(
                f"target directory does not exist: {target}; "
                "create it first or pass --create"
            )
        target.mkdir(parents=True, exist_ok=True)

    work_dir = target / "work"
    output_dir = target / "output"
    work_dir.mkdir(exist_ok=True)
    output_dir.mkdir(exist_ok=True)
    config_path = target / "vf_core.json"
    payload = {
        "schema_version": 1,
        "tool": "vf-core",
        "version": __version__,
        "project_dir": str(target),
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "created_at_utc": datetime.now(UTC).isoformat(),
    }
    write_json_atomic(config_path, payload)
    guide_path = target / "VF_CORE_GUIDE.md"
    if not guide_path.exists():
        guide_path.write_text(_guide_text(), encoding="utf-8")
    return {
        "ok": True,
        "version": __version__,
        "target_dir": str(target),
        "config": str(config_path.resolve()),
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "guide": str(guide_path.resolve()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-core-setup-local")
    parser.add_argument("target_dir", help="local vf-core workspace directory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the target directory if it does not exist",
    )
    args = parser.parse_args(argv)
    try:
        summary = run(args.target_dir, create=args.create)
    except Exception as exc:
        print(f"vf-core setup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
````

## File: vf-core/src/vf_core/themes.py
````python
"""Global brand themes shared by vf-motion and vf-captions."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class BrandTheme(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str = ""
    accent_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    secondary_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    bg_rgba: str = "rgba(15, 23, 42, 0.90)"
    border_rgba: str = "rgba(148, 163, 184, 0.25)"
    text_color: str = "#F8FAFC"
    muted_color: str = "#94A3B8"
    font_family: str = "Segoe UI, Arial, sans-serif"
    caption_font: str = "Montserrat"
    caption_active_hex: str = Field(
        default="#FACC15", pattern=r"^#[0-9A-Fa-f]{6}$"
    )


_BUILTIN_THEMES: dict[str, BrandTheme] = {
    "default": BrandTheme(
        name="default",
        description="Tema padrão do VF Studio",
        accent_color="#38BDF8",
        secondary_color="#22D3EE",
        caption_active_hex="#FACC15",
    ),
    "bernardes_ai": BrandTheme(
        name="bernardes_ai",
        description="Técnico escuro (Bernardes AI)",
        accent_color="#38BDF8",
        secondary_color="#FACC15",
        caption_active_hex="#22D3EE",
    ),
    "canal_principal": BrandTheme(
        name="canal_principal",
        description="Editorial vibrante do canal principal",
        accent_color="#F59E0B",
        secondary_color="#38BDF8",
        caption_active_hex="#EC4899",
    ),
}


def list_brand_themes() -> list[BrandTheme]:
    """Return the built-in brand theme presets."""
    return list(_BUILTIN_THEMES.values())


def hex_to_ass_color(hex_color: str) -> str:
    """Convert ``#RRGGBB`` to ASS ``&H00BBGGRR`` (BGR order)."""
    value = str(hex_color or "").strip()
    if not _HEX_RE.match(value):
        raise ValueError("invalid_hex_color")
    red, green, blue = value[1:3], value[3:5], value[5:7]
    return f"&H00{blue}{green}{red}".upper()


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _load_theme_file(path: Path) -> BrandTheme:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid_brand_theme: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"invalid_brand_theme: {path}")
    try:
        return BrandTheme.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(f"invalid_brand_theme: {path}") from exc


def load_brand_theme(
    name: str = "default",
    *,
    theme_path: str | Path | None = None,
    search_from: Path | None = None,
) -> BrandTheme:
    """Load a theme by precedence: explicit path, local, repo, builtin."""
    candidate_name = str(name or "default").strip() or "default"
    if theme_path is not None:
        explicit = Path(theme_path).expanduser()
        if not explicit.is_absolute() and search_from is not None:
            base = Path(search_from).expanduser()
            if base.is_file():
                base = base.parent
            explicit = base / explicit
        if not explicit.is_file():
            raise ValueError("unknown_brand_theme")
        return _load_theme_file(explicit.resolve())
    if search_from is not None:
        base = Path(search_from).expanduser()
        if base.is_file():
            base = base.parent
        local_path = base / "brand_theme.json"
        if local_path.is_file():
            return _load_theme_file(local_path.resolve())
    if _SAFE_NAME_RE.match(candidate_name):
        repo_path = _repo_root() / "themes" / f"{candidate_name}.json"
        if repo_path.is_file():
            return _load_theme_file(repo_path.resolve())
    theme = _BUILTIN_THEMES.get(candidate_name)
    if theme is None:
        raise ValueError("unknown_brand_theme")
    return theme
````

## File: vf-core/src/vf_core/timeline_occupancy.py
````python
"""Single source of truth for occupied timeline windows."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import JobState, StageManifest, read_json_model

OccupancyTrack = Literal[
    "V2", "V3", "V4", "captions", "screen_recording", "v1_camera_fx"
]


class OccupancyInterval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track: OccupancyTrack
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _check_bounds(self) -> OccupancyInterval:
        if self.end_sec < self.start_sec:
            raise ValueError("end_sec must be >= start_sec")
        return self


def _band_for_z(z_hint: int) -> OccupancyTrack:
    if z_hint <= 0:
        return "V2"
    if z_hint <= 14:
        return "V2"
    if z_hint <= 25:
        return "V3"
    return "V4"


def merge_windows(
    windows: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Merge overlapping/touching ``(start, end)`` windows, sorted."""
    ordered = sorted(
        (float(start), float(end))
        for start, end in windows
        if end > start
    )
    merged: list[tuple[float, float]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            last_start, last_end = merged[-1]
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract_windows(
    windows: list[tuple[float, float]],
    blockers: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Return the parts of ``windows`` not covered by ``blockers``."""
    blocking = merge_windows(blockers)
    remaining: list[tuple[float, float]] = []
    for start, end in windows:
        segments = [(float(start), float(end))]
        for block_start, block_end in blocking:
            pieces: list[tuple[float, float]] = []
            for seg_start, seg_end in segments:
                if block_end <= seg_start or block_start >= seg_end:
                    pieces.append((seg_start, seg_end))
                    continue
                if block_start > seg_start:
                    pieces.append((seg_start, min(block_start, seg_end)))
                if block_end < seg_end:
                    pieces.append((max(block_end, seg_start), seg_end))
            segments = pieces
            if not segments:
                break
        remaining.extend(
            seg for seg in segments if seg[1] > seg[0]
        )
    return remaining


class TimelineOccupancy(BaseModel):
    """Occupied windows per logical track, built from a job state."""

    model_config = ConfigDict(extra="forbid")

    windows: list[OccupancyInterval] = Field(default_factory=list)

    def intervals(
        self,
        tracks: list[OccupancyTrack] | tuple[OccupancyTrack, ...] | None = None,
    ) -> list[tuple[float, float]]:
        wanted = set(tracks) if tracks else None
        return merge_windows(
            [
                (window.start_sec, window.end_sec)
                for window in self.windows
                if wanted is None or window.track in wanted
            ]
        )

    def is_blocked(
        self,
        start_sec: float,
        end_sec: float,
        tracks: list[OccupancyTrack]
        | tuple[OccupancyTrack, ...]
        | None = None,
    ) -> bool:
        return any(
            start_sec < end and end_sec > start
            for start, end in self.intervals(tracks)
        )

    def free_segments(
        self,
        start_sec: float,
        end_sec: float,
        tracks: list[OccupancyTrack]
        | tuple[OccupancyTrack, ...]
        | None = None,
        *,
        min_duration_sec: float = 0.0,
    ) -> list[tuple[float, float]]:
        free = subtract_windows(
            [(float(start_sec), float(end_sec))],
            self.intervals(tracks),
        )
        return [
            seg
            for seg in free
            if seg[1] - seg[0] >= min_duration_sec
        ]


def _job_path_for_job(job: JobState) -> Path:
    root = Path(job.project_dir).expanduser()
    if int(getattr(job, "layout_version", 1) or 1) >= 2:
        state_dir = root / "_dados" / "state"
        if state_dir.is_dir():
            candidates = sorted(state_dir.glob("*_job_state.json"))
            candidates.append(state_dir / "job_state.json")
            for candidate in candidates:
                if candidate.is_file():
                    return candidate
        return state_dir / "job_state.json"
    return root / "job_state.json"


def _resolve_from_job(
    job_path: Path, raw: str, project_dir: Path | None = None
) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    bases = [project_dir, job_path.parent] if project_dir else [
        job_path.parent
    ]
    candidates = [base / path for base in bases if base is not None]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else path


def load_timeline_occupancy(
    source: JobState | Path | str,
) -> TimelineOccupancy:
    """Build occupancy from a job's manifests and scene map.

    Accepts a ``JobState`` instance or a path to its JSON file.
    Missing manifests/scene map simply contribute no windows.
    """
    if isinstance(source, JobState):
        job = source
        job_path = _job_path_for_job(job)
    else:
        job_path = Path(source).expanduser()
        job = read_json_model(job_path, JobState)
    project_dir = Path(job.project_dir).expanduser()
    windows: list[OccupancyInterval] = []
    for raw_manifest in job.manifests.values():
        manifest_path = _resolve_from_job(
            job_path, raw_manifest, project_dir
        )
        if not manifest_path.is_file():
            continue
        manifest = read_json_model(manifest_path, StageManifest)
        for entry in manifest.assets:
            if not entry.approved:
                continue
            if manifest.stage == "captions":
                if entry.kind == "subtitle":
                    windows.append(
                        OccupancyInterval(
                            track="captions",
                            start_sec=float(entry.start_sec),
                            end_sec=float(entry.end_sec),
                        )
                    )
            elif manifest.stage in {"broll", "motion"}:
                if entry.kind in {"video", "image"}:
                    windows.append(
                        OccupancyInterval(
                            track=_band_for_z(int(entry.z_hint)),
                            start_sec=float(entry.start_sec),
                            end_sec=float(entry.end_sec),
                        )
                    )
        if manifest.stage == "motion":
            camera_fx = (manifest.meta or {}).get("v1_camera_fx")
            if isinstance(camera_fx, list):
                for item in camera_fx:
                    if not isinstance(item, dict):
                        continue
                    try:
                        fx_start = float(item.get("start_sec") or 0.0)
                        fx_end = float(item.get("end_sec") or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if fx_end > fx_start:
                        windows.append(
                            OccupancyInterval(
                                track="v1_camera_fx",
                                start_sec=fx_start,
                                end_sec=fx_end,
                            )
                        )
    if job.scene_map_path:
        scene_path = _resolve_from_job(
            job_path, job.scene_map_path, project_dir
        )
        if scene_path.is_file():
            try:
                payload = json.loads(
                    scene_path.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError):
                payload = None
            if isinstance(payload, dict):
                for segment in payload.get("segments") or []:
                    if not isinstance(segment, dict):
                        continue
                    if not segment.get("is_screen_recording"):
                        continue
                    windows.append(
                        OccupancyInterval(
                            track="screen_recording",
                            start_sec=float(segment.get("start_sec") or 0.0),
                            end_sec=float(segment.get("end_sec") or 0.0),
                        )
                    )
    return TimelineOccupancy(windows=windows)
````

## File: vf-core/src/vf_core/transcript.py
````python
"""Transcript discovery and dual 2C resolution."""

from __future__ import annotations

import re
import tempfile
import unicodedata
from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from .ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)


def discover_transcript_path(
    video_path: Path,
    explicit_path: Path | None = None,
) -> Path | None:
    if explicit_path is not None:
        path = Path(explicit_path)
        if path.is_file():
            return path.resolve()
        raise FileNotFoundError("transcript_not_found")
    video = Path(video_path)
    _stems = [video.stem]
    _stripped = video.stem
    for _suffix in ("_preview", "_final", "_kdenlive"):
        if _stripped.endswith(_suffix):
            _stripped = _stripped[: -len(_suffix)]
    if _stripped != video.stem:
        _stems.append(_stripped)
    candidates = (
        *(
            video.with_name(f"{stem}_edited_transcript.json")
            for stem in _stems
        ),
        video.with_name("edited_transcript.json"),
        *(
            video.parent
            / "_dados"
            / "state"
            / f"{stem}_edited_transcript.json"
            for stem in _stems
        ),
        video.parent / "_dados" / "state" / "edited_transcript.json",
        video.parent / "work" / "edited_transcript.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(value, upper))


def _build_transcript(
    video_path: Path,
    probe: MediaProbe,
    segments: Sequence[Any],
    language: str,
) -> EditedTranscript:
    duration = float(probe.duration_sec)
    sentences: list[EditedSentence] = []
    last_end = 0.0
    for sentence_id, segment in enumerate(segments):
        start = _clamp(
            float(getattr(segment, "start", 0.0) or 0.0),
            0.0,
            duration,
        )
        start = max(start, last_end)
        end = _clamp(
            float(getattr(segment, "end", start) or start),
            start,
            duration,
        )
        words: list[EditedWord] = []
        last_word_end = start
        for word in getattr(segment, "words", None) or []:
            word_start = _clamp(
                float(getattr(word, "start", start) or start),
                start,
                end,
            )
            word_start = max(word_start, last_word_end)
            word_end = _clamp(
                float(getattr(word, "end", word_start) or word_start),
                word_start,
                end,
            )
            probability = getattr(word, "probability", 1.0)
            words.append(
                EditedWord(
                    word=str(getattr(word, "word", "")).strip(),
                    edited_start_sec=round(word_start, 6),
                    edited_end_sec=round(word_end, 6),
                    source_start_sec=round(word_start, 6),
                    source_end_sec=round(word_end, 6),
                    prob=(
                        1.0
                        if probability is None
                        else _clamp(float(probability), 0.0, 1.0)
                    ),
                )
            )
            last_word_end = word_end
        sentences.append(
            EditedSentence(
                id=sentence_id,
                edited_start_sec=round(start, 6),
                edited_end_sec=round(end, 6),
                source_start_sec=round(start, 6),
                source_end_sec=round(end, 6),
                text=str(getattr(segment, "text", "")).strip(),
                words=words,
            )
        )
        last_end = end
    return EditedTranscript(
        origin="fallback_asr",
        language=language,
        source_video=str(video_path.resolve()),
        fps_num=probe.fps_num,
        fps_den=probe.fps_den,
        width=probe.width,
        height=probe.height,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def fold_text(text: str) -> str:
    """NFKD-fold text for accent/case-insensitive comparisons."""
    normalized = unicodedata.normalize(
        "NFKD", str(text or "").casefold()
    )
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )

def resolve_transcript(
    video_path: Path,
    *,
    transcript_path: Path | None = None,
    work_dir: Path | None = None,
    language: str = "pt",
    model_size: str = "large-v3",
    glossary: Sequence[str] = (),
    allow_fallback_asr: bool = True,
    model_factory: Callable[..., Any] | None = None,
) -> tuple[EditedTranscript, Path]:
    video = Path(video_path)
    if not video.is_file():
        raise FileNotFoundError("video_not_found")

    found = discover_transcript_path(video, transcript_path)
    if found is not None:
        try:
            return read_json_model(found, EditedTranscript), found
        except (ValidationError, ValueError) as exc:
            raise ValueError("invalid_transcript_schema") from exc

    if not allow_fallback_asr:
        raise FileNotFoundError("transcript_not_found")

    probe = probe_media(video)
    if not probe.has_audio:
        raise CoreMediaError(
            "source video has no audio stream",
            code="no_audio_stream",
        )

    if model_factory is not None:
        model = model_factory()
    else:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "asr_dependency_missing: install vf-core[asr] or provide "
                "edited_transcript.json"
            ) from exc
        model = WhisperModel(
            model_size,
            device="auto",
            compute_type="auto",
        )

    with tempfile.NamedTemporaryFile(
        suffix=".wav",
        delete=False,
    ) as handle:
        wav_path = Path(handle.name)
    try:
        ffmpeg = find_ffmpeg()
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-i",
                str(video),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(wav_path),
            ],
            timeout=120.0,
            stage="transcript_wav",
        )
        prompt = ", ".join(glossary) if glossary else None
        result = model.transcribe(
            str(wav_path),
            language=language,
            word_timestamps=True,
            vad_filter=False,
            initial_prompt=prompt,
        )
        segments = result[0] if isinstance(result, tuple) else result
        transcript = _build_transcript(
            video,
            probe,
            list(segments),
            language,
        )
    finally:
        wav_path.unlink(missing_ok=True)

    output = (
        (Path(work_dir) if work_dir is not None else video.parent)
        / f"{video.stem}_edited_transcript.json"
    )
    write_json_atomic(output, transcript)
    return transcript, output.resolve()


class PhraseMatch(BaseModel):
    """Deterministic phrase location inside an edited transcript."""

    model_config = ConfigDict(extra="forbid")

    query: str
    matched_text: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(ge=0.0)
    sentence_id: int = Field(ge=0)
    word_start_index: int = Field(ge=0)
    word_end_index: int = Field(ge=0)
    timing_source: str = "whisper"
    score: float = Field(default=1.0, ge=0.0, le=1.0)


_DECIMAL_SPACE_RE = re.compile(r"(\d)\s*\.\s*(\d)")
_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?|[^\W_]+", flags=re.UNICODE)
_TEXT_TOKEN_RE = re.compile(
    r"\d+(?:\s*\.\s*\d+)?|[^\W_]+", flags=re.UNICODE
)


def _normalize_decimal_spaces(text: str) -> str:
    return _DECIMAL_SPACE_RE.sub(r"\1.\2", text)


def _match_tokens(text: str) -> list[str]:
    folded = _normalize_decimal_spaces(fold_text(str(text or "")))
    return _TOKEN_RE.findall(folded)


def _load_transcript_source(
    source: EditedTranscript | Path | str | JobState,
    *,
    which: Literal["edited", "source"] = "edited",
) -> EditedTranscript | None:
    """Resolve a transcript from an instance, job state or path.

    ``which="source"`` reads ``source_transcript_path`` and
    returns ``None`` when it is unset/missing (no exception);
    ``which="edited"`` keeps the historical fail-closed lookup.
    """
    if isinstance(source, EditedTranscript):
        return source
    if isinstance(source, JobState):
        job = source
        raw_path = (
            job.source_transcript_path
            if which == "source"
            else job.edited_transcript_path
        )
        if not raw_path:
            if which == "source":
                return None
            raise FileNotFoundError("transcript_not_found")
        target = Path(raw_path).expanduser()
        if not target.is_absolute():
            target = Path(job.project_dir).expanduser() / target
        if which == "source" and not target.is_file():
            return None
        return read_json_model(target, EditedTranscript)
    path = Path(source).expanduser()
    import json as _json

    raw = _json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(raw, dict) and (
        "job_id" in raw or "edited_transcript_path" in raw
    ):
        job = JobState.model_validate(raw)
        return _load_transcript_source(job, which=which)
    if which == "source":
        return EditedTranscript.model_validate(raw)
    return EditedTranscript.model_validate(raw)


def locate_phrase(
    transcript: EditedTranscript | Path | str | JobState,
    query: str,
    *,
    near_sec: float | None = None,
    window_sec: float | None = None,
    max_matches: int = 5,
    min_score: float = 0.72,
    which: Literal["edited", "source"] = "edited",
) -> list[PhraseMatch]:
    """Locate a word/phrase in the transcript without guessing times.

    Exact folded matching runs first; fuzzy sliding windows
    (``SequenceMatcher``) fill the rest above ``min_score``. Word
    indices are global across the transcript. Returns ``[]`` when
    nothing clears ``min_score`` (never hallucinates timestamps).
    """
    query_tokens = _match_tokens(query)
    if not query_tokens:
        return []
    data = _load_transcript_source(transcript, which=which)
    if data is None:
        return []
    stream: list[tuple[str, int, EditedSentence, EditedWord]] = []
    global_index = 0
    for sentence in data.sentences:
        for word in sentence.words:
            for token in _match_tokens(word.word):
                stream.append((token, global_index, sentence, word))
            global_index += 1
    if not stream:
        return []
    width = len(query_tokens)

    def _build(start_pos: int, score: float) -> PhraseMatch:
        first_sentence, first = stream[start_pos][2], stream[start_pos][3]
        last = stream[start_pos + width - 1][3]
        matched_words: list[str] = []
        seen: set[int] = set()
        for pos in range(start_pos, start_pos + width):
            word_index = stream[pos][1]
            if word_index not in seen:
                seen.add(word_index)
                matched_words.append(stream[pos][3].word)
        return PhraseMatch(
            query=str(query),
            matched_text=" ".join(matched_words),
            start_sec=float(first.edited_start_sec),
            end_sec=float(last.edited_end_sec),
            source_start_sec=float(first.source_start_sec),
            source_end_sec=float(last.source_end_sec),
            sentence_id=int(first_sentence.id),
            word_start_index=stream[start_pos][1],
            word_end_index=stream[start_pos + width - 1][1],
            timing_source=str(
                getattr(first, "timing_source", "whisper") or "whisper"
            ),
            score=round(float(score), 4),
        )

    joined_query = " ".join(query_tokens)
    scored: list[tuple[int, PhraseMatch]] = []
    for start_pos in range(0, len(stream) - width + 1):
        window = [
            item[0] for item in stream[start_pos : start_pos + width]
        ]
        if window == query_tokens:
            scored.append((start_pos, _build(start_pos, 1.0)))
            continue
        ratio = SequenceMatcher(
            None, joined_query, " ".join(window)
        ).ratio()
        if ratio >= min_score:
            scored.append((start_pos, _build(start_pos, ratio)))
    # Greedy non-overlap selection: best scores claim their token
    # spans first so fuzzy neighbours of an exact hit do not echo.
    scored.sort(key=lambda item: (-item[1].score, item[0]))
    claimed: list[tuple[int, int]] = []
    matches: list[PhraseMatch] = []
    for start_pos, match in scored:
        span = (start_pos, start_pos + width)
        if any(
            span[0] < other_end and span[1] > other_start
            for other_start, other_end in claimed
        ):
            continue
        claimed.append(span)
        matches.append(match)
    if near_sec is None:
        matches.sort(key=lambda m: (m.start_sec, m.end_sec))
    else:

        def _rank(m: PhraseMatch) -> tuple[int, float, float]:
            outside = 0
            if window_sec is not None and window_sec > 0:
                if not (
                    near_sec - window_sec
                    <= m.start_sec
                    <= near_sec + window_sec
                ):
                    outside = 1
            return (
                outside,
                abs(m.start_sec - float(near_sec)),
                m.start_sec,
            )

        matches.sort(key=_rank)
    return matches[: max(0, int(max_matches))]


def render_compact_script(
    transcript: EditedTranscript,
    *,
    include_sentence_times: bool = True,
) -> str:
    """Compact readable script: one line per sentence, no word times."""
    lines: list[str] = []
    for sentence in transcript.sentences:
        text = " ".join(
            " ".join(word.word.split()) for word in sentence.words
        ).strip()
        if not text:
            text = " ".join(str(sentence.text or "").split())
        if not text:
            continue
        if include_sentence_times:
            total = int(float(sentence.edited_start_sec))
            stamp = f"[{total // 60:02d}:{total % 60:02d}]"
            lines.append(f"{stamp} {text}")
        else:
            lines.append(text)
    return "\n".join(lines)


_PUNCT_ONLY = {",", ".", ";", ":", "!", "?", "%"}
_DECIMAL_JOIN = re.compile(r"^([.,])(\d.*)$")


def _clean_word_texts(
    words: list[EditedWord],
    replacements: dict[str, str],
) -> list[EditedWord]:
    """Glue broken decimals/punctuation; timestamps preserved."""
    cleaned: list[EditedWord] = []
    for original in words:
        word = original.model_copy(deep=True)
        if word.word in replacements:
            word.word = replacements[word.word]
        folded_key = " ".join(_match_tokens(word.word))
        if folded_key in replacements:
            word.word = replacements[folded_key]
        word.word = re.sub(
            r" +([,.;:!?%])", r"\1", word.word
        ).strip()
        if not word.word:
            continue
        if cleaned:
            prev = cleaned[-1]
            decimal = _DECIMAL_JOIN.match(word.word)
            if decimal and prev.word and prev.word[-1].isdigit():
                prev.word = prev.word + word.word
                prev.edited_end_sec = word.edited_end_sec
                prev.source_end_sec = word.source_end_sec
                continue
            if word.word in _PUNCT_ONLY:
                prev.word = prev.word + word.word
                prev.edited_end_sec = word.edited_end_sec
                prev.source_end_sec = word.source_end_sec
                continue
        cleaned.append(word)
    return cleaned


def _apply_glossary_terms(
    words: list[EditedWord],
    canonical_terms: list[list[str]],
) -> list[EditedWord]:
    """Rewrite folded matches to canonical glossary spellings."""
    folded_words = [
        " ".join(_match_tokens(word.word)) for word in words
    ]
    for canonical in canonical_terms:
        folded_term = _match_tokens(" ".join(canonical))
        width = len(folded_term)
        if not width:
            continue
        matched = False
        for start in range(0, len(words) - width + 1):
            if folded_words[start : start + width] == folded_term:
                if len(canonical) == width:
                    for offset, piece in enumerate(canonical):
                        words[start + offset].word = piece
                else:
                    words[start].word = " ".join(canonical)
                    for extra in words[start + 1 : start + width]:
                        extra.word = ""
                    words = [w for w in words if w.word]
                matched = True
                break
        if matched:
            folded_words = [
                " ".join(_match_tokens(word.word)) for word in words
            ]
            continue
        if width == 1 and len(canonical) == 1:
            _apply_fuzzy_glossary_token(
                words, folded_words, folded_term[0], canonical[0]
            )
            folded_words = [
                " ".join(_match_tokens(word.word)) for word in words
            ]
    return words


def _apply_fuzzy_glossary_token(
    words: list[EditedWord],
    folded_words: list[str],
    term_folded: str,
    canonical: str,
) -> None:
    if len(term_folded) < 4:
        return
    best_index: int | None = None
    best_ratio = 0.0
    second_ratio = 0.0
    for index, folded in enumerate(folded_words):
        if not folded or " " in folded:
            continue
        ratio = SequenceMatcher(None, term_folded, folded).ratio()
        if ratio > best_ratio:
            second_ratio = best_ratio
            best_ratio = ratio
            best_index = index
        elif ratio > second_ratio:
            second_ratio = ratio
    if (
        best_index is not None
        and best_ratio >= 0.82
        and best_ratio > second_ratio
    ):
        words[best_index].word = canonical


def _apply_multi_word_replacements(
    words: list[EditedWord],
    replacements: list[tuple[tuple[str, ...], str]],
) -> list[EditedWord]:
    """Apply multi-word replacements to word spans preserving timestamps."""
    result = words
    for key_tokens, value in replacements:
        width = len(key_tokens)
        if width < 2:
            continue
        index = 0
        while index <= len(result) - width:
            folded_span = tuple(
                " ".join(
                    _match_tokens(
                        _normalize_decimal_spaces(
                            str(result[index + offset].word)
                        )
                    )
                )
                for offset in range(width)
            )
            if folded_span != key_tokens:
                index += 1
                continue
            replacement = str(value).strip()
            pieces = replacement.split()
            if len(pieces) == width:
                for offset, piece in enumerate(pieces):
                    result[index + offset].word = piece
                index += width
                continue
            first = result[index]
            last = result[index + width - 1]
            first.word = replacement
            first.edited_end_sec = last.edited_end_sec
            first.source_end_sec = last.source_end_sec
            del result[index + 1 : index + width]
            index += 1
    return result


def _replace_folded_phrases(
    text: str,
    replacements: list[tuple[tuple[str, ...], str]],
) -> str:
    """Accent/case-insensitive phrase replacement preserving separators."""
    if not text or not replacements:
        return text
    matches = list(_TEXT_TOKEN_RE.finditer(text))
    if not matches:
        return text
    folded = [
        " ".join(_match_tokens(match.group(0))) for match in matches
    ]
    pieces: list[str] = []
    cursor = 0
    index = 0
    while index < len(matches):
        replaced = False
        for key_tokens, value in replacements:
            width = len(key_tokens)
            if index + width > len(matches):
                continue
            if tuple(folded[index : index + width]) != key_tokens:
                continue
            start = matches[index].start()
            end = matches[index + width - 1].end()
            pieces.append(text[cursor:start])
            pieces.append(str(value).strip())
            cursor = end
            index += width
            replaced = True
            break
        if not replaced:
            index += 1
    pieces.append(text[cursor:])
    return "".join(pieces)


def sanitize_transcript_text(
    transcript: EditedTranscript,
    *,
    glossary: Sequence[str] = (),
    replacements: dict[str, str] | None = None,
) -> EditedTranscript:
    """Fix broken decimals/punctuation and glossary spellings.

    Timestamps and sentence structure are preserved; only word and
    sentence texts change. Glossary matching is folded (accent/case
    insensitive) with a conservative fuzzy fallback for single
    tokens, rewriting matched words to the glossary spelling.
    """
    result = transcript.model_copy(deep=True)
    canonical_terms: list[list[str]] = []
    for term in glossary or ():
        parts = str(term).split()
        if parts:
            canonical_terms.append(parts)
    folded_replacements: dict[str, str] = {}
    for key, value in (replacements or {}).items():
        tokens = _match_tokens(str(key))
        if tokens:
            folded_replacements[" ".join(tokens)] = str(value)
    single_replacements = {
        key: value
        for key, value in folded_replacements.items()
        if " " not in key
    }
    multi_replacements = sorted(
        (
            (tuple(key.split()), value)
            for key, value in folded_replacements.items()
            if " " in key
        ),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    all_replacements = sorted(
        (
            (tuple(key.split()), value)
            for key, value in folded_replacements.items()
        ),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    for sentence in result.sentences:
        if sentence.words:
            sentence.words = _clean_word_texts(
                sentence.words, single_replacements
            )
            sentence.words = _apply_multi_word_replacements(
                sentence.words, multi_replacements
            )
            if canonical_terms:
                sentence.words = _apply_glossary_terms(
                    sentence.words, canonical_terms
                )
            sentence.text = " ".join(
                word.word for word in sentence.words
            )
        else:
            text = " ".join(str(sentence.text or "").split())
            text = re.sub(r" +([,.;:!?%])", r"\1", text)
            text = _replace_folded_phrases(text, all_replacements)
            for canonical in canonical_terms:
                folded_term = _match_tokens(" ".join(canonical))
                if folded_term:
                    text = _replace_folded_phrase(
                        text, folded_term, canonical
                    )
            sentence.text = text
    return result


def _replace_folded_phrase(
    text: str,
    folded_tokens: list[str],
    canonical: list[str],
) -> str:
    pattern = r"\b" + r"\s+".join(
        re.escape(token) for token in folded_tokens
    ) + r"\b"
    return re.sub(pattern, " ".join(canonical), text, flags=re.IGNORECASE)
````

## File: vf-core/src/vf_core/validator.py
````python
"""Final-project validation and attribution (CREDITS) generation.

Offline, read-only checks over a compiled ``.kdenlive`` plus its
JobState/manifests: structure (via ``validate_kdenlive_file``), zero
user filters carrying ``internal_added="237"``, every referenced file
present on disk, zero stray ``.mp4`` (mode ``2b``), the A1 loudness
summary from the audio manifest, and complete creator/license
attributions collected from the stage manifests.
"""

from __future__ import annotations

import json
import math
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .contracts import write_json_atomic
from .ffmpeg import probe_media, probe_webm_has_alpha
from .kdenlive import validate_kdenlive_file
from .scene_map import load_scene_map
from .workspace import resolve_project_root, uses_dados_layout, write_text_atomic

USER_FILTER_SERVICES = {
    "brightness",
    "crop",
    "fadein",
    "fadeout",
    "frei0r.c0rners",
    "qtblend",
    "volume",
}

_MEDIA_EXTENSIONS = {
    ".ass",
    ".flac",
    ".jpeg",
    ".jpg",
    ".m4a",
    ".mkv",
    ".mov",
    ".mp3",
    ".mp4",
    ".ogg",
    ".png",
    ".srt",
    ".wav",
    ".webm",
    ".webp",
}


def _resolve(raw: str, bases: list[Path]) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    candidates = [Path(base) / path for base in bases]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else path


def _property_text(parent: ET.Element, name: str) -> str:
    prop = parent.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _count_bad_user_filters(root: ET.Element | None) -> int:
    if root is None:
        return -1
    count = 0
    for element in root.iter("filter"):
        service = _property_text(element, "mlt_service")
        if service not in USER_FILTER_SERVICES:
            continue
        # Disabled auto-generated filters (e.g. the default volume
        # placeholder on every audio chain) legitimately carry
        # internal_added in native Kdenlive XML; only enabled,
        # user-editable filters must not.
        if _property_text(element, "disable") == "1":
            continue
        if _property_text(element, "internal_added") == "237":
            count += 1
    return count


def _looks_like_file(raw: str) -> bool:
    if not raw:
        return False
    if raw.startswith("file://"):
        return True
    suffix = Path(raw).suffix.lower()
    return suffix in _MEDIA_EXTENSIONS or "/" in raw or "\\" in raw


def _resource_local_path(raw: str, base_dir: Path) -> Path | None:
    if raw.startswith("file://"):
        parsed = urlparse(raw)
        local = unquote(parsed.path)
        if parsed.netloc and parsed.netloc not in {"", "localhost"}:
            local = f"//{parsed.netloc}{local}"
        return Path(local)
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base_dir / path


def _xml_referenced_paths(
    root: ET.Element | None,
    kdenlive_dir: Path,
    subtitle_file: str,
) -> list[Path]:
    seen: dict[str, Path] = {}
    if root is not None:
        for element in root.iter("property"):
            if element.get("name") != "resource":
                continue
            raw = (element.text or "").strip()
            if not _looks_like_file(raw):
                continue
            local = _resource_local_path(raw, kdenlive_dir)
            if local is not None:
                seen.setdefault(str(local), local)
    if subtitle_file:
        local = _resource_local_path(subtitle_file.strip(), kdenlive_dir)
        if local is not None:
            seen.setdefault(str(local), local)
    return list(seen.values())


def _load_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _float_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _bool_or_none(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _manifest_asset_paths(
    stage: str,
    manifest: dict[str, Any],
    manifest_dir: Path,
    bases: list[Path],
) -> list[tuple[str, list[Path]]]:
    references: list[tuple[str, list[Path]]] = []
    assets = manifest.get("assets")
    if isinstance(assets, list):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            raw = asset.get("path")
            if not isinstance(raw, str) or not raw:
                continue
            references.append((raw, [_resolve(raw, [manifest_dir, *bases])]))
    if stage == "audio":
        meta = manifest.get("meta")
        if isinstance(meta, dict):
            raw_wav = meta.get("dialogue_wav_path")
            if isinstance(raw_wav, str) and raw_wav:
                references.append(
                    (raw_wav, [_resolve(raw_wav, [manifest_dir, *bases])])
                )
    return references


def _audio_summary(
    manifests: list[tuple[str, Path, dict[str, Any]]],
) -> tuple[str, dict[str, Any]]:
    empty: dict[str, Any] = {
        "measured_lufs": None,
        "effective_lufs": None,
        "true_peak_dbtp": None,
        "target_reached": None,
        "dialogue_mode_used": None,
    }
    for stage, _path, manifest in manifests:
        if stage != "audio":
            continue
        meta = manifest.get("meta")
        merged: dict[str, Any] = dict(manifest)
        if isinstance(meta, dict):
            merged.update(meta)
        raw_mode = merged.get("dialogue_mode_used")
        if raw_mode is None:
            raw_mode = merged.get("dialogue_mode")
        dialogue_mode = (
            str(raw_mode) if isinstance(raw_mode, str) and raw_mode else None
        )
        return "present", {
            "measured_lufs": _float_or_none(merged.get("measured_lufs")),
            "effective_lufs": _float_or_none(merged.get("effective_lufs")),
            "true_peak_dbtp": _float_or_none(
                merged.get("true_peak_dbtp")
            ),
            "target_reached": _bool_or_none(merged.get("target_reached")),
            "dialogue_mode_used": dialogue_mode,
        }
    return "not_applicable", empty


def _license_requires_attribution(label: str) -> bool:
    normalized = " ".join(str(label or "").upper().split()).replace(
        " ", "-"
    )
    return (
        normalized.startswith("CC-BY")
        or normalized.startswith("BY-")
        or normalized == "BY"
    )


def _load_catalogs(
    bases: list[Path],
) -> dict[str, dict[str, Any]]:
    """Index broll/audio catalogs by resolved path and by basename."""
    catalogs: dict[str, dict[str, Any]] = {}
    seen_dirs: set[str] = set()
    for base in bases:
        catalog_dirs = [
            Path(base),
            Path(base) / "_dados" / "manifests",
            Path(base) / "_dados" / "assets" / "broll",
            Path(base) / "_dados" / "assets" / "audio",
        ]
        for catalog_dir in catalog_dirs:
            dir_key = str(Path(catalog_dir).expanduser())
            if dir_key in seen_dirs:
                continue
            seen_dirs.add(dir_key)
            for name in ("broll_catalog.json", "audio_catalog.json"):
                path = catalog_dir / name
                if not path.is_file():
                    continue
                try:
                    payload = _load_json_object(path.resolve())
                except (OSError, ValueError, json.JSONDecodeError):
                    continue
                for entry in payload.values():
                    if not isinstance(entry, dict):
                        continue
                    local = str(entry.get("local_path") or "")
                    if not local:
                        continue
                    resolved = os.path.normcase(
                        str(_resolve(local, [Path(base)]).resolve())
                    )
                    catalogs.setdefault(resolved, entry)
                    catalogs.setdefault(
                        f"name:{os.path.normcase(Path(local).name)}",
                        entry,
                    )
    return catalogs


def _catalog_lookup(
    entry_path: str,
    catalogs: dict[str, dict[str, Any]],
    bases: list[Path],
) -> dict[str, Any] | None:
    if not entry_path or not catalogs:
        return None
    resolved = os.path.normcase(
        str(_resolve(entry_path, bases).resolve())
    )
    hit = catalogs.get(resolved)
    if hit is not None:
        return hit
    return catalogs.get(
        f"name:{os.path.normcase(Path(entry_path).name)}"
    )


def _collect_attributions(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    catalogs: dict[str, dict[str, Any]] | None = None,
    catalog_bases: list[Path] | None = None,
) -> tuple[list[dict[str, str]], list[str]]:
    attributions: list[dict[str, str]] = []
    incomplete: list[str] = []
    for stage, _path, manifest in manifests:
        assets = manifest.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            entry = {
                "asset_id": str(asset.get("asset_id") or ""),
                "kind": str(asset.get("kind") or ""),
                "stage": stage,
                "path": str(asset.get("path") or ""),
                "creator": str(asset.get("creator") or ""),
                "license": str(asset.get("license") or ""),
                "license_version": str(asset.get("license_version") or ""),
                "provider": str(asset.get("provider") or ""),
                "source_url": str(asset.get("source_url") or ""),
            }
            if not entry["creator"] and catalogs:
                catalog_entry = _catalog_lookup(
                    entry["path"],
                    catalogs,
                    catalog_bases or [_path.parent],
                )
                if catalog_entry is not None:
                    entry["creator"] = str(
                        catalog_entry.get("creator") or entry["creator"]
                    )
                    if entry["license"] in {"", "unknown"}:
                        entry["license"] = str(
                            catalog_entry.get("license") or entry["license"]
                        )
                    entry["license_version"] = (
                        entry["license_version"]
                        or str(catalog_entry.get("license_version") or "")
                    )
                    entry["provider"] = str(
                        catalog_entry.get("provider")
                        or entry["provider"]
                    )
                    entry["source_url"] = (
                        entry["source_url"]
                        or str(catalog_entry.get("source_url") or "")
                    )
            attributions.append(entry)
            generated_exempt = (
                stage in {"captions", "motion"}
                and entry["license"].strip().casefold() == "generated"
            ) or (
                entry["kind"].strip().casefold()
                in {"captions", "subtitle", "subtitles"}
                or entry["asset_id"] == "captions_ass"
                or entry["provider"].strip().casefold()
                in {"generated", "vf-captions", "vf-motion"}
                or entry["license"].strip().casefold()
                in {"generated", "local_curated"}
            )
            provider_exempt = entry["provider"].strip().casefold() in {
                "local",
                "generated",
                "vf-captions",
                "vf-motion",
            }
            unknown_license = entry["license"].strip().casefold() in {
                "",
                "unknown",
            }
            if (
                not generated_exempt
                and not provider_exempt
                and unknown_license
            ) or (
                _license_requires_attribution(entry["license"])
                and not entry["creator"]
                and not provider_exempt
                and not generated_exempt
            ):
                incomplete.append(entry["asset_id"] or entry["path"])
    return attributions, incomplete


def _md_cell(value: str) -> str:
    return value.replace("|", "/").strip() or "—"


def _credits_markdown(
    attributions: list[dict[str, str]],
    kdenlive_name: str,
) -> str:
    lines = [
        f"# Créditos — {kdenlive_name}",
        "",
        "Gerado por `vf-core validate-project` a partir dos manifestos",
        "do job (creator/license/license_version/source_url por asset).",
        "",
    ]
    if not attributions:
        lines.append("_Nenhum asset registrado nos manifestos._")
        lines.append("")
        return "\n".join(lines)
    lines.extend(
        [
            "| Arquivo | Asset | Criador | Licença | Versão | Provedor | Fonte |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    seen_credits: set[tuple[str, str, str]] = set()
    for entry in attributions:
        resolved_key = (
            str(Path(entry["path"]).expanduser().resolve())
            if entry["path"]
            else ""
        )
        credit_key = (
            resolved_key,
            entry["license"],
            entry["creator"],
        )
        if credit_key in seen_credits:
            continue
        seen_credits.add(credit_key)
        filename = Path(entry["path"]).name or entry["path"]
        source = entry["source_url"]
        source_cell = (
            f"[{_md_cell(source)}]({source})" if source else "—"
        )
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{_md_cell(filename)}`",
                    _md_cell(entry["asset_id"]),
                    _md_cell(entry["creator"]),
                    _md_cell(entry["license"]),
                    _md_cell(entry["license_version"]),
                    _md_cell(entry["provider"]),
                    source_cell,
                ]
            )
            + " |"
        )
    lines.append("")
    return "\n".join(lines)


def _xml_filter_property(element: ET.Element, name: str) -> str:
    for prop in element.findall("property"):
        if prop.get("name") == name:
            return prop.text or ""
    return ""


def _rect_values(rect_text: str) -> tuple[float, float, float, float] | None:
    first = rect_text.split(";")[0]
    values = first.split("=", 1)[-1].split()
    if len(values) < 4:
        return None
    try:
        return (
            float(values[0]),
            float(values[1]),
            float(values[2]),
            float(values[3]),
        )
    except ValueError:
        return None


def _v1_entries(root: ET.Element) -> list[ET.Element]:
    """Entries of the first (V1) video tractor, as before."""
    playlists_by_id = {
        playlist.get("id"): playlist
        for playlist in root.findall("playlist")
    }
    v1_playlists: list[ET.Element] = []
    for tractor in root.findall("tractor"):
        track_elems = tractor.findall("track")
        if not track_elems:
            continue
        if any(track.get("hide") == "video" for track in track_elems):
            continue
        v1_playlists = [
            playlists_by_id[track.get("producer")]
            for track in track_elems
            if track.get("producer") in playlists_by_id
        ]
        break
    entries: list[ET.Element] = []
    if v1_playlists:
        for playlist in v1_playlists:
            entries.extend(playlist.findall("entry"))
    else:
        entries = root.findall(".//playlist/entry")
    return entries


def _producer_resources(root: ET.Element) -> dict[str, str]:
    resources: dict[str, str] = {}
    for tag in ("chain", "producer"):
        for element in root.findall(f".//{tag}"):
            element_id = element.get("id") or ""
            if not element_id or element_id in resources:
                continue
            for prop in element.findall("property"):
                if prop.get("name") == "resource" and prop.text:
                    resources[element_id] = prop.text.strip()
                    break
    return resources


def _video_track_clip_counts(root: ET.Element | None) -> list[int]:
    """Per-video-track clip counts in the order tracks appear in XML."""
    if root is None:
        return []
    playlists = {
        playlist.get("id"): playlist
        for playlist in root.findall("playlist")
    }
    counts: list[int] = []
    for tractor in root.findall("tractor"):
        track_elems = tractor.findall("track")
        if not track_elems:
            continue
        if _property_text(tractor, "kdenlive:audio_track") == "1":
            continue
        if _property_text(tractor, "kdenlive:projectTractor") == "1":
            continue
        if not any(track.get("hide") for track in track_elems):
            continue
        total = 0
        for track in track_elems:
            playlist = playlists.get(track.get("producer", ""))
            if playlist is not None:
                total += len(playlist.findall("entry"))
        counts.append(total)
    return counts


def _load_scene_segments(
    job: dict[str, Any],
    job_path: Path,
    bases: list[Path],
) -> list[Any]:
    """Resolve ``scene_map.json`` segments from job metadata or sibling paths."""
    candidates: list[Path] = []
    raw = str(job.get("scene_map_path") or "") if isinstance(job, dict) else ""
    resolve_bases = [job_path.parent, *bases]
    if raw:
        raw_path = Path(raw).expanduser()
        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            candidates.extend(base / raw_path for base in resolve_bases)
    for base in resolve_bases:
        candidates.append(base / "scene_map.json")
        candidates.append(base / "_dados" / "state" / "scene_map.json")
    seen: set[str] = set()
    for candidate in candidates:
        try:
            key = os.path.normcase(str(candidate.resolve()))
        except OSError:
            key = os.path.normcase(str(candidate))
        if key in seen:
            continue
        seen.add(key)
        if not candidate.is_file():
            continue
        try:
            scene_map = load_scene_map(candidate)
        except (OSError, ValueError):
            continue
        if scene_map is not None:
            return list(scene_map.segments)
    return []


def _short_framing_checks(
    root: ET.Element | None,
    *,
    kdenlive_dir: Path | None = None,
    asset_dims: dict[str, tuple[int, int]] | None = None,
) -> tuple[bool, bool]:
    """Return ``(letterbox_detected, double_crop_detected)``.

    Portrait projects only, V1 clips only. Letterbox: a
    landscape V1 clip with ``avfilter.crop`` but no full-height
    cover qtblend wide enough (``rect_w >= canvas_h * src_w /
    src_h * 0.90``) -- partial-height cover rects (legitimate
    split-screen presenter) never trigger it. Double crop:
    ``>= 2`` simultaneous qtblends or ``rect_w > 4 * canvas_w``.
    """
    if root is None:
        return False, False
    profile = root.find("profile")
    if profile is None:
        return False, False
    try:
        canvas_w = int(profile.get("width") or 0)
        canvas_h = int(profile.get("height") or 0)
    except (TypeError, ValueError):
        return False, False
    if canvas_w <= 0 or canvas_h <= canvas_w:
        return False, False
    dims_by_key = dict(asset_dims or {})
    resources = _producer_resources(root)
    probed: dict[str, tuple[int, int] | None] = {}

    def _dims_for(entry: ET.Element) -> tuple[int, int] | None:
        producer_id = entry.get("producer") or ""
        raw = resources.get(producer_id, "")
        if not raw:
            return None
        local = _resource_local_path(
            raw, kdenlive_dir or Path(".")
        )
        if local is None:
            return None
        key = os.path.normcase(str(local.resolve()))
        if key in dims_by_key:
            return dims_by_key[key]
        name_key = f"name:{os.path.normcase(local.name)}"
        if name_key in dims_by_key:
            return dims_by_key[name_key]
        if key not in probed:
            probed[key] = None
            if kdenlive_dir is not None and local.is_file():
                try:
                    probe = probe_media(local)
                    probed[key] = (int(probe.width), int(probe.height))
                except Exception:  # noqa: BLE001 - dims are best-effort
                    probed[key] = None
        return probed[key]

    letterbox = False
    double_crop = False
    for entry in _v1_entries(root):
        has_crop = False
        rects: list[tuple[float, float, float, float]] = []
        for item in entry.findall("filter"):
            service = _xml_filter_property(item, "mlt_service")
            if service == "avfilter.crop":
                has_crop = True
            elif service == "qtblend":
                parsed = _rect_values(
                    _xml_filter_property(item, "rect")
                )
                if parsed is not None:
                    rects.append(parsed)
        if len(rects) >= 2 or any(
            rect_w > 4.0 * canvas_w for _x, _y, rect_w, _h in rects
        ):
            double_crop = True
        if not has_crop:
            continue
        dims = _dims_for(entry)
        if dims is None or dims[0] <= dims[1]:
            continue
        required_w = canvas_h * dims[0] / dims[1] * 0.90
        full_height_rects = [
            rect for rect in rects if rect[3] >= 0.9 * canvas_h
        ]
        if not rects:
            letterbox = True
        elif full_height_rects and all(
            rect[2] < required_w for rect in full_height_rects
        ):
            letterbox = True
    return letterbox, double_crop


def _short_double_crop_detected(root: ET.Element | None) -> bool:
    """True when a portrait V1 clip stacks multiple cover transforms."""
    return _short_framing_checks(root)[1]


def _base_asset_dims(
    job: dict[str, Any],
    bases: list[Path],
) -> dict[str, tuple[int, int]]:
    raw = str(job.get("base_timeline_path") or "")
    if not raw:
        return {}
    base_path = _resolve(raw, bases)
    if not base_path.is_file():
        return {}
    try:
        payload = _load_json_object(base_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    dims: dict[str, tuple[int, int]] = {}
    for asset in payload.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        asset_path = str(asset.get("path") or "")
        try:
            width = int(asset.get("width") or 0)
            height = int(asset.get("height") or 0)
        except (TypeError, ValueError):
            continue
        if width <= 0 or height <= 0:
            continue
        resolved = _resolve(asset_path, [base_path.parent, *bases])
        dims[os.path.normcase(str(resolved.resolve()))] = (width, height)
        dims[f"name:{os.path.normcase(Path(asset_path).name)}"] = (
            width,
            height,
        )
    return dims


def _dark_channel_stats(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    job: dict[str, Any],
    job_path: Path,
) -> tuple[float, int]:
    """Return (broll coverage %, uncovered-gap count) for hide_v1 jobs."""
    intervals: list[tuple[float, float]] = []
    max_end = 0.0
    for stage, _path, payload in manifests:
        if stage != "broll":
            continue
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict) or asset.get("approved") is False:
                continue
            try:
                start = float(asset.get("start_sec") or 0.0)
                end = float(asset.get("end_sec") or 0.0)
            except (TypeError, ValueError):
                continue
            if end > start:
                intervals.append((start, end))
                max_end = max(max_end, end)
    span = max_end
    base_raw = str(job.get("base_timeline_path") or "")
    if base_raw:
        base_path = _resolve(
            base_raw,
            [resolve_project_root(job_path), job_path.parent],
        )
        if base_path.is_file():
            try:
                base_payload = _load_json_object(base_path)
                span = max(
                    span,
                    float(base_payload.get("edited_duration_sec") or 0.0),
                )
            except (OSError, ValueError, json.JSONDecodeError):
                pass
    if span <= 0:
        return 0.0, 0
    merged: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        start = max(0.0, start)
        end = min(span, end)
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    covered = sum(end - start for start, end in merged)
    gaps = 0
    cursor = 0.0
    for start, end in merged:
        if start > cursor + 1e-9:
            gaps += 1
        cursor = max(cursor, end)
    if cursor < span - 1e-9:
        gaps += 1
    return covered / span * 100.0, gaps


def _same_text_behind_v3_v4(
    v3_entry: dict[str, Any],
    v4_entry: dict[str, Any],
) -> bool:
    v4_meta = v4_entry.get("meta")
    if not isinstance(v4_meta, dict) or not bool(
        v4_meta.get("text_behind_presenter")
    ):
        return False
    v3_id = str(v3_entry.get("asset_id") or "")
    v4_id = str(v4_entry.get("asset_id") or "")
    if v4_id == f"{v3_id}_fg":
        return True
    if str(v4_meta.get("parent_asset_id") or "") == v3_id:
        return True
    v3_meta = v3_entry.get("meta")
    if not isinstance(v3_meta, dict):
        return False
    aligned_times = (
        abs(float(v3_entry["start_sec"]) - float(v4_entry["start_sec"]))
        <= 0.15
        and abs(float(v3_entry["end_sec"]) - float(v4_entry["end_sec"]))
        <= 0.15
    )
    return aligned_times and (
        str(v3_meta.get("kind") or "") == "text_behind"
        or bool(v3_meta.get("text_behind"))
    )


def _editorial_checks(
    manifests: list[tuple[str, Path, dict[str, Any]]],
    bases: list[Path],
    *,
    scene_segments: list[Any] | None = None,
) -> dict[str, Any]:
    """Editorial sanity checks over motion/broll manifests.

    Verifies real alpha on motion WebMs, duplicated B-roll
    sources, 45 s window coverage (video/image) and V3/V4
    graphic overlaps.
    """
    motion_missing_alpha: list[str] = []
    source_counts: dict[str, int] = {}
    broll_source_keys: set[str] = set()
    motion_source_keys: set[str] = set()
    broll_assets: list[dict[str, Any]] = []
    broll_anchor_lead_warnings: list[str] = []
    v3_assets: list[dict[str, Any]] = []
    v4_assets: list[dict[str, Any]] = []
    max_end = 0.0
    for stage, manifest_path, payload in manifests:
        assets = payload.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            if asset.get("approved") is False:
                continue
            try:
                start = float(asset.get("start_sec") or 0.0)
                end = float(asset.get("end_sec") or 0.0)
            except (TypeError, ValueError):
                continue
            max_end = max(max_end, end)
            asset_id = str(asset.get("asset_id") or "")
            raw_path = str(asset.get("path") or "")
            if stage == "motion":
                if raw_path:
                    _resolved_motion = _resolve(
                        raw_path, [manifest_path.parent, *bases]
                    )
                    motion_source_keys.add(
                        os.path.normcase(
                            str(_resolved_motion.resolve())
                        )
                    )
                if raw_path.casefold().endswith(".webm"):
                    resolved = _resolve(
                        raw_path, [manifest_path.parent, *bases]
                    )
                    if resolved.is_file() and not probe_webm_has_alpha(
                        resolved
                    ):
                        motion_missing_alpha.append(
                            asset_id or resolved.name
                        )
                try:
                    z_hint = int(asset.get("z_hint", 20))
                except (TypeError, ValueError):
                    z_hint = 20
                meta = asset.get("meta")
                entry = {
                    "asset_id": asset_id,
                    "start_sec": start,
                    "end_sec": end,
                    "meta": meta if isinstance(meta, dict) else {},
                }
                if 15 <= z_hint <= 25:
                    v3_assets.append(entry)
                elif z_hint >= 26:
                    v4_assets.append(entry)
            elif stage == "broll":
                broll_assets.append(asset)
                if raw_path:
                    resolved = _resolve(
                        raw_path, [manifest_path.parent, *bases]
                    )
                    key = os.path.normcase(str(resolved.resolve()))
                    source_counts[key] = source_counts.get(key, 0) + 1
                    broll_source_keys.add(key)
                _meta = asset.get("meta")
                if isinstance(_meta, dict):
                    _lead = _float_or_none(_meta.get("anchor_lead_sec"))
                    if _lead is not None and _lead > 1.0:
                        broll_anchor_lead_warnings.append(
                            asset_id or raw_path
                        )
    windows_total = int(math.ceil(max_end / 45.0)) if max_end > 0 else 0
    windows_with_video = 0
    windows_with_image = 0
    screen_intervals: list[tuple[float, float]] = []
    for segment in scene_segments or ():
        if isinstance(segment, dict):
            is_screen = bool(segment.get("is_screen_recording"))
            raw_start = segment.get("start_sec")
            raw_end = segment.get("end_sec")
        else:
            is_screen = bool(
                getattr(segment, "is_screen_recording", False)
            )
            raw_start = getattr(segment, "start_sec", 0.0)
            raw_end = getattr(segment, "end_sec", 0.0)
        if not is_screen or isinstance(raw_start, bool):
            continue
        if isinstance(raw_end, bool):
            continue
        try:
            seg_start = float(raw_start)
            seg_end = float(raw_end)
        except (TypeError, ValueError):
            continue
        if seg_end > seg_start:
            screen_intervals.append((seg_start, seg_end))
    screen_intervals.sort()
    screen_skipped = 0
    for window_index in range(windows_total):
        win_start = window_index * 45.0
        win_end = win_start + 45.0
        kinds = {
            str(asset.get("kind") or "")
            for asset in broll_assets
            if float(asset.get("start_sec") or 0.0) < win_end
            and float(asset.get("end_sec") or 0.0) > win_start
        }
        if "video" in kinds:
            windows_with_video += 1
        if "image" in kinds:
            windows_with_image += 1
        if not screen_intervals:
            continue
        cover_end = min(win_end, max_end) if max_end > win_start else win_end
        if cover_end <= win_start + 1e-9:
            continue
        clipped = sorted(
            (max(seg_start, win_start), min(seg_end, cover_end))
            for seg_start, seg_end in screen_intervals
            if min(seg_end, cover_end) > max(seg_start, win_start)
        )
        covered = 0.0
        cur_start: float | None = None
        cur_end = 0.0
        for seg_start, seg_end in clipped:
            if cur_start is None:
                cur_start, cur_end = seg_start, seg_end
            elif seg_start <= cur_end + 1e-9:
                cur_end = max(cur_end, seg_end)
            else:
                covered += cur_end - cur_start
                cur_start, cur_end = seg_start, seg_end
        if cur_start is not None:
            covered += cur_end - cur_start
        if covered >= (cover_end - win_start) - 1e-6:
            screen_skipped += 1
    overlaps: list[dict[str, Any]] = []
    for v3_entry in v3_assets:
        for v4_entry in v4_assets:
            if _same_text_behind_v3_v4(v3_entry, v4_entry):
                continue
            v3_start = float(v3_entry["start_sec"])
            v3_end = float(v3_entry["end_sec"])
            v4_start = float(v4_entry["start_sec"])
            v4_end = float(v4_entry["end_sec"])
            overlap_start = max(v3_start, v4_start)
            overlap_end = min(v3_end, v4_end)
            if overlap_end > overlap_start:
                overlaps.append(
                    {
                        "v3_asset_id": v3_entry["asset_id"],
                        "v4_asset_id": v4_entry["asset_id"],
                        "start_sec": round(overlap_start, 6),
                        "end_sec": round(overlap_end, 6),
                    }
                )
    return {
        "motion_alpha_ok": not motion_missing_alpha,
        "motion_missing_alpha": motion_missing_alpha,
        "broll_duplicate_sources": sorted(
            path for path, count in source_counts.items() if count > 1
        ),
        "cross_stage_duplicate_sources": sorted(
            broll_source_keys & motion_source_keys
        ),
        "broll_windows_total": windows_total,
        "broll_windows_with_video": windows_with_video,
        "broll_windows_with_image": windows_with_image,
        "broll_windows_screen_skipped": screen_skipped,
        "broll_windows_eligible": max(0, windows_total - screen_skipped),
        "broll_anchor_lead_warnings": sorted(
            set(broll_anchor_lead_warnings)
        ),
        "v3_v4_graphic_overlaps": overlaps,
    }


def validate_final_project(
    kdenlive_path: Path,
    job_state_path: Path,
    *,
    output_dir: Path | None = None,
    require_zero_mp4: bool = True,
    write_reports: bool = True,
    strict_editorial: bool = False,
) -> dict[str, Any]:
    """Validate a final cumulative project and (optionally) write reports.

    Never raises for validation failures: every failed check is
    reported in the returned dict with ``ok=False`` plus ``errors``.
    """
    kdenlive = Path(kdenlive_path).expanduser().resolve()
    job_path = Path(job_state_path).expanduser().resolve()
    out_dir = (
        Path(output_dir).expanduser().resolve()
        if output_dir is not None
        else kdenlive.parent
    )
    errors: list[str] = []
    warnings: list[str] = []

    job: dict[str, Any] = {}
    job_ok = True
    try:
        job = _load_json_object(job_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        job_ok = False
        errors.append(f"job_state_unreadable: {exc}")

    project_root = resolve_project_root(job_path)

    root: ET.Element | None = None
    if kdenlive.is_file():
        try:
            root = ET.parse(kdenlive).getroot()
        except (ET.ParseError, OSError) as exc:
            errors.append(f"invalid_kdenlive_xml: {exc}")
            root = None

    kdenlive_report: dict[str, Any] | None = None
    kdenlive_ok = True
    try:
        kdenlive_report = validate_kdenlive_file(
            kdenlive, parsed_root=root
        )
        if kdenlive_report.get("ok") is not True:
            kdenlive_ok = False
            errors.append("kdenlive_validation_failed")
    except (OSError, ValueError) as exc:
        kdenlive_ok = False
        errors.append(f"invalid_kdenlive_file: {exc}")

    bad_filters = _count_bad_user_filters(root)
    internal_added_ok = bad_filters == 0
    if not internal_added_ok:
        errors.append(
            "user_filters_with_internal_added_237: "
            f"{bad_filters if bad_filters >= 0 else 'unparseable'}"
        )

    subtitle_file = ""
    if kdenlive_report is not None:
        subtitle_file = str(kdenlive_report.get("subtitle_file") or "")

    missing: list[str] = []
    checked = 0
    for local in _xml_referenced_paths(root, kdenlive.parent, subtitle_file):
        checked += 1
        if not local.is_file():
            missing.append(str(local))

    manifests: list[tuple[str, Path, dict[str, Any]]] = []
    raw_manifests = job.get("manifests")
    manifest_map: dict[str, str] = (
        {str(k): str(v) for k, v in raw_manifests.items()}
        if isinstance(raw_manifests, dict)
        else {}
    )
    audio_manifest_declared = "audio" in manifest_map
    referenced_mp4: set[Path] = set()
    motion_mp4_names: set[str] = set()
    for stage, raw_path in manifest_map.items():
        manifest_path = _resolve(
            raw_path, [project_root, job_path.parent]
        )
        checked += 1
        if not manifest_path.is_file():
            missing.append(str(manifest_path))
            errors.append(f"manifest_missing: {stage}: {manifest_path}")
            continue
        try:
            payload = _load_json_object(manifest_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"manifest_unreadable: {stage}: {exc}")
            continue
        manifests.append((stage, manifest_path, payload))
        if stage == "motion":
            for _asset in payload.get("assets") or []:
                if isinstance(_asset, dict):
                    _raw = str(_asset.get("path") or "")
                    if _raw.casefold().endswith(".mp4"):
                        motion_mp4_names.add(
                            os.path.normcase(Path(_raw).name)
                        )
        for raw_ref, candidates in _manifest_asset_paths(
            stage,
            payload,
            manifest_path.parent,
            [
                project_root,
                job_path.parent,
                kdenlive.parent,
                out_dir,
            ],
        ):
            checked += 1
            for candidate in candidates:
                if candidate.suffix.lower() == ".mp4":
                    referenced_mp4.add(candidate.resolve())
            if not any(candidate.is_file() for candidate in candidates):
                missing.append(raw_ref)
    files_ok = not missing
    if missing:
        errors.append(f"missing_referenced_files: {len(missing)}")

    source_video = str(job.get("source_video") or "")
    source_resolved = (
        _resolve(
            source_video, [project_root, job_path.parent]
        ).resolve()
        if source_video
        else None
    )
    mp4_files: list[str] = []
    if out_dir.is_dir():
        for candidate in sorted(out_dir.rglob("*")):
            if candidate.suffix.lower() != ".mp4" or not candidate.is_file():
                continue
            if (
                source_resolved is not None
                and candidate.resolve() == source_resolved
            ):
                continue
            if candidate.resolve() in referenced_mp4:
                continue
            if os.path.normcase(candidate.name) in motion_mp4_names:
                continue
            try:
                rel_parts = candidate.relative_to(out_dir).parts
            except ValueError:
                rel_parts = ()
            if rel_parts[:1] in {
                ("broll_pool",),
                ("audio_pool",),
                ("cache",),
            } or rel_parts[:2] in {
                ("assets", "broll"),
                ("assets", "motion"),
            }:
                continue
            try:
                mp4_files.append(
                    candidate.relative_to(out_dir).as_posix()
                )
            except ValueError:
                mp4_files.append(str(candidate))
    mp4_ok = not require_zero_mp4 or not mp4_files
    if not mp4_ok:
        errors.append(f"unexpected_mp4_files: {len(mp4_files)}")

    if audio_manifest_declared and not any(
        stage == "audio" for stage, _path, _payload in manifests
    ):
        audio_check = "missing"
        _ignored_check, audio = _audio_summary(manifests)
    else:
        audio_check, audio = _audio_summary(manifests)
    if audio_check == "missing":
        warnings.append("audio manifest declared but missing/unreadable")

    catalogs = _load_catalogs(
        [project_root, job_path.parent, kdenlive.parent, out_dir]
    )
    attributions, incomplete = _collect_attributions(
        manifests,
        catalogs,
        [project_root, job_path.parent, kdenlive.parent, out_dir],
    )
    video_track_roles: dict[str, str] = {}
    video_track_count = (
        int(kdenlive_report.get("video_tracks") or 0)
        if kdenlive_report is not None
        else 0
    )
    _video_track_clips = _video_track_clip_counts(root)
    if video_track_count <= 0 and _video_track_clips:
        video_track_count = len(_video_track_clips)
    _z_by_band: dict[str, bool] = {}
    for _stage, _mpath, _payload in manifests:
        _assets = _payload.get("assets")
        if not isinstance(_assets, list):
            continue
        for _asset in _assets:
            if not isinstance(_asset, dict):
                continue
            try:
                _z = int(_asset.get("z_hint", 10))
            except (TypeError, ValueError):
                continue
            if 1 <= _z <= 14:
                _z_by_band["V2"] = True
            elif 15 <= _z <= 25:
                _z_by_band["V3"] = True
            if _z >= 30 and str(_asset.get("kind") or "") in {
                "video",
                "image",
                "card",
            }:
                _z_by_band["V4"] = True
    if video_track_count > 0:
        video_track_roles["V1"] = "source"
    for _track_number in range(2, video_track_count + 1):
        _track_key = f"V{_track_number}"
        if _track_key == "V2":
            video_track_roles[_track_key] = (
                "broll" if _z_by_band.get("V2") else "unused"
            )
        elif _track_key == "V3":
            video_track_roles[_track_key] = (
                "graphics" if _z_by_band.get("V3") else "unused"
            )
        elif _track_key == "V4":
            _has_v4_clips = (
                len(_video_track_clips) >= 4
                and _video_track_clips[3] > 0
            )
            video_track_roles[_track_key] = (
                "presenter_matte"
                if (_z_by_band.get("V4") or _has_v4_clips)
                else "unused"
            )
        else:
            video_track_roles[_track_key] = "unused"
    if _z_by_band.get("V2"):
        video_track_roles["V2"] = "broll"
    if _z_by_band.get("V3"):
        video_track_roles["V3"] = "graphics"
    _v4_has_clips = (
        len(_video_track_clips) >= 4 and _video_track_clips[3] > 0
    )
    video_track_roles["V4"] = (
        "presenter_matte"
        if (_z_by_band.get("V4") or _v4_has_clips)
        else "unused"
    )
    if incomplete:
        warnings.append(
            "incomplete_attributions: " + ", ".join(incomplete)
        )
    _editorial_bases = [
        project_root,
        job_path.parent,
        kdenlive.parent,
        out_dir,
    ]
    editorial_checks = _editorial_checks(
        manifests,
        _editorial_bases,
        scene_segments=_load_scene_segments(
            job, job_path, _editorial_bases
        ),
    )
    if editorial_checks["motion_missing_alpha"]:
        warnings.append("motion_webm_missing_alpha")
    if editorial_checks.get("cross_stage_duplicate_sources"):
        warnings.append("cross_stage_duplicate_source")
    _letterbox, _double_crop = _short_framing_checks(
        root,
        kdenlive_dir=kdenlive.parent,
        asset_dims=_base_asset_dims(
            job,
            [project_root, job_path.parent, kdenlive.parent, out_dir],
        ),
    )
    editorial_checks["short_letterbox_crop_detected"] = _letterbox
    editorial_checks["short_double_crop_detected"] = _double_crop
    _hide_v1_job = bool(job.get("hide_v1")) if isinstance(job, dict) else False
    _coverage_pct, _black_gaps = (
        _dark_channel_stats(manifests, job, job_path)
        if _hide_v1_job
        else (100.0, 0)
    )
    editorial_checks["dark_channel_coverage_pct"] = round(
        _coverage_pct, 2
    )
    editorial_checks["dark_channel_black_gaps"] = _black_gaps
    _dark_blocked = bool(
        _hide_v1_job and (_coverage_pct < 99.0 or _black_gaps > 0)
    )
    if _dark_blocked:
        warnings.append("dark_channel_black_gaps")
        errors.append("dark_channel_incomplete_coverage")
    if editorial_checks["short_double_crop_detected"]:
        errors.append("short_double_crop_detected")
    if editorial_checks["short_letterbox_crop_detected"]:
        errors.append("short_letterbox_crop_detected")

    ok = bool(
        job_ok
        and kdenlive_ok
        and internal_added_ok
        and files_ok
        and mp4_ok
        and not editorial_checks["short_double_crop_detected"]
        and not editorial_checks["short_letterbox_crop_detected"]
        and not _dark_blocked
        and not (
            strict_editorial
            and editorial_checks["motion_missing_alpha"]
        )
    )

    report_path: Path | None = None
    credits_path: Path | None = None
    if write_reports:
        reports_dir = (
            out_dir / "_dados" / "relatorios"
            if uses_dados_layout(out_dir, job)
            else out_dir
        )
        report_path = reports_dir / "final_validation_report.json"
        credits_path = reports_dir / "CREDITS.md"

    result: dict[str, Any] = {
        "ok": ok,
        "kdenlive_path": str(kdenlive),
        "job_state_path": str(job_path),
        "output_dir": str(out_dir),
        "kdenlive_ok": kdenlive_ok,
        "kdenlive_validation": kdenlive_report,
        "internal_added_user_filters": bad_filters,
        "internal_added_ok": internal_added_ok,
        "referenced_files_checked": checked,
        "missing_files": missing,
        "missing_files_count": len(missing),
        "files_ok": files_ok,
        "mp4_count": len(mp4_files),
        "mp4_files": mp4_files,
        "mp4_ok": mp4_ok,
        "video_track_roles": video_track_roles,
        "audio_check": audio_check,
        "audio": audio,
        "audio_loudness": dict(audio),
        "attributions": attributions,
        "incomplete_attributions": incomplete,
        "attributions_complete": not incomplete,
        "editorial_checks": editorial_checks,
        "errors": errors,
        "warnings": warnings,
        "report_path": str(report_path) if report_path else None,
        "credits_path": str(credits_path) if credits_path else None,
    }

    if write_reports and report_path is not None and credits_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(
            credits_path,
            _credits_markdown(attributions, kdenlive.name),
        )
        write_json_atomic(report_path, result)
    return result


FinalValidationReport = dict[str, Any]


def build_validation_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Compact summary payload with unified counters and audio loudness."""
    editorial = result.get("editorial_checks")
    checks = editorial if isinstance(editorial, dict) else {}
    missing_files = result.get("missing_files")
    missing_count = result.get("missing_files_count")
    if not isinstance(missing_count, int) or isinstance(missing_count, bool):
        missing_count = (
            len(missing_files) if isinstance(missing_files, list) else 0
        )
    audio_loudness = result.get("audio_loudness")
    if not isinstance(audio_loudness, dict):
        audio_loudness = result.get("audio")
    if not isinstance(audio_loudness, dict):
        audio_loudness = {
            "measured_lufs": None,
            "effective_lufs": None,
            "true_peak_dbtp": None,
            "target_reached": None,
            "dialogue_mode_used": None,
        }
    return {
        "ok": result.get("ok"),
        "mp4_count": result.get("mp4_count"),
        "missing_files_count": missing_count,
        "attributions_complete": result.get("attributions_complete"),
        "incomplete_attributions": result.get("incomplete_attributions"),
        "audio_loudness": audio_loudness,
        "editorial_checks": editorial,
        "motion_alpha_ok": checks.get("motion_alpha_ok"),
        "v3_v4_graphic_overlaps": checks.get("v3_v4_graphic_overlaps"),
        "broll_duplicate_sources": checks.get("broll_duplicate_sources"),
        "cross_stage_duplicate_sources": checks.get(
            "cross_stage_duplicate_sources"
        ),
        "dark_channel_coverage_pct": checks.get(
            "dark_channel_coverage_pct"
        ),
        "dark_channel_black_gaps": checks.get("dark_channel_black_gaps"),
        "short_double_crop_detected": checks.get(
            "short_double_crop_detected"
        ),
        "report_path": result.get("report_path"),
        "credits_path": result.get("credits_path"),
    }
````

## File: vf-core/src/vf_core/video_cache.py
````python
"""Shared per-video cache (``_vf_cache/``) reused across projects.

One Whisper/decupagem/scene-map/dialogue analysis per source
video, keyed by a deterministic fingerprint of the file bytes, so
every format/project derived from the same video reuses the same
verified base instead of re-running the expensive stages.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Literal

from .contracts import JobState, write_json_atomic

_FINGERPRINT_CHUNK = 1_048_576

_SHARED_CACHE_DISABLED_VALUES = {"1", "true", "yes", "on"}

_PRUNE_MARKER_DIRS = ("cut_work", "base_export", "audio_cache")


def is_shared_cache_disabled() -> bool:
    """True when ``VF_STUDIO_DISABLE_SHARED_CACHE`` opts out of ``_vf_cache/``."""
    value = os.environ.get(
        "VF_STUDIO_DISABLE_SHARED_CACHE", ""
    ).strip().casefold()
    return value in _SHARED_CACHE_DISABLED_VALUES


def compute_video_fingerprint(video_path: Path) -> str:
    """SHA-256 streaming of the whole ``video_path`` file (1 MiB blocks).

    Independent of ``mtime_ns``, path or file name: the same bytes
    copied elsewhere hash identically, and flipping a single byte
    anywhere in the file changes the fingerprint.
    """
    path = Path(video_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"video_not_found: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_FINGERPRINT_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def video_cache_dir_name(video_path: Path, fingerprint: str) -> str:
    stem = Path(video_path).stem or "video"
    return f"{stem}_{fingerprint[:12]}"


def resolve_video_cache_dir(video_path: Path) -> Path:
    """``$VF_STUDIO_VIDEO_CACHE_DIR/<stem>_<fp12>`` or beside the video."""
    video = Path(video_path).expanduser()
    fingerprint = compute_video_fingerprint(video)
    name = video_cache_dir_name(video, fingerprint)
    env_value = os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
    if env_value:
        return Path(env_value).expanduser() / name
    return video.resolve().parent / "_vf_cache" / name


def video_cache_index_path(cache_dir: Path) -> Path:
    return Path(cache_dir) / "cache_index.json"


def read_video_cache_index(cache_dir: Path) -> dict[str, Any]:
    path = video_cache_index_path(Path(cache_dir))
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def update_video_cache_index(
    cache_dir: Path, updates: dict[str, Any]
) -> dict[str, Any]:
    """Merge ``updates`` into ``cache_index.json`` atomically.

    When the shared cache is disabled, nothing is read from or
    written to ``_vf_cache/``; the proposed updates are echoed back
    with ``reason="shared_cache_disabled"`` so callers keep working.
    """
    if is_shared_cache_disabled():
        return {**dict(updates), "reason": "shared_cache_disabled"}
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    index = read_video_cache_index(cache)
    index.update(updates)
    write_json_atomic(video_cache_index_path(cache), index)
    return index


def _cache_dir_size(path: Path) -> int:
    total = 0
    for candidate in path.rglob("*"):
        if candidate.is_file():
            try:
                total += candidate.stat().st_size
            except OSError:
                continue
    return total


def _is_cache_child(path: Path) -> bool:
    if (path / "cache_index.json").is_file():
        return True
    return any((path / name).is_dir() for name in _PRUNE_MARKER_DIRS)


def prune_video_cache(
    cache_root: Path,
    *,
    max_age_days: float = 30.0,
    max_total_gb: float = 10.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Evict stale/oversized per-video cache entries under ``cache_root``.

    Fail-closed: only direct child directories that look like cache
    entries (``cache_index.json`` or a ``cut_work``/``base_export``/
    ``audio_cache`` marker) are ever considered; loose files and
    unrelated folders are left untouched. Entries older than
    ``max_age_days`` (by directory mtime) go first, then the oldest
    remaining entries until the total fits ``max_total_gb``.
    ``dry_run`` computes the same payload without deleting.
    """
    root = Path(cache_root).expanduser()
    empty: dict[str, Any] = {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }
    if not root.is_dir():
        return empty
    if float(max_age_days) < 0 or float(max_total_gb) < 0:
        raise ValueError("invalid_prune_limits")
    now = time.time()
    max_age_sec = float(max_age_days) * 86400.0
    max_total_bytes = int(float(max_total_gb) * (1024**3))
    entries: list[tuple[Path, int, float]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or not _is_cache_child(child):
            continue
        try:
            mtime = child.stat().st_mtime
        except OSError:
            continue
        entries.append((child, _cache_dir_size(child), mtime))
    removed: list[str] = []
    kept: list[str] = []
    freed_bytes = 0
    remaining_bytes = 0
    survivors: list[tuple[Path, int, float]] = []
    for child, size, mtime in entries:
        if now - mtime > max_age_sec:
            removed.append(child.name)
            freed_bytes += size
        else:
            survivors.append((child, size, mtime))
    survivors.sort(key=lambda item: (item[2], item[0].name))
    total_survivors = sum(size for _child, size, _mtime in survivors)
    for child, size, _mtime in survivors:
        if total_survivors > max_total_bytes:
            removed.append(child.name)
            freed_bytes += size
            total_survivors -= size
        else:
            kept.append(child.name)
            remaining_bytes += size
    if not dry_run:
        for name in removed:
            shutil.rmtree(root / name)
    return {
        "ok": True,
        "removed": removed,
        "kept": kept,
        "freed_bytes": int(freed_bytes),
        "remaining_bytes": int(remaining_bytes),
    }


def record_base_export(
    cache_dir: Path,
    *,
    video_fingerprint: str,
    aggressiveness: str,
    cut_mode: str,
    verify_passed: bool,
    base_export_dir: Path,
) -> dict[str, Any]:
    """Append/replace the verified base entry for a decupagem key."""
    cache = Path(cache_dir)
    index = read_video_cache_index(cache)
    bases = [
        item
        for item in index.get("bases", [])
        if isinstance(item, dict)
        and not (
            item.get("video_fingerprint") == video_fingerprint
            and item.get("aggressiveness") == aggressiveness
            and item.get("cut_mode") == cut_mode
        )
    ]
    bases.append(
        {
            "video_fingerprint": video_fingerprint,
            "aggressiveness": aggressiveness,
            "cut_mode": cut_mode,
            "verify_passed": bool(verify_passed),
            "base_export": str(Path(base_export_dir).resolve()),
        }
    )
    return update_video_cache_index(cache, {"bases": bases})


def audio_cache_path(video_path: Path, cache_key: str) -> Path:
    """Deterministic WAV cache slot for a dialogue fingerprint key."""
    safe_key = re.sub(r"[^A-Za-z0-9_-]", "-", str(cache_key)).strip("-_")
    if not safe_key:
        safe_key = hashlib.sha256(
            str(cache_key).encode("utf-8")
        ).hexdigest()[:16]
    return (
        resolve_video_cache_dir(video_path)
        / "audio_cache"
        / f"{safe_key}.wav"
    )


def _media_pool_root() -> Path:
    env_value = os.environ.get(
        "VF_STUDIO_MEDIA_POOL_DIR", ""
    ).strip()
    if env_value:
        return Path(env_value).expanduser()
    return Path.home() / ".vf-studio" / "pool"


def resolve_shared_media_pool(
    kind: Literal["broll", "audio"],
) -> Path:
    """Global shared media pool dir (``$VF_STUDIO_MEDIA_POOL_DIR/<kind>``
    or ``~/.vf-studio/pool/<kind>``), created on demand."""
    if kind not in {"broll", "audio"}:
        raise ValueError("invalid_media_pool_kind")
    pool = _media_pool_root() / kind
    pool.mkdir(parents=True, exist_ok=True)
    return pool


def prune_media_pool(
    pool_root: Path | None = None,
    *,
    max_age_days: float = 30.0,
    max_total_gb: float = 10.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Evict stale/oversized files from the shared global media pool.

    Only files directly inside ``<pool_root>/broll`` and
    ``<pool_root>/audio`` are considered; loose files and any other
    directory are never touched. Expired files go first, then the
    oldest remaining files until the total fits ``max_total_gb``.
    ``pool_root=None`` resolves ``$VF_STUDIO_MEDIA_POOL_DIR`` or the
    default ``~/.vf-studio/pool``. ``dry_run`` reports the same
    eviction plan without deleting anything.
    """
    root = (
        Path(pool_root).expanduser()
        if pool_root is not None
        else _media_pool_root()
    )
    empty: dict[str, Any] = {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }
    if not root.is_dir():
        return empty
    if float(max_age_days) < 0 or float(max_total_gb) < 0:
        raise ValueError("invalid_prune_limits")
    now = time.time()
    max_age_sec = float(max_age_days) * 86400.0
    max_total_bytes = int(float(max_total_gb) * (1024**3))
    entries: list[tuple[Path, str, int, float]] = []
    for kind in ("broll", "audio"):
        kind_dir = root / kind
        if not kind_dir.is_dir():
            continue
        for candidate in sorted(
            kind_dir.iterdir(), key=lambda path: path.name
        ):
            if not candidate.is_file():
                continue
            try:
                stat = candidate.stat()
            except OSError:
                continue
            entries.append(
                (
                    candidate,
                    f"{kind}/{candidate.name}",
                    int(stat.st_size),
                    float(stat.st_mtime),
                )
            )
    removed: list[str] = []
    removed_paths: list[Path] = []
    kept: list[str] = []
    freed_bytes = 0
    remaining_bytes = 0
    survivors: list[tuple[Path, str, int, float]] = []
    for path, label, size, mtime in entries:
        if now - mtime > max_age_sec:
            removed.append(label)
            removed_paths.append(path)
            freed_bytes += size
        else:
            survivors.append((path, label, size, mtime))
    survivors.sort(key=lambda item: (item[3], item[1]))
    total_survivors = sum(size for _p, _l, size, _m in survivors)
    for path, label, size, _mtime in survivors:
        if total_survivors > max_total_bytes:
            removed.append(label)
            removed_paths.append(path)
            freed_bytes += size
            total_survivors -= size
        else:
            kept.append(label)
            remaining_bytes += size
    if not dry_run:
        for path in removed_paths:
            path.unlink(missing_ok=True)
    return {
        "ok": True,
        "removed": removed,
        "kept": kept,
        "freed_bytes": int(freed_bytes),
        "remaining_bytes": int(remaining_bytes),
    }


def save_scene_map_to_cache(
    video_path: Path, scene_map_path: Path
) -> Path:
    """Mirror ``scene_map_path`` into ``<cache>/base_export/``."""
    cache_dir = resolve_video_cache_dir(Path(video_path).expanduser())
    dest = cache_dir / "base_export" / "scene_map.json"
    source = Path(scene_map_path).expanduser()
    if source.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    return dest


def _available_bases(
    cache_dir: Path, fingerprint: str
) -> list[dict[str, Any]]:
    index = read_video_cache_index(cache_dir)
    available: list[dict[str, Any]] = []
    for entry in index.get("bases", []):
        if not isinstance(entry, dict):
            continue
        if entry.get("video_fingerprint") != fingerprint:
            continue
        available.append(
            {
                "aggressiveness": str(entry.get("aggressiveness") or ""),
                "cut_mode": str(entry.get("cut_mode") or ""),
                "verify_passed": entry.get("verify_passed") is True,
            }
        )
    return available


def _find_verified_base(
    cache_dir: Path,
    fingerprint: str,
    aggressiveness: str | None,
    cut_mode: str | None,
) -> Path | None:
    index = read_video_cache_index(cache_dir)
    bases = index.get("bases", [])
    if not isinstance(bases, list):
        return None
    for entry in reversed(bases):
        if not isinstance(entry, dict):
            continue
        if entry.get("video_fingerprint") != fingerprint:
            continue
        if aggressiveness is not None and (
            entry.get("aggressiveness") != aggressiveness
        ):
            continue
        if cut_mode is not None and (
            entry.get("cut_mode") != cut_mode
        ):
            continue
        if entry.get("verify_passed") is not True:
            continue
        base_export = Path(str(entry.get("base_export") or ""))
        if not base_export.is_absolute():
            base_export = cache_dir / base_export
        if (
            (base_export / "base_timeline.json").is_file()
            and (base_export / "edited_transcript.json").is_file()
        ):
            return base_export
    return None


def clone_cached_base_job(
    video_path: Path,
    output_dir: Path,
    *,
    channel_profile: str = "default",
    hide_v1: bool | None = None,
    aggressiveness: str | None = None,
    cut_mode: str | None = None,
) -> dict[str, Any]:
    """Clone a verified cached decupagem into ``output_dir/_dados/``.

    Returns a cache-miss payload (never raises for a miss) when no
    verified base exists for the current video fingerprint; an
    edited source file changes the fingerprint and therefore
    misses instead of reusing a stale transcript.
    """
    from .profiles import load_channel_profile
    from .workspace import ensure_project_layout

    video = Path(video_path).expanduser().resolve()
    fingerprint = compute_video_fingerprint(video)
    cache_dir = resolve_video_cache_dir(video)
    if is_shared_cache_disabled():
        return {
            "ok": False,
            "hit": False,
            "reason": "shared_cache_disabled",
            "cache_dir": str(cache_dir),
            "video_fingerprint": fingerprint,
            "available_bases": [],
        }
    base_export = _find_verified_base(
        cache_dir, fingerprint, aggressiveness, cut_mode
    )
    if base_export is None:
        return {
            "ok": False,
            "hit": False,
            "reason": "cache_miss",
            "cache_dir": str(cache_dir),
            "video_fingerprint": fingerprint,
            "available_bases": _available_bases(
                cache_dir, fingerprint
            ),
        }
    output = Path(output_dir).expanduser().resolve()
    layout = ensure_project_layout(output)
    copied: dict[str, Path] = {}
    for name in (
        "base_timeline.json",
        "edited_transcript.json",
        "source_transcript.json",
        "edited_audio_envelope.json",
        "scene_map.json",
        "aligned_words.json",
    ):
        source = base_export / name
        if source.is_file():
            target = layout.state_dir / name
            shutil.copyfile(source, target)
            copied[name] = target
    script_source = base_export / "edited_script.txt"
    if script_source.is_file():
        shutil.copyfile(
            script_source, layout.relatorios_dir / "edited_script.txt"
        )
    profile_name = channel_profile or "default"
    try:
        profile = load_channel_profile(profile_name)
        resolved_hide_v1 = (
            profile.hide_v1 if hide_v1 is None else bool(hide_v1)
        )
    except ValueError:
        profile_name = "default"
        resolved_hide_v1 = False if hide_v1 is None else bool(hide_v1)
    base_meta: dict[str, Any] = {}
    meta_source = base_export / "base_meta.json"
    if meta_source.is_file():
        try:
            parsed_meta = json.loads(
                meta_source.read_text(encoding="utf-8-sig")
            )
            if isinstance(parsed_meta, dict):
                base_meta = parsed_meta
        except (OSError, ValueError, json.JSONDecodeError):
            base_meta = {}
    raw_corrections = base_meta.get("text_corrections")
    text_corrections = (
        {str(k): str(v) for k, v in raw_corrections.items()}
        if isinstance(raw_corrections, dict)
        else {}
    )
    raw_glossary = base_meta.get("glossary")
    glossary = (
        [str(term) for term in raw_glossary]
        if isinstance(raw_glossary, list)
        else []
    )

    def _copied_path(name: str) -> str:
        target = copied.get(name)
        return str(target.resolve()) if target is not None else ""

    stem = video.stem or "video"
    job = JobState(
        job_id=f"{stem}_clone",
        project_dir=str(output),
        source_video=str(video),
        base_video=str(video),
        base_timeline_path=_copied_path("base_timeline.json"),
        edited_transcript_path=_copied_path(
            "edited_transcript.json"
        ),
        source_transcript_path=_copied_path(
            "source_transcript.json"
        ),
        audio_envelope_path=_copied_path(
            "edited_audio_envelope.json"
        ),
        scene_map_path=_copied_path("scene_map.json"),
        cut_aligned_words_path=_copied_path("aligned_words.json"),
        text_corrections=text_corrections,
        glossary=glossary,
        channel_profile=profile_name,
        hide_v1=resolved_hide_v1,
        layout_version=2,
        video_fingerprint=fingerprint,
        completed_stages=["cut"],
        manifests={},
    )
    job_path = layout.state_dir / f"{stem}_job_state.json"
    write_json_atomic(job_path, job)
    return {
        "ok": True,
        "hit": True,
        "job_state_path": str(job_path),
        "base_timeline_path": str(
            copied.get("base_timeline.json", layout.state_dir)
        ),
        "edited_transcript_path": str(
            copied.get("edited_transcript.json", layout.state_dir)
        ),
        "scene_map_path": str(copied.get("scene_map.json", "")),
        "video_fingerprint": fingerprint,
        "cache_dir": str(cache_dir),
    }
````

## File: vf-core/src/vf_core/workspace.py
````python
"""Project workspace helpers: search cache, dashboard and cache cleanup."""

from __future__ import annotations

import html
import json
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from .contracts import JobState, read_json_model, write_json_atomic


def write_text_atomic(
    path: Path,
    content: str,
    *,
    encoding: str = "utf-8",
) -> Path:
    """Write text atomically via a UUID temp file + ``os.replace``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(
        f".{target.name}.{uuid4().hex}.tmp"
    )
    delays = (0.02, 0.05, 0.10, 0.20, 0.40)
    try:
        temporary.write_text(content, encoding=encoding)
        for attempt in range(len(delays) + 1):
            try:
                os.replace(temporary, target)
                break
            except PermissionError:
                if attempt >= len(delays):
                    raise
                time.sleep(delays[attempt])
    finally:
        temporary.unlink(missing_ok=True)
    return target


_write_text_atomic = write_text_atomic


def resolve_shared_cache_dir(
    output_dir: Path,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    """Explicit arg > ``VF_STUDIO_CACHE_DIR`` > ``output/cache``."""
    if shared_cache_dir:
        return Path(shared_cache_dir).expanduser()
    env_value = os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    if env_value:
        return Path(env_value).expanduser()
    return Path(output_dir) / "cache"


def resolve_project_root(
    source: Path | str | JobState,
) -> Path:
    """Project root for a job file, project path or ``JobState``.

    Walks up from ``source`` to the parent of any ``_dados/``
    ancestor (layout-v2 paths such as ``_dados/state/<job>.json``
    or ``_dados/legendas/<stem>.ass``); legacy root-level files
    resolve to their own parent directory, and a directory resolves
    to itself.
    """
    if isinstance(source, JobState):
        return Path(source.project_dir).expanduser().resolve()
    path = Path(source).expanduser().resolve()
    if path.is_dir() or path.suffix == "":
        for ancestor in (path, *path.parents):
            if ancestor.name == "_dados":
                return ancestor.parent
        return path
    for ancestor in path.parents:
        if ancestor.name == "_dados":
            return ancestor.parent
    return path.parent


def uses_dados_layout(
    output_dir: Path | str,
    job: JobState | dict[str, Any] | None = None,
) -> bool:
    """True when the project uses the clean ``_dados/`` layout.

    A ``layout_version >= 2`` job always qualifies; otherwise the
    presence of ``_dados/`` under the resolved project root (or
    directly under ``output_dir``) decides. Layout-v1 projects
    without ``_dados/`` keep root-level behavior.
    """
    if job is not None:
        version: Any = None
        if isinstance(job, dict):
            version = job.get("layout_version")
        else:
            version = getattr(job, "layout_version", None)
        if isinstance(version, (int, float)) and version >= 2:
            return True
    root = Path(output_dir).expanduser()
    if (root / "_dados").is_dir():
        return True
    return (resolve_project_root(root) / "_dados").is_dir()


def copy_kdenlive_with_sidecar(src: Path, dst: Path) -> None:
    """Copy a ``.kdenlive`` project together with its ``.ass`` sidecar."""
    source = Path(src).expanduser()
    dest = Path(dst).expanduser()
    if source.resolve() == dest.resolve():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    sidecar = source.with_name(f"{source.name}.ass")
    if sidecar.is_file():
        dest_sidecar = dest.with_name(f"{dest.name}.ass")
        if sidecar.resolve() != dest_sidecar.resolve():
            shutil.copyfile(sidecar, dest_sidecar)


def catalog_search_dirs(bases: Sequence[Path]) -> list[Path]:
    """Search dirs for catalogs, pre- and post-``organize-output``.

    For each base: the base itself, its project root, then the
    ``_dados/`` subdirs where tidy archives catalogs — deduped,
    order preserved.
    """
    result: list[Path] = []
    seen: set[str] = set()
    for base in bases:
        base_path = Path(base).expanduser()
        root = resolve_project_root(base_path)
        for candidate in (
            base_path,
            root,
            root / "_dados" / "state",
            root / "_dados" / "revisao",
            root / "_dados" / "intermediarios",
        ):
            key = str(candidate.resolve())
            if key in seen:
                continue
            seen.add(key)
            result.append(candidate)
    return result


_JOB_PATH_FIELDS = (
    "source_video",
    "base_video",
    "base_timeline_path",
    "edited_transcript_path",
    "source_transcript_path",
    "audio_envelope_path",
    "scene_map_path",
    "cut_aligned_words_path",
    "kdenlive_path",
)


def _absolutize_job_paths(job: JobState, job_path: Path) -> JobState:
    """Resolve every path field of ``job`` against the project bases."""
    bases = [resolve_project_root(job_path), job_path.parent]

    def _abs(raw: str) -> str:
        if not raw:
            return ""
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return str(candidate.resolve())
        for base in bases:
            if (base / candidate).exists():
                return str((base / candidate).resolve())
        return str((bases[0] / candidate).resolve())

    updates: dict[str, Any] = {}
    for field in _JOB_PATH_FIELDS:
        raw_value = str(getattr(job, field) or "")
        resolved_value = _abs(raw_value)
        if resolved_value != raw_value:
            updates[field] = resolved_value
    manifests = {
        key: _abs(value) for key, value in (job.manifests or {}).items()
    }
    if manifests != (job.manifests or {}):
        updates["manifests"] = manifests
    if not updates:
        return job
    return job.model_copy(update=updates)


def resolve_or_copy_job_state(
    job_path: Path,
    output_dir: Path,
) -> Path:
    """Return the job state for ``output_dir`` without root copies.

    When the job already belongs to ``output_dir`` it is returned
    in place (never copied to a second ``job_state.json`` at the
    root). Otherwise it is copied into the `_dados/` state dir
    (layout-v2 projects) or the output root (legacy), with every
    path field absolutized against the source project.
    """
    source_path = Path(job_path).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve()
    if resolve_project_root(source_path) == output:
        return source_path
    job = read_json_model(source_path, JobState)
    updated = _absolutize_job_paths(job, source_path)
    if uses_dados_layout(output, job):
        dest_dir = ensure_project_layout(output).state_dir
    else:
        output.mkdir(parents=True, exist_ok=True)
        dest_dir = output
    dest = dest_dir / source_path.name
    if dest.resolve() == source_path:
        return source_path
    write_json_atomic(dest, updated)
    return dest.resolve()


def _strip_final_suffix_local(stem: str) -> str:
    result = str(stem)
    while result.endswith("_final"):
        result = result[: -len("_final")]
    return result


def resolve_target_kdenlive_path(
    output_dir: Path,
    job: JobState,
    *,
    project_name: str = "",
    stage: str = "",
) -> tuple[Path, Path | None]:
    """Return ``(final_path, stage_path)`` for a cumulative compile.

    Preserves an existing ``job.kdenlive_path`` basename (e.g.
    ``short_01.kdenlive``) inside ``output_dir`` when no explicit
    ``project_name`` is given; otherwise derives the canonical
    ``<stem>_final.kdenlive`` name. The stage snapshot goes to
    ``_dados/intermediarios/stages/`` for `_dados/` projects
    (or ``stages/`` legacy); without ``stage`` it equals final.
    """
    output = Path(output_dir).expanduser().resolve()
    if project_name:
        clean_name = str(project_name).removesuffix(".kdenlive")
        return output / f"{clean_name}.kdenlive", None
    elif job.kdenlive_path:
        final_path = output / Path(job.kdenlive_path).name
        stem = _strip_final_suffix_local(final_path.name.removesuffix(".kdenlive"))
    elif str(job.job_id or "").startswith("short_"):
        stem = str(job.job_id)
        final_path = output / f"{stem}.kdenlive"
    elif Path(job.project_dir).name.startswith("short_"):
        stem = Path(job.project_dir).name
        final_path = output / f"{stem}.kdenlive"
    else:
        stem_source = (
            Path(job.source_video).stem
            or Path(job.project_dir).name
            or "video"
        )
        stem = _strip_final_suffix_local(stem_source)
        final_path = output / f"{stem}_final.kdenlive"
    if not stage:
        return final_path, final_path
    if (output / "_dados").is_dir():
        stage_path = (
            output
            / "_dados"
            / "intermediarios"
            / "stages"
            / f"{stem}_{stage}.kdenlive"
        )
    else:
        stage_path = output / "stages" / f"{stem}_{stage}.kdenlive"
    return final_path, stage_path


class SearchCache:
    """Tiny JSON cache with per-entry TTL (default 24 h)."""

    def __init__(
        self,
        cache_dir: Path,
        *,
        ttl_sec: float = 86400.0,
        filename: str = "search_cache.json",
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_path = self.cache_dir / filename
        self.ttl_sec = float(ttl_sec)
        self._snapshot_key: tuple[int, int] | None = None
        self._snapshot: dict[str, Any] = {}
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        with self._lock:
            return self._load_locked()

    def _load_locked(
        self, *, force_reload: bool = False
    ) -> dict[str, Any]:
        try:
            stat = self.cache_path.stat()
        except OSError:
            self._snapshot = {}
            self._snapshot_key = None
            return {}
        snapshot_key = (stat.st_mtime_ns, stat.st_size)
        if not force_reload and snapshot_key == self._snapshot_key:
            return self._snapshot
        try:
            payload = json.loads(
                self.cache_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        self._snapshot = payload
        self._snapshot_key = snapshot_key
        return payload

    def get(
        self,
        namespace: str,
        key: str,
    ) -> list[dict[str, Any]] | None:
        with self._lock:
            return self._get_locked(namespace, key)

    def _get_locked(
        self,
        namespace: str,
        key: str,
    ) -> list[dict[str, Any]] | None:
        entries = self._load_locked().get("entries")
        if not isinstance(entries, dict):
            return None
        entry = entries.get(f"{namespace}:{key}")
        if not isinstance(entry, dict):
            return None
        try:
            saved_at = float(entry.get("saved_at", 0.0))
        except (TypeError, ValueError):
            return None
        if time.time() - saved_at > self.ttl_sec:
            return None
        items = entry.get("items")
        if not isinstance(items, list):
            return None
        return [item for item in items if isinstance(item, dict)]

    def set(
        self,
        namespace: str,
        key: str,
        items: list[dict[str, Any]],
    ) -> None:
        with self._lock:
            self._set_locked(namespace, key, items)

    def _set_locked(
        self,
        namespace: str,
        key: str,
        items: list[dict[str, Any]],
    ) -> None:
        # Always re-read from disk so entries written by another
        # instance/process sharing this cache file are preserved.
        payload = self._load_locked(force_reload=True)
        entries = payload.get("entries")
        if not isinstance(entries, dict):
            entries = {}
        now = time.time()
        pruned: dict[str, Any] = {}
        for entry_key, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            try:
                saved_at = float(entry.get("saved_at", 0.0))
            except (TypeError, ValueError):
                continue
            if now - saved_at <= self.ttl_sec:
                pruned[entry_key] = entry
        pruned[f"{namespace}:{key}"] = {
            "saved_at": now,
            "items": list(items),
        }
        payload["entries"] = pruned
        _write_text_atomic(
            self.cache_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )
        try:
            stat = self.cache_path.stat()
            self._snapshot_key = (stat.st_mtime_ns, stat.st_size)
            self._snapshot = payload
        except OSError:
            self._snapshot_key = None
            self._snapshot = {}


def _relative_link(output_dir: Path, path: Path) -> str:
    base = Path(output_dir).expanduser().resolve()
    target = Path(path).expanduser().resolve()
    try:
        return target.relative_to(base).as_posix()
    except ValueError:
        return os.path.relpath(target, base).replace(os.sep, "/")


def _chapter_title(text: str) -> str:
    """Chapter title cut at a word boundary (<= 60 chars).

    Never ends mid-word or on a dangling connector/preposition.
    """
    normalized = " ".join(str(text or "").split())
    if len(normalized) <= 60:
        return normalized.rstrip(",;:") or "Capítulo"
    cut = normalized[:60]
    boundary = cut.rfind(" ")
    if boundary > 0:
        cut = cut[:boundary]
    cut = cut.rstrip(",;:")
    dangling = {
        "de", "da", "do", "e", "em", "para", "com", "que",
        "a", "o", "os", "as", "um", "uma", "no", "na",
    }
    while cut:
        last = cut.rsplit(" ", 1)[-1].casefold().strip(",;:.")
        if last not in dangling or " " not in cut:
            break
        cut = cut.rsplit(" ", 1)[0].rstrip(",;:")
    return cut or "Capítulo"


def _youtube_chapters(
    job_state_path: Path | None,
    output: Path,
) -> tuple[list[tuple[str, str]], float]:
    """(timestamp, title) chapters spaced from the edited transcript."""
    transcript_path: Path | None = None
    duration = 0.0
    if job_state_path is not None:
        try:
            job_payload = json.loads(
                Path(job_state_path).read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            job_payload = {}
        raw = (
            str(job_payload.get("edited_transcript_path") or "")
            if isinstance(job_payload, dict)
            else ""
        )
        if raw:
            candidate = Path(raw).expanduser()
            if not candidate.is_absolute():
                candidate = Path(job_state_path).parent / candidate
            if candidate.is_file():
                transcript_path = candidate
    if transcript_path is not None:
        try:
            transcript = json.loads(
                transcript_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError):
            transcript = {}
        if isinstance(transcript, dict):
            try:
                duration = float(transcript.get("edited_duration_sec") or 0.0)
            except (TypeError, ValueError):
                duration = 0.0
            sentences = transcript.get("sentences")
            if isinstance(sentences, list) and duration > 0:
                chapters: list[tuple[str, str]] = [
                    ("00:00", "Início")
                ]
                last_chapter_at = 0.0
                spacing = max(60.0, duration / 8.0)
                for sentence in sentences:
                    if not isinstance(sentence, dict):
                        continue
                    try:
                        start = float(sentence.get("edited_start_sec") or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if start - last_chapter_at < spacing or start <= 0:
                        continue
                    text = str(sentence.get("text") or "").strip()
                    title = _chapter_title(text)
                    chapters.append((f"{int(start // 60):02d}:{int(start % 60):02d}", title))
                    last_chapter_at = start
                return chapters, duration
    return [("00:00", "Início")], duration


def build_youtube_upload_md(
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
) -> Path:
    """Write ``YOUTUBE_UPLOAD.md`` (chapters + credits + summary)."""
    output = Path(output_dir).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    chapters, duration = _youtube_chapters(job_state_path, output)
    lines = ["# Upload — YouTube", ""]
    lines.append("## Capítulos")
    lines.append("")
    for stamp, title in chapters:
        lines.append(f"- {stamp} {title}")
    lines.append("")
    credits_candidates = [
        output / "CREDITS.md",
        output / "_dados" / "relatorios" / "CREDITS.md",
    ]
    credits_path = next(
        (c for c in credits_candidates if c.is_file()),
        credits_candidates[0],
    )
    if credits_path.is_file():
        credits = credits_path.read_text(
            encoding="utf-8-sig", errors="replace"
        ).strip()
        lines.append("## Créditos")
        lines.append("")
        lines.append(credits)
        lines.append("")
    lines.append("## Resumo técnico")
    lines.append("")
    lines.append(f"- Duração editada: {duration:.1f} s" if duration else "- Duração editada: —")
    lines.append(f"- Projeto: `{output.name}`")
    lines.append("- Formato: Kdenlive (.kdenlive) — render via melt quando solicitado")
    job_payload: dict[str, Any] = {}
    if job_state_path is not None:
        try:
            _raw = json.loads(
                Path(job_state_path).read_text(encoding="utf-8-sig")
            )
            if isinstance(_raw, dict):
                job_payload = _raw
        except (OSError, ValueError):
            job_payload = {}
    if uses_dados_layout(output, job_payload):
        target = (
            ensure_project_layout(output).relatorios_dir
            / "YOUTUBE_UPLOAD.md"
        )
    else:
        target = output / "YOUTUBE_UPLOAD.md"
    write_text_atomic(target, "\n".join(lines) + "\n")
    return target

def build_project_dashboard_html(
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
) -> Path:
    """Write an offline ``dashboard.html`` linking the project artifacts."""
    output = Path(output_dir).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    job_info: dict[str, Any] = {}
    if job_state_path is not None:
        try:
            payload = json.loads(
                Path(job_state_path).read_text(encoding="utf-8-sig")
            )
            if isinstance(payload, dict):
                job_info = payload
        except (OSError, ValueError, json.JSONDecodeError):
            job_info = {}
    if uses_dados_layout(output, job_info):
        target = (
            ensure_project_layout(output).relatorios_dir
            / "dashboard.html"
        )
    else:
        target = output / "dashboard.html"

    def links_for(patterns: list[str]) -> list[Path]:
        found: list[Path] = []
        for pattern in patterns:
            found.extend(sorted(output.glob(pattern)))
        seen: set[str] = set()
        unique: list[Path] = []
        for path in found:
            if path.is_file() and str(path) not in seen:
                seen.add(str(path))
                unique.append(path)
        return unique

    finals = links_for(["*_final.kdenlive"])
    kdenlives = links_for(["*.kdenlive"])
    ordered_kdenlives = finals + [
        path for path in kdenlives if path not in finals
    ]
    qa_sheets = links_for(
        [
            "qa_contact_sheet.png",
            "*/qa_contact_sheet.png",
            "_dados/relatorios/qa_contact_sheet.png",
            "*/_dados/relatorios/qa_contact_sheet.png",
        ]
    )
    thumb_sheets = links_for(
        [
            "thumbnails/thumbnails_sheet.png",
            "_dados/relatorios/thumbnails/thumbnails_sheet.png",
        ]
    )
    qa_sheets = qa_sheets + [
        path for path in thumb_sheets if path not in qa_sheets
    ]
    reviews = links_for(
        ["review*.html", "_dados/revisao/review*.html"]
    )
    shorts_dirs = sorted(
        path
        for path in output.iterdir()
        if path.is_dir() and path.name.startswith("short_")
    ) if output.is_dir() else []

    def link_list(paths: list[Path]) -> str:
        if not paths:
            return "<li>—</li>"
        items = []
        for path in paths:
            href = html.escape(
                _relative_link(target.parent, path), quote=True
            )
            items.append(
                f'<li><a href="{href}">'
                f"{html.escape(path.name)}</a></li>"
            )
        return "\n".join(items)

    def shorts_list() -> str:
        if not shorts_dirs:
            return "<li>—</li>"
        items = []
        for directory in shorts_dirs:
            clips = sorted(directory.glob("*.kdenlive"))
            sheets = sorted(
                directory.glob("_dados/relatorios/qa_contact_sheet.png")
            )
            sheets += sorted(directory.glob("qa_contact_sheet.png"))
            label = html.escape(directory.name)
            if clips:
                href = html.escape(
                    _relative_link(target.parent, clips[0]), quote=True
                )
                label = f'<a href="{href}">{label}</a>'
            suffix_parts: list[str] = []
            upload_md = next(
                (
                    candidate
                    for candidate in (
                        directory
                        / "_dados"
                        / "relatorios"
                        / "SHORTS_UPLOAD.md",
                        directory / "SHORTS_UPLOAD.md",
                    )
                    if candidate.is_file()
                ),
                directory / "SHORTS_UPLOAD.md",
            )
            if upload_md.is_file():
                upload_href = html.escape(
                    _relative_link(target.parent, upload_md), quote=True
                )
                suffix_parts.append(
                    f'<a href="{upload_href}">SHORTS_UPLOAD.md</a>'
                )
            if sheets:
                sheet_href = html.escape(
                    _relative_link(target.parent, sheets[0]), quote=True
                )
                suffix_parts.append(
                    f'<a href="{sheet_href}">qa_contact_sheet.png</a>'
                )
            suffix = (
                " — " + " — ".join(suffix_parts) if suffix_parts else ""
            )
            items.append(f"<li>{label}{suffix}</li>")
        return "\n".join(items)

    def _first_existing(candidates: list[Path]) -> Path:
        return next(
            (c for c in candidates if c.is_file()), candidates[0]
        )

    optional_files = [
        (
            "CREDITS.md",
            _first_existing(
                [
                    output / "CREDITS.md",
                    output / "_dados" / "relatorios" / "CREDITS.md",
                ]
            ),
        ),
        (
            "YOUTUBE_UPLOAD.md",
            _first_existing(
                [
                    output
                    / "_dados"
                    / "relatorios"
                    / "YOUTUBE_UPLOAD.md",
                    output / "YOUTUBE_UPLOAD.md",
                ]
            ),
        ),
        (
            "final_validation_report.json",
            _first_existing(
                [
                    output / "final_validation_report.json",
                    output
                    / "_dados"
                    / "relatorios"
                    / "final_validation_report.json",
                ]
            ),
        ),
        (
            "motion_apply_result.json",
            output / "motion_apply_result.json",
        ),
    ]
    optional_items = []
    for label, path in optional_files:
        if path.is_file():
            href = html.escape(_relative_link(target.parent, path), quote=True)
            optional_items.append(
                f'<li><a href="{href}">{html.escape(label)}</a></li>'
            )
        else:
            optional_items.append(f"<li>{html.escape(label)} —</li>")

    source_video = html.escape(str(job_info.get("source_video") or "—"))
    stages = html.escape(
        ", ".join(
            str(item) for item in job_info.get("completed_stages") or []
        )
        or "—"
    )
    document = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>VF Studio — Dashboard</title>
<style>
body {{ font-family: sans-serif; background: #0f172a; color: #f8fafc; margin: 2rem; }}
a {{ color: #38bdf8; }}
section {{ margin-bottom: 1.5rem; }}
</style></head><body>
<h1>VF Studio — Dashboard do projeto</h1>
<p>Fonte: {source_video}<br>Etapas concluídas: {stages}</p>
<section><h2>Projeto final (.kdenlive)</h2><ul>
{link_list(ordered_kdenlives)}
</ul></section>
<section><h2>Validação e motion</h2><ul>
{chr(10).join(optional_items)}
</ul></section>
<section><h2>Revisão</h2><ul>
{link_list(reviews)}
</ul></section>
<section><h2>QA visual</h2><ul>
{link_list(qa_sheets)}
</ul></section>
<section><h2>Shorts</h2><ul>
{shorts_list()}
</ul></section>
</body></html>
"""
    return _write_text_atomic(target, document)



_REFERENCE_KEYS = {
    "path",
    "local_path",
    "kdenlive_path",
    "edited_transcript_path",
    "base_timeline_path",
    "source_video",
    "base_video",
    "dialogue_wav_path",
    "cut_aligned_words_path",
    "source_transcript_path",
    "audio_envelope_path",
    "scene_map_path",
}


def _collect_refs_from_node(
    node: Any,
    base: Path,
    paths: set[str],
    names: set[str],
) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _REFERENCE_KEYS and isinstance(value, str) and value:
                resolved = Path(value.replace("\\", "/")).expanduser()
                if not resolved.is_absolute():
                    resolved = base / resolved
                try:
                    resolved_key = str(resolved.resolve())
                except OSError:
                    resolved_key = str(resolved)
                paths.add(os.path.normcase(resolved_key))
                names.add(
                    os.path.normcase(
                        Path(value.replace("\\", "/")).name
                    )
                )
            _collect_refs_from_node(value, base, paths, names)
    elif isinstance(node, list):
        for item in node:
            _collect_refs_from_node(item, base, paths, names)


def collect_referenced_media_paths(
    output_dir: Path,
) -> tuple[set[str], set[str]]:
    """Collect every media path referenced anywhere under a project.

    Recursively walks ``output_dir`` (including derived subfolders
    such as ``short_*``) reading manifests, job states, base
    timelines and ``<property name="resource">`` entries of every
    ``.kdenlive``. Corrupt auxiliary files are skipped safely.
    Returns ``(resolved_paths, basenames)`` norm-cased.
    """
    output = Path(output_dir).expanduser()
    paths: set[str] = set()
    names: set[str] = set()
    if not output.is_dir():
        return paths, names
    import re as _re

    for candidate in sorted(output.rglob("*")):
        if not candidate.is_file():
            continue
        suffix = candidate.suffix.casefold()
        try:
            if suffix == ".json":
                payload = json.loads(
                    candidate.read_text(encoding="utf-8-sig")
                )
                _collect_refs_from_node(
                    payload, candidate.parent, paths, names
                )
            elif suffix == ".kdenlive":
                text = candidate.read_text(
                    encoding="utf-8-sig", errors="ignore"
                )
                for raw in _re.findall(
                    r'<property name="resource">([^<]+)</property>',
                    text,
                ):
                    _collect_refs_from_node(
                        {"path": raw.strip()},
                        candidate.parent,
                        paths,
                        names,
                    )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return paths, names


def clean_project_cache(
    output_dir: Path,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Remove unreferenced pool downloads and loose ``.tmp`` files."""
    output = Path(output_dir).expanduser()
    manifests_dirs = [
        candidate
        for candidate in (
            output / "_dados" / "manifests",
            output / "manifests",
        )
        if candidate.is_dir()
    ]
    if not manifests_dirs:
        raise FileNotFoundError("manifests_not_found")
    referenced_paths: set[str] = set()
    referenced_names: set[str] = set()
    manifest_paths = [
        path
        for manifests_dir in manifests_dirs
        for path in sorted(manifests_dir.glob("*.json"))
    ]
    for manifest_path in manifest_paths:
        try:
            payload = json.loads(
                manifest_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("invalid_manifest_json") from exc
        if not isinstance(payload, dict):
            raise ValueError("invalid_manifest_json")

        def add_reference(
            raw: object, _manifest_path: Path = manifest_path
        ) -> None:
            if not isinstance(raw, str) or not raw:
                return
            resolved = Path(raw).expanduser()
            if not resolved.is_absolute():
                bases = [
                    output,
                    resolve_project_root(_manifest_path),
                    _manifest_path.parent,
                ]
                resolved = next(
                    (
                        base / resolved
                        for base in bases
                        if (base / resolved).exists()
                    ),
                    output / resolved,
                )
            referenced_paths.add(
                os.path.normcase(str(resolved.resolve()))
            )
            referenced_names.add(
                os.path.normcase(Path(raw).name)
            )

        assets = payload.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if isinstance(asset, dict):
                    add_reference(asset.get("path"))
        meta = payload.get("meta")
        if isinstance(meta, dict):
            add_reference(meta.get("dialogue_wav_path"))
        add_reference(payload.get("kdenlive_path"))
    _extra_paths, _extra_names = collect_referenced_media_paths(
        output
    )
    referenced_paths |= _extra_paths
    referenced_names |= _extra_names

    preserved_names = {
        "broll_catalog.json",
        "audio_catalog.json",
        "search_cache.json",
    }
    candidates: list[Path] = []
    for pool_dir in (
        output / "broll_pool",
        output / "audio_pool",
        output / "_dados" / "assets" / "broll",
        output / "_dados" / "assets" / "audio",
    ):
        if pool_dir.is_dir():
            candidates.extend(
                path for path in pool_dir.iterdir() if path.is_file()
            )
    if output.is_dir():
        candidates.extend(output.glob("*.tmp"))
        candidates.extend(output.glob(".*.tmp*"))
        for subdir_name in (
            "assets",
            "cache",
            "_dados/assets",
            "_dados/cache",
            "_dados/intermediarios",
        ):
            subdir = output / subdir_name
            if subdir.is_dir():
                candidates.extend(
                    path
                    for path in subdir.rglob("*.tmp")
                    if path.is_file()
                )
                candidates.extend(
                    path
                    for path in subdir.rglob(".*.tmp*")
                    if path.is_file()
                )
    removed: list[str] = []
    kept = 0
    kept_referenced_count = 0
    freed_bytes = 0
    remaining_bytes = 0

    def _size(path: Path) -> int:
        try:
            return int(path.stat().st_size)
        except OSError:
            return 0

    for candidate in sorted(set(candidates)):
        if candidate.name in preserved_names:
            kept += 1
            remaining_bytes += _size(candidate)
            continue
        if (
            os.path.normcase(str(candidate.resolve()))
            in referenced_paths
        ):
            kept += 1
            kept_referenced_count += 1
            remaining_bytes += _size(candidate)
            continue
        if os.path.normcase(candidate.name) in referenced_names:
            kept += 1
            kept_referenced_count += 1
            remaining_bytes += _size(candidate)
            continue
        try:
            relative = candidate.relative_to(output).as_posix()
        except ValueError:
            relative = candidate.name
        removed.append(relative)
        freed_bytes += _size(candidate)
        if not dry_run:
            candidate.unlink()
    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "removed": removed,
        "removed_count": len(removed),
        "kept_count": kept,
        "kept_referenced_count": kept_referenced_count,
        "freed_bytes": int(freed_bytes),
        "remaining_bytes": int(remaining_bytes),
        "retention_reason": "retained_referenced_or_processed_assets",
        "pool_vs_assets_note": (
            "originais nao referenciados no pool sao removidos; "
            "copias processadas em assets/ sao mantidas"
        ),
    }


_REFRESH_ORDER = ("audio", "captions")
_REFRESH_CLI = {"audio": "vf-audio", "captions": "vf-captions"}


def _refresh_command(
    stage: str, job_path: Path
) -> list[str] | None:
    """Resolve the sibling replay command without importing it."""
    command_name = _REFRESH_CLI[stage]
    executable = shutil.which(command_name)
    if executable:
        return [executable, "replay", str(job_path)]
    sibling_dir = (
        Path(__file__).resolve().parents[2].parent / command_name
    )
    if (sibling_dir / "pyproject.toml").is_file() and shutil.which(
        "uv"
    ):
        return [
            "uv",
            "run",
            "--project",
            str(sibling_dir),
            command_name,
            "replay",
            str(job_path),
        ]
    return None


def _replay_spec_for(
    job: JobState, job_path: Path, stage: str
) -> Any:
    """Read ``meta["replay_spec"]`` from a stage manifest, if any."""
    raw = (job.manifests or {}).get(stage)
    if not raw:
        return None
    manifest_path = Path(raw).expanduser()
    if not manifest_path.is_absolute():
        manifest_path = job_path.parent / manifest_path
    try:
        payload = json.loads(
            manifest_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        return None
    spec = meta.get("replay_spec")
    return spec if spec else None


def refresh_downstream_stages(
    job_state_path: Path | str,
    *,
    stages: Sequence[str] | None = None,
    runner: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    """Replay stale downstream stages via sibling CLIs (decoupled).

    Reads ``JobState.stale_stages`` (or an explicit ``stages`` list),
    replays ``audio`` then ``captions`` through their ``replay``
    subcommands when the stage manifest carries a
    ``meta["replay_spec"]``, clears refreshed stages from
    ``stale_stages`` and reports the rest as ``skipped``. Never
    imports sibling packages; ``runner`` is injectable for tests.
    """
    job_path = Path(job_state_path).expanduser().resolve()
    try:
        job = read_json_model(job_path, JobState)
    except Exception:  # noqa: BLE001 - reported, never raised
        return {
            "ok": False,
            "refreshed": [],
            "skipped": [
                {
                    "stage": stage,
                    "reason": "job_state_unavailable",
                }
                for stage in _REFRESH_ORDER
            ],
            "remaining_stale": [],
        }
    stale = list(job.stale_stages or [])
    wanted = list(stale if stages is None else stages)
    triggers = {"broll", "motion"}
    skipped: list[dict[str, str]] = [
        {"stage": stage, "reason": "unknown_stage"}
        for stage in wanted
        if stage not in _REFRESH_ORDER and stage not in triggers
    ]
    ordered = [stage for stage in _REFRESH_ORDER if stage in wanted]
    if not ordered and any(stage in triggers for stage in wanted):
        # A broll/motion change refreshes whatever downstream
        # stages are currently marked stale.
        ordered = [stage for stage in _REFRESH_ORDER if stage in stale]
    if not ordered and not skipped:
        return {
            "ok": True,
            "refreshed": [],
            "skipped": [],
            "remaining_stale": list(stale),
        }
    run = runner if runner is not None else subprocess.run
    refreshed: list[str] = []
    for stage in ordered:
        if _replay_spec_for(job, job_path, stage) is None:
            skipped.append(
                {"stage": stage, "reason": "replay_spec_missing"}
            )
            continue
        command = _refresh_command(stage, job_path)
        if command is None:
            skipped.append(
                {"stage": stage, "reason": "cli_unavailable"}
            )
            continue
        try:
            result = run(command)
        except Exception as exc:  # noqa: BLE001 - reported per stage
            skipped.append(
                {
                    "stage": stage,
                    "reason": f"runner_failed:{type(exc).__name__}",
                }
            )
            continue
        returncode = (
            result
            if isinstance(result, int)
            else getattr(result, "returncode", 0)
        )
        if returncode:
            skipped.append(
                {
                    "stage": stage,
                    "reason": f"runner_exit_{returncode}",
                }
            )
            continue
        refreshed.append(stage)
    remaining = [stage for stage in stale if stage not in refreshed]
    if refreshed:
        write_json_atomic(
            job_path,
            job.model_copy(update={"stale_stages": remaining}),
        )
    return {
        "ok": True,
        "refreshed": refreshed,
        "skipped": skipped,
        "remaining_stale": remaining,
    }




@dataclass(frozen=True)
class ProjectLayout:
    """Clean-folder layout: finals at root, everything else in ``_dados/``."""

    root: Path
    dados_dir: Path
    state_dir: Path
    manifests_dir: Path
    broll_dir: Path
    motion_dir: Path
    audio_dir: Path
    legendas_dir: Path
    revisao_dir: Path
    relatorios_dir: Path
    intermediarios_dir: Path

    def as_dict(self) -> dict[str, str]:
        return {
            "root": str(self.root),
            "dados": str(self.dados_dir),
            "state": str(self.state_dir),
            "manifests": str(self.manifests_dir),
            "assets_broll": str(self.broll_dir),
            "assets_motion": str(self.motion_dir),
            "assets_audio": str(self.audio_dir),
            "legendas": str(self.legendas_dir),
            "revisao": str(self.revisao_dir),
            "relatorios": str(self.relatorios_dir),
            "intermediarios": str(self.intermediarios_dir),
        }


def ensure_project_layout(output_dir: Path | str) -> ProjectLayout:
    """Create the ``_dados/`` tree under ``output_dir`` (idempotent)."""
    root = Path(output_dir).expanduser().resolve()
    dados = root / "_dados"
    layout = ProjectLayout(
        root=root,
        dados_dir=dados,
        state_dir=dados / "state",
        manifests_dir=dados / "manifests",
        broll_dir=dados / "assets" / "broll",
        motion_dir=dados / "assets" / "motion",
        audio_dir=dados / "assets" / "audio",
        legendas_dir=dados / "legendas",
        revisao_dir=dados / "revisao",
        relatorios_dir=dados / "relatorios",
        intermediarios_dir=dados / "intermediarios",
    )
    for directory in (
        layout.state_dir,
        layout.manifests_dir,
        layout.broll_dir,
        layout.motion_dir,
        layout.audio_dir,
        layout.legendas_dir,
        layout.revisao_dir,
        layout.relatorios_dir,
        layout.intermediarios_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)
    return layout


def find_project_file(
    output_dir: Path | str, category: str, filename: str
) -> Path:
    """Locate ``filename`` in ``_dados/<category>/`` (legacy root fallback)."""
    root = Path(output_dir).expanduser()
    clean_category = str(category).strip().strip("/")
    dados_candidate = root / "_dados" / clean_category / filename
    if dados_candidate.is_file():
        return dados_candidate
    legacy_candidate = root / filename
    if legacy_candidate.is_file():
        return legacy_candidate
    return dados_candidate


def _tidy_target_dir(layout: ProjectLayout, path: Path) -> Path:
    suffix = path.suffix.lower()
    if path.name.endswith("_catalog.json"):
        return layout.state_dir
    if suffix in {".ass", ".srt"} or path.name == "caption_plan.json":
        return layout.legendas_dir
    if suffix in {".html", ".htm", ".png", ".jpg", ".jpeg", ".webp"}:
        return layout.revisao_dir
    if suffix in {".md", ".txt"}:
        return layout.relatorios_dir
    if suffix == ".json":
        return layout.state_dir
    return layout.intermediarios_dir


def _unique_destination(target: Path) -> Path:
    if not target.exists():
        return target
    counter = 1
    candidate = target.with_name(f"{target.stem}_{counter}{target.suffix}")
    while candidate.exists():
        counter += 1
        candidate = target.with_name(
            f"{target.stem}_{counter}{target.suffix}"
        )
    return candidate


def _job_state_score(payload: dict[str, Any]) -> int:
    return len(payload.get("completed_stages") or []) + len(
        payload.get("manifests") or {}
    )


def _merge_job_state_into(dest: Path, incoming: Path) -> None:
    """Merge a root job state into the `_dados/state` one (no `_1`).

    The more advanced job (completed stages + manifests, then
    newest mtime) wins wholesale; completed/manifests are unioned
    and missing path fields are filled from the loser.
    """
    try:
        dest_payload = json.loads(
            dest.read_text(encoding="utf-8-sig")
        )
        incoming_payload = json.loads(
            incoming.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError, json.JSONDecodeError):
        _shutil_move = shutil.move
        _shutil_move(
            str(incoming),
            str(_unique_destination(dest)),
        )
        return
    if not isinstance(dest_payload, dict) or not isinstance(
        incoming_payload, dict
    ):
        shutil.move(str(incoming), str(_unique_destination(dest)))
        return
    dest_score = _job_state_score(dest_payload)
    incoming_score = _job_state_score(incoming_payload)
    if incoming_score > dest_score or (
        incoming_score == dest_score
        and incoming.stat().st_mtime >= dest.stat().st_mtime
    ):
        winner, loser = incoming_payload, dest_payload
    else:
        winner, loser = dest_payload, incoming_payload
    merged = dict(winner)
    completed = list(
        dict.fromkeys(
            [
                *(winner.get("completed_stages") or []),
                *(loser.get("completed_stages") or []),
            ]
        )
    )
    merged["completed_stages"] = completed
    merged["manifests"] = {
        **(loser.get("manifests") or {}),
        **(winner.get("manifests") or {}),
    }
    stale = [
        stage
        for stage in dict.fromkeys(
            [
                *(winner.get("stale_stages") or []),
                *(loser.get("stale_stages") or []),
            ]
        )
        if stage not in completed
    ]
    merged["stale_stages"] = stale
    for field in _JOB_PATH_FIELDS + ("project_dir", "channel_profile"):
        if not merged.get(field) and loser.get(field):
            merged[field] = loser[field]
    write_json_atomic(dest, merged)
    incoming.unlink(missing_ok=True)


_WORKSPACE_MARKERS = {
    "opencode.json",
    "AGENTS.md",
    "MCP_GUIDES",
    ".opencode",
}
_PROTECTED_ROOT_NAMES = {
    "opencode.json",
    "opencode.json.bak",
    "AGENTS.md",
    "LEIA-ME.txt",
    ".env",
    ".gitignore",
}
_PROTECTED_ROOT_NAMES_FOLDED = {
    name.casefold() for name in _PROTECTED_ROOT_NAMES
}


def _root_job_state_files(root: Path) -> list[Path]:
    found: dict[str, Path] = {}
    for base in (root, root / "_dados" / "state"):
        if not base.is_dir():
            continue
        for candidate in sorted(base.iterdir()):
            if not candidate.is_file():
                continue
            name = candidate.name
            if name == "job_state.json" or name.endswith("_job_state.json"):
                found[str(candidate.resolve())] = candidate
    return [found[key] for key in sorted(found)]


def _protected_source_video_names(root: Path) -> set[str]:
    names: set[str] = set()
    for job_path in _root_job_state_files(root):
        try:
            payload = json.loads(
                job_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        raw = payload.get("source_video")
        if not isinstance(raw, str) or not raw.strip():
            continue
        name = Path(raw.replace("\\", "/")).expanduser().name
        if name:
            names.add(name.casefold())
    return names


def _is_protected_root_name(
    name: str,
    protected_source_names: set[str],
) -> bool:
    folded = name.casefold()
    return (
        folded in _PROTECTED_ROOT_NAMES_FOLDED
        or folded in protected_source_names
        or (folded.startswith("vf_") and folded.endswith("_guide.md"))
        or folded.endswith(".kdenlive.ass")
    )


def _validate_tidy_target(root: Path, *, force: bool) -> None:
    if force:
        return
    if root.is_dir() and any(
        (root / marker).exists() for marker in _WORKSPACE_MARKERS
    ):
        raise ValueError(
            "unsafe_organize_target_workspace: directory looks like an "
            "OpenCode workspace root, pass the project output "
            "subdirectory instead"
        )
    has_project = root.is_dir() and (
        (root / "_dados").is_dir()
        or any(root.glob("*.kdenlive"))
        or bool(_root_job_state_files(root))
    )
    if not has_project:
        raise ValueError(
            "unsafe_organize_target_not_project: directory has no "
            "vf-studio project outputs"
        )


def _tidy_keep_set(
    root: Path,
    final_kdenlive: Path | str | None,
    final_mp4: Path | str | None,
) -> set[Path]:
    keep: set[Path] = set()
    kdenlive_files = sorted(root.glob("*.kdenlive"))
    if final_kdenlive is not None:
        keep.add(Path(final_kdenlive).expanduser().resolve())
    elif kdenlive_files:
        finals = [
            path
            for path in kdenlive_files
            if path.name.endswith("final.kdenlive")
        ]
        chosen = (
            finals[0]
            if finals
            else max(kdenlive_files, key=lambda p: p.stat().st_mtime)
        )
        keep.add(chosen.resolve())
    if final_mp4 is not None:
        keep.add(Path(final_mp4).expanduser().resolve())
    else:
        for candidate in sorted(root.glob("*final.mp4")):
            keep.add(candidate.resolve())
    for kept_path in list(keep):
        if kept_path.suffix.lower() == ".kdenlive":
            sidecar = kept_path.with_name(f"{kept_path.name}.ass")
            if sidecar.is_file():
                keep.add(sidecar.resolve())
    return keep


def _dry_run_tidy(
    root: Path,
    keep: set[Path],
    protected_source_names: set[str],
) -> dict[str, Any]:
    would_move: list[str] = []
    kept_root: list[str] = []
    protected_skipped: list[str] = []
    for candidate in sorted(root.iterdir(), key=lambda p: p.name):
        if candidate.name == "_dados" or candidate.name.startswith("short_"):
            kept_root.append(candidate.name)
            continue
        if candidate.is_file() and _is_protected_root_name(
            candidate.name, protected_source_names
        ):
            protected_skipped.append(candidate.name)
            kept_root.append(candidate.name)
            continue
        if candidate.is_dir():
            if candidate.name == "manifests":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    would_move.append(child.name)
            elif candidate.name == "assets":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    if child.is_dir():
                        for grandchild in sorted(
                            child.iterdir(), key=lambda p: p.name
                        ):
                            would_move.append(grandchild.name)
            elif candidate.name == "stages":
                would_move.append("stages/")
            else:
                kept_root.append(candidate.name)
            continue
        if not candidate.is_file():
            continue
        if candidate.resolve() in keep:
            kept_root.append(candidate.name)
            continue
        would_move.append(candidate.name)
    return {
        "ok": True,
        "dry_run": True,
        "would_move": sorted(would_move),
        "kept_root": sorted(kept_root),
        "protected_skipped": sorted(protected_skipped),
    }


def tidy_project_output(
    output_dir: Path | str,
    *,
    final_kdenlive: Path | str | None = None,
    final_mp4: Path | str | None = None,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Move loose non-final files at the project root into ``_dados/``.

    Refuses OpenCode workspace roots and non-project directories unless
    ``force=True``. Protected metadata, guide files, native subtitle
    sidecars and job ``source_video`` files never leave the root.
    """
    import shutil as _shutil

    root = Path(output_dir).expanduser().resolve()
    _validate_tidy_target(root, force=force)
    keep = _tidy_keep_set(root, final_kdenlive, final_mp4)
    protected_source_names = _protected_source_video_names(root)
    if dry_run:
        return _dry_run_tidy(root, keep, protected_source_names)
    layout = ensure_project_layout(root)
    moved: list[str] = []
    protected_skipped: list[str] = []
    for candidate in sorted(root.iterdir(), key=lambda p: p.name):
        if candidate.name == "_dados" or candidate.name.startswith("short_"):
            continue
        if candidate.is_file() and _is_protected_root_name(
            candidate.name, protected_source_names
        ):
            protected_skipped.append(candidate.name)
            continue
        if candidate.is_dir():
            if candidate.name == "manifests":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    target = _unique_destination(
                        layout.manifests_dir / child.name
                    )
                    _shutil.move(str(child), str(target))
                    moved.append(child.name)
                candidate.rmdir()
            elif candidate.name == "assets":
                for child in sorted(candidate.iterdir(), key=lambda p: p.name):
                    if child.is_dir():
                        dest_dir = layout.dados_dir / "assets" / child.name
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        for grandchild in sorted(
                            child.iterdir(), key=lambda p: p.name
                        ):
                            target = _unique_destination(
                                dest_dir / grandchild.name
                            )
                            _shutil.move(str(grandchild), str(target))
                            moved.append(grandchild.name)
                        child.rmdir()
                candidate.rmdir()
            elif candidate.name == "stages":
                target = _unique_destination(
                    layout.intermediarios_dir / "stages"
                )
                _shutil.move(str(candidate), str(target))
                moved.append("stages/")
            continue
        if not candidate.is_file():
            continue
        if candidate.resolve() in keep:
            continue
        if candidate.suffix == ".json" and (
            candidate.name == "job_state.json"
            or candidate.name.endswith("_job_state.json")
        ):
            dest = layout.state_dir / candidate.name
            if dest.is_file() and dest.resolve() != candidate.resolve():
                _merge_job_state_into(dest, candidate)
                moved.append(candidate.name)
                continue
        target_dir = _tidy_target_dir(layout, candidate)
        target = _unique_destination(target_dir / candidate.name)
        _shutil.move(str(candidate), str(target))
        moved.append(candidate.name)
    return {
        "ok": True,
        "output_dir": str(root),
        "dry_run": False,
        "kept": sorted(path.name for path in keep if path.is_file()),
        "kept_root": sorted(p.name for p in root.iterdir()),
        "protected_skipped": sorted(protected_skipped),
        "moved": moved,
        "layout": layout.as_dict(),
    }


def record_stage_metric(
    output_dir: Path | str,
    stage: str,
    elapsed_sec: float,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Accumulate a stage timing in ``_dados/state/run_metrics.json``."""
    layout = ensure_project_layout(output_dir)
    path = layout.state_dir / "run_metrics.json"
    metrics: dict[str, Any] = {}
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(payload, dict):
                metrics = payload
        except (OSError, ValueError, json.JSONDecodeError):
            metrics = {}
    stages = metrics.get("stages")
    if not isinstance(stages, dict):
        stages = {}
    entry = stages.get(stage)
    if not isinstance(entry, dict):
        entry = {}
    total = float(entry.get("elapsed_sec") or 0.0) + float(elapsed_sec)
    count = int(entry.get("count") or 0) + 1
    entry = {
        "elapsed_sec": round(total, 3),
        "count": count,
        "last_meta": dict(meta or {}),
    }
    stages[stage] = entry
    runs = metrics.get("runs")
    if not isinstance(runs, list):
        runs = []
    runs.append(
        {
            "stage": stage,
            "elapsed_sec": round(float(elapsed_sec), 3),
            "meta": dict(meta or {}),
        }
    )
    metrics = {"stages": stages, "runs": runs}
    write_text_atomic(
        path, json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"
    )
    return metrics
````

## File: vf-core/tests/test_configure_apis.py
````python
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
_SPEC = importlib.util.spec_from_file_location(
    "vf_configure_apis", REPO_ROOT / "tools" / "configure_apis.py"
)
assert _SPEC is not None and _SPEC.loader is not None
configure_apis = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(configure_apis)


def _seed_env(path: Path) -> Path:
    path.write_text(
        "# meu .env\n"
        "PIXABAY_API_KEY=abcd1234efgh5678\n"
        "\n"
        "# outra secao\n"
        "PEXELS_API_KEY=\n",
        encoding="utf-8",
    )
    return path


def test_status_masks_secrets(tmp_path: Path, capsys) -> None:
    env_path = _seed_env(tmp_path / ".env")
    rc = configure_apis.main(
        ["--status", "--env-file", str(env_path)]
    )
    out = capsys.readouterr().out
    assert rc == 0
    for spec in configure_apis.API_SPECS:
        assert spec["id"] in out
        assert spec["env_key"] in out
    assert "abcd...5678" in out
    assert "abcd1234efgh5678" not in out
    assert "[VAZIA]" in out


def test_set_and_unset_preserve_comments(
    tmp_path: Path, capsys
) -> None:
    env_path = _seed_env(tmp_path / ".env")
    assert (
        configure_apis.main(
            [
                "--set",
                "UNSPLASH_ACCESS_KEY='quote-key-123456'",
                "--env-file",
                str(env_path),
            ]
        )
        == 0
    )
    text = env_path.read_text(encoding="utf-8")
    assert "# meu .env" in text
    assert "# outra secao" in text
    assert "UNSPLASH_ACCESS_KEY=quote-key-123456" in text
    assert "quote-key-123456" not in capsys.readouterr().out

    assert (
        configure_apis.main(
            [
                "--unset",
                "PIXABAY_API_KEY",
                "--env-file",
                str(env_path),
            ]
        )
        == 0
    )
    text = env_path.read_text(encoding="utf-8")
    assert "PIXABAY_API_KEY=\n" in text
    assert "abcd1234efgh5678" not in text


def test_set_unknown_key_fails(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    rc = configure_apis.main(
        ["--set", "NOPE_KEY=x", "--env-file", str(env_path)]
    )
    assert rc == 1
    assert not env_path.exists()


def _fake(status: int):
    def fetch(url, headers=None, timeout=None):
        return SimpleNamespace(status_code=status)

    return fetch


def test_provider_key_status_mapping() -> None:
    ok = configure_apis.test_provider_key(
        "pixabay", "some-key-123456", http_get_fn=_fake(200)
    )
    assert ok == {
        "ok": True,
        "provider": "pixabay",
        "status_code": 200,
        "message": "ok",
    }
    invalid = configure_apis.test_provider_key(
        "pixabay", "bad-key", http_get_fn=_fake(401)
    )
    assert invalid["ok"] is False
    assert invalid["message"] == "chave_invalida"
    limited = configure_apis.test_provider_key(
        "coverr", "some-key", http_get_fn=_fake(429)
    )
    assert limited["message"] == "rate_limit"

    def boom(url, headers=None, timeout=None):
        raise OSError("network down")

    rede = configure_apis.test_provider_key(
        "pexels", "some-key", http_get_fn=boom
    )
    assert rede == {
        "ok": False,
        "provider": "pexels",
        "status_code": 0,
        "message": "erro_rede",
    }
    with pytest.raises(ValueError, match="unknown_api_provider"):
        configure_apis.test_provider_key(
            "nope", "k", http_get_fn=_fake(200)
        )


def test_test_cli_invalid_key_exit1_no_leak(
    tmp_path: Path, capsys
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "PIXABAY_API_KEY=super-secret-value-99\n", encoding="utf-8"
    )
    rc = configure_apis.main(
        ["--test", "pixabay", "--env-file", str(env_path)],
        http_get_fn=lambda url, headers=None, timeout=None: (
            SimpleNamespace(status_code=403)
        ),
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "chave_invalida" in out
    assert "super-secret-value-99" not in out


def test_interactive_menu_set_normalizes_and_masks(
    tmp_path: Path,
) -> None:
    env_path = tmp_path / ".env"
    answers = iter(
        ["1", "n", '  "abcd123456789"  ', "n", "0"]
    )
    printed: list[str] = []

    def fake_input(_prompt: str = "") -> str:
        return next(answers)

    rc = configure_apis.interactive_menu(
        env_path,
        input_fn=fake_input,
        print_fn=printed.append,
        open_fn=lambda _url: None,
    )
    output = "\n".join(printed)
    assert rc == 0
    text = env_path.read_text(encoding="utf-8")
    assert "PIXABAY_API_KEY=abcd123456789" in text
    assert "abcd123456789" not in output
    assert "abcd...6789" in output


def test_interactive_menu_empty_keeps_and_limpar_clears(
    tmp_path: Path,
) -> None:
    env_path = _seed_env(tmp_path / ".env")
    answers = iter(["1", "n", "", "0"])
    configure_apis.interactive_menu(
        env_path,
        input_fn=lambda _prompt="": next(answers),
        print_fn=lambda _msg: None,
        open_fn=lambda _url: None,
    )
    assert "abcd1234efgh5678" in env_path.read_text(encoding="utf-8")

    answers = iter(["1", "n", "LIMPAR", "0"])
    configure_apis.interactive_menu(
        env_path,
        input_fn=lambda _prompt="": next(answers),
        print_fn=lambda _msg: None,
        open_fn=lambda _url: None,
    )
    assert "PIXABAY_API_KEY=\n" in env_path.read_text(
        encoding="utf-8"
    )


def test_repo_artifacts_exist() -> None:
    bat = (REPO_ROOT / "configurar_apis.bat").read_text(
        encoding="utf-8"
    )
    assert "chcp 65001" in bat
    assert "PYTHONUTF8=1" in bat
    assert "tools\\configure_apis.py" in bat
    assert "--project" in bat

    guide = (REPO_ROOT / "docs" / "APIS_E_CHAVES.md").read_text(
        encoding="utf-8"
    )
    for fragment in (
        "PIXABAY_API_KEY",
        "COVERR_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "PEXELS_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
        "https://coverr.co/developers",
        "monetizado",
    ):
        assert fragment in guide

    themes_doc = (REPO_ROOT / "docs" / "THEMES.md").read_text(
        encoding="utf-8"
    )
    assert "BrandTheme" in themes_doc
    for name in ("bernardes_ai", "canal_principal"):
        theme_path = REPO_ROOT / "themes" / f"{name}.json"
        assert theme_path.is_file()
    from vf_core.themes import load_brand_theme

    assert (
        load_brand_theme(
            theme_path=REPO_ROOT / "themes" / "bernardes_ai.json"
        ).name
        == "bernardes_ai"
    )
    assert (
        load_brand_theme(
            theme_path=REPO_ROOT / "themes" / "canal_principal.json"
        ).caption_active_hex
        == "#EC4899"
    )

    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "\n.env\n" in gitignore
    assert "!.env.example" in gitignore

    example = (REPO_ROOT / ".env.example").read_text(
        encoding="utf-8"
    )
    for env_key in (
        "PIXABAY_API_KEY",
        "COVERR_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "PEXELS_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
    ):
        assert env_key in example


def test_default_http_get_closes_http_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io
    import urllib.error
    import urllib.request

    calls: list[str] = []
    error = urllib.error.HTTPError(
        "https://api.test/x", 401, "unauthorized", hdrs=None,
        fp=io.BytesIO(b"no"),
    )
    error.close = lambda: calls.append("closed")  # type: ignore[method-assign]

    def raising_urlopen(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(
        configure_apis.urllib.request, "urlopen", raising_urlopen
    )
    response = configure_apis._default_http_get("https://api.test/x")
    assert response.status_code == 401
    assert calls == ["closed"]


def test_main_without_env_file_persists_to_user_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text("EXISTING=1\n", encoding="utf-8")
    monkeypatch.chdir(workspace)
    rc = configure_apis.main(
        ["--set", "PIXABAY_API_KEY=abcd1234secret"]
    )
    assert rc == 0
    user_env = home / ".vf-studio" / ".env"
    assert user_env.is_file()
    assert "PIXABAY_API_KEY=abcd1234secret" in user_env.read_text(
        encoding="utf-8"
    )
    assert "PIXABAY_API_KEY=abcd1234secret" in (
        workspace / ".env"
    ).read_text(encoding="utf-8")


def test_configured_values_local_wins_over_user(tmp_path: Path) -> None:
    user_env = tmp_path / "user.env"
    local_env = tmp_path / "local.env"
    user_env.write_text(
        "PIXABAY_API_KEY=user_key\nFREESOUND_API_KEY=fs_user\n",
        encoding="utf-8",
    )
    local_env.write_text(
        "PIXABAY_API_KEY=local_key\n", encoding="utf-8"
    )
    values = configure_apis._configured_values(user_env, local_env)
    # Runtime precedence: workspace .env > persistent user .env.
    assert values["PIXABAY_API_KEY"] == "local_key"
    assert values["FREESOUND_API_KEY"] == "fs_user"


def test_main_unset_clears_user_and_local_mirror_only_if_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text(
        "PIXABAY_API_KEY=local_secret\nOUTRA=1\n", encoding="utf-8"
    )
    monkeypatch.chdir(workspace)
    rc = configure_apis.main(["--set", "PIXABAY_API_KEY=abcd1234secret"])
    assert rc == 0
    rc = configure_apis.main(["--unset", "PIXABAY_API_KEY"])
    assert rc == 0
    user_env = home / ".vf-studio" / ".env"
    assert "abcd1234secret" not in user_env.read_text(encoding="utf-8")
    local_text = (workspace / ".env").read_text(encoding="utf-8")
    assert "local_secret" not in local_text
    assert "OUTRA=1" in local_text

    # Unset when the mirror does not contain the key must not
    # create a stray KEY= line locally.
    workspace2 = tmp_path / "ws2"
    workspace2.mkdir()
    (workspace2 / ".env").write_text("OUTRA=2\n", encoding="utf-8")
    monkeypatch.chdir(workspace2)
    rc = configure_apis.main(["--unset", "PIXABAY_API_KEY"])
    assert rc == 0
    assert "PIXABAY_API_KEY" not in (workspace2 / ".env").read_text(
        encoding="utf-8"
    )
````

## File: vf-core/tests/test_core_phase1_media.py
````python
from __future__ import annotations

import ast
import os
import wave
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

import vf_core
import vf_core.ffmpeg as ffmpeg_module
from vf_core.audio import (
    measure_loudness,
    normalize_loudness_2pass,
    read_wav_mono_float32,
)
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    ReviewItem,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    atomic_replace_with_lock_fallback,
    build_filter_complex_args,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.fonts import prepare_isolated_fonts_dir
from vf_core.nvenc import nvenc_args, probe_nvenc


def _transcript() -> EditedTranscript:
    word = EditedWord(
        word="ola",
        edited_start_sec=0.0,
        edited_end_sec=0.5,
        source_start_sec=1.0,
        source_end_sec=1.5,
        clip_id="1",
        prob=0.9,
    )
    sentence = EditedSentence(
        id=0,
        clip_id="1",
        edited_start_sec=0.0,
        edited_end_sec=0.5,
        source_start_sec=1.0,
        source_end_sec=1.5,
        text="ola",
        words=[word],
    )
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=0.5,
        sentences=[sentence],
    )


def test_vf_core_does_not_import_vf_cut() -> None:
    source_dir = Path(vf_core.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert module != "vf_cut"
                assert not module.startswith("vf_cut.")


def test_contracts_are_strict_and_roundtrip(tmp_path: Path) -> None:
    transcript = _transcript()
    assert transcript.schema_version == 1
    assert transcript.sentences[0].words[0].word == "ola"

    with pytest.raises(ValidationError):
        EditedWord(
            word="x",
            edited_start_sec=2.0,
            edited_end_sec=1.5,
            source_start_sec=0.0,
            source_end_sec=1.0,
        )
    with pytest.raises(ValidationError):
        EditedWord(
            word="x",
            edited_start_sec=0.0,
            edited_end_sec=1.0,
            source_start_sec=0.0,
            source_end_sec=1.0,
            unexpected=True,
        )
    with pytest.raises(ValidationError):
        AssetEntry(
            asset_id="../evil",
            stage="broll",
            kind="video",
            path="x.mp4",
            start_sec=0.0,
            end_sec=1.0,
            duration_sec=1.0,
        )
    with pytest.raises(ValidationError):
        AssetEntry(
            asset_id="ok",
            stage="broll",
            kind="video",
            path="x.mp4",
            start_sec=1.0,
            end_sec=1.0,
            duration_sec=1.0,
        )
    with pytest.raises(ValidationError):
        ReviewItem(
            asset_id="bad id",
            kind="video",
            local_path="x.mp4",
            start_sec=0.0,
            end_sec=1.0,
        )

    target = tmp_path / "nested" / "edited_transcript.json"
    write_json_atomic(target, transcript)
    assert target.is_file()
    assert not list(target.parent.glob("*.tmp"))
    assert read_json_model(target, EditedTranscript) == transcript

    bom_path = target.parent / "bom.json"
    bom_path.write_text(
        "\ufeff" + target.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    assert read_json_model(bom_path, EditedTranscript) == transcript

    manifest = StageManifest(
        stage="captions",
        base_video="/tmp/base.mp4",
        kdenlive_path="/tmp/base.kdenlive",
        created_at_utc="2026-12-08T00:00:00Z",
    )
    write_json_atomic(tmp_path / "manifest.json", manifest)
    loaded_manifest = read_json_model(
        tmp_path / "manifest.json",
        StageManifest,
    )
    assert loaded_manifest.kdenlive_path == "/tmp/base.kdenlive"

    job = JobState(
        job_id="job-1",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        kdenlive_path="/tmp/source.kdenlive",
        completed_stages=["cut"],
    )
    write_json_atomic(tmp_path / "job_state.json", job)
    loaded_job = read_json_model(tmp_path / "job_state.json", JobState)
    assert loaded_job.kdenlive_path == "/tmp/source.kdenlive"


def _make_mp4(tmp_path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    output = tmp_path / "sample.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-t",
            "1",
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
            str(output),
        ],
        timeout=60.0,
        stage="test_mp4",
    )
    return output


def test_probe_media_reports_full_metadata(tmp_path: Path) -> None:
    source = _make_mp4(tmp_path)
    probe = probe_media(source)
    assert probe.path == str(source.resolve())
    assert abs(probe.duration_sec - 1.0) <= 0.1
    assert (probe.width, probe.height) == (320, 180)
    assert (probe.fps_num, probe.fps_den) == (30, 1)
    assert 28 <= probe.total_frames <= 32
    assert probe.has_video is True
    assert probe.has_audio is True
    assert probe.sample_rate == 48000
    assert probe.channels == 2
    assert probe.bit_rate > 0
    assert probe.audio_bit_rate > 0
    assert probe.video_stream_index == 0
    assert probe.audio_stream_index == 1
    assert probe.video_codec == "h264"
    assert probe.audio_codec == "aac"
    assert probe.pix_fmt == "yuv420p"
    assert probe.file_size == source.stat().st_size


def test_filter_args_and_atomic_replace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    short_args = build_filter_complex_args(
        "null",
        tmp_path / "work",
    )
    assert short_args == ["-filter_complex", "null"]

    long_graph = "null," * 1300
    long_args = build_filter_complex_args(
        long_graph,
        tmp_path / "work",
        name="long_filter.txt",
    )
    assert long_args[0] in {
        "-/filter_complex",
        "-filter_complex_script",
    }
    assert Path(long_args[1]).read_text(encoding="utf-8") == long_graph

    temporary = tmp_path / "temporary.mp4"
    target = tmp_path / "target.mp4"
    temporary.write_bytes(b"new")
    target.write_bytes(b"old")
    actual, warning = atomic_replace_with_lock_fallback(
        temporary,
        target,
    )
    assert actual == target
    assert warning is None
    assert target.read_bytes() == b"new"

    original_replace = os.replace

    def locked_replace(source_path: object, target_path: object) -> None:
        if Path(target_path) == target:
            raise PermissionError("locked")
        original_replace(source_path, target_path)

    monkeypatch.setattr(ffmpeg_module.os, "replace", locked_replace)
    temporary = tmp_path / "temporary_2.mp4"
    temporary.write_bytes(b"new2")
    actual, warning = atomic_replace_with_lock_fallback(
        temporary,
        target,
    )
    assert actual == tmp_path / "target_2.mp4"
    assert warning == "output_file_locked_used_suffix"
    assert actual.read_bytes() == b"new2"

    temporary = tmp_path / "temporary_3.mp4"
    temporary.write_bytes(b"new3")
    with pytest.raises(CoreMediaError) as error:
        atomic_replace_with_lock_fallback(
            temporary,
            target,
            auto_suffix_if_locked=False,
        )
    assert error.value.code == "output_file_locked"


def test_run_ffmpeg_safe_timeout() -> None:
    ffmpeg = find_ffmpeg()
    with pytest.raises(CoreMediaError) as error:
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1920x1080:rate=60:duration=60",
                "-c:v",
                "libx264",
                "-preset",
                "veryslow",
                "-f",
                "null",
                "-",
            ],
            timeout=0.2,
            stage="timeout_test",
        )
    assert error.value.code == "ffmpeg_timeout"


def test_nvenc_probe_and_args() -> None:
    probe = probe_nvenc()
    assert probe.encoder in {"h264_nvenc", "libx264"}

    preview = nvenc_args(probe, quality="preview", preset="p1", cq=28)
    final = nvenc_args(probe, quality="final", preset="p4", cq=19)
    assert "-spatial_aq" not in " ".join(preview)
    assert "-spatial_aq" not in " ".join(final)

    if probe.available:
        assert "h264_nvenc" in preview
        assert "-preset" in preview and "p1" in preview
        assert "-preset" in final and "p4" in final
        assert "-cq" in preview and "28" in preview
        assert "-cq" in final and "19" in final
    else:
        assert "libx264" in preview
        assert "-crf" in preview and "28" in preview
        assert "-crf" in final and "19" in final


def test_source_avoids_forbidden_flags_and_procedural_audio() -> None:
    source_dir = Path(vf_core.__file__).parent
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(source_dir.glob("*.py"))
    )
    assert "-spatial_aq" not in text
    for synthesized in ("sine=", "aevalsrc", "anoisesrc"):
        assert synthesized not in text


def _write_wav(
    path: Path,
    *,
    sample_width: int = 2,
    amplitude: float = 0.05,
    seconds: float = 2.0,
    sample_rate: int = 48000,
    frequency: float = 440.0,
) -> None:
    time = np.arange(int(seconds * sample_rate), dtype=np.float64)
    signal = amplitude * np.sin(2.0 * np.pi * frequency * time / sample_rate)
    if sample_width == 2:
        raw = (signal * 32767.0).astype("<i2").tobytes()
    elif sample_width == 3:
        values = np.clip(
            (signal * 8388607.0).astype(np.int32),
            -8388608,
            8388607,
        )
        raw = b"".join(
            (int(value) & 0xFFFFFF).to_bytes(3, "little")
            for value in values
        )
    else:
        raise ValueError("unsupported test sample width")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(sample_width)
        handle.setframerate(sample_rate)
        handle.writeframes(raw)


def test_loudness_and_wav_readers(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    normalized = tmp_path / "normalized.wav"
    _write_wav(source, amplitude=0.077)

    measured, _ = measure_loudness(source)
    assert -27.0 <= measured <= -25.0

    result = normalize_loudness_2pass(
        source,
        normalized,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
    )
    assert normalized.is_file()
    assert set(result) == {
        "input_lufs",
        "output_lufs",
        "applied_gain_db",
    }
    output_lufs, output_tp = measure_loudness(normalized)
    assert abs(output_lufs - (-16.0)) <= 0.8
    assert output_tp <= -1.5

    samples, rate = read_wav_mono_float32(source)
    assert rate == 48000
    assert samples.dtype == np.float32
    assert samples.size == 2 * 48000
    assert 0.06 <= float(np.max(np.abs(samples))) <= 0.09

    wav24 = tmp_path / "source24.wav"
    _write_wav(wav24, sample_width=3, amplitude=0.5)
    samples24, rate24 = read_wav_mono_float32(wav24)
    assert rate24 == 48000
    assert samples24.size == 2 * 48000
    assert 0.45 <= float(np.max(np.abs(samples24))) <= 0.55
    assert samples24.dtype == np.float32

    same_path = tmp_path / "same.wav"
    same_path.write_bytes(source.read_bytes())
    normalize_loudness_2pass(same_path, same_path)
    same_lufs, _ = measure_loudness(same_path)
    assert abs(same_lufs - (-16.0)) <= 0.8


def test_fonts_and_browser(tmp_path: Path) -> None:
    fonts_dir = prepare_isolated_fonts_dir(tmp_path / "work")
    fonts = list(fonts_dir.glob("*.ttf"))
    assert 1 <= len(fonts) <= 3
    for font in fonts:
        assert font.stat().st_size > 0

    with pytest.raises(CoreMediaError) as error:
        prepare_isolated_fonts_dir(
            tmp_path / "missing",
            font_names=("__missing_font__.ttf",),
        )
    assert error.value.code == "font_not_found"

    browser = find_windows_browser()
    assert browser is None or isinstance(browser, Path)


def test_read_wav_zero_frames_returns_empty(tmp_path: Path) -> None:
    import wave as wav_module

    target = tmp_path / "empty.wav"
    with wav_module.open(str(target), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"")
    samples, rate = read_wav_mono_float32(target)
    assert rate == 16000
    assert samples.dtype == np.float32
    assert samples.size == 0


def test_atomic_replace_retries_permission_error_on_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    from vf_core.ffmpeg import atomic_replace_with_lock_fallback

    source = tmp_path / "render.tmp.mp4"
    source.write_bytes(b"video")
    target = tmp_path / "final.mp4"
    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src, dst):
        attempts["count"] += 1
        if attempts["count"] <= 2 and str(dst) == str(target):
            raise PermissionError(5, "Access is denied")
        return original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    actual, warning = atomic_replace_with_lock_fallback(
        source, target, auto_suffix_if_locked=True
    )
    assert actual == target
    assert warning is None
    assert target.read_bytes() == b"video"
    assert attempts["count"] == 3


def test_job_state_bus_fields_default_retrocompat(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState

    legacy = {
        "schema_version": 1,
        "job_id": "legacy",
        "project_dir": str(tmp_path),
        "source_video": "/tmp/source.mp4",
        "base_video": "",
        "base_timeline_path": "",
        "edited_transcript_path": "",
        "cut_aligned_words_path": "",
        "kdenlive_path": "",
        "completed_stages": ["cut"],
        "skipped_stages": [],
        "manifests": {},
    }
    job = _JobState.model_validate(legacy)
    assert job.channel_profile == ""
    assert job.source_transcript_path == ""
    assert job.audio_envelope_path == ""
    assert job.scene_map_path == ""
    assert job.glossary == []
    word = EditedWord(
        word="ola",
        edited_start_sec=0.0,
        edited_end_sec=0.5,
        source_start_sec=0.0,
        source_end_sec=0.5,
    )
    assert word.timing_source == "whisper"


def test_load_audio_envelope_roundtrip_and_none(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        AudioEnvelope as _AudioEnvelope,
    )
    from vf_core.contracts import (
        load_audio_envelope as _load_env,
    )

    envelope = _AudioEnvelope(
        rms_db_10ms=[-40.0, -30.0, -20.0],
        noise_floor_db=-50.0,
    )
    env_path = tmp_path / "edited_audio_envelope.json"
    write_json_atomic(env_path, envelope)
    assert _load_env(env_path) == envelope
    job = JobState(
        job_id="job-env",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        audio_envelope_path="edited_audio_envelope.json",
    )
    assert _load_env(job) == envelope
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    assert _load_env(job_path) == envelope
    empty = JobState(
        job_id="job-empty",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
    )
    assert _load_env(empty) is None
    missing = JobState(
        job_id="job-missing",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        audio_envelope_path="nope.json",
    )
    assert _load_env(missing) is None


def test_wrap_audio_to_black_mkv_real(tmp_path: Path) -> None:
    from vf_core.ffmpeg import (
        find_ffmpeg as _find_ffmpeg,
    )
    from vf_core.ffmpeg import (
        probe_media as _probe,
    )
    from vf_core.ffmpeg import (
        run_ffmpeg_safe as _run,
    )
    from vf_core.ffmpeg import (
        wrap_audio_to_black_mkv,
    )

    wav = tmp_path / "voice.wav"
    _run(
        [
            _find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-c:a",
            "pcm_s16le",
            str(wav),
        ],
        timeout=60.0,
        stage="wrap_test_tone",
    )
    dest = tmp_path / "canvas.mkv"
    result = wrap_audio_to_black_mkv(wav, dest)
    assert result == dest.resolve()
    assert dest.is_file()
    probe = _probe(dest)
    assert probe.has_video is True
    assert probe.has_audio is True
    assert abs(probe.duration_sec - 2.0) <= 0.35
    assert not list(tmp_path.glob("*.mp4"))
    with pytest.raises(ValueError, match="output_must_be_mkv"):
        wrap_audio_to_black_mkv(wav, tmp_path / "bad.mp4")


def test_job_state_hide_v1_default(tmp_path: Path) -> None:
    job = JobState(
        job_id="j",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
    )
    assert job.hide_v1 is False


def test_normalize_loudness_2pass_with_pre_filter(
    tmp_path: Path,
) -> None:
    source = tmp_path / "prefilter_source.wav"
    normalized = tmp_path / "prefilter_normalized.wav"
    _write_wav(source, amplitude=0.077)

    result = normalize_loudness_2pass(
        source,
        normalized,
        target_lufs=-16.0,
        true_peak_dbtp=-1.5,
        pre_filter="highpass=f=80",
    )
    assert normalized.is_file()
    output_lufs, output_tp = measure_loudness(normalized)
    assert abs(output_lufs - (-16.0)) <= 0.5
    assert output_tp <= -1.5
    assert abs(result["output_lufs"] - output_lufs) <= 0.05


def test_probe_media_rotation_display_dimensions(
    tmp_path: Path,
) -> None:
    import struct as _struct

    from vf_core.ffmpeg import find_ffmpeg as _find_ffmpeg
    from vf_core.ffmpeg import probe_media as _probe_media
    from vf_core.ffmpeg import run_ffmpeg_safe as _run

    source = tmp_path / "rotated.mp4"
    _run(
        [
            _find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=640x360:d=1:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:d=1",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(source),
        ],
        timeout=120.0,
        stage="rotation_probe_fixture",
    )
    # ffmpeg 6.1 ignores rotate=90 metadata on encode; patch the
    # first tkhd display matrix to a 90-degree rotation instead
    # (what real phones/Pixabay files carry).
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

    probe = _probe_media(source)

    assert probe.rotation in (90, 270)
    assert probe.display_width == probe.height
    assert probe.display_height == probe.width
````

## File: vf-core/tests/test_core_phase2_kdenlive_and_melt.py
````python
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from vf_core.audio import measure_loudness
from vf_core.env import load_workspace_env
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveCornersSpec,
    KdenliveCropSpec,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    KdenliveVolumeKeyframe,
    compile_kdenlive_project,
    compute_kdenlive_file_hash,
    frames_to_mlt_timecode,
    validate_kdenlive_file,
)
from vf_core.melt import find_melt, render_kdenlive_mp4
from vf_core.qa_sheet import generate_qa_contact_sheet


def _property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _write_bytes(path: Path, size: int = 32) -> Path:
    path.write_bytes(b"x" * size)
    return path


def _ass_file(path: Path, *, start: str = "0:00:03.20") -> Path:
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Kdenlive Extradata]",
                "Version: 1.0",
                "",
                "[V4+ Styles]",
                (
                    "Format: Name, Fontname, Fontsize, PrimaryColour, "
                    "SecondaryColour, OutlineColour, BackColour, Bold, "
                    "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
                    "Angle, BorderStyle, Outline, Shadow, Alignment, "
                    "MarginL, MarginR, MarginV, Encoding"
                ),
                (
                    "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,"
                    "&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,"
                    "2,10,10,20,1"
                ),
                "",
                "[Events]",
                (
                    "Format: Layer, Start, End, Style, Name, MarginL, "
                    "MarginR, MarginV, Effect, Text"
                ),
                f"Dialogue: 0,{start},0:00:03.80,Default,,0,0,0,,"
                "Teste ação rápida",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _profile(width: int, height: int, fps: int) -> KdenliveProfile:
    return KdenliveProfile(
        width=width,
        height=height,
        fps_num=fps,
        fps_den=1,
        description=f"{width}x{height} test",
        profile_id=f"test_{width}x{height}_{fps}",
    )


def test_frames_to_mlt_timecode_exact() -> None:
    cases = [
        (1, 25, 1, "00:00:00.040"),
        (25, 25, 1, "00:00:01.000"),
        (1, 30, 1, "00:00:00.033"),
        (30, 30, 1, "00:00:01.000"),
        (31, 30, 1, "00:00:01.033"),
        (1, 60, 1, "00:00:00.017"),
        (60, 60, 1, "00:00:01.000"),
        (1, 30000, 1001, "00:00:00.033"),
        (30000, 30000, 1001, "00:16:41.000"),
    ]
    for frame, fps_num, fps_den, expected in cases:
        assert (
            frames_to_mlt_timecode(frame, fps_num, fps_den) == expected
        )
    with pytest.raises(ValueError):
        frames_to_mlt_timecode(-1, 25, 1)
    with pytest.raises(ValueError):
        frames_to_mlt_timecode(1, 0, 1)


def test_compute_kdenlive_file_hash_rules(tmp_path: Path) -> None:
    small = tmp_path / "small.bin"
    small.write_bytes(b"abc")
    assert (
        compute_kdenlive_file_hash(small)
        == hashlib.md5(b"abc").hexdigest()
    )

    big = tmp_path / "big.bin"
    big.write_bytes(b"a" * 2_100_000)
    expected = hashlib.md5(
        big.read_bytes()[:1_000_000]
        + big.read_bytes()[-1_000_000:]
    ).hexdigest()
    assert compute_kdenlive_file_hash(big) == expected

    missing = tmp_path / "missing.bin"
    assert compute_kdenlive_file_hash(missing) == hashlib.md5(
        missing.as_posix().encode("utf-8")
    ).hexdigest()


def _rich_spec(tmp_path: Path) -> tuple[KdenliveProjectSpec, Path]:
    source = _write_bytes(tmp_path / "source.mp4")
    image = _write_bytes(tmp_path / "overlay.png")
    ass = _ass_file(tmp_path / "subtitles.ass")
    profile = _profile(1920, 1080, 60)
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=1920,
                width=1920,
                height=1080,
                fps_num=60,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="overlay",
                path=str(image),
                kind="image",
                duration_frames=30,
                width=1920,
                height=1080,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=1800,
                        duration_frames=120,
                        av_group_key="group-1",
                        video_fade_in_frames=10,
                        video_fade_out_frames=10,
                        transform_keyframes=[
                            KdenliveTransformKeyframe(
                                frame_offset=0,
                                x=0,
                                y=0,
                                width=1920,
                                height=1080,
                            ),
                            KdenliveTransformKeyframe(
                                frame_offset=60,
                                x=100,
                                y=0,
                                width=1920,
                                height=1080,
                                opacity=0.8,
                            ),
                        ],
                    ),
                    KdenliveClipItem(
                        asset_id="overlay",
                        timeline_in_frame=150,
                        source_in_frame=0,
                        duration_frames=30,
                    ),
                ],
            ),
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=1800,
                        duration_frames=120,
                        av_group_key="group-1",
                        fade_in_frames=10,
                        fade_out_frames=10,
                        volume_keyframes=[
                            KdenliveVolumeKeyframe(frame_offset=0, db=0.0),
                            KdenliveVolumeKeyframe(frame_offset=60, db=-6.0),
                        ],
                    )
                ],
            ),
        ],
        subtitle_ass_path=str(ass),
    )
    return spec, ass


def test_compile_kdenlive_v11_schema_and_rules(tmp_path: Path) -> None:
    spec, ass = _rich_spec(tmp_path)
    output = tmp_path / "project.kdenlive"
    assert compile_kdenlive_project(spec, output) == output
    assert not list(tmp_path.glob(".*.tmp"))

    root = ET.parse(output).getroot()
    for entry in root.findall(".//entry"):
        assert entry.find("property[@name='kdenlive:id']") is not None
    assert root.get("version") == "7.43.0"
    assert root.get("root") == tmp_path.resolve().as_posix()
    profile = root.find("profile")
    assert profile is not None
    assert profile.get("display_aspect_num") == "16"
    assert profile.get("display_aspect_den") == "9"
    assert profile.get("frame_rate_num") == "60"

    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    assert _property(main_bin, "kdenlive:docproperties.version") == "1.1"
    assert (
        _property(main_bin, "kdenlive:docproperties.kdenliveversion")
        == "26.08.2"
    )
    sequence = next(
        tractor
        for tractor in root.findall("tractor")
        if _property(tractor, "kdenlive:producer_type") == "17"
    )
    sequence_uuid = _property(sequence, "kdenlive:uuid")
    assert sequence_uuid.startswith("{")
    assert (
        _property(main_bin, "kdenlive:docproperties.activetimeline")
        == sequence_uuid
    )
    assert _property(sequence, "kdenlive:maxduration") == "180"
    assert _property(sequence, "kdenlive:duration") == "00:00:03.000"
    assert sequence.get("out") == "00:00:02.983"

    project_tractor = next(
        tractor
        for tractor in root.findall("tractor")
        if _property(tractor, "kdenlive:projectTractor") == "1"
    )
    assert project_tractor.get("id") == "tractor_project"
    assert project_tractor.find("track") is not None

    sequence_tracks = sequence.findall("track")
    assert [track.get("producer") for track in sequence_tracks] == [
        "producer0",
        "tractor1",
        "tractor2",
    ]
    audio_tractor = root.find("tractor[@id='tractor1']")
    video_tractor = root.find("tractor[@id='tractor2']")
    assert audio_tractor is not None
    assert video_tractor is not None
    assert _property(audio_tractor, "kdenlive:audio_track") == "1"
    assert _property(video_tractor, "kdenlive:audio_track") == ""
    assert [
        track.get("hide") for track in audio_tractor.findall("track")
    ] == ["video", "video"]
    assert [
        track.get("hide") for track in video_tractor.findall("track")
    ] == ["audio", "audio"]

    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    audio_entry = playlist0.find("entry")
    assert audio_entry is not None
    assert audio_entry.get("producer") == "chain0_t1"
    assert audio_entry.get("in") == "00:00:30.000"
    assert audio_entry.get("out") == "00:00:31.983"
    audio_filter_ids = [
        _property(item, "kdenlive_id")
        for item in audio_entry.findall("filter")
    ]
    assert "fadein" in audio_filter_ids
    assert "fadeout" in audio_filter_ids
    assert "volume" in audio_filter_ids

    playlist2 = root.find("playlist[@id='playlist2']")
    assert playlist2 is not None
    blank = playlist2.find("blank")
    assert blank is not None
    assert blank.get("length") == "00:00:00.500"
    video_entry = playlist2.find("entry")
    assert video_entry is not None
    assert video_entry.get("producer") == "chain0_t2"
    video_filter_ids = [
        _property(item, "kdenlive_id")
        for item in video_entry.findall("filter")
    ]
    assert "fade_from_black" in video_filter_ids
    assert "fade_to_black" in video_filter_ids
    assert "qtblend" in video_filter_ids

    transform = next(
        item
        for item in video_entry.findall("filter")
        if _property(item, "mlt_service") == "qtblend"
    )
    rect = _property(transform, "rect")
    assert "00:00:30.000=" in rect
    assert "00:00:31.000=" in rect
    assert "00:00:00.000=" not in rect

    groups_raw = _property(
        sequence,
        "kdenlive:sequenceproperties.groups",
    )
    groups = json.loads(groups_raw)
    assert groups == [
        {
            "children": [
                {"data": "0:0:-1", "leaf": "clip", "type": "Leaf"},
                {"data": "1:0:-1", "leaf": "clip", "type": "Leaf"},
            ],
            "type": "AVSplit",
        }
    ]

    sidecar = output.with_name(f"{output.name}.ass")
    assert sidecar.is_file()
    assert sidecar.read_bytes() == Path(ass).read_bytes()
    subtitle_file = sidecar.name
    assert _property(
        sequence,
        "kdenlive:sequenceproperties.subtitlesList",
    ) == json.dumps(
        [{"file": subtitle_file, "id": 0, "name": "Subtitles"}],
        ensure_ascii=False,
    )
    subtitle_filter = next(
        item
        for item in sequence.findall("filter")
        if _property(item, "mlt_service") == "avfilter.subtitles"
    )
    assert _property(subtitle_filter, "av.filename") == (
        sidecar.resolve().as_posix()
    )
    assert (
        _property(
            root.find("chain[@id='chain0']"),
            "resource",
        )
        == "source.mp4"
    )

    report = validate_kdenlive_file(output)
    assert report == {
        "ok": True,
        "version": "1.1",
        "audio_tracks": 1,
        "video_tracks": 1,
        "audio_clips": 1,
        "video_clips": 2,
        "subtitle_file": subtitle_file,
        "total_frames": 180,
    }


def test_compile_vertical_profile_and_absolute_paths(
    tmp_path: Path,
) -> None:
    source = _write_bytes(tmp_path / "vertical.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1080, 1920, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=90,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
        ],
    )
    output = tmp_path / "vertical.kdenlive"
    compile_kdenlive_project(
        spec,
        output,
        use_relative_inside_root=False,
    )
    root = ET.parse(output).getroot()
    profile = root.find("profile")
    assert profile is not None
    assert profile.get("display_aspect_num") == "9"
    assert profile.get("display_aspect_den") == "16"
    chain = root.find("chain[@id='chain0']")
    assert chain is not None
    assert _property(chain, "resource") == source.resolve().as_posix()
    report = validate_kdenlive_file(output)
    assert report["audio_tracks"] == 1
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 1


def _minimal_spec(tmp_path: Path) -> KdenliveProjectSpec:
    source = _write_bytes(tmp_path / "source.mp4")
    return KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
        ],
    )


def test_track_overlap_and_invalid_subtitles(tmp_path: Path) -> None:
    source = _write_bytes(tmp_path / "source.mp4")
    overlap = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio"),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    ),
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=30,
                        source_in_frame=60,
                        duration_frames=60,
                    ),
                ],
            ),
        ],
    )
    with pytest.raises(ValueError, match="kdenlive_track_overlap"):
        compile_kdenlive_project(
            overlap,
            tmp_path / "overlap.kdenlive",
        )

    missing_ass = _minimal_spec(tmp_path)
    missing_ass.subtitle_ass_path = str(tmp_path / "missing.ass")
    with pytest.raises(ValueError, match="invalid_subtitle_ass"):
        compile_kdenlive_project(
            missing_ass,
            tmp_path / "missing_ass.kdenlive",
        )

    invalid_ass = tmp_path / "invalid.ass"
    invalid_ass.write_text("[Script Info]\n", encoding="utf-8")
    invalid_spec = _minimal_spec(tmp_path)
    invalid_spec.subtitle_ass_path = str(invalid_ass)
    with pytest.raises(ValueError, match="invalid_subtitle_ass"):
        compile_kdenlive_project(
            invalid_spec,
            tmp_path / "invalid_ass.kdenlive",
        )


def test_validation_fails_closed(tmp_path: Path) -> None:
    output = tmp_path / "valid.kdenlive"
    compile_kdenlive_project(_minimal_spec(tmp_path), output)
    root = ET.parse(output).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    version = main_bin.find(
        "property[@name='kdenlive:docproperties.version']"
    )
    assert version is not None
    version.text = "1.0"
    broken = tmp_path / "broken.kdenlive"
    ET.ElementTree(root).write(broken, encoding="utf-8")
    with pytest.raises(ValueError, match="docversion"):
        validate_kdenlive_file(broken)


def _make_real_mp4(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1280x720:d=4:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=4",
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
        stage="test_melt_base",
    )
    return path


def _make_png(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=1280x720",
            "-frames:v",
            "1",
            str(path),
        ],
        timeout=60.0,
        stage="test_melt_png",
    )
    return path


def _extract_rgb(path: Path, seconds: float, tmp_path: Path) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{seconds:.2f}.rgb"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-ss",
            str(seconds),
            "-i",
            str(path),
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
    return data.reshape(720, 1280, 3)


def test_render_real_melt_with_image_and_subtitles(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the real render test"
        )
    base = _make_real_mp4(tmp_path / "base.mp4")
    image = _make_png(tmp_path / "red.png")
    ass = _ass_file(tmp_path / "e2e.ass")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(base),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="image",
                path=str(image),
                kind="image",
                duration_frames=30,
                width=1280,
                height=720,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V2",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="image",
                        timeline_in_frame=60,
                        source_in_frame=0,
                        duration_frames=30,
                    )
                ],
            ),
        ],
        subtitle_ass_path=str(ass),
    )
    project = tmp_path / "e2e.kdenlive"
    compile_kdenlive_project(spec, project)
    output = tmp_path / "e2e.mp4"
    result = render_kdenlive_mp4(
        project,
        output,
        mode="preview",
    )
    assert Path(result.output_path).is_file()
    assert abs(result.duration_sec - 4.0) <= 0.20

    blue_frame = _extract_rgb(output, 1.5, tmp_path)
    red_frame = _extract_rgb(output, 2.5, tmp_path)
    subtitle_frame = _extract_rgb(output, 3.5, tmp_path)
    red_mask = (
        (red_frame[:, :, 0] > 150)
        & (red_frame[:, :, 1] < 100)
        & (red_frame[:, :, 2] < 100)
    )
    assert float(red_mask.mean()) > 0.5
    assert float(
        (
            (blue_frame[:, :, 0] > 150)
            & (blue_frame[:, :, 1] < 100)
            & (blue_frame[:, :, 2] < 100)
        ).mean()
    ) < 0.1
    changed = (
        np.abs(
            subtitle_frame.astype(np.int16)
            - blue_frame.astype(np.int16)
        )
        .max(axis=2)
        > 20
    )
    assert float(changed.mean()) > 0.002


def _spec_with_audio_clip(
    spec: KdenliveProjectSpec,
    *,
    clip_gain_db: float,
    clear_keyframes: bool = False,
) -> KdenliveProjectSpec:
    audio_track = spec.tracks[1]
    clip = audio_track.clips[0]
    update: dict[str, object] = {"gain_db": clip_gain_db}
    if clear_keyframes:
        update["volume_keyframes"] = []
    new_clip = clip.model_copy(update=update)
    new_track = audio_track.model_copy(update={"clips": [new_clip]})
    tracks = list(spec.tracks)
    tracks[1] = new_track
    return spec.model_copy(update={"tracks": tracks})


def test_clip_gain_db_sums_into_volume_keyframes(
    tmp_path: Path,
) -> None:
    spec, _ass = _rich_spec(tmp_path)
    output = tmp_path / "clip_gain_keyframes.kdenlive"
    compile_kdenlive_project(
        _spec_with_audio_clip(spec, clip_gain_db=-6.0),
        output,
    )
    root = ET.parse(output).getroot()
    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    entry = playlist0.find("entry")
    assert entry is not None
    volume_filters = [
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "volume"
        and _property(item, "kdenlive_id") == "volume"
    ]
    assert len(volume_filters) == 1
    assert _property(volume_filters[0], "level") == (
        "00:00:30.000=-6;00:00:31.000=-12"
    )

    tractor1 = root.find("tractor[@id='tractor1']")
    assert tractor1 is not None
    tractor_volume = [
        item
        for item in tractor1.findall("filter")
        if _property(item, "mlt_service") == "volume"
        and _property(item, "level") == "-6.00"
    ]
    assert tractor_volume == []


def test_clip_gain_db_without_keyframes_emits_constant_volume(
    tmp_path: Path,
) -> None:
    spec, _ass = _rich_spec(tmp_path)
    output = tmp_path / "clip_gain_constant.kdenlive"
    compile_kdenlive_project(
        _spec_with_audio_clip(
            spec,
            clip_gain_db=-3.5,
            clear_keyframes=True,
        ),
        output,
    )
    root = ET.parse(output).getroot()
    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    entry = playlist0.find("entry")
    assert entry is not None
    volume_filters = [
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "volume"
        and _property(item, "kdenlive_id") == "volume"
    ]
    assert len(volume_filters) == 1
    volume_filter = volume_filters[0]
    assert _property(volume_filter, "level") == "-3.50"
    assert _property(volume_filter, "window") == "75"
    assert _property(volume_filter, "max_gain") == "20dB"
    assert _property(volume_filter, "channel_mask") == "-1"


def test_gain_db_bounds_are_validated() -> None:
    with pytest.raises(ValidationError):
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=30,
            gain_db=25.0,
        )
    with pytest.raises(ValidationError):
        KdenliveTrackSpec(
            name="A1",
            kind="audio",
            gain_db=-61.0,
        )


def _gain_render_spec(
    base: Path,
    *,
    track_gain_db: float,
) -> KdenliveProjectSpec:
    return KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(base),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                gain_db=track_gain_db,
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
        ],
    )


def test_track_gain_db_attenuates_rendered_audio(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the track gain render test"
        )
    base = _make_real_mp4(tmp_path / "gain_base.mp4")

    loud_project = tmp_path / "gain_0db.kdenlive"
    compile_kdenlive_project(
        _gain_render_spec(base, track_gain_db=0.0),
        loud_project,
    )
    loud_root = ET.parse(loud_project).getroot()
    loud_tractor = loud_root.find("tractor[@id='tractor1']")
    assert loud_tractor is not None
    assert [
        item
        for item in loud_tractor.findall("filter")
        if _property(item, "level") == "-12.00"
    ] == []

    quiet_project = tmp_path / "gain_m12db.kdenlive"
    compile_kdenlive_project(
        _gain_render_spec(base, track_gain_db=-12.0),
        quiet_project,
    )
    quiet_root = ET.parse(quiet_project).getroot()
    quiet_tractor = quiet_root.find("tractor[@id='tractor1']")
    assert quiet_tractor is not None
    gain_filters = [
        item
        for item in quiet_tractor.findall("filter")
        if _property(item, "mlt_service") == "volume"
        and _property(item, "level") == "-12.00"
    ]
    assert len(gain_filters) == 1
    assert _property(gain_filters[0], "disable") == "0"
    assert _property(gain_filters[0], "window") == "75"
    assert _property(gain_filters[0], "max_gain") == "20dB"
    assert _property(gain_filters[0], "channel_mask") == "-1"

    loud_render = render_kdenlive_mp4(
        loud_project,
        tmp_path / "gain_0db.mp4",
        mode="preview",
        use_nvenc=False,
    )
    quiet_render = render_kdenlive_mp4(
        quiet_project,
        tmp_path / "gain_m12db.mp4",
        mode="preview",
        use_nvenc=False,
    )
    loud_lufs, _loud_tp = measure_loudness(
        Path(loud_render.output_path)
    )
    quiet_lufs, _quiet_tp = measure_loudness(
        Path(quiet_render.output_path)
    )
    delta_db = quiet_lufs - loud_lufs
    assert -14.0 <= delta_db <= -10.0


def _filter_map(element: ET.Element) -> dict[str, str]:
    return {
        prop.get("name") or "": prop.text or ""
        for prop in element.findall("property")
    }


def test_no_internal_added_on_user_filters(tmp_path: Path) -> None:
    spec, _ass = _rich_spec(tmp_path)
    audio_track = spec.tracks[1]
    gained_track = audio_track.model_copy(update={"gain_db": -12.0})
    tracks = list(spec.tracks)
    tracks[1] = gained_track
    spec = spec.model_copy(update={"tracks": tracks})
    output = tmp_path / "native.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()

    for playlist in root.findall("playlist"):
        if playlist.get("id") == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            for item in entry.findall("filter"):
                assert "internal_added" not in _filter_map(item)

    tractor1 = root.find("tractor[@id='tractor1']")
    assert tractor1 is not None
    internal = [
        item
        for item in tractor1.findall("filter")
        if "internal_added" in _filter_map(item)
    ]
    assert len(internal) == 3
    assert all(_property(item, "disable") == "1" for item in internal)
    gain_filters = [
        item
        for item in tractor1.findall("filter")
        if _property(item, "level") == "-12.00"
    ]
    assert len(gain_filters) == 1
    assert _property(gain_filters[0], "disable") == "0"
    assert _property(gain_filters[0], "max_gain") == "20dB"
    assert _property(gain_filters[0], "kdenlive:collapsed") == "0"

    playlist0 = root.find("playlist[@id='playlist0']")
    assert playlist0 is not None
    audio_entry = playlist0.find("entry")
    assert audio_entry is not None
    by_id = {
        _property(item, "kdenlive_id"): item
        for item in audio_entry.findall("filter")
    }
    fadein = _filter_map(by_id["fadein"])
    assert fadein["window"] == "75"
    assert fadein["max_gain"] == "20dB"
    assert fadein["channel_mask"] == "-1"
    assert fadein["gain"] == "0"
    assert fadein["end"] == "1"
    fadeout = _filter_map(by_id["fadeout"])
    assert fadeout["gain"] == "1"
    assert fadeout["end"] == "0"
    volume = _filter_map(by_id["volume"])
    assert volume["window"] == "75"
    assert volume["max_gain"] == "20dB"
    assert volume["channel_mask"] == "-1"
    assert volume["kdenlive:collapsed"] == "0"

    playlist2 = root.find("playlist[@id='playlist2']")
    assert playlist2 is not None
    video_entry = playlist2.find("entry")
    assert video_entry is not None
    transform = next(
        item
        for item in video_entry.findall("filter")
        if _property(item, "mlt_service") == "qtblend"
    )
    assert transform.get("in") is None
    assert transform.get("out") is None
    transform_props = _filter_map(transform)
    assert transform_props["rotate_center"] == "0"
    assert transform_props["compositing"] == "0"
    assert transform_props["distort"] == "0"
    assert transform_props["kdenlive:collapsed"] == "0"
    assert "0.800000" in transform_props["rect"]
    assert "rotation" in transform_props


def test_crop_and_corners_specs_xml_and_bounds(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValidationError):
        KdenliveCropSpec(left=-1)
    with pytest.raises(ValidationError):
        KdenliveCornersSpec(
            tl_x=1.5,
            tl_y=0.0,
            tr_x=1.0,
            tr_y=0.0,
            br_x=1.0,
            br_y=1.0,
            bl_x=0.0,
            bl_y=1.0,
        )
    spec, _ass = _rich_spec(tmp_path)
    video_clip = spec.tracks[0].clips[0]
    new_clip = video_clip.model_copy(
        update={
            "crop": KdenliveCropSpec(
                left=10,
                right=20,
                top=5,
                bottom=5,
            ),
            "corners": KdenliveCornersSpec(
                tl_x=0.1,
                tl_y=0.1,
                tr_x=0.9,
                tr_y=0.1,
                br_x=0.9,
                br_y=0.9,
                bl_x=0.1,
                bl_y=0.9,
                feather=0.25,
            ),
        }
    )
    new_track = spec.tracks[0].model_copy(update={"clips": [new_clip]})
    tracks = list(spec.tracks)
    tracks[0] = new_track
    spec = spec.model_copy(update={"tracks": tracks})
    output = tmp_path / "crop_corners.kdenlive"
    compile_kdenlive_project(spec, output)
    root = ET.parse(output).getroot()
    playlist2 = root.find("playlist[@id='playlist2']")
    assert playlist2 is not None
    entry = playlist2.find("entry")
    assert entry is not None
    services = [
        _property(item, "mlt_service")
        for item in entry.findall("filter")
    ]
    assert services.index("avfilter.crop") < services.index("qtblend")
    assert services.index("frei0r.c0rners") < services.index("qtblend")
    crop_filter = next(
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "avfilter.crop"
    )
    crop_props = _filter_map(crop_filter)
    assert crop_props["av.w"] == "1890"
    assert crop_props["av.h"] == "1070"
    assert crop_props["av.x"] == "10"
    assert crop_props["av.y"] == "5"
    assert "internal_added" not in crop_props
    assert crop_filter.get("in") is None
    assert crop_filter.get("out") is None
    corners_filter = next(
        item
        for item in entry.findall("filter")
        if _property(item, "mlt_service") == "frei0r.c0rners"
    )
    corners_props = _filter_map(corners_filter)
    assert corners_props["0"] == "0.100000"
    assert corners_props["7"] == "0.900000"
    assert corners_props["8"] == "0.333333"
    assert corners_props["9"] == "0.333333"
    assert corners_props["10"] == "0"
    assert corners_props["11"] == "0.250000"


def test_load_workspace_env_searches_upward(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("VFEXISTING", "keep")
    monkeypatch.delenv("VFNEWKEY", raising=False)
    monkeypatch.delenv("VFSINGLE", raising=False)
    root = tmp_path / "workspace"
    deep = root / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (root / ".env").write_text(
        "# comment\n"
        "VFEXISTING=override\n"
        'VFNEWKEY="val ue"\n'
        "VFSINGLE='a=b'\n"
        "INVALID LINE WITHOUT EQUALS\n"
        "1BAD=nope\n",
        encoding="utf-8",
    )
    loaded = load_workspace_env(deep)
    assert "VFNEWKEY" in loaded
    assert "VFSINGLE" in loaded
    assert "VFEXISTING" not in loaded
    assert all("val ue" not in name for name in loaded)
    assert os.environ["VFNEWKEY"] == "val ue"
    assert os.environ["VFSINGLE"] == "a=b"
    assert os.environ["VFEXISTING"] == "keep"

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert load_workspace_env(empty_dir) == []


def _extract_frame(
    path: Path,
    seconds: float,
    *,
    width: int,
    height: int,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"frame-{width}x{height}-{seconds:.2f}.rgb"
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
    return data.reshape(height, width, 3)


def _make_split_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=360x1280:d=2:r=30",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=360x1280:d=2:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-filter_complex",
            "[0:v][1:v]hstack=inputs=2[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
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
        stage="test_crop_split_video",
    )
    return path


def test_crop_melt_split_screen_no_leak(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the crop render test"
        )
    video = _make_split_video(tmp_path / "split.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(720, 1280, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(video),
                kind="video",
                duration_frames=60,
                width=720,
                height=1280,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                        crop=KdenliveCropSpec(left=360),
                        transform_keyframes=[
                            KdenliveTransformKeyframe(
                                frame_offset=0,
                                x=0,
                                y=0,
                                width=720,
                                height=1280,
                            )
                        ],
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "crop.kdenlive"
    compile_kdenlive_project(spec, project)
    rendered = render_kdenlive_mp4(
        project,
        tmp_path / "crop.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_frame(
        Path(rendered.output_path),
        1.0,
        width=720,
        height=1280,
        tmp_path=tmp_path,
    )
    # MLT crop keeps the remaining half at natural size inside the
    # qtblend rect: the red left half must be fully gone (no leak)
    # and the green right half is visible in the center.
    assert int(frame[:, :, 0].max()) < 20
    center_pixel = frame[640, 360].astype(int)
    assert center_pixel[1] > center_pixel[0] + 20


def test_corners_melt_25d(tmp_path: Path) -> None:
    melt = find_melt()
    if melt is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the corners render test"
        )
    query = subprocess.run(
        [str(melt), "-query", "filters"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if "frei0r.c0rners" not in (query.stdout + query.stderr):
        pytest.skip("frei0r.c0rners filter not available in this melt")
    blue = _make_real_mp4(tmp_path / "corners_blue.mp4")
    ffmpeg = find_ffmpeg()
    green = tmp_path / "corners_green.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=1280x720:d=4:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:sample_rate=48000:duration=4",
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
            str(green),
        ],
        timeout=120.0,
        stage="test_corners_green",
    )
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="blue",
                path=str(blue),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="green",
                path=str(green),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="blue",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="blue",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V2",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="green",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                        corners=KdenliveCornersSpec(
                            tl_x=0.25,
                            tl_y=0.25,
                            tr_x=0.75,
                            tr_y=0.25,
                            br_x=0.75,
                            br_y=0.75,
                            bl_x=0.25,
                            bl_y=0.75,
                        ),
                        transform_keyframes=[
                            KdenliveTransformKeyframe(
                                frame_offset=0,
                                x=0,
                                y=0,
                                width=1280,
                                height=720,
                            )
                        ],
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "corners.kdenlive"
    compile_kdenlive_project(spec, project)
    rendered = render_kdenlive_mp4(
        project,
        tmp_path / "corners.mp4",
        mode="preview",
        use_nvenc=False,
    )
    frame = _extract_rgb(Path(rendered.output_path), 1.0, tmp_path)
    center = frame[360, 640].astype(int)
    corner = frame[10, 10].astype(int)
    assert center[1] > center[0] + 20
    assert corner[2] > corner[0] + 20
    assert corner[2] > corner[1] + 20


def test_clip_exceeds_asset_duration_fails_closed(tmp_path: Path) -> None:
    source = _write_bytes(tmp_path / "source.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
        ],
    )

    with pytest.raises(ValueError, match="clip_exceeds_asset_duration"):
        compile_kdenlive_project(spec, tmp_path / "exceeds.kdenlive")


def test_qa_sheet_real_melt_frames(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip(
            "melt executable not found; set VF_MELT_PATH or install "
            "Kdenlive to run the QA sheet test"
        )
    video = _make_split_video(tmp_path / "split.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(720, 1280, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(video),
                kind="video",
                duration_frames=60,
                width=720,
                height=1280,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=60,
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "qa.kdenlive"
    compile_kdenlive_project(spec, project)

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "qa_out",
        max_frames=2,
        timeout_sec=60.0,
    )

    assert result["ok"] is True, result
    assert result["frame_count"] >= 1
    assert Path(result["qa_sheet_path"]).is_file()
    assert Path(result["qa_sheet_path"]).name == "qa_contact_sheet.png"
    assert Path(result["qa_report_path"]).is_file()


def test_clip_exceeds_asset_duration_rich_message(
    tmp_path: Path,
) -> None:
    source = _write_bytes(tmp_path / "rich.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="rich_source",
                path=str(source),
                kind="video",
                duration_frames=100,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="rich_source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="rich_source",
                        timeline_in_frame=0,
                        source_in_frame=90,
                        duration_frames=60,
                    )
                ],
            ),
        ],
    )
    with pytest.raises(ValueError) as exc_info:
        compile_kdenlive_project(spec, tmp_path / "rich.kdenlive")
    message = str(exc_info.value)
    assert message.startswith("clip_exceeds_asset_duration: ")
    assert "asset_id=rich_source" in message
    assert f"path={source}" in message
    assert "source_in=90" in message
    assert "duration=60" in message
    assert "asset_duration=100" in message


def test_kdenlive_guides_serialized_and_validated(
    tmp_path: Path,
) -> None:
    import json as _json
    import xml.etree.ElementTree as ET

    from vf_core.contracts import KdenliveGuide

    source = _write_bytes(tmp_path / "guides.mp4")
    spec = KdenliveProjectSpec(
        profile=_profile(1280, 720, 30),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
        ],
        guides=[
            KdenliveGuide(pos=60, comment="Motion m1", type=2),
            KdenliveGuide(pos=0, comment="00:00 Início", type=0),
            KdenliveGuide(pos=60, comment="Motion m1", type=2),
            KdenliveGuide(pos=30, comment="B-roll b1", type=1),
        ],
    )
    project = tmp_path / "guides.kdenlive"
    compile_kdenlive_project(spec, project)
    root = ET.parse(project).getroot()
    guide_prop = root.find(
        ".//property[@name='kdenlive:sequenceproperties.guides']"
    )
    assert guide_prop is not None
    guides = _json.loads(guide_prop.text or "[]")
    assert guides == [
        {"pos": 0, "comment": "00:00 Início", "type": 0},
        {"pos": 30, "comment": "B-roll b1", "type": 1},
        {"pos": 60, "comment": "Motion m1", "type": 2},
    ]
    report = validate_kdenlive_file(project)
    assert report["ok"] is True


def test_fade_to_black_real_melt_last_frame(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip("melt not available")
    ffmpeg = find_ffmpeg()
    blue = _make_real_mp4(tmp_path / "blue.mp4")
    green = tmp_path / "green.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=1280x720:d=4:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(green),
        ],
        timeout=120.0,
        stage="fade_test_green",
    )
    profile = _profile(1280, 720, 30)
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(blue),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="top",
                path=str(green),
                kind="video",
                duration_frames=120,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="base",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=120,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V2",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="top",
                        timeline_in_frame=30,
                        source_in_frame=0,
                        duration_frames=60,
                        video_fade_out_frames=15,
                    )
                ],
            ),
        ],
    )
    project = tmp_path / "fade.kdenlive"
    compile_kdenlive_project(spec, project)
    output = tmp_path / "fade.mp4"
    result = render_kdenlive_mp4(
        project, output, mode="preview", use_nvenc=False
    )
    assert Path(result.output_path).is_file()
    solid = _extract_rgb(output, 1.2, tmp_path)
    last = _extract_rgb(output, 2.97, tmp_path)
    solid_center = solid[360, 640].astype(int)
    last_center = last[360, 640].astype(int)
    # Solid top clip dominates mid-window (green >> blue)...
    assert solid_center[1] > solid_center[2] + 30
    # ...and by the last faded frame V1 (blue) is back.
    assert last_center[2] > last_center[1] + 20


def test_directed_samples_motion_stable_point(tmp_path: Path) -> None:
    from vf_core.contracts import AssetEntry as _Entry
    from vf_core.contracts import StageManifest as _Manifest
    from vf_core.contracts import write_json_atomic as _write_json
    from vf_core.qa_sheet import _directed_samples

    manifest = _Manifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[
            _Entry(
                asset_id="persp01",
                stage="motion",
                kind="video",
                path="/tmp/persp.webm",
                start_sec=10.0,
                end_sec=18.0,
                duration_sec=8.0,
            )
        ],
        created_at_utc="2026-12-13T00:00:00Z",
    )
    manifest_path = tmp_path / "motion.json"
    _write_json(manifest_path, manifest)
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps({"manifests": {"motion": str(manifest_path)}}),
        encoding="utf-8",
    )

    samples = _directed_samples(
        job_path, total_frames=900, fps=30.0, max_frames=8
    )

    labels = [label for _frame, label in samples]
    assert any(label.endswith("@14.0s") for label in labels)


def test_qa_sheet_portrait_full_span_complement(tmp_path: Path) -> None:
    from vf_core.contracts import AssetEntry as _Entry
    from vf_core.contracts import StageManifest as _Manifest
    from vf_core.contracts import write_json_atomic as _write_json
    from vf_core.ffmpeg import run_ffmpeg_safe as _run
    from vf_core.qa_sheet import generate_qa_contact_sheet

    if find_melt() is None:
        pytest.skip("melt is required for the QA sheet test")
    video = tmp_path / "long_portrait.mp4"
    _run(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=720x1280:d=45:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=45",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(video),
        ],
        timeout=300.0,
        stage="qa_full_span_fixture",
    )
    clip = KdenliveClipItem(
        asset_id="base",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=1350,
    )
    spec = KdenliveProjectSpec(
        profile=_profile(720, 1280, 30),
        assets=[
            KdenliveAsset(
                asset_id="base",
                path=str(video),
                kind="video",
                duration_frames=1350,
                width=720,
                height=1280,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1", kind="audio", clips=[clip]
            ),
            KdenliveTrackSpec(
                name="V1", kind="video", clips=[clip]
            ),
        ],
    )
    project = tmp_path / "long_qa.kdenlive"
    compile_kdenlive_project(spec, project)
    ass_path = tmp_path / "cap.ass"
    ass_path.write_text(
        "[Script Info]\nScriptType: v4.00+\n[V4+ Styles]\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, "
        "MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.00,0:00:02.00,Default,,0,0,0,,oi\n",
        encoding="utf-8",
    )
    manifest = _Manifest(
        stage="captions",
        base_video=str(video),
        assets=[
            _Entry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass_path),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
            )
        ],
        created_at_utc="2026-12-13T00:00:00Z",
    )
    manifest_path = tmp_path / "captions.json"
    _write_json(manifest_path, manifest)
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {"manifests": {"captions": str(manifest_path)}}
        ),
        encoding="utf-8",
    )

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "qa_full_out",
        max_frames=8,
        job_state_path=job_path,
    )

    assert result["ok"] is True, result
    assert result["frame_count"] >= 6
    assert max(result["timestamps_sec"]) > 30.0
````

## File: vf-core/tests/test_core_phase3_transcript_review_cli.py
````python
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import vf_core
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    ReviewItem,
    read_json_model,
    write_json_atomic,
)
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import compile_kdenlive_project
from vf_core.review import build_review_html, build_transcript_check_html
from vf_core.transcript import (
    discover_transcript_path,
    resolve_transcript,
)

ROOT = Path(__file__).resolve().parents[1]


def _make_mp4(
    tmp_path: Path,
    *,
    name: str = "source.mp4",
    audio: bool = True,
) -> Path:
    ffmpeg = find_ffmpeg()
    output = tmp_path / name
    command = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x180:rate=30:duration=1",
    ]
    if audio:
        command += [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
        ]
    command += [
        "-t",
        "1",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
    ]
    if audio:
        command += [
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
        ]
    command.append(str(output))
    run_ffmpeg_safe(command, timeout=60.0, stage="test_mp4")
    return output


def _transcript(video: Path, *, text: str = "ola mundo") -> EditedTranscript:
    words = [
        EditedWord(
            word="ola",
            edited_start_sec=0.0,
            edited_end_sec=0.5,
            source_start_sec=0.0,
            source_end_sec=0.5,
            clip_id="1",
            prob=0.9,
        ),
        EditedWord(
            word="mundo",
            edited_start_sec=0.5,
            edited_end_sec=1.0,
            source_start_sec=0.5,
            source_end_sec=1.0,
            clip_id="1",
            prob=0.8,
        ),
    ]
    sentence = EditedSentence(
        id=0,
        clip_id="1",
        edited_start_sec=0.0,
        edited_end_sec=1.0,
        source_start_sec=0.0,
        source_end_sec=1.0,
        text=text,
        words=words,
    )
    return EditedTranscript(
        source_video=str(video.resolve()),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=1.0,
        sentences=[sentence],
    )


def test_discover_transcript_path_precedence(tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    specific = tmp_path / "clip_edited_transcript.json"
    generic = tmp_path / "edited_transcript.json"
    work = tmp_path / "work" / "edited_transcript.json"
    work.parent.mkdir()
    for path in (work, generic, specific):
        path.write_text("{}", encoding="utf-8")

    assert discover_transcript_path(video) == specific.resolve()
    specific.unlink()
    assert discover_transcript_path(video) == generic.resolve()
    generic.unlink()
    assert discover_transcript_path(video) == work.resolve()
    work.unlink()
    assert discover_transcript_path(video) is None

    explicit = tmp_path / "explicit.json"
    explicit.write_text("{}", encoding="utf-8")
    assert discover_transcript_path(video, explicit) == explicit.resolve()
    with pytest.raises(FileNotFoundError, match="transcript_not_found"):
        discover_transcript_path(video, tmp_path / "missing.json")


def test_resolve_transcript_uses_existing_json(
    tmp_path: Path,
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    transcript = _transcript(video)
    path = tmp_path / "clip_edited_transcript.json"
    write_json_atomic(path, transcript)

    def unexpected_factory() -> object:
        raise AssertionError("ASR must not be called")

    resolved, found = resolve_transcript(
        video,
        model_factory=unexpected_factory,
    )
    assert resolved == transcript
    assert found == path.resolve()


def test_resolve_transcript_error_contracts(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="video_not_found"):
        resolve_transcript(tmp_path / "missing.mp4")

    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    invalid = tmp_path / "clip_edited_transcript.json"
    invalid.write_text('{"source_video": "x"}', encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_transcript_schema"):
        resolve_transcript(video)

    invalid.unlink()
    with pytest.raises(FileNotFoundError, match="transcript_not_found"):
        resolve_transcript(video, allow_fallback_asr=False)


class _FakeModel:
    def __init__(self) -> None:
        self.kwargs: dict[str, object] = {}

    def transcribe(
        self,
        audio_path: str,
        **kwargs: object,
    ) -> tuple[list[object], object]:
        assert Path(audio_path).is_file()
        self.kwargs = kwargs
        words = [
            SimpleNamespace(
                word="ola",
                start=0.0,
                end=0.6,
                probability=0.9,
            ),
            SimpleNamespace(
                word="mundo",
                start=0.4,
                end=0.9,
                probability=None,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=1.0,
            text="ola mundo",
            words=words,
        )
        return [segment], SimpleNamespace(language="pt")


def test_resolve_transcript_fallback_is_monotonic(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    model = _FakeModel()
    work = tmp_path / "work"
    transcript, path = resolve_transcript(
        video,
        work_dir=work,
        glossary=["OpenCode", "Kdenlive"],
        model_factory=lambda: model,
    )
    assert transcript.origin == "fallback_asr"
    assert path == (work / "source_edited_transcript.json").resolve()
    assert read_json_model(path, EditedTranscript) == transcript
    assert model.kwargs["language"] == "pt"
    assert model.kwargs["initial_prompt"] == "OpenCode, Kdenlive"

    words = transcript.sentences[0].words
    assert [word.word for word in words] == ["ola", "mundo"]
    assert words[0].edited_end_sec <= words[1].edited_start_sec
    assert words[-1].edited_end_sec <= transcript.edited_duration_sec
    assert words[1].prob == 1.0


def test_resolve_transcript_asr_and_audio_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with_audio = _make_mp4(tmp_path, name="with_audio.mp4")
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with pytest.raises(RuntimeError, match="asr_dependency_missing"):
        resolve_transcript(
            with_audio,
            work_dir=tmp_path / "work_a",
            allow_fallback_asr=True,
        )

    silent = _make_mp4(tmp_path, name="silent.mp4", audio=False)
    with pytest.raises(CoreMediaError) as error:
        resolve_transcript(
            silent,
            work_dir=tmp_path / "work_b",
            model_factory=lambda: _FakeModel(),
        )
    assert error.value.code == "no_audio_stream"


def test_review_html_escapes_and_validates(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "clip.mp4").write_bytes(b"video")
    (project / "audio.wav").write_bytes(b"audio")
    (project / "image.png").write_bytes(b"image")
    items = [
        ReviewItem(
            asset_id="clip_1",
            kind="video",
            local_path="clip.mp4",
            start_sec=0.0,
            end_sec=5.0,
            title="<script>alert(1)</script>",
            spoken_context="<img onerror=alert(1)>",
            license="CC-BY",
            provider="local",
        ),
        ReviewItem(
            asset_id="audio_1",
            kind="audio",
            local_path="audio.wav",
            start_sec=5.0,
            end_sec=8.0,
            title="Trilha",
        ),
        ReviewItem(
            asset_id="image_1",
            kind="image",
            local_path="image.png",
            start_sec=8.0,
            end_sec=10.0,
            title="Imagem",
        ),
    ]
    output = build_review_html(project, items)
    text = output.read_text(encoding="utf-8")
    assert output == project / "review.html"
    assert "<video" in text
    assert "<audio" in text
    assert "<img" in text
    assert "00:00–00:05" in text
    assert "Copiar Decisões (JSON)" in text
    assert "decision-fallback" in text
    assert "Aprovar" in text
    assert "Rejeitar" in text
    assert "http://" not in text
    assert "https://" not in text
    assert "<script>alert(1)</script>" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text
    assert "&lt;img onerror" in text

    with pytest.raises(FileNotFoundError, match="asset_missing"):
        build_review_html(
            project,
            [
                ReviewItem(
                    asset_id="missing",
                    kind="video",
                    local_path="missing.mp4",
                    start_sec=0.0,
                    end_sec=1.0,
                )
            ],
        )


def test_review_html_uses_file_uri_on_cross_drive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    clip = project / "clip.mp4"
    clip.write_bytes(b"video")

    import vf_core.review as review_module

    def _raise_relpath(*args: object, **kwargs: object) -> str:
        raise ValueError("different drives")

    monkeypatch.setattr(review_module.os.path, "relpath", _raise_relpath)
    output = build_review_html(
        project,
        [
            ReviewItem(
                asset_id="clip",
                kind="video",
                local_path="clip.mp4",
                start_sec=0.0,
                end_sec=1.0,
            )
        ],
    )
    text = output.read_text(encoding="utf-8")
    assert clip.resolve().as_uri() in text


def test_transcript_check_html_is_clickable_and_escaped(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    transcript = _transcript(
        video,
        text="ola </script><img onerror=alert(1)>",
    )
    transcript_path = tmp_path / "source_edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    output = tmp_path / "checks" / "transcript_check.html"
    result = build_transcript_check_html(
        video,
        transcript_path,
        output,
    )
    text = result.read_text(encoding="utf-8")
    assert result == output
    assert 'id="player"' in text
    assert 'data-start="0.0"' in text
    assert 'data-end="1.0"' in text
    assert "player.currentTime" in text
    assert "timeupdate" in text
    assert "</script><img" not in text
    assert "&lt;/script&gt;" in text


def test_public_api_reexports() -> None:
    assert callable(vf_core.resolve_transcript)
    assert callable(vf_core.build_review_html)
    assert callable(vf_core.build_transcript_check_html)
    assert callable(vf_core.compile_kdenlive_project)
    assert callable(vf_core.validate_kdenlive_file)
    assert callable(vf_core.render_kdenlive_mp4)


def test_cli_health_and_check_transcript(
    tmp_path: Path,
) -> None:
    health = subprocess.run(
        ["uv", "run", "vf-core", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert health.returncode == 0, health.stderr
    health_payload = json.loads(health.stdout)
    assert health_payload["ok"] is True
    assert health_payload["version"] == "1.20.0"
    assert health_payload["ffmpeg"]
    assert "melt_path" in health_payload
    assert "melt_ok" in health_payload
    assert isinstance(health_payload["asr_available"], bool)

    video = _make_mp4(tmp_path)
    transcript = _transcript(video)
    transcript_path = tmp_path / "source_edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    output = tmp_path / "transcript_check.html"
    check = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "check-transcript",
            str(video),
            "--transcript",
            str(transcript_path),
            "--out",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert check.returncode == 0, check.stderr
    payload = json.loads(check.stdout)
    assert payload["ok"] is True
    assert payload["sentence_count"] == 1
    assert payload["word_count"] == 2
    assert Path(payload["html_path"]).is_file()


def test_cli_check_transcript_error_code(tmp_path: Path) -> None:
    video = _make_mp4(tmp_path)
    result = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "check-transcript",
            str(video),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode != 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error_code"] == "transcript_not_found"


def test_cli_render_kdenlive_invalid_project(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "render-kdenlive",
            str(tmp_path / "missing.kdenlive"),
            str(tmp_path / "output.mp4"),
            "--cpu",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode != 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_kdenlive_file"


def test_compile_helper_is_importable_and_callable(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveProjectSpec,
        KdenliveTrackSpec,
    )

    spec = KdenliveProjectSpec(
        profile=KdenliveProfile(
            width=320,
            height=180,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=30,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=30,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=30,
                    )
                ],
            ),
        ],
    )
    output = compile_kdenlive_project(
        spec,
        tmp_path / "project.kdenlive",
    )
    assert output.is_file()


def _word_at(text: str, start: float, end: float) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start + 10.0,
        source_end_sec=end + 10.0,
    )


def _bus_transcript(video: Path) -> EditedTranscript:
    s0 = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=3.0,
        source_start_sec=10.0,
        source_end_sec=13.0,
        text="a inteligência artificial transforma o trabalho",
        words=[
            _word_at("a", 0.0, 0.3),
            _word_at("inteligência", 0.3, 1.2),
            _word_at("artificial", 1.2, 2.0),
            _word_at("transforma", 2.0, 2.6),
            _word_at("o", 2.6, 2.8),
            _word_at("trabalho", 2.8, 3.0),
        ],
    )
    s1 = EditedSentence(
        id=1,
        edited_start_sec=3.0,
        edited_end_sec=5.0,
        source_start_sec=13.0,
        source_end_sec=15.0,
        text="de novo a inteligência artificial aparece aqui",
        words=[
            _word_at("de", 3.0, 3.3),
            _word_at("novo", 3.3, 3.7),
            _word_at("a", 3.7, 3.9),
            _word_at("inteligência", 3.9, 4.6),
            _word_at("artificial", 4.6, 5.0),
        ],
    )
    return EditedTranscript(
        source_video=str(video.resolve()),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=5.0,
        sentences=[s0, s1],
    )


def test_locate_phrase_single_and_phrase(tmp_path: Path) -> None:
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    single = locate_phrase(transcript, "transforma")
    assert len(single) == 1
    assert single[0].start_sec == 2.0
    assert single[0].end_sec == 2.6
    phrase = locate_phrase(
        transcript, "inteligência artificial transforma o"
    )
    assert len(phrase) == 1
    assert phrase[0].word_start_index == 1
    assert phrase[0].word_end_index == 4
    assert phrase[0].matched_text == (
        "inteligência artificial transforma o"
    )
    assert phrase[0].source_start_sec == 10.3


def test_locate_phrase_cross_sentence_and_near(tmp_path: Path) -> None:
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    cross = locate_phrase(transcript, "trabalho de novo")
    assert len(cross) == 1
    assert cross[0].start_sec == 2.8
    assert cross[0].end_sec == 3.7
    both = locate_phrase(transcript, "inteligência artificial")
    assert len(both) == 2
    near = locate_phrase(
        transcript, "inteligência artificial", near_sec=4.5
    )
    assert near[0].start_sec == 3.9
    folded = locate_phrase(transcript, "INTELIGENCIA artificial")
    assert folded
    assert folded[0].score == 1.0


def test_locate_phrase_empty_and_missing(tmp_path: Path) -> None:
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    assert locate_phrase(transcript, "") == []
    assert locate_phrase(transcript, "...") == []
    assert locate_phrase(transcript, "xyzzy inexistente") == []


def test_locate_phrase_from_job_state_path(tmp_path: Path) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = _JobState(
        job_id="job-bus",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        edited_transcript_path="edited_transcript.json",
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    matches = locate_phrase(job_path, "transforma")
    assert len(matches) == 1
    assert matches[0].start_sec == 2.0
    direct = locate_phrase(transcript_path, "transforma")
    assert len(direct) == 1


def test_render_compact_script_is_compact(tmp_path: Path) -> None:
    from vf_core.transcript import render_compact_script

    catchall = _bus_transcript(tmp_path / "source.mp4")
    script = render_compact_script(catchall)
    lines = script.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("[00:00]")
    assert "inteligência artificial" in lines[0]
    assert "0.3" not in script
    plain = render_compact_script(
        catchall, include_sentence_times=False
    )
    assert "[" not in plain


def test_sanitize_transcript_text_fixes_decimals_and_glossary(
    tmp_path: Path,
) -> None:
    from vf_core.transcript import sanitize_transcript_text

    words = [
        _word_at("o", 0.0, 0.2),
        _word_at("preço", 0.2, 0.5),
        _word_at("5", 0.5, 0.7),
        _word_at(".5", 0.7, 0.9),
        _word_at("e", 0.9, 1.0),
        _word_at("2", 1.0, 1.2),
        _word_at(",2%", 1.2, 1.5),
        _word_at(",", 1.5, 1.6),
        _word_at("disse", 1.6, 2.0),
        _word_at("antropic", 2.0, 2.6),
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=2.6,
        source_start_sec=10.0,
        source_end_sec=12.6,
        text="o preço 5 .5 e 2 ,2% , disse antropic",
        words=words,
    )
    original = EditedTranscript(
        source_video=str(tmp_path / "source.mp4"),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=2.6,
        sentences=[sentence],
    )
    cleaned = sanitize_transcript_text(
        original, glossary=["Anthropic"]
    )
    texts = [
        word.word for word in cleaned.sentences[0].words
    ]
    assert "5.5" in texts
    assert "2,2%," in texts
    assert "Anthropic" in texts
    assert "," not in texts
    assert cleaned.sentences[0].text == " ".join(texts)
    assert len(cleaned.sentences) == 1
    merged = cleaned.sentences[0].words[texts.index("5.5")]
    assert merged.edited_start_sec == 0.5
    assert merged.edited_end_sec == 0.9


def test_sanitize_transcript_text_multi_word_replacements(
    tmp_path: Path,
) -> None:
    from vf_core.transcript import sanitize_transcript_text

    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=1.2,
        source_start_sec=10.0,
        source_end_sec=11.2,
        text="Muse dá meta Agent Tab fim",
        words=[
            _word_at("Muse", 0.0, 0.2),
            _word_at("dá", 0.2, 0.4),
            _word_at("meta", 0.4, 0.6),
            _word_at("Agent", 0.6, 0.8),
            _word_at("Tab", 0.8, 1.0),
            _word_at("fim", 1.0, 1.2),
        ],
    )
    text_only = EditedSentence(
        id=1,
        edited_start_sec=1.2,
        edited_end_sec=2.0,
        source_start_sec=11.2,
        source_end_sec=12.0,
        text="Muse dá meta Agent Tab",
        words=[],
    )
    original = EditedTranscript(
        source_video=str(tmp_path / "source.mp4"),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=2.0,
        sentences=[sentence, text_only],
    )
    cleaned = sanitize_transcript_text(
        original,
        replacements={
            "Muse dá meta": "Muse da Meta",
            "Agent Tab": "AgentTab",
        },
    )
    first = cleaned.sentences[0]
    assert first.text == "Muse da Meta AgentTab fim"
    assert [word.word for word in first.words] == [
        "Muse",
        "da",
        "Meta",
        "AgentTab",
        "fim",
    ]
    assert first.words[0].edited_start_sec == pytest.approx(0.0)
    assert first.words[2].edited_end_sec == pytest.approx(0.6)
    agent = first.words[3]
    assert agent.edited_start_sec == pytest.approx(0.6)
    assert agent.edited_end_sec == pytest.approx(1.0)
    assert agent.source_start_sec == pytest.approx(10.6)
    assert agent.source_end_sec == pytest.approx(11.0)
    span = [
        (word.edited_start_sec, word.edited_end_sec)
        for word in first.words
    ]
    assert all(start <= end for start, end in span)
    assert all(
        left[1] <= right[0] + 1e-6
        for left, right in zip(span, span[1:], strict=False)
    )
    assert cleaned.sentences[1].text == "Muse da Meta AgentTab"


def test_sanitize_transcript_text_decimal_safe_replacements(
    tmp_path: Path,
) -> None:
    from vf_core.transcript import _match_tokens, sanitize_transcript_text

    assert _match_tokens("BENT 4 .1") == ["bent", "4.1"]
    assert _match_tokens("BENT 4.1") == ["bent", "4.1"]

    def make_transcript(
        *,
        suffix: str,
        text: str,
        words: list[EditedWord],
        extra_sentence: EditedSentence | None = None,
    ) -> EditedTranscript:
        sentences = [
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=10.0,
                source_end_sec=11.0,
                text=text,
                words=words,
            )
        ]
        if extra_sentence is not None:
            sentences.append(extra_sentence)
        return EditedTranscript(
            source_video=str(tmp_path / f"source_{suffix}.mp4"),
            fps_num=30,
            fps_den=1,
            width=320,
            height=180,
            edited_duration_sec=2.0,
            sentences=sentences,
        )

    split_words = [
        _word_at("BENT", 0.0, 0.3),
        _word_at("4", 0.3, 0.5),
        _word_at(".1", 0.5, 0.8),
    ]
    split_original = make_transcript(
        suffix="split",
        text="BENT 4 .1",
        words=split_words,
        extra_sentence=EditedSentence(
            id=1,
            edited_start_sec=1.0,
            edited_end_sec=2.0,
            source_start_sec=11.0,
            source_end_sec=12.0,
            text="BENT 4 .1",
            words=[],
        ),
    )
    split_cleaned = sanitize_transcript_text(
        split_original,
        replacements={"BENT 4 .1": "Bento 4.1"},
    )
    first = split_cleaned.sentences[0]
    assert first.text == "Bento 4.1"
    assert [word.word for word in first.words] == ["Bento", "4.1"]
    assert first.words[0].edited_start_sec == pytest.approx(0.0)
    assert first.words[1].edited_end_sec == pytest.approx(0.8)
    assert split_cleaned.sentences[1].text == "Bento 4.1"

    glued_words = [
        _word_at("BENT", 0.0, 0.3),
        _word_at("4.1", 0.3, 0.8),
    ]
    glued_original = make_transcript(
        suffix="glued",
        text="BENT 4.1",
        words=glued_words,
    )
    glued_cleaned = sanitize_transcript_text(
        glued_original,
        replacements={"BENT 4.1": "Bento 4.1"},
    )
    assert glued_cleaned.sentences[0].text == "Bento 4.1"
    assert [
        word.word for word in glued_cleaned.sentences[0].words
    ] == ["Bento", "4.1"]


def test_cli_locate_phrase(tmp_path: Path) -> None:
    from vf_core.cli import main as cli_main

    video = tmp_path / "source.mp4"
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(
        transcript_path, _bus_transcript(video)
    )
    assert (
        cli_main(
            [
                "locate-phrase",
                str(transcript_path),
                "transforma",
            ]
        )
        == 0
    )


def test_locate_phrase_which_source(tmp_path: Path) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    edited = _bus_transcript(video)
    edited_path = tmp_path / "edited_transcript.json"
    write_json_atomic(edited_path, edited)
    source = _bus_transcript(video)
    source = source.model_copy(
        update={
            "sentences": [
                sentence.model_copy(
                    update={
                        "text": "fonte original aqui",
                        "words": [
                            word.model_copy(
                                update={
                                    "word": (
                                        "mudou"
                                        if word.word == "transforma"
                                        else word.word
                                    )
                                }
                            )
                            for word in sentence.words
                        ],
                    }
                )
                for sentence in source.sentences
            ]
        }
    )
    source_path = tmp_path / "source_transcript.json"
    write_json_atomic(source_path, source)
    job = _JobState(
        job_id="job-which",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        edited_transcript_path="edited_transcript.json",
        source_transcript_path="source_transcript.json",
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    assert locate_phrase(job_path, "transforma")
    assert locate_phrase(job_path, "transforma", which="source") == []
    assert locate_phrase(
        job, "inteligência", which="source"
    )
    bare = _JobState(
        job_id="job-bare",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        edited_transcript_path="edited_transcript.json",
    )
    assert locate_phrase(bare, "transforma", which="source") == []
    assert locate_phrase(edited, "transforma", which="source")


def test_cli_script_subcommand(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main

    video = tmp_path / "source.mp4"
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, _bus_transcript(video))
    assert cli_main(["script", str(transcript_path)]) == 0
    out = capsys.readouterr().out
    assert "[00:00]" in out
    assert "inteligência artificial" in out
    assert cli_main(
        ["script", str(transcript_path), "--no-times"]
    ) == 0
    out2 = capsys.readouterr().out
    assert "[" not in out2


def test_review_html_in_dados_revisao_relative_uris(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    asset_dir = project / "_dados" / "assets" / "broll"
    asset_dir.mkdir(parents=True)
    clip = asset_dir / "clip.mp4"
    clip.write_bytes(b"video")
    item = ReviewItem(
        asset_id="broll_1",
        kind="video",
        local_path="_dados/assets/broll/clip.mp4",
        start_sec=0.0,
        end_sec=2.0,
        title="B-roll",
    )

    output = build_review_html(
        project,
        [item],
        output_name="_dados/revisao/review_broll.html",
    )

    assert output == (
        project / "_dados" / "revisao" / "review_broll.html"
    )
    text = output.read_text(encoding="utf-8")
    assert "../assets/broll/clip.mp4" in text
    assert clip.resolve().as_uri() not in text
    assert (
        output.parent / "../assets/broll/clip.mp4"
    ).resolve() == clip.resolve()
````

## File: vf-core/tests/test_core_phase4_envelope.py
````python
from __future__ import annotations

import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import vf_core
from vf_core.contracts import (
    AssetEntry,
    JobState,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    _apply_v1_camera_fx,
    base_timeline_from_video,
    canonical_final_kdenlive_path,
    compile_envelope_kdenlive,
    strip_final_suffix,
    upsert_stage_manifest,
)
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    frames_to_mlt_timecode,
    validate_kdenlive_file,
)


def _profile() -> KdenliveProfile:
    return KdenliveProfile(
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )


def _base_timeline(tmp_path: Path) -> tuple[BaseTimeline, Path]:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-core envelope source")
    profile = _profile()
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=240,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=15,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=105,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    timeline = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    path = tmp_path / "base_timeline.json"
    write_json_atomic(path, timeline)
    return timeline, path


def _ass_file(tmp_path: Path) -> Path:
    path = tmp_path / "captions.ass"
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Default",
                "",
                "[Events]",
                (
                    "Format: Layer, Start, End, Style, Name, MarginL, "
                    "MarginR, MarginV, Effect, Text"
                ),
                "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Oi",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _job_state(
    tmp_path: Path,
    *,
    base_timeline_path: Path | None,
    source_video: Path,
    manifests: dict[str, str] | None = None,
    completed: list[str] | None = None,
) -> tuple[JobState, Path]:
    job = JobState(
        job_id="job-envelope",
        project_dir=str(tmp_path),
        source_video=str(source_video),
        base_video="",
        base_timeline_path=(
            str(base_timeline_path) if base_timeline_path else ""
        ),
        completed_stages=completed or ["cut"],
        manifests=manifests or {},
    )
    path = tmp_path / "job_state.json"
    write_json_atomic(path, job)
    return job, path


def _manifest(
    *,
    stage: str,
    base_video: str,
    assets: list[AssetEntry],
    meta: dict[str, object] | None = None,
) -> StageManifest:
    return StageManifest(
        stage=stage,
        base_video=base_video,
        assets=assets,
        created_at_utc="2026-12-10T00:00:00Z",
        meta=dict(meta) if meta else {},
    )


def _write_manifest(
    tmp_path: Path,
    name: str,
    manifest: StageManifest,
) -> Path:
    path = tmp_path / "manifests" / name
    write_json_atomic(path, manifest)
    return path


def _make_mp4(tmp_path: Path, name: str = "video.mp4") -> Path:
    ffmpeg = find_ffmpeg()
    output = tmp_path / name
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-t",
            "1",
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
            str(output),
        ],
        timeout=60.0,
        stage="test_mp4",
    )
    return output


def _make_audio_only(tmp_path: Path) -> Path:
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 1600)
    return path


def test_base_timeline_from_video_and_invalid_audio(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    timeline = base_timeline_from_video(video)
    assert timeline.source_video == str(video.resolve())
    assert timeline.profile.width == 320
    assert timeline.profile.height == 180
    assert timeline.profile.fps_num == 30
    assert len(timeline.assets) == 1
    assert len(timeline.tracks) == 2
    assert timeline.tracks[0].kind == "audio"
    assert timeline.tracks[1].kind == "video"
    assert timeline.tracks[0].clips[0].duration_frames == 30
    assert timeline.tracks[1].clips[0].duration_frames == 30
    assert abs(timeline.edited_duration_sec - 1.0) <= 0.1

    with pytest.raises(CoreMediaError) as error:
        base_timeline_from_video(_make_audio_only(tmp_path))
    assert error.value.code == "invalid_video"


def test_compile_envelope_2b_with_captions_and_avsplit(
    tmp_path: Path,
) -> None:
    _timeline, base_path = _base_timeline(tmp_path)
    source = Path(str(_timeline.source_video))
    ass = _ass_file(tmp_path)
    manifest = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=40,
            )
        ],
    )
    manifest_path = _write_manifest(
        tmp_path,
        "captions.json",
        manifest,
    )
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"captions": str(manifest_path)},
    )
    output = tmp_path / "envelope.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_tracks"] == 1
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 2
    assert report["video_clips"] == 2
    assert report["subtitle_file"] == f"{output.name}.ass"
    assert report["total_frames"] == 120

    root = ET.parse(output).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    assert (
        main_bin.find(
            "property[@name='kdenlive:docproperties.version']"
        ).text
        == "1.1"
    )
    sequence = next(
        tractor
        for tractor in root.findall("tractor")
        if tractor.find(
            "property[@name='kdenlive:producer_type']"
        )
        is not None
    )
    groups = sequence.find(
        "property[@name='kdenlive:sequenceproperties.groups']"
    )
    assert groups is not None and groups.text
    assert '"data": "0:0:-1"' in groups.text
    assert '"data": "1:0:-1"' in groups.text


def test_compile_envelope_mp4_fallback_and_missing_source(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=None,
        source_video=video,
    )
    output = tmp_path / "fallback.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["audio_tracks"] == 1
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 1
    assert report["subtitle_file"] == ""

    _missing_job, missing_path = _job_state(
        tmp_path,
        base_timeline_path=None,
        source_video=tmp_path / "missing.mp4",
    )
    with pytest.raises((FileNotFoundError, CoreMediaError)):
        compile_envelope_kdenlive(
            missing_path,
            tmp_path / "missing.kdenlive",
        )


def test_upsert_stage_manifest_preserves_previous_stages(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_path = tmp_path / "manifests" / "broll.json"
    broll_path.parent.mkdir(parents=True)
    broll_path.write_text("{}", encoding="utf-8")
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(broll_path)},
        completed=["cut", "broll"],
    )
    ass = _ass_file(tmp_path)
    manifest = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
            )
        ],
    )
    manifest_path = tmp_path / "manifests" / "captions.json"
    kdenlive_path = tmp_path / "captions.kdenlive"
    updated = upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
        kdenlive_path=kdenlive_path,
    )
    assert updated.completed_stages == ["cut", "broll", "captions"]
    assert updated.manifests["broll"] == str(broll_path)
    assert updated.manifests["captions"] == str(
        manifest_path.resolve()
    )
    assert updated.kdenlive_path == str(kdenlive_path.resolve())
    assert updated.base_timeline_path == str(base_path)

    again = upsert_stage_manifest(
        job_path,
        manifest,
        manifest_path,
    )
    assert again.completed_stages == ["cut", "broll", "captions"]


def test_manifest_missing_and_unapproved_assets(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(tmp_path / "missing.json")},
    )
    with pytest.raises(FileNotFoundError, match="manifest_missing"):
        compile_envelope_kdenlive(
            job_path,
            tmp_path / "missing_manifest.kdenlive",
        )

    ignored = tmp_path / "ignored.mp4"
    ignored.write_bytes(b"ignored")
    approved = tmp_path / "approved.mp4"
    approved.write_bytes(b"approved")
    ass = _ass_file(tmp_path)
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="ignored",
                stage="broll",
                kind="video",
                path=str(ignored),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                approved=False,
            ),
            AssetEntry(
                asset_id="approved",
                stage="broll",
                kind="video",
                path=str(approved),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
            ),
        ],
    )
    captions = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="caption_ignored",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                approved=False,
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    captions_path = _write_manifest(
        tmp_path,
        "captions.json",
        captions,
    )
    _job2, job2_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "captions": str(captions_path),
        },
    )
    output = tmp_path / "filtered.kdenlive"
    compile_envelope_kdenlive(job2_path, output)
    report = validate_kdenlive_file(output)
    assert report["video_clips"] == 3
    assert report["video_tracks"] == 2
    assert report["subtitle_file"] == ""


def test_broll_video_uses_asset_duration_frames(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    video = tmp_path / "broll_long.mp4"
    video.write_bytes(b"broll source")
    manifest = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="long",
                stage="broll",
                kind="video",
                path=str(video),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                meta={
                    "source_in_frame": 30,
                    "asset_duration_frames": 300,
                    "width": 640,
                    "height": 360,
                    "fps_num": 30,
                    "fps_den": 1,
                },
            )
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", manifest)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    output = tmp_path / "broll_long.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    chains = [
        chain
        for chain in root.findall("chain")
        if any(
            prop.get("name") == "resource"
            and prop.text == str(video)
            for prop in chain.findall("property")
        )
    ]
    assert chains
    expected_chain_out = frames_to_mlt_timecode(299, 30, 1)
    assert all(chain.get("out") == expected_chain_out for chain in chains)
    expected_entry_out = frames_to_mlt_timecode(89, 30, 1)
    broll_entries = [
        entry
        for entry in root.findall(".//playlist/entry")
        if entry.get("out") == expected_entry_out
        and entry.find("property[@name='kdenlive:id']") is not None
    ]
    assert broll_entries


def test_captions_manifest_without_assets_compiles(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    manifest = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[],
    )
    manifest_path = _write_manifest(
        tmp_path,
        "captions.json",
        manifest,
    )
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"captions": str(manifest_path)},
    )
    output = tmp_path / "empty_captions.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["subtitle_file"] == ""


def test_broll_z_hint_overlap_and_audio_stage(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    second = tmp_path / "second.mp4"
    second.write_bytes(b"second")
    third = tmp_path / "third.mp4"
    third.write_bytes(b"third")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=20,
                meta={
                    "video_fade_in_frames": 5,
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "frame_offset": 15,
                            "x": 100,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        },
                    ],
                },
            ),
            AssetEntry(
                asset_id="second",
                stage="broll",
                kind="video",
                path=str(second),
                start_sec=0.5,
                end_sec=1.5,
                duration_sec=1.0,
                z_hint=20,
            ),
            AssetEntry(
                asset_id="third",
                stage="broll",
                kind="video",
                path=str(third),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=20,
            ),
        ],
    )
    audio_path = tmp_path / "music.wav"
    audio_path.write_bytes(b"music")
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="music",
                stage="audio",
                kind="music",
                path=str(audio_path),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                z_hint=10,
                meta={
                    "fade_in_frames": 5,
                    "fade_out_frames": 5,
                    "volume_keyframes": [
                        {"frame_offset": 0, "db": 0.0},
                        {"frame_offset": 15, "db": -6.0},
                    ],
                },
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    audio_manifest_path = _write_manifest(
        tmp_path,
        "audio.json",
        audio,
    )
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "audio": str(audio_manifest_path),
        },
    )
    output = tmp_path / "layered.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["video_tracks"] == 3
    assert report["video_clips"] == 5
    assert report["audio_tracks"] == 2
    assert report["audio_clips"] == 3

    root = ET.parse(output).getroot()
    services = {
        prop.text
        for prop in root.findall(
            ".//filter/property[@name='mlt_service']"
        )
    }
    assert "qtblend" in services
    assert "volume" in services


def _xml_property(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return prop.text if prop is not None and prop.text is not None else ""


def _filter_props(element: ET.Element) -> list[dict[str, str]]:
    filters: list[dict[str, str]] = []
    for item in element.findall("filter"):
        props = {
            prop.get("name") or "": prop.text or ""
            for prop in item.findall("property")
        }
        props["_id"] = item.get("id") or ""
        filters.append(props)
    return filters


def _entry_for_resource(
    root: ET.Element,
    filename: str,
) -> tuple[str, ET.Element]:
    producers = {
        element.get("id") or "": element
        for element in root
        if element.get("id")
    }
    for playlist in root.findall("playlist"):
        playlist_id = playlist.get("id") or ""
        if playlist_id == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            producer = producers.get(entry.get("producer") or "")
            if producer is None:
                continue
            resource = _xml_property(producer, "resource")
            if resource.endswith(filename):
                return playlist_id, entry
    raise AssertionError(f"entry not found for {filename}")


def _tractor_for_playlist(
    root: ET.Element,
    playlist_id: str,
) -> ET.Element:
    for tractor in root.findall("tractor"):
        track_ids = {
            track.get("producer") or ""
            for track in tractor.findall("track")
        }
        if playlist_id in track_ids:
            return tractor
    raise AssertionError(f"tractor not found for {playlist_id}")


def test_dialogue_gain_and_audio_routing_a1_a2_a3(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    ass = _ass_file(tmp_path)
    music_path = tmp_path / "music.wav"
    music_path.write_bytes(b"music")
    sfx_path = tmp_path / "whoosh.wav"
    sfx_path.write_bytes(b"sfx")
    click_path = tmp_path / "click.wav"
    click_path.write_bytes(b"click")
    captions = _manifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
            )
        ],
    )
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="music",
                stage="audio",
                kind="music",
                path=str(music_path),
                start_sec=0.5,
                end_sec=2.5,
                duration_sec=2.0,
                meta={
                    "gain_db": -2.0,
                    "asset_duration_frames": 90,
                    "fade_in_frames": 15,
                    "fade_out_frames": 15,
                    "volume_keyframes": [
                        {"frame_offset": 0, "db": 0.0},
                        {"frame_offset": 30, "db": -12.0},
                    ],
                },
            ),
            AssetEntry(
                asset_id="whoosh",
                stage="audio",
                kind="sfx",
                path=str(sfx_path),
                start_sec=1.0,
                end_sec=2.0,
                duration_sec=1.0,
                meta={
                    "gain_db": -10.0,
                    "asset_duration_frames": 60,
                },
            ),
            AssetEntry(
                asset_id="click",
                stage="audio",
                kind="audio",
                path=str(click_path),
                start_sec=2.5,
                end_sec=3.0,
                duration_sec=0.5,
                meta={"gain_db": -6.0},
            ),
        ],
        meta={"dialogue_gain_db": -9.0, "target_lufs": -16.0},
    )
    captions_path = _write_manifest(tmp_path, "captions.json", captions)
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "captions": str(captions_path),
            "audio": str(audio_path),
        },
    )
    output = tmp_path / "with_audio.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_tracks"] == 3
    assert report["video_tracks"] == 1
    assert report["audio_clips"] == 5
    assert report["subtitle_file"] == f"{output.name}.ass"

    root = ET.parse(output).getroot()
    _a1_playlist, a1_entry = _entry_for_resource(root, "source.mp4")
    a1_tractor = _tractor_for_playlist(
        root,
        _a1_playlist,
    )
    assert _xml_property(a1_tractor, "kdenlive:audio_track") == "1"
    a1_gain_filters = [
        props
        for props in _filter_props(a1_tractor)
        if props.get("mlt_service") == "volume"
        and props.get("level") == "-9.00"
    ]
    assert len(a1_gain_filters) == 1
    assert a1_gain_filters[0].get("disable") == "0"
    assert a1_gain_filters[0].get("window") == "75"
    assert a1_entry is not None

    music_playlist, music_entry = _entry_for_resource(
        root,
        "music.wav",
    )
    sfx_playlist, sfx_entry = _entry_for_resource(
        root,
        "whoosh.wav",
    )
    click_playlist, _click_entry = _entry_for_resource(
        root,
        "click.wav",
    )
    assert music_playlist != sfx_playlist
    assert click_playlist == sfx_playlist

    music_volume = [
        props
        for props in _filter_props(music_entry)
        if props.get("mlt_service") == "volume"
        and props.get("kdenlive_id") == "volume"
    ]
    assert len(music_volume) == 1
    music_levels = [
        float(part.rsplit("=", 1)[1])
        for part in music_volume[0]["level"].split(";")
    ]
    assert music_levels == [-2.0, -14.0]

    sfx_volume = [
        props
        for props in _filter_props(sfx_entry)
        if props.get("mlt_service") == "volume"
        and props.get("kdenlive_id") == "volume"
    ]
    assert len(sfx_volume) == 1
    assert sfx_volume[0]["level"] == "-10.00"
    assert sfx_volume[0]["window"] == "75"
    assert sfx_volume[0]["max_gain"] == "20dB"
    assert sfx_volume[0]["channel_mask"] == "-1"


def test_dialogue_gain_only_manifest_clamped_and_legacy_meta(
    tmp_path: Path,
) -> None:
    legacy = StageManifest.model_validate(
        {
            "stage": "audio",
            "base_video": "/tmp/source.mp4",
            "assets": [],
            "created_at_utc": "2026-12-10T00:00:00Z",
        }
    )
    assert legacy.meta == {}

    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[],
        meta={"dialogue_gain_db": 30.0},
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    output = tmp_path / "dialogue_only.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_tracks"] == 1
    assert report["audio_clips"] == 2

    root = ET.parse(output).getroot()
    a1_playlist, _entry = _entry_for_resource(root, "source.mp4")
    a1_tractor = _tractor_for_playlist(root, a1_playlist)
    levels = [
        props.get("level")
        for props in _filter_props(a1_tractor)
        if props.get("mlt_service") == "volume"
    ]
    assert "18.00" in levels


def _main_bin_resource_count(
    root: ET.Element,
    filename: str,
) -> int:
    producers = {}
    for element in root:
        element_id = element.get("id") or ""
        if element_id:
            producers[element_id] = element
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    count = 0
    for entry in main_bin.findall("entry"):
        producer = producers.get(entry.get("producer") or "")
        if producer is None:
            continue
        if _xml_property(producer, "resource").endswith(filename):
            count += 1
    return count


def test_music_loop_segments_share_single_bin_asset(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    music_path = tmp_path / "loop_music.wav"
    music_path.write_bytes(b"loop music")
    segments = [
        AssetEntry(
            asset_id=f"music_seg{index}",
            stage="audio",
            kind="music",
            path=str(music_path),
            start_sec=float(index),
            end_sec=float(index + 1),
            duration_sec=1.0,
            meta={"asset_duration_frames": 30},
        )
        for index in range(4)
    ]
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=segments,
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    output = tmp_path / "loop_dedup.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_clips"] == 6
    root = ET.parse(output).getroot()
    assert _main_bin_resource_count(root, "loop_music.wav") == 1


def test_dialogue_wav_replaces_a1_keeping_v1_cuts(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    dialogue_wav = tmp_path / "dialogue_a1_norm.wav"
    dialogue_wav.write_bytes(b"normalized dialogue wav")
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[],
        meta={
            "dialogue_wav_path": str(dialogue_wav),
            "dialogue_gain_db": -9.0,
        },
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    output = tmp_path / "dialogue_wav.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["audio_clips"] == 1
    assert report["video_clips"] == 2

    root = ET.parse(output).getroot()
    dialogue_playlist, _entry = _entry_for_resource(
        root,
        "dialogue_a1_norm.wav",
    )
    playlist_el = root.find(f"playlist[@id='{dialogue_playlist}']")
    assert playlist_el is not None
    assert len(playlist_el.findall("entry")) == 1
    video_playlist, _v1_entry = _entry_for_resource(root, "source.mp4")
    video_playlist_el = root.find(
        f"playlist[@id='{video_playlist}']"
    )
    assert video_playlist_el is not None
    assert len(video_playlist_el.findall("entry")) == 2
    tractor = _tractor_for_playlist(root, dialogue_playlist)
    levels = [
        props.get("level")
        for props in _filter_props(tractor)
        if props.get("mlt_service") == "volume"
    ]
    assert "-9.00" not in levels


def test_dialogue_wav_missing_fails_closed(tmp_path: Path) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    audio = _manifest(
        stage="audio",
        base_video=str(source),
        assets=[],
        meta={
            "dialogue_wav_path": str(tmp_path / "missing_norm.wav"),
        },
    )
    audio_path = _write_manifest(tmp_path, "audio.json", audio)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"audio": str(audio_path)},
    )
    with pytest.raises(
        FileNotFoundError,
        match="dialogue_wav_missing",
    ):
        compile_envelope_kdenlive(
            job_path,
            tmp_path / "missing_dialogue.kdenlive",
        )


def test_crop_corners_propagation_and_z_hint_order(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    presenter = tmp_path / "presenter.mp4"
    presenter.write_bytes(b"presenter")
    early = tmp_path / "early_broll.mp4"
    early.write_bytes(b"early broll")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="presenter",
                stage="broll",
                kind="video",
                path=str(presenter),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=30,
            ),
            AssetEntry(
                asset_id="early",
                stage="broll",
                kind="video",
                path=str(early),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=10,
                meta={
                    "crop": {
                        "left": 10,
                        "right": 10,
                        "top": 0,
                        "bottom": 0,
                    },
                    "corners": {
                        "tl_x": 0.1,
                        "tl_y": 0.1,
                        "tr_x": 0.9,
                        "tr_y": 0.1,
                        "br_x": 0.9,
                        "br_y": 0.9,
                        "bl_x": 0.1,
                        "bl_y": 0.9,
                        "feather": 0.25,
                    },
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        }
                    ],
                },
            ),
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(broll_path)},
    )
    output = tmp_path / "crop_corners.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["video_tracks"] == 3

    root = ET.parse(output).getroot()
    early_playlist, early_entry = _entry_for_resource(
        root,
        "early_broll.mp4",
    )
    presenter_playlist, _presenter_entry = _entry_for_resource(
        root,
        "presenter.mp4",
    )
    assert early_playlist != presenter_playlist
    early_number = int(early_playlist.removeprefix("playlist"))
    presenter_number = int(
        presenter_playlist.removeprefix("playlist")
    )
    assert early_number < presenter_number

    services = [
        props.get("mlt_service")
        for props in _filter_props(early_entry)
    ]
    assert "avfilter.crop" in services
    assert "frei0r.c0rners" in services
    assert "qtblend" in services
    assert services.index("avfilter.crop") < services.index("qtblend")
    assert services.index("frei0r.c0rners") < services.index("qtblend")
    for props in _filter_props(early_entry):
        assert "internal_added" not in props


def test_public_envelope_api() -> None:
    assert callable(vf_core.base_timeline_from_video)
    assert callable(vf_core.upsert_stage_manifest)
    assert callable(vf_core.compile_envelope_kdenlive)
    assert vf_core.BaseTimeline is BaseTimeline


def test_strip_final_suffix_and_canonical_path(tmp_path: Path) -> None:
    assert strip_final_suffix("video_final_final") == "video"
    assert strip_final_suffix("video_final") == "video"
    assert strip_final_suffix("video") == "video"
    assert canonical_final_kdenlive_path(
        tmp_path, "video_final_final"
    ) == tmp_path / "video_final.kdenlive"
    assert canonical_final_kdenlive_path(tmp_path, "video") == (
        tmp_path / "video_final.kdenlive"
    )


def test_v1_camera_fx_splits_preserving_total_frames(
    tmp_path: Path,
) -> None:
    timeline, _path = _base_timeline(tmp_path)
    v1 = next(
        track for track in timeline.tracks if track.name == "V1"
    )
    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 30,
            "x": -40,
            "y": 0,
            "width": 1360,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    result = _apply_v1_camera_fx(
        v1,
        [
            {
                "start_sec": 1.0,
                "end_sec": 3.0,
                "effect": "zoom_in",
                "keyframes": keyframes,
            },
            {
                "start_sec": 2.0,
                "end_sec": 3.5,
                "effect": "zoom_out",
                "keyframes": keyframes,
            },
        ],
        timeline.profile,
    )

    assert sum(clip.duration_frames for clip in result.clips) == 120
    assert [clip.timeline_in_frame for clip in result.clips] == [
        0,
        30,
        60,
        90,
    ]
    assert result.clips[1].source_in_frame == 45
    assert result.clips[1].transform_keyframes
    assert result.clips[1].transform_keyframes[0].frame_offset == 0
    assert result.clips[2].transform_keyframes
    assert all(
        clip.av_group_key == "" for clip in result.clips
    )


def test_camera_fx_and_source_in_clamp_in_compiled_envelope(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_file = tmp_path / "broll_clamp.mp4"
    broll_file.write_bytes(b"broll clamp")
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 1.0,
                    "end_sec": 3.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        }
                    ],
                }
            ]
        },
    )
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="clamped",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                meta={
                    "source_in_frame": 100,
                    "asset_duration_frames": 90,
                    "width": 1280,
                    "height": 720,
                    "fps_num": 30,
                    "fps_den": 1,
                },
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "motion": str(motion_path),
            "broll": str(broll_path),
        },
    )
    output = tmp_path / "fx_clamp.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True

    root = ET.parse(output).getroot()
    _playlist, broll_entry = _entry_for_resource(
        root, "broll_clamp.mp4"
    )
    assert broll_entry.get("in") == frames_to_mlt_timecode(30, 30, 1)
    # Camera-FX keyframes land on the V1 source entries as qtblend.
    producers = {
        element.get("id") or "": element
        for element in root
        if element.get("id")
    }
    fx_services: set[str] = set()
    for playlist in root.findall("playlist"):
        if playlist.get("id") == "main_bin":
            continue
        for entry in playlist.findall("entry"):
            producer = producers.get(entry.get("producer") or "")
            if producer is None:
                continue
            if _xml_property(producer, "resource").endswith("source.mp4"):
                fx_services.update(
                    props.get("mlt_service", "")
                    for props in _filter_props(entry)
                )
    assert "qtblend" in fx_services


def test_envelope_logical_bands_separate_z_hints(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_file = tmp_path / "band_broll.mp4"
    broll_file.write_bytes(b"broll band")
    graphic_file = tmp_path / "band_graphic.mp4"
    graphic_file.write_bytes(b"graphic band")
    presenter_file = tmp_path / "band_presenter.mp4"
    presenter_file.write_bytes(b"presenter band")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="band_broll",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                z_hint=10,
            ),
            AssetEntry(
                asset_id="band_presenter",
                stage="broll",
                kind="video",
                path=str(presenter_file),
                start_sec=0.5,
                end_sec=1.5,
                duration_sec=1.0,
                z_hint=30,
            ),
        ],
    )
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="band_graphic",
                stage="motion",
                kind="video",
                path=str(graphic_file),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=20,
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    output = tmp_path / "bands.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    report = validate_kdenlive_file(output)
    assert report["ok"] is True
    assert report["video_tracks"] == 4

    root = ET.parse(output).getroot()
    broll_playlist, _entry = _entry_for_resource(
        root, "band_broll.mp4"
    )
    graphic_playlist, _entry = _entry_for_resource(
        root, "band_graphic.mp4"
    )
    presenter_playlist, _entry = _entry_for_resource(
        root, "band_presenter.mp4"
    )
    # Disjoint-in-time z=10/z=20 entries must not share a bucket track.
    assert len({broll_playlist, graphic_playlist, presenter_playlist}) == 3
    def _num(playlist_id: str) -> int:
        return int(playlist_id.removeprefix("playlist"))
    assert _num(broll_playlist) < _num(graphic_playlist) < _num(
        presenter_playlist
    )


def test_envelope_clip_rounding_clamp(tmp_path: Path) -> None:
    from vf_core.envelope import _clip_from_entry

    video = _make_mp4(tmp_path, "clamp.mp4")

    def _entry(asset_duration: int) -> AssetEntry:
        return AssetEntry(
            asset_id="clip",
            stage="broll",
            kind="video",
            path=str(video),
            start_sec=0.0,
            end_sec=2.0,
            duration_sec=2.0,
            z_hint=10,
            meta={
                "asset_duration_frames": asset_duration,
                "source_in_frame": 0,
            },
        )

    profile = _profile()
    # 2.0 s at 30 fps = 60 frames: excess of 1-2 frames is rounding.
    clamped_one = _clip_from_entry(
        _entry(59), asset_id="clip", kind="video", profile=profile
    )
    assert clamped_one.duration_frames == 59
    clamped_two = _clip_from_entry(
        _entry(58), asset_id="clip", kind="video", profile=profile
    )
    assert clamped_two.duration_frames == 58
    # Excess > 2 frames is a real error: duration stays untouched
    # so the kdenlive compiler keeps failing closed.
    real_excess = _clip_from_entry(
        _entry(50), asset_id="clip", kind="video", profile=profile
    )
    assert real_excess.duration_frames == 60


def test_camera_fx_sliver_snap_absorbs_tiny_remainders() -> None:
    from vf_core.envelope import _apply_v1_camera_fx
    from vf_core.kdenlive import (
        KdenliveClipItem,
        KdenliveTrackSpec,
    )

    profile = _profile()

    def _clip(start: int, duration: int, source: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=source,
            duration_frames=duration,
            av_group_key="cut",
        )

    track = KdenliveTrackSpec(
        name="V1",
        kind="video",
        clips=[_clip(0, 90, 0), _clip(90, 90, 90)],
    )
    # fx starts 3 frames into clip 0 and ends 1 frame before its end:
    # both remainders snap into the fx window -> single 90f clip.
    fx = [
        {
            "start_sec": 3 / 30,
            "end_sec": 89 / 30,
            "effect": "zoom_in",
            "keyframes": [],
        }
    ]
    result = _apply_v1_camera_fx(track, fx, profile)
    durations = [
        clip.duration_frames
        for clip in result.clips
        if clip.timeline_in_frame < 90
    ]
    assert durations == [90]
    assert all(
        clip.duration_frames >= 12 or clip.duration_frames == 90
        for clip in result.clips
    )
    assert sum(clip.duration_frames for clip in result.clips) == 180


def _anticollision_case(
    tmp_path: Path,
    *,
    allow_overlap: bool,
) -> ET.Element:
    _timeline, base_path = _base_timeline(tmp_path)
    source = Path(str(_timeline.source_video))
    broll_media = _make_mp4(tmp_path, "broll_anti.mp4")
    motion_media = _make_mp4(tmp_path, "motion_anti.mp4")

    def _entry(asset_id, stage, media, start, end, z, meta=None):
        return AssetEntry(
            asset_id=asset_id,
            stage=stage,
            kind="video",
            path=str(media),
            start_sec=start,
            end_sec=end,
            duration_sec=end - start,
            z_hint=z,
            meta=dict(meta or {}),
        )

    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[_entry("broll_one", "broll", broll_media, 1.0, 3.0, 10)],
    )
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            _entry(
                "motion_one",
                "motion",
                motion_media,
                1.5,
                3.5,
                20,
                {} if not allow_overlap else {"allow_broll_overlap": True},
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    output = tmp_path / "anticollision.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    return ET.parse(output).getroot()


def _producer_ids_for_resource(root: ET.Element, needle: str) -> set[str]:
    ids: set[str] = set()
    for element in root.iter():
        element_id = element.get("id")
        if not element_id:
            continue
        for prop in element.findall("property"):
            if prop.get("name") == "resource" and needle in (
                prop.text or ""
            ):
                ids.add(str(element_id))
    return ids


def test_envelope_suppresses_broll_overlapping_motion(
    tmp_path: Path,
) -> None:
    root = _anticollision_case(tmp_path, allow_overlap=False)
    broll_producers = _producer_ids_for_resource(root, "broll_anti.mp4")
    used = {
        entry.get("producer") or ""
        for entry in root.findall(".//playlist/entry")
    }
    assert broll_producers.isdisjoint(used)


def test_envelope_allow_broll_overlap_keeps_both(
    tmp_path: Path,
) -> None:
    root = _anticollision_case(tmp_path, allow_overlap=True)
    broll_producers = _producer_ids_for_resource(root, "broll_anti.mp4")
    used = {
        entry.get("producer") or ""
        for entry in root.findall(".//playlist/entry")
    }
    assert not broll_producers.isdisjoint(used)


def test_envelope_guides_skip_suppressed_broll(tmp_path: Path) -> None:
    import json as _json

    root = _anticollision_case(tmp_path, allow_overlap=False)
    guides_prop = root.find(
        ".//property[@name='kdenlive:sequenceproperties.guides']"
    )
    assert guides_prop is not None
    guides = _json.loads(guides_prop.text or "[]")
    comments = [str(item.get("comment") or "") for item in guides]
    assert any("Motion motion_one" in c for c in comments)
    assert not any("B-roll broll_one" in c for c in comments)

    root2 = _anticollision_case(tmp_path, allow_overlap=True)
    guides_prop2 = root2.find(
        ".//property[@name='kdenlive:sequenceproperties.guides']"
    )
    guides2 = _json.loads((guides_prop2.text or "[]") if guides_prop2 is not None else "[]")
    comments2 = [str(item.get("comment") or "") for item in guides2]
    assert any(c.startswith("B-roll [") for c in comments2)


def test_envelope_broll_guide_shows_provider_and_query() -> None:
    from vf_core.contracts import AssetEntry
    from vf_core.envelope import _envelope_guides
    from vf_core.kdenlive import KdenliveProfile

    profile = KdenliveProfile(
        width=1280, height=720, fps_num=30, fps_den=1
    )
    entry = AssetEntry(
        asset_id="uuid-raw-file-name",
        stage="broll",
        kind="video",
        path="/tmp/typing.mp4",
        start_sec=5.0,
        end_sec=9.0,
        duration_sec=4.0,
        z_hint=10,
        provider="wikimedia",
        meta={
            "provider": "wikimedia",
            "query": "typing keyboard",
        },
    )
    guides = _envelope_guides([("broll", entry)], [], profile)
    comments = [g.comment for g in guides]
    assert 'B-roll [wikimedia] "typing keyboard"' in comments
    assert not any("uuid-raw-file-name" in c for c in comments)

    without_query = entry.model_copy(
        update={"meta": {"provider": "pexels"}}
    )
    guides2 = _envelope_guides(
        [("broll", without_query)], [], profile
    )
    assert "B-roll [pexels]" in [g.comment for g in guides2]


def test_timeline_occupancy_windows_and_subtraction(
    tmp_path: Path,
) -> None:
    from vf_core.scene_map import SceneMap, SceneSegment
    from vf_core.timeline_occupancy import (
        TimelineOccupancy,
        load_timeline_occupancy,
        subtract_windows,
    )

    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    broll_manifest = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="broll1",
                stage="broll",
                kind="video",
                path=str(source),
                start_sec=2.0,
                end_sec=6.0,
                duration_sec=4.0,
                z_hint=10,
            )
        ],
    )
    motion_manifest = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="motion1",
                stage="motion",
                kind="video",
                path=str(source),
                start_sec=4.0,
                end_sec=8.0,
                duration_sec=4.0,
                z_hint=20,
            )
        ],
    )
    scene_map = SceneMap(
        source_video=str(source),
        segments=[
            SceneSegment(
                start_sec=10.0,
                end_sec=14.0,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=14.0,
                end_sec=18.0,
                is_screen_recording=False,
            ),
        ],
    )
    write_json_atomic(
        tmp_path / "scene_map.json", scene_map
    )
    manifests = {
        "broll": str(
            _write_manifest(
                tmp_path, "broll.json", broll_manifest
            )
        ),
        "motion": str(
            _write_manifest(
                tmp_path, "motion.json", motion_manifest
            )
        ),
    }
    job, job_path = _job_state(
        tmp_path,
        base_timeline_path=None,
        source_video=source,
        manifests=manifests,
    )
    job = job.model_copy(
        update={"scene_map_path": str(tmp_path / "scene_map.json")}
    )
    write_json_atomic(job_path, job)
    occupancy = load_timeline_occupancy(job_path)
    assert isinstance(occupancy, TimelineOccupancy)
    tracks = {window.track for window in occupancy.windows}
    assert tracks == {"V2", "V3", "screen_recording"}
    assert occupancy.is_blocked(3.0, 4.0, tracks=("V2",))
    assert occupancy.is_blocked(4.5, 5.0, tracks=("V3",))
    assert occupancy.is_blocked(10.5, 11.0)
    assert not occupancy.is_blocked(15.0, 16.0)
    free = occupancy.free_segments(
        0.0, 8.0, tracks=("V2",), min_duration_sec=1.0
    )
    assert free == [(0.0, 2.0), (6.0, 8.0)]
    assert subtract_windows(
        [(0.0, 10.0)], [(2.0, 4.0), (6.0, 7.0)]
    ) == [(0.0, 2.0), (4.0, 6.0), (7.0, 10.0)]


def test_scene_map_classify_rules() -> None:
    from vf_core.scene_map import _classify_segment

    in_corner, is_screen = _classify_segment(
        cx=0.15, cy=0.2, bw=0.18, has_face=True, edge_density=0.0
    )
    assert in_corner is True
    assert is_screen is True
    in_corner, is_screen = _classify_segment(
        cx=0.5, cy=0.4, bw=0.3, has_face=True, edge_density=0.2
    )
    assert in_corner is False
    assert is_screen is False
    in_corner, is_screen = _classify_segment(
        cx=0.5, cy=0.5, bw=0.0, has_face=False, edge_density=0.25
    )
    assert is_screen is True
    in_corner, is_screen = _classify_segment(
        cx=0.5, cy=0.5, bw=0.0, has_face=False, edge_density=0.0
    )
    assert is_screen is False


def test_build_scene_map_synthetic_video(tmp_path: Path) -> None:
    from vf_core.scene_map import _load_face_cascade, build_scene_map

    cv2 = pytest.importorskip("cv2")
    assert cv2 is not None
    video = _make_mp4(tmp_path)
    base = base_timeline_from_video(video)
    output = tmp_path / "scene_map.json"
    scene_map = build_scene_map(base, output)
    assert output.is_file()
    assert len(scene_map.segments) >= 1
    segment = scene_map.segments[0]
    assert segment.end_sec > segment.start_sec
    # Haar cascade is cached: same object on repeated calls.
    assert _load_face_cascade() is _load_face_cascade()


def test_scene_map_load_none_cases(tmp_path: Path) -> None:
    from vf_core.scene_map import load_scene_map

    job = JobState(
        job_id="job-scene",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
    )
    assert load_scene_map(job) is None
    assert load_scene_map(tmp_path / "missing.json") is None


def test_compile_envelope_hide_v1_omits_video_clips(
    tmp_path: Path,
) -> None:
    import xml.etree.ElementTree as _ET

    from vf_core.kdenlive import validate_kdenlive_file

    base, _path = _base_timeline(tmp_path)
    source = Path(base.source_video)

    def _entry_count(hide: bool) -> tuple[int, bool]:
        job, job_path = _job_state(
            tmp_path,
            base_timeline_path=_path,
            source_video=source,
        )
        job = job.model_copy(update={"hide_v1": hide})
        write_json_atomic(job_path, job)
        out = compile_envelope_kdenlive(
            job_path, tmp_path / f"out_{hide}.kdenlive"
        )
        report = validate_kdenlive_file(out)
        root = _ET.parse(out).getroot()
        total = sum(
            len(playlist.findall("entry"))
            for playlist in root.iter("playlist")
            if str(playlist.get("id") or "").startswith("playlist")
        )
        return total, bool(report.get("ok"))

    visible_total, visible_ok = _entry_count(False)
    hidden_total, hidden_ok = _entry_count(True)
    assert visible_ok is True
    assert hidden_ok is True
    # Base fixture has 2 clips on both A1 and V1: hiding V1 drops
    # exactly the 2 video entries, keeping the 2 audio entries.
    assert hidden_total == visible_total - 2
    assert hidden_total == 2


def test_broll_guide_comment_word_boundary_quotes() -> None:
    from vf_core.envelope import _broll_guide_comment

    long_query = (
        "doctor using artificial intelligence tools "
        "in a modern hospital ward environment"
    )
    comment = _broll_guide_comment("pixabay", long_query)
    assert len(comment) <= 60
    assert comment.endswith('"')
    assert not comment.split('"')[1].endswith("artificia")
    assert _broll_guide_comment("pexels", "city night") == (
        'B-roll [pexels] "city night"'
    )
    assert _broll_guide_comment("local", "") == "B-roll [local]"


def test_glued_broll_v2_seam_has_no_black_fade(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    second = tmp_path / "second.mp4"
    second.write_bytes(b"second")
    fade_meta = {
        "video_fade_in_frames": 12,
        "video_fade_out_frames": 12,
    }
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=5.0,
                duration_sec=5.0,
                z_hint=10,
                meta=dict(fade_meta),
            ),
            AssetEntry(
                asset_id="second",
                stage="broll",
                kind="video",
                path=str(second),
                start_sec=5.0,
                end_sec=10.0,
                duration_sec=5.0,
                z_hint=10,
                meta=dict(fade_meta),
            ),
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    output = tmp_path / "glued_broll.kdenlive"
    compile_envelope_kdenlive(job_path, output)

    root = ET.parse(output).getroot()

    def _property_text(element, name: str) -> str:
        for prop in element.findall("property"):
            if prop.get("name") == name:
                return prop.text or ""
        return ""

    chains = {
        chain.get("id"): _property_text(chain, "resource")
        for chain in root.findall("chain")
    }
    fades_by_file: dict[str, list[str]] = {}
    for entry in root.findall(".//playlist/entry"):
        resource = chains.get(entry.get("producer") or "", "")
        name = Path(resource).name
        if name not in {"first.mp4", "second.mp4"}:
            continue
        fade_ids = [
            _property_text(item, "kdenlive_id")
            for item in entry.findall("filter")
        ]
        collected = fades_by_file.setdefault(name, [])
        for item in fade_ids:
            if item in {"fade_from_black", "fade_to_black"} and (
                item not in collected
            ):
                collected.append(item)
    assert fades_by_file.get("first.mp4") == ["fade_from_black"]
    assert fades_by_file.get("second.mp4") == ["fade_to_black"]


def test_hide_v1_closes_small_broll_gap_and_utf8_guides(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    second = tmp_path / "second.mp4"
    second.write_bytes(b"second")
    fade_meta = {
        "video_fade_in_frames": 12,
        "video_fade_out_frames": 12,
    }
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=5.0,
                duration_sec=5.0,
                z_hint=10,
                meta=dict(fade_meta),
            ),
            AssetEntry(
                asset_id="second",
                stage="broll",
                kind="video",
                path=str(second),
                start_sec=5.1,
                end_sec=10.0,
                duration_sec=4.9,
                z_hint=10,
                meta=dict(fade_meta),
            ),
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    job = read_json_model(job_path, JobState).model_copy(
        update={"hide_v1": True}
    )
    write_json_atomic(job_path, job)
    output = tmp_path / "dark_gap.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    root = ET.parse(output).getroot()
    blanks = [
        blank.get("length")
        for blank in root.findall(".//blank")
        if blank.get("length") not in (None, "00:00:00.000")
    ]
    assert blanks == []
    raw = output.read_bytes().decode("utf-8")
    assert "Início" in raw
    assert "InÃ" not in raw


def test_envelope_drops_oversized_qtblend_with_crop(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="first",
                stage="broll",
                kind="video",
                path=str(first),
                start_sec=0.0,
                end_sec=5.0,
                duration_sec=5.0,
                z_hint=10,
                meta={
                    "crop": {
                        "left": 656,
                        "right": 656,
                        "top": 0,
                        "bottom": 0,
                    },
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -1571,
                            "y": 0,
                            "width": 3413,
                            "height": 1920,
                        }
                    ],
                },
            )
        ],
    )
    manifest_path = _write_manifest(tmp_path, "broll.json", broll)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={"broll": str(manifest_path)},
    )
    output = tmp_path / "double_crop.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    raw = output.read_text(encoding="utf-8")
    assert "avfilter.crop" in raw
    assert "3413" in raw


def test_scene_map_subdivides_long_segment_by_classification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace as _NS

    import numpy as _np

    from vf_core import scene_map as scene_module
    from vf_core.scene_map import build_scene_map

    class _FakeCapture:
        def __init__(self, _path: str) -> None:
            self.position = 0

        def isOpened(self) -> bool:
            return True

        def set(self, _prop: int, value: float) -> bool:
            self.position = int(value)
            return True

        def read(self):
            frame = _np.zeros((360, 640, 3), dtype=_np.uint8)
            frame[0, 0, 0] = self.position // 30
            return True, frame

        def release(self) -> None:
            return None

    monkeypatch.setattr(
        scene_module,
        "_import_cv2",
        lambda: _NS(
            VideoCapture=_FakeCapture, CAP_PROP_POS_FRAMES=5
        ),
    )

    def _fake_detect(_cv2: object, frame: object):
        sec = int(frame[0, 0, 0])  # type: ignore[index]
        if sec < 9:
            return 0.73, 0.5, 0.2, 0.2, True
        return 0.5, 0.5, 0.0, 0.0, False

    def _fake_density(_cv2: object, frame: object) -> float:
        sec = int(frame[0, 0, 0])  # type: ignore[index]
        return 0.01 if sec < 9 else 0.2

    monkeypatch.setattr(scene_module, "_detect_face", _fake_detect)
    monkeypatch.setattr(
        scene_module, "_edge_density", _fake_density
    )
    video = tmp_path / "source.mp4"
    video.write_bytes(b"fake")
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=18 * 30,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(video),
        edited_duration_sec=18.0,
        profile=_profile(),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(video),
                kind="video",
                duration_frames=18 * 30,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    scene_map = build_scene_map(base, tmp_path / "scene_map.json")
    assert len(scene_map.segments) == 2
    first, second = scene_map.segments
    assert first.is_screen_recording is False
    assert first.cx == pytest.approx(0.73)
    assert second.is_screen_recording is True
    assert second.start_sec == pytest.approx(9.0)
    assert second.end_sec == pytest.approx(18.0)


def test_apply_v1_camera_fx_composes_over_base_cover_transform() -> None:
    profile = KdenliveProfile(
        width=1080, height=1920, fps_num=30, fps_den=1
    )
    base_clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=90,
        transform_keyframes=[
            {
                "frame_offset": 0,
                "x": -1166,
                "y": 0,
                "width": 3413,
                "height": 1920,
            }
        ],
    )
    track = KdenliveTrackSpec(
        name="V1", kind="video", clips=[base_clip]
    )
    fx = [
        {
            "start_sec": 0.0,
            "end_sec": 3.0,
            "effect": "zoom_in",
            "keyframes": [
                {
                    "frame_offset": 0,
                    "x": -65,
                    "y": -115,
                    "width": 1210,
                    "height": 2150,
                }
            ],
        }
    ]

    result = _apply_v1_camera_fx(track, fx, profile)

    widths = [
        clip.transform_keyframes[0].width
        for clip in result.clips
        if clip.transform_keyframes
    ]
    assert widths
    assert all(3820 <= width <= 3826 for width in widths)
    assert all(width != 1210 for width in widths)


def test_camera_fx_skipped_under_v2_in_compiled_envelope(
    tmp_path: Path,
) -> None:
    timeline, base_path = _base_timeline(tmp_path)
    source = Path(timeline.source_video)
    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"broll")
    broll = _manifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=10,
            )
        ],
    )
    broll_path = _write_manifest(tmp_path, "broll.json", broll)
    motion = _manifest(
        stage="motion",
        base_video=str(source),
        assets=[],
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 1.0,
                    "end_sec": 3.0,
                    "effect": "zoom_in",
                    "keyframes": [
                        {
                            "frame_offset": 0,
                            "x": -40,
                            "y": 0,
                            "width": 1360,
                            "height": 720,
                        }
                    ],
                }
            ]
        },
    )
    motion_path = _write_manifest(tmp_path, "motion.json", motion)
    _job, job_path = _job_state(
        tmp_path,
        base_timeline_path=base_path,
        source_video=source,
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )

    output = tmp_path / "fx_under_broll.kdenlive"
    compile_envelope_kdenlive(job_path, output)

    raw = output.read_text(encoding="utf-8")
    assert "1360" not in raw


def test_strip_glued_v2_fades_hide_v1_widens_seam_window() -> None:
    from vf_core.envelope import _strip_glued_v2_fades

    def _entry(asset_id: str, start: float, end: float) -> AssetEntry:
        return AssetEntry(
            asset_id=asset_id,
            stage="broll",
            kind="video",
            path=f"/tmp/{asset_id}.mp4",
            start_sec=start,
            end_sec=end,
            duration_sec=end - start,
            z_hint=10,
            meta={
                "video_fade_in_frames": 15,
                "video_fade_out_frames": 15,
            },
        )

    entries = [
        ("broll", _entry("first", 0.0, 2.0)),
        ("broll", _entry("second", 2.2, 4.0)),
    ]
    stripped = _strip_glued_v2_fades(entries, hide_v1=True)

    assert stripped[0][1].meta["video_fade_out_frames"] == 0
    assert stripped[1][1].meta["video_fade_in_frames"] == 0
    # Outer fades survive.
    assert stripped[0][1].meta["video_fade_in_frames"] == 15
    assert stripped[1][1].meta["video_fade_out_frames"] == 15
````

## File: vf-core/tests/test_core_phase5_validator_and_mapping.py
````python
from __future__ import annotations

import json
import os
import subprocess
import sys
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

import vf_core
from vf_core.contracts import (
    AssetEntry,
    JobState,
    ReviewItem,
    StageManifest,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    canonical_final_kdenlive_path,
    compile_envelope_kdenlive,
    map_edited_window_to_source,
    stage_kdenlive_path,
)
from vf_core.ffmpeg import (
    find_ffmpeg,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
)
from vf_core.melt import find_melt
from vf_core.qa_sheet import (
    _build_contact_sheet,
    _qa_time_budget,
    generate_qa_contact_sheet,
)
from vf_core.review import build_review_html
from vf_core.validator import (
    _catalog_lookup,
    _collect_attributions,
    _credits_markdown,
    _load_catalogs,
    validate_final_project,
)

ROOT = Path(__file__).resolve().parents[1]


def _profile() -> KdenliveProfile:
    return KdenliveProfile(
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )


def _multi_cut_base(tmp_path: Path) -> BaseTimeline:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source video")
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=240,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=15,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=105,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    return BaseTimeline(
        source_video=str(source),
        edited_duration_sec=4.0,
        profile=_profile(),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


class _FakeStream:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def reconfigure(self, **kwargs: str) -> None:
        self.calls.append(kwargs)


def test_configure_clean_cli_reconfigures_and_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stdout = _FakeStream()
    stderr = _FakeStream()
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)

    vf_core.configure_clean_cli()

    expected = {"encoding": "utf-8", "errors": "replace"}
    assert stdout.calls == [expected]
    assert stderr.calls == [expected]
    filters = [
        item
        for item in warnings.filters
        if item[0] == "ignore" and item[2] is DeprecationWarning
    ]
    assert filters
    pattern = filters[0][3]
    assert pattern is not None
    match = pattern.match if hasattr(pattern, "match") else None
    assert match is not None
    assert match("some_third_party.mod")
    assert not match("vf_core.env")


def test_attribution_fields_and_source_url_validation() -> None:
    entry = AssetEntry(
        asset_id="photo1",
        stage="broll",
        kind="image",
        path="/tmp/photo.jpg",
        start_sec=0.0,
        end_sec=1.0,
        duration_sec=1.0,
        creator="Ada Lovelace",
        license="CC-BY",
        license_version="4.0",
        source_url="https://example.org/photos/ada-1",
    )
    assert entry.creator == "Ada Lovelace"
    assert entry.license_version == "4.0"
    payload = entry.model_dump()
    assert payload["creator"] == "Ada Lovelace"
    assert payload["license_version"] == "4.0"

    defaults = AssetEntry(
        asset_id="local1",
        stage="broll",
        kind="image",
        path="/tmp/local.jpg",
        start_sec=0.0,
        end_sec=1.0,
        duration_sec=1.0,
    )
    assert defaults.creator == ""
    assert defaults.license_version == ""
    assert defaults.source_url == ""

    for bad_url in (
        "https://flickr.com/photos/123...",
        "https://example.org/a b",
        "ftp://example.org/file",
        "example.org/no-scheme",
    ):
        with pytest.raises(ValidationError):
            AssetEntry(
                asset_id="bad1",
                stage="broll",
                kind="image",
                path="/tmp/bad.jpg",
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                source_url=bad_url,
            )
        with pytest.raises(ValidationError):
            ReviewItem(
                asset_id="bad1",
                kind="image",
                local_path="/tmp/bad.jpg",
                start_sec=0.0,
                end_sec=1.0,
                source_url=bad_url,
            )

    review = ReviewItem(
        asset_id="photo1",
        kind="image",
        local_path="/tmp/photo.jpg",
        start_sec=0.0,
        end_sec=1.0,
        creator="Ada Lovelace",
        license="CC-BY",
        license_version="4.0",
        source_url="https://example.org/photos/ada-1",
    )
    assert review.creator == "Ada Lovelace"
    assert review.license_version == "4.0"


def test_map_edited_window_to_source_multi_cut(tmp_path: Path) -> None:
    base = _multi_cut_base(tmp_path)

    segments = map_edited_window_to_source(base, 1.0, 3.0)
    assert len(segments) == 2
    assert segments[0]["edited_start_sec"] == pytest.approx(1.0)
    assert segments[0]["edited_end_sec"] == pytest.approx(2.0)
    assert segments[0]["source_start_sec"] == pytest.approx(1.5)
    assert segments[0]["source_end_sec"] == pytest.approx(2.5)
    assert segments[1]["edited_start_sec"] == pytest.approx(2.0)
    assert segments[1]["edited_end_sec"] == pytest.approx(3.0)
    assert segments[1]["source_start_sec"] == pytest.approx(3.5)
    assert segments[1]["source_end_sec"] == pytest.approx(4.5)
    assert sum(s["duration_sec"] for s in segments) == pytest.approx(2.0)

    tail = map_edited_window_to_source(base, 3.0, 10.0)
    assert len(tail) == 1
    assert tail[0]["source_start_sec"] == pytest.approx(4.5)
    assert tail[0]["source_end_sec"] == pytest.approx(5.5)
    assert tail[0]["duration_sec"] == pytest.approx(1.0)

    head = map_edited_window_to_source(base, 0.0, 0.5)
    assert head[0]["source_start_sec"] == pytest.approx(0.5)
    assert head[0]["source_end_sec"] == pytest.approx(1.0)

    assert map_edited_window_to_source(base, 10.0, 11.0) == []
    with pytest.raises(ValueError):
        map_edited_window_to_source(base, 2.0, 2.0)
    with pytest.raises(ValueError):
        map_edited_window_to_source(base, -1.0, 1.0)


def test_stage_and_final_path_helpers(tmp_path: Path) -> None:
    assert canonical_final_kdenlive_path(tmp_path, "video") == (
        tmp_path / "video_final.kdenlive"
    )
    assert stage_kdenlive_path(tmp_path, "video", "cut") == (
        tmp_path / "stages" / "video_cut.kdenlive"
    )
    assert stage_kdenlive_path(tmp_path, "video", "motion") == (
        tmp_path / "stages" / "video_motion.kdenlive"
    )


def _ass_file(tmp_path: Path) -> Path:
    path = tmp_path / "captions.ass"
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Default",
                "",
                "[Events]",
                (
                    "Format: Layer, Start, End, Style, Name, MarginL, "
                    "MarginR, MarginV, Effect, Text"
                ),
                "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Oi",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _project(
    tmp_path: Path,
    *,
    with_audio: bool = True,
) -> tuple[Path, Path, Path]:
    base = _multi_cut_base(tmp_path)
    source = Path(base.source_video)
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)

    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"broll video")
    music_file = tmp_path / "music.wav"
    music_file.write_bytes(b"music wav")
    ass = _ass_file(tmp_path)

    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)

    broll = StageManifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=20,
                creator="Ada Lovelace",
                license="CC-BY",
                license_version="4.0",
                provider="openverse",
                source_url="https://example.org/photos/ada-1",
                meta={
                    "width": 1280,
                    "height": 720,
                    "fps_num": 30,
                    "fps_den": 1,
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "frame_offset": 30,
                            "x": 100,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        },
                    ],
                },
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    broll_path = manifests_dir / "broll.json"
    write_json_atomic(broll_path, broll)

    captions = StageManifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=40,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    captions_path = manifests_dir / "captions.json"
    write_json_atomic(captions_path, captions)

    manifests: dict[str, str] = {
        "broll": str(broll_path),
        "captions": str(captions_path),
    }
    if with_audio:
        audio = StageManifest(
            stage="audio",
            base_video=str(source),
            assets=[
                AssetEntry(
                    asset_id="music",
                    stage="audio",
                    kind="music",
                    path=str(music_file),
                    start_sec=0.0,
                    end_sec=2.0,
                    duration_sec=2.0,
                    meta={"asset_duration_frames": 60},
                )
            ],
            created_at_utc="2026-12-10T00:00:00Z",
            meta={
                "measured_lufs": -16.2,
                "true_peak_dbtp": -1.8,
                "effective_lufs": -16.1,
                "target_reached": True,
            },
        )
        audio_path = manifests_dir / "audio.json"
        write_json_atomic(audio_path, audio)
        manifests["audio"] = str(audio_path)

    job = JobState(
        job_id="job-phase5",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_timeline_path=str(base_path),
        completed_stages=["cut", "broll", "captions"],
        manifests=manifests,
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)

    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    kdenlive = canonical_final_kdenlive_path(out_dir, "video")
    compile_envelope_kdenlive(job_path, kdenlive)
    return kdenlive, job_path, out_dir


def test_validate_final_project_pass_and_credits(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["kdenlive_ok"] is True
    assert result["internal_added_user_filters"] == 0
    assert result["internal_added_ok"] is True
    assert result["files_ok"] is True
    assert result["missing_files"] == []
    assert result["mp4_count"] == 0
    assert result["audio_check"] == "present"
    assert result["audio"]["measured_lufs"] == pytest.approx(-16.2)
    assert result["audio"]["true_peak_dbtp"] == pytest.approx(-1.8)
    assert result["audio"]["effective_lufs"] == pytest.approx(-16.1)
    assert result["audio"]["target_reached"] is True
    assert result["attributions_complete"] is True

    credits = out_dir / "CREDITS.md"
    assert credits.is_file()
    credits_text = credits.read_text(encoding="utf-8")
    assert "Ada Lovelace" in credits_text
    assert "CC-BY" in credits_text
    assert "4.0" in credits_text
    assert "https://example.org/photos/ada-1" in credits_text
    assert result["credits_path"] == str(credits)

    report = out_dir / "final_validation_report.json"
    assert report.is_file()
    report_payload = json.loads(report.read_text(encoding="utf-8"))
    assert report_payload["ok"] is True
    assert report_payload["kdenlive_path"] == str(kdenlive.resolve())


def test_validate_final_project_without_audio_manifest(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path, with_audio=False)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["audio_check"] == "not_applicable"
    assert result["audio"]["measured_lufs"] is None
    assert result["audio"]["target_reached"] is None


def test_validate_final_project_fails_on_stray_mp4(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    stray = out_dir / "rendered.mp4"
    stray.write_bytes(b"stray render")

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is False
    assert result["mp4_ok"] is False
    assert result["mp4_count"] >= 1
    assert "rendered.mp4" in result["mp4_files"]


def test_validate_final_project_fails_on_internal_added(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    tree = ET.parse(kdenlive)
    root = tree.getroot()
    injected = False
    for element in root.iter("filter"):
        service_prop = element.find("property[@name='mlt_service']")
        service = (
            service_prop.text
            if service_prop is not None and service_prop.text
            else ""
        )
        disable_prop = element.find("property[@name='disable']")
        disabled = (
            disable_prop is not None and disable_prop.text == "1"
        )
        if (
            service in {"qtblend", "volume", "crop", "fadein", "fadeout"}
            and not disabled
        ):
            prop = ET.SubElement(element, "property")
            prop.set("name", "internal_added")
            prop.text = "237"
            injected = True
            break
    assert injected
    tree.write(kdenlive, encoding="utf-8", xml_declaration=True)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is False
    assert result["kdenlive_ok"] is True
    assert result["internal_added_user_filters"] >= 1
    assert result["internal_added_ok"] is False


def test_validate_final_project_fails_on_missing_file(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    (tmp_path / "broll.mp4").unlink()

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is False
    assert result["files_ok"] is False
    assert any(
        "broll.mp4" in missing for missing in result["missing_files"]
    )


def test_cli_validate_project_exit_codes(tmp_path: Path) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)

    ok_run = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "validate-project",
            str(kdenlive),
            "--job-state",
            str(job_path),
            "--output-dir",
            str(out_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert ok_run.returncode == 0, ok_run.stderr
    assert "DeprecationWarning" not in ok_run.stderr
    payload = json.loads(ok_run.stdout)
    assert payload["ok"] is True
    assert (out_dir / "CREDITS.md").is_file()

    (out_dir / "stray.mp4").write_bytes(b"stray")
    fail_run = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "validate-project",
            str(kdenlive),
            "--job-state",
            str(job_path),
            "--output-dir",
            str(out_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert fail_run.returncode == 1
    fail_payload = json.loads(fail_run.stdout)
    assert fail_payload["ok"] is False
    assert fail_payload["mp4_count"] >= 1


def test_public_phase5_api() -> None:
    assert vf_core.__version__ == "1.20.0"
    assert callable(vf_core.configure_clean_cli)
    assert callable(vf_core.map_edited_window_to_source)
    assert callable(vf_core.canonical_final_kdenlive_path)
    assert callable(vf_core.stage_kdenlive_path)
    assert callable(vf_core.validate_final_project)
    assert callable(vf_core.probe_webm_has_alpha)


def test_task_progress_and_timeout(tmp_path: Path) -> None:
    assert vf_core.compute_task_timeout(0) == 30.0
    assert vf_core.compute_task_timeout(100) == 130.0
    assert vf_core.compute_task_timeout(9999) == 300.0
    assert vf_core.compute_task_timeout(-5) == 30.0

    progress = vf_core.TaskProgress(tmp_path, "render", 10)
    progress.update(4, "metade")
    payload = json.loads(
        (tmp_path / "progress.json").read_text(encoding="utf-8")
    )
    assert payload["stage"] == "render"
    assert payload["current"] == 4
    assert payload["total"] == 10
    assert payload["percent"] == 40.0
    assert payload["message"] == "metade"
    assert "updated_at_utc" in payload
    assert payload["elapsed_sec"] >= 0

    progress.done()
    done_payload = json.loads(
        (tmp_path / "progress.json").read_text(encoding="utf-8")
    )
    assert done_payload["current"] == 10
    assert done_payload["percent"] == 100.0


def test_validator_exempts_pool_mp4s(tmp_path: Path) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    pool_dir = out_dir / "broll_pool"
    pool_dir.mkdir(parents=True)
    (pool_dir / "pool.mp4").write_bytes(b"pool")
    motion_assets = out_dir / "assets" / "motion"
    motion_assets.mkdir(parents=True)
    (motion_assets / "clip.mp4").write_bytes(b"motion")

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["mp4_count"] == 0


def test_attribution_required_only_for_by_licenses() -> None:
    def manifest_with(asset: dict[str, object]) -> list:
        return [
            (
                "broll",
                Path("/tmp/manifests/broll.json"),
                {"assets": [asset]},
            )
        ]

    _entries, incomplete = _collect_attributions(
        manifest_with(
            {
                "asset_id": "by_missing",
                "path": "/tmp/a.mp4",
                "creator": "",
                "license": "CC-BY",
                "provider": "openverse",
            }
        )
    )
    assert incomplete == ["by_missing"]

    _entries, incomplete_local = _collect_attributions(
        manifest_with(
            {
                "asset_id": "local_by",
                "path": "/tmp/a.mp4",
                "creator": "",
                "license": "CC-BY",
                "provider": "local",
            }
        )
    )
    assert incomplete_local == []

    _entries, incomplete_cc0 = _collect_attributions(
        manifest_with(
            {
                "asset_id": "cc0_asset",
                "path": "/tmp/a.mp4",
                "creator": "",
                "license": "CC0",
                "provider": "openverse",
            }
        )
    )
    assert incomplete_cc0 == []


def test_credits_dedupes_identical_lines() -> None:
    entry = {
        "asset_id": "one",
        "stage": "broll",
        "path": "/tmp/shared.mp4",
        "creator": "Ada Lovelace",
        "license": "CC-BY",
        "license_version": "4.0",
        "provider": "openverse",
        "source_url": "https://example.test/shared",
    }
    markdown = _credits_markdown(
        [entry, {**entry, "asset_id": "two"}],
        "video_final.kdenlive",
    )

    data_lines = [
        line for line in markdown.splitlines() if line.startswith("| `")
    ]
    assert len(data_lines) == 1


def test_review_html_drag_drop_and_overrides(tmp_path: Path) -> None:
    media_a = tmp_path / "a.png"
    media_a.write_bytes(b"png-a")
    media_b = tmp_path / "b.png"
    media_b.write_bytes(b"png-b")
    items = [
        ReviewItem(
            asset_id="asset_a",
            kind="image",
            local_path=str(media_a),
            start_sec=1.0,
            end_sec=3.0,
            spoken_context="frase falada do slot A",
            title="Asset A",
            creator="Ada Lovelace",
            license="CC-BY",
            license_version="4.0",
            provider="openverse",
            source_url="https://example.test/a",
            motion="zoom_in",
            slot_index=3,
        ),
        ReviewItem(
            asset_id="asset_b",
            kind="image",
            local_path=str(media_b),
            start_sec=5.0,
            end_sec=7.0,
            spoken_context="frase falada do slot B",
            title="Asset B",
            motion="pan_left",
        ),
    ]

    output = build_review_html(tmp_path, items)
    text = output.read_text(encoding="utf-8")

    assert 'draggable="true"' in text
    assert 'data-slot-index="3"' in text
    assert 'data-start-sec="1.0"' in text
    assert "frase falada do slot A" in text
    assert "Baixar review_overrides.json" in text
    assert "Copiar JSON" in text
    assert "dragstart" in text and "dragover" in text and "drop" in text
    assert "review_overrides.json" in text
    assert "motion-select" in text
    assert "00:01" in text and "00:03" in text


def test_validator_exempts_audio_pool_and_cache_mp4s(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    audio_pool = out_dir / "audio_pool"
    audio_pool.mkdir(parents=True)
    (audio_pool / "song.mp4").write_bytes(b"pool audio")
    cache_dir = out_dir / "cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "preview.mp4").write_bytes(b"cache preview")

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["mp4_count"] == 0
    assert result["video_track_roles"]["V1"] == "source"
    assert result["video_track_roles"]["V3"] == "graphics"


def test_validator_catalog_fallback_fills_creator(
    tmp_path: Path,
) -> None:
    (tmp_path / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/shared.mp4",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "provider": "openverse",
                    "source_url": "https://example.test/shared",
                }
            }
        ),
        encoding="utf-8",
    )
    catalogs = _load_catalogs([tmp_path])
    entries, incomplete = _collect_attributions(
        [
            (
                "broll",
                tmp_path / "manifests" / "broll.json",
                {
                    "assets": [
                        {
                            "asset_id": "no_creator",
                            "path": "/tmp/shared.mp4",
                            "creator": "",
                            "license": "CC-BY",
                            "provider": "openverse",
                        }
                    ]
                },
            )
        ],
        catalogs,
        [tmp_path],
    )
    assert entries[0]["creator"] == "Ada Lovelace"
    assert entries[0]["license_version"] == "4.0"
    assert incomplete == []


def test_probe_webm_has_alpha_real_opaque_and_missing(
    tmp_path: Path,
) -> None:
    ffmpeg = find_ffmpeg()
    alpha_webm = tmp_path / "alpha.webm"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:d=1:r=10",
            "-vf",
            "format=yuva420p,geq=r='255':g='0':b='0':a='128'",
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
            str(alpha_webm),
        ],
        timeout=120.0,
        stage="core_alpha_probe",
    )
    assert probe_webm_has_alpha(alpha_webm) is True

    opaque_webm = tmp_path / "opaque.webm"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=64x64:d=1:r=10",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuv420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(opaque_webm),
        ],
        timeout=120.0,
        stage="core_opaque_probe",
    )
    assert probe_webm_has_alpha(opaque_webm) is False
    assert probe_webm_has_alpha(tmp_path / "missing.webm") is False
    corrupt = tmp_path / "corrupt.webm"
    corrupt.write_bytes(b"not a webm")
    assert probe_webm_has_alpha(corrupt) is False


def test_qa_time_budget_adaptive() -> None:
    budget, per_frame = _qa_time_budget(8, 600.0, 0.0)
    assert budget == 190.0
    assert per_frame == 25.0
    budget_one, per_one = _qa_time_budget(1, 10.0, 0.0)
    assert budget_one == 120.0
    assert per_one == 120.0
    budget_explicit, per_explicit = _qa_time_budget(2, 2.0, 60.0)
    assert budget_explicit == 60.0
    assert per_explicit == 30.0


def test_qa_contact_sheet_portrait_cell_ratio(tmp_path: Path) -> None:
    frames: list[tuple[int, Path, str]] = []
    for index in range(2):
        path = tmp_path / f"portrait{index}.png"
        Image.new("RGB", (180, 320), (20, 40, 200)).save(path)
        frames.append((index * 15, path, "uniform"))
    sheet_path = _build_contact_sheet(
        frames, fps=30.0, output_dir=tmp_path
    )
    with Image.open(sheet_path) as sheet:
        width, height = sheet.size
    # 2 columns x 1 row of 480x853 cells + 28px label strip.
    assert (width, height) == (960, 881)


def test_qa_sheet_directed_samples_from_job(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip("melt not found")
    ffmpeg = find_ffmpeg()
    video = tmp_path / "directed.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=2:r=30",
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
            str(video),
        ],
        timeout=120.0,
        stage="core_qa_directed_video",
    )
    asset = KdenliveAsset(
        asset_id="base",
        path=str(video),
        kind="video",
        duration_frames=60,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="base",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
    )
    spec = KdenliveProjectSpec(
        profile=_profile(),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(
                name="V1", kind="video", clips=[clip]
            ),
            KdenliveTrackSpec(
                name="A1", kind="audio", clips=[clip]
            ),
        ],
    )
    project = tmp_path / "directed.kdenlive"
    from vf_core.kdenlive import compile_kdenlive_project

    compile_kdenlive_project(spec, project)
    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"broll")
    broll = StageManifest(
        stage="broll",
        base_video=str(video),
        assets=[
            AssetEntry(
                asset_id="directed_broll",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.5,
                end_sec=1.5,
                duration_sec=1.0,
                z_hint=10,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    broll_path = manifests_dir / "broll.json"
    write_json_atomic(broll_path, broll)
    motion = StageManifest(
        stage="motion",
        base_video=str(video),
        assets=[],
        created_at_utc="2026-12-10T00:00:00Z",
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 0.0,
                    "end_sec": 1.0,
                    "effect": "zoom_in",
                    "keyframes": [],
                }
            ]
        },
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    base = BaseTimeline(
        source_video=str(video),
        edited_duration_sec=2.0,
        profile=_profile(),
        assets=[asset.model_copy(deep=True)],
        tracks=[
            KdenliveTrackSpec(
                name="V1", kind="video", clips=[clip]
            ),
            KdenliveTrackSpec(
                name="A1", kind="audio", clips=[clip]
            ),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="qa-directed",
        project_dir=str(tmp_path),
        source_video=str(video),
        base_timeline_path=str(base_path),
        completed_stages=["cut", "broll", "motion"],
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "qa directed out",
        max_frames=6,
        timeout_sec=0.0,
        job_state_path=job_path,
    )
    assert result["ok"] is True, result
    assert result["per_frame_timeout_sec"] >= 25.0
    labels = result["labels"]
    assert any(str(label).startswith("broll:") for label in labels)
    assert any(str(label).startswith("camera_fx:") for label in labels)
    report_html = Path(result["qa_report_path"]).read_text(
        encoding="utf-8"
    )
    assert "broll:directed_broll" in report_html


def test_validator_catalog_lookup_normcase(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        os.path, "normcase", lambda value: str(value).lower()
    )
    (tmp_path / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/Shared.MP4",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                }
            }
        ),
        encoding="utf-8",
    )
    catalogs = _load_catalogs([tmp_path])
    hit = _catalog_lookup("/tmp/shared.mp4", catalogs, [tmp_path])
    assert hit is not None
    assert hit["creator"] == "Ada Lovelace"


def test_validator_single_xml_parse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import xml.etree.ElementTree as ET

    kdenlive, job_path, _out_dir = _project(tmp_path)
    original_parse = ET.parse
    calls = {"count": 0}

    def counting_parse(*args, **kwargs):
        calls["count"] += 1
        return original_parse(*args, **kwargs)

    monkeypatch.setattr(ET, "parse", counting_parse)
    result = validate_final_project(kdenlive, job_path)
    assert result["ok"] is True, result["errors"]
    assert calls["count"] == 1


def test_probe_webm_has_alpha_single_ffprobe_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.ffmpeg as ffmpeg_module

    ffmpeg = find_ffmpeg()
    alpha_webm = tmp_path / "alpha1pass.webm"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:d=1:r=10",
            "-vf",
            "format=yuva420p,geq=r='255':g='0':b='0':a='128'",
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
            str(alpha_webm),
        ],
        timeout=120.0,
        stage="core_alpha_onepass",
    )
    original = ffmpeg_module.run_ffmpeg_safe
    calls = {"ffprobe": 0}

    def counting_run(argv, **kwargs):
        if "ffprobe" in Path(str(argv[0])).name:
            calls["ffprobe"] += 1
        return original(argv, **kwargs)

    monkeypatch.setattr(
        ffmpeg_module, "run_ffmpeg_safe", counting_run
    )
    assert probe_webm_has_alpha(alpha_webm) is True
    assert calls["ffprobe"] == 1


def test_qa_sheet_parallel_order_and_timeout(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip("melt not found")
    ffmpeg = find_ffmpeg()
    video = tmp_path / "parallel.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=2:r=30",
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
            str(video),
        ],
        timeout=120.0,
        stage="core_qa_parallel_video",
    )
    asset = KdenliveAsset(
        asset_id="base",
        path=str(video),
        kind="video",
        duration_frames=60,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="base",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
    )
    spec = KdenliveProjectSpec(
        profile=_profile(),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
        ],
    )
    project = tmp_path / "parallel.kdenlive"
    from vf_core.kdenlive import compile_kdenlive_project

    compile_kdenlive_project(spec, project)

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "parallel out",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.0,
    )
    assert result["ok"] is True, result
    assert result["frames"] == sorted(result["frames"])
    assert result["frame_count"] == 4

    capped = generate_qa_contact_sheet(
        project,
        tmp_path / "parallel capped out",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.0,
        max_workers=2,
    )
    assert capped["ok"] is True, capped
    assert capped["frames"] == sorted(capped["frames"])
    assert capped["frame_count"] == 4
    assert capped["max_workers"] == 2

    timed_out = generate_qa_contact_sheet(
        project,
        tmp_path / "timeout out",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.001,
    )
    assert timed_out["ok"] is False
    assert timed_out["error_code"] == "qa_sheet_timeout"


def test_attribution_unknown_license_incomplete() -> None:
    def manifest_with(asset: dict[str, object]) -> list:
        return [
            (
                "broll",
                Path("/tmp/manifests/broll.json"),
                {"assets": [asset]},
            )
        ]

    for license_value in ("unknown", "", "UNKNOWN"):
        _entries, incomplete = _collect_attributions(
            manifest_with(
                {
                    "asset_id": "mystery",
                    "path": "/tmp/mystery.mp4",
                    "creator": "Someone",
                    "license": license_value,
                    "provider": "openverse",
                }
            )
        )
        assert incomplete == ["mystery"], license_value

    _entries, exempt = _collect_attributions(
        manifest_with(
            {
                "asset_id": "owned",
                "path": "/tmp/owned.mp4",
                "creator": "",
                "license": "unknown",
                "provider": "local",
            }
        )
    )
    assert exempt == []


def test_task_progress_dual_write_per_stage(tmp_path: Path) -> None:
    from vf_core.progress import TaskProgress

    progress = TaskProgress(tmp_path, "motion apply!", 4)
    progress.update(2, "halfway")
    default_payload = json.loads(
        (tmp_path / "progress.json").read_text(encoding="utf-8")
    )
    stage_payload = json.loads(
        (tmp_path / "progress_motion_apply.json").read_text(
            encoding="utf-8"
        )
    )
    assert default_payload == stage_payload
    assert stage_payload["current"] == 2
    assert stage_payload["stage"] == "motion apply!"
    other = TaskProgress(tmp_path, "broll_apply", 4)
    other.update(1, "first")
    assert json.loads(
        (tmp_path / "progress_motion_apply.json").read_text(
            encoding="utf-8"
        )
    )["current"] == 2
    assert json.loads(
        (tmp_path / "progress_broll_apply.json").read_text(
            encoding="utf-8"
        )
    )["current"] == 1


def test_review_html_anchor_covered_and_alternatives(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import ReviewItem
    from vf_core.review import build_review_html

    video = tmp_path / "clip.mp4"
    video.write_bytes(b"clip")
    alternative = tmp_path / "alt.mp4"
    alternative.write_bytes(b"alt")
    item = ReviewItem(
        asset_id="one",
        kind="video",
        local_path=str(video),
        start_sec=9.25,
        end_sec=13.25,
        spoken_context="hoje eu joguei xadrez com meu irmao",
        covered_text="joguei xadrez com",
        anchor_word="xadrez",
        anchor_word_sec=10.0,
        candidate_id="cand-1",
        motion="zoom_in",
        alternatives=[
            {
                "candidate_id": "cand-2",
                "local_path": str(alternative),
                "title": "Alternativa",
            }
        ],
    )
    document = build_review_html(tmp_path, [item]).read_text(
        encoding="utf-8"
    )
    assert '<mark class="anchor-word">xadrez</mark>' in document
    assert 'class="covered-text"' in document
    assert "alternative-picker" in document
    assert 'data-candidate-id="cand-1"' in document
    assert 'data-local-path="' in document
    assert "candidate_id: card.dataset.candidateId" in document
    assert "local_path: card.dataset.localPath" in document
    assert "[00:10]" in document

    unsafe = item.model_copy(
        update={
            "asset_id": "two",
            "spoken_context": "texto qualquer",
            "covered_text": "",
            "anchor_word": "<script>x</script>",
            "alternatives": [],
        }
    )
    unsafe_doc = build_review_html(
        tmp_path, [unsafe], output_name="unsafe.html"
    ).read_text(encoding="utf-8")
    assert "anchor-badge" in unsafe_doc
    assert "&lt;script&gt;x&lt;/script&gt;" in unsafe_doc
    assert "<script>x</script>" not in unsafe_doc
    assert 'class="alternative-picker"' not in unsafe_doc


def test_attribution_captions_ass_exempt_unknown() -> None:
    _entries, incomplete = _collect_attributions(
        [
            (
                "captions",
                Path("/tmp/manifests/captions.json"),
                {
                    "assets": [
                        {
                            "asset_id": "captions_ass",
                            "kind": "subtitle",
                            "path": "/tmp/captions.ass",
                            "creator": "",
                            "license": "unknown",
                            "provider": "vf-captions",
                        }
                    ]
                },
            )
        ]
    )
    assert incomplete == []
    # External unknown media still incomplete.
    _entries2, incomplete2 = _collect_attributions(
        [
            (
                "broll",
                Path("/tmp/manifests/broll.json"),
                {
                    "assets": [
                        {
                            "asset_id": "ext",
                            "kind": "video",
                            "path": "/tmp/ext.mp4",
                            "creator": "",
                            "license": "unknown",
                            "provider": "openverse",
                        }
                    ]
                },
            )
        ]
    )
    assert incomplete2 == ["ext"]


def test_validator_v4_only_at_z30(tmp_path: Path) -> None:
    import json as _json

    kdenlive, job_path, out_dir = _project(tmp_path)
    manifest_dir = Path(job_path).parent / "manifests"
    broll_manifest = manifest_dir / "broll.json"
    payload = _json.loads(broll_manifest.read_text(encoding="utf-8"))
    asset = dict(payload["assets"][0])
    asset["asset_id"] = "z28_clip"
    asset["z_hint"] = 28
    payload["assets"].append(asset)
    broll_manifest.write_text(
        _json.dumps(payload), encoding="utf-8"
    )
    result28 = validate_final_project(kdenlive, job_path)
    assert result28["video_track_roles"]["V4"] == "unused"
    asset["z_hint"] = 30
    payload["assets"][-1] = asset
    broll_manifest.write_text(
        _json.dumps(payload), encoding="utf-8"
    )
    result30 = validate_final_project(kdenlive, job_path)
    assert result30["video_track_roles"].get("V4") == (
        "presenter_matte"
    )


def test_validate_editorial_checks_detects_problems(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    manifests_dir = Path(job_path).parent / "manifests"
    # Opaque dummy webm (not a real VP9a file) as a motion graphic.
    opaque = tmp_path / "opaque.webm"
    opaque.write_bytes(b"not a real webm")
    presenter = tmp_path / "presenter.mp4"
    presenter.write_bytes(b"presenter")
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="gfx_opaque",
                stage="motion",
                kind="video",
                path=str(opaque),
                start_sec=0.5,
                end_sec=2.5,
                duration_sec=2.0,
                z_hint=20,
            ),
            AssetEntry(
                asset_id="presenter_fg",
                stage="motion",
                kind="video",
                path=str(presenter),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=30,
            ),
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    # Duplicate the broll source path under a second asset id.
    broll_payload = json.loads(
        (manifests_dir / "broll.json").read_text(encoding="utf-8")
    )
    duplicate = dict(broll_payload["assets"][0])
    duplicate["asset_id"] = "broll_clip_copy"
    broll_payload["assets"].append(duplicate)
    (manifests_dir / "broll.json").write_text(
        json.dumps(broll_payload), encoding="utf-8"
    )
    job_payload = json.loads(
        Path(job_path).read_text(encoding="utf-8-sig")
    )
    job_payload["manifests"]["motion"] = str(motion_path)
    Path(job_path).write_text(
        json.dumps(job_payload), encoding="utf-8"
    )

    result = validate_final_project(kdenlive, job_path)
    checks = result["editorial_checks"]
    assert checks["motion_alpha_ok"] is False
    assert "gfx_opaque" in checks["motion_missing_alpha"]
    assert "motion_webm_missing_alpha" in result["warnings"]
    assert checks["broll_duplicate_sources"]
    assert checks["broll_windows_total"] >= 1
    assert checks["broll_windows_with_video"] >= 1
    overlaps = checks["v3_v4_graphic_overlaps"]
    assert overlaps
    assert overlaps[0]["v3_asset_id"] == "gfx_opaque"
    assert overlaps[0]["v4_asset_id"] == "presenter_fg"

    strict = validate_final_project(
        kdenlive, job_path, strict_editorial=True
    )
    assert strict["ok"] is False


def test_validate_overlap_ignores_text_behind_presenter_pair(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    manifests_dir = job_path.parent / "manifests"
    sign = tmp_path / "tb01_sign.png"
    sign.write_bytes(b"sign")
    presenter = tmp_path / "tb01_presenter.mp4"
    presenter.write_bytes(b"presenter")
    graphic = tmp_path / "g01.png"
    graphic.write_bytes(b"graphic")
    other_presenter = tmp_path / "g02.mp4"
    other_presenter.write_bytes(b"other")
    motion = StageManifest(
        stage="motion",
        base_video=str(tmp_path / "source.mp4"),
        assets=[
            AssetEntry(
                asset_id="tb01",
                stage="motion",
                kind="video",
                path=str(sign),
                start_sec=0.2,
                end_sec=1.2,
                duration_sec=1.0,
                z_hint=20,
                meta={"kind": "text_behind", "text_behind": True},
            ),
            AssetEntry(
                asset_id="tb01_fg",
                stage="motion",
                kind="video",
                path=str(presenter),
                start_sec=0.2,
                end_sec=1.2,
                duration_sec=1.0,
                z_hint=30,
                meta={"text_behind_presenter": True},
            ),
            AssetEntry(
                asset_id="g01",
                stage="motion",
                kind="image",
                path=str(graphic),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=20,
            ),
            AssetEntry(
                asset_id="g02",
                stage="motion",
                kind="video",
                path=str(other_presenter),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=30,
            ),
        ],
        created_at_utc="2026-12-16T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    job_payload = json.loads(job_path.read_text(encoding="utf-8"))
    job_payload["manifests"]["motion"] = str(motion_path)
    job_path.write_text(json.dumps(job_payload), encoding="utf-8")

    result = validate_final_project(
        kdenlive, job_path, write_reports=False
    )
    overlaps = result["editorial_checks"]["v3_v4_graphic_overlaps"]
    assert overlaps
    pairs = {
        (item["v3_asset_id"], item["v4_asset_id"])
        for item in overlaps
    }
    assert ("tb01", "tb01_fg") not in pairs
    assert ("g01", "g02") in pairs
    assert pairs == {("g01", "g02")}


def test_validate_summary_missing_count_and_audio_loudness(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.validator import build_validation_summary

    kdenlive, job_path, out_dir = _project(tmp_path)
    audio_path = job_path.parent / "manifests" / "audio.json"
    audio_payload = json.loads(audio_path.read_text(encoding="utf-8"))
    audio_payload.setdefault("meta", {})["dialogue_mode_used"] = (
        "track_gain"
    )
    audio_path.write_text(json.dumps(audio_payload), encoding="utf-8")

    result = validate_final_project(kdenlive, job_path)
    assert result["missing_files_count"] == 0
    assert result["missing_files_count"] == len(result["missing_files"])
    assert result["audio_loudness"] == result["audio"]
    assert result["audio_loudness"]["dialogue_mode_used"] == "track_gain"
    assert set(result["audio_loudness"]) == {
        "measured_lufs",
        "effective_lufs",
        "true_peak_dbtp",
        "target_reached",
        "dialogue_mode_used",
    }
    report = json.loads(
        (out_dir / "final_validation_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert report["missing_files_count"] == 0
    assert report["audio_loudness"] == result["audio_loudness"]
    summary = build_validation_summary(result)
    assert summary["missing_files_count"] == 0
    assert summary["audio_loudness"] == report["audio_loudness"]

    assert (
        cli_main(
            [
                "validate-project",
                str(kdenlive),
                "--job-state",
                str(job_path),
                "--output-dir",
                str(out_dir),
                "--summary",
            ]
        )
        == 0
    )
    cli_summary = json.loads(capsys.readouterr().out)
    assert cli_summary["missing_files_count"] == 0
    assert cli_summary["audio_loudness"] == result["audio_loudness"]


def test_validate_v360_editorial_screen_windows_and_anchor_lead(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    manifests_dir = job_path.parent / "manifests"
    broll_path = manifests_dir / "broll.json"
    payload = json.loads(broll_path.read_text(encoding="utf-8"))
    payload["assets"][0].setdefault("meta", {})["anchor_lead_sec"] = 1.25
    broll_path.write_text(json.dumps(payload), encoding="utf-8")
    scene_path = job_path.parent / "scene_map.json"
    scene_path.write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 100.0,
                        "is_screen_recording": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    result = validate_final_project(
        kdenlive, job_path, write_reports=False
    )
    checks = result["editorial_checks"]
    assert "V4" in result["video_track_roles"]
    assert result["video_track_roles"]["V4"] in {
        "presenter_matte",
        "unused",
    }
    assert checks["broll_windows_total"] >= 1
    assert (
        checks["broll_windows_screen_skipped"]
        == checks["broll_windows_total"]
    )
    assert checks["broll_windows_eligible"] == 0
    assert "broll_clip" in checks["broll_anchor_lead_warnings"]

    scene_path.write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 0.2,
                        "is_screen_recording": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    partial = validate_final_project(
        kdenlive, job_path, write_reports=False
    )
    partial_checks = partial["editorial_checks"]
    assert partial_checks["broll_windows_screen_skipped"] == 0
    assert (
        partial_checks["broll_windows_eligible"]
        == partial_checks["broll_windows_total"]
    )


def test_directed_samples_include_all_motion_assets(
    tmp_path: Path,
) -> None:
    from vf_core.qa_sheet import _directed_samples

    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    motion_assets = []
    for index in range(7):
        asset = AssetEntry(
            asset_id=f"gfx_{index}",
            stage="motion",
            kind="video",
            path=f"/tmp/gfx{index}.webm",
            start_sec=float(index * 10),
            end_sec=float(index * 10 + 4),
            duration_sec=4.0,
            z_hint=20,
            meta={"template": "kpi_counter"},
        )
        motion_assets.append(asset.model_dump(mode="json"))
    motion_path = manifests_dir / "motion.json"
    motion_path.write_text(
        json.dumps(
            {
                "stage": "motion",
                "base_video": "/tmp/source.mp4",
                "assets": motion_assets,
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    broll_path = manifests_dir / "broll.json"
    broll_path.write_text(
        json.dumps(
            {
                "stage": "broll",
                "base_video": "/tmp/source.mp4",
                "assets": [
                    AssetEntry(
                        asset_id="b1",
                        stage="broll",
                        kind="video",
                        path="/tmp/b.mp4",
                        start_sec=5.0,
                        end_sec=8.0,
                        duration_sec=3.0,
                        z_hint=10,
                    ).model_dump(mode="json")
                ],
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "qa-motion",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {
                    "motion": str(motion_path),
                    "broll": str(broll_path),
                },
            }
        ),
        encoding="utf-8",
    )
    samples = _directed_samples(
        job_path, total_frames=30 * 90, fps=30.0, max_frames=8
    )
    labels = [label for _frame, label in samples]
    for index in range(7):
        assert any(
            label.startswith(f"gfx_{index} @") for label in labels
        ), labels
    assert any(label.startswith("broll:") for label in labels)


def test_directed_samples_include_caption_styles(
    tmp_path: Path,
) -> None:
    from vf_core.qa_sheet import _directed_samples

    ass_path = tmp_path / "captions.ass"
    ass_path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Events]",
                "Dialogue: 0,0:00:01.00,0:00:03.00,"
                "editorial_gold_pequena,,0,0,0,,pequena",
                "Dialogue: 0,0:00:10.00,0:00:12.00,"
                "editorial_gold_media,,0,0,0,,media",
                "Dialogue: 0,0:00:20.00,0:00:22.00,"
                "editorial_gold_grande,,0,0,0,,grande",
                "",
            ]
        ),
        encoding="utf-8",
    )
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    captions_path = manifests_dir / "captions.json"
    captions_path.write_text(
        json.dumps(
            {
                "stage": "captions",
                "base_video": "/tmp/source.mp4",
                "assets": [
                    {
                        "asset_id": "captions_ass",
                        "stage": "captions",
                        "kind": "subtitle",
                        "path": str(ass_path),
                        "start_sec": 0.0,
                        "end_sec": 30.0,
                        "duration_sec": 30.0,
                    }
                ],
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "qa-captions",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {"captions": str(captions_path)},
            }
        ),
        encoding="utf-8",
    )
    samples = _directed_samples(
        job_path, total_frames=30 * 90, fps=30.0, max_frames=8
    )
    labels = [label for _frame, label in samples]
    for suffix in ("pequena", "media", "grande"):
        assert any(
            label.startswith("caption ") and suffix in label
            for label in labels
        ), labels
    assert len(samples) <= 24


def test_validate_cross_stage_duplicate_sources(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    manifests_dir = Path(job_path).parent / "manifests"
    broll_payload = json.loads(
        (manifests_dir / "broll.json").read_text(encoding="utf-8")
    )
    shared_path = broll_payload["assets"][0]["path"]
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="shared_gfx",
                stage="motion",
                kind="image",
                path=shared_path,
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=20,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    job_payload = json.loads(
        Path(job_path).read_text(encoding="utf-8-sig")
    )
    job_payload["manifests"]["motion"] = str(motion_path)
    Path(job_path).write_text(
        json.dumps(job_payload), encoding="utf-8"
    )
    result = validate_final_project(kdenlive, job_path)
    checks = result["editorial_checks"]
    assert checks["cross_stage_duplicate_sources"]
    assert "cross_stage_duplicate_source" in result["warnings"]


def test_validator_dark_channel_black_gaps(tmp_path: Path) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    job_payload = json.loads(job_path.read_text(encoding="utf-8"))
    job_payload["hide_v1"] = True
    job_path.write_text(
        json.dumps(job_payload), encoding="utf-8"
    )
    result = validate_final_project(kdenlive, job_path)
    checks = result["editorial_checks"]
    assert checks["dark_channel_coverage_pct"] < 99.0
    assert checks["dark_channel_black_gaps"] >= 1
    assert "dark_channel_black_gaps" in result["warnings"]


def test_validator_detects_short_double_crop(tmp_path: Path) -> None:
    kdenlive = tmp_path / "double.kdenlive"
    kdenlive.write_text(
        "\n".join(
            [
                '<mlt><profile width="1080" height="1920"/>',
                '<playlist id="playlist0">',
                '<entry producer="chain0">',
                '<filter id="filter0">'
                '<property name="mlt_service">qtblend</property>'
                '<property name="rect">'
                "00:00:00.000=-1571 0 3413 1920 1.000000"
                "</property></filter>",
                '<filter id="filter1">'
                '<property name="mlt_service">qtblend</property>'
                '<property name="rect">'
                "00:00:00.000=0 0 1080 1920 1.000000"
                "</property></filter>",
                "</entry></playlist></mlt>",
            ]
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "double-crop",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    result = validate_final_project(
        kdenlive, job_path, write_reports=False
    )
    assert (
        result["editorial_checks"]["short_double_crop_detected"]
        is True
    )
    assert result["ok"] is False


def test_timeline_occupancy_loads_v1_camera_fx(
    tmp_path: Path,
) -> None:
    from vf_core.timeline_occupancy import load_timeline_occupancy

    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    motion_path = manifests_dir / "motion.json"
    motion_path.write_text(
        json.dumps(
            {
                "stage": "motion",
                "base_video": "/tmp/source.mp4",
                "assets": [],
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {
                    "v1_camera_fx": [
                        {"start_sec": 5.0, "end_sec": 9.0}
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "occ-fx",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {"motion": str(motion_path)},
            }
        ),
        encoding="utf-8",
    )
    occupancy = load_timeline_occupancy(job_path)
    assert occupancy.intervals(tracks=["v1_camera_fx"]) == [
        (5.0, 9.0)
    ]


def test_validate_final_project_writes_reports_in_dados(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    payload = json.loads(job_path.read_text(encoding="utf-8"))
    payload["layout_version"] = 2
    job_path.write_text(
        json.dumps(payload), encoding="utf-8"
    )
    (out_dir / "_dados").mkdir(exist_ok=True)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    reports_dir = out_dir / "_dados" / "relatorios"
    assert (reports_dir / "CREDITS.md").is_file()
    assert (reports_dir / "final_validation_report.json").is_file()
    assert result["credits_path"] == str(reports_dir / "CREDITS.md")
    assert result["report_path"] == str(
        reports_dir / "final_validation_report.json"
    )
    assert not (out_dir / "CREDITS.md").exists()
    assert not (out_dir / "final_validation_report.json").exists()


def test_qa_contact_sheet_writes_in_dados_relatórios(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    kdenlive, job_path, out_dir = _project(project_dir)
    (out_dir / "_dados").mkdir(exist_ok=True)

    result = generate_qa_contact_sheet(
        kdenlive,
        out_dir,
        max_frames=2,
        job_state_path=job_path,
    )

    assert result["ok"] is True, result
    reports_dir = (out_dir / "_dados" / "relatorios").resolve()
    assert Path(result["qa_sheet_path"]) == (
        reports_dir / "qa_contact_sheet.png"
    )
    assert Path(result["qa_report_path"]) == (
        reports_dir / "qa_report.html"
    )
    assert (reports_dir / "qa_contact_sheet.png").is_file()
    assert (reports_dir / "qa_report.html").is_file()
    assert not (out_dir / "qa_contact_sheet.png").exists()


def test_timeline_occupancy_layout2_relative_paths(
    tmp_path: Path,
) -> None:
    from vf_core.timeline_occupancy import load_timeline_occupancy

    root = tmp_path / "proj"
    state_dir = root / "_dados" / "state"
    manifests_dir = root / "_dados" / "manifests"
    state_dir.mkdir(parents=True)
    manifests_dir.mkdir(parents=True)
    clip = root / "_dados" / "assets" / "broll" / "clip.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"clip")
    manifest = StageManifest(
        stage="broll",
        base_video=str(root / "source.mp4"),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(clip),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=10,
            )
        ],
        created_at_utc="2026-12-13T00:00:00Z",
    )
    write_json_atomic(manifests_dir / "broll.json", manifest)
    (state_dir / "scene_map.json").write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 5.0,
                        "end_sec": 7.0,
                        "is_screen_recording": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    job = JobState(
        job_id="layout2-job",
        project_dir=str(root),
        source_video=str(root / "source.mp4"),
        layout_version=2,
        manifests={"broll": "_dados/manifests/broll.json"},
        scene_map_path="_dados/state/scene_map.json",
    )
    write_json_atomic(state_dir / "layout2_job_state.json", job)

    occupancy = load_timeline_occupancy(job)

    assert occupancy.is_blocked(1.5, 2.5, tracks=["V2"])
    assert occupancy.is_blocked(
        5.5, 6.5, tracks=["screen_recording"]
    )
    assert not occupancy.is_blocked(3.5, 4.5, tracks=["V2"])


def _framing_job(tmp_path: Path) -> Path:
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "framing-job",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "base_timeline_path": str(tmp_path / "base.json"),
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "base.json").write_text(
        json.dumps(
            {
                "assets": [
                    {
                        "path": "/tmp/source.mp4",
                        "width": 1920,
                        "height": 1080,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return job_path


def test_validator_detects_short_letterbox_crop(tmp_path: Path) -> None:
    kdenlive = tmp_path / "letterbox.kdenlive"
    kdenlive.write_text(
        "\n".join(
            [
                '<mlt><profile width="1080" height="1920"/>',
                '<chain id="chain0">'
                '<property name="resource">/tmp/source.mp4</property>'
                "</chain>",
                '<playlist id="playlist0">',
                '<entry producer="chain0">',
                '<filter id="filter0">'
                '<property name="mlt_service">avfilter.crop</property>'
                "</filter>",
                "</entry></playlist></mlt>",
            ]
        ),
        encoding="utf-8",
    )
    result = validate_final_project(
        kdenlive, _framing_job(tmp_path), write_reports=False
    )
    assert (
        result["editorial_checks"]["short_letterbox_crop_detected"]
        is True
    )
    assert "short_letterbox_crop_detected" in result["errors"]


def test_validator_split_screen_presenter_not_flagged(
    tmp_path: Path,
) -> None:
    kdenlive = tmp_path / "split.kdenlive"
    kdenlive.write_text(
        "\n".join(
            [
                '<mlt><profile width="1080" height="1920"/>',
                '<chain id="chain0">'
                '<property name="resource">/tmp/source.mp4</property>'
                "</chain>",
                '<playlist id="playlist0">',
                '<entry producer="chain0">',
                '<filter id="filter0">'
                '<property name="mlt_service">avfilter.crop</property>'
                "</filter>",
                '<filter id="filter1">'
                '<property name="mlt_service">qtblend</property>'
                '<property name="rect">'
                "00:00:00.000=0 0 1080 960 1.000000"
                "</property></filter>",
                "</entry></playlist></mlt>",
            ]
        ),
        encoding="utf-8",
    )
    result = validate_final_project(
        kdenlive, _framing_job(tmp_path), write_reports=False
    )
    assert (
        result["editorial_checks"]["short_letterbox_crop_detected"]
        is False
    )
    assert (
        result["editorial_checks"]["short_double_crop_detected"]
        is False
    )


def test_validate_dark_channel_gate_is_blocking(tmp_path: Path) -> None:
    _kdenlive, job_path, _out_dir = _project(tmp_path)
    payload = json.loads(job_path.read_text(encoding="utf-8"))
    payload["hide_v1"] = True
    job_path.write_text(json.dumps(payload), encoding="utf-8")

    result = validate_final_project(
        _kdenlive, job_path, write_reports=False
    )

    assert result["editorial_checks"]["dark_channel_black_gaps"] > 0
    assert "dark_channel_incomplete_coverage" in result["errors"]
    assert result["ok"] is False


def test_qa_sheet_min_frames_complements_directed_samples(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip("melt is required for the QA sheet test")
    kdenlive, job_path, out_dir = _project(tmp_path)
    payload = json.loads(job_path.read_text(encoding="utf-8"))
    payload["manifests"] = {
        "captions": payload["manifests"]["captions"]
    }
    job_path.write_text(json.dumps(payload), encoding="utf-8")

    result = generate_qa_contact_sheet(
        kdenlive,
        out_dir / "qa-min",
        max_frames=8,
        job_state_path=job_path,
    )

    assert result["ok"] is True, result
    assert result["frame_count"] >= 6


def test_cli_qa_sheet_output_dir_defaults_to_project_parent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core import cli as cli_module

    project_dir = tmp_path / "short_01"
    project_dir.mkdir()
    project = project_dir / "short_01.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")
    calls: list[tuple[Path, Path]] = []

    def fake_generate(kdenlive: Path, output_dir: Path, **kwargs):
        calls.append((Path(kdenlive), Path(output_dir)))
        return {"ok": True, "qa_sheet_path": str(output_dir)}

    monkeypatch.setattr(
        cli_module, "generate_qa_contact_sheet", fake_generate
    )
    assert cli_module.main(["qa-sheet", str(project)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is True
    assert calls == [(project, project_dir.resolve())]

    calls.clear()
    assert cli_module.main(
        [
            "qa-sheet",
            str(project),
            "--output-dir",
            str(tmp_path / "custom-qa"),
        ]
    ) == 0
    assert calls[-1][1] == tmp_path / "custom-qa"
````

## File: vf-core/tests/test_core_phase6_themes_env_workspace.py
````python
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from pydantic import ValidationError

import vf_core
from vf_core.env import (
    mask_secret,
    resolve_workspace_env_path,
    upsert_env_key,
)
from vf_core.themes import (
    _BUILTIN_THEMES,
    BrandTheme,
    _load_theme_file,
    hex_to_ass_color,
    list_brand_themes,
    load_brand_theme,
)
from vf_core.workspace import (
    SearchCache,
    build_project_dashboard_html,
    clean_project_cache,
)

ROOT = Path(__file__).resolve().parents[1]


def test_brand_theme_presets_and_validation() -> None:
    names = {theme.name for theme in list_brand_themes()}
    assert names == {"default", "bernardes_ai", "canal_principal"}
    default = load_brand_theme()
    assert default.accent_color == "#38BDF8"
    assert default.caption_active_hex == "#FACC15"
    bernardes = load_brand_theme("bernardes_ai")
    assert bernardes.accent_color == "#38BDF8"
    assert bernardes.caption_active_hex == "#22D3EE"
    canal = load_brand_theme("canal_principal")
    assert canal.accent_color == "#F59E0B"
    assert canal.caption_active_hex == "#EC4899"
    with pytest.raises(ValueError, match="unknown_brand_theme"):
        load_brand_theme("nao_existe")
    with pytest.raises(ValidationError):
        BrandTheme(
            name="bad",
            accent_color="red",
            secondary_color="#FFFFFF",
        )


def test_hex_to_ass_color_bgr_and_invalid() -> None:
    assert hex_to_ass_color("#112233") == "&H00332211"
    assert hex_to_ass_color("#38BDF8") == "&H00F8BD38"
    with pytest.raises(ValueError, match="invalid_hex_color"):
        hex_to_ass_color("#ZZZZZZ")
    with pytest.raises(ValueError, match="invalid_hex_color"):
        hex_to_ass_color("112233")


def test_load_brand_theme_precedence(tmp_path: Path) -> None:
    custom = tmp_path / "custom.json"
    custom.write_text(
        json.dumps(
            {
                "name": "custom",
                "accent_color": "#112233",
                "secondary_color": "#445566",
                "caption_active_hex": "#AABBCC",
            }
        ),
        encoding="utf-8",
    )
    theme = load_brand_theme(theme_path=custom)
    assert theme.name == "custom"
    assert theme.accent_color == "#112233"

    local_dir = tmp_path / "project"
    local_dir.mkdir()
    (local_dir / "brand_theme.json").write_text(
        json.dumps(
            {
                "name": "local",
                "accent_color": "#000000",
                "secondary_color": "#111111",
            }
        ),
        encoding="utf-8",
    )
    local = load_brand_theme("bernardes_ai", search_from=local_dir)
    assert local.name == "local"
    # Explicit path beats the local brand_theme.json.
    explicit = load_brand_theme(
        "bernardes_ai", theme_path=custom, search_from=local_dir
    )
    assert explicit.name == "custom"


def test_mask_secret_shapes() -> None:
    assert mask_secret("") == ""
    assert mask_secret("short") == "****"
    assert mask_secret("12345678") == "****"
    assert mask_secret("abcdefghij") == "abcd...ghij"


def test_upsert_env_key_preserves_comments_and_order(
    tmp_path: Path,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "# segredos\nKEY_ONE=old\n\nKEY_TWO=keep-me\n",
        encoding="utf-8",
    )
    upsert_env_key(env_path, "KEY_ONE", "new-value")
    text = env_path.read_text(encoding="utf-8")
    assert "# segredos" in text
    assert "KEY_ONE=new-value" in text
    assert "KEY_TWO=keep-me" in text
    assert text.index("KEY_ONE") < text.index("KEY_TWO")

    upsert_env_key(env_path, "KEY_THREE", "appended")
    text = env_path.read_text(encoding="utf-8")
    assert "KEY_THREE=appended" in text

    upsert_env_key(env_path, "KEY_TWO", "")
    text = env_path.read_text(encoding="utf-8")
    assert "KEY_TWO=\n" in text

    with pytest.raises(ValueError, match="invalid_env_value"):
        upsert_env_key(env_path, "KEY_ONE", "bad\nvalue")
    with pytest.raises(ValueError, match="invalid_env_key"):
        upsert_env_key(env_path, "BAD-KEY", "value")


def test_resolve_workspace_env_path_prefers_existing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    assert resolve_workspace_env_path() == (tmp_path / ".env").resolve()


def test_search_cache_hit_expiry_and_corruption(
    tmp_path: Path,
) -> None:
    cache = SearchCache(tmp_path / "cache", ttl_sec=60.0)
    assert cache.get("broll", "ocean") is None
    cache.set("broll", "ocean", [{"candidate_id": "x"}])
    assert cache.get("broll", "ocean") == [{"candidate_id": "x"}]

    payload = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    payload["entries"]["broll:ocean"]["saved_at"] = (
        time.time() - 7200
    )
    cache.cache_path.write_text(
        json.dumps(payload), encoding="utf-8"
    )
    assert cache.get("broll", "ocean") is None

    cache.cache_path.write_text("not json", encoding="utf-8")
    assert cache.get("broll", "ocean") is None
    fresh = SearchCache(tmp_path / "cache", ttl_sec=60.0)
    fresh.set("broll", "city", [{"candidate_id": "y"}])
    assert fresh.get("broll", "city") == [{"candidate_id": "y"}]


def test_dashboard_html_lists_artifacts(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "video_final.kdenlive").write_text("<x/>", encoding="utf-8")
    (out / "CREDITS.md").write_text("# creditos", encoding="utf-8")
    (out / "review.html").write_text("<html/>", encoding="utf-8")
    (out / "final_validation_report.json").write_text(
        "{}", encoding="utf-8"
    )
    (out / "motion_apply_result.json").write_text(
        "{}", encoding="utf-8"
    )
    short = out / "short_01"
    short.mkdir()
    (short / "short_01.kdenlive").write_text("<x/>", encoding="utf-8")
    (short / "qa_contact_sheet.png").write_bytes(b"png")
    (out / "qa_contact_sheet.png").write_bytes(b"png")
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "source_video": "/tmp/source<script>.mp4",
                "completed_stages": ["cut", "broll"],
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )

    path = build_project_dashboard_html(out, job_state_path=job_path)

    assert path == out / "dashboard.html"
    html_text = path.read_text(encoding="utf-8")
    assert "video_final.kdenlive" in html_text
    assert "CREDITS.md" in html_text
    assert "review.html" in html_text
    assert "short_01" in html_text
    assert "qa_contact_sheet.png" in html_text
    assert "<script>" not in html_text
    assert "http://" not in html_text and "https://" not in html_text


def test_clean_project_cache_dry_run_and_real(tmp_path: Path) -> None:
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    (pool / "used.mp4").write_bytes(b"used")
    (pool / "unused.mp4").write_bytes(b"unused")
    (pool / "broll_catalog.json").write_text("{}", encoding="utf-8")
    (out / ".leftover.tmp").write_bytes(b"tmp")
    (manifests / "broll.json").write_text(
        json.dumps(
            {
                "assets": [
                    {"path": str((pool / "used.mp4").resolve())}
                ]
            }
        ),
        encoding="utf-8",
    )

    dry = clean_project_cache(out, dry_run=True)
    assert dry["dry_run"] is True
    assert (pool / "unused.mp4").is_file()
    assert "broll_pool/unused.mp4" in dry["removed"]

    clean_project_cache(out)
    assert not (pool / "unused.mp4").exists()
    assert not (out / ".leftover.tmp").exists()
    assert (pool / "used.mp4").is_file()
    assert (pool / "broll_catalog.json").is_file()

    with pytest.raises(FileNotFoundError, match="manifests_not_found"):
        clean_project_cache(tmp_path / "no manifests")


def test_cli_themes_dashboard_clean_cache(tmp_path: Path) -> None:
    out = tmp_path / "cli out"
    out.mkdir()
    themes = subprocess.run(
        ["uv", "run", "vf-core", "themes"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert themes.returncode == 0, themes.stderr
    payload = json.loads(themes.stdout)
    assert payload["ok"] is True
    assert payload["count"] == 3

    dashboard = subprocess.run(
        ["uv", "run", "vf-core", "dashboard", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert dashboard.returncode == 0, dashboard.stderr
    assert (out / "dashboard.html").is_file()

    clean = subprocess.run(
        ["uv", "run", "vf-core", "clean-cache", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert clean.returncode == 1
    clean_payload = json.loads(clean.stdout)
    assert clean_payload["ok"] is False
    assert clean_payload["error_code"] == "manifests_not_found"
    assert vf_core.__version__ == "1.20.0"


def test_clean_project_cache_normcase_varied_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Simulate Windows semantics on POSIX: normcase folds case.
    monkeypatch.setattr(
        os.path, "normcase", lambda value: str(value).lower()
    )
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    used = pool / "Used.MP4"
    used.write_bytes(b"used")
    (pool / "unused.mp4").write_bytes(b"unused")
    (manifests / "broll.json").write_text(
        json.dumps(
            {
                "assets": [
                    {"path": str((pool / "used.mp4").resolve())}
                ]
            }
        ),
        encoding="utf-8",
    )
    result = clean_project_cache(out)
    assert used.is_file()
    assert not (pool / "unused.mp4").exists()
    assert result["removed"] == ["broll_pool/unused.mp4"]


def test_search_cache_pruning_and_mtime_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.workspace as workspace_module

    cache_dir = tmp_path / "cache"
    cache = SearchCache(cache_dir, ttl_sec=60.0)
    cache.set("ns", "old", [{"candidate_id": "old"}])
    payload = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    payload["entries"]["ns:old"]["saved_at"] -= 7200
    cache.cache_path.write_text(
        json.dumps(payload), encoding="utf-8"
    )
    cache.set("ns", "fresh", [{"candidate_id": "fresh"}])
    reloaded = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    assert "ns:old" not in reloaded["entries"]
    assert "ns:fresh" in reloaded["entries"]

    loads = {"count": 0}
    original_loads = json.loads

    def counting_loads(text, *args, **kwargs):
        loads["count"] += 1
        return original_loads(text, *args, **kwargs)

    monkeypatch.setattr(
        workspace_module.json, "loads", counting_loads
    )
    stat_before = cache.cache_path.stat()
    assert cache.get("ns", "fresh") == [{"candidate_id": "fresh"}]
    assert loads["count"] == 0
    # External rewrite with identical size + restored mtime: the
    # in-memory snapshot must still be served without re-reading.
    original_text = cache.cache_path.read_text(encoding="utf-8")
    mutated = original_text.replace("fresh", "XXXXX")
    assert len(mutated) == len(original_text)
    cache.cache_path.write_text(mutated, encoding="utf-8")
    os.utime(
        cache.cache_path,
        ns=(stat_before.st_atime_ns, stat_before.st_mtime_ns),
    )
    assert cache.get("ns", "fresh") == [{"candidate_id": "fresh"}]
    assert loads["count"] == 0
    # A changed mtime invalidates the snapshot and forces a reload.
    os.utime(
        cache.cache_path,
        ns=(
            stat_before.st_atime_ns,
            stat_before.st_mtime_ns + 1_000_000,
        ),
    )
    assert cache.get("ns", "fresh") is None
    assert loads["count"] >= 1


def test_theme_parity_between_builtins_and_repo_files() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    for name in ("bernardes_ai", "canal_principal"):
        from_file = _load_theme_file(repo_root / "themes" / f"{name}.json")
        assert _BUILTIN_THEMES[name] == from_file
        assert load_brand_theme(name) == from_file


def test_task_progress_concurrent_updates(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from vf_core.progress import TaskProgress

    progress = TaskProgress(tmp_path, "render", 200)

    def work(worker: int) -> None:
        for step in range(25):
            progress.update(worker * 25 + step, "concurrent")

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(work, range(8)))
    payload = json.loads(
        (tmp_path / "progress.json").read_text(encoding="utf-8")
    )
    assert payload["stage"] == "render"
    assert 0 <= int(payload["current"]) <= 200
    progress.done("ok")
    assert list(tmp_path.glob("*.tmp")) == []


def test_search_cache_concurrent_threads_no_corruption(
    tmp_path: Path,
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    cache = SearchCache(tmp_path / "cache", ttl_sec=3600.0)

    def work(index: int) -> list[dict[str, object]] | None:
        cache.set("ns", f"key-{index}", [{"candidate_id": f"c{index}"}])
        return cache.get("ns", f"key-{index}")

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(work, range(32)))
    for index, items in enumerate(results):
        assert items == [{"candidate_id": f"c{index}"}]
    payload = json.loads(cache.cache_path.read_text(encoding="utf-8"))
    assert len(payload["entries"]) == 32
    cache.cache_path.unlink()
    assert cache.get("ns", "key-0") is None


def test_clean_project_cache_fails_closed_on_corrupt_manifest(
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    unused = pool / "unused.mp4"
    unused.write_bytes(b"unused")
    (manifests / "broll.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_manifest_json"):
        clean_project_cache(out)
    assert unused.is_file()


def test_fold_text_strips_accents_and_case() -> None:
    import vf_core

    assert vf_core.fold_text("Ação Épica") == "acao epica"
    assert vf_core.fold_text("") == ""
    assert vf_core.fold_text(None) == ""  # type: ignore[arg-type]


def test_scene_map_classify_four_corner_pip() -> None:
    from vf_core.scene_map import _classify_segment

    for cx, cy in ((0.15, 0.20), (0.88, 0.20), (0.15, 0.80), (0.88, 0.80)):
        in_corner, is_screen = _classify_segment(
            cx=cx,
            cy=cy,
            bw=0.12,
            has_face=True,
            edge_density=0.0,
        )
        assert in_corner is True
        assert is_screen is True
    in_corner, is_screen = _classify_segment(
        cx=0.88,
        cy=0.50,
        bw=0.12,
        has_face=True,
        edge_density=0.0,
    )
    assert in_corner is False
    assert is_screen is False


def test_channel_profile_parity_and_precedence(
    tmp_path: Path,
) -> None:
    from vf_core.profiles import (
        ChannelProfile,
        list_channel_profiles,
        load_channel_profile,
    )

    repo_root = Path(__file__).resolve().parents[2]
    builtins = {p.name: p for p in list_channel_profiles()}
    for name in (
        "bernardes_ai",
        "canal_principal",
        "paula_simples",
        "paula_full",
        "dark_channel",
        "tech_demo",
        "news_rapido",
        "aula_limpa",
    ):
        from_file = load_channel_profile(
            name, profile_path=repo_root / "channels" / f"{name}.json"
        )
        assert from_file == builtins[name]
        assert load_channel_profile(name) == from_file

    expected_caption_profiles = {
        "default": ("media", "bottom"),
        "bernardes_ai": ("media", "bottom"),
        "canal_principal": ("media", "bottom"),
        "paula_simples": ("media", "bottom"),
        "paula_full": ("media", "bottom"),
        "tech_demo": ("media", "bottom"),
        "aula_limpa": ("media", "bottom"),
        "news_rapido": ("media", "bottom"),
        "dark_channel": ("media", "bottom"),
    }
    for profile_name, (size, position) in (
        expected_caption_profiles.items()
    ):
        builtin = builtins[profile_name]
        assert builtin.caption_size == size
        assert builtin.caption_position == position
        loaded = load_channel_profile(profile_name)
        assert loaded.caption_size == size
        assert loaded.caption_position == position
        if profile_name != "default":
            raw = json.loads(
                (
                    repo_root
                    / "channels"
                    / f"{profile_name}.json"
                ).read_text(encoding="utf-8")
            )
            assert raw["caption_size"] == size
            assert raw["caption_position"] == position

    custom = tmp_path / "custom.json"
    custom.write_text(
        json.dumps({"name": "custom", "theme": "canal_principal"}),
        encoding="utf-8",
    )
    loaded = load_channel_profile(
        "bernardes_ai", profile_path=custom
    )
    assert loaded.theme == "canal_principal"

    local_dir = tmp_path / "proj"
    local_dir.mkdir()
    (local_dir / "channel_profile.json").write_text(
        json.dumps({"name": "local", "caption_preset": "yt_clean"}),
        encoding="utf-8",
    )
    local = load_channel_profile(
        "bernardes_ai", search_from=local_dir
    )
    assert local.caption_preset == "yt_clean"

    with pytest.raises(ValueError, match="unknown_channel_profile"):
        load_channel_profile("canal_inexistente")
    with pytest.raises(ValueError, match="invalid_broll_duration_bounds"):
        ChannelProfile(
            name="bad",
            broll_min_duration_sec=6.0,
            broll_max_duration_sec=2.0,
        )


def test_build_youtube_upload_md_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.workspace import build_youtube_upload_md

    (tmp_path / "CREDITS.md").write_text(
        "# Créditos\n\n- Alguém\n", encoding="utf-8"
    )
    transcript = {
        "edited_duration_sec": 600.0,
        "sentences": [
            {
                "edited_start_sec": index * 100.0,
                "edited_end_sec": index * 100.0 + 10.0,
                "text": f"Frase longa numero {index} sobre tecnologia",
            }
            for index in range(6)
        ],
    }
    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(json.dumps(transcript), encoding="utf-8")
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {"edited_transcript_path": str(transcript_path)}
        ),
        encoding="utf-8",
    )
    path = build_youtube_upload_md(
        tmp_path, job_state_path=job_path
    )
    document = path.read_text(encoding="utf-8")
    assert document.startswith("# Upload — YouTube")
    assert "- 00:00 Início" in document
    assert "## Créditos" in document
    assert "Alguém" in document or "Algu" in document

    dashboard = build_project_dashboard_html(tmp_path)
    assert "YOUTUBE_UPLOAD.md" in dashboard.read_text(encoding="utf-8")

    assert cli_main(["profiles"]) == 0
    profiles_payload = json.loads(capsys.readouterr().out)
    assert profiles_payload["ok"] is True
    assert profiles_payload["count"] == 9
    assert cli_main(["youtube-pack", str(tmp_path)]) == 0
    pack_payload = json.loads(capsys.readouterr().out)
    assert pack_payload["ok"] is True


def test_write_text_atomic_retries_on_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    from vf_core.workspace import write_text_atomic

    target = tmp_path / "out.txt"
    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src, dst):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise PermissionError(5, "Access is denied")
        return original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    write_text_atomic(target, "hello")
    assert target.read_text(encoding="utf-8") == "hello"
    assert attempts["count"] == 3
    assert list(tmp_path.glob("*.tmp")) == []


def test_task_progress_survives_persistent_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    from vf_core.progress import TaskProgress

    def always_denied(_src, _dst):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(_os, "replace", always_denied)
    progress = TaskProgress(tmp_path, "render", 10)
    progress.update(5, "halfway")  # must not raise
    assert progress._last_write_error


def test_load_workspace_env_user_fallback_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.env import load_workspace_env, user_env_path

    home = tmp_path / "home"
    user_env = home / ".vf-studio" / ".env"
    user_env.parent.mkdir(parents=True)
    user_env.write_text(
        "SHARED_KEY=from_user\nLOCAL_KEY=user_value\n",
        encoding="utf-8",
    )
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text(
        "LOCAL_KEY=workspace_value\n", encoding="utf-8"
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SHARED_KEY", raising=False)
    monkeypatch.delenv("LOCAL_KEY", raising=False)
    assert user_env_path() == user_env
    loaded = load_workspace_env(search_from=workspace)
    assert "SHARED_KEY" in loaded
    assert os.environ["SHARED_KEY"] == "from_user"
    assert os.environ["LOCAL_KEY"] == "workspace_value"


def test_search_cache_multi_instance_preserves_entries(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import SearchCache

    cache_a = SearchCache(tmp_path)
    cache_b = SearchCache(tmp_path)
    cache_a.set("broll", "q1", [{"id": 1}])
    cache_b.set("audio", "q2", [{"id": 2}])
    assert cache_b.get("broll", "q1") == [{"id": 1}]
    assert cache_a.get("audio", "q2") == [{"id": 2}]
    payload = json.loads(
        (tmp_path / "search_cache.json").read_text(encoding="utf-8")
    )
    assert "broll:q1" in payload["entries"]
    assert "audio:q2" in payload["entries"]


def test_clean_project_cache_bytes_and_assets_tmp(tmp_path: Path) -> None:
    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    pool = out / "broll_pool"
    pool.mkdir()
    (pool / "used.mp4").write_bytes(b"1234")
    (pool / "unused.mp4").write_bytes(b"123456")
    assets_tmp = out / "assets" / "motion" / ".leftover.tmp"
    assets_tmp.parent.mkdir(parents=True)
    assets_tmp.write_bytes(b"xy")
    cache_tmp = out / "cache" / "junk.tmp"
    cache_tmp.parent.mkdir(parents=True, exist_ok=True)
    cache_tmp.write_bytes(b"z")
    (manifests / "broll.json").write_text(
        json.dumps(
            {"assets": [{"path": str((pool / "used.mp4").resolve())}]}
        ),
        encoding="utf-8",
    )
    result = clean_project_cache(out)
    assert result["freed_bytes"] == 6 + 2 + 1
    assert result["remaining_bytes"] == 4
    assert not assets_tmp.exists()
    assert not cache_tmp.exists()
    assert (pool / "used.mp4").is_file()


def test_chapter_title_word_boundary() -> None:
    from vf_core.workspace import _chapter_title

    long_text = (
        "uma frase muito longa sobre tecnologia e mercado "
        "que continua com mais detalhes importantes agora"
    )
    title = _chapter_title(long_text)
    assert len(title) <= 60
    assert long_text.startswith(title)
    assert title.split()[-1].casefold().strip(",;:") not in {
        "de", "da", "do", "e", "em", "para", "com", "que",
    }
    assert not title.endswith((",", ";", ":"))
    # Short titles untouched.
    assert _chapter_title("curto e direto") == "curto e direto"


def test_load_workspace_env_empty_local_filled_from_user(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.env import load_workspace_env

    home = tmp_path / "home"
    user_env = home / ".vf-studio" / ".env"
    user_env.parent.mkdir(parents=True)
    user_env.write_text(
        "SHARED_KEY=user_value\nONLY_USER=user_only\n",
        encoding="utf-8",
    )
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".env").write_text(
        "SHARED_KEY=\nLOCAL_ONLY=local\n", encoding="utf-8"
    )
    monkeypatch.setenv("HOME", str(home))
    for key in ("SHARED_KEY", "ONLY_USER", "LOCAL_ONLY"):
        monkeypatch.delenv(key, raising=False)
    load_workspace_env(search_from=workspace)
    # Empty local value must not shadow the persistent user value.
    assert os.environ["SHARED_KEY"] == "user_value"
    assert os.environ["ONLY_USER"] == "user_only"
    assert os.environ["LOCAL_ONLY"] == "local"


def test_load_channel_profile_relative_path_vs_search_from(
    tmp_path: Path,
) -> None:
    from vf_core.profiles import load_channel_profile

    profile_path = tmp_path / "meu" / "perfil.json"
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.write_text(
        json.dumps({"name": "meu", "theme": "bernardes_ai"}),
        encoding="utf-8",
    )
    loaded = load_channel_profile(
        profile_path=Path("meu/perfil.json"), search_from=tmp_path
    )
    assert loaded.name == "meu"
    assert loaded.theme == "bernardes_ai"


def test_approved_media_resolution_and_listing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.approved_media import (
        default_approved_root,
        list_approved_media,
        resolve_approved_dir,
    )

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("VF_STUDIO_APPROVED_DIR", raising=False)
    ws = tmp_path / "ws"
    (ws / "approved" / "sfx").mkdir(parents=True)
    (ws / "approved" / "sfx" / "whoosh.wav").write_bytes(b"audio")
    (ws / "approved" / "sfx" / "notes.txt").write_text(
        "ignore", encoding="utf-8"
    )
    (ws / "approved" / "sfx" / ".hidden.wav").write_bytes(b"hidden")
    (ws / "approved" / "sfx" / "empty.wav").write_bytes(b"")
    (ws / "approved" / "music").mkdir(parents=True)
    (ws / "approved" / "music" / "bed.mp3").write_bytes(b"music")
    (ws / "approved" / "broll").mkdir(parents=True)
    (ws / "approved" / "broll" / "clip.mp4").write_bytes(b"video")
    (ws / "approved" / "broll" / "img.png").write_bytes(b"image")

    assert resolve_approved_dir(
        "sfx", explicit_dir="/tmp/explicit"
    ) == Path("/tmp/explicit")
    env_root = tmp_path / "envroot"
    monkeypatch.setenv("VF_STUDIO_APPROVED_DIR", str(env_root))
    assert resolve_approved_dir("music") == env_root / "music"
    monkeypatch.delenv("VF_STUDIO_APPROVED_DIR", raising=False)
    assert resolve_approved_dir(
        "sfx", search_from=ws
    ) == ws / "approved" / "sfx"
    assert resolve_approved_dir(
        "sfx", search_from=tmp_path / "nowhere"
    ) == default_approved_root() / "sfx"

    assert [
        p.name for p in list_approved_media("sfx", search_from=ws)
    ] == ["whoosh.wav"]
    assert [
        p.name
        for p in list_approved_media(
            "broll", search_from=ws, media_filter="video"
        )
    ] == ["clip.mp4"]
    assert list_approved_media(
        "music", explicit_dir="/tmp/nao-existe"
    ) == []


def test_clean_project_cache_retention_reason(tmp_path: Path) -> None:
    from vf_core.workspace import clean_project_cache

    out = tmp_path / "out"
    manifests = out / "manifests"
    manifests.mkdir(parents=True)
    (manifests / "broll.json").write_text(
        json.dumps({"assets": []}), encoding="utf-8"
    )
    result = clean_project_cache(out)
    assert (
        result["retention_reason"]
        == "retained_referenced_or_processed_assets"
    )
    assert "assets/" in result["pool_vs_assets_note"]


def _thumb_test_video(tmp_path: Path) -> Path:
    from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

    output = tmp_path / "thumb_src.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=30:duration=4",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ],
        timeout=60.0,
        stage="thumb_test_video",
    )
    return output


def test_extract_thumbnail_candidates(tmp_path: Path) -> None:
    from PIL import Image

    video = _thumb_test_video(tmp_path)
    result = vf_core.extract_thumbnail_candidates(
        video, tmp_path / "out", count=3
    )
    assert result["ok"] is True
    assert len(result["thumbnails"]) == 3
    sheet = Path(result["sheet_path"])
    assert sheet.is_file()
    for thumb in result["thumbnails"]:
        with Image.open(thumb) as image:
            assert image.size == (1920, 1080)


def test_extract_thumbnail_candidates_short_video(
    tmp_path: Path,
) -> None:
    from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

    output = tmp_path / "tiny.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=320x180:r=30:d=1",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ],
        timeout=60.0,
        stage="thumb_tiny_video",
    )
    result = vf_core.extract_thumbnail_candidates(
        output, tmp_path / "out", count=5
    )
    assert result["ok"] is True
    assert 1 <= len(result["thumbnails"]) <= 5
    assert Path(result["sheet_path"]).is_file()


def test_dashboard_links_thumbnails_and_upload_md(
    tmp_path: Path,
) -> None:
    thumbs = tmp_path / "thumbnails"
    thumbs.mkdir(parents=True)
    sheet = thumbs / "thumbnails_sheet.png"
    sheet.write_bytes(b"png")
    short_dir = tmp_path / "short_01"
    short_dir.mkdir()
    (short_dir / "SHORTS_UPLOAD.md").write_text(
        "# titulo\n", encoding="utf-8"
    )
    dashboard = build_project_dashboard_html(tmp_path)
    content = dashboard.read_text(encoding="utf-8")
    assert "thumbnails_sheet.png" in content
    assert "SHORTS_UPLOAD.md" in content


def test_kdenlive_thumbnails_skip_blocked_windows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.qa_sheet as qa_module
    from vf_core.contracts import (
        AssetEntry,
        JobState,
        StageManifest,
        write_json_atomic,
    )
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveProjectSpec,
        KdenliveTrackSpec,
        compile_kdenlive_project,
    )
    from vf_core.qa_sheet import _extract_thumbnails_from_project
    from vf_core.timeline_occupancy import load_timeline_occupancy

    video = _thumb_test_video(tmp_path)
    profile = KdenliveProfile(
        width=640, height=360, fps_num=30, fps_den=1
    )
    asset = KdenliveAsset(
        asset_id="source",
        path=str(video.resolve()),
        kind="video",
        duration_frames=180,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=180,
        av_group_key="cut-1",
    )
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    project = tmp_path / "proj.kdenlive"
    compile_kdenlive_project(spec, project)
    work = tmp_path / "job"
    work.mkdir()
    manifest = StageManifest(
        stage="broll",
        base_video=str(video.resolve()),
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path=str(video.resolve()),
                start_sec=0.0,
                end_sec=4.0,
                duration_sec=4.0,
                z_hint=10,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    manifest_path = work / "broll.json"
    write_json_atomic(manifest_path, manifest)
    job = JobState(
        job_id="thumb-job",
        project_dir=str(work),
        source_video=str(video.resolve()),
        manifests={"broll": str(manifest_path.resolve())},
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)
    occupancy = load_timeline_occupancy(job_path)
    assert occupancy.is_blocked(1.0, 2.0, tracks=("V2",))
    requested: list[int] = []
    real_extract = qa_module._extract_frame_png

    def recording_extract(melt, proj, frame, dest, **kwargs):
        requested.append(int(frame))
        return real_extract(melt, proj, frame, dest, **kwargs)

    monkeypatch.setattr(
        qa_module, "_extract_frame_png", recording_extract
    )
    result = _extract_thumbnails_from_project(
        project,
        tmp_path / "out",
        count=2,
        job_state_path=job_path,
    )
    assert result["ok"] is True
    assert requested
    assert all(frame / 30.0 >= 4.0 for frame in requested)


def test_collect_referenced_media_paths_recursive(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import collect_referenced_media_paths

    pool = tmp_path / "broll_pool"
    pool.mkdir(parents=True)
    shared = pool / "pixabay-video-30870.mp4"
    shared.write_bytes(b"shared")
    short_dir = tmp_path / "short_02"
    short_dir.mkdir()
    (short_dir / "short_02.kdenlive").write_text(
        '<playlist><property name="resource">'
        "../broll_pool\\pixabay-video-30870.mp4"
        "</property></playlist>",
        encoding="utf-8",
    )
    paths, names = collect_referenced_media_paths(tmp_path)
    assert str(shared.resolve()).casefold() in paths
    assert "pixabay-video-30870.mp4" in names


def test_clean_project_cache_preserves_short_referenced(
    tmp_path: Path,
) -> None:
    pool = tmp_path / "broll_pool"
    pool.mkdir(parents=True)
    (pool / "used_by_short.mp4").write_bytes(b"used")
    (pool / "orphan.mp4").write_bytes(b"orphan")
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    (manifests_dir / "broll.json").write_text(
        json.dumps({"assets": []}), encoding="utf-8"
    )
    short_dir = tmp_path / "short_02"
    short_dir.mkdir()
    (short_dir / "short_02.kdenlive").write_text(
        '<property name="resource">'
        "../broll_pool/used_by_short.mp4"
        "</property>",
        encoding="utf-8",
    )
    result = clean_project_cache(tmp_path)
    assert (pool / "used_by_short.mp4").is_file()
    assert not (pool / "orphan.mp4").exists()
    assert "broll_pool/orphan.mp4" in result["removed"]
    assert result["kept_referenced_count"] == 1


def test_refresh_downstream_stages_replays_and_clears(
    tmp_path: Path,
) -> None:
    import ast

    from vf_core.contracts import JobState, read_json_model, write_json_atomic
    from vf_core.workspace import refresh_downstream_stages

    work = tmp_path / "proj"
    manifests = work / "manifests"
    manifests.mkdir(parents=True)
    manifest_paths: dict[str, str] = {}
    for stage in ("audio", "captions"):
        path = manifests / f"{stage}.json"
        path.write_text(
            json.dumps(
                {
                    "stage": stage,
                    "base_video": "/tmp/source.mp4",
                    "assets": [],
                    "kdenlive_path": "",
                    "created_at_utc": "2026-01-01T00:00:00Z",
                    "meta": {"replay_spec": {"stage": stage}},
                }
            ),
            encoding="utf-8",
        )
        manifest_paths[stage] = str(path)
    job = JobState(
        job_id="refresh-job",
        project_dir=str(work),
        source_video="/tmp/source.mp4",
        stale_stages=["audio", "captions"],
        manifests=manifest_paths,
    )
    job_path = work / "job_state.json"
    write_json_atomic(job_path, job)

    calls: list[list[str]] = []

    def fake_runner(command: list[str]) -> object:
        calls.append(list(command))
        return subprocess.CompletedProcess(command, 0)

    result = refresh_downstream_stages(job_path, runner=fake_runner)
    assert result["ok"] is True
    assert result["refreshed"] == ["audio", "captions"]
    assert result["remaining_stale"] == []
    assert len(calls) == 2
    assert "vf-audio" in calls[0] and "replay" in calls[0]
    assert "vf-captions" in calls[1] and "replay" in calls[1]
    updated = read_json_model(job_path, JobState)
    assert updated.stale_stages == []

    calls.clear()
    idle = refresh_downstream_stages(job_path, runner=fake_runner)
    assert idle == {
        "ok": True,
        "refreshed": [],
        "skipped": [],
        "remaining_stale": [],
    }
    assert calls == []

    # Missing replay_spec: skipped with reason, runner untouched.
    (manifests / "captions.json").write_text(
        json.dumps(
            {
                "stage": "captions",
                "base_video": "/tmp/source.mp4",
                "assets": [],
                "kdenlive_path": "",
                "created_at_utc": "2026-01-01T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    job = job.model_copy(update={"stale_stages": ["captions"]})
    write_json_atomic(job_path, job)
    missing = refresh_downstream_stages(job_path, runner=fake_runner)
    assert missing["refreshed"] == []
    assert missing["skipped"] == [
        {"stage": "captions", "reason": "replay_spec_missing"}
    ]
    assert missing["remaining_stale"] == ["captions"]
    assert calls == []

    # Decoupled: workspace never imports sibling packages.
    tree = ast.parse(
        Path(vf_core.workspace.__file__).read_text(
            encoding="utf-8"
        )
    )
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(
                alias.name.split(".", 1)[0] for alias in node.names
            )
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            if node.module:
                imported.add(node.module.split(".", 1)[0])
    assert not imported.intersection(
        {"vf_audio", "vf_captions", "vf_broll", "vf_cut", "vf_shorts", "vf_motion"}
    )


def test_video_fingerprint_and_clone_cached_base_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time as _time

    from vf_core.video_cache import (
        clone_cached_base_job,
        compute_video_fingerprint,
        record_base_export,
        resolve_video_cache_dir,
    )

    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared")
    )
    video = tmp_path / "source.mp4"
    video.write_bytes(b"x" * 200_000)
    first = compute_video_fingerprint(video)
    assert len(first) == 64
    assert compute_video_fingerprint(video) == first
    with video.open("ab") as handle:
        handle.write(b"y")
    changed = compute_video_fingerprint(video)
    assert changed != first

    cache_dir = resolve_video_cache_dir(video)
    base_export = cache_dir / "base_export"
    base_export.mkdir(parents=True)
    for name in (
        "base_timeline.json",
        "edited_transcript.json",
        "source_transcript.json",
        "edited_audio_envelope.json",
        "scene_map.json",
    ):
        (base_export / name).write_text("{}", encoding="utf-8")
    (base_export / "edited_script.txt").write_text(
        "roteiro editado", encoding="utf-8"
    )
    record_base_export(
        cache_dir,
        video_fingerprint=changed,
        aggressiveness="tight",
        cut_mode="hard",
        verify_passed=True,
        base_export_dir=base_export,
    )
    output = tmp_path / "dark_out"
    started = _time.perf_counter()
    result = clone_cached_base_job(
        video, output, channel_profile="dark_channel"
    )
    elapsed = _time.perf_counter() - started
    assert result["hit"] is True
    assert result["ok"] is True
    assert elapsed < 0.5
    job_path = output / "_dados" / "state" / "source_job_state.json"
    assert job_path.is_file()
    from vf_core.contracts import JobState as _JobState
    from vf_core.contracts import read_json_model as _read_model

    job = _read_model(job_path, _JobState)
    assert job.channel_profile == "dark_channel"
    assert job.hide_v1 is True
    assert job.layout_version == 2
    assert job.video_fingerprint == changed
    assert (
        output / "_dados" / "state" / "base_timeline.json"
    ).is_file()
    assert (
        output / "_dados" / "relatorios" / "edited_script.txt"
    ).is_file()

    miss = clone_cached_base_job(
        video,
        tmp_path / "other_out",
        channel_profile="dark_channel",
        aggressiveness="balanced",
    )
    assert miss["hit"] is False
    assert miss["reason"] == "cache_miss"


def test_tidy_project_output_and_record_stage_metric(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import (
        record_stage_metric,
        tidy_project_output,
    )

    out = tmp_path / "proj"
    out.mkdir()
    (out / "teste_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    (out / "extra.kdenlive").write_text("<mlt/>", encoding="utf-8")
    (out / "job_state.json").write_text("{}", encoding="utf-8")
    (out / "review.html").write_text("<html/>", encoding="utf-8")
    (out / "qa_contact_sheet.png").write_bytes(b"png")
    (out / "CREDITS.md").write_text("# créditos", encoding="utf-8")
    short_dir = out / "short_01"
    short_dir.mkdir()
    (short_dir / "short_01.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    result = tidy_project_output(out)
    assert result["ok"] is True
    root_files = {
        path.name for path in out.iterdir() if path.is_file()
    }
    assert root_files == {"teste_final.kdenlive"}
    assert (short_dir / "short_01.kdenlive").is_file()
    assert (out / "_dados" / "state" / "job_state.json").is_file()
    assert (out / "_dados" / "revisao" / "review.html").is_file()
    assert (
        out / "_dados" / "revisao" / "qa_contact_sheet.png"
    ).is_file()
    assert (out / "_dados" / "relatorios" / "CREDITS.md").is_file()
    assert (out / "_dados" / "intermediarios" / "extra.kdenlive").is_file()

    record_stage_metric(out, "cut", 1.5)
    metrics = record_stage_metric(out, "cut", 2.5)
    assert metrics["stages"]["cut"]["elapsed_sec"] == 4.0
    assert metrics["stages"]["cut"]["count"] == 2
    on_disk = json.loads(
        (out / "_dados" / "state" / "run_metrics.json").read_text(
            encoding="utf-8"
        )
    )
    assert on_disk["stages"]["cut"]["count"] == 2


def test_tidy_project_output_guards_dry_run_and_protected_source(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.workspace import tidy_project_output

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "opencode.json").write_text("{}", encoding="utf-8")
    (workspace / "AGENTS.md").write_text("# agents", encoding="utf-8")
    (workspace / "video_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    with pytest.raises(
        ValueError, match="unsafe_organize_target_workspace"
    ):
        tidy_project_output(workspace)
    assert cli_main(["organize-output", str(workspace), "--dry-run"]) == 1
    error_payload = json.loads(capsys.readouterr().out)
    assert error_payload["ok"] is False
    assert error_payload["error_code"] == "unsafe_organize_target_workspace"

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(
        ValueError, match="unsafe_organize_target_not_project"
    ):
        tidy_project_output(empty)

    out = tmp_path / "proj"
    out.mkdir()
    video = out / "source_video.mp4"
    video.write_bytes(b"source")
    (out / "proj_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    (out / "review.html").write_text("<html/>", encoding="utf-8")
    (out / "VF_CUT_GUIDE.md").write_text("# guide", encoding="utf-8")
    (out / "job_state.json").write_text(
        json.dumps({"source_video": str(video)}),
        encoding="utf-8",
    )
    dry = tidy_project_output(out, dry_run=True)
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert "review.html" in dry["would_move"]
    assert "job_state.json" in dry["would_move"]
    assert "source_video.mp4" in dry["protected_skipped"]
    assert "VF_CUT_GUIDE.md" in dry["protected_skipped"]
    assert "proj_final.kdenlive" in dry["kept_root"]
    assert not (out / "_dados").exists()
    assert video.is_file()
    assert (out / "review.html").is_file()
    assert (out / "job_state.json").is_file()

    assert (
        cli_main(["organize-output", str(out), "--dry-run"]) == 0
    )
    cli_dry = json.loads(capsys.readouterr().out)
    assert cli_dry["dry_run"] is True
    assert "review.html" in cli_dry["would_move"]
    assert not (out / "_dados").exists()

    result = tidy_project_output(out)
    assert result["ok"] is True
    assert result["dry_run"] is False
    assert video.is_file()
    assert "source_video.mp4" in result["protected_skipped"]
    assert "VF_CUT_GUIDE.md" in result["protected_skipped"]
    assert not (
        out / "_dados" / "intermediarios" / "source_video.mp4"
    ).exists()
    assert (out / "_dados" / "state" / "job_state.json").is_file()
    assert (out / "_dados" / "revisao" / "review.html").is_file()
    assert (out / "proj_final.kdenlive").is_file()


def test_video_fingerprint_full_file_streaming(tmp_path: Path) -> None:
    import hashlib

    from vf_core.video_cache import compute_video_fingerprint

    payload = bytes(range(256)) * 1200
    video = tmp_path / "source.mp4"
    video.write_bytes(payload)
    first = compute_video_fingerprint(video)
    assert first == hashlib.sha256(payload).hexdigest()
    assert len(first) == 64

    copied = tmp_path / "elsewhere" / "renamed.mp4"
    copied.parent.mkdir()
    copied.write_bytes(payload)
    os.utime(copied, ns=(123_000_000, 456_000_000))
    assert compute_video_fingerprint(copied) == first

    mutated = bytearray(payload)
    mutated[len(mutated) // 2] ^= 1
    video.write_bytes(bytes(mutated))
    assert compute_video_fingerprint(video) != first


def test_shared_cache_disabled_blocks_clone_and_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.video_cache import (
        clone_cached_base_job,
        is_shared_cache_disabled,
        resolve_video_cache_dir,
        update_video_cache_index,
    )

    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared")
    )
    video = tmp_path / "source.mp4"
    video.write_bytes(b"x" * 4096)
    cache_dir = resolve_video_cache_dir(video)

    for value in ("1", "true", "yes", "on", "TRUE"):
        monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", value)
        assert is_shared_cache_disabled() is True
        result = clone_cached_base_job(video, tmp_path / "out")
        assert result["hit"] is False
        assert result["reason"] == "shared_cache_disabled"
        assert not cache_dir.exists()
        assert not (tmp_path / "out").exists()
        index = update_video_cache_index(cache_dir, {"bases": []})
        assert index["reason"] == "shared_cache_disabled"
        assert not cache_dir.exists()

    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "0")
    assert is_shared_cache_disabled() is False


def test_prune_video_cache_dry_run_and_eviction(tmp_path: Path) -> None:
    import time as _time

    from vf_core.video_cache import prune_video_cache

    root = tmp_path / "_vf_cache"
    root.mkdir()
    old_entry = root / "old_aaa"
    (old_entry / "base_export").mkdir(parents=True)
    (old_entry / "base_export" / "x.bin").write_bytes(b"x" * 10)
    new_entry = root / "new_bbb"
    new_entry.mkdir()
    (new_entry / "cache_index.json").write_text("{}", encoding="utf-8")
    (new_entry / "a.bin").write_bytes(b"y" * 12)
    keep_dir = root / "keepme"
    keep_dir.mkdir()
    (keep_dir / "z.txt").write_text("z", encoding="utf-8")
    (root / "loose.txt").write_text("l", encoding="utf-8")
    old_mtime = _time.time() - 40 * 86400
    os.utime(old_entry, (old_mtime, old_mtime))

    dry = prune_video_cache(root, dry_run=True)
    assert dry == {
        "ok": True,
        "removed": ["old_aaa"],
        "kept": ["new_bbb"],
        "freed_bytes": 10,
        "remaining_bytes": 14,
    }
    assert old_entry.exists()

    real = prune_video_cache(root, dry_run=False)
    assert real["removed"] == ["old_aaa"]
    assert not old_entry.exists()
    assert new_entry.exists()
    assert keep_dir.exists()
    assert (root / "loose.txt").exists()

    missing = prune_video_cache(tmp_path / "does-not-exist")
    assert missing == {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }

    oversized = prune_video_cache(root, max_total_gb=1e-9)
    assert oversized["removed"] == ["new_bbb"]
    assert not new_entry.exists()
    assert keep_dir.exists()


def test_prune_media_pool_and_cli_include_pool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.video_cache import prune_media_pool

    empty = {
        "ok": True,
        "removed": [],
        "kept": [],
        "freed_bytes": 0,
        "remaining_bytes": 0,
    }
    assert prune_media_pool(tmp_path / "does-not-exist") == empty

    pool = tmp_path / "pool"
    (pool / "broll").mkdir(parents=True)
    (pool / "audio").mkdir(parents=True)
    other_dir = pool / "other"
    other_dir.mkdir()
    old_broll = pool / "broll" / "old.mp4"
    old_broll.write_bytes(b"x" * 10)
    new_audio = pool / "audio" / "new.wav"
    new_audio.write_bytes(b"y" * 12)
    other_file = other_dir / "old.mp4"
    other_file.write_bytes(b"z" * 9)
    loose = pool / "loose.bin"
    loose.write_bytes(b"l" * 7)
    old_mtime = time.time() - 40 * 86400
    for path in (old_broll, other_file, loose):
        os.utime(path, (old_mtime, old_mtime))

    dry = prune_media_pool(pool, dry_run=True)
    assert dry == {
        "ok": True,
        "removed": ["broll/old.mp4"],
        "kept": ["audio/new.wav"],
        "freed_bytes": 10,
        "remaining_bytes": 12,
    }
    assert old_broll.exists()

    oversized = prune_media_pool(pool, max_total_gb=1e-9, dry_run=True)
    assert oversized["removed"] == ["broll/old.mp4", "audio/new.wav"]
    assert oversized["kept"] == []
    assert oversized["freed_bytes"] == 22
    assert oversized["remaining_bytes"] == 0

    real = prune_media_pool(pool, dry_run=False)
    assert real["removed"] == ["broll/old.mp4"]
    assert not old_broll.exists()
    assert new_audio.exists()
    assert other_file.exists()
    assert loose.exists()

    cli_pool = tmp_path / "cli_pool"
    (cli_pool / "broll").mkdir(parents=True)
    (cli_pool / "audio").mkdir(parents=True)
    outside = cli_pool / "outside"
    outside.mkdir()
    cli_old = cli_pool / "broll" / "old.mp4"
    cli_old.write_bytes(b"a" * 5)
    cli_new = cli_pool / "audio" / "new.wav"
    cli_new.write_bytes(b"b" * 6)
    cli_outside = outside / "keep.mp4"
    cli_outside.write_bytes(b"c" * 4)
    os.utime(cli_old, (old_mtime, old_mtime))
    os.utime(cli_outside, (old_mtime, old_mtime))
    cache_root = tmp_path / "_vf_cache"
    cache_root.mkdir()
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(cli_pool))

    assert cli_main(
        ["cache-prune", str(cache_root), "--include-pool", "--dry-run"]
    ) == 0
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload["ok"] is True
    assert dry_payload["media_pool"]["removed"] == ["broll/old.mp4"]
    assert dry_payload["media_pool"]["kept"] == ["audio/new.wav"]
    assert cli_old.exists()

    assert cli_main(
        ["cache-prune", str(cache_root), "--include-pool"]
    ) == 0
    real_payload = json.loads(capsys.readouterr().out)
    assert real_payload["media_pool"]["removed"] == ["broll/old.mp4"]
    assert not cli_old.exists()
    assert cli_new.exists()
    assert cli_outside.exists()


def test_legacy_profiles_glossary_parity() -> None:
    from vf_core.profiles import (
        _AI_TECH_GLOSSARY,
        list_channel_profiles,
        load_channel_profile,
    )

    expected = {
        "bernardes_ai": list(_AI_TECH_GLOSSARY),
        "canal_principal": ["Bernardes AI", *_AI_TECH_GLOSSARY],
    }
    builtins = {p.name: p for p in list_channel_profiles()}
    repo_root = Path(__file__).resolve().parents[2]
    for name, glossary in expected.items():
        assert builtins[name].default_glossary == glossary
        from_file = load_channel_profile(
            name, profile_path=repo_root / "channels" / f"{name}.json"
        )
        assert from_file.default_glossary == glossary
        raw = json.loads(
            (repo_root / "channels" / f"{name}.json").read_text(
                encoding="utf-8"
            )
        )
        assert raw["default_glossary"] == glossary
        assert load_channel_profile(name).default_glossary == glossary


def test_resolve_project_root_and_uses_dados_layout(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import (
        resolve_project_root,
        uses_dados_layout,
    )

    root = tmp_path / "proj"
    state_job = root / "_dados" / "state" / "job_state.json"
    legacy_job = root / "job_state.json"
    assert resolve_project_root(state_job) == root.resolve()
    assert resolve_project_root(legacy_job) == root.resolve()
    assert resolve_project_root(
        root / "_dados" / "legendas" / "x.ass"
    ) == root.resolve()
    assert resolve_project_root(root) == root.resolve()

    assert uses_dados_layout(root, {"layout_version": 2}) is True
    assert uses_dados_layout(root, {"layout_version": 1}) is False
    (root / "_dados").mkdir(parents=True)
    assert uses_dados_layout(root, {"layout_version": 1}) is True
    assert uses_dados_layout(root) is True


def test_resolve_or_copy_job_state_same_project_no_root_copy(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import write_json_atomic as _write
    from vf_core.workspace import (
        ensure_project_layout,
        resolve_or_copy_job_state,
    )

    root = tmp_path / "proj"
    layout = ensure_project_layout(root)
    from vf_core.contracts import JobState as _JobState

    job = _JobState(
        job_id="same-job",
        project_dir=str(root),
        source_video=str(root / "source.mp4"),
        layout_version=2,
    )
    job_path = layout.state_dir / "source_job_state.json"
    _write(job_path, job)

    resolved = resolve_or_copy_job_state(job_path, root)

    assert resolved == job_path.resolve()
    assert not (root / "source_job_state.json").exists()
    assert not (root / "job_state.json").exists()


def test_resolve_or_copy_job_state_other_project_absolute(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.contracts import write_json_atomic as _write
    from vf_core.workspace import resolve_or_copy_job_state

    source_root = tmp_path / "source_proj"
    (source_root / "_dados" / "state").mkdir(parents=True)
    (source_root / "_dados" / "state" / "base_timeline.json").write_text(
        "{}", encoding="utf-8"
    )
    (source_root / "_dados" / "manifests").mkdir(parents=True)
    (source_root / "_dados" / "manifests" / "broll.json").write_text(
        "{}", encoding="utf-8"
    )
    job = _JobState(
        job_id="move-job",
        project_dir=str(source_root),
        source_video="source.mp4",
        base_timeline_path="_dados/state/base_timeline.json",
        edited_transcript_path="_dados/state/edited_transcript.json",
        layout_version=2,
        manifests={"broll": "_dados/manifests/broll.json"},
    )
    job_path = source_root / "_dados" / "state" / "source_job_state.json"
    _write(job_path, job)
    output = tmp_path / "target_proj"

    resolved = resolve_or_copy_job_state(job_path, output)

    assert resolved == (
        output / "_dados" / "state" / "source_job_state.json"
    ).resolve()
    copied = _JobState.model_validate_json(
        resolved.read_text(encoding="utf-8")
    )
    for value in (
        copied.base_timeline_path,
        copied.edited_transcript_path,
        copied.manifests["broll"],
    ):
        assert Path(value).is_absolute()
    assert copied.base_timeline_path.endswith(
        "_dados/state/base_timeline.json"
    )


def test_resolve_target_kdenlive_path_preserves_short_name(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.workspace import resolve_target_kdenlive_path

    job = _JobState(
        job_id="short-job",
        project_dir=str(tmp_path),
        source_video=str(tmp_path / "source.mp4"),
        kdenlive_path="/elsewhere/short_01.kdenlive",
        layout_version=2,
    )
    final_path, stage_path = resolve_target_kdenlive_path(
        tmp_path / "out", job
    )
    assert final_path == (tmp_path / "out" / "short_01.kdenlive")
    assert stage_path == final_path

    (tmp_path / "out" / "_dados").mkdir(parents=True)
    final2, stage2 = resolve_target_kdenlive_path(
        tmp_path / "out", job, stage="broll"
    )
    assert final2.name == "short_01.kdenlive"
    assert stage2 == (
        tmp_path
        / "out"
        / "_dados"
        / "intermediarios"
        / "stages"
        / "short_01_broll.kdenlive"
    )


def test_tidy_merges_root_job_state_without_suffix(
    tmp_path: Path,
) -> None:
    from vf_core.workspace import ensure_project_layout, tidy_project_output

    out = tmp_path / "proj"
    layout = ensure_project_layout(out)
    (out / "video_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    state_job = layout.state_dir / "source_job_state.json"
    state_job.write_text(
        json.dumps(
            {
                "job_id": "source",
                "project_dir": str(out),
                "source_video": "/tmp/source.mp4",
                "completed_stages": ["cut"],
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    (out / "source_job_state.json").write_text(
        json.dumps(
            {
                "job_id": "source",
                "project_dir": str(out),
                "source_video": "/tmp/source.mp4",
                "completed_stages": ["cut", "broll"],
                "manifests": {"broll": "/tmp/broll.json"},
            }
        ),
        encoding="utf-8",
    )

    tidy_project_output(out)

    assert not (layout.state_dir / "source_job_state_1.json").exists()
    assert not (out / "source_job_state.json").exists()
    merged = json.loads(state_job.read_text(encoding="utf-8"))
    assert merged["completed_stages"] == ["cut", "broll"]
    assert merged["manifests"] == {"broll": "/tmp/broll.json"}


def test_clean_project_cache_in_dados_layout(tmp_path: Path) -> None:
    from vf_core.workspace import clean_project_cache

    out = tmp_path / "proj"
    manifests_dir = out / "_dados" / "manifests"
    manifests_dir.mkdir(parents=True)
    used = out / "_dados" / "assets" / "broll" / "used.mp4"
    used.parent.mkdir(parents=True)
    used.write_bytes(b"used")
    unused = out / "_dados" / "assets" / "broll" / "unused.mp4"
    unused.write_bytes(b"unused!")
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

    result = clean_project_cache(out)

    assert result["ok"] is True
    assert used.is_file()
    assert not unused.exists()


def test_dashboard_links_dados_credits_and_qa(tmp_path: Path) -> None:
    out = tmp_path / "proj"
    reports = out / "_dados" / "relatorios"
    reports.mkdir(parents=True)
    (reports / "CREDITS.md").write_text("# credits", encoding="utf-8")
    (reports / "qa_contact_sheet.png").write_bytes(b"png")
    (out / "video_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )

    dashboard = vf_core.build_project_dashboard_html(out)
    text = dashboard.read_text(encoding="utf-8")

    # v1.17.1: the dashboard lives in _dados/relatorios/ and its
    # hrefs resolve relative to that directory.
    assert dashboard == reports / "dashboard.html"
    assert 'href="qa_contact_sheet.png"' in text
    assert 'href="../../video_final.kdenlive"' in text
    assert "CREDITS.md" in text
    assert (
        dashboard.parent / "../../video_final.kdenlive"
    ).resolve().is_file()


def test_clone_autoselect_absolute_and_inherits_meta(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.video_cache import (
        clone_cached_base_job,
        record_base_export,
        resolve_video_cache_dir,
    )

    monkeypatch.setenv(
        "VF_STUDIO_VIDEO_CACHE_DIR", str(tmp_path / "shared")
    )
    video = tmp_path / "source.mp4"
    video.write_bytes(b"x" * 5000)
    cache_dir = resolve_video_cache_dir(video)
    base_export = cache_dir / "base_export"
    base_export.mkdir(parents=True)
    for name in (
        "base_timeline.json",
        "edited_transcript.json",
        "scene_map.json",
        "aligned_words.json",
    ):
        (base_export / name).write_text("{}", encoding="utf-8")
    (base_export / "base_meta.json").write_text(
        json.dumps(
            {
                "text_corrections": {"Semaltman": "Sam Altman"},
                "glossary": ["Sam Altman"],
            }
        ),
        encoding="utf-8",
    )
    from vf_core.video_cache import compute_video_fingerprint

    record_base_export(
        cache_dir,
        video_fingerprint=compute_video_fingerprint(video),
        aggressiveness="balanced",
        cut_mode="hard",
        verify_passed=True,
        base_export_dir=base_export,
    )

    miss = clone_cached_base_job(
        video,
        tmp_path / "miss_out",
        aggressiveness="tight",
        cut_mode="hard",
    )
    assert miss["hit"] is False
    assert miss["available_bases"] == [
        {
            "aggressiveness": "balanced",
            "cut_mode": "hard",
            "verify_passed": True,
        }
    ]

    hit = clone_cached_base_job(video, tmp_path / "hit_out")
    assert hit["hit"] is True
    from vf_core.contracts import JobState as _JobState
    from vf_core.contracts import read_json_model as _read_model

    job = _read_model(Path(hit["job_state_path"]), _JobState)
    assert job.text_corrections == {"Semaltman": "Sam Altman"}
    assert job.glossary == ["Sam Altman"]
    for value in (
        job.base_timeline_path,
        job.edited_transcript_path,
        job.scene_map_path,
        job.cut_aligned_words_path,
    ):
        assert Path(value).is_absolute()
        assert Path(value).is_file()


def test_cli_melt_path(capsys: pytest.CaptureFixture[str]) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.melt import find_melt

    if find_melt() is None:
        pytest.skip("melt is required for the melt-path test")
    assert cli_main(["melt-path"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["melt_path"]


def test_tidy_preserves_kdenlive_ass_sidecar(tmp_path: Path) -> None:
    from vf_core.workspace import tidy_project_output

    out = tmp_path / "proj"
    out.mkdir()
    (out / "video_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    (out / "video_final.kdenlive.ass").write_text(
        "[Script Info]\n", encoding="utf-8"
    )
    (out / "video_final.srt").write_text("1\n", encoding="utf-8")
    (out / "caption_plan.json").write_text("{}", encoding="utf-8")
    (out / "velho.ass").write_text("[Script Info]\n", encoding="utf-8")

    tidy_project_output(out)

    assert (out / "video_final.kdenlive.ass").is_file()
    assert (out / "_dados" / "legendas" / "video_final.srt").is_file()
    assert (
        out / "_dados" / "legendas" / "caption_plan.json"
    ).is_file()
    assert (out / "_dados" / "legendas" / "velho.ass").is_file()


def test_cli_broken_pipe_returns_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys as _sys

    from vf_core.cli import main as cli_main

    class _BrokenStdout:
        def write(self, _data: str) -> int:
            raise BrokenPipeError("closed pipe")

        def flush(self) -> None:
            raise BrokenPipeError("closed pipe")

        def reconfigure(self, **_kwargs: object) -> None:
            pass

        def isatty(self) -> bool:
            return False

    monkeypatch.setattr(_sys, "stdout", _BrokenStdout())
    assert cli_main(["health"]) == 0


def test_copy_kdenlive_with_sidecar(tmp_path: Path) -> None:
    from vf_core.workspace import copy_kdenlive_with_sidecar

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    src = src_dir / "proj_final.kdenlive"
    src.write_text("<mlt/>", encoding="utf-8")
    (src_dir / "proj_final.kdenlive.ass").write_text(
        "[Script Info]\n", encoding="utf-8"
    )
    dst = tmp_path / "dst" / "snap.kdenlive"
    copy_kdenlive_with_sidecar(src, dst)
    assert dst.read_text(encoding="utf-8") == "<mlt/>"
    assert (
        dst.with_name("snap.kdenlive.ass").read_text(
            encoding="utf-8"
        )
        == "[Script Info]\n"
    )

    # Without sidecar: copies only the project, no error.
    dst2 = tmp_path / "dst2" / "plain.kdenlive"
    copy_kdenlive_with_sidecar(src, dst2)
    assert dst2.is_file()

    # Same file: early return leaves content untouched.
    before = src.read_bytes()
    copy_kdenlive_with_sidecar(src, src)
    assert src.read_bytes() == before


def test_catalog_search_dirs_after_tidy(tmp_path: Path) -> None:
    from vf_core.workspace import (
        catalog_search_dirs,
        ensure_project_layout,
        tidy_project_output,
    )

    out = tmp_path / "proj"
    out.mkdir()
    (out / "video_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    (out / "broll_catalog.json").write_text("{}", encoding="utf-8")
    tidy_project_output(out)

    state_catalog = (
        out / "_dados" / "state" / "broll_catalog.json"
    )
    assert state_catalog.is_file()
    dirs = catalog_search_dirs([out, out])
    assert any(
        (directory / "broll_catalog.json").is_file()
        for directory in dirs
    )
    assert ensure_project_layout(out).state_dir in dirs or any(
        str(directory.resolve())
        == str((out / "_dados" / "state").resolve())
        for directory in dirs
    )
    resolved = [str(directory.resolve()) for directory in dirs]
    assert len(resolved) == len(set(resolved))


def test_resolve_target_explicit_project_name_preserved(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.workspace import resolve_target_kdenlive_path

    job = _JobState(
        job_id="job-x",
        project_dir=str(tmp_path),
        source_video=str(tmp_path / "source.mp4"),
    )
    out = tmp_path / "out"
    final_path, stage_path = resolve_target_kdenlive_path(
        out, job, project_name="meu_proj"
    )
    assert final_path == (out.resolve() / "meu_proj.kdenlive")
    assert stage_path is None

    final2, _stage2 = resolve_target_kdenlive_path(
        out, job, project_name="custom_final"
    )
    assert final2.name == "custom_final.kdenlive"

    final3, _stage3 = resolve_target_kdenlive_path(
        out, job, project_name="foo.kdenlive"
    )
    assert final3.name == "foo.kdenlive"


def test_dashboard_and_youtube_upload_in_dados_relatorios(
    tmp_path: Path,
) -> None:
    import re as _re

    from vf_core.workspace import (
        build_project_dashboard_html,
        build_youtube_upload_md,
        ensure_project_layout,
    )

    out = tmp_path / "proj"
    layout = ensure_project_layout(out)
    job_path = layout.state_dir / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "layout_version": 2,
                "source_video": "/tmp/source.mp4",
                "completed_stages": ["cut"],
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    upload = build_youtube_upload_md(out, job_state_path=job_path)
    assert upload == (
        out / "_dados" / "relatorios" / "YOUTUBE_UPLOAD.md"
    )
    assert upload.is_file()

    (out / "video_final.kdenlive").write_text(
        "<mlt/>", encoding="utf-8"
    )
    short_rel = out / "short_01" / "_dados" / "relatorios"
    short_rel.mkdir(parents=True)
    (short_rel / "qa_contact_sheet.png").write_bytes(b"png")
    (short_rel / "SHORTS_UPLOAD.md").write_text(
        "# short\n", encoding="utf-8"
    )
    dashboard = build_project_dashboard_html(
        out, job_state_path=job_path
    )
    assert dashboard == (
        out / "_dados" / "relatorios" / "dashboard.html"
    )
    text = dashboard.read_text(encoding="utf-8")
    assert "SHORTS_UPLOAD.md" in text
    assert "qa_contact_sheet.png" in text
    hrefs = _re.findall(r'href="([^"]+)"', text)
    assert hrefs
    for href in hrefs:
        assert (dashboard.parent / href).resolve().is_file(), href

    # Legacy layout (no _dados): root-level outputs are preserved.
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    legacy_upload = build_youtube_upload_md(legacy)
    assert legacy_upload == legacy / "YOUTUBE_UPLOAD.md"
    legacy_dashboard = build_project_dashboard_html(legacy)
    assert legacy_dashboard == legacy / "dashboard.html"
````

## File: vf-core/tests/test_fetch_assets.py
````python
"""Opt-in asset fetcher: approved folders + matte weights."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "vf_studio_fetch_assets", _REPO_ROOT / "tools" / "fetch_assets.py"
)
assert _SPEC is not None and _SPEC.loader is not None
fetch_assets = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fetch_assets)


def test_init_approved_and_status(tmp_path: Path) -> None:
    root = tmp_path / "approved"
    payload = fetch_assets.init_approved(root)
    assert payload["ok"] is True
    for kind in ("sfx", "music", "broll"):
        assert (root / kind / "LEIA-ME.txt").is_file()
    (root / "sfx" / "whoosh.wav").write_bytes(b"x" * 10)
    status = fetch_assets.assets_status(root)
    assert status["approved_counts"]["sfx"] == 1
    assert status["approved_counts"]["broll"] == 0


def test_fetch_matte_downloads_atomically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "u2net"
    monkeypatch.setenv("U2NET_HOME", str(home))

    def fake_get(url: str, dest: Path) -> None:
        assert url == fetch_assets.MATTE_URL
        dest.write_bytes(b"m" * 2_000_000)

    payload = fetch_assets.fetch_matte(http_get_fn=fake_get)
    assert payload["ok"] is True
    assert payload["status"] == "downloaded"
    cached = home / fetch_assets.MATTE_FILENAME
    assert cached.is_file()
    assert cached.stat().st_size == 2_000_000
    assert not list(home.glob(".*.tmp"))
    again = fetch_assets.fetch_matte(http_get_fn=fake_get)
    assert again["status"] == "already_cached"


def test_fetch_matte_rejects_tiny_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "u2net_small"
    monkeypatch.setenv("U2NET_HOME", str(home))

    def fake_get(_url: str, dest: Path) -> None:
        dest.write_bytes(b"tiny")

    payload = fetch_assets.fetch_matte(http_get_fn=fake_get)
    assert payload["ok"] is False
    assert payload["error_code"] == "matte_download_invalid"
    assert not (home / fetch_assets.MATTE_FILENAME).is_file()


def test_status_never_downloads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "u2net"))
    status = fetch_assets.assets_status(tmp_path / "approved")
    assert status["matte"]["cached"] is False
    assert not (tmp_path / "u2net").exists()


def test_main_default_creates_folders_and_opens_once(
    tmp_path: Path,
) -> None:
    root = tmp_path / "approved"
    calls: list[Path] = []
    rc = fetch_assets.main(
        ["--approved-root", str(root)],
        open_dir_fn=lambda path: calls.append(path),
    )
    assert rc == 0
    for kind in ("sfx", "music", "broll"):
        assert (root / kind).is_dir()
    assert calls == [root]


def test_main_no_open_and_status_never_open(
    tmp_path: Path,
) -> None:
    root = tmp_path / "approved"
    calls: list[Path] = []
    open_fn = lambda path: calls.append(path)  # noqa: E731
    assert (
        fetch_assets.main(
            ["--approved-root", str(root), "--no-open"],
            open_dir_fn=open_fn,
        )
        == 0
    )
    assert calls == []
    assert (
        fetch_assets.main(
            ["--approved-root", str(root), "--status"],
            open_dir_fn=open_fn,
        )
        == 0
    )
    assert calls == []
    assert (
        fetch_assets.main(
            ["--approved-root", str(root), "--open-folder"],
            open_dir_fn=open_fn,
        )
        == 0
    )
    assert calls == [root]
````

## File: vf-core/tests/test_setup_local.py
````python
from __future__ import annotations

import json
from pathlib import Path

import pytest

from vf_core import setup_local
from vf_core.setup_local import SetupError


def test_setup_local_creates_workspace(tmp_path) -> None:
    target = tmp_path / "projeto"

    summary = setup_local.run(target, create=True)

    assert summary["ok"] is True
    assert (target / "work").is_dir()
    assert (target / "output").is_dir()
    assert (target / "VF_CORE_GUIDE.md").is_file()
    payload = json.loads((target / "vf_core.json").read_text(encoding="utf-8"))
    assert payload["tool"] == "vf-core"
    assert payload["version"] == "1.20.0"
    assert payload["project_dir"] == str(target.resolve())


def test_setup_local_requires_create(tmp_path) -> None:
    with pytest.raises(setup_local.SetupError):
        setup_local.run(tmp_path / "missing")


def test_setup_local_refuses_global_opencode_config() -> None:
    with pytest.raises(setup_local.SetupError):
        setup_local.run(
            setup_local._global_config_dir() / "projeto",
            create=True,
        )


def test_register_mcp_package_preserves_and_refuses_global(
    tmp_path: Path,
) -> None:
    from vf_core.setup_local import register_mcp_package

    target = tmp_path / "project"
    target.mkdir()
    config_path = target / "opencode.json"
    config_path.write_bytes(
        b"\xef\xbb\xbf"
        + json.dumps(
            {
                "mcp": {
                    "other": {
                        "type": "local",
                        "command": ["other-mcp"],
                        "environment": {"KEEP": "1"},
                    },
                    "vf-fake": {
                        "environment": {"CUSTOM": "x"},
                    },
                }
            }
        ).encode("utf-8")
    )
    (target / "AGENTS.md").write_text("# meu guia\n", encoding="utf-8")
    guide = tmp_path / "GUIDE_SOURCE.md"
    guide.write_text("# guia fake\n", encoding="utf-8")
    global_dir = tmp_path / "global"

    summary = register_mcp_package(
        target,
        create=False,
        self_check=True,
        server_name="vf-fake",
        version="9.9.9",
        global_config_dirs_fn=lambda: [global_dir],
        mcp_command_fn=lambda: ["fake-mcp"],
        guide_source_fn=lambda: guide,
        run_self_check_fn=lambda: {"ok": True},
    )

    assert summary["ok"] is True
    raw = config_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    payload = json.loads(raw.decode("utf-8-sig"))
    assert payload["mcp"]["other"]["command"] == ["other-mcp"]
    entry = payload["mcp"]["vf-fake"]
    assert entry["command"] == ["fake-mcp"]
    assert entry["environment"]["CUSTOM"] == "x"
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert entry["environment"]["PYTHONIOENCODING"] == "utf-8"
    assert (target / "opencode.json.bak").is_file()
    assert (target / "AGENTS.md").read_text(
        encoding="utf-8"
    ) == "# meu guia\n"
    assert (target / "VF_FAKE_GUIDE.md").is_file()
    assert summary["self_check"] == {"ok": True}

    with pytest.raises(SetupError, match="global_config_forbidden"):
        register_mcp_package(
            global_dir / "inside",
            create=True,
            server_name="vf-fake",
            version="9.9.9",
            global_config_dirs_fn=lambda: [global_dir],
            mcp_command_fn=lambda: ["fake-mcp"],
            guide_source_fn=lambda: guide,
        )

    broken_target = tmp_path / "broken"
    broken_target.mkdir()
    broken_config = broken_target / "opencode.json"
    broken_config.write_text("{broken", encoding="utf-8")
    with pytest.raises(SetupError):
        register_mcp_package(
            broken_target,
            server_name="vf-fake",
            version="9.9.9",
            global_config_dirs_fn=lambda: [global_dir],
            mcp_command_fn=lambda: ["fake-mcp"],
            guide_source_fn=lambda: guide,
        )
    assert broken_config.read_text(encoding="utf-8") == "{broken"
    assert not (broken_target / "opencode.json.bak").exists()


def test_setup_local_public_helpers(tmp_path: Path) -> None:
    import vf_core
    from vf_core.setup_local import (
        build_mcp_uv_command,
        default_global_config_dirs,
        find_package_guide,
        find_package_project_root,
    )

    assert vf_core.__version__ == "1.20.0"
    root = find_package_project_root(
        Path(vf_core.__file__), "vf-core"
    )
    assert root is not None
    assert (root / "pyproject.toml").is_file()
    assert find_package_project_root(
        Path(vf_core.__file__), "nao-existe"
    ) is None

    command = build_mcp_uv_command(root, "vf-motion-mcp")
    assert command[:3] == ["uv", "run", "--project"]
    assert command[-1] == "vf-motion-mcp"
    fallback = build_mcp_uv_command(None, "vf-motion-mcp")
    assert fallback[1:3] == ["-m", "vf_motion.mcp_server"]

    dirs = default_global_config_dirs()
    assert dirs
    assert all(isinstance(d, Path) for d in dirs)

    pkg = tmp_path / "pkg"
    (pkg / "src" / "vf_x").mkdir(parents=True)
    (pkg / "AGENTS.md").write_text("# guide", encoding="utf-8")
    guide = find_package_guide(pkg / "src" / "vf_x" / "setup_local.py")
    assert guide == pkg / "AGENTS.md"
````

## File: vf-core/tests/test_studio_setup.py
````python
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from tools import vf_studio_setup  # noqa: E402


def _fake_workspace(tmp_path: Path) -> Path:
    root = tmp_path / "vf-studio"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        REPO_ROOT / "mcp_registry.json",
        root / "mcp_registry.json",
    )
    for name, guide in (
        ("vf-cut", "vf-cut/AGENTS.md"),
        ("vf-captions", "vf-captions/AGENTS.md"),
        ("vf-broll", "vf-broll/AGENTS.md"),
        ("vf-audio", "vf-audio/AGENTS.md"),
        ("vf-shorts", "vf-shorts/AGENTS.md"),
        ("vf-motion", "vf-motion/AGENTS.md"),
    ):
        project = root / name
        project.mkdir()
        guide_path = root / guide
        guide_path.parent.mkdir(parents=True, exist_ok=True)
        guide_path.write_text(
            f"# {name} guide\n",
            encoding="utf-8",
        )
    registry = json.loads(
        (root / "mcp_registry.json").read_text(encoding="utf-8")
    )
    for recipe in registry.get("recipes", []):
        source = REPO_ROOT / str(recipe["source"])
        destination = root / str(recipe["source"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_file():
            destination.write_text(
                source.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        else:
            destination.write_text(
                f"# {recipe['name']}\n",
                encoding="utf-8",
            )
    return root


def test_registry_has_all_packages_and_mcps() -> None:
    registry = vf_studio_setup.load_registry(REPO_ROOT)
    package_names = {
        package["name"] for package in registry["packages"]
    }
    assert package_names == {
        "vf-core",
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    }
    assert {
        mcp["name"] for mcp in registry["mcps"]
    } == {
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    }
    extras = {
        package["name"]: package["extras"]
        for package in registry["packages"]
    }
    assert extras["vf-core"] == ["asr", "vision"]
    assert extras["vf-cut"] == ["align"]
    assert extras["vf-captions"] == ["asr", "align"]
    assert extras["vf-broll"] == []
    assert extras["vf-audio"] == []
    assert extras["vf-shorts"] == []
    assert extras["vf-motion"] == ["matte"]
    assert registry["profiles"] == {
        "all": [
            "vf-cut",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-shorts",
            "vf-motion",
        ],
        "youtube": [
            "vf-cut",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-motion",
        ],
        "shorts": [
            "vf-cut",
            "vf-captions",
            "vf-broll",
            "vf-audio",
            "vf-shorts",
        ],
        "minimal": ["vf-cut", "vf-captions"],
    }
    for names in registry["profiles"].values():
        assert "vf-cut" in names
    assert [recipe["name"] for recipe in registry["recipes"]] == [
        "teste-completo",
        "decupar",
        "youtube",
        "shorts",
        "paula-simples",
        "paula-full",
        "dark-channel",
        "tech-demo",
        "news-rapido",
        "aula-limpa",
        "short-viral",
        "short-demo",
        "short-split-broll",
        "short-dark",
    ]
    assert registry["recipes"][0]["source"] == (
        "recipes/teste_completo.md"
    )


def test_sync_and_health_commands_cover_all_packages() -> None:
    commands: list[list[str]] = []

    def runner(
        command: list[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    vf_studio_setup.sync_packages(REPO_ROOT, runner=runner)
    vf_studio_setup.health_packages(REPO_ROOT, runner=runner)
    sync_commands = [
        command for command in commands if command[1] == "sync"
    ]
    health_commands = [
        command
        for command in commands
        if command[1] == "run" and command[-1] == "health"
    ]
    assert len(sync_commands) == 7
    assert len(health_commands) == 7
    assert sync_commands[0][-1] == "vision"
    assert "asr" in sync_commands[0]
    assert "align" in sync_commands[1]
    assert sync_commands[2][-1] == "align"
    assert "asr" in sync_commands[2]
    assert "--extra" not in sync_commands[3]
    assert "--extra" not in sync_commands[4]
    assert "--extra" not in sync_commands[5]
    assert sync_commands[6][-1] == "matte"
    assert {
        "vf-core",
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    } == {command[-2] for command in health_commands}


def test_register_mcps_preserves_vf_cut_and_builds_guides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "project"
    target.mkdir()
    (target / "opencode.json").write_text(
        "\ufeff"
        + json.dumps(
            {"mcp": {"vf-cut": {"type": "local", "command": ["old"]}}}
        ),
        encoding="utf-8",
    )
    summary = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert summary["ok"] is True
    assert summary["backup"]
    assert set(summary["mcps"]) == {
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-shorts",
        "vf-motion",
    }
    assert summary["profile"] == "all"
    assert [recipe["name"] for recipe in summary["recipes"]] == [
        "teste-completo",
        "decupar",
        "youtube",
        "shorts",
        "paula-simples",
        "paula-full",
        "dark-channel",
        "tech-demo",
        "news-rapido",
        "aula-limpa",
        "short-viral",
        "short-demo",
        "short-split-broll",
        "short-dark",
    ]
    for _recipe_name in (
        "paula-simples",
        "paula-full",
        "dark-channel",
        "tech-demo",
        "news-rapido",
        "aula-limpa",
        "short-viral",
        "short-demo",
        "short-split-broll",
        "short-dark",
    ):
        assert (
            target / ".opencode" / "commands" / f"{_recipe_name}.md"
        ).is_file()
        assert (
            target / "MCP_GUIDES" / f"{_recipe_name}.md"
        ).is_file()
    payload = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in payload["mcp"]
    entry = payload["mcp"]["vf-captions"]
    assert entry["type"] == "local"
    assert entry["enabled"] is True
    assert entry["command"][0] == "uv"
    assert str(workspace / "vf-captions") in entry["command"]
    broll = payload["mcp"]["vf-broll"]
    assert broll["type"] == "local"
    assert broll["enabled"] is True
    assert str(workspace / "vf-broll") in broll["command"]
    assert broll["environment"]["PYTHONUTF8"] == "1"
    audio = payload["mcp"]["vf-audio"]
    assert audio["type"] == "local"
    assert audio["enabled"] is True
    assert str(workspace / "vf-audio") in audio["command"]
    assert audio["environment"]["PYTHONUTF8"] == "1"
    shorts_entry = payload["mcp"]["vf-shorts"]
    assert shorts_entry["type"] == "local"
    assert str(workspace / "vf-shorts") in shorts_entry["command"]
    motion_entry = payload["mcp"]["vf-motion"]
    assert motion_entry["type"] == "local"
    assert str(workspace / "vf-motion") in motion_entry["command"]
    assert "matte" in motion_entry["command"]
    assert entry["environment"]["PYTHONUTF8"] == "1"
    assert (target / "AGENTS.md").is_file()
    agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert "/teste-completo" in agents_text
    assert "MCP_GUIDES/teste-completo.md" in agents_text
    assert (target / "MCP_GUIDES" / "vf-cut-AGENTS.md").is_file()
    assert (
        target / "MCP_GUIDES" / "vf-captions-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-broll-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-audio-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-shorts-AGENTS.md"
    ).is_file()
    assert (
        target / "MCP_GUIDES" / "vf-motion-AGENTS.md"
    ).is_file()
    for recipe_name in (
        "teste-completo",
        "decupar",
        "youtube",
        "shorts",
    ):
        assert (
            target / "MCP_GUIDES" / f"{recipe_name}.md"
        ).is_file()
        recipe_command_path = (
            target / ".opencode" / "commands" / f"{recipe_name}.md"
        )
        assert recipe_command_path.is_file()
        assert recipe_command_path.read_text(
            encoding="utf-8"
        ).startswith("---\ndescription: ")
    recipe_guide = target / "MCP_GUIDES" / "teste-completo.md"
    assert recipe_guide.is_file()
    assert "vf-audio" in recipe_guide.read_text(encoding="utf-8")
    recipe_command = (
        target / ".opencode" / "commands" / "teste-completo.md"
    )
    assert recipe_command.is_file()
    command_text = recipe_command.read_text(encoding="utf-8")
    assert command_text.startswith("---\ndescription: ")
    assert "teste completo de todos os MCPs instalados" in command_text
    # v2.7: _write_config preserves an existing UTF-8 BOM.
    assert (target / "opencode.json").read_bytes().startswith(
        b"\xef\xbb\xbf"
    )
    second = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert second["ok"] is True
    assert (target / "AGENTS.md").is_file()


def test_quick_test_and_dry_run_install(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    workspace = _fake_workspace(tmp_path)
    summary = vf_studio_setup.create_quick_test(workspace)
    assert summary["quick_test_dir"] == str(
        (workspace / "TesteRapido").resolve()
    )
    assert (
        workspace / "TesteRapido" / "opencode.json"
    ).is_file()
    assert (workspace / "TesteRapido" / "LEIA-ME.txt").is_file()
    for recipe_name in (
        "teste-completo",
        "decupar",
        "youtube",
        "shorts",
    ):
        assert (
            workspace
            / "TesteRapido"
            / "MCP_GUIDES"
            / f"{recipe_name}.md"
        ).is_file()
        assert (
            workspace
            / "TesteRapido"
            / ".opencode"
            / "commands"
            / f"{recipe_name}.md"
        ).is_file()
    quick_payload = json.loads(
        (workspace / "TesteRapido" / "opencode.json").read_text(
            encoding="utf-8-sig"
        )
    )
    assert "vf-cut" in quick_payload["mcp"]
    assert "vf-audio" in quick_payload["mcp"]
    assert "/teste-completo" in (
        workspace / "TesteRapido" / "LEIA-ME.txt"
    ).read_text(encoding="utf-8")
    assert (
        workspace
        / "TesteRapido"
        / "MCP_GUIDES"
        / "teste-completo.md"
    ).is_file()
    assert (
        workspace
        / "TesteRapido"
        / ".opencode"
        / "commands"
        / "teste-completo.md"
    ).is_file()

    commands: list[list[str]] = []

    def runner(
        command: list[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    result = vf_studio_setup.install_all(
        REPO_ROOT,
        runner=runner,
        quick_test=False,
    )
    assert result["ok"] is True
    assert len(result["synced"]) == 7
    assert len(result["health"]) == 7


def test_register_mcps_refuses_global_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    global_dir = home / ".config" / "opencode"
    global_dir.mkdir(parents=True)
    with pytest.raises(
        vf_studio_setup.SetupError,
        match="global_config_forbidden",
    ):
        vf_studio_setup.register_mcps(
            global_dir,
            root=REPO_ROOT,
            create=True,
        )


def test_unified_bats_and_wrappers_contract() -> None:
    installer = (REPO_ROOT / "instalar_vf_studio.bat").read_text(
        encoding="utf-8"
    )
    preparer = (
        REPO_ROOT / "preparar_pasta_vf_studio.bat"
    ).read_text(encoding="utf-8")
    lowered = installer.lower()
    for token in (
        "setlocal enabledelayedexpansion",
        'cd /d "%~dp0"',
        'set "pythonutf8=1"',
        'set "pythonioencoding=utf-8"',
        "where uv",
        "taskkill /f /im vf-cut-mcp.exe",
        "taskkill /f /im vf-captions-mcp.exe",
        "taskkill /f /im vf-broll-mcp.exe",
        "taskkill /f /im vf-audio-mcp.exe",
        "taskkill /f /im vf-shorts-mcp.exe",
        "taskkill /f /im vf-motion-mcp.exe",
        "vf-studio v3.7.0",
        "where ffmpeg",
        "where ffprobe",
        "winget install gyan.ffmpeg",
        "vf_studio_setup.py",
        "install",
        "preparar_pasta_vf_studio.bat",
        "pause",
    ):
        assert token.lower() in lowered
    prepared = preparer.lower()
    assert "%~1" in preparer
    assert "set /p" in prepared
    assert 'set "target_dir=%target_dir:"=%"' in prepared
    assert ":strip_slash" in prepared
    assert "vf_studio_setup.py" in prepared
    assert "prepare" in prepared
    assert "pause" in prepared
    assert "--profile" in preparer
    assert "PROFILE" in preparer
    assert "vf-studio v3.7.0" in preparer

    for package, version, root_bat, root_prepare in (
        ("vf-core", "v1.20.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-cut", "v5.5.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-captions", "v1.19.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-broll", "v1.20.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-audio", "v1.19.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-shorts", "v1.18.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
        ("vf-motion", "v1.18.0", "instalar_vf_studio.bat", "preparar_pasta_vf_studio.bat"),
    ):
        install_wrapper = (
            REPO_ROOT / package / f"instalar_{package.replace('-', '_')}.bat"
        ).read_text(encoding="utf-8")
        prepare_wrapper = (
            REPO_ROOT
            / package
            / f"preparar_pasta_{package.replace('-', '_')}.bat"
        ).read_text(encoding="utf-8")
        assert version in install_wrapper
        assert version in prepare_wrapper
        assert root_bat in install_wrapper.lower()
        assert root_prepare in prepare_wrapper.lower()
        assert "call" in install_wrapper.lower()
        assert "call" in prepare_wrapper.lower()
    assert "vf-studio v3.7.0" in preparer


def test_register_recipes_preserve_custom_agents_and_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    workspace = _fake_workspace(tmp_path)
    target = tmp_path / "project"
    target.mkdir()
    custom_agents = "# meu guia customizado\n"
    (target / "AGENTS.md").write_text(custom_agents, encoding="utf-8")
    other_command = target / ".opencode" / "commands" / "meu-comando.md"
    other_command.parent.mkdir(parents=True)
    other_command.write_text("# comando do usuário\n", encoding="utf-8")

    summary = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert summary["ok"] is True
    assert summary["agents_md"] is None
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == (
        custom_agents
    )
    assert other_command.read_text(encoding="utf-8") == (
        "# comando do usuário\n"
    )
    assert (
        target / "MCP_GUIDES" / "teste-completo.md"
    ).is_file()
    assert (
        target / ".opencode" / "commands" / "teste-completo.md"
    ).is_file()


def test_register_mcps_fails_closed_when_project_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    workspace = _fake_workspace(tmp_path)
    shutil.rmtree(workspace / "vf-audio")
    target = tmp_path / "project"
    target.mkdir()
    with pytest.raises(
        vf_studio_setup.SetupError,
        match="missing_registered_mcp",
    ):
        vf_studio_setup.register_mcps(
            target,
            root=workspace,
            create=True,
        )
    assert not (target / "opencode.json").exists()


def test_recipe_covers_every_registered_mcp() -> None:
    registry = vf_studio_setup.load_registry(REPO_ROOT)
    recipe_text = (
        REPO_ROOT / "recipes" / "teste_completo.md"
    ).read_text(encoding="utf-8")
    for mcp in registry["mcps"]:
        assert mcp["name"] in recipe_text
        prefix = mcp["name"].removeprefix("vf-")
        assert f"{prefix}_health" in recipe_text
    assert "/teste-completo" in recipe_text
    assert "teste_completo_out" in recipe_text
    assert "density_sec=45.0" in recipe_text
    assert "pair_video_and_image=True" in recipe_text
    assert "1 vídeo e 1 imagem para cada 45 segundos" in recipe_text
    assert "<stem>_final.kdenlive" in recipe_text
    assert "_final.kdenlive" in recipe_text
    assert "validate-project" in recipe_text
    assert "CREDITS.md" in recipe_text
    assert "allow_vocals=False" in recipe_text
    assert "cut_health(probe_aligner=True)" in recipe_text
    assert "export_blocked == false" in recipe_text
    assert "smart_max_moments=0" in recipe_text
    assert "stages/" in recipe_text
    assert "short_01" in recipe_text
    assert "short_02" in recipe_text
    assert "short_03" in recipe_text
    assert 'dialogue_mode="auto"' in recipe_text
    assert "motion_apply" in recipe_text
    assert "shorts_create" in recipe_text
    # v2.2.0/v2.3.0 guards retained; v2.4.0 consolidation guards below.
    assert (
        'style_rotation=["editorial_gold", "cyber_neon", '
        '"cinema_pill", "mono_terminal", "opus_punch"]'
        in recipe_text
    )
    assert "candidate_id" in recipe_text
    assert "camera_fx" in recipe_text
    assert "motion_suggest_camera_fx" in recipe_text
    assert "blur_bg" in recipe_text
    assert "uv run --project" in recipe_text
    assert "qa-sheet" in recipe_text
    assert "add_trim_clips" in recipe_text
    assert "add_discard_clip_ids" in recipe_text
    assert "complete == true" in recipe_text
    assert "post_glossary_candidates == []" in recipe_text
    assert 'bottom_fit_mode="blur_bg"' in recipe_text
    # Per-item fields must never be written as top-level apply arguments.
    for line in recipe_text.splitlines():
        lowered = line.casefold()
        if "broll_apply(" in lowered:
            assert "fade_in_sec=" not in lowered
            assert "fade_out_sec=" not in lowered
        if "audio_apply(" in lowered or "audio_apply`" in lowered:
            assert "duck_gain_db=" not in lowered
            assert "base_gain_db=" not in lowered
            assert "loop=" not in lowered
    # v2.3.0 consolidation guards: isolated pools, cleanup tools,
    # directed QA sheet and persisted motion result.
    assert "broll_pool" in recipe_text
    assert "audio_pool" in recipe_text
    assert "broll_cleanup_unused" in recipe_text
    assert "audio_cleanup_unused" in recipe_text
    assert "--job-state" in recipe_text
    assert "motion_apply_result.json" in recipe_text
    assert "generate_qa_sheet" in recipe_text
    assert "--timeout 0" in recipe_text


def test_register_mcps_profiles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    minimal_workspace = _fake_workspace(tmp_path / "min-case")
    minimal_target = tmp_path / "min-case" / "project"
    minimal_target.mkdir()
    minimal = vf_studio_setup.register_mcps(
        minimal_target,
        root=minimal_workspace,
        create=True,
        profile="minimal",
    )
    assert minimal["profile"] == "minimal"
    assert set(minimal["mcps"]) == {"vf-cut", "vf-captions"}
    minimal_payload = json.loads(
        (minimal_target / "opencode.json").read_text(
            encoding="utf-8-sig"
        )
    )
    assert set(minimal_payload["mcp"]) == {
        "vf-cut",
        "vf-captions",
    }

    youtube_workspace = _fake_workspace(tmp_path / "yt-case")
    youtube_target = tmp_path / "yt-case" / "project"
    youtube_target.mkdir()
    youtube = vf_studio_setup.register_mcps(
        youtube_target,
        root=youtube_workspace,
        create=True,
        profile="youtube",
    )
    assert set(youtube["mcps"]) == {
        "vf-cut",
        "vf-captions",
        "vf-broll",
        "vf-audio",
        "vf-motion",
    }
    assert "vf-cut" in youtube["mcps"]

    bad_workspace = _fake_workspace(tmp_path / "bad-case")
    bad_target = tmp_path / "bad-case" / "project"
    bad_target.mkdir()
    with pytest.raises(
        vf_studio_setup.SetupError,
        match="unknown_profile",
    ):
        vf_studio_setup.register_mcps(
            bad_target,
            root=bad_workspace,
            create=True,
            profile="invalido",
        )
    assert not (bad_target / "opencode.json").exists()


def test_register_mcps_with_versioned_vf_cut_bundle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    workspace = _fake_workspace(tmp_path / "versioned-case")
    versioned = workspace / "vf-cut-4.4.1"
    shutil.move(str(workspace / "vf-cut"), str(versioned))
    (versioned / "pyproject.toml").write_text(
        '[project]\nname = "vf-cut"\nversion = "4.4.1"\n',
        encoding="utf-8",
    )
    resolved = vf_studio_setup._resolve_package_dir(
        workspace,
        "vf-cut",
    )
    assert resolved == versioned

    target = tmp_path / "versioned-case" / "project"
    target.mkdir()
    summary = vf_studio_setup.register_mcps(
        target,
        root=workspace,
        create=True,
    )
    assert summary["ok"] is True
    assert "vf-cut" in summary["mcps"]
    payload = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8-sig")
    )
    assert "vf-cut" in payload["mcp"]
    assert str(versioned) in payload["mcp"]["vf-cut"]["command"]
    guide_copy = target / "MCP_GUIDES" / "vf-cut-AGENTS.md"
    assert guide_copy.is_file()
    assert "# vf-cut guide" in guide_copy.read_text(encoding="utf-8")

    newest = workspace / "vf-cut-4.5.0"
    newest.mkdir()
    (newest / "pyproject.toml").write_text(
        '[project]\nname = "vf-cut"\nversion = "4.5.0"\n',
        encoding="utf-8",
    )
    (newest / "AGENTS.md").write_text(
        "# vf-cut guide 4.5.0\n",
        encoding="utf-8",
    )
    assert vf_studio_setup._resolve_package_dir(
        workspace,
        "vf-cut",
    ) == newest
    second_target = tmp_path / "versioned-case" / "project2"
    second_target.mkdir()
    second = vf_studio_setup.register_mcps(
        second_target,
        root=workspace,
        create=True,
    )
    assert second["ok"] is True
    second_payload = json.loads(
        (second_target / "opencode.json").read_text(
            encoding="utf-8-sig"
        )
    )
    assert str(newest) in second_payload["mcp"]["vf-cut"]["command"]
    assert "4.5.0" in (
        second_target / "MCP_GUIDES" / "vf-cut-AGENTS.md"
    ).read_text(encoding="utf-8")

    with pytest.raises(
        vf_studio_setup.SetupError,
        match="package_dir_missing: vf-inexistente",
    ):
        vf_studio_setup._resolve_package_dir(
            workspace,
            "vf-inexistente",
        )


def test_v24_root_organization_artifacts() -> None:
    assert (REPO_ROOT / "configurar_apis.bat").is_file()
    assert (REPO_ROOT / "tools" / "configure_apis.py").is_file()
    assert (REPO_ROOT / "docs" / "APIS_E_CHAVES.md").is_file()
    assert (REPO_ROOT / "docs" / "THEMES.md").is_file()
    assert (REPO_ROOT / "themes" / "bernardes_ai.json").is_file()
    assert (REPO_ROOT / "themes" / "canal_principal.json").is_file()
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "\n.env\n" in gitignore
    assert "!.env.example" in gitignore

    recipe_text = (
        REPO_ROOT / "recipes" / "teste_completo.md"
    ).read_text(encoding="utf-8")
    for fragment in (
        "dashboard",
        "clean-cache",
        "diagonal_kb",
        "micro_drift",
        "line_chart",
        "theme=\"bernardes_ai\"",
        "broll_pool",
        "audio_pool",
        # v2.6.0 consolidation guards.
        "broll_search_batch",
        "anchor_word",
        "at_sec",
        "max_duration_sec",
        "5 animações HTML",
        "lower_third",
        "kpi_counter",
        "comparison_table",
        "timeline_steps",
        "attributions_complete",
        "has_alpha == true",
        "no máximo 2 passadas de ASR",
        "matte_model_not_cached_sign_only_fallback",
    ):
        assert fragment in recipe_text, fragment
    # Cache cleanup only after the Shorts stage.
    assert recipe_text.index("clean-cache") > recipe_text.index(
        "shorts_create"
    )
    # v2.8.0 consolidation guards.
    for fragment in (
        "voice_polish",
        "tight_adaptive",
        "variable_pacing",
        "broll_apply_review",
        "youtube-pack",
        "channel_profile",
        "align_peak",
        "music_tracks",
    ):
        assert fragment in recipe_text, fragment
    for recipe_name in (
        "teste_completo.md",
        "youtube.md",
        "shorts.md",
        "decupar.md",
    ):
        lowered = (
            REPO_ROOT / "recipes" / recipe_name
        ).read_text(encoding="utf-8").casefold()
        assert not re.search(r"\bresolve\b", lowered), recipe_name
        assert "premiere" not in lowered, recipe_name
        assert "recut" not in lowered, recipe_name
    assert (REPO_ROOT / "channels" / "bernardes_ai.json").is_file()
    assert (REPO_ROOT / "channels" / "canal_principal.json").is_file()
    assert (REPO_ROOT / "docs" / "CHANNELS.md").is_file()


def test_studio_setup_write_config_preserves_bom_no_tmp(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "opencode.json"
    config_path.write_bytes(
        b"\xef\xbb\xbf" + b'{"mcp": {}}'
    )
    vf_studio_setup._write_config(config_path, {"mcp": {"x": {}}})
    raw = config_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    payload = json.loads(raw.decode("utf-8-sig"))
    assert payload == {"mcp": {"x": {}}}
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(tmp_path.glob(".*.tmp")) == []


def test_recipe_v290_pipeline_order_and_terms() -> None:
    recipe = (
        REPO_ROOT / "recipes" / "teste_completo.md"
    ).read_text(encoding="utf-8")
    # Canonical order: cut -> broll -> motion -> audio -> captions.
    order = [
        recipe.index("## Etapa 1 — `vf-cut`"),
        recipe.index("## Etapa 2 — `vf-broll`"),
        recipe.index("## Etapa 3 — `vf-motion`"),
        recipe.index("## Etapa 4 — `vf-audio`"),
        recipe.index("## Etapa 5 — `vf-captions`"),
        recipe.index("## Etapa 6 — `vf-shorts`"),
        recipe.index("## Etapa 7 — Validação final"),
    ]
    assert order == sorted(order)
    for fragment in (
        "anchor_text",
        "enforce_reading_time",
        "screen_speaker_split",
        "allow_attribution",
        "--summary",
        "shared_cache_dir",
        "pre_roll_sec=0.15",
        "dialogue_a1_norm.wav",
    ):
        assert fragment in recipe, fragment
    # Motion renders directly via motion_apply (no duplicated
    # standalone graphic renders), audio before captions.
    assert "`motion_render_graphic` duplicado" in recipe
    assert "motion_apply` direto" in recipe
    assert recipe.index("voice_polish") < recipe.index(
        "## Etapa 5 — `vf-captions`"
    )

    youtube = (
        REPO_ROOT / "recipes" / "youtube.md"
    ).read_text(encoding="utf-8")
    youtube_order = [
        youtube.index("**B-roll (`vf-broll`)**"),
        youtube.index("**Motion (`vf-motion`)**"),
        youtube.index("**Áudio (`vf-audio`)**"),
        youtube.index("**Legendas (`vf-captions`)**"),
        youtube.index("**Validação (`vf-core`)**"),
    ]
    assert youtube_order == sorted(youtube_order)
    for fragment in (
        "anchor_text",
        "enforce_reading_time",
        "allow_attribution",
        "--summary",
        "screen_speaker_split",
    ):
        assert fragment in youtube or fragment in recipe, fragment
    assert "screen_speaker_split" in (
        REPO_ROOT / "recipes" / "shorts.md"
    ).read_text(encoding="utf-8")
    assert "~/.vf-studio/.env" in (
        REPO_ROOT / "docs" / "APIS_E_CHAVES.md"
    ).read_text(encoding="utf-8")

    # Old plan files removed in the v2.9.0/v2.10.0 cleanups.
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.7.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.8.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.9.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.10.0.md").exists()
    # v2.11.0 consolidation guards.
    assert (REPO_ROOT / "docs" / "MIDIA_APROVADA.md").is_file()
    for fragment in ("align_scope", "source_mode", "editorial_checks"):
        assert fragment in recipe, fragment
    # v2.12.0 consolidation guards.
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.11.0.md").exists()
    assert (REPO_ROOT / "baixar_assets.bat").is_file()
    assert (REPO_ROOT / "tools" / "fetch_assets.py").is_file()
    for fragment in (
        "scene-map",
        "extract-thumbnails",
    ):
        assert fragment in recipe, fragment
    assert (
        "locate_phrase" in recipe or "anchor_phrase" in recipe
    )
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.12.0.md").exists()
    assert not (REPO_ROOT / "PLAN-vf-studio-v2.13.0.md").exists()
    # v2.14.0 consolidation guards (strict again after v3.5.0).
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))
    # v3.0.0 consolidation guards.
    repomix_config = REPO_ROOT / "repomix.config.json"
    assert repomix_config.is_file()
    _repomix = json.loads(repomix_config.read_text(encoding="utf-8"))
    _patterns = _repomix.get("ignore", {}).get("customPatterns", [])
    assert "releases/**" in _patterns
    assert not any("src" in pattern for pattern in _patterns)
    for _main_recipe in ("teste_completo.md", "youtube.md"):
        _recipe_text = (
            REPO_ROOT / "recipes" / _main_recipe
        ).read_text(encoding="utf-8")
        assert "cache-status" in _recipe_text
        assert "_dados" in _recipe_text
    for _short_recipe in sorted(
        (REPO_ROOT / "recipes").glob("short_*.md")
    ):
        _short_text = _short_recipe.read_text(encoding="utf-8")
        assert "centralizada" not in _short_text
        assert "lower_third" in _short_text
    # v3.1.0 consolidation guards.
    _src_config_path = REPO_ROOT / "repomix.src.config.json"
    assert _src_config_path.is_file()
    _src_config = json.loads(
        _src_config_path.read_text(encoding="utf-8")
    )
    assert _src_config["output"]["filePath"] == (
        "releases/repomix-vf-studio-v3.7.0-src.md"
    )
    _src_patterns = _src_config.get("ignore", {}).get(
        "customPatterns", []
    )
    assert "**/tests/**" in _src_patterns
    assert "releases/**" in _src_patterns
    assert "*/src/**/*.py" in _src_config.get("include", [])
    for _long_name in (
        "aula_limpa.md",
        "dark_channel.md",
        "news_rapido.md",
        "paula_full.md",
        "paula_simples.md",
        "tech_demo.md",
    ):
        _long_text = (
            REPO_ROOT / "recipes" / _long_name
        ).read_text(encoding="utf-8")
        assert "apresentador centralizado nos Shorts" not in _long_text
    for _short_name in (
        "short_dark.md",
        "short_demo.md",
        "short_split_broll.md",
        "short_viral.md",
    ):
        _short_full = (
            REPO_ROOT / "recipes" / _short_name
        ).read_text(encoding="utf-8")
        assert "_dados/relatorios/qa_contact_sheet.png" in _short_full
    _viral_text = (
        REPO_ROOT / "recipes" / "short_viral.md"
    ).read_text(encoding="utf-8")
    assert "sem loop excessivo" not in _viral_text
    # v3.3.0 consolidation guards.
    for _split_config_name, _split_file in (
        (
            "repomix.src-core-cut.config.json",
            "releases/repomix-vf-studio-v3.7.0-src-core-cut.md",
        ),
        (
            "repomix.src-media.config.json",
            "releases/repomix-vf-studio-v3.7.0-src-media.md",
        ),
    ):
        _split_path = REPO_ROOT / _split_config_name
        assert _split_path.is_file()
        _split_cfg = json.loads(
            _split_path.read_text(encoding="utf-8")
        )
        assert _split_cfg["output"]["filePath"] == _split_file
    assert "sem tapar o rosto" not in _viral_text
    assert _viral_text.index("**B-roll") < _viral_text.index(
        "**Motion"
    )
    for _qa_name in (
        "short_viral.md",
        "short_demo.md",
        "short_split_broll.md",
        "short_dark.md",
        "shorts.md",
    ):
        _qa_text = (
            REPO_ROOT / "recipes" / _qa_name
        ).read_text(encoding="utf-8")
        assert "qa-sheet" in _qa_text
        _legendas_pos = _qa_text.find("Legendas")
        if _legendas_pos < 0:
            _legendas_pos = _qa_text.index("captions_generate")
        assert _qa_text.index("qa-sheet") > _legendas_pos
    for _full_name in (
        "teste_completo.md",
        "youtube.md",
        "shorts.md",
        "decupar.md",
    ):
        _full_text = (
            REPO_ROOT / "recipes" / _full_name
        ).read_text(encoding="utf-8")
        assert "_dados/relatorios/qa_contact_sheet.png" in _full_text
        assert "reuse-or-status" in _full_text
        assert "cache-prune" in _full_text
    for fragment in (
        "motion_status",
        "qa_contact_sheet.png",
        "auto_apply_safe_actions",
        "cross_stage_duplicate_sources",
        "caption_size=\"media\"",
        "caption_position=\"bottom\"",
        "media",
        "grande",
        "lower_third",
        "refresh_downstream",
    ):
        assert fragment in recipe, fragment
    decupar = (
        REPO_ROOT / "recipes" / "decupar.md"
    ).read_text(encoding="utf-8")
    assert 'align_scope="all_kept"' in decupar
    channels_doc = (
        REPO_ROOT / "docs" / "CHANNELS.md"
    ).read_text(encoding="utf-8")
    assert "local_broll_dir" in channels_doc
    # v3.4.0 consolidation guards: native subtitle sidecar, dados
    # artifact paths and scene_map preflight in the recipes.
    for _recipe_file in sorted(
        (REPO_ROOT / "recipes").glob("*.md")
    ):
        _recipe_body = _recipe_file.read_text(encoding="utf-8")
        assert ".kdenlive.ass" in _recipe_body, _recipe_file.name
    for fragment in (
        "_dados/revisao/broll_candidates.html",
        "_dados/relatorios/thumbnails/thumbnails_sheet.png",
        "_dados/relatorios/YOUTUBE_UPLOAD.md",
        "has_face && !is_screen_recording && !in_corner",
        "~12–15 s/gráfico",
        "audio_sfx_repeated_same_file",
        "text_behind_segment_not_presenter_face",
    ):
        assert fragment in recipe, fragment
    _shorts_text = (
        REPO_ROOT / "recipes" / "shorts.md"
    ).read_text(encoding="utf-8")
    assert "pip_corner_risk_avoid_full_face_or_split" in _shorts_text
    assert "screen_frac >= 0.35" in _shorts_text
    # v3.4.1 consolidation guards: uncompressed split Repomixes,
    # vf-cut AGENTS naming and per-short post-caption QA sheet.
    for _split_name in (
        "repomix.src-core-cut.config.json",
        "repomix.src-media.config.json",
    ):
        _split_cfg = json.loads(
            (REPO_ROOT / _split_name).read_text(encoding="utf-8")
        )
        assert _split_cfg["output"]["compress"] is False
    _cut_agents = (
        REPO_ROOT / "vf-cut" / "AGENTS.md"
    ).read_text(encoding="utf-8")
    assert "<video_stem>_kdenlive.kdenlive" not in _cut_agents
    _etapa6 = recipe[
        recipe.index("## Etapa 6") : recipe.index("## Etapa 7")
    ]
    for _num in (1, 2, 3):
        assert (
            f"qa-sheet teste_completo_out/short_0{_num}/"
            f"short_0{_num}.kdenlive"
            in _etapa6
        )
    assert "~1–2 min" not in youtube


def test_v350_consolidation_guards() -> None:
    offenders: list[str] = []
    for path in sorted(REPO_ROOT.glob("*/src/**/*.py")):
        text = path.read_text(encoding="utf-8")
        if '"-vsync"' in text or "'-vsync'" in text:
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == []

    recipe = (REPO_ROOT / "recipes" / "teste_completo.md").read_text(
        encoding="utf-8"
    )
    assert 'caption_size="media"' in recipe
    assert 'caption_position="bottom"' in recipe
    etapa6 = recipe[recipe.index("## Etapa 6") : recipe.index("## Etapa 7")]
    assert etapa6.count('caption_size="grande"') >= 3
    assert etapa6.count('caption_position="lower_third"') >= 3
    short_demo = (REPO_ROOT / "recipes" / "short_demo.md").read_text(
        encoding="utf-8"
    )
    assert 'caption_size="grande"' in short_demo
    assert 'caption_position="lower_third"' in short_demo
    for name in ("teste_completo.md", "youtube.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(encoding="utf-8")
        assert "_dados/revisao/review.html" not in body
        assert "_dados/revisao/review_broll.html" in body

    baixar = (REPO_ROOT / "baixar_assets.bat").read_text(encoding="utf-8")
    assert 'for %%I in ("%~dp0.") do set "ROOT=%%~fI"' in baixar
    assert r'"%ROOT%\vf-core"' in baixar
    assert r'"%ROOT%\tools\fetch_assets.py"' in baixar

    expected_configs = {
        "repomix.config.json": "releases/repomix-vf-studio-v3.7.0.md",
        "repomix.src.config.json": "releases/repomix-vf-studio-v3.7.0-src.md",
        "repomix.src-core-cut.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-core-cut.md"
        ),
        "repomix.src-media.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-media.md"
        ),
    }
    for name, target in expected_configs.items():
        config = json.loads(
            (REPO_ROOT / name).read_text(encoding="utf-8")
        )
        assert config["output"]["filePath"] == target
        if "src-" in name:
            assert config["output"]["compress"] is False
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))


def test_v360_consolidation_guards() -> None:
    recipe = (REPO_ROOT / "recipes" / "teste_completo.md").read_text(
        encoding="utf-8"
    )
    etapa6 = recipe[recipe.index("## Etapa 6") : recipe.index("## Etapa 7")]
    for number in (1, 2, 3):
        expected = (
            f"qa-sheet teste_completo_out/short_0{number}/"
            f"short_0{number}.kdenlive --output-dir "
            f"teste_completo_out/short_0{number}"
        )
        assert expected in etapa6
    for qa_line in etapa6.splitlines():
        if "vf-core qa-sheet" in qa_line and "teste_completo_out/short_" in qa_line:
            assert "--output-dir" in qa_line

    for name in ("shorts.md", "short_viral.md", "short_demo.md",
                 "short_split_broll.md", "short_dark.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(encoding="utf-8")
        normalized = " ".join(body.split())
        assert "vf-core qa-sheet" in normalized
        assert "--output-dir <pasta-do-short>" in normalized

    for name in ("teste_completo.md", "decupar.md", "youtube.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(encoding="utf-8")
        assert "text_corrections={...}" in body, name
        assert "cut_export" in body, name
        assert "3ª" in body or "terceira" in body, name
        assert "0.5 s" in body, name
        assert "1.0 s" in body, name
        assert "palavra-alvo" in body, name

    for path in sorted(REPO_ROOT.glob("*/src/**/*.py")):
        text = path.read_text(encoding="utf-8")
        assert '"-vsync"' not in text and "'-vsync'" not in text
    for split_name in (
        "repomix.src-core-cut.config.json",
        "repomix.src-media.config.json",
    ):
        cfg = json.loads(
            (REPO_ROOT / split_name).read_text(encoding="utf-8")
        )
        assert "v3.7.0" in cfg["output"]["filePath"]
        assert cfg["output"]["compress"] is False
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))


def test_write_config_retries_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os as _os

    target = tmp_path / "opencode.json"
    target.write_text("{}", encoding="utf-8")
    original_replace = _os.replace
    attempts = {"count": 0}

    def flaky_replace(src, dst):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise PermissionError(5, "Access is denied")
        return original_replace(src, dst)

    monkeypatch.setattr(_os, "replace", flaky_replace)
    vf_studio_setup._write_config(target, {"mcp": {"x": {}}})
    payload = json.loads(target.read_text(encoding="utf-8-sig"))
    assert payload == {"mcp": {"x": {}}}
    assert attempts["count"] == 3
    assert list(tmp_path.glob("*.tmp")) == []


def test_v370_consolidation_guards() -> None:
    for path in sorted(REPO_ROOT.glob("*/src/**/*.py")):
        text = path.read_text(encoding="utf-8")
        assert "-vsync" not in text, path
    recipe = (REPO_ROOT / "recipes" / "teste_completo.md").read_text(
        encoding="utf-8"
    )
    normalized_recipe = " ".join(recipe.split())
    assert "audio_search_batch" in recipe
    assert (
        "vf-core organize-output <pasta-de-saida> --dry-run"
        in normalized_recipe
    )
    assert 'avoid_screen_recording=True' in recipe
    assert 'update_mode="merge"' in recipe
    assert 'shorts_create(layout="split_screen")' in recipe
    assert "bottom_media_paths" in recipe
    assert "broll.json" in recipe
    for name in ("teste_completo.md", "youtube.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(
            encoding="utf-8"
        )
        normalized_body = " ".join(body.split())
        assert "audio_search_batch" in body, name
        assert (
            "vf-core organize-output <pasta-de-saida> --dry-run"
            in normalized_body
        ), name
        assert 'avoid_screen_recording=True' in body, name
    for name in ("shorts.md", "short_split_broll.md"):
        body = (REPO_ROOT / "recipes" / name).read_text(
            encoding="utf-8"
        )
        assert "broll.json" in body, name
        assert "bottom_media_paths" in body, name
    expected_configs = {
        "repomix.config.json": "releases/repomix-vf-studio-v3.7.0.md",
        "repomix.src.config.json": "releases/repomix-vf-studio-v3.7.0-src.md",
        "repomix.src-core-cut.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-core-cut.md"
        ),
        "repomix.src-media.config.json": (
            "releases/repomix-vf-studio-v3.7.0-src-media.md"
        ),
    }
    for name, target in expected_configs.items():
        config = json.loads(
            (REPO_ROOT / name).read_text(encoding="utf-8")
        )
        assert config["output"]["filePath"] == target
        if "src-core-cut" in name or "src-media" in name:
            assert config["output"]["compress"] is False
    assert not list(REPO_ROOT.glob("PLAN-vf-studio-*.md"))
````

## File: vf-core/instalar_vf_core.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-core v1.20.0 - wrapper do instalador unificado vf-studio
if not exist "%ROOT%\instalar_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\instalar_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-core/preparar_pasta_vf_core.bat
````batch
@echo off
setlocal
chcp 65001 >nul
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
echo vf-core v1.20.0 - wrapper do preparador unificado vf-studio
if not exist "%ROOT%\preparar_pasta_vf_studio.bat" (
    echo ERRO: pacote isolado detectado. Use o bundle vf-studio unificado.
    pause
    exit /b 1
)
call "%ROOT%\preparar_pasta_vf_studio.bat" %*
exit /b %errorlevel%
````

## File: vf-core/pyproject.toml
````toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vf-core"
version = "1.20.0"
description = "Shared media, transcript and review primitives for VF tools"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "numpy>=1.26",
    "pillow>=10",
    "pydantic>=2.8",
]

[project.optional-dependencies]
asr = ["faster-whisper>=1.1"]
vision = ["opencv-python-headless>=4.10,<5"]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "ruff>=0.8",
]

[project.scripts]
vf-core = "vf_core.cli:main"

[tool.hatch.build.targets.wheel]
packages = ["src/vf_core"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"

[tool.ruff]
line-length = 100
target-version = "py311"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["vf_core"]
````

## File: vf-core/README.md
````markdown
# vf-core v1.20.0

Biblioteca compartilhada de primitivas de mídia, contratos de transcrição e
revisão para as ferramentas VF.

## Instalação e preparação

O fluxo oficial é o instalador unificado da raiz
(`instalar_vf_studio.bat`), que sincroniza `vf-core[asr]`, `vf-cut[align]` e
`vf-captions[asr]`, valida os três e cria `TesteRapido/` com todos os MCPs.
Os bats deste pacote são wrappers de compatibilidade.

O `vf-core` é instalado e preparado separadamente do `vf-cut`.

1. **Instalar o core (uma única vez):**
   dê duplo clique em `instalar_vf_core.bat`.
   O script instala/valida `uv`, roda `uv sync --extra asr`, verifica
   FFmpeg/ffprobe e executa `vf-core health`.

2. **Preparar uma pasta de trabalho:**
   ```bat
   preparar_pasta_vf_core.bat "C:\Edicao\MeuProjetoCore"
   ```
   A pasta recebe `work/`, `output/`, `vf_core.json` e
   `VF_CORE_GUIDE.md`. O script não registra MCP e não altera
   `~/.config/opencode/`.

## Escopo

- Contratos Pydantic universais (`EditedTranscript`, `StageManifest`, `JobState`)
- FFmpeg/ffprobe seguros, NVENC, fontes isoladas, loudness e leitura WAV
- Transcrição dual `2C`, `review.html` e verificador visual de sincronia
- Temas de marca (`BrandTheme`), cache de busca 24 h, `dashboard.html`
  do projeto e limpeza de caches não referenciados
- CLI `vf-core`

## Comandos

```bash
vf-core health
vf-core check-transcript video.mp4 --transcript edited_transcript.json
vf-core themes
vf-core dashboard ./saida --job-state ./work/job_state.json
vf-core clean-cache ./saida --dry-run
vf-core validate-project ./saida/video_final.kdenlive --job-state ./work/job_state.json
vf-core qa-sheet ./saida/video_final.kdenlive --output-dir ./saida --job-state ./work/job_state.json --timeout 0
```

## Desenvolvimento

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
```
````
