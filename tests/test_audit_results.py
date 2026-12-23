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
