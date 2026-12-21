"""Contract tests for the unified decup protocol and CLI dispatcher."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vf_core import decup_protocol
from vf_core.cli_bridge import WorkerBridgeError
from vf_core.decup_protocol import (
    DECUP_PROFILE_PRESETS,
    DecupHealth,
    DecupRequest,
    DecupResult,
    dispatch_decup_cli,
)


def _request(
    engine: str = "vf_cut",
    video_path: str = "/tmp/video.mp4",
    **overrides: object,
) -> DecupRequest:
    payload: dict[str, object] = {
        "engine": engine,
        "video_path": video_path,
        "work_dir": "/tmp/work",
        "output_dir": "/tmp/out",
    }
    payload.update(overrides)
    return DecupRequest.model_validate(payload)


def _result_payload(
    engine: str = "vf_cut",
    root: Path | None = None,
) -> dict[str, object]:
    out = root if root is not None else Path("/tmp/out")
    work = root / "work" if root is not None else Path("/tmp/work")
    state = out / "_dados" / "state"
    payload: dict[str, object] = {
        "ok": True,
        "engine": engine,
        "status": "completed",
        "job_state_path": str(state / "video_job_state.json"),
        "base_timeline_path": str(state / "video_base_timeline.json"),
        "edited_transcript_path": str(state / "video_edited_transcript.json"),
        "aligned_words_path": str(work / "aligned_words.json"),
        "audio_envelope_path": str(state / "video_audio_envelope.json"),
        "kdenlive_path": str(out / "video_final.kdenlive"),
        "metrics": {
            "source_duration_sec": 16.0,
            "edited_duration_sec": 12.5,
            "removed_sec": 3.5,
            "cut_count": 2,
            "speech_ratio": 0.78125,
            "segment_count": 4,
            "kept_word_count": 42,
        },
        "error_code": "",
    }
    if root is not None:
        state.mkdir(parents=True, exist_ok=True)
        work.mkdir(parents=True, exist_ok=True)
        for key in (
            "job_state_path",
            "base_timeline_path",
            "edited_transcript_path",
            "aligned_words_path",
            "audio_envelope_path",
        ):
            Path(str(payload[key])).write_text("{}", encoding="utf-8")
        Path(str(payload["kdenlive_path"])).write_text(
            "<mlt/>",
            encoding="utf-8",
        )
    return payload


def test_profile_presets_map_to_expected_engine_parameters() -> None:
    assert DECUP_PROFILE_PRESETS == {
        "conservative": {"aggressiveness": "relaxed", "cut_mode": "hard"},
        "balanced": {"aggressiveness": "balanced", "cut_mode": "hard"},
        "aggressive": {"aggressiveness": "tight", "cut_mode": "hard"},
    }


def test_decup_request_defaults_and_strict_validation() -> None:
    request = _request()
    assert request.engine == "vf_cut"
    assert request.profile == "balanced"
    assert request.aspect_preset == "landscape_16_9"
    assert request.glossary == []
    assert request.targets == ["kdenlive"]
    assert request.auto_approve_clean is False
    assert request.update_mode == "merge"

    custom = _request(
        engine="vf_decup",
        profile="aggressive",
        aspect_preset="portrait_9_16",
        glossary=["OpenCode"],
        targets=["kdenlive", "preview"],
        auto_approve_clean=True,
        update_mode="replace",
    )
    assert custom.engine == "vf_decup"
    assert custom.profile == "aggressive"
    assert custom.aspect_preset == "portrait_9_16"
    assert custom.glossary == ["OpenCode"]
    assert custom.targets == ["kdenlive", "preview"]
    assert custom.auto_approve_clean is True
    assert custom.update_mode == "replace"

    with pytest.raises(ValidationError):
        _request(engine="other")
    with pytest.raises(ValidationError):
        _request(profile="unknown")
    with pytest.raises(ValidationError):
        _request(aspect_preset="portrait")
    with pytest.raises(ValidationError):
        _request(targets=["youtube"])
    with pytest.raises(ValidationError):
        _request(update_mode="append")
    with pytest.raises(ValidationError):
        _request(unexpected_field=True)


def test_decup_result_is_strict_and_roundtrips() -> None:
    result = DecupResult.model_validate(_result_payload())
    assert result.ok is True
    assert result.status == "completed"
    assert result.engine == "vf_cut"
    assert result.review_summary == {}
    assert DecupResult.model_validate_json(result.model_dump_json()) == result

    reviewed = DecupResult.model_validate(
        {
            **_result_payload(),
            "blocking_reasons": ["verify_not_passed"],
            "plan_path": "/tmp/out/cut_plan.json",
            "verify_report_path": "/tmp/out/verify_report.json",
            "review_summary": {
                "blocking_reasons": ["verify_not_passed"],
                "residual_repetitions_count": 2,
                "heard_repetitions_count": 1,
                "destructive_warnings_count": 0,
                "top_pending_clips": [
                    {"clip_id": 7, "reason": "internal_restart"}
                ],
                "artifacts": {
                    "cut_plan_path": "/tmp/out/cut_plan.json",
                    "verify_report_path": "/tmp/out/verify_report.json",
                    "verify_script_path": "/tmp/out/verify_script.md",
                },
            },
        }
    )
    assert reviewed.review_summary["residual_repetitions_count"] == 2
    assert DecupResult.model_validate_json(
        reviewed.model_dump_json()
    ) == reviewed

    failed = DecupResult.model_validate(
        {
            **_result_payload(),
            "ok": False,
            "status": "failed",
            "metrics": {},
            "error_code": "file_not_found",
        }
    )
    assert failed.error_code == "file_not_found"

    with pytest.raises(ValidationError):
        DecupResult.model_validate({**_result_payload(), "status": "unknown"})
    with pytest.raises(ValidationError):
        DecupResult.model_validate({**_result_payload(), "metrics": {"bad": "x"}})
    with pytest.raises(ValidationError):
        DecupResult.model_validate({**_result_payload(), "extra_field": 1})
    with pytest.raises(ValidationError):
        DecupResult.model_validate({**_result_payload(), "review_summary": "x"})
    with pytest.raises(ValidationError):
        DecupResult.model_validate({"ok": True, "engine": "vf_cut"})


def test_decup_health_contract() -> None:
    health = DecupHealth(ok=True, engine="vf_cut")
    assert health.version == ""
    assert health.protocol_version == "1.0"
    assert health.details == {}
    with pytest.raises(ValidationError):
        DecupHealth(ok=True, engine="invalid")


@pytest.mark.parametrize(
    ("engine", "project_dir", "binary"),
    [
        ("vf_cut", "vf-cut", "vf-cut"),
        ("vf_decup", "vf-decup", "vf-decup"),
    ],
)
def test_dispatch_decup_cli_builds_command_and_parses_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    engine: str,
    project_dir: str,
    binary: str,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake video")
    request = _request(engine=engine, video_path=str(video))
    captured: dict[str, object] = {}
    payload = _result_payload(engine, tmp_path)
    expected = DecupResult.model_validate(payload)

    def fake_run_worker_json(command: list[str], **kwargs: object) -> dict[str, object]:
        captured["command"] = list(command)
        captured["kwargs"] = dict(kwargs)
        request_file = Path(command[-1])
        assert request_file.is_file()
        captured["request"] = DecupRequest.model_validate_json(
            request_file.read_text(encoding="utf-8")
        )
        return payload

    monkeypatch.setattr(decup_protocol, "run_worker_json", fake_run_worker_json)
    result = dispatch_decup_cli(request, workspace_root=tmp_path)

    assert result == expected
    command = captured["command"]
    assert command == [
        "uv",
        "run",
        "--project",
        str((tmp_path / "packages" / project_dir).resolve()),
        binary,
        "protocol-run",
        "--request-json",
        command[-1],
    ]
    assert captured["kwargs"] == {"cwd": tmp_path.resolve()}
    assert captured["request"] == request


def test_dispatch_decup_cli_maps_worker_errors_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake video")
    request = _request(video_path=str(video))
    calls = 0

    def fail_worker(command: list[str], **kwargs: object) -> dict[str, object]:
        nonlocal calls
        calls += 1
        del command, kwargs
        raise WorkerBridgeError("worker_failed", 2, "boom")

    monkeypatch.setattr(decup_protocol, "run_worker_json", fail_worker)
    result = dispatch_decup_cli(request, workspace_root=tmp_path)
    assert result.ok is False
    assert result.status == "failed"
    assert result.error_code == "worker_failed"
    assert result.engine == "vf_cut"
    assert calls == 1

    missing = _request(video_path=str(tmp_path / "missing.mp4"))
    missing_result = dispatch_decup_cli(missing, workspace_root=tmp_path)
    assert missing_result.ok is False
    assert missing_result.status == "failed"
    assert missing_result.error_code == "file_not_found"
    assert calls == 1


def test_dispatch_decup_cli_rejects_invalid_worker_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake video")
    request = _request(engine="vf_decup", video_path=str(video))
    monkeypatch.setattr(
        decup_protocol,
        "run_worker_json",
        lambda command, **kwargs: {"ok": True},
    )
    result = dispatch_decup_cli(request, workspace_root=tmp_path)
    assert result.ok is False
    assert result.status == "failed"
    assert result.engine == "vf_decup"
    assert result.error_code == "invalid_worker_result"


def test_engine_output_schema_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake video")
    expected_keys = set(DecupResult.model_fields)
    raw_results: list[dict[str, object]] = []

    def make_worker(
        payload: dict[str, object],
    ) -> object:
        def fake_worker(command: list[str], **kwargs: object) -> dict[str, object]:
            del command, kwargs
            return payload

        return fake_worker

    for engine in ("vf_cut", "vf_decup"):
        payload = _result_payload(engine, tmp_path)
        raw_results.append(payload)
        monkeypatch.setattr(decup_protocol, "run_worker_json", make_worker(payload))
        result = dispatch_decup_cli(
            _request(engine=engine, video_path=str(video)),
            workspace_root=tmp_path,
        )
        dumped = result.model_dump(mode="json")
        assert set(dumped) == expected_keys
        assert dumped["engine"] == engine
        assert dumped["status"] == "completed"
        assert result.ok is True

    assert set(raw_results[0]) == set(raw_results[1])
    assert json.loads(json.dumps(raw_results[0]))["metrics"] == raw_results[1]["metrics"]


def test_dispatch_decup_cli_rejects_missing_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake video")
    request = _request(engine="vf_decup", video_path=str(video))
    payload = _result_payload("vf_decup", tmp_path)
    Path(str(payload["kdenlive_path"])).unlink()
    monkeypatch.setattr(
        decup_protocol,
        "run_worker_json",
        lambda command, **kwargs: payload,
    )
    result = dispatch_decup_cli(request, workspace_root=tmp_path)
    assert result.ok is False
    assert result.status == "failed"
    assert result.error_code == "decup_artifact_missing"
    assert result.engine == "vf_decup"

    empty_envelope = _result_payload("vf_decup", tmp_path)
    empty_envelope["audio_envelope_path"] = ""
    monkeypatch.setattr(
        decup_protocol,
        "run_worker_json",
        lambda command, **kwargs: empty_envelope,
    )
    envelope_result = dispatch_decup_cli(request, workspace_root=tmp_path)
    assert envelope_result.ok is False
    assert envelope_result.error_code == "decup_artifact_missing"
    assert decup_protocol.run_decup_engine is dispatch_decup_cli
