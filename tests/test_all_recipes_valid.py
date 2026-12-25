"""Phase 2 tests: canonical recipes carry valid structured RecipeSpec blocks."""

from __future__ import annotations

from pathlib import Path

from vf_core import RecipeSpec, load_recipe_spec

ROOT = Path(__file__).resolve().parents[1]
RECIPES_DIR = ROOT / "recipes"


def _load_recipes() -> dict[str, RecipeSpec]:
    paths = sorted(RECIPES_DIR.glob("*.md"))
    assert paths, "recipes/ must contain Markdown recipes"
    loaded: dict[str, RecipeSpec] = {}
    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert text.startswith("<!-- recipe_spec:json"), path.name
        loaded[path.name] = load_recipe_spec(path)
    return loaded


def _mograph_template_catalog() -> set[str]:
    from vf_mograph.cards_engine.cards import CARD_REGISTRY
    from vf_mograph.templates import list_templates

    native = {str(item["name"]) for item in list_templates()}
    card_kinds = {str(kind) for kind in CARD_REGISTRY}
    card_aliases = {
        str(info.template_name).removesuffix(".html")
        for info in CARD_REGISTRY.values()
    }
    card_aliases.update(f"{kind}_card" for kind in card_kinds)
    return native | card_kinds | card_aliases | {"site_3d"}


def _camera_fx_catalog() -> set[str]:
    from typing import get_args

    from vf_mograph.models import CameraFxKind

    return {str(item) for item in get_args(CameraFxKind)}


def test_all_recipe_allowed_mograph_templates_exist_in_vf_mograph_catalog() -> None:
    catalog = _mograph_template_catalog()
    recipes = _load_recipes()
    invalid: list[str] = []
    for filename, spec in recipes.items():
        for template in spec.allowed_mograph_templates:
            if template not in catalog:
                invalid.append(f"{filename}: {template}")
    assert not invalid, (
        "allowed_mograph_templates inexistentes no catálogo do vf-mograph: "
        + ", ".join(invalid)
    )


def test_all_recipe_allowed_camera_fx_exist_in_vf_mograph_catalog() -> None:
    catalog = _camera_fx_catalog()
    recipes = _load_recipes()
    invalid: list[str] = []
    for filename, spec in recipes.items():
        for effect in spec.allowed_camera_fx:
            if effect not in catalog:
                invalid.append(f"{filename}: {effect}")
    assert not invalid, (
        "allowed_camera_fx inexistentes no catálogo do vf-mograph: "
        + ", ".join(invalid)
    )


def test_all_recipes_parse_with_unique_slugs_and_editorial_body() -> None:
    recipes = _load_recipes()
    assert len(recipes) == 18
    assert "testar_vf_decup.md" in recipes
    assert "long_dark_full_broll.md" in recipes
    assert "long_broll_narrator_overlay.md" in recipes
    assert "long_dynamic_ready_16x9.md" in recipes
    slugs = [spec.slug for spec in recipes.values()]
    assert len(slugs) == len(set(slugs))
    for filename, spec in recipes.items():
        assert spec.schema_version == 1
        assert spec.slug == Path(filename).stem
        assert spec.editorial_instructions_md.strip(), filename
        body_lines = spec.editorial_instructions_md.splitlines()
        assert len(body_lines) <= 60, filename
        assert len(spec.allowed_camera_fx) == len(set(spec.allowed_camera_fx))
        if not spec.mograph_enabled:
            assert spec.allowed_mograph_templates == []
        if not spec.camera_fx_enabled:
            assert spec.allowed_camera_fx == []
        if not spec.broll_enabled:
            assert spec.broll_coverage_target == (0.0, 0.0)


def test_short_recipes_use_portrait_aggressive_and_short_formats() -> None:
    recipes = _load_recipes()
    short_files = [
        name
        for name in recipes
        if name.startswith("short") or name == "shorts.md"
    ]
    assert short_files
    for filename in short_files:
        spec = recipes[filename]
        assert spec.aspect_preset == "portrait_9_16", filename
        assert spec.decup_profile == "aggressive", filename
        assert spec.broll_duration_sec == (1.5, 4.0), filename
        assert spec.mograph_duration_sec == (1.8, 3.5), filename


def test_recipe_style_invariants_match_plan() -> None:
    recipes = _load_recipes()

    for filename in ("paula_simples.md", "aula_limpa.md"):
        spec = recipes[filename]
        assert spec.broll_enabled is False, filename
        assert spec.camera_fx_enabled is True, filename
        assert {"zoom_in", "zoom_out", "punch_in"} <= set(spec.allowed_camera_fx)
        assert spec.captions_mode == "smart", filename

    for filename in ("paula_full.md", "youtube.md"):
        spec = recipes[filename]
        assert spec.broll_enabled is True, filename
        assert spec.mograph_enabled is True, filename
        assert spec.allow_site_3d is True, filename
        assert spec.sfx_enabled is True, filename
        assert spec.music_enabled is True, filename
        assert spec.aspect_preset == "landscape_16_9", filename
        assert spec.decup_profile == "conservative", filename

    for filename in ("dark_channel.md", "short_dark.md"):
        spec = recipes[filename]
        assert spec.hide_v1 is True, filename
        assert spec.broll_coverage_target == (0.90, 1.0), filename
        assert spec.allow_pip_narrator is False, filename

    completo = recipes["teste_completo.md"]
    assert completo.broll_enabled is True
    assert completo.mograph_enabled is True
    assert completo.allow_site_3d is True
    assert completo.sfx_enabled is True
    assert completo.music_enabled is True
    assert completo.allow_pip_narrator is True
    assert completo.captions_mode != "off"
    assert completo.broll_cadence_sec == (4.0, 8.0)
    assert completo.mograph_cadence_sec == (4.0, 8.0)
    assert completo.camera_fx_cadence_sec == (4.0, 8.0)
    assert set(completo.allowed_camera_fx) == _camera_fx_catalog()
    assert len(completo.allowed_camera_fx) == 15
    assert {
        "lower_third",
        "stat_card",
        "metric_grid",
        "list_timeline",
        "comparison",
        "quote",
        "headline",
        "code_card",
        "chart_card",
        "chapter_title",
        "site_3d",
    } <= set(completo.allowed_mograph_templates)

    decupar = recipes["decupar.md"]
    assert decupar.broll_enabled is False
    assert decupar.mograph_enabled is False
    assert decupar.camera_fx_enabled is False
    assert decupar.sfx_enabled is False
    assert decupar.music_enabled is False
    assert decupar.captions_mode == "off"


def test_phase5_full_cover_style_recipes_contract() -> None:
    recipes = _load_recipes()
    dark = recipes["long_dark_full_broll.md"]
    assert dark.slug == "long_dark_full_broll"
    assert dark.video_kind == "dark_faceless"
    assert dark.aspect_preset == "landscape_16_9"
    assert dark.decup_profile == "balanced"
    assert dark.hide_v1 is True
    assert dark.pip_mode == "none"
    assert dark.caption_preset == "obsidian_amber"
    assert dark.allow_pip_narrator is False
    assert dark.broll_enabled is True
    assert dark.broll_coverage_target == (1.0, 1.0)
    assert dark.mograph_enabled is True
    assert dark.camera_fx_enabled is False
    assert dark.sfx_enabled is True
    assert dark.music_enabled is True
    assert dark.captions_mode == "smart"

    overlay = recipes["long_broll_narrator_overlay.md"]
    assert overlay.slug == "long_broll_narrator_overlay"
    assert overlay.video_kind == "youtube_long"
    assert overlay.aspect_preset == "landscape_16_9"
    assert overlay.decup_profile == "balanced"
    assert overlay.hide_v1 is False
    assert overlay.pip_mode == "always"
    assert overlay.caption_preset == "royal_electric"
    assert overlay.allow_pip_narrator is True
    assert overlay.broll_enabled is True
    assert overlay.broll_coverage_target == (1.0, 1.0)
    assert overlay.mograph_enabled is True
    assert overlay.camera_fx_enabled is False
    assert overlay.sfx_enabled is True
    assert overlay.music_enabled is True
    assert overlay.captions_mode == "smart"

    dynamic = recipes["long_dynamic_ready_16x9.md"]
    assert dynamic.slug == "long_dynamic_ready_16x9"
    assert dynamic.video_kind == "youtube_long"
    assert dynamic.aspect_preset == "landscape_16_9"
    assert dynamic.hide_v1 is False
    assert dynamic.pip_mode == "auto"
    assert dynamic.caption_preset == "editorial_gold"
    assert dynamic.allow_pip_narrator is True
    assert dynamic.broll_enabled is True
    assert dynamic.broll_duration_sec == (4.0, 8.0)
    assert dynamic.broll_coverage_target[0] < 0.99
    assert dynamic.mograph_enabled is True
    assert dynamic.mograph_duration_sec == (4.0, 6.5)
    assert dynamic.mograph_cadence_sec == (18.0, 42.0)
    assert dynamic.camera_fx_enabled is True
    assert len(dynamic.allowed_camera_fx) == 9
    assert dynamic.sfx_enabled is True
    assert dynamic.sfx_min_gap_sec >= 10.0
    assert dynamic.music_enabled is True
    assert dynamic.captions_mode == "smart"
