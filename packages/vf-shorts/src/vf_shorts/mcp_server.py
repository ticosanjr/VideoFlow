"""FastMCP server for 9:16 Shorts projects."""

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
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, find_ffprobe
from vf_core.mcp_common import load_job_transcript, make_tool_guard
from vf_core.melt import find_melt
from vf_core.nvenc import probe_nvenc
from vf_core.scene_map import load_scene_map
from vf_core.transcript import locate_phrase, resolve_transcript

from . import __version__
from .hook_selector import suggest_short_hooks
from .pipeline import (
    _discover_job_broll_media,
    create_short_project,
    render_short_kdenlive,
)

mcp = FastMCP("vf-shorts", version=__version__)

_FIX_HINTS = {
    "missing_short_input": ("Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."),
    "invalid_short_bounds": ("Use end_sec > start_sec dentro da duração editada do vídeo."),
    "invalid_split_ratio": "Use split_ratio entre 0.15 e 0.85.",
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
    "subtitle_not_found": "Confira subtitle_ass_path informado.",
    "transcript_not_found": (
        "Rode cut_plan (2b) ou forneça edited_transcript.json/transcript_path."
    ),
    "invalid_transcript_schema": ("Regere o edited_transcript.json ou confira schema_version."),
    "melt_not_found": ("Instale Kdenlive ou defina VF_MELT_PATH para render opt-in."),
    "output_file_locked": ("Feche o arquivo no player/editor e tente novamente."),
    "validation_error": "Revise os parâmetros da tool e os caminhos.",
    "media_error": "Confira FFmpeg/ffprobe, mídia e caminhos informados.",
}


def _error_code(exc: Exception) -> str:
    if isinstance(exc, CoreMediaError):
        if exc.code in {"melt_not_found", "output_file_locked"}:
            return exc.code
        return "media_error"
    if isinstance(exc, FileNotFoundError):
        message = str(exc)
        for code in (
            "transcript_not_found",
            "short_bottom_media_missing",
            "subtitle_not_found",
        ):
            if code in message:
                return code
        return "media_error"
    if isinstance(exc, PermissionError):
        return "output_file_locked"
    message = str(exc)
    for code in (
        "missing_short_input",
        "invalid_short_bounds",
        "invalid_split_ratio",
        "invalid_source_mode",
        "standalone_vertical_requires_portrait_video",
        "invalid_pip_corner",
        "invalid_face_pip_clip",
        "invalid_speaker_x_hint",
        "invalid_bottom_fit_mode",
        "short_bottom_media_missing",
        "subtitle_not_found",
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
    """Guard delegating to ``vf_core.mcp_common.make_tool_guard``.

    Core formats ``{error_code, error}``; this thin wrapper enriches
    failures back to the shorts payload shape (``message`` +
    ``fix_hint`` from ``_FIX_HINTS``), preserving signatures.
    """
    signature = inspect.signature(fn)
    substring_codes = {code: code for code in _FIX_HINTS if code != "media_error"}
    core_guarded = make_tool_guard(error_codes=substring_codes)(fn)

    @wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = core_guarded(*args, **kwargs)
        if isinstance(result, dict) and result.get("ok") is False:
            code = str(result.get("error_code") or "media_error")
            if code not in _FIX_HINTS:
                code = "media_error"
            return {
                "ok": False,
                "error_code": code,
                "message": str(result.get("error") or ""),
                "fix_hint": _FIX_HINTS.get(code, _FIX_HINTS["media_error"]),
            }
        return result  # type: ignore[return-value]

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
    opencv_version: str | None = None
    if importlib.util.find_spec("cv2") is not None:
        try:
            import cv2

            opencv_version = str(cv2.__version__)
        except Exception:
            opencv_version = None
    return {
        "ok": bool(ffmpeg and ffprobe),
        "version": __version__,
        "vf_core_version": vf_core_version,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "melt_path": str(melt) if melt is not None else None,
        "melt_ok": melt is not None,
        "nvenc": nvenc_payload,
        "opencv_version": opencv_version,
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
        raise ValueError("missing_short_input")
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
        if not path.is_file():
            raise FileNotFoundError("transcript_not_found")
        try:
            return read_json_model(path, EditedTranscript)
        except ValueError as exc:
            raise ValueError("invalid_transcript_schema") from exc
    video = Path(video_path).expanduser().resolve()
    transcript, _ = resolve_transcript(
        video,
        transcript_path=(Path(transcript_path) if transcript_path else None),
        work_dir=video.parent,
    )
    return transcript


@tool_guard
def shorts_health_impl(work_dir: str = "") -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, OpenCV and package versions."""
    return _health_payload()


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
    transcript = _load_transcript(
        job_state_path,
        video_path,
        transcript_path,
    )
    scene_map = None
    if job_state_path:
        try:
            _job = read_json_model(Path(job_state_path).expanduser(), JobState)
            scene_map = load_scene_map(_job)
        except Exception:  # noqa: BLE001 - scene_map is best-effort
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
    start_sec: float,
    end_sec: float,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    layout: Literal[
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
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def shorts_create(
    output_dir: str,
    start_sec: float,
    end_sec: float,
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    layout: Literal[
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
) -> dict[str, Any]:
    """Create a 9:16 Short Kdenlive project without generating MP4."""
    return shorts_create_impl(
        output_dir=output_dir,
        start_sec=start_sec,
        end_sec=end_sec,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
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
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
