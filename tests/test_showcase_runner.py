"""Fase 6 tests: showcase dual (fixtures, Golden Set, relatório fail-closed)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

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
    "broll_video",
    "broll_image_ken_burns",
    "narrator_pip_v3",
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

    report = showcase_runner.run_showcase(
        target,
        synthetic=True,
        workspace_root=ROOT,
    )
    assert report["ok"] is True
    assert report["melt_executed"] is False
    assert report["missing_effects"] == []
    assert report["engines_validated"] == ["vf_cut", "vf_decup"]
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
