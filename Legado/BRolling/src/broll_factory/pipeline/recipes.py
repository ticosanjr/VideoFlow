"""Receitas de ingestão 1-clique e aplicação individual por link."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from broll_factory.db import RecipeRecord
from broll_factory.render.renderer import (
    ELEGANT_SITE_PRESETS,
    SiteRenderConfig,
)
from broll_factory.render.styles_config import (
    CARD_STYLE_PRESETS,
    CardEntryEffect,
    CardMotionEffect,
    CardStyleConfig,
    CardTheme,
    EasingCurve,
)
from broll_factory.render.wallpapers import (
    WallpaperConfig,
    WallpaperPreset,
)

_RECIPE_SITE_FIELDS: frozenset[str] = frozenset(SiteRenderConfig.model_fields)
_SPECIAL_RECIPE_KEYS: frozenset[str] = frozenset(
    {"news_card", "card_kind", "fps"}
)
_INGEST_KWARG_KEYS: frozenset[str] = frozenset(
    {
        "extra_tags",
        "alpha",
        "start_sec",
        "end_sec",
        "include_ken_burns",
        "prefer_tweet_video",
        "max_duplicate_sim",
        "max_dhash_distance",
        "fit_mode",
        "web_session",
        "slice_long_videos",
        "long_video_threshold_sec",
        "clips_per_video",
        "look_effect",
        "transition_effect",
        "labels",
        "generate_broll",
        "extract_media",
        "extract_primary_image",
        "extract_embedded_videos",
        "max_embedded_videos",
    }
)


class IngestRecipe(BaseModel):
    """Receita reutilizável de configuração de ingestão (built-in ou custom)."""

    slug: str
    name: str
    description: str = ""
    target_kind: str = "any"
    config: dict[str, object] = Field(default_factory=dict)


BUILTIN_RECIPES: dict[str, IngestRecipe] = {
    "site_elegant_3d": IngestRecipe(
        slug="site_elegant_3d",
        name="Site 3D Elegante",
        description="Site 3D suave, janela próxima, preenchimento interno 1.08.",
        target_kind="website",
        config={
            "duration_sec": 8.0,
            "camera_preset": "gentle_orbit",
            "window_fit": "fill",
            "window_distance": "close",
            "page_zoom": 1.08,
            "scroll_mode": "down",
            "scroll_easing": "slow_fast_slow",
            "viewport_mode": "desktop",
            "aspect_preset": "landscape_16_9",
            "animated": True,
            "enable_3d": True,
            "enable_scroll": True,
            "enable_highlight": True,
            "show_chrome": True,
            "alpha": False,
        },
    ),
    "site_close_clean": IngestRecipe(
        slug="site_close_clean",
        name="Site Próximo e Limpo",
        description="Janela bem próxima sem barra de navegador, zoom interno 1.12.",
        target_kind="website",
        config={
            "duration_sec": 8.0,
            "camera_preset": "gentle_orbit",
            "window_fit": "fill",
            "window_distance": "close",
            "page_zoom": 1.12,
            "show_chrome": False,
            "scroll_mode": "down",
            "scroll_easing": "slow_fast_slow",
            "viewport_mode": "desktop",
            "aspect_preset": "landscape_16_9",
            "animated": True,
            "enable_3d": True,
            "enable_scroll": True,
            "alpha": False,
        },
    ),
    "site_distant_wallpaper": IngestRecipe(
        slug="site_distant_wallpaper",
        name="Site Distante sobre Wallpaper",
        description="Janela distante sobre wallpaper com órbita suave.",
        target_kind="website",
        config={
            "duration_sec": 8.0,
            "camera_preset": "gentle_orbit",
            "window_fit": "fill",
            "window_distance": "far",
            "page_zoom": 1.08,
            "wallpaper": {"mode": "preset", "preset": "studio_dark"},
            "scroll_mode": "down",
            "scroll_easing": "slow_fast_slow",
            "viewport_mode": "desktop",
            "aspect_preset": "landscape_16_9",
            "animated": True,
            "enable_3d": True,
            "enable_scroll": True,
            "alpha": False,
        },
    ),
    "site_static_anchor": IngestRecipe(
        slug="site_static_anchor",
        name="Site Estático na Âncora",
        description="Site parado focado na âncora #:~:text=.",
        target_kind="website",
        config={
            "duration_sec": 5.0,
            "camera_preset": "static",
            "window_fit": "fill",
            "window_distance": "close",
            "page_zoom": 1.08,
            "scroll_mode": "none",
            "animated": False,
            "enable_3d": True,
            "enable_scroll": False,
            "enable_highlight": True,
            "viewport_mode": "desktop",
            "aspect_preset": "landscape_16_9",
            "alpha": False,
        },
    ),
    "site_mobile_vertical": IngestRecipe(
        slug="site_mobile_vertical",
        name="Site Mobile Vertical",
        description="Visão mobile com saída 9:16 vertical.",
        target_kind="website",
        config={
            "duration_sec": 8.0,
            "camera_preset": "gentle_orbit",
            "window_fit": "fill",
            "window_distance": "close",
            "page_zoom": 1.08,
            "scroll_mode": "down",
            "scroll_easing": "slow_fast_slow",
            "viewport_mode": "mobile",
            "aspect_preset": "portrait_9_16",
            "animated": True,
            "enable_3d": True,
            "enable_scroll": True,
            "enable_highlight": True,
            "alpha": False,
        },
    ),
    "site_alpha_transparent": IngestRecipe(
        slug="site_alpha_transparent",
        name="Site Alpha Transparente",
        description="Site 3D com fundo transparente .mov para aplicar wallpaper depois.",
        target_kind="website",
        config={
            "duration_sec": 8.0,
            "camera_preset": "gentle_orbit",
            "window_fit": "fill",
            "window_distance": "close",
            "page_zoom": 1.08,
            "scroll_mode": "down",
            "scroll_easing": "slow_fast_slow",
            "viewport_mode": "desktop",
            "aspect_preset": "landscape_16_9",
            "animated": True,
            "enable_3d": True,
            "enable_scroll": True,
            "wallpaper": {"mode": "transparent"},
            "alpha": True,
        },
    ),
    "site_news_card": IngestRecipe(
        slug="site_news_card",
        name="Site → Card de Notícia",
        description="Extrai apenas metadados base da notícia e gera card news_brief.",
        target_kind="website",
        config={
            "news_card": True,
            "card_kind": "news_brief",
            "duration_sec": 5.0,
            "fps": 30,
            "aspect_preset": "landscape_16_9",
            "alpha": False,
        },
    ),
    "social_full_media": IngestRecipe(
        slug="social_full_media",
        name="Social Mídia Completa",
        description="Tweet/Instagram/Facebook: imagem principal, vídeo interno e card.",
        target_kind="social",
        config={
            "extract_media": True,
            "extract_primary_image": True,
            "extract_embedded_videos": True,
            "max_embedded_videos": 3,
            "alpha": False,
        },
    ),
    "video_smart_slice": IngestRecipe(
        slug="video_smart_slice",
        name="Vídeo com Fatiamento Inteligente",
        description="YouTube/vídeo: baixa e fatia clipes automaticamente.",
        target_kind="video",
        config={
            "slice_long_videos": True,
            "clips_per_video": 5,
            "long_video_threshold_sec": 20.0,
            "alpha": False,
        },
    ),
    "image_only": IngestRecipe(
        slug="image_only",
        name="Somente Imagem",
        description="Salva somente a imagem como recurso image sem gerar vídeo.",
        target_kind="image",
        config={
            "generate_broll": False,
            "alpha": False,
        },
    ),
    "image_to_broll": IngestRecipe(
        slug="image_to_broll",
        name="Imagem → B-roll Ken Burns",
        description="Salva a imagem como image e gera B-roll video vinculado.",
        target_kind="image",
        config={
            "generate_broll": True,
            "alpha": False,
        },
    ),
}


def _custom_to_recipe(record: RecipeRecord) -> IngestRecipe:
    return IngestRecipe(
        slug=record.slug,
        name=record.name,
        description=record.description,
        target_kind=record.target_kind,
        config=dict(record.config),
    )


def list_all_recipes(
    custom_recipes: Sequence[RecipeRecord] | None = None,
) -> list[IngestRecipe]:
    """Lista receitas built-in seguidas das customizadas persistidas."""
    recipes: list[IngestRecipe] = list(BUILTIN_RECIPES.values())
    known = set(BUILTIN_RECIPES)
    for record in custom_recipes or ():
        if record.slug in known:
            continue
        known.add(record.slug)
        recipes.append(_custom_to_recipe(record))
    return recipes


def resolve_recipe(
    slug: str,
    custom_recipes: Sequence[RecipeRecord] | None = None,
) -> IngestRecipe:
    """Resolve uma receita por slug; desconhecida → ``ValueError``."""
    clean = str(slug or "").strip()
    for recipe in list_all_recipes(custom_recipes):
        if recipe.slug == clean:
            return recipe
    raise ValueError(f"receita desconhecida: {slug!r}")


def suggest_recipe_for_url(url: str) -> str:
    """Sugere a receita padrão conforme o tipo classificado da URL."""
    from broll_factory.pipeline.ingest import classify_url

    kind = classify_url(url)
    if kind == "video":
        return "video_smart_slice"
    if kind in ("tweet", "social"):
        return "social_full_media"
    if kind == "image":
        return "image_to_broll"
    if kind == "website":
        return "site_elegant_3d"
    if kind == "data_video":
        return "video_smart_slice"
    if kind == "data_image":
        return "image_to_broll"
    return "site_elegant_3d"


def _coerce_recipe(
    recipe: IngestRecipe | RecipeRecord | Mapping[str, object] | str,
    custom_recipes: Sequence[RecipeRecord] | None,
) -> IngestRecipe:
    if isinstance(recipe, IngestRecipe):
        return recipe
    if isinstance(recipe, RecipeRecord):
        return _custom_to_recipe(recipe)
    if isinstance(recipe, str):
        return resolve_recipe(recipe, custom_recipes)
    if isinstance(recipe, Mapping):
        raw = {str(k): v for k, v in recipe.items()}
        return IngestRecipe.model_validate(raw)
    raise ValueError(f"receita inválida: {type(recipe).__name__}")


def apply_recipe_to_ingest_kwargs(
    recipe: IngestRecipe | RecipeRecord | Mapping[str, object] | str,
    base_kwargs: Mapping[str, object] | None = None,
    base_site_config: SiteRenderConfig | Mapping[str, object] | None = None,
    *,
    custom_recipes: Sequence[RecipeRecord] | None = None,
) -> dict[str, object]:
    """Mistura config da receita sobre kwargs/site_config base de ingestão."""
    resolved = _coerce_recipe(recipe, custom_recipes)
    base: dict[str, object] = dict(base_kwargs or {})
    raw_base_site = (
        base_site_config
        if base_site_config is not None
        else base.get("site_config")
    )
    base_site: SiteRenderConfig | None
    if isinstance(raw_base_site, SiteRenderConfig):
        base_site = raw_base_site
    elif isinstance(raw_base_site, Mapping):
        base_site = SiteRenderConfig.model_validate(dict(raw_base_site))
    elif raw_base_site is None:
        base_site = None
    else:
        raise ValueError(f"site_config inválido: {type(raw_base_site).__name__}")
    applied: dict[str, object] = {
        key: value for key, value in base.items() if key != "site_config"
    }
    site_updates: dict[str, object] = {}
    recipe_config = dict(resolved.config)
    nested_site = recipe_config.get("site_config")
    if isinstance(nested_site, Mapping):
        site_updates.update(
            {str(key): value for key, value in nested_site.items()}
        )
    nested_ingest = recipe_config.get("ingest_kwargs")
    if isinstance(nested_ingest, Mapping):
        for key, value in nested_ingest.items():
            if str(key) in _INGEST_KWARG_KEYS:
                applied[str(key)] = value
    for key, value in recipe_config.items():
        if key in ("site_config", "ingest_kwargs"):
            continue
        if key in _RECIPE_SITE_FIELDS:
            site_updates[key] = value
        elif key in _SPECIAL_RECIPE_KEYS:
            continue
        elif key in _INGEST_KWARG_KEYS:
            applied[key] = value
    if base_site is not None or site_updates:
        if base_site is not None:
            merged_site = base_site.model_dump(mode="json")
            merged_site.update(site_updates)
        else:
            merged_site = dict(site_updates)
        applied["site_config"] = SiteRenderConfig.model_validate(merged_site)
    return applied


def recipe_extra_options(recipe: IngestRecipe) -> dict[str, object]:
    """Opções especiais da receita (ex.: ``news_card``/``fps``)."""
    config = cast(dict[str, Any], recipe.config)
    return {
        str(key): config[key]
        for key in _SPECIAL_RECIPE_KEYS
        if key in config
    }


_CARD_THEME_ACCENTS: dict[CardTheme, tuple[str, ...]] = {
    "dark": ("#1d9bf0", "#38bdf8", "#22c55e", "#f97316"),
    "light": ("#b45309", "#2563eb", "#0f766e", "#7c3aed"),
    "midnight": ("#a855f7", "#6366f1", "#ec4899", "#22d3ee"),
    "slate": ("#38bdf8", "#14b8a6", "#f97316", "#a3e635"),
    "paper": ("#111827", "#9f1239", "#1d4ed8", "#166534"),
    "neon": ("#22d3ee", "#a3e635", "#f472b6", "#facc15"),
    "glass": ("#22d3ee", "#818cf8", "#34d399", "#f0abfc"),
}
_CARD_ENTRY_EFFECTS: tuple[CardEntryEffect, ...] = (
    "pop_back",
    "slide_up",
    "slide_left",
    "slide_right",
    "fade_scale",
    "flip_in",
    "blur_reveal",
    "typewriter",
    "none",
)
_CARD_MOTION_EFFECTS: tuple[CardMotionEffect, ...] = (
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
)
_CARD_ENTRY_EASINGS: tuple[EasingCurve, ...] = (
    "ease_out_back",
    "ease_out_cubic",
    "ease_out_expo",
    "spring_soft",
    "ease_in_out_cubic",
)
_CARD_MOTION_EASINGS: tuple[EasingCurve, ...] = (
    "ease_in_out_sine",
    "ease_in_out_cubic",
    "ease_in_out_quint",
    "slow_fast_slow",
    "linear",
)
_SITE_SCROLL_EASINGS: tuple[EasingCurve, ...] = (
    "slow_fast_slow",
    "ease_in_out_cubic",
    "ease_in_out_quint",
    "ease_in_out_sine",
)
_SITE_CAMERA_EASINGS: tuple[EasingCurve, ...] = (
    "ease_in_out_cubic",
    "ease_in_out_quint",
    "ease_in_out_sine",
    "ease_out_cubic",
)
_SITE_WINDOW_DISTANCES: tuple[Literal["close", "medium"], ...] = (
    "close",
    "medium",
)
_WALLPAPER_PRESET_NAMES: tuple[WallpaperPreset, ...] = (
    "studio_dark",
    "midnight_mesh",
    "ocean_deep",
    "sunset_warm",
    "emerald_dark",
    "slate_grid",
    "paper_clean",
    "cyber_purple",
    "minimal_black",
    "minimal_white",
)


def randomize_card_style(seed: int | None = None) -> CardStyleConfig:
    """Gera combinação harmônica e reproduzível de estilo visual de card."""
    rng = random.Random(seed)
    preset_names = sorted(CARD_STYLE_PRESETS)
    base = CARD_STYLE_PRESETS[rng.choice(preset_names)]
    accents = _CARD_THEME_ACCENTS[base.theme]
    wallpaper_preset = rng.choice(_WALLPAPER_PRESET_NAMES)
    return base.model_copy(
        update={
            "accent_color": rng.choice(accents),
            "entry_effect": rng.choice(_CARD_ENTRY_EFFECTS),
            "motion_effect": rng.choice(_CARD_MOTION_EFFECTS),
            "entry_easing": rng.choice(_CARD_ENTRY_EASINGS),
            "motion_easing": rng.choice(_CARD_MOTION_EASINGS),
            "wallpaper": WallpaperConfig(
                mode="preset", preset=wallpaper_preset
            ),
        },
        deep=True,
    )


def randomize_site_config(
    base: SiteRenderConfig | None = None,
    seed: int | None = None,
) -> SiteRenderConfig:
    """Varia câmera/easing/zoom/wallpaper preservando o núcleo da base."""
    base_config = (
        base.model_copy(deep=True) if base is not None else SiteRenderConfig()
    )
    rng = random.Random(seed)
    return base_config.model_copy(
        update={
            "camera_preset": rng.choice(ELEGANT_SITE_PRESETS),
            "scroll_easing": rng.choice(_SITE_SCROLL_EASINGS),
            "camera_easing": rng.choice(_SITE_CAMERA_EASINGS),
            "window_distance": rng.choice(_SITE_WINDOW_DISTANCES),
            "zoom_end": round(rng.uniform(1.04, 1.10), 3),
            "wallpaper": WallpaperConfig(
                mode="preset",
                preset=rng.choice(_WALLPAPER_PRESET_NAMES),
            ),
        }
    )


def _style_preset_recipe(name: str) -> IngestRecipe:
    preset = CARD_STYLE_PRESETS[name]
    label = name.replace("_", " ").title()
    return IngestRecipe(
        slug=f"card_style_{name}",
        name=label,
        description=f"Estilo de card {label}.",
        target_kind="any",
        config={"card_style": preset.model_dump(mode="json")},
    )


def expand_style_variants(
    recipes_or_styles: (
        IngestRecipe
        | RecipeRecord
        | Mapping[str, object]
        | str
        | Sequence[IngestRecipe | RecipeRecord | Mapping[str, object] | str]
    ),
    *,
    custom_recipes: Sequence[RecipeRecord] | None = None,
) -> list[IngestRecipe]:
    """Normaliza receitas/slugs/estilos selecionados em variantes executáveis."""
    if isinstance(recipes_or_styles, (str, IngestRecipe, RecipeRecord, Mapping)):
        items: list[IngestRecipe | RecipeRecord | Mapping[str, object] | str] = [
            recipes_or_styles
        ]
    else:
        items = list(recipes_or_styles)
    variants: list[IngestRecipe] = []
    for item in items:
        if isinstance(item, str):
            clean = item.strip()
            if clean in CARD_STYLE_PRESETS:
                variants.append(_style_preset_recipe(clean))
            else:
                variants.append(resolve_recipe(clean, custom_recipes))
            continue
        variants.append(_coerce_recipe(item, custom_recipes))
    return variants


__all__ = [
    "BUILTIN_RECIPES",
    "IngestRecipe",
    "apply_recipe_to_ingest_kwargs",
    "expand_style_variants",
    "list_all_recipes",
    "randomize_card_style",
    "randomize_site_config",
    "recipe_extra_options",
    "resolve_recipe",
    "suggest_recipe_for_url",
]
