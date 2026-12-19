from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client

from vf_cut import mcp_server, media


def _make_speech_video(ffmpeg: str, path: Path) -> None:
    phrases = [
        "alpha bravo charlie delta",
        "echo foxtrot golf hotel",
        "india juliet kilo lima",
        "mike november oscar papa",
    ]
    audio_sources: list[str] = []
    for phrase in phrases:
        audio_sources.append(f"flite=text='{phrase}':voice=slt")
        audio_sources.append("anullsrc=r=48000:cl=stereo:d=1.5")

    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30:duration=12",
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
        + f"concat=n={len(audio_sources)}:v=0:a=1,apad=whole_dur=12[aout]"
    )
    command += [
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-t",
        "12",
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
def test_v14_e2e_glossary_and_aggressive_profiles(
    tmp_path: Path,
    ffmpeg: str,
) -> None:
    video = tmp_path / "entrada v14.mp4"
    _make_speech_video(ffmpeg, video)
    work = tmp_path / "work_v14"

    async def run() -> tuple[dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            analyze = await client.call_tool(
                "cut_analyze",
                {
                    "video_path": str(video),
                    "work_dir": str(work),
                    "language": "en",
                    "model_size": "large-v3-turbo",
                    "glossary": [
                        "alpha",
                        "bravo",
                        "charlie",
                        "delta",
                        "November",
                        "Oscar",
                    ],
                    "topic": "phonetic alphabet",
                    "force": True,
                },
            )
            transcript = await client.call_tool(
                "cut_transcript",
                {
                    "work_dir": str(work),
                    "offset": 0,
                    "limit": 300,
                    "include_words": False,
                },
            )
            results = {}
            for profile in ("tight",):
                plan = await client.call_tool(
                    "cut_plan",
                    {
                        "work_dir": str(work),
                        "aggressiveness": profile,
                        "cut_mode": "hard",
                        "auto_drop_retakes": False,
                        "verify_audio": True,
                    },
                )
                outputs = tmp_path / f"out_{profile}"
                export = await client.call_tool(
                    "cut_export",
                    {
                        "work_dir": str(work),
                        "output_dir": str(outputs),
                        "targets": [
                            "preview",
                            "kdenlive",
                        ],
                        "preview_height": 360,
                        "preview_fps": 30,
                    },
                )
                results[profile] = (plan.data, export.data)
            return analyze.data, transcript.data, results

    analyze, transcript, results = asyncio.run(run())

    assert analyze["ok"] is True
    assert analyze["input_lufs"] != 0.0
    assert analyze["initial_prompt_used"] == ""
    assert "alpha" in str(analyze["hotwords_used"])
    assert transcript["ok"] is True
    assert transcript["next_offset"] is None

    for profile, (plan, export) in results.items():
        assert plan["ok"] is True
        assert plan["aggressiveness"] == profile
        assert plan["repetition_gate_passed"] is True
        assert export["ok"] is True, export
        assert len(export["outputs"]) == 2
        assert all(item["valid"] is True for item in export["outputs"])
        outputs = tmp_path / f"out_{profile}"
        preview = outputs / "entrada v14_preview.mp4"
        assert preview.is_file()
        assert (outputs / "entrada v14_final.kdenlive").is_file()

        info = media.probe_media(preview)
        assert abs(info.duration_sec - plan["edited_duration_sec"]) <= 0.20
        assert info.height == 360
        assert (info.fps_num, info.fps_den) == (30, 1)
