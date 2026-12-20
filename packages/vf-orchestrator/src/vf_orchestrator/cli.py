"""CLI ``vf-studio`` for the unified VideoFlow Studio orchestrator."""

from __future__ import annotations

import argparse
import json
from typing import Any

from vf_core.cli_bridge import WorkerBridgeError
from vf_core.env import configure_clean_cli, load_workspace_env

from . import __version__
from .models import StudioRunSpec
from .runner import StudioRunner, compare_decup, run_studio


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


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
        choices=("llm_api", "explicit_plan", "off"),
        default=None,
    )
    parser.add_argument(
        "--reuse-plan",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="reutiliza _dados/state/edit_plan.json válido sem chamar o LLM",
    )
    parser.add_argument(
        "--decup-engine",
        choices=("vf_cut", "vf_decup"),
        default=None,
    )
    parser.add_argument(
        "--decup-profile",
        choices=("conservative", "balanced", "aggressive"),
        default=None,
    )
    parser.add_argument(
        "--stages",
        default=None,
        help="lista separada por vírgulas (ex.: decup,broll,audio,captions,finalize)",
    )
    parser.add_argument("--render-melt", action="store_true")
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
        help="desliga o fallback externo automático para B-roll",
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
    parser.add_argument("--strict-validation", action="store_true", default=True)
    parser.add_argument("--qa-timeout", type=float, default=0.0)
    parser.add_argument("--worker-timeout", type=float, default=1800.0)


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
    payload: dict[str, Any] = {
        "mode": mode
        or getattr(args, "mode", None)
        or "single",
        "inputs": _collect_role_inputs(args),
        "channel_profile": getattr(args, "channel_profile", "default"),
        "recipe_slug": getattr(args, "recipe_slug", None) or "youtube",
        "reuse_plan": bool(getattr(args, "reuse_plan", True)),
        "render_melt": bool(getattr(args, "render_melt", False)),
        "aspect_preset": getattr(args, "aspect_preset", "landscape_16_9"),
        "auto_approve_clean": bool(getattr(args, "auto_approve_clean", False)),
        "use_cache": bool(getattr(args, "use_cache", True)),
        "vault_data_dir": getattr(args, "vault_data_dir", ""),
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
    audio_allow_external = getattr(
        args,
        "audio_allow_external_fallback",
        None,
    )
    if audio_allow_external is not None:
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
    decup_profile = getattr(args, "decup_profile", None)
    if decup_profile:
        payload["decup_profile"] = decup_profile
    stages = getattr(args, "stages", None)
    if stages:
        payload["stages"] = stages
    edit_plan_path = getattr(args, "edit_plan_path", "")
    if edit_plan_path:
        payload["edit_plan_path"] = str(edit_plan_path)
    planner_mode = getattr(args, "planner_mode", None)
    if planner_mode:
        payload["planner_mode"] = planner_mode
    return StudioRunSpec.model_validate(payload)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vf-studio")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="executa o pipeline em um ou mais inputs")
    run_parser.add_argument("inputs", nargs="*", help="vídeos de entrada")
    run_parser.add_argument("--input", dest="input_args", action="append", default=[])
    run_parser.add_argument(
        "--mode",
        choices=("single", "batch_independent", "multi_source"),
        default=None,
    )
    run_parser.add_argument(
        "--a-roll",
        dest="a_roll_inputs",
        action="append",
        default=[],
    )
    run_parser.add_argument(
        "--b-roll-source",
        dest="b_roll_source_inputs",
        action="append",
        default=[],
    )
    run_parser.add_argument(
        "--audio-narrator",
        dest="audio_narrator_inputs",
        action="append",
        default=[],
    )
    run_parser.add_argument(
        "--screen",
        dest="screen_inputs",
        action="append",
        default=[],
    )
    _add_common_options(run_parser)

    batch_parser = subparsers.add_parser("batch", help="lote independente de vídeos")
    batch_parser.add_argument("inputs", nargs="+", help="vídeos do lote")
    _add_common_options(batch_parser)

    plan_parser = subparsers.add_parser(
        "plan-only",
        help="executa decupagem + estágio plan (edit_plan.json) sem mídia",
    )
    plan_parser.add_argument("inputs", nargs="*", help="vídeos de entrada")
    plan_parser.add_argument("--input", dest="input_args", action="append", default=[])
    plan_parser.add_argument(
        "--mode",
        choices=("single", "batch_independent", "multi_source"),
        default=None,
    )
    plan_parser.add_argument(
        "--a-roll",
        dest="a_roll_inputs",
        action="append",
        default=[],
    )
    plan_parser.add_argument(
        "--b-roll-source",
        dest="b_roll_source_inputs",
        action="append",
        default=[],
    )
    plan_parser.add_argument(
        "--audio-narrator",
        dest="audio_narrator_inputs",
        action="append",
        default=[],
    )
    plan_parser.add_argument(
        "--screen",
        dest="screen_inputs",
        action="append",
        default=[],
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


def main(argv: list[str] | None = None) -> int:
    configure_clean_cli()
    load_workspace_env()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            mode = _resolve_run_mode(args)
            spec = _spec_from_args(args, mode=mode)
            if not spec.inputs:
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
            )
            _print(report.model_dump(mode="json"))
            return 0 if report.ok else 1
        if args.command == "plan-only":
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
            report = run_studio(
                spec,
                output_dir=args.output_dir,
                workspace_root=args.workspace_root,
            )
            _print(report.model_dump(mode="json"))
            return 0 if report.ok else 1
        if args.command == "batch":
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
            )
            _print(report.model_dump(mode="json"))
            return 0 if report.ok else 1
        if args.command == "compare-decup":
            payload = compare_decup(
                args.video,
                args.output_dir,
                decup_profile=args.decup_profile,
                channel_profile=args.channel_profile,
                aspect_preset=args.aspect_preset,
                workspace_root=args.workspace_root,
                golden_json=args.golden_json or None,
            )
            _print(payload)
            return 0 if payload.get("ok") is True else 1
        if args.command == "health":
            studio = StudioRunner(workspace_root=args.workspace_root)
            payload = studio.health(
                include_workers=not bool(args.offline),
                data_dir=args.data_dir,
            )
            _print(payload)
            return 0 if payload.get("ok") is True else 1
        if args.command == "catalog-enum":
            studio = StudioRunner(workspace_root=args.workspace_root)
            payload = studio.catalog_enum(data_dir=args.data_dir)
            _print(payload)
            return 0
    except (WorkerBridgeError, ValueError, OSError) as exc:
        code = getattr(exc, "code", "") or type(exc).__name__
        _print({"ok": False, "error_code": code, "message": str(exc)})
        return 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
