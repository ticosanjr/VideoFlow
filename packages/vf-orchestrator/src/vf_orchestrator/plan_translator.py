"""Pure deterministic translation of ``EditPlan`` intents into worker payloads.

This module never imports sibling packages. It only consumes the ``vf_core``
contracts and returns plain JSON-ready dictionaries that the orchestrator
feeds to ``vf-broll``, ``vf-mograph``, ``vf-audio`` and ``vf-captions``.
"""

from __future__ import annotations

import math
from typing import Any

from vf_core.edit_plan import (
    BrollIntent,
    CameraFxIntent,
    EditPlan,
    MoGraphIntent,
    MusicIntent,
    SfxIntent,
)
from vf_core.mograph_diversity import ensure_distinct_mograph_items
from vf_core.profiles import ChannelProfile
from vf_core.recipe_spec import RecipeSpec

_KEYS_MOTION = frozenset(
    {
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "tilt_up",
        "tilt_down",
        "diagonal_kb",
        "slide_in_right",
        "slide_in_bottom",
        "static",
    }
)
_KEYS_DOCK = frozenset(
    {"auto", "right", "left", "bottom", "top_right", "top_left", "center"}
)
_KEYS_SFX_CATEGORY = frozenset(
    {
        "whoosh",
        "riser",
        "hit",
        "click",
        "pop",
        "typewriter",
        "shutter",
        "sub_drop",
        "ding",
        "glitch",
        "ambience",
    }
)
_SFX_CATEGORY_ALIASES = {
    "impact": "hit",
    "impacts": "hit",
    "transition": "whoosh",
    "swish": "whoosh",
    "beep": "ding",
    "notification": "ding",
    "typing": "typewriter",
    "camera": "shutter",
}


CARD_KIND_MAP: dict[str, str] = {
    "tweet": "tweet",
    "tweet_card": "tweet",
    "headline": "headline",
    "headline_card": "headline",
    "quote": "quote",
    "quote_card": "quote",
    "stat": "stat",
    "stat_card": "stat",
    "comparison": "comparison",
    "comparison_card": "comparison",
    "chart": "chart",
    "chart_card": "chart",
    "code": "code",
    "code_card": "code",
    "list_timeline": "list_timeline",
    "list_timeline_card": "list_timeline",
    "social_comment": "social_comment",
    "social_comment_card": "social_comment",
    "news_brief": "news_brief",
    "news_brief_card": "news_brief",
    "lower_third_card": "lower_third",
    "chapter_title": "chapter_title",
    "chapter_title_card": "chapter_title",
    "metric_grid": "metric_grid",
    "metric_grid_card": "metric_grid",
    "lower_third": "lower_third",
}
NATIVE_TEMPLATE_NAMES: frozenset[str] = frozenset(
    {
        "kpi_counter",
        "bar_chart",
        "lower_third",
        "news_card",
        "kinetic_title",
        "callout_box",
        "line_chart",
        "donut_chart",
        "comparison_table",
        "timeline_steps",
        "quote_card",
        "bullet_checklist",
        "code_block",
        "terminal_command",
        "architecture_flow",
        "prompt_card",
    }
)


def resolve_mograph_template(template: str) -> tuple[str, str]:
    """Resolve a MoGraph template name to ``(route_kind, canonical_name)``.

    Explicit routing contract: all 13 ``CardKind`` names and their ``*_card``
    aliases route to ``render-card`` even when the same cleaned name also
    exists in ``NATIVE_TEMPLATE_NAMES`` (``lower_third``, ``quote_card``).
    Remaining native templates route to ``render-template``.
    """
    cleaned = str(template or "").strip()
    if not cleaned:
        return "", ""
    if cleaned == "site_3d":
        return "site_3d", "site_3d"
    card_kind = CARD_KIND_MAP.get(cleaned)
    if card_kind is not None:
        return "card", card_kind
    if cleaned in NATIVE_TEMPLATE_NAMES:
        return "template", cleaned
    return "", ""


def _finite_float(value: Any, field_name: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"non_finite_plan_value:{field_name}")
    return parsed


def _slug_id(raw: str, fallback: str) -> str:
    cleaned = "".join(
        character if character.isalnum() or character in "-_" else "_"
        for character in str(raw or "").strip()
    ).strip("_")
    return (cleaned or fallback)[:64]


def _normalize_motion(raw: str) -> str:
    cleaned = str(raw or "").strip().lower().replace("-", "_")
    if cleaned in _KEYS_MOTION:
        return cleaned
    aliases = {
        "zoom": "zoom_in",
        "ken_burns": "zoom_in",
        "kenburns": "zoom_in",
        "pan_up": "tilt_up",
        "pan_down": "tilt_down",
        "slide_right": "slide_in_right",
        "slide_bottom": "slide_in_bottom",
        "none": "static",
    }
    mapped = aliases.get(cleaned, "zoom_in")
    return mapped if mapped in _KEYS_MOTION else "zoom_in"


def _normalize_dock(raw: str) -> str:
    cleaned = str(raw or "").strip().lower().replace("-", "_")
    return cleaned if cleaned in _KEYS_DOCK else "auto"


def _normalize_pip_corner(raw: str) -> str:
    cleaned = str(raw or "").strip().lower().replace("-", "_")
    if cleaned in {"bottom_right", "bottom_left", "top_right", "top_left"}:
        return cleaned
    return "bottom_right"


def _normalize_pip_narrator(intent: BrollIntent) -> bool:
    return bool(intent.pip_narrator)


def _sfx_category(intent: SfxIntent) -> str:
    for raw_tag in intent.required_tags:
        tag = str(raw_tag or "").strip().lower()
        suffix = tag.split(":", 1)[1] if ":" in tag else tag
        suffix = suffix.strip().replace("-", "_")
        candidate = _SFX_CATEGORY_ALIASES.get(suffix, suffix)
        if candidate in _KEYS_SFX_CATEGORY:
            return candidate
    reason = str(intent.reason or "").strip().lower()
    for name in _KEYS_SFX_CATEGORY:
        if name in reason:
            return name
    return "whoosh"


def _candidate_id_for(vault_asset_id: int | None) -> str:
    if vault_asset_id is None:
        return ""
    return f"vault-{int(vault_asset_id)}"


def _normalize_broll_kind(raw: str) -> str:
    cleaned = str(raw or "").strip().lower()
    if cleaned in {"video", "image"}:
        return cleaned
    return "auto"


def _broll_item(intent: BrollIntent, index: int) -> dict[str, Any]:
    vault_id = int(intent.vault_asset_id) if intent.vault_asset_id is not None else None
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"broll_{index:02d}"),
        "source": intent.source,
        "kind": _normalize_broll_kind(intent.kind),
        "start_sec": _finite_float(intent.start_sec, "start_sec"),
        "end_sec": _finite_float(intent.end_sec, "end_sec"),
        "vault_asset_id": vault_id,
        "required_tags": [str(tag) for tag in intent.required_tags],
        "query": str(intent.query or ""),
        "motion": _normalize_motion(intent.motion),
        "pip_narrator": _normalize_pip_narrator(intent),
        "pip_corner": _normalize_pip_corner(intent.pip_corner),
        "transition_in": str(getattr(intent, "transition_in", "") or ""),
        "transition_out": str(getattr(intent, "transition_out", "") or ""),
        "reason": str(intent.reason or ""),
        "candidate_id": _candidate_id_for(vault_id),
        "use_vault_broll": vault_id is not None,
    }


def _bool_flag(
    recipe: RecipeSpec | None,
    profile: ChannelProfile | None,
    recipe_field: str,
    profile_field: str,
    *,
    default: bool = True,
) -> bool:
    if recipe is not None:
        return bool(getattr(recipe, recipe_field, default))
    if profile is not None:
        return bool(getattr(profile, profile_field, default))
    return default


def _hide_v1_flag(
    recipe: RecipeSpec | None,
    profile: ChannelProfile | None,
) -> bool:
    if recipe is not None:
        return bool(recipe.hide_v1)
    if profile is not None:
        return bool(profile.hide_v1)
    return False


def _broll_enabled_flag(
    recipe: RecipeSpec | None,
    profile: ChannelProfile | None,
) -> bool:
    if recipe is not None:
        return bool(recipe.broll_enabled)
    if profile is not None:
        return str(profile.broll_coverage_mode) != "off"
    return True


def _pip_mode_flag(
    recipe: RecipeSpec | None,
    profile: ChannelProfile | None,
) -> str:
    if recipe is not None:
        mode = str(getattr(recipe, "pip_mode", "auto") or "auto").strip().lower()
        if mode in {"none", "always", "auto"}:
            return mode
    if profile is not None and profile.hide_v1:
        return "none"
    return "auto"


def is_dark_broll_recipe(
    recipe: RecipeSpec | None,
    profile: ChannelProfile | None = None,
) -> bool:
    """Return True for Dark/faceless recipes that require real 100% B-roll."""
    if recipe is not None:
        if bool(getattr(recipe, "hide_v1", False)):
            return True
        if (
            str(getattr(recipe, "video_kind", "") or "")
            .strip()
            .lower()
            == "dark_faceless"
        ):
            return True
    if profile is not None:
        if bool(getattr(profile, "hide_v1", False)):
            return True
        if (
            str(getattr(profile, "broll_coverage_mode", "") or "")
            .strip()
            .lower()
            == "full_cover"
        ):
            return True
    return False


def recipe_full_broll_coverage(
    recipe: RecipeSpec | None,
    profile: ChannelProfile | None = None,
) -> bool:
    """Return True when the recipe/profile requires continuous 100% B-roll."""
    if _hide_v1_flag(recipe, profile):
        return True
    if _pip_mode_flag(recipe, profile) == "always":
        return True
    if recipe is not None and recipe.broll_enabled:
        target = getattr(recipe, "broll_coverage_target", (0.0, 0.0))
        try:
            low = float(target[0])
        except (TypeError, ValueError, IndexError):
            low = math.nan
        if math.isfinite(low) and low >= 0.99:
            return True
    if profile is not None and str(profile.broll_coverage_mode) == "full_cover":
        return True
    return False


def to_broll_payload(
    plan: EditPlan,
    *,
    recipe: RecipeSpec | None = None,
    profile: ChannelProfile | None = None,
    allow_synthetic_broll: bool = False,
) -> dict[str, Any]:
    """Translate ``plan.brolls`` into B-roll placement payload entries."""
    enabled = _broll_enabled_flag(recipe, profile)
    hide_v1 = _hide_v1_flag(recipe, profile)
    dark_broll = is_dark_broll_recipe(recipe, profile)
    reject_synthetic_media = bool(dark_broll and not allow_synthetic_broll)
    pip_mode = _pip_mode_flag(recipe, profile)
    allow_pip = bool(recipe.allow_pip_narrator) if recipe is not None else True
    placements: list[dict[str, Any]] = []
    if enabled:
        top_corner_index = 0
        for index, intent in enumerate(plan.brolls, start=1):
            item = _broll_item(intent, index)
            if pip_mode == "none" or not allow_pip:
                item["pip_narrator"] = False
            elif pip_mode == "always":
                item["pip_narrator"] = True
                corner = str(item.get("pip_corner") or "")
                if corner not in {"top_right", "top_left"}:
                    corner = (
                        "top_right"
                        if top_corner_index % 2 == 0
                        else "top_left"
                    )
                item["pip_corner"] = corner
                top_corner_index += 1
            placements.append(item)
    distinct_media_required = bool(
        recipe is not None
        and str(getattr(recipe, "slug", "") or "") == "long_dynamic_ready_16x9"
    )
    if distinct_media_required:
        seen_seed_assets: set[tuple[str, int]] = set()
        for item in placements:
            raw_vault_id = item.get("vault_asset_id")
            if (
                isinstance(raw_vault_id, int)
                and not isinstance(raw_vault_id, bool)
                and raw_vault_id > 0
            ):
                seed_key = (str(item.get("kind") or "auto"), raw_vault_id)
                if seed_key in seen_seed_assets:
                    item["vault_asset_id"] = None
                    item["candidate_id"] = ""
                    item["use_vault_broll"] = False
                    item["distinct_media_fallback"] = True
                else:
                    seen_seed_assets.add(seed_key)
    slot_kind_counts = {
        kind: sum(1 for item in placements if item.get("kind") == kind)
        for kind in ("video", "image", "auto")
    }
    enforce_dark_real = bool(dark_broll and not allow_synthetic_broll)
    payload: dict[str, Any] = {
        "aspect_preset": plan.aspect_preset,
        "source_mode": "vault_first" if enforce_dark_real else "vault_only",
        "allow_external_fallback": enforce_dark_real,
        "reject_synthetic_media": reject_synthetic_media,
        "forbid_v1_broll_source": bool(dark_broll),
        "dark_broll": bool(dark_broll),
        "placements": placements,
        "items": placements,
        "count": len(placements),
        "distinct_media_required": distinct_media_required,
        "slot_kind_counts": slot_kind_counts,
    }
    if recipe is not None or profile is not None:
        full_cover = recipe_full_broll_coverage(recipe, profile)
        payload.update(
            {
                "enabled": enabled,
                "hide_v1": hide_v1,
                "full_cover": bool(full_cover),
                "pip_mode": pip_mode,
            }
        )
    return payload


def _mograph_item(intent: MoGraphIntent, index: int) -> dict[str, Any]:
    template = str(intent.template or "").strip()
    route_kind, canonical = resolve_mograph_template(template)
    if route_kind == "site_3d":
        category = "site_3d"
    elif route_kind == "card":
        category = "card"
    elif route_kind == "template":
        category = "template"
    else:
        category = "unknown"
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"mograph_{index:02d}"),
        "kind": "graphic",
        "category": category,
        "template": template,
        "canonical_template": canonical,
        "params": dict(intent.params or {}),
        "start_sec": _finite_float(intent.start_sec, "start_sec"),
        "end_sec": _finite_float(intent.end_sec, "end_sec"),
        "dock": _normalize_dock(intent.dock),
        "alpha": bool(intent.alpha),
        "sync_sfx_tag": str(intent.sync_sfx_tag or ""),
        "reason": str(intent.reason or ""),
    }


def _camera_fx_item(intent: CameraFxIntent, index: int) -> dict[str, Any]:
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"camera_{index:02d}"),
        "kind": "camera_fx",
        "start_sec": _finite_float(intent.start_sec, "start_sec"),
        "end_sec": _finite_float(intent.end_sec, "end_sec"),
        "effect": str(intent.effect or "").strip(),
        "intensity": _finite_float(intent.intensity, "intensity"),
        "reason": str(intent.reason or ""),
    }


def to_mograph_payload(
    plan: EditPlan,
    *,
    recipe: RecipeSpec | None = None,
    profile: ChannelProfile | None = None,
) -> dict[str, Any]:
    """Translate ``plan.mographs`` and ``plan.camera_fx`` into motion payloads."""
    mograph_enabled = _bool_flag(
        recipe,
        profile,
        "mograph_enabled",
        "motion_graphics_enabled",
    )
    camera_enabled = _bool_flag(
        recipe,
        profile,
        "camera_fx_enabled",
        "camera_fx_enabled",
    )
    allowed_templates = (
        {str(template) for template in recipe.allowed_mograph_templates}
        if recipe is not None
        else None
    )
    allowed_camera_effects = (
        {str(effect) for effect in recipe.allowed_camera_fx}
        if recipe is not None
        else None
    )
    mograph_items: list[dict[str, Any]] = []
    if mograph_enabled:
        for index, intent in enumerate(plan.mographs, start=1):
            template = str(intent.template or "").strip()
            if allowed_templates is not None and template not in allowed_templates:
                continue
            if (
                recipe is not None
                and template == "site_3d"
                and not recipe.allow_site_3d
            ):
                continue
            mograph_items.append(_mograph_item(intent, index))
    camera_items: list[dict[str, Any]] = []
    if camera_enabled:
        for index, intent in enumerate(plan.camera_fx, start=1):
            effect = str(intent.effect or "").strip()
            if (
                allowed_camera_effects is not None
                and effect not in allowed_camera_effects
            ):
                continue
            camera_items.append(_camera_fx_item(intent, index))
    mograph_items = ensure_distinct_mograph_items(mograph_items)
    cards = [item for item in mograph_items if item["category"] == "card"]
    lower_thirds = [
        item
        for item in cards
        if item.get("canonical_template") == "lower_third"
    ]
    templates = [
        item for item in mograph_items if item["category"] == "template"
    ]
    site_3d = [item for item in mograph_items if item["category"] == "site_3d"]
    items = [*mograph_items, *camera_items]
    payload: dict[str, Any] = {
        "aspect_preset": plan.aspect_preset,
        "cards": cards,
        "lower_third": lower_thirds,
        "templates": templates,
        "site_3d": site_3d,
        "camera_fx": camera_items,
        "items": items,
        "count": len(items),
    }
    if recipe is not None or profile is not None:
        payload.update(
            {
                "enabled": bool(mograph_enabled or camera_enabled),
                "mograph_enabled": mograph_enabled,
                "camera_fx_enabled": camera_enabled,
                "hide_v1": _hide_v1_flag(recipe, profile),
            }
        )
    return payload


def _music_item(intent: MusicIntent, index: int) -> dict[str, Any]:
    vault_id = int(intent.vault_asset_id) if intent.vault_asset_id is not None else None
    tags = [str(tag) for tag in intent.required_tags]
    query = " ".join(tag.replace(":", " ") for tag in tags).strip() or "music"
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"music_{index:02d}"),
        "start_sec": _finite_float(intent.start_sec, "start_sec"),
        "end_sec": _finite_float(intent.end_sec, "end_sec"),
        "loop": bool(intent.loop),
        "base_gain_db": _finite_float(intent.base_gain_db, "base_gain_db"),
        "duck_gain_db": _finite_float(intent.duck_gain_db, "duck_gain_db"),
        "vault_asset_id": vault_id,
        "required_tags": tags,
        "candidate_id": _candidate_id_for(vault_id),
        "query": query,
        "source_mode": "vault_only",
    }


def _sfx_item(intent: SfxIntent, index: int) -> dict[str, Any]:
    vault_id = int(intent.vault_asset_id) if intent.vault_asset_id is not None else None
    tags = [str(tag) for tag in intent.required_tags]
    query = (
        " ".join(tag.replace(":", " ") for tag in tags).strip()
        or str(intent.reason or "").strip()
        or "sfx"
    )
    linked = str(intent.linked_slot_id or "")
    linked_asset_id = _slug_id(linked, "") if linked else ""
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"sfx_{index:02d}"),
        "at_sec": _finite_float(intent.at_sec, "at_sec"),
        "vault_asset_id": vault_id,
        "required_tags": tags,
        "linked_slot_id": linked,
        "linked_asset_id": linked_asset_id,
        "event_asset_id": linked_asset_id,
        "gain_db": _finite_float(intent.gain_db, "gain_db"),
        "reason": str(intent.reason or ""),
        "category": _sfx_category(intent),
        "candidate_id": _candidate_id_for(vault_id),
        "query": query,
        "source_mode": "vault_only",
    }


def to_audio_payload(
    plan: EditPlan,
    *,
    recipe: RecipeSpec | None = None,
    profile: ChannelProfile | None = None,
) -> dict[str, Any]:
    """Translate ``plan.sfx`` and ``plan.music`` into an audio payload."""
    music_enabled = _bool_flag(
        recipe,
        profile,
        "music_enabled",
        "music_enabled",
    )
    sfx_enabled = _bool_flag(
        recipe,
        profile,
        "sfx_enabled",
        "sfx_enabled",
    )
    music = (
        [
            _music_item(intent, index)
            for index, intent in enumerate(plan.music, start=1)
        ]
        if music_enabled
        else []
    )
    sfx = (
        [
            _sfx_item(intent, index)
            for index, intent in enumerate(plan.sfx, start=1)
        ]
        if sfx_enabled
        else []
    )
    payload: dict[str, Any] = {
        "aspect_preset": plan.aspect_preset,
        "source_mode": "vault_only",
        "music": music,
        "sfx": sfx,
        "count": len(music) + len(sfx),
    }
    if recipe is not None or profile is not None:
        voice_only = not music_enabled and not sfx_enabled
        payload.update(
            {
                "music_enabled": music_enabled,
                "sfx_enabled": sfx_enabled,
                "voice_only": voice_only,
                "normalize_dialogue": True,
                "requested_sections": (["music"] if music_enabled else [])
                + (["sfx"] if sfx_enabled else []),
            }
        )
    return payload


def _caption_mode_for(
    recipe: RecipeSpec | None,
    profile: ChannelProfile | None,
) -> str | None:
    if recipe is not None:
        return str(recipe.captions_mode)
    if profile is not None:
        mode = str(profile.caption_mode)
        if mode in {"off", "smart", "full"}:
            return mode
        return "smart"
    return None


def to_captions_payload(
    plan: EditPlan,
    *,
    recipe: RecipeSpec | None = None,
    profile: ChannelProfile | None = None,
) -> dict[str, Any]:
    """Translate ``plan.captions`` into a captions configuration payload."""
    plan_mode = str(plan.captions.mode)
    plan_enabled = bool(plan.captions.enabled) and plan_mode != "off"
    configured_mode = _caption_mode_for(recipe, profile)
    if configured_mode == "off" or not plan_enabled:
        effective_mode = "off"
    elif configured_mode in {"smart", "full"}:
        effective_mode = configured_mode
    elif plan_mode in {"smart", "full"}:
        effective_mode = plan_mode
    else:
        effective_mode = "smart"
    payload: dict[str, Any] = {
        "enabled": effective_mode != "off",
        "mode": effective_mode,
        "aspect_preset": plan.aspect_preset,
        "safe_area_enforced": bool(plan.captions.safe_area_enforced),
    }
    if recipe is not None:
        preset = str(getattr(recipe, "caption_preset", "") or "").strip()
        if preset:
            payload["preset"] = preset
    if plan.captions.style_rotation:
        payload["style_rotation"] = [
            str(name).strip()
            for name in plan.captions.style_rotation
            if str(name).strip()
        ]
    if plan.captions.size_rotation:
        payload["size_rotation"] = [
            str(name).strip()
            for name in plan.captions.size_rotation
            if str(name).strip()
        ]
    return payload


__all__ = [
    "CARD_KIND_MAP",
    "NATIVE_TEMPLATE_NAMES",
    "is_dark_broll_recipe",
    "recipe_full_broll_coverage",
    "resolve_mograph_template",
    "to_audio_payload",
    "to_broll_payload",
    "to_captions_payload",
    "to_mograph_payload",
]
