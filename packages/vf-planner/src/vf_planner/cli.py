"""JSON CLI for the restricted editorial planner (``vf-planner``)."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vf_core.contracts import write_json_atomic
from vf_core.env import configure_clean_cli, load_workspace_env
from vf_core.recipe_spec import RecipeSpecError

configure_clean_cli()
load_workspace_env()

from . import __version__  # noqa: E402
from .context_builder import (  # noqa: E402
    PlannerBrief,
    PlannerError,
    build_planner_brief,
    default_workspace_root,
    load_job_state,
    load_recipe,
    load_transcript,
)
from .llm_client import LlmClientError, llm_env_configured  # noqa: E402
from .planner import generate_edit_plan, validate_plan_payload  # noqa: E402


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
        "capabilities": [
            "build-brief",
            "plan",
            "validate",
            "planner_build_brief",
            "planner_generate_edit_plan",
            "planner_validate_edit_plan",
        ],
    }


def _print(payload: dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") is True else 1


def _read_vault_enum_file(raw_path: str) -> dict[str, Any] | None:
    text = str(raw_path or "").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PlannerError("invalid_vault_catalog", str(exc)) from exc
    if not isinstance(payload, dict):
        raise PlannerError("invalid_vault_catalog", "catálogo deve ser objeto")
    return payload


def _resolve_transcript(
    *,
    transcript_path: str,
    job_state_path: str,
) -> tuple[Any, Any]:
    job_state = (
        load_job_state(job_state_path)
        if str(job_state_path).strip()
        else None
    )
    if str(transcript_path).strip():
        transcript = load_transcript(transcript_path)
    elif job_state is not None and job_state.edited_transcript_path:
        transcript = load_transcript(job_state.edited_transcript_path)
    else:
        raise PlannerError(
            "missing_transcript",
            "informe --transcript ou --job-state com edited_transcript_path",
        )
    return transcript, job_state


def _add_common_input_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--recipe",
        "--recipe-path",
        dest="recipe_path",
        required=True,
    )
    parser.add_argument(
        "--transcript",
        "--transcript-path",
        dest="transcript_path",
        default="",
    )
    parser.add_argument(
        "--job-state",
        "--job-state-path",
        dest="job_state_path",
        default="",
    )
    parser.add_argument("--vault-data-dir", default="")
    parser.add_argument("--vault-enum-json", default="")
    parser.add_argument("--workspace-root", default="")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vf-planner")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    health = subparsers.add_parser("health", help="saúde do planejador")
    health.add_argument("--json", action="store_true")

    build_brief = subparsers.add_parser(
        "build-brief",
        help="constrói PlannerBrief determinístico em JSON",
    )
    _add_common_input_arguments(build_brief)
    build_brief.add_argument("--output", "--out", dest="output", default="")
    build_brief.add_argument("--max-candidates", type=int, default=3)

    plan = subparsers.add_parser(
        "plan",
        help="gera edit_plan.json via LLM ou devolve brief_only",
    )
    _add_common_input_arguments(plan)
    plan.add_argument(
        "--mode",
        "--planner-mode",
        dest="mode",
        choices=("llm_api", "brief_only"),
        default="llm_api",
    )
    plan.add_argument(
        "--output",
        "--edit-plan-out",
        dest="output",
        default="",
    )
    plan.add_argument("--max-candidates", type=int, default=3)
    plan.add_argument("--max-retries", type=int, default=1)

    validate = subparsers.add_parser(
        "validate",
        help="valida um EditPlan contra RecipeSpec e Vault enum",
    )
    validate.add_argument(
        "--edit-plan",
        "--plan",
        dest="edit_plan",
        required=True,
    )
    validate.add_argument(
        "--recipe",
        "--recipe-path",
        dest="recipe_path",
        default="",
    )
    validate.add_argument("--vault-data-dir", default="")
    validate.add_argument("--vault-enum-json", default="")
    validate.add_argument("--transcript", "--transcript-path", dest="transcript_path", default="")
    validate.add_argument("--edited-duration-sec", type=float, default=None)
    validate.add_argument("--brief", default="")
    validate.add_argument("--workspace-root", default="")
    return parser


def _cmd_health(_args: argparse.Namespace) -> int:
    return _print(health_payload())


def _cmd_build_brief(args: argparse.Namespace) -> int:
    try:
        recipe = load_recipe(args.recipe_path)
        transcript, job_state = _resolve_transcript(
            transcript_path=args.transcript_path,
            job_state_path=args.job_state_path,
        )
        vault_enum = _read_vault_enum_file(args.vault_enum_json)
        workspace = (
            Path(args.workspace_root).expanduser().resolve()
            if str(args.workspace_root).strip()
            else default_workspace_root()
        )
        brief = build_planner_brief(
            transcript,
            recipe,
            job_state=job_state,
            vault_enum=vault_enum,
            vault_data_dir=args.vault_data_dir,
            workspace_root=workspace,
            max_candidates_per_window=args.max_candidates,
        )
        output_path = str(args.output or "").strip()
        if output_path:
            write_json_atomic(Path(output_path).expanduser(), brief)
        payload: dict[str, Any] = {
            "ok": True,
            "brief": brief.model_dump(mode="json"),
        }
        if output_path:
            payload["brief_path"] = str(Path(output_path).expanduser().resolve())
        return _print(payload)
    except (PlannerError, RecipeSpecError, LlmClientError) as exc:
        if isinstance(exc, PlannerError):
            return _print(exc.to_dict())
        return _print(
            {
                "ok": False,
                "error_code": str(getattr(exc, "code", type(exc).__name__)),
                "error": str(exc),
            }
        )


def _cmd_plan(args: argparse.Namespace) -> int:
    try:
        recipe = load_recipe(args.recipe_path)
        transcript, job_state = _resolve_transcript(
            transcript_path=args.transcript_path,
            job_state_path=args.job_state_path,
        )
        vault_enum = _read_vault_enum_file(args.vault_enum_json)
        workspace = (
            Path(args.workspace_root).expanduser().resolve()
            if str(args.workspace_root).strip()
            else default_workspace_root()
        )
        output_path = str(args.output or "").strip()
        if args.mode == "brief_only":
            brief = build_planner_brief(
                transcript,
                recipe,
                job_state=job_state,
                vault_enum=vault_enum,
                vault_data_dir=args.vault_data_dir,
                workspace_root=workspace,
                max_candidates_per_window=args.max_candidates,
            )
            if output_path:
                write_json_atomic(Path(output_path).expanduser(), brief)
            payload: dict[str, Any] = {
                "ok": True,
                "mode": "brief_only",
                "brief": brief.model_dump(mode="json"),
            }
            if output_path:
                payload["brief_path"] = str(
                    Path(output_path).expanduser().resolve()
                )
            return _print(payload)
        result = generate_edit_plan(
            transcript,
            recipe,
            job_state=job_state,
            vault_enum=vault_enum,
            vault_data_dir=args.vault_data_dir,
            workspace_root=workspace,
            mode="llm_api",
            output_path=Path(output_path).expanduser() if output_path else None,
            max_retries=int(args.max_retries),
            max_candidates_per_window=int(args.max_candidates),
        )
        assert not isinstance(result, PlannerBrief)
        payload = {
            "ok": True,
            "mode": "llm_api",
            "edit_plan": result.model_dump(mode="json"),
        }
        if output_path:
            payload["edit_plan_path"] = str(
                Path(output_path).expanduser().resolve()
            )
        return _print(payload)
    except (PlannerError, RecipeSpecError, LlmClientError) as exc:
        if isinstance(exc, PlannerError):
            return _print(exc.to_dict())
        return _print(
            {
                "ok": False,
                "error_code": str(getattr(exc, "code", type(exc).__name__)),
                "error": str(exc),
            }
        )


def _cmd_validate(args: argparse.Namespace) -> int:
    try:
        vault_enum = _read_vault_enum_file(args.vault_enum_json)
        payload = validate_plan_payload(
            args.edit_plan,
            recipe_path=args.recipe_path,
            vault_enum=vault_enum,
            vault_data_dir=args.vault_data_dir,
            transcript_path=args.transcript_path,
            edited_duration_sec=args.edited_duration_sec,
            brief=args.brief or None,
            workspace_root=args.workspace_root or None,
        )
        return _print(payload)
    except (PlannerError, RecipeSpecError, LlmClientError) as exc:
        if isinstance(exc, PlannerError):
            return _print(exc.to_dict())
        return _print(
            {
                "ok": False,
                "error_code": str(getattr(exc, "code", type(exc).__name__)),
                "error": str(exc),
            }
        )


# Typing helper removed: all inputs are validated via load_recipe/generate.

def main(argv: Sequence[str] | None = None) -> int:
    load_workspace_env()
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command == "health":
        return _cmd_health(args)
    if args.command == "build-brief":
        return _cmd_build_brief(args)
    if args.command == "plan":
        return _cmd_plan(args)
    if args.command == "validate":
        return _cmd_validate(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
