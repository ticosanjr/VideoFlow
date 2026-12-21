"""Phase 4 tests: offline ``llm_api`` end-to-end via ``httpx.MockTransport``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from test_planner_and_repair import (
    _catalog,
    _FakeVaultRunner,
    _job_state,
    _recipe,
    _transcript,
    _valid_plan_payload,
)
from vf_core.edit_plan import EditPlan
from vf_planner import LlmClient, PlannerError, generate_edit_plan


def _chat_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}}]},
    )


def _offline_client(
    handler: Any,
    *,
    api_key: str = "e2e-secret-key",
    max_retries: int = 2,
) -> LlmClient:
    return LlmClient(
        base_url="http://llm.local/v1",
        model="mock-model",
        api_key=api_key,
        transport=httpx.MockTransport(handler),
        max_retries=max_retries,
        retry_delay_sec=0.0,
    )


def test_llm_api_e2e_sends_recipe_and_vault_enum_and_accepts_valid_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        seen.append(
            {
                "url": str(request.url),
                "headers": dict(request.headers),
                "payload": payload,
            }
        )
        return _chat_response(
            json.dumps(_valid_plan_payload(), ensure_ascii=False)
        )

    out = tmp_path / "success"
    plan = generate_edit_plan(
        _transcript(),
        _recipe(),
        job_state=_job_state(),
        vault_enum=_catalog(),
        worker_runner=_FakeVaultRunner(),
        llm_client=_offline_client(handler),
        output_dir=out,
    )
    assert isinstance(plan, EditPlan)
    assert (out / "edit_plan.json").is_file()
    assert len(seen) == 1
    request = seen[0]
    assert request["url"] == "http://llm.local/v1/chat/completions"
    assert request["headers"]["authorization"] == "Bearer e2e-secret-key"
    payload = request["payload"]
    assert payload["model"] == "mock-model"
    assert payload["stream"] is False
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert payload["response_format"]["json_schema"]["name"] == "edit_plan"
    assert len(payload["messages"]) == 2
    system_prompt = payload["messages"][0]["content"]
    user_prompt = payload["messages"][1]["content"]
    assert "teste_completo" in system_prompt
    assert "tweet_card" in system_prompt
    assert "Corte pausas longas" in system_prompt
    assert "tema:tech" in user_prompt
    assert "music:ambient" in user_prompt
    assert "1001" in user_prompt
    assert "Candidate 1" in user_prompt


def test_llm_api_e2e_repairs_template_outside_recipe_allowed_templates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    invalid = _valid_plan_payload()
    invalid["mographs"][0]["template"] = "explosao_3d"  # type: ignore[index]
    invalid_raw = json.dumps(invalid, ensure_ascii=False)
    valid_raw = json.dumps(_valid_plan_payload(), ensure_ascii=False)
    seen_messages: list[list[dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        seen_messages.append(list(payload["messages"]))
        content = invalid_raw if len(seen_messages) == 1 else valid_raw
        return _chat_response(content)

    out = tmp_path / "repair"
    plan = generate_edit_plan(
        _transcript(),
        _recipe(),
        job_state=_job_state(),
        vault_enum=_catalog(),
        worker_runner=_FakeVaultRunner(),
        llm_client=_offline_client(handler),
        output_dir=out,
    )
    assert isinstance(plan, EditPlan)
    assert plan.mographs[0].template == "tweet_card"
    assert (out / "edit_plan.json").is_file()
    assert len(seen_messages) == 2
    assert len(seen_messages[0]) == 2
    repair_messages = seen_messages[1]
    assert len(repair_messages) == 4
    assert repair_messages[-2]["role"] == "assistant"
    assert "explosao_3d" in repair_messages[-2]["content"]
    repair = json.loads(repair_messages[-1]["content"])
    codes = {
        violation["code"] for violation in repair["violations"]
    }
    assert "mograph_template_not_allowed" in codes
    repair_text = repair_messages[-1]["content"]
    assert "explosao_3d" in repair_text
    assert "tweet_card, site_3d" in repair_text
    assert "fix_hint" in repair_text


def test_llm_api_e2e_fails_closed_plan_enum_violation_on_third_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    invalid = _valid_plan_payload()
    invalid["mographs"][0]["template"] = "explosao_3d"  # type: ignore[index]
    raw = json.dumps(invalid, ensure_ascii=False)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _chat_response(raw)

    out = tmp_path / "fail"
    with pytest.raises(PlannerError) as exc_info:
        generate_edit_plan(
            _transcript(),
            _recipe(),
            job_state=_job_state(),
            vault_enum=_catalog(),
            worker_runner=_FakeVaultRunner(),
            llm_client=_offline_client(handler),
            output_dir=out,
        )
    error = exc_info.value
    assert error.code == "plan_enum_violation"
    assert calls == 3
    assert error.details["attempts"] == 3
    assert not (out / "edit_plan.json").exists()
    debug_path = out / "edit_plan_failed_debug.json"
    assert debug_path.is_file()
    debug = json.loads(debug_path.read_text(encoding="utf-8"))
    assert debug["error_code"] == "plan_enum_violation"
    assert len(debug["attempts"]) == 3
    codes = {
        item["code"]
        for attempt in debug["attempts"]
        for item in attempt.get("violations", [])
    }
    assert "mograph_template_not_allowed" in codes


def test_llm_api_e2e_http_error_is_structured_and_redacts_api_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    secret = "sk-test-super-secret-123456"
    requests_seen = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests_seen
        requests_seen += 1
        return httpx.Response(
            500,
            text=(
                f"Authorization: Bearer {secret} "
                f"api_key={secret} upstream failure"
            ),
        )

    out = tmp_path / "http_error"
    with pytest.raises(PlannerError) as exc_info:
        generate_edit_plan(
            _transcript(),
            _recipe(),
            job_state=_job_state(),
            vault_enum=_catalog(),
            worker_runner=_FakeVaultRunner(),
            llm_client=_offline_client(
                handler,
                api_key=secret,
                max_retries=0,
            ),
            output_dir=out,
        )
    error = exc_info.value
    assert error.code == "llm_request_failed"
    assert requests_seen == 1
    assert "HTTP 500" in error.message
    assert secret not in str(error)
    assert secret not in error.message
    assert secret not in json.dumps(error.to_dict(), ensure_ascii=False)
    debug_text = (out / "edit_plan_failed_debug.json").read_text(
        encoding="utf-8"
    )
    assert secret not in debug_text
    assert "[REDACTED]" in debug_text
    assert not (out / "edit_plan.json").exists()


def test_llm_api_e2e_malformed_http_json_is_structured_and_redacts_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    secret = "sk-test-malformed-654321"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text=f"not-json body leaking {secret}",
            headers={"content-type": "application/json"},
        )

    out = tmp_path / "malformed_json"
    with pytest.raises(PlannerError) as exc_info:
        generate_edit_plan(
            _transcript(),
            _recipe(),
            job_state=_job_state(),
            vault_enum=_catalog(),
            worker_runner=_FakeVaultRunner(),
            llm_client=_offline_client(
                handler,
                api_key=secret,
                max_retries=0,
            ),
            output_dir=out,
        )
    error = exc_info.value
    assert error.code == "llm_request_failed"
    assert secret not in str(error)
    assert secret not in error.message
    debug_text = (out / "edit_plan_failed_debug.json").read_text(
        encoding="utf-8"
    )
    assert secret not in debug_text
    assert not (out / "edit_plan.json").exists()
