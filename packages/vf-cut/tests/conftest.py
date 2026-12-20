from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from vf_cut import models


def _mark_if_absent(item: pytest.Item, marker: pytest.MarkDecorator) -> None:
    name = marker.name
    if not any(existing.name == name for existing in item.iter_markers()):
        item.add_marker(marker)


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    _ = config
    tests_dir = Path(__file__).resolve().parent
    for item in items:
        raw_path = getattr(item, "fspath", None)
        if raw_path is None:
            raw_path = getattr(item, "path", "")
        item_path = Path(str(raw_path))
        if item_path.resolve().parent != tests_dir:
            continue
        filename = item_path.name
        if filename in {
            "test_smoke.py",
            "test_v45_cli_parity_health_and_gates.py",
        }:
            _mark_if_absent(item, pytest.mark.core)
            _mark_if_absent(item, pytest.mark.smoke)
            continue
        if filename.startswith("test_v") and filename[6:7] in {"1", "2", "3", "4"}:
            _mark_if_absent(item, pytest.mark.extended)
            lowered = filename.lower()
            if "ui" in lowered or "webui" in lowered:
                _mark_if_absent(item, pytest.mark.ui)


@pytest.fixture(scope="session")
def ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        pytest.skip("ffmpeg is required for this test suite")
    return path


@pytest.fixture(scope="session")
def ffprobe() -> str:
    path = shutil.which("ffprobe")
    if path is None:
        pytest.skip("ffprobe is required for this test suite")
    return path


@pytest.fixture
def make_mp4(tmp_path: Path, ffmpeg: str) -> Callable[..., Path]:
    def _make(
        name: str = "sample.mp4",
        *,
        seconds: float = 2.0,
        size: str = "320x180",
        fps: int = 30,
        audio: str = "sine",
        tone_hz: int = 440,
        text: str = "hello world this is a test",
    ) -> Path:
        output = tmp_path / name
        output.parent.mkdir(parents=True, exist_ok=True)

        video_src = f"testsrc2=size={size}:rate={fps}:duration={seconds}"
        command = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            video_src,
        ]

        if audio == "sine":
            command += [
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={tone_hz}:sample_rate=48000:duration={seconds}",
            ]
        elif audio == "flite":
            command += ["-f", "lavfi", "-i", f"flite=text='{text}':voice=slt"]
        elif audio != "none":
            raise ValueError(f"unknown audio source: {audio}")

        command += [
            "-t",
            f"{seconds}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
        ]
        if audio != "none":
            command += ["-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]

        command.append(str(output))
        subprocess.run(command, check=True, capture_output=True)
        return output

    return _make


@pytest.fixture
def make_cut_plan(tmp_path: Path) -> Callable[..., models.CutPlan]:
    """Build a valid hard-cut plan with 4 kept and 5 removed ranges."""

    def _make(
        *,
        source_name: str = "source video.mp4",
        fps_num: int = 60,
        fps_den: int = 1,
        total_frames: int = 700,
        kept_ranges: Sequence[tuple[int, int]] | None = None,
    ) -> models.CutPlan:
        source = tmp_path / source_name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(b"vf-cut recut fixture")
        ranges = list(
            kept_ranges
            or ((50, 150), (200, 300), (350, 450), (500, 600))
        )
        if not ranges:
            raise ValueError("kept_ranges must not be empty")
        if ranges[0][0] < 0 or ranges[-1][1] > total_frames:
            raise ValueError("kept ranges must fit inside total_frames")
        for start, end in ranges:
            if end <= start:
                raise ValueError("kept range end must be greater than start")

        removed: list[tuple[int, int]] = []
        cursor = 0
        for start, end in ranges:
            if start > cursor:
                removed.append((cursor, start))
            cursor = max(cursor, end)
        if cursor < total_frames:
            removed.append((cursor, total_frames))

        segments: list[models.CutSegment] = []
        timeline_cursor = 0
        for index, (source_in, source_out) in enumerate(ranges, start=1):
            duration = source_out - source_in
            timeline_in = timeline_cursor
            timeline_out = timeline_in + duration
            source_in_sample = models.frame_to_sample(
                source_in, fps_num, fps_den
            )
            source_out_sample = models.frame_to_sample(
                source_out, fps_num, fps_den
            )
            segments.append(
                models.CutSegment(
                    clip_id=f"s{index}",
                    source_in_frame=source_in,
                    source_out_frame=source_out,
                    timeline_in_frame=timeline_in,
                    timeline_out_frame=timeline_out,
                    audio_source_in_sample=source_in_sample,
                    audio_source_out_sample=source_out_sample,
                    audio_timeline_in_sample=models.frame_to_sample(
                        timeline_in, fps_num, fps_den
                    ),
                    audio_timeline_out_sample=models.frame_to_sample(
                        timeline_out, fps_num, fps_den
                    ),
                    fade_in_samples=0,
                    fade_out_samples=0,
                    first_word_start_sample=source_in_sample,
                    last_word_end_sample=source_out_sample,
                )
            )
            timeline_cursor = timeline_out

        removed_segments = [
            models.RemovedSegment(
                source_in_sample=models.frame_to_sample(
                    start, fps_num, fps_den
                ),
                source_out_sample=models.frame_to_sample(
                    end, fps_num, fps_den
                ),
                reason="silence",
            )
            for start, end in removed
        ]
        total_samples = models.frame_to_sample(
            timeline_cursor, fps_num, fps_den
        )
        media = models.MediaInfo(
            path=str(source),
            duration_sec=total_frames * fps_den / fps_num,
            width=1920,
            height=1080,
            fps_num=fps_num,
            fps_den=fps_den,
            sample_rate=models.SAMPLE_RATE,
            channels=2,
            total_frames=total_frames,
            has_audio=True,
        )
        return models.CutPlan(
            source_path=str(source),
            media=media,
            aggressiveness="balanced",
            profile=models.resolve_profile("balanced"),
            cut_mode="hard",
            segments=segments,
            removed_segments=removed_segments,
            total_timeline_samples=total_samples,
            edited_duration_sec=total_samples / models.SAMPLE_RATE,
            stats=models.CutStats(
                segment_count=len(segments),
                removed_count=len(removed_segments),
            ),
        )

    return _make
