from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client

from vf_cut import mcp_server, media


def _make_speech_video(ffmpeg: str, path: Path) -> None:
    audio_sources = [
        "flite=text='the quick brown fox jumps':voice=slt",
        "anullsrc=r=48000:cl=stereo:d=1.0",
        "flite=text='pack my box with five jugs':voice=slt",
        "anullsrc=r=48000:cl=stereo:d=1.0",
        "flite=text='sphinx of black quartz judges':voice=slt",
    ]
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30:duration=9",
    ]
    filter_parts = []
    labels = []
    for index, source in enumerate(audio_sources, start=1):
        command += ["-f", "lavfi", "-i", source]
        filter_parts.append(
            f"[{index}:a]aformat=sample_rates=48000:channel_layouts=stereo[a{index}]"
        )
        labels.append(f"[a{index}]")
    filter_parts.append(
        "".join(labels)
        + f"concat=n={len(audio_sources)}:v=0:a=1,apad=whole_dur=9[aout]"
    )
    command += [
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-t",
        "9",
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
        str(path),
    ]
    subprocess.run(command, check=True, capture_output=True)


@pytest.mark.integration
def test_mcp_progress_and_full_e2e(tmp_path: Path, ffmpeg: str) -> None:
    video = tmp_path / "entrada 180.mp4"
    _make_speech_video(ffmpeg, video)
    work = tmp_path / "work"
    exports = tmp_path / "exports"
    progress_events: list[tuple[float, float | None, str | None]] = []

    async def progress_handler(
        progress: float,
        total: float | None,
        message: str | None,
    ) -> None:
        progress_events.append((progress, total, message))

    async def run() -> dict[str, object]:
        async with Client(mcp_server.mcp) as client:
            health = await client.call_tool(
                "cut_health",
                {"work_dir": str(work)},
                progress_handler=progress_handler,
            )
            assert health.data["ok"] is True
            assert health.data["ffmpeg_probe_ok"] is True

            analyze = await client.call_tool(
                "cut_analyze",
                {
                    "video_path": str(video),
                    "work_dir": str(work),
                    "language": "en",
                    "model_size": "large-v3-turbo",
                },
                progress_handler=progress_handler,
            )
            assert analyze.data["ok"] is True
            assert analyze.data["clip_count"] >= 2
            assert analyze.data["device_used"]

            transcript = await client.call_tool(
                "cut_transcript",
                {
                    "work_dir": str(work),
                    "offset": 0,
                    "limit": 300,
                    "include_words": False,
                },
            )
            assert transcript.data["ok"] is True
            assert transcript.data["next_offset"] is None
            assert transcript.data["clips"]

            plan = await client.call_tool(
                "cut_plan",
                {
                    "work_dir": str(work),
                    "aggressiveness": "tight",
                    "cut_mode": "j_cut",
                    "cut_offset_ms": 120,
                    "pad_before_ms": 150,
                    "pad_after_ms": 150,
                    "min_silence_ms": 100,
                    "max_pause_ms": 400,
                    "auto_drop_retakes": True,
                    "verify_audio": True,
                },
            )
            assert plan.data["ok"] is True
            assert plan.data["repetition_gate_passed"] is True
            assert plan.data["residual_repetitions"] == []

            export = await client.call_tool(
                "cut_export",
                {
                    "work_dir": str(work),
                    "output_dir": str(exports),
                    "targets": [
                        "preview",
                        "final",
                        "kdenlive",
                    ],
                    "preview_height": 360,
                    "preview_fps": 30,
                },
                progress_handler=progress_handler,
            )
            return export.data

    result = asyncio.run(run())

    assert result["ok"] is True
    assert len(result["outputs"]) == 3, result
    assert all(output["valid"] is True for output in result["outputs"])
    preview_output = next(
        output for output in result["outputs"] if output["target"] == "preview"
    )
    assert preview_output["dimensions"] == "640x360"
    preview = media.probe_media(exports / "entrada 180_preview.mp4")
    assert preview.height == 360
    assert (preview.fps_num, preview.fps_den) == (30, 1)
    assert any(
        message and message.startswith("preview:") for _, _, message in progress_events
    )
    assert any(message == "export" for _, _, message in progress_events)
    assert any(message == "analyze" for _, _, message in progress_events)
