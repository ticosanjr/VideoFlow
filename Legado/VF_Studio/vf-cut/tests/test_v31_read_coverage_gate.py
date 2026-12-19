from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path

import numpy as np

from vf_cut import mcp_server, models


def _write_transcript(work: Path, count: int) -> None:
    clips = [
        {
            "clip_id": index,
            "kind": "speech",
            "start_sample": index * 48000,
            "end_sample": (index + 1) * 48000,
            "text": f"c{index}",
            "flags": [],
        }
        for index in range(count)
    ]
    work.mkdir(parents=True, exist_ok=True)
    (work / "transcript.json").write_text(
        json.dumps({"clips": clips}),
        encoding="utf-8",
    )


def _write_minimal_work(work: Path, count: int = 5) -> None:
    _write_transcript(work, count)
    media = models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=10.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=300,
        has_audio=True,
    )
    (work / "media.json").write_text(
        media.model_dump_json(indent=2),
        encoding="utf-8",
    )
    clips = json.loads(
        (work / "transcript.json").read_text(encoding="utf-8")
    )["clips"]
    (work / "clips.json").write_text(
        json.dumps({"clips": clips}),
        encoding="utf-8",
    )
    np.save(
        work / "rms_10ms.npy",
        np.full(1000, -80.0, dtype=np.float64),
    )


def _plan(
    work: Path,
    *,
    require_full_read: bool,
    dry_run: bool = False,
) -> dict[str, object]:
    return mcp_server._plan_impl(
        str(work),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        dry_run,
        require_full_read=require_full_read,
    )


def _read_state(work: Path) -> dict[str, object]:
    return json.loads(
        (work / "read_state.json").read_text(encoding="utf-8")
    )


def test_pagination_records_read_state_and_completes(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _write_transcript(work, 95)

    first = mcp_server._transcript_impl(str(work), 0, 40)

    assert first["next_offset"] == 35
    assert first["read_progress"] == {
        "read": 40,
        "total": 95,
        "complete": False,
    }
    state = _read_state(work)
    assert state["analysis_sha256"] == hashlib.sha256(
        (work / "transcript.json").read_bytes()
    ).hexdigest()
    assert state["total_clips"] == 95
    assert state["read_clip_ids"] == list(range(40))

    second = mcp_server._transcript_impl(str(work), 35, 40)

    assert second["next_offset"] == 70
    assert second["read_progress"] == {
        "read": 75,
        "total": 95,
        "complete": False,
    }

    third = mcp_server._transcript_impl(str(work), 70, 40)

    assert third["next_offset"] is None
    assert third["read_progress"] == {
        "read": 95,
        "total": 95,
        "complete": True,
    }
    assert _read_state(work)["read_clip_ids"] == list(range(95))
    assert not list(work.glob(".read_state.json.*"))


def test_changed_transcript_resets_stale_read_state(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _write_transcript(work, 5)

    first = mcp_server._transcript_impl(str(work), 0, 40)
    assert first["read_progress"]["complete"] is True

    _write_transcript(work, 6)
    second = mcp_server._transcript_impl(str(work), 0, 40)

    assert second["read_progress"] == {
        "read": 6,
        "total": 6,
        "complete": True,
    }
    state = _read_state(work)
    assert state["analysis_sha256"] == hashlib.sha256(
        (work / "transcript.json").read_bytes()
    ).hexdigest()
    assert state["total_clips"] == 6
    assert state["read_clip_ids"] == list(range(6))


def test_cut_plan_blocks_when_transcript_read_is_incomplete(
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    _write_transcript(work, 95)
    mcp_server._transcript_impl(str(work), 0, 40)

    payload = _plan(work, require_full_read=True)

    assert payload["ok"] is False
    assert payload["error_code"] == "incomplete_transcript_read"
    assert payload["unread_count"] == 55
    assert payload["next_unread_offset"] == 40
    assert "cut_transcript" in str(payload["fix_hint"])


def test_legacy_work_dir_without_read_state_fails_closed(
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    _write_transcript(work, 5)

    payload = _plan(work, require_full_read=True)

    assert payload["ok"] is False
    assert payload["error_code"] == "incomplete_transcript_read"
    assert payload["unread_count"] == 5
    assert payload["next_unread_offset"] == 0


def test_cut_plan_passes_after_full_read(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _write_minimal_work(work, count=5)
    mcp_server._transcript_impl(str(work), 0, 40)

    payload = _plan(work, require_full_read=True)

    assert payload["ok"] is True
    assert (work / "cut_plan.json").is_file()


def test_cut_plan_dry_run_and_disabled_gate_bypass_read_check(
    tmp_path: Path,
) -> None:
    dry_work = tmp_path / "dry"
    _write_minimal_work(dry_work, count=5)

    dry = _plan(dry_work, require_full_read=True, dry_run=True)

    assert dry["ok"] is True
    assert not (dry_work / "cut_plan.json").exists()

    unchecked_work = tmp_path / "unchecked"
    _write_minimal_work(unchecked_work, count=5)

    unchecked = _plan(unchecked_work, require_full_read=False)

    assert unchecked["ok"] is True
    assert (unchecked_work / "cut_plan.json").is_file()


def test_analyze_exposes_v31_silence_parameters() -> None:
    parameters = inspect.signature(
        mcp_server._analyze_impl
    ).parameters

    assert parameters["min_silence_ms"].default == 220
    assert parameters["silence_threshold_db"].default is None
    assert "valley_split_ms" not in parameters


def test_public_analyze_exposes_v31_silence_parameters() -> None:
    properties = mcp_server.cut_analyze.parameters["properties"]

    assert properties["min_silence_ms"]["default"] == 220
    assert properties["silence_threshold_db"]["default"] is None
    assert "valley_split_ms" not in properties


def test_public_cut_plan_requires_full_read_by_default() -> None:
    properties = mcp_server.cut_plan.parameters["properties"]

    assert properties["require_full_read"]["default"] is True


def test_unsupported_export_target_is_rejected(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _write_minimal_work(work, count=5)
    mcp_server._transcript_impl(str(work), 0, 40)
    _plan(work, require_full_read=True)

    payload = mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        ["recut"],
        dry_run=True,
    )

    assert payload["ok"] is False
    assert payload["error_code"] == "unsupported_export_target"
    assert payload["unsupported_targets"] == ["recut"]
    assert payload["supported_targets"] == ["kdenlive", "preview", "final"]
