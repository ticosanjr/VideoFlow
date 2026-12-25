"""Deterministic characterization baseline for vf-orchestrator pre-hardening.

Pure in-memory tests (plus tmp_path files for candidate hashing); no FFmpeg,
no network and no worker subprocesses.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import pytest

from vf_core.edit_plan import (
    BrollIntent,
    CameraFxIntent,
    CaptionIntent,
    EditPlan,
    MoGraphIntent,
    MusicIntent,
    SfxIntent,
)
from vf_core.profiles import ChannelProfile
from vf_core.recipe_spec import RecipeSpec
from vf_orchestrator import cli, models, plan_translator, runner


@pytest.fixture(autouse=True)
def _isolate_vf_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("VF_LLM_"):
            monkeypatch.delenv(key, raising=False)


def _json_hash(payload: object) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sample_plan_bundle() -> tuple[
    EditPlan,
    RecipeSpec,
    ChannelProfile,
]:
    plan = EditPlan(
        recipe_slug="youtube",
        aspect_preset="landscape_16_9",
        edited_duration_sec=10.0,
        brolls=[
            BrollIntent(
                slot_id="slot1",
                start_sec=1.0,
                end_sec=3.0,
                source="vault_tags",
                kind="video",
                required_tags=["tech"],
                query="ai",
                motion="zoom_in",
                pip_narrator=True,
                pip_corner="top_left",
                transition_in="fade_in",
                transition_out="fade_out",
                reason="test",
            )
        ],
        mographs=[
            MoGraphIntent(
                slot_id="mg1",
                start_sec=4.0,
                end_sec=7.0,
                template="kpi_counter",
                params={"value_to": 42, "label": "Receita"},
                dock="bottom",
                alpha=True,
                sync_sfx_tag="pop",
                reason="test",
            )
        ],
        camera_fx=[
            CameraFxIntent(
                slot_id="fx1",
                start_sec=8.0,
                end_sec=9.5,
                effect="zoom_in",
                intensity=1.2,
                reason="punch",
            )
        ],
        sfx=[
            SfxIntent(
                slot_id="sfx1",
                at_sec=4.0,
                vault_asset_id=12,
                required_tags=["whoosh"],
                linked_slot_id="mg1",
                gain_db=-12.0,
                reason="sync",
            )
        ],
        music=[
            MusicIntent(
                slot_id="mus1",
                start_sec=0.0,
                end_sec=10.0,
                vault_asset_id=5,
                required_tags=["lofi"],
                base_gain_db=-20.0,
                duck_gain_db=-30.0,
                loop=True,
            )
        ],
        captions=CaptionIntent(
            enabled=True,
            mode="smart",
            safe_area_enforced=True,
            style_rotation=["karaoke"],
            size_rotation=["media"],
        ),
    )
    recipe = RecipeSpec(
        slug="youtube",
        name="YouTube",
        video_kind="youtube_long",
        allowed_mograph_templates=["kpi_counter", "quote_card"],
        allowed_camera_fx=["zoom_in", "punch_in"],
    )
    profile = ChannelProfile(
        name="canal",
        speaker_x_hint=0.3,
        broll_coverage_mode="dense",
        broll_slots_per_45s=3,
    )
    return plan, recipe, profile


def test_studio_run_spec_normalization_and_primary_input_baseline() -> None:
    spec = models.StudioRunSpec(
        mode="batch",
        decup_engine="ab",
        ab_primary="vf_decup",
        stages=["render", "motion", "cut", "decupagem", "final"],
        inputs=[
            {"path": "b.mp4", "role": "b_roll_source"},
            {"path": "a.mp4", "role": "a_roll"},
            {"path": "c.mp4"},
        ],
        narrator_pip_corner="top-left",
    )
    assert spec.mode == "batch_independent"
    assert spec.decup_engine == "ab"
    assert spec.ab_primary == "vf_decup"
    assert spec.stages == ["finalize", "mograph", "decup"]
    assert spec.ordered_stages() == ["decup", "mograph", "finalize"]
    assert spec.narrator_pip_corner == "top_left"
    assert [item.model_dump() for item in spec.inputs] == [
        {
            "path": "b.mp4",
            "role": "b_roll_source",
            "label": "",
            "start_sec": 0.0,
            "end_sec": None,
        },
        {
            "path": "a.mp4",
            "role": "a_roll",
            "label": "",
            "start_sec": 0.0,
            "end_sec": None,
        },
        {
            "path": "c.mp4",
            "role": "a_roll",
            "label": "",
            "start_sec": 0.0,
            "end_sec": None,
        },
    ]
    assert spec.primary_input().model_dump() == {
        "path": "a.mp4",
        "role": "a_roll",
        "label": "",
        "start_sec": 0.0,
        "end_sec": None,
    }

    fallback_primary = models.StudioRunSpec(
        inputs=[{"path": "only.mp4", "role": "b_roll_source"}]
    )
    assert fallback_primary.primary_input().path == "only.mp4"
    assert fallback_primary.primary_input().role == "b_roll_source"

    for raw_mode, expected_mode in (
        ("single", "single"),
        ("batch_independent", "batch_independent"),
        ("multi_source", "multi_source"),
        ("short_from_long", "short_from_long"),
        ("short_standalone", "short_standalone"),
    ):
        item = models.StudioRunSpec(
            mode=raw_mode,
            inputs=[{"path": "a.mp4"}],
        )
        assert item.mode == expected_mode
    for corner in ("auto", ""):
        assert (
            models.StudioRunSpec(
                inputs=[{"path": "a.mp4"}],
                narrator_pip_corner=corner,
            ).narrator_pip_corner
            == "bottom_right"
        )
    assert (
        models.StudioRunSpec(
            inputs=[{"path": "a.mp4"}],
            decup_engine="vf_decup",
        ).decup_engine
        == "vf_decup"
    )
    assert (
        models.StudioRunSpec(
            inputs=[{"path": "a.mp4"}],
            decup_engine="ab",
        ).decup_engine
        == "ab"
    )


def test_plan_translator_and_recipe_coverage_baseline() -> None:
    plan, recipe, profile = _sample_plan_bundle()
    assert _json_hash(
        plan_translator.to_broll_payload(
            plan,
            recipe=recipe,
            profile=profile,
        )
    ) == "0bf7fb255b1e562878a37bed9df92865c36ba7421be1073bdf8bf6cf80f65365"
    assert _json_hash(
        plan_translator.to_mograph_payload(
            plan,
            recipe=recipe,
            profile=profile,
        )
    ) == "952560f47fcbdebb4530ae3822906af9a0440ffc8abb3a439f1a1df0010e1c79"
    assert _json_hash(
        plan_translator.to_audio_payload(
            plan,
            recipe=recipe,
            profile=profile,
        )
    ) == "fba18150b446943e9622b3e392c18598c37d04b8f522a6116646d2b9a7888784"
    assert _json_hash(
        plan_translator.to_captions_payload(
            plan,
            recipe=recipe,
            profile=profile,
        )
    ) == "c18c6f857e20de5e0ded7f0d1270ebb2489d82901bce2687cfec16dd57587edf"

    template_cases = {
        "kpi_counter": ("template", "kpi_counter"),
        "card:stat": ("", ""),
        "stat": ("card", "stat"),
        "lower_third": ("card", "lower_third"),
        "site_3d": ("site_3d", "site_3d"),
        "video:foo": ("", ""),
        "unknown": ("", ""),
    }
    for template, expected in template_cases.items():
        assert plan_translator.resolve_mograph_template(template) == expected

    assert plan_translator.recipe_full_broll_coverage(None, None) is False
    assert plan_translator.recipe_full_broll_coverage(recipe, profile) is False
    target_recipe = recipe.model_copy(
        update={"broll_coverage_target": (0.99, 1.0)}
    )
    assert (
        plan_translator.recipe_full_broll_coverage(target_recipe) is True
    )
    near_recipe = recipe.model_copy(
        update={"broll_coverage_target": (0.98, 0.99)}
    )
    assert plan_translator.recipe_full_broll_coverage(near_recipe) is False
    for mode, expected in (
        ("off", False),
        ("sparse", False),
        ("dense", False),
        ("full_cover", True),
    ):
        mode_profile = ChannelProfile(
            name="canal",
            broll_coverage_mode=mode,
        )
        assert (
            plan_translator.recipe_full_broll_coverage(None, mode_profile)
            is expected
        )


def test_broll_candidate_selection_baseline(tmp_path: Path) -> None:
    same_a = tmp_path / "a.mp4"
    same_b = tmp_path / "b.mp4"
    unique_a = tmp_path / "c.mp4"
    unique_b = tmp_path / "d.mp4"
    image = tmp_path / "e.png"
    same_a.write_bytes(b"same-content")
    same_b.write_bytes(b"same-content")
    unique_a.write_bytes(b"unique-a")
    unique_b.write_bytes(b"unique-b")
    image.write_bytes(b"image")

    cand_a = {
        "candidate_id": "cid-a",
        "asset_id": 11,
        "local_path": str(same_a),
        "kind": "video",
        "source_url": "https://example.com/a",
    }
    cand_b = {
        "candidate_id": "cid-b",
        "asset_id": 22,
        "local_path": str(same_b),
        "kind": "video",
        "source_url": "https://example.com/b",
    }
    cand_c = {
        "candidate_id": "cid-c",
        "asset_id": 11,
        "local_path": str(unique_a),
        "kind": "video",
    }
    cand_d = {
        "candidate_id": "cid-d",
        "asset_id": 33,
        "local_path": str(unique_b),
        "kind": "video",
        "source_url": "https://example.com/a",
    }
    cand_e = {
        "candidate_id": "cid-e",
        "asset_id": 44,
        "local_path": str(image),
        "kind": "image",
    }
    selection = runner._BrollCandidateSelection()
    assert (
        selection.choose(
            [cand_a, cand_b, cand_c, cand_d, cand_e],
            expected_kind="video",
        )
        == cand_a
    )
    assert (
        selection.choose(
            [cand_b, cand_c, cand_d, cand_e],
            expected_kind="video",
        )
        is None
    )
    assert (
        selection.choose(
            [cand_b, cand_c, cand_d, cand_e],
            expected_kind="image",
        )
        == cand_e
    )
    assert selection.excluded_candidate_ids() == ["cid-a", "cid-e"]

    pool_selection = runner._BrollCandidateSelection()
    pool_selection.remember([cand_a, cand_a, cand_b, cand_b, cand_a])
    assert (
        pool_selection.choose_from_pool(expected_kind="video") == cand_a
    )
    assert pool_selection.choose_from_pool(expected_kind="video") is None
    assert pool_selection.choose_from_pool(expected_kind="video") is None

    id_selection = runner._BrollCandidateSelection()
    id_candidates = [
        {"candidate_id": "x", "local_path": str(unique_a)},
        {"candidate_id": "x", "local_path": str(unique_b)},
    ]
    assert id_selection.choose(id_candidates) == id_candidates[0]
    assert id_selection.choose(id_candidates) is None

    asset_selection = runner._BrollCandidateSelection()
    asset_candidates = [
        {"asset_id": 7, "local_path": str(unique_a)},
        {"asset_id": 7, "local_path": str(unique_b)},
    ]
    assert asset_selection.choose(asset_candidates) == asset_candidates[0]
    assert asset_selection.choose(asset_candidates) is None

    path_selection = runner._BrollCandidateSelection()
    path_candidates = [
        {"local_path": str(unique_a)},
        {"local_path": str(unique_a)},
    ]
    assert path_selection.choose(path_candidates) == path_candidates[0]
    assert path_selection.choose(path_candidates) is None


def test_summary_validation_and_warning_helpers_baseline() -> None:
    warnings = [
        "broll:foo",
        "broll_broll:foo",
        "pipeline:broll:foo",
        "decup_decup:bar",
        "mograph:mograph_x",
        " audio_audio:z ",
        "broll:foo",
        "plain",
        "decup_convergence_warning:x",
    ]
    assert runner._dedupe_prefixed_warnings(warnings) == [
        "broll:foo",
        "decup:bar",
        "mograph:x",
        "audio:z",
        "plain",
        "decup_convergence_warning:x",
    ]

    validation_cases = [
        (
            {"ok": True, "errors": []},
            ({"ok": True, "errors": []}, False),
        ),
        (
            {"ok": False, "errors": []},
            ({"ok": False, "errors": ["final_validation_failed"]}, True),
        ),
        (
            {"ok": True, "errors": ["bad"]},
            ({"ok": False, "errors": ["bad"]}, True),
        ),
        (
            {
                "ok": False,
                "errors": [],
                "kdenlive_ok": False,
                "files_ok": False,
                "missing_files_count": 3,
            },
            (
                {
                    "ok": False,
                    "errors": [
                        "kdenlive_validation_failed",
                        "missing_referenced_files: 3",
                    ],
                    "kdenlive_ok": False,
                    "files_ok": False,
                    "missing_files_count": 3,
                },
                True,
            ),
        ),
    ]
    for raw, expected in validation_cases:
        assert runner._normalize_validation_payload(raw) == expected

    report = models.StudioRunReport(
        ok=False,
        mode="single",
        run_id="run1",
        output_dir="/tmp/out",
        input_path="/tmp/in.mp4",
        job_state_path="/tmp/out/job_state.json",
        final_kdenlive_path="/tmp/out/final.kdenlive",
        decup_engine="vf_decup",
        decup_profile="aggressive",
        channel_profile="canal",
        stages_requested=["decup", "broll", "finalize"],
        stages_completed=["decup", "broll"],
        recipe_slug="youtube",
        aspect_preset="portrait_9_16",
        stages_reused=["decup"],
        stages_executed=["broll"],
        stages_failed=["broll"],
        errors=[
            {
                "stage": "broll",
                "code": "WorkerBridgeError",
                "message": "boom",
            }
        ],
        warnings=["broll_failed:boom", "broll_failed:boom", "audio_missing:yes"],
        validation={"ok": False, "errors": []},
        timings_sec={"decup": 1.23456, "broll": 2.0},
        elapsed_sec=3.4567,
        artifacts={"kdenlive": "/tmp/out/final.kdenlive"},
        cache_hit=True,
        cache_key="abc",
    )
    summary = runner._build_run_summary(
        report,
        counts={"broll_slots": 2, "sfx": 1, "unknown": 9},
        timings={"decup": 1.23456, "broll": 2.0},
        cache_stats={
            "decup": {"hits": 2, "misses": 1},
            "vault": {"hits": 1, "misses": 2},
        },
    )
    assert summary.model_dump(mode="json") == {
        "schema_version": 1,
        "ok": False,
        "mode": "single",
        "recipe": "youtube",
        "decup_engine": "vf_decup",
        "decup_profile": "aggressive",
        "aspect_preset": "portrait_9_16",
        "failed_stage": "broll",
        "error_code": "WorkerBridgeError",
        "timings_sec": {"decup": 1.235, "broll": 2.0, "total": 3.457},
        "counts": {
            "cuts": 0,
            "broll_vault": 0,
            "broll_external": 0,
            "mograph": 0,
            "captions_chunks": 0,
            "sfx": 1,
            "music": 0,
        },
        "cache_stats": {
            "decup": {"hits": 2, "misses": 1},
            "mograph": {"hits": 0, "misses": 0},
            "vault": {"hits": 1, "misses": 2},
        },
        "validation_ok": False,
        "validation_errors": [
            "stage_failed_before_finalize:broll:WorkerBridgeError"
        ],
        "warnings": [
            "broll:failed:boom",
            "error_detail:WorkerBridgeError:boom",
            "audio:missing:yes",
        ],
        "artifacts": {
            "kdenlive_path": "/tmp/out/final.kdenlive",
            "preview_mp4_path": "",
            "qa_contact_sheet_path": "",
            "dashboard_path": "",
            "ab_benchmark_html_path": "",
        },
        "stages_reused": ["decup"],
        "stages_executed": ["broll"],
    }


def test_planner_mode_and_spec_from_args_baseline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for raw, edit_plan, expected in (
        (None, "", "off"),
        (None, "plan.json", "explicit_plan"),
        ("", "", "off"),
        ("", "plan.json", "explicit_plan"),
        ("auto", "", "off"),
        ("auto", "plan.json", "explicit_plan"),
        ("off", "plan.json", "off"),
        ("llm_api", "", "llm_api"),
        ("llm_api", "plan.json", "llm_api"),
    ):
        assert (
            cli._resolve_planner_mode(raw, edit_plan_path=edit_plan)
            == expected
        )
    with pytest.raises(ValueError, match="planner_mode inválido"):
        cli._resolve_planner_mode("heuristic")

    for key, value in (
        ("VF_LLM_API_KEY", "test-key"),
        ("VF_LLM_BASE_URL", "https://llm.example.invalid"),
        ("VF_LLM_MODEL", "test-model"),
    ):
        monkeypatch.setenv(key, value)
    assert cli._resolve_planner_mode(None) == "llm_api"
    assert cli._resolve_planner_mode("auto") == "llm_api"
    for key in ("VF_LLM_API_KEY", "VF_LLM_BASE_URL", "VF_LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    assert cli._resolve_planner_mode("auto") == "off"

    empty_spec = cli._spec_from_args(argparse.Namespace())
    assert empty_spec.mode == "single"
    assert empty_spec.output_dir == ""
    assert empty_spec.stages == [
        "decup",
        "plan",
        "broll",
        "mograph",
        "audio",
        "captions",
        "finalize",
    ]
    assert empty_spec.planner_mode == "off"
    assert empty_spec.auto_approve_clean is False
    assert empty_spec.ingest_external_to_vault is False
    assert empty_spec.inputs == []

    populated = cli._spec_from_args(
        argparse.Namespace(
            mode="batch_independent",
            output_dir="out",
            stages=["captions", "decup"],
            auto_approve_clean=True,
            planner_mode="off",
            ingest_external_to_vault=True,
        )
    )
    assert populated.mode == "batch_independent"
    assert populated.output_dir == "out"
    assert populated.stages == ["captions", "decup"]
    assert populated.auto_approve_clean is True
    assert populated.planner_mode == "off"
    assert populated.ingest_external_to_vault is True
    assert populated.inputs == []
