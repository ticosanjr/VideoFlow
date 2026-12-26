"""CLI ``vf-studio`` for the unified VideoFlow Studio orchestrator."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from vf_core.cli_bridge import WorkerBridgeError
from vf_core.env import configure_clean_cli, load_workspace_env
from vf_core.envelope import strip_final_suffix
from vf_core.melt import render_kdenlive_mp4
from vf_core.results_audit import audit_results
from vf_core.validator import validate_final_project

from . import __version__
from .models import StudioRunReport, StudioRunSpec
from .runner import (
    StudioRunner,
    _normalize_validation_payload,
    compare_decup,
    refresh_run_summary,
    run_doctor,
    run_plan_only,
    run_studio,
)

_MELT_FIX_HINT = (
    "Instale o Kdenlive/melt ou defina VF_MELT_PATH; "
    "o .kdenlive validado foi preservado."
)
_PLANNER_MODE_CHOICES = (
    "auto",
    "llm",
    "deterministic",
    "llm_api",
    "explicit_plan",
    "off",
)


class _PlannerModeConfigError(ValueError):
    """Fail-closed CLI configuration error for planner modes."""

    def __init__(self, code: str, message: str) -> None:
        self.code = str(code)
        super().__init__(str(message))


def _llm_env_configured() -> bool:
    return bool(
        str(os.environ.get("VF_LLM_BASE_URL", "")).strip()
        and str(os.environ.get("VF_LLM_MODEL", "")).strip()
    )


def _resolve_planner_mode(
    raw: str | None,
    *,
    edit_plan_path: str = "",
) -> str:
    requested = str(raw or "auto").strip().lower().replace("-", "_")
    if requested in {"llm_api", "explicit_plan", "off"}:
        return requested
    has_explicit_plan = bool(str(edit_plan_path or "").strip())
    if requested == "llm":
        if not _llm_env_configured():
            raise _PlannerModeConfigError(
                "llm_not_configured",
                "--planner-mode llm exige VF_LLM_BASE_URL e VF_LLM_MODEL",
            )
        return "llm_api"
    if requested == "auto":
        if _llm_env_configured():
            return "llm_api"
        return "explicit_plan" if has_explicit_plan else "off"
    if requested == "deterministic":
        return "explicit_plan" if has_explicit_plan else "off"
    raise _PlannerModeConfigError(
        "invalid_planner_mode",
        f"planner_mode inválido: {raw}",
    )


def _planner_mode_used(report: StudioRunReport) -> str:
    artifacts = report.artifacts if isinstance(report.artifacts, dict) else {}
    plan_info = artifacts.get("plan")
    if isinstance(plan_info, dict):
        used = str(plan_info.get("planner_mode_used") or "").strip()
        if used:
            return used
    used = str(artifacts.get("planner_mode_used") or "").strip()
    if used:
        return used
    for item in report.items:
        used = _planner_mode_used(item)
        if used:
            return used
    return ""


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _report_payload(report: StudioRunReport) -> dict[str, Any]:
    payload = report.model_dump(mode="json")
    used = _planner_mode_used(report)
    if used:
        payload.setdefault("planner_mode_used", used)
    if not report.ok and report.errors:
        first = report.errors[0]
        payload.setdefault(
            "error_code",
            str(first.get("code") or first.get("error_code") or ""),
        )
        if first.get("fix_hint") and not payload.get("fix_hint"):
            payload["fix_hint"] = str(first.get("fix_hint"))
    return payload


def _add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--output-dir",
        "--output",
        dest="output_dir",
        default=None,
        help="pasta de saída (default: <stem>_studio_out ao lado do vídeo)",
    )
    parser.add_argument("--workspace-root", default=None)
    parser.add_argument("--channel-profile", default="default")
    parser.add_argument(
        "--recipe",
        "--recipe-slug",
        dest="recipe_slug",
        default="youtube",
        help="slug ou caminho de recipes/<slug>.md (default: youtube)",
    )
    parser.add_argument(
        "--edit-plan",
        "--edit-plan-path",
        dest="edit_plan_path",
        default="",
        help="edit_plan.json explícito validado fail-closed",
    )
    parser.add_argument(
        "--planner-mode",
        choices=_PLANNER_MODE_CHOICES,
        default="auto",
        help=(
            "auto (llm se VF_LLM_BASE_URL+VF_LLM_MODEL configurados, senão "
            "determinístico), llm (fail-closed) ou deterministic"
        ),
    )
    parser.add_argument(
        "--reuse-plan",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="reutiliza _dados/state/edit_plan.json válido sem chamar o LLM",
    )
    parser.add_argument(
        "--decup-engine",
        choices=("vf_cut", "vf_decup", "ab"),
        default=None,
    )
    parser.add_argument(
        "--ab-primary",
        choices=("vf_cut", "vf_decup"),
        default=None,
        help="motor primário no modo ab (default: vf_cut)",
    )
    parser.add_argument(
        "--decup-profile",
        choices=("conservative", "balanced", "aggressive"),
        default=None,
    )
    parser.add_argument(
        "--decup-fail-policy",
        choices=("best_effort_continue", "strict_stop"),
        default=None,
        help=(
            "política após esgotar tentativas de convergência da decupagem "
            "(default: best_effort_continue)"
        ),
    )
    parser.add_argument(
        "--decup-max-attempts",
        type=int,
        default=None,
        help="tentativas de convergência da decupagem (1..6, default: 4)",
    )
    parser.add_argument(
        "--stages",
        default=None,
        help="lista separada por vírgulas (ex.: decup,broll,audio,captions,finalize)",
    )
    parser.add_argument(
        "--render-mode",
        choices=("none", "preview", "final"),
        default="none",
        help=(
            "none (padrão 2b: só .kdenlive), preview (rascunho melt) "
            "ou final (render melt)"
        ),
    )
    parser.add_argument(
        "--render-melt",
        action="store_true",
        help="alias legado para --render-mode final via runner",
    )
    parser.add_argument(
        "--aspect-preset",
        choices=("landscape_16_9", "portrait_9_16", "square_1_1"),
        default="landscape_16_9",
    )
    parser.add_argument("--auto-approve-clean", action="store_true")
    parser.add_argument(
        "--no-cache",
        dest="use_cache",
        action="store_false",
        default=True,
    )
    parser.add_argument("--vault-data-dir", default="")
    parser.add_argument(
        "--allow-external-fallback",
        dest="allow_external_fallback",
        action="store_true",
        default=None,
        help="fallback externo automático para B-roll em vault_first (default: sim)",
    )
    parser.add_argument(
        "--no-external-fallback",
        dest="allow_external_fallback",
        action="store_false",
        default=None,
        help="desliga o fallback externo automático para B-roll",
    )
    parser.add_argument(
        "--no-external-broll",
        dest="allow_external_fallback",
        action="store_false",
        default=None,
        help=(
            "força B-roll em vault_only (equivalente a --no-external-fallback, "
            "sem chamadas HTTP externas)"
        ),
    )
    parser.add_argument(
        "--ingest-external-to-vault",
        action="store_true",
        default=False,
        help="envia best-effort B-roll externo aprovado para o inbox do Vault",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        default=False,
        help=(
            "modo offline: zero chamadas HTTP; B-roll usa Vault, "
            "catálogo compartilhado e pool local"
        ),
    )
    parser.add_argument(
        "--shared-broll-catalog",
        dest="shared_broll_catalog_path",
        default="",
        help="catálogo B-roll compartilhado (JSON) reutilizado antes de HTTP",
    )
    parser.add_argument(
        "--audio-allow-external-fallback",
        dest="audio_allow_external_fallback",
        action="store_true",
        default=None,
        help="opt-in de fallback externo para áudio (default: não)",
    )
    parser.add_argument(
        "--no-audio-external-fallback",
        dest="audio_allow_external_fallback",
        action="store_false",
        help="mantém áudio em vault_only (default)",
    )
    parser.add_argument("--max-broll-slots", type=int, default=0)
    parser.add_argument("--max-motion-fx", type=int, default=0)
    parser.add_argument("--max-sfx", type=int, default=4)
    parser.add_argument("--auto-graphic", action="store_true")
    parser.add_argument("--motion-template", default="")
    parser.add_argument("--narrator-pip", action="store_true")
    parser.add_argument(
        "--narrator-pip-corner",
        choices=("top_left", "top_right", "bottom_left", "bottom_right"),
        default="bottom_right",
    )
    parser.add_argument("--narrator-pip-source", default="")
    parser.add_argument("--short-count", type=int, default=3)
    parser.add_argument("--shorts-captions", action="store_true")
    parser.add_argument("--source-job-state", default="")
    parser.add_argument("--strict-validation", action="store_true", default=True)
    parser.add_argument("--qa-timeout", type=float, default=0.0)
    parser.add_argument("--worker-timeout", type=float, default=1800.0)
    parser.add_argument(
        "--resume",
        action="store_true",
        default=False,
        help=(
            "reaproveita estágios concluídos somente se fingerprint do vídeo, "
            "edit_plan.json, manifesto e assets continuarem válidos"
        ),
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        default=False,
        help="suprime o progresso ao vivo em stderr (stdout continua JSON puro)",
    )


def _add_input_role_options(
    parser: argparse.ArgumentParser,
    *,
    modes: tuple[str, ...],
) -> None:
    parser.add_argument("inputs", nargs="*", help="vídeos de entrada")
    parser.add_argument("--input", dest="input_args", action="append", default=[])
    parser.add_argument(
        "--mode",
        choices=modes,
        default=None,
    )
    parser.add_argument(
        "--a-roll",
        dest="a_roll_inputs",
        action="append",
        default=[],
    )
    parser.add_argument(
        "--b-roll-source",
        dest="b_roll_source_inputs",
        action="append",
        default=[],
    )
    parser.add_argument(
        "--audio-narrator",
        dest="audio_narrator_inputs",
        action="append",
        default=[],
    )
    parser.add_argument(
        "--screen",
        dest="screen_inputs",
        action="append",
        default=[],
    )

def _collect_role_inputs(args: argparse.Namespace) -> list[Any]:
    raw_entries: list[tuple[str, str]] = []
    for item in getattr(args, "inputs", []) or []:
        raw_entries.append(("a_roll", item))
    for item in getattr(args, "input_args", []) or []:
        role = "a_roll"
        path = item
        if "=" in item:
            prefix, remainder = item.split("=", 1)
            if prefix.strip() in {
                "a_roll",
                "b_roll_source",
                "audio_narrator",
                "screen",
            }:
                role = prefix.strip()
                path = remainder
        raw_entries.append((role, path))
    for attr, role in (
        ("a_roll_inputs", "a_roll"),
        ("b_roll_source_inputs", "b_roll_source"),
        ("audio_narrator_inputs", "audio_narrator"),
        ("screen_inputs", "screen"),
    ):
        for item in getattr(args, attr, []) or []:
            raw_entries.append((role, item))
    return [
        {"path": str(path), "role": role}
        for role, path in raw_entries
        if str(path).strip()
    ]


def _spec_from_args(args: argparse.Namespace, *, mode: str | None = None) -> StudioRunSpec:
    render_mode = str(getattr(args, "render_mode", "none") or "none")
    legacy_render_melt = bool(getattr(args, "render_melt", False))
    payload: dict[str, Any] = {
        "mode": mode
        or getattr(args, "mode", None)
        or "single",
        "inputs": _collect_role_inputs(args),
        "channel_profile": getattr(args, "channel_profile", "default"),
        "recipe_slug": getattr(args, "recipe_slug", None) or "youtube",
        "reuse_plan": bool(getattr(args, "reuse_plan", True)),
        "render_melt": bool(legacy_render_melt and render_mode == "none"),
        "aspect_preset": getattr(args, "aspect_preset", "landscape_16_9"),
        "auto_approve_clean": bool(getattr(args, "auto_approve_clean", False)),
        "ingest_external_to_vault": bool(
            getattr(args, "ingest_external_to_vault", False)
        ),
        "use_cache": bool(getattr(args, "use_cache", True)),
        "vault_data_dir": getattr(args, "vault_data_dir", ""),
        "offline": bool(getattr(args, "offline", False)),
        "shared_broll_catalog_path": str(
            getattr(args, "shared_broll_catalog_path", "") or ""
        ),
        "max_broll_slots": int(getattr(args, "max_broll_slots", 0)),
        "max_motion_fx": int(getattr(args, "max_motion_fx", 0)),
        "max_sfx": int(getattr(args, "max_sfx", 4)),
        "auto_graphic": bool(getattr(args, "auto_graphic", False)),
        "motion_template": getattr(args, "motion_template", ""),
        "narrator_pip": bool(getattr(args, "narrator_pip", False)),
        "narrator_pip_corner": getattr(args, "narrator_pip_corner", "bottom_right"),
        "narrator_pip_source": getattr(args, "narrator_pip_source", ""),
        "short_count": int(getattr(args, "short_count", 3)),
        "shorts_captions": bool(getattr(args, "shorts_captions", False)),
        "strict_validation": bool(getattr(args, "strict_validation", True)),
        "qa_timeout_sec": float(getattr(args, "qa_timeout", 0.0)),
        "worker_timeout_sec": float(getattr(args, "worker_timeout", 1800.0)),
    }
    allow_external = getattr(args, "allow_external_fallback", None)
    if allow_external is not None:
        payload["allow_external_fallback"] = bool(allow_external)
    if payload["offline"]:
        payload["allow_external_fallback"] = False
    audio_allow_external = getattr(
        args,
        "audio_allow_external_fallback",
        None,
    )
    if payload["offline"]:
        payload["audio_allow_external_fallback"] = False
    elif audio_allow_external is not None:
        payload["audio_allow_external_fallback"] = bool(
            audio_allow_external
        )
    if getattr(args, "output_dir", None):
        payload["output_dir"] = str(args.output_dir)
    if getattr(args, "workspace_root", None):
        payload["workspace_root"] = str(args.workspace_root)
    engine = getattr(args, "decup_engine", None)
    if engine:
        payload["decup_engine"] = engine
    ab_primary = getattr(args, "ab_primary", None)
    if ab_primary:
        payload["ab_primary"] = ab_primary
    decup_profile = getattr(args, "decup_profile", None)
    if decup_profile:
        payload["decup_profile"] = decup_profile
    decup_fail_policy = getattr(args, "decup_fail_policy", None)
    if decup_fail_policy:
        payload["decup_fail_policy"] = decup_fail_policy
    decup_max_attempts = getattr(args, "decup_max_attempts", None)
    if decup_max_attempts is not None:
        payload["decup_max_attempts"] = int(decup_max_attempts)
    source_job_state = getattr(args, "source_job_state", "")
    if source_job_state:
        payload["source_job_state"] = str(source_job_state)
    stages = getattr(args, "stages", None)
    if stages:
        payload["stages"] = stages
    edit_plan_path = getattr(args, "edit_plan_path", "")
    if edit_plan_path:
        payload["edit_plan_path"] = str(edit_plan_path)
    payload["planner_mode"] = _resolve_planner_mode(
        getattr(args, "planner_mode", None),
        edit_plan_path=str(edit_plan_path or ""),
    )
    spec = StudioRunSpec.model_validate(payload)
    return spec


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vf-studio")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="executa o pipeline em um ou mais inputs")
    _add_input_role_options(
        run_parser,
        modes=(
            "single",
            "batch_independent",
            "multi_source",
            "short_from_long",
            "short_standalone",
        ),
    )
    _add_common_options(run_parser)

    batch_parser = subparsers.add_parser("batch", help="lote independente de vídeos")
    batch_parser.add_argument("inputs", nargs="+", help="vídeos do lote")
    _add_common_options(batch_parser)

    plan_parser = subparsers.add_parser(
        "plan-only",
        help="executa decupagem + estágio plan (edit_plan.json) sem mídia",
    )
    _add_input_role_options(
        plan_parser,
        modes=("single", "batch_independent", "multi_source"),
    )
    _add_common_options(plan_parser)

    compare_parser = subparsers.add_parser(
        "compare-decup",
        help="compara vf-cut e vf-decup no mesmo vídeo",
    )
    compare_parser.add_argument("video")
    compare_parser.add_argument("--output-dir", "--output", dest="output_dir", required=True)
    compare_parser.add_argument("--workspace-root", default=None)
    compare_parser.add_argument("--channel-profile", default="default")
    compare_parser.add_argument(
        "--decup-profile",
        choices=("conservative", "balanced", "aggressive"),
        default="balanced",
    )
    compare_parser.add_argument(
        "--aspect-preset",
        choices=("landscape_16_9", "portrait_9_16", "square_1_1"),
        default="landscape_16_9",
    )
    compare_parser.add_argument("--auto-approve-clean", action="store_true")
    compare_parser.add_argument(
        "--golden-json",
        default="",
        help="caminho do golden_reference.json opcional",
    )

    health_parser = subparsers.add_parser("health", help="saúde dos workers e do workspace")
    health_parser.add_argument("--workspace-root", default=None)
    health_parser.add_argument("--data-dir", default="")
    health_parser.add_argument("--json", action="store_true")
    health_parser.add_argument(
        "--offline",
        action="store_true",
        help="verifica apenas o workspace/pacotes sem sondar workers",
    )

    catalog_parser = subparsers.add_parser(
        "catalog-enum",
        help="emite o Enum fechado do vf-vault",
    )
    catalog_parser.add_argument("--workspace-root", default=None)
    catalog_parser.add_argument("--data-dir", default="")
    catalog_parser.add_argument("--json", action="store_true")

    doctor_parser = subparsers.add_parser(
        "doctor",
        help=(
            "preflight consolidado de ambiente, disco, APIs mascaradas, "
            "Vault e motores de decupagem"
        ),
    )
    doctor_parser.add_argument("--workspace-root", default=None)
    doctor_parser.add_argument(
        "--data-dir",
        "--vault-data-dir",
        dest="data_dir",
        default="",
    )
    doctor_parser.add_argument("--json", action="store_true")

    resultados_parser = subparsers.add_parser(
        "resultados",
        help="auditoria detalhada de artefatos e execuções MCP",
    )
    resultados_parser.add_argument(
        "target_dir",
        help="pasta de saída (showcase_out) ou projeto a auditar",
    )
    resultados_parser.add_argument(
        "--format",
        choices=("json", "markdown", "md", "both"),
        default="json",
        help="formato da saída no stdout (default: json)",
    )
    resultados_parser.add_argument(
        "--no-write-markdown",
        "--no-write",
        dest="write_markdown",
        action="store_false",
        default=True,
        help="não grava RESULTADOS_AUDITORIA.md no diretório auditado",
    )
    return parser


def _resolve_run_mode(args: argparse.Namespace) -> str:
    if getattr(args, "mode", None):
        return str(args.mode)
    inputs = _collect_role_inputs(args)
    roles = {
        str(item.get("role"))
        for item in inputs
        if isinstance(item, dict)
    }
    if len(inputs) > 1 or roles.difference({"a_roll"}):
        return "multi_source"
    return "single"


def _append_report_error(report: StudioRunReport, error: dict[str, Any]) -> None:
    report.ok = False
    report.errors.append(error)
    stage = str(error.get("stage") or "finalize")
    if stage not in report.stages_failed:
        report.stages_failed.append(stage)


def _render_single_report(report: StudioRunReport, mode: str) -> None:
    final_raw = str(report.final_kdenlive_path or "").strip()
    if not final_raw:
        _append_report_error(
            report,
            {
                "stage": "finalize",
                "code": "final_kdenlive_missing",
                "message": f"--render-mode {mode} exige um .kdenlive final validado",
                "fix_hint": "Inclua finalize nos estágios antes de solicitar render.",
            },
        )
        return
    final_path = Path(final_raw).expanduser().resolve()
    if not final_path.is_file():
        _append_report_error(
            report,
            {
                "stage": "finalize",
                "code": "file_not_found",
                "message": f"projeto final não encontrado: {final_path}",
                "fix_hint": "Reexecute o estágio finalize antes do render.",
            },
        )
        return
    out_dir = (
        Path(report.output_dir).expanduser().resolve()
        if report.output_dir
        else final_path.parent
    )
    job_raw = str(report.job_state_path or "").strip()
    if not job_raw or not Path(job_raw).expanduser().is_file():
        _append_report_error(
            report,
            {
                "stage": "finalize",
                "code": "job_state_missing",
                "message": "JobState ausente para validar o projeto antes do melt",
                "fix_hint": "Reexecute o pipeline para produzir o job_state.",
            },
        )
        return
    job_path = Path(job_raw).expanduser().resolve()
    validation = validate_final_project(
        final_path,
        job_path,
        output_dir=out_dir,
        require_zero_mp4=False,
        write_reports=True,
        strict_editorial=False,
    )
    normalized_validation, _changed = _normalize_validation_payload(validation)
    report.validation = normalized_validation
    report.artifacts["final_validation_report"] = str(
        normalized_validation.get("report_path") or ""
    )
    if normalized_validation.get("ok") is not True:
        errors = normalized_validation.get("errors")
        error_list = list(errors) if isinstance(errors, list) else []
        message = "; ".join(str(item) for item in error_list) or (
            "final project validation failed"
        )
        _append_report_error(
            report,
            {
                "stage": "finalize",
                "code": "final_validation_failed",
                "message": message,
                "details": {
                    "errors": error_list,
                    "warnings": normalized_validation.get("warnings") or [],
                },
            },
        )
        return
    stem = strip_final_suffix(final_path.stem) or "video"
    melt_mode = "preview" if mode == "preview" else "final"
    suffix = "preview" if melt_mode == "preview" else "final"
    output_mp4 = out_dir / f"{stem}_{suffix}.mp4"
    try:
        rendered = render_kdenlive_mp4(
            final_path,
            output_mp4,
            mode=melt_mode,
        )
    except Exception as exc:  # noqa: BLE001 - structured melt failure
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        error: dict[str, Any] = {
            "stage": "finalize",
            "code": code,
            "message": str(exc),
        }
        if code == "melt_not_found":
            error["fix_hint"] = _MELT_FIX_HINT
        _append_report_error(report, error)
        return
    if hasattr(rendered, "model_dump"):
        melted = rendered.model_dump(mode="json")
    elif isinstance(rendered, dict):
        melted = dict(rendered)
    else:
        melted = {
            "project_path": str(final_path),
            "output_path": str(output_mp4),
            "mode": melt_mode,
        }
    report.melt_render = melted
    report.artifacts["melt_mp4"] = str(
        melted.get("output_path") or output_mp4
    )
    report.artifacts["render_mode"] = melt_mode
    if melt_mode == "preview":
        report.artifacts["preview_mp4"] = report.artifacts["melt_mp4"]


def _apply_render_mode(
    report: StudioRunReport,
    mode: str,
) -> StudioRunReport:
    if mode not in {"preview", "final"}:
        return report
    if report.items:
        for item in report.items:
            _apply_render_mode(item, mode)
        failed = [item for item in report.items if not item.ok]
        if failed:
            report.ok = False
            for item in failed:
                for error in item.errors:
                    entry = dict(error)
                    if entry not in report.errors:
                        report.errors.append(entry)
            if "finalize" not in report.stages_failed:
                report.stages_failed.append("finalize")
        else:
            rendered = [item for item in report.items if item.melt_render]
            if rendered:
                report.melt_render = dict(rendered[0].melt_render)
        return report
    if report.ok:
        _render_single_report(report, mode)
    return report


def _cmd_run(args: argparse.Namespace) -> int:
    mode = _resolve_run_mode(args)
    spec = _spec_from_args(args, mode=mode)
    if not spec.inputs and not (
        spec.mode == "short_from_long" and spec.source_job_state
    ):
        _print(
            {
                "ok": False,
                "error_code": "missing_inputs",
                "message": "informe ao menos um vídeo de entrada",
            }
        )
        return 2
    report = run_studio(
        spec,
        output_dir=args.output_dir,
        workspace_root=args.workspace_root,
        resume=bool(getattr(args, "resume", False)),
        quiet=bool(getattr(args, "quiet", False)),
    )
    report = _apply_render_mode(report, str(args.render_mode))
    refresh_run_summary(report)
    _print(_report_payload(report))
    return 0 if report.ok else 1


def _cmd_plan_only(args: argparse.Namespace) -> int:
    mode = _resolve_run_mode(args)
    spec = _spec_from_args(args, mode=mode)
    spec = spec.model_copy(update={"stages": ["decup", "plan"]})
    if not spec.inputs:
        _print(
            {
                "ok": False,
                "error_code": "missing_inputs",
                "message": "informe ao menos um vídeo de entrada",
            }
        )
        return 2
    report = run_plan_only(
        spec,
        output_dir=args.output_dir,
        workspace_root=args.workspace_root,
        resume=bool(getattr(args, "resume", False)),
        quiet=bool(getattr(args, "quiet", False)),
    )
    refresh_run_summary(report)
    _print(_report_payload(report))
    return 0 if report.ok else 1


def _cmd_batch(args: argparse.Namespace) -> int:
    spec = _spec_from_args(args, mode="batch_independent")
    if not spec.inputs:
        _print(
            {
                "ok": False,
                "error_code": "missing_inputs",
                "message": "informe ao menos um vídeo no lote",
            }
        )
        return 2
    report = run_studio(
        spec,
        output_dir=args.output_dir,
        workspace_root=args.workspace_root,
        resume=bool(getattr(args, "resume", False)),
        quiet=bool(getattr(args, "quiet", False)),
    )
    report = _apply_render_mode(report, str(args.render_mode))
    refresh_run_summary(report)
    _print(_report_payload(report))
    return 0 if report.ok else 1


def _cmd_compare_decup(args: argparse.Namespace) -> int:
    payload = compare_decup(
        args.video,
        args.output_dir,
        decup_profile=args.decup_profile,
        channel_profile=args.channel_profile,
        aspect_preset=args.aspect_preset,
        auto_approve_clean=bool(args.auto_approve_clean),
        workspace_root=args.workspace_root,
        golden_json=args.golden_json or None,
    )
    _print(payload)
    return 0 if payload.get("ok") is True else 1


def _cmd_health(args: argparse.Namespace) -> int:
    studio = StudioRunner(workspace_root=args.workspace_root)
    payload = studio.health(
        include_workers=not bool(args.offline),
        data_dir=args.data_dir,
    )
    _print(payload)
    return 0 if payload.get("ok") is True else 1


def _cmd_catalog_enum(args: argparse.Namespace) -> int:
    studio = StudioRunner(workspace_root=args.workspace_root)
    payload = studio.catalog_enum(data_dir=args.data_dir)
    _print(payload)
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    payload = run_doctor(
        workspace_root=args.workspace_root,
        data_dir=args.data_dir,
    )
    _print(payload)
    return 0 if payload.get("ok") is True else 1


def _cmd_resultados(args: argparse.Namespace) -> int:
    payload = audit_results(
        args.target_dir,
        write_markdown=bool(args.write_markdown),
    )
    output_format = str(args.format).lower()
    if not payload.get("ok"):
        _print(payload)
        return (
            2
            if payload.get("error_code") == "target_dir_not_found"
            else 1
        )
    if output_format in {"markdown", "md"}:
        print(payload.get("markdown") or "")
    elif output_format == "both":
        print(payload.get("markdown") or "")
        print()
        _print(payload)
    else:
        _print(payload)
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    load_workspace_env()
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "run": _cmd_run,
        "plan-only": _cmd_plan_only,
        "batch": _cmd_batch,
        "compare-decup": _cmd_compare_decup,
        "health": _cmd_health,
        "catalog-enum": _cmd_catalog_enum,
        "doctor": _cmd_doctor,
        "resultados": _cmd_resultados,
    }
    try:
        handler = handlers.get(str(args.command))
        if handler is None:
            parser.print_help()
            return 2
        return handler(args)
    except BrokenPipeError:
        return 0
    except (WorkerBridgeError, ValueError, OSError) as exc:
        code = getattr(exc, "code", "") or type(exc).__name__
        try:
            _print({"ok": False, "error_code": code, "message": str(exc)})
        except BrokenPipeError:
            return 0
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
