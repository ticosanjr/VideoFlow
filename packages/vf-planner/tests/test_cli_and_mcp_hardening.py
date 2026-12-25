"""CLI and MCP facade hardening tests for vf-planner."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test_planner_and_repair import (
    _catalog,
    _job_state,
    _transcript,
)
from vf_planner import cli, context_builder, llm_client, mcp_server

ROOT = Path(__file__).resolve().parents[3]
RECIPE_PATH = ROOT / "recipes" / "teste_completo.md"


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("VF_LLM_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(cli, "configure_clean_cli", lambda: None)
    monkeypatch.setattr(cli, "load_workspace_env", lambda: [])
    monkeypatch.setattr(context_builder, "load_workspace_env", lambda: [])
    monkeypatch.setattr(llm_client, "load_workspace_env", lambda: [])
    monkeypatch.setattr(mcp_server, "load_workspace_env", lambda: [])


def _write_vault_enum(path: Path) -> Path:
    path.write_text(
        json.dumps(
            _catalog(empty=True).model_dump(mode="json"),
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def test_cli_and_mcp_resolve_relative_job_transcript_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project_dir = tmp_path / "project"
    transcript_path = project_dir / "state" / "edited.json"
    transcript_path.parent.mkdir(parents=True)
    transcript_path.write_text(
        _transcript().model_dump_json(indent=2),
        encoding="utf-8",
    )
    job_file = tmp_path / "jobs" / "job_state.json"
    job_file.parent.mkdir(parents=True)
    job = _job_state().model_copy(
        update={
            "project_dir": str(project_dir),
            "edited_transcript_path": "state/edited.json",
        }
    )
    job_file.write_text(job.model_dump_json(indent=2), encoding="utf-8")
    vault_file = _write_vault_enum(tmp_path / "vault.json")
    other_cwd = tmp_path / "other_cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    rc = cli.main(
        [
            "build-brief",
            "--recipe",
            str(RECIPE_PATH),
            "--job-state",
            str(job_file),
            "--vault-enum-json",
            str(vault_file),
        ]
    )
    assert rc == 0
    cli_payload = json.loads(capsys.readouterr().out)
    assert cli_payload["ok"] is True
    assert cli_payload["brief"]["recipe_slug"] == "teste_completo"
    assert len(cli_payload["brief"]["windows"]) == 10

    state_job_dir = tmp_path / "state_jobs"
    state_transcript = state_job_dir / "state" / "edited.json"
    state_transcript.parent.mkdir(parents=True)
    state_transcript.write_text(
        _transcript().model_dump_json(indent=2),
        encoding="utf-8",
    )
    state_job_file = state_job_dir / "job_state.json"
    state_job = _job_state().model_copy(
        update={
            "project_dir": str(tmp_path / "missing_project"),
            "edited_transcript_path": "state/edited.json",
        }
    )
    state_job_file.write_text(
        state_job.model_dump_json(indent=2),
        encoding="utf-8",
    )
    mcp_payload = mcp_server.planner_build_brief(
        recipe=str(RECIPE_PATH),
        job_state_path=str(state_job_file),
        vault_enum=_catalog(empty=True),
    )
    assert mcp_payload["ok"] is True
    assert mcp_payload["brief"]["recipe_slug"] == "teste_completo"
    assert len(mcp_payload["brief"]["windows"]) == 10


def test_cli_rejects_invalid_numeric_flags_with_structured_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = [
        (
            [
                "build-brief",
                "--recipe",
                "missing.md",
                "--max-candidates",
                "0",
            ],
            "invalid_max_candidates",
        ),
        (
            [
                "plan",
                "--recipe",
                "missing.md",
                "--max-candidates",
                "0",
            ],
            "invalid_max_candidates",
        ),
        (
            [
                "plan",
                "--recipe",
                "missing.md",
                "--max-retries",
                "-1",
            ],
            "invalid_max_retries",
        ),
        (
            [
                "validate",
                "--edit-plan",
                "missing.json",
                "--edited-duration-sec",
                "nan",
            ],
            "invalid_duration",
        ),
        (
            [
                "validate",
                "--edit-plan",
                "missing.json",
                "--edited-duration-sec",
                "-1",
            ],
            "invalid_duration",
        ),
    ]
    for argv, expected_code in cases:
        rc = cli.main(argv)
        captured = capsys.readouterr()
        assert rc == 1
        payload = json.loads(captured.out)
        assert payload["ok"] is False
        assert payload["error_code"] == expected_code
        assert payload["error"]
        assert "Traceback" not in captured.out
        assert "Traceback" not in captured.err


def test_cli_returns_structured_json_on_os_and_validation_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bad_recipe = tmp_path / "bad_recipe.md"
    bad_recipe.write_text("# not a recipe\n", encoding="utf-8")
    rc = cli.main(["build-brief", "--recipe", str(bad_recipe)])
    captured = capsys.readouterr()
    assert rc == 1
    bad_payload = json.loads(captured.out)
    assert bad_payload["ok"] is False
    assert bad_payload["error_code"]
    assert bad_payload["error"]
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err

    transcript_file = tmp_path / "transcript.json"
    transcript_file.write_text(
        _transcript().model_dump_json(indent=2),
        encoding="utf-8",
    )
    vault_file = _write_vault_enum(tmp_path / "vault.json")
    output_dir = tmp_path / "existing_output_dir"
    output_dir.mkdir()
    rc = cli.main(
        [
            "build-brief",
            "--recipe",
            str(RECIPE_PATH),
            "--transcript",
            str(transcript_file),
            "--vault-enum-json",
            str(vault_file),
            "--output",
            str(output_dir),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 1
    output_payload = json.loads(captured.out)
    assert output_payload["ok"] is False
    assert output_payload["error_code"]
    assert output_payload["error"]
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err

    try:
        context_builder.PlannerBrief.model_validate({})
    except ValidationError as exc:
        validation_error = exc
    else:
        raise AssertionError("expected ValidationError")
    rc = cli._handle_error(validation_error)
    captured = capsys.readouterr()
    assert rc == 1
    validation_payload = json.loads(captured.out)
    assert validation_payload["ok"] is False
    assert validation_payload["error_code"] == "ValidationError"
    assert validation_payload["error"]

    rc = cli._handle_error(OSError("disk full"))
    captured = capsys.readouterr()
    assert rc == 1
    os_payload = json.loads(captured.out)
    assert os_payload["ok"] is False
    assert os_payload["error_code"] == "OSError"
    assert os_payload["error"] == "disk full"


def test_mcp_rejects_invalid_numeric_params_fail_closed() -> None:
    build_errors: list[dict[str, Any]] = [
        mcp_server.planner_build_brief(max_candidates_per_window=0),
        mcp_server.planner_build_brief(max_candidates_per_window=-1),
        mcp_server.planner_generate_edit_plan(max_candidates_per_window=0),
        mcp_server.planner_generate_edit_plan(max_retries=-1),
    ]
    expected_codes = [
        "invalid_max_candidates",
        "invalid_max_candidates",
        "invalid_max_candidates",
        "invalid_max_retries",
    ]
    assert [payload["error_code"] for payload in build_errors] == expected_codes
    assert all(payload["ok"] is False for payload in build_errors)
    assert all(payload["error"] for payload in build_errors)


def test_cli_main_returns_zero_on_broken_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_print(_payload: dict[str, Any]) -> int:
        raise BrokenPipeError("closed pipe")

    monkeypatch.setattr(cli, "_print", broken_print)
    assert cli.main(["health"]) == 0
    assert (
        cli.main(
            [
                "build-brief",
                "--recipe",
                "missing.md",
                "--max-candidates",
                "0",
            ]
        )
        == 0
    )


def test_cli_and_mcp_sources_have_no_forbidden_checks() -> None:
    cli_source = Path(cli.__file__).read_text(encoding="utf-8")
    mcp_source = Path(mcp_server.__file__).read_text(encoding="utf-8")
    assert "# noqa: E402" not in cli_source
    assert "# type: ignore" not in mcp_source
