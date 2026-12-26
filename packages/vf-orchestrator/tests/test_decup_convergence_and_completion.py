"""Fase 4: convergência de decupagem e garantia de conclusão do pipeline."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test_orchestrator_modes import (
    FakeWorkerRunner,
    _copy_media,
    _make_template_media,
)
from vf_core.contracts import JobState, read_json_model, write_json_atomic
from vf_core.decup_protocol import DecupResult
from vf_orchestrator import cli as studio_cli
from vf_orchestrator import mcp_server as studio_mcp
from vf_orchestrator.models import StudioRunSpec
from vf_orchestrator.runner import StudioRunner


@pytest.fixture(scope="module")
def media_templates(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("vf_decup_convergence_media")
    return _make_template_media(root)


_FULL_STAGES = [
    "decup",
    "broll",
    "mograph",
    "audio",
    "captions",
    "finalize",
]


class BestEffortFakeWorkerRunner(FakeWorkerRunner):
    """Worker fake exposing stalled verify + opt-in best-effort export."""

    def __init__(
        self,
        *,
        broll_asset: Path,
        music_asset: Path,
        sfx_asset: Path,
        best_effort_result: str = "ok",
    ) -> None:
        super().__init__(
            broll_asset=broll_asset,
            music_asset=music_asset,
            sfx_asset=sfx_asset,
        )
        self.best_effort_result = best_effort_result
        self.needs_review_requests: list[dict[str, Any]] = []
        self.best_effort_requests: list[dict[str, Any]] = []

    @staticmethod
    def _write_review_plan(
        work_dir: Path,
        reasons: list[str],
        signature: str,
    ) -> Path:
        plan_path = work_dir / "cut_plan.json"
        write_json_atomic(
            plan_path,
            {
                "verify_passed": False,
                "blocking_reasons": reasons,
                "plan_signature": signature,
                "residual_repetitions": [],
                "verify_summary": {
                    "plan_signature": signature,
                    "dead_silences_count": (
                        1
                        if any("dead_silences" in item for item in reasons)
                        else 0
                    ),
                    "dead_silences": [],
                    "heard_repetitions_count": 0,
                    "heard_repetitions": [],
                },
            },
        )
        return plan_path

    def _handle_decup(self, binary: str, args: list[str]) -> dict[str, Any]:
        request_path = Path(self._arg(args, "--request-json"))
        request = json.loads(request_path.read_text(encoding="utf-8"))
        engine = str(request.get("engine") or "")
        work_dir = Path(request["work_dir"])
        work_dir.mkdir(parents=True, exist_ok=True)
        if request.get("allow_best_effort_export") is True:
            self.best_effort_requests.append(request)
            previous_attempts = self.verify_fail_attempts
            previous_failures = self.decup_verify_failures
            self.verify_fail_attempts = 0
            self.decup_verify_failures = 0
            try:
                payload = super()._handle_decup(binary, args)
            finally:
                self.verify_fail_attempts = previous_attempts
                self.decup_verify_failures = previous_failures
            reasons = ["verify_not_passed", "dead_silences=1"]
            plan_path = self._write_review_plan(
                work_dir,
                reasons,
                "stagnated-best-effort",
            )
            payload.update(
                {
                    "best_effort_export": True,
                    "convergence_status": "best_effort_export",
                    "blocking_reasons": reasons,
                    "plan_path": str(plan_path),
                    "review_summary": {
                        "blocking_reasons": reasons,
                        "best_effort_export": True,
                        "stagnated": True,
                    },
                }
            )
            if self.best_effort_result == "empty_base":
                base_raw = str(payload.get("base_timeline_path") or "")
                base_path = Path(base_raw)
                if base_path.is_file():
                    base_payload = json.loads(
                        base_path.read_text(encoding="utf-8")
                    )
                    base_payload["edited_duration_sec"] = 0.0
                    write_json_atomic(base_path, base_payload)
            return payload
        self.needs_review_requests.append(request)
        attempt = len(self.needs_review_requests)
        reasons = ["verify_not_passed", "dead_silences=1"]
        signature = f"review-signature-{attempt}"
        plan_path = self._write_review_plan(work_dir, reasons, signature)
        result = DecupResult(
            ok=True,
            engine=engine,  # type: ignore[arg-type]
            status="needs_review",
            job_state_path="",
            base_timeline_path="",
            edited_transcript_path="",
            aligned_words_path="",
            audio_envelope_path="",
            kdenlive_path="",
            metrics={},
            error_code="",
            blocking_reasons=reasons,
            plan_path=str(plan_path),
            review_summary={
                "blocking_reasons": reasons,
                "plan_signature": signature,
            },
            convergence_status="needs_review",
        )
        self.decup_requests.append(request)
        return result.model_dump(mode="json")


def test_decup_converges_on_third_attempt_without_warnings(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        verify_fail_attempts=2,
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(tmp_path / "converged_out"),
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
        )
    )
    assert report.ok is True, report.errors
    assert report.stages_completed == ["decup"]
    assert report.warnings == []
    assert len(fake.decup_requests) == 3
    assert fake.decup_requests[0]["auto_approve_clean"] is False
    assert fake.decup_requests[1]["auto_approve_clean"] is True
    assert fake.decup_requests[2]["auto_approve_clean"] is True
    assert all(
        request.get("allow_best_effort_export") is not True
        for request in fake.decup_requests
    )
    decup_artifacts = report.artifacts["decup"]
    assert decup_artifacts["convergence_attempts"] == 3
    assert decup_artifacts["convergence_warnings"] == []
    assert decup_artifacts["best_effort_export"] is False


def test_decup_stagnation_exports_best_effort_and_completes_pipeline(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = BestEffortFakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "best_effort_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=_FULL_STAGES,
            decup_fail_policy="best_effort_continue",
            decup_max_attempts=4,
        )
    )
    assert report.ok is True, report.errors
    assert report.errors == []
    assert "decup" not in report.stages_failed
    assert set(report.stages_completed) == set(_FULL_STAGES)
    assert report.stages_completed[-1] == "finalize"
    assert len(fake.needs_review_requests) == 4
    assert len(fake.best_effort_requests) == 1
    assert fake.best_effort_requests[0]["allow_best_effort_export"] is True
    best_effort_warning = (
        "decup_best_effort_continued:vf_cut:"
        "verify_not_passed;dead_silences=1"
    )
    assert best_effort_warning in report.warnings
    decup_artifacts = report.artifacts["decup"]
    assert decup_artifacts["best_effort_export"] is True
    assert decup_artifacts["convergence_attempts"] == 4
    assert decup_artifacts["best_effort_warning"] == best_effort_warning
    job = read_json_model(Path(report.job_state_path), JobState)
    assert Path(job.base_timeline_path).is_file()
    assert Path(job.edited_transcript_path).is_file()
    assert Path(report.final_kdenlive_path).is_file()
    assert fake.calls_for("vf-broll", "apply")
    assert fake.calls_for("vf-mograph", "apply")
    assert fake.calls_for("vf-audio", "apply")
    assert fake.calls_for("vf-captions", "generate")


def test_decup_strict_stop_still_aborts_on_needs_review(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        verify_fail_attempts=5,
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(tmp_path / "strict_stop_out"),
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup", "broll", "finalize"],
            decup_fail_policy="strict_stop",
            decup_max_attempts=4,
        )
    )
    assert report.ok is False
    assert report.stages_failed == ["decup"]
    assert report.errors[0]["code"] == "decup_needs_review"
    assert len(fake.decup_requests) == 4
    assert all(
        request.get("allow_best_effort_export") is not True
        for request in fake.decup_requests
    )
    assert not fake.calls_for("vf-broll", "apply")
    assert not any(
        "decup_best_effort_continued" in warning
        for warning in report.warnings
    )


@pytest.mark.parametrize("case", ["missing", "corrupt"])
def test_decup_fatal_input_error_fails_closed_even_best_effort(
    media_templates: dict[str, Path],
    tmp_path: Path,
    case: str,
) -> None:
    media = _copy_media(
        media_templates,
        tmp_path,
        corrupt=case == "corrupt",
    )
    video = media["video"]
    if case == "missing":
        video.unlink()
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(video)],
            output_dir=str(tmp_path / f"fatal_{case}_out"),
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup", "broll", "finalize"],
            decup_fail_policy="best_effort_continue",
            decup_max_attempts=4,
        )
    )
    assert report.ok is False
    assert report.stages_failed == ["decup"]
    assert report.errors
    expected_code = "file_not_found" if case == "missing" else "worker_failed"
    assert report.errors[0]["code"] == expected_code
    assert not any(
        "decup_best_effort_continued" in warning
        for warning in report.warnings
    )
    assert not any(
        request.get("allow_best_effort_export") is True
        for request in fake.decup_requests
    )
    assert not fake.calls_for("vf-broll", "apply")


def test_decup_best_effort_missing_artifacts_fails_closed(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = BestEffortFakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        best_effort_result="empty_base",
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(tmp_path / "empty_export_out"),
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
            decup_fail_policy="best_effort_continue",
            decup_max_attempts=2,
        )
    )
    assert report.ok is False
    assert report.stages_failed == ["decup"]
    assert report.errors[0]["code"] == "decup_export_missing_artifacts"
    details = report.errors[0].get("details")
    assert isinstance(details, dict)
    assert "base_duration_sec" in details
    assert not any(
        "decup_best_effort_continued" in warning
        for warning in report.warnings
    )


def test_spec_cli_and_mcp_expose_decup_failure_policy() -> None:
    spec = StudioRunSpec()
    assert spec.decup_fail_policy == "best_effort_continue"
    assert spec.decup_max_attempts == 4
    strict = StudioRunSpec(
        decup_fail_policy="strict_stop",
        decup_max_attempts=2,
    )
    assert strict.decup_fail_policy == "strict_stop"
    assert strict.decup_max_attempts == 2
    for value in (0, 7, -1, math.nan, math.inf):
        with pytest.raises(ValidationError):
            StudioRunSpec(decup_max_attempts=value)
    with pytest.raises(ValidationError):
        StudioRunSpec(decup_fail_policy="unknown")

    parser = studio_cli.build_parser()
    args = parser.parse_args(
        [
            "run",
            "video.mp4",
            "--decup-fail-policy",
            "strict_stop",
            "--decup-max-attempts",
            "3",
            "--stages",
            "decup",
        ]
    )
    cli_spec = studio_cli._spec_from_args(args)
    assert cli_spec.decup_fail_policy == "strict_stop"
    assert cli_spec.decup_max_attempts == 3
    mcp_spec = studio_mcp._build_spec(
        decup_fail_policy="strict_stop",
        decup_max_attempts=2,
    )
    assert mcp_spec.decup_fail_policy == "strict_stop"
    assert mcp_spec.decup_max_attempts == 2


def test_decup_resume_reconverges_unclean_plan_and_reuses_clean_plan(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    class ResumableBestEffortFakeWorker(BestEffortFakeWorkerRunner):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.converged_on_resume = False

        def _handle_decup(
            self,
            binary: str,
            args: list[str],
        ) -> dict[str, Any]:
            if self.converged_on_resume:
                request_path = Path(self._arg(args, "--request-json"))
                request = json.loads(
                    request_path.read_text(encoding="utf-8")
                )
                if request.get("allow_best_effort_export") is not True:
                    payload = FakeWorkerRunner._handle_decup(
                        self,
                        binary,
                        args,
                    )
                    work_dir = Path(request["work_dir"])
                    work_dir.mkdir(parents=True, exist_ok=True)
                    write_json_atomic(
                        work_dir / "cut_plan.json",
                        {
                            "verify_passed": True,
                            "repetition_gate_passed": True,
                            "export_blocked": False,
                            "blocking_reasons": [],
                            "verify_summary": {
                                "verify_passed": True,
                                "export_blocked": False,
                                "dead_silences_count": 0,
                                "dead_silences": [],
                                "heard_repetitions_count": 0,
                                "heard_repetitions": [],
                            },
                        },
                    )
                    return payload
            return super()._handle_decup(binary, args)

    media = _copy_media(media_templates, tmp_path)
    fake = ResumableBestEffortFakeWorker(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "resume_best_effort_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        decup_engine="vf_cut",
        decup_profile="balanced",
        stages=["decup"],
        decup_fail_policy="best_effort_continue",
        decup_max_attempts=2,
    )
    first = studio.run(spec)
    assert first.ok is True, first.errors
    assert first.artifacts["decup"]["best_effort_export"] is True
    assert any(
        "decup_best_effort_continued" in warning
        for warning in first.warnings
    )
    assert len(fake.needs_review_requests) == 2
    plan_path = (
        out
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "cut_plan.json"
    )
    assert plan_path.is_file()
    assert json.loads(plan_path.read_text(encoding="utf-8"))[
        "verify_passed"
    ] is False

    fake.converged_on_resume = True
    requests_before = len(fake.decup_requests)
    second = studio.run(spec, resume=True, quiet=True)
    assert second.ok is True, second.errors
    assert len(fake.decup_requests) == requests_before + 1
    assert "decup" not in second.stages_reused
    assert "decup" in second.stages_executed
    assert second.artifacts["decup"]["best_effort_export"] is False
    assert not any(
        "decup_best_effort_continued" in warning
        for warning in second.warnings
    )
    assert not any(
        warning.endswith(":resumed") for warning in second.warnings
    )

    third = studio.run(spec, resume=True, quiet=True)
    assert third.ok is True, third.errors
    assert "decup" in third.stages_reused
    assert "decup" not in third.stages_executed

    plan_path.write_text("{corrupt", encoding="utf-8")
    requests_before_corrupt = len(fake.decup_requests)
    fourth = studio.run(spec, resume=True, quiet=True)
    assert fourth.ok is True, fourth.errors
    assert len(fake.decup_requests) == requests_before_corrupt + 1
    assert "decup" not in fourth.stages_reused
    assert "decup" in fourth.stages_executed
