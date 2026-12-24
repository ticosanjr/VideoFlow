"""Deterministic diversity guards for duplicated MoGraph render payloads.

Plan translators and motion pipelines often receive repeated templates at
different timeline positions with the same visual payload. Rendering those
cards byte-for-byte identically makes the final Kdenlive Project Bin contain
duplicate ``file_hash`` assets. This module keeps the first payload intact
and applies a subtle, deterministic visual variation to each duplicate so
distinct cards always have distinct rendered bytes.
"""

from __future__ import annotations

import colorsys
import copy
import json
from collections.abc import Mapping, Sequence
from typing import Any

_NATIVE_TEMPLATE_NAMES = frozenset(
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
_CARD_TEMPLATE_NAMES = frozenset(
    {
        "tweet",
        "tweet_card",
        "headline",
        "headline_card",
        "quote",
        "quote_card",
        "stat",
        "stat_card",
        "comparison",
        "comparison_card",
        "chart",
        "chart_card",
        "code",
        "code_card",
        "list_timeline",
        "list_timeline_card",
        "social_comment",
        "social_comment_card",
        "news_brief",
        "news_brief_card",
        "lower_third_card",
        "chapter_title",
        "chapter_title_card",
        "metric_grid",
        "metric_grid_card",
    }
)
_DEFAULT_CARD_ACCENT = "#1d9bf0"
_DEFAULT_TEMPLATE_ACCENT = "#ffd60a"


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def _resolve_family(item: Mapping[str, Any], template: str) -> str:
    explicit = str(
        item.get("family") or item.get("category") or ""
    ).strip().casefold()
    if explicit in {"card", "template", "site_3d"}:
        return explicit
    if template == "site_3d":
        return "site_3d"
    if template in _CARD_TEMPLATE_NAMES:
        return "card"
    if template in _NATIVE_TEMPLATE_NAMES:
        return "template"
    if str(item.get("kind") or "") == "graphic":
        return "template"
    return ""


def _template_name(item: Mapping[str, Any]) -> str:
    return str(
        item.get("canonical_template")
        or item.get("template")
        or ""
    ).strip()


def _duration_seconds(item: Mapping[str, Any]) -> float:
    raw = item.get("duration_sec")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return round(float(raw), 3)
    try:
        start = float(item.get("start_sec") or 0.0)
        end = float(item.get("end_sec") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if end > start:
        return round(end - start, 3)
    return 0.0


def _render_signature(
    *,
    family: str,
    template: str,
    params: Mapping[str, Any],
    duration_sec: float,
    dock: str,
    theme: str,
) -> str:
    _ = duration_sec
    return _canonical_json(
        {
            "family": family,
            "template": template,
            "params": dict(params),
            "dock": dock,
            "theme": theme,
        }
    )


def _unique_color(seed: int, forbidden: set[str]) -> str:
    index = max(0, int(seed))
    for offset in range(2048):
        step = index + offset
        hue = (step * 0.6180339887498949) % 1.0
        lightness = 0.50 + 0.08 * ((step % 5) - 2) / 2.0
        saturation = 0.72 + 0.10 * ((step % 3) - 1)
        red, green, blue = colorsys.hls_to_rgb(
            hue,
            max(0.35, min(0.65, lightness)),
            max(0.55, min(0.90, saturation)),
        )
        color = (
            f"#{int(round(red * 255)):02x}"
            f"{int(round(green * 255)):02x}"
            f"{int(round(blue * 255)):02x}"
        )
        if color.casefold() not in forbidden:
            return color
    return f"#{(seed * 2654435761) & 0xFFFFFF:06x}"


def _existing_accent(family: str, params: Mapping[str, Any]) -> str:
    if family == "card":
        style = params.get("style")
        if isinstance(style, Mapping):
            raw = str(style.get("accent_color") or "").strip().casefold()
            if raw:
                return raw
        return _DEFAULT_CARD_ACCENT
    if family == "template":
        raw = str(params.get("accent_color") or "").strip().casefold()
        return raw or _DEFAULT_TEMPLATE_ACCENT
    return ""


def _vary_params(
    *,
    family: str,
    params: dict[str, Any],
    ordinal: int,
    forbidden_accents: set[str],
    used_tilts: set[float],
) -> dict[str, Any]:
    varied = copy.deepcopy(params)
    if family == "card":
        style_raw = varied.get("style")
        style = (
            copy.deepcopy(dict(style_raw))
            if isinstance(style_raw, Mapping)
            else {}
        )
        color = _unique_color(ordinal + 7, forbidden_accents)
        color = color.casefold()
        style["accent_color"] = color
        style["border_glow"] = True
        varied["style"] = style
        forbidden_accents.add(color)
        return varied
    if family == "template":
        color = _unique_color(ordinal + 7, forbidden_accents)
        color = color.upper()
        varied["accent_color"] = color
        # Internal hint consumed by vf_mograph.templates.render_template so
        # every native template (even ones not reading accent_color) has a
        # subtle visible accent/border variation.
        varied["_vf_variant_css"] = color
        forbidden_accents.add(color.casefold())
        return varied
    if family == "site_3d":
        try:
            base = float(varied.get("tilt_y_deg", -12.0))
        except (TypeError, ValueError):
            base = -12.0
        candidate = base
        for step in range(1, 256):
            raw = base + (ordinal + step) * 1.25
            wrapped = ((raw + 45.0) % 90.0) - 45.0
            candidate = round(wrapped, 3)
            if candidate not in used_tilts:
                break
        varied["tilt_y_deg"] = candidate
        used_tilts.add(candidate)
        return varied
    return varied


def ensure_distinct_mograph_items(
    items: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return copies of ``items`` with duplicate render payloads varied.

    Items may be plan-translation dictionaries or motion placement
    dictionaries. ``params`` is copied/updated without mutating the input.
    Items with different templates, params, duration, dock or theme are
    preserved untouched. For duplicates, card/native templates receive a
    deterministic accent-colour variation and ``site_3d`` receives a subtle
    deterministic tilt variation, guaranteeing different rendered content.
    """
    result: list[dict[str, Any]] = []
    seen_signatures: set[str] = set()
    used_accents: dict[str, set[str]] = {}
    used_tilts: dict[str, set[float]] = {}
    duplicate_index: dict[str, int] = {}

    for raw_item in items:
        item = dict(raw_item)
        template = _template_name(item)
        family = _resolve_family(item, template)
        raw_params = item.get("params")
        params = (
            copy.deepcopy(dict(raw_params))
            if isinstance(raw_params, Mapping)
            else {}
        )
        duration_sec = _duration_seconds(item)
        dock = str(item.get("dock") or "auto").strip().casefold()
        theme = str(item.get("theme") or "").strip().casefold()
        theme_path = str(item.get("theme_path") or "")
        base_signature = _render_signature(
            family=family,
            template=template,
            params=params,
            duration_sec=duration_sec,
            dock=dock,
            theme=f"{theme}|{theme_path}",
        )
        if base_signature in seen_signatures:
            occurrence = duplicate_index.get(base_signature, 0) + 1
            duplicate_index[base_signature] = occurrence
            forbidden = used_accents.setdefault(
                base_signature,
                {_existing_accent(family, params)},
            )
            tilts = used_tilts.setdefault(
                base_signature,
                {
                    round(float(params.get("tilt_y_deg", -12.0)), 3)
                    if isinstance(params.get("tilt_y_deg", -12.0), (int, float))
                    else -12.0
                },
            )
            candidate_params = params
            for attempt in range(256):
                trial_forbidden = set(forbidden)
                candidate_params = _vary_params(
                    family=family,
                    params=params,
                    ordinal=occurrence + attempt,
                    forbidden_accents=trial_forbidden,
                    used_tilts=set(tilts),
                )
                candidate_signature = _render_signature(
                    family=family,
                    template=template,
                    params=candidate_params,
                    duration_sec=duration_sec,
                    dock=dock,
                    theme=f"{theme}|{theme_path}",
                )
                if candidate_signature not in seen_signatures:
                    break
                if family == "site_3d":
                    tilts.add(
                        round(
                            float(candidate_params.get("tilt_y_deg", -12.0)),
                            3,
                        )
                    )
            params = candidate_params
            if family == "card":
                style = params.get("style")
                if isinstance(style, Mapping):
                    forbidden.add(
                        str(style.get("accent_color") or "").casefold()
                    )
            elif family == "template":
                forbidden.add(
                    str(params.get("accent_color") or "").casefold()
                )
            elif family == "site_3d":
                tilts.add(
                    round(float(params.get("tilt_y_deg", -12.0)), 3)
                )
        elif family:
            used_accents[base_signature] = {
                _existing_accent(family, params)
            }
            if family == "site_3d":
                try:
                    tilt = round(
                        float(params.get("tilt_y_deg", -12.0)),
                        3,
                    )
                except (TypeError, ValueError):
                    tilt = -12.0
                used_tilts[base_signature] = {tilt}
        final_params = params if family else raw_params
        if family and final_params != raw_params:
            item["params"] = copy.deepcopy(final_params)
        final_signature = _render_signature(
            family=family,
            template=template,
            params=dict(final_params) if isinstance(final_params, Mapping) else {},
            duration_sec=duration_sec,
            dock=dock,
            theme=f"{theme}|{theme_path}",
        )
        seen_signatures.add(final_signature)
        result.append(item)
    return result


__all__ = ["ensure_distinct_mograph_items"]
