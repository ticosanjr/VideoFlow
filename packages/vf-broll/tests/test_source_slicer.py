"""Phase 2 tests: deterministic ``b_roll_source`` slicing and search priority."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import httpx
from vf_core.contracts import JobState, MediaInputSpec
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe

from vf_broll import source_slicer
from vf_broll.pipeline import source_broll_paths_from_job_state
from vf_broll.providers import search_broll
from vf_broll.source_slicer import slice_broll_source


def _make_video(path: Path, *, duration: float) -> Path:
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=960x540:rate=15:duration={duration}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="test_source_slicer_video",
    )
    return path


def _make_black_then_color(path: Path, *, black_sec: float, color_sec: float) -> Path:
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s=960x540:r=15:d={black_sec}",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=960x540:rate=15:duration={color_sec}",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="test_source_slicer_black_video",
    )
    return path


def test_slice_broll_source_12s_yields_at_least_two_local_candidates(
    tmp_path: Path,
) -> None:
    source = _make_video(tmp_path / "source_12s.mp4", duration=12.0)
    output = tmp_path / "slices"
    candidates = slice_broll_source(source, output, min_sec=3.0, max_sec=6.0)
    assert len(candidates) >= 2
    for candidate in candidates:
        assert candidate.kind == "video"
        assert candidate.provider == "local"
        assert candidate.license == "local_curated"
        assert candidate.license_safe is True
        assert candidate.attribution_required is False
        assert 3.0 <= candidate.duration_sec <= 6.0
        path = Path(candidate.local_path)
        assert path.is_file()
        assert path.parent == output.resolve()
        assert candidate.width == 960
        assert candidate.height == 540
        assert candidate.source_url == str(source.resolve())


def test_slice_broll_source_uses_single_cv2_open_and_keeps_order(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import cv2

    source = _make_video(tmp_path / "source_12s.mp4", duration=12.0)
    output = tmp_path / "slices"
    opens: list[str] = []
    real_capture = cv2.VideoCapture

    class CountingCapture:
        def __init__(self, *args: object, **kwargs: object) -> None:
            opens.append(str(args[0]) if args else "")
            self._inner = real_capture(*args, **kwargs)

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

        def release(self) -> None:
            self._inner.release()

    fake_cv2 = types.SimpleNamespace(
        VideoCapture=CountingCapture,
        CAP_PROP_POS_MSEC=cv2.CAP_PROP_POS_MSEC,
        COLOR_BGR2GRAY=cv2.COLOR_BGR2GRAY,
        cvtColor=cv2.cvtColor,
        resize=cv2.resize,
    )
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)
    frame_spawns: list[list[str]] = []
    original_run = source_slicer.run_ffmpeg_safe

    def counting_run(argv: list[str], **kwargs: object) -> object:
        if "-frames:v" in [str(item) for item in argv]:
            frame_spawns.append(list(argv))
        return original_run(argv, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(source_slicer, "run_ffmpeg_safe", counting_run)
    monkeypatch.setattr(
        source_slicer,
        "_extract_center_gray",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("ffmpeg frame fallback used")
        ),
    )
    candidates = slice_broll_source(
        source,
        output,
        min_sec=3.0,
        max_sec=6.0,
    )
    assert len(opens) == 1
    assert frame_spawns == []
    assert len(candidates) >= 2
    starts = [
        float(candidate.title.split()[-1].split("-")[0])
        for candidate in candidates
    ]
    assert starts == sorted(starts)
    assert [candidate.candidate_id.split("-")[-2] for candidate in candidates] == [
        f"{index:02d}" for index in range(len(candidates))
    ]


def test_slice_broll_source_discards_black_segment(tmp_path: Path) -> None:
    source = _make_black_then_color(
        tmp_path / "black_then_color.mp4",
        black_sec=6.0,
        color_sec=6.0,
    )
    candidates = slice_broll_source(source, tmp_path / "slices")
    assert len(candidates) == 1
    assert 3.0 <= candidates[0].duration_sec <= 6.0
    assert Path(candidates[0].local_path).is_file()


def test_slice_broll_source_short_clip_returns_single_real_duration(
    tmp_path: Path,
) -> None:
    source = _make_video(tmp_path / "short.mp4", duration=2.5)
    candidates = slice_broll_source(source, tmp_path / "slices")
    assert len(candidates) == 1
    assert 2.0 <= candidates[0].duration_sec <= 2.6
    assert Path(candidates[0].local_path).is_file()


def test_search_broll_prefers_source_slices_without_http(
    tmp_path: Path,
) -> None:
    source = _make_video(tmp_path / "pool.mp4", duration=12.0)
    output = tmp_path / "search_out"

    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected HTTP request: {request.url}")

    candidates, _warnings = search_broll(
        "city street night",
        output,
        kind="video",
        orientation="landscape",
        limit=2,
        source_broll_paths=[source],
        source_mode="vault_first",
        allow_external_fallback=True,
        transport=httpx.MockTransport(failing_handler),
    )
    assert len(candidates) == 2
    assert all(candidate.provider == "local" for candidate in candidates)
    assert all(candidate.license == "local_curated" for candidate in candidates)
    assert all(Path(candidate.local_path).is_file() for candidate in candidates)
    assert (output / "broll_catalog.json").is_file()


def test_pipeline_extracts_b_roll_source_paths_from_job_state(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.mp4"
    other = tmp_path / "host.mp4"
    job = JobState(
        job_id="job",
        project_dir=str(tmp_path),
        source_video=str(other),
        inputs=[
            MediaInputSpec(path=str(other), role="a_roll"),
            MediaInputSpec(path="source.mp4", role="b_roll_source"),
            MediaInputSpec(path=str(source), role="b_roll_source"),
        ],
    )
    assert source_broll_paths_from_job_state(job) == [source.resolve()]



def test_partition_windows_respects_min_sec_for_13s_source() -> None:
    windows = source_slicer._partition_windows(
        13.0,
        min_sec=5.0,
        max_sec=6.0,
        max_clips=12,
    )
    assert windows
    assert len(windows) == 2
    for start, end in windows:
        assert start >= 0.0
        assert end <= 13.0
        assert end - start >= 5.0
        assert end - start <= 6.0
