"""Tests for v4 contracts and the deterministic CLI worker bridge."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

import vf_core
from vf_core.cli_bridge import WorkerBridgeError, run_worker_json
from vf_core.contracts import (
    AssetTimingMeta,
    EditedTranscript,
    JobState,
    MediaInputSpec,
    ProjectInputSpec,
    SafeAreaSpec,
    VaultEnumCatalog,
    read_json_model,
    safe_area_for,
    write_json_atomic,
)


def _transcript_kwargs() -> dict[str, object]:
    return {
        "source_video": "/tmp/source.mp4",
        "fps_num": 30,
        "fps_den": 1,
        "width": 1920,
        "height": 1080,
        "edited_duration_sec": 1.0,
    }


def test_exported_v4_symbols_are_available_at_package_root() -> None:
    assert vf_core.run_worker_json is run_worker_json
    assert vf_core.WorkerBridgeError is WorkerBridgeError
    assert vf_core.SafeAreaSpec is SafeAreaSpec
    assert vf_core.safe_area_for is safe_area_for
    assert vf_core.MediaInputSpec is MediaInputSpec
    assert vf_core.AssetTimingMeta is AssetTimingMeta
    assert vf_core.VaultEnumCatalog is VaultEnumCatalog


def test_edited_transcript_origin_accepts_all_engines_and_fallback() -> None:
    default = EditedTranscript(**_transcript_kwargs())
    assert default.origin == "vf_cut"
    for origin in ("vf_cut", "vf_decup", "fallback_asr"):
        transcript = EditedTranscript(**{**_transcript_kwargs(), "origin": origin})
        assert transcript.origin == origin
    with pytest.raises(ValidationError):
        EditedTranscript(**{**_transcript_kwargs(), "origin": "other"})


def test_safe_area_for_portrait_and_other_presets() -> None:
    portrait = safe_area_for("portrait_9_16")
    assert portrait == SafeAreaSpec(
        aspect="portrait_9_16",
        width=1080,
        height=1920,
        top_px=180,
        bottom_px=480,
        left_px=60,
        right_px=160,
    )
    assert portrait.bottom_px == 480
    assert portrait.right_px == 160
    assert portrait.top_px == 180
    assert portrait.left_px == 60

    landscape = safe_area_for("landscape_16_9")
    assert (landscape.width, landscape.height) == (1920, 1080)
    square = safe_area_for("square_1_1")
    assert (square.width, square.height) == (1080, 1080)

    with pytest.raises(ValueError):
        safe_area_for("invalid")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        SafeAreaSpec(
            aspect="portrait_9_16",
            width=1080,
            height=1920,
            top_px=180,
            bottom_px=480,
            left_px=60,
            right_px=160,
            extra_field=1,  # type: ignore[call-arg]
        )


def test_media_input_spec_defaults_and_fail_closed_bounds() -> None:
    default = MediaInputSpec(path="/tmp/a.mp4")
    assert default.role == "a_roll"
    assert default.label == ""
    assert default.start_sec == 0.0
    assert default.end_sec is None
    assert ProjectInputSpec is MediaInputSpec

    ranged = MediaInputSpec(
        path="/tmp/b.mp4",
        role="b_roll_source",
        label="broll",
        start_sec=1.5,
        end_sec=4.0,
    )
    assert ranged.end_sec == 4.0

    for invalid_end in (0.0, 1.0, 0.5):
        with pytest.raises(ValidationError):
            MediaInputSpec(path="/tmp/x.mp4", start_sec=1.0, end_sec=invalid_end)
    with pytest.raises(ValidationError):
        MediaInputSpec(path="/tmp/x.mp4", start_sec=-0.1)
    with pytest.raises(ValidationError):
        MediaInputSpec(path="")
    with pytest.raises(ValidationError):
        MediaInputSpec(path="/tmp/x.mp4", role="invalid")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        MediaInputSpec(path="/tmp/x.mp4", unexpected=True)  # type: ignore[call-arg]


def test_asset_timing_meta_defaults_and_validation() -> None:
    meta = AssetTimingMeta(duration_ms=1500)
    assert meta.peak_frame_ms == 0
    assert meta.aspect == "landscape_16_9"
    assert meta.has_alpha is False
    assert meta.content_hash == ""

    full = AssetTimingMeta(
        duration_ms=1500,
        peak_frame_ms=240,
        aspect="portrait_9_16",
        has_alpha=True,
        content_hash="abc123",
    )
    assert full.peak_frame_ms == 240
    assert full.aspect == "portrait_9_16"
    assert full.has_alpha is True

    with pytest.raises(ValidationError):
        AssetTimingMeta(duration_ms=-1)
    with pytest.raises(ValidationError):
        AssetTimingMeta(duration_ms=100, peak_frame_ms=-1)
    with pytest.raises(ValidationError):
        AssetTimingMeta(duration_ms=100, extra_field="x")  # type: ignore[call-arg]


def test_vault_enum_catalog_contract() -> None:
    catalog = VaultEnumCatalog(
        tags_by_type={"sfx": ["whoosh"], "music": ["lofi"]},
        labels=["intro", "outro"],
        audio_ids={"sfx": ["whoosh_01"], "music": ["lofi_01"]},
        updated_at_utc="2026-12-19T00:00:00Z",
    )
    assert catalog.schema_version == 1
    assert catalog.tags_by_type["sfx"] == ["whoosh"]
    assert catalog.audio_ids["music"] == ["lofi_01"]

    with pytest.raises(ValidationError):
        VaultEnumCatalog(
            tags_by_type={},
            labels=[],
            audio_ids={},
            updated_at_utc="2026-12-19T00:00:00Z",
            extra_field=1,  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        VaultEnumCatalog(  # type: ignore[call-arg]
            tags_by_type={},
            labels=[],
            audio_ids={},
        )


def test_job_state_new_fields_default_for_legacy_payloads(tmp_path: Path) -> None:
    legacy_path = tmp_path / "legacy_job_state.json"
    legacy_path.write_text(
        json.dumps(
            {
                "job_id": "job-legacy",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "kdenlive_path": "/tmp/source.kdenlive",
            }
        ),
        encoding="utf-8",
    )
    legacy = read_json_model(legacy_path, JobState)
    assert legacy.decup_engine == "vf_cut"
    assert legacy.aspect_preset == "landscape_16_9"
    assert legacy.inputs == []
    assert legacy.kdenlive_path == "/tmp/source.kdenlive"

    job = JobState(
        job_id="job-v4",
        project_dir=str(tmp_path),
        source_video="/tmp/source.mp4",
        decup_engine="vf_decup",
        aspect_preset="portrait_9_16",
        inputs=[
            MediaInputSpec(path="/tmp/narrator.wav", role="audio_narrator"),
            MediaInputSpec(path="/tmp/broll.mp4", role="b_roll_source", start_sec=2.0, end_sec=6.0),
        ],
    )
    target = write_json_atomic(tmp_path / "job_v4.json", job)
    loaded = read_json_model(target, JobState)
    assert loaded.decup_engine == "vf_decup"
    assert loaded.aspect_preset == "portrait_9_16"
    assert [item.role for item in loaded.inputs] == ["audio_narrator", "b_roll_source"]
    assert loaded.inputs[1].end_sec == 6.0

    with pytest.raises(ValidationError):
        JobState(
            job_id="job-bad",
            project_dir=str(tmp_path),
            source_video="/tmp/source.mp4",
            decup_engine="other",  # type: ignore[arg-type]
        )


def test_run_worker_json_success_sets_utf8_and_returns_dict() -> None:
    script = (
        "import json, os; "
        "print(json.dumps({'ok': True, 'utf8': os.environ.get('PYTHONUTF8'), "
        "'extra': os.environ.get('VF_TEST_EXTRA')}))"
    )
    payload = run_worker_json(
        [sys.executable, "-c", script],
        env_extra={"VF_TEST_EXTRA": "value"},
        timeout_sec=10.0,
    )
    assert payload == {"ok": True, "utf8": "1", "extra": "value"}


def test_run_worker_json_passes_cwd(tmp_path: Path) -> None:
    payload = run_worker_json(
        [
            sys.executable,
            "-c",
            "import json, os; print(json.dumps({'cwd': os.getcwd()}))",
        ],
        cwd=tmp_path,
        timeout_sec=10.0,
    )
    assert Path(payload["cwd"]).resolve() == tmp_path.resolve()


def test_run_worker_json_nonzero_exit_raises_with_stderr_tail() -> None:
    script = "import sys; sys.stderr.write('falha controlada\\n'); sys.exit(7)"
    with pytest.raises(WorkerBridgeError) as excinfo:
        run_worker_json([sys.executable, "-c", script], timeout_sec=10.0)
    error = excinfo.value
    assert error.code == "worker_failed"
    assert error.returncode == 7
    assert "falha controlada" in error.stderr_tail


@pytest.mark.parametrize(
    "stdout",
    ["", "not json", "[1, 2]", "null", '"text"', 'log line\n{"ok": true}'],
)
def test_run_worker_json_rejects_non_object_or_dirty_stdout(stdout: str) -> None:
    script = f"import sys; sys.stdout.write({stdout!r})"
    with pytest.raises(WorkerBridgeError) as excinfo:
        run_worker_json([sys.executable, "-c", script], timeout_sec=10.0)
    error = excinfo.value
    assert error.code == "invalid_worker_json"
    assert error.returncode == 0


def test_run_worker_json_timeout_raises() -> None:
    script = "import time; time.sleep(5)"
    with pytest.raises(WorkerBridgeError) as excinfo:
        run_worker_json([sys.executable, "-c", script], timeout_sec=0.15)
    error = excinfo.value
    assert error.code == "worker_timeout"
    assert error.returncode is None


def test_run_worker_json_empty_command_and_launch_failure(tmp_path: Path) -> None:
    with pytest.raises(WorkerBridgeError) as empty_exc:
        run_worker_json([])
    assert empty_exc.value.code == "empty_command"

    missing = tmp_path / "does-not-exist-binary"
    with pytest.raises(WorkerBridgeError) as launch_exc:
        run_worker_json([str(missing)], timeout_sec=5.0)
    assert launch_exc.value.code == "worker_launch_failed"
    assert launch_exc.value.returncode is None
