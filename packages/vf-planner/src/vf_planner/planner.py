"""Restricted editorial EditPlan generation with one deterministic repair."""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vf_core.contracts import (
    EditedTranscript,
    JobState,
    VaultEnumCatalog,
    write_json_atomic,
)
from vf_core.edit_plan import (
    EditPlan,
    EditPlanViolation,
    validate_edit_plan,
)
from vf_core.recipe_spec import RecipeSpec

from .context_builder import (
    PlannerBrief,
    PlannerError,
    build_planner_brief,
    fetch_vault_enum,
    load_recipe,
    load_transcript,
    load_vault_enum,
)
from .llm_client import LlmClient, LlmClientError, extract_json_object

_MAX_DEPTH = 8
_MAX_REPAIR_RETRIES = 2
_EPS = 1e-9
_AUDIO_ID_RE = re.compile(r"^\s*(\d+)")


def _object_schema(
    properties: Mapping[str, Any],
    required: Sequence[str] | None = None,
) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "properties": dict(properties),
    }
    if required:
        schema["required"] = list(required)
    return schema


def edit_plan_schema() -> dict[str, Any]:
    """Concise JSON schema for the restricted EditPlan output."""
    number_or_null = {"type": ["integer", "null"]}
    broll_item = _object_schema(
        {
            "slot_id": {"type": "string"},
            "start_sec": {"type": "number"},
            "end_sec": {"type": "number"},
            "source": {
                "enum": ["vault_id", "vault_tags", "b_roll_source"],
            },
            "vault_asset_id": number_or_null,
            "required_tags": {
                "type": "array",
                "items": {"type": "string"},
            },
            "query": {"type": "string"},
            "motion": {"type": "string"},
            "pip_narrator": {"type": "boolean"},
            "pip_corner": {
                "enum": [
                    "bottom_right",
                    "bottom_left",
                    "top_right",
                    "top_left",
                ]
            },
            "reason": {"type": "string"},
        },
        required=["slot_id", "start_sec", "end_sec", "source"],
    )
    mograph_item = _object_schema(
        {
            "slot_id": {"type": "string"},
            "start_sec": {"type": "number"},
            "end_sec": {"type": "number"},
            "template": {"type": "string"},
            "params": {"type": "object"},
            "dock": {"type": "string"},
            "alpha": {"type": "boolean"},
            "sync_sfx_tag": {"type": "string"},
            "reason": {"type": "string"},
        },
        required=["slot_id", "start_sec", "end_sec", "template"],
    )
    camera_item = _object_schema(
        {
            "slot_id": {"type": "string"},
            "start_sec": {"type": "number"},
            "end_sec": {"type": "number"},
            "effect": {"type": "string"},
            "intensity": {"type": "number"},
            "reason": {"type": "string"},
        },
        required=["slot_id", "start_sec", "end_sec", "effect"],
    )
    sfx_item = _object_schema(
        {
            "slot_id": {"type": "string"},
            "at_sec": {"type": "number"},
            "vault_asset_id": number_or_null,
            "required_tags": {
                "type": "array",
                "items": {"type": "string"},
            },
            "linked_slot_id": {"type": "string"},
            "gain_db": {"type": "number"},
            "reason": {"type": "string"},
        },
        required=["slot_id", "at_sec"],
    )
    music_item = _object_schema(
        {
            "slot_id": {"type": "string"},
            "start_sec": {"type": "number"},
            "end_sec": {"type": "number"},
            "vault_asset_id": number_or_null,
            "required_tags": {
                "type": "array",
                "items": {"type": "string"},
            },
            "base_gain_db": {"type": "number"},
            "duck_gain_db": {"type": "number"},
            "loop": {"type": "boolean"},
        },
        required=["slot_id", "start_sec", "end_sec"],
    )
    captions = _object_schema(
        {
            "enabled": {"type": "boolean"},
            "mode": {"enum": ["off", "smart", "full"]},
            "safe_area_enforced": {"type": "boolean"},
        },
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "EditPlan",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "recipe_slug",
            "aspect_preset",
            "edited_duration_sec",
            "brolls",
            "mographs",
            "camera_fx",
            "sfx",
            "music",
            "captions",
        ],
        "properties": {
            "schema_version": {"const": 1},
            "recipe_slug": {"type": "string"},
            "aspect_preset": {
                "enum": [
                    "landscape_16_9",
                    "portrait_9_16",
                    "square_1_1",
                ]
            },
            "edited_duration_sec": {"type": "number"},
            "brolls": {"type": "array", "items": broll_item},
            "mographs": {"type": "array", "items": mograph_item},
            "camera_fx": {"type": "array", "items": camera_item},
            "sfx": {"type": "array", "items": sfx_item},
            "music": {"type": "array", "items": music_item},
            "captions": captions,
        },
    }


def _recipe_limits(recipe: RecipeSpec) -> dict[str, Any]:
    data = recipe.model_dump(mode="json", exclude={"editorial_instructions_md"})
    return data


def build_system_prompt(recipe: RecipeSpec) -> str:
    """Closed system prompt with instructions, limits, schema and rules."""
    limits = json.dumps(
        _recipe_limits(recipe),
        ensure_ascii=False,
        sort_keys=True,
    )
    schema = json.dumps(
        edit_plan_schema(),
        ensure_ascii=False,
        sort_keys=True,
    )
    instructions = recipe.editorial_instructions_md.strip()
    return "\n".join(
        [
            "Você é o planejador editorial restrito do VideoFlow Studio.",
            "Receba somente o PlannerBrief compacto em JSON e produza um EditPlan.",
            "",
            "## Instruções editoriais da receita",
            instructions or recipe.name,
            "",
            "## Limites numéricos da RecipeSpec",
            limits,
            "",
            "## Schema resumido de EditPlan",
            schema,
            "",
            "## Regras fechadas",
            "- Escolha APENAS vault_asset_id, required_tags, template e effect "
            "presentes no PlannerBrief e nos limites da RecipeSpec.",
            "- Nunca invente IDs, tags, templates ou efeitos fora do menu fechado.",
            "- Respeite safe_area, cooldown, intervalos, durações e reading time.",
            "- Responda SOMENTE com JSON puro, sem markdown, cercas ou texto extra.",
        ]
    )


def build_user_prompt(brief: PlannerBrief) -> str:
    return json.dumps(
        brief.compact_dict(),
        ensure_ascii=False,
        sort_keys=True,
    )


def build_messages(brief: PlannerBrief) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": build_system_prompt(brief.recipe)},
        {"role": "user", "content": build_user_prompt(brief)},
    ]


def build_repair_message(
    previous_response: str,
    violations: Sequence[EditPlanViolation],
) -> str:
    payload = {
        "instruction": (
            "Corrija o EditPlan anterior usando exatamente as violações "
            "abaixo e devolva SOMENTE JSON puro."
        ),
        "previous_response": previous_response,
        "violations": [
            violation.model_dump(mode="json") for violation in violations
        ],
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _schema_violations(exc: ValidationError) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    for error in exc.errors()[:_MAX_DEPTH]:
        loc = error.get("loc") or ()
        field_path = ".".join(str(part) for part in loc) or "$"
        message = str(error.get("msg") or "schema inválido")
        violations.append(
            EditPlanViolation(
                code="schema_validation_error",
                field_path=field_path,
                message=message,
                fix_hint=f"Corrija o campo {field_path} conforme o schema EditPlan.",
            )
        )
    if not violations:
        violations.append(
            EditPlanViolation(
                code="schema_validation_error",
                field_path="$",
                message=str(exc),
                fix_hint="Corrija o JSON conforme o schema EditPlan.",
            )
        )
    return violations


def _parse_catalog_asset_id(entry: object) -> int | None:
    if isinstance(entry, bool):
        return None
    if isinstance(entry, int):
        return entry if entry > 0 else None
    match = _AUDIO_ID_RE.match(str(entry).strip())
    if match is None:
        return None
    value = int(match.group(1))
    return value if value > 0 else None


def _catalog_asset_ids(
    catalog: VaultEnumCatalog,
    media_types: Sequence[str],
) -> set[int]:
    ids: set[int] = set()
    for media_type in media_types:
        for entry in catalog.audio_ids.get(media_type, []):
            parsed = _parse_catalog_asset_id(entry)
            if parsed is not None:
                ids.add(parsed)
    return ids


def _catalog_tags(
    catalog: VaultEnumCatalog,
    media_types: Sequence[str],
) -> list[str]:
    tags: set[str] = set()
    for media_type in media_types:
        tags.update(str(tag) for tag in catalog.tags_by_type.get(media_type, []))
    return sorted(tags)


def _allowed_values_text(values: Sequence[object]) -> str:
    rendered = ", ".join(str(value) for value in values)
    return rendered or "(nenhum)"


def _strict_plan_violations(
    plan: EditPlan,
    catalog: VaultEnumCatalog,
    recipe: RecipeSpec,
    edited_duration_sec: float,
) -> list[EditPlanViolation]:
    duration = float(edited_duration_sec)
    violations = list(
        validate_edit_plan(plan, recipe, catalog, duration)
    )
    seen = {
        (violation.code, violation.field_path)
        for violation in violations
    }

    def add(
        code: str,
        field_path: str,
        message: str,
        fix_hint: str,
    ) -> None:
        key = (code, field_path)
        if key in seen:
            return
        seen.add(key)
        violations.append(
            EditPlanViolation(
                code=code,
                field_path=field_path,
                message=message,
                fix_hint=fix_hint,
            )
        )

    tag_checks: tuple[tuple[Sequence[Any], str, tuple[str, ...]], ...] = (
        (plan.brolls, "brolls", ("video", "image")),
        (plan.sfx, "sfx", ("sfx",)),
        (plan.music, "music", ("music",)),
    )
    for items, section, media_types in tag_checks:
        allowed_tags = _catalog_tags(catalog, media_types)
        allowed_text = _allowed_values_text(allowed_tags)
        for index, item in enumerate(items):
            for tag_index, tag in enumerate(item.required_tags):
                if str(tag) in allowed_tags:
                    continue
                add(
                    "tag_not_in_vault_enum",
                    f"{section}[{index}].required_tags[{tag_index}]",
                    (
                        f"tag {tag!r} não existe no VaultEnumCatalog para "
                        f"{'/'.join(media_types)}"
                    ),
                    f"Use apenas tags permitidas: {allowed_text}",
                )

    asset_checks: tuple[
        tuple[Sequence[Any], str, tuple[str, ...], bool],
        ...,
    ] = (
        (plan.sfx, "sfx", ("sfx",), True),
        (plan.music, "music", ("music",), True),
        (plan.brolls, "brolls", ("video", "image"), False),
    )
    for items, section, media_types, required_list in asset_checks:
        allowed_ids = _catalog_asset_ids(catalog, media_types)
        allowed_text = _allowed_values_text(sorted(allowed_ids))
        catalog_empty = (
            not any(catalog.tags_by_type.values())
            and not any(catalog.audio_ids.values())
            and not catalog.labels
        )
        for index, item in enumerate(items):
            raw_id = getattr(item, "vault_asset_id", None)
            if raw_id is None:
                continue
            asset_id = int(raw_id)
            if asset_id in allowed_ids:
                continue
            if (
                not required_list
                and not allowed_ids
                and not catalog_empty
            ):
                continue
            add(
                "asset_not_in_vault_enum",
                f"{section}[{index}].vault_asset_id",
                (
                    f"vault_asset_id={asset_id} não existe no "
                    f"VaultEnumCatalog para {'/'.join(media_types)}"
                ),
                f"Use apenas IDs do VaultEnumCatalog: {allowed_text}",
            )

    allowed_templates = [str(template) for template in recipe.allowed_mograph_templates]
    templates_text = _allowed_values_text(allowed_templates)
    for index, mograph in enumerate(plan.mographs):
        template = str(mograph.template)
        if template not in allowed_templates:
            add(
                "mograph_template_not_allowed",
                f"mographs[{index}].template",
                f"template {template!r} não permitido na receita",
                f"Use um destes templates: {templates_text}",
            )
        elif template == "site_3d" and not recipe.allow_site_3d:
            add(
                "mograph_template_not_allowed",
                f"mographs[{index}].template",
                "template 'site_3d' exige allow_site_3d=true na receita",
                "Ative allow_site_3d ou remova o template site_3d.",
            )

    allowed_effects = [str(effect) for effect in recipe.allowed_camera_fx]
    effects_text = _allowed_values_text(allowed_effects)
    for index, camera in enumerate(plan.camera_fx):
        effect = str(camera.effect)
        if effect in allowed_effects:
            continue
        add(
            "camera_fx_effect_not_allowed",
            f"camera_fx[{index}].effect",
            f"efeito {effect!r} não permitido na receita",
            f"Use um destes efeitos: {effects_text}",
        )

    window_items: tuple[tuple[str, Sequence[Any]], ...] = (
        ("brolls", plan.brolls),
        ("mographs", plan.mographs),
        ("camera_fx", plan.camera_fx),
        ("music", plan.music),
    )
    for section, items in window_items:
        for index, item in enumerate(items):
            start_sec = float(item.start_sec)
            end_sec = float(item.end_sec)
            if end_sec <= start_sec:
                add(
                    "interval_invalid_bounds",
                    f"{section}[{index}]",
                    (
                        f"intervalo inválido: end_sec={end_sec} deve ser "
                        f"> start_sec={start_sec}"
                    ),
                    "Garanta start_sec < end_sec para todos os intervalos.",
                )
            if start_sec < -_EPS or end_sec > duration + _EPS:
                add(
                    "interval_out_of_bounds",
                    f"{section}[{index}]",
                    (
                        f"intervalo [{start_sec}, {end_sec}] fora de "
                        f"[0.0, {duration}]"
                    ),
                    f"Ajuste o intervalo para ficar dentro de 0.0..{duration}.",
                )

    for index, sfx in enumerate(plan.sfx):
        at_sec = float(sfx.at_sec)
        if at_sec < -_EPS or at_sec > duration + _EPS:
            add(
                "interval_out_of_bounds",
                f"sfx[{index}].at_sec",
                f"at_sec={at_sec} fora de [0.0, {duration}]",
                f"Ajuste at_sec para ficar dentro de 0.0..{duration}.",
            )
    return violations


def validate_plan_against_catalog(
    plan: EditPlan,
    catalog: VaultEnumCatalog,
    recipe_spec: RecipeSpec,
) -> list[str]:
    """Return closed-enum/recipe violations as deterministic text lines."""
    violations = _strict_plan_violations(
        plan,
        catalog,
        recipe_spec,
        float(plan.edited_duration_sec),
    )
    return [
        (
            f"{violation.code}: {violation.field_path}: "
            f"{violation.message} | {violation.fix_hint}"
        )
        for violation in violations
    ]


def _call_llm_method(
    method: Callable[..., Any],
    messages: Sequence[Mapping[str, str]],
    schema: Mapping[str, Any],
) -> Any:
    try:
        signature = inspect.signature(method)
    except (TypeError, ValueError):
        return method(messages)
    params = signature.parameters
    accepts_kwargs = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in params.values()
    )
    if accepts_kwargs or "response_schema" in params:
        return method(messages, response_schema=schema)
    if "schema" in params:
        return method(messages, schema=schema)
    required_positional = [
        parameter
        for parameter in params.values()
        if parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
        and parameter.default is inspect.Parameter.empty
    ]
    if len(required_positional) >= 2:
        return method(messages, schema)
    return method(messages)


def _call_llm(
    target: Any,
    messages: Sequence[Mapping[str, str]],
    schema: Mapping[str, Any],
) -> str:
    if hasattr(target, "complete") and callable(target.complete):
        result = _call_llm_method(target.complete, messages, schema)
    elif hasattr(target, "generate") and callable(target.generate):
        result = _call_llm_method(target.generate, messages, schema)
    elif callable(target):
        result = _call_llm_method(target, messages, schema)
    else:
        raise PlannerError("invalid_llm_target", "alvo LLM inválido")
    if isinstance(result, str):
        return result
    if isinstance(result, bytes):
        return result.decode("utf-8", errors="replace")
    if isinstance(result, Mapping):
        return json.dumps(result, ensure_ascii=False)
    content = getattr(result, "content", None)
    if isinstance(content, str):
        return content
    raise PlannerError(
        "invalid_llm_response",
        f"resposta LLM deve ser texto, recebido {type(result).__name__}",
    )


def _resolve_target(
    *,
    llm_client: Any | None,
    llm_callable: Callable[..., Any] | None,
    llm: Callable[..., Any] | None,
    llm_fn: Callable[..., Any] | None = None,
    llm_caller: Callable[..., Any] | None = None,
) -> Any:
    target = llm_callable or llm or llm_fn or llm_caller or llm_client
    if target is not None:
        return target
    try:
        return LlmClient.from_env()
    except LlmClientError as exc:
        raise PlannerError(exc.code, exc.message) from exc


def _output_path(
    *,
    output_dir: Path | str | None,
    output_path: Path | str | None,
    edit_plan_path: Path | str | None,
) -> Path | None:
    if edit_plan_path is not None:
        return Path(edit_plan_path).expanduser()
    if output_path is not None:
        return Path(output_path).expanduser()
    if output_dir is not None:
        return Path(output_dir).expanduser() / "edit_plan.json"
    return None


def _debug_path(
    *,
    output_dir: Path | str | None,
    output_path: Path | str | None,
    edit_plan_path: Path | str | None,
) -> Path:
    if output_dir is not None:
        return Path(output_dir).expanduser() / "edit_plan_failed_debug.json"
    plan_path = _output_path(
        output_dir=None,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
    )
    if plan_path is not None:
        return plan_path.parent / "edit_plan_failed_debug.json"
    return Path.cwd() / "edit_plan_failed_debug.json"


def _write_debug(
    *,
    path: Path,
    error_code: str,
    message: str,
    attempts: Sequence[Mapping[str, Any]],
    violations: Sequence[EditPlanViolation] | None = None,
    brief: PlannerBrief | None = None,
) -> Path:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "error_code": error_code,
        "error": message,
        "violations": [
            violation.model_dump(mode="json")
            for violation in (violations or [])
        ],
        "attempts": [dict(attempt) for attempt in attempts],
    }
    if brief is not None:
        payload["brief"] = brief.compact_dict()
    return write_json_atomic(path, payload)


def generate_edit_plan(
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None = None,
    recipe: RecipeSpec | Mapping[str, Any] | str | Path | None = None,
    *,
    brief: PlannerBrief | None = None,
    vault_enum: VaultEnumCatalog | Mapping[str, Any] | None = None,
    job_state: JobState | Mapping[str, Any] | str | Path | None = None,
    edited_duration_sec: float | None = None,
    vault_data_dir: str = "",
    worker_runner: Callable[..., dict[str, Any]] | None = None,
    workspace_root: Path | str | None = None,
    mode: str = "llm_api",
    llm_client: Any | None = None,
    llm_callable: Callable[..., Any] | None = None,
    llm: Callable[..., Any] | None = None,
    llm_fn: Callable[..., Any] | None = None,
    llm_caller: Callable[..., Any] | None = None,
    output_dir: Path | str | None = None,
    output_path: Path | str | None = None,
    edit_plan_path: Path | str | None = None,
    max_retries: int = _MAX_REPAIR_RETRIES,
    max_candidates_per_window: int = 3,
) -> EditPlan | PlannerBrief:
    """Generate and validate an EditPlan, with at most ``max_retries`` repairs."""
    if mode not in {"llm_api", "brief_only"}:
        raise PlannerError("invalid_planner_mode", f"modo inválido: {mode}")
    if brief is not None and not isinstance(brief, PlannerBrief):
        if isinstance(brief, Mapping):
            brief = PlannerBrief.model_validate(dict(brief))
        else:
            brief_file = Path(brief).expanduser()
            brief = PlannerBrief.model_validate_json(
                brief_file.read_text(encoding="utf-8-sig")
            )
    target: Any | None = None
    if mode == "llm_api":
        target = _resolve_target(
            llm_client=llm_client,
            llm_callable=llm_callable,
            llm=llm,
            llm_fn=llm_fn,
            llm_caller=llm_caller,
        )
    if brief is None:
        if recipe is None:
            raise PlannerError("missing_recipe", "RecipeSpec é obrigatório")
        brief = build_planner_brief(
            transcript,
            recipe,
            job_state=job_state,
            edited_duration_sec=edited_duration_sec,
            vault_enum=vault_enum,
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root,
            max_candidates_per_window=max_candidates_per_window,
        )
    resolved_recipe = recipe if recipe is not None else brief.recipe
    resolved_recipe_model = (
        resolved_recipe
        if isinstance(resolved_recipe, RecipeSpec)
        else load_recipe(resolved_recipe)
    )
    if mode == "brief_only":
        if output_dir is not None:
            write_json_atomic(
                Path(output_dir).expanduser() / "planner_brief.json",
                brief,
            )
        if output_path is not None:
            write_json_atomic(Path(output_path).expanduser(), brief)
        return brief
    resolved_vault = (
        load_vault_enum(vault_enum)
        if vault_enum is not None
        else brief.vault_enum
    )
    duration = float(
        edited_duration_sec
        if edited_duration_sec is not None
        else brief.edited_duration_sec
    )
    schema = edit_plan_schema()
    messages: list[dict[str, str]] = build_messages(brief)
    attempts: list[dict[str, Any]] = []
    debug_path = _debug_path(
        output_dir=output_dir,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
    )
    retry_budget = max(0, min(_MAX_REPAIR_RETRIES, int(max_retries)))
    total_attempts = retry_budget + 1
    for attempt_number in range(1, total_attempts + 1):
        try:
            raw_response = _call_llm(target, messages, schema)
        except PlannerError:
            raise
        except LlmClientError as exc:
            if exc.code == "llm_not_configured":
                raise PlannerError(exc.code, exc.message) from exc
            attempts.append(
                {
                    "attempt": attempt_number,
                    "error_code": exc.code,
                    "error": exc.message,
                }
            )
            _write_debug(
                path=debug_path,
                error_code=exc.code,
                message=exc.message,
                attempts=attempts,
                brief=brief,
            )
            raise PlannerError(exc.code, exc.message) from exc
        try:
            payload = extract_json_object(raw_response)
        except LlmClientError as exc:
            attempts.append(
                {
                    "attempt": attempt_number,
                    "raw_response": raw_response,
                    "error_code": exc.code,
                    "error": exc.message,
                }
            )
            _write_debug(
                path=debug_path,
                error_code=exc.code,
                message=exc.message,
                attempts=attempts,
                brief=brief,
            )
            raise PlannerError(exc.code, exc.message) from exc

        plan: EditPlan | None = None
        violations: list[EditPlanViolation] = []
        try:
            plan = EditPlan.model_validate(payload)
        except ValidationError as exc:
            violations = _schema_violations(exc)
        else:
            violations = _strict_plan_violations(
                plan,
                resolved_vault,
                resolved_recipe_model,
                duration,
            )
        if not violations and plan is not None:
            plan_path = _output_path(
                output_dir=output_dir,
                output_path=output_path,
                edit_plan_path=edit_plan_path,
            )
            if plan_path is not None:
                write_json_atomic(plan_path, plan)
            return plan
        attempts.append(
            {
                "attempt": attempt_number,
                "raw_response": raw_response,
                "violations": [
                    violation.model_dump(mode="json")
                    for violation in violations
                ],
            }
        )
        if attempt_number < total_attempts:
            messages = [
                *messages,
                {"role": "assistant", "content": raw_response},
                {
                    "role": "user",
                    "content": build_repair_message(
                        raw_response,
                        violations,
                    ),
                },
            ]
            continue
        message = (
            "EditPlan continuou inválido após retries determinísticos "
            f"(max_retries={retry_budget})"
        )
        _write_debug(
            path=debug_path,
            error_code="plan_enum_violation",
            message=message,
            attempts=attempts,
            violations=violations,
            brief=brief,
        )
        raise PlannerError(
            "plan_enum_violation",
            message,
            violations=violations,
            details={"attempts": len(attempts)},
        )
    raise PlannerError(
        "plan_enum_violation",
        "nenhuma tentativa executada",
    )


def _normalize_plan_input(
    value: EditPlan | Mapping[str, Any] | str | Path,
) -> EditPlan:
    if isinstance(value, EditPlan):
        return value
    if isinstance(value, Mapping):
        return EditPlan.model_validate(dict(value))
    path = Path(value).expanduser()
    if path.is_file():
        return EditPlan.model_validate_json(
            path.read_text(encoding="utf-8-sig")
        )
    return EditPlan.model_validate_json(str(value))


def validate_plan_payload(
    plan: EditPlan | Mapping[str, Any] | str | Path,
    *,
    recipe: RecipeSpec | Mapping[str, Any] | str | Path | None = None,
    recipe_path: str | Path | None = None,
    vault_enum: VaultEnumCatalog | Mapping[str, Any] | None = None,
    vault_data_dir: str = "",
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None = None,
    transcript_path: str | Path | None = None,
    edited_duration_sec: float | None = None,
    brief: PlannerBrief | Mapping[str, Any] | str | Path | None = None,
    worker_runner: Callable[..., dict[str, Any]] | None = None,
    workspace_root: Path | str | None = None,
) -> dict[str, Any]:
    """Validate a proposed EditPlan payload against recipe + closed Vault enum."""
    resolved_brief: PlannerBrief | None = None
    if brief is not None:
        if isinstance(brief, PlannerBrief):
            resolved_brief = brief
        elif isinstance(brief, Mapping):
            resolved_brief = PlannerBrief.model_validate(dict(brief))
        else:
            path = Path(brief).expanduser()
            resolved_brief = PlannerBrief.model_validate_json(
                path.read_text(encoding="utf-8-sig")
            )
    try:
        parsed_plan = _normalize_plan_input(plan)
    except (ValidationError, OSError, ValueError) as exc:
        violations = (
            _schema_violations(exc)
            if isinstance(exc, ValidationError)
            else [
                EditPlanViolation(
                    code="invalid_edit_plan",
                    field_path="$",
                    message=str(exc),
                    fix_hint="Corrija o JSON conforme o schema EditPlan.",
                )
            ]
        )
        return {
            "ok": False,
            "valid": False,
            "error_code": "invalid_edit_plan",
            "violations": [
                violation.model_dump(mode="json") for violation in violations
            ],
        }
    if recipe_path is not None and str(recipe_path).strip():
        resolved_recipe = load_recipe(recipe_path)
    elif recipe is not None:
        resolved_recipe = load_recipe(recipe)
    elif resolved_brief is not None:
        resolved_recipe = resolved_brief.recipe
    else:
        raise PlannerError("missing_recipe", "RecipeSpec é obrigatório")
    if vault_enum is not None:
        resolved_vault = load_vault_enum(vault_enum)
    elif resolved_brief is not None:
        resolved_vault = resolved_brief.vault_enum
    else:
        resolved_vault = fetch_vault_enum(
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root,
        )
    resolved_transcript: EditedTranscript | None = None
    if transcript_path is not None and str(transcript_path).strip():
        resolved_transcript = load_transcript(transcript_path)
    elif transcript is not None:
        resolved_transcript = load_transcript(transcript)
    if edited_duration_sec is not None:
        duration = float(edited_duration_sec)
    elif resolved_transcript is not None:
        duration = float(resolved_transcript.edited_duration_sec)
    elif resolved_brief is not None:
        duration = float(resolved_brief.edited_duration_sec)
    else:
        duration = float(parsed_plan.edited_duration_sec)
    violations = _strict_plan_violations(
        parsed_plan,
        resolved_vault,
        resolved_recipe,
        duration,
    )
    return {
        "ok": not violations,
        "valid": not violations,
        "violations": [
            violation.model_dump(mode="json") for violation in violations
        ],
    }


__all__ = [
    "build_messages",
    "build_repair_message",
    "build_system_prompt",
    "build_user_prompt",
    "edit_plan_schema",
    "generate_edit_plan",
    "validate_edit_plan",
    "validate_plan_against_catalog",
    "validate_plan_payload",
]
