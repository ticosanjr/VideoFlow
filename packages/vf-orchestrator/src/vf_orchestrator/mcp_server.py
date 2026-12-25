# ruff: noqa: E402
"""Unified FastMCP facade for VideoFlow Studio.

The facade orchestrates every worker through the CLI JSON bridge and preserves
compatibility with the individual package MCP servers (same ``JobState`` and
artifacts on disk; individual ``*-mcp`` entrypoints remain usable).
"""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-studio-mcp",), module_name=__name__)

import argparse
import json
import sys
from typing import Any, cast

from fastmcp import FastMCP

from vf_core.contracts import DecupProfile
from vf_core.env import configure_clean_cli
from vf_core.mcp_protocol import install_mcp_error_middleware
from vf_core.results_audit import audit_results

from . import __version__
from .models import StudioRunReport, StudioRunSpec
from .runner import StudioRunner

mcp = FastMCP("vf-orchestrator", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)


def _error_payload(exc: BaseException) -> dict[str, Any]:
    code = str(getattr(exc, "code", "") or type(exc).__name__)
    return {
        "ok": False,
        "error_code": code,
        "message": str(exc),
    }


class _InvalidModeError(ValueError):
    code = "invalid_mode"


def _run_error_report(mode: str, exc: BaseException) -> dict[str, Any]:
    report = StudioRunReport(
        ok=False,
        mode=mode,
        errors=[
            {
                "stage": "setup",
                "code": str(getattr(exc, "code", "") or type(exc).__name__),
                "message": str(exc),
            }
        ],
    )
    return report.model_dump(mode="json")


_SAFE_MODES = frozenset(
    {
        "single",
        "batch",
        "batch_independent",
        "multi_source",
        "short_from_long",
        "short_standalone",
    }
)
_SAFE_DECUP_PROFILES = frozenset({"conservative", "balanced", "aggressive"})


def _build_spec(
    *,
    mode: str = "single",
    inputs: list[Any] | None = None,
    output_dir: str = "",
    decup_engine: str = "vf_cut",
    decup_profile: str = "balanced",
    decup_fail_policy: str = "best_effort_continue",
    decup_max_attempts: int = 4,
    channel_profile: str = "default",
    recipe_slug: str = "youtube",
    edit_plan_path: str = "",
    planner_mode: str = "llm_api",
    reuse_plan: bool = True,
    stages: list[str] | None = None,
    render_melt: bool = False,
    aspect_preset: str = "landscape_16_9",
    narrator_pip: bool = False,
    narrator_pip_corner: str = "bottom_right",
    narrator_pip_source: str = "",
    auto_graphic: bool = False,
    motion_template: str = "",
    max_broll_slots: int = 0,
    max_motion_fx: int = 0,
    max_sfx: int = 4,
    short_count: int = 3,
    shorts_captions: bool = False,
    use_cache: bool = True,
    vault_data_dir: str = "",
    allow_external_fallback: bool = True,
    audio_allow_external_fallback: bool = False,
    ab_primary: str = "vf_cut",
    source_job_state: str = "",
    auto_approve_clean: bool = False,
    strict_validation: bool = True,
    workspace_root: str = "",
) -> StudioRunSpec:
    payload: dict[str, Any] = {
        "mode": mode,
        "decup_engine": decup_engine,
        "decup_profile": decup_profile,
        "decup_fail_policy": decup_fail_policy,
        "decup_max_attempts": int(decup_max_attempts),
        "inputs": list(inputs or []),
        "channel_profile": channel_profile,
        "recipe_slug": recipe_slug,
        "edit_plan_path": edit_plan_path,
        "planner_mode": planner_mode,
        "reuse_plan": bool(reuse_plan),
        "render_melt": bool(render_melt),
        "aspect_preset": aspect_preset,
        "narrator_pip": bool(narrator_pip),
        "narrator_pip_corner": narrator_pip_corner,
        "narrator_pip_source": narrator_pip_source,
        "auto_graphic": bool(auto_graphic),
        "motion_template": motion_template,
        "max_broll_slots": int(max_broll_slots),
        "max_motion_fx": int(max_motion_fx),
        "max_sfx": int(max_sfx),
        "short_count": int(short_count),
        "shorts_captions": bool(shorts_captions),
        "use_cache": bool(use_cache),
        "vault_data_dir": vault_data_dir,
        "allow_external_fallback": bool(allow_external_fallback),
        "audio_allow_external_fallback": bool(audio_allow_external_fallback),
        "ab_primary": str(ab_primary or "vf_cut"),
        "source_job_state": str(source_job_state or ""),
        "auto_approve_clean": bool(auto_approve_clean),
        "strict_validation": bool(strict_validation),
    }
    if output_dir:
        payload["output_dir"] = output_dir
    if workspace_root:
        payload["workspace_root"] = workspace_root
    if stages is not None:
        payload["stages"] = stages
    return StudioRunSpec.model_validate(payload)


def studio_run_impl(
    mode: str = "single",
    inputs: list[Any] | None = None,
    output_dir: str = "",
    decup_engine: str = "vf_cut",
    decup_profile: str = "balanced",
    decup_fail_policy: str = "best_effort_continue",
    decup_max_attempts: int = 4,
    channel_profile: str = "default",
    recipe_slug: str = "youtube",
    edit_plan_path: str = "",
    planner_mode: str = "llm_api",
    reuse_plan: bool = True,
    stages: list[str] | None = None,
    render_melt: bool = False,
    aspect_preset: str = "landscape_16_9",
    narrator_pip: bool = False,
    narrator_pip_corner: str = "bottom_right",
    narrator_pip_source: str = "",
    auto_graphic: bool = False,
    motion_template: str = "",
    max_broll_slots: int = 0,
    max_motion_fx: int = 0,
    max_sfx: int = 4,
    short_count: int = 3,
    shorts_captions: bool = False,
    use_cache: bool = True,
    vault_data_dir: str = "",
    allow_external_fallback: bool = True,
    audio_allow_external_fallback: bool = False,
    ab_primary: str = "vf_cut",
    source_job_state: str = "",
    auto_approve_clean: bool = False,
    strict_validation: bool = True,
    workspace_root: str = "",
) -> dict[str, Any]:
    """Run the unified pipeline and return a ``StudioRunReport`` JSON dict."""
    normalized_mode = str(mode or "").strip().lower().replace("-", "_")
    if normalized_mode not in _SAFE_MODES:
        return _run_error_report(
            str(mode),
            _InvalidModeError(f"modo inválido: {mode!r}"),
        )
    params: dict[str, Any] = {
        "mode": normalized_mode,
        "inputs": inputs,
        "output_dir": output_dir,
        "decup_engine": decup_engine,
        "decup_profile": decup_profile,
        "decup_fail_policy": decup_fail_policy,
        "decup_max_attempts": decup_max_attempts,
        "channel_profile": channel_profile,
        "recipe_slug": recipe_slug,
        "edit_plan_path": edit_plan_path,
        "planner_mode": planner_mode,
        "reuse_plan": reuse_plan,
        "stages": stages,
        "render_melt": render_melt,
        "aspect_preset": aspect_preset,
        "narrator_pip": narrator_pip,
        "narrator_pip_corner": narrator_pip_corner,
        "narrator_pip_source": narrator_pip_source,
        "auto_graphic": auto_graphic,
        "motion_template": motion_template,
        "max_broll_slots": max_broll_slots,
        "max_motion_fx": max_motion_fx,
        "max_sfx": max_sfx,
        "short_count": short_count,
        "shorts_captions": shorts_captions,
        "use_cache": use_cache,
        "vault_data_dir": vault_data_dir,
        "allow_external_fallback": allow_external_fallback,
        "audio_allow_external_fallback": audio_allow_external_fallback,
        "ab_primary": ab_primary,
        "source_job_state": source_job_state,
        "auto_approve_clean": auto_approve_clean,
        "strict_validation": strict_validation,
        "workspace_root": workspace_root,
    }
    try:
        spec = _build_spec(**params)
        studio = StudioRunner(workspace_root=workspace_root or None)
        report = studio.run(spec, output_dir=output_dir or None)
        return report.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001 - MCP facade error boundary
        return _run_error_report(str(mode), exc)


@mcp.tool
def studio_run(
    mode: str = "single",
    inputs: list[Any] | None = None,
    output_dir: str = "",
    decup_engine: str = "vf_cut",
    decup_profile: str = "balanced",
    decup_fail_policy: str = "best_effort_continue",
    decup_max_attempts: int = 4,
    channel_profile: str = "default",
    recipe_slug: str = "youtube",
    edit_plan_path: str = "",
    planner_mode: str = "llm_api",
    reuse_plan: bool = True,
    stages: list[str] | None = None,
    render_melt: bool = False,
    aspect_preset: str = "landscape_16_9",
    narrator_pip: bool = False,
    narrator_pip_corner: str = "bottom_right",
    narrator_pip_source: str = "",
    auto_graphic: bool = False,
    motion_template: str = "",
    max_broll_slots: int = 0,
    max_motion_fx: int = 0,
    max_sfx: int = 4,
    short_count: int = 3,
    shorts_captions: bool = False,
    use_cache: bool = True,
    vault_data_dir: str = "",
    allow_external_fallback: bool = True,
    audio_allow_external_fallback: bool = False,
    ab_primary: str = "vf_cut",
    source_job_state: str = "",
    auto_approve_clean: bool = False,
    strict_validation: bool = True,
    workspace_root: str = "",
) -> dict[str, Any]:
    """Run single, batch_independent or multi_source orchestration."""
    return studio_run_impl(**locals())


def studio_batch_impl(
    inputs: list[Any],
    output_dir: str = "",
    decup_engine: str = "vf_cut",
    decup_profile: str = "balanced",
    decup_fail_policy: str = "best_effort_continue",
    decup_max_attempts: int = 4,
    channel_profile: str = "default",
    recipe_slug: str = "youtube",
    edit_plan_path: str = "",
    planner_mode: str = "llm_api",
    reuse_plan: bool = True,
    stages: list[str] | None = None,
    render_melt: bool = False,
    workspace_root: str = "",
) -> dict[str, Any]:
    """Run independent batch orchestration (one folder per input stem)."""
    return studio_run_impl(
        mode="batch_independent",
        inputs=inputs,
        output_dir=output_dir,
        decup_engine=decup_engine,
        decup_profile=decup_profile,
        decup_fail_policy=decup_fail_policy,
        decup_max_attempts=decup_max_attempts,
        channel_profile=channel_profile,
        recipe_slug=recipe_slug,
        edit_plan_path=edit_plan_path,
        planner_mode=planner_mode,
        reuse_plan=reuse_plan,
        stages=stages,
        render_melt=render_melt,
        workspace_root=workspace_root,
    )


@mcp.tool
def studio_batch(
    inputs: list[Any],
    output_dir: str = "",
    decup_engine: str = "vf_cut",
    decup_profile: str = "balanced",
    decup_fail_policy: str = "best_effort_continue",
    decup_max_attempts: int = 4,
    channel_profile: str = "default",
    recipe_slug: str = "youtube",
    edit_plan_path: str = "",
    planner_mode: str = "llm_api",
    reuse_plan: bool = True,
    stages: list[str] | None = None,
    render_melt: bool = False,
    workspace_root: str = "",
) -> dict[str, Any]:
    """Run batch_independent orchestration over multiple videos."""
    return studio_batch_impl(
        inputs,
        output_dir=output_dir,
        decup_engine=decup_engine,
        decup_profile=decup_profile,
        decup_fail_policy=decup_fail_policy,
        decup_max_attempts=decup_max_attempts,
        channel_profile=channel_profile,
        recipe_slug=recipe_slug,
        edit_plan_path=edit_plan_path,
        planner_mode=planner_mode,
        reuse_plan=reuse_plan,
        stages=stages,
        render_melt=render_melt,
        workspace_root=workspace_root,
    )


def studio_compare_decup_impl(
    video_path: str,
    output_dir: str,
    decup_profile: str = "balanced",
    channel_profile: str = "default",
    workspace_root: str = "",
) -> dict[str, Any]:
    """Compare vf-cut and vf-decup on the same video."""
    normalized_profile = str(decup_profile or "").strip().lower()
    if normalized_profile not in _SAFE_DECUP_PROFILES:
        return {
            "ok": False,
            "error_code": "invalid_decup_profile",
            "message": (
                "decup_profile inválido: "
                f"{decup_profile!r} "
                "(use conservative, balanced ou aggressive)"
            ),
        }
    try:
        studio = StudioRunner(workspace_root=workspace_root or None)
        return studio.compare_decup(
            video_path,
            output_dir,
            decup_profile=cast(DecupProfile, normalized_profile),
            channel_profile=channel_profile,
        )
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


@mcp.tool
def studio_compare_decup(
    video_path: str,
    output_dir: str,
    decup_profile: str = "balanced",
    channel_profile: str = "default",
    workspace_root: str = "",
) -> dict[str, Any]:
    """Compare both decup engines on the same video (cut/ and decup/)."""
    return studio_compare_decup_impl(
        video_path,
        output_dir,
        decup_profile=decup_profile,
        channel_profile=channel_profile,
        workspace_root=workspace_root,
    )


def studio_health_impl(
    workspace_root: str = "",
    include_workers: bool = True,
) -> dict[str, Any]:
    """Aggregate orchestrator + worker health JSON."""
    try:
        studio = StudioRunner(workspace_root=workspace_root or None)
        return studio.health(include_workers=include_workers)
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


@mcp.tool
def studio_health(
    workspace_root: str = "",
    include_workers: bool = True,
) -> dict[str, Any]:
    """Aggregate orchestrator and isolated worker health."""
    return studio_health_impl(workspace_root, include_workers=include_workers)


def studio_catalog_enum_impl(
    data_dir: str = "",
    workspace_root: str = "",
) -> dict[str, Any]:
    """Return the closed Vault enum catalog (``vf-vault catalog-enum``)."""
    try:
        studio = StudioRunner(workspace_root=workspace_root or None)
        return studio.catalog_enum(data_dir=data_dir)
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


@mcp.tool
def studio_catalog_enum(
    data_dir: str = "",
    workspace_root: str = "",
) -> dict[str, Any]:
    """Return the closed Vault enum catalog."""
    return studio_catalog_enum_impl(data_dir=data_dir, workspace_root=workspace_root)


def studio_capabilities_impl(workspace_root: str = "") -> dict[str, Any]:
    """Describe modes, stages, engines and individual MCP compatibility."""
    try:
        studio = StudioRunner(workspace_root=workspace_root or None)
        return studio.capabilities()
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


@mcp.tool
def studio_capabilities(workspace_root: str = "") -> dict[str, Any]:
    """Describe orchestrator modes/stages and individual MCP compatibility."""
    return studio_capabilities_impl(workspace_root=workspace_root)


def studio_resultados_impl(
    target_dir: str,
    write_markdown: bool = True,
) -> dict[str, Any]:
    """Audit a showcase/project directory and return JSON + Markdown."""
    try:
        return audit_results(
            target_dir,
            write_markdown=bool(write_markdown),
        )
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


@mcp.tool
def studio_resultados(
    target_dir: str,
    write_markdown: bool = True,
) -> dict[str, Any]:
    """Audit execution artifacts in detail with exact references."""
    return studio_resultados_impl(
        target_dir,
        write_markdown=write_markdown,
    )


def run_self_check() -> dict[str, Any]:
    """Health payload used by installers and ``--check``."""
    studio = StudioRunner()
    payload = studio.health(include_workers=False)
    payload["capabilities"] = studio.capabilities()
    return payload


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    parser = argparse.ArgumentParser(prog="vf-studio-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="print the self-check JSON and exit",
    )
    args = parser.parse_args(argv)
    if args.check:
        payload = run_self_check()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload.get("ok") is True else 1
    if "pytest" not in sys.modules:
        configure_mcp_stdio_guard()
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
