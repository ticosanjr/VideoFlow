# ruff: noqa: E402
"""FastMCP tools for the restricted editorial planner."""

from __future__ import annotations

from vf_core.mcp_protocol import (
    configure_mcp_stdio_guard,
    configure_mcp_stdio_guard_if_server,
)

configure_mcp_stdio_guard_if_server(("vf-planner-mcp",), module_name=__name__)

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from vf_core.env import configure_clean_cli, load_workspace_env
from vf_core.mcp_protocol import install_mcp_error_middleware

from . import __version__
from .context_builder import (
    PlannerBrief,
    PlannerError,
    build_planner_brief,
    load_job_state,
    load_recipe,
    load_transcript,
)
from .llm_client import LlmClientError, llm_env_configured
from .planner import generate_edit_plan, validate_plan_payload

configure_clean_cli()
load_workspace_env()

mcp = FastMCP("vf-planner", version=__version__, strict_input_validation=True)
install_mcp_error_middleware(mcp)


def _error_payload(exc: BaseException) -> dict[str, Any]:
    if isinstance(exc, PlannerError):
        return exc.to_dict()
    return {
        "ok": False,
        "error_code": str(getattr(exc, "code", "") or type(exc).__name__),
        "error": str(exc),
    }


def health_payload() -> dict[str, Any]:
    load_workspace_env()
    return {
        "ok": True,
        "name": "vf-planner",
        "version": __version__,
        "llm_configured": llm_env_configured(),
        "llm_env": {
            "base_url_set": bool(
                str(os.environ.get("VF_LLM_BASE_URL", "")).strip()
            ),
            "model_set": bool(str(os.environ.get("VF_LLM_MODEL", "")).strip()),
            "api_key_set": bool(
                str(os.environ.get("VF_LLM_API_KEY", "")).strip()
            ),
        },
    }


def _resolve_recipe(recipe: Any, recipe_path: str) -> Any:
    if recipe is not None:
        return load_recipe(recipe)
    if str(recipe_path).strip():
        return load_recipe(recipe_path)
    raise PlannerError("missing_recipe", "RecipeSpec é obrigatório")


def _resolve_transcript_and_job(
    transcript: Any,
    transcript_path: str,
    job_state: Any,
    job_state_path: str,
) -> tuple[Any, Any]:
    job_obj = None
    if job_state is not None:
        job_obj = load_job_state(job_state)
    elif str(job_state_path).strip():
        job_obj = load_job_state(job_state_path)
    if transcript is not None:
        transcript_obj = load_transcript(transcript)
    elif str(transcript_path).strip():
        transcript_obj = load_transcript(transcript_path)
    elif job_obj is not None and job_obj.edited_transcript_path:
        transcript_obj = load_transcript(job_obj.edited_transcript_path)
    else:
        raise PlannerError(
            "missing_transcript",
            "informe transcript/transcript_path ou JobState com transcript",
        )
    return transcript_obj, job_obj


def planner_health() -> dict[str, Any]:
    """Return planner health without leaking secrets."""
    return health_payload()


def planner_build_brief(
    transcript: Any = None,
    recipe: Any = None,
    job_state: Any = None,
    vault_enum: Any = None,
    transcript_path: str = "",
    recipe_path: str = "",
    job_state_path: str = "",
    vault_data_dir: str = "",
    workspace_root: str = "",
    max_candidates_per_window: int = 3,
    worker_runner: Any = None,
) -> dict[str, Any]:
    """Build deterministic PlannerBrief from transcript + RecipeSpec + Vault."""
    load_workspace_env()
    try:
        recipe_obj = _resolve_recipe(recipe, recipe_path)
        transcript_obj, job_obj = _resolve_transcript_and_job(
            transcript,
            transcript_path,
            job_state,
            job_state_path,
        )
        brief = build_planner_brief(
            transcript_obj,
            recipe_obj,
            job_state=job_obj,
            vault_enum=vault_enum,
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root or None,
            max_candidates_per_window=int(max_candidates_per_window),
        )
        return {"ok": True, "brief": brief.model_dump(mode="json")}
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


def planner_generate_edit_plan(
    transcript: Any = None,
    recipe: Any = None,
    job_state: Any = None,
    vault_enum: Any = None,
    brief: Any = None,
    transcript_path: str = "",
    recipe_path: str = "",
    job_state_path: str = "",
    vault_data_dir: str = "",
    workspace_root: str = "",
    mode: str = "llm_api",
    llm_client: Any = None,
    llm_callable: Any = None,
    output_dir: str = "",
    output_path: str = "",
    edit_plan_path: str = "",
    max_retries: int = 1,
    max_candidates_per_window: int = 3,
    worker_runner: Any = None,
) -> dict[str, Any]:
    """Generate (or repair) an EditPlan and return it as JSON."""
    load_workspace_env()
    try:
        recipe_obj = None
        if recipe is not None or str(recipe_path).strip():
            recipe_obj = _resolve_recipe(recipe, recipe_path)
        transcript_obj = None
        job_obj = None
        if brief is None:
            transcript_obj, job_obj = _resolve_transcript_and_job(
                transcript,
                transcript_path,
                job_state,
                job_state_path,
            )
        result = generate_edit_plan(
            transcript_obj,
            recipe_obj,
            brief=brief,
            job_state=job_obj,
            vault_enum=vault_enum,
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root or None,
            mode=mode,
            llm_client=llm_client,
            llm_callable=llm_callable,
            output_dir=output_dir or None,
            output_path=output_path or None,
            edit_plan_path=edit_plan_path or None,
            max_retries=int(max_retries),
            max_candidates_per_window=int(max_candidates_per_window),
        )
        if isinstance(result, PlannerBrief):
            return {
                "ok": True,
                "mode": "brief_only",
                "brief": result.model_dump(mode="json"),
            }
        payload: dict[str, Any] = {
            "ok": True,
            "mode": "llm_api",
            "edit_plan": result.model_dump(mode="json"),
        }
        target = edit_plan_path or output_path
        if target:
            payload["edit_plan_path"] = str(Path(target).expanduser().resolve())
        return payload
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


def planner_validate_edit_plan(
    edit_plan: Any = None,
    edit_plan_path: str = "",
    recipe: Any = None,
    recipe_path: str = "",
    vault_enum: Any = None,
    vault_data_dir: str = "",
    transcript: Any = None,
    transcript_path: str = "",
    edited_duration_sec: float | None = None,
    brief: Any = None,
    workspace_root: str = "",
    worker_runner: Any = None,
) -> dict[str, Any]:
    """Validate a proposed EditPlan against RecipeSpec + closed Vault enum."""
    load_workspace_env()
    try:
        plan_input = edit_plan if edit_plan is not None else edit_plan_path
        if plan_input is None or (
            isinstance(plan_input, str) and not plan_input.strip()
        ):
            raise PlannerError("missing_edit_plan", "informe edit_plan")
        return validate_plan_payload(
            plan_input,
            recipe=recipe,
            recipe_path=recipe_path or None,
            vault_enum=vault_enum,
            vault_data_dir=vault_data_dir,
            transcript=transcript,
            transcript_path=transcript_path or None,
            edited_duration_sec=edited_duration_sec,
            brief=brief,
            worker_runner=worker_runner,
            workspace_root=workspace_root or None,
        )
    except Exception as exc:  # noqa: BLE001 - MCP error boundary
        return _error_payload(exc)


planner_health_impl = planner_health
planner_build_brief_impl = planner_build_brief
planner_generate_edit_plan_impl = planner_generate_edit_plan
planner_validate_edit_plan_impl = planner_validate_edit_plan

# Register FastMCP tools while keeping plain callable functions for tests/SDK.
for _tool_fn in (
    planner_health,
    planner_build_brief,
    planner_generate_edit_plan,
    planner_validate_edit_plan,
):
    mcp.tool(_tool_fn)
    _tool_fn.fn = _tool_fn  # type: ignore[attr-defined]


def run_self_check() -> dict[str, Any]:
    payload = health_payload()
    payload["tools"] = [
        "planner_health",
        "planner_build_brief",
        "planner_generate_edit_plan",
        "planner_validate_edit_plan",
    ]
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    load_workspace_env()
    parser = argparse.ArgumentParser(prog="vf-planner-mcp")
    parser.add_argument(
        "--check",
        action="store_true",
        help="imprime o autocheck JSON e sai",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.check:
        payload = run_self_check()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload.get("ok") is True else 1
    if "pytest" not in sys.modules:
        configure_mcp_stdio_guard()
    mcp.run()
    return 0


__all__ = [
    "LlmClientError",
    "health_payload",
    "mcp",
    "planner_build_brief",
    "planner_build_brief_impl",
    "planner_generate_edit_plan",
    "planner_generate_edit_plan_impl",
    "planner_health",
    "planner_health_impl",
    "planner_validate_edit_plan",
    "planner_validate_edit_plan_impl",
    "run_self_check",
]


if __name__ == "__main__":
    raise SystemExit(main())
