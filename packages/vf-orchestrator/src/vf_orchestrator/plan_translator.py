"""Pure deterministic translation of ``EditPlan`` intents into worker payloads.

This module never imports sibling packages. It only consumes the ``vf_core``
contracts and returns plain JSON-ready dictionaries that the orchestrator
feeds to ``vf-broll``, ``vf-mograph``, ``vf-audio`` and ``vf-captions``.
"""

from __future__ import annotations

from typing import Any

from vf_core.edit_plan import (
    BrollIntent,
    CameraFxIntent,
    EditPlan,
    MoGraphIntent,
    MusicIntent,
    SfxIntent,
)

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


def _slug_id(raw: str, fallback: str) -> str:
    cleaned = "".join(
        character if character.isalnum() or character in "-_" else "_"
        for character in str(raw or "").strip()
    ).strip("_")
    return (cleaned or fallback)[:64]


_slug_asset_id = _slug_id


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


def _broll_item(intent: BrollIntent, index: int) -> dict[str, Any]:
    vault_id = int(intent.vault_asset_id) if intent.vault_asset_id is not None else None
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"broll_{index:02d}"),
        "source": intent.source,
        "start_sec": float(intent.start_sec),
        "end_sec": float(intent.end_sec),
        "vault_asset_id": vault_id,
        "required_tags": [str(tag) for tag in intent.required_tags],
        "query": str(intent.query or ""),
        "motion": _normalize_motion(intent.motion),
        "pip_narrator": _normalize_pip_narrator(intent),
        "pip_corner": _normalize_pip_corner(intent.pip_corner),
        "reason": str(intent.reason or ""),
        "candidate_id": _candidate_id_for(vault_id),
        "use_vault_broll": vault_id is not None,
    }


def to_broll_payload(plan: EditPlan) -> dict[str, Any]:
    """Translate ``plan.brolls`` into B-roll placement payload entries."""
    placements = [
        _broll_item(intent, index)
        for index, intent in enumerate(plan.brolls, start=1)
    ]
    return {
        "aspect_preset": plan.aspect_preset,
        "source_mode": "vault_only",
        "placements": placements,
        "items": placements,
        "count": len(placements),
    }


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
        "start_sec": float(intent.start_sec),
        "end_sec": float(intent.end_sec),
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
        "start_sec": float(intent.start_sec),
        "end_sec": float(intent.end_sec),
        "effect": str(intent.effect or "").strip(),
        "intensity": float(intent.intensity),
        "reason": str(intent.reason or ""),
    }


def to_mograph_payload(plan: EditPlan) -> dict[str, Any]:
    """Translate ``plan.mographs`` and ``plan.camera_fx`` into motion payloads."""
    mograph_items = [
        _mograph_item(intent, index)
        for index, intent in enumerate(plan.mographs, start=1)
    ]
    camera_items = [
        _camera_fx_item(intent, index)
        for index, intent in enumerate(plan.camera_fx, start=1)
    ]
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
    return {
        "aspect_preset": plan.aspect_preset,
        "cards": cards,
        "lower_third": lower_thirds,
        "templates": templates,
        "site_3d": site_3d,
        "camera_fx": camera_items,
        "items": items,
        "count": len(items),
    }


def _music_item(intent: MusicIntent, index: int) -> dict[str, Any]:
    vault_id = int(intent.vault_asset_id) if intent.vault_asset_id is not None else None
    tags = [str(tag) for tag in intent.required_tags]
    query = " ".join(tag.replace(":", " ") for tag in tags).strip() or "music"
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"music_{index:02d}"),
        "start_sec": float(intent.start_sec),
        "end_sec": float(intent.end_sec),
        "loop": bool(intent.loop),
        "base_gain_db": float(intent.base_gain_db),
        "duck_gain_db": float(intent.duck_gain_db),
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
    linked_asset_id = _slug_asset_id(linked, "") if linked else ""
    return {
        "slot_id": intent.slot_id,
        "asset_id": _slug_id(intent.slot_id, f"sfx_{index:02d}"),
        "at_sec": float(intent.at_sec),
        "vault_asset_id": vault_id,
        "required_tags": tags,
        "linked_slot_id": linked,
        "linked_asset_id": linked_asset_id,
        "event_asset_id": linked_asset_id,
        "gain_db": float(intent.gain_db),
        "reason": str(intent.reason or ""),
        "category": _sfx_category(intent),
        "candidate_id": _candidate_id_for(vault_id),
        "query": query,
        "source_mode": "vault_only",
    }


def to_audio_payload(plan: EditPlan) -> dict[str, Any]:
    """Translate ``plan.sfx`` and ``plan.music`` into an audio payload."""
    music = [
        _music_item(intent, index)
        for index, intent in enumerate(plan.music, start=1)
    ]
    sfx = [
        _sfx_item(intent, index)
        for index, intent in enumerate(plan.sfx, start=1)
    ]
    return {
        "aspect_preset": plan.aspect_preset,
        "source_mode": "vault_only",
        "music": music,
        "sfx": sfx,
        "count": len(music) + len(sfx),
    }


def to_captions_payload(plan: EditPlan) -> dict[str, Any]:
    """Translate ``plan.captions`` into a captions configuration payload."""
    effective_mode = (
        str(plan.captions.mode)
        if bool(plan.captions.enabled) and str(plan.captions.mode) != "off"
        else "off"
    )
    return {
        "enabled": bool(plan.captions.enabled) and effective_mode != "off",
        "mode": effective_mode,
        "aspect_preset": plan.aspect_preset,
        "safe_area_enforced": bool(plan.captions.safe_area_enforced),
    }


__all__ = [
    "CARD_KIND_MAP",
    "NATIVE_TEMPLATE_NAMES",
    "resolve_mograph_template",
    "to_audio_payload",
    "to_broll_payload",
    "to_captions_payload",
    "to_mograph_payload",
]
