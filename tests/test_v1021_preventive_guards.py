"""Fase 4 (v1.0.21): blindagem preventiva, watchdogs e auditoria precisa."""

from __future__ import annotations

import os
import sqlite3
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from vf_mograph.models import MotionRenderManifest
from vf_mograph.pipeline import _ensure_motion_asset_manifest
from vf_orchestrator import runner as studio_runner
from vf_orchestrator.models import StudioRunSpec
from vf_orchestrator.runner import (
    StudioRunner,
    _vault_asset_is_active,
    _vault_has_real_broll_assets,
)

from vf_core.contracts import write_json_atomic
from vf_core.envelope import _apply_v1_camera_fx
from vf_core.kdenlive import (
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.results_audit import audit_kdenlive_xml, audit_results

ROOT = Path(__file__).resolve().parents[1]


def _prop(name: str, value: Any) -> str:
    return f'<property name="{name}">{value}</property>'


def _write_bad_long_kdenlive(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    guides_json = '[{"pos": 7620, "comment": "04:14 Deep.", "type": 0}]'
    xml = f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">
    {_prop("resource", "/tmp/a_roll.mp4")}
    {_prop("kdenlive:file_hash", "hash-v1")}
  </chain>
  <chain id="chain_v1_t1">
    {_prop("resource", "/tmp/a_roll.mp4")}
    {_prop("kdenlive:file_hash", "hash-v1")}
  </chain>
  <chain id="chain_broll">
    {_prop("resource", "/tmp/assets/broll/clip.mp4")}
    {_prop("kdenlive:file_hash", "hash-broll")}
  </chain>
  <chain id="chain_sfx_a">
    {_prop("resource", "/tmp/sfx_01.wav")}
    {_prop("kdenlive:file_hash", "sfx-duplicated-hash")}
  </chain>
  <chain id="chain_sfx_b">
    {_prop("resource", "/tmp/sfx_09.wav")}
    {_prop("kdenlive:file_hash", "sfx-duplicated-hash")}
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
        {_prop("mlt_service", "qtblend")}
        {_prop("rect", "00:00:00.000=0 0 1920 1080 1.000000")}
      </filter>
    </entry>
    <entry producer="chain_v1_t1" in="00:00:04.000" out="00:00:04.400"/>
    <entry producer="chain_v1_t1" in="00:00:04.500" out="00:00:08.000">
      <filter id="filter2">
        {_prop("mlt_service", "qtblend")}
        {_prop("rect", "00:00:04.500=0 0 1920 1080 1.000000")}
      </filter>
    </entry>
  </playlist>
  <playlist id="pl_motion_wrong">
    <entry producer="chain_broll" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_v6"/>
  <tractor id="tractor_v1">
    {_prop("kdenlive:track_name", "V1 Principal")}
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="tractor_motion">
    {_prop("kdenlive:track_name", "V3 Motion")}
    <track producer="pl_motion_wrong"/>
  </tractor>
  <tractor id="tractor_v6">
    {_prop("kdenlive:track_name", "V6")}
    <track producer="pl_v6"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", "17")}
    {_prop("kdenlive:maxduration", "3600")}
    {_prop("kdenlive:duration", "00:02:00.000")}
    {_prop("kdenlive:sequenceproperties.guides", guides_json)}
    <track producer="tractor_v1"/>
    <track producer="tractor_motion"/>
    <track producer="tractor_v6"/>
  </tractor>
</mlt>
"""
    path.write_text(xml, encoding="utf-8")
    return path


def test_guard_golden_lost_words_is_detected_with_reference(
    tmp_path: Path,
) -> None:
    target = tmp_path / "golden_out"
    write_json_atomic(
        target / "showcase_report.json",
        {
            "ok": True,
            "pipeline_ok": True,
            "all_gates_passed": False,
            "composite_status": "PASS_COM_ALERTA_GOLDEN",
            "ok_with_golden_alert": True,
            "golden_passed": {"vf_cut": True, "vf_decup": False},
            "golden_failure_reasons": {"vf_decup": ["lost_words=31"]},
            "golden_metrics": {
                "vf_cut": {"words_lost_count": 0, "passed": True},
                "vf_decup": {
                    "words_lost_count": 31,
                    "passed": False,
                    "failure_reasons": ["lost_words=31"],
                },
            },
            "warnings": [],
            "errors": [],
        },
    )
    payload = audit_results(target, write_markdown=False)
    lost = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "golden_lost_words"
    ]
    assert lost
    assert lost[0]["severity"] == "warn"
    assert "words_lost_count=31" in lost[0]["reference"]
    assert any(
        item.get("code") == "golden_engine_failed"
        for item in payload["problems_and_warnings"]
    )


def test_guard_camera_fx_flash_gap_detected_and_micro_clip_fixed(
    tmp_path: Path,
) -> None:
    profile = KdenliveProfile(
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=start,
            duration_frames=duration,
            av_group_key=f"cut-{index}",
        )
        for index, (start, duration) in enumerate(
            [(0, 90), (90, 11), (101, 90)]
        )
    ]
    keyframes = [
        {"frame_offset": 0, "x": 0, "y": 0, "width": 1280, "height": 720},
        {"frame_offset": 40, "x": -64, "y": -36, "width": 1408, "height": 792},
        {"frame_offset": 115, "x": -64, "y": -36, "width": 1408, "height": 792},
        {"frame_offset": 155, "x": -64, "y": -36, "width": 1408, "height": 792},
        {"frame_offset": 190, "x": -64, "y": -36, "width": 1408, "height": 792},
    ]
    applied = _apply_v1_camera_fx(
        KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        [
            {
                "start_sec": 0.0,
                "end_sec": 191 / 30,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    micro = next(
        clip for clip in applied.clips if clip.timeline_in_frame == 90
    )
    assert micro.duration_frames == 11
    assert micro.transform_keyframes == []
    assert sum(clip.duration_frames for clip in applied.clips) == 191

    bad = _write_bad_long_kdenlive(tmp_path / "camera_fx_bad.kdenlive")
    findings = audit_kdenlive_xml(bad)
    codes = {str(item.get("code") or "") for item in findings}
    assert "camera_fx_flash_gap" in codes
    assert "track_name_mismatch" in codes


def test_guard_mograph_12_manifest_sidecar_is_created_atomically(
    tmp_path: Path,
) -> None:
    for index in range(1, 13):
        webm = tmp_path / f"mograph_{index:02d}.webm"
        webm.write_bytes(b"fake-alpha-webm-" + str(index).encode())
        sidecar = _ensure_motion_asset_manifest(
            webm,
            template_name="site_3d" if index == 12 else "stat",
            has_alpha=True,
            duration_sec=2.0,
            width=1920,
            height=1080,
        )
        assert sidecar == Path(f"{webm}.manifest.json")
        assert sidecar.is_file()
        parsed = MotionRenderManifest.model_validate_json(
            sidecar.read_text(encoding="utf-8")
        )
        assert parsed.timing is not None
        assert parsed.timing.duration_ms == 2000
        assert parsed.has_alpha is True
        if index == 12:
            assert parsed.template == "site_3d"


def _write_vault_db(data_dir: Path, rows: list[tuple[Any, ...]]) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "broll.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "CREATE TABLE assets ("
            "id INTEGER PRIMARY KEY, file_path TEXT, source_type TEXT, "
            "media_type TEXT, status TEXT, title TEXT)"
        )
        normalized = [
            (row[0], row[1], row[2], row[2], row[3], row[4])
            for row in rows
        ]
        connection.executemany(
            "INSERT INTO assets "
            "(id, file_path, source_type, media_type, status, title) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            normalized,
        )
    return db_path


def test_guard_vault_asset_id_not_found_is_not_active(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real.png"
    real.write_bytes(b"real")
    synthetic = tmp_path / "showcase_fixtures" / "vault_clip_01.png"
    synthetic.parent.mkdir(parents=True, exist_ok=True)
    synthetic.write_bytes(b"fake")
    vault_dir = tmp_path / "vault"
    _write_vault_db(
        vault_dir,
        [
            (7, str(real), "image", "approved", "Real"),
            (8, str(synthetic), "image", "approved", "Vault Showcase Photo"),
            (9, str(real), "image", "inbox", "Inbox"),
        ],
    )
    assert _vault_has_real_broll_assets(vault_dir) is True
    assert _vault_asset_is_active(vault_dir, 7) is True
    assert _vault_asset_is_active(vault_dir, 8) is False
    assert _vault_asset_is_active(vault_dir, 9) is False
    assert _vault_asset_is_active(vault_dir, 999) is False


def test_guard_audit_dedupes_kdenlive_by_sha256_and_keeps_refs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import results_audit as audit_module

    target = tmp_path / "dedupe_out"
    canonical = _write_bad_long_kdenlive(
        target / "kdenlive" / "long_final.kdenlive"
    )
    duplicate = target / "vf_decup" / "video_vf_decup_final.kdenlive"
    duplicate.parent.mkdir(parents=True, exist_ok=True)
    duplicate.write_bytes(canonical.read_bytes())

    calls: list[Path] = []
    real_audit = audit_module.audit_kdenlive_xml

    def counting_audit(path: Any, **kwargs: Any) -> Any:
        calls.append(Path(path))
        return real_audit(path, **kwargs)

    monkeypatch.setattr(
        audit_module,
        "audit_kdenlive_xml",
        counting_audit,
    )
    payload = audit_results(target, write_markdown=False)
    assert len(calls) == 1
    flash_warnings = [
        item
        for item in payload["problems_and_warnings"]
        if item.get("code") == "camera_fx_flash_gap"
    ]
    assert len(flash_warnings) == 1
    flash_inc = [
        item
        for item in payload["inconsistencies_and_frictions"]
        if item.get("category") == "camera_fx_flash_gap"
    ]
    assert len(flash_inc) == 1
    refs = [str(ref) for ref in flash_inc[0].get("references", [])]
    assert any("kdenlive/long_final.kdenlive" in ref for ref in refs)
    assert any(
        "vf_decup/video_vf_decup_final.kdenlive" in ref for ref in refs
    )
    assert "vf_decup/video_vf_decup_final.kdenlive" not in payload[
        "artifacts_scanned"
    ]


def test_guard_audit_self_healing_info_failures_warn_and_orphan_qa_metrics(
    tmp_path: Path,
) -> None:
    target = tmp_path / "audit_out"
    write_json_atomic(
        target / "showcase_report.json",
        {
            "ok": True,
            "pipeline_ok": True,
            "all_gates_passed": True,
            "composite_status": "PASS",
            "warnings": [
                "broll_repositioned_screen_recording",
                "broll:over_screen_recording",
                "api_search_failed:timeout",
                "manifest_missing:mograph_12",
                "vault_asset_id_not_found:999",
            ],
            "errors": [],
        },
    )
    write_json_atomic(
        target / "shorts" / "_projects" / "short_01" / "_dados"
        / "relatorios" / "qa_metrics.json",
        {"ok": True},
    )
    orphan = (
        target / "short_01" / "_dados" / "relatorios" / "qa_metrics.json"
    )
    write_json_atomic(orphan, {"ok": True})

    payload = audit_results(target, write_markdown=False)
    items = payload["problems_and_warnings"]
    by_text = {str(item.get("detail") or ""): item for item in items}
    repositioned = next(
        item
        for item in items
        if "repositioned_screen_recording" in str(item.get("detail") or "")
    )
    assert repositioned["severity"] == "info"
    for failure_text in (
        "broll:over_screen_recording",
        "api_search_failed:timeout",
        "manifest_missing:mograph_12",
        "vault:asset_id_not_found:999",
    ):
        assert by_text[failure_text]["severity"] == "warn"
    orphans = [
        item
        for item in items
        if item.get("code") == "orphan_qa_metrics"
    ]
    assert len(orphans) == 1
    assert "short_01/_dados/relatorios/qa_metrics.json" in orphans[0][
        "reference"
    ]
    assert "shorts/_projects" not in orphans[0]["reference"]
    orphan_inc = [
        item
        for item in payload["inconsistencies_and_frictions"]
        if item.get("category") == "orphan_qa_metrics"
    ]
    assert len(orphan_inc) == 1


def test_guard_worker_watchdog_returns_structured_timeout_for_hanging_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")
    monkeypatch.setattr(
        studio_runner,
        "probe_media",
        lambda _path: SimpleNamespace(
            duration_sec=1.0,
            has_video=True,
            has_audio=False,
        ),
    )
    calls: list[list[str]] = []

    def slow_worker(
        command: list[str],
        **kwargs: Any,
    ) -> dict[str, Any]:
        _ = kwargs
        calls.append(list(command))
        time.sleep(1.5)
        return {"ok": True}

    studio = StudioRunner(
        workspace_root=ROOT,
        worker_runner=slow_worker,
        timeout_sec=30.0,
        stage_timeouts_sec={"decup": 0.25},
    )
    spec = StudioRunSpec(
        inputs=[str(video)],
        output_dir=str(tmp_path / "watchdog_out"),
        stages=["decup"],
        planner_mode="off",
        use_cache=False,
    )
    started = time.perf_counter()
    report = studio.run(spec)
    elapsed = time.perf_counter() - started
    assert calls
    assert report.ok is False
    assert report.stages_failed == ["decup"]
    error = report.errors[0]
    assert error["stage"] == "decup"
    assert error["code"] == "worker_timeout"
    assert error["error_code"] == "worker_timeout"
    assert float(error["timeout_sec"]) == pytest.approx(0.25, rel=0.2)
    assert error.get("fix_hint")
    assert elapsed < 2.0
    assert report.timings_sec["decup"] >= 0.2


def _process_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    stat_path = Path(f"/proc/{pid}/stat")
    if stat_path.is_file():
        try:
            state = stat_path.read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0]
        except (OSError, IndexError):
            return True
        if state == "Z":
            return False
    return True


def test_guard_watchdog_kills_child_process_tree_via_cli_bridge(
    tmp_path: Path,
) -> None:
    pid_file = tmp_path / "child.pid"
    script = (
        "import subprocess, sys, time\n"
        "grand = subprocess.Popen([sys.executable, '-c', "
        "'import time; time.sleep(30)'])\n"
        f"with open({str(pid_file)!r}, 'w', encoding='utf-8') as fh:\n"
        "    fh.write(str(grand.pid))\n"
        "    fh.flush()\n"
        "time.sleep(30)\n"
    )
    studio = StudioRunner(
        workspace_root=ROOT,
        timeout_sec=30.0,
        stage_timeouts_sec={"decup": 0.45},
    )
    spec = StudioRunSpec(inputs=[str(tmp_path / "v.mp4")])
    started = time.perf_counter()
    with studio._stage_watchdog(spec, "decup"):
        with pytest.raises(studio_runner.StageFailure) as excinfo:
            studio._invoke([sys.executable, "-c", script])
    elapsed = time.perf_counter() - started
    assert excinfo.value.code == "worker_timeout"
    assert excinfo.value.details.get("stage") == "decup"
    assert float(excinfo.value.details.get("timeout_sec") or 0.0) > 0.0
    assert elapsed < 4.0
    assert pid_file.is_file()
    child_pid = int(pid_file.read_text(encoding="utf-8").strip())
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and _process_running(child_pid):
        time.sleep(0.05)
    assert not _process_running(child_pid)


def test_guard_dark_production_precondition_fails_before_workers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env_var in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
    ):
        monkeypatch.delenv(env_var, raising=False)
    monkeypatch.setenv("VF_BROLL_POOL_DIR", str(tmp_path / "empty_pool"))
    monkeypatch.setenv("HOME", str(tmp_path / "empty_home"))
    video = tmp_path / "a_roll.mp4"
    video.write_bytes(b"video")
    vault_dir = tmp_path / "empty_vault"
    vault_dir.mkdir()
    worker_calls: list[list[str]] = []

    def forbidden_worker(command: list[str], **kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        worker_calls.append(list(command))
        return {"ok": True}

    studio = StudioRunner(
        workspace_root=ROOT,
        worker_runner=forbidden_worker,
        timeout_sec=5.0,
    )
    spec = StudioRunSpec(
        inputs=[str(video)],
        output_dir=str(tmp_path / "dark_out"),
        recipe_slug="long_dark_full_broll",
        channel_profile="default",
        vault_data_dir=str(vault_dir),
        stages=["decup", "broll"],
        planner_mode="off",
        allow_synthetic_broll=False,
        allow_external_fallback=True,
    )
    report = studio.run(spec)
    assert worker_calls == []
    assert report.ok is False
    assert report.stages_failed == ["broll"]
    assert report.errors[0]["code"] == "dark_broll_insufficient_real_media"


def test_guard_timings_decompose_worker_substage_and_finalize(
    tmp_path: Path,
) -> None:
    studio = StudioRunner(
        workspace_root=ROOT,
        worker_runner=lambda *_args, **_kwargs: {"ok": True},
        timeout_sec=5.0,
        stage_timeouts_sec={"audio": 1.0},
    )
    spec = StudioRunSpec(inputs=[str(tmp_path / "v.mp4")])
    timings: dict[str, float] = {}
    with studio._stage_watchdog(spec, "audio", timing_sink=timings):
        studio._invoke(["vf-audio", "health"])
    assert "audio.vf_audio.health" in timings
    assert timings["audio.vf_audio.health"] >= 0.0
    assert studio_runner.STAGE_TIMEOUT_DEFAULTS_SEC["broll"] <= 180.0
    assert studio_runner.STAGE_TIMEOUT_DEFAULTS_SEC["mograph"] <= 180.0
    assert studio_runner.STAGE_TIMEOUT_DEFAULTS_SEC["audio"] <= 90.0
    assert studio_runner.STAGE_TIMEOUT_DEFAULTS_SEC["captions"] <= 90.0
    assert studio_runner.STAGE_TIMEOUT_DEFAULTS_SEC["shorts"] <= 90.0
    assert studio_runner.STAGE_TIMEOUT_DEFAULTS_SEC["finalize"] <= 90.0
    assert studio_runner.STAGE_TIMEOUT_DEFAULTS_SEC["decup"] <= 600.0
