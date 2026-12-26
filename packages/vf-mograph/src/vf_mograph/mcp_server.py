# ruff: noqa: E402
"""FastMCP server for Web Animation motion graphics."""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-mograph-mcp",), module_name=__name__)

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from vf_core import __version__ as vf_core_version
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    EditedTranscript,
    JobState,
    StageManifest,
    read_json_model,
)
from vf_core.env import configure_clean_cli
from vf_core.mcp_common import (
    base_media_health,
    build_tool_guard,
    load_job_transcript,
    resolve_job_profile,
)
from vf_core.mcp_protocol import install_mcp_error_middleware
from vf_core.transcript import locate_phrase, resolve_transcript

from . import __version__
from .camera_fx import suggest_camera_fx
from .models import (
    MotionDockKind,
    MotionGraphicSpec,
    MotionPlacement,
    MotionTemplateKind,
    WebScrollSpec,
)
from .pipeline import (
    apply_motion_project,
    apply_motion_review,
    cancel_motion_job,
    get_motion_job_status,
    render_motion_kdenlive,
)
from .renderer import (
    capture_web_scroll_mp4,
    probe_webm_has_alpha,
    render_html_alpha_webm,
)
from .subject_matte import matte_health_check
from .templates import list_templates, render_template

mcp = FastMCP("vf-mograph", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)

_TEMPLATE_KINDS: tuple[MotionTemplateKind, ...] = tuple(
    str(item["name"]) for item in list_templates()
)  # type: ignore[assignment]

_FIX_HINTS = {
    "missing_motion_input": (
        "Informe job_state_path (modo 2b) ou video_path (mp4 avulso)."
    ),
    "empty_motion_items": "Envie ao menos um item em items.",
    "motion_asset_missing": (
        "Confira local_path: o arquivo precisa existir antes do apply."
    ),
    "motion_out_of_bounds": (
        "Use start_sec/end_sec dentro da duração do BaseTimeline."
    ),
    "unknown_motion_template": (
        "Use um dos 16 templates: kpi_counter, bar_chart, lower_third, "
        "news_card, kinetic_title, callout_box, line_chart, donut_chart, "
        "comparison_table, timeline_steps, quote_card, bullet_checklist, "
        "code_block, terminal_command, architecture_flow, prompt_card."
    ),
    "browser_not_found": (
        "Instale Edge/Chrome local ou defina o browser do sistema."
    ),
    "matte_dependency_missing": (
        "Instale vf-mograph[matte] ou use text_behind sem matte."
    ),
    "matte_window_too_long": "Use janelas text_behind de no máximo 8 s.",
    "invalid_matte_timeout_sec": (
        "Use matte_timeout_sec > 0 (em segundos) ou omita para o "
        "orçamento automático."
    ),
    "matte_model_not_cached": (
        "Baixe o modelo u2net_human_seg com allow_matte_download=True "
        "uma vez ou rode text_behind com fallback_on_matte_error=True."
    ),
    "matte_timeout": (
        "O recorte rembg excedeu o prazo; aumente timeout_sec ou use "
        "fallback_on_matte_error=True para manter só o letreiro."
    ),
    "motion_render_timeout": (
        "O render Playwright excedeu o prazo proporcional; aumente "
        "timeout_sec ou reduza duração/fps."
    ),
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


tool_guard = build_tool_guard(_FIX_HINTS)


def _frei0r_corners_ok(melt: Path | None) -> bool:
    if melt is None:
        return False
    try:
        completed = subprocess.run(
            [str(melt), "-query", "filters"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "frei0r.c0rners" in (completed.stdout + completed.stderr)


def _ffmpeg_codec_ok(codec: str, ffmpeg: str | None) -> bool:
    if not ffmpeg:
        return False
    try:
        completed = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and codec in (
        completed.stdout + completed.stderr
    )


def _health_payload(
    smoke_matte: bool = False,
    work_dir: str = "",
) -> dict[str, Any]:
    base = base_media_health(work_dir)
    melt_path = str(base.get("melt_path") or "")
    melt = Path(melt_path) if melt_path else None
    browser = find_windows_browser()
    matte_report = matte_health_check(smoke_test=smoke_matte)
    vp9_ok = _ffmpeg_codec_ok("libvpx-vp9", str(base.get("ffmpeg") or "") or None)
    return {
        **base,
        "version": __version__,
        "vf_core_version": vf_core_version,
        "vp9_encoder_ok": vp9_ok,
        "libvpx_vp9_ok": vp9_ok,
        "codecs": {"libvpx-vp9": vp9_ok},
        "browser_path": str(browser) if browser is not None else None,
        "playwright_ok": (
            importlib.util.find_spec("playwright") is not None
        ),
        "matte_ok": bool(matte_report["ok"]),
        "matte_installed": bool(matte_report.get("deps_ok")),
        "frei0r_corners_ok": _frei0r_corners_ok(melt),
        "matte_health": matte_report,
    }


def run_self_check() -> dict[str, Any]:
    """Return the health payload used by installers and setup_local."""
    return _health_payload()


@tool_guard
def motion_health_impl(
    work_dir: str = "",
    smoke_matte: bool = False,
) -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, browser, Playwright and matte."""
    return _health_payload(smoke_matte=smoke_matte, work_dir=work_dir)


@mcp.tool
def motion_health(
    work_dir: str = "",
    smoke_matte: bool = False,
) -> dict[str, Any]:
    """Report FFmpeg, melt, NVENC, browser, Playwright and matte."""
    return motion_health_impl(work_dir, smoke_matte=smoke_matte)


@tool_guard
def motion_templates_impl() -> dict[str, Any]:
    """List the sixteen Web Animation templates and example parameters."""
    templates = list_templates()
    return {"ok": True, "templates": templates, "count": len(templates)}


@mcp.tool
def motion_templates() -> dict[str, Any]:
    """List the sixteen Web Animation templates and example parameters."""
    return motion_templates_impl()


@tool_guard
def motion_locate_phrase_impl(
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
def motion_locate_phrase(
    job_state_path: str,
    query: str,
    near_sec: float | None = None,
    max_matches: int = 5,
) -> dict[str, Any]:
    """Locate a word/phrase in the job transcript exactly."""
    return motion_locate_phrase_impl(
        job_state_path=job_state_path,
        query=query,
        near_sec=near_sec,
        max_matches=max_matches,
    )


@tool_guard
def motion_render_graphic_impl(
    output_dir: str,
    template: str,
    params: dict[str, Any],
    duration_sec: float = 3.5,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    name: str = "graphic_01",
    theme: str = "default",
    theme_path: str = "",
    dock: MotionDockKind = "auto",
) -> dict[str, Any]:
    """Render one transparent WebM graphic asset."""
    if template not in _TEMPLATE_KINDS:
        raise ValueError("unknown_motion_template")
    spec = MotionGraphicSpec(
        template=template,  # type: ignore[arg-type]
        params=dict(params or {}),
        duration_sec=duration_sec,
        width=width,
        height=height,
        fps=fps,
        dock=dock,
    )
    safe_name = (
        re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-_") or "graphic_01"
    )
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{safe_name}.webm"
    html_content = render_template(
        spec.template,
        spec.params,
        width=spec.width,
        height=spec.height,
        duration_sec=spec.duration_sec,
        theme=theme,
        theme_path=theme_path,
        dock=spec.dock,
    )
    probe = render_html_alpha_webm(
        html_content,
        dest,
        width=spec.width,
        height=spec.height,
        fps=spec.fps,
        duration_sec=spec.duration_sec,
        aspect_preset=spec.aspect_preset,
    )
    has_alpha = probe_webm_has_alpha(dest)
    content_hash = ""
    if dest.is_file():
        import hashlib

        content_hash = hashlib.sha256(dest.read_bytes()).hexdigest()
    timing = spec.timing_meta(content_hash=content_hash)
    return {
        "ok": True,
        "path": str(dest.resolve()),
        "template": spec.template,
        "duration_sec": probe.duration_sec,
        "width": probe.width,
        "height": probe.height,
        "pix_fmt": probe.pix_fmt,
        "codec": probe.video_codec,
        "has_alpha": has_alpha,
        "aspect_preset": spec.aspect_preset,
        "safe_area": (
            spec.safe_area.model_dump(mode="json")
            if spec.safe_area is not None
            else None
        ),
        "peak_frame_ms": spec.peak_frame_ms,
        "timing": timing.model_dump(mode="json"),
    }


@mcp.tool
def motion_render_graphic(
    output_dir: str,
    template: str,
    params: dict[str, Any],
    duration_sec: float = 3.5,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    name: str = "graphic_01",
    theme: str = "default",
    theme_path: str = "",
    dock: MotionDockKind = "auto",
) -> dict[str, Any]:
    """Render one transparent WebM graphic asset."""
    return motion_render_graphic_impl(
        output_dir=output_dir,
        template=template,
        params=params,
        duration_sec=duration_sec,
        width=width,
        height=height,
        fps=fps,
        name=name,
        theme=theme,
        theme_path=theme_path,
        dock=dock,
    )


@tool_guard
def motion_capture_web_scroll_impl(
    output_dir: str,
    url: str,
    duration_sec: float = 5.0,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    scroll_speed_px_s: float = 120.0,
    name: str = "web_scroll_01",
) -> dict[str, Any]:
    """Capture a scrolling web page to MP4 via local Edge/Chrome."""
    spec = WebScrollSpec(
        url=url,
        width=width,
        height=height,
        fps=fps,
        duration_sec=duration_sec,
        scroll_speed_px_s=scroll_speed_px_s,
    )
    safe_name = (
        re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-_")
        or "web_scroll_01"
    )
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{safe_name}.mp4"
    probe = capture_web_scroll_mp4(
        spec.url,
        dest,
        width=spec.width,
        height=spec.height,
        fps=spec.fps,
        duration_sec=spec.duration_sec,
        scroll_speed_px_s=spec.scroll_speed_px_s,
    )
    return {
        "ok": True,
        "path": str(dest.resolve()),
        "url": spec.url,
        "duration_sec": probe.duration_sec,
        "width": probe.width,
        "height": probe.height,
        "codec": probe.video_codec,
    }


@mcp.tool
def motion_capture_web_scroll(
    output_dir: str,
    url: str,
    duration_sec: float = 5.0,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    scroll_speed_px_s: float = 120.0,
    name: str = "web_scroll_01",
) -> dict[str, Any]:
    """Capture a scrolling web page to MP4 via local Edge/Chrome."""
    return motion_capture_web_scroll_impl(
        output_dir=output_dir,
        url=url,
        duration_sec=duration_sec,
        width=width,
        height=height,
        fps=fps,
        scroll_speed_px_s=scroll_speed_px_s,
        name=name,
    )


def _resolve_from(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else base / path


def _load_transcript_and_manifests(
    job_state_path: str,
    video_path: str,
    transcript_path: str,
) -> tuple[
    EditedTranscript, StageManifest | None, StageManifest | None
]:
    broll_manifest: StageManifest | None = None
    motion_manifest: StageManifest | None = None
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
        broll_raw = job.manifests.get("broll")
        if broll_raw:
            broll_path = _resolve_from(job_path.parent, broll_raw)
            if broll_path.is_file():
                try:
                    broll_manifest = read_json_model(
                        broll_path, StageManifest
                    )
                except ValueError:
                    broll_manifest = None
        motion_raw = job.manifests.get("motion")
        if motion_raw:
            motion_path = _resolve_from(job_path.parent, motion_raw)
            if motion_path.is_file():
                try:
                    motion_manifest = read_json_model(
                        motion_path, StageManifest
                    )
                except ValueError:
                    motion_manifest = None
        return transcript, broll_manifest, motion_manifest
    if not video_path:
        raise ValueError("missing_motion_input")
    video = Path(video_path).expanduser().resolve()
    transcript, _resolved = resolve_transcript(
        video,
        transcript_path=(
            Path(transcript_path) if transcript_path else None
        ),
        work_dir=video.parent,
    )
    return transcript, None, None


@tool_guard
def motion_suggest_camera_fx_impl(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_effects: int = 0,
    min_gap_sec: float = 35.0,
    mode: str = "",
    allowed_effects: list[str] | None = None,
    allow_cadence_fill: bool = True,
) -> dict[str, Any]:
    """Suggest semantic V1 camera effects, avoiding B-roll and WebMs."""
    transcript, broll_manifest, motion_manifest = (
        _load_transcript_and_manifests(
            job_state_path,
            video_path,
            transcript_path,
        )
    )
    base_timeline = None
    if job_state_path:
        try:
            from .pipeline import _load_base_timeline as _load_base

            _job = read_json_model(
                Path(job_state_path).expanduser(), JobState
            )
            base_timeline = _load_base(
                _job, Path(job_state_path).expanduser()
            )
        except Exception:  # noqa: BLE001 - snap is best-effort here
            base_timeline = None
    _profile = resolve_job_profile(job_state_path or None)
    if not _profile.camera_fx_enabled:
        return {"ok": True, "suggestions": [], "count": 0}
    effective_mode = mode or _profile.camera_fx_mode or "semantic"
    effective_allowed = allowed_effects
    if effective_allowed is None and _profile.camera_fx_styles:
        effective_allowed = list(_profile.camera_fx_styles)
    _occupancy = None
    if job_state_path:
        try:
            from vf_core.timeline_occupancy import (
                load_timeline_occupancy,
            )

            _occupancy = load_timeline_occupancy(
                Path(job_state_path).expanduser()
            )
        except Exception:  # noqa: BLE001 - occupancy is best-effort
            _occupancy = None
    suggestions = suggest_camera_fx(
        transcript,
        broll_manifest=broll_manifest,
        motion_manifest=motion_manifest,
        base_timeline=base_timeline,
        occupancy=_occupancy,
        max_effects=max_effects if max_effects > 0 else None,
        min_gap_sec=min_gap_sec,
        mode=effective_mode,
        allowed_effects=effective_allowed,  # type: ignore[arg-type]
        allow_cadence_fill=bool(allow_cadence_fill),
    )
    return {
        "ok": True,
        "suggestions": [
            item.model_dump(mode="json") for item in suggestions
        ],
        "count": len(suggestions),
    }


@mcp.tool
def motion_suggest_camera_fx(
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    max_effects: int = 0,
    min_gap_sec: float = 35.0,
    mode: str = "",
    allowed_effects: list[str] | None = None,
    allow_cadence_fill: bool = True,
) -> dict[str, Any]:
    """Suggest semantic V1 camera effects, avoiding B-roll and WebMs.

    ``max_effects=0`` usa a cota proporcional automática; gatilhos
    somente em ênfases semânticas reais (hook, pivô, métrica com
    unidade, pergunta direta, fechamento). ``mode`` aceita
    ``semantic`` (default do perfil), ``hybrid`` ou ``cadence``;
    ``allowed_effects`` restringe os efeitos emitidos;
    ``allow_cadence_fill=False`` desliga os preenchimentos periódicos.
    """
    return motion_suggest_camera_fx_impl(
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        max_effects=max_effects,
        min_gap_sec=min_gap_sec,
        mode=mode,
        allowed_effects=allowed_effects,
        allow_cadence_fill=allow_cadence_fill,
    )


@tool_guard
def motion_apply_impl(
    output_dir: str,
    items: list[dict[str, Any]],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    fallback_on_matte_error: bool = False,
    allow_matte_download: bool = False,
    background: bool = False,
    per_item_timeout_sec: float = 120.0,
    matte_timeout_sec: float | None = None,
    shared_cache_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Apply motion items to a cumulative Kdenlive project."""
    result = apply_motion_project(
        output_dir=Path(output_dir),
        items=items or [],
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
        fallback_on_matte_error=fallback_on_matte_error,
        allow_matte_download=allow_matte_download,
        background=background,
        per_item_timeout_sec=float(per_item_timeout_sec),
        matte_timeout_sec=matte_timeout_sec,
        shared_cache_dir=shared_cache_dir,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def motion_apply(
    output_dir: str,
    items: list[MotionPlacement],
    job_state_path: str = "",
    video_path: str = "",
    transcript_path: str = "",
    generate_review_html: bool = True,
    project_name: str = "",
    fallback_on_matte_error: bool = False,
    allow_matte_download: bool = False,
    background: bool = False,
    per_item_timeout_sec: float = 120.0,
    matte_timeout_sec: float | None = None,
) -> dict[str, Any]:
    """Apply motion items to a cumulative Kdenlive project.

    Cada item tem ``kind`` (graphic, perspective_25d, text_behind,
    web_scroll, camera_fx), ``start_sec``/``end_sec`` e ``asset_id``
    opcional (auto g01/persp01/tb01). ``graphic`` aceita ``template``
    com ``params`` (ex.: kpi_counter com ``value_to`` float) ou
    ``local_path`` de WebM pré-renderizado com alfa; ``anchor_text``
    sincroniza o início à palavra falada e
    ``enforce_reading_time`` garante o tempo mínimo de leitura.
    ``perspective_25d`` usa ``preset`` tilt_left/tilt_right (ou
    ``corners`` custom) com ``local_path``.
    """
    return motion_apply_impl(
        output_dir=output_dir,
        items=items,
        job_state_path=job_state_path,
        video_path=video_path,
        transcript_path=transcript_path,
        generate_review_html=generate_review_html,
        project_name=project_name,
        fallback_on_matte_error=fallback_on_matte_error,
        allow_matte_download=allow_matte_download,
        background=background,
        per_item_timeout_sec=per_item_timeout_sec,
        matte_timeout_sec=matte_timeout_sec,
    )


@tool_guard
def motion_status_impl(output_dir: str) -> dict[str, Any]:
    """Report a motion apply job (running or persisted result)."""
    return get_motion_job_status(Path(output_dir))


@mcp.tool
def motion_status(output_dir: str) -> dict[str, Any]:
    """Report a motion apply job (running or persisted result)."""
    return motion_status_impl(output_dir)


@tool_guard
def motion_cancel_impl(output_dir: str) -> dict[str, Any]:
    """Cancel a running motion apply job in this output directory."""
    return cancel_motion_job(Path(output_dir))


@tool_guard
def motion_apply_review_impl(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply reviewed motion placements and refresh downstream."""
    return apply_motion_review(
        job_state_path,
        overrides_path,
        output_dir,
        refresh_downstream=refresh_downstream,
    )


@mcp.tool
def motion_apply_review(
    job_state_path: str,
    overrides_path: str,
    output_dir: str,
    refresh_downstream: bool = True,
) -> dict[str, Any]:
    """Reapply reviewed motion placements and refresh downstream."""
    return motion_apply_review_impl(
        job_state_path=job_state_path,
        overrides_path=overrides_path,
        output_dir=output_dir,
        refresh_downstream=refresh_downstream,
    )


@mcp.tool
def motion_cancel(output_dir: str) -> dict[str, Any]:
    """Cancel a running motion apply job in this output directory."""
    return motion_cancel_impl(output_dir)


@tool_guard
def motion_render_impl(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a motion .kdenlive to MP4 explicitly via melt."""
    result = render_motion_kdenlive(
        Path(kdenlive_path),
        Path(output_mp4_path) if output_mp4_path else None,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )
    return {"ok": True, **result.model_dump()}


@mcp.tool
def motion_render(
    kdenlive_path: str,
    output_mp4_path: str = "",
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    auto_suffix_if_locked: bool = True,
) -> dict[str, Any]:
    """Render a motion .kdenlive to MP4 explicitly via melt."""
    return motion_render_impl(
        kdenlive_path=kdenlive_path,
        output_mp4_path=output_mp4_path,
        mode=mode,
        use_nvenc=use_nvenc,
        auto_suffix_if_locked=auto_suffix_if_locked,
    )


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-mograph-mcp")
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
