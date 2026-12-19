from __future__ import annotations

import importlib.util
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from vf_cut import mcp_server, media, models, planner

_ALIGN_AVAILABLE = (
    importlib.util.find_spec("torch") is not None
    and importlib.util.find_spec("transformers") is not None
)


def _plan_for_source(source: Path) -> models.CutPlan:
    info = media.probe_media(source)
    clips = [
        models.AtomicClip(
            clip_id=index,
            text=f"take {index}",
            start_sample=models.seconds_to_samples(0.3 + index * 1.2),
            end_sample=models.seconds_to_samples(0.9 + index * 1.2),
            words=[],
        )
        for index in range(10)
    ]
    rms = np.full(int(round(info.duration_sec * 100)), -60.0)
    plan = planner.build_plan(
        media=info,
        clips=clips,
        rms_db_10ms=rms,
        pad_before_ms=150,
        pad_after_ms=150,
        min_silence_ms=100,
        max_pause_ms=400,
        auto_drop_retakes=False,
    )
    assert len(plan.segments) == 10
    return plan


def test_run_ffmpeg_safe_cancels_long_process(ffmpeg: str) -> None:
    cancel_event = threading.Event()

    def request_cancel() -> None:
        time.sleep(0.4)
        cancel_event.set()

    threading.Thread(target=request_cancel, daemon=True).start()
    started = time.perf_counter()
    with pytest.raises(media.MediaError) as error:
        media.run_ffmpeg_safe(
            [
                ffmpeg,
                "-re",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=160x90:d=30",
                "-f",
                "null",
                "-",
            ],
            timeout=60,
            cancel_event=cancel_event,
            stage="cancel_test",
        )
    elapsed = time.perf_counter() - started

    assert error.value.code == "render_cancelled"
    assert elapsed < 2.5


def test_run_ffmpeg_safe_enforces_timeout(ffmpeg: str) -> None:
    started = time.perf_counter()
    with pytest.raises(media.MediaError) as error:
        media.run_ffmpeg_safe(
            [
                ffmpeg,
                "-re",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=160x90:d=30",
                "-f",
                "null",
                "-",
            ],
            timeout=0.4,
            stage="timeout_test",
        )
    elapsed = time.perf_counter() - started

    assert error.value.code == "ffmpeg_timeout"
    assert elapsed < 2.5


def test_run_ffmpeg_safe_returns_structured_error(ffmpeg: str) -> None:
    with pytest.raises(media.MediaError) as error:
        media.run_ffmpeg_safe(
            [
                ffmpeg,
                "-f",
                "lavfi",
                "-i",
                "definitely_not_a_real_source",
                "-f",
                "null",
                "-",
            ],
            timeout=10,
            stage="broken_encode",
        )

    assert error.value.code == "media_error"
    assert error.value.stage == "broken_encode"
    assert len(error.value.command_preview) <= 500
    assert error.value.stderr_tail
    assert error.value.exit_code


def test_tool_guard_returns_error_code_and_hint() -> None:
    def timed_out() -> dict[str, object]:
        raise media.MediaError(
            "ffmpeg timed out",
            code="ffmpeg_timeout",
            stage="video_block_00",
            command_preview="ffmpeg -nostdin ...",
            stderr_tail="last line",
            exit_code=-9,
        )

    guarded = mcp_server.tool_guard(timed_out)
    payload = guarded()

    assert payload["ok"] is False
    assert payload["error_code"] == "ffmpeg_timeout"
    assert payload["fix_hint"]
    assert payload["stage"] == "video_block_00"
    assert payload["stderr_tail"] == "last line"

    def invalid() -> dict[str, object]:
        raise ValueError("bad parameter")

    invalid_payload = mcp_server.tool_guard(invalid)()
    assert invalid_payload["error_code"] == "validation_error"
    assert invalid_payload["fix_hint"]


@pytest.mark.skipif(
    not _ALIGN_AVAILABLE,
    reason="optional align extra (torch/transformers) is not installed",
)
def test_cut_health_runs_real_ffmpeg(tmp_path: Path) -> None:
    work = tmp_path / "health_work"
    result = mcp_server._health_impl(str(work))

    assert result["ok"] is True
    assert result["ffmpeg_probe_ok"] is True
    assert result["work_dir_writable"] is True
    assert result["work_dir"] == str(work.resolve())
    assert result["free_disk_mb"] > 0
    assert result["synthetic_encode_sec"] < 5.0
    assert result["synthetic_encode_bytes"] > 0
    assert result["ffmpeg"]["version"]
    assert result["ffprobe"]["version"]
    assert result["vad_ok"] is True
    assert result["vad"]["ok"] is True
    assert result["vad_ok"] is True
