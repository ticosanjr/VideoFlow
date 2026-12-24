"""Phase 3 tests: PlannerBrief, restricted LLM client, repair and MCP validate."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    JobState,
    MediaInputSpec,
    VaultEnumCatalog,
)
from vf_core.edit_plan import EditPlan
from vf_core.recipe_spec import RecipeSpec
from vf_planner import (
    LlmClient,
    LlmClientError,
    PlannerBrief,
    PlannerError,
    build_planner_brief,
    extract_json_object,
    generate_edit_plan,
)
from vf_planner.cli import main as cli_main
from vf_planner.mcp_server import (
    planner_build_brief,
    planner_health,
    planner_validate_edit_plan,
)
from vf_planner.planner import validate_plan_against_catalog

ROOT = Path(__file__).resolve().parents[3]


def _recipe() -> RecipeSpec:
    return RecipeSpec.model_validate(
        {
            "schema_version": 1,
            "slug": "teste_completo",
            "name": "Teste Completo",
            "video_kind": "youtube_long",
            "aspect_preset": "landscape_16_9",
            "decup_profile": "balanced",
            "broll_cadence_sec": [12.0, 12.0],
            "allowed_mograph_templates": ["tweet_card", "site_3d"],
            "allowed_camera_fx": ["zoom_in", "pan_left"],
            "editorial_instructions_md": (
                "# Teste\n\nCorte pausas longas e use B-roll curto e visual."
            ),
        }
    )


def _catalog(*, empty: bool = False) -> VaultEnumCatalog:
    if empty:
        return VaultEnumCatalog.model_validate(
            {
                "schema_version": 1,
                "tags_by_type": {
                    "video": [],
                    "image": [],
                    "sfx": [],
                    "music": [],
                },
                "labels": [],
                "audio_ids": {"sfx": [], "music": []},
                "updated_at_utc": "2026-01-01T00:00:00+00:00",
            }
        )
    return VaultEnumCatalog.model_validate(
        {
            "schema_version": 1,
            "tags_by_type": {
                "video": ["tema:tech", "tipo:video"],
                "image": ["tema:tech", "tipo:image"],
                "sfx": ["sfx:whoosh", "sfx:pop"],
                "music": ["music:ambient"],
            },
            "labels": ["demo"],
            "audio_ids": {
                "video": ["1011:Clip A"],
                "image": ["1012:Foto B"],
                "sfx": [f"{i}:SFX {i}" for i in range(1, 26)],
                "music": [f"{i}:Music {i}" for i in range(1, 13)],
            },
            "updated_at_utc": "2026-01-01T00:00:00+00:00",
        }
    )


def _transcript() -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/video.mp4",
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=60.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=12.0,
                source_start_sec=0.0,
                source_end_sec=12.0,
                text=(
                    "Hoje vamos mostrar como o fluxo local acelera a edição "
                    "de vídeos com cortes precisos e B-roll contextual. "
                )
                * 6,
            ),
            EditedSentence(
                id=1,
                edited_start_sec=12.0,
                edited_end_sec=24.0,
                source_start_sec=12.0,
                source_end_sec=24.0,
                text="A segunda janela fala sobre música com ducking e SFX.",
            ),
            EditedSentence(
                id=2,
                edited_start_sec=24.0,
                edited_end_sec=36.0,
                source_start_sec=24.0,
                source_end_sec=36.0,
                text="Na terceira janela entram cards HTML e site 3D.",
            ),
            EditedSentence(
                id=3,
                edited_start_sec=36.0,
                edited_end_sec=48.0,
                source_start_sec=36.0,
                source_end_sec=48.0,
                text="A quarta janela consolida o áudio e as legendas.",
            ),
            EditedSentence(
                id=4,
                edited_start_sec=48.0,
                edited_end_sec=60.0,
                source_start_sec=48.0,
                source_end_sec=60.0,
                text="Fechamos com validação final e QA visual.",
            ),
        ],
    )


def _job_state() -> JobState:
    return JobState(
        job_id="job1",
        project_dir="/tmp/project",
        source_video="/tmp/video.mp4",
        inputs=[
            MediaInputSpec(path="/tmp/video.mp4", role="a_roll"),
            MediaInputSpec(path="/tmp/pool.mp4", role="b_roll_source"),
        ],
    )


def _valid_plan_payload() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "recipe_slug": "teste_completo",
        "aspect_preset": "landscape_16_9",
        "edited_duration_sec": 60.0,
        "brolls": [
            {
                "slot_id": "b1",
                "start_sec": 2.0,
                "end_sec": 7.0,
                "source": "vault_id",
                "vault_asset_id": 1011,
                "required_tags": ["tema:tech"],
                "query": "tecnologia",
                "motion": "zoom_in",
                "reason": "ilustrar conceito",
            }
        ],
        "mographs": [
            {
                "slot_id": "m1",
                "start_sec": 30.0,
                "end_sec": 34.0,
                "template": "tweet_card",
                "params": {"text": "Card curto de teste"},
                "reason": "destacar citação",
            }
        ],
        "camera_fx": [
            {
                "slot_id": "fx1",
                "start_sec": 20.0,
                "end_sec": 23.0,
                "effect": "zoom_in",
                "reason": "ênfase",
            }
        ],
        "sfx": [
            {
                "slot_id": "s1",
                "at_sec": 30.2,
                "vault_asset_id": 1,
                "required_tags": ["sfx:whoosh"],
                "linked_slot_id": "m1",
                "reason": "entrada do card",
            }
        ],
        "music": [
            {
                "slot_id": "a1",
                "start_sec": 0.0,
                "end_sec": 60.0,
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


class _FakeVaultRunner:
    def __init__(self, catalog: VaultEnumCatalog | None = None) -> None:
        self.catalog = catalog or _catalog()
        self.commands: list[list[str]] = []
        self.requests: list[dict[str, Any]] = []

    def __call__(
        self,
        command: list[str],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        self.commands.append(list(command))
        if "catalog-enum" in command:
            return self.catalog.model_dump(mode="json")
        if "query-json" in command:
            req_index = command.index("--request-json") + 1
            request = json.loads(Path(command[req_index]).read_text("utf-8"))
            self.requests.append(request)
            return {
                "ok": True,
                "results": [
                    {
                        "asset_id": 1000 + index,
                        "title": f"Candidate {index}",
                        "tags": ["tema:tech"],
                        "duration_ms": 1500 + index,
                        "ignored_path": "/secret/path",
                    }
                    for index in range(1, 6)
                ],
            }
        raise AssertionError(f"comando inesperado: {command}")


def test_planner_brief_is_compact_deterministic_and_capped() -> None:
    runner = _FakeVaultRunner()
    brief = build_planner_brief(
        _transcript(),
        _recipe(),
        job_state=_job_state(),
        worker_runner=runner,
    )
    assert isinstance(brief, PlannerBrief)
    assert brief.recipe_slug == "teste_completo"
    assert brief.vault_empty is False
    assert len(brief.windows) == 5
    assert brief.windows[0].start_sec == 0.0
    assert brief.windows[0].end_sec == 12.0
    assert brief.windows[-1].end_sec == 60.0
    assert len(brief.windows[0].text) <= 240
    assert brief.windows[0].text.endswith("…")
    assert brief.available_b_roll_sources == ["/tmp/pool.mp4"]
    assert len(brief.audio_ids["sfx"]) == 20
    assert len(brief.audio_ids["music"]) == 10
    assert "tema:tech" in brief.allowed_tags_by_type["video"]
    assert brief.broll_external_fallback_available is True
    assert brief.compact_dict()["broll_external_fallback_available"] is True
    for window in brief.windows:
        assert len(window.candidates) == 3
        assert [candidate.asset_id for candidate in window.candidates] == [
            1001,
            1002,
            1003,
        ]
        for candidate in window.candidates:
            assert set(candidate.model_dump()) == {
                "asset_id",
                "media_type",
                "title",
                "tags",
                "duration_ms",
            }
            assert candidate.media_type == "video"
    assert len(runner.requests) == 10
    assert all(req["limit"] == 3 for req in runner.requests)
    assert {req["media_type"] for req in runner.requests} == {
        "video",
        "image",
    }
    assert sum(req["media_type"] == "video" for req in runner.requests) == 5
    assert sum(req["media_type"] == "image" for req in runner.requests) == 5
    assert all(req["no_embed"] is True for req in runner.requests)
    assert build_planner_brief(
        _transcript(),
        _recipe(),
        job_state=_job_state(),
        worker_runner=_FakeVaultRunner(),
    ) == brief


def test_planner_brief_merges_video_and_image_shortlist_by_score() -> None:
    class _MixedVaultRunner:
        def __init__(self) -> None:
            self.requests: list[dict[str, Any]] = []

        def __call__(
            self,
            command: list[str],
            **_kwargs: Any,
        ) -> dict[str, Any]:
            if "catalog-enum" in command:
                return _catalog().model_dump(mode="json")
            request_path = Path(
                command[command.index("--request-json") + 1]
            )
            request = json.loads(request_path.read_text(encoding="utf-8"))
            self.requests.append(request)
            if request["media_type"] == "video":
                items = [
                    {
                        "asset_id": 1,
                        "title": "Vídeo principal",
                        "media_type": "video",
                        "score": 0.9,
                        "tags": ["tema:tech"],
                    },
                    {
                        "asset_id": 2,
                        "title": "Vídeo reserva",
                        "media_type": "video",
                        "score": 0.4,
                        "tags": ["tema:tech"],
                    },
                ]
            else:
                items = [
                    {
                        "asset_id": 3,
                        "title": "Imagem principal",
                        "media_type": "image",
                        "score": 0.8,
                        "tags": ["tema:tech"],
                    },
                    {
                        "asset_id": 4,
                        "title": "Imagem reserva",
                        "media_type": "image",
                        "score": 0.3,
                        "tags": ["tema:tech"],
                    },
                ]
            return {"ok": True, "results": items}

    runner = _MixedVaultRunner()
    brief = build_planner_brief(
        _transcript(),
        _recipe(),
        vault_enum=_catalog(),
        worker_runner=runner,
    )
    assert len(runner.requests) == 10
    assert {req["media_type"] for req in runner.requests} == {
        "video",
        "image",
    }
    for window in brief.windows:
        assert [candidate.asset_id for candidate in window.candidates] == [
            1,
            3,
            2,
        ]
        assert [candidate.media_type for candidate in window.candidates] == [
            "video",
            "image",
            "video",
        ]


def test_planner_brief_handles_zero_sentences_and_empty_vault() -> None:
    silent = EditedTranscript(
        source_video="/tmp/silent.mp4",
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=18.0,
        sentences=[],
    )
    runner = _FakeVaultRunner()
    brief = build_planner_brief(
        silent,
        _recipe(),
        vault_enum=_catalog(),
        worker_runner=runner,
    )
    assert len(brief.windows) == 1
    assert brief.windows[0].start_sec == 0.0
    assert brief.windows[0].end_sec == 18.0
    assert brief.windows[0].text == ""
    assert len(brief.windows[0].candidates) == 3
    assert runner.requests[0]["query"] == "Teste Completo"

    empty_runner = _FakeVaultRunner(catalog=_catalog(empty=True))
    empty_brief = build_planner_brief(
        silent,
        _recipe(),
        worker_runner=empty_runner,
    )
    assert empty_brief.vault_empty is True
    assert empty_brief.windows[0].candidates == []
    assert not any("query-json" in cmd for cmd in empty_runner.commands)


def test_llm_client_env_json_fence_and_retry() -> None:
    assert extract_json_object('{"a": 1}') == {"a": 1}
    assert extract_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json_object('```\n{"a": 1}\n```') == {"a": 1}
    for invalid in (
        '```json\n{"a": 1}\n``` extra',
        'prefix {"a": 1}',
        '[1, 2]',
        '{broken',
        "",
    ):
        with pytest.raises(LlmClientError) as exc_info:
            extract_json_object(invalid)
        assert exc_info.value.code == "invalid_llm_json"

    clean_env = {
        "VF_LLM_BASE_URL": "",
        "VF_LLM_MODEL": "",
        "VF_LLM_API_KEY": "",
    }
    old = {key: __import__("os").environ.get(key) for key in clean_env}
    try:
        __import__("os").environ.update(clean_env)
        with pytest.raises(LlmClientError) as missing:
            LlmClient()
        assert missing.value.code == "llm_not_configured"
    finally:
        for key, value in old.items():
            if value is None:
                __import__("os").environ.pop(key, None)
            else:
                __import__("os").environ[key] = value

    requests_seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        requests_seen.append(body)
        assert request.url.path.endswith("/v1/chat/completions")
        if len(requests_seen) == 1:
            return httpx.Response(500, json={"error": "temporary"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"ok": true}'}},
                ]
            },
        )

    client = LlmClient(
        base_url="http://local.test/v1",
        model="test-model",
        api_key="secret-key",
        transport=httpx.MockTransport(handler),
        retry_delay_sec=0.0,
    )
    content = client.complete(
        [{"role": "user", "content": "oi"}],
        response_schema={"type": "object"},
    )
    assert content == '{"ok": true}'
    assert len(requests_seen) == 2
    assert requests_seen[0]["model"] == "test-model"
    assert requests_seen[0]["response_format"]["type"] == "json_schema"
    assert requests_seen[0]["response_format"]["json_schema"]["strict"] is True


def test_generate_edit_plan_valid_first_attempt_saves_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    calls: list[list[dict[str, str]]] = []

    def fake_llm(messages: list[dict[str, str]]) -> str:
        calls.append(messages)
        return json.dumps(_valid_plan_payload(), ensure_ascii=False)

    runner = _FakeVaultRunner()
    plan = generate_edit_plan(
        _transcript(),
        _recipe(),
        job_state=_job_state(),
        worker_runner=runner,
        llm_callable=fake_llm,
        output_dir=tmp_path,
    )
    assert isinstance(plan, EditPlan)
    assert plan.recipe_slug == "teste_completo"
    assert len(plan.brolls) == 1
    assert (tmp_path / "edit_plan.json").is_file()
    saved = EditPlan.model_validate_json(
        (tmp_path / "edit_plan.json").read_text(encoding="utf-8")
    )
    assert saved == plan
    assert len(calls) == 1
    messages = calls[0]
    system_prompt = messages[0]["content"]
    user_prompt = messages[1]["content"]
    assert "Corte pausas longas" in system_prompt
    assert "tweet_card" in system_prompt
    assert "vault_asset_id" in system_prompt
    assert "JSON puro" in system_prompt
    assert "1001" in user_prompt
    assert "Candidate 1" in user_prompt
    assert "pool.mp4" in user_prompt
    assert len(user_prompt) < 10000


def test_generate_edit_plan_repairs_enum_violation_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    invalid = _valid_plan_payload()
    invalid["brolls"][0]["required_tags"] = ["tag:fantasma"]  # type: ignore[index]
    calls: list[list[dict[str, str]]] = []

    def fake_llm(messages: list[dict[str, str]]) -> str:
        calls.append(messages)
        if len(calls) == 1:
            return json.dumps(invalid, ensure_ascii=False)
        return json.dumps(_valid_plan_payload(), ensure_ascii=False)

    plan = generate_edit_plan(
        _transcript(),
        _recipe(),
        vault_enum=_catalog(),
        llm_callable=fake_llm,
        output_dir=tmp_path,
    )
    assert isinstance(plan, EditPlan)
    assert len(calls) == 2
    repair_messages = calls[1]
    assert repair_messages[-2]["role"] == "assistant"
    assert "tag:fantasma" in repair_messages[-2]["content"]
    assert "tag_not_in_vault_enum" in repair_messages[-1]["content"]
    assert "fix_hint" in repair_messages[-1]["content"]
    assert (tmp_path / "edit_plan.json").is_file()


def test_generate_edit_plan_fails_closed_after_retry_and_writes_debug(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    invalid = _valid_plan_payload()
    invalid["mographs"].append(  # type: ignore[union-attr]
        {
            "slot_id": "m2",
            "start_sec": 31.0,
            "end_sec": 35.0,
            "template": "tweet_card",
            "params": {},
            "reason": "overlap",
        }
    )
    raw = json.dumps(invalid, ensure_ascii=False)
    calls: list[Any] = []

    def fake_llm(messages: list[dict[str, str]]) -> str:
        calls.append(messages)
        return raw

    with pytest.raises(PlannerError) as exc_info:
        generate_edit_plan(
            _transcript(),
            _recipe(),
            vault_enum=_catalog(),
            llm_callable=fake_llm,
            output_dir=tmp_path,
        )
    error = exc_info.value
    assert error.code == "plan_enum_violation"
    assert {violation.code for violation in error.violations} >= {
        "track_overlap_v4"
    }
    assert len(calls) == 3
    assert error.details["attempts"] == 3
    debug_path = tmp_path / "edit_plan_failed_debug.json"
    assert debug_path.is_file()
    debug = json.loads(debug_path.read_text(encoding="utf-8"))
    assert debug["error_code"] == "plan_enum_violation"
    assert len(debug["attempts"]) == 3
    assert debug["attempts"][0]["raw_response"] == raw
    assert not (tmp_path / "edit_plan.json").exists()


def test_generate_edit_plan_repairs_on_second_retry_with_closed_enum(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    invalid_sfx = _valid_plan_payload()
    invalid_sfx["sfx"][0]["vault_asset_id"] = 999  # type: ignore[index]
    invalid_tag = _valid_plan_payload()
    invalid_tag["music"][0]["required_tags"] = ["music:fantasma"]  # type: ignore[index]
    calls: list[list[dict[str, str]]] = []

    def fake_llm(messages: list[dict[str, str]]) -> str:
        calls.append(messages)
        if len(calls) == 1:
            return json.dumps(invalid_sfx, ensure_ascii=False)
        if len(calls) == 2:
            return json.dumps(invalid_tag, ensure_ascii=False)
        return json.dumps(_valid_plan_payload(), ensure_ascii=False)

    plan = generate_edit_plan(
        _transcript(),
        _recipe(),
        vault_enum=_catalog(),
        llm_callable=fake_llm,
        output_dir=tmp_path,
    )
    assert isinstance(plan, EditPlan)
    assert len(calls) == 3
    first_repair = calls[1][-1]["content"]
    assert "asset_not_in_vault_enum" in first_repair
    assert "999" in first_repair
    assert "1, 2, 3" in calls[1][-1]["content"]
    second_repair = calls[2][-1]["content"]
    assert "tag_not_in_vault_enum" in second_repair
    assert "music:ambient" in second_repair
    assert (tmp_path / "edit_plan.json").is_file()


def test_validate_plan_against_catalog_reports_all_closed_enum_violations() -> None:
    valid = EditPlan.model_validate(_valid_plan_payload())
    assert validate_plan_against_catalog(valid, _catalog(), _recipe()) == []

    payload = _valid_plan_payload()
    payload["brolls"][0]["vault_asset_id"] = 999  # type: ignore[index]
    payload["brolls"][0]["required_tags"] = ["tag:fantasma"]  # type: ignore[index]
    payload["brolls"][0]["end_sec"] = 75.0  # type: ignore[index]
    payload["mographs"][0]["template"] = "headline_card"  # type: ignore[index]
    payload["camera_fx"][0]["effect"] = "pan_right"  # type: ignore[index]
    payload["sfx"][0]["vault_asset_id"] = 999  # type: ignore[index]
    payload["sfx"][0]["required_tags"] = ["tema:tech"]  # type: ignore[index]
    payload["music"][0]["vault_asset_id"] = 999  # type: ignore[index]
    payload["music"][0]["required_tags"] = ["sfx:whoosh"]  # type: ignore[index]
    invalid = EditPlan.model_validate(payload)

    violations = validate_plan_against_catalog(invalid, _catalog(), _recipe())
    joined = "\n".join(violations)
    assert "asset_not_in_vault_enum" in joined
    assert "tag_not_in_vault_enum" in joined
    assert "mograph_template_not_allowed" in joined
    assert "camera_fx_effect_not_allowed" in joined
    assert "interval_out_of_bounds" in joined
    assert "sfx:pop" in joined
    assert "tweet_card, site_3d" in joined
    assert "zoom_in, pan_left" in joined

    payload = _valid_plan_payload()
    payload["mographs"][0]["template"] = "site_3d"  # type: ignore[index]
    recipe = _recipe().model_copy(update={"allow_site_3d": False})
    site_violations = validate_plan_against_catalog(
        EditPlan.model_validate(payload),
        _catalog(),
        recipe,
    )
    assert any("allow_site_3d" in item for item in site_violations)


def test_llm_api_requires_config_but_brief_only_works(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    monkeypatch.delenv("VF_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("VF_LLM_MODEL", raising=False)
    monkeypatch.setenv("VF_LLM_API_KEY", "")

    def no_llm(_messages: Any) -> str:
        raise AssertionError("LLM não deveria ser chamado")

    _ = no_llm
    with pytest.raises(PlannerError) as exc_info:
        generate_edit_plan(
            _transcript(),
            _recipe(),
            vault_enum=_catalog(),
            mode="llm_api",
        )
    assert exc_info.value.code == "llm_not_configured"

    brief = generate_edit_plan(
        _transcript(),
        _recipe(),
        vault_enum=_catalog(),
        mode="brief_only",
        output_dir=tmp_path,
    )
    assert isinstance(brief, PlannerBrief)
    assert (tmp_path / "planner_brief.json").is_file()

    transcript_path = tmp_path / "transcript.json"
    transcript_path.write_text(
        _transcript().model_dump_json(indent=2),
        encoding="utf-8",
    )
    vault_path = tmp_path / "vault.json"
    vault_path.write_text(
        _catalog().model_dump_json(indent=2),
        encoding="utf-8",
    )
    out_path = tmp_path / "brief_cli.json"
    rc = cli_main(
        [
            "plan",
            "--recipe",
            str(ROOT / "recipes" / "teste_completo.md"),
            "--transcript",
            str(transcript_path),
            "--vault-enum-json",
            str(vault_path),
            "--mode",
            "brief_only",
            "--output",
            str(out_path),
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["mode"] == "brief_only"
    assert payload["brief"]["recipe_slug"] == "teste_completo"
    assert out_path.is_file()

    assert cli_main(["health"]) == 0
    health = json.loads(capsys.readouterr().out)
    assert health["ok"] is True
    assert health["name"] == "vf-planner"


def test_mcp_health_build_brief_and_validate() -> None:
    assert planner_health()["ok"] is True
    runner = _FakeVaultRunner()
    built = planner_build_brief(
        transcript=_transcript(),
        recipe=_recipe(),
        vault_enum=_catalog(),
        worker_runner=runner,
    )
    assert built["ok"] is True
    assert built["brief"]["recipe_slug"] == "teste_completo"

    valid = planner_validate_edit_plan(
        edit_plan=_valid_plan_payload(),
        recipe=_recipe(),
        vault_enum=_catalog(),
        edited_duration_sec=60.0,
    )
    assert valid["ok"] is True
    assert valid["valid"] is True
    assert valid["violations"] == []

    invalid_payload = _valid_plan_payload()
    invalid_payload["brolls"][0]["required_tags"] = ["tag:inventada"]  # type: ignore[index]
    invalid = planner_validate_edit_plan(
        edit_plan=invalid_payload,
        recipe=_recipe(),
        vault_enum=_catalog(),
        edited_duration_sec=60.0,
    )
    assert invalid["ok"] is False
    assert invalid["valid"] is False
    codes = {item["code"] for item in invalid["violations"]}
    assert "tag_not_in_vault_enum" in codes
    assert all(
        {"code", "field_path", "message", "fix_hint"} <= set(item)
        for item in invalid["violations"]
    )

    with pytest.raises(ValidationError):
        EditPlan.model_validate({"recipe_slug": "x"})

def test_generate_edit_plan_accepts_fenced_json_and_rejects_residual_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )
    valid_json = json.dumps(_valid_plan_payload(), ensure_ascii=False)

    def fenced_llm(_messages: Any) -> str:
        return f"```json\n{valid_json}\n```"

    plan = generate_edit_plan(
        _transcript(),
        _recipe(),
        vault_enum=_catalog(),
        llm_callable=fenced_llm,
        output_dir=tmp_path / "fenced",
    )
    assert isinstance(plan, EditPlan)

    def residual_llm(_messages: Any) -> str:
        return f"```json\n{valid_json}\n``` texto residual"

    with pytest.raises(PlannerError) as exc_info:
        generate_edit_plan(
            _transcript(),
            _recipe(),
            vault_enum=_catalog(),
            llm_callable=residual_llm,
            output_dir=tmp_path / "residual",
        )
    assert exc_info.value.code == "invalid_llm_json"


def test_validate_plan_payload_rejects_invented_id_on_empty_vault() -> None:
    payload = _valid_plan_payload()
    payload["brolls"][0]["required_tags"] = []  # type: ignore[index]
    payload["brolls"][0]["vault_asset_id"] = 999  # type: ignore[index]
    payload["sfx"] = []  # type: ignore[assignment]
    payload["music"] = []  # type: ignore[assignment]
    result = planner_validate_edit_plan(
        edit_plan=payload,
        recipe=_recipe(),
        vault_enum=_catalog(empty=True),
        edited_duration_sec=60.0,
    )
    assert result["ok"] is False
    codes = {item["code"] for item in result["violations"]}
    assert "asset_not_in_vault_enum" in codes



def test_llm_client_retries_transport_timeout_and_reuses_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_planner import llm_client as llm_module

    calls = {"requests": 0, "clients": 0}
    real_client_cls = httpx.Client

    class _CountingClient(real_client_cls):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            calls["clients"] += 1
            super().__init__(*args, **kwargs)

    def handler(request: httpx.Request) -> httpx.Response:
        calls["requests"] += 1
        if calls["requests"] == 1:
            raise httpx.ReadTimeout("transient", request=request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"ok": true}'}},
                ]
            },
        )

    monkeypatch.setattr(llm_module.httpx, "Client", _CountingClient)
    client = LlmClient(
        base_url="http://local.test/v1",
        model="test-model",
        api_key="secret-key",
        transport=httpx.MockTransport(handler),
        retry_delay_sec=0.0,
    )
    content = client.complete([{"role": "user", "content": "oi"}])

    assert content == '{"ok": true}'
    assert calls["requests"] == 2
    assert calls["clients"] == 1


def test_redact_secrets_masks_query_api_key() -> None:
    from vf_planner.llm_client import _redact_secrets

    text = "GET https://api.example.test/v1?api_key=super-secret&mode=fast"
    redacted = _redact_secrets(text)

    assert "super-secret" not in redacted
    assert "api_key=[REDACTED]" in redacted
    assert "mode=fast" in redacted


def test_strict_plan_accepts_brief_candidate_asset_id() -> None:
    from vf_planner.planner import _strict_plan_violations

    brief = build_planner_brief(
        _transcript(),
        _recipe(),
        job_state=_job_state(),
        worker_runner=_FakeVaultRunner(),
    )
    candidate_ids = {
        int(candidate.asset_id)
        for window in brief.windows
        for candidate in window.candidates
    }
    assert 1001 in candidate_ids

    payload = _valid_plan_payload()
    payload["brolls"][0]["vault_asset_id"] = 1001  # type: ignore[index]
    accepted = _strict_plan_violations(
        EditPlan.model_validate(payload),
        _catalog(),
        _recipe(),
        60.0,
        brief_candidate_ids=candidate_ids,
    )
    assert accepted == []

    payload["brolls"][0]["vault_asset_id"] = 999  # type: ignore[index]
    rejected = _strict_plan_violations(
        EditPlan.model_validate(payload),
        _catalog(),
        _recipe(),
        60.0,
        brief_candidate_ids=candidate_ids,
    )
    assert any(
        violation.code == "asset_not_in_vault_enum"
        and violation.field_path == "brolls[0].vault_asset_id"
        for violation in rejected
    )


def test_merge_window_plans_clears_orphan_linked_slot_id() -> None:
    from vf_planner.planner import _merge_window_plans

    def _plan(
        broll_slot_id: str,
        broll_start: float,
        sfx_at: float,
        linked_slot_id: str,
    ) -> EditPlan:
        payload = _valid_plan_payload()
        payload["brolls"] = [
            {
                "slot_id": broll_slot_id,
                "start_sec": broll_start,
                "end_sec": broll_start + 5.0,
                "source": "vault_tags",
                "required_tags": ["tema:tech"],
                "query": "tecnologia",
                "motion": "zoom_in",
                "reason": "overlap",
            }
        ]
        payload["mographs"] = []
        payload["camera_fx"] = []
        payload["sfx"] = [
            {
                "slot_id": f"sfx-{broll_slot_id}",
                "at_sec": sfx_at,
                "vault_asset_id": 1,
                "required_tags": ["sfx:whoosh"],
                "linked_slot_id": linked_slot_id,
                "reason": "linked",
            }
        ]
        payload["music"] = []
        return EditPlan.model_validate(payload)

    merged = _merge_window_plans(
        [
            _plan("b1", 2.0, 3.0, "b1"),
            _plan("b2", 3.0, 40.0, "b2"),
        ],
        duration=60.0,
        recipe=_recipe(),
        vault=_catalog(),
    )

    assert len(merged.brolls) == 1
    kept_sfx = next(item for item in merged.sfx if item.at_sec < 10.0)
    orphan_sfx = next(item for item in merged.sfx if item.at_sec > 30.0)
    assert kept_sfx.linked_slot_id == merged.brolls[0].slot_id
    assert orphan_sfx.linked_slot_id == ""


def test_generate_edit_plan_without_output_paths_never_writes_cwd_debug(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "vf_planner.llm_client.load_workspace_env",
        lambda: [],
    )

    with pytest.raises(PlannerError) as exc_info:
        generate_edit_plan(
            _transcript(),
            _recipe(),
            vault_enum=_catalog(),
            llm_callable=lambda _messages: "not json",
            max_retries=0,
        )

    assert exc_info.value.code == "invalid_llm_json"
    assert not (tmp_path / "edit_plan_failed_debug.json").exists()
