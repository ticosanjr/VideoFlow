"""Configuração unificada de estilo/efeitos dos cards de B-roll (v0.10)."""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .wallpapers import WallpaperConfig

EasingCurve = Literal[
    "linear",
    "slow_fast_slow",
    "ease_in_out_cubic",
    "ease_in_out_quint",
    "ease_in_out_sine",
    "ease_in_cubic",
    "ease_out_cubic",
    "ease_out_expo",
    "ease_out_back",
    "spring_soft",
]

EASING_CATALOG: dict[str, dict[str, str]] = {
    "linear": {
        "label": "Linear",
        "description": "Velocidade constante, sem aceleração.",
    },
    "slow_fast_slow": {
        "label": "Devagar-rápido-devagar",
        "description": "Ease-in-out quártico cinematográfico para scroll e giros.",
    },
    "ease_in_out_cubic": {
        "label": "Suave cúbico",
        "description": "Entrada e saída suaves com aceleração moderada.",
    },
    "ease_in_out_quint": {
        "label": "Suave quíntico",
        "description": "Aceleração mais longa e desaceleração mais dramática.",
    },
    "ease_in_out_sine": {
        "label": "Seno suave",
        "description": "Curva senoidal orgânica e discreta.",
    },
    "ease_in_cubic": {
        "label": "Entrada cúbica",
        "description": "Começa devagar e acelera até o fim.",
    },
    "ease_out_cubic": {
        "label": "Saída cúbica",
        "description": "Começa rápido e desacelera suavemente.",
    },
    "ease_out_expo": {
        "label": "Saída exponencial",
        "description": "Desaceleração abrupta no início, muito suave no fim.",
    },
    "ease_out_back": {
        "label": "Saída com retorno",
        "description": "Ultrapassa levemente o alvo e volta (efeito pop).",
    },
    "spring_soft": {
        "label": "Mola suave",
        "description": "Oscilação amortecida com leve ressalto final.",
    },
}


def apply_easing(name: str, x: float) -> float:
    """Avalia uma curva de easing em Python (mesma fórmula do ``_common.js``)."""
    value = float(x)
    if not math.isfinite(value):
        value = 0.0
    value = min(1.0, max(0.0, value))
    if name == "slow_fast_slow":
        return (
            8.0 * value**4
            if value < 0.5
            else 1.0 - ((-2.0 * value + 2.0) ** 4) / 2.0
        )
    if name == "ease_in_out_cubic":
        return (
            4.0 * value**3
            if value < 0.5
            else 1.0 - ((-2.0 * value + 2.0) ** 3) / 2.0
        )
    if name == "ease_in_out_quint":
        return (
            16.0 * value**5
            if value < 0.5
            else 1.0 - ((-2.0 * value + 2.0) ** 5) / 2.0
        )
    if name == "ease_in_out_sine":
        return -(math.cos(math.pi * value) - 1.0) / 2.0
    if name == "ease_in_cubic":
        return value**3
    if name == "ease_out_cubic":
        return 1.0 - (1.0 - value) ** 3
    if name == "ease_out_expo":
        return 1.0 if value == 1.0 else 1.0 - 2.0 ** (-10.0 * value)
    if name == "ease_out_back":
        c1 = 1.70158
        c3 = c1 + 1.0
        shifted = value - 1.0
        return 1.0 + c3 * shifted**3 + c1 * shifted**2
    if name == "spring_soft":
        if value == 0.0 or value == 1.0:
            return value
        return 1.0 - math.exp(-6.0 * value) * math.cos(
            math.pi * 2.5 * value
        )
    return value


CardTheme = Literal["dark", "light", "midnight", "slate", "paper", "neon", "glass"]
CardBackgroundStyle = Literal["radial", "mesh", "grid", "dots", "solid", "transparent"]
CardFontFamily = Literal["sans", "serif", "mono", "editorial"]
CardCornerRadius = Literal["sharp", "rounded", "pill"]
CardShadowIntensity = Literal["none", "soft", "deep", "glow"]
CardEntryEffect = Literal[
    "pop_back",
    "slide_up",
    "slide_left",
    "slide_right",
    "fade_scale",
    "flip_in",
    "blur_reveal",
    "typewriter",
    "none",
]
CardExitEffect = Literal["none", "fade_out", "slide_down", "zoom_out"]
CardMotionEffect = Literal[
    "gentle_float",
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "tilt_3d",
    "breathe",
    "ken_burns_subtle",
    "static",
    "center",
]
CardHighlightStyle = Literal["marker", "underline", "box", "glow"]
AspectPreset = Literal["landscape_16_9", "portrait_9_16", "square_1_1"]

ASPECT_DIMENSIONS: dict[AspectPreset, tuple[int, int]] = {
    "landscape_16_9": (1920, 1080),
    "portrait_9_16": (1080, 1920),
    "square_1_1": (1080, 1080),
}

_ACCENT_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class CardStyleConfig(BaseModel):
    """Customização visual completa de um card (tema, fundo, efeitos)."""

    model_config = ConfigDict(allow_inf_nan=False)

    theme: CardTheme = "dark"
    accent_color: str = "#1d9bf0"
    background_style: CardBackgroundStyle = "radial"
    font_family: CardFontFamily = "sans"
    corner_radius: CardCornerRadius = "rounded"
    shadow_intensity: CardShadowIntensity = "deep"
    entry_effect: CardEntryEffect = "pop_back"
    exit_effect: CardExitEffect = "none"
    motion_effect: CardMotionEffect = "gentle_float"
    highlight_style: CardHighlightStyle = "marker"
    border_glow: bool = False
    badge_label: str = Field(default="", max_length=48)
    watermark_text: str = Field(default="", max_length=48)
    alpha: bool = False
    entry_easing: EasingCurve = "ease_out_back"
    motion_easing: EasingCurve = "ease_in_out_sine"
    exit_easing: EasingCurve = "ease_in_cubic"
    motion_intensity: float = Field(default=1.0, ge=0.0, le=2.0)
    wallpaper: WallpaperConfig | None = None

    @field_validator("accent_color", mode="before")
    @classmethod
    def _validate_accent_color(cls, value: object) -> str:
        text = str(value or "")
        if not _ACCENT_COLOR_RE.match(text):
            raise ValueError(f"accent_color inválido: {value!r} (esperado #RRGGBB)")
        return text.lower()


CARD_STYLE_PRESETS: dict[str, CardStyleConfig] = {
    "tech_dark": CardStyleConfig(
        theme="dark",
        accent_color="#1d9bf0",
        background_style="radial",
        font_family="sans",
        corner_radius="rounded",
        shadow_intensity="deep",
        entry_effect="pop_back",
        motion_effect="gentle_float",
        highlight_style="marker",
    ),
    "editorial_light": CardStyleConfig(
        theme="light",
        accent_color="#b45309",
        background_style="solid",
        font_family="serif",
        corner_radius="rounded",
        shadow_intensity="soft",
        entry_effect="fade_scale",
        motion_effect="static",
        highlight_style="underline",
    ),
    "ai_neon": CardStyleConfig(
        theme="midnight",
        accent_color="#a855f7",
        background_style="mesh",
        font_family="mono",
        corner_radius="pill",
        shadow_intensity="glow",
        entry_effect="blur_reveal",
        motion_effect="breathe",
        highlight_style="glow",
        border_glow=True,
    ),
    "minimal_paper": CardStyleConfig(
        theme="paper",
        accent_color="#111827",
        background_style="solid",
        font_family="serif",
        corner_radius="sharp",
        shadow_intensity="none",
        entry_effect="fade_scale",
        motion_effect="static",
        highlight_style="underline",
    ),
    "cinematic_slate": CardStyleConfig(
        theme="slate",
        accent_color="#38bdf8",
        background_style="grid",
        font_family="sans",
        corner_radius="rounded",
        shadow_intensity="deep",
        entry_effect="slide_up",
        motion_effect="ken_burns_subtle",
        highlight_style="box",
    ),
    "glass_dark": CardStyleConfig(
        theme="glass",
        accent_color="#22d3ee",
        background_style="transparent",
        font_family="sans",
        corner_radius="pill",
        shadow_intensity="glow",
        entry_effect="fade_scale",
        motion_effect="gentle_float",
        highlight_style="glow",
        border_glow=True,
    ),
    "alert_amber": CardStyleConfig(
        theme="midnight",
        accent_color="#f59e0b",
        background_style="dots",
        font_family="sans",
        corner_radius="rounded",
        shadow_intensity="deep",
        entry_effect="pop_back",
        motion_effect="zoom_in",
        highlight_style="marker",
    ),
}


def resolve_aspect_dimensions(aspect: AspectPreset) -> tuple[int, int]:
    """Retorna ``(width, height)`` de um preset de proporção (fail-closed)."""
    dimensions = ASPECT_DIMENSIONS.get(aspect)
    if dimensions is None:
        raise ValueError(f"aspect_preset inválido: {aspect!r}")
    return dimensions
