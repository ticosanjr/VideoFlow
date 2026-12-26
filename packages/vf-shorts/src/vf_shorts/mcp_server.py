# ruff: noqa: E402
"""FastMCP server for 9:16 Shorts projects."""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-shorts-mcp",), module_name=__name__)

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
    load_job_transcript,
)
from vf_core.mcp_protocol import install_mcp_error_middleware
from vf_core.scene_map import load_scene_map
from vf_core.transcript import locate_phrase, resolve_transcript

from . import __version__
from .hook_selector import suggest_short_hooks
from .pipeline import (
    _discover_job_broll_media,
    create_short_project,
    render_short_kdenlive,
)

mcp = FastMCP("vf-shorts", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)

_FIX_HINTS = {
    "missing_short_input": ("Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."),
    "invalid_short_name": (
        "Use short_name com até 64 caracteres [A-Za-z0-9._-], sem barras ou '..'."
    ),
    "invalid_short_bounds": ("Use end_sec > start_sec dentro da duração editada do vídeo."),
    "invalid_split_ratio": "Use split_ratio entre 0.15 e 0.85.",
    "invalid_hook_duration_bounds": "Use 0 < min_duration_sec <= max_duration_sec.",
    "invalid_hook_separation": "Use min_separation_sec >= 0.",
    "invalid_source_mode": ("Use source_mode='from_long_job' ou 'standalone_vertical'."),
    "standalone_vertical_requires_portrait_video": (
        "Use um vídeo 9:16 (altura > largura) no modo standalone_vertical."
    ),
    "invalid_pip_corner": ("Use pip_corner top_left, top_right, bottom_left ou bottom_right."),
    "invalid_face_pip_clip": (
        "Confira a mídia de origem do rosto para o layout broll_with_face_pip."
    ),
    "invalid_speaker_x_hint": "Use speaker_x_hint entre 0.0 e 1.0.",
    "invalid_bottom_fit_mode": 'Use bottom_fit_mode "cover" ou "blur_bg".',
    "short_bottom_media_missing": ("Confira bottom_media_path: o arquivo precisa existir."),
    "short_bottom_media_too_short": (
        "Use mídia inferior com duração suficiente para o Short."
    ),
    "short_bottom_media_loop_exceeded": (
        "Aumente max_loop_repeats ou use mídia inferior mais longa."
    ),
    "faceless_broll_requires_media": (
        "Informe bottom_media_path/bottom_media_paths para faceless_broll."
    ),
    "missing_source_transcript": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/transcript_path."
    ),
    "short_output_collides_with_parent_job": (
        "Use um output_dir diferente do project_dir do job de origem."
    ),
    "subtitle_not_found": "Confira subtitle_ass_path informado.",
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/transcript_path."
    ),
    "invalid_transcript_schema": ("Regere o edited_transcript.json ou confira schema_version."),
    "melt_not_found": ("Instale Kdenlive ou defina VF_MELT_PATH para render opt-in."),
    "output_file_locked": ("Feche o arquivo no player/editor e tente novamente."),
    "validation_error": "Revise os parâmetros da tool e os caminhos.",
    "media_decode_failed": (
        "Não foi possível decodificar frames do vídeo via OpenCV ou FFmpeg."
    ),
    "media_error": "Confira FFmpeg/ffprobe, mídia e caminhos informados.",
}


tool_guard = build_tool_guard(_FIX_HINTS)


def _health_payload(work_dir: str = "") -> dict[str, Any]:
    base = base_media_health(work_dir)
    opencv_version: str | None = None
    if importlib.util.find_spec("cv2") is not None:
        try:
            import cv2

            opencv_version = str(cv2.__version__)
        except (ImportError, OSError, RuntimeError):
            opencv_version = None
    return {
        **base,
        "version": __version__,
        "vf_core_version": vf_core_version,
        "opencv_version": opencv_version,
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


def _load_transcript_and_job(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> tuple[EditedTranscript, JobState | None]:
    if not job_state_path and not video_path:
        raise ValueError("missing_short_input")
    if job_state_path:
        job_path = Path(job_state_path).expanduser()
        job = read_json_model(job_path, JobState)
        if not transcript_path:
            loaded = load_job_transcript(job)
            if loaded is not None:
                return loaded, job
        raw = transcript_path or job.edited_transcript_path
        if not raw:
            raise FileNotFoundError("transcript_not_found")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            candidate = job_path.parent / path
            if not candidate.is_file() and job.project_dir:
                project_candidate = Path(job.project_dir).expanduser() / path
                if project_candidate.is_file():
                    candidate = project_candidate
            path = candidate
        if not path.is_file():
            raise FileNotFoundError("transcript_not_found")
        try:
            return read_json_model(path, EditedTranscript), job
        except ValueError as exc:
            raise ValueError("invalid_transcript_schema") from exc
    video = Path(video_path).expanduser().resolve()
    transcript, _ = resolve_transcript(
        video,
        transcript_path=(Path(transcript_path) if transcript_path else None),
        work_dir=video.parent,
    )
    return transcript, None


def _load_transcript(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> EditedTranscript:
    transcript, _job = _load_transcript_and_job(
        job_state_path,
        video_path,
        transcript_path,
    )
    return transcript


@tool_guard
def shorts_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, OpenCV and package versions."""
    return _health_payload(work_dir)


@mcp.tool
def shorts_health(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, OpenCV and package versions."""
    return shorts_health_impl(work_dir)


@tool_guard
def shorts_suggest_hooks_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_hooks: int = 5,
    min_duration_sec: float = 25.0,
    max_duration_sec: float = 55.0,
) -> dict[str, Any]:
    """Suggest viral hook windows for Shorts from the transcript."""
    transcript, job = _load_transcript_and_job(
        job_state_path,
        video_path,
        transcript_path,
    )
    scene_map = None
    if job is not None:
        try:
            scene_map = load_scene_map(job)
        except (OSError, ValueError, ValidationError):
            scene_map = None
    hooks = suggest_short_hooks(
        transcript,
        max_hooks=max_hooks,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        scene_map=scene_map,
    )
    return {
        "ok": True,
        "hooks": [hook.model_dump(mode="json") for hook in hooks],
        "hook_count": len(hooks),
    }


@mcp.tool
def shorts_suggest_hooks(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_hooks: int = 5,
    min_duration_sec: float = 25.0,
    max_duration_sec: float = 55.0,
) -> dict[str, Any]:
    """Suggest viral hook windows for Shorts from the transcript."""
    return shorts_suggest_hooks_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_hooks=max_hooks,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
    )


@tool_guard
def shorts_create_impl(
    output_dir: str,
    start_sec: float | None = None,
    end_sec: float | None = None,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    scene_map_path: str = "",
    layout: Literal[
        "auto",
        "full_face",
        "split_screen",
        "screen_speaker_split",
        "faceless_broll",
        "broll_with_face_pip",
    ] = "full_face",
    bottom_media_path: str = "",
    bottom_media_paths: list[str] | None = None,
    bottom_media_start_sec: float = 0.0,
    bottom_fit_mode: Literal["cover", "blur_bg"] = "cover",
    subtitle_ass_path: str = "",
    track_face: bool = True,
    speaker_x_hint: float | None = None,
    generate_qa_sheet: bool = False,
    qa_timeout_sec: float = 0.0,
    split_ratio: float = 0.50,
    max_loop_repeats: float | None = None,
    short_name: str = "short_01",
    source_mode: Literal["from_long_job", "standalone_vertical"] = ("from_long_job"),
    pip_corner: str = "bottom_right",
    shared_cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Create a 9:16 Short Kdenlive project without generating MP4."""
    effective_bottom_media_path = bottom_media_path
    effective_bottom_media_paths = bottom_media_paths
    if (
        layout in {"split_screen", "faceless_broll", "broll_with_face_pip"}
        and not effective_bottom_media_path
        and not effective_bottom_media_paths
        and job_state_path
    ):
        _job_path = Path(job_state_path).expanduser()
        if _job_path.is_file() and _job_path.suffix.lower() == ".json":
            _job = read_json_model(_job_path, JobState)
            _discovered = _discover_job_broll_media(_job_path, _job)
            if _discovered:
                effective_bottom_media_paths = _discovered
    result = create_short_project(
        output_dir=Path(output_dir),
        start_sec=start_sec,
        end_sec=end_sec,
        job_state_path=(Path(job_state_path) if job_state_path else None),
        video_path=(Path(video_path) if video_path else None),
        transcript_path=(Path(transcript_path) if transcript_path else None),
        scene_map_path=(Path(scene_map_path) if scene_map_path else None),
        layout=layout,
        bottom_media_path=effective_bottom_media_path,
        bottom_media_paths=effective_bottom_media_paths,
        bottom_media_start_sec=bottom_media_start_sec,
        bottom_fit_mode=bottom_fit_mode,
        subtitle_ass_path=subtitle_ass_path,
        track_face=track_face,
        speaker_x_hint=speaker_x_hint,
        generate_qa_sheet=generate_qa_sheet,
        qa_timeout_sec=qa_timeout_sec,
        split_ratio=split_ratio,
        max_loop_repeats=max_loop_repeats,
        short_name=short_name,
        source_mode=source_mode,
        pip_corner=pip_corner,
        shared_cache_dir=shared_cache_dir,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def shorts_create(
    output_dir: str,
    start_sec: float | None = None,
    end_sec: float | None = None,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    scene_map_path: str = "",
    layout: Literal[
        "auto",
        "full_face",
        "split_screen",
        "screen_speaker_split",
        "faceless_broll",
        "broll_with_face_pip",
    ] = "full_face",
    bottom_media_path: str = "",
    bottom_media_paths: list[str] | None = None,
    bottom_media_start_sec: float = 0.0,
    bottom_fit_mode: Literal["cover", "blur_bg"] = "cover",
    subtitle_ass_path: str = "",
    track_face: bool = True,
    speaker_x_hint: float | None = None,
    generate_qa_sheet: bool = False,
    qa_timeout_sec: float = 0.0,
    split_ratio: float = 0.50,
    max_loop_repeats: float | None = None,
    short_name: str = "short_01",
    source_mode: Literal["from_long_job", "standalone_vertical"] = ("from_long_job"),
    pip_corner: str = "bottom_right",
    shared_cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Create a 9:16 Short Kdenlive project without generating MP4."""
    return shorts_create_impl(
        output_dir=output_dir,
        start_sec=start_sec,
        end_sec=end_sec,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        scene_map_path=scene_map_path,
        layout=layout,
        bottom_media_path=bottom_media_path,
        bottom_media_paths=bottom_media_paths,
        bottom_media_start_sec=bottom_media_start_sec,
        bottom_fit_mode=bottom_fit_mode,
        subtitle_ass_path=subtitle_ass_path,
        track_face=track_face,
        speaker_x_hint=speaker_x_hint,
        generate_qa_sheet=generate_qa_sheet,
        qa_timeout_sec=qa_timeout_sec,
        split_ratio=split_ratio,
        max_loop_repeats=max_loop_repeats,
        short_name=short_name,
        source_mode=source_mode,
        pip_corner=pip_corner,
        shared_cache_dir=shared_cache_dir,
    )


@tool_guard
def shorts_locate_phrase_impl(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
    which: Literal["edited", "source"] = "edited",
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    job_path = Path(job_state_path).expanduser()
    if not job_path.is_file():
        raise FileNotFoundError("transcript_not_found")
    job = read_json_model(job_path, JobState)
    matches = locate_phrase(
        job,
        query,
        near_sec=near_sec,
        max_matches=max_matches,
        which=which,
    )
    return {
        "ok": True,
        "query": query,
        "which": which,
        "matches": [m.model_dump(mode="json") for m in matches],
        "count": len(matches),
    }


@mcp.tool
def shorts_locate_phrase(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
    which: Literal["edited", "source"] = "edited",
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    return shorts_locate_phrase_impl(
        job_state_path=job_state_path,
        query=query,
        near_sec=near_sec,
        max_matches=max_matches,
        which=which,
    )


@tool_guard
def shorts_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a Short .kdenlive to MP4 explicitly via melt."""
    result = render_short_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def shorts_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a Short .kdenlive to MP4 explicitly via melt."""
    return shorts_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-shorts-mcp")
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
