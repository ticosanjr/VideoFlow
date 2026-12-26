"""Fase 4 orchestrator tests: EditPlan translation, plan stage and reuse."""

from __future__ import annotations

import json
import math
import shutil
import struct
import wave
from pathlib import Path
from typing import Any

import pytest

from test_orchestrator_modes import FakeWorkerRunner as _BaseFakeWorkerRunner
from vf_core.contracts import JobState, read_json_model, write_json_atomic
from vf_core.edit_plan import EditPlan
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe
from vf_core.recipe_spec import RecipeSpec
from vf_orchestrator import cli as studio_cli
from vf_orchestrator import mcp_server
from vf_orchestrator.models import StudioRunReport, StudioRunSpec
from vf_orchestrator.plan_translator import (
    CARD_KIND_MAP,
    NATIVE_TEMPLATE_NAMES,
    resolve_mograph_template,
    to_audio_payload,
    to_broll_payload,
    to_captions_payload,
    to_mograph_payload,
)
from vf_orchestrator.runner import StudioRunner

CATALOG: dict[str, Any] = {
    "schema_version": 1,
    "tags_by_type": {
        "video": ["tech"],
        "image": ["tech"],
        "sfx": ["sfx:whoosh"],
        "music": ["music:ambient"],
    },
    "labels": ["demo"],
    "audio_ids": {
        "video": ["101:Vault Clip"],
        "image": ["102:Vault Image"],
        "sfx": ["7:Whoosh", "9:Pop"],
        "music": ["8:Ambient"],
    },
    "updated_at_utc": "2026-12-19T00:00:00+00:00",
}


def _make_plan_media(root: Path) -> dict[str, Path]:
    ffmpeg = find_ffmpeg()
    video = root / "plan_video.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=8.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=8.0",
            "-t",
            "8.0",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(video),
        ],
        timeout=120.0,
        stage="test_orchestrator_edit_plan_media",
    )
    broll = root / "broll_asset.mp4"
    shutil.copyfile(video, broll)
    music = root / "music.wav"
    sfx = root / "sfx.wav"
    for path, frequency in ((music, 220.0), (sfx, 880.0)):
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            frames = bytearray()
            for index in range(16000):
                value = int(
                    8000 * math.sin(2 * math.pi * frequency * index / 16000)
                )
                frames.extend(struct.pack("<h", value))
            handle.writeframes(bytes(frames))
    return {"video": video, "broll": broll, "music": music, "sfx": sfx}


@pytest.fixture(scope="module")
def plan_media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("vf_orchestrator_plan_media")
    return _make_plan_media(root)


def _copy_media(templates: dict[str, Path], tmp_path: Path) -> dict[str, Path]:
    target = tmp_path / "media"
    target.mkdir(parents=True, exist_ok=True)
    video = target / "plan_video.mp4"
    shutil.copyfile(templates["video"], video)
    broll = target / "broll_asset.mp4"
    shutil.copyfile(templates["broll"], broll)
    music = target / "music.wav"
    sfx = target / "sfx.wav"
    shutil.copyfile(templates["music"], music)
    shutil.copyfile(templates["sfx"], sfx)
    return {"video": video, "broll": broll, "music": music, "sfx": sfx}


RECIPE_SPEC: dict[str, Any] = {
    "schema_version": 1,
    "slug": "teste_plan",
    "name": "Teste Plan",
    "video_kind": "youtube_long",
    "aspect_preset": "landscape_16_9",
    "decup_profile": "balanced",
    "broll_enabled": True,
    "broll_duration_sec": [1.0, 4.0],
    "broll_coverage_target": [0.1, 0.7],
    "allow_pip_narrator": True,
    "mograph_enabled": True,
    "allowed_mograph_templates": ["lower_third", "site_3d"],
    "mograph_duration_sec": [1.8, 4.0],
    "allow_site_3d": True,
    "camera_fx_enabled": True,
    "allowed_camera_fx": ["zoom_in"],
    "sfx_enabled": True,
    "sfx_cooldown_uses": 3,
    "sfx_min_gap_sec": 0.5,
    "sfx_allowed_tags": ["sfx:whoosh"],
    "music_enabled": True,
    "music_allowed_tags": ["music:ambient"],
    "captions_mode": "smart",
    "editorial_instructions_md": "",
}


def _write_recipe(tmp_path: Path, *, spec: dict[str, Any] | None = None) -> Path:
    payload = dict(spec or RECIPE_SPEC)
    path = tmp_path / f"{payload['slug']}.md"
    path.write_text(
        "<!-- recipe_spec:json\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + "\n-->\n\n# Receita de teste\n",
        encoding="utf-8",
    )
    return path


def _plan_payload(*, slug: str = "teste_plan") -> dict[str, Any]:
    return {
        "schema_version": 1,
        "recipe_slug": slug,
        "aspect_preset": "landscape_16_9",
        "edited_duration_sec": 8.0,
        "brolls": [
            {
                "slot_id": "b1",
                "start_sec": 0.2,
                "end_sec": 2.4,
                "source": "vault_id",
                "vault_asset_id": 101,
                "required_tags": ["tech"],
                "query": "tech",
                "motion": "zoom_in",
                "pip_narrator": True,
                "pip_corner": "top_right",
                "reason": "ilustrar abertura",
            }
        ],
        "mographs": [
            {
                "slot_id": "m1",
                "start_sec": 2.0,
                "end_sec": 4.5,
                "template": "lower_third",
                "params": {"name": "Ana"},
                "dock": "bottom",
                "alpha": True,
                "sync_sfx_tag": "sfx:whoosh",
                "reason": "identificar apresentadora",
            },
            {
                "slot_id": "m2",
                "start_sec": 5.0,
                "end_sec": 7.0,
                "template": "site_3d",
                "params": {"url": "https://example.com", "title": "Demo"},
                "reason": "mostrar site",
            },
        ],
        "camera_fx": [
            {
                "slot_id": "fx1",
                "start_sec": 0.1,
                "end_sec": 1.8,
                "effect": "zoom_in",
                "intensity": 1.1,
                "reason": "ênfase",
            }
        ],
        "sfx": [
            {
                "slot_id": "s1",
                "at_sec": 2.7,
                "vault_asset_id": 7,
                "required_tags": ["sfx:whoosh"],
                "linked_slot_id": "m1",
                "gain_db": -18.0,
                "reason": "entrada do card",
            }
        ],
        "music": [
            {
                "slot_id": "a1",
                "start_sec": 0.0,
                "end_sec": 7.9,
                "vault_asset_id": 8,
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


class EditPlanWorkerRunner(_BaseFakeWorkerRunner):
    """Mock worker runner that adds vf-planner and records plan payloads."""

    def __init__(
        self,
        *,
        plan_payload: dict[str, Any] | None = None,
        plan_error: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.plan_payload = plan_payload
        self.plan_error = plan_error
        self.planner_commands: list[list[str]] = []
        self.planner_plan_calls: list[list[str]] = []
        self.site3d_calls: list[list[str]] = []
        self.render_card_calls: list[list[str]] = []
        self.render_template_calls: list[list[str]] = []
        self.broll_items_seen: list[list[dict[str, Any]]] = []
        self.mograph_items_seen: list[list[dict[str, Any]]] = []
        self.audio_music_seen: list[list[dict[str, Any]]] = []
        self.audio_sfx_seen: list[list[dict[str, Any]]] = []
        self.audio_apply_calls: list[list[str]] = []

    def __call__(self, command: list[str], **kwargs: Any) -> dict[str, Any]:
        binary = command[4] if len(command) > 4 else ""
        args = command[5:] if len(command) > 5 else []
        if binary == "vf-planner":
            self.calls.append(list(command))
            self.planner_commands.append(list(command))
            subcommand = args[0] if args else ""
            if subcommand == "plan":
                self.planner_plan_calls.append(list(command))
                if self.plan_error is not None:
                    return dict(self.plan_error)
                plan_payload = dict(self.plan_payload or {})
                output = self._arg(args, "--output")
                if output:
                    write_json_atomic(Path(output), plan_payload)
                return {
                    "ok": True,
                    "mode": "llm_api",
                    "edit_plan": plan_payload,
                    "edit_plan_path": output,
                }
            if subcommand == "build-brief":
                output = self._arg(args, "--output")
                brief = {
                    "schema_version": 1,
                    "recipe_slug": "teste_plan",
                    "recipe_name": "Teste Plan",
                    "recipe": RECIPE_SPEC,
                    "edited_duration_sec": 8.0,
                    "windows": [],
                    "vault_empty": False,
                    "vault_enum": CATALOG,
                    "audio_ids": {"sfx": ["7:Whoosh"], "music": ["8:Ambient"]},
                    "allowed_tags_by_type": CATALOG["tags_by_type"],
                    "available_b_roll_sources": [],
                }
                if output:
                    write_json_atomic(Path(output), brief)
                return {"ok": True, "brief": brief, "brief_path": output}
            return {"ok": True}
        if (
            binary == "vf-mograph"
            and args
            and args[0] in {"render-site3d", "render-card", "render-template"}
        ):
            self.calls.append(list(command))
            subcommand = args[0]
            out = Path(self._arg(args, "--out"))
            duration = float(self._arg(args, "--duration") or 2.0)
            peak_frame_ms = int(round(duration * 0.16 * 1000.0))
            template = ""
            if subcommand == "render-site3d":
                self.site3d_calls.append(list(command))
                template = "site_3d"
            elif subcommand == "render-card":
                self.render_card_calls.append(list(command))
                template = f"card:{self._arg(args, '--kind')}"
            else:
                self.render_template_calls.append(list(command))
                template = self._arg(args, "--template")
            return {
                "ok": True,
                "path": str(out),
                "has_alpha": True,
                "template": template,
                "peak_frame_ms": peak_frame_ms,
                "timing": {
                    "duration_ms": int(round(duration * 1000.0)),
                    "peak_frame_ms": peak_frame_ms,
                },
            }
        if binary == "vf-broll" and args and args[0] == "apply":
            items_path = Path(self._arg(args, "--items"))
            self.broll_items_seen.append(
                json.loads(items_path.read_text(encoding="utf-8"))
            )
        if binary == "vf-mograph" and args and args[0] == "apply":
            items_path = Path(self._arg(args, "--items"))
            self.mograph_items_seen.append(
                json.loads(items_path.read_text(encoding="utf-8"))
            )
        if binary == "vf-audio" and args and args[0] == "apply":
            self.audio_apply_calls.append(list(command))
            music_path = self._arg(args, "--music")
            sfx_path = self._arg(args, "--sfx")
            if music_path:
                self.audio_music_seen.append(
                    json.loads(Path(music_path).read_text(encoding="utf-8"))
                )
            if sfx_path:
                self.audio_sfx_seen.append(
                    json.loads(Path(sfx_path).read_text(encoding="utf-8"))
                )
        return super().__call__(command, **kwargs)

    def _handle_vault(self, args: list[str]) -> dict[str, Any]:
        if args and args[0] == "catalog-enum":
            return CATALOG
        return super()._handle_vault(args)


def _make_runner(
    media: dict[str, Path],
    *,
    plan_payload: dict[str, Any] | None = None,
    plan_error: dict[str, Any] | None = None,
) -> tuple[StudioRunner, EditPlanWorkerRunner]:
    fake = EditPlanWorkerRunner(
        plan_payload=plan_payload,
        plan_error=plan_error,
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    return StudioRunner(worker_runner=fake, timeout_sec=30.0), fake


def _job_path(output_dir: Path) -> Path:
    candidates = sorted((output_dir / "_dados" / "state").glob("*_job_state.json"))
    assert candidates, "job state file not found"
    return candidates[0]


def test_plan_translator_payloads_preserve_intents() -> None:
    plan = EditPlan.model_validate(_plan_payload())

    broll = to_broll_payload(plan)
    assert broll["count"] == 1
    placement = broll["placements"][0]
    assert placement["slot_id"] == "b1"
    assert placement["vault_asset_id"] == 101
    assert placement["motion"] == "zoom_in"
    assert placement["pip_narrator"] is True
    assert placement["pip_corner"] == "top_right"
    assert placement["required_tags"] == ["tech"]
    assert broll["items"] == broll["placements"]

    mograph = to_mograph_payload(plan)
    assert [item["slot_id"] for item in mograph["lower_third"]] == ["m1"]
    assert [item["slot_id"] for item in mograph["site_3d"]] == ["m2"]
    assert mograph["site_3d"][0]["template"] == "site_3d"
    assert len(mograph["camera_fx"]) == 1
    camera_item = mograph["camera_fx"][0]
    assert camera_item["kind"] == "camera_fx"
    assert camera_item["effect"] == "zoom_in"
    assert camera_item["intensity"] == 1.1
    assert len(mograph["items"]) == 3

    audio = to_audio_payload(plan)
    assert audio["source_mode"] == "vault_only"
    assert audio["music"][0]["vault_asset_id"] == 8
    assert audio["music"][0]["duck_gain_db"] == -28.0
    sfx = audio["sfx"][0]
    assert sfx["linked_slot_id"] == "m1"
    assert sfx["linked_asset_id"] == "m1"
    assert sfx["vault_asset_id"] == 7
    assert sfx["category"] == "whoosh"

    captions = to_captions_payload(plan)
    assert captions == {
        "enabled": True,
        "mode": "smart",
        "aspect_preset": "landscape_16_9",
        "safe_area_enforced": True,
    }


def test_llm_plan_stage_runs_between_decup_and_media_workers(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    payload = _plan_payload()
    studio, fake = _make_runner(media, plan_payload=payload)
    out = tmp_path / "plan_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="llm_api",
        decup_engine="vf_cut",
        decup_profile="balanced",
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    assert report.stages_completed == [
        "decup",
        "plan",
        "broll",
        "mograph",
        "audio",
        "captions",
        "finalize",
    ]
    assert report.artifacts["plan"]["source"] == "llm_api"
    assert (out / "_dados" / "state" / "edit_plan.json").is_file()
    assert (out / "_dados" / "state" / "planner_brief.json").is_file()
    assert len(fake.planner_plan_calls) == 1
    planner_cmd = fake.planner_plan_calls[0]
    assert "--mode" in planner_cmd
    assert planner_cmd[planner_cmd.index("--mode") + 1] == "llm_api"
    assert recipe_path.name in planner_cmd[planner_cmd.index("--recipe") + 1]

    broll_items = fake.broll_items_seen[0]
    assert broll_items[0]["pip_narrator"] is True
    assert broll_items[0]["pip_corner"] == "top_right"
    assert broll_items[0]["vault_asset_id"] == 101
    search_cmd = fake.calls_for("vf-broll", "search")[0]
    assert search_cmd[search_cmd.index("--source-mode") + 1] == "vault_first"
    assert "--asset-id" in search_cmd
    assert "--allow-external-fallback" in search_cmd

    motion_items = fake.mograph_items_seen[0]
    kinds = [item["kind"] for item in motion_items]
    assert kinds.count("graphic") == 2
    assert kinds.count("camera_fx") == 1
    render_card = fake.render_card_calls
    assert render_card
    assert render_card[0][render_card[0].index("--kind") + 1] == "lower_third"
    assert not fake.render_template_calls
    assert len(fake.site3d_calls) == 1

    audio_searches = fake.calls_for("vf-audio", "search")
    assert audio_searches
    for command in audio_searches:
        assert command[command.index("--source-mode") + 1] == "vault_only"
        assert "--allow-external-fallback" not in command
    sfx_items = fake.audio_sfx_seen[0]
    assert "linked_slot_id" not in sfx_items[0]
    assert sfx_items[0]["event_asset_id"] == "m1"
    assert "audio_linked_slot_id_dropped_for_worker_compat" not in report.warnings
    music_items = fake.audio_music_seen[0]
    assert music_items[0]["vault_asset_id"] == 8
    captions_cmd = fake.calls_for("vf-captions", "generate")[0]
    assert captions_cmd[captions_cmd.index("--mode") + 1] == "smart"
    # Ordered flow: plan worker is invoked before broll/mograph workers.
    ordered_binaries = [cmd[4] for cmd in fake.calls]
    plan_index = ordered_binaries.index("vf-planner")
    broll_apply_index = next(
        index
        for index, cmd in enumerate(fake.calls)
        if cmd[4] == "vf-broll" and "apply" in cmd
    )
    assert plan_index < broll_apply_index


def test_reuse_plan_skips_planner_and_invalidates_stale_duration(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    studio, fake = _make_runner(media, plan_payload=_plan_payload())
    out = tmp_path / "reuse_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="llm_api",
        reuse_plan=True,
        stages=["decup", "plan"],
    )
    first = studio.run(spec)
    assert first.ok is True, first.errors
    assert len(fake.planner_plan_calls) == 1
    assert first.artifacts["plan"]["source"] == "llm_api"
    plan_path = out / "_dados" / "state" / "edit_plan.json"
    assert plan_path.is_file()

    job_path = _job_path(out)
    job = read_json_model(job_path, JobState)
    write_json_atomic(
        job_path,
        job.model_copy(
            update={
                "completed_stages": [
                    stage for stage in job.completed_stages if stage != "plan"
                ]
            }
        ),
    )
    second = studio.run(spec)
    assert second.ok is True, second.errors
    assert len(fake.planner_plan_calls) == 1
    assert second.artifacts["plan"]["source"] == "reused"
    assert second.artifacts["plan"]["reused"] is True

    stale = json.loads(plan_path.read_text(encoding="utf-8"))
    stale["edited_duration_sec"] = 99.0
    write_json_atomic(plan_path, stale)
    job = read_json_model(job_path, JobState)
    write_json_atomic(
        job_path,
        job.model_copy(
            update={
                "completed_stages": [
                    stage for stage in job.completed_stages if stage != "plan"
                ]
            }
        ),
    )
    third = studio.run(spec)
    assert third.ok is True, third.errors
    assert len(fake.planner_plan_calls) == 2
    assert third.artifacts["plan"]["source"] == "llm_api"


def test_explicit_plan_runs_without_planner_and_invalid_aborts_before_media(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    explicit = tmp_path / "explicit_edit_plan.json"
    write_json_atomic(explicit, _plan_payload())

    studio, fake = _make_runner(media)
    out = tmp_path / "explicit_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(explicit),
        stages=["decup", "plan", "broll", "mograph", "audio", "captions"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    assert fake.planner_commands == []
    assert report.artifacts["plan"]["source"] == "explicit_plan"
    assert (out / "_dados" / "state" / "edit_plan.json").is_file()
    assert len(fake.broll_items_seen) == 1
    assert len(fake.mograph_items_seen) == 1

    invalid_payload = _plan_payload()
    invalid_payload["brolls"].append(
        {
            "slot_id": "b2",
            "start_sec": 1.0,
            "end_sec": 2.0,
            "source": "vault_id",
            "vault_asset_id": 101,
            "required_tags": ["tech"],
        }
    )
    invalid_path = tmp_path / "invalid_edit_plan.json"
    write_json_atomic(invalid_path, invalid_payload)
    invalid_studio, invalid_fake = _make_runner(media)
    invalid_out = tmp_path / "invalid_out"
    invalid_spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(invalid_out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(invalid_path),
        stages=[
            "decup",
            "plan",
            "broll",
            "mograph",
            "audio",
            "captions",
            "finalize",
        ],
    )
    failed = invalid_studio.run(invalid_spec)
    assert failed.ok is False
    assert failed.stages_failed == ["plan"]
    assert failed.errors[0]["stage"] == "plan"
    assert failed.errors[0]["code"] == "invalid_edit_plan"
    violation_codes = {
        item["code"] for item in failed.errors[0]["details"]["violations"]
    }
    assert "track_overlap_v2" in violation_codes
    assert not invalid_fake.calls_for("vf-broll", "search")
    assert not invalid_fake.calls_for("vf-broll", "apply")
    assert not invalid_fake.calls_for("vf-mograph", "render-template")
    assert not invalid_fake.calls_for("vf-mograph", "apply")
    assert not invalid_fake.calls_for("vf-audio", "apply")
    assert not invalid_fake.calls_for("vf-captions", "generate")

    broken_path = tmp_path / "broken_edit_plan.json"
    broken_path.write_text("{not-json", encoding="utf-8")
    broken_spec = invalid_spec.model_copy(
        update={"edit_plan_path": str(broken_path)}
    )
    broken_out = tmp_path / "broken_out"
    broken_spec = broken_spec.model_copy(update={"output_dir": str(broken_out)})
    broken_studio, broken_fake = _make_runner(media)
    broken = broken_studio.run(broken_spec)
    assert broken.ok is False
    assert broken.errors[0]["stage"] == "plan"
    assert broken.errors[0]["code"] == "invalid_edit_plan"
    assert broken_fake.calls == []
    assert not broken_fake.calls_for("vf-broll", "apply")


def test_plan_only_produces_editable_plan_and_run_with_edit_plan(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    studio, fake = _make_runner(media, plan_payload=_plan_payload())
    out = tmp_path / "plan_only_real"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="llm_api",
    )
    report = studio.run_plan_only(spec)
    assert report.ok is True, report.errors
    assert report.stages_completed == ["decup", "plan"]
    plan_path = out / "_dados" / "state" / "edit_plan.json"
    assert plan_path.is_file()
    scene_map_path = out / "_dados" / "state" / "scene_map.json"
    assert scene_map_path.is_file()
    assert not fake.calls_for("vf-broll", "search")
    assert not fake.calls_for("vf-broll", "apply")
    assert not fake.calls_for("vf-mograph", "render-template")
    assert not fake.calls_for("vf-mograph", "apply")
    assert not fake.calls_for("vf-audio", "apply")
    assert not fake.calls_for("vf-captions", "generate")

    edited_payload = json.loads(plan_path.read_text(encoding="utf-8"))
    edited_payload["brolls"][0]["start_sec"] = 0.5
    edited_payload["brolls"][0]["end_sec"] = 2.0
    edited_path = tmp_path / "edited_edit_plan.json"
    write_json_atomic(edited_path, edited_payload)

    out2 = tmp_path / "run_with_edited_plan"
    studio2, fake2 = _make_runner(media)
    spec2 = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out2),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(edited_path),
        stages=["decup", "plan", "broll", "mograph", "audio", "captions"],
    )
    report2 = studio2.run(spec2)
    assert report2.ok is True, report2.errors
    assert report2.artifacts["plan"]["source"] == "explicit_plan"
    assert fake2.planner_plan_calls == []
    items = fake2.broll_items_seen[0]
    assert items[0]["start_sec"] == 0.5
    assert items[0]["end_sec"] == 2.0


def test_run_with_missing_or_invalid_edit_plan_fails_before_workers(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    missing = tmp_path / "missing_plan.json"
    broken = tmp_path / "broken_plan.json"
    broken.write_text("{not-json", encoding="utf-8")
    for path, expected_code in (
        (missing, "file_not_found"),
        (broken, "invalid_edit_plan"),
    ):
        studio, fake = _make_runner(media)
        out = tmp_path / f"preflight_{expected_code}"
        spec = StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            recipe_slug=str(recipe_path),
            planner_mode="explicit_plan",
            edit_plan_path=str(path),
            stages=["decup", "plan", "broll", "mograph", "audio", "captions"],
        )
        report = studio.run(spec)
        assert report.ok is False
        assert report.errors[0]["stage"] == "plan"
        assert report.errors[0]["code"] == expected_code
        assert fake.calls == []


def test_disabled_recipe_stages_are_marked_skipped(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    disabled_recipe = {
        **RECIPE_SPEC,
        "slug": "decupar_plan",
        "name": "Decupar Plan",
        "broll_enabled": False,
        "broll_coverage_target": [0.0, 0.0],
        "allow_pip_narrator": False,
        "mograph_enabled": False,
        "allowed_mograph_templates": [],
        "allow_site_3d": False,
        "camera_fx_enabled": False,
        "allowed_camera_fx": [],
        "sfx_enabled": False,
        "sfx_allowed_tags": [],
        "music_enabled": False,
        "music_allowed_tags": [],
        "captions_mode": "off",
    }
    recipe_path = _write_recipe(tmp_path, spec=disabled_recipe)
    empty_plan = {
        "schema_version": 1,
        "recipe_slug": "decupar_plan",
        "aspect_preset": "landscape_16_9",
        "edited_duration_sec": 8.0,
        "brolls": [],
        "mographs": [],
        "camera_fx": [],
        "sfx": [],
        "music": [],
        "captions": {
            "enabled": False,
            "mode": "off",
            "safe_area_enforced": True,
        },
    }
    plan_path = tmp_path / "empty_plan.json"
    write_json_atomic(plan_path, empty_plan)
    studio, fake = _make_runner(media)
    out = tmp_path / "disabled_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "broll", "mograph", "audio", "captions"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    assert {"broll", "mograph", "audio", "captions"} <= set(
        report.stages_skipped
    )
    job = read_json_model(_job_path(out), JobState)
    assert {"broll", "mograph", "audio", "captions"} <= set(
        job.skipped_stages
    )
    assert not fake.calls_for("vf-broll", "search")
    assert not fake.calls_for("vf-mograph", "render-template")
    assert not fake.calls_for("vf-mograph", "apply")
    assert not fake.calls_for("vf-audio", "apply")
    assert not fake.calls_for("vf-captions", "generate")


def test_cli_plan_flags_plan_only_and_mcp_parameters(
    plan_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = studio_cli.build_parser()
    args = parser.parse_args(
        [
            "run",
            "video.mp4",
            "--output-dir",
            str(tmp_path / "out"),
            "--recipe",
            "teste_completo",
            "--edit-plan",
            "plan.json",
            "--planner-mode",
            "explicit_plan",
            "--no-reuse-plan",
        ]
    )
    spec = studio_cli._spec_from_args(args, mode="single")
    assert spec.recipe_slug == "teste_completo"
    assert spec.edit_plan_path == "plan.json"
    assert spec.planner_mode == "explicit_plan"
    assert spec.reuse_plan is False

    captured: dict[str, Any] = {}

    def fake_run_plan_only(
        spec: StudioRunSpec,
        **kwargs: Any,
    ) -> StudioRunReport:
        captured["spec"] = spec
        captured["kwargs"] = kwargs
        return StudioRunReport(
            ok=True,
            stages_completed=["decup", "plan"],
        )

    monkeypatch.setattr(studio_cli, "run_plan_only", fake_run_plan_only)
    rc = studio_cli.main(
        [
            "plan-only",
            str(tmp_path / "video.mp4"),
            "--output-dir",
            str(tmp_path / "plan_only_out"),
            "--recipe",
            "teste_completo",
            "--planner-mode",
            "off",
        ]
    )
    assert rc == 0
    assert captured["spec"].stages == ["decup", "plan"]
    assert captured["spec"].recipe_slug == "teste_completo"
    assert captured["spec"].planner_mode == "off"

    import inspect

    tool_fn = getattr(mcp_server.studio_run, "fn", mcp_server.studio_run)
    signature = inspect.signature(tool_fn)
    assert {
        "recipe_slug",
        "edit_plan_path",
        "planner_mode",
        "reuse_plan",
    } <= set(signature.parameters)
    mcp_spec = mcp_server._build_spec(
        inputs=[str(tmp_path / "video.mp4")],
        recipe_slug="teste_completo",
        edit_plan_path="plan.json",
        planner_mode="explicit_plan",
        reuse_plan=False,
    )
    assert mcp_spec.recipe_slug == "teste_completo"
    assert mcp_spec.edit_plan_path == "plan.json"
    assert mcp_spec.planner_mode == "explicit_plan"
    assert mcp_spec.reuse_plan is False



CARD_TEMPLATE_KINDS: list[tuple[str, str]] = [
    ("tweet_card", "tweet"),
    ("headline_card", "headline"),
    ("news_brief_card", "news_brief"),
    ("stat_card", "stat"),
    ("chart_card", "chart"),
    ("comparison_card", "comparison"),
    ("list_timeline_card", "list_timeline"),
    ("lower_third_card", "lower_third"),
    ("metric_grid_card", "metric_grid"),
    ("chapter_title_card", "chapter_title"),
    ("code_card", "code"),
    ("quote_card", "quote"),
    ("social_comment_card", "social_comment"),
]


def test_plan_translator_maps_all_cards_site3d_and_native_templates() -> None:
    assert CARD_KIND_MAP["tweet_card"] == "tweet"
    assert CARD_KIND_MAP["quote_card"] == "quote"
    assert CARD_KIND_MAP["lower_third_card"] == "lower_third"
    canonical_kinds = (
        "tweet",
        "headline",
        "quote",
        "stat",
        "comparison",
        "chart",
        "code",
        "list_timeline",
        "social_comment",
        "news_brief",
        "lower_third",
        "chapter_title",
        "metric_grid",
    )
    for canonical in canonical_kinds:
        assert resolve_mograph_template(canonical) == ("card", canonical)
        assert resolve_mograph_template(f"{canonical}_card") == (
            "card",
            canonical,
        )
    assert resolve_mograph_template("site_3d") == ("site_3d", "site_3d")
    assert "quote_card" in NATIVE_TEMPLATE_NAMES
    for native in (
        "kpi_counter",
        "bar_chart",
        "news_card",
        "kinetic_title",
        "callout_box",
        "line_chart",
        "donut_chart",
        "comparison_table",
        "timeline_steps",
        "bullet_checklist",
        "code_block",
        "terminal_command",
        "architecture_flow",
        "prompt_card",
    ):
        assert resolve_mograph_template(native) == ("template", native)
    assert resolve_mograph_template("nao_existe") == ("", "")

    payload = _plan_payload()
    payload["edited_duration_sec"] = 20.0
    mographs: list[dict[str, Any]] = []
    for index, (template, _kind) in enumerate(CARD_TEMPLATE_KINDS):
        start = round(index * 0.4, 2)
        mographs.append(
            {
                "slot_id": (
                    "mograph:card 01" if index == 0 else f"card_{index + 1:02d}"
                ),
                "start_sec": start,
                "end_sec": round(start + 0.3, 2),
                "template": template,
                "params": {},
                "reason": "card",
            }
        )
    mographs.append(
        {
            "slot_id": "site_01",
            "start_sec": 6.0,
            "end_sec": 6.3,
            "template": "site_3d",
            "params": {"url": "https://example.com"},
            "reason": "site",
        }
    )
    mographs.append(
        {
            "slot_id": "native_01",
            "start_sec": 7.0,
            "end_sec": 9.0,
            "template": "kpi_counter",
            "params": {"value_to": 42, "label": "x"},
            "reason": "native",
        }
    )
    mographs.append(
        {
            "slot_id": "native_02",
            "start_sec": 10.0,
            "end_sec": 14.0,
            "template": "lower_third",
            "params": {"name": "Ana"},
            "reason": "lower third",
        }
    )
    payload["mographs"] = mographs
    payload["brolls"] = []
    payload["camera_fx"] = []
    payload["music"] = []
    payload["sfx"] = [
        {
            "slot_id": "s1",
            "at_sec": 0.1,
            "vault_asset_id": 7,
            "required_tags": ["sfx:whoosh"],
            "linked_slot_id": "mograph:card 01",
            "gain_db": -18.0,
            "reason": "entrada",
        }
    ]
    plan = EditPlan.model_validate(payload)
    mograph = to_mograph_payload(plan)
    assert len(mograph["cards"]) == 14
    assert [item["category"] for item in mograph["cards"]] == ["card"] * 14
    assert [item["canonical_template"] for item in mograph["cards"]] == [
        *(kind for _template, kind in CARD_TEMPLATE_KINDS),
        "lower_third",
    ]
    assert [item["slot_id"] for item in mograph["site_3d"]] == ["site_01"]
    assert [item["template"] for item in mograph["lower_third"]] == [
        "lower_third_card",
        "lower_third",
    ]
    assert {
        item["category"] for item in mograph["lower_third"]
    } == {"card"}
    assert sorted(item["template"] for item in mograph["templates"]) == [
        "kpi_counter",
    ]
    special_card = next(
        item for item in mograph["items"] if item["slot_id"] == "mograph:card 01"
    )
    audio = to_audio_payload(plan)
    sfx = audio["sfx"][0]
    assert sfx["linked_slot_id"] == "mograph:card 01"
    assert sfx["event_asset_id"] == special_card["asset_id"]
    assert sfx["linked_asset_id"] == special_card["asset_id"]
    assert sfx["event_asset_id"] == "mograph_card_01"


def test_planned_mograph_routes_all_cards_site3d_native_and_syncs_sfx(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    allowed = [template for template, _kind in CARD_TEMPLATE_KINDS]
    allowed.extend(["site_3d", "kpi_counter", "lower_third"])
    recipe_payload = {
        **RECIPE_SPEC,
        "slug": "cards_plan",
        "allowed_mograph_templates": allowed,
        "mograph_duration_sec": [0.2, 4.0],
    }
    recipe_path = _write_recipe(tmp_path, spec=recipe_payload)
    plan_payload = _plan_payload(slug="cards_plan")
    plan_payload["brolls"] = []
    mographs: list[dict[str, Any]] = []
    for index, (template, _kind) in enumerate(CARD_TEMPLATE_KINDS):
        start = round(index * 0.3, 2)
        mographs.append(
            {
                "slot_id": (
                    "mograph:card 01" if index == 0 else f"card_{index + 1:02d}"
                ),
                "start_sec": start,
                "end_sec": round(start + 0.3, 2),
                "template": template,
                "params": {},
                "reason": "card",
            }
        )
    mographs.append(
        {
            "slot_id": "site_01",
            "start_sec": 3.9,
            "end_sec": 5.9,
            "template": "site_3d",
            "params": {"url": "https://example.com", "title": "Demo"},
            "reason": "site",
        }
    )
    mographs.append(
        {
            "slot_id": "native_01",
            "start_sec": 5.9,
            "end_sec": 7.9,
            "template": "kpi_counter",
            "params": {"value_to": 42, "label": "x"},
            "reason": "native",
        }
    )
    plan_payload["mographs"] = mographs
    plan_payload["sfx"] = [
        {
            "slot_id": "s1",
            "at_sec": 0.1,
            "vault_asset_id": 7,
            "required_tags": ["sfx:whoosh"],
            "linked_slot_id": "mograph:card 01",
            "gain_db": -18.0,
            "reason": "entrada do card",
        }
    ]
    plan_payload["music"] = []
    plan_path = tmp_path / "cards_edit_plan.json"
    write_json_atomic(plan_path, plan_payload)
    studio, fake = _make_runner(media)
    out = tmp_path / "cards_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "mograph", "audio"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    assert len(fake.render_card_calls) == 13
    rendered_kinds = [
        command[command.index("--kind") + 1]
        for command in fake.render_card_calls
    ]
    assert sorted(rendered_kinds) == sorted(
        kind for _template, kind in CARD_TEMPLATE_KINDS
    )
    assert len(fake.site3d_calls) == 1
    assert len(fake.render_template_calls) == 1
    template_cmd = fake.render_template_calls[0]
    assert template_cmd[template_cmd.index("--template") + 1] == "kpi_counter"
    motion_items = fake.mograph_items_seen[0]
    by_asset = {str(item["asset_id"]): item for item in motion_items}
    special = by_asset["mograph_card_01"]
    assert special["asset_id"] == "mograph_card_01"
    assert special["peak_frame_ms"] == int(round(0.3 * 0.16 * 1000.0))
    native = by_asset["native_01"]
    assert native["peak_frame_ms"] == int(round(2.0 * 0.16 * 1000.0))
    sfx_items = fake.audio_sfx_seen[0]
    assert "linked_slot_id" not in sfx_items[0]
    assert sfx_items[0]["event_asset_id"] == special["asset_id"]
    assert sfx_items[0]["event_asset_id"] == "mograph_card_01"
    assert "audio_linked_slot_id_dropped_for_worker_compat" not in report.warnings


def test_planned_mograph_unknown_template_fails_closed(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_payload = {
        **RECIPE_SPEC,
        "slug": "unknown_template_plan",
        "allowed_mograph_templates": ["template_desconhecido"],
        "mograph_duration_sec": [0.2, 4.0],
    }
    recipe_path = _write_recipe(tmp_path, spec=recipe_payload)
    plan_payload = _plan_payload(slug="unknown_template_plan")
    plan_payload["brolls"] = []
    plan_payload["sfx"] = []
    plan_payload["music"] = []
    plan_payload["mographs"] = [
        {
            "slot_id": "m1",
            "start_sec": 0.2,
            "end_sec": 2.4,
            "template": "template_desconhecido",
            "params": {},
            "reason": "invalido",
        }
    ]
    plan_path = tmp_path / "unknown_edit_plan.json"
    write_json_atomic(plan_path, plan_payload)
    studio, fake = _make_runner(media)
    out = tmp_path / "unknown_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "mograph"],
    )
    report = studio.run(spec)
    assert report.ok is False
    assert report.stages_failed == ["mograph"]
    assert report.errors[0]["stage"] == "mograph"
    assert report.errors[0]["code"] == "unknown_mograph_template"
    assert not fake.render_card_calls
    assert not fake.render_template_calls
    assert not fake.site3d_calls
    assert not fake.calls_for("vf-mograph", "apply")


def test_planned_broll_selection_uses_global_unique_pool_for_six_slots(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    from PIL import Image as _Image

    from vf_orchestrator import runner as studio_runner

    media = _copy_media(plan_media, tmp_path)
    video_paths: list[Path] = []
    for index in range(3):
        target = tmp_path / f"video_pool_{index}.mp4"
        target.write_bytes(f"fake-unique-video-{index}".encode())
        video_paths.append(target)
    image_paths: list[Path] = []
    for index in range(3):
        target = tmp_path / f"image_pool_{index}.png"
        _Image.new("RGB", (1280, 720), (30 + index * 20, 120, 90)).save(
            target,
            format="PNG",
        )
        image_paths.append(target)
    video_pool = [
        {
            "candidate_id": f"local-video-{index + 1}",
            "kind": "video",
            "provider": "local",
            "title": f"Video {index + 1}",
            "creator": "Local",
            "license": "local_curated",
            "source_url": "",
            "local_path": str(path),
            "relevance_score": 0.9,
        }
        for index, path in enumerate(video_paths)
    ]
    image_pool = [
        {
            "candidate_id": f"local-image-{index + 1}",
            "kind": "image",
            "provider": "local",
            "title": f"Image {index + 1}",
            "creator": "Local",
            "license": "local_curated",
            "source_url": "",
            "local_path": str(path),
            "relevance_score": 0.9,
        }
        for index, path in enumerate(image_paths)
    ]

    class _PoolRunner(EditPlanWorkerRunner):
        def _handle_broll(self, args: list[str]) -> dict[str, Any]:
            if args and args[0] == "search":
                kind = self._arg(args, "--kind") or "any"
                pool = image_pool if kind == "image" else video_pool
                return {
                    "ok": True,
                    "query": self._arg(args, "--query"),
                    "kind": kind,
                    "orientation": self._arg(args, "--orientation"),
                    "candidates": [dict(item) for item in pool],
                    "count": len(pool),
                    "warnings": [],
                }
            return super()._handle_broll(args)

    fake = _PoolRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    payload = _plan_payload()
    kinds = ["video", "video", "video", "image", "image", "image"]
    payload["brolls"] = [
        {
            "slot_id": f"b{index + 1}",
            "start_sec": round(0.2 + index * 1.25, 2),
            "end_sec": round(1.35 + index * 1.25, 2),
            "source": "vault_tags",
            "kind": kinds[index],
            "required_tags": [],
            "query": f"shared query {index + 1}",
            "motion": "zoom_in",
            "reason": "unique pool selection",
        }
        for index in range(6)
    ]
    payload["sfx"] = []
    payload["music"] = []
    plan_path = tmp_path / "unique_six_plan.json"
    write_json_atomic(plan_path, payload)
    recipe_path = _write_recipe(tmp_path)
    out = tmp_path / "unique_six_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "broll"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    assert fake.broll_items_seen
    placements = fake.broll_items_seen[0]
    assert len(placements) == 6
    candidate_ids = [str(item.get("candidate_id")) for item in placements]
    local_paths = [str(item.get("local_path")) for item in placements]
    assert len(set(candidate_ids)) == 6
    assert len(set(local_paths)) == 6
    assert [item.get("kind") for item in placements] == kinds
    assert all(
        "--shared-cache-dir" in command
        and "--forbid-any-source-reuse" in command
        for command in fake.calls_for("vf-broll", "apply")
    )
    normalized = studio_runner._dedupe_prefixed_warnings(
        [
            "broll:vault_fallback_to_external",
            "broll_vault_fallback_to_external",
        ]
    )
    assert normalized == ["broll:vault_fallback_to_external"]


def test_planned_broll_query_only_and_fallback_flags(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    payload = _plan_payload()
    payload["brolls"] = [
        {
            "slot_id": "b1",
            "start_sec": 0.2,
            "end_sec": 2.4,
            "source": "vault_tags",
            "required_tags": [],
            "query": "city street at night",
            "motion": "zoom_in",
            "reason": "fallback externo",
        }
    ]
    payload["sfx"] = []
    payload["music"] = []
    plan_path = tmp_path / "query_only_plan.json"
    write_json_atomic(plan_path, payload)
    spec_default = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(tmp_path / "fallback_default"),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "broll"],
    )
    assert spec_default.allow_external_fallback is True
    assert spec_default.audio_allow_external_fallback is False
    studio, fake = _make_runner(media)
    report = studio.run(spec_default)
    assert report.ok is True, report.errors
    search_cmd = fake.calls_for("vf-broll", "search")[0]
    assert search_cmd[search_cmd.index("--source-mode") + 1] == "vault_first"
    assert "--allow-external-fallback" in search_cmd
    assert "--no-external-fallback" not in search_cmd
    assert "--required-tag" not in search_cmd

    spec_disabled = spec_default.model_copy(
        update={
            "output_dir": str(tmp_path / "fallback_disabled"),
            "allow_external_fallback": False,
        }
    )
    studio_off, fake_off = _make_runner(media)
    report_off = studio_off.run(spec_disabled)
    assert report_off.ok is True, report_off.errors
    search_off = fake_off.calls_for("vf-broll", "search")[0]
    assert search_off[search_off.index("--source-mode") + 1] == "vault_only"
    assert "--no-external-fallback" in search_off
    assert "--allow-external-fallback" not in search_off

    parser = studio_cli.build_parser()
    default_args = parser.parse_args(["run", str(media["video"])])
    default_spec = studio_cli._spec_from_args(default_args, mode="single")
    assert default_spec.allow_external_fallback is True
    assert default_spec.audio_allow_external_fallback is False
    off_args = parser.parse_args(
        [
            "run",
            str(media["video"]),
            "--no-external-fallback",
            "--audio-allow-external-fallback",
        ]
    )
    off_spec = studio_cli._spec_from_args(off_args, mode="single")
    assert off_spec.allow_external_fallback is False
    assert off_spec.audio_allow_external_fallback is True


def test_plan_translator_honors_recipe_flags_without_phantom_workers() -> None:
    plan = EditPlan.model_validate(_plan_payload())
    disabled = RecipeSpec.model_validate(
        {
            **RECIPE_SPEC,
            "slug": "disabled_flags",
            "name": "Disabled Flags",
            "hide_v1": True,
            "broll_enabled": False,
            "mograph_enabled": False,
            "camera_fx_enabled": False,
            "sfx_enabled": False,
            "music_enabled": False,
            "captions_mode": "off",
        }
    )
    broll = to_broll_payload(plan, recipe=disabled)
    assert broll["enabled"] is False
    assert broll["items"] == []
    assert broll["count"] == 0
    assert broll["hide_v1"] is True
    assert broll["full_cover"] is True

    mograph = to_mograph_payload(plan, recipe=disabled)
    assert mograph["enabled"] is False
    assert mograph["mograph_enabled"] is False
    assert mograph["camera_fx_enabled"] is False
    assert mograph["items"] == []
    assert mograph["cards"] == []
    assert mograph["camera_fx"] == []
    assert mograph["count"] == 0

    audio = to_audio_payload(plan, recipe=disabled)
    assert audio["music"] == []
    assert audio["sfx"] == []
    assert audio["count"] == 0
    assert audio["voice_only"] is True
    assert audio["normalize_dialogue"] is True
    assert audio["music_enabled"] is False
    assert audio["sfx_enabled"] is False
    assert audio["source_mode"] == "vault_only"

    captions = to_captions_payload(plan, recipe=disabled)
    assert captions["enabled"] is False
    assert captions["mode"] == "off"

    partial = disabled.model_copy(
        update={
            "mograph_enabled": True,
            "allowed_mograph_templates": ["lower_third"],
            "sfx_enabled": True,
            "captions_mode": "full",
        }
    )
    filtered_mograph = to_mograph_payload(plan, recipe=partial)
    assert filtered_mograph["mograph_enabled"] is True
    assert filtered_mograph["camera_fx_enabled"] is False
    assert [item["template"] for item in filtered_mograph["items"]] == [
        "lower_third",
    ]
    assert filtered_mograph["camera_fx"] == []
    filtered_audio = to_audio_payload(plan, recipe=partial)
    assert filtered_audio["music"] == []
    assert len(filtered_audio["sfx"]) == 1
    assert filtered_audio["voice_only"] is False
    assert to_captions_payload(plan, recipe=partial)["mode"] == "full"


def test_cli_render_mode_preview_validates_then_renders_with_melt(
    plan_media: dict[str, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    plan_path = tmp_path / "render_plan.json"
    write_json_atomic(plan_path, _plan_payload())
    out = tmp_path / "render_preview_out"
    studio, fake = _make_runner(media)
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "mograph", "audio", "captions", "finalize"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    final_path = Path(report.final_kdenlive_path)
    assert final_path.is_file()
    assert not list(out.glob("*.mp4"))

    parser = studio_cli.build_parser()
    default_args = parser.parse_args(["run", str(media["video"])])
    assert default_args.render_mode == "none"
    assert studio_cli._spec_from_args(default_args, mode="single").render_melt is False

    order: list[str] = []
    melt_calls: list[tuple[Path, Path, str]] = []
    original_validate = studio_cli.validate_final_project

    def wrapped_validate(*args: Any, **kwargs: Any) -> dict[str, Any]:
        order.append("validate")
        return original_validate(*args, **kwargs)

    def fake_melt(
        project_path: Path,
        output_path: Path,
        *,
        mode: str = "final",
        **kwargs: Any,
    ) -> dict[str, Any]:
        _ = kwargs
        order.append(f"melt:{mode}")
        melt_calls.append((Path(project_path), Path(output_path), mode))
        Path(output_path).write_bytes(b"preview-bytes")
        return {
            "project_path": str(project_path),
            "output_path": str(output_path),
            "mode": mode,
            "codec": "libx264",
            "duration_sec": 1.0,
            "total_frames": 30,
            "nvenc": False,
        }

    monkeypatch.setattr(studio_cli, "validate_final_project", wrapped_validate)
    monkeypatch.setattr(studio_cli, "render_kdenlive_mp4", fake_melt)
    monkeypatch.setattr(
        studio_cli,
        "run_studio",
        lambda spec, **kwargs: report.model_copy(deep=True),
    )
    rc = studio_cli.main(
        [
            "run",
            str(media["video"]),
            "--output-dir",
            str(out),
            "--recipe",
            str(recipe_path),
            "--planner-mode",
            "explicit_plan",
            "--edit-plan",
            str(plan_path),
            "--stages",
            "decup,plan,mograph,audio,captions,finalize",
            "--render-mode",
            "preview",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["ok"] is True
    assert order == ["validate", "melt:preview"]
    assert len(melt_calls) == 1
    project_arg, output_arg, melt_mode = melt_calls[0]
    assert project_arg.resolve() == final_path.resolve()
    assert output_arg.name == "plan_video_preview.mp4"
    assert melt_mode == "preview"
    assert final_path.is_file()
    assert payload["melt_render"]["mode"] == "preview"
    assert payload["artifacts"]["melt_mp4"] == str(output_arg)
    assert payload["artifacts"]["preview_mp4"] == str(output_arg)
    assert payload["artifacts"]["render_mode"] == "preview"
    assert not fake.calls_for("vf-shorts", "create")


def test_cli_render_mode_preview_melt_missing_preserves_kdenlive(
    plan_media: dict[str, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _copy_media(plan_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    plan_path = tmp_path / "melt_missing_plan.json"
    write_json_atomic(plan_path, _plan_payload())
    out = tmp_path / "melt_missing_out"
    studio, _fake = _make_runner(media)
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "mograph", "audio", "captions", "finalize"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    final_path = Path(report.final_kdenlive_path)
    assert final_path.is_file()

    def missing_melt(*args: Any, **kwargs: Any) -> Any:
        _ = args, kwargs
        raise CoreMediaError(
            "melt executable not found; set VF_MELT_PATH or install Kdenlive",
            code="melt_not_found",
        )

    monkeypatch.setattr(studio_cli, "render_kdenlive_mp4", missing_melt)
    monkeypatch.setattr(
        studio_cli,
        "run_studio",
        lambda spec, **kwargs: report.model_copy(deep=True),
    )
    rc = studio_cli.main(
        [
            "run",
            str(media["video"]),
            "--output-dir",
            str(out),
            "--recipe",
            str(recipe_path),
            "--planner-mode",
            "explicit_plan",
            "--edit-plan",
            str(plan_path),
            "--stages",
            "decup,plan,mograph,audio,captions,finalize",
            "--render-mode",
            "preview",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["ok"] is False
    assert payload["error_code"] == "melt_not_found"
    assert payload["errors"][0]["code"] == "melt_not_found"
    assert payload["errors"][0]["fix_hint"]
    assert "VF_MELT_PATH" in payload["errors"][0]["fix_hint"]
    assert Path(payload["final_kdenlive_path"]).is_file()
    assert not (out / "video_preview.mp4").exists()
    assert "finalize" in payload["stages_failed"]



def test_mcp_build_spec_defaults_parity_and_optional_params() -> None:
    default_spec = mcp_server._build_spec()
    assert default_spec.allow_external_fallback is True
    assert default_spec.audio_allow_external_fallback is False
    assert default_spec.ab_primary == "vf_cut"
    assert default_spec.source_job_state == ""

    configured = mcp_server._build_spec(
        allow_external_fallback=False,
        audio_allow_external_fallback=True,
        ab_primary="vf_decup",
        source_job_state="source_job_state.json",
    )
    assert configured.allow_external_fallback is False
    assert configured.audio_allow_external_fallback is True
    assert configured.ab_primary == "vf_decup"
    assert configured.source_job_state == "source_job_state.json"

    tool_fn = getattr(mcp_server.studio_run, "fn", mcp_server.studio_run)
    import inspect

    parameters = set(inspect.signature(tool_fn).parameters)
    assert {
        "allow_external_fallback",
        "audio_allow_external_fallback",
        "ab_primary",
        "source_job_state",
    } <= parameters


def test_plan_translator_filters_camera_fx_by_recipe_allowed_effects() -> None:
    payload = _plan_payload()
    payload["camera_fx"] = [
        {
            "slot_id": "fx1",
            "start_sec": 0.1,
            "end_sec": 1.8,
            "effect": "zoom_in",
            "intensity": 1.1,
            "reason": "permitido",
        },
        {
            "slot_id": "fx2",
            "start_sec": 4.0,
            "end_sec": 5.0,
            "effect": "pan_right",
            "intensity": 1.0,
            "reason": "fora da receita",
        },
    ]
    plan = EditPlan.model_validate(payload)
    recipe = RecipeSpec.model_validate(
        {**RECIPE_SPEC, "allowed_camera_fx": ["zoom_in"]}
    )
    mograph = to_mograph_payload(plan, recipe=recipe)
    assert [item["slot_id"] for item in mograph["camera_fx"]] == ["fx1"]
    assert [item["effect"] for item in mograph["camera_fx"]] == ["zoom_in"]
    assert mograph["count"] == 3


def test_long_dynamic_planned_broll_fills_all_slots_with_distinct_media(
    plan_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    from PIL import Image as _Image

    media = _copy_media(plan_media, tmp_path)
    video_paths: list[Path] = []
    for index in range(3):
        target = tmp_path / f"dynamic_video_{index}.mp4"
        target.write_bytes(f"dynamic-video-{index}".encode())
        video_paths.append(target)
    image_paths: list[Path] = []
    for index in range(3):
        target = tmp_path / f"dynamic_image_{index}.png"
        _Image.new(
            "RGB",
            (1280, 720),
            (40 + index * 30, 110, 160),
        ).save(target, format="PNG")
        image_paths.append(target)
    video_pool = [
        {
            "candidate_id": f"dyn-video-{index + 1}",
            "kind": "video",
            "provider": "local",
            "title": f"Dynamic Video {index + 1}",
            "creator": "Local",
            "license": "local_curated",
            "source_url": "",
            "local_path": str(path),
            "relevance_score": 0.9,
        }
        for index, path in enumerate(video_paths)
    ]
    image_pool = [
        {
            "candidate_id": f"dyn-image-{index + 1}",
            "kind": "image",
            "provider": "local",
            "title": f"Dynamic Image {index + 1}",
            "creator": "Local",
            "license": "local_curated",
            "source_url": "",
            "local_path": str(path),
            "relevance_score": 0.9,
        }
        for index, path in enumerate(image_paths)
    ]

    class _DynamicPoolRunner(EditPlanWorkerRunner):
        def _handle_broll(self, args: list[str]) -> dict[str, Any]:
            if args and args[0] == "search":
                kind = self._arg(args, "--kind") or "video"
                pool = image_pool if kind == "image" else video_pool
                return {
                    "ok": True,
                    "query": self._arg(args, "--query"),
                    "kind": kind,
                    "orientation": self._arg(args, "--orientation"),
                    "candidates": [dict(item) for item in pool],
                    "count": len(pool),
                    "warnings": [],
                }
            return super()._handle_broll(args)

    fake = _DynamicPoolRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    recipe_spec = {
        **RECIPE_SPEC,
        "slug": "long_dynamic_ready_16x9",
        "name": "Longo Dinâmico Pronto 16:9",
        "broll_coverage_target": [0.4, 0.75],
        "broll_duration_sec": [1.0, 4.0],
        "pip_mode": "auto",
    }
    recipe_path = _write_recipe(tmp_path, spec=recipe_spec)
    payload = _plan_payload(slug="long_dynamic_ready_16x9")
    kinds = ["video", "image", "video", "image", "video", "image"]
    payload["brolls"] = [
        {
            "slot_id": f"b{index + 1:03d}",
            "start_sec": round(0.2 + index * 1.2, 2),
            "end_sec": round(1.2 + index * 1.2, 2),
            "source": "vault_id",
            "kind": kinds[index],
            "vault_asset_id": 101 if kinds[index] == "video" else 102,
            "required_tags": ["tech"],
            "query": f"dynamic visual {kinds[index]} {index + 1}",
            "motion": "zoom_in",
            "pip_narrator": False,
            "reason": "long dynamic distinct media",
        }
        for index in range(6)
    ]
    payload["sfx"] = []
    payload["music"] = []
    payload["edited_duration_sec"] = 8.0
    plan = EditPlan.model_validate(payload)
    translated = to_broll_payload(
        plan,
        recipe=RecipeSpec.model_validate(recipe_spec),
    )
    assert translated["distinct_media_required"] is True
    assert (
        sum(
            1
            for item in translated["placements"]
            if item.get("vault_asset_id")
        )
        == 2
    )
    plan_path = tmp_path / "long_dynamic_plan.json"
    write_json_atomic(plan_path, payload)
    out = tmp_path / "long_dynamic_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "broll"],
        broll_allow_source_reuse=True,
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    assert fake.broll_items_seen
    placements = fake.broll_items_seen[0]
    assert len(placements) == 6
    assert [item.get("kind") for item in placements] == kinds
    candidate_ids = [str(item.get("candidate_id")) for item in placements]
    local_paths = [str(item.get("local_path")) for item in placements]
    assert len(set(candidate_ids)) == 6
    assert len(set(local_paths)) == 6
    assert not any(
        "broll_slot_unfilled" in str(warning)
        for warning in report.warnings
    )
