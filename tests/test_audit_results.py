from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit_tool = _load_module(
    "vf_audit_results_tool",
    TOOLS / "audit_results.py",
)


def _write_json(path: Path, payload: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _build_v105_fixture(tmp_path: Path) -> Path:
    target = tmp_path / "showcase_out"
    target.mkdir(parents=True, exist_ok=True)
    missing_patch = target / "patches" / "review_patch_missing.json"
    _write_json(
        target / "showcase_report.json",
        {
            "ok": True,
            "pipeline_ok": True,
            "all_gates_passed": False,
            "composite_status": "PASS_COM_ALERTA_GOLDEN",
            "ok_with_golden_alert": True,
            "validation": {
                "vf_cut": {"ok": True},
                "vf_decup": {"ok": True},
            },
            "manual_decisions": {
                "vf_cut": {
                    "review_patch_path": str(missing_patch),
                    "review_patch_sha256": "",
                    "applied_discard_ranges": [],
                }
            },
            "golden_passed": {"vf_cut": True, "vf_decup": False},
            "golden_failure_reasons": {"vf_decup": ["lost_words=31"]},
            "golden_metrics": {
                "vf_cut": {
                    "words_lost_count": 0,
                    "residual_silences_gt_600ms": 0,
                    "max_residual_silence_ms": 500,
                    "passed": True,
                },
                "vf_decup": {
                    "words_lost_count": 31,
                    "residual_silences_gt_600ms": 2,
                    "max_residual_silence_ms": 2180,
                    "passed": False,
                    "failure_reasons": ["lost_words=31"],
                },
            },
            "missing_effects": [],
            "effects": {
                "vf_cut": {
                    "checks": {
                        "camera_fx_v1": True,
                        "broll_video": True,
                        "mograph_webm_alpha": True,
                        "captions_ass_safe_area": True,
                        "audio_dialogue_normalized": True,
                    }
                },
                "vf_decup": {
                    "checks": {
                        "camera_fx_v1": True,
                        "broll_video": True,
                        "mograph_webm_alpha": True,
                        "captions_ass_safe_area": True,
                        "audio_dialogue_normalized": True,
                    }
                },
            },
            "shorts_tracking_summary": {
                "derived": {
                    "tracking_mode": "center",
                    "segment_tracking": [
                        {
                            "segment_index": 0,
                            "frames_decoded": 0,
                            "mean_luma": 0.0,
                            "tracking_mode": "center",
                        }
                    ],
                }
            },
            "warnings": ["vf_decup:seeded_fallback_aligner_unavailable"],
            "errors": [],
        },
    )
    _write_json(
        target / "run_summary.json",
        {
            "ok": True,
            "validation_ok": False,
            "validation_errors": ["final_validation_mismatch"],
            "timings_sec": {"decup": 42.5},
            "warnings": ["vf_decup:golden_alert"],
        },
    )
    _write_json(
        target / "_dados" / "relatorios" / "final_validation_report.json",
        {
            "ok": True,
            "errors": [],
            "warnings": [],
        },
    )
    _write_json(
        target / "vf_cut" / "_dados" / "state" / "final_validation_report.json",
        {
            "ok": True,
            "errors": [],
            "warnings": [],
        },
    )
    _write_json(
        target
        / "vf_cut"
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "cut_plan.json",
        {
            "edited_duration_sec": 582.0,
            "verify_summary": {
                "verify_passed": True,
                "export_blocked": False,
            },
        },
    )
    _write_json(
        target / "vf_cut" / "_dados" / "state" / "vf_cut_edited_transcript.json",
        {
            "edited_duration_sec": 636.0,
            "sentences": [],
        },
    )
    _write_json(
        target / "vf_cut" / "_dados" / "state" / "run_metrics.json",
        {
            "stages": {"verify": {"elapsed_sec": 45.0}},
            "runs": [],
        },
    )
    _write_json(
        target
        / "shorts"
        / "_projects"
        / "short_derived_9x16"
        / "_dados"
        / "manifests"
        / "shorts.json",
        {
            "stage": "shorts",
            "meta": {
                "tracking_mode": "center",
                "segment_tracking": [
                    {
                        "segment_index": 0,
                        "frames_decoded": 0,
                        "mean_luma": 0.0,
                    }
                ],
            },
        },
    )
    _write_json(
        target / "scene_map.json",
        {
            "schema_version": 1,
            "segments": [],
            "dominant_speaker_x": 0.64,
        },
    )
    checklist = target / "vf_cut" / "review_checklist.md"
    checklist.parent.mkdir(parents=True, exist_ok=True)
    checklist.write_text(
        "# Review Checklist\n\n"
        "| clip | revisão | ação |\n"
        "| --- | --- | --- |\n"
        "| C1 | revisÃ£o | aÃ§Ã£o |\n",
        encoding="utf-8",
    )
    (target / "vf_cut" / "short.kdenlive").write_text(
        "<kdenlive></kdenlive>\n",
        encoding="utf-8",
    )
    return target


def test_audit_results_detects_all_v105_fixture_errors(tmp_path: Path) -> None:
    target = _build_v105_fixture(tmp_path)
    payload = audit_tool.audit_results(target)
    assert payload["ok"] is True
    assert payload["target_dir"] == str(target.resolve())
    assert "showcase_report.json" in payload["artifacts_scanned"]
    assert "run_summary.json" in payload["artifacts_scanned"]
    assert "vf_cut/_dados/state/run_metrics.json" in payload["artifacts_scanned"]
    assert "shorts/_projects/short_derived_9x16/_dados/manifests/shorts.json" in (
        payload["artifacts_scanned"]
    )
    summary = payload["summary"]
    assert summary["composite_status"] == "PASS_COM_ALERTA_GOLDEN"
    assert summary["blocking_errors_count"] == len(payload["blocking_errors"])
    assert summary["warnings_count"] == len(payload["problems_and_warnings"])
    assert summary["inconsistencies_count"] == len(
        payload["inconsistencies_and_frictions"]
    )
    assert summary["improvements_count"] == len(payload["improvements"])
    assert payload["improvements"]
    assert {item["priority"] for item in payload["improvements"]} <= {
        "P0",
        "P1",
        "P2",
    }

    serialized = json.dumps(payload, ensure_ascii=False)
    assert "run_summary.json:validation_ok=False" in serialized
    assert "final_validation_report.json:ok=True" in serialized
    assert "showcase_report.json:validation.vf_cut.ok=True" in serialized
    assert "review_patch_path_missing" in serialized
    assert "showcase_report.json:manual_decisions.vf_cut.review_patch_path=" in (
        serialized
    )
    assert "review_patch_missing.json" in serialized
    assert "frames_decoded=0" in serialized
    assert "shorts_tracking_mode_center" in serialized
    assert "cut_plan.json:edited_duration_sec=582.0" in serialized
    assert "vf_cut_edited_transcript.json:edited_duration_sec=636.0" in serialized
    assert "golden_alert" in serialized
    assert "golden_lost_words" in serialized
    assert "words_lost_count=31" in serialized
    assert "max_residual_silence_ms=2180" in serialized
    assert "residual_silences_gt_600ms=2" in serialized
    assert "mojibake_utf8" in serialized
    assert "review_checklist.md:line=" in serialized
    assert "slow_stage_bottleneck" in serialized
    assert "run_metrics.json:stages.verify.elapsed_sec=45.0" in serialized

    markdown_path = Path(payload["markdown_path"])
    assert markdown_path == (target / "RESULTADOS_AUDITORIA.md").resolve()
    assert markdown_path.is_file()
    markdown = markdown_path.read_text(encoding="utf-8")
    assert markdown == payload["markdown"]
    for heading in (
        "## 1. Resumo Executivo & Status",
        "## 2. Erros Bloqueantes",
        "## 3. Problemas & Avisos por MCP",
        "## 4. Inconsistências & Dificuldades Detectadas",
        "## 5. Melhorias Priorizadas (P0/P1/P2)",
    ):
        assert heading in markdown
    for mcp in (
        "vf-cut",
        "vf-decup",
        "vf-broll",
        "vf-mograph",
        "vf-captions",
        "vf-audio",
        "vf-shorts",
        "vf-vault",
        "vf-planner",
        "vf-orchestrator",
    ):
        assert f"### {mcp}" in markdown
    assert "run_summary.json:validation_ok=False" in markdown
    assert "cut_plan.json:edited_duration_sec=582.0" in markdown
    assert "\ufffd" not in markdown


def test_audit_results_corrupt_json_continues_and_records_path(
    tmp_path: Path,
) -> None:
    target = tmp_path / "corrupt_out"
    cut_plan = target / "decup_work" / "cut_plan.json"
    cut_plan.parent.mkdir(parents=True, exist_ok=True)
    cut_plan.write_text("{broken json", encoding="utf-8")
    _write_json(
        target / "run_summary.json",
        {
            "ok": False,
            "validation_ok": False,
            "validation_errors": ["boom"],
            "failed_stage": "decup",
            "error_code": "decup_failed",
        },
    )
    payload = audit_tool.audit_results(target)
    assert payload["ok"] is True
    blocking = payload["blocking_errors"]
    corrupt = [
        item for item in blocking if item["code"] == "corrupt_json_artifact"
    ]
    assert corrupt
    assert "decup_work/cut_plan.json" in corrupt[0]["reference"]
    assert "decup_work/cut_plan.json" in corrupt[0]["detail"]
    assert any(item["code"] == "run_summary_not_ok" for item in blocking)
    assert "run_summary.json" in payload["artifacts_scanned"]


def test_audit_results_missing_and_empty_directories(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "does_not_exist"
    payload = audit_tool.audit_results(missing)
    assert payload["ok"] is False
    assert payload["error_code"] == "target_dir_not_found"
    assert payload["markdown"] == ""
    assert audit_tool.main([str(missing)]) == 2

    empty = tmp_path / "empty_out"
    empty.mkdir()
    empty_payload = audit_tool.audit_results(empty)
    assert empty_payload["ok"] is True
    assert empty_payload["artifacts_scanned"] == []
    warning_codes = [
        item["code"] for item in empty_payload["problems_and_warnings"]
    ]
    assert "no_studio_artifacts_found" in warning_codes
    warning = next(
        item
        for item in empty_payload["problems_and_warnings"]
        if item["code"] == "no_studio_artifacts_found"
    )
    assert "test-showcase" in warning["detail"]
    assert Path(empty_payload["markdown_path"]).is_file()
    assert "no_studio_artifacts_found" in empty_payload["markdown"]
    capsys.readouterr()


def test_tools_cli_and_orchestrator_mcp_audit_results(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_orchestrator import cli as orchestrator_cli
    from vf_orchestrator import mcp_server

    target = _build_v105_fixture(tmp_path)
    exit_code = audit_tool.main(
        [str(target), "--format", "json", "--no-write-markdown"]
    )
    assert exit_code == 0
    cli_payload = json.loads(capsys.readouterr().out)
    assert cli_payload["ok"] is True
    assert not (target / "RESULTADOS_AUDITORIA.md").exists()

    exit_code = orchestrator_cli.main(
        ["resultados", str(target), "--format", "markdown"]
    )
    assert exit_code == 0
    markdown_output = capsys.readouterr().out
    assert "## 1. Resumo Executivo & Status" in markdown_output
    assert (target / "RESULTADOS_AUDITORIA.md").is_file()

    mcp_payload = mcp_server.studio_resultados_impl(
        str(target),
        write_markdown=False,
    )
    assert mcp_payload["ok"] is True
    assert mcp_payload["summary"]["inconsistencies_count"] >= 1
    assert "## 4. Inconsistências & Dificuldades Detectadas" in mcp_payload[
        "markdown"
    ]

    missing_code = orchestrator_cli.main(
        ["resultados", str(tmp_path / "missing_dir")]
    )
    assert missing_code == 2
    missing_payload = json.loads(capsys.readouterr().out)
    assert missing_payload["error_code"] == "target_dir_not_found"


def _xml_prop(name: str, value: object) -> str:
    return f'<property name="{name}">{value}</property>'


def _write_bad_long_kdenlive(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    guides_json = '[{"pos": 7620, "comment": "04:14 Deep.", "type": 0}]'
    xml = f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">
    {_xml_prop("resource", "/tmp/a_roll.mp4")}
    {_xml_prop("kdenlive:file_hash", "hash-v1")}
  </chain>
  <chain id="chain_v1_t1">
    {_xml_prop("resource", "/tmp/a_roll.mp4")}
    {_xml_prop("kdenlive:file_hash", "hash-v1")}
  </chain>
  <chain id="chain_broll">
    {_xml_prop("resource", "/tmp/assets/broll/clip.mp4")}
    {_xml_prop("kdenlive:file_hash", "hash-broll")}
  </chain>
  <chain id="chain_sfx_a">
    {_xml_prop("resource", "/tmp/sfx_01.wav")}
    {_xml_prop("kdenlive:file_hash", "sfx-duplicated-hash")}
  </chain>
  <chain id="chain_sfx_b">
    {_xml_prop("resource", "/tmp/sfx_09.wav")}
    {_xml_prop("kdenlive:file_hash", "sfx-duplicated-hash")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:01:59.000"/>
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000"/>
    <entry producer="chain_sfx_a" in="00:00:00.000" out="00:00:01.000"/>
    <entry producer="chain_sfx_b" in="00:00:00.000" out="00:00:01.000"/>
  </playlist>
  <playlist id="pl_v1">
    <entry producer="chain_v1_t1" in="00:00:00.000" out="00:00:03.000">
      <filter id="filter1">
        {_xml_prop("mlt_service", "qtblend")}
        {_xml_prop("rect", "00:00:00.000=0 0 1920 1080 1.000000")}
      </filter>
    </entry>
    <entry producer="chain_v1_t1" in="00:00:04.000" out="00:00:04.400"/>
    <entry producer="chain_v1_t1" in="00:00:04.500" out="00:00:08.000">
      <filter id="filter2">
        {_xml_prop("mlt_service", "qtblend")}
        {_xml_prop("rect", "00:00:04.500=0 0 1920 1080 1.000000")}
      </filter>
    </entry>
  </playlist>
  <playlist id="pl_motion_wrong">
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_v6"/>
  <tractor id="tractor_v1">
    {_xml_prop("kdenlive:track_name", "V1 Principal")}
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="tractor_motion">
    {_xml_prop("kdenlive:track_name", "V3 Motion")}
    <track producer="pl_motion_wrong"/>
  </tractor>
  <tractor id="tractor_v6">
    {_xml_prop("kdenlive:track_name", "V6")}
    <track producer="pl_v6"/>
  </tractor>
  <tractor id="sequence_main">
    {_xml_prop("kdenlive:producer_type", "17")}
    {_xml_prop("kdenlive:maxduration", "3600")}
    {_xml_prop("kdenlive:duration", "00:02:00.000")}
    {_xml_prop("kdenlive:sequenceproperties.guides", guides_json)}
    <track producer="tractor_v1"/>
    <track producer="tractor_motion"/>
    <track producer="tractor_v6"/>
  </tractor>
</mlt>
"""
    path.write_text(xml, encoding="utf-8")
    return path


def _write_short_kdenlive(
    path: Path,
    *,
    source_in: str,
    source_out: str,
    maxduration_frames: int,
    split_broken: bool = False,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rect = (
        "-648 -207 2376 1336 1.000000"
        if split_broken
        else "0 0 1080 1920 1.000000"
    )
    crop_filter = ""
    if not split_broken:
        crop_filter = f"""
      <filter id="crop1">
        {_xml_prop("mlt_service", "avfilter.crop")}
        {_xml_prop("kdenlive_id", "avfilter.crop")}
        {_xml_prop("av.w", "1080")}
        {_xml_prop("av.h", "1920")}
        {_xml_prop("av.x", "0")}
        {_xml_prop("av.y", "0")}
      </filter>"""
    xml = f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1080" height="1920"/>
  <chain id="chain_v1">
    {_xml_prop("resource", "/tmp/long_source.mp4")}
    {_xml_prop("kdenlive:file_hash", "hash-short-source")}
  </chain>
  <chain id="chain_v1_t1">
    {_xml_prop("resource", "/tmp/long_source.mp4")}
    {_xml_prop("kdenlive:file_hash", "hash-short-source")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:01:00.000"/>
  </playlist>
  <playlist id="pl_v1">
    <entry producer="chain_v1_t1" in="{source_in}" out="{source_out}">
      <filter id="transform1">
        {_xml_prop("mlt_service", "qtblend")}
        {_xml_prop("rect", f"00:00:00.000={rect}")}
      </filter>{crop_filter}
    </entry>
  </playlist>
  <tractor id="tractor_v1">
    {_xml_prop("kdenlive:track_name", "V1 Principal")}
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="sequence_short">
    {_xml_prop("kdenlive:producer_type", "17")}
    {_xml_prop("kdenlive:maxduration", str(maxduration_frames))}
    <track producer="tractor_v1"/>
  </tractor>
</mlt>
"""
    path.write_text(xml, encoding="utf-8")
    return path


def test_audit_kdenlive_xml_detects_v105_defects_with_exact_references(
    tmp_path: Path,
) -> None:
    from vf_core.results_audit import audit_kdenlive_xml

    target = tmp_path / "showcase_out"
    long_xml = _write_bad_long_kdenlive(target / "long_v105.kdenlive")
    short_dir = target / "shorts"
    short_01 = _write_short_kdenlive(
        short_dir / "short_01_full_face.kdenlive",
        source_in="00:00:54.000",
        source_out="00:01:57.000",
        maxduration_frames=1890,
    )
    short_02 = _write_short_kdenlive(
        short_dir / "short_02_split_screen.kdenlive",
        source_in="00:00:54.000",
        source_out="00:01:57.000",
        maxduration_frames=1890,
    )
    short_03 = _write_short_kdenlive(
        short_dir / "short_03_screen_speaker_split.kdenlive",
        source_in="00:02:00.000",
        source_out="00:02:30.000",
        maxduration_frames=900,
        split_broken=True,
    )
    findings = audit_kdenlive_xml(long_xml)
    codes = {item["code"] for item in findings}
    assert {
        "track_name_mismatch",
        "long_visual_drought",
        "camera_fx_flash_gap",
        "duplicate_bin_file_hash",
        "truncated_chapter_guide",
    } <= codes
    serialized = json.dumps(findings, ensure_ascii=False)
    assert str(long_xml) in serialized
    assert "tractor_motion" in serialized
    assert "V3 Motion" in serialized
    assert "V6" in serialized
    assert "sequence_main" in serialized
    assert "04:14 Deep." in serialized
    assert "sfx-duplicated-hash" in serialized
    assert "track_name_mismatch" in serialized
    assert "long_visual_drought" in serialized
    assert "camera_fx_flash_gap" in serialized
    assert "duplicate_bin_file_hash" in serialized
    assert "truncated_chapter_guide" in serialized

    split_findings = audit_kdenlive_xml(short_03)
    split_codes = {item["code"] for item in split_findings}
    assert "split_screen_missing_crop" in split_codes
    split_serialized = json.dumps(split_findings, ensure_ascii=False)
    assert str(short_03) in split_serialized
    assert "avfilter.crop" in split_serialized

    duplicate_findings = audit_kdenlive_xml(
        short_01,
        peer_paths=[short_01, short_02, short_03],
    )
    duplicate_codes = {item["code"] for item in duplicate_findings}
    assert "short_duplicate_source_window" in duplicate_codes
    duplicate_serialized = json.dumps(
        duplicate_findings,
        ensure_ascii=False,
    )
    assert "short_01_full_face.kdenlive" in duplicate_serialized
    assert "short_02_split_screen.kdenlive" in duplicate_serialized
    assert "00:00:54.000" in duplicate_serialized
    assert "00:01:57.000" in duplicate_serialized

    payload = audit_tool.audit_results(target, write_markdown=False)
    assert payload["ok"] is True
    all_codes = {
        item["code"] for item in payload["problems_and_warnings"]
    } | {item["category"] for item in payload["inconsistencies_and_frictions"]}
    assert {
        "track_name_mismatch",
        "long_visual_drought",
        "camera_fx_flash_gap",
        "duplicate_bin_file_hash",
        "short_duplicate_source_window",
        "split_screen_missing_crop",
        "truncated_chapter_guide",
    } <= all_codes
    payload_serialized = json.dumps(payload, ensure_ascii=False)
    assert "short_03_screen_speaker_split.kdenlive" in payload_serialized
    assert "04:14 Deep." in payload_serialized
    assert payload["improvements"]
    assert any(
        item["mcp"] == "vf-shorts" and "exclude_windows" in item["recommendation"]
        for item in payload["improvements"]
    )


def test_audit_kdenlive_xml_malformed_records_error_without_abort(
    tmp_path: Path,
) -> None:
    from vf_core.results_audit import audit_kdenlive_xml

    target = tmp_path / "broken_xml"
    target.mkdir()
    broken = target / "broken.kdenlive"
    broken.write_text("<mlt><broken", encoding="utf-8")
    findings = audit_kdenlive_xml(broken)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["code"] == "invalid_kdenlive_xml"
    assert str(broken) in finding["reference"]
    assert findings["error_code"] == "invalid_kdenlive_xml"
    assert findings["ok"] is False
    payload = audit_tool.audit_results(target, write_markdown=False)
    assert payload["ok"] is True
    blocking = [
        item
        for item in payload["blocking_errors"]
        if item["code"] == "invalid_kdenlive_xml"
    ]
    assert blocking
    assert "broken.kdenlive" in blocking[0]["reference"]
    assert "invalid_kdenlive_xml" in json.dumps(payload, ensure_ascii=False)


def test_audit_results_editorial_checks_negative_polarity(tmp_path: Path) -> None:
    target = tmp_path / "editorial_out"
    report = _write_json(
        target / "final_validation_report.json",
        {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_double_crop_detected": False,
                "short_letterbox_crop_detected": False,
                "motion_alpha_ok": True,
            },
        },
    )
    clean = audit_tool.audit_results(target, write_markdown=False)
    assert all(
        item["code"] != "editorial_check_failed"
        for item in clean["problems_and_warnings"]
    )

    _write_json(
        report,
        {
            "ok": True,
            "errors": [],
            "warnings": [],
            "editorial_checks": {
                "short_double_crop_detected": True,
                "short_letterbox_crop_detected": False,
                "motion_alpha_ok": False,
            },
        },
    )
    broken = audit_tool.audit_results(target, write_markdown=False)
    editorial_warnings = [
        item
        for item in broken["problems_and_warnings"]
        if item["code"] == "editorial_check_failed"
    ]
    assert len(editorial_warnings) == 2
    serialized = json.dumps(broken, ensure_ascii=False)
    assert (
        "final_validation_report.json:"
        "editorial_checks.short_double_crop_detected=True"
    ) in serialized
    assert (
        "final_validation_report.json:"
        "editorial_checks.motion_alpha_ok=False"
    ) in serialized
    assert "short_letterbox_crop_detected" not in serialized


def test_audit_results_dedupes_short_copies_but_flags_distinct_shorts(
    tmp_path: Path,
) -> None:
    target = tmp_path / "shorts_out"
    short_01_copy = _write_short_kdenlive(
        target / "kdenlive" / "05_short_01_full_face_9x16.kdenlive",
        source_in="00:00:54.000",
        source_out="00:01:57.000",
        maxduration_frames=1890,
    )
    _write_short_kdenlive(
        target / "short_01" / "short_01.kdenlive",
        source_in="00:00:54.000",
        source_out="00:01:57.000",
        maxduration_frames=1890,
    )
    stage_copy = _write_short_kdenlive(
        target
        / "short_01"
        / "_dados"
        / "intermediarios"
        / "stages"
        / "short_01_audio.kdenlive",
        source_in="00:00:54.000",
        source_out="00:01:57.000",
        maxduration_frames=1890,
    )
    assert short_01_copy.is_file()

    same_short = audit_tool.audit_results(target, write_markdown=False)
    same_codes = {
        item["code"] for item in same_short["problems_and_warnings"]
    } | {
        item["category"]
        for item in same_short["inconsistencies_and_frictions"]
    }
    assert "short_duplicate_source_window" not in same_codes
    assert "short_01_audio.kdenlive" not in json.dumps(
        same_short,
        ensure_ascii=False,
    )
    assert str(stage_copy.relative_to(target)) not in same_short[
        "artifacts_scanned"
    ]

    _write_short_kdenlive(
        target / "short_02" / "short_02.kdenlive",
        source_in="00:00:54.000",
        source_out="00:01:57.000",
        maxduration_frames=1890,
    )
    distinct = audit_tool.audit_results(target, write_markdown=False)
    distinct_warnings = [
        item
        for item in distinct["problems_and_warnings"]
        if item["code"] == "short_duplicate_source_window"
    ]
    assert distinct_warnings
    assert any(
        "short_02.kdenlive" in item["detail"]
        for item in distinct_warnings
    )
    assert "short_01_audio.kdenlive" not in json.dumps(
        distinct,
        ensure_ascii=False,
    )


def test_audit_results_ignores_stage_kdenlive_snapshots(tmp_path: Path) -> None:
    target = tmp_path / "stages_out"
    final_long = _write_bad_long_kdenlive(target / "long_final.kdenlive")
    snapshot_dir = (
        target
        / "long_project"
        / "_dados"
        / "intermediarios"
        / "stages"
    )
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    (snapshot_dir / "long_audio.kdenlive").write_text(
        final_long.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "long_project/_dados/intermediarios/stages/long_audio.kdenlive" not in (
        serialized
    )
    assert "long_audio.kdenlive" not in serialized
    track_mismatch = [
        item
        for item in payload["problems_and_warnings"]
        if item["code"] == "track_name_mismatch"
    ]
    assert track_mismatch
    assert all(
        "long_final.kdenlive" in item["detail"]
        for item in track_mismatch
    )


def test_audit_kdenlive_facepip_is_pip_not_broll(tmp_path: Path) -> None:
    from vf_core.results_audit import audit_kdenlive_xml

    path = tmp_path / "facepip.kdenlive"
    xml = f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1080" height="1920"/>
  <chain id="chain_facepip">
    {_xml_prop("resource", "/tmp/assets/broll/facepip_1.mkv")}
    {_xml_prop("kdenlive:file_hash", "hash-facepip")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_facepip" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_motion">
    <entry producer="chain_facepip" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_pip">
    <entry producer="chain_facepip" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <tractor id="tractor_motion">
    {_xml_prop("kdenlive:track_name", "V3 Motion")}
    <track producer="pl_motion"/>
  </tractor>
  <tractor id="tractor_pip">
    {_xml_prop("kdenlive:track_name", "V4 PiP")}
    <track producer="pl_pip"/>
  </tractor>
  <tractor id="sequence_main">
    {_xml_prop("kdenlive:producer_type", "17")}
    {_xml_prop("kdenlive:maxduration", "120")}
    <track producer="tractor_motion"/>
    <track producer="tractor_pip"/>
  </tractor>
</mlt>
"""
    path.write_text(xml, encoding="utf-8")
    findings = audit_kdenlive_xml(path)
    mismatches = [
        item for item in findings if item["code"] == "track_name_mismatch"
    ]
    assert len(mismatches) == 1
    assert "tractor_motion" in mismatches[0]["references"][0]
    assert "PiP em vez de Motion" in mismatches[0]["detail"]
    assert "tractor_pip" not in mismatches[0]["detail"]


def test_audit_results_excludes_internal_cache_directories(
    tmp_path: Path,
) -> None:
    target = tmp_path / "cache_out"
    _write_json(target / "_decup_cache" / "slot" / "cut_plan.json", {"verify_passed": False})
    _write_json(target / "_vf_cache" / "state" / "run_summary.json", {"ok": False})
    _write_json(target / "_cache" / "probe" / "run_summary.json", {"ok": False})
    _write_json(target / "probe_cache" / "probe_001.json", {"ok": False})
    _write_json(target / "run_summary.json", {"ok": True})
    payload = audit_tool.audit_results(target, write_markdown=False)
    scanned = payload["artifacts_scanned"]
    assert "run_summary.json" in scanned
    assert not any("_decup_cache" in item for item in scanned)
    assert not any("_vf_cache" in item for item in scanned)
    assert not any("_cache" in item for item in scanned)
    assert not any("probe_cache" in item for item in scanned)
    assert not any(
        item.get("code") == "verify_passed_false"
        for item in payload["blocking_errors"]
    )


def test_audit_results_dedupes_identical_kdenlive_and_final_reports_once(
    tmp_path: Path,
) -> None:
    target = tmp_path / "dedupe_out"
    canonical = _write_bad_long_kdenlive(
        target / "kdenlive" / "long_final.kdenlive"
    )
    duplicate = target / "subpasta" / "long_final_copy.kdenlive"
    duplicate.parent.mkdir(parents=True, exist_ok=True)
    duplicate.write_bytes(canonical.read_bytes())
    _write_json(
        target / "final_validation_report.json",
        {"ok": False, "errors": ["boom"], "warnings": []},
    )
    _write_json(
        target / "copia" / "final_validation_report.json",
        {"ok": False, "errors": ["boom"], "warnings": []},
    )
    first = audit_tool.audit_results(target, write_markdown=False)
    assert "kdenlive/long_final.kdenlive" in first["artifacts_scanned"]
    assert "subpasta/long_final_copy.kdenlive" not in first["artifacts_scanned"]
    assert "final_validation_report.json" in first["artifacts_scanned"]
    assert "copia/final_validation_report.json" not in first["artifacts_scanned"]
    track_warnings = [
        item
        for item in first["problems_and_warnings"]
        if item.get("code") == "track_name_mismatch"
    ]
    assert track_warnings
    assert all(
        "kdenlive/long_final.kdenlive" in item["detail"]
        for item in track_warnings
    )
    track_inconsistencies = [
        item
        for item in first["inconsistencies_and_frictions"]
        if item.get("category") == "track_name_mismatch"
    ]
    assert len(track_inconsistencies) == len(track_warnings)
    twin_refs = [
        str(ref)
        for item in track_inconsistencies
        for ref in item.get("references", [])
        if "subpasta/long_final_copy.kdenlive" in str(ref)
    ]
    assert twin_refs
    assert all(
        any(
            "kdenlive/long_final.kdenlive" in str(ref)
            for ref in item.get("references", [])
        )
        for item in track_inconsistencies
        if any(
            "subpasta/long_final_copy.kdenlive" in str(ref)
            for ref in item.get("references", [])
        )
    )
    assert all(
        "long_final_copy.kdenlive" not in item["detail"]
        for item in track_warnings
    )
    final_blocking = [
        item
        for item in first["blocking_errors"]
        if item.get("code") == "final_validation_failed"
    ]
    assert len(final_blocking) == 1
    assert final_blocking[0]["reference"] == "final_validation_report.json:ok=False"

    _write_json(
        target / "outra_copia" / "final_validation_report.json",
        {"ok": False, "errors": ["outro_erro"], "warnings": []},
    )
    distinct = audit_tool.audit_results(target, write_markdown=False)
    final_blocking = [
        item
        for item in distinct["blocking_errors"]
        if item.get("code") == "final_validation_failed"
    ]
    assert len(final_blocking) == 2
    assert any("outro_erro" in item["detail"] for item in final_blocking)


def test_audit_results_keeps_divergent_kdenlive_copies_separate(
    tmp_path: Path,
) -> None:
    target = tmp_path / "divergent_out"
    published = _write_bad_long_kdenlive(
        target / "kdenlive" / "long_final.kdenlive"
    )
    divergent = _write_bad_long_kdenlive(
        target / "vf_cut" / "video_vf_cut_final.kdenlive"
    )
    divergent.write_text(
        divergent.read_text(encoding="utf-8").replace(
            "/tmp/a_roll.mp4",
            "/tmp/outra_roll.mp4",
        ),
        encoding="utf-8",
    )
    assert published.read_bytes() != divergent.read_bytes()
    payload = audit_tool.audit_results(target, write_markdown=False)
    scanned = payload["artifacts_scanned"]
    assert "kdenlive/long_final.kdenlive" in scanned
    assert "vf_cut/video_vf_cut_final.kdenlive" in scanned
    warnings = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "track_name_mismatch"
    ]
    assert any(
        "kdenlive/long_final.kdenlive" in item["detail"]
        for item in warnings
    )
    assert any(
        "vf_cut/video_vf_cut_final.kdenlive" in item["detail"]
        for item in warnings
    )


def test_audit_results_uses_separate_budgets_for_aggregate_stages(
    tmp_path: Path,
) -> None:
    target = tmp_path / "aggregate_timing_out"
    _write_json(
        target / "showcase_report.json",
        {
            "ok": True,
            "errors": [],
            "warnings": [],
            "timings": {
                "engine_vf_cut": 119.0,
                "engine_vf_decup": 121.0,
                "style_projects": 60.0,
                "shorts": 61.0,
                "audio": 31.0,
            },
        },
    )
    _write_json(
        target / "run_summary.json",
        {"ok": True, "timings_sec": {"audio": 45.0}},
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    bottlenecks = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "slow_stage_bottleneck"
    ]
    details = [str(item.get("detail")) for item in bottlenecks]
    assert any(
        "engine_vf_decup" in detail
        and ">120s" in detail
        and "121.000s" in detail
        for detail in details
    )
    assert any(
        "shorts" in detail and ">60s" in detail and "61.000s" in detail
        for detail in details
    )
    assert any(
        "audio" in detail and ">30s" in detail and "31.000s" in detail
        for detail in details
    )
    assert any(
        "audio" in detail and ">30s" in detail and "45.000s" in detail
        for detail in details
    )
    assert not any("engine_vf_cut" in detail for detail in details)
    assert not any("style_projects" in detail for detail in details)


def test_audit_results_aggregates_tracking_findings_per_short(
    tmp_path: Path,
) -> None:
    target = tmp_path / "shorts_tracking_out"
    segments = [
        {
            "segment_index": index,
            "frames_decoded": 0,
            "mean_luma": 0.0,
            "tracking_mode": "center",
        }
        for index in range(7)
    ]
    manifest_path = (
        target
        / "shorts"
        / "_projects"
        / "short_derived_9x16"
        / "_dados"
        / "manifests"
        / "shorts.json"
    )
    _write_json(
        manifest_path,
        {
            "stage": "shorts",
            "meta": {
                "tracking_mode": "center",
                "segment_tracking": segments,
            },
        },
    )
    _write_json(
        target / "shorts" / "shorts_meta.json",
        {
            "effects": {
                "derived": {
                    "tracking_mode": "center",
                    "segment_tracking": segments,
                }
            },
            "warnings": [],
            "errors": [],
        },
    )
    _write_json(
        target / "showcase_report.json",
        {
            "ok": True,
            "pipeline_ok": True,
            "all_gates_passed": True,
            "shorts_tracking_summary": {
                "derived": {
                    "tracking_mode": "center",
                    "segment_tracking": segments,
                }
            },
            "warnings": [],
            "errors": [],
        },
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    frames = [
        item
        for item in payload["inconsistencies_and_frictions"]
        if item.get("category") == "shorts_frames_decoded_zero"
    ]
    assert len(frames) == 1
    detail = frames[0]["detail"]
    assert "frames_decoded=0" in detail
    assert "short_derived_9x16" in detail
    assert "7 segmento(s)" in detail
    assert "segments=[0..6]" in detail
    references = frames[0]["references"]
    assert references
    assert (
        "shorts/_projects/short_derived_9x16/_dados/manifests/shorts.json"
        in references[0]
    )
    mode_items = [
        item
        for item in payload["inconsistencies_and_frictions"]
        if item.get("category") == "shorts_tracking_mode_center"
    ]
    assert len(mode_items) == 1
    assert "tracking_mode=center" in mode_items[0]["detail"]


def test_audit_results_final_validation_ok_false_empty_errors_has_detail(
    tmp_path: Path,
) -> None:
    target = tmp_path / "validation_empty_errors"
    _write_json(
        target / "final_validation_report.json",
        {"ok": False, "errors": [], "warnings": []},
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    blocking = [
        item
        for item in payload["blocking_errors"]
        if item.get("code") == "final_validation_failed"
    ]
    assert len(blocking) == 1
    assert blocking[0]["detail"] == (
        "ok=False sem errors explícitos (ver warnings/editorial_checks)"
    )
    assert all(str(item.get("detail") or "").strip() for item in payload["blocking_errors"])


def test_audit_results_covers_captions_planner_vault_and_progress(
    tmp_path: Path,
) -> None:
    target = tmp_path / "phase4_out"
    _write_json(
        target / "captions" / "captions_plan.json",
        {"caption_mode": "smart", "dialogue_count": 0},
    )
    _write_json(
        target / "captions_off" / "captions_plan.json",
        {"caption_mode": "off", "dialogue_count": 0},
    )
    project = target / "vf_cut"
    kdenlive = project / "final.kdenlive"
    kdenlive.parent.mkdir(parents=True, exist_ok=True)
    kdenlive.write_text("<mlt/>\n", encoding="utf-8")
    _write_json(
        project / "_dados" / "state" / "job_state.json",
        {"manifests": {"captions": "captions_manifest.json"}},
    )
    ok_project = target / "ok_project"
    ok_kdenlive = ok_project / "ok.kdenlive"
    ok_kdenlive.parent.mkdir(parents=True, exist_ok=True)
    ok_kdenlive.write_text("<mlt/>\n", encoding="utf-8")
    (ok_project / "ok.kdenlive.ass").write_text(
        "[Events]\nDialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,ok\n",
        encoding="utf-8",
    )
    _write_json(
        ok_project / "job_state.json",
        {"manifests": {"captions": "captions_manifest.json"}},
    )
    empty_project = target / "no_captions_project"
    empty_kdenlive = empty_project / "clean.kdenlive"
    empty_kdenlive.parent.mkdir(parents=True, exist_ok=True)
    empty_kdenlive.write_text("<mlt/>\n", encoding="utf-8")
    _write_json(empty_project / "job_state.json", {"manifests": {}})

    _write_json(
        target / "planner" / "edit_plan.json",
        {"segments": [], "blocks": [], "actions": []},
    )
    _write_json(
        target / "planner_fallback" / "edit_plan.json",
        {
            "segments": [{"id": 1}],
            "fallback_used": True,
            "source": "deterministic_seed",
        },
    )
    _write_json(
        target / "planner_seed" / "edit_plan.json",
        {"segments": [{"id": 1}], "source": "deterministic_seed"},
    )
    _write_json(
        target / "vault" / "vault_enum.json",
        {
            "tags_by_type": {"video": [], "image": []},
            "audio_ids": {"sfx": [], "music": []},
        },
    )
    _write_json(
        target / "vault_full" / "vault_enum.json",
        {
            "tags_by_type": {"video": ["tema:tech"]},
            "audio_ids": {"sfx": ["1:Pop"]},
        },
    )
    _write_json(
        target / "state" / "progress_render.json",
        {"status": "running", "percent": 100},
    )
    _write_json(
        target / "state" / "progress_done.json",
        {"status": "done", "percent": 50},
    )
    _write_json(
        target / "state" / "progress_error.json",
        {"status": "error", "percent": 40},
    )
    _write_json(
        target / "state" / "progress_failed.json",
        {"status": "failed", "percent": 10},
    )
    corrupt_progress = target / "state" / "progress_corrupt.json"
    corrupt_progress.write_text("{broken", encoding="utf-8")

    payload = audit_tool.audit_results(target, write_markdown=False)
    warnings = payload["problems_and_warnings"]
    blocking = payload["blocking_errors"]

    def _by_code(code: str) -> list[dict[str, object]]:
        return [item for item in warnings if item.get("code") == code]

    captions_empty = _by_code("captions_empty_dialogues")
    assert len(captions_empty) == 1
    assert captions_empty[0]["mcp"] == "vf-captions"
    assert "captions/captions_plan.json" in str(
        captions_empty[0]["reference"]
    )
    assert "captions_off" not in json.dumps(
        captions_empty,
        ensure_ascii=False,
    )
    sidecar = _by_code("captions_sidecar_missing")
    assert len(sidecar) == 1
    assert sidecar[0]["mcp"] == "vf-captions"
    assert "vf_cut/final.kdenlive" in str(sidecar[0]["reference"])
    assert "final.kdenlive.ass" in str(sidecar[0]["reference"])
    assert "ok_project" not in json.dumps(sidecar, ensure_ascii=False)
    assert "no_captions_project" not in json.dumps(sidecar, ensure_ascii=False)

    empty_plan = _by_code("planner_empty_edit_plan")
    assert len(empty_plan) == 1
    assert empty_plan[0]["mcp"] == "vf-planner"
    assert "planner/edit_plan.json" in str(empty_plan[0]["reference"])
    fallback = _by_code("planner_fallback_used")
    assert len(fallback) == 2
    assert all(item["severity"] == "info" for item in fallback)
    assert all(item["mcp"] == "vf-planner" for item in fallback)
    assert "deterministic_seed" in json.dumps(fallback, ensure_ascii=False)

    vault_empty = _by_code("vault_catalog_empty")
    assert len(vault_empty) == 1
    assert vault_empty[0]["severity"] == "info"
    assert vault_empty[0]["mcp"] == "vf-vault"
    assert "vault/vault_enum.json" in str(vault_empty[0]["reference"])
    assert "fallback externo" in str(vault_empty[0]["detail"])
    assert "vault_full" not in json.dumps(vault_empty, ensure_ascii=False)

    scanned = payload["artifacts_scanned"]
    assert "state/progress_render.json" not in scanned
    assert "state/progress_done.json" not in scanned
    assert "state/progress_error.json" in scanned
    assert "state/progress_failed.json" in scanned
    assert "state/progress_corrupt.json" in scanned
    failed_progress = _by_code("progress_failed")
    assert len(failed_progress) == 2
    assert {str(item["reference"]) for item in failed_progress} == {
        "state/progress_error.json:status=error",
        "state/progress_failed.json:status=failed",
    }
    corrupt = [
        item
        for item in blocking
        if item.get("code") == "corrupt_json_artifact"
        and "progress_corrupt.json" in str(item.get("reference"))
    ]
    assert len(corrupt) == 1


def test_audit_results_flags_repetition_gate_false_in_cut_plan(
    tmp_path: Path,
) -> None:
    target = tmp_path / "repetition_gate_out"
    cut_plan = _write_json(
        target / "vf_cut" / "_dados" / "intermediarios" / "decup_work" / "cut_plan.json",
        {
            "edited_duration_sec": 10.0,
            "repetition_gate_passed": False,
            "verify_passed": True,
        },
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    blocking = [
        item
        for item in payload["blocking_errors"]
        if item.get("code") == "repetition_gate_failed"
    ]
    assert len(blocking) == 1
    assert "repetition_gate_passed=False" in blocking[0]["reference"]
    assert "cut_plan.json" in blocking[0]["reference"]

    _write_json(
        cut_plan,
        {
            "edited_duration_sec": 10.0,
            "verify_passed": True,
        },
    )
    legacy = audit_tool.audit_results(target, write_markdown=False)
    assert not any(
        item.get("code") == "repetition_gate_failed"
        for item in legacy["blocking_errors"]
    )


def test_audit_kdenlive_xml_detects_qimage_cluster_and_camera_noop(
    tmp_path: Path,
) -> None:
    from vf_core.results_audit import audit_kdenlive_xml

    qimage_path = tmp_path / "qimage_duplicate.kdenlive"
    qimage_path.write_text(
        """<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <producer id="qimage_a" mlt_service="qimage">
    <property name="resource">/tmp/photo_a.png</property>
    <property name="kdenlive:file_hash">qimage-hash-same</property>
  </producer>
  <producer id="qimage_b" mlt_service="qimage">
    <property name="resource">/tmp/photo_b.png</property>
    <property name="kdenlive:file_hash">qimage-hash-same</property>
  </producer>
  <playlist id="main_bin">
    <entry producer="qimage_a" in="00:00:00.000" out="00:00:01.000"/>
    <entry producer="qimage_b" in="00:00:00.000" out="00:00:01.000"/>
  </playlist>
  <playlist id="pl_empty"/>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">90</property>
    <track producer="pl_empty"/>
  </tractor>
</mlt>
""",
        encoding="utf-8",
    )
    qimage_findings = audit_kdenlive_xml(qimage_path)
    qimage_duplicates = [
        item
        for item in qimage_findings
        if item["code"] == "duplicate_bin_file_hash"
    ]
    assert len(qimage_duplicates) == 1
    assert qimage_duplicates[0]["mcp"] == "vf-broll"
    qimage_serialized = json.dumps(qimage_findings, ensure_ascii=False)
    assert "qimage_a" in qimage_serialized
    assert "qimage_b" in qimage_serialized
    assert "qimage-hash-same" in qimage_serialized
    assert "producer=" in qimage_serialized

    cluster_path = tmp_path / "mograph_cluster.kdenlive"
    entries_xml = "\n".join(
        '<entry producer="chain_motion" in="00:00:00.000" out="00:00:04.000"/>'
        for _ in range(4)
    )
    cluster_path.write_text(
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_motion">
    <property name="resource">/tmp/motion.webm</property>
    <property name="kdenlive:file_hash">motion-hash</property>
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_motion" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_motion">
    {entries_xml}
  </playlist>
  <tractor id="tractor_motion">
    <property name="kdenlive:track_name">V3 Motion</property>
    <track producer="pl_motion"/>
  </tractor>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">9000</property>
    <track producer="tractor_motion"/>
  </tractor>
</mlt>
""",
        encoding="utf-8",
    )
    cluster_findings = audit_kdenlive_xml(cluster_path)
    clustered = [
        item
        for item in cluster_findings
        if item["code"] == "mograph_timeline_clustered"
    ]
    assert len(clustered) == 1
    assert clustered[0]["mcp"] == "vf-mograph"
    assert "V3 Motion" in clustered[0]["detail"]
    assert "before_30pct=4" in clustered[0]["reference"]
    assert "last_40pct=0" in clustered[0]["reference"]

    short_cluster_path = tmp_path / "mograph_short.kdenlive"
    short_cluster_path.write_text(
        cluster_path.read_text(encoding="utf-8").replace(
            '<property name="kdenlive:maxduration">9000</property>',
            '<property name="kdenlive:maxduration">1350</property>',
        ),
        encoding="utf-8",
    )
    assert "mograph_timeline_clustered" not in {
        item["code"] for item in audit_kdenlive_xml(short_cluster_path)
    }

    def _v1_xml(rect_value: str) -> str:
        return f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">
    <property name="resource">/tmp/source.mp4</property>
    <property name="kdenlive:file_hash">source-hash</property>
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_v1">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:02.000">
      <filter id="filter104">
        <property name="mlt_service">qtblend</property>
        <property name="kdenlive_id">qtblend</property>
        <property name="rect">{rect_value}</property>
        <property name="rotation">00:00:00.000=0;00:00:01.000=0</property>
      </filter>
    </entry>
  </playlist>
  <tractor id="tractor_v1">
    <property name="kdenlive:track_name">V1 Principal</property>
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">90</property>
    <track producer="tractor_v1"/>
  </tractor>
</mlt>
"""

    noop_path = tmp_path / "camera_fx_noop.kdenlive"
    noop_path.write_text(
        _v1_xml(
            "00:00:00.000=0 0 1920 1080 1.000000;"
            "00:00:01.000=0 0 1920 1080 1.000000"
        ),
        encoding="utf-8",
    )
    noop_findings = audit_kdenlive_xml(noop_path)
    noop = [
        item
        for item in noop_findings
        if item["code"] == "camera_fx_noop_filter"
    ]
    assert len(noop) == 1
    assert noop[0]["mcp"] == "vf-mograph"
    assert "filter104" in noop[0]["reference"]
    assert "qtblend" in noop[0]["detail"]

    non_identity_path = tmp_path / "camera_fx_non_identity.kdenlive"
    non_identity_path.write_text(
        _v1_xml(
            "00:00:00.000=-1166 0 3413 1920 1.000000;"
            "00:00:01.000=-1166 0 3413 1920 1.000000"
        ),
        encoding="utf-8",
    )
    assert "camera_fx_noop_filter" not in {
        item["code"] for item in audit_kdenlive_xml(non_identity_path)
    }


def _minimal_kdenlive(
    *,
    width: int,
    height: int,
    maxduration: int,
    body: str,
    guides: list[dict[str, object]] | None = None,
) -> str:
    guides_json = json.dumps(guides or [], ensure_ascii=False)
    return f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="{width}" height="{height}"/>
  <playlist id="main_bin"/>
  <playlist id="pl_empty"/>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">{maxduration}</property>
    <property name="kdenlive:sequenceproperties.guides">{guides_json}</property>
    {body}
  </tractor>
</mlt>
"""


def test_audit_kdenlive_xml_new_blocking_and_warning_checks(
    tmp_path: Path,
) -> None:
    from vf_core.results_audit import audit_kdenlive_xml

    bad_orientation = tmp_path / "showcase_out" / "long_16x9.kdenlive"
    bad_orientation.parent.mkdir(parents=True)
    bad_orientation.write_text(
        _minimal_kdenlive(width=1080, height=1920, maxduration=2700, body=""),
        encoding="utf-8",
    )
    orientation_findings = audit_kdenlive_xml(bad_orientation)
    orientation = [
        item for item in orientation_findings
        if item["code"] == "orientation_mismatch"
    ]
    assert len(orientation) == 1
    assert orientation[0]["severity"] == "error"
    assert orientation_findings["ok"] is False

    bad_safe_area = tmp_path / "video_final.kdenlive"
    bad_safe_area.write_text(
        _minimal_kdenlive(
            width=1920,
            height=1080,
            maxduration=2700,
            body="",
            guides=[
                {
                    "pos": 0,
                    "comment": "safe_area portrait_9_16 180/480/60/160",
                    "type": 4,
                }
            ],
        ),
        encoding="utf-8",
    )
    safe_findings = audit_kdenlive_xml(bad_safe_area)
    assert "orientation_mismatch" in {item["code"] for item in safe_findings}

    good_safe_area = tmp_path / "video_ok.kdenlive"
    good_safe_area.write_text(
        _minimal_kdenlive(
            width=1920,
            height=1080,
            maxduration=2700,
            body="",
            guides=[
                {
                    "pos": 0,
                    "comment": "safe_area landscape_16_9 54/54/96/96",
                    "type": 4,
                }
            ],
        ),
        encoding="utf-8",
    )
    assert "orientation_mismatch" not in {
        item["code"] for item in audit_kdenlive_xml(good_safe_area)
    }

    exceeds = tmp_path / "qimage_exceeds.kdenlive"
    exceeds.write_text(
        """<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <producer id="qimage1" mlt_service="qimage" out="00:00:03.633">
    <property name="resource">/tmp/photo.png</property>
    <property name="kdenlive:file_hash">photo-hash</property>
  </producer>
  <playlist id="main_bin">
    <entry producer="qimage1" in="00:00:00.000" out="00:00:05.083"/>
  </playlist>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">180</property>
  </tractor>
</mlt>
""",
        encoding="utf-8",
    )
    exceeds_findings = audit_kdenlive_xml(exceeds)
    entry_errors = [
        item for item in exceeds_findings
        if item["code"] == "entry_exceeds_producer_out"
    ]
    assert len(entry_errors) == 1
    assert entry_errors[0]["severity"] == "error"
    assert "qimage1" in entry_errors[0]["reference"]

    long_repeat = tmp_path / "long_broll_repeat.kdenlive"
    long_repeat.write_text(
        """<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_broll">
    <property name="resource">/tmp/assets/broll/clip.mp4</property>
    <property name="kdenlive:file_hash">broll-same</property>
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000"/>
  </playlist>
  <playlist id="pl_v2">
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000"/>
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000"/>
  </playlist>
  <tractor id="tractor_v2">
    <property name="kdenlive:track_name">V2 B-Roll</property>
    <track producer="pl_v2"/>
  </tractor>
  <tractor id="tractor_v1">
    <property name="kdenlive:track_name">V1 Principal</property>
  </tractor>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">5400</property>
    <track producer="tractor_v2"/>
    <track producer="tractor_v1"/>
  </tractor>
</mlt>
""",
        encoding="utf-8",
    )
    repeat_codes = {
        item["code"] for item in audit_kdenlive_xml(long_repeat)
    }
    assert "v2_broll_repeated_resource" in repeat_codes

    short_repeat = tmp_path / "short_split_repeat.kdenlive"
    short_repeat.write_text(
        long_repeat.read_text(encoding="utf-8")
        .replace('width="1920" height="1080"', 'width="1080" height="1920"')
        .replace(
            '<property name="kdenlive:maxduration">5400</property>',
            '<property name="kdenlive:maxduration">270</property>',
        ),
        encoding="utf-8",
    )
    assert "v2_broll_repeated_resource" not in {
        item["code"] for item in audit_kdenlive_xml(short_repeat)
    }

    micro_gap = tmp_path / "camera_micro_gap.kdenlive"
    micro_gap.write_text(
        """<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">
    <property name="resource">/tmp/source.mp4</property>
    <property name="kdenlive:file_hash">source-hash</property>
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:06.000"/>
  </playlist>
  <playlist id="pl_v1">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:03.000">
      <filter id="filter1">
        <property name="mlt_service">qtblend</property>
        <property name="rect">00:00:00.000=-40 0 2000 1080 1.000000</property>
      </filter>
    </entry>
    <entry producer="chain_v1" in="00:00:03.100" out="00:00:03.500"/>
    <entry producer="chain_v1" in="00:00:03.600" out="00:00:06.000">
      <filter id="filter2">
        <property name="mlt_service">qtblend</property>
        <property name="rect">00:00:03.600=-40 0 2000 1080 1.000000</property>
      </filter>
    </entry>
  </playlist>
  <tractor id="tractor_v1">
    <property name="kdenlive:track_name">V1 Principal</property>
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">180</property>
    <track producer="tractor_v1"/>
  </tractor>
</mlt>
""",
        encoding="utf-8",
    )
    gap_findings = audit_kdenlive_xml(micro_gap)
    micro = [
        item for item in gap_findings
        if item["code"] == "camera_fx_micro_gap"
    ]
    assert micro
    assert micro[0]["severity"] == "warn"

    audit_root = tmp_path / "audit_new_checks"
    audit_root.mkdir()
    (audit_root / "long_16x9.kdenlive").write_text(
        bad_orientation.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    payload = audit_tool.audit_results(audit_root, write_markdown=False)
    blocking_codes = {item["code"] for item in payload["blocking_errors"]}
    assert "orientation_mismatch" in blocking_codes
    assert payload["summary"]["composite_status"] == "FAILED"

    audit_entry_root = tmp_path / "audit_entry_exceeds"
    audit_entry_root.mkdir()
    (audit_entry_root / "qimage_exceeds.kdenlive").write_text(
        exceeds.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    entry_payload = audit_tool.audit_results(
        audit_entry_root,
        write_markdown=False,
    )
    assert "entry_exceeds_producer_out" in {
        item["code"] for item in entry_payload["blocking_errors"]
    }
    assert entry_payload["summary"]["composite_status"] == "FAILED"


def test_audit_results_edit_plan_uses_real_contract_fields(
    tmp_path: Path,
) -> None:
    target = tmp_path / "planner_contract_out"
    _write_json(
        target / "planner" / "populated" / "edit_plan.json",
        {
            "schema_version": 1,
            "recipe_slug": "teste_completo",
            "aspect_preset": "landscape_16_9",
            "edited_duration_sec": 60.0,
            "brolls": [
                {
                    "slot_id": "b1",
                    "start_sec": 5.0,
                    "end_sec": 10.0,
                    "source": "vault_id",
                    "kind": "video",
                    "vault_asset_id": 10,
                    "query": "tecnologia",
                }
            ],
            "mographs": [],
            "camera_fx": [],
            "captions": {"enabled": True, "mode": "smart"},
            "music": [],
            "sfx": [],
            "shorts": [],
        },
    )
    _write_json(
        target / "planner" / "empty" / "edit_plan.json",
        {
            "schema_version": 1,
            "recipe_slug": "teste_completo",
            "aspect_preset": "landscape_16_9",
            "edited_duration_sec": 60.0,
            "brolls": [],
            "mographs": [],
            "camera_fx": [],
            "captions": {},
            "music": [],
            "sfx": [],
            "shorts": [],
            "segments": [],
            "blocks": [],
            "actions": [],
        },
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    empty_plan = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "planner_empty_edit_plan"
    ]
    assert len(empty_plan) == 1
    assert "planner/empty/edit_plan.json" in str(
        empty_plan[0]["reference"]
    )
    assert "planner/populated/edit_plan.json" not in json.dumps(
        empty_plan,
        ensure_ascii=False,
    )

def test_audit_results_ignores_discarded_inspected_long_silent_gaps(
    tmp_path: Path,
) -> None:
    target = tmp_path / "long_gaps_out"
    gap_path = _write_json(
        target
        / "vf_cut"
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "cut_plan.json",
        {
            "verify_passed": True,
            "long_silent_gaps": [
                {
                    "duration_sec": 15.0,
                    "reason": "discard",
                    "visual_kind": "active_visual_broll",
                }
            ],
        },
    )
    cleared = audit_tool.audit_results(target, write_markdown=False)
    cleared_codes = {
        item.get("code")
        for item in cleared["problems_and_warnings"]
    }
    assert "long_silent_gaps_present" not in cleared_codes

    _write_json(
        gap_path,
        {
            "verify_passed": True,
            "long_silent_gaps": [
                {
                    "duration_sec": 15.0,
                    "reason": "discard",
                    "visual_kind": "active_visual_broll",
                },
                {
                    "duration_sec": 18.0,
                    "reason": "keep",
                    "visual_kind": "unchecked",
                },
            ],
        },
    )
    warned = audit_tool.audit_results(target, write_markdown=False)
    findings = [
        item
        for item in warned["problems_and_warnings"]
        if item.get("code") == "long_silent_gaps_present"
    ]
    assert len(findings) == 1
    serialized = json.dumps(findings, ensure_ascii=False)
    assert "reason': 'keep'" in serialized
    assert "active_visual_broll" not in serialized


def test_audit_results_dedupes_canonical_short_copies_prefer_deliverable(
    tmp_path: Path,
) -> None:
    target = tmp_path / "short_copies_out"
    deliverable = _write_bad_long_kdenlive(
        target / "shorts" / "short_derived_9x16.kdenlive"
    )
    nested = _write_bad_long_kdenlive(
        target
        / "shorts"
        / "_projects"
        / "short_derived_9x16"
        / "short_derived_9x16.kdenlive"
    )
    nested.write_text(
        nested.read_text(encoding="utf-8") + "\n<!-- nested copy -->\n",
        encoding="utf-8",
    )
    assert deliverable.is_file()
    payload = audit_tool.audit_results(target, write_markdown=False)
    scanned = payload["artifacts_scanned"]
    assert "shorts/short_derived_9x16.kdenlive" in scanned
    assert (
        "shorts/_projects/short_derived_9x16/short_derived_9x16.kdenlive"
        not in scanned
    )
    findings = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "track_name_mismatch"
        and "short_derived_9x16" in str(item.get("detail"))
    ]
    assert findings
    assert all(
        "shorts/short_derived_9x16.kdenlive" in str(item.get("detail"))
        for item in findings
    )
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "shorts/_projects/short_derived_9x16/short_derived_9x16.kdenlive" not in serialized


def test_audit_slow_stage_ignores_aggregate_timing_keys(
    tmp_path: Path,
) -> None:
    target = tmp_path / "timing_out"
    _write_json(
        target / "run_summary.json",
        {
            "ok": True,
            "timings_sec": {"total": 188.7, "audio": 12.0},
        },
    )
    clean = audit_tool.audit_results(target, write_markdown=False)
    assert not any(
        item.get("code") == "slow_stage_bottleneck"
        for item in clean["problems_and_warnings"]
    )

    _write_json(
        target / "run_summary.json",
        {
            "ok": True,
            "timings_sec": {"total": 188.7, "audio": 45.0},
        },
    )
    warned = audit_tool.audit_results(target, write_markdown=False)
    bottlenecks = [
        item
        for item in warned["problems_and_warnings"]
        if item.get("code") == "slow_stage_bottleneck"
    ]
    assert len(bottlenecks) == 1
    assert "audio" in bottlenecks[0]["detail"]
    assert "total" not in bottlenecks[0]["detail"]


def test_audit_results_dedupes_canonical_long_root_only_copy(
    tmp_path: Path,
) -> None:
    target = tmp_path / "canonical_long_out"
    engine_path = _write_bad_long_kdenlive(
        target / "vf_cut" / "video_vf_cut_final.kdenlive"
    )
    engine_text = engine_path.read_text(encoding="utf-8").replace(
        "<mlt ",
        '<mlt root="/tmp/project/vf_cut" ',
        1,
    )
    engine_path.write_text(engine_text, encoding="utf-8")
    kdenlive_path = (
        target
        / "kdenlive"
        / "01_longo_vf_cut_completo_16x9.kdenlive"
    )
    kdenlive_path.parent.mkdir(parents=True, exist_ok=True)
    kdenlive_path.write_text(
        engine_text.replace(
            'root="/tmp/project/vf_cut"',
            'root="/tmp/project/kdenlive"',
        ),
        encoding="utf-8",
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    assert (
        "kdenlive/01_longo_vf_cut_completo_16x9.kdenlive"
        in payload["artifacts_scanned"]
    )
    assert (
        "vf_cut/video_vf_cut_final.kdenlive"
        not in payload["artifacts_scanned"]
    )
    track_warnings = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "track_name_mismatch"
    ]
    assert track_warnings
    assert all(
        "kdenlive/01_longo_vf_cut_completo_16x9.kdenlive" in item["detail"]
        for item in track_warnings
    )
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "vf_cut/video_vf_cut_final.kdenlive" not in serialized


def test_audit_results_dedupes_propagated_warnings_per_engine(
    tmp_path: Path,
) -> None:
    target = tmp_path / "propagated_warnings_out"
    raw = "audio_music_ducking_no_speech_intervals"
    prefixed = "audio:music_ducking_no_speech_intervals"
    _write_json(
        target / "vf_cut" / "run_summary.json",
        {"ok": True, "warnings": [raw]},
    )
    _write_json(
        target / "showcase_report.json",
        {"ok": True, "errors": [], "warnings": [prefixed]},
    )
    _write_json(
        target / "vf_cut" / "_dados" / "state" / "final_validation_report.json",
        {"ok": True, "errors": [], "warnings": [raw]},
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    items = [
        item
        for item in payload["problems_and_warnings"]
        if "music_ducking_no_speech_intervals" in str(item.get("detail"))
    ]
    assert len(items) == 1
    assert items[0]["detail"] == prefixed
    assert "vf_cut/run_summary.json" in items[0]["reference"]

    _write_json(
        target / "vf_decup" / "run_summary.json",
        {"ok": True, "warnings": [prefixed]},
    )
    split = audit_tool.audit_results(target, write_markdown=False)
    split_items = [
        item
        for item in split["problems_and_warnings"]
        if "music_ducking_no_speech_intervals" in str(item.get("detail"))
    ]
    assert len(split_items) == 2
    references = [str(item.get("reference")) for item in split_items]
    assert any(ref.startswith("vf_cut/") for ref in references)
    assert any(ref.startswith("vf_decup/") for ref in references)


def test_audit_results_preserves_utf8_without_mojibake(
    tmp_path: Path,
) -> None:
    import os
    import subprocess
    import sys

    target = tmp_path / "saída_auditoria"
    _write_json(
        target / "vf_cut" / "run_summary.json",
        {"ok": True, "warnings": ["Decodificação — Diretório"]},
    )
    (target / "relatorio.md").write_text(
        "# Inconsistências — Diretório\n",
        encoding="utf-8",
    )
    markdown = target / "RESULTADOS_AUDITORIA.md"
    payload = audit_tool.audit_results(target, write_markdown=True)
    assert payload["ok"] is True
    assert markdown.is_file()
    markdown_text = markdown.read_text(encoding="utf-8")
    assert "Diretório auditado" in markdown_text
    assert "Inconsistências" in markdown_text
    assert "—" in markdown_text
    for mojibake in ("├", "ΓÇ", "Ã§", "Ã£"):
        assert mojibake not in markdown_text

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "cp1252"
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "audit_results.py"),
            str(target),
            "--format",
            "both",
            "--no-write-markdown",
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        check=False,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    stdout_text = completed.stdout.decode("utf-8")
    assert "Diretório auditado" in stdout_text
    assert "Inconsistências" in stdout_text
    assert "—" in stdout_text
    assert "├" not in stdout_text
    assert "ΓÇ" not in stdout_text



def test_audit_kdenlive_xml_phase5_preventive_gates(tmp_path: Path) -> None:
    from vf_core.results_audit import audit_kdenlive_xml

    def _write(name: str, xml: str) -> Path:
        path = tmp_path / name
        path.write_text(xml, encoding="utf-8")
        return path

    def _prop(name: str, value: object) -> str:
        return _xml_prop(name, value)

    # (1) V4 PiP fade before drawbox (blocking) and clean order.
    pip_bad = _write(
        "pip_bad.kdenlive",
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1080" height="1920"/>
  <chain id="chain_pip">
    {_prop("resource", "/tmp/facepip_1.mkv")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_pip" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_pip">
    <entry producer="chain_pip" in="00:00:00.000" out="00:00:02.000">
      <filter id="fade1">
        {_prop("mlt_service", "brightness")}
        {_prop("kdenlive_id", "fade_from_black")}
      </filter>
      <filter id="box1">
        {_prop("mlt_service", "avfilter.drawbox")}
        {_prop("kdenlive_id", "avfilter.drawbox")}
      </filter>
      <filter id="blend1">
        {_prop("mlt_service", "qtblend")}
        {_prop("kdenlive_id", "qtblend")}
        {_prop("rect", "00:00:00.000=596 200 324 576 1.000000")}
      </filter>
    </entry>
  </playlist>
  <tractor id="tractor_pip">
    {_prop("kdenlive:track_name", "V4 PiP")}
    <track producer="pl_pip"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 90)}
    <track producer="tractor_pip"/>
  </tractor>
</mlt>""",
    )
    pip_findings = audit_kdenlive_xml(pip_bad)
    pip_errors = [
        item for item in pip_findings
        if item["code"] == "pip_fade_before_drawbox"
    ]
    assert len(pip_errors) == 1
    assert pip_errors[0]["severity"] == "error"
    pip_good = _write(
        "pip_good.kdenlive",
        pip_bad.read_text(encoding="utf-8")
        .replace(
            '<filter id="fade1">\n'
            '        <property name="mlt_service">brightness</property>\n'
            '        <property name="kdenlive_id">fade_from_black</property>\n'
            '      </filter>\n'
            '      <filter id="box1">\n'
            '        <property name="mlt_service">avfilter.drawbox</property>\n'
            '        <property name="kdenlive_id">avfilter.drawbox</property>\n'
            '      </filter>',
            '<filter id="box1">\n'
            '        <property name="mlt_service">avfilter.drawbox</property>\n'
            '        <property name="kdenlive_id">avfilter.drawbox</property>\n'
            '      </filter>\n'
            '      <filter id="fade1">\n'
            '        <property name="mlt_service">brightness</property>\n'
            '        <property name="kdenlive_id">fade_from_black</property>\n'
            '      </filter>',
        ),
    )
    assert "pip_fade_before_drawbox" not in {
        item["code"] for item in audit_kdenlive_xml(pip_good)
    }

    # (2) suspicious low bitrate video chain (blocking), audio ignored.
    low_bitrate = _write(
        "low_bitrate.kdenlive",
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_video">
    {_prop("resource", "/tmp/facepip_1.mkv")}
    {_prop("kdenlive:clip_type", 0)}
    {_prop("video_index", 0)}
    {_prop("kdenlive:duration", "00:00:10.000")}
    {_prop("kdenlive:file_size", 79000)}
  </chain>
  <chain id="chain_audio">
    {_prop("resource", "/tmp/music.wav")}
    {_prop("kdenlive:clip_type", 1)}
    {_prop("video_index", -1)}
    {_prop("kdenlive:duration", "00:00:10.000")}
    {_prop("kdenlive:file_size", 1000)}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_video" in="00:00:00.000" out="00:00:10.000"/>
    <entry producer="chain_audio" in="00:00:00.000" out="00:00:10.000"/>
  </playlist>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 300)}
  </tractor>
</mlt>""",
    )
    low_findings = audit_kdenlive_xml(low_bitrate)
    low_errors = [
        item for item in low_findings
        if item["code"] == "suspicious_low_bitrate_asset"
    ]
    assert len(low_errors) == 1
    assert low_errors[0]["severity"] == "error"
    assert "facepip_1.mkv" in low_errors[0]["detail"]
    high_bitrate = _write(
        "high_bitrate.kdenlive",
        low_bitrate.read_text(encoding="utf-8").replace(
            '<property name="kdenlive:file_size">79000</property>',
            '<property name="kdenlive:file_size">200000</property>',
        ),
    )
    assert "suspicious_low_bitrate_asset" not in {
        item["code"] for item in audit_kdenlive_xml(high_bitrate)
    }

    # (3)/(4)/(5) V2 B-Roll no-op, micro flash gap, late/desert.
    v2_bad = _write(
        "v2_bad.kdenlive",
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_broll">
    {_prop("resource", "/tmp/broll.mp4")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000"/>
  </playlist>
  <playlist id="pl_v2">
    <blank length="00:00:40.000"/>
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000">
      <filter id="noop1">
        {_prop("mlt_service", "qtblend")}
        {_prop("kdenlive_id", "qtblend")}
        {_prop("rect", "00:00:00.000=0 0 1920 1080 1.000000")}
      </filter>
    </entry>
    <blank length="00:00:00.500"/>
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000"/>
    <blank length="00:00:55.000"/>
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:04.000"/>
  </playlist>
  <tractor id="tractor_v2">
    {_prop("kdenlive:track_name", "V2 B-Roll")}
    <track producer="pl_v2"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 6000)}
    <track producer="tractor_v2"/>
  </tractor>
</mlt>""",
    )
    v2_codes = {item["code"] for item in audit_kdenlive_xml(v2_bad)}
    assert {
        "v2_broll_noop_qtblend",
        "v2_broll_micro_flash_gap",
        "v2_broll_desert_or_late_start",
    } <= v2_codes
    v2_short = _write(
        "v2_short.kdenlive",
        v2_bad.read_text(encoding="utf-8").replace(
            '<property name="kdenlive:maxduration">6000</property>',
            '<property name="kdenlive:maxduration">240</property>',
        ),
    )
    short_codes = {item["code"] for item in audit_kdenlive_xml(v2_short)}
    assert "v2_broll_micro_flash_gap" not in short_codes
    assert "v2_broll_desert_or_late_start" not in short_codes

    # (6)/(7) camera_fx collapsed styles and V1 micro sliver.
    def _camera_xml(same_curve: bool) -> str:
        entries = []
        guides = []
        labels = (
            "zoom_in",
            "zoom_out",
            "punch_in",
            "drop_in",
            "snap_zoom_in",
            "jump_punch_in",
        )
        for index, label in enumerate(labels):
            if same_curve:
                rect = (
                    "00:00:00.000=0 0 1920 1080 1.000000;"
                    "00:00:01.000=-50 -30 2030 1140 1.000000"
                )
            else:
                rect = (
                    "00:00:00.000=0 0 1920 1080 1.000000;"
                    f"00:00:01.000={-20 - index * 10} "
                    f"{-10 - index * 5} {1960 + index * 20} "
                    f"{1100 + index * 10} 1.000000"
                )
            entries.append(
                '<entry producer="chain_v1" '
                'in="00:00:00.000" out="00:00:02.000">'
                f'<filter id="fx{index}">'
                f'{_prop("mlt_service", "qtblend")}'
                f'{_prop("kdenlive_id", "qtblend")}'
                f'{_prop("rect", rect)}</filter></entry>'
            )
            guides.append(
                {
                    "pos": index * 60,
                    "comment": f"camera_fx {label}",
                    "type": 3,
                }
            )
        guides_json = json.dumps(guides, ensure_ascii=False)
        return f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">
    {_prop("resource", "/tmp/source.mp4")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:12.000"/>
  </playlist>
  <playlist id="pl_v1">{''.join(entries)}</playlist>
  <tractor id="tractor_v1">
    {_prop("kdenlive:track_name", "V1 Principal")}
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 360)}
    {_prop("kdenlive:sequenceproperties.guides", guides_json)}
    <track producer="tractor_v1"/>
  </tractor>
</mlt>"""

    collapsed = _write("camera_collapsed.kdenlive", _camera_xml(True))
    assert "camera_fx_collapsed_styles" in {
        item["code"] for item in audit_kdenlive_xml(collapsed)
    }
    distinct = _write("camera_distinct.kdenlive", _camera_xml(False))
    assert "camera_fx_collapsed_styles" not in {
        item["code"] for item in audit_kdenlive_xml(distinct)
    }
    sliver = _write(
        "camera_sliver.kdenlive",
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">
    {_prop("resource", "/tmp/source.mp4")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_v1">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:00.300">
      <filter id="fx_sliver">
        {_prop("mlt_service", "qtblend")}
        {_prop("kdenlive_id", "qtblend")}
        {_prop("rect", "00:00:00.000=0 0 1920 1080 1.000000;"
               "00:00:00.300=-40 -20 2000 1120 1.000000")}
      </filter>
    </entry>
  </playlist>
  <tractor id="tractor_v1">
    {_prop("kdenlive:track_name", "V1 Principal")}
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 90)}
    <track producer="tractor_v1"/>
  </tractor>
</mlt>""",
    )
    assert "camera_fx_micro_sliver" in {
        item["code"] for item in audit_kdenlive_xml(sliver)
    }

    # (8) A3 Música micro fade dip; normal fade is clean.
    music_bad = _write(
        "music_micro_fade.kdenlive",
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_music">
    {_prop("resource", "/tmp/music.wav")}
    {_prop("video_index", -1)}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_music" in="00:00:00.000" out="00:00:10.000"/>
  </playlist>
  <playlist id="pl_a3">
    <entry producer="chain_music" in="00:00:00.000" out="00:00:10.000">
      <filter id="fade_micro">
        {_prop("mlt_service", "volume")}
        {_prop("kdenlive_id", "fadein")}
        {_prop("level", "00:00:00.033=-60;00:00:00.067=0")}
      </filter>
    </entry>
  </playlist>
  <tractor id="tractor_a3">
    {_prop("kdenlive:track_name", "A3 Música")}
    {_prop("kdenlive:audio_track", 1)}
    <track producer="pl_a3"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 300)}
    <track producer="tractor_a3"/>
  </tractor>
</mlt>""",
    )
    assert "music_loop_micro_fade_dip" in {
        item["code"] for item in audit_kdenlive_xml(music_bad)
    }
    music_good = _write(
        "music_normal_fade.kdenlive",
        music_bad.read_text(encoding="utf-8").replace(
            "00:00:00.033=-60;00:00:00.067=0",
            "00:00:00.000=-60;00:00:01.000=0",
        ),
    )
    assert "music_loop_micro_fade_dip" not in {
        item["code"] for item in audit_kdenlive_xml(music_good)
    }

    # (9) chapter dangling stopword / late chapter; clean chapter passes.
    chapter_bad = _write(
        "chapter_bad.kdenlive",
        _minimal_kdenlive(
            width=1920,
            height=1080,
            maxduration=18000,
            body="",
            guides=[
                {
                    "pos": 1800,
                    "comment": "01:00 Como configurar tudo que te",
                    "type": 0,
                },
                {
                    "pos": 17700,
                    "comment": "09:50 Fechamento final do video",
                    "type": 0,
                },
            ],
        ),
    )
    chapter_findings = [
        item for item in audit_kdenlive_xml(chapter_bad)
        if item["code"] == "chapter_dangling_or_late"
    ]
    assert len(chapter_findings) == 2
    chapter_good = _write(
        "chapter_good.kdenlive",
        _minimal_kdenlive(
            width=1920,
            height=1080,
            maxduration=18000,
            body="",
            guides=[
                {
                    "pos": 1800,
                    "comment": "01:00 Como configurar o ambiente local",
                    "type": 0,
                }
            ],
        ),
    )
    assert "chapter_dangling_or_late" not in {
        item["code"] for item in audit_kdenlive_xml(chapter_good)
    }

    # Blocking errors propagate to audit_results composite FAIL.
    audit_root = tmp_path / "audit_phase5_blocking"
    audit_root.mkdir()
    (audit_root / "pip_bad.kdenlive").write_text(
        pip_bad.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (audit_root / "low_bitrate.kdenlive").write_text(
        low_bitrate.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    payload = audit_tool.audit_results(audit_root, write_markdown=False)
    blocking_codes = {item["code"] for item in payload["blocking_errors"]}
    assert {
        "pip_fade_before_drawbox",
        "suspicious_low_bitrate_asset",
    } <= blocking_codes
    assert payload["summary"]["composite_status"] == "FAIL"


def test_audit_results_stage_failed_before_finalize_is_context_warning(
    tmp_path: Path,
) -> None:
    target = tmp_path / "stage_failed_before_finalize"
    _write_json(
        target / "run_summary.json",
        {
            "ok": False,
            "failed_stage": "decup",
            "error_code": "decup_needs_review",
            "validation_ok": False,
            "validation_errors": [
                "stage_failed_before_finalize:decup:decup_needs_review"
            ],
            "warnings": [],
        },
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    blocking_codes = {
        item.get("code") for item in payload["blocking_errors"]
    }
    assert "run_summary_not_ok" in blocking_codes
    assert "validation_failed" not in blocking_codes
    warnings = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "validation_skipped_after_stage_failure"
    ]
    assert len(warnings) == 1
    assert warnings[0]["severity"] == "info"
    assert "stage_failed_before_finalize:decup:decup_needs_review" in (
        warnings[0]["detail"]
    )
    assert "run_summary.json:validation_errors=" in warnings[0]["reference"]
    assert "validation_errors=[]" not in json.dumps(
        payload, ensure_ascii=False
    )


def test_audit_results_validation_ok_false_empty_errors_still_blocks(
    tmp_path: Path,
) -> None:
    target = tmp_path / "validation_empty_errors_run_summary"
    _write_json(
        target / "run_summary.json",
        {
            "ok": False,
            "failed_stage": "finalize",
            "error_code": "final_validation_failed",
            "validation_ok": False,
            "validation_errors": [],
            "warnings": [],
        },
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    blocking = [
        item
        for item in payload["blocking_errors"]
        if item.get("code") == "validation_failed"
    ]
    assert len(blocking) == 1
    assert blocking[0]["reference"] == "run_summary.json:validation_ok=False"
    assert "validation_errors=[]" in blocking[0]["detail"]
    assert not any(
        item.get("code") == "validation_skipped_after_stage_failure"
        for item in payload["problems_and_warnings"]
    )


def test_audit_results_flags_decup_stagnant_convergence_warning(
    tmp_path: Path,
) -> None:
    target = tmp_path / "decup_stagnant_convergence"
    warning = (
        "decup_convergence_warning:verify_not_converged:vf_cut:"
        "attempts=2:stagnated:dead_silences=1"
    )
    _write_json(
        target / "run_summary.json",
        {
            "ok": False,
            "failed_stage": "decup",
            "error_code": "decup_needs_review",
            "validation_ok": False,
            "validation_errors": [
                "stage_failed_before_finalize:decup:decup_needs_review"
            ],
            "warnings": [warning],
        },
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    items = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "decup_stagnant_convergence"
    ]
    assert len(items) == 1
    assert warning in items[0]["detail"]
    assert "run_summary.json:warnings[0]=" in items[0]["reference"]


def test_audit_results_attributes_vf_cut_run_summary_to_vf_cut(
    tmp_path: Path,
) -> None:
    target = tmp_path / "engine_attribution"
    _write_json(
        target / "vf_cut" / "run_summary.json",
        {"ok": True, "warnings": ["decup_needs_review"]},
    )
    _write_json(
        target / "vf_decup" / "run_summary.json",
        {"ok": True, "warnings": ["decup_needs_review"]},
    )

    payload = audit_tool.audit_results(target, write_markdown=False)
    findings = [
        item
        for item in payload["problems_and_warnings"]
        if str(item.get("reference", "")).endswith(
            "run_summary.json:warnings[0]=decup_needs_review"
        )
    ]
    cut_findings = [
        item
        for item in findings
        if str(item.get("reference", "")).startswith("vf_cut/")
    ]
    decup_findings = [
        item
        for item in findings
        if str(item.get("reference", "")).startswith("vf_decup/")
    ]
    assert cut_findings
    assert all(item["mcp"] == "vf-cut" for item in cut_findings)
    assert all(item["mcp"] != "vf-decup" for item in cut_findings)
    assert decup_findings
    assert all(item["mcp"] == "vf-decup" for item in decup_findings)


def test_audit_results_distinguishes_best_effort_warning_from_stage_aborted(
    tmp_path: Path,
) -> None:
    best_effort_target = tmp_path / "best_effort_ok"
    _write_json(
        best_effort_target / "showcase_report.json",
        {
            "ok": True,
            "errors": [],
            "warnings": [
                "decup_exported_best_effort:vf_cut:stagnated",
            ],
        },
    )
    _write_json(
        best_effort_target
        / "vf_cut"
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "cut_plan.json",
        {
            "verify_passed": False,
            "repetition_gate_passed": False,
            "best_effort_export": True,
            "verify_summary": {
                "verify_passed": False,
                "export_blocked": True,
            },
        },
    )
    best_effort = audit_tool.audit_results(
        best_effort_target,
        write_markdown=False,
    )
    assert best_effort["blocking_errors"] == []
    best_effort_warnings = [
        item
        for item in best_effort["problems_and_warnings"]
        if item.get("code") == "decup_exported_best_effort"
    ]
    assert best_effort_warnings
    assert any(
        "decup_exported_best_effort" in str(item.get("detail"))
        for item in best_effort_warnings
    )

    aborted_target = tmp_path / "stage_aborted"
    _write_json(
        aborted_target / "showcase_report.json",
        {
            "ok": False,
            "errors": [],
            "warnings": [],
            "stage_aborted": "decup",
        },
    )
    aborted = audit_tool.audit_results(aborted_target, write_markdown=False)
    assert any(
        item.get("code") == "stage_aborted"
        for item in aborted["blocking_errors"]
    )


def test_audit_results_never_returns_pass_with_blocking_errors(
    tmp_path: Path,
) -> None:
    target = tmp_path / "comparison_failed_with_pass_report"
    _write_json(
        target / "showcase_report.json",
        {
            "ok": True,
            "pipeline_ok": True,
            "all_gates_passed": True,
            "composite_status": "PASS",
            "validation": {
                "vf_cut": {"ok": True},
                "vf_decup": {"ok": True},
            },
            "errors": [],
            "warnings": [],
        },
    )
    _write_json(
        target / "decup_comparison.json",
        {
            "ok": False,
            "winner": "vf_cut",
            "warnings": [],
        },
    )
    payload = audit_tool.audit_results(target, write_markdown=False)
    assert {
        item.get("code") for item in payload["blocking_errors"]
    } >= {"decup_comparison_failed"}
    assert payload["summary"]["composite_status"] == "FAIL"
    assert payload["summary"]["composite_status"] != "PASS"

    final_failed = tmp_path / "final_validation_blocking"
    _write_json(
        final_failed / "showcase_report.json",
        {
            "ok": True,
            "pipeline_ok": True,
            "all_gates_passed": True,
            "composite_status": "PASS",
            "errors": [],
            "warnings": [],
        },
    )
    _write_json(
        final_failed / "final_validation_report.json",
        {
            "ok": False,
            "errors": ["final_validation_failed"],
            "warnings": [],
        },
    )
    final_payload = audit_tool.audit_results(
        final_failed,
        write_markdown=False,
    )
    assert any(
        item.get("code") == "final_validation_failed"
        for item in final_payload["blocking_errors"]
    )
    assert final_payload["summary"]["composite_status"] == "FAIL"


def test_audit_results_marks_only_decup_review_blockers_as_needs_review(
    tmp_path: Path,
) -> None:
    review_only = tmp_path / "decup_review_only"
    _write_json(
        review_only
        / "vf_cut"
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "cut_plan.json",
        {
            "verify_passed": False,
            "blocking_reasons": ["verify_not_passed"],
        },
    )
    review_payload = audit_tool.audit_results(
        review_only,
        write_markdown=False,
    )
    assert any(
        item.get("code") == "verify_passed_false"
        for item in review_payload["blocking_errors"]
    )
    assert review_payload["summary"]["composite_status"] == "NEEDS_REVIEW"

    mixed = tmp_path / "decup_review_plus_comparison_failure"
    _write_json(
        mixed
        / "vf_cut"
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "cut_plan.json",
        {
            "verify_passed": False,
            "blocking_reasons": ["verify_not_passed"],
        },
    )
    _write_json(
        mixed / "decup_comparison.json",
        {"ok": False, "winner": "vf_cut", "warnings": []},
    )
    mixed_payload = audit_tool.audit_results(mixed, write_markdown=False)
    blocking_codes = {
        item.get("code") for item in mixed_payload["blocking_errors"]
    }
    assert {"verify_passed_false", "decup_comparison_failed"} <= blocking_codes
    assert mixed_payload["summary"]["composite_status"] == "FAIL"
