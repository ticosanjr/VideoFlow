"""Fase 4 tests: doctor, AB decup engine and strict run_summary.json."""

from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test_orchestrator_edit_plan import (
    EditPlanWorkerRunner,
    _make_plan_media,
    _plan_payload,
    _write_recipe,
)
from test_orchestrator_modes import (
    FakeWorkerRunner,
    _copy_media,
    _make_template_media,
)
from vf_core.cli_bridge import WorkerBridgeError
from vf_core.contracts import (
    JobState,
    MediaInputSpec,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.video_cache import resolve_shared_media_pool
from vf_core.workspace import ensure_project_layout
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


class CooldownSummaryFakeRunner(SummaryFakeRunner):
    """Fake worker simulating persistent Vault cooldown history in batch."""

    def __init__(
        self,
        *,
        cooldown_history: Path,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.cooldown_history = cooldown_history
        self.recent_history_seen: list[list[int]] = []
        self.applied_vault_ids: list[int] = []

    def _load_recent(self) -> list[int]:
        if not self.cooldown_history.is_file():
            return []
        try:
            raw = json.loads(
                self.cooldown_history.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        return [
            int(item)
            for item in raw
            if isinstance(item, int) and not isinstance(item, bool)
        ]

    def _record_recent(self, ids: list[int]) -> None:
        merged = self._load_recent()
        for value in ids:
            if value not in merged:
                merged.append(value)
        self.cooldown_history.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(self.cooldown_history, merged[-3:])

    def _handle_broll(self, args: list[str]) -> dict[str, Any]:
        subcommand = args[0] if args else ""
        if subcommand == "search":
            recent = self._load_recent()
            self.recent_history_seen.append(list(recent))
            asset_id = 102 if 101 in recent else 101
            return {
                "ok": True,
                "query": self._arg(args, "--query"),
                "kind": self._arg(args, "--kind") or "video",
                "orientation": self._arg(args, "--orientation"),
                "candidates": [
                    {
                        "candidate_id": f"vault-{asset_id}",
                        "asset_id": asset_id,
                        "kind": "video",
                        "provider": "vf_vault",
                        "title": f"Vault clip {asset_id}",
                        "creator": "Vault",
                        "license": "local_curated",
                        "license_version": "",
                        "source_url": "",
                        "local_path": str(self.broll_asset),
                        "relevance_score": 0.9,
                        "query": self._arg(args, "--query"),
                    }
                ],
                "count": 1,
                "warnings": [],
            }
        if subcommand == "apply":
            items_path = Path(self._arg(args, "--items"))
            items = json.loads(items_path.read_text(encoding="utf-8"))
            ids = [
                int(item["vault_asset_id"])
                for item in items
                if isinstance(item, dict)
                and int(item.get("vault_asset_id") or 0) > 0
            ]
            self.applied_vault_ids.extend(ids)
            self._record_recent(ids)
        return super()._handle_broll(args)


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
    monkeypatch.setattr(studio_runner, "load_workspace_env", lambda: [])
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
    ):
        monkeypatch.delenv(key, raising=False)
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
    monkeypatch.setenv("VF_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("VF_LLM_MODEL", "doctor-model")
    monkeypatch.setenv("VF_LLM_API_KEY", "doctor-secret-key-123")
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
    assert payload["llm"] == {
        "configured": True,
        "base_url": "http://llm.local/v1",
        "model": "doctor-model",
        "api_key_set": True,
    }
    assert "doctor-secret-key-123" not in json.dumps(payload)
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


def test_doctor_reports_media_apis_without_leaking_keys(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _healthy_doctor_env(monkeypatch)
    home = tmp_path / "home"
    home.mkdir()
    user_env = home / ".vf-studio" / ".env"
    user_env.parent.mkdir(parents=True)
    user_env.write_text("PEXELS_API_KEY=user-placeholder\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(studio_runner, "load_workspace_env", lambda: [])
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
    ):
        monkeypatch.delenv(key, raising=False)
    secrets = {
        "PEXELS_API_KEY": "pexels-secret-111",
        "PIXABAY_API_KEY": "pixabay-secret-222",
        "COVERR_API_KEY": "coverr-secret-333",
        "JAMENDO_CLIENT_ID": "jamendo-secret-444",
    }
    for key, value in secrets.items():
        monkeypatch.setenv(key, value)
    fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        vault_counts={"video": 1, "image": 1, "sfx": 1, "music": 1},
        vault_templates=[{"slug": "tpl-a"}],
    )
    payload = run_doctor(workspace_root=ROOT, runner=fake)
    assert payload["media_apis"] == {
        "pexels": True,
        "pixabay": True,
        "unsplash": False,
        "coverr": True,
        "freesound": False,
        "jamendo": True,
        "user_env_exists": True,
        "legacy_env_detected": False,
    }
    serialized = json.dumps(payload)
    for value in secrets.values():
        assert value not in serialized
    assert "user-placeholder" not in serialized

    temp_workspace = tmp_path / "workspace"
    legacy_env = temp_workspace / "Legado" / "VF_Studio" / ".env"
    legacy_env.parent.mkdir(parents=True)
    legacy_env.write_text("PEXELS_API_KEY=legacy\n", encoding="utf-8")
    legacy_runner = StudioRunner(workspace_root=temp_workspace)
    legacy_media = legacy_runner._doctor_media_apis()
    assert legacy_media["legacy_env_detected"] is True


def test_cli_broll_flags_reach_search_and_apply_workers(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(studio_cli, "load_workspace_env", lambda: [])
    parser = studio_cli.build_parser()
    out = tmp_path / "broll_flags_out"
    args = parser.parse_args(
        [
            "run",
            str(media["video"]),
            "--output-dir",
            str(out),
            "--stages",
            "decup,broll",
            "--no-external-broll",
            "--ingest-external-to-vault",
        ]
    )
    spec = studio_cli._spec_from_args(args, mode="single")
    assert spec.allow_external_fallback is False
    assert getattr(spec, "ingest_external_to_vault", False) is True
    studio, fake = _make_summary_runner(media)
    report = studio.run(spec)
    assert report.ok is True, report.errors
    search_calls = fake.calls_for("vf-broll", "search")
    assert search_calls
    search_cmd = search_calls[0]
    assert search_cmd[search_cmd.index("--source-mode") + 1] == "vault_only"
    assert "--no-external-fallback" in search_cmd
    assert "--shared-cache-dir" in search_cmd
    shared_dir = search_cmd[search_cmd.index("--shared-cache-dir") + 1]
    assert shared_dir == str(resolve_shared_media_pool("broll"))
    apply_cmd = fake.calls_for("vf-broll", "apply")[0]
    assert "--ingest-external-to-vault" in apply_cmd


def test_doctor_structured_failure_reports_missing_tools_and_engine(
    real_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ("VF_LLM_BASE_URL", "VF_LLM_MODEL", "VF_LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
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
    assert payload["llm"] == {
        "configured": False,
        "base_url": "",
        "model": "",
        "api_key_set": False,
    }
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


def test_doctor_reports_disk_apis_and_vault_inventory_without_leaking_secrets(
    real_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _healthy_doctor_env(monkeypatch)
    secret = "SUPER_SECRET_KEY_123"
    monkeypatch.setenv("PIXABAY_API_KEY", secret)
    monkeypatch.setattr(
        studio_runner.shutil,
        "disk_usage",
        lambda _path: type("Usage", (), {"free": int(42.5 * 1024**3)})(),
    )
    fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        vault_counts={"video": 2, "image": 1, "sfx": 3, "music": 2},
        vault_templates=[{"slug": "tpl-a"}],
    )
    payload = run_doctor(workspace_root=ROOT, runner=fake)
    assert payload["ok"] is True
    assert payload["disk_free_gb"] == 42.5
    assert payload["apis"] == {
        "pexels": False,
        "pixabay": True,
        "unsplash": False,
        "coverr": False,
        "freesound": False,
        "jamendo": False,
    }
    assert all(
        isinstance(value, bool) for value in payload["apis"].values()
    )
    assert payload["any_broll_api_configured"] is True
    assert payload["vault_inventory"] == {
        "available": True,
        "approved_counts": {
            "video": 2,
            "image": 1,
            "sfx": 3,
            "music": 2,
        },
    }
    serialized = json.dumps(payload)
    assert secret not in serialized
    assert "SUPER_SECRET" not in serialized
    assert payload["warnings"] == []
    assert payload["fix_hints"] == {}


def test_doctor_low_disk_reports_warning_and_exact_fix_hint(
    real_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _healthy_doctor_env(monkeypatch)
    monkeypatch.setattr(
        studio_runner.shutil,
        "disk_usage",
        lambda _path: type("Usage", (), {"free": int(2.5 * 1024**3)})(),
    )
    fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        vault_counts={"video": 1, "image": 1, "sfx": 1, "music": 1},
        vault_templates=[{"slug": "tpl-a"}],
    )
    payload = run_doctor(workspace_root=ROOT, runner=fake)
    assert payload["disk_free_gb"] == 2.5
    assert "disk_space_low" in payload["warnings"]
    assert (
        payload["fix_hints"]["disk_space_low"]
        == "Libere espaço ou execute videoflow.bat clean"
    )
    assert payload["ok"] is True


def test_doctor_vault_inventory_reports_combined_broll_availability_warning(
    real_media: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _healthy_doctor_env(monkeypatch)
    monkeypatch.setattr(
        studio_runner.shutil,
        "disk_usage",
        lambda _path: type("Usage", (), {"free": int(40.0 * 1024**3)})(),
    )
    fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
    )
    payload = run_doctor(workspace_root=ROOT, runner=fake)
    assert payload["vault_inventory"] == {
        "available": True,
        "approved_counts": {
            "video": 0,
            "image": 0,
            "sfx": 0,
            "music": 0,
        },
    }
    assert payload["any_broll_api_configured"] is False
    warning = "vault_no_broll_assets_and_no_broll_api"
    assert warning in payload["warnings"]
    assert payload["fix_hints"][warning]
    assert "vault-ui" in payload["fix_hints"][warning]

    monkeypatch.setenv("PEXELS_API_KEY", "pexels-secret-value")
    api_payload = run_doctor(workspace_root=ROOT, runner=fake)
    assert api_payload["any_broll_api_configured"] is True
    assert api_payload["apis"]["pexels"] is True
    assert warning not in api_payload["warnings"]
    assert "pexels-secret-value" not in json.dumps(api_payload)

    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    unavailable_fake = SummaryFakeRunner(
        broll_asset=real_media["video"],
        music_asset=real_media["music"],
        sfx_asset=real_media["sfx"],
        vault_fail=True,
    )
    unavailable = run_doctor(workspace_root=ROOT, runner=unavailable_fake)
    assert unavailable["vault_inventory"] == {
        "available": False,
        "approved_counts": {
            "video": 0,
            "image": 0,
            "sfx": 0,
            "music": 0,
        },
    }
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


def test_cli_progress_stderr_quiet_and_stdout_json_pure(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    monkeypatch.setattr(studio_cli, "load_workspace_env", lambda: [])
    monkeypatch.setattr(
        studio_runner,
        "generate_qa_contact_sheet",
        lambda *args, **kwargs: {
            "ok": False,
            "error_code": "melt_not_found",
        },
    )
    studio, _fake = _make_summary_runner(media)

    def fake_run_studio(spec: StudioRunSpec, **kwargs: Any) -> StudioRunReport:
        return studio.run(
            spec,
            output_dir=kwargs.get("output_dir"),
            resume=bool(kwargs.get("resume", False)),
            quiet=bool(kwargs.get("quiet", False)),
        )

    monkeypatch.setattr(studio_cli, "run_studio", fake_run_studio)
    stages = ["decup", "broll", "mograph", "audio", "captions", "finalize"]
    out = tmp_path / "progress_out"
    rc = studio_cli.main(
        [
            "run",
            str(media["video"]),
            "--output-dir",
            str(out),
            "--stages",
            ",".join(stages),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0
    payload = json.loads(captured.out)
    assert payload["ok"] is True
    assert "[1/6] decup... inicio" in captured.err
    assert "[1/6] decup... ok (" in captured.err
    assert "[6/6] finalize... ok (" in captured.err

    quiet_out = tmp_path / "quiet_out"
    rc_quiet = studio_cli.main(
        [
            "run",
            str(media["video"]),
            "--output-dir",
            str(quiet_out),
            "--stages",
            ",".join(stages),
            "--quiet",
        ]
    )
    quiet_captured = capsys.readouterr()
    assert rc_quiet == 0
    assert json.loads(quiet_captured.out)["ok"] is True
    assert quiet_captured.err == ""

    parser = studio_cli.build_parser()
    run_args = parser.parse_args(
        ["run", str(media["video"]), "--resume", "--quiet"]
    )
    assert run_args.resume is True
    assert run_args.quiet is True
    batch_args = parser.parse_args(
        ["batch", str(media["video"]), "--resume", "--quiet"]
    )
    assert batch_args.resume is True
    assert batch_args.quiet is True


def test_resume_reuses_valid_stages_and_invalidates_changed_edit_plan(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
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
    studio, _fake = _make_summary_runner(media, fail_audio_once=True)
    out = tmp_path / "resume_summary_out"
    layout = ensure_project_layout(out)
    plan_path = layout.state_dir / "edit_plan.json"
    write_json_atomic(plan_path, {"plan": "v1"})
    stages = ["decup", "broll", "mograph", "audio", "captions", "finalize"]
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug="youtube",
        decup_engine="vf_cut",
        decup_profile="balanced",
        aspect_preset="landscape_16_9",
        planner_mode="off",
        stages=stages,
    )

    first = studio.run(spec, resume=True, quiet=True)
    assert first.ok is False
    assert first.stages_failed == ["audio"]
    assert first.stages_reused == []
    assert capsys.readouterr().err == ""

    second = studio.run(spec, resume=True, quiet=False)
    second_err = capsys.readouterr().err
    assert second.ok is True, second.errors
    assert second.stages_reused == ["decup", "broll", "mograph"]
    assert second.stages_executed == ["audio", "captions", "finalize"]
    assert "decup... reused" in second_err
    assert "audio... ok (" in second_err
    summary = read_json_model(out / "run_summary.json", RunSummary)
    assert summary.stages_reused == ["decup", "broll", "mograph"]
    assert summary.stages_executed == ["audio", "captions", "finalize"]

    write_json_atomic(plan_path, {"plan": "v2"})
    third = studio.run(spec, resume=True, quiet=True)
    assert third.ok is True, third.errors
    assert third.stages_reused == []
    assert third.stages_executed == stages

    motion_manifest = layout.manifests_dir / "motion.json"
    assert motion_manifest.is_file()
    motion_manifest.unlink()
    fourth = studio.run(spec, resume=True, quiet=True)
    assert fourth.ok is True, fourth.errors
    assert fourth.stages_reused == ["decup", "broll"]
    assert fourth.stages_executed == ["mograph", "audio", "captions", "finalize"]

    fifth = studio.run(spec, resume=True, quiet=True)
    assert fifth.ok is True, fifth.errors
    assert fifth.stages_reused == stages
    assert fifth.stages_executed == []
    fifth_summary = read_json_model(out / "run_summary.json", RunSummary)
    assert fifth_summary.validation_ok is True
    assert fifth_summary.validation_errors == []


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
    assert summary.validation_errors == [
        "stage_failed_before_finalize:audio:worker_failed"
    ]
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


def _clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("VF_LLM_BASE_URL", "VF_LLM_MODEL", "VF_LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)


def test_cli_planner_mode_modes_resolve_and_llm_requires_config(
    real_media: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(studio_cli, "load_workspace_env", lambda: [])
    _clear_llm_env(monkeypatch)
    parser = studio_cli.build_parser()
    auto_off = studio_cli._spec_from_args(
        parser.parse_args(["run", str(real_media["video"])]),
        mode="single",
    )
    assert auto_off.planner_mode == "off"
    explicit_arg = parser.parse_args(
        [
            "run",
            str(real_media["video"]),
            "--edit-plan",
            str(tmp_path / "plan.json"),
        ]
    )
    assert (
        studio_cli._spec_from_args(explicit_arg, mode="single").planner_mode
        == "explicit_plan"
    )
    monkeypatch.setenv("VF_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("VF_LLM_MODEL", "mock-model")
    deterministic = parser.parse_args(
        [
            "run",
            str(real_media["video"]),
            "--planner-mode",
            "deterministic",
        ]
    )
    assert (
        studio_cli._spec_from_args(deterministic, mode="single").planner_mode
        == "off"
    )
    auto_llm = studio_cli._spec_from_args(
        parser.parse_args(["run", str(real_media["video"])]),
        mode="single",
    )
    assert auto_llm.planner_mode == "llm_api"

    _clear_llm_env(monkeypatch)
    rc = studio_cli.main(
        [
            "run",
            str(real_media["video"]),
            "--output-dir",
            str(tmp_path / "llm_missing"),
            "--planner-mode",
            "llm",
        ]
    )
    assert rc != 0
    failure = json.loads(capsys.readouterr().out)
    assert failure["ok"] is False
    assert failure["error_code"] == "llm_not_configured"

    captured: dict[str, Any] = {}

    def fake_run_studio(
        spec: StudioRunSpec,
        **kwargs: Any,
    ) -> StudioRunReport:
        _ = kwargs
        captured["spec"] = spec
        report = StudioRunReport(ok=True, mode=spec.mode)
        report.artifacts["plan"] = {"planner_mode_used": "llm_api"}
        return report

    monkeypatch.setattr(studio_cli, "run_studio", fake_run_studio)
    monkeypatch.setattr(
        studio_cli,
        "refresh_run_summary",
        lambda report: report.run_summary_path,
    )
    monkeypatch.setenv("VF_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("VF_LLM_MODEL", "mock-model")
    monkeypatch.setenv("VF_LLM_API_KEY", "cli-secret-key-123")
    rc_ok = studio_cli.main(
        [
            "run",
            str(real_media["video"]),
            "--output-dir",
            str(tmp_path / "llm_ok"),
            "--planner-mode",
            "llm",
        ]
    )
    assert rc_ok == 0
    success = json.loads(capsys.readouterr().out)
    assert success["ok"] is True
    assert success["planner_mode_used"] == "llm_api"
    assert "cli-secret-key-123" not in json.dumps(success)
    assert captured["spec"].planner_mode == "llm_api"


def test_batch_two_videos_update_vault_cooldown_between_items(
    real_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    second_video = media["video"].with_name("video_dois.mp4")
    shutil.copyfile(media["video"], second_video)
    history_path = tmp_path / "vault_data" / "cooldown_history.json"
    fake = CooldownSummaryFakeRunner(
        cooldown_history=history_path,
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "batch_cooldown_out"
    report = studio.run(
        StudioRunSpec(
            mode="batch_independent",
            inputs=[str(media["video"]), str(second_video)],
            output_dir=str(out),
            channel_profile="default",
            vault_data_dir=str(history_path.parent),
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup", "broll"],
        )
    )
    assert report.ok is True, report.errors
    assert len(report.items) == 2
    assert fake.recent_history_seen == [[], [101]]
    assert fake.applied_vault_ids == [101, 102]
    search_calls = fake.calls_for("vf-broll", "search")
    assert len(search_calls) == 2
    for command in search_calls:
        assert (
            command[command.index("--vault-data-dir") + 1]
            == str(history_path.parent)
        )
    placements_by_item: list[int] = []
    for item in report.items:
        items_path = (
            Path(item.output_dir) / "_dados" / "state" / "broll_items.json"
        )
        placements = json.loads(items_path.read_text(encoding="utf-8"))
        placements_by_item.append(int(placements[0]["vault_asset_id"]))
    assert placements_by_item == [101, 102]


def test_multi_source_audio_narrator_without_a_roll_keeps_broll_pool_pool_only(
    real_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    narrator = tmp_path / "audio_narrator.wav"
    shutil.copyfile(media["music"], narrator)
    pool = tmp_path / "b_roll_source.mp4"
    shutil.copyfile(media["video"], pool)
    studio, fake = _make_summary_runner(media)
    out = tmp_path / "multi_narrator_only_out"
    report = studio.run(
        StudioRunSpec(
            mode="multi_source",
            inputs=[
                MediaInputSpec(
                    path=str(narrator),
                    role="audio_narrator",
                    label="narrator",
                ),
                MediaInputSpec(
                    path=str(pool),
                    role="b_roll_source",
                    label="pool",
                ),
            ],
            output_dir=str(out),
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
        )
    )
    assert report.ok is True, report.errors
    assert fake.decup_requests
    assert Path(fake.decup_requests[-1]["video_path"]).resolve() == pool.resolve()
    job = read_json_model(Path(report.job_state_path), JobState)
    base = read_json_model(Path(job.base_timeline_path), BaseTimeline)
    assert base.multi_source is True
    assert base.input_roles == ["audio_narrator", "b_roll_source"]
    tracks = {track.name: track for track in base.tracks}
    assert "A1" in tracks and tracks["A1"].clips
    assets = {asset.asset_id: asset for asset in base.assets}
    a1_asset = assets[tracks["A1"].clips[0].asset_id]
    assert Path(a1_asset.path).resolve() == narrator.resolve()
    pool_asset = next(
        asset
        for asset in base.assets
        if Path(asset.path).resolve() == pool.resolve()
    )
    assert pool_asset.kind == "video"
    assert not any(
        clip.asset_id == pool_asset.asset_id
        for track in base.tracks
        for clip in track.clips
    )
    assert not tracks.get("V1") or not tracks["V1"].clips
    assert report.artifacts["multi_source"]["input_roles"] == [
        "audio_narrator",
        "b_roll_source",
    ]


@pytest.fixture(scope="module")
def plan_run_media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("vf_parallel_plan_media")
    return _make_plan_media(root)


class DeferredParallelRunner(EditPlanWorkerRunner):
    """Fake defer-compile worker that records parallel apply overlap."""

    def __init__(
        self,
        *,
        fail_mograph: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.fail_mograph = fail_mograph
        self.lock = threading.Lock()
        self.active_deferred = 0
        self.max_active_deferred = 0
        self.deferred_commands: list[list[str]] = []
        self.broll_completed = False

    def __call__(self, command: list[str], **kwargs: Any) -> dict[str, Any]:
        binary = command[4] if len(command) > 4 else ""
        args = command[5:] if len(command) > 5 else []
        is_apply = bool(args) and args[0] == "apply"
        is_deferred = binary in {"vf-broll", "vf-mograph"} and is_apply and (
            "--defer-compile" in args
        )
        if not is_deferred:
            return super().__call__(command, **kwargs)
        with self.lock:
            self.calls.append(list(command))
            self.deferred_commands.append(list(command))
            self.active_deferred += 1
            self.max_active_deferred = max(
                self.max_active_deferred,
                self.active_deferred,
            )
        try:
            time.sleep(0.15)
            if binary == "vf-mograph" and self.fail_mograph:
                raise WorkerBridgeError(
                    "simulated_mograph_failure",
                    returncode=1,
                    stderr_tail="simulated mograph apply failure",
                )
            output_dir = Path(self._arg(args, "--output-dir"))
            job_path = Path(self._arg(args, "--job-state"))
            items_path = Path(self._arg(args, "--items"))
            items = json.loads(items_path.read_text(encoding="utf-8"))
            layout = ensure_project_layout(output_dir)
            job = read_json_model(job_path, JobState)
            stage = "motion" if binary == "vf-mograph" else "broll"
            manifest_path = layout.manifests_dir / f"{stage}.json"
            manifest = StageManifest(
                stage=stage,
                base_video=job.base_video or job.source_video,
                assets=[],
                created_at_utc="2026-12-19T00:00:00Z",
            )
            write_json_atomic(manifest_path, manifest)
            if binary == "vf-broll":
                self.broll_completed = True
            return {
                "ok": True,
                "output_dir": str(output_dir),
                "manifest_path": str(manifest_path.resolve()),
                "kdenlive_path": "",
                "review_html_path": "",
                "job_state_path": str(job_path),
                "placement_count": len(items),
                "approved_count": len(items),
                "status": "completed",
                "warnings": [],
            }
        finally:
            with self.lock:
                self.active_deferred -= 1


def _parallel_plan_spec(
    media: dict[str, Path],
    recipe_path: Path,
    plan_path: Path,
    out: Path,
) -> StudioRunSpec:
    return StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        recipe_slug=str(recipe_path),
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        stages=["decup", "plan", "broll", "mograph"],
    )


def test_parallel_mograph_broll_defer_compile_and_cache_stats(
    plan_run_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_run_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    plan_path = tmp_path / "parallel_plan.json"
    write_json_atomic(plan_path, _plan_payload())
    fake = DeferredParallelRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "parallel_out"
    report = studio.run(
        _parallel_plan_spec(media, recipe_path, plan_path, out)
    )
    assert report.ok is True, report.errors
    assert report.stages_completed == ["decup", "plan", "broll", "mograph"]
    assert len(fake.deferred_commands) == 2
    assert all("--defer-compile" in cmd for cmd in fake.deferred_commands)
    assert fake.max_active_deferred >= 2
    job = read_json_model(Path(report.job_state_path), JobState)
    manifest_keys = list(job.manifests.keys())
    assert "motion" in manifest_keys and "broll" in manifest_keys
    assert manifest_keys.index("motion") < manifest_keys.index("broll")
    assert Path(job.manifests["motion"]).is_file()
    assert Path(job.manifests["broll"]).is_file()
    assert {"broll", "mograph", "motion"} <= set(job.completed_stages)
    raw = json.loads(
        (out / "run_summary.json").read_text(encoding="utf-8")
    )
    summary = read_json_model(out / "run_summary.json", RunSummary)
    assert set(raw["cache_stats"]) == {"decup", "mograph", "vault"}
    assert summary.cache_stats["decup"]["misses"] == 1
    assert summary.cache_stats["vault"]["misses"] >= 1


def test_parallel_mograph_failure_rolls_back_job_state(
    plan_run_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(plan_run_media, tmp_path)
    recipe_path = _write_recipe(tmp_path)
    plan_path = tmp_path / "rolling_plan.json"
    write_json_atomic(plan_path, _plan_payload())
    fake = DeferredParallelRunner(
        fail_mograph=True,
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "rolling_out"
    report = studio.run(
        _parallel_plan_spec(media, recipe_path, plan_path, out)
    )
    assert report.ok is False
    assert report.stages_completed == ["decup", "plan"]
    assert report.stages_failed == ["mograph"]
    assert report.errors[0]["stage"] == "mograph"
    assert report.errors[0]["code"] == "simulated_mograph_failure"
    assert fake.broll_completed is True
    job = read_json_model(Path(report.job_state_path), JobState)
    assert "broll" not in job.completed_stages
    assert "mograph" not in job.completed_stages
    assert "motion" not in job.completed_stages
    assert "motion" not in job.manifests
    assert "broll" not in job.manifests
    layout = ensure_project_layout(out)
    assert not (layout.manifests_dir / "motion.json").exists()
    assert not (layout.manifests_dir / "broll.json").exists()


def test_run_summary_validation_parity_with_final_report(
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
    out = tmp_path / "parity_ok_out"
    stages = ["decup", "broll", "mograph", "audio", "captions", "finalize"]
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            recipe_slug="youtube",
            decup_engine="vf_cut",
            decup_profile="balanced",
            aspect_preset="landscape_16_9",
            stages=stages,
        )
    )
    assert report.ok is True, report.errors
    summary = read_json_model(out / "run_summary.json", RunSummary)
    final_report_path = (
        out / "_dados" / "relatorios" / "final_validation_report.json"
    )
    assert final_report_path.is_file()
    final_report = json.loads(
        final_report_path.read_text(encoding="utf-8")
    )
    assert summary.validation_ok == final_report["ok"]
    assert summary.validation_errors == final_report["errors"]

    real_validate = studio_runner.validate_final_project

    def failing_validate(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = dict(real_validate(*args, **kwargs))
        result["ok"] = False
        result["errors"] = ["forced_final_validation_error"]
        if kwargs.get("write_reports"):
            report_path = str(result.get("report_path") or "")
            if report_path:
                write_json_atomic(Path(report_path), result)
        return result

    monkeypatch.setattr(
        studio_runner,
        "validate_final_project",
        failing_validate,
    )
    failed_out = tmp_path / "parity_failed_out"
    failed = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(failed_out),
            channel_profile="default",
            recipe_slug="youtube",
            decup_engine="vf_cut",
            decup_profile="balanced",
            aspect_preset="landscape_16_9",
            stages=stages,
        )
    )
    assert failed.ok is False
    failed_summary = read_json_model(
        failed_out / "run_summary.json",
        RunSummary,
    )
    failed_report_path = (
        failed_out
        / "_dados"
        / "relatorios"
        / "final_validation_report.json"
    )
    failed_report = json.loads(
        failed_report_path.read_text(encoding="utf-8")
    )
    assert failed_report["ok"] is False
    assert failed_summary.validation_ok == failed_report["ok"]
    assert (
        failed_summary.validation_errors == failed_report["errors"]
    )
    assert failed_summary.validation_errors == [
        "forced_final_validation_error"
    ]


def test_dedupe_prefixed_warnings_collapses_duplicate_prefixes() -> None:
    warnings = studio_runner._dedupe_prefixed_warnings(
        [
            "broll:broll_low_relevance_filtered",
            "pipeline:openverse:429",
            "openverse:429",
            "shorts:face_not_detected_center_fallback",
            "broll:broll_low_relevance_filtered",
            "broll:broll:broll_image_upscaled: local.png",
        ]
    )

    assert warnings == [
        "broll:low_relevance_filtered",
        "openverse:429",
        "shorts:face_not_detected_center_fallback",
        "broll:image_upscaled: local.png",
    ]


def test_final_validation_report_never_writes_ok_false_with_empty_errors(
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
    real_validate = studio_runner.validate_final_project

    def empty_errors_validate(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = dict(real_validate(*args, **kwargs))
        result["ok"] = False
        result["errors"] = []
        if kwargs.get("write_reports"):
            report_path = str(result.get("report_path") or "")
            if report_path:
                write_json_atomic(Path(report_path), result)
        return result

    monkeypatch.setattr(
        studio_runner,
        "validate_final_project",
        empty_errors_validate,
    )
    studio, _fake = _make_summary_runner(media)
    out = tmp_path / "final_validation_honest_errors_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            recipe_slug="youtube",
            decup_engine="vf_cut",
            decup_profile="balanced",
            aspect_preset="landscape_16_9",
            stages=["decup", "broll", "mograph", "audio", "captions", "finalize"],
        )
    )
    assert report.ok is False
    failed_report_path = (
        out / "_dados" / "relatorios" / "final_validation_report.json"
    )
    failed_report = json.loads(
        failed_report_path.read_text(encoding="utf-8")
    )
    assert failed_report["ok"] is False
    assert failed_report["errors"]
    assert len(failed_report["errors"]) >= 1
    failed_summary = read_json_model(out / "run_summary.json", RunSummary)
    assert failed_summary.validation_ok is False
    assert failed_summary.validation_errors == failed_report["errors"]


def test_run_summary_validation_errors_on_decup_failure_before_finalize(
    real_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        verify_fail_attempts=5,
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "decup_failure_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
            decup_fail_policy="strict_stop",
        )
    )
    assert report.ok is False
    assert report.stages_failed == ["decup"]
    summary = read_json_model(out / "run_summary.json", RunSummary)
    assert summary.ok is False
    assert summary.failed_stage == "decup"
    assert summary.error_code == "decup_needs_review"
    assert summary.validation_ok is False
    assert summary.validation_errors == [
        "stage_failed_before_finalize:decup:decup_needs_review"
    ]


def test_refresh_run_summary_fills_validation_errors_on_early_failure(
    tmp_path: Path,
) -> None:
    out = tmp_path / "refresh_early_failure"
    out.mkdir()
    existing = RunSummary(
        ok=True,
        mode="single",
        validation_ok=False,
        validation_errors=[],
    )
    write_json_atomic(out / "run_summary.json", existing)
    report = StudioRunReport(
        ok=False,
        mode="single",
        output_dir=str(out),
        stages_failed=["audio"],
        errors=[
            {
                "stage": "audio",
                "code": "worker_failed",
                "message": "simulated audio failure",
            }
        ],
    )
    refreshed_path = studio_runner.refresh_run_summary(report)
    assert refreshed_path
    refreshed = read_json_model(Path(refreshed_path), RunSummary)
    assert refreshed.ok is False
    assert refreshed.validation_ok is False
    assert refreshed.validation_errors == [
        "stage_failed_before_finalize:audio:worker_failed"
    ]



def test_run_batch_reuses_runner_with_distinct_vault_env_without_leak(
    real_media: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(real_media, tmp_path / "media")
    observed_envs: list[dict[str, str]] = []

    class EnvRecordingRunner(FakeWorkerRunner):
        def __call__(self, command: list[str], **kwargs: Any) -> Any:
            env_extra = kwargs.get("env_extra")
            if isinstance(env_extra, dict) and "VF_VAULT_DATA_DIR" in env_extra:
                observed_envs.append(dict(env_extra))
            return super().__call__(command, **kwargs)

    fake = EnvRecordingRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    vault_a = tmp_path / "vault_a"
    vault_b = tmp_path / "vault_b"
    vault_a.mkdir()
    vault_b.mkdir()
    out_a = tmp_path / "batch_env_a"
    out_b = tmp_path / "batch_env_b"

    first = studio.run_batch(
        StudioRunSpec(
            mode="batch_independent",
            inputs=[str(media["video"])],
            output_dir=str(out_a),
            channel_profile="default",
            vault_data_dir=str(vault_a),
            use_cache=False,
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
        )
    )
    assert first.ok is True, first.errors
    assert observed_envs
    assert {
        env["VF_VAULT_DATA_DIR"] for env in observed_envs
    } == {str(vault_a.resolve())}
    assert studio._vault_env_extra is None

    observed_envs.clear()
    second = studio.run_batch(
        StudioRunSpec(
            mode="batch_independent",
            inputs=[str(media["video"])],
            output_dir=str(out_b),
            channel_profile="default",
            vault_data_dir=str(vault_b),
            use_cache=False,
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
        )
    )
    assert second.ok is True, second.errors
    assert observed_envs
    assert {
        env["VF_VAULT_DATA_DIR"] for env in observed_envs
    } == {str(vault_b.resolve())}
    assert studio._vault_env_extra is None
