"""Fail-closed contracts, import isolation, translation and MCP hardening."""

from __future__ import annotations

import ast
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from vf_core.edit_plan import (
    BrollIntent,
    CameraFxIntent,
    EditPlan,
    MoGraphIntent,
    MusicIntent,
    SfxIntent,
)
from vf_core.recipe_spec import RecipeSpec
from vf_orchestrator import mcp_server, models, plan_translator

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR_SRC = PACKAGE_ROOT / "src" / "vf_orchestrator"
FORBIDDEN_SIBLING_MODULES = frozenset(
    {
        "vf_cut",
        "vf_decup",
        "vf_vault",
        "vf_planner",
        "vf_mograph",
        "vf_broll",
        "vf_audio",
        "vf_captions",
        "vf_shorts",
    }
)


def _imported_modules(tree: ast.AST) -> list[tuple[int, str]]:
    modules: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append((node.lineno, alias.name))
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module
        ):
            modules.append((node.lineno, node.module))
    return modules


def _plan(**kwargs: Any) -> EditPlan:
    payload: dict[str, Any] = {
        "recipe_slug": "youtube",
        "aspect_preset": "landscape_16_9",
        "edited_duration_sec": 10.0,
    }
    payload.update(kwargs)
    return EditPlan(**payload)


def _recipe() -> RecipeSpec:
    return RecipeSpec(
        slug="youtube",
        name="YouTube",
        video_kind="youtube_long",
        allowed_mograph_templates=["kpi_counter"],
        allowed_camera_fx=["zoom_in"],
    )


def test_orchestrator_never_imports_sibling_packages() -> None:
    source_files = sorted(ORCHESTRATOR_SRC.rglob("*.py"))
    assert source_files, f"no Python sources found in {ORCHESTRATOR_SRC}"
    violations: list[str] = []
    for path in source_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for lineno, module in _imported_modules(tree):
            top_level = module.split(".", 1)[0]
            if top_level in FORBIDDEN_SIBLING_MODULES:
                relative = path.relative_to(PACKAGE_ROOT)
                violations.append(f"{relative}:{lineno}: {module}")
    assert not violations, "Forbidden sibling imports:\n" + "\n".join(violations)


def test_models_reject_nan_and_infinity() -> None:
    with pytest.raises(ValidationError):
        models.StudioRunSpec(worker_timeout_sec=math.nan)
    with pytest.raises(ValidationError):
        models.StudioRunSpec(qa_timeout_sec=math.inf)
    with pytest.raises(ValidationError):
        models.StudioRunReport(elapsed_sec=math.inf)
    with pytest.raises(ValidationError):
        models.StudioRunReport(timings_sec={"decup": math.nan})
    with pytest.raises(ValidationError):
        models.RunSummary(timings_sec={"decup": math.nan})
    with pytest.raises(ValidationError):
        models.RunSummary(timings_sec={"decup": -math.inf})


def test_studio_run_spec_validates_pip_corner_bounds_and_face_box() -> None:
    with pytest.raises(ValidationError):
        models.StudioRunSpec(narrator_pip_corner="center")
    for start, end in ((5.0, 2.0), (2.0, 2.0)):
        with pytest.raises(ValidationError, match="invalid_narrator_pip_bounds"):
            models.StudioRunSpec(
                narrator_pip_start_sec=start,
                narrator_pip_end_sec=end,
            )
    invalid_boxes: list[object] = [
        [0.5, 0.5],
        [1.5, 0.3, 0.2, 0.2],
        [math.nan, 0.3, 0.2, 0.2],
        [-0.1, 0.3, 0.2, 0.2],
        {"cx": 1.5, "cy": 0.3, "bw": 0.2, "bh": 0.2},
        {"unknown": 0.5},
        {},
    ]
    for face_box in invalid_boxes:
        with pytest.raises(
            ValidationError,
            match="invalid_narrator_pip_face_box",
        ):
            models.StudioRunSpec(narrator_pip_face_box=face_box)

    valid = models.StudioRunSpec(
        narrator_pip_corner="top-left",
        narrator_pip_start_sec=1.0,
        narrator_pip_end_sec=2.5,
        narrator_pip_face_box={"cx": 0.5, "cy": 0.4, "bw": 0.2, "bh": 0.2},
    )
    assert valid.narrator_pip_corner == "top_left"
    assert valid.narrator_pip_face_box == {
        "cx": 0.5,
        "cy": 0.4,
        "bw": 0.2,
        "bh": 0.2,
    }
    assert (
        models.StudioRunSpec(
            narrator_pip_face_box=[0.5, 0.4, 0.2, 0.2]
        ).narrator_pip_face_box
        == [0.5, 0.4, 0.2, 0.2]
    )
    assert (
        models.StudioRunSpec(narrator_pip_corner="auto").narrator_pip_corner
        == "bottom_right"
    )


def test_ingest_external_to_vault_is_first_class_field() -> None:
    assert "ingest_external_to_vault" in models.StudioRunSpec.model_fields
    assert models.StudioRunSpec().ingest_external_to_vault is False
    spec = models.StudioRunSpec(ingest_external_to_vault=True)
    copied = spec.model_copy(update={"mode": "single"})
    assert copied.ingest_external_to_vault is True
    assert copied.model_dump()["ingest_external_to_vault"] is True
    reloaded = models.StudioRunSpec.model_validate(copied.model_dump())
    assert reloaded.ingest_external_to_vault is True


def test_plan_translator_rejects_non_finite_numeric_values() -> None:
    cases: list[tuple[dict[str, Any], str]] = [
        (
            {
                "brolls": [
                    BrollIntent(
                        slot_id="b1",
                        start_sec=math.nan,
                        end_sec=2.0,
                        source="vault_tags",
                    )
                ]
            },
            "start_sec",
        ),
        (
            {
                "brolls": [
                    BrollIntent(
                        slot_id="b1",
                        start_sec=1.0,
                        end_sec=math.inf,
                        source="vault_tags",
                    )
                ]
            },
            "end_sec",
        ),
        (
            {
                "mographs": [
                    MoGraphIntent(
                        slot_id="m1",
                        start_sec=math.nan,
                        end_sec=2.0,
                        template="kpi_counter",
                    )
                ]
            },
            "start_sec",
        ),
        (
            {
                "mographs": [
                    MoGraphIntent(
                        slot_id="m1",
                        start_sec=1.0,
                        end_sec=math.inf,
                        template="kpi_counter",
                    )
                ]
            },
            "end_sec",
        ),
        (
            {
                "camera_fx": [
                    CameraFxIntent(
                        slot_id="fx1",
                        start_sec=1.0,
                        end_sec=2.0,
                        effect="zoom_in",
                        intensity=math.inf,
                    )
                ]
            },
            "intensity",
        ),
        (
            {
                "music": [
                    MusicIntent(
                        slot_id="mus1",
                        start_sec=0.0,
                        end_sec=10.0,
                        base_gain_db=math.nan,
                    )
                ]
            },
            "base_gain_db",
        ),
        (
            {
                "music": [
                    MusicIntent(
                        slot_id="mus1",
                        start_sec=0.0,
                        end_sec=10.0,
                        duck_gain_db=-math.inf,
                    )
                ]
            },
            "duck_gain_db",
        ),
        (
            {
                "sfx": [
                    SfxIntent(
                        slot_id="sfx1",
                        at_sec=math.nan,
                    )
                ]
            },
            "at_sec",
        ),
        (
            {
                "sfx": [
                    SfxIntent(
                        slot_id="sfx1",
                        at_sec=1.0,
                        gain_db=math.inf,
                    )
                ]
            },
            "gain_db",
        ),
    ]
    for payload, field_name in cases:
        plan = _plan(**payload)
        with pytest.raises(
            ValueError,
            match=f"non_finite_plan_value:{field_name}",
        ):
            plan_translator.to_broll_payload(plan)
            plan_translator.to_mograph_payload(plan)
            plan_translator.to_audio_payload(plan)


def test_recipe_full_broll_coverage_ignores_non_finite_target() -> None:
    recipe = _recipe()
    assert plan_translator.recipe_full_broll_coverage(recipe) is False
    infinite = recipe.model_copy(
        update={"broll_coverage_target": (math.inf, math.inf)}
    )
    assert plan_translator.recipe_full_broll_coverage(infinite) is False
    nan_target = recipe.model_copy(
        update={"broll_coverage_target": (math.nan, 1.0)}
    )
    assert plan_translator.recipe_full_broll_coverage(nan_target) is False
    full = recipe.model_copy(update={"broll_coverage_target": (0.99, 1.0)})
    assert plan_translator.recipe_full_broll_coverage(full) is True


def test_mcp_compare_decup_and_capabilities_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_runner(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("StudioRunner must not be constructed")

    monkeypatch.setattr(mcp_server, "StudioRunner", fail_runner)
    payload = mcp_server.studio_compare_decup_impl(
        "a.mp4",
        "out",
        decup_profile="turbo",
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_decup_profile"
    assert "turbo" in payload["message"]

    capabilities = mcp_server.studio_capabilities_impl()
    assert capabilities == {
        "ok": False,
        "error_code": "AssertionError",
        "message": "StudioRunner must not be constructed",
    }


def test_mcp_compare_decup_normalizes_valid_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeRunner:
        def __init__(self, **kwargs: Any) -> None:
            captured["runner_kwargs"] = kwargs

        def compare_decup(
            self,
            video_path: str,
            output_dir: str,
            **kwargs: Any,
        ) -> dict[str, Any]:
            captured["compare"] = (video_path, output_dir, kwargs)
            return {"ok": True}

    monkeypatch.setattr(mcp_server, "StudioRunner", FakeRunner)
    assert (
        mcp_server.studio_compare_decup_impl(
            "a.mp4",
            "out",
            decup_profile=" Aggressive ",
        )
        == {"ok": True}
    )
    assert captured["compare"] == (
        "a.mp4",
        "out",
        {"decup_profile": "aggressive", "channel_profile": "default"},
    )


def test_mcp_studio_run_rejects_invalid_mode_before_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_runner(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("StudioRunner must not be constructed")

    monkeypatch.setattr(mcp_server, "StudioRunner", fail_runner)
    payload = mcp_server.studio_run_impl(mode="turbo-mode")
    assert payload["ok"] is False
    assert payload["mode"] == "turbo-mode"
    assert payload["errors"][0]["stage"] == "setup"
    assert payload["errors"][0]["code"] == "invalid_mode"


def test_mcp_server_has_no_type_ignore_comments() -> None:
    source = (ORCHESTRATOR_SRC / "mcp_server.py").read_text(encoding="utf-8")
    assert "# type: ignore" not in source
