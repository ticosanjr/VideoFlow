"""Hardening regression tests for pipeline, MCP server and CLI."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    JobState,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

from vf_shorts import cli, mcp_server, pipeline
from vf_shorts.models import FaceTrackPoint
from vf_shorts.pipeline import (
    _closer_facepip_crop,
    _compute_screen_only_crop,
    _format_ass_time,
    _track_segments_cached,
    _verify_prepared_mkv,
    create_short_project,
    slice_base_timeline,
    slice_edited_transcript,
)


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
    )


def _transcript() -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=4.0,
        sentences=[_sentence(0, 0.0, 2.0, "frase de teste")],
    )


def _base_timeline() -> BaseTimeline:
    profile = KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)
    asset = KdenliveAsset(
        asset_id="source",
        path="/tmp/source.mp4",
        kind="video",
        duration_frames=120,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=120,
        av_group_key="cut-1",
    )
    return BaseTimeline(
        source_video="/tmp/source.mp4",
        edited_duration_sec=4.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )


def test_create_short_rejects_unsafe_short_name_traversal(tmp_path: Path) -> None:
    output = tmp_path / "out"
    for bad_name in (
        "",
        "../escape",
        "a/b",
        "a\\b",
        "..",
        "a..b",
        ".hidden",
        "a" * 65,
    ):
        with pytest.raises(ValueError, match="invalid_short_name"):
            create_short_project(
                output_dir=output,
                short_name=bad_name,
            )
        assert not output.exists()
    with pytest.raises(ValueError, match="missing_short_input"):
        create_short_project(output_dir=output, short_name="short_01")


def test_tracking_window_cache_is_thread_safe_and_bounded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "video.mp4"
    video.write_bytes(b"fake-video")
    monkeypatch.setattr(pipeline, "_TRACKING_WINDOW_CACHE", {})
    monkeypatch.setattr(pipeline, "_TRACKING_CACHE_LIMIT", 2)
    monkeypatch.setattr(pipeline, "probe_media", lambda _path: None)
    barrier = threading.Barrier(4, timeout=5.0)

    def fake_track(
        _video_path: Path,
        source_segments: list[dict[str, Any]],
        **_kwargs: Any,
    ) -> tuple[list[FaceTrackPoint], str, list[dict[str, Any]]]:
        barrier.wait()
        index = int(float(source_segments[0]["source_start_sec"]))
        return (
            [FaceTrackPoint(time_sec=0.0, cx=0.1 + 0.1 * index, cy=0.5)],
            "haar_face",
            [{"segment_index": 0, "start_sec": 0.0, "end_sec": 1.0}],
        )

    monkeypatch.setattr(
        pipeline,
        "track_speaker_from_segments_detailed",
        fake_track,
    )

    def call(
        index: int,
    ) -> tuple[list[FaceTrackPoint], str, list[dict[str, Any]]]:
        return _track_segments_cached(
            video,
            [
                {
                    "source_start_sec": float(index),
                    "source_end_sec": float(index + 1),
                    "edited_start_sec": 0.0,
                }
            ],
        )

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(call, index) for index in range(4)]
        results = [future.result(timeout=10.0) for future in futures]

    assert {round(result[0][0].cx, 1) for result in results} == {
        0.1,
        0.2,
        0.3,
        0.4,
    }
    assert all(result[1] == "haar_face" for result in results)
    assert len(pipeline._TRACKING_WINDOW_CACHE) <= 2


def test_slicers_and_ass_time_reject_nonfinite_and_negative_bounds() -> None:
    base = _base_timeline()
    transcript = _transcript()
    for start, end in (
        (-1.0, 2.0),
        (0.0, float("nan")),
        (float("inf"), 2.0),
        (2.0, 2.0),
    ):
        with pytest.raises(ValueError, match="invalid_short_bounds"):
            slice_base_timeline(base, start, end)
        with pytest.raises(ValueError, match="invalid_short_bounds"):
            slice_edited_transcript(transcript, start, end)
    for width, height in ((0, 1920), (1080, -1)):
        with pytest.raises(ValueError, match="invalid_target_size"):
            slice_base_timeline(
                base,
                0.0,
                2.0,
                target_width=width,
                target_height=height,
            )
        with pytest.raises(ValueError, match="invalid_target_size"):
            slice_edited_transcript(
                transcript,
                0.0,
                2.0,
                target_width=width,
                target_height=height,
            )
    for timestamp in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="invalid_timestamp"):
            _format_ass_time(timestamp)
    assert _format_ass_time(1.234) == "0:00:01.23"
    for expected in (float("nan"), float("inf")):
        assert _verify_prepared_mkv(Path("/tmp/missing.mkv"), expected) == (
            False,
            "invalid_expected_duration",
        )
    assert _closer_facepip_crop(
        1920,
        1080,
        324,
        576,
        cx=float("nan"),
        cy=float("inf"),
        bw=float("nan"),
        bh=float("inf"),
        zoom_factor=float("nan"),
        headroom_frac=float("inf"),
    ) == _closer_facepip_crop(
        1920,
        1080,
        324,
        576,
        cx=0.5,
        cy=0.5,
        bw=0.0,
        bh=0.0,
    )
    assert _compute_screen_only_crop(
        source_width=1920,
        source_height=1080,
        target_width=1080,
        bottom_h=960,
        cx=float("nan"),
        cy=float("inf"),
        bw=float("nan"),
        bh=float("inf"),
    ) == _compute_screen_only_crop(
        source_width=1920,
        source_height=1080,
        target_width=1080,
        bottom_h=960,
        cx=0.5,
        cy=0.5,
        bw=0.0,
        bh=0.0,
    )


def test_create_short_rejects_nonfinite_numeric_params(tmp_path: Path) -> None:
    output = tmp_path / "out"
    video = tmp_path / "missing.mp4"
    cases = [
        ({"split_ratio": float("nan")}, "invalid_split_ratio"),
        ({"split_ratio": float("inf")}, "invalid_split_ratio"),
        ({"qa_timeout_sec": float("nan")}, "invalid_qa_timeout"),
        ({"qa_timeout_sec": -1.0}, "invalid_qa_timeout"),
        ({"max_loop_repeats": 0.0}, "invalid_max_loop_repeats"),
        ({"max_loop_repeats": float("nan")}, "invalid_max_loop_repeats"),
        ({"bottom_media_start_sec": -1.0}, "invalid_bottom_media_start"),
        ({"bottom_media_start_sec": float("nan")}, "invalid_bottom_media_start"),
        ({"start_sec": float("nan"), "end_sec": 2.0}, "invalid_short_bounds"),
        ({"start_sec": 0.0, "end_sec": float("inf")}, "invalid_short_bounds"),
    ]
    for kwargs, code in cases:
        with pytest.raises(ValueError, match=code):
            create_short_project(
                output_dir=output,
                video_path=video,
                **kwargs,
            )
        assert not output.exists()


def test_mcp_load_transcript_resolves_relative_to_project_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_dir = tmp_path / "project"
    state_dir = project_dir / "_dados" / "state"
    state_dir.mkdir(parents=True)
    transcript = _transcript()
    transcript_path = project_dir / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = JobState(
        job_id="v2-job",
        project_dir=str(project_dir),
        source_video="/tmp/source.mp4",
        base_video="",
        base_timeline_path=str(project_dir / "base_timeline.json"),
        edited_transcript_path="edited_transcript.json",
        completed_stages=["cut"],
        manifests={},
    )
    job_path = state_dir / "job_state.json"
    write_json_atomic(job_path, job)
    monkeypatch.setattr(mcp_server, "load_job_transcript", lambda _path: None)
    loaded = mcp_server._load_transcript(str(job_path), "", "")
    assert loaded.edited_duration_sec == transcript.edited_duration_sec
    assert [sentence.text for sentence in loaded.sentences] == [
        sentence.text for sentence in transcript.sentences
    ]


def test_mcp_returns_fix_hint_for_invalid_short_name(tmp_path: Path) -> None:
    output = tmp_path / "out"
    payload = mcp_server.shorts_create_impl(
        output_dir=str(output),
        short_name="../bad",
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_short_name"
    assert payload["fix_hint"]
    assert not output.exists()
    required_hints = {
        "invalid_short_name",
        "invalid_hook_duration_bounds",
        "invalid_hook_separation",
        "short_bottom_media_too_short",
        "short_bottom_media_loop_exceeded",
        "faceless_broll_requires_media",
        "missing_source_transcript",
        "short_output_collides_with_parent_job",
    }
    assert required_hints <= set(mcp_server._FIX_HINTS)
    assert all(mcp_server._FIX_HINTS[code] for code in required_hints)


def test_cli_main_returns_zero_on_broken_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_pipe(_work_dir: str = "") -> dict[str, Any]:
        raise BrokenPipeError

    monkeypatch.setattr(cli, "shorts_health_impl", broken_pipe)
    assert cli.main(["health"]) == 0


def test_mcp_main_calls_configure_clean_cli(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(
        mcp_server,
        "configure_clean_cli",
        lambda: calls.append(True),
    )
    monkeypatch.setattr(mcp_server, "run_self_check", lambda: {"ok": True})
    assert mcp_server.main(["--check"]) == 0
    assert calls == [True]
    assert '"ok": true' in capsys.readouterr().out
