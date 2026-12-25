from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from fastmcp import Client
from vf_core.mcp_protocol import decode_mcp_tool_result

from vf_cut import mcp_server, media, models, nle, planner


def _media() -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source com espaços.mp4",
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


def _plan(cut_mode: models.CutMode = "j_cut") -> models.CutPlan:
    media = _media()
    clips = [
        models.AtomicClip(
            clip_id=0,
            text="take zero",
            start_sample=models.seconds_to_samples(0.5),
            end_sample=models.seconds_to_samples(1.5),
        ),
        models.AtomicClip(
            clip_id=1,
            text="take one",
            start_sample=models.seconds_to_samples(2.2),
            end_sample=models.seconds_to_samples(3.2),
        ),
        models.AtomicClip(
            clip_id=2,
            text="take two",
            start_sample=models.seconds_to_samples(4.0),
            end_sample=models.seconds_to_samples(5.0),
        ),
    ]
    return planner.build_plan(
        media=media,
        clips=clips,
        rms_db_10ms=np.full(1000, -60.0),
        cut_mode=cut_mode,
        cut_offset_ms=120,
        pad_before_ms=150,
        pad_after_ms=150,
        min_silence_ms=100,
        max_pause_ms=400,
    )


def test_nle_writers_emit_expected_clips_and_offsets(tmp_path: Path) -> None:
    plan = _plan("j_cut")
    kdenlive = nle.write_kdenlive(plan, tmp_path / "kdenlive.kdenlive")

    ET.parse(kdenlive)
    assert not hasattr(nle, "write_resolve")
    assert not hasattr(nle, "write_premiere")

    kdenlive_validation = nle.validate_nle_file(
        kdenlive,
        "kdenlive",
        expected_clips=3,
        expect_audio_offset=True,
    )
    assert kdenlive_validation.video_clips == 3
    assert kdenlive_validation.audio_clips == 3
    assert kdenlive_validation.audio_offset_detected is True

    kdenlive_root = ET.parse(kdenlive).getroot()
    main_bin = kdenlive_root.find(".//playlist[@id='main_bin']")
    assert main_bin is not None
    version = main_bin.find(
        "property[@name='kdenlive:docproperties.version']"
    )
    assert version is not None and version.text == "1.1"
    sequence = next(
        tractor
        for tractor in kdenlive_root.findall("tractor")
        if tractor.find("property[@name='kdenlive:producer_type']")
        is not None
    )
    assert (
        sequence.find(
            "property[@name='kdenlive:producer_type']"
        ).text
        == "17"
    )
    assert sequence.find("property[@name='kdenlive:projectTractor']") is None
    project_tractor = next(
        tractor
        for tractor in kdenlive_root.findall("tractor")
        if tractor.find(
            "property[@name='kdenlive:projectTractor']"
        )
        is not None
    )
    assert project_tractor is not None
    audio_tractor = kdenlive_root.find("tractor[@id='tractor1']")
    video_tractor = kdenlive_root.find("tractor[@id='tractor2']")
    assert audio_tractor is not None
    assert video_tractor is not None
    assert (
        audio_tractor.find(
            "property[@name='kdenlive:audio_track']"
        )
        is not None
    )
    assert (
        video_tractor.find(
            "property[@name='kdenlive:audio_track']"
        )
        is None
    )
    audio_entries = kdenlive_root.findall(
        ".//playlist[@id='playlist0']/entry"
    )
    video_entries = kdenlive_root.findall(
        ".//playlist[@id='playlist2']/entry"
    )
    assert len(audio_entries) == 3
    assert len(video_entries) == 3
    services = {
        prop.text
        for prop in sequence.findall(
            "transition/property[@name='mlt_service']"
        )
    }
    assert services == {"mix", "qtblend"}


def test_nle_hard_cut_has_no_audio_offset(tmp_path: Path) -> None:
    plan = _plan("hard")
    kdenlive = nle.write_kdenlive(plan, tmp_path / "kdenlive.kdenlive")

    for kind, path in (("kdenlive", kdenlive),):
        validation = nle.validate_nle_file(
            path,  # type: ignore[arg-type]
            kind,  # type: ignore[arg-type]
            expected_clips=3,
            expect_audio_offset=False,
        )
        assert validation.audio_offset_detected is False


def test_nle_validator_rejects_wrong_clip_count(tmp_path: Path) -> None:
    plan = _plan("j_cut")
    kdenlive = nle.write_kdenlive(plan, tmp_path / "kdenlive.kdenlive")
    with pytest.raises(nle.NleError):
        nle.validate_nle_file(kdenlive, "kdenlive", expected_clips=4)


def test_tools_are_registered() -> None:
    tools = asyncio.run(mcp_server.mcp.get_tools())
    assert set(tools) == {
        "cut_analyze",
        "cut_transcript",
        "cut_plan",
        "cut_export",
        "cut_health",
        "cut_locate_phrase",
        "cut_reuse_or_status",
    }
    assert "video_path" in tools["cut_analyze"].parameters["properties"]
    assert "work_dir" in tools["cut_transcript"].parameters["properties"]


def test_check_flag_prints_json_and_exits_zero() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "vf_cut.mcp_server", "--check"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["ok"] is True
    assert "ffmpeg" in payload
    assert "ffprobe" in payload
    assert "cuda" in payload
    assert "nvenc" in payload


def test_agents_md_is_compact_and_covers_flow() -> None:
    path = Path(__file__).resolve().parents[1] / "AGENTS.md"
    text = path.read_text(encoding="utf-8")
    assert len([line for line in text.splitlines() if line.strip()]) <= 65
    for token in (
        "cut_analyze",
        "cut_transcript",
        "cut_plan",
        "cut_export",
        "aggressiveness",
        "cut_mode",
        "targets",
    ):
        assert token in text


def test_tool_guard_returns_error_json(tmp_path: Path) -> None:
    async def _call() -> dict:
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool(
                "cut_transcript",
                {"work_dir": str(tmp_path / "missing")},
                raise_on_error=False,
            )
            assert result.is_error is True
            return decode_mcp_tool_result(result)

    data = asyncio.run(_call())
    assert data["code"] == "file_not_found"
    assert data["message"]
    assert isinstance(data["details"], dict)


def _make_speech_video(ffmpeg: str, path: Path) -> None:
    audio_sources = [
        "flite=text='the quick brown fox jumps':voice=slt",
        "anullsrc=r=48000:cl=stereo:d=1.2",
        "flite=text='pack my box with five jugs':voice=slt",
        "anullsrc=r=48000:cl=stereo:d=1.2",
        "flite=text='sphinx of black quartz judges':voice=slt",
        "anullsrc=r=48000:cl=stereo:d=1.2",
        "flite=text='how vexingly quick daft zebras':voice=slt",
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
        "testsrc2=size=640x360:rate=30:duration=14",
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
        + f"concat=n={len(audio_sources)}:v=0:a=1,apad=whole_dur=14[aout]"
    )
    command += [
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-t",
        "14",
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
def test_e2e_four_tools_j_cut(tmp_path: Path, ffmpeg: str) -> None:
    video = tmp_path / "entrada com espaços.mp4"
    _make_speech_video(ffmpeg, video)
    work = tmp_path / "work"
    exports = tmp_path / "exports"

    async def _run() -> tuple[dict, dict, dict, dict, dict, dict]:
        async with Client(mcp_server.mcp) as client:
            analyze = await client.call_tool(
                "cut_analyze",
                {
                    "video_path": str(video),
                    "work_dir": str(work),
                    "language": "en",
                    "model_size": "large-v3-turbo",
                },
            )
            cached = await client.call_tool(
                "cut_analyze",
                {
                    "video_path": str(video),
                    "work_dir": str(work),
                    "language": "en",
                    "model_size": "large-v3-turbo",
                },
            )
            page = await client.call_tool(
                "cut_transcript",
                {"work_dir": str(work), "offset": 0, "limit": 1},
            )
            transcript = await client.call_tool(
                "cut_transcript",
                {"work_dir": str(work), "offset": 0, "limit": 120},
            )
            plan = await client.call_tool(
                "cut_plan",
                {
                    "work_dir": str(work),
                    "cut_mode": "j_cut",
                    "aggressiveness": "tight",
                    "cut_offset_ms": 120,
                    "auto_drop_retakes": False,
                    "pad_before_ms": 150,
                    "pad_after_ms": 150,
                    "min_silence_ms": 100,
                    "max_pause_ms": 400,
                    "verify_audio": True,
                },
            )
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
                },
            )
            return (
                analyze.data,
                cached.data,
                page.data,
                transcript.data,
                plan.data,
                export.data,
            )

    analyze, cached, page, transcript, plan, export = asyncio.run(_run())

    assert analyze["ok"] is True
    assert analyze["clip_count"] >= 2
    assert cached["ok"] is True
    assert cached["cached"] is True
    assert page["ok"] is True
    assert page["next_offset"] == 1
    assert transcript["ok"] is True
    assert transcript["next_offset"] is None
    assert transcript["total"] == analyze["clip_count"]
    assert plan["ok"] is True, plan
    assert plan["segment_count"] >= 2
    assert plan["stats"]["applied_offsets_count"] >= 1
    assert export["ok"] is True, export
    assert len(export["outputs"]) == 3
    assert all(output["valid"] is True for output in export["outputs"])

    progress = json.loads((work / "progress.json").read_text(encoding="utf-8"))
    assert progress["stage"] == "export"
    assert progress["percent"] == 100.0

    stem = "entrada com espaços"
    for name in (
        f"{stem}_preview.mp4",
        f"{stem}_final.mp4",
        f"{stem}_final.kdenlive",
    ):
        assert (exports / name).is_file()

    assert media.probe_media(exports / f"{stem}_preview.mp4").height == (
        media.probe_media(video).height
    )
    assert media.probe_media(exports / f"{stem}_final.mp4").sample_rate == 48000
    for kind, name in (("kdenlive", f"{stem}_final.kdenlive"),):
        validation = nle.validate_nle_file(
            exports / name,
            kind,  # type: ignore[arg-type]
            expected_clips=plan["segment_count"],
            expect_audio_offset=True,
        )
        assert validation.audio_offset_detected is True
