"""Fase 3 tests: preflight fail-fast, pré-finalize and safe cleanup."""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from vf_orchestrator.models import StudioRunSpec
from vf_orchestrator.plan_translator import preflight_studio_run
from vf_orchestrator.runner import StudioRunner

from vf_core.contracts import write_json_atomic
from vf_core.validator import validate_pre_finalize

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import run_full_showcase as showcase_runner  # noqa: E402

GB = 1024.0**3


def _usage(free_gb: float) -> SimpleNamespace:
    return SimpleNamespace(
        total=int(200 * GB),
        used=int(200 * GB - free_gb * GB),
        free=int(free_gb * GB),
    )


def _prop(name: str, value: Any) -> str:
    return f'<property name="{name}">{value}</property>'


def _minimal_kdenlive(
    *,
    width: int = 1920,
    height: int = 1080,
    body: str = "",
    guides: Sequence[dict[str, Any]] = (),
) -> str:
    guides_json = json.dumps(list(guides), ensure_ascii=False)
    return f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="{width}" height="{height}"/>
  <playlist id="main_bin"/>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">2700</property>
    <property name="kdenlive:sequenceproperties.guides">{guides_json}</property>
    {body}
  </tractor>
</mlt>
"""


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_validate_pre_finalize_detects_orientation_entry_and_pip_errors(
    tmp_path: Path,
) -> None:
    bad_orientation = _write(
        tmp_path / "long_16x9.kdenlive",
        _minimal_kdenlive(width=1080, height=1920),
    )
    orientation = validate_pre_finalize(bad_orientation, {})
    assert orientation["ok"] is False
    assert any(
        item.startswith("orientation_mismatch")
        for item in orientation["errors"]
    )

    bad_safe_area = _write(
        tmp_path / "video_final.kdenlive",
        _minimal_kdenlive(
            guides=[
                {
                    "pos": 0,
                    "comment": "safe_area portrait_9_16 180/480/60/160",
                    "type": 4,
                }
            ]
        ),
    )
    safe_area = validate_pre_finalize(bad_safe_area, {})
    assert any(
        item.startswith("orientation_mismatch")
        for item in safe_area["errors"]
    )

    exceeds = _write(
        tmp_path / "exceeds.kdenlive",
        """<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <producer id="qimage1" mlt_service="qimage" out="00:00:03.633">
    <property name="resource">/tmp/photo.png</property>
  </producer>
  <playlist id="main_bin">
    <entry producer="qimage1" in="00:00:00.000" out="00:00:05.083"/>
  </playlist>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">180</property>
  </tractor>
</mlt>
""",
    )
    exceeds_result = validate_pre_finalize(exceeds, {})
    assert any(
        item.startswith("entry_exceeds_producer_out")
        for item in exceeds_result["errors"]
    )

    pip_bad = _write(
        tmp_path / "pip_bad.kdenlive",
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_pip">
    {_prop("resource", "/tmp/clip.mp4")}
  </chain>
  <playlist id="pl_pip">
    <entry producer="chain_pip" in="00:00:00.000" out="00:00:02.000">
      <filter id="fade1">
        {_prop("mlt_service", "brightness")}
        {_prop("kdenlive_id", "fade_from_black")}
      </filter>
      <filter id="box1">
        {_prop("mlt_service", "avfilter.drawbox")}
        {_prop("kdenlive_id", "avfilter.drawbox")}
      </filter>
      <filter id="blend1">
        {_prop("mlt_service", "qtblend")}
        {_prop("kdenlive_id", "qtblend")}
        {_prop("rect", "00:00:00.000=596 200 324 576 1.000000")}
      </filter>
    </entry>
  </playlist>
  <tractor id="tractor_pip">
    {_prop("kdenlive:track_name", "V4 PiP")}
    <track producer="pl_pip"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 90)}
    <track producer="tractor_pip"/>
  </tractor>
</mlt>
""",
    )
    pip_result = validate_pre_finalize(pip_bad, {})
    assert any(
        item.startswith("pip_fade_before_drawbox")
        for item in pip_result["errors"]
    )
    assert any(
        item.startswith("v4_crop_missing")
        for item in pip_result["errors"]
    )

    pip_good = _write(
        tmp_path / "pip_good.kdenlive",
        pip_bad.read_text(encoding="utf-8").replace(
            '<filter id="fade1">',
            '<filter id="crop1">\n'
            f'        {_prop("mlt_service", "avfilter.crop")}\n'
            f'        {_prop("kdenlive_id", "avfilter.crop")}\n'
            "      </filter>\n"
            '<filter id="fade1">',
        ),
    )
    pip_good_result = validate_pre_finalize(pip_good, {})
    assert any(
        item.startswith("pip_fade_before_drawbox")
        for item in pip_good_result["errors"]
    )
    assert not any(
        item.startswith("v4_crop_missing")
        for item in pip_good_result["errors"]
    )


def test_preflight_studio_run_reports_disk_and_melt_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.melt as melt_module

    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda path: _usage(1.0),
    )
    result = preflight_studio_run(
        tmp_path,
        min_free_gb=60.0,
        render_melt=False,
    )
    assert result["ok"] is False
    assert result["error_code"] == "insufficient_disk_space"
    assert result["checks"]["disk"]["free_gb"] == pytest.approx(1.0)
    assert result["checks"]["disk"]["required_gb"] == pytest.approx(60.0)
    assert any("insufficient_disk_space" in item for item in result["errors"])

    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda path: _usage(100.0),
    )
    monkeypatch.setattr(melt_module, "find_melt", lambda: None)
    no_melt = preflight_studio_run(
        tmp_path,
        min_free_gb=0.0,
        render_melt=False,
    )
    assert no_melt["ok"] is True
    assert "melt_missing" in no_melt["warnings"]
    required_melt = preflight_studio_run(
        tmp_path,
        min_free_gb=0.0,
        render_melt=True,
    )
    assert required_melt["ok"] is False
    assert required_melt["error_code"] == "melt_missing"

    with pytest.raises(ValueError):
        preflight_studio_run(tmp_path, min_free_gb=float("nan"))
    with pytest.raises(ValueError):
        preflight_studio_run(tmp_path, min_free_gb=-1.0)


def _recipe_payload(slug: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "slug": slug,
        "name": "Preflight Audio",
        "video_kind": "youtube_long",
        "aspect_preset": "landscape_16_9",
        "decup_profile": "balanced",
        "broll_enabled": False,
        "broll_duration_sec": [1.0, 4.0],
        "broll_coverage_target": [0.0, 0.0],
        "allow_pip_narrator": False,
        "mograph_enabled": False,
        "allowed_mograph_templates": [],
        "mograph_duration_sec": [1.8, 4.0],
        "allow_site_3d": False,
        "camera_fx_enabled": False,
        "allowed_camera_fx": [],
        "sfx_enabled": True,
        "sfx_cooldown_uses": 3,
        "sfx_min_gap_sec": 0.5,
        "sfx_allowed_tags": ["sfx:whoosh"],
        "music_enabled": False,
        "music_allowed_tags": [],
        "captions_mode": "off",
        "editorial_instructions_md": "",
    }


def _write_recipe(tmp_path: Path, slug: str) -> Path:
    payload = _recipe_payload(slug)
    path = tmp_path / f"{slug}.md"
    path.write_text(
        "<!-- recipe_spec:json\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + "\n-->\n\n# Receita preflight\n",
        encoding="utf-8",
    )
    return path


def _catalog() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "tags_by_type": {
            "video": ["tech"],
            "image": ["tech"],
            "sfx": ["sfx:whoosh"],
            "music": ["music:ambient"],
        },
        "labels": ["demo"],
        "audio_ids": {
            "video": ["101:Clip"],
            "image": ["102:Image"],
            "sfx": ["1:Whoosh", "2:Pop", "3:Ding"],
            "music": ["4:Ambient"],
        },
        "updated_at_utc": "2026-12-19T00:00:00+00:00",
    }


class _CatalogOnlyRunner:
    def __init__(self, catalog: dict[str, Any]) -> None:
        self.catalog = catalog
        self.calls: list[list[str]] = []

    def __call__(
        self,
        command: list[str],
        **kwargs: Any,
    ) -> dict[str, Any]:
        _ = kwargs
        self.calls.append(list(command))
        binary = command[4] if len(command) > 4 else ""
        args = command[5:] if len(command) > 5 else []
        if binary == "vf-vault" and args and args[0] == "catalog-enum":
            return dict(self.catalog)
        raise AssertionError(f"unexpected worker call during preflight: {command}")


def test_runner_rejects_audio_vault_id_outside_catalog_before_workers(
    tmp_path: Path,
) -> None:
    slug = "preflight_audio_ids"
    recipe_path = _write_recipe(tmp_path, slug)
    plan_path = tmp_path / "edit_plan.json"
    write_json_atomic(
        plan_path,
        {
            "schema_version": 1,
            "recipe_slug": slug,
            "aspect_preset": "landscape_16_9",
            "edited_duration_sec": 8.0,
            "brolls": [],
            "mographs": [],
            "camera_fx": [],
            "sfx": [
                {
                    "slot_id": "s1",
                    "at_sec": 1.0,
                    "vault_asset_id": 30,
                    "required_tags": ["sfx:whoosh"],
                    "gain_db": -18.0,
                    "reason": "id inexistente",
                }
            ],
            "music": [],
            "captions": {
                "enabled": False,
                "mode": "off",
                "safe_area_enforced": True,
            },
        },
    )
    video = tmp_path / "video.mp4"
    video.write_bytes(b"placeholder")
    fake = _CatalogOnlyRunner(_catalog())
    studio = StudioRunner(worker_runner=fake, timeout_sec=10.0)
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(video)],
            output_dir=str(tmp_path / "out"),
            channel_profile="default",
            recipe_slug=str(recipe_path),
            planner_mode="explicit_plan",
            edit_plan_path=str(plan_path),
            stages=["decup", "plan", "audio"],
            min_free_gb=0.0,
        )
    )
    assert report.ok is False
    assert report.errors
    first = report.errors[0]
    assert first["stage"] == "plan"
    assert first["code"] == "invalid_edit_plan"
    violation_codes = {
        str(item.get("code"))
        for item in (first.get("details") or {}).get("violations", [])
    }
    assert "asset_not_in_vault_enum" in violation_codes
    assert all(
        "vf-vault" in command and "catalog-enum" in command
        for command in fake.calls
    )
    assert not any(
        "vf-audio" in command or "vf-cut" in command
        for command in fake.calls
    )


def test_runner_disk_preflight_blocks_before_any_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"placeholder")
    calls: list[list[str]] = []

    def never_called(
        command: list[str],
        **kwargs: Any,
    ) -> dict[str, Any]:
        _ = kwargs
        calls.append(list(command))
        raise AssertionError("worker must not be called")

    monkeypatch.setattr(shutil, "disk_usage", lambda path: _usage(3.0))
    studio = StudioRunner(worker_runner=never_called, timeout_sec=10.0)
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(video)],
            output_dir=str(tmp_path / "out"),
            channel_profile="default",
            stages=["decup"],
            min_free_gb=60.0,
        )
    )
    assert report.ok is False
    assert calls == []
    first = report.errors[0]
    assert first["code"] == "insufficient_disk_space"
    assert first["details"]["free_gb"] == pytest.approx(3.0)
    assert first["details"]["required_gb"] == pytest.approx(60.0)


def test_showcase_min_free_gb_validation_and_disk_preflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError):
        showcase_runner.run_showcase(
            tmp_path,
            synthetic=True,
            workspace_root=ROOT,
            min_free_gb=float("nan"),
        )
    with pytest.raises(ValueError):
        showcase_runner.run_showcase(
            tmp_path,
            synthetic=True,
            workspace_root=ROOT,
            min_free_gb=-5.0,
        )
    with pytest.raises(SystemExit) as exc_info:
        showcase_runner.main(
            ["--dir", str(tmp_path), "--min-free-gb", "nan"]
        )
    assert exc_info.value.code == 2
    with pytest.raises(SystemExit) as exc_info_negative:
        showcase_runner.main(
            ["--dir", str(tmp_path), "--min-free-gb", "-1"]
        )
    assert exc_info_negative.value.code == 2

    monkeypatch.setattr(shutil, "disk_usage", lambda path: _usage(1.0))
    monkeypatch.setattr(
        showcase_runner.fixtures,
        "generate_fixtures",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("fixtures must not run on insufficient disk")
        ),
    )
    with pytest.raises(showcase_runner.ShowcaseError) as disk_exc:
        showcase_runner.run_showcase(
            tmp_path / "target",
            synthetic=True,
            workspace_root=ROOT,
        )
    assert disk_exc.value.code == "insufficient_disk_space"
    assert disk_exc.value.details["free_gb"] == pytest.approx(1.0)
    assert disk_exc.value.details["required_gb"] == pytest.approx(2.0)


def test_showcase_dir_lock_retries_and_fails_with_structured_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = tmp_path / "showcase_out"
    out.mkdir()
    attempts = 0
    original_open = Path.open

    def locked_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        nonlocal attempts
        if self.name.startswith(".vf_showcase_lock_probe_"):
            attempts += 1
            raise PermissionError("locked by external process")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", locked_open)
    monkeypatch.setattr(showcase_runner.time, "sleep", lambda _sec: None)
    with pytest.raises(showcase_runner.ShowcaseError) as exc_info:
        showcase_runner._check_showcase_dir_lock(out)
    assert exc_info.value.code == "showcase_dir_locked"
    assert exc_info.value.details["attempts"] == 3
    assert attempts == 3


def test_clean_showcase_transients_preserves_cache_pool_and_resume_projects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    pool_sentinel = home / ".vf-studio" / "pool" / "keep.pool"
    _write(pool_sentinel, "pool")
    monkeypatch.setenv("HOME", str(home))
    showcase_out = tmp_path / "showcase_out"
    cache_files = [
        _write(showcase_out / "_cache" / "keep.txt", "cache"),
        _write(showcase_out / "_decup_cache" / "keep.txt", "decup-cache"),
        _write(showcase_out / "custom_user" / "keep.txt", "user"),
        _write(showcase_out / "keep_me.txt", "keep"),
    ]
    stale = [
        _write(showcase_out / "kdenlive" / "old.kdenlive", "<mlt/>"),
        _write(showcase_out / "vf_cut" / "old.txt", "old"),
        _write(showcase_out / "vf_decup" / "old.txt", "old"),
        _write(showcase_out / "shorts" / "old.txt", "old"),
        _write(showcase_out / "long_dark_full_broll" / "old.txt", "old"),
        _write(showcase_out / "old_report.json", "{}"),
        _write(showcase_out / "old_report.html", "<html/>"),
    ]
    showcase_runner._clean_showcase_transients(showcase_out, resume=False)
    for path in cache_files:
        assert path.is_file(), path
    for path in stale:
        assert not path.exists(), path
    assert pool_sentinel.is_file()

    valid = _write(
        showcase_out / "vf_cut" / "run_summary.json",
        json.dumps({"ok": True}),
    )
    valid_keep = _write(showcase_out / "vf_cut" / "keep.dat", "valid")
    invalid = _write(
        showcase_out / "vf_decup" / "run_summary.json",
        json.dumps({"ok": False}),
    )
    invalid_keep = _write(showcase_out / "vf_decup" / "keep.dat", "invalid")
    valid_style = _write(
        showcase_out / "long_dynamic_ready_16x9" / "run_summary.json",
        json.dumps({"ok": True}),
    )
    showcase_runner._clean_showcase_transients(showcase_out, resume=True)
    assert valid.is_file() and valid_keep.is_file()
    assert valid_style.is_file()
    assert not invalid.exists() and not invalid_keep.exists()
    assert (showcase_out / "_cache" / "keep.txt").is_file()
    assert (showcase_out / "_decup_cache" / "keep.txt").is_file()
    assert pool_sentinel.is_file()


def test_style_failure_preserves_core_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    showcase_out = tmp_path / "showcase_out"
    protected = [
        _write(showcase_out / "vf_cut" / "keep.kdenlive", "<mlt/>"),
        _write(showcase_out / "vf_decup" / "keep.kdenlive", "<mlt/>"),
        _write(showcase_out / "_cache" / "keep.bin", "cache"),
        _write(showcase_out / "_decup_cache" / "keep.bin", "decup"),
    ]
    source_job = _write(tmp_path / "cut_job.json", "{}")
    monkeypatch.setattr(
        showcase_runner,
        "_run_engine",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("style boom")),
    )
    projects, errors, details = showcase_runner._create_style_long_projects(
        workspace=ROOT,
        showcase_out=showcase_out,
        engines={
            "vf_cut": {
                "ok": True,
                "job_state_path": str(source_job),
            }
        },
        a_roll=tmp_path / "video.mp4",
        b_roll_source=tmp_path / "broll.mp4",
        stem="video",
        vault_data_dir=tmp_path / "vault",
        vault_info={},
        vault_enum=None,
        screenshot_path="",
    )
    assert projects
    assert all(item.get("ok") is False for item in projects.values())
    assert errors
    assert details
    for path in protected:
        assert path.is_file(), path
