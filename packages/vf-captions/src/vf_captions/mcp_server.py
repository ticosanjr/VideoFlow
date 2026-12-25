# ruff: noqa: E402
"""FastMCP server for selective Kdenlive captions."""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-captions-mcp",), module_name=__name__)

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from pydantic import ValidationError
from vf_core import __version__ as vf_core_version
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    read_json_model,
)
from vf_core.env import configure_clean_cli
from vf_core.mcp_common import (
    base_media_health,
    build_tool_guard,
)
from vf_core.mcp_protocol import install_mcp_error_middleware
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

mcp = FastMCP("vf-captions", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)

_FIX_HINTS = {
    "missing_caption_input": ("Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."),
    "unknown_caption_preset": (
        "Use auto, editorial_gold, opus_punch, cyber_neon, cinema_pill, "
        "mono_terminal, minimal_clean, viral_box, studio_serif, bold_impact, "
        "podcast_warm, crimson_alert, mint_glass, obsidian_amber, "
        "royal_electric, emerald_dark, sunset_coral, ivory_editorial, "
        "lavender_night, yt_clean, yt_bold_karaoke, yt_minimal_box, "
        "short_opus_yellow, short_opus_green ou short_clean_white."
    ),
    "overlapping_caption_ranges": ("Envie ranges sem sobreposição, ordenados por start_sec."),
    "missing_caption_ranges": ("Informe ranges=[...] ou use caption_mode full/first_30s/smart."),
    "invalid_first_seconds": "Use first_seconds > 0.",
    "invalid_caption_size": "Use caption_size pequena, media ou grande.",
    "invalid_caption_position": "Use caption_position bottom, lower_third ou center.",
    "invalid_highlight_mode": "Use highlight_mode active_word ou karaoke_fill.",
    "invalid_align_mode": "Use align_words off, auto ou ctc.",
    "invalid_smart_params": ("Revise os parâmetros numéricos do seletor smart."),
    "invalid_chunker_params": (
        "Revise tail_linger/min_last_word/expansão e limites de linha."
    ),
    "invalid_replay_spec": (
        "Regere as legendas; replay_spec contém chave ou tipo inválido."
    ),
    "captions_replay_spec_missing": (
        "Gere as legendas uma vez para gravar o replay_spec em manifests/captions.json."
    ),
    "aligner_unavailable": ("Instale vf-captions[align] ou use align_words off/auto."),
    "empty_ass_events": ("Ajuste os ranges/preset: nenhuma palavra caiu nas faixas."),
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/allow_fallback_asr=True."
    ),
    "asr_dependency_missing": ("Instale vf-captions[asr]/vf-core[asr] ou forneça o transcript."),
    "invalid_transcript_schema": ("Regere o edited_transcript.json ou confira schema_version."),
    "melt_not_found": ("Instale Kdenlive ou defina VF_MELT_PATH para render opt-in."),
    "output_file_locked": ("Feche o arquivo no player/editor e tente novamente."),
    "validation_error": "Revise os parâmetros da tool e os caminhos.",
    "media_error": "Confira FFmpeg/ffprobe, mídia e caminhos informados.",
}


tool_guard = build_tool_guard(_FIX_HINTS)


def _health_payload(work_dir: str = "") -> dict[str, Any]:
    base = base_media_health(work_dir)
    return {
        **base,
        "version": __version__,
        "vf_core_version": vf_core_version,
        "preset_fonts_status": preset_fonts_status(),
        "asr_available": (importlib.util.find_spec("faster_whisper") is not None),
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


def _load_transcript_and_job(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> tuple[EditedTranscript, JobState | None, Path | None]:
    if not job_state_path and not video_path:
        raise ValueError("missing_caption_input")
    if job_state_path:
        job_path = Path(job_state_path).expanduser()
        job: JobState | None = None
        try:
            job = read_json_model(job_path, JobState)
        except (OSError, ValueError, ValidationError):
            if not transcript_path:
                raise
        raw = transcript_path or (
            job.edited_transcript_path if job is not None else ""
        )
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            candidate = job_path.parent / path
            if (
                not candidate.is_file()
                and job is not None
                and str(job.project_dir).strip()
            ):
                fallback = Path(job.project_dir).expanduser() / path
                if fallback.is_file():
                    candidate = fallback
            path = candidate
        return _read_transcript(path), job, job_path
    video = Path(video_path).expanduser().resolve()
    if transcript_path:
        return _read_transcript(Path(transcript_path).expanduser()), None, None
    transcript, _ = resolve_transcript(
        video,
        work_dir=video.parent,
    )
    return transcript, None, None


@tool_guard
def captions_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, fonts, ASR and package versions."""
    return _health_payload(work_dir)


@mcp.tool
def captions_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, fonts, ASR and package versions."""
    return captions_health_impl(work_dir)


@tool_guard
def captions_presets_impl(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    include_legacy: bool = False,
) -> dict[str, Any]:
    """List the elegant caption presets by orientation."""
    presets = list_presets(
        orientation,
        include_legacy=include_legacy,
    )
    return {
        "ok": True,
        "orientation": orientation,
        "include_legacy": include_legacy,
        "presets": [preset.model_dump(mode="json") for preset in presets],
    }


@mcp.tool
def captions_presets(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    include_legacy: bool = False,
) -> dict[str, Any]:
    """List the elegant caption presets by orientation."""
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
    caption_position: Literal["", "bottom", "lower_third", "center"] = "",
    size_rotation: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a Kdenlive-first caption project without intermediate MP4.

    Sem caption_size/caption_position explícitos: 16:9 usa media+bottom e
    9:16 usa grande+lower_third; overrides explícitos sempre vencem.
    """
    result = generate_captions_project(
        output_dir=Path(output_dir),
        job_state_path=(Path(job_state_path) if job_state_path else None),
        video_path=Path(video_path) if video_path else None,
        transcript_path=(Path(transcript_path) if transcript_path else None),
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
    caption_position: Literal["", "bottom", "lower_third", "center"] = "",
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
    transcript, job, job_path = _load_transcript_and_job(
        job_state_path,
        video_path,
        transcript_path,
    )
    suggest_kwargs: dict[str, Any] = {}
    if job is not None and job_path is not None:
        profile = None
        profile_name = str(getattr(job, "channel_profile", "") or "")
        if profile_name:
            try:
                profile = load_channel_profile(
                    profile_name,
                    search_from=job_path.resolve().parent,
                )
            except (OSError, ValueError, ValidationError):
                profile = None
        if profile is not None:
            suggest_kwargs["captions_per_minute"] = (
                profile.smart_captions_per_min
            )
        suggest_kwargs["blocked_windows"] = _occupancy_windows(
            job,
            job_path,
            ("V3", "V4"),
            "motion",
        )
        allow_over = bool(
            getattr(profile, "captions_allow_over_broll", False)
        )
        suggest_kwargs["soft_windows"] = (
            []
            if allow_over
            else _occupancy_windows(job, job_path, ("V2",), "broll")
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
    total = sum(moment.end_sec - moment.start_sec for moment in moments)
    duration = transcript.edited_duration_sec
    return {
        "ok": True,
        "moments": [moment.model_dump(mode="json") for moment in moments],
        "suggested_ranges": [
            {
                "start_sec": moment.start_sec,
                "end_sec": moment.end_sec,
                "preset": moment.preset,
            }
            for moment in moments
        ],
        "hook_count": sum(1 for moment in moments if moment.is_hook),
        "total_captioned_sec": total,
        "coverage_ratio": (total / duration if duration > 0 else 0.0),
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
    if "pytest" not in sys.modules:
        configure_mcp_stdio_guard()
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
