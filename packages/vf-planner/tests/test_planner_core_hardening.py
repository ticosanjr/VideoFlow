"""Fail-closed contracts, anti-loop/NaN, secret redaction and LLM hardening."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test_planner_and_repair import (
    _catalog,
    _FakeVaultRunner,
    _job_state,
    _recipe,
    _transcript,
    _valid_plan_payload,
)
from vf_planner import context_builder, llm_client, planner
from vf_planner.context_builder import (
    PlannerBrief,
    PlannerCandidate,
    PlannerError,
    PlannerWindow,
)
from vf_planner.llm_client import (
    DEFAULT_TIMEOUT_SEC,
    LlmClient,
    LlmClientError,
    _redact_secrets,
    extract_json_object,
)

SRC_DIR = Path(__file__).resolve().parents[1] / "src" / "vf_planner"
FORBIDDEN_SIBLING_MODULES = frozenset(
    {
        "vf_cut",
        "vf_decup",
        "vf_vault",
        "vf_mograph",
        "vf_broll",
        "vf_audio",
        "vf_captions",
        "vf_shorts",
        "vf_orchestrator",
    }
)


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("VF_LLM_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(context_builder, "load_workspace_env", lambda: [])
    monkeypatch.setattr(llm_client, "load_workspace_env", lambda: [])


def _imported_modules(tree: ast.AST) -> list[tuple[int, str]]:
    modules: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append((node.lineno, alias.name))
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module
        ):
            modules.append((node.lineno, node.module))
    return modules


def test_planner_never_imports_sibling_packages() -> None:
    source_files = sorted(SRC_DIR.rglob("*.py"))
    assert source_files
    violations: list[str] = []
    for path in source_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for lineno, module in _imported_modules(tree):
            top_level = module.split(".", 1)[0]
            if top_level in FORBIDDEN_SIBLING_MODULES:
                relative = path.relative_to(SRC_DIR.parents[1])
                violations.append(f"{relative}:{lineno}: {module}")
    assert not violations, "Forbidden sibling imports:\n" + "\n".join(violations)


def test_extract_json_object_rejects_nan_and_infinity() -> None:
    for raw in (
        '{"edited_duration_sec": NaN}',
        '{"value": Infinity}',
        '{"value": -Infinity}',
        '```json\n{"value": NaN}\n```',
    ):
        with pytest.raises(LlmClientError) as exc_info:
            extract_json_object(raw)
        assert exc_info.value.code == "invalid_llm_json"
        assert "constante JSON" in exc_info.value.message
    assert extract_json_object('{"ok": true}') == {"ok": True}


def test_redact_secrets_masks_quoted_json_keys() -> None:
    secret = "tok-custom-987654"
    payload = json.dumps(
        {
            "api_key": secret,
            "authorization": f"Bearer {secret}",
            "access_token": secret,
        }
    )
    redacted = _redact_secrets(payload)
    assert secret not in redacted
    assert '"api_key": "[REDACTED]"' in redacted
    assert '"authorization": "[REDACTED]"' in redacted
    assert '"access_token": "[REDACTED]"' in redacted
    assert _redact_secrets(f"access_token={secret}") == (
        "access_token=[REDACTED]"
    )


def test_llm_client_validates_base_url_timeout_and_complete_params(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for base_url in ("ftp://x", "llm.local"):
        with pytest.raises(LlmClientError) as exc_info:
            LlmClient(base_url=base_url, model="m")
        assert exc_info.value.code == "invalid_llm_base_url"
    for bad_timeout in (float("nan"), float("inf"), 0.0, -1.0):
        with pytest.raises(LlmClientError) as exc_info:
            LlmClient(
                base_url="http://x",
                model="m",
                timeout_sec=bad_timeout,
            )
        assert exc_info.value.code == "invalid_llm_config"
        assert "timeout_sec" in exc_info.value.message
    for raw_timeout in ("", "abc", "nan", "inf", "0", "-5"):
        monkeypatch.setenv("VF_LLM_TIMEOUT_SEC", raw_timeout)
        client = LlmClient(base_url="http://x", model="m")
        assert client.timeout_sec == DEFAULT_TIMEOUT_SEC
    monkeypatch.setenv("VF_LLM_TIMEOUT_SEC", "15")
    assert LlmClient(base_url="http://x", model="m").timeout_sec == 15.0
    for bad_delay in (float("nan"), float("inf")):
        with pytest.raises(LlmClientError) as exc_info:
            LlmClient(
                base_url="http://x",
                model="m",
                retry_delay_sec=bad_delay,
            )
        assert exc_info.value.code == "invalid_llm_config"

    calls: list[list[Any]] = []

    def fake_post(url: str, **kwargs: Any) -> dict[str, Any]:
        calls.append([url, kwargs])
        return {
            "status_code": 200,
            "choices": [{"message": {"content": '{"ok": true}'}}],
        }

    client = LlmClient(
        base_url="http://x",
        model="m",
        post_fn=fake_post,
    )
    for bad_temperature in (float("nan"), float("inf")):
        with pytest.raises(LlmClientError) as exc_info:
            client.complete(
                [{"role": "user", "content": "oi"}],
                temperature=bad_temperature,
            )
        assert exc_info.value.code == "invalid_llm_config"
    bad_max_tokens_values: tuple[Any, ...] = (0, -1, "bad")
    for bad_max_tokens in bad_max_tokens_values:
        with pytest.raises(LlmClientError) as exc_info:
            client.complete(
                [{"role": "user", "content": "oi"}],
                max_tokens=bad_max_tokens,
            )
        assert exc_info.value.code == "invalid_llm_config"
    assert calls == []


def test_llm_client_post_fn_does_not_retry_internal_type_error() -> None:
    calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def post_fn(
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
    ) -> Any:
        calls.append((url, headers, json))
        raise TypeError("internal")

    client = LlmClient(
        base_url="http://llm.local/v1",
        model="m",
        api_key="secret-key",
        post_fn=post_fn,
        max_retries=2,
    )
    with pytest.raises(TypeError, match="internal"):
        client.complete([{"role": "user", "content": "oi"}])
    assert len(calls) == 1


def test_llm_client_retry_backoff_and_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(
        llm_client.time,
        "sleep",
        lambda seconds: sleeps.append(float(seconds)),
    )

    def retry_post(url: str, **kwargs: Any) -> dict[str, Any]:
        _ = (url, kwargs)
        status = 500 if len(sleeps) < 2 else 200
        if status == 500:
            return {"status_code": 500}
        return {
            "status_code": 200,
            "choices": [{"message": {"content": '{"ok": true}'}}],
        }

    client = LlmClient(
        base_url="http://x",
        model="m",
        post_fn=retry_post,
        max_retries=2,
        retry_delay_sec=0.1,
    )
    assert client.complete([{"role": "user", "content": "oi"}]) == (
        '{"ok": true}'
    )
    assert sleeps == [0.1, 0.2]

    sleeps.clear()
    responses = [
        {"status_code": 429, "headers": {"Retry-After": "7"}},
        {
            "status_code": 200,
            "choices": [{"message": {"content": '{"ok": true}'}}],
        },
    ]
    remaining = list(responses)

    def retry_after_post(url: str, **kwargs: Any) -> dict[str, Any]:
        _ = (url, kwargs)
        return remaining.pop(0)

    client_429 = LlmClient(
        base_url="http://x",
        model="m",
        post_fn=retry_after_post,
        max_retries=1,
        retry_delay_sec=0.5,
    )
    assert client_429.complete([{"role": "user", "content": "oi"}]) == (
        '{"ok": true}'
    )
    assert sleeps == [7.0]

    sleeps.clear()
    responses = [
        {"status_code": 429, "headers": {"Retry-After": "99"}},
        {
            "status_code": 200,
            "choices": [{"message": {"content": '{"ok": true}'}}],
        },
    ]
    remaining = list(responses)
    client_429_clamped = LlmClient(
        base_url="http://x",
        model="m",
        post_fn=retry_after_post,
        max_retries=1,
        retry_delay_sec=0.5,
    )
    assert client_429_clamped.complete(
        [{"role": "user", "content": "oi"}]
    ) == '{"ok": true}'
    assert sleeps == [30.0]

    sleeps.clear()
    responses = [
        {"status_code": 429, "headers": {"Retry-After": "5"}},
        {
            "status_code": 200,
            "choices": [{"message": {"content": '{"ok": true}'}}],
        },
    ]
    remaining = list(responses)
    client_429_no_delay = LlmClient(
        base_url="http://x",
        model="m",
        post_fn=retry_after_post,
        max_retries=1,
        retry_delay_sec=0.0,
    )
    assert client_429_no_delay.complete(
        [{"role": "user", "content": "oi"}]
    ) == '{"ok": true}'
    assert sleeps == []


def test_context_builder_and_planner_reject_nonfinite_duration_and_windows() -> None:
    recipe = _recipe()
    transcript = _transcript()
    for bad_duration in (float("nan"), float("inf"), -1.0):
        with pytest.raises(PlannerError) as exc_info:
            context_builder.build_planner_brief(
                transcript,
                recipe,
                vault_enum=_catalog(),
                worker_runner=_FakeVaultRunner(),
                edited_duration_sec=bad_duration,
            )
        assert exc_info.value.code == "invalid_duration"
        with pytest.raises(PlannerError) as exc_info:
            context_builder._build_windows(
                transcript,
                recipe,
                bad_duration,
            )
        assert exc_info.value.code == "invalid_duration"
        with pytest.raises(PlannerError) as exc_info:
            planner._planning_window_ranges(bad_duration)
        assert exc_info.value.code == "invalid_duration"
    assert planner._planning_window_ranges(0.0) == [(0.0, 0.0)]
    assert planner._planning_window_ranges(900.0) == [
        (0.0, 300.0),
        (300.0, 600.0),
        (600.0, 900.0),
    ]
    for bad_bound in (float("nan"), float("inf"), -1.0):
        for kwargs in (
            {"win_start": bad_bound},
            {"win_end": bad_bound},
        ):
            with pytest.raises(PlannerError) as exc_info:
                context_builder.build_planner_brief(
                    transcript,
                    recipe,
                    vault_enum=_catalog(),
                    worker_runner=_FakeVaultRunner(),
                    **kwargs,
                )
            assert exc_info.value.code == "invalid_window_bounds"
    with pytest.raises(PlannerError) as exc_info:
        planner.generate_edit_plan(
            transcript,
            recipe,
            llm_callable=lambda _messages: "{}",
            edited_duration_sec=float("inf"),
        )
    assert exc_info.value.code == "invalid_duration"
    with pytest.raises(PlannerError) as exc_info:
        planner.validate_plan_payload(
            _valid_plan_payload(),
            recipe=recipe,
            vault_enum=_catalog(),
            edited_duration_sec=float("nan"),
        )
    assert exc_info.value.code == "invalid_duration"


def test_models_reject_nan_negative_and_inverted_windows() -> None:
    with pytest.raises(ValidationError):
        PlannerCandidate(asset_id=0)
    with pytest.raises(ValidationError):
        PlannerCandidate(asset_id=-1)
    with pytest.raises(ValidationError):
        PlannerCandidate(asset_id=1, duration_ms=float("inf"))
    for start, end in (
        (-1.0, 2.0),
        (0.0, -1.0),
        (0.0, float("inf")),
        (0.0, float("nan")),
    ):
        with pytest.raises(ValidationError):
            PlannerWindow(window_id="w1", start_sec=start, end_sec=end)
    with pytest.raises(ValidationError, match="window_invalid_bounds"):
        PlannerWindow(window_id="w1", start_sec=5.0, end_sec=2.0)
    equal = PlannerWindow(window_id="w1", start_sec=2.0, end_sec=2.0)
    assert equal.start_sec == equal.end_sec == 2.0
    for bad_duration in (float("nan"), float("inf"), -1.0):
        with pytest.raises(ValidationError):
            PlannerBrief(
                recipe_slug="teste_completo",
                recipe_name="Teste Completo",
                recipe=_recipe(),
                edited_duration_sec=bad_duration,
                vault_enum=_catalog(),
            )


def test_loaders_and_brief_input_raise_structured_planner_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(PlannerError) as exc_info:
        context_builder.load_recipe({"bad": 1})
    assert exc_info.value.code == "invalid_recipe"
    with pytest.raises(PlannerError) as exc_info:
        context_builder.load_transcript({"bad": 1})
    assert exc_info.value.code == "invalid_transcript"
    with pytest.raises(PlannerError) as exc_info:
        context_builder.load_job_state({"bad": 1})
    assert exc_info.value.code == "invalid_job_state"

    recipe = _recipe()
    catalog = _catalog()
    for bad_brief in ("/missing/missing.json", {"bad": 1}):
        with pytest.raises(PlannerError) as exc_info:
            planner.generate_edit_plan(
                _transcript(),
                recipe,
                brief=bad_brief,
                vault_enum=catalog,
            )
        assert exc_info.value.code == "invalid_brief"
        with pytest.raises(PlannerError) as exc_info:
            planner.validate_plan_payload(
                _valid_plan_payload(),
                recipe=recipe,
                vault_enum=catalog,
                brief=bad_brief,
            )
        assert exc_info.value.code == "invalid_brief"

    project_dir = tmp_path / "project"
    relative = Path("state/edited.json")
    project_transcript = project_dir / relative
    project_transcript.parent.mkdir(parents=True)
    project_transcript.write_text("{}", encoding="utf-8")
    job = _job_state().model_copy(
        update={
            "project_dir": str(project_dir),
            "edited_transcript_path": str(relative),
        }
    )
    resolved = context_builder.resolve_job_transcript_path(job)
    assert resolved == project_transcript
    state_dir = tmp_path / "state_dir"
    state_transcript = state_dir / relative
    state_transcript.parent.mkdir(parents=True)
    state_transcript.write_text("{}", encoding="utf-8")
    fallback_job = _job_state().model_copy(
        update={
            "project_dir": str(tmp_path / "missing"),
            "edited_transcript_path": str(relative),
        }
    )
    assert context_builder.resolve_job_transcript_path(
        fallback_job,
        state_dir / "job_state.json",
    ) == state_transcript
    missing_job = _job_state().model_copy(
        update={
            "project_dir": str(tmp_path / "missing"),
            "edited_transcript_path": "missing.json",
        }
    )
    assert context_builder.resolve_job_transcript_path(missing_job) == Path(
        "missing.json"
    )
    absolute_transcript = tmp_path / "absolute.json"
    absolute_job = _job_state().model_copy(
        update={
            "project_dir": str(tmp_path / "missing"),
            "edited_transcript_path": str(absolute_transcript),
        }
    )
    assert (
        context_builder.resolve_job_transcript_path(absolute_job)
        == absolute_transcript
    )

    def raising_scene_map(_job: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(
        context_builder,
        "load_scene_map",
        raising_scene_map,
    )
    with pytest.raises(RuntimeError, match="boom"):
        context_builder._load_scene_map_input(None, _job_state())


def test_candidate_from_item_ignores_nonfinite_score_and_durations() -> None:
    for raw_score in (float("nan"), float("inf"), float("-inf")):
        assert context_builder._candidate_score({"score": raw_score}) == 0.0
    assert context_builder._candidate_score({"score": 0.75}) == 0.75
    for field_name, bad_value in (
        ("duration_ms", float("nan")),
        ("duration_ms", float("inf")),
        ("duration_sec", float("nan")),
        ("duration_sec", float("inf")),
    ):
        candidate = context_builder._candidate_from_item(
            {"asset_id": 7, field_name: bad_value}
        )
        assert candidate is not None
        assert candidate.duration_ms == 0
    assert context_builder._candidate_from_item(
        {"asset_id": 7, "duration_ms": 1500}
    ).duration_ms == 1500
    assert context_builder._candidate_from_item(
        {"asset_id": 7, "duration_sec": 2.5}
    ).duration_ms == 2500
