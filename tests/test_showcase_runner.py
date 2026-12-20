"""Fase 6 tests: showcase dual (fixtures, Golden Set, relatório fail-closed)."""

from __future__ import annotations

import json
import subprocess
import sys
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
    "camera_fx_zoom_in",
    "camera_fx_zoom_out",
    "camera_fx_drop_in",
    "camera_fx_drop_out",
    "camera_fx_pan_left",
    "camera_fx_pan_right",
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
        "drop_in",
        "drop_out",
        "pan_left",
        "pan_right",
    ]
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
            "edited_transcript_path": str(transcript_path),
            "audio_envelope_path": str(envelope_path),
            "kdenlive_path": str(final),
            "edited_duration_sec": 9.0,
            "clip_count": len(showcase_fixtures.PHRASES),
            "words_kept": len(normalize_words(" ".join(showcase_fixtures.PHRASES))),
            "elapsed_sec": 1.0,
            "kdenlive_valid": True,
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
        }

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
        return (
            {"derived": str(derived), "standalone": str(standalone)},
            [],
        )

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
    assert saved["missing_effects"] == []
    assert report["decup_execution_modes"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }
    assert report["execution_notes"] == {
        "vf_cut": "native",
        "vf_decup": "native",
    }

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
    assert failed["melt_executed"] is False
    assert failed["engines_validated"] == ["vf_cut"]
    assert "dual_decup" in failed["missing_effects"]
    assert Path(failed["comparison_html_path"]).is_file()
    assert any("vf_decup" in error for error in failed["errors"])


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
            "id": 23 + index,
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
        "videos": [_video(0), _video(1), _video(2)],
        "images": [_image(0), _image(1), _image(2)],
        "sfx": sfx,
        "sfx_items": list(sfx.values()),
        "music": music_items[0],
        "music_items": music_items,
        "music_beds": music_items,
    }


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
    assert len(plan.sfx) >= 4
    assert len({item.vault_asset_id for item in plan.sfx}) >= 4
    assert all(item.linked_slot_id in mograph_ids for item in plan.sfx)
    assert len(plan.music) == 2
    assert len({item.vault_asset_id for item in plan.music}) == 2
    assert plan.captions.style_rotation == list(
        showcase_fixtures.SHOWCASE_CAPTION_STYLE_ROTATION
    )
    assert plan.captions.size_rotation == list(
        showcase_fixtures.SHOWCASE_CAPTION_SIZE_ROTATION
    )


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
    assert len(clips) == 3 and len(set(clips)) == 3
    assert len(photos) == 3 and len(set(photos)) == 3
    assert len(media["sfx_files"]) == 4
    assert len(media["music_files"]) == 2
    clip_fps: set[int] = set()
    for clip_path in clips:
        probe = probe_media(Path(clip_path))
        assert (probe.width, probe.height) == (1920, 1080)
        clip_fps.add(int(probe.fps_num))
    assert {30, 60}.issubset(clip_fps)
    for photo_path in photos:
        with Image.open(photo_path) as image:
            assert image.size == (1920, 1080)
    for music_path in media["music_files"]:
        probe = probe_media(Path(music_path))
        assert probe.duration_sec >= 10.0
    fixture_result = showcase_fixtures.generate_fixtures(
        tmp_path,
        synthetic=True,
        seed_vault=True,
        workspace_root=ROOT,
    )
    vault_info = fixture_result["vault"]
    assert len(vault_info["videos"]) == 3
    assert len(vault_info["images"]) == 3
    assert set(vault_info["sfx"]) >= {"whoosh", "pop", "impact", "click"}
    assert len(vault_info["music_items"]) == 2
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
        return {"winner": "vf_cut", "engines": {}, "ok": True}, html_path, json_path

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
    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert cache_sentinel.read_text(encoding="utf-8") == "cache"
    assert len(captured) == 2
    assert all(item["auto_approve_clean"] is True for item in captured)
    assert captured[0]["pre_revised_job_state"] == job_state.resolve()
    assert captured[1]["pre_revised_job_state"] == job_state.resolve()
    kdenlive_dir = report["outputs"]["kdenlive_dir"]
    assert Path(kdenlive_dir).is_dir()
    expected_names = (
        "01_longo_vf_cut_completo_16x9",
        "02_longo_vf_decup_completo_16x9",
        "03_short_derivado_longo_9x16",
        "04_short_standalone_9x16",
    )
    for name in expected_names:
        kdenlive = Path(kdenlive_dir) / f"{name}.kdenlive"
        assert kdenlive.is_file()
        assert kdenlive.with_name(f"{kdenlive.name}.ass").is_file()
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
    assert "decup:decup_aligner_slow" in warnings
    assert "broll:broll_image_upscaled: local.png" in warnings
    assert "broll:vault_record_use_failed: timeout" in warnings
    assert "audio:dialogue_lufs_target_not_reached" in warnings
    assert "validation:incomplete_attributions: x" in warnings
    assert "shorts:face_tracking_fallback_centered" in warnings
    assert warnings.count("broll:broll_image_upscaled: local.png") == 1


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
    assert report["ok"] is True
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
    assert len(validation_calls) == 4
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
    assert "broll:broll_image_upscaled: local.png" in warnings
    assert "broll:vault_record_use_failed: timeout" in warnings
    assert "decup:decup_aligner_slow" in warnings
    outputs = report["outputs"]
    assert Path(outputs["kdenlive_dir"]).is_dir()
    assert isinstance(outputs["kdenlive_files"], dict)
    assert len(outputs["kdenlive_files"]) == 4
    assert all(Path(item).is_file() for item in outputs["kdenlive_files"].values())
    for key in ("golden_reference", "edit_plan_seed", "benchmark_html"):
        assert Path(outputs[key]).is_file(), key
    assert json.loads(
        Path(outputs["golden_reference"]).read_text(encoding="utf-8")
    ) == golden_model.model_dump(mode="json")
    assert report["golden_reference_path"] == outputs["golden_reference"]

    fail_derived["value"] = True
    failed = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert failed["pipeline_ok"] is False
    assert failed["ok"] is False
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
