"""Deterministic offline characterization baseline for vf-planner pre-hardening."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from test_planner_and_repair import (
    _catalog,
    _FakeVaultRunner,
    _job_state,
    _recipe,
    _transcript,
    _valid_plan_payload,
)
from vf_core.contracts import VaultEnumCatalog
from vf_core.edit_plan import EditPlan, EditPlanViolation
from vf_core.scene_map import SceneMap, SceneSegment
from vf_planner import context_builder, llm_client, planner

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("VF_LLM_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(llm_client, "load_workspace_env", lambda: [])
    monkeypatch.setattr(context_builder, "load_workspace_env", lambda: [])


def _json_hash(payload: object) -> str:
    text = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _scene_map() -> SceneMap:
    return SceneMap(
        source_video="/tmp/video.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=5.0,
                is_screen_recording=True,
            ),
            SceneSegment(
                start_sec=5.0,
                end_sec=10.0,
                is_screen_recording=True,
            ),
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


def test_windows_helpers_baseline() -> None:
    recipe = _recipe()
    transcript = _transcript()
    windows = context_builder._build_windows(transcript, recipe, 60.0)
    assert len(windows) == 5
    assert [window[0] for window in windows] == [
        "w01",
        "w02",
        "w03",
        "w04",
        "w05",
    ]
    assert [(window[1], window[2]) for window in windows] == [
        (0.0, 12.0),
        (12.0, 24.0),
        (24.0, 36.0),
        (36.0, 48.0),
        (48.0, 60.0),
    ]
    assert windows[0][3].endswith("…")
    assert _json_hash(windows) == (
        "463b27d6e07766610fd4fa5a1f3ce491c63352ce34900cf22cdbe4254be6eb2a"
    )

    ranged = context_builder._build_windows(
        transcript,
        recipe,
        60.0,
        win_start=10.0,
        win_end=30.0,
    )
    assert len(ranged) == 1
    assert ranged[0][0] == "w01"
    assert (ranged[0][1], ranged[0][2]) == (10.0, 30.0)
    assert "[00:10-00:12]" in ranged[0][3]
    assert "[00:24-00:30]" in ranged[0][3]
    assert _json_hash(ranged) == (
        "a3c6dbd088f71434b1b61aa76ef1760af92cce406248a83a3d8593c61dba3fda"
    )

    scene = _scene_map()
    assert context_builder._screen_recording_windows(scene, 60.0) == [
        [0.0, 10.0],
        [12.0, 24.0],
    ]
    assert context_builder._screen_recording_windows(scene, 20.0) == [
        [0.0, 10.0],
        [12.0, 20.0],
    ]
    assert context_builder._clip_windows(
        [[12.0, 24.0], [24.0, 60.0]],
        0.0,
        30.0,
    ) == [[12.0, 24.0], [24.0, 30.0]]
    assert context_builder._clip_windows(
        [[12.0, 24.0]],
        24.0,
        30.0,
    ) == []
    assert context_builder._clip_windows(
        [[0.0, 10.0]],
        5.0,
        8.0,
    ) == [[5.0, 8.0]]

    assert context_builder._compact_tags_by_type(
        {"video": ["b", "a", "a", "c"], "image": ["z"], "other": ["x"]}
    ) == {"image": ["z"], "other": ["x"], "video": ["a", "b", "c"]}
    compact_many = context_builder._compact_tags_by_type(
        {"video": [f"t{index:02d}" for index in range(30)] + ["a", "a"]}
    )
    assert compact_many == {
        "video": ["a", *[f"t{index:02d}" for index in range(23)]]
    }


def test_planner_brief_candidates_and_windows_baseline() -> None:
    recipe = _recipe()
    catalog = _catalog()
    transcript = _transcript()
    runner = _FakeVaultRunner()
    brief = context_builder.build_planner_brief(
        transcript,
        recipe,
        job_state=_job_state(),
        vault_enum=catalog,
        worker_runner=runner,
    )
    assert _json_hash(brief.compact_dict()) == (
        "ce045ee9121206a213685f819e1be877747b37c1c42e6e14d8a9c3165d90372d"
    )
    assert brief.recipe_slug == "teste_completo"
    assert brief.recipe_name == "Teste Completo"
    assert brief.edited_duration_sec == 60.0
    assert brief.vault_empty is False
    assert brief.available_b_roll_sources == ["/tmp/pool.mp4"]
    assert brief.audio_ids["sfx"][:2] == ["1:SFX 1", "2:SFX 2"]
    assert len(brief.audio_ids["sfx"]) == 20
    assert len(brief.audio_ids["music"]) == 10
    assert len(brief.windows) == 5
    assert [window.window_id for window in brief.windows] == [
        "w01",
        "w02",
        "w03",
        "w04",
        "w05",
    ]
    assert [window.start_sec for window in brief.windows] == [
        0.0,
        12.0,
        24.0,
        36.0,
        48.0,
    ]
    for window in brief.windows:
        assert [candidate.asset_id for candidate in window.candidates] == [
            1001,
            1002,
            1003,
        ]
        assert all(
            candidate.media_type == "video"
            for candidate in window.candidates
        )
    assert len(runner.requests) == 10
    assert all(request["limit"] == 3 for request in runner.requests)
    assert {request["media_type"] for request in runner.requests} == {
        "video",
        "image",
    }
    assert all(request["no_embed"] is True for request in runner.requests)

    class _MixedVaultRunner:
        def __init__(self) -> None:
            self.requests: list[dict[str, Any]] = []

        def __call__(
            self,
            command: list[str],
            **_kwargs: Any,
        ) -> dict[str, Any]:
            if "catalog-enum" in command:
                return catalog.model_dump(mode="json")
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

    mixed_runner = _MixedVaultRunner()
    mixed = context_builder.build_planner_brief(
        transcript,
        recipe,
        vault_enum=catalog,
        worker_runner=mixed_runner,
    )
    assert len(mixed_runner.requests) == 10
    for window in mixed.windows:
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

    class _DuplicateAssetRunner:
        def __call__(
            self,
            command: list[str],
            **_kwargs: Any,
        ) -> dict[str, Any]:
            if "catalog-enum" in command:
                return catalog.model_dump(mode="json")
            request = json.loads(
                Path(command[command.index("--request-json") + 1]).read_text(
                    encoding="utf-8"
                )
            )
            if request["media_type"] == "video":
                items = [
                    {
                        "asset_id": 1,
                        "title": "V",
                        "media_type": "video",
                        "score": 0.9,
                        "tags": ["tema:tech"],
                    },
                    {
                        "asset_id": 2,
                        "title": "V2",
                        "media_type": "video",
                        "score": 0.7,
                        "tags": ["tema:tech"],
                    },
                ]
            else:
                items = [
                    {
                        "asset_id": 1,
                        "title": "I",
                        "media_type": "image",
                        "score": 0.8,
                        "tags": ["tema:tech"],
                    },
                    {
                        "asset_id": 3,
                        "title": "I3",
                        "media_type": "image",
                        "score": 0.6,
                        "tags": ["tema:tech"],
                    },
                ]
            return {"ok": True, "results": items}

    deduped = context_builder.build_planner_brief(
        transcript,
        recipe,
        vault_enum=catalog,
        worker_runner=_DuplicateAssetRunner(),
    )
    first_candidates = [
        candidate.model_dump(mode="json")
        for candidate in deduped.windows[0].candidates
    ]
    assert _json_hash(first_candidates) == (
        "850f21adb386857563c7ffbe6762e8e13e44adfb8a90e8937939a827d17baccb"
    )

    ranged = context_builder.build_planner_brief(
        transcript,
        recipe,
        vault_enum=catalog,
        worker_runner=_FakeVaultRunner(),
        win_start=10.0,
        win_end=30.0,
    )
    assert len(ranged.windows) == 1
    assert (ranged.windows[0].start_sec, ranged.windows[0].end_sec) == (
        10.0,
        30.0,
    )
    assert "[00:10-00:12]" in ranged.windows[0].text

    empty_runner = _FakeVaultRunner(catalog=_catalog(empty=True))
    empty = context_builder.build_planner_brief(
        transcript,
        recipe,
        worker_runner=empty_runner,
    )
    assert empty.vault_empty is True
    assert all(window.candidates == [] for window in empty.windows)
    assert not any("query-json" in command for command in empty_runner.commands)


def test_prompts_schema_and_repair_baseline() -> None:
    recipe = _recipe()
    brief = context_builder.build_planner_brief(
        _transcript(),
        recipe,
        job_state=_job_state(),
        vault_enum=_catalog(),
        worker_runner=_FakeVaultRunner(),
    )
    assert _json_hash(planner.build_system_prompt(recipe)) == (
        "1633a1347454a7dc5aed11cebfd134e8a5d8b0fd3c6deaad486b739c4866dea5"
    )
    assert _json_hash(planner.build_user_prompt(brief)) == (
        "09dfe326ba4779a6a7cc682d827840540e0db66fedf3143762194a995fdbae1c"
    )
    violation = EditPlanViolation(
        code="tag_not_in_vault_enum",
        field_path="brolls[0].required_tags[0]",
        message="bad",
        fix_hint="fix",
    )
    repair = planner.build_repair_message('{"x":1}', [violation])
    assert _json_hash(repair) == (
        "88bcc42a234bc31f9d11cb2e930484f801f4b0dbd5ef027c1cfa8492992c75c5"
    )
    schema = planner.edit_plan_schema()
    assert _json_hash(schema) == (
        "3842e17ade5b94a430db4352e877866cccabdf76e537c3475bf0098d16c5e948"
    )
    assert schema["required"] == [
        "recipe_slug",
        "aspect_preset",
        "edited_duration_sec",
        "brolls",
        "mographs",
        "camera_fx",
        "sfx",
        "music",
        "captions",
    ]
    assert list(schema["properties"]) == [
        "schema_version",
        "recipe_slug",
        "aspect_preset",
        "edited_duration_sec",
        "brolls",
        "mographs",
        "camera_fx",
        "sfx",
        "music",
        "captions",
    ]


def test_merge_window_plans_baseline() -> None:
    def make_plan(
        *,
        broll_start: float,
        broll_end: float,
        mograph_start: float,
        mograph_end: float,
        sfx_at: float,
        linked_slot_id: str,
        music_start: float,
        music_end: float,
        index: int,
    ) -> EditPlan:
        payload = _valid_plan_payload()
        payload["brolls"] = [
            {
                "slot_id": f"b{index}",
                "start_sec": broll_start,
                "end_sec": broll_end,
                "source": "vault_tags",
                "required_tags": ["tema:tech"],
                "query": "q",
                "motion": "zoom_in",
                "reason": "r",
            }
        ]
        payload["mographs"] = [
            {
                "slot_id": f"m{index}",
                "start_sec": mograph_start,
                "end_sec": mograph_end,
                "template": "tweet_card",
                "params": {"text": f"t{index}"},
                "reason": "r",
            }
        ]
        payload["camera_fx"] = []
        payload["sfx"] = [
            {
                "slot_id": f"s{index}",
                "at_sec": sfx_at,
                "vault_asset_id": 1,
                "required_tags": ["sfx:whoosh"],
                "linked_slot_id": linked_slot_id,
                "reason": "r",
            }
        ]
        payload["music"] = [
            {
                "slot_id": f"a{index}",
                "start_sec": music_start,
                "end_sec": music_end,
                "vault_asset_id": 1,
                "required_tags": ["music:ambient"],
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
                "loop": True,
            }
        ]
        return EditPlan.model_validate(payload)

    merged = planner._merge_window_plans(
        [
            make_plan(
                broll_start=2.0,
                broll_end=8.0,
                mograph_start=30.0,
                mograph_end=34.0,
                sfx_at=30.2,
                linked_slot_id="m0",
                music_start=0.0,
                music_end=30.0,
                index=0,
            ),
            make_plan(
                broll_start=4.0,
                broll_end=9.0,
                mograph_start=31.0,
                mograph_end=35.0,
                sfx_at=30.4,
                linked_slot_id="m1",
                music_start=10.0,
                music_end=40.0,
                index=1,
            ),
            make_plan(
                broll_start=20.0,
                broll_end=25.0,
                mograph_start=31.0,
                mograph_end=35.0,
                sfx_at=40.0,
                linked_slot_id="m1",
                music_start=20.0,
                music_end=50.0,
                index=2,
            ),
        ],
        duration=60.0,
        recipe=_recipe(),
        vault=_catalog(),
    )
    dumped = merged.model_dump(mode="json")
    assert _json_hash(dumped) == (
        "9b976fc0407f37734d0c34ab967a70bd5d940c1dfae4aa70b03df7ca39a36f70"
    )
    assert [
        (broll.slot_id, broll.start_sec, broll.end_sec)
        for broll in merged.brolls
    ] == [("slot_001", 2.0, 8.0), ("slot_007", 20.0, 25.0)]
    assert [(item.slot_id, item.start_sec, item.end_sec) for item in merged.mographs] == [
        ("slot_002", 30.0, 34.0)
    ]
    assert [
        (item.slot_id, item.at_sec, item.linked_slot_id)
        for item in merged.sfx
    ] == [("slot_003", 30.2, "slot_002"), ("slot_009", 40.0, "")]
    assert [
        (item.slot_id, item.start_sec, item.end_sec)
        for item in merged.music
    ] == [("slot_010", 0.0, 50.0)]


def test_validate_plan_payload_baseline(tmp_path: Path) -> None:
    recipe = _recipe()
    catalog = _catalog()
    brief = context_builder.build_planner_brief(
        _transcript(),
        recipe,
        job_state=_job_state(),
        vault_enum=catalog,
        worker_runner=_FakeVaultRunner(),
    )
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps(_valid_plan_payload(), ensure_ascii=False),
        encoding="utf-8",
    )
    bad_path = tmp_path / "bad.json"
    bad_path.write_text("{broken", encoding="utf-8")
    brief_path = tmp_path / "brief.json"
    brief_path.write_text(
        json.dumps(brief.model_dump(mode="json"), ensure_ascii=False),
        encoding="utf-8",
    )
    valid_hash = (
        "4e5d062f608851025c03ee43671e1247d7f5c58fe0f5687e740a20beeb129435"
    )
    assert _json_hash(
        planner.validate_plan_payload(
            _valid_plan_payload(),
            recipe=recipe,
            vault_enum=catalog,
            edited_duration_sec=60.0,
        )
    ) == valid_hash
    assert _json_hash(
        planner.validate_plan_payload(
            plan_path,
            recipe_path=ROOT / "recipes" / "teste_completo.md",
            vault_enum=catalog,
            edited_duration_sec=60.0,
        )
    ) == valid_hash
    assert _json_hash(
        planner.validate_plan_payload(
            _valid_plan_payload(),
            recipe=recipe,
            vault_enum=catalog,
            brief=brief.model_dump(mode="json"),
            edited_duration_sec=60.0,
        )
    ) == valid_hash
    assert _json_hash(
        planner.validate_plan_payload(
            _valid_plan_payload(),
            recipe=recipe,
            vault_enum=catalog,
            brief=brief_path,
            edited_duration_sec=60.0,
        )
    ) == valid_hash

    bad_hash = (
        "2446071116d4dfb165c96cd96df48ac89ddcbb6354c54c3814b3e1fd3594374b"
    )
    bad_result = planner.validate_plan_payload(
        bad_path,
        recipe=recipe,
        vault_enum=catalog,
    )
    assert _json_hash(bad_result) == bad_hash
    assert (bad_result["ok"], bad_result["valid"]) == (False, False)
    assert bad_result["error_code"] == "invalid_edit_plan"
    assert bad_result["violations"][0]["code"] == "schema_validation_error"
    assert bad_result["violations"][0]["field_path"] == "$"

    short_result = planner.validate_plan_payload(
        _valid_plan_payload(),
        recipe=recipe,
        vault_enum=catalog,
        edited_duration_sec=20.0,
    )
    assert _json_hash(short_result) == (
        "250080ddad05b79e0d572f224b73c81b1c7c0b37d769ce950b144354d5ced7d2"
    )
    assert (short_result["ok"], short_result["valid"]) == (False, False)
    assert {
        violation["code"] for violation in short_result["violations"]
    } == {"interval_out_of_bounds"}
    assert {
        violation["field_path"] for violation in short_result["violations"]
    } == {"mographs[0]", "camera_fx[0]", "music[0]", "sfx[0].at_sec"}

    empty_catalog = VaultEnumCatalog.model_validate(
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
    invented = planner.validate_plan_payload(
        _valid_plan_payload(),
        recipe=recipe,
        vault_enum=empty_catalog,
        edited_duration_sec=60.0,
    )
    assert invented["ok"] is False
    assert "asset_not_in_vault_enum" in {
        violation["code"] for violation in invented["violations"]
    }
