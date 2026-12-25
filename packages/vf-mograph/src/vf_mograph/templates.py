"""Deterministic offline HTML/CSS/JS templates with a virtual clock."""

from __future__ import annotations

import html
import json
import math
import re
from collections.abc import Callable
from typing import Any

from vf_core.contracts import AspectPreset, safe_area_for
from vf_core.themes import BrandTheme, load_brand_theme

from .models import MotionTemplateKind

_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

_BASE_CSS = """
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body {
  width: 100%; height: 100%;
  background: transparent !important;
  overflow: hidden;
  font-family: Arial, Helvetica, sans-serif;
  color: #ffffff;
}
.stage { position: relative; width: 100%; height: 100%; display: flex; }
.stage.dock-right { justify-content: flex-end; align-items: center; padding-right: 48px; }
.stage.dock-left { justify-content: flex-start; align-items: center; padding-left: 48px; }
.stage.dock-top-right { justify-content: flex-end; align-items: flex-start;
  padding-top: 48px; padding-right: 48px; }
.stage.dock-top-left { justify-content: flex-start; align-items: flex-start;
  padding-top: 48px; padding-left: 48px; }
.stage.dock-bottom { justify-content: center; align-items: flex-end;
  padding-bottom: var(--vf-bottom-safe, 72px); }
.stage.dock-center { justify-content: center; align-items: center; }
.stage.dock-right > *, .stage.dock-left > * { position: relative !important;
  left: auto !important; right: auto !important; top: auto !important;
  bottom: auto !important; max-width: 38vw; }
.stage.dock-top-right > *, .stage.dock-top-left > * {
  position: relative !important; left: auto !important;
  right: auto !important; top: auto !important; bottom: auto !important;
  max-width: 36vw; }
.stage.dock-bottom > * { position: relative !important;
  left: auto !important; right: auto !important; top: auto !important;
  bottom: auto !important; max-width: 82vw; max-height: 36vh; }
.stage.dock-center > * { position: relative !important;
  left: auto !important; right: auto !important; top: auto !important;
  bottom: auto !important; max-width: 82vw; }
.stage.dock-right .quote-wrap, .stage.dock-left .quote-wrap,
.stage.dock-top-right .quote-wrap, .stage.dock-top-left .quote-wrap,
.stage.dock-bottom .quote-wrap, .stage.dock-center .quote-wrap,
.stage.dock-right .kinetic, .stage.dock-left .kinetic,
.stage.dock-top-right .kinetic, .stage.dock-top-left .kinetic,
.stage.dock-bottom .kinetic, .stage.dock-center .kinetic {
  background: rgba(15, 23, 42, 0.94); border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 18px; padding: 28px 34px;
  box-shadow: 0 12px 40px rgba(0,0,0,0.45);
}
.stage.dock-right .quote-text, .stage.dock-left .quote-text,
.stage.dock-top-right .quote-text, .stage.dock-top-left .quote-text {
  font-size: 32px !important; word-wrap: break-word; overflow-wrap: anywhere;
}
.card {
  max-width: 1580px;
  background: rgba(15, 23, 42, 0.94);
  border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 18px;
  padding: 28px 34px;
  box-shadow: 0 12px 40px rgba(0,0,0,0.45);
}
.bottom-left { position: absolute; left: 48px; bottom: 48px; }
.kpi-label { font-size: 28px; letter-spacing: 3px; text-transform: uppercase; opacity: 0.85; }
.kpi-value { font-size: 84px; font-weight: 800; line-height: 1.05; margin-top: 8px; }
.chart-title { font-size: 54px; font-weight: 800; margin-bottom: 24px; }
.chart { position: absolute; left: 64px; top: 64px; width: 82%;
  max-width: 1580px;
  background: rgba(15, 23, 42, 0.94); border-radius: 18px; padding: 30px 34px; }
.bar-row { display: flex; align-items: center; gap: 16px; margin: 14px 0; }
.bar-label { width: 220px; font-size: 30px; text-align: right; }
.bar-track { flex: 1; height: 26px; background: rgba(255,255,255,0.16);
  border-radius: 13px; overflow: hidden; }
.bar-fill { height: 100%; width: 0%; border-radius: 13px; }
.bar-value { width: 110px; font-size: 30px; font-weight: 700; }
.lower-third { position: absolute; left: 56px; bottom: 64px; display: flex; align-items: stretch; }
.lt-bar { width: 10px; border-radius: 5px; }
.lt-text { background: rgba(15, 23, 42, 0.94); padding: 18px 26px; border-radius: 0 14px 14px 0; }
.lt-name { font-size: 42px; font-weight: 800; }
.lt-role { font-size: 28px; opacity: 0.85; margin-top: 4px; }
.news-card { position: absolute; left: 56px; top: 56px; max-width: 58%; }
.news-source { display: inline-block; font-size: 26px; font-weight: 800;
  letter-spacing: 2px; padding: 8px 14px; border-radius: 8px; color: #111111; }
.news-headline { font-size: 56px; font-weight: 800; line-height: 1.15; margin-top: 16px; }
.kinetic { position: absolute; inset: 0; display: flex; flex-direction: column;
  align-items: center; justify-content: center; text-align: center; }
.kinetic-title { font-size: 96px; font-weight: 900; line-height: 0.94;
  max-width: 78vw; word-wrap: break-word; overflow-wrap: anywhere;
  text-shadow: 0 6px 30px rgba(0,0,0,0.55); }
.kinetic.top { justify-content: flex-start; padding-top: 110px; }
.kinetic.bottom { justify-content: flex-end; padding-bottom: 110px; }
.quote-mark { display: block; line-height: 0.8; margin-bottom: 12px; }
.kinetic-sub { font-size: 36px; margin-top: 18px; opacity: 0.9;
  text-shadow: 0 4px 18px rgba(0,0,0,0.55); }
.callout { position: absolute; max-width: 640px; }
.callout.top_right { top: 48px; right: 48px; }
.callout.top_left { top: 48px; left: 48px; }
.callout.bottom_center { bottom: 48px; left: 50%; }
.callout-badge { display: inline-block; font-size: 26px; font-weight: 800;
  letter-spacing: 2px; padding: 7px 12px; border-radius: 8px; color: #111111; }
.callout-text { font-size: 34px; font-weight: 700; line-height: 1.25; margin-top: 12px; }
.wide-card { position: absolute; left: 64px; top: 64px; width: 82%; max-width: 1580px; }
.kicker { font-size: 26px; letter-spacing: 3px; text-transform: uppercase;
  color: var(--vf-muted, #94A3B8); margin-bottom: 10px; }
.compare-table { width: 100%; border-collapse: collapse; font-size: 32px; margin-top: 18px; }
.compare-table th, .compare-table td { padding: 14px 16px;
  border-bottom: 1px solid var(--vf-border, rgba(148,163,184,0.25)); text-align: left; }
.compare-table td.win { background: var(--vf-accent, #38BDF8); color: #111111;
  font-weight: 800; border-radius: 10px; }
.steps { display: flex; gap: 28px; margin-top: 36px; }
.step { flex: 1; text-align: center; }
.step-dot { width: 54px; height: 54px; border-radius: 50%; margin: 0 auto 14px;
  background: var(--vf-accent, #38BDF8); }
.step.alt .step-dot { background: var(--vf-accent-2, #22D3EE); }
.step-title { font-size: 32px; font-weight: 800; }
.step-sub { font-size: 28px; opacity: 0.85; margin-top: 6px; }
.quote-wrap { position: absolute; inset: 0; display: flex; flex-direction: column;
  align-items: center; justify-content: center; text-align: center; padding: 0 10%; }
.quote-text { font-size: 54px; font-weight: 800; line-height: 1.25; }
.quote-author { font-size: 32px; font-weight: 800; margin-top: 24px; }
.quote-role { font-size: 28px; opacity: 0.85; margin-top: 6px; }
.checklist { position: absolute; top: 64px; max-width: 760px; }
.checklist.right { right: 64px; }
.checklist.left { left: 64px; }
.check-item { display: flex; gap: 14px; font-size: 34px; font-weight: 700; margin: 18px 0; }
.check-mark { color: var(--vf-accent, #38BDF8); font-weight: 900; }
.legend { display: flex; gap: 22px; flex-wrap: wrap; margin-top: 18px; font-size: 28px; }
.legend-dot { width: 16px; height: 16px; border-radius: 4px;
  display: inline-block; margin-right: 8px; }
.donut-val { font-size: 52px; font-weight: 900; text-anchor: middle; }
.donut-lab { font-size: 28px; opacity: 0.85; text-anchor: middle; }
.code-head { display: flex; justify-content: space-between;
  align-items: center; margin-bottom: 14px; }
.code-title { font-size: 28px; font-weight: 800; }
.code-lang { font-size: 26px; color: var(--vf-muted, #94A3B8);
  font-family: ui-monospace, Consolas, monospace; }
.code-body { font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 28px; line-height: 1.5; white-space: pre-wrap; }
.code-line { padding: 2px 10px; border-radius: 8px; }
.code-line.hl { background: var(--vf-accent, #38BDF8); color: #111111; }
.code-no { display: inline-block; width: 44px;
  color: var(--vf-muted, #94A3B8); }
.term-cmd { font-family: ui-monospace, Consolas, monospace; font-size: 28px;
  font-weight: 700; margin: 8px 0; }
.term-mark { color: var(--vf-accent, #38BDF8); margin-right: 12px; }
.term-out { font-family: ui-monospace, Consolas, monospace; font-size: 28px;
  opacity: 0.92; margin: 6px 0; white-space: pre-wrap; }
.term-out.first { color: var(--vf-accent-2, #22D3EE); }
.flow-label { font-size: 30px; font-weight: 800; }
.flow-sub { font-size: 26px; opacity: 0.85; }
.prompt-label { display: inline-block; font-size: 26px; font-weight: 800;
  letter-spacing: 3px; padding: 7px 14px; border-radius: 8px;
  background: var(--vf-accent, #38BDF8); color: #111111; }
.prompt-text { font-size: 36px; font-weight: 700; line-height: 1.3;
  margin-top: 16px; }
.prompt-badge { font-size: 26px; color: var(--vf-muted, #94A3B8);
  margin-top: 12px; }
"""

_COMMON_JS = """
function __vfClamp01(x) { return Math.max(0, Math.min(1, x)); }
function __vfEaseOut(x) { var v = __vfClamp01(x); return 1 - Math.pow(1 - v, 3); }
function __vfInOut(t, dur) {
  var fade = 0.45;
  var pin = __vfEaseOut(t / fade);
  var pout = __vfEaseOut(Math.max(0, dur - t) / fade);
  return Math.min(pin, pout);
}
"""


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _js_json(value: Any) -> str:
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _safe_color(value: Any) -> str:
    text = str(value or "")
    return text if _COLOR_RE.match(text) else "#FFD60A"


_RGBA_RE = re.compile(
    r"^rgba\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*,"
    r"\s*(?:0|1|0?\.\d+)\s*\)$"
)
_FONT_RE = re.compile(r"^[A-Za-z0-9 ,\-']+$")


def _accent_for(params: dict[str, Any], theme: BrandTheme | None) -> str:
    raw = params.get("accent_color")
    if isinstance(raw, str) and _COLOR_RE.match(raw):
        return raw
    if theme is not None:
        theme_accent = str(theme.accent_color or "")
        if _COLOR_RE.match(theme_accent):
            return theme_accent
    return "#FFD60A"


def _secondary_for(theme: BrandTheme | None) -> str:
    if theme is not None:
        theme_secondary = str(theme.secondary_color or "")
        if _COLOR_RE.match(theme_secondary):
            return theme_secondary
    return "#22D3EE"


def _theme_css(theme: BrandTheme) -> str:
    bg = theme.bg_rgba if _RGBA_RE.match(theme.bg_rgba) else "rgba(15, 23, 42, 0.94)"
    _alpha_match = re.search(r",\s*([0-9.]+)\s*\)$", bg)
    if _alpha_match and float(_alpha_match.group(1)) < 0.94:
        bg = "rgba(15, 23, 42, 0.94)"
    border = (
        theme.border_rgba
        if _RGBA_RE.match(theme.border_rgba)
        else "rgba(148, 163, 184, 0.25)"
    )
    font = (
        theme.font_family
        if _FONT_RE.match(theme.font_family)
        else "Segoe UI, Arial, sans-serif"
    )
    accent = str(theme.accent_color or "")
    secondary = str(theme.secondary_color or "")
    text_color = str(theme.text_color or "")
    muted_color = str(theme.muted_color or "")
    return (
        ":root{"
        f"--vf-accent:{accent if _COLOR_RE.match(accent) else '#38BDF8'};"
        f"--vf-accent-2:{secondary if _COLOR_RE.match(secondary) else '#22D3EE'};"
        f"--vf-bg:{bg};"
        f"--vf-border:{border};"
        f"--vf-text:{text_color if _COLOR_RE.match(text_color) else '#F8FAFC'};"
        f"--vf-muted:{muted_color if _COLOR_RE.match(muted_color) else '#94A3B8'};"
        f"--vf-font:{font};"
        "}"
        "body{font-family:var(--vf-font);color:var(--vf-text);}"
    )


def _number(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


_PORTRAIT_CSS = """
.stage.portrait .card { max-width: 92%; }
.stage.portrait .bottom-left { left: 4%; right: 4%; bottom: 6%; }
.stage.portrait .kpi-value { font-size: 104px; }
.stage.portrait .chart { left: 4%; right: 4%; top: 5%; width: auto; }
.stage.portrait .bar-label { width: 30%; }
.stage.portrait .bar-value { width: 64px; }
.stage.portrait .lower-third { left: 4%; right: 4%; bottom: 8%; }
.stage.portrait .news-card { left: 4%; top: 5%; max-width: 92%; }
.stage.portrait .news-headline { font-size: 40px; }
.stage.portrait .kinetic { padding: 0 6%; }
.stage.portrait .kinetic-title { font-size: 68px; }
.stage.portrait .kinetic-sub { font-size: 30px; }
.stage.portrait .callout { max-width: 72%; }
.stage.portrait .callout.top_right { top: 4%; right: 4%; }
.stage.portrait .callout.top_left { top: 4%; left: 4%; }
.stage.portrait .callout.bottom_center { bottom: 6%; left: 50%; }
.stage.portrait .wide-card { left: 4%; right: 4%; top: 5%; width: auto; }
.stage.portrait .compare-table { font-size: 26px; }
.stage.portrait .steps { flex-direction: column; gap: 18px; }
.stage.portrait .checklist { left: 4%; right: 4%; max-width: none; }
.stage.portrait .quote-text { font-size: 40px; }
.stage.portrait .chart-title { font-size: 34px; }
.stage.portrait.dock-right > *, .stage.portrait.dock-left > * { max-width: 86vw; }
.stage.portrait.dock-top-right > *, .stage.portrait.dock-top-left > * { max-width: 92vw; }
.stage.portrait.dock-bottom { padding-bottom: var(--vf-bottom-safe, 72px); }
.stage.portrait.dock-top-right, .stage.portrait.dock-top-left { align-items: flex-start; }
"""


_DOCK_CLASSES = {
    "right": "dock-right",
    "left": "dock-left",
    "bottom": "dock-bottom",
    "top_right": "dock-top-right",
    "top_left": "dock-top-left",
    "center": "dock-center",
}


def _safe_area_css(
    width: int,
    height: int,
    aspect_preset: AspectPreset | None = None,
) -> str:
    aspect: AspectPreset
    if aspect_preset in (
        "landscape_16_9",
        "portrait_9_16",
        "square_1_1",
    ):
        aspect = aspect_preset
    elif int(height) > int(width):
        aspect = "portrait_9_16"
    elif int(width) == int(height):
        aspect = "square_1_1"
    else:
        aspect = "landscape_16_9"
    area = safe_area_for(aspect)
    return (
        ":root{"
        f"--safe-top:{area.top_px}px;"
        f"--safe-bottom:{area.bottom_px}px;"
        f"--safe-left:{area.left_px}px;"
        f"--safe-right:{area.right_px}px;"
        "}"
    )


def _document(
    body: str,
    script: str,
    *,
    width: int = 1920,
    height: int = 1080,
    theme_css: str = "",
    bottom_safe_px: int = 72,
    dock: str = "auto",
    safe_area_css: str = "",
) -> str:
    portrait = height > width
    stage_class = "stage portrait" if portrait else "stage"
    dock_class = _DOCK_CLASSES.get(str(dock or "auto").casefold())
    if dock_class:
        stage_class = f"{stage_class} {dock_class}"
    extra_css = _PORTRAIT_CSS if portrait else ""
    if bottom_safe_px != 72:
        extra_css += f":root{{--vf-bottom-safe: {int(bottom_safe_px)}px}}"
    return (
        "<!doctype html>\n<html><head><meta charset=\"utf-8\">"
        "<style>"
        + safe_area_css
        + _BASE_CSS
        + theme_css
        + extra_css
        + "</style></head><body>"
        f"<div class=\"{stage_class}\">" + body + "</div>"
        "<script>" + _COMMON_JS + script + "</script>"
        "</body></html>"
    )


def _kpi_counter(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    value_from = _number(params.get("value_from"), 0.0)
    value_to = _number(params.get("value_to"), 0.0)
    accent = _accent_for(params, theme)
    decimals = 0 if float(value_to).is_integer() else 2
    body = (
        '<div class="card bottom-left" id="kpiCard">'
        '<div class="kpi-label" style="color:' + accent + '">'
        + _esc(params.get("label", "")) + "</div>"
        '<div class="kpi-value" style="color:' + accent + '" id="kpiValue"></div>'
        "</div>"
    )
    script = (
        "const FROM=" + _js_json(value_from)
        + ",TO=" + _js_json(value_to)
        + ",DEC=" + _js_json(decimals)
        + ",PRE=" + _js_json(str(params.get("prefix", "")))
        + ",SUF=" + _js_json(str(params.get("suffix", ""))) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 1.4);"
        + "var v = FROM + (TO - FROM) * p;"
        + "var el = document.getElementById('kpiValue');"
        + "if (el) { el.textContent = PRE + v.toFixed(DEC) + SUF; }"
        + "var card = document.getElementById('kpiCard');"
        + "if (card) { card.style.opacity = String(p);"
        + "card.style.transform = 'translateY(' + ((1-p)*18) + 'px)'; }"
        + "};"
    )
    return body, script


def _bar_chart(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    bars = params.get("bars")
    if not isinstance(bars, list) or not bars:
        raise ValueError("invalid_template_param:bar_chart:bars")
    cleaned: list[dict[str, Any]] = []
    maximum = 0.0
    for bar in bars:
        if not isinstance(bar, dict):
            raise ValueError("invalid_template_param:bar_chart:bars")
        value = _number(bar.get("value"), 0.0)
        maximum = max(maximum, abs(value))
        cleaned.append(
            {
                "label": _esc(bar.get("label", "")),
                "value": value,
                "color": (
                    bar.get("color")
                    if isinstance(bar.get("color"), str)
                    and _COLOR_RE.match(str(bar.get("color")))
                    else (theme.accent_color if theme else "#FFD60A")
                ),
            }
        )
    row_parts: list[str] = []
    for index, bar in enumerate(cleaned):
        pct = (abs(bar["value"]) / maximum * 100.0) if maximum > 0 else 0.0
        row_parts.append(
            '<div class="bar-row"><div class="bar-label">'
            + bar["label"]
            + '</div><div class="bar-track"><div class="bar-fill" id="bar'
            + str(index)
            + '" style="background:'
            + bar["color"]
            + '"></div></div><div class="bar-value">'
            + _esc(bar["value"])
            + "</div></div>"
        )
        bar["pct"] = pct
    rows = "".join(row_parts)
    body = (
        '<div class="chart"><div class="chart-title">'
        + _esc(params.get("title", ""))
        + "</div>" + rows + "</div>"
    )
    script = (
        "const PCTS=" + _js_json([bar["pct"] for bar in cleaned]) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < PCTS.length; i++) {"
        + "var p = __vfEaseOut((t - i * 0.15) / 0.9);"
        + "var el = document.getElementById('bar' + i);"
        + "if (el) { el.style.width = (PCTS[i] * p) + '%'; }"
        + "}};"
    )
    return body, script


def _lower_third(
    params: dict[str, Any], duration: float, theme: BrandTheme | None = None
) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    body = (
        '<div class="lower-third" id="lt">'
        '<div class="lt-bar" style="background:' + accent + '"></div>'
        '<div class="lt-text"><div class="lt-name">'
        + _esc(params.get("name", ""))
        + '</div><div class="lt-role" style="color:' + accent + '">'
        + _esc(params.get("role", ""))
        + "</div></div></div>"
    )
    script = (
        "const DUR=" + _js_json(float(duration)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "var p = __vfInOut(t, DUR);"
        + "var el = document.getElementById('lt');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateX(' + ((1-p)*-36) + 'px)'; }"
        + "};"
    )
    return body, script


def _news_card(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    source_text = str(params.get("source", "") or "")
    body = (
        '<div class="card news-card" id="news">'
        + (
            '<span class="news-source" style="background:'
            + accent
            + '">'
            + _esc(source_text)
            + "</span>"
            if source_text.strip()
            else ""
        )
        + '<div class="news-headline">'
        + _esc(params.get("headline", ""))
        + ' <span style="color:' + accent + '">'
        + _esc(params.get("highlight", ""))
        + "</span></div></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('news');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateX(' + ((1-p)*-48) + 'px)'; }"
        + "};"
    )
    return body, script


def _balanced_sign_text(value: Any) -> str:
    """Escape a text-behind sign title, balancing long copy into 2 lines."""
    text = str(value or "").strip()
    if len(text) <= 14:
        return _esc(text)
    spaces = [index for index, char in enumerate(text) if char == " "]
    if not spaces:
        return _esc(text)
    center = len(text) / 2.0
    split_at = min(spaces, key=lambda index: (abs(index - center), index))
    left = text[:split_at].strip()
    right = text[split_at + 1 :].strip()
    if not left or not right:
        return _esc(text)
    return f"{_esc(left)}<br>{_esc(right)}"


def _text_behind_sign(
    text: Any = "",
    subtitle: str = "",
    accent_color: str = "#FFD60A",
    *,
    position: str = "",
    params: dict[str, Any] | None = None,
    theme: BrandTheme | None = None,
) -> str:
    """Render the text-behind sign HTML with short balanced lines."""
    values = dict(params or {})
    raw_text = text
    if isinstance(text, dict):
        values = {**dict(text), **values}
        raw_text = values.get("text") or values.get("title") or ""
    elif not str(raw_text or "").strip():
        raw_text = values.get("text") or values.get("title") or ""
    sub = str(values.get("subtitle", subtitle) or "")
    accent = _safe_color(
        values.get("accent_color")
        or accent_color
        or _accent_for(values, theme)
    )
    pos = str(values.get("position", position) or "")
    if pos not in {"top", "bottom"}:
        pos = ""
    wrapped = _balanced_sign_text(raw_text)
    return (
        '<div class="kinetic'
        + (f" {pos}" if pos else "")
        + '" id="kinetic">'
        '<div class="kinetic-title" style="color:'
        + accent
        + '; max-width: 78vw; line-height: 0.94;">'
        + wrapped
        + '</div><div class="kinetic-sub">'
        + _esc(sub)
        + "</div></div>"
    )


def _kinetic_title(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    position = str(params.get("position") or "")
    if position not in {"top", "bottom"}:
        position = ""
    body = (
        '<div class="kinetic'
        + (f" {position}" if position else "")
        + '" id="kinetic">'
        '<div class="kinetic-title" style="color:'
        + accent
        + '; max-width: 78vw; line-height: 0.94;">'
        + _balanced_sign_text(params.get("title", ""))
        + '</div><div class="kinetic-sub">'
        + _esc(params.get("subtitle", ""))
        + "</div></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('kinetic');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'scale(' + (0.92 + 0.08 * p) + ')'; }"
        + "};"
    )
    return body, script


def _callout_box(params: dict[str, Any], theme: BrandTheme | None = None) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    position = str(params.get("position") or "top_right")
    if position not in {"top_right", "top_left", "bottom_center"}:
        position = "top_right"
    badge_text = str(params.get("badge", "") or "")
    body = (
        '<div class="card callout ' + position + '" id="callout">'
        + (
            '<span class="callout-badge" style="background:'
            + accent
            + '">'
            + _esc(badge_text)
            + "</span>"
            if badge_text.strip()
            else ""
        )
        + '<div class="callout-text">'
        + _esc(params.get("text", ""))
        + "</div></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var ease = __vfEaseOut(t / 0.45);"
        + "var pop = 0.82 + 0.18 * ease;"
        + "var el = document.getElementById('callout');"
        + "if (el) { el.style.opacity = String(ease);"
        + "el.style.transform = 'scale(' + pop + ')'; }"
        + "};"
    )
    return body, script




def _line_chart(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    points = params.get("points")
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError("line_chart_requires_two_points")
    accent = _accent_for(params, theme)
    secondary = _secondary_for(theme)
    cleaned: list[tuple[str, float]] = []
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("line_chart_requires_two_points")
        cleaned.append(
            (_esc(point.get("label", "")), _number(point.get("value")))
        )
    values = [value for _label, value in cleaned]
    low, high = min(values), max(values)
    span = (high - low) or 1.0
    width_vb, height_vb, pad = 800, 340, 40
    coords: list[tuple[float, float]] = []
    for index, (_label, value) in enumerate(cleaned):
        x = pad + index * (width_vb - 2 * pad) / (len(cleaned) - 1)
        y = height_vb - pad - ((value - low) / span) * (height_vb - 2 * pad)
        coords.append((x, y))
    polyline_points = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    element_parts: list[str] = []
    for index, ((label, value), (x, y)) in enumerate(
        zip(cleaned, coords, strict=True)
    ):
        element_parts.append(
            f'<circle id="pt{index}" cx="{x:.1f}" cy="{y:.1f}" r="7" '
            f'fill="{secondary}"/>'
            f'<text x="{x:.1f}" y="{y - 16:.1f}" text-anchor="middle" '
            f'font-size="28" fill="#FFFFFF">{_esc(value)}</text>'
            f'<text x="{x:.1f}" y="{height_vb - 8}" text-anchor="middle" '
            f'font-size="26" fill="#94A3B8">{label}</text>'
        )
    elements = "".join(element_parts)
    body = (
        '<div class="card wide-card" id="lineCard">'
        '<div class="kicker">' + _esc(params.get("kicker", "")) + "</div>"
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        f'<svg viewBox="0 0 {width_vb} {height_vb}" width="100%">'
        f'<polyline id="linePath" points="{polyline_points}" fill="none" '
        f'stroke="{accent}" stroke-width="5" pathLength="100" '
        'stroke-dasharray="100" stroke-dashoffset="100"/>'
        + elements
        + "</svg>"
        '<div class="kpi-label">' + _esc(params.get("unit", "")) + "</div>"
        "</div>"
    )
    script = (
        "const N=" + _js_json(len(cleaned)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 1.1);"
        + "var line = document.getElementById('linePath');"
        + "if (line) { line.style.strokeDashoffset = String(100 * (1 - p)); }"
        + "for (var i = 0; i < N; i++) {"
        + "var el = document.getElementById('pt' + i);"
        + "if (el) { el.style.opacity = String(__vfEaseOut((t - i * 0.12) / 0.4)); }"
        + "}"
        + "var card = document.getElementById('lineCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.45)); }"
        + "};"
    )
    return body, script


def _donut_chart(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    slices = params.get("slices")
    if not isinstance(slices, list) or len(slices) < 2:
        raise ValueError("invalid_template_param:donut_chart:slices")
    cleaned: list[dict[str, Any]] = []
    total = 0.0
    for item in slices:
        if not isinstance(item, dict):
            raise ValueError("invalid_template_param:donut_chart:slices")
        value = max(0.0, _number(item.get("value")))
        total += value
        cleaned.append(
            {
                "label": _esc(item.get("label", "")),
                "value": value,
                "color": item.get("color"),
            }
        )
    if total <= 0:
        raise ValueError("donut_chart_positive_values_required")
    accent = _accent_for(params, theme)
    secondary = _secondary_for(theme)
    palette = [accent, secondary, "#FACC15", "#EC4899", "#A3E635"]

    circumference = 2 * math.pi * 130
    arc_parts: list[str] = []
    legend_parts: list[str] = []
    start_frac = 0.0
    for index, item in enumerate(cleaned):
        frac = item["value"] / total if total else 0.0
        raw_color = item["color"]
        color = (
            raw_color
            if isinstance(raw_color, str) and _COLOR_RE.match(raw_color)
            else palette[index % len(palette)]
        )
        dash = max(0.0, frac * circumference - 6)
        offset = circumference * 0.25 - start_frac * circumference
        arc_parts.append(
            f'<circle cx="180" cy="180" r="130" fill="none" '
            f'stroke="{color}" stroke-width="52" '
            f'stroke-dasharray="{dash:.1f} {circumference - dash:.1f}" '
            f'stroke-dashoffset="{offset:.1f}"/>'
        )
        legend_parts.append(
            '<span><span class="legend-dot" style="background:'
            + color
            + '"></span>'
            + item["label"]
            + f' ({frac * 100:.0f}%)</span>'
        )
        start_frac += frac
    arcs = "".join(arc_parts)
    legend = "".join(legend_parts)
    body = (
        '<div class="card wide-card" id="donutCard">'
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        '<svg id="donutSvg" viewBox="0 0 360 360" width="360">'
        + arcs
        + '<text class="donut-val" x="180" y="178" fill="#FFFFFF">'
        + _esc(params.get("center_value", ""))
        + '</text><text class="donut-lab" x="180" y="212" fill="#94A3B8">'
        + _esc(params.get("center_label", ""))
        + "</text></svg>"
        + '<div class="legend">' + legend + "</div>"
        "</div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.9);"
        + "var el = document.getElementById('donutSvg');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'scale(' + (0.92 + 0.08 * p) + ')';"
        + "el.style.transformOrigin = 'center'; }"
        + "var card = document.getElementById('donutCard');"
        + "if (card) { card.style.opacity = String(p); }"
        + "};"
    )
    return body, script


def _comparison_table(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    winner = str(params.get("winner") or "right")
    if winner not in {"left", "right", "none"}:
        winner = "none"
    rows_data = params.get("rows")
    row_parts: list[str] = []
    if isinstance(rows_data, list):
        for row in rows_data:
            if not isinstance(row, dict):
                continue
            left_cls = ' class="win"' if winner == "left" else ""
            right_cls = ' class="win"' if winner == "right" else ""
            row_parts.append(
                "<tr><td>" + _esc(row.get("criterion", "")) + "</td>"
                + f"<td{left_cls}>" + _esc(row.get("left", "")) + "</td>"
                + f"<td{right_cls}>" + _esc(row.get("right", "")) + "</td></tr>"
            )
    rows = "".join(row_parts)
    body = (
        '<div class="card wide-card" id="compareCard">'
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        '<table class="compare-table"><thead><tr><th></th><th>'
        + _esc(params.get("left_header", ""))
        + "</th><th>"
        + _esc(params.get("right_header", ""))
        + "</th></tr></thead><tbody>"
        + rows
        + "</tbody></table></div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('compareCard');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateY(' + ((1-p)*24) + 'px)'; }"
        + "};"
    )
    return body, script


def _timeline_steps(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    steps = params.get("steps")
    if not isinstance(steps, list) or not (2 <= len(steps) <= 5):
        raise ValueError("invalid_template_param:timeline_steps:steps")
    block_parts: list[str] = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError("invalid_template_param:timeline_steps:steps")
        alt = " alt" if index % 2 else ""
        block_parts.append(
            f'<div class="step{alt}" id="step{index}">'
            '<div class="step-dot"></div>'
            '<div class="step-title">' + _esc(step.get("title", "")) + "</div>"
            '<div class="step-sub">' + _esc(step.get("subtitle", "")) + "</div>"
            "</div>"
        )
    blocks = "".join(block_parts)
    body = (
        '<div class="card wide-card" id="stepsCard">'
        '<div class="chart-title">' + _esc(params.get("heading", "")) + "</div>"
        '<div class="steps">' + blocks + "</div></div>"
    )
    script = (
        "const N=" + _js_json(len(steps)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.25) / 0.4);"
        + "var el = document.getElementById('step' + i);"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateY(' + ((1-p)*20) + 'px)'; }"
        + "}"
        + "var card = document.getElementById('stepsCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.45)); }"
        + "};"
    )
    return body, script


def _quote_card(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    accent = _accent_for(params, theme)
    quote_raw = str(params.get("quote", "") or "")
    if len(quote_raw) > 220:
        cut = quote_raw[:220]
        boundary = cut.rfind(" ")
        quote_text = (cut[:boundary] if boundary > 0 else cut) + "\u2026"
    else:
        quote_text = quote_raw
    if len(quote_text) <= 90:
        quote_px = 44
    elif len(quote_text) <= 150:
        quote_px = 38
    else:
        quote_px = 34
    parts = ['<div class="quote-wrap" id="quoteCard">']
    kicker = str(params.get("kicker") or params.get("source") or "")
    if kicker.strip():
        parts.append(
            '<div class="kicker">' + _esc(kicker) + "</div>"
        )
    parts.append(
        '<div class="quote-mark" style="color:'
        + accent
        + '">&ldquo;</div>'
    )
    parts.append(
        f'<div class="quote-text" style="font-size:{quote_px}px">'
        + _esc(quote_text)
        + "</div>"
    )
    author = str(params.get("author") or "")
    if author.strip():
        parts.append(
            '<div class="quote-author" style="color:'
            + accent
            + '">'
            + _esc(author)
            + "</div>"
        )
    role = str(params.get("role") or "")
    if role.strip():
        parts.append(
            '<div class="quote-role">' + _esc(role) + "</div>"
        )
    parts.append("</div>")
    body = "".join(parts)
    script = (
        "window.__vfSetTime = function(t) {"
        + "var p = __vfEaseOut(t / 0.45);"
        + "var el = document.getElementById('quoteCard');"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'scale(' + (0.94 + 0.06 * p) + ')'; }"
        + "};"
    )
    return body, script



def _bullet_checklist(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    items = params.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("invalid_template_param:bullet_checklist:items")
    position = str(params.get("position") or "right")
    if position not in {"left", "right"}:
        position = "right"
    row_parts: list[str] = []
    for index, item in enumerate(items):
        row_parts.append(
            f'<div class="check-item" id="chk{index}">'
            '<span class="check-mark">&#10003;</span><span>'
            + _esc(item)
            + "</span></div>"
        )
    rows = "".join(row_parts)
    body = (
        f'<div class="card checklist {position}" id="checkCard">'
        '<div class="chart-title">' + _esc(params.get("title", "")) + "</div>"
        + rows
        + "</div>"
    )
    script = (
        "const N=" + _js_json(len(items)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.18) / 0.4);"
        + "var el = document.getElementById('chk' + i);"
        + "if (el) { el.style.opacity = String(p);"
        + "el.style.transform = 'translateX(' + ((1-p)*24) + 'px)'; }"
        + "}"
        + "var card = document.getElementById('checkCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.45)); }"
        + "};"
    )
    return body, script


def _code_lines(params: dict[str, Any]) -> list[str]:
    lines = params.get("lines")
    if isinstance(lines, list) and lines:
        return [str(line) for line in lines]
    code = str(params.get("code") or "")
    return code.splitlines() or []


def _code_block(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    lines = _code_lines(params)
    if not lines:
        raise ValueError("invalid_template_param:code_block:lines")
    try:
        highlight = {
            int(value)
            for value in (params.get("highlight_lines") or [])
        }
    except (TypeError, ValueError):
        highlight = set()
    row_parts: list[str] = []
    for index, line in enumerate(lines):
        cls = "code-line hl" if (index + 1) in highlight else "code-line"
        row_parts.append(
            f'<div class="{cls}" id="cl{index}">'
            f'<span class="code-no">{index + 1}</span>'
            + _esc(line)
            + "</div>"
        )
    rows = "".join(row_parts)
    title = str(params.get("title") or "")
    language = str(params.get("language") or "")
    head = ""
    if title or language:
        head = (
            '<div class="code-head">'
            f'<span class="code-title">{_esc(title)}</span>'
            f'<span class="code-lang">{_esc(language)}</span>'
            "</div>"
        )
    body = (
        '<div class="card wide-card" id="codeCard">'
        + head
        + f'<div class="code-body">{rows}</div>'
        + "</div>"
    )
    script = (
        "const N=" + _js_json(len(lines)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.12) / 0.35);"
        + "var el = document.getElementById('cl' + i);"
        + "if (el) { el.style.opacity = String(p); }"
        + "}"
        + "var card = document.getElementById('codeCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.4)); }"
        + "};"
    )
    return body, script


def _output_lines(params: dict[str, Any]) -> list[str]:
    output = params.get("output")
    if isinstance(output, list):
        return [str(line) for line in output][:5]
    if isinstance(output, str) and output.strip():
        return output.splitlines()[:5]
    return []


def _terminal_command(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    command = str(params.get("command") or "")
    if not command.strip():
        raise ValueError("missing_template_param:terminal_command:command")
    accent = _accent_for(params, theme)
    lines = _output_lines(params)
    row_parts: list[str] = []
    for index, line in enumerate(lines):
        cls = "term-out first" if index == 0 else "term-out"
        row_parts.append(
            f'<div class="{cls}" id="to{index}">' + _esc(line) + "</div>"
        )
    rows = "".join(row_parts)
    body = (
        '<div class="card wide-card" id="termCard">'
        '<div class="term-cmd"><span class="term-mark" '
        f'style="color:{accent}">$</span>'
        + _esc(command)
        + "</div>"
        + rows
        + "</div>"
    )
    script = (
        "const N=" + _js_json(len(lines)) + ";\n"
        + "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - 0.3 - i * 0.18) / 0.35);"
        + "var el = document.getElementById('to' + i);"
        + "if (el) { el.style.opacity = String(p); }"
        + "}"
        + "var card = document.getElementById('termCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.4)); }"
        + "};"
    )
    return body, script


def _architecture_flow(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    nodes = params.get("nodes")
    if (
        not isinstance(nodes, list)
        or not (2 <= len(nodes) <= 5)
        or any(
            not isinstance(node, dict) or "label" not in node
            for node in nodes
        )
    ):
        raise ValueError("invalid_template_param:architecture_flow:nodes")
    accent = _accent_for(params, theme)
    width_vb, height_vb = 1200, 300
    box_w, box_h, gap = 190, 96, 44
    total = len(nodes) * box_w + (len(nodes) - 1) * gap
    start_x = max(20.0, (width_vb - total) / 2.0)
    y = 60.0
    parts = [
        f'<svg viewBox="0 0 {width_vb} {height_vb}" width="100%" '
        f'height="{height_vb}" aria-hidden="true">'
    ]
    for index, node in enumerate(nodes):
        x = start_x + index * (box_w + gap)
        parts.append(
            f'<g id="fn{index}">'
            f'<rect x="{x:.0f}" y="{y:.0f}" width="{box_w}" '
            f'height="{box_h}" rx="16" fill="rgba(255,255,255,0.10)" '
            f'stroke="{accent}" stroke-width="3"/>'
            f'<text x="{x + box_w / 2:.0f}" y="{y + 44:.0f}" '
            f'text-anchor="middle" class="flow-label" '
            f'fill="#FFFFFF">{_esc(node.get("label", ""))}</text>'
        )
        sub = str(node.get("sub") or node.get("subtitle") or "")
        if sub:
            parts.append(
                f'<text x="{x + box_w / 2:.0f}" y="{y + 76:.0f}" '
                f'text-anchor="middle" class="flow-sub" '
                f'fill="#CBD5E1">{_esc(sub)}</text>'
            )
        parts.append("</g>")
        if index + 1 < len(nodes):
            arrow_x1 = x + box_w
            arrow_x2 = arrow_x1 + gap
            mid_y = y + box_h / 2.0
            parts.append(
                f'<path id="fa{index}" d="M {arrow_x1:.0f} {mid_y:.0f} '
                f'L {arrow_x2:.0f} {mid_y:.0f}" stroke="{accent}" '
                f'stroke-width="4" fill="none" '
                f'marker-end="url(#arrowHead)"/>'
            )
    parts.append(
        '<defs><marker id="arrowHead" markerWidth="10" '
        'markerHeight="10" refX="8" refY="3" orient="auto">'
        f'<path d="M0,0 L8,3 L0,6 Z" fill="{accent}"/></marker></defs>'
    )
    parts.append("</svg>")
    title = str(params.get("title") or "")
    head = (
        f'<div class="chart-title">{_esc(title)}</div>' if title else ""
    )
    body = (
        '<div class="card wide-card" id="flowCard">'
        + head
        + "".join(parts)
        + "</div>"
    )
    script = (
        "const N=" + _js_json(len(nodes)) + ";\n"
        "window.__vfSetTime = function(t) {"
        + "for (var i = 0; i < N; i++) {"
        + "var p = __vfEaseOut((t - i * 0.22) / 0.4);"
        + "var el = document.getElementById('fn' + i);"
        + "if (el) { el.style.opacity = String(p); }"
        + "var ar = document.getElementById('fa' + i);"
        + "if (ar) { ar.style.opacity = String(p); }"
        + "}"
        + "var card = document.getElementById('flowCard');"
        + "if (card) { card.style.opacity = String(__vfEaseOut(t / 0.4)); }"
        + "};"
    )
    return body, script


def _prompt_card(
    params: dict[str, Any], theme: BrandTheme | None = None
) -> tuple[str, str]:
    prompt = str(params.get("prompt") or params.get("text") or "")
    if not prompt.strip():
        raise ValueError("missing_template_param:prompt_card:prompt")
    accent = _accent_for(params, theme)
    label = str(params.get("label") or "PROMPT")
    badge = str(params.get("model") or params.get("badge") or "")
    body = (
        '<div class="card wide-card" id="promptCard">'
        '<span class="prompt-label" style="background:' + accent + '">'
        + _esc(label)
        + '</span><div class="prompt-text">'
        + _esc(prompt)
        + "</div>"
        + (
            f'<div class="prompt-badge">{_esc(badge)}</div>'
            if badge.strip()
            else ""
        )
        + "</div>"
    )
    script = (
        "window.__vfSetTime = function(t) {"
        "var ease = __vfEaseOut(t / 0.45);"
        "var pop = 0.94 + 0.06 * ease;"
        "var el = document.getElementById('promptCard');"
        "if (el) { el.style.opacity = String(ease);"
        "el.style.transform = 'scale(' + pop + ')'; }"
        "};"
    )
    return body, script


def _template_builder(
    builder: Callable[[dict[str, Any], BrandTheme | None], tuple[str, str]],
) -> Callable[[dict[str, Any], float, BrandTheme], tuple[str, str]]:
    def _build(
        params: dict[str, Any],
        _duration_sec: float,
        theme: BrandTheme,
    ) -> tuple[str, str]:
        return builder(params, theme)

    return _build


_TEMPLATE_BUILDERS: dict[
    MotionTemplateKind,
    Callable[[dict[str, Any], float, BrandTheme], tuple[str, str]],
] = {
    "kpi_counter": _template_builder(_kpi_counter),
    "bar_chart": _template_builder(_bar_chart),
    "lower_third": _lower_third,
    "news_card": _template_builder(_news_card),
    "kinetic_title": _template_builder(_kinetic_title),
    "callout_box": _template_builder(_callout_box),
    "line_chart": _template_builder(_line_chart),
    "donut_chart": _template_builder(_donut_chart),
    "comparison_table": _template_builder(_comparison_table),
    "timeline_steps": _template_builder(_timeline_steps),
    "quote_card": _template_builder(_quote_card),
    "bullet_checklist": _template_builder(_bullet_checklist),
    "code_block": _template_builder(_code_block),
    "terminal_command": _template_builder(_terminal_command),
    "architecture_flow": _template_builder(_architecture_flow),
    "prompt_card": _template_builder(_prompt_card),
}


_MIN_READABLE_FLOOR_SEC: dict[str, float] = {
    "lower_third": 4.5,
    "kpi_counter": 4.5,
    "kinetic_title": 4.5,
    "callout_box": 5.5,
    "news_card": 5.5,
    "quote_card": 5.5,
    "bar_chart": 6.5,
    "line_chart": 6.5,
    "donut_chart": 6.5,
    "bullet_checklist": 6.5,
    "code_block": 6.5,
    "terminal_command": 5.5,
    "architecture_flow": 6.5,
    "prompt_card": 5.5,
    "comparison_table": 7.5,
    "timeline_steps": 7.5,
}
_SKIP_WORD_KEYS = {"accent_color", "color"}


def _count_param_words(value: Any) -> int:
    if isinstance(value, str):
        return sum(
            1 for token in value.split()
            if any(character.isalnum() for character in token)
        )
    if isinstance(value, dict):
        return sum(
            _count_param_words(item)
            for key, item in value.items()
            if str(key) not in _SKIP_WORD_KEYS
        )
    if isinstance(value, (list, tuple, set)):
        return sum(_count_param_words(item) for item in value)
    return 0


def compute_min_readable_duration(
    template: str,
    params: dict[str, Any] | None = None,
) -> float:
    """Minimum on-screen time so the graphic text can be read."""
    floor = _MIN_READABLE_FLOOR_SEC.get(str(template), 4.5)
    words = _count_param_words(params or {})
    by_words = min(12.0, round(words / 2.5 + 1.8, 1))
    return max(floor, by_words)


TEMPLATE_SCREEN_ZONES: dict[str, str] = {
    "lower_third": "bottom",
    "callout_box": "top",
    "bullet_checklist": "right",
    "news_card": "center",
    "kpi_counter": "center",
    "bar_chart": "center",
    "line_chart": "center",
    "donut_chart": "center",
    "comparison_table": "center",
    "timeline_steps": "center",
    "quote_card": "center",
    "kinetic_title": "center",
    "code_block": "center",
    "terminal_command": "center",
    "architecture_flow": "center",
    "prompt_card": "center",
}


def resolve_screen_zone(template: str, params: dict[str, Any] | None = None) -> str:
    """Effective screen zone for a template + params."""
    values = params or {}
    position = str(values.get("position") or "").casefold()
    if template == "callout_box":
        if "bottom" in position:
            return "bottom"
        return "top"
    if template == "bullet_checklist":
        return "left" if "left" in position else "right"
    return TEMPLATE_SCREEN_ZONES.get(template, "center")

def render_template(
    template: MotionTemplateKind,
    params: dict[str, Any] | None = None,
    *,
    width: int = 1920,
    height: int = 1080,
    duration_sec: float = 3.5,
    theme: str = "default",
    theme_path: str = "",
    bottom_safe_px: int = 72,
    dock: str = "auto",
    aspect_preset: AspectPreset | None = None,
) -> str:
    """Render one deterministic offline HTML template document."""
    try:
        width_value = int(width)
        height_value = int(height)
        duration_value = float(duration_sec)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("invalid_template_dimensions") from exc
    if (
        width_value <= 0
        or height_value <= 0
        or not math.isfinite(duration_value)
        or duration_value <= 0.0
    ):
        raise ValueError("invalid_template_dimensions")
    values: dict[str, Any] = dict(params or {})
    brand_theme = load_brand_theme(
        theme or "default",
        theme_path=theme_path or None,
    )
    builder = _TEMPLATE_BUILDERS.get(template)
    if builder is None:
        raise ValueError("unknown_motion_template")
    body, script = builder(values, duration_value, brand_theme)
    theme_css = _theme_css(brand_theme)
    variant_accent = values.get("_vf_variant_css")
    if (
        isinstance(variant_accent, str)
        and _COLOR_RE.match(variant_accent)
    ):
        theme_css += (
            f":root{{--vf-accent:{variant_accent};"
            f"--vf-accent-2:{variant_accent};"
            f"--vf-muted:{variant_accent};}}"
            f".card{{border-color:{variant_accent} !important;}}"
            f".lt-text{{border-color:{variant_accent} !important;}}"
        )
    return _document(
        body,
        script,
        width=width_value,
        height=height_value,
        theme_css=theme_css,
        bottom_safe_px=int(bottom_safe_px),
        dock=dock,
        safe_area_css=_safe_area_css(
            width_value,
            height_value,
            aspect_preset,
        ),
    )


render_template_html = render_template


def list_templates() -> list[dict[str, Any]]:
    """List the 16 templates with required params and examples."""
    return [
        {
            "name": "kpi_counter",
            "required": ["value_to"],
            "example_params": {
                "value_from": 0,
                "value_to": 42,
                "prefix": "R$ ",
                "label": "receita",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "bar_chart",
            "required": ["bars"],
            "example_params": {
                "title": "Vendas",
                "bars": [{"label": "Jan", "value": 10}],
            },
        },
        {
            "name": "lower_third",
            "required": ["name"],
            "example_params": {
                "name": "Ana Silva",
                "role": "Especialista",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "news_card",
            "required": ["headline"],
            "example_params": {
                "source": "VF NEWS",
                "headline": "Mercado em alta",
                "highlight": "hoje",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "kinetic_title",
            "required": ["title"],
            "example_params": {
                "title": "Título Grande",
                "subtitle": "subtítulo",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "callout_box",
            "required": ["text"],
            "example_params": {
                "badge": "NOVO",
                "text": "Veja este detalhe",
                "position": "top_right",
                "accent_color": "#FFD60A",
            },
        },
        {
            "name": "line_chart",
            "required": ["title", "points"],
            "example_params": {
                "title": "Receita anual",
                "unit": "R$ mil",
                "points": [
                    {"label": "Jan", "value": 10},
                    {"label": "Fev", "value": 18},
                ],
            },
        },
        {
            "name": "donut_chart",
            "required": ["title", "slices"],
            "example_params": {
                "title": "Participação",
                "center_value": "100%",
                "center_label": "total",
                "slices": [
                    {"label": "Desktop", "value": 60},
                    {"label": "Mobile", "value": 40},
                ],
            },
        },
        {
            "name": "comparison_table",
            "required": ["title", "left_header", "right_header", "rows"],
            "example_params": {
                "title": "Antes x depois",
                "left_header": "Antes",
                "right_header": "Depois",
                "winner": "right",
                "rows": [
                    {
                        "criterion": "Tempo",
                        "left": "2h",
                        "right": "20min",
                    }
                ],
            },
        },
        {
            "name": "timeline_steps",
            "required": ["heading", "steps"],
            "example_params": {
                "heading": "Roteiro",
                "steps": [
                    {"title": "Roteiro", "subtitle": "escreva"},
                    {"title": "Grave", "subtitle": "filme"},
                ],
            },
        },
        {
            "name": "quote_card",
            "required": ["quote", "author"],
            "example_params": {
                "quote": "Menos, mas melhor.",
                "author": "Dieter Rams",
                "role": "Designer",
            },
        },
        {
            "name": "bullet_checklist",
            "required": ["title", "items"],
            "example_params": {
                "title": "Checklist",
                "position": "right",
                "items": ["Item um", "Item dois"],
            },
        },
        {
            "name": "code_block",
            "required": ["lines"],
            "example_params": {
                "title": "exemplo.py",
                "language": "python",
                "lines": ["print('ola')", "print('mundo')"],
                "highlight_lines": [1],
            },
        },
        {
            "name": "terminal_command",
            "required": ["command"],
            "example_params": {
                "command": "uv run pytest -q",
                "output": ["156 passed"],
            },
        },
        {
            "name": "architecture_flow",
            "required": ["nodes"],
            "example_params": {
                "title": "Pipeline",
                "nodes": [
                    {"label": "Captura"},
                    {"label": "Transcreve"},
                    {"label": "Publica"},
                ],
            },
        },
        {
            "name": "prompt_card",
            "required": ["prompt"],
            "example_params": {
                "prompt": "Explique o conceito em 3 linhas.",
                "model": "modelo-x",
            },
        },
    ]
