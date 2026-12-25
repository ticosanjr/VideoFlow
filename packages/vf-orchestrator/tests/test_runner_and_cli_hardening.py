"""Hardening tests for runner subprocesses, locks, caches and CLI edges."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from vf_core.cli_bridge import WorkerBridgeError
from vf_core.contracts import MediaInputSpec
from vf_orchestrator import cli as studio_cli
from vf_orchestrator import runner as studio_runner
from vf_orchestrator.models import StudioRunReport, StudioRunSpec
from vf_orchestrator.runner import StudioRunner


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


def test_invoke_json_any_timeout_kills_process_tree(tmp_path: Path) -> None:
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
    studio = StudioRunner(timeout_sec=1.0)
    started = time.perf_counter()
    with pytest.raises(WorkerBridgeError) as excinfo:
        studio._invoke_json_any([sys.executable, "-c", script])
    elapsed = time.perf_counter() - started
    assert excinfo.value.code == "worker_timeout"
    assert elapsed < 6.0
    assert pid_file.is_file()
    child_pid = int(pid_file.read_text(encoding="utf-8").strip())
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and _process_running(child_pid):
        time.sleep(0.05)
    assert not _process_running(child_pid)


def test_vault_env_scope_is_thread_isolated(tmp_path: Path) -> None:
    studio = StudioRunner(workspace_root=tmp_path)
    vault_a = tmp_path / "vault_a"
    vault_b = tmp_path / "vault_b"
    spec_a = StudioRunSpec(vault_data_dir=str(vault_a))
    spec_b = StudioRunSpec(vault_data_dir=str(vault_b))
    barrier = threading.Barrier(2)
    observed: dict[str, dict[str, str]] = {}
    errors: list[BaseException] = []

    def run_scope(
        name: str,
        spec: StudioRunSpec,
        expected: Path,
    ) -> None:
        try:
            with studio._vault_env_scope(spec):
                barrier.wait(timeout=5.0)
                env = studio._vault_env_extra
                assert env is not None
                observed[name] = dict(env)
                time.sleep(0.1)
                still = studio._vault_env_extra
                assert still is not None
                assert still.get("VF_VAULT_DATA_DIR") == str(expected.resolve())
            assert studio._vault_env_extra is None
        except BaseException as exc:  # noqa: BLE001 - collect thread failures
            errors.append(exc)

    threads = [
        threading.Thread(target=run_scope, args=("a", spec_a, vault_a)),
        threading.Thread(target=run_scope, args=("b", spec_b, vault_b)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
        assert not thread.is_alive()
    assert not errors
    assert observed["a"]["VF_VAULT_DATA_DIR"] == str(vault_a.resolve())
    assert observed["b"]["VF_VAULT_DATA_DIR"] == str(vault_b.resolve())
    assert studio._vault_env_extra is None


def test_catalog_enum_cache_bounded_and_no_io_under_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    studio = StudioRunner()
    calls: list[list[str]] = []

    def fake_invoke(command: Any) -> dict[str, Any]:
        calls.append(list(command))
        return {
            "tags_by_type": {"video": ["tag"]},
            "labels": [],
            "audio_ids": {},
            "updated_at_utc": "2026-01-01T00:00:00Z",
        }

    monkeypatch.setattr(studio, "_invoke", fake_invoke)
    for index in range(70):
        studio.catalog_enum(data_dir=f"dir-{index:03d}")
    assert studio_runner._CATALOG_ENUM_CACHE_LIMIT == 64
    assert len(studio._catalog_enum_cache) == 64
    assert "dir-000" not in studio._catalog_enum_cache
    assert "dir-069" in studio._catalog_enum_cache
    assert len(calls) == 70

    concurrent = StudioRunner()
    cached_payload = {
        "tags_by_type": {"video": ["cached"]},
        "labels": [],
        "audio_ids": {},
        "updated_at_utc": "2026-01-01T00:00:00Z",
    }
    concurrent._catalog_enum_cache["cached"] = cached_payload
    slow_entered = threading.Event()
    release_slow = threading.Event()
    slow_error: list[BaseException] = []

    def blocking_invoke(command: Any) -> dict[str, Any]:
        if "slow" in command:
            slow_entered.set()
            release_slow.wait(timeout=5.0)
        return {"tags_by_type": {}}

    monkeypatch.setattr(concurrent, "_invoke", blocking_invoke)
    slow_result: dict[str, Any] = {}

    def slow_call() -> None:
        try:
            slow_result["payload"] = concurrent.catalog_enum(data_dir="slow")
        except BaseException as exc:  # noqa: BLE001 - collect thread failure
            slow_error.append(exc)

    slow_thread = threading.Thread(target=slow_call)
    slow_thread.start()
    assert slow_entered.wait(timeout=5.0)
    hit_done = threading.Event()
    hit_result: dict[str, Any] = {}

    def hit_call() -> None:
        hit_result["payload"] = concurrent.catalog_enum(data_dir="cached")
        hit_done.set()

    hit_thread = threading.Thread(target=hit_call)
    hit_thread.start()
    returned_before_release = hit_done.wait(timeout=1.0)
    release_slow.set()
    slow_thread.join(timeout=5.0)
    hit_thread.join(timeout=5.0)
    assert not slow_error
    assert returned_before_release
    assert hit_result["payload"] == cached_payload
    assert slow_result["payload"] == {"tags_by_type": {}}


def test_run_batch_records_warning_when_batch_report_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(studio_runner, "load_workspace_env", lambda: [])

    def fake_run_job(
        self: StudioRunner,
        spec: StudioRunSpec,
        *,
        output_dir: Path | str | None = None,
        inputs: Any = None,
        mode: str = "single",
        item_index: int | None = None,
        resume: bool = False,
        quiet: bool = False,
    ) -> StudioRunReport:
        _ = (self, spec, inputs, mode, resume, quiet)
        return StudioRunReport(
            ok=True,
            mode="single",
            output_dir=str(output_dir or ""),
            stages_completed=["decup"],
            stages_executed=["decup"],
            item_index=item_index,
        )

    monkeypatch.setattr(StudioRunner, "_run_job", fake_run_job)
    original_write = studio_runner.write_json_atomic

    def fake_write_json(
        path: Path | str,
        payload: Any,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        if Path(path).name == "studio_batch_report.json":
            raise OSError("disk full")
        return original_write(path, payload, *args, **kwargs)

    monkeypatch.setattr(studio_runner, "write_json_atomic", fake_write_json)
    out = tmp_path / "batch_out"
    studio = StudioRunner(workspace_root=tmp_path)
    report = studio.run_batch(
        StudioRunSpec(
            mode="batch_independent",
            inputs=[str(tmp_path / "video.mp4")],
            output_dir=str(out),
            stages=["decup"],
        )
    )
    assert report.ok is True
    assert "batch_report_write_failed" in report.warnings


def test_run_batch_item_exception_records_setup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(studio_runner, "load_workspace_env", lambda: [])

    def failing_run_job(
        self: StudioRunner,
        *args: Any,
        **kwargs: Any,
    ) -> StudioRunReport:
        _ = (self, args, kwargs)
        raise RuntimeError("boom")

    monkeypatch.setattr(StudioRunner, "_run_job", failing_run_job)
    report = StudioRunner(workspace_root=tmp_path).run_batch(
        StudioRunSpec(
            mode="batch_independent",
            inputs=[str(tmp_path / "video.mp4")],
            output_dir=str(tmp_path / "batch_failure"),
            stages=["decup"],
        )
    )
    assert report.ok is False
    assert len(report.items) == 1
    assert report.items[0].stages_failed == ["setup"]
    assert report.items[0].errors[0]["code"] == "RuntimeError"


def test_cli_compare_decup_forwards_auto_approve_clean(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(studio_cli, "load_workspace_env", lambda: [])
    calls: list[dict[str, Any]] = []

    def fake_compare(*args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append({"args": args, "kwargs": kwargs})
        return {"ok": True, "engines": {}}

    monkeypatch.setattr(studio_cli, "compare_decup", fake_compare)
    rc = studio_cli.main(
        [
            "compare-decup",
            "v.mp4",
            "--output-dir",
            "out",
            "--auto-approve-clean",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["ok"] is True
    assert calls[0]["args"] == ("v.mp4", "out")
    assert calls[0]["kwargs"]["auto_approve_clean"] is True

    rc = studio_cli.main(["compare-decup", "v.mp4", "--output-dir", "out"])
    assert rc == 0
    assert calls[1]["kwargs"]["auto_approve_clean"] is False


def test_top_level_compare_decup_forwards_auto_approve_clean(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_compare(
        self: StudioRunner,
        video_path: str,
        output_dir: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        _ = (self, video_path, output_dir)
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr(StudioRunner, "compare_decup", fake_compare)
    assert studio_runner.compare_decup(
        "v.mp4",
        tmp_path / "out",
        auto_approve_clean=True,
    ) == {"ok": True}
    assert captured["auto_approve_clean"] is True


def test_compare_decup_rejects_invalid_aspect_preset(tmp_path: Path) -> None:
    worker_calls: list[Any] = []

    def fake_worker(*args: Any, **kwargs: Any) -> dict[str, Any]:
        worker_calls.append((args, kwargs))
        return {}

    studio = StudioRunner(worker_runner=fake_worker)
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="invalid_aspect_preset"):
        studio.compare_decup(
            tmp_path / "v.mp4",
            out,
            aspect_preset="4:3",
        )
    assert worker_calls == []
    assert not out.exists()

    top_out = tmp_path / "top_out"
    with pytest.raises(ValueError, match="invalid_aspect_preset"):
        studio_runner.compare_decup(
            tmp_path / "v.mp4",
            top_out,
            aspect_preset="4:3",
            runner=fake_worker,
        )
    assert worker_calls == []
    assert not top_out.exists()


def test_cli_render_single_report_normalizes_empty_validation_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    final_path = tmp_path / "video_final.kdenlive"
    job_path = tmp_path / "job_state.json"
    final_path.write_text("<mlt/>", encoding="utf-8")
    job_path.write_text("{}", encoding="utf-8")
    report_path = tmp_path / "final_validation_report.json"

    def fake_validate(*args: Any, **kwargs: Any) -> dict[str, Any]:
        _ = (args, kwargs)
        return {
            "ok": False,
            "errors": [],
            "warnings": [],
            "report_path": str(report_path),
        }

    def fail_render(*args: Any, **kwargs: Any) -> Any:
        _ = (args, kwargs)
        raise AssertionError("render must not run after validation failure")

    monkeypatch.setattr(studio_cli, "validate_final_project", fake_validate)
    monkeypatch.setattr(studio_cli, "render_kdenlive_mp4", fail_render)
    report = StudioRunReport(
        ok=True,
        mode="single",
        output_dir=str(tmp_path),
        final_kdenlive_path=str(final_path),
        job_state_path=str(job_path),
    )
    studio_cli._render_single_report(report, "preview")
    assert report.ok is False
    assert report.validation["ok"] is False
    assert report.validation["errors"] == ["final_validation_failed"]
    assert report.artifacts["final_validation_report"] == str(report_path)
    assert "finalize" in report.stages_failed
    assert report.errors[0]["code"] == "final_validation_failed"


def test_cli_spec_from_args_preserves_ingest_external_to_vault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in list(os.environ):
        if key.startswith("VF_LLM_"):
            monkeypatch.delenv(key, raising=False)
    spec = studio_cli._spec_from_args(
        argparse.Namespace(
            planner_mode="off",
            ingest_external_to_vault=True,
        )
    )
    assert spec.ingest_external_to_vault is True
    assert spec.model_dump()["ingest_external_to_vault"] is True
    assert spec.model_copy(update={"mode": "single"}).ingest_external_to_vault is True
    source = Path(studio_cli.__file__).read_text(encoding="utf-8")
    assert "object.__setattr__" not in source


def test_cli_main_handles_broken_pipe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(studio_cli, "load_workspace_env", lambda: [])

    def broken_print(payload: Any) -> None:
        _ = payload
        raise BrokenPipeError("closed pipe")

    monkeypatch.setattr(studio_cli, "_print", broken_print)
    monkeypatch.setattr(
        studio_cli,
        "run_doctor",
        lambda **kwargs: {"ok": True, "warnings": []},
    )
    assert studio_cli.main(["doctor"]) == 0

    def failing_doctor(**kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        raise WorkerBridgeError("worker_failed")

    monkeypatch.setattr(studio_cli, "run_doctor", failing_doctor)
    assert studio_cli.main(["doctor"]) == 0


def test_media_probe_cache_is_bounded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert studio_runner._MEDIA_PROBE_CACHE_LIMIT == 512
    monkeypatch.setattr(studio_runner, "_MEDIA_PROBE_CACHE_LIMIT", 3)
    monkeypatch.setattr(
        studio_runner,
        "probe_media",
        lambda path: {"path": str(path), "probed": True},
    )
    studio = StudioRunner(workspace_root=tmp_path)
    files = []
    for index in range(5):
        path = tmp_path / f"probe_{index}.mp4"
        path.write_bytes(f"content-{index}".encode())
        files.append(path)
        assert studio._probe_cached(path)["probed"] is True
    assert len(studio._media_probe_cache) == 3
    cached_paths = {key[0] for key in studio._media_probe_cache}
    assert str(files[0].resolve()) not in cached_paths
    assert str(files[4].resolve()) in cached_paths


def test_run_job_clears_job_inputs_guard_in_finally(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")
    out = tmp_path / "job_out"
    studio = StudioRunner(workspace_root=tmp_path)
    observed_guard: list[int] = []

    def fake_decup_stage(
        self: StudioRunner,
        **kwargs: Any,
    ) -> Path:
        output_dir = Path(kwargs["output_dir"])
        self._register_job_inputs(
            output_dir / "_dados" / "state" / "job_state.json",
            [MediaInputSpec(path=str(video))],
        )
        observed_guard.append(len(self._job_inputs_guard))
        raise studio_runner.StageFailure("decup", "simulated", "boom")

    monkeypatch.setattr(StudioRunner, "_run_decup_stage", fake_decup_stage)
    spec = StudioRunSpec(
        inputs=[str(video)],
        output_dir=str(out),
        stages=["decup"],
        planner_mode="off",
    )
    report = studio._run_job(
        spec,
        output_dir=out,
        inputs=spec.inputs,
        mode="single",
    )
    assert observed_guard and observed_guard[0] > 0
    assert report.ok is False
    assert studio._job_inputs_guard == {}


def test_run_job_records_unreadable_existing_job_state_warning(
    tmp_path: Path,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")
    out = tmp_path / "unreadable_out"
    state_dir = out / "_dados" / "state"
    state_dir.mkdir(parents=True)
    (state_dir / "job_state.json").write_text("{not-json", encoding="utf-8")
    studio = StudioRunner(workspace_root=tmp_path)
    spec = StudioRunSpec(
        inputs=[str(video)],
        output_dir=str(out),
        stages=[],
        planner_mode="off",
    )
    report = studio._run_job(
        spec,
        output_dir=out,
        inputs=spec.inputs,
        mode="single",
    )
    assert "existing_job_state_unreadable" in report.warnings
