"""Fase 4 tests: doctor, AB decup engine and strict run_summary.json."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test_orchestrator_modes import (
    FakeWorkerRunner,
    _copy_media,
    _make_template_media,
)
from vf_core.cli_bridge import WorkerBridgeError
from vf_core.contracts import MediaInputSpec, read_json_model
from vf_orchestrator import cli as studio_cli
from vf_orchestrator import runner as studio_runner
from vf_orchestrator.models import RunSummary, StudioRunReport, StudioRunSpec
from vf_orchestrator.runner import StudioRunner, run_doctor

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def real_media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("vf_real_run_media")
    return _make_template_media(root)


class SummaryFakeRunner(FakeWorkerRunner):
    """Fake worker CLI with Vault counts and controlled engine failures."""

    def __init__(
        self,
        *,
        broll_asset: Path,
        music_asset: Path,
        sfx_asset: Path,
        fail_audio_once: bool = False,
        fail_engines: set[str] | None = None,
        fail_health_engines: set[str] | None = None,
        vault_counts: dict[str, int] | None = None,
        vault_templates: list[dict[str, Any]] | None = None,
        vault_fail: bool = False,
    ) -> None:
        super().__init__(
            broll_asset=broll_asset,
            music_asset=music_asset,
            sfx_asset=sfx_asset,
            fail_audio_once=fail_audio_once,
        )
        self.fail_engines = set(fail_engines or set())
        self.fail_health_engines = set(fail_health_engines or set())
        self.vault_counts = {
            "video": 0,
            "image": 0,
            "sfx": 0,
            "music": 0,
            **(vault_counts or {}),
        }
        self.vault_templates = list(vault_templates or [])
        self.vault_fail = vault_fail

    def __call__(self, command: list[str], **kwargs: Any) -> Any:
        if (
            len(command) > 5
            and command[4] in self.fail_health_engines
            and command[5] == "health"
        ):
            return {
                "ok": False,
                "error_code": "simulated_health_failure",
                "message": f"{command[4]} health failed",
            }
        return super().__call__(command, **kwargs)

    def _handle_decup(self, binary: str, args: list[str]) -> dict[str, Any]:
        request_path = Path(self._arg(args, "--request-json"))
        request = json.loads(request_path.read_text(encoding="utf-8"))
        engine = str(request.get("engine") or "")
        if engine in self.fail_engines:
            self.decup_requests.append(request)
            raise WorkerBridgeError(
                "worker_failed",
                returncode=1,
                stderr_tail=f"simulated {engine} failure",
            )
        return super()._handle_decup(binary, args)

    def _handle_vault(self, args: list[str]) -> Any:
        subcommand = args[0] if args else ""
        if subcommand == "catalog-enum":
            if self.vault_fail:
                raise WorkerBridgeError(
                    "worker_failed",
                    returncode=1,
                    stderr_tail="simulated vault catalog failure",
                )
            return super()._handle_vault(args)
        if subcommand == "query-json":
            if self.vault_fail:
                raise WorkerBridgeError(
                    "worker_failed",
                    returncode=1,
                    stderr_tail="simulated vault query failure",
                )
            request_path = Path(self._arg(args, "--request-json"))
            request = json.loads(request_path.read_text(encoding="utf-8"))
            media_type = str(request.get("media_type") or "")
            count = int(self.vault_counts.get(media_type, 0))
            results = [
                {
                    "asset_id": index + 1,
                    "media_type": media_type,
                    "file_path": f"/tmp/{media_type}_{index}.bin",
                    "title": f"{media_type}-{index}",
                }
                for index in range(count)
            ]
            return {
                "ok": True,
                "media_type": media_type,
                "search_mode": "lexical",
                "count": len(results),
                "results": results,
                "warnings": [],
            }
        if subcommand == "templates":
            if self.vault_fail:
                raise WorkerBridgeError(
                    "worker_failed",
                    returncode=1,
                    stderr_tail="simulated vault templates failure",
                )
            return list(self.vault_templates)
        return super()._handle_vault(args)


def _make_summary_runner(
    media: dict[str, Path],
    **kwargs: Any,
) -> tuple[StudioRunner, SummaryFakeRunner]:
    fake = SummaryFakeRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        **kwargs,
    )
    return StudioRunner(worker_runner=fake, timeout_sec=30.0), fake


def _healthy_doctor_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    playwright_ok: bool = True,
) -> None:
    monkeypatch.setattr(
        studio_runner,
        "base_media_health",
        lambda work_dir="": {
            "ok": True,
            "ffmpeg": "/usr/bin/ffmpeg",
            "ffprobe": "/usr/bin/ffprobe",
            "melt_path": "/usr/bin/melt",
            "melt_ok": True,
            "nvenc": {"available": True},
        },
    )
    monkeypatch.setattr(
        studio_runner,
        "_playwright_available",
        lambda: playwright_ok,
    )


def test_run_summary_schema_is_strict() -> None:
    assert RunSummary.model_config.get("extra") == "forbid"
    summary = RunSummary()
    assert summary.schema_version == 1
    with pytest.raises(ValidationError):
        RunSummary.model_validate({"unknown_field": True})


def test_doctor_ok_reports_environment_engines_and_exact_vault_counts(
    real_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _healthy_doctor_env(monkeypatch)
    fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        vault_counts={"video": 2, "image": 1, "sfx": 3, "music": 2},
        vault_templates=[{"slug": "tpl-a"}, {"slug": "tpl-b"}],
    )
    payload = run_doctor(workspace_root=ROOT, runner=fake)
    assert payload["ok"] is True
    assert payload["ffmpeg_ok"] is True
    assert payload["ffprobe_ok"] is True
    assert payload["melt_ok"] is True
    assert payload["nvenc_available"] is True
    assert payload["playwright_ok"] is True
    assert set(payload["decup_engines"]) == {"vf_cut", "vf_decup"}
    assert payload["decup_engines"]["vf_cut"]["ok"] is True
    assert payload["decup_engines"]["vf_decup"]["ok"] is True
    assert payload["vault"]["available"] is True
    assert Path(payload["vault"]["data_dir"]).is_absolute()
    assert payload["vault"]["approved_counts"] == {
        "video": 2,
        "image": 1,
        "sfx": 3,
        "music": 2,
        "templates": 2,
    }
    assert payload["warnings"] == []
    assert payload["fix_hints"] == {}


def test_doctor_structured_failure_reports_missing_tools_and_engine(
    real_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        studio_runner,
        "base_media_health",
        lambda work_dir="": {
            "ok": False,
            "ffmpeg": "",
            "ffprobe": "",
            "melt_path": "",
            "melt_ok": False,
            "nvenc": {"available": False},
        },
    )
    monkeypatch.setattr(
        studio_runner,
        "_playwright_available",
        lambda: False,
    )
    fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        fail_health_engines={"vf-decup"},
        vault_counts={"video": 1, "image": 1, "sfx": 1, "music": 1},
        vault_templates=[{"slug": "tpl-a"}],
    )
    payload = run_doctor(workspace_root=ROOT, runner=fake)
    assert payload["ok"] is False
    assert payload["ffmpeg_ok"] is False
    assert payload["ffprobe_ok"] is False
    assert payload["melt_ok"] is False
    assert payload["nvenc_available"] is False
    assert payload["playwright_ok"] is False
    assert payload["decup_engines"]["vf_cut"]["ok"] is True
    assert payload["decup_engines"]["vf_decup"]["ok"] is False
    assert (
        payload["decup_engines"]["vf_decup"]["details"]["error_code"]
        == "simulated_health_failure"
    )
    for warning in (
        "ffmpeg_not_found",
        "ffprobe_not_found",
        "melt_not_found",
        "playwright_not_found",
        "decup_engine_failed:vf_decup",
    ):
        assert warning in payload["warnings"]
        assert payload["fix_hints"][warning]
    assert "decup_engine_failed:vf_cut" not in payload["warnings"]


def test_doctor_handles_empty_and_partial_vault_without_crashing(
    real_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _healthy_doctor_env(monkeypatch)
    empty_fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
    )
    empty_payload = run_doctor(workspace_root=ROOT, runner=empty_fake)
    assert empty_payload["ok"] is True
    assert empty_payload["vault"]["available"] is True
    assert empty_payload["vault"]["approved_counts"] == {
        "video": 0,
        "image": 0,
        "sfx": 0,
        "music": 0,
        "templates": 0,
    }
    for media_type in ("video", "image", "sfx", "music", "templates"):
        warning = f"vault_no_approved_{media_type}"
        assert warning in empty_payload["warnings"]
        assert "vault-ui" in empty_payload["fix_hints"][warning]

    partial_fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        vault_counts={"video": 1, "image": 1},
        vault_templates=[{"slug": "tpl-a"}],
    )
    partial_payload = run_doctor(workspace_root=ROOT, runner=partial_fake)
    assert partial_payload["ok"] is True
    assert partial_payload["vault"]["approved_counts"] == {
        "video": 1,
        "image": 1,
        "sfx": 0,
        "music": 0,
        "templates": 1,
    }
    assert partial_payload["warnings"] == [
        "vault_no_approved_sfx",
        "vault_no_approved_music",
    ]
    assert "vault_no_approved_video" not in partial_payload["warnings"]

    unavailable_fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        vault_fail=True,
    )
    unavailable = run_doctor(workspace_root=ROOT, runner=unavailable_fake)
    assert unavailable["ok"] is False
    assert unavailable["vault"]["available"] is False
    assert unavailable["vault"]["approved_counts"]["sfx"] == 0
    assert "vault_unavailable" in unavailable["warnings"]
    assert "vault_unavailable" in unavailable["fix_hints"]


def test_cli_doctor_prints_json_and_propagates_ok_exit(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, Any] = {}

    def fake_doctor(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"ok": True, "warnings": []}

    monkeypatch.setattr(studio_cli, "run_doctor", fake_doctor)
    rc = studio_cli.main(["doctor", "--json", "--data-dir", "custom-data"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert captured["data_dir"] == "custom-data"

    monkeypatch.setattr(
        studio_cli,
        "run_doctor",
        lambda **kwargs: {"ok": False, "error_code": "doctor_failed"},
    )
    assert studio_cli.main(["doctor"]) == 1


def test_single_run_emits_strict_atomic_run_summary_and_qa_warning(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    monkeypatch.setattr(
        studio_runner,
        "generate_qa_contact_sheet",
        lambda *args, **kwargs: {
            "ok": False,
            "error_code": "melt_not_found",
        },
    )
    studio, fake = _make_summary_runner(media)
    out = tmp_path / "single_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug="youtube",
        decup_engine="vf_cut",
        decup_profile="balanced",
        aspect_preset="landscape_16_9",
        stages=[
            "decup",
            "broll",
            "mograph",
            "audio",
            "captions",
            "finalize",
        ],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    summary_path = out / "run_summary.json"
    assert summary_path.is_file()
    assert report.run_summary_path == str(summary_path.resolve())
    assert not list(out.glob("*.tmp"))
    assert not list(out.glob(".*.tmp"))
    raw = json.loads(summary_path.read_text(encoding="utf-8"))
    summary = read_json_model(summary_path, RunSummary)
    assert summary.schema_version == 1
    assert summary.ok is True
    assert summary.mode == "single"
    assert summary.recipe == "youtube"
    assert summary.failed_stage == ""
    assert summary.error_code == ""
    assert summary.decup_engine == "vf_cut"
    assert summary.decup_profile == "balanced"
    assert summary.aspect_preset == "landscape_16_9"
    assert raw["counts"] == {
        "cuts": 2,
        "broll_vault": 1,
        "broll_external": 0,
        "mograph": 1,
        "captions_chunks": 1,
        "sfx": 1,
        "music": 1,
    }
    assert summary.validation_ok is True
    assert summary.validation_errors == []
    assert "qa_sheet_skipped_melt_missing" in summary.warnings
    assert summary.artifacts["kdenlive_path"] == report.final_kdenlive_path
    assert Path(summary.artifacts["kdenlive_path"]).is_file()
    assert summary.artifacts["dashboard_path"] == report.dashboard_path
    assert Path(summary.artifacts["dashboard_path"]).is_file()
    assert summary.artifacts["qa_contact_sheet_path"] == ""
    assert summary.artifacts["preview_mp4_path"] == ""
    assert summary.artifacts["ab_benchmark_html_path"] == ""
    for stage in (
        "decup",
        "broll",
        "mograph",
        "audio",
        "captions",
        "finalize",
        "total",
    ):
        assert stage in summary.timings_sec
        assert summary.timings_sec[stage] >= 0.0
    assert len(fake.decup_requests) == 1
    with pytest.raises(ValidationError):
        RunSummary.model_validate({**raw, "extra_field": 1})


def test_run_summary_written_on_mid_pipeline_failure(
    real_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    studio, _fake = _make_summary_runner(media, fail_audio_once=True)
    out = tmp_path / "failure_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="vf_cut",
            stages=[
                "decup",
                "broll",
                "mograph",
                "audio",
                "captions",
                "finalize",
            ],
        )
    )
    assert report.ok is False
    assert report.stages_failed == ["audio"]
    summary_path = out / "run_summary.json"
    assert summary_path.is_file()
    summary = read_json_model(summary_path, RunSummary)
    assert summary.ok is False
    assert summary.failed_stage == "audio"
    assert summary.error_code == "worker_failed"
    assert summary.validation_ok is False
    assert "audio" in summary.timings_sec
    assert "total" in summary.timings_sec


def test_ab_mode_runs_isolated_engines_and_continues_with_primary(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    monkeypatch.setattr(
        studio_runner,
        "generate_qa_contact_sheet",
        lambda *args, **kwargs: {
            "ok": False,
            "error_code": "melt_not_found",
        },
    )
    fake = SummaryFakeRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        fail_engines={"vf_decup"},
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "ab_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="ab",
            ab_primary="vf_cut",
            stages=[
                "decup",
                "broll",
                "mograph",
                "audio",
                "captions",
                "finalize",
            ],
        )
    )
    assert report.ok is True, report.errors
    assert report.decup_engine == "ab"
    assert report.artifacts["decup"]["engine"] == "vf_cut"
    assert [item["engine"] for item in fake.decup_requests] == [
        "vf_cut",
        "vf_decup",
    ]
    engine_dirs = {Path(item["output_dir"]).name for item in fake.decup_requests}
    assert engine_dirs == {"cut", "decup"}
    for request in fake.decup_requests:
        assert (out / "ab_benchmark") in Path(request["output_dir"]).parents
    benchmark_html = out / "ab_benchmark" / "decup_comparison.html"
    benchmark_json = out / "ab_benchmark" / "decup_comparison.json"
    assert benchmark_html.is_file()
    assert benchmark_json.is_file()
    benchmark_payload = json.loads(benchmark_json.read_text(encoding="utf-8"))
    assert benchmark_payload["engines"]["vf_decup"]["ok"] is False
    assert benchmark_payload["engines"]["vf_cut"]["ok"] is True
    summary = read_json_model(out / "run_summary.json", RunSummary)
    assert summary.ok is True
    assert summary.decup_engine == "ab"
    assert summary.artifacts["ab_benchmark_html_path"] == str(
        benchmark_html.resolve()
    )
    assert any(
        warning.startswith("ab_engine_failed:vf_decup")
        for warning in summary.warnings
    )
    assert summary.counts["cuts"] == 2
    assert Path(summary.artifacts["kdenlive_path"]).is_file()


def test_ab_mode_respects_vf_decup_primary_when_other_engine_fails(
    real_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    fake = SummaryFakeRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        fail_engines={"vf_cut"},
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "ab_decup_primary_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="ab",
            ab_primary="vf_decup",
            stages=["decup"],
        )
    )
    assert report.ok is True, report.errors
    assert report.artifacts["decup"]["engine"] == "vf_decup"
    summary = read_json_model(out / "run_summary.json", RunSummary)
    assert summary.ok is True
    assert summary.decup_engine == "ab"
    assert summary.counts["cuts"] == 3
    assert any(
        warning.startswith("ab_engine_failed:vf_cut")
        for warning in summary.warnings
    )


def test_ab_mode_both_engines_failing_is_fail_closed(
    real_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    fake = SummaryFakeRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        fail_engines={"vf_cut", "vf_decup"},
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "ab_both_fail_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="ab",
            stages=["decup"],
        )
    )
    assert report.ok is False
    assert report.stages_failed == ["decup"]
    assert report.errors
    assert report.errors[0]["stage"] == "decup"
    summary = read_json_model(out / "run_summary.json", RunSummary)
    assert summary.ok is False
    assert summary.failed_stage == "decup"
    assert summary.error_code != ""
    assert any(
        warning.startswith("ab_engine_failed:vf_cut")
        for warning in summary.warnings
    )
    assert any(
        warning.startswith("ab_engine_failed:vf_decup")
        for warning in summary.warnings
    )


def test_cli_run_wires_ab_options_and_returns_failure_exit(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, Any] = {}

    def fake_run_studio(
        spec: StudioRunSpec,
        **kwargs: Any,
    ) -> StudioRunReport:
        captured["spec"] = spec
        return StudioRunReport(ok=True, mode=spec.mode)

    monkeypatch.setattr(studio_cli, "run_studio", fake_run_studio)
    monkeypatch.setattr(
        studio_cli,
        "refresh_run_summary",
        lambda report: report.run_summary_path,
    )
    rc = studio_cli.main(
        [
            "run",
            str(real_media["video"]),
            "--output-dir",
            str(tmp_path / "cli_out"),
            "--decup-engine",
            "ab",
            "--ab-primary",
            "vf_decup",
        ]
    )
    assert rc == 0
    spec = captured["spec"]
    assert spec.decup_engine == "ab"
    assert spec.ab_primary == "vf_decup"
    assert json.loads(capsys.readouterr().out)["ok"] is True

    monkeypatch.setattr(
        studio_cli,
        "run_studio",
        lambda spec, **kwargs: StudioRunReport(
            ok=False,
            mode=spec.mode,
            decup_engine=spec.decup_engine,
            stages_failed=["decup"],
            errors=[
                {
                    "stage": "decup",
                    "code": "ab_primary_failed",
                    "message": "both engines failed",
                }
            ],
        ),
    )
    rc_fail = studio_cli.main(
        [
            "run",
            str(real_media["video"]),
            "--output-dir",
            str(tmp_path / "cli_fail_out"),
            "--decup-engine",
            "ab",
        ]
    )
    assert rc_fail == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure["ok"] is False
    assert failure["error_code"] == "ab_primary_failed"


def test_preview_render_only_when_valid_and_refreshes_run_summary(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    monkeypatch.setattr(
        studio_runner,
        "generate_qa_contact_sheet",
        lambda *args, **kwargs: {
            "ok": False,
            "error_code": "melt_not_found",
        },
    )
    studio, _fake = _make_summary_runner(media)
    out = tmp_path / "preview_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="vf_cut",
            stages=[
                "decup",
                "broll",
                "mograph",
                "audio",
                "captions",
                "finalize",
            ],
        )
    )
    assert report.ok is True, report.errors
    rendered: list[tuple[Path, Path, str]] = []

    def fake_render(
        final_path: Path,
        output_mp4: Path,
        *,
        mode: str = "final",
    ) -> dict[str, Any]:
        rendered.append((Path(final_path), Path(output_mp4), mode))
        return {
            "project_path": str(final_path),
            "output_path": str(output_mp4),
            "mode": mode,
        }

    monkeypatch.setattr(studio_cli, "render_kdenlive_mp4", fake_render)
    preview_report = studio_cli._apply_render_mode(
        report.model_copy(deep=True),
        "preview",
    )
    assert preview_report.ok is True, preview_report.errors
    studio_cli.refresh_run_summary(preview_report)
    preview_summary = read_json_model(out / "run_summary.json", RunSummary)
    assert preview_summary.ok is True
    assert preview_summary.validation_ok is True
    assert preview_summary.artifacts["preview_mp4_path"] == str(
        (out / "video_preview.mp4").resolve()
    )
    assert rendered and rendered[0][2] == "preview"

    rendered.clear()
    monkeypatch.setattr(
        studio_cli,
        "validate_final_project",
        lambda *args, **kwargs: {
            "ok": False,
            "errors": ["broken_project"],
            "warnings": [],
        },
    )
    invalid_report = studio_cli._apply_render_mode(
        report.model_copy(deep=True),
        "preview",
    )
    assert invalid_report.ok is False
    assert rendered == []
    studio_cli.refresh_run_summary(invalid_report)
    invalid_summary = read_json_model(out / "run_summary.json", RunSummary)
    assert invalid_summary.ok is False
    assert invalid_summary.failed_stage == "finalize"
    assert invalid_summary.error_code == "final_validation_failed"
    assert invalid_summary.validation_ok is False
    assert invalid_summary.validation_errors == ["broken_project"]
    assert invalid_summary.artifacts["preview_mp4_path"] == ""


def test_batch_multi_and_short_modes_emit_run_summary(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        studio_runner,
        "generate_qa_contact_sheet",
        lambda *args, **kwargs: {
            "ok": False,
            "error_code": "melt_not_found",
        },
    )
    media = _copy_media(real_media, tmp_path / "media")
    second_video = media["video"].with_name("video_dois.mp4")
    shutil.copyfile(media["video"], second_video)
    studio, _fake = _make_summary_runner(media)

    batch_out = tmp_path / "batch_out"
    batch_report = studio.run(
        StudioRunSpec(
            mode="batch_independent",
            inputs=[str(media["video"]), str(second_video)],
            output_dir=str(batch_out),
            stages=["decup", "broll", "finalize"],
        )
    )
    assert batch_report.ok is True, batch_report.errors
    batch_summary = read_json_model(batch_out / "run_summary.json", RunSummary)
    assert batch_summary.ok is True
    assert batch_summary.mode == "batch_independent"
    assert batch_summary.counts["cuts"] == 4
    assert batch_summary.counts["broll_vault"] == 2
    for item in batch_report.items:
        item_summary_path = Path(item.output_dir) / "run_summary.json"
        assert item_summary_path.is_file()
        item_summary = read_json_model(item_summary_path, RunSummary)
        assert item_summary.ok is True
        assert item_summary.mode == "single"

    multi_out = tmp_path / "multi_out"
    multi_report = studio.run(
        StudioRunSpec(
            mode="multi_source",
            inputs=[
                MediaInputSpec(path=str(media["video"]), role="a_roll"),
                MediaInputSpec(path=str(media["music"]), role="audio_narrator"),
            ],
            output_dir=str(multi_out),
            stages=["decup"],
        )
    )
    assert multi_report.ok is True, multi_report.errors
    multi_summary = read_json_model(multi_out / "run_summary.json", RunSummary)
    assert multi_summary.ok is True
    assert multi_summary.mode == "multi_source"
    assert multi_summary.counts["cuts"] == 2

    standalone_out = tmp_path / "short_standalone_out"
    standalone_report = studio.run(
        StudioRunSpec(
            mode="short_standalone",
            inputs=[str(media["video"])],
            output_dir=str(standalone_out),
            decup_engine="vf_cut",
            stages=["decup"],
        )
    )
    assert standalone_report.ok is True, standalone_report.errors
    standalone_summary = read_json_model(
        standalone_out / "run_summary.json",
        RunSummary,
    )
    assert standalone_summary.ok is True
    assert standalone_summary.mode == "short_standalone"
    assert standalone_summary.counts["cuts"] == 2
    assert "decup" in standalone_summary.timings_sec

    short_out = tmp_path / "short_from_long_out"
    short_report = studio.run(
        StudioRunSpec(
            mode="short_from_long",
            source_job_state=str(standalone_report.job_state_path),
            output_dir=str(short_out),
            channel_profile="default",
            stages=["shorts", "mograph"],
            short_windows=[
                {
                    "start_sec": 0.1,
                    "end_sec": 0.8,
                    "layout": "full_face",
                    "short_name": "short_01",
                }
            ],
        )
    )
    assert short_report.ok is True, short_report.errors
    short_summary = read_json_model(short_out / "run_summary.json", RunSummary)
    assert short_summary.ok is True
    assert short_summary.mode == "short_from_long"
    assert "shorts" in short_summary.timings_sec
    assert "mograph" in short_summary.timings_sec
    assert short_summary.counts["cuts"] == 2
    assert Path(short_summary.artifacts["kdenlive_path"]).is_file()
