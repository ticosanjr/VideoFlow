"""Caption style presets for 16:9 and 9:16 Kdenlive projects."""

from __future__ import annotations

import os
import sys
from collections.abc import Collection
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from vf_core.contracts import (
    AspectPreset,
    CaptionPosition,
    CaptionSize,
    safe_area_for,
)
from vf_core.themes import BrandTheme, hex_to_ass_color

ASS_COLOR_PATTERN = r"^&H[0-9A-Fa-f]{8}$"


def _sanitize_ass_field(value: str, fallback: str = "Arial") -> str:
    cleaned = (
        str(value or "")
        .replace(",", " ")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )
    if cleaned:
        return cleaned
    fallback_cleaned = (
        str(fallback or "")
        .replace(",", " ")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )
    return fallback_cleaned or "Arial"


class CaptionStylePreset(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        allow_inf_nan=False,
    )

    name: str = Field(min_length=1)
    orientation: Literal["16:9", "9:16"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    font_name: str = Field(min_length=1)
    font_size: int = Field(gt=0)
    bold: bool = False
    uppercase: bool = False
    primary_ass_color: str = Field(pattern=ASS_COLOR_PATTERN)
    active_ass_color: str = Field(pattern=ASS_COLOR_PATTERN)
    outline_ass_color: str = Field(
        default="&H00000000",
        pattern=ASS_COLOR_PATTERN,
    )
    back_ass_color: str = Field(
        default="&H00000000",
        pattern=ASS_COLOR_PATTERN,
    )
    active_scale_pct: int = Field(default=108, ge=100, le=120)
    animate_pop: bool = True
    description: str = ""
    font_fallbacks: tuple[str, ...] = ()
    border_style: int = Field(default=1, ge=1, le=3)
    outline: float = Field(default=2.0, ge=0.0)
    shadow: float = Field(default=1.0, ge=0.0)
    alignment: int = Field(default=2, ge=1, le=9)
    margin_v: int = Field(default=76, ge=0)
    margin_l: int = Field(default=140, ge=0)
    margin_r: int = Field(default=140, ge=0)
    max_words_per_line: int = Field(default=6, gt=0)
    max_lines: int = Field(default=2, gt=0)
    max_chars_per_line: int = Field(default=42, gt=0)


def aspect_preset_for_canvas(width: int, height: int) -> AspectPreset:
    if height > width:
        return "portrait_9_16"
    if width == height:
        return "square_1_1"
    return "landscape_16_9"


def apply_safe_area(
    preset: CaptionStylePreset,
) -> CaptionStylePreset:
    """Clamp ASS margins so captions stay inside the protected safe area."""
    aspect = aspect_preset_for_canvas(preset.width, preset.height)
    safe = safe_area_for(aspect)
    margin_l = max(preset.margin_l, safe.left_px)
    margin_r = max(preset.margin_r, safe.right_px)
    margin_v = preset.margin_v
    if preset.alignment in {1, 2, 3}:
        margin_v = max(margin_v, safe.bottom_px)
    elif preset.alignment in {7, 8, 9}:
        margin_v = max(margin_v, safe.top_px)
    if margin_v == preset.margin_v and margin_l == preset.margin_l and margin_r == preset.margin_r:
        return preset
    return preset.model_copy(
        update={
            "margin_v": margin_v,
            "margin_l": margin_l,
            "margin_r": margin_r,
        }
    )


PRESETS: dict[str, CaptionStylePreset] = {
    "yt_clean": CaptionStylePreset(
        name="yt_clean",
        orientation="16:9",
        width=1920,
        height=1080,
        font_name="Arial",
        font_size=56,
        bold=False,
        uppercase=False,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000D7FF",
        border_style=1,
        outline=2.5,
        active_scale_pct=106,
        shadow=1.0,
        margin_v=76,
        margin_l=140,
        margin_r=140,
        max_words_per_line=6,
        max_lines=2,
        max_chars_per_line=42,
    ),
    "yt_bold_karaoke": CaptionStylePreset(
        name="yt_bold_karaoke",
        orientation="16:9",
        width=1920,
        height=1080,
        font_name="Arial",
        font_size=66,
        bold=True,
        uppercase=True,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000E5FF",
        border_style=1,
        outline=3.5,
        active_scale_pct=106,
        shadow=1.5,
        margin_v=76,
        margin_l=140,
        margin_r=140,
        max_words_per_line=4,
        max_lines=1,
        max_chars_per_line=26,
    ),
    "yt_minimal_box": CaptionStylePreset(
        name="yt_minimal_box",
        orientation="16:9",
        width=1920,
        height=1080,
        font_name="Segoe UI",
        font_size=52,
        bold=False,
        uppercase=False,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000D7FF",
        back_ass_color="&H80000000",
        border_style=3,
        outline=6.0,
        shadow=0.0,
        margin_v=76,
        margin_l=140,
        margin_r=140,
        max_words_per_line=6,
        max_lines=1,
        active_scale_pct=100,
        max_chars_per_line=42,
    ),
    "short_opus_yellow": CaptionStylePreset(
        name="short_opus_yellow",
        orientation="9:16",
        width=1080,
        height=1920,
        font_name="Arial",
        font_size=84,
        bold=True,
        uppercase=True,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0000E5FF",
        border_style=1,
        active_scale_pct=106,
        outline=4.0,
        shadow=2.0,
        margin_v=420,
        margin_l=90,
        margin_r=90,
        max_words_per_line=3,
        max_lines=2,
        max_chars_per_line=18,
    ),
    "short_opus_green": CaptionStylePreset(
        name="short_opus_green",
        orientation="9:16",
        width=1080,
        height=1920,
        font_name="Arial",
        font_size=84,
        bold=True,
        uppercase=True,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H0055FF33",
        border_style=1,
        active_scale_pct=106,
        outline=4.0,
        shadow=2.0,
        margin_v=420,
        margin_l=90,
        margin_r=90,
        max_words_per_line=3,
        max_lines=2,
        max_chars_per_line=18,
    ),
    "short_clean_white": CaptionStylePreset(
        name="short_clean_white",
        orientation="9:16",
        width=1080,
        height=1920,
        font_name="Segoe UI",
        font_size=72,
        bold=True,
        uppercase=False,
        primary_ass_color="&H00FFFFFF",
        active_ass_color="&H00F8BD38",
        border_style=1,
        active_scale_pct=106,
        outline=3.0,
        shadow=1.5,
        margin_v=420,
        margin_l=90,
        margin_r=90,
        max_words_per_line=4,
        max_lines=2,
        max_chars_per_line=22,
    ),
}

PRESETS = {name: apply_safe_area(preset) for name, preset in PRESETS.items()}


def _elegant(
    name: str,
    orientation: Literal["16:9", "9:16"],
    *,
    font_name: str,
    font_fallbacks: tuple[str, ...],
    bold: bool,
    uppercase: bool,
    primary: str,
    active: str,
    outline_color: str,
    border_style: int,
    outline: float,
    shadow: float,
    active_scale: int,
    font_size: int,
    max_words: int,
    max_lines: int,
    max_chars: int,
    margin_v: int,
    description: str,
    back_color: str = "&H00000000",
) -> CaptionStylePreset:
    portrait = orientation == "9:16"
    if border_style == 3:
        max_lines = 1
        outline = min(float(outline), 6.0)
        active_scale = 100
    elif border_style == 1:
        active_scale = min(int(active_scale), 106)
    return apply_safe_area(
        CaptionStylePreset(
            name=name,
            orientation=orientation,
            width=1080 if portrait else 1920,
            height=1920 if portrait else 1080,
            font_name=font_name,
            font_fallbacks=font_fallbacks,
            font_size=font_size,
            bold=bold,
            uppercase=uppercase,
            primary_ass_color=primary,
            active_ass_color=active,
            outline_ass_color=outline_color,
            back_ass_color=back_color,
            active_scale_pct=active_scale,
            description=description,
            border_style=border_style,
            outline=outline,
            shadow=shadow,
            margin_v=margin_v,
            margin_l=90 if portrait else 140,
            margin_r=90 if portrait else 140,
            max_words_per_line=max_words,
            max_lines=max_lines,
            max_chars_per_line=max_chars,
        )
    )


ELEGANT_PRESETS: dict[
    str,
    dict[Literal["16:9", "9:16"], CaptionStylePreset],
] = {
    "editorial_gold": {
        "16:9": _elegant(
            "editorial_gold",
            "16:9",
            font_name="Segoe UI",
            font_fallbacks=("Arial",),
            bold=True,
            uppercase=False,
            primary="&H00F8FAFC",
            active="&H004FBFEE",
            outline_color="&H00141414",
            border_style=1,
            outline=2.4,
            shadow=1.5,
            active_scale=104,
            font_size=58,
            max_words=5,
            max_lines=2,
            max_chars=36,
            margin_v=78,
            description="Editorial dourado, limpo e legível",
        ),
        "9:16": _elegant(
            "editorial_gold",
            "9:16",
            font_name="Segoe UI",
            font_fallbacks=("Arial",),
            bold=True,
            uppercase=False,
            primary="&H00F8FAFC",
            active="&H004FBFEE",
            outline_color="&H00141414",
            border_style=1,
            outline=2.4,
            shadow=1.5,
            active_scale=104,
            font_size=74,
            max_words=3,
            max_lines=2,
            max_chars=20,
            margin_v=420,
            description="Editorial dourado vertical",
        ),
    },
    "opus_punch": {
        "16:9": _elegant(
            "opus_punch",
            "16:9",
            font_name="Impact",
            font_fallbacks=("Arial",),
            bold=False,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H0000E5FF",
            outline_color="&H00000000",
            border_style=1,
            outline=4.2,
            shadow=2.2,
            active_scale=110,
            font_size=70,
            max_words=4,
            max_lines=1,
            max_chars=24,
            margin_v=82,
            description="Impacto alto com destaque ciano",
        ),
        "9:16": _elegant(
            "opus_punch",
            "9:16",
            font_name="Impact",
            font_fallbacks=("Arial",),
            bold=False,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H0000E5FF",
            outline_color="&H00000000",
            border_style=1,
            outline=4.2,
            shadow=2.2,
            active_scale=110,
            font_size=88,
            max_words=3,
            max_lines=2,
            max_chars=18,
            margin_v=420,
            description="Impacto vertical para shorts",
        ),
    },
    "cyber_neon": {
        "16:9": _elegant(
            "cyber_neon",
            "16:9",
            font_name="Bahnschrift",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=True,
            primary="&H00F0ECE2",
            active="&H00F8BD38",
            outline_color="&H002A170F",
            border_style=1,
            outline=3.2,
            shadow=1.6,
            active_scale=106,
            font_size=62,
            max_words=4,
            max_lines=2,
            max_chars=28,
            margin_v=78,
            description="Neon técnico com destaque âmbar",
        ),
        "9:16": _elegant(
            "cyber_neon",
            "9:16",
            font_name="Bahnschrift",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=True,
            primary="&H00F0ECE2",
            active="&H00F8BD38",
            outline_color="&H002A170F",
            border_style=1,
            outline=3.2,
            shadow=1.6,
            active_scale=106,
            font_size=78,
            max_words=3,
            max_lines=2,
            max_chars=18,
            margin_v=420,
            description="Neon técnico vertical",
        ),
    },
    "cinema_pill": {
        "16:9": _elegant(
            "cinema_pill",
            "16:9",
            font_name="Calibri",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00FFFFFF",
            active="&H0099E86E",
            outline_color="&H6614100C",
            back_color="&H6614100C",
            border_style=3,
            outline=8.0,
            shadow=0.0,
            active_scale=102,
            font_size=54,
            max_words=6,
            max_lines=2,
            max_chars=40,
            margin_v=74,
            description="Cinema em pílula escura",
        ),
        "9:16": _elegant(
            "cinema_pill",
            "9:16",
            font_name="Calibri",
            font_fallbacks=("Segoe UI", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00FFFFFF",
            active="&H0099E86E",
            outline_color="&H6614100C",
            back_color="&H6614100C",
            border_style=3,
            outline=8.0,
            shadow=0.0,
            active_scale=102,
            font_size=68,
            max_words=4,
            max_lines=2,
            max_chars=22,
            margin_v=420,
            description="Cinema em pílula vertical",
        ),
    },
    "mono_terminal": {
        "16:9": _elegant(
            "mono_terminal",
            "16:9",
            font_name="Consolas",
            font_fallbacks=("Courier New", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00F1E8E2",
            active="&H003C78FB",
            outline_color="&H5518120B",
            back_color="&H5518120B",
            border_style=3,
            outline=7.0,
            shadow=0.0,
            active_scale=103,
            font_size=50,
            max_words=5,
            max_lines=2,
            max_chars=34,
            margin_v=74,
            description="Terminal mono com destaque azul",
        ),
        "9:16": _elegant(
            "mono_terminal",
            "9:16",
            font_name="Consolas",
            font_fallbacks=("Courier New", "Arial"),
            bold=True,
            uppercase=False,
            primary="&H00F1E8E2",
            active="&H003C78FB",
            outline_color="&H5518120B",
            back_color="&H5518120B",
            border_style=3,
            outline=7.0,
            shadow=0.0,
            active_scale=103,
            font_size=62,
            max_words=3,
            max_lines=2,
            max_chars=19,
            margin_v=420,
            description="Terminal mono vertical",
        ),
    },
    "minimal_clean": {
        "16:9": _elegant(
            "minimal_clean",
            "16:9",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=False,
            uppercase=False,
            primary="&H00F8FAFC",
            active="&H0038BDF8",
            outline_color="&H000F172A",
            border_style=1,
            outline=2.4,
            shadow=1.2,
            active_scale=103,
            font_size=58,
            max_words=5,
            max_lines=2,
            max_chars=36,
            margin_v=78,
            description="Minimalista limpo com destaque azul gelo",
        ),
        "9:16": _elegant(
            "minimal_clean",
            "9:16",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=False,
            uppercase=False,
            primary="&H00F8FAFC",
            active="&H0038BDF8",
            outline_color="&H000F172A",
            border_style=1,
            outline=2.4,
            shadow=1.2,
            active_scale=103,
            font_size=72,
            max_words=3,
            max_lines=2,
            max_chars=20,
            margin_v=420,
            description="Minimalista limpo vertical",
        ),
    },
    "viral_box": {
        "16:9": _elegant(
            "viral_box",
            "16:9",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H004ADE80",
            outline_color="&H280F172A",
            back_color="&H280F172A",
            border_style=3,
            outline=6.0,
            shadow=0.0,
            active_scale=100,
            font_size=60,
            max_words=4,
            max_lines=1,
            max_chars=26,
            margin_v=82,
            description="Caixa viral sólida com destaque verde-lima",
        ),
        "9:16": _elegant(
            "viral_box",
            "9:16",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H004ADE80",
            outline_color="&H280F172A",
            back_color="&H280F172A",
            border_style=3,
            outline=6.0,
            shadow=0.0,
            active_scale=100,
            font_size=76,
            max_words=3,
            max_lines=1,
            max_chars=18,
            margin_v=420,
            description="Caixa viral vertical com destaque verde-lima",
        ),
    },
    "studio_serif": {
        "16:9": _elegant(
            "studio_serif",
            "16:9",
            font_name="Georgia",
            font_fallbacks=(
                "DejaVu Serif",
                "Liberation Serif",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=False,
            uppercase=False,
            primary="&H00FFF7ED",
            active="&H00F59E0B",
            outline_color="&H001C1917",
            border_style=1,
            outline=2.8,
            shadow=2.0,
            active_scale=104,
            font_size=58,
            max_words=5,
            max_lines=2,
            max_chars=36,
            margin_v=78,
            description="Editorial serifado com destaque âmbar",
        ),
        "9:16": _elegant(
            "studio_serif",
            "9:16",
            font_name="Georgia",
            font_fallbacks=(
                "DejaVu Serif",
                "Liberation Serif",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=False,
            uppercase=False,
            primary="&H00FFF7ED",
            active="&H00F59E0B",
            outline_color="&H001C1917",
            border_style=1,
            outline=2.8,
            shadow=2.0,
            active_scale=104,
            font_size=74,
            max_words=3,
            max_lines=2,
            max_chars=20,
            margin_v=420,
            description="Editorial serifado vertical",
        ),
    },
    "bold_impact": {
        "16:9": _elegant(
            "bold_impact",
            "16:9",
            font_name="Impact",
            font_fallbacks=(
                "Arial Black",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=False,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H00FDE047",
            outline_color="&H00000000",
            border_style=1,
            outline=4.5,
            shadow=2.5,
            active_scale=106,
            font_size=72,
            max_words=4,
            max_lines=1,
            max_chars=24,
            margin_v=82,
            description="Impacto máximo com destaque amarelo canário",
        ),
        "9:16": _elegant(
            "bold_impact",
            "9:16",
            font_name="Impact",
            font_fallbacks=(
                "Arial Black",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=False,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H00FDE047",
            outline_color="&H00000000",
            border_style=1,
            outline=4.5,
            shadow=2.5,
            active_scale=106,
            font_size=92,
            max_words=3,
            max_lines=2,
            max_chars=17,
            margin_v=420,
            description="Impacto máximo vertical com amarelo canário",
        ),
    },
    "podcast_warm": {
        "16:9": _elegant(
            "podcast_warm",
            "16:9",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=False,
            primary="&H00FFF7ED",
            active="&H00FB923C",
            outline_color="&H381C1917",
            back_color="&H381C1917",
            border_style=3,
            outline=6.0,
            shadow=0.0,
            active_scale=100,
            font_size=56,
            max_words=5,
            max_lines=1,
            max_chars=34,
            margin_v=78,
            description="Caixa translúcida quente de podcast",
        ),
        "9:16": _elegant(
            "podcast_warm",
            "9:16",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=False,
            primary="&H00FFF7ED",
            active="&H00FB923C",
            outline_color="&H381C1917",
            back_color="&H381C1917",
            border_style=3,
            outline=6.0,
            shadow=0.0,
            active_scale=100,
            font_size=70,
            max_words=3,
            max_lines=1,
            max_chars=20,
            margin_v=420,
            description="Caixa translúcida quente vertical",
        ),
    },
    "crimson_alert": {
        "16:9": _elegant(
            "crimson_alert",
            "16:9",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H00F43F5E",
            outline_color="&H00000000",
            border_style=1,
            outline=3.8,
            shadow=2.0,
            active_scale=105,
            font_size=66,
            max_words=4,
            max_lines=1,
            max_chars=24,
            margin_v=82,
            description="Alerta urgente com destaque vermelho-rosa",
        ),
        "9:16": _elegant(
            "crimson_alert",
            "9:16",
            font_name="Montserrat",
            font_fallbacks=(
                "Segoe UI",
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=True,
            primary="&H00FFFFFF",
            active="&H00F43F5E",
            outline_color="&H00000000",
            border_style=1,
            outline=3.8,
            shadow=2.0,
            active_scale=105,
            font_size=84,
            max_words=3,
            max_lines=2,
            max_chars=17,
            margin_v=420,
            description="Alerta urgente vertical vermelho-rosa",
        ),
    },
    "mint_glass": {
        "16:9": _elegant(
            "mint_glass",
            "16:9",
            font_name="Segoe UI",
            font_fallbacks=(
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=False,
            primary="&H00FFFFFF",
            active="&H0034D399",
            outline_color="&H480B1220",
            back_color="&H480B1220",
            border_style=3,
            outline=6.0,
            shadow=0.0,
            active_scale=100,
            font_size=54,
            max_words=5,
            max_lines=1,
            max_chars=34,
            margin_v=76,
            description="Caixa glass suave com destaque menta",
        ),
        "9:16": _elegant(
            "mint_glass",
            "9:16",
            font_name="Segoe UI",
            font_fallbacks=(
                "DejaVu Sans",
                "Liberation Sans",
                "Arial",
            ),
            bold=True,
            uppercase=False,
            primary="&H00FFFFFF",
            active="&H0034D399",
            outline_color="&H480B1220",
            back_color="&H480B1220",
            border_style=3,
            outline=6.0,
            shadow=0.0,
            active_scale=100,
            font_size=68,
            max_words=3,
            max_lines=1,
            max_chars=20,
            margin_v=420,
            description="Caixa glass vertical com destaque menta",
        ),
    },
}


def _modern_palette_variants(
    name: str,
    *,
    primary: str,
    active: str,
    outline_color: str,
    back_color: str,
    font_name: str,
    font_fallbacks: tuple[str, ...],
    description: str,
    bold: bool = True,
    uppercase: bool = False,
    font_size_landscape: int = 58,
    font_size_portrait: int = 74,
    max_words_landscape: int = 5,
    max_words_portrait: int = 3,
    max_chars_landscape: int = 34,
    max_chars_portrait: int = 20,
    outline: float = 6.0,
    shadow: float = 0.0,
) -> dict[Literal["16:9", "9:16"], CaptionStylePreset]:
    common = {
        "font_name": font_name,
        "font_fallbacks": font_fallbacks,
        "bold": bold,
        "uppercase": uppercase,
        "primary": primary,
        "active": active,
        "outline_color": outline_color,
        "back_color": back_color,
        "border_style": 3,
        "outline": outline,
        "shadow": shadow,
        "active_scale": 100,
        "max_lines": 1,
        "description": description,
    }
    return {
        "16:9": _elegant(
            name,
            "16:9",
            font_size=font_size_landscape,
            max_words=max_words_landscape,
            max_chars=max_chars_landscape,
            margin_v=78,
            **common,
        ),
        "9:16": _elegant(
            name,
            "9:16",
            font_size=font_size_portrait,
            max_words=max_words_portrait,
            max_chars=max_chars_portrait,
            margin_v=420,
            **common,
        ),
    }


_MODERN_PALETTES = {
    "obsidian_amber": _modern_palette_variants(
        "obsidian_amber",
        primary="&H00FCFAF8",
        active="&H0024BFFB",
        outline_color="&H00190F0B",
        back_color="&H2E190F0B",
        font_name="Montserrat",
        font_fallbacks=(
            "Inter",
            "Segoe UI",
            "DejaVu Sans",
            "Liberation Sans",
            "Arial",
        ),
        description="Obsidiana com destaque âmbar de alto contraste",
        max_words_landscape=5,
        max_chars_landscape=36,
    ),
    "royal_electric": _modern_palette_variants(
        "royal_electric",
        primary="&H00FFFFFF",
        active="&H00F8BD38",
        outline_color="&H002A170F",
        back_color="&H262A170F",
        font_name="Inter",
        font_fallbacks=("Segoe UI", "DejaVu Sans", "Liberation Sans", "Arial"),
        description="Azul royal com destaque elétrico ciano",
        uppercase=True,
        font_size_landscape=60,
        font_size_portrait=78,
        max_words_landscape=4,
        max_words_portrait=3,
        max_chars_landscape=28,
        max_chars_portrait=18,
    ),
    "emerald_dark": _modern_palette_variants(
        "emerald_dark",
        primary="&H00FBFAF9",
        active="&H0099D334",
        outline_color="&H00162E05",
        back_color="&H2610140A",
        font_name="Montserrat",
        font_fallbacks=(
            "Inter",
            "Segoe UI",
            "DejaVu Sans",
            "Liberation Sans",
            "Arial",
        ),
        description="Verde esmeralda escuro com destaque menta",
        max_words_landscape=5,
        max_chars_landscape=36,
    ),
    "sunset_coral": _modern_palette_variants(
        "sunset_coral",
        primary="&H00EBFBFF",
        active="&H00658AFF",
        outline_color="&H001E1218",
        back_color="&H291E1218",
        font_name="Segoe UI",
        font_fallbacks=("Inter", "DejaVu Sans", "Liberation Sans", "Arial"),
        description="Pôr do sol coral com caixa escura quente",
        max_words_landscape=5,
        max_chars_landscape=36,
    ),
    "ivory_editorial": _modern_palette_variants(
        "ivory_editorial",
        primary="&H00271811",
        active="&H00AF401E",
        outline_color="&H00F2F7FA",
        back_color="&H19F2F7FA",
        font_name="Georgia",
        font_fallbacks=(
            "DejaVu Serif",
            "Liberation Serif",
            "Segoe UI",
            "DejaVu Sans",
            "Arial",
        ),
        description="Cartão editorial marfim com tinta escura e destaque azul",
        bold=False,
        max_words_landscape=5,
        max_chars_landscape=36,
    ),
    "lavender_night": _modern_palette_variants(
        "lavender_night",
        primary="&H00FCFAF8",
        active="&H00FDB5C4",
        outline_color="&H001C1113",
        back_color="&H241C1113",
        font_name="Montserrat",
        font_fallbacks=(
            "Inter",
            "Segoe UI",
            "DejaVu Sans",
            "Liberation Sans",
            "Arial",
        ),
        description="Noite lavanda com destaque lilás suave",
        max_words_landscape=5,
        max_chars_landscape=36,
    ),
}

ELEGANT_PRESETS.update(_MODERN_PALETTES)


DEFAULT_STYLE_ROTATION: tuple[str, ...] = (
    "editorial_gold",
    "minimal_clean",
    "viral_box",
    "studio_serif",
    "podcast_warm",
    "cyber_neon",
    "cinema_pill",
    "bold_impact",
    "crimson_alert",
    "mint_glass",
    "mono_terminal",
    "opus_punch",
    "obsidian_amber",
    "royal_electric",
    "emerald_dark",
    "sunset_coral",
    "ivory_editorial",
    "lavender_night",
)


CAPTION_SIZE_SCALES: dict[CaptionSize, float] = {
    "pequena": 1.0,
    "media": 1.3,
    "grande": 1.6,
}


def apply_size_and_position(
    preset: CaptionStylePreset,
    *,
    size: CaptionSize = "pequena",
    position: CaptionPosition = "bottom",
) -> CaptionStylePreset:
    """Scale a preset for a caption size and vertical position.

    ``pequena``/``bottom`` returns the preset untouched (name
    included, 100% compatible); other combinations scale font,
    outline and line budgets proportionally and suffix the ASS
    style name deterministically as ``{name}_{size}_{position}``.
    """
    if size not in CAPTION_SIZE_SCALES:
        raise ValueError("invalid_caption_size")
    if position not in ("bottom", "lower_third", "center"):
        raise ValueError("invalid_caption_position")
    safe = safe_area_for(aspect_preset_for_canvas(preset.width, preset.height))
    if size == "pequena" and position == "bottom":
        return apply_safe_area(preset)
    portrait = preset.orientation == "9:16"
    update: dict[str, object] = {"name": f"{preset.name}_{size}_{position}"}
    if size == "media":
        update["font_size"] = round(preset.font_size * 1.3)
        update["outline"] = round(min(preset.outline * 1.15, 7.0), 2)
        update["max_chars_per_line"] = max(14, round(preset.max_chars_per_line / 1.3))
        update["max_words_per_line"] = max(
            2,
            min(
                preset.max_words_per_line,
                3 if portrait else 4,
            ),
        )
    elif size == "grande":
        update["font_size"] = round(preset.font_size * 1.6)
        update["outline"] = round(min(preset.outline * 1.30, 7.0), 2)
        update["max_chars_per_line"] = max(10, round(preset.max_chars_per_line / 1.6))
        update["max_words_per_line"] = max(
            2,
            min(
                preset.max_words_per_line,
                2 if portrait else 3,
            ),
        )
    if position == "lower_third":
        update["alignment"] = 2
        update["margin_v"] = max(int(round(preset.height * 0.22)), safe.bottom_px)
    elif position == "center":
        update["alignment"] = 5
        update["margin_v"] = 0
    return apply_safe_area(preset.model_copy(update=update))


def apply_theme_to_preset(
    preset: CaptionStylePreset,
    theme: BrandTheme,
) -> CaptionStylePreset:
    """Recolor the active word and prefer the theme caption font."""
    safe_preset_font = _sanitize_ass_field(preset.font_name)
    theme_font = _sanitize_ass_field(
        theme.caption_font,
        fallback=safe_preset_font,
    )
    fallbacks = [theme_font] + [
        _sanitize_ass_field(font, fallback=safe_preset_font)
        for font in preset.font_fallbacks
        if _sanitize_ass_field(font, fallback=safe_preset_font) != theme_font
    ]
    return preset.model_copy(
        update={
            "font_name": safe_preset_font,
            "active_ass_color": hex_to_ass_color(theme.caption_active_hex),
            "font_fallbacks": tuple(fallbacks),
        }
    )


def resolve_preset(
    preset_name: str,
    width: int,
    height: int,
) -> CaptionStylePreset:
    orientation: Literal["16:9", "9:16"] = "9:16" if height > width else "16:9"
    if preset_name == "auto":
        preset_name = "opus_punch" if orientation == "9:16" else "editorial_gold"
    elegant = ELEGANT_PRESETS.get(preset_name)
    if elegant is not None:
        return elegant[orientation]
    try:
        return PRESETS[preset_name]
    except KeyError as exc:
        raise ValueError("unknown_caption_preset") from exc


def list_presets(
    orientation: Literal["all", "16:9", "9:16"] = "all",
    *,
    include_legacy: bool = False,
) -> list[CaptionStylePreset]:
    presets: list[CaptionStylePreset] = []
    for variants in ELEGANT_PRESETS.values():
        if orientation == "all":
            presets.extend([variants["16:9"], variants["9:16"]])
        else:
            presets.append(variants[orientation])
    if include_legacy:
        presets.extend(
            preset
            for preset in PRESETS.values()
            if orientation == "all" or preset.orientation == orientation
        )
    return presets


_FONT_ALIASES = {
    "arial": ("arial", "liberationsans", "dejavusans"),
    "segoeui": ("segoeui", "dejavusans"),
    "impact": ("impact",),
    "bahnschrift": ("bahnschrift", "segoeui", "dejavusans"),
    "calibri": ("calibri", "carlito", "liberationsans", "dejavusans"),
    "consolas": (
        "consolas",
        "liberationmono",
        "dejavusansmono",
        "couriernew",
    ),
    "couriernew": ("couriernew", "liberationmono", "dejavusansmono"),
    "montserrat": ("montserrat", "montserratregular", "montserratbold"),
    "georgia": ("georgia", "georgiaregular", "georgiabold"),
    "arialblack": ("arialblack", "ariblk"),
}


def _font_roots() -> list[Path]:
    home = Path.home()
    if sys.platform == "win32":
        windows_dir = os.environ.get("WINDIR", "").strip() or "C:/Windows"
        roots = [Path(windows_dir) / "Fonts"]
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            roots.append(Path(local_app_data) / "Microsoft/Windows/Fonts")
        return roots
    if sys.platform == "darwin":
        return [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            home / "Library/Fonts",
        ]
    return [
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        home / ".fonts",
        home / ".local/share/fonts",
    ]


@lru_cache(maxsize=1)
def _installed_font_keys() -> frozenset[str]:
    keys: set[str] = set()
    for root in _font_roots():
        try:
            if not root.is_dir():
                continue
        except OSError:
            continue
        try:
            for path in root.rglob("*"):
                try:
                    if path.suffix.lower() not in {".ttf", ".ttc", ".otf"}:
                        continue
                    keys.add(
                        path.stem.casefold().replace(" ", "").replace("-", "")
                    )
                except OSError:
                    continue
        except (OSError, PermissionError):
            continue
    return frozenset(keys)


def _font_available(name: str, installed: Collection[str]) -> bool:
    key = name.casefold().replace(" ", "").replace("-", "")
    aliases = _FONT_ALIASES.get(key, (key,))
    return any(
        alias in installed or any(alias in candidate for candidate in installed)
        for alias in aliases
    )


def resolve_installed_font_status(
    preset: CaptionStylePreset,
) -> tuple[str, str]:
    """Return ``(resolved_font, status)``.

    ``status`` is ``"primary"`` when the requested font is installed,
    ``"declared_fallback"`` when a font declared in
    ``preset.font_fallbacks`` was selected, and ``"missing"`` when no
    font from ``[font_name, *font_fallbacks]`` is available.
    """
    installed = _installed_font_keys()
    requested = str(preset.font_name or "")
    if not requested:
        return "", "missing"
    if _font_available(requested, installed):
        return requested, "primary"
    for name in preset.font_fallbacks:
        if _font_available(name, installed):
            return name, "declared_fallback"
    return requested, "missing"


def resolve_installed_font(
    preset: CaptionStylePreset,
) -> str:
    resolved, _status = resolve_installed_font_status(preset)
    return resolved


def preset_fonts_status() -> dict[str, bool]:
    installed = _installed_font_keys()
    names = {
        "Arial",
        "Segoe UI",
        "Impact",
        "Bahnschrift",
        "Calibri",
        "Consolas",
    }
    for preset in [
        *PRESETS.values(),
        *[variant for variants in ELEGANT_PRESETS.values() for variant in variants.values()],
    ]:
        names.add(preset.font_name)
        names.update(preset.font_fallbacks)
    return {name: _font_available(name, installed) for name in sorted(names)}
