from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from vf_core import cli_bridge as cli_bridge_module
from vf_core.cli_bridge import WorkerBridgeError, run_worker_json
from vf_core.contracts import (
    AssetEntry,
    AudioEnvelope,
    EditedWord,
    ReviewItem,
)
from vf_core.env import _parse_env_file, load_json_arg, upsert_env_key
from vf_core.profiles import ChannelProfile, load_channel_profile
from vf_core.recipe_spec import RecipeSpec


def _process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def test_run_worker_json_timeout_kills_process_tree(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    script = (
        "import pathlib, subprocess, sys, time\n"
        "child = subprocess.Popen("
        "[sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text("
        "str(child.pid), encoding='utf-8')\n"
        "time.sleep(30)\n"
    )
    with pytest.raises(WorkerBridgeError) as exc_info:
        run_worker_json([sys.executable, "-c", script], timeout_sec=1.0)
    assert exc_info.value.code == "worker_timeout"
    assert exc_info.value.returncode is None
    assert pid_file.is_file()
    child_pid = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5.0
    alive = True
    while time.monotonic() < deadline:
        if not _process_exists(child_pid):
            alive = False
            break
        time.sleep(0.05)
    if alive:
        try:
            os.kill(child_pid, signal.SIGKILL)
        except ProcessLookupError:
            alive = False
    assert not alive


@pytest.mark.parametrize(
    "timeout_sec",
    [0.0, -1.0, float("nan"), float("inf"), float("-inf")],
)
def test_run_worker_json_rejects_invalid_timeout(
    timeout_sec: float,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_popen(*args: object, **kwargs: object) -> object:
        raise AssertionError("Popen must not be called for invalid timeout")

    monkeypatch.setattr(cli_bridge_module.subprocess, "Popen", _fail_popen)
    with pytest.raises(WorkerBridgeError) as exc_info:
        run_worker_json(
            [sys.executable, "-c", "print('{}')"],
            timeout_sec=timeout_sec,
        )
    assert exc_info.value.code == "invalid_timeout"


def test_env_utf8_bom_loads_and_upserts_first_key(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_bytes(b"\xef\xbb\xbfPEXELS_API_KEY=abc\nOTHER=1\n")

    assert _parse_env_file(env_path) == {
        "PEXELS_API_KEY": "abc",
        "OTHER": "1",
    }

    upsert_env_key(env_path, "PEXELS_API_KEY", "novo")
    updated = env_path.read_text(encoding="utf-8")
    assert updated.count("PEXELS_API_KEY") == 1
    assert "PEXELS_API_KEY=novo" in updated
    assert "OTHER=1" in updated
    assert _parse_env_file(env_path) == {
        "PEXELS_API_KEY": "novo",
        "OTHER": "1",
    }

    empty = tmp_path / "empty.json"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="empty_json"):
        load_json_arg(f"@{empty}")


def test_load_channel_profile_blocks_path_traversal(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "channels").mkdir(parents=True)
    project = workspace / "project" / "nested"
    project.mkdir(parents=True)
    (tmp_path / "secret.json").write_text(
        json.dumps({"name": "leak"}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="unknown_channel_profile"):
        load_channel_profile("../../secret", search_from=project)


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), float("-inf")],
)
def test_contracts_profiles_and_recipes_reject_nan_inf(value: float) -> None:
    with pytest.raises(ValidationError):
        EditedWord(
            word="ola",
            edited_start_sec=value,
            edited_end_sec=1.0,
            source_start_sec=0.0,
            source_end_sec=1.0,
        )
    with pytest.raises(ValidationError):
        AssetEntry(
            asset_id="asset_1",
            stage="broll",
            kind="image",
            path="/tmp/a.jpg",
            start_sec=0.0,
            end_sec=1.0,
            duration_sec=value,
        )
    with pytest.raises(ValidationError):
        AudioEnvelope(rms_db_10ms=[value])
    with pytest.raises(ValidationError):
        ChannelProfile(name="bad", broll_max_duration_sec=value)
    with pytest.raises(ValidationError):
        RecipeSpec.model_validate(
            {
                "schema_version": 1,
                "slug": "bad-recipe",
                "name": "Bad",
                "video_kind": "youtube_long",
                "allowed_mograph_templates": [],
                "allowed_camera_fx": [],
                "music_duck_gain_db": value,
            }
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"music_min_duration_sec": -0.1},
        {"broll_min_duration_sec": -0.1},
        {"broll_max_duration_sec": 0.0},
        {"smart_captions_window_sec": 0.0},
        {"broll_slots_per_45s": 0},
        {"smart_captions_per_min": 0.0},
    ],
)
def test_channel_profile_rejects_out_of_range_bounds(
    overrides: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        ChannelProfile(name="bad", **overrides)


def test_review_item_rejects_inverted_bounds() -> None:
    with pytest.raises(ValidationError, match="end_sec must be > start_sec"):
        ReviewItem(
            asset_id="clip_1",
            kind="video",
            local_path="clip.mp4",
            start_sec=5.0,
            end_sec=2.0,
        )
    with pytest.raises(ValidationError, match="end_sec must be > start_sec"):
        ReviewItem(
            asset_id="clip_2",
            kind="video",
            local_path="clip.mp4",
            start_sec=2.0,
            end_sec=2.0,
        )
