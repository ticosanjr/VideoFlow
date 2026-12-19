"""FastMCP server for selective Kdenlive captions."""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
from collections.abc import Callable
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from vf_core import __version__ as vf_core_version
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
)
from vf_core.env import configure_clean_cli
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from vf_core.mcp_common import load_job_transcript
from vf_core.melt import find_melt
from vf_core.nvenc import probe_nvenc
from vf_core.profiles import load_channel_profile
from vf_core.transcript import resolve_transcript

from . import __version__
from .aligner import aligner_status
from .pipeline import (
    _occupancy_windows,
    generate_captions_project,
    render_captions_kdenlive,
)
from .presets import list_presets, preset_fonts_status
from .smart_selector import select_smart_caption_ranges

mcp = FastMCP("vf-captions", version=__version__)

_FIX_HINTS = {
    "missing_caption_input": (
        "Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."
    ),
    "unknown_caption_preset": (
        "Use auto, yt_clean, yt_bold_karaoke, yt_minimal_box, "
        "short_opus_yellow, short_opus_green ou short_clean_white."
    ),
    "overlapping_caption_ranges": (
        "Envie ranges sem sobreposição, ordenados por start_sec."
    ),
    "missing_caption_ranges": (
        "Informe ranges=[...] ou use caption_mode full/first_30s/smart."
    ),
    "invalid_first_seconds": "Use first_seconds > 0.",
    "aligner_unavailable": (
        "Instale vf-captions[align] ou use align_words off/auto."
    ),
    "empty_ass_events": (
        "Ajuste os ranges/preset: nenhuma palavra caiu nas faixas."
    ),
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/"
        "allow_fallback_asr=True."
    ),
    "asr_dependency_missing": (
        "Instale vf-captions[asr]/vf-core[asr] ou forneça o transcript."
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
        return "media_error"
    if isinstance(exc, PermissionError):
        return "output_file_locked"
    message = str(exc)
    for code in (
        "missing_caption_input",
        "unknown_caption_preset",
        "overlapping_caption_ranges",
        "missing_caption_ranges",
        "invalid_first_seconds",
        "aligner_unavailable",
        "empty_ass_events",
        "transcript_not_found",
        "asr_dependency_missing",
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
    return {
        "ok": bool(ffmpeg and ffprobe),
        "version": __version__,
        "vf_core_version": vf_core_version,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "melt_path": str(melt) if melt is not None else None,
        "melt_ok": melt is not None,
        "nvenc": nvenc_payload,
        "preset_fonts_status": preset_fonts_status(),
        "asr_available": (
            importlib.util.find_spec("faster_whisper") is not None
        ),
        "aligner": aligner_status(),
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


def _read_transcript(path: Path) -> EditedTranscript:
    if not path.is_file():
        raise FileNotFoundError("transcript_not_found")
    try:
        return read_json_model(path, EditedTranscript)
    except ValueError as exc:
        raise ValueError("invalid_transcript_schema") from exc


def _suggest_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> EditedTranscript:
    if not job_state_path and not video_path:
        raise ValueError("missing_caption_input")
    if job_state_path:
        if not transcript_path:
            loaded = load_job_transcript(job_state_path)
            if loaded is not None:
                return loaded
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = job_path.parent / path
        return _read_transcript(path)
    video = Path(video_path).expanduser().resolve()
    if transcript_path:
        return _read_transcript(Path(transcript_path).expanduser())
    transcript, _ = resolve_transcript(
        video,
        work_dir=video.parent,
    )
    return transcript


@tool_guard
def captions_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, fonts, ASR and package versions."""
    return _health_payload()


@mcp.tool
def captions_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, fonts, ASR and package versions."""
    return captions_health_impl(work_dir)


@tool_guard
def captions_presets_impl(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    include_legacy: bool = False,
) -> dict[str, Any]:
    """List the five elegant caption presets by orientation."""
    presets = list_presets(
        orientation,
        include_legacy=include_legacy,
    )
    return {
        "ok": True,
        "orientation": orientation,
        "include_legacy": include_legacy,
        "presets": [
            preset.model_dump(mode="json") for preset in presets
        ],
    }


@mcp.tool
def captions_presets(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    include_legacy: bool = False,
) -> dict[str, Any]:
    """List the five elegant caption presets by orientation."""
    return captions_presets_impl(orientation, include_legacy)


@tool_guard
def captions_generate_impl(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    preset: str = "auto",
    ranges: list[dict[str, Any]] | None = None,
    caption_mode: Literal[
        "",
        "full",
        "first_30s",
        "smart",
        "ranges",
    ] = "",
    first_seconds: float = 30.0,
    smart_max_moments: int = 0,
    smart_max_coverage: float = 0.28,
    min_gap_sec: float = 18.0,
    smart_hook_window_sec: float = 30.0,
    smart_hook_preset: str = "",
    style_rotation: list[str] | None = None,
    highlight_mode: Literal["active_word", "karaoke_fill"] = "active_word",
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    align_words: Literal["off", "auto", "ctc"] = "off",
    language: str = "pt",
    glossary: list[str] | None = None,
    allow_fallback_asr: bool = True,
    project_name: str = "",
    text_corrections: dict[str, str] | None = None,
    exclude_terms: list[str] | None = None,
    theme: str = "",
    theme_path: str = "",
    channel_profile: str = "",
    allow_over_broll: bool | None = None,
    caption_size: Literal["", "pequena", "media", "grande"] = "",
    caption_position: Literal[
        "", "bottom", "lower_third", "center"
    ] = "",
    size_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a Kdenlive-first caption project without intermediate MP4.

    Sem caption_size/caption_position explícitos: 16:9 usa media+bottom e
    9:16 usa grande+lower_third; overrides explícitos sempre vencem.
    """
    result = generate_captions_project(
        output_dir=Path(output_dir),
        job_state_path=(
            Path(job_state_path) if job_state_path else None
        ),
        video_path=Path(video_path) if video_path else None,
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        preset=preset,
        ranges=ranges or (),
        caption_mode=caption_mode or None,
        first_seconds=first_seconds,
        smart_max_moments=smart_max_moments,
        smart_max_coverage=smart_max_coverage,
        min_gap_sec=min_gap_sec,
        smart_hook_window_sec=smart_hook_window_sec,
        smart_hook_preset=smart_hook_preset,
        highlight_mode=highlight_mode,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        tail_linger_sec=tail_linger_sec,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        align_words=align_words,
        language=language,
        glossary=glossary or (),
        allow_fallback_asr=allow_fallback_asr,
        project_name=project_name,
        text_corrections=text_corrections,
        exclude_terms=exclude_terms,
        theme=theme,
        theme_path=theme_path,
        channel_profile=channel_profile,
        allow_over_broll=allow_over_broll,
        caption_size=caption_size or None,
        caption_position=caption_position or None,
        size_rotation=size_rotation or (),
        style_rotation=style_rotation or (),
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def captions_generate(
    output_dir: str,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    preset: str = "auto",
    ranges: list[dict[str, Any]] | None = None,
    caption_mode: Literal[
        "",
        "full",
        "first_30s",
        "smart",
        "ranges",
    ] = "",
    first_seconds: float = 30.0,
    smart_max_moments: int = 0,
    smart_max_coverage: float = 0.28,
    min_gap_sec: float = 18.0,
    smart_hook_window_sec: float = 30.0,
    smart_hook_preset: str = "",
    style_rotation: list[str] | None = None,
    highlight_mode: Literal["active_word", "karaoke_fill"] = "active_word",
    max_words_per_line: int = 0,
    max_lines: int = 0,
    uppercase: bool | None = None,
    tail_linger_sec: float = 0.22,
    min_last_word_sec: float = 0.22,
    timing_offset_ms: int = 0,
    align_words: Literal["off", "auto", "ctc"] = "off",
    language: str = "pt",
    glossary: list[str] | None = None,
    allow_fallback_asr: bool = True,
    project_name: str = "",
    text_corrections: dict[str, str] | None = None,
    exclude_terms: list[str] | None = None,
    theme: str = "",
    theme_path: str = "",
    channel_profile: str = "",
    allow_over_broll: bool | None = None,
    caption_size: Literal["", "pequena", "media", "grande"] = "",
    caption_position: Literal[
        "", "bottom", "lower_third", "center"
    ] = "",
    size_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a Kdenlive-first caption project without intermediate MP4.

    Sem caption_size/caption_position explícitos: 16:9 usa media+bottom e
    9:16 usa grande+lower_third; overrides explícitos sempre vencem.
    """
    return captions_generate_impl(
        output_dir=output_dir,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        preset=preset,
        ranges=ranges,
        caption_mode=caption_mode,
        first_seconds=first_seconds,
        smart_max_moments=smart_max_moments,
        smart_max_coverage=smart_max_coverage,
        min_gap_sec=min_gap_sec,
        smart_hook_window_sec=smart_hook_window_sec,
        smart_hook_preset=smart_hook_preset,
        highlight_mode=highlight_mode,
        max_words_per_line=max_words_per_line,
        max_lines=max_lines,
        uppercase=uppercase,
        tail_linger_sec=tail_linger_sec,
        min_last_word_sec=min_last_word_sec,
        timing_offset_ms=timing_offset_ms,
        align_words=align_words,
        language=language,
        glossary=glossary,
        allow_fallback_asr=allow_fallback_asr,
        project_name=project_name,
        text_corrections=text_corrections,
        style_rotation=style_rotation,
        exclude_terms=exclude_terms,
        theme=theme,
        theme_path=theme_path,
        channel_profile=channel_profile,
        allow_over_broll=allow_over_broll,
        caption_size=caption_size,
        caption_position=caption_position,
        size_rotation=size_rotation,
    )


@tool_guard
def captions_suggest_smart_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    hook_window_sec: float = 30.0,
    max_moments: int = 0,
    max_coverage_ratio: float = 0.28,
    min_gap_sec: float = 18.0,
    hook_preset: str = "opus_punch",
    body_preset: str = "editorial_gold",
    style_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Suggest smart caption moments without writing project files."""
    transcript = _suggest_transcript(
        job_state_path,
        video_path,
        transcript_path,
    )
    suggest_kwargs: dict[str, Any] = {}
    if job_state_path:
        _job_path = Path(job_state_path).expanduser()
        try:
            _job = read_json_model(_job_path, JobState)
        except Exception:  # noqa: BLE001 - windows are best-effort
            _job = None
        if _job is not None:
            _profile = None
            _profile_name = str(
                getattr(_job, "channel_profile", "") or ""
            )
            if _profile_name:
                try:
                    _profile = load_channel_profile(
                        _profile_name,
                        search_from=_job_path.resolve().parent,
                    )
                except Exception:  # noqa: BLE001 - unknown profile: defaults
                    _profile = None
            if _profile is not None:
                suggest_kwargs["captions_per_minute"] = (
                    _profile.smart_captions_per_min
                )
            suggest_kwargs["blocked_windows"] = _occupancy_windows(
                _job, _job_path, ("V3", "V4"), "motion"
            )
            _allow_over = bool(
                getattr(_profile, "captions_allow_over_broll", False)
            )
            suggest_kwargs["soft_windows"] = (
                []
                if _allow_over
                else _occupancy_windows(
                    _job, _job_path, ("V2",), "broll"
                )
            )
    moments = select_smart_caption_ranges(
        transcript,
        hook_window_sec=hook_window_sec,
        max_moments=max_moments,
        max_coverage_ratio=max_coverage_ratio,
        min_gap_sec=min_gap_sec,
        hook_preset=hook_preset,
        body_preset=body_preset,
        style_rotation=style_rotation or (),
        **suggest_kwargs,
    )
    total = sum(
        moment.end_sec - moment.start_sec for moment in moments
    )
    duration = transcript.edited_duration_sec
    return {
        "ok": True,
        "moments": [
            moment.model_dump(mode="json") for moment in moments
        ],
        "suggested_ranges": [
            {
                "start_sec": moment.start_sec,
                "end_sec": moment.end_sec,
                "preset": moment.preset,
            }
            for moment in moments
        ],
        "hook_count": sum(
            1 for moment in moments if moment.is_hook
        ),
        "total_captioned_sec": total,
        "coverage_ratio": (
            total / duration if duration > 0 else 0.0
        ),
    }


@mcp.tool
def captions_suggest_smart(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    hook_window_sec: float = 30.0,
    max_moments: int = 0,
    max_coverage_ratio: float = 0.28,
    min_gap_sec: float = 18.0,
    hook_preset: str = "opus_punch",
    body_preset: str = "editorial_gold",
    style_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Suggest smart caption moments without writing project files."""
    return captions_suggest_smart_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        hook_window_sec=hook_window_sec,
        max_moments=max_moments,
        max_coverage_ratio=max_coverage_ratio,
        min_gap_sec=min_gap_sec,
        hook_preset=hook_preset,
        body_preset=body_preset,
        style_rotation=style_rotation,
    )


@tool_guard
def captions_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a caption .kdenlive to MP4 explicitly via melt."""
    result = render_captions_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def captions_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a caption .kdenlive to MP4 explicitly via melt."""
    return captions_render_impl(
        kdenlive_path,
        output_mp4_path,
        mode,
        use_nvenc,
        auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-captions-mcp")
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
