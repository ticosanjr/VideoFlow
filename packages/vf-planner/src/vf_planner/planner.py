"""Restricted editorial EditPlan generation with one deterministic repair."""

from __future__ import annotations

import copy
import inspect
import json
import math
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
    _MAX_SLICE_WINDOW_TEXT_CHARS,
    PlannerBrief,
    PlannerError,
    PlannerWindow,
    build_planner_brief,
    fetch_vault_enum,
    is_vault_empty,
    load_brief,
    load_job_state,
    load_recipe,
    load_transcript,
    load_vault_enum,
)
from .llm_client import LlmClient, LlmClientError, extract_json_object

_MAX_DEPTH = 8
_MAX_REPAIR_RETRIES = 2
_EPS = 1e-9
_AUDIO_ID_RE = re.compile(r"^\s*(\d+)")
_LONG_VIDEO_THRESHOLD_SEC = 480.0
_PLANNING_WINDOW_SEC = 300.0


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


_EDIT_PLAN_SCHEMA_CACHE: dict[str, Any] | None = None


def _build_edit_plan_schema() -> dict[str, Any]:
    number_or_null = {"type": ["integer", "null"]}
    broll_item = _object_schema(
        {
            "slot_id": {"type": "string"},
            "start_sec": {"type": "number"},
            "end_sec": {"type": "number"},
            "source": {
                "enum": ["vault_id", "vault_tags", "b_roll_source"],
            },
            "kind": {"enum": ["video", "image", "auto"]},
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
            "style_rotation": {
                "type": "array",
                "items": {"type": "string"},
            },
            "size_rotation": {
                "type": "array",
                "items": {"type": "string"},
            },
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


def edit_plan_schema() -> dict[str, Any]:
    """Concise JSON schema for the restricted EditPlan output."""
    global _EDIT_PLAN_SCHEMA_CACHE
    if _EDIT_PLAN_SCHEMA_CACHE is None:
        _EDIT_PLAN_SCHEMA_CACHE = _build_edit_plan_schema()
    return copy.deepcopy(_EDIT_PLAN_SCHEMA_CACHE)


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


def _brief_candidate_ids(brief: PlannerBrief | None) -> set[int]:
    if brief is None:
        return set()
    return {
        int(candidate.asset_id)
        for window in brief.windows
        for candidate in window.candidates
    }


def _filter_brief_broll_violations(
    base_violations: Sequence[EditPlanViolation],
    plan: EditPlan,
    brief_ids: set[int],
) -> list[EditPlanViolation]:
    if not brief_ids:
        return list(base_violations)
    filtered: list[EditPlanViolation] = []
    for violation in base_violations:
        if (
            violation.code == "asset_not_in_vault_enum"
            and violation.field_path.startswith("brolls[")
        ):
            raw_index = violation.field_path[len("brolls[") :].split(
                "]",
                1,
            )[0]
            try:
                broll_index = int(raw_index)
            except ValueError:
                broll_index = -1
            if (
                0 <= broll_index < len(plan.brolls)
                and plan.brolls[broll_index].vault_asset_id is not None
                and int(plan.brolls[broll_index].vault_asset_id) in brief_ids
            ):
                continue
        filtered.append(violation)
    return filtered


def _check_catalog_tags(
    plan: EditPlan,
    catalog: VaultEnumCatalog,
    add: Callable[[str, str, str, str], None],
) -> None:
    tag_checks: tuple[
        tuple[Sequence[Any], str, tuple[str, ...]],
        ...,
    ] = (
        (plan.brolls, "brolls", ("video", "image")),
        (plan.sfx, "sfx", ("sfx",)),
        (plan.music, "music", ("music",)),
    )
    for items, section, media_types in tag_checks:
        allowed_tags = _catalog_tags(catalog, media_types)
        allowed_tags_set = set(allowed_tags)
        allowed_text = _allowed_values_text(allowed_tags)
        for index, item in enumerate(items):
            for tag_index, tag in enumerate(item.required_tags):
                if str(tag) in allowed_tags_set:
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


def _check_catalog_asset_ids(
    plan: EditPlan,
    catalog: VaultEnumCatalog,
    brief_ids: set[int],
    add: Callable[[str, str, str, str], None],
) -> None:
    catalog_empty = is_vault_empty(catalog)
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
        for index, item in enumerate(items):
            raw_id = getattr(item, "vault_asset_id", None)
            if raw_id is None:
                continue
            asset_id = int(raw_id)
            if asset_id in allowed_ids:
                continue
            if not required_list and asset_id in brief_ids:
                continue
            if not required_list and not allowed_ids and not catalog_empty:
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


def _check_recipe_allowlists(
    plan: EditPlan,
    recipe: RecipeSpec,
    add: Callable[[str, str, str, str], None],
) -> None:
    allowed_templates = [
        str(template) for template in recipe.allowed_mograph_templates
    ]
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


def _check_time_bounds(
    plan: EditPlan,
    duration: float,
    add: Callable[[str, str, str, str], None],
) -> None:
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


def _strict_plan_violations(
    plan: EditPlan,
    catalog: VaultEnumCatalog,
    recipe: RecipeSpec,
    edited_duration_sec: float,
    brief_candidate_ids: set[int] | None = None,
) -> list[EditPlanViolation]:
    duration = float(edited_duration_sec)
    brief_ids = {int(asset_id) for asset_id in (brief_candidate_ids or ())}
    base_violations = list(
        validate_edit_plan(plan, recipe, catalog, duration)
    )
    violations = _filter_brief_broll_violations(
        base_violations,
        plan,
        brief_ids,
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

    _check_catalog_tags(plan, catalog, add)
    _check_catalog_asset_ids(plan, catalog, brief_ids, add)
    _check_recipe_allowlists(plan, recipe, add)
    _check_time_bounds(plan, duration, add)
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
) -> Path | None:
    if output_dir is not None:
        return Path(output_dir).expanduser() / "edit_plan_failed_debug.json"
    plan_path = _output_path(
        output_dir=None,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
    )
    if plan_path is not None:
        return plan_path.parent / "edit_plan_failed_debug.json"
    return None


def _write_debug(
    *,
    path: Path | None,
    error_code: str,
    message: str,
    attempts: Sequence[Mapping[str, Any]],
    violations: Sequence[EditPlanViolation] | None = None,
    brief: PlannerBrief | None = None,
    extra: Mapping[str, Any] | None = None,
) -> Path | None:
    if path is None:
        return None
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
    if extra:
        for key, value in extra.items():
            payload.setdefault(str(key), value)
    return write_json_atomic(path, payload)


def _run_repair_loop(
    *,
    target: Any,
    brief: PlannerBrief,
    recipe: RecipeSpec,
    vault: VaultEnumCatalog,
    validation_duration: float,
    schema: Mapping[str, Any],
    retry_budget: int,
    debug_path: Path | None,
    extra_debug: Mapping[str, Any] | None = None,
) -> EditPlan:
    messages: list[dict[str, str]] = build_messages(brief)
    attempts: list[dict[str, Any]] = []
    brief_candidate_ids = _brief_candidate_ids(brief)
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
                extra=extra_debug,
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
                extra=extra_debug,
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
                vault,
                recipe,
                validation_duration,
                brief_candidate_ids=brief_candidate_ids,
            )
        if not violations and plan is not None:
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
            extra=extra_debug,
        )
        details: dict[str, Any] = {"attempts": len(attempts)}
        if extra_debug and "planning_window" in extra_debug:
            details["planning_window"] = extra_debug["planning_window"]
        raise PlannerError(
            "plan_enum_violation",
            message,
            violations=violations,
            details=details,
        )
    raise PlannerError(
        "plan_enum_violation",
        "nenhuma tentativa executada",
    )


def _finite_duration(value: Any) -> float:
    try:
        duration = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise PlannerError(
            "invalid_duration",
            "edited_duration_sec deve ser finito e >= 0",
        ) from exc
    if not math.isfinite(duration) or duration < 0.0:
        raise PlannerError(
            "invalid_duration",
            "edited_duration_sec deve ser finito e >= 0",
        )
    return duration


def _planning_window_ranges(duration: float) -> list[tuple[float, float]]:
    duration = _finite_duration(duration)
    if duration <= 0.0:
        return [(0.0, 0.0)]
    ranges: list[tuple[float, float]] = []
    cursor = 0.0
    while cursor < duration - _EPS:
        end = min(duration, cursor + _PLANNING_WINDOW_SEC)
        ranges.append((round(cursor, 6), round(end, 6)))
        cursor = end
    return ranges or [(0.0, round(duration, 6))]


def _slice_brief_for_window(
    base_brief: PlannerBrief,
    *,
    start: float,
    end: float,
    recent_assets: Sequence[Mapping[str, Any]],
) -> PlannerBrief:
    matching = [
        window
        for window in base_brief.windows
        if window.end_sec > start + _EPS and window.start_sec < end - _EPS
    ]
    text = "\n".join(window.text for window in matching if window.text)
    if len(text) > _MAX_SLICE_WINDOW_TEXT_CHARS:
        text = f"{text[: _MAX_SLICE_WINDOW_TEXT_CHARS - 1].rstrip()}…"
    candidates: list[dict[str, Any]] = []
    seen: set[int] = set()
    for window in matching:
        for candidate in window.candidates:
            if candidate.asset_id in seen:
                continue
            seen.add(candidate.asset_id)
            candidates.append(candidate.model_dump(mode="json"))
            if len(candidates) >= 3:
                break
        if len(candidates) >= 3:
            break
    screen_windows: list[list[float]] = []
    for raw_window in base_brief.screen_recording_windows:
        if len(raw_window) < 2:
            continue
        win_start = max(float(start), float(raw_window[0]))
        win_end = min(float(end), float(raw_window[1]))
        if win_end > win_start + _EPS:
            screen_windows.append([round(win_start, 6), round(win_end, 6)])
    window = PlannerWindow.model_validate(
        {
            "window_id": "w01",
            "start_sec": round(start, 6),
            "end_sec": round(end, 6),
            "text": text,
            "candidates": candidates,
            "screen_recording_windows": screen_windows,
            "forbidden_broll_windows": screen_windows,
        }
    )
    return base_brief.model_copy(
        update={
            "windows": [window],
            "screen_recording_windows": screen_windows,
            "recent_assets": [
                {str(key): value for key, value in item.items()}
                for item in recent_assets
            ],
        }
    )


def _plan_recent_assets(plan: EditPlan) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for broll in plan.brolls:
        if broll.vault_asset_id is not None and int(broll.vault_asset_id) > 0:
            entries.append(
                {"asset_id": int(broll.vault_asset_id), "kind": "broll"}
            )
    for sfx in plan.sfx:
        if sfx.vault_asset_id is not None and int(sfx.vault_asset_id) > 0:
            entries.append({"asset_id": int(sfx.vault_asset_id), "kind": "sfx"})
    for music in plan.music:
        if music.vault_asset_id is not None and int(music.vault_asset_id) > 0:
            entries.append(
                {"asset_id": int(music.vault_asset_id), "kind": "music"}
            )
    return entries


def _merge_recent_assets(
    previous: Sequence[Mapping[str, Any]],
    plan: EditPlan,
) -> list[dict[str, Any]]:
    combined = [
        {str(key): value for key, value in item.items()}
        for item in previous
    ] + _plan_recent_assets(plan)
    unique_reversed: list[dict[str, Any]] = []
    seen: set[tuple[Any, Any]] = set()
    for item in reversed(combined):
        key = (item.get("kind"), item.get("asset_id"))
        if key in seen:
            continue
        seen.add(key)
        unique_reversed.append(item)
        if len(unique_reversed) >= 3:
            break
    return list(reversed(unique_reversed))


def _sort_and_resolve_overlaps(
    items: Sequence[Any],
    *,
    bounds: tuple[float, float] | None = None,
) -> list[Any]:
    ordered = sorted(
        items,
        key=lambda item: (
            float(item.start_sec),
            float(item.end_sec),
            str(item.slot_id),
        ),
    )
    result: list[Any] = []
    for item in ordered:
        if (
            result
            and float(item.start_sec) < float(result[-1].end_sec) - _EPS
        ):
            new_start = round(float(result[-1].end_sec), 6)
            new_duration = float(item.end_sec) - new_start
            if new_duration <= _EPS:
                continue
            if bounds is not None and (
                new_duration < float(bounds[0]) - _EPS
                or new_duration > float(bounds[1]) + _EPS
            ):
                continue
            item = item.model_copy(update={"start_sec": new_start})
        result.append(item)
    return result


def _sanitize_merged_sfx(
    items: Sequence[Any],
    *,
    recipe: RecipeSpec,
    vault: VaultEnumCatalog,
) -> list[Any]:
    ordered = sorted(
        items,
        key=lambda item: (float(item.at_sec), str(item.slot_id)),
    )
    min_gap = float(recipe.sfx_min_gap_sec)
    cooldown_window = int(recipe.sfx_cooldown_uses)
    pool_ids = _catalog_asset_ids(vault, ("sfx",))
    enforce_cooldown = cooldown_window > 0 and len(pool_ids) > cooldown_window
    result: list[Any] = []
    last_at: float | None = None
    recent_ids: list[int] = []
    for item in ordered:
        at_sec = float(item.at_sec)
        if last_at is not None and at_sec - last_at < min_gap - _EPS:
            continue
        updated = item
        if item.vault_asset_id is not None:
            asset_id = int(item.vault_asset_id)
            if enforce_cooldown and asset_id in recent_ids[-cooldown_window:]:
                updated = item.model_copy(update={"vault_asset_id": None})
        result.append(updated)
        last_at = at_sec
        if updated.vault_asset_id is not None:
            recent_ids.append(int(updated.vault_asset_id))
    return result


def _merge_window_plans(
    plans: Sequence[EditPlan],
    *,
    duration: float,
    recipe: RecipeSpec,
    vault: VaultEnumCatalog,
    brief_candidate_ids: set[int] | None = None,
) -> EditPlan:
    if not plans:
        raise PlannerError(
            "plan_enum_violation",
            "nenhuma janela de planejamento produziu EditPlan",
        )
    brolls: list[Any] = []
    mographs: list[Any] = []
    camera_fx: list[Any] = []
    sfx: list[Any] = []
    music_items: list[Any] = []
    counter = 0

    def _next_slot() -> str:
        nonlocal counter
        counter += 1
        return f"slot_{counter:03d}"

    for plan in plans:
        local_map: dict[str, str] = {}
        for item in plan.brolls:
            old_id = item.slot_id
            new_id = _next_slot()
            local_map.setdefault(old_id, new_id)
            brolls.append(item.model_copy(update={"slot_id": new_id}))
        for item in plan.mographs:
            old_id = item.slot_id
            new_id = _next_slot()
            local_map.setdefault(old_id, new_id)
            mographs.append(item.model_copy(update={"slot_id": new_id}))
        for item in plan.camera_fx:
            camera_fx.append(item.model_copy(update={"slot_id": _next_slot()}))
        for item in plan.sfx:
            new_linked = local_map.get(item.linked_slot_id, item.linked_slot_id)
            sfx.append(
                item.model_copy(
                    update={
                        "slot_id": _next_slot(),
                        "linked_slot_id": new_linked,
                    }
                )
            )
        music_items.extend(plan.music)
    merged_music: list[Any] = []
    if music_items:
        first = music_items[0]
        music_start = min(float(item.start_sec) for item in music_items)
        music_end = max(float(item.end_sec) for item in music_items)
        music_start = max(0.0, min(music_start, float(duration)))
        music_end = max(0.0, min(music_end, float(duration)))
        if music_end <= music_start + _EPS:
            music_start = 0.0
            music_end = max(float(duration), music_start + 0.001)
        merged_music = [
            first.model_copy(
                update={
                    "slot_id": _next_slot(),
                    "start_sec": round(music_start, 6),
                    "end_sec": round(music_end, 6),
                }
            )
        ]
    merged_brolls = _sort_and_resolve_overlaps(
        brolls,
        bounds=tuple(float(value) for value in recipe.broll_duration_sec),
    )
    merged_mographs = _sort_and_resolve_overlaps(
        mographs,
        bounds=tuple(
            float(value) for value in recipe.mograph_duration_sec
        ),
    )
    valid_visual_slots = {
        str(item.slot_id)
        for item in (*merged_brolls, *merged_mographs)
    }
    sanitized_sfx = _sanitize_merged_sfx(
        sfx,
        recipe=recipe,
        vault=vault,
    )
    sanitized_sfx = [
        item.model_copy(update={"linked_slot_id": ""})
        if item.linked_slot_id
        and item.linked_slot_id not in valid_visual_slots
        else item
        for item in sanitized_sfx
    ]
    merged = plans[0].model_copy(
        update={
            "recipe_slug": recipe.slug,
            "aspect_preset": recipe.aspect_preset,
            "edited_duration_sec": round(float(duration), 6),
            "brolls": merged_brolls,
            "mographs": merged_mographs,
            "camera_fx": _sort_and_resolve_overlaps(camera_fx),
            "sfx": sanitized_sfx,
            "music": merged_music,
        }
    )
    violations = _strict_plan_violations(
        merged,
        vault,
        recipe,
        float(duration),
        brief_candidate_ids=brief_candidate_ids,
    )
    if violations:
        raise PlannerError(
            "plan_enum_violation",
            f"EditPlan mesclado inválido: {len(violations)} violação(ões)",
            violations=violations,
        )
    return merged


def _generate_windowed_edit_plan(
    *,
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None,
    recipe: RecipeSpec,
    brief: PlannerBrief | None,
    vault_enum: VaultEnumCatalog | Mapping[str, Any] | None,
    job_state: JobState | Mapping[str, Any] | str | Path | None,
    duration: float,
    vault_data_dir: str,
    worker_runner: Callable[..., dict[str, Any]] | None,
    workspace_root: Path | str | None,
    target: Any,
    retry_budget: int,
    max_candidates_per_window: int,
    debug_path: Path | None,
    output_dir: Path | str | None,
    output_path: Path | str | None,
    edit_plan_path: Path | str | None,
) -> EditPlan:
    resolved_vault = (
        load_vault_enum(vault_enum)
        if vault_enum is not None
        else brief.vault_enum
        if brief is not None
        else fetch_vault_enum(
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root,
        )
    )
    schema = edit_plan_schema()
    window_plans: list[EditPlan] = []
    recent_assets: list[dict[str, Any]] = []
    brief_candidate_ids = _brief_candidate_ids(brief)
    for start, end in _planning_window_ranges(float(duration)):
        if brief is not None:
            window_brief = _slice_brief_for_window(
                brief,
                start=start,
                end=end,
                recent_assets=recent_assets,
            )
        else:
            window_brief = build_planner_brief(
                transcript,
                recipe,
                job_state=job_state,
                edited_duration_sec=float(duration),
                vault_enum=resolved_vault,
                vault_data_dir=vault_data_dir,
                worker_runner=worker_runner,
                workspace_root=workspace_root,
                max_candidates_per_window=max_candidates_per_window,
                win_start=start,
                win_end=end,
                recent_assets=recent_assets,
            )
        brief_candidate_ids.update(_brief_candidate_ids(window_brief))
        plan = _run_repair_loop(
            target=target,
            brief=window_brief,
            recipe=recipe,
            vault=resolved_vault,
            validation_duration=float(duration),
            schema=schema,
            retry_budget=retry_budget,
            debug_path=debug_path,
            extra_debug={"planning_window": [start, end]},
        )
        window_plans.append(plan)
        recent_assets = _merge_recent_assets(recent_assets, plan)
    merged = _merge_window_plans(
        window_plans,
        duration=float(duration),
        recipe=recipe,
        vault=resolved_vault,
        brief_candidate_ids=brief_candidate_ids,
    )
    plan_path = _output_path(
        output_dir=output_dir,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
    )
    if plan_path is not None:
        write_json_atomic(plan_path, merged)
    return merged


def _resolve_planning_duration(
    *,
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None,
    brief: PlannerBrief | None,
    job_state: JobState | Mapping[str, Any] | str | Path | None,
    edited_duration_sec: float | None,
) -> float | None:
    if edited_duration_sec is not None:
        return float(edited_duration_sec)
    if brief is not None:
        return float(brief.edited_duration_sec)
    if transcript is not None:
        try:
            return float(load_transcript(transcript).edited_duration_sec)
        except PlannerError:
            return None
    if job_state is not None:
        try:
            job = load_job_state(job_state)
        except PlannerError:
            return None
        if job.edited_transcript_path:
            try:
                return float(
                    load_transcript(job.edited_transcript_path).edited_duration_sec
                )
            except PlannerError:
                return None
    return None


def _resolve_generate_target(
    mode: str,
    *,
    llm_client: Any | None,
    llm_callable: Callable[..., Any] | None,
    llm: Callable[..., Any] | None,
    llm_fn: Callable[..., Any] | None,
    llm_caller: Callable[..., Any] | None,
) -> Any | None:
    if mode != "llm_api":
        return None
    return _resolve_target(
        llm_client=llm_client,
        llm_callable=llm_callable,
        llm=llm,
        llm_fn=llm_fn,
        llm_caller=llm_caller,
    )


def _resolve_generate_recipe_model(
    recipe: RecipeSpec | Mapping[str, Any] | str | Path | None,
    brief: PlannerBrief | None,
) -> RecipeSpec:
    if recipe is not None:
        return (
            recipe
            if isinstance(recipe, RecipeSpec)
            else load_recipe(recipe)
        )
    if brief is not None:
        return brief.recipe
    raise PlannerError("missing_recipe", "RecipeSpec é obrigatório")


def _generate_brief_only(
    *,
    brief: PlannerBrief | None,
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None,
    resolved_recipe_model: RecipeSpec,
    job_state: JobState | Mapping[str, Any] | str | Path | None,
    edited_duration_sec: float | None,
    vault_enum: VaultEnumCatalog | Mapping[str, Any] | None,
    vault_data_dir: str,
    worker_runner: Callable[..., dict[str, Any]] | None,
    workspace_root: Path | str | None,
    max_candidates_per_window: int,
    output_dir: Path | str | None,
    output_path: Path | str | None,
) -> PlannerBrief:
    if brief is None:
        brief = build_planner_brief(
            transcript,
            resolved_recipe_model,
            job_state=job_state,
            edited_duration_sec=edited_duration_sec,
            vault_enum=vault_enum,
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root,
            max_candidates_per_window=max_candidates_per_window,
        )
    if output_dir is not None:
        write_json_atomic(
            Path(output_dir).expanduser() / "planner_brief.json",
            brief,
        )
    if output_path is not None:
        write_json_atomic(Path(output_path).expanduser(), brief)
    return brief


def _generate_single_edit_plan(
    *,
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None,
    resolved_recipe_model: RecipeSpec,
    brief: PlannerBrief | None,
    vault_enum: VaultEnumCatalog | Mapping[str, Any] | None,
    job_state: JobState | Mapping[str, Any] | str | Path | None,
    edited_duration_sec: float | None,
    vault_data_dir: str,
    worker_runner: Callable[..., dict[str, Any]] | None,
    workspace_root: Path | str | None,
    target: Any | None,
    retry_budget: int,
    max_candidates_per_window: int,
    debug_path: Path | None,
    output_dir: Path | str | None,
    output_path: Path | str | None,
    edit_plan_path: Path | str | None,
) -> EditPlan:
    if brief is None:
        brief = build_planner_brief(
            transcript,
            resolved_recipe_model,
            job_state=job_state,
            edited_duration_sec=edited_duration_sec,
            vault_enum=vault_enum,
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root,
            max_candidates_per_window=max_candidates_per_window,
        )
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
    plan = _run_repair_loop(
        target=target,
        brief=brief,
        recipe=resolved_recipe_model,
        vault=resolved_vault,
        validation_duration=duration,
        schema=schema,
        retry_budget=retry_budget,
        debug_path=debug_path,
    )
    plan_path = _output_path(
        output_dir=output_dir,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
    )
    if plan_path is not None:
        write_json_atomic(plan_path, plan)
    return plan


def _generate_llm_edit_plan(
    *,
    transcript: EditedTranscript | Mapping[str, Any] | str | Path | None,
    resolved_recipe_model: RecipeSpec,
    brief: PlannerBrief | None,
    vault_enum: VaultEnumCatalog | Mapping[str, Any] | None,
    job_state: JobState | Mapping[str, Any] | str | Path | None,
    edited_duration_sec: float | None,
    vault_data_dir: str,
    worker_runner: Callable[..., dict[str, Any]] | None,
    workspace_root: Path | str | None,
    target: Any | None,
    retry_budget: int,
    max_candidates_per_window: int,
    debug_path: Path | None,
    output_dir: Path | str | None,
    output_path: Path | str | None,
    edit_plan_path: Path | str | None,
) -> EditPlan:
    planning_duration = _resolve_planning_duration(
        transcript=transcript,
        brief=brief,
        job_state=job_state,
        edited_duration_sec=edited_duration_sec,
    )
    if planning_duration is not None:
        planning_duration = _finite_duration(planning_duration)
    if (
        planning_duration is not None
        and planning_duration > _LONG_VIDEO_THRESHOLD_SEC
    ):
        return _generate_windowed_edit_plan(
            transcript=transcript,
            recipe=resolved_recipe_model,
            brief=brief,
            vault_enum=vault_enum,
            job_state=job_state,
            duration=planning_duration,
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root,
            target=target,
            retry_budget=retry_budget,
            max_candidates_per_window=max_candidates_per_window,
            debug_path=debug_path,
            output_dir=output_dir,
            output_path=output_path,
            edit_plan_path=edit_plan_path,
        )
    return _generate_single_edit_plan(
        transcript=transcript,
        resolved_recipe_model=resolved_recipe_model,
        brief=brief,
        vault_enum=vault_enum,
        job_state=job_state,
        edited_duration_sec=edited_duration_sec,
        vault_data_dir=vault_data_dir,
        worker_runner=worker_runner,
        workspace_root=workspace_root,
        target=target,
        retry_budget=retry_budget,
        max_candidates_per_window=max_candidates_per_window,
        debug_path=debug_path,
        output_dir=output_dir,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
    )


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
        brief = load_brief(brief)
    if edited_duration_sec is not None:
        edited_duration_sec = _finite_duration(edited_duration_sec)
    target = _resolve_generate_target(
        mode,
        llm_client=llm_client,
        llm_callable=llm_callable,
        llm=llm,
        llm_fn=llm_fn,
        llm_caller=llm_caller,
    )
    resolved_recipe_model = _resolve_generate_recipe_model(recipe, brief)
    debug_path = _debug_path(
        output_dir=output_dir,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
    )
    retry_budget = max(0, min(_MAX_REPAIR_RETRIES, int(max_retries)))
    if mode == "brief_only":
        return _generate_brief_only(
            brief=brief,
            transcript=transcript,
            resolved_recipe_model=resolved_recipe_model,
            job_state=job_state,
            edited_duration_sec=edited_duration_sec,
            vault_enum=vault_enum,
            vault_data_dir=vault_data_dir,
            worker_runner=worker_runner,
            workspace_root=workspace_root,
            max_candidates_per_window=max_candidates_per_window,
            output_dir=output_dir,
            output_path=output_path,
        )
    return _generate_llm_edit_plan(
        transcript=transcript,
        resolved_recipe_model=resolved_recipe_model,
        brief=brief,
        vault_enum=vault_enum,
        job_state=job_state,
        edited_duration_sec=edited_duration_sec,
        vault_data_dir=vault_data_dir,
        worker_runner=worker_runner,
        workspace_root=workspace_root,
        target=target,
        retry_budget=retry_budget,
        max_candidates_per_window=max_candidates_per_window,
        debug_path=debug_path,
        output_dir=output_dir,
        output_path=output_path,
        edit_plan_path=edit_plan_path,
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
        resolved_brief = load_brief(brief)
    if edited_duration_sec is not None:
        edited_duration_sec = _finite_duration(edited_duration_sec)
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
        duration = edited_duration_sec
    elif resolved_transcript is not None:
        duration = float(resolved_transcript.edited_duration_sec)
    elif resolved_brief is not None:
        duration = float(resolved_brief.edited_duration_sec)
    else:
        duration = float(parsed_plan.edited_duration_sec)
    duration = _finite_duration(duration)
    violations = _strict_plan_violations(
        parsed_plan,
        resolved_vault,
        resolved_recipe,
        duration,
        brief_candidate_ids=_brief_candidate_ids(resolved_brief),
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
