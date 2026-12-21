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
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
)
from vf_core.edit_plan import EditPlan
from vf_core.scene_map import SceneMap, SceneSegment
from vf_planner import (
    LlmClient,
    PlannerError,
    build_planner_brief,
    generate_edit_plan,
)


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


def _long_transcript() -> EditedTranscript:
    texts = [
        "Início do vídeo longo com abertura clara.",
        "Meio do vídeo longo com explicação detalhada.",
        "Fim do vídeo longo com conclusão objetiva.",
    ]
    return EditedTranscript(
        source_video="/tmp/long_video.mp4",
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=900.0,
        sentences=[
            EditedSentence(
                id=index,
                edited_start_sec=float(index * 300),
                edited_end_sec=float((index + 1) * 300),
                source_start_sec=float(index * 300),
                source_end_sec=float((index + 1) * 300),
                text=texts[index],
            )
            for index in range(3)
        ],
    )


def _window_plan_payload(
    *,
    start: float,
    end: float,
    index: int,
    template: str = "tweet_card",
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "recipe_slug": "teste_completo",
        "aspect_preset": "landscape_16_9",
        "edited_duration_sec": 900.0,
        "brolls": [
            {
                "slot_id": f"b{index}",
                "start_sec": start + 2.0,
                "end_sec": start + 7.0,
                "source": "vault_id",
                "vault_asset_id": 1011,
                "required_tags": ["tema:tech"],
                "query": "tecnologia",
                "motion": "zoom_in",
                "reason": "ilustrar janela",
            }
        ],
        "mographs": [
            {
                "slot_id": f"m{index}",
                "start_sec": start + 30.0,
                "end_sec": start + 34.0,
                "template": template,
                "params": {"text": "Card curto"},
                "reason": "destacar janela",
            }
        ],
        "camera_fx": [
            {
                "slot_id": f"fx{index}",
                "start_sec": start + 20.0,
                "end_sec": start + 23.0,
                "effect": "zoom_in",
                "reason": "ênfase",
            }
        ],
        "sfx": [
            {
                "slot_id": f"s{index}",
                "at_sec": start + 30.2,
                "vault_asset_id": index + 1,
                "required_tags": ["sfx:whoosh"],
                "linked_slot_id": f"m{index}",
                "reason": "entrada do card",
            }
        ],
        "music": [
            {
                "slot_id": f"a{index}",
                "start_sec": start,
                "end_sec": end,
                "vault_asset_id": 1,
                "required_tags": ["music:ambient"],
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
                "loop": True,
            }
        ],
        "captions": {
            "enabled": True,
            "mode": "smart",
            "safe_area_enforced": True,
        },
    }


def test_context_builder_compacts_transcript_and_screen_windows(
    tmp_path: Path,
) -> None:
    scene_map = SceneMap(
        source_video="/tmp/video.mp4",
        segments=[
            SceneSegment(
                start_sec=12.0,
                end_sec=24.0,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=24.0,
                end_sec=60.0,
                is_screen_recording=False,
            ),
        ],
    )
    scene_map_path = tmp_path / "scene_map.json"
    scene_map_path.write_text(
        scene_map.model_dump_json(indent=2),
        encoding="utf-8",
    )
    catalog_payload = _catalog().model_dump(mode="json")
    catalog_payload["tags_by_type"]["video"] = [
        f"tag:{index:02d}" for index in range(40)
    ] + ["tema:tech", "tema:tech"]
    job = _job_state().model_copy(
        update={"scene_map_path": str(scene_map_path)}
    )
    brief = build_planner_brief(
        _transcript(),
        _recipe(),
        job_state=job,
        vault_enum=catalog_payload,
        worker_runner=_FakeVaultRunner(),
        win_start=0.0,
        win_end=30.0,
        recent_assets=[{"asset_id": 1011, "kind": "broll"}],
    )
    assert len(brief.windows) == 1
    window = brief.windows[0]
    assert window.start_sec == 0.0
    assert window.end_sec == 30.0
    assert "[00:00-00:12]" in window.text
    assert "palavra" not in window.text
    assert window.screen_recording_windows == [[12.0, 24.0]]
    assert window.forbidden_broll_windows == [[12.0, 24.0]]
    assert brief.screen_recording_windows == [[12.0, 24.0]]
    assert brief.recent_assets == [{"asset_id": 1011, "kind": "broll"}]
    compact = brief.compact_dict()
    assert compact["screen_recording_windows"] == [[12.0, 24.0]]
    assert compact["windows"][0]["forbidden_broll_windows"] == [[12.0, 24.0]]
    tags = brief.allowed_tags_by_type["video"]
    assert len(tags) <= 24
    assert tags == sorted(tags)
    assert len(tags) == len(set(tags))


def test_llm_api_e2e_900s_is_planned_in_three_windows_and_merged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    user_prompts: list[str] = []
    window_ranges: list[tuple[float, float]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        user_prompt = payload["messages"][1]["content"]
        user_prompts.append(user_prompt)
        brief_payload = json.loads(user_prompt)
        window = brief_payload["windows"][0]
        start = float(window["start_sec"])
        end = float(window["end_sec"])
        window_ranges.append((start, end))
        index = int(round(start / 300.0))
        return _chat_response(
            json.dumps(
                _window_plan_payload(
                    start=start,
                    end=end,
                    index=index,
                ),
                ensure_ascii=False,
            )
        )

    out = tmp_path / "long_plan"
    plan = generate_edit_plan(
        _long_transcript(),
        _recipe(),
        job_state=_job_state(),
        vault_enum=_catalog(),
        worker_runner=_FakeVaultRunner(),
        llm_client=_offline_client(handler),
        output_dir=out,
    )
    assert isinstance(plan, EditPlan)
    assert window_ranges == [
        (0.0, 300.0),
        (300.0, 600.0),
        (600.0, 900.0),
    ]
    assert len(user_prompts) == 3
    assert all(len(prompt) < 12000 for prompt in user_prompts)
    assert "screen_recording_windows" in user_prompts[0]
    second_brief = json.loads(user_prompts[1])
    assert second_brief["recent_assets"]
    assert any(
        item.get("asset_id") == 1011
        for item in second_brief["recent_assets"]
    )
    assert plan.edited_duration_sec == 900.0
    assert [broll.start_sec for broll in plan.brolls] == [2.0, 302.0, 602.0]
    assert len(plan.mographs) == 3
    assert len(plan.music) == 1
    assert plan.music[0].start_sec == 0.0
    assert plan.music[0].end_sec == 900.0
    all_ids = [
        item.slot_id
        for section in (
            plan.brolls,
            plan.mographs,
            plan.camera_fx,
            plan.sfx,
            plan.music,
        )
        for item in section
    ]
    assert len(all_ids) == len(set(all_ids))
    assert all(slot_id.startswith("slot_") for slot_id in all_ids)
    assert (out / "edit_plan.json").is_file()


def test_llm_api_e2e_long_video_repairs_only_failing_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    call_windows: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        brief_payload = json.loads(payload["messages"][1]["content"])
        window = brief_payload["windows"][0]
        start = float(window["start_sec"])
        end = float(window["end_sec"])
        call_windows.append(start)
        index = int(round(start / 300.0))
        template = (
            "explosao_3d"
            if start == 300.0 and call_windows.count(300.0) == 1
            else "tweet_card"
        )
        return _chat_response(
            json.dumps(
                _window_plan_payload(
                    start=start,
                    end=end,
                    index=index,
                    template=template,
                ),
                ensure_ascii=False,
            )
        )

    out = tmp_path / "long_repair"
    plan = generate_edit_plan(
        _long_transcript(),
        _recipe(),
        job_state=_job_state(),
        vault_enum=_catalog(),
        worker_runner=_FakeVaultRunner(),
        llm_client=_offline_client(handler),
        output_dir=out,
    )
    assert isinstance(plan, EditPlan)
    assert call_windows == [0.0, 300.0, 300.0, 600.0]
    assert [broll.start_sec for broll in plan.brolls] == [2.0, 302.0, 602.0]
    assert all(mograph.template == "tweet_card" for mograph in plan.mographs)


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
