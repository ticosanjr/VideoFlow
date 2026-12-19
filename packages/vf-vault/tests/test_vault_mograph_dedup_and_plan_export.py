"""Testes da Fase 1: deduplicação vf-vault -> vf-mograph e export JSON Kdenlive."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeEmbedder
from fastapi.testclient import TestClient

import vf_vault.render_bridge as render_bridge
from vf_vault.api import server as server_module
from vf_vault.api.server import create_app
from vf_vault.config import Settings
from vf_vault.db import AssetRepository
from vf_vault.pipeline.export_plan import export_match_plan_json
from vf_vault.pipeline.ingest import IngestPipeline
from vf_vault.pipeline.matcher import (
    CueSuggestions,
    GapSlot,
    MatchedSlot,
    MatchPlan,
    MusicTrackPlan,
    ScriptAssetSuggestion,
    ScriptSuggestionReport,
    SfxSuggestion,
)
from vf_vault.render_bridge import (
    RenderBridgeError,
    builtin_templates_via_mograph,
    card_schema_via_mograph,
    cards_catalog_via_mograph,
    clear_bridge_cache,
)
from vf_vault.search.embedder import SemanticSearchEngine

ROOT = Path(__file__).resolve().parents[3]
VAULT_SRC = ROOT / "packages" / "vf-vault" / "src" / "vf_vault"


def test_vault_has_no_local_html_templates_and_webm_alpha_default() -> None:
    assert not (VAULT_SRC / "render" / "templates").exists()
    assert not (VAULT_SRC / "pipeline" / "export.py").exists()
    assert Settings().default_alpha_format == "webm"


def test_bridge_uses_mograph_cli_json_with_cache_and_clear(
    tmp_path: Path,
) -> None:
    clear_bridge_cache()
    template_path = tmp_path / "site_3d.html"
    template_path.write_text("<html>site</html>", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_run(
        command: list[str],
        *,
        cwd: Path | None = None,
    ) -> dict[str, Any]:
        _ = cwd
        calls.append(list(command))
        assert "vf-mograph" in command
        subcommand = command[command.index("vf-mograph") + 1]
        if subcommand == "cards-catalog":
            return {
                "ok": True,
                "cards": [{"kind": "stat", "label": "Número / KPI"}],
                "presets": {"tech_dark": {}},
                "style_presets": {"tech_dark": {}},
            }
        if subcommand == "card-schema":
            kind = command[command.index("--kind") + 1]
            return {"ok": True, "schema": {"id": kind, "category": "card"}}
        if subcommand == "builtin-templates":
            return {
                "ok": True,
                "templates": [
                    {
                        "slug": "site_3d",
                        "name": "Site 3D",
                        "description": "site",
                        "file_path": str(template_path.resolve()),
                        "tags": ["tipo:template"],
                        "sample_data": {},
                    }
                ],
            }
        raise AssertionError(f"subcomando inesperado: {subcommand}")

    original = render_bridge.run_worker_json
    render_bridge.run_worker_json = fake_run  # type: ignore[assignment]
    try:
        catalog = cards_catalog_via_mograph()
        assert catalog["ok"] is True
        assert catalog["cards"][0]["kind"] == "stat"
        assert cards_catalog_via_mograph() == catalog
        calls_after_catalog = len(calls)
        assert calls_after_catalog == 1

        schema = card_schema_via_mograph("stat")
        assert schema["ok"] is True
        assert schema["schema"]["id"] == "stat"
        assert card_schema_via_mograph("stat") == schema
        assert len(calls) == 2
        assert calls[-1][-2:] == ["--kind", "stat"]

        templates = builtin_templates_via_mograph()
        assert templates["ok"] is True
        assert templates["templates"][0]["slug"] == "site_3d"
        assert builtin_templates_via_mograph() == templates
        assert len(calls) == 3

        clear_bridge_cache()
        cards_catalog_via_mograph()
        assert len(calls) == 4
    finally:
        render_bridge.run_worker_json = original  # type: ignore[assignment]
        clear_bridge_cache()


def test_bridge_fails_closed_when_mograph_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clear_bridge_cache()
    monkeypatch.setenv("VF_MOGRAPH_PROJECT", str(tmp_path / "missing"))
    with pytest.raises(RenderBridgeError) as excinfo:
        builtin_templates_via_mograph()
    assert excinfo.value.code == "mograph_unavailable"
    with pytest.raises(RenderBridgeError) as excinfo_schema:
        cards_catalog_via_mograph()
    assert excinfo_schema.value.code == "mograph_unavailable"
    clear_bridge_cache()


def test_api_uses_bridge_and_returns_503_when_mograph_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    pipeline = IngestPipeline(settings, repo, FakeEmbedder())
    app = create_app(settings, repo, engine, pipeline)
    client = TestClient(app)

    monkeypatch.setattr(
        server_module,
        "cards_catalog_via_mograph",
        lambda: {
            "ok": True,
            "cards": [
                {
                    "kind": "stat",
                    "label": "Número / KPI",
                    "description": "KPI",
                    "default_tag": "tipo:stat",
                    "example": {},
                }
            ],
            "style_presets": {},
            "presets": {},
            "look_effects": [],
            "transition_effects": [],
            "aspects": {},
        },
    )
    monkeypatch.setattr(
        server_module,
        "card_schema_via_mograph",
        lambda kind: {
            "ok": True,
            "schema": {
                "id": kind,
                "category": "card",
                "supports": {"wallpaper": True, "alpha": True, "ken_burns": True},
            },
        },
    )
    catalog = client.get("/api/cards/catalog")
    assert catalog.status_code == 200
    assert catalog.json()["cards"][0]["kind"] == "stat"
    schema = client.get("/api/cards/stat/schema")
    assert schema.status_code == 200
    assert schema.json()["id"] == "stat"

    def unavailable() -> dict[str, Any]:
        raise RenderBridgeError("mograph_unavailable", "worker ausente")

    monkeypatch.setattr(server_module, "builtin_templates_via_mograph", unavailable)
    response = client.get("/api/templates")
    assert response.status_code == 503
    assert response.json()["error_code"] == "mograph_unavailable"


def _full_match_plan() -> MatchPlan:
    return MatchPlan(
        total_cues=2,
        matched_count=1,
        gap_count=1,
        coverage_ratio=0.5,
        matched=[
            MatchedSlot(
                cue_index=1,
                start_sec=0.0,
                end_sec=3.0,
                query="red car",
                asset_id=10,
                file_path="/tmp/red.mp4",
                duration_sec=2.5,
                has_alpha=False,
                tags=["tipo:tweet"],
                score=0.9,
                base_similarity=0.8,
            )
        ],
        gaps=[
            GapSlot(
                cue_index=2,
                start_sec=3.0,
                end_sec=5.0,
                query="green field",
                reason="no_match_above_threshold",
                best_similarity=0.1,
            )
        ],
        sfx_suggestions=[
            SfxSuggestion(
                cue_index=1,
                start_sec=0.2,
                trigger_reason="sfx:pop para tipo:tweet",
                asset_id=20,
                file_path="/tmp/pop.wav",
                duration_sec=0.5,
                tags=["sfx:pop"],
                score=1.0,
            )
        ],
        music_tracks=[
            MusicTrackPlan(
                asset_id=30,
                file_path="/tmp/bed.flac",
                title="Bed",
                start_sec=0.0,
                end_sec=5.0,
                duration_sec=5.0,
                tags=["music:tech"],
                score=0.75,
            )
        ],
    )


def test_export_match_plan_json_is_deterministic_and_compatible(
    tmp_path: Path,
) -> None:
    plan = _full_match_plan()
    first = export_match_plan_json(plan)
    second = export_match_plan_json(
        plan, project_name="broll_plan", aspect_preset="landscape_16_9"
    )
    assert isinstance(first, dict)
    assert first == second
    assert first["kind"] == "kdenlive_plan_draft"
    assert first["summary"]["matched_count"] == 1
    assert first["brolls"][0]["slot_id"]
    assert first["brolls"][0]["vault_asset_id"] == 10
    assert first["brolls"][0]["start_sec"] == 0.0
    assert first["brolls"][0]["end_sec"] == 3.0
    assert first["sfx"][0]["linked_slot_id"] == first["brolls"][0]["slot_id"]
    assert first["music"][0]["vault_asset_id"] == 30
    assert first["gaps"][0]["query"] == "green field"
    assert "fcpxml" not in json.dumps(first).lower()

    out_path = tmp_path / "draft.json"
    written = export_match_plan_json(
        plan,
        out_path,
        project_name="Meu Projeto",
        aspect_preset="portrait_9_16",
    )
    assert written == out_path
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["project_name"] == "Meu Projeto"
    assert payload["aspect_preset"] == "portrait_9_16"
    assert payload["brolls"][0]["asset_id"] == 10

    positional = export_match_plan_json(plan, "Projeto Posicional", "square_1_1")
    assert isinstance(positional, dict)
    assert positional["project_name"] == "Projeto Posicional"
    assert positional["aspect_preset"] == "square_1_1"

    with pytest.raises(ValueError):
        export_match_plan_json(plan, project_name="  ")
    with pytest.raises(ValueError):
        export_match_plan_json(plan, aspect_preset="16:9")
    with pytest.raises(ValueError):
        export_match_plan_json(plan, fps=45)


def test_export_match_plan_json_empty_and_script_report(tmp_path: Path) -> None:
    empty = MatchPlan(
        total_cues=1,
        matched_count=0,
        gap_count=1,
        coverage_ratio=0.0,
        gaps=[
            GapSlot(
                cue_index=1,
                start_sec=0.0,
                end_sec=2.0,
                query="sem match",
                reason="no_candidates",
            )
        ],
    )
    draft = export_match_plan_json(empty)
    assert isinstance(draft, dict)
    assert draft["brolls"] == []
    assert draft["sfx"] == []
    assert draft["music"] == []
    assert draft["gaps"][0]["query"] == "sem match"

    report = ScriptSuggestionReport(
        total_cues=2,
        cues=[
            CueSuggestions(
                cue_index=1,
                start_sec=0.0,
                end_sec=3.0,
                query="red car",
                videos=[
                    ScriptAssetSuggestion(
                        asset_id=11,
                        media_type="video",
                        title="Red",
                        file_path="/tmp/red.mp4",
                        duration_sec=2.0,
                        tags=["tipo:tweet"],
                        score=0.9,
                        reason="visual",
                    )
                ],
                sfx=[
                    ScriptAssetSuggestion(
                        asset_id=21,
                        media_type="sfx",
                        title="Pop",
                        file_path="/tmp/pop.wav",
                        duration_sec=0.4,
                        tags=["sfx:pop"],
                        score=0.95,
                    )
                ],
                music=[
                    ScriptAssetSuggestion(
                        asset_id=31,
                        media_type="music",
                        title="Bed",
                        file_path="/tmp/bed.flac",
                        duration_sec=10.0,
                        tags=["music:tech"],
                        score=0.8,
                    )
                ],
            ),
            CueSuggestions(
                cue_index=2,
                start_sec=3.0,
                end_sec=5.0,
                query="sem sugestao",
            ),
        ],
    )
    script_draft = export_match_plan_json(report, aspect_preset="portrait_9_16")
    assert isinstance(script_draft, dict)
    assert len(script_draft["brolls"]) == 1
    assert script_draft["brolls"][0]["file_path"] == "/tmp/red.mp4"
    assert len(script_draft["sfx"]) == 1
    assert len(script_draft["music"]) == 1
    assert script_draft["gaps"][0]["cue_index"] == 2
    assert script_draft["aspect_preset"] == "portrait_9_16"
    out_path = tmp_path / "script-draft.json"
    assert export_match_plan_json(report, out_path) == out_path
    assert json.loads(out_path.read_text(encoding="utf-8"))["kind"] == (
        "kdenlive_plan_draft"
    )
