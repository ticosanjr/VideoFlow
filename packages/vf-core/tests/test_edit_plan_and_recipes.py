"""Phase 1 tests: RecipeSpec parser and EditPlan fail-closed validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from vf_core import (
    BrollIntent,
    CameraFxIntent,
    CaptionIntent,
    EditPlan,
    EditPlanViolation,
    MoGraphIntent,
    MusicIntent,
    RecipeSpec,
    RecipeSpecError,
    SfxIntent,
    VaultEnumCatalog,
    load_recipe_spec,
    validate_edit_plan,
)

ALLOWED_FX = [
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "punch_in",
    "drift_pan",
    "drop_in",
    "drop_out",
]


def _recipe_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "slug": "teste_completo",
        "name": "Teste Completo",
        "video_kind": "youtube_long",
        "aspect_preset": "landscape_16_9",
        "decup_profile": "balanced",
        "allowed_mograph_templates": [
            "tweet_card",
            "headline_card",
            "lower_third_card",
            "site_3d",
        ],
        "allowed_camera_fx": ALLOWED_FX,
    }
    payload.update(overrides)
    return payload


def _recipe(**overrides: Any) -> RecipeSpec:
    return RecipeSpec.model_validate(_recipe_payload(**overrides))


def _vault_enum(**overrides: Any) -> VaultEnumCatalog:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "tags_by_type": {
            "video": ["tema:tech", "tipo:video"],
            "image": ["tema:tech", "tipo:image"],
            "sfx": ["sfx:whoosh", "sfx:pop", "tipo:sfx"],
            "music": ["music:ambient", "tipo:music"],
        },
        "labels": ["demo"],
        "audio_ids": {
            "video": ["10:Clip Vault"],
            "image": ["11:Foto Vault"],
            "sfx": [
                "21:Whoosh",
                "22:Pop",
                "23:Click",
                "24:Riser",
            ],
            "music": ["31:Ambient"],
        },
        "updated_at_utc": "2026-01-01T00:00:00+00:00",
    }
    payload.update(overrides)
    return VaultEnumCatalog.model_validate(payload)


def _write_recipe(
    tmp_path: Path,
    payload: dict[str, Any] | str,
    body: str = "# Receita\n\nInstruções editoriais.",
    *,
    name: str = "recipe.md",
) -> Path:
    path = tmp_path / name
    if isinstance(payload, str):
        raw_json = payload
    else:
        raw_json = json.dumps(payload, ensure_ascii=False)
    path.write_text(
        f"<!-- recipe_spec:json\n{raw_json}\n-->\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def _plan(**overrides: Any) -> EditPlan:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "recipe_slug": "teste_completo",
        "aspect_preset": "landscape_16_9",
        "edited_duration_sec": 60.0,
        "brolls": [
            BrollIntent(
                slot_id="b1",
                start_sec=5.0,
                end_sec=10.0,
                source="vault_id",
                vault_asset_id=10,
                required_tags=["tema:tech"],
                query="tecnologia",
                motion="zoom_in",
                reason="ilustrar conceito",
            )
        ],
        "mographs": [
            MoGraphIntent(
                slot_id="m1",
                start_sec=12.0,
                end_sec=15.0,
                template="tweet_card",
                params={"text": "Uma frase curta de teste"},
                reason="destacar citação",
            )
        ],
        "camera_fx": [
            CameraFxIntent(
                slot_id="fx1",
                start_sec=0.0,
                end_sec=3.0,
                effect="zoom_in",
                reason="abertura",
            )
        ],
        "sfx": [
            SfxIntent(
                slot_id="s1",
                at_sec=12.2,
                vault_asset_id=21,
                required_tags=["sfx:whoosh"],
                linked_slot_id="m1",
                gain_db=-18.0,
                reason="entrada do card",
            )
        ],
        "music": [
            MusicIntent(
                slot_id="a1",
                start_sec=0.0,
                end_sec=60.0,
                vault_asset_id=31,
                required_tags=["music:ambient"],
                base_gain_db=-18.0,
                duck_gain_db=-28.0,
                loop=True,
            )
        ],
        "captions": CaptionIntent(
            enabled=True,
            mode="smart",
            safe_area_enforced=True,
        ),
    }
    payload.update(overrides)
    return EditPlan.model_validate(payload)


def _codes(violations: list[EditPlanViolation]) -> set[str]:
    return {violation.code for violation in violations}


def test_load_recipe_spec_reads_json_block_and_markdown_body(tmp_path: Path) -> None:
    path = _write_recipe(
        tmp_path,
        _recipe_payload(editorial_instructions_md="ignorado"),
        body="# Título\n\nCorte pausas longas e mantenha ritmo.",
    )
    spec = load_recipe_spec(path)
    assert spec.slug == "teste_completo"
    assert spec.name == "Teste Completo"
    assert spec.video_kind == "youtube_long"
    assert spec.aspect_preset == "landscape_16_9"
    assert spec.decup_profile == "balanced"
    assert spec.allowed_mograph_templates == [
        "tweet_card",
        "headline_card",
        "lower_third_card",
        "site_3d",
    ]
    assert spec.allowed_camera_fx == ALLOWED_FX
    assert spec.editorial_instructions_md == (
        "# Título\n\nCorte pausas longas e mantenha ritmo."
    )
    assert spec.schema_version == 1


def test_load_recipe_spec_fails_closed_on_missing_or_invalid_block(
    tmp_path: Path,
) -> None:
    no_block = tmp_path / "no_block.md"
    no_block.write_text("# Receita sem metadados\n", encoding="utf-8")
    with pytest.raises(RecipeSpecError, match="missing_recipe_spec_block"):
        load_recipe_spec(no_block)

    unterminated = tmp_path / "unterminated.md"
    unterminated.write_text(
        '<!-- recipe_spec:json\n{"slug": "x"}\n',
        encoding="utf-8",
    )
    with pytest.raises(RecipeSpecError, match="unterminated_recipe_spec_block"):
        load_recipe_spec(unterminated)

    invalid_json = _write_recipe(tmp_path, '{"slug": "x",}', name="invalid.md")
    with pytest.raises(RecipeSpecError, match="invalid_recipe_spec_json"):
        load_recipe_spec(invalid_json)

    non_object = _write_recipe(tmp_path, '["slug", "x"]', name="array.md")
    with pytest.raises(RecipeSpecError, match="root must be an object"):
        load_recipe_spec(non_object)

    with pytest.raises(RecipeSpecError, match="recipe_not_found"):
        load_recipe_spec(tmp_path / "missing.md")


def test_recipe_spec_rejects_extra_fields_and_invalid_values(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        _recipe(unexpected=True)
    with pytest.raises(ValidationError):
        _recipe(slug="Slug Inválido")
    with pytest.raises(ValidationError):
        _recipe(slug="a")
    with pytest.raises(ValidationError):
        _recipe(video_kind="podcast")
    with pytest.raises(ValidationError):
        _recipe(decup_profile="turbo")
    with pytest.raises(ValidationError):
        _recipe(broll_duration_sec=(5.0, 2.0))
    with pytest.raises(ValidationError):
        _recipe(broll_cadence_sec=(-1.0, 10.0))
    with pytest.raises(ValidationError):
        _recipe(broll_coverage_target=(0.8, 0.2))
    with pytest.raises(ValidationError):
        _recipe(broll_coverage_target=(0.0, 1.5))
    with pytest.raises(ValidationError):
        _recipe(mograph_duration_sec=(4.0, 3.0))
    with pytest.raises(ValidationError):
        _recipe(mograph_cadence_sec=(30.0, 10.0))
    with pytest.raises(ValidationError):
        _recipe(camera_fx_cadence_sec=(20.0, 5.0))
    with pytest.raises(ValidationError):
        _recipe(allowed_camera_fx=["zoom_in", "spin_360"])
    with pytest.raises(ValidationError):
        _recipe(music_base_gain_db=-20.0, music_duck_gain_db=-10.0)
    path = _write_recipe(
        tmp_path,
        _recipe_payload(surprise=1),
        name="bad_schema.md",
    )
    with pytest.raises(ValidationError):
        load_recipe_spec(path)


def test_broll_vault_id_requires_asset_id() -> None:
    with pytest.raises(ValidationError, match="vault_asset_id"):
        BrollIntent(
            slot_id="b1",
            start_sec=1.0,
            end_sec=4.0,
            source="vault_id",
            query="tech",
            motion="zoom_in",
            reason="teste",
        )
    intent = BrollIntent(
        slot_id="b1",
        start_sec=1.0,
        end_sec=4.0,
        source="b_roll_source",
        reason="pool local",
    )
    assert intent.vault_asset_id is None


def test_valid_edit_plan_has_no_violations() -> None:
    violations = validate_edit_plan(_plan(), _recipe(), _vault_enum(), 60.0)
    assert violations == []


def test_rule_1_intervals_must_be_valid_and_inside_duration() -> None:
    plan = _plan(
        brolls=[
            BrollIntent(
                slot_id="b1",
                start_sec=70.0,
                end_sec=75.0,
                source="vault_id",
                vault_asset_id=10,
                required_tags=["tema:tech"],
                reason="fora",
            )
        ],
        camera_fx=[
            CameraFxIntent(
                slot_id="fx1",
                start_sec=5.0,
                end_sec=4.0,
                effect="zoom_in",
                reason="invertido",
            )
        ],
        sfx=[
            SfxIntent(
                slot_id="s1",
                at_sec=61.0,
                vault_asset_id=21,
                required_tags=["sfx:whoosh"],
                reason="fora",
            )
        ],
    )
    codes = _codes(validate_edit_plan(plan, _recipe(), _vault_enum(), 60.0))
    assert "interval_out_of_bounds" in codes
    assert "interval_invalid_bounds" in codes


def test_rule_2_overlaps_are_reported_per_track() -> None:
    recipe = _recipe()
    vault = _vault_enum()
    plans = [
        _plan(
            brolls=[
                BrollIntent(
                    slot_id="b1",
                    start_sec=5.0,
                    end_sec=8.0,
                    source="vault_id",
                    vault_asset_id=10,
                    query="a",
                    motion="zoom_in",
                    reason="a",
                ),
                BrollIntent(
                    slot_id="b2",
                    start_sec=7.0,
                    end_sec=10.0,
                    source="vault_id",
                    vault_asset_id=11,
                    query="b",
                    motion="zoom_in",
                    reason="b",
                ),
            ],
            mographs=[],
        ),
        _plan(
            brolls=[],
            mographs=[
                MoGraphIntent(
                    slot_id="m1",
                    start_sec=12.0,
                    end_sec=15.0,
                    template="tweet_card",
                    reason="a",
                ),
                MoGraphIntent(
                    slot_id="m2",
                    start_sec=14.0,
                    end_sec=17.0,
                    template="headline_card",
                    reason="b",
                ),
            ],
        ),
        _plan(
            brolls=[],
            mographs=[],
            camera_fx=[
                CameraFxIntent(
                    slot_id="fx1",
                    start_sec=0.0,
                    end_sec=3.0,
                    effect="zoom_in",
                    reason="a",
                ),
                CameraFxIntent(
                    slot_id="fx2",
                    start_sec=2.0,
                    end_sec=5.0,
                    effect="zoom_out",
                    reason="b",
                ),
            ],
        ),
        _plan(
            brolls=[],
            mographs=[],
            camera_fx=[],
            music=[
                MusicIntent(
                    slot_id="a1",
                    start_sec=0.0,
                    end_sec=30.0,
                    vault_asset_id=31,
                    required_tags=["music:ambient"],
                    base_gain_db=-18.0,
                    duck_gain_db=-28.0,
                ),
                MusicIntent(
                    slot_id="a2",
                    start_sec=20.0,
                    end_sec=50.0,
                    vault_asset_id=31,
                    required_tags=["music:ambient"],
                    base_gain_db=-18.0,
                    duck_gain_db=-28.0,
                ),
            ],
        ),
    ]
    expected = {
        "track_overlap_v2",
        "track_overlap_v4",
        "track_overlap_v1",
        "track_overlap_a3",
    }
    found: set[str] = set()
    for plan in plans:
        found |= _codes(validate_edit_plan(plan, recipe, vault, 60.0))
    assert expected <= found


def test_rule_3_camera_fx_cannot_be_fully_hidden_by_fullscreen_broll() -> None:
    recipe = _recipe()
    vault = _vault_enum()
    hidden = _plan(
        brolls=[
            BrollIntent(
                slot_id="b1",
                start_sec=0.0,
                end_sec=8.0,
                source="vault_id",
                vault_asset_id=10,
                required_tags=["tema:tech"],
                query="b",
                motion="zoom_in",
                reason="fullscreen",
            )
        ],
        mographs=[],
        camera_fx=[
            CameraFxIntent(
                slot_id="fx1",
                start_sec=1.0,
                end_sec=4.0,
                effect="zoom_in",
                reason="invisível",
            )
        ],
        sfx=[],
        music=[],
    )
    violations = validate_edit_plan(hidden, recipe, vault, 60.0)
    assert "camera_fx_hidden_by_broll" in _codes(violations)

    with_pip = hidden.model_copy(
        update={
            "brolls": [
                hidden.brolls[0].model_copy(update={"pip_narrator": True})
            ]
        }
    )
    assert "camera_fx_hidden_by_broll" not in _codes(
        validate_edit_plan(with_pip, recipe, vault, 60.0)
    )


def test_rule_4_flags_and_duration_ranges() -> None:
    recipe = _recipe(
        broll_enabled=False,
        mograph_enabled=False,
        sfx_enabled=False,
        music_enabled=False,
    )
    violations = validate_edit_plan(_plan(), recipe, _vault_enum(), 60.0)
    codes = _codes(violations)
    assert {"broll_disabled", "mograph_disabled", "sfx_disabled", "music_disabled"} <= codes

    short_recipe = _recipe(
        broll_duration_sec=(2.5, 5.0),
        mograph_duration_sec=(2.5, 4.0),
    )
    plan = _plan(
        brolls=[
            BrollIntent(
                slot_id="b1",
                start_sec=5.0,
                end_sec=10.5,
                source="vault_id",
                vault_asset_id=10,
                required_tags=["tema:tech"],
                reason="longo",
            )
        ],
        mographs=[
            MoGraphIntent(
                slot_id="m1",
                start_sec=12.0,
                end_sec=13.0,
                template="tweet_card",
                reason="curto",
            )
        ],
    )
    codes = _codes(validate_edit_plan(plan, short_recipe, _vault_enum(), 60.0))
    assert "broll_duration_out_of_range" in codes
    assert "mograph_duration_out_of_range" in codes


def test_rule_5_templates_and_effects_must_be_allowed() -> None:
    plan = _plan(
        brolls=[],
        mographs=[
            MoGraphIntent(
                slot_id="m1",
                start_sec=12.0,
                end_sec=15.0,
                template="forbidden_card",
                params={},
                reason="template proibido",
            )
        ],
        camera_fx=[
            CameraFxIntent(
                slot_id="fx1",
                start_sec=0.0,
                end_sec=3.0,
                effect="drop_in",
                reason="efeito fora da lista",
            )
        ],
        music=[],
    )
    recipe = _recipe(allowed_camera_fx=["zoom_in", "zoom_out"])
    codes = _codes(validate_edit_plan(plan, recipe, _vault_enum(), 60.0))
    assert "mograph_template_not_allowed" in codes
    assert "camera_fx_effect_not_allowed" in codes


def test_rule_6_tags_and_asset_ids_must_exist_in_vault_enum() -> None:
    plan = _plan(
        brolls=[
            BrollIntent(
                slot_id="b1",
                start_sec=5.0,
                end_sec=10.0,
                source="vault_id",
                vault_asset_id=999,
                required_tags=["tema:inventada"],
                reason="tag inválida",
            )
        ],
        mographs=[],
        sfx=[
            SfxIntent(
                slot_id="s1",
                at_sec=12.0,
                vault_asset_id=999,
                required_tags=["sfx:inventado"],
                reason="id inválido",
            )
        ],
        music=[
            MusicIntent(
                slot_id="a1",
                start_sec=0.0,
                end_sec=60.0,
                vault_asset_id=999,
                required_tags=["music:inventada"],
                base_gain_db=-18.0,
                duck_gain_db=-28.0,
            )
        ],
    )
    violations = validate_edit_plan(plan, _recipe(), _vault_enum(), 60.0)
    codes = _codes(violations)
    assert "tag_not_in_vault_enum" in codes
    assert "asset_not_in_vault_enum" in codes
    tag_violation = next(
        violation
        for violation in violations
        if violation.code == "tag_not_in_vault_enum"
    )
    assert "tema:tech" in tag_violation.fix_hint or "sfx:whoosh" in tag_violation.fix_hint


def test_rule_7_sfx_cooldown_and_min_gap() -> None:
    recipe = _recipe(sfx_cooldown_uses=3, sfx_min_gap_sec=3.0)
    vault = _vault_enum()
    cooldown_plan = _plan(
        brolls=[],
        mographs=[],
        camera_fx=[],
        music=[],
        sfx=[
            SfxIntent(
                slot_id="s1",
                at_sec=12.0,
                vault_asset_id=21,
                required_tags=["sfx:whoosh"],
                reason="1",
            ),
            SfxIntent(
                slot_id="s2",
                at_sec=16.0,
                vault_asset_id=22,
                required_tags=["sfx:pop"],
                reason="2",
            ),
            SfxIntent(
                slot_id="s3",
                at_sec=20.0,
                vault_asset_id=23,
                required_tags=["sfx:whoosh"],
                reason="3",
            ),
            SfxIntent(
                slot_id="s4",
                at_sec=24.0,
                vault_asset_id=21,
                required_tags=["sfx:whoosh"],
                reason="4",
            ),
        ],
    )
    codes = _codes(validate_edit_plan(cooldown_plan, recipe, vault, 60.0))
    assert "sfx_cooldown_violated" in codes

    relaxed_recipe = _recipe(sfx_cooldown_uses=4, sfx_min_gap_sec=3.0)
    codes = _codes(validate_edit_plan(cooldown_plan, relaxed_recipe, vault, 60.0))
    assert "sfx_cooldown_violated" not in codes

    gap_plan = _plan(
        brolls=[],
        mographs=[],
        camera_fx=[],
        music=[],
        sfx=[
            SfxIntent(
                slot_id="s1",
                at_sec=12.0,
                vault_asset_id=21,
                required_tags=["sfx:whoosh"],
                reason="1",
            ),
            SfxIntent(
                slot_id="s2",
                at_sec=13.0,
                vault_asset_id=22,
                required_tags=["sfx:pop"],
                reason="2",
            ),
        ],
    )
    codes = _codes(validate_edit_plan(gap_plan, recipe, vault, 60.0))
    assert "sfx_min_gap_violated" in codes


def test_rule_8_mograph_reading_time() -> None:
    fourteen_words = " ".join(["palavra"] * 14)
    plan = _plan(
        brolls=[],
        camera_fx=[],
        sfx=[],
        music=[],
        mographs=[
            MoGraphIntent(
                slot_id="m1",
                start_sec=12.0,
                end_sec=13.5,
                template="tweet_card",
                params={"text": fourteen_words},
                reason="14 palavras em 1.5s",
            )
        ],
    )
    recipe = _recipe(mograph_duration_sec=(1.0, 6.0))
    violations = validate_edit_plan(plan, recipe, _vault_enum(), 60.0)
    assert "insufficient_reading_time" in _codes(violations)

    sufficient = plan.model_copy(
        update={
            "mographs": [
                plan.mographs[0].model_copy(
                    update={"start_sec": 12.0, "end_sec": 16.5}
                )
            ]
        }
    )
    assert "insufficient_reading_time" not in _codes(
        validate_edit_plan(sufficient, recipe, _vault_enum(), 60.0)
    )


def test_captions_safe_area_and_extra_fields_fail_closed() -> None:
    plan = _plan(
        captions=CaptionIntent(
            enabled=True,
            mode="smart",
            safe_area_enforced=False,
        )
    )
    assert "safe_area_not_enforced" in _codes(
        validate_edit_plan(plan, _recipe(), _vault_enum(), 60.0)
    )
    with pytest.raises(ValidationError):
        EditPlan.model_validate({"recipe_slug": "x", "unexpected": 1})
    with pytest.raises(ValidationError):
        BrollIntent.model_validate(
            {
                "slot_id": "b1",
                "start_sec": 0,
                "end_sec": 2,
                "source": "b_roll_source",
                "surprise": True,
            }
        )

def test_broll_vault_tags_allows_query_only_with_empty_vault_enum() -> None:
    empty_enum = _vault_enum(
        tags_by_type={
            "video": [],
            "image": [],
            "sfx": [],
            "music": [],
        },
        labels=[],
        audio_ids={"sfx": [], "music": []},
    )
    query_only = _plan(
        brolls=[
            BrollIntent(
                slot_id="bq",
                start_sec=5.0,
                end_sec=10.0,
                source="vault_tags",
                required_tags=[],
                query="city street at night",
                motion="zoom_in",
                reason="fallback externo",
            )
        ],
        sfx=[],
        music=[],
    )
    assert validate_edit_plan(query_only, _recipe(), empty_enum, 60.0) == []

    empty_both = _plan(
        brolls=[
            BrollIntent(
                slot_id="bq",
                start_sec=5.0,
                end_sec=10.0,
                source="vault_tags",
                required_tags=[],
                query="",
                motion="zoom_in",
                reason="sem consulta",
            )
        ],
        sfx=[],
        music=[],
    )
    codes = _codes(
        validate_edit_plan(empty_both, _recipe(), empty_enum, 60.0)
    )
    assert "empty_broll_query_and_tags" in codes

    invented_tag = _plan(
        brolls=[
            BrollIntent(
                slot_id="bq",
                start_sec=5.0,
                end_sec=10.0,
                source="vault_tags",
                required_tags=["tema:fantasma"],
                query="city street at night",
                motion="zoom_in",
                reason="tag inventada",
            )
        ],
        sfx=[],
        music=[],
    )
    invented_codes = _codes(
        validate_edit_plan(invented_tag, _recipe(), empty_enum, 60.0)
    )
    assert "tag_not_in_vault_enum" in invented_codes


def test_broll_intent_kind_contract_is_strict_and_camera_fx_overlap_fails() -> None:
    for kind in ("video", "image", "auto"):
        intent = BrollIntent(
            slot_id=f"b-{kind}",
            start_sec=1.0,
            end_sec=4.0,
            source="vault_tags",
            kind=kind,
            query="tecnologia",
            reason="tipo explícito",
        )
        assert intent.kind == kind

    default_intent = BrollIntent(
        slot_id="b-default",
        start_sec=1.0,
        end_sec=4.0,
        source="vault_tags",
        query="tecnologia",
        reason="default",
    )
    assert default_intent.kind == "auto"

    with pytest.raises(ValidationError):
        BrollIntent(
            slot_id="b-invalid",
            start_sec=1.0,
            end_sec=4.0,
            source="vault_tags",
            kind="invalid",  # type: ignore[arg-type]
            query="tecnologia",
        )
    with pytest.raises(ValidationError):
        BrollIntent(
            slot_id="b-extra",
            start_sec=1.0,
            end_sec=4.0,
            source="vault_tags",
            kind="video",
            query="tecnologia",
            surprise=True,
        )

    overlap = _plan(
        brolls=[],
        mographs=[],
        camera_fx=[
            CameraFxIntent(
                slot_id="fx1",
                start_sec=0.0,
                end_sec=3.0,
                effect="zoom_in",
                reason="a",
            ),
            CameraFxIntent(
                slot_id="fx2",
                start_sec=2.5,
                end_sec=5.0,
                effect="zoom_out",
                reason="b",
            ),
        ],
    )
    assert "track_overlap_v1" in _codes(
        validate_edit_plan(overlap, _recipe(), _vault_enum(), 60.0)
    )
