"""Fail-closed ``edit_plan.json`` contracts and deterministic validator."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import AspectPreset, VaultEnumCatalog
from .recipe_spec import RecipeSpec

_EPS = 1e-9
_SFX_ID_RE = re.compile(r"^\s*(\d+)")
_WORD_RE = re.compile(r"\w+", flags=re.UNICODE)
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_NON_TEXT_KEYS = frozenset(
    {
        "accent_color",
        "background",
        "color",
        "dock",
        "font",
        "icon",
        "id",
        "position",
        "screenshot_path",
        "style",
        "template",
        "theme",
    }
)


class EditPlanViolation(BaseModel):
    """Structured violation returned by ``validate_edit_plan``."""

    model_config = ConfigDict(extra="forbid")

    code: str
    field_path: str
    message: str
    fix_hint: str


class BrollIntent(BaseModel):
    """One B-roll placement intent on V2 (or fullscreen with PiP)."""

    model_config = ConfigDict(extra="forbid")

    slot_id: str = Field(min_length=1)
    start_sec: float
    end_sec: float
    source: Literal["vault_id", "vault_tags", "b_roll_source"]
    kind: Literal["video", "image", "auto"] = "auto"
    vault_asset_id: int | None = None
    required_tags: list[str] = Field(default_factory=list)
    query: str = ""
    motion: str = "zoom_in"
    pip_narrator: bool = False
    pip_corner: Literal[
        "bottom_right",
        "bottom_left",
        "top_right",
        "top_left",
    ] = "bottom_right"
    transition_in: str = ""
    transition_out: str = ""
    reason: str = ""

    @model_validator(mode="after")
    def _validate_vault_source(self) -> BrollIntent:
        if self.source == "vault_id" and self.vault_asset_id is None:
            raise ValueError("vault_asset_id is required when source='vault_id'")
        return self


class MoGraphIntent(BaseModel):
    """One MoGraph/card placement intent on V4."""

    model_config = ConfigDict(extra="forbid")

    slot_id: str = Field(min_length=1)
    start_sec: float
    end_sec: float
    template: str
    params: dict[str, Any] = Field(default_factory=dict)
    dock: str = "auto"
    alpha: bool = True
    sync_sfx_tag: str = ""
    reason: str = ""


class CameraFxIntent(BaseModel):
    """One camera FX window applied to V1."""

    model_config = ConfigDict(extra="forbid")

    slot_id: str = Field(min_length=1)
    start_sec: float
    end_sec: float
    effect: str
    intensity: float = 1.0
    reason: str = ""


class SfxIntent(BaseModel):
    """One SFX cue (at_sec), optionally linked to a visual slot."""

    model_config = ConfigDict(extra="forbid")

    slot_id: str = Field(min_length=1)
    at_sec: float
    vault_asset_id: int | None = None
    required_tags: list[str] = Field(default_factory=list)
    linked_slot_id: str = ""
    gain_db: float = -18.0
    reason: str = ""


class MusicIntent(BaseModel):
    """One music bed window on A3."""

    model_config = ConfigDict(extra="forbid")

    slot_id: str = Field(min_length=1)
    start_sec: float
    end_sec: float
    vault_asset_id: int | None = None
    required_tags: list[str] = Field(default_factory=list)
    base_gain_db: float = -18.0
    duck_gain_db: float = -28.0
    loop: bool = True


class CaptionIntent(BaseModel):
    """Caption configuration intent."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    mode: Literal["off", "smart", "full"] = "smart"
    safe_area_enforced: bool = True
    style_rotation: list[str] = Field(default_factory=list)
    size_rotation: list[str] = Field(default_factory=list)


class EditPlan(BaseModel):
    """Restricted editorial plan consumed by the orchestrator."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    recipe_slug: str
    aspect_preset: AspectPreset
    edited_duration_sec: float
    brolls: list[BrollIntent] = Field(default_factory=list)
    mographs: list[MoGraphIntent] = Field(default_factory=list)
    camera_fx: list[CameraFxIntent] = Field(default_factory=list)
    sfx: list[SfxIntent] = Field(default_factory=list)
    music: list[MusicIntent] = Field(default_factory=list)
    captions: CaptionIntent = Field(default_factory=CaptionIntent)


def _violation(
    code: str,
    field_path: str,
    message: str,
    fix_hint: str,
) -> EditPlanViolation:
    return EditPlanViolation(
        code=code,
        field_path=field_path,
        message=message,
        fix_hint=fix_hint,
    )


def _check_window(
    *,
    field_path: str,
    start_sec: float,
    end_sec: float,
    duration: float,
    violations: list[EditPlanViolation],
) -> None:
    if end_sec <= start_sec:
        violations.append(
            _violation(
                "interval_invalid_bounds",
                field_path,
                f"intervalo inválido: end_sec={end_sec} deve ser > start_sec={start_sec}",
                "Garanta start_sec < end_sec para todos os intervalos.",
            )
        )
    if start_sec < -_EPS or end_sec > duration + _EPS:
        violations.append(
            _violation(
                "interval_out_of_bounds",
                field_path,
                (
                    f"intervalo [{start_sec}, {end_sec}] fora de "
                    f"[0.0, {duration}]"
                ),
                f"Ajuste o intervalo para ficar dentro de 0.0..{duration}.",
            )
        )


def _validate_intervals(
    plan: EditPlan,
    edited_duration_sec: float,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    sections: tuple[
        tuple[str, Sequence[BrollIntent | MoGraphIntent | CameraFxIntent | MusicIntent]],
        ...,
    ] = (
        ("brolls", plan.brolls),
        ("mographs", plan.mographs),
        ("camera_fx", plan.camera_fx),
        ("music", plan.music),
    )
    for section, items in sections:
        for index, item in enumerate(items):
            _check_window(
                field_path=f"{section}[{index}]",
                start_sec=float(item.start_sec),
                end_sec=float(item.end_sec),
                duration=float(edited_duration_sec),
                violations=violations,
            )
    for index, sfx in enumerate(plan.sfx):
        if sfx.at_sec < -_EPS or sfx.at_sec > edited_duration_sec + _EPS:
            violations.append(
                _violation(
                    "interval_out_of_bounds",
                    f"sfx[{index}].at_sec",
                    (
                        f"at_sec={sfx.at_sec} fora de "
                        f"[0.0, {edited_duration_sec}]"
                    ),
                    f"Ajuste at_sec para ficar dentro de 0.0..{edited_duration_sec}.",
                )
            )
    return violations


def _validate_overlaps(plan: EditPlan) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    sections: tuple[
        tuple[
            str,
            str,
            Sequence[BrollIntent | MoGraphIntent | CameraFxIntent | MusicIntent],
        ],
        ...,
    ] = (
        ("brolls", "track_overlap_v2", plan.brolls),
        ("mographs", "track_overlap_v4", plan.mographs),
        ("camera_fx", "track_overlap_v1", plan.camera_fx),
        ("music", "track_overlap_a3", plan.music),
    )
    for section, code, items in sections:
        for left_index, left in enumerate(items):
            for right_index in range(left_index + 1, len(items)):
                right = items[right_index]
                if (
                    float(left.start_sec) < float(right.end_sec) - _EPS
                    and float(right.start_sec) < float(left.end_sec) - _EPS
                ):
                    violations.append(
                        _violation(
                            code,
                            f"{section}[{right_index}]",
                            (
                                f"{left.slot_id} e {right.slot_id} se "
                                f"sobrepõem na mesma faixa"
                            ),
                            "Remova a sobreposição ajustando start_sec/end_sec.",
                        )
                    )
    return violations


def _validate_camera_fx_visibility(plan: EditPlan) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    for index, camera in enumerate(plan.camera_fx):
        if camera.end_sec <= camera.start_sec:
            continue
        covering = next(
            (
                broll
                for broll in plan.brolls
                if not broll.pip_narrator
                and broll.start_sec <= camera.start_sec + _EPS
                and broll.end_sec >= camera.end_sec - _EPS
            ),
            None,
        )
        if covering is not None:
            violations.append(
                _violation(
                    "camera_fx_hidden_by_broll",
                    f"camera_fx[{index}]",
                    (
                        f"camera_fx {camera.slot_id} fica totalmente coberto "
                        f"pelo B-roll fullscreen {covering.slot_id} sem PiP"
                    ),
                    "Mova o camera_fx para uma janela visível na V1 ou use B-roll com PiP.",
                )
            )
    return violations


def _validate_duration_ranges(
    items: Sequence[Any],
    *,
    section: str,
    bounds: tuple[float, float],
    code: str,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    minimum, maximum = float(bounds[0]), float(bounds[1])
    for index, item in enumerate(items):
        duration = float(item.end_sec) - float(item.start_sec)
        if duration < minimum - _EPS or duration > maximum + _EPS:
            violations.append(
                _violation(
                    code,
                    f"{section}[{index}]",
                    (
                        f"duração {duration:.3f}s fora do intervalo permitido "
                        f"[{minimum}, {maximum}]s"
                    ),
                    (
                        f"Ajuste o slot para duração entre {minimum}s e "
                        f"{maximum}s."
                    ),
                )
            )
    return violations


def _validate_enabled_and_durations(
    plan: EditPlan,
    recipe: RecipeSpec,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    if not recipe.broll_enabled:
        for index, _broll in enumerate(plan.brolls):
            violations.append(
                _violation(
                    "broll_disabled",
                    f"brolls[{index}]",
                    "a receita tem broll_enabled=false",
                    "Remova os brolls ou use uma receita com B-roll habilitado.",
                )
            )
    if not recipe.mograph_enabled:
        for index, _mograph in enumerate(plan.mographs):
            violations.append(
                _violation(
                    "mograph_disabled",
                    f"mographs[{index}]",
                    "a receita tem mograph_enabled=false",
                    "Remova os mographs ou use uma receita com MoGraph habilitado.",
                )
            )
    if not recipe.sfx_enabled:
        for index, _sfx in enumerate(plan.sfx):
            violations.append(
                _violation(
                    "sfx_disabled",
                    f"sfx[{index}]",
                    "a receita tem sfx_enabled=false",
                    "Remova os SFX ou use uma receita com SFX habilitado.",
                )
            )
    if not recipe.music_enabled:
        for index, _music in enumerate(plan.music):
            violations.append(
                _violation(
                    "music_disabled",
                    f"music[{index}]",
                    "a receita tem music_enabled=false",
                    "Remova a música ou use uma receita com música habilitada.",
                )
            )
    violations.extend(
        _validate_duration_ranges(
            plan.brolls,
            section="brolls",
            bounds=recipe.broll_duration_sec,
            code="broll_duration_out_of_range",
        )
    )
    violations.extend(
        _validate_duration_ranges(
            plan.mographs,
            section="mographs",
            bounds=recipe.mograph_duration_sec,
            code="mograph_duration_out_of_range",
        )
    )
    return violations


def _validate_allowed_kinds(
    plan: EditPlan,
    recipe: RecipeSpec,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    allowed_templates = list(recipe.allowed_mograph_templates)
    for index, mograph in enumerate(plan.mographs):
        if mograph.template not in allowed_templates:
            violations.append(
                _violation(
                    "mograph_template_not_allowed",
                    f"mographs[{index}].template",
                    f"template {mograph.template!r} não permitido na receita",
                    "Use um destes templates: " + ", ".join(allowed_templates),
                )
            )
    allowed_effects = list(recipe.allowed_camera_fx)
    for index, camera in enumerate(plan.camera_fx):
        if camera.effect not in allowed_effects:
            violations.append(
                _violation(
                    "camera_fx_effect_not_allowed",
                    f"camera_fx[{index}].effect",
                    f"efeito {camera.effect!r} não permitido na receita",
                    "Use um destes efeitos: " + ", ".join(allowed_effects),
                )
            )
    return violations


def _parse_asset_id(entry: object) -> int | None:
    if isinstance(entry, bool):
        return None
    if isinstance(entry, int):
        return entry if entry > 0 else None
    text = str(entry).strip()
    match = _SFX_ID_RE.match(text)
    if match is None:
        return None
    value = int(match.group(1))
    return value if value > 0 else None


def _allowed_asset_ids(
    vault_enum: VaultEnumCatalog,
    media_types: Sequence[str],
) -> tuple[set[int], bool]:
    ids: set[int] = set()
    found = False
    for media_type in media_types:
        if media_type not in vault_enum.audio_ids:
            continue
        found = True
        for entry in vault_enum.audio_ids.get(media_type, []):
            asset_id = _parse_asset_id(entry)
            if asset_id is not None:
                ids.add(asset_id)
    return ids, found


def _allowed_tags(
    vault_enum: VaultEnumCatalog,
    media_types: Sequence[str],
) -> list[str]:
    tags: set[str] = set()
    for media_type in media_types:
        tags.update(str(tag) for tag in vault_enum.tags_by_type.get(media_type, []))
    return sorted(tags)


def _validate_required_tags(
    *,
    items: Sequence[Any],
    section: str,
    media_types: Sequence[str],
    vault_enum: VaultEnumCatalog,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    allowed = _allowed_tags(vault_enum, media_types)
    allowed_text = ", ".join(allowed) if allowed else "(nenhuma)"
    for index, item in enumerate(items):
        for tag_index, tag in enumerate(item.required_tags):
            if tag in allowed:
                continue
            violations.append(
                _violation(
                    "tag_not_in_vault_enum",
                    f"{section}[{index}].required_tags[{tag_index}]",
                    (
                        f"tag {tag!r} não existe no VaultEnumCatalog para "
                        f"{'/'.join(media_types)}"
                    ),
                    f"Use apenas tags permitidas: {allowed_text}",
                )
            )
    return violations


def _validate_asset_ids(
    *,
    items: Sequence[Any],
    section: str,
    media_types: Sequence[str],
    vault_enum: VaultEnumCatalog,
    require_catalog_list: bool,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    allowed_ids, found_list = _allowed_asset_ids(vault_enum, media_types)
    allowed_text = ", ".join(str(item) for item in sorted(allowed_ids)) or "(nenhum)"
    catalog_empty = (
        not any(vault_enum.tags_by_type.values())
        and not any(vault_enum.audio_ids.values())
        and not vault_enum.labels
    )
    for index, item in enumerate(items):
        raw_id = getattr(item, "vault_asset_id", None)
        if raw_id is None:
            continue
        asset_id = int(raw_id)
        if require_catalog_list and not found_list:
            violations.append(
                _violation(
                    "asset_not_in_vault_enum",
                    f"{section}[{index}].vault_asset_id",
                    (
                        f"vault_asset_id={asset_id} não existe no "
                        f"VaultEnumCatalog para {'/'.join(media_types)}"
                    ),
                    f"Use apenas IDs do VaultEnumCatalog: {allowed_text}",
                )
            )
            continue
        if not found_list and not catalog_empty:
            # Catalog may expose only audio IDs while video/image IDs come
            # from per-window shortlists in PlannerBrief checkpoints.
            continue
        if asset_id not in allowed_ids:
            violations.append(
                _violation(
                    "asset_not_in_vault_enum",
                    f"{section}[{index}].vault_asset_id",
                    (
                        f"vault_asset_id={asset_id} não existe no "
                        f"VaultEnumCatalog para {'/'.join(media_types)}"
                    ),
                    f"Use apenas IDs do VaultEnumCatalog: {allowed_text}",
                )
            )
    return violations


def _validate_broll_transitions(plan: EditPlan) -> list[EditPlanViolation]:
    allowed = {"", "cut", "fade", "slide_right", "slide_up"}
    violations: list[EditPlanViolation] = []
    for index, broll in enumerate(plan.brolls):
        for field_name in ("transition_in", "transition_out"):
            value = str(getattr(broll, field_name, "") or "").strip()
            if value in allowed:
                continue
            violations.append(
                _violation(
                    "broll_transition_invalid",
                    f"brolls[{index}].{field_name}",
                    f"transição {value!r} inválida",
                    "Use cut, fade, slide_right ou slide_up.",
                )
            )
    return violations


def _validate_broll_queries(plan: EditPlan) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    for index, broll in enumerate(plan.brolls):
        if broll.source != "vault_tags":
            continue
        tags = [
            str(tag).strip()
            for tag in broll.required_tags
            if str(tag).strip()
        ]
        query = str(broll.query or "").strip()
        if tags or query:
            continue
        violations.append(
            _violation(
                "empty_broll_query_and_tags",
                f"brolls[{index}].query",
                (
                    "B-roll source='vault_tags' precisa de required_tags "
                    "ou query concreta para consultar o Vault/fallback"
                ),
                "Informe required_tags do Enum ou uma query visual concreta.",
            )
        )
    return violations


def _validate_vault_enum(
    plan: EditPlan,
    vault_enum: VaultEnumCatalog,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    violations.extend(_validate_broll_transitions(plan))
    violations.extend(_validate_broll_queries(plan))
    violations.extend(
        _validate_required_tags(
            items=plan.brolls,
            section="brolls",
            media_types=("video", "image"),
            vault_enum=vault_enum,
        )
    )
    violations.extend(
        _validate_required_tags(
            items=plan.sfx,
            section="sfx",
            media_types=("sfx",),
            vault_enum=vault_enum,
        )
    )
    violations.extend(
        _validate_required_tags(
            items=plan.music,
            section="music",
            media_types=("music",),
            vault_enum=vault_enum,
        )
    )
    violations.extend(
        _validate_asset_ids(
            items=plan.brolls,
            section="brolls",
            media_types=("video", "image"),
            vault_enum=vault_enum,
            require_catalog_list=False,
        )
    )
    violations.extend(
        _validate_asset_ids(
            items=plan.sfx,
            section="sfx",
            media_types=("sfx",),
            vault_enum=vault_enum,
            require_catalog_list=True,
        )
    )
    violations.extend(
        _validate_asset_ids(
            items=plan.music,
            section="music",
            media_types=("music",),
            vault_enum=vault_enum,
            require_catalog_list=True,
        )
    )
    return violations


def _validate_sfx_cooldown_and_gap(
    plan: EditPlan,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    ordered = sorted(
        enumerate(plan.sfx),
        key=lambda item: (float(item[1].at_sec), item[0]),
    )
    minimum_gap = float(recipe.sfx_min_gap_sec)
    for (_prev_index, previous), (curr_index, current) in zip(
        ordered,
        ordered[1:],
        strict=False,
    ):
        gap = float(current.at_sec) - float(previous.at_sec)
        if gap < minimum_gap - _EPS:
            violations.append(
                _violation(
                    "sfx_min_gap_violated",
                    f"sfx[{curr_index}].at_sec",
                    (
                        f"intervalo {gap:.3f}s entre {previous.slot_id} e "
                        f"{current.slot_id} menor que sfx_min_gap_sec="
                        f"{minimum_gap}s"
                    ),
                    f"Separe os SFX em pelo menos {minimum_gap}s.",
                )
            )
    window = int(recipe.sfx_cooldown_uses)
    pool_ids, _found = _allowed_asset_ids(vault_enum, ("sfx",))
    if window <= 0 or len(pool_ids) <= window:
        return violations
    recent_ids: list[int] = []
    for index, sfx in ordered:
        if sfx.vault_asset_id is None:
            continue
        asset_id = int(sfx.vault_asset_id)
        if asset_id in recent_ids[-window:]:
            violations.append(
                _violation(
                    "sfx_cooldown_violated",
                    f"sfx[{index}].vault_asset_id",
                    (
                        f"SFX {sfx.slot_id} reutiliza asset {asset_id} dentro "
                        f"da janela de cooldown de {window} usos"
                    ),
                    f"Use outro asset ou aguarde {window} usos de SFX.",
                )
            )
        recent_ids.append(asset_id)
    return violations


def _count_words(value: Any, *, key: str = "") -> int:
    if key in _NON_TEXT_KEYS:
        return 0
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or _HEX_COLOR_RE.fullmatch(stripped):
            return 0
        return len(_WORD_RE.findall(stripped))
    if isinstance(value, dict):
        return sum(
            _count_words(item, key=str(item_key).lower())
            for item_key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return sum(_count_words(item, key=key) for item in value)
    return 0


def _validate_reading_time(plan: EditPlan) -> list[EditPlanViolation]:
    violations: list[EditPlanViolation] = []
    for index, mograph in enumerate(plan.mographs):
        word_count = _count_words(mograph.params)
        if word_count <= 0:
            continue
        duration = float(mograph.end_sec) - float(mograph.start_sec)
        required = max(2.0, word_count / 3.5)
        if duration + _EPS >= required:
            continue
        violations.append(
            _violation(
                "insufficient_reading_time",
                f"mographs[{index}]",
                (
                    f"MoGraph {mograph.slot_id} com {word_count} palavras tem "
                    f"duração {duration:.3f}s < mínimo {required:.3f}s"
                ),
                f"Estenda o MoGraph para pelo menos {required:.2f}s.",
            )
        )
    return violations


def _validate_safe_area(plan: EditPlan) -> list[EditPlanViolation]:
    if plan.captions.enabled and not plan.captions.safe_area_enforced:
        return [
            _violation(
                "safe_area_not_enforced",
                "captions.safe_area_enforced",
                "legendas habilitadas exigem safe_area_enforced=true",
                "Ative captions.safe_area_enforced para respeitar a área segura.",
            )
        ]
    return []


def validate_edit_plan(
    plan: EditPlan,
    recipe: RecipeSpec,
    vault_enum: VaultEnumCatalog,
    edited_duration_sec: float,
) -> list[EditPlanViolation]:
    """Validate an ``EditPlan`` fail-closed against recipe and Vault enum."""
    duration = float(edited_duration_sec)
    violations: list[EditPlanViolation] = []
    violations.extend(_validate_intervals(plan, duration))
    violations.extend(_validate_overlaps(plan))
    violations.extend(_validate_camera_fx_visibility(plan))
    violations.extend(_validate_enabled_and_durations(plan, recipe))
    violations.extend(_validate_allowed_kinds(plan, recipe))
    violations.extend(_validate_vault_enum(plan, vault_enum))
    violations.extend(_validate_sfx_cooldown_and_gap(plan, recipe, vault_enum))
    violations.extend(_validate_reading_time(plan))
    violations.extend(_validate_safe_area(plan))
    return violations


__all__ = [
    "BrollIntent",
    "CameraFxIntent",
    "CaptionIntent",
    "EditPlan",
    "EditPlanViolation",
    "MoGraphIntent",
    "MusicIntent",
    "SfxIntent",
    "validate_edit_plan",
]
