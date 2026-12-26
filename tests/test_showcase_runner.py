"""Fase 6 tests: showcase dual (fixtures, Golden Set, relatório fail-closed)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vf_core.cli_bridge import WorkerBridgeError

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import generate_showcase_fixtures as showcase_fixtures  # noqa: E402
import run_full_showcase as showcase_runner  # noqa: E402

from vf_core import (  # noqa: E402
    GoldenReferenceSpec,
    VaultEnumCatalog,
    load_recipe_spec,
    normalize_words,
    validate_edit_plan,
)
from vf_core.contracts import (  # noqa: E402
    AudioEnvelope,
    EditedSentence,
    EditedTranscript,
    EditedWord,
)

_ALL_EFFECT_CHECKS = (
    "camera_fx_v1",
    *(f"camera_fx_{effect}" for effect in showcase_runner._REQUIRED_CAMERA_FX),
    "broll_video",
    "broll_image_ken_burns",
    "narrator_pip_v3",
    "pip_v3_synthesized",
    "multi_source_b_roll_source",
    "mograph_webm_alpha",
    "mograph_cards",
    "mograph_site_3d",
    "audio_dialogue_normalized",
    "audio_music_ducked",
    "audio_sfx_peak_synced",
    "captions_ass_safe_area",
)


def _write_fake_shorts_meta(
    showcase_out: Path,
    outputs: dict[str, str],
) -> None:
    shorts_dir = showcase_out / "shorts"
    shorts_dir.mkdir(parents=True, exist_ok=True)
    effects: dict[str, dict[str, Any]] = {}
    for key, name in (
        ("derived", "short_derived_9x16"),
        ("standalone", "short_standalone_9x16"),
    ):
        if key not in outputs:
            continue
        project_dir = shorts_dir / "_projects" / name
        manifest = project_dir / "_dados" / "manifests" / "motion.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("{}", encoding="utf-8")
        effects[key] = {
            "mograph_manifest_path": str(manifest.resolve()),
            "project_dir": str(project_dir.resolve()),
            "mograph_required": True,
            "error_details": [],
        }
    meta = {
        "jobs": {},
        "warnings": [],
        "effects": effects,
        "errors": [],
        "error_details": [],
    }
    (shorts_dir / "shorts_meta.json").write_text(
        json.dumps(meta),
        encoding="utf-8",
    )


def _vault_catalog() -> VaultEnumCatalog:
    return VaultEnumCatalog(
        schema_version=1,
        tags_by_type={
            "video": ["tema:tech", "tipo:video", "orient:landscape"],
            "image": ["tema:tech", "tipo:image", "orient:landscape"],
            "sfx": [
                "sfx:whoosh",
                "sfx:pop",
                "sfx:impact",
                "sfx:click",
                "tipo:sfx",
            ],
            "music": [
                "music:tech",
                "music:ambient",
                "music:cinematic",
                "music:lofi",
                "tipo:music",
            ],
        },
        labels=[],
        audio_ids={
            "sfx": ["1:Pop", "2:Whoosh", "5:Impact"],
            "music": ["9:Tech Pulse"],
        },
        updated_at_utc="2026-01-01T00:00:00+00:00",
    )


def _vault_info() -> dict[str, Any]:
    return {
        "data_dir": "/tmp/showcase_vault",
        "catalog": _vault_catalog().model_dump(mode="json"),
        "video": {
            "id": 13,
            "tags": ["tema:tech", "tipo:video", "orient:landscape"],
            "required_tag": "tema:tech",
        },
        "image": {
            "id": 14,
            "tags": ["tema:tech", "tipo:image", "orient:landscape"],
            "required_tag": "tema:tech",
        },
        "sfx": {
            "whoosh": {
                "id": 2,
                "title": "Whoosh",
                "tags": ["sfx:whoosh"],
                "required_tag": "sfx:whoosh",
            },
            "pop": {
                "id": 1,
                "title": "Pop",
                "tags": ["sfx:pop"],
                "required_tag": "sfx:pop",
            },
            "impact": {
                "id": 5,
                "title": "Impact",
                "tags": ["sfx:impact"],
                "required_tag": "sfx:impact",
            },
        },
        "music": {
            "id": 9,
            "title": "Tech Pulse",
            "tags": ["music:tech"],
            "required_tag": "music:tech",
        },
    }


def test_generate_fixtures_plan_is_valid_for_both_durations() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _vault_catalog()
    vault_info = _vault_info()
    for duration in (6.0, 9.5, 12.0):
        plan = showcase_fixtures.build_showcase_edit_plan(
            edited_duration_sec=duration,
            recipe=recipe,
            vault_enum=vault,
            vault_info=vault_info,
            screenshot_path="/tmp/vf_site.png",
        )
        assert plan.recipe_slug == "teste_completo"
        assert validate_edit_plan(plan, recipe, vault, duration) == []
        templates = {item.template for item in plan.mographs}
        assert {"lower_third", "site_3d"}.issubset(templates)
        assert len(plan.brolls) == 2
        assert len(plan.sfx) == 2
        assert len({item.vault_asset_id for item in plan.sfx}) == 2
        assert len(plan.music) == 1
        assert plan.captions.safe_area_enforced is True
    with pytest.raises(showcase_fixtures.FixtureError, match="too_short"):
        showcase_fixtures.build_showcase_edit_plan(
            edited_duration_sec=2.0,
            recipe=recipe,
            vault_enum=vault,
            vault_info=vault_info,
            screenshot_path="/tmp/vf_site.png",
        )


def test_showcase_plan_includes_full_camera_fx_catalog() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _vault_catalog()
    vault_info = _vault_info()
    required = list(showcase_runner._REQUIRED_CAMERA_FX)
    assert required == [
        "zoom_in",
        "zoom_out",
        "punch_in",
        "punch_out",
        "drift_pan",
        "jump_punch_in",
        "snap_zoom_in",
        "snap_zoom_out",
        "micro_drift",
        "drop_in",
        "drop_out",
        "pan_left",
        "pan_right",
        "drop_in_slow_zoom_out",
        "slow_zoom_in_drop_out",
    ]
    assert set(required) == set(recipe.allowed_camera_fx)
    for duration in (5.3, 9.5, 12.0):
        seed = showcase_fixtures.build_showcase_edit_plan(
            edited_duration_sec=duration,
            recipe=recipe,
            vault_enum=vault,
            vault_info=vault_info,
            screenshot_path="/tmp/vf_site.png",
        )
        plan = showcase_runner._ensure_full_showcase_plan(
            seed,
            duration=duration,
            recipe=recipe,
            vault_enum=vault,
        )
        assert [item.effect for item in plan.camera_fx] == required
        for item in plan.camera_fx:
            assert 0.0 <= item.start_sec < item.end_sec <= duration
        for previous, current in zip(
            plan.camera_fx,
            plan.camera_fx[1:],
            strict=False,
        ):
            assert previous.end_sec <= current.start_sec
        assert validate_edit_plan(plan, recipe, vault, duration) == []
        assert len(plan.brolls) == 2
        assert {item.source for item in plan.brolls} == {"vault_id"}
        assert all(item.pip_narrator for item in plan.brolls)
        assert {item.template for item in plan.mographs} >= {
            "lower_third",
            "site_3d",
        }
        assert len(plan.sfx) == 2
        assert len(plan.music) == 1
        assert plan.captions.safe_area_enforced is True


def test_golden_reference_is_deterministic_for_synthetic_phrases() -> None:
    golden = showcase_fixtures.build_golden_reference("showcase_video.mp4")
    assert isinstance(golden, GoldenReferenceSpec)
    assert golden.video_name == "showcase_video.mp4"
    assert golden.expected_words == normalize_words(
        " ".join(showcase_fixtures.PHRASES)
    )
    first = golden.model_dump(mode="json")
    second = showcase_fixtures.build_golden_reference(
        "showcase_video.mp4"
    ).model_dump(mode="json")
    assert first == second


def test_seed_vf_decup_cache_preserves_prompt_and_hotwords(tmp_path: Path) -> None:
    vf_cut_work = tmp_path / "work_cut"
    vf_decup_work = tmp_path / "work_decup"
    vf_cut_work.mkdir()
    video = tmp_path / "showcase_video_vf_decup.mp4"
    video.write_bytes(b"fake-video")
    (vf_cut_work / "media.json").write_text(
        json.dumps({"path": str(video), "duration_sec": 2.0}),
        encoding="utf-8",
    )
    (vf_cut_work / "analysis.json").write_text(
        json.dumps({"duration_sec": 2.0, "norm_version": "linear_16lufs"}),
        encoding="utf-8",
    )
    (vf_cut_work / "analysis_16k.wav").write_bytes(b"wav")
    (vf_cut_work / "rms_10ms.npy").write_bytes(b"rms")
    clip = {
        "clip_id": 0,
        "kind": "speech",
        "start_sample": 0,
        "end_sample": 48000,
        "text": "Ola mundo.",
        "words": [
            {
                "index": 0,
                "text": "Ola",
                "start_sample": 0,
                "end_sample": 24000,
                "probability": 0.9,
            },
            {
                "index": 1,
                "text": "mundo.",
                "start_sample": 24000,
                "end_sample": 48000,
                "probability": 0.9,
            },
        ],
    }
    (vf_cut_work / "transcript.json").write_text(
        json.dumps({"duration_sec": 1.0, "clips": [clip]}),
        encoding="utf-8",
    )
    (vf_cut_work / "clips.json").write_text(
        json.dumps({"clips": [clip]}),
        encoding="utf-8",
    )
    (vf_cut_work / "manifest.json").write_text(
        json.dumps(
            {
                "hotwords_used": "VideoFlow, Studio",
                "initial_prompt": "",
                "prompt_sha256": "abc123",
            }
        ),
        encoding="utf-8",
    )
    assert showcase_runner._seed_vf_decup_work(
        vf_cut_work=vf_cut_work,
        vf_decup_work=vf_decup_work,
        vf_decup_video=video,
    )
    manifest = json.loads((vf_decup_work / "manifest.json").read_text())
    assert manifest["source_path"] == str(video.resolve())
    assert manifest["hotwords_used"] == "VideoFlow, Studio"
    assert manifest["prompt_sha256"] == "abc123"
    assert manifest["version"] == "0.5.0"
    graph = json.loads((vf_decup_work / "word_graph.json").read_text())
    assert graph["version"] == "0.5"
    assert len(graph["words"]) == 2
    assert graph["words"][1]["norm_text"] == "mundo"
    transcript = json.loads((vf_decup_work / "transcript.json").read_text())
    assert transcript["aligner_error"] is None
    assert transcript["word_graph_path"].endswith("word_graph.json")


def _write_transcript_bundle(
    directory: Path,
    *,
    origin: str,
) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    sentences: list[EditedSentence] = []
    cursor = 0.0
    for index, phrase in enumerate(showcase_fixtures.PHRASES):
        tokens = normalize_words(phrase)
        words: list[EditedWord] = []
        for token in tokens:
            start = round(cursor, 3)
            end = round(cursor + 0.25, 3)
            words.append(
                EditedWord(
                    word=token,
                    edited_start_sec=start,
                    edited_end_sec=end,
                    source_start_sec=start,
                    source_end_sec=end,
                    clip_id=str(index),
                )
            )
            cursor = end
        sentences.append(
            EditedSentence(
                id=index,
                clip_id=str(index),
                edited_start_sec=words[0].edited_start_sec,
                edited_end_sec=words[-1].edited_end_sec,
                source_start_sec=words[0].source_start_sec,
                source_end_sec=words[-1].source_end_sec,
                text=phrase,
                words=words,
            )
        )
    transcript = EditedTranscript(
        origin=origin,  # type: ignore[arg-type]
        source_video="showcase_video.mp4",
        fps_num=30,
        fps_den=1,
        width=640,
        height=360,
        edited_duration_sec=round(cursor, 6),
        sentences=sentences,
    )
    transcript_path = directory / f"{origin}_transcript.json"
    transcript_path.write_text(
        transcript.model_dump_json(indent=2),
        encoding="utf-8",
    )
    envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=-55.0,
        rms_db_10ms=[-20.0] * max(100, int(cursor * 100) + 50),
    )
    envelope_path = directory / f"{origin}_envelope.json"
    envelope_path.write_text(
        envelope.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return transcript_path, envelope_path


def test_build_comparison_writes_html_with_relative_final_links(
    tmp_path: Path,
) -> None:
    showcase_out = tmp_path / "showcase_out"
    engines: dict[str, dict[str, Any]] = {}
    for engine in ("vf_cut", "vf_decup"):
        engine_dir = showcase_out / engine
        engine_dir.mkdir(parents=True)
        final = engine_dir / f"showcase_video_{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        base_timeline = (
            engine_dir / f"showcase_video_{engine}_base_timeline.json"
        )
        base_timeline.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "source_video": "showcase_video.mp4",
                    "edited_duration_sec": 9.0,
                }
            ),
            encoding="utf-8",
        )
        transcript_path, envelope_path = _write_transcript_bundle(
            tmp_path / "bundles",
            origin=engine,
        )
        engines[engine] = {
            "ok": True,
            "engine": engine,
            "status": "completed",
            "execution_mode": "native",
            "decup_execution_mode": "native",
            "base_timeline_path": str(base_timeline),
            "edited_transcript_path": str(transcript_path),
            "audio_envelope_path": str(envelope_path),
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": len(showcase_fixtures.PHRASES),
            "words_kept": len(normalize_words(" ".join(showcase_fixtures.PHRASES))),
            "elapsed_sec": 1.0,
            "kdenlive_valid": True,
            "validation": {"ok": True},
        }
    golden = showcase_fixtures.build_golden_reference("showcase_video.mp4")
    report, html_path, json_path = showcase_runner._build_comparison(
        showcase_out=showcase_out,
        engines=engines,
        golden_model=golden,
        golden_mode="explicit_golden",
        video_name="showcase_video.mp4",
        source_duration=12.0,
    )
    assert report["golden_mode"] == "explicit_golden"
    assert html_path.is_file() and json_path.is_file()
    html_text = html_path.read_text(encoding="utf-8")
    assert 'href="vf_cut/showcase_video_vf_cut_final.kdenlive"' in html_text
    assert 'href="vf_decup/showcase_video_vf_decup_final.kdenlive"' in html_text
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["comparison_html_path"] == str(html_path.resolve())
    assert payload["golden_mode"] == "explicit_golden"
    assert report["execution_notes"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }
    assert payload["execution_notes"]["vf_decup"] == "native"
    assert payload["decup_execution_modes"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }
    assert "Modo de execução" in html_text
    assert "native" in html_text

    fallback_out = tmp_path / "showcase_out_fallback"
    fallback_out.mkdir(parents=True)
    fallback_engines = {
        **engines,
        "vf_decup": {
            **engines["vf_decup"],
            "execution_mode": None,
            "decup_execution_mode": "seeded_fallback_aligner_unavailable",
        },
    }
    fallback_report, fallback_html_path, fallback_json_path = (
        showcase_runner._build_comparison(
            showcase_out=fallback_out,
            engines=fallback_engines,
            golden_model=golden,
            golden_mode="explicit_golden",
            video_name="showcase_video.mp4",
            source_duration=12.0,
        )
    )
    fallback_html = fallback_html_path.read_text(encoding="utf-8")
    assert fallback_report["execution_notes"]["vf_decup"] == (
        "seeded_fallback_aligner_unavailable"
    )
    assert "seeded_fallback_aligner_unavailable" in fallback_html
    assert "execution-notes warning" in fallback_html
    assert "Aviso de execução" in fallback_html
    fallback_payload = json.loads(
        fallback_json_path.read_text(encoding="utf-8")
    )
    assert fallback_payload["execution_notes"]["vf_decup"] == (
        "seeded_fallback_aligner_unavailable"
    )
    assert fallback_payload["decup_execution_modes"]["vf_decup"] == (
        "seeded_fallback_aligner_unavailable"
    )
    assert fallback_payload["benchmark"]["execution_notes"]["vf_decup"] == (
        "seeded_fallback_aligner_unavailable"
    )


def _fake_fixture_result(target: Path) -> dict[str, Any]:
    fixtures_dir = target / "showcase_fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for name in (
        "a_roll",
        "b_roll_source",
        "vault_clip",
        "broll_photo",
        "site_screenshot",
        "short_vertical",
        "short_transcript",
    ):
        path = fixtures_dir / f"{name}.bin"
        path.write_bytes(b"fixture")
        paths[name] = path
    seed_plan_path = target / "showcase_edit_plan_seed.json"
    seed_plan_path.write_text("{}", encoding="utf-8")
    return {
        "schema_version": 1,
        "target_dir": str(target),
        "synthetic": True,
        "media": {key: str(value) for key, value in paths.items()},
        "vault": _vault_info(),
        "vault_catalog": _vault_catalog().model_dump(mode="json"),
        "vault_data_dir": str(target / "showcase_vault"),
        "golden_reference": {
            "path": str(target / "golden_reference.json"),
            "mode": "explicit_golden",
        },
        "seed_plan": {"path": str(seed_plan_path), "edited_duration_sec": 9.0},
        "manifest_path": str(target / "showcase_fixture_manifest.json"),
    }


def test_run_showcase_report_contract_and_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteSintetico"
    target.mkdir()
    import vf_core.melt as melt_module

    monkeypatch.setattr(melt_module, "find_melt", lambda: None)
    default_cache_root = target / "showcase_out" / "_decup_cache"
    default_cache_root.mkdir(parents=True, exist_ok=True)
    cache_sentinel = default_cache_root / "keep_cache.txt"
    cache_sentinel.write_text("cache", encoding="utf-8")

    def fake_generate_fixtures(
        target_dir: Path | str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return _fake_fixture_result(Path(target_dir))

    def fake_run_engine(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        showcase_out = Path(kwargs["showcase_out"])
        engine_out = showcase_out / engine
        engine_out.mkdir(parents=True, exist_ok=True)
        final = engine_out / f"showcase_video_{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        job_state = engine_out / "job_state.json"
        job_state.write_text("{}", encoding="utf-8")
        plan_path = showcase_out / f"{engine}_edit_plan.json"
        plan_path.write_text("{}", encoding="utf-8")
        summary = {
            "ok": True,
            "engine": engine,
            "status": "completed",
            "execution_mode": "native",
            "decup_execution_mode": "native",
            "output_dir": str(engine_out),
            "job_state_path": str(job_state),
            "edited_transcript_path": "",
            "audio_envelope_path": "",
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": 4,
            "words_kept": 25,
            "elapsed_sec": 0.1,
            "kdenlive_valid": True,
            "plan_path": str(plan_path),
            "metrics": {},
        }
        return summary

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        summary = kwargs["summary"]
        engine = str(kwargs["engine"])
        if summary.get("ok") is not True:
            return {"engine": engine, "ok": False, "checks": {}, "counts": {}}
        return {
            "engine": engine,
            "ok": True,
            "checks": {name: True for name in _ALL_EFFECT_CHECKS},
            "counts": {},
        }

    def fake_comparison(
        *,
        showcase_out: Path,
        engines: dict[str, dict[str, Any]],
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], Path, Path]:
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        html_path.write_text("<html>comparison</html>\n", encoding="utf-8")
        json_path.write_text(
            json.dumps({"ok": all(item.get("ok") for item in engines.values())}),
            encoding="utf-8",
        )
        return (
            {
                "winner": "vf_cut",
                "engines": {"vf_cut": {}, "vf_decup": {}},
                "ok": True,
            },
            html_path,
            json_path,
        )

    def fake_validate(
        kdenlive_path: Path | str,
        job_state_path: Path | str,
        output_dir: Path,
    ) -> dict[str, Any]:
        _ = job_state_path, output_dir
        if not str(kdenlive_path).strip() or not Path(str(kdenlive_path)).is_file():
            return {"ok": False, "errors": ["kdenlive_missing"], "warnings": []}
        return {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_letterbox_crop_detected": False,
                "short_double_crop_detected": False,
            },
        }

    def fake_shorts(
        *,
        showcase_out: Path,
        **_kwargs: Any,
    ) -> tuple[dict[str, str], list[str]]:
        shorts_dir = showcase_out / "shorts"
        shorts_dir.mkdir(parents=True, exist_ok=True)
        derived = shorts_dir / "short_derived_9x16.kdenlive"
        standalone = shorts_dir / "short_standalone_9x16.kdenlive"
        derived.write_text("<mlt/>", encoding="utf-8")
        standalone.write_text("<mlt/>", encoding="utf-8")
        outputs = {
            "derived": str(derived),
            "standalone": str(standalone),
        }
        _write_fake_shorts_meta(showcase_out, outputs)
        return outputs, []

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        fake_generate_fixtures,
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", fake_run_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", fake_comparison)
    monkeypatch.setattr(showcase_runner, "_create_shorts", fake_shorts)
    monkeypatch.setattr(
        showcase_runner, "_validate_published_project", fake_validate
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert report["ok"] is True
    assert report["melt_executed"] is False
    assert report["composite_status"] == "PASS"
    assert report["decup_origin"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }
    mcp_protocol = report["mcp_protocol"]
    assert mcp_protocol["ok"] is True
    assert set(mcp_protocol["servers"]) == {
        "vf-cut",
        "vf-decup",
        "vf-mograph",
        "vf-broll",
        "vf-audio",
        "vf-captions",
        "vf-shorts",
        "vf-planner",
        "vf-orchestrator",
        "vf-vault",
    }
    assert mcp_protocol["all_stdout_clean"] is True
    assert mcp_protocol["all_errors_structured"] is True
    assert mcp_protocol["all_processes_closed"] is True
    assert mcp_protocol["latency"]["avg_ms"] < 200.0
    assert mcp_protocol["latency"]["p95_ms"] < 200.0
    assert report["mcp_latency"] == mcp_protocol["latency"]
    timings_path = Path(report["timings_path"])
    assert timings_path.is_file()
    timings = json.loads(timings_path.read_text(encoding="utf-8"))
    assert timings["schema_version"] == 1
    assert timings["mcp_ok"] is True
    assert timings["mcp_latency"] == mcp_protocol["latency"]
    assert timings["total_sec"] >= 0.0
    assert "fixtures" in timings["timings_sec"]
    assert "engine_vf_cut" in timings["timings_sec"]
    assert "shorts" in timings["timings_sec"]
    assert "style_projects" in timings["timings_sec"]
    assert "mcp_protocol" in timings["timings_sec"]
    assert "cache_stats" in timings and "cache_hit_rate" in timings
    assert "cache_hits" in timings and "cache_misses" in timings
    assert report["outputs"]["timings"] == str(timings_path.resolve())
    assert report["timings_sec"] == timings["timings_sec"]
    assert report["final_validation"]["ok"] is True
    assert report["final_validation"]["attributions_complete"] is True
    assert report["final_validation"]["editorial_checks"]["motion_alpha_ok"] is True
    assert report["final_validation"]["editorial_checks"][
        "v3_v4_graphic_overlaps"
    ] == []
    assert report["final_validation"]["editorial_checks"][
        "cross_stage_duplicate_sources"
    ] == []
    assert report["missing_effects"] == []
    assert report["engines_validated"] == ["vf_cut", "vf_decup"]
    assert report["camera_fx_catalog"] == list(
        showcase_runner._REQUIRED_CAMERA_FX
    )
    for engine in ("vf_cut", "vf_decup"):
        checks = report["effects"][engine]["checks"]
        assert set(checks) >= set(_ALL_EFFECT_CHECKS)
    assert report["planner_mode_used"] == "explicit_plan"
    assert report["comparison_html_path"] == str(
        (target / "showcase_out" / "decup_comparison.html").resolve()
    )
    assert Path(report["comparison_html_path"]).is_file()
    assert report["outputs"]["vf_cut_final"].endswith(
        "_vf_cut_final.kdenlive"
    )
    assert report["outputs"]["vf_decup_final"].endswith(
        "_vf_decup_final.kdenlive"
    )
    assert Path(report["shorts"]["derived"]).is_file()
    assert Path(report["shorts"]["standalone"]).is_file()
    saved = json.loads(
        (target / "showcase_out" / "showcase_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved["ok"] is True
    assert saved["composite_status"] == "PASS"
    assert saved["decup_origin"] == report["decup_origin"]
    assert saved["missing_effects"] == []
    assert report["decup_execution_modes"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }
    assert report["execution_notes"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }
    # Default decupagem cache is enabled, preserved and reported explicitly.
    expected_cache = (target / "showcase_out" / "_decup_cache").resolve()
    assert report["scenario"]["decup_cache_dir"] == str(expected_cache)
    assert report["scenario"]["decup_cache_mode"] == "default"
    assert report["cache"]["dir"] == str(expected_cache)
    assert report["cache"]["enabled"] is True
    assert cache_sentinel.read_text(encoding="utf-8") == "cache"
    assert expected_cache.is_dir()
    # Legacy superset deliverables exist even when melt is unavailable.
    outputs = report["outputs"]
    assert report["melt_available"] is False
    assert any(
        "qa_contact_sheet_skipped" in warning
        and "melt_not_found" in warning
        for warning in report["warnings"]
    )
    for key in (
        "dashboard",
        "dashboard_legacy",
        "youtube_upload",
        "credits",
        "final_validation_report",
        "thumbnails_sheet",
        "review_broll",
        "review_audio",
        "review_motion",
        "motion_apply_result",
    ):
        path = Path(str(outputs.get(key) or ""))
        assert path.is_file(), key
    assert (target / "showcase_out" / "dashboard.html").is_file()
    assert (target / "showcase_out" / "_dados" / "relatorios" / "dashboard.html").is_file()
    assert (target / "showcase_out" / "_dados" / "relatorios" / "YOUTUBE_UPLOAD.md").is_file()
    assert (target / "showcase_out" / "_dados" / "relatorios" / "CREDITS.md").is_file()
    motion_output = Path(str(outputs.get("motion_apply_result") or ""))
    assert (
        target / "showcase_out" / "vf_cut" / "_dados" / "state"
    ) in motion_output.parents
    assert not (
        target / "showcase_out" / "_dados" / "state" / "motion_apply_result.json"
    ).exists()
    assert (
        target
        / "showcase_out"
        / "_dados"
        / "relatorios"
        / "final_validation_report.json"
    ).is_file()
    dashboard_text = (target / "showcase_out" / "dashboard.html").read_text(
        encoding="utf-8"
    )
    assert "PASS" in dashboard_text
    assert not any(
        "vault_record_use_failed" in warning
        for warning in report["warnings"]
    )
    assert not any(
        "short_bottom_media_excessive_loop" in warning
        for warning in report["warnings"]
    )

    def fallback_engine(**kwargs: Any) -> dict[str, Any]:
        summary = fake_run_engine(**kwargs)
        if kwargs["engine"] == "vf_decup":
            summary["execution_mode"] = "seeded_fallback_aligner_unavailable"
            summary["decup_execution_mode"] = (
                "seeded_fallback_aligner_unavailable"
            )
        return summary

    monkeypatch.setattr(showcase_runner, "_run_engine", fallback_engine)
    fallback_report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert fallback_report["ok"] is True
    assert fallback_report["decup_execution_modes"]["vf_decup"] == (
        "seeded_fallback_aligner_unavailable"
    )
    assert fallback_report["execution_notes"]["vf_decup"] == (
        "seeded_fallback_aligner_unavailable"
    )
    assert "vf_decup:seeded_fallback_aligner_unavailable" in (
        fallback_report["warnings"]
    )
    assert fallback_report["composite_status"] == "PASS"

    def cached_engine(**kwargs: Any) -> dict[str, Any]:
        summary = fake_run_engine(**kwargs)
        summary["cache_hit"] = True
        return summary

    monkeypatch.setattr(showcase_runner, "_run_engine", cached_engine)
    cached_report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert cached_report["ok"] is True
    assert cached_report["decup_origin"] == {
        "vf_cut": "cache",
        "vf_decup": "cache",
    }
    assert not any(
        "cache" in warning and "decup" in warning
        for warning in cached_report["warnings"]
    )

    def failing_engine(**kwargs: Any) -> dict[str, Any]:
        if kwargs["engine"] == "vf_decup":
            raise showcase_runner.ShowcaseError("worker_failed", "falha simulada")
        return fake_run_engine(**kwargs)

    monkeypatch.setattr(showcase_runner, "_run_engine", failing_engine)
    failed = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert failed["ok"] is False
    assert failed["composite_status"] == "FAIL"
    assert failed["melt_executed"] is False
    assert failed["engines_validated"] == ["vf_cut"]
    assert "dual_decup" in failed["missing_effects"]
    assert Path(failed["comparison_html_path"]).is_file()
    assert any("vf_decup" in error for error in failed["errors"])
    assert ":ShowcaseError" not in " ".join(failed["errors"])
    assert any(
        error.startswith("vf_decup:worker_failed:falha simulada")
        for error in failed["errors"]
    )
    decup_error = next(
        item
        for item in failed["error_details"]
        if item["stage"] == "vf_decup"
    )
    assert decup_error["error_code"] == "worker_failed"
    assert decup_error["message"] == "falha simulada"
    assert decup_error["fix_hint"]


class _ScriptedStudio:
    def __init__(self, reports: list[Any]) -> None:
        self.reports = list(reports)
        self.calls = 0

    def run(self, _spec: Any) -> Any:
        self.calls += 1
        return self.reports.pop(0)


def _report(ok: bool, code: str = "") -> Any:
    errors = (
        []
        if ok
        else [{"code": code or "decup_failed", "message": code}]
    )
    return SimpleNamespace(ok=ok, errors=errors)


def test_v3_pip_synthesis_is_detected_in_final_kdenlive_xml() -> None:
    xml = (
        "<mlt><playlist id='p1'>"
        "<entry producer='chain0_t1' in='00:00:00.000' out='00:00:01.000'>"
        "<filter id='f1'><property name='mlt_service'>avfilter.crop</property></filter>"
        "<filter id='f2'><property name='mlt_service'>qtblend</property></filter>"
        "</entry>"
        "<entry producer='chain1_t1' in='00:00:00.000' out='00:00:01.000'>"
        "<filter id='f3'><property name='mlt_service'>qtblend</property></filter>"
        "</entry>"
        "</playlist></mlt>"
    )
    assert showcase_runner._count_v3_pip_entries(xml) == 1
    assert showcase_runner._count_v3_pip_entries("<mlt/>") == 0
    assert showcase_runner._count_v3_pip_entries("not-xml") == 0


def test_decup_fallback_only_on_aligner_unavailable() -> None:
    spec = SimpleNamespace()

    native_studio = _ScriptedStudio([_report(True)])
    seeds: list[bool] = []
    native_report, mode = showcase_runner._run_decup_with_fallback(
        studio=native_studio,
        decup_spec=spec,
        engine="vf_decup",
        allow_seed_fallback=True,
        seed_fn=lambda: seeds.append(True) or True,
    )
    assert native_report.ok is True
    assert mode == "native"
    assert native_studio.calls == 1
    assert seeds == []

    fallback_studio = _ScriptedStudio(
        [_report(False, "aligner_unavailable"), _report(True)]
    )
    seed_calls: list[bool] = []
    fallback_report, fallback_mode = showcase_runner._run_decup_with_fallback(
        studio=fallback_studio,
        decup_spec=spec,
        engine="vf_decup",
        allow_seed_fallback=True,
        seed_fn=lambda: seed_calls.append(True) or True,
    )
    assert fallback_report.ok is True
    assert fallback_mode == "seeded_fallback_aligner_unavailable"
    assert fallback_studio.calls == 2
    assert seed_calls == [True]

    failed_studio = _ScriptedStudio([_report(False, "validation_error")])
    failed_seeds: list[bool] = []
    with pytest.raises(showcase_runner.ShowcaseError) as exc_info:
        showcase_runner._run_decup_with_fallback(
            studio=failed_studio,
            decup_spec=spec,
            engine="vf_decup",
            allow_seed_fallback=True,
            seed_fn=lambda: failed_seeds.append(True) or True,
        )
    assert exc_info.value.code == "validation_error"
    assert failed_studio.calls == 1
    assert failed_seeds == []

    retry_failed_studio = _ScriptedStudio(
        [_report(False, "aligner_unavailable"), _report(False, "media_error")]
    )
    retry_seeds: list[bool] = []
    with pytest.raises(showcase_runner.ShowcaseError) as retry_exc:
        showcase_runner._run_decup_with_fallback(
            studio=retry_failed_studio,
            decup_spec=spec,
            engine="vf_decup",
            allow_seed_fallback=True,
            seed_fn=lambda: retry_seeds.append(True) or True,
        )
    assert retry_exc.value.code == "media_error"
    assert retry_failed_studio.calls == 2
    assert retry_seeds == [True]

    cut_studio = _ScriptedStudio([_report(False, "aligner_unavailable")])
    cut_seeds: list[bool] = []
    with pytest.raises(showcase_runner.ShowcaseError) as cut_exc:
        showcase_runner._run_decup_with_fallback(
            studio=cut_studio,
            decup_spec=spec,
            engine="vf_cut",
            allow_seed_fallback=True,
            seed_fn=lambda: cut_seeds.append(True) or True,
        )
    assert cut_exc.value.code == "aligner_unavailable"
    assert cut_seeds == []


def test_structured_worker_runner_preserves_error_code_on_exit_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_protocol(command: list[str], **_kwargs: Any) -> Any:
        return subprocess.CompletedProcess(
            command,
            1,
            stdout=json.dumps(
                {"ok": False, "error_code": "aligner_unavailable"}
            ),
            stderr="",
        )

    monkeypatch.setattr(showcase_runner.subprocess, "run", failing_protocol)
    payload = showcase_runner._structured_worker_runner(
        [
            "uv",
            "run",
            "--project",
            "packages/vf-decupp",
            "vf-decup",
            "protocol-run",
            "--request-json",
            "request.json",
        ],
        cwd=ROOT,
        timeout_sec=10.0,
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "aligner_unavailable"

    def broken_protocol(command: list[str], **_kwargs: Any) -> Any:
        return subprocess.CompletedProcess(
            command,
            1,
            stdout="not-json",
            stderr="traceback",
        )

    monkeypatch.setattr(
        showcase_runner.subprocess,
        "run",
        broken_protocol,
    )
    with pytest.raises(WorkerBridgeError) as exc_info:
        showcase_runner._structured_worker_runner(
            [
                "uv",
                "run",
                "--project",
                "packages/vf-decupp",
                "vf-decup",
                "protocol-run",
                "--request-json",
                "request.json",
            ],
            cwd=ROOT,
            timeout_sec=10.0,
        )
    assert exc_info.value.code == "worker_failed"


def _full_vault_catalog() -> VaultEnumCatalog:
    base = _vault_catalog()
    return base.model_copy(
        update={
            "audio_ids": {
                "sfx": ["1:Pop", "2:Whoosh", "3:Click", "5:Impact"],
                "music": ["9:Tech Pulse", "10:Ambient Bed"],
            }
        }
    )


def _full_vault_info() -> dict[str, Any]:
    catalog = _full_vault_catalog()

    def _video(index: int) -> dict[str, Any]:
        return {
            "id": 13 + index,
            "title": f"Vault Showcase Clip {index + 1}",
            "tags": ["tema:tech", "tipo:video", "orient:landscape"],
            "required_tag": "tema:tech",
        }

    def _image(index: int) -> dict[str, Any]:
        return {
            "id": 123 + index,
            "title": f"Vault Showcase Photo {index + 1}",
            "tags": ["tema:tech", "tipo:image", "orient:landscape"],
            "required_tag": "tema:tech",
        }

    sfx = {
        "whoosh": {
            "id": 2,
            "title": "Whoosh",
            "tags": ["sfx:whoosh", "tipo:sfx"],
            "required_tag": "sfx:whoosh",
        },
        "pop": {
            "id": 1,
            "title": "Pop",
            "tags": ["sfx:pop", "tipo:sfx"],
            "required_tag": "sfx:pop",
        },
        "impact": {
            "id": 5,
            "title": "Impact",
            "tags": ["sfx:impact", "tipo:sfx"],
            "required_tag": "sfx:impact",
        },
        "click": {
            "id": 3,
            "title": "Click",
            "tags": ["sfx:click", "tipo:sfx"],
            "required_tag": "sfx:click",
        },
    }
    music_items = [
        {
            "id": 9,
            "title": "Tech Pulse",
            "tags": ["music:tech", "tipo:music"],
            "required_tag": "music:tech",
        },
        {
            "id": 10,
            "title": "Ambient Bed",
            "tags": ["music:ambient", "tipo:music"],
            "required_tag": "music:ambient",
        },
    ]
    return {
        "data_dir": "/tmp/showcase_vault",
        "catalog": catalog.model_dump(mode="json"),
        "video": _video(0),
        "image": _image(0),
        "videos": [_video(index) for index in range(18)],
        "images": [_image(index) for index in range(18)],
        "sfx": sfx,
        "sfx_items": list(sfx.values()),
        "music": music_items[0],
        "music_items": music_items,
        "music_beds": music_items,
    }


def _high_retention_transcript(duration: float) -> dict[str, Any]:
    sentences: list[dict[str, Any]] = []
    start = 0.0
    index = 0
    while start < duration - 0.05:
        end = min(duration, start + 3.4)
        if end <= start:
            break
        sentences.append(
            {
                "edited_start_sec": round(start, 3),
                "edited_end_sec": round(end, 3),
                "text": (
                    f"tecnologia edicao video rapida qualidade conteudo {index}"
                ),
            }
        )
        start += 4.0
        index += 1
    return {
        "schema_version": 1,
        "source_video": "showcase_video.mp4",
        "edited_duration_sec": round(duration, 6),
        "width": 1920,
        "height": 1080,
        "fps_num": 30,
        "fps_den": 1,
        "sentences": sentences,
    }


def _plan_events_sorted(plan: Any) -> list[float]:
    starts = [
        *[float(item.start_sec) for item in plan.brolls],
        *[float(item.start_sec) for item in plan.mographs],
        *[float(item.start_sec) for item in plan.camera_fx],
    ]
    return sorted({round(value, 3) for value in starts})


def _high_retention_plan_files(
    tmp_path: Path,
    plan: Any,
    transcript: dict[str, Any],
) -> tuple[Path, dict[str, Any], Path]:
    showcase_out = tmp_path / "showcase_out"
    showcase_out.mkdir(parents=True, exist_ok=True)
    plan_path = showcase_out / "vf_cut_edit_plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    transcript_path = tmp_path / "edited_transcript.json"
    transcript_path.write_text(json.dumps(transcript), encoding="utf-8")
    engines: dict[str, Any] = {
        "vf_cut": {
            "plan_path": str(plan_path),
            "edited_transcript_path": str(transcript_path),
        },
        "vf_decup": {},
    }
    return showcase_out, engines, plan_path


def test_long_showcase_plan_distributes_six_acts_with_real_camera_fx() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    duration = 600.0
    plan = showcase_fixtures.build_showcase_edit_plan(
        edited_duration_sec=duration,
        recipe=recipe,
        vault_enum=vault,
        vault_info=vault_info,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(plan, recipe, vault, duration) == []
    plan = showcase_runner._ensure_full_showcase_plan(
        plan,
        duration=duration,
        recipe=recipe,
        vault_enum=vault,
        vault_info=vault_info,
    )
    assert validate_edit_plan(plan, recipe, vault, duration) == []
    required = list(showcase_runner._REQUIRED_CAMERA_FX)
    assert {item.effect for item in plan.camera_fx} == set(required)
    for item in plan.camera_fx:
        camera_duration = item.end_sec - item.start_sec
        assert 0.0 < camera_duration <= 15.0
        assert camera_duration <= min(10.0, max(2.5, duration * 0.04)) + 1e-6
    # B-rolls are distinct, spread after t=5s and never collide with MoGraph.
    broll_ids = {item.vault_asset_id for item in plan.brolls}
    assert len(plan.brolls) >= 6
    assert len(broll_ids) >= 6
    assert sum(1 for item in plan.brolls if item.start_sec > 5.0) >= 3
    assert max(item.start_sec for item in plan.brolls) >= 0.8 * duration
    for broll in plan.brolls:
        for mograph in plan.mographs:
            assert not (
                broll.start_sec < mograph.end_sec - 1e-9
                and mograph.start_sec < broll.end_sec - 1e-9
            ), (broll.slot_id, mograph.slot_id)
    pip_corners = {
        item.pip_corner for item in plan.brolls if item.pip_narrator
    }
    assert {"top_right", "bottom_right"}.issubset(pip_corners)
    assert any(not item.pip_narrator for item in plan.brolls)
    templates = {item.template for item in plan.mographs}
    assert {"lower_third", "stat_card", "site_3d"}.issubset(templates)
    assert templates.intersection({"headline_card", "chart_card"})
    mograph_ids = {item.slot_id for item in plan.mographs}
    broll_ids = {item.slot_id for item in plan.brolls}
    assert len(plan.sfx) >= 4
    assert len({item.vault_asset_id for item in plan.sfx}) >= 4
    assert all(
        item.linked_slot_id in mograph_ids | broll_ids
        for item in plan.sfx
    )
    assert len(plan.music) == 2
    assert len({item.vault_asset_id for item in plan.music}) == 2
    assert plan.captions.style_rotation == list(
        showcase_fixtures.SHOWCASE_CAPTION_STYLE_ROTATION
    )
    assert plan.captions.size_rotation == list(
        showcase_fixtures.SHOWCASE_CAPTION_SIZE_ROTATION
    )


def test_phase5_full_cover_plans_for_dark_and_narrator_overlay() -> None:
    vault = _vault_catalog()
    vault_info = _vault_info()
    for recipe_name, pip_mode, caption_preset in (
        ("long_dark_full_broll", "none", "obsidian_amber"),
        ("long_broll_narrator_overlay", "always", "royal_electric"),
    ):
        recipe = load_recipe_spec(ROOT / "recipes" / f"{recipe_name}.md")
        assert recipe.pip_mode == pip_mode
        assert recipe.caption_preset == caption_preset
        for duration in (6.0, 120.0, 600.0):
            plan = showcase_fixtures.build_showcase_edit_plan(
                edited_duration_sec=duration,
                recipe=recipe,
                vault_enum=vault,
                vault_info=vault_info,
                recipe_slug=recipe.slug,
                screenshot_path="/tmp/vf_site.png",
            )
            assert validate_edit_plan(plan, recipe, vault, duration) == []
            assert plan.brolls
            assert plan.brolls[0].start_sec == 0.0
            assert plan.brolls[-1].end_sec == pytest.approx(duration, abs=1e-6)
            for left, right in zip(
                plan.brolls,
                plan.brolls[1:],
                strict=False,
            ):
                assert right.start_sec == pytest.approx(left.end_sec, abs=1e-6)
                assert right.vault_asset_id != left.vault_asset_id
            for item in plan.brolls:
                slot_duration = item.end_sec - item.start_sec
                assert slot_duration >= recipe.broll_duration_sec[0] - 1e-6
                assert slot_duration <= recipe.broll_duration_sec[1] + 1e-6
                assert item.motion in showcase_fixtures._FULL_COVER_KEN_BURNS
                if duration >= 120.0:
                    assert 3.5 - 1e-6 <= slot_duration <= 5.5 + 1e-6
                if pip_mode == "none":
                    assert item.pip_narrator is False
                else:
                    assert item.pip_narrator is True
                    assert item.pip_corner in {"top_right", "top_left"}
            if pip_mode == "always" and duration >= 120.0:
                assert {item.pip_corner for item in plan.brolls} >= {
                    "top_right",
                    "top_left",
                }
            assert plan.mographs
            assert plan.sfx
            assert plan.music
            assert plan.camera_fx == []
            assert plan.captions.style_rotation == []
            assert plan.captions.safe_area_enforced is True


def _build_phase5_style_project(
    tmp_path: Path,
    *,
    overlay: bool,
) -> Path:
    from vf_core.contracts import JobState
    from vf_core.envelope import _apply_v4_pip_drawbox_filters
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveCropSpec,
        KdenliveProfile,
        KdenliveProjectSpec,
        KdenliveTrackSpec,
        KdenliveTransformKeyframe,
        compile_kdenlive_project,
    )

    source = tmp_path / "source.mp4"
    source.write_bytes(b"x")
    broll_video = tmp_path / "broll.mp4"
    broll_video.write_bytes(b"x")
    broll_image = tmp_path / "broll.png"
    broll_image.write_bytes(b"x")
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"x")
    profile = KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)

    def _clip(
        asset_id: str,
        *,
        start: int = 0,
        duration: int = 180,
        source_in: int = 0,
        transform: list[KdenliveTransformKeyframe] | None = None,
        crop: KdenliveCropSpec | None = None,
    ) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id=asset_id,
            timeline_in_frame=start,
            source_in_frame=source_in,
            duration_frames=duration,
            av_group_key=f"{asset_id}-{start}",
            transform_keyframes=list(transform or []),
            crop=crop,
        )

    kb = [
        KdenliveTransformKeyframe(
            frame_offset=0, x=0, y=0, width=1920, height=1080
        ),
        KdenliveTransformKeyframe(
            frame_offset=89, x=-58, y=-32, width=2035, height=1145
        ),
    ]
    pip_rect = [
        KdenliveTransformKeyframe(
            frame_offset=0, x=1248, y=54, width=576, height=324
        )
    ]
    pip_crop = KdenliveCropSpec(left=269, right=269, top=151, bottom=151)
    tracks = [
        KdenliveTrackSpec(name="A1 Voz", kind="audio", clips=[_clip("audio")]),
        KdenliveTrackSpec(
            name="A2 SFX",
            kind="audio",
            clips=[_clip("audio", duration=60)],
        ),
        KdenliveTrackSpec(name="A3 Música", kind="audio", clips=[_clip("audio")]),
        KdenliveTrackSpec(
            name="V1 Principal",
            kind="video",
            clips=[],
            hide=not overlay,
        ),
        KdenliveTrackSpec(
            name="V2 B-Roll",
            kind="video",
            clips=[
                _clip("broll_video", duration=90, transform=kb),
                _clip("broll_image", start=90, duration=90, transform=kb),
            ],
        ),
        KdenliveTrackSpec(
            name="V3 Motion",
            kind="video",
            clips=[_clip("broll_video", start=30, duration=60, transform=kb)],
        ),
    ]
    if overlay:
        tracks.append(
            KdenliveTrackSpec(
                name="V4 PiP",
                kind="video",
                clips=[
                    _clip(
                        "source",
                        duration=90,
                        transform=pip_rect,
                        crop=pip_crop,
                    ),
                    _clip(
                        "source",
                        start=90,
                        duration=90,
                        source_in=90,
                        transform=pip_rect,
                        crop=pip_crop,
                    ),
                ],
            )
        )
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=180,
                width=1920,
                height=1080,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="audio",
                path=str(audio),
                kind="audio",
                duration_frames=180,
                sample_rate=48000,
                channels=2,
                audio_index=0,
            ),
            KdenliveAsset(
                asset_id="broll_video",
                path=str(broll_video),
                kind="video",
                duration_frames=90,
                width=1920,
                height=1080,
                fps_num=30,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="broll_image",
                path=str(broll_image),
                kind="image",
                duration_frames=90,
                width=1920,
                height=1080,
            ),
        ],
        tracks=tracks,
    )
    output = tmp_path / ("overlay.kdenlive" if overlay else "dark.kdenlive")
    compile_kdenlive_project(spec, output)
    _apply_v4_pip_drawbox_filters(
        output,
        job=JobState(
            job_id="style",
            project_dir=str(tmp_path),
            source_video=str(source),
        ),
        profile=profile,
    )
    return output


def test_phase5_style_long_projects_xml_contract(tmp_path: Path) -> None:
    dark = showcase_runner._audit_style_long_project(
        _build_phase5_style_project(tmp_path, overlay=False),
        key="long_dark_full_broll",
        pip_mode="none",
    )
    assert dark["ok"] is True, dark["issues"]
    assert dark["metrics"]["v1_hidden"] is True
    assert dark["metrics"]["v1_entry_count"] == 0
    assert dark["metrics"]["v2_coverage_pct"] >= 99.0
    assert dark["metrics"]["v2_internal_blanks"] == []
    assert dark["metrics"]["ken_burns_entries"] == dark["metrics"]["v2_entry_count"]
    assert dark["metrics"]["v4_present"] is False
    assert dark["metrics"]["black_bar_issues"] == []

    overlay_dir = tmp_path / "overlay"
    overlay_dir.mkdir()
    overlay = showcase_runner._audit_style_long_project(
        _build_phase5_style_project(overlay_dir, overlay=True),
        key="long_broll_narrator_overlay",
        pip_mode="always",
    )
    assert overlay["ok"] is True, overlay["issues"]
    assert overlay["metrics"]["v2_coverage_pct"] >= 99.0
    assert overlay["metrics"]["v2_internal_blanks"] == []
    assert overlay["metrics"]["v4_coverage_pct"] >= 99.0
    assert overlay["metrics"]["v4_internal_blanks"] == []
    assert overlay["metrics"]["v4_crop_entries"] == 2
    assert overlay["metrics"]["v4_drawbox_entries"] == 2
    assert overlay["metrics"]["v4_top_corner_entries"] == 2
    assert overlay["metrics"]["black_bar_issues"] == []


def test_phase5_showcase_shorts_use_new_phase4_caption_presets() -> None:
    presets = showcase_runner._SHOWCASE_SHORT_CAPTION_PRESETS
    assert {
        "emerald_dark",
        "sunset_coral",
        "ivory_editorial",
        "lavender_night",
    } <= set(presets.values())
    assert set(presets) == {
        "short_derived_9x16",
        "short_standalone_9x16",
        "short_01",
        "short_02",
        "short_03",
    }


def test_camera_fx_catalog_slots_are_bounded_for_long_video() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    slots = showcase_runner._camera_fx_catalog_slots(
        600.0,
        recipe.allowed_camera_fx,
    )
    assert [item["effect"] for item in slots] == list(
        showcase_runner._REQUIRED_CAMERA_FX
    )
    for item in slots:
        assert 0.0 < item["end_sec"] - item["start_sec"] <= 10.0
    for previous, current in zip(slots, slots[1:], strict=False):
        assert previous["end_sec"] <= current["start_sec"]
    assert slots[-1]["start_sec"] >= 300.0


def test_fixture_media_native_1080p_and_auto_approved_in_showcase_vault(
    tmp_path: Path,
) -> None:
    from PIL import Image

    from vf_core.ffmpeg import probe_media

    media = showcase_fixtures.generate_showcase_media(tmp_path, force=True)
    clips = media["vault_clips"]
    photos = media["broll_photos"]
    assert len(clips) == 6 and len(set(clips)) == 6
    assert len(photos) == 3 and len(set(photos)) == 3
    sfx_files = [Path(item) for item in media["sfx_files"]]
    assert len(sfx_files) == 22
    sfx_categories: dict[str, int] = {}
    for spec in showcase_fixtures.SFX_SPECS:
        category = str(spec["category"])
        sfx_categories[category] = sfx_categories.get(category, 0) + 1
    assert sfx_categories == {
        "whoosh": 6,
        "pop": 6,
        "click": 6,
        "hit": 4,
    }
    assert len({path.read_bytes() for path in sfx_files}) == 22
    assert len(media["music_files"]) == 2
    clip_fps: set[int] = set()
    for clip_path in clips:
        probe = probe_media(Path(clip_path))
        assert (probe.width, probe.height) == (1920, 1080)
        assert probe.duration_sec >= 5.0
        clip_fps.add(int(probe.fps_num))
    assert {30, 60}.issubset(clip_fps)
    for photo_path in photos:
        with Image.open(photo_path) as image:
            assert image.size == (1920, 1080)
    for music_path in media["music_files"]:
        probe = probe_media(Path(music_path))
        assert probe.duration_sec >= 60.0
        assert Path(music_path).name in {"music_01.wav", "music_02.wav"}
    short_vertical = probe_media(Path(media["short_vertical"]))
    assert (short_vertical.width, short_vertical.height) == (1080, 1920)
    assert int(short_vertical.fps_num) == 30
    assert short_vertical.duration_sec >= 8.0
    assert short_vertical.has_audio is True
    short_transcript = json.loads(
        Path(media["short_transcript"]).read_text(encoding="utf-8")
    )
    assert short_transcript["edited_duration_sec"] >= 8.0
    assert (short_transcript["width"], short_transcript["height"]) == (1080, 1920)
    assert len(short_transcript["sentences"]) == 2
    assert showcase_fixtures.FIXTURE_VERSION >= 4
    fixture_result = showcase_fixtures.generate_fixtures(
        tmp_path,
        synthetic=True,
        seed_vault=True,
        workspace_root=ROOT,
    )
    vault_info = fixture_result["vault"]
    assert len(vault_info["videos"]) == 6
    assert len(vault_info["images"]) == 3
    assert set(vault_info["sfx"]) >= {"whoosh", "pop", "impact", "click"}
    assert len(vault_info["music_items"]) == 2
    assert all(
        item.get("status") == "approved"
        for group in (
            vault_info["videos"],
            vault_info["images"],
            vault_info["sfx_items"],
            vault_info["music_items"],
        )
        for item in group
    )
    vault_db = Path(fixture_result["vault_data_dir"]) / "broll.db"
    assert vault_db.is_file()
    with sqlite3.connect(vault_db) as connection:
        statuses = {
            str(row[0])
            for row in connection.execute(
                "SELECT DISTINCT status FROM assets"
            ).fetchall()
        }
    assert statuses == {"approved"}
    catalog = VaultEnumCatalog.model_validate(vault_info["catalog"])
    assert len(catalog.audio_ids["sfx"]) >= 4
    assert len(catalog.audio_ids["music"]) >= 2
    assert "tema:tech" in catalog.tags_by_type["video"]
    assert "tema:tech" in catalog.tags_by_type["image"]


def test_keep_out_cache_and_central_kdenlive_plus_missing_job_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteKeep"
    target.mkdir()
    showcase_out = target / "showcase_out"
    showcase_out.mkdir()
    sentinel = showcase_out / "keep_me.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    cache_dir = tmp_path / "decup_cache"
    cache_dir.mkdir()
    cache_sentinel = cache_dir / "cache_keep.txt"
    cache_sentinel.write_text("cache", encoding="utf-8")
    captured: list[dict[str, Any]] = []

    def fake_generate_fixtures(
        target_dir: Path | str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return _fake_fixture_result(Path(target_dir))

    def fake_run_engine(**kwargs: Any) -> dict[str, Any]:
        captured.append(dict(kwargs))
        engine = str(kwargs["engine"])
        engine_out = Path(kwargs["showcase_out"]) / engine
        engine_out.mkdir(parents=True, exist_ok=True)
        final = engine_out / f"showcase_video_{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        final.with_name(f"{final.name}.ass").write_text(
            "[Script Info]\n[Events]\nDialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,ok\n",
            encoding="utf-8",
        )
        job_state = engine_out / "job_state.json"
        job_state.write_text("{}", encoding="utf-8")
        plan_path = Path(kwargs["showcase_out"]) / f"{engine}_edit_plan.json"
        plan_path.write_text("{}", encoding="utf-8")
        return {
            "ok": True,
            "engine": engine,
            "status": "completed",
            "execution_mode": (
                "pre_revised"
                if kwargs.get("pre_revised_job_state") is not None
                else "native"
            ),
            "decup_execution_mode": (
                "pre_revised"
                if kwargs.get("pre_revised_job_state") is not None
                else "native"
            ),
            "pre_revised_job_state": str(
                kwargs.get("pre_revised_job_state") or ""
            ),
            "output_dir": str(engine_out),
            "job_state_path": str(job_state),
            "edited_transcript_path": "",
            "audio_envelope_path": "",
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": 4,
            "words_kept": 25,
            "elapsed_sec": 0.1,
            "kdenlive_valid": True,
            "plan_path": str(plan_path),
            "metrics": {},
        }

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        return {
            "engine": engine,
            "ok": True,
            "checks": {name: True for name in _ALL_EFFECT_CHECKS},
            "counts": {},
        }

    def fake_comparison(
        *,
        showcase_out: Path,
        engines: dict[str, dict[str, Any]],
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], Path, Path]:
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        html_path.write_text("<html>comparison</html>\n", encoding="utf-8")
        json_path.write_text(
            json.dumps({"ok": all(item.get("ok") for item in engines.values())}),
            encoding="utf-8",
        )
        return (
            {
                "winner": "vf_cut",
                "ok": True,
                "engines": {
                    "vf_cut": {"passed": True, "failure_reasons": []},
                    "vf_decup": {"passed": True, "failure_reasons": []},
                },
            },
            html_path,
            json_path,
        )

    def fake_shorts(
        *,
        showcase_out: Path,
        **_kwargs: Any,
    ) -> tuple[dict[str, str], list[str]]:
        shorts_dir = showcase_out / "shorts"
        shorts_dir.mkdir(parents=True, exist_ok=True)
        outputs: dict[str, str] = {}
        for key, name in (
            ("derived", "short_derived_9x16"),
            ("standalone", "short_standalone_9x16"),
        ):
            target_file = shorts_dir / f"{name}.kdenlive"
            target_file.write_text("<mlt/>", encoding="utf-8")
            target_file.with_name(f"{target_file.name}.ass").write_text(
                "[Script Info]\n[Events]\nDialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,ok\n",
                encoding="utf-8",
            )
            outputs[key] = str(target_file)
        for key in ("short_01", "short_02", "short_03"):
            legacy_dir = showcase_out / key
            legacy_dir.mkdir(parents=True, exist_ok=True)
            target_file = legacy_dir / f"{key}.kdenlive"
            target_file.write_text("<mlt/>", encoding="utf-8")
            target_file.with_name(f"{target_file.name}.ass").write_text(
                "[Script Info]\n[Events]\nDialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,ok\n",
                encoding="utf-8",
            )
            outputs[key] = str(target_file)
        _write_fake_shorts_meta(showcase_out, outputs)
        return outputs, []

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        fake_generate_fixtures,
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", fake_run_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", fake_comparison)
    monkeypatch.setattr(showcase_runner, "_create_shorts", fake_shorts)

    def fake_validate(
        kdenlive_path: Path | str,
        job_state_path: Path | str,
        output_dir: Path,
    ) -> dict[str, Any]:
        _ = job_state_path, output_dir
        if not str(kdenlive_path).strip() or not Path(str(kdenlive_path)).is_file():
            return {"ok": False, "errors": ["kdenlive_missing"], "warnings": []}
        return {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_letterbox_crop_detected": False,
                "short_double_crop_detected": False,
            },
        }

    monkeypatch.setattr(
        showcase_runner, "_validate_published_project", fake_validate
    )

    job_state = tmp_path / "pre_revised.json"
    job_state.write_text("{}", encoding="utf-8")
    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
        auto_approve_clean=True,
        decup_cache_dir=cache_dir,
        keep_out=True,
        cut_job_state=job_state,
        decup_job_state=job_state,
    )
    assert report["ok"] is True
    assert report["composite_status"] == "PASS"
    assert report["decup_origin"] == {
        "vf_cut": "pre_revised",
        "vf_decup": "pre_revised",
    }
    assert not any(
        "pre_revised" in warning
        for warning in report["warnings"]
    )
    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert cache_sentinel.read_text(encoding="utf-8") == "cache"
    assert len(captured) == 5
    assert all(item["auto_approve_clean"] is True for item in captured)
    prepared_media_dir = (
        target / "showcase_out" / "_cache" / "prepared_media"
    ).resolve()
    assert prepared_media_dir.is_dir()
    assert all(
        Path(item["prepared_media_cache_dir"]).resolve()
        == prepared_media_dir
        for item in captured
    )
    assert all(
        Path(item["broll_shared_cache_dir"]).resolve()
        == prepared_media_dir
        for item in captured
    )
    assert captured[0]["pre_revised_job_state"] == job_state.resolve()
    assert captured[1]["pre_revised_job_state"] == job_state.resolve()
    assert {item["engine"] for item in captured[2:]} == {
        "long_dark_full_broll",
        "long_broll_narrator_overlay",
        "long_dynamic_ready_16x9",
    }
    kdenlive_dir = report["outputs"]["kdenlive_dir"]
    assert Path(kdenlive_dir).is_dir()
    expected_names = (
        "01_longo_vf_cut_completo_16x9",
        "02_longo_vf_decup_completo_16x9",
        "03_short_derivado_longo_9x16",
        "04_short_standalone_9x16",
        "05_short_01_full_face_9x16",
        "06_short_02_split_screen_9x16",
        "07_short_03_screen_speaker_split_9x16",
        "08_longo_dark_100_broll_16x9",
        "09_longo_narrator_overlay_broll_16x9",
        "10_longo_dinamico_pronto_16x9",
    )
    for name in expected_names:
        kdenlive = Path(kdenlive_dir) / f"{name}.kdenlive"
        assert kdenlive.is_file()
        assert kdenlive.with_name(f"{kdenlive.name}.ass").is_file()
    assert len(report["outputs"]["kdenlive_files"]) == 10
    # Missing pre-revised job state is fail-closed before any fixture worker.
    def fail_if_called(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("fixtures must not run for missing job state")

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        fail_if_called,
    )
    missing = tmp_path / "missing_job.json"
    with pytest.raises(showcase_runner.ShowcaseError) as exc_info:
        showcase_runner.run_showcase(
            target,
            synthetic=True,
            workspace_root=ROOT,
            cut_job_state=missing,
        )
    assert exc_info.value.code == "file_not_found"


def test_collect_nested_warnings_prefixes_dedupes_and_sorts() -> None:
    payload = {
        "warnings": ["top:warn"],
        "engines": {
            "vf_cut": {
                "decup_report": {"warnings": ["decup_aligner_slow"]},
                "pipeline_report": {
                    "warnings": [
                        "broll_image_upscaled: local.png",
                        "vault_record_use_failed: timeout",
                        "broll_image_upscaled: local.png",
                    ]
                },
            },
            "vf_decup": {
                "artifacts": {
                    "audio": {
                        "warnings": ["dialogue_lufs_target_not_reached"]
                    }
                }
            },
        },
        "shorts_validation": {
            "derived": {
                "warnings": ["incomplete_attributions: x"]
            }
        },
        "shorts": {"warnings": ["face_tracking_fallback_centered"]},
    }
    warnings = showcase_runner._collect_nested_warnings(payload)
    assert warnings == sorted(set(warnings))
    assert "top:warn" in warnings
    assert "decup:aligner_slow" in warnings
    assert "broll:image_upscaled: local.png" in warnings
    assert "broll:vault_record_use_failed: timeout" in warnings
    assert "audio:dialogue_lufs_target_not_reached" in warnings
    assert "validation:incomplete_attributions: x" in warnings
    assert "shorts:face_tracking_fallback_centered" in warnings
    assert warnings.count("broll:image_upscaled: local.png") == 1


def test_run_showcase_reports_honest_gates_warnings_and_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteFase5"
    target.mkdir()
    golden_model = showcase_fixtures.build_golden_reference("showcase_video.mp4")
    validation_calls: list[tuple[str, str, str]] = []
    fail_derived = {"value": False}

    def fake_generate_fixtures(
        target_dir: Path | str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return _fake_fixture_result(Path(target_dir))

    def fake_run_engine(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        showcase_out = Path(kwargs["showcase_out"])
        engine_out = showcase_out / engine
        engine_out.mkdir(parents=True, exist_ok=True)
        final = engine_out / f"showcase_video_{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        job_state = engine_out / "job_state.json"
        job_state.write_text("{}", encoding="utf-8")
        plan_path = showcase_out / f"{engine}_edit_plan.json"
        plan_path.write_text("{}", encoding="utf-8")
        return {
            "ok": True,
            "engine": engine,
            "status": "completed",
            "execution_mode": "native",
            "decup_execution_mode": "native",
            "output_dir": str(engine_out),
            "job_state_path": str(job_state),
            "edited_transcript_path": "",
            "audio_envelope_path": "",
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": 4,
            "words_kept": 25,
            "elapsed_sec": 0.1,
            "kdenlive_valid": True,
            "plan_path": str(plan_path),
            "metrics": {},
            "decup_report": {
                "warnings": ["decup_aligner_slow"],
                "errors": [],
            },
            "pipeline_report": {
                "warnings": [
                    "broll_image_upscaled: local.png",
                    "vault_record_use_failed: timeout",
                    "broll_image_upscaled: local.png",
                ],
                "errors": [],
            },
        }

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        return {
            "engine": engine,
            "ok": True,
            "checks": {name: True for name in _ALL_EFFECT_CHECKS},
            "counts": {},
        }

    def fake_comparison(
        *,
        showcase_out: Path,
        engines: dict[str, dict[str, Any]],
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], Path, Path]:
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        html_path.write_text("<html>comparison</html>\n", encoding="utf-8")
        json_path.write_text(
            json.dumps(
                {
                    "ok": True,
                    "golden_mode": "explicit_golden",
                    "reference_mode": "golden_file",
                }
            ),
            encoding="utf-8",
        )
        return (
            {
                "winner": "vf_cut",
                "ok": True,
                "golden_mode": "explicit_golden",
                "reference_mode": "golden_file",
                "golden": golden_model.model_dump(mode="json"),
                "engines": {
                    "vf_cut": {
                        "passed": True,
                        "failure_reasons": [],
                    },
                    "vf_decup": {
                        "passed": False,
                        "failure_reasons": ["lost_words=19"],
                    },
                },
            },
            html_path,
            json_path,
        )

    def fake_shorts(
        *,
        showcase_out: Path,
        **_kwargs: Any,
    ) -> tuple[dict[str, str], list[str]]:
        shorts_dir = showcase_out / "shorts"
        shorts_dir.mkdir(parents=True, exist_ok=True)
        outputs: dict[str, str] = {}
        for key, name in (
            ("derived", "short_derived_9x16"),
            ("standalone", "short_standalone_9x16"),
        ):
            target_file = shorts_dir / f"{name}.kdenlive"
            target_file.write_text("<mlt/>", encoding="utf-8")
            outputs[key] = str(target_file)
        _write_fake_shorts_meta(showcase_out, outputs)
        return outputs, []

    def fake_validate(
        kdenlive_path: Path | str,
        job_state_path: Path | str,
        output_dir: Path,
    ) -> dict[str, Any]:
        kdenlive = Path(str(kdenlive_path))
        validation_calls.append(
            (str(kdenlive), str(job_state_path), str(output_dir))
        )
        if not kdenlive.is_file():
            return {"ok": False, "errors": ["kdenlive_missing"], "warnings": []}
        if fail_derived["value"] and "03_short_derivado" in kdenlive.name:
            return {
                "ok": False,
                "errors": ["short_double_crop_detected"],
                "warnings": [],
                "editorial_checks": {
                    "short_letterbox_crop_detected": False,
                    "short_double_crop_detected": True,
                },
            }
        return {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_letterbox_crop_detected": False,
                "short_double_crop_detected": False,
            },
        }

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        fake_generate_fixtures,
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", fake_run_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", fake_comparison)
    monkeypatch.setattr(showcase_runner, "_create_shorts", fake_shorts)
    monkeypatch.setattr(
        showcase_runner, "_validate_published_project", fake_validate
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert report["pipeline_ok"] is True
    assert report["all_gates_passed"] is False
    assert report["ok"] is False
    assert report["ok"] == bool(
        report["pipeline_ok"] and report["all_gates_passed"]
    )
    assert report["composite_status"] == "PASS_COM_ALERTA_GOLDEN"
    assert report["decup_origin"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }
    assert report["golden_passed"] == {
        "vf_cut": True,
        "vf_decup": False,
    }
    assert report["golden_failure_reasons"] == {
        "vf_cut": [],
        "vf_decup": ["lost_words=19"],
    }
    assert report["all_gates_passed"] is False
    assert report["reference_mode"] == "golden_file"
    assert report["shorts_validation"]["derived"]["ok"] is True
    assert report["shorts_validation"]["standalone"]["ok"] is True
    assert report["long_validation"]["vf_cut"]["ok"] is True
    assert report["long_validation"]["vf_decup"]["ok"] is True
    assert len(validation_calls) == 7
    kdenlive_dir = (target / "showcase_out" / "kdenlive").resolve()
    assert all(
        str(Path(call[2]).resolve()) == str(kdenlive_dir)
        for call in validation_calls
    )
    assert all(
        Path(call[0]).parent.resolve() == kdenlive_dir
        for call in validation_calls
    )
    warnings = report["warnings"]
    assert warnings == sorted(set(warnings))
    assert "broll:image_upscaled: local.png" in warnings
    assert "broll:vault_record_use_failed: timeout" in warnings
    assert "decup:aligner_slow" in warnings
    outputs = report["outputs"]
    assert Path(outputs["kdenlive_dir"]).is_dir()
    assert isinstance(outputs["kdenlive_files"], dict)
    assert len(outputs["kdenlive_files"]) == 7
    assert all(Path(item).is_file() for item in outputs["kdenlive_files"].values())
    for key in ("golden_reference", "edit_plan_seed", "benchmark_html"):
        assert Path(outputs[key]).is_file(), key
    assert json.loads(
        Path(outputs["golden_reference"]).read_text(encoding="utf-8")
    ) == golden_model.model_dump(mode="json")
    assert report["golden_reference_path"] == outputs["golden_reference"]
    dashboard_html = (target / "showcase_out" / "dashboard.html").read_text(
        encoding="utf-8"
    )
    legacy_dashboard_html = (
        target / "showcase_out" / "_dados" / "relatorios" / "dashboard.html"
    ).read_text(encoding="utf-8")
    for html_text in (dashboard_html, legacy_dashboard_html):
        assert "PASS_COM_ALERTA_GOLDEN" in html_text
        assert "lost_words=19" in html_text
        assert "golden_failure_reasons" in html_text
        assert "pipeline_ok" in html_text
        assert "all_gates_passed" in html_text
    saved_alert = json.loads(
        (target / "showcase_out" / "showcase_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved_alert["ok"] is False
    assert saved_alert["pipeline_ok"] is True
    assert saved_alert["all_gates_passed"] is False
    assert saved_alert["golden_failure_reasons"] == {
        "vf_cut": [],
        "vf_decup": ["lost_words=19"],
    }
    validation_report = json.loads(
        (
            target
            / "showcase_out"
            / "_dados"
            / "relatorios"
            / "final_validation_report.json"
        ).read_text(encoding="utf-8")
    )
    assert validation_report["ok"] is False
    assert validation_report["pipeline_ok"] is True
    assert validation_report["all_gates_passed"] is False
    assert validation_report["golden_failure_reasons"] == {
        "vf_cut": [],
        "vf_decup": ["lost_words=19"],
    }

    fail_derived["value"] = True
    failed = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert failed["pipeline_ok"] is False
    assert failed["ok"] is False
    assert failed["composite_status"] == "FAIL"
    assert failed["shorts_validation"]["derived"]["ok"] is False
    assert failed["shorts_validation"]["derived"]["editorial_checks"][
        "short_double_crop_detected"
    ] is True
    assert failed["all_gates_passed"] is False
    assert any(
        "shorts_validation_failed:derived" in error
        for error in failed["errors"]
    )
    assert "short_derived_validation" in failed["missing_effects"]


def test_create_shorts_passes_multiple_bottom_media_and_legacy_layouts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.envelope as envelope_module

    showcase_out = tmp_path / "showcase_out"
    showcase_out.mkdir()
    clips = []
    for index in range(3):
        clip = tmp_path / f"bottom_{index}.mkv"
        clip.write_bytes(b"fake-mkv")
        clips.append(clip)
    fallback = tmp_path / "fallback.mp4"
    fallback.write_bytes(b"fake-fallback")
    music = tmp_path / "music_01.wav"
    music.write_bytes(b"fake-music")
    sfx = tmp_path / "sfx_whoosh.wav"
    sfx.write_bytes(b"fake-sfx")
    job_path = tmp_path / "cut_job_state.json"
    job_path.write_text("{}", encoding="utf-8")
    vault_dir = tmp_path / "showcase_vault"
    vault_dir.mkdir()
    captured: list[list[str]] = []
    captured_envs: list[dict[str, Any]] = []
    captured_motion_items: list[list[dict[str, Any]]] = []
    captured_sfx_items: list[list[dict[str, Any]]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 0.0,
        env_extra: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        _ = workspace, package, timeout
        command = [str(item) for item in args]
        captured.append(command)
        captured_envs.append(dict(env_extra or {}))
        if binary == "vf-shorts":
            short_name = command[command.index("--short-name") + 1]
            job_state = tmp_path / f"{short_name}_job_state.json"
            job_state.write_text("{}", encoding="utf-8")
            return {
                "ok": True,
                "job_state_path": str(job_state),
                "warnings": [],
            }
        if binary == "vf-mograph" and command and command[0] == "render-template":
            out_path = (
                command[command.index("--out") + 1]
                if "--out" in command
                else str(tmp_path / "mograph.webm")
            )
            return {
                "ok": True,
                "path": out_path,
                "has_alpha": True,
                "warnings": [],
            }
        if binary == "vf-mograph":
            items_path = Path(command[command.index("--items") + 1])
            captured_motion_items.append(
                json.loads(items_path.read_text(encoding="utf-8"))
            )
            return {
                "ok": True,
                "manifest_path": str(tmp_path / "motion_manifest.json"),
                "warnings": [],
            }
        if binary == "vf-captions":
            return {
                "ok": True,
                "ass_path": str(tmp_path / "captions.ass"),
                "manifest_path": str(tmp_path / "captions_manifest.json"),
                "warnings": [],
            }
        if binary == "vf-audio":
            sfx_path = Path(command[command.index("--sfx") + 1])
            captured_sfx_items.append(
                json.loads(sfx_path.read_text(encoding="utf-8"))
            )
            return {
                "ok": True,
                "manifest_path": str(tmp_path / "audio_manifest.json"),
                "music_count": 1,
                "sfx_count": 1,
                "warnings": [],
            }
        return {"ok": True, "warnings": []}

    def fake_compile(job_state_path: Path, target: Path) -> Path:
        _ = job_state_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<mlt/>", encoding="utf-8")
        return target

    monkeypatch.setattr(
        showcase_runner,
        "_run_worker_json",
        fake_worker,
    )
    monkeypatch.setattr(
        envelope_module,
        "compile_envelope_kdenlive",
        fake_compile,
    )
    outputs, errors = showcase_runner._create_shorts(
        workspace=ROOT,
        showcase_out=showcase_out,
        shorts_media={
            "vault_clips": [str(path) for path in clips],
            "music_files": [str(music)],
            "sfx_files": [str(sfx)],
        },
        vf_cut_job_path=job_path,
        vf_cut_duration=9.0,
        b_roll_source=fallback,
        vault_data_dir=vault_dir,
    )
    assert errors == []
    assert captured_envs
    assert all(
        env.get("VF_VAULT_DATA_DIR") == str(vault_dir.resolve())
        for env in captured_envs
    )
    assert set(outputs) >= {
        "derived",
        "standalone",
        "short_01",
        "short_02",
        "short_03",
    }
    by_name = {
        command[command.index("--short-name") + 1]: command
        for command in captured
        if "--short-name" in command
    }
    derived = by_name["short_derived_9x16"]
    assert "--bottom-media-paths" in derived
    joined = derived[derived.index("--bottom-media-paths") + 1]
    assert joined.split(",") == [str(path.resolve()) for path in clips]
    legacy_layouts = {
        "short_01": "full_face",
        "short_02": "split_screen",
        "short_03": "broll_with_face_pip",
    }
    for short_name, layout in legacy_layouts.items():
        command = by_name[short_name]
        assert command[command.index("--layout") + 1] == layout
        assert command[command.index("--source-mode") + 1] == "from_long_job"
    assert "--bottom-media-paths" not in by_name["short_02"]
    assert "--bottom-media" not in by_name["short_02"]
    assert "--bottom-media-paths" in by_name["short_03"]
    assert (showcase_out / "short_01" / "short_01.kdenlive").is_file()
    assert (showcase_out / "short_02" / "short_02.kdenlive").is_file()
    assert (showcase_out / "short_03" / "short_03.kdenlive").is_file()
    render_calls = [
        command for command in captured
        if command and command[0] == "render-template"
    ]
    assert len(render_calls) == 5
    assert all(
        command[command.index("--aspect-preset") + 1] == "portrait_9_16"
        for command in render_calls
    )
    captions_calls = [
        command for command in captured
        if command and command[0] == "generate"
    ]
    assert len(captions_calls) == 5
    assert all(
        command[command.index("--caption-size") + 1] == "grande"
        and command[command.index("--caption-position") + 1] == "lower_third"
        for command in captions_calls
    )
    audio_calls = [
        command for command in captured
        if command and command[0] == "apply" and "--normalize-dialogue" in command
    ]
    assert len(audio_calls) == 5
    assert all(
        "--music" in command
        and "--sfx" in command
        and command[command.index("--dialogue-mode") + 1]
        == "normalized_wav"
        for command in audio_calls
    )
    assert captured_motion_items
    assert any(
        item.get("kind") == "camera_fx"
        and item.get("effect") == "zoom_in"
        and float(item.get("end_sec") or 0.0)
        == pytest.approx(3.0, abs=0.05)
        for items in captured_motion_items
        for item in items
    )
    assert captured_sfx_items
    for items in captured_sfx_items:
        starts = sorted(float(item.get("at_sec") or 0.0) for item in items)
        for left, right in zip(starts, starts[1:], strict=False):
            assert right - left >= 1.5 - 1e-6
    meta = json.loads(
        (showcase_out / "shorts" / "shorts_meta.json").read_text(
            encoding="utf-8"
        )
    )
    assert set(meta["jobs"]) >= {
        "derived",
        "standalone",
        "short_01",
        "short_02",
        "short_03",
    }
    assert set(meta["effects"]) == {
        "derived",
        "standalone",
        "short_01",
        "short_02",
        "short_03",
    }


@pytest.mark.parametrize(
    ("segments", "expected_layout"),
    [
        (
            [
                (0.0, 10.0, True, False),
            ],
            "broll_with_face_pip",
        ),
        (
            [
                (0.0, 0.5, False, True),
                (0.5, 10.0, True, False),
            ],
            "broll_with_face_pip",
        ),
        (
            [
                (0.0, 5.0, False, True),
                (5.0, 10.0, True, False),
            ],
            "screen_speaker_split",
        ),
    ],
)
def test_create_shorts_short_03_layout_uses_scene_map_screen_ratio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    segments: list[tuple[float, float, bool, bool]],
    expected_layout: str,
) -> None:
    import vf_core.envelope as envelope_module
    from vf_core.contracts import write_json_atomic
    from vf_core.scene_map import SceneMap, SceneSegment

    showcase_out = tmp_path / "showcase_out"
    showcase_out.mkdir()
    fallback = tmp_path / "fallback.mp4"
    fallback.write_bytes(b"fake-fallback")
    job_path = tmp_path / "cut_job_state.json"
    job_path.write_text("{}", encoding="utf-8")
    write_json_atomic(
        tmp_path / "scene_map.json",
        SceneMap(
            source_video=str(fallback.resolve()),
            segments=[
                SceneSegment(
                    start_sec=start,
                    end_sec=end,
                    has_face=has_face,
                    is_screen_recording=screen,
                )
                for start, end, has_face, screen in segments
            ],
        ),
    )
    captured: list[list[str]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 0.0,
        env_extra: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        _ = workspace, package, binary, timeout, env_extra
        command = [str(item) for item in args]
        captured.append(command)
        if binary == "vf-shorts":
            short_name = command[command.index("--short-name") + 1]
            short_job = tmp_path / f"{short_name}_job_state.json"
            short_job.write_text("{}", encoding="utf-8")
            return {
                "ok": True,
                "job_state_path": str(short_job),
                "warnings": [],
            }
        return {"ok": True, "warnings": []}

    def fake_compile(job_state_path: Path, target: Path) -> Path:
        _ = job_state_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<mlt/>", encoding="utf-8")
        return target

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    monkeypatch.setattr(
        showcase_runner,
        "_enrich_showcase_short",
        lambda **_kwargs: ({}, [], []),
    )
    monkeypatch.setattr(
        envelope_module,
        "compile_envelope_kdenlive",
        fake_compile,
    )
    outputs, errors = showcase_runner._create_shorts(
        workspace=ROOT,
        showcase_out=showcase_out,
        shorts_media={},
        vf_cut_job_path=job_path,
        vf_cut_duration=10.0,
        b_roll_source=fallback,
    )
    assert errors == []
    assert "short_03" in outputs
    short_03_command = next(
        command
        for command in captured
        if "--short-name" in command
        and command[command.index("--short-name") + 1] == "short_03"
    )
    assert (
        short_03_command[short_03_command.index("--layout") + 1]
        == expected_layout
    )
    if expected_layout == "broll_with_face_pip":
        assert "--bottom-media" in short_03_command
    else:
        assert "--bottom-media" not in short_03_command


def test_create_shorts_passes_bottom_media_fallback_single(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.envelope as envelope_module

    showcase_out = tmp_path / "showcase_out"
    showcase_out.mkdir()
    fallback = tmp_path / "fallback.mp4"
    fallback.write_bytes(b"fake-fallback")
    job_path = tmp_path / "cut_job_state.json"
    job_path.write_text("{}", encoding="utf-8")
    captured: list[list[str]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 0.0,
    ) -> dict[str, Any]:
        _ = workspace, package, timeout
        command = [str(item) for item in args]
        captured.append(command)
        if binary == "vf-shorts":
            short_name = command[command.index("--short-name") + 1]
            job_state = tmp_path / f"{short_name}_job_state.json"
            job_state.write_text("{}", encoding="utf-8")
            return {"ok": True, "job_state_path": str(job_state), "warnings": []}
        if binary == "vf-mograph" and command and command[0] == "render-template":
            return {
                "ok": True,
                "path": command[command.index("--out") + 1],
                "has_alpha": True,
                "warnings": [],
            }
        if binary == "vf-mograph":
            return {
                "ok": True,
                "manifest_path": str(tmp_path / "motion_manifest.json"),
                "warnings": [],
            }
        if binary == "vf-captions":
            return {
                "ok": True,
                "ass_path": str(tmp_path / "captions.ass"),
                "manifest_path": str(tmp_path / "captions_manifest.json"),
                "warnings": [],
            }
        if binary == "vf-audio":
            return {
                "ok": True,
                "manifest_path": str(tmp_path / "audio_manifest.json"),
                "warnings": [],
            }
        return {"ok": True, "warnings": []}

    def fake_compile(job_state_path: Path, target: Path) -> Path:
        _ = job_state_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<mlt/>", encoding="utf-8")
        return target

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    monkeypatch.setattr(
        envelope_module,
        "compile_envelope_kdenlive",
        fake_compile,
    )
    outputs, errors = showcase_runner._create_shorts(
        workspace=ROOT,
        showcase_out=showcase_out,
        shorts_media={},
        vf_cut_job_path=job_path,
        vf_cut_duration=9.0,
        b_roll_source=fallback,
    )
    assert errors == []
    assert outputs["derived"]
    derived = next(
        command
        for command in captured
        if "--short-name" in command
        and command[command.index("--short-name") + 1]
        == "short_derived_9x16"
    )
    assert "--bottom-media" in derived
    assert derived[derived.index("--bottom-media") + 1] == str(
        fallback.resolve()
    )


def test_recipe_teste_completo_is_superset_of_legacy_and_current() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    body = recipe.editorial_instructions_md
    required_tokens = (
        "vf-cut",
        "vf-decup",
        "vf-planner",
        "vf-broll",
        "vf-audio",
        "vf-captions",
        "vf-shorts",
        "short_derived_9x16",
        "short_standalone_9x16",
        "short_01",
        "short_02",
        "short_03",
        "full_face",
        "split_screen",
        "screen_speaker_split",
        "bottom_media_paths",
        "short_bottom_media_excessive_loop",
        "dashboard.html",
        "YOUTUBE_UPLOAD.md",
        "CREDITS.md",
        "final_validation_report.json",
        "thumbnails_sheet.png",
        "qa_contact_sheet.png",
        "review_broll.html",
        "review_audio.html",
        "review_motion.html",
        "motion_apply_result.json",
        "SHORTS_UPLOAD.md",
        "aligned_words.json",
        "scene_map.json",
        "composite_status",
        "PASS_COM_ALERTA_GOLDEN",
        "decup_origin",
        "pre_revised",
        "planner_mode_used",
        "review_summary",
        "cut_plan.json",
        "verify_report.json",
        "verify_script.md",
        "_decup_cache",
        "VF_STUDIO_VIDEO_CACHE_DIR",
        "dark_channel",
        "tech_demo",
        "canal_principal",
        "melt_executed: false",
    )
    missing = [token for token in required_tokens if token not in body]
    assert missing == []
    assert recipe.slug == "teste_completo"
    assert recipe.broll_enabled is True
    assert recipe.mograph_enabled is True
    assert recipe.allow_site_3d is True
    assert len(body.splitlines()) <= 60


def test_review_summary_from_work_dir_matches_actionable_contract(
    tmp_path: Path,
) -> None:
    work = tmp_path / "decup_work"
    work.mkdir()
    verify_report = work / "verify_report.json"
    verify_script = work / "verify_script.md"
    cut_plan = work / "cut_plan.json"
    verify_report.write_text(
        json.dumps({"dead_silences_count": 2}),
        encoding="utf-8",
    )
    verify_script.write_text("# verify\n", encoding="utf-8")
    cut_plan.write_text(
        json.dumps(
            {
                "blocking_reasons": [
                    "verify_not_passed",
                    "repetition_gate_failed",
                ],
                "residual_repetitions": [
                    {
                        "kind": "internal_restart",
                        "sentence_ids": [index],
                    }
                    for index in range(3)
                ],
                "pending_heard_repetitions": [
                    {"kind": "ngram_repeat", "clip_ids": [9]}
                ],
                "destructive_drop_warnings": [
                    {"clip_id": 10, "reason": "conteudo_unico"}
                ],
                "verify_summary": {
                    "verify_report_path": str(verify_report.resolve()),
                    "verify_script_path": str(verify_script.resolve()),
                },
            }
        ),
        encoding="utf-8",
    )
    summary = showcase_runner._review_summary_from_work_dir(work)
    assert summary["blocking_reasons"] == [
        "verify_not_passed",
        "repetition_gate_failed",
    ]
    assert summary["residual_repetitions_count"] == 3
    assert summary["heard_repetitions_count"] == 1
    assert summary["destructive_warnings_count"] == 1
    assert summary["dead_silences_count"] == 2
    assert summary["top_pending_clips"] == [
        {"clip_id": 0, "reason": "internal_restart"},
        {"clip_id": 1, "reason": "internal_restart"},
        {"clip_id": 2, "reason": "internal_restart"},
        {"clip_id": 10, "reason": "conteudo_unico"},
        {"clip_id": 9, "reason": "ngram_repeat"},
    ]
    assert summary["artifacts"] == {
        "cut_plan_path": str(cut_plan.resolve()),
        "verify_report_path": str(verify_report.resolve()),
        "verify_script_path": str(verify_script.resolve()),
        "review_checklist_path": str(
            (work / "review_checklist.md").resolve()
        ),
    }


def test_decup_fallback_preserves_review_summary_details() -> None:
    review = {
        "blocking_reasons": ["verify_not_passed"],
        "residual_repetitions_count": 2,
        "heard_repetitions_count": 1,
        "destructive_warnings_count": 0,
        "dead_silences_count": 1,
        "top_pending_clips": [{"clip_id": 4, "reason": "ngram_repeat"}],
        "artifacts": {
            "cut_plan_path": "/tmp/work/cut_plan.json",
            "verify_report_path": "/tmp/work/verify_report.json",
            "verify_script_path": "/tmp/work/verify_script.md",
        },
    }
    report = SimpleNamespace(
        ok=False,
        errors=[
            {
                "code": "decup_needs_review",
                "message": "decupagem precisa de revisão",
                "details": {
                    "job_state_path": "/tmp/work/job.json",
                    "review_summary": dict(review),
                },
            }
        ],
    )

    spec = SimpleNamespace()
    studio = _ScriptedStudio([report])
    with pytest.raises(showcase_runner.ShowcaseError) as exc_info:
        showcase_runner._run_decup_with_fallback(
            studio=studio,
            decup_spec=spec,
            engine="vf_decup",
            allow_seed_fallback=True,
            seed_fn=lambda: True,
        )
    assert exc_info.value.code == "decup_needs_review"
    assert exc_info.value.review_summary == review
    assert exc_info.value.details["job_state_path"] == "/tmp/work/job.json"


def test_decup_needs_review_report_dashboard_and_console_include_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = tmp_path / "TesteReview"
    target.mkdir()
    golden_model = showcase_fixtures.build_golden_reference("showcase_video.mp4")
    review = {
        "blocking_reasons": ["verify_not_passed", "repetition_gate_failed"],
        "residual_repetitions_count": 3,
        "heard_repetitions_count": 1,
        "destructive_warnings_count": 1,
        "dead_silences_count": 2,
        "top_pending_clips": [{"clip_id": 8, "reason": "ngram_repeat"}],
        "artifacts": {
            "cut_plan_path": str((target / "work" / "cut_plan.json").resolve()),
            "verify_report_path": str(
                (target / "work" / "verify_report.json").resolve()
            ),
            "verify_script_path": str(
                (target / "work" / "verify_script.md").resolve()
            ),
        },
    }

    def fake_generate_fixtures(
        target_dir: Path | str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return _fake_fixture_result(Path(target_dir))

    def review_engine(**_kwargs: Any) -> dict[str, Any]:
        raise showcase_runner.ShowcaseError(
            "decup_needs_review",
            "decupagem precisa de revisão antes de continuar",
            review_summary=review,
        )

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        return {
            "engine": str(kwargs["engine"]),
            "ok": False,
            "checks": {},
            "counts": {},
        }

    def fake_comparison(
        *,
        showcase_out: Path,
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], Path, Path]:
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        html_path.write_text("<html>needs review</html>\n", encoding="utf-8")
        json_path.write_text(
            json.dumps({"ok": False, "engines": {}}),
            encoding="utf-8",
        )
        return (
            {
                "winner": "",
                "ok": False,
                "golden_mode": "explicit_golden",
                "reference_mode": "golden_file",
                "golden": golden_model.model_dump(mode="json"),
                "engines": {
                    "vf_cut": {
                        "passed": False,
                        "failure_reasons": ["comparison_metrics_missing"],
                    },
                    "vf_decup": {
                        "passed": False,
                        "failure_reasons": ["comparison_metrics_missing"],
                    },
                },
            },
            html_path,
            json_path,
        )

    def fake_validate(
        kdenlive_path: Path | str,
        job_state_path: Path | str,
        output_dir: Path,
    ) -> dict[str, Any]:
        _ = kdenlive_path, job_state_path, output_dir
        return {
            "ok": False,
            "errors": ["kdenlive_missing"],
            "warnings": [],
            "editorial_checks": {},
        }

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        fake_generate_fixtures,
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", review_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", fake_comparison)
    monkeypatch.setattr(
        showcase_runner,
        "_validate_published_project",
        fake_validate,
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert report["ok"] is False
    assert report["pipeline_ok"] is False
    assert report["all_gates_passed"] is False
    assert report["composite_status"] == "NEEDS_REVIEW"
    assert report["stage_aborted"] == "decup"
    assert report["review_summary"] == review
    assert report["blocking_reasons"] == review["blocking_reasons"]
    assert report["review_checklist_path"].endswith("review_checklist.md")
    assert report["missing_effects"] == []
    assert report["decup_needs_review"]["review_summary"] == review
    assert report["decup_needs_review"]["residual_repetitions_count"] == 3
    assert report["decup_needs_review"]["artifacts"] == review["artifacts"]
    assert any(
        "verify_not_passed" in error and "verify_script.md" in error
        for error in report["errors"]
    )
    joined_errors = " ".join(report["errors"])
    assert "shorts:vf_cut_job_missing" not in joined_errors
    assert "kdenlive_missing" not in joined_errors
    assert "review_artifact_missing" not in joined_errors
    assert not any(
        "long_validation_failed" in error for error in report["errors"]
    )
    assert not any(
        "review_artifact_missing" in warning
        for warning in report["warnings"]
    )
    saved = json.loads(
        (target / "showcase_out" / "showcase_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved["review_summary"] == review
    assert saved["stage_aborted"] == "decup"
    assert saved["composite_status"] == "NEEDS_REVIEW"
    assert saved["decup_needs_review"]["review_summary"] == review
    assert sum(
        1
        for key in ("residual_repetitions_count", "heard_repetitions_count", "dead_silences_count")
        if key in saved["decup_needs_review"]
    ) == 3
    top_dashboard = (target / "showcase_out" / "dashboard.html").read_text(
        encoding="utf-8"
    )
    legacy_dashboard = (
        target / "showcase_out" / "_dados" / "relatorios" / "dashboard.html"
    ).read_text(encoding="utf-8")
    for html_text in (top_dashboard, legacy_dashboard):
        assert "NEEDS_REVIEW" in html_text
        assert "stage_aborted" in html_text
        assert "verify_not_passed" in html_text
        assert "verify_script.md" in html_text
        assert "residual_repetitions_count" in html_text

    monkeypatch.setattr(
        showcase_runner,
        "run_showcase",
        lambda *_args, **_kwargs: report,
    )
    capsys.readouterr()
    exit_code = showcase_runner.main(["--dir", str(target), "--synthetic"])
    output = capsys.readouterr().out
    assert exit_code == 1
    console_payload = json.loads(output)
    assert console_payload["review_summary"] == review
    assert "verify_script.md" in output


def test_long_showcase_plan_adds_spaced_broll_sfx_for_acts_3_and_4() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    duration = 600.0
    base_plan = showcase_fixtures.build_showcase_edit_plan(
        edited_duration_sec=duration,
        recipe=recipe,
        vault_enum=vault,
        vault_info=vault_info,
        screenshot_path="/tmp/vf_site.png",
    )
    plan = showcase_runner._ensure_full_showcase_plan(
        base_plan,
        duration=duration,
        recipe=recipe,
        vault_enum=vault,
        vault_info=vault_info,
    )
    assert validate_edit_plan(plan, recipe, vault, duration) == []
    linked = {item.linked_slot_id for item in plan.sfx}
    act34_slots = {
        broll.slot_id
        for broll in plan.brolls
        if "ato 3" in str(broll.reason).casefold()
        or "ato 4" in str(broll.reason).casefold()
    }
    assert act34_slots
    assert act34_slots.issubset(linked)
    ordered = sorted(plan.sfx, key=lambda item: item.at_sec)
    for previous, current in zip(ordered, ordered[1:], strict=False):
        assert (
            current.at_sec - previous.at_sec
            >= recipe.sfx_min_gap_sec - 1e-6
        )
    asset_ids = [item.vault_asset_id for item in ordered]
    assert all(
        left != right
        for left, right in zip(asset_ids, asset_ids[1:], strict=False)
    )


def _write_revised_job_state(
    directory: Path,
    *,
    engine: str,
    source_video: Path,
    transcript_source: Path,
    absolute_fields: bool = True,
    job_name: str = "job_state.json",
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    base_path = directory / "base_timeline.json"
    base_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "source_video": str(source_video),
                "edited_duration_sec": 9.0,
                "profile": {
                    "width": 1920,
                    "height": 1080,
                    "fps_num": 30,
                    "fps_den": 1,
                },
                "assets": [],
                "tracks": [],
            }
        ),
        encoding="utf-8",
    )
    edited_path = directory / "edited_transcript.json"
    edited_path.write_text(
        transcript_source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    stale_base = directory.parent / "missing_old_base_timeline.json"
    stale_edited = directory.parent / "missing_old_transcript.json"
    job_payload: dict[str, Any] = {
        "schema_version": 1,
        "job_id": f"{engine}_revised",
        "project_dir": str(directory),
        "source_video": str(source_video),
        "base_timeline_path": (
            str(base_path) if absolute_fields else stale_base.as_posix()
        ),
        "edited_transcript_path": (
            str(edited_path) if absolute_fields else stale_edited.as_posix()
        ),
        "decup_engine": engine,
        "layout_version": 2,
        "completed_stages": ["cut", "decup"],
    }
    job_path = directory / job_name
    job_path.write_text(json.dumps(job_payload), encoding="utf-8")
    return job_path


def _write_review_checklist(work_dir: Path) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    checklist = work_dir / "review_checklist.md"
    checklist.write_text("# Review Checklist\n", encoding="utf-8")
    return checklist


def _install_showcase_success_mocks(
    monkeypatch: pytest.MonkeyPatch,
    *,
    captured_engines: list[dict[str, Any]],
    golden_fail: bool = False,
    plans: dict[str, dict[str, Any]] | None = None,
    summary_overrides: dict[str, dict[str, Any]] | None = None,
    shorts_effects_overrides: dict[str, dict[str, Any]] | None = None,
    create_input_copies: bool = False,
) -> None:
    def fake_generate_fixtures(
        target_dir: Path | str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return _fake_fixture_result(Path(target_dir))

    def fake_run_engine(**kwargs: Any) -> dict[str, Any]:
        captured_engines.append(dict(kwargs))
        engine = str(kwargs["engine"])
        showcase_out = Path(kwargs["showcase_out"])
        engine_out = showcase_out / engine
        engine_out.mkdir(parents=True, exist_ok=True)
        if create_input_copies:
            copies_dir = showcase_out / "inputs" / engine
            copies_dir.mkdir(parents=True, exist_ok=True)
            (copies_dir / f"showcase_video_{engine}.mp4").write_bytes(
                b"input-copy"
            )
        work_dir = (
            engine_out / "_dados" / "intermediarios" / "decup_work"
        )
        work_dir.mkdir(parents=True, exist_ok=True)
        if plans and engine in plans:
            (work_dir / "cut_plan.json").write_text(
                json.dumps(plans[engine]),
                encoding="utf-8",
            )
        final = engine_out / f"showcase_video_{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        job_state = engine_out / "job_state.json"
        job_state.write_text("{}", encoding="utf-8")
        plan_path = showcase_out / f"{engine}_edit_plan.json"
        plan_path.write_text("{}", encoding="utf-8")
        summary = {
            "ok": True,
            "engine": engine,
            "status": "completed",
            "execution_mode": (
                "pre_revised"
                if kwargs.get("pre_revised_job_state") is not None
                else "native"
            ),
            "decup_execution_mode": (
                "pre_revised"
                if kwargs.get("pre_revised_job_state") is not None
                else "native"
            ),
            "pre_revised_job_state": str(
                kwargs.get("pre_revised_job_state") or ""
            ),
            "output_dir": str(engine_out),
            "job_state_path": str(job_state),
            "edited_transcript_path": "",
            "audio_envelope_path": "",
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": 4,
            "words_kept": 25,
            "elapsed_sec": 0.1,
            "kdenlive_valid": True,
            "plan_path": str(plan_path),
            "metrics": {},
        }
        if summary_overrides and engine in summary_overrides:
            summary.update(summary_overrides[engine])
        return summary

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        return {
            "engine": engine,
            "ok": True,
            "checks": {name: True for name in _ALL_EFFECT_CHECKS},
            "counts": {},
        }

    def fake_comparison(
        *,
        showcase_out: Path,
        engines: dict[str, dict[str, Any]],
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], Path, Path]:
        _ = engines
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        html_path.write_text("<html>comparison</html>\n", encoding="utf-8")
        json_path.write_text(
            json.dumps(
                {
                    "ok": not golden_fail,
                    "pipeline_ok": True,
                    "all_gates_passed": not golden_fail,
                    "composite_status": (
                        "PASS_COM_ALERTA_GOLDEN"
                        if golden_fail
                        else "PASS"
                    ),
                }
            ),
            encoding="utf-8",
        )
        return (
            {
                "winner": "vf_cut",
                "ok": True,
                "golden_mode": "explicit_golden",
                "reference_mode": "golden_file",
                "engines": {
                    "vf_cut": {"passed": True, "failure_reasons": []},
                    "vf_decup": (
                        {
                            "passed": False,
                            "failure_reasons": ["lost_words=19"],
                        }
                        if golden_fail
                        else {"passed": True, "failure_reasons": []}
                    ),
                },
            },
            html_path,
            json_path,
        )

    def fake_shorts(
        *,
        showcase_out: Path,
        **_kwargs: Any,
    ) -> tuple[dict[str, str], list[str]]:
        shorts_dir = showcase_out / "shorts"
        shorts_dir.mkdir(parents=True, exist_ok=True)
        derived = shorts_dir / "short_derived_9x16.kdenlive"
        standalone = shorts_dir / "short_standalone_9x16.kdenlive"
        derived.write_text("<mlt/>", encoding="utf-8")
        standalone.write_text("<mlt/>", encoding="utf-8")
        outputs = {
            "derived": str(derived),
            "standalone": str(standalone),
        }
        _write_fake_shorts_meta(showcase_out, outputs)
        if shorts_effects_overrides:
            meta_path = shorts_dir / "shorts_meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            for key, extra in shorts_effects_overrides.items():
                meta["effects"].setdefault(key, {}).update(dict(extra))
            meta_path.write_text(json.dumps(meta), encoding="utf-8")
        return outputs, []

    def fake_validate(
        kdenlive_path: Path | str,
        job_state_path: Path | str,
        output_dir: Path,
    ) -> dict[str, Any]:
        _ = job_state_path, output_dir
        if not str(kdenlive_path).strip() or not Path(str(kdenlive_path)).is_file():
            return {
                "ok": False,
                "errors": ["kdenlive_missing"],
                "warnings": [],
                "editorial_checks": {},
            }
        return {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_letterbox_crop_detected": False,
                "short_double_crop_detected": False,
            },
        }

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        fake_generate_fixtures,
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", fake_run_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", fake_comparison)
    monkeypatch.setattr(showcase_runner, "_create_shorts", fake_shorts)
    monkeypatch.setattr(
        showcase_runner, "_validate_published_project", fake_validate
    )


def test_prepare_showcase_out_preserves_decup_work_inside_showcase_out(
    tmp_path: Path,
) -> None:
    showcase_out = tmp_path / "showcase_out"
    decup_work = showcase_out / "decup_work" / "vf_cut"
    decup_work.mkdir(parents=True)
    job_state = decup_work / "job_state.json"
    job_state.write_text("{}", encoding="utf-8")
    cache_dir = showcase_out / "_decup_cache"
    cache_dir.mkdir(parents=True)
    cache_sentinel = cache_dir / "cache_keep.txt"
    cache_sentinel.write_text("cache", encoding="utf-8")
    transient = showcase_out / "vf_cut" / "old_output.txt"
    transient.parent.mkdir(parents=True)
    transient.write_text("old", encoding="utf-8")

    showcase_runner._prepare_showcase_out(
        showcase_out,
        keep_out=False,
        decup_cache_dir=cache_dir,
        protected_paths=[job_state],
    )

    assert job_state.is_file()
    assert (showcase_out / "decup_work").is_dir()
    assert cache_sentinel.is_file()
    assert not transient.exists()


def test_run_showcase_auto_resumes_revised_job_states_without_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteAutoResume"
    target.mkdir()
    fixture_result = _fake_fixture_result(target)
    a_roll = Path(fixture_result["media"]["a_roll"]).resolve()
    transcript_path, _envelope_path = _write_transcript_bundle(
        tmp_path / "bundles",
        origin="vf_cut",
    )
    showcase_out = target / "showcase_out"
    cut_work = showcase_out / "decup_work" / "vf_cut"
    cut_job = _write_revised_job_state(
        cut_work,
        engine="vf_cut",
        source_video=a_roll,
        transcript_source=transcript_path,
    )
    (cut_work / "cut_plan.json").write_text(
        json.dumps(
            {
                "verify_passed": True,
                "export_blocked": False,
                "blocking_reasons": [],
                "dropped_clip_ids": [1, 2],
            }
        ),
        encoding="utf-8",
    )
    cache_dir = tmp_path / "decup_cache"
    decup_slot = (
        cache_dir
        / "slot"
        / "engine_vf_decup"
        / "profile_balanced"
    )
    decup_job = _write_revised_job_state(
        decup_slot,
        engine="vf_decup",
        source_video=a_roll,
        transcript_source=transcript_path,
        absolute_fields=False,
    )
    captured_engines: list[dict[str, Any]] = []
    _install_showcase_success_mocks(
        monkeypatch,
        captured_engines=captured_engines,
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
        decup_cache_dir=cache_dir,
    )

    assert report["ok"] is True
    assert report["decup_origin"] == {
        "vf_cut": "pre_revised",
        "vf_decup": "pre_revised",
    }
    assert len(captured_engines) == 5
    assert captured_engines[0]["pre_revised_job_state"] == cut_job.resolve()
    assert captured_engines[1]["pre_revised_job_state"] == decup_job.resolve()
    assert {item["engine"] for item in captured_engines[2:]} == {
        "long_dark_full_broll",
        "long_broll_narrator_overlay",
        "long_dynamic_ready_16x9",
    }
    assert cut_job.is_file()
    assert report["manual_decisions"]["vf_cut"]["origin"] == "pre_revised"
    assert report["manual_decisions"]["vf_cut"]["dropped_clips_count"] == 2
    assert report["manual_decisions"]["vf_decup"]["origin"] == "pre_revised"


def test_run_showcase_manual_decisions_and_honest_ok_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteManual"
    target.mkdir()
    _fake_fixture_result(target)
    cut_patch_path = tmp_path / "review_patch.json"
    cut_patch_path.write_text("{}", encoding="utf-8")
    cut_patch_sha = hashlib.sha256(b"{}").hexdigest()
    plans = {
        "vf_cut": {
            "dropped_clip_ids": [1, 2],
            "applied_trims": [{"clip_id": 3}],
            "confirm_drop_clip_ids": [4],
            "confirm_verify_clip_ids": [5, 6],
            "removed_segments": [
                {"reason": "range"},
                {"reason": "trim"},
            ],
            "review_patch_path": str(cut_patch_path),
            "applied_discard_ranges": [
                {
                    "start_sec": 4.0,
                    "end_sec": 5.0,
                    "reason": "review_patch",
                }
            ],
        },
        "vf_decup": {
            "dropped_clip_ids": [7],
            "applied_trims": [],
            "confirm_drop_clip_ids": [],
            "confirm_verify_clip_ids": [8],
            "discard_ranges": [
                {"start_sec": 1.0, "end_sec": 2.0},
            ],
            "applied_discard_ranges": [
                {
                    "start_sec": 1.0,
                    "end_sec": 2.0,
                    "reason": "manual_range",
                }
            ],
        },
    }
    captured_engines: list[dict[str, Any]] = []
    _install_showcase_success_mocks(
        monkeypatch,
        captured_engines=captured_engines,
        golden_fail=True,
        plans=plans,
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )

    assert report["pipeline_ok"] is True
    assert report["all_gates_passed"] is False
    assert report["ok"] is False
    assert report["ok"] == bool(
        report["pipeline_ok"] and report["all_gates_passed"]
    )
    assert report["composite_status"] == "PASS_COM_ALERTA_GOLDEN"
    assert report["final_validation"]["ok"] is False
    assert report["manual_decisions"]["vf_cut"] == {
        "origin": "native",
        "dropped_clips_count": 2,
        "trimmed_clips_count": 1,
        "confirmed_drop_count": 1,
        "confirmed_verify_count": 2,
        "discard_ranges_count": 1,
        "review_patch_path": str(cut_patch_path),
        "review_patch_sha256": cut_patch_sha,
        "applied_discard_ranges": [
            {
                "start_sec": 4.0,
                "end_sec": 5.0,
                "reason": "review_patch",
            }
        ],
    }
    assert report["manual_decisions"]["vf_decup"] == {
        "origin": "native",
        "dropped_clips_count": 1,
        "trimmed_clips_count": 0,
        "confirmed_drop_count": 0,
        "confirmed_verify_count": 1,
        "discard_ranges_count": 1,
        "review_patch_path": "",
        "review_patch_sha256": "",
        "applied_discard_ranges": [
            {
                "start_sec": 1.0,
                "end_sec": 2.0,
                "reason": "manual_range",
            }
        ],
    }
    saved = json.loads(
        (target / "showcase_out" / "showcase_report.json").read_text(
            encoding="utf-8"
        )
    )
    for key in (
        "ok",
        "pipeline_ok",
        "all_gates_passed",
        "composite_status",
        "golden_failure_reasons",
        "manual_decisions",
    ):
        assert saved[key] == report[key]
    dashboard = (target / "showcase_out" / "dashboard.html").read_text(
        encoding="utf-8"
    )
    for token in (
        "PASS_COM_ALERTA_GOLDEN",
        "pipeline_ok",
        "all_gates_passed",
        "golden_failure_reasons",
        "lost_words=19",
    ):
        assert token in dashboard
    comparison_payload = json.loads(
        (target / "showcase_out" / "decup_comparison.json").read_text(
            encoding="utf-8"
        )
    )
    assert comparison_payload["ok"] is False
    assert comparison_payload["pipeline_ok"] is True
    assert comparison_payload["all_gates_passed"] is False


def test_run_showcase_decup_needs_review_aborts_without_cascade(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteAbort"
    target.mkdir()
    _fake_fixture_result(target)
    review = {
        "blocking_reasons": ["verify_not_passed", "repetition_gate_failed"],
        "residual_repetitions_count": 2,
        "heard_repetitions_count": 1,
        "destructive_warnings_count": 0,
        "dead_silences_count": 1,
        "top_pending_clips": [{"clip_id": 3, "reason": "ngram_repeat"}],
        "artifacts": {
            "cut_plan_path": "/tmp/work/cut_plan.json",
            "verify_report_path": "/tmp/work/verify_report.json",
            "verify_script_path": "/tmp/work/verify_script.md",
        },
    }
    engine_calls = {"count": 0, "engines": []}

    def review_engine(**kwargs: Any) -> dict[str, Any]:
        engine_calls["count"] += 1
        engine = str(kwargs["engine"])
        engine_calls["engines"].append(engine)
        work_dir = (
            target
            / "showcase_out"
            / engine
            / "_dados"
            / "intermediarios"
            / "decup_work"
        )
        _write_review_checklist(work_dir)
        raise showcase_runner.ShowcaseError(
            "decup_needs_review",
            "decupagem precisa de revisão antes de continuar",
            review_summary={
                **review,
                "artifacts": {
                    **review["artifacts"],
                    "cut_plan_path": str(work_dir / "cut_plan.json"),
                    "review_checklist_path": str(
                        (work_dir / "review_checklist.md").resolve()
                    ),
                },
            },
        )

    def forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("media stage must not run after needs_review")

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        return {
            "engine": str(kwargs["engine"]),
            "ok": False,
            "checks": {},
            "counts": {},
        }

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        lambda target_dir, **_kwargs: _fake_fixture_result(
            Path(target_dir)
        ),
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", review_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", forbidden)
    monkeypatch.setattr(showcase_runner, "_create_shorts", forbidden)
    monkeypatch.setattr(
        showcase_runner,
        "_validate_published_project",
        forbidden,
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )

    assert engine_calls["count"] == 2
    assert engine_calls["engines"] == ["vf_cut", "vf_decup"]
    assert report["ok"] is False
    assert report["pipeline_ok"] is False
    assert report["all_gates_passed"] is False
    assert report["composite_status"] == "NEEDS_REVIEW"
    assert report["stage_aborted"] == "decup"
    assert report["pending_engines"] == ["vf_cut", "vf_decup"]
    assert report["review_summary"]["blocking_reasons"] == review[
        "blocking_reasons"
    ]
    assert report["review_checklists"]["vf_cut"] == str(
        (
            target
            / "showcase_out"
            / "vf_cut"
            / "_dados"
            / "intermediarios"
            / "decup_work"
            / "review_checklist.md"
        ).resolve()
    )
    assert report["review_checklists"]["vf_decup"] == str(
        (
            target
            / "showcase_out"
            / "vf_decup"
            / "_dados"
            / "intermediarios"
            / "decup_work"
            / "review_checklist.md"
        ).resolve()
    )
    for engine_name in ("vf_cut", "vf_decup"):
        assert Path(report["review_checklists"][engine_name]).is_file()
    assert report["blocking_reasons"] == review["blocking_reasons"]
    assert report["review_checklist_path"] == report["review_checklists"]["vf_cut"]
    assert Path(report["review_checklist_path"]).is_file()
    assert report["missing_effects"] == []
    assert report["shorts_validation"] == {}
    assert report["long_validation"] == {}
    joined_errors = " ".join(report["errors"])
    assert "shorts:vf_cut_job_missing" not in joined_errors
    assert "kdenlive_missing" not in joined_errors
    assert "review_artifact_missing" not in joined_errors
    assert not any(
        "long_validation_failed" in error for error in report["errors"]
    )
    assert not any(
        "review_artifact_missing" in warning
        for warning in report["warnings"]
    )
    saved = json.loads(
        (target / "showcase_out" / "showcase_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved["stage_aborted"] == "decup"
    assert saved["composite_status"] == "NEEDS_REVIEW"
    assert saved["review_checklist_path"] == report["review_checklist_path"]
    assert "shorts:vf_cut_job_missing" not in " ".join(saved["errors"])


def test_showcase_preserves_b_roll_source_inputs_and_audits_both_engines(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import (
        JobState,
        MediaInputSpec,
        read_json_model,
        write_json_atomic,
    )
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import KdenliveProfile
    from vf_core.workspace import ensure_project_layout

    source = tmp_path / "a_roll.mp4"
    broll = tmp_path / "pool.mp4"
    source.write_bytes(b"a")
    broll.write_bytes(b"b")
    profile = KdenliveProfile(
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    inputs = [
        MediaInputSpec(path=str(source), role="a_roll", label="a_roll"),
        MediaInputSpec(
            path=str(broll),
            role="b_roll_source",
            label="pool",
            start_sec=0.0,
            end_sec=1.0,
        ),
    ]
    for engine in ("vf_cut", "vf_decup"):
        engine_out = tmp_path / engine
        layout = ensure_project_layout(engine_out)
        base_path = layout.state_dir / "base_timeline.json"
        write_json_atomic(
            base_path,
            BaseTimeline(
                source_video=str(source),
                edited_duration_sec=1.0,
                profile=profile,
            ),
        )
        job_path = layout.state_dir / "job_state.json"
        write_json_atomic(
            job_path,
            JobState(
                job_id=f"{engine}_job",
                project_dir=str(engine_out),
                source_video=str(source),
                base_timeline_path=str(base_path),
                inputs=[],
            ),
        )
        showcase_runner._ensure_engine_job_inputs(job_path, inputs)
        job = read_json_model(job_path, JobState)
        assert [
            (spec.role, Path(spec.path).resolve()) for spec in job.inputs
        ] == [
            ("a_roll", source.resolve()),
            ("b_roll_source", broll.resolve()),
        ]
        base = read_json_model(base_path, BaseTimeline)
        assert base.multi_source is True
        assert base.multi_source_mode == "multi_source_single_project"
        final = engine_out / f"{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        summary = {
            "ok": True,
            "job_state_path": str(job_path),
            "kdenlive_path": str(final),
        }
        audit = showcase_runner._audit_engine_effects(
            engine=engine,
            summary=summary,
            plan_path=tmp_path / f"{engine}_plan.json",
            b_roll_source=broll,
            include_b_roll_source=True,
        )
        assert audit["checks"]["multi_source_b_roll_source"] is True
        audit_not_applicable = showcase_runner._audit_engine_effects(
            engine=engine,
            summary=summary,
            plan_path=tmp_path / f"{engine}_plan.json",
            b_roll_source=None,
            include_b_roll_source=False,
        )
        assert (
            audit_not_applicable["checks"]["multi_source_b_roll_source"]
            == "not_applicable"
        )
        assert "multi_source_b_roll_source" in audit_not_applicable[
            "not_applicable_checks"
        ]


def _minimal_short_project(tmp_path: Path) -> tuple[Path, Path, Path]:
    from vf_core.contracts import JobState, write_json_atomic
    from vf_core.workspace import ensure_project_layout

    project_dir = tmp_path / "short_standalone_9x16"
    layout = ensure_project_layout(project_dir)
    source = tmp_path / "short_vertical.mp4"
    source.write_bytes(b"short")
    job_path = layout.state_dir / "short_standalone_9x16_job_state.json"
    write_json_atomic(
        job_path,
        JobState(
            job_id="short_standalone_9x16",
            project_dir=str(project_dir),
            source_video=str(source),
            aspect_preset="portrait_9_16",
            layout_version=2,
            completed_stages=["shorts"],
        ),
    )
    return job_path, project_dir, source


def test_enrich_showcase_short_applies_mograph_manifest_with_valid_items(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_path, project_dir, source = _minimal_short_project(tmp_path)
    captured: list[tuple[str, list[str]]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 0.0,
    ) -> dict[str, Any]:
        _ = workspace, package, timeout
        command = [str(item) for item in args]
        captured.append((binary, command))
        if binary == "vf-mograph" and command and command[0] == "render-template":
            out = Path(command[command.index("--out") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"webm")
            return {
                "ok": True,
                "path": str(out),
                "has_alpha": True,
                "warnings": [],
            }
        if binary == "vf-mograph":
            items_path = Path(command[command.index("--items") + 1])
            items = json.loads(items_path.read_text(encoding="utf-8"))
            camera_items = [
                item for item in items if item.get("kind") == "camera_fx"
            ]
            assert camera_items
            assert all("reason" not in item for item in camera_items)
            manifest = project_dir / "_dados" / "manifests" / "motion.json"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("{}", encoding="utf-8")
            return {
                "ok": True,
                "manifest_path": str(manifest.resolve()),
                "warnings": [],
            }
        if binary == "vf-captions":
            return {
                "ok": True,
                "ass_path": str(project_dir / "captions.ass"),
                "manifest_path": str(project_dir / "captions.json"),
                "warnings": [],
            }
        if binary == "vf-audio":
            return {
                "ok": True,
                "manifest_path": str(project_dir / "audio.json"),
                "music_count": 0,
                "sfx_count": 0,
                "warnings": [],
            }
        return {"ok": True, "warnings": []}

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    info, errors, _warnings = showcase_runner._enrich_showcase_short(
        workspace=ROOT,
        short_name="short_standalone_9x16",
        job_state_path=job_path,
        shorts_media={},
        recipe=None,
        fallback_duration=3.0,
        fallback_source_video=str(source),
    )
    assert errors == []
    assert info["mograph_manifest_path"]
    assert Path(info["mograph_manifest_path"]).is_file()
    mograph_commands = [
        command
        for binary, command in captured
        if binary == "vf-mograph"
        and command
        and command[0] == "apply-stage"
    ]
    assert len(mograph_commands) == 1
    assert "--review" not in mograph_commands[0]
    assert "--job-state" in mograph_commands[0]


def test_enrich_showcase_short_mograph_failure_is_structured_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_path, project_dir, source = _minimal_short_project(tmp_path)

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 0.0,
    ) -> dict[str, Any]:
        _ = workspace, package, timeout
        command = [str(item) for item in args]
        if binary == "vf-mograph" and command and command[0] == "render-template":
            out = Path(command[command.index("--out") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"webm")
            return {
                "ok": True,
                "path": str(out),
                "has_alpha": True,
                "warnings": [],
            }
        if binary == "vf-mograph":
            raise showcase_runner.ShowcaseError(
                "worker_failed",
                "falha simulada",
                stage="short_mograph_apply",
                fix_hint="Corrija o manifesto de MoGraph",
            )
        if binary == "vf-captions":
            return {
                "ok": True,
                "ass_path": str(project_dir / "captions.ass"),
                "manifest_path": str(project_dir / "captions.json"),
                "warnings": [],
            }
        if binary == "vf-audio":
            return {
                "ok": True,
                "manifest_path": str(project_dir / "audio.json"),
                "warnings": [],
            }
        return {"ok": True, "warnings": []}

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    info, errors, _warnings = showcase_runner._enrich_showcase_short(
        workspace=ROOT,
        short_name="short_standalone_9x16",
        job_state_path=job_path,
        shorts_media={},
        recipe=None,
        fallback_duration=3.0,
        fallback_source_video=str(source),
    )
    assert info["mograph_manifest_path"] == ""
    assert info["mograph_error"]["error_code"] == "worker_failed"
    assert info["mograph_error"]["message"] == "falha simulada"
    assert info["mograph_error"]["fix_hint"] == (
        "Corrija o manifesto de MoGraph"
    )
    joined = " ".join(errors)
    assert (
        "short_short_standalone_9x16_mograph_apply_failed:"
        "worker_failed:falha simulada"
    ) in joined
    assert ":ShowcaseError" not in joined
    validation = showcase_runner._apply_short_validation_gate(
        {"ok": True, "errors": [], "editorial_checks": {}},
        key="standalone",
        short_meta=info,
    )
    assert validation["ok"] is False
    assert validation["errors"] == ["short_required_mograph_missing"]
    assert validation["error_code"] == "worker_failed"
    assert validation["message"] == "falha simulada"
    assert validation["fix_hint"] == "Corrija o manifesto de MoGraph"


def test_enrich_showcase_short_state_files_avoid_short_short_prefix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_path, project_dir, source = _minimal_short_project(tmp_path)
    music = tmp_path / "music.wav"
    music.write_bytes(b"music")
    sfx = tmp_path / "sfx.wav"
    sfx.write_bytes(b"sfx")

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 0.0,
    ) -> dict[str, Any]:
        _ = workspace, package, timeout
        command = [str(item) for item in args]
        if binary == "vf-mograph" and command and command[0] == "render-template":
            out = Path(command[command.index("--out") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"webm")
            return {
                "ok": True,
                "path": str(out),
                "has_alpha": True,
                "warnings": [],
            }
        if binary == "vf-mograph":
            manifest = project_dir / "_dados" / "manifests" / "motion.json"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("{}", encoding="utf-8")
            return {
                "ok": True,
                "manifest_path": str(manifest.resolve()),
                "warnings": [],
            }
        if binary == "vf-captions":
            return {
                "ok": True,
                "ass_path": str(project_dir / "captions.ass"),
                "manifest_path": str(project_dir / "captions.json"),
                "warnings": [],
            }
        if binary == "vf-audio":
            return {
                "ok": True,
                "manifest_path": str(project_dir / "audio.json"),
                "warnings": [],
            }
        return {"ok": True, "warnings": []}

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    info, errors, _warnings = showcase_runner._enrich_showcase_short(
        workspace=ROOT,
        short_name="short_standalone_9x16",
        job_state_path=job_path,
        shorts_media={
            "music_files": [str(music)],
            "sfx_files": [str(sfx)],
        },
        recipe=None,
        fallback_duration=3.0,
        fallback_source_video=str(source),
    )
    assert info["mograph_manifest_path"]
    assert errors == []
    state_dir = project_dir / "_dados" / "state"
    names = {path.name for path in state_dir.iterdir()}
    assert "short_standalone_9x16_motion_items.json" in names
    assert "short_standalone_9x16_music.json" in names
    assert "short_standalone_9x16_sfx.json" in names
    assert not any(name.startswith("short_short_") for name in names)
    assert showcase_runner._short_state_slug("viral_01") == "short_viral_01"
    assert showcase_runner._short_state_slug("short_01") == "short_01"


def test_install_pre_revised_job_state_uses_engine_stem(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import MediaInputSpec
    from vf_core.workspace import ensure_project_layout

    source_video = tmp_path / "showcase_video_vf_cut.mp4"
    source_video.write_bytes(b"video")
    transcript_source, _envelope = _write_transcript_bundle(
        tmp_path / "bundles",
        origin="vf_cut",
    )
    source_job = _write_revised_job_state(
        tmp_path / "pre_revised_source",
        engine="vf_cut",
        source_video=source_video,
        transcript_source=transcript_source,
    )
    engine_out = tmp_path / "showcase_out" / "vf_cut"
    layout = ensure_project_layout(engine_out)
    legacy_base = layout.state_dir / "showcase_video_base_timeline.json"
    legacy_job = layout.state_dir / "showcase_video_job_state.json"
    legacy_base.write_text("{}", encoding="utf-8")
    legacy_job.write_text("{}", encoding="utf-8")
    installed = showcase_runner._install_pre_revised_job_state(
        source_path=source_job,
        engine_out=engine_out,
        engine="vf_cut",
        stem="showcase_video",
        inputs=[
            MediaInputSpec(
                path=str(source_video),
                role="a_roll",
                label="a_roll",
            )
        ],
    )
    new_base = layout.state_dir / "showcase_video_vf_cut_base_timeline.json"
    new_job = layout.state_dir / "showcase_video_vf_cut_job_state.json"
    assert installed == new_job.resolve()
    assert new_base.is_file()
    assert new_job.is_file()
    assert not legacy_base.exists()
    assert not legacy_job.exists()
    payload = json.loads(new_job.read_text(encoding="utf-8"))
    assert payload["base_timeline_path"] == str(new_base.resolve())


def test_run_showcase_single_source_not_applicable_and_short_gate_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteGate"
    target.mkdir()
    audit_calls: dict[str, dict[str, Any]] = {}

    def fake_run_engine(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        showcase_out = Path(kwargs["showcase_out"])
        engine_out = showcase_out / engine
        engine_out.mkdir(parents=True, exist_ok=True)
        final = engine_out / f"showcase_video_{engine}_final.kdenlive"
        final.write_text("<mlt/>", encoding="utf-8")
        job_state = engine_out / "job_state.json"
        job_state.write_text("{}", encoding="utf-8")
        return {
            "ok": True,
            "engine": engine,
            "status": "completed",
            "execution_mode": "native",
            "decup_execution_mode": "native",
            "output_dir": str(engine_out),
            "job_state_path": str(job_state),
            "edited_transcript_path": "",
            "audio_envelope_path": "",
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": 1,
            "words_kept": 3,
            "elapsed_sec": 0.1,
            "kdenlive_valid": True,
            "plan_path": str(engine_out / "plan.json"),
            "metrics": {},
        }

    def fake_audit(**kwargs: Any) -> dict[str, Any]:
        engine = str(kwargs["engine"])
        audit_calls[engine] = dict(kwargs)
        return {
            "engine": engine,
            "ok": True,
            "checks": {
                **{name: True for name in _ALL_EFFECT_CHECKS},
                "multi_source_b_roll_source": "not_applicable",
            },
            "counts": {},
            "not_applicable_checks": ["multi_source_b_roll_source"],
        }

    def fake_comparison(
        *,
        showcase_out: Path,
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], Path, Path]:
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        html_path.write_text("<html>comparison</html>\n", encoding="utf-8")
        json_path.write_text(json.dumps({"ok": True}), encoding="utf-8")
        return (
            {
                "winner": "vf_cut",
                "ok": True,
                "golden_mode": "explicit_golden",
                "reference_mode": "golden_file",
                "golden": {
                    "schema_version": 1,
                    "video_name": "a_roll.bin",
                    "expected_words": [],
                },
                "engines": {
                    "vf_cut": {"passed": True, "failure_reasons": []},
                    "vf_decup": {"passed": True, "failure_reasons": []},
                },
            },
            html_path,
            json_path,
        )

    def fake_shorts(
        *,
        showcase_out: Path,
        **_kwargs: Any,
    ) -> tuple[dict[str, str], list[str]]:
        shorts_dir = showcase_out / "shorts"
        shorts_dir.mkdir(parents=True, exist_ok=True)
        derived = shorts_dir / "short_derived_9x16.kdenlive"
        standalone = shorts_dir / "short_standalone_9x16.kdenlive"
        derived.write_text("<mlt/>", encoding="utf-8")
        standalone.write_text("<mlt/>", encoding="utf-8")
        outputs = {
            "derived": str(derived),
            "standalone": str(standalone),
        }
        _write_fake_shorts_meta(showcase_out, outputs)
        meta_path = shorts_dir / "shorts_meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["effects"]["standalone"] = {
            "mograph_manifest_path": "",
            "project_dir": str(shorts_dir / "_projects" / "short_standalone_9x16"),
            "mograph_required": True,
            "mograph_error": {
                "stage": "short_mograph_apply",
                "error_code": "worker_failed",
                "message": "falha simulada",
                "fix_hint": "Corrija o manifesto de MoGraph",
            },
            "error_details": [],
        }
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        return outputs, []

    def fake_validate(
        kdenlive_path: Path | str,
        job_state_path: Path | str,
        output_dir: Path,
    ) -> dict[str, Any]:
        _ = job_state_path, output_dir
        if not str(kdenlive_path).strip() or not Path(str(kdenlive_path)).is_file():
            return {"ok": False, "errors": ["kdenlive_missing"], "warnings": []}
        return {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_letterbox_crop_detected": False,
                "short_double_crop_detected": False,
            },
        }

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        lambda target_dir, **_kwargs: _fake_fixture_result(Path(target_dir)),
    )
    monkeypatch.setattr(showcase_runner, "_run_engine", fake_run_engine)
    monkeypatch.setattr(showcase_runner, "_audit_engine_effects", fake_audit)
    monkeypatch.setattr(showcase_runner, "_build_comparison", fake_comparison)
    monkeypatch.setattr(showcase_runner, "_create_shorts", fake_shorts)
    monkeypatch.setattr(
        showcase_runner,
        "_validate_published_project",
        fake_validate,
    )
    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
        no_broll_source=True,
    )
    assert audit_calls
    assert all(
        call["include_b_roll_source"] is False
        and call["b_roll_source"] is None
        for call in audit_calls.values()
    )
    assert not any(
        "multi_source_b_roll_source" in item
        for item in report["missing_effects"]
    )
    standalone_validation = report["shorts_validation"]["standalone"]
    assert standalone_validation["ok"] is False
    assert standalone_validation["errors"] == [
        "short_required_mograph_missing"
    ]
    assert standalone_validation["error_code"] == "worker_failed"
    assert standalone_validation["message"] == "falha simulada"
    assert standalone_validation["fix_hint"] == (
        "Corrija o manifesto de MoGraph"
    )
    assert "short_standalone_validation" in report["missing_effects"]
    assert report["ok"] is False
    assert report["scenario"]["no_broll_source"] is True
    assert any(
        item["error_code"] == "worker_failed"
        and item["message"] == "falha simulada"
        and item["fix_hint"] == "Corrija o manifesto de MoGraph"
        for item in report["error_details"]
    )


def test_run_showcase_phase3_top_level_transparency_and_resume_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteFase3"
    target.mkdir()
    showcase_out = target / "showcase_out"
    cut_work = (
        showcase_out / "vf_cut" / "_dados" / "intermediarios" / "decup_work"
    )
    cut_work.mkdir(parents=True)
    template_path = cut_work / "review_patch_template.json"
    template_path.write_text(
        json.dumps({"update_mode": "merge", "drop_clip_ids": []}),
        encoding="utf-8",
    )
    plans = {
        "vf_cut": {
            "dropped_clip_ids": [1],
            "applied_trims": [{"clip_id": 2}],
            "confirm_drop_clip_ids": [3],
            "confirm_verify_clip_ids": [4, 5],
            "review_patch_path": str(template_path),
            "applied_discard_ranges": [
                {
                    "start_sec": 1.25,
                    "end_sec": 1.75,
                    "reason": "review_patch",
                }
            ],
        },
        "vf_decup": {
            "dropped_clip_ids": [],
            "applied_trims": [],
            "confirm_drop_clip_ids": [],
            "confirm_verify_clip_ids": [],
            "discard_ranges": [],
            "applied_discard_ranges": [],
        },
    }
    captured_engines: list[dict[str, Any]] = []
    segment_tracking = [
        {
            "tracking_mode": "face",
            "reason": "face_detected",
            "mean_luma": 120.5,
            "frames_decoded": 30,
            "suggested_speaker_x_hint": 0.42,
            "manual_hint": "",
        }
    ]
    _install_showcase_success_mocks(
        monkeypatch,
        captured_engines=captured_engines,
        plans=plans,
        summary_overrides={
            "vf_cut": {
                "pipeline_report": {
                    "stages_completed": ["plan", "audio", "broll", "captions"],
                    "stages_skipped": ["broll", "captions"],
                    "warnings": ["captions_disabled_by_recipe"],
                    "artifacts": {
                        "audio": {
                            "manifest_path": "/tmp/audio_manifest.json",
                            "music_count": 1,
                            "sfx_count": 2,
                        },
                        "broll": {"placement_count": 3},
                        "mograph": {"placement_count": 2},
                        "captions": {"chunk_count": 1},
                        "cache_stats": {
                            "mograph": {"hits": 3, "misses": 1},
                            "vault": {"hits": 2, "misses": 0},
                        },
                    },
                }
            }
        },
        shorts_effects_overrides={
            "derived": {
                "tracking_method": "face_tracker",
                "tracking_mode": "face",
                "tracking_reason": "face_detected",
                "segment_tracking": segment_tracking,
                "speaker_cx_median": 0.42,
            }
        },
        create_input_copies=True,
    )

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
        resume_review=True,
    )

    assert captured_engines
    assert all(item["auto_approve_clean"] is True for item in captured_engines)
    assert captured_engines[0]["resume_review"] is True
    assert captured_engines[0]["review_patch"] == template_path.resolve()
    assert captured_engines[1]["review_patch"] is None
    assert report["stages_skipped"] == ["captions"]
    assert report["stages_reused_from_previous_run"] == ["broll"]
    assert "captions" not in report["stages_reused_from_previous_run"]
    assert "broll" not in report["stages_skipped"]
    stages_summary = report["stages_summary"]
    assert set(stages_summary) == {"audio", "broll", "mograph", "captions"}
    audio_entry = stages_summary["audio"]["vf_cut"]
    assert audio_entry["manifest_path"] == "/tmp/audio_manifest.json"
    assert audio_entry["music_count"] == 1
    assert stages_summary["broll"]["vf_cut"]["reused_from_previous_run"] is True
    assert stages_summary["captions"]["vf_cut"]["skipped"] is True
    assert stages_summary["mograph"]["vf_decup"]["status"] == "completed"
    assert report["input_copies"] == [
        "inputs/vf_cut/showcase_video_vf_cut.mp4",
        "inputs/vf_decup/showcase_video_vf_decup.mp4",
    ]
    timings = json.loads(
        (showcase_out / "timings.json").read_text(encoding="utf-8")
    )
    assert timings["cache_hits"] >= 5
    assert timings["cache_misses"] >= 1
    assert timings["cache_hit_rate"] > 0.0
    assert timings["cache_stats"]["buckets"]["mograph"]["hits"] >= 3
    assert report["shorts_tracking_summary"]["derived"] == {
        "tracking_method": "face_tracker",
        "tracking_mode": "face",
        "tracking_reason": "face_detected",
        "segment_tracking": segment_tracking,
        "speaker_cx_median": 0.42,
    }
    manual = report["manual_decisions"]["vf_cut"]
    assert manual["origin"] == "native"
    assert manual["review_patch_path"] == str(template_path.resolve())
    assert manual["review_patch_sha256"] == hashlib.sha256(
        template_path.read_bytes()
    ).hexdigest()
    assert manual["applied_discard_ranges"] == [
        {
            "start_sec": 1.25,
            "end_sec": 1.75,
            "reason": "review_patch",
        }
    ]
    assert manual["discard_ranges_count"] == 1
    assert report["scenario"]["review_patches"]["vf_cut"] == str(
        template_path.resolve()
    )
    saved = json.loads(
        (showcase_out / "showcase_report.json").read_text(encoding="utf-8")
    )
    for key in (
        "stages_summary",
        "stages_skipped",
        "stages_reused_from_previous_run",
        "manual_decisions",
        "input_copies",
        "shorts_tracking_summary",
    ):
        assert saved[key] == report[key]
    dashboard = (showcase_out / "dashboard.html").read_text(encoding="utf-8")
    for token in (
        "stages_summary",
        "stages_reused_from_previous_run",
        "input_copies",
        "shorts_tracking_summary",
        "showcase_video_vf_cut.mp4",
    ):
        assert token in dashboard


def test_resume_review_fails_closed_when_no_patch_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteSemPatch"
    target.mkdir()

    def fail_if_called(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("fixtures must not run without review patch")

    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        fail_if_called,
    )
    with pytest.raises(showcase_runner.ShowcaseError) as exc_info:
        showcase_runner.run_showcase(
            target,
            synthetic=True,
            workspace_root=ROOT,
            resume_review=True,
        )
    assert exc_info.value.error_code == "review_patch_not_found"
    assert exc_info.value.fix_hint


def test_apply_review_patch_uses_engine_cli_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[tuple[str, str, list[str]]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 0.0,
        vault_data_dir: Path | str | None = None,
    ) -> dict[str, Any]:
        _ = workspace, timeout, vault_data_dir
        command = [str(item) for item in args]
        captured.append((package, binary, command))
        return {
            "ok": True,
            "revision_origin": "review_patch",
            "applied_discard_ranges": [
                {"start_sec": 1.0, "end_sec": 2.0, "reason": "review_patch"}
            ],
        }

    monkeypatch.setattr(
        showcase_runner,
        "_run_worker_json",
        fake_worker,
    )
    patch = tmp_path / "review_patch.json"
    patch.write_text("{}", encoding="utf-8")
    for engine in ("vf_cut", "vf_decup"):
        engine_out = tmp_path / engine
        work_dir = (
            engine_out
            / "_dados"
            / "intermediarios"
            / "decup_work"
        )
        work_dir.mkdir(parents=True)
        (work_dir / "cut_plan.json").write_text("{}", encoding="utf-8")
        info = showcase_runner._apply_review_patch_for_engine(
            workspace=ROOT,
            engine=engine,
            engine_out=engine_out,
            patch_path=patch,
        )
        assert info["ok"] is True
        archived_patch = Path(info["review_patch_path"])
        assert archived_patch.is_file()
        assert archived_patch.parent == (work_dir / "review_patches").resolve()
        assert archived_patch.name.startswith(
            "review_patch_" if engine == "vf_cut" else "review_discard_"
        )
        assert archived_patch.name.endswith(".applied.json")
        assert info["review_patch_sha256"] == hashlib.sha256(
            patch.read_bytes()
        ).hexdigest()
        assert patch.is_file()
        assert info["applied_discard_ranges"] == [
            {"start_sec": 1.0, "end_sec": 2.0, "reason": "review_patch"}
        ]
    cut_cmd = captured[0][2]
    decup_cmd = captured[1][2]
    cut_work = (
        tmp_path
        / "vf_cut"
        / "_dados"
        / "intermediarios"
        / "decup_work"
    ).resolve()
    assert captured[0][0] == "vf-cut"
    assert cut_cmd[:3] == ["plan", str(cut_work), "--review-patch"]
    assert cut_cmd[3] == f"@{patch}"
    assert captured[1][0] == "vf-decup"
    assert decup_cmd[2] == "--discard-ranges"
    assert decup_cmd[3] == f"@{patch}"

    missing = tmp_path / "missing_patch.json"
    with pytest.raises(showcase_runner.ShowcaseError) as exc_info:
        showcase_runner._resolve_review_patches(
            showcase_out=tmp_path / "showcase_out",
            resume_review=False,
            cut_review_patch=missing,
            decup_review_patch=None,
        )
    assert exc_info.value.error_code == "review_patch_not_found"
    assert exc_info.value.fix_hint

    template_dir = (
        tmp_path
        / "showcase_out"
        / "vf_decup"
        / "_dados"
        / "intermediarios"
        / "decup_work"
    )
    template_dir.mkdir(parents=True)
    disc_template = template_dir / "review_discard_template.json"
    disc_template.write_text("[]", encoding="utf-8")
    resolved = showcase_runner._resolve_review_patches(
        showcase_out=tmp_path / "showcase_out",
        resume_review=True,
        cut_review_patch=None,
        decup_review_patch=None,
    )
    assert resolved == {"vf_cut": None, "vf_decup": disc_template.resolve()}


def test_apply_review_patch_rolls_back_decup_work_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine_out = tmp_path / "vf_cut"
    work_dir = (
        engine_out / "_dados" / "intermediarios" / "decup_work"
    )
    work_dir.mkdir(parents=True)
    plan_path = work_dir / "cut_plan.json"
    transcript_path = work_dir / "edited_transcript.json"
    original_plan = '{"verify_passed": true}\n'
    original_transcript = '{"edited_duration_sec": 9.0}\n'
    plan_path.write_text(original_plan, encoding="utf-8")
    transcript_path.write_text(original_transcript, encoding="utf-8")
    patch_path = tmp_path / "review_patch.json"
    patch_path.write_text("{}", encoding="utf-8")

    def failing_worker(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        plan_path.write_text("corrompido", encoding="utf-8")
        transcript_path.write_text("corrompido", encoding="utf-8")
        return {
            "ok": False,
            "error_code": "destructive_drop_unconfirmed",
            "message": "clipe único não confirmado",
        }

    monkeypatch.setattr(
        showcase_runner,
        "_run_worker_json",
        failing_worker,
    )
    with pytest.raises(showcase_runner.ShowcaseError) as exc_info:
        showcase_runner._apply_review_patch_for_engine(
            workspace=ROOT,
            engine="vf_cut",
            engine_out=engine_out,
            patch_path=patch_path,
        )
    assert exc_info.value.error_code == "destructive_drop_unconfirmed"
    assert plan_path.read_text(encoding="utf-8") == original_plan
    assert transcript_path.read_text(encoding="utf-8") == original_transcript
    assert patch_path.is_file()


def test_already_reviewed_engine_info_requires_fresh_snapshot(
    tmp_path: Path,
) -> None:
    from vf_core.video_cache import compute_video_fingerprint

    source = tmp_path / "source.mp4"
    source.write_bytes(b"showcase-source")
    engine_out = tmp_path / "vf_cut"
    state_dir = engine_out / "_dados" / "state"
    work_dir = engine_out / "_dados" / "intermediarios" / "decup_work"
    state_dir.mkdir(parents=True)
    work_dir.mkdir(parents=True)
    transcript_path = state_dir / "showcase_video_edited_transcript.json"
    transcript_path.write_text(
        json.dumps({"edited_duration_sec": 9.0}),
        encoding="utf-8",
    )
    base_path = state_dir / "showcase_video_base_timeline.json"
    base_path.write_text("{}", encoding="utf-8")
    plan_path = work_dir / "cut_plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "verify_passed": True,
                "export_blocked": False,
                "blocking_reasons": [],
                "edited_duration_sec": 9.0,
                "review_patch_path": "",
                "review_patch_sha256": "",
            }
        ),
        encoding="utf-8",
    )
    job_path = state_dir / "showcase_video_job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "job_id": "vf_cut_showcase",
                "project_dir": str(engine_out),
                "source_video": str(source),
                "base_timeline_path": str(base_path),
                "edited_transcript_path": str(transcript_path),
                "decup_engine": "vf_cut",
                "video_fingerprint": compute_video_fingerprint(source),
                "completed_stages": ["cut", "decup"],
                "layout_version": 2,
            }
        ),
        encoding="utf-8",
    )
    patch_path = tmp_path / "review_patch.json"
    patch_path.write_text("{}", encoding="utf-8")

    info = showcase_runner._already_reviewed_engine_info(
        engine_out=engine_out,
        engine="vf_cut",
        engine_input=source,
        patch_path=patch_path,
    )
    assert info is not None
    assert info["revision_action"] == "already_applied_skipped"
    assert info["job_state_path"] == str(job_path.resolve())
    assert info["review_patch_path"] == str(patch_path.resolve())

    drifted = json.loads(plan_path.read_text(encoding="utf-8"))
    drifted["edited_duration_sec"] = 12.0
    plan_path.write_text(json.dumps(drifted), encoding="utf-8")
    assert (
        showcase_runner._already_reviewed_engine_info(
            engine_out=engine_out,
            engine="vf_cut",
            engine_input=source,
            patch_path=patch_path,
        )
        is None
    )


def test_showcase_main_defaults_auto_approve_clean_and_accepts_opt_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []

    def fake_run_showcase(*_args: Any, **kwargs: Any) -> dict[str, Any]:
        captured.append(dict(kwargs))
        return {"ok": True}

    monkeypatch.setattr(showcase_runner, "run_showcase", fake_run_showcase)
    assert showcase_runner.main(["--dir", str(tmp_path)]) == 0
    assert captured[-1]["auto_approve_clean"] is True
    assert captured[-1]["resume_review"] is False
    assert showcase_runner.main(
        ["--dir", str(tmp_path), "--no-auto-approve-clean"]
    ) == 0
    assert captured[-1]["auto_approve_clean"] is False
    patch = tmp_path / "cut_patch.json"
    patch.write_text("{}", encoding="utf-8")
    assert showcase_runner.main(
        [
            "--dir",
            str(tmp_path),
            "--resume-review",
            "--cut-review-patch",
            str(patch),
            "--decup-review-patch",
            str(patch),
        ]
    ) == 0
    assert captured[-1]["resume_review"] is True
    assert captured[-1]["cut_review_patch"] == str(patch)
    assert captured[-1]["decup_review_patch"] == str(patch)
    assert captured[-1]["offline"] is False
    assert captured[-1]["allow_golden_alert"] is False
    assert (
        showcase_runner.main(
            ["--dir", str(tmp_path), "--offline", "--allow-golden-alert"]
        )
        == 0
    )
    assert captured[-1]["offline"] is True
    assert captured[-1]["allow_golden_alert"] is True

def test_build_high_retention_showcase_plan_120s_contract(
    tmp_path: Path,
) -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(120.0)
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=120.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert plan.recipe_slug == "teste_completo"
    assert validate_edit_plan(plan, recipe, vault, 120.0) == []
    assert plan.edited_duration_sec == 120.0
    assert len(plan.brolls) == 6
    assert len(plan.mographs) >= 8
    distinct_templates = {item.template for item in plan.mographs}
    assert len(distinct_templates) >= 8
    assert distinct_templates <= set(recipe.allowed_mograph_templates)
    assert {
        "lower_third",
        "stat_card",
        "site_3d",
    } <= distinct_templates

    assert {item.effect for item in plan.camera_fx} == set(
        recipe.allowed_camera_fx
    )
    assert len({item.effect for item in plan.camera_fx}) == 15

    starts = _plan_events_sorted(plan)
    assert len(starts) == len(plan.brolls) + len(plan.mographs) + len(
        plan.camera_fx
    )
    intervals = [
        round(current - previous, 3)
        for previous, current in zip(starts, starts[1:], strict=False)
    ]
    assert intervals
    in_range = [value for value in intervals if 4.0 <= value <= 8.0]
    assert len(in_range) / len(intervals) >= 0.8
    assert len(set(intervals)) > 1
    second_plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=120.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert _plan_events_sorted(second_plan) == starts

    for broll in plan.brolls:
        for other in [*plan.mographs, *plan.camera_fx]:
            assert not (
                broll.start_sec < other.end_sec - 1e-9
                and other.start_sec < broll.end_sec - 1e-9
            ), (broll.slot_id, other.slot_id)
        assert broll.motion in list(
            showcase_runner._HIGH_RETENTION_KEN_BURNS
        )
        assert broll.pip_corner in {
            "top_right",
            "bottom_right",
            "top_left",
            "bottom_left",
        }

    def _is_image_broll(item: Any) -> bool:
        reason = str(item.reason or "").casefold()
        return any(
            token in reason for token in ("foto", "imagem", "image", "photo")
        )

    for window_start in (0.0, 45.0, 90.0):
        window_end = min(120.0, window_start + 45.0)
        in_window = [
            item
            for item in plan.brolls
            if item.start_sec < window_end and item.end_sec > window_start
        ]
        assert any(_is_image_broll(item) for item in in_window)
        assert any(not _is_image_broll(item) for item in in_window)

    transcript_tokens = ["tecnologia"]
    for mograph in plan.mographs:
        rendered = json.dumps(mograph.params, ensure_ascii=False).casefold()
        assert any(token in rendered for token in transcript_tokens), (
            mograph.template,
            mograph.params,
        )
    lower_thirds = [
        item for item in plan.mographs if item.template == "lower_third"
    ]
    assert lower_thirds
    assert lower_thirds[0].params.get("screen_zone") == "bottom"
    assert lower_thirds[0].dock == "bottom"
    sentences = showcase_runner._high_retention_sentences(transcript)
    assert any(
        lower_thirds[0].start_sec < sentence_end
        and lower_thirds[0].end_sec > sentence_start
        for sentence_start, sentence_end, _text in sentences
    )
    assert len(plan.sfx) >= 3
    assert len(plan.music) >= 1
    assert plan.captions.style_rotation == list(
        showcase_runner._HIGH_RETENTION_CAPTION_STYLES
    )
    assert plan.captions.size_rotation == list(
        showcase_runner._HIGH_RETENTION_CAPTION_SIZES
    )

    showcase_out, engines, _plan_path = _high_retention_plan_files(
        tmp_path,
        plan,
        transcript,
    )
    pacing = showcase_runner.compute_retention_pacing(
        showcase_out=showcase_out,
        engines=engines,
        recipe=recipe,
        workspace=ROOT,
    )
    assert pacing["cadence_ok"] is True
    assert pacing["intervals_in_range_ratio"] >= 0.8
    assert pacing["variable_intervals"] is True
    assert pacing["camera_fx_coverage_ok"] is True
    assert set(pacing["camera_fx_styles"]) == set(recipe.allowed_camera_fx)
    assert pacing["mograph_distinct_ok"] is True
    assert pacing["mograph_distinct_count"] >= 8
    assert pacing["window_coverage_ok"] is True
    assert pacing["covered_45s_windows"] == pacing["eligible_45s_windows"]
    assert pacing["broll_video_count"] >= 3
    assert pacing["broll_image_count"] >= 3
    assert pacing["broll_sources_used"]["vault"] >= len(plan.brolls)
    assert pacing["caption_collisions_avoided"] >= 1
    assert pacing["voice_polish"] == "broadcast"
    assert pacing["interval_sec"] == [4.0, 8.0]


def test_build_high_retention_showcase_plan_300s_distribution_contract(
    tmp_path: Path,
) -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(300.0)
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=300.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(plan, recipe, vault, 300.0) == []
    assert plan.mographs
    quartiles = [0, 0, 0, 0]
    for mograph in plan.mographs:
        index = min(3, int((float(mograph.start_sec) / 300.0) * 4))
        quartiles[index] += 1
    assert all(count >= 1 for count in quartiles), quartiles
    assert quartiles[-1] >= 1
    assert quartiles[0] / len(plan.mographs) <= 0.35
    assert plan.camera_fx
    assert 8.0 <= min(float(item.start_sec) for item in plan.camera_fx) <= 25.0
    assert all(
        float(item.end_sec) - float(item.start_sec) <= 5.0 + 1e-6
        for item in plan.camera_fx
    )
    brolls = sorted(plan.brolls, key=lambda item: float(item.start_sec))
    assert brolls
    assert all(
        2.8 - 1e-6
        <= float(item.end_sec) - float(item.start_sec)
        <= 5.2 + 1e-6
        for item in brolls
    )
    image_ids = [
        item.vault_asset_id
        for item in brolls
        if "foto" in str(item.reason or "").casefold()
    ]
    assert all(
        left != right
        for left, right in zip(image_ids, image_ids[1:], strict=False)
    )
    broll_gaps = [
        float(current.start_sec) - float(previous.end_sec)
        for previous, current in zip(brolls, brolls[1:], strict=False)
    ]
    assert broll_gaps
    assert max(broll_gaps) <= 35.0
    sfx_events = sorted(plan.sfx, key=lambda item: float(item.at_sec))
    assert len(sfx_events) >= 10
    sfx_times = [float(item.at_sec) for item in sfx_events]
    sfx_gaps = [
        current - previous
        for previous, current in zip(sfx_times, sfx_times[1:], strict=False)
    ]
    assert sfx_gaps
    assert max(sfx_gaps) <= 35.0
    assert 0.0 <= sfx_times[0] <= 35.0
    assert 300.0 - sfx_times[-1] <= 35.0
    assert len({tuple(item.required_tags) for item in sfx_events}) >= 2


def test_build_high_retention_showcase_plan_180s_continuity_contract(
    tmp_path: Path,
) -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(180.0)
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=180.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(plan, recipe, vault, 180.0) == []
    assert plan.captions.enabled is True
    assert len(plan.brolls) >= 6
    assert len(plan.mographs) >= 5
    assert len(plan.camera_fx) >= 8
    assert len(plan.sfx) >= 10
    assert all(
        broll.pip_corner in {"top_left", "top_right"}
        for broll in plan.brolls
        if broll.pip_narrator
    )
    assert all(
        broll.pip_corner != "bottom_right"
        for broll in plan.brolls
        if broll.pip_narrator
    )
    camera_durations = [
        float(item.end_sec) - float(item.start_sec)
        for item in plan.camera_fx
    ]
    assert max(camera_durations) <= 5.5
    assert max(camera_durations) <= 6.0
    intervals = [
        (float(item.start_sec), float(item.end_sec))
        for item in [*plan.brolls, *plan.mographs, *plan.camera_fx]
    ]
    max_visual_gap, _gap_start, _gap_end = (
        showcase_runner._visual_gap_metrics(intervals, 180.0)
    )
    assert max_visual_gap <= 12.0
    showcase_out, engines, _plan_path = _high_retention_plan_files(
        tmp_path,
        plan,
        transcript,
    )
    pacing = showcase_runner.compute_retention_pacing(
        showcase_out=showcase_out,
        engines=engines,
        recipe=recipe,
        workspace=ROOT,
    )
    assert pacing["max_visual_gap_sec"] <= 12.0
    assert pacing["broll_count"] >= 6
    assert pacing["mograph_count"] >= 5
    assert pacing["camera_fx_count"] >= 8
    assert pacing["sfx_count"] >= 10
    assert pacing["max_camera_fx_duration_sec"] <= 5.5
    assert pacing["camera_fx_coverage_ok"] is True
    assert pacing["window_coverage_ok"] is True
    assert pacing["cadence_ok"] is True


def test_seed_caption_collision_plan_and_retention_metrics(
    tmp_path: Path,
) -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(120.0)
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=120.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    engine_out = tmp_path / "showcase_out" / "vf_cut"
    showcase_runner._seed_caption_collision_plan(
        engine_out,
        plan,
        transcript,
    )
    caption_plan_path = (
        engine_out / "_dados" / "legendas" / "captions_plan.json"
    )
    assert caption_plan_path.is_file()
    chunks = json.loads(caption_plan_path.read_text(encoding="utf-8"))[
        "chunks"
    ]
    bottom_windows = showcase_runner._plan_bottom_mograph_windows(plan)
    assert bottom_windows
    assert len(chunks) >= 1
    assert all(
        any(
            chunk["start_sec"] < window_end
            and chunk["end_sec"] > window_start
            for window_start, window_end in bottom_windows
        )
        for chunk in chunks
    )
    assert all(chunk["text"] for chunk in chunks)

    motion_result_path = (
        engine_out / "_dados" / "state" / "motion_apply_result.json"
    )
    motion_result_path.parent.mkdir(parents=True, exist_ok=True)
    motion_result_path.write_text(
        json.dumps({"caption_collisions_avoided": 1}),
        encoding="utf-8",
    )
    showcase_out, engines, _plan_path = _high_retention_plan_files(
        tmp_path,
        plan,
        transcript,
    )
    pacing = showcase_runner.compute_retention_pacing(
        showcase_out=showcase_out,
        engines=engines,
        recipe=recipe,
        workspace=ROOT,
    )
    assert pacing["caption_collisions_avoided"] >= 1


def test_search_showcase_api_brolls_online_and_offline_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in showcase_runner._BROLL_API_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(120.0)
    calls: list[dict[str, Any]] = []

    def fake_worker(
        workspace: Path,
        package: str,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float = 600.0,
        env_extra: Any = None,
    ) -> dict[str, Any]:
        _ = timeout, env_extra
        calls.append(
            {
                "workspace": workspace,
                "package": package,
                "binary": binary,
                "args": list(args),
            }
        )
        return {
            "ok": True,
            "warnings": ["provider_timeout:coverr"],
            "results": [
                {
                    "query": "tecnologia edicao video",
                    "candidates": [
                        *[
                            {
                                "candidate_id": f"pexels-{index}",
                                "provider": "pexels",
                                "kind": "video",
                                "query": "tecnologia edicao video",
                                "title": f"Tech {index}",
                            }
                            for index in range(1, 5)
                        ],
                        *[
                            {
                                "candidate_id": f"unsplash-{index}",
                                "provider": "unsplash",
                                "kind": "image",
                                "query": "tecnologia edicao video",
                                "title": f"Photo {index}",
                            }
                            for index in range(1, 5)
                        ],
                    ],
                }
            ],
        }

    monkeypatch.setattr(showcase_runner, "_run_worker_json", fake_worker)
    info_no_keys = showcase_runner.search_showcase_api_brolls(
        workspace=ROOT,
        transcript=transcript,
        output_dir=tmp_path / "out_no_keys",
    )
    assert info_no_keys["reason"] == "no_api_keys"
    assert info_no_keys["used"] is False
    assert info_no_keys["candidates"] == []
    assert calls == []

    monkeypatch.setenv("PEXELS_API_KEY", "test-secret")
    out_dir = tmp_path / "engine_out"
    cache_dir = tmp_path / "shared_cache"
    info = showcase_runner.search_showcase_api_brolls(
        workspace=ROOT,
        transcript=transcript,
        output_dir=out_dir,
        vault_data_dir=tmp_path / "vault",
        shared_cache_dir=cache_dir,
    )
    assert len(calls) == 1
    assert calls[0]["package"] == "vf-broll"
    args = calls[0]["args"]
    assert args[0] == "search-batch"
    for token, expected in (
        ("--queries-file", str(out_dir / "broll_api_queries.json")),
        ("--output-dir", str(out_dir)),
        ("--source-mode", "vault_first"),
        ("--shared-cache-dir", str(cache_dir)),
        ("--vault-data-dir", str(tmp_path / "vault")),
    ):
        assert token in args
        assert args[args.index(token) + 1] == expected
    assert "--allow-external-fallback" in args
    assert info["ok"] is True
    assert info["used"] is True
    assert info["broll_sources_used"]["api"] == 8
    assert {"pexels", "unsplash"} <= set(info["providers"])
    assert info["warnings"] == ["provider_timeout:coverr"]
    queries = json.loads(
        (out_dir / "broll_api_queries.json").read_text(encoding="utf-8")
    )
    assert queries and all(item["query"] for item in queries)

    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        info["candidates"],
        duration=120.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(plan, recipe, vault, 120.0) == []
    assert all(item.source == "vault_tags" for item in plan.brolls)
    api_brolls = [
        item
        for item in plan.brolls
        if "api b-roll" in item.reason.casefold()
    ]
    assert len(api_brolls) == len(plan.brolls)
    assert all(
        item.query in {"tecnologia edicao video", "tecnologia edicao"}
        or "tecnologia" in item.query
        for item in api_brolls
    )
    sources = showcase_runner._engine_broll_sources_used(
        plan,
        job_path=None,
        job_payload={},
        api_info=info,
    )
    assert sources["api"] == len(plan.brolls)
    showcase_out, engines, _plan_path = _high_retention_plan_files(
        tmp_path,
        plan,
        transcript,
    )
    engines["vf_cut"]["broll_sources_used"] = sources
    pacing = showcase_runner.compute_retention_pacing(
        showcase_out=showcase_out,
        engines=engines,
        recipe=recipe,
        workspace=ROOT,
    )
    assert pacing["broll_sources_used"]["api"] > 0

    calls.clear()
    info_offline = showcase_runner.search_showcase_api_brolls(
        workspace=ROOT,
        transcript=transcript,
        output_dir=tmp_path / "out_offline",
        offline=True,
    )
    assert info_offline["reason"] == "offline"
    assert info_offline["used"] is False
    assert info_offline["candidates"] == []
    assert info_offline["warnings"] == []
    assert calls == []
    info_synthetic = showcase_runner.search_showcase_api_brolls(
        workspace=ROOT,
        transcript=transcript,
        output_dir=tmp_path / "out_synthetic",
        synthetic_only=True,
    )
    assert info_synthetic["reason"] == "synthetic_only"
    assert calls == []


def test_search_showcase_api_brolls_failure_falls_back_to_vault(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in showcase_runner._BROLL_API_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PEXELS_API_KEY", "test-secret")
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(120.0)

    def failing_worker(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise ShowcaseRunnerNetworkError("network_unreachable")

    monkeypatch.setattr(showcase_runner, "_run_worker_json", failing_worker)
    info = showcase_runner.search_showcase_api_brolls(
        workspace=ROOT,
        transcript=transcript,
        output_dir=tmp_path / "out_failed",
        shared_cache_dir=tmp_path / "cache",
    )
    assert info["ok"] is False
    assert info["used"] is False
    assert info["reason"] == "search_failed"
    assert info["candidates"] == []
    assert info["warnings"]
    assert info["warnings"][0].startswith("broll_api_search_failed:")

    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        info["candidates"],
        duration=120.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(plan, recipe, vault, 120.0) == []
    assert all(item.source == "vault_id" for item in plan.brolls)
    assert all(
        "api b-roll" not in item.reason.casefold()
        for item in plan.brolls
    )
    showcase_out, engines, _plan_path = _high_retention_plan_files(
        tmp_path,
        plan,
        transcript,
    )
    pacing = showcase_runner.compute_retention_pacing(
        showcase_out=showcase_out,
        engines=engines,
        recipe=recipe,
        workspace=ROOT,
        offline=True,
    )
    assert pacing["offline"] is True
    assert pacing["broll_sources_used"]["api"] == 0
    assert pacing["broll_sources_used"]["vault"] >= len(plan.brolls)
    assert pacing["cadence_ok"] is True
    assert pacing["window_coverage_ok"] is True
    assert pacing["caption_collisions_avoided"] >= 1


def test_build_high_retention_plan_screen_recording_and_long_cap() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(120.0)
    scene_map = {
        "segments": [
            {
                "start_sec": 0.0,
                "end_sec": 45.0,
                "is_screen_recording": False,
            },
            {
                "start_sec": 45.0,
                "end_sec": 90.0,
                "is_screen_recording": True,
            },
            {
                "start_sec": 90.0,
                "end_sec": 120.0,
                "is_screen_recording": False,
            },
        ]
    }
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        scene_map,
        vault_info,
        [],
        duration=120.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(plan, recipe, vault, 120.0) == []
    for broll in plan.brolls:
        assert not (
            broll.start_sec < 90.0 - 1e-9
            and broll.end_sec > 45.0 + 1e-9
        ), (broll.slot_id, broll.start_sec, broll.end_sec)
    eligible = showcase_runner._high_retention_windows(
        120.0,
        [(45.0, 90.0)],
    )
    assert len(eligible) == 2
    assert len(plan.brolls) == 4
    for window_start, window_end in eligible:
        in_window = [
            item
            for item in plan.brolls
            if item.start_sec < window_end and item.end_sec > window_start
        ]
        assert any("foto" in item.reason.casefold() for item in in_window)
        assert any("vídeo" in item.reason.casefold() for item in in_window)

    long_transcript = _high_retention_transcript(600.0)
    long_plan = showcase_runner.build_high_retention_showcase_plan(
        long_transcript,
        None,
        vault_info,
        [],
        duration=600.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(long_plan, recipe, vault, 600.0) == []
    assert len(long_plan.mographs) <= 18
    assert len({item.template for item in long_plan.mographs}) >= 8
    assert {item.effect for item in long_plan.camera_fx} == set(
        recipe.allowed_camera_fx
    )
    starts = _plan_events_sorted(long_plan)
    intervals = [
        round(current - previous, 3)
        for previous, current in zip(starts, starts[1:], strict=False)
    ]
    assert len([v for v in intervals if 4.0 <= v <= 8.0]) / len(
        intervals
    ) >= 0.8


def test_allow_golden_alert_exit_zero_and_dashboard_banner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "TesteAlertaGolden"
    target.mkdir()
    _install_showcase_success_mocks(
        monkeypatch,
        captured_engines=[],
        golden_fail=True,
    )
    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
        allow_golden_alert=True,
    )
    assert report["ok"] is False
    assert report["ok_with_golden_alert"] is True
    assert report["all_gates_passed"] is False
    assert report["pipeline_ok"] is True
    assert report["composite_status"] == "PASS_COM_ALERTA_GOLDEN"
    assert report["allow_golden_alert"] is True
    assert report["retention_pacing"]["voice_polish"] == "broadcast"
    assert report["voice_polish"] == "broadcast"
    dashboard_text = (
        target / "showcase_out" / "dashboard.html"
    ).read_text(encoding="utf-8")
    assert "Alerta Golden" in dashboard_text
    assert "--allow-golden-alert" in dashboard_text
    assert "ok_with_golden_alert" in dashboard_text
    assert "retention_pacing" in dashboard_text
    legacy_text = (
        target
        / "showcase_out"
        / "_dados"
        / "relatorios"
        / "dashboard.html"
    ).read_text(encoding="utf-8")
    assert "Alerta Golden" in legacy_text

    captured: list[dict[str, Any]] = []

    def fake_run_showcase(*_args: Any, **kwargs: Any) -> dict[str, Any]:
        captured.append(dict(kwargs))
        return {
            "ok": False,
            "ok_with_golden_alert": True,
            "pipeline_ok": True,
            "all_gates_passed": False,
            "composite_status": "PASS_COM_ALERTA_GOLDEN",
        }

    monkeypatch.setattr(showcase_runner, "run_showcase", fake_run_showcase)
    assert (
        showcase_runner.main(
            ["--dir", str(target), "--allow-golden-alert"]
        )
        == 0
    )
    assert captured[-1]["allow_golden_alert"] is True
    assert showcase_runner.main(["--dir", str(target)]) == 1
    assert captured[-1]["allow_golden_alert"] is False


class ShowcaseRunnerNetworkError(RuntimeError):
    pass


def test_build_high_retention_180s_camera_gap_and_mograph_reading_time() -> None:
    from vf_mograph.models import MotionPlacement
    from vf_mograph.pipeline import _normalize_placements
    from vf_mograph.templates import compute_min_readable_duration

    from vf_core.contracts import EditedTranscript

    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(180.0)
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=180.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    assert validate_edit_plan(plan, recipe, vault, 180.0) == []
    camera_windows = sorted(
        (float(item.start_sec), float(item.end_sec))
        for item in plan.camera_fx
    )
    assert len(camera_windows) >= 8
    min_gap_between_camera_fx = min(
        next_start - previous_end
        for (_previous_start, previous_end), (
            next_start,
            _next_end,
        ) in zip(camera_windows, camera_windows[1:], strict=False)
    )
    assert min_gap_between_camera_fx >= 2.5 - 1e-6

    placements: list[MotionPlacement] = []
    for mograph in plan.mographs:
        minimum = compute_min_readable_duration(
            mograph.template,
            mograph.params,
        )
        assert (
            showcase_runner._mograph_min_reading_sec(
                mograph.template,
                mograph.params,
            )
            == pytest.approx(minimum)
        )
        assert float(mograph.end_sec) - float(mograph.start_sec) >= (
            minimum - 1e-3
        )
        placements.append(
            MotionPlacement.model_construct(
                asset_id=mograph.slot_id,
                kind="graphic",
                template=mograph.template,
                start_sec=float(mograph.start_sec),
                end_sec=float(mograph.end_sec),
                params=dict(mograph.params),
                enforce_reading_time=True,
            )
        )

    class _EmptyOccupancy:
        def intervals(self, *, tracks: Sequence[str] = ()) -> list[Any]:
            del tracks
            return []

    _normalized, warnings = _normalize_placements(
        placements,
        EditedTranscript.model_construct(
            source_video="showcase_video.mp4",
            edited_duration_sec=180.0,
            sentences=[],
        ),
        180.0,
        occupancy=_EmptyOccupancy(),
    )
    assert not [
        warning
        for warning in warnings
        if warning.startswith("motion_reading_time_extended:")
    ]


def test_long_engine_output_guard_rejects_vertical_and_short() -> None:
    showcase_runner._validate_long_engine_output(
        engine="vf_cut",
        width=1920,
        height=1080,
        edited_duration_sec=600.0,
        source_duration_sec=600.0,
    )
    with pytest.raises(showcase_runner.ShowcaseError) as vertical:
        showcase_runner._validate_long_engine_output(
            engine="vf_cut",
            width=1080,
            height=1920,
            edited_duration_sec=39.27,
            source_duration_sec=600.0,
        )
    assert vertical.value.code == "long_output_orientation_invalid"
    with pytest.raises(showcase_runner.ShowcaseError) as short:
        showcase_runner._validate_long_engine_output(
            engine="vf_cut",
            width=1920,
            height=1080,
            edited_duration_sec=39.27,
            source_duration_sec=600.0,
        )
    assert short.value.code == "long_output_duration_too_short"


def test_pick_showcase_short_window_returns_disjoint_windows() -> None:
    duration = 300.0
    sentences = [
        (
            float(start),
            min(duration, float(start) + 4.5),
            f"Frase de teste {index}",
        )
        for index, start in enumerate(range(0, int(duration), 5))
    ]
    selected: list[tuple[float, float]] = []
    for index in range(4):
        window = showcase_runner._pick_showcase_short_window(
            duration,
            sentences,
            index=index,
            total=4,
            exclude_windows=selected,
        )
        assert window is not None
        for previous in selected:
            overlap = max(
                0.0,
                min(window[1], previous[1])
                - max(window[0], previous[0]),
            )
            assert overlap == pytest.approx(0.0)
        assert window[1] > window[0]
        selected.append(window)


def test_camera_fx_catalog_slots_respect_max_fx_and_min_gap() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    slots = showcase_runner._camera_fx_catalog_slots(
        39.0,
        recipe.allowed_camera_fx,
    )
    assert 1 <= len(slots) <= showcase_runner._max_camera_fx_windows(39.0)
    assert showcase_runner._max_camera_fx_windows(39.0) == 5
    windows = sorted(
        (float(item["start_sec"]), float(item["end_sec"]))
        for item in slots
    )
    for (_previous_start, previous_end), (next_start, _next_end) in zip(
        windows,
        windows[1:],
        strict=False,
    ):
        assert next_start - previous_end >= 2.5 - 1e-6
    for start, end in windows:
        assert 0.0 < end - start <= 5.5 + 1e-6


def test_showcase_long_plan_brolls_are_unique_balanced_and_early() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    transcript = _high_retention_transcript(300.0)
    plan = showcase_runner.build_high_retention_showcase_plan(
        transcript,
        None,
        vault_info,
        [],
        duration=300.0,
        recipe=recipe,
        vault_enum=vault,
        screenshot_path="/tmp/vf_site.png",
    )
    brolls = sorted(plan.brolls, key=lambda item: float(item.start_sec))
    assert brolls
    source_ids = [item.vault_asset_id for item in brolls]
    assert None not in source_ids
    assert len(set(source_ids)) == len(source_ids)
    video_ids = {int(item["id"]) for item in vault_info["videos"]}
    image_ids = {int(item["id"]) for item in vault_info["images"]}
    video_count = sum(
        1 for item in brolls if item.vault_asset_id in video_ids
    )
    image_count = sum(
        1 for item in brolls if item.vault_asset_id in image_ids
    )
    assert video_count + image_count == len(brolls)
    assert abs(video_count - image_count) <= 1
    assert float(brolls[0].start_sec) <= 25.0
    assert float(brolls[-1].start_sec) >= 0.8 * 300.0


def test_showcase_api_broll_queries_use_limit8_and_balanced_kinds() -> None:
    transcript = _high_retention_transcript(120.0)
    queries = showcase_runner.build_api_broll_queries(
        transcript,
        max_queries=6,
    )
    assert len(queries) == 6
    assert all(int(item["limit"]) == 8 for item in queries)
    kinds = [str(item["kind"]) for item in queries]
    assert kinds.count("video") == 3
    assert kinds.count("image") == 3
    assert all(
        left != right for left, right in zip(kinds, kinds[1:], strict=False)
    )
    assert len({str(item["query"]) for item in queries}) == len(queries)


def test_showcase_bottom_media_paths_dedupes_pool_for_shorts(
    tmp_path: Path,
) -> None:
    clip_a = tmp_path / "clip_a.mp4"
    clip_b = tmp_path / "clip_b.mp4"
    photo_a = tmp_path / "photo_a.png"
    photo_b = tmp_path / "photo_b.png"
    fallback = tmp_path / "fallback.mp4"
    for path in (clip_a, clip_b, photo_a, photo_b, fallback):
        path.write_bytes(path.name.encode("utf-8"))
    job_path = tmp_path / "cut_job_state.json"
    job_path.write_text("{}", encoding="utf-8")
    paths = showcase_runner._showcase_bottom_media_paths(
        job_path,
        {
            "vault_clips": [str(clip_a), str(clip_a), str(clip_b)],
            "broll_photos": [str(photo_a), str(photo_b), str(photo_a)],
        },
        fallback,
    )
    assert paths == [
        str(clip_a.resolve()),
        str(clip_b.resolve()),
        str(photo_a.resolve()),
        str(photo_b.resolve()),
    ]
    assert len(paths) == len(set(paths))


def test_showcase_camera_fx_plan_has_zero_overlaps_for_40_180_600s() -> None:
    from vf_core import EditPlan

    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    vault = _full_vault_catalog()
    vault_info = _full_vault_info()
    for duration in (40.0, 180.0, 600.0):
        plan = showcase_runner.build_high_retention_showcase_plan(
            _high_retention_transcript(duration),
            None,
            vault_info,
            [],
            duration=duration,
            recipe=recipe,
            vault_enum=vault,
            screenshot_path="/tmp/vf_site.png",
        )
        ensured = showcase_runner._ensure_full_showcase_plan(
            plan,
            duration=duration,
            recipe=recipe,
            vault_enum=vault,
            vault_info=vault_info,
        )
        for candidate in (plan, ensured):
            reparsed = EditPlan.model_validate(
                candidate.model_dump(mode="json")
            )
            assert validate_edit_plan(
                reparsed,
                recipe,
                vault,
                duration,
            ) == []
            camera = sorted(
                reparsed.camera_fx,
                key=lambda item: float(item.start_sec),
            )
            assert camera
            assert [
                float(item.start_sec) for item in camera
            ] == [
                float(item.start_sec) for item in reparsed.camera_fx
            ]
            for previous, current in zip(
                camera,
                camera[1:],
                strict=False,
            ):
                assert previous.end_sec + 2.5 <= current.start_sec
            assert camera[-1].end_sec <= duration - 0.5
            assert all(
                item.kind in {"video", "image", "auto"}
                for item in reparsed.brolls
            )


def test_camera_fx_catalog_slots_with_blocked_windows_never_overlap() -> None:
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    blocked = [
        (55.0, 90.0),
        (130.0, 160.0),
        (200.0, 250.0),
        (300.0, 360.0),
        (420.0, 450.0),
    ]
    slots = showcase_runner._camera_fx_catalog_slots(
        500.0,
        recipe.allowed_camera_fx,
        blocked_windows=blocked,
    )
    assert slots
    assert [float(item["start_sec"]) for item in slots] == sorted(
        float(item["start_sec"]) for item in slots
    )
    for previous, current in zip(slots, slots[1:], strict=False):
        assert float(previous["end_sec"]) + 2.5 <= float(current["start_sec"])
    for item in slots:
        assert 0.0 <= float(item["start_sec"]) < float(item["end_sec"])
        assert float(item["end_sec"]) <= 500.0 - 0.5


def test_prepare_showcase_out_removes_orphan_manual_patches_and_kdenlive(
    tmp_path: Path,
) -> None:
    showcase_out = tmp_path / "showcase_out"
    kdenlive_dir = showcase_out / "kdenlive"
    kdenlive_dir.mkdir(parents=True)
    (kdenlive_dir / "old.kdenlive").write_text("<mlt/>", encoding="utf-8")
    orphan = showcase_out / "manual_patch_test1.json"
    orphan.write_text("{}", encoding="utf-8")
    nested_orphan = (
        showcase_out
        / "shorts"
        / "_projects"
        / "short_01"
        / "manual_patch_test2.json"
    )
    nested_orphan.parent.mkdir(parents=True)
    nested_orphan.write_text("{}", encoding="utf-8")
    sentinel = showcase_out / "keep_me.txt"
    sentinel.write_text("preserve", encoding="utf-8")

    showcase_runner._prepare_showcase_out(
        showcase_out,
        keep_out=True,
        decup_cache_dir=None,
    )

    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert not kdenlive_dir.exists()
    assert not orphan.exists()
    assert not nested_orphan.exists()


def test_build_comparison_separates_quality_degradation_from_structural_failure(
    tmp_path: Path,
) -> None:
    def _engines(out: Path) -> dict[str, dict[str, Any]]:
        out.mkdir(parents=True, exist_ok=True)
        engines: dict[str, dict[str, Any]] = {}
        for engine in ("vf_cut", "vf_decup"):
            engine_dir = out / engine
            engine_dir.mkdir(parents=True, exist_ok=True)
            final = engine_dir / f"showcase_video_{engine}_final.kdenlive"
            final.write_text("<mlt/>", encoding="utf-8")
            base_timeline = (
                engine_dir / f"showcase_video_{engine}_base_timeline.json"
            )
            base_timeline.write_text(
                json.dumps({"edited_duration_sec": 9.0}),
                encoding="utf-8",
            )
            transcript, envelope = _write_transcript_bundle(
                tmp_path / f"bundles_{engine}",
                origin=engine,
            )
            engines[engine] = {
                "ok": True,
                "engine": engine,
                "status": "completed",
                "execution_mode": "native",
                "base_timeline_path": str(base_timeline),
                "edited_transcript_path": str(transcript),
                "audio_envelope_path": str(envelope),
                "kdenlive_path": str(final),
                "edited_duration_sec": 9.0,
                "clip_count": len(showcase_fixtures.PHRASES),
                "words_kept": len(
                    normalize_words(" ".join(showcase_fixtures.PHRASES))
                ),
                "elapsed_sec": 1.0,
                "kdenlive_valid": True,
                "validation": {"ok": True},
            }
        return engines

    golden = showcase_fixtures.build_golden_reference(
        "showcase_video.mp4"
    ).model_copy(update={"expected_words": ["palavra_inexistente"]})
    out = tmp_path / "quality_out"
    engines = _engines(out)
    engines["vf_decup"] = {
        **engines["vf_decup"],
        "verify_passed": False,
        "decup_best_effort_export": True,
        "decup_best_effort_warning": (
            "decup_best_effort_continued:vf_decup:stagnated"
        ),
    }
    report, _html_path, json_path = showcase_runner._build_comparison(
        showcase_out=out,
        engines=engines,
        golden_model=golden,
        golden_mode="explicit_golden",
        video_name="showcase_video.mp4",
        source_duration=12.0,
    )
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["all_gates_passed"] is False
    assert payload["errors"] == []
    assert payload["degraded_engines"] == ["vf_decup"]
    assert report["degraded_engines"] == ["vf_decup"]

    broken_out = tmp_path / "broken_out"
    broken_engines = _engines(broken_out)
    broken_engines["vf_cut"] = {
        **broken_engines["vf_cut"],
        "base_timeline_path": str(broken_out / "missing_base.json"),
    }
    _report, _html, broken_json = showcase_runner._build_comparison(
        showcase_out=broken_out,
        engines=broken_engines,
        golden_model=golden,
        golden_mode="explicit_golden",
        video_name="showcase_video.mp4",
        source_duration=12.0,
    )
    broken_payload = json.loads(broken_json.read_text(encoding="utf-8"))
    assert broken_payload["ok"] is False
    assert any(
        item == "vf_cut:base_timeline_missing"
        for item in broken_payload["errors"]
    )

    empty_out = tmp_path / "empty_out"
    empty_engines = _engines(empty_out)
    for summary in empty_engines.values():
        summary["edited_duration_sec"] = 0.0
    _report, _html, empty_json = showcase_runner._build_comparison(
        showcase_out=empty_out,
        engines=empty_engines,
        golden_model=golden,
        golden_mode="explicit_golden",
        video_name="showcase_video.mp4",
        source_duration=12.0,
    )
    empty_payload = json.loads(empty_json.read_text(encoding="utf-8"))
    assert empty_payload["ok"] is False
    assert any(
        "edited_duration_sec<=0" in item
        for item in empty_payload["errors"]
    )


def test_dark_real_broll_policy_and_synthetic_only_bypass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core.recipe_spec import load_recipe_spec

    for slug in ("long_dark_full_broll", "dark_channel", "short_dark"):
        recipe = load_recipe_spec(ROOT / "recipes" / f"{slug}.md")
        assert (
            showcase_runner._showcase_recipe_requires_real_dark_broll(
                recipe
            )
            is True
        )
    regular = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    assert (
        showcase_runner._showcase_recipe_requires_real_dark_broll(regular)
        is False
    )

    captured: dict[str, Any] = {}
    monkeypatch.setattr(
        showcase_runner,
        "_generate_synthetic_only_video",
        lambda target, **_kwargs: Path(target),
    )

    def fake_run_showcase(*args: Any, **kwargs: Any) -> dict[str, Any]:
        captured["args"] = args
        captured["kwargs"] = kwargs
        return {"ok": True, "synthetic_only": True}

    monkeypatch.setattr(showcase_runner, "run_showcase", fake_run_showcase)
    result = showcase_runner.run_synthetic_only_smoke(workspace_root=ROOT)
    assert result["ok"] is True
    assert captured["kwargs"]["synthetic_only"] is True
    assert captured["kwargs"]["allow_synthetic_broll"] is True


def test_default_allow_golden_alert_is_strict_and_structural_failures_are_never_masked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "StrictGolden"
    target.mkdir()
    _install_showcase_success_mocks(
        monkeypatch,
        captured_engines=[],
        golden_fail=True,
    )
    strict_report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert strict_report["pipeline_ok"] is True
    assert strict_report["all_gates_passed"] is False
    assert strict_report["ok"] is False
    assert strict_report["ok_with_golden_alert"] is False
    assert strict_report["allow_golden_alert"] is False
    assert strict_report["composite_status"] == "PASS_COM_ALERTA_GOLDEN"

    captured: list[dict[str, Any]] = []

    def fake_structural_failure(*_args: Any, **kwargs: Any) -> dict[str, Any]:
        captured.append(dict(kwargs))
        return {
            "ok": False,
            "ok_with_golden_alert": False,
            "pipeline_ok": False,
            "all_gates_passed": False,
            "composite_status": "FAIL",
            "allow_golden_alert": bool(kwargs.get("allow_golden_alert")),
            "stage_aborted": "decup",
        }

    monkeypatch.setattr(
        showcase_runner, "run_showcase", fake_structural_failure
    )
    assert (
        showcase_runner.main(
            ["--dir", str(target), "--allow-golden-alert"]
        )
        == 1
    )
    assert captured[-1]["allow_golden_alert"] is True
